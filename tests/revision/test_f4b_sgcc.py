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
