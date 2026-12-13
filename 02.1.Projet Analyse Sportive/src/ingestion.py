"""Pipeline : CSV -> dépliage SQL -> validation Pydantic -> indicateurs -> DuckDB.

Lancer : python -m src.ingestion
"""
import logging
import os
from pathlib import Path

import duckdb
import pandas as pd
from pydantic import BaseModel, ValidationError

from src import analytics
from src.config import (
    CHARGE_CHRONIQUE_MIN,
    CSV_JOUR,
    CSV_SEMAINE,
    DOSSIER_DEMO,
    EQUIV_HEURE_ALTERNATIF,
    EQUIV_MUSCULATION,
    SURCOUT_Z3_4,
    SURCOUT_Z5,
    get_settings,
)
from src.db import ecrire_table
from src.schemas import JourEntrainement, NuitSommeil, ProfilAthlete

log = logging.getLogger(__name__)

# Colonne du CSV -> nom propre dans la base
COLONNES = {
    "nr. sessions": "nb_seances",
    "total km": "km_total",
    "km Z3-4": "km_z3_4",
    "km Z5-T1-T2": "km_z5",
    "km sprinting": "km_sprint",
    "strength training": "musculation",
    "hours alternative": "heures_alternatif",
    "perceived exertion": "effort_percu",
    "perceived trainingSuccess": "reussite_percue",
    "perceived recovery": "recuperation_percue",
}
NB_JOURS = 7


def sql_depliage(source: str = "brut_jour") -> str:
    """Génère le SQL qui transforme 1 ligne « large » (7 jours) en 7 lignes (1 par jour).

    Dans le fichier jour, pas de suffixe = jour le PLUS ANCIEN (Date - 7) et
    `.6` = la veille (Date - 1). Les fenêtres se chevauchent : SELECT DISTINCT
    ne garde qu'une fois chaque journée.
    """
    blocs = []
    for k in range(NB_JOURS):
        suffixe = f".{k}" if k else ""
        cols = ", ".join(f'"{brut}{suffixe}" AS {propre}' for brut, propre in COLONNES.items())
        blocs.append(
            f'SELECT "Athlete ID" AS athlete_id, "Date" - {NB_JOURS - k} AS jour, {cols} FROM {source}'
        )
    union = "\nUNION ALL\n".join(blocs)
    return f"SELECT DISTINCT * FROM (\n{union}\n) ORDER BY athlete_id, jour"


def sql_semaine() -> str:
    """ACWR 7:21 par événement, à partir des 3 semaines du fichier hebdomadaire.

    Pourquoi ? Le dataset a retiré les 21 jours précédant chaque blessure : l'ACWR
    quotidien (28 jours continus) n'existe JAMAIS avant une blessure. L'utiliser
    pour mesurer le risque fausserait tout. Cet ACWR-ci est calculable de la même
    façon pour les blessés et les non-blessés.
    Ici, pas de suffixe = semaine la plus RÉCENTE (l'inverse du fichier jour).
    Les km de sprint n'y figurent pas : la charge diffère un peu de la quotidienne.
    """
    def charge(suf: str) -> str:
        return (
            f'("total kms{suf}" + {SURCOUT_Z3_4} * "total km Z3-4{suf}"'
            f' + {SURCOUT_Z5} * "total km Z5-T1-T2{suf}"'
            f' + {EQUIV_HEURE_ALTERNATIF} * "total hours alternative training{suf}"'
            f' + {EQUIV_MUSCULATION} * "nr. strength trainings{suf}")'
        )

    return f"""
        WITH s AS (SELECT "Athlete ID" AS athlete_id, "Date" AS jour,
                          {charge("")} AS charge_s0, {charge(".1")} AS charge_s1,
                          {charge(".2")} AS charge_s2
                   FROM brut_semaine)
        SELECT *, CASE WHEN (charge_s0 + charge_s1 + charge_s2) / 21 >= {CHARGE_CHRONIQUE_MIN}
                       THEN charge_s0 / ((charge_s0 + charge_s1 + charge_s2) / 3)
                  END AS acwr_semaine
        FROM s ORDER BY athlete_id, jour"""


