"""Print the F4 report tables from results/revision/f4/{diagnosis,sweep,results}.json (no computation of new numbers)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "revision" / "f4"


def _f(v, nd=4):
    return "–" if v is None else f"{v:.{nd}f}"


def _ci(c, nd=4):
    return f"[{_f(c[0], nd)}, {_f(c[1], nd)}]"


def diagnosis() -> None:
    d = json.loads((OUT / "diagnosis.json").read_text(encoding="utf-8"))
    p, c, m = d["point_draw0"], d["bootstrap"]["ci95"], d["dev_draw_mean_and_range"]
    print("## diagnosis: data", json.dumps(d["data"]))
    print("\n| Statistic | Point (draw 0) | 95 % | Key |\n|---|---|---|---|")
    rows = [("C1 frozen AUC", p["c1_frozen"]["auc"], c["auc_c1"], "auc_c1"),
            ("C1 AUC, rows with a located downward step (a-i)", p["c1_frozen_auc_step_rows"], c["auc_c1_step_rows"],
             "auc_c1_step_rows"),
            ("Level score AUC (a-iii)", p["a_level"]["auc"], c["auc_level"], "auc_level"),
            ("Missing share AUC (B1)", p["missing_share"]["auc"], c["auc_missing_share"], "auc_missing_share"),
            ("C1 stratified AUC", p["c1_frozen_stratified_auc"], c["strat_auc_c1"], "strat_auc_c1"),
            ("B2 stratified − pooled", None, c["diff_strat_minus_c1"], "diff_strat_minus_c1"),
            ("C1 on I1 (Zheng Eq. 1) AUC", p["b1_c1_imputed_zheng_eq1"]["auc"], c["auc_b1_c1_imputed_zheng_eq1"],
             "auc_b1_c1_imputed_zheng_eq1"),
            ("B3a I1 − masked", None, c["diff_imp1_minus_c1"], "diff_imp1_minus_c1"),
            ("C1 on I2 (linear) AUC", p["b2_c1_imputed_linear"]["auc"], c["auc_b2_c1_imputed_linear"],
             "auc_b2_c1_imputed_linear"),
            ("B3b I2 − masked", None, c["diff_imp2_minus_c1"], "diff_imp2_minus_c1"),
            ("C1 stratum percentile AUC", p["b3_c1_stratum_percentile"]["auc"], c["auc_b3_c1_stratum_percentile"],
             "auc_b3_c1_stratum_percentile"),
            ("C1 level-matched peers AUC", p["c_c1_matched"]["auc"], c["auc_matched"], "auc_matched"),
            ("(c) matched − random", None, c["diff_matched_minus_c1"], "diff_matched_minus_c1"),
            ("Upward step t AUC (d)", p["d_up_t"]["auc"], c["auc_up_t"], "auc_up_t")]
    for name, pt, ci, key in rows:
        print(f"| {name} | {_f(pt)} | {_ci(ci)} | `bootstrap.ci95.{key}` |")
    print("\nAP draw 0:", {k: round(v["ap"], 4) for k, v in p.items() if isinstance(v, dict)})
    print("\nDev draws mean (min–max):")
    for k, v in m.items():
        if "auc" in v:
            print(f"  {k}: AUC {_f(v['auc']['mean'])} ({_f(v['auc']['min'])}–{_f(v['auc']['max'])}), "
                  f"AP {_f(v['ap']['mean'])} ({_f(v['ap']['min'])}–{_f(v['ap']['max'])})")
        else:
            print(f"  {k}: {_f(v['mean'])} ({_f(v['min'])}–{_f(v['max'])})")
    print("\nDecision:", json.dumps(d["decision"], indent=1))
    ds = d["descriptive"]
    print("\nDescriptive:")
    for k in ("thief_share_with_down_step", "thief_share_without_down_step", "rows_with_down_step",
              "thief_share_with_up_step", "thief_share_without_up_step", "rows_with_up_step"):
        print(f"  {k}: {ds[k]}")
    for nm in ("down", "up"):
        sp, st = ds[f"{nm}_step_position"], ds[f"{nm}_step_t"]
        print(f"  {nm} position thieves deciles {sp['thieves_decile_counts']}")
        print(f"  {nm} position honest  deciles {sp['honest_decile_counts']}")
        print(f"  {nm} position quantiles thieves {sp['thieves_quantiles']} honest {sp['honest_quantiles']} "
              f"KS {sp['ks_statistic']:.4f} p {sp['ks_pvalue']:.3g}")
        print(f"  {nm} t quantiles thieves {st['thieves_quantiles']} honest {st['honest_quantiles']} "
              f"KS {st['ks_statistic']:.4f}")
    print("\n| Missing stratum | Rows | Thieves | Thief share | C1 AUC | Up-t AUC | Level AUC | Share with down step |")
    print("|---|---|---|---|---|---|---|---|")
    for s, v in ds["missing_strata"].items():
        print(f"| {s} | {v['rows']} | {v['thieves']} | {_f(v['thief_share'])} | {_f(v['c1_auc'])} | "
              f"{_f(v['up_t_auc'])} | {_f(v['level_auc'])} | {_f(v['share_with_down_step'])} |")
    for k in ("missing_share_quantiles", "level_quantiles", "leading_missing_days_quantiles"):
        print(f"  {k}: {ds[k]}")


def sweep() -> None:
    p = OUT / "sweep.json"
    if not p.exists():
        return
    s = json.loads(p.read_text(encoding="utf-8"))
    names = s["variants"]
    print("\n## sweep\n| Kind | W days | G | " + " | ".join(names) + " |")
    print("|---|---|---|" + "---|" * len(names))
    for r in s["rows"]:
        cells = [f"{_f(r[k]['auc'])} {_ci(r[k]['auc_ci95'])}" for k in names]
        print(f"| {r['kind']} | {r['window_days']} | {r['group_size']} | " + " | ".join(cells) + " |")
    print("breaking points:", s["breaking_point"])


def results() -> None:
    p = OUT / "results.json"
    if not p.exists():
        return
    r = json.loads(p.read_text(encoding="utf-8"))
    print("\n## results", json.dumps(r["data"]))
    print("| Score | AUC mean (range) | AP mean (range) | MAP@100 | MAP@200 |\n|---|---|---|---|---|")
    for k, v in {**r["scores"], "cnn": {"mean_and_range": r["cnn"]["mean_and_range"]}}.items():
        mr = v["mean_and_range"]
        print(f"| {k} | {_f(mr['auc']['mean'])} ({_f(mr['auc']['min'])}–{_f(mr['auc']['max'])}) | "
              f"{_f(mr['ap']['mean'])} ({_f(mr['ap']['min'])}–{_f(mr['ap']['max'])}) | "
              f"{_f(mr['map_at_100']['mean'])} | {_f(mr['map_at_200']['mean'])} |")
    print("\nPrecision top 1 % / 5 %, draw 0:")
    for k, v in r["scores"].items():
        d0 = v["per_draw"][0]
        print(f"  {k}: {_f(d0['precision_top_1pct'])} / {_f(d0['precision_top_5pct'])}")
    for lv, c in r["bootstrap"]["ci"].items():
        print(f"\nIntervals at {lv} ({r['bootstrap']['levels'][lv]:.4f}):")
        for k, v in c.items():
            print(f"  {k}: AUC {_ci(v['auc'])} AP {_ci(v['ap'])}")
    print("\nVerdict:", json.dumps(r["verdict"], indent=1))
    print("frozen C1 signal rule 95:", r["frozen_c1_signal_rule_95"])


if __name__ == "__main__":
    diagnosis()
    sweep()
    results()
    sys.exit(0)
