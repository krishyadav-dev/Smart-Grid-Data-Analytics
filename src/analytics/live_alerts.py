"""Layer 3 live alerting (Phase 5, owner decision D7): the engines running on the validated stream, one alert per event.

Reads **validated telemetry only** (the listener's ``validated``, ``validated_event`` and ``validated_ami_*`` topics),
configuration, the utility GIS and the frozen engine settings.  It never reads a label, a truth file or an overlay
module (the leakage guard in ``tests/analytics/test_leakage.py`` scans this module like every engine module).

Three alert sources, all frozen engines, no re-tuning:

- :class:`FaultAlerts` runs :class:`fault_engine.LiveEngine` on the fault bursts.  The alert is **one per fault**
  (``fault-<onset_ms>``): stage ``detected`` as soon as the feeder-head or a DT burst shows the fault, stage
  ``classified`` (type, zone, residual voltage, clearing time) once the other bursts of the event have arrived
  (``settle_s`` after the first alarm).
- :class:`LvAlerts` runs :mod:`lv_outage` on the consumer meters' Last Gasp pushes (``validated_ami_event``).  An
  incident closes ``settle_s`` after its last push; the alert names the operated device (feeder / DT / pillar incomer /
  circuit, partial = a phase of it) and the dark meters.  Reachability is taken from the latest bulk reads' quality
  block (unreachable meters are *unknown*, never energised); the log-confirmed re-location is not run live (the daily
  log read is a day away) and no DT-meter Last Gasp exists in the Phase 2 path, so none is passed.
- :class:`HotSpotTracker` advances the IS 2026-7 thermal model of the 13 DTs from the DT meters' 15-minute currents and
  the ERA5 ambient; an alert is raised when a DT's hot-spot crosses 98 / 120 / 140 degC (none on dataset v2).

:class:`LiveRunner` wires them to MQTT, writes the alert JSONL / topic (:mod:`alerts`) and a rolling state file the
dashboard stub reads (hot-spot trajectory, consumer-meter summary per DT, engine counters).
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pandas as pd
import yaml

from . import alerts as A
from . import fault_engine as E
from . import lv_outage as LO
from . import meters as M
from . import thermal as T

ROOT = Path(__file__).resolve().parents[2]
FEEDER = "ieee13_11kv"
FAULT_PARAMS = ROOT / "config" / "layer3_params_v2.yaml"
LV_PARAMS = ROOT / "config" / "lv_outage_params_v2.yaml"
LV_GIS = ROOT / "config" / "lv_gis_v2.csv"
LV_DEVICES = ROOT / "config" / "lv_devices_v2.csv"
LV_GROUPS = ROOT / "results" / "final" / "phase3" / "phase_groups.json"
DTS_FILE = ROOT / "results" / "year_2024_v2" / "dts.parquet"
IST = "Asia/Kolkata"

# One caveat per outage class (owner decision at Checkpoint 5): the 0.933 primary accuracy belongs to LV-protection
# operations (circuit, pillar incomer, phase of a circuit) only; the other classes quote their own tested result.
LV_CAVEAT = ("Located from consumer-meter pushes with the Phase 3 engine. Its tested primary accuracy (0.933) is "
             "quoted with operation precision: 1,137 predicted operations, 128 false at the nominal sweep member; "
             "GIS errors, push loss and meter offline share are swept, not measured.")
DT_CAVEAT = ("DT outage named from the DT's consumer meters (and its own coverage). Tested class result on given DT "
             "failures: 50/50 (Wilson [0.929, 1.000]) on the Phase 3 test half. A three-phase pillar-incomer operation "
             "at a DT with one incomer is also named a DT outage (0 of 5 told apart in that test). This is not a "
             "circuit-level result.")
FEEDER_CAVEAT = ("Feeder-wide outage: recognised in 100/100 feeder-wide outages of the Phase 3 test half (Wilson "
                 "[0.963, 1.000]). This engine does not locate it: the fault engine handles the fault (see the fault "
                 "alert with type and zone).")
CAVEAT = {"feeder": FEEDER_CAVEAT, "dt": DT_CAVEAT, "incomer": LV_CAVEAT, "circuit": LV_CAVEAT}
FAULT_ENGINE = {"name": "fault_engine (IS 17036 rule-based)", "settings": "config/layer3_params_v2.yaml"}
LV_ENGINE = {"name": "lv_outage (consumer Last Gasp, GIS)", "settings": "config/lv_outage_params_v2.yaml"}
THERMAL_ENGINE = {"name": "thermal (IS 2026-7 hot-spot)", "settings": "config/layer3_thermal_params_v2.yaml"}


def finite(x):
    """JSON has no inf / NaN: a non-finite value (a relay that would not pick up) is sent as null."""
    try:
        return x if x is None or np.isfinite(x) else None
    except TypeError:
        return x


def ist_iso(ms: int) -> str:
    return pd.Timestamp(int(ms), unit="ms", tz=IST).isoformat()


# ---------------------------------------------------------------------------------------------------------------
# Faults
# ---------------------------------------------------------------------------------------------------------------

class FaultAlerts:
    """One alert per fault from the live fault engine (frozen parameters of dataset v2)."""

    def __init__(self, emit: Callable[[dict], dict], feeder_id: str = FEEDER, params: Optional[E.Params] = None,
                 relay: Optional[E.Relay] = None, settle_s: float = 3.0):
        self.emit = emit
        self.feeder_id = feeder_id
        self.engine = E.LiveEngine(params or E.load_params(FAULT_PARAMS), relay)
        self.settle_s = settle_s
        self.pending: list[dict] = []
        self.n_bursts = 0

    def on_burst(self, doc: dict, now: float) -> Optional[dict]:
        self.n_bursts += 1
        alarm = self.engine.on_burst(doc)
        if alarm is None:
            return None
        aid = f"fault-{alarm['onset_ms']}"
        out = self.emit(A.make_alert(
            self.feeder_id, aid, "fault", "detected", ist_iso(alarm["onset_ms"]),
            f"Fault detected at {alarm['meter_id']}", {
                "first_meter": alarm["meter_id"], "latency_ms": alarm["latency_ms"]},
            severity="critical", engine=FAULT_ENGINE))
        self.pending.append({"alarm": alarm, "t": now, "id": aid})
        return out

    def tick(self, now: float) -> list[dict]:
        out = []
        for p in [p for p in self.pending if now - p["t"] >= self.settle_s]:
            self.pending.remove(p)
            ev = self._event_of(p["alarm"])
            if ev is None:
                continue
            rec = ev.record()
            ft = rec["ftype"] or "undetermined"
            zone = rec["zone"] or "unlocated"
            out.append(self.emit(A.make_alert(
                self.feeder_id, p["id"], "fault", "classified", ist_iso(ev.onset_ms),
                f"Fault type {ft}, zone {zone}", {
                    "ftype": rec["ftype"], "type_source": rec["type_source"], "zone": rec["zone"],
                    "zone_node": rec["zone_node"], "zone_set": [z for z in rec["zone_set"].split(",") if z],
                    "baseline_zone": rec["baseline_zone"], "residual_pct": finite(rec["residual_pct"]),
                    "duration_ms": finite(rec["duration_ms"]), "clearing_ms": finite(rec["clearing_ms"]),
                    "i_head_max_a": finite(rec["i_head_max_a"]),
                    "t_expected_clear_s": finite(rec["t_expected_clear_s"]),
                    "n_meters": rec["n_meters"], "meters": [m for m in rec["meters"].split(",") if m],
                    "head_detected": rec["head_detected"]},
                severity="critical", engine=FAULT_ENGINE)))
        return out

    def _event_of(self, alarm: dict):
        for ev in self.engine.events():
            if any(a.meter_id == alarm["meter_id"] and a.onset_ms == alarm["onset_ms"] for a in ev.members):
                return ev
        return None


# ---------------------------------------------------------------------------------------------------------------
# LV outages
# ---------------------------------------------------------------------------------------------------------------

def load_lv_engine(gis_path: Path = LV_GIS, devices_path: Path = LV_DEVICES, params_path: Path = LV_PARAMS,
                   groups_path: Optional[Path] = LV_GROUPS):
    """(grid, params, groups by circuit index, meter id -> roster row) from the utility GIS and the frozen settings."""
    gis = pd.read_csv(gis_path)
    dev = pd.read_csv(devices_path)
    grid = LO.Grid.from_tables(gis, dev)
    p = LO.LocParams(**yaml.safe_load(Path(params_path).read_text(encoding="utf-8"))["params"])
    row_of = dict(zip(gis.meter_id, gis.row.astype(int)))
    groups = None
    if groups_path is not None and Path(groups_path).exists():
        g = json.loads(Path(groups_path).read_text(encoding="utf-8"))
        named = {c: [np.array(sorted(row_of[m] for m in gl), int) for gl in v] for c, v in g.items()}
        groups = LO.groups_by_index(named, grid)
    return grid, p, groups, row_of


class LvAlerts:
    """Operated-device alerts from consumer Last Gasp pushes."""

    def __init__(self, emit: Callable[[dict], dict], grid: LO.Grid, params: LO.LocParams, groups: Optional[dict],
                 row_of: dict, feeder_id: str = FEEDER, settle_s: float = 1.5, detection_s: float = 0.0):
        self.emit, self.grid, self.p, self.groups, self.row_of = emit, grid, params, groups, row_of
        self.feeder_id, self.settle_s, self.detection_s = feeder_id, settle_s, detection_s
        self.dt_of_row = np.array(grid.dts, dtype=object)[grid.dt_of_inc[grid.inc_of_c[grid.c_of_row]]]
        self.rows: list[dict] = []
        self.t_last = 0.0
        self.unreachable: dict[str, set] = {}               # DT group -> meters the latest bulk read could not reach
        self.n_last_gasp = 0
        self.n_first_breath = 0
        self.n_incidents = 0

    def on_batch(self, doc: dict) -> None:
        """A bulk read (profile or daily): its quality block says which meters of the group were unreachable."""
        q = (doc.get("quality") or {}).get("unreachable_meters") or []
        self.unreachable[doc["group_id"]] = {self.row_of[m] for m in q if m in self.row_of}

    def on_push(self, doc: dict, now: float) -> None:
        bits = doc.get("bits") or []
        if LO.LAST_GASP_BIT in bits:
            row = self.row_of.get(doc["meter_id"])
            if row is None:
                return
            self.n_last_gasp += 1
            t = pd.Timestamp(doc["t_rtc"]).tz_localize(None) if pd.Timestamp(doc["t_rtc"]).tzinfo is None \
                else pd.Timestamp(doc["t_rtc"]).tz_convert(IST).tz_localize(None)
            self.rows.append({"bit": LO.LAST_GASP_BIT, "arrival": t, "src": "c", "row": row,
                              "dt": self.dt_of_row[row], "t_rtc": t})
            self.t_last = now
        elif 86 in bits:
            self.n_first_breath += 1

    def _reach(self) -> np.ndarray:
        known = np.ones((self.grid.n, 1), bool)
        for rows in self.unreachable.values():
            if rows:
                known[list(rows), 0] = False
        return known

    def tick(self, now: float) -> list[dict]:
        if not self.rows or now - self.t_last < self.settle_s:
            return []
        pushes = pd.DataFrame(self.rows)
        self.rows = []
        t0 = pushes.arrival.min().normalize()
        empty_logs = pd.DataFrame(columns=["ev", "t_min", "available_at", "row"])
        out = []
        for inc in LO.run(pushes, empty_logs, self._reach(), t0, self.grid, self.p, self.detection_s, self.groups,
                          with_log=False):
            self.n_incidents += 1
            for k, op in enumerate(inc.ops):
                out.append(self.emit(self._alert(inc, op, k)))
        return out

    def _alert(self, inc: LO.Incident, op: LO.Op, k: int) -> dict:
        g = self.grid
        t_first = inc.t_first
        aid = f"lv-{t_first.strftime('%Y%m%dT%H%M%S')}-{op.level}-{k}"
        dts = sorted({str(self.dt_of_row[r]) for r in op.dark}) if len(op.dark) else []
        what = {"feeder": "Feeder-wide outage (handed to the fault engine)",
                "dt": f"Distribution transformer outage {op.device}",
                "incomer": f"Pillar incomer {op.device}" + (" (partial)" if op.partial else ""),
                "circuit": f"LV circuit {op.device}" + (" (one phase)" if op.partial else "")}[op.level]
        return A.make_alert(
            self.feeder_id, aid, "lv_outage", "located", t_first.tz_localize(IST).isoformat(), what, {
                "level": op.level, "device": op.device, "partial": bool(op.partial),
                "phase_note": "one phase of the circuit (not named: the GIS holds no phase)" if op.partial else None,
                "n_dark_meters": int(len(op.dark)), "coverage": round(float(op.coverage), 4), "dts": dts,
                "n_last_gasp": inc.n_last_gasp, "t_decision": inc.t_decision.tz_localize(IST).isoformat(),
                "time_to_locate_s": float(self.p.window_s)},
            severity="critical" if op.level in ("feeder", "dt") else "warning", engine=LV_ENGINE, caveat=CAVEAT[op.level])


# ---------------------------------------------------------------------------------------------------------------
# Thermal
# ---------------------------------------------------------------------------------------------------------------

class HotSpotTracker:
    """IS 2026-7 hot-spot of the 13 DTs, advanced one 15-minute step at a time from the DT meters' currents."""

    def __init__(self, emit: Callable[[dict], dict], feeder_id: str = FEEDER, history_steps: int = 96,
                 dts_path: Path = DTS_FILE, ambient: Optional[pd.Series] = None, param_set: str = "main"):
        self.emit, self.feeder_id = emit, feeder_id
        self.dt_meters = M.dt_meters()
        self.names = [m.load_id for m in self.dt_meters]
        self.idx = {m.meter_id: i for i, m in enumerate(self.dt_meters)}
        self.i_rated = T.rated_current()
        self.p = T.dt_params(T.read_dts(dts_path), param_set)
        self.ambient = ambient if ambient is not None else T.read_ambient()
        self.state: Optional[T.State] = None
        self.k = np.full((len(self.names), 3), np.nan)
        self.step: Optional[pd.Timestamp] = None
        self.have: set = set()
        self.history: deque = deque(maxlen=history_steps)
        self.lol_h = np.zeros(len(self.names))
        self.above = {thr: np.zeros(len(self.names), bool) for thr in T.THRESHOLDS_C}
        self.last_k = np.full((len(self.names), 3), np.nan)

    def on_telemetry(self, doc: dict) -> Optional[dict]:
        i = self.idx.get(doc["meter_id"])
        if i is None:
            return None
        t = pd.Timestamp(doc["t_sim"]).tz_convert(IST).tz_localize(None)
        out = None
        if self.step is not None and t > self.step:
            out = self._advance()                          # a later step started: close the previous one
        if self.step is None or t > self.step:
            self.step, self.have, self.k = t, set(), self.last_k.copy()
        if t < self.step:
            return out                                     # a late duplicate of an earlier step: ignored
        cur = doc["measurements"]["current_a"]
        self.k[i] = np.array([cur["a"], cur["b"], cur["c"]], float) / self.i_rated[i]
        self.have.add(i)
        if len(self.have) == len(self.names):
            out = self._advance()
        return out

    def _advance(self) -> Optional[dict]:
        if self.step is None or not self.have:
            return None
        t, k = self.step, self.k.copy()
        k[np.isnan(k)] = 1e-3                              # a DT never seen yet: its first value is unknown
        self.last_k = k.copy()
        ta = float(self.ambient.reindex([t]).iloc[0]) if t in self.ambient.index else float(self.ambient.iloc[0])
        ko, kh = T.k_oil(k), T.k_hs(k)
        if self.state is None:
            self.state = T.steady_state(self.p, ko, kh, np.full(len(self.names), ta))
        r = T.simulate(self.p, ko[None], kh[None], np.full((1, len(self.names)), ta), self.state)
        self.state = T.state_at(r, 0)
        th = r["theta_h_end"][0]
        self.lol_h += r["lol_h"][0]
        self.history.append({"t_sim": t.tz_localize(IST).isoformat(), "ambient_c": ta,
                             "theta_h": [round(float(x), 3) for x in th], "k_hs": [round(float(x), 4) for x in kh]})
        self.have, self.step = set(), None
        alerts = []
        for thr in T.THRESHOLDS_C:
            hot = r["theta_h_max"][0] > thr
            for j in np.flatnonzero(hot & ~self.above[thr]):
                sev = {98.0: "info", 120.0: "warning", 140.0: "critical"}[thr]
                alerts.append(self.emit(A.make_alert(
                    self.feeder_id, f"hotspot-{self.names[j]}-{int(thr)}-{t.strftime('%Y%m%dT%H%M')}", "hotspot",
                    "detected", t.tz_localize(IST).isoformat(),
                    f"Hot-spot of {self.names[j]} above {int(thr)} degC",
                    {"dt": self.names[j], "threshold_c": thr, "theta_h_max_c": round(float(r['theta_h_max'][0][j]), 2),
                     "k_hs": round(float(kh[j]), 3)}, severity=sev, engine=THERMAL_ENGINE)))
            self.above[thr] = hot
        return alerts[0] if alerts else {}

    def snapshot(self) -> dict:
        if not self.history:
            return {}
        last = self.history[-1]
        return {"t_sim": last["t_sim"], "ambient_c": last["ambient_c"], "dts": self.names,
                "theta_h_c": last["theta_h"], "k_hs": last["k_hs"], "lol_h_since_start": [round(float(x), 4) for x in self.lol_h],
                "history": list(self.history)}


