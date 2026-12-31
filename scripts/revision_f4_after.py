"""F4 after results, descriptive (not pre-registered): how much of the training-split C1 shortfall below 0.5 each
supported cause closes.  Arithmetic on results/revision/f4/diagnosis.json only (no data, no label is read); writes
results/revision/f4/after_results_descriptive.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "results" / "revision" / "f4"


def main() -> int:
    d = json.loads((OUT / "diagnosis.json").read_text(encoding="utf-8"))
    p = d["point_draw0"]
    c1 = p["c1_frozen"]["auc"]
    gap = 0.5 - c1
    alt = {"b_stratified_c1": p["c1_frozen_stratified_auc"], "b1_c1_imputed_zheng_eq1": p["b1_c1_imputed_zheng_eq1"]["auc"],
           "b2_c1_imputed_linear": p["b2_c1_imputed_linear"]["auc"],
           "b3_c1_stratum_percentile": p["b3_c1_stratum_percentile"]["auc"], "c_c1_matched": p["c_c1_matched"]["auc"]}
    out = {"label": "after results, descriptive (not pre-registered): training split, draw 0; share of the frozen C1 "
                    "AUC shortfall below 0.5 closed by each fix of causes (b) and (c)",
           "c1_frozen_auc": c1, "shortfall_below_0_5": gap,
           "per_fix": {k: {"auc": v, "gain": v - c1, "share_of_shortfall": (v - c1) / gap} for k, v in alt.items()},
           "strata_with_c1_auc_below_0_5": sum(1 for v in d["descriptive"]["missing_strata"].values()
                                               if v["c1_auc"] < 0.5),
           "strata": len(d["descriptive"]["missing_strata"])}
    (OUT / "after_results_descriptive.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
