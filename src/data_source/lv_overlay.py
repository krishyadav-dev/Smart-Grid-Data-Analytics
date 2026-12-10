"""
LV overlay for Phase 3: LV protection and outage mapping below each DT (owner decision, Checkpoint 2, 2026-12-01).

An LV topology used ONLY for protection and outage mapping.  Dataset v2's power flow, loads, AMI export, the 200
HV fault events, the relay and every frozen file stay untouched (construction fact 3 still holds for energy and
power flow: there are no LV wires there and lambda stays swept).  Outages exist only in the event stream: Last
Gasp / First Breath pushes and event-log entries, made by the Phase 2 meter model
(:func:`consumer_meters.build_events`, reused with the additive ``Outage.meters`` field).

Design (``results/final/phase3_design_gate.md``; settings ``config/lv_overlay.yaml``):

- **Topology**: each DT gets the BSES feeder pillar(s) of the owner's mapping rule (A-1 as two sections with the
  link open, BSES Cl. 5.21); every household keeps its dataset-v2 LV phase and is dealt to an outgoing circuit
  of its DT in proportion to the circuits' fuse ratings, per phase (stream ``lv_overlay.topology/v2``).  This is
  the simulation's truth (a label file).
- **GIS** (the engine's copy): meter -> DT -> incomer -> circuit, no phase; a swept fraction of meters sits on
  a wrong circuit of the same DT.  Draws are coupled across error rates (stream ``lv_overlay.gis/v2``).
- **Events**: LV faults (outgoing circuit or pillar busbar), given DT failures and the 200 existing feeder
  outages.  Each event carries fixed uniforms; a sweep member thresholds the same uniforms, so members are
  coupled (stream ``lv_overlay.events/v2``).
- **Protection**: a circuit fault operates the outgoing link(s) of the faulted phase(s), or the incomer with
  ``p_upstream`` (per fuse pair and fault voltage; nominal 0 where I2t selectivity is proven, gate addendum);
  a busbar fault operates the incomer; with ``p_no_operation`` nothing operates (counted, not located); with
  ``p_partial`` one fewer link operates in a line-line or three-phase fault.  The head relay never operates
  for an LV fault (coordination proven at all 13 DTs, gate addendum), so no "relay first" class exists.
- **DT meters** push their own Last Gasp for DT failures and feeder outages (IS 16444 (Part 2):2017 Cl. 10.2,
  PDF p. 9), with a swept loss (stream ``lv_overlay.dtlink/v2``).
- **Calls** (baseline): each consumer in the dark, online or not, calls with a swept probability after an
  exponential delay (stream ``lv_overlay.calls/v2``).

Label module: it reads ``households.parquet`` (placement and LV phase) and the fault table.  Engines read only the
stream, the GIS and the device table it writes, never this module (``leakage.LABEL_MODULES``).
"""

from __future__ import annotations

import itertools
import logging
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import yaml

from . import config
from . import consumer_meters as CM
from .households import largest_remainder

logger = logging.getLogger(__name__)

OVERLAY_YAML = config.PROJECT_ROOT / "config" / "lv_overlay.yaml"
V2_CACHE = config.PROJECT_ROOT / "results" / "year_2024_v2"
FAULTS_V2 = config.PROJECT_ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
FAULT_SPLIT = config.PROJECT_ROOT / "config" / "fault_split.yaml"
PHASES = "abc"
LL_PAIRS = ("ab", "bc", "ca")
FTYPES = ("SLG", "LL", "3PH")          # line-neutral, line-line, three-phase
DERC_CAP_S = {"small": 6 * 3600.0, "large": 4 * 3600.0, "dt": 6 * 3600.0}   # Sch. I item 14(a), PDF p. 112


def load_settings(path: Path | str = OVERLAY_YAML) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------------------------------
# Topology
# --------------------------------------------------------------------------------------------------------------

def rated_lv_current_a(kva: float, v_kv: float = 0.433) -> float:
    return kva / (math.sqrt(3) * v_kv)


