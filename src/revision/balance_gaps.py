"""F2 (paper revision): the Stage 5 balance with missing and drifting meter data.

A layer on top of the frozen balance engine (``src.analytics.ntl_engine.balance_estimates``); the engine
is called unchanged and never edited (plan G10).  Shortcomings S13 and S15 of
``results/final/revision/revision_fix_plan.md``.

What the frozen engine does with gaps (read from ``ntl_engine.py``; nothing here changes it):

* **DT meter.**  ``daily()`` sums the 15-min DT energies with pandas ``sum``, so a missing interval adds
  0 kWh and a fully missing DT-day enters the balance as a DT-day of 0 kWh, while the households' billed
  energy stays.  B_DT then becomes about minus the DT's billed energy and the bottom-up estimate falls
  (E5: -56 % at 1 % missing DT-days).
* **Household meter.**  A household day with ``metered_kwh`` NaN counts 0 in the billed sum
  (``per_dt`` ``fillna(0)``) and gets an imputed E^_offline (neighbour ratio, Stage 4 A3; fallback the
  household's own median by month and day type), which is subtracted:
  NTL^_B = E_DT - billed_online - E^_offline.  Household gaps are therefore already filled by an estimate.

The layer's rules (one principle for both kinds of gap: a gap is filled by an estimate, never by 0).
Rules 2b, 3b and 4 were designed on development draws (streams ``revision.f2.dev/*``) after the E5 results
were seen; ``results/revision/f2/dev/`` holds that evidence.

1. **Completeness.**  A DT-day is *used* only if all of its 15-min DT-meter intervals are present and
   finite (96 of 96 on a normal day) [our choice]; otherwise the whole DT-day is *missing*.  A partial
   DT-day is not scaled up within the day (the load shape is not flat).
2. **Household gaps.**  (a) On a used DT-day an offline household day is filled by an E^_offline estimate
   (frozen: neighbour ratio as a *median of daily ratios*).  (b) F2: the ratio is taken as a *ratio of
   sums* over the same month and day type (:func:`offline_estimate_ratio_of_sums`): offline energy is about
   3 x the theft energy on this feeder, so the small low bias of the median of ratios (about -0.4 % of the
   offline energy on development draws) becomes a positive bias of the theft estimate that grows with the
   offline share.  (c) F2: a DT-day with **no household online** (data-concentrator outage) is treated as
   missing, because the fallback (each household's own median) misses the day's level (development DT-day
   MAE 120-160 kWh against 7.4 kWh).  On a missing DT-day the household data of that DT are not used.
3. **Missing DT-days** are dropped from the DT-day netted estimates and the DT's annual estimate is
   completed by (a) ``skip_and_scale`` (E5, pre-registered there; the plan's fix): sum over used days x days
   / used days, i.e. each missing DT-day is worth the DT's year mean over its used days; or (b)
   ``local_fill`` (F2): each missing DT-day is filled with the mean of the DT's used days within +/-
   ``window`` days (doubling until ``min_days`` used days; else the year mean).  (b) does not assume that
   theft per day is the same all year (on this feeder it rises from about 1 MWh in January to 24 MWh in
   September as onsets accumulate).
4. **Drift (balance A).**  The DT meters sit upstream of all theft, so
   r_d = (sum_DT E_DT,d + L^_tech,d) / E_head,d carries no theft.  :func:`drift_track` follows r_d with a
   centred rolling median (days with every DT-day used), divides it by the median of r over the first
   days of the year (the assumed calibration period) and the DT energies are divided by that factor; the head meter is the
   reference, so a drifting head meter is imported into every DT (G11 sweep).  A flag is raised when the
   factor leaves 1 by more than a threshold.  Which meter drifted cannot be told from balance A alone.
   :func:`drift_check` (a straight-line fit) is kept as a diagnostic; on development draws it failed for
   gain steps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

STEPS_PER_DAY = 96                                   # 15-min intervals


# --------------------------------------------------------------------------------------------------
# Completeness
# --------------------------------------------------------------------------------------------------

def dt_day_present_intervals(dt15: pd.DataFrame) -> pd.DataFrame:
    """days x DT count of present (finite) 15-min DT-meter intervals."""
    ok = np.isfinite(dt15.to_numpy(float))
    df = pd.DataFrame(ok, index=dt15.index, columns=dt15.columns)
    return df.groupby(pd.DatetimeIndex(dt15.index).normalize()).sum()


def dt_day_missing(dt15: pd.DataFrame, steps_per_day: Optional[pd.Series] = None) -> pd.DataFrame:
    """days x DT boolean, True = the DT-day is missing (any of its intervals absent or not finite).

    ``steps_per_day``: expected intervals per calendar day (default: the number of index steps of that day in
    ``dt15``, which is 96 for the v2 year).  Rule 1 of the module docstring."""
    present = dt_day_present_intervals(dt15)
    if steps_per_day is None:
        steps_per_day = pd.Series(1, index=dt15.index).groupby(pd.DatetimeIndex(dt15.index).normalize()).sum()
    exp = steps_per_day.reindex(present.index).to_numpy()[:, None]
    return pd.DataFrame(present.to_numpy() < exp, index=present.index, columns=present.columns)


def household_coverage(hh: pd.DataFrame, consumer_dt: pd.Series, dt_names, days=None) -> pd.DataFrame:
    """days x DT share of the DT's households with a metered reading (not NaN) that day."""
    days = hh.columns if days is None else days
    x = hh.reindex(columns=days)
    on = x.notna().astype(float)
    dt_of = consumer_dt.reindex(x.index).to_numpy()
    n = pd.Series(1.0, index=x.index).groupby(dt_of).sum().reindex(list(dt_names))
    s = on.groupby(dt_of).sum().reindex(list(dt_names))
    return (s.div(n, axis=0)).T


