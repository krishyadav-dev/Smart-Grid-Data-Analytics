"""
Dataset v2 population (Stage 5 step C, run sheet 2.4) from the frozen data model
``config/dataset_v2.yaml``.

Same path as :func:`simulation.build_population` (v1), with:

- household loads from :mod:`generator_v2` (rule Z10, seasonal calibration); no SGCC energy;
- counts as frozen: diversity-aware (n x ADMD(n) = DT-phase design load, from the frozen ADMD curve;
  5,824) when counts.rule_id is diversity_aware, else V-a; the recomputation must equal the frozen per-bus counts;
- offline masks per V-b: the SGCC feeder-pool consumers' missing days, as in v1;
- the mostly-zero flag false for every household (section 8 item 8 applies to the sources);
- theft with streams ``theft.pick/v2`` and ``theft.attack/v2`` [our choice]; meters as v1.

The returned :class:`simulation.Population` runs through ``simulation.run_year`` unchanged.
"""

from __future__ import annotations

import logging
from typing import Optional

import numpy as np
import pandas as pd

from . import config
from . import generator_v2 as G
from . import metering as M
from . import sgcc
from . import simulation as S
from .feeder_model import build_network

logger = logging.getLogger(__name__)

YEAR_DIR = config.PROJECT_ROOT / "results" / "year_2024_v2"
FAULTS_DIR = config.PROJECT_ROOT / "results" / "faults_2024_v2"
SELECTION_FILE = "selection_v2.parquet"


def build_population_v2(start="2024-01-01", end="2024-12-31 23:45", net=None, matrix=None,
                        lib: Optional[G.SourceLibrary] = None, counts: Optional[dict] = None,
                        calibration: Optional[bool] = None) -> S.Population:
    """``counts`` / ``calibration``: overrides for predictions only (diversity-aware counts,
    calibration off); by default the frozen per-bus counts (recomputed and checked) and the
    frozen options."""
    frozen = G.load_frozen()
    opts = G.frozen_options()
    if calibration is not None:
        opts = G.GenOptions(opts.temperature_matching, bool(calibration), opts.k)
    given = counts
    net = build_network("B") if net is None else net
    days = S.simulated_days(start, end)
    year = S.calendar_days()
    if days[0] < year[0] or days[-1] > year[-1]:
        raise ValueError(f"window {days[0].date()}..{days[-1].date()} outside {config.SIMULATION_YEAR}")
    m = sgcc.load_matrix() if matrix is None else matrix
    el = sgcc.eligibility(m, year)
    lib = G.build_library() if lib is None else lib
    a = G.assign_sources(m, el)
    v2 = a["v2_source"]
    weights = pd.Series(v2[v2 != ""]).value_counts()
    cnt = G.counts_from_series(G.expected_series(lib, weights, opts))
    curve = G.frozen_admd_curve(frozen) if given is None and calibration is None else None
    div = None
    if curve is not None:          # diversity-aware counts (approved deviation 2026-11-20)
        if abs(curve.a_inf - cnt["pool_avg_peak_kw"]) > 1e-6:
            raise ValueError(f"frozen ADMD anchor {curve.a_inf} != expected-series peak {cnt['pool_avg_peak_kw']}")
        div = G.diversity_counts(curve, net["dts"])
    if given is None:
        counts = {str(b): int(n) for b, n in frozen["counts"]["per_bus"].items()}
        recomputed = cnt["counts"] if div is None else div["counts"]
        if recomputed != counts:
            raise ValueError(f"recomputed counts {recomputed} differ from the frozen {counts}")
    else:
        counts = {str(b): int(n) for b, n in given.items()}
    n = sum(counts.values())
    pools = sgcc.build_pools(m, el, n, config.rng("sgcc.feeder_pool"), config.rng("sgcc.detector_split"))
    src = np.asarray(v2[pools.feeder]).astype(str)
    sel = G.select_days(lib, src, opts)
    daily = sgcc.feeder_preprocess(m.kwh[pools.feeder])[:, el.window_cols]
    if daily.shape[1] != len(year):
        raise ValueError(f"{daily.shape[1]} SGCC day columns for {len(year)} days")
    i0 = (days[0] - year[0]).days
    offline = np.isnan(daily)[:, i0:i0 + len(days)]
    hh = G.build_households_v2(lib, sel, src, counts, net["dts"], offline, pools.feeder,
                               m.consumer_id[pools.feeder], config.rng("households.placement"),
                               days=days, mostly_zero=np.zeros(n, bool))
    theft = M.assign_theft(hh, m.theft_prevalence, config.rng("theft.pick/v2"), config.rng("theft.attack/v2"))
    g_hh = M.meter_gains(n, M.CLASS_HOUSEHOLD, config.rng("meters.household"))
    g_dt = M.meter_gains(len(net["dts"]), M.CLASS_DT, config.rng("meters.dt"))
    g_fh = float(M.meter_gains(1, M.CLASS_FEEDER_HEAD, config.rng("meters.feeder_head"))[0])
    dts = net["dts"]
    pool_days = lib.days
    info = {
        "dataset": "v2", "frozen_config": "config/dataset_v2.yaml", "rule": frozen["selection"]["rule"],
        "options": {"temperature_matching": opts.temperature_matching, "calibration": opts.calibration,
                    "k": opts.k},
        "eligibility": el.report, "h_bar_kw": cnt["h_bar_kw"],
        "design_peak": {"s_design": cnt["s_design"], "pool_avg_peak_kw": cnt["pool_avg_peak_kw"],
                        "timestamp": cnt["peak_at"], "source": "expected pool-average series (V-a, Z10, calibrated)"},
        "s_design": cnt["s_design"], "counts": counts, "households": n,
        "counts_source": ("given (prediction override, not frozen)" if given is not None else
                          "frozen, config/dataset_v2.yaml (V-a, Z10, calibrated)" if div is None else
                          "frozen, config/dataset_v2.yaml (diversity-aware: n x ADMD(n) = DT-phase design load)"),
        "counts_va_rule": cnt["counts"],
        "counts_per_dt_phase": (None if div is None else
                                div["per_phase"].round(4).to_dict("records")),
        "assignment": {"eligible": a["eligible"], "reassigned": a["reassigned_total"],
                       "reassigned_by_v1_region": a["reassigned_by_v1_region"]},
        "feeder_sources": {"sources": int(len(np.unique(src))),
                           "per_source": pd.Series(src).value_counts().describe().to_dict()},
        "feeder_mostly_zero": 0, "mostly_zero_per_dt": {str(x): 0 for x in dts.name},
        "theft_prevalence_p": m.theft_prevalence, "thieves": int(theft.thief.sum()),
        "thieves_per_attack": {k: int(v) for k, v in zip(*np.unique(theft.attack[theft.thief], return_counts=True))},
        "thieves_mostly_zero": 0,
        "pools": {"feeder": len(pools.feeder), "detector_train": len(pools.detector_train),
                  "detector_test": len(pools.detector_test),
                  "detector_train_flag1": int(m.flag[pools.detector_train].sum()),
                  "detector_test_flag1": int(m.flag[pools.detector_test].sum())},
        "emarc": {"source": "Prayas (Energy Group) eMARC, doi:10.7910/DVN/YJ5SP1, CC0 1.0; 56-source pool",
                  "median_daily_kwh_by_region": pool_days.groupby("region").kwh.median().round(4).to_dict(),
                  "median_daily_kwh_all": float(pool_days.kwh.median()), **lib.info},
        "emarc_households_used_by_feeder": int(len(np.unique(src))),
        "selection": sel.info,
        "households_info": hh.info,
        "thief_series_mb": round(theft.reported_kw.nbytes / 1e6, 1),
        "seed": config.MASTER_SEED,
        "streams": frozen["streams"],
    }
    logger.info("Population v2: N %s (total %d), continuation %.3f, thieves %d", counts, n,
                sel.info["continuation_share"], info["thieves"])
    pop = S.Population(net, days, m, el, cnt["h_bar_kw"], cnt["s_design"], counts, pools, hh, theft,
                       g_hh, g_dt, g_fh, info)
    pop.selection = sel            # full-year selection (for the cache and validation)
    pop.library = lib
    pop.sources = src
    return pop


