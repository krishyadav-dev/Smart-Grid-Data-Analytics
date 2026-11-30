"""F4: interval addenda on the stored Stage 5 outputs (dataset v2).

**Added after results, descriptive** (owner decision 2026-12-01, after Checkpoint 1).  No re-run of anything
tuned or scored, no change to any point estimate: every point estimate below is the stored one, and each
part first reproduces the stored value from the stored arrays (a mismatch stops the script).  Labels are read
through :mod:`src.analytics.evaluate` only.  2,000 resamples, a named fixed stream per part (recorded).

1. **Detector** (``results/layer3_v2/ntl/jokar_test.npz``, frozen thresholds ``config/layer3_ntl_params_v2.yaml``):
   macro (pre-registered) and pooled precision / recall / F1 / AP of each leave-one-attack-out fold and of
   the fold groups h1-h4 and h5-h6, and the precision at a 1 % inspection budget.  Cluster bootstrap: the
   resampling unit is the eMARC source group (56 groups, decision D3), because households that copy one source
   are not independent.  A resample takes 56 groups with replacement and all their households with
   multiplicity; every fold is scored on the same resample.  Macro metrics average the folds as
   :func:`evaluate.macro` does (an undefined fold value is skipped).  Pooled: summed tp / fp / fn over the
   folds; pooled AP is the AP over the fold-household rows stacked (new, descriptive).
2. **Balances** (``feeder_day.parquet``, ``dt_day.parquet``, ``dt_ntl_lambda0.parquet``): bias and MAE of the
   feeder-day and DT-day estimates against the theft truth, July-December and January-June.  Moving-block
   bootstrap over days, 7-day blocks [our choice: weekly autocorrelation]; a drawn day carries all its DTs.
3. **Fault zone** (``results/layer3_v2/fault/summary_events.parquet``): zone accuracy of the engine and of the
   deepest-DT baseline, and their difference: paired bootstrap over the 100 test faults, and the exact McNemar
   test on the discordant faults.

    python scripts/layer3_interval_addenda.py            # writes results/layer3_v2/interval_addenda.json
"""

from __future__ import annotations

import hashlib
import json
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
from src.data_source import config  # noqa: E402

import run_layer3_ntl_inj2 as R  # noqa: E402

R.set_dataset("v2")
OUT_FILE = ROOT / "results" / "layer3_v2" / "interval_addenda.json"
LABEL = "added after results, descriptive (F4, owner decision 2026-12-01); no re-run, no change to any point estimate"
N_BOOT = V.F4_RESAMPLES
STREAMS = {"detector": "addenda.f4.detector", "balance": "addenda.f4.balance", "fault_zone": "addenda.f4.fault_zone"}
FOLD_SETS = {"energy_theft_h1_h4": V.ENERGY_THEFT, "tariff_shift_h5_h6": V.TARIFF_SHIFT}
BUDGET = 0.01


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def close(a, b, tol=1e-9) -> bool:
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= tol * max(1.0, abs(b)))


# --------------------------------------------------------------------------
# 1. detector
# --------------------------------------------------------------------------

