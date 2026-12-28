"""F7b (paper revision, round 2 of F7): zone location on the IEEE 123-node feeder with a zone margin derived
from the network model.

Commands (run from the worktree root):

    python scripts/revision_f7b.py dev-build     # development draws (heavy queue): 123-node 'revision.f7b.dev',
                                                 # 13-node 'revision.f7b.dev13' on base / lines x0.5 / lines x2
    python scripts/revision_f7b.py dev-curves    # cause analysis and candidate rules on development data only
    python scripts/revision_f7b.py prereg        # pre-registration (commit + tag revision-f7b-cp1 next)
    python scripts/revision_f7b.py seal-and-score  # ONCE, after the tag (heavy queue)

Development data (G7): the 123-node development draw, the 13-node tune half (config/fault_split.yaml) and the
13-node development draws.  The round-1 F7 sealed draw is never read here except by the descriptive
``round1-describe`` command, whose output is not used for any design choice.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
import subprocess
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_source import config  # noqa: E402

OUT = ROOT / "results" / "revision" / "f7b"
DEV = OUT / "dev"
SEALED = OUT / "sealed"
F7 = ROOT / "results" / "revision" / "f7"
F7_BUILD = F7 / "build" / "build_checks.json"
FAULT_DOCS_V2 = ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz"
FAULT_EVENTS_V2 = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
SPLIT_YAML = ROOT / "config" / "fault_split.yaml"
RELAY_YAML = ROOT / "config" / "relay.yaml"

DEV_STREAM_123 = "revision.f7b.dev"
DEV_STREAM_13 = "revision.f7b.dev13"
DEV_N_123 = (300, 20)
DEV_N_13 = (150, 10)
DEV_VARIANTS_13 = ("base", "lines_x0.5", "lines_x2")
DEV_OFFSET_123 = 11000
DEV_OFFSET_13 = 13000

warnings.filterwarnings("ignore")
logging.basicConfig(level=logging.WARNING)


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _default(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, float):
        return None if not math.isfinite(o) else o
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (set, tuple)):
        return list(o)
    if isinstance(o, pd.Timestamp):
        return str(o)
    return str(o)


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=_default) + "\n", encoding="utf-8")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_docs(path: Path, docs: list[dict]) -> None:
    import gzip
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(d, separators=(",", ":")) + "\n")


# --------------------------------------------------------------------------------------------------
# Network contexts
# --------------------------------------------------------------------------------------------------

def ctx_123():
    from src.revision import f7_feeder as G
    from src.revision import f7_run as R
    b = load(F7_BUILD)
    relay = G.relay_from_peak(b["year_peak"]["i_max_a"])
    net = G.build_network_b()
    topo = R.Topology(net)
    return net, topo, relay


# --------------------------------------------------------------------------------------------------
# dev-build (heavy)
# --------------------------------------------------------------------------------------------------

def cmd_dev_build(a) -> int:
    from src.analytics import evaluate as V
    from src.revision import f7_feeder as G
    from src.revision import f7_run as R
    from src.revision import f7b_data as D
    t0 = time.time()
    info = {"started_utc": _now(), "head": _git("rev-parse", "HEAD")}
    parts = a.part or ["123", "13"]
    if "123" in parts:
        net, topo, relay = ctx_123()
        prof = G.profile_factors()
        ev = D.draw_123(net, DEV_STREAM_123, *DEV_N_123, DEV_OFFSET_123)
        folder = DEV / "n123"
        folder.mkdir(parents=True, exist_ok=True)
        ev.to_csv(folder / "events.csv", index=False)
        t1 = time.time()
        docs, sim, lab_path = D.build_123(G.build_network_b(), topo, relay, ev, prof, folder, "f7b-dev-123")
        write_docs(folder / "bursts.jsonl.gz", docs)
        fault_ids = [int(x) for x in ev.event_id[ev.kind == "fault"]]
        with topo.bind():
            labels = V.load_labels(lab_path)
            events, _ = D.engine_events(docs, R.engine_relay(relay))
            tab = D.fault_table(events, labels, fault_ids)
        tab.to_parquet(folder / "faults.parquet")
        info["n123"] = {"stream": DEV_STREAM_123, "faults": len(fault_ids), "documents": len(docs),
                        "detected": int(tab.detected.sum()), "not_cleared": int((~sim.cleared[sim.kind == "fault"]).sum()),
                        "class_mismatches": int(sim.class_mismatches.sum()), "run_s": time.time() - t1}
        print(info["n123"], flush=True)
    if "13" in parts:
        from src.data_source.feeder_model import build_network
        from src.revision import e6_perturb as P
        net13 = build_network("B")
        ev = D.draw_13(net13, DEV_STREAM_13, *DEV_N_13, DEV_OFFSET_13)
        (DEV / "n13").mkdir(parents=True, exist_ok=True)
        ev.to_csv(DEV / "n13" / "events.csv", index=False)
        fault_ids = [int(x) for x in ev.event_id[ev.kind == "fault"]]
        info["n13"] = {}
        for vid in DEV_VARIANTS_13:
            t1 = time.time()
            folder = DEV / "n13" / vid
            docs, sim, labels = D.build_13(vid, ev, folder, f"f7b-dev13-{vid}")
            write_docs(folder / "bursts.jsonl.gz", docs)
            events, _ = D.engine_events(docs, P.engine_relay(P.variant_relay(P.VARIANTS[vid])))
            tab = D.fault_table(events, labels, fault_ids)
            tab.to_parquet(folder / "faults.parquet")
            info["n13"][vid] = {"stream": DEV_STREAM_13, "faults": len(fault_ids), "documents": len(docs),
                                "detected": int(tab.detected.sum()),
                                "not_cleared": int((~sim[sim.kind == "fault"].cleared).sum()),
                                "class_mismatches": int(sim.class_mismatches.sum()), "run_s": time.time() - t1}
            print(vid, info["n13"][vid], flush=True)
    info["run_s"] = time.time() - t0
    prev = load(DEV / "build_info.json") if (DEV / "build_info.json").exists() else {}
    prev.update({k: v for k, v in info.items()})
    dump(DEV / "build_info.json", prev)
    return 0


DEV_NOISE_LEVELS = (0.5, 1.0, 2.0)


def cmd_dev_noise(a) -> int:
    """E5 noise model on the development records (new streams revision.f7b.dev.noise.<net>.<level>)."""
    from src.analytics import evaluate as V
    from src.revision import e6_perturb as P
    from src.revision import f7_run as R
    from src.revision import f7b_data as D
    info = {}
    net, topo, relay = ctx_123()
    ev = pd.read_csv(DEV / "n123" / "events.csv")
    fids = [int(x) for x in ev.event_id[ev.kind == "fault"]]
    for lv in DEV_NOISE_LEVELS:
        t1 = time.time()
        stream = f"revision.f7b.dev.noise.123.{lv:g}"
        b = D.noisy_bursts(DEV / "n123" / "events.npz", lv, config.rng(stream))
        folder = DEV / f"n123_noise_{lv:g}"
        docs = R.burst_documents(b, folder / "events.npz", topo.meters_file, f"f7b-dev-123-noise-{lv:g}")
        with topo.bind():
            labels = V.load_labels(DEV / "n123" / "labels.parquet")
            events, _ = D.engine_events(docs, R.engine_relay(relay))
            tab = D.fault_table(events, labels, fids)
        tab.to_parquet(folder / "faults.parquet")
        info[f"n123_noise_{lv:g}"] = {"stream": stream, "documents": len(docs), "detected": int(tab.detected.sum()),
                                      "run_s": time.time() - t1}
        print(info[f"n123_noise_{lv:g}"], flush=True)
    ev = pd.read_csv(DEV / "n13" / "events.csv")
    fids = [int(x) for x in ev.event_id[ev.kind == "fault"]]
    labels = pd.read_parquet(DEV / "n13" / "base" / "sim.parquet")
    from src.revision import f1_sets as FS
    labels = FS.fault_labels(labels)
    for lv in DEV_NOISE_LEVELS:
        stream = f"revision.f7b.dev.noise.13.{lv:g}"
        b = D.noisy_bursts(DEV / "n13" / "base" / "records.npz", lv, config.rng(stream))
        folder = DEV / f"n13_noise_{lv:g}"
        docs = P.burst_documents(b, folder / "records.npz", f"f7b-dev13-noise-{lv:g}")
        events, _ = D.engine_events(docs, P.engine_relay(P.variant_relay(P.VARIANTS["base"])))
        tab = D.fault_table(events, labels, fids)
        tab.to_parquet(folder / "faults.parquet")
        info[f"n13_noise_{lv:g}"] = {"stream": stream, "documents": len(docs), "detected": int(tab.detected.sum())}
        print(info[f"n13_noise_{lv:g}"], flush=True)
    prev = load(DEV / "build_info.json")
    prev["noise"] = info
    dump(DEV / "build_info.json", prev)
    return 0


def tune_half_table():
    """13-node tune half (faults_tune) of the v2 set: frozen engine, frozen relay (light)."""
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.revision import f7b_data as D
    split = V.load_split(SPLIT_YAML)
    ft, qt = split["faults_tune"], split["quiet_tune"]
    docs = V.select_docs(V.read_docs(FAULT_DOCS_V2), ft + qt)
    labels = V.load_labels(FAULT_EVENTS_V2)
    events, _ = D.engine_events(docs, E.load_relay(RELAY_YAML))
    return D.fault_table(events, labels, ft)


# --------------------------------------------------------------------------------------------------
# Models and rule evaluation (shared by dev-curves and the sealed scoring)
# --------------------------------------------------------------------------------------------------

GRID_ABS = tuple(np.round(np.arange(0.25, 3.0001, 0.25), 2))          # evaluate.GRID_DELTA
GRID_REL = tuple(np.round(np.arange(0.0025, 0.0801, 0.0025), 4))
F6_KAPPA = 0.5                                                        # F1/F6 pre-registered kappa*
LOCAL_LAMBDAS = (0.25, 0.33, 0.5, 0.67)
LOCAL_CAPS = (None, 1, 2, 4)                                          # x hi_min of the feeder
FROZEN_DELTA = 1.75


def models_123(net=None, topo=None, line_factor: float = 1.0, line_sigma: float = 0.0, rng=None):
    """Geometry and model margins of the 123-node feeder.  G11 only: the MODEL's line lengths x
    ``line_factor`` (uniform) or x (1 + line_sigma N(0, 1)) per line, clipped at 0.1 (the data are not changed)."""
    from src.revision import f7b_zone as ZR
    if net is None:
        net, topo, _ = ctx_123()
    model_net = net
    if line_factor != 1.0 or line_sigma > 0:
        from src.revision import f7_feeder as G
        model_net = G.build_network_b()
        f = np.full(len(model_net.line), line_factor)
        if line_sigma > 0:
            f = f * np.clip(1.0 + line_sigma * rng.standard_normal(len(f)), 0.1, None)
        model_net.line["length_km"] = model_net.line.length_km.to_numpy() * f
        import pandapower as pp
        pp.runpp_3ph(model_net)
    with topo.bind():
        geo = ZR.geometry_current()
        r = ZR.model_ratios(model_net)
        mm = ZR.ModelMargins.from_ratios(r, geo)
        f6 = ZR.f6_separations(r, geo)
    return geo, mm, f6


def models_13(vid: str = "base", line_factor: float = 1.0):
    from src.revision import e6_perturb as P
    from src.revision import f7b_zone as ZR
    net = P.build_variant_network(P.VARIANTS[vid])
    if line_factor != 1.0:
        net.line["length_km"] = net.line.length_km * line_factor
        import pandapower as pp
        pp.runpp_3ph(net)
    geo = ZR.geometry_current()
    r = ZR.model_ratios(net)
    return geo, ZR.ModelMargins.from_ratios(r, geo), ZR.f6_separations(r, geo)


def rule_answers(tab: pd.DataFrame, geo, mm, f6: dict, scale_ref_hi_min: float) -> pd.DataFrame:
    """Per detected fault: zone answers of every candidate rule (columns z_<rule>)."""
    from src.revision import f7b_zone as ZR
    eps_f6 = F6_KAPPA * min(f6.values())
    delta_scaled = FROZEN_DELTA * mm.detail["hi_min"] / scale_ref_hi_min
    rows = []
    for r in tab.itertuples():
        dips = json.loads(r.dips)
        if not r.detected or not dips:
            rows.append({"event_id": r.event_id})
            continue
        loc = ZR.answer_local(dips, geo, mm)
        zs = ZR.zone_set_local(dips, geo, mm)
        f7 = ZR.answer_f7b(dips, geo, mm)
        zs7 = ZR.zone_set_f7b(dips, geo, mm)
        dmax = max(dips.values())
        row = {"event_id": r.event_id, "D_pp": dmax,
               "z_frozen_re": ZR.answer_abs(dips, geo, FROZEN_DELTA)[0],
               "z_f6": ZR.answer_rel(dips, geo, eps_f6)[0],
               "z_f6c": ZR.answer_rel(dips, geo, F6_KAPPA * mm.detail["hi_min"])[0],
               "z_global": ZR.answer_rel(dips, geo, mm.eps_global)[0],
               "z_scaled": ZR.answer_abs(dips, geo, delta_scaled)[0],
               "z_local": loc["zone"], "local_fallback": loc["fallback"], "local_eps": loc["eps"],
               "zset_local": ",".join(zs), "zset_n": len(zs),
               "z_f7b": f7["zone"], "f7b_node": f7["node"], "f7b_candidate": f7["candidate"], "f7b_eps": f7["eps"],
               "f7b_fallback": f7["fallback"], "zset_f7b": ",".join(zs7), "zset_f7b_n": len(zs7),
               "resolvable": ZR.oracle_resolvable(dips, geo, r.zone)}
        for lam in LOCAL_LAMBDAS:
            for cm in LOCAL_CAPS:
                cap = None if cm is None else cm * mm.detail["hi_min"]
                row[f"loc_{lam:g}_{cm}"] = ZR.answer_local(dips, geo, mm, lam, cap)["zone"]
        for d in GRID_ABS:
            row[f"abs_{d:.2f}"] = ZR.answer_abs(dips, geo, float(d))[0]
        for e in GRID_REL:
            row[f"rel_{e:.4f}"] = ZR.answer_rel(dips, geo, float(e))[0]
        rows.append(row)
    out = tab.merge(pd.DataFrame(rows), on="event_id", how="left")
    out.attrs.update({"eps_f6": eps_f6, "delta_scaled": delta_scaled, "eps_global": mm.eps_global})
    return out


def _rel_dir(geo, node_or_bus: str, true_bus: str) -> str:
    if node_or_bus is None or (isinstance(node_or_bus, float) and math.isnan(node_or_bus)):
        return "no_dt_detection"
    if node_or_bus == true_bus:
        return "same_node"
    if node_or_bus in geo.path(true_bus):
        return "upstream"
    if true_bus in geo.path(node_or_bus):
        return "downstream"
    return "wrong_branch"


def summarise(ans: pd.DataFrame, geo, mm) -> dict:
    """Accuracies, paired tests and the cause-analysis quantities of one development set."""
    from src.revision import f7b_zone as ZR
    det = ans[ans.detected & ans.z_local.notna()]
    n = int(len(det))
    ok = lambda col: (det[col] == det.zone)  # noqa: E731
    base_ok = det.baseline_zone == det.zone

    def paired(col, ref):
        a, b = ok(col), ref
        bb, cc = int((a & ~b).sum()), int((~a & b).sum())
        return {"k": int(a.sum()), "n": n, "b": bb, "c": cc, "p_one_sided": ZR.mcnemar_one_sided(bb, cc)}

    rules = {"frozen": "zone_frozen", "frozen_recomputed": "z_frozen_re", "f6_eps": "z_f6",
             "f6_corrected_eps": "z_f6c", "global_eps": "z_global", "scaled_delta": "z_scaled",
             "local_mid": "z_local", "f7b": "z_f7b"}
    out = {"faults": int(len(ans)), "detected_with_dt": n,
           "local_variants": {c[4:]: int(ok(c).sum()) for c in det.columns if c.startswith("loc_")},
           "baseline": {"k": int(base_ok.sum()), "n": n},
           "rules_vs_baseline": {k: paired(c, base_ok) for k, c in rules.items()},
           "rules_vs_frozen": {k: paired(c, ok("zone_frozen")) for k, c in rules.items()},
           "params": {"eps_f6": ans.attrs.get("eps_f6"), "delta_scaled": ans.attrs.get("delta_scaled"),
                      "eps_global": mm.eps_global, "hi_min": mm.detail["hi_min"],
                      "hi_min_bus": mm.detail["hi_min_bus"], "lo_max": mm.detail["lo_max"],
                      "lo_max_bus": mm.detail["lo_max_bus"]},
           "curve_abs_delta": {f"{d:.2f}": int(ok(f"abs_{d:.2f}").sum()) for d in GRID_ABS},
           "curve_rel_eps": {f"{e:.4f}": int(ok(f"rel_{e:.4f}").sum()) for e in GRID_REL},
           "local_mid_fallbacks": int(det.local_fallback.sum()),
           "f7b_fallbacks": int(det.f7b_fallback.sum()),
           "zone_set_f7b": {"single_zone": int((det.zset_f7b_n == 1).sum()),
                            "set_contains_true": int(sum(z in s.split(",") for z, s in zip(det.zone, det.zset_f7b))),
                            "mean_set_size": float(det.zset_f7b_n.mean())},
           "zone_set_local": {"single_zone": int((det.zset_n == 1).sum()),
                              "set_contains_true": int(sum(z in s.split(",") for z, s in zip(det.zone, det.zset_local))),
                              "mean_set_size": float(det.zset_n.mean())},
           "oracle_resolvable": int(det.resolvable.sum())}
    # error directions and the absolute separation in pp at the true bus
    for name, col, node_col in (("frozen", "zone_frozen", "zone_node_frozen"),):
        wrong = det[~ok(col)]
        out[f"{name}_error_direction"] = {k: int(v) for k, v in pd.Series(
            [_rel_dir(geo, nd, b) for nd, b in zip(wrong[node_col], wrong.bus)]).value_counts().items()}
    sep_pp = []
    for r in det.itertuples():
        iv = mm.intervals.get(r.bus)
        sep_pp.append(np.nan if iv is None or iv["hi"] is None else r.D_pp * iv["hi"])
    det = det.assign(sep_pp=sep_pp)
    fz = ok("zone_frozen")
    bins = [0, 0.75, 1.25, 1.75, 2.5, 4, 1e9]
    lab = ["<0.75", "0.75-1.25", "1.25-1.75", "1.75-2.5", "2.5-4", ">=4"]
    cut = pd.cut(det.sep_pp, bins, labels=lab, right=False)
    out["frozen_by_model_separation_pp"] = {
        str(b): {"n": int((cut == b).sum()), "frozen_correct": int(fz[cut == b].sum()),
                 "local_correct": int(ok("z_local")[cut == b].sum()),
                 "f7b_correct": int(ok("z_f7b")[cut == b].sum()),
                 "baseline_correct": int(base_ok[cut == b].sum())} for b in lab}
    out["model_separation_pp_quantiles"] = {q: float(det.sep_pp.quantile(q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)}
    # zone kind of the true zone (trunk single-bus zones without DT vs others)
    dt_zones = {geo.zone[b] for b in geo.meter_bus.values()}
    kind = det.zone.map(lambda z: "dt_zone" if z in dt_zones else "dt_less_zone")
    out["by_true_zone_kind"] = {k: {"n": int((kind == k).sum()), "frozen": int(fz[kind == k].sum()),
                                    "local": int(ok("z_local")[kind == k].sum()),
                                    "f7b": int(ok("z_f7b")[kind == k].sum()),
                                    "baseline": int(base_ok[kind == k].sum())} for k in ("dt_zone", "dt_less_zone")}
    return out


def measured_vs_model(ans: pd.DataFrame, geo, mm) -> dict:
    """Measured relative dips against the model: inside spread (DTs at or below the true bus) and the
    largest competing relative dip, per fault; the model's lo / hi at the true bus."""
    rows = []
    for r in ans[ans.detected].itertuples():
        dips = json.loads(r.dips)
        if not dips:
            continue
        dmax = max(dips.values())
        inside = [m for m, b in geo.meter_bus.items() if r.bus in geo.path(b) and m in dips]
        node = geo.cun([geo.meter_bus[m] for m in inside]) if inside else r.bus
        # competitors: DTs whose inclusion with the inside set moves the answer out of the true zone
        comp = [m for m in dips if m not in inside and geo.zone[geo.cun([node, geo.meter_bus[m]])] != r.zone]
        iv = mm.intervals.get(r.bus, {})
        rows.append({"event_id": r.event_id, "inside_spread": (1 - min(dips[m] for m in inside) / dmax) if inside else np.nan,
                     "comp_gap": (1 - max(dips[m] for m in comp) / dmax) if comp else np.nan,
                     "lo": iv.get("lo"), "hi": iv.get("hi"), "ftype": r.ftype, "rf": r.rf_class})
    df = pd.DataFrame(rows)
    q = lambda s: {p: float(s.quantile(p)) for p in (0.1, 0.5, 0.9)} if s.notna().any() else None  # noqa: E731
    return {"n": int(len(df)),
            "inside_spread_minus_model_lo": q(df.inside_spread - df.lo.astype(float)),
            "comp_gap_minus_model_hi": q(df.comp_gap - df.hi.astype(float)),
            "inside_spread": q(df.inside_spread), "comp_gap": q(df.comp_gap),
            "inside_spread_by_ftype": {t: q(g.inside_spread) for t, g in df.groupby("ftype")},
            "comp_gap_rel_to_hi_by_ftype": {t: q(g.comp_gap / g.hi.astype(float)) for t, g in df.groupby("ftype")}}


