"""Paper revision F5b (round 2 of F5; reviewer comment 2; shortcomings S6, S7): more ERA5 weather years.

Round 1 (results/revision/f5/report.md, tag revision-f5-cp1 .. cp2) FAILED its gate: the pooled 2015-2023
main-set 98 degC event count at the alert scale f = 1.387 was 16 (< 20), so no forecaster was scored.
Round 2 is an extension designed AFTER the round-1 results were seen.  Round 1 stays the result of record.

Same pipeline, event definition, alert scale, gate and forecasters as round 1; the only new input is a
NEW sealed set of ERA5 weather years (chosen by a rule fixed before they were downloaded,
results/revision/f5b/solution_log.md) at the same grid point, processed identically.

Commands (from the worktree root)::

    python scripts/revision_f5b_thermal_years.py dev        # [heavy] development runs on the seen years
    python scripts/revision_f5b_thermal_years.py cause      # cause analysis (light; files only)
    python scripts/revision_f5b_thermal_years.py design     # weather-year rule -> design_years.json
    python scripts/revision_f5b_thermal_years.py download   # ERA5 point time series for the chosen years
    python scripts/revision_f5b_thermal_years.py convert    # new years on the 2024 calendar + checks
    python scripts/revision_f5b_thermal_years.py register   # preregistration.json (cp1)
    python scripts/revision_f5b_thermal_years.py run        # [heavy] counts, gate, scoring once
    python scripts/revision_f5b_thermal_years.py g11        # [heavy] G11 sweeps on the sealed years (counts)
    python scripts/revision_f5b_thermal_years.py collect    # results.json

Writes only to results/revision/f5b/ and data/era5_years_f5b/.  Frozen engine files and round-1 files
are not edited; the round-1 scripts are imported as modules and used unchanged.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.analytics import evaluate as V  # noqa: E402
from src.analytics import forecast as F  # noqa: E402
from src.analytics import thermal as T  # noqa: E402
from src.revision import f5b_design as D  # noqa: E402

OUT = ROOT / "results" / "revision" / "f5b"
R1 = ROOT / "results" / "revision" / "f5"
DATA = ROOT / "data" / "era5_years_f5b"
TS_DIR = DATA / "timeseries"

DEV_JSON = OUT / "dev_sweep.json"
DEV_NPZ = OUT / "dev_theta_h_max.npz"              # git-ignored
CAUSE_JSON = OUT / "cause_analysis.json"
DESIGN_JSON = OUT / "design_years.json"
META_JSON = OUT / "era5_years_f5b_meta.json"
VALID_JSON = OUT / "era5_f5b_validation.json"
PREREG = OUT / "preregistration.json"
OPENED = OUT / "labels_opened.json"
SCORED = OUT / "scored_once.json"
COUNTS = OUT / "part1_counts.json"
SWEEP = OUT / "part1_g11_sweeps.json"
SCORES = OUT / "part2_scores.json"
RESULTS = OUT / "results.json"
DAYCROSS = OUT / "daycross_{year}.npz"             # git-ignored

# ---------------------------------------------------------------------------------------------
# Constants carried over from round 1 unchanged (asserted equal to the round-1 module at run time)
# ---------------------------------------------------------------------------------------------
DEV_YEARS = tuple(range(2015, 2024))               # round-1 sealed set: seen (counts only), development now
REPRO_YEAR = 2024
ALERT_SCALE_F = 1.387
EVENT_GATE = 20
CARRYOVER_CUT_MIN = 15.0
PRIMARY_SET, PRIMARY_THR = "main", 98.0

# Development sweep (round 2, design only) [our choice]
DEV_SHIFTS_K = (-3.0, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0)
CEILING_AMBIENTS_C = (30.0, 32.0, 35.0, 38.0, 40.0, 42.0, 44.0, 45.0, 46.46)

# Weather-year rule (solution_log.md section 3) [our choice, stated before any download]
RULE_PROB = 0.95
RULE_ALLOWANCE_K = -1.0                            # older years modelled as 1 K cooler on every step
RULE_DRAWS = 200_000
RULE_STREAM = "revision.f5b.design-year-bootstrap"
RULE_LAST_YEAR = 2014                              # contiguous block ending the year before the round-1 set
RULE_FIRST_ALLOWED = 1979                          # [our choice] floor; ERA5 back extension not used
VALIDATION_YEAR = 2015                             # overlap year: re-derived from the new file, compared


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def r1_module():
    return _load("revision_f5_thermal_years_f5b", ROOT / "scripts" / "revision_f5_thermal_years.py")


def r1_era5_module():
    return _load("revision_f5_era5_years_f5b", ROOT / "scripts" / "revision_f5_era5_years.py")


def e2_module():
    return _load("revision_e2_thermal_f5b", ROOT / "scripts" / "revision_e2_thermal.py")


def helpers(e2):
    m = e2.thermal_helpers()
    m.OUT = OUT
    m.SUMMARY = OUT / "helpers_summary_unused.json"
    m.FORECASTS_TEST = OUT / "helpers_forecasts_unused.npz"
    return m


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8", newline="\n")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _git(*a: str) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _setup():
    e2 = e2_module()
    m = helpers(e2)
    inp = e2.load_inputs(m)
    origins = m.origin_days(inp, F.TEST_ORIGINS)
    assert len(origins) == 244
    return e2, m, inp, origins


def _origin_dates(inp, origins) -> list[str]:
    return [inp["days"][d].strftime("%m-%d") for d in origins]


def _event_list(fc: np.ndarray, dates: list[str], names: list[str]) -> list[dict]:
    out = []
    for d, j in zip(*np.nonzero(~np.isnan(fc))):
        out.append({"date": dates[d], "dt": names[j], "first_cross_h": round(float(fc[d, j]) / 60.0, 3)})
    return out


# ---------------------------------------------------------------------------------------------
# dev: development runs on the seen weather years (counts only; no forecaster)
# ---------------------------------------------------------------------------------------------

def cmd_dev(args) -> int:
    """Development evidence for the design (round-1 weather years 2015-2023, whose counts were seen in
    round 1, and 2024, E2's year).  Main set at f = 1.387: (a) events per year for constant ambient
    shifts (how a cooler or warmer year changes the count); (b) theta_h max of every test-origin DT-day
    (margins below 98 degC); (c) the load-only rise (ambient 0) and the ceiling of events that any
    weather year with ambient <= C could produce; (d) the linearity check behind (a) and (c)."""
    t0 = time.perf_counter()
    r1 = r1_module()
    e2, m, inp, origins = _setup()
    dates = _origin_dates(inp, origins)
    names = list(inp["names"])
    f = ALERT_SCALE_F
    out = {"label": "round 2 development data: weather years already run in round 1 (counts seen) and 2024 "
                    "(E2's year); no forecaster result is used or computed",
           "alert_scale_f": f, "set": PRIMARY_SET, "threshold_c": PRIMARY_THR, "shifts_k": list(DEV_SHIFTS_K),
           "years": {}}
    npz = {}
    r1c = _read(R1 / "part1_counts.json")
    for y in (REPRO_YEAR,) + DEV_YEARS:
        yi = r1.year_inputs(inp, r1.year_ambient(y, inp["idx"]), 1.0)
        scen = [(PRIMARY_SET, f, s) for s in DEV_SHIFTS_K]
        ds = e2.run_columns(yi, scen)
        row = {}
        for j, s in enumerate(DEV_SHIFTS_K):
            fc = ds["first_cross_min"][PRIMARY_THR][origins, j, :]
            ev = ~np.isnan(fc)
            row[f"{s:g}"] = {"events": int(ev.sum()), "events_start_after_15min": int((ev & (fc >= 15.0)).sum()),
                             "distinct_days": int(ev.any(axis=1).sum()), "events_list": _event_list(fc, dates, names)}
        j0 = DEV_SHIFTS_K.index(0.0)
        th = ds["theta_h_max"][origins, j0, :]
        npz[f"theta_h_max_{y}"] = th
        # exactness of the shift for the frozen model: theta_h max(shift) - theta_h max(0) == shift
        lin = max(float(np.abs(ds["theta_h_max"][origins, j, :] - th - s).max())
                  for j, s in enumerate(DEV_SHIFTS_K))
        margin = PRIMARY_THR - th
        row["theta_h_max_test_c"] = float(th.max())
        row["linearity_max_abs_dev_k"] = lin
        row["near_misses_dt_days"] = {f"within_{w:g}K": int(((margin > 0) & (margin <= w)).sum())
                                      for w in (0.5, 1.0, 2.0, 3.0, 5.0)}
        row["equals_round1_count_at_shift_0"] = bool(
            row["0"]["events"] == r1c["years"][str(y)][PRIMARY_SET]["98"]["test_origins"])
        out["years"][str(y)] = row
        print(y, {k: v["events"] for k, v in row.items() if isinstance(v, dict) and "events" in v}, flush=True)
    # load-only rise (ambient 0): R_max per test-origin DT-day, both sets
    zero = dict(inp)
    zero["k"] = inp["k"]
    zero["ta"] = np.zeros_like(inp["ta"])
    dsz = e2.run_columns(zero, [(ps, f, 0.0) for ps in T.PARAM_SETS])
    out["load_only_rise"] = {}
    for j, ps in enumerate(T.PARAM_SETS):
        rmax = dsz["theta_h_max"][origins, j, :]
        npz[f"rise_max_{ps}"] = rmax
        order = np.dstack(np.unravel_index(np.argsort(-rmax, axis=None), rmax.shape))[0][:25]
        out["load_only_rise"][ps] = {
            "rise_max_k": float(rmax.max()),
            "ceiling_constant_ambient": D.ceiling_counts(rmax, CEILING_AMBIENTS_C, PRIMARY_THR),
            "top25_dt_days": [{"date": dates[d], "dt": names[k], "rise_max_k": round(float(rmax[d, k]), 3),
                               "ambient_needed_c": round(PRIMARY_THR - float(rmax[d, k]), 3)} for d, k in order]}
    # decomposition check on 2024: theta_h max(2024) <= max ambient so far + R_max  (bound holds per DT-day)
    ta24 = inp["ta"]
    run_max = np.maximum.accumulate(ta24).reshape(-1, T.STEPS_PER_DAY).max(axis=1)[origins]
    rm = npz[f"rise_max_{PRIMARY_SET}"]
    out["bound_check_2024"] = {"max_violation_k": float((npz[f"theta_h_max_{REPRO_YEAR}"]
                                                         - (run_max[:, None] + rm)).max()),
                               "rule": "theta_h max of a DT-day <= (largest ambient up to that day) + R_max"}
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    np.savez_compressed(DEV_NPZ, origins=origins, **npz)
    _write(DEV_JSON, out)
    print("dev done", out["elapsed_s"], "s")
    return 0


# ---------------------------------------------------------------------------------------------
# cause: per-year counts against temperature (files only)
# ---------------------------------------------------------------------------------------------

def _daily(df: pd.DataFrame) -> pd.DataFrame:
    t = df.set_index(pd.DatetimeIndex(df["timestamp"]))["t2m_c"]
    g = t.groupby(t.index.date)
    d = pd.DataFrame({"max": g.max(), "mean": g.mean()})
    d.index = pd.DatetimeIndex(d.index)
    d["evening"] = t[(t.index.hour >= 18)].groupby(t[(t.index.hour >= 18)].index.date).mean().to_numpy()
    return d


def _year_temp_stats(df: pd.DataFrame) -> dict:
    d = _daily(df)
    test = d[(d.index >= "2024-05-01") & (d.index <= "2024-12-30")]
    hot = d[(d.index.month >= 4) & (d.index.month <= 9)]
    last40 = hot.index[hot["max"] >= 40.0]
    jun = d[d.index.month == 6]
    return {"annual_max_c": round(float(d["max"].max()), 2),
            "test_window_max_c": round(float(test["max"].max()), 2),
            "days_max_ge_40c_test_window": int((test["max"] >= 40.0).sum()),
            "days_max_ge_42c_test_window": int((test["max"] >= 42.0).sum()),
            "days_max_ge_44c_test_window": int((test["max"] >= 44.0).sum()),
            "june_mean_c": round(float(jun["mean"].mean()), 2),
            "june_mean_daily_max_c": round(float(jun["max"].mean()), 2),
            "last_day_max_ge_40c_apr_sep": last40.max().strftime("%m-%d") if len(last40) else None,
            "jun13_evening_mean_c": round(float(d.loc["2024-06-13", "evening"]), 2),
            "jun13_max_c": round(float(d.loc["2024-06-13", "max"]), 2),
            "aug16_max_c": round(float(d.loc["2024-08-16", "max"]), 2),
            "jun13_18_mean_daily_max_c": round(float(d.loc["2024-06-13":"2024-06-18", "max"].mean()), 2)}


def cmd_cause(args) -> int:
    r1 = r1_module()
    ey = r1_era5_module()
    dev = _read(DEV_JSON)
    r1c = _read(R1 / "part1_counts.json")
    desc = _read(R1 / "descriptive_event_days.json")
    out = {"label": "round 2 cause analysis of the round-1 (f5) FAIL; inputs: round-1 committed results "
                    "(part1_counts.json, part1_f_sweep.json, descriptive_event_days.json), the 2015-2023 weather "
                    "files of round 1 and dev_sweep.json (development runs on the same, already-seen years)",
           "years": {}}
    for y in (REPRO_YEAR,) + DEV_YEARS:
        if y == REPRO_YEAR:
            df = pd.DataFrame({"timestamp": pd.read_parquet(T.ERA5_FILE)["timestamp"],
                               "t2m_c": pd.read_parquet(T.ERA5_FILE)["t2m_c"]})
        else:
            df = pd.read_parquet(ey.year_parquet(y))
        row = _year_temp_stats(df)
        c = r1c["years"][str(y)][PRIMARY_SET]["98"]
        row["main_98_events"] = c["test_origins"]
        row["main_98_events_start_after_15min"] = c["test_origins_start_after_15min"]
        row["table_e1_98_events"] = r1c["years"][str(y)]["table_e1"]["98"]["test_origins"]
        row["event_dates"] = [e["date_on_2024_calendar"] for e in desc["years"][str(y)]["events"]]
        row["events_without_aug16"] = sum(1 for e in desc["years"][str(y)]["events"]
                                          if e["date_on_2024_calendar"] != "08-16")
        out["years"][str(y)] = row
    ys = [str(y) for y in DEV_YEARS]
    cnt = [out["years"][y]["main_98_events"] for y in ys]
    cnt_wo = [out["years"][y]["events_without_aug16"] for y in ys]
    cnt_e1 = [out["years"][y]["table_e1_98_events"] for y in ys]
    keys = ("annual_max_c", "test_window_max_c", "days_max_ge_40c_test_window", "days_max_ge_42c_test_window",
            "june_mean_c", "june_mean_daily_max_c", "jun13_evening_mean_c", "jun13_18_mean_daily_max_c")
    def sp(target):
        return {k: {"rho": D.spearman([out["years"][y][k] for y in ys], target),
                    "p_exact_permutation_two_sided": D.spearman_perm_p([out["years"][y][k] for y in ys], target)}
                for k in keys}
    out["spearman_2015_2023_n9"] = {
        "note": "9 years, descriptive; p = exact two-sided permutation p-value (all 9! orderings); 16 August "
                "is an event in every year, so the counts with and without it have the same ranks",
        "main_98_events": sp(cnt), "main_98_events_without_aug16": sp(cnt_wo), "table_e1_98_events": sp(cnt_e1)}
    # how the counts depend on the weather: by calendar day, the share of the pooled events
    pooled_days = desc["pooled_2015_2023_by_calendar_day"]
    out["pooled_2015_2023_events_by_day"] = {d: v["n"] for d, v in pooled_days.items()}
    rise = dev["load_only_rise"][PRIMARY_SET]
    out["load_scarcity"] = {
        "what": "load-only rise R_max (ambient 0) of each test-origin DT-day at f = 1.387, main set; a DT-day "
                "can be an event in a weather year only if R_max > 98 - (largest ambient up to that day)",
        "rise_max_k": rise["rise_max_k"],
        "ceiling_constant_ambient": rise["ceiling_constant_ambient"],
        "top_dt_days": rise["top25_dt_days"][:12]}
    # per calendar day: the warmest ambient seen on that day or the day before in any of the ten years
    # 2015-2024 bounds the filtered ambient there, so R_max > 98 - that value is necessary for an event in
    # a year no warmer on that day than the warmest of the ten
    z = np.load(DEV_NPZ)
    rmax = z[f"rise_max_{PRIMARY_SET}"]
    dmax = []
    for y in (REPRO_YEAR,) + DEV_YEARS:
        df = (pd.read_parquet(T.ERA5_FILE) if y == REPRO_YEAR else pd.read_parquet(ey.year_parquet(y)))
        dd = _daily(df[["timestamp", "t2m_c"]])["max"].to_numpy()
        dmax.append(np.maximum(dd, np.concatenate([[dd[0]], dd[:-1]])))
    dmax = np.max(np.stack(dmax), axis=0)[z["origins"]]          # [244]
    feas = rmax > PRIMARY_THR - dmax[:, None]
    origins = z["origins"]
    names = T.dt_names()
    days24 = pd.date_range("2024-01-01", "2024-12-31", freq="D")
    dates = [days24[d].strftime("%m-%d") for d in origins]
    out["feasible_by_calendar_day"] = {
        "what": "test-origin DT-days with R_max > 98 - (warmest daily maximum on that calendar day or the day "
                "before, over the ten years 2015-2024); a necessary condition for an event in any weather year "
                "no warmer than the warmest of the ten on that day (bound; not every feasible DT-day becomes an "
                "event, because the filtered ambient at the crossing time is below the daily maximum)",
        "dt_days": int(feas.sum()), "distinct_days": int(feas.any(axis=1).sum()),
        "distinct_dts": int(feas.any(axis=0).sum()),
        "by_month": {str(mo): int(feas[[int(d[:2]) == mo for d in dates]].sum()) for mo in range(5, 13)},
        "list": [{"date": dates[d], "dt": names[j], "rise_max_k": round(float(rmax[d, j]), 2),
                  "warmest_ambient_c": round(float(dmax[d]), 2)} for d, j in zip(*np.nonzero(feas))]}
    # anti-coincidence: by month, the largest load-only rise of any DT and the mean daily maximum ambient
    # (ten-year mean 2015-2024)
    mon = np.array([int(d[:2]) for d in dates])
    amb = []
    for y in (REPRO_YEAR,) + DEV_YEARS:
        df = (pd.read_parquet(T.ERA5_FILE) if y == REPRO_YEAR else pd.read_parquet(ey.year_parquet(y)))
        amb.append(_daily(df[["timestamp", "t2m_c"]])["max"].to_numpy()[origins])
    amb = np.mean(np.stack(amb), axis=0)
    out["load_vs_heat_by_month"] = {
        str(mo): {"rise_max_k_any_dt": round(float(rmax[mon == mo].max()), 2),
                  "dt_days_rise_ge_60k": int((rmax[mon == mo] >= 60.0).sum()),
                  "mean_daily_max_ambient_2015_2024_c": round(float(amb[mon == mo].mean()), 2),
                  "ambient_needed_for_best_dt_day_c": round(PRIMARY_THR - float(rmax[mon == mo].max()), 2)}
        for mo in range(5, 13)}
    out["per_year_shift_counts"] = {y: {s: dev["years"][y][s]["events"] for s in map(lambda v: f"{v:g}", DEV_SHIFTS_K)}
                                    for y in dev["years"]}
    out["near_misses"] = {y: dev["years"][y]["near_misses_dt_days"] for y in dev["years"]}
    _write(CAUSE_JSON, out)
    print(json.dumps({k: out[k] for k in ("spearman_2015_2023_n9", "load_scarcity")}, indent=1)[:4000])
    return 0


# ---------------------------------------------------------------------------------------------
# design: the weather-year rule (fixed before any download; development data only)
# ---------------------------------------------------------------------------------------------

def cmd_design(args) -> int:
    dev = _read(DEV_JSON)
    key = f"{RULE_ALLOWANCE_K:g}"
    per_year = [(dev["years"][str(y)][key]["events"], dev["years"][str(y)][key]["events_start_after_15min"])
                for y in DEV_YEARS]
    n_max = RULE_LAST_YEAR - RULE_FIRST_ALLOWED + 1
    seed = D.stream_seed(RULE_STREAM)
    rule = D.years_rule(per_year, EVENT_GATE, RULE_PROB, RULE_DRAWS, seed, n_max)
    # sensitivity of N to the allowance (design information only; the rule uses RULE_ALLOWANCE_K)
    sens = {}
    for s in DEV_SHIFTS_K:
        k = f"{s:g}"
        py = [(dev["years"][str(y)][k]["events"], dev["years"][str(y)][k]["events_start_after_15min"])
              for y in DEV_YEARS]
        sens[k] = D.years_rule(py, EVENT_GATE, RULE_PROB, 20_000, seed, n_max)["chosen_n_years"]
    n = rule["chosen_n_years"]
    years = list(range(RULE_LAST_YEAR - n + 1, RULE_LAST_YEAR + 1)) if n else []
    out = {"label": "round 2 design (development data only: per-year counts of the round-1 weather years "
                    "2015-2023 at f = 1.387, already seen as counts in round 1; no forecaster result exists)",
           "rule": f"the smallest N such that the N contiguous ERA5 years ending {RULE_LAST_YEAR} give, with "
                   f"probability >= {RULE_PROB} under both a year bootstrap and a Poisson model of the development "
                   f"per-year counts with the ambient shifted by {RULE_ALLOWANCE_K:g} K (allowance for older years "
                   f"being cooler) [our choice], a pooled main-set 98 degC count >= {EVENT_GATE} for all events and "
                   f"for events starting >= 15 min, ON THE NEW YEARS ALONE; years not before {RULE_FIRST_ALLOWED}",
           "allowance_k": RULE_ALLOWANCE_K, "per_year_dev_counts_at_allowance": per_year,
           "stream": RULE_STREAM, "seed": seed, "result": rule, "n_by_shift_sensitivity": sens,
           "chosen_years": years,
           "download_range_utc": [f"{years[0] - 1}-12-31", f"{VALIDATION_YEAR}-12-31"] if years else None,
           "why_through_2015": f"{VALIDATION_YEAR} (round-1 year) is included in the download only to check that "
                               "the new file reproduces the round-1 values; it is not part of the new sealed set"}
    _write(DESIGN_JSON, out)
    print(json.dumps({k: out[k] for k in ("per_year_dev_counts_at_allowance", "n_by_shift_sensitivity",
                                           "chosen_years")}, indent=1))
    print([(r["n_years"], round(r["p_bootstrap"], 4), round(r["p_poisson"], 4)) for r in rule["table"][:30]])
    return 0


# ---------------------------------------------------------------------------------------------
# Pre-registration (cp1)
# ---------------------------------------------------------------------------------------------

TS_DATASET = "reanalysis-era5-single-levels-timeseries"
TS_POINT = (28.5, 77.25)
BOOT_STREAM_F5B = "revision.f5b.cluster-bootstrap"     # new named stream for the scoring bootstrap
SHIFT_SWEEP_K = (-3.0, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0)   # G11 on the sealed years (counts only)
SECONDARY_UNITS_GATE = 20


def new_years() -> tuple[int, ...]:
    return tuple(_read(DESIGN_JSON)["chosen_years"])


def ts_request() -> dict:
    d = _read(DESIGN_JSON)
    a, b = d["download_range_utc"]
    return {"variable": ["2m_temperature"], "location": {"longitude": TS_POINT[1], "latitude": TS_POINT[0]},
            "date": [f"{a}/{b}"], "data_format": "netcdf"}


def cmd_register(args) -> int:
    if PREREG.exists() and not args.force:
        print("STOP: preregistration.json exists (frozen)")
        return 1
    r1 = r1_module()
    pre1 = _read(R1 / "preregistration.json")
    design = _read(DESIGN_JSON)
    years = new_years()
    assert years and min(years) >= RULE_FIRST_ALLOWED and max(years) == RULE_LAST_YEAR
    assert (r1.ALERT_SCALE_F, r1.EVENT_GATE, r1.CARRYOVER_CUT_MIN) == (ALERT_SCALE_F, EVENT_GATE, CARRYOVER_CUT_MIN)
    d = {
        "package": "F5b, round 2 of F5 (reviewer comment 2; shortcomings S6, S7)",
        "registered": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "extension designed AFTER the round-1 (f5) results were seen; the round-1 result (FAIL, 16 < 20) "
                  "stays the result of record for f5; round 2 is reported next to it.  The years were chosen by "
                  "the rule in design_years.json from development data (the round-1 years' counts, already seen; "
                  "no forecaster result has ever been computed on any weather year other than 2024)",
        "status_of_data": "written before any temperature of the new years was downloaded; the new years have never "
                          "been downloaded, converted, looked at or run in this project",
        "caveat": pre1["caveat"],
        "sealed_set": {
            "weather_years": list(years),
            "rule": design["rule"], "rule_file": "results/revision/f5b/design_years.json",
            "source": f"ERA5 2 m temperature, CDS dataset {TS_DATASET} (the round-1 amendment-1 route, validated "
                      "in results/revision/f5/era5_timeseries_validation.json), point 28.50 N 77.25 E",
            "request": ts_request(),
            "overlap_check": f"the request runs through {VALIDATION_YEAR}-12-31 only so that the hours it shares "
                             f"with the round-1 time-series file ({RULE_LAST_YEAR}-12-31 and {VALIDATION_YEAR}, not "
                             f"part of the sealed set) can be compared with that file: every overlapping "
                             "hour within 1e-4 K and the 2015 15-min series on the 2024 calendar within 1e-4 degC of "
                             "the round-1 parquet; otherwise STOP (blocked)",
            "processing": "identical to round 1 (scripts/revision_f5_era5_years.py to_ist_15min and on_2024_calendar, "
                          "imported unchanged): K - 273.15; UTC + 5:30 = IST (naive); linear in time to 15-min steps; "
                          "aligned to the 2024 calendar by (month, day, time of day); non-leap years: 29 Feb = the 96 "
                          "values of 28 Feb of the same year [our choice, round 1]; leap years use their own 29 Feb",
            "storage": "data/era5_years_f5b/ (git-ignored; never data/era5)"},
        "thermal": pre1["thermal"],
        "events": {"definition": pre1["events"]["definition"], "primary": pre1["events"]["primary"],
                   "secondary": pre1["events"]["secondary"],
                   "pooled": f"sum over the new sealed years {years[0]}-{years[-1]}"},
        "forecasters": pre1["forecasters"],
        "criteria": {
            "rule": "PRIMARY = the round-1 criteria of f5 unchanged (definitions, thresholds, gate 20, f = 1.387) "
                    "applied to the new sealed set alone",
            "R0_reproduction": "2024 through this pipeline gives E2's 8 (main) and 85 (table_e1); and 2015 processed "
                               "from the NEW file through this pipeline gives round 1's 1 (main) and 61 (table_e1); "
                               "else STOP before scoring",
            "P1_S6_primary": f"PASS if the pooled main-set 98 degC test-origin event DT-days over the new years at "
                             f"f = {ALERT_SCALE_F} >= {EVENT_GATE}; else FAIL (counts only)",
            "P2_S7_primary": f"PASS if, after the carry-over fix (events starting >= {CARRYOVER_CUT_MIN:g} min after "
                             f"00:00), the pooled main-set 98 degC events over the new years >= {EVENT_GATE}; else FAIL",
            "P3_LSTM": pre1["pass_fail"]["P3_LSTM"],
            "secondary_A_all_years": f"(the task's alternative; WEAKER than the primary because it adds the seen "
                                     f"2015-2023 counts) pooled main 98 over 2015-2023 (round-1 counts, "
                                     f"results/revision/f5/part1_counts.json) + the new years >= {EVENT_GATE}, and the "
                                     f"same for events starting >= 15 min; reported, not used for the scoring gate",
            "secondary_B_independent_units": f"(STRICTER than the primary) the number of distinct (calendar day, DT) "
                                             f"units with a main 98 degC event, carry-over-free, over the new years "
                                             f">= {SECONDARY_UNITS_GATE}.  A-priori justification (solution_log.md "
                                             "section 5): every weather year carries the same 2024 load, so events on "
                                             "the same calendar day and DT in different weather years share their "
                                             "load and are not independent (round-1 pre-registration, dependence "
                                             "note); the round-1 gate of 20 was set (plan F5, E2) for events of one "
                                             "year, i.e. for distinct day-DT units"},
        "gate_for_scoring": f"the forecasters are scored once iff P1 (primary) passes; per block, precision and recall "
                            f"(Wilson 95 %) only if its own event count >= {EVENT_GATE} (round 1)",
        "scoring": {**pre1["scoring"],
                    "pooled_over": f"the new sealed years {years[0]}-{years[-1]} only (2015-2023 are not scored: "
                                   "their counts were seen; 2024 is reported descriptively as in round 1)",
                    "paired": pre1["scoring"]["paired"].replace("f5-thermal-years-cluster-bootstrap", BOOT_STREAM_F5B),
                    "bootstrap_stream_note": f"the round-1 scoring functions are reused unchanged; only their "
                                             f"module-level stream name is set to '{BOOT_STREAM_F5B}' (new stream)"},
        "g11_sweeps": {
            "f_sweep": pre1["g11_sweeps"]["f_sweep"],
            "leave_one_year_out": pre1["g11_sweeps"]["leave_one_year_out"],
            "carryover_cut": pre1["g11_sweeps"]["carryover_cut"],
            "ambient_shift": f"the assumption behind the year rule (older years at most {RULE_ALLOWANCE_K:g} K cooler; "
                             f"the 2024 load is meaningful with any year's weather): the new years re-run with the "
                             f"ambient shifted by {list(SHIFT_SWEEP_K)} K, main set, counts only; the breaking point "
                             f"is the largest cooling at which the pooled new-year count is still >= {EVENT_GATE}"},
        "comparisons": "the round-1 method IS the round-2 method (same pipeline, frozen engine, same forecasters); the "
                       "comparison is round-1 (2015-2023) against round-2 (new years) side by side",
        "markers": "sealed.json (written by download: job id, file sha256, this commit); labels_opened.json "
                   "(written when the first thermal run with the new years starts); scored_once.json (written when "
                   "the run finishes, with or without scoring; the run refuses to run again)",
        "code": "scripts/revision_f5b_thermal_years.py, src/revision/f5b_design.py; round-1 scripts imported "
                "unchanged (scripts/revision_f5_thermal_years.py, scripts/revision_f5_era5_years.py)",
        "dry_run": "before this file was written, the run and g11 code paths were executed once on the 2024 weather "
                   "only (E2's year, as a fake year 9999, gate set to 1 so the scoring path runs; R0 with the round-1 "
                   "2015 file), outputs in a scratch folder, through the heavy queue (label f5b-dryrun2024): "
                   "scripts/revision_f5b_dryrun.py.  No new weather year was touched",
        "order": "register -> commit + tag revision-f5b-cp1 -> download (sealed.json) -> convert (validation) -> run "
                 "(labels_opened.json, counts, gate, scoring once, scored_once.json) -> g11 -> collect"}
    _write(PREREG, d)
    print(json.dumps(d["sealed_set"], indent=1))
    return 0


def prereg_commit() -> str:
    rel = str(PREREG.relative_to(ROOT)).replace("\\", "/")
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", rel], cwd=ROOT).returncode != 0 or \
            not _git("ls-files", rel):
        raise SystemExit("STOP: preregistration.json is not committed unchanged (G8)")
    for p in ("scripts/revision_f5b_thermal_years.py", "src/revision/f5b_design.py",
              "scripts/revision_f5_thermal_years.py", "scripts/revision_f5_era5_years.py"):
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", p], cwd=ROOT).returncode != 0:
            raise SystemExit(f"STOP: {p} differs from the committed version (G8)")
    return _git("log", "-1", "--format=%H", "--", rel)


# ---------------------------------------------------------------------------------------------
# Seal: download and convert the new years (after cp1)
# ---------------------------------------------------------------------------------------------

def ts_file() -> Path:
    files = sorted((TS_DIR / "unzipped").glob("*.nc"))
    if len(files) != 1:
        raise SystemExit(f"STOP: expected one time-series .nc in {TS_DIR / 'unzipped'}, found {len(files)}")
    return files[0]


def cmd_download(args) -> int:
    import zipfile
    commit = prereg_commit()
    ey = r1_era5_module()
    m = ey.era5_module()
    req = ts_request()
    assert req == _read(PREREG)["sealed_set"]["request"], "request differs from the pre-registration"
    TS_DIR.mkdir(parents=True, exist_ok=True)
    a, b = req["date"][0].split("/")
    target = TS_DIR / f"era5_ts_t2m_28.50N_77.25E_{a.replace('-', '')}_{b.replace('-', '')}.zip"
    if not target.exists():
        client = m._datastores_client()
        sub = datetime.now(timezone.utc).isoformat(timespec="seconds")
        remote = client.submit(TS_DATASET, req)
        print(f"[cds] submitted {remote.request_id}", flush=True)
        while True:
            st = remote.status
            if st == "successful":
                break
            if st in ("failed", "rejected", "dismissed", "deleted"):
                print(f"STOP: job {remote.request_id} status {st}")
                return 1
            time.sleep(20)
        remote.download(str(target))
        _write(TS_DIR / "request.json", {"dataset": TS_DATASET, "request": req, "job_id": remote.request_id,
                                         "submitted_utc": sub,
                                         "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                         "file": str(target.relative_to(ROOT)).replace("\\", "/")})
    if zipfile.is_zipfile(target):
        with zipfile.ZipFile(target) as z:
            names = [n for n in z.namelist() if n.endswith(".nc")]
            if len(names) != 1:
                raise SystemExit(f"STOP: {len(names)} .nc files in {target.name}")
            (TS_DIR / "unzipped").mkdir(exist_ok=True)
            z.extract(names[0], TS_DIR / "unzipped")
    else:
        (TS_DIR / "unzipped").mkdir(exist_ok=True)
        target.replace(TS_DIR / "unzipped" / target.with_suffix(".nc").name)
    rq = _read(TS_DIR / "request.json")
    _write(OUT / "sealed.json", {"sealed": time.strftime("%Y-%m-%d %H:%M:%S"), "preregistration_commit": commit,
                                 "preregistration_sha256": _sha(PREREG), "cds_job_id": rq["job_id"],
                                 "request": req, "retrieved_utc": rq["retrieved_utc"],
                                 "nc_file": str(ts_file().relative_to(ROOT)).replace("\\", "/"),
                                 "nc_sha256": _sha(ts_file())})
    print("downloaded", ts_file())
    return 0


def ts_hourly_new() -> pd.Series:
    import xarray as xr
    with xr.open_dataset(ts_file()) as ds:
        lat, lon = float(ds["latitude"]), float(ds["longitude"])
        if (lat, lon) != TS_POINT:
            raise SystemExit(f"STOP: time-series point {lat}, {lon} is not 28.50 N 77.25 E")
        s = ds["t2m"].to_series()
    s.index = pd.to_datetime(s.index)
    a, b = ts_request()["date"][0].split("/")
    exp = pd.date_range(f"{a} 00:00", f"{b} 23:00", freq="h")
    if not s.index.equals(exp):
        raise SystemExit(f"STOP: time-series hours differ from {a} 00:00 .. {b} 23:00 UTC")
    return s


def new_year_parquet(year: int) -> Path:
    return DATA / f"era5_t2m_delhi_{year}_on2024calendar_ist_15min.parquet"


def cmd_convert(args) -> int:
    prereg_commit()
    ey = r1_era5_module()
    hourly = ts_hourly_new()
    # validation against the round-1 time-series file (overlap hours) and the round-1 2015 parquet
    old, _ = ey.ts_hourly()
    c = hourly.index.intersection(old.index)
    dk = (hourly.loc[c].astype(float) - old.loc[c].astype(float)).abs()
    t15 = ey.on_2024_calendar(ey.to_ist_15min(hourly, VALIDATION_YEAR), VALIDATION_YEAR)
    r15 = pd.read_parquet(ey.year_parquet(VALIDATION_YEAR))
    d15 = np.abs(t15.t2m_c.to_numpy() - r15.t2m_c.to_numpy())
    val = {"what": "new ERA5 time-series file against the round-1 time-series file on the overlapping hours, and "
                   f"{VALIDATION_YEAR} processed from the new file against the round-1 {VALIDATION_YEAR} parquet",
           "overlap_hours": int(len(c)), "overlap_first": str(c.min()), "overlap_last": str(c.max()),
           "max_abs_diff_k": float(dk.max()), "hours_diff_gt_1e-4_k": int((dk > 1e-4).sum()),
           "hours_identical": int((dk == 0).sum()),
           f"year_{VALIDATION_YEAR}_max_abs_diff_c": float(d15.max()),
           f"year_{VALIDATION_YEAR}_steps_diff_gt_1e-4_c": int((d15 > 1e-4).sum()),
           f"year_{VALIDATION_YEAR}_timestamps_identical": bool(
               (pd.DatetimeIndex(t15.timestamp) == pd.DatetimeIndex(r15.timestamp)).all()),
           "rule": "pre-registered: every overlapping hour within 1e-4 K and the 2015 series within 1e-4 degC"}
    val["passed"] = bool(val["hours_diff_gt_1e-4_k"] == 0 and val[f"year_{VALIDATION_YEAR}_steps_diff_gt_1e-4_c"] == 0
                         and val[f"year_{VALIDATION_YEAR}_timestamps_identical"] and len(c) >= 24 * 366)
    _write(VALID_JSON, val)
    if not val["passed"]:
        print("STOP: validation failed", val)
        return 1
    DATA.mkdir(parents=True, exist_ok=True)
    t15.to_parquet(new_year_parquet(VALIDATION_YEAR), index=False)
    meta = {"what": "ERA5 2 m temperature, 28.50 N 77.25 E, new sealed weather years on the 2024 calendar "
                    "(input description only)", "processing": _read(PREREG)["sealed_set"]["processing"], "years": {}}
    for y in new_years():
        df = ey.on_2024_calendar(ey.to_ist_15min(hourly, y), y)
        df.to_parquet(new_year_parquet(y), index=False)
        t = df.t2m_c
        meta["years"][str(y)] = {
            "file": str(new_year_parquet(y).relative_to(ROOT)).replace("\\", "/"), "steps": int(len(df)),
            "leap_year": bool(pd.Timestamp(year=y, month=1, day=1).is_leap_year),
            "feb29_filled_from_feb28": not pd.Timestamp(year=y, month=1, day=1).is_leap_year,
            "t2m_c": {"min": round(float(t.min()), 2), "max": round(float(t.max()), 2), "mean": round(float(t.mean()), 2)},
            "days_max_ge_45c": int((t.groupby(df.timestamp.dt.date).max() >= 45.0).sum()),
            **{k: v for k, v in _year_temp_stats(df).items() if k in ("test_window_max_c", "june_mean_c",
                                                                      "days_max_ge_40c_test_window")}}
    _write(META_JSON, meta)
    print(json.dumps(val, indent=1))
    return 0


# ---------------------------------------------------------------------------------------------
# run: counts, gate, scoring once, G11 (heavy queue)
# ---------------------------------------------------------------------------------------------

def year_ambient_f5b(r1, year: int, idx) -> np.ndarray:
    """2024: the frozen file; 2015-2023: round-1 files; new years and the 2015 re-derivation: this package."""
    if year == REPRO_YEAR or year in DEV_YEARS:
        return r1.year_ambient(year, idx)
    df = pd.read_parquet(new_year_parquet(year))
    if len(df) != T.STEPS_2024 or df.t2m_c.isna().any():
        raise SystemExit(f"STOP: weather year {year}: {len(df)} rows, {int(df.t2m_c.isna().sum())} NaN")
    if not pd.DatetimeIndex(df.timestamp).equals(pd.DatetimeIndex(idx)):
        raise SystemExit(f"STOP: weather year {year}: timestamps differ from the meter frame")
    return df.t2m_c.to_numpy(float)


def _count_row(e2, ds_j: dict, origins, names) -> dict:
    row = {}
    for ps, ds in ds_j.items():
        row[ps] = {}
        for thr in T.THRESHOLDS_C:
            to = ds["first_cross_min"][thr][origins]
            row[ps][str(int(thr))] = {
                "test_origins": int((~np.isnan(to)).sum()),
                "test_origins_carryover_first_15min": int((to < CARRYOVER_CUT_MIN).sum()),
                "test_origins_start_after_15min": int((to >= CARRYOVER_CUT_MIN).sum()),
                "test_origins_per_dt": e2.per_dt_counts(to, names),
                "distinct_test_days": int((~np.isnan(to)).any(axis=1).sum())}
        row[ps]["theta_h_max_test_c"] = float(ds["theta_h_max"][origins].max())
    return row


def cmd_run(args) -> int:
    pre = _read(PREREG)
    commit = prereg_commit()
    if SCORED.exists():
        print("STOP: scored_once.json exists; the sealed weather years are scored once")
        return 1
    if not (OUT / "sealed.json").exists() or not _read(VALID_JSON).get("passed"):
        print("STOP: sealed set not downloaded or not validated")
        return 1
    t0 = time.perf_counter()
    r1 = r1_module()
    r1.BOOT_STREAM = BOOT_STREAM_F5B                 # new named stream for the reused bootstrap (pre-registered)
    e2, m, inp, origins = _setup()
    names = list(inp["names"])
    dates = _origin_dates(inp, origins)
    years = tuple(pre["sealed_set"]["weather_years"])
    assert years == new_years()
    f = ALERT_SCALE_F
    assert pre["thermal"]["limit_check"]["passes_at_f"]
    test_mask = np.zeros(len(inp["days"]), bool)
    test_mask[origins] = True
    _write(OPENED, {"opened": time.strftime("%Y-%m-%d %H:%M:%S"), "preregistration_commit": commit,
                    "preregistration_sha256": _sha(PREREG), "what": f"first thermal runs with the new years {list(years)}"})

    def refs_of(y):
        yi = r1.year_inputs(inp, year_ambient_f5b(r1, y, inp["idx"]), f)
        return yi, {ps: T.reference_run(T.dt_params(inp["dts"], ps), yi["k"], yi["ta"]) for ps in T.PARAM_SETS}

    # ---- R0: reproduction (2024 -> E2's 8 / 85; 2015 from the new file -> round 1's counts) ----------
    cnt = {"alert_scale_f": f, "n_origins": int(len(origins)), "new_years": list(years), "years": {}}
    r1c = _read(R1 / "part1_counts.json")
    e2c = _read(r1.E2_COUNT)["sets"]
    _, refs = refs_of(REPRO_YEAR)
    row24 = _count_row(e2, {ps: T.day_summary(r) for ps, r in refs.items()}, origins, names)
    df15 = pd.read_parquet(new_year_parquet(VALIDATION_YEAR))
    yi15 = r1.year_inputs(inp, df15.t2m_c.to_numpy(float), f)
    row15 = _count_row(e2, {ps: T.day_summary(T.reference_run(T.dt_params(inp["dts"], ps), yi15["k"], yi15["ta"]))
                            for ps in T.PARAM_SETS}, origins, names)
    ok24 = all(row24[ps]["98"]["test_origins"] == e2c[ps]["98"]["test_origins"] for ps in T.PARAM_SETS)
    ok15 = all(row15[ps]["98"]["test_origins"] == r1c["years"]["2015"][ps]["98"]["test_origins"] for ps in T.PARAM_SETS)
    cnt["R0_reproduction"] = {"passed": bool(ok24 and ok15),
                              "y2024": {ps: [row24[ps]["98"]["test_origins"], e2c[ps]["98"]["test_origins"]]
                                        for ps in T.PARAM_SETS},
                              "y2015_from_new_file": {ps: [row15[ps]["98"]["test_origins"],
                                                           r1c["years"]["2015"][ps]["98"]["test_origins"]]
                                                      for ps in T.PARAM_SETS},
                              "format": "[f5b, reference]"}
    print("R0", cnt["R0_reproduction"], flush=True)
    if not cnt["R0_reproduction"]["passed"]:
        _write(COUNTS, cnt)
        print("STOP: reproduction failed")
        return 1
    # ---- part 1: counts per new year -----------------------------------------------------------------
    fc_by_year = {}
    for y in years:
        _, refs = refs_of(y)
        dsy = {ps: T.day_summary(r) for ps, r in refs.items()}
        cnt["years"][str(y)] = _count_row(e2, dsy, origins, names)
        arrs = {f"ref_{ps}_{int(t)}": dsy[ps]["first_cross_min"][t][origins] for ps in T.PARAM_SETS
                for t in T.THRESHOLDS_C}
        np.savez_compressed(str(DAYCROSS).format(year=y), origins=origins, **arrs)
        fc_by_year[str(y)] = arrs[f"ref_{PRIMARY_SET}_98"]
        cnt["years"][str(y)]["main_98_events"] = _event_list(fc_by_year[str(y)], dates, names)
        print(y, {ps: cnt["years"][str(y)][ps]["98"]["test_origins"] for ps in T.PARAM_SETS}, flush=True)
    keys = ("test_origins", "test_origins_carryover_first_15min", "test_origins_start_after_15min")
    pooled = {ps: {str(int(t)): {k: sum(cnt["years"][str(y)][ps][str(int(t))][k] for y in years) for k in keys}
                   for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
    cnt["pooled_new_years"] = pooled
    n_main = pooled[PRIMARY_SET]["98"]["test_origins"]
    n_free = pooled[PRIMARY_SET]["98"]["test_origins_start_after_15min"]
    cnt["P1_S6_primary"] = {"pooled_main_98": n_main, "gate": EVENT_GATE, "passed": bool(n_main >= EVENT_GATE)}
    cnt["P2_S7_count_primary"] = {"pooled_main_98_start_after_15min": n_free, "gate": EVENT_GATE,
                                  "passed": bool(n_free >= EVENT_GATE)}
    old = r1c["pooled_2015_2023"][PRIMARY_SET]["98"]
    cnt["secondary_A_all_years"] = {
        "pooled_main_98": old["test_origins"] + n_main,
        "pooled_main_98_start_after_15min": old["test_origins_start_after_15min"] + n_free,
        "gate": EVENT_GATE, "passed": bool(old["test_origins"] + n_main >= EVENT_GATE and
                                           old["test_origins_start_after_15min"] + n_free >= EVENT_GATE),
        "note": "adds the seen 2015-2023 counts (round 1); weaker than the primary"}
    free_by_year = {y: np.where(v >= CARRYOVER_CUT_MIN, v, np.nan) for y, v in fc_by_year.items()}
    units = D.distinct_units(free_by_year, names, dates)
    units_all = D.distinct_units(fc_by_year, names, dates)
    cnt["secondary_B_independent_units"] = {
        "distinct_day_dt_units_carryover_free": units["distinct_day_dt_units"],
        "distinct_calendar_days_carryover_free": units["distinct_calendar_days"],
        "gate": SECONDARY_UNITS_GATE, "passed": bool(units["distinct_day_dt_units"] >= SECONDARY_UNITS_GATE),
        "multiplicity_carryover_free": units["multiplicity"],
        "all_events": {k: units_all[k] for k in ("distinct_day_dt_units", "distinct_calendar_days", "events")}}
    per_year = {y: cnt["years"][str(y)][PRIMARY_SET]["98"]["test_origins"] for y in years}
    cnt["leave_one_year_out_main_98"] = {str(y): n_main - v for y, v in per_year.items()}
    cnt["leave_one_year_out_min"] = min(cnt["leave_one_year_out_main_98"].values())
    cnt["elapsed_s"] = round(time.perf_counter() - t0, 1)
    _write(COUNTS, cnt)
    print("pooled new", {ps: pooled[ps]["98"]["test_origins"] for ps in T.PARAM_SETS}, "P1", cnt["P1_S6_primary"],
          "P2", cnt["P2_S7_count_primary"], "units", units["distinct_day_dt_units"], flush=True)
    # ---- part 2: scoring once, only if P1 passed -----------------------------------------------------
    if cnt["P1_S6_primary"]["passed"]:
        t2 = time.perf_counter()
        z = np.load(r1.V2_FORECASTS)
        assert np.array_equal(z["origins"], origins)
        kd_s = F.daily_series(inp["k"] * f)
        fcs = {name: z[name] * f for name in r1.MODELS_ALL}
        np.testing.assert_allclose(fcs["persistence"], F.persistence(kd_s, origins), rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(fcs["seasonal_naive"], F.seasonal_naive(kd_s, origins), rtol=1e-12, atol=1e-12)
        pool_fc = {ps: {t: {n: [] for n in r1.MODELS_ALL} for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
        pool_ref = {ps: {t: [] for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
        repro, repro_ref = {}, {}
        for y in (REPRO_YEAR,) + years:
            yi, refs = refs_of(y)
            arrs = {}
            for ps in T.PARAM_SETS:
                ref_first = T.day_summary(refs[ps])["first_cross_min"]
                for name in r1.MODELS_ALL:
                    ds, _ = e2._forecast_day_summary(m, fcs[name], origins, yi, refs[ps], ps)
                    for t in T.THRESHOLDS_C:
                        if y == REPRO_YEAR:
                            repro.setdefault(ps, {}).setdefault(t, {})[name] = ds["first_cross_min"][t]
                        else:
                            arrs[f"fc_{name}_{ps}_{int(t)}"] = ds["first_cross_min"][t]
                            pool_fc[ps][t][name].append(ds["first_cross_min"][t])
                for t in T.THRESHOLDS_C:
                    if y == REPRO_YEAR:
                        repro_ref.setdefault(ps, {})[t] = ref_first[t][origins]
                    else:
                        pool_ref[ps][t].append(ref_first[t][origins])
            if y != REPRO_YEAR:
                old_arrs = dict(np.load(str(DAYCROSS).format(year=y)))
                np.savez_compressed(str(DAYCROSS).format(year=y), **old_arrs, **arrs)
            print("scored", y, flush=True)
        cluster = np.tile(np.arange(len(origins)), len(years))
        year_of_row = np.repeat(np.array(years), len(origins))
        sc = {"alert_scale_f": f, "pooled_years": list(years), "rows": int(len(cluster)),
              "models": list(r1.MODELS_ALL), "bootstrap_stream": BOOT_STREAM_F5B, "sets": {}}
        for ps in T.PARAM_SETS:
            sc["sets"][ps] = {}
            for t in T.THRESHOLDS_C:
                ref = np.concatenate(pool_ref[ps][t])
                fcp = {n: np.concatenate(v) for n, v in pool_fc[ps][t].items()}
                primary = ps == PRIMARY_SET and t == PRIMARY_THR
                blk = {"original_all_events": r1.score_block(fcp, ref, cluster, boot=primary)}
                fc_free, ref_free, removed = {}, None, 0
                for n, v in fcp.items():
                    fc_free[n], ref_free, removed = r1.carryover_free(v, ref)
                blk["carryover_free"] = r1.score_block(fc_free, ref_free, cluster, boot=True)
                blk["carryover_free"]["removed_dt_days"] = removed
                if primary:
                    blk["carryover_free"]["claims"] = {f"{a}_vs_{b}": r1.better_claim(blk["carryover_free"], a, b)
                                                       for a, b in r1.PAIRS}
                    sweep_cut = {}
                    for cut in r1.CUT_SWEEP_MIN:
                        fcc, rc, rm = {}, None, 0
                        for n in r1.MODELS_PRIMARY:
                            fcc[n], rc, rm = r1.carryover_free(fcp[n], ref, cut)
                        b = r1.score_block(fcc, rc, cluster, boot=False)
                        sweep_cut[f"{cut:g}"] = {"events": b["event_dt_days"], "removed_dt_days": rm,
                                                 "models": {n: {k: b["models"][n].get(k) for k in
                                                                ("detected", "forecast_only_dt_days", "precision",
                                                                 "recall", "lead_time_h")} for n in r1.MODELS_PRIMARY}}
                    blk["cut_sweep_G11"] = sweep_cut
                    blk["per_year_carryover_free"] = {
                        str(y): {n: dict(zip(("tp", "fp", "events"), r1.counts(fc_free[n][year_of_row == y],
                                                                               ref_free[year_of_row == y])))
                                 for n in r1.MODELS_PRIMARY} for y in years}
                sc["sets"][ps][str(int(t))] = blk
            sc.setdefault("year_2024_descriptive", {})[ps] = {
                "label": "2024 (E2's weather year, already scored in E2): frozen forecasts * f, descriptive",
                "original_all_events": {n: dict(zip(("tp", "fp", "events"), r1.counts(repro[ps][98.0][n],
                                                                                       repro_ref[ps][98.0])))
                                        for n in r1.MODELS_PRIMARY},
                "carryover_free": {n: dict(zip(("tp", "fp", "events"),
                                               r1.counts(*r1.carryover_free(repro[ps][98.0][n], repro_ref[ps][98.0])[:2])))
                                   for n in r1.MODELS_PRIMARY}}
        prim = sc["sets"][PRIMARY_SET]["98"]["carryover_free"]
        sc["P2_S7_primary"] = {"pooled_main_98_carryover_free_events": prim["event_dt_days"], "gate": EVENT_GATE,
                               "passed": bool(prim["event_dt_days"] >= EVENT_GATE)}
        sc["elapsed_s"] = round(time.perf_counter() - t2, 1)
        _write(SCORES, sc)
        print("primary (main 98, carry-over free):", prim["event_dt_days"],
              {n: (prim["models"][n]["detected"], prim["models"][n]["forecast_only_dt_days"])
               for n in r1.MODELS_PRIMARY}, flush=True)
    else:
        print("P1 failed: counts only (pre-registered)", flush=True)
    _write(SCORED, {"scored": time.strftime("%Y-%m-%d %H:%M:%S"), "preregistration_commit": commit,
                    "preregistration_sha256": _sha(PREREG), "alert_scoring_done": bool(SCORES.exists()),
                    "scores_sha256": _sha(SCORES) if SCORES.exists() else None,
                    "counts_sha256": _sha(COUNTS)})
    print(f"total {round(time.perf_counter() - t0, 1)} s")
    return 0


def cmd_g11(args) -> int:
    """G11 sweeps on the sealed years, counts only; runs after `run` (needs scored_once.json)."""
    pre = _read(PREREG)
    prereg_commit()
    if not SCORED.exists():
        print("STOP: run first")
        return 1
    t0 = time.perf_counter()
    r1 = r1_module()
    e2, m, inp, origins = _setup()
    years = tuple(pre["sealed_set"]["weather_years"])
    f = ALERT_SCALE_F
    cnt = _read(COUNTS)
    test_mask = np.zeros(len(inp["days"]), bool)
    test_mask[origins] = True
    # ---- G11 sweeps (counts only), after the scoring -------------------------------------------------
    t3 = t0
    sw = {"f_values": list(r1.F_SWEEP), "shifts_k": list(SHIFT_SWEEP_K), "years": {}}
    for y in years:
        inp_y = r1.year_inputs(inp, year_ambient_f5b(r1, y, inp["idx"]), 1.0)
        scen = [(ps, fv, 0.0) for ps in T.PARAM_SETS for fv in r1.F_SWEEP] + \
               [(PRIMARY_SET, f, s) for s in SHIFT_SWEEP_K]
        res = e2.run_many(inp_y, scen, test_mask)
        sw["years"][str(y)] = {f"{ps}@{fv:g}@{s:g}": r["event_dt_days"] for (ps, fv, s), r in zip(scen, res)}
    sw["pooled_f_sweep"] = {ps: {f"{fv:g}": sum(sw["years"][str(y)][f"{ps}@{fv:g}@0"]["98"] for y in years)
                                 for fv in r1.F_SWEEP} for ps in T.PARAM_SETS}
    sw["pooled_shift_sweep_main"] = {f"{s:g}": sum(sw["years"][str(y)][f"{PRIMARY_SET}@{f:g}@{s:g}"]["98"]
                                                   for y in years) for s in SHIFT_SWEEP_K}
    ok_f = [fv for fv in r1.F_SWEEP if sw["pooled_f_sweep"][PRIMARY_SET][f"{fv:g}"] >= EVENT_GATE]
    sw["smallest_grid_f_with_pooled_main_98_ge_gate"] = min(ok_f) if ok_f else None
    ok_s = [s for s in SHIFT_SWEEP_K if sw["pooled_shift_sweep_main"][f"{s:g}"] >= EVENT_GATE]
    sw["largest_cooling_with_pooled_main_98_ge_gate_k"] = min(ok_s) if ok_s else None
    sw["consistency_at_alert_scale"] = all(
        sw["years"][str(y)][f"{ps}@{f:g}@0"]["98"] == cnt["years"][str(y)][ps]["98"]["test_origins"]
        for y in years for ps in T.PARAM_SETS)
    sw["elapsed_s"] = round(time.perf_counter() - t3, 1)
    _write(SWEEP, sw)
    print("G11 f sweep", sw["pooled_f_sweep"][PRIMARY_SET], "shift", sw["pooled_shift_sweep_main"], flush=True)
    print(f"total {round(time.perf_counter() - t0, 1)} s")
    return 0


def _get(d, path: str):
    for k in path.split("."):
        d = d[int(k)] if isinstance(d, list) else d[k]
    return d


def cmd_collect(args) -> int:
    files = {"cause": CAUSE_JSON, "dev": DEV_JSON, "design": DESIGN_JSON, "valid": VALID_JSON, "meta": META_JSON,
             "counts": COUNTS, "sweep": SWEEP, "scores": SCORES, "r1": R1 / "part1_counts.json"}
    parts = {k: _read(p) for k, p in files.items() if p.exists()}
    rel = {k: str(p.relative_to(ROOT)).replace("\\", "/") for k, p in files.items() if p.exists()}
    head = []

    def add(name, part, key):
        if part in parts:
            try:
                head.append({"name": name, "value": _get(parts[part], key), "source": f"{rel[part]} {key}"})
            except (KeyError, IndexError, TypeError):
                pass
    add("round 1: pooled 2015-2023 main 98 (result of record for f5)", "r1", "pooled_2015_2023.main.98.test_origins")
    add("cause: load-only rise max (K), main, f = 1.387", "dev", "load_only_rise.main.rise_max_k")
    for c in ("40", "44", "46.46"):
        add(f"cause: ceiling DT-days with constant ambient {c} degC (main 98)", "dev",
            f"load_only_rise.main.ceiling_constant_ambient.{c}.dt_days")
        add(f"cause: ceiling distinct days with constant ambient {c} degC (main 98)", "dev",
            f"load_only_rise.main.ceiling_constant_ambient.{c}.distinct_days")
    add("design: chosen number of new years", "design", "result.chosen_n_years")
    add("design: chosen years", "design", "chosen_years")
    add("seal: validation passed", "valid", "passed")
    add("R0 reproduction passed", "counts", "R0_reproduction.passed")
    if "design" in parts:
        for y in parts["design"]["chosen_years"]:
            add(f"main 98 events, weather year {y}", "counts", f"years.{y}.main.98.test_origins")
    for ps in T.PARAM_SETS:
        add(f"pooled new years {ps} 98", "counts", f"pooled_new_years.{ps}.98.test_origins")
        add(f"pooled new years {ps} 98 starting >= 15 min", "counts",
            f"pooled_new_years.{ps}.98.test_origins_start_after_15min")
        add(f"pooled new years {ps} 120", "counts", f"pooled_new_years.{ps}.120.test_origins")
    add("P1 (S6) primary passed", "counts", "P1_S6_primary.passed")
    add("P2 (S7) count primary passed", "counts", "P2_S7_count_primary.passed")
    add("secondary A (all years) passed", "counts", "secondary_A_all_years.passed")
    add("secondary A pooled main 98 all years", "counts", "secondary_A_all_years.pooled_main_98")
    add("secondary B distinct (day, DT) units carry-over-free", "counts",
        "secondary_B_independent_units.distinct_day_dt_units_carryover_free")
    add("secondary B passed", "counts", "secondary_B_independent_units.passed")
    add("leave-one-year-out minimum", "counts", "leave_one_year_out_min")
    add("P2 (S7) scored block events", "scores", "P2_S7_primary.pooled_main_98_carryover_free_events")
    add("P2 (S7) passed (scored block)", "scores", "P2_S7_primary.passed")
    for blk in ("original_all_events", "carryover_free"):
        for n in ("persistence", "seasonal_naive", "lstm", "lstm_no_temp"):
            base = f"sets.main.98.{blk}.models.{n}"
            for k, lab in (("detected", "detected"), ("forecast_only_dt_days", "forecast-only DT-days"),
                           ("precision.p", "precision"), ("precision.lo", "precision lo"),
                           ("precision.hi", "precision hi"), ("recall.p", "recall"), ("recall.lo", "recall lo"),
                           ("recall.hi", "recall hi"), ("lead_time_h.median", "lead time median h")):
                add(f"main 98 {blk} {n} {lab}", "scores", f"{base}.{k}")
    for a, b in (("lstm", "persistence"), ("lstm", "seasonal_naive")):
        add(f"claim {a} vs {b} shown better", "scores", f"sets.main.98.carryover_free.claims.{a}_vs_{b}.shown_better")
        add(f"claim {a} vs {b} F1 diff CI", "scores", f"sets.main.98.carryover_free.claims.{a}_vs_{b}.f1_diff_ci")
    add("G11 smallest grid f with pooled new main 98 >= 20", "sweep", "smallest_grid_f_with_pooled_main_98_ge_gate")
    add("G11 largest cooling with pooled new main 98 >= 20 (K)", "sweep", "largest_cooling_with_pooled_main_98_ge_gate_k")
    _write(RESULTS, {"package": "F5b (round 2 of F5)", "files": rel, "headline": head})
    print("collected", list(parts), len(head))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dev").set_defaults(fn=cmd_dev)
    sub.add_parser("cause").set_defaults(fn=cmd_cause)
    sub.add_parser("design").set_defaults(fn=cmd_design)
    r = sub.add_parser("register")
    r.add_argument("--force", action="store_true")
    r.set_defaults(fn=cmd_register)
    sub.add_parser("download").set_defaults(fn=cmd_download)
    sub.add_parser("convert").set_defaults(fn=cmd_convert)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    sub.add_parser("g11").set_defaults(fn=cmd_g11)
    sub.add_parser("collect").set_defaults(fn=cmd_collect)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
