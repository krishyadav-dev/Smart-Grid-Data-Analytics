"""E6a test-half results: the summary file agrees with the per-variant run files it was built from."""

import json
from pathlib import Path

import pytest

from src.revision import e6_perturb as P

ROOT = Path(__file__).resolve().parents[2]
E6 = ROOT / "results" / "revision" / "e6"
RESULTS = E6 / "results.json"

pytestmark = pytest.mark.skipif(not RESULTS.exists(), reason="E6a test-half results not produced")


def _run(vid):
    return json.loads((E6 / "variants" / vid / "run.json").read_text(encoding="utf-8"))


def test_all_variants_present_and_on_preregistered_commit():
    res = json.loads(RESULTS.read_text(encoding="utf-8"))
    assert res["missing_variants"] == []
    assert [r["variant"] for r in res["variants"]] == list(P.VARIANTS)
    pre = {_run(v)["preregistration_commit"] for v in P.VARIANTS}
    assert len(pre) == 1 and None not in pre


def test_summary_rows_equal_run_files():
    res = json.loads(RESULTS.read_text(encoding="utf-8"))
    for row in res["variants"]:
        r = _run(row["variant"])
        for k, n in r["headline"].items():
            assert row[k] == n
        assert row["asserts_passed"] == r["asserts_passed"]
        assert r["half"] == "test"


def test_base_reproduces_stored_records_and_frozen_scores():
    r = _run("base")
    assert r["reproduction"]["passed"]
    assert r["reproduces_frozen_test_scores"]["equal"]
    frozen = json.loads((ROOT / "results" / "layer3_v2" / "fault" / "summary.json").read_text(encoding="utf-8"))
    assert r["headline"]["zone_k"] == frozen["zone"]["accuracy"]["k"]


def test_descriptive_matches_runs():
    p = E6 / "descriptive.json"
    if not p.exists():
        pytest.skip("descriptive file not produced")
    d = json.loads(p.read_text(encoding="utf-8"))
    for vid, x in d["variants"].items():
        assert len(x["faults_detected_at_or_after_breaker"]) == \
            _run(vid)["score"]["detected_before_breaker_clears"]["at_or_after"]
