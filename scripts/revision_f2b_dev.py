"""F2b development runs (base v2, streams revision.f2b.dev/*; no sealed draw, no injection-5 label).

    python scripts/revision_f2b_dev.py cause        # -> results/revision/f2b/dev/cause.json
    python scripts/revision_f2b_dev.py candidates   # -> results/revision/f2b/dev/candidates.json
    python scripts/revision_f2b_dev.py dry-run      # -> results/revision/f2b/dev/final_dry_run.json (the frozen design)
    python scripts/revision_f2b_dev.py inj5-check   # -> results/revision/f2b/dev/inj5_check.json (engine-side only)

``cause`` locates the DT-day error of round 1 under household gaps; ``candidates`` compares the candidate fixes;
``dry-run`` runs the chosen design on every scenario's development draws.  ``inj5-check`` runs the frozen engine on the
injection-5 household table without reading any label (can the balance run on it with frozen code?).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f2b_common as C  # noqa: E402
import revision_f2_runner as R1  # noqa: E402
from src.revision import balance_gaps as G  # noqa: E402
from src.revision import f2b_shrink as B  # noqa: E402

DEV = C.OUT / "dev"
HH_LEVELS = [(0, 5.0), (1, 10.0), (2, 20.0)]


def write(path: Path, obj) -> None:
    R1.write_json(path, obj)
    logging.info("wrote %s", path)


def full_readings(inp: dict) -> pd.DataFrame:
    """Every household-day's would-have-reported kWh on the dev base: metered where online, ``offline_kwh`` of the
    v2 labels where offline (development base only)."""
    lab = pd.read_parquet(C.BASES["v2"]["labels"] / "household_daily_labels.parquet",
                          columns=["household", "date", "offline_kwh"])
    lab["date"] = pd.to_datetime(lab.date)
    wr = lab.pivot(index="household", columns="date", values="offline_kwh").reindex(index=inp["hh"].index,
                                                                                    columns=inp["hh"].columns)
    return inp["hh"].where(inp["hh"].notna(), wr)


# ------------------------------------------------------------------------------------------------ imputers (cause)

def impute_local(hh: pd.DataFrame, idx: pd.Series, half_window: int, bridge_alpha: float = 0.0,
                 bridge_max_gap: int = 7) -> pd.DataFrame:
    """Candidate imputer: neighbour ratio as a ratio of sums over the household's usable days within +/- w days
    (window doubled until 3 days), optionally blended with an adjacent-day bridge (inverse-distance mean of the last
    and next online daily ratios within ``bridge_max_gap`` days, weight ``bridge_alpha``).  NaN where undefined."""
    x = hh.to_numpy(float)
    off = np.isnan(x)
    dt_of = idx.reindex(hh.index).to_numpy()
    est = np.full_like(x, np.nan)
    pos = np.arange(x.shape[1])
    for j in pd.unique(dt_of):
        r = np.flatnonzero(dt_of == j)
        xj, onj = np.where(off[r], 0.0, x[r]), ~off[r]
        s, n = xj.sum(0), onj.sum(0)
        with np.errstate(invalid="ignore", divide="ignore"):
            others = (s[None, :] - xj) / (n[None, :] - 1)
            nb = s / n
        ok = onj & (n[None, :] >= 2) & (others > 0)
        num, den, cnt = np.where(ok, xj, 0.0), np.where(ok, others, 0.0), ok.astype(float)
        rho = np.full(xj.shape, np.nan)
        for w in (half_window, 2 * half_window, 4 * half_window, 8 * half_window, 400):
            ns, ds, cs = (B.window_sum(a, w, axis=1) for a in (num, den, cnt))
            with np.errstate(invalid="ignore", divide="ignore"):
                cand = ns / ds
            fill = np.isnan(rho) & (cs >= 3) & (ds > 0)
            rho[fill] = cand[fill]
        if bridge_alpha > 0:
            with np.errstate(invalid="ignore", divide="ignore"):
                dr = pd.DataFrame(np.where(ok, num / np.where(den > 0, den, 1.0), np.nan))
            prev, nxt = dr.ffill(axis=1).to_numpy(), dr.bfill(axis=1).to_numpy()
            pp = pd.DataFrame(np.where(ok, pos[None, :], np.nan))
            dp = pos[None, :] - pp.ffill(axis=1).to_numpy()
            dn = pp.bfill(axis=1).to_numpy() - pos[None, :]
            wp = np.where(np.isfinite(prev) & (dp <= bridge_max_gap), 1.0 / np.maximum(dp, 1), 0.0)
            wn = np.where(np.isfinite(nxt) & (dn <= bridge_max_gap), 1.0 / np.maximum(dn, 1), 0.0)
            with np.errstate(invalid="ignore", divide="ignore"):
                rb = (np.nan_to_num(prev) * wp + np.nan_to_num(nxt) * wn) / (wp + wn)
            rho = np.where((wp + wn) > 0, bridge_alpha * rb + (1 - bridge_alpha) * rho, rho)
        est[r] = np.where(off[r], rho * nb[None, :], 0.0)
    return pd.DataFrame(est, index=hh.index, columns=hh.columns)


def impute_knn(hh: pd.DataFrame, idx: pd.Series, k: int, half_window: int, target: np.ndarray) -> pd.DataFrame:
    """Candidate imputer: as :func:`impute_local` but the neighbour mean is over the household's ``k`` most correlated
    households of its DT (Pearson correlation of the standardised daily readings over the year's online days).
    Computed only for households with a ``target`` day (NaN elsewhere)."""
    x = hh.to_numpy(float)
    off = np.isnan(x)
    dt_of = idx.reindex(hh.index).to_numpy()
    est = np.full_like(x, np.nan)
    for j in pd.unique(dt_of):
        r = np.flatnonzero(dt_of == j)
        xj, o = x[r], off[r]
        z = np.where(o, np.nan, xj)
        zz = np.nan_to_num((z - np.nanmean(z, 1, keepdims=True)) / (np.nanstd(z, 1, keepdims=True) + 1e-9))
        cor = zz @ zz.T / np.maximum((~o).astype(float) @ (~o).T.astype(float), 1)
        np.fill_diagonal(cor, -np.inf)
        nbr = np.argsort(-cor, axis=1)[:, :k]
        for a in range(len(r)):
            if not (o[a] & target[r[a]]).any():
                continue
            m = np.nanmean(np.where(o[nbr[a]], np.nan, xj[nbr[a]]), 0)
            okd = ~o[a] & np.isfinite(m) & (m > 0)
            num = np.where(okd, np.nan_to_num(xj[a]), 0.0)
            den = np.where(okd, np.nan_to_num(m), 0.0)
            with np.errstate(invalid="ignore", divide="ignore"):
                rho = B.window_sum(num, half_window) / B.window_sum(den, half_window)
            est[r[a]] = np.where(o[a], rho * m, 0.0)
    return pd.DataFrame(est, index=hh.index, columns=hh.columns)


def hh_stats(err: pd.DataFrame | np.ndarray) -> dict:
    a = np.asarray(err, float).ravel()
    a = a[np.isfinite(a)]
    return {"n": int(a.size), "bias_kwh": float(a.mean()), "sd_kwh": float(a.std()), "mae_kwh": float(np.abs(a).mean())}


def gaps_frame(est: dict, lay, eoff_hh: pd.DataFrame, idx: pd.Series) -> pd.DataFrame:
    """The round-1 'gaps' DT-day frame with E^_offline replaced by ``eoff_hh`` (exact; local fill re-applied)."""
    ntl = est["ntl_dt"][0.0]
    ntl_g = G.replace_offline_estimate(ntl, est["eoff_dt"], eoff_hh.fillna(0.0), idx)
    return G.local_fill_frame(ntl_g, lay.missing["f2"], C.RULES_F2.window, C.RULES_F2.min_days)


# ------------------------------------------------------------------------------------------------------- cause

def cmd_cause(args) -> int:
    t0 = time.perf_counter()
    inp = C.load_inputs("v2")
    hh0, idx, truth, dts = inp["hh"], inp["idx"], inp["truth"], inp["dts"]
    full = full_readings(inp)
    est0 = R1.engine(inp, inp["dt15"], hh0)
    ntl0 = est0["ntl_dt"][0.0]
    sel = np.asarray(ntl0.index >= R1.JUL_DEC[0])
    t = truth["dt_theft"].reindex(index=ntl0.index, columns=ntl0.columns)
    err0 = (ntl0 - t)[sel]
    from src.analytics import ntl_engine as N
    or_dt0 = N.per_dt(full.where(hh0.isna(), 0.0), idx, dts).reindex(ntl0.index)
    ntl0_or = ntl0 + est0["eoff_dt"] - or_dt0
    tm = R1.truth_mwh(truth)
    eoff_rs0 = G.offline_estimate_ratio_of_sums(hh0, idx, est0["eoff_rules"]["median"]["household"])
    ntl0_rs = G.replace_offline_estimate(ntl0, est0["eoff_dt"], eoff_rs0, idx)
    base = {
        "household_days": int(hh0.size), "offline_household_days": int(hh0.isna().to_numpy().sum()),
        "offline_share": float(hh0.isna().to_numpy().mean()),
        "households_per_dt": idx.value_counts().reindex(dts).astype(int).to_dict(),
        "frozen_mae_kwh": R1.dt_day_mae(ntl0, truth)["mae_kwh"],
        "oracle_offline_mae_kwh": R1.dt_day_mae(ntl0_or, truth)["mae_kwh"],
        "per_dt_bias_kwh": err0.mean().to_dict(), "per_dt_mae_kwh": err0.abs().mean().to_dict(),
        "per_dt_sd_kwh": err0.std().to_dict(),
        "mae_after_removing_per_dt_bias_kwh": float((err0 - err0.mean()).abs().to_numpy().mean()),
        "annual_error_pct": {"frozen_median_of_ratios": 100 * (ntl0.sum().sum() / 1e3 - tm) / tm,
                             "ratio_of_sums": 100 * (ntl0_rs.sum().sum() / 1e3 - tm) / tm,
                             "oracle_offline_values": 100 * (ntl0_or.sum().sum() / 1e3 - tm) / tm},
        "note": "Jul-Dec DT-day error of the frozen engine on the unperturbed v2 year; oracle = E^_offline replaced by "
                "the would-have-reported values of the labels (development base only)",
    }
    rows = []
    for li, lvl in HH_LEVELS:
        for si in range(C.N_SEEDS["dev"]):
            case = C.build_case("dev", "hh_episodes", li, lvl, si, inp)
            rec = C.run_case(inp, case, B.ShrinkRules())
            est, lay, hh = rec["_est"], rec["_lay"], case["hh"]
            extra = (hh.isna() & hh0.notna()).to_numpy()
            off = hh.isna()
            eo_fz = est["eoff_rules"]["neighbour"]["household"]
            eo_rs = G.offline_estimate_ratio_of_sums(hh, idx, est["eoff_rules"]["median"]["household"])
            imps = {"frozen_median_of_ratios": eo_fz, "round1_ratio_of_sums_month": eo_rs,
                    "local14": impute_local(hh, idx, 14), "local7": impute_local(hh, idx, 7),
                    "local30": impute_local(hh, idx, 30), "local7_bridge_a0.5": impute_local(hh, idx, 7, 0.5),
                    "local7_bridge_a1.0": impute_local(hh, idx, 7, 1.0)}
            if si == 0:
                imps["knn30_local14"] = impute_knn(hh, idx, 30, 14, extra)
            hh_err = {k: hh_stats((v - full).to_numpy()[extra]) for k, v in imps.items()}
            maes = {}
            for k, v in imps.items():
                if k == "knn30_local14":
                    continue
                vv = v.where(off, 0.0).fillna(eo_rs)
                maes[k] = R1.dt_day_mae(gaps_frame(est, lay, vv, idx), truth)["mae_kwh"]
            or_hh = full.where(off, 0.0)
            f_or = gaps_frame(est, lay, or_hh, idx)
            f_rs = gaps_frame(est, lay, eo_rs, idx)
            used = ~lay.missing["f2"].to_numpy(bool)
            imp_dt = (N.per_dt((eo_rs - full).where(off, 0.0), idx, dts).reindex(f_rs.index)).to_numpy(float)
            n_off = N.per_dt(off.astype(float), idx, dts).reindex(f_rs.index).to_numpy(float)
            m = used & sel[:, None]
            sd1 = hh_err["round1_ratio_of_sums_month"]["sd_kwh"]
            rms = float(np.sqrt(np.mean(imp_dt[m] ** 2)))
            V = rec["_f2b"]["V"].to_numpy(float)
            cov = G.household_coverage(hh, idx, dts, f_rs.index).to_numpy(float)
            tt = truth["dt_theft"].reindex(index=f_rs.index, columns=f_rs.columns).to_numpy(float)
            per_dt_mae = {d: float(np.nanmean(np.abs(f_rs.to_numpy(float)[sel, j] - tt[sel, j])))
                          for j, d in enumerate(dts)}
            per_dt_mae_or = {d: float(np.nanmean(np.abs(f_or.to_numpy(float)[sel, j] - tt[sel, j])))
                             for j, d in enumerate(dts)}
            rows.append({
                "level_pct": lvl, "seed": si, "household_days_offline": int(off.to_numpy().sum()),
                "extra_household_days": int(extra.sum()),
                "mae_kwh": {"frozen": rec["variants"]["frozen"]["dt_day_jul_dec"]["mae_kwh"],
                            "f2": rec["variants"]["f2"]["dt_day_jul_dec"]["mae_kwh"],
                            "gaps_round1": R1.dt_day_mae(f_rs, truth)["mae_kwh"],
                            "gaps_oracle_offline": R1.dt_day_mae(f_or, truth)["mae_kwh"],
                            "gaps_with_imputer": maes,
                            "f2_filled_dt_days_only": rec["variants"]["f2"]["dt_day_jul_dec_filled_only"]["mae_kwh"],
                            "f2b_design_candidate": rec["variants"]["f2b"]["dt_day_jul_dec"]["mae_kwh"]},
                "household_day_imputation_error_extra_days": hh_err,
                "dt_day_imputation_error": {
                    "rms_kwh_used_jul_dec": rms, "mean_offline_households_per_dt_day": float(n_off[m].mean()),
                    "independence_ratio": rms / (sd1 * np.sqrt(n_off[m].mean())),
                    "label_free_V_mean_kwh2": float(np.nanmean(V[m])), "actual_mean_sq_kwh2": float(np.mean(imp_dt[m] ** 2)),
                    "corr_abs_error_vs_n_offline": float(np.corrcoef(np.abs(imp_dt[m]), n_off[m])[0, 1])},
                "household_coverage_used_dt_days": {q: float(np.quantile(cov[m], p)) for q, p in
                                                    (("min", 0.0), ("p05", 0.05), ("median", 0.5), ("p95", 0.95))},
                "per_dt_mae_kwh_round1": per_dt_mae, "per_dt_mae_kwh_oracle_offline": per_dt_mae_or,
            })
            logging.info("cause %s s%d: f2 %.2f oracle %.2f", lvl, si, rows[-1]["mae_kwh"]["f2"],
                         rows[-1]["mae_kwh"]["gaps_oracle_offline"])
    write(DEV / "cause.json", {"label": "F2b cause analysis (development: base v2, streams revision.f2b.dev/hh_episodes/*)",
                               "base_unperturbed": base, "hh_episodes": rows,
                               "elapsed_s": round(time.perf_counter() - t0, 1)})
    return 0


# ------------------------------------------------------------------------------------------------ candidates

TAU2 = [1.0, 4.0, 9.0, 16.0, 25.0, 36.0, 64.0, 100.0, 400.0]
HALF_WINDOWS = [3, 7, 14, 21, 30]
CAND_DT_ONLY = [("common_days", 3, 10.0), ("peak_months", 1, 25.0), ("blocks_common", 2, 14),
                ("ct_batch", 4, [13, 0.5]), ("ct_step", 0, [13, 0.5]), ("long_blocks", 1, 60), ("intraday", 1, 12)]
CAND_HH = [("hh_episodes", 0, 5.0), ("hh_episodes", 1, 10.0), ("hh_episodes", 2, 20.0), ("hh_dcu", 0, 2.0),
           ("hh_dcu", 1, 5.0), ("hh_dcu_with_dt", 0, 5.0)]
WITHHOLD_SD = [4.0, 6.0, 8.0, 10.0, 15.0]


def trailing_trend(ntl_dt, dt_day, missing, half_window):
    """Candidate: the local trend over the 2w+1 days ending on the day (no future days)."""
    f = ntl_dt.to_numpy(float)
    e = dt_day.reindex(index=ntl_dt.index, columns=ntl_dt.columns).to_numpy(float)
    used = ~missing.reindex(index=ntl_dt.index, columns=ntl_dt.columns).fillna(False).to_numpy(bool)
    w = 2 * half_window + 1
    c1 = np.cumsum(np.vstack([np.zeros((1, f.shape[1])), np.where(used, f, 0.0)]), axis=0)
    c2 = np.cumsum(np.vstack([np.zeros((1, f.shape[1])), np.where(used, e, 0.0)]), axis=0)
    n = len(f)
    hi = np.arange(1, n + 1)
    lo = np.clip(hi - w, 0, n)
    with np.errstate(invalid="ignore", divide="ignore"):
        q = (c1[hi] - c1[lo]) / (c2[hi] - c2[lo])
    return np.where(used, q * e, np.nan)


def cmd_candidates(args) -> int:
    t0 = time.perf_counter()
    inp = C.load_inputs("v2")
    est0 = R1.engine(inp, inp["dt15"], inp["hh"])
    truth = inp["truth"]
    tm = R1.truth_mwh(truth)
    jobs = [("unperturbed", 0, None, 0)]
    jobs += [(sc, li, lvl, si) for sc, li, lvl in CAND_HH + CAND_DT_ONLY for si in range(C.N_SEEDS["dev"])]
    out = []
    for sc, li, lvl, si in jobs:
        if sc == "unperturbed":
            case = {"dt15": inp["dt15"], "hh": inp["hh"], "meta": {}, "scenario": "unperturbed", "level": None}
        else:
            case = C.build_case("dev", sc, li, lvl, si, inp)
        rec = C.run_case(inp, case, B.ShrinkRules(), est0=est0, real_engine=case["hh"] is not inp["hh"])
        lay, est, fb = rec["_lay"], rec["_est"], rec["_f2b"]
        f2 = lay.dt_day["f2"]
        V = fb["V"]
        fac = C.drift_factors(est, G.dt_day_missing(case["dt15"]), C.C1.ltech_day_for(case, inp["ltech_day"]),
                              C.C1.head_day_for(case, est["head_day"]))
        dtd = est["dt_day"].div(fac.reindex(est["dt_day"].index).to_numpy(float), axis=0)
        grid = {}
        for hw in HALF_WINDOWS:
            T = B.local_trend(f2, dtd, lay.missing["f2"], hw).to_numpy(float)
            Tt = trailing_trend(f2, dtd, lay.missing["f2"], hw)
            v = V.reindex(index=f2.index, columns=f2.columns).to_numpy(float)
            for tau2 in TAU2:
                w = np.where(np.isfinite(v), tau2 / (tau2 + np.maximum(v, 0.0)), 1.0)
                for mode, TT in (("centred", T), ("trailing", Tt)):
                    o = np.where(np.isfinite(TT), TT + w * (f2.to_numpy(float) - TT), f2.to_numpy(float))
                    fr = pd.DataFrame(o, index=f2.index, columns=f2.columns)
                    grid[f"{mode}|hw{hw}|tau{tau2:g}"] = {"mae_kwh": R1.dt_day_mae(fr, truth)["mae_kwh"],
                                                          "error_pct": 100 * (o.sum() / 1e3 - tm) / tm}
        # unconditional smoothing (w = 0) and the withholding rule
        unc = {}
        for hw in (7, 14):
            T = B.local_trend(f2, dtd, lay.missing["f2"], hw)
            fr = T.where(T.notna(), f2)
            unc[f"hw{hw}"] = {"mae_kwh": R1.dt_day_mae(fr, truth)["mae_kwh"],
                              "error_pct": 100 * (fr.to_numpy(float).sum() / 1e3 - tm) / tm}
        wh = {}
        sel = np.asarray(f2.index >= R1.JUL_DEC[0])
        for s in WITHHOLD_SD:
            keep = ~B.withhold_mask(V.reindex(index=f2.index, columns=f2.columns), s)
            d = R1.dt_day_mae(f2.where(keep), truth)
            wh[f"sd{s:g}"] = {"mae_kwh_issued": d["mae_kwh"], "issued_jul_dec": d["n"],
                              "coverage_jul_dec": d["n"] / float(sel.sum() * f2.shape[1])}
        row = {"scenario": sc, "level": lvl, "seed": si,
               "f2": {"mae_kwh": rec["variants"]["f2"]["dt_day_jul_dec"]["mae_kwh"],
                      "error_pct": rec["variants"]["f2"]["error_pct"]},
               "frozen": {"mae_kwh": rec["variants"]["frozen"]["dt_day_jul_dec"]["mae_kwh"],
                          "error_pct": rec["variants"]["frozen"]["error_pct"]},
               "shrink_grid": grid, "unconditional_smoothing": unc, "withhold": wh,
               "f2b_info": rec["f2b_info"]}
        if case["hh"] is not inp["hh"]:
            hh = case["hh"]
            eo = impute_local(hh, inp["idx"], 14).where(hh.isna(), 0.0)
            eo = eo.fillna(G.offline_estimate_ratio_of_sums(hh, inp["idx"], est["eoff_rules"]["median"]["household"]))
            ntl_g = G.replace_offline_estimate(est["ntl_dt"][0.0], est["eoff_dt"], eo, inp["idx"])
            ntl_d = G.corrected_ntl_dt(ntl_g, est["dt_day"], fac)
            f_loc = G.local_fill_frame(ntl_d, lay.missing["f2"], C.RULES_F2.window, C.RULES_F2.min_days)
            V2, _ = B.household_noise_variance(hh, inp["idx"], f_loc.columns, B.ShrinkRules())
            sh, _ = B.shrink(f_loc, dtd, lay.missing["f2"], V2, B.ShrinkRules())
            row["imputer_local14"] = {"mae_kwh_no_shrink": R1.dt_day_mae(f_loc, truth)["mae_kwh"],
                                      "mae_kwh_with_shrink_hw14_tau25": R1.dt_day_mae(sh, truth)["mae_kwh"],
                                      "error_pct_with_shrink": 100 * (sh.to_numpy(float).sum() / 1e3 - tm) / tm}
        out.append(row)
        logging.info("cand %s %s s%d: f2 %.2f centred|hw14|tau25 %.2f", sc, lvl, si, row["f2"]["mae_kwh"],
                     grid["centred|hw14|tau25"]["mae_kwh"])
    # aggregate: worst MAE over seeds per (scenario, level) and design key
    agg = {}
    keys = list(out[0]["shrink_grid"])
    for k in keys:
        cell = {}
        for sc, li, lvl in [("unperturbed", 0, None)] + CAND_HH + CAND_DT_ONLY:
            rs = [r for r in out if r["scenario"] == sc and json.dumps(r["level"]) == json.dumps(lvl)]
            cell[f"{sc}|{json.dumps(lvl)}"] = {"mae_max": max(r["shrink_grid"][k]["mae_kwh"] for r in rs),
                                               "err_min": min(r["shrink_grid"][k]["error_pct"] for r in rs),
                                               "err_max": max(r["shrink_grid"][k]["error_pct"] for r in rs)}
        cell["_worst_mae_all"] = max(v["mae_max"] for v in cell.values())
        agg[k] = cell
    ref = {}
    for sc, li, lvl in [("unperturbed", 0, None)] + CAND_HH + CAND_DT_ONLY:
        rs = [r for r in out if r["scenario"] == sc and json.dumps(r["level"]) == json.dumps(lvl)]
        ref[f"{sc}|{json.dumps(lvl)}"] = {"f2_mae_max": max(r["f2"]["mae_kwh"] for r in rs),
                                          "f2_err_min": min(r["f2"]["error_pct"] for r in rs),
                                          "f2_err_max": max(r["f2"]["error_pct"] for r in rs)}
    write(DEV / "candidates.json", {"label": "F2b candidate fixes (development: base v2, streams revision.f2b.dev/*)",
                                    "tau2": TAU2, "half_windows": HALF_WINDOWS, "withhold_sd_kwh": WITHHOLD_SD,
                                    "runs": out, "aggregate_shrink_grid": agg, "aggregate_f2": ref,
                                    "elapsed_s": round(time.perf_counter() - t0, 1)})
    return 0


# ------------------------------------------------------------------------------------------------ dry run

def cmd_dry_run(args) -> int:
    import revision_f2b_score as S
    t0 = time.perf_counter()
    inp = C.load_inputs("v2")
    est0 = R1.engine(inp, inp["dt15"], inp["hh"])
    rows = []
    for sc, li, lvl, si in S.jobs("dev"):
        case = C.build_case("dev", sc, li, lvl, si, inp)
        rec = C.run_case(inp, case, S.SHRINK, est0=est0, real_engine=case["hh"] is not inp["hh"],
                         param_sweep=S.param_sweep_for(sc, li, si))
        rec["seed"] = si
        rows.append(S.slim(rec))
        logging.info("dry %s L%d s%d: f2 %.2f/%.2f f2b %.2f/%.2f", sc, li, si, rec["variants"]["f2"]["error_pct"],
                     rec["variants"]["f2"]["dt_day_jul_dec"]["mae_kwh"], rec["variants"]["f2b"]["error_pct"],
                     rec["variants"]["f2b"]["dt_day_jul_dec"]["mae_kwh"])
    (DEV / "dry_run_runs.jsonl").write_text("\n".join(json.dumps(r, default=R1._json) for r in rows) + "\n",
                                            encoding="utf-8")
    return dry_run_summary(t0)


def dry_run_summary(t0=None) -> int:
    import revision_f2b_score as S
    t0 = time.perf_counter() if t0 is None else t0
    rows = [json.loads(x) for x in (DEV / "dry_run_runs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    des = S.design_for_summary()
    s = S.summarise_all(rows, des, unperturbed=None)
    write(DEV / "final_dry_run.json", {"label": "F2b dry run of the frozen design on development draws (base v2, "
                                                "streams revision.f2b.dev/*; 3 seeds per level)", "summary": s,
                                       "elapsed_s": round(time.perf_counter() - t0, 1)})
    return 0


# ------------------------------------------------------------------------------------------------ inj5 check

def cmd_inj5_check(args) -> int:
    """Frozen engine on the injection-5 household table; no label file is opened."""
    t0 = time.perf_counter()
    v2 = C.load_inputs("v2", with_truth=False)
    i5 = C.load_inputs("inj5", with_truth=False)
    est = R1.engine(i5, i5["dt15"], i5["hh"])
    same_mask = bool((i5["hh"].isna().to_numpy() == v2["hh"].isna().to_numpy()).all())
    diff = int((~np.isclose(i5["hh"].fillna(-1).to_numpy(), v2["hh"].fillna(-1).to_numpy())).sum())
    hh_rows_differ = int((~np.isclose(i5["hh"].fillna(-1).to_numpy(), v2["hh"].fillna(-1).to_numpy())).any(axis=1).sum())
    write(DEV / "inj5_check.json", {
        "label": "Can the frozen balance run on injection 5? Engine-side check only: no label or truth file read",
        "household_table": str(C.BASES["inj5"]["hh"].relative_to(ROOT).as_posix()),
        "same_households_and_days_as_v2": bool(i5["hh"].index.equals(v2["hh"].index)
                                               and i5["hh"].columns.equals(v2["hh"].columns)),
        "same_offline_mask_as_v2": same_mask, "household_days_with_a_different_reading": diff,
        "households_with_a_different_reading": hh_rows_differ,
        "engine_ran": True, "dt_days_estimated": int(np.isfinite(est["ntl_dt"][0.0].to_numpy()).sum()),
        "elapsed_s": round(time.perf_counter() - t0, 1)})
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("cause", cmd_cause), ("candidates", cmd_candidates), ("dry-run", cmd_dry_run),
                     ("dry-run-summary", lambda a: dry_run_summary()),
                     ("inj5-check", cmd_inj5_check)):
        sub.add_parser(name).set_defaults(fn=fn)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    warnings.simplefilter("ignore", FutureWarning)
    warnings.simplefilter("ignore", RuntimeWarning)
    logging.getLogger("src.data_source.config").setLevel(logging.WARNING)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
