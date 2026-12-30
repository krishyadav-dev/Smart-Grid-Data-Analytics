"""Paper revision F9, rule G11: stress tests of the two modelling assumptions that are new in F9.

1. Seasonal factor source.  Each F9 year uses the frozen formula on the SLDC energy of its own 12 calendar months
   (2024: FY 2023-24).  Alternatives on the same year (``factor_variants``):
     - ``fy_basis``  : the 2024 convention, the FY that starts in April of the previous year (2023 <- FY 2022-23;
                       not available for 2022 (needs April-December 2021, an excluded COVID-19 year) or 2019 (April-
                       December 2018 was never transcribed); never estimated);
     - ``sldc_2024`` : the frozen 2024 rows (FY 2023-24), i.e. what keeping the 2024 factor would have given;
     - ``flat``      : no seasonal factor (f = 1);
     - sweep ``alpha_<a>``: f_a(d) = 1 + a (f(d) - 1), a in ALPHAS (a = 1 is the factor used; the energy
                       normalisation of generator_v2.seasonal_factor is kept for every a).
   The factor multiplies every household's day by the same f(d) and does not enter the day selection
   (generator_v2.household_kwh), so a variant changes the load of day d by r(d) = f_alt(d) / f_used(d) for every
   household.  The variants are evaluated by rescaling the year's metered DT currents and feeder-head current by r(d)
   (``proxy_eval``); voltage and loss effects are ignored, and the size of that error is measured by short power-flow
   windows with the alternative factor (``window`` stage of scripts/revision_f9_g11.py).

2. Calendar.  Each F9 year uses its own weekdays and DoPT holidays.  Alternative: the 2024 day-type sequence
   placed on the year by month-day position (``calendar_2024_on_ring``), i.e. what mapping onto the 2024 calendar
   would have given.  The calendar changes the day selection, so this alternative is a full-year power flow
   (``cal2024`` stage) with the year's own day stream, so the comparison is paired: same random numbers, same theft
   and fault draws, only the day types differ.

Measured per variant (no label is read): maximum DT phase loading (metered, unscaled; the Layer 1 limit is 1.5 pu),
maximum loading at the E2 alert scale f = 1.387 (limit 1.5 pu), maximum feeder-head current against the relay
pickup, and the thermal event DT-day counts at the 244 test origins (main / table_e1; 98 / 120 / 140 degC; the
frozen reference run, as ``f9_thermal.counts``).  Descriptive; nothing in the primary F9 results changes.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics import thermal as T
from src.data_source import dataset_v2 as V
from src.data_source import generator_v2 as G
from src.revision import f9_thermal as TH
from src.revision import f9_years as Y

ALPHAS = (0.0, 0.5, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5)    # a = 2.5 keeps f > 0 in every F9 year
FIXED_VARIANTS = ("fy_basis", "sldc_2024", "flat")
WINDOW_VARIANTS = ("sldc_2024", "alpha_2.0")


# --------------------------------------------------------------------------
# Seasonal factor variants
# --------------------------------------------------------------------------

def fy_rows(year: int) -> pd.DataFrame | None:
    """SLDC rows of the FY starting in April of year-1 (the 2024 convention); None if any month is not transcribed."""
    s = pd.read_csv(Y.SLDC_F9, comment="#").rename(columns={"value_mu": "value"})
    want = [(year - 1, m) for m in G.MONTH_ABBR[3:]] + [(year, m) for m in G.MONTH_ABBR[:3]]
    rows = []
    for cy, m in want:
        r = s[(s.calendar_year == cy) & (s.month == m)]
        if len(r) != 1:
            return None
        rows.append(r.iloc[0])
    out = pd.DataFrame(rows)[["month", "calendar_year", "value", "reading_2"]].reset_index(drop=True)
    return out


def factor_from_rows(year: int, rows: pd.DataFrame, pool_days: pd.DataFrame) -> np.ndarray:
    """The frozen formula (generator_v2.seasonal_factor) on year Y's days with the given 12 SLDC rows."""
    sh = Y.seasonal_shares_y(pool_days, rows)
    return G.seasonal_factor(sh.ratio_delhi_over_pool, sh.pool_mean_daily_kwh, Y.year_days(year))


def pool_month_energy(year: int, pool_days: pd.DataFrame) -> np.ndarray:
    """E_m(d): the pool's mean daily energy of each day's calendar month (the normalisation weight)."""
    sh = Y.seasonal_shares_y(pool_days, Y.sldc_rows(year))
    return sh.pool_mean_daily_kwh.reindex(range(1, 13)).to_numpy(float)[Y.year_days(year).month.to_numpy() - 1]


def factor_variants(year: int, pool_days: pd.DataFrame) -> dict:
    """name -> {'factor': array (days of Y) or None, 'note': str}; 'used' is the factor of the F9 run."""
    used = factor_from_rows(year, Y.sldc_rows(year), pool_days)
    out = {"used": {"factor": used, "note": f"SLDC calendar months of {year} (the F9 run)"}}
    fy = fy_rows(year)
    out["fy_basis"] = ({"factor": factor_from_rows(year, fy, pool_days),
                        "note": f"FY {year - 1}-{str(year)[2:]} (April {year - 1} - March {year}), the 2024 convention"}
                       if fy is not None else
                       {"factor": None, "note": f"not available: FY {year - 1}-{str(year)[2:]} months not in "
                                                "data/delhi_sldc_monthly_f9.csv (never estimated)"})
    out["sldc_2024"] = {"factor": factor_from_rows(year, Y.sldc_rows(2024), pool_days),
                        "note": "the frozen 2024 rows (FY 2023-24) on this year's days"}
    out["flat"] = {"factor": np.ones_like(used), "note": "no seasonal factor"}
    for a in ALPHAS:
        out[f"alpha_{a}"] = {"factor": 1.0 + a * (used - 1.0), "note": f"f_a = 1 + {a} (f - 1)"}
    for name, row in out.items():
        if row["factor"] is not None and not (row["factor"] > 0).all():
            raise ValueError(f"{year} {name}: non-positive seasonal factor (negative load)")
    return out


