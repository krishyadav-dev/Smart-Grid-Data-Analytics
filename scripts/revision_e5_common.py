"""E5 (paper revision, plan results/final/revision/paper_revision_plan.md section 4 E5): measurement
non-idealities.  The frozen design (levels, seeds, models, breakpoint rules) and the pure perturbation
functions shared by ``revision_e5_faults.py`` and ``revision_e5_balances.py``.

Nothing here reads data.  The design is written to ``results/revision/e5/preregistration.json`` by
``revision_e5_faults.py design`` and committed before any perturbed run is scored (plan G5); both run
scripts refuse to score if the committed file differs from :data:`DESIGN`.

Sources (full citations in results/revision/e5/references.md):
- IS 14697:1999 Table 11, PDF p. 15: class 0.5S percentage-error limits, +/-0.5 % at
  0.05 I_b <= I <= I_max, PF 1; +/-1.0 % at 0.01 I_b <= I < 0.05 I_b.  IS 16444 (Part 2):2017 Cl. 6.1
  (PDF p. 6) puts the metrology of transformer-operated smart meters under IS 14697.  CEA Metering
  Regulations 2019 amendment, Schedule Part I para (2): DT (energy accounting) and 11 kV meters 0.5S.
- IS 14697:1999 Cl. 11.7, PDF p. 16: repeatability of error, class 0.5S, 0.25 (dispersion method).
- IEC 61000-4-30 Class A, as summarised by Fluke (2018): voltage uncertainty 0.1 % of the declared
  input voltage; time-clock uncertainty +/-20 ms at 50 Hz.  The standard itself was not read.
Every level is an [our choice] sweep bracketing these values; the noise, gain and jitter models are
assumptions, not taken from a source.
"""

from __future__ import annotations

import copy
from typing import Iterable

import numpy as np

BASE_SEED = 20261228
N_SEEDS = 5
SEEDS = tuple(range(N_SEEDS))

# --------------------------------------------------------------------------------------------------
# Frozen design (pre-registration).  Changing anything here after the pre-registration commit makes
# the run scripts refuse to score.
# --------------------------------------------------------------------------------------------------

FAULT_SWEEPS = {
    # name: (code for the seed, levels, unit, model)
    "noise": {"code": 1, "levels": [0.1, 0.2, 0.5, 1.0, 2.0, 5.0], "unit": "% RMS of reading",
              "model": "every 10 ms RMS sample of V and I, every phase and meter, times (1 + s e), "
                       "e ~ N(0, 1) independent; clipped at 0; applied to the full-precision record "
                       "(pre-window included) before Layer 1 encoding; zero stays zero"},
    "gain": {"code": 2, "levels": [0.2, 0.5, 1.0, 2.0, 5.0], "unit": "% half-width",
             "model": "one constant gain 1 + g per physical meter, phase and quantity (V, I), "
                      "g ~ U(-G, +G), drawn once per seed and applied to every event; 0.5 = class 0.5S "
                      "limit (IS 14697 Table 11, applied to V and I separately [our choice])"},
    "jitter": {"code": 3, "levels": [5, 10, 20, 50], "unit": "ms half-width",
               "model": "the record's first-sample time t_start of every meter and event shifted by an "
                        "integer number of ms drawn from U{-J, ..., +J}, independently per meter and event"},
    "missing_dt": {"code": 4, "levels": [1, 2, 3], "unit": "DT bursts missing per event",
                   "model": "per event, k of the 13 DT-meter records drawn uniformly without replacement "
                            "are never delivered (no document)"},
    "missing_head": {"code": 5, "levels": [1], "unit": "feeder-head burst missing (every event)",
                     "model": "the feeder-head record of every event is never delivered; deterministic, "
                              "one run"},
    "combined": {"code": 6, "levels": [1], "unit": "one combined scenario",
                 "model": "noise 0.5 % + gain 0.5 % + jitter 20 ms together, drawn in that order from one "
                          "generator"},
}
COMBINED = {"noise": 0.5, "gain": 0.5, "jitter": 20}

