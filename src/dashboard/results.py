"""Report-mode views of the frozen results (plan.md §4.2).

Each function reads committed result files and returns a chart-ready dict.
Nothing is recomputed: values are selected and re-shaped only.

Headlines come from the **final dataset v2 results** (``results/layer3_v2/`` and
``results/final/``; the result-of-record sentences are in
``results/final/final_report.md``).  Dataset v1 numbers (``results/layer3/``)
appear only in blocks marked ``dataset: "v1"``, shown as "dataset v1
(superseded)": they show why dataset v2 was built.  Every block carries its
``source`` file and its ``dataset``.

Git-ignored detail files (parquet / npz) are optional; a view that needs one
reports ``{"available": false, "how": "<script>"}``.

Note on confusion matrices: ``evaluate.py`` writes ``confusion_true_by_pred``
as ``{predicted: {true: n}}`` (evaluate.py line 216; the column sums equal the
true-class counts in ``per_true_zone`` / ``per_type_accuracy``).  The views
below return it transposed as ``{true: {predicted: n}}`` under
``confusion_true_rows``.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

# Same constant as src/analytics/unbalance.py (that module imports numpy only, but keep
# the dashboard's report path free of analytics imports); tests check they agree.
VU_LIMIT_PCT = 2.0

V2 = "v2"
V1 = "v1"
DATASET_LABEL = {V2: "dataset v2 (final)", V1: "dataset v1 (superseded)"}
V1_WHY = "dataset v1 (superseded): shows why dataset v2 was built"

# Result files (relative to the results directory).  Short names as in results/final/final_report.md.
F2 = "layer3_v2/fault/summary.json"
F1 = "layer3/fault/summary.json"
F1_LIVE = "layer3/fault/live/summary.json"
N2 = "layer3_v2/ntl/summary.json"
N1 = "layer3/ntl_inj2/summary.json"
T2 = "layer3_v2/thermal/summary.json"
T1 = "layer3/thermal/summary.json"
IA = "layer3_v2/interval_addenda.json"
P3 = "final/phase3/test_results.json"
P4 = "final/phase4/test_results.json"
P4P = "final/phase4/test_addendum_pooled.json"
P4DEV = "final/phase4/phase4b_development.json"
W6 = "final/phase6/week_results.json"
U2 = "layer3_v2/unbalance_scenarios/summary.json"
U1 = "unbalance_scenarios/summary.json"
SGCC = ("layer3/sgcc_full/summary.json", "layer3/sgcc/summary.json")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=32)
def _json(path: Path, mtime: float) -> dict:          # mtime in the key: re-read after a re-run
    return _read(path)


def load(path: Path) -> dict:
    return _json(path, path.stat().st_mtime)


def missing(path: Path, how: str) -> dict:
    return {"available": False, "file": str(path), "how": how}


def transpose(pred_true: dict) -> dict:
    """{pred: {true: n}} -> {true: {pred: n}}."""
    out: dict[str, dict[str, int]] = {}
    for p, col in pred_true.items():
        for t, n in col.items():
            out.setdefault(t, {})[p] = n
    return out


def _pick(d: dict, *keys: str) -> dict:
    return {k: d[k] for k in keys if k in d}


def _src(rel: str) -> str:
    return f"results/{rel}"


def _tag(dataset: str, *sources: str) -> dict:
    """The dataset badge and the source line every panel carries."""
    return {"dataset": dataset, "dataset_label": DATASET_LABEL[dataset], "source": ", ".join(_src(s) for s in sources)}


def _opt(results: Path, rel: str) -> Optional[dict]:
    p = results / rel
    return load(p) if p.exists() else None


def _p(x):
    """A {k, n, p, lo, hi} proportion or a bare float -> float."""
    return x.get("p") if isinstance(x, dict) else x


# --------------------------------------------------------------------------- faults

def _fault_block(s: dict) -> dict:
    det, typ, zone = s["detection"], s["type"], s["zone"]
    return {
        "window": f"test half: {s['half']['n_faults']} faults + {s['half']['n_quiet_windows']} quiet windows "
                  f"({s['half']['documents']} burst documents), scored once with frozen parameters",
        "params": s["params"], "params_commit": s["params_commit"], "relay": s["relay"],
        "detection": {**_pick(det, "alerts", "tp_alerts", "false_positives", "precision", "recall", "f1",
                              "quiet_windows_with_alarm", "faults_with_more_than_one_alert"),
                      "per_type": {k: v["recall"] for k, v in det["per_type"].items()},
                      "per_rf_class": det["per_rf_class"], "per_bus": det["per_bus"]},
        "no_dip": s["no_dip"],
        "type": {"accuracy_4class": typ["accuracy_4class"],
                 "accuracy_merged_two_phase": typ["accuracy_merged_two_phase"],
                 "per_type_accuracy": typ["per_type_accuracy"],
                 "per_rf_class_accuracy": typ["per_rf_class_accuracy"],
                 "confusion_true_rows": transpose(typ["confusion_true_by_pred"])},
        "zone": {"accuracy": zone["accuracy"], "baseline": zone["baseline_deepest_dt_accuracy"],
                 "per_true_zone": zone["per_true_zone"], "per_type": zone["per_type"],
                 "baseline_per_type": zone["baseline_per_type"], "per_rf_class": zone["per_rf_class"],
                 "error_direction": zone.get("error_direction"),
                 "baseline_error_direction": zone.get("baseline_error_direction"),
                 "bus_level_accuracy": zone.get("bus_level_accuracy"),
                 "confusion_true_rows": transpose(zone["confusion_true_by_pred"])},
        "timing": s.get("timing"),
        "stream_2024": _pick(s.get("stream_2024", {}), "hours", "engine_dip_alarms",
                             "engine_unbalance_alarms_feeder_head", "engine_unbalance_alarms_dt_meters"),
    }


def faults(results: Path) -> dict:
    """Fault engine on dataset v2 (``F2``) with the F4 zone interval (``IA``) and the
    platform-week alert latency (``W6``); dataset v1 (``F1``) as the comparison."""
    s = load(results / F2)
    out = {"available": True, **_tag(V2, F2), **_fault_block(s)}
    g = s.get("addendum_g", {})
    out["addendum_g"] = {"source": _src(F2) + " (addendum_g)", "note": g.get("note"),
                         "detected_before_breaker_clears": g.get("detected_before_breaker_clears", {}).get("engine"),
                         "observed_clearing_ms_from_inception": g.get("observed_clearing_ms_from_inception"),
                         "rho_margin": _pick(g.get("rho_margin", {}), "rho_star", "min_head_rho_no_dip_faults",
                                             "min_at_event")}
    ia = _opt(results, IA)
    fz = (ia or {}).get("fault_zone")
    out["zone_difference"] = None if not fz else {
        "source": _src(IA) + " (fault_zone)", "label": ia["label"], "unit": fz["unit"],
        **_pick(fz["difference_engine_minus_baseline"], "point", "ci95", "a_correct", "b_correct", "n_items",
                "mcnemar")}
    w = _opt(results, W6)
    out["latency"] = None if not w else {
        "source": _src(W6) + " (faults)", "dataset": V2,
        "week": w["week"], "speed": w["speed"], "faults": w["faults"]["scenario"], "alerted": w["faults"]["alerted"],
        "alert_chain_ms": {k: w["faults"]["alert_chain_ms"][k] for k in
                           ("total_poll_to_alert", "total_meter_write_to_alert", "validated_topic_to_alert",
                            "alert_to_stub_feed") if k in w["faults"]["alert_chain_ms"]},
        "per_fault_poll_to_alert_ms": sorted(r["chain_ms"]["total_poll_to_alert"] for r in w["faults"]["rows"]),
        "target": "Evaluation Plan §1: processing latency t_poll_utc -> engine alert, p99 <= 1 s at 900x",
        "target_ms": 1000,
        "why": "Each HV fault interrupts every consumer; the fault burst reaches the listener together with "
               "the fault's Last Gasp storm and queues behind it (final report §5.5).  The fastest faults had no "
               "consumer pushes in flight.",
    }
    v1 = _opt(results, F1)
    out["v1"] = None if not v1 else {**_tag(V1, F1), "why": V1_WHY, **_fault_block(v1)}
    live = _opt(results, F1_LIVE)
    out["v1_live"] = None if not live else {
        **_tag(V1, F1_LIVE), "passed": live.get("passed"), "plan": live["plan"],
        "pooled": {k: _pick(v, "runs", "alarm_latency_ms", "events", "faults", "quiet_windows", "alarms", "bursts",
                            "bursts_expected", "telemetry", "telemetry_expected", "gap_flagged_messages",
                            "live_false_alarms", "live_batch_identical", "wall_s")
                   for k, v in live["pooled"].items()}}
    return out


def fault_events(results: Path, config_dir: Path) -> dict:
    """Engine events of the dataset v1 test half, joined to the true fault where the
    (git-ignored) fault set is present.  Used by the fault trigger lab, which runs the
    v1 engine parameters on the v1 year (its replay test reproduces these events)."""
    ev_path = results / "layer3" / "fault" / "summary_events.parquet"
    if not ev_path.exists():
        return missing(ev_path, "python scripts/run_layer3_fault.py")
    try:
        import pandas as pd
        ev = pd.read_parquet(ev_path)
    except ImportError:                                  # pyarrow not installed
        return missing(ev_path, "pip install pyarrow (requirements.txt)")
    cols = ["onset", "n_meters", "ftype", "type_source", "zone", "zone_node", "zone_set", "baseline_zone",
            "baseline_bus", "residual_pct", "duration_ms", "clearing_ms", "clearing_source", "i_head_max_a",
            "t_idmt_phase_s", "t_expected_clear_s", "head_detected", "matched"]
    ev = ev[[c for c in cols if c in ev.columns]].copy()

    truth_path = results / "faults_2024" / "fault_events.parquet"
    truth_available = truth_path.exists()
    if truth_available:
        import yaml
        tr = pd.read_parquet(truth_path)
        zdoc = yaml.safe_load((config_dir / "zones.yaml").read_text(encoding="utf-8"))
        bus_zone = {str(b): z["id"] for z in zdoc["zones"] for b in z["buses"]}
        # Columns as read by evaluate.load_labels (the one Layer 3 module allowed to read labels).
        keep = [c for c in ("event_id", "bus", "ftype", "phases", "rf_ohm", "rf_model", "fault_time") if c in tr.columns]
        tr = tr[keep].rename(columns={"event_id": "matched", "bus": "true_bus", "ftype": "true_ftype"})
        if "rf_model" in tr.columns and "rf_ohm" in tr.columns:     # same rule as evaluate.load_labels
            tr["rf_class"] = [("arc" if m == "arc" else ("" if pd.isna(r) else f"{r:g}"))
                              for m, r in zip(tr.rf_model, tr.rf_ohm)]
        tr["true_bus"] = tr["true_bus"].astype(str)
        if "fault_time" in tr.columns:                       # IST wall time, for replaying the fault
            tr["fault_time"] = pd.to_datetime(tr["fault_time"]).dt.strftime("%Y-%m-%dT%H:%M:%S.%f").str[:-3]
        tr["true_zone"] = tr["true_bus"].map(bus_zone)
        ev = ev.merge(tr, on="matched", how="left")
        ev["zone_hit"] = ev["zone"] == ev["true_zone"]
        ev["type_hit"] = ev["ftype"] == ev["true_ftype"]
    ev = ev.astype(object).where(ev.notna(), None)
    return {"available": True, "source": str(ev_path.relative_to(results.parent)),
            "dataset": V1, "dataset_label": DATASET_LABEL[V1],
            "truth_available": truth_available,
            "truth_how": None if truth_available else "python scripts/run_faults.py (writes results/faults_2024/)",
            "events": ev.to_dict(orient="records")}


# --------------------------------------------------------------------------- theft

def _feeder_metrics(f: dict) -> dict:
    """{window: {estimator: metrics}} -> keep the scalar metrics of each estimator."""
    return {w: {k: _pick(v, "n", "bias_kwh", "mae_kwh", "corr", "mean_truth_kwh", "mean_estimate_kwh")
                for k, v in est.items() if isinstance(v, dict) and "n" in v}
            for w, est in f.items() if isinstance(est, dict)}


def _dt_metrics(d: dict) -> dict:
    return {w: {k: v.get("all_dt_days") for k, v in est.items() if isinstance(v, dict) and "all_dt_days" in v}
            for w, est in d.items() if isinstance(est, dict)}


def _jokar_folds(per_fold: dict) -> dict:
    return {k: {**_pick(v, "households_scored", "positives", "tp", "fp", "fn", "f1"),
                "precision": v.get("precision"), "recall": v.get("recall"),
                "average_precision": (v.get("pr_curve") or {}).get("average_precision")}
            for k, v in per_fold.items() if k != "circular"}


def _balance_v2(s: dict, ia: Optional[dict]) -> dict:
    b = s["balance"]
    ib = (ia or {}).get("balance", {})
    we = b["worked_example"]
    return {
        "label": b.get("label"),
        "window": "test window Jul-Dec 2024 (scored once); Jan-Jun as reference",
        "energy_identity": b["energy_identity_test_window"],
        "annual_mwh": b["annual_mwh"],
        "true_energy_theft_mwh_year": we.get("true_theft_all_attacks_mwh"),
        "worked_example": we.get("engine_estimated"),
        "worked_example_true": we.get("true_losses_and_offline"),
        "worked_example_units": we.get("units", "MWh"),
        "ltech_vs_true_losses": b["ltech_vs_true_losses"],
        "feeder": _feeder_metrics(b["feeder"]),
        "dt": _dt_metrics(b["dt"]),
        "lambda_sweep_dt": {lv: d["jul_dec_test"]["netted"]["all_dt_days"] for lv, d in b.get("dt_lambda_band", {}).items()},
        "intervals": None if not ib else {
            "source": _src(IA) + " (balance)", "method": ib.get("method"), "unit": ib.get("unit"),
            "feeder_jul_dec": ib["feeder"]["jul_dec_test"]["bottom_up_primary"],
            "dt_jul_dec": ib["dt"]["jul_dec_test"]["netted_lambda_0"]["all_dt_days"]},
    }


def _stage5_v2(s: dict, ia: Optional[dict]) -> dict:
    j = s["jokar"]
    gate = j.get("primary_gate", "ungated")
    jj = j["update"][gate]
    det = ((ia or {}).get("detector", {}).get("variants", {}).get("update", {}))
    e = det.get("energy_theft_h1_h4", {})
    t = det.get("tariff_shift_h5_h6", {})
    return {
        **_tag(V2, N2, IA), "label": j["label"], "variant": "update", "gate": gate,
        "per_fold": _jokar_folds(jj["per_fold"]),
        "macro_energy_theft_h1_h4": jj["macro_energy_theft_h1_h4"],
        "macro_tariff_shift_h5_h6": jj["macro_tariff_shift_h5_h6"],
        "circular_reference": jj.get("circular_reference"),
        "energy_theft_h1_h4": {"macro": e.get("point", {}).get("macro_pre_registered"),
                               "macro_ci95": e.get("ci95", {}).get("macro_pre_registered"),
                               "pooled": e.get("point", {}).get("pooled"),
                               "pooled_ci95": e.get("ci95", {}).get("pooled"),
                               "budget_1pct": e.get("point", {}).get("budget_1pct"),
                               "budget_1pct_ci95": e.get("ci95", {}).get("budget_1pct"),
                               "interval_unit": det and (ia or {}).get("detector", {}).get("unit"),
                               "interval_label": (ia or {}).get("label")},
        "tariff_shift_h5_h6": {"macro": t.get("point", {}).get("macro_pre_registered"),
                               "pooled": t.get("point", {}).get("pooled")},
        "precision_at_budgets": (j["update"].get("precision_at_budgets", {}) or {}).get("macro_energy_theft_h1_h4"),
        "honest_day_flag_rate": {"update": j["honest_day_flag_rate"]["update"],
                                 "static": j["honest_day_flag_rate"]["static"],
                                 "definition": j["honest_day_flag_rate"]["definition"]},
        "drift_honest_flag_share_by_month": {"update": j["drift_honest_flag_share_by_month"]["update"],
                                             "note": j["drift_honest_flag_share_by_month"].get("note")},
        "b8_note": j.get("b8_note"),
        "macro_vs_pooled_note": "Macro averages the four folds, which flagged very different numbers of households; "
                                "pooled counts every flag once.  Both are shown, side by side (owner rule).",
    }


def _phase4b(results: Path) -> Optional[dict]:
    r = _opt(results, P4)
    if not r:
        return None
    pooled = _opt(results, P4P)
    main = r["main_table_by_lambda_true_pct"]["0"]
    base = r["baseline"]
    dev = _opt(results, P4DEV)
    return {
        **_tag(V2, P4, P4P), "label": r["label"], "configuration": r["configuration"],
        "headline_condition": r.get("headline_condition"), "interval": r.get("interval"),
        "method": main["method"], "baseline": _pick(base, "average_precision", "recall_at_precision_0.5",
                                                    "precision_at_1pct", "pooled", "ci95",
                                                    "honest_day_flag_rate_definition_b"),
        "minus_baseline": main["minus_baseline"],
        "lambda_rows_equal": {k: v.get("same_as_lambda_0") for k, v in r["main_table_by_lambda_true_pct"].items()},
        "method_per_fold": r["method_per_fold_lambda_0"],
        "baseline_per_fold": base.get("per_fold"),
        "nested_estimate_development": r["nested_estimate_development"],
        "tariff_shift_h5_h6_ap": r.get("descriptive", {}).get("tariff_shift_h5_h6_ap"),
        "pooled_addendum": None if not pooled else {"source": _src(P4P), "label": pooled["label"],
                                                    "pooled": pooled["pooled"]},
        "development_source": _src(P4DEV) if dev else None,
        "result_of_record": "Ranking improved, but there is no gain at the 1 % monthly operating point and the "
                            "method finds half as many distinct thieves.",
        "design_note": "The balance-based candidates lost in development (results/final/phase4/phase4b_development.json); "
                       "C1 cannot see h5/h6 (tariff shift), which need the Stage 5 detector.  The deployed design "
                       "runs both detectors side by side, C1 for h1-h4 and Stage 5 for h5-h6; no combined score "
                       "is claimed or tested.",
    }


def _theft_v1(results: Path) -> Optional[dict]:
    s = _opt(results, N1)
    if not s:
        return None
    j = s["jokar"]
    gate = j.get("primary_gate", "ungated")
    jj = j["update"][gate]
    aj = s.get("addendum_j", {}).get("j1_shape_similarity", {})
    sim = aj.get("simulated_honest_2024", {}).get("within_month_mean_corr", {})
    real = aj.get("emarc_raw_reference", {}).get("within_month_mean_corr", {})
    b = s["balance"]
    return {
        **_tag(V1, N1), "why": V1_WHY, "label": j["label"], "variant": "update", "gate": gate,
        "per_fold": {k: {**_pick(v, "households_scored", "positives", "tp", "fp", "fn", "f1"),
                         "precision": _p(v.get("precision")), "recall": _p(v.get("recall"))}
                     for k, v in jj["per_fold"].items() if k != "circular"},
        "macro_energy_theft_h1_h4": jj["macro_energy_theft_h1_h4"],
        "precision_at_budgets": (j["update"].get("precision_at_budgets", {}) or {}).get("macro_energy_theft_h1_h4"),
        "annual_mwh_year": b.get("annual_mwh", {}).get("year"),
        "honest_shape": {"source": _src(N1) + " (addendum_j.j1_shape_similarity)",
                         "simulated_within_month_median_corr": sim.get("median"),
                         "real_emarc_within_month_median_corr": real.get("median"),
                         "share_household_months_median_corr_ge_0_999":
                             aj.get("simulated_honest_2024", {}).get("share_household_months_median_corr_ge_0_999")},
        "why_detail": "v1 honest days were near-copies within a month (one intraday shape scaled by daily energy), "
                      "unlike real households; dataset v2 draws each day from a real source day.",
    }


def theft(results: Path) -> dict:
    """Theft engine on dataset v2: balances and the Stage 5 detector (``N2``, intervals
    ``IA``), the Phase 4b method of record (``P4``, ``P4p``), Zheng on real SGCC labels
    (v1, not re-run) and the dataset v1 detector (``N1``) as the comparison."""
    s = load(results / N2)
    ia = _opt(results, IA)
    inputs = _opt(results, "layer3_v2/ntl/inputs.json")
    out = {
        "available": True, **_tag(V2, N2),
        "injection_summary": _pick(s.get("injection", {}).get("summary", {}), "households", "thieves",
                                   "thieves_per_attack", "energy_theft_h1_h4", "tariff_shift_h5_h6"),
        "balance": _balance_v2(s, ia),
        "stage5": _stage5_v2(s, ia),
        "phase4b": _phase4b(results),
        "households_per_dt": ((inputs or {}).get("consumer_index") or {}).get("per_dt"),
        "zheng": None,
        "v1": _theft_v1(results),
    }
    for rel, protocol in ((SGCC[0], "full"), (SGCC[1], "pools")):
        z = _opt(results, rel)
        if z:
            out["zheng"] = {"label": z["label"], "protocol": protocol, "source": _src(rel),
                            "dataset": "sgcc", "dataset_label": "real SGCC labels, not re-run on v2",
                            "paper": z["zheng_table_iii_80pct"], "mean_and_range": z["mean_and_range"],
                            "seeds": {k: v["test"] for k, v in z["seeds"].items()},
                            "note": "Real SGCC labels (State Grid Corporation of China); cannot score feeder "
                                    "households (needs 1,034 days, the simulated year has 366)."}
            break
    return out


# --------------------------------------------------------------------------- thermal

def _thermal_block(s: dict) -> dict:
    ref, met = s["reference"], s["metrics"]
    models = {}
    for name, m in met["main"]["models"].items():
        models[name] = {"hot_spot_pooled": m["hot_spot"]["pooled"], "loss_of_life": m.get("loss_of_life"),
                        "events": m.get("events")}
    return {
        "window": ref["definition"].get("test_window"),
        "reference": {ps: _pick(ref[ps], "event_dt_days_total", "loss_of_life_all_dts", "peak_theta_h", "peak_rise")
                      for ps in ("main", "table_e1") if ps in ref},
        "models": models,
        "bootstrap": met["main"].get("bootstrap"),
        "seed_spread_hot_spot_rmse_k": met["main"].get("seed_spread_hot_spot_rmse_k"),
    }


def thermal(results: Path) -> dict:
    """Thermal engine on dataset v2 (``T2``); dataset v1 (``T1``) as the comparison."""
    s = load(results / T2)
    lstm_sel = s.get("lstm_selection", {})
    tr = s.get("test_run", {})
    out = {
        "available": True, **_tag(V2, T2), **_thermal_block(s),
        "acceptance": _pick(s["acceptance"], "passes", "expected_theta_h_c", "result", "theta_h_by_dt", "note"),
        "reference_definition": s["reference"]["definition"],
        "load_temperature_correlation": s["reference"].get("load_temperature_correlation"),
        "thresholds_c": [98, 120, 140],
        "test_run": {"frozen": tr.get("frozen"), "origins": tr.get("origins"), "n_origins": tr.get("n_origins"),
                     "models": tr.get("lstm_models"), "rounds": len(tr.get("rounds", {}))},
        "selection": {"chosen": lstm_sel.get("chosen"), "decision": lstm_sel.get("decision"),
                      "diverged": len(lstm_sel.get("diverged", [])),
                      "candidates": {k: _pick(v, "variant", "layers", "units", "n_parameters", "mean_hot_spot_rmse_k")
                                     for k, v in lstm_sel.get("candidates", {}).items()}},
        "addendum_i": _pick(s.get("addendum_i", {}), "label", "parameter_set", "threshold_c", "event_dt_days"),
        "result_of_record": "A small, statistically clear gain over persistence that changes no operational "
                            "decision: dataset v2 has no hot-spot events, and the temperature input adds nothing.",
    }
    v1 = _opt(results, T1)
    out["v1"] = None if not v1 else {**_tag(V1, T1), "why": V1_WHY, **_thermal_block(v1),
                                     "addendum_i": _pick(v1.get("addendum_i", {}), "label", "parameter_set",
                                                         "threshold_c", "event_dt_days", "models")}
    return out


# --------------------------------------------------------------------------- LV outage location (Phase 3)

LV_CURVES = {
    "push loss, 1 attempt": ("loss", ["nominal", "loss_0.01", "loss_0.05", "loss_0.1", "loss_0.2", "loss_0.5"],
                             [0.0, 0.01, 0.05, 0.1, 0.2, 0.5]),
    "push loss, 3 attempts": ("loss", ["nominal", "loss_0.01_attempts3", "loss_0.05_attempts3", "loss_0.1_attempts3",
                                       "loss_0.2_attempts3", "loss_0.5_attempts3"], [0.0, 0.01, 0.05, 0.1, 0.2, 0.5]),
    "GIS error": ("gis", ["gis_0.0", "gis_0.02", "nominal", "gis_0.1", "gis_0.2"], [0.0, 0.02, 0.05, 0.1, 0.2]),
    "p_upstream": ("p_upstream", ["p_upstream_0.0", "p_upstream_0.05", "p_upstream_0.1", "p_upstream_0.25",
                                  "p_upstream_0.5"], [0.0, 0.05, 0.1, 0.25, 0.5]),
}


def _lv_member(m: dict) -> dict:
    """Engine and both baselines of one sweep member."""
    keys = ("primary_accuracy", "hierarchical", "extent_jaccard_mean", "time_to_locate_s_correct", "dt_accuracy",
            "feeder_accuracy", "n_lv_protection", "n_outages")
    return {who: _pick(m[who], *keys) for who in ("engine", "call_baseline", "dt_baseline") if who in m}


def lv_outage(results: Path) -> dict:
    """LV outage location from consumer meters (Phase 3, dataset v2 only; ``P3``)."""
    p = results / P3
    if not p.exists():
        return missing(p, "python scripts/run_phase3.py test (opened once; committed)")
    r = load(p)
    m = r["members"]
    nom = m["nominal"]
    curves = {}
    for name, (axis, keys, xs) in LV_CURVES.items():
        pts = []
        for k, x in zip(keys, xs):
            if k in m:
                pts.append({"member": k, "x": x, "primary_accuracy": m[k]["engine"]["primary_accuracy"],
                            "predicted_ops": m[k].get("predicted_ops"),
                            "false_incident_ops": m[k].get("false_incident_ops")})
        curves[name] = {"axis": axis, "points": pts}
    return {
        "available": True, **_tag(V2, P3),
        "frozen": r["frozen"],
        "nominal": {**_lv_member(nom),
                    "predicted_ops": nom["predicted_ops"], "false_incident_ops": nom["false_incident_ops"],
                    "outages": nom.get("outages"), "non_operations": nom.get("non_operations"),
                    "pushes_generated": nom.get("pushes_generated"), "pushes_lost": nom.get("pushes_lost"),
                    "engine_vs_calls_accuracy_primary": nom.get("engine_vs_calls_accuracy_primary"),
                    "engine_vs_calls_accuracy_circuit": nom.get("engine_vs_calls_accuracy_circuit"),
                    "time_vs_calls_circuit": nom.get("time_vs_calls_circuit"),
                    "primary_on_three_phase_ops": nom["engine"].get("primary_on_three_phase_ops"),
                    "primary_on_one_or_two_phase_ops": nom["engine"].get("primary_on_one_or_two_phase_ops")},
        "curves": curves,
        "ablation_no_groups": {"primary_accuracy": nom["ablation_no_groups"]["primary_accuracy"],
                               "groups_vs_no_groups_primary": nom.get("groups_vs_no_groups_primary"),
                               "label": "descriptive ablation, no claim: the frozen engine (groups on) is the "
                                        "result of record"},
        "caveats": [
            "Outages are given, not simulated in the energy data: Last Gasp and First Breath exist only for given "
            "outages on the LV overlay, which carries no current.",
            "The customer-call model (p_call 0.05, mean delay 900 s, window 600 s) is our choice, unsourced; the "
            "time advantage over calls rests on it.",
            "Time to locate has no jitter at the nominal member (median = p95 = 36 s).",
            "Anything about real LV networks: fault position within a circuit is not modelled, selectivity is swept "
            "where unproven, the GIS error is swept.",
        ],
    }


# --------------------------------------------------------------------------- platform week (Phase 6)

def _total(x) -> Optional[int]:
    """A count, or the sum of a {reason: count} breakdown."""
    if isinstance(x, dict):
        return sum(int(v) for v in x.values())
    return None if x is None else int(x)


def platform(results: Path) -> dict:
    """The end-to-end week of dataset v2 at 900x through every real process (``W6``)."""
    p = results / W6
    if not p.exists():
        return missing(p, "python scripts/phase6_analyse.py (after scripts/run_week_phase6.py)")
    w = load(p)
    c = w["completeness"]
    lv = w["lv_outages"]
    return {
        "available": True, **_tag(V2, W6),
        "week": w["week"], "speed": w["speed"], "wall_s": w["wall_s"], "timed_out": w["timed_out"],
        "scenario": w["scenario"],
        "completeness": {"telemetry": c["telemetry"], "bursts": c["bursts"], "dlq": c["dlq"],
                         "ami": _pick(c["ami"], "raw_total", "validated_total", "expected_pushes",
                                      "expected_by_schedule", "expected_eventlog_reads_meter_days", "raw_on_broker",
                                      "validated"),
                         "listener": _pick(c["listener_stats"], "received", "accepted", "rejected", "dlq_published"),
                         "listener_ami": {**_pick(c["listener_ami_stats"], "received", "accepted", "rejected",
                                                  "dlq_published"),
                                          "rejected_total": _total(c["listener_ami_stats"].get("rejected"))},
                         "gateway_log": c.get("gateway_log")},
        "alerts": w["alerts"],
        "faults": {k: w["faults"][k] for k in ("scenario", "alerted", "missed", "alerts_without_fault",
                                               "alerts_in_quiet_windows", "live_equals_batch", "alert_chain_ms",
                                               "classified_after_detected_s")},
        "lv_outages": {k: lv[k] for k in ("scenario", "feeder_class_alerts", "feeder_alerts_matched_to_faults",
                                          "scenario_outages_alerted", "device_named_correctly", "missed",
                                          "extra_operations")},
        "lv_chain": {k: w["lv_chain"][k] for k in ("normal", "storm")},
        "hops": w["hops"],
        "hotspot_alerts": w["hotspot_alerts"],
        "broker_rate": w["broker_rate"],
        "host_cpu_total_pct": w["host_cpu_total_pct"],
        "stub_probe": _pick(w["stub_probe"], "alerts_seen_by_stub", "alerts_emitted_stages", "lag_ms", "errors"),
        "runner": w["runner"]["counts"],
        "per_fault_poll_to_alert_ms": sorted(r["chain_ms"]["total_poll_to_alert"] for r in w["faults"]["rows"]),
        "latency_target": {"target": "Evaluation Plan §1: t_poll_utc -> engine alert, p99 <= 1 s at 900x",
                           "met_on_full_platform": False,
                           "why": "Each HV fault's feeder-wide Last Gasp storm queues in the listener with the "
                                  "fault burst (final report §5.5)."},
        "limits": [
            "Everything ran on one host with all processes local: no network latency, no real meters, no TLS.",
            "The meter model's timing has no jitter at its nominal setting, so per-push field timings are not a "
            "model of real AMI latency.",
            "The live LV alert waits a fixed 1.5 s of wall time after the last push and fault classification 3.0 s "
            "(a Phase 5 choice); these are properties of the demo path, not of the engines.",
            "No hot-spot alert is expected on dataset v2, and none occurred.",
        ],
    }


# --------------------------------------------------------------------------- unbalance

def unbalance(results: Path) -> dict:
    """Voltage unbalance: the v2 scenario week (``U2``) and the v2 2024 stream (``F2``)."""
    s = load(results / U2)
    rep = s["report"]
    fault = load(results / F2)
    v1 = _opt(results, U1)
    return {
        "available": True, **_tag(V2, U2, F2),
        "note": s.get("note"),
        "week": s.get("week"), "n_scenarios": s.get("n_scenarios"),
        "baseline_check_passed": s.get("baseline_check", {}).get("passed"),
        "per_s_per_meter": rep["per_s_per_meter"],
        "per_meter_exceeding": rep["per_meter_exceeding"],
        "feeder_head_any_exceeding": rep.get("feeder_head_any_exceeding"),
        "feeder_head_vu_max_pct": rep.get("feeder_head_vu_max_pct"),
        "limit_pct": VU_LIMIT_PCT,
        "limit_source": "IS 17036:2018 Cl. 4.2.4, Table 8: 2 % for 95 % of each week (src/analytics/unbalance.py)",
        "year_2024_feeder_head": fault.get("unbalance_feeder_head_2024"),
        "year_2024_per_meter": fault.get("unbalance_per_meter_2024"),
        "stream_2024": _pick(fault.get("stream_2024", {}), "hours", "engine_unbalance_alarms_feeder_head",
                             "engine_unbalance_alarms_dt_meters", "vu_max_pct_per_meter"),
        "p2": _pick(fault.get("p2", {}), "feeder_head_positives", "note"),
        "v1": None if not v1 else {**_tag(V1, U1, F1), "why": V1_WHY,
                                   "feeder_head_vu_max_pct": v1["report"].get("feeder_head_vu_max_pct"),
                                   "stream_2024_dt_unbalance_alarms":
                                       (_opt(results, F1) or {}).get("stream_2024", {}).get(
                                           "engine_unbalance_alarms_dt_meters")},
    }


# --------------------------------------------------------------------------- ingestion

def ingestion(results: Path) -> dict:
    """Layer 2 benchmarks of the physical-meter path (before consumer meters; dataset v1 era)."""
    benches = sorted(results.glob("bench_*.json"))
    if not benches:
        return missing(results / "bench_*.json", "python scripts/bench_ingestion.py")
    runs = []
    for p in benches:
        d = load(p)
        rows = []
        for r in d.get("results", []):
            rows.append({k: r.get(k) for k in ("playback_speed", "run", "wall_s_per_step", "poll_interval_s",
                                               "speed_achieved", "expected_messages", "accepted",
                                               "loss_fraction", "duplicates_rejected", "gap_messages",
                                               "throughput_msgs_per_s", "latency_ms", "gateway_poll_cycle_max")
                         if k in r}
                        | {"loss_totals": _loss_totals(r.get("loss_accounting"))})
        runs.append({"file": p.name, "created_utc": d.get("created_utc"),
                     "metadata": _pick(d.get("metadata", {}), "profiles", "simulated_window", "steps", "meters",
                                       "speeds", "gateway_poll_interval_s", "os"),
                     "results": rows, "asserted": d.get("asserted")})
    return {"available": True, "dataset": V1, "dataset_label": DATASET_LABEL[V1],
            "label": "Physical-meter path only (14 Modbus meters), measured before the consumer meters existed "
                     "(dataset v1 era).  The platform week (dataset v2) is the current measurement.",
            "source": "results/bench_*.json", "runs": runs}


def _loss_totals(la: Optional[dict]) -> Optional[dict[str, Any]]:
    if not la or "per_meter" not in la:
        return None
    lost = sum(v.get("lost", 0) for v in la["per_meter"].values())
    flagged = sum(v.get("flagged", 0) for v in la["per_meter"].values())
    return {"lost": lost, "flagged": flagged}
