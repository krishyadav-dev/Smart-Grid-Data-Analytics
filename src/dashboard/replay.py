"""Replay of a recorded live day: incidents open from the Layer 3 engines' own alerts.

Input is the alert file of the dataset-v2 Phase 5 live run (``results/final/phase5/live/alerts.jsonl``: one simulated
day, 2024-10-25, through meters, gateway, MQTT, listener and the live runner).  Each fault (its ``detected`` and
``classified`` alerts, plus the feeder-wide LV alert of the consumer meters' Last Gasp storm) becomes one HT
incident; each located LV outage becomes one LT incident.  Nothing else is read: no truth, no scenario, no labels
(``src/dashboard_stub/INTERFACE.md`` rule 1 on the dataset-v2 branch; ``tests/dashboard/test_replay_api.py`` checks
this module names no such file).  The scorecard shown after the replay is a result file written by
``scripts/score_replay.py``.

The clock is lazy: simulated time follows the wall clock (``speed`` x), and alerts are released whenever the API
is asked (``advance``), so there is no background thread.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .ops import IncidentStore, OpsError

# simulated seconds per wall second: real time up to one hour per second
SPEEDS = (1, 10, 30, 60, 300, 900, 3600)
FEEDER_LV_MATCH_S = 60.0          # a feeder-wide LV alert within a minute of a fault onset belongs to that fault
LEAD_S = 120.0                    # "next event" jumps to two simulated minutes before it


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(str(s).replace(" ", "T")).replace(tzinfo=None)


def read_alerts(path: Path) -> list[dict]:
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:            # a half-written last line is ignored
            continue
    return out


def build_events(alerts: list[dict]) -> list[dict]:
    """Physical events in time order: ``{t, kind: fault|lv, ...}``."""
    faults: dict[str, dict] = {}
    lv, feeder_lv = [], []
    for a in alerts:
        if a.get("kind") == "fault":
            f = faults.setdefault(a["alert_id"], {"kind": "fault", "alert_id": a["alert_id"]})
            f[a["stage"]] = a
        elif a.get("kind") == "lv_outage":
            (feeder_lv if a["detail"].get("level") == "feeder" else lv).append(a)
    events = []
    for f in faults.values():
        onset = _ts((f.get("detected") or f.get("classified"))["t_sim"])
        near = [x for x in feeder_lv if abs((_ts(x["t_sim"]) - onset).total_seconds()) <= FEEDER_LV_MATCH_S]
        if near:
            f["feeder_lv"] = near[0]
            feeder_lv.remove(near[0])
        f["t"] = onset
        f["title"] = (f.get("classified") or f.get("detected"))["title"]
        events.append(f)
    for a in lv:
        events.append({"kind": "lv", "alert": a, "alert_id": a["alert_id"], "title": a["title"],
                       "t": _ts(a["detail"].get("t_decision") or a["t_sim"])})
    events.sort(key=lambda e: e["t"])
    return events


class Replay:
    def __init__(self, alerts_path: Path, score_dir: Path, store: IncidentStore):
        self.alerts_path = Path(alerts_path)
        self.score_dir = Path(score_dir)
        self.store = store
        self._lock = threading.RLock()
        self._events: Optional[list[dict]] = None
        self.status = "idle"                    # idle | playing | paused | ended
        self.speed = 60                         # a minute per second: calm enough to follow
        self._sim0: Optional[datetime] = None   # simulated time at the wall anchor
        self._wall0 = 0.0
        self._done = 0                          # events released so far
        self._released: list[dict] = []
        # the clock is not persisted: a restart ends any replay, so its incidents close too
        self.store.close_replay()

    # ---- data
    @property
    def events(self) -> list[dict]:
        if self._events is None:
            self._events = build_events(read_alerts(self.alerts_path))
        return self._events

    @property
    def available(self) -> bool:
        return bool(self.events)

    @property
    def date(self) -> Optional[str]:
        return self.events[0]["t"].strftime("%Y-%m-%d") if self.events else None

    def _day(self) -> tuple[datetime, datetime]:
        d0 = self.events[0]["t"].replace(hour=0, minute=0, second=0, microsecond=0)
        return d0, d0 + timedelta(days=1)

    # ---- clock
    def _sim_now(self) -> Optional[datetime]:
        if self._sim0 is None:
            return None
        if self.status != "playing":
            return self._sim0
        return self._sim0 + timedelta(seconds=(time.monotonic() - self._wall0) * self.speed)

    def _set(self, sim: datetime) -> None:
        self._sim0, self._wall0 = sim, time.monotonic()

    def advance(self) -> None:
        with self._lock:
            now = self._sim_now()
            if now is None or self.status in ("idle",):
                return
            _, end = self._day()
            while self._done < len(self.events) and self.events[self._done]["t"] <= now:
                ev = self.events[self._done]
                inc = self.store.ingest_fault(ev) if ev["kind"] == "fault" else self.store.ingest_lv(ev["alert"])
                self._released.append({"t": ev["t"].isoformat(timespec="seconds"), "kind": ev["kind"],
                                       "title": ev["title"], "incident_id": inc["id"], "number": inc["number"]})
                self._done += 1
            if self.status == "playing" and now >= end:
                self._set(end - timedelta(seconds=1))   # the day ends at 23:59:59, not on the next day
                self.status = "ended"

    # ---- control
    def control(self, action: str, speed: Optional[int] = None) -> dict:
        if not self.available:
            raise OpsError(f"no recorded run at {self.alerts_path}")
        with self._lock:
            self.advance()
            if speed is not None:
                if speed not in SPEEDS:
                    raise OpsError(f"speed must be one of {SPEEDS}")
                if self.status == "playing":
                    self._set(self._sim_now())
                self.speed = speed
            if action == "start":
                self.store.close_replay()
                self._done, self._released = 0, []
                self._set(self._day()[0])
                self.status = "playing"
            elif action == "pause" and self.status == "playing":
                self._set(self._sim_now())
                self.status = "paused"
            elif action == "resume" and self.status == "paused":
                self._set(self._sim0)
                self.status = "playing"
            elif action == "next":
                if self.status in ("playing", "paused") and self._done < len(self.events):
                    t_ev = self.events[self._done]["t"]
                    lead = t_ev - timedelta(seconds=LEAD_S)
                    # first press: two minutes before the event; pressed again inside that window: the event itself
                    self._set(lead if lead > self._sim_now() else t_ev)
            elif action == "stop":
                self.store.close_replay()
                self.status, self._sim0, self._done, self._released = "idle", None, 0, []
            elif action not in ("speed",):
                if action not in ("pause", "resume"):
                    raise OpsError(f"unknown replay action {action!r}")
            self.advance()
            return self.state()

    def state(self) -> dict:
        with self._lock:
            self.advance()
            now = self._sim_now()
            d0, d1 = self._day() if self.available else (None, None)
            progress = ((now - d0).total_seconds() / 86400.0) if (now and d0) else 0.0
            return {
                "available": self.available, "status": self.status, "speed": self.speed, "speeds": list(SPEEDS),
                "date": self.date, "sim_time": now.isoformat(timespec="seconds") if now else None,
                "progress": round(min(1.0, max(0.0, progress)), 5),
                "released": list(self._released),
                "remaining": len(self.events) - self._done if self.status != "idle" else None,
                "has_score": (self.score_dir / f"score_{self.date}.json").exists() if self.date else False,
                "source": "Recorded live run of dataset v2 (Phase 5): meters -> gateway -> MQTT -> listener -> "
                          "Layer 3 live runner",
            }

    def score(self) -> dict:
        p = self.score_dir / f"score_{self.date}.json"
        if not self.date or not p.exists():
            raise FileNotFoundError(f"{p} missing: run python scripts/score_replay.py")
        return json.loads(p.read_text(encoding="utf-8"))
