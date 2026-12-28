"""E5 faults, AFTER RESULTS, DESCRIPTIVE: why the quiet windows alarm under 2 % and 5 % noise, and how much
voltage headroom the unperturbed quiet windows have to the IS 17036 dip (90 %) and swell (110 %) limits.

    python scripts/revision_e5_diagnose.py

Re-draws exactly the pre-registered noise runs (same generator seeds) and records which engine signal
(is17036 dip, swell, current rise) fired on which meter role in the quiet test windows: every seed
at 2 % noise and seed 0 at 5 % (kept light, about 1 min, so it runs outside the heavy-job queue).  No new level, no
new rule; writes results/revision/e5/faults/diagnosis_after_results.json only.
"""

from __future__ import annotations

import json
import sys
import warnings
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402

import revision_e5_common as C  # noqa: E402
import revision_e5_faults as F  # noqa: E402


def main() -> int:
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    warnings.simplefilter("ignore", FutureWarning)
    inp = F.load_inputs()
    qt = set(inp["qt"])
    # headroom of the unperturbed quiet windows (full-precision records)
    vref = {m.load_id: float(m.v_base_ln_v) for m in inp["phys"]}
    role = {m.load_id: str(m.role) for m in inp["phys"]}
    lo, hi = {"feeder_head": [], "dt": []}, {"feeder_head": [], "dt": []}
    for it in inp["items"]:
        if int(it["rec"].event_id) in qt and it["load_id"] in vref:
            u = 100.0 * it["rec"].voltage_v / vref[it["load_id"]]
            lo[role[it["load_id"]]].append(float(u.min()))
            hi[role[it["load_id"]]].append(float(u.max()))
    head = {r: {"u_min_pct": min(lo[r]), "u_max_pct": max(hi[r]),
                "u_min_p01_pct": float(np.percentile(lo[r], 1)), "u_max_p99_pct": float(np.percentile(hi[r], 99)),
                "windows_x_meters": len(lo[r])} for r in lo}
    out = {"label": "after results, descriptive (not pre-registered)", "quiet_headroom_unperturbed": head,
           "noise_quiet_detections": {}}
    sweep = "noise"
    for li, lv in enumerate(C.FAULT_SWEEPS[sweep]["levels"]):
        if lv < 2.0:
            continue
        cnt_by, cnt_role, per_seed = Counter(), Counter(), []
        for si in (C.SEEDS if lv == 2.0 else (0,)):        # light: every seed at 2 %, seed 0 at 5 %
            items = C.perturb(inp["items"], sweep, lv, li, si, inp["head_id"], inp["dt_ids"], inp["physical_ids"])
            docs, _, _ = F.build_docs(items, inp["phys"], f"e5-diag-{li}-{si}")
            _, an = E.run_batch(docs, inp["params"], inp["relay"])
            ids = V.match_onsets([a.t0_ms + 50 * 10 for a in an], inp["labels"])
            n = 0
            for a, e in zip(an, ids):
                if e in qt and a.detected:
                    n += 1
                    cnt_by["+".join(a.by)] += 1
                    cnt_role[a.role] += 1
            per_seed.append(n)
        out["noise_quiet_detections"][str(lv)] = {"detections_by_signal": dict(cnt_by),
                                                  "detections_by_role": dict(cnt_role),
                                                  "quiet_meter_detections_per_seed": per_seed}
    p = F.FOUT / "diagnosis_after_results.json"
    F.write_json(p, out)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
