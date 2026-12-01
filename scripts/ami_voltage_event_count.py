"""Count the consumer-meter voltage events on dataset v2 for the whole year (owner decision, Checkpoint 2 item 6).

Only the voltage-event count is computed: the fleet's DT-phase block voltages, the persistence rule and the
thresholds of ``config/ami_events.yaml``, through the same :func:`consumer_meters.voltage_runs` that
``build_events`` uses.  Reported at the nominal thresholds (the owner's request) and, for information, at the
6 % member of the grid (DERC 2017 Reg. 4(4)(i): LT supply voltage within +/- 6 %), and for the earlier 250 V base.

The events are an artefact of the model: every consumer reports exactly its DT's terminal voltage (no LV network,
no LV voltage drop), which sits at about 250 V, so against a 230 V declared voltage the over-voltage threshold
(253 V at 10 %) is crossed for much of the year.  Voltage events stay out of every claim.

PowerShell::

    venv\\Scripts\\python scripts\\ami_voltage_event_count.py
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.data_source import consumer_meters as C  # noqa: E402

OUT = ROOT / "results" / "final" / "phase2_voltage_event_count.json"


def main() -> None:
    fleet = C.ConsumerFleet.from_cache("2024-01-01", "2024-12-31")
    nominal, _, _ = C.nominal_params()
    v = fleet.v100.astype(float) / 100.0
    rec = {
        "dataset": "v2, 2024-01-01..2024-12-31", "meters": fleet.n_meters, "dt_phases": int(v.shape[0] * v.shape[1]),
        "blocks": fleet.n_blocks, "offline_meter_days": int(fleet.offline_day.sum()),
        "dt_phase_voltage_v": {"min": float(v.min()), "p5": float(np.percentile(v, 5)), "median": float(np.median(v)),
                               "p95": float(np.percentile(v, 95)), "max": float(v.max())},
        "nominal_event_parameters": {"voltage_base_v": nominal.nominal_voltage_ln_v,
                                     "over_voltage_pct": nominal.over_voltage_pct, "low_voltage_pct": nominal.low_voltage_pct,
                                     "voltage_persistence_s": nominal.voltage_persistence_s},
        "caveat": "artefact of the model: consumers see exactly the DT terminal voltage (no LV drop); voltage events stay out of every claim",
    }

    def block(p: C.EventParams) -> dict:
        hi = p.nominal_voltage_ln_v * (1 + p.over_voltage_pct / 100)
        lo = p.nominal_voltage_ln_v * (1 - p.low_voltage_pct / 100)
        c = C.count_voltage_events(fleet, p)
        c["over_threshold_v"], c["low_threshold_v"] = round(hi, 2), round(lo, 2)
        c["share_of_dt_phase_blocks_above_over_threshold"] = float((v > hi).mean())
        c["share_of_dt_phase_blocks_below_low_threshold"] = float((v < lo).mean())
        return c

    rec["at_nominal_thresholds_230V_10pct"] = block(nominal)
    rec["for_information_6pct_230V"] = block(replace(nominal, over_voltage_pct=6.0, low_voltage_pct=6.0))
    rec["previous_base_250V_10pct"] = block(replace(nominal, nominal_voltage_ln_v=250.0))
    OUT.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rec, indent=2))


if __name__ == "__main__":
    main()
