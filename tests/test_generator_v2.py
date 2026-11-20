"""Dataset v2 generator (Stage 5 step B): determinism, day-type and window rules, temperature
match, continuation, no SGCC energy in the load path, seasonal calibration, source re-assignment."""

import numpy as np
import pandas as pd
import pytest

from src.data_source import config
from src.data_source import dataset_v2 as V
from src.data_source import generator_v2 as G


def _lib(seed=0, gaps=True):
    """Synthetic two-source library over 2018-2019 (weekday/weekend, no holidays)."""
    rng = np.random.default_rng(seed)
    frames = []
    for h in ("A", "B"):
        dates = pd.date_range("2018-01-01", "2019-12-31", freq="D")
        if gaps and h == "B":
            dates = dates[rng.random(len(dates)) > 0.3]             # B misses ~30 % of days
        frames.append(pd.DataFrame({"household": h, "region": "Pune", "date": dates}))
    d = pd.concat(frames, ignore_index=True)
    kw = rng.uniform(0.05, 2.0, size=(len(d), 96))
    kw[rng.random(len(d)) < 0.02] = 0.0                             # some zero-energy days
    d["kwh"] = kw.sum(axis=1) * 0.25
    d["day_type"] = np.where(d.date.dt.dayofweek >= 5, V.WEEKEND, V.WEEKDAY)
    d["doy"] = V.doy_2024(d.date)
    d["z"] = rng.normal(0, 1, len(d))
    shares = pd.DataFrame({"pool_mean_daily_kwh": np.linspace(5, 8, 12),
                           "ratio_delhi_over_pool": np.linspace(0.7, 1.5, 12)}, index=range(1, 13))
    f = G.seasonal_factor(shares.ratio_delhi_over_pool, shares.pool_mean_daily_kwh)
    return G.SourceLibrary(households=np.array(["A", "B"]), days=d, kw=kw,
                           next_row=G.next_rows(d.household, d.date),
                           z_delhi=rng.normal(0, 1, 366), delhi_type=V.day_types(V.YEAR_2024, set()),
                           factor=f, shares=shares)


SOURCES = np.array(["A"] * 6 + ["B"] * 5)


def test_selection_is_deterministic_and_rng_dependent():
    lib = _lib()
    a = G.select_days(lib, SOURCES, rng=np.random.default_rng(1))
    b = G.select_days(lib, SOURCES, rng=np.random.default_rng(1))
    c = G.select_days(lib, SOURCES, rng=np.random.default_rng(2))
    assert np.array_equal(a.rows, b.rows) and np.array_equal(a.by_continuation, b.by_continuation)
    assert not np.array_equal(a.rows, c.rows)
    # household i's draws do not depend on how many households follow it
    d = G.select_days(lib, SOURCES[:3], rng=np.random.default_rng(1))
    assert np.array_equal(d.rows, a.rows[:3])


def test_default_stream_is_households_v2_day():
    lib = _lib()
    a = G.select_days(lib, SOURCES[:2])
    b = G.select_days(lib, SOURCES[:2], rng=config.rng("households.v2_day"))
    assert np.array_equal(a.rows, b.rows) and G.STREAM_DAY == "households.v2_day"


@pytest.mark.parametrize("matching", [True, False])
def test_day_type_window_and_own_source(matching):
    lib = _lib()
    sel = G.select_days(lib, SOURCES, G.GenOptions(temperature_matching=matching), rng=np.random.default_rng(3))
    d = lib.days
    assert (d.household.to_numpy()[sel.rows] == SOURCES[:, None]).all()
    assert (d.day_type.to_numpy()[sel.rows] == lib.delhi_type[None, :]).all()
    gap = np.abs(d.doy.to_numpy()[sel.rows] - np.arange(366)[None, :])
    assert (np.minimum(gap, 366 - gap) <= V.WINDOW_DAYS).all()


