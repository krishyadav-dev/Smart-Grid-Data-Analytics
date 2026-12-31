"""F7b (round 2 of F7): zone answers from DT dips with margins derived from the network model.

The frozen engine's Step 7 (``fault_engine.locate``) takes every DT whose dip is within an absolute margin
delta (1.75 pp, tuned on the 13-node tune half) of the deepest dip and answers the zone of the set's most
upstream common node (CUN).  This module re-computes the zone answer of an already finalised engine event
from its DT members' dips (``Analysis.dip_pp``) under other margin rules; the engine itself is not changed.

Network-model quantities (fixed procedure, no fault draw):

- ``r[k][j]`` = |Z1[j, k]| / |Z1[k, k]| for 11 kV fault bus k and DT bus j, from the positive-sequence
  Thevenin matrix of the solved network (``faults.build_sequence_network``), as in F6
  (``f1_rules.zone_separations``).  In a radial feeder the dip change at j for a fault at k is Z1[j, k] I_f,
  so ``r`` is the dip of DT j relative to the dip at k, independent of the fault current and of Rf.
- :func:`intervals`: for each fault bus k, the ideal relative-margin interval [lo_k, hi_k): with the model
  ratios as dips, a relative margin eps (set = DTs with ratio >= (1 - eps) x the largest) gives the zone of
  k exactly for eps in [lo_k, hi_k).  lo_k > 0 when the zone needs a DT above k to be included (a DT-less
  trunk bus joined to its parent by a closed switch, e.g. 160 / 152 on the 123-node feeder); hi_k is the
  first margin that admits a DT moving the answer to another zone.  F6's separation s_k used the zone of the
  inside DTs' CUN as the target instead of the zone of k, so it gave s_k ~ 0 at such buses (cause analysis).

Rules (``answer``):

- ``abs``  : frozen Step 7, absolute margin delta pp.
- ``rel``  : relative margin eps (set = DTs with dip >= D - eps |D|, D the deepest dip), F6 form.
- ``local``: F7b rule.  Candidate fault buses are the buses on the path from the deepest DT's bus to the
  root (deepest first).  For candidate n the margin is the middle of n's own model interval,
  eps_n = (lo_n + hi_n) / 2; the first candidate whose set's CUN lies in n's zone is the answer
  ("self-consistent").  If none is, the answer of ``rel`` at the feeder's global eps is returned.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Optional

import numpy as np


# --------------------------------------------------------------------------------------------------
# Geometry (tree, zones, meter -> bus), independent of the engine's module-level look-ups
# --------------------------------------------------------------------------------------------------

@dataclass
class Geometry:
    parent: dict                     # bus -> parent bus (root -> None)
    zone: dict                       # bus -> zone id
    meter_bus: dict                  # DT meter id -> 11 kV bus
    root: str = "650"
    _paths: dict = field(default_factory=dict, repr=False)

    def path(self, bus: str) -> list[str]:
        bus = str(bus)
        p = self._paths.get(bus)
        if p is None:
            p = [bus]
            while self.parent.get(p[-1]) is not None:
                p.append(self.parent[p[-1]])
            self._paths[bus] = p
        return p

    def cun(self, buses: Iterable[str]) -> str:
        paths = [self.path(b) for b in buses]
        common = set(paths[0]).intersection(*map(set, paths[1:]))
        return next(b for b in paths[0] if b in common)

    def zone_of_set(self, meters: Iterable[str]) -> tuple[str, str]:
        node = self.cun([self.meter_bus[m] for m in meters])
        return self.zone[node], node


def geometry_current() -> Geometry:
    """Geometry of the zone table and roster the engine currently sees (bound 123-node or default 13-node)."""
    from src.analytics import meters as M
    from src.analytics import zones as Z
    t = Z.load()
    parent = {str(k): str(v) for k, v in t.tree.items()}
    parent[Z.ROOT_BUS] = None
    zone = {b: z.id for z in t.zones for b in z.buses}
    mb = {m.meter_id: str(Z.bus_of_meter(m.meter_id)) for m in M.dt_meters()}
    return Geometry(parent, zone, mb, Z.ROOT_BUS)


# --------------------------------------------------------------------------------------------------
# Network model: dip ratios and ideal margin intervals
# --------------------------------------------------------------------------------------------------

def model_ratios(net, fault_buses: Optional[list[str]] = None) -> dict:
    """{fault bus k: {DT 11 kV bus j: |Z1[j,k]| / |Z1[k,k]|}} on the solved network ``net``."""
    import pandapower as pp
    from src.data_source import faults as F
    if not hasattr(net, "res_bus_3ph") or net.res_bus_3ph.empty:
        pp.runpp_3ph(net)
    sn = F.build_sequence_network(net)
    z1 = sn.z[1]
    d = net["dts"]
    dtb = {}
    for j in d.itertuples():
        dtb[str(j.bus)] = int(sn.lookup[int(j.hv_bus)])
    fb = fault_buses if fault_buses is not None else F.fault_buses(net)
    out = {}
    for k in fb:
        kb = int(sn.lookup[int(net.bus.index[net.bus.name == k][0])])
        zkk = abs(z1[kb, kb])
        out[str(k)] = {j: float(abs(z1[jb, kb]) / zkk) for j, jb in dtb.items()}
    return out


def answers_by_margin(rel: dict, geo: Geometry) -> list[tuple[float, str, str]]:
    """For relative dips ``rel`` {meter: dip / deepest dip}, the piecewise-constant answer of the relative
    rule: [(eps_start, zone, node)] with eps_start ascending (the answer holds from eps_start to the next)."""
    e = {m: 1.0 - v for m, v in rel.items()}
    out = []
    for t in sorted(set(round(x, 12) for x in e.values())):
        sel = [m for m, x in e.items() if round(x, 12) <= t]
        z, node = geo.zone_of_set(sel)
        if not out or out[-1][1] != z or out[-1][2] != node:
            out.append((max(t, 0.0), z, node))
    return out


def intervals(ratios: dict, geo: Geometry) -> dict:
    """{fault bus k: {"lo", "hi", "zone"}}: ideal relative-margin interval giving the zone of k (first
    interval in eps); hi = 1.0 when no competing DT exists; buses with no correct margin get lo = hi = None."""
    out = {}
    meters = list(geo.meter_bus)
    for k, r in ratios.items():
        rr = {m: r[geo.meter_bus[m]] for m in meters}
        rmax = max(rr.values())
        rel = {m: v / rmax for m, v in rr.items()}
        steps = answers_by_margin(rel, geo)
        zk = geo.zone[k]
        lo = hi = None
        for i, (t, z, _) in enumerate(steps):
            if lo is None and z == zk:
                lo = t
                hi = 1.0
                for t2, z2, _ in steps[i + 1:]:
                    if z2 != zk:
                        hi = t2
                        break
                break
        out[k] = {"lo": lo, "hi": hi, "zone": zk}
    return out


def f6_separations(ratios: dict, geo: Geometry) -> dict:
    """F6's s_k (f1_rules.zone_separations) recomputed on ``ratios`` and ``geo`` (target = zone of the
    inside DTs' CUN), for the cause analysis."""
    out = {}
    dts = list(geo.meter_bus.items())
    for k, r in ratios.items():
        inside = [(m, b) for m, b in dts if k in geo.path(b)]
        if not inside:
            continue
        node = geo.cun([b for _, b in inside])
        zone = geo.zone[node]
        comp = [(m, b) for m, b in dts if (m, b) not in inside and geo.zone[geo.cun([node, b])] != zone]
        if not comp:
            continue
        r_in = min(r[b] for _, b in inside)
        r_out = max(r[b] for _, b in comp)
        out[k] = 1.0 - r_out / r_in
    return out


