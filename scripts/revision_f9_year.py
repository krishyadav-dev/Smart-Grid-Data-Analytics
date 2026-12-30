"""Paper revision F9 (reviewer comment 6): one simulated load year of the v2 feeder on calendar year Y, frozen
Layer 1 path, then sealing of every label-carrying file.  Stage ``load`` of an F9 year.

Mirrors ``scripts/run_year_v2.py`` (frozen) with the year-generic population of ``src/revision/f9_years.py``:
population -> selection table -> ``simulation.run_year`` (frozen; power flow, meter frames, households, AMI export)
-> every Layer 1 acceptance check of ``run_year.py --check-only`` (IS 17036 band, DT phase <= 1.5 pu, DT loss check;
shape validation reported) plus the feeder energy identity (frozen ``simulation.energy_identity``, which sums the
year's theft and offline energy; only totals leave this step).  Acceptance failures are reported, never adjusted.

Sealing (as E3's injection 4): ``households.parquet``, ``household_daily.parquet`` (true / reported / attack flag)
and ``household_daily_labels.parquet`` move to ``sealed/`` unread; the engine-facing ``household_daily.parquet``
keeps household, date, metered_kwh; ``placement/households.parquet`` keeps household, dt, bus, lv_phase (what the
head-end fleet reads).  SHA-256 of every sealed file in ``sealed.json``.

    python scripts/revision_f9_year.py load --year 2023                       # full year -> results/year_2023_f9
    python scripts/revision_f9_year.py load --year 2023 --start 2023-06-24 --end "2023-06-26 23:45" \\
        --root results/year_scratch_f9/dry/2023                               # dry run
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pandas as pd  # noqa: E402

from src.revision import f9_markers as K  # noqa: E402
from src.revision import f9_years as Y  # noqa: E402

LOAD_OUTPUTS = ("meter_frame_true.parquet", "meter_frame_metered.parquet", "state.parquet", "dts.parquet",
                "meter_points.parquet", "households.parquet", "household_daily.parquet",
                "household_daily_labels.parquet", "sgcc_detector_train.parquet", "sgcc_detector_test.parquet",
                "run_info.json", "acceptance.json", "selection_f9.parquet", "ami", "sealed", "placement",
                "sealed.json", "reads_load.json")
SEALED = ("households.parquet", "household_daily.parquet", "household_daily_labels.parquet")
MIN_FREE_GB = 20.0


def year_root(year: int, root: str | None) -> Path:
    p = Path(root) if root else ROOT / "results" / f"year_{year}_f9"
    p = p if p.is_absolute() else ROOT / p
    K.assert_f9_write(p)
    return p


def disk_check(path: Path) -> dict:
    free = shutil.disk_usage(path.anchor).free / 1e9
    if free < MIN_FREE_GB:
        raise SystemExit(f"STOP: {free:.1f} GB free < {MIN_FREE_GB} GB")
    return {"free_gb": round(free, 1)}


def seal(out: Path) -> dict:
    import hashlib
    sealed = out / "sealed"
    sealed.mkdir(exist_ok=True)
    rec = {"sealed": time.strftime("%Y-%m-%d %H:%M:%S"), "files": {}}
    # placement (no label column) and the engine-facing daily table, written before the move
    import pyarrow.parquet as pq
    place = pq.read_table(out / "households.parquet", columns=["household", "dt", "bus", "lv_phase"]).to_pandas()
    (out / "placement").mkdir(exist_ok=True)
    place.to_parquet(out / "placement" / "households.parquet", index=False)
    daily = pq.read_table(out / "household_daily.parquet", columns=["household", "date", "metered_kwh"]).to_pandas()
    for f in SEALED:
        shutil.move(str(out / f), str(sealed / f))
        rec["files"][f] = hashlib.sha256((sealed / f).read_bytes()).hexdigest()
    daily.to_parquet(out / "household_daily.parquet", index=False)
    rec["engine_facing"] = {"household_daily.parquet": ["household", "date", "metered_kwh"],
                            "placement/households.parquet": list(place.columns)}
    (out / "sealed.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec


def cmd_load(args) -> int:
    from src.data_source import simulation
    import run_year
    year = args.year
    out = year_root(year, args.root)
    out.mkdir(parents=True, exist_ok=True)
    st = K.Stage(out / "markers", "load")
    if st.is_done():
        print(f"[f9] {year} load: done marker present, skipped")
        return 0
    if st.interrupted():
        print(f"[f9] {year} load: interrupted earlier; removing its outputs and starting again", flush=True)
        K.clean([out / f for f in LOAD_OUTPUTS])
    info = {"disk": disk_check(out)}
    st.start()
    start = args.start or f"{year}-01-01"
    end = args.end or f"{year}-12-31 23:45"
    reads: list = []
    t0 = time.perf_counter()
    with K.ReadLog(reads):
        pop = Y.build_population_y(year, start, end)
        info["population_s"] = round(time.perf_counter() - t0, 1)
        Y.selection_table_y(pop).to_parquet(out / "selection_f9.parquet", index=False)
        simulation.run_year(out, start, end, write_ami=not args.no_ami, pop=pop)
        rc = run_year.main(["--check-only", "--out", str(out)])
        acc_path = out / "acceptance.json"
        acc = json.loads(acc_path.read_text(encoding="utf-8"))
        ei = simulation.energy_identity(out)
    acc["energy_identity"] = ei
    acc["passed_with_energy_identity"] = bool(acc["passed"] and ei["passed"])
    acc_path.write_text(json.dumps(acc, indent=2), encoding="utf-8")
    rinfo = json.loads((out / "run_info.json").read_text(encoding="utf-8"))
    rinfo["f9"] = {k: pop.info[k] for k in ("year", "streams", "seasonal_factor", "delhi_holidays_weekdays",
                                           "weekend_days", "offline_mask_rule", "counts_source")}
    (out / "run_info.json").write_text(json.dumps(rinfo, indent=2, default=str), encoding="utf-8")
    rr = K.check_reads(reads)
    (out / "reads_load.json").write_text(json.dumps({**rr, "paths": sorted(set(reads))}, indent=2), encoding="utf-8")
    if not rr["passed"]:
        print(f"STOP: forbidden reads {rr['forbidden']}")
        return 1
    srec = seal(out)
    info.update({"acceptance_rc": rc, "layer1_passed": acc["passed"], "energy_identity_passed": ei["passed"],
                 "passed_with_energy_identity": acc["passed_with_energy_identity"],
                 "time_power_flow_s": rinfo.get("time_power_flow_s"), "steps": rinfo.get("steps"),
                 "sealed": list(srec["files"])})
    st.finish([], info)
    print(json.dumps(info, indent=1))
    return 0                                            # an acceptance failure is a reported result, not a crash


# --------------------------------------------------------------------------
# Engine stages (no label is read; every output under the year folder)
# --------------------------------------------------------------------------

def _rev_dir(year: int, root: Path) -> Path:
    """Committed per-year records: results/revision/f9/<Y>/ (scratch runs: <root>/records)."""
    p = root / "records" if "scratch" in str(root) else ROOT / "results" / "revision" / "f9" / str(year)
    p.mkdir(parents=True, exist_ok=True)
    K.assert_f9_write(p)
    return p


def _stage(year: int, root: Path, name: str, outputs: list, fn) -> int:
    """Run ``fn() -> info`` as resumable stage ``name`` (skip when done; clean an interrupted run)."""
    if not (root / "markers" / "load.done").exists():
        raise SystemExit(f"STOP: {year} load stage not done")
    st = K.Stage(root / "markers", name)
    if st.is_done():
        print(f"[f9] {year} {name}: done marker present, skipped")
        return 0
    if st.interrupted():
        print(f"[f9] {year} {name}: interrupted earlier; cleaning its outputs", flush=True)
        K.clean(outputs)
    st.start()
    reads: list = []
    with K.ReadLog(reads):
        info = fn()
    rr = K.check_reads(reads)
    info["reads"] = {k: rr[k] for k in ("reads", "distinct", "forbidden", "passed")}
    rec = _rev_dir(year, root) / f"{name}.json"
    rec.write_text(json.dumps(info, indent=2, default=str), encoding="utf-8")
    if not rr["passed"]:
        print(f"STOP: forbidden reads {rr['forbidden']}")
        return 1
    st.finish([rec], {"elapsed_note": "see record"})
    print(f"[f9] {year} {name}: done", flush=True)
    return 0


def cmd_faults(args) -> int:
    import gzip

    import run_faults
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source.feeder_model import build_network
    from src.revision import e6_perturb as P
    from src.revision import f9_faults as FF
    year = args.year
    root = year_root(year, args.root)
    d = root / "faults"

    def run() -> dict:
        t0 = time.perf_counter()
        d.mkdir(parents=True, exist_ok=True)
        relay = P.variant_relay(FF.BASE)
        checks = run_faults.network_checks(relay, cache=root)
        i_max = F.max_head_current_a(root)
        checks["pickup_margin"] = {"is_a": relay.is_a, "max_head_load_current_year_a": i_max,
                                   "is_over_max_load": relay.is_a / i_max, "passed": relay.is_a > i_max}
        steps = FF.year_steps(year)
        if args.start:                       # dry run: events drawn on the dry-run window only
            steps = steps[(steps >= pd.Timestamp(args.start)) & (steps <= pd.Timestamp(args.end))]
        stream = Y.streams(year)["faults"]
        events = FF.make_event_set_y(build_network("B"), steps, args.n_faults, args.n_quiet, config.rng(stream))
        t1 = time.perf_counter()
        bursts, sim = FF.simulate_y(events, root)
        t2 = time.perf_counter()
        docs = P.burst_documents(bursts, d / "event_records.npz", run_name=f"revision-f9-{year}-faults")
        with gzip.open(d / "bursts.jsonl.gz", "wt", encoding="utf-8") as f:
            for doc in docs:
                f.write(json.dumps(doc, separators=(",", ":")) + "\n")
        sealed = root / "sealed"
        sealed.mkdir(exist_ok=True)
        FF.label_table(events, sim).to_parquet(sealed / "fault_events.parquet", index=False)
        sim.to_parquet(sealed / "fault_sim.parquet", index=False)
        return {"year": year, "stream": stream, "events": int(len(events)), "documents": len(docs),
                "relay": relay.__dict__, "relay_file": "config/relay.yaml",
                "network_checks": {k: checks[k] for k in ("hand_3ph_632", "relay_margins", "head_residual_year",
                                                          "pickup_margin")},
                "network_asserted": {"hand_3ph_632_within_2pct": bool(checks["hand_3ph_632"]["passed"]),
                                     "is_below_730a": bool(checks["relay_margins"]["is_below_ampacity"]),
                                     "remote_margin_ge_1_5": bool(checks["relay_margins"]["margin_ok"]),
                                     "ef_security_residual_lt_half_pickup": bool(checks["head_residual_year"]["passed"]),
                                     "pickup_above_max_load_current": bool(checks["pickup_margin"]["passed"])},
                "files": {"documents": (d / "bursts.jsonl.gz").relative_to(ROOT).as_posix(),
                          "labels_sealed": (sealed / "fault_events.parquet").relative_to(ROOT).as_posix()},
                "run_time_s": {"checks_and_draw": round(t1 - t0, 1), "simulate": round(t2 - t1, 1),
                               "docs": round(time.perf_counter() - t2, 1)}}
    return _stage(year, root, "faults", [d, root / "sealed" / "fault_events.parquet",
                                          root / "sealed" / "fault_sim.parquet"], run)


def cmd_thermal(args) -> int:
    import numpy as np

    from src.revision import f9_thermal as TH
    year = args.year
    root = year_root(year, args.root)
    d = root / "thermal"

    def run() -> dict:
        t0 = time.perf_counter()
        d.mkdir(parents=True, exist_ok=True)
        rec, arrays = TH.run_year(year, root)
        np.savez_compressed(d / "thermal_arrays.npz", **arrays)
        rec["file"] = (d / "thermal_arrays.npz").relative_to(ROOT).as_posix()
        rec["elapsed_s"] = round(time.perf_counter() - t0, 1)
        return rec
    return _stage(year, root, "thermal", [d], run)


def cmd_theft(args) -> int:
    from src.revision import f9_theft as TF
    year = args.year
    root = year_root(year, args.root)
    n_days = len(Y.year_days(year))
    part = args.part
    if part == "hes":
        return _stage(year, root, "theft_hes", [root / "hes_archive" / "household_daily.parquet"],
                      lambda: TF.build_hes(year, root))
    if part == "c1":
        return _stage(year, root, "theft_c1", [root / "theft" / "c1_scores.npz"],
                      lambda: TF.c1_scores(year, root / "hes_archive" / "household_daily.parquet",
                                            root / "theft" / "c1_scores.npz", n_days,
                                            TF.source_groups(root / "selection_f9.parquet",
                                                             root / "theft" / "source_groups.parquet")))
    if part == "balance":
        return _stage(year, root, "theft_balance", [root / "theft" / "balance"], lambda: TF.balance(year, root / "meter_frame_metered.parquet",
                                          root / "hes_archive" / "household_daily.parquet",
                                          root / "theft" / "balance"))
    if part == "jokar":
        # chunk files are resumable (frozen _run_chunks rule): an interrupted run keeps its finished chunks
        return _stage(year, root, "theft_jokar", [root / "theft" / "jokar_test_circular.npz"],
                      lambda: TF.jokar(year, root / "hes_archive" / "ami",
                                        root / "theft" / "jokar_test_circular.npz",
                                        tuple(args.variants.split(","))))
    raise SystemExit(part)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("load")
    a.add_argument("--year", type=int, required=True)
    a.add_argument("--start", default=None)
    a.add_argument("--end", default=None)
    a.add_argument("--root", default=None, help="year folder (default results/year_<Y>_f9)")
    a.add_argument("--no-ami", action="store_true")
    a.set_defaults(fn=cmd_load)
    f = sub.add_parser("faults")
    f.add_argument("--year", type=int, required=True)
    f.add_argument("--root", default=None)
    f.add_argument("--start", default=None, help="dry run only: draw event steps inside this window")
    f.add_argument("--end", default=None)
    f.add_argument("--n-faults", type=int, default=200)
    f.add_argument("--n-quiet", type=int, default=200)
    f.set_defaults(fn=cmd_faults)
    t = sub.add_parser("thermal")
    t.add_argument("--year", type=int, required=True)
    t.add_argument("--root", default=None)
    t.set_defaults(fn=cmd_thermal)
    h = sub.add_parser("theft")
    h.add_argument("--year", type=int, required=True)
    h.add_argument("--root", default=None)
    h.add_argument("--part", choices=["hes", "c1", "balance", "jokar"], required=True)
    h.add_argument("--variants", default="update,static")
    h.set_defaults(fn=cmd_theft)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    if args.year not in Y.YEARS and not (args.root and "scratch" in args.root):
        raise SystemExit(f"STOP: {args.year} is not an F9 year {Y.YEARS}")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
