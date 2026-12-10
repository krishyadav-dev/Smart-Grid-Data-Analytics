"""
Dataset v2 generator (Stage 5 step B; run sheet 2.2-2.3 as amended by the user).

Per simulated household i with eMARC source household e, for every 2024 day d:

1. **Day type** of d on the Delhi 2024 calendar: weekday / weekend, holidays folded into
   weekend (user decision 2026-11-19); a source day's type uses its region's calendar.
2. **Candidates:** e's cleaned complete days of the same type within +/-30 calendar days
   of d's day of year (circular, 2024 calendar), any source year.  Fewer than K is a
   run-sheet stop (raises).
3. **Temperature match** (``temperature_matching=True``; approved deviation 2026-11-20):
   rank candidates by |z_D(d) - z_P(c)| (standardised anomalies,
   :func:`dataset_v2.temperature_z`) and keep the K = 5 nearest (ties: earlier date
   first).  **Temperature-blind variant** (``temperature_matching=False``, for the dry
   run): every candidate is kept [our choice of the blind variant].
4. **Continuation first:** if the calendar-next day of the source day chosen for d - 1 is
   among the kept candidates, take it; otherwise pick one kept candidate uniformly with
   stream ``households.v2_day`` (one uniform per household and day, drawn up front as a
   (n_households, 366) array, so household i's draws do not depend on the others).
5. **The day's load:** the source day's own 96 blocks (its energy and shape; no SGCC
   energy), times the seasonal factor f(d) when ``calibration=True``.

**Seasonal calibration** (approved deviation 2026-11-20, replaces the V6 fallback):
r_m = Delhi FY 2023-24 share of mean daily energy / the pool's share
(:func:`seasonal_shares`); f(d) = piecewise-linear interpolation of r_m between
mid-month points of the 2024 calendar (the midpoint of each month's first and last day
[our choice]), circular across December-January [our choice]; normalised so that the
calibrated pool's annual mean daily energy equals the uncalibrated one, with the pool's
daily energy taken as its measured mean daily energy of d's calendar month [our choice].
Assumptions: SLDC energy is system-wide (not residential only); intraday shapes stay
Pune's.

**Source assignment** (run sheet 1 and 2.2): the v1 draw is reproduced
(``simulation.assign_shapes`` with stream ``households.shape``); consumers whose v1
source is outside the 56-source pool are re-assigned by continuing the same generator,
uniformly over the sorted pool ids (the same stream rule).

**Household counts (V-a, provisional until the dry run):** N_bus = round(P_bus /
(h_bar x s_design)) with h_bar and s_design from the expected pool-average 15-min
series: on each 2024 day each source contributes the mean of its kept candidates'
96 blocks (x f(d) when calibrated), sources weighted by the eligible SGCC consumers
assigned to them [our choice of expectation: uniform over the kept candidates,
continuation ignored].
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

from . import config
from . import dataset_v2 as V
from . import households as H

STREAM_SHAPE = "households.shape"
STREAM_DAY = "households.v2_day"
ERA5_V2_DIR = config.PROJECT_ROOT / "data" / "era5" / "v2_regions"
ERA5_V2_DAILY = ERA5_V2_DIR / "era5_t2m_regions_daily_ist.parquet"
ERA5_V2_DELHI = ERA5_V2_DIR / "era5_t2m_delhi_2024_daily_ist.parquet"
ERA5_V2_META = ERA5_V2_DIR / "era5_v2_meta.json"
SLDC_MONTHLY_CSV = config.PROJECT_ROOT / "data" / "delhi_sldc_monthly_2023_25.csv"
MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


DATASET_V2_YAML = config.PROJECT_ROOT / "config" / "dataset_v2.yaml"


@dataclass(frozen=True)
class GenOptions:
    temperature_matching: bool = True    # False: temperature-blind (all same-type window candidates)
    calibration: bool = True             # seasonal factor f(d)
    k: int = V.K


def load_frozen(path=DATASET_V2_YAML) -> dict:
    """The frozen data model (config/dataset_v2.yaml, user decision 2026-11-20)."""
    import yaml
    return yaml.safe_load(open(path, encoding="utf-8"))


def frozen_options(path=DATASET_V2_YAML) -> GenOptions:
    """GenOptions of the frozen rule (Z10: anomaly matching, k = 10, calibration on)."""
    f = load_frozen(path)
    s = f["selection"]
    if s["window_days"] != V.WINDOW_DAYS or s["stop_below_candidates"] != V.K or not s["continuation_first"]:
        raise ValueError("config/dataset_v2.yaml disagrees with the code's window / stop / continuation")
    return GenOptions(temperature_matching=s["matching"] == "standardised_anomaly",
                      calibration=bool(f["calibration"]["enabled"]), k=int(s["k"]))


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------

def load_era5_v2() -> tuple[pd.Series, pd.Series, dict]:
    """(Pune daily mean t2m 2018-01-01..2020-02-29 at the GeoNames 1259229 grid point,
    Delhi 2024 daily mean t2m, meta)."""
    meta = json.loads(ERA5_V2_META.read_text())
    col = meta["towns"]["pune"]["column"]
    pune = pd.read_parquet(ERA5_V2_DAILY).set_index("date")[col].rename("t2m_c")
    delhi = pd.read_parquet(ERA5_V2_DELHI).set_index("date").t2m_mean_c.rename("t2m_c")
    pune.index = pd.DatetimeIndex(pune.index)
    delhi.index = pd.DatetimeIndex(delhi.index)
    return pune, delhi, meta


def seasonal_shares(pool_days: pd.DataFrame, sldc_csv=SLDC_MONTHLY_CSV) -> pd.DataFrame:
    """Per calendar month: the pool's mean daily energy (per household over its complete
    days in that month, all years, then averaged over the households with such days) and
    its share; Delhi FY 2023-24 SLDC energy (MU, MU per day of the month) and its share of
    mean daily energy; ratio r_m = Delhi share / pool share (user decision 2026-11-20)."""
    d = pool_days.assign(month=pool_days.date.dt.month)
    hm = d.groupby(["household", "month"]).kwh.mean()
    pool = hm.groupby("month").agg(["mean", "size"])
    s = pd.read_csv(sldc_csv, comment="#")
    s = s[(s.quantity == "energy_mu") & (s.fy == "2023-24")].copy()
    if len(s) != 12:
        raise ValueError("expected 12 FY 2023-24 energy months")
    s["month"] = s.month.map({m: i + 1 for i, m in enumerate(MONTH_ABBR)})
    s["days_in_month"] = [pd.Period(f"{y}-{m:02d}").days_in_month for y, m in zip(s.calendar_year, s.month)]
    s["mu_per_day"] = s.value / s.days_in_month
    s = s.set_index("month").sort_index()
    t = pd.DataFrame({"pool_households": pool["size"], "pool_mean_daily_kwh": pool["mean"]})
    if list(t.index) != list(range(1, 13)):
        raise ValueError("the pool lacks a calendar month")
    t["pool_share"] = t.pool_mean_daily_kwh / t.pool_mean_daily_kwh.sum()
    t["delhi_2023_24_mu"] = s.value
    t["delhi_calendar_year"] = s.calendar_year
    t["delhi_mu_per_day"] = s.mu_per_day
    t["delhi_share_daily_mean"] = s.mu_per_day / s.mu_per_day.sum()
    t["delhi_share_monthly_total"] = s.value / s.value.sum()
    t["ratio_delhi_over_pool"] = t.delhi_share_daily_mean / t.pool_share
    t["overprinted_label"] = s.reading_2.eq("overprinted")
    return t


def mid_month_doy(year_days: pd.DatetimeIndex = V.YEAR_2024) -> np.ndarray:
    """Mid-month points (0-based day of year): midpoint of each month's first and last day."""
    pos = np.arange(len(year_days))
    m = year_days.month.to_numpy()
    return np.array([(pos[m == k].min() + pos[m == k].max()) / 2.0 for k in range(1, 13)])


