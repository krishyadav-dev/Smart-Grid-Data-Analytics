"""F1 + F6 (paper revision fix package f1): fault rules R4-R7, switch-onto-fault set, zone / type robustness.

Plan: results/final/revision/revision_fix_plan.md sections F1 and F6 (ground rules G7-G11).  Rules:
src/revision/f1_rules.py; event sets: src/revision/f1_sets.py; scoring: src/revision/f1_score.py.

    python scripts/revision_f1.py dev-build [--part sotf|variants|noise|switching_noise]   # development data (heavy)
    python scripts/revision_f1.py dev-curves                 # trade-off curves on development data only
    python scripts/revision_f1.py prereg                     # write the pre-registration (commit + tag cp1 next)
    python scripts/revision_f1.py seal-build                 # fresh sealed sets, new streams (heavy; after cp1)
    python scripts/revision_f1.py score                      # score once, jointly (heavy; after seal-build)

Development data (G7): the E1 switching tune half, faults_tune + quiet_tune of config/fault_split.yaml, the
tune half re-simulated on the E6a variants, noise draws on the tune half, a development switch-onto-fault set
(stream revision.f1.dev.sotf).  Nothing here reads a test half of E1, E3, E4, E5 or E6a.
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import math
import subprocess
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

OUT = ROOT / "results" / "revision" / "f1"
DEV = OUT / "dev"
SEALED = OUT / "sealed"
PREREG = OUT / "preregistration.json"
YEAR_V2 = ROOT / "results" / "year_2024_v2"
FAULT_EVENTS_V2 = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
FAULT_RECORDS_V2 = ROOT / "results" / "faults_2024_v2" / "event_records.npz"
FAULT_DOCS_V2 = ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz"
PARAMS_V2 = ROOT / "config" / "layer3_params_v2.yaml"
RELAY_YAML = ROOT / "config" / "relay.yaml"
SPLIT_YAML = ROOT / "config" / "fault_split.yaml"
LV_DEVICES = ROOT / "config" / "lv_devices_v2.csv"
E1_EVENTS = ROOT / "results" / "revision" / "e1" / "switching_events.csv"
E1_RECORDS = ROOT / "results" / "revision" / "e1" / "switching_records.npz"
E1_DOCS = ROOT / "results" / "revision" / "e1" / "switching_bursts.jsonl.gz"

DEV_SOTF_STREAM = "revision.f1.dev.sotf"
DEV_SOTF_FIRST_ID = 8001
DEV_SOTF_PER_TYPE = 20
DEV_VARIANTS = ("lines_x0.5", "lines_x2", "load_x1.3", "load_x0.5")
DEV_NOISE_LEVELS = (0.1, 0.5, 1.0, 2.0, 5.0)
DEV_NOISE_SEEDS = (0, 1, 2)
DEV_SWITCH_NOISE_LEVELS = (0.5, 2.0)
DEV_SWITCH_NOISE_SEEDS = (0, 1)

for _p in (YEAR_V2, FAULT_EVENTS_V2, FAULT_RECORDS_V2, PARAMS_V2):
    assert "_v2" in _p.as_posix(), f"not a v2 input: {_p}"            # v2 only


def _json(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (set, tuple)):
        return list(o)
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return str(o)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=_json), encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def write_docs(path: Path, docs: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(d, separators=(",", ":")) + "\n")


def read_docs(path: Path) -> list[dict]:
    from src.analytics import evaluate as V
    return V.read_docs(path)


def engine_inputs():
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    params, relay = E.load_params(PARAMS_V2), E.load_relay(RELAY_YAML)
    assert params.rho_star == 2.0 and params.delta_pp == 1.75, params
    return params, relay, V.load_split(SPLIT_YAML)


def frozen_relay_settings():
    from src.revision import e6_perturb as P
    return P.frozen_relay()


def records_to_docs(items: list[dict], run_name: str) -> tuple[list[dict], int]:
    """The E5 path: each record through Layer 1 / 2 (register encoding, poller, listener)."""
    import revision_e5_faults as E5F
    from src.analytics import meters as M
    docs, rej, _ = E5F.build_docs(items, M.physical_meters(), run_name)
    return docs, rej


def load_items(npz: Path, ids: set) -> list[dict]:
    from src.data_source import meter_server as ms
    out = []
    for trig, recs in sorted(ms.load_event_file(npz).items()):
        for lid, rec in recs:
            if int(rec.event_id) in ids:
                out.append({"trigger": trig, "load_id": lid, "rec": rec})
    return out


def perturb_items(items, kind: str, level, rng):
    """New streams only: noise (E5 model) or k missing DT records per event (E5 model)."""
    import revision_e5_common as C
    from src.analytics import meters as M
    if kind == "noise":
        return C.add_noise(items, float(level), rng)
    if kind == "missing_dt":
        return C.drop_dt(items, int(level), [m.load_id for m in M.dt_meters()], rng)
    raise ValueError(kind)


# --------------------------------------------------------------------------------------------------
# dev-build
# --------------------------------------------------------------------------------------------------

def busy_windows() -> list[tuple[int, int]]:
    from src.analytics import evaluate as V
    from src.revision import switching as S
    lab = V.load_labels(FAULT_EVENTS_V2)
    busy = [(int(a), int(b)) for a, b in zip(lab.win_start_ms, lab.win_end_ms)]
    sw = S.labels_frame(pd.read_csv(E1_EVENTS, parse_dates=["step"]))
    busy += [(int(a), int(b)) for a, b in zip(sw.win_start_ms, sw.win_end_ms)]
    return busy


def build_sotf_set(stream: str, n_per_type: int, first_id: int, folder: Path) -> dict:
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source import meter_server as ms
    from src.data_source.feeder_model import build_network
    from src.revision import f1_sets as FS
    net = build_network("B")
    ev = FS.draw_sotf(net, busy_windows(), n_per_type, config.rng(stream), first_id)
    cache = F.steps_from_cache(net, pd.to_datetime(ev.step), cache=YEAR_V2)
    bursts, table = FS.build_sotf(ev, net, cache, frozen_relay_settings())
    folder.mkdir(parents=True, exist_ok=True)
    ms.save_event_file(folder / "records.npz", bursts)
    from src.analytics import meters as M
    from src.offline_pipeline import run_stream
    _, docs = run_stream(None, ms.load_event_file(folder / "records.npz"), M.physical_meters(),
                         run_name=f"f1-{stream}")
    write_docs(folder / "bursts.jsonl.gz", docs)
    table.to_parquet(folder / "windows.parquet")
    table.drop(columns=["step"]).assign(step=table.step.astype(str)).to_csv(folder / "windows.csv", index=False)
    info = {"stream": stream, "windows": int(len(table)), "records": len(bursts), "documents": len(docs),
            "per_stype": table.stype.value_counts().to_dict(), "not_cleared": int((~table.cleared).sum())}
    write_json(folder / "build_info.json", info)
    return info


def dev_variants() -> dict:
    from src.revision import e6_perturb as P
    split = P.load_split()
    ids = split["faults_tune"] + split["quiet_tune"]
    info = {}
    for vid in DEV_VARIANTS:
        t0 = time.perf_counter()
        v = P.VARIANTS[vid]
        bursts, sim = P.simulate(v, ids)
        folder = DEV / "variants" / vid
        docs = P.burst_documents(bursts, folder / "records.npz", f"f1-dev-{vid}")
        write_docs(folder / "bursts.jsonl.gz", docs)
        sim.to_parquet(folder / "sim.parquet")
        info[vid] = {"documents": len(docs), "events": int(len(sim)), "run_s": round(time.perf_counter() - t0, 1),
                     "not_cleared": int((~sim[sim.kind == "fault"].cleared).sum())}
        print(vid, info[vid], flush=True)
    write_json(DEV / "variants" / "build_info.json", info)
    return info


def dev_noise() -> dict:
    from src.data_source import config
    _, _, split = engine_inputs()
    ids = set(split["faults_tune"]) | set(split["quiet_tune"])
    items = load_items(FAULT_RECORDS_V2, ids)
    info = {}
    runs = [("noise", lv, s) for lv in DEV_NOISE_LEVELS for s in DEV_NOISE_SEEDS] + \
           [("missing_dt", 1, s) for s in DEV_NOISE_SEEDS]
    for kind, lv, s in runs:
        name = f"{kind}_{lv:g}_s{s}"
        rng = config.rng(f"revision.f1.dev.{kind}.{lv:g}.{s}")
        docs, rej = records_to_docs(perturb_items(items, kind, lv, rng), f"f1-dev-{name}")
        write_docs(DEV / "noise" / f"{name}.jsonl.gz", docs)
        info[name] = {"documents": len(docs), "rejected": rej, "stream": f"revision.f1.dev.{kind}.{lv:g}.{s}"}
        print(name, info[name], flush=True)
    docs, rej = records_to_docs(items, "f1-dev-clean")
    write_docs(DEV / "noise" / "clean.jsonl.gz", docs)
    info["clean"] = {"documents": len(docs), "rejected": rej}
    write_json(DEV / "noise" / "build_info.json", info)
    return info


def dev_switching_noise() -> dict:
    from src.data_source import config
    from src.revision import switching as S
    lab = S.labels_frame(pd.read_csv(E1_EVENTS, parse_dates=["step"]))
    ids = set(lab.index[lab.half == "tune"])
    items = load_items(E1_RECORDS, ids)
    info = {}
    for lv in DEV_SWITCH_NOISE_LEVELS:
        for s in DEV_SWITCH_NOISE_SEEDS:
            name = f"noise_{lv:g}_s{s}"
            rng = config.rng(f"revision.f1.dev.switching_noise.{lv:g}.{s}")
            docs, rej = records_to_docs(perturb_items(items, "noise", lv, rng), f"f1-dev-sw-{name}")
            write_docs(DEV / "switching_noise" / f"{name}.jsonl.gz", docs)
            info[name] = {"documents": len(docs), "rejected": rej}
            print(name, info[name], flush=True)
    write_json(DEV / "switching_noise" / "build_info.json", info)
    return info


def cmd_dev_build(args) -> int:
    parts = args.part or ["sotf", "variants", "noise", "switching_noise"]
    t0 = time.perf_counter()
    if "sotf" in parts:
        print(build_sotf_set(DEV_SOTF_STREAM, DEV_SOTF_PER_TYPE, DEV_SOTF_FIRST_ID, DEV / "sotf"), flush=True)
    if "variants" in parts:
        dev_variants()
    if "noise" in parts:
        dev_noise()
    if "switching_noise" in parts:
        dev_switching_noise()
    print("dev-build done", round(time.perf_counter() - t0, 1), "s")
    return 0


# --------------------------------------------------------------------------------------------------
# dev-curves (development data only)
# --------------------------------------------------------------------------------------------------

DEV_GRID_M = (1, 2, 3, 4, 5, 6, 8)
DEV_GRID_T = (20, 30, 50, 100, 200)
DEV_GRID_Q = (0.5, 0.6, 0.7, 0.8, 0.9, 0.95)
DEV_GRID_KAPPA = (0.25, 0.5, 0.75, 1.0)
DEV_SIGMA_REF = (0.1, 0.5, 1.0, 2.0)
PROVISIONAL = {"T_ms": 50, "q": 0.7}           # R5 setting used while the m curve is drawn
SIGMA_REF_PCT = 0.5                            # F6 reference noise (class 0.5S, IS 14697 Table 11; as E5)


def dI_star_a(relay) -> float:
    """R7: Is is 1.2 x the year's maximum head load current (config/relay.yaml, rule X.1), so a fault that
    brings the phase element to pickup from the maximum load adds at least Is - Is / 1.2 = Is / 6."""
    return relay.is_a / 6.0


_SET_CACHE: dict = {}


def dev_sets() -> dict:
    """{name: (kind, docs path, labels loader key)}; kinds: faults | switching | sotf."""
    sets = {"tune": ("faults", str(FAULT_DOCS_V2), "v2")}
    for f in sorted((DEV / "noise").glob("*.jsonl.gz")):
        sets["noise/" + f.name.replace(".jsonl.gz", "")] = ("faults", str(f), "v2")
    for vid in DEV_VARIANTS:
        sets["variant/" + vid] = ("faults", str(DEV / "variants" / vid / "bursts.jsonl.gz"), "variant:" + vid)
    sets["switching"] = ("switching", str(E1_DOCS), "e1")
    for f in sorted((DEV / "switching_noise").glob("*.jsonl.gz")):
        sets["switching_noise/" + f.name.replace(".jsonl.gz", "")] = ("switching", str(f), "e1")
    sets["sotf"] = ("sotf", str(DEV / "sotf" / "bursts.jsonl.gz"), "sotf_dev")
    return sets


def _load_set(name: str):
    if name in _SET_CACHE:
        return _SET_CACHE[name]
    from src.analytics import evaluate as V
    from src.revision import f1_sets as FS
    from src.revision import switching as S
    kind, path, lab_key = dev_sets()[name]
    _, _, split = engine_inputs()
    if kind == "faults":
        ft, qt = split["faults_tune"], split["quiet_tune"]
        if lab_key == "v2":
            labels = V.load_labels(FAULT_EVENTS_V2)
        else:
            from src.revision import e6_perturb as P
            labels = P.variant_labels(pd.read_parquet(DEV / "variants" / lab_key.split(":")[1] / "sim.parquet"))
        docs = V.select_docs(read_docs(Path(path)), ft + qt)
        out = (kind, docs, labels, ft, qt)
    elif kind == "switching":
        lab = S.labels_frame(pd.read_csv(E1_EVENTS, parse_dates=["step"]))
        lab = lab[lab.half == "tune"]
        docs = V.select_docs(read_docs(Path(path)), list(lab.index))
        out = (kind, docs, lab, None, None)
    else:
        lab = FS.sotf_labels(pd.read_parquet(DEV / "sotf" / "windows.parquet"))
        out = (kind, read_docs(Path(path)), lab, None, None)
    while len(_SET_CACHE) >= 2:                       # memory: keep at most two sets per worker
        _SET_CACHE.pop(next(iter(_SET_CACHE)))
    _SET_CACHE[name] = out
    return out


def _cfg(d: dict):
    from src.revision import f1_rules as F1
    return F1.RuleConfig(**d)


def _eval_task(task):
    """One (set, config) evaluation in a worker process."""
    import warnings as _w
    _w.simplefilter("ignore")
    logging.basicConfig(level=logging.WARNING)
    from src.revision import f1_score as SC
    name, cfg_d, which = task
    params, relay, _ = engine_inputs()
    kind, docs, lab, ft, qt = _load_set(name)
    cfg = _cfg(cfg_d)
    if kind == "faults":
        rs = SC.run_rulesets(docs, params, relay, cfg, which=which)
        out = {k: SC.fault_metrics(ev, lab, ft, qt, with_sets=False) for k, (ev, _) in rs.items()}
        return name, cfg_d, {k: {"detected": v["detected"]["k"], "detected_ids": v["detected_ids"],
                                 "quiet": v["quiet_windows_with_alarm"]["k"], "type": v["type_4class"]["k"],
                                 "zone": v["zone"]["k"], "late": v["late_detections"]["k"],
                                 "untyped": v["untyped_detections"]["k"]} for k, v in out.items()}
    if kind == "switching":
        rs = SC.run_rulesets(docs, params, relay, cfg, which=which)
        from src.analytics import evaluate as V
        res = {}
        for k, (ev, _) in rs.items():
            t = V.events_table(ev, lab)
            hit = set(t.matched.dropna().astype(int))
            res[k] = {"all": len(hit), "per_type": {st: len(hit & set(g.index)) for st, g in lab.groupby("stype")},
                      "per_sub": {f"{st}/{sb}": len(hit & set(g.index)) for (st, sb), g in lab.groupby(["stype", "sub"])}}
        return name, cfg_d, res
    rs = SC.run_rulesets(docs, params, relay, cfg, which=which)
    from src.analytics import evaluate as V
    res = {}
    for k, (ev, _) in rs.items():
        t = V.events_table(ev, lab)
        det = sorted(set(t.matched.dropna().astype(int)))
        first = SC._first(SC._table(ev, lab), list(lab.index))
        l2 = lab.loc[first.index]
        late = int((np.isfinite(l2.t_clear_abs_ms) & (first.onset_ms >= l2.t_clear_abs_ms)).sum())
        res[k] = {"detected": len(det), "detected_ids": det, "late": late,
                  "per_stype": {st: len(set(det) & set(g.index)) for st, g in lab.groupby("stype")}}
    return name, cfg_d, res


def _pool_run(tasks, workers: int):
    from concurrent.futures import ProcessPoolExecutor
    out = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(_eval_task, tasks, chunksize=1):
            out.append(r)
    return out


def _lost(res_final, res_frozen) -> int:
    return len(set(res_frozen["detected_ids"]) - set(res_final["detected_ids"]))


def zone_curves(cfg_d: dict, kappas, sigma_bounds: dict) -> dict:
    """Zone accuracy (and coverage with the ambiguity bound) for each kappa on the tune half, the dev variants
    and the dev noise runs; eps from each network model (F6 procedure)."""
    from src.analytics import evaluate as V
    from src.revision import e6_perturb as P
    from src.revision import f1_rules as F1
    params, relay, split = engine_inputs()
    ft = split["faults_tune"]
    eps_by_net = {}
    for vid in ("base",) + DEV_VARIANTS:
        net = P.build_variant_network(P.VARIANTS[vid])
        eps_by_net[vid] = F1.zone_separations(net)
    out = {"separations": eps_by_net, "sets": {}}
    names = ["tune"] + [f"variant/{v}" for v in DEV_VARIANTS] + [n for n in dev_sets() if n.startswith("noise/")]
    for name in names:
        kind, docs, lab, ftt, qt = _load_set(name)
        net_id = name.split("/")[1] if name.startswith("variant/") else "base"
        s_min = min(eps_by_net[net_id].values())
        fr = F1.run_batch(docs, params, relay, _cfg(cfg_d))
        t = V.events_table(fr.faults, lab)
        t["k"] = np.arange(len(t))
        first = t[t.matched.isin(set(ft))].sort_values("onset_ms").groupby("matched").head(1).set_index("matched")
        evs = [fr.faults[int(k)] for k in first.k]
        truth = lab.loc[first.index].zone.tolist()
        row = {"n": len(evs), "s_min": s_min,
               "frozen_delta": int(sum(E_locate_zone(e, params) == z for e, z in zip(evs, truth)))}
        for kap in kappas:
            eps = kap * s_min
            ok = 0
            cov = {}
            for e, z in zip(evs, truth):
                dts = [a for a in e.members if a.role == "dt"]
                c = _cfg({**cfg_d, "eps": eps, "b_zone_pp": 0.0})
                ok += F1.zone_answer(dts, c, params, [])["zone"] == z
            row[f"kappa_{kap:g}"] = int(ok)
            for sig, b in sigma_bounds.items():
                c = _cfg({**cfg_d, "eps": eps, "b_zone_pp": b["b_zone_pp"]})
                single = setacc = singleok = 0
                for e, z in zip(evs, truth):
                    dts = [a for a in e.members if a.role == "dt"]
                    present = {a.meter_id for a in dts}
                    from src.analytics import meters as M
                    missing = [mm.meter_id for mm in M.dt_meters() if mm.meter_id not in present] \
                        if e.clearing_ms is not None else []
                    za = F1.zone_answer(dts, c, params, missing)
                    single += len(za["zones"]) == 1
                    singleok += (len(za["zones"]) == 1) and za["zone"] == z
                    setacc += z in za["zones"]
                cov[f"sigma_{sig:g}"] = {"coverage": single, "accuracy_on_covered": singleok, "set_accuracy": setacc}
            row[f"kappa_{kap:g}_ambiguity"] = cov
        out["sets"][name] = row
        print("zone", name, {k: v for k, v in row.items() if not k.endswith("ambiguity")}, flush=True)
    return out


def E_locate_zone(ev, params):
    from src.analytics import fault_engine as E
    return E.locate([a for a in ev.members if a.role == "dt"], params.delta_pp)["zone"]


def noise_bounds(cfg_d: dict) -> dict:
    """F6 ambiguity bounds per reference noise level, from the dev noise draws on the tune half: b_zone =
    2 x the 99th percentile of |persistent DT dip (noisy) - (clean)| over tune-fault DT bursts and seeds;
    b_type = 99th percentile of |LL/LLG balance (noisy) - (clean)| over tune LL / LLG faults' head bursts."""
    from src.analytics import evaluate as V
    from src.revision import f1_rules as F1
    params, relay, split = engine_inputs()
    ft = set(split["faults_tune"])
    lab = V.load_labels(FAULT_EVENTS_V2)

    def facts(path):
        docs = [d for d in read_docs(path) if int(d["event_id"]) in ft]
        xs = F1.analyse_all(docs, params, _cfg(cfg_d))
        dip, bal = {}, {}
        for d, x in zip(docs, xs):
            e = int(d["event_id"])
            if x.b.role == "dt":
                dip[(e, x.b.meter_id)] = x.a.dip_pp
            elif lab.ftype[e] in ("LL", "LLG"):
                ph = [p for p in "abc" if p in lab.phases[e]]
                i = [x.a.i_fault_max["abc".index(p)] for p in ph]
                bal[e] = abs(i[0] - i[1]) / max(i)
        return dip, bal

    d0, b0 = facts(DEV / "noise" / "clean.jsonl.gz")
    out = {}
    for lv in DEV_NOISE_LEVELS:
        dd, bb = [], []
        for s in DEV_NOISE_SEEDS:
            d1, b1 = facts(DEV / "noise" / f"noise_{lv:g}_s{s}.jsonl.gz")
            dd += [abs(d1[k] - d0[k]) for k in d0 if k in d1]
            bb += [abs(b1[k] - b0[k]) for k in b0 if k in b1]
        out[lv] = {"b_zone_pp": 2.0 * float(np.percentile(dd, 99)), "b_type": float(np.percentile(bb, 99)),
                   "n_dt_bursts": len(dd), "n_two_phase": len(bb)}
        print("bounds", lv, out[lv], flush=True)
    return out


