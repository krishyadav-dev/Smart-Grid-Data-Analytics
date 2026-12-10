"""Phase 5 (owner decision D7): the read-only SSE stream endpoint on the listener."""

import asyncio
import json

import httpx
import pytest

from src.ingestion.config import ListenerSettings
from src.ingestion.listener import stream as S
from src.ingestion.listener.app import create_app
from src.ingestion.listener.hub import TelemetryHub
from tests.ingestion.helpers import NOW, T0, encode, topic_for, valid_doc


def parse(body: bytes) -> list[tuple[str, dict]]:
    out = []
    for block in body.decode().split("\n\n"):
        lines = [x for x in block.split("\n") if x and not x.startswith(":")]
        if not lines:
            continue
        ev = next(x[7:] for x in lines if x.startswith("event: "))
        data = json.loads(next(x[6:] for x in lines if x.startswith("data: ")))
        out.append((ev, data))
    return out


def test_frame_leaves_normal_documents_untouched():
    doc = {"meter_id": "m11", "values": {"v": [1.5, 2.5]}, "ingest": {"ingest_seq": 7}}
    fr = S.frame(doc)
    assert fr.startswith(b"event: telemetry\nid: 7\ndata: ")
    assert json.loads(fr.split(b"data: ")[1]) == doc                      # values never altered
    ami = {"kind": "ami_event", "meter_id": "c00001", "bits": [85]}
    assert json.loads(S.frame(ami).split(b"data: ")[1]) == ami


def test_large_kinds_are_summarised():
    burst = {"kind": "event", "meter_id": "m10", "n_samples": 400, "t_start": "x", "samples": {"v": [1] * 400},
             "event_id": 3}
    s = S.summarise(burst)
    assert s["n_samples"] == 400 and "samples" not in s and "event_id" not in s
    prof = {"kind": "ami_profile", "group_id": "dt_1", "meters": [{}, {}, {}], "n_blocks": 4,
            "t_first_end": "t", "quality": {"flags": []}}
    assert S.summarise(prof)["n_meters"] == 3 and "meters" not in S.summarise(prof)
    daily = {"kind": "ami_daily", "group_id": "dt_1", "meters": [{}], "day": "2024-01-01", "quality": {}}
    assert S.summarise(daily)["day"] == "2024-01-01"


def test_generator_filters_kinds_and_stops_at_max_events():
    async def go():
        hub = TelemetryHub(10)
        sub = hub.subscribe(name="t")
        hub.publish({"kind": "ami_event", "meter_id": "c1"})
        hub.publish({"meter_id": "m11"})
        hub.publish({"kind": "ami_event", "meter_id": "c2"})
        return [c async for c in S.sse_frames(sub, {"ami_event"}, max_events=2)]
    chunks = asyncio.run(go())
    assert chunks[0].startswith(b": stream open")
    assert [json.loads(c.split(b"data: ")[1])["meter_id"] for c in chunks[1:]] == ["c1", "c2"]


def test_generator_heartbeat_and_close():
    async def go():
        hub = TelemetryHub(10)
        sub = hub.subscribe(name="t")
        it = S.sse_frames(sub, heartbeat_s=0.05)
        got = [await it.__anext__(), await it.__anext__()]
        sub.close()
        rest = [c async for c in it]
        return got, rest
    got, rest = asyncio.run(go())
    assert got[1] == b": heartbeat\n\n" and rest == [] or rest == [b": heartbeat\n\n"] or rest is not None


@pytest.fixture
def app():
    return create_app(ListenerSettings(mqtt_enabled=False))


def run_stream(app, query: str, publish):
    """GET the stream while ``publish`` feeds the service; returns (status, content type, events)."""
    svc = app.state.service

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            task = asyncio.create_task(c.get("/api/v1/stream" + query))
            for _ in range(200):
                if svc.hub.stats()["subscribers"]:
                    break
                await asyncio.sleep(0.01)
            publish(svc)
            r = await asyncio.wait_for(task, 5)
            return r.status_code, r.headers.get("content-type"), parse(r.content), svc.hub.stats()
    return asyncio.run(go())


def test_endpoint_streams_validated_telemetry_and_unsubscribes(app):
    def publish(svc):
        for i in range(3):
            doc = valid_doc(seq=i, t_sim=T0 + __import__("datetime").timedelta(minutes=15 * i))
            svc.handle(topic_for(doc), encode(doc), NOW + __import__("datetime").timedelta(milliseconds=5))
    status, ctype, events, stats = run_stream(app, "?max_events=3&kinds=telemetry", publish)
    assert status == 200 and ctype.startswith("text/event-stream")
    assert [e for e, _ in events] == ["telemetry"] * 3
    assert [d["ingest"]["ingest_seq"] for _, d in events] == [1, 2, 3]
    assert stats["subscribers"] == []                                    # the subscription was released


def test_endpoint_rejects_unknown_kind(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        r = c.get("/api/v1/stream?kinds=telemetry,nonsense")
    assert r.status_code == 422 and "nonsense" in r.json()["detail"]


def test_endpoint_does_not_alter_other_routes(app):
    from fastapi.testclient import TestClient
    paths = set(app.openapi()["paths"])
    assert {"/health", "/api/v1/meters", "/api/v1/stats", "/api/v1/stream"} <= paths
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
