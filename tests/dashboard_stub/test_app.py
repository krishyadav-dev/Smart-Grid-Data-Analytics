"""Phase 5: every endpoint of the dashboard stub, with the real listener app behind it (in process)."""

import asyncio
import json
from datetime import timedelta

import httpx
import pytest

from src.analytics import alerts as AL
from src.dashboard_stub import app as A
from src.ingestion.config import ListenerSettings
from src.ingestion.listener.app import create_app as create_listener
from tests.ingestion.helpers import NOW, T0, encode, topic_for, valid_doc

FEEDER = "ieee13_11kv"
LOAD = {"m10": "feeder_head_650", "m11": "dt_634_1", "m12": "dt_645_1"}


class _Cut(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b": stream open\n\n"
        raise httpx.ReadError("cut")


def run(coro):
    return asyncio.run(coro)


class Rig:
    """A stub app wired to an in-process listener, with temporary feed and live directories."""

    def __init__(self, tmp_path):
        self.feed, self.live = tmp_path / "feed", tmp_path / "live"
        self.feed.mkdir()
        self.live.mkdir()
        self.listener = create_listener(ListenerSettings(mqtt_enabled=False))
        self.svc = self.listener.state.service
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.listener), base_url="http://listener")
        self.app = A.create_app(A.StubSettings(feed_dir=self.feed, live_dir=self.live), client=client)

    def get(self, path, **kw):
        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://stub") as c:
                return await c.get(path, **kw)
        return run(go())

    def feed_doc(self, meter_id, seq=0, amps=(100.0, 90.0, 80.0)):
        doc = valid_doc(seq=seq, t_sim=T0 + timedelta(minutes=15 * seq))
        doc.update(meter_id=meter_id, unit_id=int(meter_id[1:]), load_id=LOAD[meter_id],
                   meter_role="dt" if meter_id != "m10" else "feeder_head")
        return doc


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def test_index_is_the_static_page_and_says_stub(rig):
    r = rig.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "STUB" in r.text and "<script" in r.text
    assert "https://" not in r.text.replace("http://www.w3.org", "")       # no external script, font or CDN


def test_meta_and_banner(rig):
    m = rig.get("/api/stub/meta").json()
    assert m["stub"] is True and m["banner"].startswith("STUB")


def test_feeder_view_has_the_14_physical_meters_and_the_zone_tree(rig):
    d = rig.get("/api/stub/feeder").json()
    ids = [m["meter_id"] for m in d["meters"]]
    assert ids == [f"m{k}" for k in range(10, 24)]                          # no bus-level virtual meters
    assert {m["bus"] for m in d["meters"]} >= {"650", "634", "671", "675"}
    assert d["root"] == "650" and d["tree"]["634"] == "633" and {z["id"] for z in d["zones"]} == set("ABCDEFG")
    head = next(m for m in d["meters"] if m["role"] == "feeder_head")
    assert head["bus"] == "650"


def test_live_readings_before_and_after_data(rig):
    d = rig.get("/api/stub/live/readings").json()
    assert d["listener"] == "ok" and len(d["meters"]) == 14 and all(m["t_sim"] is None for m in d["meters"])
    doc = rig.feed_doc("m11")
    topic = topic_for(doc)
    rig.svc.handle(topic, encode(doc), NOW + timedelta(milliseconds=5))
    d = rig.get("/api/stub/live/readings").json()
    m11 = next(m for m in d["meters"] if m["meter_id"] == "m11")
    assert m11["t_sim"] and m11["voltage_pu"] and m11["loading_pu"] is not None and m11["flags"] == []
    assert next(m for m in d["meters"] if m["meter_id"] == "m12")["t_sim"] is None


def test_live_readings_listener_down(tmp_path):
    def boom(request):
        raise httpx.ConnectError("down")
    app = A.create_app(A.StubSettings(feed_dir=tmp_path, live_dir=tmp_path),
                       client=httpx.AsyncClient(transport=httpx.MockTransport(boom), base_url="http://x"))

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://stub") as c:
            return (await c.get("/api/stub/live/readings")).json(), (await c.get("/api/stub/health")).json(), \
                (await c.get("/api/stub/live/stats")).json()
    rd, hl, st = run(go())
    assert rd == {"listener": "unreachable", "error": "ConnectError", "meters": []}
    assert hl["listener"]["reachable"] is False and st["listener"] == "unreachable"


