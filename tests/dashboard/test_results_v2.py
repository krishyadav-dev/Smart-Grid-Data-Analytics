"""The Results pages show the final dataset v2 results (results/final/final_report.md).

1. Every results endpoint reads ``results/layer3_v2`` or ``results/final`` for its
   headline, and labels it dataset v2; dataset v1 appears only in blocks labelled v1.
2. The headline numbers the API returns equal the values in the source files, and
   those values are the final report's result-of-record numbers.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.dashboard.app import create_app
from src.dashboard.settings import DashboardSettings

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"

HEADLINE = {
    "/api/results/faults": ["results/layer3_v2/fault/summary.json"],
    "/api/results/theft": ["results/layer3_v2/ntl/summary.json"],
    "/api/results/thermal": ["results/layer3_v2/thermal/summary.json"],
    "/api/results/unbalance": ["results/layer3_v2/unbalance_scenarios/summary.json", "results/layer3_v2/fault/summary.json"],
    "/api/results/lv-outage": ["results/final/phase3/test_results.json"],
    "/api/results/platform": ["results/final/phase6/week_results.json"],
}


def _json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(DashboardSettings(web_dist=ROOT / "web" / "__no_build__")))


def _v1_blocks(d, path="") -> list[str]:
    """Paths of every block labelled dataset v1."""
    out = []
    if isinstance(d, dict):
        if d.get("dataset") == "v1":
            out.append(path)
        for k, v in d.items():
            out += _v1_blocks(v, f"{path}.{k}")
    return out


def _sources(d) -> list[str]:
    out = []
    if isinstance(d, dict):
        if isinstance(d.get("source"), str):
            out.append(d["source"])
        for v in d.values():
            out += _sources(v)
    return out


@pytest.mark.parametrize("url", sorted(HEADLINE))
def test_headline_reads_v2(client, url):
    d = client.get(url).json()
    assert d["available"] is True
    assert d["dataset"] == "v2" and d["dataset_label"] == "dataset v2 (final)"
    assert [x.strip() for x in d["source"].split(",")] == HEADLINE[url]
    for src in d["source"].split(","):
        assert src.strip().startswith(("results/layer3_v2/", "results/final/")), src
    # anything read from dataset v1 sits in a block labelled v1, superseded
    for s in _sources(d):
        if s.startswith("results/layer3/") or s.startswith("results/unbalance_scenarios/"):
            assert _v1_blocks(d), (url, s)
    for path in _v1_blocks(d):
        blk = d
        for k in path.strip(".").split("."):
            blk = blk[k]
        assert blk["dataset_label"] == "dataset v1 (superseded)", path


def test_fault_headline_equals_source(client):
    f = client.get("/api/results/faults").json()
    src = _json("results/layer3_v2/fault/summary.json")
    ia = _json("results/layer3_v2/interval_addenda.json")["fault_zone"]
    w = _json("results/final/phase6/week_results.json")["faults"]
    assert f["zone"]["accuracy"] == src["zone"]["accuracy"]
    assert f["zone"]["baseline"] == src["zone"]["baseline_deepest_dt_accuracy"]
    assert f["type"]["accuracy_4class"] == src["type"]["accuracy_4class"]
    assert f["detection"]["recall"] == src["detection"]["recall"]
    assert f["params"] == src["params"]
    assert f["zone_difference"]["point"] == ia["difference_engine_minus_baseline"]["point"]
    assert f["zone_difference"]["ci95"] == ia["difference_engine_minus_baseline"]["ci95"]
    assert f["latency"]["alert_chain_ms"]["total_poll_to_alert"] == w["alert_chain_ms"]["total_poll_to_alert"]
    # result of record (final report §1 item 4, §5.5)
    assert (f["zone"]["accuracy"]["k"], f["zone"]["baseline"]["k"], f["type"]["accuracy_4class"]["k"]) == (91, 67, 90)
    assert (round(f["zone"]["accuracy"]["lo"], 3), round(f["zone"]["accuracy"]["hi"], 3)) == (0.838, 0.952)
    assert f["detection"]["recall"]["k"] == f["detection"]["recall"]["n"] == 100
    assert round(f["zone_difference"]["point"], 2) == 0.24
    assert f["params"]["rho_star"] == 2.0
    lat = f["latency"]["alert_chain_ms"]["total_poll_to_alert"]
    assert (round(lat["p50"]), round(lat["p95"])) == (855, 2230)
    assert lat["p99"] > f["latency"]["target_ms"]                      # the 1 s target is missed
    assert round(min(f["latency"]["per_fault_poll_to_alert_ms"])) == 10  # the fault path alone


def test_theft_headline_equals_source(client):
    t = client.get("/api/results/theft").json()
    n2 = _json("results/layer3_v2/ntl/summary.json")
    p4 = _json("results/final/phase4/test_results.json")
    ia = _json("results/layer3_v2/interval_addenda.json")
    b, s5, m = t["balance"], t["stage5"], t["phase4b"]
    assert b["annual_mwh"]["year"] == n2["balance"]["annual_mwh"]["year"]
    assert b["intervals"]["feeder_jul_dec"] == ia["balance"]["feeder"]["jul_dec_test"]["bottom_up_primary"]
    assert s5["macro_energy_theft_h1_h4"] == n2["jokar"]["update"]["ungated"]["macro_energy_theft_h1_h4"]
    assert s5["energy_theft_h1_h4"]["pooled"] == ia["detector"]["variants"]["update"]["energy_theft_h1_h4"]["point"]["pooled"]
    main = p4["main_table_by_lambda_true_pct"]["0"]
    assert m["method"] == main["method"] and m["minus_baseline"] == main["minus_baseline"]
    assert m["baseline"]["average_precision"] == p4["baseline"]["average_precision"]
    assert m["baseline"]["pooled"] == p4["baseline"]["pooled"]
    # result of record (final report §1 item 2; balances §4.3)
    assert (round(b["annual_mwh"]["year"]["bottom_up_primary"], 1), round(b["annual_mwh"]["year"]["true_energy_theft_h1_h4"], 1)) == (171.9, 169.8)
    assert round(s5["macro_energy_theft_h1_h4"]["average_precision"], 3) == 0.254
    assert (round(m["method"]["average_precision"], 3), round(m["baseline"]["average_precision"], 3)) == (0.408, 0.242)
    d = m["minus_baseline"]["macro_average_precision"]
    assert (round(d["point"], 3), round(d["ci95"][0], 3), round(d["ci95"][1], 3)) == (0.166, 0.062, 0.383)
    assert (round(m["method"]["precision_at_1pct"], 3), round(m["baseline"]["precision_at_1pct"], 3)) == (0.299, 0.302)
    assert (m["method"]["pooled"]["thieves_found"], m["baseline"]["pooled"]["thieves_found"]) == (105, 210)


def test_thermal_headline_equals_source(client):
    th = client.get("/api/results/thermal").json()
    t2 = _json("results/layer3_v2/thermal/summary.json")
    assert th["bootstrap"] == t2["metrics"]["main"]["bootstrap"]
    assert th["models"]["lstm"]["hot_spot_pooled"] == t2["metrics"]["main"]["models"]["lstm"]["hot_spot"]["pooled"]
    assert th["reference"]["main"]["peak_theta_h"] == t2["reference"]["main"]["peak_theta_h"]
    # result of record (final report §1 item 3)
    bt = th["bootstrap"]["rmse_persistence_minus_lstm_k"]
    assert (round(bt["point"], 3), round(bt["ci95"][0], 3), round(bt["ci95"][1], 3)) == (0.101, 0.073, 0.133)
    assert round(th["models"]["persistence"]["hot_spot_pooled"]["all_96"]["rmse"], 3) == 1.531
    assert round(th["models"]["lstm"]["hot_spot_pooled"]["all_96"]["rmse"], 3) == 1.430
    ab = th["bootstrap"]["rmse_lstm_no_temp_minus_lstm_k"]
    assert (round(ab["point"], 3), round(ab["ci95"][0], 3), round(ab["ci95"][1], 3)) == (-0.005, -0.015, 0.004)
    assert th["reference"]["main"]["event_dt_days_total"]["2024"]["98"] == 0
    assert round(th["reference"]["main"]["peak_theta_h"]["value_c"], 2) == 78.35


def test_lv_outage_headline_equals_source(client):
    lv = client.get("/api/results/lv-outage").json()
    nom = _json("results/final/phase3/test_results.json")["members"]["nominal"]
    assert lv["nominal"]["engine"]["primary_accuracy"] == nom["engine"]["primary_accuracy"]
    assert lv["nominal"]["call_baseline"]["hierarchical"] == nom["call_baseline"]["hierarchical"]
    assert lv["ablation_no_groups"]["primary_accuracy"] == nom["ablation_no_groups"]["primary_accuracy"]
    # result of record (final report §1 item 1), operation precision beside it
    pa = lv["nominal"]["engine"]["primary_accuracy"]
    assert (pa["k"], pa["n"], round(pa["p"], 3), round(pa["lo"], 3), round(pa["hi"], 3)) == (811, 869, 0.933, 0.915, 0.948)
    assert (lv["nominal"]["predicted_ops"], lv["nominal"]["false_incident_ops"]) == (1137, 128)
    assert lv["nominal"]["dt_baseline"]["primary_accuracy"]["k"] == 0
    assert round(lv["nominal"]["call_baseline"]["primary_accuracy"]["p"], 3) == 0.079
    assert round(lv["ablation_no_groups"]["primary_accuracy"]["p"], 3) == 0.965
    # robustness curves: retried push loss false operations (checkpoint 3 report §3 item 3)
    pts = {q["member"]: q["false_incident_ops"] for q in lv["curves"]["push loss, 3 attempts"]["points"]}
    assert [pts[k] for k in ("loss_0.05_attempts3", "loss_0.1_attempts3", "loss_0.2_attempts3", "loss_0.5_attempts3")] == [248, 568, 2636, 4937]
    assert {c["axis"] for c in lv["curves"].values()} == {"loss", "gis", "p_upstream"}


def test_platform_headline_equals_source(client):
    p = client.get("/api/results/platform").json()
    w = _json("results/final/phase6/week_results.json")
    assert p["faults"]["alert_chain_ms"] == w["faults"]["alert_chain_ms"]
    assert p["completeness"]["dlq"] == w["completeness"]["dlq"]
    # final report §1 "Platform"
    assert (p["faults"]["alerted"], p["faults"]["scenario"]) == (11, 11)
    assert (p["lv_outages"]["scenario_outages_alerted"], p["lv_outages"]["scenario"]) == (21, 21)
    assert p["lv_outages"]["device_named_correctly"] == 18 and len(p["lv_outages"]["extra_operations"]) == 7
    assert p["completeness"]["dlq"]["messages"] == 0
    assert p["completeness"]["listener"]["rejected"] == 0 and p["completeness"]["listener_ami"]["rejected_total"] == 0
    assert p["completeness"]["telemetry"]["expected"] == 15456 and p["completeness"]["bursts"]["expected"] == 276
    assert p["completeness"]["ami"]["validated_total"] == 173546
    assert p["host_cpu_total_pct"]["idle_baseline_before"]["cpu_total_pct_mean"] == 7.8
    assert p["latency_target"]["met_on_full_platform"] is False
