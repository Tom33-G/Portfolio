"""Tests de la préparation des textes : faux Excel, fausses pages web, dossier temporaire."""

import httpx
import pytest
from openpyxl import Workbook

from suivi.excel_ecriture import ExcelOuvertError
from suivi.excel_io import lire_offres
from suivi.models import EtatOffre
from suivi.textes_offres import StatutTexte, lire_texte, obtenir_texte, preparer_textes

TEXTE_OFFRE = "\n".join(
    f"<p>Mission {n} : analyser les données, construire des tableaux de bord Power BI "
    f"et accompagner l'équipe {n} grâce à SQL et Python.</p>"
    for n in range(1, 9)
)
PAGE_OFFRE = f"<html><body><article><h1>Data Analyst</h1>{TEXTE_OFFRE}</article></body></html>"
TEXTE_COLLE = "Data Analyst H/F chez ACME. " * 20  # environ 560 caractères, collé à la main


def faux_internet(requete: httpx.Request) -> httpx.Response:
    """exemple.fr/ok renvoie une offre ; tout le reste est refusé (429)."""
    if requete.url.path == "/ok":
        return httpx.Response(200, html=PAGE_OFFRE)
    return httpx.Response(429)


@pytest.fixture
def client():
    return httpx.Client(transport=httpx.MockTransport(faux_internet))


@pytest.fixture
def excel(tmp_path):
    wb = Workbook()
    f1 = wb.active
    f1.title = "Offres_A_Traiter"
    f1.append(["ID", "Lien Offre", "Etat", "Fichier Texte"])
    f1.append(["CAND-001", "https://exemple.fr/ok", "à traiter", None])
    f1.append(["CAND-002", "https://exemple.fr/bloque", "à traiter", None])
    f1.append(["CAND-003", "https://exemple.fr/ok", "cv créé", None])
    wb.create_sheet("Suivi_Candidatures").append(["ID"])
    chemin = tmp_path / "Suivi_CV.xlsx"
    wb.save(chemin)
    return chemin


@pytest.fixture
def dossier(tmp_path):
    d = tmp_path / "Offres texte"
    d.mkdir()
    return d


def preparer(excel, dossier, client):
    """Raccourci : lit les offres puis lance preparer_textes, sans pause."""
    return preparer_textes(lire_offres(excel).offres, excel, dossier, client, pause=0)


# --- lire_texte ----------------------------------------------------------------
def test_lignes_commentaires_ignorees(tmp_path):
    fichier = tmp_path / "CAND-001.txt"
    fichier.write_text("# une note\n# une autre\n" + TEXTE_COLLE, encoding="utf-8")
    assert lire_texte(fichier) == TEXTE_COLLE.strip()


def test_modele_non_rempli_considere_comme_vide(tmp_path):
    fichier = tmp_path / "CAND-001.txt"
    fichier.write_text("# Colle le texte ici\n\n", encoding="utf-8")
    assert lire_texte(fichier) is None
    assert lire_texte(tmp_path / "absent.txt") is None


# --- preparer_textes -----------------------------------------------------------
def test_telechargement_ou_fichier_a_fournir(excel, dossier, client):
    resultats = {r.id: r for r in preparer(excel, dossier, client)}

    assert set(resultats) == {"CAND-001", "CAND-002"}  # CAND-003 (cv créé) ignorée
    assert resultats["CAND-001"].statut is StatutTexte.TELECHARGE
    assert "tableaux de bord Power BI" in lire_texte(dossier / "CAND-001.txt")
    assert resultats["CAND-002"].statut is StatutTexte.A_FOURNIR
    assert "429" in resultats["CAND-002"].raison


def test_excel_mis_a_jour(excel, dossier, client):
    preparer(excel, dossier, client)

    offres = {o.id: o for o in lire_offres(excel).offres}
    assert offres["CAND-001"].etat is EtatOffre.A_TRAITER
    assert offres["CAND-002"].etat is EtatOffre.FICHIER_TEXTE_NECESSAIRE
    assert offres["CAND-002"].fichier_texte == str(dossier / "CAND-002.txt")
    assert offres["CAND-003"].fichier_texte is None  # pas touchée


def test_une_seule_sauvegarde_pour_tout_le_lot(excel, dossier, client):
    preparer(excel, dossier, client)
    assert len(list((excel.parent / "Sauvegardes Excel").glob("*.xlsx"))) == 1


def test_modele_cree_puis_texte_colle_puis_relance(excel, dossier, client):
    preparer(excel, dossier, client)
    modele = dossier / "CAND-002.txt"
    assert "Colle-le SOUS ces lignes" in modele.read_text(encoding="utf-8")

    # Tu colles le texte sous les lignes # et tu enregistres…
    modele.write_text(modele.read_text(encoding="utf-8") + TEXTE_COLLE, encoding="utf-8")
    resultats = {r.id: r for r in preparer(excel, dossier, client)}

    assert resultats["CAND-002"].statut is StatutTexte.DISPONIBLE
    assert {o.id: o.etat for o in lire_offres(excel).offres}["CAND-002"] is EtatOffre.A_TRAITER


def test_texte_deja_present_pas_de_nouveau_telechargement(excel, dossier):
    (dossier / "CAND-001.txt").write_text(TEXTE_COLLE, encoding="utf-8")

    def interdit(requete):
        raise AssertionError(f"téléchargement inattendu : {requete.url}")

    offre = lire_offres(excel).offres[0]
    resultat = obtenir_texte(offre, dossier, httpx.Client(transport=httpx.MockTransport(interdit)))
    assert resultat.statut is StatutTexte.DISPONIBLE


def test_modele_jamais_ecrase(excel, dossier, client):
    (dossier / "CAND-002.txt").write_text("# mes notes à moi\n", encoding="utf-8")
    preparer(excel, dossier, client)
    assert (dossier / "CAND-002.txt").read_text(encoding="utf-8") == "# mes notes à moi\n"


def test_excel_ouvert_refuse_avant_tout_telechargement(excel, dossier):
    (excel.parent / "~$Suivi_CV.xlsx").touch()

    def interdit(requete):
        raise AssertionError("aucun téléchargement ne devait partir")

    with pytest.raises(ExcelOuvertError):
        preparer(excel, dossier, httpx.Client(transport=httpx.MockTransport(interdit)))
