"""Partie chiffrée du RAG : question en français -> SQL DuckDB -> résultat.

Deux générateurs interchangeables :
- plan_llm  : Claude écrit le SQL à partir du schéma ;
- plan_demo : modèles de requêtes choisis par mots-clés (sans clé API).
Dans les deux cas, le SQL passe par `executer_sur`, qui le contrôle avant exécution.
"""
import json
import re

import duckdb
import pandas as pd
from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate

from src.db import connexion_lecture, requete
from src.schemas import PlanSQL

LIGNES_MAX = 200

# Ce que le LLM a le droit de voir, avec le sens métier que les noms ne disent pas.
TABLES = {
    "charge_quotidienne": "1 ligne par athlète et par jour. charge = équivalents km faciles. "
    "effort_percu, reussite_percue, recuperation_percue entre 0 et 1, NULL si repos.",
    "indicateurs": "ACWR quotidien 7:28 (acwr), version EWMA (acwr_ewma), monotonie, contrainte, "
    "zones et niveau_risque ('faible','modere','eleve','indetermine'). Les zones peuvent aussi "
    "valoir 'sous_charge'. NE PAS croiser avec les blessures : structurellement absent avant une blessure.",
    "indicateurs_semaine": "ACWR 7:21 hebdomadaire par athlète et jour d'événement.",
    "v_dernier_etat": "Dernier état connu de chaque athlète ; utiliser niveau_final.",
    "v_blessure_indicateurs": "Événements (blessure 0/1) avec ACWR hebdomadaire calculé avant "
    "l'événement. Table à utiliser pour tout lien charge/blessure.",
    "evenements": "1 ligne par athlète et jour observé, blessure = 1 si blessure ce jour-là.",
    "profils": "Profils FICTIFS de démonstration (quelques athlètes seulement).",
    "sommeil": "Sommeil FICTIF de démonstration (quelques athlètes seulement).",
}


def description_schema() -> str:
    """Schéma lu dans la base : toujours à jour, rien à recopier à la main."""
    cols = requete(
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "ORDER BY table_name, ordinal_position"
    )
    blocs = []
    for table, sens in TABLES.items():
        c = cols[cols["table_name"] == table]
        liste = ", ".join(f"{n} {t}" for n, t in zip(c["column_name"], c["data_type"]))
        blocs.append(f"{table}({liste})\n  -- {sens}")
    return "\n".join(blocs)


class SQLRefuse(ValueError):
    """La requête n'est pas un SELECT unique sur les tables autorisées."""


def _sources(noeud: object, tables: set[str], ctes: set[str], interdits: list[str]) -> None:
    """Parcourt l'arbre syntaxique et relève tout ce que la requête lit."""
    if isinstance(noeud, dict):
        if noeud.get("type") == "BASE_TABLE":
            if noeud.get("schema_name") not in ("", "main") or noeud.get("catalog_name"):
                interdits.append(f"{noeud.get('schema_name')}.{noeud['table_name']}")
            tables.add(noeud["table_name"].lower())
        elif noeud.get("type") == "TABLE_FUNCTION":
            nom = str(noeud.get("function", {}).get("function_name", "?"))
            if nom not in {"range", "generate_series", "unnest"}:  # ex. read_csv, duckdb_settings
                interdits.append(f"{nom}()")
        if isinstance(noeud.get("cte_map"), dict):
            ctes.update(str(x["key"]).lower() for x in noeud["cte_map"].get("map", []))
        enfants = noeud.values()
    elif isinstance(noeud, list):
        enfants = noeud
    else:
        return
    for enfant in enfants:
        _sources(enfant, tables, ctes, interdits)


def controler(sql: str) -> str:
    """Garde-fou n°1 (le n°2 est la connexion lecture seule sans accès fichiers)."""
    with connexion_lecture() as con:
        try:
            # Ne sérialise que les SELECT : toute autre instruction renvoie une erreur
            arbre = json.loads(con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0])
        except duckdb.Error as e:
            raise SQLRefuse(f"SQL invalide : {e}") from e
    if arbre.get("error"):
        raise SQLRefuse(f"Seul un SELECT valide est autorisé : {arbre.get('error_message')}")
    if len(arbre["statements"]) != 1:
        raise SQLRefuse("Une seule instruction est autorisée.")
    tables: set[str] = set()
    ctes: set[str] = set()
    interdits: list[str] = []
    _sources(arbre["statements"], tables, ctes, interdits)
    interdits += sorted(tables - ctes - set(TABLES))
    if interdits:
        raise SQLRefuse(f"Source non autorisée : {', '.join(interdits)}")
    return sql.strip().rstrip(";")


def executer_sur(sql: str) -> pd.DataFrame:
    propre = controler(sql)
    # Le saut de ligne évite qu'un commentaire final « -- » n'avale la parenthèse
    return requete(f"SELECT * FROM (\n{propre}\n) LIMIT {LIGNES_MAX}")


