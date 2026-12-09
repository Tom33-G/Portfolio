"""Point d'entrée en ligne de commande : `uv run suivi <commande>`.

Commandes :
- `lister` : lit l'Excel sans jamais le modifier (étape 1) ;
- `etat ID ETAT` : change l'état d'une offre dans la feuille 1 (étape 2a) ;
- `candidature ID --poste … --entreprise …` : crée ou complète la ligne de la feuille 2 (étape 2b) ;
- `recuperer ID` : affiche le texte de l'offre récupéré depuis son lien (étape 3a, sans rien enregistrer) ;
- `textes` : prépare le texte de toutes les offres dans « Offres texte/ » (étape 3b) ;
- `compiler FICHIER.tex` : compile un fichier LaTeX en PDF avec Tectonic (étape 4a) ;
- `generer-cv FICHIER.json` : fabrique le .tex puis le PDF d'un CV à partir de ses données (étape 4b) ;
- `extraire ID [--enregistrer]` : demande à Claude Haiku les infos de l'offre, les affiche
  (étape 5a) et, avec --enregistrer, remplit les cases vides de la feuille 2 (étape 5b) ;
- `adapter-cv ID` : CV adapté à l'offre par Claude, en PDF dans « Liste CV » (étape 6a),
  puis Excel mis à jour : date d'envoi, chemin du CV, état « cv créé » (étape 6b) ;
- `generer-lettre FICHIER.json` : fabrique le PDF d'une lettre à partir de ses données (étape 7a) ;
- `adapter-lettre ID` : lettre de référence adaptée par Claude (surtout le 2e paragraphe, d'après le CV),
  en PDF dans « Liste Lettres de motivations », puis colonne « Lettre PDF » remplie (étape 7b) ;
- `interface` : (re)crée la feuille « Interface » de l'Excel, avec ses boutons (étape 9a) ;
- `candidater` : tout d'un coup pour chaque offre « à traiter » : textes, CV, lettre, Excel (étape 8).
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from suivi.config import (
    DOSSIER_CV_GENERES, DOSSIER_CV_PRINCIPAUX, DOSSIER_LETTRES_GENEREES, FICHIER_EXCEL,
    excel_est_ouvert,
)
from suivi.excel_ecriture import (
    ExcelOuvertError,
    IdIntrouvableError,
    dossier_sauvegardes_de,
    enregistrer_candidature,
    enregistrer_cv_cree,
    mettre_a_jour_etat,
)
from suivi.excel_io import ErreurStructureExcel, lire_candidatures, lire_offres
from pydantic import ValidationError

from suivi.adaptation import choisir_cv_de_base, est_sur_mesure
from suivi.candidature_auto import (
    deja_faits, preparer_ligne, produire_cv, produire_lettre, traiter_offre,
)
from suivi.extraction import ErreurExtraction, creer_client, extraire_infos, vers_candidature
from suivi.cv import charger_cv, generer_cv, nom_fichier_cv
from suivi.interface import NOM_FEUILLE, installer_interface
from suivi.lettre import charger_lettre, generer_lettre, nom_fichier_lettre
from suivi.latex import ErreurCompilation, compiler_pdf
from suivi.models import Candidature, EtatOffre
from suivi.recuperation import RecuperationImpossible, normaliser_url, recuperer_texte
from suivi.textes_offres import StatutTexte, chemin_texte, lire_texte, preparer_textes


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


def commande_recuperer(fichier_excel: Path, id_offre: str) -> int:
    """Récupère et affiche le début du texte d'une offre. N'écrit rien."""
    offres = {o.id: o for o in lire_offres(fichier_excel).offres}
    offre = offres.get(id_offre.strip().upper())
    if offre is None or offre.lien_offre is None:
        raise IdIntrouvableError(f"« {id_offre} » : pas d'offre avec un lien dans la feuille 1")

    url = normaliser_url(str(offre.lien_offre))
    print(f"Lien utilisé : {url}\n")
    try:
        texte = recuperer_texte(url)
    except RecuperationImpossible as raison:
        print(f"📄 Récupération impossible : {raison}")
        print("   → il faudra fournir le texte de l'offre dans un fichier (étape 3b).")
        return 1

    print(texte[:1500])
    if len(texte) > 1500:
        print("[…]")
    print(f"\n✅ {len(texte)} caractères récupérés.")
    return 0


def commande_textes(fichier_excel: Path, id_offre: str | None) -> int:
    """Prépare le texte des offres, puis met à jour l'Excel. Renvoie 1 s'il reste des textes à fournir."""
    offres = lire_offres(fichier_excel).offres
    if id_offre:
        offres = [o for o in offres if o.id == id_offre.strip().upper()]
        if not offres:
            raise IdIntrouvableError(f"« {id_offre} » : pas d'offre valide dans la feuille 1")

    print("Préparation des textes (pause de 2 s entre deux téléchargements)…\n")
    resultats = preparer_textes(offres, fichier_excel)

    icones = {StatutTexte.DISPONIBLE: "📂", StatutTexte.TELECHARGE: "✅", StatutTexte.A_FOURNIR: "📄"}
    for r in resultats:
        print(f"{icones[r.statut]} {r.id} : {r.statut.value}" + (f" ({r.raison})" if r.raison else ""))

    a_fournir = [r for r in resultats if r.statut is StatutTexte.A_FOURNIR]
    print(f"\n{len(resultats) - len(a_fournir)} texte(s) prêt(s), {len(a_fournir)} à fournir.")
    if a_fournir:
        print("\nPour chaque 📄 : ouvre le fichier, colle le texte de l'offre sous les lignes #,")
        print("enregistre, puis relance « uv run suivi textes ». Pour ouvrir le premier :")
        print(f'  open -e "{a_fournir[0].chemin}"')
        return 1
    return 0


def commande_compiler(fichier_tex: Path, dossier_sortie: Path | None, ecraser: bool) -> int:
    """Compile un .tex en PDF et affiche le chemin du PDF."""
    print(f"Compilation de {fichier_tex.name}…")
    pdf = compiler_pdf(fichier_tex.resolve(), dossier_sortie, ecraser)
    print(f"✅ PDF créé : {pdf}")
    print(f'   Pour l\'ouvrir : open "{pdf}"')
    return 0


def commande_generer_cv(fichier_json: Path, args: argparse.Namespace) -> int:
    """Données JSON → .tex (gabarit Jinja2) → PDF (Tectonic), rangé dans « Liste CV »."""
    infos = (args.id, args.entreprise)
    if any(infos) and not all(infos):
        print("❌ --id et --entreprise vont ensemble : donne les deux.", file=sys.stderr)
        return 2
    try:
        cv = charger_cv(fichier_json)
    except ValidationError as erreur:
        print(f"❌ {fichier_json.name} est mal formé :\n{erreur}", file=sys.stderr)
        return 2

    nom = nom_fichier_cv(*infos) if all(infos) else fichier_json.stem
    dossier = (args.sortie or DOSSIER_CV_GENERES).resolve()
    print(f"Génération de « {nom} »…")
    pdf = generer_cv(cv, nom, dossier, args.ecraser)
    print(f"✅ PDF   : {pdf}")
    print(f"   LaTeX : {pdf.parent / 'Sources LaTeX' / pdf.with_suffix('.tex').name}")
    print(f'   Pour l\'ouvrir : open "{pdf}"')
    return 0


def commande_extraire(fichier_excel: Path, id_offre: str, enregistrer: bool) -> int:
    """Lit « Offres texte/<ID>.txt », l'envoie à Claude, affiche le résultat
    et, si demandé, l'enregistre dans la feuille 2."""
    id_offre = id_offre.strip().upper()
    fichier = chemin_texte(id_offre)
    texte = lire_texte(fichier)
    if texte is None:
        print(f"❌ texte absent ou trop court : {fichier}\n   Lance d'abord « uv run suivi textes ».",
              file=sys.stderr)
        return 2

    if enregistrer:
        # Vérifications AVANT l'appel à Claude : on ne paie pas pour rien.
        offre = next((o for o in lire_offres(fichier_excel).offres if o.id == id_offre), None)
        if offre is None:
            raise IdIntrouvableError(f"« {id_offre} » absent de la feuille 1 : ajoute d'abord l'offre.")
        if excel_est_ouvert(fichier_excel):
            raise ExcelOuvertError("ferme Excel avant d'enregistrer (rien n'a été envoyé à Claude)")

    print(f"Envoi de {id_offre} à Claude Haiku ({len(texte)} caractères)…")
    infos = extraire_infos(texte)
    for champ, valeur in infos.model_dump().items():
        if isinstance(valeur, list):
            valeur = ", ".join(valeur)
        print(f"  {champ:<18} {valeur if valeur is not None else '—'}")
    print(f"\n  Nom du futur CV : {nom_fichier_cv(id_offre, infos.entreprise_courte)}.pdf")

    if enregistrer:
        existante = next(
            (c for c in lire_candidatures(fichier_excel).candidatures if c.id == id_offre), None
        )
        lien = str(offre.lien_offre) if offre.lien_offre else offre.fichier_texte
        candidature = vers_candidature(id_offre, infos, lien, existante)
        action, ligne = enregistrer_candidature(fichier_excel, candidature)
        print(f"✅ {id_offre} : ligne {ligne} de la feuille 2 {action} (cases vides seulement)")
    return 0


