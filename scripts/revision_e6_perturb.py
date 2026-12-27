"""E6a (paper revision): feeder and relay perturbations of the Stage B network, scored by the frozen v2
fault engine.  Logic in src/revision/e6_perturb.py; pre-registration in results/revision/e6/preregistration.md
and preregistration.json (committed before any test-half run).

    python scripts/revision_e6_perturb.py run --variant base --half tune     # development (tuning half)
    python scripts/revision_e6_perturb.py run --variant lines_x2             # test half (heavy queue)
    python scripts/revision_e6_perturb.py compare                            # results.json, results_table.md
    python scripts/revision_e6_perturb.py prereg                             # preregistration.json

Every test-half run goes through the heavy-job queue:
    python scripts/revision_heavy.py --label e6-lines_x2 -- python scripts/revision_e6_perturb.py run --variant lines_x2

Outputs (only here): results/revision/e6/variants/<variant>/ (test half) or results/revision/e6/dev/variants/<variant>/
(tuning half): run.json (versioned), sim.parquet, event_records.npz, bursts.jsonl.gz (git-ignored, regenerable).
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import math
import subprocess
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.revision import e6_perturb as P  # noqa: E402

OUT = ROOT / "results" / "revision" / "e6"
PREREG = OUT / "preregistration.json"
FROZEN_SUMMARY = ROOT / "results" / "layer3_v2" / "fault" / "summary.json"


def _json(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, complex):
        return [o.real, o.imag]
    return str(o)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=_json), encoding="utf-8")


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def prereg_commit() -> str:
    """The test half runs only with the pre-registration committed unchanged (plan G5)."""
    rel = PREREG.relative_to(ROOT).as_posix()
    for f in (rel, "src/revision/e6_perturb.py", "scripts/revision_e6_perturb.py"):
        _git("ls-files", "--error-unmatch", f)
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", f], cwd=ROOT).returncode != 0:
            raise SystemExit(f"{f} is not committed unchanged: commit the pre-registration first")
    return _git("log", "-1", "--format=%H", "--", rel)


def frozen_scores() -> dict:
    s = json.loads(FROZEN_SUMMARY.read_text(encoding="utf-8"))
    return {"detection_k": s["detection"]["recall"]["k"], "quiet_alarm_k": s["detection"]["quiet_windows_with_alarm"]["k"],
            "type_k": s["type"]["accuracy_4class"]["k"], "zone_k": s["zone"]["accuracy"]["k"],
            "baseline_k": s["zone"]["baseline_deepest_dt_accuracy"]["k"]}


def headline(sc: dict) -> dict:
    return {"detection_k": sc["detection"]["recall"]["k"], "quiet_alarm_k": sc["detection"]["quiet_windows_with_alarm"]["k"],
            "type_k": sc["type"]["accuracy_4class"]["k"], "zone_k": sc["zone"]["accuracy"]["k"],
            "baseline_k": sc["zone"]["baseline_deepest_dt_accuracy"]["k"]}


def cmd_run(args) -> int:
    v = P.VARIANTS[args.variant]
    half = args.half
    commit = prereg_commit() if half == "test" else None
    base_dir = OUT if half == "test" else OUT / "dev"
    d = base_dir / "variants" / v.vid
    d.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    relay = P.variant_relay(v)
    # the v2 peak the relay_v2peak variant uses must equal the stored v2 value
    stored_peak = json.loads(P.V2_FAULT_SUMMARY.read_text(encoding="utf-8"))["max_head_load_current_year_cache_a"]
    if abs(stored_peak - P.V2_PEAK_HEAD_A) > 1e-9:
        raise SystemExit(f"v2 peak differs: {stored_peak} vs {P.V2_PEAK_HEAD_A}")
    checks = P.network_checks(v, relay)
    t1 = time.perf_counter()
    fault_ids, quiet_ids = P.half_ids(half)
    bursts, sim = P.simulate(v, fault_ids + quiet_ids,
                             progress=lambda n, m: logging.info("%s: %d / %d events", v.vid, n, m))
    t2 = time.perf_counter()
    repro = P.compare_with_stored(bursts) if v.vid == "base" else None
    sim.to_parquet(d / "sim.parquet", index=False)
    docs = P.burst_documents(bursts, d / "event_records.npz", run_name=f"revision-e6-{v.vid}-{half}")
    with gzip.open(d / "bursts.jsonl.gz", "wt", encoding="utf-8") as f:
        for doc in docs:
            f.write(json.dumps(doc, separators=(",", ":")) + "\n")
    t3 = time.perf_counter()
    sc = P.score(docs, sim, v, fault_ids, quiet_ids)
    asserts = P.run_asserts(checks, sc, relay)
    out = {"experiment": "E6a", "label": "after review", "half": half, "preregistration_commit": commit,
           "head": _git("rev-parse", "HEAD"), "dataset": "v2",
           "inputs": {"year_cache": P.V2_CACHE.relative_to(ROOT).as_posix(),
                      "labels": P.V2_LABELS.relative_to(ROOT).as_posix(),
                      "params": P.V2_PARAMS.relative_to(ROOT).as_posix(),
                      "relay_base": P.RELAY_YAML.relative_to(ROOT).as_posix()},
           "relay": relay.__dict__, "network_checks": checks, "asserted": asserts,
           "asserts_passed": all(asserts.values()), "reproduction": repro,
           "headline": headline(sc), "score": sc,
           "run_time_s": {"checks": round(t1 - t0, 1), "simulate": round(t2 - t1, 1), "docs": round(t3 - t2, 1),
                          "score": round(time.perf_counter() - t3, 1)}}
    if v.vid == "base" and half == "test":
        fz = frozen_scores()
        out["reproduces_frozen_test_scores"] = {"frozen": fz, "this_run": headline(sc), "equal": fz == headline(sc)}
    write_json(d / "run.json", out)
    print(json.dumps({"variant": v.vid, "half": half, "headline": out["headline"], "asserts_passed": out["asserts_passed"],
                      "asserted": asserts, "reproduction": repro, "run_time_s": out["run_time_s"]}, indent=2,
                     default=_json))
    if repro is not None and not repro["passed"]:
        print("BASE VARIANT DOES NOT REPRODUCE THE STORED v2 RECORDS", file=sys.stderr)
        return 1
    return 0


def cmd_compare(args) -> int:
    base_dir = OUT if args.half == "test" else OUT / "dev"
    runs = {}
    for vid in P.VARIANTS:
        p = base_dir / "variants" / vid / "run.json"
        if p.exists():
            runs[vid] = json.loads(p.read_text(encoding="utf-8"))
    missing = [v for v in P.VARIANTS if v not in runs]
    rows, paired = [], {}
    for vid, r in runs.items():
        v = P.VARIANTS[vid]
        sc = r["score"]
        ref = runs.get(v.reference)
        if ref is not None and vid != v.reference:
            paired[vid] = {"reference": v.reference,
                           **{k: P.paired_vs_reference(sc, ref["score"], k)
                              for k in ("detected", "type_ok", "zone_ok", "baseline_ok")}}
        clr = sc["simulated_clearing"]
        rows.append({
            "variant": vid, "description": v.description, "reference": v.reference,
            **r["headline"],
            "zone_minus_baseline": sc["zone_engine_minus_baseline"]["point"],
            "zone_minus_baseline_ci95": sc["zone_engine_minus_baseline"]["ci95"],
            "zone_minus_baseline_mcnemar_p": sc["zone_engine_minus_baseline"]["mcnemar"]["p_two_sided"],
            "type_merged_k": sc["type"]["accuracy_merged_two_phase"]["k"],
            "no_dip_faults": sc["no_dip"]["no_dip_faults"], "no_dip_detected_k": sc["no_dip"]["detected"]["k"],
            "min_head_rho_no_dip": sc["rho"]["min_head_rho_no_dip_faults"],
            "max_head_rho_quiet": sc["rho"]["max_head_rho_quiet"],
            "detected_before_breaker": sc["detected_before_breaker_clears"]["before"],
            "t_clear_s_min": (clr["t_clear_s_cleared"] or {}).get("min"),
            "t_clear_s_p50": (clr["t_clear_s_cleared"] or {}).get("p50"),
            "t_clear_s_max": (clr["t_clear_s_cleared"] or {}).get("max"),
            "not_cleared": clr["not_cleared"], "element_counts": clr["element_counts"],
            "remote_margin": r["network_checks"]["relay_margins"]["remote_margin"],
            "is_over_max_load_approx": r["network_checks"]["pickup_margin"]["is_over_max_load"],
            "asserts_passed": r["asserts_passed"],
            "asserts_failed": [k for k, ok in r["asserted"].items() if not ok],
            "u_pre_dt_min_pct": sc["prefault"]["u_pre_dt_min_pct"],
            "u_pre_dt_max_pct": sc["prefault"]["u_pre_dt_max_pct"],
            "i_head_pre_max_a": sc["prefault"]["i_head_pre_max_a_windows"],
            "tap_moves_total": sc["prefault"]["tap_moves_total"],
            "zone_error_direction": sc["zone"]["error_direction"],
            "source": f"{(base_dir / 'variants' / vid / 'run.json').relative_to(ROOT).as_posix()}",
        })
    res = {"experiment": "E6a", "label": "after review", "half": args.half, "missing_variants": missing,
           "frozen_test_scores": frozen_scores(), "variants": rows, "paired_vs_reference": paired,
           "base_reproduces": (runs.get("base") or {}).get("reproduction"),
           "base_reproduces_frozen_test_scores": (runs.get("base") or {}).get("reproduces_frozen_test_scores")}
    write_json(base_dir / "results.json", res)
    lines = ["| Variant | Det. | Quiet alarms | Type 4-cl. | Zone | Zone baseline | Zone − baseline [95 % CI] | "
             "No-dip det. | min no-dip head ρ | t_clear p50 / max (s) | Not cleared | Remote margin | Asserts failed |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        ci = r["zone_minus_baseline_ci95"]
        lines.append(
            f"| {r['variant']} | {r['detection_k']}/100 | {r['quiet_alarm_k']}/100 | {r['type_k']}/100 | "
            f"{r['zone_k']}/100 | {r['baseline_k']}/100 | {r['zone_minus_baseline']:+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}] | "
            f"{r['no_dip_detected_k']}/{r['no_dip_faults']} | "
            f"{'–' if r['min_head_rho_no_dip'] is None else format(r['min_head_rho_no_dip'], '.3f')} | "
            f"{r['t_clear_s_p50']:.3f} / {r['t_clear_s_max']:.3f} | {r['not_cleared']} | {r['remote_margin']:.2f} | "
            f"{', '.join(r['asserts_failed']) or 'none'} |")
    (base_dir / "results_table.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if missing:
        print("missing variants:", missing, file=sys.stderr)
    return 0


def cmd_prereg(args) -> int:
    """Write preregistration.json from the variant list and rules in src/revision/e6_perturb.py."""
    from dataclasses import asdict
    doc = {"experiment": "E6a", "label": "after review", "written_before_any_test_half_run": True,
           "plan": "results/final/revision/paper_revision_plan.md section 4 E6a",
           "human_readable": "results/revision/e6/preregistration.md",
           "inputs": {"year_cache": P.V2_CACHE.relative_to(ROOT).as_posix(),
                      "labels": P.V2_LABELS.relative_to(ROOT).as_posix(),
                      "stored_records": P.V2_RECORDS.relative_to(ROOT).as_posix(),
                      "params": P.V2_PARAMS.relative_to(ROOT).as_posix(),
                      "relay": P.RELAY_YAML.relative_to(ROOT).as_posix(),
                      "split": P.SPLIT_YAML.relative_to(ROOT).as_posix(),
                      "v2_peak_head_a": P.V2_PEAK_HEAD_A},
           "half": {"faults": "faults_test", "quiet": "quiet_test"},
           "tap_rule": {"regulated": f"oltc.regulate(net, max_moves={P.REGULATE_MAX_MOVES}) after set_prefault",
                        "cached": "the v2 cache's tap"},
           "bootstrap": {"resamples": P.N_BOOT, "stream": P.STREAM_PREFIX + ".<variant>", "seed": "config.MASTER_SEED"},
           "variants": [asdict(v) | {"relay_settings": P.variant_relay(v).__dict__} for v in P.VARIANTS.values()],
           "base_reproduction_gate": {"records_max_abs_diff": 1e-6, "frozen_test_headline": frozen_scores()},
           "asserts_recorded_not_relaxed": ["hand_3ph_632_within_2pct", "is_below_730a", "remote_margin_ge_1_5",
                                            "pickup_above_max_load_current_approx",
                                            "pickup_above_max_prefault_head_current_windows",
                                            "ef_security_prefault_residual_lt_half_pickup",
                                            "classification_matches_simulated", "no_3ph_ll_no_trip"]}
    write_json(PREREG, doc)
    print(PREREG)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--variant", required=True, choices=list(P.VARIANTS))
    r.add_argument("--half", choices=["test", "tune"], default="test")
    sub.add_parser("prereg")
    c = sub.add_parser("compare")
    c.add_argument("--half", choices=["test", "tune"], default="test")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in ("src.data_source", "pandapower", "sg", "src.ingestion"):
        logging.getLogger(name).setLevel(logging.WARNING)
    warnings.simplefilter("ignore", FutureWarning)
    return {"run": cmd_run, "compare": cmd_compare, "prereg": cmd_prereg}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