def cmd_dev_curves(args) -> int:
    t0 = time.perf_counter()
    params, relay, _ = engine_inputs()
    dI = dI_star_a(relay)
    sets = dev_sets()
    fault_sets = [n for n, v in sets.items() if v[0] == "faults"]
    noise_le2 = [n for n in fault_sets if n.startswith("noise/noise_") and float(n.split("_")[1]) <= 2.0] + \
                [n for n in fault_sets if n.startswith("noise/missing")]
    base = {"dI_star_a": dI, "r2x": True, "r5": True, "r6": True, "eps": None, "b_zone_pp": 0.0, "b_type": 0.0}
    workers = int(args.workers)
    # reference (frozen engine and R1-R3) once per set
    ref = {n: r for n, _, r in _pool_run([(n, {**base, "m": 1, **PROVISIONAL}, ("frozen", "r1r3")) for n in sets],
                                         workers)}
    # --- curve A: persistence m (R5 at the provisional setting)
    tasks = [(n, {**base, "m": m, **PROVISIONAL}, ("final",)) for n in sets for m in DEV_GRID_M]
    a_res = _pool_run(tasks, workers)
    curve_m = {}
    for n, c, r in a_res:
        curve_m.setdefault(c["m"], {})[n] = r["final"]
    rows_m = []
    for m in DEV_GRID_M:
        d = curve_m[m]
        rows_m.append({
            "m": m,
            "quiet_alarms_by_noise": {n: d[n]["quiet"] for n in fault_sets if n.startswith("noise/")},
            "faults_lost_vs_frozen": {n: _lost(d[n], ref[n]["frozen"]) for n in fault_sets},
            "sotf_lost_vs_frozen": _lost(d["sotf"], ref["sotf"]["frozen"]),
            "switching_alarms_per_type": d["switching"]["per_type"],
            "switching_noise_alarms": {n: d[n]["all"] for n in sets if n.startswith("switching_noise/")},
        })
    ok_m = [r["m"] for r in rows_m if all(v == 0 for k, v in r["quiet_alarms_by_noise"].items() if k in noise_le2)
            and all(v == 0 for k, v in r["faults_lost_vs_frozen"].items() if k == "tune" or k in noise_le2)
            and r["sotf_lost_vs_frozen"] == 0 and r["switching_alarms_per_type"].get("S3_capacitor", 0) == 0]
    m_star = min(ok_m) if ok_m else None
    print("m curve done; m* =", m_star, flush=True)
    if m_star is None:
        write_json(DEV / "curves.json", {"stop": "no m satisfies the selection rule", "curve_m": rows_m, "reference": ref})
        return 1
    # --- curve B: R5 (T, q) at m*
    b_sets = ["tune", "sotf", "switching"] + [n for n in sets if n.startswith("switching_noise/noise_0.5")] + \
             [n for n in noise_le2 if n.startswith("noise/noise_2")] + [f"variant/{v}" for v in DEV_VARIANTS]
    tasks = [(n, {**base, "m": m_star, "T_ms": T, "q": q}, ("final",)) for n in b_sets for T in DEV_GRID_T
             for q in DEV_GRID_Q]
    b_res = _pool_run(tasks, workers)
    grid = {}
    for n, c, r in b_res:
        grid.setdefault((c["T_ms"], c["q"]), {})[n] = r["final"]
    rows_b = []
    for (T, q), d in sorted(grid.items()):
        fl = {n: _lost(d[n], ref[n]["frozen"]) for n in b_sets if sets[n][0] == "faults"}
        sw_s1s3 = sum(d[n]["per_type"].get("S1_inrush", 0) + d[n]["per_type"].get("S3_capacitor", 0)
                      for n in b_sets if sets[n][0] == "switching")
        rows_b.append({"T_ms": T, "q": q, "tau_break_s": (T / 1000.0) / math.log(1.0 / q),
                       "faults_lost_vs_frozen": fl, "sotf_lost_vs_frozen": _lost(d["sotf"], ref["sotf"]["frozen"]),
                       "sotf_late": d["sotf"]["late"],
                       "quiet_alarms": {n: d[n]["quiet"] for n in b_sets if sets[n][0] == "faults"},
                       "switching_s1_s3_alarms_clean_plus_0p5pct": sw_s1s3,
                       "switching_alarms_clean_per_type": d["switching"]["per_type"]})
    feas = [r for r in rows_b if all(v == 0 for v in r["faults_lost_vs_frozen"].values())
            and r["sotf_lost_vs_frozen"] == 0 and all(v == 0 for v in r["quiet_alarms"].values())]
    best = sorted(feas, key=lambda r: (r["switching_s1_s3_alarms_clean_plus_0p5pct"], -r["tau_break_s"], r["T_ms"]))
    if not best:
        write_json(DEV / "curves.json", {"stop": "no (T, q) satisfies the selection rule", "curve_m": rows_m,
                                         "curve_Tq": rows_b, "reference": ref})
        return 1
    T_star, q_star = best[0]["T_ms"], best[0]["q"]
    print("Tq curve done;", T_star, q_star, flush=True)
    chosen = {**base, "m": m_star, "T_ms": T_star, "q": q_star}
    # --- noise bounds and zone curves (kappa, sigma_ref)
    bounds = noise_bounds(chosen)
    sig_b = {s: bounds[s] for s in DEV_SIGMA_REF if s in bounds}
    zc = zone_curves(chosen, DEV_GRID_KAPPA, sig_b)
    zsets = ["tune"] + [f"variant/{v}" for v in DEV_VARIANTS]
    score_k = {k: min(zc["sets"][n][f"kappa_{k:g}"] for n in zsets) for k in DEV_GRID_KAPPA}
    best_k = max(score_k.values())
    kappa_star = min((k for k in DEV_GRID_KAPPA if score_k[k] == best_k), key=lambda k: abs(k - 0.5))
    out = {
        "what": "development curves (G7): tune half, dev noise draws on the tune half, tune half on four E6a "
                "variants, E1 switching tune half (clean and noisy), development switch-onto-fault set",
        "dI_star_a": dI, "dI_star_rule": "Is / 6 (config/relay.yaml Is = 1.2 x max head load current)",
        "reference_per_set": ref,
        "curve_m": rows_m, "m_selection_rule": "smallest m with zero quiet alarms on the dev noise runs at <= 2 % "
        "noise and with one missing DT, zero dev faults lost vs the frozen engine on the tune half and those runs, "
        "zero dev switch-onto-fault windows lost, zero S3 capacitor alarms on the switching tune half",
        "m_star": m_star,
        "curve_Tq": rows_b, "Tq_selection_rule": "at m*: among (T, q) with zero dev faults / switch-onto-fault "
        "windows lost vs the frozen engine and zero quiet alarms (tune, noise 2 %, variants), the fewest S1 + S3 "
        "switching alarms (tune half clean + 0.5 % noise draws); ties: largest tau_break = T / ln(1/q), then "
        "smallest T",
        "T_star_ms": T_star, "q_star": q_star,
        "noise_bounds": bounds, "zone_curves": zc, "kappa_scores_min_over_tune_and_variants": score_k,
        "kappa_selection_rule": "largest minimum zone accuracy over the tune half and the four dev variants "
                                "(no ambiguity); ties: closest to 0.5",
        "kappa_star": kappa_star, "sigma_ref_pct": SIGMA_REF_PCT,
        "sigma_ref_rule": "fixed before the curves: 0.5 % (class 0.5S, IS 14697 Table 11, as E5); curves for "
                          "other levels are reported only",
        "chosen": {**chosen, "kappa": kappa_star, "b_zone_pp": bounds[SIGMA_REF_PCT]["b_zone_pp"],
                   "b_type": bounds[SIGMA_REF_PCT]["b_type"]},
        "run_s": round(time.perf_counter() - t0, 1),
    }
    write_json(DEV / "curves.json", out)
    print(json.dumps(out["chosen"], indent=1))
    return 0


