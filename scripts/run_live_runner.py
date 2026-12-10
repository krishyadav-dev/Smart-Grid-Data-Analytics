"""The Layer 3 live runner as its own process (Phase 6): the frozen engines on the validated stream.

A thin entry point around ``src.analytics.live_alerts.LiveRunner`` (unchanged); ``scripts/run_demo.py`` runs the same
class in-process.  Writes the alert JSONL and the rolling state file, publishes alerts on
``sg/v2/{feeder}/analytics/alert``, and exits cleanly when ``--stop-file`` exists.

    venv\\Scripts\\python scripts\\run_live_runner.py --mqtt-port 1883 --alerts alerts.jsonl --state live_state.json ^
        --stop-file runner.stop
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mqtt-port", type=int, required=True)
    ap.add_argument("--alerts", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--stop-file", required=True)
    args = ap.parse_args(argv)
    from src.analytics import alerts as AL
    from src.analytics import live_alerts as LA

    sink_file = AL.JsonlSink(args.alerts, truncate=True)
    sink_mqtt = AL.MqttSink("127.0.0.1", args.mqtt_port, LA.FEEDER)
    runner = LA.LiveRunner(AL.AlertBus(sink_file, sink_mqtt), Path(args.state), args.mqtt_port)
    runner.start()
    if not runner.connected.wait(30):
        print("the live runner did not connect to the broker", file=sys.stderr)
        return 2
    print("live runner ready", flush=True)
    stop = Path(args.stop_file)
    try:
        while not stop.exists():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    runner.stop()
    sink_mqtt.close()
    print("live runner stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
