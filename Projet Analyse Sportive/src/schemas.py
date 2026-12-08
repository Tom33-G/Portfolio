"""Contrats de données Pydantic : ce qui entre dans la base, ce qui sort de l'IA."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NiveauRisque = Literal["faible", "modere", "eleve", "indetermine"]

KM_SPRINT_MAX = 5.0  # au-delà, saisie jugée invraisemblable : plafonnée et signalée


class JourEntrainement(BaseModel):
    """Une journée d'un athlète, nettoyée.

    Deux traitements différents selon la gravité :
    - valeur impossible (km négatif, effort > 1) -> ValidationError, ligne rejetée ;
    - valeur invraisemblable mais réparable (30 km de sprint) -> corrigée et signalée.
    """

    model_config = ConfigDict(extra="forbid")  # une colonne inconnue = erreur explicite

    athlete_id: int = Field(ge=0)
    jour: int  # index entier du dataset ; peut être négatif (historique avant le jour 0)
    nb_seances: int = Field(ge=0, le=5)
    km_total: float = Field(ge=0, le=200)
    km_z3_4: float = Field(ge=0)
    km_z5: float = Field(ge=0)
    km_sprint: float = Field(ge=0)
    musculation: int = Field(ge=0, le=5)
    heures_alternatif: float = Field(ge=0, le=24)
    effort_percu: float | None = Field(default=None, ge=0, le=1)
    reussite_percue: float | None = Field(default=None, ge=0, le=1)
    recuperation_percue: float | None = Field(default=None, ge=0, le=1)
    corrige: bool = False

    @field_validator("effort_percu", "reussite_percue", "recuperation_percue", mode="before")
    @classmethod
    def sentinelle_vers_none(cls, v: object) -> object:
        """-0.01 signifie « pas de séance ce jour-là » : ce n'est pas une mesure."""
        if isinstance(v, (int, float)) and abs(v + 0.01) < 1e-9:
            return None
        return v

    @model_validator(mode="after")
    def coherence(self) -> "JourEntrainement":
        if self.km_sprint > KM_SPRINT_MAX:
            self.km_sprint, self.corrige = KM_SPRINT_MAX, True
        zones = self.km_z3_4 + self.km_z5 + self.km_sprint
        if zones > self.km_total + 0.05:
            raise ValueError(f"km par zone ({zones:.1f}) > km total ({self.km_total:.1f})")
        return self

    @property
    def est_repos(self) -> bool:
        return self.nb_seances == 0


class ProfilAthlete(BaseModel):
    athlete_id: int = Field(ge=0)
    age: int = Field(ge=15, le=80)
    specialite: str
    objectif: str
    antecedents: str
    source: Literal["synthetique", "reel"]


class NuitSommeil(BaseModel):
    athlete_id: int = Field(ge=0)
    jour: int
    heures_sommeil: float = Field(ge=0, le=16)
    qualite_sommeil: int = Field(ge=1, le=5)
    source: Literal["synthetique", "reel"]


# --- Sorties structurées de l'IA --------------------------------------------
class PlanSQL(BaseModel):
    """Réponse attendue de l'étape Text-to-SQL."""

    sql_necessaire: bool = Field(description="False si la question est purement documentaire")
    sql: str = Field(description="Une seule requête SELECT DuckDB, ou chaîne vide")
    explication: str = Field(description="Ce que calcule la requête, en une phrase")


class Diagnostic(BaseModel):
    """Réponse finale. Le niveau d'alerte n'y figure pas : il est calculé par le
    code (analytics), jamais laissé à l'appréciation du LLM."""

    synthese: str = Field(description="Réponse directe à la question, 2 à 4 phrases")
    constats: list[str] = Field(description="Faits chiffrés issus des résultats SQL")
    prevention: list[str] = Field(description="Actions de prévention appuyées sur les documents")
    leviers_progression: list[str] = Field(description="Pistes de progression")
    limites: list[str] = Field(description="Incertitudes, données manquantes, précautions")
