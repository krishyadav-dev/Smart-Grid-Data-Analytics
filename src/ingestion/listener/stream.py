"""Server-sent events over the :class:`TelemetryHub` (Phase 5, owner decision D7).

``GET /api/v1/stream`` lets a process outside the listener (the dashboard stub, the real Layer 4) follow the validated
stream, because the hub is in-process.  It is read-only and never alters a value: telemetry and AMI event documents
are sent exactly as the hub holds them.  Two document kinds are large and are sent as summaries (their full content
stays on the MQTT ``validated_*`` topics): fault bursts (hundreds of samples) and AMI profile / daily batches (one row
per meter of a DT group).  A slow client cannot stall ingestion: the subscription is bounded and drops its oldest
message (``hub.stats()`` shows the drops).
"""

from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator, Optional

from .hub import Subscription

KINDS = ("telemetry", "event", "ami_event", "ami_eventlog", "ami_profile", "ami_daily")
HEARTBEAT_S = 15.0


def kind_of(doc: dict) -> str:
    return doc.get("kind", "telemetry")


def summarise(doc: dict) -> dict:
    """The document as sent on the stream (a summary for the three large kinds, the document itself otherwise)."""
    k = kind_of(doc)
    ing = doc.get("ingest")
    if k == "event":
        return {"kind": k, "meter_id": doc.get("meter_id"), "n_samples": doc.get("n_samples"),
                "t_start": doc.get("t_start"), "ingest": ing}
    if k == "ami_profile":
        return {"kind": k, "group_id": doc.get("group_id"), "n_meters": len(doc.get("meters", ())),
                "n_blocks": doc.get("n_blocks"), "t_first_end": doc.get("t_first_end"),
                "quality": doc.get("quality"), "ingest": ing}
    if k == "ami_daily":
        return {"kind": k, "group_id": doc.get("group_id"), "n_meters": len(doc.get("meters", ())),
                "day": doc.get("day"), "quality": doc.get("quality"), "ingest": ing}
    return doc


def frame(doc: dict) -> bytes:
    """One SSE frame: ``event:`` = the document kind, ``id:`` = the listener's ingest sequence number."""
    s = summarise(doc)
    seq = (doc.get("ingest") or {}).get("ingest_seq")
    head = f"event: {kind_of(doc)}\n" + (f"id: {seq}\n" if seq is not None else "")
    return (head + "data: " + json.dumps(s, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n\n").encode()


async def sse_frames(sub: Subscription, kinds: Optional[set] = None, max_events: Optional[int] = None,
                     heartbeat_s: float = HEARTBEAT_S) -> AsyncIterator[bytes]:
    """Frames of ``sub`` until it closes (or ``max_events`` frames were sent); a comment line every ``heartbeat_s``."""
    sent = 0
    yield b": stream open\n\n"
    while max_events is None or sent < max_events:
        try:
            doc = await asyncio.wait_for(sub.__anext__(), heartbeat_s)
        except asyncio.TimeoutError:
            yield b": heartbeat\n\n"
            continue
        except StopAsyncIteration:
            return
        if kinds is not None and kind_of(doc) not in kinds:
            continue
        yield frame(doc)
        sent += 1
