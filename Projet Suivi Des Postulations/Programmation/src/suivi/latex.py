"""Compilation d'un fichier LaTeX (.tex) en PDF avec Tectonic.

Tectonic est un programme externe (installé avec Homebrew), pas une bibliothèque
Python : on le lance comme dans le Terminal, grâce au module `subprocess`.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path


class ErreurCompilation(Exception):
    """La compilation LaTeX a échoué. Le message contient les erreurs de Tectonic."""


def compiler_pdf(
    fichier_tex: Path, dossier_sortie: Path | None = None, ecraser: bool = False
) -> Path:
    """Compile `fichier_tex` et renvoie le chemin du PDF produit.

    Par défaut, le PDF est créé à côté du .tex, avec le même nom.
    Un PDF existant n'est jamais remplacé, sauf avec `ecraser=True`.
    """
    if not fichier_tex.exists():
        raise FileNotFoundError(f"fichier LaTeX introuvable : {fichier_tex}")
    if shutil.which("tectonic") is None:
        raise ErreurCompilation("Tectonic n'est pas installé : lance « brew install tectonic »")

    dossier_sortie = dossier_sortie or fichier_tex.parent
    pdf_final = dossier_sortie / fichier_tex.with_suffix(".pdf").name
    if pdf_final.exists() and not ecraser:
        raise ErreurCompilation(f"« {pdf_final.name} » existe déjà : rien n'a été remplacé")

    # On compile dans un dossier temporaire (supprimé à la fin du `with`) :
    # en cas d'échec, aucun PDF cassé n'apparaît dans ton dossier.
    with tempfile.TemporaryDirectory() as temporaire:
        # Équivaut à taper dans le Terminal : tectonic --outdir <dossier> <fichier.tex>
        resultat = subprocess.run(
            ["tectonic", "--chatter", "minimal", "--outdir", temporaire, str(fichier_tex)],
            capture_output=True,  # récupère ce que Tectonic affiche, au lieu de l'imprimer
            text=True,
            timeout=300,  # 5 min max (le tout premier lancement télécharge des paquets LaTeX)
        )
        if resultat.returncode != 0:  # 0 = succès, autre chose = échec
            sortie = resultat.stdout + resultat.stderr
            erreurs = [ligne for ligne in sortie.splitlines() if "error" in ligne.lower()]
            raise ErreurCompilation("\n".join(erreurs[:10]) or sortie[-2000:])

        dossier_sortie.mkdir(parents=True, exist_ok=True)
        shutil.move(Path(temporaire) / pdf_final.name, pdf_final)
    return pdf_final
