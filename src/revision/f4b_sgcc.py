"""Revision F4b (round 2 of F4): the upward-step finding on SGCC, strengthened on the training split only.

Round 1 (``src/revision/f4_sgcc.py``, ``results/revision/f4/``) is the result of record for F4 and is not edited.  This
module is new logic on top of it and of the frozen engine ``src/analytics/ntl_step.py`` (imported, never edited).

Why a partition of the training rows: no unopened labelled SGCC row exists (E4 opened the 8,474 test rows; the F4
diagnosis read the 33,898 training labels in aggregate; ``datasetsmall.csv`` holds a subset of the same consumers).  F4b
therefore splits the 33,898 training rows, with a new random stream and before any F4b label read, into

- D (development, 60 %): every F4b design choice is made on D only;
- H (held out, 40 %): scored once after the F4b pre-registration.  H is **not fresh**: the F4 diagnosis read these
  labels in aggregate (for example the upward-step AUC over all 33,898 training rows).  H is only free of F4b's own
  design choices.

Label access goes through :func:`labels_of`, which reads the FLAG column and drops every row outside the requested set
before returning (unit-tested).  The 8,474 test rows are never labelled here.
"""

from __future__ import annotations

import hashlib

import numpy as np

from src.revision import f4_sgcc as F

PARTITION_STREAM = "revision.f4b.partition"
H_SHARE = 0.40                     # [our choice] share of the training rows held out
ZERO_KWH = 0.0                     # a present day equal to this is a "zero day"


# ---------------------------------------------------------------------------------------------------------------
# Partition and label access
# ---------------------------------------------------------------------------------------------------------------

def partition(tr: np.ndarray, rng: np.random.Generator, h_share: float = H_SHARE) -> tuple[np.ndarray, np.ndarray]:
    """(D, H): the training rows permuted by ``rng``; the first round(h_share * n) are H, the rest D.  Both returned
    sorted (row numbers of the SGCC file).  Label-free."""
    tr = np.asarray(tr)
    p = rng.permutation(len(tr))
    k = int(round(h_share * len(tr)))
    h = np.sort(tr[p[:k]])
    d = np.sort(tr[p[k:]])
    return d, h


def rows_sha(rows: np.ndarray) -> str:
    return hashlib.sha256(np.asarray(np.sort(rows), np.int64).tobytes()).hexdigest()


def labels_of(rows: np.ndarray, te: np.ndarray, flags_loader=None) -> np.ndarray:
    """FLAG of ``rows`` only, in ``rows`` order.  Refuses any test row.  The full column is read and every other value
    is dropped before anything is returned."""
    rows, te = np.asarray(rows), np.asarray(te)
    if np.intersect1d(rows, te).size:
        raise ValueError("a requested row is a test row: F4b never reads test-row labels")
    if flags_loader is None:
        from src.analytics import evaluate as V
        flags = V.sgcc_full_flags(F.SGCC_CSV)
    else:
        flags = flags_loader()
    y = np.asarray(flags)[rows].astype(np.int64).copy()
    del flags
    return y


# ---------------------------------------------------------------------------------------------------------------
# Scores and label-free features (all rows; the frozen engine functions do every C1-style computation)
# ---------------------------------------------------------------------------------------------------------------

def scan_up(y: np.ndarray, min_seg: int = 14, row_chunk: int = F.ROW_CHUNK) -> dict:
    """Largest-t **upward** step of y: the frozen ``ntl_step.step_scan`` on -y (whole record) with segment length
    ``min_seg`` (frozen L = 14; other values only through the function argument).  Returns has_step, tau, delta (the
    upward shift, > 0) and t for the largest-t rule, and delta_size (largest shift by the "size" rule)."""
    from src.analytics import ntl_step as S
    n = len(y)
    out = {"has_step": np.zeros(n, bool), "tau": np.full(n, -1, np.int64), "delta": np.zeros(n), "t": np.zeros(n),
           "delta_size": np.zeros(n)}
    for i in range(0, n, row_chunk):
        r = slice(i, min(i + row_chunk, n))
        s = S.step_scan(-y[r], None, min_seg)
        out["has_step"][r] = s["has_step"]
        for k in ("tau", "delta", "t"):
            out[k][r] = s["t"][k]
        out["delta_size"][r] = s["size"]["delta"]
    return out


