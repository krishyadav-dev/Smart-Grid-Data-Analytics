"""Layer 3 alerts (Phase 5, owner decision D7): one JSON document per alert, written to a JSONL file and published on
``sg/v2/{feeder}/analytics/alert`` (QoS 1), so the dashboard stub and the real Layer 4 read alerts the same way.

An alert is **one per physical event**: later stages of the same event reuse its ``alert_id`` (a fault is first
``detected`` from the feeder-head burst, then ``classified`` with type and zone once the DT bursts are in).  Alerts
carry what an engine decided from validated telemetry; they never carry a label or a truth field.

Fields (the contract is in ``src/dashboard_stub/INTERFACE.md``):
``schema_version``, ``feeder_id``, ``alert_id``, ``seq`` (per file), ``kind`` (fault | lv_outage | hotspot), ``stage``
(detected | classified | located | confirmed), ``severity`` (info | warning | critical), ``t_sim`` (simulated time of
the event, IST), ``t_alert_utc`` (wall clock), ``title``, ``detail`` (kind-specific), ``engine`` (name and the frozen
settings file), ``caveat`` (optional text the display must show with the alert).
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import leakage

SCHEMA_VERSION = "2.1"
KINDS = ("fault", "lv_outage", "hotspot")
STAGES = ("detected", "classified", "located", "confirmed")
SEVERITIES = ("info", "warning", "critical")
REQUIRED = ("schema_version", "feeder_id", "alert_id", "kind", "stage", "severity", "t_sim", "t_alert_utc",
            "title", "detail", "engine")
# fields an alert must never carry: the label columns of the leakage list, the event record's identifier and the
# word "truth" (the engines hold no truth; this is the guard on the sink)
FORBIDDEN_FIELDS = tuple(leakage.LABEL_COLUMNS) + (leakage.EVENT_ID_FIELD, "truth")


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def make_alert(feeder_id: str, alert_id: str, kind: str, stage: str, t_sim: str, title: str, detail: dict,
               severity: str = "warning", engine: Optional[dict] = None, caveat: Optional[str] = None,
               t_alert_utc: Optional[str] = None) -> dict:
    doc = {"schema_version": SCHEMA_VERSION, "feeder_id": feeder_id, "alert_id": alert_id, "kind": kind,
           "stage": stage, "severity": severity, "t_sim": t_sim, "t_alert_utc": t_alert_utc or now_utc(),
           "title": title, "detail": detail, "engine": engine or {}}
    if caveat:
        doc["caveat"] = caveat
    validate(doc)
    return doc


def _walk_keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _walk_keys(v)


def validate(doc: dict) -> None:
    missing = [k for k in REQUIRED if k not in doc]
    if missing:
        raise ValueError(f"alert lacks {missing}")
    if doc["kind"] not in KINDS or doc["stage"] not in STAGES or doc["severity"] not in SEVERITIES:
        raise ValueError(f"bad kind/stage/severity: {doc['kind']}/{doc['stage']}/{doc['severity']}")
    bad = [k for k in _walk_keys(doc) if k in FORBIDDEN_FIELDS]
    if bad:
        raise ValueError(f"alert carries forbidden fields {sorted(set(bad))}")
    json.dumps(doc, allow_nan=False)                      # NaN / non-serialisable values are an error


class JsonlSink:
    """Append-only JSONL file, one alert per line, flushed per alert (the stub tails it)."""

    def __init__(self, path: str | Path, truncate: bool = False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if truncate:
            self.path.write_text("", encoding="utf-8")
        self._lock = threading.Lock()
        self.seq = len(read_jsonl(self.path))

    def __call__(self, doc: dict) -> dict:
        validate(doc)
        with self._lock:
            self.seq += 1
            doc = {**doc, "seq": self.seq}
            with self.path.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(doc, separators=(",", ":"), allow_nan=False) + "\n")
        return doc


class MqttSink:
    """Publishes each alert on the analytics alert topic (QoS 1)."""

    def __init__(self, host: str, port: int, feeder_id: str, client=None):
        from src.ingestion import topics
        self.topic = topics.analytics_alert(feeder_id)
        if client is None:
            import paho.mqtt.client as mqtt
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"layer3-alerts-{id(self)}")
            client.connect_async(host, port, keepalive=30)
            client.loop_start()
        self.client = client

    def __call__(self, doc: dict) -> dict:
        validate(doc)
        self.client.publish(self.topic, json.dumps(doc, separators=(",", ":"), allow_nan=False), qos=1)
        return doc

    def close(self) -> None:
        try:
            self.client.loop_stop()
            self.client.disconnect()
        except Exception:  # noqa: BLE001
            pass


class AlertBus:
    """Fan-out to sinks; the file sink numbers the alerts and its numbered copy goes to the sinks after it."""

    def __init__(self, *sinks):
        self.sinks = list(sinks)
        self.emitted: list[dict] = []

    def emit(self, doc: dict) -> dict:
        for s in self.sinks:
            doc = s(doc) or doc
        self.emitted.append(doc)
        return doc


def read_jsonl(path: str | Path, tail: Optional[int] = None) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue                                      # a half-written last line while the runner appends
    return out[-tail:] if tail else out
