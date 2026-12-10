"""Phase 4b, Checkpoint 4 decision 5: why is C1 weak on h2?  DEVELOPMENT DATA ONLY (the v2 draw); descriptive, no
method change, never run on injection 3.  Time-boxed to one hour by the owner.

Part A  (no labels): the attack model alone.  Each of h1-h4 is applied with the injector to real honest days
        (March AMI of the head-end archive); the per-day reported/true energy ratio and the per-day log ratio
        y = log((r x + eps) / (x + eps)) that C1 would see with ideal peers: its mean, spread and separability.
Part B  (development labels through the evaluator's loader): for every h1-h4 thief, the series C1 actually scores
        (peer log ratio, twins excluded): the step at the true onset, the spread after it, the Welch t there.
Part C  Which h2 thieves C1 and the frozen Stage 5 detector each rank in the top 1 % of the fold.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(r"d:\Projects\SmartGrid")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
import run_phase4b as P  # noqa: E402
from src.analytics import evaluate as V  # noqa: E402
from src.analytics import ntl_engine as N  # noqa: E402
from src.analytics import ntl_step as S  # noqa: E402
from src.data_source import theft_injector as TI  # noqa: E402

OUT = P.PHASE4 / "h2_trace_dev.json"
SEED = 20261202                       # [our choice] fixed seed of Part A (descriptive)
N_HOUSEHOLDS_A = 400                  # [our choice]
FOLDS = P.FOLDS


def part_a() -> dict:
    ami = pd.read_parquet(P.NTL / "hes_archive" / "ami" / "ami_2024-03.parquet").set_index("timestamp")
    rng = np.random.default_rng(SEED)
    cols = list(ami.columns)
    pick = sorted(rng.choice(len(cols), N_HOUSEHOLDS_A, replace=False))
    res = {}
    for kind in ("h1", "h2", "h3", "h4"):
        r_all, y_all = [], []
        arng = np.random.default_rng(SEED + 1)
        for j in pick:
            v = ami.iloc[:, j].to_numpy(float).reshape(-1, 96)            # days x 96 (Wh per 15 min)
            v = v[~np.isnan(v).any(axis=1)]
            if len(v) == 0:
                continue
            rep, _ = TI.apply_attack(kind, v, arng)
            x, e = v.sum(axis=1) / 1000.0, rep.sum(axis=1) / 1000.0        # kWh per day
            ok = x > 0
            r_all.append(e[ok] / x[ok])
            y_all.append(np.log((e[ok] + S.EPS_KWH) / (x[ok] + S.EPS_KWH)))
        r, y = np.concatenate(r_all), np.concatenate(y_all)
        res[kind] = {"days": int(len(r)), "mean_ratio": float(r.mean()), "sd_ratio": float(r.std(ddof=1)),
                     "share_days_below_5pct_of_true": float((r < 0.05).mean()),
                     "mean_log_ratio": float(y.mean()), "sd_log_ratio": float(y.std(ddof=1)),
                     "separability_mean_over_sd": float(-y.mean() / y.std(ddof=1))}
    return res


def welch_t(pre: np.ndarray, post: np.ndarray) -> float:
    a, b = pre[~np.isnan(pre)], post[~np.isnan(post)]
    if len(a) < S.MIN_SEGMENT_DAYS or len(b) < S.MIN_SEGMENT_DAYS:
        return np.nan
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return float((a.mean() - b.mean()) / max(se, 1e-6))


def part_bc() -> tuple[dict, dict]:
    idx = N.read_roster_index(P.ROSTER)
    hh = N.read_household_daily(P.DEV_HH).reindex(idx.index)
    exclude = S.same_source_mask(idx.index)
    y = S.peer_log_ratio(hh, idx, exclude)
    days = pd.DatetimeIndex(hh.columns)
    store = dict(np.load(P.DEV_SCORES))
    sc = P.Scores(store, P.NTL / "jokar_test.npz", 0)
    labels = V.load_household_labels(P.DEV_LABELS)
    tg = P.Targets(labels, sc.ids)
    name = "C1__t__whole"
    from scipy.stats import rankdata
    rows = []
    rank = {}
    for k in FOLDS:
        keep = sc.keep(k, tg.y[k])
        for who, s in (("c1", sc.household(name, k)), ("c0", sc.household("C0", k))):
            r = np.full(len(s), np.nan)
            r[keep] = rankdata(-s[keep], method="average") / keep.sum()
            rank[who, k] = r
        for i in np.flatnonzero(tg.y[k] == 1):
            onset = pd.Timestamp(labels.loc[sc.ids[i], "onset"])
            d0 = int((onset - days[0]).days)
            pre, post = y[i, :d0], y[i, d0:]
            valid_post = post[~np.isnan(post)]
            valid_pre = pre[~np.isnan(pre)]
            e = hh.to_numpy(float)[i]
            rows.append({"attack": k, "i": i, "onset_month": onset.month, "onset_day": d0,
                         "n_pre": len(valid_pre), "n_post": len(valid_post),
                         "mean_pre": float(valid_pre.mean()) if len(valid_pre) else np.nan,
                         "mean_post": float(valid_post.mean()) if len(valid_post) else np.nan,
                         "sd_pre": float(valid_pre.std(ddof=1)) if len(valid_pre) > 1 else np.nan,
                         "sd_post": float(valid_post.std(ddof=1)) if len(valid_post) > 1 else np.nan,
                         "t_true_onset": welch_t(pre, post),
                         "post_zero_days": float(np.nanmean(e[d0:] == 0)) if d0 < len(e) else np.nan,
                         "c1_score_t": float(sc.household(name, k)[i]),
                         "c1_rank_share": float(rank["c1", k][i]), "c0_rank_share": float(rank["c0", k][i])})
    d = pd.DataFrame(rows)
    d["delta"] = d.mean_pre - d.mean_post
    d["snr"] = d.delta / d.sd_post
    b = {}
    for k, g in d.groupby("attack"):
        ok = g.dropna(subset=["t_true_onset"])
        b[k] = {"thieves": int(len(g)), "with_both_segments_14d": int(len(ok)),
                "median_step_delta": float(g.delta.median()),
                "median_sd_post": float(g.sd_post.median()), "median_sd_pre": float(g.sd_pre.median()),
                "median_step_over_sd_post": float(g.snr.median()),
                "median_welch_t_at_true_onset": float(ok.t_true_onset.median()),
                "share_t_at_true_onset_below_4": float((ok.t_true_onset < 4).mean()),
                "median_c1_score_t": float(g.c1_score_t.median()),
                "median_post_days": float(g.n_post.median()),
                "median_post_zero_day_share": float(g.post_zero_days.median()),
                "spearman_rank_share_vs_t_at_onset": float(spearmanr(ok.c1_rank_share, ok.t_true_onset)[0])}
    honest = ~labels.reindex(sc.ids).thief.astype(bool).to_numpy()
    yh = y[honest]
    b["honest_reference"] = {"median_daily_sd_of_log_ratio": float(np.nanmedian(np.nanstd(yh, axis=1, ddof=1)))}
    c = {}
    for k, g in d.groupby("attack"):
        t1, t0 = g.c1_rank_share <= 0.01, g.c0_rank_share <= 0.01
        c[k] = {"thieves": int(len(g)), "top1pct_c1": int(t1.sum()), "top1pct_c0": int(t0.sum()),
                "both": int((t1 & t0).sum()), "c1_only": int((t1 & ~t0).sum()), "c0_only": int((~t1 & t0).sum()),
                "median_rank_share_c1": float(g.c1_rank_share.median()),
                "median_rank_share_c0": float(g.c0_rank_share.median())}
    # h2 by onset half: where does C1 lose?
    g2 = d[d.attack == "h2"]
    c["h2_by_onset_half"] = {half: {"thieves": int(len(h)), "top1pct_c1": int((h.c1_rank_share <= 0.01).sum()),
                                    "top1pct_c0": int((h.c0_rank_share <= 0.01).sum()),
                                    "median_t_at_true_onset": float(h.t_true_onset.median())}
                             for half, h in (("onset_Jan_Jun", g2[g2.onset_month <= 6]),
                                             ("onset_Jul_Dec", g2[g2.onset_month > 6]))}
    return b, c


if __name__ == "__main__":
    a = part_a()
    b, c = part_bc()
    out = {"label": "Checkpoint 4 decision 5: h2 trace, development data only (the v2 draw), descriptive, "
                    "no method change; never run on injection 3",
           "part_a_attack_model_no_labels": {"seed": SEED, "households": N_HOUSEHOLDS_A, "data": "March AMI, v2 archive",
                                            **a},
           "part_b_series_c1_scores": b, "part_c_top_1pct_overlap": c}
    OUT.write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    print(json.dumps(out, indent=1, default=float))