def trend_t(y: np.ndarray) -> np.ndarray:
    """OLS slope t of y against the day index over the valid days (rows with < 3 valid days: 0).  Ranking use only."""
    v = ~np.isnan(y)
    x = np.broadcast_to(np.arange(y.shape[1], dtype=float), y.shape)
    z = np.where(v, y, 0.0)
    xv = np.where(v, x, 0.0)
    n = v.sum(axis=1).astype(float)
    sx, sy = xv.sum(axis=1), z.sum(axis=1)
    sxx, sxy, syy = (xv * xv).sum(axis=1), (xv * z).sum(axis=1), (z * z).sum(axis=1)
    out = np.zeros(len(y))
    ok = n >= 3
    with np.errstate(invalid="ignore", divide="ignore"):
        Sxx = sxx - sx * sx / n
        Sxy = sxy - sx * sy / n
        Syy = syy - sy * sy / n
        b = Sxy / Sxx
        sse = np.clip(Syy - b * Sxy, 0.0, None)
        se = np.sqrt(sse / (n - 2) / Sxx)
        t = b / np.maximum(se, 1e-12)
    ok &= np.isfinite(t)
    out[ok] = t[ok]
    return out


def half_diff(y: np.ndarray) -> np.ndarray:
    """Median y over the second half of the row's valid days minus the median over the first half (0 if < 2)."""
    out = np.zeros(len(y))
    for i in range(len(y)):
        v = y[i][~np.isnan(y[i])]
        if len(v) >= 2:
            m = len(v) // 2
            out[i] = np.median(v[m:]) - np.median(v[:m])
    return out


def zero_share(kwh: np.ndarray) -> np.ndarray:
    """Share of the present days with exactly 0 kWh (no present day: 0)."""
    on = ~np.isnan(kwh)
    nz = (on & (np.nan_to_num(kwh, nan=-1.0) == ZERO_KWH)).sum(axis=1)
    return np.where(on.sum(axis=1) > 0, nz / np.maximum(on.sum(axis=1), 1), 0.0)


def longest_zero_run(kwh: np.ndarray) -> np.ndarray:
    """Longest run of consecutive present 0-kWh days."""
    zero = (np.nan_to_num(kwh, nan=-1.0) == ZERO_KWH).astype(np.int8)
    out = np.zeros(len(kwh), np.int64)
    for i in np.flatnonzero(zero.any(axis=1)):
        d = np.diff(np.concatenate([[0], zero[i], [0]]))
        out[i] = int((np.flatnonzero(d == -1) - np.flatnonzero(d == 1)).max())
    return out


def zero_before_share(kwh: np.ndarray, tau: np.ndarray) -> np.ndarray:
    """Share of 0-kWh days among the present days before ``tau`` (tau < 1: 0)."""
    on = ~np.isnan(kwh)
    zero = on & (np.nan_to_num(kwh, nan=-1.0) == ZERO_KWH)
    cz = np.hstack([np.zeros((len(kwh), 1)), np.cumsum(zero, axis=1)])
    co = np.hstack([np.zeros((len(kwh), 1)), np.cumsum(on, axis=1)])
    r = np.arange(len(kwh))
    t = np.clip(tau, 0, kwh.shape[1])
    with np.errstate(invalid="ignore", divide="ignore"):
        s = cz[r, t] / co[r, t]
    return np.where((tau >= 1) & (co[r, t] > 0), s, 0.0)


def features(kwh: np.ndarray, groups: np.ndarray, log=print) -> dict:
    """Every label-free development feature of one peer partition (all rows)."""
    import time as _t
    t0 = _t.perf_counter()
    y = F.peer_ratio(kwh, groups)
    log(f"peer ratio {(_t.perf_counter() - t0):.1f} s")
    T = kwh.shape[1]
    up = scan_up(y)
    down = F.scan_whole(y)
    out = {"up_t": up["t"], "up_delta": up["delta"], "up_delta_size": up["delta_size"], "up_has": up["has_step"],
           "up_tau_pos": np.where(up["tau"] >= 0, up["tau"] / T, -1.0), "c1_t": down["t"],
           "level": F.level_score(y), "trend_t": trend_t(y), "half_diff": half_diff(y)}
    log(f"scans {(_t.perf_counter() - t0):.1f} s")
    for L in (60, 120):
        out[f"up_t_L{L}"] = scan_up(y, L)["t"]
    del y
    log(f"L scans {(_t.perf_counter() - t0):.1f} s")
    kwh_nz = np.where(kwh == ZERO_KWH, np.nan, kwh)
    y_nz = F.peer_ratio(kwh_nz, groups)
    upz = scan_up(y_nz)
    out["up_t_nz"] = upz["t"]
    out["up_delta_nz"] = upz["delta"]
    out["up_tau_pos_nz"] = np.where(upz["tau"] >= 0, upz["tau"] / T, -1.0)
    out["up_t_nz_L60"] = scan_up(y_nz, 60)["t"]
    out["level_nz"] = F.level_score(y_nz)
    out["trend_t_nz"] = trend_t(y_nz)
    del y_nz, kwh_nz
    log(f"zero-masked {(_t.perf_counter() - t0):.1f} s")
    out["missing_share"] = F.missing_share(kwh)
    out["zero_share"] = zero_share(kwh)
    out["leading_missing"] = F.leading_missing_days(kwh).astype(float)
    out["longest_zero_run"] = longest_zero_run(kwh).astype(float)
    out["zero_before_share"] = zero_before_share(kwh, up["tau"])
    out["median_kwh"] = F.consumer_level(kwh)
    return out


