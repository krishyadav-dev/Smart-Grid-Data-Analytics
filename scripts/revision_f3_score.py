"""Paper revision F3: scoring (evaluator).  The only F3 code that reads injection 5's labels.

Subcommands:

- ``rehearse``: the same code on injection 4 (development data; labels opened by E3).  Checks that it reproduces
  E3's committed numbers (Jokar update and C1 macro AP N1-N4 and their intervals with E3's bootstrap stream) and
  records the F3 detectors' development values with intervals -> ``results/revision/f3/rehearsal_inj4.json``.
- ``open``: once, after the pre-registration is committed and tagged (``revision-f3-cp1``) and the engine outputs of
  injection 5 exist.  Writes ``results/layer3_v2/ntl_inj5/labels_opened.json`` first, then scores and writes
  ``results/revision/f3/test_results.json`` and ``results/revision/f3/scored_once.json``.

Metrics (E3's, ``results/revision/e3/preregistration.md`` section 3), per family k, for every detector in
:data:`DETECTORS`: AP of the July-December household score against the family's prevalence, with a cluster-bootstrap
interval (56 source groups, 2,000 resamples, stream :data:`STREAMS`, percentile); the above-chance rule (lower AP
bound > prevalence); precision at the 1 % monthly inspection budget, distinct thieves found, honest-day rate (a);
Jokar also the honest-day flag rate (b).  Macro AP and macro precision at 1 % over three family sets (all six; the
re-drawn N1-N4; the new forms N5-N6), each with intervals.  Paired differences (same resample) of the F3 detectors
minus each frozen detector: macro AP and macro precision at 1 % per family set, and AP per family.
"""

from __future__ import annotations

import argparse
import json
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

import revision_f3_common as C  # noqa: E402

FROZEN = ("jokar_update", "jokar_static", "c1")
NEW = ("block", "peak", "frac")
# Fixed in the pre-registration (results/revision/f3/preregistration.md section 3): the primary F3 detector is the
# max-rank fusion of the six scores (chosen on development data by the rule in scripts/revision_f3_dev.py); the plan's
# mean-rank fusion of the three frozen detectors is reported beside it.
FUSIONS = {"fuse6_max": ("max", ["c1", "jokar_static", "jokar_update", "block", "peak", "frac"]),
           "fuse3_mean": ("mean", ["c1", "jokar_static", "jokar_update"])}
PRIMARY = "fuse6_max"
DETECTORS = (*FROZEN, *NEW, *FUSIONS)
FAMILIES_INJ5 = ("N1", "N2", "N3", "N4", "N5", "N6")
FAMILY_SETS = {"all_six": FAMILIES_INJ5, "redrawn_n1_n4": ("N1", "N2", "N3", "N4"), "new_forms_n5_n6": ("N5", "N6")}
STREAMS = {"open": "revision.f3.inj5.boot", "rehearse_e3": "revision.e3.inj4.boot", "rehearse_f3": "revision.f3.inj4.boot"}
PARAM_COLS = {"N1": ("s_max", "ramp_days"), "N2": ("clip_fraction",), "N3": ("on_share",), "N4": ("alpha_mean",),
              "N5": ("offset_fraction",), "N6": ("shift_share",)}

INJ5 = ROOT / "results" / "layer3_v2" / "ntl_inj5"
OPENED = INJ5 / "labels_opened.json"
SCORED_ONCE = C.F3 / "scored_once.json"
TEST_RESULTS = C.F3 / "test_results.json"
REHEARSAL = C.F3 / "rehearsal_inj4.json"
E3_TEST = ROOT / "results" / "revision" / "e3" / "test_results.json"


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()


# --------------------------------------------------------------------------
# Metrics with the bootstrap arrays kept (for paired differences)
# --------------------------------------------------------------------------

def family_points(det, labels, fams) -> tuple[dict, dict, dict]:
    import revision_e3_score as E
    per, hs, lists = {}, {}, {}
    for k in fams:
        per[k], hs[k], lists[k] = E._group_point(det, labels, (k,))
    return per, hs, lists


def boot_family(hs, lists, counts, fams) -> dict:
    """Per family: bootstrap AP and precision at 1 % arrays (length B)."""
    from src.analytics import evaluate as V
    out = {}
    for k in fams:
        y, s, pos = hs[k]
        ap = V.weighted_pr(y, s, counts[:, pos])[0]
        p1 = np.array([(lambda b: b["precision"] if b["precision"] is not None else np.nan)(
            V.budget_metrics(lists[k], counts[r])) for r in range(len(counts))])
        out[k] = {"ap": ap, "p1": p1}
    return out


