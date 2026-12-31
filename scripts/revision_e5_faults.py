"""E5 faults: the frozen v2 fault engine on perturbed event records of the test half (paper revision).

    python scripts/revision_e5_faults.py design      # write results/revision/e5/preregistration.json
    python scripts/revision_e5_faults.py baseline    # unperturbed run: reproduction check only
    python scripts/revision_e5_faults.py run         # every pre-registered run, once (heavy: use the queue)
    python scripts/revision_e5_faults.py summarise   # breakpoints from runs.jsonl (no new runs)

Inputs are dataset v2 only and passed explicitly (plan G1): the full-precision records
``results/faults_2024_v2/event_records.npz``, labels ``results/faults_2024_v2/fault_events.parquet``,
split ``config/fault_split.yaml`` (faults_test + quiet_test), frozen parameters
``config/layer3_params_v2.yaml`` and ``config/relay.yaml``.  Each perturbed record goes through the
Layer 1/2 code path of ``run_layer3_fault.py docs`` (src/offline_pipeline.OfflinePipeline: register
encoding with its quantisation, gateway poller, listener validation), one record at a time so a listener
rejection (offline_pipeline.py:98-103 raises) drops and counts that record only.  Outputs go to
``results/revision/e5/faults/`` only; nothing under results/layer3_v2 is written.
"""

from __future__ import annotations

import argparse
import asyncio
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
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_e5_common as C  # noqa: E402

RECORDS = ROOT / "results" / "faults_2024_v2" / "event_records.npz"
LABELS = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
SPLIT = ROOT / "config" / "fault_split.yaml"
PARAMS = ROOT / "config" / "layer3_params_v2.yaml"
RELAY = ROOT / "config" / "relay.yaml"
FROZEN_SUMMARY = ROOT / "results" / "layer3_v2" / "fault" / "summary.json"
OUT = ROOT / "results" / "revision" / "e5"
FOUT = OUT / "faults"
PREREG = OUT / "preregistration.json"
RUNS = FOUT / "runs.jsonl"
MARKER = FOUT / "scored_once.json"
# Correction after the first summary (2026-12-28): evaluate.wilson returns hi = 0.9999999999999999 for
# 100/100, so 100/100 itself fell "outside" its own interval.  A float tolerance; no threshold changed.
TOL = 1e-9

for _p in (RECORDS, LABELS, PARAMS):
    assert "_v2" in _p.as_posix(), f"not a v2 input: {_p}"           # plan G1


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


def check_preregistered() -> str:
    """The committed pre-registration equals DESIGN; returns its commit."""
    if not PREREG.exists():
        raise SystemExit("no pre-registration: run 'design' and commit it first")
    if json.loads(PREREG.read_text(encoding="utf-8")) != json.loads(json.dumps(C.DESIGN, default=_json)):
        raise SystemExit("preregistration.json differs from revision_e5_common.DESIGN")
    rel = PREREG.relative_to(ROOT).as_posix()
    try:
        _git("ls-files", "--error-unmatch", rel)
    except subprocess.CalledProcessError:
        raise SystemExit(f"{rel} is not committed")
    for f in (rel, "scripts/revision_e5_common.py", "scripts/revision_e5_faults.py",
              "scripts/revision_e5_balances.py"):
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", f], cwd=ROOT).returncode != 0:
            raise SystemExit(f"{f} has uncommitted changes: commit the design first")
    return _git("log", "-1", "--format=%H", "--", rel)


# --------------------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------------------

def load_inputs():
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.analytics import meters as M
    from src.data_source import meter_server as ms
    split = V.load_split(SPLIT)
    ft, qt = split["faults_test"], split["quiet_test"]
    ids = set(ft) | set(qt)
    items = []
    for trig, recs in sorted(ms.load_event_file(RECORDS).items()):
        for lid, rec in recs:
            if int(rec.event_id) in ids:
                items.append({"trigger": trig, "load_id": lid, "rec": rec})
    phys = M.physical_meters()
    return {"items": items, "ft": ft, "qt": qt, "labels": V.load_labels(LABELS),
            "params": E.load_params(PARAMS), "relay": E.load_relay(RELAY), "phys": phys,
            "head_id": M.feeder_head().load_id, "dt_ids": [m.load_id for m in M.dt_meters()],
            "physical_ids": [m.load_id for m in phys]}


