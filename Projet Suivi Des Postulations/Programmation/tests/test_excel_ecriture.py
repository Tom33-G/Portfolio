"""Tests de l'écriture sûre, sur des classeurs factices dans un dossier temporaire."""

import os
import time
from datetime import date, datetime

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

from suivi.excel_ecriture import (
    ExcelOuvertError,
    IdIntrouvableError,
    classeur_en_ecriture,
    enregistrer_candidature,
    enregistrer_cv_cree,
    mettre_a_jour_etat,
    nom_sauvegarde,
    sauvegarder,
)
from suivi.excel_io import lire_candidatures, lire_offres
from suivi.models import Candidature, EtatOffre


@pytest.fixture
def classeur(tmp_path):
    """Un petit Suivi_CV.xlsx avec 2 offres, une formule et une liste déroulante."""
    wb = Workbook()
    f1 = wb.active
    f1.title = "Offres_A_Traiter"
    f1.append(["ID", "Lien Offre", "Etat", "Fichier Texte"])
    f1.append(["CAND-001", "https://exemple.fr/1", "à traiter", None])
    f1.append(["CAND-002", "https://exemple.fr/2", "à traiter", None])
    f1["F1"] = '=COUNTIF(C:C,"à traiter")'  # une formule, qui doit survivre à l'écriture
    liste = DataValidation(type="list", formula1='"à traiter,cv créé,fichier texte nécessaire"')
    liste.add("C2:C100")
    f1.add_data_validation(liste)
    f2 = wb.create_sheet("Suivi_Candidatures")
    f2.append([
        "ID", "Date d'envoi", "Date de relance", "Application", "Intitulé du poste",
        "Entreprise", "Lieu", "Salaire", "Lien offre", "Chemin PDF CV",
        "Chemin PDF Lettre", "Résumé de l'offre",
    ])
    f2["H6"] = " "  # comme dans ton vrai fichier : une cellule avec juste un espace
    chemin = tmp_path / "Suivi_CV.xlsx"
    wb.save(chemin)
    return chemin


@pytest.fixture
def sauvegardes(tmp_path):
    return tmp_path / "Sauvegardes"


def test_etat_modifie_sur_la_bonne_ligne(classeur, sauvegardes):
    ancien = mettre_a_jour_etat(classeur, "cand-002", EtatOffre.CV_CREE, sauvegardes)

    assert ancien == "à traiter"
    etats = {o.id: o.etat for o in lire_offres(classeur).offres}
    assert etats == {"CAND-001": EtatOffre.A_TRAITER, "CAND-002": EtatOffre.CV_CREE}


def test_formule_et_liste_deroulante_conservees(classeur, sauvegardes):
    mettre_a_jour_etat(classeur, "CAND-001", EtatOffre.CV_CREE, sauvegardes)

    feuille = load_workbook(classeur)["Offres_A_Traiter"]
    assert feuille["F1"].value == '=COUNTIF(C:C,"à traiter")'
    assert len(feuille.data_validations.dataValidation) == 1


def test_sauvegarde_creee_avec_le_contenu_d_avant(classeur, sauvegardes):
    mettre_a_jour_etat(classeur, "CAND-001", EtatOffre.CV_CREE, sauvegardes)

    copies = list(sauvegardes.glob("CV *.xlsx"))
    assert len(copies) == 1
    assert lire_offres(copies[0]).offres[0].etat is EtatOffre.A_TRAITER  # l'ancienne version


def test_nom_de_la_sauvegarde():
    assert nom_sauvegarde(datetime(2026, 12, 7, 9, 45)) == "CV 2026 - 07-12 - 09h.xlsx"


def test_meme_heure_la_sauvegarde_est_remplacee(classeur, sauvegardes):
    for _ in range(3):
        sauvegarder(classeur, sauvegardes)
    assert len(list(sauvegardes.glob("CV *.xlsx"))) == 1


