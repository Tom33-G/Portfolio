"""Extraction des informations d'une offre avec Claude Haiku (étape 5).

On envoie le texte de l'offre à Claude et on lui demande de remplir un « formulaire »
Pydantic (`InfosOffre`). Le SDK transforme ce modèle en schéma JSON : la réponse
respecte forcément ce format, et arrive déjà validée dans `reponse.parsed_output`.
"""

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from suivi.config import DOSSIER_PROGRAMMATION
from suivi.models import Candidature

MODELE = "claude-haiku-5-5"  # le moins cher ; suffisant pour une extraction simple
MAX_TOKENS = 1024  # la réponse fait ~200 tokens : ce plafond évite toute surprise

CONSIGNES = """Tu lis une offre d'emploi et tu en extrais des informations factuelles.
Règles :
- Recopie uniquement ce qui est écrit dans l'offre, n'invente rien.
- Si une information est absente, mets null.
- entreprise_courte : le nom court et usuel de l'entreprise, sans espace, pour un nom
  de fichier (ex. « Louis Vuitton Malletier » → « LVMH », « Société Générale » →
  « SocieteGenerale », « Capgemini Technology Services » → « Capgemini »).
- application : le site où l'offre est publiée (LinkedIn, HelloWork, Welcome to the Jungle…).
- mots_cles : 5 à 10 compétences ou outils demandés (ex. « SQL », « Power BI »).
- resume : 2 phrases en français sur les missions principales.
- effectif_min / effectif_max : la fourchette du nombre de salariés de l'entreprise
  (ex. 1000 et 5000). Prends-la dans l'offre ; sinon, si l'entreprise est connue, donne
  ton estimation. Si l'offre passe par un cabinet de recrutement sans nommer le client,
  c'est le cabinet. Si tu ne sais pas, mets null aux deux."""


class InfosOffre(BaseModel):
    """Ce que Claude doit renvoyer. Les descriptions sont envoyées à Claude avec le schéma."""

    entreprise: str = Field(description="nom complet de l'entreprise")
    entreprise_courte: str = Field(description="nom court sans espace, pour un nom de fichier")
    intitule_poste: str = Field(description="intitulé du poste, sans « H/F »")
    lieu: str | None = Field(description="ville ou région")
    salaire: str | None = Field(description="salaire tel qu'écrit dans l'offre")
    application: str | None = Field(description="site de publication de l'offre")
    mots_cles: list[str]
    resume: str
    effectif_min: int | None = Field(default=None, description="nombre de salariés, bas de la fourchette")
    effectif_max: int | None = Field(default=None, description="nombre de salariés, haut de la fourchette")


class ErreurExtraction(Exception):
    """L'appel à Claude a échoué ; le message explique pourquoi."""


def creer_client() -> anthropic.Anthropic:
    """Lit la clé dans Programmation/.env, puis crée le client Anthropic."""
    load_dotenv(DOSSIER_PROGRAMMATION / ".env")
    try:
        return anthropic.Anthropic()  # lit ANTHROPIC_API_KEY ; 2 nouvelles tentatives par défaut
    except anthropic.AnthropicError as erreur:
        raise ErreurExtraction("clé absente : remplis ANTHROPIC_API_KEY dans Programmation/.env") from erreur


def demander_a_claude(consignes: str, contenu: str, format_reponse, client=None,
                      max_tokens: int = MAX_TOKENS):
    """Envoie `contenu` à Claude Haiku et renvoie sa réponse au format Pydantic demandé.

    Fonction commune aux étapes 5 (extraction) et 6 (adaptation du CV).
    `client` permet aux tests de passer un faux client (aucun appel réseau, aucun coût).
    """
    client = client or creer_client()
    try:
        reponse = client.messages.parse(
            model=MODELE,
            max_tokens=max_tokens,
            system=consignes,
            messages=[{"role": "user", "content": contenu}],
            thinking={"type": "disabled"},  # pas de réflexion : tâche simple, moins de tokens
            output_config={"effort": "low"},  # effort minimal, pour la même raison
            output_format=format_reponse,  # la réponse doit suivre ce modèle Pydantic
        )
    # De la plus précise à la plus générale : la première qui correspond est utilisée.
    except anthropic.AuthenticationError as erreur:
        raise ErreurExtraction("clé API refusée : vérifie Programmation/.env") from erreur
    except anthropic.RateLimitError as erreur:
        raise ErreurExtraction("trop de requêtes : réessaie dans une minute") from erreur
    except anthropic.APIStatusError as erreur:
        raise ErreurExtraction(f"erreur de l'API ({erreur.status_code}) : {erreur.message}") from erreur
    except anthropic.APIConnectionError as erreur:
        raise ErreurExtraction("pas de connexion à l'API : vérifie Internet") from erreur

    if reponse.stop_reason == "refusal":
        raise ErreurExtraction("Claude a refusé de traiter ce texte")
    if reponse.stop_reason == "max_tokens":
        raise ErreurExtraction("réponse coupée (max_tokens atteint)")
    if reponse.parsed_output is None:
        raise ErreurExtraction("réponse vide ou illisible")
    return reponse.parsed_output


