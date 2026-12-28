"""F2 development draws (design only; streams ``revision.f2.dev/*``, never used for scoring).

    python scripts/revision_f2_dev.py checks   # baseline reproduction, fast path == engine, drift correction exact
    python scripts/revision_f2_dev.py grid        # pass 1: every scenario, 3 dev seeds, gap-rule windows, linear drift
    python scripts/revision_f2_dev.py candidates  # pass 2: household imputation, coverage rule, drift track
    python scripts/revision_f2_dev.py final       # the frozen pipeline (revision_f2_score.RULES) on dev draws
    python scripts/revision_f2_dev.py imputation-bias   # diagnostic: household imputation on extra offline days
    python scripts/revision_f2_dev.py context     # context numbers quoted in the report (unperturbed year)

Writes ``results/revision/f2/dev/``.  The candidates compared here (local-fill window and minimum days,
household-coverage rule, drift threshold) are fixed in the pre-registration from these runs only (plan G7).
Household scenarios re-run the frozen engine; DT-only scenarios use the exact fast path (tested in
``checks``).  The G11 sweeps are not run here.
"""

from __future__ import annotations

import argparse
import json as _json
import logging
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

DEV = R.OUT / "dev"
WINDOWS = (7, 14, 30, 60)
MIN_DAYS = (3, 7)
DRIFT_TAU_DEV = 5e-4                     # candidate, checked here (see the pre-registration for the reasoning)


def cmd_checks(args) -> int:
    t0 = time.perf_counter()
    inp = R.load_inputs()
    est0 = R.engine(inp, inp["dt15"], inp["hh"])
    a = float(est0["bottom_up"].sum() / 1e3)
    t = R.truth_mwh(inp["truth"])
    fz = __import__("json").loads(R.FROZEN_SUMMARY.read_text(encoding="utf-8"))["balance"]["annual_mwh"]["year"]
    rep = {"baseline": {"bottom_up_mwh": a, "truth_mwh": t, "error_pct": 100 * (a - t) / t,
                        "frozen_summary_bottom_up_mwh": fz["bottom_up_primary"],
                        "equal_to_0_01_mwh": abs(a - fz["bottom_up_primary"]) < 0.01},
           "peak_months": inp["peak_months"]}
    # baseline DT-day MAE: own function vs evaluate.score_dt (jul_dec_test)
    from src.analytics import evaluate as V
    sd = V.score_dt({"x": est0["ntl_dt"][0.0]}, inp["truth"])["jul_dec_test"]["x"]["all_dt_days"]
    mine = R.dt_day_mae(est0["ntl_dt"][0.0], inp["truth"])
    rep["baseline"]["dt_day_jul_dec"] = mine
    rep["baseline"]["score_dt_all_dt_days"] = sd
    rep["baseline"]["mae_equal"] = abs(sd["mae_kwh"] - mine["mae_kwh"]) < 1e-9 and sd["n"] == mine["n"]
    # fast path == engine on one dev draw of each DT-only kind (mask, partial days, drift)
    fp = {}
    for sc, lvl in (("blocks_common", 7), ("intraday", 12), ("ct_batch", [13, 1.0])):
        case = C.build_case("dev", sc, 99, lvl, 0, inp)
        e_real = R.engine(inp, case["dt15"], case["hh"])
        e_fast = R.fast_engine(est0, case["dt15"])
        d = (e_real["ntl_dt"][0.0] - e_fast["ntl_dt"][0.0]).abs().to_numpy().max()
        fp[sc] = {"max_abs_diff_kwh": float(d), "equal": bool(d < 1e-6)}
    rep["fast_path_vs_engine"] = fp
    # drift correction identity: corrected_ntl_dt == engine on dt15 / factor
    case = C.build_case("dev", "ct_batch", 99, [13, 1.0], 1, inp)
    e1 = R.engine(inp, case["dt15"], case["hh"])
    fac = G.drift_correct_factors(e1["ntl_dt"][0.0].index, 0.004)
    corr = G.corrected_ntl_dt(e1["ntl_dt"][0.0], e1["dt_day"], fac)
    day_of = pd.DatetimeIndex(case["dt15"].index).normalize()
    e2 = R.engine(inp, case["dt15"].div(fac.reindex(day_of).to_numpy(), axis=0), case["hh"])
    d = float((corr - e2["ntl_dt"][0.0]).abs().to_numpy().max())
    rep["drift_correction_vs_engine"] = {"max_abs_diff_kwh": d, "equal": d < 1e-6}
    # drift check on the unperturbed data
    nomiss = G.dt_day_missing(inp["dt15"])
    rep["drift_check_unperturbed"] = G.drift_check(est0["head_day"], est0["dt_day"], inp["ltech_day"], nomiss,
                                                   DRIFT_TAU_DEV)
    rep["elapsed_s"] = round(time.perf_counter() - t0, 1)
    R.write_json(DEV / "checks.json", rep)
    print(__import__("json").dumps({k: rep[k] for k in ("baseline", "fast_path_vs_engine",
                                                        "drift_correction_vs_engine", "drift_check_unperturbed")},
                                   indent=1, default=R._json))
    return 0


