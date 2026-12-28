"""E6a: feeder and relay perturbations of the Stage B network (paper revision, reviewer comment 6).

Plan: results/final/revision/paper_revision_plan.md section 4 "E6a".  Pre-registration:
results/revision/e6/preregistration.md (variant list, rules and metrics, committed before any test-half run).

What one variant does (the ``scripts/build_event_records.py`` path, on a perturbed copy of the network):

1. ``build_network("B")``, then the variant's network change (line lengths, source short-circuit level).
2. Per event of the chosen half, in the frozen order (step, offset): the step's DT loads (P, Q) and OLTC tap
   from the **v2** year cache (``faults.steps_from_cache``, cache passed explicitly), times the variant's
   load factor; ``faults.set_prefault``; for variants that change the network or the load, the frozen OLTC
   controller then settles the tap to the new state (``oltc.regulate``, at most 40 moves).  Then
   ``faults.build_sequence_network`` (its own sequence network per step) and ``faults.run_event`` with the
   variant's relay, ``keep_bursts=True``.
3. The bursts go through the Layer 1/2 code paths without the broker (``offline_pipeline.run_stream``, as
   ``run_layer3_fault.py docs``), and the validated burst documents are scored by the frozen fault engine
   with the frozen v2 parameters (``config/layer3_params_v2.yaml``, loaded explicitly) and the variant's
   relay as the engine's relay configuration.
4. Labels: the frozen v2 labels (``results/faults_2024_v2/fault_events.parquet``) with each fault's clearing
   time and relay element replaced by the variant's simulated values (burst windows follow from them).

Nothing here writes outside the output folder given by the caller.  ``config/relay.yaml``,
``src/data_source/faults.py`` and ``src/analytics/fault_engine.py`` are only read.
"""

from __future__ import annotations

import copy
import json
import math
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import yaml

from src.data_source import config
from src.data_source import faults as F
from src.data_source import oltc

ROOT = config.PROJECT_ROOT
V2_CACHE = ROOT / "results" / "year_2024_v2"
V2_LABELS = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
V2_RECORDS = ROOT / "results" / "faults_2024_v2" / "event_records.npz"
V2_FAULT_SUMMARY = ROOT / "results" / "faults_2024_v2" / "summary.json"
V2_PARAMS = ROOT / "config" / "layer3_params_v2.yaml"
RELAY_YAML = ROOT / "config" / "relay.yaml"            # dataset-independent file (v1-derived values, plan D1)
SPLIT_YAML = ROOT / "config" / "fault_split.yaml"      # dataset-independent (plan section 1)
# v2 year's highest feeder-head load current (A): results/faults_2024_v2/summary.json
# "max_head_load_current_year_cache_a"; re-read and checked at run time.
V2_PEAK_HEAD_A = 177.2765903614145
REGULATE_MAX_MOVES = 40                                # as the year run's initial settling (feeder_model.py:761)
N_BOOT = 2000                                          # = evaluate.F4_RESAMPLES
STREAM_PREFIX = "revision.e6.zone"


def _assert_v2(path: Path) -> Path:
    """Plan G1: every dataset input is a v2 path."""
    if "_v2" not in Path(path).as_posix():
        raise ValueError(f"not a dataset-v2 path: {path}")
    return Path(path)


# --------------------------------------------------------------------------
# Variants (pre-registered; see results/revision/e6/preregistration.md)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Variant:
    vid: str
    description: str
    line_factor: float = 1.0           # x every line length_km (all 11 kV lines of Stage B)
    ssc_factor: float = 1.0            # x the 66 kV source short-circuit level (s_sc_max_mva, s_sc_min_mva)
    load_factor: float = 1.0           # x the step's DT P and Q from the v2 cache
    tap: str = "cached"                # "cached": the cache's tap; "regulated": OLTC settled after the change
    relay: str = "frozen"              # "frozen" (config/relay.yaml), "tms", "v2peak"
    tms: Optional[float] = None        # relay == "tms": TMS of both elements
    reference: str = "base"            # variant it is compared with (paired, per fault)
    source: str = "[our choice]"


