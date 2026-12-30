"""Paper revision F9, rule G11: stress tests of the seasonal-factor source and the calendar on each F9 year.

Design: ``results/revision/f9/preregistration_amend1.md`` (committed and tagged revision-f9-cp1-amend1 before any F9
label was read); logic in ``src/revision/f9_g11.py``.  No label is read by any stage here.

    python scripts/revision_f9_g11.py window  --year 2023   # 3-day power-flow windows with two factor variants
    python scripts/revision_f9_g11.py cal2024 --year 2023   # full year on the 2024 calendar (paired, same streams)
    python scripts/revision_f9_g11.py run                   # both stages, 3 workers (one per year), one heavy job
    python scripts/revision_f9_g11.py analyse               # results/revision/f9/g11.json

Outputs: ``results/year_<Y>_f9/g11/`` (git-ignored; label files sealed unread in its ``sealed/`` folders) and
``results/revision/f9/g11*.json`` (committed).  Resumable: per-stage markers in ``results/year_<Y>_f9/g11/markers``.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.revision import f9_g11 as G11  # noqa: E402
from src.revision import f9_markers as K  # noqa: E402
from src.revision import f9_years as Y  # noqa: E402

OUT = ROOT / "results" / "revision" / "f9"
LOGS = OUT / "logs"
THREAD_ENV = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
              "NUMEXPR_NUM_THREADS": "1"}
G11_OUTPUTS = ("meter_frame_true.parquet", "meter_frame_metered.parquet", "state.parquet", "dts.parquet",
               "meter_points.parquet", "households.parquet", "household_daily.parquet",
               "household_daily_labels.parquet", "sgcc_detector_train.parquet", "sgcc_detector_test.parquet",
               "run_info.json", "acceptance.json", "sealed", "placement", "sealed.json", "reads.json", "thermal")


def year_root(year: int) -> Path:
    return ROOT / "results" / f"year_{year}_f9"


def g11_root(year: int) -> Path:
    p = year_root(year) / "g11"
    K.assert_f9_write(p)
    return p


def pool_days() -> pd.DataFrame:
    from src.data_source import dataset_v2 as V
    return V.source_pool()["days"].days


def pickup_a() -> float:
    from src.revision import e6_perturb as P
    from src.revision import f9_faults as FF
    return float(P.variant_relay(FF.BASE).is_a)


def _simulate(year: int, lib, out: Path, start: str, end: str, check: bool) -> dict:
    """Population of year Y with library ``lib`` (same F9 streams), frozen run_year, optional Layer 1 acceptance and
    energy identity, then the label files sealed unread."""
    import run_year
    from src.data_source import simulation
    import revision_f9_year as FY
    info: dict = {}
    t0 = time.perf_counter()
    pop = Y.build_population_y(year, start, end, lib=lib)
    info["population_s"] = round(time.perf_counter() - t0, 1)
    rinfo = simulation.run_year(out, start, end, write_ami=False, pop=pop)
    info["time_power_flow_s"] = rinfo.get("time_power_flow_s")
    info["steps"] = rinfo.get("steps")
    info["streams"] = pop.info["streams"]
    info["weekend_days"] = pop.info["weekend_days"]
    info["delhi_holidays_weekdays"] = pop.info["delhi_holidays_weekdays"]
    info["seasonal_factor"] = pop.info["seasonal_factor"]
    if check:
        info["acceptance_rc"] = run_year.main(["--check-only", "--out", str(out)])
        acc = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
        ei = simulation.energy_identity(out)
        acc["energy_identity"] = ei
        acc["passed_with_energy_identity"] = bool(acc["passed"] and ei["passed"])
        (out / "acceptance.json").write_text(json.dumps(acc, indent=2), encoding="utf-8")
        info["acceptance"] = {"passed": acc["passed"], "energy_identity_passed": ei["passed"],
                              "passed_with_energy_identity": acc["passed_with_energy_identity"],
                              "max_loading_pu": acc["dt_loading_limit"]["max_loading_pu"],
                              "v_min_11kv_pu": acc["band"]["v_min_11kv_pu"],
                              "v_max_11kv_pu": acc["band"]["v_max_11kv_pu"]}
    FY.seal(out)
    return info


def _stage(year: int, name: str, outputs: list, fn) -> int:
    if not (year_root(year) / "markers" / "load.done").exists():
        raise SystemExit(f"STOP: {year} primary load stage not done")
    st = K.Stage(g11_root(year) / "markers", name)
    if st.is_done():
        print(f"[g11] {year} {name}: done marker present, skipped")
        return 0
    if st.interrupted():
        print(f"[g11] {year} {name}: interrupted earlier; cleaning its outputs", flush=True)
        K.clean(outputs)
    st.start()
    reads: list = []
    with K.ReadLog(reads):
        info = fn()
    rr = K.check_reads(reads)
    info["reads"] = {k: rr[k] for k in ("reads", "distinct", "forbidden", "passed")}
    rec = OUT / str(year) / f"g11_{name}.json"
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text(json.dumps(info, indent=2, default=str), encoding="utf-8")
    if not rr["passed"]:
        print(f"STOP: forbidden reads {rr['forbidden']}")
        return 1
    st.finish([rec], {"elapsed_note": "see record"})
    print(f"[g11] {year} {name}: done", flush=True)
    return 0


def window_days(year: int) -> tuple[str, str, int]:
    """3-day window centred on the primary run's day of maximum DT loading (clipped to the year)."""
    from src.revision import f9_thermal as TH
    inp = TH.load_inputs_y(year, year_root(year))
    d = int(np.argmax(inp["k"].reshape(len(inp["days"]), -1).max(axis=1)))
    d0 = min(max(d - 1, 0), len(inp["days"]) - 3)
    days = inp["days"]
    return str(days[d0].date()), f"{days[d0 + 2].date()} 23:45", d


