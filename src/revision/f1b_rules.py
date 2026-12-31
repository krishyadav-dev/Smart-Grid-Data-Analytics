"""F1b (paper revision, round 2 of package f1 = F1 + F6): changes to the round-1 final rule set.

Round 1 (``src/revision/f1_rules.py``, frozen at tag ``revision-f1-cp1``) is reused unchanged: this module calls
its helpers (``persistent``, ``moving_max``, ``moving_min``, ``decay_transient``, ``zone_answer``, ``type_answer``,
``_reinterrupted``, ``_rise_phase``) and the frozen engine's own ``analyse``, ``merge`` and ``finalise``.  With every
option below at its round-1 value (``F1bConfig.round1``), :func:`run_batch` reproduces ``f1_rules.run_batch``
exactly (unit test).

Options (each one is a candidate of ``results/revision/f1b/solution_log.md``; the chosen values are frozen in the
pre-registration):

- ``m_mode = "adaptive"`` (**R4a, noise-adaptive persistence**).  For each burst the relative noise of the
  meter is estimated from its own 50 pre-trigger samples (robust: 1.4826 x median absolute deviation of the
  first differences / sqrt(2), relative to the phase mean, per phase and quantity; the median over the three
  phases), and the persistence of that burst's voltage signals (dip, swell) is the smallest m in
  [m_min, m_max] for which the expected number of noise-only runs of m samples in the record,
  n x p^m, is at most ``alpha``; p is the probability that one sample of the record crosses the IS 17036 dip
  (90 %) or swell (110 %) threshold under Gaussian noise of that level around the pre-trigger phase means.  The
  current-rise signal (head) uses the same rule on the current noise and the rise threshold.  A burst with a
  dead or zero pre-window gets m_min.  With zero estimated noise, m = m_min (round 1: m = 2).
- ``pretrigger`` (**R8**): a run of any signal that ends before the record's trigger sample (sample N_PRE = 50,
  the end of the meter's fixed 0.5 s pre-trigger buffer, which the frozen engine already uses as the pre-event
  reference) is ignored.
- ``type_source = "frozen"`` (**T1**): the type step reads the frozen engine's own fault quantities of the head
  burst (phases above rho*, dip phases, highest fault-sample current per phase), not the m-sample persistent
  ones; R5 still empties the overcurrent phases when it removes the head rise, and R7 still supplies the dI*
  phases when no phase passes rho*.  (Round 1: ``"persistent"``.)
- ``r5_abrupt`` (**R5c**, continuity): R5 may call a rise an energising transient only if its excess current
  (max over phases of I - I_pre) never falls abruptly: for every split point k from the second sample of the
  run to the first sample after it, the mean excess of the m samples from k must be at least
  ``r5_abrupt`` x exp(-m x 10 ms / tau_min) x the mean excess of the m samples before k (tau_min =
  ``TAU_MIN_S``).  A magnetising inrush envelope with time constant tau >= tau_min falls by at most
  exp(-m x 10 ms / tau) over m samples; a fuse operation, an arc extinction or a downstream device opening
  drops the excess at once and keeps the rise as a fault rise.  ``None`` = off (round 1).
- ``r5_slow`` (**R5s**, slow-decay path): an additional R5 window (T_ms, q) pair; the rise is an energising
  transient if either the round-1 pair or this pair confirms the decay (each with the same breaker and, if on,
  end-continuity conditions).  ``None`` = off (round 1).
- ``b_type_mode = "scaled"`` (**F6t**, noise-scaled type ambiguity): the round-1 LL / LLG ambiguity bound b_type
  (derived at the reference noise sigma_ref = 0.5 %) is multiplied by max(1, sigma_i / sigma_ref), sigma_i the
  relative current noise of the head burst estimated from its pre-trigger samples (R4a estimator).  At or below
  the reference noise the round-1 bound is unchanged.  ``b_type_mode = "none"``: no LL / LLG ambiguity output
  (b_type = 0; the type answer is always the single type).
- ``cap_dv_pp`` (**R9**, capacitive rise): a persistent head rise during which no meter (head and every DT
  meter with a live pre-window) has any phase whose mean voltage over the rise run lies more than
  ``cap_dv_pp`` percentage points below its pre-trigger mean is a capacitive (leading) switching current, not a
  fault: every short-circuit current depresses the phase voltages along its path, while energising a capacitor
  raises them.  It is removed like an R5 transient.  ``None`` = off (round 1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Iterable, Optional

import numpy as np
from scipy.stats import norm

from src.analytics import fault_engine as E
from src.revision import f1_rules as F1
from src.revision import fault_rules as R1R3

MAD_K = 1.4826                     # Gaussian consistency factor of the median absolute deviation


@dataclass(frozen=True)
class F1bConfig:
    base: F1.RuleConfig                      # round-1 final rule set (m = m_min of the fixed mode)
    m_mode: str = "fixed"                    # "fixed" (round 1) | "adaptive" (R4a)
    m_max: int = 8
    alpha: float = 1e-3                      # R4a: expected noise-only runs per burst and signal
    pretrigger: bool = False                 # R8
    type_source: str = "persistent"          # "persistent" (round 1) | "frozen" (T1)
    r5_abrupt: Optional[float] = None        # R5c
    r5_slow: Optional[tuple] = None          # R5s: (T_ms, q)
    cap_dv_pp: Optional[float] = None        # R9
    b_type_mode: str = "fixed"               # "fixed" (round 1) | "scaled" (F6t) | "none" (no type ambiguity)
    sigma_ref: float = 0.005                 # F6t: reference relative noise of b_type (round 1: 0.5 %)

    @staticmethod
    def round1(base: F1.RuleConfig) -> "F1bConfig":
        return F1bConfig(base=base)


# --------------------------------------------------------------------------------------------------
# R4a: noise estimate and burst persistence
# --------------------------------------------------------------------------------------------------

def rel_noise(x_pre: np.ndarray) -> float:
    """Relative noise of a (n, 3) pre-window: per phase 1.4826 x MAD(first differences) / sqrt(2) / mean;
    median over phases with a positive mean; nan if none."""
    x = np.asarray(x_pre, float)
    if len(x) < 3:
        return float("nan")
    mu = x.mean(axis=0)
    d = np.diff(x, axis=0)
    mad = np.median(np.abs(d - np.median(d, axis=0)), axis=0)
    s = MAD_K * mad / math.sqrt(2.0)
    ok = mu > 0
    if not ok.any():
        return float("nan")
    return float(np.median(s[ok] / mu[ok]))


def _p_cross_low(mu: np.ndarray, sigma_rel: float, thr: float) -> float:
    """P(any phase below thr) for one sample, phases independent, x_p ~ N(mu_p, (sigma_rel mu_p)^2)."""
    mu = np.asarray(mu, float)
    mu = mu[mu > 0]
    if not mu.size or sigma_rel <= 0:
        return 0.0
    p = norm.cdf((thr - mu) / (sigma_rel * mu))
    return float(1.0 - np.prod(1.0 - p))


def _p_cross_high(mu: np.ndarray, sigma_rel: float, thr) -> float:
    mu = np.asarray(mu, float)
    thr = np.broadcast_to(np.asarray(thr, float), mu.shape)
    ok = mu > 0
    if not ok.any() or sigma_rel <= 0:
        return 0.0
    p = norm.sf((thr[ok] - mu[ok]) / (sigma_rel * mu[ok]))
    return float(1.0 - np.prod(1.0 - p))


def m_for(p: float, n: int, m_min: int, m_max: int, alpha: float) -> int:
    """Smallest m in [m_min, m_max] with n p^m <= alpha (m_max if none)."""
    for m in range(m_min, m_max + 1):
        if n * (p ** m) <= alpha:
            return m
    return m_max


def burst_m(b: E.Burst, params: E.Params, cfg: F1bConfig) -> dict:
    """{'v': m of the voltage signals, 'i': m of the current rise, 'sigma_v', 'sigma_i'} for one burst."""
    m0 = cfg.base.m
    if cfg.m_mode != "adaptive":
        return {"v": m0, "i": m0, "sigma_v": None, "sigma_i": None}
    n = len(b.v)
    pre = slice(0, min(E.N_PRE, n))
    u = 100.0 * b.v / b.v_ref
    out = {"v": m0, "i": m0, "sigma_v": None, "sigma_i": None}
    up = u[pre]
    if (up.max(axis=1) >= F1.DEAD_PCT).all():
        sv = rel_noise(up)
        if np.isfinite(sv) and sv > 0:
            mu = up.mean(axis=0)
            p = max(_p_cross_low(mu, sv, E.DIP_PCT), _p_cross_high(mu, sv, E.SWELL_PCT))
            out["v"] = m_for(p, n, m0, cfg.m_max, cfg.alpha)
            out["sigma_v"] = sv
    if b.role == "feeder_head":
        ip = b.i[pre]
        if (ip > 0).all():
            si = rel_noise(ip)
            if np.isfinite(si) and si > 0:
                mu = ip.mean(axis=0)
                thr = params.rho_star * mu
                if cfg.base.dI_star_a is not None:
                    thr = np.minimum(thr, mu + cfg.base.dI_star_a)
                out["i"] = m_for(_p_cross_high(mu, si, thr), n, m0, cfg.m_max, cfg.alpha)
                out["sigma_i"] = si
    return out


# --------------------------------------------------------------------------------------------------
# Per burst
# --------------------------------------------------------------------------------------------------

@dataclass
class BurstF1b(F1.BurstF1):
    mv: int = 1
    mi: int = 1
    sigma_v: Optional[float] = None
    sigma_i: Optional[float] = None


def _drop_pretrigger(mask: np.ndarray) -> np.ndarray:
    """R8: runs that end before sample N_PRE are removed."""
    out = mask.copy()
    for s, e in F1.runs(mask):
        if e < E.N_PRE:
            out[s:e + 1] = False
    return out


def prepare(b: E.Burst, params: E.Params, cfg: F1bConfig) -> BurstF1b:
    base = cfg.base
    raw = E.analyse(b, params.rho_star)
    u = 100.0 * b.v / b.v_ref
    ms = burst_m(b, params, cfg)
    mv, mi = ms["v"], ms["i"]
    dead = R1R3.dead_pre(b)
    reint = dead and base.r2x and F1._reinterrupted(u, base.m)
    restoration = dead and not reint
    dip = F1.persistent(u.min(axis=1) < E.DIP_PCT, mv) if raw.kind != "no_dip" else np.zeros(len(u), bool)
    swell = F1.persistent(u.max(axis=1) > E.SWELL_PCT, mv)
    rise = np.zeros(len(u), bool)
    if b.role == "feeder_head":
        rise = F1.persistent(F1._rise_phase(b, params, base).any(axis=1), mi)
    if cfg.pretrigger:
        dip, swell, rise = _drop_pretrigger(dip), _drop_pretrigger(swell), _drop_pretrigger(rise)
    return BurstF1b(b, raw, dead, reint, restoration, dip, swell, rise, mv=mv, mi=mi,
                    sigma_v=ms["sigma_v"], sigma_i=ms["sigma_i"])


def _excess(b: E.Burst) -> np.ndarray:
    return (b.i - F1._i_pre(b)).max(axis=1)


TAU_MIN_S = 0.05        # R5c: below the E1 inrush lower end 0.079 s and NPAG sec. 16.3's 0.1 s [our choice margin]


def abrupt_drop(b: E.Burst, run: tuple[int, int], m: int, ratio: float) -> bool:
    """R5c: True if the excess falls abruptly anywhere in the run or across its end (module docstring).  A run
    too close to the record end to test counts as abrupt (kept)."""
    k0, k1 = run
    exc = _excess(b)
    n = len(exc)
    m = max(1, m)
    if k1 + 1 + m > n:
        return True
    lim = ratio * math.exp(-m * E.SAMPLE_MS / 1000.0 / TAU_MIN_S)
    for k in range(k0 + 1, k1 + 2):
        before = float(exc[max(k0, k - m):k].mean())
        after = float(exc[k:k + m].mean())
        if before > 0 and after < lim * before:
            return True
    return False


def is_transient(b: E.Burst, run: tuple[int, int], cfg: F1bConfig, mi: int) -> bool:
    """R5 (round 1) on the burst's persistence, with the optional slow path R5s and continuity test R5c."""
    c = replace(cfg.base, m=mi)
    ok = F1.decay_transient(b, run, c)
    if not ok and cfg.r5_slow is not None:
        ok = F1.decay_transient(b, run, replace(c, T_ms=int(cfg.r5_slow[0]), q=float(cfg.r5_slow[1])))
    if ok and cfg.r5_abrupt is not None:
        ok = not abrupt_drop(b, run, mi, cfg.r5_abrupt)
    return ok


