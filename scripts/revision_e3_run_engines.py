"""Paper revision E3: run the engine steps on injection 4 one after another (no labels are read), so that they
hold the revision heavy-job queue once: head-end archive, Jokar circular fold, C1, balance.  A step whose output
exists is skipped by the step itself (the archive resumes; the others refuse to run twice), so this driver skips a
step when its output file is present.

    python scripts/revision_heavy.py --label e3-engines -- python scripts/revision_e3_run_engines.py
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INJ4 = ROOT / "results" / "layer3_v2" / "ntl_inj4"
STEPS = [
    ("hes_archive", ["scripts/revision_e3_hes_archive.py"], INJ4 / "hes_archive" / "household_daily.parquet"),
    ("jokar", ["scripts/revision_e3_jokar.py"], INJ4 / "jokar_test_circular.npz"),
    ("c1", ["scripts/revision_e3_engines.py", "c1"], INJ4 / "c1_scores.npz"),
    ("balance", ["scripts/revision_e3_engines.py", "balance"],
     ROOT / "results" / "revision" / "e3" / "balance" / "balance_run.json"),
]


def main() -> int:
    for name, cmd, out in STEPS:
        if out.exists():
            print(f"[e3] {name}: output exists, skipped", flush=True)
            continue
        t0 = time.perf_counter()
        print(f"[e3] {name}: start {time.strftime('%H:%M:%S')}", flush=True)
        rc = subprocess.run([sys.executable, *cmd], cwd=ROOT).returncode
        print(f"[e3] {name}: rc={rc} after {time.perf_counter() - t0:.0f} s", flush=True)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
