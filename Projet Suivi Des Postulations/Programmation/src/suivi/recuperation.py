"""Récupération du texte d'une offre d'emploi à partir de son lien.

Deux bibliothèques :
- httpx télécharge la page (comme un navigateur, mais sans exécuter le JavaScript) ;
- trafilatura extrait le texte principal de la page (sans menus, pubs ni pied de page).

Règle d'or : dans le doute, on refuse. Un texte manquant vaut mieux qu'un CV
adapté à la mauvaise offre.
"""

import re
import warnings
from urllib.parse import parse_qs, urlparse

import httpx

# trafilatura importe un module de proxy (SOCKS) qu'on n'utilise pas : on masque son avertissement.
warnings.filterwarnings("ignore", message="SOCKS support in urllib3")
import trafilatura  # noqa: E402  (importé après le filtre, volontairement)

# Sans ces en-têtes, beaucoup de sites refusent directement les scripts.
ENTETES_NAVIGATEUR = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9",
}

# Sites dont l'offre est chargée par JavaScript : le texte n'est pas dans la page.
SITES_NON_LISIBLES = {"candidat.francetravail.fr"}

# Mots qui, dans l'adresse finale, indiquent une redirection vers une page de connexion.
MOTS_CONNEXION = ("login", "signin", "authwall", "connexion", "authentification")

NB_CARACTERES_MINIMUM = 800  # en dessous, ce n'est pas une offre complète


class RecuperationImpossible(Exception):
    """Le texte de l'offre n'a pas pu être récupéré. Le message donne la raison."""


def normaliser_url(url: str) -> str:
    """Réécrit les liens LinkedIn vers la page publique de l'offre.

    « linkedin.com/jobs/search-results/?currentJobId=123… » devient
    « https://www.linkedin.com/jobs/view/123 », lisible sans compte.
    """
    adresse = urlparse(url)
    if adresse.netloc.endswith("linkedin.com"):
        id_offre = parse_qs(adresse.query).get("currentJobId", [None])[0]
        if id_offre is None:
            trouve = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", adresse.path)
            id_offre = trouve.group(1) if trouve else None
        if id_offre:
            return f"https://www.linkedin.com/jobs/view/{id_offre}"
    return url


def nettoyer_texte(texte: str) -> str:
    """Enlève les espaces en trop et les lignes vides répétées."""
    lignes = [" ".join(ligne.split()) for ligne in texte.splitlines()]
    texte = "\n".join(lignes)
    return re.sub(r"\n{3,}", "\n\n", texte).strip()


def recuperer_texte(url: str, client: httpx.Client | None = None) -> str:
    """Télécharge la page de l'offre et renvoie son texte.

    Lève RecuperationImpossible si la page est bloquée, protégée ou inexploitable.
    `client` permet aux tests de fournir de fausses pages (sans internet).
    """
    url = normaliser_url(url)
    site = urlparse(url).netloc
    if site in SITES_NON_LISIBLES:
        raise RecuperationImpossible(f"{site} charge l'offre par JavaScript : texte illisible")

    if client is None:  # cas normal : on ouvre une connexion, refermée à la fin du `with`
        with httpx.Client(headers=ENTETES_NAVIGATEUR, follow_redirects=True, timeout=20) as client:
            return recuperer_texte(url, client)

    try:
        reponse = client.get(url)
    except httpx.HTTPError as erreur:  # pas de réseau, délai dépassé, adresse inconnue…
        raise RecuperationImpossible(f"connexion impossible ({type(erreur).__name__})") from erreur

    if reponse.status_code >= 400:  # 403 interdit, 404 introuvable, 429 trop de requêtes…
        raise RecuperationImpossible(f"le site refuse la demande (code HTTP {reponse.status_code})")

    adresse_finale = str(reponse.url).lower()
    if any(mot in adresse_finale for mot in MOTS_CONNEXION):
        raise RecuperationImpossible("le site redirige vers une page de connexion")

    texte = nettoyer_texte(trafilatura.extract(reponse.text, favor_recall=True) or "")
    if len(texte) < NB_CARACTERES_MINIMUM:
        raise RecuperationImpossible(
            f"texte trop court ({len(texte)} caractères) : page vide, bloquée ou expirée"
        )
    return texte
