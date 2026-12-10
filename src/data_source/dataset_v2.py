"""
Dataset v2 sources (Stage 5 run sheet, docs/Layer3_prompt.md; docs/Layer3_plan.md section 8).

Step A pieces, no generation:

- :func:`load_emarc_days` -- every complete day (96 blocks) of every eMARC mainline
  deployment, 2018-01-01 .. 2020-02-29, the COVID lockdown 2020-03-01 .. 2020-06-30
  excluded (as in :mod:`emarc`), **zero-energy days kept** (they are real; section 8
  item 8): one row per (household, date) with region, household type and daily kWh,
  plus the (n_days, 96) kW blocks.
- :func:`load_holidays` -- ``config/holidays_v2.yaml`` (category ``public`` only).
- :func:`day_types` -- weekday / weekend; holidays are **folded into the weekend type**
  on both sides (user decision 2026-11-19; the LSTM holiday flag is dropped).
- :func:`mostly_zero` -- section 8 item 8: ``sgcc.mostly_zero``'s rule (more than
  half of the days are 0 kWh, ``sgcc.MOSTLY_ZERO_FRACTION``) applied to each eMARC
  household's complete days.
- :func:`calendar_distance` -- circular distance in calendar days between a source
  day and a 2024 day, on the 2024 calendar (366 days; the source day is placed on
  its month and day in 2024).
- :func:`audit` -- per household: complete days, zero-energy complete days, complete
  holiday days, complete days per day type and calendar month.

Source: Prayas (Energy Group) eMARC, Harvard Dataverse doi:10.7910/DVN/YJ5SP1, CC0 1.0.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from . import config
from . import emarc as E
from . import sgcc

HOLIDAYS_YAML = config.PROJECT_ROOT / "config" / "holidays_v2.yaml"
WEEKDAY, WEEKEND = "weekday", "weekend"
YEAR_2024 = pd.date_range("2024-01-01", "2024-12-31", freq="D")
WINDOW_DAYS = 30            # Stage 5 run sheet 2.3 step 2 [our choice of window]
K = 5                       # Stage 5 run sheet 2.3 step 3 [our choice]
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass
class EmarcDays:
    days: pd.DataFrame          # household, deployment_id, region, household_type, date, kwh
    kw: np.ndarray              # (n_days, 96) 15-min mean kW, row-aligned with ``days``
    info: dict


@functools.lru_cache(maxsize=2)
def load_emarc_days(emarc_dir: Optional[str] = None) -> EmarcDays:
    """All complete mainline days in the v2 window, zero-energy days included."""
    import pyarrow.csv as pc

    d = Path(emarc_dir) if emarc_dir else config.EMARC_DIR
    meta = pd.read_csv(d / E.DAILY_FILE, usecols=["Region", "Household type", "household_id",
                                                  "Deployment type", "deployment_id"]
                       ).drop_duplicates("deployment_id")
    main = meta[meta["Deployment type"].str.lower() == "mainline"]
    if main.household_id.duplicated().any():
        raise ValueError("an eMARC household has more than one mainline deployment")
    tb = pc.read_csv(d / E.BLOCKS_FILE).to_pandas()
    tb = tb[tb.deployment_id.isin(set(main.deployment_id))]
    tb["date"] = pd.to_datetime(tb["date"], format="%m/%d/%Y")
    tb = tb[(tb.date >= E.WINDOW[0]) & (tb.date <= E.WINDOW[1])]
    tb = tb[~((tb.date >= E.LOCKDOWN[0]) & (tb.date <= E.LOCKDOWN[1]))]
    if tb.duplicated(["deployment_id", "date", "block"]).any():
        raise ValueError("duplicate eMARC blocks")
    n_blocks = tb.groupby(["deployment_id", "date"]).block.transform("nunique")
    tb = tb[n_blocks == E.STEPS].sort_values(["deployment_id", "date", "block"])
    days = tb[["deployment_id", "date"]].iloc[::E.STEPS].reset_index(drop=True)
    kw = tb["Load (kW)"].to_numpy(float).reshape(-1, E.STEPS)
    if (kw < 0).any() or not np.isfinite(kw).all():
        raise ValueError("negative or non-finite eMARC load")
    m = main.set_index("deployment_id")
    days["household"] = days.deployment_id.map(m.household_id)
    days["region"] = days.deployment_id.map(m.Region)
    days["household_type"] = days.deployment_id.map(m["Household type"])
    days["kwh"] = kw.sum(axis=1) * 0.25
    days = days[["household", "deployment_id", "region", "household_type", "date", "kwh"]]
    info = {"source": "Prayas (Energy Group) eMARC, doi:10.7910/DVN/YJ5SP1, CC0 1.0",
            "mainline_households": int(len(main)), "households_with_complete_days": int(days.household.nunique()),
            "complete_days": int(len(days)), "zero_energy_days": int((days.kwh <= 0).sum()),
            "window": [str(E.WINDOW[0].date()), str(E.WINDOW[1].date())],
            "lockdown_excluded": [str(E.LOCKDOWN[0].date()), str(E.LOCKDOWN[1].date())]}
    return EmarcDays(days, kw, info)


def load_holidays(path: Path | str = HOLIDAYS_YAML, categories=("public",),
                  include_unused: bool = False) -> dict:
    """{'delhi': set of dates (2024), 'maharashtra': set, ...} and the region map.

    Sources marked ``used: false`` (UP, since the source-pool decision of 2026-11-19) are
    left out unless ``include_unused`` (the descriptive audit of all 116 households)."""
    import yaml
    data = yaml.safe_load(open(path, encoding="utf-8"))
    out: dict[str, set] = {}
    for key, rows in data["holidays"].items():
        if not include_unused and not data["sources"][key].get("used", True):
            continue
        cal = key.rsplit("_", 1)[0]
        out.setdefault(cal, set()).update(pd.Timestamp(r["date"]) for r in rows
                                          if r["category"] in categories)
    regions = {r: c for r, c in data["regions"].items() if c in out}
    return {"calendars": out, "regions": regions, "simulated": data["simulated"]}


def holiday_rows(path: Path | str = HOLIDAYS_YAML) -> pd.DataFrame:
    import yaml
    data = yaml.safe_load(open(path, encoding="utf-8"))
    return pd.DataFrame([{"source": k, **r} for k, rows in data["holidays"].items() for r in rows])


def day_types(dates, holidays: set) -> np.ndarray:
    """'weekend' for Saturday, Sunday and holidays (folded, user decision 2026-11-19), else 'weekday'."""
    dt = pd.DatetimeIndex(dates)
    wk = (dt.dayofweek >= 5) | dt.isin(pd.DatetimeIndex(sorted(holidays)))
    return np.where(wk, WEEKEND, WEEKDAY)


def source_day_types(days: pd.DataFrame, hol: dict) -> np.ndarray:
    """Day type of every eMARC source day, by its region's calendar."""
    out = np.empty(len(days), dtype=object)
    for region, idx in days.groupby("region").indices.items():
        cal = hol["regions"][region]
        out[idx] = day_types(days.date.to_numpy()[idx], hol["calendars"][cal])
    return out.astype(str)


