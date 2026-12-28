"""F5b review fixes (scripts/revision_f5b_review.py): lossless sparse form of the scoring arrays, the
comparison helper, and checks on the committed review records (no thermal run)."""

import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "revision" / "f5b"


@pytest.fixture(scope="module")
def rv():
    spec = importlib.util.spec_from_file_location("revision_f5b_review_t", ROOT / "scripts" / "revision_f5b_review.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _read(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def test_sparse_round_trip_is_exact(rv):
    rng = np.random.default_rng(5)
    a = np.full((244, 13), np.nan)
    idx = rng.integers(0, 244 * 13, 40)
    a.flat[idx] = rng.uniform(0, 1440, 40)
    a[0, 0] = 0.1 + 0.2                      # a float whose repr is long
    back = rv.from_sparse(json.loads(json.dumps(rv.to_sparse(a))), a.shape)
    assert rv.arrays_equal(a, back)
    assert rv.to_sparse(np.full((3, 2), np.nan)) == []


def test_deep_equal_nan_and_differences(rv):
    assert rv.deep_equal({"a": [1.0, float("nan")]}, {"a": [1.0, float("nan")]}) == []
    assert rv.deep_equal({"a": 1}, {"a": 2}) == [".a: 1 != 2"]
    assert rv.deep_equal({"a": 1}, {"b": 1}) != []
    assert rv.deep_equal([1, 2], [1]) == [" length"]


def test_year_rule_provenance_is_round1_sealed_years(rv):
    prov = rv.year_rule_provenance(_read("design_years.json"), _read("dev_sweep.json"))
    assert prov["years"] == list(range(2015, 2024))
    assert prov["equals_design_per_year_dev_counts"]


def test_audit_records_by_construction_and_erratum():
    a = _read("review_audit.json")
    f1 = a["finding_1_sample_size_from_round1_sealed_counts"]
    design = _read("design_years.json")
    row = next(r for r in design["result"]["table"] if r["n_years"] == design["result"]["chosen_n_years"])
    assert f1["design_pass_probability_at_chosen_n"]["p_poisson"] == row["p_poisson"] >= 0.95
    assert f1["P1_P2_informative"] is False
    assert f1["informative_results"]["secondary_B_passed"] is False
    f2 = a["finding_2_preregistration_text_erratum"]
    assert f2["pooled_years_consistent"] and f2["numbers_affected"] == 0
    assert all(f2["stale_text_present"].values())       # the frozen file still holds the stale text (not edited)


def test_pooled_years_exclude_round1_sealed_years():
    pre = _read("preregistration.json")
    scores = _read("part2_scores.json")
    assert scores["pooled_years"] == pre["sealed_set"]["weather_years"] == list(range(1992, 2015))
    assert not set(scores["pooled_years"]) & set(range(2015, 2024))


def test_committed_sparse_matches_npz_when_present(rv):
    meta, origins, years = rv.load_sparse()
    assert len(origins) == 244 and meta["shape"] == [244, 13]
    assert sorted(years) == [str(y) for y in range(1992, 2015)]
    assert meta["finite_entries"] == sum(int(np.isfinite(a).sum()) for ys in years.values() for a in ys.values())
    for y, src in meta["source_npz"].items():
        p = ROOT / src["file"]
        if not p.exists():
            pytest.skip("npz files are git-ignored and absent here")
        z = np.load(p)
        assert all(rv.arrays_equal(years[y][k], z[k]) for k in years[y])


def test_rescore_check_equal():
    rc = _read("review_rescore_check.json")
    assert rc["sets_equal_to_part2_scores"] is True and rc["n_differences"] == 0
    assert not math.isnan(rc["elapsed_s"])
