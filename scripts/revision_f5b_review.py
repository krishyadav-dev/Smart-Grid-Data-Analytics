"""F5b, after the independent review (29 Dec 2026), after results.  No sealed data are re-scored for a
verdict; nothing pre-registered is changed.  Three commands, all light (no thermal run):

    python scripts/revision_f5b_review.py export   # daycross_<year>.npz -> committed daycross_sparse.json
    python scripts/revision_f5b_review.py verify   # rebuild the scoring arrays from daycross_sparse.json ONLY,
                                                   # recompute part2_scores.json `sets` and compare (equality check)
    python scripts/revision_f5b_review.py audit    # review_audit.json (findings 1-3) and results.json (collect + review)

Finding 1 (major): the sample size N = 23 of the new sealed set was fixed from the per-year counts of the
round-1 SEALED years 2015-2023 (design_years.json), which the round-2 rules allow for understanding the failure
but not for setting a sample size.  The audit records this, the pass probability the design itself gave
(so P1/P2 passed by construction), and which results stay informative.
Finding 2 (minor): two text fields of the frozen preregistration.json copy round-1 wording (2015-2023, "nine
years"); the audit records the erratum and checks that code and outputs pool over 1992-2014 only.
Finding 3 (minor): the per-DT-day arrays behind every score were only in git-ignored npz files; `export` writes
them losslessly to a committed JSON, and `verify` shows the committed scores follow from the committed JSON.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = ROOT / "results" / "revision" / "f5b"
SPARSE = OUT / "daycross_sparse.json"
VERIFY = OUT / "review_rescore_check.json"
AUDIT = OUT / "review_audit.json"
RESULTS = OUT / "results.json"
ROUND1_SEALED_YEARS = tuple(range(2015, 2024))


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def f5b_module():
    return _load("revision_f5b_thermal_years_review", ROOT / "scripts" / "revision_f5b_thermal_years.py")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8", newline="\n")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT)).replace("\\", "/")


# ---------------------------------------------------------------------------------------------
# Sparse, lossless text form of the [origin, DT] first-crossing arrays (NaN = no crossing)
# ---------------------------------------------------------------------------------------------

def to_sparse(a: np.ndarray) -> list[list]:
    """[[row, col, value], ...] for the finite entries, row-major order.  float repr round-trips exactly."""
    r, c = np.nonzero(np.isfinite(a))
    return [[int(i), int(j), float(a[i, j])] for i, j in zip(r, c)]


def from_sparse(entries: list[list], shape) -> np.ndarray:
    a = np.full(tuple(shape), np.nan)
    for i, j, v in entries:
        a[i, j] = v
    return a


def arrays_equal(a: np.ndarray, b: np.ndarray) -> bool:
    return a.shape == b.shape and bool(np.array_equal(a, b, equal_nan=True))


def load_sparse(path: Path = SPARSE) -> tuple[dict, np.ndarray, dict]:
    """(meta, origins, {year: {key: array}}) from the committed JSON."""
    d = _read(path)
    shape = d["meta"]["shape"]
    years = {y: {k: from_sparse(v, shape) for k, v in arrs.items()} for y, arrs in d["years"].items()}
    return d["meta"], np.asarray(d["meta"]["origins"], dtype=np.int64), years


def cmd_export(args) -> int:
    pre = _read(OUT / "preregistration.json")
    years = [str(y) for y in pre["sealed_set"]["weather_years"]]
    meta = {"label": "lossless text copy of results/revision/f5b/daycross_<year>.npz (written by the scored-once "
                     "`run`, git-ignored); written after results by scripts/revision_f5b_review.py export",
            "value": "first crossing of the threshold, minutes after 00:00 of the origin day, per [origin row, DT "
                     "column]; entries not listed are NaN (no crossing). Keys: ref_<set>_<thr> = reference run; "
                     "fc_<model>_<set>_<thr> = forecast-driven run",
            "rows_are": "the 244 test origins (day indices of the 2024 load calendar), in `origins` order",
            "source_npz": {}}
    out_years, origins0, shape0 = {}, None, None
    for y in years:
        p = OUT / f"daycross_{y}.npz"
        z = np.load(p)
        if origins0 is None:
            origins0 = z["origins"]
        assert np.array_equal(z["origins"], origins0)
        keys = sorted(k for k in z.files if k != "origins")
        for k in keys:
            shape0 = shape0 or list(z[k].shape)
            assert list(z[k].shape) == shape0
        out_years[y] = {k: to_sparse(z[k]) for k in keys}
        meta["source_npz"][y] = {"file": _rel(p), "sha256": _sha(p), "arrays": len(keys)}
    meta["origins"] = [int(v) for v in origins0]
    meta["shape"] = shape0
    meta["finite_entries"] = sum(len(v) for arrs in out_years.values() for v in arrs.values())
    # one line per year keeps the file diffable and small
    lines = ["{", '"meta": ' + json.dumps(meta, indent=1) + ",", '"years": {']
    for i, y in enumerate(years):
        lines.append(json.dumps(y) + ": " + json.dumps(out_years[y], separators=(",", ":"))
                     + ("," if i < len(years) - 1 else ""))
    lines += ["}", "}"]
    SPARSE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    # round-trip check against the npz
    _, o2, back = load_sparse()
    ok = bool(np.array_equal(o2, origins0)) and all(
        arrays_equal(back[y][k], np.load(OUT / f"daycross_{y}.npz")[k]) for y in years for k in back[y])
    print("wrote", _rel(SPARSE), SPARSE.stat().st_size, "bytes;", meta["finite_entries"], "finite entries;",
          "round trip exact:", ok)
    return 0 if ok else 1


# ---------------------------------------------------------------------------------------------
# verify: recompute the pooled scoring blocks from the committed JSON alone and compare
# ---------------------------------------------------------------------------------------------

def deep_equal(a, b, path: str = "") -> list[str]:
    """Paths where two JSON-like objects differ (NaN == NaN; floats compared exactly)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{path}.{k} missing" for k in set(a) ^ set(b)]
        for k in set(a) & set(b):
            out += deep_equal(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path} length"]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += deep_equal(x, y, f"{path}.{i}")
        return out
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return []
    return [] if a == b else [f"{path}: {a!r} != {b!r}"]


