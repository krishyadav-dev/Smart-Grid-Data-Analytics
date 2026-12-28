"""Paper revision E3, step 2: injection 4's consumer data through the Phase 2 head-end path.

A parameterised copy of ``scripts/build_hes_archive.py`` (which has fixed targets, labels any non-v2
cache "injection 3" and writes its progress into the frozen ``results/final/phase4/progress.json``).
The path is unchanged: Layer 1 consumer meters -> wire frames -> head-end -> listener validation ->
:class:`offline_pipeline.AmiArchive`, every month of 2024; no outages, no voltage events, event-log
reads off, profiles read every 4 blocks.  The fleet takes the AMI export and the engine-facing
``household_daily.parquet`` from ``results/year_2024_v2_inj4`` and the placement and DT frame from
dataset v2 (a re-draw changes only the reported energy).

Writes ``results/layer3_v2/ntl_inj4/hes_archive/`` (``ami/ami_2024-MM.parquet``,
``household_daily.parquet``, ``archive.json``); progress in ``results/revision/e3/progress.json``.
Resumable: a complete month is skipped.  Heavy (about 24 min): run through the revision queue::

    python scripts/revision_heavy.py --label e3-hes -- python scripts/revision_e3_hes_archive.py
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

CACHE = ROOT / "results" / "year_2024_v2_inj4"
V2 = ROOT / "results" / "year_2024_v2"                     # placement and DT frame (theft-independent)
OUT = ROOT / "results" / "layer3_v2" / "ntl_inj4" / "hes_archive"
RECORD = OUT / "archive.json"
PROGRESS = ROOT / "results" / "revision" / "e3" / "progress.json"
RUN_PREFIX = "revision-e3-inj4"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _progress(step: str, state: dict) -> None:
    p = _load(PROGRESS)
    p["hes_archive"] = {"step": step, **state}
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps(p, indent=2), encoding="utf-8")


def build(months: list) -> dict:
    from src.data_source import consumer_meters as C
    from src.ingestion.ami_map import AmiRoster
    from src.offline_pipeline import AmiArchive, OfflineAmi
    for p in (CACHE, V2):
        assert "_v2" in str(p), p                                  # guardrail G1
    (OUT / "ami").mkdir(parents=True, exist_ok=True)
    parts = OUT / "daily_parts"
    parts.mkdir(exist_ok=True)
    rec = _load(RECORD)
    rec.setdefault("months", {})
    rec.update({"source": "Phase 2 in-process path (offline_pipeline.OfflineAmi) on dataset v2, injection 4 "
                          "(revision E3, theft families N1-N4)",
                "events": "none (no outages, no voltage events, event-log reads off) [our choice, as Phase 4a]",
                "profile_read_blocks": 4, "roster": "config/consumer_roster_v2.csv",
                "cache": CACHE.relative_to(ROOT).as_posix(), "placement_and_dt_frame": V2.relative_to(ROOT).as_posix(),
                "code": "scripts/revision_e3_hes_archive.py (parameterised copy of scripts/build_hes_archive.py)"})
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
    # the archive must carry the same daily energies as the engine-facing file of the draw (Phase 4a equality)
    direct = pd.read_parquet(CACHE / "household_daily.parquet", columns=["household", "date", "metered_kwh"])
    m = d.merge(direct, on=["household", "date"], how="outer", suffixes=("_hes", "_direct"), indicator=True)
    a, b = m.metered_kwh_hes.to_numpy(float), m.metered_kwh_direct.to_numpy(float)
    same_nan = bool(((pd.isna(a)) == (pd.isna(b))).all())
    both = ~pd.isna(a) & ~pd.isna(b)
    rec["check_against_direct_household_daily"] = {
        "rows_only_one_side": int((m["_merge"] != "both").sum()), "same_offline_days": same_nan,
        "max_abs_diff_kwh": float(abs(a[both] - b[both]).max()) if both.any() else None}
    RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    _progress("done", {"months_done": sorted(rec["months"]), "record": RECORD.relative_to(ROOT).as_posix()})
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--months", default="2024-01:2024-12", help="first:last month (inclusive)")
    args = ap.parse_args(argv)
    a, b = args.months.split(":")
    rec = build(list(pd.period_range(a, b, freq="M")))
    if len(rec["months"]) == 12 and all(v.get("complete") for v in rec["months"].values()):
        rec = finish(rec)
        print(json.dumps({k: rec[k] for k in ("household_daily", "check_against_direct_household_daily")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
