"""Revision E4 (C1 on real SGCC labels): peer groups, chunked C1 equality with the frozen engine, metrics.

Synthetic data only; no SGCC label is read here."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("revision_e4_sgcc_c1", ROOT / "scripts" / "revision_e4_sgcc_c1.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load()


def test_random_groups_partition_near_equal():
    g = E.random_groups(1003, 100, np.random.default_rng(1))
    sizes = np.bincount(g)
    assert len(sizes) == 10 and sizes.sum() == 1003
    assert sizes.max() - sizes.min() <= 1


def test_random_groups_small_n_gives_one_group():
    assert set(E.random_groups(30, 448, np.random.default_rng(0))) == {0}


def test_peer_groups_named_streams_are_reproducible_and_distinct():
    a, b = E.peer_groups(5000, 448, 0), E.peer_groups(5000, 448, 0)
    c = E.peer_groups(5000, 448, 1)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def _synthetic(n=60, days=120, seed=3):
    rng = np.random.default_rng(seed)
    x = rng.gamma(4.0, 1.2, size=(n, days))
    x[::7, 70:] *= 0.4                                  # a downward step in some rows
    x[rng.random(x.shape) < 0.2] = np.nan               # offline days
    x[5] = np.nan                                       # an all-missing row
    x[rng.random(x.shape) < 0.05] = 0.0                 # zero days
    return x


def test_chunked_c1_equals_frozen_engine_on_whole_frame():
    from src.analytics import ntl_step as S
    x = _synthetic()
    groups = E.random_groups(len(x), 15, np.random.default_rng(7))
    got = E.c1_all_configs(x, groups, chunk_groups=1)
    rows = np.arange(len(x))
    ref = S.c1_scores(pd.DataFrame(x, index=rows), pd.Series(groups, index=rows), None)
    for k in E.CONFIG_KEYS:
        np.testing.assert_array_equal(got["scores"][k], ref["scores"][k].to_numpy())
    np.testing.assert_array_equal(got["has_step_whole"], ref["scans"]["whole"]["has_step"])
    assert got["scores"][("t", "whole")][5] == 0.0      # no located step scores 0 (engine rule)


def test_frozen_c1_is_t_whole():
    c = E.frozen_c1()
    assert c["configuration"] == "C1__t__whole" and c["score"] == "t" and c["window"] == "whole"


def test_precision_top_and_metrics():
    y = np.array([1, 0, 0, 1, 0, 0, 0, 0, 0, 0])
    s = np.array([9, 8, 1, 7, 2, 3, 4, 5, 6, 0], float)
    assert E.precision_top(s, y, 0.2) == 0.5
    m = E.metrics(s, y)
    assert m["n"] == 10 and m["thieves"] == 2
    assert 0.0 <= m["auc"] <= 1.0 and 0.0 <= m["ap"] <= 1.0


def test_bootstrap_paired_difference_of_identical_scores_is_zero():
    rng = np.random.default_rng(0)
    y = (rng.random(300) < 0.2).astype(int)
    s = rng.random(300) + y
    out = E.bootstrap({"a": s, "b": s.copy()}, y, [("a", "b")], n_boot=50)
    assert out["resamples"] == 50
    assert out["paired_difference_ci95"]["a - b"]["auc"] == [0.0, 0.0]
    lo, hi = out["ci95"]["a"]["auc"]
    assert lo <= hi


def test_design_matches_script_when_frozen():
    if not E.DESIGN.exists():
        pytest.skip("design.json not written yet")
    d = json.loads(E.DESIGN.read_text(encoding="utf-8"))
    E._check_design()
    assert d["settings"]["group_size"] == E.GROUP_SIZE
