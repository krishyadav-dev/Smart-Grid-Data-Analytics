"""
Phase 3 design gate (LV overlay): pillar mapping, fuse selectivity from the IS 13703 gates, and the
feeder-head relay check for LV faults.  Computes only; builds nothing that later phases read.

Writes ``results/final/phase3_gate.json``.  Reuses, unchanged: ``faults.build_sequence_network``,
``simulate_fault``, ``relay_operate``, ``step_from_cache``, ``set_prefault`` and ``config/relay.yaml``.

Sources (page numbers are PDF pages, read from the page images 2026-12-01):
- BSES GN101-03-SP-17-01 Cl. 4, p. 4 (pillar types); Cl. 5.21, p. 5 (8-way bus: removable link in the middle of
  every phase and neutral bar "to adapt two incomers from separate source").
- IS 13703 (Part 1):1993 Tables II, III, VI, pp. 20, 21, 28 (``config/lv_fuses_is13703.yaml``).
- NPAG section 9.12.2 and 9.12.3, p. 141: fuse-to-fuse "rating ratio greater than two" (generally, by tests);
  fuse-to-relay grading margin >= 0.4 s fixed, or t' = 0.4 t + 0.15 s (Eq. 9.4), t the fuse operating time.
- IS 1180 4.5 %, Dyn11: the DT model of ``stage_b`` (unchanged).

Usage:  venv\\Scripts\\python scripts\\lv_overlay_gate.py
"""

from __future__ import annotations

import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pandapower as pp
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_source import faults as F  # noqa: E402
from src.data_source.feeder_model import build_network  # noqa: E402

V2 = ROOT / "results" / "year_2024_v2"
OUT = ROOT / "results" / "final" / "phase3_gate.json"
V_LV_KV = 0.433                                   # IS 1180 no-load LV (stage_b.DT_LV_KV)

# BSES GN101-03-SP-17-01 Cl. 4 (PDF p. 4): incomers and outgoing TP fuses, A
PILLARS = {
    "C-1": {"incomers": [250], "outgoing": [100] * 5 + [250]},
    "B-1": {"incomers": [400], "outgoing": [250] * 4},
    "A-1": {"incomers": [400, 400], "outgoing": [250] * 6},
}


def rated_lv_current_a(kva: float) -> float:
    return kva / (math.sqrt(3) * V_LV_KV)


def pillar_choice(i_a: float, max_pillars: int = 4) -> dict:
    """Owner's rule: the smallest single pillar type whose total incomer rating >= i_a; only if none fits, the
    combination with the smallest total incomer rating (ties: fewer pillars, then fewer outgoing circuits).
    Also returns the fewest-pillar alternative (for the owner)."""
    singles = sorted((sum(PILLARS[p]["incomers"]), 1, len(PILLARS[p]["outgoing"]), (p,))
                     for p in PILLARS if sum(PILLARS[p]["incomers"]) >= i_a)
    combos = []
    for n in range(1, max_pillars + 1):
        for c in itertools.combinations_with_replacement(sorted(PILLARS), n):
            tot = sum(sum(PILLARS[p]["incomers"]) for p in c)
            if tot >= i_a:
                n_out = sum(len(PILLARS[p]["outgoing"]) for p in c)
                combos.append((tot, n, n_out, c))
    rule = singles[0] if singles else min(combos)
    fewest = min(combos, key=lambda x: (x[1], x[0], x[2]))
    fmt = lambda x: {"pillars": list(x[3]), "incomer_total_a": x[0], "n_pillars": x[1], "n_circuits": x[2]}
    return {"rule": fmt(rule), "fewest_pillars": fmt(fewest)}