def completeness_report(missing: pd.DataFrame, hh: Optional[pd.DataFrame] = None,
                        consumer_dt: Optional[pd.Series] = None, partial: Optional[pd.DataFrame] = None) -> dict:
    """Per DT: DT-days total / used / missing (and partial among missing), and, with ``hh``, the offline
    household-days and the used DT-days with no household online."""
    out = {}
    cov = (household_coverage(hh, consumer_dt, missing.columns, missing.index)
           if hh is not None and consumer_dt is not None else None)
    for dt in missing.columns:
        m = missing[dt].to_numpy(bool)
        row = {"dt_days": int(m.size), "dt_days_used": int((~m).sum()), "dt_days_missing": int(m.sum())}
        if partial is not None:
            row["dt_days_missing_partial"] = int(partial[dt].to_numpy(bool).sum())
        if cov is not None:
            c = cov[dt].to_numpy(float)
            hh_dt = hh.loc[consumer_dt.reindex(hh.index).to_numpy() == dt].reindex(columns=missing.index)
            row["households"] = int(len(hh_dt))
            row["household_days_offline"] = int(hh_dt.isna().to_numpy().sum())
            row["used_dt_days_no_household_online"] = int(((c == 0) & ~m).sum())
            cu = np.where(~m, c, np.nan)
            row["used_dt_days_household_coverage_min"] = float(np.nanmin(cu)) if np.isfinite(cu).any() else None
        out[dt] = row
    tot = {k: int(sum(r[k] for r in out.values())) for k in ("dt_days", "dt_days_used", "dt_days_missing")}
    tot["share_missing"] = tot["dt_days_missing"] / tot["dt_days"] if tot["dt_days"] else None
    return {"per_dt": out, "total": tot}


# --------------------------------------------------------------------------------------------------
# Gap rules on the engine's DT-day netted estimates
# --------------------------------------------------------------------------------------------------

def _aligned_mask(ntl_dt: pd.DataFrame, missing: pd.DataFrame) -> np.ndarray:
    return missing.reindex(index=ntl_dt.index, columns=ntl_dt.columns).fillna(False).to_numpy(bool)


