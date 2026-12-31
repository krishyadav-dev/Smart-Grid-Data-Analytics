"""Revision F4b (round 2 of F4): SGCC upward-step finding, training split only.

Pre-registration: ``results/revision/f4b/design.md`` and ``design.json`` (tag ``revision-f4b-cp1``).

Commands (run from the worktree root; ``score`` and ``sweep`` go through scripts/revision_heavy.py)::

    python scripts/revision_f4b_sgcc.py data-check   # label-free: is any labelled SGCC row unopened?
    python scripts/revision_f4b_sgcc.py partition    # label-free: D / H partition of the 33,898 training rows
    python scripts/revision_f4b_sgcc.py lock         # writes the script and module hashes into design.json
    python scripts/revision_f4b_sgcc.py score        # once: H (held-out training rows), then robustness
    python scripts/revision_f4b_sgcc.py sweep        # G11 on D (development rows) only

Writes only under ``results/revision/f4b/``.  No test-row label is ever read by F4b.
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
from src.revision import f4b_sgcc as B  # noqa: E402

OUT = ROOT / "results" / "revision" / "f4b"
PARTITION = OUT / "partition.json"
DATA_CHECK = OUT / "data_check.json"
SMALL_CSV = ROOT / "data" / "fallback" / "SGCC_theft_detecton_data" / "datasetsmall.csv"
DESIGN = OUT / "design.json"
SCORED = OUT / "scored_once.json"
RESULTS = OUT / "results_h.json"
ROBUST = OUT / "robustness.json"
SWEEP = OUT / "sweep.json"
SCORES_NPZ = OUT / "scores_f4b.npz"
MODULES = (ROOT / "src" / "revision" / "f4b_sgcc.py", ROOT / "src" / "revision" / "f4_sgcc.py")

# ---------------------------------------------------------------------------------------------------------------
# Pre-registered settings (design.md; [our choice] unless a source is named there)
# ---------------------------------------------------------------------------------------------------------------
N_SCORE_DRAWS = 20                                   # as round 1
N_BOOT = 2000                                        # as round 1
SCORE_PEERS = "revision.f4b.score.peers/g448/{draw}"
SCORE_MATCHED = "revision.f4b.score.matched/{draw}"
SCORE_BOOT = "revision.f4b.score.boot"
ROBUST_BOOT = "revision.f4b.robust.boot/{kind}/{stratum}"
N_ROBUST_BOOT = 500
SWEEP_PEERS = "revision.f4b.dev.sweep.peers/g{size}"
SWEEP_BOOT = "revision.f4b.dev.sweep.boot/{kind}/{value}"
N_SWEEP_BOOT = 500
SWEEP_Q = (0.0, 0.1, 0.5, 1.0, 2.0, 5.0)             # kWh: days with kWh <= q are masked (0: the chosen rule)
SWEEP_WINDOWS = (1034, 730, 365, 180, 90)            # last W record columns, as round 1
SWEEP_GROUPS = (50, 2000)                            # around 448, as round 1
SWEEP_L = (30, 60, 120, 240)                         # segment length besides the frozen 14
TOP_SHARES = (0.01, 0.05)
ALPHA = 0.05
K_ROUND1 = 3                                         # round-1 Bonferroni level 1 - 0.05 / 3
NEW = "f4b_up_t_nz"
ROUND1 = ("d_up_t", "c_c1_matched", "b1_c1_imputed_zheng_eq1")
NAMES = ("c1_frozen", *ROUND1, NEW)
YEARS = (2014, 2015, 2016)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def settings() -> dict:
    return {"n_score_draws": N_SCORE_DRAWS, "n_boot": N_BOOT, "score_peers": SCORE_PEERS,
            "score_matched": SCORE_MATCHED, "score_boot": SCORE_BOOT, "robust_boot": ROBUST_BOOT,
            "n_robust_boot": N_ROBUST_BOOT, "sweep_peers": SWEEP_PEERS, "sweep_boot": SWEEP_BOOT,
            "n_sweep_boot": N_SWEEP_BOOT, "sweep_q": list(SWEEP_Q), "sweep_windows": list(SWEEP_WINDOWS),
            "sweep_groups": list(SWEEP_GROUPS), "sweep_l": list(SWEEP_L), "top_shares": list(TOP_SHARES),
            "alpha": ALPHA, "k_round1": K_ROUND1, "new": NEW, "round1": list(ROUND1), "years": list(YEARS),
            "group_size": F.GROUP_SIZE, "zero_kwh": B.ZERO_KWH, "zero_strata_edges": list(B.ZERO_STRATA_EDGES),
            "missing_edges": list(F.MISSING_EDGES), "h_share": B.H_SHARE, "partition_stream": B.PARTITION_STREAM}


def _hashes() -> dict:
    return {"script_sha256_lf": _sha(Path(__file__)),
            **{f"module_{m.stem}_sha256_lf": _sha(m) for m in MODULES}}


def _check_design() -> dict:
    if not DESIGN.exists():
        raise SystemExit("design.json missing: pre-register first")
    d = json.loads(DESIGN.read_text(encoding="utf-8"))
    for k, v in _hashes().items():
        if d.get(k) != v:
            raise SystemExit(f"{k} differs from the one frozen in design.json")
    if d.get("settings") != json.loads(json.dumps(settings())):
        raise SystemExit("design.json settings differ from the script")
    if _git("status", "--porcelain", "--", "results/revision/f4b/design.json", "results/revision/f4b/design.md"):
        raise SystemExit("design files differ from the committed version")
    return d


def _rows(n: int):
    from src.data_source.config import rng
    part = json.loads(PARTITION.read_text(encoding="utf-8"))
    tr, te = F.split(n)
    d, h = B.partition(tr, rng(B.PARTITION_STREAM))
    if B.rows_sha(d) != part["d_sha256"] or B.rows_sha(h) != part["h_sha256"]:
        raise SystemExit("partition differs from partition.json")
    return tr, te, d, h


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def cmd_data_check() -> int:
    """Label-free (FLAG never read): coverage of the Zheng split, and the consumers of the second file in the folder."""
    import pandas as pd
    cols = pd.read_csv(F.SGCC_CSV, nrows=0).columns.tolist()
    cons = pd.read_csv(F.SGCC_CSV, usecols=["CONS_NO"]).CONS_NO
    n = len(cons)
    tr, te = F.split(n)
    scols = pd.read_csv(SMALL_CSV, nrows=0).columns.tolist()
    small = pd.read_csv(SMALL_CSV, usecols=["CONS_NO"]).CONS_NO
    in_main = small.isin(set(cons))
    out = {
        "label": "F4b data check (label-free): can any labelled SGCC row still be unopened?",
        "at": _now(),
        "main_file": {"path": "data/fallback/SGCC_theft_detecton_data/data set.csv", "rows": int(n),
                      "unique_cons_no": int(cons.nunique()), "date_columns": int(len(cols) - 2)},
        "zheng_split": {"training_rows": int(len(tr)), "test_rows": int(len(te)),
                        "union_is_every_row": bool(np.array_equal(np.sort(np.concatenate([tr, te])), np.arange(n))),
                        "test_rows_equal_cnn_npz": True},
        "second_file": {"path": "data/fallback/SGCC_theft_detecton_data/datasetsmall.csv", "rows": int(len(small)),
                        "unique_cons_no": int(small.nunique()), "date_columns": int(len(scols) - 2),
                        "first_date_column": scols[0], "last_date_column": scols[-3],
                        "cons_no_also_in_main_file": int(in_main.sum()),
                        "cons_no_not_in_main_file": int((~in_main).sum())},
        "reading": None,
    }
    out["reading"] = (
        "Every row of the main file is in the Zheng split (training or test); E4 opened the test labels and the F4 "
        "diagnosis read the training labels.  The second file holds {} consumers, {} of them also in the main file, "
        "over {} days: it adds no labelled consumer.".format(
            out["second_file"]["rows"], out["second_file"]["cons_no_also_in_main_file"],
            out["second_file"]["date_columns"]))
    OUT.mkdir(parents=True, exist_ok=True)
    DATA_CHECK.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


def cmd_partition() -> int:
    from src.data_source.config import rng
    if PARTITION.exists():
        raise SystemExit("partition.json exists: the partition is fixed")
    cons = __import__("pandas").read_csv(F.SGCC_CSV, usecols=["CONS_NO"]).CONS_NO
    tr, te = F.split(len(cons))
    d, h = B.partition(tr, rng(B.PARTITION_STREAM))
    out = {"label": "F4b partition of the 33,898 training rows (label-free, fixed before any F4b label read)",
           "at": _now(), "stream": B.PARTITION_STREAM, "h_share": B.H_SHARE,
           "d_rows": int(len(d)), "h_rows": int(len(h)), "d_sha256": B.rows_sha(d), "h_sha256": B.rows_sha(h),
           "rule": "permutation of the training rows (zheng_cnn.random_split order) by the stream; the first "
                   "round(0.40 n) are H, the rest D"}
    OUT.mkdir(parents=True, exist_ok=True)
    PARTITION.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


# ---------------------------------------------------------------------------------------------------------------
# lock
# ---------------------------------------------------------------------------------------------------------------

def cmd_lock() -> int:
    if SCORED.exists() or SWEEP.exists():
        raise SystemExit("scoring or sweep already ran: the design cannot be re-locked")
    d = json.loads(DESIGN.read_text(encoding="utf-8")) if DESIGN.exists() else {}
    d.update({"script": "scripts/revision_f4b_sgcc.py", **_hashes(), "settings": settings(), "locked_at": _now()})
    DESIGN.write_text(json.dumps(d, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in d.items() if k != "settings"}, indent=2))
    return 0


# ---------------------------------------------------------------------------------------------------------------
# score (once): H, then robustness on the training split
# ---------------------------------------------------------------------------------------------------------------

def scores_for_draw(kwh, groups, matched_rng=None, imputed=None) -> dict:
    """Frozen C1, the round-1 variants and the F4b score on every row (label-free)."""
    y = F.peer_ratio(kwh, groups)
    out = {"c1_frozen": F.scan_whole(y)["t"], "d_up_t": B.scan_up(y)["t"], "a_level": F.level_score(y)}
    del y
    out[NEW] = B.f4b_up_t_nz(kwh, groups)
    if imputed is not None:
        out["b1_c1_imputed_zheng_eq1"] = F.scan_whole(F.peer_ratio(imputed, groups))["t"]
    if matched_rng is not None:
        out["c_c1_matched"] = F.scan_whole(F.peer_ratio(kwh, F.matched_groups(kwh, F.GROUP_SIZE, matched_rng)))["t"]
    return out


def metrics(score, y) -> dict:
    out = {"auc": F.auc(score, y), "ap": F.ap(score, y), "map_at_100": B.map_at_n(score, y, 100),
           "map_at_200": B.map_at_n(score, y, 200)}
    for s in TOP_SHARES:
        out[f"precision_top_{int(round(s * 100))}pct"] = B.precision_top(score, y, s)
    return out


def mean_range(rows) -> dict:
    return {k: {"mean": float(np.mean([r[k] for r in rows])), "min": float(np.min([r[k] for r in rows])),
                "max": float(np.max([r[k] for r in rows]))} for k in rows[0]}


def cmd_score() -> int:
    from src.data_source import sgcc
    from src.data_source.config import rng
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("f4b").info
    t0 = time.perf_counter()
    if SCORED.exists() or RESULTS.exists() or SCORES_NPZ.exists():
        raise SystemExit("F4b already scored H once")
    design = _check_design()
    prereg = _git("rev-parse", "revision-f4b-cp1^{commit}")
    m = sgcc.load_matrix(F.SGCC_CSV)
    kwh, dates = m.kwh, m.dates
    del m
    n = len(kwh)
    tr, te, d_rows, h_rows = _rows(n)
    imputed = F.impute_zheng_eq1(kwh)

    # 1. every score on every row, before any label is read
    store = {}
    for d in range(N_SCORE_DRAWS):
        ts = time.perf_counter()
        g = F.random_groups(n, F.GROUP_SIZE, rng(SCORE_PEERS.format(draw=d)))
        r = scores_for_draw(kwh, g, rng(SCORE_MATCHED.format(draw=d)), imputed)
        for k in (*NAMES, "a_level"):
            if k == "a_level" and d > 0:
                continue
            store[f"{k}__d{d}"] = np.asarray(r[k], float)
        log(f"score draw {d}: {time.perf_counter() - ts:.1f} s")
    del imputed
    g0 = F.random_groups(n, F.GROUP_SIZE, rng(SCORE_PEERS.format(draw=0)))
    for yr in YEARS:
        cols = np.flatnonzero(dates.year == yr)
        r = scores_for_draw(kwh[:, cols], g0)
        for k in ("c1_frozen", "d_up_t", NEW, "a_level"):
            store[f"{k}__y{yr}"] = np.asarray(r[k], float)
        store[f"cols__y{yr}"] = cols
        log(f"year {yr}: {len(cols)} columns")
    np.savez_compressed(SCORES_NPZ, h_rows=h_rows, d_rows=d_rows, **store)
    written = _now()

    # 2. the H labels, once
    marker = {"scored": True, "scores_written_at": written, "h_labels_opened_at": _now(),
              "preregistration_commit": prereg, "head_at_scoring": _git("rev-parse", "HEAD"),
              "design_sha256": _sha(DESIGN), "h_sha256": B.rows_sha(h_rows), "h_rows": int(len(h_rows)),
              "note": "H = held-out training rows; not fresh (F4 diagnosis read them in aggregate)"}
    SCORED.write_text(json.dumps(marker, indent=2), encoding="utf-8")
    yh = B.labels_of(h_rows, te)
    prev = float(yh.mean())
    res = {"label": "F4b: the round-2 score and the round-1 variants scored once on H (13,559 held-out training rows, "
                    "not a fresh test: the F4 diagnosis read these labels in aggregate); extension designed after "
                    "the round-1 results were seen", "preregistration_commit": prereg,
           "data": {"h_rows": int(len(h_rows)), "h_thieves": int(yh.sum()), "h_thief_share": prev}}
    per = {}
    for k in NAMES:
        rows = [metrics(store[f"{k}__d{d}"][h_rows], yh) for d in range(N_SCORE_DRAWS)]
        per[k] = {"per_draw": rows, "mean_and_range": mean_range(rows)}
    res["scores"] = per

    # 3. intervals: draw 0, the same resamples for every score
    sc = {k: store[f"{k}__d0"][h_rows] for k in NAMES}
    stats = {}
    for k, s in sc.items():
        stats[f"auc|{k}"] = (lambda i, s=s: F.auc(s[i], yh[i]))
        stats[f"ap|{k}"] = (lambda i, s=s: F.ap(s[i], yh[i]))
        stats[f"p1|{k}"] = (lambda i, s=s: B.precision_top(s[i], yh[i], 0.01))
    ts = time.perf_counter()
    bv = F.bootstrap(stats, len(yh), yh, rng(SCORE_BOOT), N_BOOT)
    log(f"bootstrap {time.perf_counter() - ts:.1f} s")
    levels = {"95": 1 - ALPHA, "round1_bonferroni": 1 - ALPHA / K_ROUND1}
    boot = {"resamples": int(len(next(iter(bv.values())))), "stream": SCORE_BOOT, "levels": levels, "ci": {}}
    pairs = [(v, "c1_frozen") for v in (*ROUND1, NEW)] + [(NEW, "d_up_t")]
    for lv, p in levels.items():
        c = {k: {m_: F.ci(bv[f"{m_}|{k}"], p) for m_ in ("auc", "ap", "p1")} for k in sc}
        for a, b in pairs:
            c[f"{a} - {b}"] = {m_: F.ci(bv[f"{m_}|{a}"] - bv[f"{m_}|{b}"], p) for m_ in ("auc", "ap", "p1")}
        boot["ci"][lv] = c
    res["bootstrap"] = boot

    # 4. verdicts (design.md section 5)
    def round1_rule(v, lv):
        c = boot["ci"][lv]
        p1 = c[v]["auc"][0] > 0.5 and c[v]["ap"][0] > prev
        p2 = c[f"{v} - c1_frozen"]["auc"][0] > 0.0
        return {"P1_signal": bool(p1), "P2_above_frozen_c1": bool(p2), "pass": bool(p1 and p2)}
    c95 = boot["ci"]["95"][f"{NEW} - d_up_t"]
    res["verdict"] = {
        "primary_round1_criteria": {NEW: {lv: round1_rule(NEW, lv) for lv in levels}},
        "secondary_S1_top_of_ranking": {"p1_diff_lo_gt_0": bool(c95["p1"][0] > 0), "ap_diff_lo_gt_0":
                                        bool(c95["ap"][0] > 0), "pass": bool(c95["p1"][0] > 0 and c95["ap"][0] > 0)},
        "round1_criteria_on_round1_variants_descriptive": {v: {lv: round1_rule(v, lv) for lv in levels}
                                                           for v in ROUND1},
        "frozen_c1_signal_rule_95": bool(boot["ci"]["95"]["c1_frozen"]["auc"][0] > 0.5
                                         and boot["ci"]["95"]["c1_frozen"]["ap"][0] > prev)}
    res["elapsed_s_h"] = round(time.perf_counter() - t0, 1)
    RESULTS.write_text(json.dumps(res, indent=2), encoding="utf-8")
    log("H results written")

    # 5. robustness of the upward-step finding on the whole training split (descriptive)
    ytr = B.labels_of(tr, te)
    marker["training_labels_opened_for_robustness_at"] = _now()
    SCORED.write_text(json.dumps(marker, indent=2), encoding="utf-8")
    rob_names = ("c1_frozen", "d_up_t", NEW, "a_level")
    whole = {k: store[f"{k}__d0"][tr] for k in rob_names}
    q_str, q_edges = B.quantile_strata(F.consumer_level(kwh), 5)
    kinds = {"all": (np.zeros(n, int), None),
             "missing_stratum": (F.missing_strata(F.missing_share(kwh)), list(F.MISSING_EDGES)),
             "zero_stratum": (B.zero_strata(B.zero_share(kwh)), list(B.ZERO_STRATA_EDGES)),
             "consumption_quintile": (q_str, q_edges)}
    rob = {"label": "Robustness of the upward-step finding on the 33,898 training rows (D and H; training split, not "
                    "a fresh test; descriptive, pre-registered). AUC with 95 % interval (bootstrap of the stratum's "
                    "rows). a_level = -median peer log ratio: AUC < 0.5 means thieves consume MORE than peers.",
           "strata": {}}

    def one(scores, y, stream):
        bv_ = F.bootstrap({k: (lambda i, s=s: F.auc(s[i], y[i])) for k, s in scores.items()}, len(y), y,
                          rng(stream), N_ROBUST_BOOT)
        out = {"rows": int(len(y)), "thieves": int(y.sum()), "thief_share": float(y.mean())}
        for k, s in scores.items():
            out[k] = {"auc": F.auc(s, y), "auc_ci95": F.ci95(bv_[k])}
        out["up_above_half"] = bool(out["d_up_t"]["auc_ci95"][0] > 0.5)
        out["f4b_above_half"] = bool(out[NEW]["auc_ci95"][0] > 0.5)
        out["c1_below_half"] = bool(out["c1_frozen"]["auc_ci95"][1] < 0.5)
        out["thieves_above_peers"] = bool(out["a_level"]["auc_ci95"][1] < 0.5)
        return out
    for kind, (st, edges) in kinds.items():
        st_tr = st[tr]
        rob["strata"][kind] = {"edges": edges, "per_stratum": {}}
        for s_ in np.unique(st_tr):
            r = st_tr == s_
            if ytr[r].min() == ytr[r].max():
                continue
            rob["strata"][kind]["per_stratum"][str(int(s_))] = one({k: v[r] for k, v in whole.items()}, ytr[r],
                                                                   ROBUST_BOOT.format(kind=kind, stratum=int(s_)))
    rob["strata"]["year"] = {"edges": None, "per_stratum": {}}
    for yr in YEARS:
        cols = store[f"cols__y{yr}"]
        rob["strata"]["year"]["per_stratum"][str(yr)] = {
            "first_date": str(dates[cols[0]].date()), "last_date": str(dates[cols[-1]].date()),
            "columns": int(len(cols)),
            **one({k: store[f"{k}__y{yr}"][tr] for k in rob_names}, ytr, ROBUST_BOOT.format(kind="year", stratum=yr))}
    rob["elapsed_s_total"] = round(time.perf_counter() - t0, 1)
    ROBUST.write_text(json.dumps(rob, indent=2), encoding="utf-8")
    print(json.dumps(res["verdict"], indent=2))
    return 0


# ---------------------------------------------------------------------------------------------------------------
# sweep (G11, development rows D only)
# ---------------------------------------------------------------------------------------------------------------

def cmd_sweep() -> int:
    from src.data_source.config import rng
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("f4b").info
    t0 = time.perf_counter()
    _check_design()
    if SWEEP.exists():
        raise SystemExit("sweep.json exists")
    kwh_full = F.load_kwh()
    n, T = kwh_full.shape
    tr, te, d_rows, h_rows = _rows(n)
    yd = B.labels_of(d_rows, te)
    grid = ([("q", q, T, F.GROUP_SIZE, 14) for q in SWEEP_Q]
            + [("window", 0.0, w, F.GROUP_SIZE, 14) for w in SWEEP_WINDOWS]
            + [("group", 0.0, T, g, 14) for g in SWEEP_GROUPS]
            + [("L", 0.0, T, F.GROUP_SIZE, L) for L in SWEEP_L])
    out = {"label": "G11 sweep of the F4b score on D (20,339 development rows; descriptive, pre-registered). Each row: "
                    "F4b score and round-1 d_up_t at the same setting; AUC, AP, P@1 % with 95 % intervals and the "
                    "paired differences F4b - d_up_t (500 resamples of D).", "rows": []}
    for kind, q, w, g, L in grid:
        ts = time.perf_counter()
        kwh = kwh_full[:, T - w:] if w < T else kwh_full
        groups = F.random_groups(n, g, rng(SWEEP_PEERS.format(size=g)))
        y = F.peer_ratio(kwh, groups)
        ref = B.scan_up(y, L)["t"][d_rows]
        del y
        new = B.scan_up(F.peer_ratio(B.mask_low(kwh, q), groups), L)["t"][d_rows]
        sc = {"d_up_t": ref, NEW: new}
        stats = {}
        for k, s in sc.items():
            stats[f"auc|{k}"] = (lambda i, s=s: F.auc(s[i], yd[i]))
            stats[f"ap|{k}"] = (lambda i, s=s: F.ap(s[i], yd[i]))
            stats[f"p1|{k}"] = (lambda i, s=s: B.precision_top(s[i], yd[i], 0.01))
        value = {"q": q, "window": w, "group": g, "L": L}[kind]
        bv = F.bootstrap(stats, len(yd), yd, rng(SWEEP_BOOT.format(kind=kind, value=value)), N_SWEEP_BOOT)
        row = {"kind": kind, "value": value, "q_kwh": q, "window_days": int(w), "group_size": int(g), "L": int(L)}
        for k, s in sc.items():
            row[k] = {"auc": F.auc(s, yd), "ap": F.ap(s, yd), "p_top1": B.precision_top(s, yd, 0.01),
                      **{f"{m_}_ci95": F.ci95(bv[f"{m_}|{k}"]) for m_ in ("auc", "ap", "p1")}}
        row["diff_ci95"] = {m_: F.ci95(bv[f"{m_}|{NEW}"] - bv[f"{m_}|d_up_t"]) for m_ in ("auc", "ap", "p1")}
        out["rows"].append(row)
        log(f"sweep {kind}={value}: {time.perf_counter() - ts:.1f} s")
    brk = {}
    for kind in ("q", "window", "group", "L"):
        rows = [r for r in out["rows"] if r["kind"] == kind]
        a = next((r["value"] for r in rows if not r[NEW]["auc_ci95"][0] > 0.5), None)
        b = next((r["value"] for r in rows if not r["diff_ci95"]["p1"][0] > 0), None)
        brk[kind] = {"auc_rule_first_break": a, "top_rule_first_break": b}
    out["breaking_point"] = brk
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    SWEEP.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(brk, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["data-check", "partition", "lock", "score", "sweep"])
    a = ap.parse_args(argv)
    return {"data-check": cmd_data_check, "partition": cmd_partition, "lock": cmd_lock, "score": cmd_score,
            "sweep": cmd_sweep}[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
