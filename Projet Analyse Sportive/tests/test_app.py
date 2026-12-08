"""Test de fumée : l'interface complète s'exécute sans navigateur."""
from streamlit.testing.v1 import AppTest

from src.config import RACINE


def _app():
    return AppTest.from_file(str(RACINE / "app.py"), default_timeout=60).run()


def test_app_demarre(base):
    app = _app()
    assert not app.exception
    assert len(app.tabs) == 6


def test_tous_les_athletes_s_affichent(base):
    app = _app()
    for i in app.sidebar.selectbox[0].options:
        app.sidebar.selectbox[0].select(int(i.split()[-1])).run()
        assert not app.exception, i


def test_poser_une_question(base):
    app = _app()
    app.text_input[0].input("Bilan de l'athlète 20")
    next(b for b in app.button if b.label == "Analyser").click().run()
    assert not app.exception
    assert any("Bilan de l'athlète 20" in m.value for m in app.markdown)
