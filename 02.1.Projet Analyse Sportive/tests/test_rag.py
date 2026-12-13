import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.runnables import RunnableLambda

from src import text_to_sql as t2s
from src.knowledge_base import rechercher
from src.rag_engine import MoteurRAG
from src.schemas import Diagnostic, PlanSQL


# --- Sécurité SQL ---
@pytest.mark.parametrize(
    "sql",
    ["DROP TABLE profils", "SELECT 1; SELECT 2", "SELECT * FROM read_csv('/etc/passwd')",
     "SELECT * FROM brut_jour", "SELECT * FROM (SELECT * FROM rejets)",
     "SELECT (SELECT COUNT(*) FROM brut_jour)", "SELECT * FROM information_schema.tables",
     "COPY profils TO 'x.csv'", "ATTACH 'x.db'", "pas du sql"],
)
def test_sql_dangereux_refuse(base, sql):
    with pytest.raises(t2s.SQLRefuse):
        t2s.executer_sur(sql)


def test_sql_legitime_accepte(base):
    df = t2s.executer_sur("WITH p AS (SELECT * FROM profils) SELECT COUNT(*) AS n FROM p; ")
    assert df["n"].iloc[0] == 8


def test_resultat_plafonne(base):
    assert len(t2s.executer_sur("SELECT * FROM indicateurs")) == t2s.LIGNES_MAX


def test_schema_decrit_toutes_les_tables(base):
    texte = t2s.description_schema()
    assert all(f"{t}(" in texte and f"{t}()" not in texte for t in t2s.TABLES)


# --- Recherche documentaire ---
@pytest.mark.parametrize(
    "question, fiche",
    [("Que faire si l'ACWR est élevé ?", "01_acwr.md"), ("réduire la monotonie", "02_monotonie.md"),
     ("sommeil et récupération", "04_recuperation_sommeil.md"),
     ("tendinopathie d'Achille", "05_retour_blessure.md")],
)
def test_recherche(moteur, question, fiche):
    assert rechercher(moteur.index, question)[0].metadata["source"] == fiche


def test_hors_sujet(moteur):
    assert rechercher(moteur.index, "recette de la tarte aux pommes") == []


# --- Mode démo ---
@pytest.mark.parametrize(
    "question",
    ["Quels athlètes sont à risque élevé ?", "Taux de blessure par zone", "Qui a le plus de km ?",
     "Combien de blessures par athlète ?", "Bilan de l'athlète 20", "Sommeil de l'athlète 20"],
)
def test_demo_repond_avec_des_chiffres(moteur, question):
    r = moteur.demander(question)
    assert r.mode == "demo" and r.resultat is not None and not r.resultat.empty


def test_athlete_cite_prime_sur_le_contexte(moteur):
    assert moteur.demander("Bilan de l'athlète 20", athlete_id=3).resultat["athlete_id"].tolist() == [20]


def test_risque_eleve_seulement(moteur):
    r = moteur.demander("Quels athlètes sont à risque élevé ?")
    assert set(r.resultat["niveau_final"]) == {"eleve"} and r.athlete_id is None


def test_athlete_inexistant(moteur):
    r = moteur.demander("Bilan de l'athlète 999")
    assert r.resultat.empty and r.niveau_alerte == "indetermine"


# --- Mode LLM (faux modèle, aucun appel réseau) ---
class FauxLLM:
    def __init__(self, sql="SELECT COUNT(*) AS n FROM profils", panne=False):
        self.sql, self.panne = sql, panne

    def with_structured_output(self, schema, method):
        assert method == "json_schema"

        def repondre(_):
            if self.panne:
                raise ConnectionError("réseau coupé")
            if schema is PlanSQL:
                return PlanSQL(sql_necessaire=True, sql=self.sql, explication="test")
            return Diagnostic(synthese="ok", constats=[], prevention=[], leviers_progression=[], limites=[])

        return RunnableLambda(repondre)


def test_llm_chaine_complete(moteur):
    r = MoteurRAG(llm=FauxLLM(), index=moteur.index).demander("Combien de profils ?")
    assert r.mode == "llm" and r.resultat["n"].iloc[0] == 8 and not r.avertissements


def test_llm_en_panne_repli_demo(moteur):
    r = MoteurRAG(llm=FauxLLM(panne=True), index=moteur.index).demander("Bilan de l'athlète 20")
    assert r.mode == "demo" and len(r.avertissements) == 2 and not r.resultat.empty


def test_llm_sql_dangereux_jamais_execute(moteur):
    r = MoteurRAG(llm=FauxLLM(sql="DROP TABLE profils"), index=moteur.index).demander("Bilan de l'athlète 20")
    assert "DROP" not in r.sql and r.avertissements


def test_requete_anthropic_compatible():
    """Vérifie le contenu réellement envoyé : sortie JSON native, pas d'outil forcé."""
    llm = ChatAnthropic(model="claude-opus-5-5", api_key="factice", max_tokens=100)
    lie = llm.with_structured_output(PlanSQL, method="json_schema").first
    charge = lie.bound._get_request_payload("bonjour", **lie.kwargs)
    assert "tool_choice" not in charge and charge.get("temperature") is None
    assert charge["output_config"]["format"]["type"] == "json_schema"
