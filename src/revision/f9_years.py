"""Paper revision F9 (reviewer comment 6): the dataset-v2 load generator and population on another calendar year.

Year-generic copies of the frozen dataset-v2 code where that code hard-codes 2024 (``dataset_v2.YEAR_2024``, the
FY 2023-24 SLDC rows, the 2024 Delhi temperature file).  Each copy is line-for-line the frozen function apart from the
year parameter; ``tests/revision/test_f9_years.py`` checks that on the 2024 inputs every copy gives the frozen output
exactly (arrays and the population fingerprint of the generated 2024 v2 year).  Frozen modules are imported, never
edited (G10).

What changes per year Y (and nothing else):

- Delhi daily temperature (ERA5, native calendar of Y; ``scripts/revision_f9_era5.py``) -> z_D;
- Delhi day types from Y's own DoPT calendar (``config/revision_f9_holidays.yaml``), holidays folded into weekend;
- seasonal factor f(d) by the frozen formula from the 12 calendar months of Y (``data/delhi_sldc_monthly_f9.csv``);
- the day-selection draw, the theft draw: new streams ``revision.f9.<Y>.*``.

Held fixed (the same feeder and the same 5,824 households): network, eMARC source pool (56 Pune households and their
2018-Feb 2020 days), source assignment, SGCC identities and eligibility (2024 mapping), feeder pool, placement, meter
gains, frozen per-bus counts.  The offline mask of Y is the frozen 2024 mask taken at each Y day's month-day position.

Target-day positions: the +/-30-day window is measured on the 2024 month-day ring (366 positions) on which the source
days already sit (``dataset_v2.doy_2024``); a Y day sits at its own month-day position [our choice; identity on 2024].
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

from src.data_source import config
from src.data_source import dataset_v2 as V
from src.data_source import generator_v2 as G
from src.data_source import metering as M
from src.data_source import sgcc
from src.data_source import simulation as S
from src.data_source.feeder_model import build_network

logger = logging.getLogger(__name__)

ROOT = config.PROJECT_ROOT
YEARS = (2023, 2022, 2019)                   # the year rule's first three qualifying years, in the rule's order
HOLIDAYS_F9 = ROOT / "config" / "revision_f9_holidays.yaml"
SLDC_F9 = ROOT / "data" / "delhi_sldc_monthly_f9.csv"
ERA5_F9 = ROOT / "data" / "era5_years_f9"
FROZEN_STREAMS = {"day": G.STREAM_DAY, "theft_pick": "theft.pick/v2", "theft_attack": "theft.attack/v2"}


def streams(year: int) -> dict:
    """New named streams of year Y (never used before; tests/revision/test_f9_years.py::test_streams_new)."""
    p = f"revision.f9.{year}"
    return {"day": f"{p}.day", "theft_pick": f"{p}.theft.pick", "theft_attack": f"{p}.theft.attack",
            "faults": f"{p}.faults.events", "fault_boot": f"{p}.faults.zone_boot",
            "theft_boot": f"{p}.theft.boot", "thermal_boot": f"{p}.thermal.boot"}


def year_days(year: int) -> pd.DatetimeIndex:
    return pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")


def target_doy(days: pd.DatetimeIndex) -> np.ndarray:
    """Position of each target day on the 2024 month-day ring (0..365); identity for 2024."""
    return V.doy_2024(days)


# --------------------------------------------------------------------------
# Year inputs
# --------------------------------------------------------------------------

def delhi_holidays(year: int) -> set:
    """Delhi holidays of year Y (2024: the frozen file; else config/revision_f9_holidays.yaml)."""
    if year == 2024:
        return V.load_holidays()["calendars"]["delhi"]
    import yaml
    d = yaml.safe_load(HOLIDAYS_F9.read_text(encoding="utf-8"))
    rows = d["holidays"][f"delhi_{year}"]
    return {pd.Timestamp(r["date"]) for r in rows if r["category"] == "public"}


def delhi_daily_temp(year: int) -> pd.Series:
    """Delhi daily mean t2m (IST days) of year Y, indexed by date."""
    if year == 2024:
        return G.load_era5_v2()[1]
    s = pd.read_parquet(ERA5_F9 / f"era5_t2m_delhi_{year}_daily_ist.parquet").set_index("date").t2m_mean_c
    s.index = pd.DatetimeIndex(s.index)
    return s.rename("t2m_c")


def ambient_15min(year: int) -> pd.Series:
    """15-min IST ambient of year Y (the thermal model's input), indexed by timestamp."""
    if year == 2024:
        df = pd.read_parquet(ROOT / "data" / "era5" / "era5_t2m_delhi_2024_ist_15min.parquet")
    else:
        df = pd.read_parquet(ERA5_F9 / f"era5_t2m_delhi_{year}_ist_15min.parquet")
    return pd.Series(df.t2m_c.to_numpy(float), index=pd.DatetimeIndex(df.timestamp), name="t2m_c")


def sldc_rows(year: int) -> pd.DataFrame:
    """The 12 monthly SLDC energy rows behind year Y's seasonal factor: columns month (Jan..Dec), calendar_year,
    value (MU), reading_2.  2024: the frozen FY 2023-24 rows (generator_v2.seasonal_shares' selection)."""
    if year == 2024:
        s = pd.read_csv(G.SLDC_MONTHLY_CSV, comment="#")
        s = s[(s.quantity == "energy_mu") & (s.fy == "2023-24")].copy()
    else:
        s = pd.read_csv(SLDC_F9, comment="#")
        s = s[s.calendar_year == year].rename(columns={"value_mu": "value"}).copy()
    if len(s) != 12 or sorted(s.month) != sorted(G.MONTH_ABBR):
        raise ValueError(f"expected 12 SLDC energy months for {year}")
    return s[["month", "calendar_year", "value", "reading_2"]].reset_index(drop=True)


# --------------------------------------------------------------------------
# Year-generic copies of generator_v2 (frozen body; year parameter only)
# --------------------------------------------------------------------------

def seasonal_shares_y(pool_days: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """generator_v2.seasonal_shares with the 12 SLDC rows passed in (frozen: the FY 2023-24 rows)."""
    d = pool_days.assign(month=pool_days.date.dt.month)
    hm = d.groupby(["household", "month"]).kwh.mean()
    pool = hm.groupby("month").agg(["mean", "size"])
    s = rows.copy()
    if len(s) != 12:
        raise ValueError("expected 12 energy months")
    s["month"] = s.month.map({m: i + 1 for i, m in enumerate(G.MONTH_ABBR)})
    s["days_in_month"] = [pd.Period(f"{y}-{m:02d}").days_in_month for y, m in zip(s.calendar_year, s.month)]
    s["mu_per_day"] = s.value / s.days_in_month
    s = s.set_index("month").sort_index()
    t = pd.DataFrame({"pool_households": pool["size"], "pool_mean_daily_kwh": pool["mean"]})
    if list(t.index) != list(range(1, 13)):
        raise ValueError("the pool lacks a calendar month")
    t["pool_share"] = t.pool_mean_daily_kwh / t.pool_mean_daily_kwh.sum()
    t["delhi_mu"] = s.value
    t["delhi_calendar_year"] = s.calendar_year
    t["delhi_mu_per_day"] = s.mu_per_day
    t["delhi_share_daily_mean"] = s.mu_per_day / s.mu_per_day.sum()
    t["delhi_share_monthly_total"] = s.value / s.value.sum()
    t["ratio_delhi_over_pool"] = t.delhi_share_daily_mean / t.pool_share
    t["overprinted_label"] = s.reading_2.eq("overprinted")
    return t


def build_library_y(year: int, pool: Optional[dict] = None, hol: Optional[dict] = None,
                    pune: Optional[pd.Series] = None, meta: Optional[dict] = None,
                    delhi: Optional[pd.Series] = None, delhi_hol: Optional[set] = None,
                    rows: Optional[pd.DataFrame] = None) -> G.SourceLibrary:
    """generator_v2.build_library on year Y's calendar, Delhi temperature, Delhi holidays and SLDC rows."""
    days_y = year_days(year)
    pool = V.source_pool() if pool is None else pool
    hol = V.load_holidays() if hol is None else hol                  # source-day (Maharashtra) calendars, frozen
    if pune is None:
        pune, _, meta = G.load_era5_v2()
    delhi = delhi_daily_temp(year) if delhi is None else delhi
    delhi_hol = delhi_holidays(year) if delhi_hol is None else delhi_hol
    rows = sldc_rows(year) if rows is None else rows
    ed = pool["days"]
    d = ed.days[["household", "region", "date", "kwh"]].copy()
    d["day_type"] = V.source_day_types(ed.days, hol)
    d["doy"] = V.doy_2024(d.date)
    z_p = V.temperature_z(pune).reindex(pd.DatetimeIndex(d.date)).to_numpy()
    if np.isnan(z_p).any():
        raise ValueError("source days without a Pune temperature")
    d["z"] = z_p
    delhi = delhi.reindex(days_y)
    if delhi.isna().any():
        raise ValueError(f"Delhi {year} temperature incomplete")
    shares = seasonal_shares_y(ed.days, rows)
    f = G.seasonal_factor(shares.ratio_delhi_over_pool, shares.pool_mean_daily_kwh, days_y)
    return G.SourceLibrary(
        households=np.array(pool["households"]), days=d.reset_index(drop=True), kw=ed.kw,
        next_row=G.next_rows(d.household, d.date), z_delhi=V.temperature_z(delhi).to_numpy(),
        delhi_type=V.day_types(days_y, delhi_hol), factor=f, shares=shares,
        info={"sources": len(pool["households"]), "source_days": int(len(d)),
              "pune_point": meta["towns"]["pune"]["column"] if meta else None, "year": year})


def candidate_options_y(lib: G.SourceLibrary, household: str, opts: G.GenOptions,
                        tdoy: np.ndarray) -> np.ndarray:
    """generator_v2.candidate_options with the target days at their 2024 month-day positions ``tdoy``
    (frozen: positions 0..365 of 2024, i.e. tdoy = arange(366))."""
    rows_h = np.flatnonzero(lib.days.household.to_numpy() == household)
    typ_h = lib.days.day_type.to_numpy()[rows_h]
    doy_h = lib.days.doy.to_numpy()[rows_h]
    z_h = lib.days.z.to_numpy()[rows_h]
    n_days = len(lib.delhi_type)
    if len(tdoy) != n_days:
        raise ValueError("target positions and library days differ in length")
    per_day: list[np.ndarray] = [None] * n_days
    for typ in (V.WEEKDAY, V.WEEKEND):
        sel = np.flatnonzero(lib.delhi_type == typ)
        cols = np.flatnonzero(typ_h == typ)
        within = V.calendar_distance(tdoy[sel], doy_h[cols]) <= V.WINDOW_DAYS
        n_c = within.sum(axis=1)
        if (n_c < V.K).any():                                    # the run-sheet stop is at K = 5
            raise ValueError(f"run-sheet stop: {household} has fewer than K={V.K} {typ} candidates on "
                             f"{int((n_c < V.K).sum())} days (first position {tdoy[sel[n_c < V.K]][0]}, "
                             f"minimum {n_c.min()})")
        if opts.temperature_matching:
            dist = np.where(within, np.abs(lib.z_delhi[sel][:, None] - z_h[cols][None, :]), np.inf)
            order = np.argsort(dist, axis=1, kind="stable")      # ties: earlier row (date)
            for j, s in enumerate(sel):
                per_day[s] = rows_h[cols[order[j, :min(opts.k, n_c[j])]]]
        else:
            for j, s in enumerate(sel):
                per_day[s] = rows_h[cols[np.flatnonzero(within[j])]]
    width = max(len(x) for x in per_day)
    out = np.full((n_days, width), -1, int)
    for s, x in enumerate(per_day):
        out[s, :len(x)] = x
    return out


def min_candidates(lib: G.SourceLibrary, tdoy: np.ndarray) -> dict:
    """Run-sheet stop check before any power flow: per source, the minimum number of same-type candidates within the
    window over the year's days (the stop is at K = 5)."""
    out = {}
    for h in lib.households:
        rows_h = np.flatnonzero(lib.days.household.to_numpy() == h)
        typ_h = lib.days.day_type.to_numpy()[rows_h]
        doy_h = lib.days.doy.to_numpy()[rows_h]
        m = {}
        for typ in (V.WEEKDAY, V.WEEKEND):
            sel = np.flatnonzero(lib.delhi_type == typ)
            cols = np.flatnonzero(typ_h == typ)
            m[typ] = int((V.calendar_distance(tdoy[sel], doy_h[cols]) <= V.WINDOW_DAYS).sum(axis=1).min())
        out[str(h)] = m
    return out


def select_days_y(lib: G.SourceLibrary, source: np.ndarray, opts: G.GenOptions, rng: np.random.Generator,
                  tdoy: np.ndarray) -> G.Selection:
    """generator_v2.select_days with candidate_options_y (frozen body)."""
    source = np.asarray(source)
    unknown = set(source.tolist()) - set(lib.households.tolist())
    if unknown:
        raise ValueError(f"sources outside the pool: {sorted(unknown)[:5]}")
    n_hh, n_days = len(source), len(lib.delhi_type)
    u = rng.random((n_hh, n_days))
    rows = np.full((n_hh, n_days), -1, int)
    cont = np.zeros((n_hh, n_days), bool)
    for s in np.unique(source):
        hh = np.flatnonzero(source == s)
        opt = candidate_options_y(lib, s, opts, tdoy)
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
    sel = G.Selection(rows, cont, opts)
    sel.info = {"households": n_hh, "sources": int(len(np.unique(source))),
                "temperature_matching": opts.temperature_matching, "calibration": opts.calibration,
                "k": opts.k, "continuation_share": float(cont.mean()),
                "continuation_share_after_day_1": float(cont[:, 1:].mean())}
    return sel


def build_households_y(lib: G.SourceLibrary, sel: G.Selection, source: np.ndarray, counts: dict,
                       dts: pd.DataFrame, offline: np.ndarray, sgcc_rows: np.ndarray, consumer_ids: np.ndarray,
                       rng: np.random.Generator, days: pd.DatetimeIndex, days_y: pd.DatetimeIndex,
                       mostly_zero: Optional[np.ndarray] = None):
    """generator_v2.build_households_v2 with the window inside year Y (frozen: inside 2024)."""
    from src.data_source import households as H
    n = sum(counts.values())
    if sel.rows.shape[0] != n or len(source) != n:
        raise ValueError(f"{sel.rows.shape[0]} selections / {len(source)} sources for {n} households")
    i0 = (pd.Timestamp(days[0]) - days_y[0]).days
    cols = slice(i0, i0 + len(days))
    off = np.asarray(offline, bool)
    if off.shape != (n, len(days)):
        raise ValueError(f"offline mask {off.shape}, expected {(n, len(days))}")
    place = H.place_households(counts, dts, rng)
    pid = sel.rows[:, cols]
    s = H.HouseholdSet(
        hh_id=H.household_ids(n), sgcc_row=np.asarray(sgcc_rows), consumer_id=np.asarray(consumer_ids),
        bus=place["bus"], dt=place["dt"], dt_index=place["dt_index"], phase=place["phase"],
        qp_ratio=place["qp_ratio"], true_kwh=G.household_kwh(lib, sel)[:, cols].astype(np.float32),
        offline=off, days=pd.DatetimeIndex(days), profiles=lib.profiles(), profile_id=pid,
        emarc_row=np.searchsorted(lib.households, np.asarray(source)), n_dt=len(dts),
        mostly_zero=(np.zeros(n, bool) if mostly_zero is None else np.asarray(mostly_zero)))
    s.info = {"households": n, "offline_household_days": int(off.sum()),
              "load": "eMARC source days (dataset v2)", **sel.info}
    return s


# --------------------------------------------------------------------------
# Population of year Y (simulation_v2.build_population_v2, year-generic)
# --------------------------------------------------------------------------

def build_population_y(year: int, start=None, end=None, net=None, matrix=None,
                       lib: Optional[G.SourceLibrary] = None, stream_names: Optional[dict] = None) -> S.Population:
    """simulation_v2.build_population_v2 on year Y.  ``stream_names``: day / theft_pick / theft_attack streams
    (default: year Y's new F9 streams; the frozen names reproduce the 2024 population).  Counts: the frozen per-bus
    counts; for 2024 the frozen recomputation and ADMD-anchor checks run as in build_population_v2."""
    frozen = G.load_frozen()
    opts = G.frozen_options()
    st = streams(year) if stream_names is None else stream_names
    days_y = year_days(year)
    start = f"{year}-01-01" if start is None else start
    end = f"{year}-12-31 23:45" if end is None else end
    net = build_network("B") if net is None else net
    days = S.simulated_days(start, end)
    if days[0] < days_y[0] or days[-1] > days_y[-1]:
        raise ValueError(f"window {days[0].date()}..{days[-1].date()} outside {year}")
    year_2024 = S.calendar_days()                       # frozen SGCC mapping: identities and eligibility as 2024
    m = sgcc.load_matrix() if matrix is None else matrix
    el = sgcc.eligibility(m, year_2024)
    lib = build_library_y(year) if lib is None else lib
    if len(lib.delhi_type) != len(days_y):
        raise ValueError("library built for another year")
    a = G.assign_sources(m, el)
    v2 = a["v2_source"]
    counts = {str(b): int(n) for b, n in frozen["counts"]["per_bus"].items()}
    cnt = None
    if year == 2024:                                    # the frozen recomputation and checks (reproduction path)
        weights = pd.Series(v2[v2 != ""]).value_counts()
        cnt = G.counts_from_series(G.expected_series(lib, weights, opts))
        curve = G.frozen_admd_curve(frozen)
        if abs(curve.a_inf - cnt["pool_avg_peak_kw"]) > 1e-6:
            raise ValueError(f"frozen ADMD anchor {curve.a_inf} != expected-series peak {cnt['pool_avg_peak_kw']}")
        div = G.diversity_counts(curve, net["dts"])
        if div["counts"] != counts:
            raise ValueError(f"recomputed counts {div['counts']} differ from the frozen {counts}")
    n = sum(counts.values())
    pools = sgcc.build_pools(m, el, n, config.rng("sgcc.feeder_pool"), config.rng("sgcc.detector_split"))
    src = np.asarray(v2[pools.feeder]).astype(str)
    tdoy = target_doy(days_y)
    sel = select_days_y(lib, src, opts, config.rng(st["day"]), tdoy)
    sel.info["stream"] = st["day"]
    daily = sgcc.feeder_preprocess(m.kwh[pools.feeder])[:, el.window_cols]
    if daily.shape[1] != len(year_2024):
        raise ValueError(f"{daily.shape[1]} SGCC day columns for {len(year_2024)} days")
    offline_year = np.isnan(daily)[:, tdoy]             # Y day -> its 2024 month-day column (identity on 2024)
    i0 = (days[0] - days_y[0]).days
    offline = offline_year[:, i0:i0 + len(days)]
    hh = build_households_y(lib, sel, src, counts, net["dts"], offline, pools.feeder, m.consumer_id[pools.feeder],
                            config.rng("households.placement"), days=days, days_y=days_y,
                            mostly_zero=np.zeros(n, bool))
    theft = M.assign_theft(hh, m.theft_prevalence, config.rng(st["theft_pick"]), config.rng(st["theft_attack"]))
    g_hh = M.meter_gains(n, M.CLASS_HOUSEHOLD, config.rng("meters.household"))
    g_dt = M.meter_gains(len(net["dts"]), M.CLASS_DT, config.rng("meters.dt"))
    g_fh = float(M.meter_gains(1, M.CLASS_FEEDER_HEAD, config.rng("meters.feeder_head"))[0])
    info = {
        "dataset": "v2 generator on year %d (paper revision F9)" % year, "year": year,
        "frozen_config": "config/dataset_v2.yaml", "rule": frozen["selection"]["rule"],
        "options": {"temperature_matching": opts.temperature_matching, "calibration": opts.calibration, "k": opts.k},
        "counts": counts, "households": n, "counts_source": "frozen per-bus counts, config/dataset_v2.yaml",
        "eligibility": el.report,
        "emarc": {"source": "Prayas (Energy Group) eMARC, doi:10.7910/DVN/YJ5SP1, CC0 1.0; 56-source pool",
                  "median_daily_kwh_by_region": lib.days.groupby("region").kwh.median().round(4).to_dict(),
                  "median_daily_kwh_all": float(lib.days.kwh.median()), **lib.info},
        "expected_series_checks": None if cnt is None else {"h_bar_kw": cnt["h_bar_kw"],
                                                             "pool_avg_peak_kw": cnt["pool_avg_peak_kw"]},
        "feeder_sources": {"sources": int(len(np.unique(src)))},
        "theft_prevalence_p": m.theft_prevalence, "thieves": int(theft.thief.sum()),
        "selection": sel.info, "households_info": hh.info,
        "streams": {"day": st["day"], "theft_pick": st["theft_pick"], "theft_attack": st["theft_attack"],
                    "frozen_kept": ["households.shape", "households.placement", "sgcc.feeder_pool",
                                    "sgcc.detector_split", "meters.household", "meters.dt", "meters.feeder_head"]},
        "seasonal_factor": {"min": float(lib.factor.min()), "max": float(lib.factor.max()),
                            "sldc_calendar_years": sorted({int(x) for x in lib.shares.delhi_calendar_year})},
        "delhi_holidays_weekdays": int(((lib.delhi_type == V.WEEKEND) & (days_y.dayofweek < 5)).sum()),
        "weekend_days": int((lib.delhi_type == V.WEEKEND).sum()),
        "offline_mask_rule": "frozen 2024 SGCC offline mask at each day's 2024 month-day position",
        "seed": config.MASTER_SEED,
    }
    h_bar = cnt["h_bar_kw"] if cnt else float("nan")
    s_design = cnt["s_design"] if cnt else float("nan")
    pop = S.Population(net, days, m, el, h_bar, s_design, counts, pools, hh, theft, g_hh, g_dt, g_fh, info)
    pop.selection = sel
    pop.library = lib
    pop.sources = src
    pop.year_days = days_y
    return pop


def selection_table_y(pop: S.Population) -> pd.DataFrame:
    """simulation_v2.selection_table on the population's year."""
    sel, lib = pop.selection, pop.library
    n, T = sel.rows.shape
    d = lib.days
    return pd.DataFrame({
        "household": np.repeat(pop.hh.hh_id, T),
        "source": np.repeat(pop.sources, T),
        "date": np.tile(np.asarray(pop.year_days), n),
        "source_date": d.date.to_numpy()[sel.rows.ravel()],
        "source_row": sel.rows.ravel().astype(np.int32),
        "by_continuation": sel.by_continuation.ravel(),
        "factor": np.tile(lib.factor, n).astype(np.float32),
    })


@dataclass
class YearPaths:
    """Every folder an F9 year writes (never a 2024 or v1 folder)."""
    year: int
    root: object = None
    rev: object = None
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        from pathlib import Path
        self.root = Path(self.root) if self.root else ROOT / "results" / f"year_{self.year}_f9"
        self.rev = Path(self.rev) if self.rev else ROOT / "results" / "revision" / "f9" / str(self.year)

    @property
    def sealed(self):
        return self.root / "sealed"

    @property
    def markers(self):
        return self.root / "markers"
