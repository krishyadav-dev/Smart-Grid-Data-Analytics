"""Listener core: validation → enrichment → hand-off.  Transport-agnostic, so
tests can drive it without a broker; ``mqtt_client`` feeds it from MQTT."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .. import topics
from ..config import ListenerSettings, MetersFile
from ..schema import (
    DlqMessage,
    GatewayStatus,
    MeterStatus,
    RejectReason,
    dumps_compact,
    utc_now,
)
from ..ami_map import AmiMap, AmiRoster
from .ami_validation import AcceptedAmi, AmiValidator
from .hub import TelemetryHub
from .stats import LatencyStats, RateTracker
from .validation import Accepted, AcceptedEvent, Rejected, Validator


@dataclass
class Outbound:
    topic: str
    payload: bytes
    qos: int
    retain: bool = False


def _ms(a: datetime, b: datetime) -> float:
    return round((b - a).total_seconds() * 1000.0, 3)


class ListenerService:
    def __init__(self, settings: ListenerSettings, meters: MetersFile):
        self.s = settings
        self.meters = meters.by_id()
        self.validator = Validator(settings, self.meters)
        self.hub = TelemetryHub(settings.hub_queue_size)
        self.history: dict[str, deque[dict]] = {
            m: deque(maxlen=settings.history_len) for m in self.meters}
        self.latency = LatencyStats(settings.latency_sample_size)
        self.rates = RateTracker(settings.rate_window_s)
        self.ingest_seq = 0
        self.received = 0
        self.dlq_count = 0
        self.gateway_status: Optional[dict] = None
        self.meter_status: dict[str, dict] = {}
        self.broker_connected = False
        self.last_message_utc: Optional[datetime] = None
        self.status_errors = 0
        self.events: deque[dict] = deque(maxlen=settings.history_len)
        # Consumer-meter (AMI) path, schema 2.1: only when a roster is configured (SG_AMI_ROSTER_FILE).
        self.ami_validator: Optional[AmiValidator] = None
        self.ami_latency = LatencyStats(settings.latency_sample_size)
        self.ami_received = 0
        self.ami_dlq = 0
        self.ami_events: deque[dict] = deque(maxlen=settings.history_len)
        self.ami_event_ids: dict[int, int] = {}
        if settings.ami_roster_file:
            self.ami_validator = AmiValidator(settings, AmiRoster.load(settings.ami_roster_file),
                                              AmiMap.load(settings.ami_map_file))

    @property
    def ami_enabled(self) -> bool:
        return self.ami_validator is not None

    # ------------------------------------------------------------------ #
    def handle(self, topic: str, payload: bytes,
               t_recv: Optional[datetime] = None) -> list[Outbound]:
        """Process one incoming MQTT message; return messages to publish."""
        t_recv = t_recv or utc_now()
        pt = topics.parse(topic)
        if pt is not None and pt.kind in ("gateway_status", "status"):
            self._handle_status(pt, payload)
            return []
        if pt is not None and pt.kind.startswith("ami_"):
            return self._handle_ami(pt, topic, payload, t_recv)
        self.received += 1
        self.last_message_utc = t_recv
        if pt is not None and pt.kind == "event":
            result = self.validator.process_event(topic, payload)
        else:
            result = self.validator.process(topic, payload, t_recv)
        if isinstance(result, AcceptedEvent):
            return [self._accept_event(result, t_recv)]
        if isinstance(result, Rejected):
            self.dlq_count += 1
            dlq = DlqMessage(
                reason=result.reason, detail=result.detail[:500], topic=topic,
                t_recv_utc=t_recv,
                payload_head=payload[:2048].decode("utf-8", errors="replace"),
            )
            return [Outbound(topics.dlq(self.s.feeder_id),
                             dlq.model_dump_json().encode(), topics.QOS_DLQ)]
        return [self._accept(result, t_recv)]

    def _accept(self, acc: Accepted, t_recv: datetime) -> Outbound:
        m = acc.model
        latency = {
            "poll_to_pub": _ms(m.t_poll_utc, m.t_pub_utc),
            "pub_to_recv": _ms(m.t_pub_utc, t_recv),
            "total": _ms(m.t_poll_utc, t_recv),
        }
        self.ingest_seq += 1
        doc = acc.doc
        doc["ingest"] = {
            "t_recv_utc": t_recv.isoformat().replace("+00:00", "Z"),
            "ingest_seq": self.ingest_seq,
            "latency_ms": latency,
        }
        self.latency.add(latency)
        self.rates.add(m.meter_id)
        self.history[m.meter_id].append(doc)
        self.hub.publish(doc)
        return Outbound(topics.validated(self.s.feeder_id, m.meter_id),
                        dumps_compact(doc), topics.QOS_VALIDATED)

    def _accept_event(self, acc: AcceptedEvent, t_recv: datetime) -> Outbound:
        """Fault burst: enrich, hand to the hub, republish (values untouched)."""
        m = acc.model
        self.ingest_seq += 1
        doc = acc.doc
        doc["ingest"] = {
            "t_recv_utc": t_recv.isoformat().replace("+00:00", "Z"),
            "ingest_seq": self.ingest_seq,
            "latency_ms": {"poll_to_pub": _ms(m.t_poll_utc, m.t_pub_utc),
                           "pub_to_recv": _ms(m.t_pub_utc, t_recv),
                           "total": _ms(m.t_poll_utc, t_recv)},
        }
        self.events.append({"meter_id": m.meter_id, "event_id": m.event_id,
                            "n_samples": m.n_samples, "t_start": doc["t_start"]})
        self.hub.publish({"kind": "event", **doc})
        return Outbound(topics.validated_event(self.s.feeder_id, m.meter_id),
                        dumps_compact(doc), topics.QOS_VALIDATED)

    # -- consumer meters (schema 2.1) ---------------------------------------------------------------- #
    def _handle_ami(self, pt: topics.ParsedTopic, topic: str, payload: bytes, t_recv: datetime) -> list[Outbound]:
        self.ami_received += 1
        self.last_message_utc = t_recv
        kind = pt.kind[len("ami_"):]
        if self.ami_validator is None:
            result: object = Rejected(RejectReason.UNKNOWN_METER, "AMI path not configured (SG_AMI_ROSTER_FILE)")
        else:
            result = self.ami_validator.process(kind, topic, payload)
        if isinstance(result, Rejected):
            self.ami_dlq += 1
            dlq = DlqMessage(reason=result.reason, detail=result.detail[:500], topic=topic, t_recv_utc=t_recv,
                             payload_head=payload[:2048].decode("utf-8", errors="replace"))
            return [Outbound(topics.dlq(self.s.feeder_id), dlq.model_dump_json().encode(), topics.QOS_DLQ)]
        assert isinstance(result, AcceptedAmi)
        m, doc = result.model, result.doc
        t_in = m.t_recv_hes_utc if kind == "event" else m.t_read_utc
        latency = {"poll_to_pub": _ms(t_in, m.t_pub_utc), "pub_to_recv": _ms(m.t_pub_utc, t_recv),
                   "total": _ms(t_in, t_recv)}
        self.ingest_seq += 1
        doc["ingest"] = {"t_recv_utc": t_recv.isoformat().replace("+00:00", "Z"), "ingest_seq": self.ingest_seq,
                         "latency_ms": latency}
        self.ami_latency.add(latency)
        if kind == "event":
            for e in m.event_ids:
                self.ami_event_ids[e] = self.ami_event_ids.get(e, 0) + 1
            self.ami_events.append({"meter_id": m.meter_id, "group_id": m.group_id, "t_rtc": doc["t_rtc"],
                                    "event_ids": m.event_ids})
        elif kind == "eventlog":
            for en in m.entries:
                self.ami_event_ids[en.event_id] = self.ami_event_ids.get(en.event_id, 0) + 1
        self.hub.publish({"kind": f"ami_{kind}", **doc})
        return [Outbound(topics.validated_ami(self.s.feeder_id, kind, pt.meter_id), dumps_compact(doc),
                         topics.QOS_VALIDATED)]

    def _ami_stats(self) -> dict:
        v = self.ami_validator
        if v is None:
            return {}
        return {"received": self.ami_received, "accepted": dict(v.accepted), "rejected": dict(v.rejected),
                "dlq_published": self.ami_dlq, "flags": dict(v.flags),
                "profile_blocks": v.profile_blocks, "profile_meter_blocks": v.profile_meters_blocks,
                "log_and_push_event_ids": {str(k): n for k, n in sorted(self.ami_event_ids.items())},
                "latency_ms": self.ami_latency.summary()}

    def _handle_status(self, pt: topics.ParsedTopic, payload: bytes) -> None:
        try:
            if pt.kind == "gateway_status":
                self.gateway_status = GatewayStatus.model_validate_json(payload).model_dump(mode="json")
            elif pt.meter_id in self.meters:
                self.meter_status[pt.meter_id] = MeterStatus.model_validate_json(
                    payload).model_dump(mode="json")
        except Exception:  # noqa: BLE001 — status is advisory; never crash ingestion
            self.status_errors += 1

    # ------------------------------------------------------------------ #
    def stats(self) -> dict:
        v = self.validator
        return {
            "received": self.received,
            "accepted": v.step_counts["accepted"],
            "rejected": sum(v.reject_counts.values()),
            "dlq_published": self.dlq_count,
            "steps": dict(v.step_counts),
            "rejects": dict(v.reject_counts),
            "flags": dict(v.flag_counts),
            "per_meter": {
                m: {"accepted_total": self.rates.totals.get(m, 0),
                    "rate_per_s": rate}
                for m, rate in {**{k: 0.0 for k in self.meters}, **self.rates.rates()}.items()
            },
            "latency_ms": self.latency.summary(),
            "latency_budget_ms": self.s.LATENCY_BUDGET_MS,
            "hub": self.hub.stats(),
            "status_parse_errors": self.status_errors,
            "events": {"accepted": v.events_accepted, "samples": v.event_samples},
            "ami": self._ami_stats(),
        }
