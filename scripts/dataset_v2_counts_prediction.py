"""Dataset v2: diversity-aware household counts and a no-power-flow prediction of DT loadings
(user decisions 2026-11-20, after the DT 652 stop).  Writes results/layer3_v2/counts_prediction.json.

1. ADMD medians (generator_v2.admd_medians, stream diagnosis.admd/v2, 1,000 draws per n) of the
   base population: the V-a-count population of the stopped run (6,928 households, rebuilt with
   simulation_v2.build_population_v2 and checked against results/year_2024_v2/selection_v2.parquet
   while that file is the stopped run's), calibrated and with f = 1.
2. Anchors ADMD(inf): the expected-series peak per household (V-a h_bar x s_design), calibrated
   and uncalibrated.
3. Counts per variant: (a) calibration ON, (b) calibration OFF (f = 1), each with its own curve.
4. Prediction per variant: the population is built as a rerun would build it; DT-phase kW are
   reconstructed (selected source day x f(d)) and converted to pu with each DT phase's median
   pu per kW from the stopped run (state.parquet; steps above 1 kW, as in the diagnosis).
5. SLDC FY 2023-24 monthly maximum demand (calibration rule).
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
from src.data_source import sgcc  # noqa: E402
from src.data_source import simulation_v2 as S2  # noqa: E402
from src.data_source.feeder_model import build_network  # noqa: E402

Y2 = ROOT / "results" / "year_2024_v2"
OUT = ROOT / "results" / "layer3_v2" / "counts_prediction.json"
SLDC = ROOT / "data" / "delhi_sldc_monthly_2023_25.csv"
FLAG_PU, STOP_PU = 1.4, 1.5
DIAG_ITEM2 = {25: 0.8712, 50: 0.7220, 85: 0.6526, 150: 0.6006, 300: 0.5578, 1000: 0.5166}


def tod_bucket(h: int) -> str:
    return ("morning_05_11" if 5 <= h < 11 else "afternoon_11_17" if 11 <= h < 17
            else "evening_17_23" if 17 <= h < 23 else "night_23_05")


def phase_series(lib, rows, dt_phase_idx, n_groups, calibrated) -> np.ndarray:
    """(n_groups, 366 * 96) kW per group from selected rows (x f(d) if calibrated)."""
    Gm = np.zeros((n_groups, rows.shape[0]), np.float32)
    Gm[dt_phase_idx, np.arange(rows.shape[0])] = 1.0
    kw = lib.kw.astype(np.float32)
    out = np.empty((n_groups, rows.shape[1] * 96), np.float32)
    for d in range(rows.shape[1]):
        x = kw[rows[:, d]]
        if calibrated:
            x = x * np.float32(lib.factor[d])
        out[:, d * 96:(d + 1) * 96] = Gm @ x
    return out


def sldc_fy2324() -> dict:
    t = pd.read_csv(SLDC, comment="#")
    t = t[(t.fy == "2023-24") & (t.quantity == "max_demand_mw")].reset_index(drop=True)
    vals = [{"month": r.month, "calendar_year": int(r.calendar_year), "max_demand_mw": float(r.value),
             "overprinted": r.reading_2 == "overprinted", "flag": (r.flag if isinstance(r.flag, str) else "")}
            for r in t.itertuples()]
    v = {x["month"]: x["max_demand_mw"] for x in vals}
    peak = max(vals, key=lambda x: x["max_demand_mw"])
    jas = np.mean([v["Jul"], v["Aug"], v["Sep"]]); mj = np.mean([v["May"], v["Jun"]])
    rule = ("calibration OFF" if peak["month"] in ("Apr", "May", "Jun") else
            "calibration ON" if peak["month"] in ("Jul", "Aug", "Sep") else "STOP")
    return {"values_apr_to_mar": vals, "peak_month": peak["month"], "peak_mw": peak["max_demand_mw"],
            "peak_label_overprinted": peak["overprinted"],
            "jul_sep_mean_mw": float(jas), "may_jun_mean_mw": float(mj), "ratio_jas_over_mj": float(jas / mj),
            "overprinted_months_used": [x["month"] for x in vals if x["overprinted"]],
            "rule_result": rule}


def main() -> int:
    frozen = G.load_frozen()
    net = build_network("B")
    dts = net["dts"]
    m = sgcc.load_matrix()
    lib = G.build_library()
    va = {str(b): int(n) for b, n in frozen["counts"].get("per_bus_va", frozen["counts"]["per_bus"]).items()}

    # 1. base population (V-a counts) and its ADMD medians
    base = S2.build_population_v2(net=net, matrix=m, lib=lib, counts=va)
    rows0 = base.selection.rows
    sel_file = Y2 / S2.SELECTION_FILE
    check = None
    if sel_file.exists():
        s = pd.read_parquet(sel_file, columns=["source_row"])
        if len(s) == rows0.size:
            check = bool((s.source_row.to_numpy().reshape(rows0.shape) == rows0).all())
    adm = G.admd_medians(lib.kw, rows0, lib.factor)
    repro = {k: round(adm["calibrated"][adm["ns"].index(k)], 4) for k in DIAG_ITEM2}
    if repro != DIAG_ITEM2:
        raise ValueError(f"ADMD medians {repro} do not reproduce diagnosis item 2 {DIAG_ITEM2}")

    # 2. anchors
    a = G.assign_sources(m, sgcc.eligibility(m, S2.S.calendar_days()))
    v2 = a["v2_source"]
    w = pd.Series(v2[v2 != ""]).value_counts()
    o = G.frozen_options()
    a_inf = {True: float(G.expected_series(lib, w, o).max()),
             False: float(G.expected_series(lib, w, G.GenOptions(o.temperature_matching, False, o.k)).max())}
    if abs(a_inf[True] - float(frozen["counts"]["pool_avg_peak_kw"])) > 1e-6:
        raise ValueError(f"calibrated anchor {a_inf[True]} != frozen pool_avg_peak_kw")

    # pu per kW per DT phase from the stopped run (households of the base population)
    names = list(dts["name"])
    grp = [f"{n}_{p}" for n in names for p in "abc"]
    st = pd.read_parquet(Y2 / "state.parquet")
    gidx0 = base.hh.dt_index * 3 + base.hh.phase
    k0 = phase_series(lib, rows0, gidx0, len(grp), True)
    pu_per_kw = {}
    for i, g in enumerate(grp):
        col = st[f"load_pct_{g}"].to_numpy() / 100.0
        ok = k0[i] > 1.0
        pu_per_kw[g] = float(np.median(col[ok] / k0[i][ok]))
    base_pred_max = {g: float((k0[i] * pu_per_kw[g]).max()) for i, g in enumerate(grp)}
    base_state_max = {g: float(st[f"load_pct_{g}"].max() / 100) for g in grp}

    sldc = sldc_fy2324()
    chosen = {"calibration ON": True, "calibration OFF": False}.get(sldc["rule_result"])

    out = {"admd": {"stream": G.ADMD_STREAM, "draws": G.ADMD_DRAWS, "base_population": "V-a counts 6,928 (stopped run)",
                    "base_matches_stopped_run_selection": check, **adm,
                    "a_inf_calibrated": a_inf[True], "a_inf_uncalibrated": a_inf[False]},
           "pu_per_kw": pu_per_kw,
           "base_check_predicted_vs_state_max_pu": {g: [round(base_pred_max[g], 3), round(base_state_max[g], 3)]
                                                    for g in grp},
           "sldc_fy2023_24": sldc, "chosen_calibration": chosen, "variants": {}}

    for key, cal in (("a_calibration_on", True), ("b_calibration_off", False)):
        curve = G.ADMDCurve(tuple(adm["ns"]), tuple(adm["calibrated" if cal else "uncalibrated"]), a_inf[cal])
        dc = G.diversity_counts(curve, dts)
        pop = S2.build_population_v2(net=net, matrix=m, lib=lib, counts=dc["counts"], calibration=cal)
        hh = pop.hh
        gidx = hh.dt_index * 3 + hh.phase
        k = phase_series(lib, pop.selection.rows, gidx, len(grp), cal)
        pu = np.vstack([k[i] * pu_per_kw[g] for i, g in enumerate(grp)])
        placed = np.bincount(gidx, minlength=len(grp))
        ph = dc["per_phase"].copy()
        ph["group"] = ph.dt + "_" + ph.phase
        ph = ph.set_index("group").reindex(grp)
        tab = []
        for i, g in enumerate(grp):
            j = int(pu[i].argmax())
            tab.append({"dt_phase": g, "design_kw": round(float(ph.design_kw.iloc[i]), 3),
                        "n_solved": round(float(ph.n.iloc[i]), 2), "n_placed": int(placed[i]),
                        "pred_max_pu": round(float(pu[i, j]), 3),
                        "at": str(pd.Timestamp("2024-01-01") + pd.Timedelta(minutes=15 * j)),
                        "flag_ge_1_4": bool(pu[i, j] >= FLAG_PU), "stop_ge_1_5": bool(pu[i, j] >= STOP_PU)})
        timing = []
        for di, name in enumerate(names):
            v = pu[3 * di:3 * di + 3].max(0)
            top = np.argsort(-v, kind="stable")[:5]
            tt = [pd.Timestamp("2024-01-01") + pd.Timedelta(minutes=15 * int(t)) for t in top]
            cnt = pd.Series([tod_bucket(t.hour) for t in tt]).value_counts().to_dict()
            timing.append({"dt": name, "top5": [str(t) for t in tt],
                           "months": pd.Series([t.month for t in tt]).value_counts().sort_index().to_dict(),
                           **{b: int(cnt.get(b, 0)) for b in ("morning_05_11", "afternoon_11_17",
                                                             "evening_17_23", "night_23_05")}})
        feeder = phase_series(lib, pop.selection.rows, np.zeros(len(gidx), int), 1, cal)[0]
        jf = int(feeder.argmax())
        src = pop.sources
        h004 = {p: int(((hh.dt == "dt_652_1") & (hh.phase == i) & (src == "H004")).sum()) for i, p in enumerate("abc")}
        out["variants"][key] = {
            "calibration": cal, "a_inf": a_inf[cal], "counts": dc["counts"], "total": dc["total"],
            "dt_phases": tab, "max_pred_pu": round(float(pu.max()), 3),
            "phases_ge_1_4": [r["dt_phase"] for r in tab if r["flag_ge_1_4"]],
            "phases_ge_1_5": [r["dt_phase"] for r in tab if r["stop_ge_1_5"]],
            "dt_top5_timing": timing,
            "feeder_peak": {"kw": round(float(feeder[jf]), 1), "kw_per_hh": round(float(feeder[jf]) / dc["total"], 4),
                            "at": str(pd.Timestamp("2024-01-01") + pd.Timedelta(minutes=15 * jf))},
            "h004_on_dt_652_by_phase": h004,
            "continuation_share": pop.selection.info["continuation_share"]}
        del pop, k, pu, feeder

    OUT.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print("written", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
