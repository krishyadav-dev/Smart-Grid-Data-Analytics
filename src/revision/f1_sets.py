"""F1 + F6 (paper revision fix package f1): event sets.

- :func:`draw_sotf` / :func:`build_sotf_window`: the switch-onto-fault set, three sub-types, built with the
  same 10 ms RMS record format, meters and superposition method as the E1 switching windows
  (:mod:`src.revision.switching`) and the v2 faults (:mod:`src.data_source.faults`):

  * ``SOF_DT``   one DT energised from 11 kV onto a fault at its 11 kV bus: before closing the DT and its
                 load are out and its meter is dead; at closing the fault (at the DT's 11 kV bus) and the
                 DT's magnetising inrush (E1 S1 envelope) are superposed on the loaded network.
  * ``SOF_LINE`` the feeder breaker closed onto a fault: before closing every DT meter is dead and the head
                 reads the no-load bus voltage and 0 A (E1 S4); at closing every DT picks up m x its
                 cache load (cold-load pickup, E1 S4 range), the fault is present, and every DT draws its
                 inrush (one severity and time constant per window, each DT scaled by its own rating).
  * ``FMS``      a fault during a motor start: an E1 S2 motor start on one DT; a fault at an 11 kV bus
                 begins t_f after the start, within the run-up.

  In all three the feeder relay operates as in the fault model (``faults.relay_operate`` on the head
  fault current at the fault-on state, frozen ``config/relay.yaml``; clearing = relay time + breaker
  time); after clearing every DT meter reads 0 V / 0 A and the head its pre-event voltage and 0 A; a
  fault below both pickups runs to the 60 s cap.  Faults are drawn as in ``faults.make_event_set``:
  type uniform over SLG / LL / LLG / 3PH, SLG phase and LL / LLG pair uniform, ground faults through
  Rf in {0, 5, 20, 50} ohm (Dagenhart), 3PH and LL through the Warrington arc.

- :func:`simulate_events`: any event table of ``faults.make_event_set`` shape (fresh fault draw) on a
  network / load variant of E6a (:mod:`src.revision.e6_perturb`), the E6a path with the events passed in.

Stated simplifications (on top of those of the fault model and of E1): the inrush is drawn as a balanced,
purely reactive current at the DT's 11 kV bus, with its angle taken from the pre-event bus voltage, and
superposed linearly on the fault-on state; the relay time is computed from the fault current alone (the
inrush is not added to the IDMT integral); in ``SOF_LINE`` the fault's pre-fault voltage is the
cold-load-pickup state.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd

from src.data_source import config
from src.data_source import faults as F
from src.revision import switching as S

SOTF_TYPES = ("SOF_DT", "SOF_LINE", "FMS")
GUARD_S = 60.0
SAMPLE_S = F.SAMPLE_MS / 1000.0


def _fault_draw(rng: np.random.Generator) -> dict:
    """Type, phases and fault resistance as faults.make_event_set draws them."""
    ftype = str(rng.choice(F.FAULT_TYPES))
    if ftype == "SLG":
        ph = str(rng.choice(list("abc")))
    elif ftype in ("LL", "LLG"):
        ph = str(rng.choice(["ab", "bc", "ca"]))
    else:
        ph = "abc"
    rf = float(rng.choice(F.RF_OHM))
    arc = ftype in F.ARC_FAULTS
    return {"ftype": ftype, "phases": ph, "rf_model": "arc" if arc else "fixed", "rf_ohm": np.nan if arc else rf}


def draw_sotf(net, busy_windows: list[tuple[int, int]], n_per_type: int, rng: np.random.Generator,
              first_id: int) -> pd.DataFrame:
    """The switch-onto-fault windows (module docstring).  ``busy_windows``: (start_ms, end_ms) to avoid."""
    steps = pd.date_range(f"{config.SIMULATION_YEAR}-01-01", f"{config.SIMULATION_YEAR}-12-31 23:45",
                          freq=config.SIMULATION_FREQ)
    dts = net["dts"]
    names = list(dts.name)
    buses = F.fault_buses(net)
    busy = list(busy_windows)
    g = int(GUARD_S * 1000)
    rows, eid = [], first_id
    for stype in SOTF_TYPES:
        for _ in range(n_per_type):
            ev = {"event_id": eid, "stype": stype, "dt": "", "bus": "", "severity": np.nan, "k01": np.nan,
                  "tau_s": np.nan, "m": np.nan, "kw": np.nan, "starter": "", "k_start": np.nan,
                  "pf_start": np.nan, "t_run_s": np.nan, "t_f_s": 0.0}
            ev.update(_fault_draw(rng))
            if stype in ("SOF_DT", "SOF_LINE"):
                ev["k01"] = float(np.round(rng.uniform(8.0, 12.0), 3))
                ev["severity"] = float(np.round(rng.uniform(0.25, 1.0), 3))
                ev["tau_s"] = 0.09 / math.log(25.0 / ev["k01"])
            if stype == "SOF_DT":
                j = int(rng.integers(len(names)))
                ev["dt"] = names[j]
                ev["bus"] = str(net.bus.name.at[int(dts.hv_bus.iloc[j])])     # the DT's 11 kV bus
            elif stype == "SOF_LINE":
                ev["bus"] = str(rng.choice(buses))
                ev["m"] = float(np.round(rng.uniform(1.28, 3.50), 3))
            else:
                ev["dt"] = str(rng.choice(names))
                ev["bus"] = str(rng.choice(buses))
                ev["kw"] = float(np.round(rng.uniform(15.0, 75.0), 2))
                ev["starter"] = str(rng.choice(["DOL", "star-delta"]))
                k = float(np.round(rng.uniform(4.0, 8.0), 3))
                ev["k_start"] = k if ev["starter"] == "DOL" else k / 3.0
                ev["pf_start"] = float(np.round(rng.uniform(0.2, 0.5), 3))
                ev["t_run_s"] = float(np.round(rng.uniform(2.0, 10.0), 2))
                ev["t_f_s"] = float(np.round(rng.uniform(0.1, ev["t_run_s"] - 0.1), 2))
            # conservative length bound for the overlap check: pre + t_f + 60 s cap + post
            n_bound = F.N_PRE + int(round(ev["t_f_s"] / SAMPLE_S)) + F.N_CAP + F.N_POST
            while True:
                step = steps[int(rng.integers(len(steps)))]
                off = float(np.round(rng.uniform(0, 900), 2))
                t_sw = step + pd.Timedelta(seconds=off)
                s = S._ist_ms(t_sw - pd.Timedelta(seconds=F.PRE_S))
                e = s + n_bound * F.SAMPLE_MS
                if all(e + g < a or s - g > b for a, b in busy):
                    break
            busy.append((s, e))
            ev.update({"step": step, "offset_s": off})
            rows.append(ev)
            eid += 1
    return pd.DataFrame(rows)


def _fault(net, sn, ev, v_pre) -> F.FaultResult:
    if ev["rf_model"] == "arc":
        return F.simulate_arc_fault(net, sn, ev["bus"], ev["ftype"], ev["phases"], v_pre)
    return F.simulate_fault(net, sn, ev["bus"], ev["ftype"], ev["phases"], float(ev["rf_ohm"]), v_pre)


def _inrush_mag(ev, n: int) -> np.ndarray:
    """E1 S1 envelope in multiples of I_r: s * 25 * exp(-(t - 0.01) / tau), t = end of each sample."""
    tk = (np.arange(n) + 1) * SAMPLE_S
    return ev["severity"] * 25.0 * np.exp(-(tk - 0.01) / ev["tau_s"])


def build_sotf_window(net, cache_entry, ev, relay: F.RelaySettings) -> tuple[dict, dict]:
    """(bursts {load_id: (v, i, v_base)}, facts) of one switch-onto-fault window."""
    p, q, tap = cache_entry
    st = S.solve_state(net, p, q, tap)
    sn, v0, i0 = st.sn, st.v012, st.i_dt
    ser = S.Series(st)
    names = st.names
    nd = len(names)
    t = ev["stype"]
    facts = {}
    if t == "SOF_DT":
        j = names.index(ev["dt"])
        lv, hv = st.lv[j], st.hv[j]
        v_off = v0 + S.response(st, lv, -i0[j])
        dead = np.zeros(nd, bool)
        dead[j] = True
        ser.add(F.N_PRE, v_off, i0, dead=dead)
        res = _fault(net, sn, ev, v0)
        rating = float(net["dts"].rating_kva.iloc[j])
        i_r = rating / (math.sqrt(3) * 11.0)
        dv_unit = S.response(st, hv, S._balanced(1.0, F.A @ v0[:, hv], math.pi / 2))
        dvs, i_scale = [dv_unit], [i_r]
        i_on = i0
    elif t == "SOF_LINE":
        dv_all = sum(S.response(st, st.lv[k], i0[k]) for k in range(nd))
        ser.add(F.N_PRE, v0 - dv_all, i0, dead=np.ones(nd, bool), head_open=True)
        v_cl = v0 + (ev["m"] - 1.0) * dv_all
        res = _fault(net, sn, ev, v_cl)
        dvs, i_scale = [], []
        for k in range(nd):
            hv = st.hv[k]
            i_r = float(net["dts"].rating_kva.iloc[k]) / (math.sqrt(3) * 11.0)
            dvs.append(S.response(st, hv, S._balanced(1.0, F.A @ v0[:, hv], math.pi / 2)))
            i_scale.append(i_r)
        i_on = ev["m"] * i0
    elif t == "FMS":
        j = names.index(ev["dt"])
        lv = st.lv[j]
        v_ph = F.A @ v0[:, lv]
        i_fl = ev["kw"] / (math.sqrt(3) * S.LV_LL_KV * 0.8)
        i_st = S._balanced(ev["k_start"] * i_fl, v_ph, math.acos(ev["pf_start"]))
        ser.add(F.N_PRE, v0, i0)
        v_m = v0 + S.response(st, lv, i_st)
        i_on = i0.copy()
        i_on[j] = i0[j] + i_st
        n_m = int(round(ev["t_f_s"] / SAMPLE_S))
        if n_m > 0:
            ser.add(n_m, v_m, i_on)
        res = _fault(net, sn, ev, v_m)
        dvs, i_scale = [], []
    else:
        raise ValueError(t)
    t_rel, element = F.relay_operate(relay, float(res.i_head_fault_a.max()), res.i_head_residual_a)
    t_clear = t_rel + relay.breaker_s
    _, n_f, n_post = F.burst_lengths(t_clear)
    v_f = res.v_fault
    if dvs:
        mag = _inrush_mag(ev, n_f)                                  # multiples of I_r
        dv_tot = sum(c * d for c, d in zip(i_scale, dvs))           # per unit inrush multiple, all DTs
        dih = S.head_i012(st, dv_tot)
        v_sel = v_f[:, ser.sel][None] + mag[:, None, None] * dv_tot[:, ser.sel][None]
        ih = S.head_i012(st, v_f)[None] + mag[:, None] * dih[None]
        ser.add_samples(v_sel, ih, np.repeat(np.asarray(i_on)[None], n_f, axis=0))
    else:
        ser.add(n_f, v_f, i_on)
    if n_post:
        ser.add(n_post, v0, i0, dead=np.ones(nd, bool), head_open=True)
    out = ser.bursts()
    n = len(next(iter(out.values()))[0])
    for nm, (v, i, _) in out.items():
        assert len(v) == n and np.isfinite(v).all() and np.isfinite(i).all(), nm
    facts = {"t_clear_s": float(t_clear), "element": element, "cleared": not math.isinf(t_rel),
             "i_relay_phase_a": float(res.i_head_fault_a.max()), "i_relay_residual_a": float(res.i_head_residual_a),
             "rf_ohm_effective": float(res.rf_ohm), "n_samples": int(n),
             "n_before_fault": int(F.N_PRE + (int(round(ev["t_f_s"] / SAMPLE_S)) if t == "FMS" else 0))}
    return out, facts


def build_sotf(events: pd.DataFrame, net, cache: dict, relay: F.RelaySettings) -> tuple[list[dict], pd.DataFrame]:
    """Bursts (save_event_file items) and the label table of the drawn windows."""
    bursts, rows, used = [], [], set()
    step15 = pd.Timedelta(minutes=15)
    for ev in events.sort_values(["step", "offset_s"]).to_dict(orient="records"):
        step = pd.Timestamp(ev["step"])
        out, facts = build_sotf_window(net, cache[step], ev, relay)
        trig = step
        while trig in used:
            trig += step15
        used.add(trig)
        t_sw = step + pd.Timedelta(seconds=float(ev["offset_s"]))
        t_start = t_sw - pd.Timedelta(seconds=F.PRE_S)
        for lid, (v, i, vb) in out.items():
            bursts.append({"trigger": trig, "load_id": lid, "event_id": int(ev["event_id"]), "t_start": t_start,
                           "v": v, "i": i, "v_base_ln_v": vb, "phases": "abc"})
        s_ms = S._ist_ms(t_start)
        rows.append({**{k: ev[k] for k in ("event_id", "stype", "dt", "bus", "ftype", "phases", "rf_model", "rf_ohm",
                                           "severity", "k01", "tau_s", "m", "kw", "starter", "k_start", "pf_start",
                                           "t_run_s", "t_f_s", "offset_s")},
                     "step": step, **facts,
                     "t_switch_ms": S._ist_ms(t_sw),
                     "t_event_ms": S._ist_ms(t_sw) + int(round(ev["t_f_s"] * 1000)),
                     "win_start_ms": s_ms, "win_end_ms": s_ms + facts["n_samples"] * F.SAMPLE_MS})
    return bursts, pd.DataFrame(rows).sort_values("event_id").reset_index(drop=True)


def sotf_labels(table: pd.DataFrame) -> pd.DataFrame:
    """Labels in the shape evaluate's matching and metric functions use (own ids)."""
    from src.analytics import zones as Z
    t = table.set_index("event_id").sort_index()
    out = pd.DataFrame(index=t.index)
    out["kind"] = "sotf"
    out["stype"] = t.stype
    out["ftype"] = t.ftype
    out["phases"] = t.phases
    out["bus"] = t.bus.astype(str)
    out["rf_class"] = np.where(t.rf_model == "arc", "arc", t.rf_ohm.map(lambda r: "" if pd.isna(r) else f"{r:g}"))
    out["t_event_ms"] = t.t_event_ms.astype("int64")
    out["win_start_ms"] = t.win_start_ms.astype("int64")
    out["win_end_ms"] = t.win_end_ms.astype("int64")
    out["t_clear_s"] = t.t_clear_s
    out["t_clear_abs_ms"] = (t.t_event_ms + (t.t_clear_s * 1000).where(np.isfinite(t.t_clear_s))).astype(float)
    out["element"] = t.element
    out["zone"] = [Z.zone_of_bus(b) for b in out.bus]
    return out