def skip_and_scale(ntl_dt: pd.DataFrame, missing: pd.DataFrame) -> tuple[float, dict]:
    """E5 rule: per DT, sum over used DT-days x (days / used days); feeder = sum over DTs (kWh).
    A DT with no used day contributes 0 (and is reported by ``completeness_report``)."""
    m = _aligned_mask(ntl_dt, missing)
    x = ntl_dt.to_numpy(float).copy()
    x[m] = np.nan
    present = (~m).sum(axis=0)
    per_dt = np.where(present > 0, np.nansum(x, axis=0) * (len(x) / np.maximum(present, 1)), 0.0)
    return float(per_dt.sum()), dict(zip(ntl_dt.columns, per_dt.tolist()))


def local_fill_frame(ntl_dt: pd.DataFrame, missing: pd.DataFrame, window: int, min_days: int) -> pd.DataFrame:
    """DT-day estimates with every missing DT-day filled by the mean of the DT's used days within +/-
    ``window`` days (doubling until ``min_days`` used days are inside; else the DT's year mean; a DT with
    no used day: 0).  Used DT-days keep the engine's value."""
    m = _aligned_mask(ntl_dt, missing)
    x = ntl_dt.to_numpy(float)
    out = x.copy()
    n = len(x)
    pos = np.arange(n)
    for j in range(x.shape[1]):
        ok = ~m[:, j]
        if not ok.any():
            out[m[:, j], j] = 0.0
            continue
        okpos, okval = pos[ok], x[ok, j]
        year_mean = float(okval.mean())
        for d in np.flatnonzero(m[:, j]):
            w = int(window)
            val = None
            while w < n:
                sel = np.abs(okpos - d) <= w
                if sel.sum() >= min_days:
                    val = float(okval[sel].mean())
                    break
                w *= 2
            out[d, j] = year_mean if val is None else val
    return pd.DataFrame(out, index=ntl_dt.index, columns=ntl_dt.columns)


def local_fill(ntl_dt: pd.DataFrame, missing: pd.DataFrame, window: int, min_days: int) -> tuple[float, dict]:
    f = local_fill_frame(ntl_dt, missing, window, min_days)
    per_dt = f.sum(axis=0)
    return float(per_dt.sum()), per_dt.to_dict()


# --------------------------------------------------------------------------------------------------
# Drift check on balance A (head-referenced)
# --------------------------------------------------------------------------------------------------

def year_fraction(days: pd.DatetimeIndex) -> np.ndarray:
    """Day midpoint as a fraction of the calendar year (0 at 1 Jan 00:00)."""
    days = pd.DatetimeIndex(days)
    start = pd.Timestamp(year=days[0].year, month=1, day=1)
    end = pd.Timestamp(year=days[0].year + 1, month=1, day=1)
    return ((days - start) / (end - start)).to_numpy(float) + 0.5 / ((end - start).days)


def drift_check(head_day: pd.Series, dt_day: pd.DataFrame, ltech_day: pd.Series, missing: pd.DataFrame,
                threshold_per_year: float) -> dict:
    """Least-squares line r_d = a + b t_d on days with every DT-day used (t in years from 1 Jan);
    ``beta`` = b / a = relative drift of sum_DT against the head per year.  Flag if |beta| > threshold."""
    days = pd.DatetimeIndex(dt_day.index)
    ok = ~missing.reindex(index=days, columns=dt_day.columns).fillna(False).to_numpy(bool).any(axis=1)
    h = head_day.reindex(days).to_numpy(float)
    num = dt_day.to_numpy(float).sum(axis=1) + ltech_day.reindex(days).to_numpy(float)
    ok &= np.isfinite(h) & np.isfinite(num) & (h > 0)
    t = year_fraction(days)
    if ok.sum() < 30:
        return {"days_used": int(ok.sum()), "beta_per_year": None, "flag": None}
    r = num[ok] / h[ok]
    b, a = np.polyfit(t[ok], r, 1)
    beta = float(b / a)
    resid = r - (a + b * t[ok])
    return {"days_used": int(ok.sum()), "a": float(a), "b": float(b), "beta_per_year": beta,
            "resid_std": float(resid.std()), "threshold_per_year": float(threshold_per_year),
            "flag": bool(abs(beta) > threshold_per_year)}


def drift_correct_factors(days: pd.DatetimeIndex, beta_per_year: float) -> pd.Series:
    """Per-day factor c_d = 1 + beta t_d (anchored at 1 Jan); corrected DT energy = E_DT / c_d."""
    return pd.Series(1.0 + beta_per_year * year_fraction(days), index=pd.DatetimeIndex(days))


