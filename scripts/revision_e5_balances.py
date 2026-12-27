"""E5 balances: the frozen Stage 5 balance engine under meter gain drift and missing DT-days (paper revision).

    python scripts/revision_e5_balances.py baseline   # unperturbed run: reproduction check only
    python scripts/revision_e5_balances.py run        # every pre-registered run, once

A new script around ``ntl_engine.balance_estimates`` (pure); it never calls
``run_layer3_ntl_inj2.cmd_balance`` (which rewrites frozen files, plan G2).  Inputs are dataset v2 and
passed explicitly (plan G1).  Writes ``results/revision/e5/balances/`` only.

Engine call as Stage 5's primary estimate: ``balance_estimates(frame, hh, idx, ltech=None,
lambdas_assumed=(0.0,), dt_energy_15min=<DT energies>, offline="neighbour")``; the primary feeder
estimate is ``bottom_up`` (A2: sum over DTs of B_DT - E^_offline,DT at lambda_assumed 0), which does not
read L^_tech, so L^_tech is not re-run.  The design is in ``revision_e5_common.DESIGN["balances"]``.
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
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_e5_common as C  # noqa: E402
from revision_e5_faults import _git, check_preregistered, write_json  # noqa: E402

YEAR = ROOT / "results" / "year_2024_v2"
NTL = ROOT / "results" / "layer3_v2" / "ntl"
FRAME = YEAR / "meter_frame_metered.parquet"
TRUE_FRAME = YEAR / "meter_frame_true.parquet"
HH = YEAR / "household_daily.parquet"
IDX = NTL / "consumer_index.parquet"
FROZEN_SUMMARY = NTL / "summary.json"
BOUT = ROOT / "results" / "revision" / "e5" / "balances"
MARKER = BOUT / "scored_once.json"

for _p in (FRAME, TRUE_FRAME, HH, IDX):
    assert "_v2" in _p.as_posix(), f"not a v2 input: {_p}"           # plan G1


def load_inputs() -> dict:
    from src.analytics import evaluate as V
    from src.analytics import ntl_engine as N
    frame = N.read_meter_frame(FRAME)
    head15, dt15 = N.meter_energy_15min(frame)
    # g0: the frozen per-meter gain, median metered / true P (perturbation side only)
    tf = N.read_meter_frame(TRUE_FRAME)
    key = ["timestamp", "load_id", "phase"]
    m = frame.merge(tf, on=key, suffixes=("_m", "_t"))
    m = m[m.active_power_kw_t.abs() > 1e-6]
    g0 = (m.active_power_kw_m / m.active_power_kw_t).groupby(m.load_id).median().to_dict()
    return {"frame": frame, "head15": head15, "dt15": dt15, "g0": g0,
            "hh": N.read_household_daily(HH), "idx": N.read_consumer_index(IDX), "truth": V.theft_truth(YEAR),
            "head_id": head15.name, "dts": list(dt15.columns)}


def run_engine(inp: dict, frame=None, dt15=None) -> dict:
    from src.analytics import ntl_engine as N
    return N.balance_estimates(inp["frame"] if frame is None else frame, inp["hh"], inp["idx"], None,
                               lambdas_assumed=(0.0,), dt_energy_15min=inp["dt15"] if dt15 is None else dt15,
                               offline="neighbour")


def annual(est: dict, truth: dict) -> dict:
    from src.analytics import evaluate as V
    a = V.annual_mwh_table({"bottom_up_primary": est["bottom_up"], "un_netted_C": est["C"]}, truth)["year"]
    t = a["true_energy_theft_h1_h4"]
    return {**a, "error_mwh": a["bottom_up_primary"] - t, "error_pct": 100.0 * (a["bottom_up_primary"] - t) / t}


def dt_scores(est: dict, truth: dict) -> dict:
    from src.analytics import evaluate as V
    return V.score_dt({"netted_lambda_0": est["ntl_dt"][0.0]}, truth)["jul_dec_test"]["netted_lambda_0"]


def cmd_baseline(args) -> int:
    t0 = time.perf_counter()
    inp = load_inputs()
    est = run_engine(inp)
    a = annual(est, inp["truth"])
    fz = json.loads(FROZEN_SUMMARY.read_text(encoding="utf-8"))["balance"]["annual_mwh"]["year"]
    rep = {"expected_bottom_up_mwh": fz["bottom_up_primary"], "expected_truth_mwh": fz["true_energy_theft_h1_h4"],
           "got": a, "equal_to_0_01_mwh": abs(a["bottom_up_primary"] - fz["bottom_up_primary"]) < 0.01
           and abs(a["true_energy_theft_h1_h4"] - fz["true_energy_theft_h1_h4"]) < 0.01,
           "frozen_summary": FROZEN_SUMMARY.relative_to(ROOT).as_posix() + " balance.annual_mwh.year",
           "g0": inp["g0"], "dt_day_jul_dec": dt_scores(est, inp["truth"]),
           "run_s": round(time.perf_counter() - t0, 1)}
    write_json(BOUT / "baseline_check.json", rep)
    print(json.dumps({k: rep[k] for k in ("got", "equal_to_0_01_mwh", "run_s")}, indent=2))
    return 0 if rep["equal_to_0_01_mwh"] else 1


def drift_run(inp: dict, D: float, li: int, si: int) -> dict:
    rng = C.rng_for(C.BALANCE_SWEEPS["drift"]["code"], li, si)
    meters = [inp["head_id"], *inp["dts"]]
    fac, g1 = C.drift_factors(inp["dt15"].index, meters, inp["g0"], D, rng)
    dt15 = inp["dt15"] * fac[inp["dts"]]
    frame = inp["frame"].copy()
    h = frame.load_id == inp["head_id"]
    frame.loc[h, "active_power_kw"] = frame.loc[h, "active_power_kw"].to_numpy() * \
        fac[inp["head_id"]].reindex(pd.DatetimeIndex(frame.loc[h, "timestamp"])).to_numpy()
    est = run_engine(inp, frame=frame, dt15=dt15)
    err_end = {m: 100.0 * (g1[m] - 1.0) for m in meters}
    err_start = {m: 100.0 * (inp["g0"][m] - 1.0) for m in meters}
    return {"annual": annual(est, inp["truth"]), "dt_day_jul_dec": dt_scores(est, inp["truth"]),
            "gain_error_pct": {"start": err_start, "end": err_end,
                               "max_abs_over_year": max(max(abs(v) for v in err_start.values()),
                                                        max(abs(v) for v in err_end.values()))}}


def missing_run(inp: dict, share: float, li: int, si: int) -> dict:
    rng = C.rng_for(C.BALANCE_SWEEPS["missing_dt_days"]["code"], li, si)
    days = pd.DatetimeIndex(inp["dt15"].index).normalize().unique()
    miss = C.missing_dt_days(days, inp["dts"], share, rng)
    dt15 = inp["dt15"].copy()
    day_of = pd.DatetimeIndex(dt15.index).normalize()
    mask = miss.reindex(day_of).to_numpy(bool)
    dt15 = dt15.mask(mask)
    est = run_engine(inp, dt15=dt15)
    a = annual(est, inp["truth"])
    t = a["true_energy_theft_h1_h4"]
    total, per_dt = C.skip_and_scale(est["ntl_dt"][0.0], miss)
    sk = total / 1e3
    return {"missing_dt_days": int(miss.to_numpy().sum()), "dt_days": int(miss.size),
            "frozen_engine": a,
            "skip_and_scale": {"bottom_up_mwh": sk, "true_energy_theft_h1_h4": t, "error_mwh": sk - t,
                               "error_pct": 100.0 * (sk - t) / t}}


def cmd_run(args) -> int:
    commit = check_preregistered()
    if MARKER.exists():
        raise SystemExit(f"{MARKER.relative_to(ROOT)} exists: the balance runs were already scored once")
    write_json(MARKER, {"opened_at": pd.Timestamp.now(tz="UTC").isoformat(), "preregistration_commit": commit,
                        "head": _git("rev-parse", "HEAD")})
    t0 = time.perf_counter()
    inp = load_inputs()
    base = annual(run_engine(inp), inp["truth"])
    out = {"label": "E5 balances: frozen Stage 5 balance engine under gain drift and missing DT-days (after "
                    "review; design pre-registered in results/revision/e5/preregistration.json)",
           "baseline": base, "drift": [], "missing_dt_days": []}
    for li, D in enumerate(C.BALANCE_SWEEPS["drift"]["levels"]):
        rs = [drift_run(inp, D, li, si) for si in C.SEEDS]
        e = [r["annual"]["error_mwh"] for r in rs]
        ep = [r["annual"]["error_pct"] for r in rs]
        out["drift"].append({"level_pct": D, "runs": rs, "error_mwh_per_seed": e, "error_pct_per_seed": ep,
                             "error_pct_min_median_max": [min(ep), float(np.median(ep)), max(ep)],
                             "abs_error_pct_max": max(abs(x) for x in ep)})
        logging.info("drift %.2f %%: error %% %s", D, [round(x, 2) for x in ep])
    for li, s in enumerate(C.BALANCE_SWEEPS["missing_dt_days"]["levels"]):
        rs = [missing_run(inp, s, li, si) for si in C.SEEDS]
        fe = [r["frozen_engine"]["error_pct"] for r in rs]
        ss = [r["skip_and_scale"]["error_pct"] for r in rs]
        out["missing_dt_days"].append({"level_pct": s, "runs": rs, "frozen_engine_error_pct_per_seed": fe,
                                       "skip_and_scale_error_pct_per_seed": ss,
                                       "frozen_engine_error_pct_min_median_max": [min(fe), float(np.median(fe)), max(fe)],
                                       "skip_and_scale_error_pct_min_median_max": [min(ss), float(np.median(ss)), max(ss)]})
        logging.info("missing %.1f %%: frozen %s, skip-and-scale %s", s, [round(x, 1) for x in fe],
                     [round(x, 2) for x in ss])
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    write_json(BOUT / "summary.json", out)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("baseline").set_defaults(fn=cmd_baseline)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
