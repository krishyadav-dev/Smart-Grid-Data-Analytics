"""F9 year-generic code: reproduction of the frozen 2024 outputs, calendars, seasonal factors, streams, paths,
markers."""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.data_source import dataset_v2 as V
from src.data_source import generator_v2 as G
from src.revision import f9_markers as K
from src.revision import f9_years as Y

ROOT = Path(__file__).resolve().parents[2]
F9_SOURCES = sorted([*ROOT.glob("src/revision/f9_*.py"), *ROOT.glob("scripts/revision_f9_*.py")])


@pytest.fixture(scope="module")
def frozen_parts():
    pool = V.source_pool()
    hol = V.load_holidays()
    pune, _, meta = G.load_era5_v2()
    return pool, hol, pune, meta


# ---------------------------------------------------------------- calendars and positions

def test_year_days_and_target_positions():
    assert len(Y.year_days(2024)) == 366
    for y in Y.YEARS:
        assert len(Y.year_days(y)) == 365
    assert np.array_equal(Y.target_doy(Y.year_days(2024)), np.arange(366))
    t = Y.target_doy(Y.year_days(2023))
    assert t[59] == 60                                          # 1 Mar 2023 sits on 2024's 1 Mar
    assert t[58] == 58 and 59 not in set(t)                     # no 29 Feb target in a non-leap year


@pytest.mark.parametrize("year", Y.YEARS)
def test_delhi_day_types(year):
    hol = Y.delhi_holidays(year)
    assert len(hol) == 17 and all(d.year == year for d in hol)
    days = Y.year_days(year)
    t = V.day_types(days, hol)
    weekday_holidays = sum(1 for d in hol if d.dayofweek < 5)
    assert int((t == V.WEEKEND).sum()) == int((days.dayofweek >= 5).sum()) + weekday_holidays


def test_holidays_2024_are_the_frozen_ones():
    assert Y.delhi_holidays(2024) == V.load_holidays()["calendars"]["delhi"]


# ---------------------------------------------------------------- reproduction of the frozen 2024 library

def test_library_2024_reproduces_frozen(frozen_parts):
    pool, hol, pune, meta = frozen_parts
    fz = G.build_library(pool, hol)
    l24 = Y.build_library_y(2024, pool, hol, pune, meta)
    assert np.array_equal(fz.z_delhi, l24.z_delhi)
    assert np.array_equal(fz.delhi_type, l24.delhi_type)
    assert np.array_equal(fz.factor, l24.factor)
    assert fz.days.equals(l24.days) and np.array_equal(fz.next_row, l24.next_row)
    fs, ys = G.seasonal_shares(pool["days"].days), Y.seasonal_shares_y(pool["days"].days, Y.sldc_rows(2024))
    assert np.array_equal(fs.ratio_delhi_over_pool.to_numpy(), ys.ratio_delhi_over_pool.to_numpy())
    assert np.array_equal(fs.delhi_2023_24_mu.to_numpy(), ys.delhi_mu.to_numpy())


def test_candidate_options_2024_reproduce_frozen(frozen_parts):
    pool, hol, pune, meta = frozen_parts
    fz = G.build_library(pool, hol)
    l24 = Y.build_library_y(2024, pool, hol, pune, meta)
    opts = G.frozen_options()
    td = Y.target_doy(Y.year_days(2024))
    for h in fz.households:
        assert np.array_equal(G.candidate_options(fz, h, opts), Y.candidate_options_y(l24, h, opts, td)), h


def test_select_days_2024_reproduces_frozen(frozen_parts):
    pool, hol, pune, meta = frozen_parts
    fz = G.build_library(pool, hol)
    l24 = Y.build_library_y(2024, pool, hol, pune, meta)
    opts = G.frozen_options()
    src = np.array(list(fz.households[:3]) * 4)
    a = G.select_days(fz, src, opts, rng=np.random.default_rng(7))
    b = Y.select_days_y(l24, src, opts, np.random.default_rng(7), Y.target_doy(Y.year_days(2024)))
    assert np.array_equal(a.rows, b.rows) and np.array_equal(a.by_continuation, b.by_continuation)