def _pass1(est: dict, missing: pd.DataFrame, inp: dict, w: int, md: int) -> tuple[dict, dict]:
    """Pass-1 variants (as first run): frozen, sas, lf and both after the straight-line drift correction."""
    t = R.truth_mwh(inp["truth"])
    ntl = est["ntl_dt"][0.0]
    m = missing.reindex(index=ntl.index, columns=ntl.columns).fillna(False)
    drift = G.drift_check(est["head_day"], est["dt_day"].where(~m), inp["ltech_day"], m, DRIFT_TAU_DEV)
    beta = drift["beta_per_year"] or 0.0
    out = {"frozen": {"error_pct": 100.0 * (float(est["bottom_up"].sum()) / 1e3 - t) / t,
                      "mae": R.dt_day_mae(ntl, inp["truth"])["mae_kwh"]}}
    for pre, x in (("", ntl), ("hrc_", G.corrected_ntl_dt(ntl, est["dt_day"], G.drift_correct_factors(ntl.index, beta)))):
        tot, _ = G.skip_and_scale(x, m)
        out[pre + "sas"] = {"error_pct": 100.0 * (tot / 1e3 - t) / t, "mae": R.dt_day_mae(x.where(~m), inp["truth"])["mae_kwh"]}
        lf = G.local_fill_frame(x, m, w, md)
        out[pre + "lf"] = {"error_pct": 100.0 * (float(lf.sum().sum()) / 1e3 - t) / t,
                           "mae": R.dt_day_mae(lf, inp["truth"])["mae_kwh"],
                           "mae_filled": R.dt_day_mae(lf, inp["truth"], only=m)["mae_kwh"]}
    return out, drift


def cmd_grid(args) -> int:
    t0 = time.perf_counter()
    inp = R.load_inputs()
    est0 = R.engine(inp, inp["dt15"], inp["hh"])
    rows = []
    scen = args.only.split(",") if args.only else list(C.SCENARIOS)
    for sc in scen:
        for li, lvl in enumerate(C.SCENARIOS[sc]["levels"]):
            for si in range(C.N_SEEDS["dev"]):
                case = C.build_case("dev", sc, li, lvl, si, inp)
                est = (R.engine(inp, case["dt15"], case["hh"]) if case["hh"] is not inp["hh"]
                       else R.fast_engine(est0, case["dt15"]))
                missing = G.dt_day_missing(case["dt15"])
                rec = {"scenario": sc, "level": lvl, "seed": si, "meta": case["meta"],
                       "missing_dt_days": int(missing.to_numpy().sum()), "rules": {}}
                for w in WINDOWS:
                    for md in MIN_DAYS:
                        rec["rules"][f"w{w}_m{md}"], rec["drift"] = _pass1(est, missing, inp, w, md)
                if sc.startswith("hh_dcu"):
                    cov = G.household_coverage(case["hh"], inp["idx"], inp["dts"], missing.index)
                    zero = (cov == 0) & ~missing
                    ntl = est["ntl_dt"][0.0]
                    tt = inp["truth"]["dt_theft"].reindex(index=ntl.index, columns=ntl.columns)
                    err = (ntl - tt).to_numpy()
                    z = zero.reindex(index=ntl.index, columns=ntl.columns).fillna(False).to_numpy(bool)
                    used = ~missing.reindex(index=ntl.index, columns=ntl.columns).fillna(False).to_numpy(bool)
                    rec["dcu_days"] = {"n_zero_coverage_used": int(z.sum()),
                                       "mae_zero_coverage_used": float(np.abs(err[z]).mean()) if z.any() else None,
                                       "bias_zero_coverage_used": float(err[z].mean()) if z.any() else None,
                                       "mae_other_used": float(np.abs(err[used & ~z]).mean())}
                    # candidate: treat zero-coverage DT-days as missing too
                    rec["dcu_as_missing_w30_m3"] = _pass1(est, missing | zero, inp, 30, 3)[0]
                rows.append(rec)
                logging.info("%s L%d s%d: frozen %.1f sas %.2f lf30 %.2f", sc, li, si,
                             rec["rules"]["w30_m3"]["frozen"]["error_pct"], rec["rules"]["w30_m3"]["sas"]["error_pct"],
                             rec["rules"]["w30_m3"]["lf"]["error_pct"])
    R.write_json(DEV / ("grid.json" if not args.only else f"grid_{args.only.replace(',', '_')}.json"),
                 {"label": "F2 development draws (streams revision.f2.dev/*), design only", "rows": rows,
                  "elapsed_s": round(time.perf_counter() - t0, 1)})
    return 0


