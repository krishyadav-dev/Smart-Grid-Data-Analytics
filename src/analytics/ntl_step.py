"""Phase 4b consumer theft detector candidates (design ``results/final/phase4/phase4b_design.md``, approved by the
owner 2026-12-02 with changes).

Engine inputs only: the consumer meters' daily energy from the Phase 2 head-end path, the DT meters' energy, the
head-end roster (household -> DT) and, for the twin rule only, the source-group exclusion mask
(:func:`same_source_mask`, owner decision D3).  No voltage, no labels, no LV-overlay file, no GIS.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data_source.config import PROJECT_ROOT


# --------------------------------------------------------------------------
# Twin rule (owner decision D3): the only reader of the source-group file
# --------------------------------------------------------------------------

def same_source_mask(households, path: str | Path | None = None) -> np.ndarray:
    """(n, n) boolean mask over ``households``: True where two households share an eMARC source (the diagonal
    included), i.e. the pairs a peer comparison must exclude.  Only a mask leaves this function (decision D3)."""
    p = Path(path) if path is not None else PROJECT_ROOT / "results" / "layer3_v2" / "ntl" / "source_groups_v2.parquet"
    g = pd.read_parquet(p, columns=["household", "source_group"]).set_index("household").source_group
    code = g.reindex(list(households))
    if code.isna().any():
        raise ValueError(f"{int(code.isna().sum())} households have no source group")
    c = code.to_numpy()
    return c[:, None] == c[None, :]


# --------------------------------------------------------------------------
# Fixed settings (design section 5: no data-driven choice; each [our choice])
# --------------------------------------------------------------------------
# Clarifications written before any run (2026-12-02), where the approved design leaves a detail open:
#  - a comparison window W limits each side of a candidate change day tau to the W calendar days next to it
#    ([tau - W, tau) and [tau, tau + W)); "whole" uses every day from 1 January to the cut-off;
#  - the minimum segment L counts the valid days (online, with at least one peer) on each side;
#  - C1's step day is the tau with the largest Welch t among Delta > 0 (design section 3); its score option
#    is the size Delta or the t statistic at that tau;
#  - C2 / C2-lin score every household by s^_i; their score option names the statistic that places the step:
#    "t" = the C1 step day (largest t), "size" = the tau with the largest Delta (among Delta > 0, L each side);
#    without this, the two C2 settings of one W would be the same configuration;
#  - candidates for attribution: households of the DT with a located step and a positive drop u_i;
#  - a household without a located step scores 0 (C1) and s^ = 0 (C2).
EPS_KWH = 0.1                  # [our choice: keeps near-zero days finite; about 2 % of the mean household day]
MIN_SEGMENT_DAYS = 14          # L [our choice]
WINDOWS = {"w28": 28, "w56": 56, "whole": None}     # W [design section 5]
SCORES = ("size", "t")
U_FACTOR = 2.0                 # upper bound s_i <= 2 u_i [our choice: design section 3]
K_BOUND = 0.1                  # C2-lin |k_j| <= 0.1 [our choice, owner decision 2026-12-02]
SE2_FLOOR = 1e-12              # guards a zero-variance pair of segments [our choice]


# --------------------------------------------------------------------------
# C1: step in the household's own energy, normalised by its DT peers
# --------------------------------------------------------------------------

def peer_log_ratio(hh: pd.DataFrame, consumer_dt: pd.Series, exclude: np.ndarray | None) -> np.ndarray:
    """y_i,d = log((E_i,d + eps) / (P_i,d + eps)), P_i,d the mean energy that day of the other online households
    on household i's DT, without the pairs in ``exclude`` ((n, n) bool over ``hh.index``; None: no exclusion).
    NaN where household i is offline or has no peer online.  ``hh``: households x days metered kWh, NaN offline."""
    x = hh.to_numpy(float)
    on = ~np.isnan(x)
    if (x[on] < 0).any():
        raise ValueError("negative metered daily energy")
    dt_of = consumer_dt.reindex(hh.index).to_numpy()
    if pd.isna(dt_of).any():
        raise ValueError("a household has no DT")
    y = np.full(x.shape, np.nan)
    for j in pd.unique(dt_of):
        r = np.flatnonzero(dt_of == j)
        allow = ~np.eye(len(r), dtype=bool)
        if exclude is not None:
            allow &= ~exclude[np.ix_(r, r)]
        a = allow.astype(float)
        xs = np.where(on[r], x[r], 0.0)
        s, n = a @ xs, a @ on[r].astype(float)
        ok = on[r] & (n > 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            y[r] = np.where(ok, np.log((xs + EPS_KWH) / (s / np.where(n > 0, n, 1.0) + EPS_KWH)), np.nan)
    return y


def _prefix(v: np.ndarray) -> tuple:
    """Prefix sums (with a leading 0 column) of the valid values, their squares and the valid count."""
    valid = ~np.isnan(v)
    z = np.where(valid, v, 0.0)
    pad = np.zeros((v.shape[0], 1))
    return (np.hstack([pad, np.cumsum(z, axis=1)]), np.hstack([pad, np.cumsum(z * z, axis=1)]),
            np.hstack([pad, np.cumsum(valid, axis=1, dtype=float)]))


def _bounds(n_days: int, window: int | None) -> tuple:
    """Candidate change days tau = 1..T-1 and each side's [lo, tau), [tau, hi)."""
    tau = np.arange(1, n_days)
    if window is None:
        return tau, np.zeros_like(tau), np.full_like(tau, n_days)
    return tau, np.maximum(tau - window, 0), np.minimum(tau + window, n_days)


