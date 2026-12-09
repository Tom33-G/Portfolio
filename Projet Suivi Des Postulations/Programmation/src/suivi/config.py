"""Configuration centrale : tous les chemins et noms du projet, en un seul endroit.

Pourquoi un fichier dédié ? Si un dossier ou une feuille change de nom, on ne
modifie qu'ici, au lieu de chercher des chaînes de caractères dans tout le code.
"""

from pathlib import Path

# --- Chemins -----------------------------------------------------------------
# Ce fichier est dans Programmation/src/suivi/config.py.
# .parents[0] = suivi/, [1] = src/, [2] = Programmation/, [3] = dossier du projet.
DOSSIER_PROGRAMMATION = Path(__file__).resolve().parents[2]
DOSSIER_PROJET = DOSSIER_PROGRAMMATION.parent

FICHIER_EXCEL = DOSSIER_PROJET / "Suivi_CV.xlsx"
DOSSIER_CV_PRINCIPAUX = DOSSIER_PROJET / "CV Principaux"
DOSSIER_CV_GENERES = DOSSIER_PROJET / "Liste CV"
NOM_SOUS_DOSSIER_LATEX = "Sources LaTeX"  # les .tex, rangés à part pour ne garder que les PDF visibles
DOSSIER_LETTRES_GENEREES = DOSSIER_PROJET / "Liste Lettres de motivations"
DOSSIER_LETTRE_PRINCIPALE = DOSSIER_PROJET / "Lettre de motivation principale"
# La lettre de référence ; « {de_poste} » et « {entreprise} » y sont remplis pour chaque offre.
FICHIER_LETTRE_PRINCIPALE = DOSSIER_LETTRE_PRINCIPALE / "Lettre de motivation principale.json"
DOSSIER_TEXTES_OFFRES = DOSSIER_PROJET / "Offres texte"  # un fichier CAND-XXX.txt par offre
NOM_DOSSIER_SAUVEGARDES = "Sauvegardes Excel"  # créé à côté du classeur modifié
NB_SAUVEGARDES_GARDEES = 10  # au-delà, les plus anciennes copies sont supprimées

# --- Feuilles Excel ------------------------------------------------------------
FEUILLE_OFFRES = "Offres_A_Traiter"
FEUILLE_CANDIDATURES = "Suivi_Candidatures"


def excel_est_ouvert(fichier_excel: Path) -> bool:
    """Indique si Excel a le classeur ouvert, grâce au fichier verrou qu'il crée.

    Pour « Suivi_CV.xlsx », Excel crée « ~$Suivi_CV.xlsx » dans le même dossier.
    Pour les noms longs, Office remplace plutôt les 2 premiers caractères
    (« Lettre… » donne « ~$ttre… »). On teste donc les deux formes.
    """
    nom = fichier_excel.name
    candidats = [f"~${nom}", f"~${nom[2:]}"]
    return any(fichier_excel.with_name(c).exists() for c in candidats)