def build_docs(items: list[dict], phys, run_name: str) -> tuple[list[dict], int, int]:
    """(validated burst documents, records rejected by the listener, records sent).  Bus-virtual
    records are skipped as in run_stream (the pipeline holds physical meters only)."""
    from src.offline_pipeline import OfflinePipeline
    pipe = OfflinePipeline(phys, run_name)
    docs: list[dict] = []
    rejected = sent = 0

    async def go():
        nonlocal rejected, sent
        for it in sorted(items, key=lambda x: x["trigger"]):        # stable: list order within a trigger
            if it["load_id"] not in pipe.by_load:
                continue
            sent += 1
            try:
                docs.extend(await pipe.step(it["trigger"], {}, [(it["load_id"], it["rec"])]))
            except RuntimeError:
                rejected += 1
    asyncio.run(go())
    return docs, rejected, sent


def score(docs: list[dict], inp: dict) -> dict:
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    labels, ft, qt = inp["labels"], inp["ft"], inp["qt"]
    events, an = E.run_batch(docs, inp["params"], inp["relay"])
    ev = V.events_table(events, labels)
    first = V.first_alert(ev, ft)
    det = V.detection_metrics(ev, labels, ft, qt)
    typ = V.type_metrics(first, labels)
    zon = V.zone_metrics(first, labels)
    nod = V.no_dip_metrics(first, V.burst_facts(an, labels), labels, ft)
    lab = labels.loc[first.index]
    return {
        "counts": {"detected": det["recall"]["k"], "quiet_windows_with_alarm": det["quiet_windows_with_alarm"]["k"],
                   "false_positive_alerts": det["false_positives"], "faults_split": det["faults_with_more_than_one_alert"],
                   "type_correct": typ["accuracy_4class"]["k"], "zone_correct": zon["accuracy"]["k"],
                   "no_dip_detected": nod["detected"]["k"], "no_dip_faults": nod["no_dip_faults"],
                   "alerts": det["alerts"], "n_detected": len(first)},
        "wilson": {"recall": det["recall"], "quiet_windows_with_alarm": det["quiet_windows_with_alarm"],
                   "type_4class": typ["accuracy_4class"], "zone": zon["accuracy"], "no_dip": nod["detected"]},
        "type_undetermined": int(first.ftype.isna().sum()),
        "zone_error_direction": zon["error_direction"],
        "missed_fault_ids": sorted(set(ft) - set(first.index.astype(int))),
        "wrong_type_ids": sorted(int(i) for i in first.index[(first.ftype.fillna("undetermined") != lab.ftype)]),
        "wrong_zone_ids": sorted(int(i) for i in first.index[first.zone != lab.zone]),
        "quiet_alarm_ids": sorted(int(x) for x in set(ev.matched.dropna().astype(int)) & set(qt)),
    }, ev


def one_run(inp: dict, sweep: str, level, li: int, si: int) -> tuple[dict, pd.DataFrame]:
    t0 = time.perf_counter()
    if sweep == "baseline":
        items = inp["items"]
    else:
        items = C.perturb(inp["items"], sweep, level, li, si, inp["head_id"], inp["dt_ids"], inp["physical_ids"])
    docs, rej, sent = build_docs(items, inp["phys"], f"e5-{sweep}-{li}-{si}")
    res, ev = score(docs, inp)
    res["counts"]["rejected_documents"] = rej
    rec = {"sweep": sweep, "level": level, "level_index": li, "seed_index": si, "records_sent": sent,
           "documents": len(docs), **res, "run_s": round(time.perf_counter() - t0, 1)}
    if sweep == "jitter" or sweep == "combined":
        js = [it.get("jitter_ms", 0) for it in items]
        rec["jitter_ms_drawn"] = {"min": int(min(js)), "max": int(max(js))}
    ev = ev.assign(sweep=sweep, level=float(level) if level is not None else np.nan, seed_index=si)
    return rec, ev


# --------------------------------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------------------------------

def cmd_design(args) -> int:
    write_json(PREREG, C.DESIGN)
    print(f"wrote {PREREG.relative_to(ROOT)}; commit it before 'run'")
    return 0


