"""
Layer 1 AMI field process: the consumer meters on the wire.

One TCP server stands for the field network between the 5,824 consumer meters and the head-end system
(HES).  It speaks the frame protocol of ``src/ingestion/ami_wire.py`` (IS 15959-2 data model, not DLMS/COSEM):

- the HES **reads** block-load profiles and daily energies by bulk request per DT group, and the event logs;
- the meters **push** the Event Status Word on Last Gasp and First Breath, one frame per meter and event.

Replay (like ``meter_server``): the simulated clock starts at ``--start-delay`` seconds after launch and runs at
``speed`` simulated seconds per wall second.  A block is readable once its 15 min have elapsed; a push is sent
when its simulated arrival time is reached (``consumer_meters.build_events`` has already applied the field
network's delay, loss and retries).  Pushes sent while no HES is connected are lost and counted.

PowerShell::

    venv\\Scripts\\python scripts\\run_ami_field.py --start 2024-03-11 --end 2024-03-11 --speed 900
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

from src.ingestion import ami_wire as W
from src.ingestion.ami_map import AmiMap

from .consumer_meters import STEP, ConsumerFleet, EventSet

logger = logging.getLogger(__name__)
IST = "+05:30"


def iso_s(t: pd.Timestamp) -> str:
    return pd.Timestamp(t).floor("s").strftime("%Y-%m-%dT%H:%M:%S") + IST


def iso_min(t: pd.Timestamp) -> str:
    return pd.Timestamp(t).floor("min").strftime("%Y-%m-%dT%H:%M:00") + IST


class FieldResponder:
    """The request/response and push logic, independent of the transport and the clock (the in-process
    batch path in ``offline_pipeline`` drives it directly)."""

    def __init__(self, fleet: ConsumerFleet, events: EventSet, amap: Optional[AmiMap] = None):
        self.fleet = fleet
        self.events = events
        self.amap = amap or AmiMap.load()
        self.push_obis = self.amap.raw["objects"]["event_push_setup"]["obis"]

    def hello(self, speed: float, sim_now: pd.Timestamp, start_in_s: float = 0.0) -> bytes:
        f = self.fleet
        return W.encode_frame(W.HELLO, {
            "proto": 1, "schema_version": self.amap.schema_version, "t0": iso_s(f.t0),
            "step_s": int(STEP.total_seconds()), "n_blocks": f.n_blocks, "speed": speed,
            "sim_now": iso_s(sim_now), "start_in_s": round(float(start_in_s), 3), "n_meters": f.n_meters,
            "groups": {d: [f.ids[i] for i in rows] for d, rows in f.groups.items()}})

    def complete_blocks(self, sim_now: pd.Timestamp) -> int:
        return int(np.clip((pd.Timestamp(sim_now) - self.fleet.t0) // STEP, 0, self.fleet.n_blocks))

    def respond(self, req: W.Frame, sim_now: pd.Timestamp) -> bytes:
        f = self.fleet
        h = req.header
        rid = h.get("req_id")
        group = h.get("group")
        if group not in f.groups:
            return W.encode_frame(W.ERROR, {"req_id": rid, "error": f"unknown group {group!r}"})
        rows = f.groups[group]
        ids = [f.ids[i] for i in rows]
        if req.type == W.READ_PROFILE:
            lo = int(h["from_block"])
            n = max(0, min(int(h["n_blocks"]), self.complete_blocks(sim_now) - lo))
            _, wh, v = f.read_profile(group, lo, n)
            return W.encode_frame(W.PROFILE, {"req_id": rid, "group": group, "from_block": lo, "n_blocks": int(wh.shape[1]),
                                              "requested": int(h["n_blocks"]), "meters": ids, "sim_now": iso_s(sim_now)},
                                  W.pack_profile(wh, v))
        if req.type == W.READ_DAILY:
            day = (pd.Timestamp(h["day"]) - f.t0).days
            done = (pd.Timestamp(sim_now) - f.t0) // pd.Timedelta(days=1)
            if not 0 <= day < f.n_days or day >= done:
                return W.encode_frame(W.ERROR, {"req_id": rid, "error": f"day {h['day']} not complete or outside the window"})
            _, kwh = f.read_daily(group, day)
            return W.encode_frame(W.DAILY, {"req_id": rid, "group": group, "day": h["day"], "meters": ids,
                                            "sim_now": iso_s(sim_now)}, W.pack_daily(kwh))
        if req.type == W.READ_LOG:
            after = h.get("after_seq") or {}
            out: dict[str, list] = {}
            for i in rows:
                m = f.ids[i]
                ent = self.events.read_log(int(i), pd.Timestamp(sim_now), int(after.get(m, 0)))
                if ent:
                    out[m] = [[e.seq, e.event_id, iso_min(e.t), e.v100] for e in ent]
            return W.encode_frame(W.LOG, {"req_id": rid, "group": group, "entries": out, "sim_now": iso_s(sim_now)})
        return W.encode_frame(W.ERROR, {"req_id": rid, "error": f"unsupported request {req.name}"})

    def push_frame(self, p, wall: bool = False) -> bytes:
        """``wall=True`` (live) adds the sending wall clock, for per-hop latency; the batch path leaves it out so
        its documents are deterministic."""
        h = {"meter": self.fleet.ids[p.meter], "setup": self.push_obis, "rtc": iso_s(p.t_rtc), "esw": W.esw_hex(p.bits)}
        if wall:
            h["t_wall_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        return W.encode_frame(W.PUSH, h)


class AmiFieldServer:
    def __init__(self, fleet: ConsumerFleet, events: EventSet, speed: float = 900.0, host: str = "127.0.0.1",
                 port: int = 5030, start_delay_s: float = 0.0, amap: Optional[AmiMap] = None):
        self.responder = FieldResponder(fleet, events, amap)
        self.fleet, self.events = fleet, events
        self.speed, self.host, self.port = speed, host, port
        self.start_delay_s = start_delay_s
        self._wall0: Optional[float] = None
        self._writers: list[asyncio.StreamWriter] = []
        self.stats = {"connections": 0, "requests": 0, "responses_bytes": 0, "pushes_sent": 0,
                      "pushes_no_session": 0, "errors": 0}
        self.server: Optional[asyncio.AbstractServer] = None

    # -- the simulated clock -------------------------------------------------------------------------------------------
    def sim_now(self) -> pd.Timestamp:
        end = self.fleet.block_end(self.fleet.n_blocks - 1)
        if self._wall0 is None or time.monotonic() < self._wall0:
            return self.fleet.t0
        t = self.fleet.t0 + pd.Timedelta(seconds=(time.monotonic() - self._wall0) * self.speed)
        return min(t, end)

    def _wall_until(self, t_sim: pd.Timestamp) -> float:
        """Wall seconds until a simulated instant (<= 0: already due)."""
        return self._wall0 + (pd.Timestamp(t_sim) - self.fleet.t0).total_seconds() / self.speed - time.monotonic()

    # -- connections -----------------------------------------------------------------------------------------------------
    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.stats["connections"] += 1
        self._writers.append(writer)
        try:
            start_in = max(0.0, (self._wall0 or time.monotonic()) - time.monotonic())
            writer.write(self.responder.hello(self.speed, self.sim_now(), start_in))
            await writer.drain()
            while True:
                frame = await W.read_frame(reader)
                if frame is None:
                    break
                self.stats["requests"] += 1
                try:
                    out = self.responder.respond(frame, self.sim_now())
                except Exception as exc:   # noqa: BLE001 -- a malformed request must not stop the field process
                    self.stats["errors"] += 1
                    out = W.encode_frame(W.ERROR, {"req_id": frame.header.get("req_id"), "error": str(exc)[:200]})
                self.stats["responses_bytes"] += len(out)
                writer.write(out)
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            if writer in self._writers:
                self._writers.remove(writer)
            writer.close()

    async def _push_pump(self) -> None:
        pushes = self.events.pushes
        i = 0
        while i < len(pushes):
            wait = self._wall_until(pushes[i].arrival)
            if wait > 0:
                await asyncio.sleep(min(wait, 0.5))
                continue
            n = 0
            while i < len(pushes) and self._wall_until(pushes[i].arrival) <= 0:
                frame = self.responder.push_frame(pushes[i], wall=True)
                if not self._writers:
                    self.stats["pushes_no_session"] += 1
                for w in list(self._writers):
                    w.write(frame)
                self.stats["pushes_sent"] += int(bool(self._writers))
                i += 1
                n += 1
                if n % 256 == 0:
                    await asyncio.sleep(0)
            for w in list(self._writers):
                try:
                    await w.drain()
                except ConnectionError:
                    pass

    async def run(self) -> None:
        self.server = await asyncio.start_server(self._client, self.host, self.port)
        self._wall0 = time.monotonic() + self.start_delay_s
        logger.info("AMI field process on %s:%d: %d meters, %d blocks, %d pushes scheduled, %.0fx",
                    self.host, self.port, self.fleet.n_meters, self.fleet.n_blocks, len(self.events.pushes), self.speed)
        pump = asyncio.create_task(self._push_pump())
        try:
            async with self.server:
                await self.server.serve_forever()
        finally:
            pump.cancel()
            await asyncio.gather(pump, return_exceptions=True)