def _prf_counts(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp > 0 else None
    r = tp / (tp + fn) if tp + fn > 0 else None
    return p, r, V._f1(p, r)


def _weighted_ap(y, s, w):
    from sklearn.metrics import average_precision_score
    keep = w > 0
    if y[keep].sum() == 0:
        return None
    return float(average_precision_score(y[keep], s[keep], sample_weight=w[keep]))


class Fold:
    """One fold's scored households: household position, score, target, the flagged-at-q mask, the monthly
    ranking arrays for the budget precision."""

    def __init__(self, pos, s, y, q, months):
        self.pos, self.s, self.y, self.pred = pos, s, y, s >= q
        self.months = months            # list of (order, y_m, share, mean) over household positions


def build_folds(variant, ids, out_days, arr, params, labels):
    allsel = np.ones(len(out_days), bool)
    pos_of = {h: i for i, h in enumerate(ids)}
    folds = {}
    for f in V.ENERGY_THEFT + V.TARIFF_SHIFT:
        s = R._household_scores(arr[variant, f]["flag"], ids, allsel)
        y = V.fold_targets(labels, ids, (f,), R.WINDOWS["test"])
        sy = pd.concat([s, y], axis=1, keys=["s", "y"]).dropna()
        pos = np.array([pos_of[h] for h in sy.index])
        ms = V.monthly_shares(arr[variant, f]["flag"], arr[variant, f]["score"], out_days)
        months = []
        for m, (share, mean, n) in ms.items():
            end = pd.Timestamp(out_days[out_days.month == m][-1])
            ym = V.month_targets(labels, ids, (f,), end).to_numpy()
            ok = (n > 0) & ~np.isnan(ym)
            idx = np.flatnonzero(ok)
            order = idx[np.lexsort((np.arange(len(idx)), -mean[idx], -share[idx]))]
            months.append((order, ym))
        folds[f] = Fold(pos, sy.s.to_numpy(), sy.y.to_numpy(), params[variant][f]["q"], months)
    return folds


def fold_stats(fo: Fold, c: np.ndarray) -> dict:
    """Metrics of one fold on a resample (multiplicities ``c`` over all households)."""
    w = c[fo.pos].astype(float)
    y1, p1 = fo.y == 1, fo.pred
    tp, fp, fn = float((w * (p1 & y1)).sum()), float((w * (p1 & ~y1)).sum()), float((w * (~p1 & y1)).sum())
    p, r, f1 = _prf_counts(tp, fp, fn)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1,
            "average_precision": _weighted_ap(fo.y, fo.s, w)}


def budget_stats(fo: Fold, c: np.ndarray) -> tuple:
    """Top-k precision pooled over months on a resample: (tp, inspected)."""
    tp = ins = 0
    for order, ym in fo.months:
        exp = np.repeat(order, c[order])
        k = V.budget_k(BUDGET, int(exp.size))
        tp += int(ym[exp[:k]].sum())
        ins += k
    return tp, ins


def _mean(vals):
    v = [x for x in vals if x is not None]
    return float(np.mean(v)) if v else None


def summarise(folds: dict, names, c: np.ndarray) -> dict:
    """Macro (V.macro semantics) and pooled metrics of a fold set on one resample."""
    st = {f: fold_stats(folds[f], c) for f in names}
    tp, fp, fn = (sum(st[f][k] for f in names) for k in ("tp", "fp", "fn"))
    pp, pr, pf1 = _prf_counts(tp, fp, fn)
    y = np.concatenate([folds[f].y for f in names])
    s = np.concatenate([folds[f].s for f in names])
    w = np.concatenate([c[folds[f].pos].astype(float) for f in names])
    out = {"macro": {k: _mean([st[f][k] for f in names]) for k in ("precision", "recall", "f1", "average_precision")},
           "pooled": {"precision": pp, "recall": pr, "f1": pf1, "average_precision": _weighted_ap(y, s, w),
                      "tp": tp, "fp": fp, "fn": fn},
           "per_fold": st}
    if names == V.ENERGY_THEFT:
        b = {f: budget_stats(folds[f], c) for f in names}
        out["budget_1pct"] = {"macro": _mean([b[f][0] / b[f][1] for f in names]),
                              "pooled": sum(v[0] for v in b.values()) / sum(v[1] for v in b.values()),
                              "per_fold": {f: b[f][0] / b[f][1] for f in names}}
    return out


def _flat(d: dict, prefix="") -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_flat(v, f"{prefix}{k}."))
        elif v is None or isinstance(v, (int, float, np.floating)):
            out[f"{prefix}{k}"] = v
    return out


