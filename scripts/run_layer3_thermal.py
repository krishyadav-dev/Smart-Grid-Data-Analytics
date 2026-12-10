"""Layer 3 thermal engine: entry point (Stage 3 run sheet).

Commands (PowerShell)::

    python scripts/run_layer3_thermal.py annex-e        # step A: acceptance test + step-size table
    python scripts/run_layer3_thermal.py reference      # step B: reference trajectories, counts, correlation
    python scripts/run_layer3_thermal.py select         # step C: LSTM size on April origins -> freeze
    python scripts/run_layer3_thermal.py --dataset v2 decide   # v2 F2: owner's rule on the stored selection -> freeze
    python scripts/run_layer3_thermal.py test           # step D: walk-forward test run, once
    python scripts/run_layer3_thermal.py evaluate       # step E: metrics and paired bootstrap

Outputs under ``results/layer3/thermal/`` (``summary.json``).
Labels are read through :mod:`src.analytics.evaluate` only.

``--dataset v2`` (Stage 5.3, before the subcommand): the same steps on dataset v2
(``results/year_2024_v2/``), outputs ``results/layer3_v2/thermal/``, frozen size in
``config/layer3_thermal_params_v2.yaml`` (v1's file untouched).  The LSTM takes the ERA5
Delhi temperature (history and day D, V-c; :func:`forecast.features`); no holiday flag (run
sheet §9).  ``select`` trains all 12 candidates (direct and residual, the Stage 3 grid) with
temperature; ``test`` also trains the ablation, the frozen architecture without temperature
(``lstm_no_temp``), identically; ``evaluate`` adds it to the paired bootstrap.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from src.analytics import evaluate as V  # noqa: E402
from src.analytics import forecast as F  # noqa: E402
from src.analytics import thermal as T  # noqa: E402
from src.data_source.config import YEAR_CACHE_DIR  # noqa: E402

OUT = ROOT / "results" / "layer3" / "thermal"
PARAMS = ROOT / "config" / "layer3_thermal_params.yaml"
FRAME = YEAR_CACHE_DIR / "meter_frame_metered.parquet"
DTS = YEAR_CACHE_DIR / "dts.parquet"
SUMMARY = OUT / "summary.json"
YEAR_DIR = YEAR_CACHE_DIR
DATASET = "v1"


def set_dataset(ds: str) -> None:
    """Point every path at dataset ``ds`` (v2: Stage 5.3)."""
    global OUT, PARAMS, FRAME, DTS, SUMMARY, YEAR_DIR, DATASET, FORECASTS_TEST
    if ds not in ("v1", "v2"):
        raise ValueError(ds)
    DATASET = ds
    YEAR_DIR = YEAR_CACHE_DIR if ds == "v1" else ROOT / "results" / "year_2024_v2"
    OUT = ROOT / "results" / ("layer3" if ds == "v1" else "layer3_v2") / "thermal"
    PARAMS = ROOT / "config" / ("layer3_thermal_params.yaml" if ds == "v1" else "layer3_thermal_params_v2.yaml")
    FRAME = YEAR_DIR / "meter_frame_metered.parquet"
    DTS = YEAR_DIR / "dts.parquet"
    SUMMARY = OUT / "summary.json"
    FORECASTS_TEST = OUT / "forecasts_test.npz"


def use_temperature() -> bool:
    return DATASET == "v2"
ANNEX_E_DT_TABLE = (1.0, 0.5, 0.25, 0.1, 0.01)     # the step-size table of the 28 Oct stop


def _write_summary(key: str, value) -> None:
    s = json.loads(SUMMARY.read_text(encoding="utf-8")) if SUMMARY.exists() else {}
    s[key] = value
    SUMMARY.write_text(json.dumps(s, indent=2, default=str), encoding="utf-8")


def _annex_e_exact() -> dict:
    """The same equations solved exactly over each constant-load interval (the Dt -> 0 limit)."""
    p, ta = T.annex_e_params(), T.ANNEX_E_THETA_A
    s = T.steady_state(p, T.ANNEX_E_K[0], T.ANNEX_E_K[0], ta)
    taus = (p.k11 * p.tau_o, p.k22 * p.tau_w, p.tau_o / p.k22)
    out, x = {}, (s.theta_o, s.dh1, s.dh2)
    for k, dur, t_end in ((T.ANNEX_E_K[1], T.ANNEX_E_STEP_MIN, 30),
                          (T.ANNEX_E_K[2], T.ANNEX_E_END_MIN - T.ANNEX_E_STEP_MIN, 1440)):
        oil, h1, h2 = T.ultimate(p, k, k)
        x = tuple(u + (x0 - u) * np.exp(-dur / tau) for x0, u, tau in zip(x, (ta + oil, h1, h2), taus))
        out[t_end] = round(float(x[0] + x[1] - x[2]), 3)
    return out


def cmd_annex_e(args) -> int:
    t0 = time.perf_counter()
    res = T.annex_e_example()
    table = {str(dt): {t: round(v, 3) for t, v in T.annex_e_example(dt=dt)["theta_h_c"].items()}
             for dt in ANNEX_E_DT_TABLE}
    table["exact_solution"] = _annex_e_exact()
    out = {"dt_min": T.DT_MIN, "substeps_per_15min": T.SUBSTEPS, "expected_theta_h_c": T.ANNEX_E_EXPECTED,
           "result": res, "passes": T.annex_e_passes(res),
           "theta_h_by_dt": table,
           "note": "the run sheet's Dt = 1 min fails at t = 30 (114.391 -> 114.4); user decision 28 Oct: "
                   "Dt = 0.1 min with the same Cl. 8.2.3 difference equations (150 sub-steps per 15-min step)",
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write_summary("acceptance", out)
    print(json.dumps(out, indent=1))
    if not out["passes"]:
        print("STOP: Annex E acceptance test failed")
        return 1
    return 0


# --------------------------------------------------------------------------
# Step B: reference trajectories
# --------------------------------------------------------------------------

def load_inputs() -> dict:
    """Metered K_p [T, DT, phase], ambient [T], timestamps, days, DT table."""
    idx, cur = T.read_dt_currents(FRAME)
    ta = T.read_ambient()
    if not ta.index.equals(idx):
        raise SystemExit("ERA5 timestamps differ from the meter frame")
    days = pd.DatetimeIndex(idx[::T.STEPS_PER_DAY])
    return {"idx": idx, "k": T.load_factor(cur, T.rated_current()), "ta": ta.to_numpy(float),
            "days": days, "dts": T.read_dts(DTS), "names": T.dt_names()}


def reference_path(ps: str) -> Path:
    return OUT / f"reference_{ps}.npz"


def save_reference(ps: str, r: dict, days: pd.DatetimeIndex) -> None:
    arrays = {k: v for k, v in r.items() if k != "cross_min"}
    arrays.update({f"cross_min_{int(t)}": v for t, v in r["cross_min"].items()})
    np.savez_compressed(reference_path(ps), days=days.values.astype("datetime64[D]").astype(str), **arrays)


def load_reference(ps: str) -> dict:
    z = np.load(reference_path(ps))
    r = {k: z[k] for k in ("theta_h_end", "theta_h_max", "lol_h", "theta_o", "dh1", "dh2")}
    r["cross_min"] = {t: z[f"cross_min_{int(t)}"] for t in T.THRESHOLDS_C}
    return r


def _window_masks(days: pd.DatetimeIndex) -> dict:
    return {"2024": np.asarray(days != V.THERMAL_WARMUP),
            "test_window": np.asarray((days >= V.THERMAL_TEST[0]) & (days <= V.THERMAL_TEST[1]))}


def reference_report(r: dict, inp: dict) -> dict:
    idx, days, names, ta = inp["idx"], inp["days"], inp["names"], inp["ta"]
    ds = T.day_summary(r)
    win = _window_masks(days)
    step_keep = np.repeat(win["2024"], T.STEPS_PER_DAY)
    th = np.where(step_keep[:, None], r["theta_h_max"], -np.inf)
    rise = np.where(step_keep[:, None], r["theta_h_max"] - ta[:, None], -np.inf)
    per_dt = {}
    for n, name in enumerate(names):
        jp, jr = int(np.argmax(th[:, n])), int(np.argmax(rise[:, n]))
        events = {w: {str(int(t)): int((~np.isnan(ds["first_cross_min"][t][m, n])).sum())
                      for t in T.THRESHOLDS_C} for w, m in win.items()}
        lol = {w: {"mean_h_per_day": float(ds["lol_h"][m, n].mean()),
                   "max_h_per_day": float(ds["lol_h"][m, n].max()),
                   "max_day": str(days[m][int(np.argmax(ds["lol_h"][m, n]))].date())} for w, m in win.items()}
        per_dt[name] = {"peak_theta_h_c": float(th[jp, n]), "peak_at_step": str(idx[jp]),
                        "peak_rise_k": float(rise[jr, n]), "peak_rise_at_step": str(idx[jr]),
                        "ambient_at_peak_rise_c": float(ta[jr]),
                        "event_dt_days": events, "loss_of_life": lol}
    totals = {w: {str(int(t)): int(sum(v["event_dt_days"][w][str(int(t))] for v in per_dt.values()))
                  for t in T.THRESHOLDS_C} for w in win}
    lol_all = {w: {"mean_h_per_day": float(ds["lol_h"][m].mean()), "max_h_per_day": float(ds["lol_h"][m].max())}
               for w, m in win.items()}
    jmax = max(per_dt, key=lambda d: per_dt[d]["peak_theta_h_c"])
    jrise = max(per_dt, key=lambda d: per_dt[d]["peak_rise_k"])
    return {"per_dt": per_dt, "event_dt_days_total": totals, "loss_of_life_all_dts": lol_all,
            "peak_theta_h": {"dt": jmax, "value_c": per_dt[jmax]["peak_theta_h_c"],
                             "at_step": per_dt[jmax]["peak_at_step"]},
            "peak_rise": {"dt": jrise, "value_k": per_dt[jrise]["peak_rise_k"],
                          "at_step": per_dt[jrise]["peak_rise_at_step"]}}


def load_temperature_correlation(inp: dict) -> dict:
    """T5: Pearson r of daily mean K_oil and daily mean ambient, per DT and pooled, 2024 (warm-up excluded)."""
    keep = _window_masks(inp["days"])["2024"]
    ko = T.per_day(T.k_oil(inp["k"])).mean(axis=1)[keep]          # [day, DT]
    ta = T.per_day(inp["ta"]).mean(axis=1)[keep]                   # [day]
    per = {n: float(np.corrcoef(ko[:, i], ta)[0, 1]) for i, n in enumerate(inp["names"])}
    pooled = float(np.corrcoef(ko.ravel(), np.repeat(ta, ko.shape[1]))[0, 1])
    return {"per_dt": per, "pooled": pooled, "days": int(keep.sum()),
            "definition": "Pearson r, daily mean K_oil vs daily mean ERA5 ambient, 2024-01-02..2024-12-31"}


def cmd_reference(args) -> int:
    t0 = time.perf_counter()
    inp = load_inputs()
    out = {"definition": {"reference_load": "metered DT currents [our choice; plan 'actual load']",
                          "initial_state": "steady state at the 2024-01-01 00:00 load and ambient",
                          "warm_up": "2024-01-01 excluded from every metric [our choice; 3 tau_o ~ 9 h]",
                          "event": "a DT-day whose reference theta_h exceeds the threshold at any sub-step "
                                   "(Dt = 0.1 min) [our choice]",
                          "peak_at_step": "start of the 15-min step holding the peak sub-step",
                          "test_window": "2024-05-01..2024-12-31"}}
    for ps in T.PARAM_SETS:
        r = T.reference_run(T.dt_params(inp["dts"], ps), inp["k"], inp["ta"])
        bad = [k for k, v in r.items() if k != "cross_min" and np.isnan(v).any()]
        if bad:
            print(f"STOP: NaN in the {ps} reference trajectory ({bad})")
            return 1
        save_reference(ps, r, inp["days"])
        out[ps] = reference_report(r, inp)
        if ps == "main":
            out["true_current_check"] = V.thermal_true_current_check(r["theta_h_end"], r["theta_h_max"], inp["ta"],
                                                                     cache=YEAR_DIR)
        print(ps, json.dumps({"peak": out[ps]["peak_theta_h"], "rise": out[ps]["peak_rise"],
                              "events": out[ps]["event_dt_days_total"]}))
    out["load_temperature_correlation"] = load_temperature_correlation(inp)
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    _write_summary("reference", out)
    print(json.dumps({"true_current_check": {k: out["true_current_check"][k] for k in
                                             ("max_abs_diff_theta_h_k", "at", "true_peak_rise_k")},
                      "corr": out["load_temperature_correlation"]["pooled"], "elapsed_s": out["elapsed_s"]}))
    return 0


# --------------------------------------------------------------------------
# Step C: LSTM size on April origins, then freeze
# --------------------------------------------------------------------------

def _device():
    import torch
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def forecast_inputs(inp: dict, temp: bool = False, rnd: tuple | None = None) -> dict:
    """``temp``: add the ERA5 temperature channels (Stage 5.3, V-c), standardised with the mean
    and SD over the training samples of round ``rnd`` (user decision 2026-11-21)."""
    kd = F.daily_series(inp["k"])
    stats = None
    if temp:
        if rnd is None:
            raise ValueError("temperature features need the training round")
        stats = F.temperature_stats(inp["ta"], inp["days"], rnd[0])
    return {"kd": kd, "n_dt": len(inp["names"]), "n_series": kd.shape[2], "temperature": temp,
            "temp_stats": None if stats is None else {"mean_c": stats[0], "sd_k": stats[1]},
            "feats": F.features(kd, inp["days"], len(inp["names"]), temp=inp["ta"] if temp else None,
                                temp_stats=stats)}


def origin_days(inp: dict, window: tuple) -> np.ndarray:
    return np.arange(F.day_index(inp["days"], window[0]), F.day_index(inp["days"], window[1]) + 1)


def thermal_from_forecast(fc: np.ndarray, origins: np.ndarray, inp: dict, ref: dict, ps: str) -> dict:
    """Run clipped forecasts [origin, 96, series] through parameter set ``ps``
    from the reference state at 00:00 of each origin, with the actual ambient."""
    s0 = T.state_at(ref, origins * T.STEPS_PER_DAY - 1)
    ta = inp["ta"].reshape(-1, T.STEPS_PER_DAY)[origins]
    return T.forecast_run(T.dt_params(inp["dts"], ps), F.to_dt_phase(fc, len(inp["names"])), ta, s0)


def hot_spot_rmse_per_dt(th: np.ndarray, ref_th: np.ndarray) -> np.ndarray:
    """RMSE over origins x 96 steps, per DT ([origin, 96, DT] inputs)."""
    return np.sqrt(np.mean((th - ref_th) ** 2, axis=(0, 1)))


def train_seeds(win, fi: dict, inp: dict, rnd: tuple, layers: int, units: int, origins: np.ndarray,
                tag: str) -> tuple[dict, dict]:
    """Train the three seeds for one round; clipped K_p forecasts per seed and logs."""
    trp = F.samples(rnd[0], inp["days"], fi["n_series"])
    vap = F.samples(rnd[1], inp["days"], fi["n_series"])
    fcs, logs = {}, {}
    for seed in F.SEEDS:
        model, log = F.train(win, trp, vap, layers, units, seed)
        raw = F.forecast_origins(model, win, origins, fi["n_series"])
        fcs[seed], log["clipped"] = F.clip(F.compose(raw, fi["kd"], origins, win.variant))
        logs[seed] = log
        print(f"  {tag} seed {seed}: best val {log['best_val_mse']:.6f} at epoch {log['best_epoch']} "
              f"({log['epochs']} epochs, {log['seconds']} s, {log['clipped']} clipped)", flush=True)
    return fcs, logs


SEED_KEYS = ("best_val_mse", "best_epoch", "epochs", "seconds", "clipped", "n_train", "n_val")


def _explained_variance(k_mse: float, mse_train_mean: float) -> float:
    """1 - MSE(forecast) / MSE(per-series training-mean forecast), April origins."""
    return 1.0 - k_mse / mse_train_mean


def _reused_direct(prev: dict, mse_train_mean: float) -> dict:
    """The six direct candidates of the first selection run (28 Oct), not re-run."""
    if "candidates" in prev:
        return {t: v for t, v in prev["candidates"].items() if v["variant"] == "direct"}
    out = {}
    for tag, v in prev.get("sizes", {}).items():
        row = {k: v[k] for k in ("layers", "units", "n_parameters", "mean_hot_spot_rmse_k",
                                 "per_dt_hot_spot_rmse_k", "k_mse_seed_mean")}
        row["variant"] = "direct"
        row["source"] = "first selection run, 28 Oct (before the amendment); not re-run"
        row["seeds"] = {}
        for seed, s in v["seeds"].items():
            ev = _explained_variance(s["k_mse"], mse_train_mean)
            row["seeds"][seed] = {"mean_hot_spot_rmse_k": s["mean_hot_spot_rmse_k"], "k_mse": s["k_mse"],
                                  "explained_variance": ev,
                                  "origins_worse_than_persistence": s["origins_worse_than_persistence"],
                                  "diverged": (not np.isfinite(s["best_val_mse"])) or ev <= 0,
                                  **{k: s[k] for k in SEED_KEYS}}
        row["explained_variance_seed_mean"] = _explained_variance(row["k_mse_seed_mean"], mse_train_mean)
        out[f"direct {tag}"] = row
    return out


def cmd_select(args) -> int:
    if PARAMS.exists():
        print(f"STOP: {PARAMS.name} exists; the LSTM size is frozen (tune once)")
        return 1
    t0 = time.perf_counter()
    inp = load_inputs()
    rnd = F.training_round(F.SELECTION_ORIGINS[0])
    fi = forecast_inputs(inp, temp=use_temperature(), rnd=rnd)
    assert rnd == (F.SELECTION_TRAIN, F.SELECTION_VAL), rnd
    origins = origin_days(inp, F.SELECTION_ORIGINS)
    ref = load_reference("main")
    ref_th = T.per_day(ref["theta_h_end"])[origins]                     # [origin, 96, DT]
    actual = fi["kd"][origins]
    train_days = np.unique(F.samples(rnd[0], inp["days"], 1)[:, 1])
    train_mean = fi["kd"][train_days].mean(axis=(0, 1))                 # per series
    mse_train_mean = float(((actual - train_mean) ** 2).mean())
    base = {"persistence": F.persistence(fi["kd"], origins), "seasonal_naive": F.seasonal_naive(fi["kd"], origins)}
    pers_mse = ((base["persistence"] - actual) ** 2).mean(axis=(1, 2))
    baselines = {}
    for name, fc in base.items():
        th = thermal_from_forecast(fc, origins, inp, ref, "main")["theta_h_end"]
        r = hot_spot_rmse_per_dt(th, ref_th)
        k_mse = float(((fc - actual) ** 2).mean())
        baselines[name] = {"mean_hot_spot_rmse_k": float(r.mean()), "k_mse": k_mse,
                           "explained_variance": _explained_variance(k_mse, mse_train_mean),
                           "per_dt_hot_spot_rmse_k": dict(zip(inp["names"], r.round(4).tolist()))}
    if DATASET == "v1":
        prev = json.loads(SUMMARY.read_text(encoding="utf-8")).get("lstm_selection", {}) if SUMMARY.exists() else {}
        cands = _reused_direct(prev, mse_train_mean)
        if len(cands) != len(F.GRID_LAYERS) * len(F.GRID_UNITS):
            raise SystemExit(f"expected the 6 direct candidates of the first run, found {len(cands)}")
        todo = [("residual", layers, units) for layers in F.GRID_LAYERS for units in F.GRID_UNITS]
    else:                       # v2: all 12 candidates trained here, with temperature
        cands = {}
        todo = [(v, layers, units) for v in F.VARIANTS for layers in F.GRID_LAYERS for units in F.GRID_UNITS]
    wins = {}
    for variant, layers, units in todo:
            if variant not in wins:
                wins[variant] = F.Windows(fi["feats"], fi["kd"], _device(), variant=variant)
            win = wins[variant]
            tag = f"{variant} {layers}x{units}"
            fcs, logs = train_seeds(win, fi, inp, rnd, layers, units, origins, tag)
            seeds = {}
            for seed, fc in fcs.items():
                mse_o = ((fc - actual) ** 2).mean(axis=(1, 2))
                ev = _explained_variance(float(mse_o.mean()), mse_train_mean)
                th = thermal_from_forecast(fc, origins, inp, ref, "main")["theta_h_end"]
                seeds[str(seed)] = {"mean_hot_spot_rmse_k": float(hot_spot_rmse_per_dt(th, ref_th).mean()),
                                    "k_mse": float(mse_o.mean()), "explained_variance": ev,
                                    "origins_worse_than_persistence": int((mse_o > pers_mse).sum()),
                                    "diverged": (not np.isfinite(logs[seed]["best_val_mse"])) or ev <= 0,
                                    **{k: logs[seed][k] for k in SEED_KEYS}}
            mean_fc = np.mean([fcs[s] for s in F.SEEDS], axis=0)
            th = thermal_from_forecast(mean_fc, origins, inp, ref, "main")["theta_h_end"]
            r = hot_spot_rmse_per_dt(th, ref_th)
            k_mse = float(((mean_fc - actual) ** 2).mean())
            cands[tag] = {"variant": variant, "layers": layers, "units": units,
                          "n_parameters": F.n_parameters(F.build_model(fi["feats"].shape[2], layers, units)),
                          "mean_hot_spot_rmse_k": float(r.mean()),
                          "per_dt_hot_spot_rmse_k": dict(zip(inp["names"], r.round(4).tolist())),
                          "k_mse_seed_mean": k_mse,
                          "explained_variance_seed_mean": _explained_variance(k_mse, mse_train_mean),
                          "seeds": seeds}
            print(f"{tag}: mean hot-spot RMSE {r.mean():.4f} K", flush=True)
    diverged = [f"{t} seed {s}" for t, c in cands.items() for s, v in c["seeds"].items() if v["diverged"]]
    out = {"dataset": DATASET, "temperature_input": fi["temperature"], "temperature_stats": fi["temp_stats"],
           "criterion": "lowest mean over the 13 DTs of the hot-spot RMSE over all April origins x 96 steps "
                        "(seed-mean forecast, main parameter set) across the 12 candidates "
                        "(6 direct + 6 residual); tie-break fewer parameters",
           "divergence_check": "a seed has diverged if its best validation loss is NaN or its April explained "
                               "variance of K_p is <= 0 (user decision 28 Oct; worse than persistence is a "
                               "finding, not a stop)",
           "explained_variance": "1 - MSE(forecast) / MSE(per-series mean K_p over the training target days), "
                                 "pooled over April origins x 96 steps x 39 series",
           "train_target_days": [str(F.SELECTION_TRAIN[0].date()), str(F.SELECTION_TRAIN[1].date())],
           "first_target_day": str(inp["days"][train_days[0]].date()),
           "early_stopping_days": [str(F.SELECTION_VAL[0].date()), str(F.SELECTION_VAL[1].date())],
           "origins": [str(F.SELECTION_ORIGINS[0].date()), str(F.SELECTION_ORIGINS[1].date())],
           "mse_training_mean_forecast": mse_train_mean,
           "device": str(win.device), "candidates": cands, "baselines_april": baselines, "diverged": diverged,
           "first_run_stop": ("first run (direct only) stopped on the run sheet's check: every seed's K_p MSE "
                              "above persistence on all 30 April origins; check redefined by the user 28 Oct")
           if DATASET == "v1" else "v2: all 12 candidates trained in this run (direct and residual)"}
    if diverged:
        out["elapsed_s"] = round(time.perf_counter() - t0, 1)
        _write_summary("lstm_selection", out)
        print(f"STOP: diverged seeds {diverged}")
        return 1
    best = min(cands, key=lambda t: (round(cands[t]["mean_hot_spot_rmse_k"], 12), cands[t]["n_parameters"]))
    out["chosen"] = best
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    _write_summary("lstm_selection", out)
    freeze(cands[best], out)
    print(f"chosen {best}; frozen in {PARAMS.relative_to(ROOT)}; {out['elapsed_s']} s")
    return 0


DECISION_F2_V2 = {
    "decided": "2026-11-30, by the project owner at Checkpoint P0, before any May-December forecast existed",
    "rule": "a candidate any of whose seeds failed the Stage 3 divergence check (best validation loss NaN or April "
            "explained variance of K_p <= 0) is not selectable; among the rest the frozen criterion applies "
            "unchanged: lowest mean hot-spot RMSE over the 13 DTs (seed-mean forecast, main parameter set), "
            "tie-break fewer parameters",
    "applied_to": "the stored selection (lstm_selection.candidates of this file, written by the stopped run of "
                  "2026-11-21), without retraining: GPU training is not bit-reproducible and the stored run is the "
                  "one the decision was taken on",
}


def decide_lstm(cands: dict) -> dict:
    """The F2 decision rule (:data:`DECISION_F2_V2`) applied to a stored candidate table.

    Pure function of the table (no data, no labels).  Returns the pick, the candidates excluded
    for a diverged seed with the seeds that failed, and the lowest-RMSE candidate over all twelve
    (to show whether the exclusion changed the choice).
    """
    key = lambda t: (round(cands[t]["mean_hot_spot_rmse_k"], 12), cands[t]["n_parameters"])    # noqa: E731
    failed = {t: sorted(s for s, v in c["seeds"].items() if v["diverged"]) for t, c in cands.items()}
    excluded = {t: s for t, s in failed.items() if s}
    selectable = [t for t in cands if not failed[t]]
    if not selectable:
        raise SystemExit("STOP: every candidate has a diverged seed; nothing is selectable")
    chosen = min(selectable, key=key)
    unconstrained = min(cands, key=key)
    return {"chosen": chosen, "excluded_for_diverged_seed": excluded, "selectable": selectable,
            "lowest_rmse_over_all_candidates": unconstrained,
            "exclusion_changed_the_choice": chosen != unconstrained}


def cmd_decide(args) -> int:
    """F2 (v2): apply the owner's decision to the stored selection and freeze the size, no retraining."""
    if DATASET != "v2":
        print("STOP: decide is the v2 F2 step")
        return 1
    if PARAMS.exists():
        print(f"STOP: {PARAMS.name} exists; the LSTM size is frozen (tune once)")
        return 1
    if FORECASTS_TEST.exists():
        print(f"STOP: {FORECASTS_TEST.name} exists; a test forecast must not precede the freeze")
        return 1
    s = json.loads(SUMMARY.read_text(encoding="utf-8"))
    sel = s["lstm_selection"]
    if "chosen" in sel:
        print("STOP: the stored selection already carries a decision")
        return 1
    res = decide_lstm(sel["candidates"])
    sel["decision"] = {**DECISION_F2_V2, **res}
    sel["chosen"] = res["chosen"]
    s["lstm_selection"] = sel
    SUMMARY.write_text(json.dumps(s, indent=2, default=str), encoding="utf-8")
    freeze(sel["candidates"][res["chosen"]], sel)
    print(json.dumps(sel["decision"], indent=1))
    print(f"chosen {res['chosen']}; frozen in {PARAMS.relative_to(ROOT)}")
    return 0