def cmd_candidates(args) -> int:
    """Pass 2 (after pass 1 showed a household-gap bias, large DCU-day errors and linear-fit failures on
    gain steps): ratio-of-sums E^_offline with the zero-coverage rule, and the drift track (half-windows 7,
    15, 30 days) against the straight line.  Dev streams only."""
    t0 = time.perf_counter()
    inp = R.load_inputs()
    t = R.truth_mwh(inp["truth"])
    est0 = R.engine(inp, inp["dt15"], inp["hh"])
    pct = lambda kwh: 100.0 * (kwh / 1e3 - t) / t                                    # noqa: E731
    out = {"label": "F2 development pass 2 (streams revision.f2.dev/*), design only", "households": [],
           "drift": [], "track_no_drift": []}

    def ros(est, hh, m):
        e = G.offline_estimate_ratio_of_sums(hh, inp["idx"], est["eoff_rules"]["median"]["household"])
        ntl = G.replace_offline_estimate(est["ntl_dt"][0.0], est["eoff_dt"], e, inp["idx"])
        mm = m.reindex(index=ntl.index, columns=ntl.columns).fillna(False)
        return {"sas": pct(G.skip_and_scale(ntl, mm)[0]), "lf_w14_m3": pct(G.local_fill(ntl, mm, 14, 3)[0]),
                "mae_used": R.dt_day_mae(ntl.where(~mm), inp["truth"])["mae_kwh"]}

    m0 = G.dt_day_missing(inp["dt15"])
    out["baseline"] = {"frozen": pct(float(est0["bottom_up"].sum())), "ratio_of_sums": ros(est0, inp["hh"], m0)}
    for sc, levels in (("hh_episodes", [5.0, 10.0, 20.0]), ("hh_dcu", [2.0, 5.0])):
        for li, lvl in enumerate(levels):
            for si in range(2):
                case = C.build_case("dev", sc, li, lvl, si, inp)
                est = R.engine(inp, case["dt15"], case["hh"])
                miss = G.dt_day_missing(case["dt15"])
                cov = G.household_coverage(case["hh"], inp["idx"], inp["dts"], miss.index)
                m2 = miss | (cov == 0)
                out["households"].append({
                    "scenario": sc, "level": lvl, "seed": si,
                    "frozen_eoff_sas_dt_gaps": pct(G.skip_and_scale(est["ntl_dt"][0.0], miss)[0]),
                    "frozen_eoff_sas_with_zero_coverage_rule": pct(G.skip_and_scale(est["ntl_dt"][0.0], m2)[0]),
                    "ratio_of_sums_with_zero_coverage_rule": ros(est, case["hh"], m2)})
                logging.info("%s %s s%d: %s", sc, lvl, si, out["households"][-1])
    for sc, levels in (("ct_step", [[13, 0.5], [13, 1.0]]), ("ct_batch", [[4, 0.5], [13, 0.5], [13, 1.0]])):
        for li, lvl in enumerate(levels):
            for si in range(3):
                case = C.build_case("dev", sc, li, lvl, si, inp)
                est = R.fast_engine(est0, case["dt15"])
                miss = G.dt_day_missing(case["dt15"])
                ntl = est["ntl_dt"][0.0]
                lin = G.drift_check(est["head_day"], est["dt_day"], inp["ltech_day"], miss, DRIFT_TAU_DEV)
                corr = G.corrected_ntl_dt(ntl, est["dt_day"], G.drift_correct_factors(ntl.index, lin["beta_per_year"]))
                rec = {"scenario": sc, "level": lvl, "seed": si, "meta": case["meta"],
                       "frozen": pct(ntl.sum().sum()), "linear": pct(corr.sum().sum()), "track": {}}
                for hw in (7, 15, 30):
                    tr = G.drift_track(est["head_day"], est["dt_day"], inp["ltech_day"], miss, hw, DRIFT_TAU_DEV)
                    c2 = G.corrected_ntl_dt(ntl, est["dt_day"], tr["factors"])
                    rec["track"][f"hw{hw}"] = {"error_pct": pct(c2.sum().sum()),
                                               "mae": R.dt_day_mae(c2, inp["truth"])["mae_kwh"], "flag": tr["flag"],
                                               "max_abs_dev": tr["max_abs_dev"]}
                out["drift"].append(rec)
                logging.info("%s %s s%d: frozen %.2f linear %.2f track %s", sc, lvl, si, rec["frozen"], rec["linear"],
                             {k: round(v["error_pct"], 2) for k, v in rec["track"].items()})
    for sc, lvl in (("peak_months", 100.0), ("long_blocks", 90), ("common_days", 10.0)):
        case = C.build_case("dev", sc, 0, lvl, 0, inp)
        est = R.fast_engine(est0, case["dt15"])
        tr = G.drift_track(est["head_day"], est["dt_day"], inp["ltech_day"], G.dt_day_missing(case["dt15"]), 7,
                           DRIFT_TAU_DEV)
        out["track_no_drift"].append({"scenario": sc, "level": lvl, "max_abs_dev_hw7": tr["max_abs_dev"],
                                      "flag": tr["flag"]})
    # pass 3: track half-window x anchor under daily noise on balance A (dev streams of the G11 generators)
    import dataclasses
    import revision_f2_score as S
    out["track_noise"] = []
    for hw, an in ((7, 0), (15, 0), (30, 0), (7, 30), (7, 60), (15, 30), (15, 60)):
        rules = dataclasses.replace(S.RULES, drift_half_window=hw, drift_anchor_days=an)
        rec = {"half_window": hw, "anchor_days": an, "runs": {}}
        for sc in ("g11_ratio_noise", "g11_ratio_noise_drift"):
            for li, lvl in enumerate(C.G11_SWEEPS[sc]["levels"]):
                rs = [R.run_case(inp, C.build_case("dev", sc, li, lvl, si, inp), rules, est0=est0, real_engine=False)
                      for si in range(3)]
                rec["runs"][f"{sc}:{lvl}"] = {"f2_error_pct": [r["variants"]["f2"]["error_pct"] for r in rs],
                                              "flags": [r["drift"]["flag"] for r in rs]}
        for sc, lv, off in (("ct_step", [[13, 0.5], [13, 1.0]], 0), ("ct_batch", [[13, 0.5], [13, 1.0]], 4)):
            for li, lvl in enumerate(lv):
                rs = [R.run_case(inp, C.build_case("dev", sc, li + off, lvl, si, inp), rules, est0=est0,
                                 real_engine=False) for si in range(3)]
                rec["runs"][f"{sc}:{lvl}"] = {"f2_error_pct": [r["variants"]["f2"]["error_pct"] for r in rs]}
        out["track_noise"].append(rec)
        logging.info("track hw %d anchor %d: %s", hw, an,
                     {k: [round(x, 2) for x in v["f2_error_pct"]] for k, v in rec["runs"].items()})
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    R.write_json(DEV / "candidates.json", out)
    return 0