def pillar_choice(i_a: float, pillars: dict, max_pillars: int = 4) -> tuple[str, ...]:
    """Owner's rule: smallest single type with total incomer >= i_a, else the combination with the smallest total
    incomer rating (ties: fewer pillars, then fewer circuits)."""
    inc = {p: sum(s["incomer_a"] for s in v["sections"]) for p, v in pillars.items()}
    nout = {p: sum(len(s["outgoing_a"]) for s in v["sections"]) for p, v in pillars.items()}
    singles = sorted((inc[p], 1, nout[p], (p,)) for p in pillars if inc[p] >= i_a)
    if singles:
        return singles[0][3]
    combos = [(sum(inc[p] for p in c), n, sum(nout[p] for p in c), c)
              for n in range(1, max_pillars + 1)
              for c in itertools.combinations_with_replacement(sorted(pillars), n) if sum(inc[p] for p in c) >= i_a]
    return min(combos)[3]


@dataclass
class Topology:
    """``devices``: one row per circuit and per incomer (``device``, ``kind``, ``dt``, ``pillar``, ``pillar_type``,
    ``incomer``, ``rating_a``, ``incomer_a``, ``pair``).  ``truth``: one row per household in roster order
    (``row``, ``household``, ``meter_id``, ``dt``, ``circuit``, ``incomer``, ``phase``)."""
    devices: pd.DataFrame
    truth: pd.DataFrame

    @property
    def circuits(self) -> pd.DataFrame:
        return self.devices[self.devices.kind == "circuit"].reset_index(drop=True)

    @property
    def incomers(self) -> pd.DataFrame:
        return self.devices[self.devices.kind == "incomer"].reset_index(drop=True)


def build_devices(dts: pd.DataFrame, settings: dict) -> pd.DataFrame:
    rows = []
    for d in dts.itertuples():
        choice = pillar_choice(rated_lv_current_a(d.rating_kva, settings["dt_lv_kv"]), settings["pillars"])
        for j, ptype in enumerate(choice, start=1):
            pil = f"{d.name}/P{j}"
            for s, sec in enumerate(settings["pillars"][ptype]["sections"], start=1):
                inc = f"{pil}/S{s}"
                rows.append({"device": inc, "kind": "incomer", "dt": d.name, "pillar": pil, "pillar_type": ptype,
                             "incomer": inc, "rating_a": sec["incomer_a"], "incomer_a": sec["incomer_a"], "pair": None})
                for k, r in enumerate(sec["outgoing_a"], start=1):
                    rows.append({"device": f"{inc}/C{k}", "kind": "circuit", "dt": d.name, "pillar": pil,
                                 "pillar_type": ptype, "incomer": inc, "rating_a": r, "incomer_a": sec["incomer_a"],
                                 "pair": f"{r}/{sec['incomer_a']}"})
    return pd.DataFrame(rows)


def build_topology(cache: Path | str = V2_CACHE, settings: Optional[dict] = None,
                   rng: Optional[np.random.Generator] = None) -> Topology:
    """Pillars per DT and the household -> circuit truth (rule in ``config/lv_overlay.yaml``)."""
    settings = settings or load_settings()
    cache = Path(cache)
    dts = pd.read_parquet(cache / "dts.parquet", columns=["name", "rating_kva"])
    place = pd.read_parquet(cache / "households.parquet", columns=["household", "dt", "lv_phase"])
    dev = build_devices(dts, settings)
    rng = rng if rng is not None else config.rng(settings["streams"]["topology"])
    circuit = np.empty(len(place), object)
    for d in dts.name:                                   # DT order of dts.parquet, then phases a, b, c
        circ = dev[(dev.dt == d) & (dev.kind == "circuit")]
        for ph in PHASES:
            idx = np.flatnonzero(((place.dt == d) & (place.lv_phase == ph)).to_numpy())
            idx = idx[rng.permutation(len(idx))]
            counts = largest_remainder(len(idx), circ.rating_a.to_numpy(float))
            circuit[idx] = np.repeat(circ.device.to_numpy(), counts)
    inc_of = dev.set_index("device").incomer
    from src.ingestion.ami_map import AmiMap
    amap = AmiMap.load()
    truth = pd.DataFrame({"row": np.arange(len(place)), "household": place.household.to_numpy(),
                          "meter_id": [amap.meter_id(h) for h in place.household],
                          "dt": place.dt.to_numpy(), "circuit": circuit,
                          "incomer": inc_of.loc[circuit].to_numpy(), "phase": place.lv_phase.to_numpy()})
    return Topology(dev, truth)


