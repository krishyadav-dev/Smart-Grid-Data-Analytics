"""F2 (paper revision): inputs, one run (frozen engine + layer) and its metrics.

Used by ``revision_f2_dev.py`` (development draws) and ``revision_f2_score.py`` (sealed draws).  The frozen
balance engine is ``ntl_engine.balance_estimates`` called exactly as Stage 5's primary estimate (as in E5:
lambda_assumed 0, offline 'neighbour', bottom-up A2); ``run_layer3_ntl_inj2.cmd_balance`` is never used.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f2_common as C  # noqa: E402
from src.revision import balance_gaps as G  # noqa: E402

YEAR = ROOT / "results" / "year_2024_v2"
NTL = ROOT / "results" / "layer3_v2" / "ntl"
FRAME = YEAR / "meter_frame_metered.parquet"
HH = YEAR / "household_daily.parquet"
IDX = NTL / "consumer_index.parquet"
LTECH = NTL / "ltech_real.parquet"
FROZEN_SUMMARY = NTL / "summary.json"
E5_BALANCES = ROOT / "results" / "revision" / "e5" / "balances" / "summary.json"
OUT = ROOT / "results" / "revision" / "f2"
JUL_DEC = (pd.Timestamp("2024-07-01"), pd.Timestamp("2024-12-31"))
VARIANTS = G.VARIANTS

for _p in (FRAME, HH, IDX, LTECH):
    assert "_v2" in _p.as_posix(), f"not a v2 input: {_p}"


def _json(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    raise TypeError(type(o))


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=_json), encoding="utf-8")


def git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def peak_months(dt15: pd.DataFrame, n: int = 3) -> list[int]:
    """The ``n`` calendar months with the largest metered DT energy (engine-visible data, no truth)."""
    m = dt15.sum(axis=1).groupby(pd.DatetimeIndex(dt15.index).month).sum()
    return sorted(int(k) for k in m.sort_values(ascending=False).index[:n])


def load_inputs() -> dict:
    from src.analytics import evaluate as V
    from src.analytics import ntl_engine as N
    frame = N.read_meter_frame(FRAME)
    head15, dt15 = N.meter_energy_15min(frame)
    ltech = pd.read_parquet(LTECH)
    return {"frame": frame, "head15": head15, "dt15": dt15, "dts": list(dt15.columns),
            "hh": N.read_household_daily(HH), "idx": N.read_consumer_index(IDX), "truth": V.theft_truth(YEAR),
            "ltech_day": N.ltech_daily(ltech).ltech_kw, "peak_months": peak_months(dt15)}


def engine(inp: dict, dt15: pd.DataFrame, hh: pd.DataFrame) -> dict:
    """The frozen engine, called unchanged (Stage 5 primary configuration)."""
    from src.analytics import ntl_engine as N
    return N.balance_estimates(inp["frame"], hh, inp["idx"], None, lambdas_assumed=(0.0,),
                               dt_energy_15min=dt15, offline="neighbour")


def fast_engine(est0: dict, dt15: pd.DataFrame) -> dict:
    """The frozen engine's output for new DT energies with unchanged household data, without re-running it:
    NTL^_B = E_DT - billed - E^_offline is linear in E_DT and the other terms do not read the DT energies
    (equality with a real call is tested).  Development draws only."""
    from src.analytics import ntl_engine as N
    dt_day = N.daily(dt15)
    ntl = est0["ntl_dt"][0.0] + (dt_day - est0["dt_day"])
    return {**est0, "dt_day": dt_day, "ntl_dt": {0.0: ntl}, "bottom_up": ntl.sum(axis=1),
            "B": est0["B"] + (dt_day - est0["dt_day"])}


def dt_day_mae(frame: pd.DataFrame, truth: dict, window=JUL_DEC, only: pd.DataFrame | None = None) -> dict:
    """DT-day bias / MAE (kWh) against the h1-h4 truth on the window, over DT-days with a finite estimate
    (and inside ``only`` when given).  Same truth and window as ``evaluate.score_dt`` (jul_dec_test)."""
    t = truth["dt_theft"].reindex(index=frame.index, columns=frame.columns)
    sel = np.asarray((frame.index >= window[0]) & (frame.index <= window[1]))
    e = frame.to_numpy(float)[sel]
    tt = t.to_numpy(float)[sel]
    ok = np.isfinite(e) & np.isfinite(tt)
    if only is not None:
        ok &= only.reindex(index=frame.index, columns=frame.columns).fillna(False).to_numpy(bool)[sel]
    err = (e - tt)[ok]
    return {"n": int(ok.sum()), "bias_kwh": float(err.mean()) if err.size else None,
            "mae_kwh": float(np.abs(err).mean()) if err.size else None}


def truth_mwh(truth: dict) -> float:
    return float(truth["feeder_theft"].sum() / 1e3)


def run_case(inp: dict, case: dict, rules: G.GapRules, est0: dict | None = None, real_engine: bool = True) -> dict:
    """One run: frozen engine on the perturbed inputs, then the layer; every variant's annual error and
    Jul-Dec DT-day MAE."""
    dt15, hh = case["dt15"], case["hh"]
    if real_engine or hh is not inp["hh"]:
        est = engine(inp, dt15, hh)
    else:
        est = fast_engine(est0, dt15)
    missing = G.dt_day_missing(dt15)
    present = G.dt_day_present_intervals(dt15)
    partial = missing & (present > 0)
    lay = G.apply_layer(est, missing, rules, hh, inp["idx"], C.ltech_day_for(case, inp["ltech_day"]),
                        head_day=C.head_day_for(case, est["head_day"]), partial=partial)
    t = truth_mwh(inp["truth"])
    out = {"scenario": case["scenario"], "level": case["level"], "meta": case["meta"],
           "truth_mwh": t, "variants": {}}
    for v in VARIANTS:
        mwh = lay.estimates_kwh[v] / 1e3
        row = {"mwh": mwh, "error_mwh": mwh - t, "error_pct": 100.0 * (mwh - t) / t,
               "dt_day_jul_dec": dt_day_mae(lay.dt_day[v], inp["truth"])}
        if v in ("lf", "gaps", "f2"):
            mk = lay.missing["dt" if v == "lf" else "f2"]
            row["dt_day_jul_dec_filled_only"] = dt_day_mae(lay.dt_day[v], inp["truth"], only=mk)
        out["variants"][v] = row
    out["completeness"] = lay.completeness
    out["drift"] = lay.drift
    return out
