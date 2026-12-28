"""Paper revision F5 (reviewer comment 2; shortcomings S6, S7): thermal events with more weather years.

Plan: results/final/revision/revision_fix_plan.md section F5 (defaults D7, D8 approved).  Builds on E2
(results/revision/e2/report.md): at the E2 alert scale f = 1.387 the v2 2024 load with the 2024 weather
gives only 8 main-set 98 degC event DT-days on the 244 test origins (gate >= 20 failed), and events
already under way at 00:00 are detected trivially.

F5 runs the FROZEN thermal model (src/analytics/thermal.py, config/layer3_thermal_params_v2.yaml through
the E2 helpers) on the v2 2024 load scaled by f = 1.387 (inp['k'] = inp['k'] * f, as E2) with the ERA5
2 m temperature of each weather year 2015-2023 (scripts/revision_f5_era5_years.py, same grid point and
processing as the frozen 2024 file, aligned to the 2024 calendar).  Caveat: the 2024 load combined with
another year's temperature breaks the load-weather link; this is a weather-sensitivity test, not a
load forecast.

Commands (from the worktree root)::

    python scripts/revision_f5_thermal_years.py register   # preregistration.json (no weather-year run)
    python scripts/revision_f5_thermal_years.py run        # [heavy queue] counts, gate, then scoring once
    python scripts/revision_f5_thermal_years.py collect    # results.json (headline numbers, file + key)

Writes only to results/revision/f5/.  Frozen engine files are not edited.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.analytics import evaluate as V  # noqa: E402
from src.analytics import forecast as F  # noqa: E402
from src.analytics import thermal as T  # noqa: E402

OUT = ROOT / "results" / "revision" / "f5"
PREREG = OUT / "preregistration.json"
OPENED = OUT / "labels_opened.json"
SCORED = OUT / "scored_once.json"
COUNTS = OUT / "part1_counts.json"
SWEEP = OUT / "part1_f_sweep.json"
SCORES = OUT / "part2_scores.json"
RESULTS = OUT / "results.json"
DAYCROSS = OUT / "daycross_{year}.npz"           # first-crossing arrays per year (git-ignored)
E2_DIR = ROOT / "results" / "revision" / "e2"
E2_COUNT = E2_DIR / "part3_events.json"           # committed E2 result: 8 (main) and 85 (table_e1) in 2024
V2_FORECASTS = ROOT / "results" / "layer3_v2" / "thermal" / "forecasts_test.npz"   # frozen, read only

# ---------------------------------------------------------------------------------------------
# Pre-registered design
# ---------------------------------------------------------------------------------------------

WEATHER_YEARS = tuple(range(2015, 2024))          # the fresh (never simulated) weather years: the sealed set
REPRO_YEAR = 2024                                 # E2's year, re-run as a pipeline check (already seen)
ALERT_SCALE_F = 1.387                             # E2 part3_events.json alert_scale_f (largest within 1.5 pu)
EVENT_GATE = 20                                   # pooled-count gate (plan F5; E2 gate)
CARRYOVER_CUT_MIN = 15.0                          # carry-over fix: events must start >= 15 min after 00:00
CUT_SWEEP_MIN = (15.0, 60.0, 120.0, 240.0, 480.0) # G11: how the scores move as the cut grows [our choice]
F_SWEEP = (1.20, 1.25, 1.28, 1.30, 1.31, 1.32, 1.33, 1.34, 1.35, 1.36, 1.37, 1.38, 1.387)  # G11 [our choice]
PRIMARY_SET, PRIMARY_THR = "main", 98.0
MODELS_PRIMARY = ("persistence", "seasonal_naive", "lstm")
MODELS_ALL = MODELS_PRIMARY + tuple(f"lstm_seed_{s}" for s in F.SEEDS) + ("lstm_no_temp",)
PAIRS = (("lstm", "persistence"), ("lstm", "seasonal_naive"))
BOOT_N = 10_000
BOOT_STREAM = "f5-thermal-years-cluster-bootstrap"   # new named stream, never used before


def stream_seed(name: str) -> int:
    """64-bit seed of a named random stream (sha256 of the name)."""
    return int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big")


# ---------------------------------------------------------------------------------------------
# E2 helpers (reused unchanged) and the frozen Stage 5.3 helper module, outputs moved to OUT
# ---------------------------------------------------------------------------------------------

def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def e2_module():
    return _load("revision_e2_thermal_f5", ROOT / "scripts" / "revision_e2_thermal.py")


def era5_years_module():
    return _load("revision_f5_era5_years_f5", ROOT / "scripts" / "revision_f5_era5_years.py")


def helpers(e2):
    m = e2.thermal_helpers()                     # set_dataset("v2"), asserts _v2 inputs
    m.OUT = OUT
    m.SUMMARY = OUT / "helpers_summary_unused.json"
    m.FORECASTS_TEST = OUT / "helpers_forecasts_unused.npz"
    return m


def year_ambient(year: int, idx: pd.DatetimeIndex) -> np.ndarray:
    """Ambient [T] on the 2024 15-min IST steps for weather year ``year`` (2024: the frozen file)."""
    if year == REPRO_YEAR:
        return T.read_ambient().to_numpy(float)
    ey = era5_years_module()
    df = pd.read_parquet(ey.year_parquet(year))
    if len(df) != T.STEPS_2024 or df.t2m_c.isna().any():
        raise SystemExit(f"STOP: weather year {year}: {len(df)} rows, {int(df.t2m_c.isna().sum())} NaN")
    if not pd.DatetimeIndex(df.timestamp).equals(pd.DatetimeIndex(idx)):
        raise SystemExit(f"STOP: weather year {year}: timestamps differ from the meter frame")
    return df.t2m_c.to_numpy(float)


def year_inputs(inp: dict, ta: np.ndarray, f: float) -> dict:
    out = dict(inp)
    out["k"] = inp["k"] * f
    out["ta"] = np.asarray(ta, float)
    return out


# ---------------------------------------------------------------------------------------------
# Scoring helpers (pure functions, unit-tested)
# ---------------------------------------------------------------------------------------------

def carryover_free(fc_first: np.ndarray, ref_first: np.ndarray, cut: float = CARRYOVER_CUT_MIN):
    """Drop every DT-day whose reference is above the threshold before ``cut`` minutes after the
    origin (00:00): those events are already under way when the forecast is issued.  The DT-day is
    removed from scoring entirely (neither event nor alert).  Returns (fc, ref, n_removed)."""
    early = ~np.isnan(ref_first) & (ref_first < cut)
    fc, ref = fc_first.copy(), ref_first.copy()
    fc[early] = np.nan
    ref[early] = np.nan
    return fc, ref, int(early.sum())


def counts(fc_first: np.ndarray, ref_first: np.ndarray) -> tuple[int, int, int]:
    """(tp, fp, events) on DT-day arrays (NaN = no crossing)."""
    ev, pr = ~np.isnan(ref_first), ~np.isnan(fc_first)
    return int((ev & pr).sum()), int((pr & ~ev).sum()), int(ev.sum())


def prf(tp: int, fp: int, ev: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / ev if ev else float("nan")
    f1 = 2 * tp / (2 * tp + fp + (ev - tp)) if (2 * tp + fp + ev - tp) else float("nan")
    return p, r, f1


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value (binomial, p = 0.5, on the b + c discordant pairs)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2.0 ** n
    return min(1.0, 2.0 * tail)


def cluster_bootstrap(fcs: dict, ref: np.ndarray, cluster: np.ndarray, pairs, n: int = BOOT_N,
                      seed: int | None = None) -> dict:
    """Cluster bootstrap over ``cluster`` labels (one label per row of the [row, DT] arrays; a
    cluster carries all its rows and DTs).  Per model: 95 % percentile CI of precision, recall, F1;
    per pair (a, b): CI of a - b for each.  NaN replicates (no alert / no event) are dropped."""
    seed = stream_seed(BOOT_STREAM) if seed is None else seed
    labels, inv = np.unique(cluster, return_inverse=True)
    g = len(labels)
    ev = ~np.isnan(ref)
    per = {}
    for name, fc in fcs.items():
        pr = ~np.isnan(fc)
        tp = np.bincount(inv, weights=(ev & pr).sum(axis=1), minlength=g)
        fp = np.bincount(inv, weights=(pr & ~ev).sum(axis=1), minlength=g)
        per[name] = (tp, fp)
    evc = np.bincount(inv, weights=ev.sum(axis=1), minlength=g)
    rng = np.random.default_rng(seed)
    w = np.zeros((n, g))
    for i in range(n):
        w[i] = np.bincount(rng.integers(0, g, g), minlength=g)
    E = w @ evc
    stats = {}
    for name, (tp, fp) in per.items():
        TP, FP = w @ tp, w @ fp
        with np.errstate(invalid="ignore", divide="ignore"):
            stats[name] = {"precision": TP / (TP + FP), "recall": TP / E, "f1": 2 * TP / (TP + FP + E)}

    def ci(x):
        x = x[np.isfinite(x)]
        return {"lo": float(np.percentile(x, 2.5)), "hi": float(np.percentile(x, 97.5)), "n_finite": int(len(x))} \
            if len(x) else None
    out = {"n_resamples": n, "clusters": int(g), "stream": BOOT_STREAM, "seed": int(seed),
           "models": {m: {k: ci(v) for k, v in s.items()} for m, s in stats.items()}, "pairs": {}}
    for a, b in pairs:
        out["pairs"][f"{a}_minus_{b}"] = {k: ci(stats[a][k] - stats[b][k]) for k in ("precision", "recall", "f1")}
    return out


def score_block(fcs: dict, ref: np.ndarray, cluster: np.ndarray, gate: int = EVENT_GATE,
                pairs=PAIRS, boot: bool = True) -> dict:
    """evaluate.event_metrics per model (precision / recall with Wilson 95 % only if events >= gate),
    McNemar on events for each pair, and the cluster bootstrap (if events >= gate)."""
    ev = int((~np.isnan(ref)).sum())
    out = {"event_dt_days": ev, "models": {}}
    for name, fc in fcs.items():
        r = V.event_metrics(fc, ref)
        if ev < gate:
            r.pop("precision", None)
            r.pop("recall", None)
            r["precision_recall"] = f"not reported: fewer than {gate} event DT-days (F5 gate)"
        else:
            r["f1"] = prf(*counts(fc, ref))[2]
        out["models"][name] = r
    evm = ~np.isnan(ref)
    out["mcnemar_events"] = {}
    for a, b in pairs:
        if a in fcs and b in fcs:
            da, db = evm & ~np.isnan(fcs[a]), evm & ~np.isnan(fcs[b])
            bb, cc = int((da & ~db).sum()), int((db & ~da).sum())
            out["mcnemar_events"][f"{a}_vs_{b}"] = {"only_a": bb, "only_b": cc, "p_two_sided": mcnemar_exact(bb, cc)}
    if boot and ev >= gate:
        out["cluster_bootstrap"] = cluster_bootstrap(fcs, ref, cluster, [p for p in pairs if p[0] in fcs and p[1] in fcs])
    return out


def better_claim(block: dict, a: str = "lstm", b: str = "persistence") -> dict:
    """Pre-registered claim rule: a is 'shown better' than b only if the cluster-bootstrap 95 % CI of
    F1(a) - F1(b) lies entirely above 0."""
    cb = block.get("cluster_bootstrap")
    if not cb:
        return {"claim": "not tested (fewer than gate events)"}
    c = cb["pairs"][f"{a}_minus_{b}"]["f1"]
    return {"f1_diff_ci": c, "shown_better": bool(c is not None and c["lo"] > 0),
            "shown_worse": bool(c is not None and c["hi"] < 0)}


# ---------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------

def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8", newline="\n")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _git(*a: str) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prereg_commit() -> str:
    """The commit holding the current preregistration.json; STOP if it is not committed unchanged."""
    rel = str(PREREG.relative_to(ROOT)).replace("\\", "/")
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", rel], cwd=ROOT).returncode != 0 or \
            not _git("ls-files", rel):
        raise SystemExit("STOP: preregistration.json is not committed unchanged (G8)")
    for p in ("scripts/revision_f5_thermal_years.py", "scripts/revision_f5_era5_years.py"):
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", p], cwd=ROOT).returncode != 0:
            raise SystemExit(f"STOP: {p} differs from the committed version (G8)")
    return _git("log", "-1", "--format=%H", "--", rel)


def cmd_register(args) -> int:
    if PREREG.exists() and not args.force:
        print("STOP: preregistration.json exists (frozen)")
        return 1
    e2 = e2_module()
    m = helpers(e2)
    e2.check_ambient_file()
    inp = e2.load_inputs(m)
    kp, tr = e2.k_max(inp), e2.true_loading_max()
    f_e2 = _read(E2_COUNT)["alert_scale_f"]
    assert f_e2 == ALERT_SCALE_F == e2.alert_scale(kp, tr), (f_e2, e2.alert_scale(kp, tr))
    d = {
        "package": "F5, reviewer comment 2, shortcomings S6 and S7 (results/final/revision/revision_fix_plan.md)",
        "registered": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status_of_data": "written before any thermal run with a weather year other than 2024, before any "
                          "conversion or inspection of the 2015-2023 temperatures (their raw CDS files are being "
                          "downloaded, not opened), and before any event count or alert scoring in F5",
        "reporting": "extension designed after the E2 results were seen, tested on fresh weather years; the E2 "
                     "results stay the results of record (decision D7)",
        "caveat": "the 2024 load combined with another year's temperature breaks the load-weather link (cooling "
                  "load does not follow the weather year); this is a weather-sensitivity test of the event count "
                  "and of the alert scoring, not a load forecast (decision D8)",
        "weather_years": {
            "sealed_set": list(WEATHER_YEARS), "reproduction_year": REPRO_YEAR,
            "source": "ERA5 reanalysis-era5-single-levels, 2m_temperature, Copernicus CDS; the request of "
                      "scripts/download_era5.py (area 28.75/77.0/28.5/77.25, hourly) with only the year changed; "
                      "grid point nearest 28.6 N 77.2 E = 28.50 N 77.25 E (asserted per year)",
            "processing": "scripts/revision_f5_era5_years.py: K - 273.15, UTC + 5:30 = IST (naive), linear in time "
                          "to 15-min steps (download_era5.convert logic, generalised from 2024 to any year)",
            "calendar": "aligned to the 2024 calendar by (month, day, time of day IST); non-leap years: 29 Feb = "
                        "the 96 values of 28 Feb of the same year [our choice]; 2016 and 2020 have their own 29 Feb",
            "reproduction_check": "2024 re-downloaded with the same request and re-processed must equal the frozen "
                                  "parquet (results/revision/f5/era5_2024_reproduction.json)"},
        "thermal": {
            "engine": "frozen src/analytics/thermal.py through scripts/run_layer3_thermal.py helpers "
                      "(set_dataset('v2'); config/layer3_thermal_params_v2.yaml) and scripts/revision_e2_thermal.py",
            "load": "v2 2024 metered DT currents, inp['k'] = inp['k'] * f with f = %.3f (E2 alert scale, "
                    "results/revision/e2/part3_events.json alert_scale_f)" % ALERT_SCALE_F,
            "ambient": "inp['ta'] = the weather year's ERA5 series on the 2024 calendar",
            "reference": "thermal.reference_run per weather year and parameter set (steady state at the first "
                         "step; 2024-01-01 is the warm-up day, excluded)",
            "limit_check": {"rule": "f * metered K_p max <= 1.5 and f * true loading max <= 1.5 (E2)",
                            "metered_kp_max_pu": kp, "true_loading_max_pu": tr,
                            "passes_at_f": bool(ALERT_SCALE_F * kp <= 1.5 and ALERT_SCALE_F * tr <= 1.5),
                            "note": "the load is the same in every weather year, so the check is year-independent"}},
        "events": {
            "definition": "test-origin DT-day (origins 2024-05-01 .. 2024-12-30 on the calendar, 244 per weather "
                          "year) whose reference theta_h exceeds the threshold at any 0.1-min sub-step (v2 / E2)",
            "primary": "main parameter set (IS 1180), 98 degC",
            "secondary": "table_e1 (55 K) 98 degC; 120 and 140 degC for both sets (reported, gated the same way "
                         "on their own counts)",
            "pooled": "sum over the nine weather years 2015-2023 (2024 not included; it is E2's year)"},
        "gate": {
            "rule": f"alert scoring only if the pooled main-set 98 degC test-origin event DT-days >= {EVENT_GATE}; "
                    "otherwise the counts only (plan F5 'pre-stated')",
            "per_block": f"precision and recall (Wilson 95 %) of any scored block only if its own event count >= "
                         f"{EVENT_GATE}"},
        "forecasters": {
            "decision": "persistence, previous week, and the FROZEN v2 LSTM through its stored test forecasts",
            "why_lstm_stored_forecasts": "the frozen v2 LSTM weights were not saved (forecast.py keeps best_state "
                "in memory; results/layer3_v2/thermal holds forecasts_test.npz and no checkpoint), so the LSTM "
                "cannot be run on new inputs without retraining.  The frozen pipeline uses temperature only as an "
                "LSTM input channel (ERA5 now and one day later, forecast.features), i.e. as a predictor of the "
                "load.  In F5 the load is the same 2024 load in every weather year, so the frozen LSTM's stored "
                "day-ahead forecasts of that load (with the 2024 temperature that belongs to it) multiplied by the "
                "known constant f are the frozen model's forecasts of exactly the load simulated.  The weather "
                "year enters only the thermal step (actual ambient, as in the v2 protocol).  No retraining, no "
                "inference.  Limitation: f * forecast is not what an LSTM trained on scaled data would output "
                "(E2 descriptive retrain); lstm_no_temp (frozen ablation, no temperature input) is reported as "
                "a secondary model.",
            "arrays": "results/layer3_v2/thermal/forecasts_test.npz [origin 244, 96, series 39] * f; persistence and "
                      "seasonal_naive are asserted equal to forecast.persistence / seasonal_naive of the scaled data",
            "primary_models": list(MODELS_PRIMARY), "all_models": list(MODELS_ALL),
            "alert": "forecast trajectory (forecast K_p through the same parameter set, from the weather year's "
                     "scaled reference state at 00:00, with that year's actual ambient) exceeds the threshold at "
                     "any sub-step (E2 / v2)"},
        "scoring": {
            "original": "evaluate.event_metrics on all events (the E2 definition, carry-over included), pooled "
                        "over 2015-2023: detected, forecast-only DT-days, precision / recall with Wilson 95 %, "
                        "lead time (00:00 to the reference first crossing, median / max)",
            "carryover_fix_primary": f"every DT-day whose reference exceeds the threshold before "
                                     f"{CARRYOVER_CUT_MIN:g} min after the origin (00:00) is removed from scoring "
                                     "(neither event nor alert); the same metrics on the rest.  This is the primary "
                                     "scoring for S7",
            "cut_sweep_G11": f"the carry-over cut swept over {list(CUT_SWEEP_MIN)} min (secondary)",
            "paired": f"pairs {[list(p) for p in PAIRS]}: exact two-sided McNemar on events (detected by one "
                      f"forecaster only); cluster bootstrap ({BOOT_N} resamples, clusters = calendar test-origin "
                      f"day, all weather years and DTs of that day together, named stream '{BOOT_STREAM}') 95 % "
                      "percentile CIs of each model's precision, recall, F1 and of the pair differences",
            "claim_rule": "LSTM 'shown better' than a baseline only if the cluster-bootstrap 95 % CI of the F1 "
                          "difference lies entirely above 0; otherwise 'not shown better'",
            "per_year": "event counts and detections per weather year are reported (no per-year P/R unless >= gate)",
            "dependence_note": "the nine years share one load series, so pooled events are not independent "
                               "draws; the Wilson intervals assume independence, the cluster bootstrap does not"},
        "g11_sweeps": {
            "f_sweep": {"values": list(F_SWEEP), "what": "pooled main-set 98 degC test-origin event DT-days at each f "
                        "(counts only), to report the smallest grid f at which the pooled count reaches the gate "
                        "(the breaking point of the more-years fix)"},
            "leave_one_year_out": "pooled count without each year in turn (smallest reported), to show whether "
                                  "the gate depends on one hot year",
            "carryover_cut": "see scoring.cut_sweep_G11"},
        "pass_fail": {
            "P1_S6": f"PASS if the pooled main-set 98 degC test-origin event DT-days over 2015-2023 at f = "
                     f"{ALERT_SCALE_F} >= {EVENT_GATE}; else FAIL (counts only)",
            "P2_S7": f"PASS if, after the carry-over fix, the pooled main-set 98 degC events >= {EVENT_GATE}, so "
                     "precision, recall and lead time are reported on events that start after the forecast is "
                     "issued; else FAIL",
            "P3_LSTM": "not a pass/fail of the fix: the claim rule above decides whether the paper may say the LSTM "
                       "is better than persistence / previous week on carry-over-free events",
            "R0_reproduction": "the 2024 weather year through this pipeline must give E2's 8 (main) and 85 "
                               "(table_e1) 98 degC test-origin events; else STOP before scoring"},
        "markers": "labels_opened.json (written when the weather-year runs start, with this commit id) and "
                   "scored_once.json (written when the scoring finishes; the run refuses to score again)",
        "code": "scripts/revision_f5_thermal_years.py, scripts/revision_f5_era5_years.py (this commit)",
    }
    _write(PREREG, d)
    print(json.dumps({"f": ALERT_SCALE_F, "kp_max": kp, "true_max": tr}))
    return 0


def _year_runs(e2, m, inp, year: int, f: float, origins: np.ndarray):
    """Reference runs (both parameter sets) of one weather year at scale f: day summaries."""
    yi = year_inputs(inp, year_ambient(year, inp["idx"]), f)
    refs = {ps: T.reference_run(T.dt_params(inp["dts"], ps), yi["k"], yi["ta"]) for ps in T.PARAM_SETS}
    return yi, refs


def cmd_run(args) -> int:
    pre = _read(PREREG)
    commit = prereg_commit()
    if SCORED.exists():
        print("STOP: scored_once.json exists; the sealed weather years are scored once")
        return 1
    t0 = time.perf_counter()
    e2 = e2_module()
    m = helpers(e2)
    inp = e2.load_inputs(m)
    f = ALERT_SCALE_F
    assert pre["thermal"]["limit_check"]["passes_at_f"]
    origins = m.origin_days(inp, F.TEST_ORIGINS)
    assert len(origins) == 244
    keep = np.asarray(inp["days"] != V.THERMAL_WARMUP)
    test_mask = np.zeros(len(inp["days"]), bool)
    test_mask[origins] = True
    if not OPENED.exists():
        _write(OPENED, {"opened": time.strftime("%Y-%m-%d %H:%M:%S"), "preregistration_commit": commit,
                        "preregistration_sha256": _sha(PREREG), "what": "first thermal runs with the weather years "
                        f"{list(WEATHER_YEARS)}"})
    # ---- part 1: counts per year at f, reproduction year first ----------------------------------
    years = (REPRO_YEAR,) + WEATHER_YEARS
    cnt = {"alert_scale_f": f, "n_origins": int(len(origins)), "years": {}}
    for y in years:
        _, refs = _year_runs(e2, m, inp, y, f, origins)
        row, arrs = {}, {}
        for ps, r in refs.items():
            ds = T.day_summary(r)
            row[ps] = {}
            for thr in T.THRESHOLDS_C:
                fc = ds["first_cross_min"][thr]
                arrs[f"ref_{ps}_{int(thr)}"] = fc[origins]
                to = fc[origins]
                row[ps][str(int(thr))] = {
                    "test_origins": int((~np.isnan(to)).sum()),
                    "test_origins_carryover_first_15min": int((to < CARRYOVER_CUT_MIN).sum()),
                    "test_origins_start_after_15min": int((to >= CARRYOVER_CUT_MIN).sum()),
                    "year_without_warmup": int((~np.isnan(fc[keep])).sum()),
                    "test_origins_per_dt": e2.per_dt_counts(to, inp["names"]),
                    "distinct_test_days": int((~np.isnan(to)).any(axis=1).sum())}
            row[ps]["theta_h_max_test_c"] = float(ds["theta_h_max"][origins].max())
            row[ps]["lol_mean_h_per_dt_day_test"] = float(ds["lol_h"][origins].mean())
        cnt["years"][str(y)] = row
        np.savez_compressed(str(DAYCROSS).format(year=y), origins=origins, **arrs)
        print(y, {ps: row[ps]["98"]["test_origins"] for ps in T.PARAM_SETS}, flush=True)
        if y == REPRO_YEAR:
            e2c = _read(E2_COUNT)["sets"]
            ok = all(row[ps]["98"]["test_origins"] == e2c[ps]["98"]["test_origins"] for ps in T.PARAM_SETS)
            cnt["reproduction_2024"] = {"passed": ok, "e2": {ps: e2c[ps]["98"]["test_origins"] for ps in T.PARAM_SETS},
                                        "f5": {ps: row[ps]["98"]["test_origins"] for ps in T.PARAM_SETS}}
            if not ok:
                _write(COUNTS, cnt)
                print("STOP: 2024 does not reproduce E2's event counts")
                return 1
    pooled = {ps: {str(int(t)): {k: sum(cnt["years"][str(y)][ps][str(int(t))][k] for y in WEATHER_YEARS)
                                 for k in ("test_origins", "test_origins_carryover_first_15min",
                                           "test_origins_start_after_15min", "year_without_warmup")}
                   for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
    cnt["pooled_2015_2023"] = pooled
    n_main = pooled[PRIMARY_SET]["98"]["test_origins"]
    n_free = pooled[PRIMARY_SET]["98"]["test_origins_start_after_15min"]
    per_year = {y: cnt["years"][str(y)][PRIMARY_SET]["98"]["test_origins"] for y in WEATHER_YEARS}
    cnt["leave_one_year_out_main_98"] = {str(y): n_main - v for y, v in per_year.items()}
    cnt["leave_one_year_out_min"] = min(cnt["leave_one_year_out_main_98"].values())
    cnt["P1_S6"] = {"pooled_main_98": n_main, "gate": EVENT_GATE, "passed": bool(n_main >= EVENT_GATE)}
    cnt["P2_S7_count"] = {"pooled_main_98_start_after_15min": n_free, "gate": EVENT_GATE,
                          "passed": bool(n_free >= EVENT_GATE)}
    cnt["elapsed_s"] = round(time.perf_counter() - t0, 1)
    _write(COUNTS, cnt)
    print("pooled", {ps: pooled[ps]["98"]["test_origins"] for ps in T.PARAM_SETS}, "P1", cnt["P1_S6"]["passed"],
          flush=True)
    # ---- G11: f sweep (counts only), every year, both sets -------------------------------------
    t1 = time.perf_counter()
    sweep = {"values": list(F_SWEEP), "what": "test-origin 98 / 120 / 140 degC event DT-days per year and set",
             "years": {}}
    for y in years:
        inp_y = year_inputs(inp, year_ambient(y, inp["idx"]), 1.0)
        scen = [(ps, fv, 0.0) for ps in T.PARAM_SETS for fv in F_SWEEP]
        res = e2.run_many(inp_y, scen, test_mask)
        sweep["years"][str(y)] = {f"{ps}@{fv:g}": r["event_dt_days"] for (ps, fv, _), r in zip(scen, res)}
    sweep["pooled_2015_2023"] = {
        ps: {f"{fv:g}": sum(sweep["years"][str(y)][f"{ps}@{fv:g}"]["98"] for y in WEATHER_YEARS) for fv in F_SWEEP}
        for ps in T.PARAM_SETS}
    ok_f = [fv for fv in F_SWEEP if sweep["pooled_2015_2023"][PRIMARY_SET][f"{fv:g}"] >= EVENT_GATE]
    sweep["smallest_grid_f_with_pooled_main_98_ge_gate"] = min(ok_f) if ok_f else None
    sweep["consistency_at_alert_scale"] = all(
        sweep["years"][str(y)][f"{ps}@{ALERT_SCALE_F:g}"]["98"] == cnt["years"][str(y)][ps]["98"]["test_origins"]
        for y in years for ps in T.PARAM_SETS)
    sweep["elapsed_s"] = round(time.perf_counter() - t1, 1)
    _write(SWEEP, sweep)
    print("f sweep pooled main", sweep["pooled_2015_2023"][PRIMARY_SET], flush=True)
    # ---- part 2: scoring, once, only if the gate passed ----------------------------------------
    if not cnt["P1_S6"]["passed"]:
        print("gate failed: counts only (pre-registered)")
        return 0
    t2 = time.perf_counter()
    z = np.load(V2_FORECASTS)
    assert np.array_equal(z["origins"], origins)
    kd_s = F.daily_series(inp["k"] * f)
    fcs = {name: z[name] * f for name in MODELS_ALL}
    np.testing.assert_allclose(fcs["persistence"], F.persistence(kd_s, origins), rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(fcs["seasonal_naive"], F.seasonal_naive(kd_s, origins), rtol=1e-12, atol=1e-12)
    pool_fc = {ps: {t: {n: [] for n in MODELS_ALL} for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
    pool_ref = {ps: {t: [] for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
    repro = {ps: {t: {n: None for n in MODELS_ALL} for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
    repro_ref = {ps: {} for ps in T.PARAM_SETS}
    for y in years:
        yi, refs = _year_runs(e2, m, inp, y, f, origins)
        arrs = {k: v for k, v in np.load(str(DAYCROSS).format(year=y)).items() if k != "origins"}
        for ps in T.PARAM_SETS:
            ref_first = T.day_summary(refs[ps])["first_cross_min"]
            for t in T.THRESHOLDS_C:
                assert np.array_equal(np.isnan(ref_first[t][origins]), np.isnan(arrs[f"ref_{ps}_{int(t)}"]))
            for name in MODELS_ALL:
                ds, _ = e2._forecast_day_summary(m, fcs[name], origins, yi, refs[ps], ps)
                for t in T.THRESHOLDS_C:
                    arrs[f"fc_{name}_{ps}_{int(t)}"] = ds["first_cross_min"][t]
                    if y == REPRO_YEAR:
                        repro[ps][t][name] = ds["first_cross_min"][t]
                    else:
                        pool_fc[ps][t][name].append(ds["first_cross_min"][t])
            for t in T.THRESHOLDS_C:
                if y == REPRO_YEAR:
                    repro_ref[ps][t] = ref_first[t][origins]
                else:
                    pool_ref[ps][t].append(ref_first[t][origins])
        np.savez_compressed(str(DAYCROSS).format(year=y), origins=origins, **arrs)
        print("scored", y, flush=True)
    cluster = np.tile(np.arange(len(origins)), len(WEATHER_YEARS))
    year_of_row = np.repeat(np.array(WEATHER_YEARS), len(origins))
    sc = {"alert_scale_f": f, "pooled_years": list(WEATHER_YEARS), "rows": int(len(cluster)),
          "models": list(MODELS_ALL), "sets": {}}
    for ps in T.PARAM_SETS:
        sc["sets"][ps] = {}
        for t in T.THRESHOLDS_C:
            ref = np.concatenate(pool_ref[ps][t])
            fcp = {n: np.concatenate(v) for n, v in pool_fc[ps][t].items()}
            primary = ps == PRIMARY_SET and t == PRIMARY_THR
            blk = {"original_all_events": score_block(fcp, ref, cluster, boot=primary)}
            fc_free, ref_free = {}, None
            for n, v in fcp.items():
                fc_free[n], ref_free, removed = carryover_free(v, ref)
            blk["carryover_free"] = score_block(fc_free, ref_free, cluster, boot=True)
            blk["carryover_free"]["removed_dt_days"] = removed
            if primary:
                blk["carryover_free"]["claims"] = {f"{a}_vs_{b}": better_claim(blk["carryover_free"], a, b)
                                                   for a, b in PAIRS}
                sweep_cut = {}
                for cut in CUT_SWEEP_MIN:
                    fcc = {}
                    for n in MODELS_PRIMARY:
                        fcc[n], rc, rm = carryover_free(fcp[n], ref, cut)
                    b = score_block(fcc, rc, cluster, boot=False)
                    sweep_cut[f"{cut:g}"] = {"events": b["event_dt_days"], "removed_dt_days": rm,
                                             "models": {n: {k: b["models"][n].get(k) for k in
                                                            ("detected", "forecast_only_dt_days", "precision",
                                                             "recall", "lead_time_h")} for n in MODELS_PRIMARY}}
                blk["cut_sweep_G11"] = sweep_cut
                per_year = {}
                for y in WEATHER_YEARS:
                    sel = year_of_row == y
                    per_year[str(y)] = {n: dict(zip(("tp", "fp", "events"), counts(fc_free[n][sel], ref_free[sel])))
                                        for n in MODELS_PRIMARY}
                blk["per_year_carryover_free"] = per_year
            sc["sets"][ps][str(int(t))] = blk
        # 2024 through the same pipeline (E2's year, already seen): descriptive comparison only
        sc.setdefault("year_2024_descriptive", {})[ps] = {
            "label": "2024 (E2's weather year, already scored in E2): frozen forecasts * f, descriptive",
            "original_all_events": {n: dict(zip(("tp", "fp", "events"), counts(repro[ps][98.0][n], repro_ref[ps][98.0])))
                                    for n in MODELS_PRIMARY},
            "carryover_free": {n: dict(zip(("tp", "fp", "events"),
                                           counts(*carryover_free(repro[ps][98.0][n], repro_ref[ps][98.0])[:2])))
                               for n in MODELS_PRIMARY}}
    sc["P2_S7"] = {"pooled_main_98_carryover_free_events":
                   sc["sets"][PRIMARY_SET]["98"]["carryover_free"]["event_dt_days"], "gate": EVENT_GATE,
                   "passed": bool(sc["sets"][PRIMARY_SET]["98"]["carryover_free"]["event_dt_days"] >= EVENT_GATE)}
    sc["elapsed_s"] = round(time.perf_counter() - t2, 1)
    _write(SCORES, sc)
    _write(SCORED, {"scored": time.strftime("%Y-%m-%d %H:%M:%S"), "preregistration_commit": commit,
                    "preregistration_sha256": _sha(PREREG), "scores_file": str(SCORES.relative_to(ROOT)).replace("\\", "/"),
                    "scores_sha256": _sha(SCORES)})
    prim = sc["sets"][PRIMARY_SET]["98"]["carryover_free"]
    print("primary (main 98, carry-over free):", prim["event_dt_days"],
          {n: (prim["models"][n]["detected"], prim["models"][n]["forecast_only_dt_days"]) for n in MODELS_PRIMARY})
    print(f"total {round(time.perf_counter() - t0, 1)} s")
    return 0


def _get(d, path: str):
    for k in path.split("."):
        d = d[int(k)] if isinstance(d, list) else d[k]
    return d


def cmd_collect(args) -> int:
    files = {"counts": COUNTS, "sweep": SWEEP, "scores": SCORES, "repro": OUT / "era5_2024_reproduction.json",
             "meta": OUT / "era5_years_meta.json", "ts": OUT / "era5_timeseries_validation.json",
             "desc": OUT / "descriptive_event_days.json"}
    parts = {k: _read(p) for k, p in files.items() if p.exists()}
    rel = {k: str(p.relative_to(ROOT)).replace("\\", "/") for k, p in files.items() if p.exists()}
    head = []

    def add(name, part, key):
        if part in parts:
            try:
                head.append({"name": name, "value": _get(parts[part], key), "source": f"{rel[part]} {key}"})
            except (KeyError, IndexError, TypeError):
                pass
    add("ERA5 2024 frozen raw re-processed equals frozen parquet (bit-identical)", "repro",
        "a_frozen_raw_reprocessed_vs_frozen_parquet.bit_identical")
    add("ERA5 2024 from the time-series route: max abs difference to frozen parquet (degC)", "repro",
        "c_time_series_route_vs_frozen_parquet.max_abs_diff_c")
    add("ERA5 time-series route validation passed", "ts", "passed")
    add("2024 reproduction check passed", "repro", "reproduced")
    add("2024 reproduces E2 counts", "counts", "reproduction_2024.passed")
    for y in WEATHER_YEARS:
        add(f"main 98 degC test-origin event DT-days, weather year {y}", "counts", f"years.{y}.main.98.test_origins")
    for ps in T.PARAM_SETS:
        add(f"pooled 2015-2023 {ps} 98 degC test-origin event DT-days", "counts", f"pooled_2015_2023.{ps}.98.test_origins")
        add(f"pooled 2015-2023 {ps} 98 degC events starting >= 15 min", "counts",
            f"pooled_2015_2023.{ps}.98.test_origins_start_after_15min")
        add(f"pooled 2015-2023 {ps} 120 degC test-origin event DT-days", "counts", f"pooled_2015_2023.{ps}.120.test_origins")
    add("P1 (S6) passed", "counts", "P1_S6.passed")
    add("P2 (S7) count gate passed (pooled main 98 starting >= 15 min)", "counts", "P2_S7_count.passed")
    add("after results, descriptive: distinct calendar days among the pooled 2015-2023 main 98 events", "desc",
        "distinct_calendar_days_2015_2023")
    add("after results, descriptive: pooled main 98 events on 16 August (one load-driven day, every year)", "desc",
        "pooled_2015_2023_by_calendar_day.08-16.n")
    add("leave-one-year-out minimum pooled main 98", "counts", "leave_one_year_out_min")
    add("smallest grid f with pooled main 98 >= 20", "sweep", "smallest_grid_f_with_pooled_main_98_ge_gate")
    add("P2 (S7) passed", "scores", "P2_S7.passed")
    for blk in ("original_all_events", "carryover_free"):
        for n in MODELS_PRIMARY + ("lstm_no_temp",):
            base = f"sets.main.98.{blk}.models.{n}"
            add(f"main 98 {blk} {n} detected", "scores", f"{base}.detected")
            add(f"main 98 {blk} {n} forecast-only DT-days", "scores", f"{base}.forecast_only_dt_days")
            add(f"main 98 {blk} {n} precision", "scores", f"{base}.precision.p")
            add(f"main 98 {blk} {n} recall", "scores", f"{base}.recall.p")
            add(f"main 98 {blk} {n} lead time median h", "scores", f"{base}.lead_time_h.median")
    for a, b in PAIRS:
        add(f"claim {a} vs {b} shown better", "scores", f"sets.main.98.carryover_free.claims.{a}_vs_{b}.shown_better")
    _write(RESULTS, {"package": "F5", "files": rel, "headline": head})
    print("collected", list(parts), len(head))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("--force", action="store_true")
    r.set_defaults(fn=cmd_register)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    sub.add_parser("collect").set_defaults(fn=cmd_collect)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
