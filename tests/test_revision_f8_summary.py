"""F8: results.json must be exactly what scripts/revision_f8_summary.py derives from candidates.json."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
F8 = ROOT / "results" / "revision" / "f8"


def _module():
    spec = importlib.util.spec_from_file_location("revision_f8_summary", ROOT / "scripts" / "revision_f8_summary.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_passes_rule():
    m = _module()
    assert m.passes("yes") and m.passes("yes (by design)") and m.passes("n/a") and m.passes("done")
    assert not m.passes("no") and not m.passes("partial") and not m.passes("not read") and not m.passes("probably")


def test_results_match_candidates():
    m = _module()
    cands = json.loads((F8 / "candidates.json").read_text(encoding="utf-8"))
    stored = json.loads((F8 / "results.json").read_text(encoding="utf-8"))
    assert stored == m.summarise(cands)


def test_every_candidate_is_complete():
    cands = json.loads((F8 / "candidates.json").read_text(encoding="utf-8"))
    required = {"id", "name", "owner_publisher", "url", "sources_read", "licence_terms", "registration", "measured",
                "sampling", "labels", "size", "region_voltage", "engine", "effort", "caveats", "screening", "class"}
    ids = [c["id"] for c in cands["candidates"]]
    assert len(ids) == len(set(ids))
    for c in cands["candidates"]:
        assert required <= set(c), c["id"]
        assert set(c["screening"]) == set(cands["screening_criteria_our_choice"]), c["id"]
    assert set(cands["future_work_ranked"]) <= set(ids)
    assert cands["near_qualifier"] in ids
    # No candidate is declared usable unless it passes every screening criterion.
    passing = set(_module().summarise(cands)["candidates_passing_all_screening_criteria"])
    assert set(cands["usable_within_revision"]) <= passing
