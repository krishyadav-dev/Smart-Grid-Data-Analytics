"""F2 report tables, generated from the scored summary (nothing copied by hand).

    python scripts/revision_f2_tables.py [summary.json] > results/revision/f2/tables.md

Every cell names its source: ``results/revision/f2/summary.json`` ``scenarios.<scenario>.levels[i].variants.<v>``
(or ``g11.<sweep>.levels[i]``).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "results" / "revision" / "f2" / "summary.json"
VARS = ("frozen", "sas", "lf", "gaps", "f2", "f2_sas")


def _r(x, nd=2):
    return "–" if x is None else f"{x:+.{nd}f}"


def _rng(v, nd=2, signed=True):
    lo, md, hi = v
    f = (lambda x: f"{x:+.{nd}f}") if signed else (lambda x: f"{x:.{nd}f}")
    return f"{f(lo)} … {f(hi)} ({f(md)})"


def main(argv=None) -> int:
    path = Path(argv[0]) if argv else DEFAULT
    s = json.loads(path.read_text(encoding="utf-8"))
    s = s.get("summary", s)                                      # the dev dry run nests it
    src = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()
    lo, hi = s["band_pct"]
    out = [f"Band: annual error {lo:+.2f} % … {hi:+.2f} %; DT-day MAE ≤ {s['mae_max_kwh']:.2f} kWh. "
           f"Cells: annual error % min … max (median) over seeds; ✔ = level passes (every seed in band and MAE ok), "
           f"✘ = fails; *stress* = G11 level, no verdict. Source `{src}`.", ""]
    for sc, d in s["scenarios"].items():
        out.append(f"**{sc}** ({d['group']}; {d['unit']}); `scenarios.{sc}.levels[i].variants.<v>`")
        out.append("")
        out.append("| level | kind | DT-days missing | " + " | ".join(VARS) + " | f2 MAE kWh | sas MAE kWh (used days) |")
        out.append("|---|---|---|" + "---|" * len(VARS) + "---|---|")
        for lv in d["levels"]:
            kind = "core" if lv["core"] else "*stress*"
            miss = lv["missing_dt_days_per_seed"]
            cells = []
            for v in VARS:
                c = lv["variants"][v]
                mark = "" if not lv["core"] else (" ✔" if c["pass"] else " ✘")
                cells.append(_rng(c["error_pct_min_median_max"], 1 if v == "frozen" else 2) + mark)
            f2m = lv["variants"]["f2"]["mae_kwh_min_median_max"]
            sm = lv["variants"]["sas"]["mae_kwh_min_median_max"]
            out.append(f"| {json.dumps(lv['level'])} | {kind} | {min(miss)}–{max(miss)} | " + " | ".join(cells)
                       + f" | {_rng(f2m, 2, False)} | {_rng(sm, 2, False)} |")
        vd = d["verdict"]
        out.append("")
        out.append("Verdict (core levels passed / core levels; first failing level): " + "; ".join(
            f"{v} {vd[v]['core_levels_pass']}/{vd[v]['core_levels']} ({json.dumps(vd[v]['first_failing_level'])})"
            for v in VARS))
        out.append("")
    out.append("**G11 sweeps** (`g11.<sweep>.levels[i]`): annual error % per run; in band ✔ / ✘")
    out.append("")
    for sw, d in s["g11"].items():
        out.append(f"*{sw}* ({d['unit']})")
        out.append("")
        out.append("| level | seed | drift max abs dev | flag | frozen | sas | gaps | f2 |")
        out.append("|---|---|---|---|---|---|---|---|")
        for lv in d["levels"]:
            def c(v):
                return f"{lv[v]['error_pct']:+.2f} {'✔' if lv[v]['in_band'] else '✘'}"
            mad = lv.get("max_abs_dev")
            out.append(f"| {lv['level']} | {lv['seed']} | {'–' if mad is None else f'{mad:.2e}'} | {lv['flag']} | "
                       f"{c('frozen')} | {c('sas')} | {c('gaps')} | {c('f2')} |")
        out.append("")
    df = s["drift_flag"]
    out.append(f"**Drift flag** (`drift_flag`): group-B runs with the frozen error out of band "
               f"{df['b_runs_frozen_out_of_band']}, flagged {df['flagged']} (sensitivity {df['sensitivity']}); "
               f"group A and C runs {df['a_c_runs']}, flagged {df['a_c_flagged']} (false-flag rate "
               f"{df['false_flag_rate']}); pass = {df['pass']}.")
    out.append("")
    out.append("**Group verdicts** (`group_pass.<variant>.<group>.<annual|mae|both>`)")
    out.append("")
    out.append("| variant | A annual | A MAE | B annual | B MAE | C annual | C MAE | verdict |")
    out.append("|---|---|---|---|---|---|---|---|")
    fv = s["fix_verdict"]
    for v, g in s["group_pass"].items():
        out.append(f"| {v} | " + " | ".join(("✔" if g[x][k] else "✘") for x in ("A", "B", "C")
                                            for k in ("annual", "mae")) + f" | {fv['all_variants'][v]} |")
    out.append("")
    out.append(f"**Fix verdict** (`fix_verdict`): recommended `{fv['recommended']}` → **{fv['verdict']}**; "
               f"plan's skip-and-scale (`{fv['primary_gap_rule']}`) → {fv['primary_gap_rule_verdict']}.")
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
