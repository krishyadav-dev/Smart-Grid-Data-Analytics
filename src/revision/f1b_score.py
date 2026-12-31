"""F1b scoring: four rule sets on the same burst documents -- the frozen engine, engine + R1-R3 (E1), the round-1
final rule set (``f1``, frozen at tag revision-f1-cp1) and the F1b rule set (``f1b``).  Metric definitions are
those of round 1 (``src/revision/f1_score.py``: ``fault_metrics``, ``paired``, Wilson intervals of
``src/analytics/evaluate.py``); only the list of rule sets is extended.  Labels are read only after the rules ran.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.analytics import evaluate as V
from src.analytics import fault_engine as E
from src.revision import f1_rules as F1
from src.revision import f1_score as SC
from src.revision import f1b_rules as B
from src.revision import fault_rules as R

RULESETS = ("frozen", "r1r3", "f1", "f1b")
WITH_SETS = ("f1", "f1b")


def run_rulesets(docs: list[dict], params, relay, cfg_f1: F1.RuleConfig, cfg_f1b: B.F1bConfig,
                 which=RULESETS) -> dict:
    out = {}
    if "frozen" in which:
        ev, an = E.run_batch(docs, params, relay)
        out["frozen"] = (ev, {})
    if "r1r3" in which:
        rr = R.run_batch_rules(docs, params, relay)
        out["r1r3"] = (rr.faults, {})
    if "f1" in which:
        fr = F1.run_batch(docs, params, relay, cfg_f1)
        out["f1"] = (fr.faults, {"result": fr})
    if "f1b" in which:
        fr = B.run_batch(docs, params, relay, cfg_f1b)
        out["f1b"] = (fr.faults, {"result": fr})
    return out


def _counts(x: dict) -> dict:
    fr = x.get("result")
    if fr is None:
        return {}
    d = {"pq_events": len(fr.pq_events), "lv_events": len(fr.lv_events), "restorations": len(fr.restorations),
         "r5_transient_runs": len(fr.transients)}
    mu = getattr(fr, "m_used", None)
    if mu:
        mv = np.array([r[2] for r in mu])
        mi = np.array([r[3] for r in mu])
        d["m_voltage"] = {str(k): int(v) for k, v in zip(*np.unique(mv, return_counts=True))}
        d["m_current"] = {str(k): int(v) for k, v in zip(*np.unique(mi, return_counts=True))}
        d["m_voltage_mean"] = float(mv.mean())
    return d


def score_fault_set(docs, labels, fault_ids, quiet_ids, params, relay, cfg_f1, cfg_f1b, which=RULESETS) -> dict:
    rs = run_rulesets(docs, params, relay, cfg_f1, cfg_f1b, which)
    out = {k: SC.fault_metrics(ev, labels, fault_ids, quiet_ids, with_sets=(k in WITH_SETS)) for k, (ev, _) in rs.items()}
    for k in out:
        if k != "frozen" and "frozen" in out:
            out[k]["paired"] = SC.paired(out["frozen"], out[k])
        if k in WITH_SETS:
            out[k]["rule_counts"] = _counts(rs[k][1])
    out["documents"] = len(docs)
    return out


def score_windows(docs, lab: pd.DataFrame, params, relay, cfg_f1, cfg_f1b, group_cols=("stype",),
                  which=RULESETS) -> dict:
    rs = run_rulesets(docs, params, relay, cfg_f1, cfg_f1b, which)
    out = {}
    for k, (ev, x) in rs.items():
        t = V.events_table(ev, lab)
        hit = set(t.matched.dropna().astype(int))
        r = {"all": V.wilson(len(hit & set(lab.index)), len(lab)),
             "events_outside_any_window": int(t.matched.isna().sum()), "alarm_ids": sorted(hit)}
        for col in group_cols:
            r[f"per_{col}"] = {str(g): V.wilson(len(hit & set(gg.index)), len(gg)) for g, gg in lab.groupby(col)}
        if k in WITH_SETS:
            r["rule_counts"] = _counts(x)
        out[k] = r
    return out


def score_sotf(docs, lab: pd.DataFrame, params, relay, cfg_f1, cfg_f1b, which=RULESETS) -> dict:
    """Round-1 ``score_sotf`` definitions (detection = an event onset in the window; late = first alert at or
    after ``t_clear_abs_ms``) for any window set that holds one fault per window."""
    rs = run_rulesets(docs, params, relay, cfg_f1, cfg_f1b, which)
    out = {}
    ids = list(lab.index)
    for k, (ev, x) in rs.items():
        t = SC._table(ev, lab)
        det = sorted(set(t.matched.dropna().astype(int)) & set(ids))
        first = SC._first(t, ids)
        l2 = lab.loc[first.index]
        late = first.index[np.isfinite(l2.t_clear_abs_ms) & (first.onset_ms >= l2.t_clear_abs_ms)]
        r = {"detected": V.wilson(len(det), len(ids)), "detected_ids": det, "missed_ids": sorted(set(ids) - set(det)),
             "per_stype": {str(s): V.wilson(len(set(det) & set(g.index)), len(g)) for s, g in lab.groupby("stype")},
             "late_detections": {"k": int(len(late)), "ids": sorted(int(i) for i in late)},
             "first_alert_before_fault_inception": int((first.onset_ms < l2.t_event_ms).sum()),
             "untyped_detections": int(first.ftype.isna().sum()),
             "type_4class": V.wilson(int((first.ftype.fillna("undetermined") == l2.ftype).sum()), len(first)),
             "zone": V.wilson(int((first.zone == l2.zone).sum()), len(first)),
             "events_outside_any_window": int(t.matched.isna().sum())}
        if k in WITH_SETS:
            r["rule_counts"] = _counts(x)
        out[k] = r
    for k in out:
        if k == "frozen":
            continue
        a, b = set(out["frozen"]["detected_ids"]), set(out[k]["detected_ids"])
        out[k]["lost_vs_frozen"] = sorted(a - b)
        out[k]["lost_rate_wilson"] = V.wilson(len(a - b), len(a)) if a else None
        out[k]["lost_per_stype"] = {str(s): sorted(set(g.index) & (a - b)) for s, g in lab.groupby("stype")}
    return out
