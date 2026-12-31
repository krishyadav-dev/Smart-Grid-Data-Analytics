"""Revision E4: Phase 4b method C1 on the real SGCC theft labels (paper revision plan, section 4 E4).

A real-label sanity check of C1, not a validation.  Design and pre-registration:
``results/revision/e4/design.md`` (frozen in a commit before ``score`` was run).

- Data: ``data/fallback/SGCC_theft_detecton_data/data set.csv`` (Zheng et al. 2018; 42,372 consumers, daily kWh),
  read with ``sgcc.load_matrix`` as raw kWh.  Not ``zheng_preprocess``: its [0, 1] rescaling breaks C1's
  0.1 kWh floor.  The v1 pools (``sgcc.eligibility``, ``build_pools``, ``map_to_sgcc``,
  ``results/year_2024/sgcc_detector_*``) are never used.
- Split: the Zheng split of the earlier CNN check (``zheng_cnn.random_split``, seed 20261030, 20 % test,
  8,474 rows); its stored test rows (``results/layer3/sgcc_full/test_scores.npz``) are checked to be the same.
- Peers: SGCC has no DT topology, so each consumer's "DT" is a random group drawn from a new named stream.
- Method: the frozen C1 (``config/layer3_ntl_4b_frozen.yaml``: C1__t__whole) through the frozen engine
  functions of ``src/analytics/ntl_step.py``, ``exclude=None`` (no source groups exist in SGCC).

Commands (run from the worktree root)::

    python scripts/revision_e4_sgcc_c1.py facts    # label-free facts about the raw matrix
    python scripts/revision_e4_sgcc_c1.py score    # computes every score, then opens the labels once

Writes only under ``results/revision/e4/``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from src.analytics import ntl_step as S  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------
# Inputs and outputs (G1: explicit paths; the SGCC file is dataset-independent, not v1 or v2 simulation data)
# ---------------------------------------------------------------------------------------------------------------
SGCC_CSV = ROOT / "data" / "fallback" / "SGCC_theft_detecton_data" / "data set.csv"
CNN_SCORES = ROOT / "results" / "layer3" / "sgcc_full" / "test_scores.npz"
CNN_SUMMARY = ROOT / "results" / "layer3" / "sgcc_full" / "summary.json"
FROZEN_C1 = ROOT / "config" / "layer3_ntl_4b_frozen.yaml"
OUT = ROOT / "results" / "revision" / "e4"
FACTS = OUT / "data_facts.json"
DESIGN = OUT / "design.json"
OPENED = OUT / "labels_opened.json"
RESULTS = OUT / "results.json"
SCORES = OUT / "c1_scores.npz"

# ---------------------------------------------------------------------------------------------------------------
# Pre-registered settings (design.md section 3; each [our choice] unless a source is named there)
# ---------------------------------------------------------------------------------------------------------------
GROUP_SIZE = 448                 # v2 mean households per DT: 5,824 / 13 (results/final/dashboard/theft_inspection.json)
SENS_GROUP_SIZES = (50, 2000)    # sensitivity of the random peer group size
N_DRAWS = 20                     # random peer partitions at GROUP_SIZE
N_SENS_DRAWS = 5                 # random peer partitions at each sensitivity size
PEER_STREAM = "revision.e4.peers/g{size}/{draw}"
BOOT_STREAM = "revision.e4.boot"
N_BOOT = 2000
TOP_SHARES = (0.01, 0.05)        # precision in the top 1 % and 5 % of the test rows
VARIANTS = ("raw", "cleaned")    # raw kWh (primary); sgcc.feeder_preprocess (secondary)
PRIMARY = ("raw", GROUP_SIZE, "t", "whole")
CHUNK_GROUPS = 8                 # groups per engine call (memory only; peers never cross a group)
CONFIG_KEYS = [(sc, w) for w in S.WINDOWS for sc in S.SCORES]


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def frozen_c1() -> dict:
    """The frozen C1 configuration, checked against the engine's constants (nothing is re-tuned)."""
    cfg = yaml.safe_load(FROZEN_C1.read_text(encoding="utf-8"))
    st = cfg["settings"]
    if cfg["configuration"] != "C1__t__whole":
        raise SystemExit(f"frozen configuration is {cfg['configuration']}, expected C1__t__whole")
    checks = {"eps_kwh": S.EPS_KWH, "min_segment_days": S.MIN_SEGMENT_DAYS, "windows_days": S.WINDOWS}
    for k, v in checks.items():
        if st[k] != v:
            raise SystemExit(f"frozen setting {k} = {st[k]} differs from ntl_step ({v})")
    return {"configuration": cfg["configuration"], "score": "t", "window": "whole", "settings": st,
            "file_sha256": _sha256(FROZEN_C1)}