def cmd_final(args) -> int:
    """The frozen pipeline (revision_f2_score.RULES) on dev draws of every scenario: a dry run of the
    scoring code before the pre-registration (dev streams; no sealed draw)."""
    import revision_f2_score as S
    t0 = time.perf_counter()
    inp = R.load_inputs()
    est0 = R.engine(inp, inp["dt15"], inp["hh"])
    rows = []
    for sc in C.SCENARIOS:
        for li, lvl in enumerate(C.SCENARIOS[sc]["levels"]):
            for si in range(C.N_SEEDS["dev"]):
                case = C.build_case("dev", sc, li, lvl, si, inp)
                rec = R.run_case(inp, case, S.RULES, est0=est0, real_engine=False)
                rec["seed"] = si
                rows.append(S._slim(rec))
                v = rec["variants"]
                logging.info("%s L%d s%d: frozen %.1f sas %.2f lf %.2f gaps %.2f f2 %.2f (mae %.2f)", sc, li, si,
                             v["frozen"]["error_pct"], v["sas"]["error_pct"], v["lf"]["error_pct"],
                             v["gaps"]["error_pct"], v["f2"]["error_pct"], v["f2"]["dt_day_jul_dec"]["mae_kwh"])
    des = _json.loads(_json.dumps(S.design(), default=R._json))
    R.write_json(DEV / "final_dry_run.json", {"label": "F2 frozen pipeline on development draws (dry run, "
                                                       "streams revision.f2.dev/*)",
                                              "summary": S.summarise(rows, des),
                                              "elapsed_s": round(time.perf_counter() - t0, 1)})
    return 0