def dev_sets():
    """(name, table loader, model loader) of every development set."""
    return [
        ("n123_dev", lambda: pd.read_parquet(DEV / "n123" / "faults.parquet"), lambda: models_123()),
        ("n13_tune_half", tune_half_table, lambda: models_13("base")),
    ] + [(f"n13_dev_{vid}", (lambda vid=vid: pd.read_parquet(DEV / "n13" / vid / "faults.parquet")),
          (lambda vid=vid: models_13(vid))) for vid in DEV_VARIANTS_13] + [
        (f"n123_dev_noise_{lv:g}", (lambda lv=lv: pd.read_parquet(DEV / f"n123_noise_{lv:g}" / "faults.parquet")),
         lambda: models_123()) for lv in DEV_NOISE_LEVELS if (DEV / f"n123_noise_{lv:g}" / "faults.parquet").exists()
    ] + [
        (f"n13_dev_noise_{lv:g}", (lambda lv=lv: pd.read_parquet(DEV / f"n13_noise_{lv:g}" / "faults.parquet")),
         lambda: models_13("base")) for lv in DEV_NOISE_LEVELS if (DEV / f"n13_noise_{lv:g}" / "faults.parquet").exists()
    ]


def cmd_dev_curves(a) -> int:
    from src.revision import f7b_zone as ZR
    t0 = time.time()
    _, mm13, _ = models_13("base")
    ref = mm13.detail["hi_min"]
    out = {"what": "F7b development curves (G7): 123-node development draw (revision.f7b.dev), 13-node tune half, "
                   "13-node development draws (revision.f7b.dev13) on base / lines x0.5 / lines x2; no sealed set read",
           "written_utc": _now(), "head": _git("rev-parse", "HEAD"), "scale_ref_hi_min_13node_base": ref,
           "sets": {}}
    keep = {}
    for name, ltab, lmod in dev_sets():
        tab = ltab()
        geo, mm, f6 = lmod()
        ans = rule_answers(tab, geo, mm, f6, ref)
        keep[name] = ans
        s = summarise(ans, geo, mm)
        s["measured_vs_model"] = measured_vs_model(ans, geo, mm)
        s["model"] = {"intervals": mm.intervals, "eps_local": mm.eps_local, "detail": mm.detail,
                      "f6_s_min": min(f6.values()), "f6_s_min_bus": min(f6, key=f6.get)}
        out["sets"][name] = s
        ans.drop(columns=[c for c in ans.columns if c.startswith(("abs_", "rel_")) or c == "dips"]).to_csv(
            DEV / f"answers_{name}.csv", index=False)
        print(name, json.dumps({k: (v["k"], v["b"], v["c"], round(v["p_one_sided"], 4))
                                for k, v in s["rules_vs_baseline"].items()}), "baseline", s["baseline"], flush=True)
    # selection (rule fixed before the curves were read: largest minimum accuracy, as a proportion, over the
    # five noise-free development sets; ties: the simpler rule, then lam closest to 0.5)
    clean = [k for k in out["sets"] if "noise" not in k]
    cand = {}
    for k in clean:
        st = out["sets"][k]
        n = st["detected_with_dt"]
        for r, v in st["rules_vs_baseline"].items():
            cand.setdefault(r, {})[k] = v["k"] / n
        for r, v in st["local_variants"].items():
            cand.setdefault(f"local_{r}", {})[k] = v / n
    out["selection"] = {"rule": "largest minimum accuracy (proportion) over the noise-free development sets "
                                + str(clean),
                        "min_accuracy": {r: min(v.values()) for r, v in cand.items()},
                        "per_set": cand}
    out["selection"]["best"] = max(out["selection"]["min_accuracy"], key=out["selection"]["min_accuracy"].get)
    # power of the one-sided exact McNemar test (F7b vs deepest-DT baseline) from the 123-node dev draw
    from src.analytics import evaluate as V
    s = out["sets"]["n123_dev"]["rules_vs_baseline"]["f7b"]
    pb, pc = s["b"] / s["n"], s["c"] / s["n"]
    pb_lo, pc_hi = V.wilson(s["b"], s["n"])["lo"], V.wilson(s["c"], s["n"])["hi"]
    ns = (50, 75, 100, 150, 200, 300)
    out["power_123"] = {"p_b": pb, "p_c": pc, "curve": {str(n): ZR.power_mcnemar(pb, pc, n) for n in ns},
                        "conservative": {"p_b_wilson_lo": pb_lo, "p_c_wilson_hi": pc_hi,
                                         "curve": {str(n): ZR.power_mcnemar(pb_lo, pc_hi, n) for n in ns}},
                        "frozen_on_dev_for_reference": out["sets"]["n123_dev"]["rules_vs_baseline"]["frozen"],
                        "frozen_curve": {str(n): ZR.power_mcnemar(
                            out["sets"]["n123_dev"]["rules_vs_baseline"]["frozen"]["b"] / s["n"],
                            out["sets"]["n123_dev"]["rules_vs_baseline"]["frozen"]["c"] / s["n"], n) for n in ns}}
    out["run_s"] = time.time() - t0
    dump(DEV / "curves.json", out)
    print(json.dumps(out["power_123"], indent=1))
    return 0


