"""Paper revision infrastructure: hash guard exclusions and the heavy-job queue."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_guard_excludes_revision_outputs_only():
    g = _load("revision_guard")
    assert g._excluded("results/layer3_v2/ntl_inj4/x.parquet")
    assert g._excluded("results/final/revision/plan.md")
    assert g._excluded("config/revision_e1.yaml")
    assert not g._excluded("results/layer3_v2/fault/summary.json")
    assert not g._excluded("config/layer3_params_v2.yaml")
    assert not g._excluded("config/relay.yaml")


def test_guard_freezes_the_phase4b_commit_set():
    g = _load("revision_guard")
    for f in ("src/analytics/ntl_step.py", "src/analytics/evaluate.py", "scripts/run_phase4b.py"):
        assert f in g.FROZEN_FILES


def test_heavy_queue_runs_a_command_and_releases_the_lock(tmp_path, monkeypatch):
    h = _load("revision_heavy")
    # Use a private lock: the real queue lock is held while the full suite itself runs through
    # revision_heavy.py, and waiting on it here would block forever.
    monkeypatch.setattr(h, "LOCK", tmp_path / "heavy.lock")
    monkeypatch.setattr(h, "LOG", tmp_path / "heavy.log")
    monkeypatch.setattr(h, "CURRENT", tmp_path / "heavy.current")
    rc = h.run("unit-test", [sys.executable, "-c", "print('ok')"], poll_s=0.1)
    assert rc == 0
    rc = h.run("unit-test-2", [sys.executable, "-c", "import sys; sys.exit(3)"], poll_s=0.1)
    assert rc == 3
