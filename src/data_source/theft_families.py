"""Theft families N1-N4 outside Jokar h1-h6 (paper revision, experiment E3).

A separate registry: :data:`theft_injector.ATTACKS` is NOT extended, because it also drives the
Jokar detector's synthetic training attacks and the parametrised tests (revision plan, guardrail
G4).  Nothing here is imported by an engine module (it is listed in ``leakage.LABEL_MODULES``).

Every family acts on a thief's own 15-min profile from the onset day on, like
:func:`theft_injector.apply_attack`; ``x`` has shape (days after onset, samples per day), day 0 is
the onset day.  All four reduce the reported energy.  Sources (full citations, URLs and the exact
passages used: ``results/revision/e3/references.md``):

N1 ramp ("incremental evolving attack", Bhattacharjee and Das, IEEE TDSC, DOI
   10.1109/TDSC.2018.2889729, Sec. "Stealthier Data Falsification Strategies": the adversary
   increases the margin of false data gradually instead of at once).  Here the stolen share grows
   linearly per day from the onset, s_d = s_max * min(1, (d + 1) / R), reported = (1 - s_d) x.
   Per thief: s_max ~ U(0.2, 0.9) [our choice: 1 - Jokar's alpha range 0.1-0.8] and the ramp
   length R ~ U{28, ..., 91} days [our choice: "over weeks"; the source states the ramp in watts per
   time slot, not in days].
N2 peak clipping (FDI2 of Zheng et al., IEEE Trans. Ind. Informatics, arXiv:2411.06649, Table I:
   reported = x_t if x_t <= beta, else beta, with beta a randomly defined cut-off below max x).  Here
   beta_d = c * (the day's maximum 15-min value), per thief c ~ U(0.2, 0.8) [our choice of range:
   the 0.2-0.8 range of FDI1 and FDI5 in the same table].
N3 intermittent ("On-Off" strategy, Bhattacharjee et al., ACM TOPS, DOI 10.1145/3426739, Sec. 2.4:
   falsification alternates between ON and OFF periods over time).  Each day after the onset is an
   ON day with probability pi, per thief pi ~ U(0.30, 0.50) (the revision plan's 30-50 % of days)
   [our choice of the Bernoulli day draw]; on ON days the day is Jokar h1 (alpha redrawn per day,
   U(0.1, 0.8)); OFF days are reported truthfully.  So N3 is h1 made intermittent.
N4 night-only (the same paper's On-Off strategy restricted to "specific hours of the day").  The
   window is 22:00-06:00 [our choice, revision plan]; inside it the reported value is alpha x with
   alpha redrawn per day, U(0.1, 0.8) (Jokar h1's range); outside it the day is reported truthfully.
   So N4 is h1 restricted to the night hours.

The parameter ranges without a source are swept by drawing them per thief; the report breaks the
results down by parameter tercile (pre-registered, descriptive).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Dict, Tuple

import numpy as np
import pandas as pd

from .households import HouseholdSet
from .metering import Theft

logger = logging.getLogger(__name__)

FAMILIES = ("N1", "N2", "N3", "N4")
HOURS = 24
# N1 [our choice]
RAMP_SHARE_LO, RAMP_SHARE_HI = 0.2, 0.9
RAMP_DAYS_LO, RAMP_DAYS_HI = 28, 91
# N2 [our choice of range: FDI1 / FDI5 of Zheng et al. Table I]
CLIP_LO, CLIP_HI = 0.2, 0.8
# N3 (plan: 30-50 % of days)
ON_SHARE_LO, ON_SHARE_HI = 0.30, 0.50
# N3 / N4 day scaling: Jokar h1's alpha range (theft_injector.RANGE_LO / RANGE_HI)
ALPHA_LO, ALPHA_HI = 0.1, 0.8
# N4 [our choice, revision plan]
NIGHT_START_H, NIGHT_END_H = 22, 6


def family_class(kind: str) -> str:
    """All four families reduce the reported energy."""
    if kind not in FAMILIES:
        raise ValueError(f"unknown family {kind!r}")
    return "energy-reducing"


def _as_days(x) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    if x.ndim == 1:
        x = x[None, :]
    if x.shape[1] % HOURS:
        raise ValueError(f"samples per day ({x.shape[1]}) is not a multiple of 24")
    return x


def night_mask(samples_per_day: int) -> np.ndarray:
    """True for the samples whose hour is in [22:00, 24:00) or [00:00, 06:00)."""
    hour = np.arange(samples_per_day) // (samples_per_day // HOURS)
    return (hour >= NIGHT_START_H) | (hour < NIGHT_END_H)


def n1(x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    x = _as_days(x)
    s_max = float(rng.uniform(RAMP_SHARE_LO, RAMP_SHARE_HI))
    ramp = int(rng.integers(RAMP_DAYS_LO, RAMP_DAYS_HI, endpoint=True))
    s = s_max * np.minimum(1.0, (np.arange(len(x)) + 1.0) / ramp)
    return (1.0 - s)[:, None] * x, {"s_max": s_max, "ramp_days": ramp}


def n2(x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    x = _as_days(x)
    c = float(rng.uniform(CLIP_LO, CLIP_HI))
    beta = c * x.max(axis=1, keepdims=True)
    return np.minimum(x, beta), {"clip_fraction": c}


def n3(x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    x = _as_days(x)
    pi = float(rng.uniform(ON_SHARE_LO, ON_SHARE_HI))
    on = rng.random(len(x)) < pi
    alpha = rng.uniform(ALPHA_LO, ALPHA_HI, size=len(x))
    f = np.where(on, alpha, 1.0)
    return f[:, None] * x, {"on_share": pi, "on_days": int(on.sum()), "days": int(len(x))}


def n4(x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    x = _as_days(x)
    alpha = rng.uniform(ALPHA_LO, ALPHA_HI, size=(len(x), 1))
    night = night_mask(x.shape[1])[None, :]
    return np.where(night, alpha * x, x), {"alpha_mean": float(alpha.mean())}


FAMILY_FUNCS: Dict[str, Callable] = {"N1": n1, "N2": n2, "N3": n3, "N4": n4}


def apply_family(kind: str, x, rng: np.random.Generator) -> Tuple[np.ndarray, dict]:
    """Reported days under family ``kind``; ``x`` holds the days from the onset on (day 0 = onset)."""
    try:
        f = FAMILY_FUNCS[kind]
    except KeyError:
        raise ValueError(f"family must be one of {FAMILIES}, got {kind!r}") from None
    return f(x, rng)


@dataclass
class FamilyDraw:
    theft: Theft
    params: pd.DataFrame           # one row per thief: household, family, onset_day, drawn parameters


def assign_families(hh: HouseholdSet, p: float, rng_pick: np.random.Generator,
                    rng_attack: np.random.Generator, kinds=FAMILIES) -> FamilyDraw:
    """Copy of :func:`metering.assign_theft` with the attack kinds as an argument.

    Same rules: round(p x households) thieves among the households that are not "mostly zero",
    kind uniform over ``kinds``, onset day uniform over the simulated days, the attack persists after
    onset, the same three draws on ``rng_pick`` in the same order.  Nothing about the draw is logged.
    """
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
    return FamilyDraw(theft, pd.DataFrame(prm))