VARIANTS: dict[str, Variant] = {v.vid: v for v in (
    Variant("base", "frozen network, cached tap, frozen relay: must reproduce the stored v2 records and "
                    "the stored test-half scores", reference="base", source="frozen v2 pipeline"),
    Variant("base_regulated", "frozen network and load; OLTC re-settled at every step (control for the "
                              "regulated rule of the network and load variants)", tap="regulated",
            reference="base", source="control"),
    Variant("lines_x0.5", "every line length x 0.5", line_factor=0.5, tap="regulated",
            reference="base_regulated"),
    Variant("lines_x2", "every line length x 2", line_factor=2.0, tap="regulated", reference="base_regulated"),
    Variant("ssc_+50pct", "66 kV source short-circuit level x 1.5 (37.8 kA)", ssc_factor=1.5, tap="regulated",
            reference="base_regulated"),
    Variant("ssc_-50pct", "66 kV source short-circuit level x 0.5 (12.6 kA)", ssc_factor=0.5, tap="regulated",
            reference="base_regulated"),
    Variant("load_x0.5", "pre-fault DT load (P and Q) x 0.5", load_factor=0.5, tap="regulated",
            reference="base_regulated"),
    Variant("load_x1.3", "pre-fault DT load (P and Q) x 1.3", load_factor=1.3, tap="regulated",
            reference="base_regulated"),
    Variant("tms_0.05", "relay TMS 0.05 (phase and earth-fault elements)", relay="tms", tms=0.05),
    Variant("tms_0.2", "relay TMS 0.2 (phase and earth-fault elements)", relay="tms", tms=0.2),
    Variant("relay_v2peak", "relay pickups re-derived from the v2 year peak: Is = 1.2 x 177.28 A, "
                            "EF = 0.30 x 177.28 A (decision D1 check)", relay="v2peak",
            source="faults.relay_settings rule (IS_FACTOR 1.2, EF_FACTOR 0.30) on the v2 peak"),
)}


def frozen_relay() -> F.RelaySettings:
    r = yaml.safe_load(RELAY_YAML.read_text(encoding="utf-8"))
    return F.RelaySettings(is_a=float(r["is_a"]), tms=float(r["tms"]), ef_is_a=float(r["ef_is_a"]),
                           ef_tms=float(r["ef_tms"]), breaker_s=float(r["breaker_s"]))


def relay_curve() -> tuple[float, float]:
    c = yaml.safe_load(RELAY_YAML.read_text(encoding="utf-8"))["curve"]
    return float(c["k"]), float(c["alpha"])


def variant_relay(v: Variant) -> F.RelaySettings:
    base = frozen_relay()
    if v.relay == "frozen":
        return base
    if v.relay == "tms":
        return F.RelaySettings(is_a=base.is_a, tms=float(v.tms), ef_is_a=base.ef_is_a, ef_tms=float(v.tms),
                               breaker_s=base.breaker_s)
    if v.relay == "v2peak":
        return F.relay_settings(V2_PEAK_HEAD_A, breaker_s=base.breaker_s)
    raise ValueError(v.relay)


def engine_relay(relay: F.RelaySettings):
    """The fault engine's relay configuration for this variant (same curve as config/relay.yaml)."""
    from src.analytics import fault_engine as E
    k, alpha = relay_curve()
    return E.Relay(relay.is_a, relay.ef_is_a, relay.tms, relay.ef_tms, relay.breaker_s, k, alpha)


def perturb_network(net, v: Variant) -> None:
    """Line lengths and source short-circuit level, in place (before any solve)."""
    if v.line_factor != 1.0:
        net.line["length_km"] = net.line["length_km"] * v.line_factor
    if v.ssc_factor != 1.0:
        for c in ("s_sc_max_mva", "s_sc_min_mva"):
            net.ext_grid[c] = net.ext_grid[c] * v.ssc_factor


def scale_nominal_loads(net, factor: float) -> None:
    """Nominal-state network checks of a load variant: the DT loads of the built network x factor."""
    if factor == 1.0:
        return
    idx = net["dts"].load.astype(int).to_numpy()
    for ph in "abc":
        for c in (f"p_{ph}_mw", f"q_{ph}_mvar"):
            net.asymmetric_load.loc[idx, c] = net.asymmetric_load.loc[idx, c] * factor


def build_variant_network(v: Variant):
    import pandapower as pp
    from src.data_source.feeder_model import build_network
    net = build_network("B")
    perturb_network(net, v)
    pp.runpp_3ph(net)
    return net


# --------------------------------------------------------------------------
# Network checks (run_faults.network_checks subset; recorded, never relaxed)
# --------------------------------------------------------------------------

