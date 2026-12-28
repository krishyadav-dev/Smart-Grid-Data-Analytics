"""Revision F4b (round 2 of F4): partition, label guard, frozen-engine equality of the upward scan, features,
ranking statistics.  Synthetic data only; no SGCC label is read here."""

import numpy as np
import pytest

from src.revision import f4_sgcc as F
from src.revision import f4b_sgcc as B


def _synthetic(n=60, days=120, seed=3):
    rng = np.random.default_rng(seed)
    x = rng.gamma(4.0, 1.2, size=(n, days))
    x[::7, 70:] *= 0.4
    x[3::11, 50:] *= 2.5
    x[rng.random(x.shape) < 0.2] = np.nan
    x[5] = np.nan
    x[rng.random(x.shape) < 0.05] = 0.0
    return x


def test_partition_is_disjoint_covering_and_reproducible():
    tr = np.arange(0, 1000, 3)
    d, h = B.partition(tr, np.random.default_rng(1))
    assert len(h) == round(0.4 * len(tr)) and len(d) + len(h) == len(tr)
    assert np.intersect1d(d, h).size == 0
    np.testing.assert_array_equal(np.sort(np.concatenate([d, h])), tr)
    d2, h2 = B.partition(tr, np.random.default_rng(1))
    assert B.rows_sha(h) == B.rows_sha(h2) and B.rows_sha(d) == B.rows_sha(d2)


def test_labels_of_refuses_test_rows_and_returns_only_requested():
    flags = np.arange(100) % 2
    te = np.array([1, 2, 3])
    with pytest.raises(ValueError):
        B.labels_of(np.array([0, 3]), te, flags_loader=lambda: flags)
    got = B.labels_of(np.array([10, 11, 50]), te, flags_loader=lambda: flags)
    np.testing.assert_array_equal(got, [0, 1, 0])


def test_scan_up_equals_round1_upward_scan_at_frozen_L():
    x = _synthetic()
    g = F.random_groups(len(x), 15, np.random.default_rng(7))
    y = F.peer_ratio(x, g)
    ref = F.scan_whole(-y)
    got = B.scan_up(y, row_chunk=9)
    np.testing.assert_array_equal(got["t"], ref["t"])
    np.testing.assert_array_equal(got["tau"], ref["tau"])
    np.testing.assert_array_equal(got["has_step"], ref["has_step"])
    longer = B.scan_up(y, 40)
    assert (longer["has_step"] <= ref["has_step"]).all()


def test_trend_t_sign_and_zero_rows():
    days = np.arange(200, dtype=float)
    y = np.vstack([0.01 * days + np.sin(days), -0.01 * days + np.cos(days), np.full(200, np.nan)])
    t = B.trend_t(y)
    assert t[0] > 5 and t[1] < -5 and t[2] == 0.0


def test_zero_features():
    x = np.array([[0, 0, 0, 1, 2, np.nan, 0, 3],
                  [1, 1, 1, 1, 1, 1, 1, 1],
                  [np.nan] * 8], dtype=float)
    np.testing.assert_allclose(B.zero_share(x), [4 / 7, 0.0, 0.0])
    np.testing.assert_array_equal(B.longest_zero_run(x), [3, 0, 0])
    np.testing.assert_allclose(B.zero_before_share(x, np.array([4, 3, -1])), [0.75, 0.0, 0.0])


def test_rank_combo_equals_frozen_rank_average_and_weights():
    from src.analytics import ntl_step as S
    rng = np.random.default_rng(2)
    a, b = rng.normal(size=50), rng.normal(size=50)
    np.testing.assert_allclose(B.rank_combo([a, b]), S.rank_average(a, b))
    np.testing.assert_allclose(B.rank_combo([a, b], [1.0, 0.0]), B.rank_combo([a]))


def test_precision_top_and_map():
    y = np.array([1, 0, 1, 0, 0, 0, 0, 0, 0, 0])
    s = np.arange(10)[::-1].astype(float)
    assert B.precision_top(s, y, 0.2) == 0.5
    assert B.map_at_n(s, y, 3) == pytest.approx((1 / 1 + 2 / 3) / 2)


