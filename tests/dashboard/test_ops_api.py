"""Operations API (/api/ops/*): the derived network layers and the incident
workflow from trigger to closure, for both roles, including crew photos.

The workflow tests replace the fault simulator with a stub that answers like
trigger.simulate (the engine places the fault in the true zone); one test runs
the real simulator end to end."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.dashboard import ops
from src.dashboard.app import create_app
from src.dashboard.settings import DashboardSettings

ROOT = Path(__file__).resolve().parents[2]
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
ZONE_OF = {"632": "A", "633": "B", "634": "B", "645": "C", "646": "C", "670": "D", "671": "E", "680": "E",
           "692": "E", "675": "F", "684": "G", "611": "G", "652": "G"}


def fake_simulate(bus, ftype, phases, rf_ohm, when):
    z = ZONE_OF[bus]
    return {"input": {"time": when}, "truth": {"zone": z, "ftype": ftype, "cleared": True},
            "engine": {"detected": True, "zone": z, "ftype": ftype, "clearing_ms": 420.0, "i_head_max_a": 900.0,
                       "zone_ok": True, "type_ok": True}}


@pytest.fixture()
def client(tmp_path) -> TestClient:
    s = DashboardSettings(web_dist=ROOT / "web" / "__no_build__", ops_dir=tmp_path)
    app = create_app(s)
    app.state.incidents = ops.IncidentStore(tmp_path, s.config_dir, s.results_dir, simulate=fake_simulate)
    return TestClient(app)


def act(c, iid, action, role="operator", **kw):
    return c.post(f"/api/ops/incidents/{iid}/actions", json={"action": action, "role": role, **kw})


def test_network_layers(client):
    n = client.get("/api/ops/network").json()
    kinds = {f["properties"]["kind"] for f in n["features"]}
    assert kinds == {"ht_pole", "switch", "lt_line", "lt_pole", "lt_cable", "pillar", "consumer"}
    switches = {f["properties"]["switch_id"] for f in n["features"] if f["properties"]["kind"] == "switch"}
    assert switches == {"CB-1", "SW-B", "SW-C", "SW-D", "SW-E", "SW-F", "SW-G"}
    assert n["totals"]["dts"] == 13 and n["totals"]["consumers"] == 5824            # dataset-v2 GIS
    assert sum(1 for f in n["features"] if f["properties"]["kind"] == "consumer") == 5824
    assert n["totals"]["circuits"] == 102 and n["totals"]["pillars"] == 19
    lt = [f for f in n["features"] if f["properties"]["kind"] == "lt_line"]
    assert {f["properties"]["load_id"] for f in lt} == {d["load_id"] for d in n["dts"]}
    zd = {z["id"]: z for z in n["zones"]}
    assert set(zd["D"]["downstream_dts"]) > set(zd["E"]["downstream_dts"])   # 670 feeds 671 and beyond
    assert zd["A"]["downstream_consumers"] == n["totals"]["consumers"]


def test_temporary_fault_cleared_by_reclose(client):
    inc = client.post("/api/ops/incidents", json={"cause": "tree", "bus": "684"}).json()
    assert inc["status"] == "tripped" and inc["breaker"] == "open" and inc["zone"] == "G"
    assert inc["next"]["action"] == "reclose" and "reclose" in inc["actions"]
    assert len(inc["off"]["dts"]) == 13                           # breaker open: whole feeder off
    assert inc["location"]["faulty_segments"] == ["671-684", "684-611", "684-652"]
    assert inc["dispatch"]["team"] == "local"
    r = act(client, inc["id"], "reclose").json()
    assert r["status"] == "cleared_remote" and not r["open"] and r["breaker"] == "closed" and r["off"]["dts"] == []
    assert act(client, inc["id"], "reclose").status_code == 409   # only once


def test_permanent_fault_isolate_dispatch_photos_restore(client):
    inc = client.post("/api/ops/incidents", json={"cause": "insulator", "bus": "675"}).json()
    iid = inc["id"]
    r = act(client, iid, "reclose").json()
    assert r["status"] == "locked_out" and r["next"]["action"] == "isolate"
    r = act(client, iid, "isolate").json()
    assert r["status"] == "isolated" and r["breaker"] == "closed"
    assert set(r["off"]["dts"]) == {"dt_675_1", "dt_675_2", "dt_675_3"}
    r = act(client, iid, "dispatch").json()
    assert r["crew"]["team"] == "local" and r["status"] == "dispatched"

    # roles are enforced both ways
    assert act(client, iid, "accept", role="operator").status_code == 403
    assert act(client, iid, "restore", role="technician").status_code == 403

    assert act(client, iid, "accept", role="technician").json()["crew"]["status"] == "en_route"
    up = lambda stage: client.post(f"/api/ops/incidents/{iid}/photos?stage={stage}", content=JPEG,  # noqa: E731
                                   headers={"Content-Type": "image/jpeg"})
    assert up("before").status_code == 422                        # not on site yet
    act(client, iid, "arrive", role="technician")
    assert up("after").status_code == 422                         # before photo first
    assert up("before").status_code == 200
    r = up("after").json()
    assert len(r["photos"]["before"]) == 1 and len(r["photos"]["after"]) == 1
    img = client.get(r["photos"]["after"][0]["url"])
    assert img.status_code == 200 and img.content == JPEG
    r = act(client, iid, "fixed", role="technician", note="Replaced disc insulator at pole 4").json()
    assert r["status"] == "fixed" and r["next"]["action"] == "restore" and r["fix_note"].startswith("Replaced")
    r = act(client, iid, "restore").json()
    assert r["status"] == "resolved" and not r["open"] and r["off"]["dts"] == []
    assert [e["who"] for e in r["timeline"]].count("Technician") >= 4


def test_heavy_fault_on_main_line_goes_to_main_crew(client):
    inc = client.post("/api/ops/incidents", json={"cause": "equipment", "bus": "632"}).json()
    assert "reclose" not in inc["actions"] and "isolate" not in inc["actions"]
    assert inc["dispatch"]["team"] == "main" and inc["next"]["action"] == "dispatch"
    # a second fault cannot be triggered while the breaker is open
    assert client.post("/api/ops/incidents", json={"cause": "tree"}).status_code == 422


def test_lv_fuse_goes_to_local_team(client):
    inc = client.post("/api/ops/incidents", json={"cause": "lt_fuse", "device": "dt_675_1/P2/S1/C3"}).json()
    assert inc["level"] == "circuit" and inc["breaker"] == "closed" and inc["zone"] == "F"
    assert inc["off"]["circuits"] == ["dt_675_1/P2/S1/C3"] and inc["off"]["dts"] == []
    assert inc["off"]["consumers"] > 0
    assert inc["dispatch"]["team"] == "local" and inc["next"]["action"] == "dispatch"
    assert "reclose" not in inc["actions"] and "isolate" not in inc["actions"]
    inc2 = client.post("/api/ops/incidents", json={"cause": "dt_failure", "bus": "652"}).json()
    assert inc2["device"] == "dt_652_1" and inc2["dispatch"]["team"] == "main" and inc2["off"]["dts"] == ["dt_652_1"]
    assert client.post("/api/ops/incidents", json={"cause": "lt_fuse", "device": "nope"}).status_code == 422


def test_incident_carries_an_evidence_log(client):
    """The fault pane's Log tab: ordered steps, each naming where the information came from."""
    lv = client.post("/api/ops/incidents", json={"cause": "lt_fuse", "device": "dt_675_1/P2/S1/C3"}).json()
    steps = lv["evidence"]["steps"]
    assert [s["src"] for s in steps] == ["Meters", "GIS", "Feeder check"]
    assert all(s["title"] and s["text"] for s in steps)
    ht = client.post("/api/ops/incidents", json={"cause": "tree", "bus": "675"}).json()
    srcs = [s["src"] for s in ht["evidence"]["steps"]]
    assert "Relay check" in srcs and ht["evidence"]["source"] == "simulation"
    # engine side only: the log never repeats the simulation's ground truth
    assert "true_bus" not in str(ht["evidence"]) and "cause" not in str(ht["evidence"])


