"""E1 (paper revision): switching model, rules R1-R3 and the drawn set (dataset v2 inputs only)."""

from __future__ import annotations

import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import fault_engine as E
from src.revision import fault_rules as R

ROOT = Path(__file__).resolve().parents[2]
YEAR_V2 = ROOT / "results" / "year_2024_v2"
FAULT_EVENTS_V2 = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
PARAMS_V2 = ROOT / "config" / "layer3_params_v2.yaml"
needs_v2 = pytest.mark.skipif(not (YEAR_V2 / "state.parquet").exists() or not FAULT_EVENTS_V2.exists(),
                              reason="dataset v2 cache not present")
T0 = 1_700_000_000_000
PARAMS = E.Params(2.0, 1, 0.1, 1.75)


def _burst(mid, role, v, i, t0=T0, vref=None):
    vref = vref or (6350.85 if role == "feeder_head" else 249.99)
    return E.Burst(mid, role, t0, np.asarray(v, float), np.asarray(i, float), vref)


def _const(n, x):
    return np.tile(np.asarray(x, float), (n, 1))


# ---------------------------------------------------------------- rules on synthetic bursts

def test_params_v2_is_frozen_value():
    assert E.load_params(PARAMS_V2).rho_star == 2.0          # not v1's 1.7 (plan G1)


def test_r1_drops_dt_current_rise_keeps_head():
    v = _const(150, [250.0] * 3)
    i = np.vstack([_const(50, [100.0] * 3), _const(100, [300.0] * 3)])
    dt = _burst("m13", "dt", v, i)
    a = E.analyse(dt, 2.0)
    assert a.detected and a.by == ("current_rise",)
    assert not R._r1(dt, a).detected
    head = _burst("m10", "feeder_head", _const(150, [6350.0] * 3), i)
    ah = E.analyse(head, 2.0)
    assert R._r1(head, ah) is ah and ah.detected


def test_r1_keeps_dt_dip_with_engine_onsets():
    v = np.vstack([_const(50, [250.0] * 3), _const(30, [200.0] * 3), _const(70, [250.0] * 3)])
    i = np.vstack([_const(50, [100.0] * 3), _const(100, [300.0] * 3)])
    b = _burst("m13", "dt", v, i)
    a = E.analyse(b, 2.0)
    r = R._r1(b, a)
    assert r.by == ("is17036",) and r.onset_k == 50 and r.last_k == 79


def test_r2_dead_pre_window_is_restoration():
    v = np.vstack([_const(50, [0.0] * 3), _const(100, [250.0] * 3)])
    i = np.vstack([_const(50, [0.0] * 3), _const(100, [100.0] * 3)])
    b = _burst("m13", "dt", v, i)
    assert R.dead_pre(b)
    assert E.analyse(b, 2.0).detected                      # the frozen engine alarms (interruption)
    live = _burst("m13", "dt", _const(150, [250.0] * 3), _const(150, [100.0] * 3))
    assert not R.dead_pre(live)


def _doc(b: E.Burst, event_id=1):
    ts = pd.Timestamp(b.t0_ms, unit="ms", tz="UTC").tz_convert("Asia/Kolkata").isoformat()
    n = len(b.v)
    return {"meter_id": b.meter_id, "event_id": event_id, "t_start": ts, "n_samples": n,
            "samples": {"voltage_v": {p: b.v[:, j].tolist() for j, p in enumerate("abc")},
                        "current_a": {p: b.i[:, j].tolist() for j, p in enumerate("abc")}}}


RELAY = E.Relay(261.9, 65.5, 0.1, 0.1, 0.06, 0.14, 0.02)