def cmd_imputation_bias(args) -> int:
    """Diagnostic of the household imputation on the extra offline days of hh_episodes dev draws: what the
    meters would have read (the unperturbed metered kWh) against the frozen E^_offline (median of daily
    ratios) and the ratio-of-sums estimate.  Dev streams only; no engine call (imputation functions only)."""
    from src.analytics import ntl_engine as N
    t0 = time.perf_counter()
    inp = R.load_inputs()
    hh0 = inp["hh"]
    x0 = hh0.to_numpy(float)
    rows = []
    for li, lvl in enumerate(C.SCENARIOS["hh_episodes"]["levels"]):
        for si in range(2):
            hh1 = C.household_episodes(hh0, lvl, C.stream("dev", "hh_episodes", li, si))
            extra = hh1.isna().to_numpy() & ~hh0.isna().to_numpy()
            med_rule, _ = N.offline_estimate(hh1)
            frozen, _ = N.offline_estimate_neighbour(hh1, inp["idx"])
            ros = G.offline_estimate_ratio_of_sums(hh1, inp["idx"], med_rule)
            would = float(np.where(extra, x0, 0.0).sum() / 1e3)
            fz = float(frozen.to_numpy()[extra].sum() / 1e3)
            rs = float(ros.to_numpy()[extra].sum() / 1e3)
            rows.append({"level_pct": lvl, "seed": si, "extra_household_days": int(extra.sum()),
                         "would_have_metered_mwh": would, "frozen_median_of_ratios_mwh": fz,
                         "ratio_of_sums_mwh": rs, "frozen_bias_pct_of_offline": 100.0 * (fz - would) / would,
                         "ratio_of_sums_bias_pct_of_offline": 100.0 * (rs - would) / would,
                         "frozen_bias_pct_of_theft": 100.0 * (would - fz) / R.truth_mwh(inp["truth"]),
                         "ratio_of_sums_bias_pct_of_theft": 100.0 * (would - rs) / R.truth_mwh(inp["truth"])})
            logging.info("%s", rows[-1])
    R.write_json(DEV / "imputation_bias.json", {
        "label": "F2 development diagnostic (streams revision.f2.dev/hh_episodes/*): imputed vs would-have-metered "
                 "energy on the extra offline household-days; *_bias_pct_of_theft = the shift this causes in the "
                 "annual theft estimate, in % of the h1-h4 truth (positive = estimate too high)",
        "truth_mwh": R.truth_mwh(inp["truth"]), "rows": rows, "elapsed_s": round(time.perf_counter() - t0, 1)})
    return 0


def cmd_context(args) -> int:
    """Context numbers quoted in the report: monthly h1-h4 theft truth and metered DT energy, the unperturbed
    monthly bottom-up estimate, the peak months, and the energies behind the drift threshold."""
    inp = R.load_inputs()
    est0 = R.engine(inp, inp["dt15"], inp["hh"])
    ft = inp["truth"]["feeder_theft"]
    dt_day = est0["dt_day"]
    from src.revision.balance_gaps import year_fraction
    w = year_fraction(dt_day.index)
    out = {"label": "F2 context (unperturbed v2 year; no perturbation)",
           "monthly_theft_truth_mwh": {int(k): float(v) / 1e3 for k, v in ft.groupby(ft.index.month).sum().items()},
           "monthly_bottom_up_mwh": {int(k): float(v) / 1e3 for k, v in
                                     est0["bottom_up"].groupby(est0["bottom_up"].index.month).sum().items()},
           "monthly_dt_energy_mwh": {int(k): float(v) / 1e3 for k, v in
                                     dt_day.sum(axis=1).groupby(dt_day.index.month).sum().items()},
           "peak_months": inp["peak_months"],
           "annual_dt_energy_mwh": float(dt_day.to_numpy().sum() / 1e3),
           "time_weighted_dt_energy_mwh": float((dt_day.sum(axis=1).to_numpy() * w).sum() / 1e3),
           "truth_mwh": R.truth_mwh(inp["truth"]),
           "offline_household_days_v2": int(inp["hh"].isna().to_numpy().sum()),
           "household_days_v2": int(inp["hh"].size)}
    R.write_json(DEV / "context.json", out)
    print(_json.dumps(out, indent=1, default=R._json))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("checks").set_defaults(fn=cmd_checks)
    g = sub.add_parser("grid")
    g.add_argument("--only", default="")
    g.set_defaults(fn=cmd_grid)
    sub.add_parser("candidates").set_defaults(fn=cmd_candidates)
    sub.add_parser("final").set_defaults(fn=cmd_final)
    sub.add_parser("imputation-bias").set_defaults(fn=cmd_imputation_bias)
    sub.add_parser("context").set_defaults(fn=cmd_context)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    logging.getLogger("src.data_source.config").setLevel(logging.WARNING)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
