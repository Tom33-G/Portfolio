"""Calculs sportifs : charge, ACWR, EWMA, monotonie, niveaux de risque.

Fonctions pures (DataFrame -> DataFrame), sans base ni interface : faciles à tester.
"""
import numpy as np
import pandas as pd

from src import config as c

CLES = ["athlete_id", "segment"]


def charge_ponderee(df: pd.DataFrame) -> pd.Series:
    """Charge du jour en « équivalents km faciles ».

    km_total contient déjà les km intenses : on n'ajoute donc que le surcoût.
    """
    return (
        df["km_total"]
        + c.SURCOUT_Z3_4 * df["km_z3_4"]
        + c.SURCOUT_Z5 * df["km_z5"]
        + c.SURCOUT_SPRINT * df["km_sprint"]
        + c.EQUIV_HEURE_ALTERNATIF * df["heures_alternatif"]
        + c.EQUIV_MUSCULATION * df["musculation"]
    )


def ajouter_segments(df: pd.DataFrame) -> pd.DataFrame:
    """Numérote les périodes sans trou de chaque athlète.

    Un jour absent est INCONNU, pas un repos à 0 km : on repart donc de zéro après
    chaque trou au lieu de fabriquer une fausse baisse de charge.
    """
    df = df.sort_values(["athlete_id", "jour"]).reset_index(drop=True)
    trou = df.groupby("athlete_id")["jour"].diff().ne(1)
    df["segment"] = trou.groupby(df["athlete_id"]).cumsum().astype(int)
    return df


def classer_ratio(ratio: pd.Series) -> pd.Series:
    """Ratio -> zone. La sous-charge est signalée à part : ce n'est pas un danger immédiat."""
    zones = np.select(
        [
            ratio.isna(),
            ratio < c.SEUIL_SOUS_CHARGE,
            ratio <= c.SEUIL_MODERE,
            ratio <= c.SEUIL_ELEVE,
        ],
        ["indetermine", "sous_charge", "faible", "modere"],
        default="eleve",
    )
    return pd.Series(zones, index=ratio.index)


def niveau_risque(zone_acwr: pd.Series, zone_ewma: pd.Series, monotonie: pd.Series) -> pd.Series:
    """Combine les signaux : le plus défavorable l'emporte."""
    eleve = zone_acwr.eq("eleve") | zone_ewma.eq("eleve")
    modere = zone_acwr.eq("modere") | zone_ewma.eq("modere") | monotonie.gt(c.SEUIL_MONOTONIE)
    inconnu = zone_acwr.eq("indetermine") & zone_ewma.eq("indetermine")
    return pd.Series(
        np.select([inconnu, eleve, modere], ["indetermine", "eleve", "modere"], default="faible"),
        index=zone_acwr.index,
    )


def calculer_indicateurs(jours: pd.DataFrame) -> pd.DataFrame:
    """Entrée : athlete_id, jour, charge. Sortie : une ligne par jour avec tous les indicateurs.

    La valeur du jour J utilise les jours <= J : elle renseigne sur le risque de J+1.
    """
    df = ajouter_segments(jours[["athlete_id", "jour", "charge"]])
    g = df.groupby(CLES)["charge"]
    df["jours_historique"] = df.groupby(CLES).cumcount() + 1

    def glissant(n: int, stat: str) -> pd.Series:
        # min_periods=n : pas de valeur tant que la fenêtre n'est pas pleine
        r = g.rolling(n, min_periods=n)
        s = r.mean() if stat == "mean" else r.std(ddof=0)
        return s.reset_index(level=CLES, drop=True)

    # 1) ACWR classique : moyenne 7 j / moyenne 28 j
    df["charge_aigue"] = glissant(c.FENETRE_AIGUE, "mean")
    df["charge_chronique"] = glissant(c.FENETRE_CHRONIQUE, "mean")
    df["acwr"] = df["charge_aigue"] / df["charge_chronique"].where(
        df["charge_chronique"] >= c.CHARGE_CHRONIQUE_MIN
    )

    # 2) EWMA : span=N donne lambda = 2/(N+1) ; adjust=False = formule récursive
    #    EWMA_j = lambda * charge_j + (1 - lambda) * EWMA_{j-1}
    for nom, n in (("ewma_aigue", c.FENETRE_AIGUE), ("ewma_chronique", c.FENETRE_CHRONIQUE)):
        df[nom] = g.transform(lambda s, n=n: s.ewm(span=n, adjust=False).mean())
    assez = df["jours_historique"] >= c.FENETRE_CHRONIQUE  # le temps que l'EWMA se stabilise
    chronique_ok = df["ewma_chronique"] >= c.CHARGE_CHRONIQUE_MIN
    df["acwr_ewma"] = (df["ewma_aigue"] / df["ewma_chronique"]).where(assez & chronique_ok)

    # 3) Foster : monotonie = moyenne / écart-type sur 7 j ; contrainte = somme x monotonie
    ecart = glissant(c.FENETRE_AIGUE, "std")
    df["monotonie"] = df["charge_aigue"] / ecart.where(ecart > 1e-6)
    df["contrainte"] = df["charge_aigue"] * c.FENETRE_AIGUE * df["monotonie"]

    df["zone_acwr"] = classer_ratio(df["acwr"])
    df["zone_ewma"] = classer_ratio(df["acwr_ewma"])
    df["niveau_risque"] = niveau_risque(df["zone_acwr"], df["zone_ewma"], df["monotonie"])
    return df


# Même ACWR classique, en SQL pur : les « window functions » remplacent rolling().
# Un test vérifie que Pandas et DuckDB donnent le même résultat.
SQL_ACWR = f"""
SELECT athlete_id, jour,
       CASE WHEN COUNT(*) OVER chronique = {c.FENETRE_CHRONIQUE}
             AND AVG(charge) OVER chronique >= {c.CHARGE_CHRONIQUE_MIN}
            THEN AVG(charge) OVER aigue / AVG(charge) OVER chronique
       END AS acwr_sql
FROM indicateurs
WINDOW aigue AS (PARTITION BY athlete_id, segment ORDER BY jour
                 ROWS BETWEEN {c.FENETRE_AIGUE - 1} PRECEDING AND CURRENT ROW),
       chronique AS (PARTITION BY athlete_id, segment ORDER BY jour
                 ROWS BETWEEN {c.FENETRE_CHRONIQUE - 1} PRECEDING AND CURRENT ROW)
"""


def intervalle_wilson(succes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalle de confiance à 95 % d'un taux (fiable même pour des taux rares)."""
    if total == 0:
        return (float("nan"), float("nan"))
    p = succes / total
    centre = p + z * z / (2 * total)
    marge = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    denom = 1 + z * z / total
    return (float((centre - marge) / denom), float((centre + marge) / denom))
