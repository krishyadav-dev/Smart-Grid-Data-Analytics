"""
Dataset v2 validation statistics V1-V5 and their eMARC bootstrap bands (Stage 5 run
sheet section 3, docs/Layer3_prompt.md; decision V-d).

Unit of analysis: a *unit* is one household (an eMARC household, or one simulated
honest household).  Each statistic first gives values per unit:

- **V1** within-month shape correlation, addendum J1 method (``layer3_ntl_addendum.
  shape_similarity``): per unit and calendar year-month with at least 15 complete days
  of positive energy, each day's sum-1 profile is correlated (Pearson) with the
  month's mean sum-1 profile and the correlations are averaged (flat days: undefined,
  skipped); one value per unit-month.
- **V2** share of complete days with zero energy (kWh <= 0); one value per unit.
- **V3** lag-1 autocorrelation of daily energy: Pearson correlation of (E_t, E_t+1)
  over the pairs of consecutive calendar days that are both complete; one value per
  unit (undefined if fewer than 2 pairs or a constant side).
- **V4** weekend / weekday ratio of mean daily energy (weekend type = Saturday,
  Sunday and holidays, folded; user decision 2026-11-19); one value per unit.
- **V5** (amended 2026-11-20, user decision, before any band was committed) Pearson r
  between the unit's daily energy anomaly and its temperature anomaly, each the day's
  value minus its mean over the unit's own complete days within +/-30 days (the same
  days for both; the window stops at the edges of the unit's data) (eMARC: Pune ERA5;
  simulated: Delhi ERA5); one value per unit.  Days whose +/-30-day window is cut off
  by an edge of the unit's series are left out of the correlation, both sides
  (2026-11-20 [our choice]).  The original raw-temperature r (:func:`v5_temperature_corr`)
  is still reported for both sides, without a pass rule.  Year-swap null (eMARC side):
  the same statistic with the Pune temperature of the same calendar date in another
  year (``dataset_v2.year_swap_dates``).  Rule fixed 2026-11-20: V5 keeps its pass rule
  only if the real and null eMARC bands do not overlap (:func:`bands_overlap`);
  otherwise it is reported without a pass rule.

eMARC side (:func:`emarc_statistic`): the median over the pooled unit values (V1: over
household-months).  **V2 uses the mean instead of the median at every level** (eMARC
statistic, bootstrap, and simulated side: mean within each source's copies, then mean
over sources): approved deviation from the run sheet, user decision 2026-11-19 (as a
median V2 is 0 on the eMARC side and tests nothing).  Band (:func:`bootstrap_band`): resample the eMARC households that
have a value, with replacement, B = 2,000 times (rng 20261118 [our choice]), take the
median of the pooled values of each resample (a household drawn twice counts twice),
and report the 2.5 and 97.5 percentiles.  Simulated side (:func:`simulated_statistic`):
per simulated honest household one value (V1: the median of its household-months),
the median within each source household, then the median over source households.
Pass: the simulated median lies inside the eMARC band (:func:`passes`).
"""

from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

BOOT_N = 2000                 # Stage 5 run sheet section 3
BOOT_SEED = 20261118          # Stage 5 run sheet section 3 [our choice]
BAND_Q = (2.5, 97.5)
MIN_MONTH_DAYS = 15           # addendum J1 (the eMARC shape-library rule, brief v2 X.3.3)
V_WINDOW_DAYS = 30            # V5 anomaly window = the selection window (user decision 2026-11-20)


