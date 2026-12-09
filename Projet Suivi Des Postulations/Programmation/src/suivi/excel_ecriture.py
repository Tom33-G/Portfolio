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
from copy import copy
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from suivi.config import (
    NOM_DOSSIER_SAUVEGARDES,
    FEUILLE_CANDIDATURES,
    FEUILLE_OFFRES,
    NB_SAUVEGARDES_GARDEES,
    excel_est_ouvert,
)
from suivi.excel_io import COLONNES_CANDIDATURES, COLONNES_OFFRES, lire_offres, reperer_colonnes
from suivi.models import Candidature, EtatOffre, normaliser_texte


class ExcelOuvertError(Exception):
    """Excel a le classeur ouvert : écrire maintenant risquerait de perdre des données."""


class IdIntrouvableError(Exception):
    """L'ID demandé n'existe pas dans la feuille."""


def dossier_sauvegardes_de(fichier_excel: Path) -> Path:
    """Le dossier des sauvegardes est toujours à côté du classeur : …/Sauvegardes Excel/."""
    return fichier_excel.parent / NOM_DOSSIER_SAUVEGARDES


def nom_sauvegarde(moment: datetime) -> str:
    """« CV 2026 - 07-12 - 10h.xlsx » (le « / » est interdit dans un nom de fichier)."""
    return f"CV {moment:%Y} - {moment:%d-%m} - {moment:%H}h.xlsx"