# --------------------------------------------------------------------------------------------------
# Pre-registration, sealed sets, scoring
# --------------------------------------------------------------------------------------------------

SEALED_STREAMS = {"switching": "revision.f1.switching", "sotf": "revision.f1.sotf", "faults": "revision.f1.faults",
                  "noise": "revision.f1.noise.<level>.<seed>", "missing_dt": "revision.f1.missing_dt.1.<seed>",
                  "stress": "revision.f1.stress"}
SEALED_VARIANTS = ("base", "lines_x0.5", "lines_x2", "load_x1.3", "load_x0.5")
SEALED_NOISE_LEVELS = (0.1, 0.5, 1.0, 2.0, 5.0)
SEALED_SEEDS = (0, 1, 2, 3, 4)
SEALED_SOTF_PER_TYPE = 50
SEALED_SOTF_FIRST_ID = 3001
SEALED_FAULT_ID_OFFSET = 5000
SEALED_SWITCH_ID_OFFSET = 10000
STRESS_FIRST_ID = 20001
FROZEN_FILES = ["src/revision/f1_rules.py", "src/revision/f1_sets.py", "src/revision/f1_score.py",
                "scripts/revision_f1.py", "results/revision/f1/preregistration.json"]

CRITERIA = {
    "C1_no_fault_lost": "every sealed fault run (fresh draw on base, lines x0.5, lines x2, load x1.3, load x0.5; "
                        "noise 0.1/0.5/1/2/5 % x 5 seeds; 1 missing DT burst x 5 seeds): no fault detected by the "
                        "frozen engine is missed by the final rule set (lost = 0); Wilson interval of lost / "
                        "frozen-detected reported",
    "C2_no_sotf_lost": "sealed switch-onto-fault set (150 windows): no window detected by the frozen engine is missed "
                       "by the final rule set (lost = 0); Wilson interval reported, per sub-type",
    "C3_quiet_not_worse": "every sealed fault run: quiet windows with an alarm, final rule set <= frozen engine",
    "C4_switching_better": "sealed switching set (300 windows): for every switching type the final rule set has no "
                           "more false-alarm windows than engine + R1-R3, and S1 + S3 together strictly fewer with an "
                           "exact one-sided McNemar p < 0.05 (windows paired); Wilson intervals per type reported",
    "C5_zone": "every sealed fault run: (a) zone set accuracy of the final rule set (true zone in the returned set, "
               "over its detected faults) >= frozen zone accuracy (count); (c) zone accuracy on single-zone answers "
               ">= frozen zone accuracy (proportion); (b) fresh draw on the base network: zone coverage (single-zone "
               "answers / detected) >= the threshold thresholds.zone_coverage_base (rule: COVERAGE_RULE); "
               "(d) S17: single-answer zone accuracy of the final rule set (eps rule, no ambiguity) >= frozen zone "
               "accuracy (count) on base, lines x0.5, lines x2, load x1.3 and load x0.5",
    "C6_type": "every sealed fault run: (a) type set accuracy >= frozen 4-class type accuracy (count); (c) type "
               "accuracy on single-type answers >= frozen (proportion); (b) base: type coverage >= the threshold "
               "thresholds.type_coverage_base (rule: COVERAGE_RULE)",
    "C7_late_untyped": "every sealed fault run: late detections (first alert at or after breaker opening) and untyped "
                       "detections of the final rule set <= frozen engine",
    "verdict": "F1 rules pass = C1 and C2 and C3 and C4 (and C7); F6 passes = C5 and C6.  A failed criterion is "
               "reported as failed.  Everything added after the scoring is labelled 'after results, descriptive'.",
    "secondary_descriptive": "no pass / fail: (i) lines x0.5 and x2 also scored with the zone margin eps of the BASE "
                             "network model (a model wrong by the line factor), key final_eps_from_base_model; "
                             "(ii) G11 stress breaking points; (iii) per sub-type switching rates",
}
SECONDARY_MODEL_MISMATCH = ("lines_x0.5", "lines_x2")
COVERAGE_RULE = ("coverage of the final rule set on the development tune half (base network, the network of the "
                 "sealed base run; eps from the base network model, bounds at sigma_ref), minus 0.10, rounded down "
                 "to a multiple of 0.05; coverage on the four development variants is reported with it")


def dev_coverage(cfg_base: dict, eps_by_net: dict) -> dict:
    """Zone and type coverage of the final rule set on development data (tune half, dev variants): the basis
    of the C5(b) / C6(b) thresholds (COVERAGE_RULE).  Development data only."""
    from src.revision import f1_rules as F1
    from src.revision import f1_score as SC
    params, relay, split = engine_inputs()
    out = {}
    for name in ["tune"] + [f"variant/{v}" for v in DEV_VARIANTS]:
        kind, docs, lab, ft, qt = _load_set(name)
        vid = name.split("/")[1] if name.startswith("variant/") else "base"
        cfg = F1.RuleConfig(**{**cfg_base, "eps": eps_by_net[vid]})
        fr = F1.run_batch(docs, params, relay, cfg)
        m = SC.fault_metrics(fr.faults, lab, ft, qt, with_sets=True)
        out[name] = {"zone_coverage": m["f6"]["zone_coverage"], "type_coverage": m["f6"]["type_coverage"],
                     "zone_set_accuracy": m["f6"]["zone_set_accuracy"], "zone": m["zone"],
                     "type_set_accuracy": m["f6"]["type_set_accuracy"], "type_4class": m["type_4class"]}
        print("dev coverage", name, {k: v["k"] for k, v in out[name].items()}, flush=True)
    th = {}
    for key in ("zone_coverage", "type_coverage"):
        th[key + "_base"] = round(math.floor(round((out["tune"][key]["p"] - 0.10) / 0.05, 9)) * 0.05, 2)
    return {"per_set": out, "thresholds": th, "rule": COVERAGE_RULE}


def final_cfg_dict(curves: dict, eps: float) -> dict:
    c = dict(curves["chosen"])
    kappa = c.pop("kappa")
    c["eps"] = eps
    return {**c, "missing_dt_ambiguity": True}, kappa


def cmd_prereg(args) -> int:
    from src.revision import e6_perturb as P
    from src.revision import f1_rules as F1
    from src.revision import f1_sets as FS
    curves = read_json(DEV / "curves.json")
    params, relay, _ = engine_inputs()
    eps = {}
    for vid in SEALED_VARIANTS:
        z = F1.zone_eps(P.build_variant_network(P.VARIANTS[vid]), curves["chosen"]["kappa"])
        eps[vid] = {"eps": z["eps"], "s_min": z["s_min"], "s_min_bus": z["s_min_bus"], "separations": z["separations"]}
    cfg_base, kappa = final_cfg_dict(curves, eps["base"]["eps"])
    cov = dev_coverage(cfg_base, {k: v["eps"] for k, v in eps.items()})
    pr = {
        "package": "f1 (F1 + F6), paper revision 1010, after review; extension designed after the results were seen",
        "plan": "results/final/revision/revision_fix_plan.md sections 0, F1, F6",
        "dataset": "v2",
        "rules": {"code": "src/revision/f1_rules.py", "docstring": F1.__doc__},
        "final_rule_set": {"config_base_network": cfg_base, "kappa": kappa,
                           "eps_per_network": {k: v["eps"] for k, v in eps.items()},
                           "eps_detail": eps, "dI_star_rule": curves["dI_star_rule"],
                           "sigma_ref_pct": curves["sigma_ref_pct"], "R2": "burst level (E1 primary) + R2x",
                           "frozen_engine_params": params.__dict__, "relay": relay.__dict__},
        "comparisons": {"frozen": "fault_engine.run_batch, config/layer3_params_v2.yaml, config/relay.yaml",
                        "r1r3": "src/revision/fault_rules.run_batch_rules (E1, burst-level R2)"},
        "development": {"curves": "results/revision/f1/dev/curves.json",
                        "selection_rules": {k: curves[k] for k in ("m_selection_rule", "Tq_selection_rule",
                                                                   "kappa_selection_rule", "sigma_ref_rule")},
                        "chosen": curves["chosen"]},
        "sealed_sets": {
            "streams": SEALED_STREAMS,
            "switching": "src/revision/switching.draw_events with config.rng('revision.f1.switching'), 300 windows "
                         "(60 per type), the E1 generator unchanged; ids + 10000; all 300 scored",
            "sotf": f"src/revision/f1_sets.draw_sotf, {SEALED_SOTF_PER_TYPE} per sub-type (SOF_DT, SOF_LINE, FMS), "
                    f"config.rng('revision.f1.sotf'), ids from {SEALED_SOTF_FIRST_ID}",
            "faults": "faults.make_event_set(net, n_faults=100, n_quiet=100, rng=config.rng('revision.f1.faults')); "
                      f"ids + {SEALED_FAULT_ID_OFFSET}; simulated on {list(SEALED_VARIANTS)} (E6a definitions, "
                      "src/revision/e6_perturb.VARIANTS) with f1_sets.simulate_events",
            "noise": f"on the base-network records of the fresh draw: E5 noise model at {list(SEALED_NOISE_LEVELS)} % x "
                     f"seeds {list(SEALED_SEEDS)}, and 1 missing DT burst per event x the same seeds",
            "stress": {"inrush_tau_s": FS.STRESS_TAU_S, "inrush_severity": FS.STRESS_SEVERITY,
                       "sof_tau_s": FS.STRESS_SOF_TAU_S, "sof_severity": FS.STRESS_SOF_SEVERITY,
                       "cap_transient_samples": FS.STRESS_CAP_L, "repeats": FS.STRESS_REPEATS,
                       "breaking_point": "smallest tau (per severity) at which any S1 window alarms under the final "
                                         "rule set; smallest L at which any capacitor window alarms; any SOF_DT window "
                                         "lost or late"},
            "order": "generated only after this file is committed and tagged revision-f1-cp1; scored once, jointly",
        },
        "criteria": CRITERIA,
        "thresholds": cov["thresholds"], "coverage_rule": COVERAGE_RULE, "dev_coverage": cov["per_set"],
        "metrics_code": "src/revision/f1_score.py",
    }
    write_json(PREREG, pr)
    c = cfg_base
    md = ["# F1 + F6 pre-registration (generated by `scripts/revision_f1.py prereg` from preregistration.json)", "",
          "Package f1 of the paper-1010 revision: an extension designed after the E1 / E5 / E6a results were seen, "
          "tested once on fresh sealed sets generated after this commit (tag `revision-f1-cp1`). The original "
          "results stay the results of record.", "",
          "## Final rule set (frozen engine + R1-R3 + R2x + R4-R7 + F6)", "",
          f"- R4 persistence m = {c['m']} samples ({10 * c['m']} ms)",
          f"- R5 decay: window T = {c['T_ms']} ms, fraction q = {c['q']} per window "
          f"(tau at which a pure inrush stops counting as decaying: {c['T_ms'] / 1000 / math.log(1 / c['q']):.3f} s)",
          f"- R7 dI* = {c['dI_star_a']:.3f} A = Is / 6 ({curves['dI_star_rule']})",
          f"- R2x on: {c['r2x']}; R6 on: {c['r6']}",
          f"- F6 zone margin eps = kappa x s_min, kappa = {kappa}; eps per network: "
          + ", ".join(f"{k} {v['eps']:.4f} (s_min {v['s_min']:.4f} at bus {v['s_min_bus']})" for k, v in eps.items()),
          f"- F6 ambiguity bounds at sigma_ref {curves['sigma_ref_pct']} %: b_zone = {c['b_zone_pp']:.3f} pp, "
          f"b_type = {c['b_type']:.4f}; missing-DT zone ambiguity on",
          "", "Selection rules applied on development data (results/revision/f1/dev/curves.json):", ""]
    md += [f"- {k}: {v}" for k, v in pr["development"]["selection_rules"].items()]
    md += ["", "## Sealed sets (new streams; generated only after this commit)", ""]
    md += [f"- {k}: {v}" for k, v in pr["sealed_sets"].items() if k != "stress"]
    md += [f"- stress (G11): {json.dumps(pr['sealed_sets']['stress'], default=_json)}"]
    md += ["", "## Pass / fail criteria", ""] + [f"- **{k}**: {v}" for k, v in CRITERIA.items()]
    md += ["", f"Coverage thresholds (COVERAGE_RULE: {COVERAGE_RULE}): "
           + ", ".join(f"{k} = {v:.2f}" for k, v in cov["thresholds"].items()), "",
           "Development coverage behind them (k / n): "
           + "; ".join(f"{n}: zone {v['zone_coverage']['k']}/{v['zone_coverage']['n']}, type "
                       f"{v['type_coverage']['k']}/{v['type_coverage']['n']}" for n, v in cov["per_set"].items())]
    md += ["", "Comparisons on the same sealed sets: the frozen engine alone and the engine + R1-R3 (E1, burst-level R2).",
           "Scoring code: src/revision/f1_score.py and scripts/revision_f1.py (score, evaluate); run once."]
    (OUT / "preregistration.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(pr["final_rule_set"]["config_base_network"], indent=1))
    print({k: v["eps"] for k, v in eps.items()})
    return 0


def check_prereg() -> str:
    """The sealed steps run only on a committed, unchanged pre-registration and code."""
    if not PREREG.exists():
        raise SystemExit("no pre-registration")
    for f in FROZEN_FILES:
        _git("ls-files", "--error-unmatch", f)
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", f], cwd=ROOT).returncode != 0:
            raise SystemExit(f"{f} has uncommitted changes")
    tag = _git("rev-list", "-n", "1", "revision-f1-cp1")
    return tag


def final_cfg_for(vid: str):
    from src.revision import f1_rules as F1
    pr = read_json(PREREG)
    c = dict(pr["final_rule_set"]["config_base_network"])
    c["eps"] = pr["final_rule_set"]["eps_per_network"][vid]
    return F1.RuleConfig(**c)


def cmd_seal_build(args) -> int:
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source import meter_server as ms
    from src.data_source.feeder_model import build_network
    from src.revision import e6_perturb as P
    from src.revision import f1_sets as FS
    from src.revision import switching as S
    import revision_e1 as E1S
    tag = check_prereg()
    marker = SEALED / "generated.json"
    if marker.exists() and not args.again:
        raise SystemExit("sealed sets already generated")
    write_json(marker, {"started_utc": pd.Timestamp.now(tz="UTC").isoformat(), "prereg_commit": tag,
                        "head": _git("rev-parse", "HEAD"), "streams": SEALED_STREAMS,
                        "previous": read_json(marker) if marker.exists() else None})
    t0 = time.perf_counter()
    info = {}
    parts = args.part or ["switching", "sotf", "faults", "noise", "stress"]
    net = build_network("B")
    if "switching" in parts:
        ev = S.draw_events(list(net["dts"].name), S.lv_circuits(LV_DEVICES), E1S.fault_labels(),
                           rng=config.rng(SEALED_STREAMS["switching"]))
        ev["event_id"] = ev.event_id + SEALED_SWITCH_ID_OFFSET
        d = SEALED / "switching"
        d.mkdir(parents=True, exist_ok=True)
        ev.to_csv(d / "switching_events.csv", index=False)
        recs = E1S.build_records(ev)
        ms.save_event_file(d / "records.npz", recs)
        info["switching"] = {"windows": int(len(ev)), "records": len(recs),
                             "documents": E1S.to_docs(d / "records.npz", d / "bursts.jsonl.gz")}
        print(info["switching"], flush=True)
    if "sotf" in parts:
        info["sotf"] = build_sotf_set(SEALED_STREAMS["sotf"], SEALED_SOTF_PER_TYPE, SEALED_SOTF_FIRST_ID,
                                      SEALED / "sotf")
        print(info["sotf"], flush=True)
    if "faults" in parts:
        events = F.make_event_set(net, n_faults=100, n_quiet=100, rng=config.rng(SEALED_STREAMS["faults"]))
        events["event_id"] = events.event_id + SEALED_FAULT_ID_OFFSET
        (SEALED / "faults").mkdir(parents=True, exist_ok=True)
        events.to_parquet(SEALED / "faults" / "events.parquet")
        info["faults"] = {}
        for vid in SEALED_VARIANTS:
            t1 = time.perf_counter()
            bursts, sim = FS.simulate_events(P.VARIANTS[vid], events, YEAR_V2)
            folder = SEALED / "faults" / vid
            docs = P.burst_documents(bursts, folder / "records.npz", f"f1-sealed-{vid}")
            write_docs(folder / "bursts.jsonl.gz", docs)
            sim.to_parquet(folder / "sim.parquet")
            info["faults"][vid] = {"documents": len(docs), "events": int(len(sim)),
                                   "not_cleared": int((~sim[sim.kind == "fault"].cleared).sum()),
                                   "class_mismatches": int(sim.class_mismatches.sum()),
                                   "run_s": round(time.perf_counter() - t1, 1)}
            print(vid, info["faults"][vid], flush=True)
    if "noise" in parts:
        sim = pd.read_parquet(SEALED / "faults" / "base" / "sim.parquet")
        items = load_items(SEALED / "faults" / "base" / "records.npz", set(sim.event_id.astype(int)))
        info["noise"] = {}
        runs = [("noise", lv, s) for lv in SEALED_NOISE_LEVELS for s in SEALED_SEEDS] + \
               [("missing_dt", 1, s) for s in SEALED_SEEDS]
        for kind, lv, s in runs:
            stream = f"revision.f1.{kind}.{lv:g}.{s}"
            docs, rej = records_to_docs(perturb_items(items, kind, lv, config.rng(stream)), f"f1-sealed-{kind}-{lv:g}-{s}")
            write_docs(SEALED / "noise" / f"{kind}_{lv:g}_s{s}.jsonl.gz", docs)
            info["noise"][f"{kind}_{lv:g}_s{s}"] = {"documents": len(docs), "rejected": rej, "stream": stream}
        print("noise", len(info["noise"]), flush=True)
    if "stress" in parts:
        rng = config.rng(SEALED_STREAMS["stress"])
        sw, sof = FS.draw_stress(net, busy_windows(), rng, STRESS_FIRST_ID)
        d = SEALED / "stress"
        d.mkdir(parents=True, exist_ok=True)
        steps = pd.to_datetime(pd.concat([sw.step, sof.step]))
        cache = F.steps_from_cache(net, steps, cache=YEAR_V2)
        b1 = FS.build_switch_stress(sw, net, cache)
        ms.save_event_file(d / "switch_records.npz", b1)
        from src.analytics import meters as M
        from src.offline_pipeline import run_stream
        _, docs1 = run_stream(None, ms.load_event_file(d / "switch_records.npz"), M.physical_meters(),
                              run_name="f1-stress-sw")
        write_docs(d / "switch_bursts.jsonl.gz", docs1)
        sw.to_parquet(d / "switch_windows.parquet")
        b2, table = FS.build_sotf(sof, net, cache, frozen_relay_settings())
        ms.save_event_file(d / "sof_records.npz", b2)
        _, docs2 = run_stream(None, ms.load_event_file(d / "sof_records.npz"), M.physical_meters(),
                              run_name="f1-stress-sof")
        write_docs(d / "sof_bursts.jsonl.gz", docs2)
        table.to_parquet(d / "sof_windows.parquet")
        info["stress"] = {"switch_windows": int(len(sw)), "switch_documents": len(docs1),
                          "sof_windows": int(len(table)), "sof_documents": len(docs2)}
        print(info["stress"], flush=True)
    info["run_s"] = round(time.perf_counter() - t0, 1)
    prev = read_json(SEALED / "build_info.json") if (SEALED / "build_info.json").exists() else {}
    write_json(SEALED / "build_info.json", {**prev, **info})
    return 0


def _sealed_task(task):
    import warnings as _w
    _w.simplefilter("ignore")
    logging.basicConfig(level=logging.WARNING)
    from src.analytics import evaluate as V
    from src.revision import f1_score as SC
    from src.revision import f1_sets as FS
    from src.revision import switching as S
    kind, name = task
    params, relay, _ = engine_inputs()
    if kind == "faults":
        vid = name if name in SEALED_VARIANTS else "base"
        sim = pd.read_parquet(SEALED / "faults" / vid / "sim.parquet")
        lab = FS.fault_labels(sim)
        ft = sorted(int(i) for i in lab.index[lab.kind == "fault"])
        qt = sorted(int(i) for i in lab.index[lab.kind == "quiet"])
        path = SEALED / "faults" / vid / "bursts.jsonl.gz" if name in SEALED_VARIANTS else \
            SEALED / "noise" / f"{name}.jsonl.gz"
        docs = read_docs(path)
        r = SC.score_fault_set(docs, lab, ft, qt, params, relay, final_cfg_for(vid))
        if name in SECONDARY_MODEL_MISMATCH:
            # secondary, descriptive (no pass / fail): the zone margin from the BASE network model applied to
            # a line variant, i.e. a network model that is wrong by the variant's line factor
            from src.revision import f1_rules as F1
            c = final_cfg_for("base")
            fr = F1.run_batch(docs, params, relay, c)
            r["final_eps_from_base_model"] = SC.fault_metrics(fr.faults, lab, ft, qt, with_sets=True)
        return kind, name, r
    if kind == "switching":
        ev = pd.read_csv(SEALED / "switching" / "switching_events.csv", parse_dates=["step"])
        lab = S.labels_frame(ev)
        lab["stype_sub"] = lab.stype + "/" + lab["sub"]
        return kind, name, SC.score_windows(read_docs(SEALED / "switching" / "bursts.jsonl.gz"), lab, params, relay,
                                            final_cfg_for("base"), group_cols=("stype", "stype_sub"))
    if kind == "sotf":
        lab = FS.sotf_labels(pd.read_parquet(SEALED / "sotf" / "windows.parquet"))
        return kind, name, SC.score_sotf(read_docs(SEALED / "sotf" / "bursts.jsonl.gz"), lab, params, relay,
                                         final_cfg_for("base"))
    if kind == "stress_switch":
        sw = pd.read_parquet(SEALED / "stress" / "switch_windows.parquet")
        lab = FS.stress_labels(sw)
        return kind, name, SC.score_windows(read_docs(SEALED / "stress" / "switch_bursts.jsonl.gz"), lab, params,
                                            relay, final_cfg_for("base"), group_cols=("stype", "sub"))
    if kind == "stress_sof":
        lab = FS.sotf_labels(pd.read_parquet(SEALED / "stress" / "sof_windows.parquet"))
        sw = pd.read_parquet(SEALED / "stress" / "sof_windows.parquet").set_index("event_id")
        lab["stype"] = [f"tau{t:g}_s{s:g}" for t, s in zip(sw.loc[lab.index].tau_s, sw.loc[lab.index].severity)]
        return kind, name, SC.score_sotf(read_docs(SEALED / "stress" / "sof_bursts.jsonl.gz"), lab, params, relay,
                                         final_cfg_for("base"))
    raise ValueError(kind)


def cmd_score(args) -> int:
    from concurrent.futures import ProcessPoolExecutor
    tag = check_prereg()
    gen = SEALED / "generated.json"
    if not gen.exists():
        raise SystemExit("sealed sets not generated")
    marker = OUT / "scored_once.json"
    if marker.exists() and not args.again:
        raise SystemExit("already scored once")
    if args.correction and not args.again:
        raise SystemExit("--correction needs --again")
    write_json(marker, {"scored_utc": pd.Timestamp.now(tz="UTC").isoformat(), "prereg_commit": tag,
                        "head": _git("rev-parse", "HEAD"), "correction": args.correction,
                        "previous_attempt": read_json(marker) if marker.exists() else None})
    write_json(OUT / "labels_opened.json", {"opened_utc": pd.Timestamp.now(tz="UTC").isoformat(),
                                            "prereg_commit": tag, "sets": "all sealed sets of sealed/generated.json"})
    t0 = time.perf_counter()
    tasks = [("faults", v) for v in SEALED_VARIANTS]
    tasks += [("faults", f"noise_{lv:g}_s{s}") for lv in SEALED_NOISE_LEVELS for s in SEALED_SEEDS]
    tasks += [("faults", f"missing_dt_1_s{s}") for s in SEALED_SEEDS]
    tasks += [("switching", "switching"), ("sotf", "sotf"), ("stress_switch", "stress_switch"),
              ("stress_sof", "stress_sof")]
    res = {}
    with ProcessPoolExecutor(max_workers=int(args.workers)) as ex:
        for kind, name, r in ex.map(_sealed_task, tasks, chunksize=1):
            res.setdefault(kind, {})[name] = r
            print("scored", kind, name, flush=True)
    write_json(OUT / "scores.json", {"package": "f1", "prereg_commit": tag, "head": _git("rev-parse", "HEAD"),
                                     "run_s": round(time.perf_counter() - t0, 1), "scores": res})
    return cmd_evaluate(args)


def _one_sided_mcnemar(b: int, c: int) -> float:
    """P(X >= b) for X ~ Bin(b + c, 1/2): fewer alarms under the final set than under R1-R3."""
    n = b + c
    if n == 0:
        return 1.0
    return float(sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n)


def evaluate_criteria(sc: dict) -> dict:
    """Pre-registered pass / fail (CRITERIA) from scores.json['scores'] (mechanical, no judgement)."""
    from src.analytics import evaluate as V
    fr = sc["faults"]
    runs = sorted(fr)
    out = {}
    lost = {r: fr[r]["final"]["paired"]["lost_k"] for r in runs}
    n_det = sum(fr[r]["final"]["paired"]["n_frozen_detected"] for r in runs)
    out["C1_no_fault_lost"] = {"pass": all(v == 0 for v in lost.values()), "lost_per_run": lost,
                               "pooled_lost_over_frozen_detected": V.wilson(sum(lost.values()), n_det),
                               "r1r3_lost_per_run": {r: fr[r]["r1r3"]["paired"]["lost_k"] for r in runs}}
    so = sc["sotf"]["sotf"]
    out["C2_no_sotf_lost"] = {"pass": len(so["final"]["lost_vs_frozen"]) == 0,
                              "lost": so["final"]["lost_vs_frozen"], "lost_rate_wilson": so["final"]["lost_rate_wilson"],
                              "per_stype": so["final"]["lost_per_stype"],
                              "r1r3_lost": so["r1r3"]["lost_vs_frozen"]}
    q = {r: (fr[r]["final"]["quiet_windows_with_alarm"]["k"], fr[r]["frozen"]["quiet_windows_with_alarm"]["k"])
         for r in runs}
    out["C3_quiet_not_worse"] = {"pass": all(a <= b for a, b in q.values()),
                                 "final_vs_frozen_per_run": {r: {"final": a, "frozen": b} for r, (a, b) in q.items()}}
    sw = sc["switching"]["switching"]
    types = sorted(sw["final"]["per_stype"])
    per = {t: {"final": sw["final"]["per_stype"][t], "r1r3": sw["r1r3"]["per_stype"][t],
               "frozen": sw["frozen"]["per_stype"][t]} for t in types}
    ev = pd.read_csv(SEALED / "switching" / "switching_events.csv")
    s13 = set(ev.event_id[ev.stype.isin(["S1_inrush", "S3_capacitor"])].astype(int))
    a_f, a_r = set(sw["final"]["alarm_ids"]) & s13, set(sw["r1r3"]["alarm_ids"]) & s13
    b, c = len(a_r - a_f), len(a_f - a_r)
    p1 = _one_sided_mcnemar(b, c)
    out["C4_switching_better"] = {
        "pass": all(per[t]["final"]["k"] <= per[t]["r1r3"]["k"] for t in types) and len(a_f) < len(a_r) and p1 < 0.05,
        "per_type": per, "s1_s3": {"final": len(a_f), "r1r3": len(a_r), "b_r1r3_only": b, "c_final_only": c,
                                    "one_sided_exact_mcnemar_p": p1}}
    z = {}
    for r in runs:
        f6 = fr[r]["final"]["f6"]
        z[r] = {"set_k": f6["zone_set_accuracy"]["k"], "frozen_k": fr[r]["frozen"]["zone"]["k"],
                "covered_p": f6["zone_accuracy_on_covered"]["p"], "frozen_p": fr[r]["frozen"]["zone"]["p"],
                "coverage_p": f6["zone_coverage"]["p"]}
    za = all(v["set_k"] >= v["frozen_k"] for v in z.values())
    zc = all(v["covered_p"] is not None and v["covered_p"] >= v["frozen_p"] for v in z.values())
    th = read_json(PREREG)["thresholds"]
    zb = z["base"]["coverage_p"] >= th["zone_coverage_base"]
    zd_runs = {r: {"final_k": fr[r]["final"]["zone"]["k"], "frozen_k": fr[r]["frozen"]["zone"]["k"]}
               for r in SEALED_VARIANTS}
    zd = all(v["final_k"] >= v["frozen_k"] for v in zd_runs.values())
    out["C5_zone"] = {"pass": za and zb and zc and zd, "a_set_accuracy_not_worse": za,
                      "b_base_coverage_ge_threshold": zb, "threshold_b": th["zone_coverage_base"],
                      "c_covered_accuracy_not_worse": zc, "d_single_answer_not_worse_on_variants": zd,
                      "d_per_variant": zd_runs, "per_run": z}
    t = {}
    for r in runs:
        f6 = fr[r]["final"]["f6"]
        t[r] = {"set_k": f6["type_set_accuracy"]["k"], "frozen_k": fr[r]["frozen"]["type_4class"]["k"],
                "covered_p": f6["type_accuracy_on_covered"]["p"], "frozen_p": fr[r]["frozen"]["type_4class"]["p"],
                "coverage_p": f6["type_coverage"]["p"]}
    ta = all(v["set_k"] >= v["frozen_k"] for v in t.values())
    tc = all(v["covered_p"] is not None and v["covered_p"] >= v["frozen_p"] for v in t.values())
    tb = t["base"]["coverage_p"] >= th["type_coverage_base"]
    out["C6_type"] = {"pass": ta and tb and tc, "a_set_accuracy_not_worse": ta, "b_base_coverage_ge_threshold": tb,
                      "threshold_b": th["type_coverage_base"],
                      "c_covered_accuracy_not_worse": tc, "per_run": t}
    lu = {r: {"late_final": fr[r]["final"]["late_detections"]["k"], "late_frozen": fr[r]["frozen"]["late_detections"]["k"],
              "untyped_final": fr[r]["final"]["untyped_detections"]["k"],
              "untyped_frozen": fr[r]["frozen"]["untyped_detections"]["k"]} for r in runs}
    out["C7_late_untyped"] = {"pass": all(v["late_final"] <= v["late_frozen"] and v["untyped_final"] <= v["untyped_frozen"]
                                          for v in lu.values()), "per_run": lu}
    out["verdict"] = {"F1_rules": all(out[k]["pass"] for k in ("C1_no_fault_lost", "C2_no_sotf_lost",
                                                               "C3_quiet_not_worse", "C4_switching_better",
                                                               "C7_late_untyped")),
                      "F6_zone_type": out["C5_zone"]["pass"] and out["C6_type"]["pass"]}
    return out


def stress_breaks(sc: dict) -> dict:
    """G11 breaking points from the stress sets (pre-registered definitions)."""
    import re
    st = sc["stress_switch"]["stress_switch"]
    out = {"inrush": {}, "capacitor": {}, "sof": {}}
    for rs in ("frozen", "r1r3", "final"):
        per = st[rs]["per_sub"]
        tau_alarm = {}
        for sub, w in per.items():
            m = re.match(r"tau([\d.]+)_s([\d.]+)", sub)
            if m:
                tau_alarm.setdefault(float(m.group(2)), {})[float(m.group(1))] = w["k"]
        out["inrush"][rs] = {f"severity_{s:g}": {"alarms_by_tau": {f"{t:g}": k for t, k in sorted(d.items())},
                                                  "breaking_tau_s": min([t for t, k in d.items() if k > 0], default=None)}
                             for s, d in sorted(tau_alarm.items())}
        cap = {int(sub.split("_L")[1]): w["k"] for sub, w in per.items() if "_L" in sub}
        out["capacitor"][rs] = {"alarms_by_L": {str(L): k for L, k in sorted(cap.items())},
                                "breaking_L_samples": min([L for L, k in cap.items() if k > 0], default=None)}
    so = sc["stress_sof"]["stress_sof"]
    for rs in ("frozen", "r1r3", "final"):
        out["sof"][rs] = {"detected_per_tau_severity": {k: v["k"] for k, v in so[rs]["per_stype"].items()},
                          "late": so[rs]["late_detections"], "lost_vs_frozen": so[rs].get("lost_vs_frozen")}
    return out


def cmd_evaluate(args) -> int:
    """Criteria and breaking points from scores.json (no new scoring)."""
    sc = read_json(OUT / "scores.json")
    crit = evaluate_criteria(sc["scores"])
    brk = stress_breaks(sc["scores"])
    write_json(OUT / "criteria.json", {"prereg_commit": sc["prereg_commit"], "criteria": crit, "stress": brk})
    print(json.dumps(crit["verdict"]), {k: v["pass"] for k, v in crit.items() if isinstance(v, dict) and "pass" in v})
    return 0


def cmd_dev_checks(args) -> int:
    """Development checks behind R6 and R7 (tune half and E1 switching tune half only)."""
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.revision import switching as S
    params, relay, split = engine_inputs()
    lab = V.load_labels(FAULT_EVENTS_V2)
    ft = split["faults_tune"]
    docs = V.select_docs(read_docs(FAULT_DOCS_V2), ft)
    by: dict = {}
    for d in docs:
        b = E.burst_from_doc(d)
        by.setdefault(int(d["event_id"]), []).append(b)
    rows = []
    for e, bs in sorted(by.items()):
        h = next(b for b in bs if b.role == "feeder_head")
        on = np.flatnonzero((h.i[E.N_PRE:] > 0).all(axis=1))
        nf = len(on)
        ip = h.i[: E.N_PRE].mean(axis=0)
        dI = float((h.i[E.N_PRE:E.N_PRE + nf] - ip).max()) if nf else float("nan")
        rho = float((h.i.max(axis=0) / ip).max())
        ndip = 0
        for b in bs:
            if b.role != "dt":
                continue
            u = 100.0 * b.v[E.N_PRE:E.N_PRE + nf] / b.v_ref
            ndip += bool((u.min(axis=1) < E.DIP_PCT).any())
        rows.append({"event": e, "ftype": lab.ftype[e], "rf_class": lab.rf_class[e], "zone": lab.zone[e],
                     "fault_on_samples": nf, "dts_dipping_before_breaker": ndip, "head_dI_max_a": dI,
                     "head_rho_max": rho})
    t = pd.DataFrame(rows)
    sw = S.labels_frame(pd.read_csv(E1_EVENTS, parse_dates=["step"]))
    sw = sw[sw.half == "tune"]
    sdocs = V.select_docs(read_docs(E1_DOCS), list(sw.index))
    srows = []
    for d in sdocs:
        b = E.burst_from_doc(d)
        if b.role != "feeder_head":
            continue
        ip = b.i[: E.N_PRE].mean(axis=0)
        if (ip <= 0).any():
            continue
        e = int(d["event_id"])
        srows.append({"event": e, "sub": f"{sw.stype[e]}/{sw['sub'][e]}",
                      "head_dI_max_a": float((b.i[E.N_PRE:] - ip).max())})
    st = pd.DataFrame(srows)
    out = {
        "what": "after the E1 / Stage 5 results, development data only (G7)",
        "R6_tune_faults_by_dts_dipping_before_breaker": t.dts_dipping_before_breaker.value_counts().sort_index()
        .to_dict(),
        "R6_tune_faults_dipping_exactly_one_dt": t[t.dts_dipping_before_breaker == 1].to_dict(orient="records"),
        "R6_tune_faults_dipping_no_dt": t[t.dts_dipping_before_breaker == 0].event.tolist(),
        "R7_dI_star_a": dI_star_a(relay),
        "R7_tune_faults_head_dI_min_a": float(t.head_dI_max_a.min()),
        "R7_tune_faults_head_rho_min": float(t.head_rho_max.min()),
        "R7_switching_tune_head_dI_max_by_sub_a": st.groupby("sub").head_dI_max_a.max().to_dict(),
        "fault_on_samples_min": int(t.fault_on_samples.min()),
    }
    write_json(DEV / "checks.json", out)
    print(json.dumps({k: v for k, v in out.items() if "exactly" not in k}, indent=1, default=_json))
    return 0


def _w(x: dict | None, pct: bool = False) -> str:
    if not x or x.get("n") in (None, 0):
        return "-"
    return f"{x['k']}/{x['n']} [{x['lo']:.3f}, {x['hi']:.3f}]"


def cmd_tables(args) -> int:
    """Markdown tables (results_tables.md) and headline numbers (results.json) from scores.json and
    criteria.json; formatting only."""
    sc = read_json(OUT / "scores.json")["scores"]
    cr = read_json(OUT / "criteria.json")
    fr = sc["faults"]
    order = list(SEALED_VARIANTS) + [f"noise_{lv:g}_s{s}" for lv in SEALED_NOISE_LEVELS for s in SEALED_SEEDS] + \
        [f"missing_dt_1_s{s}" for s in SEALED_SEEDS]
    L = ["# F1 + F6 sealed results (generated by scripts/revision_f1.py tables from scores.json / criteria.json)", ""]
    L += ["## Fault runs (fresh draw, 100 faults + 100 quiet windows per run)", "",
          "Source: `results/revision/f1/scores.json` `scores.faults.<run>.<ruleset>`; keys `detected`, "
          "`quiet_windows_with_alarm`, `late_detections.k`, `untyped_detections.k`, `type_4class`, `zone`, "
          "`final.paired.lost_k`, `final.f6.*`.", "",
          "| Run | Detected frozen / R1-R3 / final | Lost vs frozen (R1-R3 / final) | Quiet alarms frozen / R1-R3 / final | "
          "Late f / r / F | Untyped f / r / F | Type 4-class frozen / final | Zone frozen / final | Zone coverage | "
          "Zone acc. on covered | Zone set acc. | Type coverage | Type acc. on covered | Type set acc. |",
          "|" + "---|" * 14]
    for r in order:
        if r not in fr:
            continue
        x = fr[r]
        f6 = x["final"]["f6"]
        L.append("| " + " | ".join([
            r, " / ".join(str(x[k]["detected"]["k"]) for k in RULESETS_T),
            f"{x['r1r3']['paired']['lost_k']} / {x['final']['paired']['lost_k']}",
            " / ".join(str(x[k]["quiet_windows_with_alarm"]["k"]) for k in RULESETS_T),
            " / ".join(str(x[k]["late_detections"]["k"]) for k in RULESETS_T),
            " / ".join(str(x[k]["untyped_detections"]["k"]) for k in RULESETS_T),
            f"{x['frozen']['type_4class']['k']} / {x['final']['type_4class']['k']}",
            f"{x['frozen']['zone']['k']} / {x['final']['zone']['k']}",
            _w(f6["zone_coverage"]), _w(f6["zone_accuracy_on_covered"]), _w(f6["zone_set_accuracy"]),
            _w(f6["type_coverage"]), _w(f6["type_accuracy_on_covered"]), _w(f6["type_set_accuracy"])]) + " |")
    L += ["", "Secondary, descriptive (pre-registered, no pass / fail): line variants scored with the zone margin of "
          "the BASE network model (`scores.faults.<run>.final_eps_from_base_model`).", "",
          "| Run | Zone (single answer) | Zone coverage | Zone acc. on covered | Zone set acc. |", "|---|---|---|---|---|"]
    for r in SECONDARY_MODEL_MISMATCH:
        y = fr.get(r, {}).get("final_eps_from_base_model")
        if y:
            L.append(f"| {r} | {_w(y['zone'])} | {_w(y['f6']['zone_coverage'])} | "
                     f"{_w(y['f6']['zone_accuracy_on_covered'])} | {_w(y['f6']['zone_set_accuracy'])} |")
    sw = sc["switching"]["switching"]
    L += ["", "## Sealed switching set (300 windows): windows with a false alarm", "",
          "Source: `scores.switching.switching.<ruleset>.per_stype.<type>` and `.all`.", "",
          "| Type | Frozen engine | Engine + R1-R3 | Final rule set |", "|---|---|---|---|"]
    for t in sorted(sw["final"]["per_stype"]):
        L.append(f"| {t} | {_w(sw['frozen']['per_stype'][t])} | {_w(sw['r1r3']['per_stype'][t])} | "
                 f"{_w(sw['final']['per_stype'][t])} |")
    L.append(f"| **All** | {_w(sw['frozen']['all'])} | {_w(sw['r1r3']['all'])} | {_w(sw['final']['all'])} |")
    L += ["", "Per sub-type (`.per_stype_sub`):", "", "| Sub-type | Frozen | R1-R3 | Final |", "|---|---|---|---|"]
    for t in sorted(sw["final"]["per_stype_sub"]):
        L.append(f"| {t} | {_w(sw['frozen']['per_stype_sub'][t])} | {_w(sw['r1r3']['per_stype_sub'][t])} | "
                 f"{_w(sw['final']['per_stype_sub'][t])} |")
    so = sc["sotf"]["sotf"]
    L += ["", "## Sealed switch-onto-fault set (150 windows)", "",
          "Source: `scores.sotf.sotf.<ruleset>`.", "",
          "| Rule set | Detected | SOF_DT | SOF_LINE | FMS | Lost vs frozen | Late | Untyped | Type 4-class | Zone |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for k in RULESETS_T:
        y = so[k]
        L.append(f"| {k} | {_w(y['detected'])} | {_w(y['per_stype'].get('SOF_DT'))} | {_w(y['per_stype'].get('SOF_LINE'))} | "
                 f"{_w(y['per_stype'].get('FMS'))} | {len(y.get('lost_vs_frozen', []) or [])} | {y['late_detections']['k']} | "
                 f"{y['untyped_detections']} | {_w(y['type_4class'])} | {_w(y['zone'])} |")
    st = cr["stress"]
    L += ["", "## G11 stress (breaking points)", "", "Source: `results/revision/f1/criteria.json` `stress`.", "",
          "| Rule set | Inrush: breaking tau per severity (s) | Capacitor: breaking L (samples) |", "|---|---|---|"]
    for k in RULESETS_T:
        inr = "; ".join(f"{sv}: {v['breaking_tau_s']}" for sv, v in st["inrush"][k].items())
        L.append(f"| {k} | {inr} | {st['capacitor'][k]['breaking_L_samples']} |")
    L += ["", "Inrush alarms by tau (final rule set): " + json.dumps(
        {sv: v["alarms_by_tau"] for sv, v in st["inrush"]["final"].items()}),
          "", "Capacitor alarms by L (final): " + json.dumps(st["capacitor"]["final"]["alarms_by_L"]),
          "", "Switch-onto-fault stress, detected per tau/severity (final): " +
          json.dumps(st["sof"]["final"]["detected_per_tau_severity"]) +
          f"; lost vs frozen: {st['sof']['final']['lost_vs_frozen']}; late: {st['sof']['final']['late']}"]
    c = cr["criteria"]
    L += ["", "## Pre-registered criteria", "", "| Criterion | Pass |", "|---|---|"]
    for k, v in c.items():
        if isinstance(v, dict) and "pass" in v:
            L.append(f"| {k} | {'PASS' if v['pass'] else 'FAIL'} |")
    L.append(f"| verdict | {json.dumps(c['verdict'])} |")
    (OUT / "results_tables.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    b = fr["base"]
    head = {
        "source": "results/revision/f1/scores.json (scores.*) and criteria.json (criteria.*, stress.*)",
        "verdict": c["verdict"],
        "criteria_pass": {k: v["pass"] for k, v in c.items() if isinstance(v, dict) and "pass" in v},
        "faults_lost_final_pooled": c["C1_no_fault_lost"]["pooled_lost_over_frozen_detected"],
        "sotf_detected": {k: so[k]["detected"] for k in RULESETS_T},
        "sotf_lost_final": c["C2_no_sotf_lost"]["lost"], "sotf_lost_r1r3": c["C2_no_sotf_lost"]["r1r3_lost"],
        "switching_false_alarms_all": {k: sw[k]["all"] for k in RULESETS_T},
        "switching_false_alarms_per_type": {k: sw[k]["per_stype"] for k in RULESETS_T},
        "base_fresh_draw": {k: {"detected": b[k]["detected"], "quiet": b[k]["quiet_windows_with_alarm"],
                                "type_4class": b[k]["type_4class"], "zone": b[k]["zone"],
                                "late": b[k]["late_detections"]["k"], "untyped": b[k]["untyped_detections"]["k"]}
                            for k in RULESETS_T},
        "base_f6": b["final"]["f6"],
        "variants_zone": {v: {"frozen": fr[v]["frozen"]["zone"], "final": fr[v]["final"]["zone"],
                              "final_set": fr[v]["final"]["f6"]["zone_set_accuracy"],
                              "final_coverage": fr[v]["final"]["f6"]["zone_coverage"]} for v in SEALED_VARIANTS},
        "lines_zone_eps_from_base_model": {v: fr[v]["final_eps_from_base_model"]["zone"]
                                           for v in SECONDARY_MODEL_MISMATCH if "final_eps_from_base_model" in fr[v]},
        "stress": st,
    }
    write_json(OUT / "results.json", head)
    print("\n".join(L[-12:]))
    return 0


RULESETS_T = ("frozen", "r1r3", "final")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dev-build")
    d.add_argument("--part", action="append", choices=["sotf", "variants", "noise", "switching_noise"])
    dc = sub.add_parser("dev-curves")
    dc.add_argument("--workers", default=6)
    sub.add_parser("prereg")
    sub.add_parser("evaluate")
    sub.add_parser("dev-checks")
    sub.add_parser("tables")
    sb = sub.add_parser("seal-build")
    sb.add_argument("--again", action="store_true")
    sb.add_argument("--part", action="append", choices=["switching", "sotf", "faults", "noise", "stress"])
    s = sub.add_parser("score")
    s.add_argument("--again", action="store_true")
    s.add_argument("--correction", default=None)
    s.add_argument("--workers", default=6)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    warnings.simplefilter("ignore")
    cmds = {"dev-build": cmd_dev_build}
    for name in ("dev-curves", "prereg", "seal-build", "score", "evaluate", "dev-checks", "tables"):
        fn = globals().get("cmd_" + name.replace("-", "_"))
        if fn is not None:
            cmds[name] = fn
    return cmds[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
