"""Revision F4b development exploration (NOT pre-registered; development set D only).

    python scripts/revision_f4b_explore.py features [--draw K]   # label-free features of all 42,372 rows
    python scripts/revision_f4b_explore.py analyze  [--draw K]   # metrics on D (labels of D only)

Outputs: ``results/revision/f4b/dev/features_d{K}.npz`` (git-ignored) and ``results/revision/f4b/dev/explore_d{K}.json``.
Peer streams ``revision.f4b.dev.peers/g448/{K}`` (new).  H and test labels are never read here.
"""

from __future__ import annotations

import argparse
import json
import logging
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
DEV = OUT / "dev"
DEV_PEERS = "revision.f4b.dev.peers/g448/{draw}"


def _rows():
    part = json.loads((OUT / "partition.json").read_text(encoding="utf-8"))
    from src.data_source.config import rng
    n = 42372
    tr, te = F.split(n)
    d, h = B.partition(tr, rng(B.PARTITION_STREAM))
    assert B.rows_sha(d) == part["d_sha256"] and B.rows_sha(h) == part["h_sha256"]
    return tr, te, d, h


def cmd_features(draw: int) -> int:
    from src.data_source.config import rng
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    t0 = time.perf_counter()
    kwh = F.load_kwh()
    n = len(kwh)
    g = F.random_groups(n, F.GROUP_SIZE, rng(DEV_PEERS.format(draw=draw)))
    feats = B.features(kwh, g, log=logging.getLogger("f4b").info)
    DEV.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(DEV / f"features_d{draw}.npz", **feats)
    print(f"features draw {draw}: {time.perf_counter() - t0:.1f} s, {sorted(feats)}")
    return 0


def _metrics(s, y):
    s = np.asarray(s, float)
    return {"auc": round(F.auc(s, y), 4), "ap": round(F.ap(s, y), 4),
            "p_top1": round(B.precision_top(s, y, 0.01), 4), "p_top5": round(B.precision_top(s, y, 0.05), 4),
            "map100": round(B.map_at_n(s, y, 100), 4)}


def cmd_analyze(draw: int) -> int:
    tr, te, d, h = _rows()
    z = dict(np.load(DEV / f"features_d{draw}.npz"))
    y = B.labels_of(d, te)
    fd = {k: v[d] for k, v in z.items()}
    res = {"label": "F4b development exploration on D only (not pre-registered)", "draw": draw,
           "d_rows": int(len(d)), "d_thieves": int(y.sum()), "d_thief_share": float(y.mean()), "single": {},
           "combos": {}, "top_profile": {}}
    for k in sorted(fd):
        if fd[k].dtype == bool:
            continue
        res["single"][k] = _metrics(fd[k], y)
    for name, members in B.DEV_COMBOS.items():
        if all(m in fd for m in members):
            res["combos"][name] = _metrics(B.rank_combo([fd[m] for m in members]), y)
    # who sits at the top of d_up_t on D (thieves vs honest), label-free features
    s = fd["up_t"]
    k = int(round(0.01 * len(y)))
    top = np.argsort(-s, kind="stable")[:k]
    for nm in ("zero_share", "missing_share", "up_tau_pos", "up_delta", "up_t", "longest_zero_run",
               "zero_before_share", "level"):
        if nm in fd:
            v = fd[nm][top]
            res["top_profile"][nm] = {
                "thieves_median": float(np.median(v[y[top] == 1])) if (y[top] == 1).any() else None,
                "honest_median": float(np.median(v[y[top] == 0])),
                "all_rows_thieves_median": float(np.median(fd[nm][y == 1])),
                "all_rows_honest_median": float(np.median(fd[nm][y == 0]))}
    for nm in ("up_t", "up_t_nz", "trend_t_nz", "up_t_L60"):
        tp = np.argsort(-fd[nm], kind="stable")[:k]
        res["top_profile"][f"top1pct_of_{nm}"] = {
            "share_zero_before_eq_1": float((fd["zero_before_share"][tp] >= 0.999).mean()),
            "share_tau_in_first_10pct": float(((fd["up_tau_pos"][tp] >= 0) & (fd["up_tau_pos"][tp] < 0.1)).mean()),
            "thieves": int(y[tp].sum())}
    # paired bootstrap on D (development only): candidate - up_t
    from src.data_source.config import rng
    g = rng(f"revision.f4b.dev.boot/{draw}")
    cands = ("up_t_nz", "up_t_nz_L60", "trend_t_nz", "up_t_L60", "up_delta")
    vals = {c: {"auc": [], "ap": [], "p_top1": []} for c in ("up_t", *cands)}
    for _ in range(300):
        i = g.integers(0, len(y), len(y))
        for c in vals:
            vals[c]["auc"].append(F.auc(fd[c][i], y[i]))
            vals[c]["ap"].append(F.ap(fd[c][i], y[i]))
            vals[c]["p_top1"].append(B.precision_top(fd[c][i], y[i], 0.01))
    res["paired_minus_up_t_ci95"] = {c: {m: F.ci95(np.array(vals[c][m]) - np.array(vals["up_t"][m]))
                                         for m in ("auc", "ap", "p_top1")} for c in cands}
    res["top_profile"]["top_k"] = k
    res["top_profile"]["thieves_in_top"] = int(y[top].sum())
    (DEV / f"explore_d{draw}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["features", "analyze"])
    ap.add_argument("--draw", type=int, default=0)
    a = ap.parse_args(argv)
    return (cmd_features if a.cmd == "features" else cmd_analyze)(a.draw)


if __name__ == "__main__":
    sys.exit(main())
