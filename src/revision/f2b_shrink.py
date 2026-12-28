"""F2b (paper revision, round 2 of F2): noise-weighted shrinkage of the DT-day balance estimates.

A layer on top of the round-1 F2 pipeline (``src.revision.balance_gaps``, variant ``f2``), which is itself a layer
on the frozen balance engine (``src.analytics.ntl_engine.balance_estimates``).  Neither is edited (plan G10).

Why (cause analysis, ``results/revision/f2b/dev/cause.json``; development draws only): with household meters
offline, each DT-day estimate NTL^_B = E_DT - billed_online - E^_offline carries the imputation error of that
day's offline households.  On this feeder that error is unbiased, nearly independent across households, and its
household-day spread (about 1.7-1.8 kWh) is hardly reduced by any imputer tried (month or local-window ratio of
sums, adjacent-day bridges, most-correlated neighbours).  It is the households' unpredictable day-to-day
consumption: the information is lost when the meter is offline.  Its variance per DT-day grows with the number
of offline households, so the DT-day MAE rises with the offline share although the annual sum stays unbiased.

What the layer does (rules fixed on development draws; ``results/revision/f2b/solution_log.md``):

1. **Noise variance, label-free.**  For every household i of DT j, on its online days with at least one
   other online household, the relative residual of the neighbour-ratio model
   u_i,d = E_i,d / mean_k E_k,d - rho_i,d  (rho_i,d = ratio of sums over i's usable days within
   +/- ``ratio_half_window`` days) gives s_i^2 = mean_d u_i,d^2 (in-sample; households with fewer than
   ``min_days`` usable days get the DT median).  The variance of the imputation error of DT-day (j, d) is
   V_j,d = sum_{i offline on d} s_i^2 x (mean of the online households of j on d)^2.  Only meter readings are
   used (no truth).
2. **Local trend.**  On used DT-days, q~_j,d = sum NTL^_j,d' / sum E_DT,j,d' over used days d' within
   +/- ``half_window`` days, and the trend estimate is T_j,d = q~_j,d x E_DT,j,d (the DT's netted share of its
   own energy, locally averaged; it follows the day's load).
3. **Shrinkage.**  NTL~_j,d = T_j,d + w_j,d (NTL^_j,d - T_j,d) with w_j,d = tau2 / (tau2 + V_j,d): a DT-day with
   few offline households keeps its own estimate, one with many is pulled toward the local trend.  tau2
   (kWh^2) is the assumed variance of the true DT-day theft around its local trend [our choice, fixed on
   development draws, swept in G11].  Missing DT-days (round-1 rule: local fill) are not changed.
4. The annual estimate is the sum of the shrunk DT-day estimates.

Costs: the estimate of a day uses +/- ``half_window`` days (final only ``half_window`` days later), and a theft
change that lasts less than about the window is attenuated on days with many offline households (G11 sweep
``g11b_spikes``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ShrinkRules:
    half_window: int = 14            # local trend: +/- days
    tau2: float = 25.0               # kWh^2: assumed variance of the true DT-day theft around its local trend
    ratio_half_window: int = 14      # noise model: +/- days of the household's local neighbour ratio
    min_days: int = 3                # noise model: usable days a household needs for its own s_i^2
    v_scale: float = 1.0             # factor on V (1 in the design; swept in G11)


def window_sum(a: np.ndarray, half_window: int, axis: int = 0) -> np.ndarray:
    """Centred moving sum over +/- ``half_window`` positions along ``axis`` (truncated at the edges)."""
    a = np.moveaxis(np.asarray(a, float), axis, 0)
    n = a.shape[0]
    c = np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(a, axis=0)], axis=0)
    pos = np.arange(n)
    lo = np.clip(pos - half_window, 0, n)
    hi = np.clip(pos + half_window + 1, 0, n)
    return np.moveaxis(c[hi] - c[lo], 0, axis)


def household_noise_variance(hh: pd.DataFrame, consumer_dt: pd.Series, dt_names, rules: ShrinkRules = ShrinkRules()
                             ) -> tuple[pd.DataFrame, dict]:
    """days x DT variance V (kWh^2) of the imputation error of the offline households (rule 1), and per-DT info.
    DT-days with no online household get NaN (the round-1 layer treats them as missing)."""
    x = hh.to_numpy(float)
    off = np.isnan(x)
    days = pd.DatetimeIndex(hh.columns)
    dt_of = consumer_dt.reindex(hh.index).to_numpy()
    dt_names = list(dt_names)
    V = np.zeros((len(days), len(dt_names)))
    info = {}
    for jj, j in enumerate(dt_names):
        r = np.flatnonzero(dt_of == j)
        if not len(r):
            info[j] = {"households": 0}
            continue
        xj, onj = np.where(off[r], 0.0, x[r]), ~off[r]
        s, n = xj.sum(axis=0), onj.sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            others = (s[None, :] - xj) / (n[None, :] - 1)
            nb_mean = np.where(n > 0, s / np.maximum(n, 1), np.nan)
        ok = onj & (n[None, :] >= 2) & (others > 0)
        num = np.where(ok, xj, 0.0)
        den = np.where(ok, others, 0.0)
        cnt = ok.astype(float)
        nsum = window_sum(num, rules.ratio_half_window, axis=1)
        dsum = window_sum(den, rules.ratio_half_window, axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            rho = nsum / dsum
            u = np.where(ok, xj / np.where(others > 0, others, 1.0) - rho, np.nan)
        k = cnt.sum(axis=1)
        with np.errstate(invalid="ignore"):
            s2 = np.where(k >= rules.min_days, np.nansum(np.where(ok, u * u, 0.0), axis=1) / np.maximum(k, 1), np.nan)
        med = float(np.nanmedian(s2)) if np.isfinite(s2).any() else 0.0
        s2 = np.where(np.isfinite(s2), s2, med)
        v = (off[r] * s2[:, None]).sum(axis=0) * np.nan_to_num(nb_mean) ** 2
        v = np.where(n > 0, v, np.nan)
        V[:, jj] = rules.v_scale * v
        info[j] = {"households": int(len(r)), "s2_median": med, "s2_mean": float(s2.mean()),
                   "households_own_s2": int((k >= rules.min_days).sum())}
    return pd.DataFrame(V, index=days, columns=dt_names), info


def local_trend(ntl_dt: pd.DataFrame, dt_day: pd.DataFrame, missing: pd.DataFrame, half_window: int) -> pd.DataFrame:
    """T_j,d (rule 2) on used DT-days; NaN on missing DT-days or where the window holds no used energy."""
    f = ntl_dt.to_numpy(float)
    e = dt_day.reindex(index=ntl_dt.index, columns=ntl_dt.columns).to_numpy(float)
    used = ~missing.reindex(index=ntl_dt.index, columns=ntl_dt.columns).fillna(False).to_numpy(bool)
    used &= np.isfinite(f) & np.isfinite(e)
    num = window_sum(np.where(used, f, 0.0), half_window)
    den = window_sum(np.where(used, e, 0.0), half_window)
    with np.errstate(invalid="ignore", divide="ignore"):
        q = num / np.where(den > 0, den, np.nan)
    return pd.DataFrame(np.where(used, q * e, np.nan), index=ntl_dt.index, columns=ntl_dt.columns)


def shrink(ntl_dt: pd.DataFrame, dt_day: pd.DataFrame, missing: pd.DataFrame, V: pd.DataFrame,
           rules: ShrinkRules = ShrinkRules()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(NTL~ days x DT, weights w) by rule 3.  ``ntl_dt``: the round-1 f2 DT-day estimates (missing DT-days already
    filled; they are kept); ``dt_day``: the DT energies those estimates were netted from; ``missing``: the round-1
    f2 missing mask."""
    T = local_trend(ntl_dt, dt_day, missing, rules.half_window).to_numpy(float)
    f = ntl_dt.to_numpy(float)
    v = V.reindex(index=ntl_dt.index, columns=ntl_dt.columns).to_numpy(float)
    with np.errstate(invalid="ignore"):
        w = np.where(np.isfinite(v), rules.tau2 / (rules.tau2 + np.maximum(v, 0.0)), 1.0)
    ok = np.isfinite(T)
    out = np.where(ok, T + w * (f - T), f)
    return (pd.DataFrame(out, index=ntl_dt.index, columns=ntl_dt.columns),
            pd.DataFrame(np.where(ok, w, 1.0), index=ntl_dt.index, columns=ntl_dt.columns))


