"""Interface Streamlit. Lancer : streamlit run app.py

Streamlit réexécute TOUT ce fichier à chaque clic : d'où les caches ci-dessous.
Aucun calcul métier ici, seulement de l'affichage.
"""
import pandas as pd
import streamlit as st

from src import analytics, charts
from src import text_to_sql as t2s
from src.config import get_settings
from src.db import requete
from src.ingestion import construire_base
from src.rag_engine import MoteurRAG, Reponse

st.set_page_config(page_title="AI-Driven Performance Engine", page_icon="🏃", layout="wide")
PASTILLES = {"eleve": "🔴", "modere": "🟠", "faible": "🟢", "indetermine": "⚪", "sous_charge": "🔵"}


# --- Accès aux données (en cache) -------------------------------------------
@st.cache_resource(show_spinner="Première ouverture : construction de la base (~15 s)...")
def preparer_base() -> str:
    s = get_settings()
    if not s.db_path.exists():
        construire_base()
    return str(s.db_path)


@st.cache_data(ttl=600)
def lire(sql: str, params: tuple = ()) -> pd.DataFrame:
    return requete(sql, list(params))


@st.cache_resource(show_spinner="Chargement de la base documentaire...")
def moteur() -> MoteurRAG:
    return MoteurRAG()


def badge(niveau: str) -> str:
    return f"{PASTILLES[niveau]} {charts.LIBELLES[niveau]}"


def nombre(v: float) -> str:
    return "n.d." if pd.isna(v) else f"{v:.2f}".replace(".", ",")


preparer_base()
etats = lire("SELECT * FROM v_dernier_etat ORDER BY athlete_id")
profils = lire("SELECT * FROM profils")

# --- Barre latérale ----------------------------------------------------------
with st.sidebar:
    st.title("🏃 Performance Engine")
    ids = etats["athlete_id"].tolist()
    # Par défaut : un athlète dont l'ACWR est disponible et qui a un profil
    parlants = etats.loc[etats["acwr"].notna() & etats["athlete_id"].isin(profils["athlete_id"]), "athlete_id"]
    defaut = ids.index(parlants.iloc[0]) if not parlants.empty else 0
    athlete = st.selectbox("Athlète", ids, index=defaut, format_func=lambda i: f"Athlète {i}")
    periode = st.slider("Jours affichés", 30, 365, 120, step=15)
    st.divider()
    if get_settings().llm_actif:
        forcer_demo = st.toggle("Forcer le mode démo", value=False)
        st.caption(f"IA : {get_settings().anthropic_model}. Les questions, extraits de fiches et "
                   "résultats SQL sont envoyés à Anthropic.")
    else:
        forcer_demo = True
        st.info("Mode démo : aucune clé API. Réponses par règles locales.")
    st.caption("Outil d'aide au suivi, pas un dispositif médical.")

st.title("AI-Driven Performance Engine")
onglets = st.tabs(["Équipe", "Athlète", "Charge et blessures", "Assistant IA", "SQL libre", "Données"])

# --- 1. Équipe ---------------------------------------------------------------
with onglets[0]:
    cols = st.columns(4)
    for col, n in zip(cols, ("eleve", "modere", "faible", "indetermine")):
        col.metric(badge(n), int(etats["niveau_final"].eq(n).sum()))
    g, d = st.columns([1, 2])
    g.plotly_chart(charts.barres_niveaux(etats), width="stretch", key="niveaux")
    tableau = etats[["athlete_id", "jour", "niveau_final", "acwr", "acwr_ewma", "acwr_semaine", "monotonie"]].copy()
    tableau["niveau_final"] = pd.Categorical(
        tableau["niveau_final"], ["eleve", "modere", "faible", "indetermine"], ordered=True
    )
    tableau = tableau.sort_values(["niveau_final", "athlete_id"])
    tableau["niveau_final"] = tableau["niveau_final"].astype(str).map(badge)
    d.dataframe(tableau.round(2), hide_index=True, width="stretch", height=380)
    st.caption("Dernier état connu de chaque athlète : les jours diffèrent d'un athlète à l'autre.")