# --------------------------------------------------------------------------------------------------
# Pre-registration, sealed sets, scoring once
# --------------------------------------------------------------------------------------------------

TAG = "revision-f7b-cp1"
PREREG_JSON = OUT / "preregistration.json"
SEALED_STREAM_123 = "revision.f7b.sealed123"
SEALED_STREAM_13 = "revision.f7b.sealed13"
SEALED_N_123 = (100, 100)
SEALED_N_13 = (100, 100)
SEALED_OFFSET_123 = 12000
SEALED_OFFSET_13 = 14000
BOOT = "revision.f7b.zone.bootstrap"
G11_MODEL_LINE_FACTORS = (0.25, 0.5, 0.67, 0.8, 0.9, 1.1, 1.25, 1.5, 2.0, 4.0)
G11_MODEL_LINE_SIGMAS = (0.1, 0.2, 0.3, 0.5)
G11_MODEL_LINE_SEEDS = (0, 1, 2)
G11_NOISE_LEVELS_123 = (0.1, 0.25, 0.5, 1.0, 2.0, 5.0)
G11_NOISE_LEVELS_13 = (0.5, 2.0)
G11_LOAD_FACTOR = 1.3


def _import_f7_script():
    sys.path.insert(0, str(ROOT / "scripts"))
    import revision_f7 as F7S
    return F7S


