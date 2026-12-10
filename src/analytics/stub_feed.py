"""Feed files for the Phase 5 dashboard stub (and the real Layer 4): label-free engine outputs in small JSON files.

Engine inputs only, as every module of this package (the leakage guard scans it): the consumer meters' daily energy
from the head-end archive, the roster (household -> DT), the twin-rule mask (:func:`ntl_step.same_source_mask`, owner
decision D3: used only to exclude same-source peers), the frozen Stage 5 detector's day scores, the DT-balance theft
estimate and the thermal engine's reference and forecast trajectories.  Nothing here reads a label or a truth file, and
no value is a feature derived from a voltage (owner decisions 7 and the Phase 4 rule).

Lists carry the **method that produced them** and a plain statement of what it was tested to do; the tested figures
themselves live in ``src/dashboard_stub/claims.json`` with their sources.

- :func:`c1_lists`: the frozen Phase 4b method (C1: a step in a household's energy against its DT peers, twins
  excluded, t score, whole segment) at each month-end: the household ranking, the 1 % monthly list and the top
  suspects per DT.
- :func:`stage5_lists`: the frozen Stage 5 Jokar SVM ('update', ungated) for the tariff-shift attacks (h5, h6): the
  households ranked by the share of the month's days flagged, taking the scores of the folds that hold h5 and h6 out.
- :func:`balance_monthly`: the DT-balance theft estimate per DT and month, and the feeder's.
- :func:`thermal_days`: the thermal engine's reference hot-spot trajectory of chosen days and the day-ahead forecasts
  issued for them.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import ntl_engine as N
from . import ntl_step as S

BUDGET = 0.01                       # the 1 % monthly inspection budget (pre-registration, section 4)
PER_DT_TOP = 5
STAGE5_FOLDS = ("h5", "h6")
C1_LABEL = ("Phase 4b method C1 (config/layer3_ntl_4b_frozen.yaml): a step in the household's daily energy against "
            "its DT peers, same-source households excluded, t score, whole segment")
STAGE5_LABEL = ("Stage 5 Jokar SVM, 'update' variant, ungated (config/layer3_ntl_params_v2.yaml); ranking by the "
                "share of the month's days flagged, scores of the folds that hold h5 and h6 out")


def budget_n(n: int, budget: float = BUDGET) -> int:
    """Households on a monthly list: round(budget x scored), at least 1 (the evaluator's rounding)."""
    return max(1, int(round(budget * n)))


def _meter_id(household: str) -> str:
    return "c" + household.split("_")[1]


def month_cutoffs(first: str = "2024-07", last: str = "2024-12") -> list[pd.Timestamp]:
    return [p.end_time.normalize() for p in pd.period_range(first, last, freq="M")]


def _ranked(score: np.ndarray, eligible: np.ndarray, tie: np.ndarray | None = None) -> np.ndarray:
    """Positions of the eligible households, best first (ties by the second key, then by position)."""
    pos = np.flatnonzero(eligible & ~np.isnan(score))
    key2 = np.zeros(len(score)) if tie is None else np.nan_to_num(tie, nan=-np.inf)
    return pos[np.lexsort((pos, -key2[pos], -score[pos]))]


def _entries(order: np.ndarray, ids: list, dt_of: np.ndarray, extra: dict, limit: int | None = None) -> list:
    out = []
    for r, i in enumerate(order[:limit], start=1):
        e = {"rank": r, "household": ids[i], "meter_id": _meter_id(ids[i]), "dt": str(dt_of[i])}
        e.update({k: (None if v is None or (isinstance(v, float) and not np.isfinite(v)) else v)
                  for k, v in ((k, x[i]) for k, x in extra.items())})
        out.append(e)
    return out


def _lists(ids, dt_of, score, eligible, extra, tie=None) -> dict:
    order = _ranked(score, eligible, tie)
    n_list = budget_n(len(order))
    per_dt = {}
    for d in sorted(set(dt_of)):
        sub = order[dt_of[order] == d]
        per_dt[d] = _entries(sub, ids, dt_of, extra, PER_DT_TOP)
        for e, i in zip(per_dt[d], sub[:PER_DT_TOP]):
            e["overall_rank"] = int(np.flatnonzero(order == i)[0]) + 1
    return {"n_eligible": int(len(order)), "list_size": n_list,
            "list_1pct": _entries(order, ids, dt_of, extra, n_list), "per_dt": per_dt}


def c1_lists(hh: pd.DataFrame, consumer_dt: pd.Series, exclude: np.ndarray, cutoffs=None) -> dict:
    """C1 ranking at each month-end cut-off (data from 1 January to the cut-off).  ``hh``: households x days (kWh,
    NaN where offline); ``consumer_dt``: household -> DT; ``exclude``: the same-source mask (twin rule)."""
    cutoffs = cutoffs if cutoffs is not None else month_cutoffs()
    ids = [str(x) for x in hh.index]
    dt_of = consumer_dt.reindex(hh.index).to_numpy()
    months = []
    for cut in cutoffs:
        h = hh.loc[:, :cut]
        c1 = S.c1_scores(h, consumer_dt, exclude)
        score = c1["scores"][("t", "whole")].to_numpy(float)
        tau = np.asarray(c1["scans"]["whole"]["t"]["tau"])
        days = pd.DatetimeIndex(h.columns)
        step_day = np.array([str(days[t].date()) if t >= 0 else None for t in tau], dtype=object)
        drop = S.drop_kwh(h, tau, None)
        month = hh.loc[:, (hh.columns.to_period("M") == cut.to_period("M"))]
        eligible = month.notna().any(axis=1).to_numpy()
        months.append({"month": str(cut.to_period("M")), "cutoff": str(cut.date()),
                       **_lists(ids, dt_of, score, eligible,
                                {"score_t": np.round(score, 4), "step_day": step_day,
                                 "drop_kwh_per_day": np.round(drop, 4)})})
    return {"method": C1_LABEL, "twin_rule": "same-source households excluded from every peer mean", "months": months}


def stage5_lists(npz_path: str | Path, consumer_dt: pd.Series, folds=STAGE5_FOLDS, months=None) -> dict:
    """Stage 5 detector ranking for the tariff-shift attacks: per month, the mean over ``folds`` of the share of
    the month's online days flagged (tie-break: the mean day score).  ``npz_path``: the detector's day scores."""
    z = np.load(npz_path, allow_pickle=False)
    ids = [str(x) for x in z["ids"]]
    days = pd.DatetimeIndex(pd.to_datetime([str(d) for d in z["days"]]))
    dt_of = consumer_dt.reindex(ids).to_numpy()
    out = []
    for cut in months if months is not None else month_cutoffs():
        in_m = np.asarray(days.to_period("M") == cut.to_period("M"))
        shares, means = [], []
        for k in folds:
            f = z[f"flag__update__{k}"][:, in_m]
            s = z[f"score__update__{k}"][:, in_m].astype(float)
            on = f >= 0
            n = on.sum(axis=1)
            with np.errstate(invalid="ignore", divide="ignore"):
                shares.append(np.where(n > 0, (f == 1).sum(axis=1) / np.where(n > 0, n, 1), np.nan))
                means.append(np.where(n > 0, np.where(on, s, 0.0).sum(axis=1) / np.where(n > 0, n, 1), np.nan))
        share, mean = np.mean(shares, axis=0), np.mean(means, axis=0)
        out.append({"month": str(cut.to_period("M")), "cutoff": str(cut.date()),
                    **_lists(ids, dt_of, share, ~np.isnan(share),
                             {"flag_share": np.round(share, 4), "mean_day_score": np.round(mean, 4)}, tie=mean)})
    return {"method": STAGE5_LABEL, "folds": list(folds), "months": out}


def balance_monthly(dt_ntl_path: str | Path, feeder_day_path: str | Path) -> dict:
    """Estimated non-technical loss per DT and month (kWh; the DT balance of the Stage 5 engine at lambda_true = 0)
    and the feeder's; negative months are estimation noise, not negative theft."""
    d = pd.read_parquet(dt_ntl_path)
    f = pd.read_parquet(feeder_day_path)
    per_dt = d.groupby(d.index.to_period("M")).sum()
    feeder = f["ntl_feeder_corrected"].groupby(f.index.to_period("M")).sum()
    return {"unit": "kWh", "assumed_lv_loss_pct": 0.0,
            "method": "DT balance: DT-meter energy minus the households' metered energy (offline days estimated), "
                      "LV technical loss swept, 0 % here (config/layer3_ntl_params_v2.yaml)",
            "months": [str(p) for p in per_dt.index],
            "per_dt": {c: [round(float(v), 2) for v in per_dt[c]] for c in per_dt.columns},
            "feeder_corrected": [round(float(v), 2) for v in feeder.reindex(per_dt.index)],
            "year_feeder_corrected_kwh": round(float(f["ntl_feeder_corrected"].sum()), 1)}


def thermal_days(dates: list[str], reference_path: str | Path, trajectories_path: str | Path,
                 names: list[str], variants=("lstm", "persistence")) -> dict:
    """The thermal engine's reference hot-spot (theta_h, 96 steps, 13 DTs) of each date and the day-ahead forecast
    issued for it, when one exists (test origins, May-December)."""
    ref = np.load(reference_path, allow_pickle=False)
    traj = np.load(trajectories_path, allow_pickle=False)
    days = [str(d)[:10] for d in ref["days"]]
    th = ref["theta_h_end"].reshape(len(days), 96, -1)
    out = {"dts": names, "unit": "degC", "step_min": 15, "params": "main (IS 2026-7 Table 5 ONAN; IS 1180 limits)",
           "variants": list(variants), "days": {}}
    origins = traj["origins"]
    for d in dates:
        i = days.index(d)
        e = {"reference_theta_h": np.round(th[i], 2).tolist()}
        o = np.flatnonzero(origins == i)
        for v in variants:
            e[f"forecast_{v}_theta_h"] = np.round(traj[f"{v}__theta_h_end"][o[0]], 2).tolist() if len(o) else None
        out["days"][d] = e
    return out


def write_json(path: str | Path, doc: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, separators=(",", ":"), allow_nan=False), encoding="utf-8")