class DejaFait(Exception):
    """Le PDF existe déjà pour cet ID (et --ecraser n'a pas été donné)."""


def _verifier_avant_claude(
    fichier_excel: Path, id_offre: str, dossier: Path, genre: str, ecraser: bool
):
    """Vérifications AVANT de payer Claude. Renvoie l'offre de la feuille 1.
    `genre` vaut « CV » ou « Lettre » (c'est le milieu du nom des PDF)."""
    offre = next((o for o in lire_offres(fichier_excel).offres if o.id == id_offre), None)
    if offre is None:
        raise IdIntrouvableError(f"« {id_offre} » absent de la feuille 1 : ajoute d'abord l'offre.")
    if excel_est_ouvert(fichier_excel):
        raise ExcelOuvertError("ferme Excel avant de lancer (rien n'a été envoyé à Claude)")
    existants = sorted(dossier.glob(f"{id_offre}_{genre}_*.pdf"))
    if existants and not ecraser:
        raise DejaFait(f"{existants[0].name} existe déjà : ajoute --ecraser pour le refaire")
    return offre


def _texte_ou_erreur(id_offre: str) -> str | None:
    texte = lire_texte(chemin_texte(id_offre))
    if texte is None:
        print(f"❌ texte absent ou trop court : {chemin_texte(id_offre)}", file=sys.stderr)
    return texte


