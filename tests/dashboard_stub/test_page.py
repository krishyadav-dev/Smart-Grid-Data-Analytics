"""Phase 5, Checkpoint 5 fixes 1 and 2: the rendered page, in headless Edge (skipped when Edge is absent).

The stub runs under uvicorn against a small fake listener (all 23 configured meters, an endless SSE stream); the page
publishes its state as ``data-*`` attributes on ``<body>``:

- ``data-readings-rows`` / ``data-readings-clipped``: all 14 physical meters are in the table and none is hidden by a
  scroll box (the first demo screenshot showed m10-m21 only);
- ``data-stream`` (connecting | connected | down | disabled) and ``data-stream-events``: the page receives live updates
  through ``GET /api/stub/live/stream`` -> ``GET /api/v1/stream`` and the indicator reflects the connection.
"""

import asyncio
import json
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
import uvicorn
import yaml
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import cdp_min  # noqa: E402
from src.dashboard_stub import app as A  # noqa: E402
from src.ingestion.listener import stream as S

ROOT = Path(__file__).resolve().parents[2]
EDGE = cdp_min.find_browser()
pytestmark = pytest.mark.skipif(EDGE is None, reason="no headless Edge / Chrome found")

METERS = yaml.safe_load((ROOT / "config" / "meters.yaml").read_text(encoding="utf-8"))["meters"]


