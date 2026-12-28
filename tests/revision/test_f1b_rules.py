"""F1b (round 2 of package f1): R4a noise-adaptive persistence, R8, type source T1, R5c continuity, R9, new cases."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import fault_engine as E
from src.revision import f1_rules as F1
from src.revision import f1b_rules as B

ROOT = Path(__file__).resolve().parents[2]
YEAR_V2 = ROOT / "results" / "year_2024_v2"
DEV_NOISE = ROOT / "results" / "revision" / "f1" / "dev" / "noise"
needs_v2 = pytest.mark.skipif(not (YEAR_V2 / "state.parquet").exists(), reason="dataset v2 cache not present")
needs_dev = pytest.mark.skipif(not (DEV_NOISE / "noise_5_s0.jsonl.gz").exists(), reason="round-1 dev noise not present")
T0 = 1_700_000_000_000
PARAMS = E.Params(2.0, 1, 0.1, 1.75)
RELAY = E.Relay(261.9, 65.5, 0.1, 0.1, 0.06, 0.14, 0.02)
BASE = F1.RuleConfig(m=2, r2x=True, r5=True, T_ms=20, q=0.95, dI_star_a=43.66, r6=True, eps=0.0276,
                     b_zone_pp=1.745, b_type=0.0061)
HEAD, DT = "m10", "m13"


def _burst(mid, role, v, i, t0=T0):
    vref = 6350.85 if role == "feeder_head" else 249.99
    return E.Burst(mid, role, t0, np.asarray(v, float), np.asarray(i, float), vref)


def _const(n, x):
    return np.tile(np.asarray(x, float), (n, 1))


def test_rel_noise_recovers_gaussian_sigma():
    rng = np.random.default_rng(0)
    x = 250.0 * (1.0 + 0.05 * rng.standard_normal((50, 3)))
    assert abs(B.rel_noise(x) - 0.05) < 0.015
    assert B.rel_noise(_const(50, [250, 250, 250])) == 0.0
    assert math.isnan(B.rel_noise(np.zeros((50, 3))))


def test_m_for_smallest_m_meeting_alpha():
    assert B.m_for(0.0, 150, 2, 8, 1e-3) == 2
    assert B.m_for(0.1, 150, 2, 8, 1e-3) == 6          # 150 * 0.1^6 = 1.5e-4 <= 1e-3 < 150 * 0.1^5
    assert B.m_for(0.9, 150, 2, 8, 1e-3) == 8          # capped


def test_burst_m_adaptive_clean_is_m_min_and_noisy_is_larger():
    cfg = B.F1bConfig(base=BASE, m_mode="adaptive")
    clean = _burst(DT, "dt", _const(150, [240, 240, 240]), _const(150, [100, 100, 100]))
    assert B.burst_m(clean, PARAMS, cfg)["v"] == 2
    rng = np.random.default_rng(1)
    noisy = _burst(DT, "dt", 240 * (1 + 0.05 * rng.standard_normal((150, 3))), _const(150, [100, 100, 100]))
    assert B.burst_m(noisy, PARAMS, cfg)["v"] >= 4
    assert B.burst_m(noisy, PARAMS, B.F1bConfig(base=BASE))["v"] == 2          # fixed mode: round 1


def test_pretrigger_rule_drops_runs_that_end_before_the_trigger():
    m = np.zeros(150, bool)
    m[10:13] = True                     # ends before sample 50
    m[45:60] = True                     # crosses the trigger
    out = B._drop_pretrigger(m)
    assert not out[10:13].any() and out[45:60].all()


def _inrush_head(n_pre=50, n=80, tau=0.1, i0=100.0, i_peak=1200.0, n_post=60, cut=None, drop_to=None):
    t = (np.arange(n) + 1) * 0.01
    exc = i_peak * np.exp(-(t - 0.01) / tau)
    if cut is not None:
        exc[cut:] = (drop_to if drop_to is not None else 0.0)
    i = np.r_[np.full(n_pre, i0), i0 + exc, np.full(n_post, i0)]
    return _burst(HEAD, "feeder_head", _const(len(i), [6300, 6300, 6300]), np.c_[i, i, i])


def test_abrupt_drop_separates_inrush_from_a_fuse_or_arc_end():
    b = _inrush_head()
    run = F1.runs(F1.persistent(F1._rise_phase(b, PARAMS, BASE).any(axis=1), 2))[0]
    assert not B.abrupt_drop(b, run, 2, 0.5)                  # smooth exponential decay through the threshold
    b2 = _inrush_head(cut=12)                                 # current back to load after 120 ms
    run2 = F1.runs(F1.persistent(F1._rise_phase(b2, PARAMS, BASE).any(axis=1), 2))[0]
    assert B.abrupt_drop(b2, run2, 2, 0.5)


def test_r5c_keeps_an_abruptly_ending_decaying_rise_that_round1_removes():
    b = _inrush_head(cut=12)
    run = F1.runs(F1.persistent(F1._rise_phase(b, PARAMS, BASE).any(axis=1), 2))[0]
    assert F1.decay_transient(b, run, BASE)                   # round 1 calls it a transient
    assert not B.is_transient(b, run, B.F1bConfig(base=BASE, r5_abrupt=0.5), 2)
    assert B.is_transient(b, run, B.F1bConfig(base=BASE), 2)  # R5c off: round 1


def test_r5_slow_path_recognises_a_slow_inrush():
    b = _inrush_head(n=300, tau=1.0, i_peak=600.0)
    run = F1.runs(F1.persistent(F1._rise_phase(b, PARAMS, BASE).any(axis=1), 2))[0]
    assert not F1.decay_transient(b, run, BASE)               # round 1: tau_break 0.39 s
    q = round(math.exp(-0.1 / 1.5), 4)
    assert B.is_transient(b, run, B.F1bConfig(base=BASE, r5_slow=(100, q)), 2)


def _doc(b: E.Burst, event_id=1):
    ts = pd.Timestamp(b.t0_ms, unit="ms", tz="UTC").tz_convert("Asia/Kolkata").isoformat()
    return {"meter_id": b.meter_id, "event_id": event_id, "t_start": ts, "n_samples": len(b.v),
            "samples": {"voltage_v": {p: b.v[:, j].tolist() for j, p in enumerate("abc")},
                        "current_a": {p: b.i[:, j].tolist() for j, p in enumerate("abc")}}}


def test_r9_removes_a_capacitive_rise_with_rising_voltage_but_not_a_fault_dip():
    n = 150
    i = np.r_[np.full(50, 100.0), np.full(2, 900.0), np.full(98, 100.0)]
    v_head = np.r_[np.full(50, 6300.0), np.full(2, 6600.0), np.full(98, 6320.0)]
    head = _burst(HEAD, "feeder_head", np.c_[v_head, v_head, v_head], np.c_[i, i, i])
    v_dt = np.r_[np.full(50, 240.0), np.full(2, 252.0), np.full(98, 241.0)]
    dt = _burst(DT, "dt", np.c_[v_dt, v_dt, v_dt], _const(n, [80, 80, 80]))
    cfg = B.F1bConfig(base=replace(BASE, r5=False), cap_dv_pp=1.0)
    res = B.run_batch([_doc(head), _doc(dt)], PARAMS, RELAY, cfg, dt_meter_ids=[DT])
    assert not res.faults and len(res.transients) == 1
    v_dt2 = np.r_[np.full(50, 240.0), np.full(2, 228.0), np.full(98, 240.0)]       # 5 pp drop: a fault
    dt2 = _burst(DT, "dt", np.c_[v_dt2, v_dt2, v_dt2], _const(n, [80, 80, 80]))
    res2 = B.run_batch([_doc(head), _doc(dt2)], PARAMS, RELAY, cfg, dt_meter_ids=[DT])
    assert res2.faults and not res2.transients


@needs_dev
def test_round1_options_reproduce_the_round1_rule_set_exactly():
    from src.analytics import evaluate as V
    docs = V.read_docs(DEV_NOISE / "noise_5_s0.jsonl.gz")[:700]
    a = F1.run_batch(docs, PARAMS, RELAY, BASE)
    b = B.run_batch(docs, PARAMS, RELAY, B.F1bConfig.round1(BASE))
    assert len(a.faults) == len(b.faults) and len(a.pq_events) == len(b.pq_events)
    for x, y in zip(a.faults, b.faults):
        assert (x.onset_ms, x.ftype, x.zone, x.meters, x.f6["zones"]) == (y.onset_ms, y.ftype, y.zone, y.meters, y.f6["zones"])


@needs_dev
def test_type_source_frozen_uses_the_engine_fault_quantities():
    from src.analytics import evaluate as V
    docs = V.read_docs(DEV_NOISE / "noise_5_s0.jsonl.gz")[:700]
    res = B.run_batch(docs, PARAMS, RELAY, B.F1bConfig(base=BASE, m_mode="adaptive", type_source="frozen"))
    for ev in res.faults:
        h = next((a for a in ev.members if a.role == "feeder_head"), None)
        if h is None or not h.oc_phases:
            continue
        raw = E.analyse(E.burst_from_doc(next(d for d in docs if d["meter_id"] == h.meter_id
                                              and E._ms(d["t_start"]) == h.t0_ms)), PARAMS.rho_star)
        assert np.allclose(h.i_fault_max, raw.i_fault_max)


@needs_v2
def test_newcase_generator_builds_every_subtype_with_ends_without_breaker():
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source.feeder_model import build_network
    from src.revision import e6_perturb as P
    from src.revision import f1b_sets as NS
    net = build_network("B")
    ev = NS.draw_newcases(net, [], 1, config.rng("revision.f1b.test.newcase"), 999001)
    cache = F.steps_from_cache(net, pd.to_datetime(ev.step), cache=YEAR_V2)
    bursts, table = NS.build_newcases(ev, net, cache, P.frozen_relay())
    assert sorted(table.stype) == sorted(NS.NEW_TYPES)
    assert (table.t_dev_s <= NS.RELAY_SHARE * table.t_relay_s + 0.01).all()
    heads = {b["event_id"]: b["i"] for b in bursts if b["load_id"] == "feeder_head_650"}
    for r in table.itertuples():
        i = heads[r.event_id].max(axis=1)
        assert (i > 0).all()                                   # the feeder breaker never opens
        assert i[-1] < 0.5 * i[F.N_PRE]                        # the fault current has ended by the record end
        if r.stype == "ARC_SELF":
            assert r.i_head_fault_last_a < r.i_head_fault_first_a      # the arc current decays
    dts = {b["load_id"]: b for b in bursts if b["event_id"] == int(table.event_id[table.stype == "FUSE_DT"].iloc[0])}
    fuse_dt = table[table.stype == "FUSE_DT"].iloc[0]["dt"]
    assert (dts[fuse_dt]["v"][-5:] == 0).all()                 # the fused DT is dead after the fault


@needs_dev
def test_noise_scaled_type_ambiguity_widens_only_above_the_reference_noise():
    from src.analytics import evaluate as V
    docs = V.read_docs(DEV_NOISE / "noise_5_s0.jsonl.gz")[:1400]
    c0 = B.F1bConfig(base=BASE, m_mode="adaptive", type_source="frozen")
    c1 = replace(c0, b_type_mode="scaled")
    a, b = B.run_batch(docs, PARAMS, RELAY, c0), B.run_batch(docs, PARAMS, RELAY, c1)
    assert [e.ftype for e in a.faults] == [e.ftype for e in b.faults]          # single answers unchanged
    amb = lambda r: sum(len(e.f6["types"]) > 1 for e in r.faults)  # noqa: E731
    assert amb(b) >= amb(a)
    clean = V.read_docs(DEV_NOISE / "clean.jsonl.gz")[:1400]
    x, y = B.run_batch(clean, PARAMS, RELAY, c0), B.run_batch(clean, PARAMS, RELAY, c1)
    assert [e.f6["types"] for e in x.faults] == [e.f6["types"] for e in y.faults]