# --------------------------------------------------------------------------------------------------------------
# GIS (the engine's copy): no phase, swept circuit error within the DT
# --------------------------------------------------------------------------------------------------------------

@dataclass
class GisDraws:
    u: np.ndarray                    # (n,) a meter is misplaced at rate r when u < r (coupled across rates)
    v: np.ndarray                    # (n,) which wrong circuit of the same DT


def gis_draws(n: int, settings: Optional[dict] = None) -> GisDraws:
    settings = settings or load_settings()
    rng = config.rng(settings["streams"]["gis"])
    return GisDraws(rng.random(n), rng.random(n))


def gis_table(topo: Topology, rate: float, draws: GisDraws) -> pd.DataFrame:
    """meter_id, row, dt, circuit, incomer as the utility's GIS holds them (no phase)."""
    t = topo.truth
    circ = t.circuit.to_numpy().copy()
    by_dt = {d: list(g.device) for d, g in topo.circuits.groupby("dt", sort=False)}
    for i in np.flatnonzero(draws.u < rate):
        others = [c for c in by_dt[t.dt.iat[i]] if c != circ[i]]
        circ[i] = others[min(int(draws.v[i] * len(others)), len(others) - 1)]
    inc_of = topo.devices.set_index("device").incomer
    return pd.DataFrame({"meter_id": t.meter_id.to_numpy(), "row": t.row.to_numpy(), "dt": t.dt.to_numpy(),
                         "circuit": circ, "incomer": inc_of.loc[circ].to_numpy()})


# --------------------------------------------------------------------------------------------------------------
# Event draws (fixed uniforms; a sweep member thresholds them)
# --------------------------------------------------------------------------------------------------------------

U_COLS = ("u_kind", "u_circ", "u_inc", "u_type", "u_ph", "u_nonop", "u_up", "u_partial", "u_which", "u_ov",
          "u_off", "pu_circ", "pu_type", "pu_ph", "pu_nonop", "pu_up", "pu_partial", "pu_which")


def draw_events(topo: Topology, settings: Optional[dict] = None, faults: Path | str = FAULTS_V2) -> pd.DataFrame:
    """The event set: ``n_lv`` LV events, ``n_dt_failure`` DT failures (uniform day of 2024, uniform second of
    the day) and the cleared feeder faults of dataset v2.  Column ``lv_event`` numbers them."""
    s = settings or load_settings()
    e = s["events"]
    rng = config.rng(s["streams"]["events"])
    year0 = pd.Timestamp(f"{e['year']}-01-01")
    n_days = 366 if e["year"] % 4 == 0 else 365
    n_lv, n_dt = int(e["n_lv"]), int(e["n_dt_failure"])
    day = rng.integers(0, n_days, n_lv + n_dt)
    sec = rng.integers(0, 86400, n_lv + n_dt)
    u = rng.random((n_lv, len(U_COLS)))
    u_dt = rng.random(n_dt)
    lv = pd.DataFrame(u, columns=list(U_COLS))
    lv.insert(0, "cls", "lv")
    dtf = pd.DataFrame({"cls": "dt", "u_dt": u_dt})
    both = pd.concat([lv, dtf], ignore_index=True)
    both["t_fault"] = year0 + pd.to_timedelta(day, unit="D") + pd.to_timedelta(sec, unit="s")
    fe = pd.read_parquet(faults)
    fe = fe[(fe.kind == "fault") & fe.cleared.astype(bool)].sort_values("event_id")
    fd = pd.DataFrame({"cls": "feeder", "hv_fault": fe.event_id.to_numpy(int),
                       "t_fault": (pd.to_datetime(fe.fault_time) + pd.to_timedelta(fe.t_clear_s, unit="s")).to_numpy()})
    ev = pd.concat([both, fd], ignore_index=True)
    ev.insert(0, "lv_event", np.arange(len(ev)))
    return ev


