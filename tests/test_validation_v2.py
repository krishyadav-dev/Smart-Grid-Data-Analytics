"""Dataset v2 validation statistics V1-V5 and bootstrap bands (Stage 5 run sheet section 3)."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.data_source import validation_v2 as S

ROOT = Path(__file__).resolve().parents[1]


def _days(n, start="2019-01-01"):
    return pd.date_range(start, periods=n, freq="D")


def test_row_corr_matches_numpy_and_flat_is_nan():
    rng = np.random.default_rng(0)
    a, b = rng.uniform(size=(4, 96)), rng.uniform(size=(4, 96))
    expected = [np.corrcoef(a[i], b[i])[0, 1] for i in range(4)]
    np.testing.assert_allclose(S.row_corr(a, b), expected)
    assert np.isnan(S.row_corr(a, np.ones_like(a))).all()


def test_v1_scaled_copies_are_one_and_small_months_dropped():
    rng = np.random.default_rng(1)
    shape = rng.uniform(size=96)
    kw = rng.uniform(1, 5, size=(31 + 10, 1)) * shape            # January 31 days, February 10
    dates = _days(41)
    out = S.v1_unit_months(np.array(["u"] * 41), dates, kw)
    assert list(zip(out.year, out.month)) == [(2019, 1)]         # February has < 15 days
    assert out.value.iloc[0] == pytest.approx(1.0)
    assert out.days.iloc[0] == 31


def test_v1_zero_days_excluded():
    rng = np.random.default_rng(2)
    kw = rng.uniform(size=(31, 96))
    kw[:20] = 0.0                                                # 11 positive days left: < 15
    assert S.v1_unit_months(np.array(["u"] * 31), _days(31), kw).empty


def test_v1_matches_addendum_j1():
    spec = importlib.util.spec_from_file_location("layer3_ntl_addendum", ROOT / "scripts" / "layer3_ntl_addendum.py")
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    rng = np.random.default_rng(3)
    dates = _days(120)
    kw = rng.gamma(2.0, 0.2, size=(240, 96))
    unit = np.array(["a"] * 120 + ["b"] * 120)
    d = np.concatenate([dates, dates])
    mine = S.v1_unit_months(unit, d, kw)
    dt = pd.DatetimeIndex(d)
    groups = [(u, (y, m), kw[(unit == u) & (dt.year == y) & (dt.month == m)])
              for u in ("a", "b") for (y, m) in sorted(set(zip(dt.year, dt.month)))]
    j1 = A.shape_similarity(groups)
    assert j1["household_months"] == len(mine)
    assert j1["within_month_mean_corr"]["median"] == pytest.approx(np.median(mine.value))


def test_v2_zero_share():
    s = S.v2_zero_share(np.array(["a", "a", "a", "a", "b", "b"]), np.array([0, 1, 0, 2, 3, 4.0]))
    assert s["a"] == 0.5 and s["b"] == 0.0


def test_v3_lag1_uses_consecutive_days_only():
    rng = np.random.default_rng(4)
    e = np.empty(3000)
    e[0] = 0.0
    for t in range(1, len(e)):
        e[t] = 0.8 * e[t - 1] + rng.normal()
    assert S.v3_lag1(np.array(["u"] * len(e)), _days(len(e)), e)["u"] == pytest.approx(0.8, abs=0.03)
    # alternating values on every other day: no consecutive pairs -> undefined
    d = pd.date_range("2019-01-01", periods=10, freq="2D")
    assert np.isnan(S.v3_lag1(np.array(["u"] * 10), d, np.arange(10.0))["u"])
    # a gap breaks the pairing: (1,2) and (10,11) are pairs, (2,10) is not
    d = pd.DatetimeIndex(["2019-01-01", "2019-01-02", "2019-01-10", "2019-01-11", "2019-01-12"])
    x = np.array([1.0, 2.0, 5.0, 6.0, 7.0])
    assert S.v3_lag1(np.array(["u"] * 5), d, x)["u"] == pytest.approx(np.corrcoef([1, 5, 6], [2, 6, 7])[0, 1])


def test_v4_weekend_ratio():
    unit = np.array(["a"] * 4 + ["b"] * 2)
    kwh = np.array([2.0, 2.0, 3.0, 3.0, 1.0, 0.0])
    t = np.array(["weekday", "weekday", "weekend", "weekend", "weekend", "weekday"])
    r = S.v4_weekend_ratio(unit, kwh, t)
    assert r["a"] == pytest.approx(1.5)
    assert np.isnan(r["b"])                                       # weekday mean 0: undefined


def test_v5_temperature_corr():
    t = np.linspace(10, 40, 50)
    unit = np.array(["a"] * 50 + ["b"] * 50)
    r = S.v5_temperature_corr(unit, np.concatenate([2 * t + 1, -t]), np.concatenate([t, t]))
    assert r["a"] == pytest.approx(1.0) and r["b"] == pytest.approx(-1.0)
    with pytest.raises(ValueError):
        S.v5_temperature_corr(np.array(["a", "a"]), np.array([1.0, 2.0]), np.array([1.0, np.nan]))


def test_window_mean_sd_matches_brute_force_and_stops_at_edges():
    rng = np.random.default_rng(7)
    dates = pd.DatetimeIndex(sorted(rng.choice(pd.date_range("2019-01-01", "2019-06-30"), 120, replace=False)))
    group = np.array(["a"] * 60 + ["b"] * 60)
    perm = rng.permutation(120)                                  # row order must not matter
    x = rng.normal(20, 5, 120)
    day = S.day_number(dates)
    m, s = S.window_mean_sd(group[perm], day[perm], x[perm], window=10)
    for i, j in enumerate(perm):
        w = (group == group[j]) & (np.abs(day - day[j]) <= 10)
        assert m[i] == pytest.approx(x[w].mean())
        assert (np.isnan(s[i]) if w.sum() < 2 else s[i] == pytest.approx(x[w].std(ddof=1)))


def test_v5_anomaly_removes_the_shared_seasonal_trend():
    n = 366
    d = _days(n, "2024-01-01")
    rng = np.random.default_rng(3)
    season = -10 * np.cos(2 * np.pi * np.arange(n) / n)          # annual cycle, 10 C amplitude
    noise_t = rng.normal(0, 1, n)
    t = 20 + season + noise_t
    e_follow = 5 + season + 2 * noise_t                          # follows the day-to-day temperature
    e_season = 5 + season + rng.normal(0, 1, n)                  # follows only the season
    unit = np.array(["f"] * n + ["s"] * n)
    date = np.concatenate([d, d])
    a = S.v5_anomaly_corr(unit, date, np.concatenate([e_follow, e_season]), np.concatenate([t, t]))
    raw = S.v5_temperature_corr(unit, np.concatenate([e_follow, e_season]), np.concatenate([t, t]))
    assert a["f"] > 0.95 and abs(a["s"]) < 0.25                  # anomaly r: only the day-to-day link
    assert raw["s"] > 0.9                                        # raw r: the season alone gives a high r
    with pytest.raises(ValueError):
        S.v5_anomaly_corr(np.array(["a", "a"]), _days(2), np.array([1.0, 2.0]), np.array([1.0, np.nan]))


def test_bootstrap_band_deterministic_and_contains_statistic():
    rng = np.random.default_rng(5)
    by = {f"h{i}": rng.normal(i % 7, 1, size=rng.integers(1, 20)) for i in range(60)}
    b1 = S.bootstrap_band(by, n=300)
    b2 = S.bootstrap_band(by, n=300)
    assert b1 == b2
    assert b1["band"][0] <= b1["statistic"] <= b1["band"][1]
    assert b1["units"] == 60 and b1["seed"] == S.BOOT_SEED and b1["percentiles"] == [2.5, 97.5]


def test_bootstrap_constant_values_and_household_weighting():
    assert S.bootstrap_band({"a": np.array([0.3]), "b": np.array([0.3, 0.3])}, n=50)["band"] == [0.3, 0.3]
    # one household with many values dominates the pooled median, as in the point statistic
    by = {"big": np.ones(99), "small": np.zeros(1)}
    assert S.emarc_statistic(by) == 1.0


def test_values_by_unit_from_frame_and_series():
    df = pd.DataFrame({"unit": ["a", "a", "b"], "value": [0.1, np.nan, 0.3]})
    v = S.values_by_unit(df)
    assert list(v["a"]) == [0.1] and list(v["b"]) == [0.3]
    s = S.values_by_unit(pd.Series({"a": 1.0, "b": np.nan}))
    assert set(s) == {"a"}


def test_simulated_statistic_median_of_source_medians():
    value = pd.Series([1.0, 2.0, 3.0, 10.0, 20.0, 5.0], index=list("uvwxyz"))
    source = pd.Series(["s1", "s1", "s1", "s2", "s2", "s3"], index=list("uvwxyz"))
    r = S.simulated_statistic(value, source)
    assert r["statistic"] == 5.0 and r["sources"] == 3          # medians 2, 15, 5 -> 5
    assert S.passes(5.0, [4.0, 6.0]) and not S.passes(6.1, [4.0, 6.0])


def test_v2_mean_at_every_level():
    """V2 as the mean (approved deviation 2026-11-19): eMARC statistic, bootstrap, simulated side."""
    by = {"a": np.array([0.0]), "b": np.array([0.0]), "c": np.array([0.09])}
    assert S.emarc_statistic(by, "mean") == pytest.approx(0.03)
    assert S.emarc_statistic(by) == 0.0                           # the median would be 0
    b = S.bootstrap_band(by, n=400, stat="mean")
    assert b["stat"] == "mean" and b["band"][0] == 0.0 and 0.03 < b["band"][1] <= 0.09   # resampled means
    value = pd.Series([0.0, 0.1, 0.2, 0.4], index=list("wxyz"))
    source = pd.Series(["s1", "s1", "s1", "s2"], index=list("wxyz"))
    r = S.simulated_statistic(value, source, stat="mean")
    assert r["statistic"] == pytest.approx((0.1 + 0.4) / 2)      # source means 0.1, 0.4


def test_edge_complete_and_v5_excludes_edge_days():
    d = _days(100)
    unit = np.array(["a"] * 100)
    ok = S.edge_complete(unit, d, window=30)
    assert ok.sum() == 40 and ok[30] and ok[69] and not ok[29] and not ok[70]
    rng = np.random.default_rng(9)
    t = rng.normal(20, 2, 100)
    e = rng.normal(5, 1, 100)
    e[:30] = 5 + 3 * (t[:30] - 20)                               # a link only on edge days
    with_edges = S.v5_anomaly_corr(unit, d, e, t, exclude_edges=False)["a"]
    without = S.v5_anomaly_corr(unit, d, e, t)["a"]
    assert with_edges > 0.4 and abs(without) < 0.35
    expected = S.window_anomaly(unit, d, e), S.window_anomaly(unit, d, t)
    assert without == pytest.approx(np.corrcoef(expected[0][ok], expected[1][ok])[0, 1])


def test_bands_overlap():
    assert S.bands_overlap([0.1, 0.2], [0.2, 0.3]) and S.bands_overlap([0.0, 1.0], [0.4, 0.5])
    assert not S.bands_overlap([0.1, 0.2], [0.21, 0.3]) and not S.bands_overlap([0.3, 0.4], [-0.1, 0.0])