def capacitive(x: BurstF1b, run: tuple[int, int], dts: list, cfg: F1bConfig) -> bool:
    """R9 (module docstring): mean voltage over the rise run, per meter and phase, against the pre-trigger mean."""
    k0, k1 = run
    t0, t1 = x.b.t0_ms + k0 * E.SAMPLE_MS, x.b.t0_ms + k1 * E.SAMPLE_MS
    for y in [x] + dts:
        u = 100.0 * y.b.v / y.b.v_ref
        n = len(u)
        a = int(round((t0 - y.b.t0_ms) / E.SAMPLE_MS))
        e = int(round((t1 - y.b.t0_ms) / E.SAMPLE_MS))
        a, e = max(a, E.N_PRE), min(e, n - 1)
        if e < a:
            continue
        pre = u[: min(E.N_PRE, n)].mean(axis=0)
        if (pre < F1.DEAD_PCT).any():
            continue                                     # a dead pre-window carries no reference
        drop = float((pre - u[a:e + 1].mean(axis=0)).max())
        if drop > cfg.cap_dv_pp:
            return False
    return True


def finish(x: BurstF1b, params: E.Params, cfg: F1bConfig) -> E.Analysis:
    """Round-1 ``finish`` with the burst's own persistence and the type source option."""
    a = F1.finish(x, params, replace(cfg.base, m=x.mv))
    if x.b.role == "feeder_head":
        if x.mi != x.mv:                                 # current quantities with the current persistence
            b, ipre = x.b, F1._i_pre(x.b)
            post = np.arange(len(b.i)) >= E.N_PRE
            ip = b.i[post] if post.any() else b.i
            a = replace(a, i_fault_max=F1.moving_min(ip, x.mi).max(axis=0))
            with np.errstate(divide="ignore", invalid="ignore"):
                rho_m = np.where(ipre > 0, F1.moving_min(b.i, x.mi).max(axis=0) / ipre, np.nan)
            oc = "".join(p for j, p in enumerate("abc") if np.isfinite(rho_m[j]) and rho_m[j] > params.rho_star)
            if not oc and cfg.base.dI_star_a is not None and x.rise.any():
                d_m = F1.moving_min(b.i - ipre, x.mi).max(axis=0)
                oc = "".join(p for j, p in enumerate("abc") if ipre[j] > 0 and d_m[j] >= cfg.base.dI_star_a)
            if not x.rise.any():
                oc = ""
            a = replace(a, oc_phases=oc)
        if cfg.type_source == "frozen" and a.detected:
            r = x.raw
            oc = r.oc_phases if x.rise.any() else ""
            if not oc and cfg.base.dI_star_a is not None and x.rise.any():
                ipre = F1._i_pre(x.b)
                d = (x.b.i - ipre).max(axis=0)
                oc = "".join(p for j, p in enumerate("abc") if ipre[j] > 0 and d[j] >= cfg.base.dI_star_a)
            a = replace(a, oc_phases=oc, dip_phases=r.dip_phases, i_fault_max=r.i_fault_max)
    return a


