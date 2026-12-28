"""F2b (paper revision, round 2 of F2): the shrinkage layer (src/revision/f2b_shrink.py) and the F2b scripts."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.revision import f2b_shrink as B  # noqa: E402

DAYS = pd.date_range("2024-01-01", "2024-12-31", freq="D")
DTS = ["a", "b"]


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_window_sum_matches_naive():
    rng = np.random.default_rng(0)
    a = rng.normal(size=(40, 3))
    for w in (0, 1, 5, 50):
        got = B.window_sum(a, w)
        exp = np.array([a[max(0, i - w):i + w + 1].sum(axis=0) for i in range(40)])
        assert np.allclose(got, exp)
    assert np.allclose(B.window_sum(a.T, 3, axis=1), B.window_sum(a, 3).T)


def _frames(seed=1):
    rng = np.random.default_rng(seed)
    e = pd.DataFrame(rng.uniform(900, 1100, (len(DAYS), 2)), index=DAYS, columns=DTS)
    f = 0.02 * e + pd.DataFrame(rng.normal(0, 5, e.shape), index=DAYS, columns=DTS)
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    return f, e, miss


def test_trend_reproduces_a_series_proportional_to_the_energy():
    _, e, miss = _frames()
    f = 0.03 * e
    T = B.local_trend(f, e, miss, 7)
    assert np.allclose(T.to_numpy(), f.to_numpy())


def test_shrink_limits_and_missing_days_kept():
    f, e, miss = _frames()
    miss.iloc[10:13, 0] = True
    f.iloc[10:13, 0] = 123.0                           # a filled value the layer must keep
    zero = pd.DataFrame(0.0, index=DAYS, columns=DTS)
    out0, w0 = B.shrink(f, e, miss, zero, B.ShrinkRules(tau2=25.0))
    assert np.allclose(out0.to_numpy(), f.to_numpy()) and np.allclose(w0.to_numpy(), 1.0)
    big = pd.DataFrame(1e12, index=DAYS, columns=DTS)
    out1, _ = B.shrink(f, e, miss, big, B.ShrinkRules(tau2=25.0, half_window=7))
    T = B.local_trend(f, e, miss, 7)
    used = ~miss.to_numpy()
    assert np.allclose(out1.to_numpy()[used], T.to_numpy()[used], atol=1e-6)
    assert np.allclose(out1.iloc[10:13, 0], 123.0)
    # V = tau2 -> halfway
    mid = pd.DataFrame(25.0, index=DAYS, columns=DTS)
    out2, w2 = B.shrink(f, e, miss, mid, B.ShrinkRules(tau2=25.0, half_window=7))
    assert np.allclose(w2.to_numpy()[used], 0.5)
    assert np.allclose(out2.to_numpy()[used], 0.5 * (f.to_numpy()[used] + T.to_numpy()[used]))


def test_shrink_reduces_independent_noise():
    rng = np.random.default_rng(3)
    e = pd.DataFrame(rng.uniform(900, 1100, (len(DAYS), 2)), index=DAYS, columns=DTS)
    truth = 0.02 * e
    noise = pd.DataFrame(rng.normal(0, 12, e.shape), index=DAYS, columns=DTS)
    miss = pd.DataFrame(False, index=DAYS, columns=DTS)
    V = pd.DataFrame(144.0, index=DAYS, columns=DTS)
    out, _ = B.shrink(truth + noise, e, miss, V, B.ShrinkRules(tau2=25.0, half_window=14))
    assert (out - truth).abs().to_numpy().mean() < 0.5 * noise.abs().to_numpy().mean()


def test_noise_variance_counts_offline_households():
    hh = pd.DataFrame(np.tile(np.arange(1, 5, dtype=float)[:, None], (1, len(DAYS))), index=list("wxyz"),
                      columns=DAYS)
    rng = np.random.default_rng(5)
    hh = hh * (1 + 0.1 * rng.normal(size=hh.shape))
    idx = pd.Series(["a", "a", "b", "b"], index=list("wxyz"))
    hh.iloc[0, 5] = np.nan                     # one offline household on DT a, day 5
    hh.iloc[2:4, 7] = np.nan                   # DT b has no online household on day 7
    V, info = B.household_noise_variance(hh, idx, ["a", "b"], B.ShrinkRules())
    assert V.loc[DAYS[5], "a"] > 0 and V.loc[DAYS[6], "a"] == 0.0 and V.loc[DAYS[5], "b"] == 0.0
    assert np.isnan(V.loc[DAYS[7], "b"])
    assert info["a"]["households"] == 2
    V2, _ = B.household_noise_variance(hh, idx, ["a", "b"], B.ShrinkRules(v_scale=2.0))
    assert np.isclose(V2.loc[DAYS[5], "a"], 2 * V.loc[DAYS[5], "a"])


def test_withhold_mask():
    V = pd.DataFrame([[0.0, 100.0], [np.nan, 16.0]], columns=DTS)
    m = B.withhold_mask(V, 5.0)
    assert m.to_numpy().tolist() == [[False, True], [True, False]]


# ------------------------------------------------------------------------------------------------ scripts

C = _script("revision_f2b_common")


def test_streams_are_new_and_phase_separated():
    a = C.stream("dev", "hh_episodes", 1, 0).random(5)
    b = C.stream("sealed", "hh_episodes", 1, 0).random(5)
    assert not np.allclose(a, b)
    with pytest.raises(ValueError):
        C.stream("test", "hh_episodes", 1, 0)
    src = (ROOT / "scripts" / "revision_f2b_common.py").read_text(encoding="utf-8")
    assert 'f"revision.f2b.{phase}/' in src
    for f in ("revision_f2_common.py", "revision_f2_score.py", "revision_f2_dev.py"):
        assert "revision.f2b" not in (ROOT / "scripts" / f).read_text(encoding="utf-8")


def test_spikes_add_exactly_the_burst():
    rng = np.random.default_rng(2)
    hh = pd.DataFrame(rng.uniform(1, 5, (6, len(DAYS))), index=list("uvwxyz"), columns=DAYS)
    hh.iloc[0, 3] = np.nan
    idx = pd.Series(list("aaabbb"), index=list("uvwxyz"))
    out, add = C.spikes(hh, idx, DTS, 2.0, 5.0, np.random.default_rng(0))
    assert int((add.to_numpy() > 0).sum()) == int(round(0.05 * len(DAYS) * 2))
    for j, dt in enumerate(DTS):
        rows = idx.index[idx == dt]
        diff = hh.loc[rows].sum(axis=0, skipna=True) - out.loc[rows].sum(axis=0, skipna=True)
        assert np.allclose(diff.to_numpy(), add[dt].to_numpy())
    assert out.isna().equals(hh.isna())


def test_energy_families():
    fam = C.energy_families()
    assert fam[:4] == ("h1", "h2", "h3", "h4")
    assert set(fam[4:]) == {"N1", "N2", "N3", "N4", "N5"}


def test_score_design_keeps_round1_criteria():
    S = _script("revision_f2b_score")
    r1 = json.loads((ROOT / "results" / "revision" / "f2" / "preregistration.json").read_text(encoding="utf-8"))
    d = S.design()
    prim = {k: v for k, v in d["criteria"]["primary"].items() if k != "rule"}
    assert prim == r1["criteria"]
    assert d["core_levels"] == r1["core_levels"]
    assert json.loads(json.dumps(d["scenarios"])) == r1["scenarios"]
    assert json.loads(json.dumps(d["g11_sweeps"])) == r1["g11_sweeps"]
    assert d["seeds"]["sealed_per_level"] == r1["seeds"]["sealed_per_level"]
    js = S.jobs("sealed")
    n_r1 = sum(len(s["levels"]) for s in r1["scenarios"].values()) * 10 + sum(
        len(s["levels"]) * s.get("seeds", 1) for s in r1["g11_sweeps"].values())
    assert sum(1 for j in js if not j[0].startswith("g11b_")) == n_r1 == 422


@pytest.mark.skipif(not (ROOT / "results" / "year_2024_v2" / "household_daily_labels.parquet").exists(),
                    reason="v2 year not present")
def test_truth_equals_frozen_truth_on_v2():
    from src.analytics import evaluate as V
    a = C.theft_truth(ROOT / "results" / "year_2024_v2")
    b = V.theft_truth(ROOT / "results" / "year_2024_v2")
    for k in ("feeder_theft", "dt_theft", "feeder_offline"):
        assert np.allclose(a[k].to_numpy(), b[k].to_numpy())