# ---------------------------------------------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------------------------------------------

class LiveRunner:
    """MQTT subscriber that feeds the three alert sources and writes the rolling state file."""

    def __init__(self, bus: A.AlertBus, state_path: Path, mqtt_port: int, host: str = "127.0.0.1",
                 feeder_id: str = FEEDER, tick_s: float = 0.25, state_every_s: float = 1.0):
        import paho.mqtt.client as mqtt
        self.bus, self.state_path, self.feeder_id = bus, Path(state_path), feeder_id
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        emit = bus.emit
        self.fault = FaultAlerts(emit, feeder_id)
        grid, p, groups, row_of = load_lv_engine()
        self.lv = LvAlerts(emit, grid, p, groups, row_of, feeder_id)
        self.thermal = HotSpotTracker(emit, feeder_id)
        self.phys = [m.meter_id for m in M.physical_meters()]
        self.group_size = {d: int((self.lv.dt_of_row == d).sum()) for d in grid.dts}
        self.consumers: dict[str, dict] = {d: {"dt": d, "meters": n, "reporting": None, "unreachable": None,
                                               "last_read_sim": None, "last_gasp_pushes": 0, "first_breath_pushes": 0}
                                           for d, n in self.group_size.items()}
        self.counts = {"telemetry": 0, "bursts": 0, "ami_event": 0, "ami_batches": 0, "errors": 0}
        self.errors: deque = deque(maxlen=20)
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self.tick_s, self.state_every_s = tick_s, state_every_s
        self._t_state = 0.0
        self._c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"layer3-live-{time.time_ns()}",
                              clean_session=True)
        self._c.on_connect = self._on_connect
        self._c.on_message = self._on_message
        self._c.connect_async(host, mqtt_port, keepalive=15)
        self.connected = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self._c.loop_start()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._write_state(force=True)
        self._c.loop_stop()
        self._c.disconnect()

    def _on_connect(self, client, userdata, flags, rc, props):
        f = self.feeder_id
        for m in self.phys:
            client.subscribe(f"sg/v2/{f}/validated_event/{m}", qos=1)
            client.subscribe(f"sg/v2/{f}/validated/{m}", qos=1)
        for k in ("event", "profile", "daily"):
            client.subscribe(f"sg/v2/{f}/validated_ami_{k}/+", qos=1)
        self.connected.set()

    def _on_message(self, client, userdata, msg):
        try:
            doc = json.loads(msg.payload)
            self.handle(msg.topic, doc, time.monotonic())
        except Exception as exc:  # noqa: BLE001 — an engine error must not stop the stream
            with self._lock:
                self.counts["errors"] += 1
                self.errors.append(f"{type(exc).__name__}: {exc}")

    def handle(self, topic: str, doc: dict, now: float) -> None:
        with self._lock:
            if "/validated_event/" in topic:
                self.counts["bursts"] += 1
                self.fault.on_burst(doc, now)
            elif "/validated_ami_event/" in topic:
                self.counts["ami_event"] += 1
                self.lv.on_push(doc, now)
                row = self.lv.row_of.get(doc["meter_id"])
                if row is not None:
                    c = self.consumers[str(self.lv.dt_of_row[row])]
                    if 85 in (doc.get("bits") or []):
                        c["last_gasp_pushes"] += 1
                    elif 86 in (doc.get("bits") or []):
                        c["first_breath_pushes"] += 1
            elif "/validated_ami_" in topic:
                self.counts["ami_batches"] += 1
                self.lv.on_batch(doc)
                self._consumer_batch(doc)
            elif "/validated/" in topic:
                self.counts["telemetry"] += 1
                self.thermal.on_telemetry(doc)

    def _consumer_batch(self, doc: dict) -> None:
        c = self.consumers.get(doc["group_id"])
        if c is None:
            return
        q = doc.get("quality") or {}
        unreach = len(q.get("unreachable_meters") or [])
        c["unreachable"] = unreach
        c["reporting"] = max(len(doc["meters"]) - unreach, 0)
        c["last_read_sim"] = doc.get("t_first_end") or doc.get("day")

    def _loop(self) -> None:
        while not self._stop.is_set():
            time.sleep(self.tick_s)
            try:
                with self._lock:
                    now = time.monotonic()
                    self.fault.tick(now)
                    self.lv.tick(now)
                self._write_state()
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self.counts["errors"] += 1
                    self.errors.append(f"{type(exc).__name__}: {exc}")

    def state(self) -> dict:
        with self._lock:
            return {"updated_utc": A.now_utc(), "feeder_id": self.feeder_id, "counts": dict(self.counts),
                    "alerts_emitted": len(self.bus.emitted), "errors": list(self.errors),
                    "thermal": self.thermal.snapshot(),
                    "consumers": list(self.consumers.values()),
                    "lv": {"last_gasp_pushes": self.lv.n_last_gasp, "first_breath_pushes": self.lv.n_first_breath,
                           "incidents": self.lv.n_incidents},
                    "notes": ["unreachable = meters the latest bulk read could not reach (unknown, not energised)"]}

    def _write_state(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._t_state < self.state_every_s:
            return
        self._t_state = now
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state(), separators=(",", ":"), allow_nan=False), encoding="utf-8")
        # On Windows os.replace fails while a reader (the stub) holds the target open: retry briefly, and if it still
        # fails skip this write (the next one is a second away).  It is a file-system race, not an engine error.
        for attempt in range(5):
            try:
                os.replace(tmp, self.state_path)
                return
            except PermissionError:
                time.sleep(0.02 * (attempt + 1))