@dataclass
class ModelMargins:
    """Everything the F7b rule needs from one network model."""
    intervals: dict                  # bus -> {"lo", "hi", "zone"}
    eps_local: dict                  # bus -> (lo + hi) / 2 (buses with a correct interval)
    eps_global: float                # middle of [max lo, min hi] over buses (fallback)
    detail: dict

    @staticmethod
    def from_ratios(ratios: dict, geo: Geometry) -> "ModelMargins":
        iv = intervals(ratios, geo)
        ok = {k: v for k, v in iv.items() if v["lo"] is not None}
        loc = {k: 0.5 * (v["lo"] + v["hi"]) for k, v in ok.items()}
        lo_max = max(v["lo"] for v in ok.values())
        hi_min = min(v["hi"] for v in ok.values())
        g = 0.5 * (lo_max + hi_min) if lo_max < hi_min else 0.5 * hi_min
        unres = sorted(k for k, v in iv.items() if v["lo"] is None)
        k_lo = max(ok, key=lambda k: ok[k]["lo"])
        k_hi = min(ok, key=lambda k: ok[k]["hi"])
        return ModelMargins(iv, loc, g, {"lo_max": lo_max, "lo_max_bus": k_lo, "hi_min": hi_min, "hi_min_bus": k_hi,
                                         "global_feasible": bool(lo_max < hi_min), "unresolvable_buses": unres})


# --------------------------------------------------------------------------------------------------
# Rules on measured dips
# --------------------------------------------------------------------------------------------------

def answer_abs(dips: dict, geo: Geometry, delta_pp: float) -> tuple[str, str]:
    dmax = max(dips.values())
    return geo.zone_of_set([m for m, x in dips.items() if x >= dmax - delta_pp])


