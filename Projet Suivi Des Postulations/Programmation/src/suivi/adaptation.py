"""Adaptation du CV à une offre avec Claude Haiku (étape 6).

Claude ne réécrit PAS le CV. Il propose seulement :
- un titre et un profil adaptés à l'offre ;
- un nouvel ORDRE pour les puces des expériences et pour les compétences.
Python vérifie ensuite chaque proposition (`appliquer_adaptation`) : au moindre doute,
on garde le contenu d'origine. Ton parcours reste donc toujours vrai.
"""

import re
from pathlib import Path

from pydantic import BaseModel, Field

from suivi.config import DOSSIER_CV_PRINCIPAUX
from suivi.cv import CV
from suivi.extraction import demander_a_claude

LONGUEUR_MAX_TITRE = 40

CONSIGNES = """Tu adaptes un CV (au format JSON) à une offre d'emploi.
Règles strictes :
- N'invente rien : aucune expérience, compétence, chiffre, date ou diplôme absent du CV.
- titre : le titre sous le nom (court, ex. « Data Analyst »), proche de l'intitulé de
  l'offre mais cohérent avec le parcours du CV.
- profil : réécris le profil du CV (même longueur, en français) pour mettre en avant ce que
  l'offre recherche. Garde la syntaxe **gras** du CV pour 2 ou 3 mots importants.
  N'utilise que des chiffres déjà présents dans le CV.
- ordre_puces_experiences : pour chaque expérience, dans l'ordre du CV, la liste des
  numéros de ses puces (0 = première puce), de la plus utile à la moins utile pour l'offre.
  Chaque numéro apparaît une seule fois.
- ordre_competences : pour chaque ligne de compétences, dans l'ordre du CV, la liste des
  numéros de ses valeurs (0 = première), de la plus utile à la moins utile pour l'offre."""


class AdaptationCV(BaseModel):
    """Ce que Claude doit renvoyer."""

    titre: str
    profil: str
    ordre_puces_experiences: list[list[int]] = Field(description="une liste par expérience")
    ordre_competences: list[list[int]] = Field(description="une liste par ligne de compétences")


# --- Choix du CV de base -----------------------------------------------------------------
def choisir_cv_de_base(intitule_poste: str, dossier: Path = DOSSIER_CV_PRINCIPAUX) -> Path:
    """Data Engineer si l'intitulé le demande, sinon Data Analyst."""
    intitule = intitule_poste.lower()
    if "engineer" in intitule or "ingénieur" in intitule or "ingenieur" in intitule:
        return dossier / "CV Data Engineer.json"
    return dossier / "CV Data Analyst.json"


# --- Appel à Claude ----------------------------------------------------------------------
def demander_adaptation(cv: CV, texte_offre: str, client=None) -> AdaptationCV:
    contenu = f"<cv>\n{cv.model_dump_json(indent=1)}\n</cv>\n\n<offre>\n{texte_offre}\n</offre>"
    return demander_a_claude(CONSIGNES, contenu, AdaptationCV, client, max_tokens=2048)


# --- Vérification et application (sans Claude : testable facilement) ---------------------
def _nombres(texte: str) -> set[str]:
    """Tous les nombres d'un texte : « +10% sur 300 000 h » → {"10", "300", "000"}."""
    return set(re.findall(r"\d+", texte))


def _reordonner(elements: list, ordre: list[int]) -> list | None:
    """Range `elements` selon `ordre`, ou None si `ordre` n'est pas valable
    (numéro manquant, en double ou hors limites)."""
    if sorted(ordre) != list(range(len(elements))):
        return None
    return [elements[i] for i in ordre]


def appliquer_adaptation(cv: CV, adaptation: AdaptationCV) -> tuple[CV, list[str]]:
    """Renvoie (CV adapté, avertissements). Chaque proposition refusée est signalée,
    et la partie concernée du CV reste comme à l'origine."""
    avertissements = []
    modifications = {}

    # 1. Titre : court, sinon refusé.
    if 0 < len(adaptation.titre) <= LONGUEUR_MAX_TITRE:
        modifications["titre"] = adaptation.titre
    else:
        avertissements.append(f"titre refusé (vide ou trop long) : « {adaptation.titre} »")

    # 2. Profil : aucun chiffre inventé.
    inventes = _nombres(adaptation.profil) - _nombres(cv.model_dump_json())
    if inventes:
        avertissements.append(f"profil refusé : chiffres absents du CV {sorted(inventes)}")
    else:
        modifications["profil"] = adaptation.profil

    # 3. Ordre des puces de chaque expérience.
    experiences = list(cv.experiences)
    if len(adaptation.ordre_puces_experiences) != len(experiences):
        avertissements.append("ordre des puces ignoré : nombre d'expériences différent")
    else:
        for i, ordre in enumerate(adaptation.ordre_puces_experiences):
            puces = _reordonner(experiences[i].puces, ordre)
            if puces is None:
                avertissements.append(f"ordre des puces ignoré pour « {experiences[i].titre} »")
            else:
                experiences[i] = experiences[i].model_copy(update={"puces": puces})
    modifications["experiences"] = experiences

    # 4. Ordre des valeurs de chaque ligne de compétences.
    competences = list(cv.competences)
    if len(adaptation.ordre_competences) != len(competences):
        avertissements.append("ordre des compétences ignoré : nombre de lignes différent")
    else:
        for i, ordre in enumerate(adaptation.ordre_competences):
            valeurs = _reordonner(competences[i].valeurs, ordre)
            if valeurs is None:
                avertissements.append(f"ordre ignoré pour « {competences[i].categorie} »")
            else:
                competences[i] = competences[i].model_copy(update={"valeurs": valeurs})
    modifications["competences"] = competences

    # model_copy : une copie modifiée ; le CV d'origine n'est jamais touché.
    return cv.model_copy(update=modifications), avertissements