# ---------------------------------------------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------------------------------------------

def load_kwh():
    """Raw kWh matrix (consumers x days, NaN missing) in file row order; FLAG is not returned here."""
    from src.data_source import sgcc
    m = sgcc.load_matrix(SGCC_CSV)
    return m.consumer_id, m.dates, m.kwh


def zheng_test_rows(n: int) -> np.ndarray:
    """The Zheng split's test rows, checked against the rows stored with the earlier CNN test scores."""
    from src.analytics import zheng_cnn as Z
    _, te = Z.random_split(n)
    stored = np.load(CNN_SCORES)["test_rows"]
    if not np.array_equal(te, stored):
        raise SystemExit("zheng_cnn.random_split test rows differ from results/layer3/sgcc_full/test_scores.npz")
    return te


def cleaned(kwh: np.ndarray) -> np.ndarray:
    """Secondary variant: the project's kWh-preserving SGCC rule (sgcc.feeder_preprocess: leave-one-out Zheng
    Eq. (2) clip, then isolated gaps filled from the clipped neighbours; longer gaps stay missing)."""
    from src.data_source import sgcc
    return sgcc.feeder_preprocess(kwh)


# ---------------------------------------------------------------------------------------------------------------
# Peers and C1
# ---------------------------------------------------------------------------------------------------------------

def random_groups(n: int, size: int, rng: np.random.Generator) -> np.ndarray:
    """Group id per row: one permutation cut into round(n / size) groups of near-equal size (np.array_split)."""
    k = max(1, int(round(n / size)))
    g = np.empty(n, dtype=np.int64)
    for j, part in enumerate(np.array_split(rng.permutation(n), k)):
        g[part] = j
    return g


def peer_groups(n: int, size: int, draw: int) -> np.ndarray:
    from src.data_source.config import rng
    return random_groups(n, size, rng(PEER_STREAM.format(size=size, draw=draw)))


def c1_all_configs(kwh: np.ndarray, groups: np.ndarray, chunk_groups: int = CHUNK_GROUPS) -> dict:
    """``ntl_step.c1_scores(hh, groups, exclude=None)`` on every row, called on chunks of whole groups (each
    consumer's peers are its own group, so chunking changes nothing but memory).  Returns
    {(score, W): array over all rows} and {"has_step": bool array} for the whole window."""
    n = len(kwh)
    out = {k: np.full(n, np.nan) for k in CONFIG_KEYS}
    has = np.zeros(n, dtype=bool)
    ids = np.unique(groups)
    for i in range(0, len(ids), chunk_groups):
        rows = np.flatnonzero(np.isin(groups, ids[i:i + chunk_groups]))
        hh = pd.DataFrame(kwh[rows].astype(float), index=rows)
        res = S.c1_scores(hh, pd.Series(groups[rows], index=rows), None)
        for k in CONFIG_KEYS:
            out[k][rows] = res["scores"][k].to_numpy()
        has[rows] = res["scans"]["whole"]["has_step"]
    if any(np.isnan(v).any() for v in out.values()):
        raise RuntimeError("a row was not scored")
    return {"scores": out, "has_step_whole": has}


# ---------------------------------------------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------------------------------------------

def precision_top(score: np.ndarray, y: np.ndarray, share: float) -> float:
    """Precision among the top round(share x n) rows by score (stable sort: ties keep row order)."""
    k = max(1, int(round(share * len(y))))
    return float(np.asarray(y)[np.argsort(-np.asarray(score), kind="stable")[:k]].mean())


def metrics(score: np.ndarray, y: np.ndarray) -> dict:
    from sklearn.metrics import average_precision_score, roc_auc_score

    from src.analytics import evaluate as V
    score, y = np.asarray(score, float), np.asarray(y, int)
    out = {"n": int(len(y)), "thieves": int(y.sum()), "auc": float(roc_auc_score(y, score)),
           "ap": float(average_precision_score(y, score)),
           "map_at_100": V.map_at_n(score, y, 100), "map_at_200": V.map_at_n(score, y, 200)}
    for s in TOP_SHARES:
        out[f"precision_top_{int(round(s * 100))}pct"] = precision_top(score, y, s)
    return out


