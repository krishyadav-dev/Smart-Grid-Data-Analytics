"""E6a perturbation helpers (src/revision/e6_perturb.py): variant list, relay rules, network changes, labels."""

import json
import math
from pathlib import Path

import pytest

from src.data_source import faults as F
from src.revision import e6_perturb as P

ROOT = Path(__file__).resolve().parents[2]


def test_variant_list_is_the_preregistered_one():
    assert list(P.VARIANTS) == ["base", "base_regulated", "lines_x0.5", "lines_x2", "ssc_+50pct", "ssc_-50pct",
                                "load_x0.5", "load_x1.3", "tms_0.05", "tms_0.2", "relay_v2peak"]
    pre = ROOT / "results" / "revision" / "e6" / "preregistration.json"
    if pre.exists():
        d = json.loads(pre.read_text(encoding="utf-8"))
        assert [v["vid"] for v in d["variants"]] == list(P.VARIANTS)


def test_every_reference_exists_and_network_variants_regulate():
    for v in P.VARIANTS.values():
        assert v.reference in P.VARIANTS
        if v.line_factor != 1 or v.ssc_factor != 1 or v.load_factor != 1:
            assert v.tap == "regulated" and v.reference == "base_regulated"
        if v.relay != "frozen":
            assert v.tap == "cached" and v.reference == "base"


def test_relay_rules():
    base = P.frozen_relay()
    assert base.is_a == pytest.approx(261.9461032536608) and base.tms == 0.1
    t = P.variant_relay(P.VARIANTS["tms_0.05"])
    assert (t.tms, t.ef_tms, t.is_a, t.ef_is_a) == (0.05, 0.05, base.is_a, base.ef_is_a)
    r = P.variant_relay(P.VARIANTS["relay_v2peak"])
    assert r.is_a == pytest.approx(212.7319, abs=1e-3) and r.ef_is_a == pytest.approx(53.1830, abs=1e-3)
    assert r.tms == base.tms and r.breaker_s == base.breaker_s
    e = P.engine_relay(r)
    assert (e.k, e.alpha) == (0.14, 0.02)


def test_v2_peak_constant_matches_the_stored_v2_summary():
    s = ROOT / "results" / "faults_2024_v2" / "summary.json"
    if not s.exists():
        pytest.skip("v2 fault summary not present")
    d = json.loads(s.read_text(encoding="utf-8"))
    assert d["max_head_load_current_year_cache_a"] == P.V2_PEAK_HEAD_A


def test_perturb_network_scales_lines_and_source_only():
    from src.data_source.feeder_model import build_network
    a = build_network("B")
    b = build_network("B")
    P.perturb_network(b, P.VARIANTS["lines_x2"])
    assert (b.line.length_km / a.line.length_km).round(12).eq(2.0).all()
    assert (b.ext_grid.s_sc_max_mva == a.ext_grid.s_sc_max_mva).all()
    c = build_network("B")
    P.perturb_network(c, P.VARIANTS["ssc_-50pct"])
    assert float(c.ext_grid.s_sc_max_mva.iloc[0]) == pytest.approx(0.5 * float(a.ext_grid.s_sc_max_mva.iloc[0]))
    assert (c.line.length_km == a.line.length_km).all()


def test_g1_rejects_non_v2_paths():
    with pytest.raises(ValueError):
        P._assert_v2(ROOT / "results" / "year_2024")
    assert P._assert_v2(P.V2_CACHE) == P.V2_CACHE


def test_variant_labels_follow_the_simulated_clearing():
    import pandas as pd
    if not P.V2_LABELS.exists():
        pytest.skip("v2 labels not present")
    from src.analytics import evaluate as V
    lab0 = V.load_labels(P.V2_LABELS)
    fid = int(lab0.index[lab0.kind == "fault"][0])
    sim = pd.DataFrame([{"event_id": fid, "kind": "fault", "t_clear_s": math.inf, "element": "none"}])
    lab = P.variant_labels(sim)
    assert lab.at[fid, "element"] == "none"
    assert lab.at[fid, "win_end_ms"] - lab.at[fid, "win_start_ms"] == sum(F.burst_lengths(math.inf)) * F.SAMPLE_MS
    other = lab.index[lab.index != fid]
    assert (lab.loc[other, "win_end_ms"] == lab0.loc[other, "win_end_ms"]).all()


def test_paired_vs_reference_counts_discordant_faults():
    a = {"per_fault": {"1": {"zone_ok": True}, "2": {"zone_ok": False}, "3": {"zone_ok": True}}}
    b = {"per_fault": {"1": {"zone_ok": True}, "2": {"zone_ok": True}, "3": {"zone_ok": False}}}
    r = P.paired_vs_reference(a, b, "zone_ok")
    assert r["changed_faults"] == [2, 3] and r["mcnemar"]["b"] == 1 and r["mcnemar"]["c"] == 1
