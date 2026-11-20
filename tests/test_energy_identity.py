"""Feeder energy identity on the cached year (Layer 3 P3, N5).

head energy - billed = MV and DT losses + theft + offline (would-have-reported)
+ meter error, over 2024, from the cache files:

- head energy: feeder-head meter (``meter_frame_metered``; true value from
  ``meter_frame_true``); billed: household metered kWh (``household_daily``);
- losses: 11 kV lines and DTs (``state.parquet``; the head meter is at bus 650,
  downstream of the substation transformer);
- theft and offline: ``household_daily_labels.parquet``;
- meter error: (head metered - head true) - (billed - reported).

Tolerance, from the cache itself: the power flow's largest per-step feeder
balance error (``acceptance.json``) over every step, plus float32 storage
rounding of the household daily values (2^-23 of their total).
Skipped when the cache (or the P3 label file) is absent.
"""

import json

import numpy as np
import pandas as pd
import pytest

from src.data_source import config
from src.data_source import simulation as S

C = config.YEAR_CACHE_DIR


@pytest.fixture(scope="module")
def cache():
    if not (C / S.LABELS_FILE).exists():
        pytest.skip("year cache with the P3 label file absent")
    return S.energy_identity(C)


def test_energy_identity_closes(cache):
    c = cache
    meter_error = (c["head_metered"] - c["head_true"]) - (c["billed"] - c["reported"])
    lhs = c["head_metered"] - c["billed"]
    rhs = c["losses"] + c["theft"] + c["offline"] + meter_error
    print("\n" + "; ".join(f"{k} {v / 1e3:,.3f} MWh" for k, v in c.items() if k != "tol")
          + f"; meter error {meter_error / 1e3:,.3f} MWh; residual {lhs - rhs:.4f} kWh "
          f"(tolerance {c['tol']:.3f} kWh)")
    assert abs(lhs - rhs) <= c["tol"]


def test_true_energy_splits_without_double_counting(cache):
    """Sum of true household energy = reported (online) + offline + theft."""
    c = cache
    assert abs(c["true"] - (c["reported"] + c["offline"] + c["theft"])) <= c["tol"]


def test_head_energy_is_households_plus_losses(cache):
    """Power-flow balance: head (true) = true household energy + line and DT losses."""
    c = cache
    assert abs(c["head_true"] - c["true"] - c["losses"]) <= c["tol"]


# Stage 4 run sheet §2: the identity on injection 2 (its household files, the
# v1 theft-independent frames and state)
INJ2 = config.PROJECT_ROOT / "results" / "year_2024_inj2"


@pytest.mark.parametrize("window", ["test", "year"])
def test_energy_identity_closes_on_injection2(window):
    if not (INJ2 / S.LABELS_FILE).exists() or not (C / "state.parquet").exists():
        pytest.skip("injection-2 cache absent (scripts/reinject_theft.py, step A)")
    from src.analytics import evaluate as V
    w = V.NTL_TEST if window == "test" else V.NTL_YEAR
    rec = V.ntl_energy_identity(w, INJ2, frame_cache=C)
    assert rec["closes"] and abs(rec["residual_kwh"]) <= rec["tolerance_kwh"]
