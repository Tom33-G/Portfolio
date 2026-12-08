"""Tests de la récupération d'offres, avec de fausses pages web (aucun accès internet).

httpx.MockTransport remplace internet : au lieu d'envoyer la requête, httpx
appelle notre fonction `repondre`, qui renvoie la page qu'on veut tester.
"""

import httpx
import pytest

from suivi.recuperation import (
    RecuperationImpossible,
    nettoyer_texte,
    normaliser_url,
    recuperer_texte,
)

# 8 paragraphes différents : trafilatura supprime les paragraphes en double.
PARAGRAPHES = [
    f"Mission {n} : vous analysez les données de production, construisez des tableaux de "
    f"bord Power BI et accompagnez l'équipe {n} dans ses décisions grâce à SQL et Python."
    for n in range(1, 9)
]
PAGE_OFFRE = f"""<html><head><title>Data Analyst H/F</title></head><body>
<nav>Accueil | Connexion | Mes offres</nav>
<article><h1>Data Analyst H/F</h1>{"".join(f"<p>{p}</p>" for p in PARAGRAPHES)}</article>
<footer>Mentions légales</footer></body></html>"""


def client_factice(repondre) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(repondre), follow_redirects=True)


def test_offre_recuperee_sans_menus_ni_pied_de_page():
    client = client_factice(lambda requete: httpx.Response(200, html=PAGE_OFFRE))
    texte = recuperer_texte("https://www.hellowork.com/fr-fr/emplois/1.html", client)
    assert "tableaux de bord Power BI" in texte
    assert "Mentions légales" not in texte


def test_refus_du_site_code_429():
    client = client_factice(lambda requete: httpx.Response(429))
    with pytest.raises(RecuperationImpossible, match="429"):
        recuperer_texte("https://www.linkedin.com/jobs/view/123", client)


def test_redirection_vers_page_de_connexion():
    def repondre(requete):
        if requete.url.path == "/offre/1":
            return httpx.Response(302, headers={"Location": "https://exemple.fr/login?next=/offre/1"})
        return httpx.Response(200, html=PAGE_OFFRE)

    with pytest.raises(RecuperationImpossible, match="connexion"):
        recuperer_texte("https://exemple.fr/offre/1", client_factice(repondre))


def test_texte_trop_court():
    page = "<html><body><p>Chargement en cours...</p></body></html>"
    client = client_factice(lambda requete: httpx.Response(200, html=page))
    with pytest.raises(RecuperationImpossible, match="trop court"):
        recuperer_texte("https://exemple.fr/offre/1", client)


def test_pas_de_reseau():
    def repondre(requete):
        raise httpx.ConnectError("pas de réseau")

    with pytest.raises(RecuperationImpossible, match="connexion impossible"):
        recuperer_texte("https://exemple.fr/offre/1", client_factice(repondre))


def test_france_travail_refuse_sans_telecharger():
    def repondre(requete):
        raise AssertionError("aucune requête ne devait partir")

    with pytest.raises(RecuperationImpossible, match="JavaScript"):
        recuperer_texte(
            "https://candidat.francetravail.fr/offres/recherche/detail/9199117",
            client_factice(repondre),
        )


@pytest.mark.parametrize(
    "lien",
    [
        "https://www.linkedin.com/jobs/search-results/?currentJobId=4429830649&eBP=abc&keywords=data",
        "https://fr.linkedin.com/jobs/view/data-analyst-chez-acme-4429830649?trk=xyz",
        "https://www.linkedin.com/jobs/view/4429830649/",
    ],
)
def test_liens_linkedin_normalises(lien):
    assert normaliser_url(lien) == "https://www.linkedin.com/jobs/view/4429830649"


def test_autres_liens_inchanges():
    lien = "https://www.hellowork.com/fr-fr/emplois/1.html?utm_source=x"
    assert normaliser_url(lien) == lien


def test_nettoyage_des_espaces_et_lignes_vides():
    assert nettoyer_texte("  Data   Analyst \n\n\n\n Bordeaux  ") == "Data Analyst\n\nBordeaux"