# ---------------------------------------------------------------------------------------------------------------
# Ranking statistics and label-free combinations
# ---------------------------------------------------------------------------------------------------------------

def precision_top(score, y, share) -> float:
    """Precision among the round(share * n) highest scores (stable order, as round 1)."""
    k = max(1, int(round(share * len(y))))
    return float(np.asarray(y)[np.argsort(-np.asarray(score, float), kind="stable")[:k]].mean())


def map_at_n(score, y, n_top) -> float:
    from src.analytics import evaluate as V
    return float(V.map_at_n(np.asarray(score, float), np.asarray(y), n_top))


def rank_combo(members, weights=None) -> np.ndarray:
    """Weighted mean of the members' average-rank percentiles (equal weights if None) [our choice: no learned
    weights].  Equal weights reproduce ``ntl_step.rank_average``."""
    from scipy.stats import rankdata
    r = np.array([rankdata(np.asarray(s, float), method="average") / len(s) for s in members])
    w = np.ones(len(members)) if weights is None else np.asarray(weights, float)
    return (w[:, None] * r).sum(axis=0) / w.sum()


DEV_COMBOS = {
    "up_t+missing_share": ("up_t", "missing_share"),
    "up_t+zero_share": ("up_t", "zero_share"),
    "up_t+trend_t": ("up_t", "trend_t"),
    "up_t+missing_share+zero_share": ("up_t", "missing_share", "zero_share"),
    "up_t_nz+missing_share": ("up_t_nz", "missing_share"),
    "up_t_L60+missing_share": ("up_t_L60", "missing_share"),
    "up_t+half_diff": ("up_t", "half_diff"),
    "up_t+up_delta": ("up_t", "up_delta"),
    "up_t_nz+trend_t_nz": ("up_t_nz", "trend_t_nz"),
    "up_t_nz+up_t": ("up_t_nz", "up_t"),
    "up_t_nz+median_kwh": ("up_t_nz", "median_kwh"),
}


# ---------------------------------------------------------------------------------------------------------------
# The F4b score (pre-registered in results/revision/f4b/design.md)
# ---------------------------------------------------------------------------------------------------------------

ZERO_STRATA_EDGES = (0.0, 0.05, 0.25)       # zero-share strata {0}, (0, 0.05], (0.05, 0.25], (0.25, 1] [our choice]


def mask_low(kwh: np.ndarray, q: float = ZERO_KWH) -> np.ndarray:
    """Every present day with kWh <= q set to missing (q = 0: exactly the 0-kWh days, SGCC has no negative value)."""
    x = np.asarray(kwh, float)
    return np.where(x <= q, np.nan, x)


def f4b_up_t_nz(kwh: np.ndarray, groups: np.ndarray, q: float = ZERO_KWH, min_seg: int = 14) -> np.ndarray:
    """F4b score: 0-kWh days (kWh <= q) treated as missing, then the frozen peer log ratio and the frozen step scan on
    -y (whole record, segment length ``min_seg``, frozen 14); the Welch t of the largest-t upward step, 0 if none."""
    return scan_up(F.peer_ratio(mask_low(kwh, q), groups), min_seg)["t"]


def zero_strata(zs: np.ndarray, edges=ZERO_STRATA_EDGES) -> np.ndarray:
    """0: zero share == 0; 1: (0, 0.05]; 2: (0.05, 0.25]; 3: (0.25, 1]."""
    return np.digitize(zs, edges, right=True)


def quantile_strata(v: np.ndarray, k: int = 5) -> tuple[np.ndarray, list]:
    """k strata by the quantiles of ``v`` over all rows (label-free edges); returns (stratum, edges)."""
    edges = [float(e) for e in np.quantile(v, np.linspace(0, 1, k + 1)[1:-1])]
    return np.digitize(v, edges, right=True), edges
