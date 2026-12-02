"""Phase 5: build the dashboard stub's feed files (label-free engine outputs) under ``results/final/phase5/feed/``.

Runs the frozen engines' ranking steps (no tuning, nothing re-fitted) on the v2 development draw's head-end archive
and writes small JSON files (``src/analytics/stub_feed.py``): the theft lists of the frozen Phase 4b method (C1) and of
the Stage 5 detector (tariff-shift folds h5 and h6), the DT-balance theft estimate, and the thermal engine's reference
and forecast hot-spot of the demo day.  ``meta.json`` lists every input with its SHA-256.

The data are the **v2 development draw (injection 2)**: demonstration data.  The sealed injection 3 is never read.

PowerShell::

    venv\\Scripts\\python scripts\\build_stub_feed.py --date 2024-10-25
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

from src.analytics import ntl_engine as N  # noqa: E402
from src.analytics import ntl_step as S  # noqa: E402
from src.analytics import stub_feed as F  # noqa: E402
from src.analytics import thermal as T  # noqa: E402

OUT = ROOT / "results" / "final" / "phase5" / "feed"
ROSTER = ROOT / "config" / "consumer_roster_v2.csv"
NTL = ROOT / "results" / "layer3_v2" / "ntl"
THERMAL = ROOT / "results" / "layer3_v2" / "thermal"
INPUTS = {
    "roster": ROSTER,
    "household_daily": NTL / "hes_archive" / "household_daily.parquet",
    "stage5_day_scores": NTL / "jokar_test.npz",
    "dt_ntl": NTL / "dt_ntl_lambda0.parquet",
    "feeder_day": NTL / "feeder_day.parquet",
    "thermal_reference": THERMAL / "reference_main.npz",
    "thermal_forecasts": THERMAL / "trajectories_test_main.npz",
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default="2024-10-25", help="day whose thermal reference and forecast are exported")
    args = ap.parse_args(argv)
    t0 = time.time()
    idx = N.read_roster_index(ROSTER)
    hh = N.read_household_daily(INPUTS["household_daily"]).reindex(idx.index)
    exclude = S.same_source_mask(idx.index)
    F.write_json(OUT / "theft_c1.json", F.c1_lists(hh, idx, exclude))
    F.write_json(OUT / "theft_stage5.json", F.stage5_lists(INPUTS["stage5_day_scores"], idx))
    F.write_json(OUT / "theft_balance.json", F.balance_monthly(INPUTS["dt_ntl"], INPUTS["feeder_day"]))
    F.write_json(OUT / "thermal_days.json", F.thermal_days([args.date], INPUTS["thermal_reference"],
                                                          INPUTS["thermal_forecasts"], T.dt_names()))
    F.write_json(OUT / "meta.json", {
        "built_utc": pd.Timestamp.now(tz="UTC").isoformat(), "demo_date": args.date,
        "data": "dataset v2 development draw (injection 2): demonstration data; the sealed injection 3 is not read",
        "inputs": {k: {"path": str(p.relative_to(ROOT)).replace("\\", "/"), "sha256": sha(p)} for k, p in INPUTS.items()},
        "elapsed_s": round(time.time() - t0, 1)})
    print(json.dumps({"written": sorted(p.name for p in OUT.glob("*.json")), "elapsed_s": round(time.time() - t0, 1)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