def step_scan(y: np.ndarray, window: int | None, min_seg: int = MIN_SEGMENT_DAYS) -> dict:
    """One downward mean shift per household (rows of ``y``, NaN = no value).  For every candidate day tau the
    shift Delta = mean before - mean from tau (within the window) and its Welch t; candidates need ``min_seg``
    valid days on each side and Delta > 0.  Returns, per household, the step day by each rule ("t": largest t,
    "size": largest Delta; -1 if none) with its Delta and t."""
    c1, c2, cn = _prefix(y)
    tau, lo, hi = _bounds(y.shape[1], window)
    nb, na = cn[:, tau] - cn[:, lo], cn[:, hi] - cn[:, tau]
    sb, sa = c1[:, tau] - c1[:, lo], c1[:, hi] - c1[:, tau]
    qb, qa = c2[:, tau] - c2[:, lo], c2[:, hi] - c2[:, tau]
    with np.errstate(invalid="ignore", divide="ignore"):
        mb, ma = sb / nb, sa / na
        vb = np.clip((qb - sb * mb) / (nb - 1), 0.0, None)
        va = np.clip((qa - sa * ma) / (na - 1), 0.0, None)
        delta = mb - ma
        t = delta / np.sqrt(np.maximum(vb / nb + va / na, SE2_FLOOR))
    ok = (nb >= min_seg) & (na >= min_seg) & (delta > 0)
    has = ok.any(axis=1)
    rows = np.arange(y.shape[0])
    out = {"has_step": has}
    for rule, key in (("t", t), ("size", delta)):
        k = np.argmax(np.where(ok, key, -np.inf), axis=1)            # ties: the earliest day
        out[rule] = {"tau": np.where(has, tau[k], -1),
                     "delta": np.where(has, delta[rows, k], 0.0), "t": np.where(has, t[rows, k], 0.0)}
    return out


def drop_kwh(hh: pd.DataFrame, tau: np.ndarray, window: int | None) -> np.ndarray:
    """u_i: mean metered kWh per online day before the step day minus from it (same window); NaN if no step or
    a side has no online day."""
    x = hh.to_numpy(float)
    c1, _, cn = _prefix(x)
    n_days = x.shape[1]
    t = np.clip(tau, 1, n_days - 1)
    lo = np.zeros_like(t) if window is None else np.maximum(t - window, 0)
    hi = np.full_like(t, n_days) if window is None else np.minimum(t + window, n_days)
    r = np.arange(x.shape[0])
    nb, na = cn[r, t] - cn[r, lo], cn[r, hi] - cn[r, t]
    with np.errstate(invalid="ignore", divide="ignore"):
        u = (c1[r, t] - c1[r, lo]) / nb - (c1[r, hi] - c1[r, t]) / na
    return np.where((tau >= 1) & (nb > 0) & (na > 0), u, np.nan)


def c1_scores(hh: pd.DataFrame, consumer_dt: pd.Series, exclude: np.ndarray | None) -> dict:
    """C1 for every (score, W): {"scores": {(score, W): household Series}, "scans": {W: step_scan}}."""
    y = peer_log_ratio(hh, consumer_dt, exclude)
    scans, out = {}, {}
    for w, win in WINDOWS.items():
        scans[w] = step_scan(y, win)
        for sc in SCORES:
            out[sc, w] = pd.Series(scans[w]["t"]["delta" if sc == "size" else "t"], index=hh.index)
    return {"scores": out, "scans": scans}


