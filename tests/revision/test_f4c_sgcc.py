"""Revision F4c: dip-then-recovery scores (synthetic series only; no SGCC file, no label)."""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from src.revision import f4c_sgcc as C  # noqa: E402


def _series(levels, lengths, seed=0, sd=0.1):
    r = np.random.default_rng(seed)
    return np.concatenate([lv + sd * r.standard_normal(n) for lv, n in zip(levels, lengths)])


def test_mask_from_cuts_at_tau_and_blanks_rows_without_a_step():
    y = np.arange(12, dtype=float).reshape(2, 6)
    m = C._mask_from(y, np.array([3, -1]))
    assert np.array_equal(m[0, :3], y[0, :3]) and np.isnan(m[0, 3:]).all()
    assert np.isnan(m[1]).all()


def test_dip_then_recovery_scores_high_and_finds_both_steps():
    y = _series([0.0, -1.0, 0.0], [100, 100, 100])[None, :]
    s = C.shape_scores(y)
    assert s["has_up"][0] and s["has_down_pre"][0]
    assert abs(int(s["tau_up"][0]) - 200) <= 6 and abs(int(s["tau_down_pre"][0]) - 100) <= 6
    assert s["dip"][0] > 20


def test_a_plain_rise_has_a_much_smaller_dip_score_than_a_dip():
    dip = C.shape_scores(_series([0.0, -1.0, 0.0], [100, 100, 100], seed=1)[None, :])["dip"][0]
    rise = C.shape_scores(_series([-1.0, 0.0], [150, 150], seed=2)[None, :])
    assert rise["t_up"][0] > 20
    assert rise["dip"][0] < dip / 4


def test_bump_is_the_mirror_shape():
    s = C.shape_scores(_series([0.0, 1.0, 0.0], [100, 100, 100], seed=3)[None, :])
    assert s["bump"][0] > 20
    d = C.shape_scores(_series([0.0, -1.0, 0.0], [100, 100, 100], seed=3)[None, :])
    assert d["bump"][0] < s["bump"][0] / 4


def test_no_upward_step_gives_zero_dip():
    s = C.shape_scores(_series([0.0, -1.0], [150, 150], seed=4)[None, :])   # a drop only
    assert s["dip"][0] < 3


def test_reading_rules():
    import revision_f4c_sgcc as R
    base = {"diff_dip_minus_up": [-0.1, 0.1]}
    sup = R._reading({**base, "auc_dip": [0.55, 0.6], "auc_down_pre_given_up": [0.52, 0.6]})
    assert sup["caught_thief_reading"] == "SUPPORTED"
    no = R._reading({**base, "auc_dip": [0.55, 0.6], "auc_down_pre_given_up": [0.40, 0.48]})
    assert no["caught_thief_reading"] == "NOT SUPPORTED" and no["Q3_drop_before_rise"] == "lower"
    inc = R._reading({**base, "auc_dip": [0.48, 0.6], "auc_down_pre_given_up": [0.48, 0.55]})
    assert inc["caught_thief_reading"] == "INCONCLUSIVE" and inc["Q2_dip_vs_rise"] == "no difference shown"
