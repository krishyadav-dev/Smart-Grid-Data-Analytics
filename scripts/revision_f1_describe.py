"""F1 + F6, AFTER RESULTS, DESCRIPTIVE: why C6 (type) and C7 (untyped) fail on the sealed 5 % noise runs.

Written after the single scoring (scores.json, prereg commit in scored_once.json). Nothing here changes a
rule, a parameter, a criterion or a pass / fail verdict.  It re-runs the frozen engine and the pre-registered
final rule set on the same sealed 5 % noise documents and records, per fault, the first alert (the one the
pre-registered metric scores) and the first alert at or after the fault inception.

    python scripts/revision_f1_describe.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f1 as R  # noqa: E402

RUNS = [f"noise_5_s{s}" for s in R.SEALED_SEEDS]


def per_fault(events, lab: pd.DataFrame, ids: list[int]) -> pd.DataFrame:
    from src.analytics import evaluate as V
    t = V.events_table(events, lab)
    t = t[t.matched.isin(set(ids))].copy()
    t["t_event_ms"] = lab.loc[t.matched.astype(int), "t_event_ms"].to_numpy()
    rows = []
    for e, g in t.sort_values("onset_ms").groupby("matched"):
        first = g.iloc[0]
        after = g[g.onset_ms >= g.t_event_ms]
        a = after.iloc[0] if len(after) else None
        rows.append({"event": int(e), "true": lab.ftype[int(e)], "n_alerts": int(len(g)),
                     "first_onset_rel_ms": float(first.onset_ms - first.t_event_ms),
                     "first_type": first.ftype if isinstance(first.ftype, str) else None,
                     "at_or_after_onset_rel_ms": float(a.onset_ms - a.t_event_ms) if a is not None else None,
                     "at_or_after_type": (a.ftype if isinstance(a.ftype, str) else None) if a is not None else None,
                     "any_alert_type_correct": bool((g.ftype == lab.ftype[int(e)]).any()),
                     "types_of_all_alerts": [x if isinstance(x, str) else None for x in g.ftype]})
    return pd.DataFrame(rows)


def main() -> int:
    from src.analytics import fault_engine as E
    from src.revision import f1_rules as F1
    from src.revision import f1_sets as FS
    params, relay, _ = R.engine_inputs()
    sim = pd.read_parquet(R.SEALED / "faults" / "base" / "sim.parquet")
    lab = FS.fault_labels(sim)
    ft = sorted(int(i) for i in lab.index[lab.kind == "fault"])
    out = {"what": "AFTER RESULTS, DESCRIPTIVE (not pre-registered): sealed 5 % noise runs; 'first' = the alert the "
                   "pre-registered metrics score (first onset in the fault window); 'at_or_after' = first alert with "
                   "onset at or after the fault inception",
           "prereg_commit": R.read_json(R.OUT / "scored_once.json")["prereg_commit"], "runs": {}}
    for run in RUNS:
        docs = R.read_docs(R.SEALED / "noise" / f"{run}.jsonl.gz")
        ev_frozen, _ = E.run_batch(docs, params, relay)
        fr = F1.run_batch(docs, params, relay, R.final_cfg_for("base"))
        res = {}
        for name, evs in (("frozen", ev_frozen), ("final", fr.faults)):
            d = per_fault(evs, lab, ft)
            ok_first = (d.first_type.fillna("undetermined") == d.true)
            ok_after = (d.at_or_after_type.fillna("undetermined") == d.true)
            res[name] = {
                "faults_with_more_than_one_alert": int((d.n_alerts > 1).sum()),
                "first_alert_before_inception": int((d.first_onset_rel_ms < 0).sum()),
                "first_alert_untyped": int(d.first_type.isna().sum()),
                "type_correct_first_alert": int(ok_first.sum()),
                "type_correct_first_alert_at_or_after_inception": int(ok_after.sum()),
                "untyped_at_or_after_inception": int(d.at_or_after_type.isna().sum()),
                "first_onset_rel_ms_median": float(d.first_onset_rel_ms.median()),
                "type_correct_in_any_alert_of_the_window": int(d.any_alert_type_correct.sum()),
            }
            if name == "final":
                res[name]["untyped_first_alert_events"] = d[d.first_type.isna()].to_dict(orient="records")
        out["runs"][run] = res
        print(run, {k: {kk: vv for kk, vv in v.items() if kk != "untyped_first_alert_events"} for k, v in res.items()},
              flush=True)
    # head rho and current increment of the faults that the frozen engine detects late or untyped (S16 / R7)
    sc = R.read_json(R.OUT / "scores.json")["scores"]["faults"]
    out["frozen_late_or_untyped_head"] = {}
    for vid in R.SEALED_VARIANTS:
        fz = sc[vid]["frozen"]
        ids = set(fz["late_detections"]["ids"]) | set(fz["untyped_detections"]["ids"])
        rows = {}
        for d in R.read_docs(R.SEALED / "faults" / vid / "bursts.jsonl.gz"):
            if int(d["event_id"]) not in ids:
                continue
            b = E.burst_from_doc(d)
            if b.role != "feeder_head":
                continue
            ip = b.i[:E.N_PRE].mean(axis=0)
            rows[int(d["event_id"])] = {"head_rho_max": float((b.i.max(axis=0) / ip).max()),
                                        "head_dI_max_a": float((b.i - ip).max()),
                                        "final_late": int(d["event_id"]) in sc[vid]["final"]["late_detections"]["ids"],
                                        "final_untyped": int(d["event_id"]) in sc[vid]["final"]["untyped_detections"]["ids"]}
        out["frozen_late_or_untyped_head"][vid] = rows
    out["dI_star_a"] = R.read_json(R.PREREG)["final_rule_set"]["config_base_network"]["dI_star_a"]
    print(out["frozen_late_or_untyped_head"])
    R.write_json(R.OUT / "after_results_descriptive.json", out)
    return 0


if __name__ == "__main__":
    import logging
    import warnings
    logging.basicConfig(level=logging.WARNING)
    warnings.simplefilter("ignore")
    sys.exit(main())
