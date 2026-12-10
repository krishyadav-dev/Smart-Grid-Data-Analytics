"""Live mode of the operations dashboard: the whole pipeline on real processes, with the dashboard attached.

    Layer 1 meter server (14 meters + the day's fault bursts) -> Layer 2 gateway -> Mosquitto -> listener
    Layer 1 consumer-meter field process (5,824 meters) -> Layer 2 head-end system -> Mosquitto -> listener
    Layer 3 live runner (fault, LV-outage and hot-spot alerts) -> alerts.jsonl
    Layer 4 operations dashboard (src/dashboard) on http://127.0.0.1:<port>, following that file as it grows

The same chain as ``scripts/run_demo.py`` (which shows the read-only stub); here an alert opens an incident in the
operations view the moment the engine writes it.  The meters are simulated devices that answer like real ones; one
simulated day (default 2024-10-25: four faults, four LV outages) plays at ``--speed`` simulated seconds per second.

    python scripts/run_live.py                    # 60x: the day takes 24 minutes
    python scripts/run_live.py --speed 900        # about 2 minutes
    python scripts/run_live.py --date 2024-03-12

Needs: a Mosquitto broker on the PATH (or SG_MOSQUITTO_BIN), the dataset v2 year cache (results/year_2024_v2) and a
built web app (``npm --prefix web run build``).  Ctrl+C stops everything.

**Without the dataset v2 cache** the script runs the 11 kV part of the chain on the dataset v1 cache
(results/year_2024 and results/faults_2024): the 14 substation and transformer meters, the gateway, the broker, the
listener and the fault engine with its v1 settings.  There are no consumer meters in that mode, so no LT outages.
It starts half an hour of simulated time before the day's first fault.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pandas as pd  # noqa: E402

from devstack import PY, Stack, find_mosquitto, stop, wait_port  # noqa: E402

DEMO = ROOT / "results" / "final" / "phase5" / "demo"
WEEK = ROOT / "results" / "final" / "phase6" / "week"
LIVE = ROOT / "results" / "ops_dashboard" / "live"
METERED = ROOT / "results" / "year_2024_v2" / "meter_frame_metered.parquet"
METERED_V1 = ROOT / "results" / "year_2024" / "meter_frame_metered.parquet"
RECORDS_V1 = ROOT / "results" / "faults_2024" / "event_records.npz"      # the fault bursts the meter server plays
FAULTS_V1 = ROOT / "results" / "faults_2024" / "fault_events.parquet"    # Layer 1's event list: when to start
FEEDER = "ieee13_11kv"
OUTAGE_S = 1800.0                 # the HV faults' feeder-wide outage duration (a sweep value, as in Phase 2)


def scenario(date: str) -> tuple[Path, Path]:
    """The day's fault bursts and LV outages (inputs of Layer 1, never read by the dashboard)."""
    for d in (DEMO, WEEK):
        ev, out = d / f"events_{date}.npz", d / f"outages_{date}.json"
        if ev.exists() and out.exists():
            return ev, out
    subprocess.run([PY, str(ROOT / "scripts" / "build_demo_scenario.py"), "--date", date], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL)
    return DEMO / f"events_{date}.npz", DEMO / f"outages_{date}.json"


