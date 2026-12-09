"""Modèles de données (Pydantic) : le « contrat » de chaque ligne Excel.

Pydantic vérifie chaque valeur au moment où on crée l'objet. Si une valeur est
invalide (ID mal formé, état inconnu, URL cassée), il lève une ValidationError
avec un message précis, au lieu de laisser l'erreur exploser plus loin.
"""

import re
import unicodedata
from datetime import date
from enum import StrEnum

from typing import Literal

from pydantic import BaseModel, ConfigDict, HttpUrl, field_validator, model_validator

# Format attendu des ID : « CAND- » suivi d'au moins 3 chiffres (CAND-001, CAND-1234).
MOTIF_ID = re.compile(r"^CAND-\d{3,}$")


def normaliser_texte(valeur: str) -> str:
    """Minuscules, sans accents ni espaces superflus : « À traiter » donne « a traiter ».

    Sert à comparer ce que tu tapes dans Excel aux valeurs attendues, sans
    échouer pour une majuscule ou un accent oublié.
    """
    decompose = unicodedata.normalize("NFD", valeur.strip().casefold())
    sans_accents = "".join(c for c in decompose if unicodedata.category(c) != "Mn")
    return " ".join(sans_accents.split())


class EtatOffre(StrEnum):
    """Les 3 seuls états possibles d'une offre (colonne « Etat » de la feuille 1).

    StrEnum : chaque membre est aussi une vraie chaîne, donc on peut l'écrire
    tel quel dans Excel.
    """

    A_TRAITER = "à traiter"
    CV_CREE = "cv créé"
    FICHIER_TEXTE_NECESSAIRE = "fichier texte nécessaire"

    @classmethod
    def depuis_texte(cls, texte: str) -> "EtatOffre":
        """Retrouve l'état à partir du texte Excel, sans tenir compte des accents ni des majuscules."""
        cible = normaliser_texte(texte)
        for etat in cls:
            if normaliser_texte(etat.value) == cible:
                return etat
        valeurs = ", ".join(f"« {e.value} »" for e in cls)
        raise ValueError(f"état inconnu « {texte} » (valeurs possibles : {valeurs})")


def _valider_id(valeur: object) -> str:
    """Nettoie puis vérifie un ID : « cand-001 » donne « CAND-001 »."""
    if not isinstance(valeur, str) or not valeur.strip():
        raise ValueError("ID manquant")
    propre = valeur.strip().upper()
    if not MOTIF_ID.match(propre):
        raise ValueError(f"ID « {valeur} » invalide : format attendu CAND-001")
    return propre


def _vide_vers_none(valeur: object) -> object:
    """Une cellule vide ou ne contenant que des espaces devient None."""
    if isinstance(valeur, str) and not valeur.strip():
        return None
    return valeur


class OffreATraiter(BaseModel):
    """Une ligne de la feuille 1 « Offres_A_Traiter »."""

    # str_strip_whitespace : enlève les espaces autour de chaque texte.
    # frozen : l'objet ne peut plus être modifié après sa création (moins de surprises).
    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    id: str
    lien_offre: HttpUrl | None = None
    etat: EtatOffre
    fichier_texte: str | None = None
    ligne_excel: int  # numéro de ligne dans Excel, pour y réécrire l'état à l'étape 2

    # mode="before" : s'exécute AVANT la conversion de type de Pydantic,
    # donc sur la valeur brute lue dans Excel.
    @field_validator("id", mode="before")
    @classmethod
    def _id_valide(cls, valeur: object) -> str:
        return _valider_id(valeur)

    @field_validator("etat", mode="before")
    @classmethod
    def _etat_valide(cls, valeur: object) -> EtatOffre:
        if isinstance(valeur, EtatOffre):
            return valeur
        if not isinstance(valeur, str) or not valeur.strip():
            raise ValueError("état manquant")
        return EtatOffre.depuis_texte(valeur)

    @field_validator("lien_offre", "fichier_texte", mode="before")
    @classmethod
    def _cellule_vide(cls, valeur: object) -> object:
        return _vide_vers_none(valeur)

    # model_validator(mode="after") : vérifie la cohérence ENTRE plusieurs champs,
    # une fois que chacun a été validé séparément.
    @model_validator(mode="after")
    def _source_presente(self) -> "OffreATraiter":
        if self.lien_offre is None and self.fichier_texte is None:
            raise ValueError("ni « Lien Offre » ni « Fichier Texte » : rien à traiter")
        return self


class Candidature(BaseModel):
    """Une ligne de la feuille 2 « Suivi_Candidatures ».

    Presque tout est optionnel : la ligne sera remplie automatiquement plus tard
    (étapes 5 à 8). Seul l'ID est obligatoire, car il relie les deux feuilles.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    id: str
    date_envoi: date | None = None
    date_relance: date | None = None
    application: str | None = None
    intitule_poste: str | None = None
    entreprise: str | None = None
    lieu: str | None = None
    salaire: str | None = None
    lien_offre: str | None = None  # texte libre : URL ou chemin d'un fichier texte
    chemin_pdf_cv: str | None = None
    chemin_pdf_lettre: str | None = None
    reponse_entreprise: Literal["oui", "non"] | None = None  # liste déroulante dans Excel
    details_utiles: str | None = None
    ligne_excel: int | None = None  # None : candidature pas encore écrite dans Excel

    @field_validator("id", mode="before")
    @classmethod
    def _id_valide(cls, valeur: object) -> str:
        return _valider_id(valeur)

    @field_validator(
        "date_envoi", "date_relance", "application", "intitule_poste", "entreprise",
        "lieu", "salaire", "lien_offre", "chemin_pdf_cv", "chemin_pdf_lettre",
        "reponse_entreprise", "details_utiles",
        mode="before",
    )
    @classmethod
    def _cellule_vide(cls, valeur: object) -> object:
        return _vide_vers_none(valeur)

    @field_validator("reponse_entreprise", mode="before")
    @classmethod
    def _oui_non(cls, valeur: object) -> object:
        """« Oui », « NON » ou « oui  » sont acceptés : on les met en minuscules."""
        return valeur.strip().lower() if isinstance(valeur, str) else valeur

    @field_validator("salaire", mode="before")
    @classmethod
    def _salaire_en_texte(cls, valeur: object) -> object:
        """Excel peut stocker « 45000 » comme un nombre : on le garde en texte."""
        if isinstance(valeur, (int, float)):
            return str(valeur)
        return valeur
