"""E1 repair check (after results, correction): compare the rebuilt switching set with the cp2 build.

The S3 units fix (src/revision/switching.py, capacitor energising, review of cp2) may change only the
feeder-head current of the first post-switching sample of the S3 'on' windows.  This script checks that,
record by record (switching_records.npz) and document by document (switching_bursts.jsonl.gz, samples
only; poll/ingest timestamps differ between runs), and writes results/revision/e1/s3_fix_check.json.

    python scripts/revision_e1_s3check.py              # after the rebuild: s3_fix_check.json
    python scripts/revision_e1_s3check.py --compare    # after re-scoring: s3_fix_comparison.json
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "results" / "revision" / "e1"
OLD = OUT / "cp2_before_s3_fix"
HEAD_ID = "feeder_head_650"


def _records(path: Path) -> dict:
    z = np.load(path, allow_pickle=False)
    out = {}
    for k, e in enumerate(json.loads(str(z["index"]))):
        out[(e["event_id"], e["load_id"])] = (e, z[f"v{k}"], z[f"i{k}"])
    return out


def _docs(path: Path) -> dict:
    out = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            out[(d["event_id"], d["load_id"])] = d
    return out


def main() -> int:
    from src.data_source import faults as F
    ev = pd.read_csv(OUT / "switching_events.csv")
    s3on = set(ev.event_id[(ev.stype == "S3_capacitor") & (ev.op == "on")].astype(int))
    n_pre = F.N_PRE

    ro, rn = _records(OLD / "switching_records.npz"), _records(OUT / "switching_records.npz")
    assert ro.keys() == rn.keys(), "record sets differ"
    rec_bad, head_change = [], []
    for key, (eo, vo, io) in ro.items():
        en, vn, in_ = rn[key]
        same_meta = eo == en
        same_v = np.array_equal(vo, vn)
        if key[0] in s3on and key[1] == HEAD_ID:
            mask = np.ones(len(io), bool)
            mask[n_pre] = False
            ok = same_meta and same_v and np.array_equal(io[mask], in_[mask])
            head_change.append({"event_id": key[0], "first_sample_old_a": io[n_pre].round(3).tolist(),
                                "first_sample_new_a": in_[n_pre].round(3).tolist(),
                                "next_sample_a": in_[n_pre + 1].round(3).tolist()})
        else:
            ok = same_meta and same_v and np.array_equal(io, in_)
        if not ok:
            rec_bad.append(list(key))

    do, dn = _docs(OLD / "switching_bursts.jsonl.gz"), _docs(OUT / "switching_bursts.jsonl.gz")
    assert do.keys() == dn.keys(), "document sets differ"
    doc_bad, doc_changed_s3_head = [], 0
    fields = ("meter_id", "meter_role", "event_id", "t_start", "n_samples", "v_base_ln_v", "samples")
    for key, d in do.items():
        same = all(d[f] == dn[key][f] for f in fields)
        if key[0] in s3on and key[1] == HEAD_ID:
            doc_changed_s3_head += int(not same)
            same = all(d[f] == dn[key][f] for f in fields if f != "samples") \
                and d["samples"]["voltage_v"] == dn[key]["samples"]["voltage_v"]
        if not same:
            doc_bad.append(list(key))

    res = {"what": "rebuild after the S3 units fix compared with the cp2 build (cp2_before_s3_fix/)",
           "records": len(ro), "documents": len(do), "s3_on_windows": len(s3on),
           "records_changed_outside_s3_on_head_first_sample": rec_bad,
           "documents_changed_outside_s3_on_head_current": doc_bad,
           "s3_on_head_documents_changed": doc_changed_s3_head,
           "s3_on_head_first_sample": sorted(head_change, key=lambda r: r["event_id"]),
           "pass": not rec_bad and not doc_bad}
    (OUT / "s3_fix_check.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "s3_on_head_first_sample"}, indent=1))
    return 0 if res["pass"] else 1


def compare() -> int:
    """After the second scoring run: results.json items and per-window alarms, cp2 against corrected."""
    ro = {r["name"]: r for r in json.loads((OLD / "results.json").read_text(encoding="utf-8"))["items"]}
    rn = {r["name"]: r for r in json.loads((OUT / "results.json").read_text(encoding="utf-8"))["items"]}
    assert ro.keys() == rn.keys()
    items = [{"name": n, "source": rn[n]["source"], "cp2": ro[n]["value"], "corrected": rn[n]["value"]}
             for n in rn]
    wo = pd.read_csv(OLD / "switching_windows_scored.csv").set_index("event_id")
    wn = pd.read_csv(OUT / "switching_windows_scored.csv").set_index("event_id")
    cols = [c for c in wn.columns if c.startswith("alarm_")] + ["head_rho"]
    changed = []
    for c in cols:
        a, b = wo[c], wn[c]
        diff = ~((a == b) | (a.isna() & b.isna()))
        if c == "head_rho":
            diff = ~(np.isclose(a, b, rtol=1e-9, atol=0) | (a.isna() & b.isna()))
        for eid in wn.index[diff]:
            changed.append({"event_id": int(eid), "stype": wn.at[eid, "stype"], "sub": wn.at[eid, "sub"],
                            "half": wn.at[eid, "half"], "column": c, "cp2": _py(wo.at[eid, c]),
                            "corrected": _py(wn.at[eid, c])})
    outside = sorted({r["event_id"] for r in changed if r["stype"] != "S3_capacitor"})
    res = {"label": "after results, correction: S3 units fix; cp2 = results/revision/e1/cp2_before_s3_fix/",
           "headline": items, "changed_items": [r for r in items if r["cp2"] != r["corrected"]],
           "window_changes": changed, "windows_changed_outside_S3": outside}
    (OUT / "s3_fix_comparison.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({"changed_items": res["changed_items"], "windows_changed_outside_S3": outside,
                      "n_window_changes": len(changed)}, indent=1))
    return 0 if not outside else 1


def _py(x):
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if np.isnan(x) else float(x)
    return x


if __name__ == "__main__":
    sys.exit(compare() if "--compare" in sys.argv else main())
