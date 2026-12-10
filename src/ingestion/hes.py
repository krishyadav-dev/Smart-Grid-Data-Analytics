"""Head-end system (HES) for the consumer smart meters (Layer 2, schema 2.1).

The HES is the Layer 2 counterpart of the gateway for the 5,824 consumer meters.  It connects to the Layer 1
AMI field process over TCP (frames of ``ami_wire.py``), and publishes to MQTT:

- **scheduled bulk reads** (owner decision D5): block-load profiles of each DT group every
  ``profile_read_blocks`` blocks, the group's daily energy after midnight, and an event-log catch-up;
  each answer becomes one :class:`AmiProfileBatch`, :class:`AmiDailyBatch` or, per meter,
  :class:`AmiEventLog`;
- **pushed events**: every Event Status Word push becomes one :class:`AmiEventPush`, immediately.

Values are decoded with the scales of ``config/ami_map.yaml`` and never altered.  The core
(:class:`HesCore`) is transport-free, so the in-process batch path (``offline_pipeline``) and the live process
share it.  Like the gateway, this module imports nothing from Layer 1.

CLI (PowerShell)::

    venv\\Scripts\\python -m src.ingestion.hes --config config/hes.yaml
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import numpy as np
import pandas as pd

from . import ami_wire as W
from . import topics
from .ami_map import AmiMap, AmiRoster
from .backoff import Backoff
from .config import HesConfig, load_hes_config
from .gateway import DropOldestBuffer, OutMessage, install_term_handler, run_async
from .schema import (
    AMI_SCHEMA_VERSION,
    AmiDailyBatch,
    AmiEventLog,
    AmiEventPush,
    AmiLogEntry,
    AmiMeterBlocks,
    AmiMeterDaily,
    AmiProfileBatch,
    AmiQuality,
    utc_now,
)

logger = logging.getLogger("sg.hes")
IST = "+05:30"


TYPE_KIND = {W.PROFILE: "profile", W.DAILY: "daily", W.LOG: "log"}


class HesError(RuntimeError):
    pass


@dataclass
class HesOut:
    topic: str
    model: Any
    qos: int = topics.QOS_TELEMETRY


class AmiOutMessage(OutMessage):
    """An :class:`OutMessage` whose payload is an AMI model; ``t_pub_utc`` is stamped at publish time."""

    def wire(self) -> bytes:
        if hasattr(self.payload, "t_pub_utc"):
            self.payload.t_pub_utc = utc_now()
            return self.payload.to_wire()
        return self.payload


def _iso_ist(t: pd.Timestamp) -> str:
    return pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M:%S") + IST


class HesCore:
    """Requests and frame decoding; no I/O."""

    def __init__(self, feeder_id: str, roster: AmiRoster, amap: Optional[AmiMap] = None,
                 run_id: Optional[uuid.UUID] = None):
        self.feeder_id = feeder_id
        self.roster = roster
        self.amap = amap or AmiMap.load()
        self.run_id = run_id or uuid.uuid4()
        self.t0: Optional[pd.Timestamp] = None
        self.step_s = self.amap.interval_s
        self.n_blocks = 0
        self.speed = 1.0
        self.read_seq: dict[tuple[str, str], int] = defaultdict(int)
        self.log_after: dict[str, int] = {}
        self._req = 0
        # requests awaiting an answer: req_id -> (kind, group, args); a short or failed answer is re-issued
        self.pending: dict[int, tuple[str, str, tuple]] = {}
        self.sent_at: dict[int, float] = {}
        self.rtt_ms: dict[str, list[float]] = defaultdict(list)       # request kind -> round-trip times
        self.counters: dict[str, int] = defaultdict(int)
        self._v_div = round(1.0 / self.amap.voltage_scale)

    # -- requests ---------------------------------------------------------------------------------------------------
    def _next(self) -> int:
        self._req += 1
        return self._req

    def request_profile(self, group: str, from_block: int, n_blocks: int) -> bytes:
        rid = self._next()
        self.sent_at[rid] = time.monotonic()
        self.pending[rid] = ("profile", group, (int(from_block), int(n_blocks)))
        return W.encode_frame(W.READ_PROFILE, {"req_id": rid, "group": group,
                                               "from_block": int(from_block), "n_blocks": int(n_blocks)})

    def request_daily(self, group: str, day: str) -> bytes:
        rid = self._next()
        self.sent_at[rid] = time.monotonic()
        self.pending[rid] = ("daily", group, (str(day),))
        return W.encode_frame(W.READ_DAILY, {"req_id": rid, "group": group, "day": str(day)})

    def request_log(self, group: str) -> bytes:
        rid = self._next()
        self.sent_at[rid] = time.monotonic()
        self.pending[rid] = ("log", group, ())
        after = {m: self.log_after[m] for m in self.roster.groups.get(group, ()) if self.log_after.get(m)}
        return W.encode_frame(W.READ_LOG, {"req_id": rid, "group": group, "after_seq": after})

    def reissue(self, item: tuple[str, str, tuple]) -> bytes:
        kind, group, args = item
        return {"profile": self.request_profile, "daily": self.request_daily, "log": self.request_log}[kind](group, *args)

    # -- frames ---------------------------------------------------------------------------------------------------
    def handle(self, frame: W.Frame, t_recv: Optional[datetime] = None) -> list[HesOut]:
        t_recv = t_recv or utc_now()
        self.counters[frame.name] += 1
        rid = frame.header.get("req_id")
        if rid in self.sent_at and frame.type in (W.PROFILE, W.DAILY, W.LOG):
            self.rtt_ms[TYPE_KIND[frame.type]].append((time.monotonic() - self.sent_at.pop(rid)) * 1e3)
        if frame.type != W.ERROR:
            self.pending.pop(rid, None)
        if frame.type == W.HELLO:
            return self._hello(frame)
        if frame.type == W.PROFILE:
            return self._profile(frame, t_recv)
        if frame.type == W.DAILY:
            return self._daily(frame, t_recv)
        if frame.type == W.LOG:
            return self._log(frame, t_recv)
        if frame.type == W.PUSH:
            return self._push(frame, t_recv)
        if frame.type == W.ERROR:
            logger.warning("field error: %s", frame.header)
            return []
        raise HesError(f"unexpected frame type {frame.name}")

    def _hello(self, f: W.Frame) -> list[HesOut]:
        h = f.header
        groups = {g: list(ids) for g, ids in h["groups"].items()}
        if groups != {g: list(ids) for g, ids in self.roster.groups.items()}:
            raise HesError("the field process serves different meters than the roster")
        self.t0 = pd.Timestamp(h["t0"][:19])
        self.step_s = int(h["step_s"])
        self.n_blocks = int(h["n_blocks"])
        self.speed = float(h["speed"])
        return []

    def _need_t0(self) -> pd.Timestamp:
        if self.t0 is None:
            raise HesError("no HELLO received yet")
        return self.t0

    def _profile(self, f: W.Frame, t_recv: datetime) -> list[HesOut]:
        h = f.header
        t0 = self._need_t0()
        ids, n, group = h["meters"], int(h["n_blocks"]), h["group"]
        if n == 0:
            self.counters["empty_profile_reads"] += 1
            return []
        wh, v = W.unpack_profile(f.blob, len(ids), n)
        meters, unreachable = [], []
        for i, m in enumerate(ids):
            miss = wh[i] == W.U16_MISSING
            vm = v[i] == W.U16_MISSING
            meters.append(AmiMeterBlocks(
                meter_id=m,
                energy_wh=[None if x else int(y) for x, y in zip(miss, wh[i])],
                voltage_v=[None if x else int(y) / self._v_div for x, y in zip(vm, v[i])]))
            if miss.all():
                unreachable.append(m)
        first_end = t0 + pd.Timedelta(seconds=self.step_s * (int(h["from_block"]) + 1))
        seq = self.read_seq[(group, "profile")]
        self.read_seq[(group, "profile")] += 1
        model = AmiProfileBatch(
            schema_version=AMI_SCHEMA_VERSION, feeder_id=self.feeder_id, group_id=group, run_id=self.run_id,
            read_seq=seq, t_first_end=_iso_ist(first_end), interval_min=self.step_s // 60, n_blocks=n,
            meters=meters, t_read_utc=t_recv, t_pub_utc=t_recv,
            quality=AmiQuality(flags=["PARTIAL_READ"] if unreachable else [], unreachable_meters=unreachable))
        return [HesOut(topics.ami(self.feeder_id, "profile", group), model)]

    def _daily(self, f: W.Frame, t_recv: datetime) -> list[HesOut]:
        h = f.header
        ids, group = h["meters"], h["group"]
        kwh = W.unpack_daily(f.blob, len(ids))
        seq = self.read_seq[(group, "daily")]
        self.read_seq[(group, "daily")] += 1
        unreachable = [m for m, x in zip(ids, kwh) if np.isnan(x)]
        model = AmiDailyBatch(
            schema_version=AMI_SCHEMA_VERSION, feeder_id=self.feeder_id, group_id=group, run_id=self.run_id,
            read_seq=seq, day=h["day"],
            meters=[AmiMeterDaily(meter_id=m, energy_kwh=None if np.isnan(x) else float(x)) for m, x in zip(ids, kwh)],
            t_read_utc=t_recv, t_pub_utc=t_recv,
            quality=AmiQuality(flags=["PARTIAL_READ"] if unreachable else [], unreachable_meters=unreachable))
        return [HesOut(topics.ami(self.feeder_id, "daily", group), model)]

    def _log(self, f: W.Frame, t_recv: datetime) -> list[HesOut]:
        group = f.header["group"]
        out = []
        for m, rows in f.header["entries"].items():
            entries = [AmiLogEntry(seq=s, event_id=e, t_event=t, voltage_v=None if v is None else v / self._v_div)
                       for s, e, t, v in rows]
            self.log_after[m] = max(self.log_after.get(m, 0), max(e.seq for e in entries))
            out.append(HesOut(topics.ami(self.feeder_id, "eventlog", m), AmiEventLog(
                schema_version=AMI_SCHEMA_VERSION, feeder_id=self.feeder_id, meter_id=m, group_id=group,
                run_id=self.run_id, entries=entries, t_read_utc=t_recv, t_pub_utc=t_recv)))
        return out

    def _push(self, f: W.Frame, t_recv: datetime) -> list[HesOut]:
        h = f.header
        m = h["meter"]
        group = self.roster.group_of(m)
        if group is None:
            self.counters["push_unknown_meter"] += 1
            group = "unknown"
        esw = W.esw_int(h["esw"])
        model = AmiEventPush(
            schema_version=AMI_SCHEMA_VERSION, feeder_id=self.feeder_id, meter_id=m, group_id=group,
            run_id=self.run_id, push_setup_obis=h["setup"], t_rtc=h["rtc"], esw=h["esw"],
            bits=self.amap.decode_esw(esw), event_ids=self.amap.esw_event_ids(esw), t_field_utc=h.get("t_wall_utc"),
            t_recv_hes_utc=t_recv, t_pub_utc=t_recv)
        return [HesOut(topics.ami(self.feeder_id, "event", m), model)]


# ====================================================================================================================
#  Live process
# ====================================================================================================================

class Hes:
    def __init__(self, cfg: HesConfig):
        self.cfg = cfg
        self.roster = AmiRoster.load(cfg.roster_file)
        self.amap = AmiMap.load(cfg.ami_map_file)
        self.core = HesCore(cfg.feeder_id, self.roster, self.amap)
        self.buffer = DropOldestBuffer(cfg.buffer_max_messages)
        self.published = 0
        self.stats_by_kind: dict[str, int] = defaultdict(int)
        self.mqtt_connected = asyncio.Event()
        self._stopping = asyncio.Event()
        self._writer: Optional[asyncio.StreamWriter] = None
        # read schedule state survives reconnects
        self.next_block = cfg.start_block
        self.next_day = 0
        self.next_log_block = cfg.log_read_blocks
        self._retry: list[tuple[str, str, tuple]] = []
        self.bytes_in = 0
        self.t_first_frame: Optional[float] = None

    # -- field side ---------------------------------------------------------------------------------------------------
    async def _send(self, data: bytes) -> None:
        if self._writer is not None:
            self._writer.write(data)

    def _sim_now(self, hello_sim: pd.Timestamp, wall_rx: float, start_in_s: float = 0.0) -> pd.Timestamp:
        """Simulated time now (not capped: the read margin is subtracted before the window end is applied)."""
        # the field clock may not have started yet (``start_in_s`` wall seconds after the HELLO): it stands at t0 until then
        running = max(0.0, (time.monotonic() - wall_rx) - start_in_s)
        return hello_sim + pd.Timedelta(seconds=running * self.core.speed)

    async def _scheduler(self, hello_sim: pd.Timestamp, wall_rx: float, start_in_s: float = 0.0) -> None:
        c, core = self.cfg, self.core
        groups = list(self.roster.groups)
        while True:
            # a small margin so a block is requested only once the field process has certainly completed it
            now = self._sim_now(hello_sim, wall_rx, start_in_s) - pd.Timedelta(seconds=c.read_margin_s * core.speed)
            done = min(core.n_blocks, max(0, int((now - core.t0).total_seconds() // core.step_s)))
            retry, self._retry = self._retry, []
            for item in retry:
                await self._send(core.reissue(item))
            while done - self.next_block >= c.profile_read_blocks:
                for g in groups:
                    await self._send(core.request_profile(g, self.next_block, c.profile_read_blocks))
                self.next_block += c.profile_read_blocks
            if c.daily_read:
                while done // 96 > self.next_day:
                    day = (core.t0 + pd.Timedelta(days=self.next_day)).strftime("%Y-%m-%d")
                    for g in groups:
                        await self._send(core.request_daily(g, day))
                    self.next_day += 1
            if c.log_read_blocks:
                while done >= self.next_log_block:
                    for g in groups:
                        await self._send(core.request_log(g))
                    self.next_log_block += c.log_read_blocks
            if self._writer is not None:
                await self._writer.drain()
            await asyncio.sleep(c.tick_s)

    async def _field_session(self) -> None:
        f = self.cfg.field
        reader, writer = await asyncio.wait_for(asyncio.open_connection(f.host, f.port), f.connect_timeout_s)
        self._writer = writer
        sched: Optional[asyncio.Task] = None
        try:
            while True:
                frame = await W.read_frame(reader)
                if frame is None:
                    raise ConnectionError("field process closed the connection")
                t_recv = utc_now()
                if self.t_first_frame is None:
                    self.t_first_frame = time.monotonic()
                outs = self.core.handle(frame, t_recv)
                if frame.type == W.HELLO:
                    logger.info("connected to the field process: %d meters in %d groups, speed %.0fx",
                                len(self.roster), len(self.roster.groups), self.core.speed)
                    sched = asyncio.create_task(self._scheduler(pd.Timestamp(frame.header["sim_now"][:19]),
                                                                time.monotonic(), float(frame.header.get("start_in_s", 0.0))),
                                                name="hes-schedule")
                elif frame.type == W.PROFILE:
                    h = frame.header
                    if int(h["n_blocks"]) < int(h["requested"]):
                        self._retry.append(("profile", h["group"], (int(h["from_block"]) + int(h["n_blocks"]),
                                                                   int(h["requested"]) - int(h["n_blocks"]))))
                elif frame.type == W.ERROR:
                    item = self.core.pending.pop(frame.header.get("req_id"), None)
                    if item is not None:
                        self._retry.append(item)
                for o in outs:
                    self.buffer.put(AmiOutMessage(o.topic, o.model, o.qos))
                    self.stats_by_kind[o.topic.rsplit("/", 1)[-1] if "/ami/" in o.topic else o.topic] += 1
        finally:
            if sched is not None:
                sched.cancel()
                await asyncio.gather(sched, return_exceptions=True)
            self._writer = None
            writer.close()

    async def _field_loop(self) -> None:
        b = self.cfg.backoff
        backoff = Backoff(b.initial_s, b.max_s, b.jitter)
        while not self._stopping.is_set():
            try:
                await self._field_session()
            except (OSError, ConnectionError, asyncio.TimeoutError, asyncio.IncompleteReadError) as exc:
                delay = backoff.next_delay()
                logger.warning("field process unavailable (%s); retry in %.1fs", exc, delay)
                try:
                    await asyncio.wait_for(self._stopping.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass

    # -- MQTT side --------------------------------------------------------------------------------------------------
    def _make_mqtt_client(self):
        import aiomqtt
        m = self.cfg.mqtt
        return aiomqtt.Client(hostname=m.host, port=m.port, keepalive=m.keepalive_s,
                              identifier=f"{m.client_id_prefix}-{self.core.run_id.hex[:8]}",
                              clean_session=True, timeout=10)

    async def _mqtt_loop(self) -> None:
        import aiomqtt
        b = self.cfg.backoff
        backoff = Backoff(b.initial_s, b.max_s, b.jitter)
        while not self._stopping.is_set():
            try:
                async with self._make_mqtt_client() as client:
                    backoff.reset()
                    self.mqtt_connected.set()
                    logger.info("MQTT connected to %s:%d", self.cfg.mqtt.host, self.cfg.mqtt.port)
                    while True:
                        msg = await self.buffer.get()
                        try:
                            await client.publish(msg.topic, msg.wire(), qos=msg.qos, retain=msg.retain)
                        except BaseException:
                            self.buffer.put_front(msg)
                            raise
                        self.published += 1
            except aiomqtt.MqttError as exc:
                self.mqtt_connected.clear()
                delay = backoff.next_delay()
                logger.warning("MQTT unavailable (%s); retry in %.1fs, buffered=%d", exc, delay, len(self.buffer))
                try:
                    await asyncio.wait_for(self._stopping.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass

    async def run(self) -> None:
        logger.info("HES run_id=%s meters=%d field=%s:%d mqtt=%s:%d", self.core.run_id, len(self.roster),
                    self.cfg.field.host, self.cfg.field.port, self.cfg.mqtt.host, self.cfg.mqtt.port)
        tasks = [asyncio.create_task(self._mqtt_loop(), name="mqtt"),
                 asyncio.create_task(self._field_loop(), name="field")]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
            for t in done:
                t.result()
        except asyncio.CancelledError:
            self._stopping.set()
            try:
                async with asyncio.timeout(3.0):
                    while len(self.buffer):
                        await asyncio.sleep(0.02)
            except TimeoutError:
                pass
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

    def stats(self) -> dict:
        rtt = {k: {"n": len(v), "p50_ms": round(float(np.percentile(v, 50)), 2),
                   "p95_ms": round(float(np.percentile(v, 95)), 2), "max_ms": round(max(v), 2)}
               for k, v in self.core.rtt_ms.items() if v}
        return {"run_id": str(self.core.run_id), "read_round_trip": rtt, "published": self.published, "buffered": len(self.buffer),
                "buffer_dropped": self.buffer.dropped, "by_kind": dict(self.stats_by_kind),
                "frames": dict(self.core.counters), "next_block": self.next_block, "next_day": self.next_day}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.ingestion.hes", description="AMI head-end system")
    ap.add_argument("--config", default="config/hes.yaml")
    ap.add_argument("--field-port", type=int)
    ap.add_argument("--mqtt-port", type=int)
    ap.add_argument("--profile-read-blocks", type=int)
    ap.add_argument("--log-level", default="INFO")
    ap.add_argument("--stats-file", help="write the final statistics (JSON) here on exit")
    args = ap.parse_args(argv)
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_hes_config(args.config, field__port=args.field_port, mqtt__port=args.mqtt_port,
                          profile_read_blocks=args.profile_read_blocks)
    hes = Hes(cfg)

    async def _main() -> None:
        install_term_handler()
        await hes.run()

    try:
        run_async(_main())
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    logger.info("stopped: %s", hes.stats())
    if args.stats_file:
        import json
        with open(args.stats_file, "w", encoding="utf-8") as fh:
            json.dump(hes.stats(), fh, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
