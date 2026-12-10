"""Dataset v2 sources (Stage 5 run sheet 2.1): holiday file, day types, calendar distance,
mostly-zero rule.  The eMARC-backed test is skipped when data/emarc is absent."""

import numpy as np
import pandas as pd
import pytest

from src.data_source import config
from src.data_source import dataset_v2 as V


def test_holiday_weekdays():
    """Every transcribed date falls on the weekday printed beside it in the notification."""
    r = V.holiday_rows()
    actual = pd.to_datetime(r.date).dt.day_name()
    bad = r[actual != r.weekday]
    assert bad.empty, bad[["source", "n", "date", "weekday"]].to_string()
    assert set(r.weekday) <= set(V.WEEKDAY_NAMES)


def test_holiday_years_and_counts():
    r = V.holiday_rows()
    year = pd.to_datetime(r.date).dt.year
    assert (year == r.source.str[-4:].astype(int)).all()
    n = r[r.category == "public"].groupby("source").size().to_dict()
    assert n == {"delhi_2024": 17, "maharashtra_2018": 24, "maharashtra_2019": 24,
                 "maharashtra_2020": 24, "uttar_pradesh_2019": 23, "uttar_pradesh_2020": 24}
    assert not r.duplicated(["source", "date"]).any()


def test_regions_map_to_calendars():
    allh = V.load_holidays(include_unused=True)
    assert set(allh["regions"]) == {"Pune city", "Pune", "Aurangabad", "Gonda", "Kanpur rural"}
    assert set(allh["regions"].values()) | {allh["simulated"]} == set(allh["calendars"])
    used = V.load_holidays()            # UP lists marked used: false (source pool, 2026-11-19)
    assert set(used["calendars"]) == {"delhi", "maharashtra"}
    assert set(used["regions"]) == {"Pune city", "Pune", "Aurangabad"}
    assert set(V.POOL_REGIONS) <= set(used["regions"])


def _blocks(rows):
    return pd.DataFrame(rows, columns=["household", "region", "date", "block", "kw"]).assign(
        date=lambda x: pd.to_datetime(x.date))


def test_supply_cut_needs_every_reporting_household_at_zero_and_three_reporting():
    rows = []
    for h in ("a", "b", "c"):                       # 3 reporting, all zero at block 5 -> cut
        rows += [(h, "Pune", "2019-01-01", 5, 0.0), (h, "Pune", "2019-01-01", 6, 0.1)]
    rows += [("a", "Pune", "2019-01-02", 5, 0.0), ("b", "Pune", "2019-01-02", 5, 0.0)]   # only 2 reporting
    for h in ("a", "b", "c"):                       # one household non-zero -> no cut
        rows.append((h, "Pune", "2019-01-03", 7, 0.0 if h != "c" else 0.2))
    for h in ("x", "y", "z"):                       # other region, not in the pool regions
        rows.append((h, "Gonda", "2019-01-01", 5, 0.0))
    cut = V.supply_cut_blocks(_blocks(rows))
    assert list(zip(cut.region, cut.date.dt.strftime("%Y-%m-%d"), cut.block)) == [("Pune", "2019-01-01", 5)]
    assert V.supply_cut_blocks(_blocks(rows), min_reporting=2).shape[0] == 2


def test_supply_cut_either_count_fires():
    rows = []
    for h in ("p1", "p2", "p3"):                    # pool households all zero
        rows.append((h, "Pune", "2019-02-01", 10, 0.0))
    rows.append(("x", "Pune", "2019-02-01", 10, 0.5))  # a non-pool household is not -> only the pool count
    for h in ("p1", "p2", "x", "y"):                # 4 reporting all zero, only 2 pool -> only the all count
        rows.append((h, "Pune", "2019-02-02", 20, 0.0))
    cut = V.supply_cut_blocks_either(_blocks(rows), {"p1", "p2", "p3"})
    got = {(d.strftime("%Y-%m-%d"), int(b)): (bool(a), bool(p))
           for d, b, a, p in zip(cut.date, cut.block, cut.fired_all, cut.fired_pool)}
    assert got == {("2019-02-01", 10): (False, True), ("2019-02-02", 20): (True, False)}