def detector_addendum(stored: dict) -> dict:
    ids, out_days, arr = R._load_phase(R.OUT / "jokar_test.npz")
    params = yaml.safe_load(R.PARAMS.read_text(encoding="utf-8"))["folds"]
    labels = V.load_household_labels(R.INJ2)
    src = V.load_source_groups(R.INJ2).reindex(ids)
    codes, uniq = pd.factorize(src)
    n_groups = len(uniq)
    rng = config.rng(STREAMS["detector"])
    counts = np.stack([V.cluster_counts(codes, n_groups, rng) for _ in range(N_BOOT)])
    ones = np.ones(len(ids), int)
    res = {"unit": "eMARC source group (cluster bootstrap)", "groups": int(n_groups), "resamples": N_BOOT,
           "stream": STREAMS["detector"], "master_seed": config.MASTER_SEED, "interval": "percentile 2.5-97.5",
           "undefined_values": "an undefined precision / F1 / AP in a resample is skipped in the macro mean, as "
                               "evaluate.macro does, and left out of that metric's interval; counts below",
           "variants": {}}
    for variant in D.VARIANTS:
        folds = build_folds(variant, ids, out_days, arr, params, labels)
        stored_v = stored["jokar"][variant]
        res["variants"][variant] = {}
        for gname, names in FOLD_SETS.items():
            point = summarise(folds, names, ones)
            # reproduce the stored numbers from the stored arrays: a mismatch is a stop
            st_macro = stored_v["ungated"]["macro_" + ("energy_theft_h1_h4" if names == V.ENERGY_THEFT else "tariff_shift_h5_h6")]
            for k in ("precision", "recall", "f1", "average_precision"):
                if not close(point["macro"][k], st_macro[k]):
                    raise SystemExit(f"STOP: {variant} {gname} macro {k} {point['macro'][k]} != stored {st_macro[k]}")
            for f in names:
                sf = stored_v["ungated"]["per_fold"][f]
                if (round(point["per_fold"][f]["tp"]), round(point["per_fold"][f]["fp"]),
                        round(point["per_fold"][f]["fn"])) != (sf["tp"], sf["fp"], sf["fn"]) or not close(
                            point["per_fold"][f]["average_precision"], sf["pr_curve"]["average_precision"]):
                    raise SystemExit(f"STOP: {variant} {f} counts or AP differ from the stored values")
            if names == V.ENERGY_THEFT:
                sb = stored_v["precision_at_budgets"]
                if not close(point["budget_1pct"]["macro"], sb["macro_energy_theft_h1_h4"]["precision_at_0.01"]):
                    raise SystemExit(f"STOP: {variant} precision at 1 % differs from the stored value")
            boots = [summarise(folds, names, counts[b]) for b in range(N_BOOT)]
            flat_b = [_flat(x) for x in boots]
            flat_p = _flat(point)
            ci = {}
            undefined = {}
            for k in flat_p:
                vals = [fb.get(k) for fb in flat_b]
                undefined[k] = int(sum(v is None or not np.isfinite(v) for v in vals))
                ci[k] = V.percentile_ci(vals)
            res["variants"][variant][gname] = {
                "point": {"macro_pre_registered": point["macro"], "pooled": point["pooled"],
                          **({"budget_1pct": {k: v for k, v in point["budget_1pct"].items() if k != "per_fold"}}
                             if "budget_1pct" in point else {})},
                "ci95": {"macro_pre_registered": {k: ci[f"macro.{k}"] for k in point["macro"]},
                         "pooled": {k: ci[f"pooled.{k}"] for k in ("precision", "recall", "f1", "average_precision")},
                         **({"budget_1pct": {"macro": ci["budget_1pct.macro"], "pooled": ci["budget_1pct.pooled"]}}
                            if "budget_1pct" in point else {})},
                "per_fold": {f: {"point": {k: point["per_fold"][f][k] for k in
                                           ("tp", "fp", "fn", "precision", "recall", "f1", "average_precision")},
                                 "ci95": {k: ci[f"per_fold.{f}.{k}"] for k in
                                          ("precision", "recall", "f1", "average_precision")}} for f in names},
                "resamples_with_undefined_value": {k: v for k, v in undefined.items() if v},
                "point_source": "the stored summary reproduced from the stored arrays (checked); pooled AP and the "
                                "pooled F1 are new descriptive values, not in the stored summary",
            }
            if names == V.ENERGY_THEFT:
                tp, fp, fn = (round(point["pooled"][k]) for k in ("tp", "fp", "fn"))
                res["variants"][variant][gname]["wilson_pooled_for_comparison"] = {
                    "precision": V.wilson(tp, tp + fp), "recall": V.wilson(tp, tp + fn),
                    "note": "treats flagged households as independent; the cluster interval above is the one to use"}
    return res


