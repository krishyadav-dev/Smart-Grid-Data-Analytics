"""Paper revision F10 (reviewer comment 2): rated-load (overload) alerting pooled over four simulated years.

Writes only to results/revision/f10/.  Frozen code is imported, never edited.  Commands (worktree root)::

    python scripts/revision_f10.py repro                       # 2024 LSTM recipe re-run vs stored forecasts [GPU, heavy]
    python scripts/revision_f10.py lstm --years 2023 2022 2019 # recipe per F9 year, one after another   [GPU, heavy]
    python scripts/revision_f10.py register                    # preregistration.json (design only, no count)
    python scripts/revision_f10.py score                       # counts and scores, ONCE (after the cp1 tag)
    python scripts/revision_f10.py tables                      # report_tables.md from scored.json
    python scripts/revision_f10.py collect                     # results.json (headline numbers with file + key)
    python scripts/revision_f10.py describe                    # after results, descriptive: forecast peaks on event days
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.analytics import evaluate as V  # noqa: E402
from src.analytics import forecast as F  # noqa: E402
from src.analytics import thermal as T  # noqa: E402
from src.revision import f10_lstm as L  # noqa: E402
from src.revision import f10_overload as O  # noqa: E402

OUT = ROOT / "results" / "revision" / "f10"
PREREG = OUT / "preregistration.json"
REPRO = OUT / "repro_2024.json"
SCORED = OUT / "scored.json"
SCORED_ONCE = OUT / "scored_once.json"
RESULTS = OUT / "results.json"
TABLES = OUT / "report_tables.md"
V2_THERMAL = ROOT / "results" / "layer3_v2" / "thermal"               # frozen, read only
V2_FORECASTS = V2_THERMAL / "forecasts_test.npz"
V2_SUMMARY = V2_THERMAL / "summary.json"
CP1_TAG = "revision-f10-cp1"

# Reproduction tolerance, fixed before the 2024 re-run (committed in the F10 cp0 commit):
REPRO_TOL_RMSE_K = 0.02          # |seed-mean hot-spot RMSE (main, all 96 steps) - frozen 1.430278 K| <= 0.02 K
# and the re-run persistence-minus-LSTM RMSE gain (point) inside the frozen 95 % interval [0.0729, 0.1329] K.
LSTM_KEYS = ["lstm"] + [f"lstm_seed_{s}" for s in F.SEEDS]


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8", newline="\n")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def lstm_npz(year: int) -> Path:
    return OUT / str(year) / "lstm_forecasts.npz"


def rerun_npz_2024() -> Path:
    return OUT / "2024" / "lstm_rerun_forecasts.npz"


# ---------------------------------------------------------------------------------------------
# Reproduction check (2024)
# ---------------------------------------------------------------------------------------------

def k_diff(a: np.ndarray, b: np.ndarray) -> dict:
    d = a - b
    return {"max_abs": float(np.abs(d).max()), "rmse": float(np.sqrt(np.mean(d ** 2))),
            "mean": float(d.mean()), "share_exactly_equal": float((d == 0).mean())}


def repro_verdict(rmse_seed_mean: float, gain: float, frozen_rmse: float, frozen_ci: list) -> dict:
    t1 = abs(rmse_seed_mean - frozen_rmse) <= REPRO_TOL_RMSE_K
    t2 = frozen_ci[0] <= gain <= frozen_ci[1]
    return {"t1_rmse_within_tol": bool(t1), "t2_gain_within_frozen_ci": bool(t2), "passed": bool(t1 and t2),
            "label": "reproduced" if t1 and t2 else "recipe re-run, not reproduced"}


def cmd_repro(args) -> int:
    if REPRO.exists():
        print(f"STOP: {REPRO.name} exists; the reproduction check is run once")
        return 1
    t0 = time.perf_counter()
    m = L.helpers(OUT / "2024")
    inp = m.load_inputs()                                  # exactly the frozen v2 input path
    alt = O.load_year(2024)
    assert np.array_equal(inp["k"], alt["k"]) and np.array_equal(inp["ta"], alt["ta"])
    z = np.load(V2_FORECASTS)
    origins = z["origins"]
    assert np.array_equal(origins, m.origin_days(inp, F.TEST_ORIGINS))
    fc, rec = L.run_recipe(m, inp, origins, 2024)
    (OUT / "2024").mkdir(parents=True, exist_ok=True)
    np.savez_compressed(rerun_npz_2024(), origins=origins, **fc)
    s = _read(V2_SUMMARY)["metrics"]["main"]
    ref = {k: np.load(V2_THERMAL / "reference_main.npz")[k] for k in ("theta_h_end", "theta_h_max", "lol_h",
                                                                       "theta_o", "dh1", "dh2")}
    ref["cross_min"] = {t: np.load(V2_THERMAL / "reference_main.npz")[f"cross_min_{int(t)}"] for t in T.THRESHOLDS_C}
    ref_day = T.day_summary(ref)
    ref_th = T.per_day(ref["theta_h_end"])[origins]
    lol_ref = ref_day["lol_h"][origins]
    th, lol, rm = {}, {}, {}
    models = {"persistence": z["persistence"], "seasonal_naive": z["seasonal_naive"], **fc}
    for name, v in models.items():
        r = m.thermal_from_forecast(v, origins, inp, ref, "main")
        th[name] = r["theta_h_end"]
        n_dt = r["theta_h_end"].shape[-1]
        lol[name] = T.day_summary({"theta_h_max": r["theta_h_max"].reshape(-1, n_dt),
                                   "lol_h": r["lol_h"].reshape(-1, n_dt),
                                   "cross_min": {t: c.reshape(-1, n_dt) for t, c in r["cross_min"].items()}})["lol_h"]
        rm[name] = V.hot_spot_errors(th[name], ref_th, inp["names"])["pooled"]["all_96"]["rmse"]
    boot = V.paired_bootstrap({k: th[k] for k in ("persistence", "seasonal_naive", "lstm")}, ref_th,
                              {k: lol[k] for k in ("persistence", "seasonal_naive", "lstm")}, lol_ref)
    frozen_rmse = {"lstm": s["models"]["lstm"]["hot_spot"]["pooled"]["all_96"]["rmse"],
                   "persistence": s["models"]["persistence"]["hot_spot"]["pooled"]["all_96"]["rmse"],
                   "seasonal_naive": s["models"]["seasonal_naive"]["hot_spot"]["pooled"]["all_96"]["rmse"],
                   **{f"lstm_seed_{x}": s["seeds"][f"lstm_seed_{x}"]["hot_spot"]["pooled"]["all_96"]["rmse"]
                      for x in F.SEEDS}}
    frozen_gain = s["bootstrap"]["rmse_persistence_minus_lstm_k"]
    gain = boot["rmse_persistence_minus_lstm_k"]
    out = {"what": "frozen v2 LSTM recipe re-run on 2024 (cmd_test 'lstm' branch) vs the stored test forecasts "
                   "results/layer3_v2/thermal/forecasts_test.npz (read only); hot-spot RMSE main set, all 96 steps, "
                   "against the frozen reference_main.npz; bootstrap = evaluate.paired_bootstrap (frozen seed)",
           "tolerance": {"rmse_seed_mean_abs_k": REPRO_TOL_RMSE_K,
                         "gain_point_inside_frozen_ci95": frozen_gain["ci95"]},
           "k_difference_rerun_minus_stored": {k: k_diff(fc[k], z[k]) for k in LSTM_KEYS},
           "hot_spot_rmse_k": {k: {"rerun": float(rm[k]), "frozen": float(frozen_rmse[k]),
                                   "diff": float(rm[k] - frozen_rmse[k])} for k in frozen_rmse},
           "gain_persistence_minus_lstm_k": {"rerun": gain, "frozen": frozen_gain},
           "gain_seasonal_naive_minus_lstm_k": {"rerun": boot["rmse_seasonal_naive_minus_lstm_k"],
                                                "frozen": s["bootstrap"]["rmse_seasonal_naive_minus_lstm_k"]},
           "verdict": repro_verdict(rm["lstm"], gain["point"], frozen_rmse["lstm"], frozen_gain["ci95"]),
           "run": rec, "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write(REPRO, out)
    print(json.dumps({"verdict": out["verdict"], "rmse": out["hot_spot_rmse_k"]["lstm"],
                      "gain": gain["point"]}))
    return 0


# ---------------------------------------------------------------------------------------------
# LSTM per F9 year
# ---------------------------------------------------------------------------------------------

def cmd_lstm(args) -> int:
    if not _tag_exists(CP1_TAG):
        print(f"STOP: tag {CP1_TAG} missing; pre-register first")
        return 1
    m = L.helpers(OUT / "unused")
    for year in args.years:
        if year == 2024:
            print("STOP: 2024 uses the stored v2 test forecasts")
            return 1
        if lstm_npz(year).exists():
            print(f"skip {year}: {lstm_npz(year)} exists")
            continue
        inp = O.load_year(year)
        origins = O.origins(inp, year)
        fc, rec = L.run_recipe(m, inp, origins, year)
        lstm_npz(year).parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(lstm_npz(year), origins=origins, **fc)
        rec["input_folder"] = inp["root"]
        rec["origins"] = [str(inp["days"][origins[0]].date()), str(inp["days"][origins[-1]].date())]
        _write(OUT / str(year) / "lstm_run.json", rec)
    return 0


# ---------------------------------------------------------------------------------------------
# Pre-registration and scoring
# ---------------------------------------------------------------------------------------------

def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def _tag_exists(tag: str) -> bool:
    return bool(_git("tag", "--list", tag))


def design() -> dict:
    return {
        "event": "test-origin DT-day of the UNSCALED year data with K_hs = max_p K_p > 1.0 pu at any 15-min step "
                 "(K_p = metered DT current / rated current); first crossing = start of the first such step "
                 "(E2 part 4, decision D3, unchanged)",
        "alert": "forecast K_hs > 1.0 pu at any step of the day (forecast issued 00:00 from data up to D-1 23:45)",
        "detected": "event and alert on the same DT-day; lead time = 00:00 to the reference first crossing (h)",
        "years": list(O.YEARS),
        "year_folders": {str(y): str(O.year_dir(y).relative_to(ROOT).as_posix()) for y in O.YEARS},
        "test_origins": "1 May - 30 Dec of each year (244 days; frozen forecast.TEST_ORIGINS month-days; "
                        "f9_thermal.origins_y); 2024 = the E2 / v2 test origins",
        "forecasters": {
            "persistence": "K_p(D-1), recomputed per year (2024: equals the stored array, asserted)",
            "seasonal_naive": "K_p(D-7), recomputed per year (2024: equals the stored array, asserted)",
            "lstm": "frozen v2 recipe, seed mean of 3 seeds; 2024 = stored v2 test forecasts (as E2), "
                    "F9 years = recipe re-run per year (src/revision/f10_lstm.py)",
            "lstm_seeds": "each seed, descriptive"},
        "gate": f">= {O.EVENT_GATE} event DT-days; below it, counts only (no precision / recall / F1 / bootstrap)",
        "gate_applies_to": "the pooled set (primary) and, separately, each year and the carry-over-free sets",
        "primary_version": "all events",
        "primary_reason": "for the overload target the forecast of step 0 is K_p forecast from data up to D-1 23:45; "
                          "it does not start from the observed 00:00 value (unlike the hot-spot trajectory, which "
                          "starts from the reference thermal state), so an event already above 1.0 pu at 00:00 is "
                          "not detected trivially",
        "carryover": f"event DT-days with the reference first crossing < {O.CARRYOVER_CUT_MIN} min (00:00-00:15) are "
                     "counted separately; carry-over-free version = those DT-days removed from scoring (from TP/FN, "
                     "and their alerts not counted as FP), reported next to the primary",
        "metrics": "per year and pooled: events, detected (TP), forecast-only DT-days (FP), missed (FN), "
                   "precision and recall with Wilson 95 % intervals (evaluate.wilson), F1, lead time "
                   "mean/median/min/max",
        "comparison": {"pairs": [["lstm", "persistence"], ["lstm", "seasonal_naive"]],
                       "method": f"paired cluster bootstrap: origin days (a day carries all 13 DTs) resampled with "
                                 f"replacement within each year, {O.BOOT_N} resamples, seed {O.BOOT_SEED}; "
                                 "difference of F1 (primary) and recall (secondary); 2.5-97.5 percentiles",
                       "reading": "'LSTM shown better than X' only if the lower bound of the F1-difference interval "
                                  "is > 0; 'shown worse' only if the upper bound is < 0; otherwise 'not shown "
                                  "different'. A recall interval excluding 0 is reported as such (secondary) and "
                                  "does not by itself support 'better'. Pooled, all events, only if the gate passes.",
                       "seeds": "per-seed metrics descriptive, no bootstrap"},
        "if_pooled_below_gate": "counts only: events per year and DT, detected / forecast-only per forecaster; "
                                "no precision, recall, F1 or bootstrap",
        "lstm_reproduction": "2024 re-run vs stored forecasts (repro_2024.json); if it fails the pre-stated "
                             "tolerance, every LSTM row of F9 years is labelled 'recipe re-run, not reproduced'",
        "scored": "once (scored_once.json); the scorer refuses a second run",
    }


def cmd_register(args) -> int:
    if PREREG.exists():
        print(f"STOP: {PREREG.name} exists")
        return 1
    rep = _read(REPRO) if REPRO.exists() else None
    d = design()
    d["lstm_reproduction_result"] = None if rep is None else {"verdict": rep["verdict"],
                                                              "file": "results/revision/f10/repro_2024.json"}
    _write(PREREG, d)
    print("written", PREREG)
    return 0


def year_forecasts(year: int, kd: np.ndarray, origins: np.ndarray) -> dict:
    fc = {"persistence": F.persistence(kd, origins), "seasonal_naive": F.seasonal_naive(kd, origins)}
    if year == 2024:
        z = np.load(V2_FORECASTS)
        assert np.array_equal(z["origins"], origins)
        assert np.array_equal(z["persistence"], fc["persistence"])
        assert np.array_equal(z["seasonal_naive"], fc["seasonal_naive"])
        fc.update({k: z[k] for k in LSTM_KEYS})
    else:
        z = np.load(lstm_npz(year))
        assert np.array_equal(z["origins"], origins)
        fc.update({k: z[k] for k in LSTM_KEYS})
    return fc


def score_year(year: int) -> tuple[dict, dict]:
    inp = O.load_year(year)
    origins = O.origins(inp, year)
    kd = F.daily_series(inp["k"])
    keep = np.asarray(inp["days"] != inp["days"][0])
    ref_all = O.rated_first_cross_min(kd)
    ref = ref_all[origins]
    co = O.carryover_mask(ref)
    fcs = year_forecasts(year, kd, origins)
    names = inp["names"]
    kh = T.k_hs(inp["k"])
    rec = {"year": year, "input_folder": inp["root"], "n_origins": int(len(origins)),
           "origins": [str(inp["days"][origins[0]].date()), str(inp["days"][origins[-1]].date())],
           "k_hs_max_pu_year": float(kh[np.repeat(keep, T.STEPS_PER_DAY)].max()),
           "events_test_origins": int((~np.isnan(ref)).sum()),
           "events_test_origins_carryover_first_15min": int(co.sum()),
           "events_test_origins_after_15min": int((~np.isnan(ref) & ~co).sum()),
           "events_year_without_day1": int((~np.isnan(ref_all[keep])).sum()),
           "events_test_origins_per_dt": O.per_dt_counts(ref, names),
           "distinct_event_days": int((~np.isnan(ref)).any(axis=1).sum()),
           "event_list": [{"date": str(inp["days"][origins[i]].date()), "dt": names[j],
                           "first_cross_min": float(ref[i, j]),
                           "k_hs_max_pu": float(T.k_hs(F.to_dt_phase(kd[origins[i]], len(names)))[:, j].max())}
                          for i, j in zip(*np.nonzero(~np.isnan(ref)))],
           "models": {}}
    firsts = {name: O.rated_first_cross_min(v) for name, v in fcs.items()}
    for name, ff in firsts.items():
        rec["models"][name] = {"all_events": O.metrics(ff, ref), "carryover_free": O.metrics(ff, ref, drop=co)}
    arrays = {"ref": ref, "co": co, **{f"fc__{k}": v for k, v in firsts.items()}}
    return rec, arrays


def cmd_score(args) -> int:
    if SCORED_ONCE.exists():
        print("STOP: scored_once.json exists; F10 is scored once")
        return 1
    if not _tag_exists(CP1_TAG):
        print(f"STOP: tag {CP1_TAG} missing")
        return 1
    if _git("diff", CP1_TAG, "--", "results/revision/f10/preregistration.json", "results/revision/f10/preregistration.md",
            "src/revision/f10_overload.py"):
        print("STOP: pre-registration or event code differs from the cp1 tag")
        return 1
    missing = [y for y in O.YEARS if y != 2024 and not lstm_npz(y).exists()]
    if missing:
        print(f"STOP: LSTM forecasts missing for {missing}")
        return 1
    t0 = time.perf_counter()
    _write(SCORED_ONCE, {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "cp1_commit": _git("rev-list", "-n1", CP1_TAG),
                         "head": _git("rev-parse", "HEAD")})
    repro = _read(REPRO)
    years, arrs = {}, {}
    for y in O.YEARS:
        years[str(y)], arrs[y] = score_year(y)
    ref = np.concatenate([arrs[y]["ref"] for y in O.YEARS])
    co = np.concatenate([arrs[y]["co"] for y in O.YEARS])
    strata = np.concatenate([np.full(len(arrs[y]["ref"]), y) for y in O.YEARS])
    models = ["persistence", "seasonal_naive"] + LSTM_KEYS
    pooled = {"events_test_origins": int((~np.isnan(ref)).sum()),
              "events_carryover_first_15min": int(co.sum()),
              "events_after_15min": int((~np.isnan(ref) & ~co).sum()),
              "gate_dt_days": O.EVENT_GATE, "gate_passed": bool((~np.isnan(ref)).sum() >= O.EVENT_GATE),
              "gate_passed_carryover_free": bool((~np.isnan(ref) & ~co).sum() >= O.EVENT_GATE), "models": {}}
    for name in models:
        ff = np.concatenate([arrs[y][f"fc__{name}"] for y in O.YEARS])
        pooled["models"][name] = {"all_events": O.metrics(ff, ref), "carryover_free": O.metrics(ff, ref, drop=co)}
    boots = {}
    for version, drop, gate in (("all_events", None, pooled["gate_passed"]),
                                ("carryover_free", co, pooled["gate_passed_carryover_free"])):
        if not gate:
            boots[version] = "not run: pooled count below the gate (counts only)"
            continue
        dc = {name: O.day_confusion(np.concatenate([arrs[y][f"fc__{name}"] for y in O.YEARS]), ref, drop)
              for name in ("persistence", "seasonal_naive", "lstm")}
        boots[version] = {f"lstm_vs_{b}": O.paired_cluster_bootstrap(dc, "lstm", b, strata)
                          for b in ("persistence", "seasonal_naive")}
    pooled["bootstrap"] = boots
    lstm_label = {"2024": "stored v2 test forecasts (frozen run)"}
    for y in O.YEARS:
        if y != 2024:
            lstm_label[str(y)] = ("recipe re-run (2024 reproduction passed)" if repro["verdict"]["passed"]
                                  else "recipe re-run, not reproduced")
    out = {"design": _read(PREREG), "lstm_label": lstm_label, "lstm_reproduction": repro["verdict"],
           "years": years, "pooled": pooled, "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write(SCORED, out)
    once = _read(SCORED_ONCE)
    once["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _write(SCORED_ONCE, once)
    print(json.dumps({"events": {y: years[y]["events_test_origins"] for y in years},
                      "pooled": pooled["events_test_origins"], "gate": pooled["gate_passed"]}))
    return 0


# ---------------------------------------------------------------------------------------------
# Tables (from scored.json and repro_2024.json)
# ---------------------------------------------------------------------------------------------

def _pr(x: dict | None) -> str:
    if not x or x.get("p") is None:
        return "-"
    return f"{x['k']}/{x['n']} = {x['p']:.3f} [{x['lo']:.3f}, {x['hi']:.3f}]"


def _lead(x) -> str:
    return "-" if not x else f"{x['median']:.2f} ({x['min']:.2f}-{x['max']:.2f})"


def cmd_tables(args) -> int:
    s = _read(SCORED)
    r = _read(REPRO)
    lines = ["# F10 tables (generated by scripts/revision_f10.py tables from scored.json and repro_2024.json)", ""]
    lines += ["## Reproduction check (repro_2024.json)", "",
              "| Series | K max abs diff | K RMSE diff | share equal | hot-spot RMSE re-run (K) | frozen (K) | diff (K) |",
              "|---|---|---|---|---|---|---|"]
    for k in LSTM_KEYS:
        d, h = r["k_difference_rerun_minus_stored"][k], r["hot_spot_rmse_k"][k]
        lines.append(f"| {k} | {d['max_abs']:.4f} | {d['rmse']:.5f} | {d['share_exactly_equal']:.4f} | "
                     f"{h['rerun']:.4f} | {h['frozen']:.4f} | {h['diff']:+.4f} |")
    g = r["gain_persistence_minus_lstm_k"]
    lines += ["", f"Gain persistence - LSTM: re-run {g['rerun']['point']:.4f} [{g['rerun']['ci95'][0]:.4f}, "
              f"{g['rerun']['ci95'][1]:.4f}]; frozen {g['frozen']['point']:.4f} [{g['frozen']['ci95'][0]:.4f}, "
              f"{g['frozen']['ci95'][1]:.4f}]. Verdict: {r['verdict']}", ""]
    fr = _read(V2_SUMMARY)["test_run"]["rounds"]
    lines += ["Best validation MSE per round and seed, re-run vs frozen (`repro_2024.json` `run.rounds.<m>.seeds.<s>` vs "
              "`results/layer3_v2/thermal/summary.json` `test_run.rounds.<m>.seeds.<s>`):", "",
              "| Round | Seed | re-run best val | frozen best val | re-run / frozen best epoch |", "|---|---|---|---|---|"]
    for rnd, v in r["run"]["rounds"].items():
        for sd, x in v["seeds"].items():
            f0 = fr[rnd]["seeds"][sd]
            lines.append(f"| {rnd} | {sd} | {x['best_val_mse']:.7f} | {f0['best_val_mse']:.7f} | "
                         f"{x['best_epoch']} / {f0['best_epoch']} |")
    lines.append("")
    for y in s["years"]:
        if y == "2024":
            continue
        lr = _read(OUT / y / "lstm_run.json")
        lines += [f"LSTM recipe run {y} (`results/revision/f10/{y}/lstm_run.json`): device {lr['device']}, "
                  f"{lr['elapsed_s']} s, diverged seeds {lr['diverged_seeds']}; best epochs "
                  + "; ".join(f"{k}: " + "/".join(str(x['best_epoch']) for x in v['seeds'].values())
                              for k, v in lr["rounds"].items()), ""]
    lines += ["## Events per year (scored.json years.<Y>)", "",
              "| Year | K_hs max (pu) | Events | carry-over (first 15 min) | after 15 min | distinct days | year without day 1 |",
              "|---|---|---|---|---|---|---|"]
    for y, v in s["years"].items():
        lines.append(f"| {y} | {v['k_hs_max_pu_year']:.3f} | {v['events_test_origins']} | "
                     f"{v['events_test_origins_carryover_first_15min']} | {v['events_test_origins_after_15min']} | "
                     f"{v['distinct_event_days']} | {v['events_year_without_day1']} |")
    p = s["pooled"]
    lines.append(f"| pooled | - | {p['events_test_origins']} | {p['events_carryover_first_15min']} | "
                 f"{p['events_after_15min']} | - | - |")
    lines += ["", f"Pooled gate (>= {p['gate_dt_days']}): {p['gate_passed']}; carry-over-free: "
              f"{p['gate_passed_carryover_free']}", "", "## Events per DT", "",
              "| DT | " + " | ".join(s["years"]) + " |", "|---|" + "---|" * len(s["years"])]
    for dt in next(iter(s["years"].values()))["events_test_origins_per_dt"]:
        lines.append(f"| {dt} | " + " | ".join(str(v["events_test_origins_per_dt"][dt]) for v in s["years"].values())
                     + " |")
    for version in ("all_events", "carryover_free"):
        lines += ["", f"## Alerts, pooled, {version} (scored.json pooled.models.<m>.{version})", "",
                  "| Forecaster | Events | TP | FP | FN | Precision [Wilson 95 %] | Recall [Wilson 95 %] | F1 | "
                  "Lead time median (min-max) h |", "|---|---|---|---|---|---|---|---|---|"]
        for mname, mv in p["models"].items():
            x = mv[version]
            f1 = "-" if x.get("f1") is None else f"{x['f1']:.3f}"
            lines.append(f"| {mname} | {x['event_dt_days']} | {x['detected']} | {x['forecast_only_dt_days']} | "
                         f"{x['missed']} | {_pr(x.get('precision'))} | {_pr(x.get('recall'))} | {f1} | "
                         f"{_lead(x['lead_time_h'])} |")
        b = p["bootstrap"][version]
        lines.append("")
        if isinstance(b, str):
            lines.append(f"Bootstrap: {b}")
        else:
            for pair, bb in b.items():
                for k, v in bb.items():
                    if isinstance(v, dict):
                        lines.append(f"- {pair} {k}: {v['point']:+.3f} [{v['ci95'][0]:+.3f}, {v['ci95'][1]:+.3f}] "
                                     f"-> {v['reading']} (finite resamples {v['finite_resamples']})")
    lines += ["", "## Alerts per year (scored.json years.<Y>.models.<m>.<version>)", "",
              "| Year | Forecaster | Version | Events | TP | FP | FN | Precision | Recall | Lead median h |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for y, v in s["years"].items():
        for mname, mv in v["models"].items():
            for version in ("all_events", "carryover_free"):
                x = mv[version]
                lines.append(f"| {y} | {mname} | {version} | {x['event_dt_days']} | {x['detected']} | "
                             f"{x['forecast_only_dt_days']} | {x['missed']} | {_pr(x.get('precision'))} | "
                             f"{_pr(x.get('recall'))} | {_lead(x['lead_time_h'])} |")
    TABLES.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("written", TABLES)
    return 0


DESCRIPTIVE = OUT / "descriptive_after_results.json"


def cmd_describe(args) -> int:
    """After results, descriptive (decided after scored.json was written; not pre-registered): how high the
    forecast K_hs peak is on the event DT-days, and whether the forecast-only alerts of persistence fall on
    the day after an event of the same DT."""
    out = {"label": "after results, descriptive; not a pre-registered result", "years": {}}
    allpk = {m: [] for m in ("persistence", "seasonal_naive", "lstm")}
    for y in O.YEARS:
        inp = O.load_year(y)
        origins = O.origins(inp, y)
        kd = F.daily_series(inp["k"])
        n_dt = len(inp["names"])
        fcs = year_forecasts(y, kd, origins)
        ref_pk = T.k_hs(F.to_dt_phase(kd[origins], n_dt)).max(axis=1)              # [origin, DT]
        ref = O.rated_first_cross_min(kd)[origins]
        ev = ~np.isnan(ref)
        rec = {"event_days": []}
        pk = {m: T.k_hs(F.to_dt_phase(fcs[m], n_dt)).max(axis=1) for m in allpk}
        for i, j in zip(*np.nonzero(ev)):
            rec["event_days"].append({"date": str(inp["days"][origins[i]].date()), "dt": inp["names"][j],
                                      "reference_peak_pu": float(ref_pk[i, j]),
                                      **{f"{m}_forecast_peak_pu": float(pk[m][i, j]) for m in allpk}})
        for m in allpk:
            allpk[m] += [float(x) for x in pk[m][ev]]
        fp = ~np.isnan(O.rated_first_cross_min(fcs["persistence"])) & ~ev
        prev_ev = ~np.isnan(O.rated_first_cross_min(kd)[origins - 1])
        rec["persistence_forecast_only"] = int(fp.sum())
        rec["persistence_forecast_only_day_after_event_same_dt"] = int((fp & prev_ev).sum())
        out["years"][str(y)] = rec
    out["pooled_forecast_peak_on_event_dt_days_pu"] = {
        m: {"median": float(np.median(v)), "min": float(np.min(v)), "max": float(np.max(v)),
            "n_at_least_0_95": int(np.sum(np.asarray(v) >= 0.95)), "n": len(v)} for m, v in allpk.items()}
    _write(DESCRIPTIVE, out)
    print(json.dumps(out["pooled_forecast_peak_on_event_dt_days_pu"]),
          {y: (v["persistence_forecast_only"], v["persistence_forecast_only_day_after_event_same_dt"])
           for y, v in out["years"].items()})
    return 0


def _get(d, path: str):
    for k in path.split("."):
        d = d[k]
    return d


def cmd_collect(args) -> int:
    """results.json: headline numbers, each with its file and key (no new computation)."""
    files = {"scored": SCORED, "repro": REPRO}
    data = {k: _read(v) for k, v in files.items()}
    rows = []

    def add(name, f, key):
        rows.append({"name": name, "value": _get(data[f], key),
                     "file": files[f].relative_to(ROOT).as_posix(), "key": key})

    add("2024 LSTM recipe reproduction passed", "repro", "verdict.passed")
    add("2024 re-run vs stored seed-mean K_p max abs difference", "repro", "k_difference_rerun_minus_stored.lstm.max_abs")
    add("2024 re-run seed-mean hot-spot RMSE (K)", "repro", "hot_spot_rmse_k.lstm.rerun")
    for y in data["scored"]["years"]:
        add(f"{y} event DT-days (test origins)", "scored", f"years.{y}.events_test_origins")
        add(f"{y} carry-over event DT-days", "scored", f"years.{y}.events_test_origins_carryover_first_15min")
        add(f"{y} K_hs max (pu)", "scored", f"years.{y}.k_hs_max_pu_year")
    add("pooled event DT-days", "scored", "pooled.events_test_origins")
    add("pooled carry-over event DT-days", "scored", "pooled.events_carryover_first_15min")
    add("pooled gate passed", "scored", "pooled.gate_passed")
    add("pooled gate passed, carry-over-free", "scored", "pooled.gate_passed_carryover_free")
    for mname in data["scored"]["pooled"]["models"]:
        for version in ("all_events", "carryover_free"):
            x = data["scored"]["pooled"]["models"][mname][version]
            for k in ("detected", "forecast_only_dt_days", "missed"):
                add(f"pooled {mname} {version} {k}", "scored", f"pooled.models.{mname}.{version}.{k}")
            for k in ("precision", "recall", "f1"):
                if k in x:
                    add(f"pooled {mname} {version} {k}", "scored", f"pooled.models.{mname}.{version}.{k}")
    for version, b in data["scored"]["pooled"]["bootstrap"].items():
        if isinstance(b, dict):
            for pair, bb in b.items():
                for k, v in bb.items():
                    if isinstance(v, dict):
                        add(f"pooled {version} {pair} {k}", "scored", f"pooled.bootstrap.{version}.{pair}.{k}")
    _write(RESULTS, {"lstm_label": data["scored"]["lstm_label"], "headline": rows})
    print("written", RESULTS, len(rows), "rows")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("repro").set_defaults(fn=cmd_repro)
    p = sub.add_parser("lstm")
    p.add_argument("--years", type=int, nargs="+", required=True)
    p.set_defaults(fn=cmd_lstm)
    sub.add_parser("register").set_defaults(fn=cmd_register)
    sub.add_parser("score").set_defaults(fn=cmd_score)
    sub.add_parser("tables").set_defaults(fn=cmd_tables)
    sub.add_parser("collect").set_defaults(fn=cmd_collect)
    sub.add_parser("describe").set_defaults(fn=cmd_describe)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
