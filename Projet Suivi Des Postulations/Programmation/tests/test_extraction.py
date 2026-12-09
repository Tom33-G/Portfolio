"""Tests de l'extraction, avec un FAUX client : aucun appel réseau, aucun crédit dépensé."""

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from suivi.extraction import (
    ErreurExtraction, InfosOffre, extraire_infos, formater_effectif, site_depuis_lien,
    vers_candidature,
)
from suivi.models import Candidature

INFOS = InfosOffre(
    entreprise="Louis Vuitton Malletier", entreprise_courte="LVMH",
    intitule_poste="Data Analyst", lieu="Paris", salaire=None, application="LinkedIn",
    mots_cles=["SQL", "Power BI"], resume="Analyse des ventes. Création de tableaux de bord.",
)


class FauxClient:
    """Imite `anthropic.Anthropic` : client.messages.parse(...) renvoie une réponse fixée."""

    def __init__(self, reponse=None, erreur=None):
        self.appels = []  # garde les arguments reçus, pour les vérifier
        self.messages = SimpleNamespace(parse=self._parse)
        self._reponse, self._erreur = reponse, erreur

    def _parse(self, **arguments):
        self.appels.append(arguments)
        if self._erreur:
            raise self._erreur
        return self._reponse


def reponse(stop_reason="end_turn", parsed_output=INFOS):
    return SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed_output)


def test_extraction_reussie_et_reglages_economiques():
    client = FauxClient(reponse())
    assert extraire_infos("Texte de l'offre", client) == INFOS

    appel = client.appels[0]
    assert appel["model"] == "claude-haiku-5-5"
    assert appel["thinking"] == {"type": "disabled"}
    assert appel["output_format"] is InfosOffre
    assert appel["messages"][0]["content"] == "Texte de l'offre"  # texte envoyé en entier


@pytest.mark.parametrize(
    "stop_reason, parsed_output, message",
    [("refusal", None, "refusé"), ("max_tokens", None, "coupée"), ("end_turn", None, "vide")],
)
def test_reponse_inutilisable(stop_reason, parsed_output, message):
    with pytest.raises(ErreurExtraction, match=message):
        extraire_infos("x", FauxClient(reponse(stop_reason, parsed_output)))


def test_erreurs_api_traduites():
    requete = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    trop = anthropic.RateLimitError("429", response=httpx.Response(429, request=requete), body=None)
    with pytest.raises(ErreurExtraction, match="trop de requêtes"):
        extraire_infos("x", FauxClient(erreur=trop))
    with pytest.raises(ErreurExtraction, match="connexion"):
        extraire_infos("x", FauxClient(erreur=anthropic.APIConnectionError(request=requete)))


# --- Étape 5b : vers la feuille 2 --------------------------------------------------
def test_nouvelle_candidature_tout_rempli():
    c = vers_candidature("CAND-002", INFOS, "https://exemple.fr/offre")
    assert c.entreprise == "Louis Vuitton Malletier"
    assert c.intitule_poste == "Data Analyst"
    assert c.salaire is None  # absent de l'offre : rien n'est inventé
    assert c.details_utiles.endswith("Mots-clés : SQL, Power BI")
    assert c.date_envoi is None  # la date viendra avec la création du CV (étape 6)


def test_cases_deja_remplies_jamais_remplacees():
    existante = Candidature(id="CAND-002", lieu="Bordeaux (télétravail)", details_utiles="Ma note")
    c = vers_candidature("CAND-002", INFOS, None, existante)
    assert c.lieu is None and c.details_utiles is None  # None = « ne pas toucher à la case »
    assert c.entreprise == "Louis Vuitton Malletier"  # case vide : remplie


@pytest.mark.parametrize(
    "lien, site",
    [
        ("https://www.hellowork.com/fr-fr/emplois/1.html", "HelloWork"),
        ("https://fr.linkedin.com/jobs/view/42", "LinkedIn"),
        ("https://inconnu.fr/offre", None),
        (None, None),
    ],
)
def test_site_depuis_lien(lien, site):
    assert site_depuis_lien(lien) == site


def test_site_lu_dans_le_lien_plutot_que_par_claude():
    c = vers_candidature("CAND-002", INFOS, "https://www.hellowork.com/fr-fr/emplois/1.html")
    assert c.application == "HelloWork"  # INFOS disait « LinkedIn »


def test_lien_toujours_reecrit_meme_si_deja_rempli():
    existante = Candidature(id="CAND-002", lien_offre="https://ancien.fr")
    assert vers_candidature("CAND-002", INFOS, "https://nouveau.fr", existante).lien_offre == "https://nouveau.fr"


# --- Nombre de salariés -------------------------------------------------------------------
@pytest.mark.parametrize(
    "minimum, maximum, attendu",
    [
        (1000, 5000, "1k-5k"),
        (10, 50, "10-50"),
        (250, 1500, "250-1,5k"),
        (50000, None, "50k+"),
        (9000, 9000, "9k"),
        (None, 100, "< 100"),
        (None, None, None),
    ],
)
def test_formater_effectif(minimum, maximum, attendu):
    assert formater_effectif(minimum, maximum) == attendu


def test_colonne_entreprise_avec_effectif():
    infos = INFOS.model_copy(update={"effectif_min": 40000, "effectif_max": 50000})
    assert vers_candidature("CAND-002", infos, None).entreprise == "Louis Vuitton Malletier (40k-50k)"
    assert vers_candidature("CAND-002", INFOS, None).entreprise == "Louis Vuitton Malletier"  # inconnu
