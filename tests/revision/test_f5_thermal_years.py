"""Paper revision F5: helpers of scripts/revision_f5_thermal_years.py and scripts/revision_f5_era5_years.py
on synthetic inputs (no weather-year data, no thermal run)."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def f5():
    return _load("revision_f5_thermal_years_t", "scripts/revision_f5_thermal_years.py")


@pytest.fixture(scope="module")
def ey():
    return _load("revision_f5_era5_years_t", "scripts/revision_f5_era5_years.py")


def test_named_stream_is_fixed_and_distinct(f5):
    assert f5.stream_seed(f5.BOOT_STREAM) == f5.stream_seed(f5.BOOT_STREAM)
    assert f5.stream_seed(f5.BOOT_STREAM) != f5.stream_seed("e2")
    assert 0 <= f5.stream_seed("x") < 2 ** 64


def test_carryover_free_removes_early_dt_days_from_both_arrays(f5):
    ref = np.array([[0.1, 20.0, np.nan], [14.9, np.nan, 15.0]])
    fc = np.array([[0.1, np.nan, 30.0], [1.0, 5.0, 16.0]])
    fcf, reff, n = f5.carryover_free(fc, ref)
    assert n == 2
    assert np.isnan(reff[0, 0]) and np.isnan(fcf[0, 0]) and np.isnan(reff[1, 0]) and np.isnan(fcf[1, 0])
    assert reff[0, 1] == 20.0 and reff[1, 2] == 15.0           # 15.0 is not < 15: kept
    assert fcf[0, 2] == 30.0 and fcf[1, 1] == 5.0               # other alerts kept (forecast-only)
    assert not np.shares_memory(fcf, fc)
    tp, fp, ev = f5.counts(fcf, reff)
    assert (tp, fp, ev) == (1, 2, 2)


def test_prf(f5):
    p, r, f1 = f5.prf(3, 1, 6)
    assert p == pytest.approx(0.75) and r == pytest.approx(0.5) and f1 == pytest.approx(0.6)


def test_mcnemar_exact(f5):
    assert f5.mcnemar_exact(0, 0) == 1.0
    assert f5.mcnemar_exact(0, 5) == pytest.approx(2 / 32)
    assert f5.mcnemar_exact(5, 0) == pytest.approx(2 / 32)
    assert f5.mcnemar_exact(4, 4) == 1.0


def _synthetic_blocks(seed=0, rows=200, dts=5, p_ev=0.1):
    rng = np.random.default_rng(seed)
    ref = np.where(rng.random((rows, dts)) < p_ev, rng.uniform(15, 1440, (rows, dts)), np.nan)
    det = rng.random((rows, dts)) < 0.6
    fa = rng.random((rows, dts)) < 0.02
    fc = np.where((~np.isnan(ref) & det) | fa, 100.0, np.nan)
    return ref, fc


def test_cluster_bootstrap_identical_models_and_determinism(f5):
    ref, fc = _synthetic_blocks()
    cl = np.tile(np.arange(50), 4)
    fcs = {"lstm": fc, "persistence": fc.copy(), "seasonal_naive": fc.copy()}
    a = f5.cluster_bootstrap(fcs, ref, cl, f5.PAIRS, n=300)
    b = f5.cluster_bootstrap(fcs, ref, cl, f5.PAIRS, n=300)
    assert a == b
    d = a["pairs"]["lstm_minus_persistence"]
    for k in ("precision", "recall", "f1"):
        assert d[k]["lo"] == 0.0 and d[k]["hi"] == 0.0
    tp, fp, ev = f5.counts(fc, ref)
    rec = a["models"]["lstm"]["recall"]
    assert rec["lo"] <= tp / ev <= rec["hi"]
    assert a["clusters"] == 50


def test_score_block_gate_and_claim(f5):
    ref, fc = _synthetic_blocks(p_ev=0.1)
    cl = np.tile(np.arange(50), 4)
    better = fc.copy()
    better[~np.isnan(ref)] = 100.0                              # detects every event
    blk = f5.score_block({"lstm": better, "persistence": fc, "seasonal_naive": fc}, ref, cl)
    assert blk["event_dt_days"] >= f5.EVENT_GATE
    assert "precision" in blk["models"]["lstm"] and "cluster_bootstrap" in blk
    c = f5.better_claim(blk, "lstm", "persistence")
    assert c["shown_better"] and not c["shown_worse"]
    small = np.full_like(ref, np.nan)
    small[0, 0] = 30.0
    blk2 = f5.score_block({"lstm": fc, "persistence": fc}, small, cl)
    assert blk2["event_dt_days"] == 1
    assert "precision" not in blk2["models"]["lstm"] and "cluster_bootstrap" not in blk2
    assert f5.better_claim(blk2)["claim"].startswith("not tested")


def test_year_inputs_scales_load_and_replaces_ambient_without_touching_original(f5):
    inp = {"k": np.ones((4, 2, 3)), "ta": np.zeros(4), "x": 1}
    out = f5.year_inputs(inp, np.full(4, 30.0), 1.387)
    assert np.allclose(out["k"], 1.387) and np.allclose(out["ta"], 30.0)
    assert np.allclose(inp["k"], 1.0) and np.allclose(inp["ta"], 0.0) and out["x"] == 1


def test_design_constants_match_e2(f5):
    import json
    e2 = json.loads((ROOT / "results/revision/e2/part3_events.json").read_text())
    assert e2["alert_scale_f"] == f5.ALERT_SCALE_F
    assert f5.WEATHER_YEARS == tuple(range(2015, 2024)) and f5.REPRO_YEAR not in f5.WEATHER_YEARS
    assert f5.CARRYOVER_CUT_MIN == 15.0 and f5.EVENT_GATE == 20 and f5.F_SWEEP[-1] == f5.ALERT_SCALE_F


def _hourly(year):
    idx = pd.date_range(f"{year - 1}-12-31 00:00", f"{year}-12-31 23:00", freq="h")
    t = np.arange(len(idx))
    return pd.Series(300.0 + 8 * np.sin(2 * np.pi * t / 24) + 0.001 * t, index=idx)


def test_generalised_conversion_equals_frozen_convert_for_2024(ey):
    m = ey.era5_module()
    h = _hourly(2024)
    frozen, _ = m.convert(h, {"grid_lat": 28.5, "grid_lon": 77.25})
    ours = ey.to_ist_15min(h, 2024)
    assert (pd.DatetimeIndex(frozen.timestamp) == ours.index).all()
    np.testing.assert_array_equal(frozen.t2m_c.to_numpy(), ours.to_numpy())


def test_calendar_alignment_non_leap_fills_29_feb_from_28_feb(ey):
    t = ey.to_ist_15min(_hourly(2019), 2019)
    assert len(t) == 365 * 96
    df = ey.on_2024_calendar(t, 2019)
    assert len(df) == 366 * 96
    assert df.timestamp.iloc[0] == pd.Timestamp("2024-01-01") and df.timestamp.iloc[-1] == pd.Timestamp("2024-12-31 23:45")
    feb29 = df[(df.timestamp.dt.month == 2) & (df.timestamp.dt.day == 29)]
    np.testing.assert_array_equal(feb29.t2m_c.to_numpy(), t.loc["2019-02-28"].to_numpy())
    mar1 = df[(df.timestamp.dt.month == 3) & (df.timestamp.dt.day == 1)]
    np.testing.assert_array_equal(mar1.t2m_c.to_numpy(), t.loc["2019-03-01"].to_numpy())
    may1 = df[df.timestamp == pd.Timestamp("2024-05-01 14:15")]
    assert may1.t2m_c.iloc[0] == t.loc[pd.Timestamp("2019-05-01 14:15")]
    assert may1.source_timestamp.iloc[0] == pd.Timestamp("2019-05-01 14:15")


def test_calendar_alignment_leap_year_is_identity_by_date(ey):
    t = ey.to_ist_15min(_hourly(2016), 2016)
    df = ey.on_2024_calendar(t, 2016)
    np.testing.assert_array_equal(df.t2m_c.to_numpy(), t.to_numpy())


def test_requests_change_only_the_year(ey):
    m = ey.era5_module()
    r = ey.request_for("2017")
    base = m.REQUESTS["2024"]
    assert r["year"] == ["2017"] and {k: v for k, v in r.items() if k != "year"} == \
        {k: v for k, v in base.items() if k != "year"}
    d = ey.request_for("2014-12-31")
    assert d["year"] == ["2014"] and d["month"] == ["12"] and d["day"] == ["31"] and d["area"] == base["area"]
    keys = ey.request_keys()
    assert set(keys) == {"2014-12-31", "2024"} | {str(y) for y in range(2015, 2024)} and len(keys) == 11
