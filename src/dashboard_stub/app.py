"""The stub's server: read-only JSON endpoints under ``/api/stub`` and one static page.

Every file the stub reads is named in the whitelists below and resolved inside a fixed directory, so no request can
make it read anything else (in particular no label or truth file).  Live data come from the listener over HTTP; the
stub holds no state of its own.
"""

from __future__ import annotations

import json
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
import yaml
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse

ROOT = Path(__file__).resolve().parents[2]
PKG = Path(__file__).resolve().parent
STATIC = PKG / "static"

# The only files the stub reads, by directory.  (Everything else is the listener over HTTP.)
CONFIG_FILES = ("meters.yaml", "zones.yaml", "lv_gis_v2.csv")
FEED_FILES = ("meta.json", "theft_c1.json", "theft_stage5.json", "theft_balance.json", "thermal_days.json")
LIVE_FILES = ("alerts.jsonl", "live_state.json")
CLAIMS_FILE = PKG / "claims.json"

BANNER = ("STUB: a bare-bones placeholder for Layer 4, replaceable. Demonstration data: dataset v2 "
          "(synthetic households and a simulated feeder).")
STREAM_KINDS = "telemetry,event,ami_event"


@dataclass
class StubSettings:
    listener_url: str = "http://127.0.0.1:8000"
    config_dir: Path = ROOT / "config"
    feed_dir: Path = ROOT / "results" / "final" / "phase5" / "feed"
    live_dir: Path = ROOT / "results" / "final" / "phase5" / "live"
    port: int = 8080
    http_timeout_s: float = 3.0


class Files:
    """Whitelisted file access."""

    def __init__(self, s: StubSettings):
        self.dirs = {"config": (Path(s.config_dir), CONFIG_FILES), "feed": (Path(s.feed_dir), FEED_FILES),
                     "live": (Path(s.live_dir), LIVE_FILES)}

    def path(self, kind: str, name: str) -> Path:
        base, allowed = self.dirs[kind]
        if name not in allowed:
            raise PermissionError(f"the stub does not read {kind}/{name}")
        return base / name

    def text(self, kind: str, name: str) -> Optional[str]:
        p = self.path(kind, name)
        return p.read_text(encoding="utf-8") if p.exists() else None

    def json(self, kind: str, name: str) -> Optional[dict]:
        t = self.text(kind, name)
        if t is None:
            return None
        try:
            return json.loads(t)
        except json.JSONDecodeError:
            return None                              # a file being replaced; the next poll gets it

    def yaml(self, name: str) -> dict:
        return yaml.safe_load(self.text("config", name))

    def mtime(self, kind: str, name: str) -> Optional[float]:
        p = self.path(kind, name)
        return p.stat().st_mtime if p.exists() else None

    def jsonl(self, name: str) -> list:
        t = self.text("live", name) or ""
        out = []
        for line in t.splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue                             # the half-written last line
        return out


def _bus_of(meter: dict) -> str:
    if meter["role"] == "feeder_head":
        return "650"
    m = re.match(r"dt_(\d+)_", meter["load_id"])
    return m.group(1) if m else ""


def feeder_view(f: Files) -> dict:
    meters = [m for m in f.yaml("meters.yaml")["meters"] if m["role"] != "bus_virtual"]
    z = f.yaml("zones.yaml")
    return {"root": "650", "tree": {str(k): str(v) for k, v in z["feeder_tree"].items()},
            "zones": [{"id": x["id"], "name": x["name"], "buses": [str(b) for b in x["buses"]]} for x in z["zones"]],
            "meters": [{"meter_id": m["meter_id"], "load_id": m["load_id"], "role": m["role"], "bus": _bus_of(m),
                        "i_rated_a": m["i_rated_a"], "v_base_ln_v": m["v_base_ln_v"]} for m in meters]}


def group_alerts(rows: list, limit: int) -> list:
    """One entry per alert id: the latest stage and the history of stages, newest alert first."""
    by: dict = {}
    for r in rows:
        e = by.setdefault(r["alert_id"], {"alert_id": r["alert_id"], "kind": r["kind"], "stages": []})
        e["stages"].append({"stage": r["stage"], "seq": r["seq"], "t_alert_utc": r["t_alert_utc"]})
        e["latest"] = r
        e["first_seq"] = min(e.get("first_seq", r["seq"]), r["seq"])
        e["last_seq"] = r["seq"]
    return sorted(by.values(), key=lambda e: -e["last_seq"])[:limit]


