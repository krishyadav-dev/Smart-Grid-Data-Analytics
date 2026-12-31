"""E0 of the paper revision: the numbers sheet on dataset v2 (no new engine runs).

Plan: results/final/revision/paper_revision_plan.md, section 4 E0 and section 5 (corrections).

Every number the revised paper needs is read BY KEY from a committed (or frozen, hash-guarded)
result file; nothing is copied by hand.  A few values are derived by plain arithmetic from those
numbers (formula and inputs recorded), and two are computed here, read-only, from the frozen v2
meter frames (metered and true DT loading K_p), because no result file stores them.

    python scripts/revision_numbers.py sheet        # numbers.json, numbers.md, results.json
    python scripts/revision_numbers.py timeline     # response_timeline.md from git log only
    python scripts/revision_numbers.py all

Outputs: results/revision/e0/.  Inputs are only read (guardrail G2).  Dataset v1: exactly one file,
results/layer3/ntl_inj2/summary.json, and only its addendum_j.j1_shape_similarity block (plan
section 1); every other input is dataset v2 or dataset-independent (guardrail G1).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

OUT = ROOT / "results" / "revision" / "e0"

# --------------------------------------------------------------------------------------
# Input files.  dataset: "v2", "v1" (the single permitted v1 file) or "independent".
# --------------------------------------------------------------------------------------
FILES = {
    "F2": ("results/layer3_v2/fault/summary.json", "v2"),
    "IA": ("results/layer3_v2/interval_addenda.json", "v2"),
    "N2": ("results/layer3_v2/ntl/summary.json", "v2"),
    "P4": ("results/final/phase4/test_results.json", "v2"),        # injection 3 on the v2 population
    "P4p": ("results/final/phase4/test_addendum_pooled.json", "v2"),
    "T2": ("results/layer3_v2/thermal/summary.json", "v2"),
    "CV": ("results/layer3_v2/checkpoint_v.json", "v2"),
    "W6": ("results/final/phase6/week_results.json", "v2"),         # end-to-end week of dataset v2
    "FS2": ("results/faults_2024_v2/summary.json", "v2"),           # git-ignored, hash-guarded (G3)
    "RELAY": ("config/relay.yaml", "independent"),                   # carries the v1 year's peak (D1)
    "ERA5": ("data/era5/era5_meta.json", "independent"),             # git-ignored, hash-guarded (G3)
    "N1": ("results/layer3/ntl_inj2/summary.json", "v1"),           # the single v1 number (plan s. 1)
}
V1_ALLOWED_PREFIX = ("addendum_j", "j1_shape_similarity")
V2_FRAMES = {
    "metered": "results/year_2024_v2/meter_frame_metered.parquet",
    "true": "results/year_2024_v2/meter_frame_true.parquet",
}


def _e(id_, group, file, path, note=""):
    return {"id": id_, "group": group, "file": file, "path": list(path), "note": note}


_UPD = ("jokar", "update", "ungated")
_UPD_IA = ("detector", "variants", "update", "energy_theft_h1_h4")
_P4M = ("main_table_by_lambda_true_pct", "0", "method")
_P4D = ("main_table_by_lambda_true_pct", "0", "minus_baseline")
_BAL = ("balance", "annual_mwh", "year")
_T2B = ("metrics", "main", "bootstrap")

# --------------------------------------------------------------------------------------
# The numbers, by key.  Order = order in numbers.md.
# --------------------------------------------------------------------------------------
ENTRIES = [
    # ---- fault engine, test half (plan E0 "Fault") ----
    _e("fault.rho_star", "fault", "F2", ("params", "rho_star"), "frozen v2 rho* (config/layer3_params_v2.yaml)"),
    _e("fault.params_commit", "fault", "F2", ("params_commit",)),
    _e("fault.detection_recall_k", "fault", "F2", ("detection", "recall", "k")),
    _e("fault.detection_recall_n", "fault", "F2", ("detection", "recall", "n")),
    _e("fault.detection_recall_lo", "fault", "F2", ("detection", "recall", "lo"), "Wilson 95 %"),
    _e("fault.quiet_windows_with_alarm_k", "fault", "F2", ("detection", "quiet_windows_with_alarm", "k")),
    _e("fault.quiet_windows_with_alarm_n", "fault", "F2", ("detection", "quiet_windows_with_alarm", "n")),
    _e("fault.quiet_windows_with_alarm_hi", "fault", "F2", ("detection", "quiet_windows_with_alarm", "hi"),
       "Wilson 95 % upper bound"),
    _e("fault.faults_with_more_than_one_alert", "fault", "F2", ("detection", "faults_with_more_than_one_alert")),
    _e("fault.zone_k", "fault", "F2", ("zone", "accuracy", "k")),
    _e("fault.zone_n", "fault", "F2", ("zone", "accuracy", "n")),
    _e("fault.zone_lo", "fault", "F2", ("zone", "accuracy", "lo"), "Wilson 95 %"),
    _e("fault.zone_hi", "fault", "F2", ("zone", "accuracy", "hi"), "Wilson 95 %"),
    _e("fault.zone_baseline_k", "fault", "F2", ("zone", "baseline_deepest_dt_accuracy", "k"),
       "deepest-DT-that-dipped baseline"),
    _e("fault.zone_baseline_lo", "fault", "F2", ("zone", "baseline_deepest_dt_accuracy", "lo")),
    _e("fault.zone_baseline_hi", "fault", "F2", ("zone", "baseline_deepest_dt_accuracy", "hi")),
    _e("fault.zone_errors_upstream", "fault", "F2", ("zone", "error_direction", "upstream"),
       "all engine zone errors are upstream"),
    _e("fault.zone_diff_point", "fault", "IA", ("fault_zone", "difference_engine_minus_baseline", "point"),
       "paired bootstrap over the 100 test faults; added after results, descriptive (IA label)"),
    _e("fault.zone_diff_ci_lo", "fault", "IA", ("fault_zone", "difference_engine_minus_baseline", "ci95", 0)),
    _e("fault.zone_diff_ci_hi", "fault", "IA", ("fault_zone", "difference_engine_minus_baseline", "ci95", 1)),
    _e("fault.mcnemar_b", "fault", "IA", ("fault_zone", "difference_engine_minus_baseline", "mcnemar", "b"),
       "faults the engine gets right and the baseline wrong"),
    _e("fault.mcnemar_c", "fault", "IA", ("fault_zone", "difference_engine_minus_baseline", "mcnemar", "c")),
    _e("fault.mcnemar_p", "fault", "IA", ("fault_zone", "difference_engine_minus_baseline", "mcnemar",
                                          "p_two_sided")),
    _e("fault.type4_k", "fault", "F2", ("type", "accuracy_4class", "k")),
    _e("fault.type4_lo", "fault", "F2", ("type", "accuracy_4class", "lo")),
    _e("fault.type4_hi", "fault", "F2", ("type", "accuracy_4class", "hi")),
    _e("fault.type_merged_k", "fault", "F2", ("type", "accuracy_merged_two_phase", "k"), "LL and LLG merged"),
    _e("fault.no_dip_detected_k", "fault", "F2", ("no_dip", "detected", "k")),
    _e("fault.no_dip_detected_n", "fault", "F2", ("no_dip", "detected", "n")),
    _e("fault.no_dip_flat_baseline_before_clearing", "fault", "F2",
       ("addendum_g", "detected_before_breaker_clears", "flat_baseline_no_dip", "before_breaker_clears"),
       "flat-threshold baseline, no-dip faults detected before the breaker clears"),
    _e("fault.detected_before_breaker", "fault", "F2",
       ("addendum_g", "detected_before_breaker_clears", "engine", "before_breaker_clears")),
    _e("fault.min_head_rho_no_dip", "fault", "F2", ("addendum_g", "rho_margin", "min_head_rho_no_dip_faults"),
       "section 5: the smallest feeder-head rho among no-dip faults; NOT the margin"),
    _e("fault.min_head_rho_at_event", "fault", "F2", ("addendum_g", "rho_margin", "min_at_event")),
    _e("fault.rho_margin_rho_star", "fault", "F2", ("addendum_g", "rho_margin", "rho_star")),

    # ---- balances (Stage 5, v2 theft draw) ----
    _e("balance.annual_estimate_mwh", "balance", "N2", _BAL + ("bottom_up_primary",)),
    _e("balance.annual_truth_h1_h4_mwh", "balance", "N2", _BAL + ("true_energy_theft_h1_h4",)),
    _e("balance.annual_un_netted_C_mwh", "balance", "N2", _BAL + ("un_netted_C",)),
    _e("balance.dt_day_corr_lambda0", "balance", "N2",
       ("balance", "dt", "jul_dec_test", "netted_lambda_0", "all_dt_days", "corr"), "Jul-Dec, all DT-days"),
    _e("balance.feeder_day_bias_kwh", "balance", "IA",
       ("balance", "feeder", "jul_dec_test", "bottom_up_primary", "bias_kwh", "point")),
    _e("balance.feeder_day_bias_ci_lo", "balance", "IA",
       ("balance", "feeder", "jul_dec_test", "bottom_up_primary", "bias_kwh", "ci95", 0)),
    _e("balance.feeder_day_bias_ci_hi", "balance", "IA",
       ("balance", "feeder", "jul_dec_test", "bottom_up_primary", "bias_kwh", "ci95", 1)),

    # ---- Stage 5 detector (Jokar, update variant, leave-one-attack-out) ----
    _e("detector.update_macro_ap_h1_h4", "detector", "N2", _UPD + ("macro_energy_theft_h1_h4", "average_precision"),
       "monthly-update variant (primary)"),
    _e("detector.update_macro_ap_ci_lo", "detector", "IA",
       _UPD_IA + ("ci95", "macro_pre_registered", "average_precision", 0), "cluster bootstrap, 56 source groups"),
    _e("detector.update_macro_ap_ci_hi", "detector", "IA",
       _UPD_IA + ("ci95", "macro_pre_registered", "average_precision", 1)),
    _e("detector.static_macro_ap_h1_h4", "detector", "N2",
       ("jokar", "static", "ungated", "macro_energy_theft_h1_h4", "average_precision"),
       "static variant (ablation); section 5: 0.254 is the update variant"),
    _e("detector.update_precision_at_1pct", "detector", "N2",
       ("jokar", "update", "precision_at_budgets", "macro_energy_theft_h1_h4", "precision_at_0.01"),
       "section 5: equals C1's value on injection 3 by coincidence (see P4 entry)"),
    _e("detector.update_precision_at_1pct_ci_lo", "detector", "IA", _UPD_IA + ("ci95", "budget_1pct", "macro", 0)),
    _e("detector.update_precision_at_1pct_ci_hi", "detector", "IA", _UPD_IA + ("ci95", "budget_1pct", "macro", 1)),
    _e("detector.budget_prevalence_h1_h4", "detector", "N2",
       ("jokar", "update", "precision_at_budgets", "macro_energy_theft_h1_h4", "prevalence"),
       "household-month base rate behind precision at the 1 % budget"),
    *[_e(f"detector.update_ap_{h}", "detector", "N2", _UPD + ("per_fold", h, "pr_curve", "average_precision"),
         "held-out attack " + h) for h in ("h1", "h2", "h3", "h4", "h5", "h6")],
    *[_e(f"detector.pr_prevalence_{h}", "detector", "N2", _UPD + ("per_fold", h, "pr_curve", "prevalence"),
         "household-level base rate of the fold's PR curve") for h in ("h1", "h2", "h3", "h4")],
    _e("detector.honest_day_rate_update", "detector", "N2", ("jokar", "honest_day_flag_rate", "update", "p"),
       "honest households' online Jul-Dec days flagged, pooled over six folds"),
    _e("detector.thieves_total", "detector", "N2", ("injection", "summary", "thieves")),
    _e("detector.households", "detector", "N2", ("injection", "summary", "households")),

    # ---- Phase 4b (C1 against the frozen Stage 5 detector, injection 3) ----
    _e("p4.c1_macro_ap", "phase4b", "P4", _P4M + ("average_precision",)),
    _e("p4.c1_macro_ap_ci_lo", "phase4b", "P4", _P4M + ("ci95", "macro_average_precision", 0)),
    _e("p4.c1_macro_ap_ci_hi", "phase4b", "P4", _P4M + ("ci95", "macro_average_precision", 1)),
    _e("p4.baseline_macro_ap", "phase4b", "P4", ("baseline", "average_precision"), "frozen Stage 5 on injection 3"),
    _e("p4.diff_macro_ap", "phase4b", "P4", _P4D + ("macro_average_precision", "point"),
       "paired cluster bootstrap, 56 source groups"),
    _e("p4.diff_macro_ap_ci_lo", "phase4b", "P4", _P4D + ("macro_average_precision", "ci95", 0)),
    _e("p4.diff_macro_ap_ci_hi", "phase4b", "P4", _P4D + ("macro_average_precision", "ci95", 1)),
    _e("p4.c1_precision_at_1pct", "phase4b", "P4", _P4M + ("precision_at_1pct",),
       "section 5: same value as Stage 5 on the development draw (coincidence)"),
    _e("p4.baseline_precision_at_1pct", "phase4b", "P4", ("baseline", "precision_at_1pct"),
       "injection 3 baseline; keep apart from 0.29938"),
    _e("p4.c1_thieves_found", "phase4b", "P4", _P4M + ("pooled", "thieves_found")),
    _e("p4.baseline_thieves_found", "phase4b", "P4", ("baseline", "pooled", "thieves_found")),
    _e("p4.c1_ap_h5", "phase4b", "P4", ("descriptive", "tariff_shift_h5_h6_ap", "method", "h5")),
    _e("p4.c1_ap_h6", "phase4b", "P4", ("descriptive", "tariff_shift_h5_h6_ap", "method", "h6")),
    _e("p4.baseline_ap_h5", "phase4b", "P4", ("descriptive", "tariff_shift_h5_h6_ap", "baseline", "h5")),
    _e("p4.baseline_ap_h6", "phase4b", "P4", ("descriptive", "tariff_shift_h5_h6_ap", "baseline", "h6")),
    _e("p4.c1_pooled_ap", "phase4b", "P4p", ("pooled", "average_precision", "method", "point"),
       "added after results, descriptive"),
    _e("p4.baseline_pooled_ap", "phase4b", "P4p", ("pooled", "average_precision", "baseline", "point"),
       "added after results, descriptive"),

    # ---- thermal ----
    _e("thermal.peak_theta_h_c", "thermal", "T2", ("reference", "main", "peak_theta_h", "value_c")),
    _e("thermal.peak_dt", "thermal", "T2", ("reference", "main", "peak_theta_h", "dt")),
    _e("thermal.peak_at", "thermal", "T2", ("reference", "main", "peak_theta_h", "at_step")),
    _e("thermal.events_98_main", "thermal", "T2", ("reference", "main", "event_dt_days_total", "2024", "98"),
       "IS 1180 parameter set"),
    _e("thermal.events_98_table_e1", "thermal", "T2",
       ("reference", "table_e1", "event_dt_days_total", "2024", "98"), "IS 2026-7 Table E.1 (55 K) set"),
    _e("thermal.peak_theta_h_table_e1_c", "thermal", "T2", ("reference", "table_e1", "peak_theta_h", "value_c")),
    _e("thermal.persistence_rmse_k", "thermal", "T2",
       ("metrics", "main", "models", "persistence", "hot_spot", "pooled", "all_96", "rmse")),
    _e("thermal.lstm_rmse_k", "thermal", "T2",
       ("metrics", "main", "models", "lstm", "hot_spot", "pooled", "all_96", "rmse")),
    _e("thermal.persistence_minus_lstm_k", "thermal", "T2", _T2B + ("rmse_persistence_minus_lstm_k", "point")),
    _e("thermal.persistence_minus_lstm_ci_lo", "thermal", "T2", _T2B + ("rmse_persistence_minus_lstm_k", "ci95", 0)),
    _e("thermal.persistence_minus_lstm_ci_hi", "thermal", "T2", _T2B + ("rmse_persistence_minus_lstm_k", "ci95", 1)),
    _e("thermal.no_temp_minus_lstm_k", "thermal", "T2", _T2B + ("rmse_lstm_no_temp_minus_lstm_k", "point"),
       "temperature ablation (null)"),
    _e("thermal.no_temp_minus_lstm_ci_lo", "thermal", "T2", _T2B + ("rmse_lstm_no_temp_minus_lstm_k", "ci95", 0)),
    _e("thermal.no_temp_minus_lstm_ci_hi", "thermal", "T2", _T2B + ("rmse_lstm_no_temp_minus_lstm_k", "ci95", 1)),
    _e("thermal.load_temp_corr", "thermal", "T2", ("reference", "load_temperature_correlation", "pooled"),
       "daily mean K_oil vs ERA5 ambient"),

    # ---- Checkpoint V ----
    *[x for v in ("V1", "V2", "V3", "V4", "V5") for x in (
        _e(f"cv.{v}_simulated", "checkpoint_v", "CV", ("V", v, "simulated")),
        _e(f"cv.{v}_emarc", "checkpoint_v", "CV", ("V", v, "emarc_statistic")),
        _e(f"cv.{v}_band_lo", "checkpoint_v", "CV", ("V", v, "band", 0)),
        _e(f"cv.{v}_band_hi", "checkpoint_v", "CV", ("V", v, "band", 1)),
        _e(f"cv.{v}_passed", "checkpoint_v", "CV", ("V", v, "passed")))],
    _e("cv.V6_mean_abs_diff_pct_time", "checkpoint_v", "CV", ("V6", "mean_abs_diff_pct_time")),
    _e("cv.V6_threshold_v1", "checkpoint_v", "CV", ("V6", "threshold_v1_mean_abs_diff_pct_time"),
       "pass rule: no worse than v1's value"),
    _e("cv.V6_passed", "checkpoint_v", "CV", ("V6", "passed")),
    _e("cv.twins_same_dt_share", "checkpoint_v", "CV", ("twins", "share_household_days_with_twin_same_dt"),
       "household-days with an identical curve on the same DT"),
    _e("cv.honest_households", "checkpoint_v", "CV", ("honest_households",)),

    # ---- end-to-end week (Phase 6) ----
    _e("week.telemetry_validated", "week", "W6", ("completeness", "telemetry", "validated")),
    _e("week.bursts_validated", "week", "W6", ("completeness", "bursts", "validated")),
    _e("week.ami_received", "week", "W6", ("completeness", "listener_ami_stats", "received")),
    _e("week.dlq_messages", "week", "W6", ("completeness", "dlq", "messages")),
    _e("week.telemetry_rejected", "week", "W6", ("completeness", "listener_stats", "rejected")),
    _e("week.faults_alerted", "week", "W6", ("faults", "alerted")),
    _e("week.faults_scenario", "week", "W6", ("faults", "scenario")),
    _e("week.lv_alerted", "week", "W6", ("lv_outages", "scenario_outages_alerted")),
    _e("week.lv_device_correct", "week", "W6", ("lv_outages", "device_named_correctly")),
    _e("week.fault_poll_to_alert_p50_ms", "week", "W6", ("faults", "alert_chain_ms", "total_poll_to_alert", "p50")),
    _e("week.fault_poll_to_alert_max_ms", "week", "W6", ("faults", "alert_chain_ms", "total_poll_to_alert", "max")),

    # ---- relay (section 5 relay text; decision D1) ----
    _e("relay.is_a", "relay", "RELAY", ("is_a",), "frozen pickup used by the v2 fault results"),
    _e("relay.ef_is_a", "relay", "RELAY", ("ef_is_a",)),
    _e("relay.tms", "relay", "RELAY", ("tms",)),
    _e("relay.v2_max_head_load_current_a", "relay", "FS2", ("max_head_load_current_year_cache_a",),
       "highest feeder-head load current of the v2 year"),
    _e("relay.v1_peak_carried_in_v2_summary_a", "relay", "FS2", ("max_head_load_current_a",),
       "v1 year's head peak, carried in the v2 fault summary: the relay's basis"),
    _e("relay.is_over_v2_peak", "relay", "FS2", ("checks", "pickup_margin", "is_over_max_load")),
    _e("relay.cv_v2_max_head_load_current_a", "relay", "CV", ("feeder_head", "max_head_load_current_a", "v2")),
    _e("relay.cv_v1_max_head_load_current_a", "relay", "CV", ("feeder_head", "max_head_load_current_a", "v1")),

    # ---- ERA5 point (section 5) ----
    _e("era5.grid_lat", "era5", "ERA5", ("grid_point", "grid_lat")),
    _e("era5.grid_lon", "era5", "ERA5", ("grid_point", "grid_lon")),
    _e("era5.distance_km", "era5", "ERA5", ("grid_point", "distance_km"), "from the target point"),
    _e("era5.target_lat", "era5", "ERA5", ("target", "lat"), "target, not the grid point"),
    _e("era5.target_lon", "era5", "ERA5", ("target", "lon")),
    _e("era5.t2m_min_c", "era5", "ERA5", ("t2m_c", "min")),
    _e("era5.t2m_max_c", "era5", "ERA5", ("t2m_c", "max")),

    # ---- max DT loading (section 5) ----
    _e("loading.dt_634_1_name", "loading", "CV", ("dt_peak_loading_vs_v1", 0, "dt")),
    _e("loading.dt_634_1_v2_max_a_pu", "loading", "CV", ("dt_peak_loading_vs_v1", 0, "v2_max_a_pu"),
       "power-flow DT loading (Layer 1 acceptance, rounded to 3 d.p.)"),
    _e("loading.dt_634_1_v1_max_a_pu", "loading", "CV", ("dt_peak_loading_vs_v1", 0, "v1_max_a_pu")),
    _e("loading.dt_652_1_name", "loading", "CV", ("dt_peak_loading_vs_v1", 3, "dt")),
    _e("loading.dt_652_1_v1_max_a_pu", "loading", "CV", ("dt_peak_loading_vs_v1", 3, "v1_max_a_pu"),
       "v1 maximum DT loading"),

    # ---- the single v1 number (plan section 1) and its v2 counterpart ----
    _e("v1.j1_simulated_within_month_corr_median", "v1_artefact", "N1",
       ("addendum_j", "j1_shape_similarity", "simulated_honest_2024", "within_month_mean_corr", "median"),
       "DATASET v1 (injection 2): the reason v1 was replaced"),
    _e("v1.j1_emarc_within_month_corr_median", "v1_artefact", "N1",
       ("addendum_j", "j1_shape_similarity", "emarc_raw_reference", "within_month_mean_corr", "median"),
       "real eMARC, same addendum J method and block; pair 0.99989 with this, not with 0.512"),
    _e("v2.j1_simulated_within_month_corr_median", "v1_artefact", "N2",
       ("addendum_j", "j1_shape_similarity", "simulated_honest_2024", "within_month_mean_corr", "median"),
       "same method on dataset v2"),
    _e("v2.j1_emarc_within_month_corr_median", "v1_artefact", "N2",
       ("addendum_j", "j1_shape_similarity", "emarc_raw_reference", "within_month_mean_corr", "median")),
]


# Derived by arithmetic from the entries above: (id, group, formula, inputs, function, note)
def _ratio(a, b):
    return a / b


DERIVED = [
    ("derived.relay_is_over_v1_peak", "relay", "relay.is_a / relay.v1_peak_carried_in_v2_summary_a",
     ("relay.is_a", "relay.v1_peak_carried_in_v2_summary_a"), _ratio, "1.2 x the v1 year's peak"),
    ("derived.relay_is_over_v2_peak", "relay", "relay.is_a / relay.v2_max_head_load_current_a",
     ("relay.is_a", "relay.v2_max_head_load_current_a"), _ratio, "must equal relay.is_over_v2_peak"),
    ("derived.relay_ef_over_v1_peak", "relay", "relay.ef_is_a / relay.v1_peak_carried_in_v2_summary_a",
     ("relay.ef_is_a", "relay.v1_peak_carried_in_v2_summary_a"), _ratio, "0.30 x the v1 year's peak"),
    ("derived.relay_is_rederived_from_v2_a", "relay", "1.2 x relay.v2_max_head_load_current_a",
     ("relay.v2_max_head_load_current_a",), lambda a: 1.2 * a, "plan E6a variant (D1 check); not used by any result"),
    ("derived.relay_ef_rederived_from_v2_a", "relay", "0.30 x relay.v2_max_head_load_current_a",
     ("relay.v2_max_head_load_current_a",), lambda a: 0.30 * a, "plan E6a variant; not used by any result"),
    ("derived.rho_margin", "fault", "fault.min_head_rho_no_dip - fault.rho_star",
     ("fault.min_head_rho_no_dip", "fault.rho_star"), lambda a, b: a - b, "the margin itself"),
    ("derived.balance_estimate_error_pct", "balance",
     "100 x (balance.annual_estimate_mwh / balance.annual_truth_h1_h4_mwh - 1)",
     ("balance.annual_estimate_mwh", "balance.annual_truth_h1_h4_mwh"), lambda a, b: 100 * (a / b - 1), ""),
    ("derived.detector_mean_pr_prevalence_h1_h4", "detector", "mean of detector.pr_prevalence_h1..h4",
     tuple(f"detector.pr_prevalence_{h}" for h in ("h1", "h2", "h3", "h4")), lambda *a: sum(a) / len(a),
     "household-level base rate matching the macro AP"),
    ("derived.detector_macro_ap_over_pr_prevalence", "detector",
     "detector.update_macro_ap_h1_h4 / derived.detector_mean_pr_prevalence_h1_h4",
     ("detector.update_macro_ap_h1_h4", "derived.detector_mean_pr_prevalence_h1_h4"), _ratio,
     "AP over its own (household-level) base rate"),
    ("derived.detector_macro_ap_over_budget_prevalence", "detector",
     "detector.update_macro_ap_h1_h4 / detector.budget_prevalence_h1_h4",
     ("detector.update_macro_ap_h1_h4", "detector.budget_prevalence_h1_h4"), _ratio,
     "plan's '20 times prevalence': mixes a household-level AP with a household-month base rate"),
    ("derived.detector_precision_1pct_over_budget_prevalence", "detector",
     "detector.update_precision_at_1pct / detector.budget_prevalence_h1_h4",
     ("detector.update_precision_at_1pct", "detector.budget_prevalence_h1_h4"), _ratio,
     "precision at the 1 % budget over the same household-month base rate"),
    ("derived.precision_coincidence_abs_diff", "detector", "|detector.update_precision_at_1pct - p4.c1_precision_at_1pct|",
     ("detector.update_precision_at_1pct", "p4.c1_precision_at_1pct"), lambda a, b: abs(a - b),
     "0 means the two values are identical"),
    ("derived.thermal_k_limit_over_metered_kp_max", "loading", "1.5 / computed.kp_max_metered",
     ("computed.kp_max_metered",), lambda a: 1.5 / a, "load scale at which the metered K_p reaches 1.5 pu"),
    ("derived.loading_max_v2_pu_all_dts", "loading", "max over DTs and phases of CV dt_peak_loading_vs_v1 v2_max_*_pu",
     (), None, "checks that dt_634_1 phase a is the maximum"),
]


# --------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------
def file_path(short: str) -> Path:
    return ROOT / FILES[short][0]


def load(short: str, _cache: dict = {}):  # noqa: B006 (module cache on purpose)
    if short not in _cache:
        p = file_path(short)
        text = p.read_text(encoding="utf-8")
        _cache[short] = yaml.safe_load(text) if p.suffix in (".yaml", ".yml") else json.loads(text)
    return _cache[short]


def resolve(obj, path):
    for seg in path:
        if isinstance(obj, list):
            if not isinstance(seg, int):
                raise KeyError(f"list index expected, got {seg!r}")
            obj = obj[seg]
        else:
            if seg not in obj:
                raise KeyError(seg)
            obj = obj[seg]
    return obj


def key_str(path) -> str:
    return "".join(f"[{s}]" if isinstance(s, int) else (f".{s}" if i else str(s)) for i, s in enumerate(path))


def sha256_text(p: Path) -> str:
    """CRLF-normalised SHA-256 (as scripts/revision_guard.py), so checkouts agree."""
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_g1() -> None:
    """Guardrail G1: v2 or dataset-independent inputs only, plus the single v1 file."""
    for short, (rel, ds) in FILES.items():
        if ds == "v2" and "_v2" not in rel and not rel.startswith(("results/final/phase4/", "results/final/phase6/")):
            raise SystemExit(f"G1: {short} {rel} is labelled v2 but is not a v2 path")
        if ds == "v1" and rel != "results/layer3/ntl_inj2/summary.json":
            raise SystemExit(f"G1: v1 file other than the permitted one: {rel}")
    for e in ENTRIES:
        if FILES[e["file"]][1] == "v1" and tuple(e["path"][:2]) != V1_ALLOWED_PREFIX:
            raise SystemExit(f"G1: v1 key outside addendum_j.j1_shape_similarity: {e['id']}")
    # files that carry a dataset marker must say v2 (the others are v2 by path or by their phase)
    for short, path in (("F2", ("dataset",)), ("FS2", ("dataset",)), ("N2", ("balance", "dataset")),
                        ("N2", ("jokar", "dataset"))):
        if resolve(load(short), path) != "v2":
            raise SystemExit(f"G1: {short} {key_str(path)} is not v2")
    if not str(load("FS2").get("year_cache", "")).endswith("year_2024_v2"):
        raise SystemExit("G1: FS2 year_cache is not the v2 cache")


def git_tracked(rel: str) -> bool:
    r = subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=ROOT, capture_output=True)
    return r.returncode == 0


# --------------------------------------------------------------------------------------
# computed values (read-only on the frozen v2 frames)
# --------------------------------------------------------------------------------------
def kp_max(frame_rel: str) -> dict:
    """Maximum K_p = I_p / I_r over 2024, the 13 DT meters and 3 phases (thermal engine's own readers)."""
    import numpy as np

    from src.analytics import thermal as T
    idx, cur = T.read_dt_currents(ROOT / frame_rel)
    k = T.load_factor(cur, T.rated_current())
    t, d, p = np.unravel_index(int(np.argmax(k)), k.shape)
    return {"value": float(k[t, d, p]), "dt": T.dt_names()[d], "phase": T.PHASES[p],
            "at_step": str(idx[t]), "steps": int(k.shape[0])}


def computed_values() -> list[dict]:
    out = []
    for kind, rel in V2_FRAMES.items():
        r = kp_max(rel)
        out.append({"id": f"computed.kp_max_{kind}", "group": "loading", "value": r["value"],
                    "file": rel, "key": f"max over steps, DT meters, phases of current_a / i_rated_a "
                                        f"(thermal.read_dt_currents, thermal.rated_current)",
                    "detail": r,
                    "note": f"computed in E0 (new, descriptive): {kind} DT currents; at {r['dt']} phase "
                            f"{r['phase']}, {r['at_step']}"})
    return out


# --------------------------------------------------------------------------------------
# sheet
# --------------------------------------------------------------------------------------
def build_sheet(with_frames: bool = True) -> dict:
    check_g1()
    files = {}
    for short, (rel, ds) in FILES.items():
        p = ROOT / rel
        files[short] = {"path": rel, "dataset": ds, "git_tracked": git_tracked(rel),
                        "sha256_crlf_normalised": sha256_text(p)}
    entries, by_id = [], {}
    for e in ENTRIES:
        v = resolve(load(e["file"]), e["path"])
        row = {"id": e["id"], "group": e["group"], "value": v, "file": FILES[e["file"]][0], "file_short": e["file"],
               "key": key_str(e["path"]), "key_path": e["path"], "note": e["note"]}
        entries.append(row)
        by_id[e["id"]] = v
    computed = computed_values() if with_frames else []
    for c in computed:
        by_id[c["id"]] = c["value"]
    derived = []
    for id_, group, formula, inputs, fn, note in DERIVED:
        if id_ == "derived.loading_max_v2_pu_all_dts":
            rows = load("CV")["dt_peak_loading_vs_v1"]
            val = max(r[f"v2_max_{p}_pu"] for r in rows for p in "abc")
            arg = [(r["dt"], p) for r in rows for p in "abc" if r[f"v2_max_{p}_pu"] == val]
            note = f"{note}; attained at {arg}"
        else:
            if any(i not in by_id for i in inputs):
                continue          # computed inputs skipped when frames are not read
            val = fn(*(by_id[i] for i in inputs))
        by_id[id_] = val
        derived.append({"id": id_, "group": group, "value": val, "formula": formula, "inputs": list(inputs),
                        "note": note})
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return {"label": "E0 numbers sheet, dataset v2 (after review; no engine re-run). Values read by key from the "
                     "files below; derived values are arithmetic on them; computed values are read-only maxima "
                     "on the frozen v2 meter frames.",
            "plan": "results/final/revision/paper_revision_plan.md sections 4 (E0) and 5",
            "generated_by": "scripts/revision_numbers.py", "code_commit_at_generation": head,
            "files": files, "entries": entries, "derived": derived, "computed": computed}


def _fmt(v) -> str:
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return str(v)
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        if v == 0:
            return "0"
        if abs(v) < 1e-3:
            return f"{v:.3g}"
        digits = max(0, 4 - int(math.floor(math.log10(abs(v)))) - 1)
        return f"{v:.{min(digits, 6)}f}"
    return json.dumps(v)


GROUP_TITLES = {
    "fault": "Fault engine (test half, 100 faults + 100 quiet windows)",
    "balance": "Energy balances (Stage 5, v2 theft draw)",
    "detector": "Stage 5 per-customer detector (Jokar, leave-one-attack-out, Jul-Dec)",
    "phase4b": "Phase 4b: C1 against the frozen Stage 5 detector (injection 3)",
    "thermal": "Thermal engine",
    "checkpoint_v": "Checkpoint V (dataset v2 against real eMARC data)",
    "week": "End-to-end week (Phase 6)",
    "relay": "Relay settings (section 5 relay text; decision D1)",
    "era5": "ERA5 ambient (section 5)",
    "loading": "Maximum DT loading (section 5)",
    "v1_artefact": "The single v1 number (plan section 1) and its v2 counterpart",
}


def write_md(sheet: dict) -> str:
    L = ["# E0 numbers sheet (dataset v2)", "",
         "Generated by `scripts/revision_numbers.py sheet`; do not edit by hand. Machine-readable copy:",
         "`numbers.json` (full precision, key paths, input SHA-256). \"Value\" is the stored value rounded for",
         "reading (4 significant digits; integers and strings as stored); quote the full value from",
         "`numbers.json` if more digits are needed. Every row is checked by",
         "`tests/revision/test_revision_numbers.py`.", "",
         "Files (short name, path, dataset, tracked in git):", "",
         "| Short | File | Dataset | Tracked |", "|---|---|---|---|"]
    for s, f in sheet["files"].items():
        L.append(f"| `{s}` | `{f['path']}` | {f['dataset']} | {'yes' if f['git_tracked'] else 'no (git-ignored; hash-guarded)'} |")
    for g, title in GROUP_TITLES.items():
        rows = [e for e in sheet["entries"] if e["group"] == g]
        drows = [d for d in sheet["derived"] if d["group"] == g]
        crows = [c for c in sheet["computed"] if c["group"] == g]
        if not (rows or drows or crows):
            continue
        L += ["", f"## {title}", "", "| Id | Value | File | Key | Note |", "|---|---|---|---|---|"]
        for e in rows:
            L.append(f"| {e['id']} | {_fmt(e['value'])} | `{e['file_short']}` | `{e['key']}` | {e['note']} |")
        for c in crows:
            L.append(f"| {c['id']} | {_fmt(c['value'])} | `{c['file']}` | {c['key']} | {c['note']} |")
        for d in drows:
            L.append(f"| {d['id']} | {_fmt(d['value'])} | derived | `{d['formula']}` | {d['note']} |")
    return "\n".join(L) + "\n"


HEADLINE_IDS = [
    "fault.zone_k", "fault.zone_baseline_k", "fault.zone_diff_point", "fault.zone_diff_ci_lo", "fault.zone_diff_ci_hi",
    "fault.mcnemar_b", "fault.mcnemar_c", "fault.mcnemar_p", "fault.type4_k", "fault.no_dip_detected_k",
    "fault.min_head_rho_no_dip", "fault.rho_star",
    "balance.annual_estimate_mwh", "balance.annual_truth_h1_h4_mwh", "balance.annual_un_netted_C_mwh",
    "balance.dt_day_corr_lambda0",
    "detector.update_macro_ap_h1_h4", "detector.update_macro_ap_ci_lo", "detector.update_macro_ap_ci_hi",
    "detector.static_macro_ap_h1_h4", "detector.update_precision_at_1pct", "detector.budget_prevalence_h1_h4",
    "detector.honest_day_rate_update",
    "p4.c1_macro_ap", "p4.baseline_macro_ap", "p4.diff_macro_ap", "p4.diff_macro_ap_ci_lo", "p4.diff_macro_ap_ci_hi",
    "p4.c1_precision_at_1pct", "p4.baseline_precision_at_1pct", "p4.c1_thieves_found", "p4.baseline_thieves_found",
    "thermal.peak_theta_h_c", "thermal.events_98_main", "thermal.events_98_table_e1",
    "thermal.persistence_minus_lstm_k", "thermal.persistence_minus_lstm_ci_lo", "thermal.persistence_minus_lstm_ci_hi",
    "cv.V3_simulated", "cv.V3_emarc", "cv.V6_mean_abs_diff_pct_time", "cv.twins_same_dt_share",
    "relay.is_a", "relay.v1_peak_carried_in_v2_summary_a", "relay.v2_max_head_load_current_a",
    "era5.grid_lat", "era5.grid_lon", "loading.dt_634_1_v2_max_a_pu",
    "v1.j1_simulated_within_month_corr_median", "v1.j1_emarc_within_month_corr_median",
    "derived.relay_is_over_v1_peak", "derived.relay_is_over_v2_peak", "derived.rho_margin",
    "derived.detector_macro_ap_over_pr_prevalence", "derived.detector_macro_ap_over_budget_prevalence",
    "computed.kp_max_metered", "computed.kp_max_true",
]


def write_results(sheet: dict) -> dict:
    vals = {e["id"]: (e["value"], f"{e['file']} :: {e['key']}") for e in sheet["entries"]}
    vals.update({d["id"]: (d["value"], f"derived: {d['formula']}") for d in sheet["derived"]})
    vals.update({c["id"]: (c["value"], f"computed: {c['file']}") for c in sheet["computed"]})
    return {"exp": "E0", "label": "headline numbers of the E0 sheet; full list in numbers.json",
            "headline": {i: {"value": vals[i][0], "source": vals[i][1]} for i in HEADLINE_IDS if i in vals}}


def cmd_sheet(args) -> int:
    sheet = build_sheet(with_frames=not args.no_frames)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "numbers.json").write_text(json.dumps(sheet, indent=1), encoding="utf-8")
    (OUT / "numbers.md").write_text(write_md(sheet), encoding="utf-8")
    (OUT / "results.json").write_text(json.dumps(write_results(sheet), indent=1), encoding="utf-8")
    print(f"E0 sheet: {len(sheet['entries'])} entries, {len(sheet['derived'])} derived, "
          f"{len(sheet['computed'])} computed -> {OUT.relative_to(ROOT).as_posix()}")
    return 0


