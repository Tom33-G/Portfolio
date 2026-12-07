"""Écriture sûre dans le classeur Excel.

Toute écriture passe par `classeur_en_ecriture()`, qui applique 3 protections :
1. refus si Excel a le fichier ouvert ;
2. copie de sauvegarde avant d'écrire ;
3. enregistrement « tout ou rien » (fichier temporaire, puis remplacement).
"""

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from suivi.config import (
    NOM_DOSSIER_SAUVEGARDES,
    FEUILLE_CANDIDATURES,
    FEUILLE_OFFRES,
    NB_SAUVEGARDES_GARDEES,
    excel_est_ouvert,
)
from suivi.excel_io import COLONNES_CANDIDATURES, COLONNES_OFFRES, reperer_colonnes
from suivi.models import Candidature, EtatOffre, normaliser_texte


class ExcelOuvertError(Exception):
    """Excel a le classeur ouvert : écrire maintenant risquerait de perdre des données."""


class IdIntrouvableError(Exception):
    """L'ID demandé n'existe pas dans la feuille."""


def dossier_sauvegardes_de(fichier_excel: Path) -> Path:
    """Le dossier des sauvegardes est toujours à côté du classeur : …/Sauvegardes Excel/."""
    return fichier_excel.parent / NOM_DOSSIER_SAUVEGARDES


def sauvegarder(fichier_excel: Path, dossier: Path | None = None) -> Path:
    """Copie le classeur dans `dossier` avec la date et l'heure, puis supprime les plus vieilles copies."""
    dossier = dossier or dossier_sauvegardes_de(fichier_excel)
    dossier.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
    copie = dossier / f"{fichier_excel.stem}_{horodatage}{fichier_excel.suffix}"
    shutil.copy2(fichier_excel, copie)  # copy2 garde aussi la date de modification

    # Le nom commence par la date : l'ordre alphabétique est donc l'ordre chronologique.
    copies = sorted(dossier.glob(f"{fichier_excel.stem}_*{fichier_excel.suffix}"))
    for ancienne in copies[:-NB_SAUVEGARDES_GARDEES]:
        ancienne.unlink()
    return copie


@contextmanager
def classeur_en_ecriture(
    fichier_excel: Path, dossier_sauvegardes: Path | None = None
) -> Iterator[Workbook]:
    """Ouvre le classeur pour le modifier, puis l'enregistre en sécurité.

    Utilisation :
        with classeur_en_ecriture(fichier) as classeur:
            classeur["Feuille"]["A1"] = "nouvelle valeur"
    Si une erreur survient dans le bloc `with`, rien n'est enregistré.
    """
    if excel_est_ouvert(fichier_excel):
        raise ExcelOuvertError(
            f"Excel a « {fichier_excel.name} » ouvert : ferme-le, puis relance la commande."
        )
    sauvegarder(fichier_excel, dossier_sauvegardes)

    # Pas de data_only=True ici : on doit garder les formules, pas seulement leurs résultats.
    classeur = load_workbook(fichier_excel)
    try:
        yield classeur  # ici s'exécute le code du bloc `with`
        # Arrivé ici, le bloc s'est terminé sans erreur : on enregistre.
        descripteur, temporaire = tempfile.mkstemp(suffix=".xlsx", dir=fichier_excel.parent)
        os.close(descripteur)
        try:
            classeur.save(temporaire)
            os.replace(temporaire, fichier_excel)  # remplacement instantané, jamais à moitié
        except BaseException:
            Path(temporaire).unlink(missing_ok=True)
            raise
    finally:
        classeur.close()


def mettre_a_jour_etat(
    fichier_excel: Path,
    id_offre: str,
    nouvel_etat: EtatOffre,
    dossier_sauvegardes: Path | None = None,
) -> str | None:
    """Écrit `nouvel_etat` dans la colonne Etat de la ligne `id_offre` (feuille 1).

    Renvoie l'ancien état, pour pouvoir l'afficher.
    """
    id_cherche = id_offre.strip().upper()
    with classeur_en_ecriture(fichier_excel, dossier_sauvegardes) as classeur:
        feuille = classeur[FEUILLE_OFFRES]
        colonnes = reperer_colonnes(feuille, COLONNES_OFFRES)

        for numero in range(2, feuille.max_row + 1):
            valeur_id = feuille.cell(numero, colonnes["id"]).value
            if str(valeur_id or "").strip().upper() == id_cherche:
                cellule_etat = feuille.cell(numero, colonnes["etat"])
                ancien = cellule_etat.value
                # .value : le texte exact de ta liste déroulante (ex. « cv créé »).
                cellule_etat.value = nouvel_etat.value
                return ancien

        raise IdIntrouvableError(f"ID « {id_offre} » absent de la feuille « {FEUILLE_OFFRES} »")


# Anciens en-têtes à renommer dans la feuille 2 : {ancien (normalisé) : nouveau}.
RENOMMAGES_CANDIDATURES = {"resume de l'offre": "Détails utiles"}


def _renommer_entetes(feuille: Worksheet) -> None:
    """Renomme les anciens en-têtes. Sans effet s'ils sont déjà renommés."""
    for cellule in feuille[1]:
        texte = normaliser_texte(str(cellule.value or "").replace("’", "'"))
        if texte in RENOMMAGES_CANDIDATURES:
            cellule.value = RENOMMAGES_CANDIDATURES[texte]


def _ligne_vide(feuille: Worksheet, numero: int, colonnes: dict[str, int]) -> bool:
    valeurs = (feuille.cell(numero, col).value for col in colonnes.values())
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in valeurs)


def enregistrer_candidature(
    fichier_excel: Path,
    candidature: Candidature,
    dossier_sauvegardes: Path | None = None,
) -> tuple[str, int]:
    """Crée ou complète la ligne de `candidature.id` dans la feuille 2.

    Seuls les champs renseignés (différents de None) sont écrits : une valeur
    tapée à la main dans Excel n'est jamais effacée.
    Renvoie ("créée" ou "mise à jour", numéro de ligne).
    """
    with classeur_en_ecriture(fichier_excel, dossier_sauvegardes) as classeur:
        feuille = classeur[FEUILLE_CANDIDATURES]
        _renommer_entetes(feuille)
        colonnes = reperer_colonnes(feuille, COLONNES_CANDIDATURES)

        # 1. Chercher une ligne avec le même ID ; sinon, la première ligne vide.
        ligne, action = None, "créée"
        for numero in range(2, feuille.max_row + 1):
            valeur_id = feuille.cell(numero, colonnes["id"]).value
            if str(valeur_id or "").strip().upper() == candidature.id:
                ligne, action = numero, "mise à jour"
                break
        if ligne is None:
            ligne = next(
                n for n in range(2, feuille.max_row + 2) if _ligne_vide(feuille, n, colonnes)
            )

        # 2. Écrire les champs renseignés. model_dump(exclude_none=True) donne un
        #    dictionnaire simple, sans les champs vides.
        for champ, valeur in candidature.model_dump(exclude_none=True).items():
            if champ not in colonnes:  # ex. ligne_excel : pas une colonne Excel
                continue
            cellule = feuille.cell(ligne, colonnes[champ])
            cellule.value = valeur
            if champ.startswith("date_"):
                cellule.number_format = "DD/MM/YYYY"  # affichage à la française

        return action, ligne
