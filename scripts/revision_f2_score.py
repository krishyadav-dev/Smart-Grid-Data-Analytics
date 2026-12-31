"""F2 sealed scoring (paper revision): the balance with missing and drifting meter data.

    python scripts/revision_f2_score.py design   # write results/revision/f2/preregistration.json (commit + tag it)
    python scripts/revision_f2_score.py run      # draw the sealed sets (streams revision.f2.sealed/*) and score once
    python scripts/revision_f2_score.py summary  # re-read runs.jsonl and rewrite summary.json / results.json

``run`` refuses to start unless ``preregistration.json`` equals :data:`DESIGN`, is committed, and the F2 code
files have no uncommitted change; it writes ``scored_once.json`` (with the pre-registration commit) before the
first sealed draw and refuses to run if that marker exists.  Frozen engine: ``ntl_engine.balance_estimates``
unchanged (``revision_f2_runner.engine``).  Writes ``results/revision/f2/`` only.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f2_common as C  # noqa: E402
import revision_f2_runner as R  # noqa: E402
from src.revision import balance_gaps as G  # noqa: E402

OUT = R.OUT
PREREG = OUT / "preregistration.json"
MARKER = OUT / "scored_once.json"
RUNS = OUT / "runs.jsonl"
SUMMARY = OUT / "summary.json"
CODE_FILES = ("scripts/revision_f2_common.py", "scripts/revision_f2_runner.py", "scripts/revision_f2_score.py",
              "src/revision/balance_gaps.py")

# ---------------------------------------------------------------------------------------------- frozen choices
# Fixed from the development draws only (results/revision/f2/dev/grid.json; streams revision.f2.dev/*).
RULES = G.GapRules(window=14, min_days=3, drift_half_window=7, drift_threshold=5e-4, coverage_min=0.0,
                   drift_anchor_days=30)
RECOMMENDED = "f2"              # the F2 pipeline put forward (see design()["variants"])
PRIMARY_GAP_RULE = "sas"        # the plan's fix (pre-registered in E5)
MAE_FACTOR = 1.25               # DT-day MAE band = 1.25 x the unperturbed Jul-Dec MAE [our choice]
FLAG_SENSITIVITY_MIN = 0.90
FLAG_FALSE_MAX = 0.05
ENGINE_CHECK_SEED = 0           # DT-only scenarios: the real engine is also run on this seed and compared

CORE_LEVELS = {   # levels with a pass/fail verdict; the others are G11 stress levels (breaking point only)
    "common_days": [0.5, 2.0, 5.0, 10.0], "group_days": [3, 6, 9], "blocks_independent": [3, 7, 14],
    "blocks_common": [3, 7, 14], "peak_months": [10.0, 25.0], "long_blocks": [], "intraday": [6, 12],
    "ct_batch": [[4, 0.25], [4, 0.5], [13, 0.25], [13, 0.5]], "ct_step": [[13, 0.5]],
    "hh_episodes": [5.0, 10.0], "hh_dcu": [2.0, 5.0], "hh_dcu_with_dt": [5.0],
}


def band_from_e5() -> dict:
    """Annual-error band: the unperturbed error +/- the largest deviation from it over E5's within-class
    drift runs (D <= 0.5 %, class 0.5S; results/revision/e5/balances/summary.json)."""
    s = json.loads(R.E5_BALANCES.read_text(encoding="utf-8"))
    base = float(s["baseline"]["error_pct"])
    within = [float(x) for lv in s["drift"] if lv["level_pct"] <= 0.5 for x in lv["error_pct_per_seed"]]
    h = max(abs(x - base) for x in within)
    return {"source": "results/revision/e5/balances/summary.json baseline.error_pct and "
                      "drift[level_pct<=0.5].error_pct_per_seed",
            "unperturbed_error_pct": base, "within_class_drift_error_pct": within, "half_width_pp": h,
            "lo_pct": base - h, "hi_pct": base + h}


def mae_band() -> dict:
    fz = json.loads(R.FROZEN_SUMMARY.read_text(encoding="utf-8"))
    m = float(fz["balance"]["dt"]["jul_dec_test"]["netted_lambda_0"]["all_dt_days"]["mae_kwh"])
    return {"source": "results/layer3_v2/ntl/summary.json balance.dt.jul_dec_test.netted_lambda_0.all_dt_days.mae_kwh",
            "unperturbed_mae_kwh": m, "factor": MAE_FACTOR, "max_kwh": MAE_FACTOR * m}


def design() -> dict:
    return {
        "experiment": "F2 balance with missing and correlated meter data (paper revision, fix phase; "
                      "extension designed after the E5 results were seen, tested on fresh sealed draws)",
        "plan": "results/final/revision/revision_fix_plan.md section 2 F2 (shortcomings S13, S15)",
        "dataset": "v2",
        "engine": "ntl_engine.balance_estimates(frame, hh, consumer_index, None, lambdas_assumed=(0.0,), "
                  "dt_energy_15min=<perturbed>, offline='neighbour'); bottom-up A2 primary estimate (as E5)",
        "layer": "src/revision/balance_gaps.py (rules in its module docstring)",
        "household_gap_rule": "frozen engine (variants frozen, sas, lf): an offline household day counts 0 in "
                              "the billed sum and gets E^_offline (neighbour ratio as a median of daily ratios; "
                              "fallback own median by month and day type). F2 variants (gaps, f2, f2_sas): the "
                              "same neighbour structure with the ratio taken as a ratio of sums "
                              "(balance_gaps.offline_estimate_ratio_of_sums), and a DT-day with no household "
                              "online is treated as missing. Evidence (development draws only): "
                              "results/revision/f2/dev/grid.json (dcu_days, dcu_as_missing_w30_m3) and "
                              "results/revision/f2/dev/candidates.json (households)",
        "completeness_rule": "a DT-day is used only if all its 15-min DT-meter intervals are present and finite",
        "variants": dict(G.VARIANT_DOC),
        "rules": {"local_fill_window_days": RULES.window, "local_fill_min_days": RULES.min_days,
                  "drift_track_half_window_days": RULES.drift_half_window,
                  "drift_flag_threshold_max_abs_factor_dev": RULES.drift_threshold,
                  "drift_track_anchor_days": RULES.drift_anchor_days,
                  "household_coverage_min": RULES.coverage_min,
                  "choice_evidence": "results/revision/f2/dev/grid.json (pass 1: windows 7/14/30/60 x min days 3/7; "
                                     "14/3 chosen: best or tied on peak-month and long blocks, 60 worse), "
                                     "results/revision/f2/dev/candidates.json (pass 2: ratio of sums, zero-coverage "
                                     "rule, drift track half-window 7 chosen over 15/30 and over the straight line, "
                                     "which failed gain steps; track_noise: anchor 30 days chosen over the first "
                                     "track value (noise) and over 60 days (bias under drift)), "
                                     "results/revision/f2/dev/final_dry_run.json"},
        "recommended": RECOMMENDED, "primary_gap_rule": PRIMARY_GAP_RULE,
        "drift_layer": {
            "statistic": "r_d = (sum_DT E_DT,d + L^_tech,d) / E_head,d on days with every DT-day used",
            "track": f"s = centred rolling median of r over +/- {RULES.drift_half_window} days (min 5 days), "
                     "linearly interpolated over other days; factor c_d = s_d / anchor, anchor = median of r "
                     f"over the first {RULES.drift_anchor_days} days of the year (assumed calibration period)",
            "correction": "E_DT,d / c_d for every DT; applied always (c ~ 1 when nothing drifts)",
            "flag": f"max_d |c_d - 1| > {RULES.drift_threshold}",
            "threshold_reasoning": "a common DT drift reaching x at the year end (linear) shifts the annual "
                                   "bottom-up estimate by about x/2 x 10.3 GWh; x = 1e-3 moves it by about the "
                                   "band half-width (~3 % of 169.8 MWh); the flag fires at half that (5e-4)",
            "diagnostic": "the straight-line slope (balance_gaps.drift_check) is reported per run, not used",
            "ltech": "results/layer3_v2/ntl/ltech_real.parquet (frozen power-flow losses on the unperturbed metered "
                     "DT loads); not re-run under drift (its own change is ~2 delta x L_tech / E_head, about "
                     "4 % of delta); a loss-model error is swept in g11_ltech_scale",
            "assumption": "the head meter is stable; swept in g11_head_drift (G11)",
        },
        "scenarios": C.SCENARIOS, "dt_gap_share_pct": C.DT_GAP_SHARE_PCT, "g11_sweeps": C.G11_SWEEPS,
        "core_levels": CORE_LEVELS,
        "seeds": {"sealed_per_level": C.N_SEEDS["sealed"],
                  "streams": "src.data_source.config.rng('revision.f2.sealed/<scenario>/L<level index>/s<seed>')"},
        "peak_months_rule": "the 3 calendar months with the largest metered DT energy (engine-visible data)",
        "engine_calls": "household scenarios: the frozen engine is re-run on every draw; DT-only scenarios: the "
                        "exact fast path (NTL^_B linear in E_DT; dev check results/revision/f2/dev/checks.json) on "
                        f"every draw and, on seed {ENGINE_CHECK_SEED} of every DT-only level and every G11 run, "
                        "the real engine as well, which must agree to 1e-6 kWh per DT-day or the run stops",
        "criteria": {
            "annual_error_band": band_from_e5(),
            "dt_day_mae_band": mae_band(),
            "dt_day_mae_definition": "Jul-Dec DT-day MAE against the h1-h4 truth over DT-days with an estimate "
                                     "(frozen and lf: every DT-day; sas: used DT-days only, coverage reported)",
            "level_pass": "per (variant, scenario, level): annual pass = every sealed seed's annual error inside "
                          "the band; MAE pass = every seed's DT-day MAE at most the MAE band; pass = both",
            "scenario_pass": "a scenario passes (annual / MAE / both) for a variant if every core level passes it; "
                             "stress levels report the smallest level that fails (breaking point), no verdict",
            "group_pass": "group A (correlated outages), B (drift, head meter stable), C (household gaps with DT "
                          "gaps): every scenario of the group with core levels passes (annual / MAE / both)",
            "fix_verdict": "pass: the recommended variant passes groups A, B and C on both criteria; partial: it "
                           "passes the annual criterion in groups A and C (whatever B and the MAE give); fail "
                           "otherwise. Every component is reported. The plan's skip-and-scale is judged the same "
                           "way and reported beside it",
            "drift_flag": f"sensitivity: of the group-B runs (all levels) whose frozen error lies outside the band, "
                          f"at least {FLAG_SENSITIVITY_MIN:.0%} flagged; false flags: of the group-A and C runs, at "
                          f"most {FLAG_FALSE_MAX:.0%} flagged",
        },
        "sources": "results/revision/f2/references.md (BSES Delhi AMISP SLA levels; IS 2705 (Part 2):1992 Table 1C "
                   "CT class 0.5S; IS 14697:1999 Table 11 via E5)",
    }


def _to_json(obj):
    return json.loads(json.dumps(obj, default=R._json))


def check_preregistered() -> str:
    if not PREREG.exists():
        raise SystemExit("no pre-registration: run 'design' and commit it first")
    if json.loads(PREREG.read_text(encoding="utf-8")) != _to_json(design()):
        raise SystemExit("preregistration.json differs from design()")
    rel = PREREG.relative_to(ROOT).as_posix()
    try:
        R.git("ls-files", "--error-unmatch", rel)
    except subprocess.CalledProcessError:
        raise SystemExit(f"{rel} is not committed")
    for f in (rel, *CODE_FILES):
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", f], cwd=ROOT).returncode != 0:
            raise SystemExit(f"{f} has uncommitted changes: commit the design first")
    return R.git("log", "-1", "--format=%H", "--", rel)


def cmd_design(args) -> int:
    R.write_json(PREREG, design())
    print(f"wrote {PREREG.relative_to(ROOT)}")
    return 0


def _slim(rec: dict) -> dict:
    c = rec["completeness"]
    rec["completeness"] = {"total": c["total"],
                           "per_dt_missing": {k: v["dt_days_missing"] for k, v in c["per_dt"].items()},
                           "household_days_offline": int(sum(v.get("household_days_offline", 0)
                                                             for v in c["per_dt"].values())),
                           "used_dt_days_no_household_online": int(sum(v.get("used_dt_days_no_household_online", 0)
                                                                       for v in c["per_dt"].values()))}
    return rec


def cmd_run(args) -> int:
    commit = check_preregistered()
    if MARKER.exists():
        raise SystemExit(f"{MARKER.relative_to(ROOT)} exists: the sealed sets were already drawn and scored once")
    R.write_json(MARKER, {"opened_at": pd.Timestamp.now(tz="UTC").isoformat(), "preregistration_commit": commit,
                          "head": R.git("rev-parse", "HEAD"), "streams": "revision.f2.sealed/*",
                          "note": "written before the first sealed draw; the sealed sets are drawn and scored once"})
    t0 = time.perf_counter()
    inp = R.load_inputs()
    est0 = R.engine(inp, inp["dt15"], inp["hh"])
    base = float(est0["bottom_up"].sum() / 1e3)
    fz = json.loads(R.FROZEN_SUMMARY.read_text(encoding="utf-8"))["balance"]["annual_mwh"]["year"]["bottom_up_primary"]
    if abs(base - fz) >= 0.01:
        raise SystemExit(f"baseline {base} != frozen {fz}")
    RUNS.unlink(missing_ok=True)
    n = 0
    with RUNS.open("w", encoding="utf-8") as fh:
        jobs = [(sc, li, lvl, si) for sc in C.SCENARIOS for li, lvl in enumerate(C.SCENARIOS[sc]["levels"])
                for si in range(C.N_SEEDS["sealed"])]
        jobs += [(sc, li, lvl, si) for sc in C.G11_SWEEPS for li, lvl in enumerate(C.G11_SWEEPS[sc]["levels"])
                 for si in range(C.G11_SWEEPS[sc].get("seeds", 1))]
        for sc, li, lvl, si in jobs:
            case = C.build_case("sealed", sc, li, lvl, si, inp)
            hh_changed = case["hh"] is not inp["hh"]
            rec = R.run_case(inp, case, RULES, est0=est0, real_engine=hh_changed)
            rec["seed"] = si
            rec["engine"] = "real" if hh_changed else "fast_path"
            if not hh_changed and (si == ENGINE_CHECK_SEED or sc in C.G11_SWEEPS):
                e_real = R.engine(inp, case["dt15"], case["hh"])
                e_fast = R.fast_engine(est0, case["dt15"])
                d = float((e_real["ntl_dt"][0.0] - e_fast["ntl_dt"][0.0]).abs().to_numpy().max())
                rec["engine_check_max_abs_diff_kwh"] = d
                if not d < 1e-6:
                    raise SystemExit(f"fast path differs from the engine on {sc} L{li} s{si}: {d}")
            fh.write(json.dumps(_slim(rec), default=R._json) + "\n")
            fh.flush()
            n += 1
            v = rec["variants"]
            logging.info("%s L%d s%d: frozen %.2f sas %.2f lf %.2f gaps %.2f f2 %.2f", sc, li, si,
                         v["frozen"]["error_pct"], v["sas"]["error_pct"], v["lf"]["error_pct"],
                         v["gaps"]["error_pct"], v["f2"]["error_pct"])
    logging.info("%d runs in %.0f s", n, time.perf_counter() - t0)
    cmd_summary(args)
    return 0


# ---------------------------------------------------------------------------------------------- summary

def _key(level) -> str:
    return json.dumps(level)


def summarise(rows: list[dict], des: dict) -> dict:
    band = des["criteria"]["annual_error_band"]
    lo, hi = band["lo_pct"], band["hi_pct"]
    mmax = des["criteria"]["dt_day_mae_band"]["max_kwh"]
    variants = list(des["variants"])
    out = {"label": "F2 sealed scoring (streams revision.f2.sealed/*), scored once; design in "
                    "results/revision/f2/preregistration.json",
           "band_pct": [lo, hi], "mae_max_kwh": mmax, "scenarios": {}, "g11": {}}
    core = {sc: {_key(x) for x in lv} for sc, lv in des["core_levels"].items()}
    for sc, spec in des["scenarios"].items():
        levels = []
        for lvl in spec["levels"]:
            rs = [r for r in rows if r["scenario"] == sc and _key(r["level"]) == _key(lvl)]
            row = {"level": lvl, "core": _key(lvl) in core[sc], "seeds": len(rs),
                   "missing_dt_days_per_seed": [r["completeness"]["total"]["dt_days_missing"] for r in rs],
                   "variants": {}}
            if rs and "household_days_offline" in rs[0]["completeness"]:
                row["household_days_offline_per_seed"] = [r["completeness"]["household_days_offline"] for r in rs]
                row["used_dt_days_no_household_online_per_seed"] = [
                    r["completeness"]["used_dt_days_no_household_online"] for r in rs]
            row["drift_max_abs_dev_per_seed"] = [r["drift"].get("max_abs_dev") for r in rs]
            row["drift_flag_per_seed"] = [r["drift"].get("flag") for r in rs]
            if rs and "energy_weighted_drift" in rs[0]["meta"]:
                row["energy_weighted_drift_per_seed"] = [r["meta"]["energy_weighted_drift"] for r in rs]
            for v in variants:
                e = [r["variants"][v]["error_pct"] for r in rs]
                mae = [r["variants"][v]["dt_day_jul_dec"]["mae_kwh"] for r in rs]
                cov = [r["variants"][v]["dt_day_jul_dec"]["n"] for r in rs]
                inb = [lo <= x <= hi for x in e]
                okm = [m is not None and m <= mmax for m in mae]
                cell = {"error_pct_per_seed": e, "error_pct_min_median_max": [min(e), float(np.median(e)), max(e)],
                        "seeds_in_band": int(sum(inb)), "mae_kwh_per_seed": mae,
                        "mae_kwh_min_median_max": [min(mae), float(np.median(mae)), max(mae)],
                        "dt_days_scored_jul_dec_per_seed": cov, "seeds_mae_ok": int(sum(okm)),
                        "pass_annual": bool(all(inb)), "pass_mae": bool(all(okm)),
                        "pass": bool(all(inb) and all(okm))}
                if v in ("lf", "gaps", "f2"):
                    f = [r["variants"][v].get("dt_day_jul_dec_filled_only", {}).get("mae_kwh") for r in rs]
                    cell["filled_only_mae_kwh_per_seed"] = f
                row["variants"][v] = cell
            levels.append(row)
        verdict = {}
        for v in variants:
            cl = [l for l in levels if l["core"]]
            st = [l for l in levels if not l["core"]]
            first_fail = next((l["level"] for l in levels if not l["variants"][v]["pass"]), None)
            verdict[v] = {"core_levels_pass": int(sum(l["variants"][v]["pass"] for l in cl)),
                          "core_levels": len(cl),
                          "scenario_pass": bool(cl) and all(l["variants"][v]["pass"] for l in cl),
                          "scenario_pass_annual": bool(cl) and all(l["variants"][v]["pass_annual"] for l in cl),
                          "scenario_pass_mae": bool(cl) and all(l["variants"][v]["pass_mae"] for l in cl),
                          "stress_levels_pass": [l["variants"][v]["pass"] for l in st],
                          "first_failing_level": first_fail,
                          "first_failing_level_annual": next((l["level"] for l in levels
                                                              if not l["variants"][v]["pass_annual"]), None)}
        out["scenarios"][sc] = {"group": spec["group"], "unit": spec["unit"], "levels": levels, "verdict": verdict}
    for sc, spec in des["g11_sweeps"].items():
        rs = [r for r in rows if r["scenario"] == sc]
        out["g11"][sc] = {"unit": spec["unit"], "levels": [
            {"level": r["level"], "seed": r["seed"], "max_abs_dev": r["drift"].get("max_abs_dev"),
             "end_factor": r["drift"].get("end_factor"), "flag": r["drift"].get("flag"),
             "energy_weighted_drift": r["meta"].get("energy_weighted_drift"),
             **{v: {"error_pct": r["variants"][v]["error_pct"],
                    "in_band": lo <= r["variants"][v]["error_pct"] <= hi,
                    "mae_kwh": r["variants"][v]["dt_day_jul_dec"]["mae_kwh"]} for v in variants}}
            for r in sorted(rs, key=lambda r: (r["level"], r["seed"]))]}
        for v in variants:
            ok = [lvl for lvl in out["g11"][sc]["levels"] if lvl[v]["in_band"]]
            bad = [lvl["level"] for lvl in out["g11"][sc]["levels"] if not lvl[v]["in_band"]]
            out["g11"][sc].setdefault("breaking", {})[v] = {
                "in_band_levels": [lvl["level"] for lvl in ok], "out_of_band_levels": bad}
    # drift flag
    grp = {sc: spec["group"][0] for sc, spec in des["scenarios"].items()}
    b_out = [r for r in rows if grp.get(r["scenario"]) == "B"
             and not lo <= r["variants"]["frozen"]["error_pct"] <= hi]
    ac = [r for r in rows if grp.get(r["scenario"]) in ("A", "C")]
    sens = sum(bool(r["drift"].get("flag")) for r in b_out) / len(b_out) if b_out else None
    false = sum(bool(r["drift"].get("flag")) for r in ac) / len(ac) if ac else None
    out["drift_flag"] = {"b_runs_frozen_out_of_band": len(b_out), "flagged": int(sum(bool(r["drift"].get("flag"))
                                                                                    for r in b_out)),
                         "sensitivity": sens, "a_c_runs": len(ac),
                         "a_c_flagged": int(sum(bool(r["drift"].get("flag")) for r in ac)), "false_flag_rate": false,
                         "pass": (sens is not None and sens >= FLAG_SENSITIVITY_MIN
                                  and false is not None and false <= FLAG_FALSE_MAX)}
    # fix verdicts
    def group_pass(v, g, key):
        return all(out["scenarios"][sc]["verdict"][v][key] for sc in out["scenarios"]
                   if grp[sc] == g and out["scenarios"][sc]["verdict"][v]["core_levels"] > 0)
    out["group_pass"] = {v: {g: {"both": group_pass(v, g, "scenario_pass"),
                                 "annual": group_pass(v, g, "scenario_pass_annual"),
                                 "mae": group_pass(v, g, "scenario_pass_mae")} for g in ("A", "B", "C")}
                         for v in variants}

    def verdict(v):
        g = out["group_pass"][v]
        if all(g[x]["both"] for x in ("A", "B", "C")):
            return "pass"
        return "partial" if g["A"]["annual"] and g["C"]["annual"] else "fail"
    out["fix_verdict"] = {"recommended": des["recommended"], "verdict": verdict(des["recommended"]),
                          "primary_gap_rule": des["primary_gap_rule"],
                          "primary_gap_rule_verdict": verdict(des["primary_gap_rule"]),
                          "all_variants": {v: verdict(v) for v in variants}}
    return out


def cmd_summary(args) -> int:
    rows = [json.loads(line) for line in RUNS.read_text(encoding="utf-8").splitlines() if line.strip()]
    des = json.loads(PREREG.read_text(encoding="utf-8"))
    s = summarise(rows, des)
    R.write_json(SUMMARY, s)
    print(json.dumps({"fix_verdict": s["fix_verdict"], "group_pass": s["group_pass"], "drift_flag": s["drift_flag"]},
                     indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("design").set_defaults(fn=cmd_design)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    sub.add_parser("summary").set_defaults(fn=cmd_summary)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    logging.getLogger("src.data_source.config").setLevel(logging.WARNING)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