# --- 2. Athlète --------------------------------------------------------------
with onglets[1]:
    etat = etats.loc[etats["athlete_id"] == athlete].iloc[0]
    dernier = int(etat["jour"])
    debut = dernier - periode
    serie = lire("SELECT * FROM indicateurs WHERE athlete_id = ? AND jour > ? ORDER BY jour", (athlete, debut))
    hebdo = lire("SELECT jour, acwr_semaine FROM indicateurs_semaine WHERE athlete_id = ? AND jour > ? "
                 "ORDER BY jour", (athlete, debut))
    ressenti = lire("SELECT jour, effort_percu, recuperation_percue, TRUE AS connu FROM charge_quotidienne "
                    "WHERE athlete_id = ? AND jour > ? ORDER BY jour", (athlete, debut))
    sommeil = lire("SELECT * FROM sommeil WHERE athlete_id = ? AND jour > ? ORDER BY jour", (athlete, debut))
    blessures = lire("SELECT jour FROM evenements WHERE athlete_id = ? AND blessure = 1 AND jour > ?",
                     (athlete, debut))["jour"].tolist()

    st.subheader(f"Athlète {athlete} : {badge(etat['niveau_final'])} (jour {dernier})")
    m = st.columns(5)
    m[0].metric("ACWR 7:28", nombre(etat["acwr"]), help="Moyenne 7 j / moyenne 28 j")
    m[1].metric("EWMA-ACWR", nombre(etat["acwr_ewma"]), help="Version pondérée : réagit plus vite")
    m[2].metric("ACWR hebdo 7:21", nombre(etat["acwr_semaine"]), help="Repli si moins de 28 jours continus")
    m[3].metric("Monotonie", nombre(etat["monotonie"]), help="Vigilance au-dessus de 2")
    m[4].metric("Contrainte", nombre(etat["contrainte"]), help="Charge 7 j x monotonie")

    profil = profils[profils["athlete_id"] == athlete]
    if not profil.empty:
        p = profil.iloc[0]
        st.caption(f"Profil FICTIF : {p['age']} ans, {p['specialite']}, objectif : {p['objectif']}, "
                   f"antécédents : {p['antecedents']}.")
    figures = [charts.courbe_charge(serie), charts.courbe_acwr(serie, hebdo)]
    for i, fig in enumerate(figures):
        for j in blessures:
            fig.add_vline(x=j, line_color="#c8372d", line_dash="dot", annotation_text="Blessure")
        st.plotly_chart(fig, width="stretch", key=f"principal_{i}")
    if pd.isna(etat["acwr"]):
        st.caption("ACWR quotidien indisponible au dernier jour (moins de 28 jours continus).")
    g, d = st.columns(2)
    g.plotly_chart(charts.courbe_monotonie(serie), width="stretch", key="monotonie")
    d.plotly_chart(charts.courbe_ressenti(ressenti), width="stretch", key="ressenti")
    if sommeil.empty:
        st.caption("Pas de sommeil pour cet athlète (jeu fictif : "
                   f"athlètes {', '.join(map(str, profils['athlete_id']))}).")
    else:
        st.plotly_chart(charts.courbe_sommeil(sommeil), width="stretch", key="sommeil")

# --- 3. Charge et blessures --------------------------------------------------
with onglets[2]:
    st.subheader("Les zones d'ACWR distinguent-elles vraiment les blessures ?")
    taux = lire("SELECT zone_semaine AS zone, COUNT(*) AS observations, SUM(blessure)::INT AS blessures "
                "FROM v_blessure_indicateurs WHERE zone_semaine <> 'indetermine' GROUP BY 1")
    taux["taux"] = 100 * taux["blessures"] / taux["observations"]
    ic = [analytics.intervalle_wilson(int(b), int(n)) for b, n in zip(taux["blessures"], taux["observations"])]
    taux["bas"], taux["haut"] = [100 * x[0] for x in ic], [100 * x[1] for x in ic]
    ordre = {z: i for i, z in enumerate(("sous_charge", "faible", "modere", "eleve"))}
    taux = taux.sort_values("zone", key=lambda s: s.map(ordre))
    st.plotly_chart(charts.barres_taux_blessure(taux), width="stretch", key="taux")
    st.warning(
        "Les taux vont de 1,2 % à 1,7 % et l'intervalle de la zone élevée recoupe tous les autres : "
        "dans ces données, l'ACWR seul distingue peu les blessures. C'est un repère de suivi, pas un prédicteur. Les observations d'un même athlète "
        "ne sont pas indépendantes : l'incertitude réelle est plus grande encore."
    )
    st.caption("Calcul sur l'ACWR hebdomadaire, connu avant l'événement. L'ACWR quotidien n'est pas "
               "utilisable ici : le jeu de données retire les 21 jours qui précèdent chaque blessure.")

