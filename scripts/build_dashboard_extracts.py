"""Write small JSON extracts of the dashboard's dataset v2 detail views.

The v2 detail files (``results/layer3_v2/ntl/dt_day.parquet``, ``jokar_test.npz``,
``results/layer3_v2/thermal/reference_main.npz``, ``results/year_2024_v2/*``) are
git-ignored, so a deployment that serves git-tracked files only has none of them.
This script runs the same view functions the API uses (``src/dashboard/detail.py``)
on the local files and writes their output, unchanged, to ``results/final/dashboard/``.
The API reads an extract only when the source file is missing.

Nothing is recomputed beyond what the view does locally: the extract is the API
response itself.

    python scripts/build_dashboard_extracts.py            # write all, print sizes
    python scripts/build_dashboard_extracts.py --dry-run  # sizes only
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dashboard import detail  # noqa: E402
from src.dashboard.settings import DashboardSettings  # noqa: E402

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
    failed = 0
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
        print(f"{name:18s} {size / 1024:8.1f} KiB  {'(dry run)' if args.dry_run else target.relative_to(ROOT)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
