"""Stage 5.1 (fault engine on dataset v2): the dataset switch and the frozen v2 parameters."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

from src.analytics import evaluate as V
from src.analytics import fault_engine as E

ROOT = Path(__file__).resolve().parents[2]
PARAMS_V2 = ROOT / "config" / "layer3_params_v2.yaml"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fault_runner_v2_paths_never_touch_v1():
    m = _script("run_layer3_fault")
    m.set_dataset("v2")
    rel = {k: getattr(m, k).relative_to(ROOT).as_posix()
           for k in ("OUT", "BATCH", "RECORDS", "P2_DIR", "PARAMS", "TEST_MARKER", "YEAR_DIR", "LABELS")}
    assert rel["OUT"] == "results/layer3_v2/fault" and rel["PARAMS"] == "config/layer3_params_v2.yaml"
    assert rel["RECORDS"].startswith("results/faults_2024_v2/") and rel["LABELS"].startswith("results/faults_2024_v2/")
    assert rel["YEAR_DIR"] == "results/year_2024_v2"
    assert all("layer3/" not in v and v != "config/layer3_params.yaml" for v in rel.values())
    m.set_dataset("v1")
    assert m.PARAMS.name == "layer3_params.yaml" and m.OUT.relative_to(ROOT).as_posix() == "results/layer3/fault"


def test_frozen_v2_parameters():
    if not PARAMS_V2.exists():
        pytest.skip("config/layer3_params_v2.yaml is written by Stage 5.1 (commit D1)")
    d = yaml.safe_load(PARAMS_V2.read_text(encoding="utf-8"))
    p = E.load_params(PARAMS_V2)
    assert p.rho_star in V.GRID_RHO and p.coincidence_samples in V.GRID_WINDOW
    assert p.balance_tol in V.GRID_TOL and p.delta_pp in V.GRID_DELTA
    assert d["tuned_on"]["dataset"] == "v2" and "layer3_v2" in d["tuned_on"]["source"]
    assert "faults_tune" in d["tuned_on"]["faults"] and "quiet_tune" in d["tuned_on"]["quiet"]
    assert d["order"] == ["rho_star", "coincidence_samples", "balance_tol", "delta_pp"]
