"""Phase 4b, owner decision D3: the construction-metadata file for the twin rule.

Dataset v2 copies 56 eMARC source homes into 5,824 households (scaled, date-shifted copies), so households that
share a source are near-identical twins: a simulation artefact, not information a utility would have.  The twin
rule forbids any feature, peer comparison or training sample of a household from using households of its own
source.  To let an engine obey it without seeing the construction itself, this Layer 1 script writes

- ``results/layer3_v2/ntl/source_groups_v2.parquet``: exactly two columns, ``household`` and ``source_group``
  (an integer 0..55, the rank of the source name in sorted order; the eMARC home names are not carried);
- ``results/layer3_v2/ntl/source_groups_v2.json``: counts and the file's SHA-256.

Engines may read the file only through :func:`src.analytics.ntl_step.same_source_mask`, which returns a boolean
exclusion mask and nothing else; ``tests/analytics/test_leakage.py`` enforces this.

PowerShell::

    venv\\Scripts\\python scripts\\build_source_groups_v2.py
"""

from __future__ import annotations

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

SELECTION = ROOT / "results" / "year_2024_v2" / "selection_v2.parquet"
OUT = ROOT / "results" / "layer3_v2" / "ntl" / "source_groups_v2.parquet"
RECORD = OUT.with_suffix(".json")
ROSTER = ROOT / "config" / "consumer_roster_v2.csv"


def build() -> dict:
    sel = pd.read_parquet(SELECTION, columns=["household", "source"])
    per = sel.groupby("household").source.nunique()
    if (per != 1).any():
        raise SystemExit(f"STOP: {int((per != 1).sum())} households map to more than one source")
    src = sel.drop_duplicates("household").set_index("household").source
    roster = N.read_roster_index(ROSTER)
    if sorted(src.index) != sorted(roster.index):
        raise SystemExit("STOP: the selection's households are not the head-end roster's")
    names = sorted(src.unique())
    code = {s: k for k, s in enumerate(names)}
    out = pd.DataFrame({"household": list(roster.index),
                        "source_group": src.reindex(roster.index).map(code).astype("int16").to_numpy()})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    sizes = out.source_group.value_counts()
    rec = {"written_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "decision": "D3 (owner, 2026-11-30): construction metadata, engines may read it only to exclude "
                       "same-source households (twin rule); the exclusion removes a simulation artefact (identical "
                       "twins from 56 source homes), not information a utility would have",
           "file": str(OUT.relative_to(ROOT)).replace("\\", "/"), "columns": list(out.columns),
           "households": int(len(out)), "source_groups": int(len(names)),
           "group_size": {"min": int(sizes.min()), "median": float(sizes.median()), "max": int(sizes.max())},
           "code_rule": "rank of the source name in sorted order (names not carried)",
           "household_order": "config/consumer_roster_v2.csv",
           "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest()}
    RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