# --------------------------------------------------------------------------
# 2. balances
# --------------------------------------------------------------------------

def _day_arrays(err: pd.DataFrame, mask: pd.DataFrame) -> tuple:
    m = mask.to_numpy(bool)
    e = err.to_numpy(float)
    e = np.where(m, e, 0.0)
    return m.sum(axis=1).astype(float), e.sum(axis=1), np.abs(e).sum(axis=1)


def _boot_bias_mae(n_d, s_d, a_d, counts) -> tuple:
    """Bias and MAE per resample; ``counts`` is [resamples, days] day multiplicities."""
    den = counts @ n_d
    with np.errstate(invalid="ignore", divide="ignore"):
        return (counts @ s_d) / den, (counts @ a_d) / den


def balance_addendum(stored: dict) -> dict:
    truth = V.theft_truth(R.INJ2)
    fd = pd.read_parquet(R.OUT / "feeder_day.parquet")
    dtd = pd.read_parquet(R.OUT / "dt_day.parquet")
    ntl0 = pd.read_parquet(R.OUT / "dt_ntl_lambda0.parquet")
    feeder = {"bottom_up_primary": fd["bottom_up"], "head_netted_raw": fd["ntl_feeder"],
              "head_netted_corrected": fd["ntl_feeder_corrected"], "un_netted_C": fd["C"]}
    dts = {"netted_lambda_0": ntl0, "un_netted_B": dtd["B"]}
    t_dt = truth["dt_theft"]
    online = truth["dt_offline_meters"] == 0
    rng = config.rng(STREAMS["balance"])
    res = {"unit": "day", "method": f"moving-block bootstrap, {V.F4_BLOCK_DAYS}-day blocks (overlapping, uniform starts, "
           "cut to the window length) [our choice: weekly autocorrelation of daily energy]; a drawn day carries all "
           "its DTs", "resamples": N_BOOT, "stream": STREAMS["balance"], "master_seed": config.MASTER_SEED,
           "interval": "percentile 2.5-97.5", "feeder": {}, "dt": {},
           "not_covered": "the median-offline-rule DT series and the ideal-meter series are not stored as daily "
                          "tables, so they have no interval here (no re-run)"}
    for w, win in V.NTL_WINDOWS.items():
        res["feeder"][w], res["dt"][w] = {}, {}
        t = truth["feeder_theft"]
        for name, est in feeder.items():
            e, tt = est[V._in(est.index, win)].align(t, join="inner")
            err = e - tt
            n_d, s_d, a_d = np.ones(len(err)), err.to_numpy(float), np.abs(err.to_numpy(float))
            ref = stored["balance"]["feeder"][w][name]
            point = {"bias_kwh": float(err.mean()), "mae_kwh": float(np.abs(err).mean())}
            if not (close(point["bias_kwh"], ref["bias_kwh"]) and close(point["mae_kwh"], ref["mae_kwh"])):
                raise SystemExit(f"STOP: feeder {w} {name} differs from the stored values")
            counts = np.stack([V.block_counts(len(err), V.F4_BLOCK_DAYS, rng) for _ in range(N_BOOT)]).astype(float)
            b, m = _boot_bias_mae(n_d, s_d, a_d, counts)
            res["feeder"][w][name] = {"n_days": int(len(err)), "bias_kwh": {"point": ref["bias_kwh"], "ci95": V.percentile_ci(b)},
                                      "mae_kwh": {"point": ref["mae_kwh"], "ci95": V.percentile_ci(m)}}
        for name, est in dts.items():
            e = est[V._in(est.index, win)]
            tw = t_dt.reindex(e.index)[e.columns]
            onl = online.reindex(e.index)[e.columns].fillna(False)
            err = e - tw
            ref = stored["balance"]["dt"][w][name]
            out = {}
            n_days = len(e)
            counts = np.stack([V.block_counts(n_days, V.F4_BLOCK_DAYS, rng) for _ in range(N_BOOT)]).astype(float)
            for sub, mask in (("all_dt_days", pd.DataFrame(True, index=err.index, columns=err.columns)),
                              ("fully_online_dt_days", onl.astype(bool))):
                n_d, s_d, a_d = _day_arrays(err, mask)
                pb, pm = float(s_d.sum() / n_d.sum()), float(a_d.sum() / n_d.sum())
                r = ref[sub]
                if not (close(pb, r["bias_kwh"]) and close(pm, r["mae_kwh"]) and int(n_d.sum()) == r["n"]):
                    raise SystemExit(f"STOP: DT {w} {name} {sub} differs from the stored values")
                b, m = _boot_bias_mae(n_d, s_d, a_d, counts)
                out[sub] = {"n_dt_days": int(n_d.sum()), "n_days_with_data": int((n_d > 0).sum()),
                            "bias_kwh": {"point": r["bias_kwh"], "ci95": V.percentile_ci(b)},
                            "mae_kwh": {"point": r["mae_kwh"], "ci95": V.percentile_ci(m)}}
            res["dt"][w][name] = out
    return res