def test_seules_les_10_plus_recentes_gardees(classeur, sauvegardes):
    # 12 anciennes sauvegardes, d'il y a 12 heures à il y a 1 heure
    sauvegardes.mkdir()
    maintenant = time.time()
    for heures in range(12, 0, -1):
        ancienne = sauvegardes / f"CV 2026 - 01-01 - {heures:02d}h.xlsx"
        ancienne.touch()
        os.utime(ancienne, (maintenant - heures * 3600,) * 2)  # change sa date de modification

    nouvelle = sauvegarder(classeur, sauvegardes)

    restantes = {p.name for p in sauvegardes.glob("CV *.xlsx")}
    assert len(restantes) == 10
    assert nouvelle.name in restantes
    assert "CV 2026 - 01-01 - 12h.xlsx" not in restantes  # la plus vieille est supprimée


def test_refus_si_excel_ouvert(classeur, sauvegardes):
    (classeur.parent / "~$Suivi_CV.xlsx").touch()  # simule Excel ouvert
    with pytest.raises(ExcelOuvertError):
        mettre_a_jour_etat(classeur, "CAND-001", EtatOffre.CV_CREE, sauvegardes)
    assert lire_offres(classeur).offres[0].etat is EtatOffre.A_TRAITER  # rien n'a changé


def test_id_introuvable(classeur, sauvegardes):
    with pytest.raises(IdIntrouvableError):
        mettre_a_jour_etat(classeur, "CAND-999", EtatOffre.CV_CREE, sauvegardes)


def test_erreur_dans_le_bloc_rien_n_est_enregistre(classeur, sauvegardes):
    with pytest.raises(RuntimeError):
        with classeur_en_ecriture(classeur, sauvegardes) as wb:
            wb["Offres_A_Traiter"]["C2"] = "cv créé"
            raise RuntimeError("panne simulée en plein milieu")

    assert lire_offres(classeur).offres[0].etat is EtatOffre.A_TRAITER
    # et aucun fichier temporaire ne traîne dans le dossier
    assert sorted(p.name for p in classeur.parent.glob("*.xlsx")) == ["Suivi_CV.xlsx"]


# --- Feuille 2 : enregistrer_candidature ---------------------------------------
def test_candidature_creee_sur_la_premiere_ligne_vide(classeur, sauvegardes):
    action, ligne = enregistrer_candidature(
        classeur, Candidature(id="CAND-001", entreprise="ACME", intitule_poste="Data Analyst"),
        sauvegardes,
    )
    assert (action, ligne) == ("créée", 2)
    c = lire_candidatures(classeur).candidatures[0]
    assert (c.id, c.entreprise, c.intitule_poste) == ("CAND-001", "ACME", "Data Analyst")


def test_deux_candidatures_sur_deux_lignes(classeur, sauvegardes):
    enregistrer_candidature(classeur, Candidature(id="CAND-001"), sauvegardes)
    _, ligne = enregistrer_candidature(classeur, Candidature(id="CAND-002"), sauvegardes)
    assert ligne == 3


def test_mise_a_jour_complete_sans_effacer(classeur, sauvegardes):
    enregistrer_candidature(
        classeur, Candidature(id="CAND-001", entreprise="ACME", details_utiles="note perso"),
        sauvegardes,
    )
    action, ligne = enregistrer_candidature(
        classeur, Candidature(id="cand-001", lieu="Bordeaux"), sauvegardes
    )
    assert (action, ligne) == ("mise à jour", 2)
    c = lire_candidatures(classeur).candidatures[0]
    assert (c.entreprise, c.lieu, c.details_utiles) == ("ACME", "Bordeaux", "note perso")
    assert len(lire_candidatures(classeur).candidatures) == 1  # pas de doublon


def test_colonne_resume_renommee_en_details_utiles(classeur, sauvegardes):
    enregistrer_candidature(classeur, Candidature(id="CAND-001"), sauvegardes)
    entetes = [c.value for c in load_workbook(classeur)["Suivi_Candidatures"][1]]
    assert "Détails utiles" in entetes and "Résumé de l'offre" not in entetes


def test_date_ecrite_au_format_francais(classeur, sauvegardes):
    enregistrer_candidature(
        classeur, Candidature(id="CAND-001", date_envoi=date(2026, 12, 7)), sauvegardes
    )
    cellule = load_workbook(classeur)["Suivi_Candidatures"]["B2"]
    assert cellule.number_format == "DD/MM/YYYY"
    assert lire_candidatures(classeur).candidatures[0].date_envoi == date(2026, 12, 7)