def seasonal_factor(ratio: pd.Series, pool_daily_kwh: pd.Series,
                    year_days: pd.DatetimeIndex = V.YEAR_2024) -> np.ndarray:
    """f(d) on the 2024 calendar: r_m interpolated linearly between mid-month points,
    circular across December-January, normalised so that sum_d f(d) E_m(d) = sum_d E_m(d)
    with E_m(d) the pool's mean daily energy of d's calendar month.  ``ratio`` and
    ``pool_daily_kwh`` are indexed by month 1..12."""
    n = len(year_days)
    mid = mid_month_doy(year_days)
    r = ratio.reindex(range(1, 13)).to_numpy(float)
    if np.isnan(r).any():
        raise ValueError("ratio needs months 1..12")
    x = np.concatenate([[mid[-1] - n], mid, [mid[0] + n]])
    y = np.concatenate([[r[-1]], r, [r[0]]])
    raw = np.interp(np.arange(n), x, y)
    e = pool_daily_kwh.reindex(range(1, 13)).to_numpy(float)[year_days.month.to_numpy() - 1]
    return raw * (e.sum() / (raw * e).sum())


# --------------------------------------------------------------------------
# Source library and candidate options
# --------------------------------------------------------------------------

@dataclass
class SourceLibrary:
    households: np.ndarray        # sorted pool ids
    days: pd.DataFrame            # household, region, date, kwh, day_type, doy, z  (row = source day)
    kw: np.ndarray                # (n_days, 96) kW
    next_row: np.ndarray          # row of the calendar-next complete day of the same household, -1 if none
    z_delhi: np.ndarray           # (366,) z_D
    delhi_type: np.ndarray        # (366,) day type on the Delhi 2024 calendar
    factor: np.ndarray            # (366,) seasonal factor f(d)
    shares: pd.DataFrame          # seasonal_shares table
    info: dict = field(default_factory=dict)

    def profiles(self) -> np.ndarray:
        """(n_days, 96) mean-1 profile of every source day; zero for zero-energy days."""
        m = self.kw.mean(axis=1, keepdims=True)
        return np.divide(self.kw, m, out=np.zeros_like(self.kw), where=m > 0)