def test_rules_on_documents_r2_r3():
    dead = _burst("m13", "dt", np.vstack([_const(50, [0.0] * 3), _const(100, [250.0] * 3)]),
                  np.vstack([_const(50, [0.0] * 3), _const(100, [100.0] * 3)]))
    swell = _burst("m10", "feeder_head", np.vstack([_const(50, [6350.0] * 3), _const(10, [7200.0] * 3),
                                                    _const(90, [6350.0] * 3)]), _const(150, [100.0] * 3),
                   t0=T0 + 10_000_000)
    docs = [_doc(dead), _doc(swell)]
    ev0, _ = E.run_batch(docs, PARAMS, RELAY)
    assert len(ev0) == 2                                     # frozen engine: two events
    rr = R.run_batch_rules(docs, PARAMS, RELAY)
    assert rr.faults == [] and len(rr.pq_events) == 1 and len(rr.restorations) == 1
    rr2 = R.run_batch_rules(docs, PARAMS, RELAY, r2_event_level=True)
    assert rr2.faults == [] and len(rr2.pq_events) == 1 and len(rr2.restorations) == 1


def test_r3_keeps_head_overcurrent_swell():
    v = np.vstack([_const(50, [6350.0] * 3), _const(10, [7200.0] * 3), _const(90, [6350.0] * 3)])
    i = np.vstack([_const(50, [100.0] * 3), _const(10, [400.0] * 3), _const(90, [100.0] * 3)])
    rr = R.run_batch_rules([_doc(_burst("m10", "feeder_head", v, i))], PARAMS, RELAY)
    assert len(rr.faults) == 1 and rr.pq_events == []


# ---------------------------------------------------------------- switching model on the v2 network

@pytest.fixture(scope="module")
def net_state():
    warnings.simplefilter("ignore")
    from src.data_source import faults as F
    from src.data_source.feeder_model import build_network
    net = build_network("B")
    step = pd.Timestamp("2024-06-17 21:45")
    c = F.steps_from_cache(net, [step], cache=YEAR_V2)
    return net, c[step]


@needs_v2
def test_dt_currents_and_superposition_match_power_flow(net_state):
    from src.data_source import faults as F
    from src.revision import switching as S
    net, (p, q, tap) = net_state
    st = S.solve_state(net, p, q, tap)
    ref = net.res_trafo_3ph[["i_a_lv_ka", "i_b_lv_ka", "i_c_lv_ka"]].to_numpy(float)[1:] * 1e3
    assert np.allclose(np.abs(st.i_dt), ref, rtol=1e-6)
    j = 3
    lv = st.lv[j]
    vb = S._vb(st.sn, lv)
    d_i = np.conj(np.array([50e3 + 30e3j] * 3) / ((F.A @ st.v012[:, lv]) * vb))
    v_sup = np.abs(F.A @ (st.v012 + S.response(st, lv, d_i))[:, lv]) * vb
    p2, q2 = p.copy(), q.copy()
    p2[j] += 50
    q2[j] += 30
    st2 = S.solve_state(net, p2, q2, tap)
    v_pf = np.abs(F.A @ st2.v012[:, lv]) * vb
    assert np.max(np.abs(v_sup - v_pf)) < 2.5                 # V on 250 V (constant-current vs constant-PQ)
    S.solve_state(net, p, q, tap)


def _ev(**kw):
    base = {"event_id": 1001, "stype": "", "sub": "", "dt": "dt_646_1", "cap": "", "op": "", "severity": np.nan,
            "k01": np.nan, "tau_s": np.nan, "kw": np.nan, "starter": "", "k_start": np.nan, "pf_start": np.nan,
            "t_run_s": np.nan, "overshoot_o": np.nan, "k_cap": np.nan, "m": np.nan, "tap_dir": 0, "share": np.nan}
    base.update(kw)
    from src.revision import switching as S
    base["n_samples"] = S.n_samples(base)
    return base


