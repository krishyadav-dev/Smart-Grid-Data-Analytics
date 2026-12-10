"""Run the Layer 1 AMI field process (the consumer meters) for whole days of a simulation cache.

Meters, block-load profiles, daily energies, event log and push channel of the 5,824 consumer meters, served to
the head-end system (``python -m src.ingestion.hes``).  Every event setting is a sweep value
(``config/ami_events.yaml``); without ``--outage-duration`` no outage exists and only voltage events (none at the
nominal thresholds on dataset v2) are generated.

PowerShell::

    venv\\Scripts\\python scripts\\run_ami_field.py --start 2024-03-11 --end 2024-03-17 --speed 900 `
        --outage-duration 1800
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from src.data_source import consumer_meters as C  # noqa: E402
from src.data_source.ami_field import AmiFieldServer  # noqa: E402

FAULTS = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"


def build(args) -> tuple[C.ConsumerFleet, C.EventSet]:
    fleet = C.ConsumerFleet.from_cache(args.start, args.end, cache=args.cache)
    ev, link, _ = C.nominal_params()
    ev = replace(ev, **{k: v for k, v in {
        "power_fail_detection_s": args.pf_detect, "first_breath_delay_s": args.fb_delay,
        "voltage_persistence_s": args.v_persist, "over_voltage_pct": args.over_pct,
        "low_voltage_pct": args.low_pct}.items() if v is not None})
    link = replace(link, **{k: v for k, v in {"delay_s": args.link_delay, "loss_prob": args.loss,
                                               "attempts": args.attempts}.items() if v is not None})
    outages = []
    if args.outage_duration is not None:
        fe = pd.read_parquet(args.faults)
        outages = [o for o in C.outages_from_faults(fe, args.outage_duration)
                   if fleet.t0 <= o.t_start < fleet.t0 + pd.Timedelta(days=fleet.n_days)]
    if getattr(args, "outages_file", None):
        import json
        outages += [C.Outage(pd.Timestamp(o["t_start"]), float(o["duration_s"]), None, o.get("label", ""),
                             tuple(int(m) for m in o["meters"]))
                    for o in json.loads(Path(args.outages_file).read_text(encoding="utf-8"))]
    return fleet, C.build_events(fleet, outages, ev, link)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache", default=str(C.V2_CACHE))
    ap.add_argument("--start", required=True, help="first whole day")
    ap.add_argument("--end", required=True, help="last whole day")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5030)
    ap.add_argument("--speed", type=float, default=900.0)
    ap.add_argument("--start-delay", type=float, default=0.0)
    ap.add_argument("--faults", default=str(FAULTS))
    ap.add_argument("--outage-duration", type=float, default=None, help="s; one feeder-head outage per cleared fault")
    ap.add_argument("--outages-file", default=None,
                    help="JSON list of outages (Phase 5 demo): {t_start, duration_s, label, meters: [fleet rows]}; "
                         "added to the feeder-head outages")
    for name, typ in (("pf-detect", float), ("fb-delay", float), ("v-persist", float), ("over-pct", float),
                      ("low-pct", float), ("link-delay", float), ("loss", float), ("attempts", int)):
        ap.add_argument(f"--{name}", type=typ, default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    fleet, events = build(args)
    server = AmiFieldServer(fleet, events, args.speed, args.host, args.port, args.start_delay)
    try:
        if sys.platform == "win32":
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                runner.run(server.run())
        else:
            asyncio.run(server.run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