def next_rows(household: np.ndarray, date) -> np.ndarray:
    """Row of the calendar-next date of the same household among the rows, else -1."""
    key = pd.MultiIndex.from_arrays([np.asarray(household), pd.DatetimeIndex(date)])
    nxt = pd.MultiIndex.from_arrays([np.asarray(household), pd.DatetimeIndex(date) + pd.Timedelta(days=1)])
    return pd.Series(np.arange(len(key)), index=key).reindex(nxt).fillna(-1).astype(int).to_numpy()


def build_library(pool: Optional[dict] = None, hol: Optional[dict] = None,
                  temps: Optional[tuple] = None) -> SourceLibrary:
    pool = V.source_pool() if pool is None else pool
    hol = V.load_holidays() if hol is None else hol
    pune, delhi, meta = load_era5_v2() if temps is None else temps
    ed = pool["days"]
    d = ed.days[["household", "region", "date", "kwh"]].copy()
    d["day_type"] = V.source_day_types(ed.days, hol)
    d["doy"] = V.doy_2024(d.date)
    z_p = V.temperature_z(pune).reindex(pd.DatetimeIndex(d.date)).to_numpy()
    if np.isnan(z_p).any():
        raise ValueError("source days without a Pune temperature")
    d["z"] = z_p
    delhi = delhi.reindex(V.YEAR_2024)
    if delhi.isna().any():
        raise ValueError("Delhi 2024 temperature incomplete")
    shares = seasonal_shares(ed.days)
    f = seasonal_factor(shares.ratio_delhi_over_pool, shares.pool_mean_daily_kwh)
    return SourceLibrary(
        households=np.array(pool["households"]), days=d.reset_index(drop=True), kw=ed.kw,
        next_row=next_rows(d.household, d.date), z_delhi=V.temperature_z(delhi).to_numpy(),
        delhi_type=V.day_types(V.YEAR_2024, hol["calendars"]["delhi"]), factor=f, shares=shares,
        info={"sources": len(pool["households"]), "source_days": int(len(d)),
              "pune_point": meta["towns"]["pune"]["column"] if meta else None})