def score_sets(r1, f5b, years: list[str], arrays: dict, n_origins: int) -> dict:
    """The `sets` block of part2_scores.json, by the same calls as f5b `run` (round-1 functions unchanged)."""
    from src.analytics import thermal as T
    cluster = np.tile(np.arange(n_origins), len(years))
    year_of_row = np.repeat(np.array([int(y) for y in years]), n_origins)
    sets = {}
    for ps in T.PARAM_SETS:
        sets[ps] = {}
        for t in T.THRESHOLDS_C:
            ti = int(t)
            ref = np.concatenate([arrays[y][f"ref_{ps}_{ti}"] for y in years])
            fcp = {n: np.concatenate([arrays[y][f"fc_{n}_{ps}_{ti}"] for y in years]) for n in r1.MODELS_ALL}
            primary = ps == f5b.PRIMARY_SET and t == f5b.PRIMARY_THR
            blk = {"original_all_events": r1.score_block(fcp, ref, cluster, boot=primary)}
            fc_free, ref_free, removed = {}, None, 0
            for n, v in fcp.items():
                fc_free[n], ref_free, removed = r1.carryover_free(v, ref)
            blk["carryover_free"] = r1.score_block(fc_free, ref_free, cluster, boot=True)
            blk["carryover_free"]["removed_dt_days"] = removed
            if primary:
                blk["carryover_free"]["claims"] = {f"{a}_vs_{b}": r1.better_claim(blk["carryover_free"], a, b)
                                                   for a, b in r1.PAIRS}
                sweep_cut = {}
                for cut in r1.CUT_SWEEP_MIN:
                    fcc, rc, rm = {}, None, 0
                    for n in r1.MODELS_PRIMARY:
                        fcc[n], rc, rm = r1.carryover_free(fcp[n], ref, cut)
                    b = r1.score_block(fcc, rc, cluster, boot=False)
                    sweep_cut[f"{cut:g}"] = {"events": b["event_dt_days"], "removed_dt_days": rm,
                                             "models": {n: {k: b["models"][n].get(k) for k in
                                                            ("detected", "forecast_only_dt_days", "precision",
                                                             "recall", "lead_time_h")} for n in r1.MODELS_PRIMARY}}
                blk["cut_sweep_G11"] = sweep_cut
                blk["per_year_carryover_free"] = {
                    y: {n: dict(zip(("tp", "fp", "events"), r1.counts(fc_free[n][year_of_row == int(y)],
                                                                      ref_free[year_of_row == int(y)])))
                        for n in r1.MODELS_PRIMARY} for y in years}
            sets[ps][str(ti)] = blk
    return sets