def is_holiday(days: pd.DataFrame, hol: dict) -> np.ndarray:
    out = np.zeros(len(days), bool)
    for region, idx in days.groupby("region").indices.items():
        cal = hol["calendars"][hol["regions"][region]]
        out[idx] = pd.DatetimeIndex(days.date.to_numpy()[idx]).isin(pd.DatetimeIndex(sorted(cal)))
    return out


def mostly_zero(days: pd.DataFrame) -> pd.Series:
    """Per household: share of complete days with 0 kWh > sgcc.MOSTLY_ZERO_FRACTION (0.5)."""
    share = (days.kwh <= 0).groupby(days.household).mean()
    return share > sgcc.MOSTLY_ZERO_FRACTION


def doy_2024(dates) -> np.ndarray:
    """0-based position of each date's month and day on the 2024 calendar (Feb 29 exists)."""
    dt = pd.DatetimeIndex(dates)
    pos = pd.to_datetime({"year": 2024, "month": dt.month, "day": dt.day})
    return (pd.DatetimeIndex(pos) - YEAR_2024[0]).days.to_numpy()


def calendar_distance(a_doy: np.ndarray, b_doy: np.ndarray, n: int = 366) -> np.ndarray:
    """Circular distance in days on the 2024 calendar (broadcasts)."""
    d = np.abs(np.subtract.outer(np.asarray(a_doy), np.asarray(b_doy)))
    return np.minimum(d, n - d)