def score_detector(det, labels, counts, fams, honest=None) -> tuple[dict, dict]:
    """Point metrics, intervals and the bootstrap arrays of one detector on the families ``fams``."""
    import revision_e3_score as E
    from src.analytics import evaluate as V
    per, hs, lists = family_points(det, labels, fams)
    boot = boot_family(hs, lists, counts, fams)
    res = {"label": det.label, "per_family": {}, "family_sets": {}}
    for k in fams:
        lo_hi = V.percentile_ci(boot[k]["ap"])
        res["per_family"][k] = {**per[k], "ap_ci95": lo_hi,
                                "above_chance_rule": bool(lo_hi is not None and lo_hi[0] > per[k]["prevalence"])}
    for sname, sf in FAMILY_SETS.items():
        sf = tuple(f for f in sf if f in fams)
        if not sf:
            continue
        mac_ap = np.nanmean([boot[k]["ap"] for k in sf], axis=0)
        mac_p1 = np.nanmean([boot[k]["p1"] for k in sf], axis=0)
        tot = {key: sum(per[k]["budget_1pct"][key] for k in sf) for key in ("tp", "inspected", "thieves_found")}
        res["family_sets"][sname] = {
            "families": list(sf),
            "macro_average_precision": float(np.mean([per[k]["average_precision"] for k in sf])),
            "macro_average_precision_ci95": V.percentile_ci(mac_ap),
            "macro_precision_at_1pct": float(np.mean([per[k]["budget_1pct"]["precision"] for k in sf])),
            "macro_precision_at_1pct_ci95": V.percentile_ci(mac_p1),
            "pooled_thieves_found_at_1pct": tot["thieves_found"],
            "pooled_precision_at_1pct": V.wilson(tot["tp"], tot["inspected"])}
    allp, _, _ = E._group_point(det, labels, tuple(fams))
    res["all_families_one_target"] = {"label": "every thief of the listed families positive at once (descriptive)",
                                      **allp}
    if honest is not None and hasattr(det, "honest_day_rate_b"):
        res["honest_day_flag_rate_b"] = det.honest_day_rate_b(honest)
    return res, boot


def paired(boot_a: dict, boot_b: dict, point_a: dict, point_b: dict, fams) -> dict:
    from src.analytics import evaluate as V
    out = {"per_family_ap": {}, "family_sets": {}}
    for k in fams:
        out["per_family_ap"][k] = {"point": point_a["per_family"][k]["average_precision"]
                                   - point_b["per_family"][k]["average_precision"],
                                   "ci95": V.percentile_ci(boot_a[k]["ap"] - boot_b[k]["ap"])}
    for sname, sf in FAMILY_SETS.items():
        sf = tuple(f for f in sf if f in fams)
        if not sf:
            continue
        d_ap = np.nanmean([boot_a[k]["ap"] for k in sf], axis=0) - np.nanmean([boot_b[k]["ap"] for k in sf], axis=0)
        d_p1 = np.nanmean([boot_a[k]["p1"] for k in sf], axis=0) - np.nanmean([boot_b[k]["p1"] for k in sf], axis=0)
        pa, pb = point_a["family_sets"][sname], point_b["family_sets"][sname]
        out["family_sets"][sname] = {
            "macro_ap": {"point": pa["macro_average_precision"] - pb["macro_average_precision"],
                         "ci95": V.percentile_ci(d_ap)},
            "macro_precision_at_1pct": {"point": pa["macro_precision_at_1pct"] - pb["macro_precision_at_1pct"],
                                        "ci95": V.percentile_ci(d_p1)},
            "pooled_thieves_found_difference": pa["pooled_thieves_found_at_1pct"] - pb["pooled_thieves_found_at_1pct"]}
    return out