FINGERPRINT_COLUMNS = ("household", "source", "dt", "lv_phase", "thief", "attack", "onset")


def _fingerprint(t: pd.DataFrame) -> str:
    import hashlib
    t = t[list(FINGERPRINT_COLUMNS)].astype(str).reset_index(drop=True)
    return hashlib.sha256(t.to_csv(index=False, lineterminator="\n").encode("utf-8")).hexdigest()


def population_fingerprint(pop: S.Population) -> dict:
    """Stage 5.2 reproduction check: sha256 over (household, source, DT, LV phase, thief,
    attack, onset) of a rebuilt v2 population."""
    hh, th = pop.hh, pop.theft
    onset = np.where(th.onset_day >= 0, hh.days[np.maximum(th.onset_day, 0)].strftime("%Y-%m-%d"), "")
    t = pd.DataFrame({"household": hh.hh_id, "source": pop.sources, "dt": hh.dt,
                      "lv_phase": np.array(list("abc"))[hh.phase], "thief": th.thief, "attack": th.attack,
                      "onset": onset})
    return {"sha256": _fingerprint(t), "households": int(len(t)), "thieves": int(th.thief.sum())}


def cached_fingerprint(cache=YEAR_DIR) -> dict:
    """The same fingerprint from the generated year's files (households.parquet and the
    source of each household in selection_v2.parquet)."""
    from pathlib import Path
    cache = Path(cache)
    h = pd.read_parquet(cache / "households.parquet", columns=["household", "dt", "lv_phase", "thief", "attack",
                                                              "onset"])
    sel = pd.read_parquet(cache / SELECTION_FILE, columns=["household", "source"]).drop_duplicates("household")
    t = h.merge(sel, on="household", how="left", validate="one_to_one", sort=False)
    if t.source.isna().any():
        raise ValueError("a household has no source in selection_v2.parquet")
    return {"sha256": _fingerprint(t), "households": int(len(t)), "thieves": int(t.thief.sum())}


def check_reproduction(pop: S.Population, cache=YEAR_DIR) -> dict:
    """Rebuilt population vs the generated year (hash); raises on a mismatch (a stop)."""
    a, b = population_fingerprint(pop), cached_fingerprint(cache)
    rec = {"columns": list(FINGERPRINT_COLUMNS), "rebuilt": a, "generated_year": b, "equal": a == b}
    if not rec["equal"]:
        raise ValueError(f"STOP: rebuilt v2 population differs from the generated year: {rec}")
    return rec


def selection_table(pop: S.Population) -> pd.DataFrame:
    """One row per household and 2024 day: household, source, date, selected source date,
    by_continuation, calibration factor (the load's provenance; evaluation and validation)."""
    sel, lib = pop.selection, pop.library
    n, T = sel.rows.shape
    d = lib.days
    return pd.DataFrame({
        "household": np.repeat(pop.hh.hh_id, T),
        "source": np.repeat(pop.sources, T),
        "date": np.tile(np.asarray(G.V.YEAR_2024), n),
        "source_date": d.date.to_numpy()[sel.rows.ravel()],
        "source_row": sel.rows.ravel().astype(np.int32),
        "by_continuation": sel.by_continuation.ravel(),
        "factor": np.tile(lib.factor, n).astype(np.float32),
    })
