"""F2 (paper revision): the balance-gap layer (src/revision/balance_gaps.py) and the scenario generators."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.revision import balance_gaps as G  # noqa: E402


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _script("revision_f2_common")
E5 = _script("revision_e5_common")

DAYS = pd.date_range("2024-01-01", "2024-12-31", freq="D")
DTS = [f"dt{i}" for i in range(5)]


def _dt15(days=DAYS, dts=DTS, value=1.0):
    idx = pd.date_range(days[0], days[-1] + pd.Timedelta(hours=23, minutes=45), freq="15min")
    return pd.DataFrame(value, index=idx, columns=list(dts))


def _ntl(seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame(rng.normal(50, 10, (len(DAYS), len(DTS))), index=DAYS, columns=DTS)


# ------------------------------------------------------------------------------------------------ completeness

def test_dt_day_missing_whole_and_partial_days():
    x = _dt15()
    x.loc["2024-02-03", "dt1"] = np.nan                              # whole day
    x.loc["2024-02-05 10:00":"2024-02-05 11:45", "dt2"] = np.nan     # 8 intervals
    x.loc["2024-02-06 23:45", "dt3"] = np.inf                        # one non-finite value
    m = G.dt_day_missing(x)
    assert m.shape == (366, 5)
    assert m.loc["2024-02-03", "dt1"] and m.loc["2024-02-05", "dt2"] and m.loc["2024-02-06", "dt3"]
    assert int(m.to_numpy().sum()) == 3
    p = G.dt_day_present_intervals(x)
    assert p.loc["2024-02-05", "dt2"] == 88 and p.loc["2024-02-03", "dt1"] == 0 and p.loc["2024-01-01", "dt0"] == 96


def test_completeness_report_counts():
    m = pd.DataFrame(False, index=DAYS, columns=DTS)
    m.iloc[:10, 0] = True
    m.iloc[5, 3] = True
    hh = pd.DataFrame(1.0, index=["h1", "h2", "h3"], columns=DAYS)
    hh.loc["h1", DAYS[20]] = np.nan
    hh.loc[["h1", "h2"], DAYS[30]] = np.nan                          # every household of dt0 offline
    idx = pd.Series({"h1": "dt0", "h2": "dt0", "h3": "dt1"})
    r = G.completeness_report(m, hh, idx)
    assert r["per_dt"]["dt0"]["dt_days_missing"] == 10 and r["per_dt"]["dt0"]["dt_days_used"] == 356
    assert r["per_dt"]["dt0"]["household_days_offline"] == 3
    assert r["per_dt"]["dt0"]["used_dt_days_no_household_online"] == 1
    assert r["total"]["dt_days_missing"] == 11 and r["total"]["dt_days"] == 366 * 5


def test_household_coverage():
    hh = pd.DataFrame(1.0, index=["a", "b", "c", "d"], columns=DAYS[:3])
    hh.loc["a", DAYS[1]] = np.nan
    idx = pd.Series({"a": "dt0", "b": "dt0", "c": "dt1", "d": "dt1"})
    cov = G.household_coverage(hh, idx, ["dt0", "dt1"])
    assert cov.loc[DAYS[1], "dt0"] == 0.5 and cov.loc[DAYS[0], "dt0"] == 1.0 and cov.loc[DAYS[1], "dt1"] == 1.0


# ------------------------------------------------------------------------------------------------ gap rules

def test_skip_and_scale_equals_e5_rule():
    ntl = _ntl()
    rng = np.random.default_rng(3)
    miss = pd.DataFrame(rng.random(ntl.shape) < 0.1, index=DAYS, columns=DTS)
    assert G.skip_and_scale(ntl, miss)[0] == pytest.approx(E5.skip_and_scale(ntl, miss)[0], rel=1e-12)


def test_skip_and_scale_without_gaps_is_the_sum_and_dt_without_days_is_zero():
    ntl = _ntl()
    none = pd.DataFrame(False, index=DAYS, columns=DTS)
    assert G.skip_and_scale(ntl, none)[0] == pytest.approx(ntl.to_numpy().sum())
    allm = none.copy()
    allm["dt0"] = True
    tot, per = G.skip_and_scale(ntl, allm)
    assert per["dt0"] == 0.0 and tot == pytest.approx(ntl.drop(columns="dt0").to_numpy().sum())


def test_local_fill_keeps_used_days_and_fills_locally():
    ntl = pd.DataFrame(np.repeat(np.arange(len(DAYS), dtype=float)[:, None], len(DTS), axis=1),
                       index=DAYS, columns=DTS)                      # a ramp: local mean = the day itself
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    miss.iloc[100, 0] = True
    f = G.local_fill_frame(ntl, miss, window=7, min_days=3)
    assert f.iloc[100, 0] == pytest.approx(100.0)                    # symmetric window around a ramp
    assert (f.where(~miss) == ntl.where(~miss)).to_numpy()[~miss.to_numpy()].all()
    # skip-and-scale fills with the year mean instead
    assert G.skip_and_scale(ntl, miss)[1]["dt0"] == pytest.approx(ntl["dt0"].drop(DAYS[100]).mean() * 366)


def test_local_fill_window_doubles_and_falls_back():
    ntl = _ntl(1)
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    miss.iloc[50:80, 1] = True                                       # 30-day block: window 7 holds no used day
    f = G.local_fill_frame(ntl, miss, window=7, min_days=3)
    assert np.isfinite(f["dt1"]).all()
    miss["dt2"] = True                                               # no used day at all: 0
    f2 = G.local_fill_frame(ntl, miss, window=7, min_days=3)
    assert (f2["dt2"] == 0).all()


def test_local_fill_with_a_year_window_equals_skip_and_scale():
    ntl = _ntl(2)
    rng = np.random.default_rng(4)
    miss = pd.DataFrame(rng.random(ntl.shape) < 0.2, index=DAYS, columns=DTS)
    assert G.local_fill(ntl, miss, window=400, min_days=1)[0] == pytest.approx(G.skip_and_scale(ntl, miss)[0])


# ------------------------------------------------------------------------------------------------ drift

def test_drift_check_recovers_a_common_trend():
    head = pd.Series(1000.0, index=DAYS)
    t = G.year_fraction(DAYS)
    beta = 0.004
    dt_day = pd.DataFrame({d: 190.0 * (1 + beta * t) for d in DTS}, index=DAYS)
    lt = pd.Series(50.0 * (1 + beta * t), index=DAYS)                # r = 1.0 (1 + beta t)
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    r = G.drift_check(head, dt_day, lt, miss, 5e-4)
    assert r["beta_per_year"] == pytest.approx(beta, rel=1e-6) and r["flag"] is True
    flat = G.drift_check(head, dt_day.iloc[:, :] * 0 + 190.0, lt * 0 + 50.0, miss, 5e-4)
    assert abs(flat["beta_per_year"]) < 1e-12 and flat["flag"] is False


def test_drift_check_skips_days_with_a_missing_dt():
    head = pd.Series(1000.0, index=DAYS)
    dt_day = pd.DataFrame(200.0, index=DAYS, columns=DTS)
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    miss.iloc[:100, 0] = True
    dt_day.iloc[:100, 0] = 0.0                                       # the engine's 0 kWh on missing DT-days
    r = G.drift_check(head, dt_day, pd.Series(0.0, index=DAYS), miss, 5e-4)
    assert r["days_used"] == 266 and abs(r["beta_per_year"]) < 1e-12


def test_corrected_ntl_dt_is_the_linear_identity():
    dt_day = pd.DataFrame(100.0, index=DAYS, columns=DTS)
    ntl = _ntl()
    fac = G.drift_correct_factors(DAYS, 0.01)
    out = G.corrected_ntl_dt(ntl, dt_day, fac)
    exp = ntl + dt_day.div(fac, axis=0) - dt_day
    assert np.allclose(out.to_numpy(), exp.to_numpy())
    assert fac.iloc[0] == pytest.approx(1 + 0.01 * 0.5 / 366)


# ------------------------------------------------------------------------------------------------ generators

def test_streams_are_named_and_phase_separated():
    a = C.stream("dev", "common_days", 0, 0).random(5)
    b = C.stream("sealed", "common_days", 0, 0).random(5)
    a2 = C.stream("dev", "common_days", 0, 0).random(5)
    assert np.array_equal(a, a2) and not np.array_equal(a, b)
    with pytest.raises(ValueError):
        C.stream("test", "common_days", 0, 0)


def test_common_and_group_days():
    rng = np.random.default_rng(0)
    m = C.common_days(DAYS, DTS, 5.0, rng)
    assert m.any(axis=1).sum() == round(0.05 * 366) and (m.all(axis=1) == m.any(axis=1)).all()
    g = C.group_days(DAYS, DTS, 3, 5.0, rng)
    assert g.any(axis=0).sum() == 3 and g.any(axis=1).sum() == round(0.05 * 366)


@pytest.mark.parametrize("common", [True, False])
def test_blocks_share_and_length(common):
    rng = np.random.default_rng(1)
    m = C.blocks(DAYS, DTS, 7, 5.0, rng, common=common)
    assert (m.sum(axis=0) == round(0.05 * 366)).all()
    if common:
        assert (m.all(axis=1) == m.any(axis=1)).all()
    col = m.iloc[:, 0].to_numpy().astype(int)
    runs = np.diff(np.flatnonzero(np.diff(np.r_[0, col, 0])))[::2]
    assert runs.sum() == round(0.05 * 366)


def test_peak_month_blocks_stay_in_peak_months():
    rng = np.random.default_rng(2)
    m = C.peak_month_blocks(DAYS, DTS, [6, 7, 8], 50.0, rng)
    hit = m.any(axis=1)
    assert set(pd.DatetimeIndex(hit[hit].index).month) <= {6, 7, 8}
    assert hit.sum() == round(0.5 * 92)
    full = C.peak_month_blocks(DAYS, DTS, [6, 7, 8], 100.0, rng)
    assert full.any(axis=1).sum() == 92


def test_intraday_outages_make_partial_days_that_the_layer_drops():
    rng = np.random.default_rng(3)
    x = C.intraday(_dt15(), 5.0, 12, rng)
    m = G.dt_day_missing(x)
    assert m.any(axis=1).sum() == round(0.05 * 366) and (m.all(axis=1) == m.any(axis=1)).all()
    p = G.dt_day_present_intervals(x)
    assert (p[m].stack() < 96).all() and (p[m].stack() >= 96 - 48).all()


def test_dcu_days_blank_every_household_of_the_dt():
    hh = pd.DataFrame(1.0, index=[f"h{i}" for i in range(10)], columns=DAYS)
    idx = pd.Series({f"h{i}": DTS[i % 5] for i in range(10)})
    out, dcu = C.dcu_days(hh, idx, DTS, 2.0, np.random.default_rng(4))
    assert dcu.to_numpy().sum() == round(0.02 * 366 * 5)
    cov = G.household_coverage(out, idx, DTS)
    assert ((cov == 0) == dcu).to_numpy().all()


def test_ct_batch_and_common_linear_factors():
    idx = _dt15().index
    fac, info = C.ct_batch_linear(idx, DTS, 3, 1.0, np.random.default_rng(5))
    assert len(info["group"]) == 3 and abs(info["delta"]) <= 0.01
    assert (fac[[d for d in DTS if d not in info["group"]]] == 1.0).all().all()
    assert fac[info["group"][0]].iloc[-1] == pytest.approx(1 + info["delta"])
    cl = C.common_linear(idx, DTS, 0.5)
    assert cl.iloc[0].eq(1.0).all() and cl.iloc[-1].sub(1.005).abs().max() < 1e-12
    st, sinfo = C.ct_step(idx, DTS, 5, 1.0, np.random.default_rng(6))
    assert set(np.unique(st.to_numpy().round(12))) <= {1.0, round(1 + sinfo["delta"], 12)}


def test_household_episodes_add_offline_days():
    hh = pd.DataFrame(1.0, index=[f"h{i}" for i in range(400)], columns=DAYS)
    out = C.household_episodes(hh, 10.0, np.random.default_rng(7))
    share = out.isna().to_numpy().mean()
    assert 0.07 < share < 0.13


# ------------------------------------------------------------------------------------------------ F2 additions

def _hh_two_dts(n_per=6, seed=0):
    rng = np.random.default_rng(seed)
    ids = [f"h{i}" for i in range(2 * n_per)]
    idx = pd.Series({h: ("dt0" if i < n_per else "dt1") for i, h in enumerate(ids)})
    level = rng.uniform(2, 10, len(ids))[:, None]
    day = 1 + 0.3 * np.sin(np.arange(len(DAYS)) / 20.0)[None, :]
    hh = pd.DataFrame(level * day * rng.lognormal(0, 0.3, (len(ids), len(DAYS))), index=ids, columns=DAYS)
    return hh, idx


def test_ratio_of_sums_is_exact_for_proportional_households():
    # every household a fixed multiple of the DT's daily level: the ratio of sums recovers the gap exactly
    ids = ["a", "b", "c"]
    idx = pd.Series({h: "dt0" for h in ids})
    base = 5 + np.sin(np.arange(len(DAYS)) / 7.0)
    hh = pd.DataFrame(np.vstack([1.0 * base, 2.0 * base, 3.0 * base]), index=ids, columns=DAYS)
    truth = hh.copy()
    hh.loc["b", DAYS[40]] = np.nan
    med = pd.DataFrame(0.0, index=hh.index, columns=hh.columns)
    e = G.offline_estimate_ratio_of_sums(hh, idx, med)
    assert e.loc["b", DAYS[40]] == pytest.approx(truth.loc["b", DAYS[40]], rel=1e-12)
    assert (e.drop(columns=DAYS[40]) == 0).all().all() and e.loc["a"].eq(0).all()


def test_ratio_of_sums_falls_back_to_the_median_rule_without_neighbours():
    hh, idx = _hh_two_dts()
    dt0 = idx.index[idx == "dt0"]
    hh.loc[dt0, DAYS[100]] = np.nan                                   # every household of dt0 offline
    med = pd.DataFrame(7.0, index=hh.index, columns=hh.columns)
    e = G.offline_estimate_ratio_of_sums(hh, idx, med)
    assert (e.loc[dt0, DAYS[100]] == 7.0).all()


def test_replace_offline_estimate_is_linear():
    hh, idx = _hh_two_dts()
    ntl = pd.DataFrame(10.0, index=DAYS, columns=["dt0", "dt1"])
    old = pd.DataFrame(1.0, index=DAYS, columns=["dt0", "dt1"])
    new_hh = pd.DataFrame(0.0, index=hh.index, columns=DAYS)
    new_hh.iloc[0, 5] = 3.0                                           # h0 on dt0
    out = G.replace_offline_estimate(ntl, old, new_hh, idx)
    assert out.loc[DAYS[5], "dt0"] == pytest.approx(10.0 + 1.0 - 3.0)
    assert out.loc[DAYS[6], "dt1"] == pytest.approx(11.0)


def test_drift_track_follows_a_step_and_stays_flat_without_drift():
    head = pd.Series(1000.0, index=DAYS)
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    flat = pd.DataFrame(200.0, index=DAYS, columns=DTS)
    lt = pd.Series(0.0, index=DAYS)
    r0 = G.drift_track(head, flat, lt, miss, 7, 5e-4)
    assert r0["max_abs_dev"] < 1e-12 and r0["flag"] is False
    step = flat.copy()
    step.iloc[200:] *= 1.004
    r1 = G.drift_track(head, step, lt, miss, 7, 5e-4)
    assert r1["flag"] is True and r1["factors"].iloc[-1] == pytest.approx(1.004)
    assert r1["factors"].iloc[0] == pytest.approx(1.0)
    corr = G.corrected_ntl_dt(pd.DataFrame(0.0, index=DAYS, columns=DTS), step, r1["factors"])
    # away from the step (+/- the half-window) the correction removes it exactly
    assert np.allclose((corr + step).iloc[:190].to_numpy(), 200.0)
    assert np.allclose((corr + step).iloc[210:].to_numpy(), 200.0)


def test_drift_track_ignores_days_with_a_missing_dt():
    head = pd.Series(1000.0, index=DAYS)
    dt_day = pd.DataFrame(200.0, index=DAYS, columns=DTS)
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    miss.iloc[150:250, 2] = True
    dt_day.iloc[150:250, 2] = 0.0
    r = G.drift_track(head, dt_day, pd.Series(0.0, index=DAYS), miss, 7, 5e-4)
    assert r["days_used"] == 266 and r["max_abs_dev"] < 1e-12


def _fake_est(hh, idx, dt_day, eoff_hh):
    from src.analytics import ntl_engine as N
    billed = N.per_dt(hh, idx, dt_day.columns).reindex(dt_day.index)
    eoff_dt = N.per_dt(eoff_hh, idx, dt_day.columns).reindex(dt_day.index)
    ntl = dt_day - billed - eoff_dt
    return {"ntl_dt": {0.0: ntl}, "bottom_up": ntl.sum(axis=1), "dt_day": dt_day, "eoff_dt": eoff_dt,
            "head_day": dt_day.sum(axis=1) * 1.01, "eoff_rules": {"median": {"household": eoff_hh * 0}}}


def test_apply_layer_variants_and_completeness():
    hh, idx = _hh_two_dts()
    dt_day = pd.DataFrame({"dt0": hh.loc[idx.index[idx == "dt0"]].sum() * 1.05,
                           "dt1": hh.loc[idx.index[idx == "dt1"]].sum() * 1.05})
    eoff = pd.DataFrame(0.0, index=hh.index, columns=DAYS)
    est = _fake_est(hh, idx, dt_day, eoff)
    miss = pd.DataFrame(False, index=DAYS, columns=["dt0", "dt1"])
    miss.iloc[30:40, 0] = True
    est["ntl_dt"][0.0].iloc[30:40, 0] = -999.0                        # what the engine would give on 0 kWh days
    est["bottom_up"] = est["ntl_dt"][0.0].sum(axis=1)
    hh2 = hh.copy()
    hh2.loc[idx.index[idx == "dt1"], DAYS[60]] = np.nan              # one DCU day on dt1
    rules = G.GapRules(window=14, min_days=3, drift_half_window=7, drift_threshold=5e-4)
    lay = G.apply_layer(est, miss, rules, hh2, idx, pd.Series(0.0, index=DAYS))
    assert set(lay.estimates_kwh) == set(G.VARIANTS)
    assert lay.missing["f2"].loc[DAYS[60], "dt1"] and not lay.missing["dt"].loc[DAYS[60], "dt1"]
    assert lay.completeness["f2_total"]["dt_days_zero_household_coverage_added"] == 1
    assert lay.completeness["per_dt"]["dt0"]["dt_days_missing"] == 10
    assert lay.estimates_kwh["frozen"] < lay.estimates_kwh["sas"]     # the -999 days are dropped
    assert abs(lay.drift["max_abs_dev"]) < 1e-9 and lay.drift["flag"] is False


def test_drift_track_anchor_is_the_median_of_the_first_days():
    head = pd.Series(1000.0, index=DAYS)
    dt_day = pd.DataFrame(200.0, index=DAYS, columns=DTS)
    dt_day.iloc[0] *= 1.01                                            # one odd day at the start
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    lt = pd.Series(0.0, index=DAYS)
    r30 = G.drift_track(head, dt_day, lt, miss, 7, 5e-4, anchor_days=30)
    assert r30["factors"].iloc[100] == pytest.approx(1.0)              # the median ignores the odd day
    step = dt_day.copy()
    step.iloc[200:] *= 1.002
    r = G.drift_track(head, step, lt, miss, 7, 5e-4, anchor_days=30)
    assert r["factors"].iloc[-1] == pytest.approx(1.002) and r["flag"] is True
