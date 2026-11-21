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