# ---------------------------------------------------------------- F9 years

@pytest.mark.parametrize("year", Y.YEARS)
def test_year_library_and_seasonal_factor(frozen_parts, year):
    pool, hol, pune, meta = frozen_parts
    lib = Y.build_library_y(year, pool, hol, pune, meta)
    days = Y.year_days(year)
    assert len(lib.factor) == len(lib.delhi_type) == len(lib.z_delhi) == 365
    assert set(lib.shares.delhi_calendar_year) == {year}
    e = lib.shares.pool_mean_daily_kwh.reindex(range(1, 13)).to_numpy()[days.month.to_numpy() - 1]
    assert abs((lib.factor * e).sum() - e.sum()) < 1e-9 * e.sum()            # frozen normalisation
    s = pd.read_csv(ROOT / "data" / "delhi_sldc_monthly_f9.csv", comment="#")
    s = s[s.calendar_year == year]
    assert np.allclose(lib.shares.delhi_mu.to_numpy(), s.value_mu.to_numpy())
    mc = Y.min_candidates(lib, Y.target_doy(days))
    assert min(min(v.values()) for v in mc.values()) >= V.K                   # no run-sheet stop


def test_offline_mask_rule_positions():
    t = Y.target_doy(Y.year_days(2019))
    assert t[0] == 0 and t[-1] == 365                            # 31 Dec -> 2024's 31 Dec column


# ---------------------------------------------------------------- streams

def test_streams_new_and_distinct():
    names = [n for y in Y.YEARS for n in Y.streams(y).values()]
    assert len(names) == len(set(names))
    assert all(n.startswith("revision.f9.") for n in names)
    pat = re.compile(r"revision\.f9\.")
    skip = {p.resolve() for p in F9_SOURCES} | {Path(__file__).resolve()}
    for base in ("scripts", "src", "config", "results/revision", "tests"):
        for p in (ROOT / base).rglob("*"):
            if p.is_file() and p.suffix in (".py", ".yaml", ".json", ".md") and p.resolve() not in skip \
                    and "/f9/" not in p.as_posix():
                assert not pat.search(p.read_text(encoding="utf-8", errors="ignore")), p


def test_frozen_stream_names_reproduce_2024():
    assert Y.FROZEN_STREAMS == {"day": "households.v2_day", "theft_pick": "theft.pick/v2",
                                "theft_attack": "theft.attack/v2"}


# ---------------------------------------------------------------- paths

ALLOWED_2024 = {"f9_markers.py", "revision_f9_dryrun.py", "revision_f9_era5.py", "f9_years.py"}


def test_no_2024_cache_or_v1_paths_in_f9_sources():
    bad = []
    for p in F9_SOURCES:
        if p.name in ALLOWED_2024:
            continue
        txt = p.read_text(encoding="utf-8")
        for needle in ("year_2024_v2", "results/year_2024", "faults_2024", "layer3/ntl", "layer3_v2/ntl/hes_archive"):
            if needle in txt:
                bad.append((p.name, needle))
    assert not bad, bad


def test_f9_years_2024_references_are_reproduction_only():
    txt = (ROOT / "src" / "revision" / "f9_years.py").read_text(encoding="utf-8")
    assert "year_2024_v2" not in txt and "results/year_2024" not in txt


def test_write_guard():
    K.assert_f9_write(ROOT / "results" / "year_2023_f9" / "x.parquet")
    K.assert_f9_write(ROOT / "results" / "revision" / "f9" / "2023" / "x.json")
    K.assert_f9_write(ROOT / "results" / "year_scratch_f9" / "dry" / "x")
    for bad in ("results/year_2024_v2/x", "results/layer3_v2/ntl/x", "results/revision/f5/x", "data/era5/x"):
        with pytest.raises(RuntimeError):
            K.assert_f9_write(ROOT / bad)


