"""F4 sweep windows as calendar dates (label-free, descriptive): the first and last date of each "last W days" window
of the G11 sweep (``sweep.json`` rows of kind "window").  Reads the SGCC date columns only (no FLAG is used); writes
results/revision/f4/sweep_windows.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data_source import sgcc  # noqa: E402
from src.revision import f4_sgcc as F  # noqa: E402

OUT = ROOT / "results" / "revision" / "f4"


def main() -> int:
    sweep = json.loads((OUT / "sweep.json").read_text(encoding="utf-8"))
    dates = sgcc.load_matrix(F.SGCC_CSV).dates
    T = len(dates)
    rows = {}
    for r in sweep["rows"]:
        if r["kind"] != "window":
            continue
        w = r["window_days"]
        rows[str(w)] = {"first_date": str(dates[T - w].date()), "last_date": str(dates[-1].date()), "columns": w}
    full = (dates[-1] - dates[0]).days + 1
    out = {"label": "F4 sweep windows as dates (label-free, descriptive)", "record_columns": T,
           "record_first_date": str(dates[0].date()), "record_last_date": str(dates[-1].date()),
           "calendar_days_in_span": int(full), "windows": rows}
    (OUT / "sweep_windows.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
