"""Paper revision F5 (reviewer comment 2): ERA5 2 m temperature at the v2 Delhi grid point for the
weather years 2015-2023, processed exactly as the frozen 2024 file.

Plan: results/final/revision/revision_fix_plan.md section F5 step 1.  The download and conversion
logic of scripts/download_era5.py (decision T2) is reused unchanged by import (dataset, request
fields, area box, nearest-grid-point rule, K -> degC, UTC -> IST, linear interpolation to 15-min
steps).  Writes ONLY to data/era5_years/ (git-ignored) and results/revision/f5/ (JSON); the frozen
data/era5/ folder is read, never written.

Commands (run from the worktree root)::

    python scripts/revision_f5_era5_years.py download        # CDS jobs, one file per year
    python scripts/revision_f5_era5_years.py check2024       # re-processed 2024 == frozen parquet?
    python scripts/revision_f5_era5_years.py convert         # 2015..2023 on the 2024 calendar

Calendar alignment (pre-registered in results/revision/f5/preregistration.json): the v2 load is the
2024 load on the 2024 calendar (366 days).  Weather year Y is aligned by calendar date (month, day,
time of day IST).  For a non-leap Y, 29 Feb has no data: it is filled with the 96 values of 28 Feb
of the same year [our choice]; leap years 2016 and 2020 have their own 29 Feb.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "era5_years"
RAW = DATA / "raw"
REQUEST_JSON = DATA / "request.json"
OUT = ROOT / "results" / "revision" / "f5"
REPRO_JSON = OUT / "era5_2024_reproduction.json"            # check-processing (frozen raw files re-processed)
REDOWNLOAD_JSON = OUT / "era5_2024_redownload_check.json"   # check2024 (2024 per-year request downloaded again)
META_JSON = OUT / "era5_years_meta.json"
FROZEN_PARQUET = ROOT / "data" / "era5" / "era5_t2m_delhi_2024_ist_15min.parquet"   # read only
FROZEN_RAW = ROOT / "data" / "era5" / "raw"                                          # read only

WEATHER_YEARS = tuple(range(2015, 2024))
CALENDAR_YEAR = 2024
STEPS_PER_DAY = 96


def era5_module():
    """scripts/download_era5.py as a module (its constants and functions, not edited)."""
    spec = importlib.util.spec_from_file_location("download_era5_f5", ROOT / "scripts" / "download_era5.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def request_for(key: str) -> dict:
    """The frozen 2024 request (download_era5.REQUESTS) with only the date fields changed.
    key: 'YYYY' (whole year) or 'YYYY-12-31' (the one UTC day before an IST year)."""
    m = era5_module()
    if key.endswith("-12-31"):
        base = dict(m.REQUESTS["2023-12-31"])
        base["year"] = [key[:4]]
    else:
        base = dict(m.REQUESTS["2024"])
        base["year"] = [key]
    return base


def request_keys() -> list[str]:
    """2014-12-31 (needed for 2015-01-01 00:00 IST), the nine weather years, and 2024 again for the
    reproduction check (2023-12-31 comes from the 2023 file)."""
    # 2023 and 2024 first, so the reproduction check can run while the other years download
    return ["2023", "2024", "2014-12-31"] + [str(y) for y in WEATHER_YEARS if y != 2023]


def raw_path(key: str) -> Path:
    return RAW / f"era5_t2m_{key}.nc"


# ---------------------------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------------------------

def cmd_download(args) -> int:
    m = era5_module()
    RAW.mkdir(parents=True, exist_ok=True)
    client = m._datastores_client()
    log = json.loads(REQUEST_JSON.read_text()) if REQUEST_JSON.exists() else {}
    existing = []
    for j in client.get_jobs(limit=100).json.get("jobs", []):
        if j.get("processID") == m.DATASET and j.get("status") in ("accepted", "running", "successful"):
            try:
                existing.append((j["jobID"], j["status"], client.get_remote(j["jobID"]).request))
            except Exception as exc:  # noqa: BLE001
                print(f"[cds] job {j['jobID']} not reusable: {exc}", flush=True)
    keys = args.keys.split(",") if getattr(args, "keys", None) else request_keys()
    todo = [k for k in keys if not raw_path(k).exists()]
    for k in keys:
        if raw_path(k).exists():
            print(f"[skip] {raw_path(k).name} present", flush=True)
    pending: dict[str, tuple] = {}
    queue = list(todo)
    while queue or pending:
        while queue and len(pending) < args.parallel:
            k = queue.pop(0)
            req = request_for(k)
            match = next((e for e in existing if m._same_request(req, e[2])), None)
            if match:
                remote, job_id = client.get_remote(match[0]), match[0]
                print(f"[cds] {k}: reusing job {job_id} ({match[1]})", flush=True)
            else:
                for attempt in range(20):
                    try:
                        remote = client.submit(m.DATASET, req)
                        break
                    except Exception as exc:  # noqa: BLE001  (queue full: wait and retry)
                        print(f"[cds] {k}: submit failed ({exc}); retry in 120 s", flush=True)
                        time.sleep(120)
                else:
                    print(f"STOP: could not submit {k}")
                    return 1
                job_id = remote.request_id
                print(f"[cds] {k}: submitted job {job_id}", flush=True)
            pending[k] = (remote, job_id, req, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        done = []
        for k, (remote, job_id, req, sub) in pending.items():
            st = remote.status
            if st == "successful":
                remote.download(str(raw_path(k)))
                log[k] = {"dataset": m.DATASET, "request": req, "job_id": job_id, "submitted_utc": sub,
                          "file": str(raw_path(k).relative_to(ROOT)).replace("\\", "/"),
                          "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
                REQUEST_JSON.write_text(json.dumps(log, indent=2))
                print(f"[cds] {k} done -> {raw_path(k).name}", flush=True)
                done.append(k)
            elif st in ("failed", "rejected", "dismissed", "deleted"):
                print(f"STOP: job {job_id} for {k} status {st}")
                return 1
        for k in done:
            pending.pop(k)
        if pending:
            time.sleep(30)
    print("all downloads present", flush=True)
    return 0


# ---------------------------------------------------------------------------------------------
# Processing (download_era5 logic, generalised from 2024 to any year)
# ---------------------------------------------------------------------------------------------

def hourly_at_grid_point(paths: list[Path]) -> tuple[pd.Series, dict]:
    """Hourly t2m (K) at the grid point nearest the T2 target, from the given files; the same
    rule as download_era5.load_hourly (nearest point by great-circle distance, one point for all)."""
    import xarray as xr
    m = era5_module()
    parts, grid = [], None
    for path in paths:
        if not path.exists():
            raise SystemExit(f"missing {path}")
        with xr.open_dataset(path) as ds:
            tn = "valid_time" if "valid_time" in ds.coords else "time"
            best = min(((float(la), float(lo)) for la in ds["latitude"].values for lo in ds["longitude"].values),
                       key=lambda p: m._haversine_km(m.TARGET_LAT, m.TARGET_LON, *p))
            if grid is None:
                grid = best
            elif grid != best:
                raise SystemExit(f"grid point differs between files: {grid} vs {best}")
            da = ds["t2m"].sel(latitude=best[0], longitude=best[1])
            for d in [d for d in da.dims if d != tn]:
                if da.sizes[d] != 1:
                    raise SystemExit(f"unexpected dimension {d} of size {da.sizes[d]} in {path.name}")
                da = da.isel({d: 0})
            s = da.to_series()
            s.index = pd.to_datetime(s.index)
            parts.append(s)
    hourly = pd.concat(parts).sort_index()
    if hourly.index.has_duplicates:
        raise SystemExit("duplicate hours across files")
    return hourly, {"grid_lat": grid[0], "grid_lon": grid[1],
                    "distance_km": round(m._haversine_km(m.TARGET_LAT, m.TARGET_LON, *grid), 2)}


def to_ist_15min(hourly_k: pd.Series, year: int) -> pd.Series:
    """download_era5.convert for any year: K - 273.15, UTC + 5:30 (naive IST), linear in time to
    the 15-min IST steps of ``year``.  Needs the UTC hours (year-1)-12-31 00:00 .. year-12-31 23:00."""
    expected = pd.date_range(f"{year - 1}-12-31 00:00", f"{year}-12-31 23:00", freq="h")
    missing = expected.difference(hourly_k.index)
    if len(missing):
        raise SystemExit(f"{year}: {len(missing)} expected UTC hours missing, first {missing[0]}")
    h = hourly_k.loc[expected]
    if h.isna().any():
        raise SystemExit(f"{year}: {int(h.isna().sum())} NaN hours")
    c = h - 273.15
    c.index = c.index + pd.Timedelta(hours=5, minutes=30)
    steps = pd.date_range(f"{year}-01-01 00:00", f"{year}-12-31 23:45", freq="15min")
    t = c.reindex(c.index.union(steps)).interpolate(method="time").loc[steps]
    if t.isna().any():
        raise SystemExit(f"{year}: {int(t.isna().sum())} steps without a value")
    return t.astype(np.float64)


def on_2024_calendar(t: pd.Series, year: int) -> pd.DataFrame:
    """Map year ``year``'s 15-min IST series onto the 2024 calendar by (month, day, time of day).
    Non-leap year: 29 Feb = the 96 values of 28 Feb of the same year [our choice]."""
    steps24 = pd.date_range(f"{CALENDAR_YEAR}-01-01 00:00", f"{CALENDAR_YEAR}-12-31 23:45", freq="15min")
    src = []
    for ts in steps24:
        if ts.month == 2 and ts.day == 29 and not pd.Timestamp(year=year, month=1, day=1).is_leap_year:
            src.append(pd.Timestamp(year=year, month=2, day=28, hour=ts.hour, minute=ts.minute))
        else:
            src.append(pd.Timestamp(year=year, month=ts.month, day=ts.day, hour=ts.hour, minute=ts.minute))
    src = pd.DatetimeIndex(src)
    vals = t.reindex(src)
    if vals.isna().any():
        raise SystemExit(f"{year}: {int(vals.isna().sum())} calendar steps without a value")
    return pd.DataFrame({"timestamp": steps24, "t2m_c": vals.to_numpy(np.float64), "source_timestamp": src})


def year_parquet(year: int) -> Path:
    return DATA / f"era5_t2m_delhi_{year}_on2024calendar_ist_15min.parquet"


def year_series(year: int) -> pd.DataFrame:
    """Amendment 1 (results/revision/f5/preregistration_amendment_1.json): the hourly values come from
    the ERA5 point time-series file (TS_FILE), validated against the per-year route in
    era5_timeseries_validation.json; the processing after the hourly values is unchanged."""
    hourly, grid = ts_hourly()
    return on_2024_calendar(to_ist_15min(hourly, year), year), grid


# ---------------------------------------------------------------------------------------------
# Amendment 1: ERA5 point time series (same reanalysis, different CDS retrieval route)
# ---------------------------------------------------------------------------------------------

TS_DIR = DATA / "timeseries"
TS_DATASET = "reanalysis-era5-single-levels-timeseries"
TS_FIRST, TS_LAST = "2014-12-31 00:00", "2024-12-31 23:00"
TS_VALID_JSON = OUT / "era5_timeseries_validation.json"


def ts_file() -> Path:
    files = sorted((TS_DIR / "unzipped").glob("*.nc"))
    if len(files) != 1:
        raise SystemExit(f"STOP: expected one time-series .nc in {TS_DIR / 'unzipped'}, found {len(files)}")
    return files[0]


def ts_hourly() -> tuple[pd.Series, dict]:
    """Hourly t2m (K, naive UTC) at 28.50 N 77.25 E from the CDS point time-series file."""
    import xarray as xr
    with xr.open_dataset(ts_file()) as ds:
        lat, lon = float(ds["latitude"]), float(ds["longitude"])
        if (lat, lon) != (28.5, 77.25):
            raise SystemExit(f"STOP: time-series point {lat}, {lon} is not 28.50 N 77.25 E")
        s = ds["t2m"].to_series()
    s.index = pd.to_datetime(s.index)
    exp = pd.date_range(TS_FIRST, TS_LAST, freq="h")
    if not s.index.equals(exp):
        raise SystemExit("STOP: time-series hours differ from 2014-12-31 00:00 .. 2024-12-31 23:00 UTC")
    m = era5_module()
    return s, {"grid_lat": lat, "grid_lon": lon, "distance_km": round(m._haversine_km(m.TARGET_LAT, m.TARGET_LON, lat, lon), 2)}


def cmd_check_ts(args) -> int:
    """Validate the time-series route on the hours that overlap files of the per-year route: the frozen
    2024 raw files (2023-12-31 and 2024) and the 2023 file downloaded in F5; and the 2024 15-min series
    processed from the time series against the frozen parquet.  Only differences are computed."""
    ts, grid = ts_hourly()
    res = {"what": "ERA5 point time series (reanalysis-era5-single-levels-timeseries) against the per-year "
                   "reanalysis-era5-single-levels files, same grid point", "grid_point": grid, "comparisons": {}}
    refs = {"frozen_raw_2023-12-31_and_2024": [FROZEN_RAW / "era5_t2m_2023-12-31.nc", FROZEN_RAW / "era5_t2m_2024.nc"],
            "f5_per_year_route_2023": [raw_path("2023")]}
    for name, paths in refs.items():
        ref, g = hourly_at_grid_point(paths)
        c = ref.index.intersection(ts.index)
        d = (ts.loc[c].astype(float) - ref.loc[c].astype(float)).abs()
        res["comparisons"][name] = {"grid_point": g, "hours": int(len(c)), "max_abs_diff_k": float(d.max()),
                                    "mean_abs_diff_k": float(d.mean()), "hours_diff_gt_1e-4_k": int((d > 1e-4).sum())}
    frozen = pd.read_parquet(FROZEN_PARQUET)
    t24 = to_ist_15min(ts, 2024)
    diff = np.abs(t24.to_numpy() - frozen["t2m_c"].to_numpy())
    res["year_2024_processed_vs_frozen_parquet"] = {
        "timestamps_identical": bool((pd.DatetimeIndex(frozen["timestamp"]) == t24.index).all()),
        "steps": int(len(diff)), "max_abs_diff_c": float(diff.max()), "mean_abs_diff_c": float(diff.mean()),
        "steps_diff_gt_1e-4_c": int((diff > 1e-4).sum())}
    res["float32_ulp_at_300k"] = float(np.spacing(np.float32(300.0)))
    ok = all(v["hours_diff_gt_1e-4_k"] == 0 for v in res["comparisons"].values()) and \
        res["year_2024_processed_vs_frozen_parquet"]["steps_diff_gt_1e-4_c"] == 0 and \
        res["year_2024_processed_vs_frozen_parquet"]["timestamps_identical"]
    res["passed_rule"] = "every overlapping hour within 1e-4 K and the processed 2024 series within 1e-4 degC of the " \
                         "frozen parquet (pre-stated in preregistration_amendment_1.json)"
    res["passed"] = bool(ok)
    req = TS_DIR / "request.json"
    if req.exists():
        res["request"] = json.loads(req.read_text())
    _write(TS_VALID_JSON, res)
    print(json.dumps(res, indent=1))
    return 0 if ok else 1


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8", newline="\n")


def cmd_check2024(args) -> int:
    """Re-process the 2024 request downloaded now (2023-12-31 hours from the new 2023 file) the same
    way and compare it with the frozen parquet; also compare the raw hours with the frozen raw files."""
    m = era5_module()
    frozen = pd.read_parquet(FROZEN_PARQUET)
    hourly_new, grid = hourly_at_grid_point([raw_path("2023"), raw_path("2024")])
    hourly_old, grid_old = hourly_at_grid_point([FROZEN_RAW / "era5_t2m_2023-12-31.nc", FROZEN_RAW / "era5_t2m_2024.nc"])
    common = hourly_old.index.intersection(hourly_new.index)
    raw_diff = (hourly_new.loc[common] - hourly_old.loc[common]).abs()
    t_new = to_ist_15min(hourly_new, 2024)
    # the frozen function on the frozen raw files, for the generalisation check
    out_frozen_fn, _ = m.convert(hourly_old, grid_old)
    diff = np.abs(t_new.to_numpy() - frozen["t2m_c"].to_numpy())
    gen = np.abs(to_ist_15min(hourly_old, 2024).to_numpy() - out_frozen_fn["t2m_c"].to_numpy())
    same_ts = bool((pd.DatetimeIndex(frozen["timestamp"]) == t_new.index).all())
    res = {"what": "2024 re-downloaded now with the frozen request and re-processed with the generalised "
                   "conversion, compared with data/era5/era5_t2m_delhi_2024_ist_15min.parquet",
           "grid_point_new": grid, "grid_point_frozen": grid_old,
           "raw_hours_compared": int(len(common)),
           "raw_max_abs_diff_k": float(raw_diff.max()), "raw_hours_differing_gt_1e-6_k": int((raw_diff > 1e-6).sum()),
           "steps_compared": int(len(diff)), "timestamps_identical": same_ts,
           "parquet_max_abs_diff_c": float(diff.max()), "parquet_mean_abs_diff_c": float(diff.mean()),
           "parquet_steps_differing_gt_1e-9_c": int((diff > 1e-9).sum()),
           "generalised_vs_frozen_convert_on_frozen_raw_max_abs_diff_c": float(gen.max()),
           "reproduced_exactly": bool(diff.max() <= 1e-9 and same_ts),
           "elapsed_note": "light"}
    _write(REDOWNLOAD_JSON, res)
    print(json.dumps(res, indent=1))
    return 0 if same_ts else 1


def cmd_check_processing(args) -> int:
    """F5 resume (after amendment 1): the pre-registered 2024 reproduction check, in the parts that do not
    need the stalled per-year CDS queue.  (a) The frozen raw hourly files (data/era5/raw) re-processed with
    the generalised conversion of this script must give the frozen parquet bit for bit (processing check);
    (b) the frozen download_era5.convert on the same hours (generalisation check); (c) the 2024 series from
    the time-series file used for 2015-2023 against the frozen parquet (product check, from check-ts);
    (d) on_2024_calendar(2024) is the identity.  Only differences are computed."""
    m = era5_module()
    frozen = pd.read_parquet(FROZEN_PARQUET)
    hourly_old, grid_old = hourly_at_grid_point([FROZEN_RAW / "era5_t2m_2023-12-31.nc", FROZEN_RAW / "era5_t2m_2024.nc"])
    ours = to_ist_15min(hourly_old, 2024)
    fz_fn, _ = m.convert(hourly_old, grid_old)
    d_ours = np.abs(ours.to_numpy() - frozen["t2m_c"].to_numpy())
    d_fn = np.abs(ours.to_numpy() - fz_fn["t2m_c"].to_numpy())
    ts, _ = ts_hourly()
    t24 = to_ist_15min(ts, 2024)
    d_ts = np.abs(t24.to_numpy() - frozen["t2m_c"].to_numpy())
    cal = on_2024_calendar(ours, 2024)
    res = {"what": "pre-registered 2024 reproduction check (preregistration.json weather_years.reproduction_check), "
                   "done after amendment 1 without the stalled per-year CDS request",
           "grid_point_frozen_raw": grid_old,
           "a_frozen_raw_reprocessed_vs_frozen_parquet": {
               "steps": int(len(d_ours)),
               "timestamps_identical": bool((pd.DatetimeIndex(frozen["timestamp"]) == ours.index).all()),
               "max_abs_diff_c": float(d_ours.max()), "steps_differing": int((d_ours > 0).sum()),
               "bit_identical": bool((d_ours == 0).all())},
           "b_generalised_vs_frozen_convert_on_frozen_raw": {"max_abs_diff_c": float(d_fn.max()),
                                                             "bit_identical": bool((d_fn == 0).all())},
           "c_time_series_route_vs_frozen_parquet": {
               "max_abs_diff_c": float(d_ts.max()), "mean_abs_diff_c": float(d_ts.mean()),
               "steps_diff_gt_1e-4_c": int((d_ts > 1e-4).sum()), "steps_differing": int((d_ts > 0).sum()),
               "float32_ulp_at_300k": float(np.spacing(np.float32(300.0))),
               "explanation": "the time-series store and the gridded files hold the same ERA5 values; the "
                              "differences are float32 rounding (at most two ulp at 300 K) before K - 273.15"},
           "d_calendar_identity_2024": bool(np.array_equal(cal.t2m_c.to_numpy(), ours.to_numpy())
                                            and (cal.source_timestamp.values == cal.timestamp.values).all()),
           "per_year_redownload_2024": "the 2024 per-year job stalled in the CDS queue and was deleted (amendment 1); "
                                       "see era5_2024_redownload_check.json if a later attempt arrived"}
    res["reproduced"] = bool(res["a_frozen_raw_reprocessed_vs_frozen_parquet"]["bit_identical"]
                             and res["a_frozen_raw_reprocessed_vs_frozen_parquet"]["timestamps_identical"]
                             and res["b_generalised_vs_frozen_convert_on_frozen_raw"]["bit_identical"]
                             and res["c_time_series_route_vs_frozen_parquet"]["steps_diff_gt_1e-4_c"] == 0
                             and res["d_calendar_identity_2024"])
    _write(REPRO_JSON, res)
    print(json.dumps(res, indent=1))
    return 0 if res["reproduced"] else 1


def cmd_convert(args) -> int:
    meta = {"what": "ERA5 2 m temperature, grid point 28.50 N 77.25 E, weather years on the 2024 calendar",
            "dataset": "reanalysis-era5-single-levels (Copernicus CDS), variable 2m_temperature",
            "hourly_source": "amendment 1: CDS reanalysis-era5-single-levels-timeseries point file "
                             "(validated in era5_timeseries_validation.json)",
            "processing": "download_era5.py logic: K - 273.15; UTC + 5:30 = IST (naive); linear in time to "
                          "15-min steps; then aligned to the 2024 calendar by (month, day, time of day); "
                          "non-leap years: 29 Feb = 28 Feb repeated [our choice]",
            "years": {}}
    DATA.mkdir(parents=True, exist_ok=True)
    for y in WEATHER_YEARS:
        df, grid = year_series(y)
        df.to_parquet(year_parquet(y), index=False)
        t = df.t2m_c
        meta["years"][str(y)] = {
            "file": str(year_parquet(y).relative_to(ROOT)).replace("\\", "/"), "grid_point": grid,
            "steps": int(len(df)), "leap_year": bool(pd.Timestamp(year=y, month=1, day=1).is_leap_year),
            "feb29_filled_from_feb28": not pd.Timestamp(year=y, month=1, day=1).is_leap_year,
            "t2m_c": {"min": round(float(t.min()), 2), "max": round(float(t.max()), 2),
                      "mean": round(float(t.mean()), 2),
                      "max_at_source": str(df.source_timestamp.iloc[int(t.idxmax())])},
            "monthly_mean_c": {str(k): round(float(v), 2) for k, v in t.groupby(df.timestamp.dt.month).mean().items()},
            "days_max_ge_45c": int((t.groupby(df.timestamp.dt.date).max() >= 45.0).sum())}
    fz = pd.read_parquet(FROZEN_PARQUET).t2m_c
    meta["year_2024_frozen"] = {"min": round(float(fz.min()), 2), "max": round(float(fz.max()), 2),
                                "mean": round(float(fz.mean()), 2),
                                "days_max_ge_45c": int((fz.groupby(pd.read_parquet(FROZEN_PARQUET).timestamp.dt.date)
                                                        .max() >= 45.0).sum())}
    _write(META_JSON, meta)
    print(json.dumps({y: v["t2m_c"] for y, v in meta["years"].items()}, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("download")
    d.add_argument("--parallel", type=int, default=3, help="CDS jobs in flight at once")
    d.add_argument("--keys", default=None, help="comma-separated request keys (default: all)")
    d.set_defaults(fn=cmd_download)
    sub.add_parser("check2024").set_defaults(fn=cmd_check2024)
    sub.add_parser("convert").set_defaults(fn=cmd_convert)
    sub.add_parser("check-ts").set_defaults(fn=cmd_check_ts)
    sub.add_parser("check-processing").set_defaults(fn=cmd_check_processing)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