def corrected_ntl_dt(ntl_dt: pd.DataFrame, dt_day: pd.DataFrame, factors: pd.Series) -> pd.DataFrame:
    """The engine's NTL^_B with the DT energies divided by ``factors``.  Exact for the frozen engine:
    ``netted_dt`` is B_DT - lambda billed - E^_offline with B_DT = E_DT - billed, linear in E_DT, and the
    billed and E^_offline terms do not read the DT energies (tested against a real engine call)."""
    f = factors.reindex(dt_day.index).to_numpy(float)[:, None]
    return ntl_dt + (dt_day / f - dt_day).reindex(index=ntl_dt.index, columns=ntl_dt.columns)


# --------------------------------------------------------------------------------------------------
# Household gaps: neighbour imputation with a ratio of sums (F2 alternative to the frozen median of ratios)
# --------------------------------------------------------------------------------------------------

def offline_estimate_ratio_of_sums(hh: pd.DataFrame, consumer_dt: pd.Series, median_rule: pd.DataFrame,
                                   min_days: int = 3) -> pd.DataFrame:
    """E^_offline per household and day (0 on online days) with the frozen neighbour structure but the
    household's ratio taken as a ratio of sums instead of a median of daily ratios:

        rho^_i,(m,t) = sum_d' E_i,d' / sum_d' mean_k E_k,d'   over i's online days d' of month m, day type t
                                                              with at least one other household online,
        E^_i,d       = rho^_i,(month(d), type(d)) x mean of E_k,d over i's online neighbours on day d.

    Fallbacks as the frozen rule (same day type in the nearest month with >= ``min_days`` ratio days; then
    all ratio days); with no online neighbour on day d or no ratio day at all, the frozen median-rule value
    (``median_rule``: ``balance_estimates(...)['eoff_rules']['median']['household']``)."""
    from src.analytics.ntl_engine import day_type
    x = hh.to_numpy(float)
    off = np.isnan(x)
    days = pd.DatetimeIndex(hh.columns)
    month = days.month.to_numpy()
    dtype = day_type(days)
    keys = sorted({(int(m), int(t)) for m, t in zip(month, dtype)})
    kidx = {k: i for i, k in enumerate(keys)}
    day_key = np.array([kidx[(int(m), int(t))] for m, t in zip(month, dtype)])
    onehot = np.zeros((len(days), len(keys)))
    onehot[np.arange(len(days)), day_key] = 1.0
    dt_of = consumer_dt.reindex(hh.index).to_numpy()
    med = median_rule.reindex(index=hh.index, columns=hh.columns).to_numpy(float)
    est = np.zeros_like(x)
    for j in pd.unique(dt_of):
        r = np.flatnonzero(dt_of == j)
        xj, onj = np.where(off[r], 0.0, x[r]), ~off[r]
        s, n = xj.sum(axis=0), onj.sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            others = (s[None, :] - xj) / (n[None, :] - 1)
            nb_mean = s / n
        ok = onj & (n[None, :] >= 2) & (others > 0)
        num = np.where(ok, xj, 0.0) @ onehot                       # households x keys
        den = np.where(ok, others, 0.0) @ onehot
        cnt = ok.astype(float) @ onehot
        all_num, all_den = np.where(ok, xj, 0.0).sum(axis=1), np.where(ok, others, 0.0).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            rho_k = np.where(cnt >= 1, num / den, np.nan)
            rho_all = np.where(ok.any(axis=1), all_num / all_den, np.nan)
        e = np.zeros((len(r), len(days)))
        for a in range(len(r)):
            offd = np.flatnonzero(off[r[a]])
            if not len(offd):
                continue
            for d in offd:
                if n[d] == 0:
                    e[a, d] = med[r[a], d]
                    continue
                m, t = int(month[d]), int(dtype[d])
                rho = rho_k[a, kidx[(m, t)]]
                if not np.isfinite(rho):
                    cand = sorted((abs(km - m), km) for (km, kt) in keys
                                  if kt == t and cnt[a, kidx[(km, kt)]] >= min_days)
                    rho = rho_k[a, kidx[(cand[0][1], t)]] if cand else rho_all[a]
                e[a, d] = rho * nb_mean[d] if np.isfinite(rho) else med[r[a], d]
        est[r] = e
    return pd.DataFrame(est, index=hh.index, columns=hh.columns)


