"""
LV outage location from consumer-meter events (Phase 3, LV overlay).

Names the protective device that operated below a DT (outgoing circuit, with the phase(s) for single- and two-phase
operations; pillar incomer; DT; feeder) from what the head-end receives.  Design approved at the Phase 3 gate
(``results/final/phase3_design_gate.md`` section 7, with the deviation recorded in ``LocParams``).

**Inputs, and only these:**

- the pushes: Last Gasp (ESW bit 85) of consumer meters and DT meters, with the meter clock and the arrival time;
- event-log entries (101 power fail) from the daily catch-up read, with the time they became available;
- the utility GIS: meter -> DT -> incomer -> circuit, **no phase** (``config/lv_gis_v2*.csv``), and the device table;
- day reachability: a meter that answered no read that day is **unknown**, never "energised";
- the meters' configured power-fail detection time (a utility setting, used only to align log entries).

It does **not** read profile energy, daily energy, voltage, or read success during an outage, and never infers a
consumer's phase from voltage (owner decision 7, Checkpoint 2).  Meters are addressed by their roster row.

**Method.**  An incident opens at the first Last Gasp arrival not in an open incident and collects arrivals for
``window_s``.  Dark meters D are counted per GIS circuit against the meters known that day (coverage).  Top down:
feeder (every DT meter pushed, or feeder coverage >= ``theta_full``); DT (its DT meter pushed, or DT coverage >=
``theta_full``); incomer (coverage >= ``theta_full``: full; every circuit of the incomer partially dark: partial);
circuit (coverage >= ``theta_full``: full; >= ``theta_part`` with at least ``n_min`` dark meters: partial).  Lower
coverage is spill (GIS errors) and is ignored.  A partial operation names its phase(s) by its dark subset;
**phase groups** learned from tune-half incidents (meters of one circuit that went dark together in a single-phase
incident) expand a partial dark subset to the whole learned group.  After the next daily log read, the incident is
re-located with the log entries added (the log-confirmed decision).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

LAST_GASP_BIT = 85
EV_POWER_FAIL = 101
GROUP_LEARN_MAX_COVERAGE = 0.5      # learn only from partial incidents of coverage <= 0.5 (likely one phase) [our choice]
GROUP_MERGE_JACCARD = 0.5           # a new dark subset joins a learned group at Jaccard >= 0.5 [our choice]
GROUP_EXPAND_SHARE = 0.25           # a learned group is added when >= 25 % of its known meters are dark [our choice]
LOG_SLACK_S = 60.0                  # log entries carry minutes (IS 15959-2 Table A25 note 4)


@dataclass(frozen=True)
class LocParams:
    """Tunable settings (tuned on the tune half only).  Deviation from the gate design, before results: the
    planned spill share ``theta_spill`` is replaced by ``n_min`` (the minimum dark meters for a partial circuit
    call); spill is handled by ``theta_part`` because a GIS error moves a meter only within its DT."""
    window_s: float = 120.0
    theta_full: float = 0.8
    theta_part: float = 0.2
    n_min: int = 2
    use_groups: bool = True


@dataclass
class Grid:
    """The GIS as index arrays (rows in roster order)."""
    circuits: list
    incomers: list
    dts: list
    c_of_row: np.ndarray            # (n,) GIS circuit index of every meter
    inc_of_c: np.ndarray            # (nc,)
    dt_of_inc: np.ndarray           # (ni,)
    members_c: list                 # GIS rows per circuit
    members_inc: list
    members_dt: list

    @classmethod
    def from_tables(cls, gis: pd.DataFrame, devices: pd.DataFrame) -> "Grid":
        circ = devices[devices.kind == "circuit"]
        inc = devices[devices.kind == "incomer"]
        circuits, incomers = list(circ.device), list(inc.device)
        dts = sorted(devices.dt.unique())
        ci = {c: k for k, c in enumerate(circuits)}
        ii = {c: k for k, c in enumerate(incomers)}
        di = {d: k for k, d in enumerate(dts)}
        g = gis.sort_values("row")
        if not np.array_equal(g.row.to_numpy(), np.arange(len(g))):
            raise ValueError("GIS rows must be the roster rows 0..n-1")
        c_of_row = g.circuit.map(ci).to_numpy(int)
        inc_of_c = circ.incomer.map(ii).to_numpy(int)
        dt_of_inc = inc.dt.map(di).to_numpy(int)
        mc = [np.flatnonzero(c_of_row == k) for k in range(len(circuits))]
        inc_of_row = inc_of_c[c_of_row]
        mi = [np.flatnonzero(inc_of_row == k) for k in range(len(incomers))]
        dt_of_row = dt_of_inc[inc_of_row]
        md = [np.flatnonzero(dt_of_row == k) for k in range(len(dts))]
        return cls(circuits, incomers, dts, c_of_row, inc_of_c, dt_of_inc, mc, mi, md)

    @property
    def n(self) -> int:
        return len(self.c_of_row)


@dataclass
class Op:
    level: str                       # feeder | dt | incomer | circuit
    device: str
    partial: bool
    dark: np.ndarray                 # predicted dark rows (full: every GIS member; partial: the dark subset, expanded)
    coverage: float
    raw: np.ndarray = field(default_factory=lambda: np.empty(0, int))   # dark subset before group expansion


@dataclass
class Incident:
    t_first: pd.Timestamp            # first Last Gasp arrival
    t_decision: pd.Timestamp         # window close
    ops: list
    t_log: Optional[pd.Timestamp] = None
    ops_log: list = field(default_factory=list)
    n_last_gasp: int = 0


def _expand(c: int, s: np.ndarray, known: np.ndarray, groups: Optional[dict]) -> np.ndarray:
    if not groups or c not in groups:
        return s
    out = set(int(x) for x in s)
    for g in groups[c]:
        gk = g[known[g]]
        if len(gk) and len(np.intersect1d(gk, s)) >= GROUP_EXPAND_SHARE * len(gk):
            out.update(int(x) for x in g)
    return np.array(sorted(out), int)


def locate(dark: np.ndarray, dt_pushed: set, known: np.ndarray, grid: Grid, p: LocParams,
           groups: Optional[dict] = None) -> list:
    """Operated device(s) explaining the dark rows ``dark`` (and DT meters ``dt_pushed``), given ``known`` (n,)."""
    nc = len(grid.circuits)
    is_dark = np.zeros(grid.n, bool)
    is_dark[dark] = True
    kd = known | is_dark                            # a meter that pushed was online that day
    nk_c = np.bincount(grid.c_of_row[kd], minlength=nc).astype(float)
    nd_c = np.bincount(grid.c_of_row[is_dark], minlength=nc).astype(float)
    nk_i = np.bincount(grid.inc_of_c, weights=nk_c, minlength=len(grid.incomers))
    nd_i = np.bincount(grid.inc_of_c, weights=nd_c, minlength=len(grid.incomers))
    nk_d = np.bincount(grid.dt_of_inc, weights=nk_i, minlength=len(grid.dts))
    nd_d = np.bincount(grid.dt_of_inc, weights=nd_i, minlength=len(grid.dts))
    cov = lambda d, k: d / k if k > 0 else 0.0
    if len(dt_pushed) == len(grid.dts) or cov(nd_d.sum(), nk_d.sum()) >= p.theta_full:
        return [Op("feeder", "feeder", False, np.arange(grid.n), cov(nd_d.sum(), nk_d.sum()))]
    ops = []
    use_groups = groups if p.use_groups else None
    for k, dname in enumerate(grid.dts):
        if nd_d[k] == 0 and dname not in dt_pushed:
            continue
        if dname in dt_pushed or cov(nd_d[k], nk_d[k]) >= p.theta_full:
            ops.append(Op("dt", dname, False, grid.members_dt[k], cov(nd_d[k], nk_d[k])))
            continue
        for i in np.flatnonzero((grid.dt_of_inc == k) & (nd_i > 0)):
            ci = np.flatnonzero(grid.inc_of_c == i)
            if cov(nd_i[i], nk_i[i]) >= p.theta_full:
                ops.append(Op("incomer", grid.incomers[i], False, grid.members_inc[i], cov(nd_i[i], nk_i[i])))
                continue
            live = ci[nk_c[ci] > 0]
            part = [(cov(nd_c[c], nk_c[c]) >= p.theta_part and nd_c[c] >= p.n_min) for c in live]
            if len(live) >= 2 and all(part) and cov(nd_i[i], nk_i[i]) >= p.theta_part:
                raw = grid.members_inc[i][is_dark[grid.members_inc[i]]]
                exp = np.unique(np.concatenate(
                    [_expand(c, grid.members_c[c][is_dark[grid.members_c[c]]], kd, use_groups) for c in live]))
                ops.append(Op("incomer", grid.incomers[i], True, exp, cov(nd_i[i], nk_i[i]), raw))
                continue
            for c in ci[nd_c[ci] > 0]:
                cc = cov(nd_c[c], nk_c[c])
                if cc >= p.theta_full:
                    ops.append(Op("circuit", grid.circuits[c], False, grid.members_c[c], cc))
                elif cc >= p.theta_part and nd_c[c] >= p.n_min:
                    raw = grid.members_c[c][is_dark[grid.members_c[c]]]
                    ops.append(Op("circuit", grid.circuits[c], True, _expand(c, raw, kd, use_groups), cc, raw))
    return ops


def incidents(pushes: pd.DataFrame, window_s: float) -> list:
    """Group Last Gasp arrivals: (t_first, consumer rows, DT names, min and max consumer t_rtc)."""
    lg = pushes[pushes.bit == LAST_GASP_BIT].sort_values("arrival", kind="stable")
    arr = lg.arrival.to_numpy()
    out, i, n = [], 0, len(lg)
    w = np.timedelta64(int(round(window_s * 1e9)), "ns")
    while i < n:
        j = int(np.searchsorted(arr, arr[i] + w, side="right"))
        g = lg.iloc[i:j]
        c = g[g.src == "c"]
        out.append((pd.Timestamp(arr[i]), np.unique(c.row.to_numpy(int)), set(g.dt[g.src == "dt"]),
                    c.t_rtc.min() if len(c) else None, c.t_rtc.max() if len(c) else None))
        i = j
    return out


def run(pushes: pd.DataFrame, logs: pd.DataFrame, reach: np.ndarray, t0: pd.Timestamp, grid: Grid, p: LocParams,
        detection_s: float, groups: Optional[dict] = None, with_log: bool = True) -> list:
    """Locate every incident in a push stream; ``reach`` (n, n_days) True = the meter answered reads that day."""
    res = []
    lg101 = None
    if with_log and len(logs):
        lg101 = logs[logs.ev == EV_POWER_FAIL].sort_values("t_min", kind="stable")
        lg_t = lg101.t_min.to_numpy("datetime64[ns]")
        lg_av = pd.to_datetime(lg101.available_at).to_numpy("datetime64[ns]")
        lg_row = lg101.row.to_numpy(int)
    for t_first, rows, dts, rtc0, rtc1 in incidents(pushes, p.window_s):
        day = int((t_first.normalize() - t0).days)
        known = reach[:, min(max(day, 0), reach.shape[1] - 1)]
        inc = Incident(t_first, t_first + pd.Timedelta(seconds=p.window_s),
                       locate(rows, dts, known, grid, p, groups), n_last_gasp=len(rows) + len(dts))
        if lg101 is not None and rtc0 is not None:
            t_read = inc.t_decision.normalize() + pd.Timedelta(days=1)
            lo = rtc0 - pd.Timedelta(seconds=detection_s + LOG_SLACK_S)
            hi = rtc1 - pd.Timedelta(seconds=detection_s - LOG_SLACK_S)
            a = np.searchsorted(lg_t, np.datetime64(lo), side="left")
            b = np.searchsorted(lg_t, np.datetime64(hi), side="right")
            ok = lg_av[a:b] <= np.datetime64(t_read)                  # NaT (never read) compares False
            rows_log = np.union1d(rows, lg_row[a:b][ok])
            inc.t_log = t_read
            inc.ops_log = locate(rows_log, dts, known, grid, p, groups)
        res.append(inc)
    return res


def learn_groups(incs: list) -> dict:
    """Phase groups from (tune-half) incidents: per circuit, the dark subsets of partial circuit operations with
    coverage <= 0.5, merged when their Jaccard >= 0.5."""
    groups: dict = {}
    circuit_index: dict = {}
    for inc in incs:
        for op in inc.ops:
            if op.level != "circuit" or not op.partial or op.coverage > GROUP_LEARN_MAX_COVERAGE:
                continue
            gl = groups.setdefault(op.device, [])
            s = op.raw
            for k, g in enumerate(gl):
                inter = len(np.intersect1d(g, s))
                if inter / len(np.union1d(g, s)) >= GROUP_MERGE_JACCARD:
                    gl[k] = np.union1d(g, s)
                    break
            else:
                gl.append(np.array(s, int))
    return groups


def groups_by_index(groups: dict, grid: Grid) -> dict:
    """Learned groups keyed by GIS circuit index (as :func:`locate` uses them)."""
    ci = {c: k for k, c in enumerate(grid.circuits)}
    return {ci[c]: g for c, g in groups.items() if c in ci}


# --------------------------------------------------------------------------------------------------------------
# Customer-call baseline (same GIS; no meter data)
# --------------------------------------------------------------------------------------------------------------

def call_baseline(calls: pd.DataFrame, grid: Grid, window_s: float) -> list:
    """Each call incident (first call + ``window_s``) names the smallest GIS device holding every caller.  Calls
    give no phase.  Returns incidents with one full operation each."""
    out = []
    if not len(calls):
        return out
    t = calls.t_call.to_numpy()
    w = np.timedelta64(int(round(window_s * 1e9)), "ns")
    i, n = 0, len(calls)
    while i < n:
        j = int(np.searchsorted(t, t[i] + w, side="right"))
        rows = np.unique(calls.row.to_numpy(int)[i:j])
        c = np.unique(grid.c_of_row[rows])
        inc = np.unique(grid.inc_of_c[c])
        dts = np.unique(grid.dt_of_inc[inc])
        if len(c) == 1:
            op = Op("circuit", grid.circuits[c[0]], False, grid.members_c[c[0]], np.nan)
        elif len(inc) == 1:
            op = Op("incomer", grid.incomers[inc[0]], False, grid.members_inc[inc[0]], np.nan)
        elif len(dts) == 1:
            op = Op("dt", grid.dts[dts[0]], False, grid.members_dt[dts[0]], np.nan)
        else:
            op = Op("feeder", "feeder", False, np.arange(grid.n), np.nan)
        t_first = pd.Timestamp(t[i])
        out.append(Incident(t_first, t_first + pd.Timedelta(seconds=window_s), [op], n_last_gasp=0))
        i = j
    return out
