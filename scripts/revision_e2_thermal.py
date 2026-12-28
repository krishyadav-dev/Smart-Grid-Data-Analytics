"""Paper revision E2 (reviewer comment 2): transformer hot-spot events on dataset v2.

Plan: results/final/revision/paper_revision_plan.md, section 4 E2 (decision D3 approved).
Writes only to results/revision/e2/.  The frozen engine (src/analytics/thermal.py,
src/analytics/forecast.py, src/analytics/evaluate.py) and the Stage 5.3 helpers of
scripts/run_layer3_thermal.py are reused unchanged; the helper module is pointed at dataset v2
with set_dataset("v2") and its OUT / SUMMARY / FORECASTS_TEST are then reassigned to this
experiment's folder, so no helper can write into results/layer3_v2/thermal/ (plan G2).

Commands (run from the worktree root)::

    python scripts/revision_e2_thermal.py register     # pre-registration file (design, no thermal run)
    python scripts/revision_e2_thermal.py limits       # part 1: f* bisection, 1.5 pu factor   [heavy queue]
    python scripts/revision_e2_thermal.py growth       # part 2: growth-year curve             [heavy queue]
    python scripts/revision_e2_thermal.py count        # part 3: events at the alert scale, gate
    python scripts/revision_e2_thermal.py lstm         # part 3: LSTM retrain on scaled data    [heavy queue, GPU]
    python scripts/revision_e2_thermal.py score        # part 3: day-ahead alert scoring
    python scripts/revision_e2_thermal.py d3           # part 4: rated-load exceedance (K_hs > 1.0 pu, unscaled)
    python scripts/revision_e2_thermal.py collect      # results.json from the part files

Load scaling: every DT current is multiplied by the same factor f right after load_inputs()
(inp["k"] = inp["k"] * f); the parquet files are not touched.  The scaled reference state is
recomputed for every scenario (thermal_from_forecast starts from it).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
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

OUT = ROOT / "results" / "revision" / "e2"
PREREG = OUT / "preregistration.json"
PART_FILES = {"limits": OUT / "part1_limits.json", "growth": OUT / "part2_growth.json",
              "count": OUT / "part3_events.json", "lstm": OUT / "part3_lstm_run.json",
              "score": OUT / "part3_scores.json", "d3": OUT / "part4_rated_load.json",
              "lstm_desc": OUT / "part3_lstm_run_descriptive.json",
              "score_desc": OUT / "part3_scores_descriptive.json",
              "describe": OUT / "descriptive_event_days.json", "carryover": OUT / "descriptive_carryover.json"}
DESCRIPTIVE_LABEL = ("after results, descriptive: the pre-registered gate failed (main set, 98 degC: fewer than 20 "
                     "event DT-days at the alert scale), so part 3 reports the count only; this run was decided "
                     "after that count was known, to show what the same forecasters do on the table_e1 "
                     "sensitivity set (85 event DT-days) and on the 8 main-set events.  Not a pre-registered result.")
RESULTS = OUT / "results.json"
FC_SCALED = OUT / "forecasts_scaled.npz"            # LSTM forecasts on the scaled data (git-ignored)
REF_SCALED = OUT / "reference_scaled_{ps}.npz"      # scaled reference trajectories (git-ignored)
V2_FORECASTS = ROOT / "results" / "layer3_v2" / "thermal" / "forecasts_test.npz"   # frozen, read only
V2_ACCEPTANCE = ROOT / "results" / "year_2024_v2" / "acceptance.json"              # frozen, read only

# ---------------------------------------------------------------------------------------------
# Pre-registered design (plan G5).  Frozen in preregistration.json before parts 3 and 4 are run.
# ---------------------------------------------------------------------------------------------

LIMIT_PU = 1.5            # IS 2026 (Part 7):2009 Table 4, DTs, normal cyclic loading (simulation.py:383)
ALERT_GRID = 1e-3         # the alert scale is the largest multiple of 0.001 that keeps both loadings <= 1.5 pu
EVENT_GATE = 20           # plan E2.2: alert metrics only if the scaled set has >= 20 event DT-days (else count only)
RATED_PU = 1.0            # decision D3: rated-load exceedance threshold (nameplate rating)
AMBIENT_SHIFTS_K = (0.0, 2.0)          # as is, and +2 K on every step [our choice, plan E2.1]
BISECT_LO, BISECT_HI = 1.0, 1.6        # bracket for f*; 1.0 has no event (v2 frozen summary), 1.6 is above the limit
BISECT_POINTS = 7                      # interior points per multisection round
BISECT_TOL = 1e-4                      # bracket width at which the bisection stops
BISECT_SETS = (("main", 0.0), ("main", 2.0), ("table_e1", 0.0), ("table_e1", 2.0))
GROWTH_SETS = ("main", "table_e1")     # main is the primary set, table_e1 the sensitivity set
CHUNK_COLUMNS = 16                     # scenarios simulated together (memory bound)

# Annual load-growth rates for Delhi, each a compound annual rate computed from two cited values
# (results/revision/e2/references.md).  Chosen before any scaled run: one historical trend, the CEA
# projection, and the realised growth since the projection's base year.
def _cagr(v0: float, v1: float, years: int) -> float:
    return (v1 / v0) ** (1.0 / years) - 1.0


GROWTH_SOURCES = {
    "low_historical_10y": {
        "v0": 5846.0, "v1": 8656.0, "years": 9, "label": "low",
        "source": "SLDC Delhi (Delhi Transco), Annual Report 2024-25, section xi 'Maximum demand in MW from "
                  "2015-16 to 2024-25' (chart), PDF p. 17: 5846 MW (2015-16) and 8656 MW (2024-25)",
        "what": "realised Delhi peak demand, CAGR 2015-16 to 2024-25 (9 annual steps)"},
    "central_cea_20th_eps": {
        "v0": 7329.0, "v1": 12222.0, "years": 10, "label": "central",
        "source": "CEA, Report on Twentieth Electric Power Survey of India, Vol. I, Nov. 2022, Table 2.11 "
                  "'State/UT Wise Peak Electricity Demand - Ex Bus (in MW)', printed p. 39 (PDF p. 40), Delhi: "
                  "7329 MW (2021-22) and 12222 MW (2031-32)",
        "what": "projected Delhi peak demand, CAGR 2021-22 to 2031-32 (10 annual steps)"},
    "high_realised_since_eps_base": {
        "v0": 7323.0, "v1": 8656.0, "years": 3, "label": "high",
        "source": "SLDC Delhi, Annual Report 2024-25, section xi chart, PDF p. 17: 7323 MW (2021-22) and "
                  "8656 MW (2024-25)",
        "what": "realised Delhi peak demand since the 20th EPS base year, CAGR 2021-22 to 2024-25 (3 steps)"},
}
GROWTH_RATES: dict[str, dict] = {k: {**v, "rate": _cagr(v["v0"], v["v1"], v["years"])}
                                 for k, v in GROWTH_SOURCES.items()}
GROWTH_NOTE = ("System peak-demand growth is applied uniformly to every DT current; DT-level growth is not "
               "published.  The CEA 20th EPS energy-requirement CAGR for Delhi over the same years "
               "(Table 2.9, PDF p. 38: 31527 MU to 52792 MU) is 5.29 %, close to the peak-demand rate.")
FORMULA_SWEEP = tuple(round(0.01 * i, 2) for i in range(2, 11))    # [our choice] formula-only table, 2-10 %


# ---------------------------------------------------------------------------------------------
# Helpers module (Stage 5.3) pointed at v2 and at this experiment's folder
# ---------------------------------------------------------------------------------------------

def thermal_helpers():
    """scripts/run_layer3_thermal.py with dataset v2 and every output path moved to OUT (G2)."""
    spec = importlib.util.spec_from_file_location("run_layer3_thermal_e2", ROOT / "scripts" / "run_layer3_thermal.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.set_dataset("v2")
    # inputs stay v2 (plan G1)
    for p in (m.FRAME, m.DTS, m.PARAMS, m.YEAR_DIR):
        assert "_v2" in str(p), p
    m.OUT = OUT
    m.SUMMARY = OUT / "helpers_summary_unused.json"
    m.FORECASTS_TEST = OUT / "helpers_forecasts_unused.npz"
    return m


def check_ambient_file() -> None:
    """The ERA5 input stays the v2 file (grid point 28.50 N 77.25 E)."""
    meta = json.loads((ROOT / "data" / "era5" / "era5_meta.json").read_text(encoding="utf-8"))
    gp = meta["grid_point"]
    assert (gp["grid_lat"], gp["grid_lon"]) == (28.5, 77.25), gp
    assert meta["steps"] == T.STEPS_2024 and Path(T.ERA5_FILE).name == "era5_t2m_delhi_2024_ist_15min.parquet"


def load_inputs(m) -> dict:
    inp = m.load_inputs()
    assert inp["k"].shape == (T.STEPS_2024, 13, 3), inp["k"].shape
    return inp


def scaled_inputs(inp: dict, f: float, shift_k: float = 0.0) -> dict:
    """inp with every DT current scaled by f and the ambient shifted by shift_k (new arrays)."""
    out = dict(inp)
    out["k"] = inp["k"] * f
    out["ta"] = inp["ta"] + shift_k
    return out


def k_max(inp: dict) -> float:
    return float(inp["k"].max())


def true_loading_max() -> float:
    """Maximum true per-phase DT loading of v2, the 1.5 pu acceptance check (simulation.py)."""
    a = json.loads(V2_ACCEPTANCE.read_text(encoding="utf-8"))["dt_loading_limit"]
    assert a["limit_pu"] == LIMIT_PU
    return float(a["max_loading_pu"])


def alert_scale(kp_max: float, true_max: float, limit: float = LIMIT_PU, grid: float = ALERT_GRID) -> float:
    """Largest multiple of ``grid`` with f * kp_max <= limit and f * true_max <= limit."""
    f = math.floor(limit / max(kp_max, true_max) / grid + 1e-9) * grid
    return round(f, 6)


def growth_years(g: float, kp_max: float, true_max: float, limit: float = LIMIT_PU) -> list[dict]:
    """Years n = 0, 1, ... with f_n = (1 + g)^n, up to and including the first year whose
    scaled loading exceeds the limit (that year is the stop and is not simulated)."""
    rows, n = [], 0
    while True:
        f = (1.0 + g) ** n
        ok = f * kp_max <= limit and f * true_max <= limit
        rows.append({"year": n, "f": f, "kp_max_pu": f * kp_max, "true_loading_max_pu": f * true_max,
                     "within_1p5_pu": bool(ok)})
        if not ok:
            return rows
        n += 1


def first_year_over(f_limit: float, g: float) -> int:
    """Smallest n with (1 + g)^n > f_limit (the stop year of the growth curve)."""
    n = int(math.floor(math.log(f_limit) / math.log(1.0 + g)))
    while (1.0 + g) ** n <= f_limit:
        n += 1
    return n


def first_event_year(f_star: float, g: float) -> int:
    """n = ceil(ln f* / ln(1 + g))."""
    return int(math.ceil(math.log(f_star) / math.log(1.0 + g) - 1e-12))


# ---------------------------------------------------------------------------------------------
# Many scenarios in one simulate() call (columns), identical equations to thermal.reference_run
# ---------------------------------------------------------------------------------------------

def stacked_params(dts: pd.DataFrame, sets: list[str]) -> T.ThermalParams:
    """Parameters with one row per scenario column: R, dtheta_or, dtheta_hr of shape (S, DT)."""
    ps = [T.dt_params(dts, s) for s in sets]
    base = ps[0]
    return T.ThermalParams(x=base.x, y=base.y, k11=base.k11, k21=base.k21, k22=base.k22, tau_o=base.tau_o,
                           tau_w=base.tau_w, R=np.stack([p.R for p in ps]),
                           dtheta_or=np.stack([p.dtheta_or for p in ps]),
                           dtheta_hr=np.stack([p.dtheta_hr for p in ps]))


def run_columns(inp: dict, scen: list[tuple[str, float, float]]) -> dict:
    """Reference runs for scenarios (param_set, f, shift_k), each as thermal.reference_run on
    k * f and ta + shift: continuous over the year from steady state at the first step.
    Returns the thermal.day_summary of every column: arrays [day, S, DT]."""
    k = inp["k"]
    ko0, kh0 = T.k_oil(k), T.k_hs(k)                                       # [T, DT]
    f = np.array([s[1] for s in scen])
    sh = np.array([s[2] for s in scen])
    ko = ko0[:, None, :] * f[None, :, None]                                # k_oil(k f) = f k_oil(k)
    kh = kh0[:, None, :] * f[None, :, None]
    ta = np.broadcast_to(inp["ta"][:, None, None] + sh[None, :, None], ko.shape)
    p = stacked_params(inp["dts"], [s[0] for s in scen])
    s0 = T.steady_state(p, ko[0], kh[0], ta[0])
    r = T.simulate(p, ko, kh, ta, s0)
    return T.day_summary(r)


def column_summary(ds: dict, keep: np.ndarray, j: int) -> dict:
    """Events (DT-days, 2024 without the warm-up day) and loss of life of column j."""
    lol = ds["lol_h"][keep, j]                                             # [day, DT]
    ev = {str(int(t)): int((~np.isnan(ds["first_cross_min"][t][keep, j])).sum()) for t in T.THRESHOLDS_C}
    days98 = (~np.isnan(ds["first_cross_min"][98.0][keep, j])).any(axis=1)
    return {"event_dt_days": ev, "event_days_any_dt_98": int(days98.sum()),
            "theta_h_max_c": float(ds["theta_h_max"][keep, j].max()),
            "lol_mean_h_per_dt_day": float(lol.mean()), "lol_max_h_per_dt_day": float(lol.max()),
            "lol_max_dt_annual_h": float(lol.sum(axis=0).max())}


def run_many(inp: dict, scen: list[tuple[str, float, float]], keep: np.ndarray,
             chunk: int = CHUNK_COLUMNS) -> list[dict]:
    out = []
    for i in range(0, len(scen), chunk):
        part = scen[i:i + chunk]
        ds = run_columns(inp, part)
        out += [column_summary(ds, keep, j) for j in range(len(part))]
    return out


def has_event(summary: dict, thr: float = 98.0) -> bool:
    return summary["event_dt_days"][str(int(thr))] > 0


def multisection(inp: dict, sets, keep: np.ndarray, lo: float = BISECT_LO, hi: float = BISECT_HI,
                 points: int = BISECT_POINTS, tol: float = BISECT_TOL, log=print) -> dict:
    """Smallest f with at least one 98 degC DT-day, per (param_set, shift), by multisection on
    [lo, hi] (theta_h is non-decreasing in f, so the event indicator is monotone)."""
    br = {s: [lo, hi] for s in sets}
    ends = run_many(inp, [(ps, f, sh) for ps, sh in sets for f in (lo, hi)], keep)
    for i, s in enumerate(sets):
        if has_event(ends[2 * i]) or not has_event(ends[2 * i + 1]):
            raise SystemExit(f"STOP: bracket [{lo}, {hi}] does not bracket the first event for {s}")
    rounds = 0
    while max(b[1] - b[0] for b in br.values()) > tol:
        rounds += 1
        grid = {s: list(np.linspace(br[s][0], br[s][1], points + 2)[1:-1]) for s in sets}
        scen = [(s[0], f, s[1]) for s in sets for f in grid[s]]
        res = run_many(inp, scen, keep)
        for i, s in enumerate(sets):
            ev = [has_event(r) for r in res[i * points:(i + 1) * points]]
            lo_s, hi_s = br[s]
            for f, e in zip(grid[s], ev):
                if e:
                    hi_s = min(hi_s, f)
                else:
                    lo_s = max(lo_s, f)
            br[s] = [lo_s, hi_s]
        log(f"round {rounds}: " + ", ".join(f"{s[0]}+{s[1]:g}K [{b[0]:.5f}, {b[1]:.5f}]" for s, b in br.items()))
    return {s: {"f_lo_no_event": b[0], "f_hi_event": b[1], "rounds": rounds} for s, b in br.items()}


# ---------------------------------------------------------------------------------------------
# Events and alerts (scored with evaluate.event_metrics, the v2 test definition)
# ---------------------------------------------------------------------------------------------

def rated_first_cross_min(k_day: np.ndarray, thr: float = RATED_PU, n_dt: int = 13) -> np.ndarray:
    """Rated-load exceedance per DT-day: ``k_day`` [day, 96, series] K_p (series = DT * 3 + phase).
    Returns [day, DT] minutes after 00:00 of the start of the first 15-min step with
    K_hs = max_p K_p > thr (NaN = no exceedance that day)."""
    kh = T.k_hs(F.to_dt_phase(k_day, n_dt))                                # [day, 96, DT]
    above = kh > thr
    first = np.argmax(above, axis=1).astype(float) * T.STEP_MIN
    return np.where(above.any(axis=1), first, np.nan)


def alert_metrics(fc_first: np.ndarray, ref_first: np.ndarray, gate: int = EVENT_GATE) -> dict:
    """evaluate.event_metrics, with precision / recall (Wilson 95 %) kept only if the event set
    reaches the pre-registered gate (>= 20 event DT-days)."""
    out = V.event_metrics(fc_first, ref_first)
    if out["event_dt_days"] < gate:
        out.pop("precision", None)
        out.pop("recall", None)
        out["precision_recall"] = f"not reported: fewer than {gate} event DT-days (E2 gate)"
    return out


def per_dt_counts(first: np.ndarray, names: list[str]) -> dict:
    return {n: int((~np.isnan(first[:, i])).sum()) for i, n in enumerate(names)}


# ---------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------

def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8", newline="\n")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _prereg() -> dict:
    if not PREREG.exists():
        raise SystemExit("STOP: preregistration.json missing; run 'register' and commit it first")
    return _read(PREREG)


def _keep(inp: dict) -> np.ndarray:
    return np.asarray(inp["days"] != V.THERMAL_WARMUP)


def cmd_register(args) -> int:
    if PREREG.exists() and not args.force:
        print("STOP: preregistration.json exists (pre-registered design is frozen)")
        return 1
    if not GROWTH_RATES:
        print("STOP: GROWTH_RATES is empty; fill it from cited sources first")
        return 1
    m = thermal_helpers()
    check_ambient_file()
    inp = load_inputs(m)
    kp, tr = k_max(inp), true_loading_max()
    f_alert = alert_scale(kp, tr)
    cfg = m.frozen()
    d = {
        "experiment": "E2, reviewer comment 2 (plan section 4 E2; decision D3 approved)",
        "registered": time.strftime("%Y-%m-%d %H:%M:%S"),
        "note": "written before any scaled thermal run, any event count at a scale > 1 and any alert scoring; "
                "the only data read is the v2 metered DT current maximum and the v2 acceptance loading maximum",
        "dataset": "v2: results/year_2024_v2/meter_frame_metered.parquet, dts.parquet; "
                   "ERA5 data/era5/era5_t2m_delhi_2024_ist_15min.parquet (grid point 28.50 N 77.25 E)",
        "load_scaling": "inp['k'] = inp['k'] * f after load_inputs() (every DT, phase and step); ambient + shift",
        "limit_check": {
            "limit_pu": LIMIT_PU,
            "source": "IS 2026 (Part 7):2009 = IEC 60076-7:2005 Table 4 (PDF p. 17), DTs, normal cyclic loading; "
                      "src/data_source/simulation.py IS2026_7_NORMAL_CYCLIC_PU",
            "rule": "a scale f passes if f * (metered K_p max) <= 1.5 and f * (true loading max) <= 1.5",
            "metered_kp_max_pu": kp,
            "true_loading_max_pu": tr,
            "true_loading_source": "results/year_2024_v2/acceptance.json dt_loading_limit.max_loading_pu "
                                   "(3 decimals as stored)",
        },
        "part1": {"what": "smallest f with at least one 98 degC DT-day (reference run, 2024 without 2024-01-01)",
                  "sets": [{"param_set": s, "ambient_shift_k": sh} for s, sh in BISECT_SETS],
                  "method": f"multisection on [{BISECT_LO}, {BISECT_HI}], {BISECT_POINTS} interior points per "
                            f"round, stop at bracket width <= {BISECT_TOL}",
                  "f_1p5_pu": {"metered": LIMIT_PU / kp, "true": LIMIT_PU / tr}},
        "part2": {"growth_rates": GROWTH_RATES, "growth_note": GROWTH_NOTE,
                  "formula_sweep_rates": list(FORMULA_SWEEP),
                  "formula_sweep_note": "[our choice] first-event and stop years from the formula only (no "
                                        "simulation), to show the dependence on g",
                  "years": "n = 0, 1, ...; f_n = (1 + g)^n; stop at the first year failing the 1.5 pu check "
                           "(reported, not simulated)",
                  "first_event_year_formula": "n = ceil(ln f* / ln(1 + g))",
                  "per_year": "event DT-days at 98 / 120 / 140 degC, loss of life (mean and max h per DT-day, "
                              "worst DT's annual h), DT-days with K_hs > 1.0 pu, 1.5 pu check",
                  "param_sets": list(GROWTH_SETS), "ambient_shifts_k": list(AMBIENT_SHIFTS_K)},
        "part3": {
            "alert_scale_rule": f"largest multiple of {ALERT_GRID} passing the 1.5 pu check",
            "alert_scale_f": f_alert,
            "event": "test-origin DT-day (origins 2024-05-01..2024-12-30, 244 days) whose scaled reference "
                     "theta_h exceeds 98 degC at any sub-step (v2 definition, run_layer3_thermal cmd_reference)",
            "gate": f"alert metrics only if the main-set event count >= {EVENT_GATE} DT-days; else count only",
            "primary": "main parameter set, 98 degC; table_e1 and 120 / 140 degC are secondary (reported, "
                       "gated the same way on their own counts)",
            "forecasters": {
                "persistence": "K_p(D-1) of the scaled data",
                "seasonal_naive": "K_p(D-7) of the scaled data (previous week)",
                "lstm": "residual LSTM retrained on the scaled data with the frozen v2 size "
                        f"({cfg['lstm']['variant']} {cfg['lstm']['layers']}x{cfg['lstm']['units']}, "
                        "config/layer3_thermal_params_v2.yaml via frozen()), temperature input, the v2 test "
                        "protocol: origins 2024-05-01..2024-12-30, monthly retrain at the first origin, seeds "
                        f"{list(F.SEEDS)}; primary = seed-mean forecast, per-seed results also reported"},
            "alert": "a DT-day is alerted if the forecast trajectory (forecast K_p through the same parameter "
                     "set, from the scaled reference state at 00:00, actual ambient) exceeds the threshold at "
                     "any sub-step",
            "metrics": "evaluate.event_metrics: detected, forecast-only DT-days, lead time (issue 00:00 to the "
                       "reference's first crossing), crossing-time error; precision tp/(tp+fp) and recall "
                       "tp/events with Wilson 95 % intervals (evaluate.wilson)",
        },
        "part4": {
            "event": f"test-origin DT-day of the UNSCALED v2 data with K_hs = max_p K_p > {RATED_PU} pu at any "
                     "15-min step (metered current / i_rated_a); first crossing = start of the first such step",
            "threshold_source": "nameplate rating (K = 1), not chosen from data (decision D3)",
            "forecasters": "persistence, seasonal_naive and the frozen v2 test LSTM forecasts "
                           "(results/layer3_v2/thermal/forecasts_test.npz: lstm seed-mean, its three seeds, "
                           "lstm_no_temp), read only; these are the forecasts of the v2 test run itself, so no "
                           "retraining is needed (deviation from the task text, stated in the report)",
            "alert": f"forecast K_hs > {RATED_PU} pu at any step of the day",
            "gate": f"precision / recall only if >= {EVENT_GATE} event DT-days; counts also for 2024 "
                    "(without 2024-01-01)",
            "metrics": "as part 3 (evaluate.event_metrics, Wilson 95 %)",
        },
        "scoring_code": "scripts/revision_e2_thermal.py (this commit)",
    }
    _write(PREREG, d)
    print(json.dumps({"f_alert": f_alert, "kp_max": kp, "true_max": tr}, indent=1))
    return 0


def cmd_limits(args) -> int:
    pre = _prereg()
    t0 = time.perf_counter()
    m = thermal_helpers()
    check_ambient_file()
    inp = load_inputs(m)
    keep = _keep(inp)
    kp, tr = k_max(inp), true_loading_max()
    assert abs(kp - pre["limit_check"]["metered_kp_max_pu"]) < 1e-12
    # unscaled sanity: must reproduce the frozen v2 reference (0 events, peak 78.35 degC)
    base = run_many(inp, [(ps, 1.0, 0.0) for ps in T.PARAM_SETS], keep)
    br = multisection(inp, list(BISECT_SETS), keep)
    rows = []
    at = run_many(inp, [(s[0], br[s]["f_hi_event"], s[1]) for s in BISECT_SETS], keep)
    for s, a in zip(BISECT_SETS, at):
        f = br[s]["f_hi_event"]
        rows.append({"param_set": s[0], "ambient_shift_k": s[1], **br[s], "f_star": round(f, 4),
                     "kp_max_at_f_star_pu": f * kp, "true_loading_at_f_star_pu": f * tr,
                     "f_star_over_f_1p5_metered": f / (LIMIT_PU / kp),
                     "at_f_star": a})
    # where the first event falls (DT and day) for the main set as is
    f_main = br[("main", 0.0)]["f_hi_event"]
    sc = scaled_inputs(inp, f_main)
    r = T.reference_run(T.dt_params(inp["dts"], "main"), sc["k"], sc["ta"])
    ds = T.day_summary(r)
    ev = ~np.isnan(ds["first_cross_min"][98.0]) & keep[:, None]
    first_events = [{"dt": inp["names"][j], "day": str(inp["days"][i].date()),
                     "first_cross_min": float(ds["first_cross_min"][98.0][i, j]),
                     "theta_h_max_c": float(ds["theta_h_max"][i, j])} for i, j in zip(*np.nonzero(ev))]
    out = {"definition": pre["part1"], "metered_kp_max_pu": kp, "true_loading_max_pu": tr,
           "f_1p5_pu_metered": LIMIT_PU / kp, "f_1p5_pu_true": LIMIT_PU / tr,
           "unscaled_check": dict(zip(T.PARAM_SETS, base)),
           "f_star": rows, "first_event_main_as_is": first_events,
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write(PART_FILES["limits"], out)
    print(json.dumps({r_["param_set"] + f"+{r_['ambient_shift_k']:g}K": r_["f_star"] for r_ in rows}))
    return 0


def cmd_growth(args) -> int:
    pre = _prereg()
    t0 = time.perf_counter()
    lim = _read(PART_FILES["limits"])
    m = thermal_helpers()
    check_ambient_file()
    inp = load_inputs(m)
    keep = _keep(inp)
    kp, tr = k_max(inp), true_loading_max()
    fstar = {(r["param_set"], r["ambient_shift_k"]): r["f_hi_event"] for r in lim["f_star"]}
    kh_day = T.per_day(T.k_hs(inp["k"])).max(axis=1)[keep]                 # [day, DT] daily max K_hs
    curves = {}
    for name, g in pre["part2"]["growth_rates"].items():
        rate = g["rate"]
        years = growth_years(rate, kp, tr)
        sim = [y for y in years if y["within_1p5_pu"]]
        scen = [(ps, y["f"], sh) for y in sim for sh in AMBIENT_SHIFTS_K for ps in GROWTH_SETS]
        res = run_many(inp, scen, keep)
        it = iter(res)
        for y in sim:
            y["dt_days_k_hs_over_1pu"] = int((kh_day * y["f"] > RATED_PU).sum())
            for sh in AMBIENT_SHIFTS_K:
                for ps in GROWTH_SETS:
                    y[f"{ps}_ambient+{sh:g}K"] = next(it)
        first = {f"{ps}_ambient+{sh:g}K": {
            "formula_year": first_event_year(fstar[(ps, sh)], rate),
            "curve_year": next((y["year"] for y in sim if y[f"{ps}_ambient+{sh:g}K"]["event_dt_days"]["98"] > 0),
                               None)}
            for ps in GROWTH_SETS for sh in AMBIENT_SHIFTS_K}
        curves[name] = {"rate": rate, "source": g["source"], "years": years, "first_98c_event_year": first,
                        "stop_year_over_1p5_pu": years[-1]["year"]}
        print(name, rate, {k: v for k, v in first.items()}, "stop", years[-1]["year"], flush=True)
    lim_f = min(LIMIT_PU / kp, LIMIT_PU / tr)
    sweep = {f"{g:.2f}": {"first_event_year_main_as_is": first_event_year(fstar[("main", 0.0)], g),
                          "first_event_year_main_plus2K": first_event_year(fstar[("main", 2.0)], g),
                          "first_year_over_1p5_pu": first_year_over(lim_f, g)}
             for g in pre["part2"]["formula_sweep_rates"]}
    out = {"definition": pre["part2"], "f_star_used": {f"{k[0]}+{k[1]:g}K": v for k, v in fstar.items()},
           "curves": curves, "formula_sweep": sweep, "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write(PART_FILES["growth"], out)
    return 0


def _scaled_reference(m, inp: dict, f: float, ps: str) -> dict:
    sc = scaled_inputs(inp, f)
    r = T.reference_run(T.dt_params(inp["dts"], ps), sc["k"], sc["ta"])
    return r


def _save_ref(ps: str, r: dict) -> None:
    arrays = {k: v for k, v in r.items() if k != "cross_min"}
    arrays.update({f"cross_min_{int(t)}": v for t, v in r["cross_min"].items()})
    np.savez_compressed(str(REF_SCALED).format(ps=ps), **arrays)


def _load_ref(ps: str) -> dict:
    z = np.load(str(REF_SCALED).format(ps=ps))
    r = {k: z[k] for k in ("theta_h_end", "theta_h_max", "lol_h", "theta_o", "dh1", "dh2")}
    r["cross_min"] = {t: z[f"cross_min_{int(t)}"] for t in T.THRESHOLDS_C}
    return r


def cmd_count(args) -> int:
    pre = _prereg()
    t0 = time.perf_counter()
    f = pre["part3"]["alert_scale_f"]
    m = thermal_helpers()
    check_ambient_file()
    inp = load_inputs(m)
    origins = m.origin_days(inp, F.TEST_ORIGINS)
    sc = scaled_inputs(inp, f)
    keep = _keep(inp)
    out = {"alert_scale_f": f, "kp_max_at_f_pu": k_max(sc), "true_loading_at_f_pu": f * true_loading_max(),
           "test_origins": [str(inp["days"][origins[0]].date()), str(inp["days"][origins[-1]].date())],
           "n_origins": int(len(origins)), "gate_dt_days": EVENT_GATE, "sets": {}}
    for ps in T.PARAM_SETS:
        r = _scaled_reference(m, inp, f, ps)
        _save_ref(ps, r)
        ds = T.day_summary(r)
        row = {}
        for thr in T.THRESHOLDS_C:
            fc = ds["first_cross_min"][thr]
            row[str(int(thr))] = {"test_origins": int((~np.isnan(fc[origins])).sum()),
                                  "year_2024": int((~np.isnan(fc[keep])).sum()),
                                  "test_origins_per_dt": per_dt_counts(fc[origins], inp["names"])}
        row["theta_h_max_c"] = float(r["theta_h_max"][np.repeat(keep, T.STEPS_PER_DAY)].max())
        row["lol_mean_h_per_dt_day_test"] = float(ds["lol_h"][origins].mean())
        out["sets"][ps] = row
    n_main = out["sets"]["main"]["98"]["test_origins"]
    out["gate_passed_main_98"] = bool(n_main >= EVENT_GATE)
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    _write(PART_FILES["count"], out)
    print(json.dumps({ps: {t: v["test_origins"] for t, v in out["sets"][ps].items() if isinstance(v, dict)}
                      for ps in T.PARAM_SETS}), "gate", out["gate_passed_main_98"])
    return 0


def cmd_lstm(args) -> int:
    """Residual LSTM retrained on the scaled data: the v2 cmd_test protocol for the 'lstm' model."""
    pre = _prereg()
    cnt = _read(PART_FILES["count"])
    if not cnt["gate_passed_main_98"] and not args.descriptive:
        print("STOP: gate not passed (count only); no LSTM retrain")
        return 1
    if FC_SCALED.exists():
        print(f"STOP: {FC_SCALED.name} exists; the scaled LSTM run is done once")
        return 1
    t0 = time.perf_counter()
    f = pre["part3"]["alert_scale_f"]
    m = thermal_helpers()
    cfg = m.frozen()["lstm"]
    inp = scaled_inputs(load_inputs(m), f)
    origins = m.origin_days(inp, F.TEST_ORIGINS)
    o_days = inp["days"][origins]
    kd = F.daily_series(inp["k"])
    lstm = {s: np.full((len(origins), F.HORIZON, kd.shape[2]), np.nan) for s in F.SEEDS}
    rounds = {}
    for month in sorted(set(o_days.month)):
        sel = np.flatnonzero(o_days.month == month)
        first = o_days[sel[0]]
        rnd = F.training_round(first)
        fi = m.forecast_inputs(inp, temp=True, rnd=rnd)
        win = F.Windows(fi["feats"], fi["kd"], m._device(), variant=cfg["variant"])
        fcs, logs = m.train_seeds(win, fi, inp, rnd, cfg["layers"], cfg["units"], origins[sel],
                                  f"lstm x{f} {first:%Y-%m} {cfg['variant']} {cfg['layers']}x{cfg['units']}")
        for s in F.SEEDS:
            lstm[s][sel] = fcs[s]
        rounds[f"{first:%Y-%m}"] = {"first_origin": str(first.date()), "last_origin": str(o_days[sel[-1]].date()),
                                    "origins": int(len(sel)), "temperature_stats": fi["temp_stats"],
                                    "train_target_days": [str(rnd[0][0].date()), str(rnd[0][1].date())],
                                    "early_stopping_days": [str(rnd[1][0].date()), str(rnd[1][1].date())],
                                    "seeds": {str(s): {k: logs[s][k] for k in m.SEED_KEYS} for s in F.SEEDS}}
        del win
    fc = {"lstm": np.mean([lstm[s] for s in F.SEEDS], axis=0), **{f"lstm_seed_{s}": lstm[s] for s in F.SEEDS}}
    bad = [k for k, v in fc.items() if np.isnan(v).any()]
    if bad:
        print(f"STOP: NaN forecasts {bad}")
        return 1
    np.savez_compressed(FC_SCALED, origins=origins, scale=f, **fc)
    diverged = [f"{r} seed {s}" for r, v in rounds.items() for s, x in v["seeds"].items()
                if not np.isfinite(x["best_val_mse"])]
    out = {"alert_scale_f": f, "frozen": cfg, "device": str(m._device()), "rounds": rounds,
           "diverged_seeds": diverged, "elapsed_s": round(time.perf_counter() - t0, 1)}
    if not cnt["gate_passed_main_98"]:
        out["label"] = DESCRIPTIVE_LABEL
    _write(PART_FILES["lstm_desc" if not cnt["gate_passed_main_98"] else "lstm"], out)
    print(f"scaled LSTM done: {len(origins)} origins, {out['elapsed_s']} s")
    return 0


def _forecast_day_summary(m, fc: np.ndarray, origins: np.ndarray, inp: dict, ref: dict, ps: str) -> tuple[dict, np.ndarray]:
    r = m.thermal_from_forecast(fc, origins, inp, ref, ps)
    n_dt = r["theta_h_end"].shape[-1]
    flat = {k: r[k].reshape(-1, n_dt) for k in ("theta_h_max", "lol_h")}
    flat["cross_min"] = {t: c.reshape(-1, n_dt) for t, c in r["cross_min"].items()}
    return T.day_summary(flat), r["theta_h_end"]


def cmd_score(args) -> int:
    pre = _prereg()
    cnt = _read(PART_FILES["count"])
    if not cnt["gate_passed_main_98"] and not args.descriptive:
        print("STOP: gate not passed; part 3 reports the count only")
        return 1
    t0 = time.perf_counter()
    f = pre["part3"]["alert_scale_f"]
    m = thermal_helpers()
    inp = scaled_inputs(load_inputs(m), f)
    z = np.load(FC_SCALED)
    origins = z["origins"]
    assert float(z["scale"]) == f
    kd = F.daily_series(inp["k"])
    fcs = {"persistence": F.persistence(kd, origins), "seasonal_naive": F.seasonal_naive(kd, origins),
           "lstm": z["lstm"], **{f"lstm_seed_{s}": z[f"lstm_seed_{s}"] for s in F.SEEDS}}
    out = {"alert_scale_f": f, "n_origins": int(len(origins)), "sets": {}}
    for ps in T.PARAM_SETS:
        ref = _load_ref(ps)
        ref_day = T.day_summary(ref)
        ref_th = T.per_day(ref["theta_h_end"])[origins]
        res = {}
        for name, fc in fcs.items():
            ds, th = _forecast_day_summary(m, fc, origins, inp, ref, ps)
            res[name] = {"events": {str(int(t)): alert_metrics(ds["first_cross_min"][t],
                                                               ref_day["first_cross_min"][t][origins])
                                    for t in T.THRESHOLDS_C},
                         "hot_spot_rmse_all_96_k": float(np.sqrt(np.mean((th - ref_th) ** 2)))}
        out["sets"][ps] = res
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    if not cnt["gate_passed_main_98"]:
        out["label"] = DESCRIPTIVE_LABEL
    _write(PART_FILES["score_desc" if not cnt["gate_passed_main_98"] else "score"], out)
    for ps in T.PARAM_SETS:
        print(ps, {n: (r["events"]["98"]["detected"], r["events"]["98"]["forecast_only_dt_days"])
                   for n, r in out["sets"][ps].items()})
    return 0


def cmd_d3(args) -> int:
    pre = _prereg()
    t0 = time.perf_counter()
    m = thermal_helpers()
    inp = load_inputs(m)                                                   # UNSCALED
    names = inp["names"]
    keep = _keep(inp)
    kd = F.daily_series(inp["k"])
    z = np.load(V2_FORECASTS)
    origins = z["origins"]
    assert np.array_equal(origins, m.origin_days(inp, F.TEST_ORIGINS))
    # the frozen persistence / seasonal-naive forecasts are the same arrays as recomputed here
    assert np.array_equal(z["persistence"], F.persistence(kd, origins))
    assert np.array_equal(z["seasonal_naive"], F.seasonal_naive(kd, origins))
    ref_first = rated_first_cross_min(kd)                                  # [day, DT]
    models = ["persistence", "seasonal_naive", "lstm"] + [f"lstm_seed_{s}" for s in F.SEEDS] + ["lstm_no_temp"]
    res = {}
    for name in models:
        fc_first = rated_first_cross_min(z[name])
        res[name] = alert_metrics(fc_first, ref_first[origins])
    kh = T.k_hs(inp["k"])
    out = {"definition": pre["part4"],
           "events_test_origins": int((~np.isnan(ref_first[origins])).sum()),
           "events_year_2024": int((~np.isnan(ref_first[keep])).sum()),
           "events_test_origins_per_dt": per_dt_counts(ref_first[origins], names),
           "events_year_2024_per_dt": per_dt_counts(ref_first[keep], names),
           "steps_over_1pu_year_2024": int((kh[np.repeat(keep, T.STEPS_PER_DAY)] > RATED_PU).sum()),
           "k_hs_max_pu": float(kh.max()),
           "n_origins": int(len(origins)), "gate_dt_days": EVENT_GATE,
           "gate_passed": bool((~np.isnan(ref_first[origins])).sum() >= EVENT_GATE),
           "models": res, "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write(PART_FILES["d3"], out)
    print(json.dumps({"events_test": out["events_test_origins"], "events_2024": out["events_year_2024"],
                      "detected": {n: r["detected"] for n, r in res.items()},
                      "forecast_only": {n: r["forecast_only_dt_days"] for n, r in res.items()}}))
    return 0


def cmd_describe(args) -> int:
    """After results, descriptive: the dates, DTs and peaks of the few event DT-days (part 3 main set at
    the alert scale, part 4 rated-load exceedances), so the report can say when they occur."""
    m = thermal_helpers()
    inp = load_inputs(m)
    names, days = inp["names"], inp["days"]
    origins = m.origin_days(inp, F.TEST_ORIGINS)
    out = {"label": "after results, descriptive"}
    f = _prereg()["part3"]["alert_scale_f"]
    ref = _load_ref("main")
    ds = T.day_summary(ref)
    fc98 = ds["first_cross_min"][98.0]
    ta_day = T.per_day(inp["ta"]).max(axis=1)
    kh_day = T.per_day(T.k_hs(inp["k"])).max(axis=1)
    out["part3_main_98c_events_at_alert_scale"] = [
        {"day": str(days[i].date()), "dt": names[j], "first_cross_hhmm": f"{int(fc98[i, j]) // 60:02d}:{int(fc98[i, j]) % 60:02d}",
         "theta_h_max_c": float(ds["theta_h_max"][i, j]), "lol_h": float(ds["lol_h"][i, j]),
         "ambient_max_c": float(ta_day[i]), "k_hs_max_scaled_pu": float(kh_day[i, j] * f)}
        for i, j in zip(*np.nonzero(~np.isnan(fc98))) if i in set(origins.tolist())]
    kd = F.daily_series(inp["k"])
    rf = rated_first_cross_min(kd)
    rf[~_keep(inp)] = np.nan                                               # 2024 without the warm-up day
    assert np.flatnonzero(~np.isnan(rf).all(axis=1)).min() >= 7            # day - 7 exists for every event
    out["part4_rated_load_events"] = [
        {"day": str(days[i].date()), "dt": names[j], "first_step_hhmm": f"{int(rf[i, j]) // 60:02d}:{int(rf[i, j]) % 60:02d}",
         "k_hs_max_pu": float(kh_day[i, j]), "ambient_max_c": float(ta_day[i]),
         "k_hs_max_previous_day_pu": float(kh_day[i - 1, j]), "k_hs_max_day_minus_7_pu": float(kh_day[i - 7, j])}
        for i, j in zip(*np.nonzero(~np.isnan(rf)))]
    _write(PART_FILES["describe"], out)
    print(json.dumps(out, indent=1))
    return 0


CARRYOVER_MIN = 15.0     # an event whose reference first crossing is in the first 15-min step of the day


def split_carryover(fc_first: np.ndarray, ref_first: np.ndarray, cut: float = CARRYOVER_MIN) -> dict:
    """Events split by when the reference first crosses: in the first step of the day (the hot spot is
    already near or above the threshold at 00:00, carried over from the previous evening) or later.
    Detected = forecast also crosses that DT-day (as evaluate.event_metrics)."""
    ev = ~np.isnan(ref_first)
    fc = ~np.isnan(fc_first)
    early = ev & (ref_first < cut)
    late = ev & (ref_first >= cut)
    return {"events_first_step": int(early.sum()), "detected_first_step": int((early & fc).sum()),
            "events_later_in_day": int(late.sum()), "detected_later_in_day": int((late & fc).sum())}


def cmd_carryover(args) -> int:
    """After results, descriptive: how many part 3 events (and their detections) start in the first
    15-min step of the day, where the forecast trajectory starts from the scaled reference state at
    00:00 and so inherits a hot spot that is already high."""
    pre = _prereg()
    f = pre["part3"]["alert_scale_f"]
    m = thermal_helpers()
    inp = scaled_inputs(load_inputs(m), f)
    z = np.load(FC_SCALED)
    origins = z["origins"]
    assert float(z["scale"]) == f
    kd = F.daily_series(inp["k"])
    fcs = {"persistence": F.persistence(kd, origins), "seasonal_naive": F.seasonal_naive(kd, origins),
           "lstm": z["lstm"]}
    out = {"label": "after results, descriptive", "alert_scale_f": f, "first_step_cut_min": CARRYOVER_MIN,
           "sets": {}}
    for ps in T.PARAM_SETS:
        ref = _load_ref(ps)
        ref_first = T.day_summary(ref)["first_cross_min"][98.0][origins]
        res = {}
        for name, fc in fcs.items():
            ds, _ = _forecast_day_summary(m, fc, origins, inp, ref, ps)
            res[name] = split_carryover(ds["first_cross_min"][98.0], ref_first)
        out["sets"][ps] = res
    _write(PART_FILES["carryover"], out)
    print(json.dumps(out["sets"]))
    return 0


def _get(d: dict, path: str):
    for k in path.split("."):
        d = d[int(k)] if isinstance(d, list) else d[k]
    return d


def cmd_collect(args) -> int:
    """results.json: headline numbers, each with the part file and key it comes from."""
    parts = {k: _read(p) for k, p in PART_FILES.items() if p.exists()}
    rel = {k: str(p.relative_to(ROOT)).replace("\\", "/") for k, p in PART_FILES.items() if p.exists()}
    head = []

    def add(name, part, key, value=None):
        if part in parts:
            head.append({"name": name, "value": _get(parts[part], key) if value is None else value,
                         "source": f"{rel[part]} {key}"})
    lim = parts.get("limits")
    if lim:
        for i, r in enumerate(lim["f_star"]):
            add(f"f* first 98 degC DT-day, {r['param_set']} ambient +{r['ambient_shift_k']:g} K", "limits",
                f"f_star.{i}.f_hi_event")
            add(f"K_p max at f*, {r['param_set']} ambient +{r['ambient_shift_k']:g} K", "limits",
                f"f_star.{i}.kp_max_at_f_star_pu")
        add("factor at which metered K_p max reaches 1.5 pu", "limits", "f_1p5_pu_metered")
        add("factor at which true loading max reaches 1.5 pu", "limits", "f_1p5_pu_true")
    gr = parts.get("growth")
    if gr:
        for name, c in gr["curves"].items():
            add(f"growth rate {name}", "growth", f"curves.{name}.rate")
            for k in c["first_98c_event_year"]:
                add(f"first 98 degC event year, {name}, {k}", "growth", f"curves.{name}.first_98c_event_year.{k}.curve_year")
            add(f"first year over 1.5 pu, {name}", "growth", f"curves.{name}.stop_year_over_1p5_pu")
    add("alert scale f", "count", "alert_scale_f")
    add("main-set 98 degC event DT-days at the alert scale (test origins)", "count", "sets.main.98.test_origins")
    add("table_e1 98 degC event DT-days at the alert scale (test origins)", "count", "sets.table_e1.98.test_origins")
    add("part 3 gate passed (main, 98 degC, >= 20)", "count", "gate_passed_main_98")
    add("rated-load (K_hs > 1.0 pu) event DT-days, test origins", "d3", "events_test_origins")
    add("rated-load event DT-days, 2024 without 2024-01-01", "d3", "events_year_2024")
    add("part 4 gate passed (>= 20)", "d3", "gate_passed")
    for mdl in ("persistence", "seasonal_naive", "lstm"):
        add(f"rated-load events detected by {mdl}", "d3", f"models.{mdl}.detected")
        add(f"rated-load forecast-only DT-days, {mdl}", "d3", f"models.{mdl}.forecast_only_dt_days")
    sd = parts.get("score_desc")
    if sd:
        for ps in sd["sets"]:
            for mdl in ("persistence", "seasonal_naive", "lstm"):
                e = sd["sets"][ps][mdl]["events"]["98"]
                add(f"[descriptive] {ps} 98 degC detected / events, {mdl}", "score_desc",
                    f"sets.{ps}.{mdl}.events.98.detected")
                add(f"[descriptive] {ps} 98 degC forecast-only DT-days, {mdl}", "score_desc",
                    f"sets.{ps}.{mdl}.events.98.forecast_only_dt_days")
                if "precision" in e:
                    add(f"[descriptive] {ps} 98 degC precision, {mdl}", "score_desc", f"sets.{ps}.{mdl}.events.98.precision")
                    add(f"[descriptive] {ps} 98 degC recall, {mdl}", "score_desc", f"sets.{ps}.{mdl}.events.98.recall")
    if sd:
        for ps in sd["sets"]:
            for mdl in ("persistence", "seasonal_naive", "lstm"):
                add(f"[descriptive] {ps} 98 degC lead time median h, {mdl}", "score_desc",
                    f"sets.{ps}.{mdl}.events.98.lead_time_h.median")
    co = parts.get("carryover")
    if co:
        for ps in co["sets"]:
            for mdl in ("persistence", "seasonal_naive", "lstm"):
                for k in ("events_later_in_day", "detected_later_in_day"):
                    add(f"[descriptive] {ps} 98 degC {k}, {mdl}", "carryover", f"sets.{ps}.{mdl}.{k}")
    _write(RESULTS, {"experiment": "E2", "files": rel, "headline": head})
    print("collected", list(parts), len(head), "headline values")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("--force", action="store_true")
    r.set_defaults(fn=cmd_register)
    for name, fn in (("limits", cmd_limits), ("growth", cmd_growth), ("count", cmd_count), ("lstm", cmd_lstm),
                     ("score", cmd_score), ("d3", cmd_d3), ("describe", cmd_describe), ("carryover", cmd_carryover),
                     ("collect", cmd_collect)):
        sp = sub.add_parser(name)
        sp.set_defaults(fn=fn)
        if name in ("lstm", "score"):
            sp.add_argument("--descriptive", action="store_true",
                            help="run although the pre-registered gate failed; outputs labelled descriptive")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
