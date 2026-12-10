"""F4 interval addenda (added after results, descriptive): the resampling helpers, and the stored
addendum file against the stored Stage 5 summaries (point estimates unchanged)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from src.analytics import evaluate as V

ROOT = Path(__file__).resolve().parents[2]
ADD = ROOT / "results" / "layer3_v2" / "interval_addenda.json"


def test_cluster_counts_resample_whole_groups():
    group_of = np.repeat(np.arange(5), [3, 1, 4, 2, 6])             # 5 groups of unequal size
    rng = np.random.default_rng(1)
    for _ in range(20):
        c = V.cluster_counts(group_of, 5, rng)
        per_group = [set(c[group_of == g]) for g in range(5)]
        assert all(len(s) == 1 for s in per_group)                  # a group is taken as a whole
        assert sum(next(iter(s)) for s in per_group) == 5           # 5 groups drawn


def test_block_counts_blocks_and_totals():
    rng = np.random.default_rng(2)
    for n, b in ((184, 7), (10, 7), (5, 7), (7, 7)):
        c = V.block_counts(n, b, rng)
        assert c.shape == (n,) and c.sum() == n and (c >= 0).all()
    assert (V.block_counts(7, 7, rng) == 1).all()                    # one block, the only start
    # with blocks of 7 over 14 days every draw is two whole blocks cut to 14 days: no day is taken more than twice
    assert max(V.block_counts(14, 7, rng).max() for _ in range(50)) <= 2


def test_mcnemar_exact_matches_binomial():
    from scipy.stats import binomtest
    for b, c in ((29, 5), (3, 3), (0, 7), (10, 4), (0, 0)):
        p = V.mcnemar_exact(b, c)["p_two_sided"]
        want = 1.0 if b + c == 0 else binomtest(min(b, c), b + c, 0.5).pvalue
        assert p == pytest.approx(want, rel=1e-9, abs=1e-12)


def test_paired_accuracy_bootstrap_extremes_and_identity():
    rng = np.random.default_rng(3)
    ok = rng.random(100) < 0.7
    same = V.paired_accuracy_bootstrap(ok, ok, np.random.default_rng(4), n=200)
    assert same["point"] == 0 and same["ci95"] == [0.0, 0.0] and same["mcnemar"]["p_two_sided"] == 1.0
    best = V.paired_accuracy_bootstrap(np.ones(100, bool), np.zeros(100, bool), np.random.default_rng(4), n=200)
    assert best["point"] == 1.0 and best["ci95"] == [1.0, 1.0] and best["mcnemar"]["p_two_sided"] < 1e-20
    partial = V.paired_accuracy_bootstrap(ok, ~ok & (np.arange(100) % 2 == 0), np.random.default_rng(5), n=500)
    lo, hi = partial["ci95"]
    assert lo <= partial["point"] <= hi


def test_source_groups_are_the_56_sources():
    g = V.load_source_groups(ROOT / "results" / "year_2024_v2")
    assert len(g) == 5824 and g.nunique() == 56


def test_selection_file_is_in_the_leakage_list():
    from src.analytics import leakage as L
    assert "selection_v2.parquet" in L.LABEL_FILES


@pytest.mark.skipif(not ADD.exists(), reason="results/layer3_v2/interval_addenda.json not generated")
def test_addendum_file_keeps_every_stored_point_estimate():
    a = json.loads(ADD.read_text(encoding="utf-8"))
    ntl = json.loads((ROOT / "results" / "layer3_v2" / "ntl" / "summary.json").read_text(encoding="utf-8"))
    flt = json.loads((ROOT / "results" / "layer3_v2" / "fault" / "summary.json").read_text(encoding="utf-8"))
    assert "added after results" in a["label"] and "descriptive" in a["label"] and a["resamples"] == 2000
    # detector: macro (pre-registered) point values are the stored ones
    for variant in ("update", "static"):
        for grp, key in (("energy_theft_h1_h4", "macro_energy_theft_h1_h4"), ("tariff_shift_h5_h6", "macro_tariff_shift_h5_h6")):
            d = a["detector"]["variants"][variant][grp]
            st = ntl["jokar"][variant]["ungated"][key]
            for k in ("precision", "recall", "f1", "average_precision"):
                assert d["point"]["macro_pre_registered"][k] == pytest.approx(st[k], rel=1e-9)
                lo, hi = d["ci95"]["macro_pre_registered"][k]
                assert lo <= hi
    u = a["detector"]["variants"]["update"]["energy_theft_h1_h4"]
    assert u["point"]["budget_1pct"]["macro"] == pytest.approx(
        ntl["jokar"]["update"]["precision_at_budgets"]["macro_energy_theft_h1_h4"]["precision_at_0.01"], rel=1e-9)
    pf = ntl["jokar"]["update"]["ungated"]["per_fold"]
    tp = sum(pf[f]["tp"] for f in ("h1", "h2", "h3", "h4"))
    fp = sum(pf[f]["fp"] for f in ("h1", "h2", "h3", "h4"))
    assert u["point"]["pooled"]["precision"] == pytest.approx(tp / (tp + fp))
    # balances: bias and MAE points are the stored ones
    for w in ("jul_dec_test", "jan_jun_reference"):
        for name, x in a["balance"]["feeder"][w].items():
            st = ntl["balance"]["feeder"][w][name]
            assert x["bias_kwh"]["point"] == st["bias_kwh"] and x["mae_kwh"]["point"] == st["mae_kwh"]
            assert x["bias_kwh"]["ci95"][0] <= x["bias_kwh"]["ci95"][1]
        for name, subs in a["balance"]["dt"][w].items():
            for sub, x in subs.items():
                st = ntl["balance"]["dt"][w][name][sub]
                assert x["bias_kwh"]["point"] == st["bias_kwh"] and x["mae_kwh"]["point"] == st["mae_kwh"]
    # fault zone: the counts are the stored ones and the discordant pairs account for the difference
    z = a["fault_zone"]["difference_engine_minus_baseline"]
    assert (z["a_correct"], z["b_correct"]) == (flt["zone"]["accuracy"]["k"], flt["zone"]["baseline_deepest_dt_accuracy"]["k"])
    assert z["mcnemar"]["b"] - z["mcnemar"]["c"] == z["a_correct"] - z["b_correct"]
    assert z["point"] == pytest.approx((z["a_correct"] - z["b_correct"]) / 100)
