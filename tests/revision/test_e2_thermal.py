"""Paper revision E2 (thermal): helpers of scripts/revision_e2_thermal.py on synthetic inputs."""

import importlib.util
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import thermal as T

ROOT = Path(__file__).resolve().parents[2]


def _e2():
    spec = importlib.util.spec_from_file_location("revision_e2_thermal", ROOT / "scripts" / "revision_e2_thermal.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _dts(n=13):
    rng = np.random.default_rng(1)
    rating = np.where(np.arange(n) % 2 == 0, 100.0, 250.0)
    return pd.DataFrame({"rating_kva": rating, "p0_w": rng.uniform(200, 500, n), "pk_w": rng.uniform(1500, 4000, n)},
                        index=[f"dt{i}" for i in range(n)])


def _inp(days=3, n=13, level=0.8, amb=35.0, seed=2):
    rng = np.random.default_rng(seed)
    steps = days * 96
    t = np.arange(steps)
    shape = 0.7 + 0.3 * np.sin(2 * np.pi * t / 96)[:, None, None]
    k = level * shape * rng.uniform(0.8, 1.2, (1, n, 3))
    ta = amb + 5 * np.sin(2 * np.pi * (t - 30) / 96)
    d = pd.date_range("2024-06-01", periods=days, freq="D")
    return {"k": k, "ta": ta, "dts": _dts(n), "days": pd.DatetimeIndex(d), "names": [f"dt{i}" for i in range(n)]}


def test_columns_equal_reference_run_on_scaled_load_and_shifted_ambient():
    e2 = _e2()
    inp = _inp()
    scen = [("main", 1.0, 0.0), ("main", 1.3, 0.0), ("table_e1", 1.2, 2.0), ("main", 1.1, 2.0)]
    ds = e2.run_columns(inp, scen)
    for j, (ps, f, sh) in enumerate(scen):
        sc = e2.scaled_inputs(inp, f, sh)
        ref = T.day_summary(T.reference_run(T.dt_params(inp["dts"], ps), sc["k"], sc["ta"]))
        np.testing.assert_allclose(ds["theta_h_max"][:, j], ref["theta_h_max"], rtol=0, atol=1e-9)
        np.testing.assert_allclose(ds["lol_h"][:, j], ref["lol_h"], rtol=1e-12, atol=0)
        for thr in T.THRESHOLDS_C:
            np.testing.assert_array_equal(np.isnan(ds["first_cross_min"][thr][:, j]),
                                          np.isnan(ref["first_cross_min"][thr]))


def test_scaled_inputs_does_not_touch_the_original():
    e2 = _e2()
    inp = _inp()
    k0, ta0 = inp["k"].copy(), inp["ta"].copy()
    sc = e2.scaled_inputs(inp, 1.3, 2.0)
    np.testing.assert_array_equal(inp["k"], k0)
    np.testing.assert_array_equal(inp["ta"], ta0)
    np.testing.assert_allclose(sc["k"], k0 * 1.3)
    np.testing.assert_allclose(sc["ta"], ta0 + 2.0)


def test_multisection_brackets_the_first_98c_event():
    e2 = _e2()
    inp = _inp(level=1.0, amb=40.0)
    keep = np.ones(len(inp["days"]), bool)
    sets = [("main", 0.0), ("main", 2.0)]
    br = e2.multisection(inp, sets, keep, lo=0.5, hi=2.0, points=5, tol=1e-3, log=lambda *_: None)
    for s in sets:
        lo, hi = br[s]["f_lo_no_event"], br[s]["f_hi_event"]
        assert 0 < hi - lo <= 1e-3
        r_lo, r_hi = e2.run_many(inp, [(s[0], lo, s[1]), (s[0], hi, s[1])], keep)
        assert not e2.has_event(r_lo) and e2.has_event(r_hi)
    # warmer ambient needs less load
    assert br[("main", 2.0)]["f_hi_event"] < br[("main", 0.0)]["f_hi_event"]


def test_alert_scale_is_the_largest_grid_point_within_both_limits():
    e2 = _e2()
    assert e2.alert_scale(1.0764, 1.081) == pytest.approx(1.387)
    f = e2.alert_scale(1.0764, 1.081)
    assert f * 1.081 <= 1.5 and (f + 0.001) * 1.081 > 1.5
    assert e2.alert_scale(1.2, 1.0) == pytest.approx(1.25)       # exact grid point is kept


def test_growth_years_stop_at_the_first_year_over_the_limit():
    e2 = _e2()
    ys = e2.growth_years(0.05, 1.0764, 1.081)
    assert [y["within_1p5_pu"] for y in ys] == [True] * 7 + [False]
    assert ys[-1]["year"] == 7 and ys[0]["f"] == 1.0
    assert ys[6]["f"] == pytest.approx(1.05 ** 6)


def test_first_event_year_formula():
    e2 = _e2()
    assert e2.first_event_year(1.336, 0.05) == 6               # plan E2.1: 5 % a year -> year 6
    assert e2.first_event_year(1.336, 0.07) == 5               # 7 % -> year 5
    assert e2.first_event_year(1.05 ** 3, 0.05) == 3           # exact power is that year, not the next
    assert e2.first_event_year(1.336, 0.0446) == math.ceil(math.log(1.336) / math.log(1.0446))


def test_rated_first_cross_is_the_start_of_the_first_step_over_1pu():
    e2 = _e2()
    kd = np.full((2, 96, 39), 0.5)
    kd[0, 10, 3 * 4 + 2] = 1.01           # DT 4, phase c, step 10 on day 0
    kd[0, 20, 3 * 4 + 0] = 1.2            # later step, same DT
    kd[1, 5, 0] = 1.0                     # exactly 1.0 is not an exceedance
    first = e2.rated_first_cross_min(kd)
    assert first.shape == (2, 13)
    assert first[0, 4] == 150.0
    assert np.isnan(first[1, 0]) and np.isnan(first).sum() == 2 * 13 - 1


def test_alert_metrics_gate():
    e2 = _e2()
    ref = np.full((30, 13), np.nan)
    ref[:12, 0] = 60.0
    fc = ref.copy()
    fc[12, 0] = 30.0
    small = e2.alert_metrics(fc, ref)
    assert small["event_dt_days"] == 12 and "precision" not in small and "recall" not in small
    ref[:25, 1] = 120.0
    fc[:20, 1] = 100.0
    big = e2.alert_metrics(fc, ref)
    assert big["event_dt_days"] == 37
    assert big["recall"]["k"] == 32 and big["recall"]["n"] == 37
    assert big["precision"]["n"] == 33


def test_helpers_are_redirected_away_from_frozen_outputs():
    e2 = _e2()
    m = e2.thermal_helpers()
    for p in (m.OUT, m.SUMMARY, m.FORECASTS_TEST):
        assert "revision" in Path(p).parts and "layer3_v2" not in Path(p).parts
    assert "year_2024_v2" in Path(m.FRAME).parts
    assert Path(m.PARAMS).name == "layer3_thermal_params_v2.yaml"


def test_stop_year_formula_matches_the_growth_curve():
    e2 = _e2()
    for g in (0.02, 0.0446, 0.0525, 0.0573, 0.07, 0.1):
        ys = e2.growth_years(g, 1.0764, 1.081)
        assert e2.first_year_over(1.5 / 1.081, g) == ys[-1]["year"]


def test_growth_rates_are_the_cited_cagrs():
    e2 = _e2()
    r = {k: v["rate"] for k, v in e2.GROWTH_RATES.items()}
    assert r["low_historical_10y"] == pytest.approx((8656 / 5846) ** (1 / 9) - 1)
    assert r["central_cea_20th_eps"] == pytest.approx((12222 / 7329) ** (1 / 10) - 1)
    assert r["high_realised_since_eps_base"] == pytest.approx((8656 / 7323) ** (1 / 3) - 1)
    assert r["low_historical_10y"] < r["central_cea_20th_eps"] < r["high_realised_since_eps_base"]


def test_split_carryover_counts_first_step_and_later_events():
    e2 = _e2()
    ref = np.array([[0.0, np.nan, 300.0], [10.0, 20.0, np.nan]])
    fc = np.array([[np.nan, 5.0, 320.0], [0.0, np.nan, np.nan]])
    out = e2.split_carryover(fc, ref)
    assert out == {"events_first_step": 2, "detected_first_step": 1,
                   "events_later_in_day": 2, "detected_later_in_day": 1}
