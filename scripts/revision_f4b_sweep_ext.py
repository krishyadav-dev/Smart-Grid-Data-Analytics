"""F4b G11 sweep extension (after results, descriptive, NOT pre-registered; D labels only).

The pre-registered grid (design.md section 3) reached no breaking point, so G11 is continued beyond it with the same
locked code (``revision_f4b_sgcc.cmd_sweep``), only the grid and the output file changed:
q in {10, 20, 50} kWh, window in {60, 30} columns, group size in {10, 5}, L in {360, 480}.
Writes results/revision/f4b/sweep_ext.json.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    spec = importlib.util.spec_from_file_location("revision_f4b_sgcc", ROOT / "scripts" / "revision_f4b_sgcc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import json
    locked = json.loads(json.dumps(mod.settings()))   # the pre-registered settings, checked against design.json
    mod.settings = lambda: locked
    mod.SWEEP = mod.OUT / "sweep_ext.json"
    mod.SWEEP_Q = (10.0, 20.0, 50.0)
    mod.SWEEP_WINDOWS = (60, 30)
    mod.SWEEP_GROUPS = (10, 5)
    mod.SWEEP_L = (360, 480)
    return mod.cmd_sweep()


if __name__ == "__main__":
    sys.exit(main())
