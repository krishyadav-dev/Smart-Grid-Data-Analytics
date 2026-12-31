"""Hash guard for the paper revision (plan results/final/revision/paper_revision_plan.md, guardrail G3).

Records SHA-256 of every frozen dataset-v2 input and output before the revision experiments start,
and checks after each experiment that none of them changed and that no new file appeared inside a
frozen folder.  The revision experiments write only to results/revision/<exp>/ (and, for E3, the new
injection-4 folders, which are excluded here).

    python scripts/revision_guard.py snapshot            # main checkout, once, before any experiment
    python scripts/revision_guard.py check               # any checkout; absent files are allowed
    python scripts/revision_guard.py check --strict      # main checkout; absent files fail too

In an experiment worktree the git-ignored inputs are junctions to the main checkout or partial
copies, so files of the manifest may be absent there; a changed hash or a new file always fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "results" / "revision" / "guard" / "frozen_manifest.json"

# Frozen folders (every file below them) and frozen single files, relative to ROOT.
FROZEN_DIRS = [
    "results/layer3_v2",
    "results/final",
    "results/year_2024_v2",
    "results/year_2024_v2_inj3",
    "results/faults_2024_v2",
    "data/era5",
    "data/emarc",
    "data/fallback",
    "config",
]
FROZEN_FILES = [
    # Phase 4b frozen-commit set (scripts/run_phase4b.py:565-572) and the engines the
    # revision must reuse unchanged; new logic goes in new modules (guardrail G4).
    "src/analytics/ntl_step.py",
    "src/analytics/evaluate.py",
    "scripts/run_phase4b.py",
    "src/analytics/fault_engine.py",
    "src/analytics/ntl_engine.py",
    "src/analytics/ntl_detector.py",
    "src/analytics/thermal.py",
    "src/analytics/forecast.py",
    "src/data_source/faults.py",
    "src/data_source/theft_injector.py",
    "src/data_source/theft_reinjection.py",
    "src/data_source/metering.py",
]
# New outputs of the revision that live inside frozen folders.
EXCLUDE_PREFIXES = [
    "results/layer3_v2/ntl_inj4/",
    "results/layer3_v2/ntl_inj5/",
    "results/final/revision/",
    "config/revision_",
]
SKIP_NAMES = {"__pycache__", ".pytest_cache"}


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def _excluded(rel: str) -> bool:
    return any(rel.startswith(x) for x in EXCLUDE_PREFIXES) or any(
        part in SKIP_NAMES for part in rel.split("/"))


TEXT_SUFFIXES = {".py", ".md", ".json", ".yaml", ".yml", ".conf", ".txt", ".csv", ".html", ".toml"}


def _sha256(p: Path) -> str:
    """SHA-256 of the content; text files are hashed with CRLF -> LF, so the same committed file
    hashes alike in checkouts with different line-ending conversion (main vs worktrees)."""
    h = hashlib.sha256()
    if p.suffix.lower() in TEXT_SUFFIXES and p.stat().st_size < 50_000_000:
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _walk() -> list[Path]:
    out: list[Path] = []
    for d in FROZEN_DIRS:
        base = ROOT / d
        if base.exists():
            out.extend(p for p in base.rglob("*") if p.is_file() and not _excluded(_rel(p)))
    for f in FROZEN_FILES:
        p = ROOT / f
        if p.is_file():
            out.append(p)
    return sorted(set(out))


def snapshot() -> int:
    files = _walk()
    entries = {_rel(p): {"size": p.stat().st_size, "sha256": _sha256(p)} for p in files}
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps({"root_note": "paths relative to the repository root",
                                    "frozen_dirs": FROZEN_DIRS, "frozen_files": FROZEN_FILES,
                                    "exclude_prefixes": EXCLUDE_PREFIXES,
                                    "files": entries}, indent=1, sort_keys=True), encoding="utf-8")
    total = sum(e["size"] for e in entries.values())
    print(f"snapshot: {len(entries)} files, {total / 1e9:.2f} GB -> {_rel(MANIFEST)}")
    return 0


def check(strict: bool) -> int:
    if not MANIFEST.exists():
        print(f"FAIL: no manifest at {_rel(MANIFEST)}; run snapshot in the main checkout first")
        return 2
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    changed, absent, new = [], [], []
    for rel, e in man.items():
        p = ROOT / rel
        if not p.is_file():
            absent.append(rel)
            continue
        size_differs = p.suffix.lower() not in TEXT_SUFFIXES and p.stat().st_size != e["size"]
        if size_differs or _sha256(p) != e["sha256"]:
            changed.append(rel)
    for p in _walk():
        rel = _rel(p)
        if rel not in man:
            new.append(rel)
    for label, items in (("CHANGED", changed), ("NEW in frozen folder", new)):
        for rel in items[:50]:
            print(f"{label}: {rel}")
    if absent:
        print(f"absent (allowed in a worktree): {len(absent)} files")
        if strict:
            for rel in absent[:50]:
                print(f"ABSENT: {rel}")
    ok = not changed and not new and not (strict and absent)
    print(f"guard: {'PASS' if ok else 'FAIL'} ({len(man)} in manifest, {len(changed)} changed, "
          f"{len(new)} new, {len(absent)} absent)")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("snapshot")
    c = sub.add_parser("check")
    c.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    return snapshot() if a.cmd == "snapshot" else check(a.strict)


if __name__ == "__main__":
    sys.exit(main())