def by_parameter(det, labels, params: pd.DataFrame, fams) -> dict:
    """Descriptive: per family and drawn parameter, AP of the positives in each tercile against all honest."""
    import revision_e3_score as E
    from src.analytics import evaluate as V
    p = params.set_index("household")
    out = {}
    for k in fams:
        y, _ = E._targets(labels, det.ids, (k,))
        keep = ~np.isnan(y) & ~np.isnan(det.hh)
        out[k] = {}
        for name in PARAM_COLS[k]:
            v = p.reindex(det.ids)[name].to_numpy(float)
            posv = v[keep & (y == 1)]
            if len(posv) < 3:
                continue
            edges = np.quantile(posv, [1 / 3, 2 / 3])
            terc = np.digitize(v, edges)
            rows = {}
            for t in range(3):
                sel = keep & ((y == 0) | ((y == 1) & (terc == t)))
                ap, _ = V.weighted_pr(y[sel], det.hh[sel], np.ones(int(sel.sum())))
                inside = posv[np.digitize(posv, edges) == t]
                rows[f"tercile_{t + 1}"] = {"positives": int(((y == 1) & (terc == t) & keep).sum()),
                                            "range": [float(inside.min()), float(inside.max())] if len(inside) else None,
                                            "average_precision": float(ap[0])}
            out[k][name] = rows
    return out


def evaluate_set(name: str, fams, stream: str, params: pd.DataFrame | None) -> dict:
    import run_phase4b as P
    from src.analytics import evaluate as V
    labels = V.load_household_labels(C.SETS[name]["labels"])
    dets = C.load_detectors(name, FUSIONS)
    ids = dets["jokar_update"].ids
    if sorted(labels.index) != sorted(ids) or any(d.ids != ids for d in dets.values()):
        raise SystemExit("STOP: the labels and the scored households differ")
    counts = P.cluster_counts(ids, V.F4_RESAMPLES, stream)[0]
    honest = ~labels.reindex(ids).thief.astype(bool).to_numpy()
    res, boots = {}, {}
    for dn in DETECTORS:
        res[dn], boots[dn] = score_detector(dets[dn], labels, counts, fams, honest)
    diffs = {}
    for a in (*NEW, *FUSIONS):
        for b in FROZEN:
            diffs[f"{a}_minus_{b}"] = paired(boots[a], boots[b], res[a], res[b], fams)
    out = {"detectors": res, "paired_differences": diffs,
           "thieves_per_family": {k: int(v) for k, v in labels[labels.thief.astype(bool)].attack.value_counts()
                                  .sort_index().items()},
           "interval": f"cluster bootstrap over the 56 source groups, {V.F4_RESAMPLES} resamples, stream {stream}, "
                       "percentile 2.5-97.5; detectors paired on the same resample; Wilson for proportions"}
    if params is not None:
        out["descriptive_by_parameter_tercile"] = {dn: by_parameter(dets[dn], labels, params, fams)
                                                   for dn in (*FROZEN, PRIMARY)}
    return out


# --------------------------------------------------------------------------
# Pre-registered criteria (results/revision/f3/preregistration.md section 4)
# --------------------------------------------------------------------------



