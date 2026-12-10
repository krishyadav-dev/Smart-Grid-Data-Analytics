"""Throughput and latency of the consumer-meter path at the operating replay speed (Phase 2).

Real processes (``scripts/devstack.py``): Mosquitto, the Layer 1 AMI field process (the 5,824 consumer meters of
dataset v2), the Layer 2 head-end system and the listener.  The window is whole days of 2024 with a feeder-head
outage after each cleared fault (a sweep value: ``--outage-duration``), so the pushes arrive as the storm a real
outage causes (every meter sends Last Gasp, later First Breath).  Reported, not asserted (no budget exists):

- messages and bytes per kind; arrival rate per wall second at the listener's output, with the peak second;
- per-hop latency of every validated message: meter push -> HES (pushes only), HES receive -> HES publish,
  HES publish -> listener receive, listener receive -> recorder, and the total;
- HES read round-trip time per request kind, listener hub drops, DLQ count;
- completeness: every block, every daily energy, every scheduled push.

Output ``results/final/phase2_throughput_<speed>x.json``.

PowerShell::

    venv\\Scripts\\python scripts\\bench_ami.py --speed 900 --start 2024-03-17 --end 2024-03-17
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from devstack import Recorder, Stack, wait_for  # noqa: E402
from src.data_source import consumer_meters as C  # noqa: E402
from src.offline_pipeline import ami_blocks_from_docs, ami_daily_from_docs  # noqa: E402

FAULTS = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"


def _ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def _pct(x, q):
    return float(np.percentile(x, q)) if len(x) else None


def summary(x) -> dict:
    x = np.asarray(x, float)
    return {"n": int(len(x)), "p50_ms": _pct(x, 50), "p95_ms": _pct(x, 95), "p99_ms": _pct(x, 99),
            "max_ms": float(x.max()) if len(x) else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--speed", type=float, default=900.0)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--outage-duration", type=float, default=1800.0)
    ap.add_argument("--profile-read-blocks", type=int, default=4)
    ap.add_argument("--loss", type=float, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    import run_ami_field as R
    ns = argparse.Namespace(cache=str(C.V2_CACHE), start=args.start, end=args.end, faults=str(FAULTS),
                            outage_duration=args.outage_duration, pf_detect=None, fb_delay=None, v_persist=None,
                            over_pct=None, low_pct=None, link_delay=None, loss=args.loss, attempts=None)
    fleet, events = R.build(ns)
    n_days = fleet.n_days
    extra = ["--loss", str(args.loss)] if args.loss is not None else []

    st = Stack()
    rec = None
    try:
        st.start_broker()
        rec = Recorder(st.mqtt_port, topic="sg/#")
        assert rec.connected.wait(10)
        st.start_listener(persistent=True, client_id="sg-listener-bench", ami=True)
        st.start_ami_field(args.start, args.end, args.speed, start_delay=3.0, outage_duration=args.outage_duration,
                           extra_args=extra)
        t_wall0 = time.time()
        st.start_hes(profile_read_blocks=args.profile_read_blocks)

        def n(kind):
            return len(rec.snapshot(contains=f"validated_ami_{kind}/"))

        reads = n_days * 96 // args.profile_read_blocks * len(fleet.groups)
        wait_for(lambda: n("daily") >= n_days * len(fleet.groups), timeout=n_days * 86400 / args.speed + 240, interval=1.0,
                 what="every daily batch")
        wait_for(lambda: n("profile") >= reads, timeout=120, interval=0.5, what="every profile read")
        wait_for(lambda: n("event") >= len(events.pushes), timeout=600, interval=0.5, what="every scheduled push")
        t_end = fleet.t0 + pd.Timedelta(days=n_days)
        n_logs = sum(1 for m in events.log if events.read_log(m, t_end))
        wait_for(lambda: n("eventlog") >= n_logs, timeout=600, interval=0.5, what="the event-log catch-up")
        time.sleep(1.5)
        t_wall1 = time.time()
        stats = st.http("/api/v1/stats")
        msgs = rec.snapshot()
        hes_log = st.log_text("hes")
    finally:
        if rec is not None:
            rec.close()
        st.close()

    raw = [m for m in msgs if "/ami/" in m.topic]
    val = [m for m in msgs if "/validated_ami_" in m.topic]
    kinds = ("profile", "daily", "event", "eventlog")

    def kind_of(topic):
        return next(k for k in kinds if f"validated_ami_{k}/" in topic or topic.endswith(f"/{k}"))

    per_kind = {}
    for k in kinds:
        r = [m for m in raw if m.topic.endswith(f"/{k}")]
        v = [m for m in val if f"validated_ami_{k}/" in m.topic]
        per_kind[k] = {"raw_messages": len(r), "validated_messages": len(v),
                       "raw_bytes": int(sum(len(m.payload) for m in r)),
                       "mean_raw_bytes": float(np.mean([len(m.payload) for m in r])) if r else None}
    hops = defaultdict(list)
    for m in val:
        k = kind_of(m.topic)
        d = m.json()
        t_in = _ts(d["t_recv_hes_utc"] if k == "event" else d["t_read_utc"])
        t_pub, t_ing = _ts(d["t_pub_utc"]), _ts(d["ingest"]["t_recv_utc"])
        if k == "event" and d.get("t_field_utc"):
            hops["event: meter push -> HES (ms)"].append((t_in - _ts(d["t_field_utc"])) * 1e3)
        hops[f"{k}: HES receive -> HES publish (ms)"].append((t_pub - t_in) * 1e3)
        hops[f"{k}: HES publish -> listener receive (ms)"].append((t_ing - t_pub) * 1e3)
        hops[f"{k}: listener receive -> recorder (ms)"].append((m.t_recv - t_ing) * 1e3)
        hops[f"{k}: total HES receive -> recorder (ms)"].append((m.t_recv - t_in) * 1e3)
        if k == "event" and d.get("t_field_utc"):
            hops["event: total meter push -> recorder (ms)"].append((m.t_recv - _ts(d["t_field_utc"])) * 1e3)
    sec = Counter(int(m.t_recv - t_wall0) for m in val)
    peak = max(sec.items(), key=lambda kv: kv[1]) if sec else (0, 0)
    docs = [m.json() for m in val]
    prof = [d for d in docs if "t_first_end" in d]
    daily = [d for d in docs if "day" in d and "meters" in d]
    wh, v = ami_blocks_from_docs(prof, fleet.ids, fleet.t0, fleet.n_blocks)
    src = np.where(fleet.wh == C.U16_MISSING, np.nan, fleet.wh.astype(float))
    dd = ami_daily_from_docs(daily, fleet.ids, fleet.t0, fleet.n_days)
    pushes = [d for d in docs if "esw" in d]
    rec_out = {
        "window": [args.start, args.end], "speed": args.speed, "meters": fleet.n_meters, "wall_s": round(t_wall1 - t_wall0, 1),
        "outage_duration_s": args.outage_duration, "outages_in_window": int(sum(1 for _ in set(
            (p.t_rtc.floor("min")) for p in events.pushes if p.bits == (85,)))),
        "profile_read_blocks": args.profile_read_blocks, "loss_prob": events.link.loss_prob,
        "per_kind": per_kind,
        "messages_per_second_out_of_listener": {"peak": peak[1], "peak_second_after_start": peak[0],
                                                "mean_over_run": round(len(val) / max(t_wall1 - t_wall0, 1), 2)},
        "hop_latency": {k: summary(v_) for k, v_ in sorted(hops.items())},
        "completeness": {
            "blocks_equal_source": bool(np.array_equal(np.nan_to_num(wh, nan=-1), np.nan_to_num(src, nan=-1))),
            "daily_equal_source": bool(np.array_equal(np.nan_to_num(dd, nan=-1), np.nan_to_num(fleet.daily, nan=-1))),
            "pushes_scheduled": len(events.pushes), "pushes_received": len(pushes),
            "profile_batches": len(prof), "daily_batches": len(daily)},
        "listener": {"ami": stats["ami"], "hub": stats["hub"], "dlq_total": stats["dlq_published"],
                     "legacy_counters_untouched": [stats["received"], stats["accepted"], stats["rejected"]]},
        "hes_stopped_line": [l for l in hes_log.splitlines() if "stopped" in l][-1:] or None,
    }
    out = Path(args.out) if args.out else ROOT / "results" / "final" / f"phase2_throughput_{int(args.speed)}x.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rec_out, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps(rec_out, indent=2, default=str))
    ok = rec_out["completeness"]["blocks_equal_source"] and rec_out["completeness"]["daily_equal_source"] \
        and rec_out["completeness"]["pushes_received"] == rec_out["completeness"]["pushes_scheduled"]
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