# --- 4. Assistant IA ---------------------------------------------------------
EXEMPLES = [
    "Quels athlètes sont à risque élevé ?",
    f"Fais un bilan de l'athlète {athlete}",
    "Quel est le taux de blessure par zone d'ACWR ?",
    "Que faire si l'ACWR est élevé ?",
    "Comment améliorer la récupération et le sommeil ?",
]


def afficher_reponse(r: Reponse) -> None:
    for a in r.avertissements:
        st.warning(a)
    source = "Claude" if r.mode == "llm" else "mode démo"
    if r.athlete_id is None:
        st.caption(f"Question générale · réponse : {source}")
    else:
        st.markdown(f"**Athlète {r.athlete_id}, niveau d'alerte calculé :** {badge(r.niveau_alerte)} "
                    f"· *réponse : {source}*")
    st.markdown(r.diagnostic.synthese)
    blocs = [
        ("Constats", r.diagnostic.constats), ("Prévention", r.diagnostic.prevention),
        ("Leviers de progression", r.diagnostic.leviers_progression), ("Limites", r.diagnostic.limites),
    ]
    for titre, points in blocs:
        if points:
            st.markdown(f"**{titre}**\n" + "\n".join(f"- {p}" for p in points))
    if r.sql:
        with st.expander("Requête SQL et résultat"):
            st.caption(r.explication_sql)
            st.code(r.sql, language="sql")
            if r.resultat is not None:
                st.dataframe(r.resultat, hide_index=True, width="stretch")
    if r.documents:
        with st.expander("Fiches utilisées"):
            for d in r.documents:
                st.markdown(f"**{d.metadata['section']}** ({d.metadata['source']})")
                st.caption(d.page_content)


with onglets[3]:
    st.subheader("Interroger les données et les fiches")
    with st.form("question_ia"):
        choix = st.selectbox("Exemple", EXEMPLES)
        libre = st.text_input("Ou votre question")
        utiliser = st.checkbox(f"Utiliser l'athlète {athlete} comme contexte", value=False)
        envoyer = st.form_submit_button("Analyser", type="primary")
    if envoyer:
        question = libre.strip() or choix
        with st.spinner("Analyse en cours..."):
            reponse = moteur().demander(question, athlete if utiliser else None, forcer_demo)
        # session_state survit aux réexécutions : la réponse reste affichée
        st.session_state["derniere"] = (question, reponse)
    if "derniere" in st.session_state:
        question, reponse = st.session_state["derniere"]
        st.markdown(f"#### {question}")
        afficher_reponse(reponse)

# --- 5. SQL libre ------------------------------------------------------------
with onglets[4]:
    st.subheader("Requête SQL (lecture seule)")
    with st.form("sql_libre"):
        sql = st.text_area("SQL", "SELECT niveau_final, COUNT(*) AS n FROM v_dernier_etat GROUP BY ALL")
        lancer = st.form_submit_button("Exécuter")
    if lancer:
        try:
            st.dataframe(t2s.executer_sur(sql), hide_index=True, width="stretch")
        except Exception as e:
            st.error(str(e))
    with st.expander("Tables disponibles"):
        for nom, sens in t2s.TABLES.items():
            st.markdown(f"- `{nom}` : {sens}")

# --- 6. Données --------------------------------------------------------------
with onglets[5]:
    st.subheader("Qualité des données")
    st.dataframe(lire("SELECT * FROM qualite"), hide_index=True)
    rejets = lire("SELECT * FROM rejets")
    if not rejets.empty:
        st.dataframe(rejets, hide_index=True)
    st.markdown(
        "- Charge = km + surcoûts d'intensité + équivalents (musculation, sport alternatif).\n"
        "- Un jour absent est inconnu, jamais compté comme repos.\n"
        "- `-0.01` dans les ressentis = jour de repos, converti en valeur manquante.\n"
        "- **Profils et sommeil sont fictifs.**"
    )
