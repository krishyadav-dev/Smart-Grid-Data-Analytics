"""E0 numbers sheet: every key resolves, every stored value equals the value in its source file.

The sheet (results/revision/e0/numbers.json) is written by scripts/revision_numbers.py.  These tests
re-read every source file by key and compare with the stored value, recompute the derived values,
and check the guardrail-G1 rules (v2 inputs, one v1 file, v1 keys limited to addendum J1).
"""

import importlib.util
import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHEET = ROOT / "results" / "revision" / "e0" / "numbers.json"


def _load_script():
    spec = importlib.util.spec_from_file_location("revision_numbers", ROOT / "scripts" / "revision_numbers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load_script()


def _sheet():
    if not SHEET.exists():
        pytest.skip("numbers.json not generated yet")
    return json.loads(SHEET.read_text(encoding="utf-8"))


def _inputs_present():
    return all((ROOT / rel).exists() for rel, _ in R.FILES.values())


needs_inputs = pytest.mark.skipif(not _inputs_present(), reason="v2 inputs (git-ignored) not present")


def _same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isclose(a, b, rel_tol=0,
                                                                                            abs_tol=0)
    return a == b


@needs_inputs
def test_every_key_resolves():
    for e in R.ENTRIES:
        R.resolve(R.load(e["file"]), e["path"])  # raises KeyError / IndexError on a missing key


@needs_inputs
def test_stored_values_equal_source_values():
    s = _sheet()
    assert [e["id"] for e in s["entries"]] == [e["id"] for e in R.ENTRIES]
    for row in s["entries"]:
        short = row["file_short"]
        assert row["file"] == R.FILES[short][0]
        v = R.resolve(R.load(short), row["key_path"])
        assert _same(v, row["value"]), (row["id"], v, row["value"])
        assert row["key"] == R.key_str(row["key_path"])


@needs_inputs
def test_input_hashes_unchanged():
    s = _sheet()
    for short, f in s["files"].items():
        assert R.sha256_text(ROOT / f["path"]) == f["sha256_crlf_normalised"], short


@needs_inputs
def test_derived_values_recompute():
    s = _sheet()
    by_id = {e["id"]: e["value"] for e in s["entries"]}
    by_id.update({c["id"]: c["value"] for c in s["computed"]})
    fns = {d[0]: d for d in R.DERIVED}
    for d in s["derived"]:
        _, _, formula, inputs, fn, _ = fns[d["id"]]
        assert d["formula"] == formula and d["inputs"] == list(inputs)
        if fn is None:
            continue
        val = fn(*(by_id[i] for i in inputs))
        by_id[d["id"]] = val
        assert _same(val, d["value"]), d["id"]


def test_g1_one_v1_file_and_only_addendum_j1():
    v1 = [rel for rel, ds in R.FILES.values() if ds == "v1"]
    assert v1 == ["results/layer3/ntl_inj2/summary.json"]
    for e in R.ENTRIES:
        if R.FILES[e["file"]][1] == "v1":
            assert tuple(e["path"][:2]) == ("addendum_j", "j1_shape_similarity")
    for rel, ds in R.FILES.values():
        if ds == "v2":
            assert "_v2" in rel or rel.startswith(("results/final/phase4/", "results/final/phase6/"))


@needs_inputs
def test_section5_corrections_hold():
    """Plan section 5, checked against the sheet."""
    s = _sheet()
    v = {e["id"]: e["value"] for e in s["entries"]}
    v.update({d["id"]: d["value"] for d in s["derived"]})
    assert round(v["fault.min_head_rho_no_dip"], 3) == 2.327 and v["fault.rho_star"] == 2.0
    assert v["fault.min_head_rho_at_event"] == 152
    assert round(v["v1.j1_simulated_within_month_corr_median"], 5) == 0.99989
    assert round(v["v1.j1_emarc_within_month_corr_median"], 4) == 0.5102
    assert (v["era5.grid_lat"], v["era5.grid_lon"]) == (28.5, 77.25)
    assert (v["era5.target_lat"], v["era5.target_lon"]) == (28.6, 77.2)
    assert round(v["derived.relay_is_over_v1_peak"], 6) == 1.2
    assert round(v["derived.relay_is_over_v2_peak"], 3) == 1.478
    assert math.isclose(v["derived.relay_is_over_v2_peak"], v["relay.is_over_v2_peak"], rel_tol=1e-12)
    assert v["derived.precision_coincidence_abs_diff"] == 0
    assert round(v["p4.baseline_precision_at_1pct"], 4) == 0.3017
    assert round(v["detector.update_macro_ap_h1_h4"], 3) == 0.254
    assert round(v["detector.static_macro_ap_h1_h4"], 3) == 0.215
    assert v["loading.dt_634_1_name"] == "dt_634_1" and v["loading.dt_634_1_v2_max_a_pu"] == 1.081
    assert v["derived.loading_max_v2_pu_all_dts"] == 1.081
    assert v["loading.dt_652_1_name"] == "dt_652_1"


def test_key_str_renders_indices_and_dotted_keys():
    assert R.key_str(("a", "b", 0, "c")) == "a.b[0].c"
    assert R.key_str(("x", "precision_at_0.01")) == "x.precision_at_0.01"


@pytest.mark.skipif(not all((ROOT / p).exists() for p in R.V2_FRAMES.values()), reason="v2 frames not present")
def test_computed_kp_maxima_recompute():
    s = _sheet()
    if not s["computed"]:
        pytest.skip("sheet written with --no-frames")
    for c in s["computed"]:
        kind = c["id"].rsplit("_", 1)[1]
        r = R.kp_max(R.V2_FRAMES[kind])
        assert r == c["detail"], c["id"]
        assert r["value"] == c["value"]


# The numbers as written in the plan (sections 4 E0 and 5), each with the precision the plan quotes.
PLAN_VALUES = [
    ("fault.zone_k", 91, 0), ("fault.zone_baseline_k", 67, 0), ("fault.zone_diff_point", 0.24, 2),
    ("fault.zone_diff_ci_lo", 0.14, 2), ("fault.zone_diff_ci_hi", 0.34, 2), ("fault.mcnemar_b", 29, 0),
    ("fault.mcnemar_c", 5, 0), ("fault.mcnemar_p", 3.9e-5, 6), ("fault.type4_k", 90, 0),
    ("fault.no_dip_detected_k", 11, 0), ("fault.min_head_rho_no_dip", 2.327, 3), ("derived.rho_margin", 0.327, 3),
    ("balance.annual_estimate_mwh", 171.90, 2), ("balance.annual_truth_h1_h4_mwh", 169.78, 2),
    ("balance.annual_un_netted_C_mwh", 397.57, 2), ("balance.dt_day_corr_lambda0", 0.945, 3),
    ("detector.update_macro_ap_h1_h4", 0.254, 3), ("detector.update_macro_ap_ci_lo", 0.202, 3),
    ("detector.update_macro_ap_ci_hi", 0.343, 3), ("detector.update_precision_at_1pct", 0.299, 3),
    ("detector.budget_prevalence_h1_h4", 0.0125, 4), ("detector.update_ap_h1", 0.114, 3),
    ("detector.update_ap_h2", 0.291, 3), ("detector.update_ap_h3", 0.322, 3), ("detector.update_ap_h4", 0.289, 3),
    ("detector.update_ap_h5", 0.288, 3), ("detector.update_ap_h6", 0.382, 3),
    ("detector.honest_day_rate_update", 0.382, 3), ("detector.static_macro_ap_h1_h4", 0.215, 3),
    ("p4.c1_macro_ap", 0.408, 3), ("p4.baseline_macro_ap", 0.242, 3), ("p4.diff_macro_ap", 0.166, 3),
    ("p4.diff_macro_ap_ci_lo", 0.062, 3), ("p4.diff_macro_ap_ci_hi", 0.383, 3),
    ("p4.c1_precision_at_1pct", 0.29938, 5), ("p4.baseline_precision_at_1pct", 0.3017, 4),
    ("p4.c1_thieves_found", 105, 0), ("p4.baseline_thieves_found", 210, 0),
    ("thermal.peak_theta_h_c", 78.35, 2), ("thermal.events_98_main", 0, 0), ("thermal.events_98_table_e1", 0, 0),
    ("thermal.persistence_minus_lstm_k", 0.101, 3), ("thermal.persistence_minus_lstm_ci_lo", 0.073, 3),
    ("thermal.persistence_minus_lstm_ci_hi", 0.133, 3), ("cv.twins_same_dt_share", 0.619, 3),
    ("cv.V3_simulated", 0.633, 3), ("cv.V3_emarc", 0.805, 3),
    ("relay.is_a", 261.95, 2), ("relay.v1_peak_carried_in_v2_summary_a", 218.288, 3),
    ("relay.v2_max_head_load_current_a", 177.28, 2), ("derived.relay_is_over_v2_peak", 1.478, 3),
    ("derived.relay_is_rederived_from_v2_a", 212.73, 2), ("derived.relay_ef_rederived_from_v2_a", 53.18, 2),
    ("era5.t2m_min_c", 4.66, 2), ("era5.t2m_max_c", 46.46, 2),
    ("computed.kp_max_metered", 1.0764, 4), ("derived.thermal_k_limit_over_metered_kp_max", 1.39, 2),
]


@needs_inputs
def test_plan_values_match_at_plan_precision():
    s = _sheet()
    v = {e["id"]: e["value"] for e in s["entries"]}
    v.update({d["id"]: d["value"] for d in s["derived"]})
    v.update({c["id"]: c["value"] for c in s["computed"]})
    bad = [(k, v.get(k), x) for k, x, n in PLAN_VALUES if k in v and round(v[k], n) != x]
    missing = [k for k, _, _ in PLAN_VALUES if k not in v and not k.startswith(("computed.", "derived.thermal"))]
    assert not bad and not missing, (bad, missing)