def replace_offline_estimate(ntl_dt: pd.DataFrame, eoff_dt_frozen: pd.DataFrame, eoff_hh_new: pd.DataFrame,
                             consumer_dt: pd.Series) -> pd.DataFrame:
    """The engine's NTL^_B with E^_offline,DT replaced (exact: ``netted_dt`` subtracts E^_offline,DT linearly)."""
    from src.analytics.ntl_engine import per_dt
    new_dt = per_dt(eoff_hh_new, consumer_dt, ntl_dt.columns).reindex(ntl_dt.index)
    return ntl_dt + eoff_dt_frozen.reindex(index=ntl_dt.index, columns=ntl_dt.columns) - new_dt


# --------------------------------------------------------------------------------------------------
# Drift track: a non-parametric alternative to the linear trend (handles steps)
# --------------------------------------------------------------------------------------------------

def drift_track(head_day: pd.Series, dt_day: pd.DataFrame, ltech_day: pd.Series, missing: pd.DataFrame,
                half_window: int, threshold: float, min_periods: int = 5, anchor_days: int = 0) -> dict:
    """c_d = s_d / anchor, s = centred rolling median (+/- ``half_window`` days) of
    r_d = (sum_DT E_DT,d + L^_tech,d) / E_head,d over days with every DT-day used, linearly interpolated over
    other days (edges held).  ``anchor``: the median of r over the first ``anchor_days`` calendar days (the
    assumed calibration period), or s on the first day when ``anchor_days`` is 0.  Flag if
    max_d |c_d - 1| > ``threshold``."""
    days = pd.DatetimeIndex(dt_day.index)
    ok = ~missing.reindex(index=days, columns=dt_day.columns).fillna(False).to_numpy(bool).any(axis=1)
    h = head_day.reindex(days).to_numpy(float)
    num = dt_day.to_numpy(float).sum(axis=1) + ltech_day.reindex(days).to_numpy(float)
    ok &= np.isfinite(h) & np.isfinite(num) & (h > 0)
    r = pd.Series(np.where(ok, num / np.where(h > 0, h, 1.0), np.nan), index=days)
    if ok.sum() < 2 * min_periods:
        return {"days_used": int(ok.sum()), "factors": pd.Series(1.0, index=days), "max_abs_dev": None,
                "flag": None}
    s = r.rolling(2 * half_window + 1, center=True, min_periods=min_periods).median()
    s = s.interpolate(limit_direction="both")
    anchor = float(s.iloc[0])
    if anchor_days > 0:
        first = r.iloc[:anchor_days].dropna()
        if len(first) >= min_periods:
            anchor = float(first.median())
    c = s / anchor
    dev = float((c - 1.0).abs().max())
    return {"days_used": int(ok.sum()), "factors": c, "max_abs_dev": dev, "end_factor": float(c.iloc[-1]),
            "mean_factor": float(c.mean()), "threshold": float(threshold), "flag": bool(dev > threshold)}


# --------------------------------------------------------------------------------------------------
# One call: frozen engine output -> every F2 variant
# --------------------------------------------------------------------------------------------------

@dataclass
class GapRules:
    window: int                      # local fill half-window (days)
    min_days: int                    # local fill: used days needed inside the window
    drift_half_window: int           # drift track: rolling-median half-window (days)
    drift_threshold: float           # drift flag: max_d |c_d - 1| above this
    drift_anchor_days: int = 0       # drift track anchor: median of r over the first days (0: first value of s)
    coverage_min: float = 0.0        # a DT-day with household coverage <= this is treated as missing (F2 variants)