# --------------------------------------------------------------------------------------------------
# Fresh fault draw on an E6a variant (the E6a simulate path with the events passed in)
# --------------------------------------------------------------------------------------------------

def triggers(events: pd.DataFrame) -> dict:
    step15 = pd.Timedelta(minutes=15)
    trig, used = {}, set()
    for ev in events.sort_values(["step", "offset_s"]).itertuples():
        t = pd.Timestamp(ev.step)
        while t in used:
            t += step15
        used.add(t)
        trig[int(ev.event_id)] = t
    return trig


def simulate_events(v, events: pd.DataFrame, cache_dir) -> tuple[list[dict], pd.DataFrame]:
    """Bursts and one row per event for E6a variant ``v`` (``e6_perturb.simulate`` with these events)."""
    from src.data_source import oltc
    from src.revision import e6_perturb as P
    relay = P.variant_relay(v)
    net = P.build_variant_network(v)
    trig = triggers(events)
    sel = events.sort_values(["step", "offset_s"])
    cache = F.steps_from_cache(net, sel.step, cache=cache_dir)
    otr = int(net["oltc"].trafo.iloc[0])
    bursts, rows = [], []
    for ev in sel.itertuples():
        p, q, tap = cache[pd.Timestamp(ev.step)]
        F.set_prefault(net, p * v.load_factor, q * v.load_factor, tap)
        moves = 0
        if v.tap == "regulated":
            moves, _ = oltc.regulate(net, max_moves=P.REGULATE_MAX_MOVES)
        sn = F.build_sequence_network(net)
        out = F.run_event(net, sn, ev, relay, keep_bursts=True)
        t_start = pd.Timestamp(ev.step) + pd.Timedelta(seconds=float(ev.offset_s)) - pd.Timedelta(seconds=F.PRE_S)
        for lid, (vv, ii, vb) in out["bursts"].items():
            bursts.append({"trigger": trig[int(ev.event_id)], "load_id": lid, "event_id": int(ev.event_id),
                           "t_start": t_start, "v": vv, "i": ii, "v_base_ln_v": vb, "phases": "abc"})
        rows.append({"event_id": int(ev.event_id), "kind": ev.kind, "step": pd.Timestamp(ev.step),
                     "offset_s": float(ev.offset_s), "bus": ev.bus, "ftype": ev.ftype, "phases": ev.phases,
                     "rf_model": ev.rf_model, "rf_ohm": ev.rf_ohm,
                     "tap_cache": float(tap), "tap_used": float(net.trafo.at[otr, "tap_pos"]), "tap_moves": int(moves),
                     "t_clear_s": float(out.get("t_clear_s", math.inf)), "element": out.get("element", "none"),
                     "i_relay_phase_a": float(out.get("i_relay_phase_a", math.nan)),
                     "cleared": bool(out.get("cleared", False)),
                     "class_mismatches": int(sum(not m["match"] for m in out["meters"]))})
    return bursts, pd.DataFrame(rows).sort_values("event_id").reset_index(drop=True)