def test_day_summary_lists_every_incident_with_its_outcome_and_log(client):
    a = client.post("/api/ops/incidents", json={"cause": "tree", "bus": "675"}).json()
    client.post(f"/api/ops/incidents/{a['id']}/actions", json={"action": "reclose", "role": "operator"})
    b = client.post("/api/ops/incidents", json={"cause": "lt_fuse", "device": "dt_675_1/P2/S1/C3"}).json()
    d = client.get("/api/ops/summary").json()
    assert d["days"] == [d["date"]] and d["kpis"]["incidents"] == 2
    assert d["kpis"]["ht"] == 1 and d["kpis"]["lt"] == 1 and d["kpis"]["open"] == 1 and d["kpis"]["cleared"] == 1
    by = {i["id"]: i for i in d["incidents"]}
    assert by[a["id"]]["cleared"] is True and "reclose held" in by[a["id"]]["outcome"]
    assert by[a["id"]]["affected"] > 0 and by[a["id"]]["did"] == ["Remote reclose: held"]
    assert by[b["id"]]["cleared"] is False and by[b["id"]]["outcome"].startswith("Still open")
    assert len(d["log"]) == 3 and [e["at"] for e in d["log"]] == sorted(e["at"] for e in d["log"])
    assert any("reclose held in 1 of 1" in x["title"] for x in d["learnings"])
    assert client.get("/api/ops/summary?date=1999-01-01").json()["incidents"] == []
    assert client.get("/api/ops/summary?date=today").status_code == 422


