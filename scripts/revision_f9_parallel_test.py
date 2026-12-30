"""Paper revision F9: can the load years run in parallel?  Measure before deciding (user instruction).

Runs k = 1, 2, 3, 4 identical copies at once of the frozen dataset-v2 Layer 1 run on a short window
(``scripts/run_year_v2.py --start 2024-06-24 --end "2024-06-25 23:45" --no-ami``: population build + 192 power-flow
steps + acceptance checks), each into its own scratch folder under ``results/year_scratch_f9/parallel/`` (git-ignored),
with BLAS / OpenMP threads pinned to 1 per process.  Per copy: wall time, CPU time of the process (all threads,
``time.process_time``) and so CPU use = CPU / wall, the power-flow time from the copy's ``run_info.json`` and its
peak working set.  Writes ``results/revision/f9/parallel_test.json``.

Run through the heavy queue (nothing else may overlap the measurement)::

    python scripts/revision_heavy.py --label f9-parallel-test -- python scripts/revision_f9_parallel_test.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / "results" / "year_scratch_f9" / "parallel"
OUT = ROOT / "results" / "revision" / "f9" / "parallel_test.json"
WINDOW = ("2024-06-24", "2024-06-25 23:45")
KS = (1, 2, 3, 4)
THREAD_ENV = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
              "NUMEXPR_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1"}

WRAPPER = r"""
import json, runpy, sys, time
out, args = sys.argv[1], sys.argv[2:]
t0, c0 = time.perf_counter(), time.process_time()
sys.argv = args
rc = 0
try:
    runpy.run_path(args[0], run_name="__main__")
except SystemExit as e:
    rc = int(e.code or 0)
json.dump({"rc": rc, "wall_s": time.perf_counter() - t0, "cpu_s": time.process_time() - c0}, open(out, "w"))
"""


def run_k(k: int) -> dict:
    procs = []
    t0 = time.perf_counter()
    for i in range(k):
        d = SCRATCH / f"k{k}_{i}"
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        cmd = [sys.executable, "-c", WRAPPER, str(d / "timing.json"), str(ROOT / "scripts" / "run_year_v2.py"),
               "--start", WINDOW[0], "--end", WINDOW[1], "--no-ami", "--out", str(d)]
        log = open(d / "log.txt", "w", encoding="utf-8")
        procs.append((subprocess.Popen(cmd, cwd=ROOT, env={**os.environ, **THREAD_ENV}, stdout=log,
                                       stderr=subprocess.STDOUT), d, log))
    rows = []
    for p, d, log in procs:
        p.wait()
        log.close()
        t = json.loads((d / "timing.json").read_text())
        ri = json.loads((d / "run_info.json").read_text()) if (d / "run_info.json").exists() else {}
        rows.append({"copy": d.name, "rc": t["rc"], "wall_s": round(t["wall_s"], 1), "cpu_s": round(t["cpu_s"], 1),
                     "cpu_use": round(t["cpu_s"] / t["wall_s"], 2),
                     "power_flow_s": ri.get("time_power_flow_s"), "steps": ri.get("steps"),
                     "peak_memory_mb": ri.get("peak_memory_mb")})
    wall = time.perf_counter() - t0
    return {"k": k, "wall_s_all": round(wall, 1), "copies": rows}


def main() -> int:
    res = {"what": "k identical copies of the frozen v2 Layer 1 run on a 2-day window, started together",
           "window": list(WINDOW), "thread_env": THREAD_ENV, "machine": {"logical_cpus": os.cpu_count()},
           "runs": []}
    for k in KS:
        r = run_k(k)
        res["runs"].append(r)
        print(json.dumps(r), flush=True)
    base = res["runs"][0]
    w1 = base["wall_s_all"]
    pf1 = base["copies"][0]["power_flow_s"]
    for r in res["runs"]:
        k = r["k"]
        r["throughput_speedup"] = round(k * w1 / r["wall_s_all"], 2)          # k jobs in wall_s_all vs k x one job
        pfs = [c["power_flow_s"] for c in r["copies"] if c["power_flow_s"]]
        r["power_flow_speedup"] = round(k * pf1 / max(pfs), 2) if pfs and pf1 else None
    sp = {r["k"]: r["throughput_speedup"] for r in res["runs"]}
    res["marginal_gain_per_added_worker"] = {str(k): round(sp[k] - sp[k - 1], 2) for k in KS[1:]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps({"speedup": sp, "marginal": res["marginal_gain_per_added_worker"]}))
    return 0 if all(c["rc"] == 0 for r in res["runs"] for c in r["copies"]) else 1


if __name__ == "__main__":
    sys.exit(main())