def nominal_location_dt(ev: pd.DataFrame, topo: Topology, settings: Optional[dict] = None) -> pd.Series:
    """DT of each event's location at the nominal member (the split's stratum)."""
    s = settings or load_settings()
    circ, inc = topo.circuits, topo.incomers
    dts = sorted(topo.truth.dt.unique())
    p_bus = s["sweeps"]["p_busbar"]["nominal"]
    out = []
    for r in ev.itertuples():
        if r.cls == "lv":
            out.append(inc.dt.iat[_pick(r.u_inc, len(inc))] if r.u_kind < p_bus else circ.dt.iat[_pick(r.u_circ, len(circ))])
        elif r.cls == "dt":
            out.append(dts[_pick(r.u_dt, len(dts))])
        else:
            out.append("feeder")
    return pd.Series(out, index=ev.index)


def _pick(u: float, n: int) -> int:
    return min(int(u * n), n - 1)


def make_split(ev: pd.DataFrame, topo: Topology, settings: Optional[dict] = None) -> dict:
    """50/50 by event, stratified by class x DT of the nominal location; feeder events keep config/fault_split.yaml."""
    s = settings or load_settings()
    rng = config.rng(s["streams"]["split"])
    strat = nominal_location_dt(ev, topo, s)
    tune, test = [], []
    nonfeeder = ev[ev.cls != "feeder"]
    flip = 0
    for (cls, dt), g in nonfeeder.groupby([nonfeeder.cls, strat[nonfeeder.index]], sort=True):
        ids = g.lv_event.to_numpy()[rng.permutation(len(g))]
        h = len(ids) // 2
        if len(ids) % 2:
            h += flip                   # an odd stratum's extra event alternates between halves
            flip = 1 - flip
        tune += [int(i) for i in ids[:h]]
        test += [int(i) for i in ids[h:]]
    fs = yaml.safe_load(FAULT_SPLIT.read_text(encoding="utf-8"))
    fe = ev[ev.cls == "feeder"]
    tune += [int(i) for i in fe.lv_event[fe.hv_fault.isin(fs["faults_tune"])]]
    test += [int(i) for i in fe.lv_event[fe.hv_fault.isin(fs["faults_test"])]]
    return {"tune": sorted(tune), "test": sorted(test)}


# --------------------------------------------------------------------------------------------------------------
# Realisation for one sweep member
# --------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class EventMember:
    p_busbar: float = 0.1
    fault_mix: tuple = (0.7, 0.2, 0.1)
    p_no_operation: float = 0.05
    p_upstream: Optional[float] = None          # None: the per-pair nominal of config; else this value for every unequal pair
    p_upstream_equal: float = 0.5
    p_partial: float = 0.0
    p_overlap: float = 0.0
    duration_s: float = 1800.0


def nominal_member(settings: Optional[dict] = None) -> EventMember:
    s = (settings or load_settings())["sweeps"]
    return EventMember(p_busbar=s["p_busbar"]["nominal"], fault_mix=tuple(s["fault_mix"]["nominal"]),
                       p_no_operation=s["p_no_operation"]["nominal"], p_upstream=None,
                       p_upstream_equal=s["p_upstream_equal"]["nominal"], p_partial=s["p_partial"]["nominal"],
                       p_overlap=s["p_overlap"]["nominal"],
                       duration_s=float(CM.load_settings()["outage_duration_s"]["nominal"]))


def _p_up(pair: str, voltage: str, m: EventMember, settings: dict) -> float:
    a, b = pair.split("/")
    if a == b:
        return m.p_upstream_equal
    if m.p_upstream is not None:
        return m.p_upstream
    return float(settings["sweeps"]["p_upstream"]["nominal"][pair][voltage])


