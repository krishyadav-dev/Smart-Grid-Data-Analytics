"""F2b report tables and headline file, generated from the scored summary (nothing copied by hand).

    python scripts/revision_f2b_tables.py tables [summary.json] > results/revision/f2b/tables.md
    python scripts/revision_f2b_tables.py results                # -> results/revision/f2b/results.json

Every cell names its source in ``results/revision/f2b/summary.json`` (``primary.*``, ``secondary.*``, ``g11b_primary_band.*``);
the dev dry run nests the same layout under ``summary``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "revision" / "f2b"
DEFAULT = OUT / "summary.json"
VARS = ("frozen", "sas", "f2", "f2b")
ALL_VARS = ("frozen", "sas", "lf", "gaps", "f2", "f2_sas", "f2b")


def _rng(v, nd=2, signed=True):
    lo, md, hi = v
    f = (lambda x: f"{x:+.{nd}f}") if signed else (lambda x: f"{x:.{nd}f}")
    return f"{f(lo)} … {f(hi)} ({f(md)})"


def verdict_tables(s: dict, key: str, src: str) -> list[str]:
    lo, hi = s["band_pct"]
    out = [f"Band: annual error {lo:+.2f} % … {hi:+.2f} %; DT-day MAE ≤ {s['mae_max_kwh']:.2f} kWh. Cells: annual "
           f"error % min … max (median) over seeds, then DT-day MAE kWh min … max (median); ✔ / ✘ = level passes / fails "
           f"(every seed in band and MAE ok); *stress* = G11 level, no verdict. Source `{src}` `{key}`.", ""]
    for sc, d in s["scenarios"].items():
        out.append(f"**{sc}** ({d['group']}; {d['unit']}); `{key}.scenarios.{sc}.levels[i].variants.<v>`")
        out.append("")
        out.append("| level | kind | " + " | ".join(f"{v} annual | {v} MAE" for v in VARS) + " |")
        out.append("|---|---|" + "---|---|" * len(VARS))
        for lv in d["levels"]:
            kind = "core" if lv["core"] else "*stress*"
            cells = []
            for v in VARS:
                c = lv["variants"][v]
                mark = "" if not lv["core"] else (" ✔" if c["pass"] else " ✘")
                cells.append(_rng(c["error_pct_min_median_max"], 1 if v == "frozen" else 2) + mark)
                cells.append(_rng(c["mae_kwh_min_median_max"], 2, False))
            out.append(f"| {json.dumps(lv['level'])} | {kind} | " + " | ".join(cells) + " |")
        vd = d["verdict"]
        out.append("")
        out.append("Core levels passed / core levels (first failing level): " + "; ".join(
            f"{v} {vd[v]['core_levels_pass']}/{vd[v]['core_levels']} ({json.dumps(vd[v]['first_failing_level'])})"
            for v in ALL_VARS))
        out.append("")
    df = s["drift_flag"]
    out.append(f"**Drift flag** (`{key}.drift_flag`): group-B runs with the frozen error out of band "
               f"{df['b_runs_frozen_out_of_band']}, flagged {df['flagged']} (sensitivity {df['sensitivity']}); group A "
               f"and C runs {df['a_c_runs']}, flagged {df['a_c_flagged']} (false-flag rate {df['false_flag_rate']}); "
               f"pass = {df['pass']}.")
    out.append("")
    out.append(f"**Group verdicts** (`{key}.group_pass.<variant>.<group>.<annual|mae|both>`)")
    out.append("")
    out.append("| variant | A annual | A MAE | B annual | B MAE | C annual | C MAE | verdict |")
    out.append("|---|---|---|---|---|---|---|---|")
    fv = s["fix_verdict"]
    for v, g in s["group_pass"].items():
        out.append(f"| {v} | " + " | ".join(("✔" if g[x][k] else "✘") for x in ("A", "B", "C")
                                            for k in ("annual", "mae")) + f" | {fv['all_variants'][v]} |")
    out.append("")
    out.append(f"**Fix verdict** (`{key}.fix_verdict`): recommended `{fv['recommended']}` → **{fv['verdict']}**; "
               f"skip-and-scale (`{fv['primary_gap_rule']}`) → {fv['primary_gap_rule_verdict']}; all variants: "
               + ", ".join(f"{k} {v}" for k, v in fv["all_variants"].items()) + ".")
    out.append("")
    return out


def g11_tables(s: dict, key: str) -> list[str]:
    out = [f"**Round-1 G11 sweeps** (`{key}.g11.<sweep>.levels[i]`): annual error % per run; in band ✔ / ✘", ""]
    for sw, d in s["g11"].items():
        out.append(f"*{sw}* ({d['unit']})")
        out.append("")
        out.append("| level | seed | drift max abs dev | flag | frozen | sas | f2 | f2b |")
        out.append("|---|---|---|---|---|---|---|---|")
        for lv in d["levels"]:
            def c(v):
                return f"{lv[v]['error_pct']:+.2f} {'✔' if lv[v]['in_band'] else '✘'}"
            mad = lv.get("max_abs_dev")
            out.append(f"| {lv['level']} | {lv['seed']} | {'–' if mad is None else f'{mad:.2e}'} | {lv['flag']} | "
                       f"{c('frozen')} | {c('sas')} | {c('f2')} | {c('f2b')} |")
        out.append("")
    return out


def g11b_tables(g: dict, key: str) -> list[str]:
    out = [f"**F2b G11 sweeps** (`{key}`; primary band and MAE band)", ""]
    for sc in ("g11b_hh_episodes", "g11b_spikes"):
        d = g[sc]
        out.append(f"*{sc}* (`{key}.{sc}.levels[i]`); first level failing band or MAE: "
                   f"{json.dumps(d['first_level_failing_band_or_mae'])}")
        out.append("")
        hdr = "| level | " + " | ".join(f"{v} annual % | {v} MAE kWh" for v in VARS) + " | f2b mean w |"
        if sc == "g11b_spikes":
            hdr += " spike-day MAE f2 | spike-day MAE f2b |"
        out.append(hdr)
        out.append("|---|" + "---|---|" * len(VARS) + "---|" + ("---|---|" if sc == "g11b_spikes" else ""))
        for c in d["levels"]:
            cells = []
            for v in VARS:
                e, m = c[v]["error_pct_per_seed"], c[v]["mae_kwh_per_seed"]
                cells.append(f"{min(e):+.2f} … {max(e):+.2f}")
                cells.append(f"{min(m):.2f} … {max(m):.2f}")
            row = f"| {c['level']} | " + " | ".join(cells) + f" | {sum(c['f2b_w_mean_jul_dec']) / len(c['f2b_w_mean_jul_dec']):.2f} |"
            if sc == "g11b_spikes":
                a, b = c["spike_day_mae_kwh"]["f2"], c["spike_day_mae_kwh"]["f2b"]
                row += f" {min(a):.1f} … {max(a):.1f} | {min(b):.1f} … {max(b):.1f} |"
            out.append(row)
        out.append("")
    ps = g["param_sweeps"]
    out.append(f"*Parameter sweeps* (`{key}.param_sweeps.sweeps.<name>.values[i]`; {ps['scenario']}, {ps['runs']} runs)")
    out.append("")
    out.append("| parameter | design | value | f2b annual % (min … max) | f2b MAE kWh (min … max) | in band / MAE ok |")
    out.append("|---|---|---|---|---|---|")
    for name, sw in ps["sweeps"].items():
        for v in sw["values"]:
            e, m = v["error_pct_per_seed"], v["mae_kwh_per_seed"]
            out.append(f"| {name} | {sw['design_value']} | {v['value']} | {min(e):+.2f} … {max(e):+.2f} | "
                       f"{min(m):.2f} … {max(m):.2f} | {'✔' if v['in_band_all'] else '✘'} / {'✔' if v['mae_ok_all'] else '✘'} |")
    out.append("")
    return out


def cmd_tables(argv) -> int:
    path = Path(argv[0]) if argv else DEFAULT
    s = json.loads(path.read_text(encoding="utf-8"))
    s = s.get("summary", s)
    src = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()
    out = []
    if "sealed_base_unperturbed" in s:
        u = s["sealed_base_unperturbed"]
        out.append(f"**Sealed base, unperturbed** (`sealed_base_unperturbed`): truth {u['truth_mwh']:.2f} MWh; " + "; ".join(
            f"{v} {u[v]['error_pct']:+.2f} % / {u[v]['mae_kwh']:.2f} kWh" for v in ALL_VARS) +
            f". By construction (`by_construction`): {json.dumps(s['by_construction'])}.")
        out.append("")
    out.append("### Primary verdict: round-1 criteria unchanged")
    out.append("")
    out += verdict_tables(s["primary"], "primary", src)
    if "secondary" in s:
        out.append("### Secondary verdict: round-1 definitions re-anchored on the sealed base")
        out.append("")
        out += verdict_tables(s["secondary"], "secondary", src)
    out += g11_tables(s["primary"], "primary")
    out += g11b_tables(s["g11b_primary_band"], "g11b_primary_band")
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(out))
    return 0


def cmd_results(argv) -> int:
    s = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    p, q = s["primary"], s.get("secondary")

    def cell(summ, sc, li, v):
        c = summ["scenarios"][sc]["levels"][li]["variants"][v]
        return {"error_pct_min_median_max": c["error_pct_min_median_max"],
                "mae_kwh_min_median_max": c["mae_kwh_min_median_max"], "pass": c["pass"]}
    res = {
        "label": "F2b headline numbers (copied from results/revision/f2b/summary.json by scripts/revision_f2b_tables.py)",
        "source": "results/revision/f2b/summary.json",
        "primary_fix_verdict": p["fix_verdict"], "primary_group_pass": p["group_pass"],
        "primary_drift_flag": p["drift_flag"],
        "secondary_fix_verdict": q["fix_verdict"] if q else None,
        "secondary_criteria": s.get("secondary_criteria"),
        "sealed_base_unperturbed": s.get("sealed_base_unperturbed"), "by_construction": s.get("by_construction"),
        "band_pct": p["band_pct"], "mae_max_kwh": p["mae_max_kwh"],
        "hh_episodes": {f"{lv['level']}": {v: cell(p, "hh_episodes", i, v) for v in VARS}
                        for i, lv in enumerate(p["scenarios"]["hh_episodes"]["levels"])},
        "g11b_breaking": {k: s["g11b_primary_band"][k]["first_level_failing_band_or_mae"]
                          for k in ("g11b_hh_episodes", "g11b_spikes")},
        "engine_check": s["engine_check"],
    }
    path = OUT / "results.json"
    path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tables"
    sys.exit(cmd_results(sys.argv[2:]) if cmd == "results" else cmd_tables(sys.argv[2:]))
