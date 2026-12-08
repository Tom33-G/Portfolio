"""Accès à DuckDB. Seul module qui ouvre des connexions.

DuckDB = une base analytique dans un simple fichier, sans serveur.
Lecture et écriture sont séparées : l'application n'ouvre qu'en lecture seule.
"""
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from typing import Any

import duckdb
import pandas as pd

from src.config import get_settings

# Ces réglages rendent le Text-to-SQL inoffensif : pas de lecture de fichiers
# (read_csv, ATTACH...), et réglages verrouillés une fois la connexion ouverte.
_CONFIG_LECTURE = {"enable_external_access": "false", "lock_configuration": "true"}


@contextmanager
def connexion_lecture(chemin: Path | None = None) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(
        str(chemin or get_settings().db_path), read_only=True, config=dict(_CONFIG_LECTURE)
    )
    try:
        yield con
    finally:
        con.close()


def requete(
    sql: str,
    params: Sequence[Any] | None = None,
    *,
    chemin: Path | None = None,
    timeout_s: float = 15,
) -> pd.DataFrame:
    """Exécute une requête et renvoie un DataFrame. Utiliser `?` pour les paramètres."""
    with connexion_lecture(chemin) as con:
        minuteur = Timer(timeout_s, con.interrupt)
        minuteur.start()
        try:
            return con.execute(sql, params or []).df()
        finally:
            minuteur.cancel()


def ecrire_table(con: duckdb.DuckDBPyConnection, nom: str, df: pd.DataFrame) -> None:
    """Crée (ou remplace) une table à partir d'un DataFrame."""
    con.register("_df_temp", df)
    con.execute(f'CREATE OR REPLACE TABLE "{nom}" AS SELECT * FROM _df_temp')
    con.unregister("_df_temp")
