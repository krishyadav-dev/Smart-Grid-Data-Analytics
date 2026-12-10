"""Score the recorded live day against its truth, for the dashboard's replay scorecard.

The operations dashboard replays the Phase 5 live run of dataset v2 (one day, 2024-10-25) from the Layer 3 alert
file only (``results/final/phase5/live/alerts.jsonl``): incidents open from the engines' own alerts.  The dashboard
never reads truth (``src/dashboard_stub/INTERFACE.md`` rule 1 on the dataset-v2 branch).  This script is the
evaluation side: it reads the alerts and the demo's truth (``results/final/phase5/demo/scenario_<date>.json``) and
writes ``results/ops_replay/score_<date>.json``, which the dashboard shows after the replay - the same separation as
the stub's ``claims.json`` (figures computed from result files, never read from truth at run time).

What is scored, and what is not:

- HV faults: detected or not (an alert whose onset is within 2 s of a true fault time) and the alarm latency of the
  run.  Type and zone are shown as the engine reported them but **not scored**: the truth of these four faults (bus,
  type) is in ``results/faults_2024_v2/fault_events.parquet``, which is regenerable and not part of the recording.
  For type and zone the score file quotes the engine's tested accuracy on the dataset-v2 test half
  (``results/layer3_v2/fault/summary.json``).
- LV outages: located or not, device named correctly (circuit or incomer; for a one-phase outage the alert must be
  partial), dark meters, time to locate.  Feeder-wide LV alerts at a fault are matched to that fault (handed to the
  fault engine).  Every other LV alert with no true outage behind it is a false operation.  The tested figures come
  from ``results/final/phase3/test_results.json`` (nominal member).

PowerShell / shell::

    python scripts/score_replay.py                 # 2024-10-25
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALERTS = ROOT / "results" / "final" / "phase5" / "live" / "alerts.jsonl"
SCENARIO = ROOT / "results" / "final" / "phase5" / "demo" / "scenario_{date}.json"
FAULT_SUMMARY = ROOT / "results" / "layer3_v2" / "fault" / "summary.json"
LV_TEST = ROOT / "results" / "final" / "phase3" / "test_results.json"
OUT = ROOT / "results" / "ops_replay" / "score_{date}.json"
FAULT_MATCH_S = 2.0          # alert onset vs true fault time
FEEDER_LV_MATCH_S = 10.0     # feeder-wide LV alert vs fault onset


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_alerts(p: Path) -> list[dict]:
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:            # a half-written last line is ignored (INTERFACE.md section 5)
            continue
    return out


def ts(s: str) -> datetime:
    t = datetime.fromisoformat(str(s).replace(" ", "T"))
    return t.replace(tzinfo=None)


def wilson(k: dict) -> dict:
    return {"k": k["k"], "n": k["n"], "p": round(k["p"], 4), "lo": round(k["lo"], 3), "hi": round(k["hi"], 3)}


def score(date: str, alerts_p: Path, scenario_p: Path, fault_summary_p: Path, lv_test_p: Path) -> dict:
    alerts = read_alerts(alerts_p)
    truth = json.loads(scenario_p.read_text(encoding="utf-8"))
    faults_true = sorted(ts(t) for t in truth["faults"])

    by_id: dict[str, dict] = {}
    for a in alerts:
        by_id.setdefault(a["alert_id"], {})[a["stage"]] = a
    fault_alerts = [v for v in by_id.values() if any(x["kind"] == "fault" for x in v.values())]
    lv_alerts = [a for a in alerts if a["kind"] == "lv_outage"]

    faults = []
    used_lv = set()
    for t in faults_true:
        hit = None
        for v in fault_alerts:
            onset = ts((v.get("detected") or v.get("classified"))["t_sim"])
            if abs((onset - t).total_seconds()) <= FAULT_MATCH_S:
                hit = v
                break
        row = {"t_true": t.isoformat(sep=" ", timespec="seconds"), "detected": hit is not None}
        if hit:
            det, cls = hit.get("detected", {}), hit.get("classified", {})
            dd, cd = det.get("detail", {}), cls.get("detail", {})
            row.update({"alert_id": (det or cls)["alert_id"], "first_meter": dd.get("first_meter"),
                        "alarm_latency_s": round(dd["latency_ms"] / 1000, 2) if dd.get("latency_ms") is not None else None,
                        "engine_type": cd.get("ftype"), "engine_zone": cd.get("zone"),
                        "clearing_ms": cd.get("clearing_ms"), "i_head_max_a": cd.get("i_head_max_a")})
        for i, a in enumerate(lv_alerts):
            if a["detail"]["level"] == "feeder" and abs((ts(a["t_sim"]) - t).total_seconds()) <= FEEDER_LV_MATCH_S:
                row["feeder_lv_alert"] = {"n_last_gasp": a["detail"].get("n_last_gasp"),
                                          "n_dark_meters": a["detail"].get("n_dark_meters")}
                used_lv.add(i)
        faults.append(row)

    lv = []
    for o in truth["lv_outages"]:
        t0 = ts(o["t_start"])
        t1 = t0 + timedelta(seconds=o["duration_s"])
        partial_true = o["phases"] != "abc"
        hit, hit_i = None, None
        for i, a in enumerate(lv_alerts):
            if i in used_lv or a["detail"]["level"] == "feeder":
                continue
            if a["detail"]["device"] == o["device"] and t0 <= ts(a["t_sim"]) <= t1:
                hit, hit_i = a, i
                break
        row = {"t_start": t0.isoformat(sep=" ", timespec="seconds"), "device_true": o["device"], "kind": o["kind"],
               "one_phase": partial_true, "n_dark_true": o["n_dark"], "duration_s": o["duration_s"],
               "located": hit is not None}
        if hit is not None:
            used_lv.add(hit_i)
            d = hit["detail"]
            row.update({"device_alert": d["device"], "partial_alert": bool(d.get("partial")),
                        "n_dark_alert": d.get("n_dark_meters"), "time_to_locate_s": d.get("time_to_locate_s"),
                        "correct": d["device"] == o["device"] and bool(d.get("partial")) == partial_true})
        else:
            row["correct"] = False
        lv.append(row)

    false_ops = []
    for i, a in enumerate(lv_alerts):
        if i in used_lv:
            continue
        d = a["detail"]
        false_ops.append({"t": ts(a["t_sim"]).isoformat(sep=" ", timespec="seconds"), "level": d["level"],
                          "device": d.get("device"), "partial": bool(d.get("partial")),
                          "n_dark_meters": d.get("n_dark_meters"),
                          "why": "no true outage on this device; the GIS error (nominal 5 %) puts a dark meter of a "
                                 "neighbouring outage on this circuit" if d["level"] == "circuit" else
                                 "no true outage on this device"})

    fs = json.loads(fault_summary_p.read_text(encoding="utf-8"))
    lt = json.loads(lv_test_p.read_text(encoding="utf-8"))["members"]["nominal"]
    return {
        "date": date,
        "what": "Phase 5 live run of dataset v2 (feat/dataset-v2): one day replayed at 900x through the meter "
                "server, 5,824-meter consumer field, gateway, head-end, MQTT, listener and the Layer 3 live runner.",
        "summary": {
            "faults": len(faults), "faults_detected": sum(f["detected"] for f in faults),
            "lv_outages": len(lv), "lv_located": sum(r["located"] for r in lv),
            "lv_correct": sum(r["correct"] for r in lv), "false_operations": len(false_ops),
            "alarm_latency_s": [f.get("alarm_latency_s") for f in faults if f["detected"]],
        },
        "faults": faults,
        "lv_outages": lv,
        "false_operations": false_ops,
        "not_scored": "Fault type and zone of these four faults: their truth (bus, type) is in "
                      "results/faults_2024_v2/fault_events.parquet, regenerable and not part of the recording. "
                      "The tested accuracy below is the engine's result on the dataset-v2 test half.",
        "tested": {
            "fault": {"on": "dataset v2 test half: 100 faults, 100 quiet windows",
                      "detected": wilson(fs["detection"]["recall"]),
                      "quiet_windows_alarmed": wilson(fs["detection"]["quiet_windows_with_alarm"]),
                      "type_4class": wilson(fs["type"]["accuracy_4class"]),
                      "zone": wilson(fs["zone"]["accuracy"]),
                      "source": "results/layer3_v2/fault/summary.json"},
            "lv": {"on": "LV-overlay event set, test half, nominal sweep member",
                   "device_named": wilson(lt["engine"]["primary_accuracy"]),
                   "predicted_ops": lt["predicted_ops"], "false_ops": lt["false_incident_ops"],
                   "time_to_locate_s_median": lt["engine"]["time_to_locate_s_correct"]["median"],
                   "source": "results/final/phase3/test_results.json members/nominal"},
        },
        "inputs": {str(p.relative_to(ROOT)): sha256(p) for p in (alerts_p, scenario_p, fault_summary_p, lv_test_p)},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--date", default="2024-10-25")
    a = ap.parse_args(argv)
    out = Path(str(OUT).format(date=a.date))
    s = score(a.date, ALERTS, Path(str(SCENARIO).format(date=a.date)), FAULT_SUMMARY, LV_TEST)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(s, indent=1), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}: {json.dumps(s['summary'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