def network_checks(v: Variant, relay: F.RelaySettings) -> dict:
    import pandapower as pp
    net = build_variant_network(v)
    scale_nominal_loads(net, v.load_factor)
    pp.runpp_3ph(net)
    moves = None
    if v.tap == "regulated":
        moves, _ = oltc.regulate(net, max_moves=REGULATE_MAX_MOVES)
    sn = F.build_sequence_network(net)
    v_pre = F.prefault_v012(net, sn)
    c632 = F.check_3ph_632(net)
    margins = F.relay_margins(net, sn, v_pre, relay)
    i_max_year_approx = V2_PEAK_HEAD_A * v.load_factor
    return {
        "state": "built network (nominal Stage B loads x load factor), solved"
                 + (", OLTC regulated" if v.tap == "regulated" else ""),
        "tap": float(net.trafo.at[int(net["oltc"].trafo.iloc[0]), "tap_pos"]), "tap_moves": moves,
        "ext_grid_s_sc_max_mva": float(net.ext_grid.s_sc_max_mva.iloc[0]),
        "line_length_total_km": float(net.line.length_km.sum()),
        "condition_numbers": {"Y0": sn.cond[0], "Y1": sn.cond[1], "Y2": sn.cond[2]},
        "hand_3ph_632": {k: c632[k] for k in ("hand_ka", "engine_no_shunt_ka", "engine_full_ka", "rel_error",
                                               "passed")},
        "relay_margins": {k: margins[k] for k in ("is_a", "ef_is_a", "tms", "ef_tms", "is_below_ampacity",
                                                   "three_phase_ka", "remote_bus", "remote_3ph_ka",
                                                   "remote_margin", "margin_ok")},
        "pickup_margin": {"is_a": relay.is_a,
                          "max_head_load_current_year_approx_a": i_max_year_approx,
                          "approximation": "v2 year peak 177.28 A x load factor (the year is not re-run)",
                          "is_over_max_load": relay.is_a / i_max_year_approx,
                          "ef_is_over_max_load": relay.ef_is_a / i_max_year_approx,
                          "passed": relay.is_a > i_max_year_approx},
    }


# --------------------------------------------------------------------------
# Event set and simulation
# --------------------------------------------------------------------------

def event_set_and_triggers() -> tuple[pd.DataFrame, dict]:
    """The CP4 event set (stream faults.events) and the record trigger of every event, as
    build_event_records.build assigns them; checked against the frozen v2 labels."""
    from src.data_source.feeder_model import build_network
    step = pd.Timedelta(minutes=15)
    events = F.make_event_set(build_network("B"))
    lab = pd.read_parquet(_assert_v2(V2_LABELS)).set_index("event_id").sort_index()
    e = events.set_index("event_id").sort_index()
    for c in ("kind", "step", "offset_s", "bus", "ftype", "phases", "rf_model"):
        if not (e[c].astype(str) == lab[c].astype(str)).all():
            raise RuntimeError(f"event set differs from the frozen v2 labels in column {c}")
    trig, used = {}, set()
    for ev in events.sort_values(["step", "offset_s"]).itertuples():
        t = pd.Timestamp(ev.step)
        while t in used:
            t += step
        used.add(t)
        trig[int(ev.event_id)] = t
    return events, trig


def load_split() -> dict:
    d = yaml.safe_load(SPLIT_YAML.read_text(encoding="utf-8"))
    return {k: [int(x) for x in d[k]] for k in ("faults_tune", "faults_test", "quiet_tune", "quiet_test")}


def half_ids(half: str) -> tuple[list[int], list[int]]:
    s = load_split()
    return (s["faults_test"], s["quiet_test"]) if half == "test" else (s["faults_tune"], s["quiet_tune"])


