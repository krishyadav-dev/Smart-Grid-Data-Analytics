"""F1 + F6 (paper revision fix package f1): time-shape rules and zone / type robustness around the frozen
v2 fault engine.  Plan: ``results/final/revision/revision_fix_plan.md`` sections F1 and F6.

The frozen engine (:mod:`src.analytics.fault_engine`, parameters ``config/layer3_params_v2.yaml``) is
called unchanged: every burst is first analysed by ``fault_engine.analyse``; this layer then rebuilds the
three detection signals of the burst (IS 17036 dip / interruption, swell, current rise) as sample masks,
applies the rules below, writes the result back into a copy of the engine's ``Analysis`` and calls the
engine's own ``merge`` and ``finalise``.  The rules never read labels or record identifiers; bursts are
associated by time only, as in the engine.

Per burst
- **R1** (E1): a current rise counts only at the feeder-head meter.
- **R2** (E1, burst level): a burst whose 50 pre-trigger samples are all below 5 % of V_ref is an
  energisation (restoration), not a detection.
- **R2x** (new, switch-onto-fault exception to R2): a dead-pre burst whose meter loses supply again later
  in the record (every phase below 5 % for at least m consecutive samples after it was energised) is kept
  as a detection: a feeder or DT that is energised and then de-energised within one record was switched
  onto a fault and tripped.  For such a burst the dip depth (F6) is taken against 100 % of V_ref, since its
  pre-window carries no voltage.
- **R4 persistence**: each signal counts only on runs that start with at least ``m`` consecutive 10 ms
  samples; a recovery (signal absent) must also hold for ``m`` samples to end a started run (shorter gaps
  inside a started run are bridged; see :func:`persistent`).  The depth quantities use the same persistence: the lowest voltage held for m samples
  (minimum of the m-sample moving maximum) and the highest current held for m samples (maximum of the
  m-sample moving minimum).  With ``m = 1`` and every other rule off, the engine's own analysis is
  reproduced exactly (unit test).
- **R7 load-aware current criterion** (head only): a phase rises if I > rho* x I_pre (frozen) **or**
  I - I_pre >= dI*, with I_pre > 0.  dI* is a stated fraction of the relay pickup (see :func:`dI_star`).
  Type phases: the rho* phases as frozen; only if no phase passes rho*, the dI* phases.
- **R5 decay** (head only): every persistent head rise run is tested in consecutive windows of T ms from
  its onset: the excess current (max over phases of I - I_pre, mean of the first m samples of a window)
  must fall to at most q times its value at the previous window start, window after window, until the run
  ends.  If it does, at least one full window of decay was seen while the run continued, and the breaker
  never opens (all head phases 0 A) during the run or within m samples after it, the run is an
  energising transient (a rise that simply ends, e.g. a fuse-cleared fault, is not): it is removed, and every dip or swell run of any meter that lies entirely inside
  that interval (plus one coincidence window on each side) is removed too.  If the excess stops decaying
  while still above the threshold, or the breaker opens, or the record ends first, the run is a fault
  rise and stays (no delay to its onset; the decision needs up to T ms of samples, reported as latency).

Per merged event (after the engine's merge and finalise)
- **R3** (E1): no IS 17036 dip / interruption at any member and no head current rise -> power-quality event.
- **R6 single-DT event**: exactly one member, a DT meter, detected by an IS 17036 dip (not an
  interruption), whose own current rose above rho* x its pre-event current -> LV / PQ event.
- **F6 zone**: DT set = DTs whose (persistent) dip is at least (1 - eps) x the deepest dip, eps from the
  network model's impedances (:func:`zone_eps`); zone = zone of the set's most upstream common node.
  Ambiguity: the zone set over every inclusion threshold within +/- b_zone pp of the threshold, plus, when
  the breaker tripped and DT meters are absent from the event, the zone with each absent DT included.
- **F6 type**: LL / LLG decided by the frozen balance tolerance; if |balance - tol| < b_type the answer is
  the set {LL, LLG}.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Iterable, Optional

import numpy as np

from src.analytics import fault_engine as E
from src.analytics import zones as Z
from src.revision import fault_rules as R1R3

DEAD_PCT = 5.0                       # IS 17036 Cl. 3.19 (engine INTERRUPTION_PCT)
N_DT = 13


@dataclass(frozen=True)
class RuleConfig:
    m: int = 1                       # R4 persistence (samples)
    r2x: bool = True                 # switch-onto-fault exception to R2
    r5: bool = True
    T_ms: int = 100                  # R5 window
    q: float = 0.5                   # R5 decay fraction per window
    dI_star_a: Optional[float] = None    # R7 (None = off)
    r6: bool = True
    eps: Optional[float] = None      # F6 relative zone margin (None = frozen absolute delta)
    b_zone_pp: float = 0.0           # F6 zone ambiguity bound (pp of V_ref)
    b_type: float = 0.0              # F6 type ambiguity bound (balance ratio)
    missing_dt_ambiguity: bool = True

    @staticmethod
    def frozen_equivalent() -> "RuleConfig":
        """Every new rule off and m = 1: R1 + R2 (burst level) + R3 only, engine analysis otherwise."""
        return RuleConfig(m=1, r2x=False, r5=False, dI_star_a=None, r6=False, eps=None, b_zone_pp=0.0,
                          b_type=0.0, missing_dt_ambiguity=False)


# --------------------------------------------------------------------------------------------------
# Mask helpers
# --------------------------------------------------------------------------------------------------

def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """[(start, end)] inclusive index pairs of the True runs."""
    m = np.asarray(mask, bool)
    if not m.any():
        return []
    d = np.diff(np.r_[0, m.astype(np.int8), 0])
    s = np.flatnonzero(d == 1)
    e = np.flatnonzero(d == -1) - 1
    return list(zip(s.tolist(), e.tolist()))


def persistent(mask: np.ndarray, m: int) -> np.ndarray:
    """R4 as a two-state hysteresis: a run starts only on at least m consecutive True samples; once
    started, it ends only when the signal is absent for at least m consecutive samples (shorter gaps are
    bridged, and the run then continues with the next True samples of any length).  Isolated short hits
    that are not part of a started run never count, however close together they are.  m = 1 returns the
    mask unchanged.

    (Development fix, 28 Dec, before pre-registration: the first version bridged every gap shorter than m
    before testing run lengths, so sparse single-sample noise hits closer than m samples merged into long
    runs; seen on the 5 % development noise draws.)"""
    x = np.asarray(mask, bool).copy()
    if m <= 1:
        return x
    out = np.zeros_like(x)
    cur = None
    for s, e in runs(x):
        if cur is not None:
            if s - cur[1] - 1 < m:
                cur = (cur[0], e)                   # recovery shorter than m: the run continues
                continue
            out[cur[0]:cur[1] + 1] = True           # recovery held m samples: the run ended
            cur = None
        if e - s + 1 >= m:
            cur = (s, e)                            # onset: m consecutive samples
    if cur is not None:
        out[cur[0]:cur[1] + 1] = True
    return out


def moving_max(x: np.ndarray, m: int) -> np.ndarray:
    """(n - m + 1, ...) maximum over each window of m consecutive rows (m = 1: x itself)."""
    if m <= 1 or len(x) < m:
        return x
    w = np.lib.stride_tricks.sliding_window_view(x, m, axis=0)
    return w.max(axis=-1)


def moving_min(x: np.ndarray, m: int) -> np.ndarray:
    if m <= 1 or len(x) < m:
        return x
    w = np.lib.stride_tricks.sliding_window_view(x, m, axis=0)
    return w.min(axis=-1)


# --------------------------------------------------------------------------------------------------
# Per-burst analysis
# --------------------------------------------------------------------------------------------------

@dataclass
class BurstF1:
    b: E.Burst
    raw: E.Analysis                  # frozen engine analysis
    dead_pre: bool
    reinterrupted: bool
    restoration: bool                # R2 applies (dead pre and not R2x-kept)
    dip: np.ndarray                  # persistent masks (n,)
    swell: np.ndarray
    rise: np.ndarray                 # head only (R1)
    transient_runs: list = field(default_factory=list)   # head R5: [(k_start, k_end)]
    a: Optional[E.Analysis] = None   # analysis after the rules


def _reinterrupted(u: np.ndarray, m: int) -> bool:
    """R2x: after the first energised sample past the pre-window, a later run of >= m samples with every
    phase below 5 %."""
    alive = u.max(axis=1) >= DEAD_PCT
    idx = np.flatnonzero(alive[E.N_PRE:])
    if not idx.size:
        return False
    e0 = E.N_PRE + int(idx[0])
    dead = persistent((u < DEAD_PCT).all(axis=1), m)
    return bool(dead[e0:].any())


def prepare(b: E.Burst, params: E.Params, cfg: RuleConfig) -> BurstF1:
    raw = E.analyse(b, params.rho_star)
    u = 100.0 * b.v / b.v_ref
    m = cfg.m
    dead = R1R3.dead_pre(b)
    reint = dead and cfg.r2x and _reinterrupted(u, m)
    restoration = dead and not reint
    dip = persistent(u.min(axis=1) < E.DIP_PCT, m) if raw.kind != "no_dip" else np.zeros(len(u), bool)
    swell = persistent(u.max(axis=1) > E.SWELL_PCT, m)
    rise = np.zeros(len(u), bool)
    if b.role == "feeder_head":
        rise = persistent(_rise_phase(b, params, cfg).any(axis=1), m)
    return BurstF1(b, raw, dead, reint, restoration, dip, swell, rise)


def _i_pre(b: E.Burst) -> np.ndarray:
    return b.i[: min(E.N_PRE, len(b.i))].mean(axis=0)


def _rise_phase(b: E.Burst, params: E.Params, cfg: RuleConfig) -> np.ndarray:
    """(n, 3) per-phase rise: frozen rho* criterion, or R7 dI* criterion; I_pre > 0 (engine rule)."""
    ip = _i_pre(b)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = (b.i > params.rho_star * ip) & (ip > 0)
        if cfg.dI_star_a is not None:
            r |= ((b.i - ip) >= cfg.dI_star_a) & (ip > 0)
    return r


def decay_transient(b: E.Burst, run: tuple[int, int], cfg: RuleConfig) -> bool:
    """R5 on one persistent head rise run (module docstring)."""
    k0, k1 = run
    ip = _i_pre(b)
    exc = (b.i - ip).max(axis=1)
    open_ = (b.i == 0.0).all(axis=1)
    n = len(exc)
    ts = max(1, int(round(cfg.T_ms / E.SAMPLE_MS)))
    m = max(1, cfg.m)
    if open_[k0:min(n, k1 + 1 + m)].any():
        return False                                 # the breaker opened during or at the end of the rise
    s = k0
    confirmed = 0
    while True:
        s_next = s + ts
        if s_next > k1:                              # the run ended inside this window: decayed out, if
            return confirmed >= 1                    # at least one full window of decay was seen first
        if s_next + m > n:
            return False                             # record ends before the decay is confirmed
        e_now = float(exc[s:s + m].mean())
        e_next = float(exc[s_next:s_next + m].mean())
        if not (e_now > 0 and e_next <= cfg.q * e_now):
            return False                             # stopped decaying while still above the threshold
        confirmed += 1
        s = s_next


def _first_run_end(mask: np.ndarray) -> tuple[Optional[int], Optional[int]]:
    rr = runs(mask)
    return (rr[0][0], rr[0][1]) if rr else (None, None)


def _first_last(mask: np.ndarray) -> tuple[Optional[int], Optional[int]]:
    idx = np.flatnonzero(mask)
    return (int(idx[0]), int(idx[-1])) if idx.size else (None, None)


def finish(x: BurstF1, params: E.Params, cfg: RuleConfig) -> E.Analysis:
    """Write the rule-filtered signals into a copy of the engine analysis."""
    b, a = x.b, x.raw
    if x.restoration:
        return replace(a, detected=False, by=(), onset_k=None, last_k=None)
    m = cfg.m
    u = 100.0 * b.v / b.v_ref
    n = len(u)
    by, ons, lasts = [], [], []
    o, l = _first_run_end(x.dip)                     # engine: end of the dip = first recovery - 1
    if o is not None:
        by.append("is17036"); ons.append(o); lasts.append(l)
    o, l = _first_last(x.swell)
    if o is not None:
        by.append("swell"); ons.append(o); lasts.append(l)
    o, l = _first_last(x.rise)
    if o is not None:
        by.append("current_rise"); ons.append(o); lasts.append(l)
    # depth quantities with the same persistence (m = 1: engine values)
    post = np.arange(n) >= E.N_PRE
    allint = (u < E.INTERRUPTION_PCT).all(axis=1)
    fs = post & ~allint
    if not fs.any():
        fs = post
    u_pre = np.full(3, 100.0) if x.dead_pre else u[: min(E.N_PRE, n)].mean(axis=0)
    uf = u[fs]
    u_min = moving_max(uf, m).min(axis=0) if len(uf) else u_pre.copy()
    ip = b.i[post] if post.any() else b.i
    i_fmax = moving_min(ip, m).max(axis=0)
    ipre = _i_pre(b)
    oc = a.oc_phases                                 # DT meters: unused by the type step (R1)
    if b.role == "feeder_head":
        with np.errstate(divide="ignore", invalid="ignore"):
            rho_m = np.where(ipre > 0, moving_min(b.i, m).max(axis=0) / ipre, np.nan)
        oc = "".join(p for j, p in enumerate("abc") if np.isfinite(rho_m[j]) and rho_m[j] > params.rho_star)
        if not oc and cfg.dI_star_a is not None and x.rise.any():
            d_m = moving_min(b.i - ipre, m).max(axis=0)
            oc = "".join(p for j, p in enumerate("abc") if ipre[j] > 0 and d_m[j] >= cfg.dI_star_a)
        if not x.rise.any():
            oc = ""
    dip_ph = "".join(p for j, p in enumerate("abc") if u_min[j] < E.DIP_PCT)
    return replace(a, detected=bool(by), by=tuple(by), onset_k=min(ons) if ons else None,
                   last_k=max(lasts) if lasts else None, oc_phases=oc, dip_phases=dip_ph,
                   i_fault_max=i_fmax, u_pre=u_pre, u_min_fault=u_min,
                   dip_pp=float(np.max(u_pre - u_min)))


def analyse_all(docs: Iterable[dict], params: E.Params, cfg: RuleConfig) -> list[BurstF1]:
    """Two passes: per-burst masks; R5 transient intervals at the head (absolute ms) remove the head's
    transient rise runs and every dip / swell run lying inside such an interval."""
    xs = [prepare(E.burst_from_doc(d), params, cfg) for d in docs]
    w = params.coincidence_samples * E.SAMPLE_MS
    intervals = []
    if cfg.r5:
        for x in xs:
            if x.b.role != "feeder_head" or not x.rise.any():
                continue
            keep = x.rise.copy()
            for run in runs(x.rise):
                if decay_transient(x.b, run, cfg):
                    keep[run[0]:run[1] + 1] = False
                    x.transient_runs.append(run)
                    intervals.append((x.b.t0_ms + run[0] * E.SAMPLE_MS - w, x.b.t0_ms + run[1] * E.SAMPLE_MS + w))
            x.rise = keep
        if intervals:
            for x in xs:
                for name in ("dip", "swell"):
                    mk = getattr(x, name)
                    for s, e in runs(mk):
                        t_s, t_e = x.b.t0_ms + s * E.SAMPLE_MS, x.b.t0_ms + e * E.SAMPLE_MS
                        if any(a <= t_s and t_e <= b_ for a, b_ in intervals):
                            mk[s:e + 1] = False
    for x in xs:
        x.a = finish(x, params, cfg)
    return xs


# --------------------------------------------------------------------------------------------------
# F6: zone margin from the network model, zone and type sets
# --------------------------------------------------------------------------------------------------

def zone_separations(net) -> dict:
    """Fixed procedure (F6): on the solved network model, the positive-sequence Thevenin matrix Z1 gives,
    for a fault at 11 kV bus k, the dip ratio of DT j as r_jk = |Z1[hv_j, k]| / |Z1[k, k]|.  The 'inside'
    DTs are those at or downstream of k; the competing DTs are those whose inclusion would move the most
    upstream common node of the inside set into another zone.  s_k = 1 - max(competing r) / min(inside r).
    Returns {bus: s_k} for every fault bus that has inside and competing DTs."""
    from src.data_source import faults as F
    sn = F.build_sequence_network(net)
    d = net["dts"]
    dts = [(str(j.name), str(j.bus), int(sn.lookup[int(j.hv_bus)])) for j in d.itertuples()]
    out = {}
    for k in F.fault_buses(net):
        kb = int(sn.lookup[int(net.bus.index[net.bus.name == k][0])])
        zkk = abs(sn.z[1][kb, kb])
        inside = [t for t in dts if k in Z.path_to_root(t[1])]
        if not inside:
            continue
        node = Z.common_upstream_node([t[1] for t in inside])
        zone = Z.zone_of_bus(node)
        comp = [t for t in dts if t not in inside
                and Z.zone_of_bus(Z.common_upstream_node([node, t[1]])) != zone]
        if not comp:
            continue
        r_in = min(abs(sn.z[1][t[2], kb]) / zkk for t in inside)
        r_out = max(abs(sn.z[1][t[2], kb]) / zkk for t in comp)
        out[k] = 1.0 - r_out / r_in
    return out


def zone_eps(net, kappa: float) -> dict:
    s = zone_separations(net)
    k_min = min(s, key=s.get)
    return {"separations": s, "s_min": s[k_min], "s_min_bus": k_min, "kappa": kappa, "eps": kappa * s[k_min]}


def zone_answer(dts: list[E.Analysis], cfg: RuleConfig, params: E.Params, missing: list[str]) -> dict:
    """Single zone, zone set and DT set of one event (F6)."""
    if not dts:
        return {"zone": None, "node": None, "set": (), "zones": ()}
    if cfg.eps is None:
        loc = E.locate(dts, params.delta_pp)
        return {"zone": loc["zone"], "node": loc["node"], "set": loc["set"], "zones": (loc["zone"],)}
    dip = {a.meter_id: a.dip_pp for a in dts}
    dmax = max(dip.values())

    def zone_at(thr):
        sel = sorted(mid for mid, x in dip.items() if x >= min(thr, dmax))
        node = Z.common_upstream_node([Z.bus_of_meter(mid) for mid in sel])
        return Z.zone_of_bus(node), node, tuple(sel)

    thr = dmax - cfg.eps * abs(dmax)
    zone, node, sel = zone_at(thr)
    zones = {zone}
    if cfg.b_zone_pp > 0:
        lo, hi = thr - cfg.b_zone_pp, thr + cfg.b_zone_pp
        for t in sorted({lo, hi} | {x for x in dip.values() if lo <= x <= hi}):
            zones.add(zone_at(t)[0])
    if cfg.missing_dt_ambiguity and missing:
        for mid in missing:
            nd = Z.common_upstream_node([Z.bus_of_meter(x) for x in sel] + [Z.bus_of_meter(mid)])
            zones.add(Z.zone_of_bus(nd))
    return {"zone": zone, "node": node, "set": sel, "zones": tuple(sorted(zones))}


def type_answer(head: Optional[E.Analysis], params: E.Params, cfg: RuleConfig) -> dict:
    if head is None:
        return {"ftype": None, "types": (), "balance": None}
    t = E.fault_type(head, params.balance_tol)
    phases = head.oc_phases or head.dip_phases
    bal = None
    types = (t,) if t else ()
    if len(phases) == 2:
        i = [head.i_fault_max["abc".index(p)] for p in phases]
        bal = abs(i[0] - i[1]) / max(i) if max(i) > 0 else 0.0
        if cfg.b_type > 0 and abs(bal - params.balance_tol) < cfg.b_type:
            types = ("LL", "LLG")
    return {"ftype": t, "types": types, "balance": bal}


# --------------------------------------------------------------------------------------------------
# Batch
# --------------------------------------------------------------------------------------------------

@dataclass
class F1Result:
    faults: list = field(default_factory=list)        # finalised fault events (zone/type sets in .f6)
    pq_events: list = field(default_factory=list)     # R3
    lv_events: list = field(default_factory=list)     # R6
    restorations: list = field(default_factory=list)  # R2 analyses
    transients: list = field(default_factory=list)    # R5 head runs: (meter, t_start_ms, t_end_ms)
    analyses: list = field(default_factory=list)      # after the rules
    raw: list = field(default_factory=list)


def run_batch(docs: Iterable[dict], params: E.Params, relay: E.Relay, cfg: RuleConfig,
              dt_meter_ids: Optional[list[str]] = None, mode: str = "open") -> F1Result:
    """Frozen engine + R1, R2/R2x, R3, R4-R7 and F6 on burst documents."""
    docs = list(docs)
    xs = analyse_all(docs, params, cfg)
    res = F1Result()
    res.raw = [x.raw for x in xs]
    res.analyses = [x.a for x in xs]
    for x in xs:
        if x.restoration:
            res.restorations.append(x.a)
        for r in x.transient_runs:
            res.transients.append((x.b.meter_id, x.b.t0_ms + r[0] * E.SAMPLE_MS, x.b.t0_ms + r[1] * E.SAMPLE_MS))
    raw_of = {id(x.a): x.raw for x in xs}
    if dt_meter_ids is None:
        from src.analytics import meters as M
        dt_meter_ids = [mm.meter_id for mm in M.dt_meters()]
    for ev in E.merge(res.analyses, params.coincidence_samples, mode):
        ev = E.finalise(ev, params, relay)
        head = next((a for a in ev.members if a.role == "feeder_head"), None)
        dip = any("is17036" in a.by for a in ev.members)
        head_oc = head is not None and "current_rise" in head.by
        if not dip and not head_oc:
            res.pq_events.append(ev)                                    # R3
            continue
        if cfg.r6 and len(ev.members) == 1 and ev.members[0].role == "dt":
            a = ev.members[0]
            ra = raw_of[id(a)]
            if a.by == ("is17036",) and ra.kind != "interruption" and np.isfinite(ra.rho).any() \
                    and float(np.nanmax(ra.rho)) > params.rho_star:
                res.lv_events.append(ev)                                # R6
                continue
        dts = [a for a in ev.members if a.role == "dt"]
        present = {a.meter_id for a in dts}
        missing = [mid for mid in dt_meter_ids if mid not in present] if ev.clearing_ms is not None else []
        za = zone_answer(dts, cfg, params, missing)
        ta = type_answer(head, params, cfg)
        ev.zone, ev.zone_node, ev.zone_set = za["zone"], za["node"], za["set"]
        ev.f6 = {"zones": za["zones"], "types": ta["types"], "balance": ta["balance"], "missing_dts": missing}
        res.faults.append(ev)
    return res