def test_temperature_match_keeps_the_k_nearest():
    lib = _lib()
    opts = G.GenOptions()
    for h in ("A", "B"):
        opt = G.candidate_options(lib, h, opts)
        assert (opt >= 0).sum(axis=1).tolist() == [V.K] * 366
        d = lib.days
        rows_h = np.flatnonzero(d.household.to_numpy() == h)
        for t in (0, 100, 200, 365):
            cand = rows_h[(d.day_type.to_numpy()[rows_h] == lib.delhi_type[t])
                          & (V.calendar_distance(np.array([t]), d.doy.to_numpy()[rows_h])[0] <= V.WINDOW_DAYS)]
            dz = np.abs(lib.z_delhi[t] - d.z.to_numpy())
            kept = opt[t]
            others = np.setdiff1d(cand, kept)
            assert set(kept) <= set(cand) and dz[kept].max() <= dz[others].min()


def test_large_k_keeps_at_most_the_window_candidates():
    lib = _lib()
    blind = G.candidate_options(lib, "B", G.GenOptions(temperature_matching=False))
    n_c = (blind >= 0).sum(axis=1)
    for k in (10, 20, 200):
        opt = G.candidate_options(lib, "B", G.GenOptions(k=k))
        n = (opt >= 0).sum(axis=1)
        assert (n == np.minimum(k, n_c)).all()
        for t in (0, 150, 365):
            assert set(opt[t][opt[t] >= 0]) <= set(blind[t][blind[t] >= 0])
    assert (n == n_c).all()                                        # k = 200: every candidate


def test_blind_variant_keeps_every_window_candidate():
    lib = _lib()
    opt = G.candidate_options(lib, "A", G.GenOptions(temperature_matching=False))
    n = (opt >= 0).sum(axis=1)
    assert n.min() > V.K                                           # A: two years, ~ 2 x 61 x type share
    sel = G.select_days(lib, SOURCES, G.GenOptions(temperature_matching=False), rng=np.random.default_rng(4))
    assert sel.info["temperature_matching"] is False


def test_continuation_rule():
    lib = _lib()
    opts = G.GenOptions()
    sel = G.select_days(lib, SOURCES, opts, rng=np.random.default_rng(5))
    assert not sel.by_continuation[:, 0].any()
    for i, h in enumerate(SOURCES):
        opt = G.candidate_options(lib, h, opts)
        for t in range(1, 366):
            nxt = lib.next_row[sel.rows[i, t - 1]]
            allowed = nxt >= 0 and nxt in opt[t]
            assert sel.by_continuation[i, t] == allowed
            if allowed:
                assert sel.rows[i, t] == nxt
            else:
                assert sel.rows[i, t] in opt[t]
    assert 0 < sel.info["continuation_share"] < 1


def test_continuation_takes_the_next_day_when_it_is_kept():
    """Constant z on both sides: every candidate ties, the K kept are the earliest; a source
    whose days are all one type always continues inside a run of kept days."""
    lib = _lib(gaps=False)
    lib.days["z"] = 0.0
    lib.z_delhi[:] = 0.0
    lib.delhi_type[:] = V.WEEKDAY
    lib.days["day_type"] = V.WEEKDAY
    sel = G.select_days(lib, np.array(["A"]), G.GenOptions(temperature_matching=False),
                        rng=np.random.default_rng(6))
    assert sel.by_continuation[0, 1:].mean() > 0.9                  # nearly every day continues


def test_fewer_than_k_candidates_is_a_stop():
    lib = _lib()
    keep = ~((lib.days.household == "A") & (lib.days.date.dt.month == 6))
    keep &= ~((lib.days.household == "A") & (lib.days.date.dt.month.isin([5, 7])))
    d = lib.days[keep].reset_index(drop=True)
    lib2 = G.SourceLibrary(lib.households, d, lib.kw[keep.to_numpy()], G.next_rows(d.household, d.date),
                           lib.z_delhi, lib.delhi_type, lib.factor, lib.shares)
    with pytest.raises(ValueError, match="run-sheet stop"):
        G.select_days(lib2, np.array(["A"]), rng=np.random.default_rng(0))


