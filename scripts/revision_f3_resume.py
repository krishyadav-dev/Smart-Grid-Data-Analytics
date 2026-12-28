"""Paper revision F3: identity check after the interrupted injection 5 engine run, then resume it.

The first ``revision_f3_engines.py all`` run (heavy queue label ``f3-inj5``, started 2026-12-28 15:43:44) drew
injection 5 and built the head-end archive for 2024-01 .. 2024-10; the process was killed at about 16:20 during
2024-11 (queue log: "killed: builder agents lost API connection").  Before the run is resumed this script checks,
without reading any label:

1. every file of ``results/year_2024_v2_inj5`` has the SHA-256 recorded at the draw in
   ``results/layer3_v2/ntl_inj5/sealed.json`` and no file was added or removed (the draw on disk is the sealed one;
   the resumed run does not redraw: the driver skips ``inject`` because the record exists and ``cmd_inject`` refuses
   when the output folder or the record exists);
2. every completed archive month (``hes_archive/ami/ami_2024-MM.parquet``) has the ``sha256_ami`` of
   ``hes_archive/archive.json`` and the AMI export hash of ``sealed.json`` (the head-end path returns the export
   byte for byte), and no file of an unfinished month exists;
3. one completed month (2024-01 by default) is re-derived from scratch through the same code path
   (``revision_e3_hes_archive.build`` with the same cache, roster and run-name prefix) into a scratch folder outside
   the repository, and its ``sha256_ami`` equals the recorded one.

The result is written to ``results/revision/f3/resume_check.json``.  Only if every check passes is
``revision_f3_engines.py all`` started (it skips the draw and the finished months).  Heavy (one archive month,
about 3 min, plus the rest of the chain): run through the queue::

    python scripts/revision_heavy.py --label f3-inj5-resume -- python scripts/revision_f3_resume.py --scratch DIR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

YEAR = ROOT / "results" / "year_2024_v2_inj5"
INJ5 = ROOT / "results" / "layer3_v2" / "ntl_inj5"
SEALED_REC = INJ5 / "sealed.json"
ARCHIVE = INJ5 / "hes_archive"
OUT = ROOT / "results" / "revision" / "f3" / "resume_check.json"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_draw(sealed: dict) -> dict:
    on_disk = {p.relative_to(YEAR).as_posix(): sha256(p) for p in sorted(YEAR.rglob("*")) if p.is_file()}
    rec = sealed["sha256"]
    differ = sorted(k for k in rec if k in on_disk and on_disk[k] != rec[k])
    missing = sorted(set(rec) - set(on_disk))
    extra = sorted(set(on_disk) - set(rec))
    return {"files_recorded": len(rec), "files_on_disk": len(on_disk), "differ": differ, "missing": missing,
            "extra": extra, "passed": not (differ or missing or extra)}


def check_archive(sealed: dict) -> dict:
    arch = json.loads((ARCHIVE / "archive.json").read_text(encoding="utf-8"))
    months = {}
    ok = True
    for key, m in sorted(arch["months"].items()):
        f_ami = ARCHIVE / "ami" / f"ami_{key}.parquet"
        f_day = ARCHIVE / "daily_parts" / f"daily_{key}.parquet"
        h = sha256(f_ami) if f_ami.exists() else None
        rec_export = sealed["sha256"].get(f"ami/ami_{key}.parquet")
        good = bool(m.get("complete")) and f_day.exists() and h == m["sha256_ami"] == rec_export
        months[key] = {"sha256_ami_file": h, "sha256_ami_archive_json": m["sha256_ami"],
                       "sha256_export_sealed_json": rec_export, "daily_part": f_day.exists(), "passed": good}
        ok &= good
    done = set(arch["months"])
    stray = sorted(p.name for d in ("ami", "daily_parts") for p in (ARCHIVE / d).glob("*.parquet")
                   if p.stem.split("_", 1)[1] not in done)
    return {"months": months, "months_done": sorted(done), "files_of_unfinished_months": stray,
            "passed": ok and not stray}


def rederive(month: str, scratch: Path, recorded: str) -> dict:
    import pandas as pd

    import revision_e3_hes_archive as H
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    # the same settings as revision_f3_engines.cmd_archive; only the output folder differs
    H.CACHE, H.OUT, H.RECORD = YEAR, scratch, scratch / "archive.json"
    H.PROGRESS, H.RUN_PREFIX = scratch / "progress.json", "revision-f3-inj5"
    t0 = time.perf_counter()
    rec = H.build([pd.Period(month, freq="M")])
    h = rec["months"][month]["sha256_ami"]
    return {"month": month, "sha256_ami_rederived": h, "sha256_ami_recorded": recorded,
            "elapsed_s": round(time.perf_counter() - t0, 1), "passed": h == recorded}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scratch", required=True, help="scratch folder outside the repository for the re-derived month")
    ap.add_argument("--month", default="2024-01")
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args(argv)
    scratch = Path(args.scratch).resolve()
    if ROOT in scratch.parents:
        raise SystemExit("STOP: the scratch folder must be outside the repository")
    sealed = json.loads(SEALED_REC.read_text(encoding="utf-8"))
    res = {"label": "F3 injection 5: identity check before resuming the interrupted engine run (no label read)",
           "checked": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "interruption": "heavy job f3-inj5 (scripts/revision_f3_engines.py all) started 2026-12-28T15:43:44, "
                           "killed at about 16:20 during archive month 2024-11 (queue log line of 16:22:16)",
           "sealed_preregistration_commit": sealed["preregistration_commit"], "streams": sealed["streams"]}
    res["draw_files"] = check_draw(sealed)
    print("draw files:", res["draw_files"]["passed"], flush=True)
    res["archive_months"] = check_archive(sealed)
    print("archive months:", res["archive_months"]["passed"], flush=True)
    arch = json.loads((ARCHIVE / "archive.json").read_text(encoding="utf-8"))
    res["rederived_month"] = rederive(args.month, scratch, arch["months"][args.month]["sha256_ami"])
    print("re-derived", args.month, res["rederived_month"], flush=True)
    res["passed"] = all(res[k]["passed"] for k in ("draw_files", "archive_months", "rederived_month"))
    OUT.write_text(json.dumps(res, indent=2), encoding="utf-8")
    shutil.rmtree(scratch, ignore_errors=True)
    if not res["passed"]:
        print("STOP: identity check failed; the run is not resumed", file=sys.stderr)
        return 1
    if args.check_only:
        return 0
    print("[f3] identity check passed; resuming revision_f3_engines.py all", flush=True)
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "revision_f3_engines.py"), "all"],
                          cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