def simulate(v: Variant, event_ids: list[int], progress=None) -> tuple[list[dict], pd.DataFrame]:
    """Bursts (save_event_file items) and one row per event for variant ``v``."""
    relay = variant_relay(v)
    net = build_variant_network(v)
    events, trig = event_set_and_triggers()
    sel = events[events.event_id.isin(set(event_ids))].sort_values(["step", "offset_s"])
    cache = F.steps_from_cache(net, sel.step, cache=_assert_v2(V2_CACHE))
    otr = int(net["oltc"].trafo.iloc[0])
    bursts, rows = [], []
    for n, ev in enumerate(sel.itertuples(), 1):
        p, q, tap = cache[pd.Timestamp(ev.step)]
        F.set_prefault(net, p * v.load_factor, q * v.load_factor, tap)
        moves = 0
        if v.tap == "regulated":
            moves, _ = oltc.regulate(net, max_moves=REGULATE_MAX_MOVES)
        sn = F.build_sequence_network(net)
        out = F.run_event(net, sn, ev, relay, keep_bursts=True)
        v_pre = F.prefault_v012(net, sn)
        ib = math.sqrt(3) * sn.base_mva / sn.head_vn_kv * 1e3
        h_pre = np.array([sn.yf[s][sn.head_branch] @ v_pre[s] for s in range(3)]).ravel()
        dt_v = [m for m in out["meters"] if m["role"] == "dt"]
        t_start = pd.Timestamp(ev.step) + pd.Timedelta(seconds=float(ev.offset_s)) - pd.Timedelta(seconds=F.PRE_S)
        for lid, (vv, ii, vb) in out["bursts"].items():
            bursts.append({"trigger": trig[int(ev.event_id)], "load_id": lid, "event_id": int(ev.event_id),
                           "t_start": t_start, "v": vv, "i": ii, "v_base_ln_v": vb, "phases": "abc"})
        head = out["bursts"]["feeder_head_650"]
        rows.append({
            "event_id": int(ev.event_id), "kind": ev.kind, "step": pd.Timestamp(ev.step),
            "tap_cache": float(tap), "tap_used": float(net.trafo.at[otr, "tap_pos"]), "tap_moves": int(moves),
            "i_head_pre_max_a": float(np.max(head[1][0])),
            "head_pre_residual_3i0_a": float(abs(3 * h_pre[0]) * ib),
            "u_pre_dt_min_pct": float(min(100 * np.min(out["bursts"][m["meter"]][0][0]) / out["bursts"][m["meter"]][2]
                                          for m in dt_v)),
            "u_pre_dt_max_pct": float(max(100 * np.max(out["bursts"][m["meter"]][0][0]) / out["bursts"][m["meter"]][2]
                                          for m in dt_v)),
            "t_clear_s": float(out.get("t_clear_s", math.inf)), "element": out.get("element", "none"),
            "i_relay_phase_a": float(out.get("i_relay_phase_a", math.nan)),
            "i_relay_residual_a": float(out.get("i_relay_residual_a", math.nan)),
            "cleared": bool(out.get("cleared", False)),
            "class_mismatches": int(sum(not m["match"] for m in out["meters"])),
            "n_meter_bursts": len(out["meters"]),
        })
        if progress and n % 50 == 0:
            progress(n, len(sel))
    return bursts, pd.DataFrame(rows).sort_values("event_id").reset_index(drop=True)


def compare_with_stored(bursts: list[dict], records: Path = V2_RECORDS) -> dict:
    """Reproduction check of the unperturbed variant against results/faults_2024_v2/event_records.npz."""
    z = np.load(_assert_v2(records), allow_pickle=False)
    idx = json.loads(str(z["index"]))
    stored = {(e["event_id"], e["load_id"]): k for k, e in enumerate(idx)}
    dv = di = 0.0
    n_len = n_tstart = missing = 0
    for b in bursts:
        k = stored.get((b["event_id"], b["load_id"]))
        if k is None:
            missing += 1
            continue
        sv, si = z[f"v{k}"], z[f"i{k}"]
        if sv.shape != np.asarray(b["v"]).shape:
            n_len += 1
            continue
        dv = max(dv, float(np.max(np.abs(sv - b["v"]))))
        di = max(di, float(np.max(np.abs(si - b["i"]))))
        n_tstart += int(pd.Timestamp(idx[k]["t_start"]) != pd.Timestamp(b["t_start"]))
    return {"bursts": len(bursts), "missing_in_stored": missing, "length_mismatches": n_len,
            "t_start_mismatches": n_tstart, "max_abs_diff_v": dv, "max_abs_diff_i_a": di,
            "passed": missing == 0 and n_len == 0 and n_tstart == 0 and dv < 1e-6 and di < 1e-6}


def burst_documents(bursts: list[dict], npz_path: Path, run_name: str) -> list[dict]:
    """save_event_file -> load_event_file -> offline_pipeline.run_stream (run_layer3_fault.py docs path)."""
    from src.analytics import meters as M
    from src.data_source import meter_server as ms
    from src.offline_pipeline import run_stream
    npz_path.parent.mkdir(parents=True, exist_ok=True)
    ms.save_event_file(npz_path, bursts)
    events = ms.load_event_file(npz_path)
    _, docs = run_stream(None, events, M.physical_meters(), run_name=run_name)
    return docs


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

