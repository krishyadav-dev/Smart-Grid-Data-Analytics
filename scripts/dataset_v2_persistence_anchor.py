"""Stage 5.3 aggregate persistence anchor (run sheet §9; definition A', user decision
2026-11-21, approved before this ran).  Descriptive, no pass rule; computed and committed
before the LSTM selection step.

Definition A' (identical on both sides):
- for each pair of consecutive calendar days (d, d + 1), the households complete on both days;
- each household's daily energy, and each of its 96-block profiles, divided by that
  household's own mean over its complete days (energy: mean daily kWh; profile: the mean
  15-min kW over its complete days and blocks, a scalar [our reading of "its own mean" for a
  profile; an element-wise division by the mean profile would be unstable where it is ~0]);
- averaged over those households for each day of the pair: two daily means and two
  average profiles per pair;
- (i) Pearson r of the paired daily means across all pairs (the lag-1 analogue);
  (ii) the mean over pairs of the Pearson correlation of the paired average profiles;
- households per pair (min, median) and the number of pairs.

(a) Real: the 56 cleaned eMARC source households (generator_v2.build_library: complete
days after the supply-cut cleaning; kW as measured, no seasonal factor), 2018-01-01 ..
2020-02-29, lockdown excluded.
(b) Simulated: one v2 household per source, the lowest household id per source [our choice,
run sheet §9], true load (selected source day x f(d)), every 2024 day (complete by
construction).
(c) The DT-level lag-1 values already in results/layer3_v2/checkpoint_v.json.

Writes results/layer3_v2/thermal/persistence_anchor.json.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.data_source import dataset_v2 as DV  # noqa: E402
from src.data_source import generator_v2 as G  # noqa: E402

YEAR = ROOT / "results" / "year_2024_v2"
OUT = ROOT / "results" / "layer3_v2" / "thermal" / "persistence_anchor.json"
LABEL = ("pre-specified descriptive item (run sheet §9), definition A' (user decision 2026-11-21, approved "
         "before it ran); no pass rule")


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a - a.mean(), b - b.mean()
    den = np.sqrt((a * a).sum() * (b * b).sum())
    return float((a * b).sum() / den) if den > 0 else float("nan")


def anchor(dates: pd.DatetimeIndex, e: np.ndarray, prof: np.ndarray) -> dict:
    """``e`` [day, household] daily kWh (NaN = not complete); ``prof`` [day, household, 96] kW.
    Definition A' (module docstring)."""
    ok = ~np.isnan(e)
    m = np.array([e[ok[:, h], h].mean() for h in range(e.shape[1])])                 # mean daily kWh
    b = np.array([prof[ok[:, h], h, :].mean() for h in range(e.shape[1])])           # mean 15-min kW
    if (m <= 0).any() or (b <= 0).any():
        raise ValueError("a household with zero mean energy")
    en, pn = e / m[None, :], prof / b[None, :, None]
    x, y, pc, nh = [], [], [], []
    for i in range(len(dates) - 1):
        if dates[i + 1] - dates[i] != pd.Timedelta(days=1):
            continue
        H = ok[i] & ok[i + 1]
        if not H.any():
            continue
        x.append(en[i, H].mean())
        y.append(en[i + 1, H].mean())
        pc.append(_corr(pn[i, H].mean(axis=0), pn[i + 1, H].mean(axis=0)))
        nh.append(int(H.sum()))
    pc = np.asarray(pc)
    return {"lag1_r_paired_daily_means": _corr(np.asarray(x), np.asarray(y)),
            "mean_profile_corr_consecutive_days": float(np.nanmean(pc)),
            "profile_corr_undefined_pairs": int(np.isnan(pc).sum()),
            "pairs": len(nh), "households_per_pair": {"min": int(min(nh)), "median": float(np.median(nh)),
                                                      "max": int(max(nh))},
            "households": int(e.shape[1]), "days": int(len(dates)),
            "first_day": str(dates[0].date()), "last_day": str(dates[-1].date())}


def real_side(lib: G.SourceLibrary) -> dict:
    d = lib.days.reset_index(drop=True)
    dates = pd.DatetimeIndex(sorted(pd.to_datetime(d.date).unique()))
    hh = sorted(d.household.unique())
    di = dates.get_indexer(pd.to_datetime(d.date))
    hi = pd.Index(hh).get_indexer(d.household)
    e = np.full((len(dates), len(hh)), np.nan)
    prof = np.zeros((len(dates), len(hh), lib.kw.shape[1]), np.float64)
    e[di, hi] = d.kwh.to_numpy()
    prof[di, hi] = lib.kw
    return anchor(dates, e, prof)


def simulated_side(lib: G.SourceLibrary) -> dict:
    hhs = pd.read_parquet(YEAR / "households.parquet", columns=["household"])
    sel = pd.read_parquet(YEAR / "selection_v2.parquet", columns=["household", "source", "source_row"])
    T = len(DV.YEAR_2024)
    ids = sel.household.to_numpy()[::T]
    if not np.array_equal(ids, hhs.household.to_numpy()):
        raise ValueError("selection and households out of order")
    rows = sel.source_row.to_numpy().reshape(len(ids), T)
    src = sel.source.to_numpy()[::T]
    first = pd.DataFrame({"household": ids, "source": src, "row": np.arange(len(ids))}).sort_values(
        "household").groupby("source").first()                                       # lowest id per source
    if len(first) != 56:
        raise ValueError(f"{len(first)} sources on the feeder, expected 56")
    r = rows[first.row.to_numpy()]                                                    # [56, 366]
    f = lib.factor
    prof = (lib.kw[r] * f[None, :, None]).transpose(1, 0, 2)                         # [day, hh, 96]
    e = lib.days.kwh.to_numpy()[r].T * f[:, None]                                    # [day, hh]
    out = anchor(pd.DatetimeIndex(DV.YEAR_2024), e, prof)
    out["households_used"] = {s: str(h) for s, h in zip(first.index, first.household)}
    return out


def main() -> int:
    t0 = time.perf_counter()
    lib = G.build_library()
    ck = json.loads((ROOT / "results" / "layer3_v2" / "checkpoint_v.json").read_text(encoding="utf-8"))
    dt = ck["posthoc_dt_lag1_daily_energy"]
    res = {"label": LABEL,
           "definition": "A' (see scripts/dataset_v2_persistence_anchor.py docstring)",
           "a_real_emarc_56_sources": real_side(lib),
           "b_simulated_one_household_per_source": simulated_side(lib),
           "c_dt_level_from_checkpoint_v": {"median_over_dts": dt["median_over_dts"], "feeder": dt["feeder"],
                                            "household_level_v3": {"v2": dt["household_level_v3_v2_simulated"],
                                                                   "emarc": dt["household_level_v3_emarc"]},
                                            "source": "results/layer3_v2/checkpoint_v.json posthoc_dt_lag1_daily_energy"},
           "seconds": round(time.perf_counter() - t0, 1)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
