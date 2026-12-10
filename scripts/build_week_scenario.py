"""Phase 6 week scenario (Layer 1 side): what happens in the end-to-end week, written as inputs for the field processes.

Not an engine and never read by the dashboard stub or the live runner.  For one Monday-Sunday week of dataset v2 it
writes, under ``results/final/phase6/week/``:

- ``events_<start>.npz``: the week's fault bursts (CP4 event records of dataset v2, faults and quiet windows) for the
  Layer 1 meter server;
- ``outages_<start>.json``: LV-overlay outages for the consumer-meter field process (``run_ami_field.py
  --outages-file``), three per day: a whole circuit, one phase of a circuit and a pillar incomer.  The week's HV faults
  also interrupt every consumer (``--outage-duration``), as in Phase 2;
- ``scenario_<start>.json``: the **truth** of the week (faults, quiet windows, device / phases / dark meters of every
  LV outage), for scoring the run afterwards.  The stub and the engines never read this directory.

The week is the ISO week of 2024 with the most dataset-v2 HV fault events (ties: earliest): 2024-03-11 (11 faults).
Streams: ``phase6.week`` ([our choice], new, independent of every earlier stream).  Outage devices are drawn from
circuits with at least 8 households (one-phase outages: a phase with at least 3), each device at most once in the week.
Times are drawn on a 5-minute grid, at least 15 minutes from any fault or quiet-window record and at least 90 minutes
from another LV outage of the same day, so that every outage is its own incident; durations are drawn from
600-3000 s on a 60 s grid ([our choice]; all are sweep values, as in Phase 2 and Phase 5).

PowerShell::

    venv\\Scripts\\python scripts\\build_week_scenario.py            # the most-faults week
    venv\\Scripts\\python scripts\\build_week_scenario.py --start 2024-03-11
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

OUT = ROOT / "results" / "final" / "phase6" / "week"
RECORDS = ROOT / "results" / "faults_2024_v2" / "event_records.npz"
FAULTS = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
TRUTH = ROOT / "results" / "final" / "phase3" / "lv_topology_truth.parquet"
STREAM = "phase6.week"
PER_DAY = (("circuit", "abc"), ("circuit", "one"), ("incomer", "abc"))      # [our choice]
MIN_FROM_FAULT_S = 900
MIN_BETWEEN_LV_S = 5400
DUR_GRID = np.arange(600, 3001, 60)


def most_faults_week() -> pd.Timestamp:
    """The Monday of the ISO week of 2024 with the most v2 HV fault events (ties: earliest)."""
    f = pd.read_parquet(FAULTS)
    t = pd.to_datetime(f[f.kind == "fault"].fault_time)
    wk = t.dt.normalize() - pd.to_timedelta(t.dt.weekday, unit="D")
    cnt = wk.value_counts()
    return min(cnt.index[cnt == cnt.max()])


def _times(f: pd.DataFrame, kinds: tuple) -> list[pd.Timestamp]:
    return [pd.Timestamp(x) for x in f[f.kind.isin(kinds)].fault_time]


def build(start: str | None = None) -> dict:
    from src.data_source import config
    from src.data_source import meter_server as ms

    w0 = pd.Timestamp(start) if start else most_faults_week()
    w1 = w0 + pd.Timedelta(days=7)
    OUT.mkdir(parents=True, exist_ok=True)
    z = np.load(RECORDS, allow_pickle=False)
    idx = json.loads(str(z["index"]))
    recs = [{**e, "v": z[f"v{k}"], "i": z[f"i{k}"]} for k, e in enumerate(idx)
            if w0 <= pd.Timestamp(e["trigger"]) < w1]
    tag = str(w0.date())
    ms.save_event_file(OUT / f"events_{tag}.npz", recs)

    f = pd.read_parquet(FAULTS)
    f = f.assign(fault_time=pd.to_datetime(f.fault_time))
    f = f[(f.fault_time >= w0) & (f.fault_time < w1)]
    faults = sorted(_times(f, ("fault",)))
    quiet = sorted(_times(f, ("quiet",)))
    marks = faults + quiet

    t = pd.read_parquet(TRUTH)
    rng = config.rng(STREAM)
    per_c = t.groupby("circuit").size()
    big = sorted(per_c[per_c >= 8].index)
    incs = sorted(t.incomer.unique())
    outages, truth, used = [], [], set()
    for d in range(7):
        day = w0 + pd.Timedelta(days=d)
        placed: list[pd.Timestamp] = []
        for kind, ph in PER_DAY:
            for _ in range(500):                                # rejection draw on the time constraints
                minute = int(rng.integers(60 // 5, 1380 // 5)) * 5
                t0 = day + pd.Timedelta(minutes=minute)
                if all(abs((t0 - m).total_seconds()) >= MIN_FROM_FAULT_S for m in marks) and \
                        all(abs((t0 - p).total_seconds()) >= MIN_BETWEEN_LV_S for p in placed):
                    break
            else:
                raise RuntimeError(f"no admissible time on {day.date()} for {kind}")
            dur = int(DUR_GRID[int(rng.integers(len(DUR_GRID)))])
            if kind == "circuit":
                if ph == "one":
                    cand = [(c, p) for c in big if c not in used for p in "abc"
                            if t[(t.circuit == c) & (t.phase == p)].shape[0] >= 3]
                    dev, phases = cand[int(rng.integers(len(cand)))]
                else:
                    cand = [c for c in big if c not in used]
                    dev, phases = cand[int(rng.integers(len(cand)))], "abc"
                sel = (t.circuit == dev) & t.phase.isin(list(phases))
            else:
                cand = [i for i in incs if i not in used]
                dev, phases = cand[int(rng.integers(len(cand)))], "abc"
                sel = t.incomer == dev
            used.add(dev)
            placed.append(t0)
            rows = [int(r) for r in t.row[sel]]
            outages.append({"t_start": str(t0), "duration_s": dur, "label": f"week_{kind}_{dev}", "meters": rows})
            truth.append({"kind": kind, "device": dev, "phases": phases, "t_start": str(t0), "duration_s": dur,
                          "n_dark": len(rows), "dt": str(t.dt[sel].iloc[0]),
                          "partial": bool(kind == "circuit" and phases != "abc")})
    outages.sort(key=lambda o: o["t_start"])
    truth.sort(key=lambda o: o["t_start"])
    (OUT / f"outages_{tag}.json").write_text(json.dumps(outages), encoding="utf-8")
    scen = {"week_start": tag, "week_end": str((w1 - pd.Timedelta(days=1)).date()),
            "faults": [str(x) for x in faults], "quiet_windows": [str(x) for x in quiet],
            "n_burst_records": len(recs), "lv_outages": truth, "stream": STREAM,
            "rule": "the ISO week of 2024 with the most dataset-v2 HV fault events (ties: earliest)",
            "note": "TRUTH of the week: the dashboard stub and the engines never read this directory"}
    (OUT / f"scenario_{tag}.json").write_text(json.dumps(scen, indent=1), encoding="utf-8")
    return scen


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default=None, help="Monday of the week (default: the most-faults week)")
    args = ap.parse_args(argv)
    s = build(args.start)
    print(json.dumps({k: (v if not isinstance(v, list) else f"{len(v)} items") for k, v in s.items()}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
