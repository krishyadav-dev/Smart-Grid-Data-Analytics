"""Phase 4a: the consumer data the theft engine reads, taken from the Phase 2 head-end path.

For every month of 2024 (dataset v2) the in-process Phase 2 path runs: Layer 1 consumer meters
(``consumer_meters.ConsumerFleet``, ``ami_field.FieldResponder``) -> wire frames (``ami_wire``) -> Layer 2
head-end (``hes.HesCore``: scheduled bulk reads of block-load profiles and daily energy) -> listener validation
(``ListenerService``) = :class:`offline_pipeline.OfflineAmi`.  The validated documents go into
:class:`offline_pipeline.AmiArchive` (the stand-in for the Layer 4 store), which writes them in the AMI export's
layout so the theft engine's readers are unchanged:

- ``results/layer3_v2/ntl/hes_archive/ami/ami_2024-MM.parquet`` (block-load profiles, Wh);
- ``results/layer3_v2/ntl/hes_archive/household_daily.parquet`` (``household, date, metered_kwh``);
- ``results/layer3_v2/ntl/hes_archive/archive.json`` (per-month completeness, document counts, SHA-256).

[our choice] The run has no outages and no voltage events, and the event-log reads are off: the theft engine
reads profiles and daily energies only (Phase 4a changes the data path, nothing else), and runs that contain
LV-overlay outages are never theft inputs (Phase 3 rule).  Profiles are read every 4 blocks (the Phase 2
default schedule).

Resumable: a month whose file and record exist is skipped (progress in ``results/final/phase4/progress.json``).

Phase 4b (``--injection inj3``): the same path for injection 3, the blind test's consumer data.  The fleet takes the
AMI export and ``household_daily.parquet`` (engine columns only) from ``results/year_2024_v2_inj3`` and the
placement and DT frame from dataset v2 (a re-draw changes only the reported energy); the archive goes to
``results/layer3_v2/ntl_inj3/hes_archive`` (never into the sealed draw's directory).

PowerShell::

    venv\\Scripts\\python scripts\\build_hes_archive.py
    venv\\Scripts\\python scripts\\build_hes_archive.py --injection inj3
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from src.data_source import consumer_meters as C  # noqa: E402
from src.ingestion.ami_map import AmiRoster  # noqa: E402
from src.offline_pipeline import AmiArchive, OfflineAmi  # noqa: E402

CACHE = ROOT / "results" / "year_2024_v2"
V2 = CACHE                                    # placement and DT frame (theft-independent)
OUT = ROOT / "results" / "layer3_v2" / "ntl" / "hes_archive"
RECORD = OUT / "archive.json"
PROGRESS = ROOT / "results" / "final" / "phase4" / "progress.json"
PROGRESS_KEY = ("phase_4a", "hes_archive")
RUN_PREFIX = "phase4a"
TARGETS = {
    "v2": (ROOT / "results" / "year_2024_v2", ROOT / "results" / "layer3_v2" / "ntl" / "hes_archive",
           ("phase_4a", "hes_archive"), "phase4a"),
    "inj3": (ROOT / "results" / "year_2024_v2_inj3", ROOT / "results" / "layer3_v2" / "ntl_inj3" / "hes_archive",
             ("phase_4b", "inj3_hes_archive"), "phase4b-inj3"),
}


def set_target(name: str) -> None:
    global CACHE, OUT, RECORD, PROGRESS_KEY, RUN_PREFIX
    CACHE, OUT, PROGRESS_KEY, RUN_PREFIX = TARGETS[name]
    RECORD = OUT / "archive.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _progress(step: str, state: dict) -> None:
    p = _load(PROGRESS)
    p.setdefault(PROGRESS_KEY[0], {})[PROGRESS_KEY[1]] = {"step": step, **state}
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps(p, indent=2), encoding="utf-8")


def build(months: list[pd.Period]) -> dict:
    (OUT / "ami").mkdir(parents=True, exist_ok=True)
    parts = OUT / "daily_parts"
    parts.mkdir(exist_ok=True)
    rec = _load(RECORD)
    rec.setdefault("months", {})
    rec.update({"source": "Phase 2 in-process path (offline_pipeline.OfflineAmi) on dataset v2"
                          + ("" if CACHE == V2 else ", injection 3 (theft re-draw)"),
                "events": "none (no outages, no voltage events, event-log reads off) [our choice]",
                "profile_read_blocks": 4, "roster": "config/consumer_roster_v2.csv",
                "cache": CACHE.relative_to(ROOT).as_posix(), "placement_and_dt_frame": V2.relative_to(ROOT).as_posix()})
    roster = AmiRoster.load()
    for per in months:
        key = str(per)
        f_ami, f_day = OUT / "ami" / f"ami_{key}.parquet", parts / f"daily_{key}.parquet"
        if key in rec["months"] and f_ami.exists() and f_day.exists() and rec["months"][key].get("complete"):
            continue
        t0 = time.perf_counter()
        start, end = per.start_time.normalize(), per.end_time.normalize()
        fleet = C.ConsumerFleet.from_cache(start, end, CACHE, placement_cache=V2, frame_cache=V2)
        arch = AmiArchive(roster, start, fleet.n_days)
        OfflineAmi(fleet, C.EventSet(log={}, pushes=[]), run_name=f"{RUN_PREFIX}-{key}", log_reads=False).run(arch)
        chk = arch.check_complete()
        if not chk["complete"]:
            rec["months"][key] = chk
            RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
            _progress("stopped", {"month": key, "reason": "archive incomplete", **chk})
            raise SystemExit(f"STOP: month {key} incomplete: {chk}")
        arch.write_profile_month(f_ami)
        arch.daily_long().to_parquet(f_day, index=False)
        rec["months"][key] = {**chk, "days": fleet.n_days, "sha256_ami": sha256(f_ami),
                              "elapsed_s": round(time.perf_counter() - t0, 1)}
        RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        _progress("running", {"months_done": sorted(rec["months"]), "last": key})
        print(key, rec["months"][key], flush=True)
    return rec


def finish(rec: dict) -> dict:
    parts = sorted((OUT / "daily_parts").glob("daily_*.parquet"))
    d = pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True)
    d = d.sort_values(["household", "date"], kind="stable").reset_index(drop=True)
    path = OUT / "household_daily.parquet"
    d.to_parquet(path, index=False)
    rec["household_daily"] = {"rows": int(len(d)), "households": int(d.household.nunique()),
                              "days": int(d.date.nunique()), "sha256": sha256(path)}
    RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    _progress("done", {"months_done": sorted(rec["months"]), "record": str(RECORD.relative_to(ROOT))})
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--months", default="2024-01:2024-12", help="first:last month (inclusive)")
    ap.add_argument("--injection", choices=sorted(TARGETS), default="v2",
                    help="v2: the development draw (Phase 4a); inj3: injection 3, the Phase 4b blind test")
    args = ap.parse_args(argv)
    set_target(args.injection)
    a, b = args.months.split(":")
    months = list(pd.period_range(a, b, freq="M"))
    rec = build(months)
    if len(rec["months"]) == 12 and all(v.get("complete") for v in rec["months"].values()):
        rec = finish(rec)
        print(json.dumps(rec["household_daily"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
