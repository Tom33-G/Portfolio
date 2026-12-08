"""Préparer le texte de chaque offre dans « Offres texte/CAND-XXX.txt ».

Pour chaque offre :
1. le fichier existe et contient un texte → on l'utilise (fourni par toi, ou déjà téléchargé) ;
2. sinon on télécharge l'offre et on enregistre son texte dans le fichier ;
3. si c'est impossible → on crée un fichier modèle à remplir, et l'offre passe
   en « fichier texte nécessaire ».
Dans les fichiers, les lignes qui commencent par « # » sont des notes, ignorées à la lecture.
"""

import time
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

import httpx

from suivi.config import DOSSIER_TEXTES_OFFRES, excel_est_ouvert
from suivi.excel_ecriture import ExcelOuvertError, mettre_a_jour_offres
from suivi.models import EtatOffre, OffreATraiter
from suivi.recuperation import RecuperationImpossible, normaliser_url, recuperer_texte

NB_CARACTERES_MINIMUM_FICHIER = 200  # un texte collé à la main peut être plus court
PAUSE_ENTRE_TELECHARGEMENTS = 2.0  # secondes : évite d'être bloqué (code 429)


class StatutTexte(StrEnum):
    DISPONIBLE = "fichier présent"
    TELECHARGE = "téléchargé"
    A_FOURNIR = "fichier texte nécessaire"


@dataclass
class ResultatTexte:
    id: str
    statut: StatutTexte
    chemin: Path
    raison: str | None = None  # pourquoi le téléchargement a échoué


def chemin_texte(id_offre: str, dossier: Path = DOSSIER_TEXTES_OFFRES) -> Path:
    return dossier / f"{id_offre}.txt"


def lire_texte(chemin: Path) -> str | None:
    """Renvoie le texte du fichier sans les lignes « # … », ou None s'il est absent ou trop court."""
    if not chemin.exists():
        return None
    lignes = chemin.read_text(encoding="utf-8").splitlines()
    texte = "\n".join(ligne for ligne in lignes if not ligne.lstrip().startswith("#")).strip()
    return texte if len(texte) >= NB_CARACTERES_MINIMUM_FICHIER else None


def _creer_modele(chemin: Path, offre: OffreATraiter, raison: str) -> None:
    """Crée un fichier prêt à remplir. Ne touche jamais un fichier existant."""
    if chemin.exists():
        return
    lien = normaliser_url(str(offre.lien_offre)) if offre.lien_offre else "aucun"
    chemin.write_text(
        f"# Offre {offre.id} : récupération automatique impossible ({raison}).\n"
        f"# Lien : {lien}\n"
        "# 1. Ouvre le lien dans ton navigateur et copie tout le texte de l'offre.\n"
        "# 2. Colle-le SOUS ces lignes, enregistre (Cmd+S), puis relance : uv run suivi textes\n"
        "# (Les lignes qui commencent par # sont ignorées.)\n\n",
        encoding="utf-8",
    )


def obtenir_texte(
    offre: OffreATraiter,
    dossier: Path = DOSSIER_TEXTES_OFFRES,
    client: httpx.Client | None = None,
) -> ResultatTexte:
    """Applique les 3 cas décrits en haut du fichier pour UNE offre."""
    chemin = chemin_texte(offre.id, dossier)

    if lire_texte(chemin) is not None:
        return ResultatTexte(offre.id, StatutTexte.DISPONIBLE, chemin)

    if offre.lien_offre is None:
        raison = "aucun lien dans l'Excel"
    else:
        try:
            texte = recuperer_texte(str(offre.lien_offre), client)
            entete = f"# Source : {normaliser_url(str(offre.lien_offre))}\n# Récupéré le {date.today():%d/%m/%Y}\n\n"
            chemin.write_text(entete + texte + "\n", encoding="utf-8")
            return ResultatTexte(offre.id, StatutTexte.TELECHARGE, chemin)
        except RecuperationImpossible as erreur:
            raison = str(erreur)

    _creer_modele(chemin, offre, raison)
    return ResultatTexte(offre.id, StatutTexte.A_FOURNIR, chemin, raison)


def preparer_textes(
    offres: list[OffreATraiter],
    fichier_excel: Path,
    dossier: Path = DOSSIER_TEXTES_OFFRES,
    client: httpx.Client | None = None,
    pause: float = PAUSE_ENTRE_TELECHARGEMENTS,
    dossier_sauvegardes: Path | None = None,
) -> list[ResultatTexte]:
    """Prépare le texte des offres « à traiter » et « fichier texte nécessaire »,
    puis met à jour l'Excel en une seule écriture."""
    # Vérifié AVANT de télécharger : inutile de tout télécharger pour échouer à la fin.
    if excel_est_ouvert(fichier_excel):
        raise ExcelOuvertError(
            f"Excel a « {fichier_excel.name} » ouvert : ferme-le, puis relance la commande."
        )
    dossier.mkdir(parents=True, exist_ok=True)
    a_preparer = [o for o in offres if o.etat is not EtatOffre.CV_CREE]

    resultats: list[ResultatTexte] = []
    for numero, offre in enumerate(a_preparer):
        resultat = obtenir_texte(offre, dossier, client)
        resultats.append(resultat)
        dernier = numero == len(a_preparer) - 1
        if resultat.statut is StatutTexte.TELECHARGE and not dernier:
            time.sleep(pause)  # politesse envers les sites

    # Ce qu'il faut écrire dans l'Excel, offre par offre.
    etats = {o.id: o.etat for o in a_preparer}
    modifications: dict[str, dict[str, str]] = {}
    for r in resultats:
        champs = {"fichier_texte": str(r.chemin)}
        if r.statut is StatutTexte.A_FOURNIR:
            champs["etat"] = EtatOffre.FICHIER_TEXTE_NECESSAIRE.value
        elif etats[r.id] is EtatOffre.FICHIER_TEXTE_NECESSAIRE:
            champs["etat"] = EtatOffre.A_TRAITER.value  # texte fourni : l'offre est prête
        modifications[r.id] = champs

    if modifications:
        mettre_a_jour_offres(fichier_excel, modifications, dossier_sauvegardes)
    return resultats
