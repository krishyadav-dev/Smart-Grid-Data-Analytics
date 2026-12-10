"""Dataset v2, Stage 5 step C (run sheet 2.4): the Layer 1 year on the frozen v2 data model
(config/dataset_v2.yaml) into results/year_2024_v2/, then every Layer 1 acceptance check as
in v1 (scripts/run_year.py --check-only: IS 17036 band, DT phase <= 1.5 pu, DT loss check;
shape validation and VUF reported) plus the feeder energy identity.  Exits non-zero on any
failure (a stop: report, do not adjust).

    python scripts/run_year_v2.py                    # full 2024
    python scripts/run_year_v2.py --start 2024-06-24 --end "2024-06-25 23:45" --out <scratch dir>
    python scripts/run_year_v2.py --check-only
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from src.data_source import simulation, simulation_v2  # noqa: E402

import run_year  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--end", default="2024-12-31 23:45")
    ap.add_argument("--out", default=str(simulation_v2.YEAR_DIR))
    ap.add_argument("--no-ami", action="store_true")
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    out = Path(args.out)
    if not args.check_only:
        pop = simulation_v2.build_population_v2(args.start, args.end)
        out.mkdir(parents=True, exist_ok=True)
        simulation_v2.selection_table(pop).to_parquet(out / simulation_v2.SELECTION_FILE, index=False)
        simulation.run_year(out, args.start, args.end, write_ami=not args.no_ami, pop=pop)
    rc = run_year.main(["--check-only", "--out", str(out)])
    acc_path = out / "acceptance.json"
    acc = json.loads(acc_path.read_text(encoding="utf-8"))
    ei = simulation.energy_identity(out)
    acc["energy_identity"] = ei
    acc["passed_with_energy_identity"] = bool(acc["passed"] and ei["passed"])
    acc_path.write_text(json.dumps(acc, indent=2), encoding="utf-8")
    print(json.dumps({"energy_identity": ei, "layer1_passed": acc["passed_with_energy_identity"]}, indent=2))
    if rc != 0 or not ei["passed"]:
        print("V2 YEAR ACCEPTANCE FAILED", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