def criteria(r: dict) -> dict:
    d = r["paired_differences"]
    det = r["detectors"]
    lb = lambda x: x["ci95"][0] if x["ci95"] else None                                   # noqa: E731
    design = json.loads((C.F3 / "dev" / "design_dev.json").read_text(encoding="utf-8"))
    dev_ref = design["detectors"]["inj4"][PRIMARY]["macro_ap"]
    c = {}
    c["H1_primary_macro_ap_all_six_vs_jokar_update"] = {
        "rule": "paired difference fuse6_max - Jokar update, macro AP over N1-N6: lower 95 % bound > 0",
        "value": d[f"{PRIMARY}_minus_jokar_update"]["family_sets"]["all_six"]["macro_ap"]}
    c["H2_primary_macro_ap_all_six_vs_c1_and_static"] = {
        "rule": "the same against C1 and against Jokar static: both lower bounds > 0",
        "value": {b: d[f"{PRIMARY}_minus_{b}"]["family_sets"]["all_six"]["macro_ap"] for b in ("c1", "jokar_static")}}
    c["H3_new_forms_vs_jokar_update"] = {
        "rule": "paired difference fuse6_max - Jokar update, macro AP over the new forms N5-N6: lower bound > 0",
        "value": d[f"{PRIMARY}_minus_jokar_update"]["family_sets"]["new_forms_n5_n6"]["macro_ap"]}
    c["H4_failure_families_vs_jokar_update"] = {
        "rule": "paired AP difference fuse6_max - Jokar update on each of N2, N3, N4: lower bound > 0 (each "
                "reported separately)",
        "value": {k: d[f"{PRIMARY}_minus_jokar_update"]["per_family_ap"][k] for k in ("N2", "N3", "N4")}}
    c["H5_above_chance_every_family"] = {
        "rule": "fuse6_max above chance (lower AP bound > prevalence) on each of N1-N6",
        "value": {k: det[PRIMARY]["per_family"][k]["above_chance_rule"] for k in FAMILIES_INJ5}}
    c["H6_budget_vs_jokar_update"] = {
        "rule": "paired difference fuse6_max - Jokar update, macro precision at 1 % over N1-N6: lower bound > 0",
        "value": d[f"{PRIMARY}_minus_jokar_update"]["family_sets"]["all_six"]["macro_precision_at_1pct"]}
    ci = det[PRIMARY]["family_sets"]["redrawn_n1_n4"]["macro_average_precision_ci95"]
    c["H7_in_family_check"] = {
        "rule": "fuse6_max macro AP over the re-drawn N1-N4: the upper 95 % bound is at least the injection 4 "
                "development value (no drop beyond the interval)",
        "value": {"ci95": ci, "injection_4_development_value": dev_ref,
                  "source": "results/revision/f3/dev/design_dev.json detectors.inj4.fuse6_max.macro_ap"}}
    passed = {
        "H1_primary_macro_ap_all_six_vs_jokar_update": lb(c["H1_primary_macro_ap_all_six_vs_jokar_update"]["value"]) > 0,
        "H2_primary_macro_ap_all_six_vs_c1_and_static": all(
            lb(v) > 0 for v in c["H2_primary_macro_ap_all_six_vs_c1_and_static"]["value"].values()),
        "H3_new_forms_vs_jokar_update": lb(c["H3_new_forms_vs_jokar_update"]["value"]) > 0,
        "H4_failure_families_vs_jokar_update": {k: lb(v) > 0 for k, v in
                                                c["H4_failure_families_vs_jokar_update"]["value"].items()},
        "H5_above_chance_every_family": all(c["H5_above_chance_every_family"]["value"].values()),
        "H6_budget_vs_jokar_update": lb(c["H6_budget_vs_jokar_update"]["value"]) > 0,
        "H7_in_family_check": bool(ci is not None and ci[1] >= dev_ref)}
    for k, v in passed.items():
        c[k]["passed"] = v
    h1 = passed["H1_primary_macro_ap_all_six_vs_jokar_update"]
    rest = [passed[k] for k in passed if k != "H1_primary_macro_ap_all_six_vs_jokar_update"]
    rest = [all(v.values()) if isinstance(v, dict) else v for v in rest]
    c["verdict"] = {"rule": "pass = H1 and H3 pass; partial = H1 passes but H3 fails; fail = H1 fails. H2 and H4-H7 "
                            "are reported as secondary criteria, each pass or fail",
                    "value": ("pass" if h1 and passed["H3_new_forms_vs_jokar_update"] else
                              "partial" if h1 else "fail"),
                    "secondary_all_passed": bool(all(rest))}
    return c


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_rehearse(args) -> int:
    t0 = time.perf_counter()
    import revision_e3_score as E
    import run_phase4b as P
    from src.analytics import evaluate as V
    fams = C.FAMILIES_INJ4
    # (1) reproduction of E3 with E3's stream
    labels = V.load_household_labels(C.SETS["inj4"]["labels"])
    dets = C.load_detectors("inj4", FUSIONS)
    ids = dets["jokar_update"].ids
    counts_e3 = P.cluster_counts(ids, V.F4_RESAMPLES, STREAMS["rehearse_e3"])[0]
    e3 = json.loads(E3_TEST.read_text(encoding="utf-8"))["detectors"]
    checks = {}
    for dn in ("jokar_update", "c1"):
        r, _ = score_detector(dets[dn], labels, counts_e3, fams)
        ref = e3[dn]
        checks[dn] = {
            "macro_ap": [r["family_sets"]["all_six"]["macro_average_precision"], ref["macro"]["average_precision"]],
            "macro_ap_ci95": [r["family_sets"]["all_six"]["macro_average_precision_ci95"],
                              ref["ci95"]["macro_average_precision"]],
            "macro_p1_ci95": [r["family_sets"]["all_six"]["macro_precision_at_1pct_ci95"],
                              ref["ci95"]["macro_precision_at_1pct"]],
            "per_family_ap_ci95": {k: [r["per_family"][k]["ap_ci95"], ref["ci95"]["per_family_average_precision"][k]]
                                   for k in fams}}
    ok = all(abs(v["macro_ap"][0] - v["macro_ap"][1]) < 1e-12
             and np.allclose(v["macro_ap_ci95"][0], v["macro_ap_ci95"][1], atol=1e-12)
             and np.allclose(v["macro_p1_ci95"][0], v["macro_p1_ci95"][1], atol=1e-12)
             and all(np.allclose(a, b, atol=1e-12) for a, b in v["per_family_ap_ci95"].values())
             for v in checks.values())
    # (2) development values of every F3 detector on injection 4, own stream
    dev = evaluate_set("inj4", fams, STREAMS["rehearse_f3"], pd.read_parquet(C.SETS["inj4"]["labels"] /
                                                                              "family_params.parquet"))
    out = {"label": "rehearsal of the F3 scoring code on injection 4 (development data; labels opened by E3). Every "
                    "F3 choice was made on this set after E3's results were seen: these are development values, not "
                    "a test. The family set 'all_six' here holds N1-N4 only.",
           "reproduction_of_e3": {"stream": STREAMS["rehearse_e3"], "checks": checks, "passed": bool(ok),
                                  "source": "results/revision/e3/test_results.json detectors.<d>.macro / .ci95"},
           "inj4_development": dev, "elapsed_s": round(time.perf_counter() - t0, 1)}
    C.dump(REHEARSAL, out)
    print("reproduction of E3:", ok)
    for dn in DETECTORS:
        fs = dev["detectors"][dn]["family_sets"]["all_six"]
        print(dn, round(fs["macro_average_precision"], 4), fs["macro_average_precision_ci95"],
              fs["pooled_thieves_found_at_1pct"])
    print("criteria on development data (rehearsal of the code only):",
          {k: v.get("passed") for k, v in criteria_dev(dev).items()})
    return 0 if ok else 1


