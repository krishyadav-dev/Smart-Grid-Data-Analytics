"""
Download and prepare ERA5 2 m air temperature for the thermal engine (Layer 3, decision T2).

Source: Copernicus Climate Data Store, dataset ``reanalysis-era5-single-levels``
(Hersbach et al., 2020, Q. J. R. Meteorol. Soc. 146(730):1999-2049,
doi:10.1002/qj.3803). Licence: Copernicus licence; attribute as
"Contains modified Copernicus Climate Change Service information 2024".

Decision T2 (Layer 3 design, 27 Oct 2026):
- hourly 2 m temperature, 2023-12-31 00:00 to 2024-12-31 23:00 UTC;
- the ERA5 0.25 deg grid point nearest 28.6 N, 77.2 E (Delhi);
- converted K -> deg C and UTC -> IST (+5:30), then linearly interpolated from
  hourly values to the 15-minute steps of the simulated year (stated assumption).
The extra day (2023-12-31) is needed because 2024-01-01 00:00 IST is
2023-12-31 18:30 UTC.

Usage (from the project root, with the venv active):

    python scripts/download_era5.py            # download (if missing) + convert
    python scripts/download_era5.py --convert-only

Needs a CDS account with the ERA5 licence accepted and the API key in
~/.cdsapirc (or the CDSAPI_URL / CDSAPI_KEY environment variables).

Outputs (data/ is git-ignored):
- data/era5/raw/era5_t2m_{2023-12-31,2024}.nc   the files as delivered by the CDS
- data/era5/request.json                        the exact requests and when they ran
- data/era5/era5_t2m_delhi_2024_ist_15min.parquet
      columns: timestamp (naive IST, same convention as results/year_2024),
               t2m_c (deg C)
- data/era5/era5_meta.json                      grid point used, checks, summary
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ERA5_DIR = PROJECT_ROOT / "data" / "era5"
RAW_DIR = ERA5_DIR / "raw"
OUT_PARQUET = ERA5_DIR / "era5_t2m_delhi_2024_ist_15min.parquet"
REQUEST_JSON = ERA5_DIR / "request.json"
META_JSON = ERA5_DIR / "era5_meta.json"

DATASET = "reanalysis-era5-single-levels"
TARGET_LAT, TARGET_LON = 28.6, 77.2
# North, West, South, East: a 2 x 2 box of 0.25 deg grid points around the target,
# so the nearest point is chosen here and recorded, not left to the server.
AREA = [28.75, 77.0, 28.5, 77.25]
HOURS = [f"{h:02d}:00" for h in range(24)]
IST_OFFSET = pd.Timedelta(hours=5, minutes=30)
YEAR = 2024
STEPS_PER_YEAR = 366 * 96  # 2024 is a leap year: 35,136 fifteen-minute steps

REQUESTS = {
    "2023-12-31": {
        "product_type": ["reanalysis"],
        "variable": ["2m_temperature"],
        "year": ["2023"],
        "month": ["12"],
        "day": ["31"],
        "time": HOURS,
        "data_format": "netcdf",
        "download_format": "unarchived",
        "area": AREA,
    },
    "2024": {
        "product_type": ["reanalysis"],
        "variable": ["2m_temperature"],
        "year": ["2024"],
        "month": [f"{m:02d}" for m in range(1, 13)],
        "day": [f"{d:02d}" for d in range(1, 32)],
        "time": HOURS,
        "data_format": "netcdf",
        "download_format": "unarchived",
        "area": AREA,
    },
}


def raw_path(key: str) -> Path:
    return RAW_DIR / f"era5_t2m_{key}.nc"


def download() -> None:
    """Retrieve every request whose file is not already present."""
    import cdsapi  # imported here so --convert-only works without it

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    log = json.loads(REQUEST_JSON.read_text()) if REQUEST_JSON.exists() else {}
    client = cdsapi.Client()
    for key, request in REQUESTS.items():
        target = raw_path(key)
        if target.exists():
            print(f"[skip] {target.name} already present")
            continue
        print(f"[cds] {DATASET} {key} -> {target}")
        client.retrieve(DATASET, request).download(str(target))
        log[key] = {
            "dataset": DATASET,
            "request": request,
            "file": str(target.relative_to(PROJECT_ROOT)),
            "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        REQUEST_JSON.write_text(json.dumps(log, indent=2))


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def load_hourly() -> tuple[pd.Series, dict]:
    """Hourly t2m (K) at the grid point nearest the target, indexed by naive UTC."""
    import xarray as xr

    parts, grid = [], None
    for key in REQUESTS:
        path = raw_path(key)
        if not path.exists():
            sys.exit(f"missing {path}; run without --convert-only first")
        with xr.open_dataset(path) as ds:
            time_name = "valid_time" if "valid_time" in ds.coords else "time"
            lats = ds["latitude"].values
            lons = ds["longitude"].values
            # nearest grid point by great-circle distance
            best = min(
                ((float(la), float(lo)) for la in lats for lo in lons),
                key=lambda p: _haversine_km(TARGET_LAT, TARGET_LON, *p),
            )
            if grid is None:
                grid = best
            elif grid != best:
                sys.exit(f"grid point differs between files: {grid} vs {best}")
            da = ds["t2m"].sel(latitude=best[0], longitude=best[1])
            extra = [d for d in da.dims if d != time_name]
            for d in extra:  # e.g. a length-1 'number' or 'expver' dimension
                if da.sizes[d] != 1:
                    sys.exit(f"unexpected dimension {d} of size {da.sizes[d]} in {path.name}")
                da = da.isel({d: 0})
            s = da.to_series()
            s.index = pd.to_datetime(s.index)
            parts.append(s)
    hourly = pd.concat(parts).sort_index()
    if hourly.index.has_duplicates:
        sys.exit("duplicate hours across the downloaded files")
    info = {
        "grid_lat": grid[0],
        "grid_lon": grid[1],
        "distance_km": round(_haversine_km(TARGET_LAT, TARGET_LON, *grid), 2),
    }
    return hourly, info


def convert(hourly_k: pd.Series, grid: dict) -> pd.DataFrame:
    """K -> deg C, UTC -> IST, linear interpolation to the 2024 15-minute IST steps."""
    expected_utc = pd.date_range("2023-12-31 00:00", "2024-12-31 23:00", freq="h")
    missing = expected_utc.difference(hourly_k.index)
    if len(missing):
        sys.exit(f"{len(missing)} expected UTC hours missing, first {missing[0]}")
    hourly_k = hourly_k.loc[expected_utc]
    if hourly_k.isna().any():
        sys.exit(f"{int(hourly_k.isna().sum())} NaN hours in ERA5 data")

    hourly_c = hourly_k - 273.15
    hourly_c.index = hourly_c.index + IST_OFFSET  # naive IST, like results/year_2024

    steps = pd.date_range(f"{YEAR}-01-01 00:00", f"{YEAR}-12-31 23:45", freq="15min")
    assert len(steps) == STEPS_PER_YEAR
    union = hourly_c.index.union(steps)
    t2m = hourly_c.reindex(union).interpolate(method="time").loc[steps]
    if t2m.isna().any():
        sys.exit(f"{int(t2m.isna().sum())} 15-minute steps without a value")

    out = pd.DataFrame({"timestamp": steps, "t2m_c": t2m.to_numpy(dtype=np.float64)})
    meta = {
        "dataset": DATASET,
        "citation": "Hersbach et al. 2020, QJRMS 146(730):1999-2049, doi:10.1002/qj.3803",
        "target": {"lat": TARGET_LAT, "lon": TARGET_LON},
        "grid_point": grid,
        "area_requested_NWSE": AREA,
        "hours_utc": [str(expected_utc[0]), str(expected_utc[-1])],
        "conversion": "K - 273.15; UTC + 5:30 = IST (naive); linear in time to 15-min steps",
        "steps": len(out),
        "first_step": str(out.timestamp.iloc[0]),
        "last_step": str(out.timestamp.iloc[-1]),
        "t2m_c": {
            "min": round(float(out.t2m_c.min()), 2),
            "max": round(float(out.t2m_c.max()), 2),
            "mean": round(float(out.t2m_c.mean()), 2),
            "max_at": str(out.timestamp.iloc[int(out.t2m_c.idxmax())]),
        },
        "monthly_mean_c": {
            str(m): round(float(v), 2)
            for m, v in out.groupby(out.timestamp.dt.month).t2m_c.mean().items()
        },
    }
    return out, meta


# --------------------------------------------------------------------------
# Dataset v2 (Stage 5 run sheet 2.1): ERA5 at the eMARC regions
# --------------------------------------------------------------------------
# Hourly 2 m temperature 2018-01-01 .. 2020-02-29 (IST days), at the ERA5 grid point
# nearest the district headquarters town of the source households' region [our choice
# of point].  Source pool decided by the user 2026-11-19: Pune city and Pune only (both
# in Pune district, HQ Pune), so only the Pune point is needed.  Coordinates: GeoNames
# record 1259229 (read 2026-11-19), cross-checked against the English Wikipedia infobox
# (~0.2 km apart; both give the same nearest grid point).
REGION_TOWNS = {
    # key: (GeoNames ID, lat, lon, record URL, Wikipedia lat, lon, Wikipedia URL)
    "pune": (1259229, 18.51957, 73.85535, "https://www.geonames.org/1259229/pune.html",
             18.52111, 73.85528, "https://en.wikipedia.org/wiki/Pune"),
}
EMARC_REGION_TOWN = {"Pune city": "pune", "Pune": "pune"}
# Request box (N, W, S, E): the 2 x 2 grid points around the town; the nearest is chosen
# locally and recorded (as for Delhi, decision T2).
REGION_BOXES = {"pune": [18.75, 73.75, 18.5, 74.0]}
V2_DIR = ERA5_DIR / "v2_regions"
V2_RAW = V2_DIR / "raw"
V2_REQUEST_JSON = V2_DIR / "request.json"
V2_HOURLY = V2_DIR / "era5_t2m_regions_hourly_utc.parquet"
V2_DAILY = V2_DIR / "era5_t2m_regions_daily_ist.parquet"
V2_DELHI_DAILY = V2_DIR / "era5_t2m_delhi_2024_daily_ist.parquet"
V2_META = V2_DIR / "era5_v2_meta.json"
V2_PERIODS = {
    "2017-12-31": (["2017"], ["12"], ["31"]),
    "2018": (["2018"], [f"{m:02d}" for m in range(1, 13)], [f"{d:02d}" for d in range(1, 32)]),
    "2019": (["2019"], [f"{m:02d}" for m in range(1, 13)], [f"{d:02d}" for d in range(1, 32)]),
    "2020-01-02": (["2020"], ["01", "02"], [f"{d:02d}" for d in range(1, 32)]),
}
V2_IST_DAYS = ("2018-01-01", "2020-02-29")


def v2_raw_path(box: str, period: str) -> Path:
    return V2_RAW / f"era5_t2m_{box}_{period}.nc"


def _datastores_client():
    """ecmwf-datastores client (the package cdsapi 0.7 runs on) with the ~/.cdsapirc
    credentials, or CDSAPI_URL / CDSAPI_KEY."""
    import os
    from ecmwf.datastores import Client
    url, key = os.getenv("CDSAPI_URL"), os.getenv("CDSAPI_KEY")
    if not (url and key):
        rc = Path(os.path.expanduser("~/.cdsapirc"))
        cfg = dict(line.split(":", 1) for line in rc.read_text().splitlines() if ":" in line)
        url, key = cfg["url"].strip(), cfg["key"].strip()
    return Client(url=url, key=key)


_MATCH_KEYS = ("variable", "year", "month", "day", "time", "area", "product_type")


def _same_request(a: dict, b: dict) -> bool:
    norm = lambda v: sorted(map(str, v)) if isinstance(v, (list, tuple)) else [str(v)]  # noqa: E731
    return all(norm(a.get(k, [])) == norm(b.get(k, [])) for k in _MATCH_KEYS if k != "area") and \
        [float(x) for x in a.get("area", [])] == [float(x) for x in b.get("area", [])]


def v2_download() -> None:
    """Retrieve every region box x period not already present, ONE REQUEST AT A TIME.

    The CDS rejects jobs once too many are queued for a dataset ("Please configure your
    scripts to request data sequentially", 2026-11-19).  A job with the same request that
    is already queued, running or finished on the account is reused (its results are
    downloaded) instead of being submitted again.
    """
    V2_RAW.mkdir(parents=True, exist_ok=True)
    client = _datastores_client()
    existing = []
    for j in client.get_jobs(limit=100).json.get("jobs", []):
        if j.get("processID") == DATASET and j.get("status") in ("accepted", "running", "successful"):
            try:
                existing.append((j["jobID"], j["status"], client.get_remote(j["jobID"]).request))
            except Exception as exc:  # noqa: BLE001  (an expired job is simply not reused)
                print(f"[cds] job {j['jobID']} not reusable: {exc}")
    log = json.loads(V2_REQUEST_JSON.read_text()) if V2_REQUEST_JSON.exists() else {}
    todo = []
    for box in REGION_BOXES:
        for period, (y, m, d) in V2_PERIODS.items():
            target = v2_raw_path(box, period)
            if target.exists():
                print(f"[skip] {target.name} already present")
                continue
            req = {"product_type": ["reanalysis"], "variable": ["2m_temperature"], "year": y,
                   "month": m, "day": d, "time": HOURS, "data_format": "netcdf",
                   "download_format": "unarchived", "area": REGION_BOXES[box]}
            match = next((e for e in existing if _same_request(req, e[2])), None)
            todo.append((match is None, box, period, req, target, match))
    # jobs already on the account first (they hold the queue slots), then new submissions
    todo.sort(key=lambda t: t[0])
    for _, box, period, req, target, match in todo:
            if match:
                print(f"[cds] {box}_{period}: reusing job {match[0]} ({match[1]})", flush=True)
                remote = client.get_remote(match[0])
                job_id = match[0]
            else:
                print(f"[cds] {box}_{period}: submitting", flush=True)
                remote = client.submit(DATASET, req)
                job_id = remote.request_id
            remote.download(str(target))          # waits until the job has finished
            log[f"{box}_{period}"] = {
                "dataset": DATASET, "request": req, "job_id": job_id,
                "file": str(target.relative_to(PROJECT_ROOT)),
                "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            V2_REQUEST_JSON.write_text(json.dumps(log, indent=2))
            print(f"[cds] {box}_{period} done -> {target.name}", flush=True)


def _open_t2m(path: Path):
    """(t2m DataArray with dims (time, latitude, longitude), time coordinate name)."""
    import xarray as xr
    ds = xr.open_dataset(path)
    time_name = "valid_time" if "valid_time" in ds.coords else "time"
    da = ds["t2m"]
    for dim in [x for x in da.dims if x not in (time_name, "latitude", "longitude")]:
        if da.sizes[dim] != 1:
            sys.exit(f"unexpected dimension {dim} of size {da.sizes[dim]} in {path.name}")
        da = da.isel({dim: 0})
    return da.load(), time_name


def nearest_grid_point(lat: float, lon: float, grid_lats, grid_lons) -> tuple[float, float, float]:
    """Nearest 0.25 deg grid point by great-circle distance: (lat, lon, km)."""
    best = min(((float(a), float(o)) for a in grid_lats for o in grid_lons),
               key=lambda p: _haversine_km(lat, lon, *p))
    return best[0], best[1], _haversine_km(lat, lon, *best)


def daily_mean_ist(hourly_c: pd.Series, first: str, last: str) -> pd.Series:
    """Daily mean of the 24 hourly values whose IST time (UTC + 5:30) falls on each IST day."""
    s = hourly_c.copy()
    s.index = s.index + IST_OFFSET
    g = s.groupby(s.index.normalize())
    n = g.size()
    days = pd.date_range(first, last, freq="D")
    n = n.reindex(days, fill_value=0)
    if (n != 24).any():
        sys.exit(f"IST days without 24 hourly values: {list(n[n != 24].index[:5])}")
    return g.mean().reindex(days)


def v2_convert() -> dict:
    """Hourly (UTC) series and daily IST means at every grid point of the box(es), the
    town's nearest point recorded; Delhi 2024 daily IST means from the T2 download."""
    series = {}
    for box in REGION_BOXES:
        parts = []
        for period in V2_PERIODS:
            path = v2_raw_path(box, period)
            if not path.exists():
                sys.exit(f"missing {path}; run --v2-regions without --convert-only first")
            da, tn = _open_t2m(path)
            parts.append(da)
        import xarray as xr
        da = xr.concat(parts, dim=tn).sortby(tn)
        for la in da.latitude.values:
            for lo in da.longitude.values:
                s = da.sel(latitude=la, longitude=lo).to_series()
                s.index = pd.to_datetime(s.index)
                if s.index.has_duplicates:
                    sys.exit(f"duplicate hours in box {box}")
                series[(box, float(la), float(lo))] = s - 273.15
    expected = pd.date_range("2017-12-31 00:00", "2020-02-29 23:00", freq="h")
    hourly = {}
    for key, s in series.items():
        miss = expected.difference(s.index)
        if len(miss):
            sys.exit(f"{key}: {len(miss)} expected UTC hours missing, first {miss[0]}")
        s = s.loc[expected]
        if s.isna().any():
            sys.exit(f"{key}: NaN hours")
        hourly[f"{key[1]:.2f}N_{key[2]:.2f}E"] = s.to_numpy()
    hdf = pd.DataFrame(hourly, index=expected).rename_axis("time_utc")
    hdf.reset_index().to_parquet(V2_HOURLY, index=False)
    daily = pd.DataFrame({c: daily_mean_ist(hdf[c], *V2_IST_DAYS) for c in hdf.columns})
    daily.rename_axis("date").reset_index().to_parquet(V2_DAILY, index=False)
    # towns -> nearest grid point
    towns = {}
    for name, (gid, la, lo, url, wla, wlo, wurl) in REGION_TOWNS.items():
        box = name
        lats = sorted({k[1] for k in series if k[0] == box})
        lons = sorted({k[2] for k in series if k[0] == box})
        g_la, g_lo, km = nearest_grid_point(la, lo, lats, lons)
        w_la, w_lo, _ = nearest_grid_point(wla, wlo, lats, lons)
        towns[name] = {"geonames_id": gid, "lat": la, "lon": lo, "geonames_url": url,
                       "wikipedia_lat": wla, "wikipedia_lon": wlo, "wikipedia_url": wurl,
                       "geonames_vs_wikipedia_km": round(_haversine_km(la, lo, wla, wlo), 2),
                       "grid_point": [g_la, g_lo], "distance_km": round(km, 2),
                       "grid_point_from_wikipedia": [w_la, w_lo],
                       "column": f"{g_la:.2f}N_{g_lo:.2f}E"}
    # Delhi 2024 daily IST means from the existing T2 download
    dh, dinfo = load_hourly()
    delhi = daily_mean_ist(dh - 273.15, "2024-01-01", "2024-12-31")
    pd.DataFrame({"date": delhi.index, "t2m_mean_c": delhi.to_numpy()}).to_parquet(V2_DELHI_DAILY, index=False)
    meta = {"dataset": DATASET,
            "citation": "Hersbach et al. 2020, QJRMS 146(730):1999-2049, doi:10.1002/qj.3803",
            "point_rule": "ERA5 grid point nearest the region's district HQ town [our choice of point]",
            "towns": towns, "emarc_region_town": EMARC_REGION_TOWN, "boxes_NWSE": REGION_BOXES,
            "hours_utc": [str(expected[0]), str(expected[-1])], "ist_days": list(V2_IST_DAYS),
            "conversion": "K - 273.15; daily mean of the 24 hourly values whose IST time (UTC + 5:30) "
                          "falls on the IST day",
            "delhi_2024_daily": {"grid_point": [dinfo["grid_lat"], dinfo["grid_lon"]],
                                 "days": int(len(delhi)), "mean_c": round(float(delhi.mean()), 3)},
            "columns": list(hdf.columns)}
    V2_META.write_text(json.dumps(meta, indent=2))
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--convert-only", action="store_true", help="skip the CDS download")
    ap.add_argument("--v2-regions", action="store_true",
                    help="dataset v2: ERA5 at the Pune point, 2018-01-01 .. 2020-02-29 (IST days), one job at a time")
    args = ap.parse_args()
    if args.v2_regions:
        V2_DIR.mkdir(parents=True, exist_ok=True)
        if not args.convert_only:
            v2_download()
        print(json.dumps(v2_convert(), indent=2))
        return
    if not args.convert_only:
        download()
    hourly, grid = load_hourly()
    out, meta = convert(hourly, grid)
    ERA5_DIR.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT_PARQUET, index=False)
    META_JSON.write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))
    print(f"wrote {OUT_PARQUET.relative_to(PROJECT_ROOT)} ({len(out)} rows)")


if __name__ == "__main__":
    main()
