"""F2 (paper revision): scenario generators, named streams and the frozen design of the balance-gap fix.

Shortcomings S13 and S15 (``results/final/revision/revision_fix_plan.md`` F2).  Pure functions only; the
runs are in ``scripts/revision_f2_dev.py`` (development draws) and ``scripts/revision_f2_score.py`` (sealed
draws, scored once).  The layer itself is ``src/revision/balance_gaps.py``.

Streams: ``src.data_source.config.rng(name)`` with
``revision.f2.<phase>/<scenario>/L<level index>/s<seed index>``, phase ``dev`` (design) or ``sealed``
(drawn only after the pre-registration commit).  No F2 stream name was used before.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PHASES = ("dev", "sealed")
N_SEEDS = {"dev": 3, "sealed": 10}


def stream(phase: str, scenario: str, level_index: int, seed_index: int) -> np.random.Generator:
    from src.data_source import config
    if phase not in PHASES:
        raise ValueError(phase)
    return config.rng(f"revision.f2.{phase}/{scenario}/L{int(level_index)}/s{int(seed_index)}")


# --------------------------------------------------------------------------------------------------
# Generators: DT-day masks (days x DTs, True = missing)
# --------------------------------------------------------------------------------------------------

def _empty(days, dts) -> pd.DataFrame:
    return pd.DataFrame(False, index=pd.DatetimeIndex(days), columns=list(dts))


def common_days(days, dts, share_pct: float, rng) -> pd.DataFrame:
    """round(share x days) whole days drawn without replacement; every DT missing on them (head-end /
    system outage)."""
    m = _empty(days, dts)
    k = int(round(share_pct / 100.0 * len(m)))
    m.iloc[np.sort(rng.choice(len(m), size=k, replace=False)), :] = True
    return m


def group_days(days, dts, k_dts: int, share_pct: float, rng) -> pd.DataFrame:
    """A random group of ``k_dts`` DTs missing together on round(share x days) days."""
    m = _empty(days, dts)
    grp = rng.choice(len(m.columns), size=int(k_dts), replace=False)
    k = int(round(share_pct / 100.0 * len(m)))
    rows = np.sort(rng.choice(len(m), size=k, replace=False))
    m.iloc[rows, np.sort(grp)] = True
    return m


def _block_column(n_days: int, length: int, target: int, rng, allowed: np.ndarray | None = None) -> np.ndarray:
    """Blocks of ``length`` consecutive days with uniform starts (inside ``allowed`` days, a block may not
    leave them) until at least ``target`` days are missing; the last block is cut to hit ``target``."""
    out = np.zeros(n_days, bool)
    if allowed is None:
        allowed = np.ones(n_days, bool)
    ok_start = np.array([allowed[s:s + length].all() and s + length <= n_days for s in range(n_days)])
    starts = np.flatnonzero(ok_start)
    if len(starts) == 0 or target <= 0:
        return out
    target = min(target, int(allowed.sum()))
    guard = 0
    while out.sum() < target and guard < 100_000:
        s = int(rng.choice(starts))
        need = target - int(out.sum())
        blk = np.flatnonzero(~out[s:s + length])[:need] + s
        out[blk] = True
        guard += 1
    return out


def blocks(days, dts, length: int, share_pct: float, rng, common: bool) -> pd.DataFrame:
    """Outage blocks of ``length`` days covering round(share x days) days per DT; ``common``: one block
    pattern for every DT (same days), else drawn per DT independently."""
    m = _empty(days, dts)
    n = len(m)
    target = int(round(share_pct / 100.0 * n))
    if common:
        col = _block_column(n, int(length), target, rng)
        m.iloc[col, :] = True
    else:
        for j in range(len(m.columns)):
            m.iloc[_block_column(n, int(length), target, rng), j] = True
    return m


def peak_month_blocks(days, dts, peak_months, frac_pct: float, rng, length: int = 7) -> pd.DataFrame:
    """Common 7-day blocks inside the peak months until ``frac`` of the peak-month days are missing (every
    DT on the same days).  Blocks do not leave the peak months; at 100 % all peak-month days are missing."""
    m = _empty(days, dts)
    allowed = np.isin(pd.DatetimeIndex(m.index).month, list(peak_months))
    target = int(round(frac_pct / 100.0 * allowed.sum()))
    if target >= allowed.sum():
        col = allowed.copy()
    else:
        # blocks must lie inside one contiguous run of allowed days
        col = _block_column(len(m), int(length), target, rng, allowed=allowed)
    m.iloc[col, :] = True
    return m


def intraday(dt15: pd.DataFrame, share_pct: float, max_hours: int, rng) -> pd.DataFrame:
    """Head-end outages of U{1..max_hours} hours (uniform start in the day, cut at midnight) on
    round(share x days) days, every DT: the 15-min DT energies of those intervals become NaN.  Returns the
    perturbed DT energies (the DT-days stay partial; the layer's completeness rule must drop them)."""
    idx = pd.DatetimeIndex(dt15.index)
    days = idx.normalize().unique()
    k = int(round(share_pct / 100.0 * len(days)))
    pick = np.sort(rng.choice(len(days), size=k, replace=False))
    x = dt15.to_numpy(float).copy()
    day_pos = {d: np.flatnonzero(idx.normalize() == d) for d in days[pick]}
    for d in days[pick]:
        pos = day_pos[d]
        hrs = int(rng.integers(1, max_hours + 1))
        start = int(rng.integers(0, len(pos)))
        x[pos[start:start + 4 * hrs], :] = np.nan
    return pd.DataFrame(x, index=dt15.index, columns=dt15.columns)


# --------------------------------------------------------------------------------------------------
# Household gaps
# --------------------------------------------------------------------------------------------------

def household_episodes(hh: pd.DataFrame, share_pct: float, rng) -> pd.DataFrame:
    """Extra household offline episodes on top of the v2 mask, with the frozen V-b episode model
    (``src.data_source.offline_sweep.episode_mask``: start probability p = r / (3 (1 - r)), geometric
    length mean 3 days)."""
    from src.data_source import offline_sweep as OS
    r = share_pct / 100.0
    extra = OS.episode_mask(hh.shape[0], hh.shape[1], OS.start_probability(r), rng)
    return hh.mask(extra)


def dcu_days(hh: pd.DataFrame, consumer_dt: pd.Series, dts, share_pct: float, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Data-concentrator outages: round(share x DT-days) DT-days drawn uniformly; every household of that DT
    is offline that day.  Returns (perturbed hh, days x DT mask of the DCU DT-days)."""
    days = pd.DatetimeIndex(hh.columns)
    n = len(days) * len(dts)
    k = int(round(share_pct / 100.0 * n))
    flat = np.zeros(n, bool)
    flat[rng.choice(n, size=k, replace=False)] = True
    dcu = pd.DataFrame(flat.reshape(len(days), len(dts)), index=days, columns=list(dts))
    dt_of = consumer_dt.reindex(hh.index).to_numpy()
    x = hh.to_numpy(float).copy()
    for j, dt in enumerate(dts):
        rows = np.flatnonzero(dt_of == dt)
        cols = np.flatnonzero(dcu[dt].to_numpy())
        if len(rows) and len(cols):
            x[np.ix_(rows, cols)] = np.nan
    return pd.DataFrame(x, index=hh.index, columns=hh.columns), dcu


def uniform_dt_days(days, dts, share_pct: float, rng) -> pd.DataFrame:
    """E5's independent model (uniform DT-days without replacement), used as the DT-gap part of the
    household scenarios."""
    days = pd.DatetimeIndex(days)
    n = len(days) * len(dts)
    k = int(round(share_pct / 100.0 * n))
    flat = np.zeros(n, bool)
    flat[rng.choice(n, size=k, replace=False)] = True
    return pd.DataFrame(flat.reshape(len(days), len(dts)), index=days, columns=list(dts))


# --------------------------------------------------------------------------------------------------
# Drift (15-min factors on the DT energies)
# --------------------------------------------------------------------------------------------------

def _w(index) -> np.ndarray:
    idx = pd.DatetimeIndex(index)
    return ((idx - idx[0]) / (idx[-1] - idx[0])).to_numpy(float)


def ct_batch_linear(index, dts, k_dts: int, half_width_pct: float, rng) -> tuple[pd.DataFrame, dict]:
    """A batch of ``k_dts`` DTs (random) shares one relative drift delta ~ U(-D, D): factor 1 + delta w(t),
    w linear 0 (1 Jan 00:00) -> 1 (31 Dec 23:45); the other DTs are unchanged (factor 1)."""
    grp = [list(dts)[i] for i in np.sort(rng.choice(len(dts), size=int(k_dts), replace=False))]
    delta = float(rng.uniform(-half_width_pct, half_width_pct)) / 100.0
    w = _w(index)
    fac = pd.DataFrame(1.0, index=pd.DatetimeIndex(index), columns=list(dts))
    for d in grp:
        fac[d] = 1.0 + delta * w
    return fac, {"group": grp, "delta": delta}


def ct_step(index, dts, k_dts: int, half_width_pct: float, rng) -> tuple[pd.DataFrame, dict]:
    """A batch of ``k_dts`` DTs shares one gain step delta ~ U(-D, D) from a uniform random day (e.g. a
    burden or wiring change); factor 1 before, 1 + delta after."""
    grp = [list(dts)[i] for i in np.sort(rng.choice(len(dts), size=int(k_dts), replace=False))]
    delta = float(rng.uniform(-half_width_pct, half_width_pct)) / 100.0
    idx = pd.DatetimeIndex(index)
    days = idx.normalize().unique()
    step_day = days[int(rng.integers(0, len(days)))]
    fac = pd.DataFrame(1.0, index=idx, columns=list(dts))
    after = (idx >= step_day).astype(float)
    for d in grp:
        fac[d] = 1.0 + delta * after
    return fac, {"group": grp, "delta": delta, "step_day": str(step_day.date())}


def common_linear(index, dts, delta_pct: float) -> pd.DataFrame:
    """Deterministic: every DT drifts by the same delta (factor 1 + delta w(t))."""
    w = _w(index)
    return pd.DataFrame({d: 1.0 + delta_pct / 100.0 * w for d in dts}, index=pd.DatetimeIndex(index))


def energy_weighted_drift(fac: pd.DataFrame, dt15: pd.DataFrame) -> float:
    """sum_DT sum_t (fac - 1) E / sum E: the drift energy as a share of the DT energy (true value the drift
    check should see, for the flag criterion)."""
    e = dt15[fac.columns].to_numpy(float)
    return float(((fac.to_numpy(float) - 1.0) * e).sum() / e.sum())


# --------------------------------------------------------------------------------------------------
# Scenario table (levels and units); every scenario is new (E5 tested only independent gaps and drift)
# --------------------------------------------------------------------------------------------------

DT_GAP_SHARE_PCT = 5.0          # DT-day share of the household scenarios' DT-gap part and of the block scenarios

SCENARIOS = {
    # correlated DT outages
    "common_days": {"group": "A correlated DT outages", "levels": [0.5, 2.0, 5.0, 10.0],
                    "unit": "% of days; every DT missing on the same days (head-end / system outage)"},
    "group_days": {"group": "A correlated DT outages", "levels": [3, 6, 9],
                   "unit": "DTs in one random group, missing together on 5 % of days"},
    "blocks_independent": {"group": "A correlated DT outages", "levels": [3, 7, 14],
                           "unit": "block length (days); blocks per DT drawn independently, 5 % of each DT's days"},
    "blocks_common": {"group": "A correlated DT outages", "levels": [3, 7, 14],
                      "unit": "block length (days); one block pattern for every DT, 5 % of days"},
    "peak_months": {"group": "A correlated DT outages", "levels": [10.0, 25.0, 50.0, 75.0, 100.0],
                    "unit": "% of the peak-month days missing in common 7-day blocks (every DT)"},
    "long_blocks": {"group": "A correlated DT outages (G11 stress of the gap rules)", "levels": [30, 60, 90],
                    "unit": "one common block of this many days (every DT)"},
    "intraday": {"group": "A correlated DT outages", "levels": [6, 12],
                 "unit": "head-end outages of U{1..H} hours on 5 % of days, every DT (partial DT-days)"},
    # correlated drift
    "ct_batch": {"group": "B correlated gain drift", "levels": [[4, 0.25], [4, 0.5], [4, 1.0],
                                                                [13, 0.25], [13, 0.5], [13, 1.0]],
                 "unit": "[DTs in the batch, D %]: one linear drift delta ~ U(-D, D) shared by the batch"},
    "ct_step": {"group": "B correlated gain drift", "levels": [[13, 0.5], [13, 1.0]],
                "unit": "[DTs, D %]: one gain step delta ~ U(-D, D) on a random day, shared by the batch"},
    # household gaps combined with DT gaps
    "hh_episodes": {"group": "C household gaps with DT gaps", "levels": [5.0, 10.0, 20.0],
                    "unit": "% extra household-days offline (V-b episode model) + 5 % independent DT-days"},
    "hh_dcu": {"group": "C household gaps with DT gaps", "levels": [2.0, 5.0],
               "unit": "% DT-days with every household of the DT offline (data concentrator) + 5 % independent DT-days"},
    "hh_dcu_with_dt": {"group": "C household gaps with DT gaps", "levels": [5.0],
                       "unit": "% DT-days with every household and the DT meter offline together"},
}
DRIFT_SCENARIOS = ("ct_batch", "ct_step")

# Deterministic G11 sweeps of the drift layer's assumptions (scored with the sealed run; no randomness)
G11_SWEEPS = {
    "g11_common_drift": {"levels": [-1.0, -0.5, -0.25, -0.1, -0.05, 0.05, 0.1, 0.25, 0.5, 1.0],
                         "unit": "% end-of-year drift of every DT meter (linear), head stable"},
    "g11_head_drift": {"levels": [-0.5, -0.25, -0.1, -0.05, 0.05, 0.1, 0.25, 0.5],
                       "unit": "% end-of-year drift of the head meter (linear), DT meters stable"},
    "g11_ltech_scale": {"levels": [0.5, 0.75, 1.25, 1.5],
                        "unit": "factor on L^_tech in the drift check (loss-model error), no drift"},
    "g11_ratio_noise": {"levels": [0.02, 0.05, 0.1, 0.25, 0.5], "seeds": 3,
                        "unit": "% daily noise on the head energy seen by the drift track, N(0, s) x reading "
                                "independent per day (field noise of balance A), no drift"},
    "g11_ratio_noise_drift": {"levels": [0.02, 0.05, 0.1, 0.25, 0.5], "seeds": 3,
                              "unit": "as g11_ratio_noise, with a common linear drift of every DT meter "
                                      "(+0.5 % at year end)"},
}
G11_NOISE_DRIFT_PCT = 0.5


def build_case(phase: str, scenario: str, li: int, level, si: int, inp: dict) -> dict:
    """Perturbed inputs of one run.  ``inp``: dt15 (15-min DT energies), hh (households x days), idx
    (household -> DT), dts, peak_months.  Returns dt15, hh, dt_missing_extra (days x DT, DT-days forced
    missing), meta."""
    days = pd.DatetimeIndex(inp["dt15"].index).normalize().unique()
    dts = inp["dts"]
    dt15, hh = inp["dt15"], inp["hh"]
    meta: dict = {}
    mask = None
    if scenario in SCENARIOS:
        rng = stream(phase, scenario, li, si)
    if scenario == "common_days":
        mask = common_days(days, dts, level, rng)
    elif scenario == "group_days":
        mask = group_days(days, dts, level, DT_GAP_SHARE_PCT, rng)
        meta["group"] = [c for c in mask.columns if mask[c].any()]
    elif scenario == "blocks_independent":
        mask = blocks(days, dts, level, DT_GAP_SHARE_PCT, rng, common=False)
    elif scenario == "blocks_common":
        mask = blocks(days, dts, level, DT_GAP_SHARE_PCT, rng, common=True)
    elif scenario == "peak_months":
        mask = peak_month_blocks(days, dts, inp["peak_months"], level, rng)
    elif scenario == "long_blocks":
        mask = blocks(days, dts, level, 100.0 * level / len(days), rng, common=True)
    elif scenario == "intraday":
        dt15 = intraday(dt15, DT_GAP_SHARE_PCT, int(level), rng)
    elif scenario in ("ct_batch", "ct_step"):
        k, D = level
        fn = ct_batch_linear if scenario == "ct_batch" else ct_step
        fac, info = fn(dt15.index, dts, k, D, rng)
        dt15 = dt15 * fac[dts]
        meta.update(info)
        meta["energy_weighted_drift"] = energy_weighted_drift(fac, inp["dt15"])
    elif scenario == "hh_episodes":
        hh = household_episodes(hh, level, rng)
        mask = uniform_dt_days(days, dts, DT_GAP_SHARE_PCT, rng)
    elif scenario == "hh_dcu":
        hh, dcu = dcu_days(hh, inp["idx"], dts, level, rng)
        mask = uniform_dt_days(days, dts, DT_GAP_SHARE_PCT, rng)
        meta["dcu_dt_days"] = int(dcu.to_numpy().sum())
    elif scenario == "hh_dcu_with_dt":
        hh, dcu = dcu_days(hh, inp["idx"], dts, level, rng)
        mask = dcu
        meta["dcu_dt_days"] = int(dcu.to_numpy().sum())
    elif scenario == "g11_common_drift":
        fac = common_linear(dt15.index, dts, level)
        dt15 = dt15 * fac[dts]
        meta["energy_weighted_drift"] = energy_weighted_drift(fac, inp["dt15"])
    elif scenario in ("g11_head_drift", "g11_ltech_scale"):
        pass                                                   # applied in run_case (layer inputs only)
    elif scenario in ("g11_ratio_noise", "g11_ratio_noise_drift"):
        noise = stream(phase, scenario, li, si).standard_normal(len(days))
        if scenario == "g11_ratio_noise_drift":
            fac = common_linear(dt15.index, dts, G11_NOISE_DRIFT_PCT)
            dt15 = dt15 * fac[dts]
            meta["energy_weighted_drift"] = energy_weighted_drift(fac, inp["dt15"])
    else:
        raise ValueError(scenario)
    if mask is not None:
        day_of = pd.DatetimeIndex(dt15.index).normalize()
        dt15 = dt15.mask(mask.reindex(day_of).to_numpy(bool))
    if hh is not inp["hh"]:
        meta["household_days_offline"] = int(hh.isna().to_numpy().sum())
    out = {"dt15": dt15, "hh": hh, "meta": meta, "scenario": scenario, "level": level}
    if scenario in ("g11_ratio_noise", "g11_ratio_noise_drift"):
        out["noise"] = noise
    return out


def head_day_for(case: dict, head_day: pd.Series) -> pd.Series:
    """The head-meter daily energy the drift layer sees (the bottom-up estimate never reads it)."""
    if case["scenario"] == "g11_head_drift":
        from src.revision.balance_gaps import year_fraction
        return head_day * (1.0 + case["level"] / 100.0 * year_fraction(head_day.index))
    if case["scenario"] in ("g11_ratio_noise", "g11_ratio_noise_drift"):
        return head_day * (1.0 + case["level"] / 100.0 * case["noise"])
    return head_day


def ltech_day_for(case: dict, ltech_day: pd.Series) -> pd.Series:
    return ltech_day * (case["level"] if case["scenario"] == "g11_ltech_scale" else 1.0)
