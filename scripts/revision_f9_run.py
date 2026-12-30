"""Paper revision F9: run every stage of the three F9 load years in the pre-registered order and parallel groups.

Groups (decided from results/revision/f9/parallel_test.json; each group is ONE heavy-queue job, nothing else
overlaps it):

1. ``load``    - the three years' Layer 1 runs, 3 worker processes at once (single-threaded power flow; measured
                 throughput speed-up 2.64 at k = 3), BLAS / OpenMP pinned to 1 thread per worker;
2. ``light``   - per year, one worker runs faults -> thermal -> head-end archive -> balance (all single-threaded);
                 3 workers at once;
3. ``c1``      - C1 for each year in turn (joblib, up to 6 processes: alone);
4. ``jokar``   - Jokar for each year in turn (joblib, 7 processes: alone), order 2023, 2022, 2019;
5. ``score``   - each year scored once (only after cp1), then the thermal pool.

Every stage is resumable (markers in results/year_<Y>_f9/markers/; a done stage is skipped; an interrupted one is
cleaned and redone; Jokar and the head-end archive keep their finished chunks / months).  Stop rule (pre-registered):
by time only; whole stages only; never by results.

    python scripts/revision_f9_run.py all              # each group through the heavy queue, in order
    python scripts/revision_f9_run.py load             # one group (inside a heavy-queue job)
    python scripts/revision_f9_run.py status
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

YEARS = (2023, 2022, 2019)                # pre-registered order
PY = sys.executable
YEAR_SCRIPT = str(ROOT / "scripts" / "revision_f9_year.py")
THREAD_ENV = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
              "NUMEXPR_NUM_THREADS": "1"}
LOGS = ROOT / "results" / "revision" / "f9" / "logs"
STAGES = ("load", "faults", "thermal", "theft_hes", "theft_balance", "theft_c1", "theft_jokar")
LIGHT = (("faults", ["faults"]), ("thermal", ["thermal"]), ("theft_hes", ["theft", "--part", "hes"]),
         ("theft_balance", ["theft", "--part", "balance"]))


def _done(year: int, stage: str) -> bool:
    return (ROOT / "results" / f"year_{year}_f9" / "markers" / f"{stage}.done").exists()


def _parallel(cmds: dict) -> dict:
    """Start one process per key, wait for all; logs in results/revision/f9/logs/."""
    LOGS.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, **THREAD_ENV}
    procs = {}
    for k, cmd in cmds.items():
        log = open(LOGS / f"{k}.txt", "a", encoding="utf-8")
        log.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(cmd)}\n")
        log.flush()
        procs[k] = (subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT), log)
    rc = {}
    for k, (p, log) in procs.items():
        rc[k] = p.wait()
        log.close()
    return rc


def g_load(args) -> int:
    cmds = {f"load_{y}": [PY, YEAR_SCRIPT, "load", "--year", str(y)] for y in YEARS if not _done(y, "load")}
    rc = _parallel(cmds) if cmds else {}
    print(json.dumps(rc))
    return int(any(rc.values()))


def _light_chain(year: int) -> list[str]:
    """One worker's command: the light stages of one year in order (a python -c chain stopping at a failure)."""
    steps = [[PY, YEAR_SCRIPT, *c, "--year", str(year)] for name, c in LIGHT if not _done(year, name)]
    code = ("import subprocess, sys\n"
            f"for c in {steps!r}:\n"
            "    r = subprocess.run(c)\n"
            "    if r.returncode: sys.exit(r.returncode)\n")
    return [PY, "-c", code]


def g_light(args) -> int:
    cmds = {f"light_{y}": _light_chain(y) for y in YEARS if _done(y, "load")}
    rc = _parallel(cmds) if cmds else {}
    print(json.dumps(rc))
    return int(any(rc.values()))


def _sequential(stage: str, part: str) -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    rc = 0
    for y in YEARS:
        if _done(y, stage) or not _done(y, "theft_hes"):
            continue
        with open(LOGS / f"{stage}_{y}.txt", "a", encoding="utf-8") as log:
            r = subprocess.run([PY, YEAR_SCRIPT, "theft", "--part", part, "--year", str(y)], cwd=ROOT,
                               stdout=log, stderr=subprocess.STDOUT)
        rc = rc or r.returncode
    return rc


def g_c1(args) -> int:
    return _sequential("theft_c1", "c1")


def g_jokar(args) -> int:
    return _sequential("theft_jokar", "jokar")


def g_score(args) -> int:
    rc = 0
    for y in YEARS:
        if (ROOT / "results" / "revision" / "f9" / str(y) / "scored_once.json").exists():
            continue
        cmd = [PY, str(ROOT / "scripts" / "revision_f9_score.py"), "score", "--year", str(y)]
        if args.allow_missing:
            cmd.append("--allow-missing")
        rc = rc or subprocess.run(cmd, cwd=ROOT).returncode
    if not (ROOT / "results" / "revision" / "f9" / "thermal_pool_once.json").exists():
        rc = rc or subprocess.run([PY, str(ROOT / "scripts" / "revision_f9_score.py"), "pool"], cwd=ROOT).returncode
    return rc


def g_all(args) -> int:
    heavy = str(ROOT / "scripts" / "revision_heavy.py")
    for g in ("load", "light", "c1", "jokar"):
        r = subprocess.run([PY, heavy, "--label", f"f9-{g}", "--", PY, __file__, g], cwd=ROOT)
        print(f"[f9] group {g}: rc={r.returncode} {time.strftime('%H:%M:%S')}", flush=True)
        if r.returncode:
            return r.returncode
    return 0


def status(args) -> int:
    out = {y: {s: _done(y, s) for s in STAGES} for y in YEARS}
    out["scored"] = {y: (ROOT / "results" / "revision" / "f9" / str(y) / "scored_once.json").exists() for y in YEARS}
    print(json.dumps(out, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("load", g_load), ("light", g_light), ("c1", g_c1), ("jokar", g_jokar), ("all", g_all),
                     ("status", status)):
        sub.add_parser(name).set_defaults(fn=fn)
    s = sub.add_parser("score")
    s.add_argument("--allow-missing", action="store_true")
    s.set_defaults(fn=g_score)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
