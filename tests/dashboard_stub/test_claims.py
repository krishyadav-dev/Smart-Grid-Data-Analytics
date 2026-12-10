"""Phase 5: every figure in claims.json that has a 'check' equals its result file (tests may read result files; the stub
never does)."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLAIMS = json.loads((ROOT / "src" / "dashboard_stub" / "claims.json").read_text(encoding="utf-8"))
CHECKS = [(k, m["name"], c) for k, e in CLAIMS.items() if not k.startswith("_")
          for m in e["metrics"] for c in (m.get("check"), m.get("check2")) if c]


def test_every_engine_has_metrics_sources_and_a_cannot_claim():
    for k, e in CLAIMS.items():
        if k.startswith("_"):
            continue
        assert e["metrics"] and e["cannot_claim"] and e["tested_on"] and e["engine"], k
        assert all(m["source"] and m["value"] for m in e["metrics"]), k


@pytest.mark.parametrize("key,name,check", CHECKS, ids=lambda x: x if isinstance(x, str) else None)
def test_check_matches_the_result_file(key, name, check):
    p = ROOT / check["file"]
    if not p.exists():
        pytest.skip(f"{check['file']} absent")
    x = json.loads(p.read_text(encoding="utf-8"))
    for part in check["path"].split("/"):
        x = x[part]
    assert x == pytest.approx(check["value"], abs=check.get("tol", 1e-9)), (key, name)


def test_lv_precision_arithmetic():
    p = ROOT / "results" / "final" / "phase3" / "test_results.json"
    if not p.exists():
        pytest.skip("phase 3 results absent")
    nom = json.loads(p.read_text(encoding="utf-8"))["members"]["nominal"]
    assert round(1 - nom["false_incident_ops"] / nom["predicted_ops"], 3) == 0.887
    assert "0.887" in CLAIMS["lv_outage"]["metrics"][1]["value"]


def test_c1_false_inspections_arithmetic():
    p = ROOT / "results" / "final" / "phase4" / "test_results.json"
    if not p.exists():
        pytest.skip("phase 4 results absent")
    m = json.loads(p.read_text(encoding="utf-8"))["main_table_by_lambda_true_pct"]["0"]["method"]["pooled"]
    assert m["inspections"] - m["tp"] == 908 and "908 of 1,296" in json.dumps(CLAIMS["theft_c1"])
