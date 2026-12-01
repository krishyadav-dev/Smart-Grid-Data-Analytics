"""Phase 4a: the theft runner's consumer-data source switch (``--source hes``) and the equality helpers."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def R():
    spec = importlib.util.spec_from_file_location("run_layer3_ntl_inj2_p4a", ROOT / "scripts" / "run_layer3_ntl_inj2.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_hes_source_repoints_only_the_consumer_inputs(R):
    R.set_dataset("v2")
    before = {k: dict(v) for k, v in R.INPUTS.items()}
    R.set_source("hes")
    assert R.AMI == R.HES_ARCHIVE / "ami"
    assert R.INPUTS["real"]["household_daily"] == R.HES_ARCHIVE / "household_daily.parquet"
    for name, paths in before.items():                       # meter frames, L^_tech, ideal meters unchanged
        for k, p in paths.items():
            if (name, k) != ("real", "household_daily"):
                assert R.INPUTS[name][k] == p
    R.set_source("export")
    assert R.AMI == R.INJ2 / "ami" and R.INPUTS == before


def test_hes_source_is_v2_only(R):
    R.set_dataset("v1")
    with pytest.raises(SystemExit):
        R.set_source("hes")


def test_hes_source_refused_for_scoring_commands(R):
    with pytest.raises(SystemExit, match="allowed"):
        R.main(["--dataset", "v2", "--source", "hes", "balance"])


def test_diff_keys_is_exact_and_names_paths(R):
    a = {"x": 1.0, "y": {"z": [1, 2.5]}, "w": "s"}
    assert R._diff_keys(a, R._json_norm(a)) == []
    b = {"x": 1.0 + 1e-15, "y": {"z": [1, 2.5]}, "v": 0}
    d = R._diff_keys(a, b)
    assert ".x" in d and any("missing" in s for s in d)
    assert R._count_leaves(a) == 4


def test_array_hash_sees_dtype_shape_and_values(R):
    x = np.arange(6, dtype=np.float32).reshape(2, 3)
    assert R._array_hash(x) == R._array_hash(x.copy())
    assert R._array_hash(x) != R._array_hash(x.astype(np.float64))
    assert R._array_hash(x) != R._array_hash(x.reshape(3, 2))
    y = x.copy()
    y[1, 2] = np.nan
    assert R._array_hash(x) != R._array_hash(y)
