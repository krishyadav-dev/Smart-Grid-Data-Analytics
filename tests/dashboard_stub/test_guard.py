"""Phase 5: the dashboard stub never reads a label, a truth file or the sealed injection 3.

The stub's code reads files only through the whitelists in ``app.Files``; these tests scan its source for any name on
the leakage list, check the whitelists, and check that the feed files it serves carry no label column.
"""

import json
import re
from pathlib import Path

import pytest

from src.analytics import leakage as L
from src.dashboard_stub import app as A

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "src" / "dashboard_stub"
CODE = sorted(p for p in PKG.rglob("*") if p.suffix in (".py", ".html") and "__pycache__" not in p.parts)

FILE_LIKE = re.compile(r"[\w.\-/]*(truth|labels?)[\w.\-]*\.(parquet|json|csv|npz|yaml|jsonl)", re.I)
FORBIDDEN_PATHS = ("inj3", "sealed", "year_2024", "faults_2024", "results/final/phase3", "results/final/phase4",
                   "phase5/demo", "unbalance_scenarios", "lv_topology", "lv_events", "selection_v2", "households.parquet")


def test_package_files_found():
    assert {p.name for p in CODE} >= {"app.py", "index.html", "__main__.py", "__init__.py"}


@pytest.mark.parametrize("path", CODE, ids=lambda p: p.name)
def test_no_leakage_name_in_stub_code(path):
    text = path.read_text(encoding="utf-8")
    hits = [n for n in L.LABEL_FILES + L.LABEL_COLUMNS + (L.EVENT_ID_FIELD,) if n in text]
    assert hits == [], f"{path.name} names {hits}"
    assert not FILE_LIKE.search(text), f"{path.name} names a truth/labels file: {FILE_LIKE.search(text).group(0)}"
    bad = [p for p in FORBIDDEN_PATHS if p in text]
    assert bad == [], f"{path.name} names {bad}"


@pytest.mark.parametrize("path", [p for p in CODE if p.suffix == ".py"], ids=lambda p: p.name)
def test_stub_imports_no_engine_or_layer1_module(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import)\s+src\.(analytics|data_source|offline_pipeline)", text, re.M)
    assert not re.search(r"^\s*from\s+\.\.\s*(analytics|data_source)", text, re.M)
    for mod in L.LABEL_MODULES:
        assert not re.search(rf"^\s*(from|import)\s+[\w.]*\b{mod}\b", text, re.M), mod


def test_whitelists_hold_no_label_file():
    names = A.CONFIG_FILES + A.FEED_FILES + A.LIVE_FILES
    assert not set(names) & set(L.LABEL_FILES)
    assert A.CLAIMS_FILE.name == "claims.json" and A.CLAIMS_FILE.parent == PKG


def test_files_refuse_anything_off_the_whitelist(tmp_path):
    f = A.Files(A.StubSettings(config_dir=tmp_path, feed_dir=tmp_path, live_dir=tmp_path))
    for kind, bad in (("feed", "households.parquet"), ("live", "../x.json"), ("config", "dataset_v2.yaml"),
                      ("feed", "summary.json"), ("live", "lv_outages_test_nominal.parquet")):
        with pytest.raises(PermissionError):
            f.path(kind, bad)
    for name in L.LABEL_FILES:
        for kind in ("config", "feed", "live"):
            with pytest.raises(PermissionError):
                f.path(kind, name)


def _keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from _keys(v)


FEED = ROOT / "results" / "final" / "phase5" / "feed"


@pytest.mark.parametrize("name", A.FEED_FILES)
def test_feed_files_carry_no_label_key(name):
    p = FEED / name
    if not p.exists():
        pytest.skip("feed not built (scripts/build_stub_feed.py)")
    doc = json.loads(p.read_text(encoding="utf-8"))
    bad = set(_keys(doc)) & (set(L.LABEL_COLUMNS) | {L.EVENT_ID_FIELD, "thief", "attack", "onset", "severity"})
    assert not bad, f"{name} has label-like keys {bad}"
    if name != "meta.json":                       # meta.json's prose says the blind-test draw is not read
        text = p.read_text(encoding="utf-8")
        assert "sealed" not in text and "inj3" not in text


def test_feed_meta_names_no_sealed_input():
    p = FEED / "meta.json"
    if not p.exists():
        pytest.skip("feed not built")
    meta = json.loads(p.read_text(encoding="utf-8"))
    for v in meta["inputs"].values():
        assert not any(b in v["path"] for b in ("inj3", "sealed", "year_2024"))
        assert Path(v["path"]).name not in L.LABEL_FILES
