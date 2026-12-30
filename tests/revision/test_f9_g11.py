"""F9 G11 stress tests: seasonal-factor variants, the 2024 calendar on the month-day ring, the load-rescaling proxy."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import thermal as T
from src.data_source import dataset_v2 as V
from src.revision import f9_g11 as G11
from src.revision import f9_years as Y

ROOT = Path(__file__).resolve().parents[2]
SCRATCH = ROOT / "results" / "year_scratch_f9" / "dry" / "2023"


@pytest.fixture(scope="module")
def pool_days():
    return V.source_pool()["days"].days


@pytest.mark.parametrize("year", Y.YEARS)
def test_factor_variants(pool_days, year):
    v = G11.factor_variants(year, pool_days)
    e = G11.pool_month_energy(year, pool_days)
    used = v["used"]["factor"]
    assert len(used) == len(Y.year_days(year))
    np.testing.assert_array_equal(v["alpha_1.0"]["factor"], used)
    np.testing.assert_array_equal(v["alpha_0.0"]["factor"], v["flat"]["factor"])
    for name, row in v.items():
        if row["factor"] is not None:
            assert abs(G11.energy_ratio(row["factor"], e) - 1.0) < 1e-12, name
            assert (row["factor"] > 0).all(), name
    assert (v["fy_basis"]["factor"] is not None) == (year == 2023)


def test_used_factor_is_the_library_factor():
    lib = Y.build_library_y(2023)
    v = G11.factor_variants(2023, V.source_pool()["days"].days)
    np.testing.assert_allclose(v["used"]["factor"], lib.factor, rtol=0, atol=1e-12)


def test_fy_rows_2023_are_fy_2022_23():
    r = G11.fy_rows(2023)
    assert list(r.month) == ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]
    assert list(r.calendar_year) == [2022] * 9 + [2023] * 3
    assert abs(r.value.sum() - 35050.30) < 0.01                   # printed FY 2022-23 total (inputs_check.json)
    assert G11.fy_rows(2022) is None and G11.fy_rows(2019) is None


def test_calendar_ring_is_identity_on_2024_and_differs_elsewhere():
    t24 = V.day_types(V.YEAR_2024, Y.delhi_holidays(2024))
    np.testing.assert_array_equal(G11.calendar_2024_on_ring(2024), t24)
    for y in Y.YEARS:
        own = V.day_types(Y.year_days(y), Y.delhi_holidays(y))
        cal = G11.calendar_2024_on_ring(y)
        assert len(cal) == len(own) and (cal != own).sum() > 0


def test_breaking_points():
    sweep = {f"alpha_{a}": {"kp_unscaled_within_1_5": a < 2.0, "kp_at_f_within_1_5": a < 1.5,
                            "pickup_above_max_head": True} for a in G11.ALPHAS}
    assert G11.breaking_points(sweep) == {"kp_unscaled_within_1_5": 2.0, "kp_at_f_within_1_5": 1.5,
                                          "pickup_above_max_head": None}


@pytest.mark.skipif(not (SCRATCH / "meter_frame_metered.parquet").exists(), reason="dry-run scratch folder absent")
def test_proxy_scales_exactly_on_a_scratch_window():
    idx, cur = T.read_dt_currents(SCRATCH / "meter_frame_metered.parquet")
    ta = Y.ambient_15min(2023).reindex(idx)
    days = pd.DatetimeIndex(idx[::T.STEPS_PER_DAY])
    inp = {"idx": idx, "k": T.load_factor(cur, T.rated_current()), "ta": ta.to_numpy(float), "days": days,
           "dts": T.read_dts(SCRATCH / "dts.parquet"), "names": T.dt_names()}
    head = G11.head_frame(SCRATCH)
    origins = np.arange(1, len(days))
    a = G11.actual_eval(inp, head, origins, 300.0)
    p1 = G11.proxy_eval(inp, head, origins, np.ones(len(days)), 300.0)
    assert a == p1
    assert a["kp_max_unscaled_pu"] == pytest.approx(float(inp["k"].max()))
    assert a["head_current_max_a"] == pytest.approx(float(head.i_max_a.max()))
    p2 = G11.proxy_eval(inp, head, origins, np.full(len(days), 2.0), 300.0)
    assert p2["kp_max_unscaled_pu"] == pytest.approx(2 * a["kp_max_unscaled_pu"])
    assert p2["head_energy_mwh"] == pytest.approx(2 * a["head_energy_mwh"])
    with pytest.raises(ValueError):
        G11.proxy_eval(inp, head, origins, np.ones(len(days) + 1), 300.0)
