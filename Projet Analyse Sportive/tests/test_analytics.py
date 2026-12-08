import numpy as np
import pandas as pd
import pytest

from src import analytics as a


def serie(charges, jours=None, athlete=1):
    return pd.DataFrame(
        {"athlete_id": athlete, "jour": jours or range(len(charges)), "charge": np.array(charges, float)}
    )


def test_charge_ponderee():
    df = pd.DataFrame([dict(km_total=10, km_z3_4=2, km_z5=1, km_sprint=1, heures_alternatif=1, musculation=1)])
    assert a.charge_ponderee(df).iloc[0] == 10 + 2 + 2 + 3 + 8 + 3


def test_charge_constante_donne_un_ratio_de_1():
    d = a.calculer_indicateurs(serie([10] * 40)).iloc[-1]
    assert d["acwr"] == pytest.approx(1) and d["acwr_ewma"] == pytest.approx(1)
    assert np.isnan(d["monotonie"])  # écart-type nul : pas de division par zéro


def test_acwr_calcule_a_la_main():
    d = a.calculer_indicateurs(serie([10] * 21 + [20] * 7)).iloc[-1]
    assert d["acwr"] == pytest.approx(20 / 12.5)  # (21*10 + 7*20)/28 = 12,5
    assert d["zone_acwr"] == "eleve" and d["niveau_risque"] == "eleve"


def test_ewma_suit_la_formule_recursive():
    x = np.random.default_rng(0).uniform(0, 20, 40)
    attendu = x[0]
    for v in x[1:]:
        attendu = (2 / 8) * v + (1 - 2 / 8) * attendu
    assert a.calculer_indicateurs(serie(x)).iloc[-1]["ewma_aigue"] == pytest.approx(attendu)


def test_ewma_reagit_plus_vite_que_acwr():
    d = a.calculer_indicateurs(serie([10] * 35 + [30])).iloc[-1]
    assert d["acwr_ewma"] > d["acwr"] > 1


def test_monotonie_et_contrainte():
    d = a.calculer_indicateurs(serie([0, 10, 0, 10, 0, 10, 0])).iloc[-1]
    x = np.array([0, 10, 0, 10, 0, 10, 0])
    assert d["monotonie"] == pytest.approx(x.mean() / x.std())
    assert d["contrainte"] == pytest.approx(x.sum() * x.mean() / x.std())


def test_pas_de_valeur_sans_28_jours():
    d = a.calculer_indicateurs(serie([10] * 28))
    assert d["acwr"].isna().sum() == 27 and d["acwr_ewma"].isna().sum() == 27


def test_un_trou_relance_le_calcul():
    d = a.calculer_indicateurs(serie([10] * 60, list(range(30)) + list(range(40, 70))))
    assert d["segment"].nunique() == 2
    assert np.isnan(d.loc[d["jour"] == 40, "acwr"].iloc[0])


def test_athletes_independants():
    d = a.calculer_indicateurs(pd.concat([serie([10] * 30, athlete=1), serie([50] * 30, athlete=2)]))
    assert d.groupby("athlete_id")["acwr"].last().tolist() == pytest.approx([1, 1])


def test_charge_chronique_negligeable():
    assert a.calculer_indicateurs(serie([0.1] * 30))["acwr"].isna().all()


@pytest.mark.parametrize(
    "ratio, zone",
    [(0.79, "sous_charge"), (0.8, "faible"), (1.3, "faible"), (1.31, "modere"),
     (1.5, "modere"), (1.51, "eleve"), (np.nan, "indetermine")],
)
def test_bornes_des_zones(ratio, zone):
    assert a.classer_ratio(pd.Series([ratio])).iloc[0] == zone


def test_monotonie_seule_donne_modere():
    r = a.niveau_risque(pd.Series(["faible"]), pd.Series(["faible"]), pd.Series([2.5]))
    assert r.iloc[0] == "modere"


def test_wilson():
    bas, haut = a.intervalle_wilson(10, 100)
    assert 0 < bas < 0.1 < haut
