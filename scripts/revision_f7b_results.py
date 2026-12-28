"""F7b (round 2 of F7): headline numbers and G11 breaking points, read from the files written by the
pre-registered sealed job (``scripts/revision_f7b.py seal-and-score``, frozen at tag revision-f7b-cp1).

This script reads only committed / written result files; it re-scores nothing and draws nothing.

    python scripts/revision_f7b_results.py      # writes results/revision/f7b/results.json and prints tables

Breaking-point rule (pre-registered, preregistration.json ``g11.breaking_point``): the smallest perturbation at which
F7b no longer beats the deepest-DT baseline at one-sided p < 0.05, or falls below the frozen engine (zone correct
count, same faults).  Order of "smallest": distance from the nominal setting along each axis; for the per-line model
error (three seeds per sigma) a sigma breaks when any of its seeds breaks (the conservative reading; every seed is
listed).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "revision" / "f7b"
F7 = ROOT / "results" / "revision" / "f7"
ALPHA = 0.05


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def breaks(row: dict) -> list[str]:
    """Reasons a G11 setting breaks the F7b claim (empty list: holds)."""
    why = []
    f7 = row["f7b"]
    if f7["p_vs_baseline"] >= ALPHA:
        why.append(f"p vs baseline {f7['p_vs_baseline']:.3g} >= {ALPHA}")
    if f7["k"] < row["frozen"]["k"]:
        why.append(f"f7b {f7['k']} < frozen {row['frozen']['k']}")
    return why


def first_break(items: list[tuple[str, dict]]) -> dict:
    out = {"order": [k for k, _ in items], "first_breaking": None, "reasons": None, "holds_at": [],
           "breaks_at": []}
    for k, row in items:
        w = breaks(row)
        (out["breaks_at"] if w else out["holds_at"]).append(k)
        if w and out["first_breaking"] is None:
            out["first_breaking"], out["reasons"] = k, w
    out["monotone"] = (out["first_breaking"] is None or
                       all(k in out["breaks_at"] for k in out["order"][out["order"].index(out["first_breaking"]):]))
    return out


def short_row(row: dict) -> dict:
    return {r: {"k": row[r]["k"], "b": row[r]["b"], "c": row[r]["c"], "p_vs_baseline": row[r]["p_vs_baseline"]}
            for r in ("frozen", "f6_eps", "f7b")} | {"baseline": row["baseline"], "n": row["n"]}


def main() -> int:
    crit = load(OUT / "criteria.json")
    sc = load(OUT / "scores.json")["scores"]
    g11 = load(OUT / "g11.json")
    gen = load(OUT / "sealed" / "generated.json")
    once = load(OUT / "scored_once.json")
    opened = load(OUT / "labels_opened.json")
    pr = load(OUT / "preregistration.json")
    r1c = load(F7 / "criteria.json")
    r1 = load(F7 / "results.json")

    zc123, zc13 = sc["n123"]["zone_compare"], sc["n13"]["zone_compare"]

    def rule_summary(zc: dict) -> dict:
        out = {"n": zc["n"], "baseline": zc["baseline"]}
        for r, v in zc["rules"].items():
            vb = v["vs_baseline"]
            out[r] = {"accuracy": v["accuracy"], "minus_baseline": vb.get("point"), "ci95": vb.get("ci95"),
                      "mcnemar": vb["mcnemar"], "p_one_sided_vs_baseline": vb["mcnemar_one_sided_p_engine_better"],
                      "vs_frozen": v["vs_frozen"], "error_direction": v["error_direction"],
                      "per_type": v["per_type"]}
        out["per_type_n"] = zc["per_type_n"]
        out["f7b_fallbacks"] = zc["f7b_fallbacks"]
        out["f7b_zone_set_descriptive"] = zc["f7b_zone_set_descriptive"]
        return out

    # G11 breaking points
    lf = g11["model_line_factor"]
    down = sorted([k for k in lf if float(k) < 1], key=lambda k: -float(k))
    up = sorted([k for k in lf if float(k) > 1], key=float)
    sig = g11["model_line_sigma"]
    sig_levels = sorted({k.split("_s")[0] for k in sig}, key=float)
    sig_rows = {}
    for s in sig_levels:
        seeds = {k: sig[k] for k in sig if k.split("_s")[0] == s}
        bad = {k: breaks(v) for k, v in seeds.items() if breaks(v)}
        sig_rows[s] = {"seeds": {k: short_row(v) | {"s_star": v["s_star"]} for k, v in seeds.items()},
                       "seeds_breaking": bad}
    sig_first = next((s for s in sig_levels if sig_rows[s]["seeds_breaking"]), None)
    n123 = g11["noise_123"]
    noise_levels = sorted(n123, key=float)
    n13 = g11["noise_13"]
    bp = {
        "rule": pr["g11"]["breaking_point"] + " (order: distance from nominal along each axis; a per-line sigma "
                "breaks when any of its seeds breaks)",
        "model_line_factor_down": first_break([(k, lf[k]) for k in down]),
        "model_line_factor_up": first_break([(k, lf[k]) for k in up]),
        "model_line_sigma": {"first_breaking": sig_first,
                             "breaking_seeds": {s: list(sig_rows[s]["seeds_breaking"]) for s in sig_levels}},
        "measurement_noise_123": first_break([(k, n123[k]) for k in noise_levels]),
        "load_x1.3": {"breaks": breaks(g11["load_x1.3"])},
        "noise_13_no_regression": {k: {"f7b": n13[k]["f7b"]["k"], "frozen": n13[k]["frozen"]["k"],
                                       "f7b_ge_frozen": n13[k]["f7b"]["k"] >= n13[k]["frozen"]["k"]}
                                   for k in sorted(n13, key=float)},
    }

    fz = sc["n123"]["frozen_engine"]
    res = {
        "package": "f7b", "round": 2, "of": "f7",
        "status": pr["status"],
        "verdict_primary": crit["verdict"], "failing_primary": crit["failing"],
        "secondary_criterion": None,
        "source_keys": "criteria.json; scores.json scores.<n123|n13>.<frozen_engine|zone_compare>; g11.json; "
                       "sealed/generated.json",
        "integrity": {"prereg_commit": once["prereg_commit"], "tag": gen["tag"], "generated_started_utc":
                      gen["started_utc"], "built_utc": gen["built_utc"], "labels_opened_utc": opened["opened_utc"],
                      "scored_utc": once["scored_utc"], "previous_attempt": once["previous_attempt"],
                      "correction": once["correction"], "build_s": gen["build_s"], "run_s": once["run_s"],
                      "n123_build": gen["n123"], "n13_build": gen["n13"]},
        "primary": crit["primary"],
        "comparisons_criteria": crit["comparisons"],
        "n123_zone": rule_summary(zc123),
        "n13_zone": rule_summary(zc13),
        "n123_frozen_engine": {k: fz.get(k) for k in ("detection", "type", "late_detections", "untyped_detections")
                               if k in fz},
        "n123_f1_final_rule_set_descriptive": sc["n123"]["f1_final_rule_set_descriptive"],
        "round1_vs_round2": {
            "round1_sealed_revision.f7.faults": {
                "verdict": r1c["verdict"], "failing": r1c["failing"],
                "frozen_zone": r1c["C3_zone_vs_baseline"]["zone"]["k"],
                "baseline": r1c["C3_zone_vs_baseline"]["baseline"]["k"],
                "mcnemar": r1c["C3_zone_vs_baseline"]["mcnemar"],
                "p_one_sided": r1c["C3_zone_vs_baseline"]["p_one_sided"],
                "f1_final_zone_descriptive": r1["ieee123_f1_final_rule_set_descriptive"]["zone"]["k"],
                "source": "results/revision/f7/criteria.json C3_zone_vs_baseline; results.json"},
            "round1_sealed_rescored_with_f7b_descriptive_seen_data": g11["round1_sealed_rescored_descriptive"],
        },
        "g11": {"model_line_factor": {k: short_row(v) | {"s_star": v["s_star"]} for k, v in lf.items()},
                "model_line_sigma": sig_rows,
                "noise_123": {k: short_row(v) | {"detected": v["detected"],
                                                 "quiet_windows_with_alarm": v["quiet_windows_with_alarm"]}
                              for k, v in n123.items()},
                "noise_13": {k: short_row(v) for k, v in n13.items()},
                "load_x1.3": short_row(g11["load_x1.3"]),
                "breaking_points": bp},
    }
    gx = OUT / "g11_ext_dev.json"
    if gx.exists():
        ext = load(gx)
        res["g11_extension_dev_not_preregistered"] = {
            "source": "results/revision/f7b/g11_ext_dev.json", "data": ext["data"], "rule": ext["rule"],
            "nominal": ext["nominal"], "summary": ext["summary"],
            "line_factor": {k: ({"f7b": v["f7b"]["k"], "frozen": v["frozen"]["k"], "baseline": v["baseline"],
                                 "p": v["f7b"]["p_vs_baseline"], "s_star": v["s_star"],
                                 "breaks": v["breaks_prereg_rule"]} if "not_solved" not in v else v)
                            for k, v in ext["line_factor"].items()}}
    (OUT / "results.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": res["verdict_primary"], "failing": res["failing_primary"],
                      "breaking_points": bp}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
