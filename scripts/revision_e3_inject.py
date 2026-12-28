"""Paper revision E3, step 1: injection 4 (theft families N1-N4) on dataset v2, sealed.

Mirrors ``scripts/reinject_theft.py`` ``main_v2_inj3`` with the new families
(:mod:`src.data_source.theft_families`) instead of Jokar h1-h6:

- population: :func:`simulation_v2.build_population_v2`, checked against the generated v2 year by
  hash (:func:`simulation_v2.check_reproduction`; a mismatch is a stop);
- draw: :func:`theft_families.assign_families` on the streams ``theft.pick/v2_inj4`` and
  ``theft.attack/v2_inj4`` (:func:`theft_reinjection.stream_names`), prevalence p of dataset v2
  (497 thieves of 5,824), kinds uniform over N1-N4, onset uniform over the year;
- files: :func:`theft_reinjection.write` with the v2 base cache and ``sweep=False`` into
  ``results/year_2024_v2_inj4``; the ideal-meter household table (every gain 1.0, engine columns
  only) into ``results/revision/e3/ideal_meter``.

Every file that carries a label is moved to ``results/year_2024_v2_inj4/sealed/`` without being
read (plus ``family_params.parquet``, the drawn parameters per thief); the engine-facing
``household_daily.parquet`` keeps ``household, date, metered_kwh`` only.  SHA-256 of every file
goes to ``results/layer3_v2/ntl_inj4/sealed.json``.  Nothing about the draw is printed.

``metering.ground_truth`` labels each thief with ``theft_injector.attack_class``, which knows only
h1-h6; for this run only, the name is pointed at :func:`theft_families.family_class` (h1-h6 still go
to the original function).  No frozen file is edited.

    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_e3_inject.py
"""

from __future__ import annotations

import json
import logging
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TAG = "v2_inj4"
V2_CACHE = ROOT / "results" / "year_2024_v2"
OUT = ROOT / "results" / "year_2024_v2_inj4"
RECORD = ROOT / "results" / "layer3_v2" / "ntl_inj4" / "sealed.json"
IDEAL_OUT = ROOT / "results" / "revision" / "e3" / "ideal_meter"
SEALED = ("households.parquet", "household_daily.parquet", "household_daily_labels.parquet",
          "reinject_info.json", "family_params.parquet")


def main() -> int:
    import pyarrow.parquet as pq

    from src.data_source import config
    from src.data_source import metering as M
    from src.data_source import simulation_v2 as S2
    from src.data_source import theft_families as F
    from src.data_source import theft_reinjection as T

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("src.data_source.metering").setLevel(logging.WARNING)
    warnings.simplefilter("ignore", FutureWarning)
    assert "_v2" in str(V2_CACHE) and "_v2" in str(OUT)                  # guardrail G1
    t0 = time.perf_counter()
    if OUT.exists() or RECORD.exists():
        print(f"STOP: injection 4 exists already ({OUT} / {RECORD}); it is drawn once", file=sys.stderr)
        return 1
    pop = S2.build_population_v2()
    repro = S2.check_reproduction(pop, V2_CACHE)                     # raises on a mismatch
    pick, attack = T.stream_names(TAG)
    draw = F.assign_families(pop.hh, pop.matrix.theft_prevalence, config.rng(pick), config.rng(attack))
    original = M.attack_class
    M.attack_class = lambda a: F.family_class(a) if a in F.FAMILIES else original(a)
    try:
        T.write(pop, draw.theft, OUT, IDEAL_OUT, TAG, v1_cache=V2_CACHE, write_ami=True, sweep=False)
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
    ideal = IDEAL_OUT / "household_daily.parquet"
    rec = {"label": "injection 4 on dataset v2: paper revision E3 (theft families N1-N4), drawn and sealed before "
                    "any scoring",
           "drawn": time.strftime("%Y-%m-%dT%H:%M:%S"), "streams": [pick, attack],
           "families": list(F.FAMILIES), "theft_prevalence_p": pop.matrix.theft_prevalence,
           "households": int(len(pop.hh.hh_id)), "thieves_total": int(draw.theft.thief.sum()),
           "code": "theft_families.assign_families + theft_reinjection.write (v2 cache, sweep=False); population "
                   "check: simulation_v2.check_reproduction " + ("equal" if repro["equal"] else "FAILED"),
           "out": OUT.relative_to(ROOT).as_posix(),
           "sealed_files": [f"sealed/{f}" for f in SEALED],
           "engine_files": ["ami/ami_2024-MM.parquet", "household_daily.parquet (household, date, metered_kwh)"],
           "ideal_meter_household_daily": {"file": ideal.relative_to(ROOT).as_posix(), "sha256": T.sha256(ideal),
                                           "columns": pq.read_schema(ideal).names},
           "sha256": files,
           "rule": "labels are not read until the E3 design, scoring code and pre-registration are committed; "
                   "opened once (scripts/revision_e3_score.py open)",
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    RECORD.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(f"injection 4 written: {len(files)} files, {rec['thieves_total']} thieves (total only), record "
          f"{RECORD.relative_to(ROOT)}, {rec['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
