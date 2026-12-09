"""Tests de la compilation LaTeX, sur de petits documents écrits dans un dossier temporaire.

Ces tests lancent le vrai Tectonic (quelques secondes). S'il n'est pas installé,
ils sont « sautés » (skipped) au lieu d'échouer.
"""

import shutil

import pytest

from suivi.latex import ErreurCompilation, compiler_pdf

pytestmark = pytest.mark.skipif(shutil.which("tectonic") is None, reason="Tectonic absent")

# Le même préambule que tes CV : apostrophe typographique, euro et & échappé.
DOCUMENT_OK = r"""\documentclass{article}
\usepackage{iftex}
\ifPDFTeX \usepackage[T1]{fontenc} \else \usepackage{fontspec} \fi
\usepackage[french]{babel}
\begin{document}
L’Université de Bordeaux : 1,5 M\texteuro{} et Analyse \& BI.
\end{document}
"""


def test_pdf_cree_a_cote_du_tex(tmp_path):
    tex = tmp_path / "cv.tex"
    tex.write_text(DOCUMENT_OK, encoding="utf-8")

    pdf = compiler_pdf(tex)

    assert pdf == tmp_path / "cv.pdf"
    assert pdf.read_bytes().startswith(b"%PDF")  # tout PDF commence par ces 4 octets


def test_pdf_dans_un_autre_dossier(tmp_path):
    tex = tmp_path / "cv.tex"
    tex.write_text(DOCUMENT_OK, encoding="utf-8")
    assert compiler_pdf(tex, tmp_path / "Sortie").exists()


def test_pdf_existant_jamais_ecrase_sans_permission(tmp_path):
    tex = tmp_path / "cv.tex"
    tex.write_text(DOCUMENT_OK, encoding="utf-8")
    (tmp_path / "cv.pdf").write_text("mon PDF original")

    with pytest.raises(ErreurCompilation, match="existe déjà"):
        compiler_pdf(tex)
    assert (tmp_path / "cv.pdf").read_text() == "mon PDF original"

    compiler_pdf(tex, ecraser=True)
    assert (tmp_path / "cv.pdf").read_bytes().startswith(b"%PDF")


def test_erreur_latex_expliquee_et_aucun_pdf_cree(tmp_path):
    tex = tmp_path / "casse.tex"
    tex.write_text(
        r"\documentclass{article}\begin{document}Analyse & BI\end{document}", encoding="utf-8"
    )
    with pytest.raises(ErreurCompilation, match="(?i)alignment tab"):  # le « & » non échappé
        compiler_pdf(tex)
    assert not (tmp_path / "casse.pdf").exists()


def test_fichier_introuvable(tmp_path):
    with pytest.raises(FileNotFoundError):
        compiler_pdf(tmp_path / "absent.tex")


# --- texte_vers_latex : la syntaxe légère ----------------------------------------
# (ces tests n'utilisent pas Tectonic, mais le skipif du fichier s'applique quand même)
@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("Analyse & BI", r"Analyse \& BI"),
        ("**+10%** de précision", r"\textbf{+10\%} de précision"),
        ("*Environnement :* SQL", r"\textit{Environnement :} SQL"),
        ("classé **1^{er} sur 32**", r"classé \textbf{1\textsuperscript{er} sur 32}"),
        ("Code sur [GitHub](https://github.com/x).", r"Code sur \href{https://github.com/x}{GitHub}."),
        ("**300 000 heures**", r"\textbf{300\,000 heures}"),
        ("[__GitHub__](https://github.com/x)", r"\href{https://github.com/x}{\underline{GitHub}}"),
        ("mon_fichier_v2", r"mon\_fichier\_v2"),  # un seul _ : pas de soulignement
        ("C# et 50_$ {x}", r"C\# et 50\_\$ \{x\}"),
        ("L’Université : 1,5 M€", "L’Université : 1,5 M€"),  # Unicode gardé tel quel
    ],
)
def test_texte_vers_latex(texte, attendu):
    from suivi.latex import texte_vers_latex

    assert texte_vers_latex(texte) == attendu
