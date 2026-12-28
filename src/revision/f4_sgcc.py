"""Revision F4: why the frozen C1 fails on the real SGCC labels (fix plan ``results/final/revision/revision_fix_plan.md``
section F4, shortcoming S12).

New logic only.  The frozen engine ``src/analytics/ntl_step.py`` is imported and never edited: every C1 score here is
``ntl_step.peer_log_ratio`` followed by ``ntl_step.step_scan`` with the frozen settings (eps 0.1 kWh, L 14 valid days,
whole record), which is what ``ntl_step.c1_scores(...)[("t", "whole")]`` computes (a unit test checks the equality).

Pieces:
- data: raw kWh (``sgcc.load_matrix``), the Zheng split (checked against the stored CNN test rows), and the training
  labels only (:func:`training_labels` never returns a test-row label);
- peers: random groups (as in E4) and groups matched by consumption level (cause c);
- scores: frozen C1 t (downward step), the largest upward step t (cause d), the level against peers (cause a), C1 on
  imputed data and C1 normalised within its missing-share stratum (cause b);
- statistics: AUC, AP, stratified AUC, consumer bootstrap with the same resamples for every score.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics import ntl_step as S

ROOT = Path(__file__).resolve().parents[2]
SGCC_CSV = ROOT / "data" / "fallback" / "SGCC_theft_detecton_data" / "data set.csv"
CNN_SCORES = ROOT / "results" / "layer3" / "sgcc_full" / "test_scores.npz"

GROUP_SIZE = 448                  # as E4: v2 mean households per DT [our choice]
MISSING_EDGES = (0.01, 0.10, 0.30, 0.60)   # missing-share strata [our choice; fixed from label-free counts]
ROW_CHUNK = 6000                  # rows per step_scan call (memory only; step_scan is row-wise)
CHUNK_GROUPS = 8                  # groups per peer_log_ratio call (memory only; peers never cross a group)


# ---------------------------------------------------------------------------------------------------------------
# Data and split
# ---------------------------------------------------------------------------------------------------------------

def load_kwh(path: Path = SGCC_CSV) -> np.ndarray:
    """Raw kWh, consumers x days (NaN missing), file row order; FLAG is not returned."""
    from src.data_source import sgcc
    return sgcc.load_matrix(path).kwh


def split(n: int, check: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """(training rows, test rows) of the Zheng split used by the CNN check and by E4."""
    from src.analytics import zheng_cnn as Z
    tr, te = Z.random_split(n)
    if check and not np.array_equal(te, np.load(CNN_SCORES)["test_rows"]):
        raise SystemExit("zheng_cnn.random_split test rows differ from results/layer3/sgcc_full/test_scores.npz")
    return tr, te


def training_labels(tr: np.ndarray, te: np.ndarray, flags_loader=None) -> np.ndarray:
    """FLAG of the training rows only, in ``tr`` order.  The full column is read and every test-row value is dropped
    before anything is returned (F4 diagnosis rule: no test-row label before the final scoring)."""
    tr, te = np.asarray(tr), np.asarray(te)
    if np.intersect1d(tr, te).size:
        raise ValueError("training and test rows overlap")
    if flags_loader is None:
        from src.analytics import evaluate as V
        flags = V.sgcc_full_flags(SGCC_CSV)
    else:
        flags = flags_loader()
    if len(flags) != len(tr) + len(te):
        raise ValueError("FLAG column length differs from the split")
    y = np.asarray(flags)[tr].astype(np.int64).copy()
    del flags
    return y


# ---------------------------------------------------------------------------------------------------------------
# Peer groups
# ---------------------------------------------------------------------------------------------------------------

def random_groups(n: int, size: int, rng: np.random.Generator) -> np.ndarray:
    """E4's rule: one permutation cut into round(n / size) near-equal groups (np.array_split)."""
    k = max(1, int(round(n / size)))
    g = np.empty(n, dtype=np.int64)
    for j, part in enumerate(np.array_split(rng.permutation(n), k)):
        g[part] = j
    return g


def consumer_level(kwh: np.ndarray) -> np.ndarray:
    """Median kWh over the consumer's present days (all-missing rows: 0)."""
    on = ~np.isnan(kwh)
    med = np.zeros(len(kwh))
    has = on.any(axis=1)
    med[has] = np.nanmedian(kwh[has].astype(float), axis=1)
    return med