def cmd_window(args) -> int:
    year = args.year
    g = g11_root(year)
    outs = [g / f"win_{v}" for v in G11.WINDOW_VARIANTS]

    def run() -> dict:
        start, end, dmax = window_days(year)
        lib = Y.build_library_y(year)
        var = G11.factor_variants(year, pool_days())
        if not np.allclose(var["used"]["factor"], lib.factor, rtol=0, atol=1e-12):
            raise SystemExit("STOP: the recomputed factor differs from the library factor")
        rec = {"year": year, "window": [start, end], "day_of_max_loading": dmax, "variants": {}}
        for v in G11.WINDOW_VARIANTS:
            out = g / f"win_{v}"
            out.mkdir(parents=True, exist_ok=True)
            rec["variants"][v] = _simulate(year, dataclasses.replace(lib, factor=var[v]["factor"]), out, start,
                                           end, check=False)
        return rec
    return _stage(year, "window", outs, run)


def cmd_cal2024(args) -> int:
    year = args.year
    out = g11_root(year) / "cal2024"

    def run() -> dict:
        from src.revision import f9_thermal as TH
        from src.data_source import dataset_v2 as V
        out.mkdir(parents=True, exist_ok=True)
        lib = Y.build_library_y(year)
        cal = G11.calendar_2024_on_ring(year)
        own = np.asarray(lib.delhi_type)
        rec = {"year": year, "calendar": "2024 Delhi day types at each day's 2024 month-day position",
               "days_type_differs": int((cal != own).sum()),
               "weekend_days_own": int((own == V.WEEKEND).sum()), "weekend_days_2024_ring": int((cal == V.WEEKEND).sum())}
        rec.update(_simulate(year, dataclasses.replace(lib, delhi_type=cal), out, f"{year}-01-01",
                             f"{year}-12-31 23:45", check=True))
        t0 = time.perf_counter()
        th, arrays = TH.run_year(year, out)
        (out / "thermal").mkdir(exist_ok=True)
        np.savez_compressed(out / "thermal" / "thermal_arrays.npz", **arrays)
        rec["thermal"] = {k: th[k] for k in ("kp_max_at_f_pu", "kp_max_unscaled_pu", "kp_at_f_within_limit")}
        rec["thermal_s"] = round(time.perf_counter() - t0, 1)
        return rec
    return _stage(year, "cal2024", [out / f for f in G11_OUTPUTS], run)


def cmd_run(args) -> int:
    """One heavy-queue job: per year one worker runs window then cal2024 (single-threaded; 3 at once, as F9 load)."""
    LOGS.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, **THREAD_ENV}
    procs = {}
    for y in Y.YEARS:
        steps = [[sys.executable, __file__, s, "--year", str(y)] for s in ("window", "cal2024")]
        code = ("import subprocess, sys\n"
                f"for c in {steps!r}:\n"
                "    r = subprocess.run(c)\n"
                "    if r.returncode: sys.exit(r.returncode)\n")
        log = open(LOGS / f"g11_{y}.txt", "a", encoding="utf-8")
        log.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} g11 window + cal2024 {y}\n")
        log.flush()
        procs[y] = (subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env, stdout=log,
                                     stderr=subprocess.STDOUT), log)
    rc = {}
    for y, (p, log) in procs.items():
        rc[y] = p.wait()
        log.close()
    print(json.dumps(rc))
    if any(rc.values()):
        return 1
    return cmd_analyse(args)


def _frame_k(root: Path, year: int) -> tuple[pd.DatetimeIndex, np.ndarray, pd.DataFrame]:
    from src.analytics import thermal as T
    idx, cur = T.read_dt_currents(Path(root) / "meter_frame_metered.parquet")
    return idx, T.load_factor(cur, T.rated_current()), G11.head_frame(root)