def test_f4b_score_masks_zero_runs():
    rng = np.random.default_rng(5)
    x = rng.gamma(8.0, 1.0, size=(40, 200))
    x[0, :60] = 0.0                                     # a record that starts with 60 zero days
    x[1, 100:] *= 2.0                                   # a genuine upward step
    g = np.zeros(len(x), dtype=np.int64)
    raw = B.scan_up(F.peer_ratio(x, g))["t"]
    nz = B.f4b_up_t_nz(x, g)
    assert raw[0] > raw[1]                              # round-1 score ranks the zero start first
    assert nz[1] > nz[0]                                # F4b score ranks the genuine step first
    np.testing.assert_array_equal(np.isnan(B.mask_low(x)), x == 0.0)


def test_strata_helpers():
    np.testing.assert_array_equal(B.zero_strata(np.array([0.0, 0.01, 0.05, 0.1, 0.5])), [0, 1, 1, 2, 3])
    s, e = B.quantile_strata(np.arange(100.0), 5)
    assert len(e) == 4 and np.bincount(s).tolist() == [20, 20, 20, 20, 20]


def _script():
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("revision_f4b_sgcc", root / "scripts" / "revision_f4b_sgcc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_score_and_sweep_end_to_end_on_synthetic_data(tmp_path, monkeypatch):
    """The once-only commands run end to end on synthetic data with every path redirected to tmp_path."""
    import json
    import types

    import pandas as pd

    from src.data_source import sgcc
    mod = _script()
    rng = np.random.default_rng(11)
    n, days = 240, 1034
    x = rng.gamma(4.0, 1.2, size=(n, days))
    flags = np.zeros(n, np.int64)
    flags[::6] = 1
    x[flags == 1, 600:] *= 1.8                          # "thieves" rise
    x[1::9, :80] = 0.0                                  # zero starts
    x[rng.random(x.shape) < 0.1] = np.nan
    dates = pd.date_range("2014-01-01", periods=days, freq="D")
    te = np.arange(0, n, 5)
    tr = np.setdiff1d(np.arange(n), te)
    d_rows, h_rows = B.partition(tr, np.random.default_rng(2))
    for nm in ("SCORED", "RESULTS", "ROBUST", "SWEEP", "SCORES_NPZ"):
        monkeypatch.setattr(mod, nm, tmp_path / getattr(mod, nm).name)
    monkeypatch.setattr(mod, "_check_design", lambda: {})
    monkeypatch.setattr(mod, "_git", lambda *a: "deadbeef")
    monkeypatch.setattr(mod, "_rows", lambda n_: (tr, te, d_rows, h_rows))
    monkeypatch.setattr(mod, "DESIGN", tmp_path / "design.json")
    (tmp_path / "design.json").write_text("{}")
    monkeypatch.setattr(sgcc, "load_matrix", lambda p: types.SimpleNamespace(kwh=x.copy(), dates=dates))
    monkeypatch.setattr(F, "load_kwh", lambda: x.copy())
    real = B.labels_of
    monkeypatch.setattr(B, "labels_of", lambda rows, te_: real(rows, te_, flags_loader=lambda: flags))
    for nm, v in (("N_SCORE_DRAWS", 2), ("N_BOOT", 30), ("N_ROBUST_BOOT", 10), ("N_SWEEP_BOOT", 10),
                  ("SWEEP_Q", (0.0, 5.0)), ("SWEEP_WINDOWS", (1034, 180)), ("SWEEP_GROUPS", (50,)),
                  ("SWEEP_L", (60,))):
        monkeypatch.setattr(mod, nm, v)
    assert mod.cmd_score() == 0
    res = json.loads((tmp_path / "results_h.json").read_text())
    assert res["data"]["h_rows"] == len(h_rows)
    assert set(res["scores"]) == set(mod.NAMES)
    assert "pass" in res["verdict"]["secondary_S1_top_of_ranking"]
    rob = json.loads((tmp_path / "robustness.json").read_text())
    assert set(rob["strata"]) == {"all", "missing_stratum", "zero_stratum", "consumption_quintile", "year"}
    assert rob["strata"]["all"]["per_stratum"]["0"]["rows"] == len(tr)
    with pytest.raises(SystemExit):
        mod.cmd_score()                                 # once only
    assert mod.cmd_sweep() == 0
    sw = json.loads((tmp_path / "sweep.json").read_text())
    assert len(sw["rows"]) == 6 and set(sw["breaking_point"]) == {"q", "window", "group", "L"}
