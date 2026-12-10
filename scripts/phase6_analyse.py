"""Phase 6 Part A analysis: per-hop latency, completeness and alert matching of the end-to-end week.

Reads what ``scripts/run_week_phase6.py`` collected (``results/final/phase6/live/``: ``run.json``, ``alerts.jsonl``,
``tap.jsonl.gz``, ``cpu.csv``, ``logs/``) and the scenario truth of the week (``results/final/phase6/week/scenario_*.json``,
used only here, to match alerts to the events that caused them).  Writes ``results/final/phase6/week_results.json``.
Nothing is tuned and no engine is re-run except the batch fault engine on the week's own burst documents, for the
live-equals-batch check (as ``scripts/run_layer3_live.py`` did).

    venv\\Scripts\\python scripts\\phase6_analyse.py [--start 2024-03-11] [--live-dir results/final/phase6/live]
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

PH = ROOT / "results" / "final" / "phase6"
STORM_MIN_GROUP = 1000          # a push group (same bit, same meter clock) of at least this many meters = feeder-wide


def pct(x, scale: float = 1.0) -> dict:
    x = np.asarray([v for v in x if v is not None and np.isfinite(v)], float) * scale
    if not len(x):
        return {"n": 0}
    return {"n": int(len(x)), "p50": float(np.percentile(x, 50)), "p95": float(np.percentile(x, 95)),
            "p99": float(np.percentile(x, 99)), "max": float(x.max()), "mean": float(x.mean())}


def utc_s(col: pd.Series) -> pd.Series:
    """ISO strings -> epoch seconds (float); NaN where missing."""
    t = pd.to_datetime(col, utc=True, errors="coerce", format="ISO8601")
    return (t - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds()


def load_tap(path: Path) -> dict[str, pd.DataFrame]:
    rows: dict[str, list] = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            rows.setdefault(r["k"], []).append(r)
    return {k: pd.DataFrame(v) for k, v in rows.items()}


def meter_write_times(log: str, meter_of_load: dict) -> dict:
    """{(meter_id, event_id): epoch s} from the meter server's 'event N written to <load_id>' lines (local time)."""
    out = {}
    for m in re.finditer(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3}) INFO [\w.]+: event (\d+) written to (\S+)", log, re.M):
        t = pd.Timestamp(m.group(1)).tz_localize("Asia/Kolkata").tz_convert("UTC").timestamp() + int(m.group(2)) / 1000
        mid = meter_of_load.get(m.group(4))
        if mid:
            out[(mid, int(m.group(3)))] = t
    return out