def test_clean_supply_cuts_removes_the_date_for_every_household_of_the_region():
    days = pd.DataFrame({"household": ["a", "b", "c", "a"], "deployment_id": ["d"] * 4,
                         "region": ["Pune", "Pune", "Pune city", "Pune"], "household_type": ["x"] * 4,
                         "date": pd.to_datetime(["2019-01-01", "2019-01-01", "2019-01-01", "2019-01-02"]),
                         "kwh": [1.0, 2.0, 3.0, 4.0]})
    ed = V.EmarcDays(days, np.arange(4 * 96, dtype=float).reshape(4, 96), {})
    cut = pd.DataFrame({"region": ["Pune"], "date": pd.to_datetime(["2019-01-01"]), "block": [5],
                        "reporting": [3], "zero": [3]})
    cleaned, dates = V.clean_supply_cuts(ed, cut)
    assert list(cleaned.days.kwh) == [3.0, 4.0]          # Pune city keeps 2019-01-01
    assert np.array_equal(cleaned.kw, ed.kw[[2, 3]])
    assert int(dates.complete_days_removed.iloc[0]) == 2


def test_day_types_fold_holidays_into_weekend():
    hol = V.load_holidays()["calendars"]["delhi"]
    t = V.day_types(V.YEAR_2024, hol)
    s = pd.Series(t, index=V.YEAR_2024)
    assert s["2024-01-26"] == V.WEEKEND          # Republic Day, Friday
    assert s["2024-01-25"] == V.WEEKDAY          # Thursday
    assert s["2024-01-27"] == V.WEEKEND          # Saturday
    assert set(t) == {V.WEEKDAY, V.WEEKEND}
    weekend = (V.YEAR_2024.dayofweek >= 5).sum()
    on_weekdays = sum(pd.Timestamp(d).dayofweek < 5 for d in hol)
    assert (t == V.WEEKEND).sum() == weekend + on_weekdays


def test_calendar_distance_circular_and_leap():
    doy = V.doy_2024(pd.to_datetime(["2019-12-31", "2018-01-01", "2020-02-29", "2019-03-01"]))
    assert list(doy) == [365, 0, 59, 60]
    d = V.calendar_distance(np.array([0]), doy)
    assert list(d[0]) == [1, 0, 59, 60]
    assert V.calendar_distance(np.array([200]), np.array([17])).item() == 183


def test_temperature_z_window_within_own_year():
    idx = pd.date_range("2018-12-01", "2019-01-31", freq="D")
    rng = np.random.default_rng(11)
    t = pd.Series(rng.normal(20, 3, len(idx)), index=idx)
    z = V.temperature_z(t, window=30)
    for d in ("2018-12-31", "2019-01-01", "2018-12-15"):
        d = pd.Timestamp(d)
        w = t[(t.index.year == d.year) & (abs((t.index - d).days) <= 30)]
        assert z[d] == pytest.approx((t[d] - w.mean()) / w.std(ddof=1))
    assert len(t[(t.index.year == 2018)]) == 31                  # 2018-12-31 sees December only
    jump = pd.Series(np.where(idx.year == 2018, 0.0, 100.0) + rng.normal(0, 1, len(idx)), index=idx)
    assert abs(V.temperature_z(jump)).max() < 4                  # the step between years never enters a window


def test_mostly_zero_rule_matches_sgcc():
    days = pd.DataFrame({"household": ["a"] * 4 + ["b"] * 4,
                         "kwh": [0, 0, 0, 1.0, 0, 0, 1.0, 1.0]})
    mz = V.mostly_zero(days)
    assert bool(mz["a"]) and not bool(mz["b"])     # 0.75 > 0.5; 0.5 is not > 0.5


@pytest.mark.skipif(not (config.EMARC_DIR / "eMARC load blocks.csv").exists(), reason="eMARC data absent")
def test_emarc_days_window_and_counts():
    ed = V.load_emarc_days()
    d = ed.days
    assert d.date.min() >= pd.Timestamp("2018-01-01") and d.date.max() <= pd.Timestamp("2020-02-29")
    assert ed.kw.shape == (len(d), 96)
    assert np.allclose(ed.kw.sum(axis=1) * 0.25, d.kwh)
    assert ed.info["mainline_households"] == 116
    assert ed.info["complete_days"] == 49236 and ed.info["zero_energy_days"] == 2031  # addendum J
    assert not d.duplicated(["household", "date"]).any()
    assert sorted(d.household[d.household.map(V.mostly_zero(d))].unique()) == ["H100", "H111"]


def test_year_swap_dates():
    got = V.year_swap_dates(["2018-03-05", "2019-12-31", "2020-01-15", "2020-02-29", "2019-02-28"])
    assert list(got.strftime("%Y-%m-%d")) == ["2019-03-05", "2018-12-31", "2019-01-15", "2019-02-28", "2018-02-28"]
    with pytest.raises(ValueError):
        V.year_swap_dates(["2020-03-01"])
    with pytest.raises(ValueError):
        V.year_swap_dates(["2017-12-31"])
