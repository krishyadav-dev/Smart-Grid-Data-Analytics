"""E4 after results, descriptive (not pre-registered): why C1's AUC on SGCC is below 0.5.

Reads the stored C1 scores (results/revision/e4/c1_scores.npz, written before the labels were opened) and the FLAG
column; writes results/revision/e4/after_results_descriptive.json.  No method is changed and no claim follows.
A located step has t > 0 (Delta > 0 is required), and a row without one scores exactly 0 (engine rule).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from sklearn.metrics import average_precision_score, roc_auc_score  # noqa: E402

from src.analytics import evaluate as V  # noqa: E402

OUT = ROOT / "results" / "revision" / "e4"
SGCC_CSV = ROOT / "data" / "fallback" / "SGCC_theft_detecton_data" / "data set.csv"


def main() -> int:
    z = np.load(OUT / "c1_scores.npz")
    te = z["test_rows"]
    y = V.sgcc_full_flags(SGCC_CSV)[te]
    out = {"label": "after results, descriptive (not pre-registered); E4 C1 on SGCC test rows", "draws": {}}
    for d in range(20):
        s = z[f"raw__g448__d{d}__t__whole"][te]
        step = s > 0
        out["draws"][str(d)] = {
            "rows_with_step": int(step.sum()), "thieves_with_step": int(y[step].sum()),
            "auc_rows_with_step": float(roc_auc_score(y[step], s[step])),
            "ap_rows_with_step": float(average_precision_score(y[step], s[step])),
            "thief_share_rows_with_step": float(y[step].mean()),
            "auc_step_indicator": float(roc_auc_score(y, step.astype(float))),
        }
    keys = ("auc_rows_with_step", "ap_rows_with_step", "thief_share_rows_with_step", "auc_step_indicator")
    out["mean_and_range"] = {k: {"mean": float(np.mean([v[k] for v in out["draws"].values()])),
                                 "min": float(np.min([v[k] for v in out["draws"].values()])),
                                 "max": float(np.max([v[k] for v in out["draws"].values()]))} for k in keys}
    (OUT / "after_results_descriptive.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out["mean_and_range"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