def commande_adapter_cv(
    fichier_excel: Path, id_offre: str, fichier_cv: Path | None, ecraser: bool
) -> int:
    """Texte de l'offre → infos (Claude) → CV adapté (Claude + vérifications) → PDF → Excel."""
    id_offre = id_offre.strip().upper()
    if (texte := _texte_ou_erreur(id_offre)) is None:
        return 2
    offre = _verifier_avant_claude(fichier_excel, id_offre, DOSSIER_CV_GENERES, "CV", ecraser)

    print(f"1/3 Lecture de l'offre {id_offre} par Claude…")
    infos = extraire_infos(texte)
    print(f"    {infos.intitule_poste} chez {infos.entreprise}")

    print("2/3 Adaptation du CV par Claude, puis PDF…")
    res = produire_cv(id_offre, infos, texte, fichier_cv, ecraser)
    print(f"    Titre  : {res.cv_base.titre} → {res.cv.titre}")
    print(f"    Profil : {res.cv.profil}")
    for avertissement in res.avertissements:
        print(f"    ⚠️  {avertissement} (contenu d'origine gardé)")

    print("3/3 Mise à jour de l'Excel…")
    ligne = enregistrer_cv_cree(fichier_excel, preparer_ligne(
        offre, infos, fichier_excel, date_envoi=date.today(), chemin_pdf_cv=str(res.pdf)
    ))
    print(f"✅ {id_offre} : feuille 2 ligne {ligne}, état « {EtatOffre.CV_CREE.value} »")
    print(f'   Pour ouvrir le CV : open "{res.pdf}"')
    return 0


