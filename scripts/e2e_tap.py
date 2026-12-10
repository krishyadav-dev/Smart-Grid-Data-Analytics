"""Phase 6 measurement tap: a separate process that subscribes to every ``sg/#`` topic of the end-to-end run and writes
one compact JSON line per message (arrival wall clock, topic kind, the stamps the hops carry), for the per-hop
latency and completeness accounting afterwards.  It runs in its own process so that its parsing does not share a GIL
with the Layer 3 live runner.  It reads nothing but the broker; it is not part of the platform.

    venv\\Scripts\\python scripts\\e2e_tap.py --port 1883 --out tap.jsonl --stop-file tap.stop

It stops (flushes and exits) when ``--stop-file`` exists.  A line is ``{"t": <arrival, epoch s>, "k": <kind>, ...}``;
the kind comes from ``src.ingestion.topics.parse``.  Raw and validated documents keep only their stamps and keys;
alerts and dead-letter documents are kept whole (they are small).
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ingestion import topics  # noqa: E402


def summarise(kind: str, topic: str, doc: dict, size: int) -> dict:
    out = {"k": kind, "n": size}
    ing = doc.get("ingest") or {}
    if ing:
        out["ing_recv"] = ing.get("t_recv_utc")
        out["ing_seq"] = ing.get("ingest_seq")
    if kind in ("telemetry", "validated"):
        out.update(m=doc.get("meter_id"), ts=doc.get("t_sim"), poll=doc.get("t_poll_utc"), pub=doc.get("t_pub_utc"),
                   fl=(doc.get("quality") or {}).get("flags"))
    elif kind in ("event", "validated_event"):
        out.update(m=doc.get("meter_id"), ev=doc.get("event_id"), ts=doc.get("t_start"), poll=doc.get("t_poll_utc"),
                   pub=doc.get("t_pub_utc"))
    elif kind in ("ami_event", "validated_ami_event"):
        out.update(m=doc.get("meter_id"), rtc=doc.get("t_rtc"), field=doc.get("t_field_utc"),
                   hes=doc.get("t_recv_hes_utc"), pub=doc.get("t_pub_utc"), bits=doc.get("bits"))
    elif kind in ("ami_profile", "ami_daily", "validated_ami_profile", "validated_ami_daily"):
        q = doc.get("quality") or {}
        out.update(g=doc.get("group_id"), rd=doc.get("t_read_utc"), pub=doc.get("t_pub_utc"),
                   first=doc.get("t_first_end") or doc.get("day"), nm=len(doc.get("meters") or []),
                   unr=len(q.get("unreachable_meters") or []), seq=doc.get("read_seq"))
    elif kind in ("ami_eventlog", "validated_ami_eventlog"):
        out.update(m=doc.get("meter_id"), rd=doc.get("t_read_utc"), pub=doc.get("t_pub_utc"),
                   ne=len(doc.get("entries") or []))
    elif kind in ("analytics_alert", "dlq", "gateway_status"):
        out["doc"] = doc
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stop-file", required=True)
    args = ap.parse_args(argv)
    import paho.mqtt.client as mqtt

    lock = threading.Lock()
    buf: list[str] = []
    counts: dict[str, int] = {}
    connected = threading.Event()

    def on_connect(client, userdata, flags, rc, props):
        client.subscribe("sg/#", qos=1)
        connected.set()

    def on_message(client, userdata, msg):
        t = time.time()
        pt = topics.parse(msg.topic)
        kind = pt.kind if pt else "other"
        try:
            doc = json.loads(msg.payload)
            rec = summarise(kind, msg.topic, doc, len(msg.payload))
        except Exception as exc:  # noqa: BLE001
            rec = {"k": kind, "n": len(msg.payload), "parse_error": str(exc)[:80]}
        rec["t"] = t
        rec["top"] = msg.topic
        line = json.dumps(rec, separators=(",", ":"), default=str)
        with lock:
            buf.append(line)
            counts[kind] = counts.get(kind, 0) + 1

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"e2e-tap-{time.time_ns()}", clean_session=True)
    c.on_connect, c.on_message = on_connect, on_message
    c.reconnect_delay_set(0.1, 1.0)
    c.connect_async("127.0.0.1", args.port, keepalive=15)
    c.loop_start()
    stop = Path(args.stop_file)
    out = Path(args.out)
    with out.open("w", encoding="utf-8", newline="\n") as f:
        while True:
            time.sleep(0.5)
            with lock:
                lines, buf[:] = list(buf), []
            if lines:
                f.write("\n".join(lines) + "\n")
                f.flush()
            if stop.exists():
                break
        time.sleep(1.0)
        with lock:
            lines, buf[:] = list(buf), []
        if lines:
            f.write("\n".join(lines) + "\n")
    c.loop_stop()
    c.disconnect()
    Path(str(out) + ".counts.json").write_text(json.dumps(counts, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
