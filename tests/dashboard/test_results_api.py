"""Dashboard report API returns the frozen Layer 3 numbers unchanged (plan.md §9)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.dashboard.app import create_app
from src.dashboard.results import VU_LIMIT_PCT, transpose
from src.dashboard.settings import DashboardSettings

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"


def _json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(DashboardSettings(web_dist=ROOT / "web" / "__no_build__")))


def test_config_and_meta(client):
    c = client.get("/api/config").json()
    assert c["feeder_id"] == "ieee13_11kv" and c["mode"]["report"] is True
    m = client.get("/api/meta").json()
    assert len(m["meters"]) == 23 and sum(x["physical"] for x in m["meters"]) == 14
    assert [z["id"] for z in m["zones"]] == list("ABCDEFG")


def test_geo_layout(client):
    g = client.get("/api/geo/layout").json()
    assert g["type"] == "FeatureCollection" and g["metadata"]["illustrative"] is True


def test_faults_numbers_unchanged(client):
    src = _json(RES / "layer3_v2" / "fault" / "summary.json")
    f = client.get("/api/results/faults").json()
    assert f["dataset"] == "v2" and f["source"] == "results/layer3_v2/fault/summary.json"
    assert f["detection"]["recall"] == src["detection"]["recall"]
    assert f["zone"]["accuracy"]["p"] == pytest.approx(0.91)
    assert f["zone"]["baseline"]["p"] == pytest.approx(0.67)
    # confusion rows are TRUE classes: row sums equal the true-zone counts
    rows = f["zone"]["confusion_true_rows"]
    for z, v in src["zone"]["per_true_zone"].items():
        assert sum(rows[z].values()) == v["n"]
        assert rows[z][z] == v["k"]
    trow = f["type"]["confusion_true_rows"]
    for t, v in src["type"]["per_type_accuracy"].items():
        assert sum(trow[t].values()) == v["n"]
    # dataset v1 only as the labelled comparison
    assert f["v1"]["dataset"] == "v1" and f["v1"]["zone"]["accuracy"]["p"] == pytest.approx(0.85)
    assert f["v1_live"]["dataset"] == "v1" and f["v1_live"]["pooled"]["900x"]["live_batch_identical"] is True


def test_transpose():
    assert transpose({"A": {"A": 2, "B": 1}, "B": {"A": 0, "B": 3}}) == {"A": {"A": 2, "B": 0}, "B": {"A": 1, "B": 3}}


def test_fault_events(client):
    pytest.importorskip("pyarrow")
    e = client.get("/api/results/faults/events").json()
    assert e["available"] is True and len(e["events"]) == 100
    assert {x["zone"] for x in e["events"]} <= set("ABCDEFG")


def test_fault_events_truth_join(tmp_path):
    """With a fault set present, events gain true bus / zone and hit flags."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    (tmp_path / "layer3" / "fault").mkdir(parents=True)
    shutil.copy(RES / "layer3" / "fault" / "summary_events.parquet", tmp_path / "layer3" / "fault")
    ev = pd.read_parquet(RES / "layer3" / "fault" / "summary_events.parquet")
    (tmp_path / "faults_2024").mkdir()
    pd.DataFrame({"event_id": ev.matched, "bus": ev.zone_node, "ftype": ev.ftype, "phases": "abc",
                  "rf_ohm": 5.0, "rf_model": "fixed", "kind": "fault"}).to_parquet(tmp_path / "faults_2024" / "fault_events.parquet")
    c = TestClient(create_app(DashboardSettings(results_dir=tmp_path, web_dist=ROOT / "web" / "__no_build__")))
    out = c.get("/api/results/faults/events").json()
    assert out["truth_available"] is True
    first = out["events"][0]
    assert first["true_bus"] == first["zone_node"] and first["type_hit"] is True and first["rf_class"] == "5"


def test_theft_numbers_unchanged(client):
    src = _json(RES / "layer3_v2" / "ntl" / "summary.json")
    t = client.get("/api/results/theft").json()
    assert t["dataset"] == "v2"
    assert t["balance"]["energy_identity"]["closes"] is True
    assert t["balance"]["energy_identity"] == src["balance"]["energy_identity_test_window"]
    assert t["balance"]["annual_mwh"] == src["balance"]["annual_mwh"]
    assert t["stage5"]["gate"] == src["jokar"]["primary_gate"]
    assert t["stage5"]["macro_energy_theft_h1_h4"] == src["jokar"]["update"]["ungated"]["macro_energy_theft_h1_h4"]
    assert sum(t["households_per_dt"].values()) == src["injection"]["summary"]["households"] == 5824
    zfull = RES / "layer3" / "sgcc_full" / "summary.json"
    zsrc = _json(zfull if zfull.exists() else RES / "layer3" / "sgcc" / "summary.json")
    assert t["zheng"]["mean_and_range"]["auc"]["mean"] == zsrc["mean_and_range"]["auc"]["mean"]
    assert t["zheng"]["dataset_label"] == "real SGCC labels, not re-run on v2"
    # dataset v1 (injection 2) only as the labelled comparison
    assert t["v1"]["dataset"] == "v1" and t["v1"]["source"] == "results/layer3/ntl_inj2/summary.json"