SWAP_YEAR = {2018: 2019, 2019: 2018, 2020: 2019}     # V5 year-swap null (user decision 2026-11-20)


def year_swap_dates(dates) -> pd.DatetimeIndex:
    """The same calendar date in the swap year (2018 -> 2019, 2019 -> 2018, Jan-Feb 2020 ->
    2019), for the V5 year-swap null.  2020-02-29 has no 2019 date and maps to
    2019-02-28 [our choice]."""
    dt = pd.DatetimeIndex(dates)
    if not set(dt.year) <= set(SWAP_YEAR):
        raise ValueError(f"no swap year for {sorted(set(dt.year) - set(SWAP_YEAR))}")
    if ((dt.year == 2020) & (dt.month > 2)).any():
        raise ValueError("2020 days after February have no swap rule")
    year = dt.year.map(SWAP_YEAR).to_numpy()
    day = np.where((dt.month == 2) & (dt.day == 29), 28, dt.day)
    return pd.DatetimeIndex(pd.to_datetime({"year": year, "month": dt.month, "day": day}))


def temperature_z(temp: pd.Series, window: int = WINDOW_DAYS) -> pd.Series:
    """Standardised temperature anomaly for selection (user decision 2026-11-20, approved
    deviation [our choice]): z(d) = (T(d) - mean T over d +/- ``window`` days) / SD over the
    same window (sample SD, ddof = 1 [our choice]), the day itself included.  The window
    is restricted to d's own calendar year (Delhi: 2024; Pune: candidate c's source
    year) and to the days in the series; at the year edges it is one-sided, no wrap
    [our choice].  ``temp``: daily means indexed by date."""
    from .validation_v2 import day_number, window_mean_sd
    idx = pd.DatetimeIndex(temp.index)
    x = temp.to_numpy(float)
    if np.isnan(x).any():
        raise ValueError("missing temperature")
    m, s = window_mean_sd(idx.year.to_numpy(), day_number(idx), x, window)
    return pd.Series((x - m) / s, index=idx, name="z")


# --------------------------------------------------------------------------
# Source pool and supply-cut cleaning (user decision 2026-11-19)
# --------------------------------------------------------------------------
# Pool: Pune city and Pune only, eligible (not mostly zero), and only households with at
# least K same-type complete days within +/-WINDOW_DAYS on every 2024 day ("no shortfall",
# check 1a).  Reasons (check 1a / 1b-1c, results/layer3_v2/source_checks.json): Gonda and
# Kanpur rural show a supply-cut signature; Aurangabad and 11 Pune households have no
# pre-monsoon (March-May) coverage.
POOL_REGIONS = ("Pune city", "Pune")
CUT_MIN_REPORTING = 3        # [our choice] (user decision 2026-11-19)


