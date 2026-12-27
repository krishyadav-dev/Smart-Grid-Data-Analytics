"""Print the E4 report tables (Markdown) from results/revision/e4/results.json.  Reads only; computes no new number
except the interval-based readings that design.md section 5 fixes in advance."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "revision" / "e4" / "results.json"


def f(x, d=4):
    return "–" if x is None else f"{x:.{d}f}"


def mr(m, k):
    v = m[k]
    return f"{f(v['mean'])} ({f(v['min'])}–{f(v['max'])})"


def ci(v):
    return f"[{f(v[0])}, {f(v[1])}]"


def reading(v):
    return "above" if v[0] > 0 else "below" if v[1] < 0 else "not distinguished"


def main() -> int:
    r = json.loads(RES.read_text(encoding="utf-8"))
    c1 = r["c1"]
    prev = r["data"]["test_thief_share"]
    print(f"test rows {r['data']['test_rows']}, thieves {r['data']['test_thieves']}, share {f(prev)}\n")

    print("| Method | AUC mean (range) | AP mean (range) | MAP@100 | MAP@200 | key |")
    print("|---|---|---|---|---|---|")
    for key, name in (("raw|g448|t|whole", "C1 raw, G 448, 20 draws"), ("cleaned|g448|t|whole", "C1 cleaned, G 448, 20 draws")):
        m = c1[key]["mean_and_range"]
        print(f"| {name} | {mr(m, 'auc')} | {mr(m, 'ap')} | {mr(m, 'map_at_100')} | {mr(m, 'map_at_200')} | `c1.{key}.mean_and_range` |")
    m = r["cnn"]["mean_and_range"]
    print(f"| Zheng CNN, 3 seeds | {mr(m, 'auc')} | {mr(m, 'ap')} | {mr(m, 'map_at_100')} | {mr(m, 'map_at_200')} | `cnn.mean_and_range` |")
    print(f"\nCNN AUC equals the earlier summary: {r['cnn']['auc_matches_summary']}\n")

    print("| Per draw / seed | AUC | AP | P top 1 % | P top 5 % |")
    print("|---|---|---|---|---|")
    for key in ("raw|g448|t|whole", "cleaned|g448|t|whole"):
        rows = c1[key]["per_draw"]
        p1 = [x["precision_top_1pct"] for x in rows]
        p5 = [x["precision_top_5pct"] for x in rows]
        print(f"| {key} draw 0 | {f(rows[0]['auc'])} | {f(rows[0]['ap'])} | {f(p1[0])} | {f(p5[0])} |")
        print(f"| {key} P top 1 % / 5 % over draws (min–max) | | | {f(min(p1))}–{f(max(p1))} | {f(min(p5))}–{f(max(p5))} |")
    for k, x in r["cnn"]["per_seed"].items():
        print(f"| CNN {k} | {f(x['auc'])} | {f(x['ap'])} | {f(x['precision_top_1pct'])} | {f(x['precision_top_5pct'])} |")

    b = r["bootstrap"]
    print(f"\nBootstrap: {b['resamples']} resamples, stream {b['stream']}\n")
    print("| Score | AUC 95 % | AP 95 % |")
    print("|---|---|---|")
    for k, v in b["ci95"].items():
        print(f"| {k} | {ci(v['auc'])} | {ci(v['ap'])} |")
    print("\n| Paired difference | AUC 95 % | reading | AP 95 % | reading |")
    print("|---|---|---|---|---|")
    for k, v in b["paired_difference_ci95"].items():
        print(f"| {k} | {ci(v['auc'])} | {reading(v['auc'])} | {ci(v['ap'])} | {reading(v['ap'])} |")
    a, p = b["ci95"]["c1_raw_d0"]["auc"], b["ci95"]["c1_raw_d0"]["ap"]
    print(f"\nSignal rule (design 5): AUC lower {f(a[0])} > 0.5: {a[0] > 0.5}; AP lower {f(p[0])} > {f(prev)}: {p[0] > prev}")

    print("\n| Descriptive: C1 configuration / size | AUC mean (range) | AP mean (range) |")
    print("|---|---|---|")
    for key, v in c1.items():
        if key in ("raw|g448|t|whole", "cleaned|g448|t|whole"):
            continue
        m = v["mean_and_range"]
        print(f"| {key} ({len(v['per_draw'])} draws) | {mr(m, 'auc')} | {mr(m, 'ap')} |")
    print("\n| Descriptive reference | AUC | AP |")
    print("|---|---|---|")
    for k, v in r["references_descriptive"].items():
        if isinstance(v, dict):
            print(f"| {k} | {f(v['auc'])} | {f(v['ap'])} |")
    print(f"| random (AP = share) | 0.5 | {f(r['references_descriptive']['random_ap_equals_prevalence'])} |")
    print(f"\nlocated step (raw, draw 0): {r['located_step_raw_d0']}")
    a = r["c1_all_consumers_raw_d0_descriptive"]
    print(f"all consumers raw d0: AUC {f(a['auc'])} AP {f(a['ap'])} n {a['n']} thieves {a['thieves']}")
    print(f"elapsed {r['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
