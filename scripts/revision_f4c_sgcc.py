"""Revision F4c: dip-then-recovery check of the "caught thief" reading on the SGCC training split (descriptive).

    python scripts/revision_f4c_sgcc.py register   # writes results/revision/f4c/preregistration.json (no score, no label)
    python scripts/revision_f4c_sgcc.py score      # [heavy] scores once; reads the training labels; results.json

The design, streams and reading rules are fixed in ``preregistration.json`` and committed (tag revision-f4c-cp1)
before ``score`` runs.  ``score`` refuses to run if the module or this script changed since registration, or if it has
already run (scored_once.json).  Everything is descriptive: F4 and F4b already read these labels in aggregate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.revision import f4_sgcc as F  # noqa: E402
from src.revision import f4c_sgcc as C  # noqa: E402

OUT = ROOT / "results" / "revision" / "f4c"
PREREG = OUT / "preregistration.json"
RESULTS = OUT / "results.json"
ONCE = OUT / "scored_once.json"
MODULE = ROOT / "src" / "revision" / "f4c_sgcc.py"

PEERS = "revision.f4c.peers/g448/{draw}"
BOOT = "revision.f4c.boot"
N_DRAWS = 3                     # draw 0 primary; draws 1-2 for stability [our choice: compute budget]
N_BOOT = 2000                   # as F4
HONEST_Q = 0.90                 # descriptive: share of thieves above the honest 90th percentile [our choice]

RULES = {
    "Q1_dip_separates": "AUC of dip over the training rows (draw 0, raw kWh), 95 % bootstrap interval: lo > 0.5 -> "
                        "thieves show the dip-then-recovery shape more than honest consumers; hi < 0.5 -> less; "
                        "else no difference shown.",
    "Q2_dip_vs_rise": "paired AUC(dip) - AUC(t_up), 95 % interval: lo > 0 -> the dip shape is more thief-specific "
                      "than the rise alone; hi < 0 -> the rise alone separates better (a preceding drop adds nothing "
                      "or dilutes); else no difference shown.",
    "Q3_drop_before_rise": "AUC of t_down_pre among rows that have an upward step, 95 % interval: lo > 0.5 -> "
                           "thieves' rises are more often preceded by a drop than honest consumers' rises; hi < 0.5 "
                           "-> less often; else no difference shown.",
    "reading": "caught-thief reading SUPPORTED if Q1 lo > 0.5 and Q3 lo > 0.5; NOT SUPPORTED if Q3 hi <= 0.5; "
               "otherwise INCONCLUSIVE.  Whatever the outcome, the result is descriptive (labels already read in "
               "aggregate by F4/F4b) and is not a validation of the simulated attack models.",
    "control": "AUC of bump (rise then fall) is reported next to dip; no rule.",
    "secondary": "the same Q1-Q3 on zero-masked kWh (F4b rule: 0-kWh days treated as missing), draw 0; reported, "
                 "no separate reading.",
    "stability": "point AUCs of dip, t_up and t_down_pre on draws 1-2 reported; no rule.",
}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_register() -> int:
    if RESULTS.exists() or ONCE.exists():
        raise SystemExit("already scored; registration is closed")
    _write(PREREG, {
        "package": "f4c", "status": "descriptive (labels of the training split already read in aggregate by F4/F4b)",
        "question": "Do labelled SGCC thieves show a drop followed later by a recovery (dip-then-recovery) more than "
                    "honest consumers, as the 'theft ended inside the record' reading predicts?",
        "data": {"file": str(F.SGCC_CSV.relative_to(ROOT).as_posix()), "rows": "Zheng training split (33,898); test "
                 "rows never labelled", "peer_groups": "random groups of 448 over all rows (E4/F4 rule)"},
        "scores": {"t_up": "largest-t upward step, whole record (f4b_sgcc.scan_up, L 14)",
                   "t_down_pre": "largest-t downward step before tau_up (frozen step_scan, L 14)",
                   "t_recovery": "largest-t upward step on the days from tau_down_pre on", "dip": "min(t_down_pre, t_recovery)", "bump (control)": "min(t_up_pre, t_fall): rise before the largest drop, then the largest drop after that rise"},
        "streams": {"peers": PEERS, "bootstrap": BOOT}, "draws": N_DRAWS, "bootstrap_resamples": N_BOOT,
        "rules": RULES,
        "hashes": {"module": _sha(MODULE), "script": _sha(Path(__file__))},
        "registered_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "head_at_registration": _git("rev-parse", "HEAD"),
    })
    print(PREREG)
    return 0


def _metrics(s: dict, y: np.ndarray, rng, n_boot: int) -> dict:
    has_up = s["has_up"]
    stats = {
        "auc_dip": lambda i: F.auc(s["dip"][i], y[i]),
        "auc_up": lambda i: F.auc(s["t_up"][i], y[i]),
        "diff_dip_minus_up": lambda i: F.auc(s["dip"][i], y[i]) - F.auc(s["t_up"][i], y[i]),
        "auc_down_pre_given_up": lambda i: F.subset_auc(s["t_down_pre"][i], y[i], has_up[i]),
        "auc_bump": lambda i: F.auc(s["bump"][i], y[i]),
    }
    point = {k: f(np.arange(len(y))) for k, f in stats.items()}
    bv = F.bootstrap(stats, len(y), y, rng, n_boot) if n_boot else {}
    return {"point": point, "ci95": {k: F.ci95(v) for k, v in bv.items()},
            "resamples": int(len(next(iter(bv.values())))) if bv else 0}


def _reading(ci: dict) -> dict:
    q1, q2, q3 = ci["auc_dip"], ci["diff_dip_minus_up"], ci["auc_down_pre_given_up"]
    tri = lambda iv, ref: "higher" if iv[0] > ref else ("lower" if iv[1] < ref else "no difference shown")
    if q1[0] > 0.5 and q3[0] > 0.5:
        verdict = "SUPPORTED"
    elif q3[1] <= 0.5:
        verdict = "NOT SUPPORTED"
    else:
        verdict = "INCONCLUSIVE"
    return {"Q1_dip_separates": tri(q1, 0.5), "Q2_dip_vs_rise": tri(q2, 0.0),
            "Q3_drop_before_rise": tri(q3, 0.5), "caught_thief_reading": verdict}


def _descriptive(s: dict, y: np.ndarray) -> dict:
    thief, honest = y == 1, y == 0
    dp = s["t_down_pre"]
    thr = float(np.quantile(dp[honest & s["has_up"]], HONEST_Q))
    def share(mask):
        return float(np.mean(mask)) if mask.size else float("nan")
    return {
        "has_upward_step_share": {"thieves": share(s["has_up"][thief]), "honest": share(s["has_up"][honest])},
        "has_drop_before_rise_share": {"thieves": share(s["has_down_pre"][thief]),
                                       "honest": share(s["has_down_pre"][honest])},
        "t_down_pre_median_given_up": {"thieves": float(np.median(dp[thief & s["has_up"]])),
                                       "honest": float(np.median(dp[honest & s["has_up"]]))},
        "t_up_median": {"thieves": float(np.median(s["t_up"][thief])), "honest": float(np.median(s["t_up"][honest]))},
        "share_above_honest_p90_of_t_down_pre": {"threshold": thr,
                                                 "thieves": share(dp[thief & s["has_up"]] > thr),
                                                 "honest": share(dp[honest & s["has_up"]] > thr)},
        "rise_position_quantiles_10_50_90": {
            "thieves": np.nanquantile(s["rise_pos"][thief], [0.1, 0.5, 0.9]).tolist(),
            "honest": np.nanquantile(s["rise_pos"][honest], [0.1, 0.5, 0.9]).tolist()},
        "dip_start_position_quantiles_10_50_90": {
            "thieves": np.nanquantile(s["dip_start_pos"][thief], [0.1, 0.5, 0.9]).tolist(),
            "honest": np.nanquantile(s["dip_start_pos"][honest], [0.1, 0.5, 0.9]).tolist()},
    }


def cmd_score() -> int:
    from src.data_source.config import rng
    if ONCE.exists():
        raise SystemExit("F4c has already been scored once (scored_once.json)")
    pre = json.loads(PREREG.read_text(encoding="utf-8"))
    if pre["hashes"] != {"module": _sha(MODULE), "script": _sha(Path(__file__))}:
        raise SystemExit("module or script changed since registration")
    t0 = time.time()
    kwh = F.load_kwh()
    n = len(kwh)
    tr, te = F.split(n)
    groups = [F.random_groups(n, F.GROUP_SIZE, rng(PEERS.format(draw=d))) for d in range(N_DRAWS)]
    from src.revision import f4b_sgcc as B
    scores = {}
    for d in range(N_DRAWS):
        s = C.shape_scores(F.peer_ratio(kwh, groups[d]))
        scores[f"raw_draw{d}"] = {k: v[tr] for k, v in s.items()}
        print(f"draw {d} scored {time.time() - t0:.0f} s", flush=True)
    s = C.shape_scores(F.peer_ratio(B.mask_low(kwh), groups[0]))
    scores["zero_masked_draw0"] = {k: v[tr] for k, v in s.items()}
    print(f"zero-masked scored {time.time() - t0:.0f} s", flush=True)
    # every score exists before any label is read
    opened = time.strftime("%Y-%m-%dT%H:%M:%S")
    y = F.training_labels(tr, te).astype(int)
    prim = _metrics(scores["raw_draw0"], y, rng(BOOT), N_BOOT)
    sec = _metrics(scores["zero_masked_draw0"], y, rng(BOOT + ".zero_masked"), N_BOOT)
    stab = {k: _metrics(scores[k], y, None, 0)["point"] for k in ("raw_draw1", "raw_draw2")}
    res = {
        "package": "f4c", "status": "descriptive", "rows": int(len(tr)), "thieves": int(y.sum()),
        "thief_share": float(y.mean()),
        "primary_raw_draw0": prim, "reading": _reading(prim["ci95"]),
        "secondary_zero_masked_draw0": sec, "secondary_reading": _reading(sec["ci95"]),
        "stability_point_auc": stab,
        "descriptive_raw_draw0": _descriptive(scores["raw_draw0"], y),
        "labels_opened_at": opened, "elapsed_s": round(time.time() - t0, 1),
        "preregistration_head": pre["head_at_registration"], "head": _git("rev-parse", "HEAD"),
    }
    _write(RESULTS, res)
    _write(ONCE, {"scored_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels_opened_at": opened,
                  "head": res["head"], "results_sha256": _sha(RESULTS)})
    print(json.dumps({"reading": res["reading"], "ci95": prim["ci95"], "point": prim["point"]}, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("register")
    sub.add_parser("score")
    a = ap.parse_args(argv)
    return {"register": cmd_register, "score": cmd_score}[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