def telemetry(m, k=0):
    i = {"a": 120.0, "b": 100.0, "c": 90.0}
    return {"meter_id": m["meter_id"], "t_sim": "2024-10-25T10:15:00+05:30", "unit_id": m["unit_id"],
            "measurements": {"voltage_v": {p: (m["v_base_ln_v"] or 250.0) * 1.01 for p in "abc"}, "current_a": i,
                             "active_power_kw": {"total": 55.0 + k}},
            "quality": {"flags": []}, "ingest": {"ingest_seq": k + 1,
                                                 "t_recv_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}}


def fake_listener(stream_up=True):
    app = FastAPI()
    by = {m["meter_id"]: m for m in METERS}

    @app.get("/health")
    def health():
        return {"ok": True, "broker_connected": True, "last_message_age_s": 0.1, "gateway_state": "ok"}

    @app.get("/api/v1/meters")
    def meters():
        return [{"meter_id": m["meter_id"], "unit_id": m["unit_id"], "load_id": m["load_id"], "role": m["role"],
                 "phases_present": ["a", "b", "c"], "v_base_ln_v": m["v_base_ln_v"], "i_rated_a": m["i_rated_a"],
                 "link_state": "online", "messages": 5, "last_t_sim": "2024-10-25T10:15:00+05:30"} for m in METERS]

    @app.get("/api/v1/meters/{mid}/latest")
    def latest(mid: str):
        return telemetry(by[mid])

    @app.get("/api/v1/stats")
    def stats():
        return {"received": 1, "accepted": 1, "rejected": 0, "dlq_published": 0, "events": {"accepted": 0},
                "latency_ms": {"total": {"n": 1, "p50": 5.0, "p95": 9.0}}, "ami": {}}

    @app.get("/api/v1/stream")
    async def stream(kinds: str | None = None):
        async def body():
            yield b": stream open\n\n"
            k = 0
            while stream_up:
                yield S.frame(telemetry(METERS[9 + k % 14], k))
                k += 1
                await asyncio.sleep(0.15)
        return StreamingResponse(body(), media_type="text/event-stream")
    return app


def _free_port() -> int:
    import socket
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        return sk.getsockname()[1]


class _Uvicorn:
    """An ASGI app on a real socket in a thread (ASGITransport would buffer an endless SSE response)."""

    def __init__(self, app):
        self.port = _free_port()
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("server did not start")

    def __exit__(self, *a):
        self.server.should_exit = True
        self.thread.join(timeout=10)


class Server:
    """The stub on a real port, in front of the fake listener on another real port."""

    def __init__(self, tmp, upstream_port=None):
        self.upstream = None if upstream_port else _Uvicorn(fake_listener())
        self.tmp = tmp

    def __enter__(self):
        self.upstream.__enter__()
        feed, live = self.tmp / "feed", self.tmp / "live"
        feed.mkdir(exist_ok=True)
        live.mkdir(exist_ok=True)
        client = httpx.AsyncClient(base_url=f"http://127.0.0.1:{self.upstream.port}", timeout=5)
        self.stub = _Uvicorn(A.create_app(A.StubSettings(feed_dir=feed, live_dir=live), client=client))
        self.stub.__enter__()
        self.port = self.stub.port
        return self

    def __exit__(self, *a):
        self.stub.__exit__()
        self.upstream.__exit__()


def page_state(port: int, query: str = "", wait_s: float = 7.0) -> dict:
    """Load the page in headless Edge over CDP, let it run for ``wait_s`` seconds of real time, return what it shows."""
    with cdp_min.Page(1500, 1000) as pg:
        pg.goto(f"http://127.0.0.1:{port}/{query}", wait_s)
        return {"data": pg.dataset(), "pill": pg.text("#hdr-stream"), "readings": pg.text("#readings"),
                "row_ids": pg.evaluate("JSON.stringify([...document.querySelectorAll('#readings tbody tr td:first-child')]"
                                       ".map(e => e.textContent))")}


def test_all_14_meters_are_in_the_readings_table_and_none_is_clipped(tmp_path):
    with Server(tmp_path) as s:
        st = page_state(s.port, "?nostream", wait_s=5)
    assert st["data"]["readingsRows"] == "14"
    assert st["data"]["readingsClipped"] == "false"
    ids = json.loads(st["row_ids"])
    assert ids == [f"m{k}" for k in range(10, 24)]                        # m22 and m23 included; no bus-level meters


def test_page_gets_live_updates_through_the_stream_and_the_indicator_says_so(tmp_path):
    with Server(tmp_path) as s:
        st = page_state(s.port, "", wait_s=8)
    assert st["data"]["stream"] == "connected"
    assert int(st["data"]["streamEvents"]) >= 5                           # events arrived over the stream
    assert re.fullmatch(r"stream: live · \d+ events", st["pill"])


def test_stream_events_drive_the_refreshes_not_only_polling(tmp_path):
    """With the stream connected the polling is a 10 s safety net, so within a few seconds of events the readings
    must already have been refreshed more often than polling alone could (polling at 2 s would also do 3-4 refreshes;
    the stream's debounced refresh runs about every 0.4 s)."""
    with Server(tmp_path) as s:
        with cdp_min.Page(1500, 1000) as pg:
            pg.goto(f"http://127.0.0.1:{s.port}/", 3)
            pg.evaluate("window.__n = 0; new MutationObserver(() => window.__n++).observe("
                        "document.querySelector('#readings tbody'), {childList: true});")
            time.sleep(4)
            refreshes = int(pg.evaluate("window.__n"))
            state = pg.dataset()
    assert state["stream"] == "connected"
    assert refreshes >= 6, f"only {refreshes} table refreshes in 4 s: updates look poll-driven"


def test_indicator_says_disabled_when_the_stream_is_switched_off(tmp_path):
    with Server(tmp_path) as s:
        st = page_state(s.port, "?nostream", wait_s=3)
    assert st["data"]["stream"] == "disabled" and "stream: disabled" in st["pill"]
    assert "streamEvents" not in st["data"]


def test_indicator_says_down_when_the_upstream_stream_is_unreachable(tmp_path):
    feed, live = tmp_path / "feed", tmp_path / "live"
    feed.mkdir()
    live.mkdir()
    client = httpx.AsyncClient(base_url=f"http://127.0.0.1:{_free_port()}", timeout=2)      # nothing listens there
    with _Uvicorn(A.create_app(A.StubSettings(feed_dir=feed, live_dir=live), client=client)) as stub:
        st = page_state(stub.port, "", wait_s=10)
    assert st["data"]["stream"] == "down" and "stream: down, polling" in st["pill"]
