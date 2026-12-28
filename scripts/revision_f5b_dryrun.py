"""F5b dry run of the `run` and `g11` code paths BEFORE the pre-registration, on 2024 only (E2's weather year, run as a fake year 9999,
already scored in E2), with every output redirected to a scratch folder given on the command line.

The gate is set to 1 in the dry run only, so that the scoring path executes; the 2015 reproduction uses the
round-1 2015 file in place of the new download.  No new weather year is touched.

    python scripts/revision_f5b_dryrun.py <scratch_dir>
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    scratch = Path(sys.argv[1]).resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location("f5b_dry", ROOT / "scripts" / "revision_f5b_thermal_years.py")
    s = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s)
    ey = s.r1_era5_module()
    for name in ("PREREG", "OPENED", "SCORED", "COUNTS", "SWEEP", "SCORES", "RESULTS", "VALID_JSON", "DESIGN_JSON"):
        setattr(s, name, scratch / getattr(s, name).name)
    s.DAYCROSS = scratch / "daycross_{year}.npz"
    s.OUT = scratch
    s.EVENT_GATE = 1
    s.prereg_commit = lambda: "dry-run"
    s.new_year_parquet = lambda y: ey.year_parquet(y)          # round-1 2015 file for the R0 check
    s.new_years = lambda: (9999,)                               # fake year = the 2024 weather
    (scratch / "sealed.json").write_text("{}")
    s.VALID_JSON.write_text(json.dumps({"passed": True}))
    s.PREREG.write_text(json.dumps({"sealed_set": {"weather_years": [9999]},
                                    "thermal": {"limit_check": {"passes_at_f": True}}}))
    orig_ambient = s.year_ambient_f5b
    s.year_ambient_f5b = lambda r1, y, idx: orig_ambient(r1, 2024 if y == 9999 else y, idx)
    rc = s.cmd_run(None)
    if rc:
        return rc
    rc = s.cmd_g11(None)
    c = json.loads(s.COUNTS.read_text())
    print("DRY R0", c["R0_reproduction"], "fake-year (2024 weather) main 98", c["years"]["9999"]["main"]["98"]["test_origins"])
    return rc


if __name__ == "__main__":
    sys.exit(main())
