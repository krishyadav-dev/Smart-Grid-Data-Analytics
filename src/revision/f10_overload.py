"""Paper revision F10: rated-load (overload) alerting pooled over four simulated years of the v2 feeder.

Event and alert definitions are those of E2 part 4 (decision D3, ``results/revision/e2/part4_rated_load.json``
``definition``; code ``scripts/revision_e2_thermal.py`` ``rated_first_cross_min`` / ``cmd_d3``):

- event: a test-origin DT-day of the UNSCALED data with K_hs = max over phases of K_p > 1.0 pu at any 15-min step
  (K_p = metered DT current / rated current, ``thermal.load_factor``); first crossing = start of the first such step;
- alert: the day-ahead K_p forecast (issued 00:00 from data up to D - 1 23:45) has K_hs > 1.0 pu at any step of
  the day; detected = event and alert on the same DT-day; lead time = issue (00:00) to the reference first crossing;
- gate: precision / recall only with >= 20 event DT-days (E2).

Years and inputs: 2024 = dataset v2 (``results/year_2024_v2``); 2023, 2022, 2019 = the F9 years
(``results/year_<Y>_f9``), each with its own metered DT currents and ERA5 ambient (``f9_thermal.load_inputs_y``).
Test origins = 1 May - 30 Dec of the year (the frozen 244-day window's month-days, ``f9_thermal.origins_y``).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from src.analytics import evaluate as V
from src.analytics import forecast as F
from src.analytics import thermal as T
from src.revision import f9_thermal as FT
from src.revision import f9_years as Y

ROOT = Y.ROOT
YEARS = (2024, 2023, 2022, 2019)          # 2024 (v2 result of record) and the three F9 years, F9's order
RATED_PU = 1.0                            # nameplate rating (decision D3)
EVENT_GATE = 20                           # E2 gate
CARRYOVER_CUT_MIN = 15.0                  # first 15-min step of the day (F5b / F9)
N_ORIGINS = 244
BOOT_N = 2000
BOOT_SEED = 20261231
FORECASTERS = ("persistence", "seasonal_naive", "lstm")


def year_dir(year: int) -> Path:
    """The year folder, passed explicitly (never the v1 cache)."""
    p = ROOT / "results" / ("year_2024_v2" if year == 2024 else f"year_{year}_f9")
    check_not_v1(p)
    return p


def check_not_v1(p: Path) -> None:
    """Dataset v1 is never read: every year folder is year_2024_v2 or year_<Y>_f9."""
    s = Path(p).as_posix()
    ok = "/results/year_2024_v2" in s or any(f"/results/year_{y}_f9" in s for y in Y.YEARS)
    if not ok:
        raise SystemExit(f"STOP: {p} is not a v2 / F9 year folder")


def load_year(year: int) -> dict:
    """Unscaled K_p, ambient, days, DT table of year Y (f9_thermal.load_inputs_y on the explicit folder)."""
    root = year_dir(year)
    inp = FT.load_inputs_y(year, root)
    if inp["days"][0].year != year or inp["days"][-1].year != year:
        raise SystemExit(f"STOP: days of {root} are not calendar year {year}")
    inp["root"] = str(root)
    return inp


def origins(inp: dict, year: int) -> np.ndarray:
    o = FT.origins_y(inp, year)
    if len(o) != N_ORIGINS:
        raise SystemExit(f"STOP: {len(o)} test origins in {year}")
    return o


def rated_first_cross_min(k_day: np.ndarray, thr: float = RATED_PU, n_dt: int = 13) -> np.ndarray:
    """[day, 96, series] K_p -> [day, DT] minutes after 00:00 of the first step with K_hs > thr (NaN = none).
    Same body as revision_e2_thermal.rated_first_cross_min (tested equal on 2024)."""
    kh = T.k_hs(F.to_dt_phase(k_day, n_dt))
    above = kh > thr
    first = np.argmax(above, axis=1).astype(float) * T.STEP_MIN
    return np.where(above.any(axis=1), first, np.nan)


def carryover_mask(ref_first: np.ndarray, cut: float = CARRYOVER_CUT_MIN) -> np.ndarray:
    """Event DT-days whose reference K_hs is above 1.0 pu already in the first 15-min step (00:00-00:15)."""
    return ~np.isnan(ref_first) & (ref_first < cut)


def confusion(fc_first: np.ndarray, ref_first: np.ndarray, drop: np.ndarray | None = None) -> dict:
    """TP / FP / FN DT-days; ``drop`` = DT-days removed from scoring (carry-over-free version)."""
    ev, al = ~np.isnan(ref_first), ~np.isnan(fc_first)
    use = np.ones_like(ev) if drop is None else ~drop
    return {"tp": int((ev & al & use).sum()), "fp": int((al & ~ev & use).sum()), "fn": int((ev & ~al & use).sum())}


def f1(tp: int, fp: int, fn: int) -> float | None:
    d = 2 * tp + fp + fn
    return None if d == 0 else 2 * tp / d


def metrics(fc_first: np.ndarray, ref_first: np.ndarray, drop: np.ndarray | None = None,
            gate: int = EVENT_GATE) -> dict:
    """Counts always; precision / recall (Wilson 95 %) and F1 only if the scored events reach the gate."""
    c = confusion(fc_first, ref_first, drop)
    ev = ~np.isnan(ref_first)
    use = np.ones_like(ev) if drop is None else ~drop
    det = ev & ~np.isnan(fc_first) & use
    lead = ref_first[det] / 60.0
    n_ev = c["tp"] + c["fn"]
    out = {"event_dt_days": n_ev, "detected": c["tp"], "forecast_only_dt_days": c["fp"], "missed": c["fn"],
           "alert_dt_days": c["tp"] + c["fp"],
           "lead_time_h": ({"mean": float(lead.mean()), "median": float(np.median(lead)), "min": float(lead.min()),
                            "max": float(lead.max())} if det.any() else None)}
    if n_ev >= gate:
        out["precision"] = V.wilson(c["tp"], c["tp"] + c["fp"])
        out["recall"] = V.wilson(c["tp"], n_ev)
        out["f1"] = f1(c["tp"], c["fp"], c["fn"])
    else:
        out["precision_recall"] = f"not reported: {n_ev} < {gate} event DT-days (E2 gate)"
    return out


def per_dt_counts(first: np.ndarray, names: list[str]) -> dict:
    return {n: int((~np.isnan(first[:, i])).sum()) for i, n in enumerate(names)}


def day_confusion(fc_first: np.ndarray, ref_first: np.ndarray, drop: np.ndarray | None = None) -> np.ndarray:
    """[origin day, 3] TP / FP / FN per origin day (a day carries all 13 DTs: the bootstrap cluster)."""
    ev, al = ~np.isnan(ref_first), ~np.isnan(fc_first)
    use = np.ones_like(ev) if drop is None else ~drop
    return np.stack([(ev & al & use).sum(1), (al & ~ev & use).sum(1), (ev & ~al & use).sum(1)], axis=1)


def _f1_rec(c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    tp, fp, fn = c[..., 0], c[..., 1], c[..., 2]
    with np.errstate(invalid="ignore", divide="ignore"):
        f = np.where(2 * tp + fp + fn > 0, 2 * tp / (2 * tp + fp + fn), np.nan)
        r = np.where(tp + fn > 0, tp / (tp + fn), np.nan)
    return f, r


def paired_cluster_bootstrap(day_conf: dict, a: str, b: str, strata: np.ndarray, n: int = BOOT_N,
                             seed: int = BOOT_SEED) -> dict:
    """F1(a) - F1(b) and recall(a) - recall(b): origin days resampled with replacement within each year
    (stratum), the same resamples for both models; 2.5-97.5 percentiles; a is shown better than b only if
    the lower bound is > 0, worse only if the upper bound is < 0."""
    rng = np.random.default_rng(seed)
    idx = []
    for s in np.unique(strata):
        pos = np.flatnonzero(strata == s)
        idx.append(pos[rng.integers(0, len(pos), (n, len(pos)))])
    idx = np.concatenate(idx, axis=1)                                     # [n, days]
    out = {"resamples": n, "seed": seed, "clusters": int(len(strata)), "strata": [int(x) for x in np.unique(strata)]}
    for name, k in (("f1", 0), ("recall", 1)):
        pa = _f1_rec(day_conf[a].sum(0))[k]
        pb = _f1_rec(day_conf[b].sum(0))[k]
        ba = _f1_rec(day_conf[a][idx].sum(1))[k]
        bb = _f1_rec(day_conf[b][idx].sum(1))[k]
        d = ba - bb
        ok = np.isfinite(d)
        lo, hi = (np.percentile(d[ok], [2.5, 97.5]) if ok.any() else (math.nan, math.nan))
        out[f"{name}_{a}_minus_{b}"] = {"point": float(pa - pb), "ci95": [float(lo), float(hi)],
                                         "finite_resamples": int(ok.sum()),
                                         "reading": ("better" if lo > 0 else "worse" if hi < 0 else "not shown different")}
    return out