def candidate_options(lib: SourceLibrary, household: str, opts: GenOptions) -> np.ndarray:
    """(366, width) source-day rows kept for each 2024 day (padded with -1): the k
    nearest by |z_D - z_P| (temperature matching; every candidate if there are fewer
    than k) or every same-type candidate within the window (temperature-blind).  Raises
    on fewer than K = 5 candidates (run-sheet stop), whatever k."""
    rows_h = np.flatnonzero(lib.days.household.to_numpy() == household)
    typ_h = lib.days.day_type.to_numpy()[rows_h]
    doy_h = lib.days.doy.to_numpy()[rows_h]
    z_h = lib.days.z.to_numpy()[rows_h]
    n_days = len(lib.delhi_type)
    per_day: list[np.ndarray] = [None] * n_days
    for typ in (V.WEEKDAY, V.WEEKEND):
        sel = np.flatnonzero(lib.delhi_type == typ)
        cols = np.flatnonzero(typ_h == typ)
        within = V.calendar_distance(sel, doy_h[cols]) <= V.WINDOW_DAYS
        n_c = within.sum(axis=1)
        if (n_c < V.K).any():                                    # the run-sheet stop is at K = 5
            bad = V.YEAR_2024[sel[n_c < V.K]]
            raise ValueError(f"run-sheet stop: {household} has fewer than K={V.K} {typ} candidates on "
                             f"{len(bad)} days (first {bad[0].date()}, minimum {n_c.min()})")
        if opts.temperature_matching:
            dist = np.where(within, np.abs(lib.z_delhi[sel][:, None] - z_h[cols][None, :]), np.inf)
            order = np.argsort(dist, axis=1, kind="stable")      # ties: earlier row (date)
            for j, s in enumerate(sel):                          # k > candidates (dry-run k = 10, 20): all kept
                per_day[s] = rows_h[cols[order[j, :min(opts.k, n_c[j])]]]
        else:
            for j, s in enumerate(sel):
                per_day[s] = rows_h[cols[np.flatnonzero(within[j])]]
    width = max(len(x) for x in per_day)
    out = np.full((n_days, width), -1, int)
    for s, x in enumerate(per_day):
        out[s, :len(x)] = x
    return out


# --------------------------------------------------------------------------
# Selection
# --------------------------------------------------------------------------

@dataclass
class Selection:
    rows: np.ndarray              # (n_hh, 366) chosen source-day row per household and 2024 day
    by_continuation: np.ndarray   # (n_hh, 366) bool
    options: GenOptions
    info: dict = field(default_factory=dict)


def select_days(lib: SourceLibrary, source: np.ndarray, opts: GenOptions = GenOptions(),
                rng: Optional[np.random.Generator] = None) -> Selection:
    """Selection for simulated households with eMARC sources ``source`` (ids, in household
    order) over the 366 days of 2024.  Households sharing a source are processed together."""
    source = np.asarray(source)
    unknown = set(source.tolist()) - set(lib.households.tolist())
    if unknown:
        raise ValueError(f"sources outside the pool: {sorted(unknown)[:5]}")
    rng = config.rng(STREAM_DAY) if rng is None else rng
    n_hh, n_days = len(source), len(lib.delhi_type)
    u = rng.random((n_hh, n_days))
    rows = np.full((n_hh, n_days), -1, int)
    cont = np.zeros((n_hh, n_days), bool)
    for s in np.unique(source):
        hh = np.flatnonzero(source == s)
        opt = candidate_options(lib, s, opts)
        n_opt = (opt >= 0).sum(axis=1)
        prev = np.full(len(hh), -1, int)
        for d in range(n_days):
            o = opt[d, :n_opt[d]]
            nxt = np.where(prev >= 0, lib.next_row[np.maximum(prev, 0)], -1)
            c = (nxt >= 0) & np.isin(nxt, o)
            pick = o[np.minimum((u[hh, d] * n_opt[d]).astype(int), n_opt[d] - 1)]
            chosen = np.where(c, nxt, pick)
            rows[hh, d] = chosen
            cont[hh, d] = c
            prev = chosen
    sel = Selection(rows, cont, opts)
    sel.info = {"households": n_hh, "sources": int(len(np.unique(source))),
                "temperature_matching": opts.temperature_matching, "calibration": opts.calibration,
                "k": opts.k, "stream": STREAM_DAY,
                "continuation_share": float(cont.mean()),
                "continuation_share_after_day_1": float(cont[:, 1:].mean())}
    return sel


