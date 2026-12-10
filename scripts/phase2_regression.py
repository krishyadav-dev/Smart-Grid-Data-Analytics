"""Phase 2 regression: the existing 14-meter path must be unchanged by the consumer-meter (AMI) work.

Hashes (SHA-256) of

1. the files that define the existing contract (``schemas/telemetry_v2.json``, the register map, the
   meter list, the gateway config, the golden message);
2. the validated documents of the 14 physical meters for one simulated day of dataset v2 that
   contains a fault burst, through the batch path (:func:`src.offline_pipeline.run_stream`: Layer 1
   meter state -> gateway poller -> listener).  Wall-clock fields (``run_id``, ``t_poll_utc``,
   ``t_pub_utc``, ``ingest``) are removed first; everything else must be byte-identical.

``--write`` stores the record (run once, BEFORE the Phase 2 code changes, 2026-12-01); without it the
script recomputes and compares with the stored record and exits 1 on any difference.

PowerShell::

    venv\\Scripts\\python scripts\\phase2_regression.py --write     # baseline, before the change
    venv\\Scripts\\python scripts\\phase2_regression.py             # compare, after
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

BASELINE = ROOT / "results" / "final" / "phase2_regression_baseline.json"
FILES = ("schemas/telemetry_v2.json", "config/register_map.yaml", "config/meters.yaml",
         "config/gateway.yaml", "tests/ingestion/golden/valid_three_phase.json")
CACHE = ROOT / "results" / "year_2024_v2" / "meter_frame_metered.parquet"
EVENTS = ROOT / "results" / "faults_2024_v2" / "event_records.npz"
WALL = ("run_id", "t_poll_utc", "t_pub_utc", "ingest")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def strip(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k not in WALL}


def docs_hash() -> dict:
    from src.analytics import meters as M
    from src.data_source import meter_server as ms
    from src.offline_pipeline import run_stream

    events = ms.load_event_file(EVENTS)
    day = sorted(events)[0].normalize()
    t0, t1 = day, day + pd.Timedelta(hours=23, minutes=45)
    frame = pd.read_parquet(CACHE, filters=[("timestamp", ">=", t0), ("timestamp", "<=", t1)])
    phys = M.physical_meters()
    ev = {t: v for t, v in events.items() if t0 <= t <= t1}
    tel, bur = run_stream(frame, ev, phys)
    h = hashlib.sha256()
    for d in tel + bur:
        h.update(json.dumps(strip(d), sort_keys=True, separators=(",", ":")).encode())
        h.update(b"\n")
    return {"day": str(day.date()), "meters": len(phys), "telemetry_docs": len(tel),
            "burst_docs": len(bur), "sha256": h.hexdigest()}


def compute() -> dict:
    return {"files": {f: sha((ROOT / f).read_bytes()) for f in FILES}, "validated_documents": docs_hash()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    rec = compute()
    if args.write:
        BASELINE.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        print("baseline written", BASELINE)
        print(json.dumps(rec, indent=2))
        return 0
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    ok = rec == base
    print("IDENTICAL to the stored baseline" if ok else "DIFFERENT from the stored baseline")
    if not ok:
        print(json.dumps({"now": rec, "baseline": base}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