def commande_generer_lettre(fichier_json: Path, args: argparse.Namespace) -> int:
    """Données JSON de la lettre + coordonnées du CV → PDF, rangé dans « Liste Lettres… »."""
    lettre = charger_lettre(fichier_json)
    cv = charger_cv(args.cv or DOSSIER_CV_PRINCIPAUX / "CV Data Analyst.json")
    nom = nom_fichier_lettre(args.id, lettre.entreprise) if args.id else fichier_json.stem
    pdf = generer_lettre(lettre, cv, nom, (args.sortie or DOSSIER_LETTRES_GENEREES).resolve(), args.ecraser)
    print(f"✅ PDF : {pdf}")
    print(f'   Pour l\'ouvrir : open "{pdf}"')
    return 0


def commande_adapter_lettre(
    fichier_excel: Path, id_offre: str, fichier_cv: Path | None, ecraser: bool
) -> int:
    """Lettre de référence adaptée par Claude (surtout le 2e paragraphe) → PDF → Excel."""
    id_offre = id_offre.strip().upper()
    if (texte := _texte_ou_erreur(id_offre)) is None:
        return 2
    offre = _verifier_avant_claude(fichier_excel, id_offre, DOSSIER_LETTRES_GENEREES, "Lettre", ecraser)

    print(f"1/3 Lecture de l'offre {id_offre} par Claude…")
    infos = extraire_infos(texte)
    print(f"    {infos.intitule_poste} chez {infos.entreprise}")

    print("2/3 Adaptation de la lettre par Claude, puis PDF…")
    cv = charger_cv(fichier_cv or choisir_cv_de_base(infos.intitule_poste))
    res = produire_lettre(id_offre, infos, texte, cv, ecraser)
    for avertissement in res.avertissements:
        print(f"    ⚠️  {avertissement}")
    for numero, paragraphe in enumerate(res.lettre.paragraphes, 1):
        print(f"    §{numero} {paragraphe}\n")

    print("3/3 Mise à jour de l'Excel (Lettre PDF)…")
    _, ligne = enregistrer_candidature(
        fichier_excel, preparer_ligne(offre, infos, fichier_excel, chemin_pdf_lettre=str(res.pdf))
    )
    print(f"✅ {id_offre} : feuille 2 ligne {ligne}")
    print(f'   Pour ouvrir la lettre : open "{res.pdf}"')
    return 0


COUT_PAR_OFFRE = 0.0015  # en dollars : 3 appels à Claude Haiku (estimation)


