"""F1 + F6 scoring: the frozen engine, the engine + R1-R3 (E1, burst-level R2) and the final F1 rule set on
the same burst documents.  Metrics reuse ``src/analytics/evaluate.py`` (matching, Wilson intervals, type
and zone accuracy definitions); the new outputs (late / untyped detections, zone and type sets, coverage)
are defined here.  Labels are never read by the rules; they are read here only, after the rules ran.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd

from src.analytics import evaluate as V
from src.analytics import fault_engine as E
from src.revision import f1_rules as F1
from src.revision import fault_rules as R

RULESETS = ("frozen", "r1r3", "final")


def run_rulesets(docs: list[dict], params: E.Params, relay: E.Relay, cfg: F1.RuleConfig,
                 which=RULESETS) -> dict:
    """{ruleset: (events, extra)}; extra holds the F1Result for 'final'."""
    out = {}
    if "frozen" in which:
        ev, an = E.run_batch(docs, params, relay)
        out["frozen"] = (ev, {"analyses": an})
    if "r1r3" in which:
        rr = R.run_batch_rules(docs, params, relay)
        out["r1r3"] = (rr.faults, {"analyses": rr.analyses, "pq": len(rr.pq_events),
                                   "restorations": len(rr.restorations)})
    if "final" in which:
        fr = F1.run_batch(docs, params, relay, cfg)
        out["final"] = (fr.faults, {"analyses": fr.analyses, "pq": len(fr.pq_events), "lv": len(fr.lv_events),
                                    "restorations": len(fr.restorations), "transients": len(fr.transients),
                                    "result": fr})
    return out


def _table(events: list, labels: pd.DataFrame) -> pd.DataFrame:
    t = V.events_table(events, labels)
    t["k"] = np.arange(len(t))
    return t


def _first(t: pd.DataFrame, ids) -> pd.DataFrame:
    tp = t[t.matched.isin(set(ids))].sort_values("onset_ms")
    return tp.groupby("matched").head(1).set_index("matched")


def fault_metrics(events: list, labels: pd.DataFrame, fault_ids: list[int], quiet_ids: list[int],
                  with_sets: bool = False) -> dict:
    """Detection, late / untyped detections, type and zone (and the F6 sets when ``with_sets``)."""
    t = _table(events, labels)
    fset = set(fault_ids)
    det_ids = sorted(set(t.matched.dropna().astype(int)) & fset)
    quiet_hit = sorted(set(t.matched.dropna().astype(int)) & set(quiet_ids))
    fp = int((~t.matched.isin(fset)).sum())
    first = _first(t, fault_ids)
    lab = labels.loc[first.index]
    t_open = lab.t_event_ms + (lab.t_clear_s.astype(float) * 1000.0)
    late = first.index[np.isfinite(t_open) & (first.onset_ms >= t_open)]
    pred = first.ftype.fillna("undetermined")
    type_ok = pred == lab.ftype
    two = {"LL": "2PH", "LLG": "2PH"}
    type2_ok = pred.replace(two) == lab.ftype.replace(two)
    zone_ok = first.zone == lab.zone
    n = len(first)
    out = {
        "detected": V.wilson(len(det_ids), len(fset)),
        "detected_ids": det_ids,
        "missed_ids": sorted(fset - set(det_ids)),
        "quiet_windows_with_alarm": V.wilson(len(quiet_hit), len(quiet_ids)) if quiet_ids else None,
        "quiet_alarm_ids": quiet_hit,
        "false_positive_alerts": fp,
        "faults_with_more_than_one_alert": int((t.matched[t.matched.isin(fset)].value_counts() > 1).sum()),
        "late_detections": {"k": int(len(late)), "ids": sorted(int(i) for i in late),
                            "definition": "first alert onset at or after the breaker opening (t_event + t_clear)"},
        "untyped_detections": {"k": int(first.ftype.isna().sum()),
                               "ids": sorted(int(i) for i in first.index[first.ftype.isna()])},
        "type_4class": V.wilson(int(type_ok.sum()), n),
        "type_merged_two_phase": V.wilson(int(type2_ok.sum()), n),
        "zone": V.wilson(int(zone_ok.sum()), n),
        "wrong_type_ids": sorted(int(i) for i in first.index[~type_ok]),
        "wrong_zone_ids": sorted(int(i) for i in first.index[~zone_ok]),
        "detection_delay_ms_max": float((first.onset_ms - lab.t_event_ms).max()) if n else None,
    }
    if with_sets and n:
        zs = [events[int(k)].f6["zones"] for k in first.k]
        ts = [events[int(k)].f6["types"] for k in first.k]
        z_single = np.array([len(z) == 1 for z in zs])
        z_in = np.array([tz in z for tz, z in zip(lab.zone, zs)])
        t_single = np.array([len(x) <= 1 for x in ts])
        t_in = np.array([(tt in x) if x else (tt == "undetermined") for tt, x in zip(lab.ftype, ts)])
        zok = zone_ok.to_numpy()
        tok = type_ok.to_numpy()
        out["f6"] = {
            "zone_coverage": V.wilson(int(z_single.sum()), n),
            "zone_accuracy_on_covered": V.wilson(int((zok & z_single).sum()), int(z_single.sum())),
            "zone_set_accuracy": V.wilson(int(z_in.sum()), n),
            "zone_strict_accuracy": V.wilson(int((zok & z_single).sum()), n),
            "zone_set_size_mean": float(np.mean([len(z) for z in zs])),
            "type_coverage": V.wilson(int(t_single.sum()), n),
            "type_accuracy_on_covered": V.wilson(int((tok & t_single).sum()), int(t_single.sum())),
            "type_set_accuracy": V.wilson(int(t_in.sum()), n),
            "type_strict_accuracy": V.wilson(int((tok & t_single).sum()), n),
            "ambiguous_zone_ids": sorted(int(i) for i, s in zip(first.index, z_single) if not s),
            "ambiguous_type_ids": sorted(int(i) for i, s in zip(first.index, t_single) if not s),
        }
    return out


def paired(frozen: dict, other: dict) -> dict:
    """Faults detected by the frozen engine and lost by the other rule set (and the reverse)."""
    a, b = set(frozen["detected_ids"]), set(other["detected_ids"])
    n = frozen["detected"]["n"]
    lost = sorted(a - b)
    return {"lost_vs_frozen": lost, "lost_k": len(lost), "gained_vs_frozen": sorted(b - a),
            "lost_rate_wilson": V.wilson(len(lost), len(a)) if a else None, "n_frozen_detected": len(a),
            "n": n}


def score_fault_set(docs, labels, fault_ids, quiet_ids, params, relay, cfg) -> dict:
    rs = run_rulesets(docs, params, relay, cfg)
    out = {k: fault_metrics(ev, labels, fault_ids, quiet_ids, with_sets=(k == "final"))
           for k, (ev, _) in rs.items()}
    for k in ("r1r3", "final"):
        out[k]["paired"] = paired(out["frozen"], out[k])
    x = rs["final"][1]
    out["final"]["rule_counts"] = {"pq_events": x["pq"], "lv_events": x["lv"], "restorations": x["restorations"],
                                   "r5_transient_runs": x["transients"]}
    out["documents"] = len(docs)
    return out


def score_windows(docs, lab: pd.DataFrame, params, relay, cfg, group_cols=("stype",)) -> dict:
    """Switching windows: windows with at least one fault event, per group, Wilson intervals."""
    rs = run_rulesets(docs, params, relay, cfg)
    out = {}
    for k, (ev, x) in rs.items():
        t = V.events_table(ev, lab)
        hit = set(t.matched.dropna().astype(int))
        r = {"all": V.wilson(len(hit & set(lab.index)), len(lab)),
             "events_outside_any_window": int(t.matched.isna().sum()), "alarm_ids": sorted(hit)}
        for col in group_cols:
            r[f"per_{col}"] = {str(g): V.wilson(len(hit & set(gg.index)), len(gg)) for g, gg in lab.groupby(col)}
        if k == "final":
            r["rule_counts"] = {"pq_events": x["pq"], "lv_events": x["lv"], "restorations": x["restorations"],
                                "r5_transient_runs": x["transients"]}
        out[k] = r
    return out


def score_sotf(docs, lab: pd.DataFrame, params, relay, cfg) -> dict:
    """Switch-onto-fault windows: every window holds a fault; detection = an event onset in the window."""
    rs = run_rulesets(docs, params, relay, cfg)
    out = {}
    ids = list(lab.index)
    for k, (ev, x) in rs.items():
        t = _table(ev, lab)
        det = sorted(set(t.matched.dropna().astype(int)) & set(ids))
        first = _first(t, ids)
        l2 = lab.loc[first.index]
        late = first.index[np.isfinite(l2.t_clear_abs_ms) & (first.onset_ms >= l2.t_clear_abs_ms)]
        before_fault = first.index[first.onset_ms < l2.t_event_ms]
        r = {"detected": V.wilson(len(det), len(ids)), "detected_ids": det, "missed_ids": sorted(set(ids) - set(det)),
             "per_stype": {str(s): V.wilson(len(set(det) & set(g.index)), len(g)) for s, g in lab.groupby("stype")},
             "late_detections": {"k": int(len(late)), "ids": sorted(int(i) for i in late)},
             "first_alert_before_fault_inception": int(len(before_fault)),
             "untyped_detections": int(first.ftype.isna().sum()),
             "type_4class": V.wilson(int((first.ftype.fillna("undetermined") == l2.ftype).sum()), len(first)),
             "zone": V.wilson(int((first.zone == l2.zone).sum()), len(first)),
             "events_outside_any_window": int(t.matched.isna().sum())}
        if k == "final" and len(first):
            zs = [ev[int(kk)].f6["zones"] for kk in first.k]
            r["zone_set_accuracy"] = V.wilson(int(sum(z in s for z, s in zip(l2.zone, zs))), len(first))
            r["zone_coverage"] = V.wilson(int(sum(len(s) == 1 for s in zs)), len(first))
            r["rule_counts"] = {"pq_events": x["pq"], "lv_events": x["lv"], "restorations": x["restorations"],
                                "r5_transient_runs": x["transients"]}
        out[k] = r
    for k in ("r1r3", "final"):
        a, b = set(out["frozen"]["detected_ids"]), set(out[k]["detected_ids"])
        out[k]["lost_vs_frozen"] = sorted(a - b)
        out[k]["lost_rate_wilson"] = V.wilson(len(a - b), len(a)) if a else None
        out[k]["lost_per_stype"] = {str(s): sorted(set(g.index) & (a - b)) for s, g in lab.groupby("stype")}
    return out