# --------------------------------------------------------------------------
# 3. fault zone
# --------------------------------------------------------------------------

def fault_zone_addendum(stored: dict) -> dict:
    first = pd.read_parquet(ROOT / "results" / "layer3_v2" / "fault" / "summary_events.parquet")
    labels = V.load_labels()
    lab = labels.loc[first.matched.to_numpy()]
    eng_ok = first.zone.to_numpy() == lab.zone.to_numpy()
    base_ok = first.baseline_zone.to_numpy() == lab.zone.to_numpy()
    if (int(eng_ok.sum()), int(base_ok.sum())) != (stored["zone"]["accuracy"]["k"], stored["zone"]["baseline_deepest_dt_accuracy"]["k"]):
        raise SystemExit("STOP: zone counts differ from the stored values")
    rng = config.rng(STREAMS["fault_zone"])
    r = V.paired_accuracy_bootstrap(eng_ok, base_ok, rng, N_BOOT)
    return {"unit": "fault (paired bootstrap over the 100 test faults)", "stream": STREAMS["fault_zone"],
            "master_seed": config.MASTER_SEED, "interval": "percentile 2.5-97.5",
            "engine": V.wilson(int(eng_ok.sum()), len(eng_ok)),
            "deepest_dt_baseline": V.wilson(int(base_ok.sum()), len(base_ok)),
            "difference_engine_minus_baseline": r,
            "note": "McNemar: b = faults the engine gets right and the baseline wrong, c = the reverse"}


def main() -> int:
    t0 = time.perf_counter()
    stored = {"jokar": json.loads((R.OUT / "summary.json").read_text(encoding="utf-8"))["jokar"],
              "balance": json.loads((R.OUT / "summary.json").read_text(encoding="utf-8"))["balance"],
              "zone": json.loads((ROOT / "results" / "layer3_v2" / "fault" / "summary.json").read_text(encoding="utf-8"))["zone"]}
    inputs = {str(p.relative_to(ROOT)): sha256(p) for p in (
        R.OUT / "jokar_test.npz", R.OUT / "summary.json", R.OUT / "feeder_day.parquet", R.OUT / "dt_day.parquet",
        R.OUT / "dt_ntl_lambda0.parquet", ROOT / "results" / "layer3_v2" / "fault" / "summary_events.parquet",
        ROOT / "results" / "layer3_v2" / "fault" / "summary.json", R.PARAMS)}
    out = {"label": LABEL, "inputs_sha256": inputs, "resamples": N_BOOT,
           "detector": detector_addendum(stored), "balance": balance_addendum(stored),
           "fault_zone": fault_zone_addendum({"zone": stored["zone"]})}
    out["elapsed_s"] = round(time.perf_counter() - t0, 1)
    OUT_FILE.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(f"written {OUT_FILE.relative_to(ROOT)} in {out['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