# --------------------------------------------------------------------------------------
# timeline (git log only)
# --------------------------------------------------------------------------------------
# (commit, phrase that must occur in the commit message, what it records).  The "what" column is a
# plain paraphrase of the quoted phrase; the script fails if a phrase is not in the message.
TIMELINE = [
    ("9d7602f", "relay config", "Relay settings file created (config/relay.yaml; Is = 1.2 x the v1 year's head peak)."),
    ("2a20a56", "Jokar detector test run", "v1 Stage 2 detector test run (Jul-Dec, once)."),
    ("cdc1c67", "Jokar diagnostic: share of days flagged by calendar month",
     "Addendum H (post-hoc): share of honest households' days flagged by calendar month."),
    ("f3c91d7", "Merge pull request #6", "GitHub merge of the Layer 3 branch (committer GitHub)."),
    ("5a92def", "detector test on injection 2", "v1 Stage 4 detector test on injection 2, scored once."),
    ("5102e77", "J1 shape similarity within household-",
     "Addendum J (post-hoc): within-month shape similarity of simulated honest households against raw eMARC; "
     "writes addendum_j to results/layer3/ntl_inj2/summary.json (0.99989 against 0.5102)."),
    ("a04b6d6", "Merge pull request #7", "GitHub merge containing addendum J (committer GitHub)."),
    ("1d3f821", "Stage 5 step A (no v2 data generated)",
     "Dataset v2 step A: validation bands (results/layer3_v2/validation_bands.json) committed before any "
     "v2 data was generated; V1 uses the addendum J1 method."),
    ("fe56de6", "day-selection generator", "Dataset v2 step B: generator."),
    ("aa2d7a0", "freeze the data model (rule Z10) before generation",
     "Data model frozen in config/dataset_v2.yaml before generation."),
    ("00e75cb", "Approved deviations, set before any rerun result",
     "Amendment C1: household counts made diversity-aware after Layer 1 acceptance stopped on DT 652 above "
     "1.5 pu; before any Checkpoint V value."),
    ("7131075", "Two targets FAILED under their pre-set rules",
     "Checkpoint V: V1, V2, V4, V5 pass; V3 and V6 fail; data model not changed."),
    ("8298b96", "fault engine on dataset v2, parameters frozen on the tuning half", "v2 fault engine frozen."),
    ("64692b8", "fault engine test half on dataset v2, run once", "v2 fault engine test half, run once."),
    ("3d477f3", "theft detector on dataset v2 frozen on January-June", "v2 detector frozen."),
    ("5ba8fae", "theft detector July-December test on dataset v2, run once", "v2 detector test, run once."),
    ("0e5cf5f", "Merge pull request #9", "GitHub merge of feat/dataset-v2 into main (committer GitHub)."),
]


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def timeline_rows() -> list[dict]:
    rows = []
    for c, phrase, what in TIMELINE:
        fmt = "%H%x1f%h%x1f%ad%x1f%an%x1f%cn%x1f%cd%x1f%s%x1f%B"
        full, short, ad, an, cn, cd, subj, body = _git("show", "-s", f"--format={fmt}", "--date=iso-strict",
                                                       c).split("\x1f", 7)
        if phrase not in " ".join(body.split()):
            raise SystemExit(f"timeline: phrase not in the message of {c}: {phrase!r}")
        rows.append({"commit": short, "full": full, "author_date": ad, "committer": cn, "committer_date": cd,
                     "subject": subj, "phrase": phrase, "what": what})
    return rows


