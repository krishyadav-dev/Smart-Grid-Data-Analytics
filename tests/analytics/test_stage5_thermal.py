"""Stage 5.3 (thermal engine on dataset v2): the temperature features (standardised on each
training round's own training samples) and the extended paired bootstrap."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.analytics import evaluate as V


def test_temperature_features():
    from src.analytics import forecast as F
    days = pd.date_range("2024-01-01", periods=20)
    kd = np.random.default_rng(1).random((20, 96, 6))
    base = F.features(kd, days, n_dt=2)
    temp = np.arange(20 * 96, dtype=float) / 96 + 10.0                 # degC, rising one degree per day
    with pytest.raises(ValueError):                                    # no statistics, no temperature channels
        F.features(kd, days, n_dt=2, temp=temp)
    x = F.features(kd, days, n_dt=2, temp=temp, temp_stats=(15.0, 2.0))
    assert x.shape[2] == base.shape[2] + 2
    assert np.array_equal(x[..., :10], base[..., :10]) and np.array_equal(x[..., 12:], base[..., 10:])
    now, nxt = x[0, :, 10], x[0, :, 11]
    assert np.allclose(now, (temp - 15.0) / 2.0)
    assert np.allclose(nxt[:-96], now[96:])                             # day D's temperature, same time of day
    with pytest.raises(ValueError):
        F.features(kd, days, n_dt=2, temp=temp[:-1], temp_stats=(15.0, 2.0))


def test_temperature_stats_use_training_samples_only():
    from src.analytics import forecast as F
    days = pd.date_range("2024-01-01", periods=60)
    temp = np.repeat(np.arange(60, dtype=float), 96)                   # day index as the temperature
    rng_ = (pd.Timestamp("2024-01-20"), pd.Timestamp("2024-01-31"))   # training target days
    m, sd = F.temperature_stats(temp, days, rng_)
    d = F.samples(rng_, days, 1)[:, 1]
    covered = np.arange(d.min() - 7, d.max() + 1, dtype=float)        # input windows plus day D
    assert m == pytest.approx(covered.mean()) and sd == pytest.approx(np.repeat(covered, 96).std(ddof=1))
    later = temp.copy()
    later[(d.max() + 1) * 96:] += 100.0                                # data after the training days
    assert F.temperature_stats(later, days, rng_) == (m, sd)           # does not move the statistics
    first = F.temperature_stats(temp, days, (pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-31")))
    assert first[0] == pytest.approx(np.arange(1, 31, dtype=float).mean())   # DATA_START: lookback from day 1


def _thermal_script():
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("run_layer3_thermal", root / "scripts" / "run_layer3_thermal.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cand(rmse, n, diverged=()):
    return {"mean_hot_spot_rmse_k": rmse, "n_parameters": n,
            "seeds": {str(s): {"diverged": s in diverged} for s in (1, 2, 3)}}


def test_f2_rule_excludes_diverged_candidates_then_applies_frozen_criterion():
    m = _thermal_script()
    cands = {"direct a": _cand(0.5, 10, diverged=(2,)),          # lowest RMSE overall but one seed diverged
             "direct b": _cand(0.9, 10),
             "residual a": _cand(0.8, 30),
             "residual b": _cand(0.8, 20),                       # tie on RMSE: fewer parameters wins
             "residual c": _cand(0.85, 5)}
    r = m.decide_lstm(cands)
    assert r["chosen"] == "residual b" and r["lowest_rmse_over_all_candidates"] == "direct a"
    assert r["exclusion_changed_the_choice"] and r["excluded_for_diverged_seed"] == {"direct a": ["2"]}
    assert set(r["selectable"]) == {"direct b", "residual a", "residual b", "residual c"}
    with pytest.raises(SystemExit):                              # nothing selectable is a stop, not a pick
        m.decide_lstm({"x": _cand(0.5, 1, diverged=(1,))})


def test_f2_rule_on_the_stored_v2_selection():
    """The owner's decision (2026-11-30) on the stored candidates: the six direct candidates are not
    selectable (16 of 18 seeds diverged, and each has at least one), residual 2x64 is chosen."""
    import json
    from pathlib import Path
    m = _thermal_script()
    path = Path(__file__).resolve().parents[2] / "results" / "layer3_v2" / "thermal" / "summary.json"
    cands = json.loads(path.read_text(encoding="utf-8"))["lstm_selection"]["candidates"]
    assert sum(v["diverged"] for c in cands.values() for v in c["seeds"].values()) == 16
    r = m.decide_lstm(cands)
    assert set(r["excluded_for_diverged_seed"]) == {t for t in cands if t.startswith("direct")}
    assert r["chosen"] == "residual 2x64" and not r["exclusion_changed_the_choice"]


def test_frozen_v2_thermal_settings():
    import yaml
    from pathlib import Path
    from src.analytics import forecast as F
    from src.analytics import thermal as T
    path = Path(__file__).resolve().parents[2] / "config" / "layer3_thermal_params_v2.yaml"
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    lstm, tr = d["lstm"], d["training"]
    assert (lstm["variant"], lstm["layers"], lstm["units"]) == ("residual", 2, 64)      # the F2 decision's pick
    assert lstm["dropout"] == F.DROPOUT and (lstm["lookback_steps"], lstm["horizon_steps"]) == (F.LOOKBACK, F.HORIZON)
    assert (tr["lr"], tr["batch"], tr["max_epochs"], tr["patience"]) == (F.LR, F.BATCH, F.MAX_EPOCHS, F.PATIENCE)
    assert d["seeds"] == list(F.SEEDS)
    assert "2024-04-01..2024-04-30" in d["tuned_on"]["window"]
    assert "2024-05-01..2024-12-30" in d["walk_forward"]["test_origins"]
    assert d["tuned_on"]["decision"]["decided"].startswith("2026-11-30")
    assert (d["thermal"]["dt_min"], d["thermal"]["substeps"]) == (T.DT_MIN, T.SUBSTEPS)
    n_feat = 1 + 2 + 7 + 13 + 3 + 2                         # the v1 channels plus the two temperature channels
    assert F.n_parameters(F.build_model(n_feat, lstm["layers"], lstm["units"])) == lstm["n_parameters"]


def test_paired_bootstrap_extra_model():
    rng = np.random.default_rng(0)
    ref = rng.normal(60, 5, (20, 96, 3))
    th = {"lstm": ref + rng.normal(0, 1, ref.shape), "persistence": ref + rng.normal(0, 2, ref.shape),
          "seasonal_naive": ref + rng.normal(0, 3, ref.shape), "lstm_no_temp": ref + rng.normal(0, 1.5, ref.shape)}
    lol_ref = rng.random((20, 3))
    lol = {m: lol_ref + rng.random((20, 3)) * s for m, s in
           (("lstm", 0.1), ("persistence", 0.2), ("seasonal_naive", 0.3), ("lstm_no_temp", 0.15))}
    base = V.paired_bootstrap({k: th[k] for k in ("lstm", "persistence", "seasonal_naive")}, ref,
                              {k: lol[k] for k in ("lstm", "persistence", "seasonal_naive")}, lol_ref, n=200)
    ext = V.paired_bootstrap(th, ref, lol, lol_ref, n=200, extra=("lstm_no_temp",))
    for k, v in base.items():
        assert ext[k] == v                                             # the v1 statistics are unchanged
    r = ext["rmse_lstm_no_temp_minus_lstm_k"]
    assert r["point"] > 0 and r["ci95"][0] > 0 and r["lstm_better"]
    assert "lol_error_lstm_no_temp_minus_lstm_h" in ext
