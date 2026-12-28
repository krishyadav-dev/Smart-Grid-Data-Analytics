"""E1, after results, descriptive: where the alarms on switching windows begin, by model parameter.

Reads only E1's own outputs (switching_events.csv, switching_windows_scored.csv, the documents) and writes
results/revision/e1/descriptive.json.  Nothing here changes a rule, a parameter or a scored number.

    python scripts/revision_e1_describe.py              # descriptive.json
    python scripts/revision_e1_describe.py --headline   # results.json (headline numbers with file + key)
"""

from __future__ import annotations

import json
import math
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

OUT = ROOT / "results" / "revision" / "e1"


def _f(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else float(x)


def main() -> int:
    warnings.simplefilter("ignore")
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.revision import switching as S
    ev = pd.read_csv(OUT / "switching_events.csv").set_index("event_id")
    win = pd.read_csv(OUT / "switching_windows_scored.csv").set_index("event_id")
    w = win.join(ev[["dt", "cap", "op", "severity", "k01", "kw", "starter", "k_start", "pf_start", "overshoot_o",
                     "k_cap", "m", "share"]], how="left")
    params = E.load_params(ROOT / "config" / "layer3_params_v2.yaml")
    docs = V.read_docs(OUT / "switching_bursts.jsonl.gz")
    lab = S.labels_frame(ev.reset_index())
    rows = []
    for d in docs:
        a = E.analyse(E.burst_from_doc(d), params.rho_star)
        rows.append({"event_id": int(d["event_id"]), "meter_id": a.meter_id, "role": a.role, "by": ",".join(a.by),
                     "rho": float(np.nanmax(a.rho)) if np.isfinite(a.rho).any() else np.nan,
                     "u_pre_min": float(a.u_pre.min()), "u_min": float(a.u_min_fault.min())})
    an = pd.DataFrame(rows)
    out = {"label": "after results, descriptive"}
    # S1: inrush multiple at the first sample against the head rho and the alarm
    s1 = w[w.stype == "S1_inrush"].copy()
    rating = {n: r for n, r in zip(*_dts())}
    s1["inrush_first_x_rating"] = 25.0 * s1.severity
    s1["inrush_first_a_11kv"] = s1.inrush_first_x_rating * s1.dt.map(rating) / (math.sqrt(3) * 11.0)
    out["S1"] = {"windows": int(len(s1)), "frozen_alarms": int(s1.alarm_frozen.sum()),
                 "head_rho_min": _f(s1.head_rho.min()), "head_rho_max": _f(s1.head_rho.max()),
                 "first_sample_inrush_a_min": _f(s1.inrush_first_a_11kv.min()),
                 "first_sample_inrush_a_max": _f(s1.inrush_first_a_11kv.max()),
                 "head_rho_of_smallest_inrush": _f(s1.sort_values("inrush_first_a_11kv").head_rho.iloc[0]),
                 "dt_u_min_pct_range": [_f(s1.dt_u_min_pct.min()), _f(s1.dt_u_min_pct.max())],
                 "head_u_min_pct_range": [_f(s1.head_u_min_pct.min()), _f(s1.head_u_min_pct.max())]}
    # S2: alarms by starter and by motor size against DT rating
    s2 = w[w.stype == "S2_motor"].copy()
    s2["dt_rating_kva"] = s2.dt.map(rating)
    s2["start_kva"] = s2.k_start * s2.kw / 0.8                 # sqrt(3) V I_start with I_FL = P / (sqrt(3) V 0.8)
    s2_own = []
    for eid, r in s2.iterrows():
        mid = _meter_of(r["dt"])
        x = an[(an.event_id == eid) & (an.meter_id == mid)].iloc[0]
        s2_own.append({"event_id": int(eid), "dt": r["dt"], "starter": r.starter, "kw": r.kw, "k_start": r.k_start,
                       "dt_rho": x.rho, "dt_u_pre_min": x.u_pre_min, "dt_u_min": x.u_min,
                       "start_kva_over_dt_kva": r.start_kva / r.dt_rating_kva,
                       "alarm_frozen": bool(r.alarm_frozen), "alarm_R1_R3": bool(r.alarm_R1_R3), "half": r.half})
    s2o = pd.DataFrame(s2_own)
    no_alarm = s2o[~s2o.alarm_frozen]
    out["S2"] = {"windows": int(len(s2o)), "frozen_alarms": int(s2o.alarm_frozen.sum()),
                 "frozen_alarms_by_starter": s2o.groupby("starter").alarm_frozen.sum().astype(int).to_dict(),
                 "own_dt_rho_range": [_f(s2o.dt_rho.min()), _f(s2o.dt_rho.max())],
                 "largest_own_dt_rho_without_alarm": _f(no_alarm.dt_rho.max()) if len(no_alarm) else None,
                 "smallest_own_dt_rho_with_alarm": _f(s2o[s2o.alarm_frozen].dt_rho.min()),
                 "start_kva_over_dt_kva_without_alarm_max": _f(no_alarm.start_kva_over_dt_kva.max()) if len(no_alarm) else None,
                 "start_kva_over_dt_kva_with_alarm_min": _f(s2o[s2o.alarm_frozen].start_kva_over_dt_kva.min()),
                 "own_dt_u_pre_min_pct_range": [_f(s2o.dt_u_pre_min.min()), _f(s2o.dt_u_pre_min.max())],
                 "rules_alarms_all_halves": s2o[s2o.alarm_R1_R3][["event_id", "half", "dt", "starter", "kw",
                                                                    "k_start", "dt_u_pre_min", "dt_u_min"]]
                 .to_dict(orient="records"),
                 "rules_alarm_mechanism": "IS 17036 dip at the motor's own DT meter (R1 removes the current rise)"}
    # S3: energising alarms against k_cap and overshoot
    s3 = w[w.stype == "S3_capacitor"].copy()
    on = s3[s3.op == "on"]
    head3 = an[an.role == "feeder_head"].set_index("event_id")
    on = on.join(head3[["by"]].rename(columns={"by": "head_by"}))
    swell_ids = set(an[an.by.str.contains("swell")].event_id)
    on["swell"] = on.index.isin(swell_ids)
    on["head_rise"] = on.head_by.fillna("").str.contains("current_rise")
    per_cap = {}
    for cap, g in on.groupby("cap"):
        r = g[g.head_rise]
        nr = g[~g.head_rise]
        per_cap[cap] = {"energising_windows": int(len(g)), "frozen_alarms": int(g.alarm_frozen.sum()),
                        "head_current_rise": int(g.head_rise.sum()), "swell_windows": int(g.swell.sum()),
                        "smallest_k_cap_with_head_rise": _f(r.k_cap.min()) if len(r) else None,
                        "largest_k_cap_without_head_rise": _f(nr.k_cap.max()) if len(nr) else None,
                        "smallest_overshoot_with_swell": _f(g[g.swell].overshoot_o.min()) if g.swell.any() else None,
                        "largest_overshoot_without_swell": _f(g[~g.swell].overshoot_o.max()) if (~g.swell).any() else None,
                        "alarms_R1_R3": int(g.alarm_R1_R3.sum())}
    out["S3"] = {"de_energising_alarms": int(s3[s3.op == "off"].alarm_frozen.sum()),
                 "de_energising_windows": int((s3.op == "off").sum()), "energising": per_cap}
    # S4
    s4 = w[w.stype == "S4_cold_load"]
    out["S4"] = {"windows": int(len(s4)), "frozen_alarms": int(s4.alarm_frozen.sum()),
                 "head_u_min_pct_range": [_f(s4.head_u_min_pct.min()), _f(s4.head_u_min_pct.max())],
                 "mechanism": "every DT meter: dead pre-window -> IS 17036 interruption; head: i_pre = 0, no rise, "
                              "no dip"}
    # S5
    s5 = w[w.stype == "S5_step"]
    blk = s5[s5["sub"] == "block"]
    out["S5"] = {"tap_alarms": int(s5[s5["sub"] == "tap"].alarm_frozen.sum()),
                 "block_alarms": int(blk.alarm_frozen.sum()),
                 "block_alarm_windows": blk[blk.alarm_frozen][["dt", "share", "m", "dt_rho_max"]].reset_index()
                 .to_dict(orient="records"),
                 "block_dt_rho_range": [_f(blk.dt_rho_max.min()), _f(blk.dt_rho_max.max())]}
    # residual R1-R3 fault events on switching windows: is the feeder head part of them?
    from src.revision import fault_rules as R
    rr = R.run_batch_rules(docs, params, E.load_relay(ROOT / "config" / "relay.yaml"))
    t = V.events_table(rr.faults, lab).join(lab[["stype", "half"]], on="matched")
    out["rules_residual_events"] = {
        st: {"events": int(len(g)), "with_head_detection": int(g.head_detected.sum()),
             "head_by_current_rise_only": int(g.head_rise_only.sum()),
             "types": {str(k): int(v) for k, v in g.ftype.fillna("undetermined").value_counts().items()}}
        for st, g in t.groupby("stype")}
    (OUT / "descriptive.json").write_text(json.dumps(out, indent=2, default=lambda o: _f(o) if isinstance(
        o, (float, np.floating)) else (int(o) if isinstance(o, np.integer) else str(o))), encoding="utf-8")
    print(json.dumps(out, indent=1, default=str))
    return 0


def _dts():
    from src.data_source.feeder_model import build_network
    net = build_network("B")
    return list(net["dts"].name), [float(x) for x in net["dts"].rating_kva]


def _meter_of(load_id: str) -> str:
    from src.analytics import meters as M
    return next(m.meter_id for m in M.physical_meters() if m.load_id == load_id)




def headline() -> dict:
    """results/revision/e1/results.json: the headline numbers, each with its file and key in scores.json."""
    sc = json.loads((OUT / "scores.json").read_text(encoding="utf-8"))
    sw, fl = sc["switching"], sc["faults_test_half"]
    k = "results/revision/e1/scores.json"
    out = {"experiment": "E1", "dataset": "v2", "label": "after review; pre-registered at tag revision-e1-cp1; S3 capacitor-energising numbers and all totals are after results, correction (S3 units fix, tag revision-e1-cp-repair); cp2 values in results/revision/e1/cp2_before_s3_fix/results.json",
           "items": []}

    def add(name, val, key):
        out["items"].append({"name": name, "value": val, "source": f"{k} {key}"})
    add("frozen engine: switching windows with a false alarm, all types",
        sw["frozen_engine"]["false_alarm_windows_all"], "switching.frozen_engine.false_alarm_windows_all")
    for t, v in sw["frozen_engine"]["per_type"].items():
        add(f"frozen engine: false-alarm windows {t}", v, f"switching.frozen_engine.per_type.{t}")
    for t, v in sw["rules"]["R1_R3"]["test"]["per_type"].items():
        add(f"engine + R1-R3: false-alarm windows {t}, test half", v, f"switching.rules.R1_R3.test.per_type.{t}")
    add("engine + R1-R3: all types, test half", sw["rules"]["R1_R3"]["test"]["false_alarm_windows"],
        "switching.rules.R1_R3.test.false_alarm_windows")
    add("engine + R1-R3 with R2e (secondary): all types, test half",
        sw["rules"]["R1_R3_R2e"]["test"]["false_alarm_windows"], "switching.rules.R1_R3_R2e.test.false_alarm_windows")
    for t, v in sw["rho_separation"]["per_type"].items():
        add(f"head rho max {t}", v["head_rho_max"], f"switching.rho_separation.per_type.{t}.head_rho_max")
    add("fault test half, engine + R1-R3: recall", fl["R1_R3"]["recall"], "faults_test_half.R1_R3.recall")
    add("fault test half, engine + R1-R3: type 4-class", fl["R1_R3"]["type_4class"], "faults_test_half.R1_R3.type_4class")
    add("fault test half, engine + R1-R3: zone", fl["R1_R3"]["zone"], "faults_test_half.R1_R3.zone")
    add("quiet test windows with an alarm, engine + R1-R3", fl["R1_R3"]["quiet_windows_with_alarm"],
        "faults_test_half.R1_R3.quiet_windows_with_alarm")
    add("changes against the frozen engine on the fault test half", fl["R1_R3"]["changes_vs_frozen"],
        "faults_test_half.R1_R3.changes_vs_frozen")
    add("frozen engine re-run reproduces F2 (100/90/91, 0 quiet)", fl["frozen_rerun_equals_reference"],
        "faults_test_half.frozen_rerun_equals_reference")
    (OUT / "results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    if "--headline" in sys.argv:
        headline()
        sys.exit(0)
    sys.exit(main())