def bootstrap(scores: dict, y: np.ndarray, pairs: list, n_boot: int = N_BOOT) -> dict:
    """Percentile 95 % intervals of AUC and AP (consumer resampling, stream BOOT_STREAM), same resamples for every
    score, and of the paired differences ``a - b`` for (a, b) in ``pairs``."""
    from sklearn.metrics import average_precision_score, roc_auc_score

    from src.data_source.config import rng
    g = rng(BOOT_STREAM)
    n = len(y)
    vals = {k: {"auc": [], "ap": []} for k in scores}
    for _ in range(n_boot):
        idx = g.integers(0, n, n)
        yb = y[idx]
        if yb.min() == yb.max():
            continue
        for k, s in scores.items():
            vals[k]["auc"].append(roc_auc_score(yb, s[idx]))
            vals[k]["ap"].append(average_precision_score(yb, s[idx]))

    def ci(v):
        return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]

    out = {"resamples": len(next(iter(vals.values()))["auc"]), "stream": BOOT_STREAM,
           "ci95": {k: {m: ci(v[m]) for m in ("auc", "ap")} for k, v in vals.items()}, "paired_difference_ci95": {}}
    for a, b in pairs:
        out["paired_difference_ci95"][f"{a} - {b}"] = {
            m: ci(np.asarray(vals[a][m]) - np.asarray(vals[b][m])) for m in ("auc", "ap")}
    return out


def mean_range(rows: list, keys=("auc", "ap", "map_at_100", "map_at_200")) -> dict:
    return {k: {"mean": float(np.mean([r[k] for r in rows])), "min": float(np.min([r[k] for r in rows])),
                "max": float(np.max([r[k] for r in rows]))} for k in keys}


# ---------------------------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------------------------

