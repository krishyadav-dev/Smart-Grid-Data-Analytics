"""Paper revision F3: injection 5 (the sealed test) and its engine steps.  No label is read here.

Subcommands (``all`` runs them in order in one heavy-queue slot, each in its own process; a step whose output exists
is skipped by the driver):

- ``inject``: draws injection 5 once, only after the F3 pre-registration is committed and tagged
  (``revision-f3-cp1``); mirrors ``scripts/revision_e3_inject.py`` with :mod:`theft_families_f3` (N1-N4 re-drawn,
  N5 offset, N6 peak-to-off-peak shift) on the NEW streams ``theft.pick/v2_inj5`` and ``theft.attack/v2_inj5``
  (:func:`theft_reinjection.stream_names`), the v2 thief share, onset uniform over 2024.  Label files are moved
  unread to ``results/year_2024_v2_inj5/sealed/`` with SHA-256 in ``results/layer3_v2/ntl_inj5/sealed.json``.
  Nothing about the draw is printed.  No ideal-meter table and no lambda sweep (the balance is not part of F3).
- ``archive``: the Phase 2 head-end path for injection 5 (``scripts/revision_e3_hes_archive.py`` with its paths
  pointed at injection 5; the code path is unchanged) -> ``results/layer3_v2/ntl_inj5/hes_archive/``.
- ``jokar``: the frozen Stage 5 Jokar circular fold, update and static (``scripts/revision_e3_jokar.py`` with its
  paths pointed at injection 5) -> ``results/layer3_v2/ntl_inj5/jokar_test_circular.npz``.
- ``c1``: the frozen Phase 4b C1 through :func:`run_phase4b.engine_scores` -> ``.../c1_scores.npz``.
- ``new``: the three F3 scores (:func:`revision_f3_common.new_scores`) -> ``.../new_scores.npz``.

    python scripts/revision_heavy.py --label f3-inj5 -- python scripts/revision_f3_engines.py all
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import revision_f3_common as C  # noqa: E402

TAG = "v2_inj5"
V2_CACHE = ROOT / "results" / "year_2024_v2"
OUT = ROOT / "results" / "year_2024_v2_inj5"
INJ5 = ROOT / "results" / "layer3_v2" / "ntl_inj5"
RECORD = INJ5 / "sealed.json"
ARCHIVE = INJ5 / "hes_archive"
JOKAR_OUT = INJ5 / "jokar_test_circular.npz"
C1_OUT = INJ5 / "c1_scores.npz"
NEW_OUT = INJ5 / "new_scores.npz"
PREREG = C.F3 / "preregistration.md"
CP1_TAG = "revision-f3-cp1"
SEALED = ("households.parquet", "household_daily.parquet", "household_daily_labels.parquet",
          "reinject_info.json", "family_params.parquet")
USED_STREAM_TAGS = ("", "inj2", "v2", "v2_inj3", "v2_inj4")      # theft streams drawn before F3 (never reused)


def _git(*a) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)


def preregistered() -> tuple[bool, str]:
    """True if tag ``revision-f3-cp1`` exists, is an ancestor of HEAD, and the pre-registration, the family registry,
    the F3 score module and the scoring script are committed unchanged since the tag."""
    if _git("rev-parse", "-q", "--verify", f"refs/tags/{CP1_TAG}").returncode != 0:
        return False, f"tag {CP1_TAG} missing"
    if _git("merge-base", "--is-ancestor", CP1_TAG, "HEAD").returncode != 0:
        return False, f"{CP1_TAG} is not an ancestor of HEAD"
    for f in (PREREG, ROOT / "src/data_source/theft_families_f3.py", ROOT / "src/revision/theft_general.py",
              ROOT / "scripts/revision_f3_score.py", ROOT / "scripts/revision_f3_common.py"):
        rel = f.relative_to(ROOT).as_posix()
        if _git("diff", "--quiet", CP1_TAG, "--", rel).returncode != 0 or \
                _git("diff", "--quiet", "HEAD", "--", rel).returncode != 0:
            return False, f"{rel} differs from {CP1_TAG} or is not committed"
        if _git("ls-files", "--error-unmatch", rel).returncode != 0:
            return False, f"{rel} is not tracked"
    return True, _git("rev-parse", "--short", f"{CP1_TAG}^{{commit}}").stdout.strip()


def cmd_inject(args) -> int:
    import pyarrow.parquet as pq

    from src.data_source import config
    from src.data_source import metering as M
    from src.data_source import simulation_v2 as S2
    from src.data_source import theft_families_f3 as F
    from src.data_source import theft_reinjection as T

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("src.data_source.metering").setLevel(logging.WARNING)
    warnings.simplefilter("ignore", FutureWarning)
    assert "_v2" in str(V2_CACHE) and "_v2" in str(OUT)                  # guardrail G1
    ok, cp1 = preregistered()
    if not ok:
        print(f"STOP: not pre-registered ({cp1}); injection 5 is drawn only after {CP1_TAG}", file=sys.stderr)
        return 1
    if OUT.exists() or RECORD.exists():
        print(f"STOP: injection 5 exists already ({OUT} / {RECORD}); it is drawn once", file=sys.stderr)
        return 1
    pick, attack = T.stream_names(TAG)
    if TAG in USED_STREAM_TAGS:
        raise SystemExit("STOP: stream tag used before")
    t0 = time.perf_counter()
    pop = S2.build_population_v2()
    repro = S2.check_reproduction(pop, V2_CACHE)                     # raises on a mismatch
    draw = F.assign_families(pop.hh, pop.matrix.theft_prevalence, config.rng(pick), config.rng(attack))
    original = M.attack_class
    M.attack_class = lambda a: F.family_class(a) if a in F.FAMILIES else original(a)
    try:
        T.write(pop, draw.theft, OUT, None, TAG, v1_cache=V2_CACHE, write_ami=True, sweep=False)
    finally:
        M.attack_class = original
    draw.params.to_parquet(OUT / "family_params.parquet", index=False)
    sealed = OUT / "sealed"
    sealed.mkdir()
    for f in SEALED:
        (OUT / f).replace(sealed / f)
    pq.write_table(pq.read_table(sealed / "household_daily.parquet", columns=["household", "date", "metered_kwh"]),
                   OUT / "household_daily.parquet", compression="snappy")
    files = {p.relative_to(OUT).as_posix(): T.sha256(p) for p in sorted(OUT.rglob("*")) if p.is_file()}
    rec = {"label": "injection 5 on dataset v2: paper revision F3 sealed test (N1-N4 re-drawn, N5 offset, N6 "
                    "peak-to-off-peak shift), drawn after the F3 pre-registration and sealed before any scoring",
           "drawn": time.strftime("%Y-%m-%dT%H:%M:%S"), "preregistration_commit": cp1, "streams": [pick, attack],
           "families": list(F.FAMILIES), "theft_prevalence_p": pop.matrix.theft_prevalence,
           "households": int(len(pop.hh.hh_id)), "thieves_total": int(draw.theft.thief.sum()),
           "code": "theft_families_f3.assign_families + theft_reinjection.write (v2 cache, sweep=False, no ideal "
                   "meters); population check: simulation_v2.check_reproduction "
                   + ("equal" if repro["equal"] else "FAILED"),
           "out": OUT.relative_to(ROOT).as_posix(), "sealed_files": [f"sealed/{f}" for f in SEALED],
           "engine_files": ["ami/ami_2024-MM.parquet", "household_daily.parquet (household, date, metered_kwh)"],
           "sha256": files,
           "rule": "labels are not read until scripts/revision_f3_score.py open (once; it refuses without the "
                   "pre-registration tag)",
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    C.dump(RECORD, rec)
    print(f"injection 5 written: {len(files)} files, {rec['thieves_total']} thieves (total only), record "
          f"{RECORD.relative_to(ROOT)}, {rec['elapsed_s']} s")
    return 0


def cmd_archive(args) -> int:
    import revision_e3_hes_archive as H
    if not RECORD.exists():
        raise SystemExit("STOP: injection 5 not drawn")
    H.CACHE, H.OUT, H.RECORD = OUT, ARCHIVE, ARCHIVE / "archive.json"
    H.PROGRESS, H.RUN_PREFIX = C.F3 / "progress.json", "revision-f3-inj5"
    rc = H.main(["--months", "2024-01:2024-12"])
    rec = json.loads(H.RECORD.read_text(encoding="utf-8"))
    rec["source"] = ("Phase 2 in-process path (offline_pipeline.OfflineAmi) on dataset v2, injection 5 (revision F3 "
                     "sealed test)")
    rec["code"] = ("scripts/revision_f3_engines.py archive (scripts/revision_e3_hes_archive.py with its paths pointed "
                   "at injection 5; code path unchanged)")
    H.RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rc


def cmd_jokar(args) -> int:
    import revision_e3_jokar as J
    J.INJ4, J.AMI, J.OUT = INJ5, ARCHIVE / "ami", JOKAR_OUT
    J.PARTS, J.RUN = INJ5 / "test_parts_96_circular", INJ5 / "jokar_run.json"
    rc = J.main()
    rec = json.loads(J.RUN.read_text(encoding="utf-8"))
    rec["source"] = "injection 5 (revision F3), scripts/revision_f3_engines.py jokar (revision_e3_jokar.main, paths only)"
    J.RUN.write_text(json.dumps(rec, indent=2, default=float), encoding="utf-8")
    return rc


def cmd_c1(args) -> int:
    import run_phase4b as P
    hh = ARCHIVE / "household_daily.parquet"
    if C1_OUT.exists():
        raise SystemExit(f"{C1_OUT.name} exists (run once)")
    frozen = P.yaml.safe_load(P.FROZEN.read_text(encoding="utf-8"))
    if frozen["configuration"] != "C1__t__whole" or frozen["uses_dt_balance"]:
        raise SystemExit("STOP: the frozen Phase 4b configuration is not C1__t__whole")
    rec = P.engine_scores(hh, C1_OUT, kinds=("C1",), lambdas=(0,))
    rec.update({"source": "injection 5 (revision F3), consumer data from the Phase 2 head-end path "
                          "(results/layer3_v2/ntl_inj5/hes_archive)", "configuration": frozen["configuration"],
                "frozen_sha256": C.sha256(P.FROZEN)})
    C.dump(INJ5 / "c1_run.json", rec)
    return 0


def cmd_new(args) -> int:
    if NEW_OUT.exists():
        raise SystemExit(f"{NEW_OUT.name} exists (run once)")
    rec = C.new_scores(ARCHIVE / "ami", ARCHIVE / "household_daily.parquet", NEW_OUT)
    rec["label"] = "F3 scores on injection 5 (engine inputs only)"
    C.dump(INJ5 / "new_scores_run.json", rec)
    return 0


STEPS = [("inject", RECORD), ("archive", ARCHIVE / "household_daily.parquet"), ("jokar", JOKAR_OUT),
         ("c1", C1_OUT), ("new", NEW_OUT)]


def cmd_all(args) -> int:
    for name, out in STEPS:
        if out.exists():
            print(f"[f3] {name}: output exists, skipped", flush=True)
            continue
        t0 = time.perf_counter()
        print(f"[f3] {name}: start {time.strftime('%H:%M:%S')}", flush=True)
        rc = subprocess.run([sys.executable, str(Path(__file__)), name], cwd=ROOT).returncode
        print(f"[f3] {name}: rc={rc} after {time.perf_counter() - t0:.0f} s", flush=True)
        if rc != 0:
            return rc
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("inject", cmd_inject), ("archive", cmd_archive), ("jokar", cmd_jokar), ("c1", cmd_c1),
                     ("new", cmd_new), ("all", cmd_all)):
        sub.add_parser(name).set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