def _lv_fault(topo: Topology, m: EventMember, settings: dict, kind_busbar: bool, u_circ, u_inc, u_type, u_ph,
              u_nonop, u_up, u_partial, u_which) -> dict:
    circ, inc = topo.circuits, topo.incomers
    cum = np.cumsum(m.fault_mix)
    ft = FTYPES[min(int(np.searchsorted(cum, u_type * cum[-1], side="right")), 2)]
    ph = PHASES[_pick(u_ph, 3)] if ft == "SLG" else (LL_PAIRS[_pick(u_ph, 3)] if ft == "LL" else "abc")
    if ft in ("LL", "3PH") and u_partial < m.p_partial:
        drop = ph[_pick(u_which, len(ph))]
        ph = ph.replace(drop, "")
    voltage = "v230" if ft == "SLG" else "v400"
    if kind_busbar:
        r = inc.iloc[_pick(u_inc, len(inc))]
        dev, kind, pair, upstream, faulted = r.device, "incomer", None, False, r.device
    else:
        r = circ.iloc[_pick(u_circ, len(circ))]
        pair = r.pair
        upstream = bool(u_up < _p_up(pair, voltage, m, settings))
        dev, kind, faulted = (r.incomer, "incomer", r.device) if upstream else (r.device, "circuit", r.device)
    operated = not (u_nonop < m.p_no_operation)
    return {"ftype": ft, "phases": ph, "voltage": voltage, "faulted": faulted, "device": dev if operated else None,
            "kind": kind if operated else "none", "pair": pair, "upstream": upstream, "operated": operated,
            "dt": topo.devices.set_index("device").dt.loc[faulted]}


def realise(ev: pd.DataFrame, topo: Topology, m: EventMember, settings: Optional[dict] = None) -> pd.DataFrame:
    """True outages of one sweep member: one row per outage (an overlapping LV event adds a partner row).

    Columns: lv_event, part (main / partner), cls, kind (circuit / incomer / dt / feeder / none), device, phases,
    t_op, duration_s, operated, ftype, voltage, pair, upstream, dt."""
    s = settings or load_settings()
    dts = sorted(topo.truth.dt.unique())
    off_max = float(s["events"]["overlap_offset_max_s"])
    rows = []
    for r in ev.itertuples():
        base = {"lv_event": r.lv_event, "cls": r.cls, "t_op": pd.Timestamp(r.t_fault)}
        if r.cls == "lv":
            f = _lv_fault(topo, m, s, r.u_kind < m.p_busbar, r.u_circ, r.u_inc, r.u_type, r.u_ph, r.u_nonop, r.u_up,
                          r.u_partial, r.u_which)
            rows.append({**base, "part": "main", **f})
            if r.u_ov < m.p_overlap:
                g = _lv_fault(topo, m, s, False, r.pu_circ, 0.0, r.pu_type, r.pu_ph, r.pu_nonop, r.pu_up,
                              r.pu_partial, r.pu_which)
                rows.append({**base, "part": "partner", "t_op": base["t_op"] + pd.Timedelta(seconds=r.u_off * off_max), **g})
        elif r.cls == "dt":
            d = dts[_pick(r.u_dt, len(dts))]
            rows.append({**base, "part": "main", "ftype": None, "phases": "abc", "voltage": None, "faulted": d,
                         "device": d, "kind": "dt", "pair": None, "upstream": False, "operated": True, "dt": d})
        else:
            rows.append({**base, "part": "main", "ftype": None, "phases": "abc", "voltage": None, "faulted": "feeder",
                         "device": "feeder", "kind": "feeder", "pair": None, "upstream": False, "operated": True,
                         "dt": None})
    out = pd.DataFrame(rows)
    n_dark = np.array([len(dark_rows(topo, r.kind, r.device, r.phases)) for r in out.itertuples()])
    cap = np.where(out.kind == "dt", DERC_CAP_S["dt"], np.where(n_dark > 100, DERC_CAP_S["large"], DERC_CAP_S["small"]))
    out["duration_s"] = np.minimum(m.duration_s, cap)
    out["n_dark"] = n_dark
    return out


def dark_rows(topo: Topology, kind: str, device: Optional[str], phases: str) -> np.ndarray:
    """Fleet rows (roster order) that lose supply when ``device`` operates on ``phases`` (truth)."""
    t = topo.truth
    if kind == "none" or device is None:
        return np.empty(0, int)
    if kind == "feeder":
        return t.row.to_numpy()
    if kind == "dt":
        sel = t.dt == device
    elif kind == "incomer":
        sel = (t.incomer == device) & t.phase.isin(list(phases))
    else:
        sel = (t.circuit == device) & t.phase.isin(list(phases))
    return t.row.to_numpy()[sel.to_numpy()]


