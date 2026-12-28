"""Paper revision F3: consumer theft scores aimed at the E3 failure causes (engine side; no labels).

E3 (``results/revision/e3/report.md``) found that the frozen detectors (Stage 5 Jokar, Phase 4b C1) lose most of
their skill on theft that changes *when* energy is stolen: N4 night-only (Jokar update below chance) and N3
intermittent (AP <= 0.057); deep peak clipping (N2) is found, shallow clipping is not.  The scores here read only
engine inputs: the consumer meters' 15-min energy from the Phase 2 head-end archive (``ami/ami_2024-MM.parquet``),
the head-end roster (household -> DT) and, for the peer comparison only, the same-source exclusion mask of
:func:`ntl_step.same_source_mask` (owner decision D3, as C1).  Nothing here reads a label file.

Scores (each a household score at a cut-off day; larger = more suspicious):

- ``block``: time-of-day block shares against DT peers.  Per day, the share of the day's energy in each of the
  :data:`N_BLOCKS` blocks of :data:`BLOCK_HOURS` hours, as a log ratio to the mean share of the household's DT peers
  that day (peers as C1: other online households of the DT, same-source pairs excluded).  For each block the
  C1 step scan (:func:`ntl_step.step_scan`, whole window, largest Welch t of a downward mean shift) is run on that
  series; the score is the largest t over the blocks.  Aimed at N4 (a night-window reduction) without fixing the
  window in advance.
- ``peak``: the day's peak-to-mean ratio (largest 15-min value over the day's mean 15-min value) as a log ratio to
  the DT peers' mean that day; the C1 step scan's t.  Aimed at N2 (peak clipping).
- ``frac``: the change in the fraction of anomalously low days.  On C1's own series y (log of the household's daily
  energy over its DT peers' mean, :func:`ntl_step.peer_log_ratio`), with the household's median m over every valid
  day up to the cut-off, the asymmetry A(days) = share of the days with y < m - tau minus the share with y > m + tau;
  the score is A over the trailing :data:`FRAC_WINDOW_DAYS` days minus A over the earlier days.  A symmetric honest
  series scores about 0 in both parts; intermittent theft (ON days far below the median, OFF days at it) raises the
  recent part.  Aimed at N3.

The fusion is the mean of the members' ranks (:func:`ntl_step.rank_average`, no weights), as fixed in the F3
pre-registration.  ``ntl_step`` is imported, not edited (guardrail G10).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics import ntl_step as S

HOURS = 24
BLOCK_HOURS = 4                    # [our choice] six 4-h blocks from 00:00
N_BLOCKS = HOURS // BLOCK_HOURS
EPS_SHARE = 0.01                   # [our choice] keeps an empty block finite (shares are in [0, 1])
EPS_RATIO = 0.01                   # [our choice] the same for the peak-to-mean ratio (>= 1 on any day with energy)
FRAC_TAU = 0.5                     # tau [set on development data: scripts/revision_f3_dev.py grid]
FRAC_WINDOW_DAYS = 46              # trailing window [set on development data: the same grid]
SCORES = ("block", "peak", "frac")


# --------------------------------------------------------------------------
# Inputs: hourly energy and the daily 15-min maximum from the head-end archive
# --------------------------------------------------------------------------

def hourly_from_ami(ami_dir: str | Path) -> tuple[list[str], pd.DatetimeIndex, np.ndarray, np.ndarray]:
    """(household ids, days, H, M): H (households, days, 24) kWh per hour, M (households, days) the largest 15-min
    kWh of the day; NaN on every day with a missing sample (as :func:`ntl_detector.ami_vectors`)."""
    files = sorted(Path(ami_dir).glob("ami_*.parquet"))
    if not files:
        raise FileNotFoundError(f"no ami_*.parquet in {ami_dir}")
    hs, ms, days, ids = [], [], [], None
    for f in files:
        t = pd.read_parquet(f)
        ts = pd.DatetimeIndex(t.pop("timestamp"))
        ids = list(t.columns) if ids is None else ids
        if list(t.columns) != ids:
            raise ValueError(f"{f.name}: household columns differ from the first month")
        spd = int(round(pd.Timedelta(days=1) / (ts[1] - ts[0])))
        if spd != 96 or len(ts) % spd or ts[0] != ts[0].normalize():
            raise ValueError(f"{f.name}: not whole days of 96 samples")
        x = t[ids].to_numpy(dtype=np.float32, na_value=np.nan).T / 1e3
        x = x.reshape(len(ids), len(ts) // spd, spd)
        bad = np.isnan(x).any(axis=2)
        h = x.reshape(len(ids), x.shape[1], HOURS, spd // HOURS).sum(axis=3)
        m = x.max(axis=2)
        h[bad] = np.nan
        m[bad] = np.nan
        hs.append(h)
        ms.append(m)
        days.append(ts[::spd])
        del t, x
    return ids, pd.DatetimeIndex(np.concatenate(days)), np.concatenate(hs, axis=1), np.concatenate(ms, axis=1)


# --------------------------------------------------------------------------
# Peer comparison (same peers as C1)
# --------------------------------------------------------------------------

def peer_log_ratio(v: np.ndarray, dt_of: np.ndarray, exclude: np.ndarray | None, eps: float) -> np.ndarray:
    """y_i,d = log((v_i,d + eps) / (P_i,d + eps)), P the mean of ``v`` that day over the other households of i's DT
    with a value, same-source pairs (``exclude``) left out; NaN where i has no value or no peer.  The same rule as
    :func:`ntl_step.peer_log_ratio`, for any non-negative daily quantity and an ``eps`` suited to its scale."""
    v = np.asarray(v, float)
    on = ~np.isnan(v)
    y = np.full(v.shape, np.nan)
    for j in pd.unique(dt_of):
        r = np.flatnonzero(dt_of == j)
        allow = ~np.eye(len(r), dtype=bool)
        if exclude is not None:
            allow &= ~exclude[np.ix_(r, r)]
        a = allow.astype(float)
        vs = np.where(on[r], v[r], 0.0)
        s, n = a @ vs, a @ on[r].astype(float)
        ok = on[r] & (n > 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            y[r] = np.where(ok, np.log((vs + eps) / (s / np.where(n > 0, n, 1.0) + eps)), np.nan)
    return y


def block_shares(H: np.ndarray, block_hours: int = BLOCK_HOURS) -> np.ndarray:
    """(households, days, blocks) share of the day's energy in each block; NaN on a missing day or a zero day."""
    n, d, _ = H.shape
    b = H.reshape(n, d, HOURS // block_hours, block_hours).sum(axis=3)
    tot = b.sum(axis=2, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(tot > 0, b / tot, np.nan)


def peak_to_mean(H: np.ndarray, M: np.ndarray) -> np.ndarray:
    """(households, days) largest 15-min value over the day's mean 15-min value; NaN on a missing or zero day."""
    tot = H.sum(axis=2)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(tot > 0, M / (tot / 96.0), np.nan)


class Series:
    """The peer-normalised day series of one data set, computed once for all cut-offs (a day's value uses only
    that day's data, so truncating at a cut-off gives the series a run to that cut-off would compute)."""

    def __init__(self, ids, days, H, M, daily: pd.DataFrame, consumer_dt: pd.Series, exclude: np.ndarray | None):
        self.ids = list(ids)
        self.days = pd.DatetimeIndex(days)
        dt_of = consumer_dt.reindex(self.ids).to_numpy()
        if pd.isna(dt_of).any():
            raise ValueError("a household has no DT")
        sh = block_shares(H)
        self.y_block = [peer_log_ratio(sh[:, :, k], dt_of, exclude, EPS_SHARE) for k in range(sh.shape[2])]
        self.y_peak = peer_log_ratio(peak_to_mean(H, M), dt_of, exclude, EPS_RATIO)
        dd = daily.reindex(index=self.ids, columns=self.days)
        self.y_energy = S.peer_log_ratio(dd, consumer_dt, exclude)

    def cut(self, cutoff) -> int:
        """Number of days up to and including ``cutoff``."""
        return int(np.searchsorted(self.days, pd.Timestamp(cutoff), side="right"))


def step_t(y: np.ndarray) -> np.ndarray:
    """C1's step statistic on any series: the largest Welch t of a downward mean shift (whole window, at least
    ``ntl_step.MIN_SEGMENT_DAYS`` valid days each side); 0 where no step is located."""
    return S.step_scan(y, None)["t"]["t"]


def score_block(ser: Series, n: int) -> np.ndarray:
    return np.max([step_t(y[:, :n]) for y in ser.y_block], axis=0)


def score_peak(ser: Series, n: int) -> np.ndarray:
    return step_t(ser.y_peak[:, :n])


def _asym(w: np.ndarray, med: np.ndarray, tau: float) -> np.ndarray:
    valid = ~np.isnan(w)
    cnt = valid.sum(axis=1)
    lo = ((w < med - tau) & valid).sum(axis=1)
    hi = ((w > med + tau) & valid).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(cnt > 0, (lo - hi) / np.where(cnt > 0, cnt, 1), np.nan)


def score_frac(ser: Series, n: int, tau: float = FRAC_TAU, window: int = FRAC_WINDOW_DAYS) -> np.ndarray:
    y = ser.y_energy[:, :n]
    with np.errstate(all="ignore"):
        med = np.nanmedian(y, axis=1, keepdims=True)
    split = max(0, n - window)
    recent = _asym(y[:, split:], med, tau)
    earlier = _asym(y[:, :split], med, tau) if split > 0 else np.zeros(len(y))
    return recent - np.nan_to_num(earlier)


SCORE_FUNCS = {"block": score_block, "peak": score_peak, "frac": score_frac}


def scores_at(ser: Series, cutoff) -> dict:
    n = ser.cut(cutoff)
    return {k: f(ser, n) for k, f in SCORE_FUNCS.items()}


def rank_fusion(*scores) -> np.ndarray:
    """Mean rank (:func:`ntl_step.rank_average`, no weights); a missing score (NaN) ranks lowest."""
    return S.rank_average(*[np.where(np.isnan(np.asarray(s, float)), -np.inf, np.asarray(s, float))
                            for s in scores])
