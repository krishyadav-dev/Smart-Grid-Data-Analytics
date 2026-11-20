"""Dataset v2, step A source checks (Stage 5 run sheet 2.1; user decisions 2026-11-19).

No generation; nothing here touches results/year_2024*/ or any engine.

    python scripts/dataset_v2_sources.py audit       # per-household audit table
    python scripts/dataset_v2_sources.py shortfall   # check 1a: short source-days, nearest fills
    python scripts/dataset_v2_sources.py supplycut   # checks 1b and 1c: simultaneous zero readings
    python scripts/dataset_v2_sources.py kanpur      # check 2: Kanpur Dehat vs Kanpur Nagar ERA5
    python scripts/dataset_v2_sources.py zmatch      # 2026-11-20 item 1: standardised-anomaly matching distances
    python scripts/dataset_v2_sources.py v5          # 2026-11-20 item 2: amended V5, eMARC side (preview, not the bands file)
    python scripts/dataset_v2_sources.py seasonal    # 2026-11-20 item 3: monthly energy shares vs Delhi 2023-24
    python scripts/dataset_v2_sources.py bands       # validation_bands.json (commit A)
    python scripts/dataset_v2_sources.py generator   # step B report: f(d), assignment, provisional V-a counts
    python scripts/dataset_v2_sources.py all

Writes results/layer3_v2/source_checks.json (one key per check) and
results/layer3_v2/emarc_audit.csv.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.data_source import dataset_v2 as V  # noqa: E402

OUT = ROOT / "results" / "layer3_v2"
CHECKS = OUT / "source_checks.json"


def _q(x) -> dict:
    x = np.asarray(x, float)
    if not len(x):
        return {"n": 0}
    p = np.percentile(x, [10, 25, 50, 75, 90])
    return {"n": int(len(x)), "min": float(x.min()), "p10": float(p[0]), "p25": float(p[1]),
            "median": float(p[2]), "p75": float(p[3]), "p90": float(p[4]), "max": float(x.max()),
            "mean": float(x.mean())}


def _save(key: str, value) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = json.loads(CHECKS.read_text(encoding="utf-8")) if CHECKS.exists() else {}
    data[key] = value
    CHECKS.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def _eligible(ed, hol):
    mz = V.mostly_zero(ed.days)
    keep = ed.days.household.map(~mz).to_numpy()
    days = ed.days[keep].reset_index(drop=True)
    return days, ed.kw[keep], mz


# --------------------------------------------------------------------------
def cmd_audit() -> dict:
    ed = V.load_emarc_days()
    hol = V.load_holidays(include_unused=True)   # pre-decision checks: all regions
    a = V.audit(ed, hol)
    OUT.mkdir(parents=True, exist_ok=True)
    a.to_csv(OUT / "emarc_audit.csv")
    by_region = a.groupby("region").agg(
        households=("complete_days", "size"), mostly_zero=("mostly_zero", "sum"),
        complete_days=("complete_days", "sum"), zero_energy_days=("zero_energy_days", "sum"),
        holiday_days=("holiday_days", "sum"), weekday_days=("weekday_days", "sum"),
        weekend_days=("weekend_days", "sum"))
    res = {"info": ed.info, "rule_mostly_zero": "share of complete days with 0 kWh > 0.5 (sgcc.MOSTLY_ZERO_FRACTION)",
           "mostly_zero_households": sorted(a.index[a.mostly_zero]),
           "mostly_zero_detail": a.loc[a.mostly_zero, ["region", "complete_days", "zero_energy_days",
                                                       "zero_energy_share"]].to_dict("index"),
           "eligible_households": int((~a.mostly_zero).sum()),
           "by_region": by_region.to_dict("index"),
           "holiday_note": "holidays folded into the weekend type (user decision 2026-11-19); "
                           "holiday_days counted from config/holidays_v2.yaml category public",
           "table": "results/layer3_v2/emarc_audit.csv"}
    _save("audit", res)
    return res


# --------------------------------------------------------------------------
def cmd_shortfall() -> dict:
    """Check 1a. Short source-day = an eligible source household and a 2024 day with
    fewer than K same-type complete days within +/-30 calendar days (any source year).
    For each, the calendar distances to the K nearest same-type complete days of the
    same household (ties: earlier date first) and their calendar months."""
    ed = V.load_emarc_days()
    hol = V.load_holidays(include_unused=True)   # pre-decision checks: all regions
    days, _, _ = _eligible(ed, hol)
    days = days.assign(day_type=V.source_day_types(days, hol), doy=V.doy_2024(days.date),
                       month=days.date.dt.month)
    t_type = V.day_types(V.YEAR_2024, hol["calendars"]["delhi"])
    t_doy = np.arange(len(V.YEAR_2024))
    rows, fills = [], []
    counts_all = []
    for h, g in days.groupby("household"):
        region = g.region.iloc[0]
        for typ in (V.WEEKDAY, V.WEEKEND):
            gg = g[g.day_type == typ].sort_values("date")
            sel = np.flatnonzero(t_type == typ)
            dist = V.calendar_distance(t_doy[sel], gg.doy.to_numpy())          # (n_target, n_src)
            cnt = (dist <= V.WINDOW_DAYS).sum(axis=1)
            counts_all.append(pd.DataFrame({"household": h, "region": region, "day": sel, "type": typ,
                                            "candidates": cnt}))
            short = np.flatnonzero(cnt < V.K)
            if not len(short):
                continue
            order = np.argsort(dist[short], axis=1, kind="stable")[:, :V.K]  # gg sorted by date
            d5 = np.take_along_axis(dist[short], order, axis=1)
            mon = gg.month.to_numpy()[order]
            for j, s in enumerate(short):
                rows.append({"household": h, "region": region, "day": int(sel[s]), "type": typ,
                             "candidates": int(cnt[s]), "available_same_type": int(len(gg)),
                             **{f"dist_{k + 1}": int(d5[j, k]) for k in range(d5.shape[1])}})
                fills += [{"region": region, "month": int(m), "distance": int(d)}
                          for m, d in zip(mon[j], d5[j])]
    cand = pd.concat(counts_all)
    sd = pd.DataFrame(rows)
    fl = pd.DataFrame(fills)
    sd["month_2024"] = V.YEAR_2024[sd.day].month
    buckets = [0, 30, 45, 60, 90, 120, 183]
    res = {
        "definition": "short = fewer than K = 5 same-type (weekday / weekend incl. holidays) complete days "
                      "of the same household within +/-30 calendar days of the 2024 day of year, any source "
                      "year; distances on the 2024 calendar, circular",
        "eligible_sources": int(days.household.nunique()),
        "short_source_days": int(len(sd)), "sources_with_short_days": int(sd.household.nunique()),
        "source_days_total": int(len(cand)),
        "min_candidates_any": int(cand.candidates.min()),
        "short_by_region": {}, "short_by_month_2024": sd.groupby("month_2024").size().to_dict(),
        "short_with_fewer_than_K_same_type_days_in_total": int((sd.available_same_type < V.K).sum()),
    }
    for region, g in sd.groupby("region"):
        f = fl[fl.region == region]
        far = g[f"dist_{V.K}"]
        res["short_by_region"][region] = {
            "sources": int(g.household.nunique()),
            "sources_in_region": int(days.loc[days.region == region, "household"].nunique()),
            "short_source_days": int(len(g)),
            "short_by_month_2024": g.groupby("month_2024").size().to_dict(),
            "candidates_within_window": _q(g.candidates),
            "distance_kth_nearest": _q(far),
            "distance_all_fills": _q(f.distance),
            "kth_nearest_distance_buckets": {f"({lo},{hi}]": int(((far > lo) & (far <= hi)).sum())
                                             for lo, hi in zip(buckets[:-1], buckets[1:])},
            "fill_share_by_month": {int(m): round(float(v), 4) for m, v in
                                    f.month.value_counts(normalize=True).sort_index().items()},
        }
    _save("check_1a_shortfall", res)
    return res


# --------------------------------------------------------------------------
def cmd_supplycut() -> dict:
    """Checks 1b and 1c. For each region and each 15-min block of each date: among the
    eligible households with a complete day on that date, the share reading exactly
    0 kW.  Reported, no threshold set, nothing removed."""
    ed = V.load_emarc_days()
    hol = V.load_holidays(include_unused=True)   # pre-decision checks: all regions
    days, kw, _ = _eligible(ed, hol)
    zero = kw == 0.0
    res = {"definition": "per region, date and block: n = eligible households with a complete day on that "
                         "date; share = households reading exactly 0 kW / n. 'most' = share > 0.5, "
                         "'all' = share = 1; both shown for n >= 2 and n >= 3 (n = 1 is trivially all). "
                         "Descriptive only: no threshold set, nothing removed",
           "regions": {}}
    for region, idx in days.groupby("region").indices.items():
        d = days.iloc[idx]
        z = zero[idx]
        dates = d.date.to_numpy()
        ud, inv = np.unique(dates, return_inverse=True)
        n = np.bincount(inv, minlength=len(ud)).astype(float)                       # households per date
        nz = np.zeros((len(ud), 96))
        np.add.at(nz, inv, z.astype(float))
        share = nz / n[:, None]
        hh_zero_day = d.kwh.to_numpy() <= 0
        n_zero_day = np.bincount(inv, weights=hh_zero_day.astype(float), minlength=len(ud))
        r = {"households": int(d.household.nunique()), "dates": int(len(ud)),
             "households_per_date": _q(n), "household_days": int(len(d)),
             "blocks": int(share.size),
             "share_zero_per_block": _q(share.ravel()),
             "share_zero_histogram": {f"{lo:.1f}-{hi:.1f}": int(((share.ravel() >= lo) & (
                 (share.ravel() < hi) if hi < 1 else (share.ravel() <= hi))).sum())
                 for lo, hi in zip(np.arange(0, 1, 0.1), np.arange(0.1, 1.01, 0.1))},
             "reading_zero_share_all_blocks": float(z.mean())}
        for nmin in (2, 3):
            ok = (n >= nmin)[:, None] & np.ones((1, 96), bool)
            for name, flag in (("most", share > 0.5), ("all", share >= 1.0)):
                f = flag & ok
                # blocks where every present household has a whole zero-energy day
                whole = f & (n_zero_day == n)[:, None]
                hours = np.nonzero(f)[1] // 4
                # 1c: household-days of the region containing at least one flagged block
                day_flag = f.any(axis=1)
                affected = day_flag[inv]
                blk_per_day = f.sum(axis=1)
                r[f"{name}_zero_n_ge_{nmin}"] = {
                    "blocks": int(f.sum()), "eligible_blocks": int(ok.sum()),
                    "share_of_eligible_blocks": float(f.sum() / max(ok.sum(), 1)),
                    "blocks_on_dates_where_all_present_households_have_a_zero_energy_day": int(whole.sum()),
                    "dates_with_any": int(day_flag.sum()),
                    "flagged_blocks_per_affected_date": _q(blk_per_day[day_flag]),
                    "by_hour_of_day": {int(hh): int(c) for hh, c in
                                       zip(*np.unique(hours, return_counts=True))},
                    "check_1c_household_days_affected": int(affected.sum()),
                    "check_1c_share_of_region_complete_days": float(affected.mean()),
                    "check_1c_affected_excluding_zero_energy_days": float(affected[~hh_zero_day].mean()),
                }
        res["regions"][region] = r
    _save("check_1b_1c_supply_cut", res)
    return res


# --------------------------------------------------------------------------
def cmd_kanpur() -> dict:
    """Check 2: daily mean temperature, Kanpur Dehat vs Kanpur Nagar, over the eMARC window."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("dl", ROOT / "scripts" / "download_era5.py")
    dl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dl)
    daily = pd.read_parquet(dl.V2_DAILY).set_index("date")
    meta = json.loads(dl.V2_META.read_text())
    pts = {"kanpur_dehat_user_point_26.25N_80.00E": "26.25N_80.00E",
           "kanpur_nagar_26.50N_80.25E": "26.50N_80.25E",
           "kanpur_dehat_geonames_nearest_26.50N_80.00E": "26.50N_80.00E"}
    res = {"daily_mean": "mean of the 24 hourly ERA5 t2m values per IST day",
           "towns": {k: meta["towns"][k] for k in ("kanpur_dehat", "kanpur_nagar")}, "comparisons": {}}
    windows = {"emarc_window_2018-01-01_2020-02-29": ("2018-01-01", "2020-02-29"),
               "up_regions_2019-03-24_2020-02-29": ("2019-03-24", "2020-02-29")}
    base = pts["kanpur_nagar_26.50N_80.25E"]
    for name in ("kanpur_dehat_user_point_26.25N_80.00E", "kanpur_dehat_geonames_nearest_26.50N_80.00E"):
        for wname, (a, b) in windows.items():
            d = (daily.loc[a:b, pts[name]] - daily.loc[a:b, base])
            res["comparisons"][f"{name} minus kanpur_nagar | {wname}"] = {
                "days": int(len(d)), "mean_diff_c": float(d.mean()), "mean_abs_diff_c": float(d.abs().mean()),
                "max_abs_diff_c": float(d.abs().max()), "date_of_max": str(d.abs().idxmax().date()),
                "corr": float(np.corrcoef(daily.loc[a:b, pts[name]], daily.loc[a:b, base])[0, 1])}
    _save("check_2_kanpur", res)
    return res