# --------------------------------------------------------------------------------------------------------------
# Meter side: offline masks, pushes, event log, DT-meter Last Gasp, calls
# --------------------------------------------------------------------------------------------------------------

@dataclass
class DayMaskFleet:
    """The part of a :class:`consumer_meters.ConsumerFleet` that :func:`consumer_meters.build_events` uses for power
    events when outages name their meters (``Outage.meters``) and voltage events are off: the offline-day mask
    of a whole year.  ``offline_day`` (n, n_days) True = the meter records nothing that day."""
    offline_day: np.ndarray
    t0: pd.Timestamp
    groups: dict = field(default_factory=dict)

    @property
    def n_meters(self) -> int:
        return int(self.offline_day.shape[0])

    @property
    def n_days(self) -> int:
        return int(self.offline_day.shape[1])

    def day_of(self, t: pd.Timestamp) -> int:
        cache = self.__dict__.setdefault("_day_cache", {})
        d = cache.get(t)
        if d is None:
            d = cache[t] = int((pd.Timestamp(t).normalize() - self.t0).days)
        return d


def real_offline_mask(cache: Path | str = V2_CACHE, year: int = 2024) -> np.ndarray:
    """(n, 366) the V-b mask of dataset v2: days whose metered kWh is null (= the AMI export's null days)."""
    cache = Path(cache)
    place = pd.read_parquet(cache / "households.parquet", columns=["household"])
    hd = pd.read_parquet(cache / "household_daily.parquet", columns=["household", "date", "metered_kwh"])
    t0 = pd.Timestamp(f"{year}-01-01")
    n_days = 366 if year % 4 == 0 else 365
    r = hd.household.map({h: i for i, h in enumerate(place.household)}).to_numpy()
    c = ((pd.to_datetime(hd.date) - t0).dt.days).to_numpy()
    m = np.ones((len(place), n_days), bool)
    m[r, c] = hd.metered_kwh.isna().to_numpy()
    return m


def synthetic_offline_mask(n: int, rate: float, n_days: int = 366, settings: Optional[dict] = None) -> np.ndarray:
    """The V-b sweep mask of :mod:`offline_sweep` (same stream and rule) at offline share ``rate``."""
    from . import offline_sweep as OS
    s = settings or load_settings()
    return OS.episode_mask(n, n_days, OS.start_probability(rate), config.rng(s["streams"]["offline"]))


@dataclass
class Stream:
    """What the head-end sees.  ``pushes``: src ('c' consumer / 'dt' DT meter), row (fleet row, -1 for DT),
    dt (DT name for DT pushes), bit (85 Last Gasp / 86 First Breath), t_rtc, arrival.  ``logs``: row, ev
    (101 / 102), t_min (minute resolution, Table A25 note 4), available_at (the next daily catch-up read on a
    day the meter is online).  ``reach``: (n, n_days) True = the meter answered reads that day."""
    pushes: pd.DataFrame
    logs: pd.DataFrame
    reach: np.ndarray
    t0: pd.Timestamp
    n_push_generated: int = 0
    n_push_lost: int = 0


