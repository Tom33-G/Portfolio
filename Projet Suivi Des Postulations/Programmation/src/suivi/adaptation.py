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
from suivi.models import normaliser_texte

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


# En plus, pour un métier qui n'est ni Data Analyst ni Data Engineer : CV « sur mesure ».
CONSIGNES_SUR_MESURE = """
Ce poste n'est PAS un poste classique de Data Analyst ou de Data Engineer :
adapte le CV sur mesure, pour valoriser le profil au mieux pour CE métier.
- titre : le nom du métier de l'offre, court, sans « H/F », sans niveau ni contrat
  (ex. « Ingenieur Data H/F - CDI » → « Ingénieur Data »).
- profil : présente le candidat pour ce métier précis, avec le vocabulaire de l'offre.
- puces_experiences : pour chaque expérience, dans l'ordre du CV, ses puces REFORMULÉES
  (même nombre, même ordre que dans le CV) pour mettre en avant ce qui sert l'offre.
- puces_projets : pareil pour chaque projet.
Pour ces reformulations : mêmes faits, EXACTEMENT les mêmes chiffres, garde la syntaxe
**gras**, *italique* et [texte](lien) ; aucun outil ni compétence absents du CV."""


class AdaptationCV(BaseModel):
    """Ce que Claude doit renvoyer (métier classique : Data Analyst ou Data Engineer)."""

    titre: str
    profil: str
    ordre_puces_experiences: list[list[int]] = Field(description="une liste par expérience")
    ordre_competences: list[list[int]] = Field(description="une liste par ligne de compétences")


class AdaptationSurMesure(AdaptationCV):
    """Pour les autres métiers : en plus, les puces reformulées."""

    puces_experiences: list[list[str]] = Field(description="une liste de puces par expérience")
    puces_projets: list[list[str]] = Field(description="une liste de puces par projet")


METIERS_CLASSIQUES = ("data analyst", "data engineer")


def est_sur_mesure(intitule_poste: str) -> bool:
    """Vrai si le métier n'est ni Data Analyst ni Data Engineer (ex. « Ingénieur Data »)."""
    return not any(m in normaliser_texte(intitule_poste) for m in METIERS_CLASSIQUES)


# --- Choix du CV de base -----------------------------------------------------------------
def choisir_cv_de_base(intitule_poste: str, dossier: Path = DOSSIER_CV_PRINCIPAUX) -> Path:
    """Data Engineer si l'intitulé le demande, sinon Data Analyst."""
    intitule = intitule_poste.lower()
    if "engineer" in intitule or "ingénieur" in intitule or "ingenieur" in intitule:
        return dossier / "CV Data Engineer.json"
    return dossier / "CV Data Analyst.json"


# --- Appel à Claude ----------------------------------------------------------------------
def demander_adaptation(
    cv: CV, texte_offre: str, client=None, sur_mesure: bool = False
) -> AdaptationCV:
    contenu = f"<cv>\n{cv.model_dump_json(indent=1)}\n</cv>\n\n<offre>\n{texte_offre}\n</offre>"
    if sur_mesure:
        return demander_a_claude(
            CONSIGNES + CONSIGNES_SUR_MESURE, contenu, AdaptationSurMesure, client, max_tokens=4096
        )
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


def _puce_acceptable(nouvelle: str, ancienne: str) -> bool:
    """Une puce reformulée garde les mêmes chiffres, la même mise en forme
    et une longueur proche (pour que le CV tienne toujours sur une page)."""
    return (
        _nombres(nouvelle) == _nombres(ancienne)
        and all(nouvelle.count(m) == ancienne.count(m) for m in ("**", "](", "__", "^{"))
        and 0.6 * len(ancienne) <= len(nouvelle) <= 1.3 * len(ancienne)
    )


def _reformuler(entrees: list, propositions: list[list[str]], section: str):
    """Remplace chaque puce par sa reformulation, si elle est acceptable.
    Renvoie (entrées, avertissements). Une puce refusée reste comme à l'origine."""
    if len(propositions) != len(entrees):
        return list(entrees), [f"reformulation des {section} ignorée : nombre différent"]
    resultat, avertissements = [], []
    for entree, nouvelles in zip(entrees, propositions):
        if len(nouvelles) != len(entree.puces):
            avertissements.append(f"reformulation ignorée pour « {entree.titre} » : nombre de puces différent")
            resultat.append(entree)
            continue
        puces = []
        for nouvelle, ancienne in zip(nouvelles, entree.puces):
            if _puce_acceptable(nouvelle, ancienne):
                puces.append(nouvelle)
            else:
                puces.append(ancienne)
                avertissements.append(f"puce gardée telle quelle dans « {entree.titre} »")
        resultat.append(entree.model_copy(update={"puces": puces}))
    return resultat, avertissements


def appliquer_adaptation(cv: CV, adaptation: AdaptationCV) -> tuple[CV, list[str]]:
    """Renvoie (CV adapté, avertissements). Chaque proposition refusée est signalée,
    et la partie concernée du CV reste comme à l'origine."""
    avertissements = []
    modifications = {}
    cv_origine = cv

    # 0. CV sur mesure : les puces reformulées d'abord (dans l'ordre du CV), l'ordre ensuite.
    if isinstance(adaptation, AdaptationSurMesure):
        experiences, a1 = _reformuler(cv.experiences, adaptation.puces_experiences, "expériences")
        projets, a2 = _reformuler(cv.projets, adaptation.puces_projets, "projets")
        cv = cv.model_copy(update={"experiences": experiences, "projets": projets})
        modifications["projets"] = projets
        avertissements += a1 + a2

    # 1. Titre : court, sinon refusé.
    if 0 < len(adaptation.titre) <= LONGUEUR_MAX_TITRE:
        modifications["titre"] = adaptation.titre
    else:
        avertissements.append(f"titre refusé (vide ou trop long) : « {adaptation.titre} »")

    # 2. Profil : aucun chiffre inventé.
    inventes = _nombres(adaptation.profil) - _nombres(cv_origine.model_dump_json())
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
    return cv_origine.model_copy(update={**modifications}), avertissements