def sauvegarder(fichier_excel: Path, dossier: Path | None = None) -> Path:
    """Copie le classeur dans `dossier`, puis supprime les plus vieilles copies.

    Une copie par heure : dans la même heure, la nouvelle copie remplace l'ancienne.
    """
    dossier = dossier or dossier_sauvegardes_de(fichier_excel)
    dossier.mkdir(parents=True, exist_ok=True)
    copie = dossier / nom_sauvegarde(datetime.now())
    # shutil.copy (et non copy2) : la copie prend la date de MAINTENANT, utilisée pour le tri.
    shutil.copy(fichier_excel, copie)

    # Tri par date de modification, de la plus récente à la plus ancienne.
    # (Le nom ne suffit pas : « 07-12 » avant « 08-11 » n'est pas l'ordre chronologique.)
    copies = sorted(dossier.glob("CV * - *h.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
    for ancienne in copies[NB_SAUVEGARDES_GARDEES:]:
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


def mettre_a_jour_offres(
    fichier_excel: Path,
    modifications: dict[str, dict[str, str]],
    dossier_sauvegardes: Path | None = None,
) -> dict[str, dict[str, object]]:
    """Modifie plusieurs offres de la feuille 1 en UNE seule écriture (donc une seule sauvegarde).

    `modifications` : {ID : {champ : nouvelle valeur}}, par exemple
        {"CAND-001": {"etat": "cv créé"}, "CAND-002": {"fichier_texte": "/…/CAND-002.txt"}}
    Renvoie les anciennes valeurs, sous la même forme.
    Si un ID est introuvable, rien n'est enregistré.
    """
    a_faire = {id_offre.strip().upper(): champs for id_offre, champs in modifications.items()}
    anciennes: dict[str, dict[str, object]] = {}

    with classeur_en_ecriture(fichier_excel, dossier_sauvegardes) as classeur:
        feuille = classeur[FEUILLE_OFFRES]
        colonnes = reperer_colonnes(feuille, COLONNES_OFFRES)

        for numero in range(2, feuille.max_row + 1):
            id_ligne = str(feuille.cell(numero, colonnes["id"]).value or "").strip().upper()
            if id_ligne in a_faire and id_ligne not in anciennes:
                anciennes[id_ligne] = {}
                for champ, valeur in a_faire[id_ligne].items():
                    cellule = feuille.cell(numero, colonnes[champ])
                    anciennes[id_ligne][champ] = cellule.value
                    cellule.value = valeur

        manquants = sorted(a_faire.keys() - anciennes.keys())
        if manquants:  # erreur levée DANS le `with` : rien n'est enregistré
            raise IdIntrouvableError(
                f"ID absent(s) de la feuille « {FEUILLE_OFFRES} » : {', '.join(manquants)}"
            )
    return anciennes


def mettre_a_jour_etat(
    fichier_excel: Path,
    id_offre: str,
    nouvel_etat: EtatOffre,
    dossier_sauvegardes: Path | None = None,
) -> str | None:
    """Écrit `nouvel_etat` dans la colonne Etat de la ligne `id_offre` (feuille 1).

    Renvoie l'ancien état, pour pouvoir l'afficher.
    """
    # .value : le texte exact de ta liste déroulante (ex. « cv créé »).
    anciennes = mettre_a_jour_offres(
        fichier_excel, {id_offre: {"etat": nouvel_etat.value}}, dossier_sauvegardes
    )
    return anciennes[id_offre.strip().upper()]["etat"]


# Anciens en-têtes à renommer dans la feuille 2 : {ancien (normalisé) : nouveau}.
RENOMMAGES_CANDIDATURES = {
    "resume de l'offre": "Détails utiles",
    "chemin pdf cv": "CV PDF",
    "chemin pdf lettre": "Lettre PDF",
}
ENTETE_REPONSE = "Réponse entreprise"


def _renommer_entetes(feuille: Worksheet) -> None:
    """Renomme les anciens en-têtes. Sans effet s'ils sont déjà renommés."""
    for cellule in feuille[1]:
        texte = normaliser_texte(str(cellule.value or "").replace("’", "'"))
        if texte in RENOMMAGES_CANDIDATURES:
            cellule.value = RENOMMAGES_CANDIDATURES[texte]


def _ajouter_colonne_reponse(feuille: Worksheet) -> None:
    """Ajoute « Réponse entreprise » (liste oui/non) juste avant « Détails utiles ».
    Sans effet si la colonne existe déjà.

    On décale les colonnes à la main : `insert_cols` d'openpyxl laisse les liens,
    les largeurs et le filtre à l'ancienne place."""
    entetes = {normaliser_texte(str(c.value or "")): c.column for c in feuille[1]}
    if normaliser_texte(ENTETE_REPONSE) in entetes:
        return
    nouvelle = entetes.get("details utiles", feuille.max_column + 1)

    # 1. Décaler d'une colonne vers la droite, en partant de la dernière.
    for col in range(feuille.max_column, nouvelle - 1, -1):
        lettre, suivante = get_column_letter(col), get_column_letter(col + 1)
        feuille.column_dimensions[suivante].width = feuille.column_dimensions[lettre].width
        for ligne in range(1, feuille.max_row + 1):
            avant, apres = feuille.cell(ligne, col), feuille.cell(ligne, col + 1)
            apres.value, apres._style = avant.value, copy(avant._style)
            apres.hyperlink = avant.hyperlink.target if avant.hyperlink else None
            avant.value, avant.hyperlink = None, None

    # 2. La nouvelle colonne : en-tête, largeur, liste déroulante.
    lettre = get_column_letter(nouvelle)
    feuille.cell(1, nouvelle).value = ENTETE_REPONSE
    feuille.column_dimensions[lettre].width = 20
    liste = DataValidation(type="list", formula1='"oui,non"', allow_blank=True)
    liste.add(f"{lettre}2:{lettre}1000")
    feuille.add_data_validation(liste)

    # 3. Le filtre (ex. A1:L1) s'étend à la nouvelle dernière colonne.
    if feuille.auto_filter.ref:
        debut = feuille.auto_filter.ref.split(":")[0]
        feuille.auto_filter.ref = f"{debut}:{get_column_letter(feuille.max_column)}1"


def _ligne_vide(feuille: Worksheet, numero: int, colonnes: dict[str, int]) -> bool:
    valeurs = (feuille.cell(numero, col).value for col in colonnes.values())
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in valeurs)


# Colonnes affichées comme un lien cliquable : (adresse visée, texte affiché).
COULEUR_LIEN = "0563C1"  # le bleu des liens Excel


def _lien(champ: str, valeur: str) -> tuple[str, str]:
    """Pour l'offre : le lien de l'offre. Pour un PDF : le PDF lui-même."""
    if champ == "lien_offre":
        cible = valeur if valeur.startswith("http") else Path(valeur).as_uri()
        return cible, "Lien Candidature"
    fichier = Path(valeur)
    return fichier.as_uri(), fichier.name  # on voit « CAND-002_CV_LVMH.pdf », le clic l'ouvre


def _ecrire_lien(cellule, champ: str, valeur: str) -> None:
    cible, texte = _lien(champ, valeur)
    cellule.value = texte  # ce que tu vois
    cellule.hyperlink = cible  # où mène le clic
    police = copy(cellule.font)  # on garde ta police, on ajoute bleu + souligné
    police.color = COULEUR_LIEN
    police.underline = "single"
    cellule.font = police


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
        _ajouter_colonne_reponse(feuille)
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
            if champ in ("lien_offre", "chemin_pdf_cv", "chemin_pdf_lettre"):
                _ecrire_lien(cellule, champ, valeur)
                continue
            cellule.value = valeur
            if champ.startswith("date_"):
                cellule.number_format = "DD/MM/YYYY"  # affichage à la française

        return action, ligne


def enregistrer_cv_cree(
    fichier_excel: Path, candidature: Candidature, dossier_sauvegardes: Path | None = None
) -> int:
    """Étape 6b : un CV vient d'être créé.
    1. feuille 2 : la candidature (date d'envoi, chemin du CV, infos de l'offre) ;
    2. feuille 1 : l'état passe à « cv créé » (seulement si l'étape 1 a réussi).
    Renvoie le numéro de ligne de la feuille 2."""
    # On vérifie l'ID AVANT d'écrire : sinon la feuille 2 serait remplie pour rien.
    if candidature.id not in {o.id for o in lire_offres(fichier_excel).offres}:
        raise IdIntrouvableError(f"« {candidature.id} » absent de la feuille 1")
    _, ligne = enregistrer_candidature(fichier_excel, candidature, dossier_sauvegardes)
    mettre_a_jour_etat(fichier_excel, candidature.id, EtatOffre.CV_CREE, dossier_sauvegardes)
    return ligne
