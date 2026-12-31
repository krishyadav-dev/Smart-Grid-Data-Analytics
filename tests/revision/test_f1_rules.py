"""F1 + F6 (paper revision fix package f1): rules R2x, R4-R7, F6 zone / type sets, switch-onto-fault set."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import fault_engine as E
from src.revision import f1_rules as F1

ROOT = Path(__file__).resolve().parents[2]
YEAR_V2 = ROOT / "results" / "year_2024_v2"
needs_v2 = pytest.mark.skipif(not (YEAR_V2 / "state.parquet").exists(), reason="dataset v2 cache not present")
T0 = 1_700_000_000_000
PARAMS = E.Params(2.0, 1, 0.1, 1.75)
RELAY = E.Relay(261.9, 65.5, 0.1, 0.1, 0.06, 0.14, 0.02)
HEAD, DT = "m10", "m13"


def _burst(mid, role, v, i, t0=T0):
    vref = 6350.85 if role == "feeder_head" else 249.99
    return E.Burst(mid, role, t0, np.asarray(v, float), np.asarray(i, float), vref)


def _const(n, x):
    return np.tile(np.asarray(x, float), (n, 1))


def _doc(b: E.Burst, event_id=1):
    ts = pd.Timestamp(b.t0_ms, unit="ms", tz="UTC").tz_convert("Asia/Kolkata").isoformat()
    return {"meter_id": b.meter_id, "event_id": event_id, "t_start": ts, "n_samples": len(b.v),
            "samples": {"voltage_v": {p: b.v[:, j].tolist() for j, p in enumerate("abc")},
                        "current_a": {p: b.i[:, j].tolist() for j, p in enumerate("abc")}}}


def test_persistent_bridges_short_gaps_and_drops_short_runs():
    m = np.array([0, 1, 0, 1, 1, 0, 0, 0, 1, 1, 1, 0], bool)
    assert (F1.persistent(m, 1) == m).all()
    p2 = F1.persistent(m, 2)
    assert not p2[1:3].any() and p2[3:5].all() and not p2[5:8].any() and p2[8:11].all()
    # a started run bridges a gap shorter than m and continues with a short run
    p2b = F1.persistent(np.array([1, 1, 0, 1, 0, 0, 1], bool), 2)
    assert p2b.tolist() == [True, True, True, True, False, False, False]
    p3 = F1.persistent(np.array([1, 0, 0, 0, 1, 1, 0], bool), 3)
    assert not p3.any()


def test_persistent_sparse_hits_do_not_merge_into_a_run():
    m = np.zeros(150, bool)
    m[::2] = True                       # a hit every other sample: never two consecutive
    assert not F1.persistent(m, 2).any() and not F1.persistent(m, 3).any()
    m[40:43] = True                     # one real 3-sample run, then the sparse hits continue it
    p = F1.persistent(m, 3)
    assert p[40:149].all() and not p[:40].any() and not p[149]


def test_m1_rules_off_reproduces_the_engine_analysis():
    cfg = F1.RuleConfig.frozen_equivalent()
    v = np.vstack([_const(50, [6350] * 3), _const(30, [5000, 6300, 6300]), _const(70, [6350] * 3)])
    i = np.vstack([_const(50, [100] * 3), _const(30, [900, 100, 100]), _const(70, [0] * 3)])
    for b in (_burst(HEAD, "feeder_head", v, i), _burst(DT, "dt", v * 250 / 6350, _const(150, [80] * 3))):
        x = F1.prepare(b, PARAMS, cfg)
        a = F1.finish(x, PARAMS, cfg)
        r = E.analyse(b, PARAMS.rho_star)
        for f in ("detected", "by", "onset_k", "last_k", "oc_phases", "dip_phases", "dip_pp", "kind"):
            assert getattr(a, f) == getattr(r, f), f
        assert np.allclose(a.i_fault_max, r.i_fault_max) and np.allclose(a.u_min_fault, r.u_min_fault)


def test_r4_drops_a_single_sample_swell_and_spike():
    v = _const(150, [6350] * 3)
    v[60] = 1.15 * 6350
    i = _const(150, [100] * 3)
    i[60] = 600
    b = _burst(HEAD, "feeder_head", v, i)
    a1 = F1.finish(F1.prepare(b, PARAMS, F1.RuleConfig(m=1, r5=False)), PARAMS, F1.RuleConfig(m=1))
    assert set(a1.by) == {"swell", "current_rise"}
    cfg2 = F1.RuleConfig(m=2, r5=False)
    assert not F1.finish(F1.prepare(b, PARAMS, cfg2), PARAMS, cfg2).detected


def _head_with(exc, i_pre=100.0, n_pre=50, n_post=100, breaker=False):
    i = np.concatenate([np.full(n_pre, i_pre), i_pre + np.asarray(exc, float),
                        np.zeros(n_post) if breaker else np.full(n_post, i_pre)])
    return _burst(HEAD, "feeder_head", _const(len(i), [6350] * 3), np.tile(i[:, None], (1, 3)))


CFG5 = F1.RuleConfig(m=2, T_ms=50, q=0.7, dI_star_a=261.9 / 6)


def _rise_runs(b, cfg=CFG5):
    x = F1.prepare(b, PARAMS, cfg)
    return [F1.decay_transient(b, r, cfg) for r in F1.runs(x.rise)]


def test_r5_inrush_decay_is_a_transient():
    t = (np.arange(60) + 1) * 0.01
    assert _rise_runs(_head_with(700 * np.exp(-(t - 0.01) / 0.1))) == [True]


def test_r5_flat_fault_and_breaker_trip_and_fuse_like_step_are_not_transients():
    assert _rise_runs(_head_with(np.full(40, 800.0), breaker=True)) == [False]      # fault cleared by the breaker
    assert _rise_runs(_head_with(np.full(40, 800.0))) == [False]                    # flat until it ends, no decay seen
    assert _rise_runs(_head_with(np.full(3, 800.0))) == [False]                     # short step, no decay window


def test_r5_switch_onto_fault_plateau_is_not_a_transient():
    t = (np.arange(60) + 1) * 0.01
    sof = 300.0 + 900 * np.exp(-(t - 0.01) / 0.1)
    assert _rise_runs(_head_with(sof, breaker=True)) == [False]
    assert _rise_runs(_head_with(sof)) == [False]                                   # plateau stops the decay


def test_r5_long_tau_breaks_the_rule():
    t = (np.arange(400) + 1) * 0.01
    assert _rise_runs(_head_with(700 * np.exp(-(t - 0.01) / 1.0))) == [False]      # G11: tau 1 s, q 0.7 per 50 ms


def test_r7_load_aware_criterion_needs_a_live_pre_window():
    b = _head_with(np.full(40, 90.0), i_pre=100.0, breaker=True)                     # rho 1.9 < 2, dI 90 A
    assert not F1.prepare(b, PARAMS, F1.RuleConfig(m=2)).rise.any()
    x = F1.prepare(b, PARAMS, CFG5)
    assert x.rise.any()
    a = F1.finish(x, PARAMS, CFG5)
    assert a.oc_phases == "abc" and "current_rise" in a.by
    dead = _head_with(np.full(40, 500.0), i_pre=0.0, breaker=True)
    assert not F1.prepare(dead, PARAMS, CFG5).rise.any()


def test_r2x_keeps_a_dead_pre_burst_that_is_tripped_again():
    vdead, vlive = _const(50, [0] * 3), _const(40, [150] * 3)
    trip = np.vstack([vdead, vlive, _const(100, [0] * 3)])
    stay = np.vstack([vdead, _const(140, [250] * 3)])
    i = _const(190, [50] * 3)
    cfg = F1.RuleConfig(m=2)
    assert not F1.prepare(_burst(DT, "dt", trip, i), PARAMS, cfg).restoration
    assert F1.prepare(_burst(DT, "dt", stay, i), PARAMS, cfg).restoration
    assert F1.prepare(_burst(DT, "dt", trip, i), PARAMS, F1.RuleConfig(m=2, r2x=False)).restoration


def test_r6_single_dt_motor_dip_is_an_lv_event_but_not_with_a_head_rise():
    v = np.vstack([_const(50, [250] * 3), _const(300, [215] * 3), _const(100, [248] * 3)])
    i = np.vstack([_const(50, [100] * 3), _const(300, [700] * 3), _const(100, [130] * 3)])
    dt = _burst(DT, "dt", v, i)
    head_quiet = _burst(HEAD, "feeder_head", _const(450, [6350] * 3), _const(450, [100] * 3))
    cfg = F1.RuleConfig(m=2, dI_star_a=261.9 / 6)
    r = F1.run_batch([_doc(dt), _doc(head_quiet)], PARAMS, RELAY, cfg, dt_meter_ids=[DT])
    assert len(r.lv_events) == 1 and not r.faults
    ih = np.vstack([_const(50, [100] * 3), _const(300, [400] * 3), _const(100, [0] * 3)])
    head_rise = _burst(HEAD, "feeder_head", _const(450, [6350] * 3), ih)
    r2 = F1.run_batch([_doc(dt), _doc(head_rise)], PARAMS, RELAY, cfg, dt_meter_ids=[DT])
    assert len(r2.faults) == 1 and not r2.lv_events


def test_type_ambiguity_near_the_balance_tolerance():
    h = E.analyse(_burst(HEAD, "feeder_head", _const(150, [6350] * 3),
                         np.vstack([_const(50, [100] * 3), _const(100, [1000, 905, 100])])), 2.0)
    assert h.oc_phases == "ab"
    assert F1.type_answer(h, PARAMS, F1.RuleConfig())["types"] == ("LL",)
    assert F1.type_answer(h, PARAMS, F1.RuleConfig(b_type=0.02))["types"] == ("LL", "LLG")


@needs_v2
def test_zone_separations_scale_with_line_length():
    from src.revision import e6_perturb as P
    s = {vid: F1.zone_eps(P.build_variant_network(P.VARIANTS[vid]), 0.5) for vid in ("base", "lines_x0.5", "lines_x2")}
    assert s["base"]["s_min_bus"] == "675"
    assert s["lines_x0.5"]["eps"] < s["base"]["eps"] < s["lines_x2"]["eps"]
    assert "692" not in s["base"]["separations"] or s["base"]["separations"]["692"] > 0


@needs_v2
def test_sotf_windows_trip_and_keep_the_record_shape():
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source.feeder_model import build_network
    from src.revision import e6_perturb as P
    from src.revision import f1_sets as FS
    net = build_network("B")
    ev = FS.draw_sotf(net, [], 1, config.rng("revision.f1.test.sotf"), 99001)
    cache = F.steps_from_cache(net, pd.to_datetime(ev.step), cache=YEAR_V2)
    bursts, table = FS.build_sotf(ev, net, cache, P.frozen_relay())
    assert list(table.stype) == list(FS.SOTF_TYPES) and table.cleared.all()
    for b in bursts:
        n = len(b["v"])
        assert n == int(table.set_index("event_id").n_samples[b["event_id"]])
        if b["load_id"] == "feeder_head_650":
            assert (b["i"][-F.N_POST:] == 0).all()
        else:
            assert (b["v"][-F.N_POST:] == 0).all()
    line = [b for b in bursts if b["event_id"] == int(table.event_id[table.stype == "SOF_LINE"].iloc[0])]
    assert all((b["v"][: F.N_PRE] == 0).all() for b in line if b["load_id"] != "feeder_head_650")
