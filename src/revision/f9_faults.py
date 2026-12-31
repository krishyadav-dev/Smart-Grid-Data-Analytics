"""Paper revision F9: a new HV fault draw on an F9 load year through the E6a pipeline, frozen fault engine.

The E6a ``base`` variant path (``src/revision/e6_perturb.py``; frozen network, cached OLTC tap, frozen relay
``config/relay.yaml``, frozen engine parameters ``config/layer3_params_v2.yaml``) with two year-generic pieces:

- :func:`make_event_set_y`: ``faults.make_event_set`` with the 15-min steps of year Y passed in (the frozen body
  draws over ``config.SIMULATION_YEAR``); 200 faults + 200 quiet windows from stream ``revision.f9.<Y>.faults.events``;
- the pre-fault DT P, Q and tap come from year Y's cache (``faults.steps_from_cache(..., cache=<year root>)``).

Every one of the 400 events is scored (the engine is frozen: no tuning half is needed).  The event table (types,
buses, resistances, clearing) is the label: it is written to ``sealed/fault_events.parquet`` and read again only by
the scorer; the engine sees burst documents only.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from src.data_source import config
from src.data_source import faults as F
from src.revision import e6_perturb as P

N_FAULTS, N_QUIET = 200, 200
BASE = P.VARIANTS["base"]


def year_steps(year: int) -> pd.DatetimeIndex:
    return pd.date_range(f"{year}-01-01", f"{year}-12-31 23:45", freq=config.SIMULATION_FREQ)


def make_event_set_y(net, steps: pd.DatetimeIndex, n_faults: int = N_FAULTS, n_quiet: int = N_QUIET,
                     rng: Optional[np.random.Generator] = None) -> pd.DataFrame:
    """faults.make_event_set with the year's steps passed in (frozen body otherwise)."""
    rng = config.rng("faults.events") if rng is None else rng
    buses = F.fault_buses(net)
    rows = []
    for i in range(n_faults + n_quiet):
        fault = i < n_faults
        ftype = str(rng.choice(F.FAULT_TYPES)) if fault else "none"
        if ftype == "SLG":
            ph = str(rng.choice(list("abc")))
        elif ftype in ("LL", "LLG"):
            ph = str(rng.choice(["ab", "bc", "ca"]))
        else:
            ph = "abc" if fault else ""
        row = {"event_id": i + 1, "kind": "fault" if fault else "quiet",
               "step": steps[int(rng.integers(len(steps)))],
               "offset_s": float(np.round(rng.uniform(0, 900), 2)),
               "bus": str(rng.choice(buses)) if fault else "",
               "ftype": ftype, "phases": ph}
        rf = float(rng.choice(F.RF_OHM)) if fault else np.nan
        arc = ftype in F.ARC_FAULTS
        row["rf_model"] = "arc" if arc else ("fixed" if fault else "")
        row["rf_ohm"] = np.nan if arc else rf
        rows.append(row)
    return pd.DataFrame(rows)


def triggers(events: pd.DataFrame) -> dict:
    """Record trigger of every event, as e6_perturb.event_set_and_triggers / build_event_records assign them."""
    step = pd.Timedelta(minutes=15)
    trig, used = {}, set()
    for ev in events.sort_values(["step", "offset_s"]).itertuples():
        t = pd.Timestamp(ev.step)
        while t in used:
            t += step
        used.add(t)
        trig[int(ev.event_id)] = t
    return trig


def simulate_y(events: pd.DataFrame, cache: Path, progress=None) -> tuple[list[dict], pd.DataFrame]:
    """e6_perturb.simulate for the base variant with the year's event set and cache (frozen body otherwise)."""
    v = BASE
    relay = P.variant_relay(v)
    net = P.build_variant_network(v)
    trig = triggers(events)
    sel = events.sort_values(["step", "offset_s"])
    cache_steps = F.steps_from_cache(net, sel.step, cache=cache)
    otr = int(net["oltc"].trafo.iloc[0])
    bursts, rows = [], []
    for n, ev in enumerate(sel.itertuples(), 1):
        p, q, tap = cache_steps[pd.Timestamp(ev.step)]
        F.set_prefault(net, p * v.load_factor, q * v.load_factor, tap)
        moves = 0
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


