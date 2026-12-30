"""Paper revision F9 dry runs (before the pre-registration): every stage end to end on short windows, no label read,
plus the 2024 reproduction checks of the year-generic code.

Part A (scratch years, one process per year, run together): for each F9 year Y, into
``results/year_scratch_f9/dry/<Y>/`` (git-ignored): ``revision_f9_year.py load`` on 24-26 June of Y (population of
the whole year Y, power flow on the 3 days, acceptance, sealing), ``faults`` with 6 faults + 4 quiet windows drawn
inside the window, the head-end archive on the window, the balance engine on the window, and the fault scorer on the
scratch labels (code path only; the scratch labels are not F9 results).

Part B (2024 reproductions, outputs to ``results/year_scratch_f9/dry/repro2024/``): the F9 code on the frozen 2024
inputs (read only; git-ignored frozen artifacts are read from the main checkout) must give the frozen outputs:
population fingerprint and selection rows; fault event set and 10 simulated events' records; thermal event counts
(E2: 8 main, 85 table_e1 at 98 degC); C1 arrays (Phase 4b dev scores); balance bottom-up (Stage 5); Jokar rows for 40
households (Stage 5 jokar_test.npz); theft scorer point values (E3 rehearsal).

Writes ``results/revision/f9/dry_run.json`` (timings, checks, projections).  Through the heavy queue::

    python scripts/revision_heavy.py --label f9-dryrun -- python scripts/revision_f9_dryrun.py all
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

MAIN = Path("D:/Projects/SmartGrid")          # main checkout: git-ignored frozen artifacts, read only
DRY = ROOT / "results" / "year_scratch_f9" / "dry"
OUT = ROOT / "results" / "revision" / "f9" / "dry_run.json"
YEARS = (2023, 2022, 2019)
THREAD_ENV = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}


def window(year: int) -> tuple[str, str]:
    return f"{year}-06-24", f"{year}-06-26 23:45"


def _json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cmd_year(args) -> int:
    """Part A for one year (run as its own process)."""
    from src.revision import f9_theft as TF
    y = args.year
    root = DRY / str(y)
    a, b = window(y)
    rec = {"year": y, "window": [a, b], "steps": {}}
    py = sys.executable
    for name, cmd in (("load", ["load", "--year", str(y), "--start", a, "--end", b, "--root", str(root)]),
                      ("faults", ["faults", "--year", str(y), "--root", str(root), "--start", a, "--end", b,
                                  "--n-faults", "6", "--n-quiet", "4"])):
        t0 = time.perf_counter()
        r = subprocess.run([py, str(ROOT / "scripts" / "revision_f9_year.py"), *cmd], cwd=ROOT,
                           capture_output=True, text=True)
        rec["steps"][name] = {"rc": r.returncode, "wall_s": round(time.perf_counter() - t0, 1),
                              "tail": r.stdout[-1500:] + r.stderr[-1500:]}
        if r.returncode != 0:
            (root / "dry_year.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
            return 1
    t0 = time.perf_counter()
    hes = TF.build_hes(y, root, out=root / "hes_archive", window=(a[:10], b[:10]))
    rec["steps"]["hes"] = {"wall_s": round(time.perf_counter() - t0, 1),
                           "check": hes["check_against_direct_household_daily"],
                           "days": hes["household_daily"]["days"]}
    t0 = time.perf_counter()
    bal = TF.balance(y, root / "meter_frame_metered.parquet", root / "hes_archive" / "household_daily.parquet",
                     root / "theft" / "balance")
    rec["steps"]["balance"] = {"wall_s": round(time.perf_counter() - t0, 1), "files": bal["files"]}
    t0 = time.perf_counter()
    import revision_f9_score as SC
    fs = SC.score_faults(y, root, root / "sealed" / "fault_events.parquet", root / "sealed" / "fault_sim.parquet")
    rec["steps"]["fault_scorer_code_path"] = {"wall_s": round(time.perf_counter() - t0, 1),
                                              "documents": fs["documents"], "ran": True}
    li = _json(root / "markers" / "load.done")["info"]
    rec["load"] = {k: li.get(k) for k in ("population_s", "time_power_flow_s", "steps", "layer1_passed",
                                          "energy_identity_passed", "sealed")}
    rec["faults_record"] = _json(root / "records" / "faults.json")["run_time_s"]
    rec["reads_load"] = {k: v for k, v in _json(root / "reads_load.json").items() if k != "paths"}
    (root / "dry_year.json").write_text(json.dumps(rec, indent=2, default=str), encoding="utf-8")
    print(json.dumps(rec["load"]), flush=True)
    return 0


def repro_2024() -> dict:
    """Part B."""
    from src.data_source import faults as F
    from src.data_source import simulation_v2 as SV
    from src.data_source.feeder_model import build_network
    from src.revision import e6_perturb as P
    from src.revision import f9_faults as FF
    from src.revision import f9_theft as TF
    from src.revision import f9_thermal as TH
    from src.revision import f9_years as Y
    out = {}
    d = DRY / "repro2024"
    d.mkdir(parents=True, exist_ok=True)
    y24 = MAIN / "results" / "year_2024_v2"
    # population and selection
    t0 = time.perf_counter()
    pop = Y.build_population_y(2024, stream_names=Y.FROZEN_STREAMS)
    fp = SV.population_fingerprint(pop)
    cfp = SV.cached_fingerprint(y24)
    sel = Y.selection_table_y(pop)
    fz = pd.read_parquet(y24 / "selection_v2.parquet", columns=["household", "date", "source_row", "factor"])
    out["population"] = {"fingerprint_equal": fp == cfp, "sha256": fp["sha256"],
                         "selection_rows_equal": bool(np.array_equal(sel.source_row.to_numpy(), fz.source_row.to_numpy())),
                         "factor_equal": bool(np.array_equal(sel.factor.to_numpy(), fz.factor.to_numpy())),
                         "dates_equal": bool((pd.DatetimeIndex(sel.date) == pd.DatetimeIndex(fz.date)).all()),
                         "wall_s": round(time.perf_counter() - t0, 1)}
    del pop
    # source groups (C1 twins, cluster bootstrap)
    g = TF.source_groups(y24 / "selection_v2.parquet", d / "source_groups.parquet")
    from src.analytics import ntl_step as S
    ids = pd.read_csv(ROOT / "config" / "consumer_roster_v2.csv", usecols=["household"], dtype=str).household
    m1 = S.same_source_mask(ids, g)
    m0 = S.same_source_mask(ids, MAIN / "results" / "layer3_v2" / "ntl" / "source_groups_v2.parquet")
    out["source_groups_mask_equal"] = bool(np.array_equal(m0, m1))
    # faults
    t0 = time.perf_counter()
    ev = FF.make_event_set_y(build_network("B"), FF.year_steps(2024))
    lab = pd.read_parquet(MAIN / "results" / "faults_2024_v2" / "fault_events.parquet").set_index("event_id").sort_index()
    e = ev.set_index("event_id").sort_index()
    out["fault_event_set_equal"] = all((e[c].astype(str) == lab[c].astype(str)).all()
                                       for c in ("kind", "step", "offset_s", "bus", "ftype", "phases", "rf_model"))
    ids10 = list(range(1, 6)) + list(range(201, 206))
    bursts, sim = FF.simulate_y(ev[ev.event_id.isin(ids10)], y24)
    trig = FF.triggers(ev)
    for b in bursts:                                  # the frozen records carry the full set's triggers
        b["trigger"] = trig[b["event_id"]]
    rep = P.compare_with_stored(bursts, MAIN / "results" / "faults_2024_v2" / "event_records.npz")
    out["fault_simulation_10_events"] = {**rep, "wall_s": round(time.perf_counter() - t0, 1)}
    # thermal
    t0 = time.perf_counter()
    rec, arrays = TH.run_year(2024, y24)
    c = TH.counts(arrays)
    out["thermal"] = {"main_98": c["main"]["98"]["test_origins"], "table_e1_98": c["table_e1"]["98"]["test_origins"],
                      "e2_main_98": 8, "e2_table_e1_98": 85,
                      "equal": c["main"]["98"]["test_origins"] == 8 and c["table_e1"]["98"]["test_origins"] == 85,
                      "kp_max_at_f_pu": rec["kp_max_at_f_pu"], "wall_s": round(time.perf_counter() - t0, 1)}
    # C1
    t0 = time.perf_counter()
    hh = MAIN / "results" / "layer3_v2" / "ntl" / "hes_archive" / "household_daily.parquet"
    c1 = TF.c1_scores(2024, hh, d / "c1_scores.npz", 366, g)
    z0 = np.load(MAIN / "results" / "layer3_v2" / "ntl_4b" / "dev_scores.npz")
    z1 = np.load(d / "c1_scores.npz")
    keys = [k for k in z1.keys() if k.startswith("C1__t__whole")]
    out["c1"] = {"arrays_compared": len(keys),
                 "equal": all(np.array_equal(z0[k], z1[k], equal_nan=True) for k in keys)
                 and bool((z0["ids"] == z1["ids"]).all()), "wall_s": c1["elapsed_s"]}
    # balance
    b = TF.balance(2024, y24 / "meter_frame_metered.parquet", hh, d / "balance")
    f0 = pd.read_parquet(MAIN / "results" / "layer3_v2" / "ntl" / "feeder_day.parquet")
    f1 = pd.read_parquet(d / "balance" / "feeder_day_real.parquet")
    out["balance"] = {"bottom_up_max_abs_diff_kwh": float(np.nanmax(np.abs(f0.bottom_up.to_numpy() - f1.bottom_up.to_numpy()))),
                      "wall_s": b["elapsed_s"]}
    # Jokar, 40 households
    t0 = time.perf_counter()
    jr = TF.jokar(2024, MAIN / "results" / "layer3_v2" / "ntl" / "hes_archive" / "ami", d / "jokar" / "jokar_40.npz",
                  rows=range(40))
    j0 = np.load(MAIN / "results" / "layer3_v2" / "ntl" / "jokar_test.npz")
    j1 = np.load(d / "jokar" / "jokar_40.npz")
    pos = pd.Index([str(x) for x in j0["ids"]]).get_indexer([str(x) for x in j1["ids"]])
    eq = {k: bool(np.array_equal(j0[k][pos], j1[k], equal_nan=True)) for k in j1.keys()
          if k.startswith(("flag__", "score__", "added__"))}
    out["jokar_40"] = {"equal": all(eq.values()), "per_array": eq, "wall_s": jr["elapsed_s"],
                       "s_per_household": round(jr["elapsed_s"] / 40, 2)}
    # theft scorer on the 2024 development inputs (labels open since Stage 5) vs the E3 rehearsal
    import revision_f9_score as SC
    t0 = time.perf_counter()
    th = SC.score_theft(2024, MAIN / "results" / "layer3_v2" / "ntl" / "jokar_test.npz",
                        MAIN / "results" / "layer3_v2" / "ntl_4b" / "dev_scores.npz", d / "balance", y24,
                        "revision.f9.dryrun.theft.boot", g)
    reh = _json(ROOT / "results" / "revision" / "e3" / "rehearsal_dev.json")
    pairs = {"jokar_update_all_six_ap": (th["detectors"]["jokar_update"]["all_families_one_target"]["average_precision"],
                                         reh["detectors"]["jokar_update"]["all_families_one_target"]["average_precision"]),
             "jokar_update_macro_ap": (th["detectors"]["jokar_update"]["macro"]["average_precision"],
                                       reh["detectors"]["jokar_update"]["macro"]["average_precision"]),
             "c1_macro_ap": (th["detectors"]["c1"]["macro"]["average_precision"],
                             reh["detectors"]["c1"]["macro"]["average_precision"]),
             "balance_bottom_up_year_mwh": (th["balance"]["annual_mwh"]["year"]["bottom_up_primary"]["estimate_mwh"],
                                            reh["balance_dev"]["annual_mwh"]["year"]["bottom_up_primary"]["estimate_mwh"])}
    out["theft_scorer_vs_e3_rehearsal"] = {k: {"f9": a, "e3": b, "equal_1e-9": abs(a - b) < 1e-9} for k, (a, b) in pairs.items()}
    out["theft_scorer_vs_e3_rehearsal"]["wall_s"] = round(time.perf_counter() - t0, 1)
    return out


def cmd_all(args) -> int:
    t0 = time.perf_counter()
    res = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "part_a": {}, "part_b": None}
    env = {**os.environ, **THREAD_ENV}
    procs = {}
    for y in YEARS:
        (DRY / str(y)).mkdir(parents=True, exist_ok=True)
        log = open(DRY / f"log_{y}.txt", "w", encoding="utf-8")
        procs[y] = (subprocess.Popen([sys.executable, __file__, "year", "--year", str(y)], cwd=ROOT, env=env,
                                     stdout=log, stderr=subprocess.STDOUT), log)
    for y, (p, log) in procs.items():
        p.wait()
        log.close()
        f = DRY / str(y) / "dry_year.json"
        res["part_a"][str(y)] = {"rc": p.returncode, **(_json(f) if f.exists() else {})}
    res["part_a_wall_s"] = round(time.perf_counter() - t0, 1)
    t1 = time.perf_counter()
    try:
        res["part_b"] = repro_2024()
    except Exception as exc:                       # noqa: BLE001  (recorded; the dry run must report, not hide)
        import traceback
        res["part_b_error"] = traceback.format_exc()[-3000:]
    res["part_b_wall_s"] = round(time.perf_counter() - t1, 1)
    res["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    OUT.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"part_a": {y: v.get("rc") for y, v in res["part_a"].items()},
                      "part_b_error": "part_b_error" in res}, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    y = sub.add_parser("year")
    y.add_argument("--year", type=int, required=True)
    y.set_defaults(fn=cmd_year)
    sub.add_parser("all").set_defaults(fn=cmd_all)
    sub.add_parser("repro").set_defaults(fn=lambda a: print(json.dumps(repro_2024(), indent=1, default=str)) or 0)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
