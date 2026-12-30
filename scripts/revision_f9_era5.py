"""Paper revision F9 (reviewer comment 6: one simulated load year): ERA5 2 m temperature of the F9 candidate years
on their NATIVE calendars, processed exactly as the frozen 2024 files.

The request and processing are the F5 amendment-1 / F5b route (``reanalysis-era5-single-levels-timeseries``, point
28.50 N 77.25 E, validated in results/revision/f5/era5_timeseries_validation.json), imported from
``scripts/revision_f5_era5_years.py`` unchanged:

- 15-min IST series (the thermal model's ambient): ``to_ist_15min`` (K - 273.15, UTC + 5:30 naive IST, linear in
  time to 15-min steps) on year Y's own calendar (365 or 366 days, NOT mapped onto 2024);
- daily IST means (the load generator's Delhi temperature, ``generator_v2.load_era5_v2``): ``download_era5.daily_mean_ist``
  (mean of the 24 hourly values whose IST time falls on the IST day), as the frozen
  ``data/era5/v2_regions/era5_t2m_delhi_2024_daily_ist.parquet``.

Commands (worktree root)::

    python scripts/revision_f9_era5.py download     # CDS job -> data/era5_years_f9/timeseries (git-ignored)
    python scripts/revision_f9_era5.py convert      # per-year parquet files + results/revision/f9/era5_f9_meta.json

``convert`` also checks (a) every hour the new file shares with the F5 time-series file is within 1e-4 K, (b) the F5
time-series route reproduces the frozen 2024 daily means and 15-min series within 1e-4 degC (float32 rounding, as F5).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

DATA = ROOT / "data" / "era5_years_f9"
TS_DIR = DATA / "timeseries"
OUT = ROOT / "results" / "revision" / "f9"
META = OUT / "era5_f9_meta.json"
TS_DATASET = "reanalysis-era5-single-levels-timeseries"
TS_POINT = (28.5, 77.25)
FIRST_UTC, LAST_UTC = "2017-12-31", "2023-12-31"     # covers every candidate year 2018..2023 (IST needs the day before)
CANDIDATES = (2023, 2022, 2019, 2018)               # 2020, 2021 excluded by the year rule (COVID-19)
FROZEN_DAILY = ROOT / "data" / "era5" / "v2_regions" / "era5_t2m_delhi_2024_daily_ist.parquet"   # read only
FROZEN_15MIN = ROOT / "data" / "era5" / "era5_t2m_delhi_2024_ist_15min.parquet"                  # read only


def _mod(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def f5():
    return _mod("revision_f5_era5_years_f9", "scripts/revision_f5_era5_years.py")


def dl():
    return _mod("download_era5_f9", "scripts/download_era5.py")


def ts_request() -> dict:
    return {"variable": ["2m_temperature"], "location": {"longitude": TS_POINT[1], "latitude": TS_POINT[0]},
            "date": [f"{FIRST_UTC}/{LAST_UTC}"], "data_format": "netcdf"}


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8", newline="\n")


def ts_file() -> Path:
    files = sorted((TS_DIR / "unzipped").glob("*.nc"))
    if len(files) != 1:
        raise SystemExit(f"STOP: expected one .nc in {TS_DIR / 'unzipped'}, found {len(files)}")
    return files[0]


def cmd_download(args) -> int:
    m = dl()
    req = ts_request()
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
    (TS_DIR / "unzipped").mkdir(exist_ok=True)
    if zipfile.is_zipfile(target):
        with zipfile.ZipFile(target) as z:
            names = [n for n in z.namelist() if n.endswith(".nc")]
            if len(names) != 1:
                raise SystemExit(f"STOP: {len(names)} .nc files in {target.name}")
            z.extract(names[0], TS_DIR / "unzipped")
    else:
        target.replace(TS_DIR / "unzipped" / target.with_suffix(".nc").name)
    print("downloaded", ts_file())
    return 0


def ts_hourly_f9() -> pd.Series:
    import xarray as xr
    with xr.open_dataset(ts_file()) as ds:
        lat, lon = float(ds["latitude"]), float(ds["longitude"])
        if (lat, lon) != TS_POINT:
            raise SystemExit(f"STOP: time-series point {lat}, {lon} is not 28.50 N 77.25 E")
        s = ds["t2m"].to_series()
    s.index = pd.to_datetime(s.index)
    exp = pd.date_range(f"{FIRST_UTC} 00:00", f"{LAST_UTC} 23:00", freq="h")
    if not s.index.equals(exp):
        raise SystemExit(f"STOP: time-series hours differ from {FIRST_UTC} .. {LAST_UTC}")
    return s


def daily_path(year: int) -> Path:
    return DATA / f"era5_t2m_delhi_{year}_daily_ist.parquet"


def ist15_path(year: int) -> Path:
    return DATA / f"era5_t2m_delhi_{year}_ist_15min.parquet"


def daily_ist(hourly_k: pd.Series, year: int) -> pd.Series:
    """The frozen v2 rule (download_era5.daily_mean_ist) on year Y's own IST days."""
    return dl().daily_mean_ist(hourly_k - 273.15, f"{year}-01-01", f"{year}-12-31")