def reading(info: dict, latest: Optional[dict], now: datetime) -> dict:
    out = {"meter_id": info["meter_id"], "load_id": info["load_id"], "role": info["role"],
           "link_state": info.get("link_state"), "messages": info.get("messages")}
    if not latest:
        return {**out, "t_sim": None}
    m = latest.get("measurements", {})
    v, i = m.get("voltage_v", {}), m.get("current_a", {})
    base, rated = info.get("v_base_ln_v"), info.get("i_rated_a")
    age = None
    t_recv = (latest.get("ingest") or {}).get("t_recv_utc")
    if t_recv:
        age = round((now - datetime.fromisoformat(t_recv.replace("Z", "+00:00"))).total_seconds(), 1)
    return {**out, "t_sim": latest.get("t_sim"), "voltage_v": v, "current_a": i,
            "voltage_pu": {p: round(x / base, 4) for p, x in v.items()} if base and v else None,
            "loading_pu": round(max(i.values()) / rated, 4) if rated and i else None,
            "active_power_kw": (m.get("active_power_kw") or {}).get("total"),
            "flags": (latest.get("quality") or {}).get("flags", []), "age_s": age}


def create_app(settings: Optional[StubSettings] = None, client: Optional[httpx.AsyncClient] = None) -> FastAPI:
    s = settings or StubSettings()
    files = Files(s)
    own_client = client is None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if own_client:
            app.state.client = httpx.AsyncClient(base_url=s.listener_url, timeout=s.http_timeout_s)
        try:
            yield
        finally:
            if own_client:
                await app.state.client.aclose()

    app = FastAPI(title="Layer 4 stub (replaceable)", version="1.0", lifespan=lifespan)
    app.state.settings, app.state.files, app.state.client = s, files, client

    async def listener_get(path: str, **params):
        r = await app.state.client.get(path, params=params or None)
        r.raise_for_status()
        return r.json()

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", media_type="text/html")

    @app.get("/api/stub/meta")
    def meta():
        return {"stub": True, "banner": BANNER, "listener_url": s.listener_url,
                "feed": files.json("feed", "meta.json"), "port": s.port}

    @app.get("/api/stub/health")
    async def health():
        out = {"stub": True, "listener": {"url": s.listener_url, "reachable": False}}
        try:
            out["listener"].update(await listener_get("/health"), reachable=True)
        except Exception as exc:  # noqa: BLE001
            out["listener"]["error"] = type(exc).__name__
        now = time.time()
        out["files"] = {f"{k}/{n}": (None if files.mtime(k, n) is None else round(now - files.mtime(k, n), 1))
                        for k, names in (("feed", FEED_FILES), ("live", LIVE_FILES)) for n in names}
        return out

    @app.get("/api/stub/feeder")
    def feeder():
        return feeder_view(files)

    @app.get("/api/stub/live/readings")
    async def live_readings():
        view = feeder_view(files)
        phys = {m["meter_id"] for m in view["meters"]}
        now = datetime.now(timezone.utc)
        try:
            infos = [m for m in await listener_get("/api/v1/meters") if m["meter_id"] in phys]
            out = []
            for info in infos:
                try:
                    latest = await listener_get(f"/api/v1/meters/{info['meter_id']}/latest")
                except httpx.HTTPStatusError:
                    latest = None                    # no data yet (404)
                out.append(reading(info, latest, now))
        except Exception as exc:  # noqa: BLE001
            return {"listener": "unreachable", "error": type(exc).__name__, "meters": []}
        return {"listener": "ok", "meters": out}

    @app.get("/api/stub/live/stats")
    async def live_stats():
        try:
            st = await listener_get("/api/v1/stats")
        except Exception as exc:  # noqa: BLE001
            return {"listener": "unreachable", "error": type(exc).__name__}
        lat = st.get("latency_ms", {}).get("total", {})
        ami = st.get("ami") or {}
        return {"listener": "ok", "received": st["received"], "accepted": st["accepted"], "rejected": st["rejected"],
                "dlq_published": st["dlq_published"], "events_accepted": st.get("events", {}).get("accepted"),
                "latency_ms_total": {k: lat.get(k) for k in ("n", "p50", "p95")},
                "ami": {"received": ami.get("received"), "profile_blocks": ami.get("profile_blocks"),
                        "rejected": ami.get("rejected"), "latency_ms": (ami.get("latency_ms") or {}).get("total")}
                if ami else None}

    @app.get("/api/stub/live/stream")
    async def live_stream(kinds: str = STREAM_KINDS):
        """The listener's SSE stream, passed through (the page needs one same-origin connection).  An unreachable
        listener is a 502 before any byte is sent, so the page's connection indicator sees a failed connection."""
        try:
            req = app.state.client.build_request("GET", "/api/v1/stream", params={"kinds": kinds},
                                                 timeout=httpx.Timeout(s.http_timeout_s, read=None))
            r = await app.state.client.send(req, stream=True)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"listener not reachable ({type(exc).__name__})")
        if r.status_code != 200:
            await r.aclose()
            raise HTTPException(502, f"listener answered {r.status_code}")

        async def body():
            try:
                async for chunk in r.aiter_raw():
                    yield chunk
            except Exception as exc:  # noqa: BLE001 — the listener went away mid-stream
                yield ("event: stub_error\ndata: " + json.dumps({"error": type(exc).__name__}) + "\n\n").encode()
            finally:
                await r.aclose()
        return StreamingResponse(body(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/stub/alerts")
    def alerts(limit: int = Query(50, ge=1, le=500), kind: Optional[str] = None):
        rows = files.jsonl("alerts.jsonl")
        if kind:
            rows = [r for r in rows if r["kind"] == kind]
        return {"n_rows": len(rows), "alerts": group_alerts(rows, limit)}

    @app.get("/api/stub/consumers")
    def consumers():
        st = files.json("live", "live_state.json") or {}
        gis = files.text("config", "lv_gis_v2.csv")
        sizes: dict = {}
        for line in (gis or "").splitlines()[1:]:
            dt = line.split(",")[2]
            sizes[dt] = sizes.get(dt, 0) + 1
        live = {c["dt"]: c for c in st.get("consumers", [])}
        rows = [{"dt": d, "meters": n, "reporting": live.get(d, {}).get("reporting"),
                 "unreachable": live.get(d, {}).get("unreachable"),
                 "last_read_sim": live.get(d, {}).get("last_read_sim"),
                 "last_gasp_pushes": live.get(d, {}).get("last_gasp_pushes", 0),
                 "first_breath_pushes": live.get(d, {}).get("first_breath_pushes", 0)}
                for d, n in sorted(sizes.items())]
        return {"live_state_available": bool(st), "updated_utc": st.get("updated_utc"), "dts": rows,
                "lv": st.get("lv"), "counts": st.get("counts"),
                "note": "reporting = meters answered by the latest bulk read of the DT group; unreachable = unknown, "
                        "not energised; push counts are Last Gasp and First Breath pushes received"}

    @app.get("/api/stub/thermal")
    def thermal():
        st = files.json("live", "live_state.json") or {}
        days = files.json("feed", "thermal_days.json")
        return {"live": st.get("thermal") or None, "feed": days}

    def _theft(method: str):
        name = {"c1": "theft_c1.json", "stage5": "theft_stage5.json"}.get(method)
        if name is None:
            raise HTTPException(422, "method must be c1 or stage5")
        d = files.json("feed", name)
        if d is None:
            raise HTTPException(404, f"feed file {name} not built: run scripts/build_stub_feed.py")
        return d

    @app.get("/api/stub/theft/months")
    def theft_months(method: str = "c1"):
        d = _theft(method)
        return {"method": d["method"], "months": [m["month"] for m in d["months"]]}

    @app.get("/api/stub/theft")
    def theft(method: str = "c1", month: Optional[str] = None):
        d = _theft(method)
        m = next((x for x in d["months"] if x["month"] == (month or d["months"][-1]["month"])), None)
        if m is None:
            raise HTTPException(404, f"no list for {month}")
        return {"method_key": method, "method": d["method"], "claims_key": "theft_c1" if method == "c1" else "theft_stage5",
                **({"twin_rule": d["twin_rule"]} if "twin_rule" in d else {"folds": d.get("folds")}), **m}

    @app.get("/api/stub/theft/balance")
    def theft_balance():
        d = files.json("feed", "theft_balance.json")
        if d is None:
            raise HTTPException(404, "feed file theft_balance.json not built: run scripts/build_stub_feed.py")
        return d

    @app.get("/api/stub/claims")
    def claims():
        return json.loads(CLAIMS_FILE.read_text(encoding="utf-8"))

    return app


app_factory = create_app
