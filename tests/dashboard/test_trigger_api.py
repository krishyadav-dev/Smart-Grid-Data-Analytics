"""Fault trigger (POST /api/faults/simulate): replaying the recorded test faults
through the trigger gives the committed engine results (same zone, type and
clearing), so the trigger runs the same path as the batch study."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.dashboard.app import create_app
from src.dashboard.settings import DashboardSettings

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"
EVENTS = RES / "faults_2024" / "fault_events.parquet"
ENGINE = RES / "layer3" / "fault" / "summary_events.parquet"

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")
pytest.importorskip("pandapower")


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(DashboardSettings(web_dist=ROOT / "web" / "__no_build__")))


def test_options(client):
    o = client.get("/api/faults/options").json()
    assert {b["bus"] for b in o["buses"]} >= {"632", "671", "692", "675", "652"}
    assert o["types"] == ["SLG", "LL", "LLG", "3PH"]
    assert o["phases"]["3PH"] == ["abc"]


def test_simulate_shape(client):
    r = client.post("/api/faults/simulate", json={"bus": "692", "ftype": "LL", "phases": "ab",
                                                  "rf_ohm": None, "time": "2024-06-25T14:05:00"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["truth"]["zone"] == "E" and d["truth"]["cleared"]
    assert d["engine"]["detected"] and d["engine"]["ftype"] == "LL"
    assert set(d["engine"]["zone_buses"]) == {"671", "680", "692"}
    assert len(d["burst"]["meters"]) == 14                     # feeder head + 13 DT meters
    assert len(d["dips_pp"]) == 13


@pytest.mark.parametrize("body, msg", [
    ({"bus": "999", "ftype": "SLG", "phases": "a", "rf_ohm": 0, "time": "2024-01-01T00:00"}, "bus"),
    ({"bus": "632", "ftype": "SLG", "phases": "ab", "rf_ohm": 0, "time": "2024-01-01T00:00"}, "phases"),
    ({"bus": "632", "ftype": "SLG", "phases": "a", "rf_ohm": None, "time": "2024-01-01T00:00"}, "arc"),
    ({"bus": "632", "ftype": "SLG", "phases": "a", "rf_ohm": 0, "time": "2023-01-01T00:00"}, "2024"),
])
def test_rejects_bad_requests(client, body, msg):
    r = client.post("/api/faults/simulate", json=body)
    assert r.status_code == 422 and msg in r.json()["detail"]


@pytest.mark.skipif(not (EVENTS.exists() and ENGINE.exists()), reason="fault set or engine events not present")
def test_replaying_the_test_faults_reproduces_the_engine(client):
    ev = pd.read_parquet(EVENTS).set_index("event_id")
    eng = pd.read_parquet(ENGINE)
    bad = []
    for r in eng.itertuples():
        e = ev.loc[int(r.matched)]
        body = {"bus": str(e.bus), "ftype": e.ftype, "phases": e.phases,
                "rf_ohm": None if e.rf_model == "arc" else float(e.rf_ohm), "time": str(e.fault_time)}
        g = client.post("/api/faults/simulate", json=body).json()["engine"]
        if (g.get("zone"), g.get("ftype")) != (r.zone, r.ftype) or abs(g["clearing_ms"] - r.clearing_ms) > 10:
            bad.append((int(r.matched), r.zone, g.get("zone"), r.ftype, g.get("ftype")))
    assert len(eng) == 100 and not bad, bad