def cmd_convert(args) -> int:
    r1 = f5()
    new = ts_hourly_f9()
    old, grid = r1.ts_hourly()                   # F5 time-series file (2014-12-31 .. 2024-12-31), read only
    c = new.index.intersection(old.index)
    d = (new.loc[c].astype(float) - old.loc[c].astype(float)).abs()
    overlap = {"hours": int(len(c)), "max_abs_diff_k": float(d.max()), "hours_diff_gt_1e-4_k": int((d > 1e-4).sum())}
    # 2024 route check: the time-series route against the frozen 2024 files (F5 file covers 2024)
    fz_daily = pd.read_parquet(FROZEN_DAILY).set_index("date").t2m_mean_c
    ts24_daily = daily_ist(old, 2024)
    dd = np.abs(ts24_daily.to_numpy() - fz_daily.reindex(ts24_daily.index).to_numpy())
    fz15 = pd.read_parquet(FROZEN_15MIN)
    ts24_15 = r1.to_ist_15min(old, 2024)
    d15 = np.abs(ts24_15.to_numpy() - fz15.t2m_c.to_numpy())
    route = {"daily_days": int(len(dd)), "daily_max_abs_diff_c": float(dd.max()),
             "daily_days_diff_gt_1e-4_c": int((dd > 1e-4).sum()),
             "ist15_steps": int(len(d15)), "ist15_max_abs_diff_c": float(d15.max()),
             "ist15_steps_diff_gt_1e-4_c": int((d15 > 1e-4).sum()),
             "ist15_timestamps_identical": bool((pd.DatetimeIndex(fz15.timestamp) == ts24_15.index).all())}
    ok = overlap["hours_diff_gt_1e-4_k"] == 0 and route["daily_days_diff_gt_1e-4_c"] == 0 and \
        route["ist15_steps_diff_gt_1e-4_c"] == 0 and route["ist15_timestamps_identical"]
    meta = {"what": "ERA5 2 m temperature at 28.50 N 77.25 E for the F9 candidate years, native calendars",
            "dataset": TS_DATASET, "request": ts_request(), "grid_point": grid,
            "request_record": json.loads((TS_DIR / "request.json").read_text()) if (TS_DIR / "request.json").exists() else None,
            "processing": {"ist_15min": "scripts/revision_f5_era5_years.py to_ist_15min (imported unchanged)",
                           "daily_ist": "scripts/download_era5.py daily_mean_ist (imported unchanged)"},
            "overlap_with_f5_timeseries_file": overlap, "route_check_2024_vs_frozen": route,
            "passed_rule": "every overlapping hour within 1e-4 K; the time-series route within 1e-4 degC of the frozen "
                           "2024 daily and 15-min files (float32 rounding, as F5)",
            "passed": bool(ok), "years": {}}
    if not ok:
        _write(META, meta)
        print("STOP: ERA5 checks failed", json.dumps({"overlap": overlap, "route": route}, indent=1))
        return 1
    DATA.mkdir(parents=True, exist_ok=True)
    for y in CANDIDATES:
        t15 = r1.to_ist_15min(new, y)
        dly = daily_ist(new, y)
        pd.DataFrame({"timestamp": t15.index, "t2m_c": t15.to_numpy()}).to_parquet(ist15_path(y), index=False)
        pd.DataFrame({"date": dly.index, "t2m_mean_c": dly.to_numpy()}).to_parquet(daily_path(y), index=False)
        n_days = 366 if pd.Timestamp(year=y, month=1, day=1).is_leap_year else 365
        meta["years"][str(y)] = {
            "ist15_file": str(ist15_path(y).relative_to(ROOT)).replace("\\", "/"),
            "daily_file": str(daily_path(y).relative_to(ROOT)).replace("\\", "/"),
            "steps": int(len(t15)), "days": int(len(dly)), "expected_days": n_days,
            "complete": bool(len(dly) == n_days and len(t15) == 96 * n_days and not dly.isna().any()
                             and not t15.isna().any()),
            "t2m_c": {"min": round(float(t15.min()), 2), "max": round(float(t15.max()), 2),
                      "mean": round(float(t15.mean()), 2)},
            "monthly_mean_c": {str(k): round(float(v), 2) for k, v in t15.groupby(t15.index.month).mean().items()}}
    fz = fz15.t2m_c
    meta["year_2024_frozen"] = {"min": round(float(fz.min()), 2), "max": round(float(fz.max()), 2),
                                "mean": round(float(fz.mean()), 2)}
    _write(META, meta)
    print(json.dumps({"overlap": overlap, "route": route,
                      "years": {y: (v["days"], v["complete"], v["t2m_c"]) for y, v in meta["years"].items()}}, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("download").set_defaults(fn=cmd_download)
    sub.add_parser("convert").set_defaults(fn=cmd_convert)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
