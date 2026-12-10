"""Dataset v2, step C stop: diagnosis of the DT 652 loading failure, with no power flow.

Reads results/year_2024_v2/ (households.parquet, selection_v2.parquet, state.parquet,
run_info.json) and the v2 source library.  Household true kW = selected source day's
96 blocks x f(d) (generator_v2.household_kw_day).  Writes
results/layer3_v2/dt_diagnosis.json.

Items: 1 diversity per DT-phase; 2 ADMD by group size (stream "diagnosis.admd/v2",
1,000 draws per n without replacement from the 6,928 generated households); 3 DT 652
phase A/C peaks with f = 1; 4 breakdown of 2024-08-13 09:00 dt_652_1 phase C;
5 time of day of each DT's five highest steps (max phase loading, from state.parquet).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_source import config  # noqa: E402
from src.data_source import generator_v2 as G  # noqa: E402

Y2 = ROOT / "results" / "year_2024_v2"
Y1 = ROOT / "results" / "year_2024"
OUT = ROOT / "results" / "layer3_v2" / "dt_diagnosis.json"
NS = [25, 50, 85, 150, 300, 1000]
DRAWS = 1000
STREAM = "diagnosis.admd/v2"
B = 96


def ts(day: int, blk: int) -> str:
    return str(pd.Timestamp("2024-01-01") + pd.Timedelta(days=day, minutes=15 * blk))


def tod_bucket(h: int) -> str:
    if 5 <= h < 11:
        return "morning_05_11"
    if 11 <= h < 17:
        return "afternoon_11_17"
    if 17 <= h < 23:
        return "evening_17_23"
    return "night_23_05"


def main() -> int:
    frozen = G.load_frozen()
    run = json.loads((Y2 / "run_info.json").read_text(encoding="utf-8"))
    exp_peak = float(run["design_peak"]["pool_avg_peak_kw"])
    hh = pd.read_parquet(Y2 / "households.parquet")
    sel = pd.read_parquet(Y2 / "selection_v2.parquet", columns=["household", "source", "source_row"])
    order = sel.household.to_numpy()[::366]
    n = len(order)
    rows = sel.source_row.to_numpy().reshape(n, 366)
    if not (sel.household.to_numpy().reshape(n, 366) == order[:, None]).all():
        raise ValueError("selection table is not household-major")
    src = sel.source.to_numpy()[::366]
    hh = hh.set_index("household").loc[order].reset_index()
    lib = G.build_library()
    f = lib.factor
    kw = lib.kw.astype(np.float32)

    # groups: 39 DT-phases
    hh["dtp"] = hh.dt.astype(str) + "_" + hh.lv_phase.astype(str)
    groups = sorted(hh.dtp.unique())
    gi = {g: i for i, g in enumerate(groups)}
    Gm = np.zeros((len(groups), n), np.float32)
    Gm[hh.dtp.map(gi).to_numpy(), np.arange(n)] = 1.0
    nG = Gm.sum(1)

    # ADMD draws
    rng = config.rng(STREAM)
    W, labels = [], []
    for k in NS:
        for _ in range(DRAWS):
            idx = rng.choice(n, size=k, replace=False)
            w = np.zeros(n, np.float32)
            w[idx] = 1.0 / k
            W.append(w)
        labels += [k] * DRAWS
    W = np.vstack(W)
    labels = np.array(labels)

    g_max = np.full(len(groups), -np.inf); g_at = np.zeros((len(groups), 2), int)
    g_max_u = np.full(len(groups), -np.inf); g_at_u = np.zeros((len(groups), 2), int)
    w_max = np.full(len(W), -np.inf)
    feeder_max, feeder_at = -np.inf, (0, 0)
    for d in range(366):
        xu = kw[rows[:, d]]                       # (n, 96) uncalibrated
        x = xu * np.float32(f[d])
        s = Gm @ x                                # (39, 96)
        su = Gm @ xu
        m = s.max(1); a = s.argmax(1)
        better = m > g_max; g_max[better] = m[better]; g_at[better] = np.c_[np.full(better.sum(), d), a[better]]
        mu = su.max(1); au = su.argmax(1)
        better = mu > g_max_u; g_max_u[better] = mu[better]; g_at_u[better] = np.c_[np.full(better.sum(), d), au[better]]
        w_max = np.maximum(w_max, (W @ x).max(1))
        fm = x.mean(0)
        if fm.max() > feeder_max:
            feeder_max, feeder_at = float(fm.max()), (d, int(fm.argmax()))

    # 1 diversity
    item1 = []
    for g, i in gi.items():
        item1.append({"dt_phase": g, "households": int(nG[i]),
                      "realised_peak_kw_per_hh": round(float(g_max[i] / nG[i]), 4),
                      "ratio_to_expected": round(float(g_max[i] / nG[i] / exp_peak), 3),
                      "at": ts(*g_at[i])})
    item1.sort(key=lambda r: -r["ratio_to_expected"])

    # 2 ADMD
    item2 = []
    for k in NS:
        v = w_max[labels == k]
        item2.append({"n": k, "median_kw": round(float(np.median(v)), 4),
                      "p95_kw": round(float(np.percentile(v, 95)), 4),
                      "median_ratio_to_expected": round(float(np.median(v) / exp_peak), 3),
                      "p95_ratio_to_expected": round(float(np.percentile(v, 95) / exp_peak), 3)})
    item2.append({"n": n, "full_feeder_kw": round(feeder_max, 4),
                  "ratio_to_expected": round(feeder_max / exp_peak, 3), "at": ts(*feeder_at)})

    # 3 calibration share, DT 652 A and C
    st = pd.read_parquet(Y2 / "state.parquet")
    item3 = {}
    for ph in "ac":
        i = gi[f"dt_652_1_{ph}"]
        d, b = g_at[i]
        item3[ph] = {"calibrated_peak_kw": round(float(g_max[i]), 2), "calibrated_at": ts(d, b),
                     "f_at_calibrated_peak": round(float(f[d]), 4),
                     "uncalibrated_peak_kw": round(float(g_max_u[i]), 2), "uncalibrated_at": ts(*g_at_u[i]),
                     "f_at_uncalibrated_peak_date": round(float(f[g_at_u[i][0]]), 4)}
        col = st[f"load_pct_dt_652_1_{ph}"].to_numpy()
        kser = np.concatenate([(Gm[i] @ (kw[rows[:, dd]] * np.float32(f[dd]))) for dd in range(366)])
        pu_per_kw = float(np.median(col[kser > 1] / 100 / kser[kser > 1]))
        item3[ph].update({
            "state_peak_pu": round(float(col.max() / 100), 3),
            "state_peak_at": str(st.timestamp.iloc[int(col.argmax())]),
            "alignment_corr_kw_vs_state_pu": round(float(np.corrcoef(kser, col)[0, 1]), 5),
            "median_pu_per_kw": round(pu_per_kw, 5),
            "uncalibrated_peak_pu_scaled_estimate": round(float(g_max_u[i]) * pu_per_kw, 3)})

    # 4 breakdown 2024-08-13 09:00, dt_652_1 phase C
    day = (pd.Timestamp("2024-08-13") - pd.Timestamp("2024-01-01")).days
    blk = 36
    mask = (hh.dtp == "dt_652_1_c").to_numpy()
    r = rows[mask, day]
    kv = kw[r, blk] * f[day]
    days = lib.days.reset_index(drop=True)
    daily = days.kwh.to_numpy()
    pct_daily = days.groupby("household").kwh.rank(pct=True).to_numpy()
    blk_rank = pd.Series(kw[:, blk]).groupby(days.household.to_numpy()).rank(pct=True).to_numpy()
    tbl = pd.DataFrame({"household": hh.household.to_numpy()[mask], "source": src[mask],
                        "source_date": days.date.to_numpy()[r].astype("datetime64[D]").astype(str),
                        "kw": kv, "source_daily_kwh": daily[r],
                        "daily_kwh_percentile_in_own_source": pct_daily[r],
                        "block_kw_percentile_in_own_source": blk_rank[r]})
    tot = float(tbl.kw.sum())
    tbl["share"] = tbl.kw / tot
    tbl = tbl.sort_values("kw", ascending=False)
    top = tbl.head(10).round(4).to_dict("records")
    item4 = {"timestamp": ts(day, blk), "factor": round(float(f[day]), 4), "households": int(mask.sum()),
             "distinct_sources": int(tbl.source.nunique()),
             "distinct_source_days": int(tbl.groupby(["source", "source_date"]).ngroups),
             "phase_total_kw": round(tot, 2), "kw_per_hh": round(tot / mask.sum(), 4),
             "state_pu": round(float(st.loc[st.timestamp == pd.Timestamp(ts(day, blk)),
                                             "load_pct_dt_652_1_c"].iloc[0] / 100), 3),
             "top10": top, "top10_share": round(float(tbl.head(10).share.sum()), 4),
             "zero_kw_households": int((tbl.kw <= 0).sum()),
             "daily_kwh_pct_ge_0_95": int((tbl.daily_kwh_percentile_in_own_source >= 0.95).sum()),
             "daily_kwh_pct_ge_0_99": int((tbl.daily_kwh_percentile_in_own_source >= 0.99).sum()),
             "daily_kwh_pct_median": round(float(tbl.daily_kwh_percentile_in_own_source.median()), 3),
             "block_kw_pct_ge_0_95": int((tbl.block_kw_percentile_in_own_source >= 0.95).sum()),
             "block_kw_pct_median": round(float(tbl.block_kw_percentile_in_own_source.median()), 3)}

    # 5 peak timing per DT (max phase loading per step)
    st1 = pd.read_parquet(Y1 / "state.parquet")
    dts = sorted({c[len("load_pct_"):-2] for c in st.columns if c.startswith("load_pct_dt_")})
    item5 = []
    for name, s_ in (("v2", st), ("v1", st1)):
        for dt in dts:
            v = s_[[f"load_pct_{dt}_{p}" for p in "abc"]].max(1)
            top5 = s_.timestamp[v.nlargest(5).index]
            cnt = pd.Series([tod_bucket(t.hour) for t in top5]).value_counts().to_dict()
            item5.append({"dataset": name, "dt": dt, "top5": [str(t) for t in top5],
                          **{k: int(cnt.get(k, 0)) for k in ("morning_05_11", "afternoon_11_17",
                                                              "evening_17_23", "night_23_05")}})

    out = {"expected_peak_kw_per_hh": exp_peak, "frozen_counts": frozen["counts"].get("per_bus_va", frozen["counts"]["per_bus"]),
           "households": n, "stream_admd": STREAM, "draws": DRAWS,
           "item1_diversity": item1, "item2_admd": item2, "item3_calibration_share": item3,
           "item4_breakdown": item4, "item5_peak_timing": item5}
    OUT.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
