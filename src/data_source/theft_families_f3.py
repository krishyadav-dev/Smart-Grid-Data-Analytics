"""Theft families of injection 5 (paper revision F3, the sealed test of the F3 detectors).

A separate registry, like :mod:`theft_families` (E3): :data:`theft_injector.ATTACKS` and E3's N1-N4 registry are
not changed.  Nothing here is imported by an engine module (listed in ``leakage.LABEL_MODULES``).

Injection 5 holds six families, kind uniform per thief:

- **N1-N4 re-drawn**: E3's forms and ranges unchanged (:mod:`theft_families`), parameters drawn afresh on the new
  injection-5 streams (an in-family check of the F3 design, which used injection 4's draw).
- **N5 offset** (FDI3 of Zheng et al., IEEE Trans. Ind. Informatics 15(3), 2019, arXiv:2411.06649, Table I, PDF
  p. 3: reported x~_t = max{x_t - gamma, 0}, "gamma is a randomly defined cut-off point, and gamma < max x").  Here
  gamma is one constant per thief (kW, the unit of the 15-min profile): gamma = g x the thief's mean true 15-min value over the attacked
  days, per thief g ~ U(0.2, 0.8) [our choice of range: the 0.2-0.8 range of FDI1 and FDI5 in the same table, as E3
  did for N2].  gamma < max x holds because g < 1.  Not among h1-h6 or N1-N4: no Jokar attack or E3 family
  subtracts a constant (h1 / N3 / N4 scale, h2 zeroes a window, h3 scales per hour, h4 / h5 replace the day by its
  mean, h6 reverses it, N1 ramps a scaling, N2 caps at a level).
- **N6 peak-to-off-peak shift** (Attack Class 3A of Krishna et al., F-DETA, IEEE/IFIP DSN 2016, Sec. VI-A-2, PDF
  p. 5: the attacker under-reports in a high-price period t2 and over-reports by the same amount in a low-price
  period t1, so the reported total equals the true total; possible under time-of-use pricing, Table I).  Here a share
  s of each day's energy in the peak window 18:00-22:00 is removed there and added, spread evenly over the samples,
  to the off-peak window 22:00-06:00 of the same day; per thief s ~ U(0.2, 0.9) [our choice; both windows are our
  choice: the source names no hours].  Energy is unchanged (a load-shifting family, like h5 / h6).  Not among h1-h6
  or N1-N4: h5 flattens the whole day, h6 reverses it; neither moves energy between two fixed windows; N1-N4 reduce
  energy.

Sources (full citations, URLs and the exact passages used): ``results/revision/f3/references.md``.
"""

from __future__ import annotations

from typing import Callable, Dict, Tuple

import numpy as np
import pandas as pd

from . import theft_families as F4
from .households import HouseholdSet
from .metering import Theft

FAMILIES = ("N1", "N2", "N3", "N4", "N5", "N6")
NEW_FAMILIES = ("N5", "N6")
LOAD_SHIFTING = ("N6",)
HOURS = 24
# N5 [our choice of range: FDI1 / FDI5 of Zheng et al. Table I]
OFFSET_LO, OFFSET_HI = 0.2, 0.8
# N6 [our choice]
PEAK_START_H, PEAK_END_H = 18, 22
OFFPEAK_START_H, OFFPEAK_END_H = 22, 6
SHIFT_LO, SHIFT_HI = 0.2, 0.9


def family_class(kind: str) -> str:
    if kind not in FAMILIES:
        raise ValueError(f"unknown family {kind!r}")
    return "load-shifting" if kind in LOAD_SHIFTING else "energy-reducing"


def _hour(samples_per_day: int) -> np.ndarray:
    return np.arange(samples_per_day) // (samples_per_day // HOURS)


def peak_mask(samples_per_day: int) -> np.ndarray:
    h = _hour(samples_per_day)
    return (h >= PEAK_START_H) & (h < PEAK_END_H)


def offpeak_mask(samples_per_day: int) -> np.ndarray:
    h = _hour(samples_per_day)
    return (h >= OFFPEAK_START_H) | (h < OFFPEAK_END_H)


def n5(x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    x = F4._as_days(x)
    g = float(rng.uniform(OFFSET_LO, OFFSET_HI))
    gamma = g * float(x.mean())
    return np.maximum(x - gamma, 0.0), {"offset_fraction": g, "gamma_kw": gamma}


def n6(x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    x = F4._as_days(x)
    s = float(rng.uniform(SHIFT_LO, SHIFT_HI))
    pk, op = peak_mask(x.shape[1]), offpeak_mask(x.shape[1])
    moved = s * x[:, pk].sum(axis=1, keepdims=True)
    r = x.copy()
    r[:, pk] = (1.0 - s) * x[:, pk]
    r[:, op] = x[:, op] + moved / op.sum()
    return r, {"shift_share": s}


FAMILY_FUNCS: Dict[str, Callable] = {**F4.FAMILY_FUNCS, "N5": n5, "N6": n6}


def apply_family(kind: str, x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    try:
        f = FAMILY_FUNCS[kind]
    except KeyError:
        raise ValueError(f"family must be one of {FAMILIES}, got {kind!r}") from None
    return f(x, rng)


def assign_families(hh: HouseholdSet, p: float, rng_pick: np.random.Generator,
                    rng_attack: np.random.Generator, kinds=FAMILIES) -> F4.FamilyDraw:
    """Copy of :func:`theft_families.assign_families` (itself a copy of :func:`metering.assign_theft`) with this
    registry's families: the same rules and the same draws on ``rng_pick`` in the same order."""
    n = len(hh.hh_id)
    n_days = len(hh.days)
    n_thief = int(round(p * n))
    candidates = np.flatnonzero(~np.asarray(hh.mostly_zero, bool))
    if n_thief > len(candidates):
        raise ValueError(f"{n_thief} thieves needed, {len(candidates)} households not mostly-zero")
    rows = np.sort(rng_pick.choice(candidates, size=n_thief, replace=False))
    kinds_drawn = rng_pick.choice(np.array(kinds), size=n_thief)
    onset = rng_pick.integers(0, n_days, size=n_thief)
    thief = np.zeros(n, bool)
    thief[rows] = True
    attack = np.full(n, "", dtype=object)
    attack[rows] = kinds_drawn
    onset_all = np.full(n, -1)
    onset_all[rows] = onset
    rep = np.empty((n_thief, n_days, hh.steps_per_day), np.float32)
    whr = np.empty((n_thief, n_days))
    step_h = 24.0 / hh.steps_per_day
    prm = []
    for j, (i, kind, a) in enumerate(zip(rows, kinds_drawn, onset)):
        x = (hh.true_kwh[i].astype(float) / 24.0)[:, None] * hh.profiles[hh.profile_id[i]]
        r = x.copy()
        r[a:], info = apply_family(kind, x[a:], rng_attack)
        whr[j] = r.astype(np.float32).astype(float).sum(axis=1) * step_h
        r[hh.offline[i]] = np.nan
        rep[j] = r
        prm.append({"household": hh.hh_id[i], "family": str(kind), "onset_day": int(a), **info})
    theft = Theft(thief, attack.astype(str), onset_all, rows, rep, p, whr)
    return F4.FamilyDraw(theft, pd.DataFrame(prm))
