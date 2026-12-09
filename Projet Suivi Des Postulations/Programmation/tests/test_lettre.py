"""Tests de la lettre de motivation, avec le faux CV de test_cv.py (aucune donnée personnelle)."""

import shutil
from datetime import date

import pytest
from pydantic import ValidationError

from suivi.cv import CV
from suivi.lettre import (
    Lettre, de_ou_d, generer_lettre, lieu_et_date, nom_fichier_lettre, personnaliser,
    rendre_tex_lettre,
)
from test_cv import FAUX_CV

CV_TEST = CV.model_validate(FAUX_CV)
LETTRE = Lettre(
    entreprise="ACME & Fils",
    intitule_poste="Data Analyst",
    paragraphes=["Premier paragraphe.", "Deuxième : **+20%** de précision.", "Troisième."],
)


def test_au_moins_3_paragraphes():
    with pytest.raises(ValidationError):
        Lettre(entreprise="ACME", intitule_poste="Data Analyst", paragraphes=["Un seul."])


@pytest.mark.parametrize(
    "jour, attendu",
    [(date(2026, 12, 9), "Lyon, le 9 décembre 2026"), (date(2027, 2, 1), "Lyon, le 1er février 2027")],
)
def test_lieu_et_date(jour, attendu):
    assert lieu_et_date("Lyon, France", jour) == attendu


@pytest.mark.parametrize(
    "poste, attendu",
    [("Data Analyst", "de Data Analyst"), ("Environment Manager", "d'Environment Manager"),
     ("Ingénieur Data", "d'Ingénieur Data")],
)
def test_elision(poste, attendu):
    assert de_ou_d(poste) == attendu


def test_nom_du_fichier():
    assert nom_fichier_lettre("cand-002", "Mercato de l'emploi") == "CAND-002_Lettre_MercatoEmploi"


def test_rendu_latex():
    tex = rendre_tex_lettre(LETTRE, CV_TEST, date(2026, 12, 9))
    assert r"\textbf{ACME \& Fils}" in tex  # & échappé
    assert "alex@exemple.fr" in tex and "01 02 03 04 05" in tex  # coordonnées du CV
    assert r"\textbf{+20\%}" in tex  # syntaxe légère convertie
    assert "Objet : Candidature au poste de Data Analyst" in tex
    assert "À l'attention de" not in tex  # pas de destinataire : pas de ligne « À l'attention de »


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="Tectonic absent")
def test_pdf_cree(tmp_path):
    pdf = generer_lettre(LETTRE, CV_TEST, "lettre", tmp_path, jour=date(2026, 12, 9))
    assert pdf.read_bytes().startswith(b"%PDF")
    assert (tmp_path / "Sources LaTeX" / "lettre.tex").exists()


def test_personnaliser_remplit_les_reperes():
    modele = Lettre(
        entreprise="{entreprise}", intitule_poste="{poste}",
        paragraphes=["Candidature pour le poste {de_poste} au sein de {entreprise}.", "B.", "C."],
    )
    lettre = personnaliser(modele, "ACME", "Environment Manager")
    assert lettre.paragraphes[0] == "Candidature pour le poste d'Environment Manager au sein de ACME."
    assert (lettre.entreprise, lettre.intitule_poste) == ("ACME", "Environment Manager")
    assert modele.entreprise == "{entreprise}"  # le modèle n'est pas modifié
