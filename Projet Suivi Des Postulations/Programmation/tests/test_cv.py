"""Tests du CV « données + gabarit », avec un faux CV (aucune donnée personnelle)."""

import shutil

import pytest
from pydantic import ValidationError

from suivi.cv import CV, condenser_entreprise, generer_cv, nom_fichier_cv, rendre_tex
from suivi.latex import ErreurCompilation

FAUX_CV = {
    "nom": "Alex Martin",
    "titre": "Data Analyst",
    "contact": {
        "ville": "Lyon, France",
        "telephone": "01 02 03 04 05",
        "email": "alex@exemple.fr",
        "linkedin": "https://linkedin.com/in/alex",
        "site": "https://exemple.fr",
    },
    "profil": "Analyste passionné par l’analyse de données & la BI.",
    "experiences": [
        {
            "titre": "Data Analyst",
            "sous_titre": "ACME – Lyon",
            "dates": "2024 – 2025",
            "puces": ["Tableaux de bord : **+20%** de précision.", "*Environnement :* SQL."],
        }
    ],
    "projets": [],
    "formations": [
        {"titre": "Master MIAGE", "sous_titre": "Université", "dates": "2023 – 2025", "puces": []}
    ],
    "competences": [{"categorie": "Analyse & BI", "valeurs": ["Power BI", "SQL"]}],
    "langues": "Français, Anglais",
}


def test_cv_valide():
    cv = CV.model_validate(FAUX_CV)
    assert cv.experiences[0].puces[0].startswith("Tableaux")


def test_cle_inconnue_refusee():
    with pytest.raises(ValidationError, match="experience"):
        CV.model_validate({**FAUX_CV, "experience": []})  # faute de frappe : sans « s »


def test_competences_vides_refusees():
    donnees = {**FAUX_CV, "competences": [{"categorie": "Vide", "valeurs": []}]}
    with pytest.raises(ValidationError):
        CV.model_validate(donnees)


def test_rendu_latex():
    tex = rendre_tex(CV.model_validate(FAUX_CV))

    assert r"{\Huge \bfseries \color{primary} Alex Martin}" in tex
    assert r"pdftitle={CV Data Analyst - Alex Martin}" in tex
    assert r"\href{mailto:alex@exemple.fr}{alex@exemple.fr}" in tex
    assert r"\cventry{Data Analyst}{ACME – Lyon}{2024 – 2025}" in tex
    assert r"\item Tableaux de bord : \textbf{+20\%} de précision." in tex
    assert r"\skillrow{Analyse \& BI}{Power BI, SQL}" in tex
    assert r"\section*{Projets Data \& Portfolio}" in tex
    assert r"\VAR" not in tex and r"\BLOCK" not in tex  # tous les repères ont été remplacés
    # une formation sans puce : pas de liste vide (LaTeX refuserait un itemize vide)
    assert r"\cventry{Master MIAGE}{Université}{2023 – 2025}" + "\n\n" in tex


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="Tectonic absent")
def test_generation_complete_et_refus_d_ecraser(tmp_path):
    cv = CV.model_validate(FAUX_CV)

    pdf = generer_cv(cv, "CV test", tmp_path)

    assert pdf == tmp_path / "CV test.pdf"
    assert pdf.read_bytes().startswith(b"%PDF")
    assert (tmp_path / "Sources LaTeX" / "CV test.tex").exists()  # le .tex est rangé à part
    with pytest.raises(ErreurCompilation, match="existe déjà"):
        generer_cv(cv, "CV test", tmp_path)


@pytest.mark.parametrize(
    "entreprise, attendu",
    [
        ("LVMH", "LVMH"),
        ("Mercato de l’emploi", "MercatoEmploi"),
        ("Capgemini Technology Services SAS", "CapgeminiTechnology"),
        ("Armée de l'air et de l'espace", "ArméeAirEspace"),
        ("R&D Conseil / Groupe", "RDConseil"),
        ("SAS", "Entreprise"),  # rien d'utilisable : nom par défaut
    ],
)
def test_condenser_entreprise(entreprise, attendu):
    assert condenser_entreprise(entreprise) == attendu


def test_nom_fichier_cv():
    assert nom_fichier_cv("cand-002", "Mercato de l'emploi") == "CAND-002_CV_MercatoEmploi"
