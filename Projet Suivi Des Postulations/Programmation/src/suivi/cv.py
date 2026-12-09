"""Le CV en deux parties séparées :
- le CONTENU : un fichier JSON (« CV Principaux/CV Data Analyst.json »), validé par Pydantic ;
- la MISE EN PAGE : le gabarit LaTeX « modeles/cv.tex.j2 », rempli par Jinja2.

À l'étape 6, Claude modifiera le contenu (le JSON), jamais le LaTeX.
"""

import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field

from suivi.config import NOM_SOUS_DOSSIER_LATEX
from suivi.latex import ErreurCompilation, compiler_pdf, texte_vers_latex, url_latex

DOSSIER_MODELES = Path(__file__).parent / "modeles"


# --- Le contenu du CV (Pydantic) ----------------------------------------------------
# extra="forbid" : une clé inconnue dans le JSON (ex. « experience » sans s) est une
# erreur, au lieu d'être ignorée en silence.
class ModeleStrict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Contact(ModeleStrict):
    ville: str
    telephone: str
    email: str
    linkedin: str
    site: str  # lien affiché « GitHub » dans l'en-tête


class Entree(ModeleStrict):
    """Une expérience, un projet ou une formation."""

    titre: str  # en gras, à gauche (ex. « Alternant Data Analyst »)
    sous_titre: str  # en italique, dessous (ex. « Sabena Technics – Bordeaux »)
    dates: str  # à droite (ex. « Sept. 2023 – Oct. 2025 »)
    puces: list[str] = []


class LigneCompetences(ModeleStrict):
    categorie: str  # ex. « Analyse & BI »
    valeurs: list[str] = Field(min_length=1)  # ex. ["Power BI (DAX)", "SQL"]


class CV(ModeleStrict):
    nom: str
    titre: str  # le titre sous ton nom (ex. « Data Analyst »)
    contact: Contact
    profil: str
    experiences: list[Entree]
    projets: list[Entree]
    formations: list[Entree]
    competences: list[LigneCompetences]
    langues: str


def charger_cv(fichier_json: Path) -> CV:
    """Lit et valide un fichier JSON de CV (lève ValidationError s'il est mal formé)."""
    return CV.model_validate_json(fichier_json.read_text(encoding="utf-8"))


# --- La mise en page (Jinja2) ----------------------------------------------------------
def environnement_jinja() -> Environment:
    """Jinja2 utilise normalement {{ }} et {% %}, qui se mélangent avec les accolades
    de LaTeX. On choisit donc des repères qui ressemblent à des commandes LaTeX."""
    env = Environment(
        loader=FileSystemLoader(DOSSIER_MODELES),
        block_start_string=r"\BLOCK{",
        block_end_string="}",
        variable_start_string=r"\VAR{",
        variable_end_string="}",
        comment_start_string=r"\#{",
        comment_end_string="#}",
        trim_blocks=True,  # pas de ligne vide laissée par un \BLOCK{…}
        lstrip_blocks=True,
        undefined=StrictUndefined,  # une variable inconnue = erreur (au lieu d'un vide)
        autoescape=False,
    )
    env.filters["tex"] = texte_vers_latex  # \VAR{x|tex} : syntaxe légère → LaTeX
    env.filters["url"] = url_latex  # \VAR{x|url} : pour les liens
    return env


def rendre_tex(cv: CV) -> str:
    """Remplit le gabarit avec le contenu du CV et renvoie le code LaTeX complet."""
    return environnement_jinja().get_template("cv.tex.j2").render(cv=cv)


# --- Nom des fichiers -----------------------------------------------------------------
# Formes juridiques et mots génériques retirés du nom de l'entreprise.
_MOTS_INUTILES = {
    "sa", "sas", "sasu", "sarl", "eurl", "sca", "scop", "gie", "inc", "ltd", "llc", "gmbh",
    "group", "groupe", "holding", "france", "company", "compagnie", "société", "societe",
}
_PETITS_MOTS = {"de", "du", "des", "la", "le", "les", "l", "d", "et", "en", "and", "the", "of"}


def condenser_entreprise(nom: str, longueur_max: int = 20) -> str:
    """Nom d'entreprise compact, sans espaces, pour un nom de fichier.

    « Mercato de l'emploi » → « MercatoEmploi » ; « LVMH » → « LVMH » ;
    « Capgemini Technology Services SAS » → « CapgeminiTechnology ».
    (À l'étape 5, Claude fournit déjà un nom court : cette fonction ne fait que le nettoyer.)
    """
    nom = re.sub(r"[^\w\s-]", " ", nom.replace("&", " et ").replace("’", " ").replace("'", " "))
    mots = [m for m in nom.replace("_", " ").split() if m.casefold() not in _MOTS_INUTILES]
    # Petits mots retirés seulement en minuscules : « de » part, le « D » de « R&D » reste.
    significatifs = [m for m in mots if not (m.islower() and m in _PETITS_MOTS)] or mots
    # Majuscule au début de chaque mot, sans toucher au reste (« LVMH » reste « LVMH »).
    resultat = ""
    for mot in significatifs:
        if len(resultat) + len(mot) > longueur_max and resultat:
            break
        resultat += mot[0].upper() + mot[1:]
    return resultat[:longueur_max] or "Entreprise"


def nom_fichier_cv(id_offre: str, entreprise: str) -> str:
    """« CAND-002_CV_MercatoEmploi » (sans l'extension)."""
    return f"{id_offre.strip().upper()}_CV_{condenser_entreprise(entreprise)}"


def ecrire_et_compiler(tex: str, nom_fichier: str, dossier_sortie: Path, ecraser: bool = False) -> Path:
    """Écrit le .tex dans « <dossier_sortie>/Sources LaTeX/ », puis crée
    « <dossier_sortie>/<nom_fichier>.pdf » et renvoie son chemin. Sert au CV et à la lettre."""
    dossier_latex = dossier_sortie / NOM_SOUS_DOSSIER_LATEX
    fichier_tex = dossier_latex / f"{nom_fichier}.tex"
    fichier_pdf = dossier_sortie / f"{nom_fichier}.pdf"
    if not ecraser:
        for fichier in (fichier_tex, fichier_pdf):
            if fichier.exists():
                raise ErreurCompilation(f"« {fichier.name} » existe déjà : rien n'a été remplacé")
    dossier_latex.mkdir(parents=True, exist_ok=True)
    fichier_tex.write_text(tex, encoding="utf-8")
    return compiler_pdf(fichier_tex, dossier_sortie, ecraser=ecraser)


def generer_cv(cv: CV, nom_fichier: str, dossier_sortie: Path, ecraser: bool = False) -> Path:
    """Crée « <dossier_sortie>/<nom_fichier>.pdf » (le .tex va dans « Sources LaTeX/ »)."""
    return ecrire_et_compiler(rendre_tex(cv), nom_fichier, dossier_sortie, ecraser)
