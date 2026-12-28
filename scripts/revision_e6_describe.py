"""E6a, after results, descriptive: per-fault detail of the faults whose outcome changed between a variant and its
paired reference, and of the fault(s) detected at or after the breaker opened.

Written after the test-half scores of all eleven variants were produced; it adds no metric to the
pre-registered set and changes no score.  It re-runs the frozen engine on the stored burst documents of the
named variants (results/revision/e6/variants/<variant>/bursts.jsonl.gz, written by the pre-registered run) with
the same frozen v2 parameters and the variant's relay, and records for each listed fault: first-alert onset delay,
observed clearing, predicted type and zone, the head Step-1 kind, DT Step-1 and current-rise flags, and the head rho.

    python scripts/revision_e6_describe.py            # writes results/revision/e6/descriptive.json
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.data_source import faults as F  # noqa: E402
from src.revision import e6_perturb as P  # noqa: E402

OUT = ROOT / "results" / "revision" / "e6"


def _f(x):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    return None if not np.isfinite(x) else x


def describe(vid: str, ids: list[int]) -> dict:
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    d = OUT / "variants" / vid
    v = P.VARIANTS[vid]
    with gzip.open(d / "bursts.jsonl.gz", "rt", encoding="utf-8") as f:
        docs = [json.loads(line) for line in f]
    sim = pd.read_parquet(d / "sim.parquet")
    fault_ids, quiet_ids = P.half_ids("test")
    params = E.load_params(P._assert_v2(P.V2_PARAMS))
    relay = P.engine_relay(P.variant_relay(v))
    labels = P.variant_labels(sim)
    docs = V.select_docs(docs, fault_ids + quiet_ids)
    events, an = E.run_batch(docs, params, relay)
    ev = V.events_table(events, labels)
    first = V.first_alert(ev, fault_ids)
    facts = V.burst_facts(an, labels)
    head = {int(x["event_id"]): E.burst_from_doc(x) for x in docs
            if E.burst_from_doc(x).role == "feeder_head"}
    lab = labels.loc[first.index]
    delay = (first.onset_ms - lab.t_event_ms).astype(float)
    clear_obs = (first.onset_ms + first.clearing_ms - lab.t_event_ms).astype(float)
    after = [int(e) for e in first.index if np.isfinite(delay[e]) and delay[e] >= clear_obs[e]]
    out = {"variant": vid, "faults_detected_at_or_after_breaker": after, "faults": {}}
    for e in sorted(set(ids) | set(after)):
        b = head[e]
        pre = b.i[:F.N_PRE].mean(axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            rho = np.where(pre > 0, b.i.max(axis=0) / pre, np.nan)
        row = {"true_type": str(labels.loc[e, "ftype"]), "true_zone": str(labels.loc[e, "zone"]),
               "bus": str(labels.loc[e, "bus"]), "rf_class": str(labels.loc[e, "rf_class"]),
               "head_min_v_pct": _f((100.0 * b.v / b.v_ref).min()), "head_rho_max": _f(np.nanmax(rho)),
               "facts": facts.get(e)}
        if e in first.index:
            row.update({"detected": True, "pred_type": first.ftype.get(e), "pred_zone": first.zone.get(e),
                        "baseline_zone": first.baseline_zone.get(e),
                        "onset_delay_ms": _f(delay[e]), "observed_clearing_ms": _f(clear_obs[e])})
        else:
            row["detected"] = False
        out["faults"][int(e)] = row
    return out


def main() -> int:
    res = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
    doc = {"experiment": "E6a", "label": "after results, descriptive",
           "note": "no new metric; detail of faults whose outcome changed against the paired reference, and of "
                   "faults detected at or after the breaker opened",
           "variants": {}}
    changed = {}
    for vid, p in res["paired_vs_reference"].items():
        ids = sorted({int(e) for k in ("detected", "type_ok", "zone_ok", "baseline_ok") for e in p[k]["changed_faults"]})
        changed[vid] = ids
    for vid in P.VARIANTS:
        ids = changed.get(vid, [])
        ref = P.VARIANTS[vid].reference
        doc["variants"][vid] = describe(vid, ids)
        if ids and ref != vid:
            doc["variants"][vid]["reference_detail"] = describe(ref, ids)["faults"]
    p = OUT / "descriptive.json"
    p.write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    print(p)
    for vid, x in doc["variants"].items():
        print(vid, "at/after breaker:", x["faults_detected_at_or_after_breaker"], "listed:", list(x["faults"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
