"""Prépare UNE base et UN index temporaires pour toute la session de tests.

Les variables d'environnement passent avant `.env` : les tests n'utilisent jamais
la vraie clé API et ne touchent pas à votre base locale.
"""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="sport_tests_")
os.environ["DATA_DIR"] = _tmp
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["EMBEDDINGS"] = "lexical"

import shutil  # noqa: E402

import pytest  # noqa: E402

from src.ingestion import construire_base  # noqa: E402


@pytest.fixture(scope="session")
def base():
    yield construire_base()
    shutil.rmtree(_tmp, ignore_errors=True)


@pytest.fixture(scope="session")
def moteur(base):
    from src.rag_engine import MoteurRAG

    return MoteurRAG()