def _reproduction_ok(rec: dict) -> dict:
    fz = json.loads(FROZEN_SUMMARY.read_text(encoding="utf-8"))
    want = {"detected": fz["detection"]["recall"]["k"], "quiet_windows_with_alarm": fz["detection"]["quiet_windows_with_alarm"]["k"],
            "false_positive_alerts": fz["detection"]["false_positives"],
            "faults_split": fz["detection"]["faults_with_more_than_one_alert"],
            "type_correct": fz["type"]["accuracy_4class"]["k"], "zone_correct": fz["zone"]["accuracy"]["k"],
            "no_dip_detected": fz["no_dip"]["detected"]["k"], "documents": fz["half"]["documents"]}
    got = {k: rec["counts"].get(k, rec.get(k)) for k in want}
    got["documents"] = rec["documents"]
    return {"frozen_summary": FROZEN_SUMMARY.relative_to(ROOT).as_posix(), "expected": want, "got": got,
            "equal": got == want}


def _docs_equal_to_frozen(docs: list[dict]) -> dict:
    """Sample values of the rebuilt unperturbed documents against the stored validated documents."""
    p = ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz"
    if not p.exists():
        return {"checked": False, "reason": f"{p.relative_to(ROOT)} absent"}
    with gzip.open(p, "rt", encoding="utf-8") as f:
        stored = [json.loads(x) for x in f]
    key = lambda d: (int(d["event_id"]), d["meter_id"])  # noqa: E731
    sd = {key(d): d["samples"] for d in stored}
    diff = sum(1 for d in docs if sd.get(key(d)) != d["samples"])
    return {"checked": True, "documents": len(docs), "samples_differ": diff, "equal": diff == 0}


def cmd_baseline(args) -> int:
    inp = load_inputs()
    rec, _ = one_run(inp, "baseline", None, 0, 0)
    docs, _, _ = build_docs(inp["items"], inp["phys"], "e5-baseline-check")
    rec["reproduction"] = _reproduction_ok(rec)
    rec["documents_vs_stored"] = _docs_equal_to_frozen(docs)
    write_json(FOUT / "baseline_check.json", rec)
    print(json.dumps({"reproduction": rec["reproduction"], "docs": rec["documents_vs_stored"],
                      "run_s": rec["run_s"]}, indent=2, default=_json))
    return 0 if rec["reproduction"]["equal"] else 1


def planned_runs() -> list[tuple[str, object, int, int]]:
    runs = [("baseline", None, 0, 0)]
    for sweep, s in C.FAULT_SWEEPS.items():
        for li, lv in enumerate(s["levels"]):
            seeds = (0,) if sweep == "missing_head" else C.SEEDS
            runs += [(sweep, lv, li, si) for si in seeds]
    return runs


def cmd_run(args) -> int:
    commit = check_preregistered()
    if MARKER.exists() and not args.resume:
        raise SystemExit(f"{MARKER.relative_to(ROOT)} exists: the perturbed runs were already scored once")
    done = set()
    if RUNS.exists() and args.resume:
        for line in RUNS.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done.add((r["sweep"], r["level_index"], r["seed_index"]))
    elif RUNS.exists():
        raise SystemExit(f"{RUNS.relative_to(ROOT)} exists; use --resume to continue an interrupted run")
    if not MARKER.exists():
        write_json(MARKER, {"opened_at": pd.Timestamp.now(tz="UTC").isoformat(), "preregistration_commit": commit,
                            "head": _git("rev-parse", "HEAD")})
    inp = load_inputs()
    FOUT.mkdir(parents=True, exist_ok=True)
    evs = []
    t0 = time.perf_counter()
    for sweep, lv, li, si in planned_runs():
        if (sweep, li, si) in done:
            continue
        rec, ev = one_run(inp, sweep, lv, li, si)
        with RUNS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=_json) + "\n")
        evs.append(ev)
        logging.info("%s level %s seed %d: %s (%.1f s)", sweep, lv, si, rec["counts"], rec["run_s"])
    if evs:
        pd.concat(evs, ignore_index=True).to_parquet(FOUT / f"events_{int(time.time())}.parquet", index=False)
    logging.info("all runs in %.0f s", time.perf_counter() - t0)
    return cmd_summarise(args)


