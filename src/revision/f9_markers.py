"""Paper revision F9: resumable stage markers, write/read path guards and the stream registry checks.

- A stage writes ``<year root>/markers/<stage>.started`` when it starts and ``<stage>.done`` (JSON: outputs with
  size and sha256, elapsed, info) when it ends.  A stage with ``.done`` is never run again; a stage with ``.started``
  and no ``.done`` was interrupted: its own outputs are removed and it runs from the start (the HES archive keeps
  its complete months, the frozen resume rule).
- :class:`ReadLog` records every file the stage opens through pandas / pyarrow / numpy readers; :func:`check_reads`
  fails on any read of a 2024 v2 cache or a v1 folder (allow-list: frozen configs and inputs that do not depend on
  the load year).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from contextlib import contextmanager
from pathlib import Path

from src.data_source import config

ROOT = config.PROJECT_ROOT

# reads that an F9 stage must never make (normalised, lower case, forward slashes)
FORBIDDEN_READ_PARTS = ("results/year_2024_v2", "results/year_2024/", "results/year_2024_inj", "results/layer3/",
                        "results/faults_2024_v2", "results/layer3_v2/ntl/hes_archive", "results/layer3_v2/ntl_inj",
                        "results/layer3_v2/thermal")
# allowed although under a forbidden part: none at present (frozen configs live in config/)
ALLOWED_READS: tuple = ()


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _norm(p) -> str:
    return str(Path(p).resolve()).replace("\\", "/").lower()


def assert_f9_write(path) -> Path:
    """Every F9 write goes under results/year_<Y>_f9/, results/year_scratch_f9/ or results/revision/f9/."""
    p = _norm(path)
    root = _norm(ROOT)
    ok = any(p.startswith(f"{root}/{x}") for x in ("results/revision/f9", "results/year_scratch_f9")) or \
        (p.startswith(f"{root}/results/year_") and "_f9" in p.split("/results/")[1].split("/")[0])
    if not ok:
        raise RuntimeError(f"F9 write outside the F9 folders: {path}")
    return Path(path)


class Stage:
    def __init__(self, markers: Path, name: str):
        self.dir = Path(markers)
        self.name = name

    @property
    def started(self) -> Path:
        return self.dir / f"{self.name}.started"

    @property
    def done_file(self) -> Path:
        return self.dir / f"{self.name}.done"

    def is_done(self) -> bool:
        return self.done_file.exists()

    def interrupted(self) -> bool:
        return self.started.exists() and not self.done_file.exists()

    def start(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self.started.write_text(json.dumps({"started": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
        self._t0 = time.perf_counter()

    def finish(self, outputs: list, info: dict | None = None) -> dict:
        rec = {"stage": self.name, "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
               "elapsed_s": round(time.perf_counter() - getattr(self, "_t0", time.perf_counter()), 1),
               "outputs": {}, "info": info or {}}
        for p in outputs:
            p = Path(p)
            files = sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else [p]
            for f in files:
                try:
                    key = str(f.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
                except ValueError:
                    key = str(f)
                rec["outputs"][key] = {"bytes": f.stat().st_size, "sha256": _sha(f)}
        self.done_file.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        return rec


def clean(paths: list) -> None:
    """Remove an interrupted stage's own outputs (files or folders)."""
    for p in paths:
        p = Path(p)
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()


@contextmanager
def ReadLog(sink: list):
    """Record the paths opened by pandas.read_parquet / read_csv, pyarrow.parquet.read_table / ParquetFile and
    numpy.load while the block runs."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    orig = {"pd.read_parquet": pd.read_parquet, "pd.read_csv": pd.read_csv, "pq.read_table": pq.read_table,
            "np.load": np.load, "pq.ParquetFile": pq.ParquetFile}

    def wrap(name, fn):
        def f(path, *a, **k):
            if isinstance(path, (str, Path)):
                sink.append(str(path))
            return fn(path, *a, **k)
        return f

    pd.read_parquet = wrap("pd.read_parquet", orig["pd.read_parquet"])
    pd.read_csv = wrap("pd.read_csv", orig["pd.read_csv"])
    pq.read_table = wrap("pq.read_table", orig["pq.read_table"])
    np.load = wrap("np.load", orig["np.load"])
    try:
        yield sink
    finally:
        pd.read_parquet, pd.read_csv, pq.read_table, np.load = (orig["pd.read_parquet"], orig["pd.read_csv"],
                                                                 orig["pq.read_table"], orig["np.load"])


def check_reads(paths: list) -> dict:
    bad = sorted({p for p in paths if any(x in _norm(p) for x in FORBIDDEN_READ_PARTS)
                  and not any(a in _norm(p) for a in ALLOWED_READS)})
    return {"reads": len(paths), "distinct": len(set(paths)), "forbidden": bad, "passed": not bad}