def fault_labels(sim: pd.DataFrame) -> pd.DataFrame:
    """evaluate.load_labels shape from a simulate_events table (no parquet round trip)."""
    from src.analytics import zones as Z
    ev = sim.set_index("event_id").sort_index()
    t_ev = ev.step + pd.to_timedelta(ev.offset_s, unit="s")
    start = t_ev - pd.Timedelta(seconds=F.PRE_S)
    n = [sum(F.burst_lengths(float(r.t_clear_s))) if r.kind == "fault" else F.N_PRE + F.N_POST
         for r in ev.itertuples()]
    out = pd.DataFrame(index=ev.index)
    out["kind"] = ev.kind
    out["ftype"] = ev.ftype
    out["phases"] = ev.phases
    out["bus"] = ev.bus
    out["rf_class"] = np.where(ev.rf_model == "arc", "arc", ev.rf_ohm.map(lambda r: "" if pd.isna(r) else f"{r:g}"))
    out["t_event_ms"] = [S._ist_ms(t) for t in t_ev]
    out["win_start_ms"] = [S._ist_ms(t) for t in start]
    out["win_end_ms"] = out.win_start_ms + np.asarray(n) * F.SAMPLE_MS
    out["t_clear_s"] = ev.t_clear_s
    out["element"] = ev.element
    out["zone"] = [Z.zone_of_bus(b) if k == "fault" else None for b, k in zip(ev.bus, ev.kind)]
    return out