def cmd_facts() -> int:
    """Label-free facts about the raw matrix that decide whether C1 needs an adaptation (no FLAG is read)."""
    t0 = time.perf_counter()
    ids, dates, kwh = load_kwh()
    te = zheng_test_rows(len(kwh))
    on = ~np.isnan(kwh)
    valid_days = on.sum(axis=1)
    with np.errstate(invalid="ignore"):
        med = np.nanmedian(np.where(on, kwh, np.nan), axis=1)
    present = kwh[on]
    facts = {
        "label": "label-free facts of the raw SGCC matrix (sgcc.load_matrix); FLAG not read",
        "file": str(SGCC_CSV.relative_to(ROOT)).replace("\\", "/"), "file_sha256": _sha256(SGCC_CSV),
        "consumers": int(kwh.shape[0]), "days": int(kwh.shape[1]),
        "first_day": str(dates[0].date()), "last_day": str(dates[-1].date()),
        "consumer_ids_unique": bool(len(set(ids)) == len(ids)),
        "missing_share": float(1 - on.mean()), "all_missing_rows": int((valid_days == 0).sum()),
        "negative_values": int((present < 0).sum()), "zero_share_of_present": float((present == 0).mean()),
        "max_kwh": float(present.max()),
        "cleaned_max_kwh": float(np.nanmax(cleaned(kwh))),
        "present_kwh_quantiles": {q: float(np.percentile(present, float(q))) for q in ("50", "90", "99", "99.9")},
        "consumer_median_kwh_quantiles": {q: float(np.nanpercentile(med, float(q))) for q in ("10", "25", "50", "75", "90")},
        "consumer_mean_of_median_kwh": float(np.nanmean(med)),
        "valid_days_per_consumer_quantiles": {q: float(np.percentile(valid_days, float(q))) for q in ("5", "25", "50", "75")},
        "consumers_below_2L_valid_days": int((valid_days < 2 * S.MIN_SEGMENT_DAYS).sum()),
        "test_rows": int(len(te)),
        "test_rows_match_cnn_npz": True,
        "test_all_missing_rows": int((valid_days[te] == 0).sum()),
        "test_below_2L_valid_days": int((valid_days[te] < 2 * S.MIN_SEGMENT_DAYS).sum()),
        "elapsed_s": round(time.perf_counter() - t0, 1),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    FACTS.write_text(json.dumps(facts, indent=2), encoding="utf-8")
    print(json.dumps(facts, indent=2))
    return 0


def script_sha256() -> str:
    """SHA-256 of this script with CRLF normalised to LF (checkouts may differ in line endings)."""
    return hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _check_design() -> dict:
    """The committed design must exist, name this script's settings and match this script's hash."""
    if not DESIGN.exists():
        raise SystemExit("results/revision/e4/design.json missing: freeze the design before scoring")
    d = json.loads(DESIGN.read_text(encoding="utf-8"))
    if d.get("script_sha256_lf") != script_sha256():
        raise SystemExit("this script differs from the one frozen in design.json")
    want = {"group_size": GROUP_SIZE, "sens_group_sizes": list(SENS_GROUP_SIZES), "n_draws": N_DRAWS,
            "n_sens_draws": N_SENS_DRAWS, "peer_stream": PEER_STREAM, "boot_stream": BOOT_STREAM, "n_boot": N_BOOT,
            "top_shares": list(TOP_SHARES), "variants": list(VARIANTS)}
    for k, v in want.items():
        if d["settings"].get(k) != v:
            raise SystemExit(f"design.json setting {k} = {d['settings'].get(k)} differs from the script ({v})")
    return d


def cmd_score() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("e4").info
    t0 = time.perf_counter()
    if OPENED.exists() or RESULTS.exists():
        raise SystemExit("E4 labels were already opened (scored once)")
    design = _check_design()
    c1cfg = frozen_c1()
    _, _, kwh_raw = load_kwh()
    n = len(kwh_raw)
    te = zheng_test_rows(n)
    data = {"raw": kwh_raw, "cleaned": cleaned(kwh_raw)}
    on_raw = ~np.isnan(kwh_raw)
    for v, x in data.items():
        if (x[~np.isnan(x)] < 0).any():
            raise SystemExit(f"{v}: negative kWh")

    # 1. every score, before any label is read
    runs = [("raw", GROUP_SIZE, d) for d in range(N_DRAWS)] + [("cleaned", GROUP_SIZE, d) for d in range(N_DRAWS)]
    runs += [(v, g, d) for g in SENS_GROUP_SIZES for v in VARIANTS for d in range(N_SENS_DRAWS)]
    store, has_step, timing = {}, {}, {}
    for v, g, d in runs:
        ts = time.perf_counter()
        groups = peer_groups(n, g, d)
        r = c1_all_configs(data[v], groups)
        for (sc, w), s in r["scores"].items():
            store[f"{v}|g{g}|d{d}|{sc}|{w}"] = s.astype(np.float64)
        has_step[f"{v}|g{g}|d{d}"] = r["has_step_whole"]
        timing[f"{v}|g{g}|d{d}"] = round(time.perf_counter() - ts, 1)
        log(f"C1 {v} g{g} draw {d}: {timing[f'{v}|g{g}|d{d}']} s")
    valid_days = on_raw.sum(axis=1)
    zero_share = np.where(on_raw, kwh_raw == 0, False).sum(axis=1) / np.maximum(valid_days, 1)
    refs = {"missing_share": 1 - valid_days / kwh_raw.shape[1], "zero_share_of_present": zero_share}
    cnn = np.load(CNN_SCORES)
    cnn_seeds = [k for k in cnn.files if k.startswith("seed_")]
    np.savez_compressed(SCORES, test_rows=te, **{k.replace("|", "__"): s for k, s in store.items()})
    scored_at = time.strftime("%Y-%m-%dT%H:%M:%S")

    # 2. labels opened once
    from src.analytics import evaluate as V
    OPENED.write_text(json.dumps({"opened_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "scores_written_at": scored_at,
                                  "design_sha256": _sha256(DESIGN)}), encoding="utf-8")
    flags = V.sgcc_full_flags(SGCC_CSV)
    if len(flags) != n:
        raise SystemExit("FLAG column and matrix rows differ")
    y = flags[te]

    res = {"label": "E4: frozen C1 (C1__t__whole) on real SGCC labels, Zheng split test rows, random peer groups; "
                    "a real-label sanity check, not a validation; after review",
           "design": {"file": "results/revision/e4/design.json", "sha256": _sha256(DESIGN),
                      "frozen_c1": c1cfg, "preregistered_at": design.get("frozen_at")},
           "data": {"file": str(SGCC_CSV.relative_to(ROOT)).replace("\\", "/"), "consumers": int(n),
                    "days": int(kwh_raw.shape[1]), "test_rows": int(len(te)), "test_thieves": int(y.sum()),
                    "test_thief_share": float(y.mean()), "all_thieves": int(flags.sum())},
           "timing_s": timing}

    # primary and secondary: per draw, mean and range
    per = {}
    for v in VARIANTS:
        for g in (GROUP_SIZE, *SENS_GROUP_SIZES):
            nd = N_DRAWS if g == GROUP_SIZE else N_SENS_DRAWS
            for sc, w in CONFIG_KEYS:
                rows = [metrics(store[f"{v}|g{g}|d{d}|{sc}|{w}"][te], y) for d in range(nd)]
                per[f"{v}|g{g}|{sc}|{w}"] = {"per_draw": rows, "mean_and_range": mean_range(rows)}
    res["c1"] = per
    res["primary"] = {"key": "raw|g448|t|whole", **per["raw|g448|t|whole"]["mean_and_range"]}
    res["secondary_cleaned"] = {"key": "cleaned|g448|t|whole", **per["cleaned|g448|t|whole"]["mean_and_range"]}

    # CNN on the same rows (stored scores of the earlier, once-scored run)
    res["cnn"] = {"source": "results/layer3/sgcc_full/test_scores.npz",
                  "per_seed": {k: metrics(cnn[k], y) for k in cnn_seeds}}
    res["cnn"]["mean_and_range"] = mean_range(list(res["cnn"]["per_seed"].values()))
    summ = json.loads(CNN_SUMMARY.read_text(encoding="utf-8"))
    res["cnn"]["auc_matches_summary"] = {k: abs(res["cnn"]["per_seed"][k]["auc"] - summ["seeds"][k[5:]]["test"]["auc"])
                                         < 1e-9 for k in cnn_seeds}

    # bootstrap: draw 0 of the primary and of the cleaned variant against each CNN seed, same resamples
    bs = {"c1_raw_d0": store["raw|g448|d0|t|whole"][te], "c1_cleaned_d0": store["cleaned|g448|d0|t|whole"][te],
          **{f"cnn_{k}": cnn[k].astype(float) for k in cnn_seeds}}
    pairs = [(c, f"cnn_{k}") for c in ("c1_raw_d0", "c1_cleaned_d0") for k in cnn_seeds]
    res["bootstrap"] = bootstrap(bs, y, pairs)

    # descriptive references and the located-step split (pre-registered, descriptive)
    res["references_descriptive"] = {k: metrics(v[te], y) for k, v in refs.items()}
    res["references_descriptive"]["random_ap_equals_prevalence"] = float(y.mean())
    hs = has_step["raw|g448|d0"][te]
    res["located_step_raw_d0"] = {"test_rows_with_step": int(hs.sum()), "test_rows_without_step": int((~hs).sum()),
                                  "thief_share_with_step": float(y[hs].mean()) if hs.any() else None,
                                  "thief_share_without_step": float(y[~hs].mean()) if (~hs).any() else None}
    res["c1_all_consumers_raw_d0_descriptive"] = metrics(store["raw|g448|d0|t|whole"], flags)
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    RESULTS.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({"primary": res["primary"], "secondary_cleaned": res["secondary_cleaned"],
                      "cnn": res["cnn"]["mean_and_range"], "elapsed_s": res["elapsed_s"]}, indent=2))
    return 0


def cmd_time(rows: int) -> int:
    """Engine timing on a label-free subset (stream revision.e4.timing; scores are discarded)."""
    from src.data_source.config import rng
    _, _, kwh = load_kwh()
    sub = np.sort(rng("revision.e4.timing").choice(len(kwh), rows, replace=False))
    t0 = time.perf_counter()
    c1_all_configs(kwh[sub], random_groups(rows, GROUP_SIZE, rng("revision.e4.timing/groups")))
    print(json.dumps({"rows": rows, "seconds": round(time.perf_counter() - t0, 1)}))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("facts")
    sub.add_parser("score")
    t = sub.add_parser("time")
    t.add_argument("--rows", type=int, default=4480)
    a = ap.parse_args(argv)
    return {"facts": cmd_facts, "score": cmd_score}.get(a.cmd, lambda: cmd_time(a.rows))()


if __name__ == "__main__":
    sys.exit(main())
