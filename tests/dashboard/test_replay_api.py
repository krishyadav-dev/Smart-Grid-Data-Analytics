"""Replay of the recorded live day (/api/ops/replay), its scorecard, and the map's condition views
(/api/ops/conditions).  The replay opens incidents from the Layer 3 alerts only; the dashboard modules
never name a truth, scenario or label file (dataset-v2 INTERFACE.md rule 1)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.dashboard.app import create_app
from src.dashboard.settings import DashboardSettings

ROOT = Path(__file__).resolve().parents[2]
ALERTS = ROOT / "results" / "final" / "phase5" / "live" / "alerts.jsonl"

pytestmark = pytest.mark.skipif(not ALERTS.exists(), reason="recorded live run not present")


@pytest.fixture()
def client(tmp_path) -> TestClient:
    return TestClient(create_app(DashboardSettings(web_dist=ROOT / "web" / "__no_build__", ops_dir=tmp_path)))


def ctl(c, action, speed=None):
    r = c.post("/api/ops/replay", json={"action": action, **({"speed": speed} if speed else {})})
    assert r.status_code == 200, r.text
    return r.json()


def test_replay_opens_incidents_from_alerts_only(client):
    s = client.get("/api/ops/replay").json()
    assert s["available"] and s["status"] == "idle" and s["date"] == "2024-10-25" and s["speed"] == 60
    assert 1 in s["speeds"] and 3600 in s["speeds"]                      # real time up to an hour per second
    ctl(client, "start")
    for _ in range(20):                                                  # "next" twice per event releases it
        ctl(client, "next")
    s = client.get("/api/ops/replay").json()
    assert s["remaining"] == 0 and len(s["released"]) == 9
    inc = client.get("/api/ops/incidents?active=true").json()
    faults = [i for i in inc if i["level"] == "feeder"]
    lv = [i for i in inc if i["level"] != "feeder"]
    assert len(faults) == 4 and len(lv) == 5                             # 4 true LV outages + 1 false operation
    assert {i["zone"] for i in faults} == {"A", "C", "D"}
    for i in faults:
        assert i["source"] == "replay" and i["tripped"] and "reclose" not in i["actions"]   # outcome unknown
        assert any("power-fail" in e["text"] for e in i["timeline"])     # the consumer meters' Last Gasp storm
        assert all(e.get("sim_at", "").startswith("2024-10-25") for e in i["timeline"])
    partial = [i for i in lv if i["partial"]]
    assert {i["off"]["consumers"] for i in partial} == {1, 9}           # dark meters the engine counted
    assert all(i["caveat"] for i in lv)
    s = ctl(client, "stop")
    assert s["status"] == "idle" and not client.get("/api/ops/incidents?active=true").json()


def test_replay_controls(client):
    assert client.post("/api/ops/replay", json={"action": "speed", "speed": 7}).status_code == 422
    assert client.post("/api/ops/replay", json={"action": "jump"}).status_code == 422
    s = ctl(client, "start")
    assert s["status"] == "playing" and s["sim_time"].startswith("2024-10-25T00:0")
    assert ctl(client, "pause")["status"] == "paused"
    assert ctl(client, "speed", 900)["speed"] == 900
    assert ctl(client, "resume")["status"] == "playing"
    ctl(client, "stop")


def test_scorecard(client):
    d = client.get("/api/ops/replay/score").json()
    assert d["summary"]["faults_detected"] == d["summary"]["faults"] == 4
    assert d["summary"]["lv_correct"] == 4 and d["summary"]["false_operations"] == 1
    assert d["false_operations"][0]["device"] == "dt_675_1/P2/S1/C2"
    assert d["tested"]["fault"]["zone"]["k"] == 91 and d["tested"]["lv"]["false_ops"] == 128


def test_operations_modules_never_name_truth_files():
    # the operations path only; the Results tab's engineering reports score against truth on purpose
    for f in ("replay.py", "ops.py", "conditions.py"):
        src = (ROOT / "src" / "dashboard" / f).read_text(encoding="utf-8")
        assert not re.search(r"scenario_|phase5/demo|\"demo\"|_truth|labels\.|fault_events", src), f


def test_conditions(client):
    c = client.get("/api/ops/conditions?date=2024-10-25&time=16:30").json()
    assert len(c["dts"]) == 13 and sum(c["health_counts"].values()) == 13
    assert c["month"] == "2024-10" and c["suspects"] and c["theft"]["list_size_c1"] == 58
    d = c["dts"]["dt_634_1"]
    assert d["hotspot_forecast_c"] is not None and d["meters"] == 702     # 15-min thermal feed covers the day
    assert c["meters"]["consumers"] == 5824
    early = client.get("/api/ops/conditions?date=2024-03-01&time=12:00").json()
    assert early["month"] == "2024-07" and early["dts"]["dt_634_1"]["hotspot_forecast_c"] is None
    assert client.get("/api/ops/conditions?date=yesterday").status_code == 422


def test_replay_can_start_on_another_recorded_day(client):
    days = client.get("/api/ops/replay").json()["days"]
    live = [d["date"] for d in days if d["kind"] == "live"]
    assert "2024-10-25" in live and all(d["faults"] + d["lv"] > 0 for d in days)
    other = next(d for d in live if d != "2024-10-25")
    r = client.post("/api/ops/replay", json={"action": "start", "date": other})
    assert r.status_code == 200 and r.json()["date"] == other and r.json()["status"] == "playing"
    assert client.post("/api/ops/replay", json={"action": "start", "date": "2023-01-01"}).status_code in (409, 422)
    assert client.post("/api/ops/replay", json={"action": "pause", "date": "2024-10-25"}).status_code in (409, 422)