BALANCE_SWEEPS = {
    "drift": {"code": 11, "levels": [0.25, 0.5, 1.0, 2.0], "unit": "% half-width of the end-of-year gain",
              "model": "per physical meter (feeder head and 13 DT meters) the gain moves linearly in time "
                       "from its frozen v2 value g0 (1 Jan 00:00) to g1 ~ U(1 - D, 1 + D) (31 Dec 23:45); "
                       "the metered P is multiplied by g(t) / g0.  With D <= 0.5 every gain stays within "
                       "class 0.5S all year (both ends are inside +/-0.5 %); 1.0 and 2.0 are beyond class.  "
                       "g0 = median metered / true P of the meter (perturbation side only; the engine "
                       "never reads gains)"},
    "missing_dt_days": {"code": 12, "levels": [1.0, 2.0, 5.0, 10.0], "unit": "% of DT-days",
                        "model": "this share of the 13 x 366 DT-days drawn uniformly without replacement; "
                                 "every 15-min DT-meter energy of a drawn DT-day is missing (NaN)"},
}
BALANCE_RULES = {
    "frozen_engine": "ntl_engine.balance_estimates unchanged: its daily() sum treats a missing DT-day as "
                     "0 kWh (pandas sum of all-NaN = 0); the result is reported as the frozen engine's",
    "skip_and_scale": "[our choice, written before scoring] the engine's DT-day netted estimates "
                      "(ntl_dt at lambda_assumed 0) on missing DT-days are dropped; each DT's annual sum "
                      "over its present days is scaled by 366 / present days; the feeder estimate is the "
                      "sum over DTs",
}

FAULT_METRICS = ("detected", "quiet_windows_with_alarm", "false_positive_alerts", "faults_split",
                 "type_correct", "zone_correct", "no_dip_detected", "rejected_documents")
BREAKPOINT_RULES = {
    "first_change": "smallest level (ascending) at which at least one seed's count differs from the "
                    "unperturbed run's count",
    "median_outside_baseline_interval": "smallest level at which the median over seeds of the proportion "
                                        "lies outside the unperturbed run's Wilson 95 % interval",
}

DESIGN = {
    "experiment": "E5 measurement non-idealities (paper revision, after review)",
    "plan": "results/final/revision/paper_revision_plan.md section 4 E5",
    "dataset": "v2",
    "base_seed": BASE_SEED,
    "seeds_per_level": N_SEEDS,
    "seed_rule": "numpy.random.default_rng([base_seed, sweep code, level index, seed index]); "
                 "missing_head uses seed index 0 only",
    "faults": {
        "inputs": {"records": "results/faults_2024_v2/event_records.npz",
                   "labels": "results/faults_2024_v2/fault_events.parquet",
                   "split": "config/fault_split.yaml (faults_test + quiet_test, 200 events)",
                   "params": "config/layer3_params_v2.yaml (frozen; rho* 2.0, coincidence 1, tol 0.10, "
                             "delta 1.75)",
                   "relay": "config/relay.yaml"},
        "pipeline": "perturbed EventRecord -> Layer 1 registers -> Layer 2 poller -> listener "
                    "(src/offline_pipeline.OfflinePipeline), one record at a time; a listener rejection "
                    "is counted and the record is dropped",
        "sweeps": FAULT_SWEEPS, "combined": COMBINED,
        "metrics": list(FAULT_METRICS),
        "metric_definitions": {
            "detected": "evaluate.detection_metrics recall k (of 100 test faults)",
            "quiet_windows_with_alarm": "evaluate.detection_metrics quiet_windows_with_alarm k (of 100)",
            "false_positive_alerts": "evaluate.detection_metrics false_positives (alerts not inside a "
                                     "test-fault window)",
            "faults_split": "evaluate.detection_metrics faults_with_more_than_one_alert",
            "type_correct": "evaluate.type_metrics accuracy_4class k (over detected faults)",
            "zone_correct": "evaluate.zone_metrics accuracy k (over detected faults)",
            "no_dip_detected": "evaluate.no_dip_metrics detected k / no_dip_faults",
            "rejected_documents": "listener rejections (records dropped)"},
        "breakpoints": BREAKPOINT_RULES,
        "reproduction_check": "the unperturbed run must give detection 100/100, quiet 0/100, type 90, "
                              "zone 91 (results/layer3_v2/fault/summary.json); otherwise stop",
    },
    "balances": {
        "inputs": {"frame": "results/year_2024_v2/meter_frame_metered.parquet",
                   "true_frame": "results/year_2024_v2/meter_frame_true.parquet (g0 only)",
                   "household_daily": "results/year_2024_v2/household_daily.parquet",
                   "consumer_index": "results/layer3_v2/ntl/consumer_index.parquet",
                   "truth": "evaluate.theft_truth(results/year_2024_v2) (h1-h4)"},
        "engine": "ntl_engine.balance_estimates(frame, hh, idx, ltech=None, lambdas_assumed=(0.0,), "
                  "dt_energy_15min=<perturbed DT energies>, offline='neighbour'); primary estimate "
                  "bottom_up (A2) as Stage 5; L^_tech not used by bottom_up and not re-run",
        "sweeps": BALANCE_SWEEPS, "rules": BALANCE_RULES,
        "metrics": ["annual bottom-up estimate (MWh) and its error against the h1-h4 truth (MWh, %)",
                    "un-netted C (MWh)", "Jul-Dec DT-day bias / MAE (evaluate.score_dt, netted lambda 0)"],
        "reproduction_check": "the unperturbed run must give the Stage 5 annual bottom-up estimate "
                              "171.90 MWh against 169.78 MWh truth (results/layer3_v2/ntl/summary.json "
                              "balance.annual_mwh.year) to 0.01 MWh; otherwise stop",
    },
}


