"""Paper revision F9: score one F9 load year ONCE (the only F9 code that reads labels), then pool and collect.

    python scripts/revision_f9_score.py score --year 2023      # once per year, after every engine stage is done
    python scripts/revision_f9_score.py pool                   # thermal pooled gate over the scored years (once)
    python scripts/revision_f9_score.py collect                # results/revision/f9/results.json (no new scoring)

``score`` refuses to run unless the pre-registration (results/revision/f9/preregistration.md) is committed unchanged
and tagged ``revision-f9-cp1``, and refuses a second run (``results/revision/f9/<Y>/scored_once.json``).  It writes
``labels_opened.json`` (time, cp1 commit, sha256 of every engine output scored and of this script) BEFORE reading
``results/year_<Y>_f9/sealed/``.  Metrics are the frozen ones (pre-registration section "criteria"):

- faults: the E6a metric set (``src/revision/f9_faults.score_y``: detection, quiet-window alarms, type, zone, zone
  baseline, paired zone - baseline bootstrap) on all 200 faults and 200 quiet windows;
- thermal (per year): event DT-day counts per parameter set and threshold (``f9_thermal.counts``); the forecasters'
  alert metrics are computed only by ``pool`` and only if the pooled gate passes;
- theft: the E3 metric code (``scripts/revision_e3_score.py`` functions, imported; module date constants set to year
  Y): Jokar circular update / static and C1, per attack h1-h6, macro, pooled, all-attacks-one-target AP, 1 % monthly
  inspection, cluster-bootstrap intervals over the 56 source groups; balance bottom-up estimate against the true
  theft energy of every thief (year, July-December, January-June; feeder-day and DT-day bias / MAE).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.revision import f9_years as Y  # noqa: E402

OUT = ROOT / "results" / "revision" / "f9"
PREREG = OUT / "preregistration.md"
CP1_TAG = "revision-f9-cp1"
JOKAR_ATTACKS = ("h1", "h2", "h3", "h4", "h5", "h6")
N_FAULTS, N_QUIET = 200, 200


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=float), encoding="utf-8", newline="\n")


def e3_score_module(year: int):
    """scripts/revision_e3_score.py with its date constants set to year Y (the module file is not edited)."""
    spec = importlib.util.spec_from_file_location(f"revision_e3_score_f9_{year}", ROOT / "scripts" / "revision_e3_score.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.TEST_WINDOW = (pd.Timestamp(f"{year}-07-01"), pd.Timestamp(f"{year}-12-31"))
    m.CUTOFFS = tuple(str(p.end_time.date()) for p in pd.period_range(f"{year}-07", f"{year}-12", freq="M"))
    from src.analytics import evaluate as V
    V.NTL_TUNE = (pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-06-30"))
    V.NTL_TEST = (pd.Timestamp(f"{year}-07-01"), pd.Timestamp(f"{year}-12-31"))
    V.NTL_YEAR = (pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-12-31"))
    V.NTL_WINDOWS = {"jul_dec_test": V.NTL_TEST, "jan_jun_reference": V.NTL_TUNE}
    return m


# --------------------------------------------------------------------------
# Per-part scoring (pure: inputs passed in; also used by the dry run on 2024 reproductions)
# --------------------------------------------------------------------------

def score_faults(year: int, root: Path, labels_path: Path, sim_path: Path) -> dict:
    from src.analytics import evaluate as V
    from src.revision import f9_faults as FF
    with gzip.open(root / "faults" / "bursts.jsonl.gz", "rt", encoding="utf-8") as f:
        docs = [json.loads(line) for line in f]
    sim = pd.read_parquet(sim_path)
    lab = pd.read_parquet(labels_path)
    fault_ids = sorted(int(e) for e in lab.event_id[lab.kind == "fault"])
    quiet_ids = sorted(int(e) for e in lab.event_id[lab.kind == "quiet"])
    sc = FF.score_y(docs, sim, labels_path, fault_ids, quiet_ids, Y.streams(year)["fault_boot"])
    recs = [p for p in (root / "records" / "faults.json", OUT / str(year) / "faults.json") if p.exists()]
    relay_is = json.loads(recs[0].read_text())["relay"]["is_a"] if recs else None
    sc["asserted"] = {"classification_matches_simulated": sc["classification_self_consistency_mismatches"] == 0,
                      "no_3ph_ll_no_trip": sc["simulated_clearing"]["arc_faults_not_cleared"] == 0,
                      "pickup_above_max_prefault_head_current_windows":
                          None if relay_is is None else bool(relay_is > sc["prefault"]["i_head_pre_max_a_windows"])}
    sc["wilson"] = {"detection": V.wilson(sc["detection_k"], len(fault_ids)),
                    "quiet_alarms": sc["detection"]["quiet_windows_with_alarm"],
                    "type": V.wilson(sc["type_k"], len(fault_ids)), "zone": V.wilson(sc["zone_k"], len(fault_ids)),
                    "baseline": V.wilson(sc["baseline_k"], len(fault_ids))}
    return sc


def cluster_counts_y(ids, stream: str, groups: Path, n_boot: int) -> np.ndarray:
    """run_phase4b.cluster_counts with the source groups read from the year's group file (frozen body otherwise;
    the frozen function reads the 2024 v2 selection table)."""
    from src.analytics import evaluate as V
    from src.data_source import config
    src = pd.read_parquet(groups).set_index("household").source_group.reindex(list(ids))
    if src.isna().any():
        raise SystemExit("STOP: a household has no source group")
    codes, uniq = pd.factorize(src)
    rng = config.rng(stream)
    return np.stack([V.cluster_counts(codes, len(uniq), rng) for _ in range(n_boot)])


def score_theft(year: int, jokar_path: Path, c1_path: Path, bal_dir: Path, label_dir: Path,
                boot_stream: str, groups: Path) -> dict:
    m = e3_score_module(year)
    from src.analytics import evaluate as V
    labels = V.load_household_labels(label_dir)
    ju = m.Jokar(jokar_path, "update")
    dets = {"jokar_update": ju, "c1": m.C1(c1_path, ju.ids)}
    try:
        dets["jokar_static"] = m.Jokar(jokar_path, "static")
    except KeyError:
        pass
    ids = ju.ids
    if any(d.ids != ids for d in dets.values()):
        raise SystemExit("STOP: detector household orders differ")
    if not set(ids) <= set(labels.index):
        raise SystemExit("STOP: scored households missing from the labels")
    counts = cluster_counts_y(ids, boot_stream, groups, m.N_BOOT)
    honest = ~labels.reindex(ids).thief.astype(bool).to_numpy()
    res = {"detectors": {}, "thieves_per_attack": {k: int(v) for k, v in
                                                   labels[labels.thief.astype(bool)].attack.value_counts().sort_index().items()}}
    for name, det in dets.items():
        r = m.detector_metrics(det, labels, JOKAR_ATTACKS, counts if name != "jokar_static" else None)
        if isinstance(det, m.Jokar):
            r["honest_day_flag_rate_b"] = det.honest_day_rate_b(honest)
        res["detectors"][name] = m._strip(r)
    fd = pd.read_parquet(bal_dir / "feeder_day_real.parquet")
    dtd = pd.read_parquet(bal_dir / "dt_ntl_lambda0_real.parquet")
    for f in (fd, dtd):
        f.index = pd.DatetimeIndex(f.index)
    truth = m.theft_truth_all(label_dir)
    res["balance"] = m.balance_scores({"bottom_up_primary": fd.bottom_up, "un_netted_C": fd.C},
                                      {"netted_lambda_0": dtd}, truth)
    res["interval"] = (f"cluster bootstrap over the 56 source groups, {m.N_BOOT} resamples, stream {boot_stream}, "
                       "percentile 2.5-97.5; Wilson for proportions")
    return res


def score_thermal_counts(arrays_path: Path) -> dict:
    from src.revision import f9_thermal as TH
    z = dict(np.load(arrays_path))
    return TH.counts(z)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def _committed(path: Path) -> bool:
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", str(path)], cwd=ROOT, capture_output=True)
    clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(path)], cwd=ROOT)
    return tracked.returncode == 0 and clean.returncode == 0


def cp1_commit() -> str:
    c = _git("rev-list", "-n", "1", CP1_TAG)
    if not c:
        raise SystemExit(f"STOP: tag {CP1_TAG} missing (pre-register before scoring)")
    if _git("diff", "--name-only", CP1_TAG, "HEAD", "--", str(PREREG.relative_to(ROOT))):
        raise SystemExit("STOP: the pre-registration changed after cp1")
    return c


def cmd_score(args) -> int:
    year = args.year
    root = ROOT / "results" / f"year_{year}_f9"
    rev = OUT / str(year)
    for p in (Path(__file__), PREREG):
        if not _committed(p):
            raise SystemExit(f"STOP: {p.relative_to(ROOT)} is not committed as it is")
    commit = cp1_commit()
    once = rev / "scored_once.json"
    if once.exists():
        raise SystemExit(f"STOP: {year} was already scored once")
    need = {"faults": root / "faults" / "bursts.jsonl.gz", "thermal": root / "thermal" / "thermal_arrays.npz",
            "c1": root / "theft" / "c1_scores.npz", "jokar": root / "theft" / "jokar_test_circular.npz",
            "balance": root / "theft" / "balance" / "feeder_day_real.parquet"}
    have = {k: p for k, p in need.items() if p.exists()}
    missing = sorted(set(need) - set(have))
    if missing and not args.allow_missing:
        raise SystemExit(f"STOP: engine outputs missing for {year}: {missing}")
    _write(rev / "labels_opened.json", {"opened": time.strftime("%Y-%m-%d %H:%M:%S"), "cp1_commit": commit,
                                        "head": _git("rev-parse", "HEAD"), "scorer_sha256": sha256(Path(__file__)),
                                        "inputs_sha256": {k: sha256(p) for k, p in have.items()},
                                        "missing_parts": missing})
    t0 = time.perf_counter()
    sealed = root / "sealed"
    res = {"year": year, "label": "F9 load year scored once after the cp1 pre-registration", "parts": {}}
    if "faults" in have:
        res["parts"]["faults"] = score_faults(year, root, sealed / "fault_events.parquet", sealed / "fault_sim.parquet")
    if "thermal" in have:
        res["parts"]["thermal_counts"] = score_thermal_counts(have["thermal"])
    if {"c1", "jokar", "balance"} <= set(have):
        res["parts"]["theft"] = score_theft(year, have["jokar"], have["c1"], root / "theft" / "balance", sealed,
                                            Y.streams(year)["theft_boot"], root / "theft" / "source_groups.parquet")
    acc = json.loads((root / "acceptance.json").read_text(encoding="utf-8"))
    res["layer1_acceptance"] = {"passed": acc["passed"], "energy_identity_passed": acc["energy_identity"]["passed"],
                                "passed_with_energy_identity": acc["passed_with_energy_identity"]}
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    _write(rev / "scored.json", res)
    _write(once, {"scored": time.strftime("%Y-%m-%d %H:%M:%S"), "cp1_commit": commit, "parts": sorted(res["parts"]),
                  "missing_parts": missing, "scored_sha256": sha256(rev / "scored.json")})
    print(json.dumps({"year": year, "parts": sorted(res["parts"]), "missing": missing}, indent=1))
    return 0


def cmd_pool(args) -> int:
    """Thermal: pooled counts over the scored F9 years; alert metrics once iff the pooled gate passes."""
    from src.analytics import evaluate as V
    from src.analytics import thermal as T
    from src.revision import f9_thermal as TH
    once = OUT / "thermal_pool_once.json"
    if once.exists():
        raise SystemExit("STOP: the thermal pool was already computed once")
    commit = cp1_commit()
    years = [y for y in Y.YEARS if (OUT / str(y) / "scored_once.json").exists()
             and (ROOT / "results" / f"year_{y}_f9" / "thermal" / "thermal_arrays.npz").exists()]
    arr = {y: dict(np.load(ROOT / "results" / f"year_{y}_f9" / "thermal" / "thermal_arrays.npz")) for y in years}
    per = {y: TH.counts(a) for y, a in arr.items()}
    pooled = {ps: {str(int(t)): {k: sum(per[y][ps][str(int(t))][k] for y in years)
                                 for k in ("test_origins", "test_origins_carryover_first_15min",
                                           "test_origins_start_after_15min", "year_without_warmup")}
                   for t in T.THRESHOLDS_C} for ps in T.PARAM_SETS}
    n_main = pooled["main"]["98"]["test_origins"]
    out = {"years": years, "cp1_commit": commit, "per_year": per, "pooled": pooled,
           "gate": {"rule": f"pooled main-set 98 degC test-origin event DT-days >= {TH.EVENT_GATE}",
                    "pooled_main_98": n_main, "passed": bool(n_main >= TH.EVENT_GATE)},
           "scoring": None}
    if n_main >= TH.EVENT_GATE:
        sc = {}
        for ps in T.PARAM_SETS:
            sc[ps] = {}
            for thr in T.THRESHOLDS_C:
                ref = np.concatenate([arr[y][f"ref__{ps}__{int(thr)}"] for y in years])
                sc[ps][str(int(thr))] = {}
                for name in TH.FORECASTERS:
                    fc = np.concatenate([arr[y][f"fc__{name}__{ps}__{int(thr)}"] for y in years])
                    keep = ~(ref < TH.CARRYOVER_CUT_MIN)
                    sc[ps][str(int(thr))][name] = {
                        "original": V.event_metrics(fc, ref),
                        "carryover_fix": V.event_metrics(np.where(keep, fc, np.nan), np.where(keep, ref, np.nan))}
        out["scoring"] = sc
    _write(OUT / "thermal_pool.json", out)
    _write(once, {"done": time.strftime("%Y-%m-%d %H:%M:%S"), "cp1_commit": commit, "years": years,
                  "gate_passed": out["gate"]["passed"]})
    print(json.dumps(out["gate"], indent=1))
    return 0


def _get(d, path: str):
    for k in path.split("."):
        d = d[k]
    return d


def references_2024() -> dict:
    """The 2024 results of record for the reading rule (pre-registration section 4), read from their files."""
    from src.analytics import evaluate as V
    e6 = json.loads((ROOT / "results" / "revision" / "e6" / "results.json").read_text(encoding="utf-8"))
    base = next(v for v in e6["variants"] if v["variant"] == "base")
    e2 = json.loads((ROOT / "results" / "revision" / "e2" / "part3_events.json").read_text(encoding="utf-8"))
    reh = json.loads((ROOT / "results" / "revision" / "e3" / "rehearsal_dev.json").read_text(encoding="utf-8"))
    w = lambda k: {"point": k / 100, "ci95": [V.wilson(k, 100)["lo"], V.wilson(k, 100)["hi"]]}  # noqa: E731
    return {
        "fault_detection": {**w(base["detection_k"]), "source": "results/revision/e6/results.json variants[base].detection_k"},
        "fault_quiet_alarms": {**w(base["quiet_alarm_k"]), "source": "results/revision/e6/results.json variants[base].quiet_alarm_k"},
        "fault_type": {**w(base["type_k"]), "source": "results/revision/e6/results.json variants[base].type_k"},
        "fault_zone": {**w(base["zone_k"]), "source": "results/revision/e6/results.json variants[base].zone_k"},
        "fault_zone_minus_baseline": {"point": base["zone_minus_baseline"],
                                      "ci95": [x for x in next(v for v in e6["variants"] if v["variant"] == "base")
                                               .get("zone_minus_baseline_ci95", [None, None])],
                                      "source": "results/revision/e6/results.json variants[base].zone_minus_baseline(_ci95)"},
        "thermal_main_98": {"count": e2["sets"]["main"]["98"]["test_origins"],
                            "source": "results/revision/e2/part3_events.json sets.main.98.test_origins"},
        "thermal_table_e1_98": {"count": e2["sets"]["table_e1"]["98"]["test_origins"],
                                "source": "results/revision/e2/part3_events.json sets.table_e1.98.test_origins"},
        "jokar_update_macro_ap": {"point": reh["detectors"]["jokar_update"]["macro"]["average_precision"],
                                  "ci95": reh["detectors"]["jokar_update"]["ci95"]["macro_average_precision"],
                                  "source": "results/revision/e3/rehearsal_dev.json detectors.jokar_update"},
        "c1_macro_ap": {"point": reh["detectors"]["c1"]["macro"]["average_precision"],
                        "ci95": reh["detectors"]["c1"]["ci95"]["macro_average_precision"],
                        "source": "results/revision/e3/rehearsal_dev.json detectors.c1"},
        "balance_annual_error_pct": {"point": reh["balance_dev"]["annual_mwh"]["year"]["bottom_up_primary"]["error_pct"],
                                     "source": "results/revision/e3/rehearsal_dev.json balance_dev.annual_mwh.year."
                                               "bottom_up_primary.error_pct"}}


def _reading(point, ref: dict) -> Optional[str]:
    if point is None or not ref.get("ci95") or None in ref["ci95"]:
        return None
    lo, hi = ref["ci95"]
    return "consistent with 2024" if lo <= point <= hi else ("differs from 2024 (above)" if point > hi
                                                              else "differs from 2024 (below)")


def criteria_year(sc: dict) -> dict:
    """Pre-registered verdicts of one scored year (section 4)."""
    out = {"L_layer1_acceptance": {"pass": bool(sc["layer1_acceptance"]["passed_with_energy_identity"])}}
    f = sc["parts"].get("faults")
    if f:
        nf, nq = f["events"]["faults"], f["events"]["quiet"]
        p1 = f["zone_engine_minus_baseline"]["mcnemar_one_sided_p_engine_better"]
        out["F1_detection"] = {"k": f["detection_k"], "n": nf, "pass": f["detection_k"] == nf}
        out["F2_quiet"] = {"k": f["detection"]["quiet_windows_with_alarm"]["k"], "n": nq,
                           "false_positives": f["detection"]["false_positives"],
                           "pass": f["detection"]["quiet_windows_with_alarm"]["k"] == 0
                           and f["detection"]["false_positives"] == 0}
        out["F3_zone_vs_baseline"] = {"zone_k": f["zone_k"], "baseline_k": f["baseline_k"], "p_one_sided": p1,
                                      "pass": f["zone_k"] > f["baseline_k"] and p1 < 0.05}
        out["F4_type"] = {"k": f["type_k"], "n": nf, "pass": f["type_k"] >= 0.81 * nf}
        out["F5_late_or_untyped"] = {"n": f["late_or_untyped"]["n"], "limit": int(0.01 * nf),
                                     "pass": f["late_or_untyped"]["n"] <= int(0.01 * nf)}
        out["faults_verdict"] = "PASS" if all(out[k]["pass"] for k in ("F1_detection", "F2_quiet", "F3_zone_vs_baseline",
                                                                        "F4_type", "F5_late_or_untyped")) else "FAIL"
    t = sc["parts"].get("theft")
    if t:
        err = t["balance"]["annual_mwh"]["year"]["bottom_up_primary"]["error_pct"]
        mae = t["balance"]["dt_day"]["jul_dec_test"]["netted_lambda_0"]["all_dt_days"]["mae_kwh"]
        out["B1_annual_error"] = {"error_pct": err, "band": [-1.8177563769145841, 4.314081572867467],
                                  "pass": -1.8177563769145841 <= err <= 4.314081572867467}
        out["B2_dt_day_mae"] = {"mae_kwh": mae, "max_kwh": 9.856782434565048, "pass": mae <= 9.856782434565048}
    return out


def cmd_collect(args) -> int:
    """results/revision/f9/results.json from the scored files (no label is read)."""
    ref = references_2024()
    res = {"label": "F9 load years: per-year verdicts (pre-registered) and readings against 2024", "references_2024": ref,
           "years": {}, "independence_note": "same feeder, 5,824 households, placement, meters and 56 eMARC source "
                                              "households (2018-Feb 2020 days) in every year; new per year: weather, "
                                              "calendar, seasonal factor, day selection, theft draw, fault draw"}
    for y in Y.YEARS:
        p = OUT / str(y) / "scored.json"
        if not p.exists():
            res["years"][str(y)] = {"status": "not scored"}
            continue
        sc = json.loads(p.read_text(encoding="utf-8"))
        row = {"criteria": criteria_year(sc), "readings": {}}
        f = sc["parts"].get("faults")
        if f:
            n = f["events"]["faults"]
            for key, k in (("fault_detection", f["detection_k"]), ("fault_type", f["type_k"]), ("fault_zone", f["zone_k"])):
                row["readings"][key] = {"point": k / n, "reading": _reading(k / n, ref[key])}
            q = f["detection"]["quiet_windows_with_alarm"]
            row["readings"]["fault_quiet_alarms"] = {"point": q["p"], "reading": _reading(q["p"], ref["fault_quiet_alarms"])}
            zb = f["zone_engine_minus_baseline"]["point"]
            row["readings"]["fault_zone_minus_baseline"] = {"point": zb, "ci95": f["zone_engine_minus_baseline"]["ci95"],
                                                           "reading": _reading(zb, ref["fault_zone_minus_baseline"])}
        tc = sc["parts"].get("thermal_counts")
        if tc:
            row["readings"]["thermal_main_98"] = {"count": tc["main"]["98"]["test_origins"],
                                                  "count_2024": ref["thermal_main_98"]["count"]}
            row["readings"]["thermal_table_e1_98"] = {"count": tc["table_e1"]["98"]["test_origins"],
                                                      "count_2024": ref["thermal_table_e1_98"]["count"]}
        t = sc["parts"].get("theft")
        if t:
            for key, det in (("jokar_update_macro_ap", "jokar_update"), ("c1_macro_ap", "c1")):
                d = t["detectors"][det]
                row["readings"][key] = {"point": d["macro"]["average_precision"],
                                        "ci95": d.get("ci95", {}).get("macro_average_precision"),
                                        "reading": _reading(d["macro"]["average_precision"], ref[key])}
            row["readings"]["balance_annual_error_pct"] = {
                "point": t["balance"]["annual_mwh"]["year"]["bottom_up_primary"]["error_pct"],
                "point_2024": ref["balance_annual_error_pct"]["point"]}
        res["years"][str(y)] = row
    pool = OUT / "thermal_pool.json"
    if pool.exists():
        tp = json.loads(pool.read_text(encoding="utf-8"))
        res["thermal_pool"] = {"gate": tp["gate"], "years": tp["years"], "scored": tp["scoring"] is not None}
    scored = [y for y in Y.YEARS if "criteria" in res["years"][str(y)]]
    res["holds_in_each_simulated_year"] = {
        k: all(res["years"][str(y)]["criteria"].get(k, {}).get("pass", False) for y in scored) if len(scored) == 3 else None
        for k in ("L_layer1_acceptance", "F1_detection", "F2_quiet", "F3_zone_vs_baseline", "F4_type",
                  "F5_late_or_untyped", "B1_annual_error", "B2_dt_day_mae")}
    res["note_2024"] = "the 'holds in each' keys cover the three F9 years; 2024 passed these criteria in its own results " \
                       "of record (E6a base, Stage 5 / F2), cited in references_2024"
    _write(OUT / "results.json", res)
    print(json.dumps(res["holds_in_each_simulated_year"], indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    s.add_argument("--year", type=int, required=True, choices=list(Y.YEARS))
    s.add_argument("--allow-missing", action="store_true",
                   help="score the parts that exist (pre-registered stop rule: a part not finished by the time "
                        "limit is reported as not run)")
    s.set_defaults(fn=cmd_score)
    sub.add_parser("pool").set_defaults(fn=cmd_pool)
    sub.add_parser("collect").set_defaults(fn=cmd_collect)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
