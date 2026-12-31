"""E5: markdown tables for results/revision/e5/report.md, read by key from the run outputs (nothing copied by
hand), and the headline file results/revision/e5/results.json.

    python scripts/revision_e5_tables.py      # prints the tables; writes results.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E5 = ROOT / "results" / "revision" / "e5"
FS = E5 / "faults" / "summary.json"
BS = E5 / "balances" / "summary.json"

METRICS = (("detected", "detected /100"), ("quiet_windows_with_alarm", "quiet alarmed /100"),
           ("false_positive_alerts", "false alerts"), ("faults_split", "split faults"),
           ("type_correct", "type correct"), ("zone_correct", "zone correct"),
           ("no_dip_detected", "no-dip /11"), ("rejected_documents", "rejected docs"))


def _rng(m: dict) -> str:
    return f"{m['min']}" if m["min"] == m["max"] else f"{m['min']}–{m['max']} (med {m['median']:g})"


def fault_tables(fs: dict) -> str:
    out = []
    b = fs["baseline"]
    out.append("Baseline (unperturbed): " + ", ".join(f"{lab} {b[k]}" for k, lab in METRICS if k in b))
    for sweep, s in fs["sweeps"].items():
        out.append(f"\n**{sweep}** ({s['unit']}); cells: min–max over seeds (median); "
                   f"source `results/revision/e5/faults/summary.json` `sweeps.{sweep}.levels[i].metrics.<metric>`\n")
        out.append("| level | seeds | " + " | ".join(lab for _, lab in METRICS) + " | type undetermined |")
        out.append("|---" * (len(METRICS) + 3) + "|")
        for L in s["levels"]:
            m = L["metrics"]
            tu = m["type_undetermined_per_seed"]
            out.append(f"| {L['level']} | {L['seeds']} | " + " | ".join(_rng(m[k]) for k, _ in METRICS)
                       + f" | {min(tu)}–{max(tu)} |")
    out.append("\n**Breakpoints** (`results/revision/e5/faults/summary.json` `breakpoints.<sweep>.<metric>`; "
               "None = no change at any level)\n")
    keys = [k for k, _ in METRICS]
    out.append("| sweep | " + " | ".join(f"{lab}: first change / median outside CI" for k, lab in METRICS[:6]) + " |")
    out.append("|---" * 7 + "|")
    for sweep, bp in fs["breakpoints"].items():
        cells = []
        for k in keys[:6]:
            c = bp[k]
            cells.append(f"{c['first_change']} / {c.get('median_outside_baseline_interval', '–')}")
        out.append(f"| {sweep} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def balance_tables(bs: dict) -> str:
    out = [f"Baseline: bottom-up {bs['baseline']['bottom_up_primary']:.2f} MWh against truth "
           f"{bs['baseline']['true_energy_theft_h1_h4']:.2f} MWh, error {bs['baseline']['error_pct']:+.2f} % "
           "(`balances/summary.json` `baseline`)\n"]
    out.append("**Gain drift** (`balances/summary.json` `drift[i]`)\n")
    out.append("| D (%) | annual error % per seed | min / median / max | max abs gain error over year (%) | "
               "Jul–Dec DT-day MAE kWh per seed |")
    out.append("|---|---|---|---|---|")
    for L in bs["drift"]:
        mx = max(r["gain_error_pct"]["max_abs_over_year"] for r in L["runs"])
        mae = [round(r["dt_day_jul_dec"]["all_dt_days"]["mae_kwh"], 2) for r in L["runs"]]
        out.append(f"| {L['level_pct']} | {', '.join(f'{x:+.2f}' for x in L['error_pct_per_seed'])} | "
                   f"{' / '.join(f'{x:+.2f}' for x in L['error_pct_min_median_max'])} | {mx:.3f} | {mae} |")
    out.append("\n**Missing DT-days** (`balances/summary.json` `missing_dt_days[i]`)\n")
    out.append("| share (%) | DT-days missing | frozen engine error % per seed | skip-and-scale error % per seed |")
    out.append("|---|---|---|---|")
    for L in bs["missing_dt_days"]:
        out.append(f"| {L['level_pct']} | {L['runs'][0]['missing_dt_days']} of {L['runs'][0]['dt_days']} | "
                   f"{', '.join(f'{x:+.1f}' for x in L['frozen_engine_error_pct_per_seed'])} | "
                   f"{', '.join(f'{x:+.2f}' for x in L['skip_and_scale_error_pct_per_seed'])} |")
    return "\n".join(out)


def headline(fs: dict, bs: dict) -> dict:
    h = {"source_faults": "results/revision/e5/faults/summary.json",
         "source_balances": "results/revision/e5/balances/summary.json",
         "fault_baseline": fs["baseline"], "fault_breakpoints": fs["breakpoints"],
         "fault_n_runs": fs["n_runs"],
         "balance_baseline_error_pct": bs["baseline"]["error_pct"],
         "balance_drift_error_pct_min_median_max": {str(L["level_pct"]): L["error_pct_min_median_max"]
                                                   for L in bs["drift"]},
         "balance_missing_frozen_engine_error_pct_min_median_max": {
             str(L["level_pct"]): L["frozen_engine_error_pct_min_median_max"] for L in bs["missing_dt_days"]},
         "balance_missing_skip_and_scale_error_pct_min_median_max": {
             str(L["level_pct"]): L["skip_and_scale_error_pct_min_median_max"] for L in bs["missing_dt_days"]}}
    for sweep, s in fs["sweeps"].items():
        h[f"fault_{sweep}_per_level"] = {
            str(L["level"]): {k: [L["metrics"][k]["min"], L["metrics"][k]["median"], L["metrics"][k]["max"]]
                              for k, _ in METRICS} for L in s["levels"]}
    return h


def main() -> int:
    fs = json.loads(FS.read_text(encoding="utf-8"))
    print(fault_tables(fs))
    if BS.exists():
        bs = json.loads(BS.read_text(encoding="utf-8"))
        print()
        print(balance_tables(bs))
        (E5 / "results.json").write_text(json.dumps(headline(fs, bs), indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