def fuse_time_bound(f: dict, rating: int, i_a: float) -> dict:
    """Upper bound on the fuse's pre-arcing / operating time at current i_a from the 1993 gates alone."""
    g = f["gates_a"][rating]
    i2t_max = f["prearc_i2t_0p01s_ka2s"][rating]["max"] * 1e3
    i_0p01 = math.sqrt(i2t_max / 0.01)              # above this, pre-arcing <= 0.01 s (Table VI, monotone curve)
    if i_a >= i_0p01:
        return {"bound": "pre-arcing <= 0.01 s", "t_s": 0.01, "kind": "pre-arcing", "i_0p01s_a": i_0p01}
    if i_a >= g["imax_0p1s"]:
        return {"bound": "pre-arcing <= 0.1 s", "t_s": 0.1, "kind": "pre-arcing", "i_0p01s_a": i_0p01}
    if i_a >= g["imax_5s"]:
        return {"bound": "operating <= 5 s", "t_s": 5.0, "kind": "operating", "i_0p01s_a": i_0p01}
    return {"bound": "not bounded by the gates", "t_s": None, "kind": None, "i_0p01s_a": i_0p01}


def selectivity(f: dict, down: int, up: int, i_a: float) -> dict:
    """What the 1993 gates prove for a downstream link ``down`` in series with ``up`` at current i_a."""
    gd, gu = f["gates_a"][down], f["gates_a"][up]
    out = {"down_a": down, "up_a": up, "ratio": up / down, "i_a": i_a}
    w_long = (gd["imax_5s"], gu["imin_10s"])        # down operates <= 5 s and up pre-arcs >= 10 s
    w_01 = (gd["imax_0p1s"], gu["imin_0p1s"])       # down pre-arcs <= 0.1 s and up pre-arcs >= 0.1 s
    out["window_5s_10s_a"] = list(w_long) if w_long[0] <= w_long[1] else None
    out["window_0p1s_a"] = list(w_01) if w_01[0] <= w_01[1] else None
    if out["window_5s_10s_a"] and w_long[0] <= i_a <= w_long[1]:
        out["verdict_at_i"] = "proven (5 s / 10 s gates)"
    elif out["window_0p1s_a"] and w_01[0] <= i_a <= w_01[1] and w_01[0] < w_01[1]:
        out["verdict_at_i"] = "pre-arcing only (0.1 s gates); arcing time of the downstream link not in the folder"
    elif i_a > gu["imin_0p1s"]:
        out["verdict_at_i"] = ("not provable: sub-0.1 s region needs the downstream OPERATING I2t "
                               "(IS 13703-1 Cl. 3.9, 7.7: later Parts; Part 2/Sec 1 Cl. 7.7: aM only)")
    else:
        out["verdict_at_i"] = "not provable from the gates"
    pd_, pu = f["prearc_i2t_0p01s_ka2s"][down], f["prearc_i2t_0p01s_ka2s"][up]
    out["prearc_i2t_down_max_vs_up_min_ka2s"] = [pd_["max"], pu["min"]]
    out["npag_ratio_gt_2"] = up / down > 2.0
    return out


def peak_and_light_steps() -> dict:
    f = pd.read_parquet(V2 / "meter_frame_true.parquet", columns=["timestamp", "load_id", "load_current_a"],
                        filters=[("load_id", "==", "feeder_head_650")])
    s = f.groupby("timestamp").load_current_a.max()
    return {"peak": (s.idxmax(), float(s.max())), "light": (s.idxmin(), float(s.min()))}


