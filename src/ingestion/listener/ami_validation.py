"""Validation of the consumer-meter (AMI) messages of schema 2.1.

Same discipline as ``validation.py`` for the 14 physical meters, in a separate class so that path stays
untouched: parse -> schema version -> model -> topic match -> known meter or group -> content checks ->
duplicate.  Rejects go to the DLQ with a :class:`RejectReason`; impossible values are **flagged and kept**,
never clipped or corrected (``quality.flags`` / ``suspect_meters``).  The input document is republished
unchanged except for the added ``ingest`` block and the merged quality flags.

Checks by message kind:

``profile``   known DT group; every meter belongs to the group, no meter twice; every list has ``n_blocks``
              entries; ``interval_min`` is the map's; duplicate = ``(group, t_first_end)`` already accepted;
              flag SUSPECT_RANGE on a negative energy or a voltage outside (0, 1000] V.
``daily``     known group, meters in the group; duplicate = ``(group, day)``; SUSPECT_RANGE on a negative energy.
``event``     known meter, group as in the roster; ``bits`` and ``event_ids`` equal the decoding of ``esw``;
              duplicate = ``(meter, t_rtc, esw)``.
``eventlog``  known meter; ``seq`` strictly increasing and above the meter's accepted high-water mark.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

from pydantic import ValidationError

from .. import topics
from ..ami_map import AmiMap, AmiRoster
from ..config import ListenerSettings
from ..schema import (
    SUPPORTED_SCHEMA_VERSIONS,
    AmiDailyBatch,
    AmiEventLog,
    AmiEventPush,
    AmiFlag,
    AmiProfileBatch,
    RejectReason,
)
from .validation import Rejected

MODELS = {"profile": AmiProfileBatch, "daily": AmiDailyBatch, "event": AmiEventPush, "eventlog": AmiEventLog}
V_MAX = 1000.0


@dataclass
class AcceptedAmi:
    kind: str
    doc: dict
    model: object


class AmiValidator:
    def __init__(self, settings: ListenerSettings, roster: AmiRoster, amap: Optional[AmiMap] = None):
        self.s = settings
        self.roster = roster
        self.amap = amap or AmiMap.load()
        self._members = {g: set(ids) for g, ids in roster.groups.items()}
        self.accepted: dict[str, int] = {k: 0 for k in MODELS}
        self.rejected: dict[str, int] = {r.value: 0 for r in RejectReason}
        self.flags: dict[str, int] = {f.value: 0 for f in AmiFlag}
        self.profile_blocks = 0
        self.profile_meters_blocks = 0
        self._seen: dict[str, "OrderedDict[tuple, None]"] = {k: OrderedDict() for k in MODELS}
        self._log_high: dict[str, int] = {}

    def _reject(self, reason: RejectReason, detail: str) -> Rejected:
        self.rejected[reason.value] += 1
        return Rejected(reason, detail)

    def _remember(self, kind: str, key: tuple) -> None:
        od = self._seen[kind]
        od[key] = None
        while len(od) > self.s.dedup_window * 16:
            od.popitem(last=False)

    # ------------------------------------------------------------------ #
    def process(self, kind: str, topic: str, payload: bytes) -> "AcceptedAmi | Rejected":
        try:
            doc = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return self._reject(RejectReason.MALFORMED_JSON, str(exc)[:200])
        if not isinstance(doc, dict) or not isinstance(doc.get("schema_version"), str):
            return self._reject(RejectReason.SCHEMA_INVALID, "schema_version missing")
        if doc["schema_version"] not in SUPPORTED_SCHEMA_VERSIONS:
            return self._reject(RejectReason.UNSUPPORTED_SCHEMA_VERSION, doc["schema_version"][:50])
        try:
            msg = MODELS[kind].model_validate(doc)
        except ValidationError as exc:
            errs = exc.errors(include_url=False)[:3]
            return self._reject(RejectReason.SCHEMA_INVALID,
                                "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in errs))
        name = msg.group_id if kind in ("profile", "daily") else msg.meter_id
        pt = topics.parse(topic)
        if pt is not None and (pt.kind != f"ami_{kind}" or pt.meter_id != name or pt.feeder_id != msg.feeder_id):
            return self._reject(RejectReason.SCHEMA_INVALID, f"topic {topic} does not match payload {msg.feeder_id}/{name}")
        if msg.feeder_id != self.s.feeder_id:
            return self._reject(RejectReason.UNKNOWN_METER, f"{msg.feeder_id}/{name}")
        res = getattr(self, f"_{kind}")(msg, doc)
        if isinstance(res, Rejected):
            return res
        self.accepted[kind] += 1
        return AcceptedAmi(kind, doc, msg)

    # ------------------------------------------------------------------ #
    def _flag(self, doc: dict, flags: list[str], suspect: list[str]) -> None:
        q = doc.setdefault("quality", {"flags": [], "unreachable_meters": [], "suspect_meters": []})
        merged = list(q.get("flags", []))
        for f in flags:
            if f not in merged:
                merged.append(f)
        q["flags"] = merged
        q["suspect_meters"] = sorted(set(q.get("suspect_meters", [])) | set(suspect))
        for f in flags:
            self.flags[f] += 1

    def _group_meters(self, msg, ids: list[str]) -> Optional[Rejected]:
        members = self._members.get(msg.group_id)
        if members is None:
            return self._reject(RejectReason.UNKNOWN_METER, f"unknown group {msg.group_id}")
        if len(set(ids)) != len(ids):
            return self._reject(RejectReason.SCHEMA_INVALID, f"{msg.group_id}: a meter appears twice")
        stray = [m for m in ids if m not in members]
        if stray:
            return self._reject(RejectReason.UNKNOWN_METER, f"{msg.group_id}: meters not in the group: {stray[:3]}")
        return None

    def _profile(self, msg: AmiProfileBatch, doc: dict) -> Optional[Rejected]:
        bad = self._group_meters(msg, [m.meter_id for m in msg.meters])
        if bad:
            return bad
        if msg.interval_min != self.amap.interval_minutes:
            return self._reject(RejectReason.SCHEMA_INVALID, f"interval_min {msg.interval_min}")
        lens = {len(m.energy_wh) for m in msg.meters} | {len(m.voltage_v) for m in msg.meters}
        if lens != {msg.n_blocks}:
            return self._reject(RejectReason.SCHEMA_INVALID,
                                f"{msg.group_id}: list lengths {sorted(lens)} != n_blocks {msg.n_blocks}")
        key = (msg.group_id, msg.t_first_end)
        if key in self._seen["profile"]:
            return self._reject(RejectReason.DUPLICATE, f"{msg.group_id} blocks from {msg.t_first_end.isoformat()}")
        self._remember("profile", key)
        suspect = [m.meter_id for m in msg.meters
                   if any(e is not None and e < 0 for e in m.energy_wh)
                   or any(v is not None and not 0 < v <= V_MAX for v in m.voltage_v)]
        if suspect:
            self._flag(doc, [AmiFlag.SUSPECT_RANGE.value], suspect)
        self.profile_blocks += msg.n_blocks
        self.profile_meters_blocks += msg.n_blocks * len(msg.meters)
        return None

    def _daily(self, msg: AmiDailyBatch, doc: dict) -> Optional[Rejected]:
        bad = self._group_meters(msg, [m.meter_id for m in msg.meters])
        if bad:
            return bad
        key = (msg.group_id, msg.day)
        if key in self._seen["daily"]:
            return self._reject(RejectReason.DUPLICATE, f"{msg.group_id} day {msg.day}")
        self._remember("daily", key)
        suspect = [m.meter_id for m in msg.meters if m.energy_kwh is not None and m.energy_kwh < 0]
        if suspect:
            self._flag(doc, [AmiFlag.SUSPECT_RANGE.value], suspect)
        return None

    def _event(self, msg: AmiEventPush, doc: dict) -> Optional[Rejected]:
        grp = self.roster.group_of(msg.meter_id)
        if grp is None or grp != msg.group_id:
            return self._reject(RejectReason.UNKNOWN_METER, f"{msg.meter_id} (group {msg.group_id})")
        esw = int(msg.esw, 16)
        if msg.bits != self.amap.decode_esw(esw) or msg.event_ids != self.amap.esw_event_ids(esw):
            return self._reject(RejectReason.SCHEMA_INVALID, f"{msg.meter_id}: bits/event_ids do not decode esw")
        key = (msg.meter_id, msg.t_rtc, msg.esw)
        if key in self._seen["event"]:
            return self._reject(RejectReason.DUPLICATE, f"{msg.meter_id} {msg.t_rtc.isoformat()} {msg.esw[-8:]}")
        self._remember("event", key)
        return None

    def _eventlog(self, msg: AmiEventLog, doc: dict) -> Optional[Rejected]:
        grp = self.roster.group_of(msg.meter_id)
        if grp is None or grp != msg.group_id:
            return self._reject(RejectReason.UNKNOWN_METER, f"{msg.meter_id} (group {msg.group_id})")
        seqs = [e.seq for e in msg.entries]
        if any(b <= a for a, b in zip(seqs, seqs[1:])):
            return self._reject(RejectReason.SCHEMA_INVALID, f"{msg.meter_id}: log seq not increasing")
        if seqs[0] <= self._log_high.get(msg.meter_id, 0):
            return self._reject(RejectReason.DUPLICATE, f"{msg.meter_id} log seq {seqs[0]}")
        self._log_high[msg.meter_id] = seqs[-1]
        return None
