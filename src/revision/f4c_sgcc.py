"""Revision F4c: does a drop come before the rise?  A descriptive check of the "caught thief" reading on SGCC.

F4 found that labelled SGCC thieves have a strong **upward** step against random peers (AUC 0.6525 on the training
split).  One reading is that the labels mark consumers whose theft ended inside the record (for example after an
inspection): metered use would then drop while the theft runs and recover afterwards.  That reading predicts a
**dip-then-recovery** shape (a downward step, later an upward step), not a plain rise.  F4c measures that shape.

Status: descriptive only.  Every SGCC training label was already read in aggregate by F4 and F4b, and the test rows
were opened by E4, so nothing here is a fresh test.  The 8,474 test rows are never labelled here (labels go through
``f4_sgcc.training_labels``).

New logic only; the frozen engine ``src/analytics/ntl_step.py`` and the round-1/round-2 modules are imported, never
edited.

Scores per consumer, on the peer log ratio y (``f4_sgcc.peer_ratio``, random groups of 448 as E4/F4):

- ``t_up``: the largest-t upward step over the whole record (as F4/F4b: ``f4b_sgcc.scan_up``), day ``tau_up``.
- ``t_down_pre``: the largest-t **downward** step inside the part of the record **before** ``tau_up`` (frozen
  ``step_scan``, L = 14 valid days each side); 0 if the consumer has no upward step or no downward step fits.
- ``t_recovery``: the largest-t upward step on the days from ``tau_down_pre`` on (the recovery measured after the
  drop only, so the level before the drop does not dilute it).
- ``dip = min(t_down_pre, t_recovery)``: large only when a clear drop is followed later by a clear recovery.
- control ``bump``: the mirror shape (a rise, later a fall): from the largest-t downward step over the whole record
  (``f4_sgcc.scan_whole``, the frozen C1 scan), the largest-t upward step before it, and the largest-t downward step
  from that rise on; ``bump = min(t_up_pre, t_fall)``.
"""

from __future__ import annotations

import numpy as np

from src.analytics import ntl_step as S
from src.revision import f4_sgcc as F

MIN_SEG = S.MIN_SEGMENT_DAYS        # frozen L = 14


def _mask_from(y: np.ndarray, tau: np.ndarray) -> np.ndarray:
    """y with every day >= tau set to NaN, per row; rows with tau < 0 (no step) become all NaN."""
    y = np.asarray(y, float)
    tau = np.asarray(tau)
    cols = np.arange(y.shape[1])[None, :]
    cut = np.where(tau < 0, 0, tau)[:, None]
    return np.where(cols < cut, y, np.nan)


def _mask_before(y: np.ndarray, tau: np.ndarray) -> np.ndarray:
    """y with every day < tau set to NaN, per row; rows with tau < 0 (no step) become all NaN."""
    y = np.asarray(y, float)
    tau = np.asarray(tau)
    cols = np.arange(y.shape[1])[None, :]
    cut = np.where(tau < 0, y.shape[1], tau)[:, None]
    return np.where(cols >= cut, y, np.nan)


def _scan(y: np.ndarray, sign: float, row_chunk: int) -> dict:
    n = len(y)
    out = {"has_step": np.zeros(n, bool), "tau": np.full(n, -1, np.int64), "delta": np.zeros(n), "t": np.zeros(n)}
    for i in range(0, n, row_chunk):
        r = slice(i, min(i + row_chunk, n))
        s = S.step_scan(sign * y[r], None, MIN_SEG)
        out["has_step"][r] = s["has_step"]
        for k in ("tau", "delta", "t"):
            out[k][r] = s["t"][k]
    return out


def scan_down_before(y: np.ndarray, tau: np.ndarray, row_chunk: int = F.ROW_CHUNK) -> dict:
    """Largest-t downward step of y restricted to days < tau (per row); 0 / -1 where none fits or tau < 0."""
    return _scan(_mask_from(y, tau), 1.0, row_chunk)


def scan_up_before(y: np.ndarray, tau: np.ndarray, row_chunk: int = F.ROW_CHUNK) -> dict:
    """Largest-t upward step of y restricted to days < tau (per row)."""
    return _scan(_mask_from(y, tau), -1.0, row_chunk)


def scan_up_after(y: np.ndarray, tau: np.ndarray, row_chunk: int = F.ROW_CHUNK) -> dict:
    """Largest-t upward step of y restricted to days >= tau (per row): the recovery measured after the drop only."""
    return _scan(_mask_before(y, tau), -1.0, row_chunk)


def scan_down_after(y: np.ndarray, tau: np.ndarray, row_chunk: int = F.ROW_CHUNK) -> dict:
    """Largest-t downward step of y restricted to days >= tau (per row)."""
    return _scan(_mask_before(y, tau), 1.0, row_chunk)


def shape_scores(y: np.ndarray) -> dict:
    """All F4c scores from one peer-ratio matrix y (consumers x days, NaN missing)."""
    from src.revision import f4b_sgcc as B
    up = B.scan_up(y, MIN_SEG)
    pre = scan_down_before(y, up["tau"])
    down = F.scan_whole(y)
    rec = scan_up_after(y, np.where(pre["has_step"], pre["tau"], -1))     # recovery after the drop
    pre_up = scan_up_before(y, down["tau"])
    fall = scan_down_after(y, np.where(pre_up["has_step"], pre_up["tau"], -1))
    t_up = np.where(up["has_step"], up["t"], 0.0)
    t_dp = np.where(pre["has_step"], pre["t"], 0.0)
    t_rec = np.where(pre["has_step"] & rec["has_step"], rec["t"], 0.0)
    t_dn = np.where(down["has_step"], down["t"], 0.0)
    t_up_pre = np.where(pre_up["has_step"], pre_up["t"], 0.0)
    t_fall = np.where(pre_up["has_step"] & fall["has_step"], fall["t"], 0.0)
    n_days = y.shape[1]
    return {
        "t_up": t_up, "tau_up": up["tau"], "has_up": up["has_step"],
        "t_down_pre": t_dp, "tau_down_pre": pre["tau"], "has_down_pre": pre["has_step"],
        "t_recovery": t_rec,
        "dip": np.minimum(t_dp, t_rec),
        "t_down": t_dn, "tau_down": down["tau"],
        "t_up_pre": t_up_pre,
        "bump": np.minimum(t_up_pre, t_fall),
        # relative position of the dip's start and of the recovery in the record (NaN where absent)
        "dip_start_pos": np.where(pre["has_step"], pre["tau"] / n_days, np.nan),
        "rise_pos": np.where(up["has_step"], up["tau"] / n_days, np.nan),
    }
