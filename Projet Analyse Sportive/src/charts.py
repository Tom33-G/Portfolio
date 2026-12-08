"""Graphiques Plotly. Chaque fonction : DataFrame -> Figure, sans Streamlit."""
import pandas as pd
import plotly.graph_objects as go

from src import config as c

COULEURS = {
    "faible": "#2e8b57",
    "sous_charge": "#4c78a8",
    "modere": "#e0a100",
    "eleve": "#c8372d",
    "indetermine": "#8a8f98",
}
LIBELLES = {
    "faible": "Faible",
    "sous_charge": "Sous-charge",
    "modere": "Modéré",
    "eleve": "Élevé",
    "indetermine": "Indéterminé",
}


def _mise_en_page(fig: go.Figure, titre: str, y: str, x: str = "Jour (index)") -> go.Figure:
    fig.update_layout(
        title=titre, xaxis_title=x, yaxis_title=y, height=380, hovermode="x unified",
        margin=dict(l=10, r=10, t=60, b=10), legend=dict(orientation="h", y=-0.25),
    )
    return fig


def _calendrier_complet(df: pd.DataFrame) -> pd.DataFrame:
    """Ajoute les jours absents (NaN) pour que les courbes s'interrompent au lieu de relier."""
    jours = range(int(df["jour"].min()), int(df["jour"].max()) + 1)
    return df.set_index("jour").reindex(jours).rename_axis("jour").reset_index()


def courbe_charge(df: pd.DataFrame) -> go.Figure:
    d = _calendrier_complet(df)
    fig = go.Figure()
    fig.add_bar(x=d["jour"], y=d["charge"], name="Charge du jour", marker_color="#c5cedb")
    fig.add_scatter(x=d["jour"], y=d["charge_aigue"], name="Moyenne 7 j", line=dict(color="#1f6feb"))
    fig.add_scatter(
        x=d["jour"], y=d["charge_chronique"], name="Moyenne 28 j",
        line=dict(color="#333f50", dash="dash"),
    )
    return _mise_en_page(fig, "Charge d'entraînement", "Équivalents km faciles")


def courbe_acwr(df: pd.DataFrame, hebdo: pd.DataFrame) -> go.Figure:
    """ACWR classique, EWMA et hebdomadaire sur fond de zones de risque."""
    d = _calendrier_complet(df)
    haut = max(2.0, d["acwr"].max(), d["acwr_ewma"].max(), hebdo["acwr_semaine"].max())
    haut = 2.0 if pd.isna(haut) else float(haut) + 0.1
    fig = go.Figure()
    zones = [
        (0, c.SEUIL_SOUS_CHARGE, "sous_charge"),
        (c.SEUIL_SOUS_CHARGE, c.SEUIL_MODERE, "faible"),
        (c.SEUIL_MODERE, c.SEUIL_ELEVE, "modere"),
        (c.SEUIL_ELEVE, haut, "eleve"),
    ]
    for y0, y1, zone in zones:
        fig.add_hrect(
            y0=y0, y1=y1, fillcolor=COULEURS[zone], opacity=0.13, line_width=0, layer="below",
            annotation_text=LIBELLES[zone], annotation_position="top left",
        )
    fig.add_scatter(x=d["jour"], y=d["acwr"], name="ACWR classique 7:28", line=dict(color="#333f50"))
    fig.add_scatter(x=d["jour"], y=d["acwr_ewma"], name="EWMA-ACWR", line=dict(color="#1f6feb"))
    if not hebdo.empty:
        fig.add_scatter(
            x=hebdo["jour"] - 1, y=hebdo["acwr_semaine"], name="ACWR hebdo 7:21", mode="markers",
            marker=dict(size=4, color="#8a4fbf"), visible="legendonly" if df["acwr"].notna().any() else True,
        )
    fig.update_yaxes(range=[0, haut])
    return _mise_en_page(fig, "Rapport charge aiguë / chronique", "Ratio")


def courbe_monotonie(df: pd.DataFrame) -> go.Figure:
    d = _calendrier_complet(df)
    fig = go.Figure()
    fig.add_scatter(x=d["jour"], y=d["monotonie"], name="Monotonie", line=dict(color="#1f6feb"))
    fig.add_hline(y=c.SEUIL_MONOTONIE, line_dash="dash", line_color=COULEURS["modere"],
                  annotation_text="Seuil de vigilance")
    return _mise_en_page(fig, "Monotonie sur 7 jours", "Moyenne / écart-type")


def courbe_ressenti(df: pd.DataFrame) -> go.Figure:
    df = _calendrier_complet(df)
    fig = go.Figure()
    for col, nom, couleur in (
        ("effort_percu", "Effort perçu", "#c8372d"),
        ("recuperation_percue", "Récupération perçue", "#2e8b57"),
    ):
        # Moyenne 7 jours (les repos sont sans mesure) : plus lisible que le point quotidien
        y = df[col].astype(float).rolling(7, min_periods=2).mean().where(df["connu"].eq(True))
        fig.add_scatter(x=df["jour"], y=y, name=nom, line=dict(color=couleur))
    return _mise_en_page(fig, "Ressenti (moyenne 7 jours)", "Échelle 0 à 1")


def courbe_sommeil(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_bar(x=df["jour"], y=df["heures_sommeil"], name="Heures", marker_color="#9db4d6")
    fig.add_hline(y=7, line_dash="dash", line_color="#333f50", annotation_text="Repère 7 h")
    return _mise_en_page(fig, "Sommeil - DONNÉES FICTIVES", "Heures par nuit")


def barres_niveaux(df: pd.DataFrame) -> go.Figure:
    ordre = ["eleve", "modere", "faible", "indetermine"]
    n = df["niveau_final"].value_counts().reindex(ordre, fill_value=0)
    fig = go.Figure(go.Bar(
        x=n.values, y=[LIBELLES[k] for k in ordre], orientation="h", text=n.values,
        marker_color=[COULEURS[k] for k in ordre],
    ))
    fig.update_yaxes(autorange="reversed")
    return _mise_en_page(fig, "Athlètes par niveau de risque", "", "Nombre d'athlètes")


def barres_taux_blessure(df: pd.DataFrame) -> go.Figure:
    """Taux par zone avec intervalle de confiance : montre aussi l'incertitude."""
    fig = go.Figure(go.Bar(
        x=[LIBELLES[z] for z in df["zone"]], y=df["taux"],
        marker_color=[COULEURS[z] for z in df["zone"]],
        error_y=dict(type="data", symmetric=False, array=df["haut"] - df["taux"],
                     arrayminus=df["taux"] - df["bas"]),
        text=[f"{b} / {n}" for b, n in zip(df["blessures"], df["observations"])],
        textposition="inside", insidetextanchor="start",
    ))
    fig = _mise_en_page(fig, "Taux de blessure observé par zone d'ACWR hebdomadaire",
                        "Taux (%)", "Zone")
    return fig.update_layout(hovermode="closest")