def answer_rel(dips: dict, geo: Geometry, eps: float) -> tuple[str, str]:
    dmax = max(dips.values())
    return geo.zone_of_set([m for m, x in dips.items() if x >= dmax - eps * abs(dmax)])


def answer_local(dips: dict, geo: Geometry, mm: ModelMargins, lam: Optional[float] = None,
                 cap: Optional[float] = None) -> dict:
    """Self-consistent local-margin rule (module docstring).  ``lam`` (None = interval middle) replaces
    the middle by lo + lam (hi' - lo); ``cap`` caps hi at hi' = min(hi, cap) (None = no cap)."""
    deepest = max(dips, key=lambda m: (dips[m], m))
    for n in geo.path(geo.meter_bus[deepest]):
        iv = mm.intervals.get(n)
        if iv is None or iv["lo"] is None:
            continue
        hi = iv["hi"] if cap is None else max(min(iv["hi"], cap), iv["lo"])
        eps = (0.5 * (iv["lo"] + hi)) if lam is None else iv["lo"] + lam * (hi - iv["lo"])
        z, node = answer_rel(dips, geo, eps)
        if z == geo.zone[n]:
            return {"zone": z, "node": node, "candidate": n, "eps": eps, "fallback": False}
    z, node = answer_rel(dips, geo, mm.eps_global)
    return {"zone": z, "node": node, "candidate": None, "eps": mm.eps_global, "fallback": True}


def zone_set_local(dips: dict, geo: Geometry, mm: ModelMargins, lam_lo: float = 0.25, lam_hi: float = 0.75,
                   cap: Optional[float] = None) -> list:
    """Ambiguity output: every zone answered by the local rule for lam in {lam_lo, 0.5, lam_hi}."""
    return sorted({answer_local(dips, geo, mm, lam, cap)["zone"] for lam in (lam_lo, 0.5, lam_hi)})


# --------------------------------------------------------------------------------------------------
# F7b final rule (chosen on development data; results/revision/f7b/solution_log.md)
# --------------------------------------------------------------------------------------------------

F7B_LAMBDA = 0.5                     # middle of the candidate's interval
F7B_CAP_X_HI_MIN = 1.0               # competitor side of every interval = the feeder's smallest separation


def answer_f7b(dips: dict, geo: Geometry, mm: ModelMargins) -> dict:
    """F7b: candidate n on the deepest DT's path to the root, eps_n = (lo_n + s*) / 2 with s* = min_k hi_k
    (eps_n = lo_n if lo_n >= s*); first self-consistent candidate; fallback eps_global."""
    return answer_local(dips, geo, mm, F7B_LAMBDA, F7B_CAP_X_HI_MIN * mm.detail["hi_min"])


def zone_set_f7b(dips: dict, geo: Geometry, mm: ModelMargins) -> list:
    """Ambiguity output of F7b (descriptive): zones answered at lam 0.25, 0.5 and 0.75 with the same cap."""
    return zone_set_local(dips, geo, mm, 0.25, 0.75, F7B_CAP_X_HI_MIN * mm.detail["hi_min"])


def oracle_resolvable(dips: dict, geo: Geometry, true_zone: str) -> bool:
    """True if some relative threshold on the measured dips gives the true zone (partition check)."""
    dmax = max(dips.values())
    rel = {m: (x / dmax if dmax > 0 else 0.0) for m, x in dips.items()}
    return any(z == true_zone for _, z, _ in answers_by_margin(rel, geo))


def mcnemar_one_sided(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    return float(sum(math.comb(n, i) for i in range(b, n + 1)) / 2 ** n)


def power_mcnemar(p_b: float, p_c: float, n: int, alpha: float = 0.05, sims: int = 0, rng=None) -> float:
    """Power of the exact one-sided McNemar test at n paired faults, given the per-fault probabilities of an
    engine-only-correct (p_b) and a baseline-only-correct (p_c) discordant pair: exact sum over the number
    of discordant pairs d ~ Bin(n, p_b + p_c) and b | d ~ Bin(d, p_b / (p_b + p_c))."""
    from scipy.stats import binom
    pd_ = p_b + p_c
    if pd_ <= 0:
        return 0.0
    q = p_b / pd_
    pw = 0.0
    for d in range(0, n + 1):
        wd = binom.pmf(d, n, pd_)
        if wd < 1e-12:
            continue
        # smallest b with P(X >= b | d, 1/2) < alpha
        bs = np.arange(d + 1)
        sig = binom.sf(bs - 1, d, 0.5) < alpha
        if not sig.any():
            continue
        bcrit = int(bs[sig][0])
        pw += wd * float(binom.sf(bcrit - 1, d, q))
    return pw