def lv_fault_table(net, relay: F.RelaySettings, label: str) -> list[dict]:
    sn = F.build_sequence_network(net)
    v_pre = F.prefault_v012(net, sn)
    rows = []
    for d in net["dts"].itertuples():
        bus = str(net.bus.at[int(d.lv_bus), "name"])
        for ftype, choices in (("3PH", ["abc"]), ("LL", ["ab", "bc", "ca"]), ("SLG", ["a", "b", "c"])):
            best = None
            for ph in choices:
                r = F.simulate_fault(net, sn, bus, ftype, ph, 0.0, v_pre)
                t, el = F.relay_operate(relay, float(r.i_head_fault_a.max()), r.i_head_residual_a)
                cand = {"state": label, "dt": d.name, "rating_kva": int(d.rating_kva), "lv_bus": bus,
                        "ftype": ftype, "phases": ph, "i_lv_fault_ka": float(r.i_fault_ka.max()),
                        "i_head_pre_max_a": float(r.i_head_pre_a.max()),
                        "i_head_fault_a": [round(float(x), 2) for x in r.i_head_fault_a],
                        "i_head_fault_max_a": float(r.i_head_fault_a.max()),
                        "i_head_residual_a": r.i_head_residual_a,
                        "relay_ratio": float(r.i_head_fault_a.max()) / relay.is_a,
                        "t_relay_s": t, "element": el}
                if best is None or t < best["t_relay_s"]:
                    best = cand
            rows.append(best)
    return rows


# ----------------------------------------------------------------------------------------------------------------
# Gate addendum (owner decision 2026-12-01, item 1): Siemens 3NA gG data as representative IS 13703 links
# ----------------------------------------------------------------------------------------------------------------

ADD_OUT = ROOT / "results" / "final" / "phase3_gate_addendum.json"
VOLT = {"SLG": "v230", "LL": "v400", "3PH": "v400"}       # fault driving voltage: L-N 230 V, L-L / 3PH 400 V
PAIRS = {"C-1 out100/in250": (100, 250), "C-1 out250/in250": (250, 250), "B-1 / A-1 section out250/in400": (250, 400)}


class Link:
    """Bounds on one Siemens link's virtual pre-arcing time from the I2t table and the traced curve."""

    def __init__(self, rating: int, sie: dict, readings: dict):
        d = sie["links"][rating]
        self.rating = rating
        self.i2t_s1, self.i2t_s4 = d["i2t_prearc_a2s"]["t_1ms"], d["i2t_prearc_a2s"]["t_4ms"]
        self.i2t_a = d["i2t_total_a2s"]
        self.i_1ms = math.sqrt(self.i2t_s1 / 0.001)          # above: pre-arcing <= 1 ms (monotone curve)
        self.i_4ms = math.sqrt(self.i2t_s4 / 0.004)          # above: pre-arcing <= 4 ms
        r = readings.get(str(rating))
        self.pts = sorted((float(i), t) for i, t in r["pre_arcing_s"].items() if r["valid"][i]) if r else []

    def t_upper(self, i: float) -> tuple[float | None, str]:
        """Upper bound on the pre-arcing time at current i (nominal curve)."""
        if i >= self.i_1ms:
            return 0.001, "table: I >= I(1 ms)"
        if i >= self.i_4ms:
            return 0.004, "table: I >= I(4 ms)"
        below = [(c, t) for c, t in self.pts if c <= i]
        if below:
            c, t = below[-1]
            return t, f"curve reading at {c:.0f} A (monotone bound)"
        return None, "no bound"

    def t_lower(self, i: float) -> tuple[float, str]:
        """Lower bound on the pre-arcing time at current i: the curve reading at the next higher current, and
        never below I2t_s(1 ms) / I^2 (the pre-arcing I2t is smallest at the shortest times)."""
        floor = self.i2t_s1 / i ** 2
        above = [(c, t) for c, t in self.pts if c >= i]
        if above and above[0][1] > floor:
            return above[0][1], f"curve reading at {above[0][0]:.0f} A (monotone bound)"
        return floor, "table: I2t_s(1 ms) / I^2"

    def prearc_i2t_upper(self, i: float) -> float | None:
        t, _ = self.t_upper(i)
        if t is None:
            return None
        return min(i ** 2 * t, self.i2t_s4) if t <= 0.004 else i ** 2 * t