def row_corr(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pearson correlation along the last axis; NaN where either side is constant
    (max == min, tested exactly), as in addendum J1 (``_row_corr``)."""
    flat = (np.ptp(a, axis=-1) == 0) | (np.ptp(b, axis=-1) == 0)
    a = a - a.mean(axis=-1, keepdims=True)
    b = b - b.mean(axis=-1, keepdims=True)
    den = np.sqrt((a * a).sum(axis=-1) * (b * b).sum(axis=-1))
    ok = ~flat & (den > 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ok, (a * b).sum(axis=-1) / np.where(ok, den, 1.0), np.nan)


def _pearson(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 2:
        return float("nan")
    return float(row_corr(np.asarray(x, float), np.asarray(y, float)))


# --------------------------------------------------------------------------
# Per-unit values
# --------------------------------------------------------------------------

def v1_unit_months(unit: np.ndarray, date: np.ndarray, kw: np.ndarray) -> pd.DataFrame:
    """V1 per unit and year-month: mean over days of corr(day's sum-1 profile, month mean).

    Rows: complete days (``kw`` (n, 96) aligned with ``unit`` and ``date``); days with
    zero energy are left out (J1).  Unit-months with fewer than ``MIN_MONTH_DAYS`` such
    days, or with every correlation undefined, give no value.
    """
    dt = pd.DatetimeIndex(date)
    e = kw.sum(axis=1)
    pos = e > 0
    df = pd.DataFrame({"unit": np.asarray(unit)[pos], "year": dt.year[pos], "month": dt.month[pos]})
    x = kw[pos]
    out = []
    for (u, y, m), idx in df.groupby(["unit", "year", "month"]).indices.items():
        if len(idx) < MIN_MONTH_DAYS:
            continue
        p = x[idx] / x[idx].sum(axis=1, keepdims=True)
        c = row_corr(p, p.mean(axis=0)[None, :])
        if np.isnan(c).all():
            continue
        out.append((u, int(y), int(m), float(np.nanmean(c)), int(len(idx))))
    return pd.DataFrame(out, columns=["unit", "year", "month", "value", "days"])


def v2_zero_share(unit: np.ndarray, kwh: np.ndarray) -> pd.Series:
    return pd.Series(np.asarray(kwh) <= 0).groupby(np.asarray(unit)).mean().rename("value")


def v3_lag1(unit: np.ndarray, date: np.ndarray, kwh: np.ndarray) -> pd.Series:
    """Lag-1 Pearson over consecutive complete calendar days, per unit."""
    df = pd.DataFrame({"unit": np.asarray(unit), "date": pd.DatetimeIndex(date), "kwh": np.asarray(kwh, float)})
    df = df.sort_values(["unit", "date"])
    out = {}
    for u, g in df.groupby("unit", sort=True):
        d = g.date.to_numpy()
        e = g.kwh.to_numpy()
        nxt = (d[1:] - d[:-1]) == np.timedelta64(1, "D")
        out[u] = _pearson(e[:-1][nxt], e[1:][nxt]) if nxt.sum() >= 2 else float("nan")
    return pd.Series(out, name="value")


def v4_weekend_ratio(unit: np.ndarray, kwh: np.ndarray, day_type: np.ndarray,
                     weekday: str = "weekday", weekend: str = "weekend") -> pd.Series:
    df = pd.DataFrame({"unit": np.asarray(unit), "kwh": np.asarray(kwh, float), "t": np.asarray(day_type)})
    m = df.pivot_table(index="unit", columns="t", values="kwh", aggfunc="mean")
    if weekday not in m or weekend not in m:
        return pd.Series(np.nan, index=m.index, name="value")
    with np.errstate(invalid="ignore", divide="ignore"):
        r = m[weekend] / m[weekday]
    return r.where(m[weekday] > 0).rename("value")


def day_number(date) -> np.ndarray:
    """Calendar days since 1970-01-01 (integer), for window arithmetic."""
    return (pd.DatetimeIndex(date).values.astype("datetime64[D]").astype(np.int64))


def window_mean_sd(group: np.ndarray, day: np.ndarray, x: np.ndarray, window: int = V_WINDOW_DAYS,
                   ddof: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Per row: mean and SD (``ddof``) of ``x`` over the rows of the same ``group`` whose
    ``day`` lies within +/- ``window`` days of the row's day (the row itself included).
    The window is the rows supplied: it stops at the edges of the group's data, no wrap."""
    group = np.asarray(group)
    day = np.asarray(day, np.int64)
    x = np.asarray(x, float)
    mean = np.full(len(x), np.nan)
    sd = np.full(len(x), np.nan)
    for _, idx in pd.Series(np.arange(len(x))).groupby(group).indices.items():
        o = idx[np.argsort(day[idx], kind="stable")]
        dd, xx = day[o], x[o]
        if (np.diff(dd) == 0).any():
            raise ValueError("duplicate day within a group")
        xx = xx - xx.mean()                                   # centred: stable sums of squares
        lo = np.searchsorted(dd, dd - window, "left")
        hi = np.searchsorted(dd, dd + window, "right")
        c1 = np.concatenate([[0.0], np.cumsum(xx)])
        c2 = np.concatenate([[0.0], np.cumsum(xx * xx)])
        n = hi - lo
        s1, s2 = c1[hi] - c1[lo], c2[hi] - c2[lo]
        m = s1 / n
        with np.errstate(invalid="ignore", divide="ignore"):
            var = np.maximum(s2 - n * m * m, 0.0) / (n - ddof)
        mean[o] = m + x[o].mean()
        sd[o] = np.where(n > ddof, np.sqrt(var), np.nan)
    return mean, sd


def window_anomaly(group: np.ndarray, date, x: np.ndarray, window: int = V_WINDOW_DAYS) -> np.ndarray:
    """x minus its mean over the same group's rows within +/- ``window`` days."""
    m, _ = window_mean_sd(group, day_number(date), x, window)
    return np.asarray(x, float) - m


def edge_complete(unit: np.ndarray, date, window: int = V_WINDOW_DAYS) -> np.ndarray:
    """True where the row's +/- ``window`` days lie inside the unit's series, i.e. the day
    is at least ``window`` days after the unit's first row and before its last row (a
    window cut off by a series edge is excluded; user decision 2026-11-20 [our choice])."""
    unit = np.asarray(unit)
    day = day_number(date)
    s = pd.Series(day)
    first = s.groupby(unit).transform("min").to_numpy()
    last = s.groupby(unit).transform("max").to_numpy()
    return (day - first >= window) & (last - day >= window)


def v5_anomaly_corr(unit: np.ndarray, date, kwh: np.ndarray, temp_c: np.ndarray,
                    window: int = V_WINDOW_DAYS, exclude_edges: bool = True) -> pd.Series:
    """V5 (amended 2026-11-20): per unit, Pearson r between the daily energy anomaly and the
    temperature anomaly, each = the day's value minus its mean over the unit's own rows
    (complete days) within +/- ``window`` days, so both anomalies use the same days.
    With ``exclude_edges`` (the V5 rule), days whose window is cut off by an edge of the
    unit's series (:func:`edge_complete`) are left out of the correlation; they still
    enter the window means of other days."""
    t = np.asarray(temp_c, float)
    if np.isnan(t).any():
        raise ValueError("missing temperature for some unit-days")
    unit = np.asarray(unit)
    ea = window_anomaly(unit, date, kwh, window)
    ta = window_anomaly(unit, date, t, window)
    keep = edge_complete(unit, date, window) if exclude_edges else np.ones(len(unit), bool)
    df = pd.DataFrame({"unit": unit, "e": ea, "t": ta})[keep]
    out = {u: _pearson(g.e.to_numpy(), g.t.to_numpy()) for u, g in df.groupby("unit")}
    return pd.Series(out, name="value", dtype=float).reindex(sorted(set(unit.tolist())))


def bands_overlap(a, b) -> bool:
    """Do two closed intervals [lo, hi] overlap?"""
    return bool(a[0] <= b[1] and b[0] <= a[1])


def v5_temperature_corr(unit: np.ndarray, kwh: np.ndarray, temp_c: np.ndarray) -> pd.Series:
    """Raw-temperature r (the original V5; reported without a pass rule since 2026-11-20):
    Pearson r of daily energy with the unit's own daily mean temperature (aligned rows)."""
    df = pd.DataFrame({"unit": np.asarray(unit), "kwh": np.asarray(kwh, float),
                       "t": np.asarray(temp_c, float)})
    if df.t.isna().any():
        raise ValueError("missing temperature for some unit-days")
    return pd.Series({u: _pearson(g.kwh.to_numpy(), g.t.to_numpy()) for u, g in df.groupby("unit")},
                     name="value")


# --------------------------------------------------------------------------
# eMARC statistic, band, simulated statistic
# --------------------------------------------------------------------------

def values_by_unit(values: pd.Series | pd.DataFrame) -> dict:
    """{unit: array of values} from a per-unit Series or a V1 unit-month frame (NaN dropped)."""
    if isinstance(values, pd.DataFrame):
        v = values.dropna(subset=["value"])
        return {u: g.value.to_numpy(float) for u, g in v.groupby("unit")}
    v = values.dropna()
    return {u: np.array([float(x)]) for u, x in v.items()}


STATS = {"median": np.median, "mean": np.mean}


def emarc_statistic(by_unit: Mapping, stat: str = "median") -> float:
    """Median (V2: mean) over the pooled values of all units."""
    return float(STATS[stat](np.concatenate(list(by_unit.values()))))


def bootstrap_band(by_unit: Mapping, n: int = BOOT_N, seed: int = BOOT_SEED, q=BAND_Q,
                   stat: str = "median") -> dict:
    """Household bootstrap of the pooled median (V2: mean): resample the units that have a
    value, with replacement, ``n`` times; the ``q`` percentiles of the resampled statistics."""
    f = STATS[stat]
    units = sorted(by_unit)
    vals = [np.asarray(by_unit[u], float) for u in units]
    lens = np.array([len(v) for v in vals])
    flat = np.concatenate(vals)
    starts = np.concatenate([[0], np.cumsum(lens)[:-1]])
    rng = np.random.default_rng(seed)
    meds = np.empty(n)
    for b in range(n):
        pick = rng.integers(0, len(units), size=len(units))
        idx = np.concatenate([np.arange(starts[k], starts[k] + lens[k]) for k in pick])
        meds[b] = f(flat[idx])
    lo, hi = np.percentile(meds, q)
    return {"statistic": emarc_statistic(by_unit, stat), "stat": stat, "band": [float(lo), float(hi)],
            "width": float(hi - lo), "units": len(units), "values": int(len(flat)),
            "resamples": n, "seed": seed, "percentiles": list(q)}


def simulated_statistic(value: pd.Series, source: pd.Series, stat: str = "median") -> dict:
    """Median (V2: mean) over source households of the median (V2: mean) over each
    source's simulated households.

    ``value``: one value per simulated honest household (V1: the median of its
    household-months); ``source``: the eMARC source household of each (same index).
    """
    df = pd.DataFrame({"v": value, "s": source.reindex(value.index)}).dropna(subset=["v"])
    per_source = df.groupby("s").v.agg(stat)
    return {"statistic": float(STATS[stat](per_source.to_numpy())), "stat": stat,
            "sources": int(len(per_source)), "households": int(len(df))}


def passes(sim_value: float, band) -> bool:
    lo, hi = band
    return bool(lo <= sim_value <= hi)
