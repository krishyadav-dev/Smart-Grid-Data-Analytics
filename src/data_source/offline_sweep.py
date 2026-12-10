"""
Offline sweep (V-b) for the theft engine on dataset v2 (Stage 5 run sheet §0 V-b and §5.2).

Layer 1 code: it rebuilds the v2 population (:func:`simulation_v2.build_population_v2`,
checked against the generated year by hash) and writes, per sweep rate, the household
meters' daily table with **synthetic offline episodes** in place of the SGCC missingness
masks, plus the matching evaluation-only labels.  The engine reads only the metered-format
``household_daily.parquet`` (household, date, metered_kwh), as for the normal data.

Episode model (run sheet §5.2) [our choice], parameters fixed in ``config/dataset_v2.yaml``
(``offline_sweep``) before any run:

- per household and day, while the meter is online, an episode starts with probability
  ``p``; its length is geometric on {1, 2, ...} with mean 3 days; days of an episode are
  offline; an episode running past 31 December is cut there;
- ``p = r / (3 (1 - r))`` so that the stationary offline share is ``r`` (mean online run
  1 / p, mean offline run 3: share 3p / (1 + 3p) = r);
- the synthetic mask **replaces** the SGCC mask of the primary run [our choice];
- one stream ``meters.offline_sweep`` (re-created for each rate: the same uniform and
  geometric draws at every rate) [our choice].

Offline days are a metering artefact (Checkpoint V): the true household load, the power flow
and the DT and feeder-head meters do not change, so the sweep re-runs the balances only.

Daily reported kWh: honest households true kWh; thieves the attacked daily kWh before
blanking (``would_have_reported``, :func:`metering.would_have_reported_daily_kwh`); NaN on
offline days.  With the SGCC mask this reproduces the cached ``household_daily.parquet``
exactly (checked, :func:`build`).
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from . import metering as M

V2_CACHE = config.PROJECT_ROOT / "results" / "year_2024_v2"
OUT_DIR = config.PROJECT_ROOT / "results" / "layer3_v2" / "ntl" / "offline_sweep"
STREAM = "meters.offline_sweep"
MEAN_EPISODE_DAYS = 3.0


def start_probability(rate: float, mean_days: float = MEAN_EPISODE_DAYS) -> float:
    """p with stationary offline share ``rate`` (mean online run 1 / p, mean offline run ``mean_days``)."""
    if not 0 < rate < 1:
        raise ValueError(rate)
    return rate / (mean_days * (1.0 - rate))


def rate_tag(rate: float) -> str:
    return f"rate_{rate * 100:g}pct".replace(".", "p")


def episode_mask(n_hh: int, n_days: int, p: float, rng: np.random.Generator,
                 mean_days: float = MEAN_EPISODE_DAYS) -> np.ndarray:
    """Offline mask (n_hh, n_days): episode starts with probability ``p`` on online days,
    geometric lengths (mean ``mean_days``).  Every draw is made up front (fixed sizes), so
    the mask depends only on the stream and ``p``."""
    u = rng.random((n_hh, n_days))
    length = rng.geometric(1.0 / mean_days, size=(n_hh, n_days))
    out = np.zeros((n_hh, n_days), bool)
    left = np.zeros(n_hh, np.int64)
    for d in range(n_days):
        start = (left == 0) & (u[:, d] < p)
        left = np.where(start, length[:, d], left)
        out[:, d] = left > 0
        left = np.maximum(left - 1, 0)
    return out


def daily_table(hh, theft: M.Theft, gains: np.ndarray, offline: np.ndarray) -> pd.DataFrame:
    """As :func:`metering.daily_table` with the offline mask ``offline``."""
    whr = M.would_have_reported_daily_kwh(hh, theft)
    rep = np.where(offline, np.nan, whr)
    n, d = rep.shape
    return pd.DataFrame({
        "household": np.repeat(hh.hh_id, d),
        "date": np.tile(hh.days.values, n),
        "true_kwh": hh.true_kwh.astype(np.float32).ravel(),
        "reported_kwh": rep.astype(np.float32).ravel(),
        "metered_kwh": (rep * gains[:, None]).astype(np.float32).ravel(),
        "attack_active": (theft.thief[:, None] & (np.arange(d)[None, :] >= theft.onset_day[:, None])).ravel(),
    })


def build(rates, out: Path = OUT_DIR, cache: Path = V2_CACHE, pop=None) -> dict:
    """Write ``out/<rate_tag>/`` (household_daily, household_daily_labels, households) per rate."""
    from . import simulation_v2 as S2
    out, cache = Path(out), Path(cache)
    out.mkdir(parents=True, exist_ok=True)
    pop = S2.build_population_v2() if pop is None else pop
    rec = {"population_reproduction": S2.check_reproduction(pop, cache)}
    hh, theft, gains = pop.hh, pop.theft, pop.gain_household
    # the construction with the SGCC mask must reproduce the generated year's daily table exactly
    again = daily_table(hh, theft, gains, hh.offline)
    pd.testing.assert_frame_equal(again, pd.read_parquet(cache / "household_daily.parquet"), check_exact=True)
    rec["sgcc_mask_reproduces_household_daily_exactly"] = True
    rec["sgcc_mask_offline_share"] = float(hh.offline.mean())
    del again
    n, d = hh.offline.shape
    # label columns only (theft truth reads household, dt, thief, attack, onset); offline_days per rate
    gt = M.ground_truth(hh, theft, gains)[["household", "sgcc_consumer", "dt", "bus", "lv_phase", "thief", "attack",
                                           "attack_class", "onset"]]
    rec["rates"] = {}
    for r in rates:
        p = start_probability(r)
        mask = episode_mask(n, d, p, config.rng(STREAM))
        hh_r = dataclasses.replace(hh, offline=mask)
        dr = out / rate_tag(r)
        dr.mkdir(parents=True, exist_ok=True)
        daily_table(hh_r, theft, gains, mask).to_parquet(dr / "household_daily.parquet", index=False)
        M.daily_labels(hh_r, theft).to_parquet(dr / "household_daily_labels.parquet", index=False)
        gt.assign(offline_days=mask.sum(axis=1)).to_parquet(dr / "households.parquet", index=False)
        runs = np.diff(np.concatenate([np.zeros((n, 1), int), mask.astype(int), np.zeros((n, 1), int)], axis=1), axis=1)
        starts = int((runs == 1).sum())
        rec["rates"][rate_tag(r)] = {"rate": r, "start_probability": p, "offline_share": float(mask.mean()),
                                     "episodes": starts, "mean_episode_days": float(mask.sum() / max(starts, 1)),
                                     "households_with_offline_days": int(mask.any(axis=1).sum()),
                                     "dir": str(dr.relative_to(config.PROJECT_ROOT)).replace("\\", "/")}
    (out / "inputs.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec
