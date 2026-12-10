"""
Phase 3 pipeline: LV overlay, outage location from consumer meters (design: results/final/phase3_design_gate.md).

Stages (run in order; each writes its outputs and records itself in results/final/phase3/progress.json):

  topology  household -> circuit truth (label), the GIS at every error member (engine input), the device table;
            checks the pillar mapping equals the gate's (results/final/phase3_gate.json)
  events    the event draws (label) and the tune/test split (committed before any engine run)
  tune      tune half only, nominal member: grid search of LocParams with phase groups learned from the tune
            incidents; writes config/lv_outage_params_v2.yaml and the learned groups; writes the pre-registration
  test      test half, once: every pre-registered member, the baselines, the ablation and the W curve

Usage:  venv\\Scripts\\python scripts\\run_lv_overlay.py <stage> [--force]
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.analytics import evaluate as EV  # noqa: E402
from src.analytics import lv_outage as LO  # noqa: E402
from src.data_source import config  # noqa: E402
from src.data_source import consumer_meters as CM  # noqa: E402
from src.data_source import lv_overlay as LV  # noqa: E402

OUT = ROOT / "results" / "final" / "phase3"
PROGRESS = OUT / "progress.json"
TRUTH = OUT / "lv_topology_truth.parquet"
EVENTS = OUT / "lv_events.parquet"
SPLIT = OUT / "split.yaml"
DEVICES = ROOT / "config" / "lv_devices_v2.csv"
GIS_NOMINAL = ROOT / "config" / "lv_gis_v2.csv"
GIS_DIR = OUT / "gis"
PARAMS = ROOT / "config" / "lv_outage_params_v2.yaml"
GROUPS = OUT / "phase_groups.json"
TUNING = OUT / "tuning.json"
PREREG = OUT / "preregistration.md"
PREREG_JSON = OUT / "preregistration.json"
RESULTS = OUT / "test_results.json"
OUTAGES_TEST = OUT / "lv_outages_test_nominal.parquet"
GATE = ROOT / "results" / "final" / "phase3_gate.json"

GRID = {"window_s": [30.0, 60.0, 120.0, 300.0, 600.0], "theta_full": [0.5, 0.6, 0.7, 0.8, 0.9],
        "theta_part": [0.05, 0.1, 0.2, 0.3], "n_min": [1, 2]}


# ------------------------------------------------------------------------------------------------------------------
def progress(stage: str, **kw) -> None:
    p = json.loads(PROGRESS.read_text(encoding="utf-8")) if PROGRESS.exists() else {"stages": {}}
    p["stages"][stage] = {"done": time.strftime("%Y-%m-%d %H:%M:%S"), **kw}
    p["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    PROGRESS.write_text(json.dumps(p, indent=1, default=str), encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_topology() -> LV.Topology:
    dev = pd.read_csv(DEVICES)
    dev["pair"] = dev["pair"].where(dev["pair"].notna(), None)
    return LV.Topology(dev, pd.read_parquet(TRUTH))


def gis_path(rate: float) -> Path:
    return GIS_DIR / f"lv_gis_v2_err{int(round(rate * 1000)):03d}.csv"


def engine_inputs(rate: float):
    gis = pd.read_csv(gis_path(rate))
    return LO.Grid.from_tables(gis, pd.read_csv(DEVICES))


# ------------------------------------------------------------------------------------------------------------------
def stage_topology(args) -> None:
    s = LV.load_settings()
    topo = LV.build_topology(settings=s)
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    want = {m["dt"]: tuple(m["choice_rule"]["pillars"]) for m in gate["mapping"]}
    got = {d: tuple(g.pillar_type.iloc[0] for _, g in topo.devices[topo.devices.dt == d].groupby("pillar", sort=True))
           for d in want}
    if got != want:
        raise SystemExit(f"pillar mapping differs from the gate: {got} vs {want}")
    OUT.mkdir(parents=True, exist_ok=True)
    GIS_DIR.mkdir(parents=True, exist_ok=True)
    topo.truth.to_parquet(TRUTH, index=False)
    topo.devices.to_csv(DEVICES, index=False)
    draws = LV.gis_draws(len(topo.truth), s)
    for rate in s["sweeps"]["gis_error"]["grid"]:
        LV.gis_table(topo, rate, draws).to_csv(gis_path(rate), index=False)
    LV.gis_table(topo, s["sweeps"]["gis_error"]["nominal"], draws).to_csv(GIS_NOMINAL, index=False)
    c = topo.circuits
    per_c = topo.truth.groupby("circuit").size()
    progress("topology", circuits=len(c), incomers=len(topo.incomers), households=len(topo.truth),
             households_per_circuit={"min": int(per_c.min()), "median": float(per_c.median()), "max": int(per_c.max())},
             sha256={"truth": sha(TRUTH), "devices": sha(DEVICES), "gis_nominal": sha(GIS_NOMINAL)})
    print("topology written:", len(c), "circuits,", len(topo.incomers), "incomers")


def stage_events(args) -> None:
    s = LV.load_settings()
    topo = load_topology()
    if SPLIT.exists() and not args.force:
        raise SystemExit("split exists; it is frozen (use --force only before any engine run)")
    ev = LV.draw_events(topo, s)
    ev.to_parquet(EVENTS, index=False)
    sp = LV.make_split(ev, topo, s)
    head = ("# Phase 3 tune/test split, by event (stratified by class x DT of the nominal location; feeder events keep\n"
            "# config/fault_split.yaml).  Drawn and committed before any engine run.  lv_event ids of lv_events.parquet.\n")
    SPLIT.write_text(head + yaml.safe_dump({"stream": s["streams"]["split"], "events_sha256": sha(EVENTS), **sp},
                                           default_flow_style=None, width=120), encoding="utf-8")
    progress("events", n_events=len(ev), by_class=ev.cls.value_counts().to_dict(), n_tune=len(sp["tune"]),
             n_test=len(sp["test"]), sha256={"events": sha(EVENTS), "split": sha(SPLIT)})
    print("events:", ev.cls.value_counts().to_dict(), "tune", len(sp["tune"]), "test", len(sp["test"]))


# ------------------------------------------------------------------------------------------------------------------
# Members
# ------------------------------------------------------------------------------------------------------------------

def nominal_settings():
    s = LV.load_settings()
    ev_p, link, _ = CM.nominal_params()
    return {"event": LV.nominal_member(s), "params": ev_p, "link": link,
            "dt_lg_loss": s["sweeps"]["dt_last_gasp_loss"]["nominal"], "offline": s["sweeps"]["offline"]["nominal"],
            "gis": s["sweeps"]["gis_error"]["nominal"], "call": {k: s["calls"][k]["nominal"]
                                                                for k in ("p_call", "mean_delay_s", "window_s")}}


def members() -> list:
    """Pre-registered one-at-a-time members around the nominal (name, overrides)."""
    s = LV.load_settings()
    a = CM.load_settings()
    sw = s["sweeps"]
    out = [("nominal", {})]
    for v in a["link"]["loss_prob"]["grid"]:
        if v != a["link"]["loss_prob"]["nominal"]:
            out.append((f"loss_{v}", {"link": {"loss_prob": v}}))
            out.append((f"loss_{v}_attempts3", {"link": {"loss_prob": v, "attempts": 3}}))
    for v in a["link"]["delay_s"]["grid"]:
        if v != a["link"]["delay_s"]["nominal"]:
            out.append((f"delay_{v:g}s", {"link": {"delay_s": v}}))
    for v in a["power_fail_detection_s"]["grid"]:
        if v != a["power_fail_detection_s"]["nominal"]:
            out.append((f"detection_{v:g}s", {"params": {"power_fail_detection_s": v}}))
    for v in sw["dt_last_gasp_loss"]["grid"]:
        if v != sw["dt_last_gasp_loss"]["nominal"]:
            out.append((f"dt_lg_loss_{v}", {"dt_lg_loss": v}))
    for v in sw["offline"]["grid"]:
        if v != sw["offline"]["nominal"]:
            out.append((f"offline_{v}", {"offline": v}))
    for v in sw["gis_error"]["grid"]:
        if v != sw["gis_error"]["nominal"]:
            out.append((f"gis_{v}", {"gis": v}))
    for v in sw["p_upstream"]["grid"]:
        out.append((f"p_upstream_{v}", {"event": {"p_upstream": v}}))
    for v in sw["p_upstream_equal"]["grid"]:
        if v != sw["p_upstream_equal"]["nominal"]:
            out.append((f"p_upstream_equal_{v}", {"event": {"p_upstream_equal": v}}))
    for v in sw["p_no_operation"]["grid"]:
        if v != sw["p_no_operation"]["nominal"]:
            out.append((f"p_no_operation_{v}", {"event": {"p_no_operation": v}}))
    for v in sw["fault_mix"]["grid"]:
        if list(v) != list(sw["fault_mix"]["nominal"]):
            out.append((f"fault_mix_{'_'.join(f'{x:g}' for x in v)}", {"event": {"fault_mix": tuple(v)}}))
    for v in sw["p_busbar"]["grid"]:
        if v != sw["p_busbar"]["nominal"]:
            out.append((f"p_busbar_{v}", {"event": {"p_busbar": v}}))
    for v in sw["p_overlap"]["grid"]:
        if v != sw["p_overlap"]["nominal"]:
            out.append((f"p_overlap_{v}", {"event": {"p_overlap": v}}))
    for v in sw["p_partial"]["grid"]:
        if v != sw["p_partial"]["nominal"]:
            out.append((f"p_partial_{v}", {"event": {"p_partial": v}}))
    return out


def apply(nom: dict, over: dict) -> dict:
    m = dict(nom)
    for k, v in over.items():
        if k == "event":
            m["event"] = replace(nom["event"], **v)
        elif k == "params":
            m["params"] = replace(nom["params"], **v)
        elif k == "link":
            m["link"] = replace(nom["link"], **v)
        else:
            m[k] = v
    return m


_MASKS: dict = {}


def offline_mask(kind, n: int) -> np.ndarray:
    if kind not in _MASKS:
        _MASKS[kind] = LV.real_offline_mask() if kind == "real" else LV.synthetic_offline_mask(n, float(kind))
    return _MASKS[kind]


def realise_half(ev, topo, m: dict, ids) -> tuple:
    """True outages (all events) and the stream of the events in ``ids`` for member ``m``."""
    outs = LV.realise(ev, topo, m["event"])
    half = outs[outs.lv_event.isin(set(ids))].reset_index(drop=True)
    t0 = pd.Timestamp("2024-01-01")
    st = LV.build_stream(half, topo, offline_mask(m["offline"], len(topo.truth)), t0, m["params"], m["link"],
                         m["dt_lg_loss"])
    return half, st


# ------------------------------------------------------------------------------------------------------------------
def score_engine(half, topo, incs, which="push") -> pd.DataFrame:
    return EV.lv_match(half, topo, incs, which)


def stage_tune(args) -> None:
    if PARAMS.exists() and not args.force:
        raise SystemExit("frozen settings exist")
    topo = load_topology()
    ev = pd.read_parquet(EVENTS)
    sp = yaml.safe_load(SPLIT.read_text(encoding="utf-8"))
    nom = nominal_settings()
    half, st = realise_half(ev, topo, nom, sp["tune"])
    grid = engine_inputs(nom["gis"])
    det = nom["params"].power_fail_detection_s
    rows, best = [], None
    t_start = time.time()
    for w in GRID["window_s"]:
        for tf, tp, nm in itertools.product(GRID["theta_full"], GRID["theta_part"], GRID["n_min"]):
            p = LO.LocParams(w, tf, tp, nm, True)
            first = LO.run(st.pushes, st.logs, st.reach, st.t0, grid, replace(p, use_groups=False), det, with_log=False)
            groups = LO.learn_groups(first)
            incs = LO.run(st.pushes, st.logs, st.reach, st.t0, grid, p, det, LO.groups_by_index(groups, grid),
                          with_log=False)
            sc = score_engine(half, topo, incs)
            lvp = sc[(sc.cls == "lv") & sc.kind.isin(["circuit", "incomer"])]
            acc = float(lvp.ok_phase.mean())
            rows.append({**asdict(p), "primary_tune": acc, "n": int(len(lvp)), "n_groups": sum(len(g) for g in groups.values())})
            if best is None or acc > best[0] + 1e-12:
                best = (acc, p, groups)
        print(f"W={w:g}: best so far {best[0]:.4f} {best[1]}  ({time.time() - t_start:.0f} s)", flush=True)
    acc, p, groups = best
    dev_names = {k: v for k, v in groups.items()}
    meter_ids = topo.truth.meter_id.to_numpy()
    GROUPS.write_text(json.dumps({c: [[str(meter_ids[r]) for r in g] for g in gl] for c, gl in dev_names.items()},
                                 indent=0), encoding="utf-8")
    PARAMS.write_text(
        "# Phase 3 location engine settings, FROZEN (tuned on the tune half only, nominal member; grid and objective in\n"
        "# results/final/phase3/preregistration.md).  Phase groups learned from tune-half incidents only.\n"
        + yaml.safe_dump({"params": asdict(p), "tuned_on": "tune half (split.yaml), nominal member, GIS error "
                          f"{nom['gis']}", "objective": "primary accuracy on tune-half LV-protection outages; ties: "
                          "smaller window, then grid order", "primary_tune": acc,
                          "phase_groups": str(GROUPS.relative_to(ROOT)).replace("\\", "/"),
                          "phase_groups_sha256": sha(GROUPS)}, sort_keys=False), encoding="utf-8")
    TUNING.write_text(json.dumps({"grid": GRID, "rows": rows, "best": {**asdict(p), "primary_tune": acc},
                                  "n_tune_outages": int(len(half)), "pushes": int(len(st.pushes))}, indent=0),
                      encoding="utf-8")
    progress("tune", best={**asdict(p), "primary_tune": acc}, seconds=round(time.time() - t_start),
             sha256={"params": sha(PARAMS), "groups": sha(GROUPS)})
    print("frozen:", p, "tune primary", acc)


# ------------------------------------------------------------------------------------------------------------------
def frozen() -> tuple:
    f = yaml.safe_load(PARAMS.read_text(encoding="utf-8"))
    p = LO.LocParams(**f["params"])
    meter_row = {m: i for i, m in enumerate(pd.read_parquet(TRUTH, columns=["meter_id"]).meter_id)}
    g = json.loads(GROUPS.read_text(encoding="utf-8"))
    groups = {c: [np.array(sorted(meter_row[m] for m in gl), int) for gl in v] for c, v in g.items()}
    return p, groups


def stage_test(args) -> None:
    if RESULTS.exists() and not args.force:
        raise SystemExit("the test half was already opened")
    p, groups_named = frozen()
    topo = load_topology()
    ev = pd.read_parquet(EVENTS)
    sp = yaml.safe_load(SPLIT.read_text(encoding="utf-8"))
    test_ids = sp["test"]
    nom = nominal_settings()
    rng = np.random.default_rng(20261201)
    res = {"frozen": asdict(p), "members": {}}
    t_start = time.time()
    for name, over in members():
        m = apply(nom, over)
        half, st = realise_half(ev, topo, m, test_ids)
        grid = engine_inputs(m["gis"])
        groups = LO.groups_by_index(groups_named, grid)
        det = m["params"].power_fail_detection_s
        incs = LO.run(st.pushes, st.logs, st.reach, st.t0, grid, p, det, groups)
        push = EV.lv_match(half, topo, incs, "push")
        log = EV.lv_match(half, topo, incs, "log")
        calls = LV.build_calls(half, topo, nom["call"]["p_call"], nom["call"]["mean_delay_s"])
        cb = EV.lv_match(half, topo, LO.call_baseline(calls, grid, nom["call"]["window_s"]), "push")
        dtb = EV.lv_dt_baseline(half, topo)
        r = {"engine": EV.lv_summary(push, test_ids, rng), "engine_log_confirmed": EV.lv_summary(log, test_ids, rng),
             "call_baseline": EV.lv_summary(cb, test_ids, rng), "dt_baseline": EV.lv_summary(dtb, test_ids, rng),
             "time_vs_calls_circuit": EV.lv_paired_time(push, cb, test_ids, rng, "ok_circuit"),
             "engine_vs_calls_accuracy_circuit": _paired_acc(push, cb, "ok_circuit", rng),
             "engine_vs_calls_accuracy_primary": _paired_acc(push, cb, "ok_phase", rng),
             "false_incident_ops": push.attrs["n_unmatched_ops"], "predicted_ops": push.attrs["n_predicted_ops"],
             "pushes_generated": st.n_push_generated, "pushes_lost": st.n_push_lost,
             "non_operations": int((~half.operated).sum()), "outages": int(half.operated.sum())}
        if name == "nominal":
            half.to_parquet(OUTAGES_TEST, index=False)
            push.to_parquet(OUT / "test_scores_nominal_engine.parquet", index=False)
            cb.to_parquet(OUT / "test_scores_nominal_calls.parquet", index=False)
            # ablation: phase-group learning off
            inc0 = LO.run(st.pushes, st.logs, st.reach, st.t0, grid, replace(p, use_groups=False), det, None)
            abl = EV.lv_match(half, topo, inc0, "push")
            r["ablation_no_groups"] = EV.lv_summary(abl, test_ids, rng)
            r["groups_vs_no_groups_primary"] = _paired_acc(push, abl, "ok_phase", rng)
            # descriptive W curve (frozen settings otherwise)
            r["w_curve"] = {}
            for w in GRID["window_s"]:
                iw = LO.run(st.pushes, st.logs, st.reach, st.t0, grid, replace(p, window_s=w), det, groups, with_log=False)
                sw = EV.lv_summary(EV.lv_match(half, topo, iw, "push"), test_ids, rng)
                r["w_curve"][f"{w:g}"] = {k: sw.get(k) for k in ("primary_accuracy", "time_to_locate_s_correct")}
            # call baseline across its own sweeps (nominal event member)
            s = LV.load_settings()["calls"]
            r["call_sweeps"] = {}
            for k in ("p_call", "mean_delay_s", "window_s"):
                for v in s[k]["grid"]:
                    if v == s[k]["nominal"]:
                        continue
                    cp = {**nom["call"], k: v}
                    c2 = LV.build_calls(half, topo, cp["p_call"], cp["mean_delay_s"])
                    cb2 = EV.lv_match(half, topo, LO.call_baseline(c2, grid, cp["window_s"]), "push")
                    r["call_sweeps"][f"{k}_{v:g}"] = {"summary": EV.lv_summary(cb2, test_ids, rng),
                                                      "time_vs_engine": EV.lv_paired_time(push, cb2, test_ids, rng)}
        res["members"][name] = r
        e = r["engine"].get("primary_accuracy", {})
        print(f"{name:32s} primary {e.get('p', float('nan')):.3f} [{e.get('lo', float('nan')):.3f}, "
              f"{e.get('hi', float('nan')):.3f}] n={e.get('n')}  ({time.time() - t_start:.0f} s)", flush=True)
        RESULTS.with_suffix(".partial.json").write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
    RESULTS.write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
    RESULTS.with_suffix(".partial.json").unlink(missing_ok=True)
    progress("test", members=len(res["members"]), seconds=round(time.time() - t_start), sha256={"results": sha(RESULTS)})


def _paired_acc(a: pd.DataFrame, b: pd.DataFrame, col: str, rng) -> dict:
    m = a.merge(b, on=["lv_event", "part"], suffixes=("_a", "_b"))
    m = m[(m.cls_a == "lv") & m.kind_a.isin(["circuit", "incomer"])]
    return EV.paired_accuracy_bootstrap(m[f"{col}_a"].to_numpy(bool), m[f"{col}_b"].to_numpy(bool), rng)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["topology", "events", "tune", "test"])
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    {"topology": stage_topology, "events": stage_events, "tune": stage_tune, "test": stage_test}[a.stage](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
