"""Revision F4: why the frozen C1 fails on the real SGCC labels (fix plan section F4, shortcoming S12).

Pre-registration: ``results/revision/f4/design.md`` and ``design.json`` (committed, tag ``revision-f4-cp1``, before
any training-split label is read by this script and before any F4 test score exists).

Commands (run from the worktree root; ``diagnose`` and ``score`` go through scripts/revision_heavy.py)::

    python scripts/revision_f4_sgcc.py lock       # writes the script and module hashes into design.json
    python scripts/revision_f4_sgcc.py diagnose   # training split only: hypothesis tests (a)-(d), the decision
    python scripts/revision_f4_sgcc.py sweep      # training split only: G11 sweep of window and group size
    python scripts/revision_f4_sgcc.py score      # once: the variants of the supported causes on the 8,474 test rows

``diagnose`` reads the labels of the 33,898 training rows only (``f4_sgcc.training_labels``).  ``score`` refuses to run
unless the design is unchanged, the diagnosis file is committed, and no F4 test score exists yet; it writes every score
before it reads the test labels, once.  Writes only under ``results/revision/f4/``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.revision import f4_sgcc as F  # noqa: E402

OUT = ROOT / "results" / "revision" / "f4"
DESIGN = OUT / "design.json"
DIAGNOSIS = OUT / "diagnosis.json"
SCORED = OUT / "scored_once.json"
RESULTS = OUT / "results.json"
SWEEP = OUT / "sweep.json"
SCORES_NPZ = OUT / "test_scores_f4.npz"
MODULE = ROOT / "src" / "revision" / "f4_sgcc.py"
CNN_SUMMARY = ROOT / "results" / "layer3" / "sgcc_full" / "summary.json"

# ---------------------------------------------------------------------------------------------------------------
# Pre-registered settings (design.md section 2; [our choice] unless a source is named there)
# ---------------------------------------------------------------------------------------------------------------
N_DEV_DRAWS = 5
N_SCORE_DRAWS = 20
N_BOOT = 2000
DEV_PEERS = "revision.f4.dev.peers/g448/{draw}"
DEV_MATCHED = "revision.f4.dev.matched"
DEV_BOOT = "revision.f4.dev.boot"
SCORE_PEERS = "revision.f4.score.peers/g448/{draw}"
SCORE_MATCHED = "revision.f4.score.matched/{draw}"
SCORE_BOOT = "revision.f4.score.boot"
TOP_SHARES = (0.01, 0.05)
B_FAMILY = ("b1_c1_imputed_zheng_eq1", "b2_c1_imputed_linear", "b3_c1_stratum_percentile")
VARIANT_OF = {"a": "a_level", "c": "c_c1_matched", "d": "d_up_t"}
ALPHA = 0.05
SWEEP_WINDOWS = (1034, 730, 365, 180, 90)     # last W days of the record (whole first) [our choice]
SWEEP_GROUPS = (50, 2000)                     # peer group sizes besides 448 (E4's sensitivity sizes)
SWEEP_PEERS = "revision.f4.dev.sweep.peers/g{size}"
SWEEP_MATCHED = "revision.f4.dev.sweep.matched/g{size}"
SWEEP_BOOT = "revision.f4.dev.sweep.boot/{kind}/{w}/{g}"
N_SWEEP_BOOT = 500


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def settings() -> dict:
    return {"group_size": F.GROUP_SIZE, "missing_edges": list(F.MISSING_EDGES), "n_dev_draws": N_DEV_DRAWS,
            "n_score_draws": N_SCORE_DRAWS, "n_boot": N_BOOT, "dev_peers": DEV_PEERS, "dev_matched": DEV_MATCHED,
            "dev_boot": DEV_BOOT, "score_peers": SCORE_PEERS, "score_matched": SCORE_MATCHED,
            "score_boot": SCORE_BOOT, "top_shares": list(TOP_SHARES), "b_family": list(B_FAMILY),
            "variant_of": VARIANT_OF, "alpha": ALPHA,
            "sweep_windows": list(SWEEP_WINDOWS), "sweep_groups": list(SWEEP_GROUPS), "sweep_peers": SWEEP_PEERS,
            "sweep_matched": SWEEP_MATCHED, "sweep_boot": SWEEP_BOOT, "n_sweep_boot": N_SWEEP_BOOT}


def _check_design() -> dict:
    if not DESIGN.exists():
        raise SystemExit("results/revision/f4/design.json missing: pre-register first")
    d = json.loads(DESIGN.read_text(encoding="utf-8"))
    if d.get("script_sha256_lf") != _sha(Path(__file__)) or d.get("module_sha256_lf") != _sha(MODULE):
        raise SystemExit("script or module differs from the one frozen in design.json")
    if d.get("settings") != json.loads(json.dumps(settings())):
        raise SystemExit("design.json settings differ from the script")
    return d


def _committed(p: Path) -> str:
    """The file must be tracked and unchanged against HEAD; returns HEAD."""
    rel = str(p.relative_to(ROOT)).replace("\\", "/")
    try:
        _git("ls-files", "--error-unmatch", rel)
    except subprocess.CalledProcessError:
        raise SystemExit(f"{rel} is not committed")
    if _git("status", "--porcelain", "--", rel):
        raise SystemExit(f"{rel} differs from the committed version")
    return _git("rev-parse", "HEAD")


# ---------------------------------------------------------------------------------------------------------------
# Score computation (label-free)
# ---------------------------------------------------------------------------------------------------------------

def scores_for_draw(kwh: np.ndarray, groups: np.ndarray, strata: np.ndarray, need: set,
                    matched_rng=None, imputed: dict | None = None) -> dict:
    """Every score of one peer partition (all rows).  ``need``: names beyond the always computed frozen C1, upward
    step and level.  ``imputed``: {"zheng_eq1": array, "linear": array} when b1 or b2 is needed."""
    y = F.peer_ratio(kwh, groups)
    down = F.scan_whole(y)
    up = F.scan_whole(-y)
    out = {"c1_frozen": down["t"], "c1_has_step": down["has_step"], "c1_tau": down["tau"],
           "d_up_t": up["t"], "up_has_step": up["has_step"], "up_tau": up["tau"], "a_level": F.level_score(y)}
    del y
    if "b3_c1_stratum_percentile" in need:
        out["b3_c1_stratum_percentile"] = F.stratum_percentile(down["t"], strata)
    if "b1_c1_imputed_zheng_eq1" in need:
        out["b1_c1_imputed_zheng_eq1"] = F.scan_whole(F.peer_ratio(imputed["zheng_eq1"], groups))["t"]
    if "b2_c1_imputed_linear" in need:
        out["b2_c1_imputed_linear"] = F.scan_whole(F.peer_ratio(imputed["linear"], groups))["t"]
    if "c_c1_matched" in need:
        gm = F.matched_groups(kwh, F.GROUP_SIZE, matched_rng)
        out["c_c1_matched"] = F.scan_whole(F.peer_ratio(kwh, gm))["t"]
    return out


# ---------------------------------------------------------------------------------------------------------------
# lock
# ---------------------------------------------------------------------------------------------------------------

def cmd_lock() -> int:
    d = json.loads(DESIGN.read_text(encoding="utf-8")) if DESIGN.exists() else {}
    if DIAGNOSIS.exists() or SCORED.exists():
        raise SystemExit("diagnosis or scoring already ran: the design cannot be re-locked")
    d.update({"script": "scripts/revision_f4_sgcc.py", "script_sha256_lf": _sha(Path(__file__)),
              "module": "src/revision/f4_sgcc.py", "module_sha256_lf": _sha(MODULE), "settings": settings(),
              "locked_at": _now()})
    DESIGN.write_text(json.dumps(d, indent=2), encoding="utf-8")
    print(json.dumps({k: d[k] for k in ("script_sha256_lf", "module_sha256_lf", "locked_at")}, indent=2))
    return 0


# ---------------------------------------------------------------------------------------------------------------
# diagnose (training split only)
# ---------------------------------------------------------------------------------------------------------------

def _quant(v) -> dict:
    v = np.asarray(v, float)
    if v.size == 0:
        return {}
    return {q: float(np.percentile(v, float(q))) for q in ("10", "25", "50", "75", "90")}


def cmd_diagnose() -> int:
    from scipy.stats import ks_2samp

    from src.data_source.config import rng
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("f4").info
    t0 = time.perf_counter()
    design = _check_design()
    if DIAGNOSIS.exists():
        raise SystemExit("diagnosis.json exists: the training-split diagnosis ran already")
    prereg = _git("rev-parse", "HEAD")
    kwh = F.load_kwh()
    n, T = kwh.shape
    tr, te = F.split(n)
    ms = F.missing_share(kwh)
    strata = F.missing_strata(ms)
    lead = F.leading_missing_days(kwh)
    imputed = {"zheng_eq1": F.impute_zheng_eq1(kwh), "linear": F.impute_interior_linear(kwh)}

    # 1. every score, label-free
    draws = []
    for d in range(N_DEV_DRAWS):
        ts = time.perf_counter()
        g = F.random_groups(n, F.GROUP_SIZE, rng(DEV_PEERS.format(draw=d)))
        need = set(B_FAMILY) | {"c_c1_matched"} if d == 0 else set()
        draws.append(scores_for_draw(kwh, g, strata, need, rng(DEV_MATCHED), imputed if d == 0 else None))
        log(f"dev draw {d}: {time.perf_counter() - ts:.1f} s")
    del imputed

    # 2. training labels only
    y = F.training_labels(tr, te)
    opened = _now()
    s0 = {k: v[tr] for k, v in draws[0].items()}
    ms_tr, st_tr, lead_tr = ms[tr], strata[tr], lead[tr]
    thief = y == 1

    res = {"label": "F4 diagnosis on the SGCC training split only (33,898 rows); pre-registered hypothesis tests",
           "design_sha256": _sha(DESIGN), "preregistration_commit": prereg,
           "training_labels_read_at": opened, "test_labels_read": False,
           "data": {"consumers": int(n), "days": int(T), "training_rows": int(len(tr)), "training_thieves": int(y.sum()),
                    "training_thief_share": float(y.mean()), "test_rows_not_labelled_here": int(len(te))}}

    # point estimates, draw 0 and over the dev draws
    score_names = ["c1_frozen", "a_level", "d_up_t", "c_c1_matched", *B_FAMILY]
    res["point_draw0"] = {k: {"auc": F.auc(s0[k], y), "ap": F.ap(s0[k], y)} for k in score_names}
    res["point_draw0"]["missing_share"] = {"auc": F.auc(ms_tr, y), "ap": F.ap(ms_tr, y)}
    res["point_draw0"]["leading_missing_days"] = {"auc": F.auc(lead_tr, y), "ap": F.ap(lead_tr, y)}
    res["point_draw0"]["c1_frozen_stratified_auc"] = F.stratified_auc(s0["c1_frozen"], y, st_tr)
    res["point_draw0"]["c1_frozen_auc_step_rows"] = F.subset_auc(s0["c1_frozen"], y, s0["c1_has_step"])
    per_draw = {k: [] for k in ("c1_frozen", "a_level", "d_up_t")}
    step_rows_auc = []
    for dr in draws:
        for k in ("c1_frozen", "a_level", "d_up_t"):
            per_draw[k].append({"auc": F.auc(dr[k][tr], y), "ap": F.ap(dr[k][tr], y)})
        step_rows_auc.append(F.subset_auc(dr["c1_frozen"][tr], y, dr["c1_has_step"][tr]))
    per_draw["c1_frozen_auc_step_rows"] = step_rows_auc
    res["per_dev_draw"] = per_draw
    res["dev_draw_mean_and_range"] = {
        k: {m: {"mean": float(np.mean([r[m] for r in v])), "min": float(np.min([r[m] for r in v])),
                "max": float(np.max([r[m] for r in v]))} for m in ("auc", "ap")}
        for k, v in per_draw.items() if k != "c1_frozen_auc_step_rows"}
    v = per_draw["c1_frozen_auc_step_rows"]
    res["dev_draw_mean_and_range"]["c1_frozen_auc_step_rows"] = {"mean": float(np.mean(v)), "min": float(np.min(v)),
                                                                 "max": float(np.max(v))}

    # 3. bootstrap over training rows (same resamples for every statistic), draw 0
    c1, has = s0["c1_frozen"], s0["c1_has_step"]
    stats = {
        "auc_c1": lambda i: F.auc(c1[i], y[i]),
        "auc_c1_step_rows": lambda i: F.subset_auc(c1[i], y[i], has[i]),
        "strat_auc_c1": lambda i: F.stratified_auc(c1[i], y[i], st_tr[i]),
        "auc_level": lambda i: F.auc(s0["a_level"][i], y[i]),
        "auc_missing_share": lambda i: F.auc(ms_tr[i], y[i]),
        "auc_up_t": lambda i: F.auc(s0["d_up_t"][i], y[i]),
        "auc_matched": lambda i: F.auc(s0["c_c1_matched"][i], y[i]),
        **{f"auc_{b}": (lambda i, b=b: F.auc(s0[b][i], y[i])) for b in B_FAMILY},
    }
    ts = time.perf_counter()
    bv = F.bootstrap(stats, len(y), y, rng(DEV_BOOT), N_BOOT)
    log(f"bootstrap: {time.perf_counter() - ts:.1f} s")
    diffs = {"diff_strat_minus_c1": bv["strat_auc_c1"] - bv["auc_c1"],
             "diff_imp1_minus_c1": bv["auc_b1_c1_imputed_zheng_eq1"] - bv["auc_c1"],
             "diff_imp2_minus_c1": bv["auc_b2_c1_imputed_linear"] - bv["auc_c1"],
             "diff_matched_minus_c1": bv["auc_matched"] - bv["auc_c1"]}
    ci_ = {k: F.ci95(v) for k, v in {**bv, **diffs}.items()}
    res["bootstrap"] = {"resamples": int(len(bv["auc_c1"])), "stream": DEV_BOOT, "ci95": ci_}

    # 4. decision (pre-registered rules, f4_sgcc.decide) and the variants to score
    dec = F.decide(ci_)
    variants = []
    for c in "acd":
        if dec[c]["supported"]:
            variants.append(VARIANT_OF[c])
    b_sel = None
    if dec["b"]["supported"]:
        b_sel = max(B_FAMILY, key=lambda b: (res["point_draw0"][b]["auc"], -B_FAMILY.index(b)))
        variants.append(b_sel)
    dec["b_selected"] = b_sel
    dec["variants_to_score"] = sorted(variants)
    res["decision"] = dec

    # 5. descriptive (pre-registered, no rule)
    up_has = s0["up_has_step"]
    desc = {
        "thief_share_with_down_step": float(y[has].mean()), "thief_share_without_down_step": float(y[~has].mean()),
        "rows_with_down_step": int(has.sum()),
        "thief_share_with_up_step": float(y[up_has].mean()), "thief_share_without_up_step": float(y[~up_has].mean()),
        "rows_with_up_step": int(up_has.sum()),
    }
    for nm, hs, tau, tt in (("down", has, s0["c1_tau"], s0["c1_frozen"]), ("up", up_has, s0["up_tau"], s0["d_up_t"])):
        pos = tau / T
        a, b = pos[hs & thief], pos[hs & ~thief]
        ks = ks_2samp(a, b)
        desc[f"{nm}_step_position"] = {"thieves_decile_counts": F.decile_hist(a), "honest_decile_counts": F.decile_hist(b),
                                       "thieves_quantiles": _quant(a), "honest_quantiles": _quant(b),
                                       "ks_statistic": float(ks.statistic), "ks_pvalue": float(ks.pvalue)}
        desc[f"{nm}_step_t"] = {"thieves_quantiles": _quant(tt[hs & thief]), "honest_quantiles": _quant(tt[hs & ~thief]),
                                "ks_statistic": float(ks_2samp(tt[hs & thief], tt[hs & ~thief]).statistic)}
    desc["missing_strata"] = {}
    for s in np.unique(st_tr):
        r = st_tr == s
        desc["missing_strata"][str(int(s))] = {
            "rows": int(r.sum()), "thieves": int(y[r].sum()), "thief_share": float(y[r].mean()),
            "c1_auc": F.subset_auc(c1, y, r), "up_t_auc": F.subset_auc(s0["d_up_t"], y, r),
            "level_auc": F.subset_auc(s0["a_level"], y, r), "share_with_down_step": float(has[r].mean())}
    desc["missing_share_quantiles"] = {"thieves": _quant(ms_tr[thief]), "honest": _quant(ms_tr[~thief])}
    desc["level_quantiles"] = {"thieves": _quant(s0["a_level"][thief]), "honest": _quant(s0["a_level"][~thief])}
    desc["leading_missing_days_quantiles"] = {"thieves": _quant(lead_tr[thief]), "honest": _quant(lead_tr[~thief])}
    res["descriptive"] = desc
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    DIAGNOSIS.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({"decision": dec, "point_draw0": res["point_draw0"], "ci95": ci_}, indent=2))
    return 0


# ---------------------------------------------------------------------------------------------------------------
# sweep (G11; training split only, descriptive)
# ---------------------------------------------------------------------------------------------------------------

def cmd_sweep() -> int:
    """For frozen C1 and every variant to score: training AUC (draw-0 style peers) against the record window (the last
    W days) and the peer group size G; the breaking point is the first setting whose AUC 95 % interval no longer lies
    above 0.5.  Runs after the diagnosis, before the variant freeze; no test label is read."""
    from src.data_source.config import rng
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("f4").info
    t0 = time.perf_counter()
    _check_design()
    if not DIAGNOSIS.exists():
        raise SystemExit("run the diagnosis first")
    if SWEEP.exists():
        raise SystemExit("sweep.json exists")
    diag = json.loads(DIAGNOSIS.read_text(encoding="utf-8"))
    variants = diag["decision"]["variants_to_score"]
    names = ["c1_frozen", *variants]
    kwh_full = F.load_kwh()
    n, T = kwh_full.shape
    tr, te = F.split(n)
    y = F.training_labels(tr, te)
    settings_ = [("window", w, F.GROUP_SIZE) for w in SWEEP_WINDOWS] + [("group", T, g) for g in SWEEP_GROUPS]
    out = {"label": "G11 sweep on the training split (descriptive, pre-registered): record window (last W days) and "
                    "peer group size; AUC with 95 % interval (bootstrap over training rows)",
           "variants": names, "rows": []}
    for kind, w, g in settings_:
        ts = time.perf_counter()
        kwh = kwh_full[:, T - w:] if w < T else kwh_full
        strata = F.missing_strata(F.missing_share(kwh))
        need = set(variants)
        imp = {"zheng_eq1": F.impute_zheng_eq1(kwh) if "b1_c1_imputed_zheng_eq1" in need else None,
               "linear": F.impute_interior_linear(kwh) if "b2_c1_imputed_linear" in need else None}
        groups = F.random_groups(n, g, rng(SWEEP_PEERS.format(size=g)))
        r = scores_for_draw(kwh, groups, strata, need, rng(SWEEP_MATCHED.format(size=g)), imp)
        sc = {k: np.asarray(r[k], float)[tr] for k in names}
        bv = F.bootstrap({k: (lambda i, s=s: F.auc(s[i], y[i])) for k, s in sc.items()}, len(y), y,
                         rng(SWEEP_BOOT.format(kind=kind, w=w, g=g)), N_SWEEP_BOOT)
        out["rows"].append({"kind": kind, "window_days": int(w), "group_size": int(g),
                            **{k: {"auc": F.auc(s, y), "auc_ci95": F.ci95(bv[k])} for k, s in sc.items()}})
        log(f"sweep {kind} W={w} G={g}: {time.perf_counter() - ts:.1f} s")
    brk = {}
    for k in names:
        for kind in ("window", "group"):
            rows = [r for r in out["rows"] if r["kind"] == kind]
            above = [r[k]["auc_ci95"][0] > 0.5 for r in rows]
            first_fail = next((r for r, a in zip(rows, above) if not a), None)
            brk[f"{k}|{kind}"] = None if first_fail is None else (
                first_fail["window_days"] if kind == "window" else first_fail["group_size"])
    out["breaking_point"] = brk
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    SWEEP.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"breaking_point": brk, "rows": out["rows"]}, indent=2))
    return 0


# ---------------------------------------------------------------------------------------------------------------
# score (once, test rows)
# ---------------------------------------------------------------------------------------------------------------

def precision_top(score, y, share) -> float:
    k = max(1, int(round(share * len(y))))
    return float(np.asarray(y)[np.argsort(-np.asarray(score), kind="stable")[:k]].mean())


def metrics(score, y) -> dict:
    from src.analytics import evaluate as V
    out = {"auc": F.auc(score, y), "ap": F.ap(score, y), "map_at_100": V.map_at_n(np.asarray(score, float), y, 100),
           "map_at_200": V.map_at_n(np.asarray(score, float), y, 200)}
    for s in TOP_SHARES:
        out[f"precision_top_{int(round(s * 100))}pct"] = precision_top(score, y, s)
    return out


def mean_range(rows, keys=("auc", "ap", "map_at_100", "map_at_200")) -> dict:
    return {k: {"mean": float(np.mean([r[k] for r in rows])), "min": float(np.min([r[k] for r in rows])),
                "max": float(np.max([r[k] for r in rows]))} for k in keys}


def cmd_score() -> int:
    from src.data_source.config import rng
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("f4").info
    t0 = time.perf_counter()
    if SCORED.exists() or RESULTS.exists():
        raise SystemExit("F4 test rows were already scored once")
    design = _check_design()
    if not DIAGNOSIS.exists():
        raise SystemExit("diagnosis.json missing: run the training-split diagnosis first")
    freeze_commit = _committed(DIAGNOSIS)
    diag = json.loads(DIAGNOSIS.read_text(encoding="utf-8"))
    variants = diag["decision"]["variants_to_score"]
    if not variants:
        SCORED.write_text(json.dumps({"scored": False, "reason": "no cause supported on the training split; "
                                      "pre-registered: no variant is scored", "at": _now(),
                                      "freeze_commit": freeze_commit}, indent=2), encoding="utf-8")
        print("no cause supported: nothing scored")
        return 0
    kwh = F.load_kwh()
    n = len(kwh)
    tr, te = F.split(n)
    strata = F.missing_strata(F.missing_share(kwh))
    need = set(variants)
    imputed = None
    if need & {"b1_c1_imputed_zheng_eq1", "b2_c1_imputed_linear"}:
        imputed = {"zheng_eq1": F.impute_zheng_eq1(kwh) if "b1_c1_imputed_zheng_eq1" in need else None,
                   "linear": F.impute_interior_linear(kwh) if "b2_c1_imputed_linear" in need else None}

    # 1. every score on every row, before any test label is read
    store = {}
    for d in range(N_SCORE_DRAWS):
        ts = time.perf_counter()
        g = F.random_groups(n, F.GROUP_SIZE, rng(SCORE_PEERS.format(draw=d)))
        r = scores_for_draw(kwh, g, strata, need, rng(SCORE_MATCHED.format(draw=d)), imputed)
        for k in ["c1_frozen", *variants]:
            store[f"{k}__d{d}"] = np.asarray(r[k], float)
        log(f"score draw {d}: {time.perf_counter() - ts:.1f} s")
    np.savez_compressed(SCORES_NPZ, test_rows=te, **store)
    written = _now()

    # 2. the test labels, once
    from src.analytics import evaluate as V
    prereg = _git("rev-parse", "revision-f4-cp1^{commit}")
    SCORED.write_text(json.dumps({"scored": True, "scores_written_at": written, "labels_opened_at": _now(),
                                  "preregistration_commit": prereg, "freeze_commit": freeze_commit,
                                  "design_sha256": _sha(DESIGN), "diagnosis_sha256": _sha(DIAGNOSIS),
                                  "variants": variants}, indent=2), encoding="utf-8")
    flags = V.sgcc_full_flags(F.SGCC_CSV)
    y = flags[te].astype(int)

    res = {"label": "F4: variants of the causes supported on the training split, scored once on the 8,474 E4 test "
                    "rows (extension designed after the E4 results were seen); frozen C1 and the stored CNN on the "
                    "same rows", "preregistration_commit": prereg, "freeze_commit": freeze_commit,
           "variants": variants,
           "data": {"test_rows": int(len(te)), "test_thieves": int(y.sum()), "test_thief_share": float(y.mean())}}
    per = {}
    for k in ["c1_frozen", *variants]:
        rows = [metrics(store[f"{k}__d{d}"][te], y) for d in range(N_SCORE_DRAWS)]
        per[k] = {"per_draw": rows, "mean_and_range": mean_range(rows)}
    res["scores"] = per
    cnn = np.load(F.CNN_SCORES)
    seeds = [k for k in cnn.files if k.startswith("seed_")]
    res["cnn"] = {"source": "results/layer3/sgcc_full/test_scores.npz",
                  "per_seed": {k: metrics(cnn[k], y) for k in seeds}}
    res["cnn"]["mean_and_range"] = mean_range(list(res["cnn"]["per_seed"].values()))

    # 3. intervals: draw 0, same resamples for every score
    sc = {k: store[f"{k}__d0"][te] for k in ["c1_frozen", *variants]}
    sc.update({f"cnn_{k}": cnn[k].astype(float) for k in seeds})
    stats = {}
    for k, s in sc.items():
        stats[f"auc|{k}"] = (lambda i, s=s: F.auc(s[i], y[i]))
        stats[f"ap|{k}"] = (lambda i, s=s: F.ap(s[i], y[i]))
    bv = F.bootstrap(stats, len(y), y, rng(SCORE_BOOT), N_BOOT)
    k_var = len(variants)
    levels = {"95": 0.95, "bonferroni": 1 - ALPHA / k_var}
    boot = {"resamples": int(len(next(iter(bv.values())))), "stream": SCORE_BOOT, "levels": levels, "ci": {}}
    for lv, p in levels.items():
        c = {}
        for k in sc:
            c[k] = {m: F.ci(bv[f"{m}|{k}"], p) for m in ("auc", "ap")}
        for v in variants:
            for ref in ["c1_frozen", *[f"cnn_{s}" for s in seeds]]:
                c[f"{v} - {ref}"] = {m: F.ci(bv[f"{m}|{v}"] - bv[f"{m}|{ref}"], p) for m in ("auc", "ap")}
        boot["ci"][lv] = c
    res["bootstrap"] = boot

    # 4. pre-registered pass / fail per variant
    prev = float(y.mean())
    verdict = {}
    for v in variants:
        vv = {}
        for lv in levels:
            c = boot["ci"][lv]
            p1 = c[v]["auc"][0] > 0.5 and c[v]["ap"][0] > prev
            p2 = c[f"{v} - c1_frozen"]["auc"][0] > 0.0
            vs_cnn = {s: ("above" if c[f"{v} - cnn_{s}"]["auc"][0] > 0 else
                          "below" if c[f"{v} - cnn_{s}"]["auc"][1] < 0 else "not distinguished") for s in seeds}
            vv[lv] = {"P1_signal": bool(p1), "P2_above_frozen_c1": bool(p2), "pass": bool(p1 and p2),
                      "auc_vs_cnn": vs_cnn}
        verdict[v] = vv
    c = boot["ci"]["95"]["c1_frozen"]
    res["frozen_c1_signal_rule_95"] = bool(c["auc"][0] > 0.5 and c["ap"][0] > prev)
    res["verdict"] = verdict
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    RESULTS.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({"verdict": verdict, "means": {k: v["mean_and_range"] for k, v in per.items()}}, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["lock", "diagnose", "sweep", "score"])
    a = ap.parse_args(argv)
    return {"lock": cmd_lock, "diagnose": cmd_diagnose, "sweep": cmd_sweep, "score": cmd_score}[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