def matched_groups(kwh: np.ndarray, size: int, rng: np.random.Generator) -> np.ndarray:
    """Cause (c): groups matched by consumption level.  Consumers ordered by median present-day kWh (ties broken by a
    random permutation from ``rng``), cut into round(n / size) contiguous near-equal groups."""
    n = len(kwh)
    lev = consumer_level(kwh)
    tie = rng.permutation(n)
    order = np.lexsort((tie, lev))
    k = max(1, int(round(n / size)))
    g = np.empty(n, dtype=np.int64)
    for j, part in enumerate(np.array_split(order, k)):
        g[part] = j
    return g


# ---------------------------------------------------------------------------------------------------------------
# C1 pieces (frozen engine functions)
# ---------------------------------------------------------------------------------------------------------------

def peer_ratio(kwh: np.ndarray, groups: np.ndarray, chunk_groups: int = CHUNK_GROUPS) -> np.ndarray:
    """``ntl_step.peer_log_ratio`` on every row, called on chunks of whole groups, exclude=None (no source groups)."""
    n = len(kwh)
    y = np.full(kwh.shape, np.nan)
    ids = np.unique(groups)
    for i in range(0, len(ids), chunk_groups):
        rows = np.flatnonzero(np.isin(groups, ids[i:i + chunk_groups]))
        hh = pd.DataFrame(kwh[rows].astype(float), index=rows)
        y[rows] = S.peer_log_ratio(hh, pd.Series(groups[rows], index=rows), None)
    assert y.shape[0] == n
    return y


def scan_whole(y: np.ndarray, row_chunk: int = ROW_CHUNK) -> dict:
    """``ntl_step.step_scan(y, None)`` (whole record, frozen L) in row chunks.  Returns has_step and, for the
    largest-t rule, tau, delta and t (the frozen C1 score is ``t``)."""
    n = len(y)
    out = {"has_step": np.zeros(n, bool), "tau": np.full(n, -1, np.int64), "delta": np.zeros(n), "t": np.zeros(n)}
    for i in range(0, n, row_chunk):
        r = slice(i, min(i + row_chunk, n))
        s = S.step_scan(y[r], None)
        out["has_step"][r] = s["has_step"]
        for k in ("tau", "delta", "t"):
            out[k][r] = s["t"][k]
    return out


def level_score(y: np.ndarray) -> np.ndarray:
    """Cause (a): level against peers over the whole record, -median_d y_i,d (higher = consumes less than its
    peers); a row without a valid y scores 0 (at peer level)."""
    has = (~np.isnan(y)).any(axis=1)
    s = np.zeros(len(y))
    s[has] = -np.nanmedian(y[has], axis=1)
    return s


def missing_share(kwh: np.ndarray) -> np.ndarray:
    return 1.0 - (~np.isnan(kwh)).sum(axis=1) / kwh.shape[1]


def missing_strata(ms: np.ndarray, edges=MISSING_EDGES) -> np.ndarray:
    """Stratum 0..len(edges): [0, e0], (e0, e1], ..., (e_last, 1]."""
    return np.digitize(ms, edges, right=True)


def leading_missing_days(kwh: np.ndarray) -> np.ndarray:
    on = ~np.isnan(kwh)
    return np.where(on.any(axis=1), on.argmax(axis=1), kwh.shape[1])


def impute_interior_linear(kwh: np.ndarray) -> np.ndarray:
    """Cause (b), imputation I2 [our choice]: each interior gap (between the first and last present day) filled by
    linear interpolation in time; leading and trailing gaps stay missing."""
    x = kwh.astype(float).copy()
    days = np.arange(x.shape[1])
    for i in np.flatnonzero(np.isnan(x).any(axis=1)):
        on = ~np.isnan(x[i])
        if on.sum() < 2:
            continue
        lo, hi = days[on][0], days[on][-1]
        gap = ~on & (days > lo) & (days < hi)
        if gap.any():
            x[i, gap] = np.interp(days[gap], days[on], x[i, on])
    return x


def impute_zheng_eq1(kwh: np.ndarray) -> np.ndarray:
    """Cause (b), imputation I1: Zheng et al. 2018 Eq. (1) on raw kWh (isolated gap -> mean of its two neighbours;
    every other gap -> 0), ``sgcc.zheng_eq1``."""
    from src.data_source import sgcc
    return sgcc.zheng_eq1(kwh.astype(float))


def stratum_percentile(score: np.ndarray, strata: np.ndarray) -> np.ndarray:
    """Cause (b), variant b3: the score's average-rank percentile within its missing-share stratum, in (0, 1]."""
    from scipy.stats import rankdata
    out = np.zeros(len(score))
    for s in np.unique(strata):
        r = strata == s
        out[r] = rankdata(score[r], method="average") / r.sum()
    return out


