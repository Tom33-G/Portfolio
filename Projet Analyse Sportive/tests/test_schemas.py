import pandas as pd
import pytest
from pydantic import ValidationError

from src.ingestion import valider
from src.schemas import JourEntrainement

VALIDE = dict(
    athlete_id=1, jour=10, nb_seances=1, km_total=12.0, km_z3_4=4.0, km_z5=1.0, km_sprint=0.0,
    musculation=0, heures_alternatif=0.0, effort_percu=0.4, reussite_percue=0.5, recuperation_percue=0.3,
)


def test_ligne_valide():
    j = JourEntrainement(**VALIDE)
    assert not j.est_repos and not j.corrige


def test_sentinelle_devient_none():
    j = JourEntrainement(**{**VALIDE, "effort_percu": -0.01})
    assert j.effort_percu is None


def test_zero_reste_une_mesure():
    assert JourEntrainement(**{**VALIDE, "effort_percu": 0.0}).effort_percu == 0.0


@pytest.mark.parametrize(
    "champ, valeur",
    [("km_total", -1), ("effort_percu", 1.2), ("effort_percu", -0.5), ("km_total", 500),
     ("km_z3_4", 50), ("nb_seances", None), ("inconnue", 1)],
)
def test_valeurs_impossibles_rejetees(champ, valeur):
    with pytest.raises(ValidationError):
        JourEntrainement(**{**VALIDE, champ: valeur})


def test_sprint_invraisemblable_corrige():
    j = JourEntrainement(**{**VALIDE, "km_total": 40, "km_sprint": 30})
    assert j.km_sprint == 5 and j.corrige


def test_valider_separe_bons_et_rejets():
    ok, rejets = valider(pd.DataFrame([VALIDE, {**VALIDE, "km_total": -3}]), JourEntrainement)
    assert len(ok) == 1 and len(rejets) == 1
    assert "km_total" in rejets["raison"].iloc[0]
