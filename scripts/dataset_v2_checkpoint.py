"""Checkpoint V (Stage 5 run sheet section 3, user specification 2026-11-20) on the
generated v2 year: V1-V5 on the simulated honest households against the bands committed
in commit A, V6 and the monthly peak times from the v2 acceptance file, and the items
reported without a pass rule.

Simulated side (run sheet section 3): one value per simulated honest household (true
load, all 366 days of 2024, since every simulated day is complete [our choice: the
offline mask is a metering artefact, not a load property]); the median (V2: mean) within
each source household, then over source households.  Day types: Delhi 2024 calendar,
holidays folded into weekend.  Temperature: Delhi ERA5 daily mean.

    python scripts/dataset_v2_checkpoint.py

Writes results/layer3_v2/checkpoint_v.json.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.data_source import config  # noqa: E402
from src.data_source import dataset_v2 as V  # noqa: E402
from src.data_source import generator_v2 as G  # noqa: E402
from src.data_source import simulation_v2 as SV  # noqa: E402
from src.data_source import validation_v2 as S  # noqa: E402

import dataset_v2_dry_run as DR  # noqa: E402

OUT = ROOT / "results" / "layer3_v2" / "checkpoint_v.json"
BANDS = ROOT / "results" / "layer3_v2" / "validation_bands.json"
V1_CACHE = config.YEAR_CACHE_DIR
FLAG_BUSES = ("652", "611", "645")
BATCH = 400


def _r(x, n=4):
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else round(float(x), n)


def main() -> int:
    t0 = time.perf_counter()
    bands = json.loads(BANDS.read_text(encoding="utf-8"))
    cache = SV.YEAR_DIR
    lib = G.build_library()
    sel = pd.read_parquet(cache / SV.SELECTION_FILE)
    hhs = pd.read_parquet(cache / "households.parquet", columns=["household", "dt", "bus", "thief"])
    hh_ids = hhs.household.to_numpy()
    T = len(V.YEAR_2024)
    rows = sel.source_row.to_numpy().reshape(len(hh_ids), T)
    if not np.array_equal(sel.household.to_numpy()[::T], hh_ids):
        raise ValueError("selection and households out of order")
    src = sel.source.to_numpy()[::T]
    calibrated = bool(G.load_frozen()["calibration"]["enabled"])
    f = lib.factor if calibrated else np.ones_like(lib.factor)               # f = 1 when calibration is off
    kwh = lib.days.kwh.to_numpy()[rows] * f[None, :]                       # true daily kWh (x f)
    honest = ~hhs.thief.to_numpy()
    _, delhi, _ = G.load_era5_v2()
    t_del = delhi.reindex(V.YEAR_2024).to_numpy()
    dtype = lib.delhi_type
    days = V.YEAR_2024

    # ---- V1-V5, simulated honest households --------------------------------------------
    hi = np.flatnonzero(honest)
    v1_vals = {}
    for b in range(0, len(hi), BATCH):
        idx = hi[b:b + BATCH]
        kw = lib.kw[rows[idx]] * f[None, :, None]                         # (batch, 366, 96)
        unit = np.repeat(hh_ids[idx], T)
        um = S.v1_unit_months(unit, np.tile(days, len(idx)), kw.reshape(-1, 96))
        v1_vals.update(um.groupby("unit").value.median().to_dict())
    unit = np.repeat(hh_ids[hi], T)
    date = np.tile(days, len(hi))
    e = kwh[hi].ravel()
    per = {
        "V1": pd.Series(v1_vals),
        "V2": S.v2_zero_share(unit, e),
        "V3": S.v3_lag1(unit, date, e),
        "V4": S.v4_weekend_ratio(unit, e, np.tile(dtype, len(hi)), V.WEEKDAY, V.WEEKEND),
        "V5": S.v5_anomaly_corr(unit, date, e, np.tile(t_del, len(hi))),
        "V5_raw_r": S.v5_temperature_corr(unit, e, np.tile(t_del, len(hi))),
    }
    source = pd.Series(src[hi], index=hh_ids[hi])
    vres = {}
    for k, vals in per.items():
        stat = "mean" if k == "V2" else "median"
        sim = S.simulated_statistic(vals, source, stat=stat)
        b = bands[k]
        rule = bool(b["pass_rule"])
        vres[k] = {"simulated": _r(sim["statistic"]), "stat": stat, "sources": sim["sources"],
                   "households": sim["households"], "emarc_statistic": _r(b["statistic"]),
                   "band": [_r(x) for x in b["band"]], "pass_rule": rule,
                   "passed": S.passes(sim["statistic"], b["band"]) if rule else None,
                   "inside_band": S.passes(sim["statistic"], b["band"])}
    vres["V5_null_year_swap_emarc"] = {"emarc_statistic": _r(bands["V5_null_year_swap"]["statistic"]),
                                       "band": [_r(x) for x in bands["V5_null_year_swap"]["band"]],
                                       "pass_rule": False}
    vres["V5"]["edge_days_excluded_per_household"] = int((~S.edge_complete(np.zeros(T), days)).sum())

    # ---- V6 and the monthly peak time from the v2 acceptance --------------------------
    acc = json.loads((cache / "acceptance.json").read_text(encoding="utf-8"))
    sv = acc["shape_validation"]
    v6 = {"rule": "v1 shape_validation (normalised feeder load-duration curve vs SLDC 2024-25, pp. 79-81), "
                  "unchanged",
          "calibration_enabled": calibrated,
          "partly_calibrated": ("yes: seasonal calibration from Delhi FY 2023-24 monthly energy (SLDC Section 8)"
                                if calibrated else "no: calibration off (f = 1)"),
          "max_abs_diff_pct_time": sv["ii_load_duration"]["max_abs_diff_pct_time"],
          "mean_abs_diff_pct_time": sv["ii_load_duration"]["mean_abs_diff_pct_time"],
          "feeder_min_over_peak": sv["ii_load_duration"]["feeder_min_over_peak"],
          "sldc_min_over_peak": sv["ii_load_duration"]["sldc_min_over_peak"],
          "pct_time_above": sv["ii_load_duration"]["pct_time_above"]}
    v1_acc = json.loads((V1_CACHE / "acceptance.json").read_text(encoding="utf-8"))
    v1_ldc = v1_acc["shape_validation"]["ii_load_duration"]
    v6["v1_for_reference"] = {k: v1_ldc[k] for k in ("max_abs_diff_pct_time", "mean_abs_diff_pct_time",
                                                     "feeder_min_over_peak")}
    # V6 pass rule (user decision 2026-11-20, before any v2 result): mean |diff % time| <= v1's recorded value
    v6["pass_rule"] = ("mean absolute difference in % time above each level (v1 shape_validation computation "
                       "unchanged) no larger than v1's recorded value (results/year_2024/acceptance.json)")
    v6["threshold_v1_mean_abs_diff_pct_time"] = v1_ldc["mean_abs_diff_pct_time"]
    v6["passed"] = bool(v6["mean_abs_diff_pct_time"] <= v1_ldc["mean_abs_diff_pct_time"])
    v6["reported_without_pass_rule"] = ["max_abs_diff_pct_time", "feeder_min_over_peak (SLDC 0.168)",
                                        "monthly peak time (item iii)"]
    peak_time = {"no_pass_rule": True, "label": sv["iii_monthly_peak_time"]["label"],
                 "months": sv["iii_monthly_peak_time"]["months"],
                 "v1_feeder": [m["feeder_peak_time"] for m in v1_acc["shape_validation"]["iii_monthly_peak_time"]["months"]]}

    # ---- DT peak loadings vs v1 -------------------------------------------------------
    v1_dt = {r["dt"]: r for r in v1_acc["dt_loading"]}
    dt_rows = []
    for r in acc["dt_loading"]:
        o = v1_dt[r["dt"]]
        dt_rows.append({"dt": r["dt"], "bus": r["bus"], "flagged_bus": r["bus"] in FLAG_BUSES,
                        **{f"v2_max_{p}_pu": r[f"max_load_{p}_pu"] for p in "abc"},
                        **{f"v1_max_{p}_pu": o[f"max_load_{p}_pu"] for p in "abc"},
                        **{f"v2_hours_over_1pu_{p}": r[f"hours_over_1pu_{p}"] for p in "abc"},
                        **{f"v1_hours_over_1pu_{p}": o[f"hours_over_1pu_{p}"] for p in "abc"}})

    # ---- twins and lockstep on the generated data --------------------------------------
    uniq, curve_id = np.unique(lib.kw, axis=0, return_inverse=True)
    curve_id = curve_id.ravel()
    zero = np.flatnonzero(~uniq.any(axis=1))
    zc = int(zero[0]) if len(zero) else -1
    curve = curve_id[rows]
    dt_idx = pd.factorize(hhs.dt)[0]
    n_dt = int(dt_idx.max()) + 1
    nc = int(curve_id.max()) + 1
    day = np.arange(T)[None, :]
    g_feed = DR.group_sizes(day * nc + curve)
    g_dt = DR.group_sizes((day * n_dt + dt_idx[:, None]) * nc + curve)
    nz = curve != zc
    twins = {"share_household_days_with_twin_feeder": _r((g_feed >= 2).mean()),
             "share_household_days_with_twin_same_dt": _r((g_dt >= 2).mean()),
             "share_nonzero_household_days_with_twin_same_dt": _r((g_dt[nz] >= 2).mean()),
             "largest_group_feeder_nonzero": int(g_feed[nz].max()),
             "largest_group_same_dt_nonzero": int(g_dt[nz].max()),
             "largest_group_per_dt": {d: int(g_dt[hhs.dt.to_numpy() == d].max()) for d in sorted(set(hhs.dt))}}
    lock = DR.lockstep(curve)

    # ---- continuation, truncation by month, counts ------------------------------------
    cont = sel.by_continuation.to_numpy().reshape(len(hh_ids), T)
    month = days.month.to_numpy()
    zrange = {}
    for s in lib.households:
        opt = G.candidate_options(lib, s, G.GenOptions(temperature_matching=False))
        z = np.where(opt >= 0, lib.days.z.to_numpy()[np.maximum(opt, 0)], np.nan)
        zrange[s] = (lib.z_delhi > np.nanmax(z, axis=1)) | (lib.z_delhi < np.nanmin(z, axis=1))
    out_z = np.array(list(zrange.values()))                                   # (56, 366)
    trunc = {"definition": "z_D outside the range of z_P over the source's same-type candidates within "
                           "+/-30 days, per pool source and 2024 day (standardised-anomaly basis); the "
                           "absolute-temperature truncation is results/layer3_v2/source_checks.json truncation_56",
             "all": _r(out_z.mean()),
             "by_month": {int(m): _r(out_z[:, month == m].mean()) for m in range(1, 13)}}
    run_info = json.loads((cache / "run_info.json").read_text(encoding="utf-8"))
    res = {
        "created": time.strftime("%Y-%m-%d %H:%M"), "bands_file": "results/layer3_v2/validation_bands.json (commit A)",
        "simulated_side": "honest households (not thieves), true load (x f if calibrated), all 366 days; median (V2 mean) "
                          "within source, then over sources",
        "honest_households": int(honest.sum()), "households": int(len(hh_ids)),
        "V": vres, "V6": v6, "monthly_peak_time_vs_sldc_p67": peak_time,
        "dt_peak_loading_vs_v1": dt_rows, "flagged_buses": list(FLAG_BUSES),
        "twins": twins, "lockstep": lock,
        "continuation_share": _r(cont.mean()), "continuation_share_days_2_366": _r(cont[:, 1:].mean()),
        "truncation_z_by_month": trunc,
        "counts_per_bus": run_info["counts"], "households_total": run_info["households"],
        "seconds": round(time.perf_counter() - t0, 1)}
    OUT.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    res["all_V_passed"] = bool(all(v["passed"] for k, v in vres.items() if v.get("pass_rule")) and v6["passed"])
    OUT.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("V", "V6", "continuation_share", "all_V_passed")}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