def hop_table(df: pd.DataFrame, spec: dict, scale: float = 1000.0) -> dict:
    """spec: name -> (later column, earlier column); values in seconds -> ms."""
    return {name: pct((df[a] - df[b]).to_numpy(), scale) for name, (a, b) in spec.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default=None, help="scenario tag (default: run.json week start)")
    ap.add_argument("--live-dir", default=str(PH / "live"))
    ap.add_argument("--out", default=str(PH / "week_results.json"))
    ap.add_argument("--skip-expected-ami", action="store_true", help="skip rebuilding the AMI event set (slow)")
    args = ap.parse_args(argv)
    live = Path(args.live_dir)
    run = json.loads((live / "run.json").read_text(encoding="utf-8"))
    tag = args.start or run["week"][0]
    scen = json.loads((PH / "week" / f"scenario_{tag}.json").read_text(encoding="utf-8"))
    w0 = pd.Timestamp(run["week"][0])
    w1 = pd.Timestamp(run["week"][1]) + pd.Timedelta(days=1)
    faults = [pd.Timestamp(t) for t in scen["faults"] if w0 <= pd.Timestamp(t) < w1]
    quiet = [pd.Timestamp(t) for t in scen["quiet_windows"] if w0 <= pd.Timestamp(t) < w1]
    lv_truth = [o for o in scen["lv_outages"] if w0 <= pd.Timestamp(o["t_start"]) < w1]
    tap = load_tap(live / "tap.jsonl.gz")
    from src.ingestion.config import load_meters
    gw_meters = load_meters().meters                 # the gateway polls every configured meter point (14 + 9 bus_virtual)
    meter_of_load = {m.load_id: m.meter_id for m in gw_meters}
    n_meters = len(gw_meters)
    steps = run["steps"]
    res: dict = {"week": run["week"], "speed": run["speed"], "wall_s": run["wall_s"], "timed_out": run["timed_out"],
                 "scenario": {"faults": len(faults), "quiet_windows": len(quiet), "lv_outages": len(lv_truth)}}

    # ------------------------------------------------------------------ completeness
    counts = {k: int(len(v)) for k, v in tap.items()}
    val, vev = tap.get("validated", pd.DataFrame()), tap.get("validated_event", pd.DataFrame())
    exp_tel = steps * n_meters
    uniq_tel = len(set(zip(val.m, val.ts))) if len(val) else 0
    fl = Counter(f for x in val.fl.dropna() for f in x) if len(val) else Counter()
    exp_bursts = (len(faults) + len(quiet)) * n_meters
    uniq_ev = len(set(zip(vev.m, vev.ev))) if len(vev) else 0
    dlq = tap.get("dlq", pd.DataFrame())
    dlq_reasons = Counter(d["reason"] for d in dlq.doc) if len(dlq) else Counter()
    stats = run["listener_stats"]
    comp = {"tap_message_counts": counts,
            "telemetry": {"expected": exp_tel, "raw_on_broker": counts.get("telemetry", 0),
                          "validated": counts.get("validated", 0), "validated_unique": uniq_tel,
                          "duplicates": counts.get("validated", 0) - uniq_tel, "flags": dict(fl)},
            "bursts": {"expected": exp_bursts, "raw_on_broker": counts.get("event", 0),
                       "validated": counts.get("validated_event", 0), "validated_unique": uniq_ev},
            "dlq": {"messages": counts.get("dlq", 0), "reasons": dict(dlq_reasons)},
            "listener_stats": {k: stats.get(k) for k in ("received", "accepted", "rejected", "dlq_published", "steps",
                                                         "rejects", "flags", "hub", "events")},
            "listener_ami_stats": {k: (stats.get("ami") or {}).get(k) for k in
                                   ("received", "accepted", "rejected", "dlq_published", "flags")},
            "gateway_status_last": (tap["gateway_status"].doc.iloc[-1] if "gateway_status" in tap else None)}
    gw_log = (live / "logs" / "gateway.log").read_text(errors="replace") if (live / "logs" / "gateway.log").exists() else ""
    comp["gateway_log"] = {"missed_event_lines": gw_log.count("missed"), "publish_buffer_full": gw_log.count("buffer full")}
    ami_raw = {k: counts.get(f"ami_{k}", 0) for k in ("profile", "daily", "event", "eventlog")}
    ami_val = {k: counts.get(f"validated_ami_{k}", 0) for k in ("profile", "daily", "event", "eventlog")}
    comp["ami"] = {"raw_on_broker": ami_raw, "validated": ami_val,
                   "raw_total": sum(ami_raw.values()), "validated_total": sum(ami_val.values())}
    n_days = int((w1 - w0).days)
    comp["ami"]["expected_by_schedule"] = {"profile": n_days * 24 * 13, "daily_per_day_x_groups": 13 * n_days}
    if not args.skip_expected_ami:
        from types import SimpleNamespace as NS
        sys.path.insert(0, str(ROOT / "scripts"))
        import run_ami_field as RF
        a = NS(cache=str(RF.C.V2_CACHE), start=str(w0.date()), end=str((w1 - pd.Timedelta(days=1)).date()),
               faults=str(RF.FAULTS), outage_duration=1800.0,
               outages_file=str(PH / "week" / f"outages_{tag}.json"), pf_detect=None, fb_delay=None, v_persist=None,
               over_pct=None, low_pct=None, link_delay=None, loss=None, attempts=None)
        fleet, ev = RF.build(a)
        by_day = Counter(fleet.day_of(p.t_rtc) for p in ev.pushes)
        comp["ami"]["expected_pushes"] = {"generated": int(ev.n_push_generated), "delivered": len(ev.pushes),
                                          "lost": int(ev.n_push_lost), "by_day": {int(k): v for k, v in sorted(by_day.items())}}
        comp["ami"]["meters_with_log_entries"] = len(ev.log)
        # the head-end reads each meter's new log entries once a simulated day: one eventlog document per (meter, day)
        md = {(m, fleet.day_of(e.t)) for m, es in ev.log.items() for e in es}
        comp["ami"]["expected_eventlog_reads_meter_days"] = len(md)
    res["completeness"] = comp

    # ------------------------------------------------------------------ hops: physical meters
    hops: dict = {}
    if len(val):
        v = val.copy()
        for c in ("poll", "pub", "ing_recv"):
            v[c] = utc_s(v[c])
        v["tap"] = v.t
        hops["telemetry"] = hop_table(v, {"gateway_poll_to_publish": ("pub", "poll"),
                                          "broker_to_listener": ("ing_recv", "pub"),
                                          "listener_to_validated_topic": ("tap", "ing_recv"),
                                          "total_poll_to_validated_topic": ("tap", "poll")})
    write_t = {}
    if (live / "logs" / "meter.log").exists():
        write_t = meter_write_times((live / "logs" / "meter.log").read_text(errors="replace"), meter_of_load)
    if len(vev):
        e = vev.copy()
        for c in ("poll", "pub", "ing_recv"):
            e[c] = utc_s(e[c])
        e["tap"] = e.t
        e["written"] = [write_t.get((m, int(i))) for m, i in zip(e.m, e.ev)]
        h = hop_table(e, {"gateway_poll_to_publish": ("pub", "poll"), "broker_to_listener": ("ing_recv", "pub"),
                          "listener_to_validated_topic": ("tap", "ing_recv"),
                          "total_poll_to_validated_topic": ("tap", "poll")})
        h["meter_write_to_poll"] = pct((e.poll - e.written).to_numpy(), 1000.0)
        h["meter_write_to_validated_topic"] = pct((e.tap - e.written).to_numpy(), 1000.0)
        hops["bursts"] = h
    # ------------------------------------------------------------------ hops: consumer meters
    vp = tap.get("validated_ami_event", pd.DataFrame())
    push_groups = pd.DataFrame()
    if len(vp):
        p = vp.copy()
        for c in ("field", "hes", "pub", "ing_recv", "rtc"):
            p[c] = utc_s(p[c])
        p["tap"] = p.t
        p["lg"] = p.bits.apply(lambda b: 85 in (b or []))
        p["fb"] = p.bits.apply(lambda b: 86 in (b or []))
        p["kind"] = np.where(p.lg, "last_gasp", np.where(p.fb, "first_breath", "other"))
        size = p.groupby(["kind", "rtc"]).m.transform("size")
        p["group_size"] = size
        p["class"] = np.where(size >= STORM_MIN_GROUP, "storm (feeder-wide)", "normal (LV outage)")
        spec = {"field_to_hes": ("hes", "field"), "hes_receive_to_publish": ("pub", "hes"),
                "broker_to_listener": ("ing_recv", "pub"), "listener_to_validated_topic": ("tap", "ing_recv"),
                "total_field_to_validated_topic": ("tap", "field")}
        hops["pushes"] = {}
        for cls, g in p.groupby("class"):
            hops["pushes"][cls] = {"n": int(len(g)), **hop_table(g, spec)}
            for kind, gg in g.groupby("kind"):
                hops["pushes"][cls][f"total_{kind}"] = pct((gg.tap - gg.field).to_numpy(), 1000.0)
        push_groups = p
    for kind in ("profile", "daily"):
        d = tap.get(f"validated_ami_{kind}", pd.DataFrame())
        if len(d):
            d = d.copy()
            for c in ("rd", "pub", "ing_recv"):
                d[c] = utc_s(d[c])
            d["tap"] = d.t
            hops[f"ami_{kind}_bulk"] = {"n": int(len(d)), **hop_table(d, {
                "hes_read_to_publish": ("pub", "rd"), "broker_to_listener": ("ing_recv", "pub"),
                "listener_to_validated_topic": ("tap", "ing_recv"), "total_read_to_validated_topic": ("tap", "rd")}),
                "mean_size_kB": float(d.n.mean() / 1000)}
    res["hops"] = hops

    # ------------------------------------------------------------------ alerts, matched to the scenario
    alerts = [json.loads(l) for l in (live / "alerts.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    t_alert = {}
    for a in alerts:
        t_alert[(a["alert_id"], a["stage"])] = pd.Timestamp(a["t_alert_utc"]).timestamp()
    first_seen = run["probe"]["first_seen"]
    stub_lag = {}
    for (aid, stage), t in t_alert.items():
        fs = first_seen.get(f"{aid}|{stage}")
        if fs is not None:
            stub_lag[(aid, stage)] = fs - t
    res["alerts"] = {"total": len(alerts), "by_kind_stage": dict(Counter(f"{a['kind']}/{a['stage']}" for a in alerts))}
    # -- faults
    fe = pd.read_parquet(ROOT / "results" / "faults_2024_v2" / "fault_events.parquet")
    fe["fault_time"] = pd.to_datetime(fe.fault_time)
    fe = fe[fe.fault_time.between(w0, w1, inclusive="left")]
    ev_of_time = {pd.Timestamp(r.fault_time): int(r.event_id) for r in fe.itertuples() if r.kind == "fault"}
    fa = [a for a in alerts if a["kind"] == "fault"]
    det = {a["alert_id"]: a for a in fa if a["stage"] == "detected"}
    cls = {a["alert_id"]: a for a in fa if a["stage"] == "classified"}
    ft_rows, used = [], set()
    for ft in faults:
        best, bd = None, 60.0
        for aid, a in det.items():
            d = abs((pd.Timestamp(a["t_sim"]).tz_localize(None) - ft).total_seconds())
            if aid not in used and d < bd:
                best, bd = aid, d
        row = {"fault_time": str(ft), "event_id": ev_of_time.get(ft), "alert_id": best, "onset_offset_s": bd if best else None}
        if best:
            used.add(best)
            d_, c_ = det[best], cls.get(best)
            row.update(first_meter=d_["detail"]["first_meter"], classified=bool(c_),
                       ftype=(c_ or {}).get("detail", {}).get("ftype"), zone=(c_ or {}).get("detail", {}).get("zone"))
            # chain: meter write -> ... -> alert -> stub
            fm, evid = d_["detail"]["first_meter"], ev_of_time.get(ft)
            vrow = vev[(vev.m == fm) & (vev.ev == evid)] if len(vev) else pd.DataFrame()
            if len(vrow):
                r_ = vrow.iloc[0]
                poll, pub, ing = (utc_s(pd.Series([r_[c]])).iloc[0] for c in ("poll", "pub", "ing_recv"))
                wr = write_t.get((fm, evid))
                ta = t_alert[(best, "detected")]
                row["chain_ms"] = {
                    "meter_write_to_poll": None if wr is None else (poll - wr) * 1e3,
                    "gateway_poll_to_publish": (pub - poll) * 1e3, "broker_to_listener": (ing - pub) * 1e3,
                    "listener_to_validated_topic": (r_["t"] - ing) * 1e3,
                    "validated_topic_to_alert": (ta - r_["t"]) * 1e3,
                    "alert_to_stub_feed": None if (best, "detected") not in stub_lag else stub_lag[(best, "detected")] * 1e3,
                    "total_meter_write_to_alert": None if wr is None else (ta - wr) * 1e3,
                    "total_poll_to_alert": (ta - poll) * 1e3}
            if c_:
                # the classified alert's t_sim is the event's own onset (the alert id carries the FIRST alarm's onset,
                # which differs from it when a later-onset meter raises the first alarm): the key for live = batch
                row["event_onset_ms"] = int(pd.Timestamp(c_["t_sim"]).value // 1_000_000)
                row["classified_after_detected_s"] = t_alert[(best, "classified")] - t_alert[(best, "detected")]
                row["classified_stub_lag_ms"] = (stub_lag.get((best, "classified")) or np.nan) * 1e3
        ft_rows.append(row)
    unmatched_f = [a for aid, a in det.items() if aid not in used]
    # live equals batch (type, zone) for the week's faults
    eq = {"compared": 0, "equal": 0, "differences": []}
    try:
        from src.analytics import evaluate as V
        from src.analytics import fault_engine as E
        docs = V.read_docs(ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz")
        ids = [r["event_id"] for r in ft_rows if r["event_id"] is not None] + \
              [int(r.event_id) for r in fe.itertuples() if r.kind == "quiet"]
        be, _x = E.run_batch(V.select_docs(docs, ids), E.load_params(ROOT / "config" / "layer3_params_v2.yaml"))
        bt = {e_.onset_ms: e_.record() for e_ in be}
        for r in ft_rows:
            if not r["alert_id"]:
                continue
            # Phase 6 final checkpoint fix (2026-12-10): match the batch event on the classified alert's event onset, not
            # on the alert id (first alarm's onset), which gave a false 10/11 on event 39 (live SLG/A = batch SLG/A)
            ms_ = r.get("event_onset_ms")
            rec = bt.get(ms_)
            eq["compared"] += 1
            if rec is not None and rec["ftype"] == r["ftype"] and rec["zone"] == r["zone"]:
                eq["equal"] += 1
            else:
                eq["differences"].append({"alert_id": r["alert_id"], "live": [r["ftype"], r["zone"]],
                                          "batch": None if rec is None else [rec["ftype"], rec["zone"]]})
        eq["batch_events_on_week_docs"] = len(be)
    except Exception as exc:  # noqa: BLE001
        eq["error"] = f"{type(exc).__name__}: {exc}"
    res["faults"] = {"scenario": len(faults), "alerted": len(used), "missed": [r["fault_time"] for r in ft_rows if not r["alert_id"]],
                     "alerts_without_fault": [a["alert_id"] for a in unmatched_f],
                     "alerts_in_quiet_windows": [a["alert_id"] for a in unmatched_f
                                                 if any(abs((pd.Timestamp(a["t_sim"]).tz_localize(None) - q).total_seconds()) < 60 for q in quiet)],
                     "rows": ft_rows, "live_equals_batch": eq,
                     "alert_chain_ms": {k: pct([r["chain_ms"][k] for r in ft_rows if r.get("chain_ms") and r["chain_ms"].get(k) is not None])
                                        for k in ("meter_write_to_poll", "gateway_poll_to_publish", "broker_to_listener",
                                                  "listener_to_validated_topic", "validated_topic_to_alert", "alert_to_stub_feed",
                                                  "total_poll_to_alert", "total_meter_write_to_alert")},
                     "classified_after_detected_s": pct([r.get("classified_after_detected_s") for r in ft_rows])}
    # -- LV outages
    la = [a for a in alerts if a["kind"] == "lv_outage"]
    for a in la:
        a["_t"] = pd.Timestamp(a["t_sim"]).tz_localize(None)
        a["_ta"] = t_alert[(a["alert_id"], a["stage"])]
    # feeder-class alerts vs faults (clear time + detection lies within ~minutes of the fault)
    feeder_alerts = [a for a in la if a["detail"]["level"] == "feeder"]
    f_matched = 0
    f_used = set()
    for ft in faults:
        c = [a for a in feeder_alerts if a["alert_id"] not in f_used and 0 <= (a["_t"] - ft).total_seconds() < 600]
        if c:
            f_used.add(c[0]["alert_id"])
            f_matched += 1
    other = [a for a in la if a["detail"]["level"] != "feeder"]
    rows, used_a = [], set()
    for o in lv_truth:
        t0 = pd.Timestamp(o["t_start"])
        cand = [a for a in other if a["alert_id"] not in used_a and abs((a["_t"] - t0).total_seconds()) < 900]
        exact = [a for a in cand if a["detail"]["device"] == o["device"]]
        same_dt = [a for a in cand if o["dt"] in a["detail"]["dts"]]
        pick = (exact or same_dt or [None])[0]
        if o["kind"] == "incomer" and not exact:
            dt_a = [a for a in cand if a["detail"]["level"] == "dt" and a["detail"]["device"].startswith(o["dt"])]
            pick = pick or (dt_a[0] if dt_a else None)
        r = {"truth": o, "alert": None}
        if pick:
            used_a.add(pick["alert_id"])
            d = pick["detail"]
            r["alert"] = {"alert_id": pick["alert_id"], "level": d["level"], "device": d["device"], "partial": d["partial"],
                          "n_dark": d["n_dark_meters"], "coverage": d["coverage"]}
            r["device_correct"] = bool(d["device"] == o["device"] and bool(d["partial"]) == bool(o["partial"]))
            r["level_class_correct"] = bool(d["level"] == ("incomer" if o["kind"] == "incomer" else "circuit"))
        rows.append(r)
    extra = [a for a in other if a["alert_id"] not in used_a]
    res["lv_outages"] = {"scenario": len(lv_truth), "feeder_class_alerts": len(feeder_alerts),
                         "feeder_alerts_matched_to_faults": f_matched,
                         "feeder_alerts_unmatched": len(feeder_alerts) - f_matched,
                         "scenario_outages_alerted": sum(1 for r in rows if r["alert"]),
                         "device_named_correctly": sum(1 for r in rows if r.get("device_correct")),
                         "missed": [r["truth"]["device"] for r in rows if not r["alert"]],
                         "extra_operations": [{"alert_id": a["alert_id"], "level": a["detail"]["level"],
                                               "device": a["detail"]["device"], "partial": a["detail"]["partial"],
                                               "n_dark": a["detail"]["n_dark_meters"], "dts": a["detail"]["dts"]}
                                              for a in extra],
                         "rows": rows}
    # LV chain: per incident = push group (same meter clock) ; alert emit time
    chain = []
    if len(push_groups):
        lg = push_groups[push_groups.kind == "last_gasp"]
        for rtc, g in lg.groupby("rtc"):
            ts = pd.Timestamp(rtc, unit="s", tz="UTC").tz_convert("Asia/Kolkata").tz_localize(None)
            inc = [a for a in la if abs((a["_t"] - ts).total_seconds()) < 1.0]
            if not inc:
                chain.append({"rtc": str(ts), "n_pushes": int(len(g)), "alerted": False})
                continue
            ta = min(a["_ta"] for a in inc)
            first_alert = min(inc, key=lambda a: a["_ta"])
            chain.append({"rtc": str(ts), "n_pushes": int(len(g)), "alerted": True,
                          "storm": bool(len(g) >= STORM_MIN_GROUP), "levels": sorted({a["detail"]["level"] for a in inc}),
                          "field_first_to_last_validated_s": float(g.tap.max() - g.field.min()),
                          "last_validated_to_alert_s": float(ta - g.tap.max()),
                          "first_field_to_alert_s": float(ta - g.field.min()),
                          "alert_to_stub_feed_ms": float(stub_lag.get((first_alert["alert_id"], "located"), np.nan) * 1e3)})
    res["lv_chain"] = {"rows": chain}
    for name, flt in (("storm", lambda r: r.get("storm")), ("normal", lambda r: r.get("alerted") and not r.get("storm"))):
        rs = [r for r in chain if r.get("alerted") and flt(r)]
        res["lv_chain"][name] = {"incidents": len(rs), "pushes": int(sum(r["n_pushes"] for r in rs)),
                                 **{k: pct([r[k] for r in rs]) for k in ("field_first_to_last_validated_s", "last_validated_to_alert_s",
                                                                          "first_field_to_alert_s")},
                                 "alert_to_stub_feed_ms": pct([r["alert_to_stub_feed_ms"] for r in rs])}
    res["lv_chain"]["groups_without_alert"] = [r for r in chain if not r.get("alerted")]
    res["hotspot_alerts"] = sum(1 for a in alerts if a["kind"] == "hotspot")
    # ------------------------------------------------------------------ rates, load, stub
    allt = np.concatenate([df.t.to_numpy() for df in tap.values() if "t" in df])
    secs = np.floor(allt - allt.min()).astype(int)
    per_s = np.bincount(secs)
    res["broker_rate"] = {"messages_total": int(len(allt)), "mean_per_s": float(per_s.mean()), "p99_per_s": float(np.percentile(per_s, 99)),
                          "peak_per_s": int(per_s.max()), "seconds": int(len(per_s)),
                          "note": "every message seen by the tap, raw and validated topics together (each message counted once per topic)"}
    cpu = live / "cpu.csv"
    if cpu.exists():
        vals = []
        for l in cpu.read_text(errors="replace").splitlines()[1:]:
            parts = l.replace('"', "").split(",")
            try:
                vals.append(float(parts[1]))
            except (IndexError, ValueError):
                pass
        res["host_cpu_total_pct"] = {**pct(vals), "samples_every_s": 2, "idle_baseline_before": run.get("idle_baseline_before")}
    res["stub_probe"] = {"polls": run["probe"]["polls"], "errors": run["probe"]["errors"], "every_s": run["probe"]["every_s"],
                         "alerts_seen_by_stub": len(first_seen), "alerts_emitted_stages": len(t_alert),
                         "lag_ms": pct([v * 1e3 for v in stub_lag.values()])}
    res["runner"] = {"counts": run["live_state"]["counts"], "errors": run["live_state"]["errors"], "lv": run["live_state"]["lv"]}
    Path(args.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("week", "wall_s", "scenario")}, default=str))
    print(json.dumps(res["completeness"]["telemetry"], default=str))
    print(json.dumps(res["faults"]["alert_chain_ms"], default=str)[:1500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
