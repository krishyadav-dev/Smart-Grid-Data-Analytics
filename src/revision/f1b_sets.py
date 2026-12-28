"""F1b (round 2 of package f1): faults that end WITHOUT the feeder breaker opening.

Round 1's switch-onto-fault set could not lose a fault by construction: every modelled fault was cleared by the
feeder breaker, and R5 never removes a rise whose breaker opens (``results/revision/f1/report.md`` sec. 10 item 3).
This module builds, with the same 10 ms RMS record format, meters and superposition method as
``src/revision/f1_sets.py`` and ``src/revision/switching.py``, four sub-types in which the fault current ends
by itself or through a downstream device, so that a rule that reads a decaying or ending rise as a transient
CAN lose the fault:

* ``FUSE_DT``   a fault at one DT's 11 kV terminals (the DT's 11 kV bus) cleared by that DT's 11 kV fuse after
                t_dev; afterwards the DT and its load are out (meter dead), the rest of the feeder runs on.
* ``SOF_FUSE``  that DT energised onto the fault (SOF_DT of round 1: dead DT before closing, inrush of the DT
                superposed on the fault), and its fuse clears after t_dev; afterwards the DT is dead again.
* ``ARC_SELF``  an arcing fault (LL or 3PH, Warrington arc as the fault model) at an 11 kV bus whose arc
                lengthens at g m/s, so that its current falls, and which extinguishes by itself after t_dev with
                no device operating; afterwards the feeder is back in its pre-fault state.
* ``SOF_ARC``   a DT energised onto such a self-extinguishing arc at its 11 kV terminals: inrush plus the
                decaying arc current; after the arc extinguishes the inrush continues and decays (E1 S1 envelope).

Physical basis (``results/revision/f1b/references.md``): faults on overhead lines are mostly transient and some
are "burnt away" without the circuit being cleared for long (NPAG 2011 sec. 14.1, PDF p. 233); fuses downstream of
the feeder relay clear faults on their own section and the relay backs them up (NPAG sec. 9.12.3, PDF p. 141;
sec. 9.7, PDF p. 137); a fuse can operate within 0.01 s at high current (NPAG sec. 9.20.1, PDF p. 154, fuse
pre-arcing time 0.01 s); the arc resistance follows Warrington, R_a = 28 710 L / I^1.4 (NPAG sec. 11, Eq. 11.4,
PDF p. 188), as in the frozen fault model.

Stated simplifications and [our choice] values: the fuse is not modelled by a time-current curve; its clearing
time t_dev is drawn log-uniform in ``T_DEV_RANGE_S`` and capped at 0.9 x the feeder relay time at the initial
fault current (so the fuse, or the arc extinction, always acts first); the arc length grows linearly,
L(t) = L0 + g t with L0 the model's arc length (1 m) and g drawn uniform in ``G_RANGE_MPS``; the arc is solved
quasi-statically per 10 ms sample; inrush and fault are superposed linearly (as round 1); a fault drawn below both
relay pickups is kept (it ends by itself or by its fuse anyway).  Durations below the persistence m of a rule
set are lost by R4 by construction; ``T_DEV_RANGE_S`` starts at 30 ms so that the set tests the decay rule R5,
and the G11 duration sweep (``draw_duration_sweep``) reports the R4 floor separately.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from src.data_source import config
from src.data_source import faults as F
from src.revision import f1_sets as FS
from src.revision import switching as S

NEW_TYPES = ("FUSE_DT", "SOF_FUSE", "ARC_SELF", "SOF_ARC")
T_DEV_RANGE_S = (0.03, 0.30)       # [our choice] fault duration (fuse clearing / arc extinction), log-uniform
G_RANGE_MPS = (2.0, 40.0)          # [our choice] arc elongation rate, uniform
RELAY_SHARE = 0.9                  # t_dev <= 0.9 x relay time at the initial fault current [our choice]
SAMPLE_S = F.SAMPLE_MS / 1000.0


def _steps():
    return pd.date_range(f"{config.SIMULATION_YEAR}-01-01", f"{config.SIMULATION_YEAR}-12-31 23:45",
                         freq=config.SIMULATION_FREQ)


def _arc_draw(rng) -> dict:
    ftype = str(rng.choice(F.ARC_FAULTS))
    ph = str(rng.choice(["ab", "bc", "ca"])) if ftype == "LL" else "abc"
    return {"ftype": ftype, "phases": ph, "rf_model": "arc", "rf_ohm": np.nan}


def draw_newcases(net, busy_windows, n_per_type: int, rng: np.random.Generator, first_id: int,
                  types=NEW_TYPES, t_dev_range=T_DEV_RANGE_S, g_range=G_RANGE_MPS) -> pd.DataFrame:
    steps = _steps()
    dts = net["dts"]
    names = list(dts.name)
    buses = F.fault_buses(net)
    busy = list(busy_windows)
    g = int(FS.GUARD_S * 1000)
    rows, eid = [], first_id
    lo, hi = math.log(t_dev_range[0]), math.log(t_dev_range[1])
    for stype in types:
        for _ in range(n_per_type):
            ev = {"event_id": eid, "stype": stype, "dt": "", "bus": "", "severity": np.nan, "k01": np.nan,
                  "tau_s": np.nan, "g_mps": np.nan, "t_dev_s": float(np.round(math.exp(rng.uniform(lo, hi)), 3))}
            ev.update(_arc_draw(rng) if stype in ("ARC_SELF", "SOF_ARC") else FS._fault_draw(rng))
            if stype in ("SOF_FUSE", "SOF_ARC"):
                ev["k01"] = float(np.round(rng.uniform(8.0, 12.0), 3))
                ev["severity"] = float(np.round(rng.uniform(0.25, 1.0), 3))
                ev["tau_s"] = 0.09 / math.log(25.0 / ev["k01"])
            if stype in ("ARC_SELF", "SOF_ARC"):
                ev["g_mps"] = float(np.round(rng.uniform(*g_range), 2))
            if stype == "ARC_SELF":
                ev["bus"] = str(rng.choice(buses))
            else:
                j = int(rng.integers(len(names)))
                ev["dt"] = names[j]
                ev["bus"] = str(net.bus.name.at[int(dts.hv_bus.iloc[j])])
            ev["step"], ev["offset_s"] = FS._free_time(rng, steps, busy, F.N_PRE + 2000 + F.N_POST, g)
            rows.append(ev)
            eid += 1
    return pd.DataFrame(rows)


def arc_state(net, sn, bus, ftype, phases, v_pre, length_m: float):
    """Stable arc operating point for arc length ``length_m``: the largest current I with
    I = I_fault(R_a(I)), R_a = Warrington (NPAG Eq. 11.4), found by bracketing on a log grid and bisection
    (the frozen fixed-point iteration of ``faults.simulate_arc_fault`` does not converge for long arcs).
    Returns None if no current sustains the arc (the arc extinguishes)."""
    def g(i_a):
        r = F.simulate_fault(net, sn, bus, ftype, phases, F.warrington_ohm(i_a, length_m), v_pre)
        return 1e3 * float(r.i_fault_ka.max()) - i_a, r
    i_b = 1e3 * float(F.simulate_fault(net, sn, bus, ftype, phases, 0.0, v_pre).i_fault_ka.max())
    grid = np.geomspace(i_b, 1.0, 60)
    prev = grid[0]
    for i_a in grid[1:]:
        if g(i_a)[0] > 0:
            lo, hi = i_a, prev                    # g(lo) > 0 >= g(hi)
            for _ in range(40):
                mid = math.sqrt(lo * hi)
                if g(mid)[0] > 0:
                    lo = mid
                else:
                    hi = mid
            return g(lo)[1]
        prev = i_a
    return None


def _fault_at(net, sn, ev, v_pre, length_m=None):
    if ev["rf_model"] == "arc":
        return arc_state(net, sn, ev["bus"], ev["ftype"], ev["phases"], v_pre,
                         F.ARC_LENGTH_M if length_m is None else length_m)
    return F.simulate_fault(net, sn, ev["bus"], ev["ftype"], ev["phases"], float(ev["rf_ohm"]), v_pre)


def _inrush(ev, n: int, start: int = 0) -> np.ndarray:
    tk = (np.arange(start, start + n) + 1) * SAMPLE_S
    return ev["severity"] * 25.0 * np.exp(-(tk - 0.01) / ev["tau_s"])


def _n_inrush(ev) -> int:
    """E1 S1 rule: the inrush lasts until I < 0.05 I_r."""
    t_end = 0.01 + ev["tau_s"] * math.log(ev["severity"] * 25.0 / 0.05)
    return max(1, int(math.ceil(t_end / SAMPLE_S)))


def build_newcase_window(net, cache_entry, ev, relay: F.RelaySettings) -> tuple[dict, dict]:
    p, q, tap = cache_entry
    st = S.solve_state(net, p, q, tap)
    sn, v0, i0 = st.sn, st.v012, st.i_dt
    ser = S.Series(st)
    names = st.names
    nd = len(names)
    t = ev["stype"]
    sof = t in ("SOF_FUSE", "SOF_ARC")
    arc = t in ("ARC_SELF", "SOF_ARC")
    dead = np.zeros(nd, bool)
    if t != "ARC_SELF":
        j = names.index(ev["dt"])
        v_off = v0 + S.response(st, st.lv[j], -i0[j])        # DT j and its load out
        dead[j] = True
    if sof:
        ser.add(F.N_PRE, v_off, i0, dead=dead)
    else:
        ser.add(F.N_PRE, v0, i0)
    res0 = _fault_at(net, sn, ev, v0)
    if res0 is None:
        raise RuntimeError(f"no arc at the initial length for event {ev['event_id']}")
    t_rel, element = F.relay_operate(relay, float(res0.i_head_fault_a.max()), res0.i_head_residual_a)
    t_dev = float(ev["t_dev_s"])
    if math.isfinite(t_rel):
        t_dev = min(t_dev, RELAY_SHARE * (t_rel + relay.breaker_s))
    n_f = max(1, int(math.ceil(round(t_dev * 1000 / F.SAMPLE_MS, 6))))
    # fault-on samples: voltage (n, 3, nsel) and head current (n, 3)
    extinguished_early = False
    if arc and t in ("ARC_SELF", "SOF_ARC"):
        tk = (np.arange(n_f) + 0.5) * SAMPLE_S
        lens = F.ARC_LENGTH_M + float(ev["g_mps"]) * tk
        states = []
        for L in lens:
            st_k = _fault_at(net, sn, ev, v0, L)
            if st_k is None:                                   # the arc cannot be sustained: it extinguishes
                extinguished_early = True
                break
            states.append(st_k.v_fault)
        if not states:
            states = [res0.v_fault]
        n_f = len(states)
        vf = np.stack(states)                                  # (n, 3, nbus)
    elif arc:
        vf = np.repeat(res0.v_fault[None], n_f, axis=0)
    else:
        vf = np.repeat(res0.v_fault[None], n_f, axis=0)
    v_sel = vf[:, :, ser.sel]
    ih = np.stack([S.head_i012(st, x) for x in vf])
    if sof:
        hv = st.hv[j]
        i_r = float(net["dts"].rating_kva.iloc[j]) / (math.sqrt(3) * 11.0)
        dv_unit = S.response(st, hv, S._balanced(1.0, F.A @ v0[:, hv], math.pi / 2)) * i_r
        dih = S.head_i012(st, dv_unit)
        mag = _inrush(ev, n_f)
        v_sel = v_sel + mag[:, None, None] * dv_unit[:, ser.sel][None]
        ih = ih + mag[:, None] * dih[None]
    ser.add_samples(v_sel, ih, np.repeat(i0[None], n_f, axis=0))
    n_after = F.N_POST
    if t in ("FUSE_DT", "SOF_FUSE"):
        ser.add(n_after, v_off, i0, dead=dead)                 # fuse blown: DT j out for the rest of the record
    elif t == "ARC_SELF":
        ser.add(n_after, v0, i0)
    else:                                                      # SOF_ARC: inrush continues after the arc ends
        n_in = max(0, _n_inrush(ev) - n_f)
        if n_in:
            mag = _inrush(ev, n_in, start=n_f)
            v_s = v0[:, ser.sel][None] + mag[:, None, None] * dv_unit[:, ser.sel][None]
            ih2 = S.head_i012(st, v0)[None] + mag[:, None] * dih[None]
            ser.add_samples(v_s, ih2, np.repeat(i0[None], n_in, axis=0))
        ser.add(n_after, v0, i0)
    out = ser.bursts()
    n = len(next(iter(out.values()))[0])
    for nm, (v, i, _) in out.items():
        assert len(v) == n and np.isfinite(v).all() and np.isfinite(i).all(), nm
    i_head = np.abs(ih @ F.A.T) * S._ib_head(sn)
    facts = {"t_dev_s": float(n_f * SAMPLE_S), "t_relay_s": float(t_rel + relay.breaker_s) if math.isfinite(t_rel)
             else math.inf, "element": element, "n_fault_samples": int(n_f), "n_samples": int(n),
             "i_head_fault_first_a": float(i_head[0].max()), "i_head_fault_last_a": float(i_head[-1].max()),
             "i_relay_phase_a": float(res0.i_head_fault_a.max()), "arc_extinguished_by_length": bool(extinguished_early)}
    return out, facts


def build_newcases(events: pd.DataFrame, net, cache: dict, relay: F.RelaySettings) -> tuple[list[dict], pd.DataFrame]:
    bursts, rows, used = [], [], set()
    step15 = pd.Timedelta(minutes=15)
    for ev in events.sort_values(["step", "offset_s"]).to_dict(orient="records"):
        step = pd.Timestamp(ev["step"])
        out, facts = build_newcase_window(net, cache[step], ev, relay)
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
        t_ev = S._ist_ms(t_sw)
        rows.append({**{k: ev[k] for k in ("event_id", "stype", "dt", "bus", "ftype", "phases", "rf_model", "rf_ohm",
                                           "severity", "k01", "tau_s", "g_mps", "t_dev_s", "offset_s")},
                     "t_dev_drawn_s": float(ev["t_dev_s"]), **{k: v for k, v in facts.items() if k != "t_dev_s"},
                     "t_dev_s": facts["t_dev_s"], "step": step, "t_event_ms": t_ev, "win_start_ms": s_ms,
                     "win_end_ms": s_ms + facts["n_samples"] * F.SAMPLE_MS, "cleared": True})
    return bursts, pd.DataFrame(rows).sort_values("event_id").reset_index(drop=True)


def newcase_labels(table: pd.DataFrame) -> pd.DataFrame:
    """Labels in the shape of ``f1_sets.sotf_labels``; 'clear' = the end of the fault current (t_dev)."""
    from src.analytics import zones as Z
    t = table.set_index("event_id").sort_index()
    out = pd.DataFrame(index=t.index)
    out["kind"] = "newcase"
    out["stype"] = t.stype
    out["ftype"] = t.ftype
    out["phases"] = t.phases
    out["bus"] = t.bus.astype(str)
    out["t_event_ms"] = t.t_event_ms.astype("int64")
    out["win_start_ms"] = t.win_start_ms.astype("int64")
    out["win_end_ms"] = t.win_end_ms.astype("int64")
    out["t_clear_s"] = t.t_dev_s
    out["t_clear_abs_ms"] = (t.t_event_ms + t.t_dev_s * 1000).astype(float)
    out["zone"] = [Z.zone_of_bus(b) for b in out.bus]
    out["t_dev_s"] = t.t_dev_s
    return out


# --------------------------------------------------------------------------------------------------
# G11 duration sweep: the R4 floor (faults shorter than m samples)
# --------------------------------------------------------------------------------------------------

SWEEP_T_DEV_S = (0.01, 0.02, 0.03, 0.05, 0.08)
SWEEP_REPEATS = 4


def draw_duration_sweep(net, busy_windows, rng, first_id: int) -> pd.DataFrame:
    """FUSE_DT and ARC_SELF windows at fixed durations (G11: where R4 persistence loses a short fault)."""
    parts = []
    eid = first_id
    busy = list(busy_windows)
    for td in SWEEP_T_DEV_S:
        d = draw_newcases(net, busy, SWEEP_REPEATS, rng, eid, types=("FUSE_DT", "ARC_SELF"),
                          t_dev_range=(td, td))
        busy += [(S._ist_ms(pd.Timestamp(s) + pd.Timedelta(seconds=float(o)) - pd.Timedelta(seconds=F.PRE_S)),
                  S._ist_ms(pd.Timestamp(s) + pd.Timedelta(seconds=float(o))) + 30_000) for s, o in zip(d.step, d.offset_s)]
        d["sweep_t_dev_s"] = td
        parts.append(d)
        eid += len(d)
    return pd.concat(parts, ignore_index=True)