def zone_compare(tab: pd.DataFrame, geo, mm, eps_f6: float, boot: str) -> dict:
    """Frozen, F6-eps and F7b zone answers on the same first alerts, against the deepest-DT baseline and
    against each other; paired bootstrap (2000) and exact McNemar (one-sided: rule better)."""
    from src.analytics import evaluate as V
    from src.revision import f7b_zone as ZR
    # every detected fault counts (round-1 definition: first alert of each detected fault); a first alert
    # without DT members has no zone answer and counts as wrong for every rule and the baseline
    det = tab[tab.detected].copy()
    none = {"zone": None, "node": None, "fallback": False}
    f7 = [ZR.answer_f7b(json.loads(d), geo, mm) if n else none for d, n in zip(det.dips, det.n_dt)]
    det["z_f7b"] = [a["zone"] for a in f7]
    det["f7b_node"] = [a["node"] for a in f7]
    det["f7b_fallback"] = [a["fallback"] for a in f7]
    det["z_f6"] = [ZR.answer_rel(json.loads(d), geo, eps_f6)[0] if n else None for d, n in zip(det.dips, det.n_dt)]
    det["zset_f7b"] = [",".join(ZR.zone_set_f7b(json.loads(d), geo, mm)) if n else "" for d, n in
                       zip(det.dips, det.n_dt)]
    base = (det.baseline_zone == det.zone).to_numpy()
    out = {"n": int(len(det)), "n_without_dt_members": int((det.n_dt == 0).sum()),
           "baseline": V.wilson(int(base.sum()), len(det)), "rules": {}}
    for r, col in (("frozen", "zone_frozen"), ("f6_eps", "z_f6"), ("f7b", "z_f7b")):
        ok = (det[col] == det.zone).to_numpy()
        pb = V.paired_accuracy_bootstrap(ok, base, config.rng(f"{boot}.{r}"), 2000)
        pb["mcnemar_one_sided_p_engine_better"] = ZR.mcnemar_one_sided(pb["mcnemar"]["b"], pb["mcnemar"]["c"])
        fz = (det.zone_frozen == det.zone).to_numpy()
        bb, cc = int((ok & ~fz).sum()), int((~ok & fz).sum())
        wrong = det[~ok]
        nodes = wrong.zone_node_frozen if r == "frozen" else (wrong.f7b_node if r == "f7b" else None)
        out["rules"][r] = {
            "accuracy": V.wilson(int(ok.sum()), len(det)), "vs_baseline": pb,
            "vs_frozen": {"b_rule_only": bb, "c_frozen_only": cc, "p_one_sided_rule_better": ZR.mcnemar_one_sided(bb, cc),
                          "p_one_sided_frozen_better": ZR.mcnemar_one_sided(cc, bb)},
            "error_direction": None if nodes is None else {
                k: int(v) for k, v in pd.Series([_rel_dir(geo, nd, b) for nd, b in zip(nodes, wrong.bus)]).value_counts().items()},
            "per_type": {t: int(((det[col] == det.zone) & (det.ftype == t)).sum()) for t in ("SLG", "LL", "LLG", "3PH")}}
    out["per_type_n"] = {t: int((det.ftype == t).sum()) for t in ("SLG", "LL", "LLG", "3PH")}
    out["f7b_fallbacks"] = int(det.f7b_fallback.sum())
    ns = det.zset_f7b.str.split(",").map(len)
    out["f7b_zone_set_descriptive"] = {"single_zone": int((ns == 1).sum()), "mean_set_size": float(ns.mean()),
                                       "set_contains_true": int(sum(z in s.split(",") for z, s in zip(det.zone, det.zset_f7b)))}
    out["per_fault"] = {int(r.event_id): {"bus": r.bus, "zone": r.zone, "ftype": r.ftype, "rf_class": r.rf_class,
                                          "D_pp": max(json.loads(r.dips).values()) if r.n_dt else None,
                                          "frozen": r.zone_frozen,
                                          "baseline": r.baseline_zone, "f6_eps": r.z_f6, "f7b": r.z_f7b,
                                          "f7b_set": r.zset_f7b} for r in det.itertuples()}
    return out


