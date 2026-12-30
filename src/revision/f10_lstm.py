"""Paper revision F10: the frozen v2 LSTM recipe re-run on one simulated year (no saved weights exist).

The recipe is the ``lstm`` branch of ``scripts/run_layer3_thermal.py`` ``cmd_test`` (dataset v2), called through
the same helpers (``forecast_inputs``, ``train_seeds``, ``frozen``) and the frozen ``src/analytics/forecast.py``:
residual variant, 2 x 64, lookback 672, horizon 96, Adam 1e-3, batch 256, <= 50 epochs, early stopping
(patience 5), seeds 20261028/29/30 (seed mean = forecast), one training round per month of test origins
(first origin of the month), training targets from day 2 of the year to 15 days before that origin, early
stopping on the 14 days before it, ERA5 temperature channels standardised on the round's training samples.

The only year-dependent value is ``forecast.DATA_START`` (2024-01-02 in the frozen module: day 2 of the year, day 1 is
the thermal warm-up).  For year Y it is set to Y-01-02 for the duration of the run (``data_start``) and restored
after; the module file is not edited.  For 2024 the value is unchanged.
"""

from __future__ import annotations

import contextlib
import importlib.util
import time

import numpy as np
import pandas as pd

from src.analytics import forecast as F
from src.revision import f10_overload as O

FROZEN_DATA_START = pd.Timestamp("2024-01-02")


def helpers(out_dir):
    """scripts/run_layer3_thermal.py pointed at v2 inputs, every output path moved to ``out_dir`` (as E2)."""
    spec = importlib.util.spec_from_file_location("run_layer3_thermal_f10", O.ROOT / "scripts" / "run_layer3_thermal.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.set_dataset("v2")
    for p in (m.FRAME, m.DTS, m.PARAMS, m.YEAR_DIR):
        assert "_v2" in str(p), p
    m.OUT = out_dir
    m.SUMMARY = out_dir / "helpers_summary_unused.json"
    m.FORECASTS_TEST = out_dir / "helpers_forecasts_unused.npz"
    return m


@contextlib.contextmanager
def data_start(year: int):
    """forecast.DATA_START = day 2 of ``year`` inside the block (restored after)."""
    old = F.DATA_START
    if old != FROZEN_DATA_START:
        raise SystemExit(f"STOP: forecast.DATA_START is {old}, expected the frozen {FROZEN_DATA_START}")
    F.DATA_START = pd.Timestamp(year=year, month=1, day=2)
    try:
        yield F.DATA_START
    finally:
        F.DATA_START = old


def run_recipe(m, inp: dict, origins: np.ndarray, year: int, log=print) -> tuple[dict, dict]:
    """Seed forecasts, seed mean and round logs of the frozen recipe on ``inp`` (cmd_test 'lstm' branch)."""
    cfg = m.frozen()["lstm"]
    t0 = time.perf_counter()
    o_days = inp["days"][origins]
    n_s = F.daily_series(inp["k"]).shape[2]
    lstm = {s: np.full((len(origins), F.HORIZON, n_s), np.nan) for s in F.SEEDS}
    rounds = {}
    with data_start(year):
        for month in sorted(set(o_days.month)):
            sel = np.flatnonzero(o_days.month == month)
            first = o_days[sel[0]]
            rnd = F.training_round(first)
            fi = m.forecast_inputs(inp, temp=True, rnd=rnd)
            win = F.Windows(fi["feats"], fi["kd"], m._device(), variant=cfg["variant"])
            fcs, logs = m.train_seeds(win, fi, inp, rnd, cfg["layers"], cfg["units"], origins[sel],
                                      f"lstm {year} {first:%Y-%m} {cfg['variant']} {cfg['layers']}x{cfg['units']}")
            for s in F.SEEDS:
                lstm[s][sel] = fcs[s]
            rounds[f"{first:%Y-%m}"] = {
                "first_origin": str(first.date()), "last_origin": str(o_days[sel[-1]].date()), "origins": int(len(sel)),
                "temperature_stats": fi["temp_stats"],
                "train_target_days": [str(rnd[0][0].date()), str(rnd[0][1].date())],
                "early_stopping_days": [str(rnd[1][0].date()), str(rnd[1][1].date())],
                "seeds": {str(s): {k: logs[s][k] for k in m.SEED_KEYS} for s in F.SEEDS}}
            del win
    fc = {"lstm": np.mean([lstm[s] for s in F.SEEDS], axis=0), **{f"lstm_seed_{s}": lstm[s] for s in F.SEEDS}}
    bad = [k for k, v in fc.items() if np.isnan(v).any()]
    if bad:
        raise SystemExit(f"STOP: NaN forecasts {bad}")
    diverged = [f"{r} seed {s}" for r, v in rounds.items() for s, x in v["seeds"].items()
                if not np.isfinite(x["best_val_mse"])]
    rec = {"year": year, "frozen": cfg, "device": str(m._device()), "data_start": f"{year}-01-02",
           "rounds": rounds, "diverged_seeds": diverged, "elapsed_s": round(time.perf_counter() - t0, 1)}
    log(f"recipe {year}: {len(origins)} origins, {rec['elapsed_s']} s")
    return fc, rec
