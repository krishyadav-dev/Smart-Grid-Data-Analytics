"""Layer 3 leakage guards (plan §4; Stage 1 run sheet rules 1-2; Stage 2 run sheet §0).

1. No engine module references a label file or label column
   (:mod:`src.analytics.leakage`) or imports the evaluator.
2. No engine module uses the event record's ``event_id`` (rule 1).
3. No engine module reads a non-physical meter: meters are selected by role in
   :mod:`src.analytics.meters` only, never by unit number or meter id.
4. No engine module imports a Layer 1 module that reads the true frame or
   rebuilds the labelled population (:data:`leakage.LABEL_MODULES`).
5. The consumer index the theft engine reads holds household, DT and bus only.

Engine modules = every module under ``src/analytics`` except the evaluator
(the only module allowed to read labels), the label list itself and the
package ``__init__``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.analytics import leakage as L
from src.data_source import ntl_inputs

ROOT = Path(__file__).resolve().parents[2]
ANALYTICS = ROOT / "src" / "analytics"
NOT_ENGINE = {"evaluate.py", "leakage.py", "__init__.py"}
ROLE_FILTER = "meters.py"          # the one place that names the excluded role


def engine_modules() -> list[Path]:
    return sorted(p for p in ANALYTICS.glob("*.py") if p.name not in NOT_ENGINE)


def test_engine_modules_exist():
    names = {p.name for p in engine_modules()}
    assert {"zones.py", "unbalance.py", "meters.py", "thermal.py", "forecast.py"} <= names


@pytest.mark.parametrize("path", engine_modules(), ids=lambda p: p.name)
def test_no_label_files_or_columns(path):
    text = path.read_text(encoding="utf-8")
    hits = [n for n in L.LABEL_FILES + L.LABEL_COLUMNS if n in text]
    assert hits == [], f"{path.name} references labels {hits}"
    assert not re.search(r"^\s*(from|import)\s+[\w.]*evaluate\b|from\s+\.\s+import\s+[^\n]*\bevaluate\b",
                         text, re.M), f"{path.name} imports the evaluator"


@pytest.mark.parametrize("path", engine_modules(), ids=lambda p: p.name)
def test_no_event_id(path):
    assert L.EVENT_ID_FIELD not in path.read_text(encoding="utf-8"), \
        f"{path.name} uses the event record's {L.EVENT_ID_FIELD} (run sheet rule 1)"


@pytest.mark.parametrize("path", engine_modules(), ids=lambda p: p.name)
def test_no_virtual_meter_reads(path):
    text = path.read_text(encoding="utf-8")
    assert "unit_id" not in text, f"{path.name} selects meters by unit number"
    assert not re.search(r"\bm0[1-9]\b", text), f"{path.name} names a bus-level meter id"
    assert not re.search(r"\bload_\d{3}_", text), f"{path.name} names a bus-level meter point"
    if path.name != ROLE_FILTER:
        assert "bus_virtual" not in text, f"{path.name} names the bus-level meter role"


def test_role_filter_returns_physical_meters_only():
    from src.analytics import meters as M
    from src.ingestion.config import load_meters
    allm = load_meters().meters
    virtual = {m.meter_id for m in allm if str(m.role) == "bus_virtual"}
    assert len(virtual) == 9
    ph = {m.meter_id for m in M.physical_meters()}
    assert ph == {f"m{k}" for k in range(10, 24)} and not ph & virtual
    for mid in virtual:
        with pytest.raises(M.NotPhysicalMeter):
            M.meter(mid)



def _imports_module(text: str, mod: str) -> bool:
    return bool(re.search(rf"^\s*(from|import)\s+[\w.]*\b{mod}\b|^\s*from\s+[\w.]+\s+import\s+[^\n]*\b{mod}\b",
                          text, re.M))


@pytest.mark.parametrize("path", engine_modules(), ids=lambda p: p.name)
def test_no_label_module_imports(path):
    text = path.read_text(encoding="utf-8")
    hits = [m for m in L.LABEL_MODULES if _imports_module(text, m)]
    assert hits == [], f"{path.name} imports the Layer 1 module(s) {hits}"


def test_label_module_regex_catches_imports():
    bad = ("from src.data_source import simulation as S\n", "import src.data_source.metering\n",
           "from src.data_source.ntl_inputs import build\n", "from src.data_source import faults, households\n")
    for src in bad:
        assert any(_imports_module(src, m) for m in L.LABEL_MODULES), src
    assert not any(_imports_module("from src.data_source import theft_injector\n", m) for m in L.LABEL_MODULES)


# Stage 3 run sheet §6: the thermal engine reads only metered DT currents,
# config/meters.yaml, dts.parquet and the ERA5 file (and its own frozen settings)
THERMAL_MODULES = ("thermal.py", "forecast.py")
THERMAL_FILES = {"meter_frame_metered.parquet", "dts.parquet", "era5_t2m_delhi_2024_ist_15min.parquet",
                 "meters.yaml", "layer3_thermal_params.yaml"}


@pytest.mark.parametrize("name", [n for n in THERMAL_MODULES if (ANALYTICS / n).exists()])
def test_thermal_engine_inputs(name):
    text = (ANALYTICS / name).read_text(encoding="utf-8")
    named = set(re.findall(r"[\w.-]+\.(?:parquet|yaml|json|npz|csv)", text))
    assert named <= THERMAL_FILES, f"{name} names files outside the thermal inputs: {named - THERMAL_FILES}"


def test_stage4_engine_files_carry_no_labels():
    """Stage 4 run sheet §0: every engine-facing file in the injection-2 input
    directories has only its listed columns and no label column, and the AMI
    export there is timestamps x household ids only."""
    import pyarrow.parquet as pq
    for rel, cols in L.STAGE4_ENGINE_FILES.items():
        assert any(rel.startswith(d + "/") for d in L.STAGE4_INPUT_DIRS), rel
        assert not set(cols) & set(L.LABEL_COLUMNS) and Path(rel).name not in L.LABEL_FILES, rel
    from src.analytics import ntl_engine as N
    assert N.HOUSEHOLD_DAILY_COLUMNS == ("household", "date", "metered_kwh")
    found = 0
    for d in L.STAGE4_INPUT_DIRS:
        base = ROOT / d
        if not base.exists():
            continue
        for p in base.rglob("*.parquet"):
            if p.name in L.LABEL_FILES:
                continue
            names = pq.read_schema(p).names
            hits = set(names) & set(L.LABEL_COLUMNS)
            rel = p.relative_to(ROOT).as_posix()
            if rel in L.STAGE4_ENGINE_FILES:
                # the engine reads only the listed columns of a mixed file
                assert set(L.STAGE4_ENGINE_FILES[rel]) <= set(names), rel
                continue
            if p.parent.name == "ami":
                assert names[0] == "timestamp" and all(n.startswith("hh_") for n in names[1:]), rel
            elif p.parent.name == "lambda_sweep":
                continue                                   # Layer 1 sweep output, not an engine input
            assert not hits, f"{rel} carries label columns {sorted(hits)}"
            found += 1
    if not found:
        pytest.skip("injection-2 inputs absent (scripts/reinject_theft.py, step A)")


def test_consumer_index_columns():
    assert tuple(ntl_inputs.CONSUMER_INDEX_COLUMNS) == L.CONSUMER_INDEX_COLUMNS
    path = ntl_inputs.OUT_DIR / "consumer_index.parquet"
    if not path.exists():
        pytest.skip("consumer_index.parquet is written by scripts/build_ntl_inputs.py (step A)")
    import pyarrow.parquet as pq
    assert tuple(pq.read_schema(path).names) == L.CONSUMER_INDEX_COLUMNS


@pytest.mark.parametrize("archive", [L.PHASE4A_INPUT_DIR, L.INJ3_ARCHIVE_DIR])
def test_phase4a_archive_carries_engine_columns_only(archive):
    """Phase 4a (and Phase 4b's injection 3 archive): the head-end archive the theft engine reads holds exactly the
    engine columns (household daily) and timestamps x household ids (block-load profiles); no label column, no
    label file."""
    import pyarrow.parquet as pq
    base = ROOT / archive
    for rel, cols in L.PHASE4A_ENGINE_FILES.items():
        assert rel.startswith(L.PHASE4A_INPUT_DIR + "/") and not set(cols) & set(L.LABEL_COLUMNS)
    files = sorted(base.rglob("*.parquet")) if base.exists() else []
    if not files:
        pytest.skip("the head-end archive is written by scripts/build_hes_archive.py (Phase 4a)")
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        assert p.name not in L.LABEL_FILES, rel
        names = pq.read_schema(p).names
        if p.parent.name == "ami":
            assert names[0] == "timestamp" and all(n.startswith("hh_") for n in names[1:]), rel
        else:
            assert tuple(names) == ("household", "date", "metered_kwh"), rel


def test_roster_index_is_household_and_dt_only():
    """Phase 4a: the head-end roster gives the consumer index household -> DT (no LV phase)."""
    import csv
    from src.analytics import ntl_engine as N
    path = ROOT / "config" / "consumer_roster_v2.csv"
    with path.open(encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert header == ["meter_id", "household", "dt", "bus"]
    idx = N.read_roster_index(path)
    assert idx.index.name == "household" and idx.name == "dt" and len(idx) == 5824
    ci = ROOT / "results" / "layer3_v2" / "ntl" / "consumer_index.parquet"
    if ci.exists():
        import pandas as pd
        pd.testing.assert_series_equal(idx, N.read_consumer_index(ci), check_exact=True)


def test_injection3_is_sealed_and_unchanged():
    """Phase 4b: injection 3's label files sit in the sealed directory with the SHA-256 recorded at the draw; the
    engine-facing files carry no label column; no engine module or script names the sealed directory (only the
    evaluator-driving test step will, after the method is frozen)."""
    import hashlib
    import json
    import pyarrow.parquet as pq
    rec_path = ROOT / L.INJ3_RECORD
    if not rec_path.exists():
        pytest.skip("injection 3 not drawn yet")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    base = ROOT / L.INJ3_DIR
    on_disk = {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}
    assert on_disk == set(rec["sha256"]), "files added to or removed from injection 3 since the draw"
    for rel, h in rec["sha256"].items():
        assert hashlib.sha256((base / rel).read_bytes()).hexdigest() == h, rel
    sealed = {f"sealed/{n}" for n in ("households.parquet", "household_daily.parquet", "household_daily_labels.parquet",
                                      "reinject_info.json")}
    assert sealed == set(rec["sealed_files"]) and all(n.split("/", 1)[1] in L.LABEL_FILES or "daily" in n
                                                      for n in sealed)
    for rel, cols in L.INJ3_ENGINE_FILES.items():
        assert tuple(pq.read_schema(ROOT / rel).names) == cols
    for p in (base / "ami").glob("*.parquet"):
        names = pq.read_schema(p).names
        assert names[0] == "timestamp" and all(n.startswith("hh_") for n in names[1:])
    for p in [*engine_modules(), *sorted((ROOT / "scripts").glob("*.py"))]:
        assert "v2_inj3/sealed" not in p.read_text(encoding="utf-8"), f"{p.name} names the sealed directory"


def _string_owners(text: str, needle: str) -> set:
    """Names of the top-level functions whose body holds a string constant containing ``needle``, plus
    '<module>' if such a constant sits outside every top-level function."""
    import ast

    def count(node) -> int:
        return sum(isinstance(n, ast.Constant) and isinstance(n.value, str) and needle in n.value
                   for n in ast.walk(node))
    tree = ast.parse(text)
    owners, inside = set(), 0
    for fn in tree.body:
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and count(fn):
            owners.add(fn.name)
            inside += count(fn)
    if count(tree) > inside:
        owners.add("<module>")
    return owners


def test_string_owner_helper():
    src = "X = 'a'\ndef f():\n    return 'xa_file'\ndef g():\n    return 1\n"
    assert _string_owners(src, "a_file") == {"f"}
    assert _string_owners("Y = 'a_file'\n", "a_file") == {"<module>"}


def test_source_groups_reader_is_exclusion_mask_only():
    """Phase 4b, owner decision D3: the source-group file has exactly household and an integer group; among the
    engine modules only ``ntl_step.same_source_mask`` names it or its group column, and that function returns a
    boolean (n, n) same-source mask.  The groups agree with the evaluator's source groups (same partition)."""
    import numpy as np
    import pyarrow.parquet as pq
    fname, func = L.SOURCE_GROUPS_READER
    stem = Path(L.SOURCE_GROUPS_FILE).stem
    for p in engine_modules():
        text = p.read_text(encoding="utf-8")
        for needle in (stem, "source_group"):
            owners = _string_owners(text, needle)
            if p.name == fname:
                assert owners == {func}, f"{p.name}: {needle!r} named outside {func}: {owners}"
            else:
                assert not owners and needle not in text, f"{p.name} names {needle!r}"
    path = ROOT / L.SOURCE_GROUPS_FILE
    if not path.exists():
        pytest.skip("the source-group file is written by scripts/build_source_groups_v2.py (Phase 4b)")
    schema = pq.read_schema(path)
    assert tuple(schema.names) == L.SOURCE_GROUPS_COLUMNS
    assert str(schema.field("source_group").type).startswith("int")
    import pandas as pd
    from src.analytics import ntl_step
    from src.analytics import evaluate as V
    g = pd.read_parquet(path).set_index("household").source_group
    assert g.min() == 0 and g.max() == 55 and g.nunique() == 56 and len(g) == 5824
    ev = V.load_source_groups(ROOT / "results" / "year_2024_v2").reindex(g.index)
    assert pd.crosstab(g, ev).astype(bool).sum(axis=1).eq(1).all(), "a group spans two evaluator sources"
    hh = list(g.index[:300])
    m = ntl_step.same_source_mask(hh)
    assert m.dtype == bool and m.shape == (300, 300) and m.diagonal().all() and (m == m.T).all()
    assert np.array_equal(m, g.to_numpy()[:300, None] == g.to_numpy()[None, :300])
