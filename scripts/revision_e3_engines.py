"""Paper revision E3, step 4: the light engine steps on injection 4 (no labels are read).

- ``c1``: the frozen Phase 4b method C1 (``config/layer3_ntl_4b_frozen.yaml``, C1__t__whole) through
  :func:`run_phase4b.engine_scores` with the injection 4 head-end archive and a new output path
  (kinds C1 only; lambda_true 0, since C1 does not read the DT balance).  ``run_phase4b.py``,
  ``ntl_step.py`` and ``evaluate.py`` are imported, not edited.
  -> ``results/layer3_v2/ntl_inj4/c1_scores.npz`` (+ ``c1_run.json``)
- ``balance``: :func:`ntl_engine.balance_estimates` (pure) on the v2 meter frames, injection 4's
  head-end household daily energies, the head-end roster as the consumer index and the v2 L^_tech,
  with the Stage 4/5 primary choices (bottom-up feeder estimate at lambda_assumed = 0, neighbour-ratio
  offline estimate); the same on the ideal meters (v2 ideal-meter frame and L^_tech, injection 4's
  ideal-meter household table built at the draw).  A freshly built ``dt_ntl_lambda0`` table is written
  beside them.  -> ``results/revision/e3/balance/`` (day tables + ``balance_run.json``)

    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_e3_engines.py c1
    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_e3_engines.py balance
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pandas as pd  # noqa: E402

INJ4 = ROOT / "results" / "layer3_v2" / "ntl_inj4"
HH = INJ4 / "hes_archive" / "household_daily.parquet"
C1_OUT = INJ4 / "c1_scores.npz"
NTL_V2 = ROOT / "results" / "layer3_v2" / "ntl"
FRAME = ROOT / "results" / "year_2024_v2" / "meter_frame_metered.parquet"
IDEAL_FRAME = NTL_V2 / "ideal_meter" / "meter_frame_metered.parquet"
LTECH = NTL_V2 / "ltech_real.parquet"
LTECH_IDEAL = NTL_V2 / "ltech_ideal.parquet"
IDEAL_HH = ROOT / "results" / "revision" / "e3" / "ideal_meter" / "household_daily.parquet"
ROSTER = ROOT / "config" / "consumer_roster_v2.csv"
BAL = ROOT / "results" / "revision" / "e3" / "balance"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _g1(*paths) -> None:
    for p in paths:
        s = Path(p).as_posix()
        assert "_v2" in s or "/revision/" in s or s.endswith("consumer_roster_v2.csv"), p   # guardrail G1


def cmd_c1(args) -> int:
    import run_phase4b as P
    _g1(HH, C1_OUT)
    if C1_OUT.exists():
        raise SystemExit(f"{C1_OUT.name} exists (run once)")
    frozen = P.yaml.safe_load(P.FROZEN.read_text(encoding="utf-8"))
    if frozen["configuration"] != "C1__t__whole" or frozen["uses_dt_balance"]:
        raise SystemExit("STOP: the frozen Phase 4b configuration is not C1__t__whole")
    rec = P.engine_scores(HH, C1_OUT, kinds=("C1",), lambdas=(0,))
    rec.update({"source": "injection 4 (revision E3), consumer data from the Phase 2 head-end path "
                          "(results/layer3_v2/ntl_inj4/hes_archive)", "configuration": frozen["configuration"],
                "frozen_sha256": sha256(P.FROZEN)})
    (INJ4 / "c1_run.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    print(json.dumps(rec, indent=2))
    return 0


def cmd_balance(args) -> int:
    from src.analytics import ntl_engine as N
    _g1(FRAME, IDEAL_FRAME, LTECH, LTECH_IDEAL, HH, IDEAL_HH, BAL)
    if (BAL / "balance_run.json").exists():
        raise SystemExit("the injection 4 balance estimates exist (run once)")
    t0 = time.perf_counter()
    BAL.mkdir(parents=True, exist_ok=True)
    idx = N.read_roster_index(ROSTER)
    out = {}
    for name, frame, hh, lt in (("real", FRAME, HH, LTECH), ("ideal", IDEAL_FRAME, IDEAL_HH, LTECH_IDEAL)):
        est = N.balance_estimates(N.read_meter_frame(frame), N.read_household_daily(hh).reindex(idx.index),
                                  idx, pd.read_parquet(lt), lambdas_assumed=(0.0,), offline="neighbour")
        pd.DataFrame({"A": est["A"], "C": est["C"], "billed": est["billed"], "ltech": est["ltech_day"].ltech_kw,
                      "eoff": est["eoff_day"], "head_corrected": est["head_corrected_day"],
                      "ntl_feeder": est["ntl_feeder"], "ntl_feeder_corrected": est["ntl_feeder_corrected"],
                      "bottom_up": est["bottom_up"]}).to_parquet(BAL / f"feeder_day_{name}.parquet")
        est["ntl_dt"][0.0].to_parquet(BAL / f"dt_ntl_lambda0_{name}.parquet")
        est["B"].to_parquet(BAL / f"dt_un_netted_B_{name}.parquet")
        out[name] = {"inputs": {"frame": frame.relative_to(ROOT).as_posix(), "household_daily":
                                hh.relative_to(ROOT).as_posix(), "household_daily_sha256": sha256(hh),
                                "ltech": lt.relative_to(ROOT).as_posix()},
                     "g_hat": est["g_hat"], "offline_rule_counts": est["eoff_info"]["rule_counts"],
                     "head_mwh_year": float(est["head_day"].sum() / 1e3)}
    rec = {"label": "balance engine on injection 4 (revision E3); engine inputs only, no labels",
           "primary": "bottom-up sum_DT (B_DT - E^_offline,DT) at lambda_assumed = 0 (A2), offline estimate = "
                      "neighbour ratio (A3); consumer index = head-end roster (Phase 4a)",
           "runs": out, "files": sorted(p.name for p in BAL.glob("*.parquet")),
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    (BAL / "balance_run.json").write_text(json.dumps(rec, indent=2, default=float), encoding="utf-8")
    print(json.dumps(rec, indent=2, default=float))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("c1").set_defaults(fn=cmd_c1)
    sub.add_parser("balance").set_defaults(fn=cmd_balance)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
