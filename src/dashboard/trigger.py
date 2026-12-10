"""Fault trigger: simulate one fault on demand and run the Layer 3 engine on it.

The same path as the batch study (scripts/run_faults.py ->
build_event_records.py -> run_layer3_fault.py), for one event:

1. Pre-fault state of the chosen 15-min step of 2024: DT loads (P, Q per phase)
   and OLTC tap.  Loads come from ``meter_frame_true.parquet`` when present,
   else from the DT meter rows of ``meter_frame_metered.parquet`` (class 0.5S
   meter error, under 1 %); without either year file the network's own
   Stage B loads are used.
2. :func:`faults.run_event`: fault-on state by superposition, feeder relay
   (config/relay.yaml) and breaker, 10 ms bursts at every meter point.
3. The bursts are written as meter event records and read back through the
   offline Modbus -> gateway -> validation pipeline
   (:func:`offline_pipeline.run_stream`), so the engine sees what it would see
   live.
4. :func:`fault_engine.run_batch` on the validated burst documents.

The response carries the simulation's ground truth (bus, type, relay) beside the
engine's output (type, zone, residual, clearing), labelled as such.
"""

from __future__ import annotations

import logging
import math
import threading
import types
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import yaml

YEAR = 2024
PHASES = {"SLG": ("a", "b", "c"), "LL": ("ab", "bc", "ca"), "LLG": ("ab", "bc", "ca"), "3PH": ("abc",)}
_lock = threading.Lock()


class TriggerError(ValueError):
    """Bad request (unknown bus, wrong phases for the type, time outside 2024)."""


def _quiet():
    logging.getLogger("src.data_source").setLevel(logging.WARNING)
    logging.getLogger("pandapower").setLevel(logging.ERROR)
    warnings.simplefilter("ignore")


@lru_cache(maxsize=1)
def _setup(config_dir: str):
    """Network, relay, engine parameters and meters (built once, ~1.5 s)."""
    _quiet()
    import pandapower as pp

    from src.analytics import fault_engine as E
    from src.analytics import meters as M
    from src.data_source import faults as F
    from src.data_source.feeder_model import build_network

    net = build_network("B")
    pp.runpp_3ph(net)
    r = yaml.safe_load((Path(config_dir) / "relay.yaml").read_text(encoding="utf-8"))
    relay = F.RelaySettings(float(r["is_a"]), float(r["tms"]), float(r["ef_is_a"]), float(r["ef_tms"]),
                            float(r["breaker_s"]))
    return {"net": net, "relay": relay, "params": E.load_params(), "engine_relay": E.load_relay(),
            "phys": M.physical_meters(), "buses": F.fault_buses(net),
            "dts": list(net["dts"].name)}


def options(config_dir: Path, results_dir: Path) -> dict:
    """What the trigger form offers."""
    from src.analytics import zones as Z
    from src.data_source import faults as F
    s = _setup(str(config_dir))
    return {
        "buses": [{"bus": b, "zone": Z.zone_of_bus(b)} for b in s["buses"]],
        "types": list(F.FAULT_TYPES),
        "phases": {k: list(v) for k, v in PHASES.items()},
        "arc_types": list(F.ARC_FAULTS),
        "rf_presets_ohm": list(F.RF_OHM),
        "year": YEAR,
        "prefault_source": _prefault_source(results_dir)[0],
        "relay": {"is_a": s["relay"].is_a, "ef_is_a": s["relay"].ef_is_a, "tms": s["relay"].tms,
                  "breaker_s": s["relay"].breaker_s},
    }


def _prefault_source(results_dir: Path) -> tuple[str, Optional[Path]]:
    y = results_dir / "year_2024"
    if (y / "meter_frame_true.parquet").exists():
        return "year_2024 true loads", y / "meter_frame_true.parquet"
    if (y / "meter_frame_metered.parquet").exists():
        return "year_2024 metered DT loads (class 0.5S)", y / "meter_frame_metered.parquet"
    return "Stage B nominal loads (year_2024 not present)", None


def _prefault(results_dir: Path, names: list[str], step: pd.Timestamp):
    src, path = _prefault_source(results_dir)
    if path is None:
        return src, None
    f = pd.read_parquet(path, columns=["timestamp", "load_id", "phase", "active_power_kw", "reactive_power_kvar"],
                        filters=[("timestamp", "==", step)])
    f = f[f.load_id.isin(names)]
    if f.load_id.nunique() != len(names):
        return "Stage B nominal loads (step not in year_2024)", None
    p = f.pivot(index="load_id", columns="phase", values="active_power_kw").loc[names, list("abc")].to_numpy(float)
    q = f.pivot(index="load_id", columns="phase", values="reactive_power_kvar").loc[names, list("abc")].to_numpy(float)
    st = results_dir / "year_2024" / "state.parquet"
    tap = 0.0
    if st.exists():
        t = pd.read_parquet(st, columns=["timestamp", "oltc_tap"], filters=[("timestamp", "==", step)])
        if len(t):
            tap = float(t.oltc_tap.iloc[0])
    return src, (p, q, tap)


