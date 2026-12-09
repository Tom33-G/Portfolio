"""Tests des modèles Pydantic : ce qui doit passer, et ce qui doit être refusé."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from suivi.models import Candidature, EtatOffre, OffreATraiter

LIEN = "https://www.hellowork.com/fr-fr/emplois/1.html"


def offre(**surcharges):
    """Fabrique une offre valide, en remplaçant les champs passés en paramètre."""
    donnees = {"id": "CAND-001", "lien_offre": LIEN, "etat": "à traiter", "ligne_excel": 2}
    donnees.update(surcharges)
    return OffreATraiter(**donnees)


# --- ID ----------------------------------------------------------------------
def test_id_nettoye_et_mis_en_majuscules():
    assert offre(id="  cand-007 ").id == "CAND-007"


@pytest.mark.parametrize("mauvais_id", ["CAND-1", "CAND001", "OFFRE-001", "", "   ", None])
def test_id_invalide_refuse(mauvais_id):
    with pytest.raises(ValidationError, match="ID"):
        offre(id=mauvais_id)


# --- État --------------------------------------------------------------------
@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("à traiter", EtatOffre.A_TRAITER),
        ("A traiter", EtatOffre.A_TRAITER),       # sans accent, majuscule
        ("  CV CRÉÉ ", EtatOffre.CV_CREE),          # espaces et majuscules
        ("fichier texte necessaire", EtatOffre.FICHIER_TEXTE_NECESSAIRE),
    ],
)
def test_etat_tolere_accents_et_majuscules(texte, attendu):
    assert offre(etat=texte).etat is attendu


def test_etat_inconnu_refuse():
    with pytest.raises(ValidationError, match="état inconnu"):
        offre(etat="envoyé")


def test_etat_est_une_chaine_ecrivable_dans_excel():
    assert EtatOffre.CV_CREE == "cv créé"


# --- Lien / fichier texte ----------------------------------------------------
def test_url_invalide_refusee():
    with pytest.raises(ValidationError):
        offre(lien_offre="pas une url")


def test_fichier_texte_seul_accepte():
    o = offre(lien_offre=None, fichier_texte="CAND-001.txt")
    assert o.lien_offre is None and o.fichier_texte == "CAND-001.txt"


def test_ni_lien_ni_fichier_refuse():
    with pytest.raises(ValidationError, match="rien à traiter"):
        offre(lien_offre="  ", fichier_texte=None)


def test_offre_non_modifiable():
    with pytest.raises(ValidationError):
        offre().etat = EtatOffre.CV_CREE


# --- Candidature -------------------------------------------------------------
def test_candidature_minimale():
    c = Candidature(id="CAND-001", ligne_excel=2)
    assert c.entreprise is None and c.date_envoi is None


def test_candidature_convertit_date_excel_et_salaire():
    # Excel renvoie les dates sous forme de datetime à minuit, et parfois le salaire en nombre.
    c = Candidature(id="CAND-001", date_envoi=datetime(2026, 12, 4), salaire=45000, ligne_excel=2)
    assert c.date_envoi.isoformat() == "2026-12-04"
    assert c.salaire == "45000"


def test_reponse_entreprise_oui_ou_non():
    from suivi.models import Candidature
    assert Candidature(id="CAND-001", reponse_entreprise=" NON ").reponse_entreprise == "non"
    with pytest.raises(ValidationError):
        Candidature(id="CAND-001", reponse_entreprise="peut-être")
