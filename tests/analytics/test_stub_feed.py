"""Phase 5: the stub's feed builders (label-free engine outputs)."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import stub_feed as F

ROOT = Path(__file__).resolve().parents[2]


def synthetic(n=60, days=240, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=days)
    ids = [f"hh_{i:05d}" for i in range(1, n + 1)]
    base = rng.uniform(5, 15, n)[:, None] * (1 + 0.05 * rng.standard_normal((n, days)))
    common = 1 + 0.2 * np.sin(np.arange(days) / 9)
    x = base * common
    thief = 7
    x[thief, 150:] *= 0.4                                     # a step down on day 150
    dt = pd.Series(["dt_a" if i < n // 2 else "dt_b" for i in range(n)], index=ids)
    return pd.DataFrame(x, index=ids, columns=idx), dt, ids[thief]


def test_budget_rounding_and_month_cutoffs():
    assert F.budget_n(5824) == 58 and F.budget_n(10) == 1 and F.budget_n(5410) == 54
    assert [str(c.date()) for c in F.month_cutoffs("2024-07", "2024-09")] == ["2024-07-31", "2024-08-31", "2024-09-30"]


def test_c1_ranks_the_stepped_household_first_and_lists_are_consistent():
    hh, dt, thief = synthetic()
    exclude = np.eye(len(hh), dtype=bool)
    out = F.c1_lists(hh, dt, exclude, cutoffs=[pd.Timestamp("2024-08-31")])
    m = out["months"][0]
    assert m["month"] == "2024-08" and m["n_eligible"] == len(hh)
    top = m["list_1pct"][0]
    assert top["household"] == thief and top["rank"] == 1 and top["meter_id"] == thief.replace("hh_", "c")
    assert top["step_day"] is not None and abs(pd.Timestamp(top["step_day"]) - pd.Timestamp("2024-05-30")) <= pd.Timedelta(days=3)
    assert top["drop_kwh_per_day"] > 0 and m["list_size"] == F.budget_n(len(hh))
    assert m["per_dt"]["dt_a"][0]["household"] == thief and m["per_dt"]["dt_a"][0]["overall_rank"] == 1
    assert len(m["per_dt"]["dt_b"]) == F.PER_DT_TOP and "same-source" in out["twin_rule"]
    assert all(e["dt"] == "dt_b" for e in m["per_dt"]["dt_b"])


def test_c1_excludes_same_source_peers_from_the_peer_mean():
    hh, dt, thief = synthetic()
    twin = np.eye(len(hh), dtype=bool)
    twin_of = 8                                               # a household in the thief's DT shares the thief's source
    twin[7, twin_of] = twin[twin_of, 7] = True
    a = F.c1_lists(hh, dt, np.eye(len(hh), dtype=bool), [pd.Timestamp("2024-08-31")])["months"][0]["list_1pct"]
    b = F.c1_lists(hh, dt, twin, [pd.Timestamp("2024-08-31")])["months"][0]["list_1pct"]
    assert a[0]["score_t"] != b[0]["score_t"]                 # the mask changes the peer mean: it is used


def test_offline_households_are_not_listed():
    hh, dt, thief = synthetic()
    h = hh.copy()
    h.iloc[3, h.columns >= "2024-08-01"] = np.nan             # offline all of August
    m = F.c1_lists(h, dt, np.eye(len(h), dtype=bool), [pd.Timestamp("2024-08-31")])["months"][0]
    assert m["n_eligible"] == len(h) - 1


def test_stage5_lists_rank_by_flag_share(tmp_path):
    n, d = 12, 62
    days = pd.date_range("2024-07-01", periods=d)
    arr = {"ids": np.array([f"hh_{i:05d}" for i in range(1, n + 1)])}
    arr["days"] = np.array([str(x.date()) for x in days])
    for k in ("h5", "h6"):
        flag = np.zeros((n, d), np.int8)
        flag[4, :] = 1
        flag[2, :15] = 1
        flag[9, :] = -1                                       # never online
        arr[f"flag__update__{k}"] = flag
        arr[f"score__update__{k}"] = np.random.default_rng(1).random((n, d)).astype(np.float32)
    p = tmp_path / "s.npz"
    np.savez(p, **arr)
    dt = pd.Series(["dt_a"] * n, index=arr["ids"])
    out = F.stage5_lists(p, dt, months=[pd.Timestamp("2024-07-31"), pd.Timestamp("2024-08-31")])
    jul = out["months"][0]
    assert [e["household"] for e in jul["list_1pct"]] == ["hh_00005"] and jul["n_eligible"] == n - 1
    assert out["months"][1]["per_dt"]["dt_a"][0]["household"] == "hh_00005" and "h5" in out["method"]
    assert out["folds"] == ["h5", "h6"]


def test_write_json_refuses_nan(tmp_path):
    F.write_json(tmp_path / "a.json", {"x": [1, 2.5]})
    assert json.loads((tmp_path / "a.json").read_text()) == {"x": [1, 2.5]}
    with pytest.raises(ValueError):
        F.write_json(tmp_path / "b.json", {"x": float("nan")})


def test_balance_and_thermal_from_the_real_engine_outputs():
    ntl = ROOT / "results" / "layer3_v2" / "ntl"
    th = ROOT / "results" / "layer3_v2" / "thermal"
    if not (ntl / "dt_ntl_lambda0.parquet").exists() or not (th / "reference_main.npz").exists():
        pytest.skip("engine outputs absent")
    b = F.balance_monthly(ntl / "dt_ntl_lambda0.parquet", ntl / "feeder_day.parquet")
    assert len(b["months"]) == 12 and len(b["per_dt"]) == 13 and abs(b["year_feeder_corrected_kwh"] - 171883.2) < 1
    from src.analytics import thermal as T
    d = F.thermal_days(["2024-07-10", "2024-03-01"], th / "reference_main.npz", th / "trajectories_test_main.npz",
                       T.dt_names())
    assert np.array(d["days"]["2024-07-10"]["reference_theta_h"]).shape == (96, 13)
    assert np.array(d["days"]["2024-07-10"]["forecast_lstm_theta_h"]).shape == (96, 13)
    assert d["days"]["2024-03-01"]["forecast_lstm_theta_h"] is None      # before the May test origins