def ancestry_checks() -> list[tuple[str, str, bool]]:
    out = []
    for a, b in (("5102e77", "a04b6d6"), ("5102e77", "1d3f821"), ("1d3f821", "aa2d7a0"), ("aa2d7a0", "7131075"),
                 ("7131075", "0e5cf5f")):
        r = subprocess.run(["git", "merge-base", "--is-ancestor", a, b], cwd=ROOT)
        out.append((a, b, r.returncode == 0))
    return out


def j_value_at_commit() -> tuple[float, float]:
    d = json.loads(_git("show", "5102e77:results/layer3/ntl_inj2/summary.json"))
    j = d["addendum_j"]["j1_shape_similarity"]
    return (j["simulated_honest_2024"]["within_month_mean_corr"]["median"],
            j["emarc_raw_reference"]["within_month_mean_corr"]["median"])


def bands_created_at_commit() -> str:
    d = json.loads(_git("show", "1d3f821:results/layer3_v2/validation_bands.json"))
    return f"stage: \"{d['stage']}\"; created: \"{d['created']}\""


def commits_between(a: str, b: str) -> list[str]:
    """Commits on any ref whose author date lies strictly between those of ``a`` and ``b``."""
    ta = int(_git("show", "-s", "--format=%at", a).strip())
    tb = int(_git("show", "-s", "--format=%at", b).strip())
    out = []
    for line in _git("log", "--all", "--format=%at %h %s").splitlines():
        t, h, s = line.split(" ", 2)
        if ta < int(t) < tb:
            out.append(f"{h} {s}")
    return out


