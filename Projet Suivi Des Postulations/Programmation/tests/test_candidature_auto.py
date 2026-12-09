"""Test de bout en bout d'une offre (étape 8) : faux Claude, faux CV, Excel temporaire.
Le vrai Tectonic compile les PDF (test sauté s'il est absent)."""

import json
import shutil
from datetime import date
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from suivi.adaptation import AdaptationCV, LettreAdaptee
from suivi.candidature_auto import deja_faits, traiter_offre
from suivi.excel_io import lire_candidatures, lire_offres
from suivi.extraction import InfosOffre
from suivi.models import EtatOffre
from test_cv import FAUX_CV

pytestmark = pytest.mark.skipif(shutil.which("tectonic") is None, reason="Tectonic absent")

PARAGRAPHES = ["Je candidate au poste {de_poste} chez {entreprise}. " * 3, "Mon expérience. " * 8, "Ma motivation. " * 8]

# Ce que le faux Claude répond, selon le formulaire demandé (output_format).
REPONSES = {
    InfosOffre: InfosOffre(
        entreprise="ACME Services SAS", entreprise_courte="ACME", intitule_poste="Data Analyst",
        lieu="Lyon", salaire=None, application=None, mots_cles=["SQL"], resume="Analyse de données.",
    ),
    AdaptationCV: AdaptationCV(
        titre="Data Analyst", profil="Analyste BI.", ordre_puces_experiences=[[1, 0]],
        ordre_competences=[[1, 0]],
    ),
    LettreAdaptee: LettreAdaptee(paragraphes=[
        "Je candidate au poste de Data Analyst chez ACME, avec plaisir. " * 2,
        "J'ai travaillé avec SQL et Power BI chez ACME. " * 2,
        "Votre équipe me motive beaucoup. " * 3,
    ]),
}


class FauxClient:
    def __init__(self):
        self.formats = []  # l'ordre des appels
        self.messages = SimpleNamespace(parse=self._parse)

    def _parse(self, **arguments):
        self.formats.append(arguments["output_format"])
        return SimpleNamespace(stop_reason="end_turn", parsed_output=REPONSES[arguments["output_format"]])


@pytest.fixture
def dossiers(tmp_path):
    wb = Workbook()
    f1 = wb.active
    f1.title = "Offres_A_Traiter"
    f1.append(["ID", "Lien Offre", "Etat", "Fichier Texte"])
    f1.append(["CAND-001", "https://www.hellowork.com/offre/1", "à traiter", None])
    f2 = wb.create_sheet("Suivi_Candidatures")
    f2.append(["ID", "Date d'envoi", "Date de relance", "Application", "Intitulé du poste",
               "Entreprise", "Lieu", "Salaire", "Lien offre", "CV PDF", "Lettre PDF",
               "Détails utiles"])
    wb.save(tmp_path / "suivi.xlsx")
    (tmp_path / "cv.json").write_text(json.dumps(FAUX_CV), encoding="utf-8")
    (tmp_path / "lettre.json").write_text(json.dumps(
        {"entreprise": "{entreprise}", "intitule_poste": "{poste}", "paragraphes": PARAGRAPHES}
    ), encoding="utf-8")
    return tmp_path


def test_une_offre_de_bout_en_bout(dossiers):
    excel = dossiers / "suivi.xlsx"
    offre = lire_offres(excel).offres[0]
    client = FauxClient()

    res = traiter_offre(
        offre, "Texte de l'offre", excel, dossier_cv=dossiers / "CV", dossier_lettres=dossiers / "Lettres",
        fichier_lettre=dossiers / "lettre.json", fichier_cv=dossiers / "cv.json", client=client,
    )

    # 3 appels à Claude, dont UNE seule lecture de l'offre.
    assert client.formats == [InfosOffre, AdaptationCV, LettreAdaptee]
    # Les deux PDF, bien nommés.
    assert res.cv.pdf.name == "CAND-001_CV_ACME.pdf" and res.cv.pdf.exists()
    assert res.lettre.pdf.name == "CAND-001_Lettre_ACME.pdf" and res.lettre.pdf.exists()
    assert deja_faits("CAND-001", dossiers / "CV", dossiers / "Lettres") == [res.cv.pdf, res.lettre.pdf]
    assert res.avertissements == []
    # L'Excel : feuille 2 complète, feuille 1 en « cv créé ».
    ligne = lire_candidatures(excel).candidatures[0]
    assert (ligne.entreprise, ligne.application, ligne.date_envoi) == ("ACME Services SAS", "HelloWork", date.today())
    assert ligne.chemin_pdf_cv == res.cv.pdf.as_uri() and ligne.chemin_pdf_lettre == res.lettre.pdf.as_uri()
    assert lire_offres(excel).offres[0].etat is EtatOffre.CV_CREE