def valider(df: pd.DataFrame, modele: type[BaseModel]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Passe chaque ligne dans le modèle. Renvoie (lignes valides, lignes rejetées + raison)."""
    ok, rejets = [], []
    for ligne in df.to_dict(orient="records"):
        try:
            ok.append(modele.model_validate(ligne).model_dump())
        except ValidationError as e:
            raisons = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
            rejets.append({"modele": modele.__name__, "ligne": str(ligne), "raison": raisons})
    return (
        pd.DataFrame(ok, columns=list(modele.model_fields)),
        pd.DataFrame(rejets, columns=["modele", "ligne", "raison"]),
    )


def _controles(con: duckdb.DuckDBPyConnection) -> None:
    """Contrôles qualité enregistrés dans la table `qualite` (visible dans l'application)."""
    con.execute("""
        CREATE TABLE qualite AS
        SELECT 'Journées uniques reconstruites' AS controle, COUNT(*)::DOUBLE AS valeur
          FROM charge_quotidienne
        UNION ALL SELECT 'Athlètes', COUNT(DISTINCT athlete_id) FROM charge_quotidienne
        UNION ALL SELECT 'Blessures recensées', SUM(blessure) FROM evenements
        UNION ALL SELECT 'Valeurs corrigées (signalées)', COUNT(*) FROM charge_quotidienne WHERE corrige
        UNION ALL SELECT 'Lignes rejetées', COUNT(*) FROM rejets
        UNION ALL
        -- Recoupement des deux fichiers : somme des 7 jours = total hebdomadaire ?
        SELECT 'Écarts jour / semaine (km)', COUNT(*) FILTER (WHERE ABS(s.km - w."total kms") > 0.06)
          FROM brut_semaine w
          JOIN (SELECT "Athlete ID" a, "Date" d, "total km" + "total km.1" + "total km.2"
                     + "total km.3" + "total km.4" + "total km.5" + "total km.6" AS km
                FROM brut_jour) s ON s.a = w."Athlete ID" AND s.d = w."Date"
    """)


def construire_base(
    chemin: Path | None = None, csv_jour: Path = CSV_JOUR, csv_semaine: Path = CSV_SEMAINE
) -> Path:
    """Reconstruit toute la base. Écrit dans un fichier temporaire puis remplace l'ancien :
    si une étape échoue, la base précédente reste intacte."""
    chemin = chemin or get_settings().db_path
    chemin.parent.mkdir(parents=True, exist_ok=True)
    temporaire = chemin.with_name(f"{chemin.name}.{os.getpid()}.tmp")
    temporaire.unlink(missing_ok=True)

    with duckdb.connect(str(temporaire)) as con:
        # 1. Brut : DuckDB lit le CSV et devine les types
        for nom, csv in (("brut_jour", csv_jour), ("brut_semaine", csv_semaine)):
            if not csv.exists():
                raise FileNotFoundError(f"CSV introuvable : {csv}")
            con.execute(f"CREATE TABLE {nom} AS SELECT * FROM read_csv(?, header=true)", [str(csv)])

        # 2. Dépliage SQL puis validation Pydantic
        jours, rejets = valider(con.execute(sql_depliage()).df(), JourEntrainement)
        doublons = jours.duplicated(["athlete_id", "jour"]).sum()
        if doublons:
            raise ValueError(f"{doublons} journées contradictoires pour un même athlète")
        jours["est_repos"] = jours["nb_seances"].eq(0)
        jours["charge"] = analytics.charge_ponderee(jours)
        for col in ("effort_percu", "reussite_percue", "recuperation_percue"):
            jours[col] = jours[col].astype("Float64")  # None -> NULL en base
        ecrire_table(con, "charge_quotidienne", jours)
        log.info("%s journées validées, %s rejetées", len(jours), len(rejets))

        # 3. Cible : blessé ou non au jour « Date »
        con.execute("""CREATE TABLE evenements AS
            SELECT "Athlete ID" AS athlete_id, "Date" AS jour, injury AS blessure
            FROM brut_jour ORDER BY ALL""")

        # 4. Indicateurs (NaN pandas -> NULL SQL, sinon AVG() renverrait NaN)
        ecrire_table(con, "indicateurs", analytics.calculer_indicateurs(jours))
        for col in ("charge_aigue", "charge_chronique", "acwr", "acwr_ewma", "monotonie", "contrainte"):
            con.execute(f"UPDATE indicateurs SET {col} = NULL WHERE isnan({col})")

        # 5. Données de démonstration (fictives)
        for nom, modele in (("profils", ProfilAthlete), ("sommeil", NuitSommeil)):
            valides, r = valider(pd.read_csv(DOSSIER_DEMO / f"{nom}.csv"), modele)
            rejets = pd.concat([rejets, r], ignore_index=True)
            ecrire_table(con, nom, valides)
        ecrire_table(con, "rejets", rejets.astype(str))

        # 6. ACWR 7:21 tiré du fichier hebdomadaire (voir sql_semaine)
        semaine = con.execute(sql_semaine()).df()
        semaine["zone_semaine"] = analytics.classer_ratio(semaine["acwr_semaine"])
        ecrire_table(con, "indicateurs_semaine", semaine)
        con.execute("UPDATE indicateurs_semaine SET acwr_semaine = NULL WHERE isnan(acwr_semaine)")

        # 7. Vues prêtes à l'emploi
        con.execute("""
            CREATE VIEW v_dernier_etat AS
            SELECT i.*, s.acwr_semaine, s.zone_semaine,
                   -- sans 28 jours continus, on se rabat sur l'ACWR hebdomadaire
                   CASE WHEN i.niveau_risque <> 'indetermine' THEN i.niveau_risque
                        WHEN s.zone_semaine IN ('modere', 'eleve') THEN s.zone_semaine
                        WHEN s.zone_semaine IN ('faible', 'sous_charge') THEN 'faible'
                        ELSE 'indetermine' END AS niveau_final
            FROM indicateurs i
            LEFT JOIN indicateurs_semaine s
                   ON s.athlete_id = i.athlete_id AND s.jour = i.jour + 1
            QUALIFY ROW_NUMBER() OVER (PARTITION BY i.athlete_id ORDER BY i.jour DESC) = 1;

            CREATE VIEW v_blessure_indicateurs AS
            SELECT e.athlete_id, e.jour, e.blessure, s.acwr_semaine, s.zone_semaine
            FROM evenements e JOIN indicateurs_semaine s USING (athlete_id, jour);
        """)
        _controles(con)

    os.replace(temporaire, chemin)
    return chemin


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print("Base construite :", construire_base())
