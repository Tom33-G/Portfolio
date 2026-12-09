"""Lecture du classeur Excel de suivi (étape 1 : lecture seule, aucune écriture).

Principe : on repère les colonnes par le TEXTE de leur en-tête, jamais par leur
position. Tu peux donc réordonner les colonnes dans Excel sans rien casser.
"""

from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import ValidationError

from suivi.config import FEUILLE_CANDIDATURES, FEUILLE_OFFRES
from suivi.models import Candidature, OffreATraiter, normaliser_texte


class ErreurStructureExcel(Exception):
    """Le classeur n'a pas la forme attendue (feuille ou colonne manquante)."""


# En-tête Excel (normalisé : minuscules, sans accents) -> nom du champ Pydantic.
# Plusieurs en-têtes peuvent viser le même champ (anciens noms, variantes).
COLONNES_OFFRES: dict[str, str] = {
    "id": "id",
    "lien offre": "lien_offre",
    "etat": "etat",
    "fichier texte": "fichier_texte",
}

COLONNES_CANDIDATURES: dict[str, str] = {
    "id": "id",
    "date d'envoi": "date_envoi",
    "date de relance": "date_relance",
    "premier contact": "date_relance",
    "application": "application",
    "intitule du poste": "intitule_poste",
    "entreprise": "entreprise",
    "lieu": "lieu",
    "salaire": "salaire",
    "lien offre": "lien_offre",
    "cv pdf": "chemin_pdf_cv",
    "chemin pdf cv": "chemin_pdf_cv",  # ancien nom
    "lettre pdf": "chemin_pdf_lettre",
    "chemin pdf lettre": "chemin_pdf_lettre",  # ancien nom
    "reponse entreprise": "reponse_entreprise",
    "details utiles": "details_utiles",
    "resume de l'offre": "details_utiles",  # ancien nom, renommé à l'étape 2
}


@dataclass
class ErreurLigne:
    """Une ligne Excel refusée par la validation, avec la raison."""

    ligne: int
    id: str | None
    message: str


@dataclass
class LectureOffres:
    """Résultat de la lecture de la feuille 1."""

    offres: list[OffreATraiter] = field(default_factory=list)
    ids_reserves: list[str] = field(default_factory=list)  # ID sans lien ni fichier
    erreurs: list[ErreurLigne] = field(default_factory=list)


@dataclass
class LectureCandidatures:
    """Résultat de la lecture de la feuille 2."""

    candidatures: list[Candidature] = field(default_factory=list)
    erreurs: list[ErreurLigne] = field(default_factory=list)


def _normaliser_entete(valeur: object) -> str:
    texte = str(valeur or "").replace("’", "'")  # apostrophe typographique -> droite
    return normaliser_texte(texte)


# Colonnes ajoutées par le programme lui-même : leur absence n'est pas une erreur
# (elles sont créées à la prochaine écriture).
COLONNES_FACULTATIVES = {"reponse_entreprise"}


def reperer_colonnes(feuille: Worksheet, correspondances: dict[str, str]) -> dict[str, int]:
    """Lit la ligne 1 et renvoie {nom_du_champ: numéro_de_colonne}.

    Lève ErreurStructureExcel si une colonne attendue (non facultative) est absente.
    """
    colonnes: dict[str, int] = {}
    for cellule in feuille[1]:
        champ = correspondances.get(_normaliser_entete(cellule.value))
        if champ and champ not in colonnes:
            colonnes[champ] = cellule.column
    manquants = sorted(set(correspondances.values()) - colonnes.keys() - COLONNES_FACULTATIVES)
    if manquants:
        raise ErreurStructureExcel(
            f"feuille « {feuille.title} » : colonne(s) introuvable(s) pour {', '.join(manquants)}. "
            f"Vérifie les en-têtes de la ligne 1."
        )
    return colonnes


def _valeur(cellule: Cell) -> object:
    """Valeur d'une cellule ; pour un lien hypertexte, l'URL cible plutôt que le texte affiché."""
    if cellule.hyperlink is not None and cellule.hyperlink.target:
        return cellule.hyperlink.target
    return cellule.value