# --------------------------------------------------------------------------
def cmd_diversity() -> dict:
    """Early diversity check (user item 4, 2026-11-19), no temperature, two pools:
    'all_114' (every eligible source) and 'no_shortfall_56' (sources with >= K same-type
    candidates within +/-30 days on every 2024 day).

    V-a counts: N_bus = round(P_bus / (h_bar x s_design)) (households.household_counts).
    Without the temperature-matched selection the pool-average 15-min series is a PROXY:
    on each 2024 day, each source contributes the mean 96-block profile of its candidate
    days (same type within +/-30 days; where fewer than K, its K nearest same-type days),
    sources weighted equally (uniform assignment).  h_bar = the series mean; s_design =
    series max / h_bar, so N depends only on the series peak.  The source-mean h_bar
    (mean over sources of their complete-day mean kWh / 24) is reported alongside.
    """
    from src.data_source import households as H
    ed = V.load_emarc_days()
    hol = V.load_holidays(include_unused=True)   # pre-decision checks: all regions
    days, kw, _ = _eligible(ed, hol)
    days = days.assign(day_type=V.source_day_types(days, hol), doy=V.doy_2024(days.date))
    t_type = V.day_types(V.YEAR_2024, hol["calendars"]["delhi"])
    t_doy = np.arange(len(V.YEAR_2024))
    srcs = sorted(days.household.unique())
    prof = np.zeros((len(srcs), len(t_doy), 96))
    cnt = np.zeros((len(srcs), len(t_doy)), int)
    for i, h in enumerate(srcs):
        idx_h = np.flatnonzero(days.household.to_numpy() == h)
        g = days.iloc[idx_h]
        for typ in (V.WEEKDAY, V.WEEKEND):
            m = (g.day_type == typ).to_numpy()
            rows = idx_h[m]
            sel = np.flatnonzero(t_type == typ)
            dist = V.calendar_distance(t_doy[sel], g.doy.to_numpy()[m])
            within = dist <= V.WINDOW_DAYS
            cnt[i, sel] = within.sum(axis=1)
            nearest = np.argsort(dist, axis=1, kind="stable")[:, :V.K]
            for j, s in enumerate(sel):
                use = np.flatnonzero(within[j]) if within[j].sum() >= V.K else nearest[j]
                prof[i, s] = kw[rows[use]].mean(axis=0)
    short = (cnt < V.K).any(axis=1)
    pools = {"all_114": np.ones(len(srcs), bool), "no_shortfall_56": ~short}
    bus_p = {b: float(v[0].sum()) for b, v in H.lv_phase_loads().items()}
    pinned = H.pinned_household_counts()
    src_mean_kw = days.groupby("household").kwh.mean().reindex(srcs).to_numpy() / 24.0
    res = {"definition": cmd_diversity.__doc__.strip(), "pinned_v1_counts": pinned,
           "pinned_v1_total": int(sum(pinned.values())), "pools": {}}
    for name, mask in pools.items():
        series = prof[mask].mean(axis=0)                       # (366, 96) kW
        flat = series.ravel()
        peak = float(flat.max())
        i = int(flat.argmax())
        h_bar = float(flat.mean())
        s_design = peak / h_bar
        counts = H.household_counts(bus_p, h_bar, s_design)
        total = int(sum(counts.values()))
        c = cnt[mask].ravel()
        res["pools"][name] = {
            "sources": int(mask.sum()),
            "sources_by_region": days[days.household.isin(np.array(srcs)[mask])].groupby("region")
                                     .household.nunique().to_dict(),
            "h_bar_kw_series_mean": h_bar, "h_bar_kw_source_mean": float(src_mean_kw[mask].mean()),
            "pool_avg_peak_kw": peak,
            "peak_at": str(V.YEAR_2024[i // 96] + pd.Timedelta(minutes=15 * (i % 96))),
            "s_design": s_design, "counts": counts, "total_households": total,
            "copies_per_source": total / int(mask.sum()),
            "distinct_candidates_per_source_day": {
                "source_days": int(c.size), "min": int(c.min()), "median": float(np.median(c)),
                "p10": float(np.percentile(c, 10)), "max": int(c.max()),
                "share_below_5": float((c < 5).mean()), "share_below_10": float((c < 10).mean()),
                "share_below_20": float((c < 20).mean())},
        }
    _save("check_4_diversity", res)
    return res


# --------------------------------------------------------------------------
def load_temperatures() -> tuple[pd.Series, pd.Series, dict]:
    """(Pune daily mean t2m by date 2018-01-01..2020-02-29, Delhi 2024 daily mean, meta)."""
    from src.data_source import generator_v2 as G
    return G.load_era5_v2()


def _hhmm(block: int) -> str:
    return f"{block // 4:02d}:{15 * (block % 4):02d}"


def _cut_date_row(r, cb: pd.DataFrame) -> dict:
    """One flagged date: block times (start-end of each run of consecutive blocks) and which count fired."""
    b = cb[(cb.region == r.region) & (cb.date == r.date)].sort_values("block")
    runs, start, prev = [], None, None
    for k in b.block:
        if start is None:
            start = prev = k
        elif k == prev + 1:
            prev = k
        else:
            runs.append((start, prev))
            start = prev = k
    runs.append((start, prev))
    return {"region": r.region, "date": str(pd.Timestamp(r.date).date()), "flagged_blocks": int(len(b)),
            "block_times": [f"{_hhmm(s)}-{_hhmm(e + 1)}" for s, e in runs],
            "blocks_fired_all_households": int(b.fired_all.sum()),
            "blocks_fired_pool_households": int(b.fired_pool.sum()),
            "reporting_all": sorted({int(x) for x in b.reporting_all.dropna()}),
            "reporting_pool": sorted({int(x) for x in b.reporting_pool.dropna()}),
            "pool_complete_days_removed": int(r.complete_days_removed)}


def cmd_pool() -> dict:
    """Items 1-2 of the source-pool decision (2026-11-19): the 56 sources, supply-cut cleaning."""
    p = V.source_pool()
    d = p["days"].days
    c = p["candidates"].candidates
    cb = p["cut_blocks"]
    res = {"decision": "2026-11-19: pool = Pune city 42 + the 14 Pune households with no shortfall; "
                       "Gonda, Kanpur rural (supply-cut signature, checks 1b/1c) and Aurangabad + 11 short "
                       "Pune households (no pre-monsoon coverage, check 1a) excluded",
           "households": p["households"], "by_region": d.groupby("region").household.nunique().to_dict(),
           "excluded_short_pune": p["excluded_short"],
           "cleaning_rule": f"(amended 2026-11-20) a block is flagged if every reporting household reads exactly "
                            f"0 kW with >= {V.CUT_MIN_REPORTING} reporting [our choice], counted EITHER over all the "
                            f"region's mainline households OR over the region's pool households alone; a flagged "
                            f"block marks its date incomplete for every household of that region; reporting = has "
                            f"a reading for the block (complete day or not)",
           "cut_dates": [_cut_date_row(r, cb) for r in p["cut_dates"].itertuples()],
           "complete_days_after_cleaning": int(len(d)),
           "zero_energy_days_after_cleaning": int((d.kwh <= 0).sum()),
           "candidates_after_cleaning": {"min": int(c.min()), "median": float(c.median()),
                                         "share_below_10": float((c < 10).mean()),
                                         "share_below_20": float((c < 20).mean())}}
    _save("pool_56", res)
    return res


def cmd_truncation() -> dict:
    """Item 5: per pool source and 2024 day, is Delhi's daily mean temperature above the
    maximum (or below the minimum) of the source's same-type cleaned candidate days within
    +/-30 days (Pune ERA5 daily mean)?  Shares of source-days by 2024 month."""
    p = V.source_pool()
    hol = V.load_holidays()
    d = p["days"].days
    pune, delhi, meta = load_temperatures()
    t_src = pune.reindex(pd.DatetimeIndex(d.date)).to_numpy()
    if np.isnan(t_src).any():
        raise ValueError("source days without a Pune temperature")
    t_del = delhi.reindex(V.YEAR_2024).to_numpy()
    dtype = V.source_day_types(d, hol)
    doy = V.doy_2024(d.date)
    t_type = V.day_types(V.YEAR_2024, hol["calendars"]["delhi"])
    rows = []
    hh = d.household.to_numpy()
    for h in p["households"]:
        for typ in (V.WEEKDAY, V.WEEKEND):
            m = (hh == h) & (dtype == typ)
            sel = np.flatnonzero(t_type == typ)
            within = V.calendar_distance(sel, doy[m]) <= V.WINDOW_DAYS
            tc = np.where(within, t_src[m][None, :], np.nan)
            lo, hi = np.nanmin(tc, axis=1), np.nanmax(tc, axis=1)
            rows.append(pd.DataFrame({"household": h, "day": sel, "t_delhi": t_del[sel], "cand_min": lo,
                                      "cand_max": hi}))
    r = pd.concat(rows)
    r["month"] = V.YEAR_2024[r.day].month
    r["above"] = r.t_delhi > r.cand_max
    r["below"] = r.t_delhi < r.cand_min
    r["outside"] = r.above | r.below
    r["excess_c"] = np.where(r.above, r.t_delhi - r.cand_max, np.where(r.below, r.t_delhi - r.cand_min, 0.0))
    by = r.groupby("month").agg(source_days=("outside", "size"), share_outside=("outside", "mean"),
                                share_above=("above", "mean"), share_below=("below", "mean"),
                                delhi_mean_c=("t_delhi", "mean"), cand_max_median_c=("cand_max", "median"),
                                cand_min_median_c=("cand_min", "median"))
    ex = r[r.outside].groupby("month").excess_c.agg(lambda s: float(np.median(np.abs(s))))
    by["median_abs_excess_c_when_outside"] = ex
    res = {"definition": cmd_truncation.__doc__.strip(), "pune_point": meta["towns"]["pune"],
           "source_days": int(len(r)), "share_outside": float(r.outside.mean()),
           "share_above": float(r.above.mean()), "share_below": float(r.below.mean()),
           "by_month": {int(k): {kk: (round(float(vv), 4) if pd.notna(vv) else None) for kk, vv in v.items()}
                        for k, v in by.to_dict("index").items()},
           "delhi_days_outside_for_all_sources": int(r.groupby("day").outside.all().sum()),
           "delhi_days_outside_for_any_source": int(r.groupby("day").outside.any().sum())}
    _save("truncation_56", res)
    return res


def cmd_zmatch() -> dict:
    """Item 1 of 2026-11-20: standardised-anomaly matching.  Per pool source, 2024 day d
    and same-type cleaned candidate c within +/-30 days: |z_D(d) - z_P(c)|, z_D on Delhi
    2024, z_P on Pune ERA5 in c's own year (dataset_v2.temperature_z).  Distribution of
    the k-th smallest distance (k = 5) by 2024 month; also the nearest one, and whether
    z_D lies outside the candidates' z range (compare item 5)."""
    p = V.source_pool()
    hol = V.load_holidays()
    d = p["days"].days
    pune, delhi, meta = load_temperatures()
    z_p = V.temperature_z(pune)
    z_d = V.temperature_z(delhi.reindex(V.YEAR_2024))
    z_src = z_p.reindex(pd.DatetimeIndex(d.date)).to_numpy()
    if np.isnan(z_src).any():
        raise ValueError("source days without a Pune z")
    zd = z_d.to_numpy()
    dtype = V.source_day_types(d, hol)
    doy = V.doy_2024(d.date)
    t_type = V.day_types(V.YEAR_2024, hol["calendars"]["delhi"])
    hh = d.household.to_numpy()
    rows = []
    for h in p["households"]:
        for typ in (V.WEEKDAY, V.WEEKEND):
            m = (hh == h) & (dtype == typ)
            sel = np.flatnonzero(t_type == typ)
            within = V.calendar_distance(sel, doy[m]) <= V.WINDOW_DAYS
            dist = np.where(within, np.abs(zd[sel][:, None] - z_src[m][None, :]), np.inf)
            part = np.sort(dist, axis=1)
            if not np.isfinite(part[:, V.K - 1]).all():
                raise ValueError(f"{h} {typ}: fewer than K candidates")
            zc = np.where(within, z_src[m][None, :], np.nan)
            rows.append(pd.DataFrame({"household": h, "day": sel, "kth": part[:, V.K - 1], "first": part[:, 0],
                                      "outside": (zd[sel] > np.nanmax(zc, axis=1)) | (zd[sel] < np.nanmin(zc, axis=1))}))
    r = pd.concat(rows)
    r["month"] = V.YEAR_2024[r.day].month

    def qs(s):
        q = np.percentile(s, [10, 50, 90, 99])
        return {"p10": q[0], "median": q[1], "p90": q[2], "p99": q[3], "max": float(s.max())}
    by = {}
    for mth, g in r.groupby("month"):
        by[int(mth)] = {"source_days": int(len(g)),
                        **{f"kth_{k}": round(float(v), 4) for k, v in qs(g.kth).items()},
                        "first_median": round(float(g["first"].median()), 4),
                        "share_kth_gt_0.5": round(float((g.kth > 0.5).mean()), 4),
                        "share_kth_gt_1.0": round(float((g.kth > 1.0).mean()), 4),
                        "share_zd_outside_candidate_z_range": round(float(g.outside.mean()), 4)}
    res = {"definition": cmd_zmatch.__doc__.strip(),
           "z_rule": V.temperature_z.__doc__.strip(),
           "z_delhi_2024": {"min": round(float(zd.min()), 3), "max": round(float(zd.max()), 3)},
           "z_pune": {"min": round(float(z_p.min()), 3), "max": round(float(z_p.max()), 3)},
           "source_days": int(len(r)), "k": V.K,
           "kth_all": {k: round(float(v), 4) for k, v in qs(r.kth).items()},
           "share_zd_outside_candidate_z_range": round(float(r.outside.mean()), 4),
           "by_month": by}
    _save("zmatch_56", res)
    return res


def cmd_v5() -> dict:
    """Item 2 of 2026-11-20: V5 on the eMARC side (56 cleaned pool sources, Pune ERA5),
    amended (anomaly r) and the original raw-temperature r (reported without a pass rule).
    Statistic and household bootstrap band; NOT the committed bands file."""
    from src.data_source import validation_v2 as S
    p = V.source_pool()
    d = p["days"].days
    pune, _, meta = load_temperatures()
    t = pune.reindex(pd.DatetimeIndex(d.date)).to_numpy()
    out = {}
    for name, vals in (("v5_anomaly_r", S.v5_anomaly_corr(d.household.to_numpy(), d.date, d.kwh.to_numpy(), t)),
                       ("v5_raw_r_no_pass_rule", S.v5_temperature_corr(d.household.to_numpy(), d.kwh.to_numpy(), t))):
        b = S.bootstrap_band(S.values_by_unit(vals))
        out[name] = {**{k: (round(v, 4) if isinstance(v, float) else v) for k, v in b.items()},
                     "band": [round(x, 4) for x in b["band"]],
                     "per_household": _q(vals.dropna())}
    res = {"definition": cmd_v5.__doc__.strip(), "rule": S.v5_anomaly_corr.__doc__.strip(),
           "households": len(p["households"]), "complete_days": int(len(d)), **out}
    _save("v5_emarc_preview", res)
    return res


BANDS = OUT / "validation_bands.json"


def cmd_bands() -> dict:
    """Validation bands V1-V5 (Stage 5 run sheet section 3, decision V-d), eMARC side, over
    the 56 cleaned pool sources, written to results/layer3_v2/validation_bands.json for
    commit A, before any v2 data exists.  V2 as the mean (2026-11-19); V5 as amended
    2026-11-20 (anomaly r, edge days excluded) with the year-swap null and the overlap
    rule; the raw-temperature r reported without a pass rule."""
    from src.data_source import validation_v2 as S
    p = V.source_pool()
    hol = V.load_holidays()
    ed = p["days"]
    d = ed.days
    unit, date, kwh = d.household.to_numpy(), d.date, d.kwh.to_numpy()
    pune, _, meta = load_temperatures()
    t = pune.reindex(pd.DatetimeIndex(d.date)).to_numpy()
    t_null = pune.reindex(V.year_swap_dates(d.date)).to_numpy()
    if np.isnan(t).any() or np.isnan(t_null).any():
        raise ValueError("source days without a Pune temperature")
    edge_ok = S.edge_complete(unit, date)

    def band(vals, stat="median"):
        b = S.bootstrap_band(S.values_by_unit(vals), stat=stat)
        per = vals.value if isinstance(vals, pd.DataFrame) else vals
        return {**b, "per_unit": _q(per.dropna())}

    v1 = band(S.v1_unit_months(unit, date, ed.kw))
    v2 = band(S.v2_zero_share(unit, kwh), stat="mean")
    v3 = band(S.v3_lag1(unit, date, kwh))
    v4 = band(S.v4_weekend_ratio(unit, kwh, V.source_day_types(d, hol), V.WEEKDAY, V.WEEKEND))
    v5 = band(S.v5_anomaly_corr(unit, date, kwh, t))
    v5_null = band(S.v5_anomaly_corr(unit, date, kwh, t_null))
    v5_raw = band(S.v5_temperature_corr(unit, kwh, t))
    overlap = S.bands_overlap(v5["band"], v5_null["band"])
    v5_rule = ("pass rule kept: the real and year-swap null eMARC bands do not overlap" if not overlap else
               "reported WITHOUT a pass rule: the real and year-swap null eMARC bands overlap")
    res = {
        "stage": "Stage 5 dataset v2, commit A (bands fixed before any v2 data is generated)",
        "created": time.strftime("%Y-%m-%d %H:%M"),
        "pass_rule": "the simulated statistic lies inside the eMARC band (closed interval)",
        "simulated_side": "per simulated honest household one value (V1: the median of its household-months); "
                          "the median within each source household, then the median over source households "
                          "(V2: mean at both levels)",
        "bootstrap": {"resamples": S.BOOT_N, "seed": S.BOOT_SEED, "percentiles": list(S.BAND_Q),
                      "unit": "eMARC household, resampled with replacement"},
        "emarc_side": {"sources": len(p["households"]), "households": list(p["households"]),
                       "complete_days": int(len(d)),
                       "window": "2018-01-01..2020-02-29, lockdown 2020-03-01..06-30 excluded",
                       "cleaning": "supply-cut dates removed per region (either count, >= 3 reporting); "
                                   "source_checks.json pool_56",
                       "zero_energy_days": int((kwh <= 0).sum()),
                       "day_types": "weekday / weekend, Maharashtra public holidays folded into weekend"},
        "deviations": {
            "pool": "56 sources (Pune city 42 + 14 Pune with no shortfall), user decision 2026-11-19",
            "V2_mean": "V2 = mean over households (not median), bootstrap and simulated side as means; "
                       "approved deviation, user decision 2026-11-19 (as a median V2 is 0 on the eMARC side)",
            "V5_anomaly": "V5 = r between energy and temperature anomalies (minus the +/-30-day mean over the "
                          "household's own complete days); user decision 2026-11-20",
            "V5_edges": "days whose +/-30-day window is cut off by an edge of the household's series excluded, "
                        "both sides [our choice], user decision 2026-11-20",
            "V5_null_rule": "V5 keeps its pass rule only if the real and year-swap null eMARC bands do not "
                            "overlap; fixed 2026-11-20 before the bands were computed"},
        "V1": {"name": "within-month shape correlation (addendum J1)", "pass_rule": True, **v1},
        "V2": {"name": "share of complete days with zero energy", "pass_rule": True, **v2},
        "V3": {"name": "lag-1 autocorrelation of daily energy (consecutive complete days)", "pass_rule": True, **v3},
        "V4": {"name": "weekend / weekday ratio of mean daily energy", "pass_rule": True, **v4},
        "V5": {"name": "r(daily energy anomaly, temperature anomaly), +/-30-day window, edge days excluded "
                       "(eMARC: Pune ERA5; simulated: Delhi ERA5)",
               "pass_rule": not overlap, "rule_applied": v5_rule,
               "edge_days_excluded": int((~edge_ok).sum()), "days_used": int(edge_ok.sum()), **v5},
        "V5_null_year_swap": {"name": "V5 with the Pune temperature of the same calendar date in another year "
                                      "(2018->2019, 2019->2018, Jan-Feb 2020->2019; 2020-02-29->2019-02-28 "
                                      "[our choice])", "pass_rule": False, **v5_null},
        "V5_raw_r": {"name": "r(daily energy, daily mean temperature), all complete days (original V5)",
                     "pass_rule": False, **v5_raw},
        "V6": {"name": "feeder load-duration-curve shape against Delhi SLDC 2024-25 (v1 shape_validation, "
                       "unchanged)", "note": "partly calibrated: the seasonal calibration uses Delhi 2023-24 "
                                             "monthly energy (user decision 2026-11-20)"},
        "temperature": {"pune_point": meta["towns"]["pune"], "conversion": meta["conversion"]},
    }
    BANDS.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    return {k: ({kk: res[k][kk] for kk in ("statistic", "band", "width", "units", "pass_rule") if kk in res[k]}
                if k.startswith("V") else None) for k in res if k.startswith("V")} | {"V5_rule": v5_rule}


SLDC_MONTHLY = ROOT / "data" / "delhi_sldc_monthly_2023_25.csv"
MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def cmd_seasonal() -> dict:
    """Item 3 of 2026-11-20 (measurement only; the seasonal calibration is NOT adopted):
    per calendar month, the 56 cleaned pool sources' mean daily energy (per household
    over its complete days in that month, all years, then averaged over the households
    with such days) and its share of the 12-month sum; beside it Delhi FY 2023-24
    (Apr 2023 - Mar 2024) SLDC energy (Section 8 chart v): monthly MU, MU per day of the
    month, and the share of the 12-month sum of each.  Ratio = Delhi daily-mean share /
    pool share."""
    from src.data_source import generator_v2 as G
    p = V.source_pool()
    t = G.seasonal_shares(p["days"].days, SLDC_MONTHLY)
    res = {"definition": cmd_seasonal.__doc__.strip(),
           "source_file": str(SLDC_MONTHLY.relative_to(ROOT)),
           "by_month": {int(k): {kk: (round(float(vv), 5) if isinstance(vv, (float, np.floating)) else
                                     (bool(vv) if isinstance(vv, (bool, np.bool_)) else int(vv)))
                                 for kk, vv in v.items()} for k, v in t.to_dict("index").items()},
           "ratio_range": [round(float(t.ratio_delhi_over_pool.min()), 4), round(float(t.ratio_delhi_over_pool.max()), 4)]}
    _save("seasonal_shares_56", res)
    return res


def cmd_generator() -> dict:
    """Step B report (no day selection over the population, no v2 data): the seasonal
    factor f(d) and the calibrated monthly shares it gives; the v2 source assignment of
    the eligible SGCC consumers (v1 draw + re-assignment); the provisional V-a household
    counts from the expected pool-average series, calibrated and uncalibrated, with and
    without temperature matching (primary: both on), beside the pinned v1 counts."""
    from src.data_source import generator_v2 as G
    from src.data_source import households as H
    lib = G.build_library()
    f = lib.factor
    sh = lib.shares
    month = V.YEAR_2024.month.to_numpy()
    e = sh.pool_mean_daily_kwh.to_numpy()[month - 1]
    cal = pd.Series(f * e).groupby(month).mean()
    unc = pd.Series(e).groupby(month).mean()
    fac = {int(m): {"f_mean": round(float(f[month == m].mean()), 4), "f_min": round(float(f[month == m].min()), 4),
                    "f_max": round(float(f[month == m].max()), 4), "r_m": round(float(sh.ratio_delhi_over_pool[m]), 4),
                    "pool_share_uncalibrated": round(float(unc[m] / unc.sum()), 4),
                    "pool_share_calibrated": round(float(cal[m] / cal.sum()), 4),
                    "delhi_2023_24_share": round(float(sh.delhi_share_daily_mean[m]), 4)} for m in range(1, 13)}
    a = G.assign_sources()
    v2 = a["v2_source"]
    w = pd.Series(v2[v2 != ""]).value_counts()
    variants = {}
    for tm in (True, False):
        for cb in (True, False):
            o = G.GenOptions(temperature_matching=tm, calibration=cb)
            c = G.counts_from_series(G.expected_series(lib, w, o))
            variants[f"temperature_matching={tm},calibration={cb}"] = c
    pinned = H.pinned_household_counts()
    prim = variants["temperature_matching=True,calibration=True"]
    res = {"definition": cmd_generator.__doc__.strip(),
           "seasonal_factor": {"rule": G.seasonal_factor.__doc__.strip(),
                               "normalisation_check": round(float((f * e).sum() / e.sum()), 6),
                               "min": round(float(f.min()), 4), "max": round(float(f.max()), 4),
                               "max_day_to_day_step": round(float(np.abs(np.diff(f)).max()), 5),
                               "dec31_to_jan1_step": round(float(abs(f[0] - f[-1])), 5),
                               "by_month": fac},
           "assignment": {"eligible_sgcc_consumers": a["eligible"], "reassigned": a["reassigned_total"],
                          "reassigned_by_v1_region": a["reassigned_by_v1_region"],
                          "sources_used": int(len(w)), "consumers_per_source": _q(w.to_numpy())},
           "v_a_counts_provisional": variants,
           "primary": "temperature_matching=True,calibration=True",
           "pinned_v1_counts": pinned, "pinned_v1_total": int(sum(pinned.values())),
           "primary_minus_pinned": {b: prim["counts"][b] - pinned[b] for b in pinned}}
    _save("step_b_generator", res)
    return res


# --------------------------------------------------------------------------
def _md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def cmd_reports() -> dict:
    """Markdown copies of the audit table and the holiday transcription (results/layer3_v2/)."""
    import yaml
    ed = V.load_emarc_days()
    hol = V.load_holidays(include_unused=True)   # pre-decision checks: all regions
    a = V.audit(ed, hol).reset_index()
    a.insert(1, "excluded", np.where(a.mostly_zero, "mostly zero", ""))
    a["zero_energy_share"] = a.zero_energy_share.round(3)
    a = a.drop(columns="mostly_zero").sort_values(["region", "household"])
    tot = a.groupby("region")[[c for c in a.columns if c not in (
        "household", "excluded", "region", "household_type", "first_day", "last_day", "zero_energy_share")]].sum()
    text = ["# eMARC data audit (dataset v2, Stage 5 run sheet 2.1)", "",
            "All 116 mainline households; complete days (96 blocks), 2018-01-01 .. 2020-02-29, lockdown "
            "2020-03-01 .. 2020-06-30 excluded, zero-energy days included. Day types by the region's calendar "
            "(`config/holidays_v2.yaml`, category public); holidays folded into the weekend type (user decision "
            "2026-11-19). `excluded = mostly zero`: more than half of the complete days have 0 kWh "
            "(sgcc.MOSTLY_ZERO_FRACTION), section 8 item 8. m01..m12 = complete days per calendar month.", "",
            _md_table(a), "", "## Totals by region", "", _md_table(tot.reset_index()), ""]
    (OUT / "emarc_audit.md").write_text("\n".join(text), encoding="utf-8")
    data = yaml.safe_load(open(V.HOLIDAYS_YAML, encoding="utf-8"))
    r = V.holiday_rows()
    r["weekday_check"] = np.where(pd.to_datetime(r.date).dt.day_name() == r.weekday, "ok", "MISMATCH")
    out = ["# Holiday transcription (config/holidays_v2.yaml)", "",
           "Each date read twice independently (readings per source below); weekday_check compares the date "
           "with the weekday printed beside it. Category public = used; executive_order = not used pending the "
           "user's decision. PDF page numbers. Files in docs/References/Holidays/ (local only).", ""]
    for key, src in data["sources"].items():
        rows = r[r.source == key][["n", "date", "name", "weekday", "weekday_check", "page", "category"]]
        out += [f"## {key}", "", f"- File: `{src['file']}`", f"- Document: {src['document']}",
                f"- Reading 1: {src['reading_1']}", f"- Reading 2: {src['reading_2']}",
                f"- Readings agree: {src['readings_agree']}; weekday mismatches: "
                f"{int((rows.weekday_check != 'ok').sum())} of {len(rows)}", "", _md_table(rows), ""]
    out += ["## Anomalies (not resolved silently)", ""] + [f"- **{x['source']}, entry {x['entry']}**: {x['issue']}"
                                                          for x in data["anomalies"]]
    (OUT / "holiday_transcription.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    return {"audit_md": "results/layer3_v2/emarc_audit.md", "holidays_md": "results/layer3_v2/holiday_transcription.md",
            "holiday_entries": int(len(r)), "weekday_mismatches": int((r.weekday_check != "ok").sum())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["audit", "shortfall", "supplycut", "kanpur", "reports", "diversity", "pool", "truncation", "zmatch", "v5", "seasonal", "bands", "generator", "all"])
    args = ap.parse_args(argv)
    cmds = ["audit", "shortfall", "supplycut", "kanpur"] if args.cmd == "all" else [args.cmd]
    for c in cmds:
        t0 = time.perf_counter()
        r = globals()[f"cmd_{c}"]()
        print(f"=== {c} ({time.perf_counter() - t0:.1f} s)")
        print(json.dumps(r, indent=1, default=str)[:20000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