def criteria_with_zone(frozen_score: dict, zc: dict, rule: str) -> dict:
    """Round-1 F7 criteria C1-C5 (scripts/revision_f7.py evaluate_criteria, unchanged code), with the zone
    answer of ``rule`` in C3; C1, C2, C4, C5 come from the frozen engine (the F7b layer changes only the zone)."""
    F7S = _import_f7_script()
    s = dict(frozen_score)
    r = zc["rules"][rule]
    s["zone"] = {"accuracy": r["accuracy"], "baseline_deepest_dt_accuracy": zc["baseline"]}
    s["zone_engine_minus_baseline"] = r["vs_baseline"]
    c = F7S.evaluate_criteria(s)
    c["zone_rule_in_C3"] = rule
    return c


CRITERIA_PRIMARY = {
    "basis": "round-1 F7 criteria C1-C5 unchanged (results/revision/f7/preregistration.json criteria; code "
             "scripts/revision_f7.py evaluate_criteria, called unchanged), on the NEW 123-node sealed draw "
             "(revision.f7b.sealed123, 100 faults + 100 quiet windows, the round-1 sizes): C1 100/100 detected; "
             "C2 0/100 quiet windows with an alarm and 0 false-positive alerts; C3 zone accuracy of the F7b rule above "
             "the deepest-single-DT baseline on the same detected faults, exact one-sided McNemar p < 0.05; C4 4-class "
             "type accuracy >= 81/100; C5 late or untyped first alerts <= 1. C1, C2, C4, C5 are properties of the frozen "
             "engine (F7b changes only the zone answer of the same events)",
    "N1_no_regression_13node": "13-node sealed draw (revision.f7b.sealed13, 100 faults + 100 quiet): F7b zone "
                               "correct count >= frozen engine zone correct count on the same detected faults",
    "verdict": "PASS if C1-C5 on the 123-node draw and N1 all pass; otherwise FAIL with the failing criteria",
}

COMPARISONS = {
    "frozen_engine": "frozen engine delta 1.75 pp, criteria C1-C5 on the same new draws (the round-1 method of record)",
    "f6_eps": "F6 epsilon rule: relative margin kappa x s_min with F6's separation (f1_rules.zone_separations; "
              "kappa 0.5), zone answer on the same first alerts (123-node eps 0.00075; 13-node 0.0276)",
    "f1_final_rule_set": "full F1 final rule set on the 123-node sealed documents, parameters transferred by the F1 "
                         "rules (round-1 secondary, descriptive)",
    "round1_sealed_rescored": "the round-1 F7 sealed draw (revision.f7.faults; seen) re-scored with F7b: descriptive "
                              "only, no claim",
}

G11 = {
    "model_line_factor": f"the rule's network MODEL with every line length x f, f in {list(G11_MODEL_LINE_FACTORS)} "
                         "(data unchanged): F7b zone accuracy and C3 p on the 123-node sealed draw",
    "model_line_sigma": f"model line lengths x (1 + sigma N(0,1)) per line, sigma in {list(G11_MODEL_LINE_SIGMAS)}, "
                        f"seeds {list(G11_MODEL_LINE_SEEDS)}, streams revision.f7b.g11.lines.<sigma>.<seed>",
    "measurement_noise": f"E5 noise model (multiplicative Gaussian on every V and I sample) at "
                         f"{list(G11_NOISE_LEVELS_123)} % on the 123-node sealed records (streams "
                         f"revision.f7b.g11.noise.123.<level>) and {list(G11_NOISE_LEVELS_13)} % on the 13-node "
                         "sealed records (revision.f7b.g11.noise.13.<level>): frozen, F6-eps, F7b, baseline",
    "load_x1.3": "123-node sealed events re-simulated with pre-fault DT load x 1.3 (model at nominal load)",
    "breaking_point": "smallest perturbation at which F7b no longer beats the baseline at one-sided p < 0.05 "
                      "or falls below the frozen engine",
}