def test_fixed_needs_no_photos(client):
    """Photos are off in the dashboard for now: a crew reports fixed without them."""
    inc = client.post("/api/ops/incidents", json={"cause": "lt_fuse", "device": "dt_652_1/P1/S1/C3"}).json()
    act(client, inc["id"], "dispatch")
    act(client, inc["id"], "accept", role="technician")
    act(client, inc["id"], "arrive", role="technician")
    r = act(client, inc["id"], "fixed", role="technician")
    assert r.status_code == 200 and r.json()["status"] == "fixed"
    assert not any("photo" in c["id"] for c in r.json()["checklist"])


def test_photo_rejects_non_images(client):
    inc = client.post("/api/ops/incidents", json={"cause": "vehicle", "bus": "646"}).json()
    for a in ("isolate", "dispatch"):
        act(client, inc["id"], a)
    act(client, inc["id"], "accept", role="technician")
    act(client, inc["id"], "arrive", role="technician")
    r = client.post(f"/api/ops/incidents/{inc['id']}/photos?stage=before", content=b"<html>",
                    headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 422
    assert client.get("/api/ops/photos/..%2Fincidents.json").status_code == 404


def test_state_survives_restart(client, tmp_path):
    inc = client.post("/api/ops/incidents", json={"cause": "bird", "bus": "633"}).json()
    s = DashboardSettings(web_dist=ROOT / "web" / "__no_build__", ops_dir=tmp_path)
    again = ops.IncidentStore(tmp_path, s.config_dir, s.results_dir, simulate=fake_simulate)
    assert again.get(inc["id"])["zone"] == "B"


def test_real_simulation(tmp_path):
    pytest.importorskip("pandapower")
    c = TestClient(create_app(DashboardSettings(web_dist=ROOT / "web" / "__no_build__", ops_dir=tmp_path)))
    inc = c.post("/api/ops/incidents", json={"cause": "clash", "bus": "611",
                                             "time": "2024-06-25T14:05:00"}).json()
    assert inc["tripped"] and inc["zone"] == "G" and inc["ftype"] == "LL"
    assert inc["sim"]["true_zone"] == "G" and inc["sim"]["temporary"]