@needs_v2
def test_windows_physics_directions(net_state):
    from src.revision import switching as S
    net, c = net_state
    # S4: dead DTs before, loaded DT voltage below the no-load head voltage ratio; head 0 A before
    b = S.build_window(net, c, _ev(stype="S4_cold_load", sub="cold_load", m=2.0))
    v, i, vb = b["dt_646_1"]
    assert (v[:50] == 0).all() and (i[:50] == 0).all() and (v[50:] > 0).all()
    vh, ih, _ = b[S.HEAD_ID]
    assert (ih[:50] == 0).all() and vh[60].min() < vh[10].min()
    # S2: motor start raises the DT current and lowers its voltage, then running current
    b = S.build_window(net, c, _ev(stype="S2_motor", sub="DOL", kw=45.0, starter="DOL", k_start=6.0,
                                   pf_start=0.3, t_run_s=3.0))
    v, i, _ = b["dt_646_1"]
    assert len(v) == 50 + 300 + 100
    assert i[100].min() > i[10].max() and v[100].max() < v[10].min()
    assert i[10].max() < i[400].min() < i[100].min()
    # S1: energised DT dead before; inrush decays; head current back to pre-load level at the end
    b = S.build_window(net, c, _ev(stype="S1_inrush", sub="inrush", severity=0.5, k01=10.0,
                                   tau_s=0.09 / math.log(2.5)))
    v, i, _ = b["dt_646_1"]
    assert (v[:50] == 0).all() and (v[50:] > 0).all()
    vh, ih, _ = b[S.HEAD_ID]
    assert ih[50].max() > 2 * ih[10].max() and ih[-1].max() > ih[10].max()
    # S5 block: DT current steps up
    b = S.build_window(net, c, _ev(stype="S5_step", sub="block", share=0.25, m=2.0))
    v, i, _ = b["dt_646_1"]
    assert np.allclose(i[60] / i[10], (1 - 0.25 + 0.5) / 0.75)


@needs_v2
@pytest.mark.parametrize("cap", ["Cap_611", "Cap_675"])
def test_s3_energising_head_current_in_amperes(net_state, cap):
    """S3 'on': first post sample at the head = |I_head| (A, cap in) + k_cap * I_cap,rated per phase
    (design.json S3 k_cap), then back to |I_head|.  Catches per-unit / ampere mixing (review of cp2)."""
    from src.revision import switching as S
    net, c = net_state
    idx = int(net.shunt.index[net.shunt.name == cap][0])
    i_cap = float(-net.shunt.at[idx, "q_mvar"]) * 1e3 / (math.sqrt(3) * float(net.shunt.at[idx, "vn_kv"]))
    k = 8.5
    b = S.build_window(net, c, _ev(stype="S3_capacitor", sub=f"{cap}_on", cap=cap, op="on",
                                   overshoot_o=0.05, k_cap=k))
    vh, ih, _ = b[S.HEAD_ID]
    first, after = ih[S.N_PRE], ih[S.N_PRE + 1]
    assert after.min() > 10.0                                     # head load current in A, not per unit
    assert np.allclose(first, after + k * i_cap, rtol=1e-9, atol=1e-6)
    assert (first > ih[:S.N_PRE].max(axis=0)).all()               # energising raises the head current
    assert np.allclose(vh[S.N_PRE], vh[S.N_PRE + 1] * 1.05, rtol=1e-9)
    # S3 'off' has no inrush sample: the head current never exceeds the larger of pre and post levels
    b = S.build_window(net, c, _ev(stype="S3_capacitor", sub=f"{cap}_off", cap=cap, op="off",
                                   overshoot_o=0.05, k_cap=k))
    _, ih, _ = b[S.HEAD_ID]
    assert ih.max() <= max(ih[0].max(), ih[-1].max()) + 1e-9


@needs_v2
def test_draw_is_reproducible_and_disjoint():
    from src.analytics import evaluate as V
    from src.data_source.feeder_model import build_network
    from src.revision import switching as S
    import src.revision.switching as SM
    net = build_network("B")
    names = list(net["dts"].name)
    circ = S.lv_circuits(ROOT / "config" / "lv_devices_v2.csv")
    lab = V.load_labels(FAULT_EVENTS_V2)
    old = SM.N_PER_TYPE
    SM.N_PER_TYPE = 4
    try:
        from src.data_source import config
        a = S.draw_events(names, circ, lab, rng=config.rng("switching.test/v2"))
        b = S.draw_events(names, circ, lab, rng=config.rng("switching.test/v2"))
    finally:
        SM.N_PER_TYPE = old
    pd.testing.assert_frame_equal(a, b)
    assert a.event_id.min() == 1001 and a.event_id.is_unique
    assert (a.groupby("stype").half.value_counts() == 2).all()
    g = S.GUARD_S * 1000
    for s, e in zip(a.win_start_ms, a.win_end_ms):
        assert ((lab.win_end_ms < s - g) | (lab.win_start_ms > e + g)).all()