@functools.lru_cache(maxsize=2)
def load_emarc_blocks(emarc_dir: Optional[str] = None) -> pd.DataFrame:
    """Every 15-min reading of every mainline deployment in the window (lockdown excluded),
    complete or not: household, region, date, block, kw."""
    import pyarrow.csv as pc

    d = Path(emarc_dir) if emarc_dir else config.EMARC_DIR
    meta = pd.read_csv(d / E.DAILY_FILE, usecols=["Region", "household_id", "Deployment type",
                                                  "deployment_id"]).drop_duplicates("deployment_id")
    main = meta[meta["Deployment type"].str.lower() == "mainline"].set_index("deployment_id")
    tb = pc.read_csv(d / E.BLOCKS_FILE).to_pandas()
    tb = tb[tb.deployment_id.isin(set(main.index))]
    tb["date"] = pd.to_datetime(tb["date"], format="%m/%d/%Y")
    tb = tb[(tb.date >= E.WINDOW[0]) & (tb.date <= E.WINDOW[1])]
    tb = tb[~((tb.date >= E.LOCKDOWN[0]) & (tb.date <= E.LOCKDOWN[1]))]
    return pd.DataFrame({"household": tb.deployment_id.map(main.household_id).to_numpy(),
                         "region": tb.deployment_id.map(main.Region).to_numpy(),
                         "date": tb.date.to_numpy(), "block": tb.block.to_numpy(),
                         "kw": tb["Load (kW)"].to_numpy(float)})


def supply_cut_blocks(blocks: pd.DataFrame, regions=POOL_REGIONS,
                      min_reporting: int = CUT_MIN_REPORTING) -> pd.DataFrame:
    """Blocks where EVERY reporting household of a region reads exactly 0 kW, with at
    least ``min_reporting`` households reporting.  'Reporting' = the household has a
    reading for that block (complete day or not); a region's households are all its
    mainline households."""
    b = blocks[blocks.region.isin(regions)]
    g = b.assign(zero=b.kw == 0.0).groupby(["region", "date", "block"])
    s = pd.DataFrame({"reporting": g.size(), "zero": g.zero.sum()}).reset_index()
    return s[(s.reporting >= min_reporting) & (s.zero == s.reporting)].reset_index(drop=True)


def supply_cut_blocks_either(blocks: pd.DataFrame, pool_households: set, regions=POOL_REGIONS,
                             min_reporting: int = CUT_MIN_REPORTING) -> pd.DataFrame:
    """Cleaning rule as amended by the user (2026-11-20): a block is flagged if the
    all-zero condition (>= ``min_reporting`` reporting) holds over ALL the region's
    mainline households OR over the POOL households of the region alone.  Columns
    ``fired_all`` / ``fired_pool`` say which count fired; ``reporting_all`` /
    ``reporting_pool`` give the households reporting in each count."""
    a = supply_cut_blocks(blocks, regions, min_reporting)
    p = supply_cut_blocks(blocks[blocks.household.isin(pool_households)], regions, min_reporting)
    key = ["region", "date", "block"]
    out = a[key + ["reporting"]].rename(columns={"reporting": "reporting_all"}).merge(
        p[key + ["reporting"]].rename(columns={"reporting": "reporting_pool"}), on=key, how="outer")
    out["fired_all"] = out.reporting_all.notna()
    out["fired_pool"] = out.reporting_pool.notna()
    return out.sort_values(key).reset_index(drop=True)


def clean_supply_cuts(ed: EmarcDays, cut_blocks: pd.DataFrame) -> tuple[EmarcDays, pd.DataFrame]:
    """Mark every (region, date) with a supply-cut block incomplete for every household of
    that region: those complete days are removed.  Returns the cleaned days and the
    affected (region, date) table with the complete days removed."""
    cut = cut_blocks.groupby(["region", "date"]).size().rename("cut_blocks").reset_index()
    key = pd.MultiIndex.from_frame(ed.days[["region", "date"]])
    drop = key.isin(pd.MultiIndex.from_frame(cut[["region", "date"]]))
    removed = ed.days[drop].groupby(["region", "date"]).size().rename("complete_days_removed")
    cut = cut.merge(removed.reset_index(), on=["region", "date"], how="left").fillna({"complete_days_removed": 0})
    keep = ~drop
    out = EmarcDays(ed.days[keep].reset_index(drop=True), ed.kw[keep],
                    {**ed.info, "supply_cut_dates_removed": int(len(cut)),
                     "complete_days_removed_by_cleaning": int(drop.sum())})
    return out, cut


