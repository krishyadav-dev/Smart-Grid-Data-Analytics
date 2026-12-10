"""FastAPI app: report-mode API, map layout, and the built web app (plan.md §4)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, FastAPI, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel, Field

from . import conditions, detail, geo, live, ops, replay, results, trigger
from .settings import DashboardSettings

api = APIRouter(prefix="/api")
DAY = r"^\d{4}-\d{2}-\d{2}$"


def _s(request: Request) -> DashboardSettings:
    return request.app.state.settings


@api.get("/config")
def config(request: Request) -> dict:
    s = _s(request)
    return {"feeder_id": s.feeder_id, "basemap": "OpenStreetMap (OpenFreeMap tiles)",
            "mode": {"report": True, "live": False},
            "map_note": "Illustrative placement of the IEEE 13-bus test feeder (Stage B, 11 kV) in Delhi; "
                        "not a real DISCOM network."}


@api.get("/geo/layout")
def geo_layout(request: Request) -> JSONResponse:
    try:
        return JSONResponse(geo.layout(_s(request).config_dir))
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


@api.get("/meta")
def meta(request: Request) -> dict:
    return geo.meta(_s(request).config_dir)


@api.get("/results/faults")
def results_faults(request: Request) -> dict:
    return results.faults(_s(request).results_dir)


@api.get("/results/faults/events")
def results_fault_events(request: Request) -> dict:
    s = _s(request)
    return results.fault_events(s.results_dir, s.config_dir)


@api.get("/results/theft")
def results_theft(request: Request) -> dict:
    return results.theft(_s(request).results_dir)


@api.get("/results/theft/dt-daily")
def results_theft_dt_daily(request: Request) -> dict:
    return detail.theft_dt_daily(_s(request).results_dir)


@api.get("/results/theft/inspection")
def results_theft_inspection(request: Request, dt: Optional[str] = None,
                             limit: int = Query(25, ge=1, le=500)) -> dict:
    return detail.theft_inspection(_s(request).results_dir, dt, limit)


@api.get("/results/faults/bursts/{event_id}")
def results_fault_burst(request: Request, event_id: int) -> dict:
    return detail.fault_burst(_s(request).results_dir, event_id)


@api.get("/results/grid/daily")
def results_grid_daily(request: Request) -> dict:
    s = _s(request)
    return detail.grid_daily(s.results_dir, s.config_dir, s.data_dir)


@api.get("/results/grid/day/{day}")
def results_grid_day(request: Request, day: str = Path(pattern=DAY)) -> dict:
    s = _s(request)
    return detail.grid_day(s.results_dir, s.config_dir, s.data_dir, day)


@api.get("/results/thermal/daily")
def results_thermal_daily(request: Request) -> dict:
    s = _s(request)
    return detail.thermal_daily(s.results_dir, s.config_dir, s.data_dir)


@api.get("/results/thermal/day/{day}")
def results_thermal_day(request: Request, day: str = Path(pattern=DAY)) -> dict:
    s = _s(request)
    return detail.thermal_day(s.results_dir, s.config_dir, s.data_dir, day)


@api.get("/results/unbalance/daily")
def results_unbalance_daily(request: Request) -> dict:
    s = _s(request)
    return detail.vuf_daily(s.results_dir, s.config_dir)


@api.get("/results/thermal")
def results_thermal(request: Request) -> dict:
    return results.thermal(_s(request).results_dir)


@api.get("/results/unbalance")
def results_unbalance(request: Request) -> dict:
    return results.unbalance(_s(request).results_dir)


@api.get("/results/lv-outage")
def results_lv_outage(request: Request) -> dict:
    return results.lv_outage(_s(request).results_dir)


@api.get("/results/platform")
def results_platform(request: Request) -> dict:
    return results.platform(_s(request).results_dir)


@api.get("/results/ingestion")
def results_ingestion(request: Request) -> dict:
    return results.ingestion(_s(request).results_dir)


class FaultRequest(BaseModel):
    bus: str = Field(..., examples=["692"])
    ftype: str = Field(..., examples=["LL"])
    phases: str = Field(..., examples=["ab"])
    rf_ohm: Optional[float] = Field(None, description="fault resistance in ohm; null = arc (LL, 3PH only)")
    time: str = Field(..., examples=["2024-06-25T14:05:00"], description="IST wall time in 2024")


@api.get("/faults/options")
def fault_options(request: Request) -> dict:
    s = _s(request)
    return trigger.options(s.config_dir, s.results_dir)


@api.post("/faults/simulate")
def fault_simulate(request: Request, req: FaultRequest) -> dict:
    s = _s(request)
    try:
        return trigger.simulate(s.config_dir, s.results_dir, req.bus, req.ftype, req.phases, req.rf_ohm, req.time)
    except trigger.TriggerError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


# ----------------------------------------------------------------- operations (operator / technician)

def _store(request: Request) -> ops.IncidentStore:
    return request.app.state.incidents


class TriggerRequest(BaseModel):
    cause: str = Field(..., examples=["tree"])
    bus: Optional[str] = Field(None, examples=["684"], description="fault bus; empty = a random bus")
    time: Optional[str] = Field(None, description="2024 IST wall time; empty = today's time of day in 2024")
    device: Optional[str] = Field(None, description="LT causes: GIS device (circuit / incomer) or DT; empty = random")


class ActionRequest(BaseModel):
    action: str = Field(..., examples=["reclose"])
    role: str = Field("operator", pattern="^(operator|technician)$")
    team: Optional[str] = None
    note: Optional[str] = Field(None, max_length=1000)


OPERATOR_ACTIONS = {"reclose", "isolate", "dispatch", "restore", "cancel"}
TECHNICIAN_ACTIONS = {"accept", "arrive", "fixed"}


class ReplayRequest(BaseModel):
    action: str = Field(..., examples=["start"], description="start | pause | resume | next | stop | speed")
    speed: Optional[int] = Field(None, description="simulated seconds per wall second")
    date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="with start: the recorded day to replay")


def _replay(request: Request) -> replay.Replay:
    return request.app.state.replay


@api.get("/ops/replay")
def ops_replay(request: Request) -> dict:
    return _replay(request).state()


@api.post("/ops/replay")
def ops_replay_control(request: Request, req: ReplayRequest) -> dict:
    try:
        return _replay(request).control(req.action, req.speed, req.date)
    except ops.OpsError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@api.get("/ops/replay/score")
def ops_replay_score(request: Request) -> dict:
    try:
        return _replay(request).score()
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@api.get("/ops/conditions")
def ops_conditions(request: Request, date: Optional[str] = Query(None, pattern=DAY),
                   time: Optional[str] = Query(None, pattern=r"^\d{2}:\d{2}$")) -> dict:
    s = _s(request)
    return conditions.conditions(s.results_dir, s.config_dir, s.data_dir, date, time)


@api.get("/ops/network")
def ops_network(request: Request) -> dict:
    return ops.network(_s(request).config_dir)


@api.get("/ops/incidents")
def ops_incidents(request: Request, active: bool = False) -> list:
    _replay(request).advance()
    request.app.state.live.advance()
    return _store(request).list(active_only=active)


@api.get("/ops/live")
def ops_live(request: Request) -> dict:
    """Live mode: is the pipeline running, what it has counted, and the alerts it has raised."""
    return request.app.state.live.status()


@api.get("/ops/summary")
def ops_summary(request: Request, date: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict:
    """One day of operations: every incident, what was done, the whole log, what the day shows."""
    return _store(request).summary(date)


@api.post("/ops/incidents")
def ops_trigger(request: Request, req: TriggerRequest) -> dict:
    try:
        return _store(request).trigger(req.cause, req.bus, req.time, req.device)
    except (ops.OpsError, trigger.TriggerError) as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@api.get("/ops/incidents/{iid}")
def ops_incident(request: Request, iid: str) -> dict:
    try:
        return _store(request).get(iid)
    except ops.NotFound as e:
        raise HTTPException(status_code=404, detail="no such incident") from e


@api.post("/ops/incidents/{iid}/actions")
def ops_action(request: Request, iid: str, req: ActionRequest) -> dict:
    allowed = OPERATOR_ACTIONS if req.role == "operator" else TECHNICIAN_ACTIONS
    if req.action not in allowed:
        raise HTTPException(status_code=403, detail=f"a {req.role} cannot '{req.action}'")
    try:
        return _store(request).act(iid, req.action, req.role.title(), team=req.team, note=req.note)
    except ops.NotFound as e:
        raise HTTPException(status_code=404, detail="no such incident") from e
    except ops.OpsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@api.post("/ops/incidents/{iid}/photos")
async def ops_photo(request: Request, iid: str, stage: str = Query(..., pattern="^(before|after)$")) -> dict:
    """Raw image body (Content-Type image/jpeg, image/png or image/webp), at most 8 MB."""
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > ops.MAX_PHOTO_BYTES:
            raise HTTPException(status_code=413, detail="photo is larger than 8 MB")
    try:
        return _store(request).add_photo(iid, stage, request.headers.get("content-type", ""), bytes(data))
    except ops.NotFound as e:
        raise HTTPException(status_code=404, detail="no such incident") from e
    except ops.OpsError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@api.get("/ops/photos/{name}")
def ops_photo_file(request: Request, name: str = Path(pattern=r"^[0-9a-f]{8}_(before|after)_\d+_[0-9a-f]{6}\.(jpg|png|webp)$")):
    try:
        return FileResponse(_store(request).photo_path(name), headers={"Cache-Control": "private, max-age=86400"})
    except ops.NotFound as e:
        raise HTTPException(status_code=404, detail="no such photo") from e


def create_app(settings: Optional[DashboardSettings] = None) -> FastAPI:
    s = settings or DashboardSettings()
    app = FastAPI(title="Smart Grid Dashboard", version="0.1.0",
                  description="Layer 4: report mode over the frozen Layer 3 results, and the feeder map.")
    app.state.settings = s
    app.state.incidents = ops.IncidentStore(s.ops_dir, s.config_dir, s.results_dir)
    app.state.replay = replay.Replay(s.replay_alerts, s.replay_scores, app.state.incidents,
                                     tuple(s.replay_alerts_extra), s.replay_batch_faults)
    app.state.live = live.LiveFeed(s.live_dir or s.ops_dir / "live", app.state.incidents, s.live_listener)
    if s.dev_origin:
        app.add_middleware(CORSMiddleware, allow_origins=[s.dev_origin], allow_methods=["GET", "POST"], allow_headers=["*"])
    app.add_middleware(GZipMiddleware, minimum_size=2048)
    app.include_router(api)

    index = s.web_dist / "index.html"
    if index.exists():
        app.mount("/assets", StaticFiles(directory=s.web_dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):                             # client-side routes fall back to index.html
            if path.startswith("api/"):
                raise HTTPException(status_code=404)
            f = (s.web_dist / path).resolve()
            if path and f.is_file() and f.is_relative_to(s.web_dist.resolve()):
                return FileResponse(f)
            return FileResponse(index)
    else:
        @app.get("/", include_in_schema=False)
        def no_web() -> dict:
            return {"detail": "web app not built: cd web && npm install && npm run build", "api": "/docs"}
    return app