def freeze(size: dict, sel: dict) -> None:
    d = {"lstm": {"variant": size["variant"], "layers": size["layers"], "units": size["units"],
                  "dropout": F.DROPOUT,
                  "n_parameters": size["n_parameters"], "lookback_steps": F.LOOKBACK, "horizon_steps": F.HORIZON,
                  "april_mean_hot_spot_rmse_k": round(size["mean_hot_spot_rmse_k"], 6)},
         "training": {"loss": "MSE on the variant's target (direct: K_p; residual: K_p(D) - K_p(D-1), equal to the K_p error before clipping)", "optimizer": "adam", "lr": F.LR, "batch": F.BATCH,
                      "max_epochs": F.MAX_EPOCHS, "patience": F.PATIENCE, "val_days": F.VAL_DAYS,
                      "gap_days": F.GAP_DAYS, "data_start": str(F.DATA_START.date()),
                      "negative_forecasts": "clipped at 0"},
         "seeds": list(F.SEEDS),
         "grid": {"variants": list(F.VARIANTS), "layers": list(F.GRID_LAYERS), "units": list(F.GRID_UNITS)},
         "tuned_on": {"window": f"train {sel['train_target_days'][0]}..{sel['train_target_days'][1]} "
                                f"(first target {sel['first_target_day']}), early stopping "
                                f"{sel['early_stopping_days'][0]}..{sel['early_stopping_days'][1]}, "
                                f"origins {sel['origins'][0]}..{sel['origins'][1]}",
                      "criterion": sel["criterion"]},
         "walk_forward": {"retrain": "monthly, at the first origin of each month",
                          "test_origins": f"{F.TEST_ORIGINS[0].date()}..{F.TEST_ORIGINS[1].date()}"},
         "thermal": {"dt_min": T.DT_MIN, "substeps": T.SUBSTEPS, "param_sets": list(T.PARAM_SETS)}}
    if "decision" in sel:
        dec = sel["decision"]
        d["tuned_on"]["decision"] = {"decided": dec["decided"], "rule": dec["rule"],
                                     "excluded_for_diverged_seed": sorted(dec["excluded_for_diverged_seed"]),
                                     "exclusion_changed_the_choice": dec["exclusion_changed_the_choice"]}
    head = "# Stage 3 step C: frozen before any May-December forecast (run sheet §4)\n"
    if DATASET == "v2":
        d["dataset"] = "v2 (results/year_2024_v2)"
        d["inputs"] = {"temperature": "ERA5 Delhi 2 m temperature, history and day D (V-c) [our choice of encoding], "
                                      "standardised by the mean and SD over each training round's own training "
                                      "samples (user decision 2026-11-21)",
                       "selection_round_temperature_stats": sel.get("temperature_stats"),
                       "holiday_flag": "none (holiday branch not taken, run sheet §9)",
                       "ablation": "the same architecture without the temperature channels, trained identically"}
        head = ("# Stage 5.3 (dataset v2, commit F2): LSTM with temperature, size frozen on April origins "
                "before any May-December forecast\n")
    PARAMS.write_text(head + yaml.safe_dump(d, sort_keys=False), encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------
# Step D: walk-forward test run, once
# --------------------------------------------------------------------------

FORECASTS_TEST = OUT / "forecasts_test.npz"


def trajectories_path(ps: str) -> Path:
    return OUT / f"trajectories_test_{ps}.npz"


def frozen() -> dict:
    return yaml.safe_load(PARAMS.read_text(encoding="utf-8"))


def cmd_test(args) -> int:
    if FORECASTS_TEST.exists():
        print(f"STOP: {FORECASTS_TEST.name} exists; the test run is done once")
        return 1
    t0 = time.perf_counter()
    cfg = frozen()["lstm"]
    inp = load_inputs()
    lstm_models = {"lstm": use_temperature()}            # model name -> temperature input
    if DATASET == "v2":
        lstm_models["lstm_no_temp"] = False               # ablation: same architecture, no temperature
    origins = origin_days(inp, F.TEST_ORIGINS)
    o_days = inp["days"][origins]
    fc, rounds = {}, {}
    for name, temp in lstm_models.items():
        if not temp:
            fi = forecast_inputs(inp)
            win = F.Windows(fi["feats"], fi["kd"], _device(), variant=cfg["variant"])
        lstm = {s: np.full((len(origins), F.HORIZON, F.daily_series(inp["k"]).shape[2]), np.nan) for s in F.SEEDS}
        for month in sorted(set(o_days.month)):
            sel = np.flatnonzero(o_days.month == month)
            first = o_days[sel[0]]
            rnd = F.training_round(first)
            if temp:                    # temperature standardised on this round's training samples
                fi = forecast_inputs(inp, temp=True, rnd=rnd)
                win = F.Windows(fi["feats"], fi["kd"], _device(), variant=cfg["variant"])
            fcs, logs = train_seeds(win, fi, inp, rnd, cfg["layers"], cfg["units"], origins[sel],
                                    f"{name} {first:%Y-%m} {cfg['variant']} {cfg['layers']}x{cfg['units']}")
            for s in F.SEEDS:
                lstm[s][sel] = fcs[s]
            key = f"{first:%Y-%m}" if name == "lstm" else f"{name} {first:%Y-%m}"
            rounds[key] = {"first_origin": str(first.date()), "last_origin": str(o_days[sel[-1]].date()),
                           "origins": int(len(sel)), "temperature_input": temp, "temperature_stats": fi["temp_stats"],
                           "train_target_days": [str(rnd[0][0].date()), str(rnd[0][1].date())],
                           "early_stopping_days": [str(rnd[1][0].date()), str(rnd[1][1].date())],
                           "seeds": {str(s): {k: logs[s][k] for k in SEED_KEYS} for s in F.SEEDS}}
        fc[name] = np.mean([lstm[s] for s in F.SEEDS], axis=0)
        fc.update({f"{name}_seed_{s}": lstm[s] for s in F.SEEDS})
        del win
    fc = {"persistence": F.persistence(fi["kd"], origins), "seasonal_naive": F.seasonal_naive(fi["kd"], origins),
          **fc}
    bad = [m for m, v in fc.items() if np.isnan(v).any()]
    if bad:
        print(f"STOP: NaN forecasts {bad}")
        return 1
    np.savez_compressed(FORECASTS_TEST, origins=origins, **fc)
    for ps in T.PARAM_SETS:
        ref = load_reference(ps)
        arrays = {}
        for m, v in fc.items():
            r = thermal_from_forecast(v, origins, inp, ref, ps)
            for k in ("theta_h_end", "theta_h_max", "lol_h"):
                arrays[f"{m}__{k}"] = r[k]
            for thr, c in r["cross_min"].items():
                arrays[f"{m}__cross_min_{int(thr)}"] = c
        bad = [k for k, v in arrays.items() if "cross_min" not in k and np.isnan(v).any()]
        if bad:
            print(f"STOP: NaN forecast trajectories {bad[:5]}")
            return 1
        np.savez_compressed(trajectories_path(ps), origins=origins, **arrays)
    out = {"dataset": DATASET, "lstm_models": {k: {"temperature_input": v} for k, v in lstm_models.items()},
           "frozen": cfg, "origins": [str(o_days[0].date()), str(o_days[-1].date())], "n_origins": int(len(origins)),
           "rounds": rounds, "device": str(_device()),
           "clipped_lstm_values": {f"{m} {s}": int(sum(r["seeds"][str(s)]["clipped"] for k, r in rounds.items()
                                                        if (k.startswith(m + " ") if m != "lstm" else " " not in k)))
                                   for m in lstm_models for s in F.SEEDS},
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write_summary("test_run", out)
    print(f"test run done: {len(origins)} origins, {out['elapsed_s']} s")
    return 0


# --------------------------------------------------------------------------
# Step E: metrics and bootstrap
# --------------------------------------------------------------------------

def _flat(tz, m: str) -> dict:
    """A model's stored trajectories as a simulate()-style result with the origins x 96
    steps flattened (so :func:`thermal.day_summary` gives one row per origin day)."""
    n_dt = tz[f"{m}__theta_h_end"].shape[-1]
    r = {k: tz[f"{m}__{k}"].reshape(-1, n_dt) for k in ("theta_h_max", "lol_h")}
    r["cross_min"] = {thr: tz[f"{m}__cross_min_{int(thr)}"].reshape(-1, n_dt) for thr in T.THRESHOLDS_C}
    return r


def _spread(vals: list) -> dict:
    return {"mean": float(np.mean(vals)), "min": float(np.min(vals)), "max": float(np.max(vals)),
            "range": float(np.max(vals) - np.min(vals))}


def cmd_evaluate(args) -> int:
    t0 = time.perf_counter()
    inp = load_inputs()
    fi = forecast_inputs(inp)
    z = np.load(FORECASTS_TEST)
    origins = z["origins"]
    names = inp["names"]
    seeds = [f"lstm_seed_{s}" for s in F.SEEDS]
    models = list(F.MODELS)
    extra = ()
    if DATASET == "v2":
        models.append("lstm_no_temp")
        seeds += [f"lstm_no_temp_seed_{s}" for s in F.SEEDS]
        extra = ("lstm_no_temp",)
    actual = fi["kd"][origins]
    out = {"definitions": {
        "origins": f"{inp['days'][origins[0]].date()}..{inp['days'][origins[-1]].date()} ({len(origins)} days)",
        "hot_spot": "theta_h at the end of forecast steps 4 / 24 / 96 (1 / 6 / 24 h) and over all 96 steps, "
                    "forecast trajectory vs reference trajectory (same parameter set)",
        "lstm": "seed-mean forecast (primary); per-seed results under 'seeds'",
        "events": "event = DT-day of a test origin whose reference theta_h exceeds the threshold at any "
                  "sub-step; detected = the forecast trajectory also exceeds it that day; lead time = from "
                  "issue (00:00) to the reference's first crossing; crossing-time error = forecast first "
                  "crossing - reference first crossing",
        "event_window_note": "scored on the test origins (2024-05-01..2024-12-30); step B's test-window "
                             "counts include 2024-12-31"},
        "load_k_p": {m: V.load_errors(z[m], actual, names) for m in models + seeds}}
    for ps in T.PARAM_SETS:
        ref = load_reference(ps)
        ref_day = T.day_summary(ref)
        ref_th = T.per_day(ref["theta_h_end"])[origins]
        lol_ref = ref_day["lol_h"][origins]
        tz = np.load(trajectories_path(ps))
        res, th_by, lol_by = {}, {}, {}
        for m in models + seeds:
            th = tz[f"{m}__theta_h_end"]
            ds = T.day_summary(_flat(tz, m))
            res[m] = {"hot_spot": V.hot_spot_errors(th, ref_th, names),
                      "loss_of_life": V.lol_errors(ds["lol_h"], lol_ref),
                      "events": {str(int(thr)): V.event_metrics(ds["first_cross_min"][thr],
                                                                ref_day["first_cross_min"][thr][origins])
                                 for thr in T.THRESHOLDS_C}}
            th_by[m], lol_by[m] = th, ds["lol_h"]
        temp_seeds = [f"lstm_seed_{s}" for s in F.SEEDS]
        spread = {h: _spread([res[s]["hot_spot"]["pooled"][h]["rmse"] for s in temp_seeds])
                  for h in ("1h", "6h", "24h", "all_96")}
        spread["lol_error_mean_h"] = _spread([res[s]["loss_of_life"]["mean_h"] for s in temp_seeds])
        out[ps] = {"models": {m: res[m] for m in models}, "seeds": {s: res[s] for s in seeds},
                   "seed_spread_hot_spot_rmse_k": spread,
                   "bootstrap": V.paired_bootstrap({m: th_by[m] for m in models}, ref_th,
                                                   {m: lol_by[m] for m in models}, lol_ref, extra=extra)}
        out[ps]["seed_spread_load_rmse"] = _spread([out["load_k_p"][s]["pooled"]["rmse"] for s in temp_seeds])
    ref_s = json.loads(SUMMARY.read_text(encoding="utf-8"))["reference"]
    out["peak_rise_recompute"] = {
        "plan_estimate": ("about 69 K (dt_652_1, 2024-08-01 08:45) and 66 K (dt_634_1, 2024-06-25 21:45), "
                          "quasi-steady 3-h mean, plan §3 (v1)") if DATASET == "v1" else None,
        "reference_main_max": ref_s["main"]["peak_rise"],
        "reference_main_dt_652_1": {"value_k": ref_s["main"]["per_dt"]["dt_652_1"]["peak_rise_k"],
                                    "at_step": ref_s["main"]["per_dt"]["dt_652_1"]["peak_rise_at_step"]},
        "reference_main_dt_634_1": {"value_k": ref_s["main"]["per_dt"]["dt_634_1"]["peak_rise_k"],
                                    "at_step": ref_s["main"]["per_dt"]["dt_634_1"]["peak_rise_at_step"]},
        "true_current_main_max": ref_s["true_current_check"]["true_peak_rise_k"]}
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    _write_summary("metrics", out)
    for ps in T.PARAM_SETS:
        print(ps, {m: round(out[ps]["models"][m]["hot_spot"]["pooled"]["all_96"]["rmse"], 4) for m in models},
              json.dumps(out[ps]["bootstrap"]))
    print(f"evaluate done, {out['elapsed_s']} s")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dataset", choices=["v1", "v2"], default="v1")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("annex-e").set_defaults(fn=cmd_annex_e)
    sub.add_parser("reference").set_defaults(fn=cmd_reference)
    sub.add_parser("select").set_defaults(fn=cmd_select)
    sub.add_parser("decide").set_defaults(fn=cmd_decide)
    sub.add_parser("test").set_defaults(fn=cmd_test)
    sub.add_parser("evaluate").set_defaults(fn=cmd_evaluate)
    args = ap.parse_args()
    set_dataset(args.dataset)
    OUT.mkdir(parents=True, exist_ok=True)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