def _first_change(base: int, by_level: list[tuple[object, list[int]]]):
    for lv, ks in by_level:
        if any(k != base for k in ks):
            return lv
    return None


def cmd_summarise(args) -> int:
    from src.analytics import evaluate as V
    runs = [json.loads(x) for x in RUNS.read_text(encoding="utf-8").splitlines()]
    base = next(r for r in runs if r["sweep"] == "baseline")
    n = {"detected": 100, "quiet_windows_with_alarm": 100, "no_dip_detected": base["counts"]["no_dip_faults"]}
    out = {"label": "E5 faults: frozen v2 engine on perturbed test-half records (after review; design "
                    "pre-registered in results/revision/e5/preregistration.json)",
           "baseline": base["counts"], "baseline_wilson": base["wilson"], "sweeps": {}, "breakpoints": {}}
    for sweep, s in C.FAULT_SWEEPS.items():
        levels = []
        for li, lv in enumerate(s["levels"]):
            rs = sorted((r for r in runs if r["sweep"] == sweep and r["level_index"] == li),
                        key=lambda r: r["seed_index"])
            if not rs:
                continue
            per = {}
            for m in C.FAULT_METRICS:
                ks = [r["counts"][m] for r in rs]
                per[m] = {"per_seed": ks, "min": min(ks), "median": float(np.median(ks)), "max": max(ks)}
            for m, nn in (("type_correct", None), ("zone_correct", None)):
                per[m]["n_detected_per_seed"] = [r["counts"]["n_detected"] for r in rs]
            per["wilson_per_seed"] = {
                "recall": [r["wilson"]["recall"] for r in rs],
                "quiet_windows_with_alarm": [r["wilson"]["quiet_windows_with_alarm"] for r in rs],
                "type_4class": [r["wilson"]["type_4class"] for r in rs],
                "zone": [r["wilson"]["zone"] for r in rs]}
            per["type_undetermined_per_seed"] = [r["type_undetermined"] for r in rs]
            per["documents_per_seed"] = [r["documents"] for r in rs]
            levels.append({"level": lv, "seeds": len(rs), "metrics": per})
        out["sweeps"][sweep] = {"unit": s["unit"], "levels": levels}
        bp = {}
        for m in C.FAULT_METRICS:
            series = [(L["level"], L["metrics"][m]["per_seed"]) for L in levels]
            bp[m] = {"first_change": _first_change(base["counts"][m], series)}
        # median outside the baseline Wilson interval (proportions over a fixed n of 100 or 11)
        for m, wkey in (("detected", "recall"), ("quiet_windows_with_alarm", "quiet_windows_with_alarm")):
            w = base["wilson"][wkey]
            bp[m]["median_outside_baseline_interval"] = next(
                (L["level"] for L in levels if not (w["lo"] - TOL <= L["metrics"][m]["median"] / n[m] <= w["hi"] + TOL)), None)
        for m, wkey in (("type_correct", "type_4class"), ("zone_correct", "zone")):
            w = base["wilson"][wkey]
            bp[m]["median_outside_baseline_interval"] = next(
                (L["level"] for L in levels
                 if not (w["lo"] - TOL <= float(np.median([k / max(d, 1) for k, d in zip(
                     L["metrics"][m]["per_seed"], L["metrics"][m]["n_detected_per_seed"])])) <= w["hi"] + TOL)), None)
        out["breakpoints"][sweep] = bp
    out["n_runs"] = len(runs)
    out["run_s_total"] = round(sum(r["run_s"] for r in runs), 1)
    out["wilson_function"] = "src/analytics/evaluate.wilson (z 1.96)"
    _ = V
    write_json(FOUT / "summary.json", out)
    print(json.dumps(out["breakpoints"], indent=1, default=_json))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("design").set_defaults(fn=cmd_design)
    sub.add_parser("baseline").set_defaults(fn=cmd_baseline)
    r = sub.add_parser("run")
    r.add_argument("--resume", action="store_true", help="continue an interrupted run (same design)")
    r.set_defaults(fn=cmd_run)
    sub.add_parser("summarise").set_defaults(fn=cmd_summarise)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for name in ("src.data_source", "pandapower", "sg", "src.ingestion"):
        logging.getLogger(name).setLevel(logging.WARNING)
    warnings.simplefilter("ignore", FutureWarning)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
