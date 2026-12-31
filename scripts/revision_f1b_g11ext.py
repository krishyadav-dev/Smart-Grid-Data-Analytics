"""F1b G11 extension (POST-HOC, descriptive, NOT pre-registered; written after the F1b sealed set was scored).

The pre-registered G11 grids (scripts/revision_f1b.py seal-build, part "stress" and "sweeps") did not reach a breaking
point for two assumptions of the F1b rule set:

* R5s / R5c (inrush decay): no inrush alarm up to tau = 1.0 s at severity >= 0.5 (the end of the NPAG sec. 16.3
  range), and the grid starts at tau = 0.1 s, above R5c's tau_min = 0.05 s;
* R9 (capacitive rise: "every fault depresses some phase voltage by more than 0.5 pp"): the capacitor grid cannot
  break R9 (it does not depend on L), and no sealed fault was lost, so the voltage-drop assumption was never pushed.

This script sweeps both further, on NEW streams that no earlier step used:

    revision.f1b.g11ext.inrush            inrush tau 0.02-0.07 s and 1.5-5.0 s x severity 0.25-1.5, 3 windows per cell
    revision.f1b.g11ext.rf                SLG faults through a fixed Rf of 50-3200 ohm, 10 per Rf, base network
    revision.f1b.g11ext.rf_noise.<level>  E5 noise (0.5, 2, 5 %) on those records

and scores the frozen engine, engine + R1-R3, the round-1 rule set (f1), the F1b rule set (f1b, as pre-registered)
and, for attribution only, F1b with one rule switched off (R9 off; R5s off; R5c off).  Nothing here changes a
pre-registered verdict or the frozen F1b design.

    python scripts/revision_f1b_g11ext.py build [--trial]
    python scripts/revision_f1b_g11ext.py score [--trial] [--workers 4]

``--trial`` runs a tiny version on the throw-away streams 'revision.f1b.g11ext.trial.*' into a temporary folder
(code-path check only; those stream names are then retired and never reused).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import warnings
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f1 as R  # noqa: E402  (round-1 driver, never edited)
import revision_f1b as B1  # noqa: E402  (F1b driver, frozen at revision-f1b-cp1, never edited)

OUT = ROOT / "results" / "revision" / "f1b" / "g11ext"
STREAMS = {"inrush": "revision.f1b.g11ext.inrush", "rf": "revision.f1b.g11ext.rf",
           "rf_noise": "revision.f1b.g11ext.rf_noise.{level}"}
INRUSH_TAU_S = (0.02, 0.03, 0.05, 0.07, 1.5, 2.0, 3.0, 5.0)    # below R5c tau_min 0.05 s and above R5s tau 1.0 s
INRUSH_SEVERITY = (0.25, 0.5, 1.0, 1.5)                        # as the pre-registered grid
RF_OHM = (50.0, 100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0)   # [our choice] beyond the model's {0, 5, 20, 50}
RF_PER = 10
RF_NOISE = (0.5, 2.0, 5.0)
INRUSH_FIRST_ID, RF_FIRST_ID = 61001, 62001


def _streams(trial: bool) -> dict:
    return {k: v.replace("revision.f1b.g11ext.", "revision.f1b.g11ext.trial.") for k, v in STREAMS.items()} \
        if trial else STREAMS


def _out(trial: bool) -> Path:
    if trial:
        import tempfile
        return Path(tempfile.gettempdir()) / "f1b_g11ext_trial"
    return OUT


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)),
                    encoding="utf-8")


def draw_rf_events(net, rng, first_id: int, rf_grid, per: int) -> pd.DataFrame:
    from src.data_source import config
    from src.data_source import faults as F
    steps = pd.date_range(f"{config.SIMULATION_YEAR}-01-01", f"{config.SIMULATION_YEAR}-12-31 23:45",
                          freq=config.SIMULATION_FREQ)
    buses = F.fault_buses(net)
    rows, eid = [], first_id
    for rf in rf_grid:
        for _ in range(per):
            rows.append({"event_id": eid, "kind": "fault", "step": steps[int(rng.integers(len(steps)))],
                         "offset_s": float(np.round(rng.uniform(0, 900), 2)), "bus": str(rng.choice(buses)),
                         "ftype": "SLG", "phases": str(rng.choice(list("abc"))), "rf_model": "fixed", "rf_ohm": float(rf)})
            eid += 1
    return pd.DataFrame(rows)


def cmd_build(args) -> int:
    from src.analytics import meters as M
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source import meter_server as ms
    from src.data_source.feeder_model import build_network
    from src.offline_pipeline import run_stream
    from src.revision import e6_perturb as P
    from src.revision import f1_sets as FS
    st, out = _streams(args.trial), _out(args.trial)
    marker = out / "generated.json"
    if marker.exists() and not args.trial:
        raise SystemExit("g11ext sets already generated")
    out.mkdir(parents=True, exist_ok=True)
    write_json(marker, {"started_utc": pd.Timestamp.now(tz="UTC").isoformat(), "head": R._git("rev-parse", "HEAD"),
                        "streams": st, "post_hoc": True})
    t0 = time.perf_counter()
    info = {"streams": st}
    net = build_network("B")
    # inrush tau extension: the round-1 stress generator with its module grids replaced at run time
    # (f1_sets.py itself is not edited)
    FS.STRESS_TAU_S = INRUSH_TAU_S if not args.trial else (0.03, 2.0)
    FS.STRESS_SEVERITY = INRUSH_SEVERITY if not args.trial else (0.5,)
    FS.STRESS_CAP_L, FS.STRESS_SOF_TAU_S = (), ()
    sw, _ = FS.draw_stress(net, R.busy_windows(), config.rng(st["inrush"]), INRUSH_FIRST_ID)
    cache = F.steps_from_cache(net, pd.to_datetime(sw.step), cache=R.YEAR_V2)
    b1 = FS.build_switch_stress(sw, net, cache)
    d = out / "inrush"
    d.mkdir(parents=True, exist_ok=True)
    ms.save_event_file(d / "records.npz", b1)
    _, docs = run_stream(None, ms.load_event_file(d / "records.npz"), M.physical_meters(), run_name=st["inrush"])
    R.write_docs(d / "bursts.jsonl.gz", docs)
    sw.to_parquet(d / "windows.parquet")
    info["inrush"] = {"windows": int(len(sw)), "documents": len(docs), "tau_s": list(FS.STRESS_TAU_S),
                      "severity": list(FS.STRESS_SEVERITY), "repeats": FS.STRESS_REPEATS}
    print("inrush", info["inrush"], flush=True)
    # SLG through a high fixed Rf (R9 / R4a / R7 voltage-drop and current-rise assumptions)
    ev = draw_rf_events(net, config.rng(st["rf"]), RF_FIRST_ID, RF_OHM if not args.trial else (100.0, 3200.0),
                        RF_PER if not args.trial else 2)
    bursts, sim = FS.simulate_events(P.VARIANTS["base"], ev, R.YEAR_V2)
    d = out / "rf"
    docs = P.burst_documents(bursts, d / "records.npz", st["rf"])
    R.write_docs(d / "bursts.jsonl.gz", docs)
    sim.to_parquet(d / "sim.parquet")
    info["rf"] = {"events": int(len(sim)), "documents": len(docs), "not_cleared": int((~sim.cleared).sum()),
                  "not_cleared_per_rf": {f"{r:g}": int((~g.cleared).sum()) for r, g in sim.groupby("rf_ohm")},
                  "class_mismatches": int(sim.class_mismatches.sum())}
    items = R.load_items(d / "records.npz", set(sim.event_id.astype(int)))
    info["rf_noise"] = {}
    for lv in (RF_NOISE if not args.trial else (5.0,)):
        s = st["rf_noise"].format(level=f"{lv:g}")
        nd, rej = R.records_to_docs(R.perturb_items(items, "noise", lv, config.rng(s)), f"{s}")
        R.write_docs(d / f"noise_{lv:g}.jsonl.gz", nd)
        info["rf_noise"][f"{lv:g}"] = {"documents": len(nd), "rejected": rej, "stream": s}
    print("rf", info["rf"], info["rf_noise"], flush=True)
    info["run_s"] = round(time.perf_counter() - t0, 1)
    write_json(out / "build_info.json", info)
    return 0


def _cfgs():
    f1b = B1.f1b_cfg_for("base")
    return {"f1b_R9_off": replace(f1b, cap_dv_pp=None), "f1b_R5s_off": replace(f1b, r5_slow=None),
            "f1b_R5c_off": replace(f1b, r5_abrupt=None)}


def _task(task):
    import warnings as _w
    _w.simplefilter("ignore")
    logging.basicConfig(level=logging.WARNING)
    from src.revision import f1_sets as FS
    from src.revision import f1b_score as SB
    kind, name, out = task
    out = Path(out)
    params, relay, _ = R.engine_inputs()
    cf1, cf1b = R.final_cfg_for("base"), B1.f1b_cfg_for("base")
    if kind == "inrush":
        sw = pd.read_parquet(out / "inrush" / "windows.parquet")
        lab = FS.stress_labels(sw)
        docs = R.read_docs(out / "inrush" / "bursts.jsonl.gz")
        res = SB.score_windows(docs, lab, params, relay, cf1, cf1b, group_cols=("stype", "sub"))
        for k, c in _cfgs().items():
            res[k] = SB.score_windows(docs, lab, params, relay, cf1, c, group_cols=("stype", "sub"),
                                      which=("f1b",))["f1b"]
        return kind, name, res
    sim = pd.read_parquet(out / "rf" / "sim.parquet")
    lab = FS.fault_labels(sim)
    ft = sorted(int(i) for i in lab.index)
    path = out / "rf" / ("bursts.jsonl.gz" if name == "clean" else f"{name}.jsonl.gz")
    docs = R.read_docs(path)
    res = SB.score_fault_set(docs, lab, ft, [], params, relay, cf1, cf1b)
    for k, c in _cfgs().items():
        r = SB.score_fault_set(docs, lab, ft, [], params, relay, cf1, c, which=("frozen", "f1b"))
        res[k] = r["f1b"]
    return kind, name, res


def _rf_summary(sim: pd.DataFrame, res: dict) -> dict:
    rf_of = dict(zip(sim.event_id.astype(int), sim.rf_ohm.astype(float)))
    out = {}
    for rs, r in res.items():
        if not isinstance(r, dict) or "detected_ids" not in r:
            continue
        det = set(r["detected_ids"])
        late, unt = set(r["late_detections"]["ids"]), set(r["untyped_detections"]["ids"])
        fz = set(res["frozen"]["detected_ids"])
        out[rs] = {f"{rf:g}": {"detected": sum(1 for i in ids if i in det), "n": len(ids),
                               "lost_vs_frozen": sorted(i for i in ids if i in fz and i not in det),
                               "late": sum(1 for i in ids if i in late), "untyped": sum(1 for i in ids if i in unt)}
                   for rf, ids in pd.Series(list(rf_of.keys()), index=list(rf_of.values())).groupby(level=0).agg(list).items()}
    return out


def cmd_score(args) -> int:
    from concurrent.futures import ProcessPoolExecutor
    out = _out(args.trial)
    if not (out / "generated.json").exists():
        raise SystemExit("not built")
    marker = out / "scored_once.json"
    if marker.exists() and not args.trial:
        raise SystemExit("already scored once")
    write_json(marker, {"scored_utc": pd.Timestamp.now(tz="UTC").isoformat(), "head": R._git("rev-parse", "HEAD"),
                        "post_hoc": True})
    info = json.loads((out / "build_info.json").read_text(encoding="utf-8"))
    tasks = [("inrush", "inrush", str(out)), ("rf", "clean", str(out))] + \
            [("rf", f"noise_{lv}", str(out)) for lv in info["rf_noise"]]
    res = {}
    with ProcessPoolExecutor(max_workers=int(args.workers)) as ex:
        for kind, name, r in ex.map(_task, tasks, chunksize=1):
            res.setdefault(kind, {})[name] = r
            print("scored", kind, name, flush=True)
    write_json(out / "scores.json", {"post_hoc": True, "head": R._git("rev-parse", "HEAD"), "scores": res})
    # summaries
    sw = pd.read_parquet(out / "inrush" / "windows.parquet")
    inr = {}
    for rs, r in res["inrush"]["inrush"].items():
        per = r["per_sub"]
        inr[rs] = {sub: f"{w['k']}/{w['n']}" for sub, w in sorted(per.items())}
        brk = {}
        for sev in sorted(sw.severity.unique()):
            taus = sorted(sw[sw.severity == sev].tau_s.unique())
            al = {t: per[f"tau{t:g}_s{sev:g}"]["k"] for t in taus}
            brk[f"severity_{sev:g}"] = {"alarms_by_tau": {f"{t:g}": k for t, k in al.items()},
                                        "low_tau_alarms": {f"{t:g}": k for t, k in al.items() if t < 0.1},
                                        "smallest_high_tau_with_alarm": min([t for t, k in al.items() if t > 1.0 and k > 0],
                                                                            default=None)}
        inr[rs] = {"per_sub": inr[rs], "by_severity": brk}
    sim = pd.read_parquet(out / "rf" / "sim.parquet")
    rf = {name: _rf_summary(sim, r) for name, r in res["rf"].items()}
    write_json(out / "summary.json", {"post_hoc": True, "note": "descriptive G11 extension; no verdict depends on it",
                                      "inrush": inr, "rf": rf,
                                      "rf_not_cleared_per_rf": info["rf"]["not_cleared_per_rf"]})
    print(json.dumps({k: v["by_severity"] for k, v in inr.items() if k in ("f1", "f1b")}, indent=0)[:3000])
    print(json.dumps({n: {k: v for k, v in r.items() if k in ("frozen", "f1b", "f1b_R9_off")} for n, r in rf.items()},
                     indent=0)[:6000])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--trial", action="store_true")
    s = sub.add_parser("score")
    s.add_argument("--trial", action="store_true")
    s.add_argument("--workers", default=4)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    warnings.simplefilter("ignore")
    return {"build": cmd_build, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