# --- Étape 7b : la lettre de motivation ------------------------------------------------
CONSIGNES_LETTRE = """Tu adaptes une lettre de motivation à une offre d'emploi.
Tu reçois le CV (JSON), l'offre et la lettre de référence (une liste de paragraphes).
Tu renvoies la lettre complète, avec le même nombre de paragraphes.

Le lecteur est un recruteur RH, pas un expert technique : langage simple et clair,
phrases courtes, en bon français courant.
- Pas de jargon ni d'anglicisme, même s'ils sont dans l'offre : reformule-les en mots
  simples (ex. « practice Data » → « pôle Data » ou « équipe Data » ; « delivery » →
  « livraison des projets » ; « stakeholders » → « interlocuteurs »).
- Seuls les noms d'outils restent tels quels (Excel, Power BI, SQL, Python…). Il a déjà le CV sous les yeux : la lettre
parle surtout de MOTIVATION (pourquoi ce poste, cette entreprise, ces missions).

Le 2e paragraphe (l'expérience) est le plus important : réécris-le entièrement.
- Rappelle simplement ce que l'offre recherche (2 ou 3 attentes principales).
- Pour chaque attente, dis simplement que tu as déjà travaillé dessus, en nommant où :
  l'expérience professionnelle (ex. Excel, Power BI, VBA → l'alternance chez Sabena Technics)
  ou un projet personnel (ex. cloud, BigQuery → le projet qui utilise le cloud).
- Ne recopie pas les résultats chiffrés du CV : AU PLUS UN chiffre dans toute la lettre.

Les autres paragraphes : garde leur rôle, leur ton et leurs tournures, mais adapte-les
pour que toute la lettre soit cohérente avec l'offre (secteur, missions, entreprise).
Retire ce qui ne correspond pas à l'offre (ex. l'environnement si l'offre n'en parle pas).
Le 1er paragraphe cite le poste et l'entreprise.

Règles strictes pour toute la lettre :
- N'utilise QUE des faits présents dans le CV : aucune compétence, outil, chiffre,
  entreprise ou diplôme absent du CV. Si l'offre demande quelque chose d'absent, n'en parle pas.
- Longueur totale : environ 10 % de moins que la lettre de référence.
- En français, à la première personne, sans gras, sans liste, sans lien.
- Pas de formule d'appel (« Madame, Monsieur ») ni de formule de politesse finale :
  elles sont ajoutées automatiquement."""


class LettreAdaptee(BaseModel):
    paragraphes: list[str] = Field(description="les paragraphes de la lettre, dans l'ordre")


def demander_lettre(cv: CV, texte_offre: str, paragraphes: list[str], client=None) -> list[str]:
    reference = "\n\n".join(f"[Paragraphe {i}]\n{p}" for i, p in enumerate(paragraphes, 1))
    contenu = (
        f"<cv>\n{cv.model_dump_json(indent=1)}\n</cv>\n\n<offre>\n{texte_offre}\n</offre>\n\n"
        f"<lettre_de_reference>\n{reference}\n</lettre_de_reference>"
    )
    return demander_a_claude(CONSIGNES_LETTRE, contenu, LettreAdaptee, client, max_tokens=3000).paragraphes


NB_CHIFFRES_MAX_LETTRE = 1  # le recruteur a déjà les chiffres sous les yeux, dans le CV
LONGUEUR_LETTRE = (0.65, 1.0)  # par rapport à la référence (cible demandée : environ 0,9)


def verifier_lettre(nouveaux: list[str], anciens: list[str], cv: CV) -> list[str]:
    """Renvoie la liste des problèmes (vide si la lettre est acceptable)."""
    problemes = []
    if len(nouveaux) != len(anciens):
        problemes.append(f"{len(nouveaux)} paragraphes au lieu de {len(anciens)}")
    texte, reference = " ".join(nouveaux), " ".join(anciens)
    inventes = _nombres(texte) - _nombres(cv.model_dump_json()) - _nombres(reference)
    if inventes:
        problemes.append(f"chiffres absents du CV {sorted(inventes)}")
    # « 1,5 M€ » ou « +10% » comptent pour un seul chiffre.
    chiffres = re.findall(r"\d+(?:[.,]\d+)?", texte)
    if len(chiffres) > NB_CHIFFRES_MAX_LETTRE:
        problemes.append(f"trop de chiffres ({', '.join(chiffres)}) : {NB_CHIFFRES_MAX_LETTRE} au plus")
    minimum, maximum = LONGUEUR_LETTRE
    if not minimum * len(reference) <= len(texte) <= maximum * len(reference):
        problemes.append(
            f"longueur anormale ({len(texte)} caractères, attendu environ {int(0.9 * len(reference))})"
        )
    if "**" in texte or "](" in texte:
        problemes.append("mise en forme (gras ou lien) interdite dans la lettre")
    return problemes