def withhold_mask(V: pd.DataFrame, max_sd_kwh: float) -> pd.DataFrame:
    """Candidate (not the chosen design): DT-days whose imputation-noise SD sqrt(V) exceeds ``max_sd_kwh``."""
    return (np.sqrt(V.clip(lower=0)) > max_sd_kwh) | V.isna()


def apply_f2b(lay, est: dict, hh: pd.DataFrame, consumer_dt: pd.Series, rules: ShrinkRules,
              drift_factors: Optional[pd.Series] = None) -> dict:
    """F2b from a round-1 ``LayerResult`` ``lay`` (``balance_gaps.apply_layer``) and the frozen-engine output ``est``.

    The f2 DT-day estimates were netted from E_DT / c_d (drift track factors ``drift_factors``; 1 if None), so the
    trend uses the same corrected energies.  Returns the f2b frame, its annual sum (kWh), the weights and V."""
    f2 = lay.dt_day["f2"]
    dt_day = est["dt_day"]
    if drift_factors is not None:
        dt_day = dt_day.div(drift_factors.reindex(dt_day.index).to_numpy(float), axis=0)
    V, info = household_noise_variance(hh, consumer_dt, f2.columns, rules)
    out, w = shrink(f2, dt_day, lay.missing["f2"], V, rules)
    return {"frame": out, "kwh": float(out.to_numpy(float).sum()), "weights": w, "V": V, "noise_info": info}
