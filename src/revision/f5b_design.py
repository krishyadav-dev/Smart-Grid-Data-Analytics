"""Paper revision F5b (round 2 of F5, reviewer comment 2): pure helpers for the cause analysis and the
weather-year decision rule.  No file I/O, no thermal run; unit-tested in tests/revision/test_f5b.py.

Background (round 1, results/revision/f5/report.md): with the frozen thermal model (IEC 60076-7 cl. 8.2.3
difference equations, src/analytics/thermal.py) the ambient enters additively: the oil temperature is a
first-order filter of (ambient + ultimate oil rise) with unit gain and the winding rises do not depend on
the ambient.  Hence, for a fixed load, theta_h(t) = A(t) + R(t) where R is the load-only rise (the run
with ambient 0) and A the filtered ambient.  Two consequences used here:

* a constant shift d of the ambient shifts theta_h by exactly d (``events_at_shift``);
* with a constant ambient C, a DT-day is an event iff R_max > 98 - C, and since the filtered ambient never
  exceeds the largest ambient seen so far, ``ceiling_counts`` bounds the events any weather year whose
  ambient never exceeds C can produce with this load.
"""

from __future__ import annotations

import hashlib
import math

import numpy as np


def stream_seed(name: str) -> int:
    """64-bit seed of a named random stream (sha256 of the name), as round 1."""
    return int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big")


def poisson_sf(k: int, mu: float) -> float:
    """P(X >= k) for X ~ Poisson(mu)."""
    if k <= 0:
        return 1.0
    if mu <= 0:
        return 0.0
    term, cdf = math.exp(-mu), 0.0
    for i in range(k):
        cdf += term
        term *= mu / (i + 1)
    return max(0.0, 1.0 - cdf)


def events_at_shift(theta_h_max: np.ndarray, shift: float, thr: float = 98.0) -> np.ndarray:
    """Event indicator of each DT-day when the ambient is shifted by ``shift`` K on every step
    (exact for the frozen model: theta_h shifts by the same amount)."""
    return np.asarray(theta_h_max, float) + shift > thr


def ceiling_counts(rise_max: np.ndarray, ambients_c, thr: float = 98.0) -> dict:
    """For a load-only rise maximum R_max [day, DT] (ambient 0): the DT-days and distinct days that would
    be events with a constant ambient C, i.e. R_max > thr - C.  An upper bound for any weather year whose
    ambient never exceeds C (unit-gain first-order filter, linear model)."""
    r = np.asarray(rise_max, float)
    out = {}
    for c in ambients_c:
        ev = r > thr - c
        out[f"{c:g}"] = {"dt_days": int(ev.sum()), "distinct_days": int(ev.any(axis=1).sum()),
                         "distinct_dts": int(ev.any(axis=0).sum())}
    return out


def year_counts_at_shift(first_cross: dict, shift_key: str, cut: float = 15.0) -> tuple[int, int]:
    """(events, events starting >= cut min) from first-crossing arrays {shift_key: [day, DT]}."""
    fc = np.asarray(first_cross[shift_key], float)
    ev = ~np.isnan(fc)
    return int(ev.sum()), int((ev & (fc >= cut)).sum())


def years_rule(per_year: list[tuple[int, int]], gate: int, prob: float, n_draws: int, seed: int,
               n_max: int) -> dict:
    """Smallest number of new weather years N such that, under BOTH models below, the pooled count of the
    N new years reaches ``gate`` for the events AND for the events starting >= 15 min with probability
    >= ``prob``:

    * year bootstrap: each new year's (events, events >= 15 min) is a draw with replacement from the
      development years' pairs ``per_year``;
    * Poisson: the pooled count of events starting >= 15 min is Poisson(N * mean), mean over ``per_year``
      (the lower of the two development means, i.e. the stricter count).

    Returns the table for N = 1..n_max and the chosen N (None if none reaches ``prob``)."""
    pairs = np.asarray(per_year, float)
    if pairs.ndim != 2 or pairs.shape[1] != 2 or len(pairs) == 0:
        raise ValueError("per_year must be a non-empty list of (events, events_after_cut) pairs")
    rng = np.random.default_rng(seed)
    mu = float(pairs[:, 1].mean())
    table, chosen = [], None
    for n in range(1, n_max + 1):
        idx = rng.integers(0, len(pairs), size=(n_draws, n))
        tot = pairs[idx].sum(axis=1)                       # [draw, 2]
        p_boot = float(((tot[:, 0] >= gate) & (tot[:, 1] >= gate)).mean())
        p_pois = poisson_sf(gate, n * mu)
        ok = p_boot >= prob and p_pois >= prob
        table.append({"n_years": n, "p_bootstrap": p_boot, "p_poisson": p_pois, "expected_after_cut": n * mu,
                      "meets_rule": bool(ok)})
        if ok and chosen is None:
            chosen = n
    return {"gate": gate, "prob": prob, "n_draws": n_draws, "mean_after_cut_per_year": mu, "table": table,
            "chosen_n_years": chosen}


def distinct_units(first_cross_by_year: dict, names: list[str], origin_dates: list[str]) -> dict:
    """Pooled events grouped by (calendar day, DT): the number of distinct units, the number of distinct
    calendar days, and the multiplicity of each unit across weather years."""
    units: dict[str, int] = {}
    for _, fc in first_cross_by_year.items():
        ev = ~np.isnan(np.asarray(fc, float))
        for d, j in zip(*np.nonzero(ev)):
            key = f"{origin_dates[d]}|{names[j]}"
            units[key] = units.get(key, 0) + 1
    days = {k.split("|")[0] for k in units}
    return {"distinct_day_dt_units": len(units), "distinct_calendar_days": len(days),
            "events": int(sum(units.values())), "multiplicity": dict(sorted(units.items(), key=lambda kv: -kv[1]))}


def spearman(x, y) -> float:
    """Spearman rank correlation (average ranks for ties); NaN if a variable is constant."""
    def rank(a):
        a = np.asarray(a, float)
        order = a.argsort(kind="mergesort")
        r = np.empty(len(a))
        r[order] = np.arange(len(a), dtype=float)
        for v in np.unique(a):
            m = a == v
            r[m] = r[m].mean()
        return r
    rx, ry = rank(x), rank(y)
    if rx.std() == 0 or ry.std() == 0:
        return float("nan")
    return float(np.corrcoef(rx, ry)[0, 1])


def _rank(a) -> np.ndarray:
    a = np.asarray(a, float)
    order = a.argsort(kind="mergesort")
    r = np.empty(len(a))
    r[order] = np.arange(len(a), dtype=float)
    for v in np.unique(a):
        m = a == v
        r[m] = r[m].mean()
    return r


def spearman_perm_p(x, y) -> float:
    """Exact two-sided permutation p-value of the Spearman correlation (all n! orderings of y; n <= 9),
    ties kept as average ranks.  NaN if a variable is constant."""
    import itertools
    rx, ry = _rank(x), _rank(y)
    n = len(rx)
    if n > 9:
        raise ValueError("exact permutation limited to n <= 9")
    if rx.std() == 0 or ry.std() == 0:
        return float("nan")
    cx, cy = rx - rx.mean(), ry - ry.mean()
    obs = abs(float(cx @ cy))
    perms = np.array(list(itertools.permutations(range(n))), dtype=np.int64)
    stats = np.abs(cy[perms] @ cx)
    return float((stats >= obs - 1e-12).mean())