def test_load_is_the_source_day_times_factor_and_no_sgcc_energy():
    from src.data_source.feeder_model import build_network
    lib = _lib()
    dts = build_network("B")["dts"]
    counts = {b: 0 for b in sorted(set(dts.bus))}
    counts[sorted(counts)[0]] = len(SOURCES)
    for calibration in (True, False):
        sel = G.select_days(lib, SOURCES, G.GenOptions(calibration=calibration), rng=np.random.default_rng(7))
        off = np.zeros((len(SOURCES), 366), bool)
        a = G.build_households_v2(lib, sel, SOURCES, counts, dts, off, np.arange(11), np.arange(11),
                                  np.random.default_rng(8))
        # SGCC identity and the offline mask do not enter the load
        b = G.build_households_v2(lib, sel, SOURCES, counts, dts, ~off, np.arange(11) + 999,
                                  np.arange(11) + 5, np.random.default_rng(8))
        assert np.array_equal(a.true_kwh, b.true_kwh)
        f = lib.factor if calibration else np.ones(366)
        for t in (0, 59, 180, 365):
            want = lib.kw[sel.rows[:, t]] * f[t]
            np.testing.assert_allclose(a.true_kw_day(t), want, rtol=1e-6, atol=1e-6)
            np.testing.assert_allclose(G.household_kw_day(lib, sel, t), want)
        assert a.profile_id.shape == (11, 366) and np.array_equal(a.offline, off)


def test_window_slice_matches_the_full_year():
    from src.data_source.feeder_model import build_network
    lib = _lib()
    dts = build_network("B")["dts"]
    counts = {b: 0 for b in sorted(set(dts.bus))}
    counts[sorted(counts)[0]] = len(SOURCES)
    sel = G.select_days(lib, SOURCES, rng=np.random.default_rng(9))
    june = pd.date_range("2024-06-01", "2024-06-30")
    full = G.build_households_v2(lib, sel, SOURCES, counts, dts, np.zeros((11, 366), bool), np.arange(11),
                                 np.arange(11), np.random.default_rng(1))
    part = G.build_households_v2(lib, sel, SOURCES, counts, dts, np.zeros((11, 30), bool), np.arange(11),
                                 np.arange(11), np.random.default_rng(1), days=june)
    i0 = (june[0] - V.YEAR_2024[0]).days
    np.testing.assert_array_equal(part.true_kwh, full.true_kwh[:, i0:i0 + 30])
    np.testing.assert_array_equal(part.true_kw_day(3), full.true_kw_day(i0 + 3))


def test_seasonal_factor_smooth_circular_normalised():
    ratio = pd.Series([1.13, 0.91, 0.67, 0.67, 0.72, 1.12, 1.38, 1.56, 1.45, 0.98, 0.83, 0.94], index=range(1, 13))
    e = pd.Series([3.9, 4.1, 5.3, 6.4, 7.1, 5.5, 4.6, 4.2, 4.3, 4.7, 4.2, 3.8], index=range(1, 13))
    f = G.seasonal_factor(ratio, e)
    mid = G.mid_month_doy()
    assert mid[0] == 15.0 and mid[1] == 45.0 and mid[11] == 350.0
    c = f[15] / ratio[1]
    np.testing.assert_allclose(f[mid.astype(int)[[0, 1, 11]]], c * ratio[[1, 2, 12]].to_numpy())
    em = e.to_numpy()[V.YEAR_2024.month.to_numpy() - 1]
    assert (f * em).sum() == pytest.approx(em.sum())                 # annual mean daily energy kept
    steps = np.abs(np.diff(f))
    assert steps.max() < 0.03 and abs(f[0] - f[-1]) < 0.03          # no month-boundary step, circular
    raw_jump = np.abs(np.diff(ratio.to_numpy())).max() * c
    assert steps.max() < raw_jump / 10


