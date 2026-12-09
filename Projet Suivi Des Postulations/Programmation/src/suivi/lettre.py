"""La lettre de motivation, sur le même principe que le CV (voir cv.py) :
- le CONTENU : un modèle Pydantic `Lettre` (à l'étape 7b, c'est Claude qui le remplira) ;
- la MISE EN PAGE : le gabarit LaTeX « modeles/lettre.tex.j2 ».

Les coordonnées (nom, téléphone, email, ville) viennent du CV : un seul endroit à tenir à jour.
"""

from datetime import date
from pathlib import Path

from pydantic import Field

from suivi.cv import (
    CV, ModeleStrict, condenser_entreprise, ecrire_et_compiler, environnement_jinja,
)

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


class Lettre(ModeleStrict):
    entreprise: str
    destinataire: str | None = None  # ex. « Mme Dupont, Responsable recrutement »
    intitule_poste: str
    salutation: str = "Madame, Monsieur,"
    paragraphes: list[str] = Field(min_length=3, max_length=6)
    formule_politesse: str = (
        "Je vous remercie pour l'attention portée à ma candidature et vous prie d'agréer, "
        "Madame, Monsieur, l'expression de mes salutations distinguées."
    )


def charger_lettre(fichier_json: Path) -> Lettre:
    return Lettre.model_validate_json(fichier_json.read_text(encoding="utf-8"))


def lieu_et_date(ville: str, jour: date) -> str:
    """(« Bordeaux, France », 9/12/2026) → « Bordeaux, le 9 décembre 2026 »."""
    ville = ville.split(",")[0].strip()  # « Bordeaux, France » → « Bordeaux »
    numero = "1er" if jour.day == 1 else str(jour.day)
    return f"{ville}, le {numero} {MOIS[jour.month - 1]} {jour.year}"


def de_ou_d(mot: str) -> str:
    """Élision : « de Data Analyst » mais « d'Environment Manager »."""
    return f"d'{mot}" if mot[:1].lower() in "aeiouyhéèêàâîôû" else f"de {mot}"


def personnaliser(lettre: Lettre, entreprise: str, intitule_poste: str) -> Lettre:
    """Remplit les repères de la lettre de référence pour une offre :
    « {entreprise} » → « ACME », « {de_poste} » → « de Data Analyst » (ou « d'… »)."""
    def remplir(texte: str) -> str:
        return texte.replace("{entreprise}", entreprise).replace("{de_poste}", de_ou_d(intitule_poste))

    return lettre.model_copy(update={
        "entreprise": entreprise,
        "intitule_poste": intitule_poste,
        "paragraphes": [remplir(p) for p in lettre.paragraphes],
    })


def rendre_tex_lettre(lettre: Lettre, cv: CV, jour: date) -> str:
    gabarit = environnement_jinja().get_template("lettre.tex.j2")
    return gabarit.render(
        lettre=lettre, cv=cv,
        lieu_date=lieu_et_date(cv.contact.ville, jour),
        objet=f"Candidature au poste {de_ou_d(lettre.intitule_poste)}",
    )


def nom_fichier_lettre(id_offre: str, entreprise: str) -> str:
    """« CAND-002_Lettre_MercatoEmploi » (sans l'extension)."""
    return f"{id_offre.strip().upper()}_Lettre_{condenser_entreprise(entreprise)}"


def generer_lettre(
    lettre: Lettre, cv: CV, nom_fichier: str, dossier_sortie: Path,
    ecraser: bool = False, jour: date | None = None,
) -> Path:
    """Crée « <dossier_sortie>/<nom_fichier>.pdf » (le .tex va dans « Sources LaTeX/ »)."""
    tex = rendre_tex_lettre(lettre, cv, jour or date.today())
    return ecrire_et_compiler(tex, nom_fichier, dossier_sortie, ecraser)
