"""Phase 5 demo: the dev stack, the Layer 3 live runner and the dashboard stub together, on real processes.

One simulated day of dataset v2 (default 2024-10-25: four faults) is replayed at ``--speed``:

    Layer 1 meter server (14 meters + the day's fault bursts) -> Layer 2 gateway -> Mosquitto -> listener
    Layer 1 consumer-meter field process (5,824 meters; the day's faults interrupt every consumer, plus four LV
    outages from ``scripts/build_demo_scenario.py``) -> Layer 2 head-end system -> Mosquitto -> listener
    Layer 3 live runner (fault, LV-outage and hot-spot alerts) -> alerts.jsonl + topic sg/v2/{feeder}/analytics/alert
    dashboard stub (read-only) on http://127.0.0.1:<stub-port>

PowerShell (one command; Ctrl+C stops everything)::

    venv\\Scripts\\python scripts\\run_demo.py

The first run builds the feed files and the scenario when they are missing (a few seconds).  At 900x the day takes about
2 minutes of wall time; the page stays up afterwards (``--no-hold`` exits when the replay is done).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pandas as pd  # noqa: E402

from devstack import PY, Stack, free_port, stop, wait_for, wait_port  # noqa: E402

DEMO = ROOT / "results" / "final" / "phase5" / "demo"
FEED = ROOT / "results" / "final" / "phase5" / "feed"
LIVE = ROOT / "results" / "final" / "phase5" / "live"
METERED = ROOT / "results" / "year_2024_v2" / "meter_frame_metered.parquet"
FEEDER = "ieee13_11kv"
OUTAGE_S = 1800.0                 # the HV faults' feeder-wide outage duration (a sweep value, as in Phase 2)


def ensure_inputs(date: str) -> None:
    if not (DEMO / f"outages_{date}.json").exists() or not (DEMO / f"events_{date}.npz").exists():
        subprocess.run([PY, str(ROOT / "scripts" / "build_demo_scenario.py"), "--date", date], cwd=ROOT, check=True,
                       stdout=subprocess.DEVNULL)
    if not (FEED / "theft_c1.json").exists():
        subprocess.run([PY, str(ROOT / "scripts" / "build_stub_feed.py"), "--date", date], cwd=ROOT, check=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default="2024-10-25")
    ap.add_argument("--speed", type=float, default=900.0)
    ap.add_argument("--stub-port", type=int, default=8080)
    ap.add_argument("--no-hold", action="store_true", help="exit when the replay is done")
    ap.add_argument("--hold-s", type=float, default=None, help="stay up this long after the replay, then exit")
    args = ap.parse_args(argv)
    if not METERED.exists():
        print("dataset v2 cache absent:", METERED, file=sys.stderr)
        return 2
    ensure_inputs(args.date)
    from src.analytics import alerts as AL
    from src.analytics import live_alerts as LA

    day = pd.Timestamp(args.date)
    start, end = str(day), str(day + pd.Timedelta(hours=23, minutes=45))
    steps = 96
    LIVE.mkdir(parents=True, exist_ok=True)
    st = Stack()
    runner = stub = None
    try:
        print("starting broker, listener, live runner ...", flush=True)
        st.start_broker()
        st.start_listener(persistent=True, client_id="sg-listener-demo", ami=True)
        sink_file = AL.JsonlSink(LIVE / "alerts.jsonl", truncate=True)
        sink_mqtt = AL.MqttSink("127.0.0.1", st.mqtt_port, FEEDER)
        runner = LA.LiveRunner(AL.AlertBus(sink_file, sink_mqtt), LIVE / "live_state.json", st.mqtt_port)
        runner.start()
        assert runner.connected.wait(15), "the live runner did not connect to the broker"
        print("starting the stub ...", flush=True)
        stub = subprocess.Popen([PY, "-m", "src.dashboard_stub", "--listener", f"http://127.0.0.1:{st.http_port}",
                                 "--port", str(args.stub_port)], cwd=ROOT)
        wait_port(args.stub_port, 30)
        print(f"\n  dashboard stub : http://127.0.0.1:{args.stub_port}\n  listener API   : http://127.0.0.1:"
              f"{st.http_port}/api/v1/meters\n  alerts file    : {LIVE / 'alerts.jsonl'}\n", flush=True)
        print("starting the field processes (the meter server loads the year cache; this takes a minute) ...", flush=True)
        st.start_ami_field(start[:10], start[:10], args.speed, start_delay=8.0, outage_duration=OUTAGE_S,
                           extra_args=["--outages-file", str(DEMO / f"outages_{args.date}.json")])
        st.start_hes(profile_read_blocks=4)
        st.start_gateway(poll_interval=0.25, playback_speed=args.speed,
                         series_start=pd.Timestamp(start).strftime("%Y-%m-%dT%H:%M:%S") + "+05:30")
        st.start_meter(args.speed, start_delay=8.0, events=DEMO / f"events_{args.date}.npz", cache_frame=METERED,
                       start=start, end=end)
        t0 = time.monotonic()
        print("replay running ...", flush=True)
        expected = steps * 14

        def done():
            s = runner.state()
            return s["counts"]["telemetry"] >= expected
        try:
            wait_for(done, timeout=steps * 900 / args.speed + 240, interval=2.0, what="the replay")
        except TimeoutError:
            print("replay did not finish in time (see the stack logs)", file=sys.stderr)
        time.sleep(8.0)                       # the last incidents settle
        s = runner.state()
        print(json.dumps({"replay_wall_s": round(time.monotonic() - t0, 1), "alerts": s["alerts_emitted"],
                          "counts": s["counts"], "lv": s["lv"], "errors": s["errors"]}, indent=1), flush=True)
        if not args.no_hold:
            if args.hold_s is not None:
                time.sleep(args.hold_s)
            else:
                print("replay done; the page stays up. Ctrl+C to stop.", flush=True)
                while True:
                    time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        if runner is not None:
            runner.stop()
        stop(stub)
        st.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
