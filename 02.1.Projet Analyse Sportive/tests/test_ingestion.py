import pandas as pd
import pytest

from src.analytics import SQL_ACWR
from src.db import requete
from src.ingestion import construire_base


def test_depliage_du_bon_cote(base):
    """1re ligne du CSV : Date 0, jour le plus ancien 5,8 km, veille 0 km, avant-veille 16,4 km."""
    d = requete("SELECT jour, km_total FROM charge_quotidienne WHERE athlete_id = 0 AND jour < 0 ORDER BY jour")
    assert d["jour"].tolist() == list(range(-7, 0))
    assert d["km_total"].iloc[0] == 5.8
    assert d["km_total"].iloc[5] == 16.4 and d["km_total"].iloc[6] == 0.0


def test_cle_unique(base):
    d = requete("SELECT COUNT(*) n, COUNT(DISTINCT (athlete_id, jour)) u FROM charge_quotidienne")
    assert d["n"].iloc[0] == d["u"].iloc[0] == 49162


def test_repos_sans_ressenti(base):
    d = requete("SELECT COUNT(*) n FROM charge_quotidienne WHERE est_repos AND effort_percu IS NOT NULL")
    assert d["n"].iloc[0] == 0


def test_fichiers_jour_et_semaine_concordent(base):
    q = requete("SELECT valeur FROM qualite WHERE controle LIKE 'Écarts%'")
    assert q["valeur"].iloc[0] == 0


def test_pas_de_nan_en_base(base):
    d = requete("SELECT COUNT(*) n FROM indicateurs WHERE isnan(acwr) OR isnan(acwr_ewma) OR isnan(monotonie)")
    assert d["n"].iloc[0] == 0


def test_acwr_pandas_egal_sql(base):
    d = requete(f"SELECT i.acwr, s.acwr_sql FROM indicateurs i JOIN ({SQL_ACWR}) s USING (athlete_id, jour)")
    assert d["acwr"].isna().equals(d["acwr_sql"].isna())
    pd.testing.assert_series_equal(d["acwr"], d["acwr_sql"], check_names=False, atol=1e-6)


def test_blessures_presentes_dans_toutes_les_zones(base):
    """Garde-fou contre la fuite structurelle : avec l'ACWR quotidien, ces taux valent 0."""
    d = requete("SELECT zone_semaine, SUM(blessure) b FROM v_blessure_indicateurs GROUP BY 1")
    zones = d.set_index("zone_semaine")["b"]
    assert (zones[["sous_charge", "faible", "modere", "eleve"]] > 0).all()


def test_echec_preserve_la_base_existante(base, tmp_path):
    cible = tmp_path / "sport.duckdb"
    cible.write_bytes(b"ancienne base")
    with pytest.raises(FileNotFoundError):
        construire_base(cible, csv_jour=tmp_path / "absent.csv")
    assert cible.read_bytes() == b"ancienne base"