def rng_for(code: int, level_index: int, seed_index: int) -> np.random.Generator:
    return np.random.default_rng([BASE_SEED, int(code), int(level_index), int(seed_index)])


# --------------------------------------------------------------------------------------------------
# Fault records: records are lists of dicts {"trigger", "load_id", "rec"} (rec = meter_server.EventRecord)
# --------------------------------------------------------------------------------------------------

def _copy_rec(rec):
    r = copy.copy(rec)
    r.voltage_v = np.array(rec.voltage_v, float, copy=True)
    r.current_a = np.array(rec.current_a, float, copy=True)
    return r


def add_noise(items: list[dict], sigma_pct: float, rng: np.random.Generator) -> list[dict]:
    """Multiplicative Gaussian noise on every sample of V and I (zero stays zero)."""
    s = sigma_pct / 100.0
    out = []
    for it in items:
        r = _copy_rec(it["rec"])
        r.voltage_v = np.clip(r.voltage_v * (1.0 + s * rng.standard_normal(r.voltage_v.shape)), 0.0, None)
        r.current_a = np.clip(r.current_a * (1.0 + s * rng.standard_normal(r.current_a.shape)), 0.0, None)
        out.append({**it, "rec": r})
    return out


def draw_gains(load_ids: Iterable[str], half_width_pct: float, rng: np.random.Generator) -> dict:
    """{load_id: (gain_v (3,), gain_i (3,))}, each 1 + U(-G, +G) %."""
    g = half_width_pct / 100.0
    return {lid: (1.0 + rng.uniform(-g, g, 3), 1.0 + rng.uniform(-g, g, 3)) for lid in sorted(load_ids)}


def apply_gains(items: list[dict], gains: dict) -> list[dict]:
    out = []
    for it in items:
        if it["load_id"] not in gains:
            out.append(it)
            continue
        gv, gi = gains[it["load_id"]]
        r = _copy_rec(it["rec"])
        r.voltage_v = r.voltage_v * gv[None, :]
        r.current_a = r.current_a * gi[None, :]
        out.append({**it, "rec": r})
    return out