def commande_candidater(fichier_excel: Path, id_offre: str | None, oui: bool, ecraser: bool) -> int:
    """Étape 8 : pour chaque offre « à traiter », CV + lettre + Excel, en une commande."""
    offres = lire_offres(fichier_excel).offres
    if id_offre:
        offres = [o for o in offres if o.id == id_offre.strip().upper()]
        if not offres:
            raise IdIntrouvableError(f"« {id_offre} » : pas d'offre valide dans la feuille 1")

    # 1. Les textes des offres (téléchargés ou demandés), comme « suivi textes ».
    print("1. Préparation des textes des offres…")
    a_fournir = [r for r in preparer_textes(offres, fichier_excel) if r.statut is StatutTexte.A_FOURNIR]
    for r in a_fournir:
        print(f"   📄 {r.id} : texte à fournir dans « {r.chemin.name} » (offre ignorée pour l'instant)")

    # 2. Les offres prêtes : « à traiter » (relu après l'étape 1), texte présent, pas déjà faites.
    ids = {o.id for o in offres}
    pretes = []
    for offre in lire_offres(fichier_excel).offres:
        if offre.id not in ids or offre.etat is not EtatOffre.A_TRAITER:
            continue
        if (texte := lire_texte(chemin_texte(offre.id))) is None:
            continue
        if (existants := deja_faits(offre.id)) and not ecraser:
            print(f"   ⏭️  {offre.id} : déjà fait ({existants[0].name}), ajoute --ecraser pour refaire")
            continue
        pretes.append((offre, texte))
    if not pretes:
        print("\nAucune offre à traiter.")
        return 1 if a_fournir else 0

    # 3. Confirmation : on va dépenser des crédits.
    print(f"\n2. {len(pretes)} offre(s) prête(s) : {', '.join(o.id for o, _ in pretes)}")
    cout = f"{len(pretes) * COUT_PAR_OFFRE * 100:.1f}".replace(".", ",")  # virgule à la française
    print(f"   Coût estimé : environ {cout} centime(s) de dollar.")
    if not oui and input("   Continuer ? (o/n) ").strip().lower() not in ("o", "oui"):
        print("Annulé : rien n'a été envoyé à Claude.")
        return 0

    # 4. Une offre après l'autre ; une erreur n'arrête pas les suivantes.
    client = creer_client()  # un seul client pour tous les appels
    reussies, echecs = [], []
    for numero, (offre, texte) in enumerate(pretes, 1):
        print(f"\n3. [{numero}/{len(pretes)}] {offre.id}…")
        try:
            res = traiter_offre(offre, texte, fichier_excel, ecraser, client=client)
        except ExcelOuvertError:
            raise  # Excel ouvert : inutile de continuer, toutes les offres échoueraient
        except (ErreurExtraction, ErreurCompilation, ValueError) as erreur:
            print(f"   ❌ {erreur}")
            echecs.append(offre.id)
            continue
        print(f"   {res.infos.intitule_poste} chez {res.infos.entreprise}")
        if est_sur_mesure(res.infos.intitule_poste):
            print(f"   ✂️  CV sur mesure, titre « {res.cv.cv.titre} »")
        print(f"   ✅ {res.cv.pdf.name}\n   ✅ {res.lettre.pdf.name}")
        for avertissement in res.avertissements:
            print(f"   ⚠️  {avertissement}")
        reussies.append(offre.id)

    # 5. Bilan.
    print(f"\nBilan : {len(reussies)} candidature(s) prête(s)", end="")
    print(f", {len(echecs)} échec(s) : {', '.join(echecs)}" if echecs else ".")
    if reussies:
        print(f'Pour voir les PDF : open "{DOSSIER_CV_GENERES}" "{DOSSIER_LETTRES_GENEREES}"')
    return 1 if echecs or a_fournir else 0


