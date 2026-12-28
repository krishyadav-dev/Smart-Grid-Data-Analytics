"""F2b sealed scoring (paper revision, round 2 of F2): household-gap DT-day error, on a new sealed set.

    python scripts/revision_f2b_score.py design   # write results/revision/f2b/preregistration.json (commit + tag cp1)
    python scripts/revision_f2b_score.py run      # draw the sealed sets (streams revision.f2b.sealed/*, base inj5), score once
    python scripts/revision_f2b_score.py summary  # re-read runs.jsonl and rewrite summary.json

``run`` refuses to start unless tag ``revision-f2b-cp1`` exists and is an ancestor of HEAD, ``preregistration.json``
equals :func:`design` and is committed, and the pre-registration and the F2b / round-1 code files are unchanged since
the tag.  It writes ``scored_once.json`` and ``labels_opened.json`` (with the cp1 commit) before the first sealed draw
and before the injection-5 labels are read, and refuses to run if the marker exists.  Writes results/revision/f2b/ only.

Primary verdict: the round-1 F2 criteria unchanged (copied from ``results/revision/f2/preregistration.json``
``criteria``: same annual band, DT-day MAE band, level / scenario / group / fix-verdict rules, drift-flag criteria) on
the same scenario levels, seeds and G11 runs.  Secondary verdict (justified in ``results/revision/f2b/solution_log.md``
before this pre-registration): the same definitions re-anchored on the sealed base's own unperturbed frozen engine.
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
import subprocess
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f2b_common as C  # noqa: E402
import revision_f2_runner as R1  # noqa: E402
import revision_f2_score as S1  # noqa: E402  (round 1, read only: summarise and the core levels)
from src.revision import f2b_shrink as B  # noqa: E402

OUT = C.OUT
PREREG = OUT / "preregistration.json"
MARKER = OUT / "scored_once.json"
LABELS_MARKER = OUT / "labels_opened.json"
RUNS = OUT / "runs.jsonl"
SUMMARY = OUT / "summary.json"
ROUND1_PREREG = ROOT / "results" / "revision" / "f2" / "preregistration.json"
CP1_TAG = "revision-f2b-cp1"
CODE_FILES = ("scripts/revision_f2b_common.py", "scripts/revision_f2b_score.py", "src/revision/f2b_shrink.py",
              "scripts/revision_f2_common.py", "scripts/revision_f2_runner.py", "scripts/revision_f2_score.py",
              "src/revision/balance_gaps.py", "results/revision/f2/preregistration.json")

# ---------------------------------------------------------------------------------------------- frozen choices
# Fixed on development draws only (results/revision/f2b/dev/candidates.json, final_dry_run.json; base v2).
SHRINK = B.ShrinkRules(half_window=14, tau2=25.0, ratio_half_window=14, min_days=3, v_scale=1.0)
RECOMMENDED = "f2b"
SEALED_BASE = "inj5"
ENGINE_CHECK_SEED = 0
PARAM_SWEEP_SCENARIO = ("hh_episodes", 1)      # hh_episodes 10 % (core level of the round-1 failure), seeds 0-2


def round1_criteria() -> dict:
    return json.loads(ROUND1_PREREG.read_text(encoding="utf-8"))["criteria"]


def jobs(phase: str) -> list[tuple]:
    js = [(sc, li, lvl, si) for sc in C.SCENARIOS for li, lvl in enumerate(C.SCENARIOS[sc]["levels"])
          for si in range(C.N_SEEDS[phase])]
    js += [(sc, li, lvl, si) for sc in C.G11_SWEEPS for li, lvl in enumerate(C.G11_SWEEPS[sc]["levels"])
           for si in range(C.G11_SWEEPS[sc].get("seeds", 1))]
    js += [("g11b_hh_episodes", li, lvl, si) for li, lvl in enumerate(C.G11B_GAP_LEVELS) for si in range(C.G11B_SEEDS)]
    js += [("g11b_spikes", li, lvl, si) for li, lvl in enumerate(C.G11B_SPIKES) for si in range(C.G11B_SEEDS)]
    return js


def param_sweep_for(sc: str, li: int, si: int):
    return C.G11B_PARAM if (sc, li) == PARAM_SWEEP_SCENARIO and si < C.G11B_SEEDS else None


def design() -> dict:
    r1 = json.loads(ROUND1_PREREG.read_text(encoding="utf-8"))
    return {
        "experiment": "F2b: round 2 of F2 (balance with missing and correlated meter data). An extension designed AFTER "
                      "the round-1 (f2) sealed results were seen; the round-1 result stays the result of record for "
                      "f2; round 2 is reported next to it",
        "plan": "results/final/revision/revision_fix_plan.md section 2 F2; round-1 report results/revision/f2/report.md",
        "dataset": "v2",
        "cause_and_solution": "results/revision/f2b/solution_log.md (development evidence results/revision/f2b/dev/)",
        "engine": r1["engine"],
        "round1_layer": "src/revision/balance_gaps.py with the round-1 rules (unchanged)",
        "round1_rules": r1["rules"],
        "f2b_layer": "src/revision/f2b_shrink.py (rules in its module docstring)",
        "f2b_rules": dict(SHRINK.__dict__),
        "f2b_rules_choice_evidence": "results/revision/f2b/dev/candidates.json aggregate_shrink_grid: centred trend "
                                     "chosen over trailing (the trailing trend biases the annual sum, down to -8.4 %); "
                                     "half-window 14 chosen over 21 and 30 (their dev MAE gain at hh_episodes 10 % is at "
                                     "most 0.07 kWh while latency and the attenuation window double) and over 3 and 7 "
                                     "(worse at every household-gap level); tau2 25 in the flat region 9-36 (lowest "
                                     "unperturbed MAE); solution_log.md section 3; results/revision/f2b/dev/"
                                     "final_dry_run.json",
        "variants": C.VARIANT_DOC, "recommended": RECOMMENDED, "primary_gap_rule": "sas",
        "comparisons": "frozen engine, E5 skip-and-scale (sas) and the round-1 pipeline (f2) are scored on every sealed "
                       "run beside f2b",
        "sealed_base": {
            "name": SEALED_BASE, "household_table": "results/year_2024_v2_inj5/household_daily.parquet",
            "labels": "results/year_2024_v2_inj5/sealed/ (households.parquet, household_daily_labels.parquet), read "
                      "only by 'run' after labels_opened.json is written",
            "what_is_new": "the theft draw (thieves, attack families N1-N6, onsets) and the thieves' metered readings "
                           "(F3 injection 5; F2 never used it). The household consumption of non-thieves, the offline "
                           "mask, the DT and head meters and L^_tech are those of the v2 year (theft does not change "
                           "the network). Engine-side check without labels: results/revision/f2b/dev/inj5_check.json",
            "truth": "evaluate.theft_truth definition with the energy-reducing families (h1-h4, N1-N5; "
                     "revision_f2b_common.theft_truth)"},
        "scenarios": C.SCENARIOS, "dt_gap_share_pct": C.DT_GAP_SHARE_PCT, "g11_sweeps": C.G11_SWEEPS,
        "core_levels": S1.CORE_LEVELS,
        "g11b": {"g11b_hh_episodes": {"levels": C.G11B_GAP_LEVELS, "seeds": C.G11B_SEEDS,
                                      "unit": "% extra household-days offline (V-b episodes) + 5 % independent DT-days "
                                              "(beyond the round-1 levels; breaking point of the gap level)"},
                 "g11b_spikes": {"levels": C.G11B_SPIKES, "seeds": C.G11B_SEEDS,
                                 "share_pct": C.G11B_SPIKE_SHARE_PCT, "gap_pct": C.G11B_SPIKE_GAP_PCT,
                                 "unit": "kWh one-day theft bursts on 2 % of DT-days (online households of the DT "
                                         "under-report together), with 10 % extra offline household-days + 5 % DT-days "
                                         "(breaks the smooth-trend assumption)"},
                 "param_sweeps": {"scenario": "hh_episodes level index 1 (10 %), sealed seeds 0-2 (same draws)",
                                  "values": C.G11B_PARAM, "design": dict(SHRINK.__dict__)}},
        "seeds": {"sealed_per_level": C.N_SEEDS["sealed"],
                  "streams": "src.data_source.config.rng('revision.f2b.sealed/<scenario>/L<level index>/s<seed>')"},
        "peak_months_rule": r1["peak_months_rule"],
        "engine_calls": "household scenarios: the frozen engine is re-run on every draw; DT-only scenarios: the exact "
                        "fast path (revision_f2_runner.fast_engine) on every draw and, on seed 0 of every DT-only level "
                        "and every G11 run, the real engine as well, which must agree to 1e-6 kWh per DT-day or the run "
                        "stops",
        "criteria": {
            "primary": {"rule": "round-1 F2 criteria unchanged (results/revision/f2/preregistration.json 'criteria'), "
                                "applied to the new sealed set; recommended variant f2b; the round-1 fix-verdict rule",
                        **round1_criteria()},
            "secondary": {
                "rule": "the same definitions re-anchored on the sealed base: annual band = frozen engine's unperturbed "
                        "annual error on the sealed base +/- the round-1 half-width (pp); DT-day MAE band = round-1 "
                        "factor x the frozen engine's unperturbed Jul-Dec DT-day MAE on the sealed base. Level, scenario, "
                        "group and fix-verdict rules and the drift-flag criteria as round 1",
                "half_width_pp": round1_criteria()["annual_error_band"]["half_width_pp"],
                "mae_factor": round1_criteria()["dt_day_mae_band"]["factor"],
                "justification": "results/revision/f2b/solution_log.md section 5 (round 1 anchored both bands on the "
                                 "unperturbed frozen engine of the base it scored; on a new theft draw the same "
                                 "definition gives that base's own anchors). Looser or tighter than round 1 is known only "
                                 "after scoring and is stated in the first lines of the report",
                "anchors": "computed in 'run' from the unperturbed sealed base (sealed_base_unperturbed in summary.json)"},
            "by_construction_note": "if the frozen engine's unperturbed annual error on the sealed base lies outside the "
                                    "round-1 band, or its unperturbed MAE above the round-1 MAE band, the primary "
                                    "criterion cannot be passed by any gap rule on that base; this is reported as such",
            "g11b": "no verdict: the breaking point (smallest level / value out of the primary band, or MAE above the "
                    "primary MAE band) is reported",
        },
        "sources": "results/revision/f2/references.md (round 1); results/revision/f2b/references.md",
    }


def _to_json(obj):
    return json.loads(json.dumps(obj, default=R1._json))


def _git(*a) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)


def check_preregistered() -> str:
    if _git("rev-parse", "-q", "--verify", f"refs/tags/{CP1_TAG}").returncode != 0:
        raise SystemExit(f"tag {CP1_TAG} missing")
    if _git("merge-base", "--is-ancestor", CP1_TAG, "HEAD").returncode != 0:
        raise SystemExit(f"{CP1_TAG} is not an ancestor of HEAD")
    if not PREREG.exists() or json.loads(PREREG.read_text(encoding="utf-8")) != _to_json(design()):
        raise SystemExit("preregistration.json missing or differs from design()")
    rel = PREREG.relative_to(ROOT).as_posix()
    for f in (rel, *CODE_FILES):
        if _git("ls-files", "--error-unmatch", f).returncode != 0:
            raise SystemExit(f"{f} is not committed")
        if _git("diff", "--quiet", CP1_TAG, "--", f).returncode != 0 or _git("diff", "--quiet", "HEAD", "--", f).returncode != 0:
            raise SystemExit(f"{f} differs from {CP1_TAG} or has uncommitted changes")
    return _git("rev-parse", f"{CP1_TAG}^{{commit}}").stdout.strip()


def cmd_design(args) -> int:
    R1.write_json(PREREG, design())
    print(f"wrote {PREREG.relative_to(ROOT)}")
    return 0


def slim(rec: dict) -> dict:
    rec = {k: v for k, v in rec.items() if not k.startswith("_")}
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
    if MARKER.exists() or LABELS_MARKER.exists():
        raise SystemExit("the sealed sets were already drawn and scored once (marker exists)")
    stamp = {"opened_at": pd.Timestamp.now(tz="UTC").isoformat(), "preregistration_commit": commit,
             "head": _git("rev-parse", "HEAD").stdout.strip(), "streams": "revision.f2b.sealed/*",
             "sealed_base": SEALED_BASE}
    R1.write_json(MARKER, {**stamp, "note": "written before the first sealed draw; the sealed sets are drawn and "
                                             "scored once"})
    R1.write_json(LABELS_MARKER, {**stamp, "labels": "results/year_2024_v2_inj5/sealed/households.parquet, "
                                                     "household_daily_labels.parquet",
                                  "note": "written before the injection-5 labels are read by F2b (F3 opened them for "
                                          "its own scoring; F2 never used them)"})
    t0 = time.perf_counter()
    inp = C.load_inputs(SEALED_BASE, with_truth=True)
    est0 = R1.engine(inp, inp["dt15"], inp["hh"])
    base_case = {"dt15": inp["dt15"], "hh": inp["hh"], "meta": {}, "scenario": "unperturbed", "level": None}
    base = slim(C.run_case(inp, base_case, SHRINK, est0=est0, real_engine=True))
    R1.write_json(OUT / "sealed_base_unperturbed.json", base)
    RUNS.unlink(missing_ok=True)
    n = 0
    with RUNS.open("w", encoding="utf-8") as fh:
        for sc, li, lvl, si in jobs("sealed"):
            case = C.build_case("sealed", sc, li, lvl, si, inp)
            hh_changed = case["hh"] is not inp["hh"]
            rec = C.run_case(inp, case, SHRINK, est0=est0, real_engine=hh_changed,
                             param_sweep=param_sweep_for(sc, li, si))
            rec["seed"] = si
            rec["engine"] = "real" if hh_changed else "fast_path"
            if not hh_changed and (si == ENGINE_CHECK_SEED or sc in C.G11_SWEEPS):
                e_real = R1.engine(inp, case["dt15"], case["hh"])
                e_fast = R1.fast_engine(est0, case["dt15"])
                d = float((e_real["ntl_dt"][0.0] - e_fast["ntl_dt"][0.0]).abs().to_numpy().max())
                rec["engine_check_max_abs_diff_kwh"] = d
                if not d < 1e-6:
                    raise SystemExit(f"fast path differs from the engine on {sc} L{li} s{si}: {d}")
            fh.write(json.dumps(slim(rec), default=R1._json) + "\n")
            fh.flush()
            n += 1
            v = rec["variants"]
            logging.info("%s L%d s%d: frozen %.2f sas %.2f f2 %.2f/%.2f f2b %.2f/%.2f", sc, li, si,
                         v["frozen"]["error_pct"], v["sas"]["error_pct"], v["f2"]["error_pct"],
                         v["f2"]["dt_day_jul_dec"]["mae_kwh"], v["f2b"]["error_pct"], v["f2b"]["dt_day_jul_dec"]["mae_kwh"])
    logging.info("%d runs in %.0f s", n, time.perf_counter() - t0)
    cmd_summary(args)
    return 0


# ---------------------------------------------------------------------------------------------- summary

def design_for_summary(criteria: dict | None = None) -> dict:
    """The dict round-1 ``summarise`` reads: round-1 criteria (or ``criteria``), F2b variants, recommended f2b."""
    d = design()
    crit = copy.deepcopy(criteria if criteria is not None else round1_criteria())
    return {"criteria": crit, "variants": d["variants"], "scenarios": d["scenarios"], "core_levels": d["core_levels"],
            "g11_sweeps": d["g11_sweeps"], "recommended": RECOMMENDED, "primary_gap_rule": "sas"}


def secondary_criteria(unperturbed: dict) -> dict:
    r1 = round1_criteria()
    e0 = unperturbed["variants"]["frozen"]["error_pct"]
    m0 = unperturbed["variants"]["frozen"]["dt_day_jul_dec"]["mae_kwh"]
    h = r1["annual_error_band"]["half_width_pp"]
    f = r1["dt_day_mae_band"]["factor"]
    crit = copy.deepcopy(r1)
    crit["annual_error_band"] = {"source": "sealed base unperturbed frozen engine (summary.json sealed_base_unperturbed)",
                                 "unperturbed_error_pct": e0, "half_width_pp": h, "lo_pct": e0 - h, "hi_pct": e0 + h}
    crit["dt_day_mae_band"] = {"source": "sealed base unperturbed frozen engine Jul-Dec DT-day MAE",
                               "unperturbed_mae_kwh": m0, "factor": f, "max_kwh": f * m0}
    return crit


def g11b_summary(rows: list[dict], crit: dict) -> dict:
    lo, hi = crit["annual_error_band"]["lo_pct"], crit["annual_error_band"]["hi_pct"]
    mmax = crit["dt_day_mae_band"]["max_kwh"]
    out = {}
    for sc in ("g11b_hh_episodes", "g11b_spikes"):
        rs = [r for r in rows if r["scenario"] == sc]
        levels = []
        for lvl in sorted({r["level"] for r in rs}):
            rl = [r for r in rs if r["level"] == lvl]
            cell = {"level": lvl, "seeds": len(rl)}
            for v in ("frozen", "sas", "f2", "f2b"):
                e = [r["variants"][v]["error_pct"] for r in rl]
                m = [r["variants"][v]["dt_day_jul_dec"]["mae_kwh"] for r in rl]
                cell[v] = {"error_pct_per_seed": e, "mae_kwh_per_seed": m,
                           "in_band_all": all(lo <= x <= hi for x in e), "mae_ok_all": all(x <= mmax for x in m)}
            if sc == "g11b_spikes":
                cell["spike_day_mae_kwh"] = {v: [r["spike_days"][v]["mae_kwh"] for r in rl] for v in ("f2", "f2b")}
            cell["f2b_w_mean_jul_dec"] = [r["f2b_info"]["w_mean_jul_dec"] for r in rl]
            levels.append(cell)
        brk = {v: next((c["level"] for c in levels if not (c[v]["in_band_all"] and c[v]["mae_ok_all"])), None)
               for v in ("f2", "f2b")}
        out[sc] = {"levels": levels, "first_level_failing_band_or_mae": brk}
    ps = [r for r in rows if "param_sweep" in r]
    sweeps = {}
    for name in C.G11B_PARAM:
        vals = []
        for val in C.G11B_PARAM[name]:
            e = [x["error_pct"] for r in ps for x in r["param_sweep"][name] if x["value"] == val]
            m = [x["mae_kwh"] for r in ps for x in r["param_sweep"][name] if x["value"] == val]
            vals.append({"value": val, "error_pct_per_seed": e, "mae_kwh_per_seed": m,
                         "in_band_all": all(lo <= x <= hi for x in e), "mae_ok_all": all(x <= mmax for x in m)})
        sweeps[name] = {"design_value": getattr(SHRINK, name), "values": vals}
    out["param_sweeps"] = {"runs": len(ps), "scenario": "hh_episodes 10 %, seeds 0-2", "sweeps": sweeps}
    return out


def summarise_all(rows: list[dict], des: dict, unperturbed: dict | None) -> dict:
    prim = S1.summarise(rows, des)
    prim["label"] = "F2b primary verdict: round-1 F2 criteria unchanged"
    out = {"primary": prim, "g11b_primary_band": g11b_summary(rows, des["criteria"])}
    if unperturbed is not None:
        sc = secondary_criteria(unperturbed)
        sec = S1.summarise(rows, design_for_summary(sc))
        sec["label"] = "F2b secondary verdict: round-1 definitions re-anchored on the sealed base"
        out["secondary"] = sec
        out["secondary_criteria"] = {"annual_error_band": sc["annual_error_band"], "dt_day_mae_band": sc["dt_day_mae_band"]}
        out["sealed_base_unperturbed"] = {v: {"error_pct": unperturbed["variants"][v]["error_pct"],
                                              "mae_kwh": unperturbed["variants"][v]["dt_day_jul_dec"]["mae_kwh"]}
                                          for v in C.VARIANTS}
        out["sealed_base_unperturbed"]["truth_mwh"] = unperturbed["truth_mwh"]
        r1 = des["criteria"]
        out["by_construction"] = {
            "frozen_unperturbed_error_in_primary_band": r1["annual_error_band"]["lo_pct"]
            <= unperturbed["variants"]["frozen"]["error_pct"] <= r1["annual_error_band"]["hi_pct"],
            "frozen_unperturbed_mae_within_primary_mae_band":
                unperturbed["variants"]["frozen"]["dt_day_jul_dec"]["mae_kwh"] <= r1["dt_day_mae_band"]["max_kwh"]}
    checks = [r["engine_check_max_abs_diff_kwh"] for r in rows if "engine_check_max_abs_diff_kwh" in r]
    out["engine_check"] = {"runs_checked": len(checks), "max_abs_diff_kwh": max(checks) if checks else None,
                           "runs_real_engine": sum(r.get("engine") == "real" for r in rows), "runs": len(rows)}
    return out


def cmd_summary(args) -> int:
    rows = [json.loads(line) for line in RUNS.read_text(encoding="utf-8").splitlines() if line.strip()]
    unp = json.loads((OUT / "sealed_base_unperturbed.json").read_text(encoding="utf-8"))
    s = summarise_all(rows, design_for_summary(), unp)
    R1.write_json(SUMMARY, s)
    print(json.dumps({"primary": s["primary"]["fix_verdict"], "secondary": s.get("secondary", {}).get("fix_verdict"),
                      "by_construction": s.get("by_construction")}, indent=1))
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
    warnings.simplefilter("ignore", RuntimeWarning)
    logging.getLogger("src.data_source.config").setLevel(logging.WARNING)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
