"""Write ``config/consumer_roster_v2.csv``: the head-end's consumer index (meter id, household, DT, bus).

Source: ``results/layer3_v2/ntl/consumer_index.parquet`` (household, dt, bus only: the utility's
consumer-to-DT indexing, no LV phase, no label).  Deterministic; a test compares the file with the index.

PowerShell::

    venv\\Scripts\\python scripts\\build_ami_roster.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from src.ingestion.ami_map import DEFAULT_ROSTER, AmiMap  # noqa: E402

INDEX = ROOT / "results" / "layer3_v2" / "ntl" / "consumer_index.parquet"


def main() -> None:
    amap = AmiMap.load()
    idx = pd.read_parquet(INDEX, columns=["household", "dt", "bus"])
    with DEFAULT_ROSTER.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["meter_id", "household", "dt", "bus"])
        for r in idx.itertuples(index=False):
            w.writerow([amap.meter_id(r.household), r.household, r.dt, r.bus])
    print(f"wrote {DEFAULT_ROSTER} ({len(idx)} meters)")


if __name__ == "__main__":
    main()