# --------------------------------------------------------------------------------------------------
# G11 stress sets (pre-registered grids; built only after the pre-registration commit)
# --------------------------------------------------------------------------------------------------

STRESS_TAU_S = (0.1, 0.2, 0.3, 0.5, 0.75, 1.0)       # NPAG sec. 16.3 p. 275: 0.1 s (100 kVA) to 1.0 s
STRESS_SEVERITY = (0.25, 0.5, 1.0, 1.5)              # 1.5 is beyond the E1 range (25x / 8-12x design points)
STRESS_SOF_TAU_S = (0.1, 0.3, 0.5, 1.0)
STRESS_SOF_SEVERITY = (0.5, 1.0, 1.5)
STRESS_CAP_L = (1, 2, 3, 5, 8, 12)                   # samples carrying the capacitor transient
STRESS_REPEATS = 3


def _free_time(rng, steps, busy, n_bound, g):
    while True:
        step = steps[int(rng.integers(len(steps)))]
        off = float(np.round(rng.uniform(0, 900), 2))
        t_sw = step + pd.Timedelta(seconds=off)
        s = S._ist_ms(t_sw - pd.Timedelta(seconds=F.PRE_S))
        e = s + n_bound * F.SAMPLE_MS
        if all(e + g < a or s - g > b for a, b in busy):
            busy.append((s, e))
            return step, off


