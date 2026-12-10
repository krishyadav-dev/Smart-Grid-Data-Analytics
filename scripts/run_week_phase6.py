"""Phase 6 Part A: one simulated week of dataset v2 end to end on real processes, with the measurement tap.

Processes (each its own OS process): Mosquitto, the measurement tap (``scripts/e2e_tap.py``, subscribes to ``sg/#``),
the Layer 2 listener (AMI path on), the Layer 3 live runner (``scripts/run_live_runner.py``), the dashboard stub, the
Layer 1 consumer-meter field process (5,824 meters; the week's HV faults interrupt every consumer, plus the LV-overlay
outages of ``scripts/build_week_scenario.py``), the Layer 2 head-end system, the Layer 2 gateway and the Layer 1 Modbus
meter server (14 physical meters + the week's fault bursts).  This process only starts them, probes the stub's alert
endpoint, samples host CPU, waits, and collects the logs and counters; it does no analysis
(``scripts/phase6_analyse.py`` does).

The two replay clocks (consumer field process, Modbus meter server) are started concurrently, each ``--start-delay``
after its own cache load; their wall-clock offset is recorded (``run.json``), not removed.

PowerShell (about 14 minutes at 900x; the host should otherwise be idle)::

    venv\\Scripts\\python scripts\\run_week_phase6.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pandas as pd  # noqa: E402

from devstack import PY, Stack, free_port, stop, wait_for, wait_port  # noqa: E402

WEEK = ROOT / "results" / "final" / "phase6" / "week"
OUT = ROOT / "results" / "final" / "phase6" / "live"
FEED = ROOT / "results" / "final" / "phase5" / "feed"
METERED = ROOT / "results" / "year_2024_v2" / "meter_frame_metered.parquet"
OUTAGE_S = 1800.0                 # the HV faults' feeder-wide outage duration (a sweep value, as in Phase 2 and 5)


def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def idle_baseline(seconds: int = 10) -> dict:
    """Total host CPU over ``seconds`` (typeperf), before anything is started."""
    try:
        r = subprocess.run(["typeperf", r"\Processor(_Total)\% Processor Time", "-sc", str(seconds), "-si", "1"],
                           capture_output=True, text=True, timeout=seconds + 30)
        vals = [float(l.split(",")[1].strip('"')) for l in r.stdout.splitlines()
                if l.startswith('"') and not l.startswith('"(PDH')]
        return {"cpu_total_pct_mean": round(sum(vals) / len(vals), 1), "cpu_total_pct_max": max(vals),
                "samples": len(vals)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:100]}


class StubProbe(threading.Thread):
    """Polls the stub's alert endpoint and records when each (alert_id, stage) first appears."""

    def __init__(self, port: int, every_s: float = 0.1):
        super().__init__(daemon=True)
        import httpx
        self.url = f"http://127.0.0.1:{port}/api/stub/alerts"
        self.every_s = every_s
        self.client = httpx.Client(timeout=3.0)
        self.first: dict[str, float] = {}          # f"{alert_id}|{stage}" -> epoch s
        self.n_polls = 0
        self.errors = 0
        self.halt = threading.Event()

    def run(self) -> None:
        while not self.halt.is_set():
            t0 = time.time()
            try:
                rows = self.client.get(self.url, params={"limit": 500}).json()
                now = time.time()
                self.n_polls += 1
                for e in rows if isinstance(rows, list) else rows.get("alerts", rows.get("items", [])):
                    for s in e.get("stages", []):
                        self.first.setdefault(f"{e['alert_id']}|{s['stage']}", now)
            except Exception:  # noqa: BLE001
                self.errors += 1
            time.sleep(max(0.0, self.every_s - (time.time() - t0)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default="2024-03-11")
    ap.add_argument("--end", default="2024-03-17")
    ap.add_argument("--speed", type=float, default=900.0)
    ap.add_argument("--start-delay", type=float, default=45.0)
    ap.add_argument("--stub-port", type=int, default=8080)
    ap.add_argument("--out-dir", default=str(OUT), help="where the run's files go (default: results/final/phase6/live)")
    ap.add_argument("--max-idle-cpu", type=float, default=10.0,
                    help="abort before starting anything if the 10 s idle baseline's mean host CPU %% exceeds this "
                         "(owner rule for the measured run: about 10 %%); a negative value disables the check")
    args = ap.parse_args(argv)
    out = Path(args.out_dir)
    tag = args.start
    for f in (WEEK / f"events_{tag}.npz", WEEK / f"outages_{tag}.json", METERED):
        if not f.exists():
            print("missing input:", f, file=sys.stderr)
            return 2
    out.mkdir(parents=True, exist_ok=True)
    day0 = pd.Timestamp(args.start)
    start, end = str(day0), str(pd.Timestamp(args.end) + pd.Timedelta(hours=23, minutes=45))
    steps = len(pd.date_range(start, end, freq="15min"))
    n_phys = 14
    run: dict = {"week": [args.start, args.end], "speed": args.speed, "steps": steps, "start_delay_s": args.start_delay,
                 "t_launch_utc": utc(), "python": sys.version.split()[0]}
    print("idle baseline (10 s) ...", flush=True)
    run["idle_baseline_before"] = idle_baseline(10)
    print(run["idle_baseline_before"], flush=True)
    base = run["idle_baseline_before"].get("cpu_total_pct_mean")
    if args.max_idle_cpu >= 0 and (base is None or base > args.max_idle_cpu):
        run["aborted"] = f"host not idle: baseline mean CPU {base} % > {args.max_idle_cpu} %; nothing was started"
        (out / "run_aborted.json").write_text(json.dumps(run, indent=1, default=str), encoding="utf-8")
        print(run["aborted"], file=sys.stderr, flush=True)
        return 3

    st = Stack()
    tap = runner = stub = cpu = None
    probe = None
    tap_stop, runner_stop = st.workdir / "tap.stop", st.workdir / "runner.stop"
    try:
        st.start_broker()
        tap_out = st.workdir / "tap.jsonl"
        tap = subprocess.Popen([PY, str(ROOT / "scripts" / "e2e_tap.py"), "--port", str(st.mqtt_port),
                                "--out", str(tap_out), "--stop-file", str(tap_stop)], cwd=ROOT,
                               stdout=st._log("tap"), stderr=subprocess.STDOUT)
        st.start_listener(persistent=True, client_id="sg-listener-week", ami=True)
        runner = subprocess.Popen([PY, str(ROOT / "scripts" / "run_live_runner.py"), "--mqtt-port", str(st.mqtt_port),
                                   "--alerts", str(out / "alerts.jsonl"), "--state", str(out / "live_state.json"),
                                   "--stop-file", str(runner_stop)], cwd=ROOT, stdout=st._log("runner"),
                                  stderr=subprocess.STDOUT)
        wait_for(lambda: "live runner ready" in st.log_text("runner"), 60, 0.5, "the live runner")
        stub = subprocess.Popen([PY, "-m", "src.dashboard_stub", "--listener", f"http://127.0.0.1:{st.http_port}",
                                 "--port", str(args.stub_port), "--feed-dir", str(FEED), "--live-dir", str(out)],
                                cwd=ROOT, stdout=st._log("stub"), stderr=subprocess.STDOUT)
        wait_port(args.stub_port, 30)
        print("broker, tap, listener, runner, stub up; starting the field processes ...", flush=True)

        with ThreadPoolExecutor(2) as ex:
            f1 = ex.submit(st.start_ami_field, start[:10], end[:10], args.speed, args.start_delay, OUTAGE_S,
                           ["--outages-file", str(WEEK / f"outages_{tag}.json")])
            f2 = ex.submit(st.start_meter, args.speed, None, None, args.start_delay, "synthetic",
                           WEEK / f"events_{tag}.npz", METERED, start, end)
            f1.result()
            f2.result()
        t_ports = time.time()
        st.start_hes(profile_read_blocks=4)
        st.start_gateway(poll_interval=0.25, playback_speed=args.speed,
                         series_start=pd.Timestamp(start).strftime("%Y-%m-%dT%H:%M:%S") + "+05:30")
        run["t_field_ports_open_utc"] = utc()
        probe = StubProbe(args.stub_port)
        probe.start()
        cpu_out = st.workdir / "cpu.csv"
        cpu = subprocess.Popen(["typeperf", r"\Processor(_Total)\% Processor Time", "-si", "2", "-o", str(cpu_out), "-y"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.monotonic()
        run["t_replay_watch_start_utc"] = utc()
        print("replay running ...", flush=True)
        expected_tel = steps * n_phys

        def done() -> bool:
            try:
                s = json.loads((out / "live_state.json").read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return False
            return s["counts"]["telemetry"] >= expected_tel

        timed_out = False
        try:
            wait_for(done, timeout=steps * 900 / args.speed + args.start_delay + 600, interval=2.0, what="the replay")
        except TimeoutError:
            timed_out = True
            print("replay did not finish in time", file=sys.stderr)
        # let the last pushes and reads drain: until the tap has seen no new message for 15 s
        last, quiet_since = -1, time.monotonic()
        while time.monotonic() - quiet_since < 15.0 and time.monotonic() - t0 < steps * 900 / args.speed + 900:
            time.sleep(1.0)
            n = tap_out.stat().st_size if tap_out.exists() else 0
            if n != last:
                last, quiet_since = n, time.monotonic()
        run["t_replay_done_utc"] = utc()
        run["wall_s"] = round(time.monotonic() - t0, 1)
        run["timed_out"] = timed_out
        run["listener_stats"] = st.http("/api/v1/stats")
        run["listener_health"] = st.http("/health")
        try:
            import httpx
            run["stub_meta"] = httpx.get(f"http://127.0.0.1:{args.stub_port}/api/stub/meta", timeout=3).json()
        except Exception as exc:  # noqa: BLE001
            run["stub_meta"] = {"error": str(exc)[:80]}
        run["live_state"] = json.loads((out / "live_state.json").read_text(encoding="utf-8"))
        run["probe"] = {"polls": probe.n_polls, "errors": probe.errors, "every_s": probe.every_s,
                        "first_seen": probe.first}
        probe.halt.set()
        probe.join(timeout=5)
    finally:
        if probe:
            probe.halt.set()
        if cpu is not None:
            cpu.terminate()
        runner_stop.write_text("stop")
        tap_stop.write_text("stop")
        for p in (runner, tap):
            if p is not None:
                try:
                    p.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    p.kill()
        stop(stub)
        st.close()
    run["t_end_utc"] = utc()
    # collect: logs, tap, cpu
    (out / "logs").mkdir(exist_ok=True)
    for name in ("meter", "gateway", "hes", "ami_field", "listener", "broker", "runner", "stub", "tap"):
        src = st.workdir / f"{name}.log"
        if src.exists():
            shutil.copy2(src, out / "logs" / f"{name}.log")
    import gzip
    for name in ("tap.jsonl",):
        s = st.workdir / name
        if s.exists():
            with s.open("rb") as fi, gzip.open(out / (name + ".gz"), "wb", compresslevel=6) as fo:
                shutil.copyfileobj(fi, fo)
    if (st.workdir / "tap.jsonl.counts.json").exists():
        shutil.copy2(st.workdir / "tap.jsonl.counts.json", out / "tap_counts.json")
    if (st.workdir / "cpu.csv").exists():
        shutil.copy2(st.workdir / "cpu.csv", out / "cpu.csv")
    run["ports"] = {"mqtt": st.mqtt_port, "http": st.http_port, "modbus": st.modbus_port, "ami": st.ami_port}
    (out / "run.json").write_text(json.dumps(run, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: run[k] for k in ("wall_s", "timed_out", "t_end_utc")}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
