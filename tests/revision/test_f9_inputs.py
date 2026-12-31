"""F9 input transcriptions: Delhi holiday calendars (DoPT Annexure I) and SLDC monthly energy."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
HOL = ROOT / "config" / "revision_f9_holidays.yaml"
SLDC = ROOT / "data" / "delhi_sldc_monthly_f9.csv"
YEARS = (2023, 2022, 2019)
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _hol():
    return yaml.safe_load(HOL.read_text(encoding="utf-8"))


@pytest.mark.parametrize("year", YEARS)
def test_holiday_weekdays(year):
    rows = _hol()["holidays"][f"delhi_{year}"]
    assert len(rows) == 17                                   # Annexure I, compulsory holidays at Delhi
    for r in rows:
        d = pd.Timestamp(r["date"])
        assert d.year == year
        assert d.day_name() == r["weekday"], r
        assert r["category"] == "public"
    assert len({r["date"] for r in rows}) == 17


@pytest.mark.parametrize("year", YEARS)
def test_holiday_fixed_dates(year):
    dates = {pd.Timestamp(r["date"]) for r in _hol()["holidays"][f"delhi_{year}"]}
    for md in ("01-26", "08-15", "10-02", "12-25"):          # the three national holidays and Christmas
        assert pd.Timestamp(f"{year}-{md}") in dates


def test_holiday_sources_read_twice():
    src = _hol()["sources"]
    for y in YEARS:
        s = src[f"delhi_{y}"]
        assert s["used"] and s["readings_agree"] and s["reading_1"] != s["reading_2"]


def _sldc():
    return pd.read_csv(SLDC, comment="#")


@pytest.mark.parametrize("year", YEARS)
def test_sldc_twelve_months(year):
    s = _sldc()
    s = s[s.calendar_year == year]
    assert list(s.month) == MONTHS
    assert (s.value_mu > 1000).all() and (s.value_mu < 6000).all()
    assert (pd.to_numeric(s.reading_1) == s.value_mu).all()
    r2 = pd.to_numeric(s.reading_2.where(s.reading_2 != "overprinted"), errors="coerce")
    assert ((r2 == s.value_mu) | r2.isna()).all()


def test_sldc_cross_source_within_one_mu():
    s = _sldc()
    c = s[s.cross_value.notna()]
    assert len(c) == 21
    assert (c.value_mu - c.cross_value).abs().max() < 1.0


def test_sldc_fy_2023_24_equals_frozen_transcription():
    s = _sldc()
    fz = pd.read_csv(ROOT / "data" / "delhi_sldc_monthly_2023_25.csv", comment="#")
    fz = fz[(fz.quantity == "energy_mu") & (fz.fy == "2023-24") & (fz.calendar_year == 2023)]
    mine = s[(s.calendar_year == 2023) & s.month.isin(fz.month)].set_index("month").value_mu
    assert (mine.reindex(fz.month).to_numpy() == fz.value.to_numpy()).all()


def test_sldc_fy_sums_match_printed_totals():
    s = _sldc()
    v = {(int(r.calendar_year), r.month): float(r.value_mu) for r in s.itertuples()}
    fy1920 = [v[(2019, m)] for m in MONTHS[3:]] + [2294.025, 1904.604, 1692.364]
    assert round(sum(fy1920), 3) == 33081.689                # AR 2019-20 p. 54
    fy2223 = [v[(2022, m)] for m in MONTHS[3:]] + [v[(2023, m)] for m in MONTHS[:3]]
    assert abs(sum(fy2223) - 35050.30) < 1e-6                # AR 2023-24 p. 20
    fy1819 = [2633.927, 3415.160, 3820.913, 3682.297, 3532.162, 2923.534, 2500.393, 1837.778, 1997.712] + \
        [v[(2019, m)] for m in MONTHS[:3]]
    assert round(sum(fy1819), 3) == 32270.543                # AR 2018-19 p. 62