VARIANTS = ("frozen", "sas", "lf", "gaps", "f2", "f2_sas")
VARIANT_DOC = {
    "frozen": "frozen engine as is (a missing DT interval counts 0 kWh)",
    "sas": "E5 skip-and-scale on DT-completeness gaps; frozen E^_offline",
    "lf": "local fill on DT-completeness gaps; frozen E^_offline",
    "gaps": "DT-completeness and zero-household-coverage gaps; ratio-of-sums E^_offline; local fill",
    "f2": "gaps + drift track correction (head-referenced, balance A): the F2 pipeline",
    "f2_sas": "as f2 with skip-and-scale instead of local fill",
}


@dataclass
class LayerResult:
    estimates_kwh: dict
    per_dt_kwh: dict
    completeness: dict
    drift: dict
    dt_day: dict = field(default_factory=dict)       # variant -> days x DT estimate (NaN = no estimate)
    missing: dict = field(default_factory=dict)      # "dt" / "f2" -> days x DT mask used


def apply_layer(est: dict, dt_missing: pd.DataFrame, rules: GapRules, hh: pd.DataFrame, consumer_dt: pd.Series,
                ltech_day: pd.Series, head_day: Optional[pd.Series] = None,
                partial: Optional[pd.DataFrame] = None) -> LayerResult:
    """Every F2 estimate from one frozen-engine output ``est`` (``balance_estimates`` at lambda 0, offline
    'neighbour', with the same ``hh`` and the DT energies whose completeness is ``dt_missing``).

    Order in the F2 variants: (1) missing = DT-incomplete or household coverage <= ``coverage_min``;
    (2) E^_offline replaced by the ratio-of-sums estimate; (3) drift track on balance A (days with every
    DT-day complete) and DT energies divided by its factors; (4) the gap rule.  ``head_day`` defaults to
    ``est['head_day']``."""
    ntl = est["ntl_dt"][0.0]
    m_dt = dt_missing.reindex(index=ntl.index, columns=ntl.columns).fillna(False).astype(bool)
    cov = household_coverage(hh, consumer_dt, ntl.columns, ntl.index)
    m_f2 = m_dt | (cov.reindex(index=ntl.index, columns=ntl.columns).fillna(0.0) <= rules.coverage_min)
    dt_day = est["dt_day"]
    hd = est["head_day"] if head_day is None else head_day
    out, per_dt, frames = {}, {}, {}

    def put(name, frame, rule, mask):
        if rule == "sas":
            tot, pdt = skip_and_scale(frame, mask)
            frames[name] = frame.where(~mask)
        else:
            f = local_fill_frame(frame, mask, rules.window, rules.min_days)
            tot, pdt = float(f.sum().sum()), f.sum().to_dict()
            frames[name] = f
        out[name], per_dt[name] = tot, pdt

    out["frozen"] = float(est["bottom_up"].sum())
    per_dt["frozen"] = ntl.sum().to_dict()
    frames["frozen"] = ntl
    put("sas", ntl, "sas", m_dt)
    put("lf", ntl, "lf", m_dt)
    eoff = offline_estimate_ratio_of_sums(hh, consumer_dt, est["eoff_rules"]["median"]["household"])
    ntl_g = replace_offline_estimate(ntl, est["eoff_dt"], eoff, consumer_dt)
    put("gaps", ntl_g, "lf", m_f2)
    tr = drift_track(hd, dt_day, ltech_day, m_dt, rules.drift_half_window, rules.drift_threshold,
                     anchor_days=rules.drift_anchor_days)
    ntl_d = corrected_ntl_dt(ntl_g, dt_day, tr["factors"])
    put("f2", ntl_d, "lf", m_f2)
    put("f2_sas", ntl_d, "sas", m_f2)
    lin = drift_check(hd, dt_day, ltech_day, m_dt, rules.drift_threshold)
    drift = {k: v for k, v in tr.items() if k != "factors"}
    drift["linear_beta_per_year"] = lin.get("beta_per_year")
    comp = completeness_report(m_dt, hh, consumer_dt, partial)
    comp["f2_total"] = {"dt_days_missing": int(m_f2.to_numpy().sum()),
                        "dt_days_zero_household_coverage_added": int((m_f2 & ~m_dt).to_numpy().sum())}
    return LayerResult(estimates_kwh=out, per_dt_kwh=per_dt, completeness=comp, drift=drift, dt_day=frames,
                       missing={"dt": m_dt, "f2": m_f2})
