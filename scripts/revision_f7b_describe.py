"""F7b: headline numbers (results.json) from the scored files, after the single scoring run.

    python scripts/revision_f7b_describe.py [--out results/revision/f7b]

Reads preregistration.json, criteria.json, scores.json, g11.json and the round-1 criteria; writes
results.json.  Every number is copied from those files (keys given in the report); the only computation is the
G11 breaking points (first perturbation at which F7b no longer beats the baseline at one-sided p < 0.05 or falls
below the frozen engine on the same documents), as pre-registered.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def holds(row: dict) -> bool:
    f = row["f7b"]
    return f["p_vs_baseline"] < 0.05 and f["k"] > row["baseline"] and f["k"] >= row["frozen"]["k"]


def breaking(rows: dict, order: list) -> dict:
    """First key of ``order`` (ascending perturbation) at which F7b does not hold."""
    for k in order:
        if k in rows and not holds(rows[k]):
            return {"breaks_at": k, "row": rows[k]}
    return {"breaks_at": None, "note": "holds at every level of the grid"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results" / "revision" / "f7b"))
    a = ap.parse_args()
    out = Path(a.out)
    pr, cr, sc, g = (load(out / f) for f in ("preregistration.json", "criteria.json", "scores.json", "g11.json"))
    r1 = load(ROOT / "results" / "revision" / "f7" / "criteria.json")
    z123 = sc["scores"]["n123"]["zone_compare"]
    z13 = sc["scores"]["n13"]["zone_compare"]

    def zr(z):
        return {"n": z["n"], "baseline": z["baseline"],
                **{r: {"accuracy": v["accuracy"], "vs_baseline_point": v["vs_baseline"]["point"],
                       "vs_baseline_ci95": v["vs_baseline"]["ci95"], "mcnemar": v["vs_baseline"]["mcnemar"],
                       "p_one_sided": v["vs_baseline"]["mcnemar_one_sided_p_engine_better"],
                       "vs_frozen": v["vs_frozen"], "error_direction": v["error_direction"]}
                   for r, v in z["rules"].items()},
                "f7b_fallbacks": z["f7b_fallbacks"], "f7b_zone_set_descriptive": z["f7b_zone_set_descriptive"]}

    fz = sc["scores"]["n123"]["frozen_engine"]
    lf = g["model_line_factor"]
    low = [k for k in sorted(lf, key=float) if float(k) < 1][::-1]          # 0.9, 0.8, ... (growing error)
    high = [k for k in sorted(lf, key=float) if float(k) > 1]
    sig = {}
    for k, v in g["model_line_sigma"].items():
        s, _ = k.split("_s")
        sig.setdefault(s, []).append(v)
    sig_rows = {s: {"f7b": {"k": min(r["f7b"]["k"] for r in rows),
                            "p_vs_baseline": max(r["f7b"]["p_vs_baseline"] for r in rows)},
                    "baseline": rows[0]["baseline"], "frozen": rows[0]["frozen"],
                    "f7b_k_per_seed": [r["f7b"]["k"] for r in rows]} for s, rows in sig.items()}
    res = {
        "package": "f7b", "round": 2, "of": "f7",
        "status": pr["status"],
        "verdict_primary": cr["verdict"], "failing": cr["failing"],
        "criteria_primary": {k: {kk: vv for kk, vv in v.items() if kk not in ("late", "untyped")}
                             for k, v in cr["primary"].items()},
        "n123": {"zone": zr(z123),
                 "detection_recall": fz["detection"]["recall"],
                 "quiet_windows_with_alarm": fz["detection"]["quiet_windows_with_alarm"],
                 "false_positives": fz["detection"]["false_positives"],
                 "type_4class": fz["type"]["accuracy_4class"],
                 "late": fz["late_detections"]["k"], "untyped": fz["untyped_detections"]["k"],
                 "frozen_engine_C1_C5_verdict": cr["comparisons"]["n123_C1_C5_frozen_engine"]["verdict"],
                 "f6_eps_C1_C5_verdict": cr["comparisons"]["n123_C1_C5_f6_eps"]["verdict"],
                 "f1_final_rule_set_zone": sc["scores"]["n123"]["f1_final_rule_set_descriptive"].get("zone")},
        "n13": {"zone": zr(z13), "N1": cr["primary"]["N1_no_regression_13node"]},
        "round1_of_record": {"verdict": r1["verdict"], "zone": r1["C3_zone_vs_baseline"]["zone"],
                             "baseline": r1["C3_zone_vs_baseline"]["baseline"],
                             "mcnemar": r1["C3_zone_vs_baseline"]["mcnemar"],
                             "p_one_sided": r1["C3_zone_vs_baseline"]["p_one_sided"]},
        "g11": {
            "model_line_factor": {"rows": lf, "breaking_below_1": breaking(lf, low),
                                  "breaking_above_1": breaking(lf, high)},
            "model_line_sigma": {"rows_worst_over_seeds": sig_rows,
                                 "breaking": breaking(sig_rows, sorted(sig_rows, key=float))},
            "noise_123": {"rows": g["noise_123"], "breaking": breaking(g["noise_123"], sorted(g["noise_123"], key=float))},
            "noise_13": g["noise_13"],
            "load_x1.3": g["load_x1.3"],
        },
        "round1_sealed_rescored_descriptive": g["round1_sealed_rescored_descriptive"],
        "sources": {"criteria": "criteria.json", "scores": "scores.json (scores.<net>.zone_compare / frozen_engine)",
                    "g11": "g11.json", "round1": "results/revision/f7/criteria.json"},
    }
    (out / "results.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": res["verdict_primary"], "failing": res["failing"],
                      "g11": {k: (v.get("breaking_below_1", {}).get("breaks_at"), v.get("breaking_above_1", {}).get("breaks_at"))
                              if k == "model_line_factor" else v.get("breaking", {}).get("breaks_at") if isinstance(v, dict) and "breaking" in v else None
                              for k, v in res["g11"].items()}}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