def _f(x) -> Optional[float]:
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else float(x)


def _evidence(ev0, analyses, docs, lid_of: dict, s: dict) -> dict:
    """What the engine measured, per meter and per rule, for the incident log.  Engine side only:
    nothing here comes from the simulation's ground truth."""
    from src.analytics import fault_engine as E

    def vec(x):
        return [None if not math.isfinite(float(v)) else round(float(v), 2) for v in x]

    zone_set = set(ev0.zone_set) if ev0 is not None else set()
    onset = ev0.onset_ms if ev0 is not None else None
    meters = []
    for a in sorted(analyses, key=lambda a: (a.role != "feeder_head", -float(a.dip_pp), a.meter_id)):
        meters.append({
            "meter_id": a.meter_id, "load_id": lid_of.get(a.meter_id, a.meter_id), "role": a.role,
            "detected": bool(a.detected), "by": list(a.by),
            "onset_ms": None if (a.onset_ms is None or onset is None) else int(a.onset_ms - onset),
            "kind": a.kind, "residual_pct": _f(a.residual_pct), "dip_pp": round(float(a.dip_pp), 2),
            "dip_phases": a.dip_phases, "oc_phases": a.oc_phases, "rho": vec(a.rho),
            "i_fault_max_a": vec(a.i_fault_max), "u_pre_pct": vec(a.u_pre), "u_min_pct": vec(a.u_min_fault),
            "in_zone_set": a.meter_id in zone_set,
        })
    p, r = s["params"], s["engine_relay"]
    return {
        "meters": meters,
        "pipeline": {"validated": len(docs), "sample_ms": E.SAMPLE_MS,
                     "pre_trigger_ms": E.N_PRE * E.SAMPLE_MS},
        "params": {"rho_star": p.rho_star, "delta_pp": p.delta_pp, "balance_tol": p.balance_tol,
                   "dip_pct": E.DIP_PCT, "interruption_pct": E.INTERRUPTION_PCT},
        "relay": {"is_a": r.is_a, "tms": r.tms, "breaker_s": r.breaker_s},
        "event": None if ev0 is None else {
            "type_source": ev0.type_source, "zone_node": ev0.zone_node,
            "zone_set": [lid_of.get(m, m) for m in ev0.zone_set],
            "baseline_zone": ev0.baseline_zone, "baseline_bus": ev0.baseline_bus,
            "head_detected": bool(ev0.head_detected), "clearing_source": ev0.clearing_source,
            "t_expected_clear_s": _f(ev0.t_expected_clear_s), "i_head_max_a": _f(ev0.i_head_max_a),
            "clearing_ms": _f(ev0.clearing_ms), "residual_pct": _f(ev0.residual_pct),
            "n_meters": len(ev0.members), "ftype": ev0.ftype, "zone": ev0.zone,
        },
    }