# --------------------------------------------------------------------------
# C2 / C2-lin: the step attributed through the DT balance
# --------------------------------------------------------------------------

def dt_balance(dt_day: pd.DataFrame, hh: pd.DataFrame, consumer_dt: pd.Series) -> pd.DataFrame:
    """b_j,d = E_DT,j,d - sum of the online households' metered kWh - E^_offline,j,d, with the household's
    own-history median rule (``ntl_engine.offline_estimate``; design section 3: the neighbour rule would compare a
    household with same-source peers).  days x DT."""
    from . import ntl_engine as N
    days = pd.DatetimeIndex(hh.columns)
    dt_day = dt_day.reindex(days)
    if dt_day.isna().any().any():
        raise ValueError("DT energy missing on a day of the household window")
    eoff, _ = N.offline_estimate(hh)
    billed = N.per_dt(hh, consumer_dt, dt_day.columns).reindex(days)
    return N.netted_dt(dt_day - billed, billed, N.per_dt(eoff, consumer_dt, dt_day.columns).reindex(days), 0.0)


def attribute(b: np.ndarray, tau: np.ndarray, upper: np.ndarray, e_dt: np.ndarray | None = None,
              k_bound: float = K_BOUND) -> np.ndarray:
    """Bounded least squares b_d = c + [k e_d] + sum_i s_i 1[d >= tau_i] + error, with 0 <= s_i <= upper_i, c free,
    and |k| <= k_bound (C2-lin, when ``e_dt`` is given).  Returns s^ (one per candidate)."""
    from scipy.optimize import lsq_linear
    n_days, m = len(b), len(tau)
    if m == 0:
        return np.zeros(0)
    d = np.arange(n_days)
    cols, lo, hi = [np.ones(n_days)], [-np.inf], [np.inf]
    if e_dt is not None:
        scale = float(np.mean(e_dt))                       # k e = (k scale)(e / scale): conditioning only
        cols.append(np.asarray(e_dt, float) / scale)
        lo.append(-k_bound * scale)
        hi.append(k_bound * scale)
    a = np.column_stack(cols + [(d[:, None] >= np.asarray(tau)[None, :]).astype(float)])
    # bounded-variable least squares (active set): exact at the bounds, so households held at 0 tie exactly;
    # where steps share a day the split between them is not unique and BVLS returns one deterministic solution
    res = lsq_linear(a, np.asarray(b, float), bounds=(np.r_[lo, np.zeros(m)], np.r_[hi, upper]),
                     method="bvls", max_iter=10000)
    if res.status < 1:
        raise RuntimeError(f"bounded least squares did not converge (status {res.status})")
    return np.clip(res.x[len(cols):], 0.0, upper)


def c2_scores(hh: pd.DataFrame, consumer_dt: pd.Series, scans: dict, balance: pd.DataFrame,
              dt_day: pd.DataFrame | None) -> dict:
    """C2 (``dt_day`` None) or C2-lin (``dt_day``: days x DT energy, the k_j regressor) for every (score, W):
    {(score, W): household Series of s^ (kWh/day)}."""
    dt_of = consumer_dt.reindex(hh.index).to_numpy()
    days = pd.DatetimeIndex(hh.columns)
    out = {}
    for w, win in WINDOWS.items():
        for sc in SCORES:
            tau = scans[w]["t" if sc == "t" else "size"]["tau"]
            u = drop_kwh(hh, tau, win)
            cand = (tau >= 1) & (u > 0)
            s = np.zeros(len(hh))
            for j in balance.columns:
                r = np.flatnonzero((dt_of == j) & cand)
                e = None if dt_day is None else dt_day[j].reindex(days).to_numpy(float)
                s[r] = attribute(balance[j].to_numpy(float), tau[r], U_FACTOR * u[r], e)
            out[sc, w] = pd.Series(s, index=hh.index)
    return out


# --------------------------------------------------------------------------
# C3: equal-weight rank ensemble
# --------------------------------------------------------------------------

def rank_average(*scores) -> np.ndarray:
    """Mean of the members' ranks scaled to (0, 1] (average ranks for ties) [our choice: no learned weights]."""
    from scipy.stats import rankdata
    return np.mean([rankdata(np.asarray(s, float), method="average") / len(s) for s in scores], axis=0)
