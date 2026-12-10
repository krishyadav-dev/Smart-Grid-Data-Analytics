"""Phase 5 demo scenario (Layer 1 side): what happens on the demo day, written as inputs for the field processes.

Not an engine and never read by the dashboard stub.  For one day of dataset v2 it writes, under
``results/final/phase5/demo/``:

- ``events_<date>.npz``: the day's fault bursts (CP4 event records of dataset v2) for the Layer 1 meter server;
- ``outages_<date>.json``: four LV-overlay outages for the consumer-meter field process (``run_ami_field.py
  --outages-file``): a whole circuit, one phase of a circuit, a pillar incomer and a second circuit.  The day's HV
  faults also interrupt every consumer (``--outage-duration``), as in Phase 2;
- ``scenario_<date>.json``: the truth of the demo (device, phase, dark meters of every LV outage, the faults), for
  checking the run afterwards.  **Truth: the stub never reads this directory.**

Streams: ``phase5.demo`` ([our choice], new, independent of every earlier stream).  Outage devices are drawn from
circuits with at least 8 households (and, for the one-phase outage, a phase with at least 3).  Times are fixed
[our choice] and moved by 15 minutes when they would fall within 10 minutes of a fault.

PowerShell::

    venv\\Scripts\\python scripts\\build_demo_scenario.py --date 2024-10-25
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.data_source import config  # noqa: E402
from src.data_source import meter_server as ms  # noqa: E402

OUT = ROOT / "results" / "final" / "phase5" / "demo"
RECORDS = ROOT / "results" / "faults_2024_v2" / "event_records.npz"
FAULTS = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
TRUTH = ROOT / "results" / "final" / "phase3" / "lv_topology_truth.parquet"
DEFAULT_DATE = "2024-10-25"          # the day of 2024 with the most faults (4), in the thermal forecast test period
LV_SLOTS = (("circuit", "abc", "03:12", 2400), ("circuit", "a", "09:41", 1500),
            ("incomer", "abc", "13:07", 1800), ("circuit", "abc", "20:36", 1200))      # [our choice]


def fault_times(day: pd.Timestamp) -> list[pd.Timestamp]:
    f = pd.read_parquet(FAULTS)
    t = pd.to_datetime(f[(f.kind == "fault")].fault_time)
    return [x for x in t if day <= x < day + pd.Timedelta(days=1)]


def build(date: str) -> dict:
    day = pd.Timestamp(date)
    OUT.mkdir(parents=True, exist_ok=True)
    z = np.load(RECORDS, allow_pickle=False)
    idx = json.loads(str(z["index"]))
    recs = [{**e, "v": z[f"v{k}"], "i": z[f"i{k}"]} for k, e in enumerate(idx)
            if day <= pd.Timestamp(e["trigger"]) < day + pd.Timedelta(days=1)]
    ms.save_event_file(OUT / f"events_{date}.npz", recs)
    faults = fault_times(day)

    t = pd.read_parquet(TRUTH)
    rng = config.rng("phase5.demo")
    per_c = t.groupby("circuit").size()
    big = sorted(per_c[per_c >= 8].index)
    outages, truth, used = [], [], set()
    for kind, phases, hhmm, dur in LV_SLOTS:
        t0 = day + pd.Timedelta(hours=int(hhmm[:2]), minutes=int(hhmm[3:]))
        while any(abs((t0 - f).total_seconds()) < 600 for f in faults):
            t0 += pd.Timedelta(minutes=15)
        if kind == "circuit":
            pool = [c for c in big if c not in used and (len(phases) == 3 or
                                                         (t[(t.circuit == c) & (t.phase == phases)].shape[0] >= 3))]
            dev = pool[int(rng.integers(len(pool)))]
            sel = (t.circuit == dev) & t.phase.isin(list(phases))
        else:
            incs = sorted(t.incomer.unique())
            pool = [i for i in incs if i not in used]
            dev = pool[int(rng.integers(len(pool)))]
            sel = t.incomer == dev
        used.add(dev)
        rows = [int(r) for r in t.row[sel]]
        outages.append({"t_start": str(t0), "duration_s": dur, "label": f"demo_{kind}_{dev}", "meters": rows})
        truth.append({"kind": kind, "device": dev, "phases": phases, "t_start": str(t0), "duration_s": dur,
                      "n_dark": len(rows), "dt": str(t.dt[sel].iloc[0])})
    (OUT / f"outages_{date}.json").write_text(json.dumps(outages), encoding="utf-8")
    scen = {"date": date, "faults": [str(f) for f in faults], "n_burst_records": len(recs), "lv_outages": truth,
            "note": "TRUTH of the demo: the dashboard stub never reads this directory"}
    (OUT / f"scenario_{date}.json").write_text(json.dumps(scen, indent=1), encoding="utf-8")
    return scen


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=DEFAULT_DATE)
    args = ap.parse_args(argv)
    print(json.dumps(build(args.date), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
