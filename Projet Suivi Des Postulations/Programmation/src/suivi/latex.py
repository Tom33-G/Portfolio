"""Compilation d'un fichier LaTeX (.tex) en PDF avec Tectonic.

Tectonic est un programme externe (installé avec Homebrew), pas une bibliothèque
Python : on le lance comme dans le Terminal, grâce au module `subprocess`.
"""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path


class ErreurCompilation(Exception):
    """La compilation LaTeX a échoué. Le message contient les erreurs de Tectonic."""


# --- Du texte « simple » vers LaTeX -----------------------------------------------
# Dans les données du CV, on écrit une syntaxe légère au lieu du LaTeX :
#   **gras**   *italique*   __souligné__   1^{er} (exposant)   [texte](https://lien)
# Tout le reste est « échappé » : & devient \&, % devient \%, etc.

_CARACTERES_SPECIAUX = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
    "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    " ": r"\,",  # espace fine insécable (ex. « 300 000 »)
}

_SYNTAXE = re.compile(
    r"\*\*(?P<gras>.+?)\*\*"
    r"|__(?P<souligne>.+?)__"
    r"|\*(?P<italique>.+?)\*"
    r"|\^\{(?P<exposant>[^}]*)\}"
    r"|\[(?P<lien_texte>[^\]]+)\]\((?P<lien_url>[^)\s]+)\)"
)


def echapper_latex(texte: str) -> str:
    """Rend un texte brut sûr pour LaTeX : « Analyse & BI » devient « Analyse \\& BI »."""
    return "".join(_CARACTERES_SPECIAUX.get(c, c) for c in texte)


def url_latex(url: str) -> str:
    """Dans \\href{…}, seuls % et # posent problème."""
    return url.replace("%", r"\%").replace("#", r"\#")


def texte_vers_latex(texte: str) -> str:
    """Convertit la syntaxe légère en LaTeX et échappe tout le reste.

    « **+10%** de précision » donne « \\textbf{+10\\%} de précision ».
    """
    morceaux, position = [], 0
    for trouve in _SYNTAXE.finditer(texte):
        morceaux.append(echapper_latex(texte[position : trouve.start()]))  # texte normal avant
        if trouve["gras"] is not None:
            morceaux.append(rf"\textbf{{{texte_vers_latex(trouve['gras'])}}}")
        elif trouve["souligne"] is not None:
            morceaux.append(rf"\underline{{{texte_vers_latex(trouve['souligne'])}}}")
        elif trouve["italique"] is not None:
            morceaux.append(rf"\textit{{{texte_vers_latex(trouve['italique'])}}}")
        elif trouve["exposant"] is not None:
            morceaux.append(rf"\textsuperscript{{{echapper_latex(trouve['exposant'])}}}")
        else:
            lien = url_latex(trouve["lien_url"])
            morceaux.append(rf"\href{{{lien}}}{{{texte_vers_latex(trouve['lien_texte'])}}}")
        position = trouve.end()
    morceaux.append(echapper_latex(texte[position:]))  # texte normal après le dernier repère
    return "".join(morceaux)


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
