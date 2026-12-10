"""Layer 3 evaluator: splits, labels, matching, metrics, tuning (plan §1, §4).

The only Layer 3 module allowed to read labels (``fault_events.parquet``,
``meter_frame_true.parquet``, the P2 scenario labels) and to use the event
record's ``event_id`` (to select a split half and to match alerts to faults).

Definitions (fixed before any run; run sheet §3):

- **Burst window** of a labelled event: from 0.5 s before the fault (the
  record's pre-trigger) to 1.0 s after clearing; a quiet window spans 1.5 s.
- **Matching:** an engine event (or a flat-baseline alert) matches the
  labelled event whose burst window contains its onset.  A test fault is
  detected if at least one alert matches it.  An alert matching no fault
  (including one in a quiet window) is a false positive.  Extra alerts on an
  already-detected fault (a split) are counted and reported, not as false
  positives.
- **Precision / recall / F1:** pooled, P = alerts matching a fault / all
  alerts, R = detected faults / faults.  Per fault type, recall uses the true
  type; precision attributes each true-positive alert to the true type of its
  fault and each false positive to the engine's predicted type.
- **Type and zone** are scored on detected faults, using the earliest
  matching alert.  Bus-level accuracy is scored where the network allows a
  bus answer (not at 671, 680 or 692, which share zone E, F8).  Error
  direction: the predicted node is an ancestor of the true bus (too far
  upstream), a descendant of it (too far downstream), or neither (wrong branch).
- **Wilson 95 % interval** for every proportion (plan §4, z = 1.96).
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd
import yaml

from src.data_source import faults as F
from src.data_source.config import PROJECT_ROOT, YEAR_CACHE_DIR

from . import fault_engine as E
from . import zones as Z

FAULT_EVENTS = PROJECT_ROOT / "results" / "faults_2024" / "fault_events.parquet"
SPLIT_YAML = PROJECT_ROOT / "config" / "fault_split.yaml"
Z95 = 1.96
NOT_BUS_RESOLVABLE = ("671", "680", "692")          # zone E (F8)

# Step D grids, objectives and tie-breaks (run sheet §2, fixed 27 Oct before any run)
GRID_RHO = tuple(np.round(np.arange(1.05, 3.0001, 0.05), 2))
GRID_WINDOW = tuple(range(1, 11))
GRID_TOL = tuple(np.round(np.arange(0.05, 0.5001, 0.05), 2))
GRID_DELTA = tuple(np.round(np.arange(0.25, 3.0001, 0.25), 2))


# --------------------------------------------------------------------------
# Intervals
# --------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = Z95) -> dict:
    """Wilson score interval (plan §4)."""
    if n == 0:
        return {"k": int(k), "n": 0, "p": None, "lo": None, "hi": None}
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return {"k": int(k), "n": int(n), "p": p, "lo": max(0.0, c - h), "hi": min(1.0, c + h)}


# --------------------------------------------------------------------------
# Labels and splits
# --------------------------------------------------------------------------

def load_split(path: str | Path = SPLIT_YAML) -> dict:
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {k: [int(x) for x in d[k]] for k in ("faults_tune", "faults_test", "quiet_tune", "quiet_test")}


def _ist_ms(ts) -> int:
    return int(pd.Timestamp(ts).tz_localize("Asia/Kolkata").value // 1_000_000)


def load_labels(path: str | Path = FAULT_EVENTS) -> pd.DataFrame:
    """Labelled events with their burst windows (epoch ms) and true zones."""
    ev = pd.read_parquet(path).set_index("event_id").sort_index()
    t_ev = ev.step + pd.to_timedelta(ev.offset_s, unit="s")
    start = t_ev - pd.Timedelta(seconds=F.PRE_S)
    n = []
    for r in ev.itertuples():
        if r.kind == "fault":
            n.append(sum(F.burst_lengths(float(r.t_clear_s))))
        else:
            n.append(F.N_PRE + F.N_POST)
    out = pd.DataFrame(index=ev.index)
    out["kind"] = ev.kind
    out["ftype"] = ev.ftype
    out["phases"] = ev.phases
    out["bus"] = ev.bus
    out["rf_class"] = np.where(ev.rf_model == "arc", "arc",
                               ev.rf_ohm.map(lambda r: "" if pd.isna(r) else f"{r:g}"))
    out["t_event_ms"] = [_ist_ms(t) for t in t_ev]
    out["win_start_ms"] = [_ist_ms(t) for t in start]
    out["win_end_ms"] = out.win_start_ms + np.asarray(n) * F.SAMPLE_MS
    out["t_clear_s"] = ev.t_clear_s
    out["element"] = ev.element
    out["zone"] = [Z.zone_of_bus(b) if k == "fault" else None for b, k in zip(ev.bus, ev.kind)]
    return out


def read_docs(path: str | Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def select_docs(docs: Iterable[dict], event_ids: Iterable[int]) -> list[dict]:
    """The burst documents of a split half (by the record's event_id)."""
    ids = set(int(x) for x in event_ids)
    return [d for d in docs if int(d["event_id"]) in ids]


# --------------------------------------------------------------------------
# Matching
# --------------------------------------------------------------------------

def match_onsets(onsets_ms: Iterable[int], labels: pd.DataFrame) -> list[Optional[int]]:
    """Event id whose burst window contains each onset (None if none)."""
    lab = labels.sort_values("win_start_ms")
    s, e, ids = lab.win_start_ms.to_numpy(), lab.win_end_ms.to_numpy(), lab.index.to_numpy()
    out = []
    for t in onsets_ms:
        k = int(np.searchsorted(s, t, side="right")) - 1
        out.append(int(ids[k]) if k >= 0 and t <= e[k] else None)
    return out


def events_table(events: list, labels: pd.DataFrame) -> pd.DataFrame:
    df = pd.DataFrame([e.record() for e in events])
    if df.empty:
        df = pd.DataFrame(columns=["onset_ms"])
    df["matched"] = match_onsets(df.onset_ms, labels)
    return df


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

def _rel(node: Optional[str], true_bus: str) -> str:
    if node is None:
        return "no_dt_detection"
    if node == true_bus:
        return "same_node"
    if node in Z.path_to_root(true_bus):
        return "upstream"
    if true_bus in Z.path_to_root(node):
        return "downstream"
    return "wrong_branch"


def detection_metrics(ev: pd.DataFrame, labels: pd.DataFrame, fault_ids, quiet_ids,
                      pred_type_col: Optional[str] = "ftype") -> dict:
    lab_f = labels.loc[list(fault_ids)]
    fault_set = set(fault_ids)
    m = ev.matched
    is_tp = m.isin(fault_set)
    n_alerts = int(len(ev))
    tp_alerts = int(is_tp.sum())
    fp = int((~is_tp).sum())
    detected = set(m[is_tp].astype(int))
    rec = wilson(len(detected), len(fault_set))
    prec = wilson(tp_alerts, n_alerts)
    out = {"alerts": n_alerts, "tp_alerts": tp_alerts, "false_positives": fp,
           "precision": prec, "recall": rec, "f1": _f1(prec["p"], rec["p"]),
           "quiet_windows_with_alarm": wilson(len(set(m[m.isin(set(quiet_ids))].astype(int))), len(quiet_ids)),
           "faults_with_more_than_one_alert": int((m[is_tp].value_counts() > 1).sum())}
    per_type = {}
    for t in E.TYPES:
        ids = set(lab_f.index[lab_f.ftype == t])
        tp_t = int(m[is_tp].isin(ids).sum())
        fp_t = int(((~is_tp) & (ev[pred_type_col] == t)).sum()) if pred_type_col else 0
        r = wilson(len(detected & ids), len(ids))
        p = wilson(tp_t, tp_t + fp_t)
        per_type[t] = {"precision": p, "recall": r, "f1": _f1(p["p"], r["p"])}
    out["per_type"] = per_type
    for col, name in (("rf_class", "per_rf_class"), ("bus", "per_bus")):
        out[name] = {str(v): wilson(len(detected & set(g.index)), len(g))
                     for v, g in lab_f.groupby(col)}
    out["detected_ids"] = sorted(detected)
    return out


def _f1(p, r):
    return None if not p or not r else 2 * p * r / (p + r)


def first_alert(ev: pd.DataFrame, fault_ids) -> pd.DataFrame:
    """Earliest matching alert per detected fault."""
    tp = ev[ev.matched.isin(set(fault_ids))].sort_values("onset_ms")
    return tp.groupby("matched").head(1).set_index("matched")


def type_metrics(first: pd.DataFrame, labels: pd.DataFrame) -> dict:
    lab = labels.loc[first.index]
    true, pred = lab.ftype, first.ftype.fillna("undetermined")
    ok = (true == pred)
    two = {"LL": "2PH", "LLG": "2PH"}
    ok2 = true.replace(two) == pred.replace(two)
    conf = pd.crosstab(true, pred).to_dict()
    sub = lab.ftype.isin(["LL", "LLG"])
    return {"accuracy_4class": wilson(int(ok.sum()), len(ok)),
            "accuracy_merged_two_phase": wilson(int(ok2.sum()), len(ok2)),
            "confusion_true_by_pred": {str(p): {str(t): int(n) for t, n in col.items()} for p, col in conf.items()},
            "ll_llg_confusion": pd.crosstab(true[sub], pred[sub]).to_dict(),
            "per_type_accuracy": {t: wilson(int(ok[true == t].sum()), int((true == t).sum())) for t in E.TYPES},
            "per_rf_class_accuracy": {str(c): wilson(int(ok[lab.rf_class == c].sum()), int((lab.rf_class == c).sum()))
                                      for c in sorted(lab.rf_class.unique())}}


def zone_metrics(first: pd.DataFrame, labels: pd.DataFrame) -> dict:
    lab = labels.loc[first.index]
    ok = first.zone == lab.zone
    base_ok = first.baseline_zone == lab.zone
    rel = pd.Series([_rel(n, b) for n, b in zip(first.zone_node, lab.bus)], index=first.index)
    wrong = ~ok
    bus_ok_mask = ~lab.bus.isin(NOT_BUS_RESOLVABLE)
    bus_ok = first.zone_node[bus_ok_mask] == lab.bus[bus_ok_mask]
    out = {"accuracy": wilson(int(ok.sum()), len(ok)),
           "baseline_deepest_dt_accuracy": wilson(int(base_ok.sum()), len(base_ok)),
           "per_type": {t: wilson(int(ok[lab.ftype == t].sum()), int((lab.ftype == t).sum())) for t in E.TYPES},
           "per_rf_class": {str(c): wilson(int(ok[lab.rf_class == c].sum()), int((lab.rf_class == c).sum()))
                            for c in sorted(lab.rf_class.unique())},
           "per_true_zone": {str(z): wilson(int(ok[lab.zone == z].sum()), int((lab.zone == z).sum()))
                             for z in sorted(lab.zone.unique())},
           "baseline_per_type": {t: wilson(int(base_ok[lab.ftype == t].sum()), int((lab.ftype == t).sum()))
                                 for t in E.TYPES},
           "confusion_true_by_pred": {str(p): {str(t): int(n) for t, n in col.items()}
                                      for p, col in pd.crosstab(lab.zone, first.zone.fillna("none")).to_dict().items()},
           "bus_level_accuracy": wilson(int(bus_ok.sum()), int(bus_ok_mask.sum())),
           "error_direction": {k: int(v) for k, v in rel[wrong].value_counts().items()},
           "baseline_error_direction": {k: int(v) for k, v in pd.Series(
               [_rel(b, t) for b, t in zip(first.baseline_bus, lab.bus)], index=first.index)[~base_ok]
               .value_counts().items()}}
    return out


def timing_metrics(first: pd.DataFrame, labels: pd.DataFrame) -> dict:
    lab = labels.loc[first.index]
    delay = (first.onset_ms - lab.t_event_ms).astype(float)
    obs = first.clearing_ms.astype(float) / 1e3
    diff = first.t_expected_clear_s.astype(float) - obs
    clr_err = obs - lab.t_clear_s

    def q(x):
        x = x[np.isfinite(x)]
        return None if not len(x) else {"n": int(len(x)), "min": float(x.min()), "p50": float(x.median()),
                                        "p95": float(np.percentile(x, 95)), "max": float(x.max())}
    return {"detection_delay_ms": q(delay),
            "detection_delay_ms_per_type": {t: q(delay[lab.ftype == t]) for t in E.TYPES},
            "observed_clearing_minus_label_s": q(clr_err),
            "idmt_expected_minus_observed_s": q(diff),
            "idmt_expected_minus_observed_s_by_element": {
                el: q(diff[lab.element == el]) for el in sorted(lab.element.unique())},
            "idmt_phase_element_inf_count": int(np.isinf(first.t_expected_clear_s.astype(float)).sum())}


def no_dip_metrics(first: pd.DataFrame, ev_an: dict, labels: pd.DataFrame, fault_ids) -> dict:
    """F2: test faults with no dip at the feeder head (head Step 1 = no_dip)."""
    ids = [e for e in fault_ids if ev_an.get(e, {}).get("head_kind") == "no_dip"
           and not ev_an[e]["head_swell"]]
    det = [e for e in ids if e in first.index]
    by_dt_step1 = [e for e in det if ev_an[e]["dt_step1"]]
    rise_only = [e for e in det if not ev_an[e]["dt_step1"] and ev_an[e]["rise"]]
    return {"no_dip_faults": len(ids), "detected": wilson(len(det), len(ids)),
            "found_by_step1_at_a_dt_meter": len(by_dt_step1), "found_only_by_current_rise": len(rise_only),
            "head_current_rise_detected": int(sum(ev_an[e]["head_rise"] for e in ids))}


def burst_facts(an: list, labels: pd.DataFrame) -> dict:
    """Per labelled event: head Step 1 kind, DT Step 1 detections, rises (from analyses)."""
    ids = match_onsets([a.t0_ms + F.N_PRE * F.SAMPLE_MS for a in an], labels)
    out: dict = {}
    for a, e in zip(an, ids):
        if e is None:
            continue
        d = out.setdefault(e, {"head_kind": None, "head_swell": False, "dt_step1": False, "rise": False,
                               "head_rise": False})
        if a.role == "feeder_head":
            d["head_kind"] = a.kind
            d["head_swell"] = "swell" in a.by
            d["head_rise"] = "current_rise" in a.by
        elif "is17036" in a.by:
            d["dt_step1"] = True
        if "current_rise" in a.by:
            d["rise"] = True
    return out


def flat_metrics(alerts_ms: list[int], labels: pd.DataFrame, fault_ids, quiet_ids) -> dict:
    m = pd.Series(match_onsets(alerts_ms, labels), dtype="object")
    fset, qset = set(fault_ids), set(quiet_ids)
    is_tp = m.isin(fset)
    detected = set(m[is_tp].astype(int))
    prec = wilson(int(is_tp.sum()), len(m))
    rec = wilson(len(detected), len(fset))
    lab_f = labels.loc[list(fault_ids)]
    return {"alerts": int(len(m)), "tp_alerts": int(is_tp.sum()), "false_positives": int((~is_tp).sum()),
            "precision": prec, "recall": rec, "f1": _f1(prec["p"], rec["p"]),
            "quiet_windows_with_alarm": wilson(len(set(m[m.isin(qset)].astype(int))), len(qset)),
            "per_type_recall": {t: wilson(len(detected & set(lab_f.index[lab_f.ftype == t])),
                                          int((lab_f.ftype == t).sum())) for t in E.TYPES},
            "per_rf_class_recall": {str(c): wilson(len(detected & set(g.index)), len(g))
                                    for c, g in lab_f.groupby("rf_class")}}


# --------------------------------------------------------------------------
# Unbalance truth (feeder head, 2024) and P2 scoring
# --------------------------------------------------------------------------

def head_weekly_truth(cache: Path = YEAR_CACHE_DIR) -> pd.DataFrame:
    """Feeder-head V_N / V_P per step from the full phasors of meter_frame_true, weekly."""
    from src.data_source.unbalance_scenarios import vu_true
    f = pd.read_parquet(Path(cache) / "meter_frame_true.parquet",
                        columns=["timestamp", "load_id", "phase", "voltage_v", "voltage_angle_deg"],
                        filters=[("load_id", "==", "feeder_head_650")])
    v = vu_true(f)
    v["week"] = v.timestamp.dt.normalize() - pd.to_timedelta(v.timestamp.dt.weekday, unit="D")
    g = v.groupby("week").vu_true_pct
    out = g.agg(samples="size", vu_max_pct="max").reset_index()
    out["share_above_limit"] = g.apply(lambda x: float((x > E.VU_LIMIT_PCT).mean())).to_numpy()
    out["exceeds"] = out.share_above_limit > E.WEEK_EXCEED_SHARE
    return out


def p2_scores(engine_weekly: pd.DataFrame, labels_weekly: pd.DataFrame) -> dict:
    """Alarm precision / recall per meter (scenario-level weekly flags)."""
    m = engine_weekly.merge(labels_weekly, on=["scenario_id", "load_id"], validate="one_to_one")
    out = {}
    for lid, g in m.groupby("load_id"):
        tp = int((g.alarm & g.exceeds_limit).sum())
        fp = int((g.alarm & ~g.exceeds_limit).sum())
        fn = int((~g.alarm & g.exceeds_limit).sum())
        out[lid] = {"positives": int(g.exceeds_limit.sum()), "alarms": int(g.alarm.sum()),
                    "precision": wilson(tp, tp + fp), "recall": wilson(tp, tp + fn)}
    return out


# --------------------------------------------------------------------------
# Step D: tuning on the tuning half only
# --------------------------------------------------------------------------

def best_plateau_middle(grid, scores) -> tuple[float, list]:
    """Middle of the best plateau: the longest run of consecutive grid values
    with the maximum score (ties: the lowest run); its middle value, the lower
    middle when the run has an even length."""
    scores = np.asarray(scores, float)
    best = np.nanmax(scores)
    runs, cur = [], []
    for k, s in enumerate(scores):
        if s == best:
            cur.append(k)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    run = max(runs, key=len)                        # max() keeps the first (lowest) on ties
    return grid[run[(len(run) - 1) // 2]], [grid[k] for k in run]


def tune(docs_tune: list[dict], labels: pd.DataFrame, split: dict) -> dict:
    """Run sheet Step D, in order: rho*, coincidence window, phase-balance
    tolerance, delta (decisions of 27 Oct for the rho* objective and merging)."""
    relay = E.load_relay()
    bursts = [E.burst_from_doc(d) for d in docs_tune]
    ft, qt = split["faults_tune"], split["quiet_tune"]
    ft_set, qt_set = set(ft), set(qt)
    # rho* --------------------------------------------------------------------
    an0 = [E.analyse(b, GRID_RHO[0]) for b in bursts]
    facts = burst_facts(an0, labels)
    # decision 27 Oct: the tuning faults with no IS 17036 detection (dip, interruption, swell) at the head
    target = sorted(e for e in ft if facts[e]["head_kind"] == "no_dip" and not facts[e]["head_swell"])
    rho_curve = []
    an_by_rho = {}
    for r in GRID_RHO:
        an = [E.analyse(b, r) for b in bursts]
        an_by_rho[r] = an
        ids = match_onsets([a.onset_ms if a.detected else -1 for a in an], labels)
        rise_found = {e for a, e in zip(an, ids) if a.detected and "current_rise" in a.by and e in set(target)}
        quiet_det = sum(1 for a, e in zip(an, ids) if a.detected and (e in qt_set or e is None))
        rho_curve.append({"rho": float(r), "recall": len(rise_found) / len(target) if target else None,
                          "found": len(rise_found), "target": len(target), "quiet_detections": quiet_det})
    feas = [c for c in rho_curve if c["quiet_detections"] == 0]
    if not feas:
        return {"stop": "no rho* gives zero events on the tuning quiet windows", "rho_curve": rho_curve}
    best_rec = max(c["found"] for c in feas)
    rho_star = max(c["rho"] for c in feas if c["found"] == best_rec)
    an = an_by_rho[rho_star]
    # coincidence window ----------------------------------------------------------
    win_curve = []
    for w in GRID_WINDOW:
        evs = E.merge(an, w)
        mt = match_onsets([e.onset_ms for e in evs], labels)
        per_fault = pd.Series([x for x in mt if x in ft_set]).value_counts()
        # an event merging two different faults: its members' bursts match two fault windows
        two = 0
        for e in evs:
            ids = {x for x in match_onsets([a.t0_ms + F.N_PRE * F.SAMPLE_MS for a in e.members], labels)
                   if x in ft_set}
            two += len(ids) > 1
        win_curve.append({"window_samples": w, "faults_split": int((per_fault > 1).sum()),
                          "events_merging_two_faults": two, "events": len(evs)})
    key = min((c["faults_split"], c["events_merging_two_faults"]) for c in win_curve)
    window = min(c["window_samples"] for c in win_curve
                 if (c["faults_split"], c["events_merging_two_faults"]) == key)
    # phase-balance tolerance and delta on detected tuning faults --------------
    tol_curve, delta_curve = [], []
    evs = E.merge(an, window)
    for tol in GRID_TOL:
        p = E.Params(rho_star, window, float(tol), GRID_DELTA[0])
        first = first_alert(events_table([E.finalise(_copy(e), p, relay) for e in evs], labels), ft)
        acc = type_metrics(first, labels)["accuracy_4class"]
        tol_curve.append({"balance_tol": float(tol), "accuracy": acc["p"], "correct": acc["k"], "n": acc["n"]})
    tol, tol_plateau = best_plateau_middle(GRID_TOL, [c["correct"] for c in tol_curve])
    for d in GRID_DELTA:
        p = E.Params(rho_star, window, float(tol), float(d))
        first = first_alert(events_table([E.finalise(_copy(e), p, relay) for e in evs], labels), ft)
        acc = zone_metrics(first, labels)["accuracy"]
        delta_curve.append({"delta_pp": float(d), "accuracy": acc["p"], "correct": acc["k"], "n": acc["n"]})
    delta, delta_plateau = best_plateau_middle(GRID_DELTA, [c["correct"] for c in delta_curve])
    strict = E.merge(an, window, mode="strict")
    mt = pd.Series([x for x in match_onsets([e.onset_ms for e in strict], labels) if x in ft_set]).value_counts()
    return {"frozen": {"rho_star": float(rho_star), "coincidence_samples": int(window),
                       "balance_tol": float(tol), "delta_pp": float(delta)},
            "rho_target_faults": target, "rho_curve": rho_curve, "window_curve": win_curve,
            "tol_curve": tol_curve, "tol_plateau": [float(x) for x in tol_plateau],
            "delta_curve": delta_curve, "delta_plateau": [float(x) for x in delta_plateau],
            "strict_onset_faults_split_tuning": int((mt > 1).sum())}


def _copy(e):
    import copy
    return copy.copy(e)



# ==========================================================================
# Theft engine (plan §2; Stage 2 run sheet §3-4)
# ==========================================================================
# Truth read here only: households.parquet (thief, attack, onset), the P3 label
# file (theft_kwh, offline_kwh), household_daily's true / reported kWh,
# meter_frame_true and state.parquet (true losses).

NTL_TUNE = (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-06-30"))      # run sheet §0
NTL_TEST = (pd.Timestamp("2024-07-01"), pd.Timestamp("2024-12-31"))
NTL_YEAR = (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31"))
NTL_WINDOWS = {"jul_dec_test": NTL_TEST, "jan_jun_reference": NTL_TUNE}
ENERGY_THEFT = ("h1", "h2", "h3", "h4")                                   # N4
TARIFF_SHIFT = ("h5", "h6")


def load_household_labels(cache: Path = YEAR_CACHE_DIR) -> pd.DataFrame:
    """household -> dt, thief, attack, onset (Timestamp or NaT)."""
    h = pd.read_parquet(Path(cache) / "households.parquet",
                        columns=["household", "dt", "thief", "attack", "onset"])
    h["onset"] = pd.to_datetime(h.onset.replace("", None))
    return h.set_index("household")


def theft_truth(cache: Path = YEAR_CACHE_DIR) -> dict:
    """Daily energy-theft truth (h1-h4; P3: true - would-have-reported on
    attack-active days, offline days included) per feeder-day and DT-day, the
    offline meters per DT-day and the would-have-reported offline energy."""
    hh = load_household_labels(cache)
    lab = pd.read_parquet(Path(cache) / "household_daily_labels.parquet",
                          columns=["household", "date", "offline", "theft_kwh", "offline_kwh"])
    lab["dt"] = lab.household.map(hh.dt)
    lab["energy_theft_kwh"] = np.where(lab.household.map(hh.attack).isin(ENERGY_THEFT), lab.theft_kwh, 0.0)
    lab["date"] = pd.to_datetime(lab.date)
    g = lab.groupby("date")
    gd = lab.groupby(["date", "dt"])
    return {
        "feeder_theft": g.energy_theft_kwh.sum(),
        "feeder_theft_all_attacks": g.theft_kwh.sum(),
        "feeder_offline": g.offline_kwh.sum(),
        "dt_theft": gd.energy_theft_kwh.sum().unstack(),
        "dt_offline_meters": gd.offline.sum().unstack(),
    }


def bias_mae(est: pd.Series, truth: pd.Series) -> dict:
    """Bias and MAE (kWh) of an estimate against the truth, aligned on the index."""
    e, t = est.align(truth, join="inner")
    err = e - t
    return {"n": int(len(err)), "bias_kwh": float(err.mean()), "mae_kwh": float(err.abs().mean()),
            "corr": float(np.corrcoef(e, t)[0, 1]) if len(e) > 1 and t.std() > 0 else None,
            "mean_truth_kwh": float(t.mean()), "mean_estimate_kwh": float(e.mean())}


def _in(idx, w) -> np.ndarray:
    d = pd.DatetimeIndex(idx)
    return np.asarray((d >= w[0]) & (d <= w[1]))


def _dt_long(df: pd.DataFrame, name: str) -> pd.Series:
    s = df.stack()
    s.index.names = ["date", "dt"]
    return s.rename(name)


def score_feeder(estimates: dict[str, pd.Series], truth: dict) -> dict:
    """Feeder-day bias / MAE per estimate (netted, un-netted C), per window."""
    t = truth["feeder_theft"]
    return {w: {name: bias_mae(s[_in(s.index, r)], t) for name, s in estimates.items()}
            for w, r in NTL_WINDOWS.items()}


def score_dt(estimates: dict[str, pd.DataFrame], truth: dict, windows=None) -> dict:
    """DT-day bias / MAE per estimate, per window, on all DT-days and on the
    fully online DT-days (every household meter on the DT online)."""
    t = _dt_long(truth["dt_theft"], "theft")
    online = _dt_long(truth["dt_offline_meters"], "off") == 0
    out = {}
    for w, r in (windows or NTL_WINDOWS).items():
        out[w] = {}
        for name, df in estimates.items():
            e = _dt_long(df, name)
            e = e[_in(e.index.get_level_values("date"), r)]
            fo = online.reindex(e.index).fillna(False).to_numpy(bool)
            out[w][name] = {"all_dt_days": bias_mae(e, t), "fully_online_dt_days": bias_mae(e[fo], t)}
    return out


def ntl_energy_identity(window=NTL_TEST, cache: Path = YEAR_CACHE_DIR,
                        frame_cache: Optional[Path] = None) -> dict:
    """Feeder energy identity on a window (as tests/test_energy_identity.py on
    the year): head metered - billed = MV and DT losses + theft + offline +
    meter error.  Raises if it does not close within the cache's own
    tolerance (power-flow balance error x steps + float32 rounding).
    ``frame_cache``: where the theft-independent meter frames, state and
    acceptance record are read (default ``cache``; Stage 4: injection 2 reads
    its household files from ``cache`` and the v1 frames from here)."""
    cache = Path(cache)
    fcache = Path(frame_cache) if frame_cache else cache
    end = window[1] + pd.Timedelta(days=1)
    f = [("load_id", "==", "feeder_head_650"), ("timestamp", ">=", window[0]), ("timestamp", "<", end)]
    cols = ["timestamp", "load_id", "active_power_kw"]
    head_true = pd.read_parquet(fcache / "meter_frame_true.parquet", columns=cols,
                                filters=f).active_power_kw.sum() * 0.25
    head_met = pd.read_parquet(fcache / "meter_frame_metered.parquet", columns=cols,
                               filters=f).active_power_kw.sum() * 0.25
    st = pd.read_parquet(fcache / "state.parquet", columns=["timestamp", "line_losses_mw", "dt_losses_mw"],
                         filters=f[1:])
    df = [("date", ">=", window[0]), ("date", "<=", window[1])]
    hd = pd.read_parquet(cache / "household_daily.parquet",
                         columns=["date", "true_kwh", "reported_kwh", "metered_kwh"], filters=df)
    lab = pd.read_parquet(cache / "household_daily_labels.parquet", columns=["date", "theft_kwh", "offline_kwh"],
                          filters=df)
    acc = json.loads((fcache / "acceptance.json").read_text(encoding="utf-8"))
    true = hd.true_kwh.to_numpy(float)
    billed = float(np.nansum(hd.metered_kwh.to_numpy(float)))
    reported = float(np.nansum(hd.reported_kwh.to_numpy(float)))
    losses = float((st.line_losses_mw + st.dt_losses_mw).sum() * 1e3 * 0.25)
    theft, offline = float(lab.theft_kwh.sum()), float(lab.offline_kwh.sum())
    meter_error = float((head_met - head_true) - (billed - reported))
    resid = float((head_met - billed) - (losses + theft + offline + meter_error))
    tol = float(acc["feeder_balance_max_abs_mw"] * 1e3 * 0.25 * len(st) + 2.0 ** -23 * np.abs(true).sum())
    rec = {"window": [str(window[0].date()), str(window[1].date())], "steps": int(len(st)),
           "household_days": int(len(hd)), "head_metered_kwh": float(head_met), "billed_kwh": billed,
           "losses_kwh": losses, "theft_kwh": theft, "offline_kwh": offline, "meter_error_kwh": meter_error,
           "residual_kwh": resid, "tolerance_kwh": tol, "closes": bool(abs(resid) <= tol)}
    if not rec["closes"]:
        raise AssertionError(f"feeder energy identity does not close: {rec}")
    return rec


def true_losses_daily(cache: Path = YEAR_CACHE_DIR) -> pd.DataFrame:
    """True MV line and DT losses per day (kWh), from the power-flow state."""
    st = pd.read_parquet(Path(cache) / "state.parquet",
                         columns=["timestamp", "line_losses_mw", "dt_losses_mw"]).set_index("timestamp")
    d = st[["line_losses_mw", "dt_losses_mw"]] * 1e3 * 0.25
    d = d.groupby(pd.DatetimeIndex(d.index).normalize()).sum()
    d.columns = ["line_losses_kwh", "dt_losses_kwh"]
    return d


def ltech_vs_true(ltech_day: pd.DataFrame, cache: Path = YEAR_CACHE_DIR) -> dict:
    """L^_tech against the true losses (year and per window), MWh."""
    t = true_losses_daily(cache)
    out = {}
    for w, r in {"year": NTL_YEAR, **NTL_WINDOWS}.items():
        e, tt = ltech_day[_in(ltech_day.index, r)], t[_in(t.index, r)]
        out[w] = {"ltech_mwh": float(e.ltech_kw.sum() / 1e3),
                  "ltech_lines_mwh": float(e.line_losses_kw.sum() / 1e3),
                  "ltech_dts_mwh": float(e.dt_losses_kw.sum() / 1e3),
                  "true_mwh": float((tt.line_losses_kwh + tt.dt_losses_kwh).sum() / 1e3),
                  "true_lines_mwh": float(tt.line_losses_kwh.sum() / 1e3),
                  "true_dts_mwh": float(tt.dt_losses_kwh.sum() / 1e3)}
    return out


def offline_vs_true(eoff_day: pd.Series, truth: dict) -> dict:
    """E^_offline against the would-have-reported offline energy, MWh, and per day."""
    out = {}
    for w, r in {"year": NTL_YEAR, **NTL_WINDOWS}.items():
        e = eoff_day[_in(eoff_day.index, r)]
        out[w] = {"estimate_mwh": float(e.sum() / 1e3),
                  "true_mwh": float(truth["feeder_offline"][_in(truth["feeder_offline"].index, r)].sum() / 1e3),
                  "per_day": bias_mae(e, truth["feeder_offline"])}
    return out


def worked_example(est: dict, truth: dict, cache: Path = YEAR_CACHE_DIR) -> dict:
    """The plan's 2024 feeder-balance table (§2), engine-estimated and true-loss
    versions, MWh and share of the head energy."""
    cache = Path(cache)
    head_true = pd.read_parquet(cache / "meter_frame_true.parquet", columns=["load_id", "active_power_kw"],
                                filters=[("load_id", "==", "feeder_head_650")]).active_power_kw.sum() * 0.25
    t = true_losses_daily(cache)
    billed = float(est["billed"].sum())
    theft_e = float(truth["feeder_theft"].sum())

    def table(head, lines, dts, offline):
        c = head - billed
        net = c - lines - dts - offline
        mwh = {"head_energy": head, "household_metered": billed, "C_un_netted": c,
               "technical_losses_lines": lines, "technical_losses_dts": dts, "offline": offline,
               "netted_estimate": net, "true_energy_theft_h1_h4": theft_e,
               "netted_minus_true_theft": net - theft_e}
        return {**{k: v / 1e3 for k, v in mwh.items()},
                "share_of_head": {k: mwh[k] / head for k in ("C_un_netted", "technical_losses_lines",
                                                            "technical_losses_dts", "offline",
                                                            "netted_estimate", "true_energy_theft_h1_h4")},
                "un_netted_over_true_theft": c / theft_e}

    ld = est["ltech_day"]
    return {
        "units": "MWh (except share_of_head and the ratio)",
        "engine_estimated": table(float(est["head_day"].sum()), float(ld.line_losses_kw.sum()),
                                  float(ld.dt_losses_kw.sum()), float(est["eoff_day"].sum())),
        "true_losses_and_offline": table(float(head_true), float(t.line_losses_kwh.sum()),
                                         float(t.dt_losses_kwh.sum()), float(truth["feeder_offline"].sum())),
        "true_theft_all_attacks_mwh": float(truth["feeder_theft_all_attacks"].sum() / 1e3),
        "note": "engine_estimated: metered head energy, L^_tech and E^_offline; true_losses_and_offline: "
                "the plan's table (true head, true losses, would-have-reported offline energy)"}


# --------------------------------------------------------------------------
# Stage 4 (theft-engine fixes): injection 2 (Stage 4 run sheet §2)
# --------------------------------------------------------------------------
INJ2_CACHE = PROJECT_ROOT / "results" / "year_2024_inj2"


def injection_summary(cache: Path = INJ2_CACHE) -> dict:
    """Thieves per attack, onsets by month, and the share of DT-days with
    energy theft (h1-h4) active on at least one household (Wilson), per window."""
    cache = Path(cache)
    h = load_household_labels(cache)
    th = h[h.thief.astype(bool)]
    d = pd.read_parquet(cache / "household_daily.parquet", columns=["household", "date", "attack_active"])
    d["dt"] = d.household.map(h.dt)
    d["energy_theft_active"] = d.attack_active & d.household.map(h.attack).isin(ENERGY_THEFT).to_numpy()
    g = d.groupby(["dt", "date"]).energy_theft_active.any()
    dates = pd.DatetimeIndex(g.index.get_level_values("date"))
    if (cache / "reinject_info.json").exists():
        streams = json.loads((cache / "reinject_info.json").read_text(encoding="utf-8"))["streams"]
    else:                       # dataset v2: the theft draw is the generated year's own (run_info.json)
        streams = json.loads((cache / "run_info.json").read_text(encoding="utf-8"))["streams"]
        streams = [s for s in (streams.values() if isinstance(streams, dict) else streams)
                   if str(s).startswith("theft")] or streams
    return {
        "streams": streams, "households": int(len(h)), "thieves": int(len(th)),
        "thieves_per_attack": {k: int(v) for k, v in th.attack.value_counts().sort_index().items()},
        "energy_theft_h1_h4": int(th.attack.isin(ENERGY_THEFT).sum()),
        "tariff_shift_h5_h6": int(th.attack.isin(TARIFF_SHIFT).sum()),
        "onsets_by_month": {int(m): int(n) for m, n in th.onset.dt.month.value_counts().sort_index().items()},
        "onsets_by_month_and_attack": {a: {int(m): int(n) for m, n in t.onset.dt.month.value_counts().sort_index()
                                           .items()} for a, t in th.groupby("attack")},
        "dt_days_with_energy_theft_active": {
            w: wilson(int(g.to_numpy()[_in(dates, r)].sum()), int(_in(dates, r).sum()))
            for w, r in {"jan_jun": NTL_TUNE, "jul_dec": NTL_TEST, "year": NTL_YEAR}.items()},
    }


def head_gain_vs_true(g_hat: float, cache: Path = YEAR_CACHE_DIR) -> dict:
    """A1: g^ against the head meter's true gain (``run_info.json``, scoring
    only).  g^ estimates the head's reading relative to the DT meters, so it
    is compared with 1 / g_head; the remainder is the DT meters' own errors."""
    g = json.loads((Path(cache) / "run_info.json").read_text(encoding="utf-8"))["feeder_head_gain"]
    return {"g_hat": g_hat, "true_head_gain": g, "one_over_true_head_gain": 1.0 / g,
            "g_hat_times_true_gain_minus_1": g_hat * g - 1.0,
            "note": "remainder = DT meters' class-0.5S errors (not correctable without a reference)"}


def offline_households_vs_true(estimates: dict[str, pd.DataFrame], cache: Path = INJ2_CACHE) -> dict:
    """A3 vs the Stage 2 rule against ``would_have_reported_kwh`` on offline
    household-days: annual MWh, and bias / MAE / correlation per household-day
    and per feeder-day, per window."""
    lab = pd.read_parquet(Path(cache) / "household_daily_labels.parquet",
                          columns=["household", "date", "offline", "would_have_reported_kwh"])
    lab = lab[lab.offline.astype(bool)]
    lab["date"] = pd.to_datetime(lab.date)
    truth = lab.set_index(["household", "date"]).would_have_reported_kwh
    out = {}
    for name, est in estimates.items():
        s = est.stack()
        s.index.names = ["household", "date"]
        e = s.reindex(truth.index)
        if e.isna().any():
            raise ValueError(f"{name}: no estimate on some offline household-days")
        out[name] = {}
        for w, r in {"year": NTL_YEAR, **NTL_WINDOWS}.items():
            m = _in(truth.index.get_level_values("date"), r)
            et, tt = e[m], truth[m]
            fd_e, fd_t = et.groupby(level="date").sum(), tt.groupby(level="date").sum()
            out[name][w] = {"household_days": int(m.sum()), "estimate_mwh": float(et.sum() / 1e3),
                            "true_mwh": float(tt.sum() / 1e3),
                            "per_household_day": bias_mae(et, tt), "per_feeder_day": bias_mae(fd_e, fd_t)}
    return out


def annual_mwh_table(estimates: dict[str, pd.Series], truth: dict) -> dict:
    """Stage 4 §3 table: annual (and per window) MWh of each feeder estimate
    and of the true energy theft (h1-h4)."""
    out = {}
    for w, r in {"year": NTL_YEAR, **NTL_WINDOWS}.items():
        t = truth["feeder_theft"]
        out[w] = {name: float(s[_in(s.index, r)].sum() / 1e3) for name, s in estimates.items()}
        out[w]["true_energy_theft_h1_h4"] = float(t[_in(t.index, r)].sum() / 1e3)
    return out


# --------------------------------------------------------------------------
# Consumer detector scoring (run sheet §4)
# --------------------------------------------------------------------------

def fold_targets(labels: pd.DataFrame, households, fold_attacks, window) -> pd.Series:
    """Household targets for one fold and window: 1 = thief whose attack is in
    ``fold_attacks`` and active on at least one day of ``window`` (onset on or
    before its end; attacks persist after onset), 0 = honest, NaN = excluded
    (other thieves: held-out attack in tuning, other attacks in test)."""
    h = labels.reindex(list(households))
    pos = h.thief & h.attack.isin(list(fold_attacks)) & (h.onset <= pd.Timestamp(window[1]))
    y = pd.Series(np.nan, index=h.index)
    y[~h.thief.astype(bool)] = 0.0
    y[pos.astype(bool)] = 1.0
    return y


def prf(pred: np.ndarray, y: np.ndarray) -> dict:
    """Precision, recall, F1 with Wilson intervals for P and R."""
    pred, y = np.asarray(pred, bool), np.asarray(y, bool)
    tp, fp, fn = int((pred & y).sum()), int((pred & ~y).sum()), int((~pred & y).sum())
    p, r = wilson(tp, tp + fp), wilson(tp, tp + fn)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": _f1(p["p"], r["p"])}


def best_threshold(score: pd.Series, y: pd.Series) -> dict:
    """q maximising household-level F1 (flag if score >= q) over the observed
    scores; ties: the lowest q (run sheet §4 tuning step 3)."""
    s = pd.concat([score, y], axis=1, keys=["s", "y"]).dropna()
    if s.y.sum() == 0 or (s.y == 0).sum() == 0:
        raise ValueError("tuning objective undefined: no positives or no negatives (run sheet §6)")
    best = None
    for q in np.unique(s.s.to_numpy()):
        pred = s.s.to_numpy() >= q
        f1 = prf(pred, s.y.to_numpy() == 1)["f1"] or 0.0
        if best is None or f1 > best[1]:
            best = (float(q), f1)
    return {"q": best[0], "f1": best[1], "positives": int(s.y.sum()), "negatives": int((s.y == 0).sum())}


PR_POINTS = 201          # stored points per PR curve (evenly spaced over the thresholds)


def pr_curve(score: pd.Series, y: pd.Series) -> dict:
    """Precision-recall curve and average precision (scikit-learn)."""
    from sklearn.metrics import average_precision_score, precision_recall_curve
    s = pd.concat([score, y], axis=1, keys=["s", "y"]).dropna()
    p, r, t = precision_recall_curve(s.y.to_numpy(), s.s.to_numpy())
    keep = np.unique(np.linspace(0, len(t) - 1, min(len(t), PR_POINTS)).round().astype(int))
    return {"average_precision": float(average_precision_score(s.y.to_numpy(), s.s.to_numpy())),
            "prevalence": float(s.y.mean()), "points": int(len(t)), "stored_points": int(len(keep)),
            "precision": [float(x) for x in p[keep]], "recall": [float(x) for x in r[keep]],
            "thresholds": [float(x) for x in t[keep]]}


def fold_metrics(score: pd.Series, y: pd.Series, q: float) -> dict:
    s = pd.concat([score, y], axis=1, keys=["s", "y"]).dropna()
    m = prf(s.s.to_numpy() >= q, s.y.to_numpy() == 1)
    return {"q": q, "households_scored": int(len(s)), "positives": int(s.y.sum()), **m,
            "pr_curve": pr_curve(score, y)}


def macro(per_fold: dict, folds) -> dict:
    """Unweighted means of precision, recall, F1 and AP over ``folds``."""
    def mean(f):
        v = [f(per_fold[k]) for k in folds]
        v = [x for x in v if x is not None]
        return float(np.mean(v)) if v else None
    return {"folds": list(folds), "precision": mean(lambda m: m["precision"]["p"]),
            "recall": mean(lambda m: m["recall"]["p"]), "f1": mean(lambda m: m["f1"]),
            "average_precision": mean(lambda m: m["pr_curve"]["average_precision"])}


def by_onset_month(scores: dict[str, pd.Series], q: dict[str, float], labels: pd.DataFrame,
                   groups: dict[str, tuple]) -> dict:
    """Recall by onset month, pooled over the folds of each group, each thief
    scored in the fold that holds its attack out (Wilson intervals)."""
    out = {}
    for g, folds in groups.items():
        rows = []
        for k in folds:
            th = labels[labels.thief.astype(bool) & (labels.attack == k)]
            s = scores[k].reindex(th.index)
            rows.append(pd.DataFrame({"month": th.onset.dt.month, "hit": s >= q[k], "scored": s.notna()}))
        r = pd.concat(rows)
        r = r[r.scored]
        out[g] = {int(m): wilson(int(d.hit.sum()), len(d)) for m, d in r.groupby("month")}
    return out

# --------------------------------------------------------------------------
# Consumer detector, Stage 4 (Stage 4 run sheet §4): monthly metrics and diagnostics
# --------------------------------------------------------------------------
# Inputs: per fold and variant, per-day flags (1 flagged, 0 benign, -1 offline),
# day scores and the B1 "added" mask of every household over a window.
BUDGETS = (0.01, 0.02, 0.05)                       # B7: monthly inspection budgets


def month_targets(labels: pd.DataFrame, households, fold_attacks, month_end) -> pd.Series:
    """Targets for one month: 1 = thief of ``fold_attacks`` active on at least
    one day of the month (onset on or before its end), 0 = honest, NaN =
    excluded (as :func:`fold_targets`)."""
    return fold_targets(labels, households, fold_attacks, (None, month_end))


def monthly_shares(flags: np.ndarray, scores: np.ndarray, days: pd.DatetimeIndex) -> dict:
    """Per month: (flag share, mean day score, online days) per household,
    NaN where the household has no online day that month."""
    out = {}
    for m in np.unique(days.month):
        sel = np.asarray(days.month == m)
        f, s = flags[:, sel], scores[:, sel]
        on = f >= 0
        n = on.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            share = np.where(n > 0, (f == 1).sum(axis=1) / n, np.nan)
            mean = np.where(n > 0, np.nansum(np.where(on, s, 0.0), axis=1) / n, np.nan)
        out[int(m)] = (share, mean, n)
    return out


def budget_k(budget: float, n: int) -> int:
    """Households inspected at ``budget`` of ``n`` scored households:
    round(budget x n), at least 1 [our choice of rounding]."""
    return max(1, int(round(budget * n)))


def precision_at_budgets(flags: np.ndarray, scores: np.ndarray, days: pd.DatetimeIndex, ids,
                         labels: pd.DataFrame, fold_attacks, budgets=BUDGETS) -> dict:
    """B7, one fold: each month, households ranked by that month's flag share
    (ties: the month's mean day score [our choice], then household order); the
    top round(b x scored) are inspected.  Precision (Wilson) against the month's
    prevalence (the random-inspection baseline); pooled over months as
    sum TP / sum inspected."""
    ms = monthly_shares(flags, scores, days)
    out = {"months": {}, "pooled": {}}
    tot = {b: [0, 0] for b in budgets}
    for m, (share, mean, n) in ms.items():
        end = pd.Timestamp(days[days.month == m][-1])
        y = month_targets(labels, ids, fold_attacks, end).to_numpy()
        ok = (n > 0) & ~np.isnan(y)
        idx = np.flatnonzero(ok)
        order = idx[np.lexsort((np.arange(len(idx)), -mean[idx], -share[idx]))]
        pos = int(y[ok].sum())
        rec = {"scored": int(ok.sum()), "positives": pos, "prevalence": pos / ok.sum() if ok.any() else None}
        for b in budgets:
            k = budget_k(b, int(ok.sum()))
            tp = int(y[order[:k]].sum())
            rec[f"precision_at_{b:g}"] = wilson(tp, k)
            tot[b][0] += tp
            tot[b][1] += k
        out["months"][m] = rec
    pos = sum(r["positives"] for r in out["months"].values())
    sc = sum(r["scored"] for r in out["months"].values())
    out["pooled"] = {f"precision_at_{b:g}": wilson(*tot[b]) for b in budgets}
    out["pooled"]["prevalence"] = pos / sc if sc else None
    return out


def recall_by_month(flags: np.ndarray, scores: np.ndarray, days: pd.DatetimeIndex, ids,
                    labels: pd.DataFrame, fold_attacks, q: float) -> dict:
    """Recall per month: positives of the month (active thieves of the fold's
    attack) whose flag share that month is at least q [our choice: the frozen
    window threshold applied to the monthly share]."""
    ms = monthly_shares(flags, scores, days)
    out = {}
    for m, (share, _, n) in ms.items():
        end = pd.Timestamp(days[days.month == m][-1])
        y = month_targets(labels, ids, fold_attacks, end).to_numpy()
        p = (y == 1) & (n > 0)
        out[m] = wilson(int((share[p] >= q).sum()), int(p.sum()))
    return out


def honest_flag_share_by_month(flags: dict, days: pd.DatetimeIndex, ids, labels: pd.DataFrame) -> dict:
    """Drift diagnostic: honest households' flagged-day share by month, pooled
    over the folds in ``flags`` (fold -> (households, days) int8)."""
    honest = ~labels.reindex(list(ids)).thief.astype(bool).to_numpy()
    out = {}
    for m in np.unique(days.month):
        sel = np.asarray(days.month == m)
        k = n = 0
        for f in flags.values():
            x = f[honest][:, sel]
            k += int((x == 1).sum())
            n += int((x >= 0).sum())
        out[int(m)] = wilson(k, n)
    return out


def absorption(flags: dict, added: dict, days: pd.DatetimeIndex, ids, labels: pd.DataFrame) -> dict:
    """Absorption diagnostic (``update`` only): for each thief and fold, per
    month after its onset in which B1 adds days (July-November in the test
    phase), the share of its attacked online days that the model classified
    benign and B1 added to its benign set.  Pooled over folds by attack type
    and onset month, plus the per-thief distribution (median, 90th percentile)."""
    lab = labels.reindex(list(ids))
    thief = np.flatnonzero(lab.thief.astype(bool).to_numpy())
    onset = lab.onset.to_numpy()
    add_months = sorted({int(m) for f in added.values() for m in days.month[added_any(f)]})
    rows = []
    for fold, a in added.items():
        f = flags[fold]
        for i in thief:
            att = (days >= onset[i]) & (f[i] >= 0)
            for m in add_months:
                sel = att & np.asarray(days.month == m)
                if sel.any():
                    rows.append({"fold": fold, "household": ids[i], "attack": lab.attack.iloc[i],
                                 "onset_month": int(pd.Timestamp(onset[i]).month), "month": m,
                                 "attacked_days": int(sel.sum()), "absorbed": int(a[i, sel].sum())})
    r = pd.DataFrame(rows)
    if r.empty:
        return {"months_with_updates": add_months, "thief_months": 0}
    per_thief = r.groupby(["fold", "household"])[["absorbed", "attacked_days"]].sum()
    share = per_thief.absorbed / per_thief.attacked_days
    ho = r[r.fold == r.attack]                       # the fold that holds the thief's attack out (scored there)
    return {
        "months_with_updates": add_months, "thief_fold_months": int(len(r)),
        "pooled": wilson(int(r.absorbed.sum()), int(r.attacked_days.sum())),
        "held_out_fold_only": wilson(int(ho.absorbed.sum()), int(ho.attacked_days.sum())),
        "by_attack": {k: wilson(int(g.absorbed.sum()), int(g.attacked_days.sum())) for k, g in r.groupby("attack")},
        "by_onset_month": {int(k): wilson(int(g.absorbed.sum()), int(g.attacked_days.sum()))
                           for k, g in r.groupby("onset_month")},
        "by_month": {int(k): wilson(int(g.absorbed.sum()), int(g.attacked_days.sum())) for k, g in r.groupby("month")},
        "per_thief_fold_share": {"n": int(len(share)), "median": float(share.median()),
                                 "p90": float(share.quantile(0.9)), "mean": float(share.mean())},
    }


def added_any(a: np.ndarray) -> np.ndarray:
    """Days on which B1 added at least one household's day."""
    return a.any(axis=0)


# --------------------------------------------------------------------------
# SGCC check: Zheng Wide & Deep CNN (run sheet §5)
# --------------------------------------------------------------------------
SGCC_TEST_POOL = YEAR_CACHE_DIR / "sgcc_detector_test.parquet"
# Zheng et al. 2018 Table III, Wide & Deep CNN at an 80 % training ratio
ZHENG_TABLE_III_80 = {"auc": 0.7815, "map_at_100": 0.9503, "map_at_200": 0.9093}


def sgcc_test_flags(path: Path = SGCC_TEST_POOL) -> pd.Series:
    """CONS_NO -> FLAG of the SGCC test pool (scoring only)."""
    d = pd.read_parquet(path, columns=["CONS_NO", "FLAG"])
    return d.set_index("CONS_NO").FLAG.astype(int)


def map_at_n(score: np.ndarray, y: np.ndarray, n: int) -> float:
    """Zheng §V: MAP@N = (1 / r) sum_{i=1..r} P@k_i, k_i the rank of the i-th
    thief among the top N by score, r the number of thieves in the top N."""
    order = np.argsort(-np.asarray(score), kind="stable")[:n]
    hits = np.asarray(y)[order] == 1
    if not hits.any():
        return 0.0
    k = np.flatnonzero(hits) + 1
    return float(np.mean(np.arange(1, len(k) + 1) / k))


def threshold_max_f1(score: np.ndarray, y: np.ndarray) -> float:
    """Threshold maximising F1 (flag if score >= t); ties: the lowest t."""
    from sklearn.metrics import precision_recall_curve
    p, r, t = precision_recall_curve(y, score)
    f1 = np.where(p[:-1] + r[:-1] > 0, 2 * p[:-1] * r[:-1] / np.maximum(p[:-1] + r[:-1], 1e-300), 0.0)
    return float(t[int(np.flatnonzero(f1 == f1.max())[0])])


def sgcc_full_flags(path: Optional[Path] = None) -> np.ndarray:
    """FLAG of every consumer of the full SGCC file, in file row order
    (Stage 4 C1; the order :func:`sgcc.load_matrix` keeps)."""
    from src.data_source.config import SGCC_FALLBACK_PATH
    return pd.read_csv(path or SGCC_FALLBACK_PATH, usecols=["FLAG"]).FLAG.to_numpy(np.int64)


def sgcc_rank_metrics(score: np.ndarray, y: np.ndarray) -> dict:
    """AUC, MAP@100 and MAP@200 (Zheng §V; no operating point: no validation set)."""
    from sklearn.metrics import roc_auc_score
    score, y = np.asarray(score), np.asarray(y)
    return {"n": int(len(y)), "thieves": int(y.sum()), "auc": float(roc_auc_score(y, score)),
            "map_at_100": map_at_n(score, y, 100), "map_at_200": map_at_n(score, y, 200)}


def sgcc_metrics(score: pd.Series, flags: pd.Series, threshold: float) -> dict:
    """AUC, MAP@100 / @200, P / R / F1 at ``threshold`` (Wilson) and the PR curve."""
    from sklearn.metrics import roc_auc_score
    s, y = score.align(flags, join="inner")
    s, y = s.to_numpy(), y.to_numpy()
    return {"n": int(len(y)), "thieves": int(y.sum()), "auc": float(roc_auc_score(y, s)),
            "map_at_100": map_at_n(s, y, 100), "map_at_200": map_at_n(s, y, 200),
            "threshold": threshold, **prf(s >= threshold, y == 1),
            "pr_curve": pr_curve(pd.Series(s), pd.Series(y.astype(float)))}


# --------------------------------------------------------------------------
# Thermal engine (plan §3; Stage 3 run sheet §3, §5)
# --------------------------------------------------------------------------

THERMAL_WARMUP = pd.Timestamp("2024-01-01")        # run sheet §3: excluded from every metric
THERMAL_TEST = (pd.Timestamp("2024-05-01"), pd.Timestamp("2024-12-31"))
TRUE_FRAME = YEAR_CACHE_DIR / "meter_frame_true.parquet"


def thermal_true_current_check(theta_h_end_metered: np.ndarray, theta_h_max_metered: np.ndarray,
                               ambient: np.ndarray, cache: Path = YEAR_CACHE_DIR) -> dict:
    """Run sheet §3: each DT once on the true currents (parameter set ``main``);
    the largest hot-spot difference to the metered reference (warm-up day excluded)."""
    from . import thermal as TH
    idx, i_true = TH.read_dt_currents(cache / TRUE_FRAME.name)
    p = TH.dt_params(TH.read_dts(cache / "dts.parquet"), "main")
    r = TH.reference_run(p, TH.load_factor(i_true, TH.rated_current()), ambient)
    keep = np.asarray(idx.normalize() != THERMAL_WARMUP)
    d_end = r["theta_h_end"][keep] - theta_h_end_metered[keep]
    d_max = r["theta_h_max"][keep] - theta_h_max_metered[keep]
    j, n = np.unravel_index(int(np.argmax(np.abs(d_end))), d_end.shape)
    rise = r["theta_h_max"][keep] - np.asarray(ambient)[keep][:, None]
    jr, nr = np.unravel_index(int(np.argmax(rise)), rise.shape)
    return {"max_abs_diff_theta_h_k": float(np.abs(d_end).max()),
            "at": {"timestamp": str(idx[keep][j]), "dt": TH.dt_names()[n]},
            "max_abs_diff_step_peak_k": float(np.abs(d_max).max()),
            "mean_diff_k": float(d_end.mean()),
            "per_dt_max_abs_diff_k": dict(zip(TH.dt_names(), np.abs(d_end).max(axis=0).round(4).tolist())),
            "true_peak_theta_h_c": float(r["theta_h_max"][keep].max()),
            "true_peak_rise_k": {"value": float(rise.max()), "dt": TH.dt_names()[nr],
                                 "timestamp": str(idx[keep][jr])}}


# Step E metrics (run sheet §5), fixed before the test run
THERMAL_HORIZONS = {"1h": 3, "6h": 23, "24h": 95}     # forecast steps 4, 24, 96 (end of each step)
THERMAL_MIN_EVENTS = 10                                # T4: P / R only with >= 10 event DT-days
THERMAL_BOOT_N = 2000
THERMAL_BOOT_SEED = 20261028


def _rmse_mae(e: np.ndarray) -> dict:
    e = np.asarray(e, float)
    return {"rmse": float(np.sqrt(np.mean(e ** 2))), "mae": float(np.mean(np.abs(e))), "n": int(e.size)}


def hot_spot_errors(th: np.ndarray, ref_th: np.ndarray, names) -> dict:
    """theta_h forecast vs reference, [origin, 96, DT]: RMSE / MAE at 1, 6, 24 h and over all 96
    steps, pooled over DTs and origins and per DT."""
    e = th - ref_th
    out = {"pooled": {h: _rmse_mae(e[:, i, :]) for h, i in THERMAL_HORIZONS.items()}}
    out["pooled"]["all_96"] = _rmse_mae(e)
    out["per_dt"] = {n: {**{h: _rmse_mae(e[:, i, j]) for h, i in THERMAL_HORIZONS.items()},
                         "all_96": _rmse_mae(e[:, :, j])} for j, n in enumerate(names)}
    return out


def load_errors(fc: np.ndarray, actual: np.ndarray, names, n_ph: int = 3) -> dict:
    """K_p forecast vs actual (diagnostic), [origin, 96, series]: pooled and per DT (over its phases)."""
    e = fc - actual
    return {"pooled": _rmse_mae(e),
            "per_dt": {n: _rmse_mae(e[:, :, j * n_ph:(j + 1) * n_ph]) for j, n in enumerate(names)}}


def lol_errors(lol_fc: np.ndarray, lol_ref: np.ndarray) -> dict:
    """Daily loss-of-life error |L^ - L| per DT-day (h of normal life per day), [origin, DT]."""
    e = np.abs(lol_fc - lol_ref)
    return {"mean_h": float(e.mean()), "median_h": float(np.median(e)), "p95_h": float(np.percentile(e, 95)),
            "n_dt_days": int(e.size), "reference_mean_h": float(lol_ref.mean())}


def event_metrics(fc_first: np.ndarray, ref_first: np.ndarray) -> dict:
    """One threshold, [origin, DT] first-crossing minutes after 00:00 (NaN = none).
    Event = a DT-day whose reference crosses (run sheet §3)."""
    ev, pred = ~np.isnan(ref_first), ~np.isnan(fc_first)
    det = ev & pred
    lead = ref_first[det] / 60.0
    terr = fc_first[det] - ref_first[det]
    out = {"event_dt_days": int(ev.sum()), "detected": int(det.sum()),
           "forecast_crossing_dt_days": int(pred.sum()), "forecast_only_dt_days": int((pred & ~ev).sum()),
           "lead_time_h": ({"mean": float(lead.mean()), "median": float(np.median(lead)), "min": float(lead.min()),
                            "max": float(lead.max())} if det.any() else None),
           "crossing_time_error_min": ({"mean": float(terr.mean()), "median": float(np.median(terr)),
                                        "mae": float(np.abs(terr).mean())} if det.any() else None)}
    if ev.sum() >= THERMAL_MIN_EVENTS:
        tp, fp = int(det.sum()), int((pred & ~ev).sum())
        out["precision"] = wilson(tp, tp + fp)
        out["recall"] = wilson(tp, int(ev.sum()))
    else:
        out["precision_recall"] = f"not reported: fewer than {THERMAL_MIN_EVENTS} event DT-days (T4)"
    return out


def paired_bootstrap(th: dict, ref_th: np.ndarray, lol: dict, lol_ref: np.ndarray,
                     n: int = THERMAL_BOOT_N, seed: int = THERMAL_BOOT_SEED, extra: tuple = ()) -> dict:
    """Plan §4 / run sheet §5: resample test days with replacement (a day carries all 13 DTs);
    RMSE(persistence) - RMSE(LSTM), RMSE(seasonal naive) - RMSE(LSTM) over all 96 steps, and the
    mean daily loss-of-life error difference (persistence - LSTM).  2.5th-97.5th percentiles; the
    LSTM is better only if the whole interval is above zero.

    ``extra`` (Stage 5.3): further models m in ``th`` / ``lol`` compared on the same resamples,
    RMSE(m) - RMSE(LSTM) and the loss-of-life error difference (m - LSTM), e.g. the LSTM
    without temperature against the LSTM with temperature."""
    sse = {m: ((v - ref_th) ** 2).sum(axis=(1, 2)) for m, v in th.items()}        # per day
    cnt = ref_th.shape[1] * ref_th.shape[2]
    lae = {m: np.abs(v - lol_ref).sum(axis=1) for m, v in lol.items()}             # per day
    n_dt = lol_ref.shape[1]
    days = len(ref_th)
    idx = np.random.default_rng(seed).integers(0, days, (n, days))

    def rmse(m, ix=None):
        s = sse[m] if ix is None else sse[m][ix]
        return np.sqrt(s.sum(axis=-1) / (cnt * s.shape[-1]))

    def lol_mean(m, ix=None):
        s = lae[m] if ix is None else lae[m][ix]
        return s.sum(axis=-1) / (n_dt * s.shape[-1])

    def stat(point, boot):
        lo, hi = np.percentile(boot, [2.5, 97.5])
        return {"point": float(point), "ci95": [float(lo), float(hi)], "lstm_better": bool(lo > 0)}

    out = {"resamples": n, "seed": seed, "days": days,
           "rmse_persistence_minus_lstm_k": stat(rmse("persistence") - rmse("lstm"),
                                                 rmse("persistence", idx) - rmse("lstm", idx)),
           "rmse_seasonal_naive_minus_lstm_k": stat(rmse("seasonal_naive") - rmse("lstm"),
                                                    rmse("seasonal_naive", idx) - rmse("lstm", idx)),
           "lol_error_persistence_minus_lstm_h": stat(lol_mean("persistence") - lol_mean("lstm"),
                                                      lol_mean("persistence", idx) - lol_mean("lstm", idx))}
    for m in extra:
        out[f"rmse_{m}_minus_lstm_k"] = stat(rmse(m) - rmse("lstm"), rmse(m, idx) - rmse("lstm", idx))
        out[f"lol_error_{m}_minus_lstm_h"] = stat(lol_mean(m) - lol_mean("lstm"), lol_mean(m, idx) - lol_mean("lstm", idx))
    return out


# --------------------------------------------------------------------------
# F4: interval addenda (added after results, descriptive; owner decision 2026-12-01)
# --------------------------------------------------------------------------
# Resampling helpers for intervals on stored outputs.  Nothing here changes a point estimate.

F4_RESAMPLES = 2000
F4_BLOCK_DAYS = 7                  # [our choice: weekly autocorrelation of daily energy]


def load_source_groups(cache: Path) -> pd.Series:
    """household -> eMARC source group (construction metadata, ``selection_v2.parquet``).

    Used only as the resampling unit of a cluster bootstrap (twins: households that copy one
    source are not independent; decision D3).  Evaluator only."""
    sel = pd.read_parquet(Path(cache) / "selection_v2.parquet", columns=["household", "source"])
    sel = sel.drop_duplicates("household").set_index("household").source
    if sel.isna().any():
        raise ValueError("a household has no source")
    return sel


def cluster_counts(group_of: np.ndarray, n_groups: int, rng) -> np.ndarray:
    """One cluster-bootstrap draw: ``n_groups`` groups drawn with replacement; returns how often
    each unit is taken (the multiplicity of its group).  ``group_of`` holds integer group codes
    0..n_groups-1 per unit."""
    draw = rng.integers(0, n_groups, n_groups)
    per_group = np.bincount(draw, minlength=n_groups)
    return per_group[group_of]


def block_counts(n: int, block: int, rng) -> np.ndarray:
    """One moving-block bootstrap draw over ``n`` consecutive days: ceil(n / block) overlapping
    blocks of ``block`` days with uniform random starts in 0..n-block, concatenated and cut to
    ``n`` days; returns how often each day is taken."""
    block = min(block, n)
    k = -(-n // block)
    starts = rng.integers(0, n - block + 1, k)
    idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n]
    return np.bincount(idx, minlength=n)


def percentile_ci(x, lo: float = 2.5, hi: float = 97.5) -> Optional[list]:
    """2.5th-97.5th percentiles of the finite bootstrap values (None if there are none)."""
    x = np.asarray([v for v in x if v is not None and np.isfinite(v)], float)
    if x.size == 0:
        return None
    a, b = np.percentile(x, [lo, hi])
    return [float(a), float(b)]


def mcnemar_exact(b: int, c: int) -> dict:
    """Exact two-sided McNemar test: b and c are the two kinds of discordant pair; under the null
    each discordant pair is either kind with probability 1/2 (binomial)."""
    n = b + c
    if n == 0:
        return {"b": b, "c": c, "discordant": 0, "p_two_sided": 1.0}
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return {"b": int(b), "c": int(c), "discordant": int(n), "p_two_sided": float(min(1.0, 2 * tail))}


def paired_accuracy_bootstrap(a_ok: np.ndarray, b_ok: np.ndarray, rng, n: int = F4_RESAMPLES) -> dict:
    """Paired bootstrap of accuracy(a) - accuracy(b) over the items (resample items with
    replacement; both methods are scored on the same resample), plus the exact McNemar test."""
    a_ok, b_ok = np.asarray(a_ok, bool), np.asarray(b_ok, bool)
    m = len(a_ok)
    idx = rng.integers(0, m, (n, m))
    boot = a_ok[idx].mean(axis=1) - b_ok[idx].mean(axis=1)
    return {"n_items": int(m), "resamples": n, "point": float(a_ok.mean() - b_ok.mean()),
            "ci95": percentile_ci(boot), "a_correct": int(a_ok.sum()), "b_correct": int(b_ok.sum()),
            "mcnemar": mcnemar_exact(int((a_ok & ~b_ok).sum()), int((~a_ok & b_ok).sum()))}


# --------------------------------------------------------------------------
# Phase 3: LV outage location (LV overlay).  Definitions fixed in the
# pre-registration (results/final/phase3/preregistration.md) before the test half.
# --------------------------------------------------------------------------

LV_LEVELS = ("dt", "incomer", "circuit", "device", "phase")
LV_MAX_LAG = pd.Timedelta(days=1)


def _lv_true_sets(outages: pd.DataFrame, topo) -> list:
    from src.data_source import lv_overlay as LV
    return [LV.dark_rows(topo, r.kind, r.device, r.phases) for r in outages.itertuples()]


def _lv_phases_present(topo, kind: str, device: str, rows: np.ndarray) -> frozenset:
    return frozenset(topo.truth.phase.to_numpy()[rows])


def lv_predicted_phases(topo, kind: str, device: str, op) -> frozenset:
    """Phases a prediction names: a full operation names every phase present on the device (true membership); a
    partial one names each phase whose true members on that device are at least half in its dark subset."""
    t = topo.truth
    if kind == "circuit":
        sel = (t.circuit == device).to_numpy()
    elif kind == "incomer":
        sel = (t.incomer == device).to_numpy()
    else:
        return frozenset("abc")
    rows, ph = t.row.to_numpy()[sel], t.phase.to_numpy()[sel]
    if not op.partial:
        return frozenset(ph)
    dark = np.zeros(len(t), bool)
    dark[op.dark] = True
    return frozenset(p for p in set(ph) if dark[rows[ph == p]].mean() >= 0.5)


def lv_match(outages: pd.DataFrame, topo, incs: list, which: str = "push") -> pd.DataFrame:
    """One row per true outage that operated: the matched predicted operation (greedy one-to-one by the Jaccard of
    the dark sets, decision at or after the operation and within a day) and its scores.

    Correctness: ``device`` = same device (kind and id); ``phase`` (the primary) = ``device`` and, for LV devices,
    the phases named (:func:`lv_predicted_phases`) equal the phases of the true dark set; ``dt`` / ``incomer`` /
    ``circuit`` = the hierarchical levels (the prediction is at that level or finer and agrees there)."""
    dev = topo.devices.set_index("device")
    op_rows = []
    for k, inc in enumerate(incs):
        ops, t = (inc.ops, inc.t_decision) if which == "push" else (inc.ops_log, inc.t_log)
        for j, op in enumerate(ops or []):
            op_rows.append((k, j, t, op))
    out_ok = outages[outages.operated].reset_index(drop=True)
    truth = _lv_true_sets(out_ok, topo)
    cand = []
    times = np.array([o[2] for o in op_rows], dtype="datetime64[ns]") if op_rows else np.array([], "datetime64[ns]")
    order = np.argsort(times, kind="stable")
    ts = times[order]
    for a, r in enumerate(out_ok.itertuples()):
        T = truth[a]
        if not len(T):
            continue
        lo = np.searchsorted(ts, np.datetime64(r.t_op), side="left")
        hi = np.searchsorted(ts, np.datetime64(r.t_op + LV_MAX_LAG), side="right")
        for b in order[lo:hi]:
            op = op_rows[b][3]
            inter = len(np.intersect1d(T, op.dark, assume_unique=True))
            if inter:
                cand.append((inter / (len(T) + len(op.dark) - inter), a, int(b)))
    cand.sort(key=lambda x: (-x[0], x[1], x[2]))
    used_a, used_b, match = set(), set(), {}
    for jac, a, b in cand:
        if a in used_a or b in used_b:
            continue
        used_a.add(a), used_b.add(b)
        match[a] = (b, jac)
    rows = []
    for a, r in enumerate(out_ok.itertuples()):
        T = truth[a]
        rec = {"lv_event": r.lv_event, "part": r.part, "cls": r.cls, "kind": r.kind, "device": r.device,
               "phases": "".join(sorted(_lv_phases_present(topo, r.kind, r.device, T))) if len(T) else "",
               "n_dark": len(T), "matched": a in match, "jaccard": 0.0, "t_to_locate_s": np.nan,
               **{f"ok_{lv}": False for lv in LV_LEVELS}, "pred_level": None, "pred_device": None, "pred_partial": None}
        if a in match:
            b, jac = match[a]
            _, _, t, op = op_rows[b]
            rec.update(jaccard=jac, t_to_locate_s=(t - r.t_op).total_seconds(), pred_level=op.level,
                       pred_device=op.device, pred_partial=op.partial)
            lvl = {"circuit": "circuit", "incomer": "incomer", "dt": "dt", "feeder": "feeder"}
            same = lvl.get(r.kind) == op.level and op.device == r.device
            rec["ok_device"] = bool(same)
            if r.kind in ("circuit", "incomer"):
                p_dt = dev.dt.get(op.device) if op.level in ("circuit", "incomer") else (op.device if op.level == "dt" else None)
                t_inc = dev.incomer.get(r.device)
                p_inc = dev.incomer.get(op.device) if op.level in ("circuit", "incomer") else None
                rec["ok_dt"] = p_dt == dev.dt.get(r.device)
                rec["ok_incomer"] = p_inc is not None and p_inc == t_inc
                rec["ok_circuit"] = bool(same) if r.kind == "incomer" else (op.level == "circuit" and op.device == r.device)
                rec["ok_phase"] = bool(same) and lv_predicted_phases(topo, op.level, op.device, op) == frozenset(rec["phases"])
            else:
                rec["ok_dt"] = rec["ok_incomer"] = rec["ok_circuit"] = rec["ok_phase"] = bool(same)
        rows.append(rec)
    df = pd.DataFrame(rows)
    df.attrs["n_predicted_ops"] = len(op_rows)
    df.attrs["n_unmatched_ops"] = len(op_rows) - len(used_b)
    return df


def lv_dt_baseline(outages: pd.DataFrame, topo) -> pd.DataFrame:
    """The generous DT-meter baseline: it knows the DT and the phase of every LV operation and every DT / feeder
    outage at the operation time, and never names a circuit or a pillar.  Scored like :func:`lv_match`."""
    out_ok = outages[outages.operated].reset_index(drop=True)
    truth = _lv_true_sets(out_ok, topo)
    rows = []
    for a, r in enumerate(out_ok.itertuples()):
        lv = r.kind in ("circuit", "incomer")
        rows.append({"lv_event": r.lv_event, "part": r.part, "cls": r.cls, "kind": r.kind, "n_dark": len(truth[a]),
                     "matched": len(truth[a]) > 0, "t_to_locate_s": 0.0,
                     "ok_dt": True, "ok_dt_phase": True, "ok_incomer": not lv, "ok_circuit": not lv,
                     "ok_device": not lv, "ok_phase": not lv})
    return pd.DataFrame(rows)


def lv_summary(df: pd.DataFrame, lv_events: Iterable[int], rng=None, n_boot: int = 2000) -> dict:
    """Primary and secondary metrics on the outages of the given events.  LV-protection outages = kind circuit or
    incomer of class lv.  Wilson intervals for proportions; bootstrap interval for the mean Jaccard."""
    ids = set(int(i) for i in lv_events)
    d = df[df.lv_event.isin(ids)]
    lvp = d[(d.cls == "lv") & d.kind.isin(["circuit", "incomer"])]
    out = {"n_outages": int(len(d)), "n_lv_protection": int(len(lvp))}
    if len(lvp):
        out["primary_accuracy"] = wilson(int(lvp.ok_phase.sum()), len(lvp))
        out["hierarchical"] = {lv: wilson(int(lvp[f"ok_{lv}"].sum()), len(lvp)) for lv in LV_LEVELS}
        single = lvp[lvp.phases.str.len() < 3] if "phases" in lvp else lvp.iloc[0:0]
        if len(single):
            out["primary_on_one_or_two_phase_ops"] = wilson(int(single.ok_phase.sum()), len(single))
        full = lvp[lvp.phases.str.len() == 3] if "phases" in lvp else lvp.iloc[0:0]
        if len(full):
            out["primary_on_three_phase_ops"] = wilson(int(full.ok_phase.sum()), len(full))
        for k in ("circuit", "incomer"):
            s = lvp[lvp.kind == k]
            if len(s):
                out[f"primary_on_{k}_ops"] = wilson(int(s.ok_phase.sum()), len(s))
        if "jaccard" in lvp:
            j = lvp.jaccard.to_numpy(float)
            rng = rng if rng is not None else np.random.default_rng(0)
            boot = j[rng.integers(0, len(j), (n_boot, len(j)))].mean(axis=1)
            out["extent_jaccard_mean"] = {"point": float(j.mean()), "ci95": percentile_ci(boot)}
        tt = lvp.t_to_locate_s[lvp.ok_phase].to_numpy(float)
        if len(tt):
            out["time_to_locate_s_correct"] = {"n": int(len(tt)), "median": float(np.median(tt)),
                                               "p95": float(np.percentile(tt, 95))}
    for cls in ("dt", "feeder"):
        s = d[d.kind == cls]
        if len(s):
            out[f"{cls}_accuracy"] = wilson(int(s.ok_device.sum()), len(s))
    return out


def lv_paired_time(a: pd.DataFrame, b: pd.DataFrame, lv_events: Iterable[int], rng, level: str = "ok_circuit",
                   n_boot: int = 2000) -> dict:
    """Paired comparison of time-to-locate (engine ``a`` against baseline ``b``) on the LV-protection outages both
    locate correctly at ``level``: medians, p95 and a paired bootstrap of the median difference (a - b)."""
    ids = set(int(i) for i in lv_events)
    key = ["lv_event", "part"]
    m = a.merge(b, on=key, suffixes=("_a", "_b"))
    m = m[m.lv_event.isin(ids) & (m.cls_a == "lv") & m.kind_a.isin(["circuit", "incomer"])
          & m[f"{level}_a"] & m[f"{level}_b"]]
    if not len(m):
        return {"n": 0}
    ta, tb = m.t_to_locate_s_a.to_numpy(float), m.t_to_locate_s_b.to_numpy(float)
    idx = rng.integers(0, len(m), (n_boot, len(m)))
    boot = np.median(ta[idx], axis=1) - np.median(tb[idx], axis=1)
    return {"n": int(len(m)), "level": level, "median_a_s": float(np.median(ta)), "median_b_s": float(np.median(tb)),
            "p95_a_s": float(np.percentile(ta, 95)), "p95_b_s": float(np.percentile(tb, 95)),
            "median_diff_s": float(np.median(ta) - np.median(tb)), "median_diff_ci95": percentile_ci(boot),
            "resamples": n_boot}


# ==========================================================================
# Phase 4b (results/final/phase4/phase4b_design.md; owner approval 2026-12-02)
# ==========================================================================
# Ranking metrics with resampling weights, monthly inspection lists with their false alarms, and the injection 3
# labels (read only after the method is frozen and committed, once: scripts/run_phase4b.py inj3-open).
P4B_BUDGET = 0.01
P4B_PRECISION_FOR_RECALL = 0.5


def load_inj3_household_labels() -> pd.DataFrame:
    """Injection 3's household labels (household -> dt, thief, attack, onset) from the sealed directory."""
    from . import leakage as L
    return load_household_labels(PROJECT_ROOT / L.INJ3_SEALED_DIR)


def weighted_pr(y, s, w, p_min: float = P4B_PRECISION_FOR_RECALL) -> tuple[np.ndarray, np.ndarray]:
    """Average precision and the recall at precision >= ``p_min`` of scores ``s`` against targets ``y`` (0/1), for
    every row of the weights ``w`` (resampling multiplicities; one row or many).  AP = sum over the distinct
    thresholds (descending) of (R_n - R_n-1) P_n, as scikit-learn's ``average_precision_score``; the recall at
    precision is the largest recall at a threshold whose precision is at least ``p_min`` (0 if none).  NaN where a
    row has no positive weight on a positive."""
    y, s = np.asarray(y, float), np.asarray(s, float)
    w = np.atleast_2d(np.asarray(w, float))
    order = np.argsort(-s, kind="stable")
    ys, ss, ws = y[order], s[order], w[:, order]
    last = np.r_[np.flatnonzero(np.diff(ss) != 0), len(ss) - 1]
    tp = np.cumsum(ws * ys, axis=1)[:, last]
    n = np.cumsum(ws, axis=1)[:, last]
    pos = tp[:, -1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        prec = np.where(n > 0, tp / np.where(n > 0, n, 1.0), 0.0)
        rec = np.where(pos > 0, tp / np.where(pos > 0, pos, 1.0), 0.0)
    drec = np.diff(np.hstack([np.zeros((len(w), 1)), rec]), axis=1)
    ap = (drec * prec).sum(axis=1)
    r_at = np.where(prec >= p_min, rec, 0.0).max(axis=1)
    bad = pos[:, 0] <= 0
    ap[bad], r_at[bad] = np.nan, np.nan
    return ap, r_at


def inspection_lists(months: list[dict]) -> list[tuple]:
    """Each month's ranked inspection candidates as in :func:`precision_at_budgets`: households eligible that month
    with a defined target, ranked by ``primary`` (descending), ties by ``tie`` (descending), then household order.
    ``months``: per month {"primary", "tie", "eligible", "online_days", "y"} arrays over households (y: 1 = active
    thief of the fold, 0 = honest, NaN = excluded).  Returns [(order, y, online_days)]."""
    out = []
    for m in months:
        y = np.asarray(m["y"], float)
        ok = np.asarray(m["eligible"], bool) & ~np.isnan(y)
        idx = np.flatnonzero(ok)
        order = idx[np.lexsort((np.arange(len(idx)), -np.asarray(m["tie"], float)[idx],
                                -np.asarray(m["primary"], float)[idx]))]
        out.append((order, y, np.asarray(m["online_days"], float)))
    return out


def budget_metrics(lists: list[tuple], c: Optional[np.ndarray] = None, budget: float = P4B_BUDGET) -> dict:
    """Monthly inspection at ``budget`` (top round(budget x eligible) each month, :func:`budget_k`), pooled over the
    months, on a resample with household multiplicities ``c`` (None: each household once; a resampled copy is a
    separate household).  False alarms beside the precision (design section 5):

    - ``honest_day_rate``: honest household-days spent on a list (the inspected honest households' online days of
      that month) over all honest households' online household-days, definition (a);
    - ``inspections_per_thief``: households inspected over the distinct thieves found at least once; also
      ``inspections_per_true_positive`` (= 1 / precision)."""
    n = len(lists[0][1])
    c = np.ones(n, int) if c is None else np.asarray(c, int)
    tp = ins = 0
    hd_num = hd_den = 0.0
    caught = np.zeros(n, int)
    for order, y, od in lists:
        exp = np.repeat(order, c[order])
        k = budget_k(budget, int(exp.size))
        top = exp[:k]
        tp += int((y[top] == 1).sum())
        ins += k
        hd_num += float(od[top][y[top] == 0].sum())
        hd_den += float((c * np.where(y == 0, od, 0.0)).sum())
        cnt = np.bincount(top, minlength=n)
        caught = np.maximum(caught, np.where(y == 1, cnt, 0))
    found = int(caught.sum())
    return {"tp": tp, "inspected": ins, "precision": tp / ins if ins else None,
            "honest_days_inspected": hd_num, "honest_online_days": hd_den,
            "honest_day_rate": hd_num / hd_den if hd_den else None, "thieves_found": found,
            "inspections_per_thief": ins / found if found else None,
            "inspections_per_true_positive": ins / tp if tp else None}