def test_read_guard():
    assert not K.check_reads([str(ROOT / "results" / "year_2024_v2" / "state.parquet")])["passed"]
    assert not K.check_reads([str(ROOT / "results" / "layer3" / "ntl" / "x.parquet")])["passed"]
    assert K.check_reads([str(ROOT / "results" / "year_2023_f9" / "state.parquet"),
                          str(ROOT / "config" / "relay.yaml")])["passed"]
    sink = []
    with K.ReadLog(sink):
        pd.read_csv(ROOT / "data" / "delhi_sldc_monthly_f9.csv", comment="#")
    assert sink and sink[0].endswith("delhi_sldc_monthly_f9.csv")
    assert pd.read_csv.__name__ == "read_csv"                    # restored


# ---------------------------------------------------------------- markers (resumability)

def test_stage_markers(tmp_path):
    st = K.Stage(tmp_path / "markers", "load")
    assert not st.is_done() and not st.interrupted()
    st.start()
    assert st.interrupted()
    out = tmp_path / "o.txt"
    out.write_text("x")
    rec = st.finish([out], {"a": 1})
    assert st.is_done() and not st.interrupted()
    assert list(rec["outputs"].values())[0]["bytes"] == 1
    K.clean([out, tmp_path / "missing"])
    assert not out.exists()


# ---------------------------------------------------------------- faults / thermal / theft helpers

def test_fault_event_set_2024_reproduces_frozen():
    from src.data_source.feeder_model import build_network
    from src.revision import f9_faults as FF
    lab_path = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
    if not lab_path.exists():
        pytest.skip("frozen v2 fault labels not linked in this checkout")
    ev = FF.make_event_set_y(build_network("B"), FF.year_steps(2024)).set_index("event_id").sort_index()
    lab = pd.read_parquet(lab_path).set_index("event_id").sort_index()
    for c in ("kind", "step", "offset_s", "bus", "ftype", "phases", "rf_model"):
        assert (ev[c].astype(str) == lab[c].astype(str)).all(), c


def test_year_windows_and_cutoffs():
    from src.revision import f9_theft as TF
    from src.revision import f9_thermal as TH
    assert TF.cutoffs(2023)[0] == "2023-07-31" and TF.cutoffs(2023)[-1] == "2023-12-31"
    assert TF.year_windows(2024)["test"] == (("2024-01-01", "2024-06-30"), ("2024-07-01", "2024-12-31"),
                                             ("2024-07-01", "2024-12-31"))
    from src.analytics import ntl_detector as D
    assert TF.year_windows(2024)["test"] == D.PHASES["test"]       # identity on the frozen year
    for y in Y.YEARS:
        a, b = TH.test_origin_dates(y)
        days = Y.year_days(y)
        assert (days.get_loc(b) - days.get_loc(a) + 1) == 244


def test_dry_run_reproductions_passed():
    p = ROOT / "results" / "revision" / "f9" / "dry_run.json"
    if not p.exists():
        pytest.skip("dry run not recorded yet")
    d = json.loads(p.read_text(encoding="utf-8"))
    b = d["part_b"]
    assert b["population"]["fingerprint_equal"] and b["population"]["selection_rows_equal"]
    assert b["population"]["factor_equal"] and b["source_groups_mask_equal"]
    assert b["fault_event_set_equal"] and b["fault_simulation_10_events"]["passed"]
    assert b["thermal"]["equal"] and b["c1"]["equal"] and b["jokar_40"]["equal"]
    assert b["balance"]["bottom_up_max_abs_diff_kwh"] < 1e-6
    assert all(v["equal_1e-9"] for k, v in b["theft_scorer_vs_e3_rehearsal"].items() if isinstance(v, dict))
    for y in Y.YEARS:
        assert d["part_a"][str(y)]["rc"] == 0