def _lire_lignes(feuille: Worksheet, colonnes: dict[str, int]):
    """Génère (numéro_de_ligne, {champ: valeur}) pour chaque ligne non vide."""
    for numero in range(2, feuille.max_row + 1):
        donnees = {champ: _valeur(feuille.cell(numero, col)) for champ, col in colonnes.items()}
        # Une ligne sans aucune valeur (ou seulement des espaces) est ignorée.
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in donnees.values()):
            continue
        yield numero, donnees


def _message_validation(erreur: ValidationError) -> str:
    """Transforme une ValidationError Pydantic en phrase lisible."""
    morceaux = []
    for detail in erreur.errors():
        message = detail["msg"].removeprefix("Value error, ")
        champ = ".".join(str(x) for x in detail["loc"])
        morceaux.append(f"{champ} : {message}" if champ else message)
    return " ; ".join(morceaux)


def _ouvrir_feuille(fichier_excel: Path, nom_feuille: str):
    if not fichier_excel.exists():
        raise FileNotFoundError(f"classeur introuvable : {fichier_excel}")
    # data_only=True : on lit les VALEURS calculées, pas les formules.
    classeur = load_workbook(fichier_excel, data_only=True)
    if nom_feuille not in classeur.sheetnames:
        classeur.close()
        raise ErreurStructureExcel(
            f"feuille « {nom_feuille} » absente (feuilles trouvées : {', '.join(classeur.sheetnames)})"
        )
    return classeur, classeur[nom_feuille]


def lire_offres(fichier_excel: Path) -> LectureOffres:
    """Lit la feuille 1 et classe chaque ligne : offre valide, ID réservé ou erreur."""
    classeur, feuille = _ouvrir_feuille(fichier_excel, FEUILLE_OFFRES)
    try:
        colonnes = reperer_colonnes(feuille, COLONNES_OFFRES)
        resultat = LectureOffres()
        ids_vus: dict[str, int] = {}

        for numero, donnees in _lire_lignes(feuille, colonnes):
            id_brut = str(donnees["id"]).strip() if donnees["id"] is not None else None

            # Un ID déjà réservé mais sans lien ni fichier texte : pas une erreur,
            # juste une ligne préparée à l'avance.
            sans_source = all(
                donnees[c] is None or not str(donnees[c]).strip()
                for c in ("lien_offre", "fichier_texte")
            )
            if sans_source and id_brut:
                resultat.ids_reserves.append(id_brut)
                continue

            try:
                offre = OffreATraiter(**donnees, ligne_excel=numero)
            except ValidationError as erreur:
                resultat.erreurs.append(ErreurLigne(numero, id_brut, _message_validation(erreur)))
                continue

            # L'ID doit être unique : c'est lui qui relie les deux feuilles.
            if offre.id in ids_vus:
                resultat.erreurs.append(ErreurLigne(
                    numero, offre.id, f"ID en double (déjà utilisé ligne {ids_vus[offre.id]})"
                ))
                continue
            ids_vus[offre.id] = numero
            resultat.offres.append(offre)

        return resultat
    finally:
        classeur.close()


def lire_candidatures(fichier_excel: Path) -> LectureCandidatures:
    """Lit la feuille 2 « Suivi_Candidatures »."""
    classeur, feuille = _ouvrir_feuille(fichier_excel, FEUILLE_CANDIDATURES)
    try:
        colonnes = reperer_colonnes(feuille, COLONNES_CANDIDATURES)
        resultat = LectureCandidatures()
        for numero, donnees in _lire_lignes(feuille, colonnes):
            try:
                resultat.candidatures.append(Candidature(**donnees, ligne_excel=numero))
            except ValidationError as erreur:
                id_brut = str(donnees["id"]).strip() if donnees["id"] is not None else None
                resultat.erreurs.append(ErreurLigne(numero, id_brut, _message_validation(erreur)))
        return resultat
    finally:
        classeur.close()
