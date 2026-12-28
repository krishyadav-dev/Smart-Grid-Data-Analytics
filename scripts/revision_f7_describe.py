"""F7, after results, descriptive (not pre-registered): where the frozen engine's zone answers on the
123-node sealed draw go wrong, read from results/revision/f7/scores.json (per_fault) and the zone table in
results/revision/f7/build/build_checks.json.  Nothing is re-simulated or re-scored; no parameter is changed.

    python scripts/revision_f7_describe.py   # -> results/revision/f7/after_results_descriptive.json
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "revision" / "f7"


def main() -> int:
    s = json.loads((OUT / "scores.json").read_text(encoding="utf-8"))["scores"]
    b = json.loads((OUT / "build" / "build_checks.json").read_text(encoding="utf-8"))
    trunk = set(b["zones"]["trunk"])
    zinfo = {z["zone"]: {"top": z["top"], "n_buses": len(z["buses"]), "n_dts": len(z["dts"]),
                         "kind": "trunk" if z["top"] in trunk else "lateral"} for z in b["zones"]["table"]}
    out = {"label": "after results, descriptive (not pre-registered)", "runs": {}}
    for run in ("base", "load_x1.3"):
        pf = s[run]["frozen"]["per_fault"]
        rows = [dict(event_id=int(e), **v) for e, v in pf.items()]
        wrong = [r for r in rows if not r["zone_ok"]]
        eng_only = sorted(r["event_id"] for r in rows if r["zone_ok"] and not r["baseline_ok"])
        base_only = sorted(r["event_id"] for r in rows if r["baseline_ok"] and not r["zone_ok"])
        by_kind = Counter(zinfo[r["true_zone"]]["kind"] for r in rows)
        wrong_by_kind = Counter(zinfo[r["true_zone"]]["kind"] for r in wrong)
        dtless = {z for z, v in zinfo.items() if v["n_dts"] == 0}
        out["runs"][run] = {
            "faults_by_true_zone_kind": dict(by_kind),
            "zone_wrong_by_true_zone_kind": dict(wrong_by_kind),
            "faults_in_dt_less_zones": sum(r["true_zone"] in dtless for r in rows),
            "zone_wrong_in_dt_less_zones": sum(r["true_zone"] in dtless for r in wrong),
            "baseline_correct_in_dt_less_zones": sum(r["true_zone"] in dtless and r["baseline_ok"] for r in rows),
            "engine_only_correct": eng_only, "baseline_only_correct": base_only,
            "zone_wrong_by_type": dict(Counter(r["ftype_true"] for r in wrong)),
            "zone_wrong": [{k: r[k] for k in ("event_id", "true_bus", "true_zone", "zone", "zone_node",
                                              "baseline_zone", "ftype_true", "rf_class")}
                           | {"true_zone_kind": zinfo[r["true_zone"]]["kind"],
                              "true_zone_dts": zinfo[r["true_zone"]]["n_dts"]} for r in wrong],
        }
    (OUT / "after_results_descriptive.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    write_results(s, b)
    print(json.dumps({r: {k: v for k, v in d.items() if k != "zone_wrong"} for r, d in out["runs"].items()},
                     indent=1))
    for r in out["runs"]["base"]["zone_wrong"]:
        print(r)
    return 0


def write_results(s: dict, b: dict) -> None:
    """results/revision/f7/results.json: headline numbers, each with the file and key it is copied from."""
    crit = json.loads((OUT / "criteria.json").read_text(encoding="utf-8"))
    e6 = json.loads((ROOT / "results" / "revision" / "e6" / "results.json").read_text(encoding="utf-8"))
    f1 = json.loads((ROOT / "results" / "revision" / "f1" / "scores.json").read_text(encoding="utf-8"))
    fb = s["base"]["frozen"]
    f1f = f1["scores"]["faults"]["base"]["frozen"]

    def w(x):
        return {k: x[k] for k in ("k", "n", "lo", "hi")}
    res = {
        "package": "f7", "verdict": crit["verdict"], "failing": crit["failing"],
        "source_keys": "scores.json scores.<run>.<engine>.<key>; criteria.json; build/build_checks.json",
        "ieee123_frozen_engine": {
            "detection": w(fb["detection"]["recall"]),
            "quiet_windows_with_alarm": w(fb["detection"]["quiet_windows_with_alarm"]),
            "false_positive_alerts": fb["detection"]["false_positives"],
            "type_4class": w(fb["type"]["accuracy_4class"]),
            "type_merged_two_phase": w(fb["type"]["accuracy_merged_two_phase"]),
            "zone": w(fb["zone"]["accuracy"]),
            "zone_baseline_deepest_dt": w(fb["zone"]["baseline_deepest_dt_accuracy"]),
            "zone_minus_baseline": fb["zone_engine_minus_baseline"]["point"],
            "zone_minus_baseline_ci95": fb["zone_engine_minus_baseline"]["ci95"],
            "mcnemar": fb["zone_engine_minus_baseline"]["mcnemar"],
            "mcnemar_one_sided_p": fb["zone_engine_minus_baseline"]["mcnemar_one_sided_p_engine_better"],
            "late_detections": fb["late_detections"]["k"], "untyped_detections": fb["untyped_detections"]["k"],
            "min_head_rho_no_dip": fb["rho"]["min_head_rho_no_dip_faults"],
            "zone_delta_sweep_descriptive": fb["zone_delta_sweep_descriptive"],
        },
        "ieee123_load_x1.3_frozen_engine": {
            "detection": w(s["load_x1.3"]["frozen"]["detection"]["recall"]),
            "quiet_windows_with_alarm": w(s["load_x1.3"]["frozen"]["detection"]["quiet_windows_with_alarm"]),
            "type_4class": w(s["load_x1.3"]["frozen"]["type"]["accuracy_4class"]),
            "zone": w(s["load_x1.3"]["frozen"]["zone"]["accuracy"]),
            "zone_baseline_deepest_dt": w(s["load_x1.3"]["frozen"]["zone"]["baseline_deepest_dt_accuracy"]),
            "min_head_rho_no_dip": s["load_x1.3"]["frozen"]["rho"]["min_head_rho_no_dip_faults"],
            "late_detections": s["load_x1.3"]["frozen"]["late_detections"]["k"],
            "untyped_detections": s["load_x1.3"]["frozen"]["untyped_detections"]["k"],
        },
        "ieee123_f1_final_rule_set_descriptive": {
            k: w(s["base"]["f1_final"][k]) for k in ("detected", "quiet_windows_with_alarm", "type_4class", "zone")}
        | {"zone_coverage": w(s["base"]["f1_final"]["f6"]["zone_coverage"]),
           "zone_set_accuracy": w(s["base"]["f1_final"]["f6"]["zone_set_accuracy"])},
        "thirteen_node_reference": {
            "v2_test_half_results_of_record": {**e6["frozen_test_scores"],
                                                "source": "results/revision/e6/results.json frozen_test_scores"},
            "f1_fresh_draw_frozen": {"detection_k": f1f["detected"]["k"], "type_k": f1f["type_4class"]["k"],
                                     "zone_k": f1f["zone"]["k"], "late_or_untyped": f1f["late_detections"]["ids"],
                                     "source": "results/revision/f1/scores.json scores.faults.base.frozen"},
            "e6a_variants": {v["variant"]: {k: v[k] for k in ("detection_k", "quiet_alarm_k", "type_k", "zone_k",
                                                               "baseline_k")} for v in e6["variants"]},
        },
        "network": {"zones": b["zones"]["n_zones"], "fault_buses": b["zones"]["n_fault_buses"],
                    "dts": b["network_11kv"]["dts"], "relay_is_a": b["relay"]["is_a"],
                    "relay_ef_a": b["relay"]["ef_is_a"], "year_peak_head_a": b["year_peak"]["i_max_a"],
                    "sc_check": b["sc_check"]["by_kind"]},
    }
    (OUT / "results.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
