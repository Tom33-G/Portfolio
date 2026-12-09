"""Tests de l'adaptation du CV : les garde-fous Python, sans appeler Claude."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from suivi.adaptation import (
    AdaptationCV, appliquer_adaptation, choisir_cv_de_base, demander_adaptation,
)
from suivi.cv import CV
from test_cv import FAUX_CV  # le même faux CV que dans test_cv.py

CV_BASE = CV.model_validate(FAUX_CV)  # 1 expérience (2 puces), 1 ligne de compétences (2 valeurs)


def adaptation(**changements) -> AdaptationCV:
    """Une proposition « correcte », dont on modifie un seul point par test."""
    valeurs = {
        "titre": "Data Analyst BI",
        "profil": "Analyste BI, **+20%** de précision sur les tableaux de bord.",
        "ordre_puces_experiences": [[1, 0]],
        "ordre_competences": [[1, 0]],
    }
    return AdaptationCV(**{**valeurs, **changements})


def test_proposition_correcte_appliquee():
    cv, avertissements = appliquer_adaptation(CV_BASE, adaptation())
    assert avertissements == []
    assert cv.titre == "Data Analyst BI"
    assert cv.experiences[0].puces == ["*Environnement :* SQL.", "Tableaux de bord : **+20%** de précision."]
    assert cv.competences[0].valeurs == ["SQL", "Power BI"]
    # Ce qui n'a pas le droit de changer n'a pas changé :
    assert (cv.experiences[0].dates, cv.formations, cv.contact) == (
        CV_BASE.experiences[0].dates, CV_BASE.formations, CV_BASE.contact,
    )
    assert CV_BASE.titre == "Data Analyst"  # le CV d'origine n'est pas modifié


def test_profil_avec_chiffre_invente_refuse():
    cv, avertissements = appliquer_adaptation(CV_BASE, adaptation(profil="**+50%** de ventes."))
    assert cv.profil == CV_BASE.profil
    assert "50" in avertissements[0]


@pytest.mark.parametrize("ordre", [[0, 0], [0], [0, 1, 2], [2, 0]])  # doublon, oubli, en trop
def test_ordre_des_puces_incoherent_ignore(ordre):
    cv, avertissements = appliquer_adaptation(CV_BASE, adaptation(ordre_puces_experiences=[ordre]))
    assert cv.experiences[0].puces == CV_BASE.experiences[0].puces
    assert len(avertissements) == 1


def test_mauvais_nombre_de_lignes_de_competences_ignore():
    cv, avertissements = appliquer_adaptation(CV_BASE, adaptation(ordre_competences=[[0, 1], [0]]))
    assert cv.competences == CV_BASE.competences
    assert "compétences" in avertissements[0]


def test_titre_trop_long_refuse():
    cv, avertissements = appliquer_adaptation(CV_BASE, adaptation(titre="x" * 41))
    assert cv.titre == CV_BASE.titre and avertissements


@pytest.mark.parametrize(
    "intitule, attendu",
    [("Data Engineer H/F", "CV Data Engineer.json"), ("Ingénieur Data", "CV Data Engineer.json"),
     ("Data Analyst", "CV Data Analyst.json"), ("Chef de projet data", "CV Data Analyst.json")],
)
def test_choix_du_cv_de_base(intitule, attendu):
    assert choisir_cv_de_base(intitule, Path("base")) == Path("base") / attendu


def test_claude_recoit_le_cv_et_l_offre():
    appels = []
    faux_client = SimpleNamespace(messages=SimpleNamespace(
        parse=lambda **a: appels.append(a) or SimpleNamespace(stop_reason="end_turn", parsed_output=adaptation())
    ))
    assert demander_adaptation(CV_BASE, "Texte de l'offre", faux_client) == adaptation()
    contenu = appels[0]["messages"][0]["content"]
    assert "Alex Martin" in contenu and "Texte de l'offre" in contenu
    assert appels[0]["output_format"] is AdaptationCV
