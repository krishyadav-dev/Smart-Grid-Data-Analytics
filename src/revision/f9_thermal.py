"""Paper revision F9: the frozen IS 2026-7 thermal model on an F9 load year with that year's own ambient.

The E2 / F5 procedure (``scripts/revision_e2_thermal.py``, ``scripts/revision_f5_thermal_years.py``) with year Y's
inputs: metered DT currents of year Y's meter frame (``thermal.read_dt_currents``, ``thermal.load_factor``), year
Y's 15-min IST ambient (ERA5, native calendar), the frozen parameter sets (``thermal.dt_params``, main and
table_e1), the frozen E2 alert scale f = 1.387 (``inp['k'] * f``), thresholds 98 / 120 / 140 degC, test origins
1 May - 30 Dec of Y (the frozen 244-day test window, ``forecast.TEST_ORIGINS`` month-days), the first day of the year
excluded as warm-up (``evaluate.THERMAL_WARMUP`` rule).  Forecasters: persistence and previous-week (seasonal naive),
the frozen deterministic baselines; the frozen LSTM has no saved weights (see the pre-registration).

Outputs per year: reference first crossings and forecast first crossings at every test origin, both parameter sets,
every threshold (``thermal_arrays.npz``) and a counts-free run record; the event counts and alert metrics are
computed by the scorer.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics import forecast as F
from src.analytics import thermal as T
from src.revision import f9_years as Y

ALERT_SCALE_F = 1.387           # E2 part3_events.json alert_scale_f (frozen; F5 / F5b)
LIMIT_PU = 1.5                  # IS 2026-7 Table 4, DTs, normal cyclic loading
EVENT_GATE = 20                 # E2 / F5 pooled gate
CARRYOVER_CUT_MIN = 15.0        # F5 carry-over fix
FORECASTERS = ("persistence", "seasonal_naive")


def test_origin_dates(year: int) -> tuple:
    a, b = F.TEST_ORIGINS
    return pd.Timestamp(year=year, month=a.month, day=a.day), pd.Timestamp(year=year, month=b.month, day=b.day)


def load_inputs_y(year: int, root: Path) -> dict:
    """run_layer3_thermal.load_inputs on year Y's cache and ambient."""
    idx, cur = T.read_dt_currents(Path(root) / "meter_frame_metered.parquet")
    ta = Y.ambient_15min(year)
    if not ta.index.equals(idx):
        raise SystemExit(f"STOP: ERA5 timestamps of {year} differ from the meter frame")
    days = pd.DatetimeIndex(idx[::T.STEPS_PER_DAY])
    return {"idx": idx, "k": T.load_factor(cur, T.rated_current()), "ta": ta.to_numpy(float),
            "days": days, "dts": T.read_dts(Path(root) / "dts.parquet"), "names": T.dt_names()}


def origins_y(inp: dict, year: int) -> np.ndarray:
    a, b = test_origin_dates(year)
    return np.arange(F.day_index(inp["days"], a), F.day_index(inp["days"], b) + 1)


def scaled(inp: dict, f: float = ALERT_SCALE_F) -> dict:
    out = dict(inp)
    out["k"] = inp["k"] * f
    return out


def thermal_from_forecast(fc: np.ndarray, origins: np.ndarray, inp: dict, ref: dict, ps: str) -> dict:
    """run_layer3_thermal.thermal_from_forecast (frozen helper body)."""
    s0 = T.state_at(ref, origins * T.STEPS_PER_DAY - 1)
    ta = inp["ta"].reshape(-1, T.STEPS_PER_DAY)[origins]
    return T.forecast_run(T.dt_params(inp["dts"], ps), F.to_dt_phase(fc, len(inp["names"])), ta, s0)


def forecast_day_summary(fc: np.ndarray, origins: np.ndarray, inp: dict, ref: dict, ps: str) -> tuple[dict, np.ndarray]:
    """revision_e2_thermal._forecast_day_summary (body unchanged)."""
    r = thermal_from_forecast(fc, origins, inp, ref, ps)
    n_dt = r["theta_h_end"].shape[-1]
    flat = {k: r[k].reshape(-1, n_dt) for k in ("theta_h_max", "lol_h")}
    flat["cross_min"] = {t: c.reshape(-1, n_dt) for t, c in r["cross_min"].items()}
    return T.day_summary(flat), r["theta_h_end"]


def run_year(year: int, root: Path, f: float = ALERT_SCALE_F) -> tuple[dict, dict]:
    """Reference and forecast first crossings of year Y (no counts, no metrics)."""
    inp = load_inputs_y(year, root)
    yi = scaled(inp, f)
    origins = origins_y(inp, year)
    if len(origins) != 244:
        raise SystemExit(f"STOP: {len(origins)} test origins in {year}, expected 244")
    kd = F.daily_series(yi["k"])
    fcs = {"persistence": F.persistence(kd, origins), "seasonal_naive": F.seasonal_naive(kd, origins)}
    arrays = {"origins": origins}
    rec = {"year": year, "alert_scale_f": f, "kp_max_at_f_pu": float(yi["k"].max()),
           "kp_max_unscaled_pu": float(inp["k"].max()), "limit_pu": LIMIT_PU,
           "kp_at_f_within_limit": bool(yi["k"].max() <= LIMIT_PU),
           "test_origins": [str(inp["days"][origins[0]].date()), str(inp["days"][origins[-1]].date())],
           "n_origins": int(len(origins)), "ambient_timestamps_equal": True, "steps": int(len(inp["idx"])),
           "forecasters": list(FORECASTERS), "sets": {}}
    keep = np.asarray(inp["days"] != inp["days"][0])           # first day = warm-up (THERMAL_WARMUP rule)
    arrays["keep"] = keep
    for ps in T.PARAM_SETS:
        ref = T.reference_run(T.dt_params(inp["dts"], ps), yi["k"], yi["ta"])
        ds = T.day_summary(ref)
        rec["sets"][ps] = {"theta_h_max_c_year": float(ref["theta_h_max"][np.repeat(keep, T.STEPS_PER_DAY)].max())}
        for thr in T.THRESHOLDS_C:
            arrays[f"ref__{ps}__{int(thr)}"] = ds["first_cross_min"][thr][origins]
            arrays[f"refyear__{ps}__{int(thr)}"] = ds["first_cross_min"][thr][keep]
        for name, fc in fcs.items():
            fds, _ = forecast_day_summary(fc, origins, yi, ref, ps)
            for thr in T.THRESHOLDS_C:
                arrays[f"fc__{name}__{ps}__{int(thr)}"] = fds["first_cross_min"][thr]
    return rec, arrays


def counts(arrays: dict) -> dict:
    """Event DT-day counts of one year (scorer): per set and threshold, test-origin events, carry-over split."""
    out = {}
    for ps in T.PARAM_SETS:
        out[ps] = {}
        for thr in T.THRESHOLDS_C:
            to = arrays[f"ref__{ps}__{int(thr)}"]
            out[ps][str(int(thr))] = {"test_origins": int((~np.isnan(to)).sum()),
                                      "test_origins_carryover_first_15min": int((to < CARRYOVER_CUT_MIN).sum()),
                                      "test_origins_start_after_15min": int((to >= CARRYOVER_CUT_MIN).sum()),
                                      "year_without_warmup": int((~np.isnan(arrays[f"refyear__{ps}__{int(thr)}"])).sum()),
                                      "distinct_test_days": int((~np.isnan(to)).any(axis=1).sum())}
    return out