def test_live_stats_and_health(rig):
    doc = rig.feed_doc("m11")
    rig.svc.handle(topic_for(doc), encode(doc), NOW + timedelta(milliseconds=5))
    st = rig.get("/api/stub/live/stats").json()
    assert st["listener"] == "ok" and st["accepted"] == 1 and st["latency_ms_total"]["n"] == 1
    h = rig.get("/api/stub/health").json()
    assert h["listener"]["reachable"] is True and "live/alerts.jsonl" in h["files"] and h["files"]["live/alerts.jsonl"] is None


def test_stream_is_passed_through_and_upstream_errors_become_an_event(tmp_path):
    body = b"event: telemetry\nid: 1\ndata: {\"meter_id\":\"m11\"}\n\n"
    seen = {}

    def ok(request):
        seen["path"], seen["q"] = request.url.path, dict(request.url.params)
        return httpx.Response(200, stream=httpx.ByteStream(body), headers={"content-type": "text/event-stream"})
    app = A.create_app(A.StubSettings(feed_dir=tmp_path, live_dir=tmp_path),
                       client=httpx.AsyncClient(transport=httpx.MockTransport(ok), base_url="http://x"))

    async def go(a):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a), base_url="http://stub") as c:
            return await c.get("/api/stub/live/stream")
    r = run(go(app))
    assert r.content == body and r.headers["content-type"].startswith("text/event-stream")
    assert seen["path"] == "/api/v1/stream" and seen["q"]["kinds"] == A.STREAM_KINDS

    def boom(request):
        raise httpx.ConnectError("down")
    app2 = A.create_app(A.StubSettings(feed_dir=tmp_path, live_dir=tmp_path),
                        client=httpx.AsyncClient(transport=httpx.MockTransport(boom), base_url="http://x"))
    r2 = run(go(app2))
    assert r2.status_code == 502 and "not reachable" in r2.json()["detail"]      # refused before any byte: the page sees a failed connection

    def cut(request):                                                          # the listener goes away mid-stream
        return httpx.Response(200, stream=_Cut())
    app3 = A.create_app(A.StubSettings(feed_dir=tmp_path, live_dir=tmp_path),
                        client=httpx.AsyncClient(transport=httpx.MockTransport(cut), base_url="http://x"))
    assert b"event: stub_error" in run(go(app3)).content


def _alert(aid, stage, kind="fault", **detail):
    return AL.make_alert(FEEDER, aid, kind, stage, "2024-10-25T10:00:00+05:30", "t", detail, engine={"name": "e"})