def addendum() -> int:
    sie = yaml.safe_load((ROOT / "config" / "lv_fuses_siemens.yaml").read_text(encoding="utf-8"))
    rd = json.loads((ROOT / "results" / "final" / "phase3" / "fuse_curve_readings.json").read_text(encoding="utf-8"))
    gate = json.loads(OUT.read_text(encoding="utf-8"))
    tol = 1.0 + float(sie["current_tolerance"])
    links = {r: Link(r, sie, rd) for r in (100, 250, 400)}

    # 1. generic I2t selectivity (table values only): downstream total clearing <= upstream minimum pre-arcing
    generic = {}
    for name, (d, u) in PAIRS.items():
        for v in ("v230", "v400"):
            a, b = links[d].i2t_a[v], links[u].i2t_s1
            generic[f"{name} @{v}"] = {"down_total_i2t": a, "up_prearc_i2t_min": b, "ratio_up_over_down": b / a,
                                       "proven": a <= b}

    # 2. at the modelled currents (every DT, state and fault type whose pillar holds the pair)
    pillars_of = {m["dt"]: m["choice_rule"]["pillars"] for m in gate["mapping"]}
    has_pair = {"C-1 out100/in250": "C-1", "C-1 out250/in250": "C-1", "B-1 / A-1 section out250/in400": ("B-1", "A-1")}
    at_current = []
    for r in gate["lv_faults"]:
        i = r["i_lv_fault_ka"] * 1e3
        v = VOLT[r["ftype"]]
        for name, (d, u) in PAIRS.items():
            want = has_pair[name]
            if not any(p in (want if isinstance(want, tuple) else (want,)) for p in pillars_of[r["dt"]]):
                continue
            pre = links[d].prearc_i2t_upper(i / tol)           # slow downstream link: curve read at I / 1.05
            down = None if pre is None else pre * tol ** 2 + (links[d].i2t_a[v] - links[d].i2t_s1)
            tl, how = links[u].t_lower(i * tol)                 # fast upstream link: curve read at 1.05 I
            up = max(links[u].i2t_s1, i ** 2 * tl * 1.0)
            at_current.append({"pair": name, "dt": r["dt"], "state": r["state"], "ftype": r["ftype"], "voltage": v,
                               "i_a": i, "down_total_i2t_upper": down, "up_prearc_i2t_lower": up,
                               "up_bound": how, "selective": down is not None and down <= up})
    verdict = {}
    for name in PAIRS:
        for v in ("v230", "v400"):
            rows = [a for a in at_current if a["pair"] == name and a["voltage"] == v]
            gen = generic[f"{name} @{v}"]["proven"]
            atc = bool(rows) and all(a["selective"] for a in rows)
            verdict[f"{name} @{v}"] = {
                "generic_i2t_proven": gen, "at_modelled_currents_proven": atc,
                "n_cases": len(rows), "n_selective": sum(a["selective"] for a in rows),
                "proven": gen and atc,
                "p_upstream_nominal": 0.0 if (gen and atc) else (0.5 if PAIRS[name][0] == PAIRS[name][1] else 0.1)}

    # 3. relay against fuse total clearing (NPAG 9.12.3, PDF p. 141)
    coord = []
    fuses_of = {m["dt"]: sorted({x for p in m["choice_rule"]["pillars"]
                                 for x in PILLARS[p]["incomers"] + PILLARS[p]["outgoing"]}) for m in gate["mapping"]}
    for r in gate["lv_faults"]:
        i, v = r["i_lv_fault_ka"] * 1e3, VOLT[r["ftype"]]
        for rating in fuses_of[r["dt"]]:
            lk = links[rating]
            tp, how = lk.t_upper(i / tol)
            t_arc_v = (lk.i2t_a[v] - lk.i2t_s1) / i ** 2       # virtual arcing time from the table I2t
            row = {"dt": r["dt"], "state": r["state"], "ftype": r["ftype"], "fuse_a": rating, "i_a": i,
                   "t_relay_s": r["t_relay_s"], "t_prearc_upper_s": tp, "prearc_bound": how,
                   "t_arc_virtual_s": t_arc_v}
            if tp is None:
                row.update(t_clear_s=None, slack_fixed_s=None, slack_eq94_s=None, status="no fuse bound")
            elif not math.isfinite(r["t_relay_s"]):
                row.update(t_clear_s=tp + t_arc_v, slack_fixed_s=math.inf, slack_eq94_s=math.inf,
                           status="relay does not pick up")
            else:
                tc = tp + t_arc_v
                sf = r["t_relay_s"] - tc - 0.4
                se = r["t_relay_s"] - tc - (0.4 * tc + 0.15)
                row.update(t_clear_s=tc, slack_fixed_s=sf, slack_eq94_s=se, status="pass" if min(sf, se) >= 0 else "FAIL")
            coord.append(row)
    per_dt = {}
    for row in coord:
        k = (row["dt"], row["fuse_a"])
        cur = per_dt.get(k)
        s = row["slack_fixed_s"] if row["slack_fixed_s"] is not None else -math.inf
        if cur is None or s < cur["slack_fixed_s"]:
            per_dt[k] = {**row, "slack_fixed_s": s}
    dt_status = {}
    for (dt, f), row in per_dt.items():
        dt_status.setdefault(dt, "pass")
        if row["status"] in ("FAIL", "no fuse bound"):
            dt_status[dt] = "FAIL"
    out = {"date": "2026-12-01", "source": "config/lv_fuses_siemens.yaml; results/final/phase3/fuse_curve_readings.json",
           "current_tolerance": tol - 1, "generic_i2t": generic, "selectivity_verdict": verdict,
           "selectivity_at_current": at_current,
           "coordination_worst_per_dt_fuse": sorted(per_dt.values(), key=lambda x: (x["dt"], x["fuse_a"])),
           "coordination_all": coord, "dt_status": dict(sorted(dt_status.items())),
           "option_c_dts": sorted(d for d, s in dt_status.items() if s != "pass")}
    ADD_OUT.write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")
    print(f"wrote {ADD_OUT}")
    return 0