def test_liens_cliquables_avec_texte_court(classeur, sauvegardes, tmp_path):
    pdf = tmp_path / "Liste CV" / "CAND-001_CV_ACME.pdf"
    _, ligne = enregistrer_candidature(
        classeur,
        Candidature(id="CAND-001", lien_offre="https://exemple.fr/offre/1", chemin_pdf_cv=str(pdf)),
        sauvegardes,
    )
    feuille = load_workbook(classeur)["Suivi_Candidatures"]
    entetes = {c.value: c.column for c in feuille[1]}
    lien = feuille.cell(ligne, entetes["Lien offre"])
    cv = feuille.cell(ligne, entetes["CV PDF"])  # ancien nom « Chemin PDF CV » renommé
    assert (lien.value, lien.hyperlink.target) == ("Lien Candidature", "https://exemple.fr/offre/1")
    assert cv.value == "CAND-001_CV_ACME.pdf"  # on voit le nom du fichier…
    assert cv.hyperlink.target == pdf.as_uri()  # …le clic ouvre le PDF
    # À la relecture, le programme retrouve bien l'adresse (pas « Lien Candidature »).
    assert lire_candidatures(classeur).candidatures[0].lien_offre == "https://exemple.fr/offre/1"


def test_cv_cree_remplit_les_deux_feuilles(classeur, sauvegardes, tmp_path):
    pdf = tmp_path / "Liste CV" / "CAND-002_CV_ACME.pdf"
    candidature = Candidature(id="CAND-002", date_envoi=date(2026, 12, 9), chemin_pdf_cv=str(pdf))
    ligne = enregistrer_cv_cree(classeur, candidature, sauvegardes)

    assert ligne == 2
    c = lire_candidatures(classeur).candidatures[0]
    assert c.date_envoi == date(2026, 12, 9)
    assert c.chemin_pdf_cv == pdf.as_uri()  # lien vers le PDF
    etats = {o.id: o.etat for o in lire_offres(classeur).offres}
    assert etats == {"CAND-001": EtatOffre.A_TRAITER, "CAND-002": EtatOffre.CV_CREE}


def test_cv_cree_id_inconnu_feuille_1_inchangee(classeur, sauvegardes):
    with pytest.raises(IdIntrouvableError):
        enregistrer_cv_cree(classeur, Candidature(id="CAND-999"), sauvegardes)
    assert all(o.etat == EtatOffre.A_TRAITER for o in lire_offres(classeur).offres)
    assert lire_candidatures(classeur).candidatures == []  # feuille 2 non plus


def test_colonne_reponse_ajoutee_avant_details(classeur, sauvegardes):
    enregistrer_candidature(
        classeur, Candidature(id="CAND-001", details_utiles="ma note", lien_offre="https://x.fr"),
        sauvegardes,
    )
    feuille = load_workbook(classeur)["Suivi_Candidatures"]
    entetes = [c.value for c in feuille[1]]
    assert entetes[-3:] == ["Lettre PDF", "Réponse entreprise", "Détails utiles"]
    assert feuille["M2"].value == "ma note"  # « Détails utiles » décalée d'une colonne, avec son contenu
    assert feuille["I2"].hyperlink.target == "https://x.fr"  # les liens n'ont pas bougé
    assert any("L2" in str(v.sqref) for v in feuille.data_validations.dataValidation)  # liste oui/non


def test_colonne_reponse_ajoutee_une_seule_fois(classeur, sauvegardes):
    enregistrer_candidature(classeur, Candidature(id="CAND-001"), sauvegardes)
    enregistrer_candidature(classeur, Candidature(id="CAND-002", reponse_entreprise="Oui"), sauvegardes)
    feuille = load_workbook(classeur)["Suivi_Candidatures"]
    assert [c.value for c in feuille[1]].count("Réponse entreprise") == 1
    assert lire_candidatures(classeur).candidatures[1].reponse_entreprise == "oui"
