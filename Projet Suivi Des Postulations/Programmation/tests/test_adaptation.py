"""Tests de l'adaptation du CV : les garde-fous Python, sans appeler Claude."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from suivi.adaptation import (
    AdaptationCV, AdaptationSurMesure, LettreAdaptee, appliquer_adaptation, choisir_cv_de_base,
    demander_adaptation, demander_lettre, est_sur_mesure, verifier_lettre,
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


# --- Étape 7b : la lettre de motivation ------------------------------------------------
ANCIENS = ["Chez ACME, j'ai construit des tableaux de bord Power BI pour les équipes. " * 2] * 3


def test_lettre_correcte_acceptee():
    # Un seul chiffre, et environ 10 % plus courte que la référence.
    nouveaux = [
        "Vous cherchez un profil SQL : chez ACME, j'ai gagné 20% de précision. Motivé !",
        *["Chez ACME, j'ai construit des tableaux de bord Power BI, ce qui me motive. " * 2] * 2,
    ]
    assert verifier_lettre(nouveaux, ANCIENS, CV_BASE) == []


def test_plus_d_un_chiffre_refuse():
    nouveaux = [ANCIENS[0][:-30] + " 20% en 2024.", *ANCIENS[1:]]  # deux chiffres, tous deux dans le CV
    assert verifier_lettre(nouveaux, ANCIENS, CV_BASE) == ["trop de chiffres (20, 2024) : 1 au plus"]


def test_chiffre_invente_refuse():
    nouveaux = [*ANCIENS[:2], "Chez ACME, j'ai encadré 12 personnes sur des tableaux Power BI. " * 2]
    assert "12" in verifier_lettre(nouveaux, ANCIENS, CV_BASE)[0]


def test_nombre_de_paragraphes_different_refuse():
    assert "paragraphes" in verifier_lettre(ANCIENS[:2], ANCIENS, CV_BASE)[0]


@pytest.mark.parametrize("facteur", [0.5, 1.2])  # trop courte, ou plus longue que la référence
def test_longueur_anormale_refusee(facteur):
    nouveaux = [p[: int(len(p) * facteur)] if facteur < 1 else p + p[: len(p) // 2] for p in ANCIENS]
    assert any("longueur" in pb for pb in verifier_lettre(nouveaux, ANCIENS, CV_BASE))


def test_gras_refuse():
    assert verifier_lettre(["**SQL** " + ANCIENS[0], *ANCIENS[1:]], ANCIENS, CV_BASE)


def test_claude_recoit_cv_offre_et_lettre():
    appels = []
    reponse = SimpleNamespace(stop_reason="end_turn", parsed_output=LettreAdaptee(paragraphes=["A", "B", "C"]))
    faux_client = SimpleNamespace(messages=SimpleNamespace(parse=lambda **a: appels.append(a) or reponse))
    assert demander_lettre(CV_BASE, "Offre cloud", ["P1", "P2", "P3"], faux_client) == ["A", "B", "C"]
    contenu = appels[0]["messages"][0]["content"]
    assert "Alex Martin" in contenu and "Offre cloud" in contenu and "[Paragraphe 2]\nP2" in contenu


# --- CV sur mesure (métier autre que Data Analyst / Data Engineer) ------------------------
@pytest.mark.parametrize(
    "intitule, attendu",
    [("Ingenieur Data H/F", True), ("Chef de projet BI", True),
     ("Data Analyst H/F", False), ("Senior Data Engineer", False)],
)
def test_est_sur_mesure(intitule, attendu):
    assert est_sur_mesure(intitule) is attendu


def sur_mesure(puces) -> AdaptationSurMesure:
    return AdaptationSurMesure(
        titre="Ingénieur Data", profil="Profil adapté.", ordre_puces_experiences=[[0, 1]],
        ordre_competences=[[0, 1]], puces_experiences=[puces], puces_projets=[],
    )


def test_puces_reformulees_acceptees():
    puces = ["Tableaux de bord fiables : **+20%** de précision.", "*Environnement :* SQL (BI)."]
    cv, avertissements = appliquer_adaptation(CV_BASE, sur_mesure(puces))
    assert avertissements == []
    assert cv.titre == "Ingénieur Data"
    assert cv.experiences[0].puces == puces


def test_puce_qui_change_un_chiffre_refusee_seule():
    puces = ["Tableaux de bord : **+30%** de précision.", "*Environnement :* SQL (BI)."]
    cv, avertissements = appliquer_adaptation(CV_BASE, sur_mesure(puces))
    assert cv.experiences[0].puces[0] == CV_BASE.experiences[0].puces[0]  # chiffre changé : refusée
    assert cv.experiences[0].puces[1] == puces[1]  # l'autre est gardée
    assert len(avertissements) == 1


def test_puce_qui_perd_le_gras_refusee():
    puces = ["Tableaux de bord : +20% de précision.", "*Environnement :* SQL."]
    cv, _ = appliquer_adaptation(CV_BASE, sur_mesure(puces))
    assert cv.experiences[0].puces[0] == CV_BASE.experiences[0].puces[0]


def test_mauvais_nombre_de_puces_ignore():
    cv, avertissements = appliquer_adaptation(CV_BASE, sur_mesure(["Une seule puce."]))
    assert cv.experiences[0].puces == CV_BASE.experiences[0].puces
    assert "nombre de puces" in avertissements[0]


def test_sur_mesure_demande_le_bon_formulaire():
    appels = []
    reponse = SimpleNamespace(stop_reason="end_turn", parsed_output=sur_mesure(["a", "b"]))
    faux_client = SimpleNamespace(messages=SimpleNamespace(parse=lambda **a: appels.append(a) or reponse))
    demander_adaptation(CV_BASE, "Offre", faux_client, sur_mesure=True)
    assert appels[0]["output_format"] is AdaptationSurMesure
    assert "sur mesure" in appels[0]["system"]
