"""E1 (paper revision, reviewer comment 5): normal switching against the frozen v2 fault engine.

Plan: results/final/revision/paper_revision_plan.md section 4, E1.  Dataset v2 only; every input path
and parameter file is passed explicitly (guardrail G1); outputs only under results/revision/e1/ (G2).

    python scripts/revision_e1.py draw      # pre-registration: the switching set + split (design.json, switching_events.csv)
    python scripts/revision_e1.py smoke     # development check on a separate stream (never scored)
    python scripts/revision_e1.py build     # bursts of the drawn set -> validated documents (Layer 1/2 code paths)
    python scripts/revision_e1.py score     # scoring, once, after the design commit (tag revision-e1-cp1)

Model: src/revision/switching.py.  Rules R1-R3: src/revision/fault_rules.py.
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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

OUT = ROOT / "results" / "revision" / "e1"
YEAR_V2 = ROOT / "results" / "year_2024_v2"
FAULT_EVENTS_V2 = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
PARAMS_V2 = ROOT / "config" / "layer3_params_v2.yaml"
RELAY_YAML = ROOT / "config" / "relay.yaml"
SPLIT_YAML = ROOT / "config" / "fault_split.yaml"
FAULT_DOCS_V2 = ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz"
F2 = ROOT / "results" / "layer3_v2" / "fault" / "summary.json"
LV_DEVICES = ROOT / "config" / "lv_devices_v2.csv"
EVENTS_CSV = OUT / "switching_events.csv"
DESIGN_JSON = OUT / "design.json"
RECORDS = OUT / "switching_records.npz"
DOCS = OUT / "switching_bursts.jsonl.gz"
MARKER = OUT / "scored.json"
STEP = pd.Timedelta(minutes=15)


def _v2(*paths: Path) -> None:
    """G1: every dataset-dependent input is a v2 path."""
    for p in paths:
        s = p.as_posix()
        assert "_v2" in s, f"not a v2 path: {s}"


def _json(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=_json), encoding="utf-8")


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def fault_labels():
    from src.analytics import evaluate as V
    _v2(FAULT_EVENTS_V2)
    return V.load_labels(FAULT_EVENTS_V2)


# --------------------------------------------------------------------------------------------------
# draw
# --------------------------------------------------------------------------------------------------

RULES_TEXT = {
    "R1": "a current rise counts only at the feeder-head meter (DT-meter current_rise dropped)",
    "R2": "a burst whose 50 pre-trigger samples are all below 5 % of V_ref on every phase is an energisation "
          "(restoration), not a fault detection; primary = burst level (plan text); secondary R2e = every merged "
          "event containing such a burst is a restoration event",
    "R3": "a merged event with no IS 17036 dip/interruption at any member and no head current rise is a "
          "power-quality event, not a fault",
    "code": "src/revision/fault_rules.py (wrapper; fault_engine.py unchanged)",
}

SCORING_TEXT = {
    "frozen_engine_all_windows": "fault_engine.run_batch with config/layer3_params_v2.yaml and config/relay.yaml on "
                                 "all 300 switching windows; a window has a false alarm if at least one engine event "
                                 "onset lies in its window (evaluate.match_onsets); per type, sub-type and half, "
                                 "Wilson 95 % intervals (evaluate.wilson)",
    "rho_separation": "max over phases of the feeder-head rho of every switching window against 2.327 (smallest "
                      "head rho of the no-dip v2 test faults, F2 addendum_g.rho_margin.min_head_rho_no_dip_faults) "
                      "and rho* = 2.0; DT-meter rho reported likewise",
    "rules_switching": "engine + R1-R3 on the switching test half (primary) and the tune half (reported); "
                       "windows with at least one remaining fault event; also R2e",
    "rules_faults": "engine + R1-R3 (and R2e) on faults_test + quiet_test of config/fault_split.yaml, stored v2 "
                    "documents results/layer3_v2/fault/batch/bursts.jsonl.gz, v2 labels; detection, type and zone "
                    "with evaluate.detection_metrics / type_metrics / zone_metrics against the frozen 100 / 90 / 91; "
                    "the frozen engine is re-run on the same documents as a reproduction check",
    "split_use": "the tune half is not used to choose anything: rules and parameters are frozen at this commit",
}


def cmd_draw(args) -> int:
    from src.data_source import config
    from src.data_source.feeder_model import build_network
    from src.revision import switching as S
    if EVENTS_CSV.exists() and not args.force:
        print(f"{EVENTS_CSV} exists: the set is drawn once", file=sys.stderr)
        return 1
    net = build_network("B")
    names = list(net["dts"].name)
    circ = S.lv_circuits(LV_DEVICES)
    ev = S.draw_events(names, circ, fault_labels(), rng=config.rng(S.STREAM))
    OUT.mkdir(parents=True, exist_ok=True)
    ev.to_csv(EVENTS_CSV, index=False)
    write_json(DESIGN_JSON, {"stream": S.STREAM, "master_seed": config.MASTER_SEED, "first_id": S.FIRST_ID,
                             "n_per_type": S.N_PER_TYPE, "guard_s": S.GUARD_S, "design": S.DESIGN,
                             "rules": RULES_TEXT, "scoring": SCORING_TEXT,
                             "inputs": {"year_cache": YEAR_V2.relative_to(ROOT).as_posix(),
                                        "fault_events": FAULT_EVENTS_V2.relative_to(ROOT).as_posix(),
                                        "params": PARAMS_V2.relative_to(ROOT).as_posix(),
                                        "relay": RELAY_YAML.relative_to(ROOT).as_posix(),
                                        "split": SPLIT_YAML.relative_to(ROOT).as_posix(),
                                        "fault_docs": FAULT_DOCS_V2.relative_to(ROOT).as_posix(),
                                        "lv_devices": LV_DEVICES.relative_to(ROOT).as_posix()},
                             "counts": ev.groupby(["stype", "sub", "half"]).size().reset_index()
                             .to_dict(orient="records")})
    print(ev.groupby(["stype", "half"]).size())
    return 0


# --------------------------------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------------------------------

def build_records(events: pd.DataFrame) -> list[dict]:
    from src.data_source import faults as F
    from src.data_source.feeder_model import build_network
    from src.revision import switching as S
    _v2(YEAR_V2)
    net = build_network("B")
    cache = F.steps_from_cache(net, pd.to_datetime(events.step), cache=YEAR_V2)
    bursts, used = [], set()
    for ev in events.sort_values(["step", "offset_s"]).to_dict(orient="records"):
        step = pd.Timestamp(ev["step"])
        out = S.build_window(net, cache[step], ev)
        trig = step
        while trig in used:
            trig += STEP
        used.add(trig)
        t_start = step + pd.Timedelta(seconds=float(ev["offset_s"])) - pd.Timedelta(seconds=F.PRE_S)
        for lid, (v, i, vb) in out.items():
            bursts.append({"trigger": trig, "load_id": lid, "event_id": int(ev["event_id"]), "t_start": t_start,
                           "v": v, "i": i, "v_base_ln_v": vb, "phases": "abc"})
    return bursts


def to_docs(records_path: Path, docs_path: Path) -> int:
    from src.analytics import meters as M
    from src.data_source import meter_server as ms
    from src.offline_pipeline import run_stream
    _, bursts = run_stream(None, ms.load_event_file(records_path), M.physical_meters(), run_name="revision-e1")
    with gzip.open(docs_path, "wt", encoding="utf-8") as f:
        for d in bursts:
            f.write(json.dumps(d, separators=(",", ":")) + "\n")
    return len(bursts)


def cmd_build(args) -> int:
    from src.data_source import meter_server as ms
    t0 = time.perf_counter()
    ev = pd.read_csv(EVENTS_CSV, parse_dates=["step"])
    recs = build_records(ev)
    ms.save_event_file(RECORDS, recs)
    n = to_docs(RECORDS, DOCS)
    info = {"windows": int(len(ev)), "records": len(recs), "documents": n,
            "run_time_s": round(time.perf_counter() - t0, 1)}
    write_json(OUT / "build_info.json", info)
    print(json.dumps(info, indent=2))
    return 0 if n == len(recs) else 1


def cmd_smoke(args) -> int:
    """A separate stream ('switching.smoke/v2'), 2 windows per type: checks the build, the pipeline and the
    scoring code end to end.  Never scored or reported."""
    from src.data_source import config
    from src.data_source import meter_server as ms
    from src.data_source.feeder_model import build_network
    from src.revision import switching as S
    from src.analytics import fault_engine as E
    from src.revision import fault_rules as R
    net = build_network("B")
    old = S.N_PER_TYPE
    S.N_PER_TYPE = 2
    try:
        ev = S.draw_events(list(net["dts"].name), S.lv_circuits(LV_DEVICES), fault_labels(),
                           rng=config.rng("switching.smoke/v2"))
    finally:
        S.N_PER_TYPE = old
    ev["event_id"] = ev.event_id + 8000
    sm = OUT / "smoke"
    sm.mkdir(parents=True, exist_ok=True)
    recs = build_records(ev)
    ms.save_event_file(sm / "records.npz", recs)
    n = to_docs(sm / "records.npz", sm / "bursts.jsonl.gz")
    from src.analytics import evaluate as V
    docs = V.read_docs(sm / "bursts.jsonl.gz")
    params, relay = E.load_params(PARAMS_V2), E.load_relay(RELAY_YAML)
    lab = S.labels_frame(ev)
    events, an = E.run_batch(docs, params, relay)
    rr = R.run_batch_rules(docs, params, relay)
    print("smoke docs", n, "engine events", len(events), "rule faults", len(rr.faults), "pq", len(rr.pq_events),
          "restorations", len(rr.restorations))
    t = V.events_table(events, lab)
    print(t[["matched", "ftype", "head_detected", "meters"]].to_string())
    return 0


# --------------------------------------------------------------------------------------------------
# score
# --------------------------------------------------------------------------------------------------

def _windows_hit(events: list, labels: pd.DataFrame) -> dict:
    from src.analytics import evaluate as V
    t = V.events_table(events, labels)
    hit = t.matched.dropna().astype(int)
    return {"table": t, "windows": set(hit), "unmatched": int(t.matched.isna().sum())}


def _per_burst(an: list, labels: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """One row per (window, meter) analysis: detection signals and rho."""
    from src.analytics import evaluate as V
    from src.data_source import faults as F
    ids = V.match_onsets([a.t0_ms + F.N_PRE * F.SAMPLE_MS for a in an], labels)
    rows = []
    for a, e in zip(an, ids):
        rows.append({"event_id": e, "meter_id": a.meter_id, "role": a.role, f"{prefix}detected": a.detected,
                     f"{prefix}by": ",".join(a.by), "kind": a.kind,
                     "rho_max": float(np.nanmax(a.rho)) if np.isfinite(a.rho).any() else np.nan,
                     "u_min_pct": float(np.min(a.u_min_fault)), "u_pre_min_pct": float(np.min(a.u_pre))})
    return pd.DataFrame(rows)


def _rate_table(lab: pd.DataFrame, hit: set, by: str) -> dict:
    from src.analytics import evaluate as V
    out = {}
    for k, g in lab.groupby(by):
        out[str(k)] = V.wilson(len(set(g.index) & hit), len(g))
    return out


def score_switching(docs, lab, params, relay) -> tuple[dict, pd.DataFrame]:
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.revision import fault_rules as R
    res: dict = {}
    events, an = E.run_batch(docs, params, relay)
    w = _windows_hit(events, lab)
    t = w["table"]
    res["frozen_engine"] = {
        "windows": len(lab), "engine_events": int(len(t)), "events_outside_any_window": w["unmatched"],
        "false_alarm_windows_all": V.wilson(len(w["windows"]), len(lab)),
        "per_type": _rate_table(lab, w["windows"], "stype"),
        "per_type_sub": _rate_table(lab.assign(ts=lab.stype + "/" + lab["sub"]), w["windows"], "ts"),
        "per_type_half": _rate_table(lab.assign(th=lab.stype + "/" + lab.half), w["windows"], "th"),
        "events_per_window_max": int(t.matched.value_counts().max()) if len(t) else 0,
        "predicted_type_counts": {str(k): int(v) for k, v in t.ftype.fillna("undetermined").value_counts().items()},
        "head_detected_events": int(t.head_detected.sum()) if len(t) else 0,
    }
    pb = _per_burst(an, lab, "engine_")
    # which signals / meters raised the alarm per window
    det = pb[pb.engine_detected]
    sig = {}
    for stype, g in det.merge(lab[["stype"]], left_on="event_id", right_index=True).groupby("stype"):
        sig[stype] = {
            "windows_with_head_detection": int(g[g.role == "feeder_head"].event_id.nunique()),
            "windows_with_dt_detection": int(g[g.role == "dt"].event_id.nunique()),
            "windows_with_dt_current_rise": int(g[(g.role == "dt") & g.engine_by.str.contains("current_rise")]
                                                .event_id.nunique()),
            "windows_with_dt_is17036": int(g[(g.role == "dt") & g.engine_by.str.contains("is17036")].event_id.nunique()),
            "windows_with_swell_any_meter": int(g[g.engine_by.str.contains("swell")].event_id.nunique()),
            "windows_with_head_current_rise": int(g[(g.role == "feeder_head") & g.engine_by.str.contains("current_rise")]
                                                  .event_id.nunique()),
            "windows_with_head_is17036": int(g[(g.role == "feeder_head") & g.engine_by.str.contains("is17036")]
                                             .event_id.nunique()),
        }
    res["frozen_engine"]["signals"] = sig
    # rho separation
    rho_min_nodip = json.loads(F2.read_text(encoding="utf-8"))["addendum_g"]["rho_margin"]["min_head_rho_no_dip_faults"]
    head = pb[pb.role == "feeder_head"].merge(lab[["stype", "sub"]], left_on="event_id", right_index=True)
    dts = pb[pb.role == "dt"].merge(lab[["stype", "sub"]], left_on="event_id", right_index=True)
    rs = {}
    for stype in sorted(lab.stype.unique()):
        h = head[head.stype == stype].rho_max
        dmax = dts[dts.stype == stype].groupby("event_id").rho_max.max()
        hf = h[np.isfinite(h)]
        rs[stype] = {"head_rho_n_finite": int(len(hf)), "head_rho_n_undefined_i_pre_0": int((~np.isfinite(h)).sum()),
                     "head_rho_max": float(hf.max()) if len(hf) else None,
                     "head_rho_p50": float(hf.median()) if len(hf) else None,
                     "head_rho_above_rho_star": int((hf > params.rho_star).sum()),
                     "head_rho_at_or_above_2327": int((hf >= rho_min_nodip).sum()),
                     "dt_rho_max": float(dmax.max()) if dmax.notna().any() else None,
                     "dt_rho_above_rho_star_windows": int((dmax > params.rho_star).sum())}
    res["rho_separation"] = {"min_head_rho_no_dip_faults": rho_min_nodip,
                             "source": "results/layer3_v2/fault/summary.json addendum_g.rho_margin.min_head_rho_no_dip_faults",
                             "rho_star": params.rho_star, "per_type": rs}
    # engine + rules
    rules = {}
    for name, ev_level in (("R1_R3", False), ("R1_R3_R2e", True)):
        rr = R.run_batch_rules(docs, params, relay, r2_event_level=ev_level)
        wf = _windows_hit(rr.faults, lab)
        wp = _windows_hit(rr.pq_events, lab)
        rows = {}
        for half in ("test", "tune"):
            lh = lab[lab.half == half]
            hit = wf["windows"] & set(lh.index)
            rows[half] = {"false_alarm_windows": V.wilson(len(hit), len(lh)),
                          "per_type": _rate_table(lh, wf["windows"], "stype"),
                          "per_type_sub": _rate_table(lh.assign(ts=lh.stype + "/" + lh["sub"]), wf["windows"], "ts"),
                          "pq_event_windows": len(wp["windows"] & set(lh.index))}
        rows["restorations"] = len(rr.restorations)
        rows["fault_events_total"] = len(rr.faults)
        rows["fault_events_outside_any_window"] = wf["unmatched"]
        rules[name] = rows
        lab = lab.assign(**{f"alarm_{name}": lab.index.isin(wf["windows"])})
    res["rules"] = rules
    # per-window table
    hmax = head.set_index("event_id").rho_max.rename("head_rho")
    dmax = dts.groupby("event_id").rho_max.max().rename("dt_rho_max")
    dumin = dts.groupby("event_id").u_min_pct.min().rename("dt_u_min_pct")
    humin = head.set_index("event_id").u_min_pct.rename("head_u_min_pct")
    win = lab.assign(alarm_frozen=lab.index.isin(w["windows"])).join(hmax).join(dmax).join(dumin).join(humin)
    return res, win


def score_faults(params, relay) -> dict:
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.revision import fault_rules as R
    split = V.load_split(SPLIT_YAML)
    labels = fault_labels()
    ft, qt = split["faults_test"], split["quiet_test"]
    docs = V.select_docs(V.read_docs(FAULT_DOCS_V2), ft + qt)
    f2 = json.loads(F2.read_text(encoding="utf-8"))
    out = {"documents": len(docs),
           "frozen_reference": {"recall": f2["detection"]["recall"], "type_4class": f2["type"]["accuracy_4class"],
                                "zone": f2["zone"]["accuracy"],
                                "quiet": f2["detection"]["quiet_windows_with_alarm"],
                                "source": "results/layer3_v2/fault/summary.json detection.recall, "
                                          "type.accuracy_4class, zone.accuracy, detection.quiet_windows_with_alarm"}}

    def metrics(events, an=None):
        ev = V.events_table(events, labels)
        det = V.detection_metrics(ev, labels, ft, qt)
        first = V.first_alert(ev, ft)
        m = {"recall": det["recall"], "precision": det["precision"], "false_positives": det["false_positives"],
             "quiet_windows_with_alarm": det["quiet_windows_with_alarm"],
             "faults_with_more_than_one_alert": det["faults_with_more_than_one_alert"],
             "type_4class": V.type_metrics(first, labels)["accuracy_4class"],
             "type_merged_two_phase": V.type_metrics(first, labels)["accuracy_merged_two_phase"],
             "zone": V.zone_metrics(first, labels)["accuracy"],
             "detected_ids": det["detected_ids"]}
        if an is not None:
            m["no_dip"] = V.no_dip_metrics(first, V.burst_facts(an, labels), labels, ft)
        return m, first

    ev0, an0 = E.run_batch(docs, params, relay)
    m0, first0 = metrics(ev0, an0)
    out["frozen_rerun"] = m0
    out["frozen_rerun_equals_reference"] = bool(
        m0["recall"]["k"] == f2["detection"]["recall"]["k"] and m0["type_4class"]["k"] == f2["type"]["accuracy_4class"]["k"]
        and m0["zone"]["k"] == f2["zone"]["accuracy"]["k"]
        and m0["quiet_windows_with_alarm"]["k"] == f2["detection"]["quiet_windows_with_alarm"]["k"])
    for name, ev_level in (("R1_R3", False), ("R1_R3_R2e", True)):
        rr = R.run_batch_rules(docs, params, relay, r2_event_level=ev_level)
        m, first = metrics(rr.faults, rr.analyses)
        j = first.join(first0[["ftype", "zone"]], rsuffix="_frozen", how="outer")
        m["changes_vs_frozen"] = {
            "lost_faults": sorted(set(m0["detected_ids"]) - set(m["detected_ids"])),
            "type_changed": [int(i) for i in j.index if str(j.at[i, "ftype"]) != str(j.at[i, "ftype_frozen"])],
            "zone_changed": [int(i) for i in j.index if str(j.at[i, "zone"]) != str(j.at[i, "zone_frozen"])],
            "pq_events": len(rr.pq_events), "restorations": len(rr.restorations),
            "pq_or_restoration_matching_a_fault": sorted({int(x) for x in V.events_table(
                rr.pq_events, labels).matched.dropna()} | ({int(x) for x in V.events_table(
                    [e for e in rr.restorations if hasattr(e, "members")], labels).matched.dropna()}
                    if any(hasattr(e, "members") for e in rr.restorations) else set()))}
        out[name] = m
    return out


def rho_svg(win: pd.DataFrame, rho_min: float, rho_star: float, path: Path) -> None:
    """Head rho of every switching window by type (log scale) against rho* and the smallest no-dip fault rho.
    Plain SVG (no plotting library in the venv); data = switching_windows_scored.csv column head_rho."""
    types = sorted(win.stype.unique())
    W, H, L, B, T = 720, 380, 70, 60, 30
    lo, hi = math.log10(0.8), math.log10(max(30.0, float(np.nanmax(win.head_rho)) * 1.2))
    y = lambda r: T + (H - T - B) * (1 - (math.log10(r) - lo) / (hi - lo))
    x0 = lambda k: L + (W - L - 20) * (k + 0.5) / len(types)
    el = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="11">',
          f'<rect width="{W}" height="{H}" fill="white"/>',
          f'<text x="{W / 2}" y="18" text-anchor="middle" font-size="12">E1: feeder-head rho of switching windows '
          f'(dataset v2, frozen engine)</text>']
    for r in (1, 2, 5, 10, 20, 50, 100):
        if lo <= math.log10(r) <= hi:
            el.append(f'<line x1="{L}" x2="{W - 20}" y1="{y(r):.1f}" y2="{y(r):.1f}" stroke="#e5e5e5"/>')
            el.append(f'<text x="{L - 6}" y="{y(r) + 4:.1f}" text-anchor="end">{r}</text>')
    el.append(f'<text x="16" y="{(H - B + T) / 2}" transform="rotate(-90 16 {(H - B + T) / 2})" '
              f'text-anchor="middle">head rho, max phase (log)</text>')
    rng = np.random.default_rng(0)                           # horizontal jitter only
    for k, t in enumerate(types):
        h = win[win.stype == t].head_rho.to_numpy(float)
        n_undef = int((~np.isfinite(h)).sum())
        h = h[np.isfinite(h)]
        for r in h:
            el.append(f'<circle cx="{x0(k) + rng.uniform(-22, 22):.1f}" cy="{y(max(r, 0.8)):.1f}" r="2.6" '
                      f'fill="#2a5fa8" fill-opacity="0.65"/>')
        lab = t + (f" ({n_undef} undefined, i_pre = 0)" if n_undef else "")
        el.append(f'<text x="{x0(k):.1f}" y="{H - B + 18}" text-anchor="middle">{lab.split(" ")[0]}</text>')
        if n_undef:
            el.append(f'<text x="{x0(k):.1f}" y="{H - B + 32}" text-anchor="middle" font-size="9">{n_undef} with '
                      f'i_pre = 0</text>')
    for r, c, d, txt in ((rho_star, "#333333", "5,4", f"rho* = {rho_star:g}"),
                         (rho_min, "#b03030", "", f"smallest head rho of the no-dip faults = {rho_min:.3f}")):
        el.append(f'<line x1="{L}" x2="{W - 20}" y1="{y(r):.1f}" y2="{y(r):.1f}" stroke="{c}" stroke-dasharray="{d}"/>')
        el.append(f'<text x="{W - 24}" y="{y(r) - 4:.1f}" text-anchor="end" fill="{c}">{txt}</text>')
    el.append("</svg>")
    path.write_text("\n".join(el), encoding="utf-8")


def cmd_plot(args) -> int:
    win = pd.read_csv(OUT / "switching_windows_scored.csv")
    sc = json.loads((OUT / "scores.json").read_text(encoding="utf-8"))
    rs = sc["switching"]["rho_separation"]
    rho_svg(win, rs["min_head_rho_no_dip_faults"], rs["rho_star"], OUT / "rho_separation.svg")
    return 0


def cmd_score(args) -> int:
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.revision import switching as S
    if MARKER.exists() and not args.again:
        print(f"already scored ({MARKER}); scoring runs once", file=sys.stderr)
        return 1
    rel = [EVENTS_CSV, DESIGN_JSON, ROOT / "src" / "revision" / "fault_rules.py",
           ROOT / "src" / "revision" / "switching.py", Path(__file__)]
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *[str(p) for p in rel]], cwd=ROOT,
                           capture_output=True, text=True).stdout.strip()
    if dirty:
        print(f"design files not committed:\n{dirty}", file=sys.stderr)
        return 1
    _v2(PARAMS_V2, FAULT_DOCS_V2, F2)
    prev = json.loads(MARKER.read_text(encoding="utf-8")) if MARKER.exists() else None
    if args.correction and not args.again:
        print("--correction needs --again", file=sys.stderr)
        return 1
    write_json(MARKER, {"scored_utc": pd.Timestamp.now(tz="UTC").isoformat(), "head": _git("rev-parse", "HEAD"),
                        "correction": args.correction, "previous_attempt": prev})
    t0 = time.perf_counter()
    params, relay = E.load_params(PARAMS_V2), E.load_relay(RELAY_YAML)
    assert params.rho_star == 2.0, params            # v2 frozen value, not v1's 1.7
    ev = pd.read_csv(EVENTS_CSV, parse_dates=["step"])
    lab = S.labels_frame(ev)
    docs = V.read_docs(DOCS)
    sw, win = score_switching(docs, lab, params, relay)
    fl = score_faults(params, relay)
    win.reset_index().to_csv(OUT / "switching_windows_scored.csv", index=False)
    res = {"experiment": "E1", "dataset": "v2", "after_review": True, "params": params.__dict__,
           "relay": relay.__dict__, "switching": sw, "faults_test_half": fl,
           "run_time_s": round(time.perf_counter() - t0, 1), "head": _git("rev-parse", "HEAD")}
    write_json(OUT / "scores.json", res)
    print(json.dumps({"frozen": sw["frozen_engine"]["per_type"],
                      "rules_test": sw["rules"]["R1_R3"]["test"]["per_type"]}, indent=1, default=_json))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draw")
    d.add_argument("--force", action="store_true")
    sub.add_parser("smoke")
    sub.add_parser("build")
    sub.add_parser("plot")
    s = sub.add_parser("score")
    s.add_argument("--again", action="store_true", help="re-run after a crash (recorded in the report)")
    s.add_argument("--correction", default=None,
                   help="with --again: re-score after a bug fix in frozen code (reason recorded in scored.json)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    warnings.simplefilter("ignore")
    return {"draw": cmd_draw, "smoke": cmd_smoke, "build": cmd_build, "score": cmd_score, "plot": cmd_plot}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