def variant_labels(sim: pd.DataFrame) -> pd.DataFrame:
    """Frozen v2 labels; each fault's clearing time and relay element from the variant's simulation."""
    from src.analytics import evaluate as V
    lab = V.load_labels(_assert_v2(V2_LABELS)).copy()
    s = sim.set_index("event_id")
    f = s[s.kind == "fault"]
    lab.loc[f.index, "t_clear_s"] = f.t_clear_s
    lab.loc[f.index, "element"] = f.element
    n = [sum(F.burst_lengths(float(t))) if k == "fault" else F.N_PRE + F.N_POST
         for k, t in zip(lab.kind, lab.t_clear_s)]
    lab["win_end_ms"] = lab.win_start_ms + np.asarray(n) * F.SAMPLE_MS
    return lab


def _q(x) -> Optional[dict]:
    x = np.asarray([float(a) for a in x], float)
    x = x[np.isfinite(x)]
    return None if not len(x) else {"n": int(len(x)), "min": float(x.min()), "p50": float(np.median(x)),
                                    "max": float(x.max())}


def score(docs: list[dict], sim: pd.DataFrame, v: Variant, fault_ids: list[int], quiet_ids: list[int]) -> dict:
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    params = E.load_params(_assert_v2(V2_PARAMS))
    relay = engine_relay(variant_relay(v))
    labels = variant_labels(sim)
    docs = V.select_docs(docs, fault_ids + quiet_ids)
    events, an = E.run_batch(docs, params, relay)
    ev = V.events_table(events, labels)
    first = V.first_alert(ev, fault_ids)
    facts = V.burst_facts(an, labels)
    det = V.detection_metrics(ev, labels, fault_ids, quiet_ids)
    lab = labels.loc[first.index]
    zone_ok = (first.zone == lab.zone)
    base_ok = (first.baseline_zone == lab.zone)
    type_ok = (first.ftype.fillna("undetermined") == lab.ftype)
    pb = V.paired_accuracy_bootstrap(zone_ok.to_numpy(), base_ok.to_numpy(), config.rng(f"{STREAM_PREFIX}.{v.vid}"),
                                     N_BOOT)
    # addendum G quantities: no-dip head faults, head rho, detection before the breaker opens
    bursts = {(int(d["event_id"]), d["meter_id"]): E.burst_from_doc(d) for d in docs}
    head = {e: b for (e, m), b in bursts.items() if b.role == "feeder_head"}

    def rho(b):
        pre = b.i[:F.N_PRE].mean(axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(pre > 0, b.i.max(axis=0) / pre, np.nan)

    nodip = sorted(e for e in fault_ids if (100.0 * head[e].v / head[e].v_ref).min() >= F.DIP_PCT)
    rho_nodip = {e: float(np.nanmax(rho(head[e]))) for e in nodip}
    quiet_head = [float(np.nanmax(rho(head[e]))) for e in quiet_ids]
    delay = (first.onset_ms - lab.t_event_ms).astype(float)
    clear_obs = (first.onset_ms + first.clearing_ms - lab.t_event_ms).astype(float)
    sf = sim.set_index("event_id").loc[fault_ids]
    sq = sim.set_index("event_id").loc[quiet_ids]
    per_fault = {int(e): {"detected": bool(e in first.index),
                          "zone_ok": bool(zone_ok.get(e, False)), "baseline_ok": bool(base_ok.get(e, False)),
                          "type_ok": bool(type_ok.get(e, False)),
                          "zone": None if e not in first.index else first.zone.get(e),
                          "ftype_pred": None if e not in first.index else first.ftype.get(e),
                          "t_clear_s": float(sf.t_clear_s.get(e)), "element": str(sf.element.get(e))}
                 for e in fault_ids}
    return {
        "variant": asdict(v), "relay_engine": asdict(relay) if hasattr(relay, "__dataclass_fields__") else relay.__dict__,
        "params": params.__dict__, "params_file": V2_PARAMS.relative_to(ROOT).as_posix(),
        "documents": len(docs),
        "detection": {k: det[k] for k in ("alerts", "tp_alerts", "false_positives", "recall",
                                          "quiet_windows_with_alarm", "faults_with_more_than_one_alert",
                                          "per_rf_class")},
        "type": V.type_metrics(first, labels),
        "zone": V.zone_metrics(first, labels),
        "zone_engine_minus_baseline": pb,
        "timing": V.timing_metrics(first, labels),
        "no_dip": V.no_dip_metrics(first, facts, labels, fault_ids),
        "rho": {"rho_star": params.rho_star, "no_dip_faults_head": len(nodip),
                "min_head_rho_no_dip_faults": min(rho_nodip.values()) if rho_nodip else None,
                "min_at_event": min(rho_nodip, key=rho_nodip.get) if rho_nodip else None,
                "max_head_rho_quiet": max(quiet_head)},
        "detected_before_breaker_clears": {
            "detected": int(np.isfinite(delay).sum()),
            "before": int(sum(d < c for d, c in zip(delay, clear_obs) if np.isfinite(d))),
            "at_or_after": int(sum(d >= c for d, c in zip(delay, clear_obs) if np.isfinite(d)))},
        "simulated_clearing": {
            "t_clear_s_cleared": _q(sf.t_clear_s[sf.cleared]),
            "not_cleared": int((~sf.cleared).sum()),
            "not_cleared_ids": [int(e) for e in sf.index[~sf.cleared]],
            "element_counts": {str(k): int(n) for k, n in sf.element.value_counts().items()},
            "arc_faults_not_cleared": int((~sf.cleared & labels.loc[fault_ids].rf_class.eq("arc")).sum()),
            "t_clear_s_by_element": {str(el): _q(g.t_clear_s) for el, g in sf[sf.cleared].groupby("element")}},
        "prefault": {"tap_moves_total": int(sim.tap_moves.sum()),
                     "events_with_tap_moved": int((sim.tap_moves > 0).sum()),
                     "u_pre_dt_min_pct": float(sim.u_pre_dt_min_pct.min()),
                     "u_pre_dt_max_pct": float(sim.u_pre_dt_max_pct.max()),
                     "i_head_pre_max_a_windows": float(sim.i_head_pre_max_a.max()),
                     "head_pre_residual_3i0_max_a": float(sim.head_pre_residual_3i0_a.max()),
                     "quiet_u_pre_dt_min_pct": float(sq.u_pre_dt_min_pct.min())},
        "classification_self_consistency_mismatches": int(sim.class_mismatches.sum()),
        "per_fault": per_fault,
    }


def run_asserts(checks: dict, sc: dict, relay: F.RelaySettings) -> dict:
    """run_faults.py's asserted checks on this variant (recorded, not relaxed).  The earth-fault security
    check uses the 100 test quiet windows' and faults' pre-fault head residual instead of the year."""
    return {
        "hand_3ph_632_within_2pct": bool(checks["hand_3ph_632"]["passed"]),
        "is_below_730a": bool(checks["relay_margins"]["is_below_ampacity"]),
        "remote_margin_ge_1_5": bool(checks["relay_margins"]["margin_ok"]),
        "pickup_above_max_load_current_approx": bool(checks["pickup_margin"]["passed"]),
        "pickup_above_max_prefault_head_current_windows": bool(relay.is_a > sc["prefault"]["i_head_pre_max_a_windows"]),
        "ef_security_prefault_residual_lt_half_pickup": bool(sc["prefault"]["head_pre_residual_3i0_max_a"]
                                                             < 0.5 * relay.ef_is_a),
        "classification_matches_simulated": sc["classification_self_consistency_mismatches"] == 0,
        "no_3ph_ll_no_trip": sc["simulated_clearing"]["arc_faults_not_cleared"] == 0,
    }


def paired_vs_reference(a: dict, b: dict, key: str) -> dict:
    """Per-fault McNemar of a variant (a) against its reference (b) on one correctness flag."""
    from src.analytics import evaluate as V
    ids = sorted(set(a["per_fault"]) & set(b["per_fault"]), key=int)
    x = np.array([a["per_fault"][i][key] for i in ids], bool)
    y = np.array([b["per_fault"][i][key] for i in ids], bool)
    return {"n": len(ids), "variant_correct": int(x.sum()), "reference_correct": int(y.sum()),
            "changed_faults": [int(i) for i, p, r in zip(ids, x, y) if p != r],
            "mcnemar": V.mcnemar_exact(int((x & ~y).sum()), int((~x & y).sum()))}
