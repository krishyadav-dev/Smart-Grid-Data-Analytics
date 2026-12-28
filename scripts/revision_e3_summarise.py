"""Paper revision E3: headline numbers -> ``results/revision/e3/results.json``.

Reads only committed / written result files (``results/revision/e3/test_results.json`` and
``rehearsal_dev.json``) and copies the headline values with their source key; nothing is recomputed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E3 = ROOT / "results" / "revision" / "e3"
FAMILIES = ("N1", "N2", "N3", "N4")


def main() -> int:
    t = json.loads((E3 / "test_results.json").read_text(encoding="utf-8"))
    r = json.loads((E3 / "rehearsal_dev.json").read_text(encoding="utf-8"))
    src_t, src_r = "results/revision/e3/test_results.json", "results/revision/e3/rehearsal_dev.json"
    out = {"label": "E3 headline numbers (copied by key; see the source of each)", "thieves_per_family":
           {"value": t["thieves_per_family"], "source": f"{src_t} thieves_per_family"}, "detectors": {}}
    for name, d in t["detectors"].items():
        rec = {"macro_average_precision": {"value": d["macro"]["average_precision"],
                                           "ci95": d.get("ci95", {}).get("macro_average_precision"),
                                           "source": f"{src_t} detectors.{name}.macro.average_precision"},
               "macro_precision_at_1pct": {"value": d["macro"]["precision_at_1pct"],
                                           "ci95": d.get("ci95", {}).get("macro_precision_at_1pct"),
                                           "source": f"{src_t} detectors.{name}.macro.precision_at_1pct"},
               "thieves_found_at_1pct": {"value": d["pooled"]["thieves_found_at_1pct"],
                                         "source": f"{src_t} detectors.{name}.pooled.thieves_found_at_1pct"},
               "per_family": {}}
        for k in FAMILIES:
            f = d["per_family"][k]
            ci = d.get("ci95", {}).get("per_family_average_precision", {}).get(k)
            rec["per_family"][k] = {
                "average_precision": f["average_precision"], "ap_ci95": ci, "prevalence": f["prevalence"],
                "above_chance_rule": None if ci is None else bool(ci[0] > f["prevalence"]),
                "precision_at_1pct": f["budget_1pct"]["precision"], "thieves_found_at_1pct": f["budget_1pct"]["thieves_found"],
                "honest_day_rate_a": f["budget_1pct"]["honest_day_rate"], "positives": f["positives"],
                "source": f"{src_t} detectors.{name}.per_family.{k}"}
        if "honest_day_flag_rate_b" in d:
            rec["honest_day_flag_rate_b"] = {"value": d["honest_day_flag_rate_b"]["p"],
                                             "source": f"{src_t} detectors.{name}.honest_day_flag_rate_b.p"}
        ref = r["detectors"][name]
        rec["seen_attack_reference_dev_h1_h6_macro_ap"] = {"value": ref["macro"]["average_precision"],
                                                           "source": f"{src_r} detectors.{name}.macro.average_precision"}
        out["detectors"][name] = rec
    out["c1_minus_jokar_update_macro_ap"] = {**t["c1_minus_jokar_update_macro_ap"],
                                             "source": f"{src_t} c1_minus_jokar_update_macro_ap"}
    b = t["balance"]["annual_mwh"]
    out["balance"] = {w: {"truth_mwh": b[w]["true_theft_all_thieves_mwh"],
                          **{n: b[w][n] for n in ("bottom_up_primary", "ideal_bottom_up", "head_netted_corrected",
                                                  "un_netted_C")},
                          "source": f"{src_t} balance.annual_mwh.{w}"} for w in b}
    dt = t["balance"]["dt_day"]["jul_dec_test"]["netted_lambda_0"]["all_dt_days"]
    out["balance"]["dt_day_jul_dec"] = {**dt, "source": f"{src_t} balance.dt_day.jul_dec_test.netted_lambda_0.all_dt_days"}
    (E3 / "results.json").write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    print(json.dumps(out, indent=1, default=float)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