def test_alerts_group_by_event_and_newest_first(rig):
    sink = AL.JsonlSink(rig.live / "alerts.jsonl", truncate=True)
    sink(_alert("fault-1", "detected"))
    sink(_alert("lv-1", "located", kind="lv_outage", level="circuit"))
    sink(_alert("fault-1", "classified", ftype="SLG", zone="E"))
    with (rig.live / "alerts.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"alert_id": "half')                                       # a half-written last line is ignored
    d = rig.get("/api/stub/alerts").json()
    assert d["n_rows"] == 3 and [a["alert_id"] for a in d["alerts"]] == ["fault-1", "lv-1"]
    f1 = d["alerts"][0]
    assert [s["stage"] for s in f1["stages"]] == ["detected", "classified"] and f1["latest"]["detail"]["zone"] == "E"
    assert [a["alert_id"] for a in rig.get("/api/stub/alerts?kind=lv_outage").json()["alerts"]] == ["lv-1"]
    assert len(rig.get("/api/stub/alerts?limit=1").json()["alerts"]) == 1
    assert rig.get("/api/stub/alerts?limit=0").status_code == 422


def test_alerts_empty_without_a_runner(rig):
    assert rig.get("/api/stub/alerts").json() == {"n_rows": 0, "alerts": []}


def test_consumers_from_the_gis_and_the_live_state(rig):
    d = rig.get("/api/stub/consumers").json()
    assert d["live_state_available"] is False and sum(r["meters"] for r in d["dts"]) == 5824 and len(d["dts"]) == 13
    assert all(r["reporting"] is None and r["last_gasp_pushes"] == 0 for r in d["dts"])
    dt = d["dts"][0]["dt"]
    (rig.live / "live_state.json").write_text(json.dumps({
        "updated_utc": "x", "counts": {}, "lv": {"incidents": 1}, "thermal": {"dts": ["a"]},
        "consumers": [{"dt": dt, "meters": 10, "reporting": 90, "unreachable": 4, "last_read_sim": "t",
                       "last_gasp_pushes": 7, "first_breath_pushes": 6}]}), encoding="utf-8")
    d = rig.get("/api/stub/consumers").json()
    row = next(r for r in d["dts"] if r["dt"] == dt)
    assert d["live_state_available"] and (row["reporting"], row["unreachable"], row["last_gasp_pushes"]) == (90, 4, 7)
    assert d["lv"]["incidents"] == 1
    assert rig.get("/api/stub/thermal").json()["live"] == {"dts": ["a"]}


def _theft_doc(label, extra):
    ent = {"rank": 1, "household": "hh_00001", "meter_id": "c00001", "dt": "dt_a", **extra, "overall_rank": 1}
    mon = lambda m: {"month": m, "cutoff": m + "-28", "n_eligible": 5, "list_size": 1, "list_1pct": [ent],
                     "per_dt": {"dt_a": [ent]}}
    return {"method": label, "months": [mon("2024-11"), mon("2024-12")]}


def test_theft_endpoints(rig):
    (rig.feed / "theft_c1.json").write_text(json.dumps({**_theft_doc("C1 text", {"score_t": 9.0, "step_day": "2024-05-01", "drop_kwh_per_day": 1.0}), "twin_rule": "x"}))
    (rig.feed / "theft_stage5.json").write_text(json.dumps({**_theft_doc("S5 text", {"flag_share": 0.5, "mean_day_score": 1.0}), "folds": ["h5", "h6"]}))
    assert rig.get("/api/stub/theft/months?method=c1").json()["months"] == ["2024-11", "2024-12"]
    d = rig.get("/api/stub/theft?method=c1").json()
    assert d["month"] == "2024-12" and d["claims_key"] == "theft_c1" and d["twin_rule"] == "x" and d["list_1pct"][0]["meter_id"] == "c00001"
    d = rig.get("/api/stub/theft?method=stage5&month=2024-11").json()
    assert d["month"] == "2024-11" and d["claims_key"] == "theft_stage5" and d["folds"] == ["h5", "h6"]
    assert rig.get("/api/stub/theft?method=c1&month=2023-01").status_code == 404
    assert rig.get("/api/stub/theft?method=zheng").status_code == 422


def test_missing_feed_files_say_how_to_build_them(rig):
    for path in ("/api/stub/theft?method=c1", "/api/stub/theft/balance"):
        r = rig.get(path)
        assert r.status_code == 404 and "build_stub_feed" in r.json()["detail"]
    assert rig.get("/api/stub/thermal").json() == {"live": None, "feed": None}


def test_balance_and_thermal_feed_are_served_as_written(rig):
    (rig.feed / "theft_balance.json").write_text(json.dumps({"months": ["2024-01"], "per_dt": {"dt_a": [1.0]}}))
    (rig.feed / "thermal_days.json").write_text(json.dumps({"dts": ["dt_a"], "days": {}}))
    assert rig.get("/api/stub/theft/balance").json()["per_dt"] == {"dt_a": [1.0]}
    assert rig.get("/api/stub/thermal").json()["feed"]["dts"] == ["dt_a"]


def test_claims_are_served_with_both_numbers_for_the_lv_engine(rig):
    c = rig.get("/api/stub/claims").json()
    assert set(c) >= {"fault", "lv_outage", "theft_c1", "theft_stage5", "theft_balance", "thermal"}
    text = json.dumps(c["lv_outage"])
    assert "0.933" in text and "operation precision" in text and "1,137" in text and "128" in text
    assert "unsourced" in text and "no jitter" in text
    t1 = json.dumps(c["theft_c1"])
    assert "0.299 against 0.302" in t1 and "105 against 210" in t1 and "0.408" in t1


def test_every_endpoint_is_read_only(rig):
    paths = rig.app.openapi()["paths"]
    for p, ops in paths.items():
        assert set(ops) == {"get"}, p


def test_file_changes_while_being_replaced_do_not_crash(rig):
    (rig.live / "live_state.json").write_text('{"half', encoding="utf-8")
    assert rig.get("/api/stub/consumers").json()["live_state_available"] is False
