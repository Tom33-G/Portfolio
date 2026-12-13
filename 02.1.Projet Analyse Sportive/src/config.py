"""Configuration centrale : chemins, secrets et constantes métier.

Tout ce qu'on change d'un projet à l'autre est ici, pas dispersé dans le code.
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RACINE = Path(__file__).resolve().parent.parent
CSV_JOUR = RACINE / "Fichier Brute" / "day_approach_maskedID_timeseries.csv"
CSV_SEMAINE = RACINE / "Fichier Brute" / "week_approach_maskedID_timeseries.csv"
DOSSIER_DEMO = RACINE / "data" / "demo"
DOSSIER_CONNAISSANCES = RACINE / "knowledge_base"


class Settings(BaseSettings):
    """Lue depuis les variables d'environnement, puis depuis `.env`."""

    model_config = SettingsConfigDict(env_file=RACINE / ".env", extra="ignore")

    anthropic_api_key: SecretStr = SecretStr("")  # SecretStr : jamais affichée dans les logs
    anthropic_model: str = "claude-opus-5-5"
    embeddings: Literal["lexical", "minilm"] = "lexical"
    data_dir: Path = RACINE / "data"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "sport.duckdb"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def llm_actif(self) -> bool:
        return bool(self.anthropic_api_key.get_secret_value().strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


# --- Constantes métier -------------------------------------------------------
# Surcoût de charge par km selon l'intensité (un km facile vaut 1), et équivalents
# en « km faciles » des autres activités. Conventions de la maquette, à calibrer.
SURCOUT_Z3_4 = 1.0
SURCOUT_Z5 = 2.0
SURCOUT_SPRINT = 3.0
EQUIV_HEURE_ALTERNATIF = 8.0
EQUIV_MUSCULATION = 3.0

FENETRE_AIGUE = 7
FENETRE_CHRONIQUE = 28
CHARGE_CHRONIQUE_MIN = 1.0  # en dessous, un ratio n'a plus de sens (division par ~0)

SEUIL_SOUS_CHARGE = 0.8
SEUIL_MODERE = 1.3
SEUIL_ELEVE = 1.5
SEUIL_MONOTONIE = 2.0
