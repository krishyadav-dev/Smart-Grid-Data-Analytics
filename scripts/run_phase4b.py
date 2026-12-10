"""Phase 4b: an improved per-customer theft detector, chosen out of sample on the v2 draw and tested once on
injection 3 (design ``results/final/phase4/phase4b_design.md``; owner approval with changes 2026-12-02, recorded in
``results/final/phase4/progress.json``).

Engine steps read only engine inputs (consumer daily energy from the Phase 2 head-end path, the DT meters' energy
at lambda_true 0 / 2 / 4 %, the head-end roster, the source-group exclusion mask, the frozen Stage 5 detector's
outputs).  Evaluator steps read labels through :mod:`src.analytics.evaluate` only.

Subcommands (PowerShell: ``venv\\Scripts\\python scripts\\run_phase4b.py <command>``):

- ``dev-scores``: engine.  Every candidate's household scores on the v2 draw at each month-end July-December
  (data from 1 January to that day) -> ``results/layer3_v2/ntl_4b/dev_scores.npz``.
- ``select``: evaluator.  In-sample metrics of every configuration (with false alarms and intervals), the nested
  out-of-sample selection (4 source-group folds x leave one attack out) and the configuration the same rule picks
  on all development data -> ``results/final/phase4/phase4b_development.json``.
- ``freeze``: writes ``config/layer3_ntl_4b_frozen.yaml`` from the selection (commit it with the pre-registration).
- ``inj3-baseline``: engine.  The frozen Stage 5 detector (``config/layer3_ntl_params_v2.yaml``), test phase only,
  on injection 3's head-end archive -> ``results/layer3_v2/ntl_inj3/jokar_test.npz``.
- ``inj3-method``: engine.  The frozen method on injection 3 at lambda_true 0 / 2 / 4 %
  -> ``results/layer3_v2/ntl_inj3/method_scores.npz``.
- ``inj3-open``: evaluator, once.  Opens injection 3's labels and writes ``results/final/phase4/test_results.json``.
- ``rehearse-addendum`` / ``inj3-addendum``: evaluator.  Descriptive addendum added after the results (owner decision 3
  at Checkpoint 4): cluster-bootstrap intervals for the pooled AP and pooled recall at precision 0.5.  The second
  command reads injection 3's labels once more, by owner decision; its code is committed first.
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
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from src.analytics import evaluate as V  # noqa: E402
from src.analytics import ntl_detector as D  # noqa: E402
from src.analytics import ntl_engine as N  # noqa: E402
from src.analytics import ntl_step as S  # noqa: E402
from src.data_source import config  # noqa: E402

import run_layer3_ntl_inj2 as R  # noqa: E402

R.set_dataset("v2")
NTL = ROOT / "results" / "layer3_v2" / "ntl"
DEV = ROOT / "results" / "layer3_v2" / "ntl_4b"
INJ3 = ROOT / "results" / "layer3_v2" / "ntl_inj3"
PHASE4 = ROOT / "results" / "final" / "phase4"
PROGRESS = PHASE4 / "progress.json"
ROSTER = ROOT / "config" / "consumer_roster_v2.csv"
FROZEN = ROOT / "config" / "layer3_ntl_4b_frozen.yaml"
STAGE5_PARAMS = ROOT / "config" / "layer3_ntl_params_v2.yaml"
DEV_HH = NTL / "hes_archive" / "household_daily.parquet"
DEV_SCORES = DEV / "dev_scores.npz"
DEV_RESULTS = PHASE4 / "phase4b_development.json"
INJ3_HH = INJ3 / "hes_archive" / "household_daily.parquet"
INJ3_AMI = INJ3 / "hes_archive" / "ami"
INJ3_BASELINE = INJ3 / "jokar_test.npz"
INJ3_METHOD = INJ3 / "method_scores.npz"
INJ3_OPENED = INJ3 / "labels_opened.json"
TEST_RESULTS = PHASE4 / "test_results.json"
DEV_LABELS = ROOT / "results" / "year_2024_v2"           # the v2 draw (development; evaluator reads it)

CUTOFFS = tuple(str(p.end_time.date()) for p in pd.period_range("2024-07", "2024-12", freq="M"))
DEC = CUTOFFS[-1]
LAMBDAS = (0, 2, 4)                                      # lambda_true in %: the dataset's balance is 0
FOLDS = V.ENERGY_THEFT                                   # primary: macro over h1-h4
TEST_WINDOW = R.WINDOWS["test"]
N_BOOT = V.F4_RESAMPLES
N_GROUP_FOLDS = 4
STREAMS = {"select": "phase4.select/v2", "dev_boot": "phase4.dev.boot", "test_boot": "phase4.inj3.boot"}
SEP = "__"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _progress(key: str, value) -> None:
    p = _load(PROGRESS)
    p.setdefault("phase_4b", {})[key] = value
    PROGRESS.write_text(json.dumps(p, indent=2), encoding="utf-8")


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def _committed(path: Path) -> bool:
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", str(path)], cwd=ROOT, capture_output=True)
    clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(path)], cwd=ROOT)
    return tracked.returncode == 0 and clean.returncode == 0


# --------------------------------------------------------------------------
# Configurations (design section 5; C2-lin added by the owner 2026-12-02)
# --------------------------------------------------------------------------

def base_settings(kind: str) -> list[str]:
    return [SEP.join((kind, sc, w)) for sc in S.SCORES for w in S.WINDOWS]


def configurations() -> list[str]:
    """C0, C1 (6), C2 (6), C2-lin (6), C3a = {C0, C2x} (12), C3b = {C0, C1, C2x} (12): 42 plus C0.  Order = the
    tie-break (the earlier wins; C0 first, so "no improvement" wins a tie)."""
    c2x = base_settings("C2") + base_settings("C2lin")
    return ["C0", *base_settings("C1"), *c2x, *[f"C3a{SEP}{c}" for c in c2x], *[f"C3b{SEP}{c}" for c in c2x]]


def needs_balance(name: str) -> bool:
    return "C2" in name


TWIN = "twin:"


def components(name: str) -> list[str]:
    """The base components of a configuration (C0 and the C1 / C2 / C2-lin settings).  ``twin:<name>``: the same
    configuration with its C1 component scored with same-source peers kept (descriptive only, never selectable)."""
    if name.startswith(TWIN):
        return [c.replace("C1" + SEP, "C1twin" + SEP) for c in components(name[len(TWIN):])]
    if name.startswith(("C3a", "C3b")):
        _, kind, sc, w = name.split(SEP)
        return ["C0", *([SEP.join(("C1", sc, w))] if name.startswith("C3b") else []), SEP.join((kind, sc, w))]
    return [name]


# --------------------------------------------------------------------------
# Engine: candidate scores
# --------------------------------------------------------------------------

def _dt_days(lambdas) -> dict:
    """lambda_true (%) -> days x DT metered energy (kWh) from the theft-independent DT inputs."""
    return {lam: N.daily(pd.read_parquet(NTL / f"lambda_true_{lam}" / "dt_meter_kwh.parquet")) for lam in lambdas}


def _cutoff_job(hh_full, idx, exclude, dt_days, cut, kinds):
    from threadpoolctl import threadpool_limits
    with threadpool_limits(1):
        t0 = time.perf_counter()
        hh = hh_full.loc[:, :pd.Timestamp(cut)]
        out = {}
        c1 = S.c1_scores(hh, idx, exclude)
        for (sc, w), s in c1["scores"].items():
            out[SEP.join(("C1", sc, w, cut))] = s.to_numpy()
        for w in S.WINDOWS:
            out[SEP.join(("tau", w, cut))] = c1["scans"][w]["t"]["tau"]
        if "C1twin" in kinds:
            for (sc, w), s in S.c1_scores(hh, idx, None)["scores"].items():
                out[SEP.join(("C1twin", sc, w, cut))] = s.to_numpy()
        for lam, dt_day in dt_days.items():
            if not {"C2", "C2lin"} & set(kinds):
                break
            bal = S.dt_balance(dt_day, hh, idx)
            for kind, e in (("C2", None), ("C2lin", dt_day)):
                if kind in kinds:
                    for (sc, w), s in S.c2_scores(hh, idx, c1["scans"], bal, e).items():
                        out[SEP.join((kind, str(lam), sc, w, cut))] = s.to_numpy()
        return cut, out, time.perf_counter() - t0


def engine_scores(hh_path: Path, out_path: Path, kinds=("C1", "C1twin", "C2", "C2lin"), lambdas=LAMBDAS) -> dict:
    """Household scores of the requested component kinds at every cut-off, plus each household's online days per
    month (from the same daily energies).  Engine inputs only."""
    from joblib import Parallel, delayed
    t0 = time.perf_counter()
    idx = N.read_roster_index(ROSTER)
    hh_full = N.read_household_daily(hh_path).reindex(idx.index)
    if hh_full.shape[1] != 366 or hh_full.isna().all(axis=1).any():
        raise SystemExit("STOP: the household daily matrix is not a full year for every roster household")
    exclude = S.same_source_mask(idx.index)
    dt_days = _dt_days(lambdas)
    missing = set(idx.unique()) - set(dt_days[lambdas[0]].columns)
    if missing:
        raise SystemExit(f"STOP: DTs without DT-meter energy: {sorted(missing)}")
    res = Parallel(n_jobs=min(len(CUTOFFS), R.N_JOBS), verbose=5)(
        delayed(_cutoff_job)(hh_full, idx, exclude, dt_days, c, tuple(kinds)) for c in CUTOFFS)
    arrays = {k: v for _, o, _ in res for k, v in o.items()}
    days = pd.DatetimeIndex(hh_full.columns)
    on = ~np.isnan(hh_full.to_numpy(float))
    for m in range(7, 13):
        arrays[f"online{SEP}{m}"] = on[:, np.asarray(days.month == m)].sum(axis=1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_path, ids=np.array(idx.index, dtype="U12"), **arrays)
    return {"file": str(out_path.relative_to(ROOT)), "sha256": sha256(out_path), "arrays": len(arrays),
            "input_sha256": sha256(hh_path), "kinds": list(kinds), "lambdas_true_pct": list(lambdas),
            "cutoffs": list(CUTOFFS), "job_s": {c: round(s, 1) for c, _, s in res},
            "elapsed_s": round(time.perf_counter() - t0, 1)}


def cmd_dev_scores(args) -> int:
    rec = engine_scores(DEV_HH, DEV_SCORES)
    rec["source"] = "v2 draw, consumer data from the Phase 2 head-end path (Phase 4a archive)"
    (DEV / "dev_scores.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    _progress("dev_scores", {"done": time.strftime("%Y-%m-%dT%H:%M:%S"), **{k: rec[k] for k in ("file", "sha256",
                                                                                            "elapsed_s")}})
    print(json.dumps(rec, indent=2))
    return 0


# --------------------------------------------------------------------------
# Scores of a configuration (household level and monthly lists)
# --------------------------------------------------------------------------

class Scores:
    """Household scores of every configuration for one data set: the component store (engine output), the C0
    day flags (frozen Stage 5 detector, ``update``, ungated) and a lambda_true for the balance components."""

    def __init__(self, store: dict, c0_path: Path, lam: int = 0):
        self.store, self.lam = store, lam
        self.ids = [str(x) for x in store["ids"]]
        c0_ids, self.days, arr = R._load_phase(c0_path)
        pos = pd.Index([str(x) for x in c0_ids]).get_indexer(self.ids)
        if (pos < 0).any():
            raise SystemExit("STOP: the C0 households are not the roster's")
        self.c0 = {k: {"flag": arr["update", k]["flag"][pos], "score": arr["update", k]["score"][pos]}
                   for k in D.LOO_FOLDS}
        self._month_c0 = {}
        self.online = {m: store[f"online{SEP}{m}"] for m in range(7, 13)}
        self.cut_of = {m: CUTOFFS[m - 7] for m in range(7, 13)}

    def with_lambda(self, lam: int) -> "Scores":
        s = object.__new__(Scores)
        s.__dict__.update(self.__dict__)
        s.lam = lam
        return s

    def c0_share(self, k: str) -> np.ndarray:
        f = self.c0[k]["flag"]
        on = f >= 0
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where(on.any(axis=1), (f == 1).sum(axis=1) / on.sum(axis=1), np.nan)

    def keep(self, k: str, y: np.ndarray) -> np.ndarray:
        """Households scored in fold ``k``: a defined target and a C0 score (a household without any scored online
        July-December day has none and is left out for every method alike, as in Stage 5)."""
        return ~np.isnan(y) & ~np.isnan(self.c0_share(k))

    def c0_month(self, k: str, m: int) -> tuple:
        if (k, m) not in self._month_c0:
            ms = V.monthly_shares(self.c0[k]["flag"], self.c0[k]["score"], self.days)
            self._month_c0.update({(k, mm): v for mm, v in ms.items()})
        return self._month_c0[k, m]

    def component(self, name: str, cut: str) -> np.ndarray:
        kind, sc, w = name.split(SEP)
        key = SEP.join((kind, sc, w, cut)) if kind in ("C1", "C1twin") else SEP.join((kind, str(self.lam), sc, w, cut))
        return self.store[key]

    def household(self, name: str, k: str) -> np.ndarray:
        """July-December household score (data to 31 December), attack fold ``k`` (C0's model differs by fold)."""
        parts = [self.c0_share(k) if c == "C0" else self.component(c, DEC) for c in components(name)]
        return parts[0] if len(parts) == 1 else S.rank_average(*[np.nan_to_num(p, nan=-1.0) for p in parts])

    def month(self, name: str, k: str, m: int) -> dict:
        """Month ``m``'s list inputs: primary score (data to the month's end), tie-break, eligibility."""
        share, mean, n = self.c0_month(k, m)
        if name == "C0":                                 # Stage 5 / evaluator convention (precision_at_budgets)
            return {"primary": share, "tie": mean, "eligible": n > 0}
        comps = components(name)
        parts = [np.nan_to_num(share, nan=-1.0) if c == "C0" else self.component(c, self.cut_of[m]) for c in comps]
        prim = parts[0] if len(parts) == 1 else S.rank_average(*parts)
        elig = self.online[m] > 0
        if "C0" in comps:
            elig = elig & (n > 0)
        return {"primary": prim, "tie": np.zeros(len(prim)), "eligible": elig}


# --------------------------------------------------------------------------
# Evaluator: metrics of one configuration
# --------------------------------------------------------------------------

class Targets:
    """Fold and month targets over the roster households (evaluator)."""

    def __init__(self, labels: pd.DataFrame, ids: list):
        self.labels, self.ids = labels, ids
        self.y = {k: V.fold_targets(labels, ids, (k,), TEST_WINDOW).to_numpy() for k in D.LOO_FOLDS}
        self.ym = {(k, m): V.month_targets(labels, ids, (k,), pd.Timestamp(CUTOFFS[m - 7])).to_numpy()
                   for k in D.LOO_FOLDS for m in range(7, 13)}


def config_point(sc: Scores, tg: Targets, name: str, folds=FOLDS, counts=None) -> dict:
    """AP, recall at precision 0.5 and the 1 % budget metrics of one configuration per fold, with the macro and
    pooled summaries.  ``counts``: (B, n) cluster-bootstrap multiplicities (None: the point estimate only)."""
    per, hs, lists = {}, {}, {}
    for k in folds:
        s = sc.household(name, k)
        keep = sc.keep(k, tg.y[k])
        if np.isnan(s[keep]).any():
            raise SystemExit(f"STOP: {name} fold {k}: a scored household has no score")
        hs[k] = (tg.y[k][keep], s[keep], np.flatnonzero(keep))
        ap, r05 = V.weighted_pr(hs[k][0], hs[k][1], np.ones(int(keep.sum())))
        lists[k] = V.inspection_lists([{**sc.month(name, k, m), "online_days": sc.online[m], "y": tg.ym[k, m]}
                                       for m in range(7, 13)])
        bm = V.budget_metrics(lists[k])
        per[k] = {"average_precision": float(ap[0]), "recall_at_precision_0.5": float(r05[0]),
                  "positives": int(hs[k][0].sum()), "scored": int(keep.sum()), "budget_1pct": bm,
                  "precision_at_1pct_wilson": V.wilson(bm["tp"], bm["inspected"])}
    yy = np.concatenate([hs[k][0] for k in folds])
    ss = np.concatenate([hs[k][1] for k in folds])
    pap, pr05 = V.weighted_pr(yy, ss, np.ones(len(yy)))
    tot = {key: sum(per[k]["budget_1pct"][key] for k in folds) for key in
           ("tp", "inspected", "honest_days_inspected", "honest_online_days", "thieves_found")}
    out = {"per_fold": per,
           "macro": {"average_precision": float(np.mean([per[k]["average_precision"] for k in folds])),
                     "recall_at_precision_0.5": float(np.mean([per[k]["recall_at_precision_0.5"] for k in folds])),
                     "precision_at_1pct": float(np.mean([per[k]["budget_1pct"]["precision"] for k in folds]))},
           "pooled": {"average_precision": float(pap[0]), "recall_at_precision_0.5": float(pr05[0]),
                      "precision_at_1pct": V.wilson(tot["tp"], tot["inspected"]),
                      "honest_day_rate_at_1pct": V.wilson(round(tot["honest_days_inspected"]),
                                                          round(tot["honest_online_days"])),
                      "inspections_per_thief_at_1pct": tot["inspected"] / tot["thieves_found"]
                      if tot["thieves_found"] else None,
                      "inspections": tot["inspected"], "thieves_found": tot["thieves_found"], "tp": tot["tp"]}}
    if counts is not None:
        out["_boot"] = boot_config(hs, lists, counts, folds)
    return out


def boot_config(hs: dict, lists: dict, counts: np.ndarray, folds) -> dict:
    """Per resample: macro AP, macro recall at precision 0.5, macro precision at 1 %, pooled honest-day rate and
    inspections per thief (arrays of length B)."""
    b = len(counts)
    ap = np.full((len(folds), b), np.nan)
    r05 = np.full((len(folds), b), np.nan)
    prec = np.full((len(folds), b), np.nan)
    hd_n = np.zeros(b)
    hd_d = np.zeros(b)
    ins = np.zeros(b)
    found = np.zeros(b)
    for i, k in enumerate(folds):
        y, s, pos = hs[k]
        ap[i], r05[i] = V.weighted_pr(y, s, counts[:, pos])
        for r in range(b):
            bm = V.budget_metrics(lists[k], counts[r])
            prec[i, r] = bm["precision"] if bm["precision"] is not None else np.nan
            hd_n[r] += bm["honest_days_inspected"]
            hd_d[r] += bm["honest_online_days"]
            ins[r] += bm["inspected"]
            found[r] += bm["thieves_found"]
    with np.errstate(invalid="ignore", divide="ignore"):
        return {"macro_ap": np.nanmean(ap, axis=0), "macro_r05": np.nanmean(r05, axis=0),
                "macro_p1": np.nanmean(prec, axis=0), "honest_day_rate": hd_n / hd_d,
                "inspections_per_thief": np.where(found > 0, ins / np.where(found > 0, found, 1), np.nan)}


def ci_block(point: dict, boot: dict) -> dict:
    return {"macro_average_precision": V.percentile_ci(boot["macro_ap"]),
            "macro_recall_at_precision_0.5": V.percentile_ci(boot["macro_r05"]),
            "macro_precision_at_1pct": V.percentile_ci(boot["macro_p1"]),
            "pooled_honest_day_rate_at_1pct": V.percentile_ci(boot["honest_day_rate"]),
            "pooled_inspections_per_thief_at_1pct": V.percentile_ci(boot["inspections_per_thief"])}


def cluster_counts(ids, n_boot: int, stream: str) -> tuple[np.ndarray, pd.Series]:
    src = V.load_source_groups(DEV_LABELS).reindex(ids)
    if src.isna().any():
        raise SystemExit("STOP: a household has no source group")
    codes, uniq = pd.factorize(src)
    rng = config.rng(stream)
    return np.stack([V.cluster_counts(codes, len(uniq), rng) for _ in range(n_boot)]), src


def compact(res: dict) -> dict:
    """A configuration's record without the per-resample arrays and the per-month detail."""
    out = {k: v for k, v in res.items() if k != "_boot"}
    out["per_fold"] = {k: {**{kk: vv for kk, vv in v.items() if kk != "budget_1pct"},
                           "budget_1pct": {kk: v["budget_1pct"][kk] for kk in
                                           ("tp", "inspected", "precision", "honest_day_rate", "thieves_found",
                                            "inspections_per_thief", "inspections_per_true_positive")}}
                       for k, v in res["per_fold"].items()}
    return out


# --------------------------------------------------------------------------
# Nested out-of-sample selection (design section 5)
# --------------------------------------------------------------------------

def group_folds(src: pd.Series) -> tuple[np.ndarray, dict]:
    """The 56 source groups shuffled with stream phase4.select/v2 and cut into 4 folds of 14."""
    uniq = sorted(src.unique())
    perm = config.rng(STREAMS["select"]).permutation(len(uniq))
    per = len(uniq) // N_GROUP_FOLDS
    fold_of = {uniq[p]: min(i // per, N_GROUP_FOLDS - 1) for i, p in enumerate(perm)}
    return src.map(fold_of).to_numpy(), {g: sorted(s for s, f in fold_of.items() if f == g)
                                        for g in range(N_GROUP_FOLDS)}


def nested_selection(sc: Scores, tg: Targets, cfgs: list[str], gfold: np.ndarray, counts: np.ndarray) -> dict:
    from scipy.stats import rankdata
    n = len(sc.ids)
    hs = {(c, k): sc.household(c, k) for c in cfgs for k in FOLDS}
    pct = {key: rankdata(v, method="average") / n for key, v in hs.items()}
    chosen, held = {}, {k: [] for k in FOLDS}
    detail = {}
    for g in range(N_GROUP_FOLDS):
        ap_train = {}
        for k in FOLDS:
            keep = sc.keep(k, tg.y[k]) & (gfold != g)
            for c in cfgs:
                ap_train[c, k] = float(V.weighted_pr(tg.y[k][keep], hs[c, k][keep], np.ones(int(keep.sum())))[0][0])
        for k in FOLDS:
            others = [k2 for k2 in FOLDS if k2 != k]
            obj = np.array([np.mean([ap_train[c, k2] for k2 in others]) for c in cfgs])
            best = cfgs[int(np.argmax(obj))]                 # ties: the earlier configuration
            chosen[g, k] = best
            test = sc.keep(k, tg.y[k]) & (gfold == g)
            pos = np.flatnonzero(test)
            held[k].append((tg.y[k][pos], pct[best, k][pos], pos))
            hap = V.weighted_pr(tg.y[k][pos], pct[best, k][pos], np.ones(len(pos)))[0][0]
            detail[f"group_fold_{g}|{k}"] = {"chosen": best, "train_objective": float(obj.max()),
                                             "train_objective_C0": float(obj[0]),
                                             "held_out_ap": None if np.isnan(hap) else float(hap),
                                             "held_out_positives": int(tg.y[k][pos].sum())}
    per, boot = {}, []
    for k in FOLDS:
        y = np.concatenate([h[0] for h in held[k]])
        s = np.concatenate([h[1] for h in held[k]])
        pos = np.concatenate([h[2] for h in held[k]])
        per[k] = float(V.weighted_pr(y, s, np.ones(len(y)))[0][0])
        boot.append(V.weighted_pr(y, s, counts[:, pos])[0])
    macro_boot = np.nanmean(np.vstack(boot), axis=0)
    picks = pd.Series([chosen[g, k] for g in range(N_GROUP_FOLDS) for k in FOLDS]).value_counts()
    return {"per_attack_ap": per, "macro_ap": float(np.mean([per[k] for k in FOLDS])),
            "macro_ap_ci95": V.percentile_ci(macro_boot), "_boot": macro_boot,
            "picks": {c: int(v) for c, v in picks.items()}, "detail": detail,
            "pooling": "each held-out household carries its chosen configuration's percentile rank among all 5,824 "
                       "households of the attack fold (scores of different configurations are not on one scale); "
                       "the held-out rows of the 4 group folds are pooled per attack, AP per attack, macro over "
                       "h1-h4",
            "interval": "cluster bootstrap over the 56 source groups with the held-out choices fixed (the selection "
                        "itself is not repeated per resample)"}


def cmd_select(args) -> int:
    t0 = time.perf_counter()
    store = dict(np.load(DEV_SCORES))
    sc0 = Scores(store, NTL / "jokar_test.npz", 0)
    labels = V.load_household_labels(DEV_LABELS)
    tg = Targets(labels, sc0.ids)
    counts, src = cluster_counts(sc0.ids, N_BOOT, STREAMS["dev_boot"])
    cfgs = configurations()
    stored = _load(NTL / "summary.json")["jokar"]["update"]
    res = {"label": "Phase 4b development on the v2 draw (both halves; decision D2): in-sample values of every "
                    "configuration, the nested out-of-sample estimate of the selection procedure, and the "
                    "configuration the same rule picks on all development data",
           "dev_scores_sha256": sha256(DEV_SCORES), "configurations": len(cfgs) - 1,
           "configuration_count_note": "42 configurations plus C0: C1 6, C2 6, C2-lin 6, C3 {C0, C2x} 12, "
                                       "C3 {C0, C1, C2x} 12 (C2x = each C2 and C2-lin setting)",
           "interval": f"cluster bootstrap over the 56 source groups, {N_BOOT} resamples, stream "
                       f"{STREAMS['dev_boot']}, percentile 2.5-97.5; Wilson for pooled proportions",
           "in_sample": {}, "lambda_true_robustness": {}, "twin_included_c1": {}}
    boots = {}
    for c in cfgs:
        r = config_point(sc0, tg, c, counts=counts)
        boots[c] = r["_boot"]
        res["in_sample"][c] = {**compact(r), "ci95": ci_block(r, r["_boot"])}
        logging.info("%s macro AP %.4f", c, r["macro"]["average_precision"])
    # C0 reproduces the stored Stage 5 values (a mismatch is a stop)
    c0 = res["in_sample"]["C0"]
    st_ap = stored["ungated"]["macro_energy_theft_h1_h4"]["average_precision"]
    st_p1 = stored["precision_at_budgets"]["macro_energy_theft_h1_h4"]["precision_at_0.01"]
    if abs(c0["macro"]["average_precision"] - st_ap) > 1e-9 or abs(c0["macro"]["precision_at_1pct"] - st_p1) > 1e-9:
        raise SystemExit(f"STOP: C0 does not reproduce Stage 5 (AP {c0['macro']['average_precision']} vs {st_ap}, "
                         f"P@1% {c0['macro']['precision_at_1pct']} vs {st_p1})")
    res["c0_reproduces_stage5"] = {"macro_ap": st_ap, "macro_precision_at_1pct": st_p1, "equal": True}
    res["c0_stage5_day_flag_rate"] = {"definition": "(b) Stage 5: honest households' scored online July-December days "
                                                    "flagged, pooled over the six folds (stored)",
                                      **_load(NTL / "summary.json")["jokar"]["honest_day_flag_rate"]["update"]}
    # nested selection
    gfold, members = group_folds(src)
    nest = nested_selection(sc0, tg, cfgs, gfold, counts)
    res["nested"] = {k: v for k, v in nest.items() if k != "_boot"}
    res["nested"]["group_folds"] = {str(g): len(v) for g, v in members.items()}
    res["nested"]["stream"] = STREAMS["select"]
    d = nest["_boot"] - boots["C0"]["macro_ap"]
    res["nested"]["minus_c0_in_sample"] = {"point": nest["macro_ap"] - c0["macro"]["average_precision"],
                                           "ci95": V.percentile_ci(d), "note": "paired cluster bootstrap; C0 has no "
                                           "4b selection (its settings were tuned on January-June of this draw)"}
    # the frozen choice: the same rule on all development data
    obj = np.array([res["in_sample"][c]["macro"]["average_precision"] for c in cfgs])
    frozen = cfgs[int(np.argmax(obj))]
    res["selected"] = {"configuration": frozen, "in_sample_macro_ap": float(obj.max()),
                       "rule": "largest in-sample macro AP over h1-h4 on all development households, lambda_true 0; "
                               "ties: the earlier configuration (C0 first)",
                       "minus_c0_in_sample": {"point": float(obj.max() - obj[0]),
                                              "ci95": V.percentile_ci(boots[frozen]["macro_ap"] - boots["C0"]["macro_ap"])}}
    res["ranking_in_sample"] = [{"configuration": cfgs[i], "macro_ap": float(obj[i])} for i in np.argsort(-obj)]
    # lambda_true robustness (descriptive) and the twin-included C1 (descriptive, never selectable)
    for lam in LAMBDAS[1:]:
        scl = sc0.with_lambda(lam)
        res["lambda_true_robustness"][str(lam)] = {}
        for c in cfgs:
            if needs_balance(c):
                r = config_point(scl, tg, c, counts=counts)
                res["lambda_true_robustness"][str(lam)][c] = {"macro": r["macro"], "pooled": {
                    k: r["pooled"][k] for k in ("average_precision", "honest_day_rate_at_1pct",
                                                "inspections_per_thief_at_1pct")}, "ci95": ci_block(r, r["_boot"])}
    for c in base_settings("C1twin"):
        r = config_point(sc0, tg, c, counts=counts)
        res["twin_included_c1"][c] = {"macro": r["macro"], "pooled": {
            k: r["pooled"][k] for k in ("average_precision", "honest_day_rate_at_1pct", "inspections_per_thief_at_1pct")},
            "ci95": ci_block(r, r["_boot"]), "twin_excluded_macro_ap":
            res["in_sample"][c.replace("C1twin", "C1")]["macro"]["average_precision"]}
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    DEV_RESULTS.write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    _progress("selection", {"done": time.strftime("%Y-%m-%dT%H:%M:%S"), "file": str(DEV_RESULTS.relative_to(ROOT)),
                            "selected": frozen, "nested_macro_ap": res["nested"]["macro_ap"]})
    print(json.dumps({"selected": res["selected"], "nested": {k: res["nested"][k] for k in
                                                              ("macro_ap", "macro_ap_ci95", "picks")},
                      "C0": c0["macro"]}, indent=2, default=float))
    return 0


# --------------------------------------------------------------------------
# Freeze
# --------------------------------------------------------------------------

def cmd_freeze(args) -> int:
    if FROZEN.exists():
        raise SystemExit(f"{FROZEN.name} exists: the method is frozen once")
    dev = _load(DEV_RESULTS)
    name = dev["selected"]["configuration"]
    frozen = {
        "label": "Phase 4b frozen method (design results/final/phase4/phase4b_design.md; owner approval "
                 "2026-12-02); chosen by the pre-stated rule on the v2 development draw; not changed after",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "configuration": name, "components": components(name),
        "uses_dt_balance": needs_balance(name),
        "settings": {"eps_kwh": S.EPS_KWH, "min_segment_days": S.MIN_SEGMENT_DAYS,
                     "windows_days": {k: v for k, v in S.WINDOWS.items()}, "u_factor": S.U_FACTOR,
                     "k_bound": S.K_BOUND, "se2_floor": S.SE2_FLOOR, "engine_module": "src/analytics/ntl_step.py"},
        "c0": {"params": str(STAGE5_PARAMS.relative_to(ROOT)).replace("\\", "/"), "variant": "update",
               "gate": "ungated", "phase": "test (January-June training, July-December scored)"},
        "lambda_true_pct": {"primary": 0, "also_in_main_table": [2, 4]},
        "selection": {"rule": dev["selected"]["rule"], "in_sample_macro_ap": dev["selected"]["in_sample_macro_ap"],
                      "nested_macro_ap": dev["nested"]["macro_ap"], "nested_macro_ap_ci95": dev["nested"]["macro_ap_ci95"],
                      "nested_picks": dev["nested"]["picks"]},
        "development": {"results": str(DEV_RESULTS.relative_to(ROOT)).replace("\\", "/"),
                        "results_sha256": sha256(DEV_RESULTS), "dev_scores_sha256": dev["dev_scores_sha256"]},
    }
    FROZEN.write_text(yaml.safe_dump(frozen, sort_keys=False, width=110), encoding="utf-8")
    _progress("frozen", {"file": str(FROZEN.relative_to(ROOT)), "configuration": name,
                         "written": frozen["frozen_at"], "committed": False})
    print(yaml.safe_dump(frozen, sort_keys=False, width=110))
    return 0


def _frozen_committed() -> dict:
    if not FROZEN.exists():
        raise SystemExit("the method is not frozen (run select and freeze, commit them first)")
    for p in (FROZEN, Path(__file__), ROOT / "src" / "analytics" / "ntl_step.py", ROOT / "src" / "analytics" / "evaluate.py",
              ROOT / "results" / "final" / "phase4" / "phase4b_preregistration.md"):
        if not _committed(p):
            raise SystemExit(f"STOP: {p.relative_to(ROOT)} is not committed as it is (freeze before the test)")
    return yaml.safe_load(FROZEN.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# Injection 3 (test): engine steps
# --------------------------------------------------------------------------

def cmd_inj3_baseline(args) -> int:
    """The frozen Stage 5 detector re-run once on injection 3: test phase only (models fitted on January-June,
    July-December scored), config/layer3_ntl_params_v2.yaml unchanged, the Stage 5 code path (resumable chunks)."""
    _frozen_committed()
    if INJ3_BASELINE.exists():
        raise SystemExit(f"{INJ3_BASELINE.name} exists (run once)")
    if not _committed(STAGE5_PARAMS):
        raise SystemExit("STOP: the Stage 5 parameters changed")
    t0 = time.perf_counter()
    p = yaml.safe_load(STAGE5_PARAMS.read_text(encoding="utf-8"))
    params, samples = p["folds"], p["samples_per_day"]
    ids, days, X = D.ami_vectors(INJ3_AMI, samples)
    scored = R._run_chunks(R._phase_job, list(range(len(ids))), X, days, INJ3 / f"test_parts_{samples}", "test",
                           params, chunk=20)
    out_days = days[N.window_mask(days, D.PHASES["test"][2])]
    arr = R._stack(scored, len(out_days))
    R._save_phase(INJ3_BASELINE, ids, out_days, arr)
    rec = {"file": str(INJ3_BASELINE.relative_to(ROOT)), "sha256": sha256(INJ3_BASELINE),
           "params_sha256": sha256(STAGE5_PARAMS), "samples_per_day": samples, "households": len(ids),
           "skipped_fewer_than_min_train_days": int(sum(s is None for s in scored)),
           "elapsed_s": round(time.perf_counter() - t0, 1), "ami": str(INJ3_AMI.relative_to(ROOT))}
    (INJ3 / "baseline_run.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    _progress("inj3_baseline", rec)
    print(json.dumps(rec, indent=2))
    return 0


def cmd_inj3_method(args) -> int:
    frozen = _frozen_committed()
    if INJ3_METHOD.exists():
        raise SystemExit(f"{INJ3_METHOD.name} exists (run once)")
    kinds = {c.split(SEP)[0] for c in frozen["components"] if c != "C0"} | {"C1"}
    if any(c.startswith("C1" + SEP) for c in frozen["components"]):
        kinds.add("C1twin")                     # the twin-included variant (descriptive, pre-registered)
    kinds = sorted(kinds)
    rec = engine_scores(INJ3_HH, INJ3_METHOD, kinds=tuple(kinds),
                        lambdas=LAMBDAS if frozen["uses_dt_balance"] else (0,))
    rec["source"] = "injection 3, consumer data from the Phase 2 head-end path (results/layer3_v2/ntl_inj3/hes_archive)"
    rec["configuration"] = frozen["configuration"]
    (INJ3 / "method_run.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    _progress("inj3_method", {k: rec[k] for k in ("file", "sha256", "kinds", "lambdas_true_pct", "elapsed_s")})
    print(json.dumps(rec, indent=2))
    return 0


# --------------------------------------------------------------------------
# Injection 3 (test): open the labels once
# --------------------------------------------------------------------------

def _diff(a: dict, b: dict, key_point, key_boot) -> dict:
    return {"point": key_point(a) - key_point(b), "ci95": V.percentile_ci(a["_boot"][key_boot] - b["_boot"][key_boot])}


def _onset_months(sc: Scores, tg: Targets, labels: pd.DataFrame, name: str) -> dict:
    """Descriptive: per onset month, the h1-h4 thieves' percentile rank under ``name`` in their own attack fold
    (median) and the share ranked in the top 1 % of the fold's scored households (Wilson)."""
    from scipy.stats import rankdata
    rows = []
    for k in FOLDS:
        keep = sc.keep(k, tg.y[k])
        s = sc.household(name, k)
        r = np.full(len(s), np.nan)
        r[keep] = rankdata(-s[keep], method="average") / keep.sum()          # 0 = most suspicious
        th = np.flatnonzero(tg.y[k] == 1)
        lab = labels.reindex([sc.ids[i] for i in th])
        rows.append(pd.DataFrame({"month": lab.onset.dt.month.to_numpy(), "rank": r[th]}))
    d = pd.concat(rows)
    return {int(m): {"thieves": int(len(g)), "median_rank_share": float(g["rank"].median()),
                     "top_1pct": V.wilson(int((g["rank"] <= 0.01).sum()), int(len(g)))} for m, g in d.groupby("month")}


def _c0_day_flag_rate_b(sc: Scores, labels: pd.DataFrame) -> dict:
    """Pre-registration §4, the baseline's honest-day rate definition (b): Stage 5's flagged-day share, i.e. honest
    households' scored online July-December days flagged, pooled over the six leave-one-attack-out folds (the same
    count as scripts/run_layer3_ntl_inj2.py, ``honest_day_flag_rate``), with a Wilson interval."""
    honest = ~labels.reindex(sc.ids).thief.astype(bool).to_numpy()
    k = n = 0
    for f in D.LOO_FOLDS:
        fl = sc.c0[f]["flag"][honest]
        k += int((fl == 1).sum())
        n += int((fl >= 0).sum())
    return {"definition": "(b) Stage 5: honest households' scored online July-December days flagged, pooled over "
                          "the six leave-one-attack-out folds", **V.wilson(k, n)}


def _fold_ap(sc: Scores, tg: Targets, name: str, k: str) -> float:
    keep = sc.keep(k, tg.y[k])
    return float(V.weighted_pr(tg.y[k][keep], sc.household(name, k)[keep], np.ones(int(keep.sum())))[0][0])


def cmd_inj3_open(args) -> int:
    frozen = _frozen_committed()
    if INJ3_OPENED.exists():
        raise SystemExit("injection 3's labels were already opened (once)")
    for p in (INJ3_METHOD, INJ3_BASELINE):
        if not p.exists():
            raise SystemExit(f"{p.relative_to(ROOT)} missing: run the engine steps first")
    rec = {"opened_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "head_commit": _git("rev-parse", "--short", "HEAD"),
           "frozen_sha256": sha256(FROZEN), "method_scores_sha256": sha256(INJ3_METHOD),
           "baseline_sha256": sha256(INJ3_BASELINE)}
    INJ3_OPENED.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    res = blind_test_report(dict(np.load(INJ3_METHOD)), INJ3_BASELINE, V.load_inj3_household_labels(), frozen, rec,
                      STREAMS["test_boot"])
    TEST_RESULTS.write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    _progress("inj3_opened", {**rec, "results": str(TEST_RESULTS.relative_to(ROOT))})
    t0 = res["main_table_by_lambda_true_pct"]["0"]
    print(json.dumps({"configuration": res["configuration"], "lambda_0": t0["method"]["average_precision"],
                      "baseline": res["baseline"]["average_precision"],
                      "difference": t0["minus_baseline"]["macro_average_precision"]}, indent=2, default=float))
    return 0


def blind_test_report(store: dict, c0_path: Path, labels: pd.DataFrame, frozen: dict, rec: dict, stream: str) -> dict:
    """Every pre-registered test number from the scores and the labels (also run once on development data as a
    rehearsal before the freeze: ``rehearse``)."""
    t0 = time.perf_counter()
    sc = Scores(store, c0_path, 0)
    if sorted(labels.index) != sorted(sc.ids):
        raise SystemExit("STOP: the labels and the scored households differ")
    tg = Targets(labels, sc.ids)
    counts, _ = cluster_counts(sc.ids, N_BOOT, stream)
    name = frozen["configuration"]
    base = config_point(sc, tg, "C0", counts=counts)
    lams = LAMBDAS if frozen["uses_dt_balance"] else (0,)
    meth = {lam: config_point(sc.with_lambda(lam), tg, name, counts=counts) for lam in lams}
    dev = _load(DEV_RESULTS)
    table = {}
    for lam in LAMBDAS:
        m = meth[lam if lam in meth else 0]
        table[str(lam)] = {
            "method": {**m["macro"], "pooled": {k: v for k, v in m["pooled"].items()}, "ci95": ci_block(m, m["_boot"])},
            "minus_baseline": {
                "macro_average_precision": _diff(m, base, lambda r: r["macro"]["average_precision"], "macro_ap"),
                "macro_precision_at_1pct": _diff(m, base, lambda r: r["macro"]["precision_at_1pct"], "macro_p1"),
                "macro_recall_at_precision_0.5": _diff(m, base, lambda r: r["macro"]["recall_at_precision_0.5"],
                                                       "macro_r05")},
            "same_as_lambda_0": lam not in meth}
    res = {"label": "Phase 4b blind test on injection 3 (opened once, after the method and the pre-registration "
                    "were committed)", "opened": rec, "configuration": name,
           "headline_condition": "dataset v2's DT balance has no technical LV loss at lambda_true = 0; the claim holds "
                                 "only as far as the lambda_true = 2 % and 4 % results hold",
           "main_table_by_lambda_true_pct": table,
           "baseline": {**base["macro"], "pooled": base["pooled"], "ci95": ci_block(base, base["_boot"]),
                        "per_fold": compact(base)["per_fold"],
                        "honest_day_flag_rate_definition_b": _c0_day_flag_rate_b(sc, labels)},
           "method_per_fold_lambda_0": compact(meth[0])["per_fold"],
           "nested_estimate_development": {k: dev["nested"][k] for k in ("macro_ap", "macro_ap_ci95", "picks")},
           "interval": f"cluster bootstrap over the 56 source groups, {N_BOOT} resamples, stream "
                       f"{STREAMS['test_boot']}, percentile 2.5-97.5, paired (method and baseline on the same "
                       "resample); Wilson for pooled proportions",
           "descriptive": {
               "by_onset_month": {"method": _onset_months(sc, tg, labels, name),
                                  "baseline": _onset_months(sc, tg, labels, "C0")},
               "tariff_shift_h5_h6_ap": {who: {k: _fold_ap(sc, tg, c, k) for k in V.TARIFF_SHIFT}
                                         for who, c in (("method", name), ("baseline", "C0"))}}}
    if any(c.startswith("C1" + SEP) for c in components(name)):
        tw = config_point(sc, tg, TWIN + name, counts=counts)
        res["descriptive"]["twin_included_variant"] = {
            "label": "the frozen method with its C1 peers including same-source households (twin artefact; never "
                     "selectable)", "macro": tw["macro"], "ci95": ci_block(tw, tw["_boot"])}
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    return res


# --------------------------------------------------------------------------
# Descriptive addendum, added after the results (owner decision 3 at Checkpoint 4, 2026-12-02): cluster-bootstrap
# intervals for the pooled AP and the pooled recall at precision 0.5, which the blind-test report gave as points.
# Nothing else changes: the same scores, the same resamples (stream phase4.inj3.boot), the same pooling.
# --------------------------------------------------------------------------

def pooled_boot(hs: dict, counts: np.ndarray, folds=FOLDS) -> dict:
    """Pooled AP and pooled recall at precision 0.5 over the folds' stacked rows: the point value and the value on
    every resample (``counts`` is (B, n households); each fold's rows are ``hs[k] = (y, s, positions)``)."""
    y = np.concatenate([hs[k][0] for k in folds])
    s = np.concatenate([hs[k][1] for k in folds])
    w = np.hstack([counts[:, hs[k][2]] for k in folds])
    ap, r05 = V.weighted_pr(y, s, np.ones(len(y)))
    bap, br05 = V.weighted_pr(y, s, w)
    return {"point": {"average_precision": float(ap[0]), "recall_at_precision_0.5": float(r05[0])},
            "_boot": {"average_precision": bap, "recall_at_precision_0.5": br05}}


def _fold_rows(sc: Scores, tg: Targets, name: str, folds=FOLDS) -> dict:
    hs = {}
    for k in folds:
        s = sc.household(name, k)
        keep = sc.keep(k, tg.y[k])
        hs[k] = (tg.y[k][keep], s[keep], np.flatnonzero(keep))
    return hs


def blind_addendum(store: dict, c0_path: Path, labels: pd.DataFrame, frozen: dict, stream: str) -> dict:
    sc = Scores(store, c0_path, 0)
    if sorted(labels.index) != sorted(sc.ids):
        raise SystemExit("STOP: the labels and the scored households differ")
    tg = Targets(labels, sc.ids)
    counts, _ = cluster_counts(sc.ids, N_BOOT, stream)
    name = frozen["configuration"]
    m = pooled_boot(_fold_rows(sc, tg, name), counts)
    b = pooled_boot(_fold_rows(sc, tg, "C0"), counts)
    out = {"label": "added after results, descriptive (owner decision 3 at Checkpoint 4, 2026-12-02)",
           "configuration": name,
           "interval": f"cluster bootstrap over the 56 source groups, {N_BOOT} resamples, stream {stream} (the "
                       "resamples of the main results), percentile 2.5-97.5; method and baseline on the same resample",
           "note": "the main results' pooled values were points only; the points below must equal them",
           "pooled": {}}
    for key in ("average_precision", "recall_at_precision_0.5"):
        out["pooled"][key] = {
            "method": {"point": m["point"][key], "ci95": V.percentile_ci(m["_boot"][key])},
            "baseline": {"point": b["point"][key], "ci95": V.percentile_ci(b["_boot"][key])},
            "method_minus_baseline": {"point": m["point"][key] - b["point"][key],
                                      "ci95": V.percentile_ci(m["_boot"][key] - b["_boot"][key])}}
    return out


def _check_points(add: dict, reported: dict) -> None:
    """The addendum's point values must equal the pooled values already reported (a mismatch is a stop)."""
    for key in ("average_precision", "recall_at_precision_0.5"):
        for who, ref in (("method", reported["method"]), ("baseline", reported["baseline"])):
            if abs(add["pooled"][key][who]["point"] - ref["pooled"][key]) > 1e-12:
                raise SystemExit(f"STOP: pooled {key} of the {who} differs from the reported value")


ADDENDUM = PHASE4 / "test_addendum_pooled.json"
INJ3_ADDENDUM_OPENED = INJ3 / "labels_addendum.json"


def cmd_inj3_addendum(args) -> int:
    """Injection 3's labels, a second read by owner decision: the pooled intervals only.  Once, after the code is
    committed; the opening is recorded before the labels are read."""
    frozen = _frozen_committed()
    if not INJ3_OPENED.exists():
        raise SystemExit("the main opening (inj3-open) has not happened")
    if INJ3_ADDENDUM_OPENED.exists() or ADDENDUM.exists():
        raise SystemExit("the addendum was already computed (once)")
    reported = _load(TEST_RESULTS)
    rec = {"opened_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "head_commit": _git("rev-parse", "--short", "HEAD"),
           "reason": "owner decision 3 at Checkpoint 4 (2026-12-02): intervals for the pooled AP and recall at "
                     "precision 0.5, descriptive, no other change",
           "method_scores_sha256": sha256(INJ3_METHOD), "baseline_sha256": sha256(INJ3_BASELINE)}
    INJ3_ADDENDUM_OPENED.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    add = blind_addendum(dict(np.load(INJ3_METHOD)), INJ3_BASELINE, V.load_inj3_household_labels(), frozen,
                         STREAMS["test_boot"])
    _check_points(add, {"method": reported["main_table_by_lambda_true_pct"]["0"]["method"],
                        "baseline": reported["baseline"]})
    add["opened"] = rec
    ADDENDUM.write_text(json.dumps(add, indent=2, default=float), encoding="utf-8")
    _progress("inj3_addendum_pooled", {**rec, "results": str(ADDENDUM.relative_to(ROOT))})
    print(json.dumps(add["pooled"], indent=2, default=float))
    return 0


def cmd_rehearse_addendum(args) -> int:
    """The addendum's code run end to end on the development draw (its scores, its C0, its labels) before it
    touches injection 3; checks that its points equal the rehearsal's reported pooled values.  Not a result."""
    dev = _load(DEV_RESULTS)
    name = dev["selected"]["configuration"]
    frozen = {"configuration": name, "components": components(name), "uses_dt_balance": needs_balance(name)}
    add = blind_addendum(dict(np.load(DEV_SCORES)), NTL / "jokar_test.npz", V.load_household_labels(DEV_LABELS), frozen,
                         "phase4.rehearsal")
    reh = _load(DEV / "rehearsal.json")
    _check_points(add, {"method": reh["main_table_by_lambda_true_pct"]["0"]["method"], "baseline": reh["baseline"]})
    out = DEV / "rehearsal_addendum.json"
    out.write_text(json.dumps(add, indent=2, default=float), encoding="utf-8")
    print(json.dumps(add["pooled"], indent=2, default=float))
    print(f"rehearsal written to {out.relative_to(ROOT)}; development data, not a result")
    return 0


def cmd_rehearse(args) -> int:
    """Before the freeze: the test report's code run end to end on the development draw (its scores, its C0, its
    labels), with the selected configuration, so the one-time test step has run once before.  Not a result."""
    dev = _load(DEV_RESULTS)
    name = dev["selected"]["configuration"]
    frozen = {"configuration": name, "components": components(name), "uses_dt_balance": needs_balance(name)}
    res = blind_test_report(dict(np.load(DEV_SCORES)), NTL / "jokar_test.npz", V.load_household_labels(DEV_LABELS), frozen,
                      {"rehearsal": True}, "phase4.rehearsal")
    out = DEV / "rehearsal.json"
    out.write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    print(f"rehearsal written to {out.relative_to(ROOT)} ({res['elapsed_s']} s); development data, not a result")
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("dev-scores", cmd_dev_scores), ("select", cmd_select), ("rehearse", cmd_rehearse), ("freeze", cmd_freeze),
                     ("inj3-baseline", cmd_inj3_baseline), ("inj3-method", cmd_inj3_method),
                     ("inj3-open", cmd_inj3_open), ("inj3-addendum", cmd_inj3_addendum),
                     ("rehearse-addendum", cmd_rehearse_addendum)):
        sub.add_parser(name).set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
