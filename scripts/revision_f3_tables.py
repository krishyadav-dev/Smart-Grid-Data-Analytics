"""Paper revision F3: the report's number tables, printed as markdown from the committed records.

Each value is rounded once from the full-precision file value (the first report rounded some values twice).  Nothing
is recomputed and nothing is written; the output is pasted into ``results/revision/f3/report.md``.

    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_f3_tables.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
F3 = ROOT / "results" / "revision" / "f3"
FAMS = ("N1", "N2", "N3", "N4", "N5", "N6")
NAMES = {"fuse6_max": "fuse6_max", "fuse3_mean": "fuse3_mean", "block": "block", "peak": "peak", "frac": "frac",
         "jokar_update": "Jokar update", "jokar_static": "Jokar static", "c1": "C1"}
DETS = tuple(NAMES)


def f3(x: float) -> str:
    return f"{x:.3f}"


def s3(x: float) -> str:
    return f"{x:+.3f}"


def ci(c, fmt=f3) -> str:
    return f"[{fmt(c[0])}, {fmt(c[1])}]"


def load(name: str) -> dict:
    return json.loads((F3 / name).read_text(encoding="utf-8"))


def development(rh: dict) -> list[str]:
    out = ["| Detector | Macro AP [95 % CI] | Macro precision at 1 % | Pooled thieves found at 1 % |",
           "|---|---|---|---|"]
    for d in ("fuse6_max", "fuse3_mean", "jokar_update", "jokar_static", "c1"):
        fs = rh["inj4_development"]["detectors"][d]["family_sets"]["all_six"]
        out.append(f"| {NAMES[d]} | {f3(fs['macro_average_precision'])} {ci(fs['macro_average_precision_ci95'])} | "
                   f"{f3(fs['macro_precision_at_1pct'])} | {fs['pooled_thieves_found_at_1pct']} |")
    return out


def per_family(t: dict) -> list[str]:
    out = ["| Detector | N1 ramp | N2 clipping | N3 intermittent | N4 night-only | N5 offset (new) | N6 peak shift (new) |",
           "|---|---|---|---|---|---|---|"]
    for d in DETS:
        cells = []
        for k in FAMS:
            p = t["detectors"][d]["per_family"][k]
            cells.append(f"{f3(p['average_precision'])} {ci(p['ap_ci95'])}" + (" *" if p["above_chance_rule"] else ""))
        out.append(f"| {NAMES[d]} | " + " | ".join(cells) + " |")
    prev = [f"{t['detectors']['fuse6_max']['per_family'][k]['prevalence']:.4f}" for k in FAMS]
    out.append("| prevalence (chance) | " + " | ".join(prev) + " |")
    out += ["", "| Detector | N1 | N2 | N3 | N4 | N5 | N6 |", "|---|---|---|---|---|---|---|"]
    for d in DETS:
        cells = []
        for k in FAMS:
            b = t["detectors"][d]["per_family"][k]["budget_1pct"]
            cells.append(f"{b['thieves_found']} / {f3(b['precision'])} / {b['honest_day_rate']:.4f}")
        out.append(f"| {NAMES[d]} | " + " | ".join(cells) + " |")
    return out


def family_sets(t: dict) -> list[str]:
    out = ["| Detector | Macro AP N1-N6 | Macro P@1 % N1-N6 | Thieves found N1-N6 | Macro AP re-drawn N1-N4 | "
           "Macro AP new N5-N6 | Thieves found N5-N6 |", "|---|---|---|---|---|---|---|"]
    for d in DETS:
        fs = t["detectors"][d]["family_sets"]
        a, r, n = fs["all_six"], fs["redrawn_n1_n4"], fs["new_forms_n5_n6"]
        out.append(f"| {NAMES[d]} | {f3(a['macro_average_precision'])} {ci(a['macro_average_precision_ci95'])} | "
                   f"{f3(a['macro_precision_at_1pct'])} {ci(a['macro_precision_at_1pct_ci95'])} | "
                   f"{a['pooled_thieves_found_at_1pct']} | "
                   f"{f3(r['macro_average_precision'])} {ci(r['macro_average_precision_ci95'])} | "
                   f"{f3(n['macro_average_precision'])} {ci(n['macro_average_precision_ci95'])} | "
                   f"{n['pooled_thieves_found_at_1pct']} |")
    one = sorted(((t["detectors"][d]["all_families_one_target"]["average_precision"], d) for d in DETS), reverse=True)
    out += ["", "all families as one target: " + ", ".join(f"{NAMES[d]} {f3(v)}" for v, d in one)]
    return out


def paired(t: dict) -> list[str]:
    out = ["| Pair | Macro AP N1-N6 | Macro AP N1-N4 | Macro AP N5-N6 | Macro P@1 % N1-N6 | Thieves found N1-N6 |",
           "|---|---|---|---|---|---|"]
    pairs = [(a, b) for a in ("fuse6_max", "fuse3_mean") for b in ("jokar_update", "jokar_static", "c1")]
    pairs += [(a, "jokar_update") for a in ("block", "peak", "frac")]
    for a, b in pairs:
        p = t["paired_differences"][f"{a}_minus_{b}"]["family_sets"]
        cells = [f"{s3(p[s]['macro_ap']['point'])} {ci(p[s]['macro_ap']['ci95'])}"
                 for s in ("all_six", "redrawn_n1_n4", "new_forms_n5_n6")]
        m = p["all_six"]["macro_precision_at_1pct"]
        cells.append(f"{s3(m['point'])} {ci(m['ci95'])}")
        cells.append(f"{p['all_six']['pooled_thieves_found_difference']:+d}")
        out.append(f"| {NAMES[a]} - {NAMES[b]} | " + " | ".join(cells) + " |")
    pf = t["paired_differences"]["fuse6_max_minus_jokar_update"]["per_family_ap"]
    out += ["", "per family fuse6_max - Jokar update: "
            + ", ".join(f"{k} {s3(pf[k]['point'])} {ci(pf[k]['ci95'])}" for k in FAMS)]
    return out


def terciles(t: dict) -> list[str]:
    params = {"N1": "s_max", "N2": "c", "N3": "on_share", "N4": "mean_alpha", "N5": "g", "N6": "s"}
    d0 = t["descriptive_by_parameter_tercile"]
    out = []
    for k in FAMS:
        avail = list(d0["fuse6_max"][k])
        par = params[k] if params[k] in avail else avail[0]
        rng = " / ".join(f"{d0['fuse6_max'][k][par][f'tercile_{i}']['range'][0]:.2f}-"
                         f"{d0['fuse6_max'][k][par][f'tercile_{i}']['range'][1]:.2f}" for i in (1, 2, 3))
        vals = [" / ".join(f3(d0[d][k][par][f"tercile_{i}"]["average_precision"]) for i in (1, 2, 3))
                for d in ("fuse6_max", "jokar_update", "jokar_static", "c1")]
        out.append(f"| {k} {par} ({rng}) | " + " | ".join(vals) + f" |   (params available: {avail})")
    return out


def main() -> int:
    t, rh = load("test_results.json"), load("rehearsal_inj4.json")
    for name, lines in (("development (3.2)", development(rh)), ("per family (6.1)", per_family(t)),
                        ("family sets (6.2)", family_sets(t)), ("paired (6.3)", paired(t)),
                        ("terciles (6.4)", terciles(t))):
        print(f"### {name}")
        print("\n".join(lines))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
