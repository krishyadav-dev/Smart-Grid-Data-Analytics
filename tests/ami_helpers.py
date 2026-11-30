"""Synthetic consumer-meter fleets for the Phase 2 tests (no simulation cache needed)."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from src.data_source.consumer_meters import U16_MISSING, ConsumerFleet

T0 = pd.Timestamp("2024-03-11")
DTS = ("dt_634_1", "dt_671_1", "dt_675_1")


def make_fleet(n: int = 12, n_days: int = 2, seed: int = 0, offline=(), v_ln: float = 252.0) -> ConsumerFleet:
    """``n`` meters round-robin over three DTs and the three LV phases.  ``offline``: (meter row, day) pairs."""
    rng = np.random.default_rng(seed)
    ids = [f"c{i + 1:05d}" for i in range(n)]
    hh = [f"hh_{i + 1:05d}" for i in range(n)]
    dt_idx = np.arange(n) % 3
    phase = (np.arange(n) // 3) % 3
    nb = n_days * 96
    wh = rng.integers(0, 1500, (n, nb)).astype(np.uint16)
    v100 = np.rint((v_ln + rng.uniform(-1.5, 1.5, (3, 3, nb))) * 100).astype(np.uint16)
    daily = rng.uniform(1, 30, (n, n_days)).astype(np.float32)
    for m, d in offline:
        wh[m, d * 96:(d + 1) * 96] = U16_MISSING
        daily[m, d] = np.nan
    return ConsumerFleet(ids, hh, list(DTS), dt_idx, phase, T0, wh, v100, daily)


def write_roster(path: Path, fleet: ConsumerFleet) -> Path:
    with Path(path).open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["meter_id", "household", "dt", "bus"])
        for m, h, k in zip(fleet.ids, fleet.household, fleet.dt_idx):
            w.writerow([m, h, fleet.dt_names[k], fleet.dt_names[k].split("_")[1]])
    return Path(path)
