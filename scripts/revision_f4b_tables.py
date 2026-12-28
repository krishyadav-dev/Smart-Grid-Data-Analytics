"""F4b: headline numbers (results.json) and the report tables, from results_h.json, robustness.json, sweep.json and the
round-1 results.  Arithmetic and copying only; no score or label is computed here."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "revision" / "f4b"
NEW = "f4b_up_t_nz"


def _j(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def f(x, k=4):
    return f"{x:.{k}f}"


def ci(c, k=4):
    return f"[{c[0]:.{k}f}, {c[1]:.{k}f}]"


def main() -> int:
    h = _j(OUT / "results_h.json")
    rob = _j(OUT / "robustness.json")
    sw = _j(OUT / "sweep.json")
    r1 = _j(ROOT / "results" / "revision" / "f4" / "results.json")
    so = _j(OUT / "scored_once.json")
    c95 = h["bootstrap"]["ci"]["95"]
    cb = h["bootstrap"]["ci"]["round1_bonferroni"]
    d0 = {k: v["per_draw"][0] for k, v in h["scores"].items()}
    out = {
        "label": "F4b headline numbers (round 2 of F4; extension designed after the round-1 results were seen). H = "
                 "13,559 held-out SGCC training rows, NOT a fresh test (the F4 diagnosis read these labels in "
                 "aggregate). Copied from results_h.json, robustness.json, sweep.json, sweep_ext.json (after results, "
                 "descriptive).",
        "status": "partial: the test-freshness cause of the round-1 PARTIAL cannot be fixed (no unopened labelled "
                  "SGCC row exists, data_check.json)",
        "preregistration_commit": so["preregistration_commit"],
        "h": h["data"],
        "verdict": {"primary_round1_criteria": h["verdict"]["primary_round1_criteria"][NEW],
                    "secondary_S1_top_of_ranking": h["verdict"]["secondary_S1_top_of_ranking"]},
        "h_draw0": {k: {m: d0[k][m] for m in ("auc", "ap", "precision_top_1pct", "precision_top_5pct",
                                               "map_at_100")} for k in d0},
        "h_mean_over_20_draws": {k: {m: v["mean_and_range"][m]["mean"] for m in ("auc", "ap", "precision_top_1pct",
                                                                              "map_at_100")}
                                 for k, v in h["scores"].items()},
        "h_ci95": {k: c95[k] for k in c95},
        "round1_test_rows_for_comparison": {
            "note": "round-1 numbers on the 8,474 E4 test rows (a different set; result of record for F4)",
            "d_up_t_draw0": r1["scores"]["d_up_t"]["per_draw"][0],
            "c1_frozen_draw0": r1["scores"]["c1_frozen"]["per_draw"][0],
            "cnn_per_seed": r1["cnn"]["per_seed"]},
        "sweep_breaking_point": sw["breaking_point"],
        "sweep_ext_breaking_point_after_results": (_j(OUT / "sweep_ext.json")["breaking_point"]
                                                   if (OUT / "sweep_ext.json").exists() else None),
        "robustness_flags": {kind: {s: {k: v[k] for k in ("up_above_half", "f4b_above_half", "c1_below_half",
                                                          "thieves_above_peers")}
                                    for s, v in d["per_stratum"].items()}
                             for kind, d in rob["strata"].items()},
    }
    (OUT / "results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    # tables for the report (stdout)
    print("## H mean (min-max) over 20 draws")
    for k, v in h["scores"].items():
        m = v["mean_and_range"]
        print(f"| {k} | " + " | ".join(f"{f(m[x]['mean'])} ({f(m[x]['min'])}–{f(m[x]['max'])})"
                                       for x in ("auc", "ap", "precision_top_1pct", "map_at_100")) + " |")
    print("## H draw 0")
    for k, v in d0.items():
        print(f"| {k} | " + " | ".join(f(v[x]) for x in ("auc", "ap", "map_at_100", "map_at_200",
                                                           "precision_top_1pct", "precision_top_5pct")) + " |")
    print("## CI")
    for k in c95:
        print(f"| {k} | {ci(c95[k]['auc'])} | {ci(c95[k]['ap'])} | {ci(c95[k]['p1'])} | {ci(cb[k]['auc'])} | "
              f"{ci(cb[k]['ap'])} |")
    print("## verdict", json.dumps(h["verdict"], indent=1))
    print("## robustness")
    for kind, d in rob["strata"].items():
        print(kind, d.get("edges"))
        for s, v in d["per_stratum"].items():
            extra = f" {v.get('first_date', '')}–{v.get('last_date', '')} ({v.get('columns', '')})" if kind == "year" else ""
            print(f"| {kind} {s}{extra} | {v['rows']} | {v['thieves']} | {f(v['thief_share'], 3)} | "
                  + " | ".join(f"{f(v[k]['auc'])} {ci(v[k]['auc_ci95'])}" for k in ("d_up_t", NEW, "c1_frozen",
                                                                                     "a_level")) + " |")
    print("## sweep")
    rows = sw["rows"] + (_j(OUT / "sweep_ext.json")["rows"] if (OUT / "sweep_ext.json").exists() else [])
    for r in rows:
        print(f"| {r['kind']} {r['value']} | {f(r['d_up_t']['auc'])} | {f(r[NEW]['auc'])} {ci(r[NEW]['auc_ci95'])} | "
              f"{f(r['d_up_t']['p_top1'], 3)} | {f(r[NEW]['p_top1'], 3)} | {ci(r['diff_ci95']['p1'], 3)} | "
              f"{f(r['d_up_t']['ap'])} | {f(r[NEW]['ap'])} | {ci(r['diff_ci95']['ap'])} |")
    print(json.dumps(out["sweep_breaking_point"]), json.dumps(out["sweep_ext_breaking_point_after_results"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
