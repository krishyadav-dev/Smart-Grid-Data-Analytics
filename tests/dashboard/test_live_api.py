"""Live mode (/api/ops/live): the dashboard follows the live runner's alert file and state file."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.dashboard.app import create_app
from src.dashboard.settings import DashboardSettings

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "results" / "final" / "phase5" / "live" / "alerts.jsonl"


@pytest.fixture()
def live(tmp_path):
    d = tmp_path / "live"
    d.mkdir()
    c = TestClient(create_app(DashboardSettings(web_dist=ROOT / "web" / "__no_build__", ops_dir=tmp_path / "ops",
                                                live_dir=d)))
    return c, d


def beat(d: Path, **counts) -> None:
    """What the live runner writes about once a second."""
    (d / "live_state.json").write_text(json.dumps({
        "updated_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "feeder_id": "ieee13_11kv",
        "counts": {"telemetry": 0, "bursts": 0, "ami_event": 0, "ami_batches": 0, "errors": 0, **counts},
        "alerts_emitted": 0, "errors": [], "lv": {}, "consumers": [], "thermal": {"t_sim": "2024-10-25T16:30:00+05:30"}}))


def test_not_running_until_the_runner_writes(live):
    c, d = live
    s = c.get("/api/ops/live").json()
    assert s["attached"] is False and s["running"] is False and s["how_to_start"]
    beat(d, telemetry=14)
    s = c.get("/api/ops/live").json()
    assert s["running"] is True and s["counts"]["telemetry"] == 14 and s["sim_time"].startswith("2024-10-25")


def test_alerts_open_incidents_as_they_are_written(live):
    c, d = live
    beat(d)
    lines = RECORDED.read_text(encoding="utf-8").splitlines()
    alerts = [json.loads(x) for x in lines]
    lv = next(a for a in alerts if a["kind"] == "lv_outage" and a["detail"]["level"] == "circuit")
    det = next(a for a in alerts if a["kind"] == "fault" and a["stage"] == "detected")
    cls = next(a for a in alerts if a["kind"] == "fault" and a["stage"] == "classified" and a["alert_id"] == det["alert_id"])
    flv = next(a for a in alerts if a["kind"] == "lv_outage" and a["detail"]["level"] == "feeder")
    f = d / "alerts.jsonl"

    def write(*al, partial=""):
        with f.open("a", encoding="utf-8") as fh:
            for a in al:
                fh.write(json.dumps(a) + "\n")
            fh.write(partial)

    assert c.get("/api/ops/incidents").json() == []
    write(lv)
    items = c.get("/api/ops/incidents").json()
    assert len(items) == 1 and items[0]["source"] == "live" and items[0]["level"] == "circuit"
    assert items[0]["evidence"]["source"] == "live"

    # a fault is opened once its type and zone are in, not on the first alarm alone; a half line waits
    write(det, partial=json.dumps(cls)[:40])
    assert len(c.get("/api/ops/incidents").json()) == 1
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(cls)[40:] + "\n")
    items = c.get("/api/ops/incidents").json()
    fault = next(i for i in items if i["level"] == "feeder")
    assert len(items) == 2 and fault["source"] == "live" and fault["zone"] == cls["detail"]["zone"]
    assert "reclose" not in fault["actions"]

    # the feeder-wide LV alert about the same fault joins its log; it opens nothing of its own
    write(flv)
    items = c.get("/api/ops/incidents").json()
    assert len(items) == 2
    assert any("feeder-wide outage" in e["text"] for e in next(i for i in items if i["level"] == "feeder")["timeline"])
    s = c.get("/api/ops/live").json()
    assert s["alerts_read"] == 4 and s["recent"][0]["alert_id"] == flv["alert_id"]

    # a new run starts the file again: read from its beginning, and never open the same alert twice
    f.write_text(json.dumps(lv) + "\n", encoding="utf-8")
    assert len(c.get("/api/ops/incidents").json()) == 2


def test_a_finished_run_is_not_replayed_at_start(tmp_path):
    d = tmp_path / "live"
    d.mkdir()
    (d / "alerts.jsonl").write_text(RECORDED.read_text(encoding="utf-8"), encoding="utf-8")
    c = TestClient(create_app(DashboardSettings(web_dist=ROOT / "web" / "__no_build__", ops_dir=tmp_path / "ops",
                                                live_dir=d)))
    assert c.get("/api/ops/incidents").json() == []
    assert c.get("/api/ops/live").json()["running"] is False
