"""Étape 9a : la feuille « Interface » de l'Excel, pour tout lancer en un clic.

Les « boutons » sont des CELLULES colorées avec un lien vers un petit script
(dossier `commandes/`, étape 9b). Pourquoi pas de vrais boutons dessinés ?
openpyxl efface les dessins à chaque écriture ; les cellules, couleurs et liens survivent.
"""

from pathlib import Path

from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from suivi.config import DOSSIER_PROGRAMMATION
from suivi.excel_ecriture import classeur_en_ecriture

NOM_FEUILLE = "Interface"
DOSSIER_COMMANDES = DOSSIER_PROGRAMMATION / "commandes"  # les scripts .command (étape 9b)

# Les deux réglages que les scripts liront (étape 9b).
CELLULE_ID = "C10"
CELLULE_ECRASER = "C11"

# --- Les boutons : (texte, script, explication, coût) ------------------------------------
BOUTON_PRINCIPAL = (
    "▶  CANDIDATER", "Candidater",
    "Fait tout pour les offres « à traiter » : lit l'annonce, crée le CV et la lettre "
    "adaptés, remplit le tableau. Te demande de confirmer avant de commencer.",
    "≈ 0,2 centime par offre",
)
GROUPES = [
    ("🔍  Vérifier (gratuit, ne modifie rien d'important)", [
        ("Vérifier le tableau", "Lister",
         "Affiche les offres et candidatures, et signale les lignes mal remplies.", "Gratuit"),
        ("Préparer les textes", "Textes",
         "Télécharge le texte des offres. Si un site bloque, crée un fichier à remplir à la main.",
         "Gratuit"),
    ]),
    ("🎯  Une seule offre (remplis d'abord l'ID ci-dessus)", [
        ("Voir les infos de l'offre", "Extraire",
         "Affiche ce que Claude comprend de l'offre (entreprise, poste, salaire…). N'écrit rien.",
         "≈ 0,03 centime"),
        ("Refaire le CV", "CV",
         "Crée à nouveau le CV de cette offre, puis met à jour le tableau.", "≈ 0,1 centime"),
        ("Refaire la lettre", "Lettre",
         "Crée à nouveau la lettre de motivation de cette offre, puis met à jour le tableau.",
         "≈ 0,1 centime"),
        ("Remettre « à traiter »", "RemettreATraiter",
         "Remet l'offre en « à traiter », pour que ▶ CANDIDATER la refasse.", "Gratuit"),
    ]),
    ("📂  Outils", [
        ("Ouvrir les CV et lettres", "OuvrirDossiers",
         "Ouvre les dossiers « Liste CV » et « Liste Lettres de motivations ».", "Gratuit"),
    ]),
]

INFO_TITRE = "À quoi sert ce fichier ?"  # 32 caractères au plus (limite d'Excel)
INFO_TEXTE = (  # 255 caractères au plus (limite d'Excel)
    "Il suit tes candidatures. Pour chaque offre, un programme lit l'annonce, crée un CV "
    "et une lettre adaptés grâce à l'IA Claude, puis remplit ce tableau. Clique sur un "
    "bouton bleu : une fenêtre s'ouvre et fait le travail."
)

# --- Le style ----------------------------------------------------------------------------
BLEU, BLEU_CLAIR, VERT, JAUNE, GRIS = "1F4E79", "DDEBF7", "548235", "FFF2CC", "595959"
_trait = Side(style="thin", color="BFBFBF")
CADRE = Border(left=_trait, right=_trait, top=_trait, bottom=_trait)


def _ecrire(feuille: Worksheet, cellule: str, texte: str, **style) -> None:
    feuille[cellule].value = texte
    for nom, valeur in style.items():
        setattr(feuille[cellule], nom, valeur)


def _bouton(feuille: Worksheet, ligne: int, bouton: tuple, couleur: str, grand: bool = False) -> None:
    """Une ligne : [bouton cliquable] [explication] [coût]."""
    texte, script, explication, cout = bouton
    cellule = feuille.cell(ligne, 2, texte)
    cellule.hyperlink = (DOSSIER_COMMANDES / f"{script}.command").as_uri()
    cellule.font = Font(bold=True, color="FFFFFF", size=14 if grand else 11)
    cellule.fill = PatternFill("solid", start_color=couleur)
    cellule.alignment = Alignment(horizontal="center", vertical="center")
    cellule.border = CADRE
    _ecrire(feuille, f"C{ligne}", explication, alignment=Alignment(wrap_text=True, vertical="center"))
    _ecrire(feuille, f"D{ligne}", cout, font=Font(italic=True, color=GRIS),
            alignment=Alignment(horizontal="center", vertical="center"))
    feuille.row_dimensions[ligne].height = 42 if grand else 34


def _titre_de_bloc(feuille: Worksheet, ligne: int, texte: str) -> None:
    _ecrire(feuille, f"B{ligne}", texte, font=Font(bold=True, size=12, color=BLEU))
    feuille.row_dimensions[ligne].height = 24


