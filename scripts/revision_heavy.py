"""Queue for CPU/GPU-heavy jobs of the paper revision: one heavy job at a time across all worktrees.

Every experiment worktree shares the same git common directory, so the lock file lives there and
every checkout queues on the same lock.  The lock is an OS file lock (msvcrt on Windows, fcntl
elsewhere): it is released automatically if the holding process dies, so a crashed job never
blocks the queue.

    python scripts/revision_heavy.py --label e3-jokar -- python scripts/revision_e3.py run
    python scripts/revision_heavy.py --status

Heavy means: the Jokar SVM fit, LSTM training, the full pytest suite, the fault re-simulation of a
perturbed feeder, the HES archive build.  Light scoring and unit tests do not need the queue.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _common_dir() -> Path:
    out = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout.strip()
    p = Path(out)
    return p if p.is_absolute() else (ROOT / p).resolve()


LOCK = _common_dir() / "revision_heavy.lock"
LOG = _common_dir() / "revision_heavy.log"
CURRENT = _common_dir() / "revision_heavy.current"


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _log(msg: str) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{_now()} {msg}\n")


def _try_lock(fh) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fh) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def run(label: str, cmd: list[str], poll_s: float) -> int:
    LOCK.touch(exist_ok=True)
    fh = LOCK.open("r+b")
    waited = 0.0
    while not _try_lock(fh):
        if waited == 0:
            holder = CURRENT.read_text(encoding="utf-8") if CURRENT.exists() else "unknown"
            print(f"[heavy] {label}: queued behind: {holder}", flush=True)
            _log(f"QUEUED {label} ({ROOT.name})")
        time.sleep(poll_s)
        waited += poll_s
    CURRENT.write_text(f"{label} ({ROOT.name}) since {_now()}", encoding="utf-8")
    _log(f"START {label} ({ROOT.name}) after {waited:.0f} s wait: {' '.join(cmd)}")
    print(f"[heavy] {label}: running (waited {waited:.0f} s)", flush=True)
    t0 = time.time()
    rc = 1
    try:
        rc = subprocess.call(cmd, cwd=ROOT)
    finally:
        _log(f"END {label} ({ROOT.name}) rc={rc} {time.time() - t0:.0f} s")
        try:
            CURRENT.unlink()
        except OSError:
            pass
        _unlock(fh)
        fh.close()
    print(f"[heavy] {label}: exit {rc} after {time.time() - t0:.0f} s", flush=True)
    return rc


def status() -> int:
    print("current:", CURRENT.read_text(encoding="utf-8") if CURRENT.exists() else "none")
    if LOG.exists():
        print("".join(LOG.read_text(encoding="utf-8").splitlines(keepends=True)[-15:]))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--status" in argv:
        return status()
    if "--" not in argv:
        print("usage: revision_heavy.py --label NAME [--poll S] -- CMD ...", file=sys.stderr)
        return 2
    i = argv.index("--")
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--poll", type=float, default=15.0)
    a = ap.parse_args(argv[:i])
    return run(a.label, argv[i + 1:], a.poll)


if __name__ == "__main__":
    sys.exit(main())
