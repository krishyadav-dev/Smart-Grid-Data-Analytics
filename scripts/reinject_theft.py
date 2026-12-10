"""Second theft injection (Layer 3 Stage 4 run sheet §2, step A; D1).

Rebuilds the household population as ``run_year.py`` does, draws the theft
again on ``config.rng("theft.pick/<tag>")`` / ``config.rng("theft.attack/<tag>")``
and writes only the theft-dependent files
(:mod:`src.data_source.theft_reinjection`).

- ``--tag inj2``: injection 2; writes ``--out`` (default
  ``results/year_2024_inj2/``) and the ideal-meter household inputs
  (``results/layer3/ntl_inj2/ideal_meter/``); records the theft-independence
  checks in ``results/layer3/ntl_inj2/inputs.json``.
- ``--tag ""``: the v1 stream names; the files must equal the v1 files
  exactly (reproduction check, ``results/layer3/ntl_inj2/reproduction_check.json``);
  exits non-zero if they do not.

PowerShell::

    python scripts/reinject_theft.py --tag '""' --out results/year_2024_repro/
    python scripts/reinject_theft.py --tag inj2 --out results/year_2024_inj2/
    python scripts/reinject_theft.py --dataset v2     # Stage 5.2 reproduction check
    python scripts/reinject_theft.py --dataset v2 --tag v2_inj3 > results/layer3_v2/ntl_inj3/draw.log 2>&1
                                                      # Phase 4b: injection 3, sealed (main_v2_inj3)

``--dataset v2`` (Stage 5.2): rebuilds the v2 population from ``config/dataset_v2.yaml``
(:func:`simulation_v2.build_population_v2`), checks it against the generated year by hash
(household, source, DT, LV phase, thief, attack, onset), redraws the theft on the v2 streams
(``theft.pick/v2``, ``theft.attack/v2``) into ``results/layer3_v2/ntl/reproduction/`` and requires
the theft-dependent files to equal ``results/year_2024_v2/`` exactly
(``results/layer3_v2/ntl/reproduction_check.json``).  Any mismatch is a stop (exit 1).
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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data_source import simulation as S  # noqa: E402
from src.data_source import theft_reinjection as T  # noqa: E402

NTL_INJ2 = ROOT / "results" / "layer3" / "ntl_inj2"
V2_CACHE = ROOT / "results" / "year_2024_v2"
V2_NTL = ROOT / "results" / "layer3_v2" / "ntl"


def main_v2(keep: bool) -> int:
    from src.data_source import simulation_v2 as S2
    t0 = time.perf_counter()
    V2_NTL.mkdir(parents=True, exist_ok=True)
    out = V2_NTL / "reproduction"
    pop = S2.build_population_v2()
    rec = {"dataset": "v2"}
    try:
        rec["population_reproduction"] = S2.check_reproduction(pop, V2_CACHE)
    except ValueError as e:
        rec["population_reproduction"] = {"equal": False, "error": str(e)[:2000]}
    theft = T.redraw(pop, "v2")
    T.write(pop, theft, out, None, "v2", v1_cache=V2_CACHE, write_ami=True, sweep=False)
    files = [T._same_parquet(out / f, V2_CACHE / f) for f in T.THEFT_FILES]
    for f in sorted((V2_CACHE / "ami").glob("ami_*.parquet")):
        files.append(T._same_parquet(out / "ami" / f.name, f))
    rec.update({"streams": list(T.stream_names("v2")), "files": files,
                "all_equal": bool(all(r["frame_equal"] for r in files)),
                "all_sha256_equal": bool(all(r["sha256_equal"] for r in files)),
                "lambda_sweep": "not compared: the v2 year cache has no lambda_sweep/ (run_year_v2 does not write it)",
                "out": str(out.relative_to(ROOT)), "elapsed_s": round(time.perf_counter() - t0, 1)})
    rec["passed"] = bool(rec["all_equal"] and rec["population_reproduction"]["equal"])
    (V2_NTL / "reproduction_check.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in rec.items() if k != "files"}, indent=2))
    if not rec["passed"]:
        print(json.dumps(rec["files"], indent=2), file=sys.stderr)
        print("STOP: the rebuilt v2 population or theft files do not reproduce the generated year", file=sys.stderr)
        return 1
    if not keep:
        shutil.rmtree(out)
    return 0


INJ3_TAG = "v2_inj3"                                     # Phase 4b blind test [our choice of name]
INJ3_OUT = ROOT / "results" / "year_2024_v2_inj3"
INJ3_RECORD = ROOT / "results" / "layer3_v2" / "ntl_inj3" / "sealed.json"
# files of T.write that carry labels: moved to <out>/sealed/ unopened (households.parquet: thief, attack,
# onset; household_daily.parquet: true/reported kWh, attack_active; the labels table; thieves per attack)
INJ3_SEALED = ("households.parquet", "household_daily.parquet", "household_daily_labels.parquet", T.INFO_FILE)


def main_v2_inj3() -> int:
    """Phase 4b, before any development: injection 3 on dataset v2 with new streams (``theft.pick/v2_inj3``,
    ``theft.attack/v2_inj3``) by the existing re-injection code (:func:`theft_reinjection.redraw`, ``write``).

    Engine-facing files in ``results/year_2024_v2_inj3/``: ``ami/`` (the AMI export) and ``household_daily.parquet``
    with ``household, date, metered_kwh`` only.  Every file that carries a label is moved to ``sealed/`` without
    being read, and every file's SHA-256 is recorded in ``results/layer3_v2/ntl_inj3/sealed.json``.  Nothing about
    the draw (thieves, attacks, onsets) is printed or logged: the theft logger is silenced."""
    import pyarrow.parquet as pq
    from src.data_source import simulation_v2 as S2
    logging.getLogger("src.data_source.metering").setLevel(logging.WARNING)   # it logs thieves per attack
    t0 = time.perf_counter()
    if INJ3_OUT.exists() or INJ3_RECORD.exists():
        print(f"STOP: injection 3 exists already ({INJ3_OUT} / {INJ3_RECORD}); it is drawn once", file=sys.stderr)
        return 1
    pop = S2.build_population_v2()
    repro = S2.check_reproduction(pop, V2_CACHE)               # raises on a mismatch (a stop)
    theft = T.redraw(pop, INJ3_TAG)
    T.write(pop, theft, INJ3_OUT, None, INJ3_TAG, v1_cache=V2_CACHE, write_ami=True, sweep=False)
    sealed = INJ3_OUT / "sealed"
    sealed.mkdir()
    for f in INJ3_SEALED:
        (INJ3_OUT / f).replace(sealed / f)
    # the engine-facing household table: the three engine columns of the sealed table, nothing else read
    pq.write_table(pq.read_table(sealed / "household_daily.parquet", columns=["household", "date", "metered_kwh"]),
                   INJ3_OUT / "household_daily.parquet", compression="snappy")
    files = {p.relative_to(INJ3_OUT).as_posix(): T.sha256(p) for p in sorted(INJ3_OUT.rglob("*")) if p.is_file()}
    rec = {"label": "injection 3 on dataset v2: Phase 4b blind test, drawn before any 4b development",
           "drawn": time.strftime("%Y-%m-%dT%H:%M:%S"), "streams": list(T.stream_names(INJ3_TAG)),
           "code": "theft_reinjection.redraw + write (prevalence and h1-h6 unchanged), population check: "
                   "simulation_v2.check_reproduction equal" if repro["equal"] else "population check failed",
           "out": INJ3_OUT.relative_to(ROOT).as_posix(),
           "sealed_files": [f"sealed/{f}" for f in INJ3_SEALED],
           "engine_files": ["ami/ami_2024-MM.parquet", "household_daily.parquet (household, date, metered_kwh)"],
           "sha256": files,
           "rule": "labels are not read until the improved method is frozen and committed (owner brief Phase 4b)",
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    INJ3_RECORD.parent.mkdir(parents=True, exist_ok=True)
    INJ3_RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(f"injection 3 written: {len(files)} files, record {INJ3_RECORD.relative_to(ROOT)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", choices=["v1", "v2"], default="v1")
    ap.add_argument("--tag", default=None, help='stream tag; "" (or \'""\') = the v1 streams (dataset v1 only)')
    ap.add_argument("--out", default=None)
    ap.add_argument("--keep", action="store_true", help="keep the reproduction files after the check")
    args = ap.parse_args(argv)
    if args.dataset == "v2":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        warnings.simplefilter("ignore", FutureWarning)
        if args.tag == INJ3_TAG:
            return main_v2_inj3()
        if args.tag is not None:
            ap.error(f"--dataset v2 takes no --tag or --tag {INJ3_TAG}")
        return main_v2(args.keep)
    if args.tag is None:
        ap.error("--tag is required for dataset v1")
    tag = "" if args.tag in ("", '""', "''") else args.tag
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    t0 = time.perf_counter()
    default = ROOT / "results" / ("year_2024_repro" if not tag else f"year_2024_{tag}")
    out = (Path(args.out) if args.out else default).resolve()
    ideal_out = out / "ideal_meter" if not tag else NTL_INJ2 / "ideal_meter"
    NTL_INJ2.mkdir(parents=True, exist_ok=True)
    pop = S.build_population()
    t_pop = time.perf_counter() - t0
    theft = T.redraw(pop, tag)
    info = T.write(pop, theft, out, ideal_out, tag)
    if not tag:
        rec = T.reproduction_check(out, ideal_out)
        rec.update({"tag": "", "streams": list(T.stream_names("")), "out": str(out.relative_to(ROOT)),
                    "elapsed_s": round(time.perf_counter() - t0, 1)})
        (NTL_INJ2 / "reproduction_check.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in rec.items() if k != "files"}, indent=2))
        if not rec["all_equal"]:
            print(json.dumps(rec["files"], indent=2), file=sys.stderr)
            print("STOP: the v1 stream names do not reproduce the v1 theft-dependent files", file=sys.stderr)
            return 1
        if not args.keep:
            shutil.rmtree(out)
        return 0
    checks = T.theft_independence_checks(pop, theft)
    rec = {"tag": tag, "out": str(out.relative_to(ROOT)),
           "ideal_meter_households": str((ideal_out / "household_daily.parquet").relative_to(ROOT)),
           "theft_independence_checks": checks,
           "time_population_s": round(t_pop, 1), "write_s": info["write_s"],
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    (NTL_INJ2 / "inputs.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(json.dumps(rec, indent=2))
    if not checks["passed"]:
        print("STOP: a reused v1 input is not shown to be theft-independent", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
