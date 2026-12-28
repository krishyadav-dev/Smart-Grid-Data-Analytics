"""Paper revision F5b (round 2 of F5): pure helpers (src/revision/f5b_design.py) and the script's fixed
design constants, on synthetic inputs (no weather data, no full-year thermal run)."""

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

from src.analytics import thermal as T
from src.revision import f5b_design as D

ROOT = Path(__file__).resolve().parents[2]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def f5b():
    return _load("revision_f5b_thermal_years_t", "scripts/revision_f5b_thermal_years.py")


@pytest.fixture(scope="module")
def f5():
    return _load("revision_f5_thermal_years_t5b", "scripts/revision_f5_thermal_years.py")


def test_poisson_sf_matches_direct_sum():
    mu = 7.3
    direct = 1.0 - sum(math.exp(-mu) * mu ** i / math.factorial(i) for i in range(20))
    assert D.poisson_sf(20, mu) == pytest.approx(direct, abs=1e-12)
    assert D.poisson_sf(0, 1.0) == 1.0
    assert D.poisson_sf(3, 0.0) == 0.0


def test_events_at_shift_and_ceiling():
    th = np.array([[97.5, 90.0], [98.2, 60.0]])
    assert D.events_at_shift(th, 0.0).sum() == 1
    assert D.events_at_shift(th, 0.6).sum() == 2
    assert D.events_at_shift(th, -0.3).sum() == 0
    rise = np.array([[60.0, 50.0], [55.0, 40.0]])
    c = D.ceiling_counts(rise, (40.0, 45.0))
    assert c["40"] == {"dt_days": 1, "distinct_days": 1, "distinct_dts": 1}
    assert c["45"] == {"dt_days": 2, "distinct_days": 2, "distinct_dts": 1}
    assert D.ceiling_counts(rise, (59.0,))["59"]["dt_days"] == 4


def test_years_rule_deterministic_counts():
    # every development year gives exactly (2, 2): N = 10 reaches 20 with certainty, N = 9 never
    r = D.years_rule([(2, 2)] * 9, gate=20, prob=0.95, n_draws=2000, seed=1, n_max=15)
    assert r["table"][8]["p_bootstrap"] == 0.0
    assert r["table"][9]["p_bootstrap"] == 1.0
    # the Poisson model is the binding (stricter) one for deterministic counts
    assert r["chosen_n_years"] > 10
    assert r["table"][r["chosen_n_years"] - 1]["p_poisson"] >= 0.95
    assert r["table"][r["chosen_n_years"] - 2]["p_poisson"] < 0.95


def test_years_rule_reproducible_and_requires_both_counts():
    a = D.years_rule([(3, 1), (1, 1), (2, 2)], 20, 0.95, 5000, 7, 30)
    b = D.years_rule([(3, 1), (1, 1), (2, 2)], 20, 0.95, 5000, 7, 30)
    assert a == b
    # the after-cut count (mean 4/3) is binding, not the total (mean 2)
    assert a["mean_after_cut_per_year"] == pytest.approx(4 / 3)
    with pytest.raises(ValueError):
        D.years_rule([], 20, 0.95, 10, 1, 5)


def test_distinct_units_counts_multiplicity():
    nan = np.nan
    fc = {"2001": np.array([[nan, 5.0], [100.0, nan]]), "2002": np.array([[nan, 7.0], [nan, nan]])}
    u = D.distinct_units(fc, ["a", "b"], ["06-13", "08-16"])
    assert u["events"] == 3
    assert u["distinct_day_dt_units"] == 2
    assert u["distinct_calendar_days"] == 2
    assert u["multiplicity"]["06-13|b"] == 2


def test_spearman_basic():
    assert D.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert D.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert math.isnan(D.spearman([1, 1, 1], [1, 2, 3]))