def household_kwh(lib: SourceLibrary, sel: Selection) -> np.ndarray:
    """(n_hh, 366) daily kWh: the selected source day's energy, x f(d) when calibrated."""
    e = lib.days.kwh.to_numpy()[sel.rows]
    return e * lib.factor[None, :] if sel.options.calibration else e


def household_kw_day(lib: SourceLibrary, sel: Selection, day: int) -> np.ndarray:
    """(n_hh, 96) true kW on one 2024 day: the source day's blocks (x f(d))."""
    kw = lib.kw[sel.rows[:, day]]
    return kw * lib.factor[day] if sel.options.calibration else kw


# --------------------------------------------------------------------------
# Source assignment (v1 draw + re-assignment) and household counts (V-a)
# --------------------------------------------------------------------------

def reassign_sources(v1_source: np.ndarray, pool: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Keep each consumer's v1 eMARC source if it is in ``pool``; otherwise draw a new one
    uniformly over the sorted pool ids, continuing ``rng`` (the v1 stream after its draw),
    in consumer order.  ``v1_source``: ids, '' where not assigned (ineligible).
    Returns (v2 source ids, re-assigned mask)."""
    v1 = np.asarray(v1_source, dtype=object)
    pool = np.array(sorted(pool), dtype=object)
    assigned = v1 != ""
    move = assigned & ~np.isin(v1, pool)
    out = v1.copy()
    out[move] = pool[rng.integers(0, len(pool), size=int(move.sum()))]
    return out, move


def assign_sources(m=None, el=None) -> dict:
    """v2 source of every eligible SGCC consumer: the v1 draw (``simulation.assign_shapes``,
    stream ``households.shape``) reproduced, then :func:`reassign_sources` with the same
    generator.  Returns the arrays and counts."""
    from . import emarc
    from . import sgcc
    from .simulation import assign_shapes, calendar_days
    m = sgcc.load_matrix() if m is None else m
    el = sgcc.eligibility(m, calendar_days()) if el is None else el
    lib = emarc.load_library()
    rng = config.rng(STREAM_SHAPE)
    rows = assign_shapes(m, el, lib, rng)
    v1 = np.where(rows >= 0, lib.households[np.maximum(rows, 0)], "").astype(object)
    pool = np.array(V.source_pool()["households"])
    v2, moved = reassign_sources(v1, pool, rng)
    region = dict(zip(lib.households, lib.region))
    return {"matrix": m, "eligibility": el, "v1_source": v1, "v2_source": v2, "reassigned": moved,
            "eligible": int((v1 != "").sum()), "reassigned_total": int(moved.sum()),
            "reassigned_by_v1_region": pd.Series([region.get(x, "?") for x in v1[moved]])
                                         .value_counts().to_dict()}


def expected_series(lib: SourceLibrary, weights: pd.Series, opts: GenOptions) -> np.ndarray:
    """(366, 96) expected pool-average kW: per source and day the mean of the kept
    candidates' blocks (x f(d) if calibrated), averaged over sources with ``weights``."""
    w = weights.reindex(lib.households).fillna(0.0).to_numpy(float)
    if w.sum() <= 0:
        raise ValueError("no weight on the pool")
    w = w / w.sum()
    out = np.zeros((len(lib.delhi_type), lib.kw.shape[1]))
    for s, ws in zip(lib.households, w):
        if ws == 0:
            continue
        opt = candidate_options(lib, s, opts)
        valid = opt >= 0
        k = lib.kw[np.maximum(opt, 0)] * valid[:, :, None]
        out += ws * k.sum(axis=1) / valid.sum(axis=1)[:, None]
    if opts.calibration:
        out *= lib.factor[:, None]
    return out


def counts_from_series(series: np.ndarray) -> dict:
    """V-a: N_bus = round(P_bus / (h_bar x s_design)), h_bar = series mean, s_design = max / h_bar."""
    flat = series.ravel()
    h_bar = float(flat.mean())
    peak = float(flat.max())
    i = int(flat.argmax())
    bus_p = {b: float(v[0].sum()) for b, v in H.lv_phase_loads().items()}
    counts = H.household_counts(bus_p, h_bar, peak / h_bar)
    return {"h_bar_kw": h_bar, "pool_avg_peak_kw": peak, "s_design": peak / h_bar,
            "peak_at": str(V.YEAR_2024[i // series.shape[1]] + pd.Timedelta(minutes=15 * (i % series.shape[1]))),
            "counts": counts, "total": int(sum(counts.values()))}


# --------------------------------------------------------------------------
# Household set (load path: eMARC source days only, no SGCC energy)
# --------------------------------------------------------------------------

def build_households_v2(lib: SourceLibrary, sel: Selection, source: np.ndarray, counts: dict,
                        dts: pd.DataFrame, offline: np.ndarray, sgcc_rows: np.ndarray,
                        consumer_ids: np.ndarray, rng: np.random.Generator,
                        days: pd.DatetimeIndex = V.YEAR_2024,
                        mostly_zero: Optional[np.ndarray] = None) -> H.HouseholdSet:
    """A :class:`households.HouseholdSet` whose load is the selected source days: profiles
    = every source day's mean-1 profile, profile_id = the selected row, true_kwh = that
    day's kWh (x f(d)).  SGCC enters only as identity (``sgcc_rows``, ``consumer_ids``) and
    the offline mask (V-b); placement as v1 (:func:`households.place_households`).
    ``days``: a window inside 2024 (columns of ``sel`` are sliced to it)."""
    n = sum(counts.values())
    if sel.rows.shape[0] != n or len(source) != n:
        raise ValueError(f"{sel.rows.shape[0]} selections / {len(source)} sources for {n} households")
    i0 = (pd.Timestamp(days[0]) - V.YEAR_2024[0]).days
    cols = slice(i0, i0 + len(days))
    off = np.asarray(offline, bool)
    if off.shape != (n, len(days)):
        raise ValueError(f"offline mask {off.shape}, expected {(n, len(days))}")
    place = H.place_households(counts, dts, rng)
    pid = sel.rows[:, cols]
    s = H.HouseholdSet(
        hh_id=H.household_ids(n), sgcc_row=np.asarray(sgcc_rows), consumer_id=np.asarray(consumer_ids),
        bus=place["bus"], dt=place["dt"], dt_index=place["dt_index"], phase=place["phase"],
        qp_ratio=place["qp_ratio"], true_kwh=household_kwh(lib, sel)[:, cols].astype(np.float32),
        offline=off, days=pd.DatetimeIndex(days), profiles=lib.profiles(), profile_id=pid,
        emarc_row=np.searchsorted(lib.households, np.asarray(source)), n_dt=len(dts),
        mostly_zero=(np.zeros(n, bool) if mostly_zero is None else np.asarray(mostly_zero)))
    s.info = {"households": n, "offline_household_days": int(off.sum()),
              "load": "eMARC source days (dataset v2)", **sel.info}
    return s


# --------------------------------------------------------------------------
# Diversity-aware household counts (approved deviation 2026-11-20, our choice of form)
# --------------------------------------------------------------------------
#
# For each DT phase, n solves  n x ADMD(n) = the phase's design load, where ADMD(n) is the
# median over draws of the max over 2024 of the mean load of n households drawn without
# replacement from a generated population (stream ADMD_STREAM, ADMD_DRAWS draws per n).
# ADMD between computed n is interpolated linearly in 1/n [our choice], anchored at
# 1/n = 0 on the expected-series peak per household (the V-a rule's h_bar x s_design), so
# the V-a rule N = P / (h_bar x s_design) is recovered as n -> large.  A DT phase's design
# load = its bus's LV phase P x the DT's share of the bus DT rating (the split that
# households.place_households uses).  Bus N = round(sum of its DT phases' real n)
# [our choice: rounding at bus level, which is the V-a rule when ADMD is flat].

ADMD_STREAM = "diagnosis.admd/v2"
ADMD_DRAWS = 1000
# The first six n are the diagnosis item 2 grid, drawn first so the stream reproduces it;
# the rest extend the grid [our choice] so every DT phase solves by interpolation.
ADMD_NS = (25, 50, 85, 150, 300, 1000, 5, 10, 15, 20, 35, 65, 110, 200, 450, 700, 2000, 4000)


def admd_medians(kw: np.ndarray, rows: np.ndarray, factor: np.ndarray, ns=ADMD_NS,
                 draws: int = ADMD_DRAWS, rng: Optional[np.random.Generator] = None) -> dict:
    """ADMD medians of a generated population.

    ``kw``: (n_source_days, 96) library kW; ``rows``: (n_hh, n_days) selected source rows;
    ``factor``: (n_days,) f(d).  For every n in ``ns`` (in that order) ``draws`` subsets of n
    households are drawn without replacement from ``rng``; each subset's max over the days of
    its mean 15-min load is taken.  Returns {"ns", "calibrated", "uncalibrated"} with the
    median over draws per n (calibrated: loads x f(d); uncalibrated: f = 1, same draws)."""
    from scipy import sparse
    rng = config.rng(ADMD_STREAM) if rng is None else rng
    n_hh, n_days = rows.shape
    ri, ci, val, lab = [], [], [], []
    r = 0
    for k in ns:
        if not 1 <= k <= n_hh:
            raise ValueError(f"n = {k} outside 1..{n_hh}")
        for _ in range(draws):
            idx = rng.choice(n_hh, size=k, replace=False)
            ri.append(np.full(k, r)); ci.append(idx); val.append(np.full(k, 1.0 / k, np.float32))
            r += 1
        lab += [k] * draws
    W = sparse.csr_matrix((np.concatenate(val), (np.concatenate(ri), np.concatenate(ci))),
                          shape=(r, n_hh), dtype=np.float32)
    lab = np.asarray(lab)
    mu = np.full(r, -np.inf); mc = np.full(r, -np.inf)
    kw = np.asarray(kw, np.float32)
    for d in range(n_days):
        m = np.asarray((W @ kw[rows[:, d]]).max(axis=1)).ravel()
        mu = np.maximum(mu, m)
        mc = np.maximum(mc, m * float(factor[d]))
    ns = list(ns)
    return {"ns": ns,
            "calibrated": [float(np.median(mc[lab == k])) for k in ns],
            "uncalibrated": [float(np.median(mu[lab == k])) for k in ns]}


@dataclass(frozen=True)
class ADMDCurve:
    """ADMD(n): linear in 1/n through the computed (n, median) points, anchored at
    ADMD(inf) = ``a_inf``.  No extrapolation below the smallest computed n."""
    ns: tuple
    admd: tuple
    a_inf: float

    def __post_init__(self):
        n = np.asarray(self.ns, float); a = np.asarray(self.admd, float)
        if len(n) == 0 or len(n) != len(a) or len(np.unique(n)) != len(n):
            raise ValueError("ADMD points: need distinct n with one value each")
        if self.a_inf <= 0 or (a <= 0).any():
            raise ValueError("ADMD values must be positive")
        o = np.argsort(n)
        tot = n[o] * a[o]
        if not (np.diff(tot) > 0).all():
            raise ValueError("n x ADMD(n) is not increasing over the computed n")
        object.__setattr__(self, "ns", tuple(n[o])); object.__setattr__(self, "admd", tuple(a[o]))

    def _xy(self):
        # x = 1/n ascending: anchor (0, a_inf), then the points from the largest n down
        n = np.asarray(self.ns)[::-1]; a = np.asarray(self.admd)[::-1]
        return np.r_[0.0, 1.0 / n], np.r_[self.a_inf, a]

    def __call__(self, n) -> np.ndarray:
        n = np.asarray(n, float)
        if (n < self.ns[0]).any():
            raise ValueError(f"n below the smallest computed n ({self.ns[0]:g}); no extrapolation")
        x, y = self._xy()
        return np.interp(1.0 / n, x, y)

    def solve(self, p_kw: float) -> float:
        """Real n with n x ADMD(n) = p_kw (exact on the piecewise form ADMD = alpha + beta / n)."""
        n = np.asarray(self.ns); a = np.asarray(self.admd)
        tot = n * a
        if p_kw < tot[0]:
            raise ValueError(f"design load {p_kw:.3f} kW below n x ADMD at the smallest n "
                             f"({tot[0]:.3f} kW at n = {n[0]:g})")
        i = int(np.searchsorted(tot, p_kw, side="right")) - 1
        if i >= len(n) - 1:          # beyond the largest n: segment to the anchor
            beta = (a[-1] - self.a_inf) * n[-1]
            alpha = self.a_inf
        else:
            beta = (a[i] - a[i + 1]) / (1.0 / n[i] - 1.0 / n[i + 1])
            alpha = a[i] - beta / n[i]
        return float((p_kw - beta) / alpha)


def dt_phase_design_loads(dts: pd.DataFrame, loads: Optional[dict] = None) -> pd.DataFrame:
    """Design load (kW) per DT and LV phase: bus LV phase P (households.lv_phase_loads) x the
    DT's share of its bus's DT rating (the placement split)."""
    loads = H.lv_phase_loads() if loads is None else loads
    out = []
    for bus in sorted(loads):
        p = np.asarray(loads[bus][0], float)
        d = dts[dts.bus == bus]
        if d.empty:
            raise ValueError(f"no DT on bus {bus}")
        share = d.rating_kva.to_numpy(float) / d.rating_kva.sum()
        for name, s in zip(d["name"], share):
            for ph in range(3):
                out.append({"bus": bus, "dt": name, "phase": "abc"[ph], "design_kw": float(p[ph] * s)})
    return pd.DataFrame(out)


def diversity_counts(curve: ADMDCurve, dts: pd.DataFrame, loads: Optional[dict] = None) -> dict:
    """Per DT phase real n solving n x ADMD(n) = design load; bus N = round(sum over its phases)."""
    t = dt_phase_design_loads(dts, loads)
    t["n"] = [curve.solve(p) if p > 0 else 0.0 for p in t.design_kw]
    t["admd_kw"] = [float(curve(n)) if n > 0 else np.nan for n in t.n]
    per_bus = {b: int(round(v)) for b, v in t.groupby("bus").n.sum().items()}
    return {"per_phase": t, "counts": per_bus, "total": int(sum(per_bus.values()))}


def frozen_admd_curve(frozen: Optional[dict] = None) -> Optional[ADMDCurve]:
    """The ADMD curve frozen in config/dataset_v2.yaml (counts.admd) for the frozen calibration
    choice, or None when the frozen count rule is not diversity-aware."""
    frozen = load_frozen() if frozen is None else frozen
    c = frozen["counts"]
    if c.get("rule_id") != "diversity_aware":
        return None
    a = c["admd"]
    key = "calibrated" if frozen["calibration"]["enabled"] else "uncalibrated"
    return ADMDCurve(tuple(a["ns"]), tuple(a[key]), float(a[f"a_inf_{key}"]))