def energy_ratio(f: np.ndarray, e: np.ndarray) -> float:
    """sum_d f(d) E_m(d) / sum_d E_m(d): 1 for every variant built by the frozen normalisation."""
    return float((f * e).sum() / e.sum())


# --------------------------------------------------------------------------
# Calendar variant
# --------------------------------------------------------------------------

def calendar_2024_on_ring(year: int) -> np.ndarray:
    """The 2024 Delhi day types (frozen calendar) at each day's 2024 month-day position (identity on 2024)."""
    t24 = V.day_types(V.YEAR_2024, Y.delhi_holidays(2024))
    return np.asarray(t24)[Y.target_doy(Y.year_days(year))]


# --------------------------------------------------------------------------
# Measurements on a year folder (no label read)
# --------------------------------------------------------------------------

def head_frame(root: Path) -> pd.DataFrame:
    """Feeder head per 15-min step of a year folder's true frame: load current (A, max over phases) and active
    power (kW, sum over phases)."""
    f = pd.read_parquet(Path(root) / "meter_frame_true.parquet",
                        columns=["timestamp", "load_id", "load_current_a", "active_power_kw"],
                        filters=[("load_id", "==", "feeder_head_650")])
    g = f.groupby("timestamp")
    return pd.DataFrame({"i_max_a": g.load_current_a.max(), "p_kw": g.active_power_kw.sum()}).sort_index()


def thermal_counts_k(k: np.ndarray, inp: dict, origins: np.ndarray, f: float = TH.ALERT_SCALE_F) -> dict:
    """Reference-run event counts (f9_thermal.counts) for loading k [T, DT, phase] at alert scale f."""
    keep = np.asarray(inp["days"] != inp["days"][0])
    arrays, theta = {}, {}
    for ps in T.PARAM_SETS:
        ref = T.reference_run(T.dt_params(inp["dts"], ps), k * f, inp["ta"])
        ds = T.day_summary(ref)
        theta[ps] = float(ref["theta_h_max"][np.repeat(keep, T.STEPS_PER_DAY)].max())
        for thr in T.THRESHOLDS_C:
            arrays[f"ref__{ps}__{int(thr)}"] = ds["first_cross_min"][thr][origins]
            arrays[f"refyear__{ps}__{int(thr)}"] = ds["first_cross_min"][thr][keep]
    return {"counts": TH.counts(arrays), "theta_h_max_c_year": theta}


def proxy_eval(inp: dict, head: pd.DataFrame, origins: np.ndarray, ratio_day: np.ndarray, pickup_a: float) -> dict:
    """Variant measured by rescaling day d's DT loading and head current by ratio_day[d]."""
    n_days = len(inp["days"])
    if len(ratio_day) != n_days:
        raise ValueError(f"{len(ratio_day)} ratios for {n_days} days")
    r = np.repeat(np.asarray(ratio_day, float), T.STEPS_PER_DAY)
    k = inp["k"] * r[:, None, None]
    if len(head) != len(r) or not head.index.equals(inp["idx"]):
        raise ValueError("head frame and DT loading steps differ")
    h = head.i_max_a.to_numpy(float) * r
    e_mwh = float((head.p_kw.to_numpy(float) * r).sum() * 0.25 / 1e3)
    th = thermal_counts_k(k, inp, origins)
    return {"kp_max_unscaled_pu": float(k.max()), "kp_max_at_f_pu": float(k.max() * TH.ALERT_SCALE_F),
            "kp_unscaled_within_1_5": bool(k.max() <= TH.LIMIT_PU),
            "kp_at_f_within_1_5": bool(k.max() * TH.ALERT_SCALE_F <= TH.LIMIT_PU),
            "head_current_max_a": float(h.max()), "head_energy_mwh": e_mwh,
            "head_peak_kw": float((head.p_kw.to_numpy(float) * r).max()), "pickup_a": pickup_a,
            "pickup_over_max_head": float(pickup_a / h.max()), "pickup_above_max_head": bool(pickup_a > h.max()),
            **th}


def actual_eval(inp: dict, head: pd.DataFrame, origins: np.ndarray, pickup_a: float) -> dict:
    """The same measurements on a folder as it is (ratio 1)."""
    return proxy_eval(inp, head, origins, np.ones(len(inp["days"])), pickup_a)


def breaking_points(sweep: dict) -> dict:
    """Smallest swept alpha at which each limit check fails (None: holds over the whole sweep)."""
    out = {}
    for key in ("kp_unscaled_within_1_5", "kp_at_f_within_1_5", "pickup_above_max_head"):
        fails = [a for a in ALPHAS if not sweep[f"alpha_{a}"][key]]
        out[key] = min(fails) if fails else None
    return out
