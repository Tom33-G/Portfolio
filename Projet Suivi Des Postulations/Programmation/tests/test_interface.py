"""Tests de la feuille « Interface » (étape 9a), sur un petit classeur temporaire."""

from openpyxl import Workbook, load_workbook

from suivi.excel_ecriture import enregistrer_candidature
from suivi.interface import CELLULE_ECRASER, CELLULE_ID, DOSSIER_COMMANDES, installer_interface
from suivi.models import Candidature


def classeur(tmp_path):
    wb = Workbook()
    f1 = wb.active
    f1.title = "Offres_A_Traiter"
    f1.append(["ID", "Lien Offre", "Etat", "Fichier Texte"])
    f1.append(["CAND-001", "https://exemple.fr/1", "à traiter", None])
    f2 = wb.create_sheet("Suivi_Candidatures")
    f2.append(["ID", "Date d'envoi", "Date de relance", "Application", "Intitulé du poste",
               "Entreprise", "Lieu", "Salaire", "Lien offre", "CV PDF", "Lettre PDF",
               "Détails utiles"])
    chemin = tmp_path / "suivi.xlsx"
    wb.save(chemin)
    return chemin


def boutons(feuille):
    """{texte du bouton: cible du lien}"""
    return {c.value: c.hyperlink.target for ligne in feuille.iter_rows() for c in ligne if c.hyperlink}


def test_interface_en_premier_avec_ses_boutons(tmp_path):
    fichier = classeur(tmp_path)
    installer_interface(fichier, tmp_path / "Sauvegardes")
    wb = load_workbook(fichier)

    assert wb.sheetnames == ["Interface", "Offres_A_Traiter", "Suivi_Candidatures"]
    assert wb.active.title == "Interface"
    assert [f.title for f in wb.worksheets if f.sheet_view.tabSelected] == ["Interface"]  # pas d'onglets groupés
    liens = boutons(wb["Interface"])
    assert len(liens) == 8
    assert liens["▶  CANDIDATER"] == (DOSSIER_COMMANDES / "Candidater.command").as_uri()
    assert wb["Interface"][CELLULE_ECRASER].value == "non"
    infos = [v for v in wb["Interface"].data_validations.dataValidation if v.prompt]
    assert infos and len(infos[0].prompt) <= 255  # la bulle (i), dans la limite d'Excel


def test_reinstaller_garde_les_reglages(tmp_path):
    fichier = classeur(tmp_path)
    installer_interface(fichier, tmp_path / "Sauvegardes")
    wb = load_workbook(fichier)
    wb["Interface"][CELLULE_ID] = "CAND-006"
    wb["Interface"][CELLULE_ECRASER] = "oui"
    wb.save(fichier)

    installer_interface(fichier, tmp_path / "Sauvegardes")
    feuille = load_workbook(fichier)["Interface"]
    assert (feuille[CELLULE_ID].value, feuille[CELLULE_ECRASER].value) == ("CAND-006", "oui")
    assert load_workbook(fichier).sheetnames.count("Interface") == 1


def test_interface_intacte_apres_une_ecriture_du_programme(tmp_path):
    fichier = classeur(tmp_path)
    installer_interface(fichier, tmp_path / "Sauvegardes")
    enregistrer_candidature(fichier, Candidature(id="CAND-001", entreprise="ACME"), tmp_path / "Sauvegardes")

    feuille = load_workbook(fichier)["Interface"]
    assert len(boutons(feuille)) == 8  # les liens ont survécu
    assert feuille["D2"].comment is not None  # la note (i) aussi
