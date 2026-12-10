"""Phase 4b: the candidate primitives (src/analytics/ntl_step.py), the evaluator's ranking and inspection-list
metrics, and the runner's configuration registry (scripts/run_phase4b.py)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import evaluate as V
from src.analytics import ntl_step as S

ROOT = Path(__file__).resolve().parents[2]


def _hh(x: np.ndarray, start="2024-01-01") -> pd.DataFrame:
    return pd.DataFrame(x, index=[f"hh_{i:05d}" for i in range(len(x))],
                        columns=pd.date_range(start, periods=x.shape[1], freq="D"))


# --------------------------------------------------------------------------
# engine primitives
# --------------------------------------------------------------------------

def test_peer_log_ratio_uses_other_online_households_and_exclusion():
    x = np.array([[4.0, 4.0, np.nan], [2.0, 6.0, 2.0], [6.0, np.nan, 6.0], [1.0, 1.0, 1.0]])
    hh = _hh(x)
    dt = pd.Series(["a", "a", "a", "b"], index=hh.index)
    y = S.peer_log_ratio(hh, dt, None)
    e = S.EPS_KWH
    assert y[0, 0] == pytest.approx(np.log((4 + e) / (4 + e)))           # peers 2 and 6
    assert y[0, 1] == pytest.approx(np.log((4 + e) / (6 + e)))           # household 2 offline that day
    assert np.isnan(y[0, 2])                                             # household 0 offline
    assert np.isnan(y[3]).all()                                          # alone on its DT: no peer
    ex = np.zeros((4, 4), bool)
    ex[0, 1] = ex[1, 0] = True                                           # 0 and 1 are twins
    y2 = S.peer_log_ratio(hh, dt, ex)
    assert y2[0, 0] == pytest.approx(np.log((4 + e) / (6 + e)))          # only household 2 remains a peer
    assert np.isnan(y2[0, 1])                                            # its only other peer is offline


def test_step_scan_finds_the_step_and_respects_the_minimum_segment():
    rng = np.random.default_rng(0)
    y = rng.normal(0, 0.05, (3, 120))
    y[0, 40:] -= 0.8                                                     # a step at day 40
    y[1, :5] += 0.8                                                      # a step at day 5 (< L days before it)
    y[2] = 0.0
    y[2, 60:] = 0.3                                                      # an upward step only
    sc = S.step_scan(y, None)
    assert sc["t"]["tau"][0] == 40 and sc["t"]["delta"][0] == pytest.approx(0.8, abs=0.05)
    assert sc["t"]["t"][0] > 20
    assert sc["t"]["tau"][1] >= S.MIN_SEGMENT_DAYS                       # day 5 is not a candidate
    assert not sc["has_step"][2] and sc["t"]["tau"][2] == -1 and sc["t"]["delta"][2] == 0.0   # upward only
    w = S.step_scan(y, 28)
    assert w["t"]["tau"][0] == 40 and w["size"]["tau"][0] == 40


def test_step_scan_window_limits_each_side():
    y = np.zeros((1, 200))
    y[0, 100:] = -1.0
    y[0, 150:] = -3.0                                                    # a later, larger step
    whole = S.step_scan(y + np.random.default_rng(1).normal(0, 0.01, y.shape), None)
    w28 = S.step_scan(y + np.random.default_rng(1).normal(0, 0.01, y.shape), 28)
    assert w28["size"]["tau"][0] == 150 and w28["size"]["delta"][0] == pytest.approx(2.0, abs=0.05)
    assert whole["size"]["tau"][0] in (100, 150)


def test_drop_kwh():
    x = np.full((1, 60), 5.0)
    x[0, 30:] = 2.0
    x[0, 10] = np.nan
    u = S.drop_kwh(_hh(x), np.array([30]), None)
    assert u[0] == pytest.approx(3.0)
    assert np.isnan(S.drop_kwh(_hh(x), np.array([-1]), None)[0])


def test_attribute_recovers_steps_and_load_term():
    d = np.arange(200)
    b = 3.0 + 2.0 * (d >= 50)
    s = S.attribute(b, np.array([50, 120]), np.array([5.0, 5.0]))
    assert s == pytest.approx([2.0, 0.0], abs=1e-6)
    e = 1000 + 200 * np.sin(d / 30)
    b2 = 3.0 + 0.05 * e + 2.0 * (d >= 50)
    s2 = S.attribute(b2, np.array([50, 120]), np.array([5.0, 5.0]), e)
    assert s2 == pytest.approx([2.0, 0.0], abs=1e-4)
    s3 = S.attribute(b, np.array([50]), np.array([1.5]))                 # the bound binds
    assert s3 == pytest.approx([1.5])
    assert S.attribute(b, np.array([], int), np.array([])).size == 0


def test_rank_average():
    r = S.rank_average(np.array([1.0, 2.0, 3.0]), np.array([3.0, 2.0, 1.0]))
    assert r == pytest.approx([2 / 3, 2 / 3, 2 / 3])
    assert S.rank_average(np.array([5.0, 1.0])) == pytest.approx([1.0, 0.5])


# --------------------------------------------------------------------------
# evaluator
# --------------------------------------------------------------------------

def test_weighted_pr_equals_scikit_learn():
    from sklearn.metrics import average_precision_score, precision_recall_curve
    rng = np.random.default_rng(3)
    y = (rng.random(400) < 0.1).astype(float)
    s = np.round(rng.random(400) + y * 0.4, 2)                           # ties included
    w = rng.integers(0, 3, (5, 400)).astype(float)
    ap, r05 = V.weighted_pr(y, s, w)
    for i in range(5):
        assert ap[i] == pytest.approx(average_precision_score(y, s, sample_weight=w[i]), abs=1e-12)
        p, r, _ = precision_recall_curve(y, s, sample_weight=w[i])
        assert r05[i] == pytest.approx(max([rr for pp, rr in zip(p, r) if pp >= 0.5], default=0.0), abs=1e-12)
    ap1, _ = V.weighted_pr(y, s, np.ones(400))
    assert ap1[0] == pytest.approx(average_precision_score(y, s))
    assert np.isnan(V.weighted_pr(np.zeros(10), np.arange(10.0), np.ones(10))[0][0])


def test_budget_metrics_counts_and_false_alarms():
    # 200 households, 1 % budget -> 2 inspected per month; two months
    n = 200
    y = np.zeros(n)
    y[[0, 1, 2]] = 1.0
    y[3] = np.nan                                                        # excluded (another attack)
    prim = np.arange(n, 0, -1).astype(float)                             # household 0 ranked first
    od = np.full(n, 30.0)
    months = [{"primary": prim, "tie": np.zeros(n), "eligible": np.ones(n, bool), "online_days": od, "y": y},
              {"primary": prim[::-1].copy(), "tie": np.zeros(n), "eligible": np.ones(n, bool), "online_days": od, "y": y}]
    lists = V.inspection_lists(months)
    bm = V.budget_metrics(lists)
    k = V.budget_k(0.01, n - 1)
    assert bm["inspected"] == 2 * k == 4
    assert bm["tp"] == 2 and bm["precision"] == pytest.approx(0.5)
    assert bm["thieves_found"] == 2 and bm["inspections_per_thief"] == pytest.approx(2.0)
    honest = int((y == 0).sum())
    assert bm["honest_day_rate"] == pytest.approx(2 * 30 / (2 * honest * 30))
    bm2 = V.budget_metrics(lists, np.full(n, 2))                         # every household twice (copies)
    assert (bm2["inspected"], bm2["tp"], bm2["thieves_found"]) == (8, 4, 4)
    assert bm2["inspections_per_thief"] == pytest.approx(2.0)
    assert bm2["honest_day_rate"] == pytest.approx(bm["honest_day_rate"])


def test_budget_metrics_reproduce_precision_at_budgets():
    rng = np.random.default_rng(5)
    n, days = 300, pd.date_range("2024-07-01", "2024-08-31", freq="D")
    flags = rng.choice([-1, 0, 1], (n, len(days)), p=[0.05, 0.75, 0.2]).astype(np.int8)
    scores = rng.normal(size=(n, len(days))).astype(np.float32)
    ids = [f"hh_{i:05d}" for i in range(n)]
    lab = pd.DataFrame({"thief": rng.random(n) < 0.1, "attack": "h1", "onset": pd.Timestamp("2024-03-01")}, index=ids)
    lab.loc[~lab.thief, "attack"] = None
    ref = V.precision_at_budgets(flags, scores, days, ids, lab, ("h1",), budgets=(0.05,))
    ms = V.monthly_shares(flags, scores, days)
    months = []
    for m, (share, mean, cnt) in ms.items():
        end = pd.Timestamp(days[days.month == m][-1])
        months.append({"primary": share, "tie": mean, "eligible": cnt > 0, "online_days": cnt,
                       "y": V.month_targets(lab, ids, ("h1",), end).to_numpy()})
    bm = V.budget_metrics(V.inspection_lists(months), budget=0.05)
    assert bm["precision"] == pytest.approx(ref["pooled"]["precision_at_0.05"]["p"])


# --------------------------------------------------------------------------
# runner registry
# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def runner():
    sys.path.insert(0, str(ROOT / "scripts"))
    import run_phase4b
    return run_phase4b


def test_configuration_count_and_components(runner):
    cfgs = runner.configurations()
    assert cfgs[0] == "C0" and len(cfgs) == 43 and len(set(cfgs)) == 43
    assert sum(c.startswith("C1__") for c in cfgs) == 6
    assert sum(c.startswith("C2__") for c in cfgs) == 6 and sum(c.startswith("C2lin__") for c in cfgs) == 6
    assert sum(c.startswith(("C3a", "C3b")) for c in cfgs) == 24
    assert runner.components("C3b__C2lin__t__w56") == ["C0", "C1__t__w56", "C2lin__t__w56"]
    assert runner.components("C3a__C2__size__whole") == ["C0", "C2__size__whole"]
    assert runner.components("twin:C3b__C2__t__w28") == ["C0", "C1twin__t__w28", "C2__t__w28"]
    assert runner.needs_balance("C3a__C2lin__t__w28") and not runner.needs_balance("C1__t__w28")


def test_group_folds_are_whole_groups_of_14(runner):
    src = pd.Series([f"H{i % 56:03d}" for i in range(560)])
    g, members = runner.group_folds(src)
    assert sorted(len(v) for v in members.values()) == [14, 14, 14, 14]
    assert pd.crosstab(src, g).astype(bool).sum(axis=1).eq(1).all()
    g2, _ = runner.group_folds(src)
    assert np.array_equal(g, g2)                                          # named stream: reproducible


def test_pooled_boot_point_resamples_and_stacking(runner):
    from sklearn.metrics import average_precision_score
    rng = np.random.default_rng(11)
    hs = {}
    for k, n in (("h1", 150), ("h2", 120)):
        y = (rng.random(n) < 0.15).astype(float)
        hs[k] = (y, np.round(rng.random(n) + 0.5 * y, 3), np.arange(n) + (0 if k == "h1" else 150))
    ones = np.ones((3, 270))
    r = runner.pooled_boot(hs, ones, folds=("h1", "h2"))
    y = np.concatenate([hs["h1"][0], hs["h2"][0]])
    s = np.concatenate([hs["h1"][1], hs["h2"][1]])
    assert r["point"]["average_precision"] == pytest.approx(average_precision_score(y, s))
    assert r["_boot"]["average_precision"] == pytest.approx([r["point"]["average_precision"]] * 3)
    assert r["_boot"]["recall_at_precision_0.5"] == pytest.approx([r["point"]["recall_at_precision_0.5"]] * 3)
    cnt = rng.integers(0, 3, (4, 270)).astype(float)
    rb = runner.pooled_boot(hs, cnt, folds=("h1", "h2"))
    for i in range(4):                                                   # the weights follow the folds' positions
        assert rb["_boot"]["average_precision"][i] == pytest.approx(average_precision_score(y, s, sample_weight=cnt[i]))


def test_c0_day_flag_rate_b_counts_honest_online_days_over_six_folds(runner):
    from types import SimpleNamespace
    ids = ["a", "b", "c"]
    flag = np.array([[1, 0, -1, 1], [1, 1, 1, 1], [0, 0, -1, -1]], dtype=np.int8)   # b is the thief
    sc = SimpleNamespace(ids=ids, c0={f: {"flag": flag} for f in runner.D.LOO_FOLDS})
    labels = pd.DataFrame({"thief": [False, True, False]}, index=["c", "b", "a"])   # reindexed to sc.ids
    r = runner._c0_day_flag_rate_b(sc, labels)
    n_folds = len(runner.D.LOO_FOLDS)
    assert (r["k"], r["n"]) == (2 * n_folds, 5 * n_folds)                # a: 2 of 3 online; c: 0 of 2
    assert r["p"] == pytest.approx(0.4) and r["lo"] < 0.4 < r["hi"]