def cmd_verify(args) -> int:
    t0 = time.perf_counter()
    f5b = f5b_module()
    r1 = f5b.r1_module()
    r1.BOOT_STREAM = f5b.BOOT_STREAM_F5B       # same stream as the scored run: this is a reproduction, not new draws
    scores = _read(OUT / "part2_scores.json")
    meta, origins, arrays = load_sparse()
    years = [str(y) for y in scores["pooled_years"]]
    assert sorted(arrays) == sorted(years)
    sets = json.loads(json.dumps(score_sets(r1, f5b, years, arrays, len(origins)), default=str))
    diffs = deep_equal(sets, scores["sets"], "sets")
    out = {"label": "after review, reproducibility check (not a new scoring): part2_scores.json `sets` recomputed "
                    "from the committed daycross_sparse.json alone with the round-1 scoring functions and the same "
                    f"bootstrap stream ('{f5b.BOOT_STREAM_F5B}', i.e. the same draws); equality is the only output",
           "inputs": {"daycross_sparse.json_sha256": _sha(SPARSE), "part2_scores.json_sha256": _sha(OUT / "part2_scores.json")},
           "years": years, "rows": int(len(years) * len(origins)),
           "sets_equal_to_part2_scores": not diffs, "n_differences": len(diffs), "differences": diffs[:50],
           "not_covered": "year_2024_descriptive (2024 is not in the npz files: E2's year, descriptive only)",
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    _write(VERIFY, out)
    print("sets equal:", not diffs, "differences:", len(diffs), "elapsed", out["elapsed_s"], "s")
    return 0 if not diffs else 1


# ---------------------------------------------------------------------------------------------
# audit: the three review findings, and results.json = round-2 collect + review block
# ---------------------------------------------------------------------------------------------

def year_rule_provenance(design: dict, dev: dict) -> dict:
    """Which years and counts fixed N, re-derived from dev_sweep.json at the rule's allowance."""
    sh = f"{design['allowance_k']:g}"
    per = [dev["years"][str(y)][sh]["events"] for y in ROUND1_SEALED_YEARS]
    return {"years": list(ROUND1_SEALED_YEARS), "allowance_key": sh, "events_per_year_from_dev_sweep": per,
            "equals_design_per_year_dev_counts": [p[0] for p in design["per_year_dev_counts_at_allowance"]] == per}


def cmd_audit(args) -> int:
    design = _read(OUT / "design_years.json")
    dev = _read(OUT / "dev_sweep.json")
    counts = _read(OUT / "part1_counts.json")
    scores = _read(OUT / "part2_scores.json")
    pre = _read(OUT / "preregistration.json")
    sweep = _read(OUT / "part1_g11_sweeps.json")
    r1c = _read(ROOT / "results" / "revision" / "f5" / "part1_counts.json")
    n = design["result"]["chosen_n_years"]
    row = next(r for r in design["result"]["table"] if r["n_years"] == n)
    row_prev = next(r for r in design["result"]["table"] if r["n_years"] == n - 1)
    prov = year_rule_provenance(design, dev)
    per = design["per_year_dev_counts_at_allowance"]
    mean_all = sum(p[0] for p in per) / len(per)
    mean_cut = sum(p[1] for p in per) / len(per)
    n_main = counts["P1_S6_primary"]["pooled_main_98"]
    n_free = counts["P2_S7_count_primary"]["pooled_main_98_start_after_15min"]
    r1_pooled = r1c["pooled_2015_2023"]["main"]["98"]["test_origins"]
    units = counts["secondary_B_independent_units"]
    claims = scores["sets"]["main"]["98"]["carryover_free"]["claims"]
    f1 = {
        "finding": "major: the sample size N of the new sealed set was fixed from the per-year event counts of the "
                   "round-1 SEALED test years 2015-2023 (relabelled 'development' in design_years.json). The "
                   "round-2 rules allow round-1 sealed sets to be used to understand the failure, not to set a "
                   "sample size; G7 limits design choices to development data.",
        "rule_input": prov,
        "rule_input_note": "the 2015-2023 counts were seen as counts in round 1 (no forecaster had been scored on "
                           "them), but they are the round-1 test years, not development data",
        "chosen_n_years": n,
        "design_pass_probability_at_chosen_n": {"p_poisson": row["p_poisson"], "p_bootstrap": row["p_bootstrap"],
                                                "source": f"design_years.json result.table[n_years={n}]"},
        "design_pass_probability_at_n_minus_1": {"p_poisson": row_prev["p_poisson"],
                                                 "p_bootstrap": row_prev["p_bootstrap"]},
        "design_expected_events_at_chosen_n": {"all_events": n * mean_all, "starting_ge_15min": n * mean_cut,
                                               "basis": "N x mean of per_year_dev_counts_at_allowance (-1 K)"},
        "observed_new_years": {"P1_pooled_main_98": n_main, "P2_starting_ge_15min": n_free},
        "expected_at_round1_rate_without_allowance": n * r1_pooled / len(ROUND1_SEALED_YEARS),
        "g11_new_years_at_allowance": sweep["pooled_shift_sweep_main"][prov["allowance_key"]],
        "consequence": "P1 and P2 were designed to pass (probability >= 0.95 under the design's own model) by "
                       "choosing N from the round-1 test-year rate; their PASS confirms only that the older weather "
                       "years produced events at about the round-1 rate. It is NOT evidence that S6 (enough "
                       "independent events to score precision/recall) is resolved.",
        "P1_P2_informative": False,
        "informative_results": {
            "secondary_B_distinct_units_carryover_free": units["distinct_day_dt_units_carryover_free"],
            "secondary_B_gate": units["gate"], "secondary_B_passed": units["passed"],
            "P3_lstm_vs_persistence_shown_better": claims["lstm_vs_persistence"]["shown_better"],
            "P3_lstm_vs_seasonal_naive_shown_better": claims["lstm_vs_seasonal_naive"]["shown_better"]},
        "count_free_alternative_not_taken": "N could have been fixed without any event counts, e.g. every ERA5 year "
                                            "1979-2014 (36 years) under the rule's own 1979 floor; it was not",
        "what_is_not_affected": "no data of the new sealed years were seen before cp1 (sealing order verified by the "
                                "reviewer); P3 and secondary B do not depend on how N was chosen beyond the sample "
                                "size; no number in part1_counts.json / part2_scores.json changes",
        "remedy": "reporting only (after results): the report's verdict table, status and section 0 state that "
                  "P1/P2 passed by construction; no sealed set is re-scored and no verdict is re-computed"}
    pooled_code = [int(y) for y in scores["pooled_years"]]
    f2 = {
        "finding": "minor: two text fields of the frozen preregistration.json were copied from round 1 and name the "
                   "round-1 years; the frozen file is not edited (cp1), this is the erratum",
        "stale_fields": {"scoring.original": "'... pooled over 2015-2023 ...' should read 'pooled over the new "
                                             "sealed years 1992-2014'",
                         "scoring.dependence_note": "'the nine years share one load series' should read 'the 23 "
                                                    "new years share one load series'"},
        "stale_text_present": {"scoring.original": "2015-2023" in pre["scoring"]["original"],
                               "scoring.dependence_note": "nine years" in pre["scoring"]["dependence_note"]},
        "authoritative_field": {"scoring.pooled_over": pre["scoring"]["pooled_over"]},
        "code_and_outputs": {"preregistration sealed_set.weather_years": pre["sealed_set"]["weather_years"],
                             "part2_scores.json pooled_years": pooled_code,
                             "part1_counts.json new_years": counts["new_years"]},
        "pooled_years_consistent": pooled_code == counts["new_years"] == list(range(1992, 2015))
                                   and not set(pooled_code) & set(ROUND1_SEALED_YEARS),
        "numbers_affected": 0}
    rc = _read(VERIFY) if VERIFY.exists() else {}
    sp = _read(SPARSE)["meta"] if SPARSE.exists() else {}
    f3 = {
        "finding": "minor: the per-DT-day arrays behind every score (daycross_<year>.npz) were git-ignored",
        "remedy": "daycross_sparse.json: a lossless committed text copy (finite entries only, NaN = absent), "
                  "with the sha256 of each npz; review_rescore_check.json recomputes part2_scores.json `sets` "
                  "from the JSON alone",
        "sparse_file": _rel(SPARSE) if SPARSE.exists() else None,
        "sparse_finite_entries": sp.get("finite_entries"),
        "rescore_from_committed_json_equal": rc.get("sets_equal_to_part2_scores"),
        "rescore_n_differences": rc.get("n_differences"),
        "not_covered": "the thermal runs themselves (part1 counts) still need the git-ignored ERA5 parquet files "
                       "(data/era5_years_f5b) or a re-download (sealed.json has the CDS request and file sha256)"}
    audit = {"label": "F5b review fixes, 29 Dec 2026, after results (scripts/revision_f5b_review.py audit); no "
                      "pre-registered file is edited and no verdict is re-computed",
             "finding_1_sample_size_from_round1_sealed_counts": f1,
             "finding_2_preregistration_text_erratum": f2,
             "finding_3_raw_arrays_committed": f3}
    _write(AUDIT, audit)
    # results.json: the round-2 collect, unchanged, plus the review block and its headline entries
    f5b = f5b_module()
    f5b.cmd_collect(None)
    res = _read(RESULTS)
    res["verdict_reading_after_review"] = {
        "primary_P1_P2": "PASS by construction (N set from round-1 sealed-year counts; design pass probability "
                         f"{row['p_poisson']:.3f}); not informative about S6",
        "primary_P3": "LSTM not shown better than persistence or previous week",
        "secondary_B": f"FAIL ({units['distinct_day_dt_units_carryover_free']} < {units['gate']} distinct "
                       "(day, DT) units)",
        "round1_result_of_record": f"FAIL ({r1_pooled} < 20)",
        "source": _rel(AUDIT)}
    for name, key in (
            ("review: P1/P2 informative (N set from round-1 sealed counts)",
             "finding_1_sample_size_from_round1_sealed_counts.P1_P2_informative"),
            ("review: design pass probability at N = 23 (Poisson, binding)",
             "finding_1_sample_size_from_round1_sealed_counts.design_pass_probability_at_chosen_n.p_poisson"),
            ("review: design expected events at N = 23, all / starting >= 15 min",
             "finding_1_sample_size_from_round1_sealed_counts.design_expected_events_at_chosen_n"),
            ("review: preregistration pooled years consistent with code and outputs (1992-2014 only)",
             "finding_2_preregistration_text_erratum.pooled_years_consistent"),
            ("review: scores recomputed from committed daycross_sparse.json equal part2_scores.json sets",
             "finding_3_raw_arrays_committed.rescore_from_committed_json_equal")):
        d = audit
        for k in key.split("."):
            d = d[k]
        res["headline"].append({"name": name, "value": d, "source": f"{_rel(AUDIT)} {key}"})
    res["files"]["review_audit"] = _rel(AUDIT)
    _write(RESULTS, res)
    print("audit written; P1/P2 design probability", row["p_poisson"], "rescore equal", f3["rescore_from_committed_json_equal"])
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("export").set_defaults(fn=cmd_export)
    sub.add_parser("verify").set_defaults(fn=cmd_verify)
    sub.add_parser("audit").set_defaults(fn=cmd_audit)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