def validate_window(year: int, inp: dict, head: pd.DataFrame, var: dict) -> dict:
    """Proxy (primary loading x r(d)) against the power-flow window with the alternative factor."""
    out = {}
    for v in G11.WINDOW_VARIANTS:
        w = g11_root(year) / f"win_{v}"
        idx, k_w, h_w = _frame_k(w, year)
        pos = np.searchsorted(inp["idx"], idx)
        if not inp["idx"][pos].equals(idx):
            raise SystemExit("STOP: window steps not in the primary year")
        day = pos // 96
        r = (var[v]["factor"] / var["used"]["factor"])[day]
        k_p = inp["k"][pos] * r[:, None, None]
        i_p = head.i_max_a.to_numpy(float)[pos] * r
        big = k_p > 0.1
        out[v] = {"steps": int(len(idx)), "ratio_range": [float(r.min()), float(r.max())],
                  "k_max_window_powerflow": float(k_w.max()), "k_max_window_proxy": float(k_p.max()),
                  "k_max_abs_diff_pu": float(np.abs(k_w - k_p).max()),
                  "k_max_rel_diff_where_k_gt_0_1": float((np.abs(k_w - k_p)[big] / k_w[big]).max()),
                  "head_current_max_rel_diff": float(np.abs(h_w.i_max_a.to_numpy(float) - i_p).max()
                                                     / h_w.i_max_a.max()),
                  "k_unchanged_primary_max": float(inp["k"][pos].max())}
    return out


def cmd_analyse(args) -> int:
    from src.revision import f9_thermal as TH
    t0 = time.perf_counter()
    reads: list = []
    res = {"label": "F9 G11 stress tests (seasonal-factor source, calendar); descriptive; no label read",
           "design": "results/revision/f9/preregistration_amend1.md", "alphas": list(G11.ALPHAS), "years": {}}
    with K.ReadLog(reads):
        pd_days = pool_days()
        pk = pickup_a()
        res["pickup_a"] = pk
        for y in Y.YEARS:
            inp = TH.load_inputs_y(y, year_root(y))
            origins = TH.origins_y(inp, y)
            head = G11.head_frame(year_root(y))
            var = G11.factor_variants(y, pd_days)
            e = G11.pool_month_energy(y, pd_days)
            sel = pd.read_parquet(year_root(y) / "selection_f9.parquet", columns=["date", "factor"]).drop_duplicates("date")
            used = var["used"]["factor"]
            yr = {"factor_check_vs_selection_table_max_abs": float(np.abs(sel.factor.to_numpy(float) - used).max()),
                  "primary": G11.actual_eval(inp, head, origins, pk), "seasonal": {}, "calendar": None}
            for name, v in var.items():
                if name == "used":
                    continue
                f = v["factor"]
                row = {"note": v["note"]}
                if f is not None:
                    r = f / used
                    row.update({"factor_min": float(f.min()), "factor_max": float(f.max()),
                                "energy_ratio": G11.energy_ratio(f, e),
                                "ratio_min": float(r.min()), "ratio_max": float(r.max()),
                                **G11.proxy_eval(inp, head, origins, r, pk)})
                yr["seasonal"][name] = row
            yr["breaking_points_alpha"] = G11.breaking_points(yr["seasonal"])
            yr["window_validation"] = validate_window(y, inp, head, var)
            cal = g11_root(y) / "cal2024"
            if (g11_root(y) / "markers" / "cal2024.done").exists():
                inp_c = TH.load_inputs_y(y, cal)
                rec = json.loads((OUT / str(y) / "g11_cal2024.json").read_text(encoding="utf-8"))
                yr["calendar"] = {"days_type_differs": rec["days_type_differs"],
                                  "weekend_days_own": rec["weekend_days_own"],
                                  "weekend_days_2024_ring": rec["weekend_days_2024_ring"],
                                  "acceptance": rec["acceptance"],
                                  "cal2024": G11.actual_eval(inp_c, G11.head_frame(cal), TH.origins_y(inp_c, y), pk)}
            res["years"][str(y)] = yr
    rr = K.check_reads(reads)
    res["reads"] = {k: rr[k] for k in ("reads", "distinct", "forbidden", "passed")}
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    (OUT / "g11.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(f"[g11] analyse done in {res['elapsed_s']} s; reads passed {rr['passed']}")
    return 0 if rr["passed"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("window", cmd_window), ("cal2024", cmd_cal2024)):
        a = sub.add_parser(name)
        a.add_argument("--year", type=int, required=True, choices=Y.YEARS)
        a.set_defaults(fn=fn)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    sub.add_parser("analyse").set_defaults(fn=cmd_analyse)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
