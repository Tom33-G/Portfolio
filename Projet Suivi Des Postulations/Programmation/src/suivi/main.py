"""Point d'entrée en ligne de commande : `uv run suivi <commande>`.

Étape 1 : une seule commande, `lister`, qui lit l'Excel sans jamais le modifier.
"""

import argparse
import sys
from pathlib import Path

from suivi.config import FICHIER_EXCEL, excel_est_ouvert
from suivi.excel_io import ErreurStructureExcel, lire_candidatures, lire_offres
from suivi.models import EtatOffre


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


def main() -> None:
    parser = argparse.ArgumentParser(prog="suivi", description="Suivi des candidatures")
    parser.add_argument(
        "--excel", type=Path, default=FICHIER_EXCEL,
        help=f"chemin du classeur (par défaut : {FICHIER_EXCEL.name})",
    )
    sous_commandes = parser.add_subparsers(dest="commande", required=True)
    sous_commandes.add_parser("lister", help="afficher les offres et candidatures (lecture seule)")
    args = parser.parse_args()

    try:
        if args.commande == "lister":
            sys.exit(commande_lister(args.excel))
    except (FileNotFoundError, ErreurStructureExcel) as erreur:
        print(f"❌ {erreur}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
