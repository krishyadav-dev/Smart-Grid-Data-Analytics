"""Layers 1 and 2 without the broker: validated telemetry and fault bursts for
the Layer 3 batch mode (Stage 1 run sheet rule 5).

The same code paths as the live system, composed in one process:

- Layer 1 meter state (:class:`meter_server.MeterState`: register encoding,
  energy accumulator, event record + counter) writes into in-memory input
  registers instead of a Modbus server;
- the Layer 2 gateway's :class:`gateway.MeterPoller` reads them through an
  in-memory :class:`RegisterReader` (torn-read brackets, event re-read check,
  GAP logic, quantised decoding) and builds the ``Telemetry`` / ``EventBurst``
  models;
- the Layer 2 listener's :class:`ListenerService` validates each wire message
  and returns the document it republishes on ``validated/{meter}`` or
  ``validated_event/{meter}``.

So a batch document differs from a live one only in the wall-clock fields
(``run_id``, ``t_poll_utc``, ``t_pub_utc``, ``ingest``).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from typing import Iterable, Optional

import numpy as np
import pandas as pd

from src.data_source import meter_server as ms
from src.ingestion import topics
from src.ingestion.config import ListenerSettings, MeterConfig, MetersFile, load_meters
from src.ingestion.gateway import MeterPoller
from src.ingestion.listener.service import ListenerService
from src.ingestion.register_map import RegisterMap

FEEDER_ID = "ieee13_11kv"
FRAME_VALUES = ("voltage_v", "voltage_angle_deg", "load_current_a", "active_power_kw", "reactive_power_kvar")


class _Registers:
    """Input registers of every unit (the meter server's IR tables)."""

    def __init__(self, units: Iterable[int]):
        self.ir = {u: [0] * ms.IR_SIZE for u in units}

    async def async_setValues(self, unit: int, fc: int, address: int, values: list[int]) -> None:  # noqa: N802
        assert fc == 4
        self.ir[unit][address:address + len(values)] = list(values)


class MemoryReader:
    """:class:`gateway.RegisterReader` over :class:`_Registers`."""

    def __init__(self, regs: _Registers):
        self.regs = regs

    @property
    def connected(self) -> bool:
        return True

    async def connect(self) -> None:
        return None

    async def read(self, unit_id: int, function_code: int, address: int, count: int) -> list[int]:
        return list(self.regs.ir[unit_id][address:address + count])

    def close(self) -> None:
        return None


@dataclass
class _Meter:
    cfg: MeterConfig
    state: ms.MeterState
    poller: MeterPoller


class OfflinePipeline:
    """Meter registers -> gateway poller -> listener, for the given meters."""

    def __init__(self, meters: Iterable[MeterConfig], run_name: str = "layer3-batch"):
        meters = list(meters)
        self.regs = _Registers(m.unit_id for m in meters)
        regmap = RegisterMap.load()
        run_id = uuid.uuid5(uuid.NAMESPACE_URL, run_name)
        reader = MemoryReader(self.regs)
        self.meters = {m.meter_id: _Meter(m, ms.MeterState(m.unit_id, m.load_id),
                                          MeterPoller(meter=m, feeder_id=FEEDER_ID, run_id=run_id,
                                                      regmap=regmap, reader=reader))
                       for m in meters}
        self.by_load = {m.cfg.load_id: m for m in self.meters.values()}
        allm = load_meters()
        self.listener = ListenerService(ListenerSettings(mqtt_enabled=False, _env_file=None), allm)

    def _validate(self, topic: str, model) -> Optional[dict]:
        out = self.listener.handle(topic, model.to_wire())
        assert len(out) == 1
        if out[0].topic.endswith("/dlq"):
            raise RuntimeError(f"listener rejected {topic}: {out[0].payload[:300]!r}")
        return json.loads(out[0].payload)

    async def _poll(self, m: _Meter) -> list[dict]:
        o = await m.poller.poll_once()
        docs = []
        if o.event is not None:                         # the gateway publishes the event first
            docs.append(self._validate(topics.event(FEEDER_ID, m.cfg.meter_id), o.event))
        if o.published is not None:
            docs.append(self._validate(topics.telemetry(FEEDER_ID, m.cfg.meter_id), o.published))
        return docs

    async def step(self, ts, readings: dict[str, dict], events: list) -> list[dict]:
        """One 15-min step: write every meter's reading, poll it; then write the
        step's event records (``[(load_id, EventRecord)]``) and poll those meters."""
        docs = []
        for lid, ph in readings.items():
            m = self.by_load[lid]
            await m.state.update_registers(self.regs, ph, frequency_hz=50.0, interval_hours=0.25, t_sim=ts)
            docs += await self._poll(m)
        for lid, rec in events:
            m = self.by_load.get(lid)
            if m is None:
                continue
            await m.state.write_event(self.regs, rec)
            docs += await self._poll(m)
        return docs


def frame_readings_fast(frame: pd.DataFrame, load_ids: list[str]):
    """{timestamp: {load_id: {phase: PhaseReading}}} for the given meters (same
    values as :func:`meter_server.frame_readings`)."""
    f = frame[frame.load_id.isin(load_ids)]
    out: dict = {}
    cols = [f[c].to_numpy(float) for c in FRAME_VALUES]
    for k, (ts, lid, ph) in enumerate(zip(f.timestamp.to_numpy(), f.load_id.to_numpy(), f.phase.to_numpy())):
        out.setdefault(pd.Timestamp(ts), {}).setdefault(lid, {})[ph] = ms.PhaseReading(
            voltage_v=cols[0][k], angle_deg=cols[1][k], current_a=cols[2][k], p_kw=cols[3][k], q_kvar=cols[4][k])
    return out


def run_stream(frame: Optional[pd.DataFrame], events: Optional[dict], meters: Iterable[MeterConfig],
               run_name: str = "layer3-batch", on_telemetry=None) -> tuple[list[dict], list[dict]]:
    """(validated telemetry docs, validated burst docs) for a frame and an event
    file (:func:`meter_server.load_event_file`).  ``frame=None`` serves the
    bursts only (each record written and read on its own).  With
    ``on_telemetry`` each telemetry document goes to that callback instead of
    the returned list (a year of documents does not fit in memory)."""
    meters = list(meters)
    pipe = OfflinePipeline(meters, run_name)
    events = events or {}
    tel, bur = [], []
    sink = on_telemetry or tel.append

    async def go():
        if frame is None:
            for trig in sorted(events):
                for d in await pipe.step(trig, {}, events[trig]):
                    bur.append(d)
            return
        readings = frame_readings_fast(frame, [m.load_id for m in meters])
        for ts in sorted(readings):
            for d in await pipe.step(ts, readings[ts], events.get(ts, [])):
                if "samples" in d:
                    bur.append(d)
                else:
                    sink(d)
    asyncio.run(go())
    return tel, bur


def flatten_doc(d: dict) -> dict:
    """One validated telemetry document as a flat row (the engine's 15-min view)."""
    m = d["measurements"]
    r = {"meter_id": d["meter_id"], "t_sim": d["t_sim"], "t_poll_utc": d["t_poll_utc"],
         "flags": ",".join(d["quality"]["flags"]), "gap_steps": d["quality"]["gap_steps"]}
    for key, sub in (("voltage_v", "abc"), ("voltage_ll_v", ("ab", "bc", "ca")), ("current_a", "abc")):
        for p in sub:
            r[f"{key}_{p}"] = m.get(key, {}).get(p, np.nan)
    return r


def flatten_telemetry(docs: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([flatten_doc(d) for d in docs])


# ======================================================================================================
#  Consumer meters (AMI path, schema 2.1)
# ======================================================================================================

class OfflineAmi:
    """Consumer-meter Layers 1-2 without the broker, in simulated time.

    The same code as the live path, composed in one process: Layer 1 :class:`ami_field.FieldResponder` (the
    meters: profiles, daily energies, event log, pushes) -> frames (:mod:`ami_wire`) -> Layer 2
    :class:`hes.HesCore` (scheduled bulk reads, push decoding) -> :class:`ListenerService` (validation).
    Reads happen when their blocks are complete (profile chunks, the day's energy and the event-log catch-up
    at the next midnight); a push is delivered at its simulated arrival time.  The wall-clock fields of the
    documents are set from simulated time (a read's time, a push's arrival, in UTC), so a batch document is
    **fully deterministic** and its ``ingest`` latencies are the head-end's processing (zero here).
    """

    def __init__(self, fleet, events, run_name: str = "ami-batch", profile_read_blocks: int = 4,
                 daily: bool = True, log_reads: bool = True, roster_path=None):
        from src.data_source.ami_field import FieldResponder
        from src.ingestion import ami_wire as W
        from src.ingestion.ami_map import DEFAULT_ROSTER, AmiMap, AmiRoster
        from src.ingestion.hes import HesCore

        self.fleet, self.events = fleet, events
        self.W = W
        self.amap = AmiMap.load()
        self.responder = FieldResponder(fleet, events, self.amap)
        roster_path = roster_path or DEFAULT_ROSTER
        self.core = HesCore(FEEDER_ID, AmiRoster.load(roster_path), self.amap, uuid.uuid5(uuid.NAMESPACE_URL, run_name))
        self.profile_read_blocks, self.daily, self.log_reads = profile_read_blocks, daily, log_reads
        self.listener = ListenerService(
            ListenerSettings(mqtt_enabled=False, ami_roster_file=str(roster_path), _env_file=None), load_meters())
        self.core.handle(W.decode_frame(self.responder.hello(0.0, fleet.t0)))

    @staticmethod
    def _utc(t):
        from datetime import timezone
        return (pd.Timestamp(t) - pd.Timedelta(hours=5, minutes=30)).tz_localize("UTC").to_pydatetime().astimezone(timezone.utc)

    def _deliver(self, outs, t_sim) -> list[dict]:
        docs = []
        t_utc = self._utc(t_sim)
        for o in outs:
            for attr in ("t_read_utc", "t_recv_hes_utc", "t_pub_utc"):
                if hasattr(o.model, attr):
                    setattr(o.model, attr, t_utc)
            res = self.listener.handle(o.topic, o.model.to_wire(), t_utc)
            assert len(res) == 1
            if res[0].topic.endswith("/dlq"):
                raise RuntimeError(f"listener rejected {o.topic}: {res[0].payload[:300]!r}")
            docs.append(json.loads(res[0].payload))
        return docs

    def _schedule(self):
        f, k = self.fleet, self.profile_read_blocks
        acts = []                                                   # (time, priority, kind, args)
        for lo in range(0, f.n_blocks, k):
            acts.append((f.t0 + pd.Timedelta(minutes=15 * min(lo + k, f.n_blocks)), 1, "profile", (lo, min(k, f.n_blocks - lo))))
        for d in range(f.n_days):
            t = f.t0 + pd.Timedelta(days=d + 1)
            if self.daily:
                acts.append((t, 2, "daily", d))
            if self.log_reads:
                acts.append((t, 3, "log", None))
        for p in self.events.pushes:
            if p.arrival <= f.t0 + pd.Timedelta(days=f.n_days):
                acts.append((p.arrival, 0, "push", p))
        acts.sort(key=lambda a: (a[0], a[1]))
        return acts

    def run(self, sink=None) -> list[dict]:
        """Process the whole window; returns the validated documents (or hands each to ``sink``)."""
        W, f, core = self.W, self.fleet, self.core
        out: list[dict] = []
        emit = sink or out.append
        for t, _, kind, arg in self._schedule():
            if kind == "push":
                frame = W.decode_frame(self.responder.push_frame(arg))
                outs = core.handle(frame, self._utc(t))
            else:
                reqs = []
                for g in f.groups:
                    if kind == "profile":
                        reqs.append(core.request_profile(g, *arg))
                    elif kind == "daily":
                        reqs.append(core.request_daily(g, (f.t0 + pd.Timedelta(days=arg)).strftime("%Y-%m-%d")))
                    else:
                        reqs.append(core.request_log(g))
                outs = []
                for r in reqs:
                    resp = W.decode_frame(self.responder.respond(W.decode_frame(r), t))
                    outs += core.handle(resp, self._utc(t))
            for d in self._deliver(outs, t):
                emit(d)
        return out


def ami_blocks_from_docs(docs: Iterable[dict], ids: list[str], t0, n_blocks: int, interval_min: int = 15):
    """Reassemble decoded consumer profiles: (wh (n, n_blocks) float, NaN = no data; voltage_v likewise) from
    validated ``AmiProfileBatch`` documents.  Block k is stamped ``t0 + (k + 1) * interval``."""
    row = {m: i for i, m in enumerate(ids)}
    wh = np.full((len(ids), n_blocks), np.nan)
    volt = np.full((len(ids), n_blocks), np.nan)
    t0 = pd.Timestamp(t0)
    for d in docs:
        if "t_first_end" not in d:
            continue
        k0 = int((pd.Timestamp(d["t_first_end"][:19]) - t0) / pd.Timedelta(minutes=interval_min)) - 1
        for m in d["meters"]:
            i = row[m["meter_id"]]
            n = len(m["energy_wh"])
            wh[i, k0:k0 + n] = [np.nan if x is None else x for x in m["energy_wh"]]
            volt[i, k0:k0 + n] = [np.nan if x is None else x for x in m["voltage_v"]]
    return wh, volt


def ami_daily_from_docs(docs: Iterable[dict], ids: list[str], t0, n_days: int) -> np.ndarray:
    """Decoded daily energies (n, n_days) float32, NaN = no data, from validated ``AmiDailyBatch`` documents."""
    row = {m: i for i, m in enumerate(ids)}
    out = np.full((len(ids), n_days), np.nan, np.float32)
    t0 = pd.Timestamp(t0)
    for d in docs:
        if "day" not in d or "meters" not in d or "t_first_end" in d:
            continue
        c = (pd.Timestamp(d["day"]) - t0).days
        for m in d["meters"]:
            if m["energy_kwh"] is not None:
                out[row[m["meter_id"]], c] = np.float32(m["energy_kwh"])
    return out


# --------------------------------------------------------------------------------------------------------------
# Phase 4a: the head-end's consumer data as the theft engine's store
# --------------------------------------------------------------------------------------------------------------

U16_NO_DATA = 0xFFFF


class AmiArchive:
    """Sink for :meth:`OfflineAmi.run` (Phase 4a): keeps what the head-end published for the theft engine.

    It stands in for the Layer 4 store (teammates' TimescaleDB): validated ``AmiProfileBatch`` documents fill a
    (meters x blocks) Wh table and ``AmiDailyBatch`` documents a (meters x days) kWh table; every other document
    (pushes, event logs) is counted and dropped.  Values are copied as published (integer Wh, float32 kWh), never
    altered.  A block or day delivered twice is an error; :meth:`check_complete` lists what never arrived.
    Meters are the roster's, in roster order; ``households`` maps them to the utility's consumer ids."""

    def __init__(self, roster, t0, n_days: int, interval_min: int = 15):
        self.meter_ids = list(roster.meter_ids)
        self.households = [roster.household[m] for m in self.meter_ids]
        self.row = {m: i for i, m in enumerate(self.meter_ids)}
        self.t0 = pd.Timestamp(t0)
        self.n_days = int(n_days)
        self.step = pd.Timedelta(minutes=interval_min)
        self.n_blocks = self.n_days * int(pd.Timedelta(days=1) / self.step)
        n = len(self.meter_ids)
        self.wh = np.full((n, self.n_blocks), U16_NO_DATA, np.uint16)
        self.wh_seen = np.zeros((n, self.n_blocks), np.uint8)
        self.daily = np.full((n, self.n_days), np.nan, np.float32)
        self.daily_seen = np.zeros((n, self.n_days), np.uint8)
        self.counts = {"profile": 0, "daily": 0, "other": 0}

    def __call__(self, doc: dict) -> None:
        if "t_first_end" in doc:
            self.counts["profile"] += 1
            k0 = int((pd.Timestamp(doc["t_first_end"][:19]) - self.t0) / self.step) - 1
            ms_ = doc["meters"]
            if not ms_:
                return
            rows = np.array([self.row[m["meter_id"]] for m in ms_])
            e = [m["energy_wh"] for m in ms_]
            n = len(e[0])
            if any(len(x) != n for x in e):
                raise ValueError("a profile document has meters with different block counts")
            if k0 < 0 or k0 + n > self.n_blocks:
                raise ValueError(f"profile block outside the archive window: {doc['t_first_end']}")
            none = np.array([[x is None for x in r] for r in e], bool).reshape(len(e), n)
            vals = np.array([[0 if x is None else x for x in r] for r in e], np.int64).reshape(len(e), n)
            if ((vals < 0) | (vals >= U16_NO_DATA)).any():
                raise ValueError("a published block does not fit the uint16 Wh store")
            ks = np.arange(k0, k0 + n)
            self.wh_seen[rows[:, None], ks[None, :]] += 1
            self.wh[rows[:, None], ks[None, :]] = np.where(none, U16_NO_DATA, vals).astype(np.uint16)
        elif "day" in doc and "meters" in doc:
            self.counts["daily"] += 1
            c = (pd.Timestamp(doc["day"]) - self.t0).days
            if not 0 <= c < self.n_days:
                raise ValueError(f"daily energy outside the archive window: {doc['day']}")
            for m in doc["meters"]:
                i = self.row[m["meter_id"]]
                self.daily_seen[i, c] += 1
                if m["energy_kwh"] is not None:
                    self.daily[i, c] = np.float32(m["energy_kwh"])
        else:
            self.counts["other"] += 1

    def check_complete(self) -> dict:
        """Blocks and days delivered exactly once (``complete``), with the counts of any that were not."""
        rec = {"blocks_missing": int((self.wh_seen == 0).sum()), "blocks_duplicated": int((self.wh_seen > 1).sum()),
               "days_missing": int((self.daily_seen == 0).sum()), "days_duplicated": int((self.daily_seen > 1).sum()),
               "documents": dict(self.counts)}
        rec["complete"] = not any(rec[k] for k in ("blocks_missing", "blocks_duplicated", "days_missing", "days_duplicated"))
        return rec

    def write_profile_month(self, path) -> None:
        """The archive's blocks in the AMI export's layout (rows = block start times, columns = household ids, Wh as
        uint16, null = no data; ``simulation.write_ami_export``), so the theft engine's readers are unchanged."""
        import pyarrow as pa
        import pyarrow.parquet as pq
        ts = pd.date_range(self.t0, periods=self.n_blocks, freq=self.step)
        missing = self.wh == U16_NO_DATA
        arrays = [pa.array(ts.values)] + [pa.array(np.where(missing[i], 0, self.wh[i]).astype(np.uint16), mask=missing[i])
                                          for i in range(len(self.meter_ids))]
        pq.write_table(pa.Table.from_arrays(arrays, names=["timestamp"] + self.households), path, compression="zstd")

    def daily_long(self) -> pd.DataFrame:
        """``household, date, metered_kwh`` (float32, NaN = no data): the engine-facing columns of
        ``household_daily.parquet``, household-major like the Layer 1 table."""
        days = pd.date_range(self.t0, periods=self.n_days, freq="D")
        return pd.DataFrame({"household": np.repeat(self.households, self.n_days),
                             "date": np.tile(days.values, len(self.households)),
                             "metered_kwh": self.daily.reshape(-1)})