def extraire_infos(texte_offre: str, client: anthropic.Anthropic | None = None) -> InfosOffre:
    """Envoie l'offre à Claude Haiku et renvoie les informations validées."""
    return demander_a_claude(CONSIGNES, texte_offre, InfosOffre, client)


# --- Étape 5b : des infos extraites vers une ligne de la feuille 2 ----------------------
# Le site se lit dans l'adresse de l'offre : plus sûr que de le demander à Claude.
SITES = {
    "hellowork": "HelloWork", "linkedin": "LinkedIn", "welcometothejungle": "Welcome to the Jungle",
    "indeed": "Indeed", "francetravail": "France Travail", "apec": "APEC", "jobteaser": "JobTeaser",
}


def site_depuis_lien(lien: str | None) -> str | None:
    """« https://www.hellowork.com/… » → « HelloWork » ; None si le site est inconnu."""
    return next((nom for cle, nom in SITES.items() if cle in (lien or "").lower()), None)

def _en_k(nombre: int) -> str:
    """9000 → « 9k », 1500 → « 1,5k », 250 → « 250 »."""
    if nombre < 1000:
        return str(nombre)
    return f"{nombre / 1000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "k"


def formater_effectif(minimum: int | None, maximum: int | None) -> str | None:
    """(1000, 5000) → « 1k-5k » ; (50000, None) → « 50k+ » ; (None, None) → None."""
    if minimum and maximum and minimum != maximum:
        return f"{_en_k(minimum)}-{_en_k(maximum)}"
    if minimum and maximum:
        return _en_k(minimum)
    if minimum:
        return f"{_en_k(minimum)}+"
    if maximum:
        return f"< {_en_k(maximum)}"
    return None


def entreprise_avec_effectif(infos: InfosOffre) -> str:
    """« Randstad (40k-50k) », ou juste « Randstad » si l'effectif est inconnu."""
    effectif = formater_effectif(infos.effectif_min, infos.effectif_max)
    return f"{infos.entreprise} ({effectif})" if effectif else infos.entreprise


def vers_candidature(
    id_offre: str, infos: InfosOffre, lien_offre: str | None, existante: Candidature | None = None
) -> Candidature:
    """Prépare la ligne de la feuille 2. Si la ligne existe déjà, seules ses cases VIDES
    sont remplies : ce que tu as tapé à la main n'est jamais remplacé."""
    details = f"{infos.resume}\nMots-clés : {', '.join(infos.mots_cles)}"
    proposition = {
        "intitule_poste": infos.intitule_poste,
        "entreprise": entreprise_avec_effectif(infos),  # ex. « Randstad (40k-50k) »
        "lieu": infos.lieu,
        "salaire": infos.salaire,
        "application": site_depuis_lien(lien_offre) or infos.application,
        "lien_offre": lien_offre,
        "details_utiles": details,
    }
    if existante is not None:
        # On enlève (None) chaque champ déjà rempli dans l'Excel. Sauf le lien : il vient
        # de la feuille 1, on le réécrit toujours (pour qu'il soit au format « Lien Candidature »).
        proposition = {
            champ: (None if champ != "lien_offre" and getattr(existante, champ) not in (None, "")
                    else valeur)
            for champ, valeur in proposition.items()
        }
    return Candidature(id=id_offre, **proposition)