def add_jitter(items: list[dict], half_width_ms: int, rng: np.random.Generator) -> list[dict]:
    """Shift every record's t_start by an integer ms offset ~ U{-J..J} (per meter and event)."""
    import pandas as pd
    out = []
    for it in items:
        r = _copy_rec(it["rec"])
        d = int(rng.integers(-int(half_width_ms), int(half_width_ms) + 1))
        r.t_start = pd.Timestamp(r.t_start) + pd.Timedelta(milliseconds=d)
        out.append({**it, "rec": r, "jitter_ms": d})
    return out


def drop_dt(items: list[dict], k: int, dt_ids: list[str], rng: np.random.Generator) -> list[dict]:
    """Per event, drop k DT-meter records chosen uniformly without replacement."""
    by_ev: dict[int, list[str]] = {}
    for ev in sorted({int(it["rec"].event_id) for it in items}):
        by_ev[ev] = list(rng.choice(sorted(dt_ids), size=int(k), replace=False))
    return [it for it in items if it["load_id"] not in by_ev[int(it["rec"].event_id)]]


def drop_head(items: list[dict], head_id: str) -> list[dict]:
    return [it for it in items if it["load_id"] != head_id]


def perturb(items: list[dict], sweep: str, level, level_index: int, seed_index: int,
            head_id: str, dt_ids: list[str], physical_ids: list[str]) -> list[dict]:
    """One pre-registered perturbation of the record list (inputs are never modified)."""
    code = FAULT_SWEEPS[sweep]["code"]
    rng = rng_for(code, level_index, seed_index)
    if sweep == "noise":
        return add_noise(items, float(level), rng)
    if sweep == "gain":
        return apply_gains(items, draw_gains(physical_ids, float(level), rng))
    if sweep == "jitter":
        return add_jitter(items, int(level), rng)
    if sweep == "missing_dt":
        return drop_dt(items, int(level), dt_ids, rng)
    if sweep == "missing_head":
        return drop_head(items, head_id)
    if sweep == "combined":
        x = add_noise(items, COMBINED["noise"], rng)
        x = apply_gains(x, draw_gains(physical_ids, COMBINED["gain"], rng))
        return add_jitter(x, COMBINED["jitter"], rng)
    raise ValueError(sweep)


# --------------------------------------------------------------------------------------------------
# Balances
# --------------------------------------------------------------------------------------------------

def drift_factors(index, meters: list[str], g0: dict, half_width_pct: float,
                  rng: np.random.Generator):
    """(steps x meters) factor g(t) / g0 with g linear from g0 at the first step to g1 ~ U(1-D, 1+D)
    at the last; returns (DataFrame, {meter: g1})."""
    import pandas as pd
    d = half_width_pct / 100.0
    g1 = {m: 1.0 + float(rng.uniform(-d, d)) for m in meters}
    idx = pd.DatetimeIndex(index)
    w = ((idx - idx[0]) / (idx[-1] - idx[0])).to_numpy(float)
    cols = {m: (g0[m] + (g1[m] - g0[m]) * w) / g0[m] for m in meters}
    return pd.DataFrame(cols, index=idx), g1


def missing_dt_days(days, dts: list[str], share_pct: float, rng: np.random.Generator):
    """Boolean (days x DTs) DataFrame, True = the DT-day is missing; round(share x cells) cells."""
    import pandas as pd
    days = pd.DatetimeIndex(days)
    n = len(days) * len(dts)
    k = int(round(share_pct / 100.0 * n))
    flat = np.zeros(n, bool)
    flat[rng.choice(n, size=k, replace=False)] = True
    return pd.DataFrame(flat.reshape(len(days), len(dts)), index=days, columns=list(dts))


def skip_and_scale(ntl_dt, missing):
    """[our choice] per DT: sum over present DT-days x (days / present days); feeder = sum over DTs."""
    m = missing.reindex(index=ntl_dt.index, columns=ntl_dt.columns).fillna(False).to_numpy(bool)
    x = ntl_dt.to_numpy(float).copy()
    x[m] = np.nan
    present = (~m).sum(axis=0)
    per_dt = np.nansum(x, axis=0) * (len(x) / np.maximum(present, 1))
    return float(per_dt.sum()), dict(zip(ntl_dt.columns, per_dt.tolist()))