def construire_interface(feuille: Worksheet) -> None:
    """Remplit une feuille vide avec l'interface."""
    feuille.sheet_view.showGridLines = False  # plus propre, sans quadrillage
    for colonne, largeur in {"A": 3, "B": 30, "C": 70, "D": 22}.items():
        feuille.column_dimensions[colonne].width = largeur

    # En-tête + (i)
    _ecrire(feuille, "B2", "Assistant candidatures", font=Font(bold=True, size=20, color=BLEU))
    feuille.row_dimensions[2].height = 32
    _ecrire(feuille, "D2", "ⓘ  Info (clique ici)", font=Font(bold=True, color="FFFFFF"),
            fill=PatternFill("solid", start_color=GRIS),
            alignment=Alignment(horizontal="center", vertical="center"))
    info = DataValidation(allow_blank=True, showInputMessage=True,
                          promptTitle=INFO_TITRE, prompt=INFO_TEXTE)
    info.add("D2")  # cliquer sur la cellule affiche la bulle d'explication
    feuille.add_data_validation(info)
    feuille["D2"].comment = Comment(INFO_TEXTE, "Assistant")  # aussi au survol de la souris

    # Mode d'emploi
    _titre_de_bloc(feuille, 4, "Comment ça marche ?")
    etapes = [
        "1.  Dans la feuille « Offres_A_Traiter », ajoute l'offre : un ID (ex. CAND-009), "
        "le lien de l'annonce, et l'état « à traiter ».",
        "2.  Reviens ici et clique sur ▶ CANDIDATER. Une fenêtre noire (le Terminal) s'ouvre : "
        "tape « o » puis Entrée pour lancer.",
        "3.  À la fin, l'Excel se rouvre tout seul : dans « Suivi_Candidatures », clique sur le "
        "nom du CV ou de la lettre pour l'ouvrir.",
    ]
    for decalage, etape in enumerate(etapes):
        ligne = 5 + decalage
        feuille.merge_cells(f"B{ligne}:D{ligne}")
        _ecrire(feuille, f"B{ligne}", etape, alignment=Alignment(wrap_text=True, vertical="center"))
        feuille.row_dimensions[ligne].height = 30

    # Réglages
    _titre_de_bloc(feuille, 9, "Réglages (facultatif)")
    for cellule, libelle, valeur, aide in [
        (CELLULE_ID, "ID de l'offre", None, "Vide = toutes les offres. Exemple : CAND-006"),
        (CELLULE_ECRASER, "Refaire si déjà fait ?", "non",
         "« oui » = remplace le CV et la lettre déjà créés"),
    ]:
        ligne = int(cellule[1:])
        _ecrire(feuille, f"B{ligne}", libelle, font=Font(bold=True),
                alignment=Alignment(horizontal="right", vertical="center"))
        _ecrire(feuille, cellule, valeur, fill=PatternFill("solid", start_color=JAUNE), border=CADRE,
                alignment=Alignment(horizontal="center", vertical="center"))
        _ecrire(feuille, f"D{ligne}", aide, font=Font(italic=True, color=GRIS, size=9),
                alignment=Alignment(wrap_text=True, vertical="center"))
        feuille.row_dimensions[ligne].height = 26
    oui_non = DataValidation(type="list", formula1='"oui,non"', allow_blank=True)
    oui_non.add(CELLULE_ECRASER)
    feuille.add_data_validation(oui_non)

    # Boutons
    _titre_de_bloc(feuille, 13, "Lancer")
    _bouton(feuille, 14, BOUTON_PRINCIPAL, VERT, grand=True)
    ligne = 16
    for titre, boutons in GROUPES:
        _titre_de_bloc(feuille, ligne, titre)
        for bouton in boutons:
            ligne += 1
            _bouton(feuille, ligne, bouton, BLEU)
        ligne += 2

    # Rappel
    feuille.merge_cells(f"B{ligne}:D{ligne}")
    _ecrire(feuille, f"B{ligne}",
            "⚠️  Pendant qu'un programme tourne, ne rouvre pas l'Excel : il se rouvre tout seul à la fin.",
            font=Font(italic=True, color="C00000"), fill=PatternFill("solid", start_color=BLEU_CLAIR),
            alignment=Alignment(wrap_text=True, vertical="center"))
    feuille.row_dimensions[ligne].height = 28


def installer_interface(fichier_excel: Path, dossier_sauvegardes: Path | None = None) -> None:
    """(Re)crée la feuille « Interface » en première position. Les autres feuilles ne
    bougent pas ; l'ID et le réglage « Refaire » déjà saisis sont repris."""
    with classeur_en_ecriture(fichier_excel, dossier_sauvegardes) as classeur:
        anciens = {}
        if NOM_FEUILLE in classeur.sheetnames:
            ancienne = classeur[NOM_FEUILLE]
            anciens = {c: ancienne[c].value for c in (CELLULE_ID, CELLULE_ECRASER)}
            classeur.remove(ancienne)
        feuille = classeur.create_sheet(NOM_FEUILLE, 0)  # 0 = en première position
        construire_interface(feuille)
        for cellule, valeur in anciens.items():
            if valeur is not None:
                feuille[cellule].value = valeur
        # La feuille affichée à l'ouverture. On désélectionne les autres onglets :
        # sinon Excel les « groupe », et une saisie s'écrirait dans toutes.
        for autre in classeur.worksheets:
            autre.sheet_view.tabSelected = False
        feuille.sheet_view.tabSelected = True
        classeur.active = 0
