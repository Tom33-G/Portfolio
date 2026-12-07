"""Point d'entrée en ligne de commande : `uv run suivi <commande>`.

Commandes :
- `lister` : lit l'Excel sans jamais le modifier (étape 1) ;
- `etat ID ETAT` : change l'état d'une offre dans la feuille 1 (étape 2a) ;
- `candidature ID --poste … --entreprise …` : crée ou complète la ligne de la feuille 2 (étape 2b).
"""

import argparse
import sys
from pathlib import Path

from suivi.config import FICHIER_EXCEL, excel_est_ouvert
from suivi.excel_ecriture import (
    ExcelOuvertError,
    IdIntrouvableError,
    dossier_sauvegardes_de,
    enregistrer_candidature,
    mettre_a_jour_etat,
)
from suivi.excel_io import ErreurStructureExcel, lire_candidatures, lire_offres
from suivi.models import Candidature, EtatOffre


def _raccourcir(texte: str, largeur: int) -> str:
    return texte if len(texte) <= largeur else texte[: largeur - 1] + "…"


def commande_lister(fichier_excel: Path) -> int:
    """Affiche le contenu des deux feuilles. Renvoie 0 si tout est valide, 1 sinon."""
    print(f"Classeur : {fichier_excel}\n")
    if excel_est_ouvert(fichier_excel):
        print("⚠️  Excel a ce classeur ouvert : on lit la dernière version ENREGISTRÉE.\n")

    offres = lire_offres(fichier_excel)
    candidatures = lire_candidatures(fichier_excel)

    # --- Feuille 1 : offres, regroupées par état ---------------------------------
    print("=== Feuille 1 : Offres_A_Traiter ===")
    for etat in EtatOffre:
        du_meme_etat = [o for o in offres.offres if o.etat is etat]
        print(f"\n[{etat.value}] : {len(du_meme_etat)} offre(s)")
        for offre in du_meme_etat:
            source = str(offre.lien_offre) if offre.lien_offre else f"fichier : {offre.fichier_texte}"
            print(f"  {offre.id}  (ligne {offre.ligne_excel})  {_raccourcir(source, 90)}")

    if offres.ids_reserves:
        print(f"\nID réservés sans lien ni fichier texte (ignorés) : {len(offres.ids_reserves)}")
        print(f"  de {offres.ids_reserves[0]} à {offres.ids_reserves[-1]}")

    # --- Feuille 2 : candidatures ------------------------------------------------
    print("\n=== Feuille 2 : Suivi_Candidatures ===")
    print(f"{len(candidatures.candidatures)} candidature(s) enregistrée(s)")
    for c in candidatures.candidatures:
        print(f"  {c.id}  {c.intitule_poste or '?'} chez {c.entreprise or '?'}")

    # --- Erreurs -----------------------------------------------------------------
    erreurs = [("Offres_A_Traiter", e) for e in offres.erreurs] + [
        ("Suivi_Candidatures", e) for e in candidatures.erreurs
    ]
    if erreurs:
        print(f"\n❌ {len(erreurs)} ligne(s) invalide(s), à corriger dans Excel :")
        for feuille, e in erreurs:
            print(f"  {feuille}, ligne {e.ligne} ({e.id or 'sans ID'}) : {e.message}")
        return 1

    print("\n✅ Aucune ligne invalide.")
    return 0


def commande_etat(fichier_excel: Path, id_offre: str, texte_etat: str) -> int:
    """Change l'état d'une offre. Le texte est vérifié AVANT d'ouvrir l'Excel."""
    nouvel_etat = EtatOffre.depuis_texte(texte_etat)  # lève ValueError si l'état est inconnu
    ancien = mettre_a_jour_etat(fichier_excel, id_offre, nouvel_etat)
    print(f"✅ {id_offre.upper()} : « {ancien} » → « {nouvel_etat.value} »")
    print(f"   Sauvegarde de l'ancienne version dans : {dossier_sauvegardes_de(fichier_excel)}")
    return 0


def commande_candidature(fichier_excel: Path, args: argparse.Namespace) -> int:
    """Crée ou complète la ligne d'une candidature dans la feuille 2."""
    # Le lien entre les deux feuilles : l'ID doit exister dans la feuille 1.
    offres = {o.id: o for o in lire_offres(fichier_excel).offres}
    id_offre = args.id.strip().upper()
    if id_offre not in offres:
        raise IdIntrouvableError(
            f"ID « {args.id} » absent (ou sans lien) dans la feuille 1 : ajoute d'abord l'offre."
        )
    offre = offres[id_offre]

    candidature = Candidature(
        id=id_offre,
        intitule_poste=args.poste,
        entreprise=args.entreprise,
        lieu=args.lieu,
        salaire=args.salaire,
        application=args.application,
        details_utiles=args.details,
        # recopié depuis la feuille 1 : le lien de l'offre, ou à défaut le fichier texte
        lien_offre=str(offre.lien_offre) if offre.lien_offre else offre.fichier_texte,
    )
    action, ligne = enregistrer_candidature(fichier_excel, candidature)
    print(f"✅ {id_offre} : ligne {ligne} de la feuille 2 {action}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="suivi", description="Suivi des candidatures")
    parser.add_argument(
        "--excel", type=Path, default=FICHIER_EXCEL,
        help=f"chemin du classeur (par défaut : {FICHIER_EXCEL.name})",
    )
    sous_commandes = parser.add_subparsers(dest="commande", required=True)
    sous_commandes.add_parser("lister", help="afficher les offres et candidatures (lecture seule)")
    parser_etat = sous_commandes.add_parser("etat", help="changer l'état d'une offre (feuille 1)")
    parser_etat.add_argument("id", help="ID de l'offre, ex. CAND-001")
    parser_etat.add_argument("etat", help='nouvel état, ex. "cv créé" (avec guillemets)')
    parser_cand = sous_commandes.add_parser(
        "candidature", help="créer ou compléter une candidature (feuille 2)"
    )
    parser_cand.add_argument("id", help="ID de l'offre, ex. CAND-001")
    for option in ("poste", "entreprise", "lieu", "salaire", "application", "details"):
        parser_cand.add_argument(f"--{option}", help="texte à écrire (facultatif)")
    args = parser.parse_args()

    try:
        if args.commande == "lister":
            sys.exit(commande_lister(args.excel))
        if args.commande == "etat":
            sys.exit(commande_etat(args.excel, args.id, args.etat))
        if args.commande == "candidature":
            sys.exit(commande_candidature(args.excel, args))
    except (
        FileNotFoundError, ErreurStructureExcel, ExcelOuvertError, IdIntrouvableError, ValueError,
    ) as erreur:
        print(f"❌ {erreur}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
