"""Paper revision F3: headline numbers -> ``results/revision/f3/results.json``.

Copies values by key from the committed F3 records; nothing is recomputed.  Each entry carries its source file and
key.

    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_f3_summarise.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
F3 = ROOT / "results" / "revision" / "f3"
DETS = ("fuse6_max", "fuse3_mean", "block", "peak", "frac", "jokar_update", "jokar_static", "c1")
FAMS = ("N1", "N2", "N3", "N4", "N5", "N6")
SETS = ("all_six", "redrawn_n1_n4", "new_forms_n5_n6")


def _load(name: str) -> dict:
    return json.loads((F3 / name).read_text(encoding="utf-8"))


def _v(value, src: str, key: str) -> dict:
    return {"value": value, "source": f"results/revision/f3/{src}", "key": key}


def main() -> int:
    t = _load("test_results.json")
    out = {"label": "F3 headline numbers (copied by key; extension designed after E3's results, tested once on the "
                    "sealed injection 5)", "sealed_test": {}, "development": {}}
    st = out["sealed_test"]
    st["verdict"] = _v(t["criteria"]["verdict"]["value"], "test_results.json", "criteria.verdict.value")
    st["criteria_passed"] = {k: _v(v["passed"], "test_results.json", f"criteria.{k}.passed")
                             for k, v in t["criteria"].items() if "passed" in v}
    st["thieves_per_family"] = _v(t["thieves_per_family"], "test_results.json", "thieves_per_family")
    st["detectors"] = {}
    for d in DETS:
        r = t["detectors"][d]
        e = {"family_sets": {}, "per_family": {}}
        for s in SETS:
            fs = r["family_sets"][s]
            base = f"detectors.{d}.family_sets.{s}"
            e["family_sets"][s] = {
                "macro_average_precision": _v(fs["macro_average_precision"], "test_results.json",
                                              f"{base}.macro_average_precision"),
                "macro_average_precision_ci95": _v(fs["macro_average_precision_ci95"], "test_results.json",
                                                   f"{base}.macro_average_precision_ci95"),
                "macro_precision_at_1pct": _v(fs["macro_precision_at_1pct"], "test_results.json",
                                              f"{base}.macro_precision_at_1pct"),
                "pooled_thieves_found_at_1pct": _v(fs["pooled_thieves_found_at_1pct"], "test_results.json",
                                                   f"{base}.pooled_thieves_found_at_1pct")}
        for k in FAMS:
            pf = r["per_family"][k]
            base = f"detectors.{d}.per_family.{k}"
            e["per_family"][k] = {"average_precision": _v(pf["average_precision"], "test_results.json",
                                                          f"{base}.average_precision"),
                                  "ap_ci95": _v(pf["ap_ci95"], "test_results.json", f"{base}.ap_ci95"),
                                  "prevalence": _v(pf["prevalence"], "test_results.json", f"{base}.prevalence"),
                                  "above_chance_rule": _v(pf["above_chance_rule"], "test_results.json",
                                                          f"{base}.above_chance_rule"),
                                  "thieves_found_at_1pct": _v(pf["budget_1pct"]["thieves_found"], "test_results.json",
                                                              f"{base}.budget_1pct.thieves_found")}
        st["detectors"][d] = e
    st["paired_fuse6_max_minus_frozen_macro_ap_all_six"] = {
        b: _v(t["paired_differences"][f"fuse6_max_minus_{b}"]["family_sets"]["all_six"]["macro_ap"],
              "test_results.json", f"paired_differences.fuse6_max_minus_{b}.family_sets.all_six.macro_ap")
        for b in ("jokar_update", "jokar_static", "c1")}
    dz = _load("dev/design_dev.json")
    lo = _load("dev/lofo_inj4.json")
    out["development"] = {
        "inj4_macro_ap": {d: _v(dz["detectors"]["inj4"][d]["macro_ap"], "dev/design_dev.json",
                                f"detectors.inj4.{d}.macro_ap") for d in DETS},
        "fusion_selection": _v(dz["fusion_selection"]["chosen"], "dev/design_dev.json", "fusion_selection.chosen"),
        "lofo_selection_held_out_ap": {k: _v(v["held_out_ap"], "dev/lofo_inj4.json",
                                             f"selection_lofo.{k}.held_out_ap")
                                       for k, v in lo["selection_lofo"].items()},
        "lofo_supervised_held_out_ap": {k: _v(v["held_out_ap"], "dev/lofo_inj4.json",
                                              f"supervised_lofo.{k}.held_out_ap")
                                        for k, v in lo["supervised_lofo"].items()}}
    if (F3 / "stress_g11.json").exists():
        sg = _load("stress_g11.json")
        out["stress_g11"] = {k: _v(v.get("breaking_point", v.get("below_2x_prevalence")), "stress_g11.json",
                                   f"sweeps.{k}." + ("breaking_point" if "breaking_point" in v else
                                                     "below_2x_prevalence"))
                             for k, v in sg["sweeps"].items()}
    if (F3 / "stress_g11_shape.json").exists():
        ss = _load("stress_g11_shape.json")
        out["stress_g11_shape_after_results_descriptive"] = {
            "prevalence": _v(ss["prevalence"], "stress_g11_shape.json", "prevalence"),
            "sweeps": {k: {"breaking": _v(v.get("breaking_point", v.get("below_2x_prevalence")),
                                          "stress_g11_shape.json",
                                          f"sweeps.{k}." + ("breaking_point" if "breaking_point" in v else
                                                            "below_2x_prevalence")),
                           "ap": _v(v["ap"], "stress_g11_shape.json", f"sweeps.{k}.ap")}
                       for k, v in ss["sweeps"].items()}}
    (F3 / "results.json").write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    print("results.json written; verdict", st["verdict"]["value"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
