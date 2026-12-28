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