def label_table(events: pd.DataFrame, sim: pd.DataFrame) -> pd.DataFrame:
    """The year's fault_events table in the layout evaluate.load_labels reads (event set + clearing per event)."""
    s = sim.set_index("event_id")
    e = events.set_index("event_id").sort_index().copy()
    e["t_clear_s"] = s.t_clear_s.reindex(e.index)
    e["element"] = s.element.reindex(e.index)
    return e.reset_index()


def score_y(docs: list[dict], sim: pd.DataFrame, labels_path: Path, fault_ids: list[int], quiet_ids: list[int],
            boot_stream: str) -> dict:
    """e6_perturb.score for the base variant with the year's labels and bootstrap stream (frozen metrics)."""
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    v = BASE
    params = E.load_params(P.V2_PARAMS)
    relay = P.engine_relay(P.variant_relay(v))
    labels = V.load_labels(labels_path)
    docs = V.select_docs(docs, fault_ids + quiet_ids)
    events, an = E.run_batch(docs, params, relay)
    ev = V.events_table(events, labels)
    first = V.first_alert(ev, fault_ids)
    det = V.detection_metrics(ev, labels, fault_ids, quiet_ids)
    lab = labels.loc[first.index]
    zone_ok = (first.zone == lab.zone)
    base_ok = (first.baseline_zone == lab.zone)
    type_ok = (first.ftype.fillna("undetermined") == lab.ftype)
    pb = V.paired_accuracy_bootstrap(zone_ok.to_numpy(), base_ok.to_numpy(), config.rng(boot_stream), P.N_BOOT)
    from src.revision.f7_run import mcnemar_one_sided
    pb["mcnemar_one_sided_p_engine_better"] = mcnemar_one_sided(pb["mcnemar"]["b"], pb["mcnemar"]["c"])
    sf = sim.set_index("event_id").loc[fault_ids]
    sq = sim.set_index("event_id").loc[quiet_ids]
    k_zone, k_base = int(zone_ok.sum()), int(base_ok.sum())
    # F7 C5 (src/revision/f1_score.fault_metrics definitions): late = first alert onset at or after the breaker
    # opening (t_event + t_clear); untyped = first alert without a type
    t_open = lab.t_event_ms + (lab.t_clear_s.astype(float) * 1000.0)
    late = pd.Series(np.isfinite(t_open) & (first.onset_ms >= t_open), index=first.index)
    untyped = first.ftype.isna()
    late_or_untyped = sorted(int(e) for e in first.index[(late | untyped).to_numpy()])
    return {
        "events": {"faults": len(fault_ids), "quiet": len(quiet_ids)}, "documents": len(docs),
        "params_file": "config/layer3_params_v2.yaml", "relay_file": "config/relay.yaml",
        "detection": {k: det[k] for k in ("alerts", "tp_alerts", "false_positives", "recall",
                                          "quiet_windows_with_alarm", "faults_with_more_than_one_alert",
                                          "per_rf_class")},
        "detection_k": int(len(first)), "zone_k": k_zone, "baseline_k": k_base,
        "type_k": int(type_ok.sum()),
        "late_or_untyped": {"n": len(late_or_untyped), "events": late_or_untyped,
                            "late": int(late.sum()), "untyped": int(untyped.sum())},
        "type": V.type_metrics(first, labels), "zone": V.zone_metrics(first, labels),
        "zone_engine_minus_baseline": pb, "timing": V.timing_metrics(first, labels),
        "mcnemar_zone_vs_baseline": P.paired_vs_reference(
            {"per_fault": {int(e): {"x": bool(zone_ok.get(e, False))} for e in fault_ids}},
            {"per_fault": {int(e): {"x": bool(base_ok.get(e, False))} for e in fault_ids}}, "x"),
        "simulated_clearing": {"not_cleared": int((~sf.cleared).sum()),
                               "arc_faults_not_cleared": int((~sf.cleared & labels.loc[fault_ids].rf_class.eq("arc")).sum()),
                               "element_counts": {str(k): int(n) for k, n in sf.element.value_counts().items()}},
        "prefault": {"i_head_pre_max_a_windows": float(sim.i_head_pre_max_a.max()),
                     "head_pre_residual_3i0_max_a": float(sim.head_pre_residual_3i0_a.max()),
                     "u_pre_dt_min_pct": float(sim.u_pre_dt_min_pct.min()),
                     "u_pre_dt_max_pct": float(sim.u_pre_dt_max_pct.max()),
                     "quiet_u_pre_dt_min_pct": float(sq.u_pre_dt_min_pct.min())},
        "classification_self_consistency_mismatches": int(sim.class_mismatches.sum()),
    }