def simulate(config_dir: Path, results_dir: Path, bus: str, ftype: str, phases: str,
             rf_ohm: Optional[float], when: str) -> dict:
    """One fault -> bursts -> validated documents -> engine.  ``rf_ohm=None`` is an
    arc fault (Warrington), allowed for LL and 3PH as in the fault set."""
    from src.analytics import fault_engine as E
    from src.analytics import zones as Z
    from src.data_source import faults as F
    from src.data_source import meter_server as ms
    from src.offline_pipeline import run_stream

    s = _setup(str(config_dir))
    bus, ftype, phases = str(bus), str(ftype).upper(), str(phases).lower()
    if bus not in s["buses"]:
        raise TriggerError(f"bus {bus} is not an 11 kV bus downstream of the relay ({', '.join(s['buses'])})")
    if ftype not in PHASES:
        raise TriggerError(f"fault type {ftype} not in {list(PHASES)}")
    if phases not in PHASES[ftype]:
        raise TriggerError(f"phases {phases!r} not valid for {ftype} ({', '.join(PHASES[ftype])})")
    arc = rf_ohm is None
    if arc and ftype not in F.ARC_FAULTS:
        raise TriggerError(f"arc resistance applies to {', '.join(F.ARC_FAULTS)}; give Rf in ohm for {ftype}")
    if not arc and not (0.0 <= float(rf_ohm) <= 500.0):
        raise TriggerError("Rf must be between 0 and 500 ohm")
    try:
        t = pd.Timestamp(when)
    except (ValueError, TypeError) as e:
        raise TriggerError(f"bad time {when!r}") from e
    if t.tzinfo is not None:
        t = t.tz_convert("Asia/Kolkata").tz_localize(None)
    if t.year != YEAR:
        raise TriggerError(f"time must be in {YEAR}")
    step = t.floor("15min")
    offset_s = float((t - step).total_seconds())

    with _lock:
        _quiet()
        net = s["net"]
        source, pre = _prefault(results_dir, s["dts"], step)
        if pre is not None:
            F.set_prefault(net, *pre)
        sn = F.build_sequence_network(net)
        ev = types.SimpleNamespace(event_id=1, kind="fault", bus=bus, ftype=ftype, phases=phases,
                                   rf_model="arc" if arc else "fixed", rf_ohm=math.nan if arc else float(rf_ohm))
        out = F.run_event(net, sn, ev, s["relay"], keep_bursts=True)
        t_start = step + pd.Timedelta(seconds=offset_s) - pd.Timedelta(seconds=F.PRE_S)
        recs = [(lid, ms.EventRecord(1, t_start, F.SAMPLE_MS, v, i, "abc", vb))
                for lid, (v, i, vb) in out["bursts"].items()]
        _, docs = run_stream(None, {step: recs}, s["phys"], run_name="dashboard-trigger")
        events, analyses = E.run_batch(docs, s["params"], s["engine_relay"])

    lid_of = {m.meter_id: m.load_id for m in s["phys"]}
    zone_buses = {z.id: list(z.buses) for z in Z.load().zones}
    true_zone = Z.zone_of_bus(bus)
    ev0 = events[0] if events else None
    engine = {"detected": ev0 is not None, "n_events": len(events)}
    if ev0 is not None:
        r = ev0.record()
        engine.update({
            "ftype": r["ftype"], "zone": r["zone"], "zone_node": r["zone_node"],
            "zone_buses": zone_buses.get(r["zone"] or "", []),
            "zone_set": [lid_of.get(m, m) for m in ev0.zone_set],
            "baseline_zone": r["baseline_zone"], "baseline_bus": r["baseline_bus"],
            "residual_pct": _f(r["residual_pct"]), "duration_ms": _f(r["duration_ms"]),
            "clearing_ms": _f(r["clearing_ms"]), "clearing_source": r["clearing_source"],
            "t_expected_clear_s": _f(r["t_expected_clear_s"]), "i_head_max_a": _f(r["i_head_max_a"]),
            "onset": r["onset"], "n_meters": r["n_meters"],
            "type_ok": r["ftype"] == ftype, "zone_ok": r["zone"] == true_zone,
        })
    dips = {lid_of[a.meter_id]: round(float(a.dip_pp), 2) for a in analyses if a.role == "dt"}
    evidence = _evidence(ev0, analyses, docs, lid_of, s)

    # what the engine saw: validated bursts, voltage per unit of the meter's declared voltage
    bursts, n = [], 0
    for d in sorted(docs, key=lambda d: d["meter_id"]):
        vb = float(d["v_base_ln_v"])
        sv, si = d["samples"]["voltage_v"], d["samples"]["current_a"]
        bursts.append({"load_id": d["load_id"], "meter_id": d["meter_id"], "role": d["meter_role"],
                       "v_pu": {p: [round(x / vb, 4) for x in sv.get(p, [])] for p in "abc"},
                       "i_a": {p: [round(x, 1) for x in si.get(p, [])] for p in "abc"}})
        n = max(n, int(d["n_samples"]))
    return {
        "available": True,
        "input": {"bus": bus, "ftype": ftype, "phases": phases, "rf_model": "arc" if arc else "fixed",
                  "rf_ohm": _f(out.get("rf_ohm_effective")), "time": str(step + pd.Timedelta(seconds=offset_s)),
                  "step": str(step), "prefault": source},
        "truth": {"bus": bus, "zone": true_zone, "zone_buses": zone_buses[true_zone], "ftype": ftype,
                  "phases": phases, "i_fault_a": _f(out["i_fault_ka_max"] * 1e3),
                  "i_relay_phase_a": _f(out["i_relay_phase_a"]), "i_relay_residual_a": _f(out["i_relay_residual_a"]),
                  "relay_element": out["element"], "t_relay_s": _f(out["t_relay_s"]),
                  "t_clear_s": _f(out["t_clear_s"]), "cleared": bool(out["cleared"])},
        "engine": engine,
        "dips_pp": dips,
        "evidence": evidence,
        "burst": {"t_ms": [round(k * F.SAMPLE_MS, 1) for k in range(n)], "meters": bursts},
        "note": "Truth = the simulation's own fault (ground truth).  Engine = rule-based IS 17036 engine on the "
                "validated meter bursts only; it outputs a zone, not a point.",
    }
