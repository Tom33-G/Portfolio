"""Étape 8 : tout le travail pour UNE offre, du texte de l'offre jusqu'à l'Excel.

    texte de l'offre ─► infos (Claude, 1 seule fois) ─┬─► CV adapté ──► PDF
                                                      └─► lettre adaptée ──► PDF
                                                            └─► Excel (feuilles 1 et 2)

Les commandes `adapter-cv`, `adapter-lettre` et `candidater` utilisent ces fonctions.
Elles n'affichent rien : elles RENVOIENT ce qui s'est passé, et main.py l'affiche.
"""

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from suivi.adaptation import (
    appliquer_adaptation, choisir_cv_de_base, demander_adaptation, demander_lettre, est_sur_mesure,
    verifier_lettre,
)
from suivi.config import DOSSIER_CV_GENERES, DOSSIER_LETTRES_GENEREES, FICHIER_LETTRE_PRINCIPALE
from suivi.cv import CV, charger_cv, generer_cv, nom_fichier_cv
from suivi.excel_ecriture import enregistrer_cv_cree
from suivi.excel_io import lire_candidatures
from suivi.extraction import InfosOffre, extraire_infos, vers_candidature
from suivi.lettre import Lettre, charger_lettre, generer_lettre, nom_fichier_lettre, personnaliser
from suivi.models import Candidature, OffreATraiter


@dataclass
class ResultatCV:
    pdf: Path
    cv_base: CV
    cv: CV  # le CV adapté (titre, profil, ordres)
    avertissements: list[str]


@dataclass
class ResultatLettre:
    pdf: Path
    lettre: Lettre
    avertissements: list[str]


@dataclass
class ResultatOffre:
    id: str
    infos: InfosOffre
    cv: ResultatCV
    lettre: ResultatLettre
    ligne_excel: int
    avertissements: list[str] = field(default_factory=list)


def deja_faits(id_offre: str, dossier_cv: Path = DOSSIER_CV_GENERES,
               dossier_lettres: Path = DOSSIER_LETTRES_GENEREES) -> list[Path]:
    """Les PDF déjà créés pour cet ID (CV et lettre)."""
    return sorted([*dossier_cv.glob(f"{id_offre}_CV_*.pdf"),
                   *dossier_lettres.glob(f"{id_offre}_Lettre_*.pdf")])


def preparer_ligne(offre: OffreATraiter, infos: InfosOffre, fichier_excel: Path, **champs) -> Candidature:
    """La ligne de la feuille 2 : infos de l'offre (cases vides seulement) + `champs`
    (toujours écrits, ex. date d'envoi, chemins des PDF)."""
    existante = next(
        (c for c in lire_candidatures(fichier_excel).candidatures if c.id == offre.id), None
    )
    lien = str(offre.lien_offre) if offre.lien_offre else offre.fichier_texte
    return vers_candidature(offre.id, infos, lien, existante).model_copy(update=champs)


def produire_cv(
    id_offre: str, infos: InfosOffre, texte: str, fichier_cv: Path | None = None,
    ecraser: bool = False, dossier: Path = DOSSIER_CV_GENERES, client=None,
) -> ResultatCV:
    """CV de base → proposition de Claude → vérifications → PDF."""
    cv_base = charger_cv(fichier_cv or choisir_cv_de_base(infos.intitule_poste))
    # Métier autre que Data Analyst / Data Engineer : CV sur mesure (titre + puces reformulées).
    sur_mesure = est_sur_mesure(infos.intitule_poste)
    adaptation = demander_adaptation(cv_base, texte, client, sur_mesure=sur_mesure)
    cv, avertissements = appliquer_adaptation(cv_base, adaptation)
    nom = nom_fichier_cv(id_offre, infos.entreprise_courte)
    return ResultatCV(generer_cv(cv, nom, dossier, ecraser), cv_base, cv, avertissements)


def produire_lettre(
    id_offre: str, infos: InfosOffre, texte: str, cv: CV, ecraser: bool = False,
    dossier: Path = DOSSIER_LETTRES_GENEREES, fichier_lettre: Path = FICHIER_LETTRE_PRINCIPALE,
    client=None,
) -> ResultatLettre:
    """Lettre de référence → proposition de Claude → vérifications → PDF.
    Si la proposition est refusée, la lettre de référence est gardée en entier."""
    lettre = personnaliser(charger_lettre(fichier_lettre), infos.entreprise, infos.intitule_poste)
    nouveaux = demander_lettre(cv, texte, lettre.paragraphes, client)
    problemes = verifier_lettre(nouveaux, lettre.paragraphes, cv)
    if not problemes:
        lettre = lettre.model_copy(update={"paragraphes": nouveaux})
    avertissements = [f"lettre : {p} (lettre de référence gardée)" for p in problemes]
    nom = nom_fichier_lettre(id_offre, infos.entreprise_courte)
    return ResultatLettre(generer_lettre(lettre, cv, nom, dossier, ecraser), lettre, avertissements)


def traiter_offre(
    offre: OffreATraiter, texte: str, fichier_excel: Path, ecraser: bool = False,
    dossier_cv: Path = DOSSIER_CV_GENERES, dossier_lettres: Path = DOSSIER_LETTRES_GENEREES,
    fichier_lettre: Path = FICHIER_LETTRE_PRINCIPALE, fichier_cv: Path | None = None, client=None,
) -> ResultatOffre:
    """Tout pour une offre : 3 appels à Claude, 2 PDF, 1 mise à jour de l'Excel."""
    infos = extraire_infos(texte, client)  # une seule lecture, pour le CV ET la lettre
    res_cv = produire_cv(offre.id, infos, texte, fichier_cv, ecraser, dossier_cv, client)
    # La lettre s'appuie sur le CV de BASE (tous les faits), pas sur l'ordre adapté.
    res_lettre = produire_lettre(
        offre.id, infos, texte, res_cv.cv_base, ecraser, dossier_lettres, fichier_lettre, client
    )

    candidature = preparer_ligne(
        offre, infos, fichier_excel,
        date_envoi=date.today(),  # date d'envoi = date de création
        chemin_pdf_cv=str(res_cv.pdf), chemin_pdf_lettre=str(res_lettre.pdf),
    )
    ligne = enregistrer_cv_cree(fichier_excel, candidature)
    return ResultatOffre(
        offre.id, infos, res_cv, res_lettre, ligne,
        [*res_cv.avertissements, *res_lettre.avertissements],
    )
