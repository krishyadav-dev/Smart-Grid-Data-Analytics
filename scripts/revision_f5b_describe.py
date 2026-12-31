"""F5b, after results, descriptive (not pre-registered): the scored alerts of the new sealed years broken down
by (calendar day, DT) unit, main set 98 degC, carry-over-free scoring as pre-registered.

Reads results/revision/f5b/daycross_<year>.npz (written by `run`) and part1_counts.json; writes
results/revision/f5b/descriptive_scoring_by_unit.json.  Light; no thermal run.

    python scripts/revision_f5b_describe.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analytics import thermal as T  # noqa: E402

OUT = ROOT / "results" / "revision" / "f5b"
MODELS = ("persistence", "seasonal_naive", "lstm", "lstm_no_temp")
CUT = 15.0


def main() -> int:
    cnt = json.loads((OUT / "part1_counts.json").read_text(encoding="utf-8"))
    years = cnt["new_years"]
    names = T.dt_names()
    days = pd.date_range("2024-01-01", "2024-12-31", freq="D")
    out = {"label": "after results, descriptive (not pre-registered): carry-over-free main 98 degC scoring of the "
                    "new sealed years by (calendar day, DT) unit; written after part2_scores.json",
           "units": {}, "false_alerts_by_day": {}, "years": [int(y) for y in years]}
    tp_u = {m: Counter() for m in MODELS}
    ev_u = Counter()
    fa_d = {m: Counter() for m in MODELS}
    for y in years:
        z = np.load(OUT / f"daycross_{y}.npz")
        origins = z["origins"]
        dates = [days[d].strftime("%m-%d") for d in origins]
        ref = z["ref_main_98"]
        early = ~np.isnan(ref) & (ref < CUT)
        ev = ~np.isnan(ref) & ~early
        for d, j in zip(*np.nonzero(ev)):
            ev_u[f"{dates[d]}|{names[j]}"] += 1
        for m in MODELS:
            fc = z[f"fc_{m}_main_98"]
            pr = ~np.isnan(fc) & ~early
            for d, j in zip(*np.nonzero(pr & ev)):
                tp_u[m][f"{dates[d]}|{names[j]}"] += 1
            for d, j in zip(*np.nonzero(pr & ~ev)):
                fa_d[m][f"{dates[d]}|{names[j]}"] += 1
    for u, n in sorted(ev_u.items(), key=lambda kv: -kv[1]):
        out["units"][u] = {"events": n, **{f"detected_{m}": tp_u[m][u] for m in MODELS}}
    for m in MODELS:
        out["false_alerts_by_day"][m] = dict(sorted(fa_d[m].items(), key=lambda kv: -kv[1]))
    tot = sum(ev_u.values())
    a16 = ev_u.get("08-16|dt_634_1", 0)
    out["summary"] = {
        "carryover_free_events": tot,
        "events_on_aug16_dt634": a16,
        "share_aug16": round(a16 / tot, 4) if tot else None,
        "detected_on_aug16_dt634": {m: tp_u[m]["08-16|dt_634_1"] for m in MODELS},
        "events_without_aug16": tot - a16,
        "detected_without_aug16": {m: sum(tp_u[m].values()) - tp_u[m]["08-16|dt_634_1"] for m in MODELS},
        "false_alerts_on_aug17_dt634": {m: fa_d[m]["08-17|dt_634_1"] for m in MODELS},
        "false_alerts_total": {m: sum(fa_d[m].values()) for m in MODELS}}
    (OUT / "descriptive_scoring_by_unit.json").write_text(json.dumps(out, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(out["summary"], indent=1))
    print(json.dumps(out["units"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