def candidate_counts(days: pd.DataFrame, hol: dict) -> pd.DataFrame:
    """Per source household and 2024 day: same-type complete days within +/-WINDOW_DAYS."""
    dtype = source_day_types(days, hol)
    doy = doy_2024(days.date)
    t_type = day_types(YEAR_2024, hol["calendars"][hol["simulated"]])
    t_doy = np.arange(len(YEAR_2024))
    hh = days.household.to_numpy()
    out = []
    for h in np.unique(hh):
        for typ in (WEEKDAY, WEEKEND):
            m = (hh == h) & (dtype == typ)
            sel = np.flatnonzero(t_type == typ)
            c = (calendar_distance(t_doy[sel], doy[m]) <= WINDOW_DAYS).sum(axis=1)
            out.append(pd.DataFrame({"household": h, "day": sel, "type": typ, "candidates": c}))
    return pd.concat(out).sort_values(["household", "day"]).reset_index(drop=True)


def source_pool(ed: Optional[EmarcDays] = None, hol: Optional[dict] = None) -> dict:
    """The decided source pool (2026-11-19) and its cleaned complete days.

    1. eligible households (not mostly zero) of POOL_REGIONS;
    2. no shortfall on the uncleaned days (the decision's definition, check 1a);
    3. supply-cut cleaning; the candidate counts are re-checked on the cleaned days
       (fewer than K anywhere is a run-sheet stop and raises).
    """
    ed = load_emarc_days() if ed is None else ed
    hol = load_holidays() if hol is None else hol
    mz = mostly_zero(ed.days)
    in_regions = ed.days.region.isin(POOL_REGIONS).to_numpy() & ~ed.days.household.map(mz).to_numpy()
    base = EmarcDays(ed.days[in_regions].reset_index(drop=True), ed.kw[in_regions], ed.info)
    cnt0 = candidate_counts(base.days, hol)
    short0 = set(cnt0.household[cnt0.candidates < K])
    keep = ~base.days.household.isin(short0).to_numpy()
    pool_days = EmarcDays(base.days[keep].reset_index(drop=True), base.kw[keep], base.info)
    cuts = supply_cut_blocks_either(load_emarc_blocks(), set(pool_days.days.household))
    cleaned, cut_dates = clean_supply_cuts(pool_days, cuts)
    cnt = candidate_counts(cleaned.days, hol)
    below = cnt[cnt.candidates < K]
    if len(below):
        raise ValueError(f"run-sheet stop: {len(below)} source-days with fewer than K={K} candidates after "
                         f"cleaning (households {sorted(below.household.unique())})")
    households = sorted(cleaned.days.household.unique())
    return {"days": cleaned, "households": households, "excluded_short": sorted(short0),
            "cut_blocks": cuts, "cut_dates": cut_dates, "candidates": cnt}


def audit(ed: EmarcDays, hol: dict) -> pd.DataFrame:
    """Per household: complete days, zero-energy complete days, complete holiday days,
    complete days per day type and per calendar month (Stage 5 run sheet 2.1)."""
    days = ed.days.assign(day_type=source_day_types(ed.days, hol), holiday=is_holiday(ed.days, hol),
                          zero=ed.days.kwh <= 0, month=ed.days.date.dt.month)
    g = days.groupby("household")
    out = pd.DataFrame({
        "region": g.region.first(), "household_type": g.household_type.first(),
        "first_day": g.date.min().dt.strftime("%Y-%m-%d"), "last_day": g.date.max().dt.strftime("%Y-%m-%d"),
        "complete_days": g.size(), "zero_energy_days": g.zero.sum(),
        "holiday_days": g.holiday.sum(),
        "weekday_days": g.day_type.apply(lambda s: int((s == WEEKDAY).sum())),
        "weekend_days": g.day_type.apply(lambda s: int((s == WEEKEND).sum())),
    })
    out["zero_energy_share"] = out.zero_energy_days / out.complete_days
    out["mostly_zero"] = mostly_zero(ed.days).reindex(out.index)
    months = days.pivot_table(index="household", columns="month", values="kwh", aggfunc="size",
                              fill_value=0).reindex(columns=range(1, 13), fill_value=0)
    months.columns = [f"m{m:02d}" for m in months.columns]
    return out.join(months)