def criteria_dev(dev: dict) -> dict:
    """The criteria code run on the development set (N5 / N6 absent: H3 and the new-form parts are skipped)."""
    d = dev["paired_differences"][f"{PRIMARY}_minus_jokar_update"]
    return {"H1_dev": {"value": d["family_sets"]["all_six"]["macro_ap"],
                       "passed": d["family_sets"]["all_six"]["macro_ap"]["ci95"][0] > 0}}


def cmd_open(args) -> int:
    import revision_f3_engines as EN
    from src.analytics import evaluate as V
    ok, cp1 = EN.preregistered()
    if not ok:
        raise SystemExit(f"STOP: not pre-registered ({cp1})")
    if OPENED.exists() or SCORED_ONCE.exists():
        raise SystemExit("injection 5's labels were already opened (once)")
    inputs = [EN.JOKAR_OUT, EN.C1_OUT, EN.NEW_OUT, EN.RECORD, EN.ARCHIVE / "household_daily.parquet"]
    for p in inputs:
        if not p.exists():
            raise SystemExit(f"{p.relative_to(ROOT)} missing: run the engine steps first")
    rec = {"opened_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "preregistration_commit": cp1,
           "preregistration_tag": EN.CP1_TAG, "head_commit": _git("rev-parse", "--short", "HEAD"),
           "inputs_sha256": {p.relative_to(ROOT).as_posix(): C.sha256(p) for p in inputs},
           "scoring_code_sha256": C.sha256(Path(__file__)), "preregistration_sha256": C.sha256(EN.PREREG)}
    C.dump(OPENED, rec)
    t0 = time.perf_counter()
    sealed = C.SETS["inj5"]["labels"]
    params = pd.read_parquet(sealed / "family_params.parquet")
    res = evaluate_set("inj5", FAMILIES_INJ5, STREAMS["open"], params)
    res = {"label": "F3 sealed test on injection 5 (N1-N4 re-drawn, N5 offset, N6 peak-to-off-peak shift), labels "
                    "opened once after the pre-registration was committed and tagged", "opened": rec, **res}
    res["criteria"] = criteria(res)
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    C.dump(TEST_RESULTS, res)
    C.dump(SCORED_ONCE, {**rec, "scored_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                         "test_results": TEST_RESULTS.relative_to(ROOT).as_posix(),
                         "test_results_sha256": C.sha256(TEST_RESULTS)})
    print(json.dumps({k: v.get("passed", v.get("value")) for k, v in res["criteria"].items()}, indent=2, default=str))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rehearse").set_defaults(fn=cmd_rehearse)
    sub.add_parser("open").set_defaults(fn=cmd_open)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
