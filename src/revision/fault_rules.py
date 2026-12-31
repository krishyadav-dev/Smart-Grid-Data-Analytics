"""E1 rules R1-R3 around the frozen fault engine (plan section 4, E1; pre-registered before scoring).

The frozen engine (:mod:`src.analytics.fault_engine`, parameters ``config/layer3_params_v2.yaml``) is
called unchanged; this wrapper only filters its per-burst analyses and its merged events:

- **R1.**  A current rise counts only at the feeder-head meter.  At a DT meter the ``current_rise``
  signal is dropped; the burst stays a detection only through a dip/interruption (IS 17036) or a
  swell, with onset and end recomputed from those signals with the engine's own definitions.
  Physics: an upstream HV fault lowers, not raises, DT load current.  Caveat: in the fault model the
  DT current is held at its pre-fault value, so R1 cannot lose a fault in this data set.
- **R2.**  A burst whose pre-window is dead (every phase below 5 % of V_ref on all 50 pre-trigger
  samples) is an energisation: it is reported as a restoration, not used as a fault detection.
  (Primary rule: burst level, as the plan states.  Secondary, pre-registered variant ``R2e``: every
  merged event that contains such a burst is a restoration event.)
- **R3.**  A merged event with no IS 17036 dip/interruption at any member and no current rise at the
  feeder head (after R1/R2) is a power-quality (swell) event, not a fault.

The wrapper never reads labels.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable

import numpy as np

from src.analytics import fault_engine as E

DEAD_PCT = 5.0                 # IS 17036 Cl. 3.19 interruption threshold (the engine's INTERRUPTION_PCT)


def dead_pre(b: E.Burst) -> bool:
    """R2: every phase below 5 % of V_ref on every pre-trigger sample."""
    u = 100.0 * b.v[: E.N_PRE] / b.v_ref
    return bool(len(u) >= E.N_PRE and (u < DEAD_PCT).all())


def _r1(b: E.Burst, a: E.Analysis) -> E.Analysis:
    """Drop the current-rise signal of a DT-meter analysis (engine definitions of the other two)."""
    if a.role == "feeder_head" or "current_rise" not in a.by:
        return a
    u = 100.0 * b.v / b.v_ref
    n = len(u)
    ons, lasts, by = [], [], []
    if "is17036" in a.by:
        below = u.min(axis=1) < E.DIP_PCT
        on1 = int(np.argmax(below))
        rec = np.flatnonzero(~below[on1:])
        ons.append(on1)
        lasts.append((on1 + int(rec[0]) - 1) if rec.size else n - 1)
        by.append("is17036")
    if "swell" in a.by:
        idx = np.flatnonzero(u.max(axis=1) > E.SWELL_PCT)
        ons.append(int(idx[0]))
        lasts.append(int(idx[-1]))
        by.append("swell")
    return replace(a, detected=bool(by), by=tuple(by), onset_k=min(ons) if ons else None,
                   last_k=max(lasts) if lasts else None)


@dataclass
class RuleResult:
    faults: list = field(default_factory=list)          # finalised fault events after R1-R3
    pq_events: list = field(default_factory=list)       # R3
    restorations: list = field(default_factory=list)    # R2: dead-pre analyses (burst level) or events (R2e)
    analyses: list = field(default_factory=list)        # after R1 / R2 filtering
    raw: list = field(default_factory=list)             # frozen engine analyses


def run_batch_rules(docs: Iterable[dict], params: E.Params, relay: E.Relay, r2_event_level: bool = False,
                    mode: str = "open") -> RuleResult:
    """Frozen engine + R1-R3 on burst documents (same merge and finalise as ``E.run_batch``)."""
    res = RuleResult()
    kept, dead_ids = [], set()
    for d in docs:
        b = E.burst_from_doc(d)
        a = E.analyse(b, params.rho_star)
        res.raw.append(a)
        a1 = _r1(b, a)
        if dead_pre(b):
            dead_ids.add(id(a1))
            if not r2_event_level:
                res.restorations.append(a1)
                a1 = replace(a1, detected=False, by=())
        kept.append(a1)
    res.analyses = kept
    for ev in E.merge(kept, params.coincidence_samples, mode):
        ev = E.finalise(ev, params, relay)
        if r2_event_level and any(id(m) in dead_ids for m in ev.members):
            res.restorations.append(ev)
            continue
        head = next((m for m in ev.members if m.role == "feeder_head"), None)
        dip = any("is17036" in m.by for m in ev.members)
        head_oc = head is not None and "current_rise" in head.by
        if not dip and not head_oc:
            res.pq_events.append(ev)
            continue
        res.faults.append(ev)
    return res