# ---------------------------------------------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------------------------------------------

def auc(score, y) -> float:
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(np.asarray(y, int), np.asarray(score, float)))


def ap(score, y) -> float:
    from sklearn.metrics import average_precision_score
    return float(average_precision_score(np.asarray(y, int), np.asarray(score, float)))


def stratified_auc(score, y, strata) -> float:
    """AUC over thief-honest pairs in the same stratum only: sum_s n1_s n0_s AUC_s / sum_s n1_s n0_s."""
    score, y, strata = np.asarray(score, float), np.asarray(y, int), np.asarray(strata)
    num = den = 0.0
    for s in np.unique(strata):
        r = strata == s
        n1 = int(y[r].sum())
        n0 = int(r.sum()) - n1
        if n1 == 0 or n0 == 0:
            continue
        num += n1 * n0 * auc(score[r], y[r])
        den += n1 * n0
    return float(num / den) if den else float("nan")


def subset_auc(score, y, mask) -> float:
    mask = np.asarray(mask, bool)
    y = np.asarray(y, int)
    if mask.sum() == 0 or y[mask].min() == y[mask].max():
        return float("nan")
    return auc(np.asarray(score)[mask], y[mask])


def ci95(v) -> list:
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]


def ci(v, level: float) -> list:
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    a = (1.0 - level) / 2.0 * 100.0
    return [float(np.percentile(v, a)), float(np.percentile(v, 100.0 - a))]


def bootstrap(stats: dict, n_rows: int, y: np.ndarray, rng: np.random.Generator, n_boot: int) -> dict:
    """Same consumer resamples for every statistic.  ``stats``: {name: f(idx) -> float}, each evaluated on the
    resampled row indices ``idx`` (into the arrays the closures hold).  Resamples with one class only are skipped.
    Returns {name: list of values}."""
    vals = {k: [] for k in stats}
    for _ in range(n_boot):
        idx = rng.integers(0, n_rows, n_rows)
        if y[idx].min() == y[idx].max():
            continue
        for k, f in stats.items():
            vals[k].append(f(idx))
    return {k: np.asarray(v, float) for k, v in vals.items()}


def decile_hist(pos: np.ndarray) -> list:
    """Counts of relative positions in [0, 1) by tenth."""
    return np.bincount(np.clip((np.asarray(pos) * 10).astype(int), 0, 9), minlength=10).tolist()


# ---------------------------------------------------------------------------------------------------------------
# Decision rules (pre-registered in results/revision/f4/design.md section 3; evaluated on the training split only)
# ---------------------------------------------------------------------------------------------------------------

def decide(ci_: dict) -> dict:
    """Apply the pre-registered rules to the training-split 95 % intervals.  ``ci_`` keys (each [lo, hi]):
    auc_c1_step_rows, auc_level, auc_missing_share, diff_strat_minus_c1, diff_imp1_minus_c1, diff_imp2_minus_c1,
    diff_matched_minus_c1, auc_up_t.  Returns per-cause booleans and the variants to score."""
    a_i = ci_["auc_c1_step_rows"][0] <= 0.5          # thieves' downward steps are not shown stronger
    a_iii = ci_["auc_level"][0] > 0.5                # thieves sit lower than their peers over the record
    b1 = ci_["auc_missing_share"][0] > 0.5 or ci_["auc_missing_share"][1] < 0.5
    b2 = ci_["diff_strat_minus_c1"][0] > 0.0
    b3a = ci_["diff_imp1_minus_c1"][0] > 0.0
    b3b = ci_["diff_imp2_minus_c1"][0] > 0.0
    c = ci_["diff_matched_minus_c1"][0] > 0.0
    d = ci_["auc_up_t"][0] > 0.5
    out = {"a": {"a_i_no_stronger_downward_step": bool(a_i), "a_iii_lower_level": bool(a_iii),
                 "supported": bool(a_i and a_iii)},
           "b": {"b1_label_related_missingness": bool(b1), "b2_stratified_gain": bool(b2),
                 "b3a_imputed_zheng_eq1_gain": bool(b3a), "b3b_imputed_linear_gain": bool(b3b),
                 "supported": bool(b1 and (b2 or b3a or b3b))},
           "c": {"matched_peer_gain": bool(c), "supported": bool(c)},
           "d": {"upward_step_signal": bool(d), "supported": bool(d)}}
    out["any_supported"] = any(out[k]["supported"] for k in "abcd")
    return out