def commande_interface(fichier_excel: Path) -> int:
    installer_interface(fichier_excel)
    print(f"✅ Feuille « {NOM_FEUILLE} » créée en première position dans {fichier_excel.name}.")
    print(f'   Pour la voir : open "{fichier_excel}"')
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
    parser_recup = sous_commandes.add_parser(
        "recuperer", help="afficher le texte d'une offre récupéré depuis son lien"
    )
    parser_recup.add_argument("id", help="ID de l'offre, ex. CAND-002")
    parser_textes = sous_commandes.add_parser(
        "textes", help="préparer le texte des offres dans « Offres texte/ » et mettre à jour l'Excel"
    )
    parser_textes.add_argument("--id", help="ne traiter qu'une offre, ex. CAND-002")
    parser_compiler = sous_commandes.add_parser("compiler", help="compiler un fichier .tex en PDF")
    parser_compiler.add_argument("fichier", type=Path, help="chemin du fichier .tex")
    parser_compiler.add_argument("--sortie", type=Path, help="dossier du PDF (défaut : celui du .tex)")
    parser_compiler.add_argument(
        "--ecraser", action="store_true", help="remplacer le PDF s'il existe déjà"
    )
    parser_gen = sous_commandes.add_parser("generer-cv", help="fabriquer le .tex et le PDF d'un CV")
    parser_gen.add_argument("fichier", type=Path, help="données du CV, ex. « CV Data Analyst.json »")
    parser_gen.add_argument("--id", help="ID de l'offre, ex. CAND-002")
    parser_gen.add_argument("--entreprise", help='nom de l\'entreprise, ex. "ACME"')
    parser_gen.add_argument("--sortie", type=Path, help="dossier du PDF (défaut : Liste CV)")
    parser_gen.add_argument("--ecraser", action="store_true", help="remplacer le PDF s'il existe")
    parser_extraire = sous_commandes.add_parser(
        "extraire", help="extraire les infos d'une offre avec Claude Haiku"
    )
    parser_extraire.add_argument("id", help="ID de l'offre, ex. CAND-002")
    parser_extraire.add_argument(
        "--enregistrer", action="store_true", help="remplir les cases vides de la feuille 2"
    )
    parser_adapter = sous_commandes.add_parser(
        "adapter-cv", help="CV adapté à l'offre par Claude, en PDF dans « Liste CV »"
    )
    parser_adapter.add_argument("id", help="ID de l'offre, ex. CAND-002")
    parser_adapter.add_argument("--cv", type=Path, help="imposer le CV de base (fichier .json)")
    parser_adapter.add_argument("--ecraser", action="store_true", help="remplacer le PDF s'il existe")
    parser_lettre = sous_commandes.add_parser(
        "generer-lettre", help="fabriquer le PDF d'une lettre à partir de ses données"
    )
    parser_lettre.add_argument("fichier", type=Path, help="données de la lettre (.json)")
    parser_lettre.add_argument("--cv", type=Path, help="CV d'où viennent tes coordonnées (défaut : Data Analyst)")
    parser_lettre.add_argument("--id", help="ID de l'offre : le PDF s'appelle alors ID_Lettre_Entreprise")
    parser_lettre.add_argument("--sortie", type=Path, help="dossier du PDF (défaut : Liste Lettres de motivations)")
    parser_lettre.add_argument("--ecraser", action="store_true", help="remplacer le PDF s'il existe")
    parser_adl = sous_commandes.add_parser(
        "adapter-lettre", help="lettre adaptée à l'offre par Claude, en PDF, puis Excel"
    )
    parser_adl.add_argument("id", help="ID de l'offre, ex. CAND-002")
    parser_adl.add_argument("--cv", type=Path, help="imposer le CV d'où viennent les expériences")
    parser_adl.add_argument("--ecraser", action="store_true", help="remplacer le PDF s'il existe")
    parser_cand_auto = sous_commandes.add_parser(
        "candidater", help="tout faire : textes, CV, lettre et Excel pour les offres « à traiter »"
    )
    parser_cand_auto.add_argument("--id", help="ne traiter qu'une offre, ex. CAND-002")
    parser_cand_auto.add_argument("--oui", action="store_true", help="ne pas demander de confirmation")
    parser_cand_auto.add_argument("--ecraser", action="store_true", help="refaire les offres déjà faites")
    sous_commandes.add_parser("interface", help="(re)créer la feuille « Interface » de l'Excel")
    args = parser.parse_args()

    try:
        if args.commande == "lister":
            sys.exit(commande_lister(args.excel))
        if args.commande == "etat":
            sys.exit(commande_etat(args.excel, args.id, args.etat))
        if args.commande == "candidature":
            sys.exit(commande_candidature(args.excel, args))
        if args.commande == "recuperer":
            sys.exit(commande_recuperer(args.excel, args.id))
        if args.commande == "textes":
            sys.exit(commande_textes(args.excel, args.id))
        if args.commande == "compiler":
            sys.exit(commande_compiler(args.fichier, args.sortie, args.ecraser))
        if args.commande == "generer-cv":
            sys.exit(commande_generer_cv(args.fichier, args))
        if args.commande == "extraire":
            sys.exit(commande_extraire(args.excel, args.id, args.enregistrer))
        if args.commande == "generer-lettre":
            sys.exit(commande_generer_lettre(args.fichier, args))
        if args.commande == "interface":
            sys.exit(commande_interface(args.excel))
        if args.commande == "candidater":
            sys.exit(commande_candidater(args.excel, args.id, args.oui, args.ecraser))
        if args.commande == "adapter-lettre":
            sys.exit(commande_adapter_lettre(args.excel, args.id, args.cv, args.ecraser))
        if args.commande == "adapter-cv":
            sys.exit(commande_adapter_cv(args.excel, args.id, args.cv, args.ecraser))
    except (
        FileNotFoundError, ErreurStructureExcel, ExcelOuvertError, IdIntrouvableError, ValueError,
        ErreurCompilation, ErreurExtraction, DejaFait,
    ) as erreur:
        print(f"❌ {erreur}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