def test_reassign_keeps_pool_sources_and_moves_the_rest():
    v1 = np.array(["H1", "", "H9", "H2", "H9", "H3", ""], dtype=object)
    pool = np.array(["H3", "H1", "H2"])
    a, moved = G.reassign_sources(v1, pool, np.random.default_rng(0))
    b, _ = G.reassign_sources(v1, pool, np.random.default_rng(0))
    assert list(moved) == [False, False, True, False, True, False, False]
    assert list(a[[0, 3, 5]]) == ["H1", "H2", "H3"] and a[1] == "" and a[6] == ""
    assert set(a[moved]) <= set(pool) and np.array_equal(a, b)
    r = np.random.default_rng(0).integers(0, 3, size=2)
    assert list(a[moved]) == list(np.array(sorted(pool))[r])          # uniform over the sorted pool ids


def test_expected_series_and_counts():
    lib = _lib()
    w = pd.Series({"A": 3.0, "B": 1.0})
    s_on = G.expected_series(lib, w, G.GenOptions(calibration=False))
    s_a = G.expected_series(lib, pd.Series({"A": 1.0}), G.GenOptions(calibration=False))
    s_b = G.expected_series(lib, pd.Series({"B": 1.0}), G.GenOptions(calibration=False))
    np.testing.assert_allclose(s_on, 0.75 * s_a + 0.25 * s_b)
    s_cal = G.expected_series(lib, w, G.GenOptions(calibration=True))
    np.testing.assert_allclose(s_cal, s_on * lib.factor[:, None])
    c = G.counts_from_series(np.full((366, 96), 0.5))
    assert c["s_design"] == pytest.approx(1.0) and c["pool_avg_peak_kw"] == pytest.approx(0.5)


@pytest.mark.skipif(not (G.ERA5_V2_META.exists() and (config.EMARC_DIR / "eMARC load blocks.csv").exists()
                         and G.SLDC_MONTHLY_CSV.exists()), reason="eMARC / ERA5 v2 / SLDC monthly absent")
def test_real_library_selection_rules():
    lib = G.build_library()
    assert lib.info["sources"] == 56 and lib.info["source_days"] == 33980
    assert lib.shares.ratio_delhi_over_pool.round(3).tolist()[:4] == [1.128, 0.911, 0.673, 0.671]
    src = np.repeat(lib.households[:4], 2)                            # identical twins share a source
    sel = G.select_days(lib, src, rng=np.random.default_rng(0))
    d = lib.days
    assert (d.household.to_numpy()[sel.rows] == src[:, None]).all()
    assert (d.day_type.to_numpy()[sel.rows] == lib.delhi_type[None, :]).all()
    assert not np.array_equal(sel.rows[0], sel.rows[1])


def test_frozen_config_is_z10_and_consistent():
    f = G.load_frozen()
    o = G.frozen_options()
    assert (o.temperature_matching, o.calibration, o.k) == (True, True, 10)
    assert f["selection"]["rule"] == "Z10" and f["selection"]["stream"] == G.STREAM_DAY
    c = f["counts"]
    assert sum(c["per_bus"].values()) == c["total"] == 6928
    assert set(c["per_bus"]) == set(G.H.lv_phase_loads())
    assert len(f["sources"]["pool"]["households"]) == 56
    assert f["theft"]["streams"] == {"pick": "theft.pick/v2", "attack": "theft.attack/v2"}
    assert f["households"]["mostly_zero_flag"] is False


@pytest.mark.skipif(not ((config.EMARC_DIR / "eMARC load blocks.csv").exists() and G.SLDC_MONTHLY_CSV.exists()),
                    reason="eMARC / SLDC monthly absent")
def test_frozen_config_matches_the_data():
    f = G.load_frozen()
    p = V.source_pool()
    assert f["sources"]["pool"]["households"] == p["households"]
    assert f["sources"]["cleaning"]["complete_days_after_cleaning"] == len(p["days"].days)
    sh = G.seasonal_shares(p["days"].days)
    for m in range(1, 13):
        assert f["calibration"]["r_m"][m] == pytest.approx(sh.ratio_delhi_over_pool[m], abs=1e-5)
        assert f["calibration"]["pool_mean_daily_kwh"][m] == pytest.approx(sh.pool_mean_daily_kwh[m], abs=1e-5)