def draw_stress(net, busy_windows, rng: np.random.Generator, first_id: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(switching stress rows: S1 tau x severity and S3 capacitor transient length; SOF_DT stress rows)."""
    steps = pd.date_range(f"{config.SIMULATION_YEAR}-01-01", f"{config.SIMULATION_YEAR}-12-31 23:45",
                          freq=config.SIMULATION_FREQ)
    names = list(net["dts"].name)
    busy = list(busy_windows)
    g = int(GUARD_S * 1000)
    sw, sof, eid = [], [], first_id
    for tau in STRESS_TAU_S:
        for sev in STRESS_SEVERITY:
            for r in range(STRESS_REPEATS):
                ev = {"event_id": eid, "stype": "S1_inrush", "sub": f"tau{tau:g}_s{sev:g}", "dt": str(rng.choice(names)),
                      "severity": sev, "tau_s": tau, "k01": np.nan, "L": 0, "cap": "", "op": "",
                      "overshoot_o": np.nan, "k_cap": np.nan}
                ev["n_samples"] = S.n_samples(ev)
                ev["step"], ev["offset_s"] = _free_time(rng, steps, busy, ev["n_samples"], g)
                sw.append(ev)
                eid += 1
    for L in STRESS_CAP_L:
        for r in range(STRESS_REPEATS + 1):
            ev = {"event_id": eid, "stype": "S3_capacitor", "sub": f"Cap_675_on_L{L}", "dt": "", "severity": np.nan,
                  "tau_s": np.nan, "k01": np.nan, "L": L, "cap": "Cap_675", "op": "on",
                  "overshoot_o": float(np.round(rng.uniform(0.0, 0.2), 4)),
                  "k_cap": float(np.round(rng.uniform(1.0, 20.0), 3))}
            ev["n_samples"] = F.N_PRE + F.N_POST
            ev["step"], ev["offset_s"] = _free_time(rng, steps, busy, ev["n_samples"], g)
            sw.append(ev)
            eid += 1
    dts = net["dts"]
    for tau in STRESS_SOF_TAU_S:
        for sev in STRESS_SOF_SEVERITY:
            for r in range(STRESS_REPEATS):
                j = int(rng.integers(len(names)))
                ev = {"event_id": eid, "stype": "SOF_DT", "dt": names[j], "bus": str(net.bus.name.at[int(dts.hv_bus.iloc[j])]),
                      "severity": sev, "k01": np.nan, "tau_s": tau, "m": np.nan, "kw": np.nan, "starter": "",
                      "k_start": np.nan, "pf_start": np.nan, "t_run_s": np.nan, "t_f_s": 0.0}
                ev.update(_fault_draw(rng))
                ev["step"], ev["offset_s"] = _free_time(rng, steps, busy, F.N_PRE + F.N_CAP + F.N_POST, g)
                sof.append(ev)
                eid += 1
    return pd.DataFrame(sw), pd.DataFrame(sof)


def build_cap_window(net, cache_entry, ev) -> dict:
    """E1 S3 'on' with the capacitor transient held for L samples (E1 S3 itself: L = 1)."""
    import copy as _copy
    import pandapower as pp
    p, q, tap = cache_entry
    st = S.solve_state(net, p, q, tap)
    ser = S.Series(st)
    v0, i0 = st.v012, st.i_dt
    idx = int(net.shunt.index[net.shunt.name == ev["cap"]][0])
    n2 = _copy.deepcopy(net)
    n2.shunt.at[idx, "in_service"] = False
    pp.runpp_3ph(n2)
    st_off = S.state_of(n2, p, q)
    q_cap = float(-net.shunt.at[idx, "q_mvar"])
    i_cap = q_cap * 1e3 / (math.sqrt(3) * float(net.shunt.at[idx, "vn_kv"]))
    ser.add(F.N_PRE, st_off.v012, st_off.i_dt, ihead=S.head_i012(st, st_off.v012))
    o, k, L = ev["overshoot_o"], ev["k_cap"], int(ev["L"])
    ib = S._ib_head(st.sn)
    i_ph = F.A @ S.head_i012(st, v0)
    mag_head = np.abs(i_ph) * ib + k * i_cap
    ih_first = F.A_INV @ (mag_head * np.exp(1j * np.angle(i_ph))) / ib
    ser.add(L, v0 * (1.0 + o), i0, ihead=ih_first)
    ser.add(F.N_POST - L, v0, i0)
    return ser.bursts()


def build_switch_stress(events: pd.DataFrame, net, cache: dict) -> list[dict]:
    bursts, used = [], set()
    step15 = pd.Timedelta(minutes=15)
    for ev in events.sort_values(["step", "offset_s"]).to_dict(orient="records"):
        step = pd.Timestamp(ev["step"])
        out = S.build_window(net, cache[step], ev) if ev["stype"] == "S1_inrush" else \
            build_cap_window(net, cache[step], ev)
        trig = step
        while trig in used:
            trig += step15
        used.add(trig)
        t_start = step + pd.Timedelta(seconds=float(ev["offset_s"])) - pd.Timedelta(seconds=F.PRE_S)
        for lid, (v, i, vb) in out.items():
            bursts.append({"trigger": trig, "load_id": lid, "event_id": int(ev["event_id"]), "t_start": t_start,
                           "v": v, "i": i, "v_base_ln_v": vb, "phases": "abc"})
    return bursts


def stress_labels(events: pd.DataFrame) -> pd.DataFrame:
    ev = events.set_index("event_id").sort_index()
    out = pd.DataFrame(index=ev.index)
    out["stype"] = ev.stype
    out["sub"] = ev["sub"]
    t_sw = [S._ist_ms(pd.Timestamp(s) + pd.Timedelta(seconds=float(o))) for s, o in zip(ev.step, ev.offset_s)]
    out["win_start_ms"] = np.asarray(t_sw, dtype="int64") - int(F.PRE_S * 1000)
    out["win_end_ms"] = out.win_start_ms + ev.n_samples.astype("int64") * F.SAMPLE_MS
    return out
