"""
Consumer smart meters as first-class Layer 1 devices (Phase 2, 2026-12-01).

Before Phase 2 the 5,824 consumer meters existed only as the batch AMI export.  This module serves the
same quantities as a meter fleet with an IS 15959 (Part 2):2016 aligned data model
(``config/ami_map.yaml``; data-model alignment, not DLMS/COSEM):

- **block-load profile** (Table A2): per 15-min block the energy in integer Wh and the average voltage.
  Energy is exactly the AMI export (``simulation.write_ami_export``: reported x the meter's gain, rounded to
  1 Wh, null while the meter is offline); the voltage is the DT LV phase voltage of the meter's DT and phase
  (no LV network, construction fact 3, so a consumer sees its DT's terminal voltage), in V x 100;
- **daily energy** (Table A3): the day's metered kWh, the float32 ``household_daily.metered_kwh`` (the daily
  engines' input, Phase 4a);
- **event log** (Cl. 15; Tables A18, A20): 20 power ON/OFF entries and 50 others per meter, ring buffers;
  event time at minute resolution (Table A25 note 4);
- **event push** (Table 8, Cl. 6.1.5 as amended): the Event Status Word is pushed when a selected bit
  changes.  Consumer meters are single phase, so the voltage bits of Table 10 (three-phase meters) are never
  set; only Last Gasp (bit 85) and First Breath (bit 86) are pushed.  Over- and low-voltage are logged only;
- a **field network** (push channel): fixed delay, per-attempt loss and retries (sweep parameters).

Data-model limits, stated once (none was added to be convenient):

1. Every threshold, persistence time, detection time, delay, loss rate and outage duration is a **sweep
   value** (``config/ami_events.yaml``; IS 15959-2 Cl. 15 and 21.1 leave them to the buyer; owner decision D4).
2. The year's energy profile is frozen and has **no interruptions**: during an outage the block energy and
   voltage stay at their source values.  Outages exist only as events.  (A restoration model is Phase 3.)
3. **Offline meters** (the V-b masks, the export's nulls) record nothing on an offline day: no blocks, no
   events, no push (``offline_meter_records_nothing``; [our choice], for the owner to confirm).
4. Voltage events are evaluated on the 15-min block-average voltage: no sub-interval variation exists.

Layer 1 code: it may read the simulation cache (placement, offline mask, fault times); the Layer 3 engines
never touch this module's inputs, only what the head-end publishes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

import numpy as np
import pandas as pd
import yaml

from . import config

logger = logging.getLogger(__name__)

EVENTS_YAML = config.PROJECT_ROOT / "config" / "ami_events.yaml"
AMI_MAP_YAML = config.PROJECT_ROOT / "config" / "ami_map.yaml"
V2_CACHE = config.PROJECT_ROOT / "results" / "year_2024_v2"
U16_MISSING = 0xFFFF
ATTEMPTS_MAX = 8
STEP = pd.Timedelta(minutes=15)

EV_POWER_FAIL, EV_POWER_RESTORE = 101, 102
EV_OVER_V, EV_OVER_V_END, EV_LOW_V, EV_LOW_V_END = 7, 8, 9, 10
POWER_CLASS = {EV_POWER_FAIL, EV_POWER_RESTORE}


# --------------------------------------------------------------------------------------------------------------
# Parameters (all sweeps)
# --------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class EventParams:
    power_fail_detection_s: float = 1.0
    first_breath_delay_s: float = 5.0
    voltage_persistence_s: float = 300.0
    over_voltage_pct: float = 10.0
    low_voltage_pct: float = 10.0
    nominal_voltage_ln_v: float = 230.0      # DERC 2017 Reg. 4(2)(i)(a), PDF p. 9: single phase 230 V phase-neutral


@dataclass(frozen=True)
class LinkParams:
    delay_s: float = 5.0
    loss_prob: float = 0.0
    attempts: int = 1
    retry_gap_s: float = 30.0


def load_settings(path: Path | str = EVENTS_YAML) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def nominal_params(path: Path | str = EVENTS_YAML) -> tuple[EventParams, LinkParams, float]:
    """The nominal member of every sweep (a demonstration setting, not a finding): event parameters, link
    parameters and the outage duration (s)."""
    s = load_settings(path)
    ev = EventParams(
        power_fail_detection_s=float(s["power_fail_detection_s"]["nominal"]),
        first_breath_delay_s=float(s["first_breath_delay_s"]["nominal"]),
        voltage_persistence_s=float(s["voltage_persistence_s"]["nominal"]),
        over_voltage_pct=float(s["over_voltage_pct"]["nominal"]),
        low_voltage_pct=float(s["low_voltage_pct"]["nominal"]),
        nominal_voltage_ln_v=float(s["nominal_voltage_ln_v"]))
    lk = s["link"]
    link = LinkParams(delay_s=float(lk["delay_s"]["nominal"]), loss_prob=float(lk["loss_prob"]["nominal"]),
                      attempts=int(lk["attempts"]["nominal"]), retry_gap_s=float(lk["retry_gap_s"]["nominal"]))
    return ev, link, float(s["outage_duration_s"]["nominal"])


# --------------------------------------------------------------------------------------------------------------
# The fleet: what the meters hold
# --------------------------------------------------------------------------------------------------------------

@dataclass
class ConsumerFleet:
    """Block-load profiles, daily energies and placement of the consumer meters for a window of whole days.

    ``wh`` (n, n_blocks) u16 with 0xFFFF = no data (meter offline); ``v100`` (n_dt, 3, n_blocks) u16 DT LV
    phase voltage x 100; ``daily`` (n, n_days) float32 with NaN = offline.  Block ``k`` starts at
    ``t0 + k * 15 min`` and is stamped (Table A2 note 7) with its end."""

    ids: list[str]                   # consumer meter ids, roster order
    household: list[str]
    dt_names: list[str]
    dt_idx: np.ndarray               # (n,) index into dt_names
    phase: np.ndarray                # (n,) 0, 1, 2 = a, b, c (the meter's own connection)
    t0: pd.Timestamp                 # first block start, midnight
    wh: np.ndarray
    v100: np.ndarray
    daily: np.ndarray
    groups: dict[str, np.ndarray] = field(default_factory=dict)
    row_of: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.groups:
            self.groups = {d: np.flatnonzero(self.dt_idx == k) for k, d in enumerate(self.dt_names)}
        if not self.row_of:
            self.row_of = {m: i for i, m in enumerate(self.ids)}
        self.n_blocks = int(self.wh.shape[1])
        self.n_days = int(self.daily.shape[1])
        if self.n_blocks != self.n_days * 96 or self.t0 != self.t0.normalize():
            raise ValueError("a fleet window is whole days of 96 blocks starting at midnight")

    # -- time --------------------------------------------------------------------------------------------------
    @property
    def n_meters(self) -> int:
        return len(self.ids)

    def block_start(self, k: int) -> pd.Timestamp:
        return self.t0 + k * STEP

    def block_end(self, k: int) -> pd.Timestamp:
        return self.t0 + (k + 1) * STEP

    def day_of(self, t: pd.Timestamp) -> int:
        return int((pd.Timestamp(t).normalize() - self.t0).days)

    @property
    def offline_day(self) -> np.ndarray:
        """(n, n_days) True where the meter has no data for the day (the V-b mask)."""
        return (self.wh == U16_MISSING).reshape(self.n_meters, self.n_days, 96).all(axis=2)

    # -- reads (what the head-end gets) -----------------------------------------------------------------------------
    def read_profile(self, group: str, from_block: int, n_blocks: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(rows, wh, v100) of a group over ``[from_block, from_block + n)`` clipped to the window; the
        voltage of an offline meter is 'no data' like its energy."""
        rows = self.groups[group]
        lo = max(0, from_block)
        hi = min(self.n_blocks, from_block + n_blocks)
        if hi <= lo:
            return rows, np.empty((len(rows), 0), np.uint16), np.empty((len(rows), 0), np.uint16)
        wh = self.wh[rows, lo:hi]
        k = self.dt_idx[rows]
        v = self.v100[k, self.phase[rows], lo:hi].copy()
        v[wh == U16_MISSING] = U16_MISSING
        return rows, wh, v

    def read_daily(self, group: str, day: int) -> tuple[np.ndarray, np.ndarray]:
        rows = self.groups[group]
        if not 0 <= day < self.n_days:
            return rows, np.empty(0, np.float32)
        return rows, self.daily[rows, day]

    # -- construction -----------------------------------------------------------------------------------------------
    @classmethod
    def from_cache(cls, start, end, cache: Path | str = V2_CACHE, roster=None,
                   placement_cache: Path | str | None = None, frame_cache: Path | str | None = None) -> "ConsumerFleet":
        """The fleet for the whole days ``start``..``end`` of a simulation cache (``results/year_2024_v2``).

        Reads only placement columns of ``households.parquet`` (household, dt, LV phase: the physical
        connection; no theft column), the monthly AMI export, ``household_daily.parquet`` (``metered_kwh``)
        and the DT rows of ``meter_frame_metered.parquet`` (voltage).

        Phase 4b (additive): ``placement_cache`` and ``frame_cache`` name where ``households.parquet`` and
        ``meter_frame_metered.parquet`` are read (default: ``cache``).  A theft re-draw (injection 3) changes only
        the consumer meters' reported energy, so its fleet takes the AMI export and daily energy from the re-draw's
        directory and the placement and DT frame from dataset v2."""
        import pyarrow.parquet as pq
        cache = Path(cache)
        placement_cache = cache if placement_cache is None else Path(placement_cache)
        frame_cache = cache if frame_cache is None else Path(frame_cache)
        d0, d1 = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
        days = pd.date_range(d0, d1, freq="D")
        t_last = d1 + pd.Timedelta(hours=23, minutes=45)
        place = pq.read_table(placement_cache / "households.parquet",
                              columns=["household", "dt", "lv_phase"]).to_pandas()
        if roster is None:
            from src.ingestion.ami_map import AmiRoster
            roster = AmiRoster.load()
        from src.ingestion.ami_map import AmiMap
        amap = AmiMap.load()
        hh = list(place.household)
        ids = [amap.meter_id(h) for h in hh]
        if ids != list(roster.meter_ids):
            raise ValueError("the cache's households are not the roster (config/consumer_roster_v2.csv)")
        dt_names = sorted(place.dt.unique())
        dt_pos = {d: k for k, d in enumerate(dt_names)}
        dt_idx = place.dt.map(dt_pos).to_numpy()
        phase = place.lv_phase.map({"a": 0, "b": 1, "c": 2}).to_numpy()

        # block-load profile: the AMI export, nulls -> 0xFFFF
        parts = []
        for f in sorted((cache / "ami").glob("ami_*.parquet")):
            month = pd.Period(f.stem.split("_")[1], freq="M")
            if month.end_time < d0 or month.start_time > t_last:
                continue
            t = pd.read_parquet(f)
            ts = pd.DatetimeIndex(t.pop("timestamp"))
            keep = (ts >= d0) & (ts <= t_last)
            if not keep.any():
                continue
            if list(t.columns) != hh:
                raise ValueError(f"{f.name}: household columns differ from households.parquet")
            x = t.to_numpy(dtype=np.float64, na_value=np.nan)[keep].T          # (n, steps)
            parts.append(np.where(np.isnan(x), U16_MISSING, x).astype(np.uint16))
        wh = np.concatenate(parts, axis=1)
        if wh.shape[1] != len(days) * 96:
            raise ValueError(f"AMI export covers {wh.shape[1]} blocks, window needs {len(days) * 96}")
        if (wh[wh != U16_MISSING] >= U16_MISSING).any():
            raise ValueError("an AMI block collides with the 'no data' sentinel")

        # daily energy: float32 exactly as stored
        hd = pd.read_parquet(cache / "household_daily.parquet", columns=["household", "date", "metered_kwh"],
                             filters=[("date", ">=", d0), ("date", "<=", d1)])
        r = hd.household.map({h: i for i, h in enumerate(hh)}).to_numpy()
        c = ((hd.date - d0).dt.days).to_numpy()
        daily = np.full((len(hh), len(days)), np.nan, np.float32)
        daily[r, c] = hd.metered_kwh.to_numpy(np.float32)

        # voltage: the DT meters' LV phase voltage (V x 100)
        fr = pd.read_parquet(frame_cache / "meter_frame_metered.parquet", columns=["timestamp", "load_id", "phase", "voltage_v"],
                             filters=[("timestamp", ">=", d0), ("timestamp", "<=", t_last)])
        fr = fr[fr.load_id.str.startswith("dt_")]
        v100 = np.full((len(dt_names), 3, len(days) * 96), U16_MISSING, np.uint16)
        k = fr.load_id.map(dt_pos).to_numpy()
        p = fr.phase.map({"a": 0, "b": 1, "c": 2}).to_numpy()
        b = ((fr.timestamp - d0) // STEP).to_numpy()
        v100[k, p, b] = np.rint(fr.voltage_v.to_numpy() * 100.0).astype(np.uint16)
        if (v100 == U16_MISSING).any():
            raise ValueError("a DT phase has no voltage for a block of the window")
        return cls(ids, hh, dt_names, dt_idx, phase, d0, wh, v100, daily)


# --------------------------------------------------------------------------------------------------------------
# Events
# --------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Outage:
    """A supply interruption: ``dts=None`` = every DT of the feeder (a feeder-head trip).  ``meters`` (Phase 3, additive)
    names the fleet rows that lose supply (an LV circuit, a phase of it, a pillar); when given it takes precedence over
    ``dts``."""
    t_start: pd.Timestamp            # IST, supply lost
    duration_s: float
    dts: Optional[tuple[str, ...]] = None
    label: str = ""
    meters: Optional[tuple[int, ...]] = None


def outages_from_faults(fault_events: pd.DataFrame, duration_s: float) -> list[Outage]:
    """One feeder-head outage per cleared fault of the CP4 event table, starting when the breaker opens
    (``fault_time + t_clear_s``) and lasting ``duration_s`` (a sweep value: the fault model has no restoration).
    Every fault is cleared by the single feeder-head relay, so every DT is interrupted."""
    f = fault_events[(fault_events.kind == "fault") & fault_events.cleared.astype(bool)]
    return [Outage(pd.Timestamp(r.fault_time) + pd.Timedelta(seconds=float(r.t_clear_s)), float(duration_s), None,
                   f"fault_{int(r.event_id)}") for r in f.itertuples()]


@dataclass(frozen=True)
class LogEntry:
    seq: int
    event_id: int
    t: pd.Timestamp                  # exact; the log shows it at minute resolution
    v100: Optional[int] = None


@dataclass(frozen=True)
class Push:
    meter: int                       # fleet row
    t_rtc: pd.Timestamp              # the meter's clock at the push
    bits: tuple[int, ...]            # Event Status Word bits set
    arrival: pd.Timestamp            # arrival at the head-end
    attempt: int                     # 1-based attempt that got through


@dataclass
class EventSet:
    """Log entries per meter (sorted, numbered from 1) and the pushes that reached the head-end."""

    log: dict[int, list[LogEntry]]
    pushes: list[Push]               # delivered, sorted by arrival
    n_push_generated: int = 0
    n_push_lost: int = 0
    params: Optional[EventParams] = None
    link: Optional[LinkParams] = None

    def read_log(self, meter: int, t_now: pd.Timestamp, after_seq: int = 0) -> list[LogEntry]:
        """Entries a read at ``t_now`` returns: those logged by then still held in the ring buffers (20 power
        ON/OFF, 50 others; older ones are overwritten), with ``seq > after_seq``."""
        return _ring(self.log.get(meter, ()), t_now, after_seq, self._cap_power, self._cap_other)

    _cap_power: int = 20
    _cap_other: int = 50


def _ring(entries: Sequence[LogEntry], t_now, after_seq: int, cap_power: int, cap_other: int) -> list[LogEntry]:
    held = [e for e in entries if e.t <= t_now]
    power = [e for e in held if e.event_id in POWER_CLASS][-cap_power:]
    other = [e for e in held if e.event_id not in POWER_CLASS][-cap_other:]
    return sorted((e for e in power + other if e.seq > after_seq), key=lambda e: e.seq)


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """[start, stop) of the True runs of a 1-D bool array."""
    if not mask.any():
        return []
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


@dataclass(frozen=True)
class VoltageRun:
    """One over- or low-voltage episode of a DT phase that lasts at least the persistence time; every meter on
    that DT phase logs it (before the offline-day rule)."""
    k: int                           # DT index
    phase: int
    kind: str                        # "over" | "low"
    rows: np.ndarray                 # fleet rows of the meters on that DT phase
    first_block: int
    stop_block: int                  # exclusive
    t_on: pd.Timestamp               # occurrence logged (run start + persistence)
    t_off: pd.Timestamp              # restoration logged (end of the last violating block)
    ev_on: int
    ev_off: int
    v_on: int                        # V x 100 at occurrence
    v_off: Optional[int]


def voltage_runs(fleet: ConsumerFleet, params: EventParams) -> list[VoltageRun]:
    """The persistent voltage episodes of every DT phase: a run of consecutive blocks whose average voltage is
    above ``nominal x (1 + over %)`` or below ``nominal x (1 - low %)``, at least ``voltage_persistence_s`` long.
    The consumer sees its DT's terminal voltage (no LV network, so no LV drop): every meter on a DT phase has
    the same episodes.  An artefact of the model, not a finding."""
    v_nom = params.nominal_voltage_ln_v
    hi = v_nom * (1 + params.over_voltage_pct / 100.0)
    lo = v_nom * (1 - params.low_voltage_pct / 100.0)
    persist = pd.Timedelta(seconds=params.voltage_persistence_s)
    out: list[VoltageRun] = []
    for k, dt in enumerate(fleet.dt_names):
        for ph in range(3):
            rows = fleet.groups[dt][fleet.phase[fleet.groups[dt]] == ph]
            if not len(rows):
                continue
            v = fleet.v100[k, ph].astype(float) / 100.0
            for kind, mask, ev_on, ev_off in (("over", v > hi, EV_OVER_V, EV_OVER_V_END),
                                              ("low", v < lo, EV_LOW_V, EV_LOW_V_END)):
                for a, b in _runs(mask):
                    if (b - a) * STEP < persist:
                        continue
                    out.append(VoltageRun(
                        k, ph, kind, rows, int(a), int(b), fleet.block_start(a) + persist, fleet.block_end(b - 1),
                        ev_on, ev_off, int(fleet.v100[k, ph, a]),
                        int(fleet.v100[k, ph, b]) if b < fleet.n_blocks else None))
    return out


def count_voltage_events(fleet: ConsumerFleet, params: EventParams) -> dict:
    """Counts of the log entries :func:`build_events` makes for voltage events, without building them: per DT-phase
    episodes (``runs``) and per-meter entries by kind (an entry on an offline day is not made), with the meters and
    DT phases affected.  Equal to the entries of ``build_events(fleet, [], params)`` (tested)."""
    off = fleet.offline_day
    runs = voltage_runs(fleet, params)
    entries = {"over": 0, "low": 0}
    occ = {"over": 0, "low": 0}
    meters: set[int] = set()
    for r in runs:
        d_on, d_off = fleet.day_of(r.t_on), fleet.day_of(r.t_off)
        ok_on = ~off[r.rows, d_on] if 0 <= d_on < fleet.n_days else np.zeros(len(r.rows), bool)
        ok_off = ~off[r.rows, d_off] if 0 <= d_off < fleet.n_days else np.zeros(len(r.rows), bool)
        entries[r.kind] += int(ok_on.sum() + ok_off.sum())
        occ[r.kind] += int(ok_on.sum())
        meters.update(int(m) for m in r.rows[ok_on | ok_off])
    ep = {"over": sum(1 for r in runs if r.kind == "over"), "low": sum(1 for r in runs if r.kind == "low")}
    return {"dt_phase_episodes": ep, "occurrence_entries": occ, "log_entries": entries,
            "meters_with_a_voltage_event": len(meters), "meters": fleet.n_meters,
            "dt_phases_with_an_episode": len({(r.k, r.phase) for r in runs})}


def build_events(fleet: ConsumerFleet, outages: Iterable[Outage] = (), params: EventParams = EventParams(),
                 link: LinkParams = LinkParams(), rng: Optional[np.random.Generator] = None,
                 amap=None, voltage_events: bool = True) -> EventSet:
    """Generate what every meter logs and pushes in the fleet's window.

    Power failures: an outage of at least ``power_fail_detection_s`` is logged as 101 at the moment supply is
    lost and 102 ``first_breath_delay_s`` after it returns; Last Gasp (ESW bit 85) is pushed when the failure
    is declared, First Breath (bit 86) when the meter has restarted.  Voltage events (7-10) come from the
    DT-phase block voltages against the thresholds, with the persistence time.  Meters offline on a day record
    nothing that day.  Push delivery draws ``rng.random((n_push, attempts))`` in a fixed order, so results at
    different loss rates or attempt counts are coupled (a push delivered at loss p is delivered at every smaller loss)."""
    if amap is None:
        from src.ingestion.ami_map import AmiMap
        amap = AmiMap.load()
    rng = rng if rng is not None else config.rng(load_settings()["random_stream"])
    off = fleet.offline_day
    raw: list[tuple[int, pd.Timestamp, int, Optional[int], Optional[tuple[pd.Timestamp, int]]]] = []
    # (meter, event time, event id, v100, push = (rtc, bit))

    def day_ok(m: int, t: pd.Timestamp) -> bool:
        d = fleet.day_of(t)
        return 0 <= d < fleet.n_days and not off[m, d]

    # ---- power failures
    for o in outages:
        if o.duration_s < params.power_fail_detection_s:
            continue                      # too short to be declared: nothing is logged
        if o.meters is not None:
            rows = np.asarray(o.meters, int)
        else:
            rows = np.arange(fleet.n_meters) if o.dts is None else np.concatenate(
                [fleet.groups[d] for d in o.dts if d in fleet.groups] or [np.empty(0, int)])
        t_loss = pd.Timestamp(o.t_start)
        t_restore = t_loss + pd.Timedelta(seconds=o.duration_s)
        t_fb = t_restore + pd.Timedelta(seconds=params.first_breath_delay_s)
        t_lg_push = t_loss + pd.Timedelta(seconds=params.power_fail_detection_s)
        for m in rows:
            if day_ok(m, t_loss):
                raw.append((int(m), t_loss, EV_POWER_FAIL, None, (t_lg_push, amap.bit_last_gasp)))
            if day_ok(m, t_fb):
                raw.append((int(m), t_fb, EV_POWER_RESTORE, None, (t_fb, amap.bit_first_breath)))

    # ---- voltage events from the block-average voltage of each DT phase (off for the Phase 3 overlay: power events only)
    for r in (voltage_runs(fleet, params) if voltage_events else ()):
        for m in r.rows:
            if day_ok(m, r.t_on):
                raw.append((int(m), r.t_on, r.ev_on, r.v_on, None))
            if day_ok(m, r.t_off):
                raw.append((int(m), r.t_off, r.ev_off, r.v_off, None))

    # ---- log: per meter in time order, seq from 1
    raw.sort(key=lambda r: (r[1], r[0], r[2]))
    seq: dict[int, int] = {}
    log: dict[int, list[LogEntry]] = {}
    pushes_raw: list[tuple[int, pd.Timestamp, int]] = []
    for m, t, ev, v, push in raw:
        seq[m] = seq.get(m, 0) + 1
        log.setdefault(m, []).append(LogEntry(seq[m], ev, t, v))
        if push is not None and push[1] in amap.esw_push_bits:
            pushes_raw.append((m, push[0], push[1]))

    # ---- push delivery over the field network
    pushes_raw.sort(key=lambda r: (r[1], r[0], r[2]))
    n = len(pushes_raw)
    if not 1 <= link.attempts <= ATTEMPTS_MAX:
        raise ValueError(f"attempts must be 1..{ATTEMPTS_MAX}")
    u = rng.random((max(n, 1), ATTEMPTS_MAX))          # fixed width: results at different attempts/loss are coupled
    delivered: list[Push] = []
    for i, (m, t, bit) in enumerate(pushes_raw):
        ok = np.flatnonzero(u[i, :link.attempts] >= link.loss_prob)
        if not len(ok):
            continue
        a = int(ok[0])
        delivered.append(Push(m, t, (bit,), t + pd.Timedelta(seconds=link.delay_s + a * link.retry_gap_s), a + 1))
    delivered.sort(key=lambda p: (p.arrival, p.meter, p.bits))
    es = EventSet(log, delivered, n, n - len(delivered), params, link)
    es._cap_power, es._cap_other = amap.capacity_power, amap.capacity_other
    return es

