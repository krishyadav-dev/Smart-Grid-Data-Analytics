"""Paper revision F10: overload-alert event definition, origin and carry-over rules, scoring helpers,
reproduction harness and the no-v1 path rule.  The 2024 test reads the v2 year folder (skipped if absent)."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import forecast as F
from src.data_source.config import YEAR_CACHE_DIR
from src.revision import f10_lstm as L
from src.revision import f10_overload as O
from src.revision import f9_thermal as FT

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _kday(days=5, n_dt=13, seed=3):
    rng = np.random.default_rng(seed)
    return rng.uniform(0.3, 1.1, (days, 96, n_dt * 3))


# --- event definition ------------------------------------------------------------------------

def test_event_definition_equals_e2_synthetic():
    e2 = _load("revision_e2_thermal_t", "scripts/revision_e2_thermal.py")
    k = _kday()
    a, b = O.rated_first_cross_min(k), e2.rated_first_cross_min(k)
    assert np.array_equal(np.isnan(a), np.isnan(b))
    assert np.array_equal(a[~np.isnan(a)], b[~np.isnan(b)])


def test_event_first_crossing_and_threshold_strict():
    k = np.full((2, 96, 39), 0.5)
    k[0, 30, 4] = 1.2          # DT 1 (series 3..5), step 30
    k[1, 10, 0] = 1.0          # exactly 1.0 pu is not above the rating
    f = O.rated_first_cross_min(k)
    assert f[0, 1] == 30 * 15 and np.isnan(f[1, 0]) and np.isnan(f).sum() == 2 * 13 - 1


@pytest.mark.skipif(not (ROOT / "results" / "year_2024_v2" / "meter_frame_metered.parquet").exists(),
                    reason="v2 year folder absent")
def test_event_definition_on_2024_gives_e2_count():
    inp = O.load_year(2024)
    o = O.origins(inp, 2024)
    ref = O.rated_first_cross_min(F.daily_series(inp["k"]))[o]
    e2 = json.loads((ROOT / "results" / "revision" / "e2" / "part4_rated_load.json").read_text(encoding="utf-8"))
    assert int((~np.isnan(ref)).sum()) == e2["events_test_origins"] == 8
    assert O.per_dt_counts(ref, inp["names"]) == e2["events_test_origins_per_dt"]
    z = np.load(ROOT / "results" / "layer3_v2" / "thermal" / "forecasts_test.npz")
    assert np.array_equal(z["origins"], o)


# --- origins and carry-over ------------------------------------------------------------------

@pytest.mark.parametrize("year", [2024, 2023, 2022, 2019])
def test_origin_rule_may_1_to_dec_30(year):
    days = pd.DatetimeIndex(pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D"))
    o = FT.origins_y({"days": days}, year)
    assert len(o) == 244
    assert days[o[0]] == pd.Timestamp(year, 5, 1) and days[o[-1]] == pd.Timestamp(year, 12, 30)


def test_carryover_rule():
    ref = np.array([[0.0, 15.0, np.nan], [14.9, np.nan, 600.0]])
    m = O.carryover_mask(ref)
    assert m.tolist() == [[True, False, False], [True, False, False]]


def test_carryover_free_drops_events_and_their_alerts():
    ref = np.array([[0.0, 60.0, np.nan, np.nan]])
    fc = np.array([[30.0, np.nan, 90.0, np.nan]])
    assert O.confusion(fc, ref) == {"tp": 1, "fp": 1, "fn": 1}
    assert O.confusion(fc, ref, drop=O.carryover_mask(ref)) == {"tp": 0, "fp": 1, "fn": 1}


# --- metrics and bootstrap -------------------------------------------------------------------

def test_metrics_gate_and_f1():
    ref = np.full((30, 13), np.nan)
    ref[:25, 0] = 420.0
    fc = np.full((30, 13), np.nan)
    fc[:10, 0] = 400.0
    fc[26:, 1] = 100.0
    m = O.metrics(fc, ref)
    assert (m["detected"], m["forecast_only_dt_days"], m["missed"]) == (10, 4, 15)
    assert m["precision"]["k"] == 10 and m["precision"]["n"] == 14 and m["recall"]["n"] == 25
    assert m["f1"] == pytest.approx(20 / 39)
    assert m["lead_time_h"]["median"] == 7.0
    small = O.metrics(fc[:5], ref[:5])
    assert "precision" not in small and "not reported" in small["precision_recall"]


def test_bootstrap_identical_models_not_different():
    rng = np.random.default_rng(0)
    ref = np.where(rng.random((100, 13)) < 0.05, 300.0, np.nan)
    fc = np.where(rng.random((100, 13)) < 0.05, 300.0, np.nan)
    dc = {"a": O.day_confusion(fc, ref), "b": O.day_confusion(fc, ref)}
    b = O.paired_cluster_bootstrap(dc, "a", "b", np.repeat([1, 2], 50), n=200)
    assert b["f1_a_minus_b"]["point"] == 0 and b["f1_a_minus_b"]["reading"] == "not shown different"


def test_bootstrap_perfect_vs_empty_is_better():
    ref = np.full((60, 13), np.nan)
    ref[::2, 3] = 100.0
    dc = {"a": O.day_confusion(ref.copy(), ref), "b": O.day_confusion(np.full_like(ref, np.nan), ref)}
    b = O.paired_cluster_bootstrap(dc, "a", "b", np.repeat([1, 2, 3], 20), n=200)
    assert b["f1_a_minus_b"]["reading"] == "better" and b["recall_a_minus_b"]["point"] == 1.0


# --- reproduction harness --------------------------------------------------------------------

def test_repro_verdict_and_k_diff():
    s = _load("revision_f10_t", "scripts/revision_f10.py")
    ok = s.repro_verdict(1.44, 0.09, 1.430278, [0.0729, 0.1329])
    assert ok["passed"] and ok["label"] == "reproduced"
    bad = s.repro_verdict(1.46, 0.09, 1.430278, [0.0729, 0.1329])
    assert not bad["passed"] and bad["label"] == "recipe re-run, not reproduced"
    assert not s.repro_verdict(1.43, 0.05, 1.430278, [0.0729, 0.1329])["passed"]
    a = np.ones((2, 96, 39))
    d = s.k_diff(a, a)
    assert d["max_abs"] == 0 and d["share_exactly_equal"] == 1.0


def test_data_start_context_sets_and_restores():
    assert F.DATA_START == pd.Timestamp("2024-01-02")
    days = pd.DatetimeIndex(pd.date_range("2023-01-01", "2023-12-31", freq="D"))
    with L.data_start(2023):
        assert F.DATA_START == pd.Timestamp("2023-01-02")
        rnd = F.training_round(pd.Timestamp("2023-05-01"))
        assert rnd[0][0] == pd.Timestamp("2023-01-02") and rnd[0][1] == pd.Timestamp("2023-04-16")
        sp = F.samples(rnd[0], days, 39)
        assert days[sp[:, 1].min()] == pd.Timestamp("2023-01-09") and days[sp[:, 1].max()] == pd.Timestamp("2023-04-16")
    assert F.DATA_START == pd.Timestamp("2024-01-02")


def test_data_start_2024_is_the_frozen_value():
    with L.data_start(2024):
        assert F.DATA_START == L.FROZEN_DATA_START


# --- no v1 -----------------------------------------------------------------------------------

def test_year_folders_are_v2_or_f9():
    for y in O.YEARS:
        p = O.year_dir(y).as_posix()
        assert p.endswith("results/year_2024_v2") if y == 2024 else p.endswith(f"results/year_{y}_f9")
    with pytest.raises(SystemExit):
        O.check_not_v1(Path(YEAR_CACHE_DIR))