class BasicRunner:
    """The fault engine on the validated stream, for the 11 kV-only mode: the fault part of
    ``live_alerts.LiveRunner`` (same ``FaultAlerts``), writing the same alert file and state file."""

    def __init__(self, bus, state_path: Path, mqtt_port: int):
        import json
        import threading

        import paho.mqtt.client as mqtt

        from src.analytics import alerts as AL
        from src.analytics import fault_engine as E
        from src.analytics import live_alerts as LA
        from src.analytics import meters as M
        self._json, self._AL, self.bus, self.state_path = json, AL, bus, Path(state_path)

        def emit(a: dict) -> dict:
            a["engine"] = {**a.get("engine", {}), "settings": "config/layer3_params.yaml"}
            return bus.emit(a)
        self.fault = LA.FaultAlerts(emit, FEEDER, params=E.load_params())
        self.phys = [m.meter_id for m in M.physical_meters()]
        self.counts = {"telemetry": 0, "bursts": 0, "ami_event": 0, "ami_batches": 0, "errors": 0}
        self.errors: list[str] = []
        self.t_sim = None
        self._lock, self._stop = threading.RLock(), threading.Event()
        self.connected = threading.Event()
        self._c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"layer3-live-basic-{time.time_ns()}",
                              clean_session=True)
        self._c.on_connect = self._on_connect
        self._c.on_message = self._on_message
        self._c.connect_async("127.0.0.1", mqtt_port, keepalive=15)
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _on_connect(self, client, userdata, flags, rc, props):
        for m in self.phys:
            client.subscribe(f"sg/v2/{FEEDER}/validated_event/{m}", qos=1)
            client.subscribe(f"sg/v2/{FEEDER}/validated/{m}", qos=1)
        self.connected.set()

    def _on_message(self, client, userdata, msg):
        try:
            doc = self._json.loads(msg.payload)
            with self._lock:
                if "/validated_event/" in msg.topic:
                    self.counts["bursts"] += 1
                    self.fault.on_burst(doc, time.monotonic())
                else:
                    self.counts["telemetry"] += 1
                    self.t_sim = doc.get("t_sim") or self.t_sim
        except Exception as exc:  # noqa: BLE001 - an engine error must not stop the stream
            with self._lock:
                self.counts["errors"] += 1
                self.errors.append(f"{type(exc).__name__}: {exc}")

    def _write(self) -> None:
        with self._lock:
            st = {"updated_utc": self._AL.now_utc(), "feeder_id": FEEDER, "counts": dict(self.counts),
                  "alerts_emitted": len(self.bus.emitted), "errors": self.errors[-20:], "lv": {}, "consumers": [],
                  "thermal": {"t_sim": self.t_sim},
                  "notes": ["11 kV mode: fault engine only (no consumer meters, no hot-spot tracking)"]}
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(self._json.dumps(st), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _loop(self) -> None:
        while not self._stop.is_set():
            time.sleep(0.25)
            try:
                with self._lock:
                    self.fault.tick(time.monotonic())
                self._write()
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self.errors.append(f"{type(exc).__name__}: {exc}")

    def start(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._c.loop_start()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._c.loop_stop()
        self._c.disconnect()


def basic_window(date: str | None) -> tuple[str, str]:
    """Start half an hour before the first fault of the day (the day with most faults when none is given)."""
    ev = pd.read_parquet(FAULTS_V1, columns=["kind", "fault_time"])
    ev = ev[ev.kind == "fault"]
    day = pd.Timestamp(date).normalize() if date else ev.fault_time.dt.normalize().value_counts().idxmax()
    todays = ev[ev.fault_time.dt.normalize() == day].fault_time
    first = todays.min() if len(todays) else day + pd.Timedelta(hours=8)
    start = max(day, first.floor("15min") - pd.Timedelta(minutes=30))
    return str(start), str(day + pd.Timedelta(hours=23, minutes=45))


def main(argv=None) -> int:
    global LIVE
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=None, help="simulated day (default 2024-10-25; in 11 kV mode the day with "
                                                 "most faults)")
    ap.add_argument("--speed", type=float, default=60.0, help="simulated seconds per second (default 60)")
    ap.add_argument("--port", type=int, default=8110, help="dashboard port")
    ap.add_argument("--live-dir", type=Path, default=LIVE, help="where the alerts and the state file are written")
    args = ap.parse_args(argv)
    missing = []
    if find_mosquitto() is None:
        missing.append("a Mosquitto broker (install it, or set SG_MOSQUITTO_BIN to its path)")
    basic = not METERED.exists()
    if basic and not (METERED_V1.exists() and RECORDS_V1.exists() and FAULTS_V1.exists()):
        missing.append("a year cache: results/year_2024_v2 (scripts/run_year_v2.py), or results/year_2024 with "
                       "results/faults_2024 for the 11 kV mode (scripts/run_year.py, scripts/run_faults.py)")
    if not (ROOT / "web" / "dist" / "index.html").exists():
        missing.append("the built web app (npm --prefix web run build)")
    if missing:
        print("live mode cannot start; missing:\n  - " + "\n  - ".join(missing), file=sys.stderr)
        return 2
    from src.analytics import alerts as AL
    LIVE = args.live_dir.resolve()

    if basic:
        start, end = basic_window(args.date)
        print(f"dataset v2 cache absent: 11 kV mode on the v1 cache (14 meters, fault engine), from {start}", flush=True)
    else:
        args.date = args.date or "2024-10-25"
        events, outages = scenario(args.date)
        day = pd.Timestamp(args.date)
        start, end = str(day), str(day + pd.Timedelta(hours=23, minutes=45))
    LIVE.mkdir(parents=True, exist_ok=True)
    st = Stack()
    runner = dash = None
    try:
        print("starting broker, listener, live runner ...", flush=True)
        st.start_broker()
        st.start_listener(persistent=True, client_id="sg-listener-live", ami=not basic)
        sink_file = AL.JsonlSink(LIVE / "alerts.jsonl", truncate=True)
        sink_mqtt = AL.MqttSink("127.0.0.1", st.mqtt_port, FEEDER)
        if basic:
            runner = BasicRunner(AL.AlertBus(sink_file, sink_mqtt), LIVE / "live_state.json", st.mqtt_port)
        else:
            from src.analytics import live_alerts as LA
            runner = LA.LiveRunner(AL.AlertBus(sink_file, sink_mqtt), LIVE / "live_state.json", st.mqtt_port)
        runner.start()
        assert runner.connected.wait(15), "the live runner did not connect to the broker"
        print("starting the dashboard ...", flush=True)
        env = dict(os.environ, SG_DASH_LIVE_DIR=str(LIVE), SG_DASH_LIVE_LISTENER=f"http://127.0.0.1:{st.http_port}")
        dash = subprocess.Popen([PY, "-m", "src.dashboard", "--port", str(args.port)], cwd=ROOT, env=env)
        wait_port(args.port, 60)
        print(f"\n  dashboard    : http://127.0.0.1:{args.port}   (the top bar shows Live)\n"
              f"  listener API : http://127.0.0.1:{st.http_port}/api/v1/meters\n"
              f"  alerts file  : {LIVE / 'alerts.jsonl'}\n", flush=True)
        print("starting the field processes (the meter server loads the year cache; this takes a minute) ...", flush=True)
        if not basic:
            st.start_ami_field(start[:10], start[:10], args.speed, start_delay=8.0, outage_duration=OUTAGE_S,
                               extra_args=["--outages-file", str(outages)])
            st.start_hes(profile_read_blocks=4)
        st.start_gateway(poll_interval=0.25, playback_speed=args.speed,
                         series_start=pd.Timestamp(start).strftime("%Y-%m-%dT%H:%M:%S") + "+05:30")
        st.start_meter(args.speed, start_delay=8.0, events=RECORDS_V1 if basic else events,
                       cache_frame=METERED_V1 if basic else METERED, start=start, end=end)
        print(f"live: from {start} at {args.speed:g}x. Ctrl+C to stop.", flush=True)
        while dash.poll() is None:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        if runner is not None:
            runner.stop()
        stop(dash)
        st.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
