"""E1 (paper revision, reviewer comment 5): normal switching events on the v2 feeder, as 10 ms RMS bursts.

Plan: ``results/final/revision/paper_revision_plan.md`` section 4, E1.  The switching windows are
built with the same 10 ms RMS record format and the same meter set as the 400 v2 fault / quiet
events (:mod:`src.data_source.faults`, ``scripts/build_event_records.py``): every physical meter
(feeder head m10 and the 13 DT meters) writes one record per window, starting 0.5 s (50 samples)
before the switching instant.

Physics (RMS envelope, quasi-steady, the same simplifications as the fault model):

- The pre-event state of a window is the v2 cache step (``results/year_2024_v2``: DT loads and the
  OLTC tap, :func:`faults.steps_from_cache`, passed explicitly), solved with ``runpp_3ph``.
- A switching current (motor start, transformer inrush, cold-load pickup, block load) is a current
  drawn at a bus; its effect on every bus voltage and on the feeder-head current is obtained by
  superposition on the sequence impedance matrices of that step (:func:`faults.build_sequence_network`),
  exactly as the fault engine's fault currents are: dV_s = -Z_s[:, k] I_s.  Loads stay out of the
  dV network (constant current during the event; stated, as for the faults).  Checked against a
  full power flow on 2024-06-17 21:45 for a 50 kW + 30 kvar per-phase step at dt_652_1: LV voltage
  within 1.9 V (0.8 % of 250 V) and head current within 1.4 A.
- Capacitor switching and the OLTC tap step change the network itself, so they are solved by a
  full ``runpp_3ph`` with the capacitor out of service / the tap moved one step.
- DT-meter currents: the meter's own load current (from the cache P, Q and the solved LV voltage
  phasor, I = conj(S / V), identical to ``res_trafo_3ph``) plus any switching current drawn on that
  DT's LV side.  Other DTs keep their pre-event current (fault-model convention).

Every parameter range is in :data:`DESIGN` with its source; values without a source are marked
``[our choice]`` and are swept (drawn uniformly per window).  Event ids start at 1001; times never
overlap a fault / quiet window of ``results/faults_2024_v2/fault_events.parquet`` (with a 60 s guard)
or another switching window.  Random stream: ``config.rng('switching.events/v2')``.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import pandapower as pp

from src.data_source import config
from src.data_source import faults as F

STREAM = "switching.events/v2"
FIRST_ID = 1001
TYPES = ("S1_inrush", "S2_motor", "S3_capacitor", "S4_cold_load", "S5_step")
N_PER_TYPE = 60
GUARD_S = 60.0                      # [our choice] minimum gap to any fault/quiet or other switching window
N_PRE, N_POST, N_CAP = F.N_PRE, F.N_POST, F.N_CAP
SAMPLE_S = F.SAMPLE_MS / 1000.0
HEAD_ID = "feeder_head_650"
LV_LL_KV = 0.433                    # DT LV nominal line-to-line voltage of the model (feeder_model)

# --------------------------------------------------------------------------------------------------
# Frozen design: every range with its source (see results/revision/e1/references.md)
# --------------------------------------------------------------------------------------------------
DESIGN = {
    "S1_inrush": {
        "what": "one DT energised from the 11 kV side; its LV meter starts from a dead pre-window and picks "
                "up its own cache load at the first sample; the magnetising inrush is drawn at the DT's 11 kV bus",
        "envelope": "RMS (10 ms) inrush per phase I(t) = s * 25 * I_r,HV * exp(-(t - 0.01 s) / tau), t = end of "
                    "each 10 ms sample; tau = 0.09 / ln(25 / k01) so that I(0.01 s) = 25 s I_r and "
                    "I(0.1 s) = k01 s I_r; event ends when I < 0.05 I_r [our choice]",
        "k_0p01": {"value": 25.0, "source": "Mersen WP-AFN6 (Lang & Komm), 'Transformer Characteristics', p. 3: "
                   "primary device must pass 25 x FLA for 0.01 s, citing IEEE Buff Book (IEEE Std 242) 10.8.3.3"},
        "k01": {"range": [8.0, 12.0], "source": "same passage: 8 to 12 x FLA for 0.1 s (IEEE Buff Book 10.8.3.3)"},
        "tau_check": "implied tau 0.079-0.123 s; NPAG 2011 sec. 16.3, PDF p. 275: time constant 0.1 s (100 kVA) "
                     "to 1.0 s (large unit)",
        "severity_s": {"range": [0.25, 1.0], "source": "[our choice]: 25x / 8-12x are fuse-withstand design points "
                       "(worst case); residual flux and point on wave lower real inrush (NPAG sec. 16.3, p. 274)"},
        "phase_angle": "purely reactive (lagging the bus voltage by 90 deg), balanced over the three phases "
                       "[our choice; NPAG sec. 16.3: inrush is magnetising current; in all phases for 3-ph units]",
        "dt": "uniform over the 13 DTs",
    },
    "S2_motor": {
        "what": "a three-phase induction motor started on one DT's LV side; constant starting current for the "
                "run-up time, then running current",
        "kw": {"range": [15.0, 75.0], "source": "[our choice] (plan E1); ABB solution guide 1SFC100125C0346 PDF "
               "p. 11: some utilities restrict DOL starting at 5.5 kW and above"},
        "starter": {"values": ["DOL", "star-delta"], "p": [0.5, 0.5], "source": "[our choice] share; star-delta "
                    "line current = 1/3 of DOL: NPAG sec. 19.4, PDF p. 353"},
        "k_dol": {"range": [4.0, 8.0], "source": "NPAG sec. 19.4, PDF p. 353: DOL starting current 4-8 x FLC; "
                  "current assumed constant during the start (same page)"},
        "pf_start": {"range": [0.2, 0.5], "source": "[our choice] (no locked-rotor power factor in the reference "
                     "library)"},
        "t_run_s": {"range": [2.0, 10.0], "source": "[our choice] (plan E1); NPAG Table 19.2, PDF p. 362 example: "
                    "4 s at 100 % voltage, 5.5 s at 80 %"},
        "flc": "I_FL = P / (sqrt(3) * 0.433 kV * eta_pf), eta_pf = 0.8 [our choice]; running pf 0.85 [our choice]",
        "dt": "uniform over the 13 DTs",
    },
    "S3_capacitor": {
        "what": "Cap_675 (0.6 Mvar) or Cap_611 (0.1 Mvar), switched off (cap in -> out) or on (out -> in), "
                "full power flow for both states",
        "cap": {"values": ["Cap_675", "Cap_611"], "p": [0.5, 0.5]},
        "op": {"values": ["on", "off"], "p": [0.5, 0.5]},
        "overshoot_o": {"range": [0.0, 0.2], "source": "EPRI PQ event 1017221 p. 1: energising an isolated bank "
                        "gives a voltage transient of at most two per unit (instantaneous); the first 10 ms RMS "
                        "sample of every meter is multiplied by (1 + o) on energising [our choice mapping; plan: "
                        "swept across 110 %]"},
        "k_cap": {"range": [1.0, 20.0], "source": "NPAG sec. 18.11.3, PDF p. 343: switch-on inrush can reach peak "
                  "values of around 20 x normal current; the first 10 ms RMS head current on energising = "
                  "|I_head| + k_cap * I_cap,rated per phase [our choice mapping]"},
    },
    "S4_cold_load": {
        "what": "feeder re-energised after an outage: all DT meters dead in the pre-window, the head meter shows "
                "the no-load bus voltage and 0 A; at the first sample every DT load picks up at m x its cache "
                "load, constant for the 60 s record (cap, no post samples)",
        "m": {"range": [1.28, 3.50], "source": "Bu, Dehghanpour, Wang, Yuan, IEEE Trans. Power Syst. 34(6) 2019 "
              "(arXiv 1810.05734v2) Table II: feeder CLPU demand ratio 1.28-3.50 over 19 real outages of "
              "33-136 min (three estimators)"},
        "decay": "none within 60 s [our choice]; Bu et al. Fig. 5 shows the overshoot over hours",
    },
    "S5_step": {
        "what": "OLTC tap step or block-load step, half each",
        "tap": {"step_pct": 1.25, "source": "GETCO/E/TS-XMER/R13 data sheet A1 item 12, p. 28 (1.25 % step); "
                "model OLTC src/data_source/oltc.py; direction +1/-1 uniform, reversed at a tap limit"},
        "block": {"what": "one LV circuit of a DT re-energised: share sh = 1 / (circuits of that DT, "
                  "config/lv_devices_v2.csv) [our choice: equal shares]; pre-window DT current (1 - sh) I, "
                  "after the step (1 - sh + sh m) I", "m": "same range as S4 (Bu et al. 2019)",
                  "dt": "uniform over the 13 DTs"},
    },
    "record": {"pre_samples": N_PRE, "post_samples": N_POST, "cap_samples": N_CAP,
               "S1": "50 + inrush samples + 100", "S2": "50 + run-up + 100", "S3": "50 + 100",
               "S4": "50 + 6000 (cap)", "S5": "50 + 100",
               "meters": "all 14 physical meters write a record for every window [our choice, conservative]"},
    "times": {"rule": "step uniform over the 2024 15-min steps + offset uniform 0-900 s (0.01 s); redrawn while "
                      "the window +/- 60 s overlaps a fault/quiet window or an earlier switching window"},
    "split": {"rule": "per type, the stream permutes the 60 ids; the first 30 are 'tune', the rest 'test'"},
}


def lv_circuits(path: Path) -> dict[str, int]:
    d = pd.read_csv(path)
    return d[d.kind == "circuit"].groupby("dt").size().astype(int).to_dict()


def n_samples(ev) -> int:
    """Record length of a drawn window (rules in DESIGN['record'])."""
    t = ev["stype"]
    if t == "S1_inrush":
        t_end = 0.01 + ev["tau_s"] * math.log(ev["severity"] * 25.0 / 0.05)
        return N_PRE + int(math.ceil(round(t_end / SAMPLE_S, 6))) + N_POST
    if t == "S2_motor":
        return N_PRE + int(round(ev["t_run_s"] / SAMPLE_S)) + N_POST
    if t == "S4_cold_load":
        return N_PRE + N_CAP
    return N_PRE + N_POST


def _ist_ms(ts) -> int:
    return int(pd.Timestamp(ts).tz_localize("Asia/Kolkata").value // 1_000_000)


def draw_events(dt_names: list[str], circuits: dict[str, int], fault_labels: pd.DataFrame,
                rng: Optional[np.random.Generator] = None) -> pd.DataFrame:
    """The pre-registered switching set (DESIGN).  ``fault_labels``: win_start_ms / win_end_ms of the
    400 fault and quiet windows (``evaluate.load_labels`` on the v2 file)."""
    rng = config.rng(STREAM) if rng is None else rng
    steps = pd.date_range(f"{config.SIMULATION_YEAR}-01-01", f"{config.SIMULATION_YEAR}-12-31 23:45",
                          freq=config.SIMULATION_FREQ)
    busy = [(int(a), int(b)) for a, b in zip(fault_labels.win_start_ms, fault_labels.win_end_ms)]
    g = int(GUARD_S * 1000)
    rows = []
    eid = FIRST_ID
    for stype in TYPES:
        for i in range(N_PER_TYPE):
            ev = {"event_id": eid, "stype": stype, "sub": "", "dt": "", "cap": "", "op": "",
                  "severity": np.nan, "k01": np.nan, "tau_s": np.nan, "kw": np.nan, "starter": "",
                  "k_start": np.nan, "pf_start": np.nan, "t_run_s": np.nan, "overshoot_o": np.nan,
                  "k_cap": np.nan, "m": np.nan, "tap_dir": 0, "share": np.nan}
            if stype == "S1_inrush":
                ev["sub"] = "inrush"
                ev["dt"] = str(rng.choice(dt_names))
                ev["k01"] = float(np.round(rng.uniform(8.0, 12.0), 3))
                ev["severity"] = float(np.round(rng.uniform(0.25, 1.0), 3))
                ev["tau_s"] = 0.09 / math.log(25.0 / ev["k01"])
            elif stype == "S2_motor":
                ev["dt"] = str(rng.choice(dt_names))
                ev["kw"] = float(np.round(rng.uniform(15.0, 75.0), 2))
                ev["starter"] = str(rng.choice(["DOL", "star-delta"]))
                ev["sub"] = ev["starter"]
                k = float(np.round(rng.uniform(4.0, 8.0), 3))
                ev["k_start"] = k if ev["starter"] == "DOL" else k / 3.0
                ev["pf_start"] = float(np.round(rng.uniform(0.2, 0.5), 3))
                ev["t_run_s"] = float(np.round(rng.uniform(2.0, 10.0), 2))
            elif stype == "S3_capacitor":
                ev["cap"] = str(rng.choice(["Cap_675", "Cap_611"]))
                ev["op"] = str(rng.choice(["on", "off"]))
                ev["sub"] = f"{ev['cap']}_{ev['op']}"
                ev["overshoot_o"] = float(np.round(rng.uniform(0.0, 0.2), 4))
                ev["k_cap"] = float(np.round(rng.uniform(1.0, 20.0), 3))
            elif stype == "S4_cold_load":
                ev["sub"] = "cold_load"
                ev["m"] = float(np.round(rng.uniform(1.28, 3.50), 3))
            else:
                ev["sub"] = "tap" if i % 2 == 0 else "block"
                if ev["sub"] == "tap":
                    ev["tap_dir"] = int(rng.choice([-1, 1]))
                else:
                    ev["dt"] = str(rng.choice(dt_names))
                    ev["share"] = 1.0 / circuits[ev["dt"]]
                    ev["m"] = float(np.round(rng.uniform(1.28, 3.50), 3))
            ev["n_samples"] = n_samples(ev)
            while True:
                step = steps[int(rng.integers(len(steps)))]
                off = float(np.round(rng.uniform(0, 900), 2))
                t_ev = step + pd.Timedelta(seconds=off)
                s = _ist_ms(t_ev - pd.Timedelta(seconds=F.PRE_S))
                e = s + ev["n_samples"] * F.SAMPLE_MS
                if all(e + g < a or s - g > b for a, b in busy):
                    break
            busy.append((s, e))
            ev.update({"step": step, "offset_s": off, "win_start_ms": s, "win_end_ms": e})
            rows.append(ev)
            eid += 1
    df = pd.DataFrame(rows)
    df["half"] = ""
    for stype in TYPES:
        ids = df.event_id[df.stype == stype].to_numpy()
        perm = rng.permutation(ids)
        df.loc[df.event_id.isin(perm[: len(ids) // 2]), "half"] = "tune"
        df.loc[df.event_id.isin(perm[len(ids) // 2:]), "half"] = "test"
    return df


def labels_frame(events: pd.DataFrame) -> pd.DataFrame:
    """Label rows of the switching windows in the shape of ``evaluate.load_labels`` (own rows, ids >= 1001)."""
    ev = events.set_index("event_id").sort_index()
    out = pd.DataFrame(index=ev.index)
    out["kind"] = "switching"
    out["stype"] = ev.stype
    out["sub"] = ev["sub"]
    out["half"] = ev.half
    out["t_event_ms"] = [_ist_ms(pd.Timestamp(s) + pd.Timedelta(seconds=float(o)))
                         for s, o in zip(ev.step, ev.offset_s)]
    out["win_start_ms"] = ev.win_start_ms.astype("int64")
    out["win_end_ms"] = ev.win_end_ms.astype("int64")
    return out


# --------------------------------------------------------------------------------------------------
# Network state and superposition
# --------------------------------------------------------------------------------------------------

@dataclass
class State:
    net: object
    sn: F.SequenceNetwork
    v012: np.ndarray             # (3, n_ppci) pu
    i_dt: np.ndarray             # (13, 3) complex A, DT LV load current phasors
    lv: list                     # ppci index of each DT LV bus
    hv: list                     # ppci index of each DT HV bus
    b650: int
    names: list


def _ib_head(sn) -> float:
    return math.sqrt(3) * sn.base_mva / sn.head_vn_kv * 1e3


def _vb(sn, k) -> float:
    return sn.vn_kv[k] * 1e3 / math.sqrt(3)


def solve_state(net, p_kw, q_kvar, tap) -> State:
    F.set_prefault(net, p_kw, q_kvar, tap)
    return state_of(net, p_kw, q_kvar)


def state_of(net, p_kw, q_kvar) -> State:
    """State of a solved network: sequence matrices, voltages, DT load current phasors."""
    sn = F.build_sequence_network(net)
    v = F.prefault_v012(net, sn)
    d = net["dts"]
    lv = [int(sn.lookup[int(b)]) for b in d.lv_bus]
    hv = [int(sn.lookup[int(b)]) for b in d.hv_bus]
    i_dt = np.zeros((len(d), 3), complex)
    for j, k in enumerate(lv):
        vph = (F.A @ v[:, k]) * _vb(sn, k)
        s = (np.asarray(p_kw, float)[j] + 1j * np.asarray(q_kvar, float)[j]) * 1e3
        i_dt[j] = np.conj(s / vph)
    b650 = int(sn.lookup[int(net.bus.index[net.bus.name == "650"][0])])
    return State(net, sn, v, i_dt, lv, hv, b650, list(d.name))


def response(st: State, k: int, i_abc_a: np.ndarray) -> np.ndarray:
    """dV012 (3, n_ppci) for phase currents ``i_abc_a`` (A phasors) drawn out of the network at ppci bus k."""
    ipu = np.asarray(i_abc_a, complex) / (st.sn.i_base_ka(k) * 1e3)
    i012 = F.A_INV @ ipu
    return np.array([-st.sn.z[s][:, k] * i012[s] for s in range(3)])


def head_i012(st: State, v012: np.ndarray) -> np.ndarray:
    return np.array([st.sn.yf[s][st.sn.head_branch] @ v012[s] for s in range(3)]).ravel()


def _balanced(mag: float, v_ph: np.ndarray, lag_rad: float) -> np.ndarray:
    """Balanced phase currents of magnitude ``mag`` lagging each phase voltage by ``lag_rad``."""
    return mag * np.exp(1j * (np.angle(v_ph) - lag_rad))


class Series:
    """Samples of one window: bus voltages (selected buses), head current and DT currents, as
    piecewise blocks of (count, v012_sel, ihead012, idt_abc, dt_dead, head_open)."""

    def __init__(self, st: State):
        self.st = st
        self.sel = [st.b650] + st.lv
        self.blocks = []

    def add(self, n: int, v012: np.ndarray, i_dt: np.ndarray, dead=None, head_open=False, ihead=None):
        v_sel = v012[:, self.sel]
        ih = head_i012(self.st, v012) if ihead is None else ihead
        dead = np.zeros(len(self.st.lv), bool) if dead is None else np.asarray(dead, bool)
        self.blocks.append((int(n), v_sel, ih, np.asarray(i_dt, complex), dead, bool(head_open)))

    def add_samples(self, v_sel: np.ndarray, ihead: np.ndarray, i_dt: np.ndarray, dead=None):
        """Per-sample block: v_sel (n, 3, nsel), ihead (n, 3), i_dt (n, 13, 3)."""
        dead = np.zeros(len(self.st.lv), bool) if dead is None else np.asarray(dead, bool)
        self.blocks.append(("samples", v_sel, ihead, i_dt, dead, False))

    def bursts(self) -> dict:
        """{load_id: (v (n,3) V, i (n,3) A, v_base_ln_v)} for the 14 physical meters."""
        st = self.st
        vbs = [_vb(st.sn, k) for k in self.sel]
        ib = _ib_head(st.sn)
        vs, is_ = {n: [] for n in [HEAD_ID] + st.names}, {n: [] for n in [HEAD_ID] + st.names}
        for b in self.blocks:
            if b[0] == "samples":
                _, v_sel, ih, idt, dead, _ = b
                vph = np.einsum("pq,nqb->npb", F.A, v_sel)          # (n, 3 phases, nsel)
                vh = np.abs(vph[:, :, 0]) * vbs[0]
                ihm = np.abs(ih @ F.A.T) * ib
                vs[HEAD_ID].append(vh)
                is_[HEAD_ID].append(ihm)
                for j, nm in enumerate(st.names):
                    if dead[j]:
                        vs[nm].append(np.zeros_like(vh))
                        is_[nm].append(np.zeros_like(vh))
                    else:
                        vs[nm].append(np.abs(vph[:, :, j + 1]) * vbs[j + 1])
                        is_[nm].append(np.abs(idt[:, j, :]))
                continue
            n, v_sel, ih, idt, dead, head_open = b
            vph = F.A @ v_sel                                        # (3 phases, nsel)
            vh = np.abs(vph[:, 0]) * vbs[0]
            ihm = np.zeros(3) if head_open else np.abs(F.A @ ih) * ib
            vs[HEAD_ID].append(np.tile(vh, (n, 1)))
            is_[HEAD_ID].append(np.tile(ihm, (n, 1)))
            for j, nm in enumerate(st.names):
                if dead[j]:
                    vs[nm].append(np.zeros((n, 3)))
                    is_[nm].append(np.zeros((n, 3)))
                else:
                    vs[nm].append(np.tile(np.abs(vph[:, j + 1]) * vbs[j + 1], (n, 1)))
                    is_[nm].append(np.tile(np.abs(idt[j]), (n, 1)))
        out = {}
        for nm in vs:
            vb = vbs[0] if nm == HEAD_ID else vbs[1 + st.names.index(nm)]
            out[nm] = (np.vstack(vs[nm]), np.vstack(is_[nm]), vb)
        return out


def _with_net_change(net, p_kw, q_kvar, change) -> State:
    """Solve a copy of the solved network after ``change(net_copy)`` (capacitor out, tap moved)."""
    n2 = copy.deepcopy(net)
    change(n2)
    pp.runpp_3ph(n2)
    return state_of(n2, p_kw, q_kvar)


def build_window(net, cache_entry, ev) -> dict:
    """Bursts of one switching window (DESIGN), ``ev`` a row of :func:`draw_events`."""
    p, q, tap = cache_entry
    st = solve_state(net, p, q, tap)
    ser = Series(st)
    names = st.names
    t = ev["stype"]
    v0, i0 = st.v012, st.i_dt
    if t == "S1_inrush":
        j = names.index(ev["dt"])
        lv, hv = st.lv[j], st.hv[j]
        v_off = v0 + response(st, lv, -i0[j])                      # DT j and its load out
        dead = np.zeros(len(names), bool)
        dead[j] = True
        ser.add(N_PRE, v_off, i0, dead=dead)
        n_ev = ev["n_samples"] - N_PRE - N_POST
        tk = (np.arange(n_ev) + 1) * SAMPLE_S
        mag = ev["severity"] * 25.0 * np.exp(-(tk - 0.01) / ev["tau_s"])     # multiples of I_r,HV
        rating = float(net["dts"].rating_kva.iloc[j])
        i_r = rating / (math.sqrt(3) * 11.0)                       # A at 11 kV
        unit = _balanced(1.0, F.A @ v0[:, hv], math.pi / 2)        # 1 A per phase, 90 deg lagging
        dv_unit = response(st, hv, unit)
        dih = head_i012(st, dv_unit)
        c = mag * i_r
        v_sel = v0[:, ser.sel][None] + c[:, None, None] * dv_unit[:, ser.sel][None]
        ih = head_i012(st, v0)[None] + c[:, None] * dih[None]
        ser.add_samples(v_sel, ih, np.repeat(i0[None], n_ev, axis=0))
        ser.add(N_POST, v0, i0)
    elif t == "S2_motor":
        j = names.index(ev["dt"])
        lv = st.lv[j]
        v_ph = (F.A @ v0[:, lv])
        i_fl = ev["kw"] / (math.sqrt(3) * LV_LL_KV * 0.8)          # A
        i_st = _balanced(ev["k_start"] * i_fl, v_ph, math.acos(ev["pf_start"]))
        i_run = _balanced(i_fl, v_ph, math.acos(0.85))
        ser.add(N_PRE, v0, i0)
        n_ev = ev["n_samples"] - N_PRE - N_POST
        i_s = i0.copy()
        i_s[j] = i0[j] + i_st
        ser.add(n_ev, v0 + response(st, lv, i_st), i_s)
        i_r = i0.copy()
        i_r[j] = i0[j] + i_run
        ser.add(N_POST, v0 + response(st, lv, i_run), i_r)
    elif t == "S3_capacitor":
        idx = int(net.shunt.index[net.shunt.name == ev["cap"]][0])

        def off(n2):
            n2.shunt.at[idx, "in_service"] = False
        st_off = _with_net_change(net, p, q, off)
        q_cap = float(-net.shunt.at[idx, "q_mvar"])
        i_cap = q_cap * 1e3 / (math.sqrt(3) * float(net.shunt.at[idx, "vn_kv"]))   # A per phase, rated
        if ev["op"] == "off":
            ser.add(N_PRE, v0, i0)
            ser.add(N_POST, st_off.v012, st_off.i_dt, ihead=head_i012(st, st_off.v012))
        else:
            ser.add(N_PRE, st_off.v012, st_off.i_dt, ihead=head_i012(st, st_off.v012))
            # first post sample: voltage overshoot (all meters) and capacitor inrush at the head
            o, k = ev["overshoot_o"], ev["k_cap"]
            # Correction after results (review of cp2): head_i012 is per unit; the cp1 code added the
            # per-unit head current to k*I_cap in A, which lost the head load current.  Both terms in A.
            ib = _ib_head(st.sn)
            i_ph = F.A @ head_i012(st, v0)                               # per unit, phases a, b, c
            mag_head = np.abs(i_ph) * ib + k * i_cap                     # A per phase
            ih_first = F.A_INV @ (mag_head * np.exp(1j * np.angle(i_ph))) / ib
            ser.add(1, v0 * (1.0 + o), i0, ihead=ih_first)
            ser.add(N_POST - 1, v0, i0)
    elif t == "S4_cold_load":
        m = ev["m"]
        dv_all = sum(response(st, st.lv[j], i0[j]) for j in range(len(names)))   # voltage change of drawing all loads
        v_noload = v0 - dv_all
        ser.add(N_PRE, v_noload, i0, dead=np.ones(len(names), bool), head_open=True)
        ser.add(N_CAP, v0 + (m - 1.0) * dv_all, m * i0)
    else:
        if ev["sub"] == "tap":
            t_id = int(net["oltc"].trafo.iloc[0])
            pos = float(net.trafo.at[t_id, "tap_pos"])
            lo, hi = float(net.trafo.at[t_id, "tap_min"]), float(net.trafo.at[t_id, "tap_max"])
            d = int(ev["tap_dir"])
            if not lo <= pos + d <= hi:
                d = -d

            def move(n2):
                n2.trafo.at[t_id, "tap_pos"] = pos + d
            st_t = _with_net_change(net, p, q, move)
            ser.add(N_PRE, v0, i0)
            ser.add(N_POST, st_t.v012, st_t.i_dt, ihead=head_i012(st, st_t.v012))
        else:
            j = names.index(ev["dt"])
            sh, m = ev["share"], ev["m"]
            i_pre = i0.copy()
            i_pre[j] = (1.0 - sh) * i0[j]
            i_post = i0.copy()
            i_post[j] = (1.0 - sh + sh * m) * i0[j]
            ser.add(N_PRE, v0 + response(st, st.lv[j], -sh * i0[j]), i_pre)
            ser.add(N_POST, v0 + response(st, st.lv[j], (m - 1.0) * sh * i0[j]), i_post)
    out = ser.bursts()
    for nm, (v, i, _) in out.items():
        assert len(v) == ev["n_samples"], (nm, len(v), ev["n_samples"])
        assert np.isfinite(v).all() and np.isfinite(i).all()
    return out
