"""Operations dashboard: the network as field staff see it, and fault incidents.

Two parts.

* :func:`network` - the map layers that the operator and technician views draw
  on top of ``config/geo_layout.geojson``: LT (433 V) distributors and poles
  inside every DT's service area, HT poles along the 11 kV lines, and the
  feeder breaker plus one sectionalising switch at the entry of every
  fault-location zone (config/zones.yaml).  Like the layout itself, these are
  an *illustrative* placement, not surveyed assets.

* :class:`IncidentStore` - a fault incident from trigger to closure.  A trigger
  runs :func:`trigger.simulate` (relay, meter bursts, Layer 3 fault engine) for
  a field *cause* (tree branch, bird, conductor clash, ...); the incident then
  carries only what an operator would know - breaker state and the engine's
  zone and type - plus the recommended next step.  Operator actions: one
  remote reclose, isolate the zone, dispatch a crew, restore.  Technician
  actions: accept, arrive, before/after photos, report fixed.  Whether a
  reclose holds is the cause's own property (temporary or permanent), kept in
  ``sim`` beside the ground truth of the simulation.

State is kept in memory and written to ``<ops_dir>/incidents.json``; photos are
files in ``<ops_dir>/photos``.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import threading
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

from . import geo

IST = timezone(timedelta(hours=5, minutes=30))
EARTH_R = 6_371_008.8
MAX_PHOTO_BYTES = 8 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
# Before/after crew photos: the upload API stays, but reporting a job fixed does not
# require them while the dashboard does not show photos (owner decision, 2026-12-10).
REQUIRE_PHOTOS = False


class OpsError(ValueError):
    """Bad request: unknown cause, wrong state for the action, bad photo."""


class NotFound(KeyError):
    pass


# --------------------------------------------------------------------------- causes

# What the field calls a fault, mapped to the simulator's fault.  ``temporary``:
# the cause goes away by itself once the breaker opens (the branch falls clear, the
# bird is gone, the wind drops), so one reclose holds.
CAUSES: dict[str, dict] = {
    "tree": {"label": "Tree branch touching the line", "ftype": "SLG", "phases": "a", "rf_ohm": 5.0,
             "temporary": True},
    "bird": {"label": "Bird or animal on the line", "ftype": "SLG", "phases": "b", "rf_ohm": 2.0,
             "temporary": True},
    "clash": {"label": "Wires clashing in strong wind", "ftype": "LL", "phases": "ab", "rf_ohm": None,
              "temporary": True},
    "insulator": {"label": "Cracked insulator", "ftype": "SLG", "phases": "c", "rf_ohm": 2.0,
                  "temporary": False},
    "conductor": {"label": "Broken wire on the ground", "ftype": "SLG", "phases": "a", "rf_ohm": 20.0,
                  "temporary": False},
    "vehicle": {"label": "Vehicle hit a pole", "ftype": "LLG", "phases": "bc", "rf_ohm": 0.0,
                "temporary": False},
    "equipment": {"label": "Equipment burnt out (3-phase short)", "ftype": "3PH", "phases": "abc", "rf_ohm": 0.0,
                  "temporary": False},
    # LT (433 V) side, dataset-v2 LV overlay: the fuse (or the DT) operates, the 11 kV
    # breaker does not.  Located from consumer Last Gasp and the GIS, not by the fault engine.
    "lt_fuse": {"label": "Fuse blown on an LT circuit", "level": "circuit", "temporary": False},
    "pillar_fuse": {"label": "Pillar incomer fuse blown", "level": "incomer", "temporary": False},
    "dt_failure": {"label": "Distribution transformer failed", "level": "dt", "temporary": False},
}
for _c in CAUSES.values():
    _c.setdefault("level", "feeder")

FTYPE_PLAIN = {
    "SLG": "One wire to ground",
    "LL": "Two wires touching",
    "LLG": "Two wires to ground",
    "3PH": "All three wires shorted",
}
HEAVY = {"LLG", "3PH"}                                 # never reclosed onto: damage likely

TEAMS = {
    "main": {"name": "Main line crew", "base": "66/11 kV substation", "eta_min": 40,
             "role": "HT line gang with ladder truck - main line, heavy damage, pole or equipment work"},
    "local": {"name": "Local area team", "base": "Area office", "eta_min": 15,
              "role": "Area lineman - branch lines, transformer fuses, patrols"},
}

DISPATCH_RULES = [
    {"id": "remote", "title": "Clear it from the dashboard",
     "when": "One-wire or two-wire fault, first trip of the day, and nobody has reported a wire down. "
             "These are usually temporary (a branch, a bird, wires clashing in wind): one remote reclose clears them."},
    {"id": "local", "title": "Send the local area team",
     "when": "An LT fuse has blown (one circuit or one pillar is dark), or the fault is on a branch line "
             "(zones B-G) and the reclose tripped again. Isolate the 11 kV section first so everyone else "
             "gets power back. LT fuses cannot be reset from the dashboard."},
    {"id": "main", "title": "Send the main line crew",
     "when": "The fault is on the main line (zone A), a distribution transformer has failed, or it is a "
             "two-wires-to-ground or three-wire fault (heavy damage likely: broken pole, burnt equipment). "
             "Do not reclose - send the crew."},
]

REMOTE_CLEAR_STEPS = [
    "Check that no one has reported sparks, fire or a wire on the ground in the area.",
    "Press \"Try remote reclose\". The breaker closes once.",
    "If it stays closed, the fault was temporary and power is back. Ask the local team to patrol in daylight.",
    "If it trips again, the fault is still there. Press \"Isolate section\" to give power back to everyone "
    "else, then dispatch a team.",
]


# --------------------------------------------------------------------------- geometry

def _offset(lon: float, lat: float, bearing_deg: float, dist_m: float) -> list[float]:
    br, la1, lo1, d = math.radians(bearing_deg), math.radians(lat), math.radians(lon), dist_m / EARTH_R
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(br))
    lo2 = lo1 + math.atan2(math.sin(br) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return [round(math.degrees(lo2), 7), round(math.degrees(la2), 7)]


def _dist(a, b) -> float:
    lo1, la1, lo2, la2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(h))


def _along(a, b, f: float) -> list[float]:
    return [round(a[0] + (b[0] - a[0]) * f, 7), round(a[1] + (b[1] - a[1]) * f, 7)]


def _bearing(a, b) -> float:
    lo1, la1, lo2, la2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return math.degrees(math.atan2(y, x)) % 360


def _seed(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def _feature(kind: str, geom_type: str, coords, **props) -> dict:
    return {"type": "Feature", "geometry": {"type": geom_type, "coordinates": coords}, "properties": {"kind": kind, **props}}


# --------------------------------------------------------------------------- topology

@lru_cache(maxsize=4)
def _topology(config_dir: Path) -> dict:
    lay = geo.layout(config_dir)
    meta = geo.meta(config_dir)
    parent = dict(meta["feeder_tree"])
    children: dict[str, list[str]] = {}
    for c, p in parent.items():
        children.setdefault(p, []).append(c)
    zones = {z["id"]: z for z in meta["zones"]}
    bus_zone = {b: z["id"] for z in meta["zones"] for b in z["buses"]}
    feats = lay["features"]
    bus_xy = {f["properties"]["bus"]: f["geometry"]["coordinates"] for f in feats if f["properties"]["kind"] == "bus"}
    segs = [f for f in feats if f["properties"]["kind"] == "segment"]
    dts = [f for f in feats if f["properties"]["kind"] == "dt"]
    areas = {f["properties"]["load_id"]: f for f in feats if f["properties"]["kind"] == "service_area"}

    def root(zid: str) -> str:
        bs = zones[zid]["buses"]
        return next(b for b in bs if parent.get(b) not in bs)

    return {"layout": lay, "parent": parent, "children": children, "zones": zones, "bus_zone": bus_zone,
            "bus_xy": bus_xy, "segs": segs, "dts": dts, "areas": areas,
            "zone_root": {z: root(z) for z in zones}}


def _subtree(t: dict, bus: str) -> set[str]:
    out, stack = set(), [bus]
    while stack:
        b = stack.pop()
        if b in out:
            continue
        out.add(b)
        stack.extend(t["children"].get(b, []))
    return out


def _switch_id(zid: str) -> str:
    return "CB-1" if zid == "A" else f"SW-{zid}"


@lru_cache(maxsize=4)
def network(config_dir: Path) -> dict:
    """Derived map layers (FeatureCollection) plus zone and DT summaries."""
    t = _topology(config_dir)
    feats: list[dict] = []

    # HT poles every ~80 m along the 11 kV lines
    for s in t["segs"]:
        q = s["properties"]
        if q["element"] != "line":
            continue
        a, b = s["geometry"]["coordinates"][0], s["geometry"]["coordinates"][-1]
        n = max(1, int(_dist(a, b) // 80))
        for k in range(1, n):
            feats.append(_feature("ht_pole", "Point", _along(a, b, k / n), segment=q["segment"], zone=q["zone"]))

    # breaker at the substation, a switch at every other zone's entry
    for zid in t["zones"]:
        r = t["zone_root"][zid]
        if zid == "A":
            xy = t["bus_xy"]["650"]
            feats.append(_feature("switch", "Point", xy, switch_id="CB-1", zone="A", device="Feeder breaker",
                                  label="Feeder breaker CB-1"))
            continue
        p = t["parent"][r]
        xy = _along(t["bus_xy"][p], t["bus_xy"][r], 0.18)
        feats.append(_feature("switch", "Point", xy, switch_id=_switch_id(zid), zone=zid, device="Sectionaliser",
                              label=f"Sectionaliser {_switch_id(zid)}", from_bus=p, to_bus=r))

    # LT network from the dataset-v2 utility GIS (config/lv_devices_v2.csv, lv_gis_v2.csv):
    # DT -> feeder pillar(s) -> incomer -> outgoing circuits -> consumer meters.  The
    # GIS has no coordinates: pillars sit next to their DT and circuits fan out into
    # the DT's service area, one consumer point per meter along its circuit.
    lv = _lv(config_dir)
    dts_out = []
    for d in t["dts"]:
        q = d["properties"]
        c = d["geometry"]["coordinates"]
        lid = q["load_id"]
        area = t["areas"].get(lid)
        radius = _dist(c, area["geometry"]["coordinates"][0][0]) if area else 250.0
        rng = random.Random(_seed(lid))
        rot = rng.uniform(0, 360)
        pillars = lv["pillars_of"].get(lid, [])
        for pi, pid in enumerate(pillars):
            pb = rot + 360 * pi / max(1, len(pillars))
            pxy = _offset(c[0], c[1], pb, 45 if len(pillars) == 1 else 70)
            pq = lv["pillar"][pid]
            feats.append(_feature("lt_cable", "LineString", [c, pxy], load_id=lid, pillar=pid, zone=q["zone"]))
            feats.append(_feature("pillar", "Point", pxy, pillar=pid, name=_short(pid), load_id=lid, zone=q["zone"],
                                  bus=q["bus"], pillar_type=pq["type"], incomers=pq["incomers"],
                                  circuits=len(pq["circuits"]), consumers=pq["consumers"]))
            circs = pq["circuits"]
            fan = 330.0 if len(pillars) == 1 else 150.0
            for ci, cid in enumerate(circs):
                cq = lv["device"][cid]
                br = pb + (ci + 0.5) * fan / len(circs) - fan / 2 + rng.uniform(-6, 6)
                n = cq["consumers"]
                length = min(0.95 * radius, 80 + 24 * math.sqrt(max(n, 1)))
                mid = _offset(pxy[0], pxy[1], br, length * 0.5)
                end = _offset(mid[0], mid[1], br + rng.uniform(-25, 25), length * 0.5)
                feats.append(_feature("lt_line", "LineString", [pxy, mid, end], circuit=cid, name=_short(cid),
                                      incomer=cq["incomer"], pillar=pid, load_id=lid, bus=q["bus"], zone=q["zone"],
                                      rating_a=cq["rating_a"], consumers=n))
                for a, b in ((pxy, mid), (mid, end)):
                    k = max(1, int(_dist(a, b) // 40))
                    for j in range(1, k + 1):
                        feats.append(_feature("lt_pole", "Point", _along(a, b, j / k), load_id=lid, circuit=cid))
                meters = lv["meters_of"].get(cid, [])
                for mi, mid_ in enumerate(meters):
                    f_at = (mi + 1) / (len(meters) + 1)
                    a, b, ff = (pxy, mid, f_at * 2) if f_at < 0.5 else (mid, end, f_at * 2 - 1)
                    base = _along(a, b, ff)
                    side = 90 if mi % 2 == 0 else -90
                    seg_br = _bearing(a, b)
                    xy = _offset(base[0], base[1], seg_br + side, 9 + 7 * rng.random())
                    feats.append(_feature("consumer", "Point", xy, meter_id=mid_, circuit=cid, load_id=lid))
        dts_out.append({"load_id": lid, "name": _dt_name(lid), "bus": q["bus"], "zone": q["zone"],
                        "meter_id": q["meter_id"], "rating_kva": q["rating_kva"],
                        "consumers": lv["consumers_of_dt"].get(lid, 0), "pillars": [_short(p) for p in pillars],
                        "circuits": sum(len(lv["pillar"][p]["circuits"]) for p in pillars), "lnglat": c})

    zones_out = []
    for zid, z in t["zones"].items():
        sub = _subtree(t, t["zone_root"][zid])
        own = [d for d in dts_out if d["zone"] == zid]
        down = [d for d in dts_out if d["bus"] in sub]
        zones_out.append({"id": zid, "name": z["name"], "buses": z["buses"], "switch_id": _switch_id(zid),
                          "dts": [d["load_id"] for d in own], "consumers": sum(d["consumers"] for d in own),
                          "kva": sum(d["rating_kva"] for d in own),
                          "downstream_dts": [d["load_id"] for d in down],
                          "downstream_consumers": sum(d["consumers"] for d in down)})
    return {"type": "FeatureCollection", "features": feats, "zones": zones_out, "dts": dts_out,
            "teams": TEAMS, "dispatch_rules": DISPATCH_RULES, "remote_clear_steps": REMOTE_CLEAR_STEPS,
            "causes": [{"id": k, "label": v["label"], "level": v["level"],
                        "network": "HT 11 kV" if v["level"] == "feeder" else "LT 433 V",
                        "temporary_hint": v["temporary"]} for k, v in CAUSES.items()],
            "lv_devices": [{"id": k, "name": _short(k), "kind": v["kind"], "load_id": v["dt"],
                            "consumers": v["consumers"], "rating_a": v["rating_a"]}
                           for k, v in lv["device"].items()],
            "buses": [{"bus": b, "zone": t["bus_zone"].get(b), "lnglat": xy}
                      for b, xy in t["bus_xy"].items() if b != "650"],
            "totals": {"dts": len(dts_out), "consumers": sum(d["consumers"] for d in dts_out),
                       "kva": sum(d["rating_kva"] for d in dts_out),
                       "pillars": len(lv["pillar"]), "circuits": sum(1 for v in lv["device"].values() if v["kind"] == "circuit"),
                       "ht_km": round(sum(s["properties"]["model_length_m"] for s in t["segs"]) / 1000, 1)},
            "data": {"lv_source": "dataset v2 utility GIS (config/lv_devices_v2.csv, config/lv_gis_v2.csv)",
                     "placement": "illustrative: the GIS has no coordinates"},
            "note": t["layout"]["metadata"].get("note", "")}


@lru_cache(maxsize=4)
def _lv(config_dir: Path) -> dict:
    """The dataset-v2 LV GIS: devices (incomers, circuits) and meters per circuit."""
    import csv
    dev_f, gis_f = Path(config_dir) / "lv_devices_v2.csv", Path(config_dir) / "lv_gis_v2.csv"
    if not dev_f.exists() or not gis_f.exists():
        raise FileNotFoundError(f"{dev_f.name} / {gis_f.name} missing: take them from the feat/dataset-v2 branch")
    meters_of: dict[str, list[str]] = {}
    with gis_f.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            meters_of.setdefault(r["circuit"], []).append(r["meter_id"])
    device: dict[str, dict] = {}
    pillar: dict[str, dict] = {}
    pillars_of: dict[str, list[str]] = {}
    with dev_f.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        p = pillar.setdefault(r["pillar"], {"type": r["pillar_type"], "dt": r["dt"], "incomers": 0, "circuits": [],
                                            "consumers": 0})
        if r["pillar"] not in pillars_of.setdefault(r["dt"], []):
            pillars_of[r["dt"]].append(r["pillar"])
        if r["kind"] == "incomer":
            p["incomers"] += 1
            device[r["device"]] = {"kind": "incomer", "dt": r["dt"], "pillar": r["pillar"], "incomer": r["device"],
                                   "rating_a": int(r["rating_a"]), "circuits": [], "consumers": 0}
    for r in rows:
        if r["kind"] != "circuit":
            continue
        n = len(meters_of.get(r["device"], []))
        device[r["device"]] = {"kind": "circuit", "dt": r["dt"], "pillar": r["pillar"], "incomer": r["incomer"],
                               "rating_a": int(r["rating_a"]), "circuits": [r["device"]], "consumers": n}
        device[r["incomer"]]["circuits"].append(r["device"])
        device[r["incomer"]]["consumers"] += n
        pillar[r["pillar"]]["circuits"].append(r["device"])
        pillar[r["pillar"]]["consumers"] += n
    consumers_of_dt: dict[str, int] = {}
    for p in pillar.values():
        consumers_of_dt[p["dt"]] = consumers_of_dt.get(p["dt"], 0) + p["consumers"]
    return {"device": device, "pillar": pillar, "pillars_of": pillars_of, "meters_of": meters_of,
            "consumers_of_dt": consumers_of_dt}


def _short(dev: str) -> str:
    """dt_675_1/P2/S1/C3 -> 'DT 675-1 · P2 · C3'."""
    parts = dev.split("/")
    out = [_dt_name(parts[0])] + [x for x in parts[1:] if x != "S1"]
    return " · ".join(out)


def _dt_name(load_id: str) -> str:
    _, bus, k = load_id.split("_")
    return f"DT {bus}-{k}"


# --------------------------------------------------------------------------- incidents

def _now() -> datetime:
    return datetime.now(IST)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def sim_time(now: Optional[datetime] = None) -> str:
    """The simulated year is 2024: the same IST wall time, one 2024 calendar day."""
    n = (now or _now()).astimezone(IST)
    day = min(n.day, 28) if n.month == 2 else n.day
    return f"2024-{n.month:02d}-{day:02d}T{n.hour:02d}:{n.minute:02d}:00"


class IncidentStore:
    """Fault incidents, thread-safe, persisted to ``ops_dir/incidents.json``."""

    def __init__(self, ops_dir: Path, config_dir: Path, results_dir: Path,
                 simulate: Optional[Callable[..., dict]] = None):
        self.dir = Path(ops_dir)
        self.photos = self.dir / "photos"
        self.config_dir, self.results_dir = Path(config_dir), Path(results_dir)
        self._simulate = simulate
        self._lock = threading.RLock()
        self._items: dict[str, dict] = {}
        f = self.dir / "incidents.json"
        if f.exists():
            try:
                self._items = {i["id"]: i for i in json.loads(f.read_text(encoding="utf-8"))}
            except (ValueError, KeyError, TypeError):
                self._items = {}

    # ---- persistence
    def _save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / "incidents.json.tmp"
        tmp.write_text(json.dumps(list(self._items.values()), indent=1), encoding="utf-8")
        tmp.replace(self.dir / "incidents.json")

    def _sim(self, **kw) -> dict:
        if self._simulate is not None:
            return self._simulate(**kw)
        from . import trigger
        return trigger.simulate(self.config_dir, self.results_dir, kw["bus"], kw["ftype"], kw["phases"],
                                kw["rf_ohm"], kw["when"])

    # ---- reads
    def list(self, active_only: bool = False) -> list[dict]:
        with self._lock:
            items = sorted(self._items.values(), key=lambda i: i["created_at"], reverse=True)
            out = [self._view(i) for i in items]
        return [i for i in out if i["open"]] if active_only else out

    def get(self, iid: str) -> dict:
        with self._lock:
            return self._view(self._get(iid))

    def _get(self, iid: str) -> dict:
        if iid not in self._items:
            raise NotFound(iid)
        return self._items[iid]

    # ---- trigger
    def trigger(self, cause: str, bus: Optional[str] = None, when: Optional[str] = None,
                device: Optional[str] = None) -> dict:
        if cause not in CAUSES:
            raise OpsError(f"unknown cause {cause!r} ({', '.join(CAUSES)})")
        if CAUSES[cause]["level"] != "feeder":
            return self._trigger_lv(cause, bus, device)
        t = _topology(self.config_dir)
        buses = sorted(b for b in t["bus_xy"] if b != "650")
        if bus is None or bus == "":
            bus = random.choice(buses)
        if bus not in buses:
            raise OpsError(f"bus {bus} is not on the feeder ({', '.join(buses)})")
        with self._lock:
            if any(i["open"] and i["status"] != "cleared_remote" and self._view(i)["breaker"] == "open"
                   for i in self._items.values()):
                raise OpsError("the feeder breaker is already open for another fault: restore it first")
        c = CAUSES[cause]
        when = when or sim_time()
        d = self._sim(bus=bus, ftype=c["ftype"], phases=c["phases"], rf_ohm=c["rf_ohm"], when=when)
        e, tr = d["engine"], d["truth"]
        now = _now()
        inc = {
            "id": uuid.uuid4().hex[:8],
            "level": "feeder",
            "device": None,
            "number": self._next_number(),
            "created_at": _iso(now),
            "status": "tripped" if tr["cleared"] else "alarm",
            "open": True,
            "tripped": bool(tr["cleared"]),
            "detected": bool(e.get("detected")),
            "zone": e.get("zone") if e.get("detected") else None,
            "ftype": e.get("ftype") if e.get("detected") else None,
            "clearing_ms": e.get("clearing_ms"),
            "i_fault_a": e.get("i_head_max_a"),
            "recloses": 0,
            "reclose_held": None,
            "isolated": False,
            "breaker_closed": not tr["cleared"],
            "crew": None,
            "photos": {"before": [], "after": []},
            "fix_note": None,
            "timeline": [],
            "sim": {"cause": cause, "cause_label": c["label"], "temporary": c["temporary"], "true_bus": bus,
                    "true_zone": tr["zone"], "true_ftype": tr["ftype"], "time": d["input"]["time"],
                    "zone_ok": e.get("zone_ok"), "type_ok": e.get("type_ok")},
        }
        z = inc["zone"]
        where = f"zone {z} ({t['zones'][z]['name']})" if z else "an unknown section"
        if inc["tripped"]:
            self._log(inc, "System", f"Feeder breaker CB-1 tripped in {fmt_ms(inc['clearing_ms'])}. "
                                     f"Meters place the fault in {where}: {FTYPE_PLAIN.get(inc['ftype'], 'type unknown')}.")
        else:
            self._log(inc, "System", f"Fault alarm in {where}; the breaker did not trip. "
                                     "The line may still be live - treat as a possible wire down.")
        with self._lock:
            self._items[inc["id"]] = inc
            self._save()
            return self._view(inc)

    def _trigger_lv(self, cause: str, bus: Optional[str], device: Optional[str]) -> dict:
        c = CAUSES[cause]
        lv = _lv(self.config_dir)
        t = _topology(self.config_dir)
        dt_bus = {d["properties"]["load_id"]: d["properties"]["bus"] for d in t["dts"]}
        if c["level"] == "dt":
            pool = sorted(dt_bus)
        else:
            pool = sorted(k for k, v in lv["device"].items() if v["kind"] == c["level"] and v["consumers"] > 0)
        dt_of = (lambda x: x) if c["level"] == "dt" else (lambda x: lv["device"][x]["dt"])
        if device:
            if device not in pool:
                raise OpsError(f"{device} is not a {c['level']} of the GIS")
        else:
            cands = [x for x in pool if not bus or dt_bus[dt_of(x)] == bus]
            if not cands:
                raise OpsError(f"no {c['level']} at bus {bus}")
            device = random.choice(cands)
        dt = dt_of(device)
        zone = t["bus_zone"][dt_bus[dt]]
        inc = {
            "id": uuid.uuid4().hex[:8], "level": c["level"], "device": device, "number": self._next_number(),
            "created_at": _iso(_now()), "status": "outage", "open": True, "tripped": False, "detected": True,
            "zone": zone, "ftype": None, "clearing_ms": None, "i_fault_a": None, "recloses": 0,
            "reclose_held": None, "isolated": False, "breaker_closed": True, "crew": None,
            "photos": {"before": [], "after": []}, "fix_note": None, "timeline": [],
            "sim": {"cause": cause, "cause_label": c["label"], "temporary": False, "true_device": device,
                    "true_zone": zone, "time": sim_time()},
        }
        n = self._lv_consumers(inc)
        what = {"circuit": f"LT circuit {_short(device)}", "incomer": f"pillar incomer {_short(device)}",
                "dt": f"transformer {_dt_name(device)}"}[c["level"]]
        self._log(inc, "System", f"{n} smart meters sent a power-fail (Last Gasp) alarm. Located from the GIS: "
                                 f"{what}. The 11 kV feeder is healthy.")
        with self._lock:
            self._items[inc["id"]] = inc
            self._save()
            return self._view(inc)

    # ---- replay: incidents opened by the Layer 3 engines' own alerts (src/dashboard/replay.py)
    def ingest_fault(self, ev: dict) -> dict:
        """One fault of the recorded run: its `detected` and `classified` alerts and the feeder-wide LV alert."""
        det, cls, flv = ev.get("detected") or {}, ev.get("classified") or {}, ev.get("feeder_lv")
        d = cls.get("detail", {})
        onset = (det or cls)["t_sim"]
        tripped = d.get("clearing_ms") is not None
        inc = self._replay_base(level="feeder", device=None, zone=d.get("zone"), onset=onset,
                                alert_ids=[ev["alert_id"]] + ([flv["alert_id"]] if flv else []))
        inc.update({"status": "tripped" if tripped else "alarm", "tripped": tripped, "breaker_closed": not tripped,
                    "detected": True, "ftype": d.get("ftype"), "clearing_ms": d.get("clearing_ms"),
                    "i_fault_a": d.get("i_head_max_a")})
        if det:
            dd = det.get("detail", {})
            lat = dd.get("latency_ms")
            self._log_sim(inc, det["t_sim"], f"Fault detected by meter {dd.get('first_meter', '?')}"
                          + (f" (alarm {lat / 1000:.1f} s after the burst)." if lat is not None else "."))
        if cls:
            self._log_sim(inc, cls["t_sim"], f"Fault engine: {FTYPE_PLAIN.get(d.get('ftype'), 'type unknown')}"
                          f" ({d.get('ftype') or '?'}), zone {d.get('zone') or '?'}"
                          + (f", breaker cleared in {d['clearing_ms'] / 1000:.2f} s." if tripped else "."))
        if flv:
            fd = flv["detail"]
            self._log_sim(inc, fd.get("t_decision") or flv["t_sim"],
                          f"{fd.get('n_last_gasp', 0):,} consumer meters sent a power-fail alarm: feeder-wide outage, "
                          "handed to the fault engine.")
        return self._add(inc)

    def ingest_lv(self, alert: dict) -> dict:
        """One located LV outage of the recorded run (circuit, incomer or DT level)."""
        d = alert["detail"]
        t = _topology(self.config_dir)
        dt = (d.get("dts") or [str(d["device"]).split("/")[0]])[0]
        bus = next(f["properties"]["bus"] for f in t["dts"] if f["properties"]["load_id"] == dt)
        level = d["level"] if d["level"] in ("circuit", "incomer", "dt") else "circuit"
        inc = self._replay_base(level=level, device=dt if level == "dt" else d["device"], zone=t["bus_zone"][bus],
                                onset=alert["t_sim"], alert_ids=[alert["alert_id"]])
        inc.update({"status": "outage", "partial": bool(d.get("partial")), "n_dark": d.get("n_dark_meters"),
                    "caveat": alert.get("caveat")})
        what = {"circuit": "LT circuit", "incomer": "pillar incomer", "dt": "transformer"}[level]
        self._log_sim(inc, alert["t_sim"], f"{d.get('n_last_gasp', 0)} smart meters sent a power-fail alarm.")
        self._log_sim(inc, d.get("t_decision") or alert["t_sim"],
                      f"LV outage engine: {what} {_short(d['device']) if level != 'dt' else _dt_name(dt)}"
                      + (", one phase (the GIS holds no phase, so it is not named)" if d.get("partial") else "")
                      + f"; {d.get('n_dark_meters', 0)} meters dark, located in {d.get('time_to_locate_s', 0):.0f} s.")
        return self._add(inc)

    def _replay_base(self, level, device, zone, onset, alert_ids) -> dict:
        return {
            "id": uuid.uuid4().hex[:8], "number": self._next_number(), "created_at": _iso(_now()),
            "source": "replay", "alert_ids": alert_ids, "level": level, "device": device, "zone": zone,
            "status": "outage", "open": True, "tripped": False, "detected": True, "ftype": None,
            "clearing_ms": None, "i_fault_a": None, "recloses": 0, "reclose_held": None, "isolated": False,
            "breaker_closed": True, "crew": None, "photos": {"before": [], "after": []}, "fix_note": None,
            "timeline": [], "caveat": None,
            # no cause, truth or reclose outcome: a recording carries only what the engines published
            "sim": {"source": "replay", "time": str(onset), "temporary": None},
        }

    def _add(self, inc: dict) -> dict:
        with self._lock:
            self._items[inc["id"]] = inc
            self._save()
            return self._view(inc)

    @staticmethod
    def _log_sim(inc: dict, t_sim, text: str) -> None:
        inc["timeline"].append({"at": _iso(_now()), "sim_at": str(t_sim), "who": "System", "text": text})

    def close_replay(self) -> int:
        """Cancel the open incidents of a replay (on restart or stop)."""
        n = 0
        with self._lock:
            for inc in self._items.values():
                if inc.get("source") == "replay" and inc["open"]:
                    self._do_cancel(inc)
                    inc["timeline"][-1]["text"] = "Replay ended: incident closed."
                    n += 1
            if n:
                self._save()
        return n

    def _lv_consumers(self, inc: dict) -> int:
        if inc.get("n_dark") is not None:               # replay: the dark meters the engine counted
            return int(inc["n_dark"])
        lv = _lv(self.config_dir)
        if inc["level"] == "dt":
            return lv["consumers_of_dt"].get(inc["device"], 0)
        return lv["device"][inc["device"]]["consumers"]

    def _next_number(self) -> int:
        return 1 + max((i.get("number", 0) for i in self._items.values()), default=1000)

    @staticmethod
    def _log(inc: dict, who: str, text: str) -> None:
        inc["timeline"].append({"at": _iso(_now()), "who": who, "text": text})

    # ---- actions
    def act(self, iid: str, action: str, who: str, team: Optional[str] = None, note: Optional[str] = None) -> dict:
        with self._lock:
            inc = self._get(iid)
            v = self._view(inc)
            if action not in v["actions"]:
                raise OpsError(f"'{action}' is not possible now (status {inc['status']}; "
                               f"possible: {', '.join(v['actions']) or 'none'})")
            getattr(self, f"_do_{action}")(inc, team=team, note=note, who=who)
            self._save()
            return self._view(inc)

    def _do_reclose(self, inc, **_):
        inc["recloses"] += 1
        if inc["sim"]["temporary"]:
            inc["breaker_closed"] = True
            inc["reclose_held"] = True
            inc["status"] = "cleared_remote"
            inc["open"] = False
            inc["closed_at"] = _iso(_now())
            self._log(inc, "Operator", "Remote reclose: breaker CB-1 closed and held. The fault was temporary - "
                                       "all customers are back on supply.")
        else:
            inc["reclose_held"] = False
            inc["status"] = "locked_out"
            self._log(inc, "Operator", "Remote reclose: breaker CB-1 closed onto the fault and tripped again. "
                                       "The fault is permanent - breaker locked out.")

    def _do_isolate(self, inc, **_):
        z = inc["zone"]
        inc["isolated"] = True
        inc["breaker_closed"] = True
        if inc["status"] in ("tripped", "locked_out", "alarm"):
            inc["status"] = "isolated"
        self._log(inc, "Operator", f"Opened sectionaliser {_switch_id(z)} and closed breaker CB-1: healthy "
                                   f"sections are back on supply, zone {z} and beyond stay off.")

    def _do_dispatch(self, inc, team=None, **_):
        team = team or self._view(inc)["dispatch"]["team"]
        if team not in TEAMS:
            raise OpsError(f"team must be one of {', '.join(TEAMS)}")
        now = _now()
        inc["crew"] = {"team": team, "name": TEAMS[team]["name"], "status": "assigned", "assigned_at": _iso(now),
                       "eta": _iso(now + timedelta(minutes=TEAMS[team]["eta_min"]))}
        if inc["status"] == "cleared_remote":
            inc["open"] = True                          # a daylight patrol re-opens the job for the crew
            inc["status"] = "patrol"
        elif inc["status"] != "patrol":
            inc["status"] = "dispatched"
        self._log(inc, "Operator", f"Dispatched the {TEAMS[team]['name'].lower()} "
                                   f"(ETA {TEAMS[team]['eta_min']} min).")

    def _do_accept(self, inc, **_):
        inc["crew"]["status"] = "en_route"
        inc["crew"]["accepted_at"] = _iso(_now())
        self._log(inc, "Technician", f"{inc['crew']['name']} accepted the job and is on the way.")

    def _do_arrive(self, inc, **_):
        inc["crew"]["status"] = "on_site"
        inc["crew"]["arrived_at"] = _iso(_now())
        self._log(inc, "Technician", "Crew is on site.")

    def _do_fixed(self, inc, note=None, **_):
        if REQUIRE_PHOTOS and (not inc["photos"]["before"] or not inc["photos"]["after"]):
            raise OpsError("upload a photo of the fault (before) and of the repair (after) first")
        inc["crew"]["status"] = "done"
        inc["crew"]["done_at"] = _iso(_now())
        inc["fix_note"] = (note or "").strip()[:1000] or None
        if inc["status"] == "patrol":
            inc["status"] = "resolved"
            inc["open"] = False
            inc["closed_at"] = _iso(_now())
            self._log(inc, "Technician", "Patrol done, line is clear." + (f" Note: {inc['fix_note']}" if inc["fix_note"] else ""))
        else:
            inc["status"] = "fixed"
            self._log(inc, "Technician", "Repair done, line is safe to re-energise."
                      + (f" Note: {inc['fix_note']}" if inc["fix_note"] else ""))

    def _do_restore(self, inc, **_):
        inc["breaker_closed"] = True
        inc["isolated"] = False
        inc["status"] = "resolved"
        inc["open"] = False
        inc["closed_at"] = _iso(_now())
        if inc.get("level", "feeder") == "feeder":
            self._log(inc, "Operator", "Closed the sectionaliser and breaker: all customers are back on supply. "
                                       "Incident closed.")
        else:
            self._log(inc, "Operator", f"Supply confirmed back: {self._lv_consumers(inc)} consumers re-energised. "
                                       "Incident closed.")

    def _do_cancel(self, inc, **_):
        inc["breaker_closed"] = True
        inc["isolated"] = False
        inc["status"] = "cancelled"
        inc["open"] = False
        inc["closed_at"] = _iso(_now())
        self._log(inc, "Operator", "Incident cancelled (drill / test). Feeder back to normal.")

    # ---- photos
    def add_photo(self, iid: str, stage: str, content_type: str, data: bytes) -> dict:
        if stage not in ("before", "after"):
            raise OpsError("stage must be 'before' or 'after'")
        ext = PHOTO_TYPES.get((content_type or "").split(";")[0].strip().lower())
        if ext is None:
            raise OpsError("photo must be a JPEG, PNG or WebP image")
        if not data:
            raise OpsError("empty photo")
        if len(data) > MAX_PHOTO_BYTES:
            raise OpsError(f"photo is larger than {MAX_PHOTO_BYTES // (1024 * 1024)} MB")
        if not _looks_like_image(data, ext):
            raise OpsError("file content is not a JPEG, PNG or WebP image")
        with self._lock:
            inc = self._get(iid)
            if not inc["crew"] or inc["crew"]["status"] not in ("on_site", "done"):
                raise OpsError("photos are taken on site: mark the crew as arrived first")
            if stage == "after" and not inc["photos"]["before"]:
                raise OpsError("add the 'before' photo of the fault first")
            self.photos.mkdir(parents=True, exist_ok=True)
            name = f"{iid}_{stage}_{len(inc['photos'][stage]) + 1}_{uuid.uuid4().hex[:6]}.{ext}"
            (self.photos / name).write_bytes(data)
            inc["photos"][stage].append({"file": name, "at": _iso(_now())})
            self._log(inc, "Technician", "Uploaded a photo of the fault." if stage == "before"
                      else "Uploaded a photo of the repair.")
            self._save()
            return self._view(inc)

    def photo_path(self, name: str) -> Path:
        p = (self.photos / name).resolve()
        if p.parent != self.photos.resolve() or not p.is_file():
            raise NotFound(name)
        return p

    # ---- view: state + derived guidance
    def _view(self, inc: dict) -> dict:
        t = _topology(self.config_dir)
        net = network(self.config_dir)
        lv = _lv(self.config_dir)
        level = inc.get("level", "feeder")
        z, ftype, st = inc["zone"], inc["ftype"], inc["status"]
        zone_info = next((x for x in net["zones"] if x["id"] == z), None)
        dt_by = {d["load_id"]: d for d in net["dts"]}
        dev = inc.get("device")

        # what is off supply: 11 kV side (buses -> DTs -> all their circuits) or one LV device
        if level == "feeder":
            if not inc["breaker_closed"]:
                off_buses = set(t["bus_xy"])
            elif inc["isolated"] and z:
                off_buses = _subtree(t, t["zone_root"][z])
            else:
                off_buses = set()
            off_dts = [d["load_id"] for d in net["dts"] if d["bus"] in off_buses]
            off_segs = [s["properties"]["segment"] for s in t["segs"] if s["properties"]["to"] in off_buses]
            off_circuits = [k for k, v in lv["device"].items() if v["kind"] == "circuit" and v["dt"] in off_dts]
            off_n = sum(dt_by[d]["consumers"] for d in off_dts)
            faulty = ([s["properties"]["segment"] for s in t["segs"]
                       if s["properties"]["to"] in set(zone_info["buses"]) - {"650"}] if zone_info else [])
            faulty_circuits: list[str] = []
        else:
            if level == "dt":
                circs = [k for k, v in lv["device"].items() if v["kind"] == "circuit" and v["dt"] == dev]
            else:
                circs = list(lv["device"][dev]["circuits"])
            dark = inc["open"] and st not in ("cancelled",)
            off_dts = [dev] if (level == "dt" and dark) else []
            off_segs = []
            off_circuits = circs if dark else []
            off_n = self._lv_consumers(inc) if dark else 0
            faulty, faulty_circuits = [], circs

        center = self._center(t, net, level, dev, zone_info, faulty)

        if level == "feeder":
            team = "main" if (z in (None, "A") or ftype in HEAVY) else "local"
            if not inc["tripped"]:
                team = "local" if z not in (None, "A") else "main"
        else:
            team = "main" if level == "dt" else "local"
        open_ = inc["open"]
        actions: list[str] = []
        crew = inc["crew"]
        can_reclose = (level == "feeder" and inc["sim"].get("temporary") is not None
                       and inc["tripped"] and not inc["breaker_closed"] and inc["recloses"] == 0
                       and ftype in ("SLG", "LL") and st == "tripped")
        if open_:
            if can_reclose:
                actions.append("reclose")
            if (level == "feeder" and z and z != "A" and not inc["isolated"]
                    and st in ("tripped", "locked_out", "alarm")):
                actions.append("isolate")
            if crew is None and st != "fixed":
                actions.append("dispatch")
            if crew and crew["status"] == "assigned":
                actions.append("accept")
            if crew and crew["status"] == "en_route":
                actions.append("arrive")
            if crew and crew["status"] == "on_site":
                actions.append("fixed")
            if st == "fixed":
                actions.append("restore")
            actions.append("cancel")
        elif st == "cleared_remote" and crew is None:
            actions.append("dispatch")                  # optional daylight patrol

        rec = self._recommend(inc, team, actions, zone_info)
        if level == "feeder":
            label = _location_label(zone_info, faulty, dt_by)
            title = (f"{FTYPE_PLAIN.get(ftype, 'Fault')} · zone {z}" if z else "Fault · location unknown")
        else:
            what = {"circuit": "LT circuit", "incomer": "Pillar incomer", "dt": "Transformer"}[level]
            name = _dt_name(dev) if level == "dt" else _short(dev)
            label = f"{what} {name} · zone {z}"
            title = {"circuit": f"{'One phase out' if inc.get('partial') else 'LT fuse blown'} · {name}",
                     "incomer": f"Pillar incomer fuse blown · {name}",
                     "dt": f"Transformer failed · {name}"}[level]
        return {
            "id": inc["id"], "number": inc["number"], "created_at": inc["created_at"],
            "closed_at": inc.get("closed_at"), "status": st, "status_label": STATUS_LABEL.get(st, st),
            "level": level, "network": "HT 11 kV" if level == "feeder" else "LT 433 V",
            "device": dev, "title": title,
            "open": open_, "detected": inc["detected"], "tripped": inc["tripped"],
            "breaker": "closed" if inc["breaker_closed"] else "open",
            "isolated": inc["isolated"], "switch_id": _switch_id(z) if (z and level == "feeder") else None,
            "zone": z, "zone_name": zone_info["name"] if zone_info else None,
            "ftype": ftype, "ftype_plain": FTYPE_PLAIN.get(ftype, "Unknown") if level == "feeder" else None,
            "clearing_ms": inc["clearing_ms"], "i_fault_a": inc["i_fault_a"],
            "location": {"center": center, "faulty_segments": faulty, "faulty_circuits": faulty_circuits,
                         "buses": zone_info["buses"] if (zone_info and level == "feeder") else [],
                         "dts_in_zone": zone_info["dts"] if zone_info else [],
                         "label": label},
            "off": {"dts": off_dts, "segments": off_segs, "circuits": off_circuits, "consumers": off_n},
            "recloses": inc["recloses"], "reclose_held": inc["reclose_held"],
            "dispatch": {"team": team, "team_name": TEAMS[team]["name"], "rule": team},
            "crew": crew, "photos": {k: [{**p, "url": f"/api/ops/photos/{p['file']}"} for p in v]
                                     for k, v in inc["photos"].items()},
            "fix_note": inc["fix_note"],
            "actions": actions, "next": rec,
            "checklist": (_checklist(ftype, z, zone_info, dt_by, inc["tripped"]) if level == "feeder"
                          else _checklist_lv(level, dev, lv)),
            "timeline": inc["timeline"],
            "sim": inc["sim"],
            "source": inc.get("source", "simulation"),
            "sim_time": inc["sim"].get("time"),
            "caveat": inc.get("caveat"),
            "partial": bool(inc.get("partial")),
            "alert_ids": inc.get("alert_ids", []),
        }

    @staticmethod
    def _center(t, net, level, dev, zone_info, faulty) -> list[float]:
        if level != "feeder":
            feats = net["features"]
            if level == "dt":
                return next(d["lnglat"] for d in net["dts"] if d["load_id"] == dev)
            key = "circuit" if level == "circuit" else "pillar"
            want = dev if level == "circuit" else "/".join(dev.split("/")[:2])
            f = next(f for f in feats if f["properties"]["kind"] == ("lt_line" if level == "circuit" else "pillar")
                     and f["properties"][key] == want)
            g = f["geometry"]["coordinates"]
            return g[1] if level == "circuit" else g
        if not zone_info:
            return t["bus_xy"]["650"]
        segs = [s for s in t["segs"] if s["properties"]["segment"] in faulty]
        if not segs:
            return t["bus_xy"][zone_info["buses"][0]]
        # the marker sits on the middle of the faulty section's longest line
        seg = max(segs, key=lambda s: s["properties"]["model_length_m"])
        c = seg["geometry"]["coordinates"]
        return _along(c[0], c[-1], 0.5)

    @staticmethod
    def _recommend(inc, team, actions, zone_info) -> dict:
        st, z = inc["status"], inc["zone"]
        tn = TEAMS[team]["name"]
        if st == "outage" and "dispatch" in actions:
            what = {"circuit": "An LT circuit fuse", "incomer": "A pillar incomer fuse",
                    "dt": "The transformer"}[inc["level"]]
            fix = ("Fuses cannot be replaced from the dashboard." if inc["level"] != "dt"
                   else "A failed transformer needs the HT crew and a replacement unit.")
            return {"action": "dispatch", "title": f"Dispatch the {tn.lower()}",
                    "why": f"{what} has operated; the 11 kV feeder is healthy, so nothing can be reclosed. {fix}"}
        if st == "alarm":
            return {"action": "dispatch", "title": f"Send the {tn.lower()} now",
                    "why": "The breaker did not trip but the meters saw a fault. A wire may be on the ground and "
                           "still live. Keep people away and isolate the section."}
        if st == "tripped" and "reclose" in actions:
            return {"action": "reclose", "title": "Try one remote reclose",
                    "why": f"{FTYPE_PLAIN[inc['ftype']]}: usually temporary (a branch, a bird, wires clashing). "
                           "One reclose clears most of these without sending anyone."}
        if st in ("tripped", "locked_out") and "isolate" in actions:
            replay = inc.get("source") == "replay"
            why = ("The reclose tripped again, so the fault is still there. " if st == "locked_out" else
                   "This fault comes from the recorded run, where no reclose was tried. " if replay else
                   f"{FTYPE_PLAIN.get(inc['ftype'], 'This fault')} - heavy damage is likely, do not reclose. ")
            return {"action": "isolate", "title": f"Isolate zone {z} and restore the rest",
                    "why": why + f"Opening {_switch_id(z)} gives power back to every section before it."}
        if st in ("tripped", "locked_out", "isolated") and "dispatch" in actions:
            why = {"isolated": f"Zone {z} is isolated. The crew finds and fixes the fault there.",
                   "locked_out": "The fault is permanent and on the main line: it cannot be isolated, "
                                 "the crew must fix it before power is back."}.get(
                st, "The fault cannot be cleared from the dashboard.")
            return {"action": "dispatch", "title": f"Dispatch the {tn.lower()}", "why": why}
        if st in ("dispatched", "patrol", "outage") and inc["crew"]:
            s = inc["crew"]["status"]
            msg = {"assigned": "Waiting for the crew to accept the job.",
                   "en_route": "The crew is on the way.",
                   "on_site": "The crew is on site, finding and fixing the fault."}.get(s, "")
            return {"action": None, "title": f"{inc['crew']['name']}: {CREW_LABEL.get(s, s).lower()}", "why": msg}
        if st == "fixed" and inc.get("level", "feeder") != "feeder":
            return {"action": "restore", "title": "Switch the supply back on",
                    "why": "The crew has reported the fuse or transformer replaced and the circuit safe. "
                           "Confirm the supply is back."}
        if st == "fixed":
            return {"action": "restore", "title": "Restore power",
                    "why": "The crew has reported the repair and the line safe to re-energise. "
                           "Close the sectionaliser and breaker."}
        if st == "cleared_remote":
            return {"action": None, "title": "Cleared from the dashboard",
                    "why": "The reclose held: the fault was temporary. Send the local team to patrol in daylight "
                           "if the same section trips again."}
        if st == "resolved":
            return {"action": None, "title": "Resolved", "why": "All customers are on supply."}
        if st == "cancelled":
            return {"action": None, "title": "Cancelled", "why": ""}
        return {"action": None, "title": STATUS_LABEL.get(st, st), "why": ""}


STATUS_LABEL = {
    "outage": "LT supply out",
    "alarm": "Alarm - breaker did not trip",
    "tripped": "Breaker tripped",
    "locked_out": "Locked out (permanent fault)",
    "isolated": "Section isolated",
    "dispatched": "Crew dispatched",
    "patrol": "Patrol",
    "fixed": "Repaired - ready to restore",
    "cleared_remote": "Cleared remotely",
    "resolved": "Resolved",
    "cancelled": "Cancelled",
}
CREW_LABEL = {"assigned": "Assigned", "en_route": "On the way", "on_site": "On site", "done": "Done"}


def _looks_like_image(data: bytes, ext: str) -> bool:
    if ext == "jpg":
        return data[:3] == b"\xff\xd8\xff"
    if ext == "png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def fmt_ms(ms) -> str:
    return "an unknown time" if ms is None else f"{ms / 1000:.2f} s"


def _location_label(zone_info, faulty, dt_by) -> str:
    if not zone_info:
        return "Location unknown - patrol the whole feeder"
    lines = ", ".join(s.replace("-", "–") for s in faulty) or "substation bus"
    return f"Zone {zone_info['id']} · {zone_info['name']} · lines {lines}"


def _checklist_lv(level, dev, lv) -> list[dict]:
    items: list[tuple[str, str]] = [("safety", "Wear insulated gloves; prove the LT circuit dead before touching it")]
    if level == "circuit":
        d = lv["device"][dev]
        items += [("cause", f"Walk circuit {_short(dev)}: fallen service wire, burnt joint, or a short at a consumer"),
                  ("load", "Check the circuit load is not above the fuse rating (overload blows fuses again)"),
                  ("fuse", f"Replace the fuse link with the same rating: {d['rating_a']} A")]
    elif level == "incomer":
        d = lv["device"][dev]
        items += [("busbar", "Check the pillar busbar and cable lugs for burn marks or loose bolts"),
                  ("circuits", f"Check all {len(d['circuits'])} outgoing circuits of the pillar for a short"),
                  ("fuse", f"Replace the incomer fuse with the same rating: {d['rating_a']} A")]
    else:
        items += [("ht_fuse", "Check the HT drop-out (DO) fuses and lightning arresters of the transformer"),
                  ("tx", "Check for oil leak, burnt smell, bulged tank or burnt LV bushings"),
                  ("ir", "Insulation-test (megger) the transformer; arrange a replacement if it failed"),
                  ("lt", "Check the LT cable to the pillar before switching back on")]
    items += [("supply", "Confirm with a few consumers (or the meters) that supply is back")]
    return [{"id": i, "text": s} for i, s in items]


def _checklist(ftype, z, zone_info, dt_by, tripped) -> list[dict]:
    items: list[tuple[str, str]] = [
        ("safety", "Confirm breaker CB-1 is open (or the section is isolated) and earth the line before touching it"),
        ("reports", "Ask the call centre about sparks, fire or a wire on the ground near the fault"),
    ]
    if not tripped:
        items.insert(0, ("live", "Breaker did not trip: treat every wire as LIVE and keep the public away"))
    if ftype == "SLG":
        items += [("veg", "Walk the section: tree branches, kites or creepers touching a wire"),
                  ("animal", "Look for birds or animals on poles, cross-arms and insulators"),
                  ("insulator", "Check insulators for cracks or burn (flashover) marks"),
                  ("earth", "Check stay wires and the earth wire at each pole")]
    elif ftype == "LL":
        items += [("sag", "Look for wires that are sagging or swinging into each other"),
                  ("jumper", "Check jumpers and connectors at poles for burn marks")]
    elif ftype in HEAVY:
        items += [("pole", "Look for a broken or leaning pole, or vehicle damage"),
                  ("burn", "Check cable ends, transformer bushings and switches for burn marks"),
                  ("megger", "Insulation-test (megger) the section before it is switched back on")]
    else:
        items += [("patrol", "Patrol the whole feeder from the substation")]
    if zone_info:
        names = ", ".join(dt_by[d]["name"] for d in zone_info["dts"])
        if names:
            items.append(("fuses", f"Check the HT fuses (DO fuses) at {names}"))
    items += [("clear", "Remove temporary earths and make sure everyone is clear of the line")]
    return [{"id": i, "text": s} for i, s in items]