PROMPT_SQL = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Tu écris du SQL DuckDB pour une application de suivi d'athlètes.\n"
            "Écris une seule requête SELECT, uniquement sur ces tables :\n{schema}\n\n"
            "« jour » est un index entier, pas une date. Agrège plutôt que de renvoyer des "
            "lignes brutes, et renvoie 50 lignes au plus. Pour une question purement "
            "documentaire, mets sql_necessaire à false et sql à vide.",
        ),
        ("human", "Athlète sélectionné : {athlete}\nQuestion : {question}"),
    ]
)


def plan_llm(llm: BaseChatModel, question: str, athlete_id: int | None) -> PlanSQL:
    # method="json_schema" : sortie JSON native. La méthode par défaut (function_calling)
    # force un outil, ce que claude-opus-5-5 refuse (erreur 400).
    chaine = PROMPT_SQL | llm.with_structured_output(PlanSQL, method="json_schema")
    return chaine.invoke(
        {
            "schema": description_schema(),
            "athlete": "aucun" if athlete_id is None else athlete_id,
            "question": question,
        }
    )


def extraire_athlete(question: str, defaut: int | None = None) -> int | None:
    m = re.search(r"(?:athl[eèé]te|coureur|coureuse)\s*(?:n°|no|#|id)?\s*(\d+)", question, re.I)
    return int(m.group(1)) if m else defaut


def plan_demo(question: str, athlete_id: int | None) -> PlanSQL:
    """Règles simples, de la plus spécifique à la plus générale."""
    q = question.lower()
    ath = extraire_athlete(q, athlete_id)

    def plan(sql: str, explication: str) -> PlanSQL:
        return PlanSQL(sql_necessaire=True, sql=sql, explication=explication)

    if "bless" in q and re.search(r"zone|acwr|taux|risque|lien|corr", q):
        return plan(
            "SELECT zone_semaine, COUNT(*) AS observations, SUM(blessure) AS blessures, "
            "ROUND(100 * AVG(blessure), 2) AS taux_pct FROM v_blessure_indicateurs "
            "GROUP BY zone_semaine ORDER BY taux_pct DESC",
            "Taux de blessure par zone d'ACWR hebdomadaire",
        )
    if re.search(r"bless", q) and re.search(r"combien|nombre|plus|top|classement", q):
        return plan(
            "SELECT athlete_id, SUM(blessure) AS blessures, COUNT(*) AS jours_observes "
            "FROM evenements GROUP BY athlete_id ORDER BY blessures DESC, athlete_id LIMIT 10",
            "Nombre de blessures par athlète",
        )
    if re.search(r"(quels|liste|combien|tous).*(risque|alerte|élevé|eleve)", q):
        niveaux = "'eleve'" if re.search(r"élevé|eleve", q) else "'eleve', 'modere'"
        return plan(
            "SELECT athlete_id, niveau_final, ROUND(acwr, 2) AS acwr, "
            "ROUND(acwr_ewma, 2) AS acwr_ewma, ROUND(acwr_semaine, 2) AS acwr_semaine "
            f"FROM v_dernier_etat WHERE niveau_final IN ({niveaux}) "
            "ORDER BY niveau_final, athlete_id",
            "Athlètes en alerte à leur dernier état connu",
        )
    if "sommeil" in q or "dort" in q:
        filtre = "" if ath is None else f"WHERE athlete_id = {ath} "
        return plan(
            "SELECT athlete_id, ROUND(AVG(heures_sommeil), 1) AS heures_moyennes, "
            "ROUND(AVG(qualite_sommeil), 1) AS qualite_moyenne, MIN(source) AS source "
            f"FROM sommeil {filtre}GROUP BY athlete_id ORDER BY heures_moyennes",
            "Sommeil moyen (données fictives)",
        )
    if re.search(r"(plus|top|classement).*(charge|km|volume)", q):
        return plan(
            "SELECT athlete_id, ROUND(AVG(km_total) * 7, 1) AS km_par_semaine "
            "FROM charge_quotidienne GROUP BY athlete_id ORDER BY km_par_semaine DESC LIMIT 10",
            "Volume hebdomadaire moyen par athlète",
        )
    if ath is not None and re.search(
        r"athl|coureu|acwr|charge|risque|fatigue|récup|recup|état|etat|situation|bilan|diagnos|monotonie", q
    ):
        return plan(
            "SELECT athlete_id, jour, niveau_final, ROUND(acwr, 2) AS acwr, "
            "ROUND(acwr_ewma, 2) AS acwr_ewma, ROUND(acwr_semaine, 2) AS acwr_semaine, "
            "ROUND(monotonie, 2) AS monotonie, ROUND(contrainte, 0) AS contrainte "
            f"FROM v_dernier_etat WHERE athlete_id = {ath}",
            f"Dernier état connu de l'athlète {ath}",
        )
    return PlanSQL(sql_necessaire=False, sql="", explication="Question documentaire")