def test_no_hard_coded_v1_statements():
    """The superseded v1 wording ("precision is about 2 %", "injection 2 (Stage 4)") is gone."""
    roots = [ROOT / "src" / "dashboard", ROOT / "web" / "src"]
    bad = ("about 2 %", "Precision is about 2", "injection 2 (Stage 4)", "theft injection 1")
    for root in roots:
        for f in list(root.rglob("*.py")) + list(root.rglob("*.ts")) + list(root.rglob("*.tsx")):
            text = f.read_text(encoding="utf-8")
            for b in bad:
                assert b not in text, f"{f}: {b}"


def test_missing_detail_files_degrade(tmp_path):
    """With no git-ignored detail files and no extracts, every detail view says how to make them."""
    for f in ("layer3_v2/fault/summary.json", "layer3_v2/ntl/summary.json", "layer3_v2/ntl/inputs.json",
              "layer3_v2/thermal/summary.json", "layer3_v2/unbalance_scenarios/summary.json"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RES / f, tmp_path / f)
    c = TestClient(create_app(DashboardSettings(results_dir=tmp_path, data_dir=tmp_path / "data",
                                                web_dist=ROOT / "web" / "__no_build__")))
    assert c.get("/api/results/theft").json()["dataset"] == "v2"
    for u in ("/api/results/theft/dt-daily", "/api/results/theft/inspection", "/api/results/faults/bursts/1",
              "/api/results/grid/daily", "/api/results/grid/day/2024-06-01", "/api/results/thermal/daily",
              "/api/results/thermal/day/2024-06-01", "/api/results/unbalance/daily", "/api/results/faults/events"):
        d = c.get(u).json()
        assert d["available"] is False and d["how"], u
    for u in ("/api/results/theft/dt-daily", "/api/results/theft/inspection", "/api/results/thermal/daily",
              "/api/results/thermal/day/2024-06-01", "/api/results/unbalance/daily"):
        d = c.get(u).json()
        assert d["local_only"] is True and d["notice"] == "available when run locally", u


def test_extract_fallback(tmp_path):
    """When the git-ignored source is missing, a committed extract is served unchanged."""
    from src.dashboard.detail import extract_path
    ext = {"available": True, "dataset": "v2", "source": "results/layer3_v2/ntl/dt_day.parquet", "days": ["2024-07-01"],
           "dts": ["dt_634_1"], "estimate_kwh": {"dt_634_1": [1.0]}, "truth_available": False}
    p = extract_path(tmp_path, "theft_dt_daily")
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(ext), encoding="utf-8")
    insp = {"available": True, "dataset": "v2", "folds": ["h1"], "q": {"h1": 0.5}, "per_dt": {},
            "rows_all": [{"household": f"c{i}", "dt": "dt_a"} for i in range(30)],
            "rows_by_dt": {"dt_a": [{"household": "c1", "dt": "dt_a"}]}}
    extract_path(tmp_path, "theft_inspection").write_text(json.dumps(insp), encoding="utf-8")
    c = TestClient(create_app(DashboardSettings(results_dir=tmp_path, web_dist=ROOT / "web" / "__no_build__")))
    d = c.get("/api/results/theft/dt-daily").json()
    assert d["estimate_kwh"] == ext["estimate_kwh"] and d["from_extract"].endswith("theft_dt_daily.json")
    i = c.get("/api/results/theft/inspection?limit=5").json()
    assert len(i["rows"]) == 5 and "rows_all" not in i
    assert [r["household"] for r in c.get("/api/results/theft/inspection?dt=dt_a").json()["rows"]] == ["c1"]


def test_thermal_and_unbalance(client):
    th = client.get("/api/results/thermal").json()
    assert th["dataset"] == "v2" and th["acceptance"]["passes"] is True
    assert set(th["models"]) == {"persistence", "seasonal_naive", "lstm", "lstm_no_temp"}
    assert th["bootstrap"]["rmse_persistence_minus_lstm_k"]["lstm_better"] is True
    assert th["bootstrap"]["rmse_lstm_no_temp_minus_lstm_k"]["lstm_better"] is False
    assert th["v1"]["dataset"] == "v1"
    assert th["v1"]["bootstrap"]["rmse_persistence_minus_lstm_k"]["lstm_better"] is False
    u = client.get("/api/results/unbalance").json()
    assert u["dataset"] == "v2" and u["limit_pct"] == 2.0 and u["n_scenarios"] == 31


def test_vu_limit_matches_analytics():
    from src.analytics import unbalance
    assert VU_LIMIT_PCT == unbalance.VU_LIMIT_PCT


def test_ingestion(client):
    i = client.get("/api/results/ingestion").json()
    assert i["available"] is True and i["runs"] and i["dataset"] == "v1"
    assert any(r["results"] and "latency_ms" in r["results"][0] for r in i["runs"])
