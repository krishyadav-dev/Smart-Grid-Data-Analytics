"""Stage 5.2 (theft engine on dataset v2): the population fingerprint and the offline-sweep
episode model with its frozen parameters."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


def test_fingerprint_is_order_and_value_sensitive():
    from src.data_source import simulation_v2 as S2
    t = pd.DataFrame({"household": [1, 2], "source": ["H001", "H002"], "dt": ["dt_a", "dt_b"],
                      "lv_phase": ["a", "b"], "thief": [False, True], "attack": ["", "h3"],
                      "onset": ["", "2024-03-01"]})
    h = S2._fingerprint(t)
    assert h == S2._fingerprint(t[list(reversed(t.columns))])          # column order does not matter
    assert h != S2._fingerprint(t.iloc[::-1])                          # row order does
    u = t.copy()
    u.loc[1, "attack"] = "h4"
    assert h != S2._fingerprint(u)


def test_offline_episode_model():
    from src.data_source import offline_sweep as O
    for r in (0.007, 0.02, 0.05):
        p = O.start_probability(r)
        assert abs(3 * p / (1 + 3 * p) - r) < 1e-15                    # stationary share = r
    m = O.episode_mask(4000, 366, O.start_probability(0.05), np.random.default_rng(3))
    assert abs(m.mean() - 0.05) < 0.003
    runs = np.diff(np.concatenate([np.zeros((4000, 1), int), m.astype(int), np.zeros((4000, 1), int)], axis=1), axis=1)
    lengths = np.flatnonzero(runs.ravel() == -1) - np.flatnonzero(runs.ravel() == 1)
    assert 2.6 < lengths.mean() < 3.2                                  # geometric, mean 3 (cut at year end)
    a = O.episode_mask(50, 30, 0.1, np.random.default_rng(9))
    assert np.array_equal(a, O.episode_mask(50, 30, 0.1, np.random.default_rng(9)))
    assert O.rate_tag(0.007) == "rate_0p7pct" and O.rate_tag(0.05) == "rate_5pct"


def test_frozen_sweep_parameters_match_module():
    from src.data_source import generator_v2 as G
    from src.data_source import offline_sweep as O
    sp = G.load_frozen()["offline"]["sweep_parameters"]
    assert [float(r["rate"]) for r in sp["rates"]] == [0.007, 0.02, 0.05]
    for r in sp["rates"]:
        assert O.start_probability(float(r["rate"])) == pytest.approx(float(r["start_probability"]), abs=1e-15)
    assert sp["stream"] == O.STREAM and float(sp["mean_episode_days"]) == O.MEAN_EPISODE_DAYS