def build_stream(outages: pd.DataFrame, topo: Topology, offline: np.ndarray, t0: pd.Timestamp,
                 params: CM.EventParams, link: CM.LinkParams, dt_last_gasp_loss: float,
                 settings: Optional[dict] = None) -> Stream:
    """Pushes and log entries for the outages, reusing :func:`consumer_meters.build_events` (power events only)."""
    s = settings or load_settings()
    fleet = DayMaskFleet(offline, t0)
    ok = outages[outages.operated]
    cm_out = [CM.Outage(r.t_op, float(r.duration_s), None, f"lv_{r.lv_event}_{r.part}",
                        meters=tuple(int(x) for x in dark_rows(topo, r.kind, r.device, r.phases)))
              for r in ok.itertuples()]
    es = CM.build_events(fleet, cm_out, params, link, rng=config.rng(s["streams"]["link"]), voltage_events=False)
    p = pd.DataFrame({"src": "c", "row": [x.meter for x in es.pushes], "dt": None,
                      "bit": [x.bits[0] for x in es.pushes], "t_rtc": [x.t_rtc for x in es.pushes],
                      "arrival": [x.arrival for x in es.pushes]})
    # DT-meter Last Gasp (DT failure: its DT; feeder: all DTs); same link model, own loss and stream
    dts = sorted(topo.truth.dt.unique())
    raw = []
    for r in ok[ok.kind.isin(["dt", "feeder"])].itertuples():
        if r.duration_s < params.power_fail_detection_s:
            continue
        for d in (dts if r.kind == "feeder" else [r.device]):
            raw.append((r.t_op + pd.Timedelta(seconds=params.power_fail_detection_s), d))
    raw.sort()
    u = config.rng(s["streams"]["dt_link"]).random((max(len(raw), 1), CM.ATTEMPTS_MAX))
    dtp = []
    for i, (t, d) in enumerate(raw):
        good = np.flatnonzero(u[i, :link.attempts] >= dt_last_gasp_loss)
        if len(good):
            a = int(good[0])
            dtp.append({"src": "dt", "row": -1, "dt": d, "bit": 85, "t_rtc": t,
                        "arrival": t + pd.Timedelta(seconds=link.delay_s + a * link.retry_gap_s)})
    pushes = pd.concat([x for x in (p, pd.DataFrame(dtp, columns=p.columns)) if len(x)] or [p], ignore_index=True)
    pushes = pushes.sort_values(["arrival", "src", "row"], kind="stable").reset_index(drop=True)
    # event log: available at the first midnight read on a day the meter is online
    lr, le, lt = [], [], []
    for mrow, entries in es.log.items():
        for e in entries:
            lr.append(mrow), le.append(e.event_id), lt.append(e.t)
    logs = pd.DataFrame({"row": np.array(lr, int), "ev": np.array(le, int), "t": pd.to_datetime(lt)})
    if len(logs):
        logs["t_min"] = logs.t.dt.floor("min")
        day_next = ((logs.t.dt.normalize() - t0).dt.days + 1).to_numpy()
        avail = np.full(len(logs), -1)
        n_days = offline.shape[1]
        for k in range(8):                          # up to a week of retries
            d = day_next + k
            okd = (avail < 0) & (d < n_days)
            okd[okd] = ~offline[logs.row.to_numpy()[okd], d[okd]]
            avail[okd] = d[okd]
        days = pd.to_timedelta(np.where(avail >= 0, avail, 0), unit="D")
        logs["available_at"] = pd.Series(t0 + days, index=logs.index).where(avail >= 0, pd.NaT)
        logs = logs.drop(columns="t")
    else:
        logs = pd.DataFrame(columns=["row", "ev", "t_min", "available_at"])
    return Stream(pushes, logs, ~offline, t0, es.n_push_generated, es.n_push_lost)


def build_calls(outages: pd.DataFrame, topo: Topology, p_call: float, mean_delay_s: float,
                settings: Optional[dict] = None) -> pd.DataFrame:
    """Customer calls (baseline): every consumer in the dark (online or not) calls with ``p_call`` after an
    exponential delay of mean ``mean_delay_s``.  Uniforms are fixed per (event, part, household), so members are
    coupled.  Columns: row, t_call."""
    s = settings or load_settings()
    base = int(config.rng(s["streams"]["calls"]).integers(0, 2 ** 62))
    n = len(topo.truth)
    out = []
    for r in outages[outages.operated].itertuples():
        g = np.random.default_rng([base, int(r.lv_event), 0 if r.part == "main" else 1])
        u1, u2 = g.random(n), g.random(n)
        rows = dark_rows(topo, r.kind, r.device, r.phases)
        call = rows[u1[rows] < p_call]
        t = r.t_op + pd.to_timedelta(-mean_delay_s * np.log(1.0 - u2[call]), unit="s")
        out.append(pd.DataFrame({"row": call, "t_call": t}))
    if not out:
        return pd.DataFrame(columns=["row", "t_call"])
    return pd.concat(out, ignore_index=True).sort_values("t_call", kind="stable").reset_index(drop=True)
