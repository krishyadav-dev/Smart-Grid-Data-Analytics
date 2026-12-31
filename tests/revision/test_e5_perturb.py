"""E5 (paper revision): the pure perturbation functions and the frozen design."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _script("revision_e5_common")


class _Rec:
    def __init__(self, event_id, v, i):
        self.event_id = event_id
        self.t_start = pd.Timestamp("2024-03-01 10:00:00")
        self.voltage_v = v
        self.current_a = i


def _items(n_events=3, meters=("head", "dt1", "dt2", "dt3")):
    out = []
    for e in range(n_events):
        for m in meters:
            v = np.full((150, 3), 240.0)
            i = np.full((150, 3), 100.0)
            i[120:] = 0.0
            out.append({"trigger": pd.Timestamp("2024-03-01 10:00"), "load_id": m, "rec": _Rec(e + 1, v, i)})
    return out


def test_noise_is_relative_seeded_and_leaves_inputs_alone():
    items = _items()
    a = C.add_noise(items, 1.0, np.random.default_rng(1))
    b = C.add_noise(items, 1.0, np.random.default_rng(1))
    assert np.array_equal(a[0]["rec"].voltage_v, b[0]["rec"].voltage_v)
    assert np.all(items[0]["rec"].voltage_v == 240.0)                       # input untouched
    rel = np.concatenate([x["rec"].voltage_v.ravel() / 240.0 - 1 for x in a])
    assert 0.008 < rel.std() < 0.012
    assert np.all(a[0]["rec"].current_a[120:] == 0.0)                       # zero stays zero


def test_gains_within_half_width_and_constant_per_meter():
    g = C.draw_gains(["head", "dt1"], 0.5, np.random.default_rng(2))
    for gv, gi in g.values():
        assert np.all(np.abs(gv - 1) <= 0.005) and np.all(np.abs(gi - 1) <= 0.005)
    out = C.apply_gains(_items(), g)
    r0 = [x for x in out if x["load_id"] == "dt1"]
    assert np.allclose(r0[0]["rec"].voltage_v, r0[1]["rec"].voltage_v)    # same meter, other event
    i = r0[0]["rec"].current_a
    assert np.allclose(i[:50].mean(axis=0) / 100.0, g["dt1"][1])


def test_jitter_integer_ms_within_bound():
    out = C.add_jitter(_items(5), 50, np.random.default_rng(3))
    d = [x["jitter_ms"] for x in out]
    assert min(d) >= -50 and max(d) <= 50 and len(set(d)) > 3
    t0 = pd.Timestamp("2024-03-01 10:00:00")
    assert all((x["rec"].t_start - t0) == pd.Timedelta(milliseconds=x["jitter_ms"]) for x in out)


def test_drop_dt_and_head():
    items = _items(4)
    out = C.drop_dt(items, 2, ["dt1", "dt2", "dt3"], np.random.default_rng(4))
    per_ev = pd.Series([x["rec"].event_id for x in out]).value_counts()
    assert (per_ev == 2).all()                                              # head + one DT left
    assert all(any(x["load_id"] == "head" and x["rec"].event_id == e for x in out) for e in per_ev.index)
    assert not any(x["load_id"] == "head" for x in C.drop_head(items, "head"))


def test_perturb_is_deterministic_per_seed_and_level():
    kw = dict(head_id="head", dt_ids=["dt1", "dt2", "dt3"], physical_ids=["head", "dt1", "dt2", "dt3"])
    a = C.perturb(_items(), "combined", 1, 0, 2, **kw)
    b = C.perturb(_items(), "combined", 1, 0, 2, **kw)
    c = C.perturb(_items(), "combined", 1, 0, 3, **kw)
    assert np.array_equal(a[5]["rec"].current_a, b[5]["rec"].current_a)
    assert not np.array_equal(a[5]["rec"].current_a, c[5]["rec"].current_a)


def test_drift_factors_start_at_one_and_end_at_g1_over_g0():
    idx = pd.date_range("2024-01-01", "2024-12-31 23:45", freq="15min")
    g0 = {"m": 1.004, "n": 0.997}
    f, g1 = C.drift_factors(idx, ["m", "n"], g0, 0.5, np.random.default_rng(5))
    assert np.allclose(f.iloc[0], 1.0)
    assert np.isclose(f["m"].iloc[-1], g1["m"] / g0["m"])
    gain = f * pd.Series(g0)
    assert (gain.sub(1).abs() <= 0.005 + 1e-12).all().all()               # inside class all year


def test_missing_days_count_and_skip_and_scale():
    days = pd.date_range("2024-01-01", periods=366, freq="D")
    miss = C.missing_dt_days(days, [f"d{k}" for k in range(13)], 10.0, np.random.default_rng(6))
    assert int(miss.to_numpy().sum()) == round(0.1 * 366 * 13)
    ntl = pd.DataFrame(1.0, index=days, columns=miss.columns)
    total, per = C.skip_and_scale(ntl, miss)
    assert np.isclose(total, 366 * 13) and all(np.isclose(v, 366) for v in per.values())


def test_design_runs_and_preregistration_file():
    F = _script("revision_e5_faults")
    runs = F.planned_runs()
    assert len(runs) == 1 + 6 * 5 + 5 * 5 + 4 * 5 + 3 * 5 + 1 + 5
    assert all("_v2" in p.as_posix() for p in (F.RECORDS, F.LABELS, F.PARAMS))
    p = ROOT / "results" / "revision" / "e5" / "preregistration.json"
    if not p.exists():
        pytest.skip("pre-registration not written yet")
    assert json.loads(p.read_text(encoding="utf-8")) == json.loads(json.dumps(C.DESIGN))
