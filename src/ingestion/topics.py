"""MQTT topic names (MQTT 3.1.1, UTF-8, lowercase).  See brief §4.2.

Schema 2.0 moved the prefix to ``sg/v2`` and added the fault-burst topics
``.../{meter_id}/event`` (gateway) and ``.../validated_event/{meter_id}``
(listener).

Schema 2.1 (consumer-meter AMI path, additive) adds, all QoS 1:

- ``.../ami/{group}/profile`` and ``.../ami/{group}/daily`` (head-end: bulk-read block-load profiles and
  daily energy of one DT group), ``.../ami/{meter}/event`` (a pushed Event Status Word) and
  ``.../ami/{meter}/eventlog`` (event-log entries read from the meter);
- ``.../validated_ami_profile/{group}``, ``.../validated_ami_daily/{group}``,
  ``.../validated_ami_event/{meter}``, ``.../validated_ami_eventlog/{meter}`` (listener).

Phase 5 (owner decision D7, additive) adds the analytics alert topic ``sg/v2/{feeder}/analytics/alert`` (QoS 1,
published by the Layer 3 live runner, one JSON alert per message; ``src/analytics/alerts.py``).  The listener does
not handle it; the dashboard stub and the real Layer 4 subscribe to it, or read the JSONL file the runner also writes.
"""

from __future__ import annotations

from dataclasses import dataclass

PREFIX = "sg/v2"

QOS_TELEMETRY = 1
QOS_STATUS = 1
QOS_VALIDATED = 1
QOS_DLQ = 0


def meter_id_for(unit_id: int) -> str:
    return f"m{unit_id:02d}"


def telemetry(feeder_id: str, meter_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/{meter_id}/telemetry"


def gateway_status(feeder_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/gateway/status"


def meter_status(feeder_id: str, meter_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/{meter_id}/status"


def validated(feeder_id: str, meter_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/validated/{meter_id}"


def dlq(feeder_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/dlq"


def event(feeder_id: str, meter_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/{meter_id}/event"


def validated_event(feeder_id: str, meter_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/validated_event/{meter_id}"


def analytics_alert(feeder_id: str) -> str:
    """Layer 3 alerts (fault, LV outage, hot spot); published by the live runner, not by Layer 2."""
    return f"{PREFIX}/{feeder_id}/analytics/alert"


AMI_KINDS = ("profile", "daily", "event", "eventlog")


def ami(feeder_id: str, kind: str, name: str) -> str:
    """Raw AMI topic; ``name`` is a DT group for profile/daily and a meter id for event/eventlog."""
    if kind not in AMI_KINDS:
        raise ValueError(kind)
    return f"{PREFIX}/{feeder_id}/ami/{name}/{kind}"


def validated_ami(feeder_id: str, kind: str, name: str) -> str:
    if kind not in AMI_KINDS:
        raise ValueError(kind)
    return f"{PREFIX}/{feeder_id}/validated_ami_{kind}/{name}"


# Subscription filters
def telemetry_filter(feeder_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/+/telemetry"


def event_filter(feeder_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/+/event"


def ami_filter(feeder_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/ami/+/+"


def status_filter(feeder_id: str) -> str:
    # matches gateway/status and every {meter_id}/status
    return f"{PREFIX}/{feeder_id}/+/status"


def validated_filter(feeder_id: str) -> str:
    return f"{PREFIX}/{feeder_id}/validated/+"


@dataclass(frozen=True)
class ParsedTopic:
    feeder_id: str
    kind: str            # telemetry | event | status | gateway_status | validated | validated_event | dlq
    #                      | ami_profile | ami_daily | ami_event | ami_eventlog | validated_ami_<kind>
    meter_id: str | None   # for the AMI kinds: the DT group (profile, daily) or the meter id (event, eventlog)


def parse(topic: str) -> ParsedTopic | None:
    parts = topic.split("/")
    if len(parts) < 4 or "/".join(parts[:2]) != PREFIX:
        return None
    feeder = parts[2]
    if len(parts) == 4 and parts[3] == "dlq":
        return ParsedTopic(feeder, "dlq", None)
    if len(parts) == 6 and parts[3] == "ami" and parts[5] in AMI_KINDS:
        return ParsedTopic(feeder, f"ami_{parts[5]}", parts[4])
    if len(parts) != 5:
        return None
    a, b = parts[3], parts[4]
    if a.startswith("validated_ami_") and a[len("validated_ami_"):] in AMI_KINDS:
        return ParsedTopic(feeder, a, b)
    if a == "analytics" and b == "alert":
        return ParsedTopic(feeder, "analytics_alert", None)
    if a == "validated":
        return ParsedTopic(feeder, "validated", b)
    if a == "validated_event":
        return ParsedTopic(feeder, "validated_event", b)
    if a == "gateway" and b == "status":
        return ParsedTopic(feeder, "gateway_status", None)
    if b == "telemetry":
        return ParsedTopic(feeder, "telemetry", a)
    if b == "event":
        return ParsedTopic(feeder, "event", a)
    if b == "status":
        return ParsedTopic(feeder, "status", a)
    return None