def main() -> int:
    if "--addendum" in sys.argv:
        return addendum()
    fuses = yaml.safe_load((ROOT / "config" / "lv_fuses_is13703.yaml").read_text(encoding="utf-8"))
    rcfg = yaml.safe_load((ROOT / "config" / "relay.yaml").read_text(encoding="utf-8"))
    relay = F.RelaySettings(is_a=float(rcfg["is_a"]), tms=float(rcfg["tms"]), ef_is_a=float(rcfg["ef_is_a"]),
                            ef_tms=float(rcfg["ef_tms"]), breaker_s=float(rcfg["breaker_s"]))
    dts = pd.read_parquet(V2 / "dts.parquet", columns=["name", "bus", "rating_kva"])
    acc = json.loads((V2 / "acceptance.json").read_text(encoding="utf-8"))
    acc_r = {r["dt"]: r["rating_kva"] for r in acc["nominal_dt_table"]}
    hh = pd.read_parquet(V2 / "households.parquet", columns=["dt", "lv_phase"])

    # 1. mapping
    mapping = []
    for d in dts.itertuples():
        i = rated_lv_current_a(d.rating_kva)
        ch = pillar_choice(i)
        mapping.append({"dt": d.name, "bus": d.bus, "rating_kva": int(d.rating_kva),
                        "acceptance_rating_kva": acc_r[d.name], "matches_acceptance": acc_r[d.name] == d.rating_kva,
                        "i_rated_lv_a": round(i, 1), "households": int((hh.dt == d.name).sum()),
                        "households_per_phase": hh[hh.dt == d.name].lv_phase.value_counts().sort_index().to_dict(),
                        **{f"choice_{k}": v for k, v in ch.items()}})

    # 2. LV fault currents and relay, three pre-fault states
    tables = []
    net = build_network("B")
    pp.runpp_3ph(net)
    tables += lv_fault_table(net, relay, "design_nominal")
    st = peak_and_light_steps()
    for label, (step, i_head) in st.items():
        net = build_network("B")
        p, q, tap = F.step_from_cache(net, step, cache=V2)
        F.set_prefault(net, p, q, tap)
        pp.runpp_3ph(net)
        for r in lv_fault_table(net, relay, f"v2_{label}"):
            r["step"], r["v2_head_load_current_a"] = str(step), i_head
            tables.append(r)

    # 3. fuse bounds, NPAG margin, selectivity at each pillar's bolted current
    pairs = {"C-1 out100/in250": (100, 250), "C-1 out250/in250": (250, 250),
             "B-1 out250/in400": (250, 400), "A-1 out250/in400 (one section)": (250, 400)}
    for r in tables:
        i = r["i_lv_fault_ka"] * 1e3
        r["fuse"] = {}
        for rating in (100, 250, 400):
            b = fuse_time_bound(fuses, rating, i)
            m = None
            if b["t_s"] is not None and math.isfinite(r["t_relay_s"]):
                avail = r["t_relay_s"] - b["t_s"]
                # NPAG Eq. 9.4 with t = the bound: the arcing time this leaves before the margin is used up
                m = {"relay_minus_fuse_bound_s": avail,
                     "fixed_0p4s_ok_if_arcing_below_s": avail - 0.4,
                     "eq94_ok_if_fuse_operating_below_s": (r["t_relay_s"] - 0.15) / 1.4}
            r["fuse"][str(rating)] = {**b, "npag_margin": m, "below_breaking_capacity":
                                      i < fuses["min_breaking_capacity_ka"] * 1e3}
        r["selectivity"] = {k: selectivity(fuses, a, b, i) for k, (a, b) in pairs.items()}

    # 4. coordination verdict per DT: every fuse its pillar(s) hold, worst case over states and fault types
    fuses_of = {m["dt"]: sorted({x for p in m["choice_rule"]["pillars"]
                                 for x in PILLARS[p]["incomers"] + PILLARS[p]["outgoing"]}) for m in mapping}
    coord = []
    for m in mapping:
        for rating in fuses_of[m["dt"]]:
            rows = [r for r in tables if r["dt"] == m["dt"]]
            worst, status = None, "proven (pre-arcing bound + 0.4 s, arcing time not in folder)"
            for r in rows:
                b = r["fuse"][str(rating)]
                if not math.isfinite(r["t_relay_s"]):
                    continue                      # relay does not pick up: the fuse is the only device
                slack = r["t_relay_s"] - (b["t_s"] if b["t_s"] is not None else math.inf) - 0.4
                if worst is None or slack < worst["slack_s"]:
                    worst = {"state": r["state"], "ftype": r["ftype"], "i_lv_ka": r["i_lv_fault_ka"],
                             "t_relay_s": r["t_relay_s"], "fuse_bound": b["bound"], "slack_s": slack}
            if worst is None:
                status = "relay never picks up for a bolted LV fault in the three states"
            elif worst["slack_s"] < 0:
                status = "NOT PROVABLE from the folder (gate bound too loose vs the relay time)"
            coord.append({"dt": m["dt"], "rating_kva": m["rating_kva"], "pillars": m["choice_rule"]["pillars"],
                          "fuse_a": rating, "status": status, "worst": worst})

    sel_summary = {k: selectivity(fuses, a, b, float("nan")) for k, (a, b) in pairs.items()}
    for v in sel_summary.values():
        v.pop("i_a"), v.pop("verdict_at_i")
    out = {"date": "2026-12-01", "relay": rcfg, "mapping": mapping, "selectivity_windows": sel_summary,
           "coordination": coord, "lv_faults": tables,
           "v2_steps": {k: {"step": str(s), "head_load_current_a": c} for k, (s, c) in st.items()}}
    OUT.write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
