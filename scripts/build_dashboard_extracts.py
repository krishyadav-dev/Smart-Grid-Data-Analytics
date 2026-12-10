"""Write small JSON extracts of the dashboard's dataset v2 detail views.

The v2 detail files (``results/layer3_v2/ntl/dt_day.parquet``, ``jokar_test.npz``,
``results/layer3_v2/thermal/reference_main.npz``, ``results/year_2024_v2/*``) are
git-ignored, so a deployment that serves git-tracked files only has none of them.
This script runs the same view functions the API uses (``src/dashboard/detail.py``)
on the local files and writes their output, unchanged, to ``results/final/dashboard/``.
The API reads an extract only when the source file is missing.

Nothing is recomputed beyond what the view does locally: the extract is the API
response itself.  ``inputs.json`` records every file each view read, with its
SHA-256; the script refuses any input under ``ntl_inj3`` or a ``sealed`` folder
(injection 3 and its sealed labels are never read for the dashboard).

    python scripts/build_dashboard_extracts.py            # write all, print sizes
    python scripts/build_dashboard_extracts.py --dry-run  # sizes only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dashboard import detail  # noqa: E402
from src.dashboard.settings import DashboardSettings  # noqa: E402

# The files each view reads (src/dashboard/detail.py), relative to the repository root.
INPUTS = {
    "theft_dt_daily": ["results/layer3_v2/ntl/dt_day.parquet", "results/year_2024_v2/household_daily_labels.parquet",
                       "results/year_2024_v2/households.parquet"],
    "theft_inspection": ["results/layer3_v2/ntl/jokar_test.npz", "results/layer3_v2/ntl/summary.json",
                         "results/year_2024_v2/households.parquet"],
    "thermal_daily": ["results/layer3_v2/thermal/reference_main.npz", "config/meters.yaml",
                      "data/era5/era5_t2m_delhi_2024_ist_15min.parquet"],
    "vuf_daily": ["results/year_2024_v2/meter_frame_metered.parquet", "config/meters.yaml"],
}
FORBIDDEN = ("ntl_inj3", "sealed")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


VIEWS = {
    "theft_dt_daily": lambda s: detail.theft_dt_daily(s.results_dir, use_extract=False),
    "theft_inspection": lambda s: detail.theft_inspection(s.results_dir, use_extract=False),
    "thermal_daily": lambda s: detail.thermal_daily(s.results_dir, s.config_dir, s.data_dir, use_extract=False),
    "vuf_daily": lambda s: detail.vuf_daily(s.results_dir, s.config_dir, use_extract=False),
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="compute and print sizes, write nothing")
    ap.add_argument("--only", nargs="*", choices=sorted(VIEWS), help="build these views only")
    args = ap.parse_args(argv)
    s = DashboardSettings()
    out_dir = detail.extract_path(s.results_dir, "x").parent
    for name, files in INPUTS.items():
        bad = [f for f in files if any(part in Path(f).parts for part in FORBIDDEN)]
        if bad:
            raise SystemExit(f"{name}: refuses sealed / injection 3 input {bad}")
    failed = 0
    record = {"script": "scripts/build_dashboard_extracts.py",
              "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "head_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                            text=True).stdout.strip(),
              "rule": "each extract is the API response of src/dashboard/detail.py on the local files below; "
                      "no input under ntl_inj3 or a sealed folder",
              "extracts": {}}
    for name in args.only or VIEWS:
        d = VIEWS[name](s)
        if d.get("available") is False:
            print(f"{name:18s} SKIPPED: {d.get('how')}")
            failed += 1
            continue
        text = json.dumps(d, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        size = len(text.encode("utf-8"))
        target = out_dir / f"{name}.json"
        if not args.dry_run:
            out_dir.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            record["extracts"][f"{name}.json"] = {
                "bytes": size, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "inputs": {f: sha256(ROOT / f) for f in INPUTS[name] if (ROOT / f).exists()}}
        print(f"{name:18s} {size / 1024:8.1f} KiB  {'(dry run)' if args.dry_run else target.relative_to(ROOT)}")
    if not args.dry_run and record["extracts"]:
        rec_path = out_dir / "inputs.json"
        if args.only and rec_path.exists():          # keep the record of the views not rebuilt
            old = json.loads(rec_path.read_text(encoding="utf-8")).get("extracts", {})
            record["extracts"] = {**old, **record["extracts"]}
        rec_path.write_text(json.dumps(record, indent=1), encoding="utf-8")
        print(f"{'inputs.json':18s} {(out_dir / 'inputs.json').relative_to(ROOT)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
