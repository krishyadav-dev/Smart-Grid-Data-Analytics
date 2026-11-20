"""Stage 5.2 offline sweep (V-b): balances only, with synthetic offline episodes at the rates
fixed in config/dataset_v2.yaml (offline.sweep_parameters) before this runs.

    python scripts/dataset_v2_offline_sweep.py inputs     # Layer 1: sweep inputs (src/data_source/offline_sweep.py)
    python scripts/dataset_v2_offline_sweep.py balances   # engine balances per rate, scored against the labels

The engine side is the Stage 4 balance engine as in ``run_layer3_ntl_inj2.py --dataset v2
balance`` (A2 bottom-up primary, A3 neighbour-ratio offline estimate, lambda_assumed = 0),
with the v2 metered frame, L^_tech and consumer index unchanged (offline days do not change
the load or the DT meters); only the household daily table differs.  Reported per rate:
the E^_offline error (feeder-day and household-day) and the feeder and DT balance metrics.
Labels are read through src/analytics/evaluate.py only.  Writes
results/layer3_v2/ntl/offline_sweep/summary.json.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

NTL = ROOT / "results" / "layer3_v2" / "ntl"
SWEEP = NTL / "offline_sweep"
YEAR = ROOT / "results" / "year_2024_v2"


def frozen_rates() -> list[float]:
    from src.data_source import generator_v2 as G
    from src.data_source import offline_sweep as O
    sp = G.load_frozen()["offline"]["sweep_parameters"]
    if float(sp["mean_episode_days"]) != O.MEAN_EPISODE_DAYS or sp["stream"] != O.STREAM:
        raise SystemExit("offline_sweep module differs from config/dataset_v2.yaml offline.sweep_parameters")
    rates = []
    for r in sp["rates"]:
        if abs(O.start_probability(float(r["rate"])) - float(r["start_probability"])) > 1e-15:
            raise SystemExit(f"start probability for rate {r['rate']} differs from the frozen value")
        rates.append(float(r["rate"]))
    return rates


def cmd_inputs(args) -> int:
    from src.data_source import offline_sweep as O
    t0 = time.perf_counter()
    rec = O.build(frozen_rates(), SWEEP, YEAR)
    rec["elapsed_s"] = round(time.perf_counter() - t0, 1)
    (SWEEP / "inputs.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(json.dumps(rec, indent=2))
    return 0


def cmd_balances(args) -> int:
    from src.analytics import evaluate as V
    from src.analytics import ntl_engine as N
    from src.data_source import offline_sweep as O
    t0 = time.perf_counter()
    inp = json.loads((SWEEP / "inputs.json").read_text(encoding="utf-8"))
    idx = N.read_consumer_index(NTL / "consumer_index.parquet")
    frame = N.read_meter_frame(YEAR / "meter_frame_metered.parquet")
    lt = pd.read_parquet(NTL / "ltech_real.parquet")
    out = {"label": "offline sweep (V-b): balances only; synthetic offline episodes replace the SGCC mask; "
                    "A2 bottom-up primary, A3 neighbour-ratio E^_offline, lambda_assumed = 0",
           "inputs": inp, "rates": {}}
    for r in frozen_rates():
        tag = O.rate_tag(r)
        d = SWEEP / tag
        hh = N.read_household_daily(d / "household_daily.parquet")
        est = N.balance_estimates(frame, hh, idx, lt, lambdas_assumed=(0.0,), offline="neighbour")
        truth = V.theft_truth(d)
        out["rates"][tag] = {
            "rate": r, "offline_share": inp["rates"][tag]["offline_share"],
            "offline_estimate": {
                "feeder_day": {k: V.offline_vs_true(v["day"], truth) for k, v in est["eoff_rules"].items()},
                "household_days": V.offline_households_vs_true({k: v["household"] for k, v in est["eoff_rules"].items()},
                                                               d)},
            "feeder": V.score_feeder({"bottom_up_primary": est["bottom_up"], "head_netted_raw": est["ntl_feeder"],
                                      "head_netted_corrected": est["ntl_feeder_corrected"], "un_netted_C": est["C"]},
                                     truth),
            "annual_mwh": V.annual_mwh_table({"bottom_up_primary": est["bottom_up"], "un_netted_C": est["C"]}, truth),
            "dt": V.score_dt({"netted_lambda_0": est["ntl_dt"][0.0], "un_netted_B": est["B"]}, truth)}
        logging.info("rate %s done", tag)
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    (SWEEP / "summary.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(json.dumps({t: {"offline_share": v["offline_share"],
                          "eoff_year": v["offline_estimate"]["feeder_day"]["neighbour"]["year"]}
                      for t, v in out["rates"].items()}, indent=2, default=str))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("inputs").set_defaults(fn=cmd_inputs)
    sub.add_parser("balances").set_defaults(fn=cmd_balances)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