def cmd_prereg(a) -> int:
    from src.revision import f7b_zone as ZR
    curves = load(DEV / "curves.json")
    geo, mm, f6 = models_123()
    geo13, mm13, f613 = models_13("base")
    pr = {
        "package": "f7b", "round": 2, "of": "f7", "reviewer_comment": 6,
        "status": "round 2 of F7: an extension designed AFTER the round-1 (f7) sealed results were seen; the "
                  "round-1 result stays the result of record for f7; round 2 is reported next to it",
        "development_data": "123-node development draw revision.f7b.dev (300 faults + 20 quiet), 13-node tune half "
                            "(config/fault_split.yaml faults_tune), 13-node development draws revision.f7b.dev13 "
                            "(150 faults + 10 quiet) on base / lines x0.5 / lines x2, E5 noise on the development "
                            "records (revision.f7b.dev.noise.*); dev/curves.json, dev/build_info.json",
        "solution_log": "results/revision/f7b/solution_log.md",
        "rule": {
            "name": "F7b zone rule (src/revision/f7b_zone.py answer_f7b), applied to the first alert of every "
                    "detected fault of the frozen engine (engine unchanged)",
            "model": "positive-sequence Thevenin matrix of the solved network model: r[k][j] = |Z1[j,k]| / |Z1[k,k]|; "
                     "for every fault bus k the ideal relative-margin interval [lo_k, hi_k) giving zone(k) "
                     "(f7b_zone.intervals); feeder separation s* = min_k hi_k",
            "margin": "candidate n: eps_n = (lo_n + s*) / 2 (eps_n = lo_n if lo_n >= s*)",
            "walk": "candidates = buses on the deepest DT's path to the root, deepest first; answer = zone of the "
                    "first candidate whose set {DT: dip >= D (1 - eps_n)} has its most upstream common node in "
                    "zone(n); fallback eps_global = middle of [max lo, min hi]",
            "parameters": {"lambda": ZR.F7B_LAMBDA, "cap_x_hi_min": ZR.F7B_CAP_X_HI_MIN},
            "selection_on_dev": {"rule": curves["selection"]["rule"], "best": curves["selection"]["best"],
                                 "min_accuracy": curves["selection"]["min_accuracy"]},
            "values_123": {"s_star": mm.detail["hi_min"], "s_star_bus": mm.detail["hi_min_bus"],
                           "eps_global": mm.eps_global, "intervals": mm.intervals,
                           "f6_s_min": min(f6.values()), "f6_s_min_bus": min(f6, key=f6.get),
                           "f6_eps": F6_KAPPA * min(f6.values())},
            "values_13": {"s_star": mm13.detail["hi_min"], "s_star_bus": mm13.detail["hi_min_bus"],
                          "eps_global": mm13.eps_global, "intervals": mm13.intervals,
                          "f6_eps": F6_KAPPA * min(f613.values())},
        },
        "sample_size": {
            "n_faults_123": SEALED_N_123[0], "n_quiet_123": SEALED_N_123[1],
            "rule": "smallest n of the grid (50, 75, 100, 150, 200, 300) with power >= 0.80 of the exact one-sided "
                    "McNemar test at alpha 0.05 under the CONSERVATIVE development effect (Wilson 95 % lower bound "
                    "of the F7b-only rate, upper bound of the baseline-only rate, 123-node development draw), and "
                    "not below the round-1 n of 100 (so C1-C5 keep their round-1 numbers)",
            "power": curves["power_123"],
            "heavy_queue": "round-1 seal-and-score 253 s for 2 x 200 events; dev 123-node build 430 s for 320 events",
        },
        "sealed_sets": {"n123": {"stream": SEALED_STREAM_123, "faults": SEALED_N_123[0], "quiet": SEALED_N_123[1],
                                 "event_id_offset": SEALED_OFFSET_123,
                                 "path": "f7b_data.draw_123 / build_123 (round-1 f7_run path), frozen engine"},
                        "n13": {"stream": SEALED_STREAM_13, "faults": SEALED_N_13[0], "quiet": SEALED_N_13[1],
                                "event_id_offset": SEALED_OFFSET_13,
                                "path": "f7b_data.draw_13 / build_13 (F1 fresh-draw path, E6a base variant)"},
                        "streams_used_before": "revision.f7.faults, revision.f7.zone.bootstrap*, revision.f7.dryrun.* "
                                               "(round 1); revision.f7b.dev, revision.f7b.dev13, "
                                               "revision.f7b.dev.noise.*, revision.f7b.smoke.*, revision.f7b.dryrun.* "
                                               "(this round, development / smoke / pipeline dry run only; the dry "
                                               "run wrote outside the repository and no score of it was used)",
                        "bootstrap_streams": f"{BOOT}.<rule>, {BOOT}.n13.<rule>, {BOOT}.frozen_engine, "
                                             f"{BOOT}.n13.frozen_engine, {BOOT}.g11.<rule>, {BOOT}.g11.n13.<rule>, "
                                             f"{BOOT}.round1.<rule>"},
        "criteria_primary": CRITERIA_PRIMARY,
        "comparisons": COMPARISONS,
        "g11": G11,
        "code": ["src/revision/f7b_zone.py", "src/revision/f7b_data.py", "scripts/revision_f7b.py",
                 "tests/revision/test_f7b.py"],
        "written_utc": _now(), "head": _git("rev-parse", "HEAD"),
    }
    dump(PREREG_JSON, pr)
    md = ["# F7b pre-registration (round 2 of F7: zone margin from the network model)", "",
          "Machine-readable record: `preregistration.json`. Solution log: `solution_log.md`.", "",
          f"Status: {pr['status']}.", "", "## Rule", ""]
    md += [f"- **{k}**: {v}" for k, v in pr["rule"].items() if k in ("name", "model", "margin", "walk", "parameters")]
    md += [f"- 123-node: s* {mm.detail['hi_min']:.5f} (bus {mm.detail['hi_min_bus']}), eps_global {mm.eps_global:.5f}; "
           f"F6 eps {F6_KAPPA * min(f6.values()):.5f}",
           f"- 13-node: s* {mm13.detail['hi_min']:.5f} (bus {mm13.detail['hi_min_bus']}), eps_global "
           f"{mm13.eps_global:.5f}; F6 eps {F6_KAPPA * min(f613.values()):.5f}", "",
           "## Primary criteria (round-1 F7 C1-C5 unchanged, plus N1)", ""]
    md += [f"- **{k}**: {v}" for k, v in CRITERIA_PRIMARY.items()]
    md += ["", "## Sample size", "", f"- {pr['sample_size']['rule']}",
           f"- power at n = 100: development effect {curves['power_123']['curve']['100']:.3f}; conservative "
           f"{curves['power_123']['conservative']['curve']['100']:.3f}", "", "## Sealed sets (generated after this commit)", ""]
    md += [f"- **{k}**: {v}" for k, v in pr["sealed_sets"].items()]
    md += ["", "## Comparisons on the same sealed sets", ""] + [f"- **{k}**: {v}" for k, v in COMPARISONS.items()]
    md += ["", "## G11 sweeps", ""] + [f"- **{k}**: {v}" for k, v in G11.items()]
    (OUT / "preregistration.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("wrote", PREREG_JSON.relative_to(ROOT))
    return 0


def check_prereg() -> str:
    cp1 = _git("rev-list", "-n", "1", TAG)
    diff = _git("diff", "--name-only", cp1, "--", "src", "scripts", "config", "tests")
    if diff:
        raise SystemExit(f"code changed since {TAG}: {diff}")
    rc = subprocess.run([sys.executable, str(ROOT / "scripts" / "revision_guard.py"), "check"], cwd=ROOT,
                        capture_output=True, text=True)
    if rc.returncode != 0 or "PASS" not in rc.stdout:
        raise SystemExit("guard did not pass:\n" + rc.stdout + rc.stderr)
    if (SEALED / "generated.json").exists() or (OUT / "scored_once.json").exists():
        raise SystemExit("a sealed draw / scoring already exists: refusing a second one")
    return cp1


def cmd_seal_and_score(a) -> int:
    from src.analytics import evaluate as V
    from src.data_source.feeder_model import build_network
    from src.revision import e6_perturb as P
    from src.revision import f7_feeder as G
    from src.revision import f7_run as R
    from src.revision import f7b_data as D
    from src.revision import f7b_zone as ZR
    global OUT, SEALED, SEALED_STREAM_123, SEALED_STREAM_13, SEALED_N_123, SEALED_N_13, BOOT
    global G11_MODEL_LINE_FACTORS, G11_MODEL_LINE_SIGMAS, G11_MODEL_LINE_SEEDS, G11_NOISE_LEVELS_123, G11_NOISE_LEVELS_13
    if a.dryrun:
        # pipeline integrity only, before cp1: throw-away streams, tiny sizes, output outside the repository
        OUT = Path(a.dryrun)
        SEALED = OUT / "sealed"
        SEALED_STREAM_123, SEALED_STREAM_13 = "revision.f7b.dryrun.123", "revision.f7b.dryrun.13"
        SEALED_N_123, SEALED_N_13 = (6, 4), (6, 4)
        BOOT = "revision.f7b.dryrun.bootstrap"
        G11_MODEL_LINE_FACTORS, G11_MODEL_LINE_SIGMAS, G11_MODEL_LINE_SEEDS = (0.5,), (0.2,), (0,)
        G11_NOISE_LEVELS_123, G11_NOISE_LEVELS_13 = (0.5,), (0.5,)
        cp1 = "dryrun"
    else:
        cp1 = check_prereg()
    t0 = time.time()
    SEALED.mkdir(parents=True, exist_ok=True)
    gen = {"started_utc": _now(), "prereg_commit": cp1, "tag": TAG, "head": _git("rev-parse", "HEAD"),
           "streams": {"n123": SEALED_STREAM_123, "n13": SEALED_STREAM_13}, "previous": None}
    dump(SEALED / "generated.json", gen)
    # ---- build both sealed draws (labels written, not read)
    net, topo, relay = ctx_123()
    prof = G.profile_factors()
    ev123 = D.draw_123(net, SEALED_STREAM_123, *SEALED_N_123, SEALED_OFFSET_123)
    (SEALED / "n123").mkdir(parents=True, exist_ok=True)
    ev123.to_csv(SEALED / "n123" / "events.csv", index=False)
    docs123, sim123, lab123 = D.build_123(G.build_network_b(), topo, relay, ev123, prof, SEALED / "n123",
                                          "f7b-sealed-123")
    net13 = build_network("B")
    ev13 = D.draw_13(net13, SEALED_STREAM_13, *SEALED_N_13, SEALED_OFFSET_13)
    (SEALED / "n13").mkdir(parents=True, exist_ok=True)
    ev13.to_csv(SEALED / "n13" / "events.csv", index=False)
    docs13, sim13, labels13 = D.build_13("base", ev13, SEALED / "n13", "f7b-sealed-13")
    gen.update({"built_utc": _now(), "build_s": time.time() - t0,
                "n123": {"documents": len(docs123), "faults": int((ev123.kind == "fault").sum()),
                         "quiet": int((ev123.kind == "quiet").sum()),
                         "not_cleared": int((~sim123.cleared[sim123.kind == "fault"]).sum()),
                         "class_mismatches": int(sim123.class_mismatches.sum()),
                         "type_mix": {str(k): int(v) for k, v in ev123[ev123.kind == "fault"].ftype.value_counts().items()}},
                "n13": {"documents": len(docs13), "faults": int((ev13.kind == "fault").sum()),
                        "not_cleared": int((~sim13[sim13.kind == "fault"].cleared).sum()),
                        "class_mismatches": int(sim13.class_mismatches.sum()),
                        "type_mix": {str(k): int(v) for k, v in ev13[ev13.kind == "fault"].ftype.value_counts().items()}}})
    dump(SEALED / "generated.json", gen)
    dump(OUT / "labels_opened.json", {"opened_utc": _now(), "prereg_commit": cp1, "head": _git("rev-parse", "HEAD"),
                                      "what": "sealed labels of revision.f7b.sealed123 and revision.f7b.sealed13 read "
                                              "for scoring"})
    print("built", json.dumps({k: gen[k] for k in ("n123", "n13")}, default=_default), flush=True)
    # ---- score 123 (primary)
    geo, mm, f6 = models_123(net, topo)
    eps_f6 = F6_KAPPA * min(f6.values())
    f123 = [int(x) for x in ev123.event_id[ev123.kind == "fault"]]
    q123 = [int(x) for x in ev123.event_id[ev123.kind == "quiet"]]
    scores = {}
    with topo.bind():
        labels123 = V.load_labels(lab123)
        frozen123 = R.score_frozen(topo, docs123, labels123, sim123, relay, f123, q123, f"{BOOT}.frozen_engine")
        events, _ = D.engine_events(docs123, R.engine_relay(relay))
        tab123 = D.fault_table(events, labels123, f123)
        F7S = _import_f7_script()
        cfg, _ = F7S.f1_config(net, topo, relay)
        f1_final = R.score_f1(topo, docs123, labels123, f123, q123, relay, cfg)
    tab123.to_parquet(SEALED / "n123" / "faults.parquet")
    zc123 = zone_compare(tab123, geo, mm, eps_f6, BOOT)
    scores["n123"] = {"frozen_engine": frozen123, "zone_compare": zc123,
                      "f1_final_rule_set_descriptive": {k: v for k, v in f1_final.items() if k != "per_fault"}}
    crit = {"primary": {"n123_C1_C5_f7b": criteria_with_zone(frozen123, zc123, "f7b")},
            "comparisons": {"n123_C1_C5_frozen_engine": criteria_with_zone(frozen123, zc123, "frozen"),
                            "n123_C1_C5_f6_eps": criteria_with_zone(frozen123, zc123, "f6_eps")}}
    # ---- score 13 (no regression)
    geo13, mm13, f613 = models_13("base")
    f13 = [int(x) for x in ev13.event_id[ev13.kind == "fault"]]
    q13 = [int(x) for x in ev13.event_id[ev13.kind == "quiet"]]
    rel13 = P.variant_relay(P.VARIANTS["base"])
    frozen13 = R.score_frozen(None, docs13, labels13, sim13, rel13, f13, q13, f"{BOOT}.n13.frozen_engine")
    events13, _ = D.engine_events(docs13, P.engine_relay(rel13))
    tab13 = D.fault_table(events13, labels13, f13)
    tab13.to_parquet(SEALED / "n13" / "faults.parquet")
    zc13 = zone_compare(tab13, geo13, mm13, F6_KAPPA * min(f613.values()), f"{BOOT}.n13")
    scores["n13"] = {"frozen_engine": frozen13, "zone_compare": zc13}
    k_f7, k_fz = zc13["rules"]["f7b"]["accuracy"]["k"], zc13["rules"]["frozen"]["accuracy"]["k"]
    crit["primary"]["N1_no_regression_13node"] = {"f7b_correct": k_f7, "frozen_correct": k_fz,
                                                  "n": zc13["n"], "pass": bool(k_f7 >= k_fz)}
    crit["comparisons"]["n13_C1_C5_f7b_descriptive"] = criteria_with_zone(frozen13, zc13, "f7b")
    crit["comparisons"]["n13_C1_C5_frozen_descriptive"] = criteria_with_zone(frozen13, zc13, "frozen")
    p = crit["primary"]
    failing = [k for k in p["n123_C1_C5_f7b"]["failing"]] + ([] if p["N1_no_regression_13node"]["pass"] else
                                                              ["N1_no_regression_13node"])
    crit["verdict"] = "PASS" if not failing else "FAIL"
    crit["failing"] = failing
    dump(OUT / "criteria.json", crit)
    dump(OUT / "scores.json", {"prereg_commit": cp1, "relay_123": relay.__dict__, "scores": scores})
    dump(OUT / "scored_once.json", {"scored_utc": _now(), "prereg_commit": cp1, "head": _git("rev-parse", "HEAD"),
                                    "previous_attempt": None, "correction": None, "run_s": time.time() - t0})
    print(json.dumps({"verdict": crit["verdict"], "failing": failing,
                      "n123": {r: v["accuracy"]["k"] for r, v in zc123["rules"].items()},
                      "n123_baseline": zc123["baseline"]["k"],
                      "n123_f7b_p": zc123["rules"]["f7b"]["vs_baseline"]["mcnemar_one_sided_p_engine_better"],
                      "n13": {r: v["accuracy"]["k"] for r, v in zc13["rules"].items()}}, indent=1), flush=True)
    # ---- G11 and descriptive extras (after the primary scoring)
    g11 = {"written_utc": None, "prereg_commit": cp1}

    def short(zc):
        return {"n": zc["n"], "baseline": zc["baseline"]["k"],
                **{r: {"k": v["accuracy"]["k"], "p_vs_baseline": v["vs_baseline"]["mcnemar_one_sided_p_engine_better"],
                       "b": v["vs_baseline"]["mcnemar"]["b"], "c": v["vs_baseline"]["mcnemar"]["c"]}
                   for r, v in zc["rules"].items()}}

    g11["model_line_factor"] = {}
    for f in G11_MODEL_LINE_FACTORS:
        g, m, _ = models_123(net, topo, line_factor=f)
        g11["model_line_factor"][f"{f:g}"] = {**short(zone_compare(tab123, g, m, eps_f6, f"{BOOT}.g11")),
                                              "s_star": m.detail["hi_min"]}
        print("line factor", f, g11["model_line_factor"][f"{f:g}"]["f7b"], flush=True)
    g11["model_line_sigma"] = {}
    for sg in G11_MODEL_LINE_SIGMAS:
        for sd in G11_MODEL_LINE_SEEDS:
            g, m, _ = models_123(net, topo, line_sigma=sg, rng=config.rng(f"revision.f7b.g11.lines.{sg:g}.{sd}"))
            g11["model_line_sigma"][f"{sg:g}_s{sd}"] = {**short(zone_compare(tab123, g, m, eps_f6, f"{BOOT}.g11")),
                                                        "s_star": m.detail["hi_min"]}
        print("line sigma", sg, [g11["model_line_sigma"][f"{sg:g}_s{sd}"]["f7b"]["k"] for sd in G11_MODEL_LINE_SEEDS],
              flush=True)
    dump(OUT / "g11.json", g11)
    g11["noise_123"] = {}
    for lv in G11_NOISE_LEVELS_123:
        b = D.noisy_bursts(SEALED / "n123" / "events.npz", lv, config.rng(f"revision.f7b.g11.noise.123.{lv:g}"))
        docs = R.burst_documents(b, SEALED / f"g11_noise_123_{lv:g}" / "events.npz", topo.meters_file,
                                 f"f7b-g11-123-{lv:g}")
        with topo.bind():
            evs, _ = D.engine_events(docs, R.engine_relay(relay))
            tb = D.fault_table(evs, labels123, f123)
            det = V.detection_metrics(V.events_table(evs, labels123), labels123, f123, q123)
        g11["noise_123"][f"{lv:g}"] = {**short(zone_compare(tb, geo, mm, eps_f6, f"{BOOT}.g11")),
                                       "detected": int(tb.detected.sum()),
                                       "quiet_windows_with_alarm": det["quiet_windows_with_alarm"]["k"]}
        print("noise", lv, g11["noise_123"][f"{lv:g}"]["f7b"], g11["noise_123"][f"{lv:g}"]["frozen"], flush=True)
        dump(OUT / "g11.json", g11)
    g11["noise_13"] = {}
    for lv in G11_NOISE_LEVELS_13:
        b = D.noisy_bursts(SEALED / "n13" / "records.npz", lv, config.rng(f"revision.f7b.g11.noise.13.{lv:g}"))
        docs = P.burst_documents(b, SEALED / f"g11_noise_13_{lv:g}" / "records.npz", f"f7b-g11-13-{lv:g}")
        evs, _ = D.engine_events(docs, P.engine_relay(rel13))
        tb = D.fault_table(evs, labels13, f13)
        g11["noise_13"][f"{lv:g}"] = short(zone_compare(tb, geo13, mm13, F6_KAPPA * min(f613.values()),
                                                        f"{BOOT}.g11.n13"))
    nl = G.build_network_b()
    docs_l, sim_l, lab_l = D.build_123(nl, topo, relay, ev123, prof, SEALED / "n123_load_x1.3",
                                       "f7b-sealed-123-load-x1.3", load_factor=G11_LOAD_FACTOR)
    with topo.bind():
        evs, _ = D.engine_events(docs_l, R.engine_relay(relay))
        tb = D.fault_table(evs, V.load_labels(lab_l), f123)
    g11["load_x1.3"] = short(zone_compare(tb, geo, mm, eps_f6, f"{BOOT}.g11"))
    # round-1 sealed draw re-scored (seen data; descriptive only; skipped in the dry run)
    if a.dryrun:
        g11["written_utc"] = _now()
        dump(OUT / "g11.json", g11)
        print("dryrun done", time.time() - t0)
        return 0
    b = D.noisy_bursts(F7 / "sealed" / "base" / "events.npz", 0.0, None)
    docs_r1 = R.burst_documents(b, SEALED / "round1_rescored" / "events.npz", topo.meters_file, "f7b-round1-rescore")
    r1ev = pd.read_csv(F7 / "sealed" / "events.csv")
    f_r1 = [int(x) for x in r1ev.event_id[r1ev.kind == "fault"]]
    with topo.bind():
        evs, _ = D.engine_events(docs_r1, R.engine_relay(relay))
        tb = D.fault_table(evs, V.load_labels(F7 / "sealed" / "base" / "labels.parquet"), f_r1)
    g11["round1_sealed_rescored_descriptive"] = short(zone_compare(tb, geo, mm, eps_f6, f"{BOOT}.round1"))
    g11["written_utc"] = _now()
    g11["run_s"] = time.time() - t0
    dump(OUT / "g11.json", g11)
    print(json.dumps({k: g11[k] for k in ("noise_13", "load_x1.3", "round1_sealed_rescored_descriptive")},
                     indent=1, default=_default))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dev-build")
    d.add_argument("--part", nargs="*", choices=["123", "13"])
    sub.add_parser("dev-curves")
    sub.add_parser("dev-noise")
    sub.add_parser("prereg")
    ss = sub.add_parser("seal-and-score")
    ss.add_argument("--dryrun", default=None, help="folder outside the repository: integrity run on throw-away streams")
    a = ap.parse_args()
    return {"dev-build": cmd_dev_build, "dev-curves": cmd_dev_curves, "dev-noise": cmd_dev_noise,
            "prereg": cmd_prereg, "seal-and-score": cmd_seal_and_score}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
