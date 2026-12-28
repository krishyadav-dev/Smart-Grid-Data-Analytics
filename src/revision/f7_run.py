"""F7: fault events on the 123-node feeder, the Layer 1/2 path, and scoring with the frozen engine.

- :func:`topology` binds the frozen engine's two topology look-ups (the physical-meter roster of
  :mod:`src.analytics.meters` and the zone table / meter-to-bus map of :mod:`src.analytics.zones`) to the
  123-node network for the duration of a ``with`` block.  No file of the engine, the zones module or
  ``evaluate.py`` is edited; their functions run unchanged and look these names up at call time.  With the
  13-node objects the bound path reproduces the unbound engine exactly (unit test).
- :func:`simulate` is the E6a simulation path (``faults.set_prefault`` -> OLTC -> ``faults.build_sequence_network``
  -> ``faults.run_event``) on the 123-node network, with the pre-fault rule of :mod:`f7_feeder`.
- :func:`burst_documents` is ``offline_pipeline.run_stream(None, ...)`` with the 123-node roster (same
  register encoding, gateway poller and listener validation; only the roster differs).
- :func:`score` is the E6a / F1 scoring on the frozen v2 parameters.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import uuid
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from src.data_source import config
from src.data_source import faults as F

from . import f7_feeder as G

V2_PARAMS = config.PROJECT_ROOT / "config" / "layer3_params_v2.yaml"
RELAY_YAML = config.PROJECT_ROOT / "config" / "relay.yaml"
SEALED_STREAM = "revision.f7.faults"
EVENT_ID_OFFSET = 7000
N_FAULTS, N_QUIET = 100, 100


# --------------------------------------------------------------------------------------------------
# Engine topology binding
# --------------------------------------------------------------------------------------------------

@contextlib.contextmanager
def topology(zone_table, meters_file, dt_bus: dict):
    from src.analytics import meters as M
    from src.analytics import zones as Z
    phys = tuple(m for m in meters_file.meters if str(m.role) in M.PHYSICAL_ROLES)
    by_id = {m.meter_id: m for m in phys}

    def meter(meter_id, path=None):
        m = by_id.get(meter_id)
        if m is None:
            raise M.NotPhysicalMeter(f"{meter_id} is not a physical meter of the bound roster")
        return m

    def bus_of_meter(meter_id):
        m = meter(meter_id)
        return Z.ROOT_BUS if str(m.role) == "feeder_head" else dt_bus[m.load_id]

    saved = {(M, "meter"): M.meter, (M, "physical_meters"): M.physical_meters, (M, "dt_meters"): M.dt_meters,
             (M, "feeder_head"): M.feeder_head, (Z, "load"): Z.load, (Z, "bus_of_meter"): Z.bus_of_meter}
    M.meter = meter
    M.physical_meters = lambda path=None: phys
    M.dt_meters = lambda path=None: tuple(m for m in phys if str(m.role) == "dt")
    M.feeder_head = lambda path=None: next(m for m in phys if str(m.role) == "feeder_head")
    Z.load = lambda path=None: zone_table
    Z.bus_of_meter = bus_of_meter
    try:
        yield
    finally:
        for (mod, name), fn in saved.items():
            setattr(mod, name, fn)


class Topology:
    """Everything the engine needs for the 123-node feeder, derived by the f7_feeder rules."""

    def __init__(self, net):
        self.net = net
        self.zone_table, self.partition = G.zone_table(net)
        self.meters_file = G.meters_file(net)
        self.dt_bus = {str(d.name): str(d.bus) for d in net["dts"].itertuples()}

    def bind(self):
        return topology(self.zone_table, self.meters_file, self.dt_bus)

    def dt_meter_ids(self) -> list[str]:
        return [m.meter_id for m in self.meters_file.meters if str(m.role) == "dt"]


# --------------------------------------------------------------------------------------------------
# Event set, triggers, simulation
# --------------------------------------------------------------------------------------------------

def draw_events(net, stream: str, n_faults: int = N_FAULTS, n_quiet: int = N_QUIET) -> pd.DataFrame:
    ev = F.make_event_set(net, n_faults=n_faults, n_quiet=n_quiet, rng=config.rng(stream))
    ev["event_id"] = ev.event_id + EVENT_ID_OFFSET
    return ev


def triggers(events: pd.DataFrame) -> dict:
    """Record trigger per event as build_event_records / E6a: the event's step, moved to the next free
    15-min step when taken (events sorted by step, offset)."""
    step = pd.Timedelta(minutes=15)
    trig, used = {}, set()
    for ev in events.sort_values(["step", "offset_s"]).itertuples():
        t = pd.Timestamp(ev.step)
        while t in used:
            t += step
        used.add(t)
        trig[int(ev.event_id)] = t
    return trig


def simulate(net, relay: F.RelaySettings, events: pd.DataFrame, prof: dict, load_factor: float = 1.0,
             physical: Optional[set] = None, progress=None) -> tuple[list[dict], pd.DataFrame]:
    """Bursts (save_event_file items, physical meters only) and one row per event."""
    trig = triggers(events)
    sel = events.sort_values(["step", "offset_s"])
    pos = {pd.Timestamp(s): i for i, s in enumerate(prof["steps"])}
    otr = int(net["oltc"].trafo.iloc[0])
    bursts, rows = [], []
    for n, ev in enumerate(sel.itertuples(), 1):
        k = pos[pd.Timestamp(ev.step)]
        p, q = G.dt_loads_at(net, prof, k)
        F.set_prefault(net, p * load_factor, q * load_factor, float(prof["tap13"][k]))
        from src.data_source import oltc
        moves, _ = oltc.regulate(net, max_moves=40)
        sn = F.build_sequence_network(net)
        out = F.run_event(net, sn, ev, relay, keep_bursts=True)
        v_pre = F.prefault_v012(net, sn)
        ib = math.sqrt(3) * sn.base_mva / sn.head_vn_kv * 1e3
        h_pre = np.array([sn.yf[s][sn.head_branch] @ v_pre[s] for s in range(3)]).ravel()
        t_start = pd.Timestamp(ev.step) + pd.Timedelta(seconds=float(ev.offset_s)) - pd.Timedelta(seconds=F.PRE_S)
        dt_rows = [m for m in out["meters"] if m["role"] == "dt"]
        for lid, (vv, ii, vb) in out["bursts"].items():
            if physical is not None and lid not in physical:
                continue
            bursts.append({"trigger": trig[int(ev.event_id)], "load_id": lid, "event_id": int(ev.event_id),
                           "t_start": t_start, "v": vv, "i": ii, "v_base_ln_v": vb, "phases": "abc"})
        head = out["bursts"]["feeder_head_650"]
        u_pre = [100 * float(np.min(out["bursts"][m["meter"]][0][0])) / out["bursts"][m["meter"]][2] for m in dt_rows]
        u_pre_max = [100 * float(np.max(out["bursts"][m["meter"]][0][0])) / out["bursts"][m["meter"]][2] for m in dt_rows]
        rows.append({
            "event_id": int(ev.event_id), "kind": ev.kind, "step": pd.Timestamp(ev.step),
            "tap_start": float(prof["tap13"][k]), "tap_used": float(net.trafo.at[otr, "tap_pos"]),
            "tap_moves": int(moves), "i_head_pre_max_a": float(np.max(head[1][0])),
            "head_pre_residual_3i0_a": float(abs(3 * h_pre[0]) * ib),
            "u_pre_dt_min_pct": float(min(u_pre)), "u_pre_dt_max_pct": float(max(u_pre_max)),
            "t_clear_s": float(out.get("t_clear_s", math.inf)), "element": out.get("element", "none"),
            "i_fault_ka_max": float(out.get("i_fault_ka_max", math.nan)),
            "i_relay_phase_a": float(out.get("i_relay_phase_a", math.nan)),
            "i_relay_residual_a": float(out.get("i_relay_residual_a", math.nan)),
            "rf_ohm_effective": float(out.get("rf_ohm_effective", math.nan)),
            "cleared": bool(out.get("cleared", False)),
            "class_mismatches": int(sum(not m["match"] for m in out["meters"])),
            "n_meter_bursts": len(out["meters"]),
        })
        if progress and n % 20 == 0:
            progress(n, len(sel))
    return bursts, pd.DataFrame(rows).sort_values("event_id").reset_index(drop=True)


def labels_frame(events: pd.DataFrame, sim: pd.DataFrame) -> pd.DataFrame:
    """Label table in the fault_events.parquet layout read by ``evaluate.load_labels``."""
    lab = events.merge(sim[["event_id", "t_clear_s", "element"]], on="event_id", how="left")
    lab.loc[lab.kind != "fault", "t_clear_s"] = np.nan
    lab.loc[lab.kind != "fault", "element"] = ""
    return lab


# --------------------------------------------------------------------------------------------------
# Layer 1/2 path with the 123-node roster
# --------------------------------------------------------------------------------------------------

def burst_documents(bursts: list[dict], npz_path: Path, meters_file, run_name: str) -> list[dict]:
    from src import offline_pipeline as OP
    from src.data_source import meter_server as ms
    from src.ingestion.config import ListenerSettings
    from src.ingestion.gateway import MeterPoller
    from src.ingestion.listener.service import ListenerService
    from src.ingestion.register_map import RegisterMap

    class Pipeline(OP.OfflinePipeline):
        def __init__(self, mfile, run_name):                    # noqa: D401 (OfflinePipeline with a roster)
            meters = list(mfile.meters)
            self.regs = OP._Registers(m.unit_id for m in meters)
            regmap = RegisterMap.load()
            run_id = uuid.uuid5(uuid.NAMESPACE_URL, run_name)
            reader = OP.MemoryReader(self.regs)
            self.meters = {m.meter_id: OP._Meter(m, ms.MeterState(m.unit_id, m.load_id),
                                                 MeterPoller(meter=m, feeder_id=OP.FEEDER_ID, run_id=run_id,
                                                             regmap=regmap, reader=reader))
                           for m in meters}
            self.by_load = {m.cfg.load_id: m for m in self.meters.values()}
            self.listener = ListenerService(ListenerSettings(mqtt_enabled=False, _env_file=None), mfile)

    npz_path.parent.mkdir(parents=True, exist_ok=True)
    ms.save_event_file(npz_path, bursts)
    events = ms.load_event_file(npz_path)
    pipe = Pipeline(meters_file, run_name)
    out = []

    async def go():
        for trig in sorted(events):
            for d in await pipe.step(trig, {}, events[trig]):
                out.append(d)
    asyncio.run(go())
    return out


# --------------------------------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------------------------------

def engine_relay(relay: F.RelaySettings):
    import yaml
    from src.analytics import fault_engine as E
    c = yaml.safe_load(RELAY_YAML.read_text(encoding="utf-8"))["curve"]
    return E.Relay(relay.is_a, relay.ef_is_a, relay.tms, relay.ef_tms, relay.breaker_s, float(c["k"]),
                   float(c["alpha"]))


def mcnemar_one_sided(b: int, c: int) -> float:
    """P(X >= b) for X ~ Bin(b + c, 1/2): engine better than baseline (b = engine-only correct)."""
    n = b + c
    if n == 0:
        return 1.0
    return float(sum(math.comb(n, i) for i in range(b, n + 1)) / 2 ** n)


def _q(x) -> Optional[dict]:
    x = np.asarray([float(a) for a in x], float)
    x = x[np.isfinite(x)]
    return None if not len(x) else {"n": int(len(x)), "min": float(x.min()), "p50": float(np.median(x)),
                                    "max": float(x.max())}


def score_frozen(topo: Topology, docs: list[dict], labels: pd.DataFrame, sim: pd.DataFrame,
                 relay: F.RelaySettings, fault_ids: list[int], quiet_ids: list[int], boot_stream: str) -> dict:
    """Frozen engine, frozen v2 parameters (primary).  Must be called inside ``topo.bind()``."""
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.revision import f1_score as FS
    params = E.load_params(V2_PARAMS)
    rel = engine_relay(relay)
    events, an = E.run_batch(docs, params, rel)
    ev = V.events_table(events, labels)
    first = V.first_alert(ev, fault_ids)
    facts = V.burst_facts(an, labels)
    det = V.detection_metrics(ev, labels, fault_ids, quiet_ids)
    fm = FS.fault_metrics(events, labels, fault_ids, quiet_ids)
    lab = labels.loc[first.index]
    zone_ok = (first.zone == lab.zone)
    base_ok = (first.baseline_zone == lab.zone)
    pb = V.paired_accuracy_bootstrap(zone_ok.to_numpy(), base_ok.to_numpy(), config.rng(boot_stream), 2000)
    pb["mcnemar_one_sided_p_engine_better"] = mcnemar_one_sided(pb["mcnemar"]["b"], pb["mcnemar"]["c"])
    bursts = {(int(d["event_id"]), d["meter_id"]): E.burst_from_doc(d) for d in docs}
    head = {e: b for (e, m), b in bursts.items() if b.role == "feeder_head"}

    def rho(b):
        pre = b.i[:F.N_PRE].mean(axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(pre > 0, b.i.max(axis=0) / pre, np.nan)

    nodip = sorted(e for e in fault_ids if (100.0 * head[e].v / head[e].v_ref).min() >= F.DIP_PCT)
    rho_nodip = {e: float(np.nanmax(rho(head[e]))) for e in nodip}
    rho_all = {e: float(np.nanmax(rho(head[e]))) for e in fault_ids}
    quiet_head = [float(np.nanmax(rho(head[e]))) for e in quiet_ids]
    delay = (first.onset_ms - lab.t_event_ms).astype(float)
    clear_obs = (first.onset_ms + first.clearing_ms - lab.t_event_ms).astype(float)
    sf = sim.set_index("event_id").loc[fault_ids]
    # delta sweep (pre-registered, descriptive): zone accuracy of the frozen engine at every delta of
    # evaluate.GRID_DELTA on the same events; never used to change the frozen delta.
    sweep = {}
    for dpp in V.GRID_DELTA:
        p2 = E.Params(params.rho_star, params.coincidence_samples, params.balance_tol, float(dpp))
        ev2 = V.events_table([E.finalise(e, p2, rel) for e in E.merge(an, p2.coincidence_samples)], labels)
        f2 = V.first_alert(ev2, fault_ids)
        sweep[f"{float(dpp):.2f}"] = int((f2.zone == labels.loc[f2.index].zone).sum())
    per_fault = {int(e): {"detected": bool(e in first.index), "zone_ok": bool(zone_ok.get(e, False)),
                          "baseline_ok": bool(base_ok.get(e, False)),
                          "type_ok": bool((first.ftype.fillna("undetermined") == lab.ftype).get(e, False)),
                          "true_bus": str(labels.at[e, "bus"]), "true_zone": str(labels.at[e, "zone"]),
                          "zone": None if e not in first.index else first.zone.get(e),
                          "zone_node": None if e not in first.index else first.zone_node.get(e),
                          "baseline_zone": None if e not in first.index else first.baseline_zone.get(e),
                          "ftype_true": str(labels.at[e, "ftype"]), "rf_class": str(labels.at[e, "rf_class"]),
                          "ftype_pred": None if e not in first.index else first.ftype.get(e),
                          "head_rho": rho_all[e], "t_clear_s": float(sf.t_clear_s.get(e)),
                          "element": str(sf.element.get(e))}
                 for e in fault_ids}
    return {
        "params": params.__dict__, "relay_engine": rel.__dict__, "documents": len(docs),
        "detection": {k: det[k] for k in ("alerts", "tp_alerts", "false_positives", "recall", "precision",
                                          "quiet_windows_with_alarm", "faults_with_more_than_one_alert",
                                          "per_type", "per_rf_class")},
        "late_detections": fm["late_detections"], "untyped_detections": fm["untyped_detections"],
        "type": V.type_metrics(first, labels),
        "zone": V.zone_metrics(first, labels),
        "zone_engine_minus_baseline": pb,
        "zone_delta_sweep_descriptive": sweep,
        "timing": V.timing_metrics(first, labels),
        "no_dip": V.no_dip_metrics(first, facts, labels, fault_ids),
        "rho": {"rho_star": params.rho_star, "no_dip_faults_head": len(nodip),
                "min_head_rho_no_dip_faults": min(rho_nodip.values()) if rho_nodip else None,
                "min_at_event": min(rho_nodip, key=rho_nodip.get) if rho_nodip else None,
                "min_head_rho_all_faults": min(rho_all.values()), "min_rho_all_at": min(rho_all, key=rho_all.get),
                "faults_head_rho_below_rho_star": sorted(int(e) for e, r in rho_all.items() if r <= params.rho_star),
                "max_head_rho_quiet": max(quiet_head)},
        "detected_before_breaker_clears": {
            "detected": int(np.isfinite(delay).sum()),
            "before": int(sum(d < c for d, c in zip(delay, clear_obs) if np.isfinite(d))),
            "at_or_after": int(sum(d >= c for d, c in zip(delay, clear_obs) if np.isfinite(d)))},
        "simulated_clearing": {
            "t_clear_s_cleared": _q(sf.t_clear_s[sf.cleared]), "not_cleared": int((~sf.cleared).sum()),
            "not_cleared_ids": [int(e) for e in sf.index[~sf.cleared]],
            "element_counts": {str(k): int(n) for k, n in sf.element.value_counts().items()}},
        "per_fault": per_fault,
    }


def score_f1(topo: Topology, docs, labels, fault_ids, quiet_ids, relay: F.RelaySettings, cfg) -> dict:
    """F1 final rule set (secondary, descriptive).  Inside ``topo.bind()``."""
    from src.analytics import fault_engine as E
    from src.revision import f1_rules as F1
    from src.revision import f1_score as FS
    params = E.load_params(V2_PARAMS)
    rel = engine_relay(relay)
    fr = F1.run_batch(docs, params, rel, cfg, dt_meter_ids=topo.dt_meter_ids())
    out = FS.fault_metrics(fr.faults, labels, fault_ids, quiet_ids, with_sets=True)
    out["rule_counts"] = {"pq_events": len(fr.pq_events), "lv_events": len(fr.lv_events),
                          "restorations": len(fr.restorations), "r5_transient_runs": len(fr.transients)}
    return out