def analyse_all(docs: Iterable[dict], params: E.Params, cfg: F1bConfig) -> list[BurstF1b]:
    xs = [prepare(E.burst_from_doc(d), params, cfg) for d in docs]
    w = params.coincidence_samples * E.SAMPLE_MS
    intervals = []
    if cfg.base.r5 or cfg.cap_dv_pp is not None:
        dts_by_t = [y for y in xs if y.b.role == "dt"]
        for x in xs:
            if x.b.role != "feeder_head" or not x.rise.any():
                continue
            h0, h1 = x.b.t0_ms, x.b.t0_ms + len(x.b.v) * E.SAMPLE_MS
            near = [y for y in dts_by_t if y.b.t0_ms <= h1 and y.b.t0_ms + len(y.b.v) * E.SAMPLE_MS >= h0]
            keep = x.rise.copy()
            for run in F1.runs(x.rise):
                rm = (cfg.base.r5 and is_transient(x.b, run, cfg, x.mi)) or \
                     (cfg.cap_dv_pp is not None and capacitive(x, run, near, cfg))
                if rm:
                    keep[run[0]:run[1] + 1] = False
                    x.transient_runs.append(run)
                    intervals.append((x.b.t0_ms + run[0] * E.SAMPLE_MS - w, x.b.t0_ms + run[1] * E.SAMPLE_MS + w))
            x.rise = keep
        if intervals:
            for x in xs:
                for name in ("dip", "swell"):
                    mk = getattr(x, name)
                    for s, e in F1.runs(mk):
                        t_s, t_e = x.b.t0_ms + s * E.SAMPLE_MS, x.b.t0_ms + e * E.SAMPLE_MS
                        if any(a <= t_s and t_e <= b_ for a, b_ in intervals):
                            mk[s:e + 1] = False
    for x in xs:
        x.a = finish(x, params, cfg)
    return xs