def test_ambient_shift_is_exact_in_frozen_model():
    """The property the design uses: a constant ambient shift moves theta_h by exactly the shift, and
    theta_h = (zero-load run with the ambient) + (zero-ambient run with the load)."""
    rng = np.random.default_rng(0)
    p = T.ThermalParams(x=0.8, y=1.6, k11=1.0, k21=1.0, k22=2.0, tau_o=180.0, tau_w=4.0,
                        R=np.array([5.0, 6.0]), dtheta_or=np.array([35.0, 40.0]), dtheta_hr=np.array([23.0, 23.0]))
    k = 0.6 + 0.6 * rng.random((200, 2))
    ta = 30.0 + 8.0 * rng.random(200)
    ta2 = np.broadcast_to(ta[:, None], k.shape)

    def run(kk, aa):
        return T.simulate(p, kk, kk, aa, T.steady_state(p, kk[0], kk[0], aa[0]), substeps=15)
    base = run(k, ta2)
    sh = run(k, ta2 + 1.7)
    np.testing.assert_allclose(sh["theta_h_max"] - base["theta_h_max"], 1.7, atol=1e-9)
    r = run(k, np.zeros_like(ta2))                        # load-only rise (ambient 0)
    a = run(np.zeros_like(k), ta2)                        # filtered ambient + no-load oil rise
    c = run(np.zeros_like(k), np.zeros_like(ta2))         # no-load oil rise alone
    np.testing.assert_allclose(base["theta_h_end"], r["theta_h_end"] + a["theta_h_end"] - c["theta_h_end"],
                               atol=1e-9)
    # the bound used for the ceiling: theta_h <= (largest ambient so far) + load-only rise
    assert (base["theta_h_max"] <= np.maximum.accumulate(ta)[:, None] + r["theta_h_max"] + 1e-9).all()


def test_design_constants_match_round1(f5b, f5):
    assert f5b.ALERT_SCALE_F == f5.ALERT_SCALE_F
    assert f5b.EVENT_GATE == f5.EVENT_GATE
    assert f5b.CARRYOVER_CUT_MIN == f5.CARRYOVER_CUT_MIN
    assert (f5b.PRIMARY_SET, f5b.PRIMARY_THR) == (f5.PRIMARY_SET, f5.PRIMARY_THR)
    assert f5b.DEV_YEARS == f5.WEATHER_YEARS
    assert f5b.REPRO_YEAR == f5.REPRO_YEAR


def test_new_streams_are_new(f5b, f5):
    assert f5b.RULE_STREAM.startswith("revision.f5b.")
    assert f5b.RULE_STREAM != f5.BOOT_STREAM
    assert D.stream_seed(f5b.RULE_STREAM) == f5.stream_seed(f5b.RULE_STREAM)


def test_spearman_perm_p_exact():
    # perfect monotone relation, n = 5: only the identity and the reversal reach |rho| = 1 -> p = 2/120
    assert D.spearman_perm_p([1, 2, 3, 4, 5], [2, 4, 6, 8, 10]) == pytest.approx(2 / 120)
    assert D.spearman_perm_p([1, 2, 3], [5, 1, 3]) == pytest.approx(1.0)
    assert math.isnan(D.spearman_perm_p([1, 1, 1], [1, 2, 3]))
    with pytest.raises(ValueError):
        D.spearman_perm_p(list(range(10)), list(range(10)))


def test_round1_bootstrap_uses_patched_f5b_stream(f5b):
    """cmd_run sets the round-1 module's BOOT_STREAM to the new f5b stream; the reused cluster bootstrap must
    then draw from (and label) the new stream."""
    r1 = f5b.r1_module()
    r1.BOOT_STREAM = f5b.BOOT_STREAM_F5B
    nan = np.nan
    ref = np.array([[5.0, nan], [nan, 30.0], [100.0, nan], [nan, nan]])
    fc = {"lstm": np.array([[5.0, nan], [nan, nan], [90.0, 1.0], [nan, nan]]),
          "persistence": np.array([[nan, nan], [nan, 20.0], [nan, nan], [nan, nan]])}
    out = r1.cluster_bootstrap(fc, ref, np.arange(4), [("lstm", "persistence")], n=50)
    assert out["stream"] == "revision.f5b.cluster-bootstrap"
    assert out["seed"] == D.stream_seed("revision.f5b.cluster-bootstrap")
    assert out["seed"] != D.stream_seed("f5-thermal-years-cluster-bootstrap")