def cmd_timeline(args) -> int:
    rows = timeline_rows()
    anc = ancestry_checks()
    gap = commits_between("a04b6d6", "1d3f821")
    jv = j_value_at_commit()
    bands = bands_created_at_commit()
    L = ["# Response-letter timeline (from git only)", "",
         "Generated by `scripts/revision_numbers.py timeline` from `git show` and `git merge-base`; do not edit by",
         "hand. Dates are git author dates (IST, as recorded by the committer's clock); commits whose committer is",
         "`GitHub` are merges made on GitHub, whose committer date is GitHub's. Each row's \"Phrase\" occurs",
         "verbatim in that commit's message (the script stops otherwise); \"What\" paraphrases it.", "",
         "| Author date | Commit | Committer | Subject | Phrase in the message | What |",
         "|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['author_date']} | `{r['commit']}` | {r['committer']} | {r['subject']} | \"{r['phrase']}\" "
                 f"| {r['what']} |")
    L += ["", "## Checks", "",
          f"- Value written by `5102e77` (read with `git show 5102e77:results/layer3/ntl_inj2/summary.json`): "
          f"simulated v1 median {jv[0]!r}, raw eMARC median {jv[1]!r} "
          "(`addendum_j.j1_shape_similarity.<source>.within_month_mean_corr.median`).",
          f"- Validation bands as committed in `1d3f821`: {bands}.",
          "- Ancestry (`git merge-base --is-ancestor A B`):"]
    L += [f"  - `{a}` is {'an' if ok else 'NOT an'} ancestor of `{b}`" for a, b, ok in anc]
    L += ["", "## What git cannot confirm", "",
          "- `docs/Layer3_plan.md` is git-ignored (`.gitignore` line `/docs/`). Its section 8 heading says the v2",
          "  plan was \"proposed 28 Oct; decisions recorded 18 Nov; steps A-C run 19-20 Nov\", and the same",
          "  section says the paper was submitted on 18 Nov before v2 ran. None of these dates can be confirmed",
          "  from git. Commits on any ref with an author date strictly between `a04b6d6` (2026-11-11) and",
          f"  `1d3f821` (2026-11-20): {len(gap)}" + (f" ({'; '.join(gap)})." if gap else "."),
          "- Git author dates are set by the committer's machine and are not signed; only the GitHub merge",
          "  commits carry a date written by a third party.",
          "- The commit messages state what was run; they do not state findings. What addendum H or J showed",
          "  is in the result files of those commits, not in the messages."]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "response_timeline.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"timeline: {len(rows)} commits -> {(OUT / 'response_timeline.md').relative_to(ROOT).as_posix()}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["sheet", "timeline", "all"])
    ap.add_argument("--no-frames", action="store_true", help="skip the two K_p maxima read from the v2 frames")
    a = ap.parse_args(argv)
    rc = 0
    if a.cmd in ("sheet", "all"):
        rc |= cmd_sheet(a)
    if a.cmd in ("timeline", "all"):
        rc |= cmd_timeline(a)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
