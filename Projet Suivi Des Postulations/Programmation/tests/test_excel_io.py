"""Tests de lecture Excel, sur des classeurs factices créés dans un dossier temporaire.

`tmp_path` est fourni par pytest : un dossier vide, propre à chaque test, supprimé
ensuite. Ton vrai Suivi_CV.xlsx n'est jamais touché.
"""

import pytest
from openpyxl import Workbook

from suivi.config import excel_est_ouvert
from suivi.excel_io import ErreurStructureExcel, lire_candidatures, lire_offres
from suivi.models import EtatOffre

ENTETES_OFFRES = ["ID", "Lien Offre", "Etat", "Fichier Texte"]
ENTETES_CANDIDATURES = [
    "ID", "Date d'envoi", "Date de relance", "Application", "Intitulé du poste",
    "Entreprise", "Lieu", "Salaire", "Lien offre", "Chemin PDF CV",
    "Chemin PDF Lettre", "Résumé de l'offre",
]


def creer_classeur(chemin, lignes_offres, lignes_candidatures=(), entetes_offres=ENTETES_OFFRES):
    """Crée un classeur avec les deux feuilles et les lignes données."""
    classeur = Workbook()
    feuille1 = classeur.active
    feuille1.title = "Offres_A_Traiter"
    feuille1.append(entetes_offres)
    for ligne in lignes_offres:
        feuille1.append(ligne)
    feuille2 = classeur.create_sheet("Suivi_Candidatures")
    feuille2.append(ENTETES_CANDIDATURES)
    for ligne in lignes_candidatures:
        feuille2.append(ligne)
    classeur.save(chemin)
    return chemin


def test_lecture_classe_valides_reserves_et_erreurs(tmp_path):
    fichier = creer_classeur(tmp_path / "suivi.xlsx", [
        ["CAND-001", "https://exemple.fr/offre/1", "à traiter", None],   # valide
        ["CAND-002", None, "fichier texte nécessaire", "CAND-002.txt"],  # valide (fichier)
        [None, None, None, None],                                         # vide : ignorée
        ["CAND-003", None, "à traiter", None],                           # réservée
        ["MAUVAIS", "https://exemple.fr/offre/4", "à traiter", None],    # erreur d'ID
        ["CAND-005", "https://exemple.fr/offre/5", "envoyé", None],      # erreur d'état
    ])

    resultat = lire_offres(fichier)

    assert [o.id for o in resultat.offres] == ["CAND-001", "CAND-002"]
    assert resultat.offres[1].etat is EtatOffre.FICHIER_TEXTE_NECESSAIRE
    assert resultat.ids_reserves == ["CAND-003"]
    assert [(e.ligne, e.id) for e in resultat.erreurs] == [(6, "MAUVAIS"), (7, "CAND-005")]


def test_numero_de_ligne_excel_conserve(tmp_path):
    fichier = creer_classeur(tmp_path / "suivi.xlsx", [
        [None, None, None, None],
        ["CAND-001", "https://exemple.fr/1", "à traiter", None],
    ])
    assert lire_offres(fichier).offres[0].ligne_excel == 3


def test_id_en_double_signale(tmp_path):
    fichier = creer_classeur(tmp_path / "suivi.xlsx", [
        ["CAND-001", "https://exemple.fr/1", "à traiter", None],
        ["cand-001", "https://exemple.fr/2", "à traiter", None],
    ])
    resultat = lire_offres(fichier)
    assert len(resultat.offres) == 1
    assert "double" in resultat.erreurs[0].message


def test_colonnes_dans_un_autre_ordre(tmp_path):
    fichier = creer_classeur(
        tmp_path / "suivi.xlsx",
        [["à traiter", "CAND-001", None, "https://exemple.fr/1"]],
        entetes_offres=["Etat", "ID", "Fichier Texte", "Lien Offre"],
    )
    assert lire_offres(fichier).offres[0].id == "CAND-001"


def test_lien_hypertexte_lu_a_la_place_du_texte_affiche(tmp_path):
    fichier = creer_classeur(tmp_path / "suivi.xlsx", [["CAND-001", "Voir l'offre", "à traiter", None]])
    from openpyxl import load_workbook
    classeur = load_workbook(fichier)
    classeur["Offres_A_Traiter"]["B2"].hyperlink = "https://exemple.fr/vraie-url"
    classeur.save(fichier)

    assert str(lire_offres(fichier).offres[0].lien_offre) == "https://exemple.fr/vraie-url"


def test_colonne_manquante_leve_une_erreur_claire(tmp_path):
    fichier = creer_classeur(tmp_path / "suivi.xlsx", [], entetes_offres=["ID", "Lien Offre", "Etat"])
    with pytest.raises(ErreurStructureExcel, match="fichier_texte"):
        lire_offres(fichier)


def test_lecture_candidatures_avec_ancien_nom_de_colonne(tmp_path):
    fichier = creer_classeur(
        tmp_path / "suivi.xlsx", [],
        lignes_candidatures=[["CAND-001", None, None, "LinkedIn", "Data Analyst", "ACME",
                              "Bordeaux", 42000, None, None, None, "SQL, Power BI"]],
    )
    resultat = lire_candidatures(fichier)
    c = resultat.candidatures[0]
    assert (c.entreprise, c.salaire, c.details_utiles) == ("ACME", "42000", "SQL, Power BI")


def test_detection_excel_ouvert(tmp_path):
    fichier = tmp_path / "Suivi_CV.xlsx"
    assert not excel_est_ouvert(fichier)
    (tmp_path / "~$Suivi_CV.xlsx").touch()
    assert excel_est_ouvert(fichier)
