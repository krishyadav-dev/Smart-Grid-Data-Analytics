"""Live mode: the dashboard attached to the running pipeline.

The Layer 3 live runner (``src/analytics/live_alerts.py``) reads the validated meter stream and writes two files
into one directory while it runs:

- ``alerts.jsonl``: one alert per line, appended as each fault or LV outage is found;
- ``live_state.json``: counters and the hot-spot state, replaced about once a second.

:class:`LiveFeed` follows both.  Every new alert opens an incident in the operations view the moment it is written,
through the same path the replay uses (``IncidentStore.ingest_fault`` / ``ingest_lv``), tagged ``source = "live"``.
If the Layer 2 listener's address is known, its health and counters are read too (meters reporting, messages
accepted and rejected, latency).  Nothing here starts a process: ``scripts/run_live.py`` starts the pipeline.

Like the replay, this reads the engines' output only: no label, truth file or scenario.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .ops import IncidentStore
from .replay import FEEDER_LV_MATCH_S, _ts

FRESH_S = 15.0                    # the runner rewrites its state every second: older than this means it stopped
CLASSIFY_WAIT_S = 30.0            # a fault whose type and zone never arrive is opened with what there is
LISTENER_TTL_S = 2.0


def _age_s(utc_iso: Optional[str]) -> Optional[float]:
    if not utc_iso:
        return None
    try:
        t = datetime.fromisoformat(str(utc_iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - t).total_seconds()


class LiveFeed:
    def __init__(self, live_dir: Path, store: IncidentStore, listener_url: Optional[str] = None):
        self.dir = Path(live_dir)
        self.alerts_path = self.dir / "alerts.jsonl"
        self.state_path = self.dir / "live_state.json"
        self.store = store
        self.listener_url = (listener_url or "").rstrip("/") or None
        self._lock = threading.RLock()
        self._tail = b""
        self._faults: dict[str, dict] = {}       # alert_id -> {detected, classified, feeder_lv, t_first, incident_id}
        self._feeder_lv: list[dict] = []         # feeder-wide LV alerts waiting for their fault
        self._recent: list[dict] = []            # the last alerts, newest first, for the panel
        self._n_alerts = 0
        self._listener: tuple[float, Optional[dict]] = (0.0, None)
        # alerts written before the dashboard started belong to a finished run, unless the runner is still going
        self._offset = 0 if self.running() else (self.alerts_path.stat().st_size if self.alerts_path.exists() else 0)

    # ---- the runner's state file
    def _state(self) -> Optional[dict]:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):               # absent, or caught between two writes
            return None

    def running(self) -> bool:
        s = self._state()
        a = _age_s(s.get("updated_utc")) if s else None
        return a is not None and a < FRESH_S

    # ---- alerts
    def advance(self) -> None:
        """Read the alerts written since the last call and open their incidents."""
        with self._lock:
            try:
                size = self.alerts_path.stat().st_size
            except OSError:
                return
            if size < self._offset:                 # the file was started again: a new run
                self._offset, self._tail = 0, b""
                self._faults.clear()
                self._feeder_lv.clear()
            if size > self._offset:
                with self.alerts_path.open("rb") as fh:
                    fh.seek(self._offset)
                    chunk = fh.read()
                self._offset += len(chunk)
                lines = (self._tail + chunk).split(b"\n")
                self._tail = lines.pop()            # a half-written last line waits for its end
                for line in lines:
                    if not line.strip():
                        continue
                    try:
                        self._on_alert(json.loads(line))
                    except (ValueError, KeyError, TypeError):
                        continue                    # one bad line never stops the feed
            self._flush_waiting()

    def _on_alert(self, a: dict) -> None:
        self._n_alerts += 1
        self._recent.insert(0, {"alert_id": a.get("alert_id"), "kind": a.get("kind"), "stage": a.get("stage"),
                                "title": a.get("title"), "t_sim": a.get("t_sim"), "t_alert_utc": a.get("t_alert_utc"),
                                "severity": a.get("severity")})
        del self._recent[20:]
        kind = a.get("kind")
        if kind == "fault":
            f = self._faults.setdefault(a["alert_id"], {"kind": "fault", "alert_id": a["alert_id"],
                                                        "t_first": time.monotonic(), "incident_id": None})
            f[a["stage"]] = a
            if a["stage"] == "classified" and f["incident_id"] is None:
                self._open_fault(f)
        elif kind == "lv_outage":
            if a["detail"].get("level") == "feeder":
                if not self._attach_feeder_lv(a):
                    self._feeder_lv.append(a)
            elif not self.store.has_alert(a["alert_id"]):
                self.store.ingest_lv(a, source="live")
        # hotspot alerts stay in the recent list; the thermal view shows the temperatures

    def _open_fault(self, f: dict) -> None:
        onset = _ts((f.get("detected") or f.get("classified"))["t_sim"])
        near = [x for x in self._feeder_lv if abs((_ts(x["t_sim"]) - onset).total_seconds()) <= FEEDER_LV_MATCH_S]
        if near:
            f["feeder_lv"] = near[0]
            self._feeder_lv.remove(near[0])
        if not self.store.has_alert(f["alert_id"]):
            f["incident_id"] = self.store.ingest_fault(f, source="live")["id"]

    def _attach_feeder_lv(self, a: dict) -> bool:
        """A feeder-wide LV alert that arrives after its fault's incident is open: add it to that incident's log."""
        t = _ts(a["t_sim"])
        for f in self._faults.values():
            if f["incident_id"] and "feeder_lv" not in f:
                onset = _ts((f.get("detected") or f.get("classified"))["t_sim"])
                if abs((t - onset).total_seconds()) <= FEEDER_LV_MATCH_S:
                    f["feeder_lv"] = a
                    d = a["detail"]
                    self.store.note(f["incident_id"], f"{d.get('n_last_gasp', 0):,} consumer meters sent a power-fail "
                                    "alarm: feeder-wide outage, confirmed by the LV outage engine.",
                                    d.get("t_decision") or a["t_sim"])
                    return True
        return False

    def _flush_waiting(self) -> None:
        now = time.monotonic()
        for f in self._faults.values():
            if f["incident_id"] is None and "classified" not in f and now - f["t_first"] > CLASSIFY_WAIT_S:
                self._open_fault(f)

    # ---- the listener (optional)
    def _listener_info(self) -> Optional[dict]:
        if not self.listener_url:
            return None
        t, cached = self._listener
        if time.monotonic() - t < LISTENER_TTL_S:
            return cached
        info: Optional[dict] = None
        try:
            import httpx
            with httpx.Client(timeout=0.8) as c:
                h = c.get(f"{self.listener_url}/health").json()
                st = c.get(f"{self.listener_url}/api/v1/stats").json()
                ms = [m for m in c.get(f"{self.listener_url}/api/v1/meters").json() if m.get("role") != "bus_virtual"]
            lat = (st.get("latency_ms") or {}).get("total") or {}
            info = {"ok": bool(h.get("ok")), "broker_connected": bool(h.get("broker_connected")),
                    "received": st.get("received"), "accepted": st.get("accepted"), "rejected": st.get("rejected"),
                    "dlq": st.get("dlq_published"), "latency_ms": {"p50": lat.get("p50"), "p95": lat.get("p95")},
                    "meters": len(ms), "meters_reporting": sum(1 for m in ms if (m.get("messages") or 0) > 0),
                    "last_t_sim": max((str(m.get("last_t_sim") or "") for m in ms), default="") or None}
        except Exception:                           # noqa: BLE001 - the listener is optional
            info = None
        self._listener = (time.monotonic(), info)
        return info

    # ---- what the page shows
    def status(self) -> dict:
        with self._lock:
            self.advance()
            s = self._state()
            age = _age_s(s.get("updated_utc")) if s else None
            running = age is not None and age < FRESH_S
            out: dict = {
                "attached": s is not None, "running": running,
                "state_age_s": None if age is None else round(age, 1),
                "live_dir": str(self.dir), "listener_url": self.listener_url,
                "alerts_read": self._n_alerts, "recent": list(self._recent),
                "how_to_start": "python scripts/run_live.py",
                "source": "Live pipeline: simulated meters -> gateway -> MQTT -> listener (validation) -> "
                          "Layer 3 live runner -> this dashboard",
            }
            if s:
                th = s.get("thermal") or {}
                hot = [x for x in (th.get("theta_h_c") or []) if x is not None]
                cons = s.get("consumers") or []
                out.update({
                    "counts": s.get("counts") or {}, "alerts_emitted": s.get("alerts_emitted"),
                    "errors": len(s.get("errors") or []), "lv": s.get("lv") or {},
                    "sim_time": th.get("t_sim"), "ambient_c": th.get("ambient_c"),
                    "hotspot_max_c": round(max(hot), 1) if hot else None,
                    "consumers": {"meters": sum(c.get("meters") or 0 for c in cons),
                                  "reporting": sum(c.get("reporting") or 0 for c in cons),
                                  "unreachable": sum(c.get("unreachable") or 0 for c in cons)} if cons else None,
                })
            out["listener"] = self._listener_info() if running else None
            return out


__all__ = ["LiveFeed"]
