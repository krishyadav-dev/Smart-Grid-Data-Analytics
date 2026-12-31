"""F7b (round 2 of F7): event sets and per-fault DT dip tables for the zone study.

Everything here is a thin layer over round-1 code (``f7_run``, ``f7_feeder``) and the E6a / F1 13-node
simulation path (``e6_perturb``, ``f1_sets``); no frozen engine file and no round-1 module is edited.

- :func:`draw_123` / :func:`draw_13`: ``faults.make_event_set`` on the 123-node or the 13-node network with a
  named stream and an event-id offset (same generator, same uniform type / bus / Rf / phase draws).
- :func:`build_123`: simulate -> Layer 1/2 documents -> labels (the round-1 F7 path, ``f7_run``).
- :func:`build_13`: the F1 fresh-draw path (``f1_sets.simulate_events`` on an E6a variant ->
  ``e6_perturb.burst_documents`` -> ``f1_sets.fault_labels``).
- :func:`fault_table`: runs the frozen engine with the frozen v2 parameters and keeps, for every fault, the
  first matching alert's DT dips (``Analysis.dip_pp`` of every DT member), the frozen zone answer and the
  deepest-DT baseline.  The F7b zone rules (``f7b_zone``) are evaluated on these tables, so a rule never
  needs the engine to be changed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from src.data_source import config
from src.data_source import faults as F

V2_PARAMS = config.PROJECT_ROOT / "config" / "layer3_params_v2.yaml"
YEAR_V2 = config.PROJECT_ROOT / "results" / "year_2024_v2"


def draw_123(net, stream: str, n_faults: int, n_quiet: int, id_offset: int) -> pd.DataFrame:
    ev = F.make_event_set(net, n_faults=n_faults, n_quiet=n_quiet, rng=config.rng(stream))
    ev["event_id"] = ev.event_id + id_offset
    return ev


draw_13 = draw_123


def build_123(net, topo, relay, events: pd.DataFrame, prof: dict, folder: Path, run_name: str,
              load_factor: float = 1.0) -> tuple[list[dict], pd.DataFrame, Path]:
    """Round-1 F7 simulation and Layer 1/2 path on ``events``; returns docs, sim table, labels parquet path."""
    from src.revision import f7_run as R
    phys = {m.load_id for m in topo.meters_file.meters}
    bursts, sim = R.simulate(net, relay, events, prof, load_factor=load_factor, physical=phys)
    folder.mkdir(parents=True, exist_ok=True)
    docs = R.burst_documents(bursts, folder / "events.npz", topo.meters_file, run_name)
    lab_path = folder / "labels.parquet"
    R.labels_frame(events, sim).to_parquet(lab_path)
    sim.to_csv(folder / "sim.csv", index=False)
    return docs, sim, lab_path


def build_13(vid: str, events: pd.DataFrame, folder: Path, run_name: str) -> tuple[list[dict], pd.DataFrame,
                                                                                    pd.DataFrame]:
    """F1 fresh-draw path on E6a variant ``vid``; returns docs, sim table, labels (evaluate.load_labels shape)."""
    from src.revision import e6_perturb as P
    from src.revision import f1_sets as FS
    bursts, sim = FS.simulate_events(P.VARIANTS[vid], events, YEAR_V2)
    folder.mkdir(parents=True, exist_ok=True)
    docs = P.burst_documents(bursts, folder / "records.npz", run_name)
    sim.to_parquet(folder / "sim.parquet")
    return docs, sim, FS.fault_labels(sim)


def noisy_bursts(npz_path: Path, sigma_pct: float, rng) -> list[dict]:
    """The bursts of a saved event file with the E5 noise model (``revision_e5_common.add_noise``:
    multiplicative Gaussian noise of sigma_pct % on every V and I sample, clipped at 0), in file order."""
    z = np.load(npz_path, allow_pickle=False)
    s = sigma_pct / 100.0
    out = []
    for k, e in enumerate(json.loads(str(z["index"]))):
        v = np.asarray(z[f"v{k}"], float)
        i = np.asarray(z[f"i{k}"], float)
        if s > 0:
            v = np.clip(v * (1.0 + s * rng.standard_normal(v.shape)), 0.0, None)
            i = np.clip(i * (1.0 + s * rng.standard_normal(i.shape)), 0.0, None)
        out.append({"trigger": pd.Timestamp(e["trigger"]), "load_id": e["load_id"], "event_id": int(e["event_id"]),
                    "t_start": pd.Timestamp(e["t_start"]), "v": v, "i": i, "v_base_ln_v": float(e["v_base_ln_v"]),
                    "phases": e.get("phases", "abc")})
    return out


def engine_events(docs: list[dict], relay_engine) -> tuple[list, list]:
    from src.analytics import fault_engine as E
    params = E.load_params(V2_PARAMS)
    assert params.delta_pp == 1.75 and params.rho_star == 2.0, params
    return E.run_batch(docs, params, relay_engine)


def first_alert_events(events: list, labels: pd.DataFrame, fault_ids) -> dict:
    """fault id -> the engine Event of its first matching alert (evaluate.first_alert order)."""
    from src.analytics import evaluate as V
    df = V.events_table(events, labels)
    df["_i"] = np.arange(len(df))
    tp = df[df.matched.isin(set(fault_ids))].sort_values("onset_ms")
    first = tp.groupby("matched").head(1).set_index("matched")
    return {int(e): events[int(first.at[e, "_i"])] for e in first.index}


def fault_table(events: list, labels: pd.DataFrame, fault_ids, sim: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """One row per fault: truth, frozen answers and the DT dips of the first alert (JSON {meter: dip_pp})."""
    fa = first_alert_events(events, labels, fault_ids)
    rows = []
    for e in fault_ids:
        lab = labels.loc[e]
        ev = fa.get(int(e))
        dips = {} if ev is None else {a.meter_id: float(a.dip_pp) for a in ev.members if a.role == "dt"}
        rows.append({
            "event_id": int(e), "bus": str(lab.bus), "zone": str(lab.zone), "ftype": str(lab.ftype),
            "rf_class": str(lab.rf_class), "detected": ev is not None,
            "ftype_pred": None if ev is None else ev.ftype,
            "zone_frozen": None if ev is None else ev.zone, "zone_node_frozen": None if ev is None else ev.zone_node,
            "baseline_zone": None if ev is None else ev.baseline_zone,
            "baseline_bus": None if ev is None else ev.baseline_bus,
            "head_detected": None if ev is None else bool(ev.head_detected),
            "n_dt": len(dips), "dips": json.dumps(dips, sort_keys=True),
        })
    return pd.DataFrame(rows)
