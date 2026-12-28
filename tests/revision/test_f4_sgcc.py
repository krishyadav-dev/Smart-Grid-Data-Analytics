"""Revision F4 (why C1 fails on SGCC): frozen-engine equality, peer groups, scores, statistics, decision rules,
training-label guard.  Synthetic data only; no SGCC label is read here."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.revision import f4_sgcc as F

ROOT = Path(__file__).resolve().parents[2]


def _script():
    spec = importlib.util.spec_from_file_location("revision_f4_sgcc", ROOT / "scripts" / "revision_f4_sgcc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _synthetic(n=60, days=120, seed=3):
    rng = np.random.default_rng(seed)
    x = rng.gamma(4.0, 1.2, size=(n, days))
    x[::7, 70:] *= 0.4                                  # a downward step in some rows
    x[3::11, 50:] *= 2.5                                # an upward step in others
    x[rng.random(x.shape) < 0.2] = np.nan               # offline days
    x[5] = np.nan                                       # an all-missing row
    x[rng.random(x.shape) < 0.05] = 0.0                 # zero days
    return x


def test_scan_whole_equals_frozen_c1_t_whole():
    from src.analytics import ntl_step as S
    x = _synthetic()
    g = F.random_groups(len(x), 15, np.random.default_rng(7))
    rows = np.arange(len(x))
    ref = S.c1_scores(pd.DataFrame(x, index=rows), pd.Series(g, index=rows), None)
    y = F.peer_ratio(x, g, chunk_groups=1)
    got = F.scan_whole(y, row_chunk=7)
    np.testing.assert_allclose(got["t"], ref["scores"][("t", "whole")].to_numpy(), rtol=0, atol=0)
    np.testing.assert_array_equal(got["has_step"], ref["scans"]["whole"]["has_step"])


def test_upward_scan_finds_the_upward_steps():
    rng = np.random.default_rng(4)
    x = rng.gamma(8.0, 1.0, size=(60, 120))
    rows_up = np.arange(3, 60, 10)
    x[rows_up, 50:] *= 2.5
    g = np.zeros(len(x), dtype=np.int64)
    y = F.peer_ratio(x, g)
    up = F.scan_whole(-y)
    assert (up["tau"][rows_up] >= 45).all() and (up["tau"][rows_up] <= 55).all()
    others = np.setdiff1d(np.arange(len(x)), rows_up)
    assert np.median(up["t"][rows_up]) > np.percentile(up["t"][others], 95)


def test_matched_groups_are_contiguous_in_level_and_near_equal():
    rng = np.random.default_rng(0)
    x = rng.gamma(2.0, 3.0, size=(1000, 40)) * rng.gamma(2.0, 1.0, size=(1000, 1))
    g = F.matched_groups(x, 100, np.random.default_rng(1))
    sizes = np.bincount(g)
    assert len(sizes) == 10 and sizes.max() - sizes.min() <= 1
    lev = F.consumer_level(x)
    for j in range(9):
        assert lev[g == j].max() <= lev[g == j + 1].min()


def test_level_score_sign_and_missing_row():
    y = np.array([[0.0, 0.0, 0.0], [np.log(0.5)] * 3, [np.nan] * 3])
    s = F.level_score(y)
    assert s[1] > s[0] and s[0] == 0.0 and s[2] == 0.0


def test_interior_linear_imputation_keeps_edges_missing():
    x = np.array([[np.nan, 1.0, np.nan, 3.0, np.nan], [2.0, np.nan, np.nan, 5.0, 6.0]])
    out = F.impute_interior_linear(x)
    assert np.isnan(out[0, 0]) and np.isnan(out[0, 4]) and out[0, 2] == 2.0
    np.testing.assert_allclose(out[1], [2.0, 3.0, 4.0, 5.0, 6.0])


def test_stratified_auc_single_stratum_and_pair_weighting():
    rng = np.random.default_rng(2)
    s, y = rng.random(400), (rng.random(400) < 0.3).astype(int)
    assert F.stratified_auc(s, y, np.zeros(400)) == pytest.approx(F.auc(s, y))
    # two strata, each perfectly ranked inside, but stratum 1 scores lower overall and holds more thieves
    s2 = np.r_[np.linspace(0.5, 1.0, 100), np.linspace(0.0, 0.4, 100)]
    y2 = np.r_[(np.arange(100) >= 90).astype(int), (np.arange(100) >= 50).astype(int)]
    st = np.r_[np.zeros(100), np.ones(100)]
    assert F.stratified_auc(s2, y2, st) == pytest.approx(1.0)
    assert F.auc(s2, y2) < 1.0


def test_stratum_percentile_ranks_within_stratum():
    s = np.array([5.0, 1.0, 3.0, 100.0, 200.0])
    st = np.array([0, 0, 0, 1, 1])
    p = F.stratum_percentile(s, st)
    np.testing.assert_allclose(p, [1.0, 1 / 3, 2 / 3, 0.5, 1.0])


def test_missing_strata_edges():
    ms = np.array([0.0, 0.01, 0.011, 0.1, 0.3, 0.31, 0.6, 0.61, 1.0])
    np.testing.assert_array_equal(F.missing_strata(ms), [0, 0, 1, 1, 2, 3, 3, 4, 4])


def test_training_labels_never_return_test_rows():
    flags = np.arange(10) % 2
    tr, te = np.array([0, 2, 3, 7, 8]), np.array([1, 4, 5, 6, 9])
    y = F.training_labels(tr, te, flags_loader=lambda: flags)
    np.testing.assert_array_equal(y, flags[tr])
    with pytest.raises(ValueError):
        F.training_labels(np.array([0, 1]), np.array([1, 2]), flags_loader=lambda: np.zeros(3))
    with pytest.raises(ValueError):
        F.training_labels(tr, te[:-1], flags_loader=lambda: flags)


def _ci(**kw):
    base = {"auc_c1_step_rows": [0.45, 0.52], "auc_level": [0.40, 0.45], "auc_missing_share": [0.48, 0.52],
            "diff_strat_minus_c1": [-0.01, 0.01], "diff_imp1_minus_c1": [-0.01, 0.01],
            "diff_imp2_minus_c1": [-0.01, 0.01], "diff_matched_minus_c1": [-0.01, 0.01], "auc_up_t": [0.45, 0.55]}
    base.update(kw)
    return base


def test_decision_rules():
    d = F.decide(_ci())
    assert not d["any_supported"]
    d = F.decide(_ci(auc_level=[0.52, 0.56]))
    assert d["a"]["supported"]
    d = F.decide(_ci(auc_level=[0.52, 0.56], auc_c1_step_rows=[0.51, 0.55]))
    assert not d["a"]["supported"]
    d = F.decide(_ci(auc_missing_share=[0.55, 0.6], diff_imp2_minus_c1=[0.001, 0.02]))
    assert d["b"]["supported"] and d["b"]["b3b_imputed_linear_gain"]
    d = F.decide(_ci(auc_missing_share=[0.40, 0.45], diff_strat_minus_c1=[0.01, 0.03]))
    assert d["b"]["supported"]
    d = F.decide(_ci(diff_strat_minus_c1=[0.01, 0.03]))
    assert not d["b"]["supported"]                    # no label-related missingness
    assert F.decide(_ci(diff_matched_minus_c1=[0.001, 0.01]))["c"]["supported"]
    assert F.decide(_ci(auc_up_t=[0.501, 0.6]))["d"]["supported"]


def test_bootstrap_same_resamples_and_skips_one_class():
    y = np.array([0, 0, 0, 1])
    s = np.array([0.1, 0.2, 0.3, 0.9])
    out = F.bootstrap({"a": lambda i: F.auc(s[i], y[i]), "b": lambda i: F.auc(-s[i], y[i])}, 4, y,
                      np.random.default_rng(0), 200)
    assert len(out["a"]) == len(out["b"]) < 200
    np.testing.assert_allclose(out["a"] + out["b"], 1.0)


def test_script_settings_and_design_lock_refuse_changed_script(tmp_path, monkeypatch):
    M = _script()
    st = M.settings()
    assert st["score_peers"] != st["dev_peers"] and "revision.e4" not in json_dump(st)
    monkeypatch.setattr(M, "DESIGN", tmp_path / "design.json")
    (tmp_path / "design.json").write_text('{"script_sha256_lf": "x", "module_sha256_lf": "y"}', encoding="utf-8")
    with pytest.raises(SystemExit):
        M._check_design()


def json_dump(o):
    import json
    return json.dumps(o)


def test_diagnose_and_score_end_to_end_on_synthetic(tmp_path, monkeypatch):
    """Runs both commands on a synthetic matrix with planted thieves (no SGCC file, no SGCC label)."""
    import json

    from src.analytics import evaluate as V
    M = _script()
    rng = np.random.default_rng(11)
    n, days = 400, 90
    x = rng.gamma(6.0, 1.0, size=(n, days))
    flags = (rng.random(n) < 0.15).astype(int)
    x[flags == 1, 45:] *= 0.5                           # planted downward steps
    x[rng.random(x.shape) < 0.1] = np.nan
    te = np.sort(rng.choice(n, 80, replace=False))
    tr = np.setdiff1d(np.arange(n), te)
    cnn = tmp_path / "cnn.npz"
    np.savez(cnn, test_rows=te, seed_1=rng.random(len(te)), seed_2=flags[te] + rng.random(len(te)))
    monkeypatch.setattr(F, "load_kwh", lambda path=None: x)
    monkeypatch.setattr(F, "split", lambda n_, check=True: (tr, te))
    monkeypatch.setattr(F, "GROUP_SIZE", 50)
    monkeypatch.setattr(F, "CNN_SCORES", cnn)
    monkeypatch.setattr(F, "training_labels", lambda a, b: flags[a])
    monkeypatch.setattr(V, "sgcc_full_flags", lambda p=None: flags)
    for k, v in {"OUT": tmp_path, "DESIGN": tmp_path / "design.json", "DIAGNOSIS": tmp_path / "diagnosis.json",
                 "SCORED": tmp_path / "scored_once.json", "RESULTS": tmp_path / "results.json",
                 "SCORES_NPZ": tmp_path / "s.npz", "N_DEV_DRAWS": 2, "N_SCORE_DRAWS": 2, "N_BOOT": 30,
                 "SWEEP": tmp_path / "sweep.json", "SWEEP_WINDOWS": (90, 40), "SWEEP_GROUPS": (20,),
                 "N_SWEEP_BOOT": 20}.items():
        monkeypatch.setattr(M, k, v)
    (tmp_path / "design.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(M, "_check_design", lambda: {})
    monkeypatch.setattr(M, "_git", lambda *a: "deadbeef")
    monkeypatch.setattr(M, "_committed", lambda p: "deadbeef")
    assert M.cmd_diagnose() == 0
    d = json.loads((tmp_path / "diagnosis.json").read_text(encoding="utf-8"))
    assert d["test_labels_read"] is False and d["data"]["training_rows"] == len(tr)
    assert d["point_draw0"]["c1_frozen"]["auc"] > 0.8          # planted steps are found
    with pytest.raises(SystemExit):
        M.cmd_diagnose()                                       # once only
    # force every variant so the sweep and scoring paths are exercised whatever the synthetic decision was
    d["decision"]["variants_to_score"] = ["a_level", "b1_c1_imputed_zheng_eq1", "b2_c1_imputed_linear",
                                          "b3_c1_stratum_percentile", "c_c1_matched", "d_up_t"]
    (tmp_path / "diagnosis.json").write_text(json.dumps(d), encoding="utf-8")
    assert M.cmd_sweep() == 0
    sw = json.loads((tmp_path / "sweep.json").read_text(encoding="utf-8"))
    assert len(sw["rows"]) == 3 and sw["rows"][0]["c1_frozen"]["auc"] > 0.8
    assert sw["breaking_point"]["c1_frozen|window"] in (None, 40)
    assert M.cmd_score() == 0
    r = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert set(r["verdict"]) == set(d["decision"]["variants_to_score"])
    assert r["scores"]["c1_frozen"]["mean_and_range"]["auc"]["mean"] > 0.8
    assert r["bootstrap"]["levels"]["bonferroni"] == pytest.approx(1 - 0.05 / 6)
    with pytest.raises(SystemExit):
        M.cmd_score()                                          # once only