def run_batch(docs: Iterable[dict], params: E.Params, relay: E.Relay, cfg: F1bConfig,
              dt_meter_ids: Optional[list[str]] = None, mode: str = "open") -> F1.F1Result:
    """Frozen engine + round-1 rules + the F1b options (module docstring); event logic as f1_rules.run_batch."""
    docs = list(docs)
    xs = analyse_all(docs, params, cfg)
    base = cfg.base
    res = F1.F1Result()
    res.raw = [x.raw for x in xs]
    res.analyses = [x.a for x in xs]
    res.m_used = [(x.b.meter_id, x.b.t0_ms, x.mv, x.mi, x.sigma_v, x.sigma_i) for x in xs]
    for x in xs:
        if x.restoration:
            res.restorations.append(x.a)
        for r in x.transient_runs:
            res.transients.append((x.b.meter_id, x.b.t0_ms + r[0] * E.SAMPLE_MS, x.b.t0_ms + r[1] * E.SAMPLE_MS))
    raw_of = {id(x.a): x.raw for x in xs}
    x_of = {id(x.a): x for x in xs}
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
        if base.r6 and len(ev.members) == 1 and ev.members[0].role == "dt":
            a = ev.members[0]
            ra = raw_of[id(a)]
            if a.by == ("is17036",) and ra.kind != "interruption" and np.isfinite(ra.rho).any() \
                    and float(np.nanmax(ra.rho)) > params.rho_star:
                res.lv_events.append(ev)                                # R6
                continue
        dts = [a for a in ev.members if a.role == "dt"]
        present = {a.meter_id for a in dts}
        missing = [mid for mid in dt_meter_ids if mid not in present] if ev.clearing_ms is not None else []
        za = F1.zone_answer(dts, base, params, missing)
        tcfg = base
        if cfg.b_type_mode == "none":
            tcfg = replace(base, b_type=0.0)
        elif cfg.b_type_mode == "scaled" and head is not None:
            hx = x_of.get(id(head))
            si = rel_noise(hx.b.i[: min(E.N_PRE, len(hx.b.i))]) if hx is not None else float("nan")
            if np.isfinite(si) and si > cfg.sigma_ref:
                tcfg = replace(base, b_type=base.b_type * si / cfg.sigma_ref)
        ta = F1.type_answer(head, params, tcfg)
        ev.zone, ev.zone_node, ev.zone_set = za["zone"], za["node"], za["set"]
        ev.f6 = {"zones": za["zones"], "types": ta["types"], "balance": ta["balance"], "missing_dts": missing}
        res.faults.append(ev)
    return res
