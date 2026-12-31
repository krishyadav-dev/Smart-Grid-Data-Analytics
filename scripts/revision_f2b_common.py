"""F2b (paper revision, round 2 of F2): bases, named streams, scenario draws and one run of every variant.

Round 1 (``scripts/revision_f2_common.py``, ``revision_f2_runner.py``, ``src/revision/balance_gaps.py``) is imported and
never edited.  The new layer is ``src/revision/f2b_shrink.py``.

Bases
-----
* ``v2`` (development): the simulated 2024 year of dataset v2 (``results/year_2024_v2``) with its theft draw; truth
  from the frozen ``evaluate.theft_truth`` (h1-h4).
* ``inj5`` (sealed test base): injection 5 (``results/year_2024_v2_inj5``), the F3 theft draw on the v2 year (streams
  ``theft.pick/v2_inj5``, ``theft.attack/v2_inj5``).  Theft does not change the network
  (``theft_reinjection`` docstring), so the DT and head meters, L^_tech, the consumer index and the household offline
  mask are those of v2; the thieves, their attacks and their metered readings are new, and F2 never used them.  The
  engine reads only ``household_daily.parquet`` (household, date, metered_kwh).  Truth: :func:`theft_truth`, the frozen
  ``evaluate.theft_truth`` definition (energy theft = true - would-have-reported on attack-active days, offline days
  included) with the energy-reducing families of injection 5 (N1-N5; N6 is load shifting, like h5 / h6), read from
  ``sealed/`` only by the sealed scoring.

Streams: ``src.data_source.config.rng("revision.f2b.<phase>/<scenario>/L<level index>/s<seed index>")``, phase
``dev`` (design, base v2) or ``sealed`` (drawn only after the F2b pre-registration commit, base inj5).  No
``revision.f2b.*`` name was used by any committed run before this package.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import revision_f2_common as C1  # noqa: E402  (round 1, read only)
import revision_f2_runner as R1  # noqa: E402  (round 1, read only)
from src.revision import balance_gaps as G  # noqa: E402
from src.revision import f2b_shrink as B  # noqa: E402

PHASES = ("dev", "sealed")
N_SEEDS = {"dev": 3, "sealed": 10}
BASES = {
    "v2": {"year": ROOT / "results" / "year_2024_v2", "hh": ROOT / "results" / "year_2024_v2" / "household_daily.parquet",
           "labels": ROOT / "results" / "year_2024_v2"},
    "inj5": {"year": ROOT / "results" / "year_2024_v2_inj5",
             "hh": ROOT / "results" / "year_2024_v2_inj5" / "household_daily.parquet",
             "labels": ROOT / "results" / "year_2024_v2_inj5" / "sealed"},
}
OUT = ROOT / "results" / "revision" / "f2b"
VARIANTS = ("frozen", "sas", "lf", "gaps", "f2", "f2_sas", "f2b")
VARIANT_DOC = {**G.VARIANT_DOC,
               "f2b": "f2 (round 1, unchanged) + noise-weighted shrinkage of the DT-day estimates toward their local "
                      "trend (src/revision/f2b_shrink.py); annual = sum of the shrunk DT-day estimates"}

# Round-1 frozen rules (results/revision/f2/preregistration.json "rules"); imported, not re-chosen
import revision_f2_score as S1  # noqa: E402

RULES_F2 = S1.RULES

for _b in BASES.values():
    assert "_v2" in _b["hh"].as_posix(), "not a v2 input"


def stream(phase: str, scenario: str, level_index: int, seed_index: int) -> np.random.Generator:
    from src.data_source import config
    if phase not in PHASES:
        raise ValueError(phase)
    return config.rng(f"revision.f2b.{phase}/{scenario}/L{int(level_index)}/s{int(seed_index)}")


# --------------------------------------------------------------------------------------------------------- truth

def energy_families() -> tuple[str, ...]:
    """Energy-reducing attack names of every injection: h1-h4 (``evaluate.ENERGY_THEFT``) and the
    energy-reducing families of injection 5 (``theft_families_f3.family_class``)."""
    from src.analytics import evaluate as V
    from src.data_source import theft_families_f3 as F3
    return tuple(V.ENERGY_THEFT) + tuple(k for k in F3.FAMILIES if F3.family_class(k) == "energy-reducing")


def theft_truth(labels_dir: Path) -> dict:
    """``evaluate.theft_truth`` with :func:`energy_families` (identical on v2, where only h1-h6 occur; tested)."""
    from src.analytics import evaluate as V
    hh = V.load_household_labels(labels_dir)
    lab = pd.read_parquet(Path(labels_dir) / "household_daily_labels.parquet",
                          columns=["household", "date", "offline", "theft_kwh", "offline_kwh"])
    lab["dt"] = lab.household.map(hh.dt)
    lab["energy_theft_kwh"] = np.where(lab.household.map(hh.attack).isin(energy_families()), lab.theft_kwh, 0.0)
    lab["date"] = pd.to_datetime(lab.date)
    g = lab.groupby("date")
    gd = lab.groupby(["date", "dt"])
    return {"feeder_theft": g.energy_theft_kwh.sum(), "feeder_theft_all_attacks": g.theft_kwh.sum(),
            "feeder_offline": g.offline_kwh.sum(), "dt_theft": gd.energy_theft_kwh.sum().unstack(),
            "dt_offline_meters": gd.offline.sum().unstack()}


def load_inputs(base: str, with_truth: bool = True) -> dict:
    """Engine inputs of a base (v2 meter frame, consumer index, L^_tech; the base's household table) and, with
    ``with_truth``, its truth.  ``with_truth=False`` reads no label file."""
    from src.analytics import ntl_engine as N
    b = BASES[base]
    frame = N.read_meter_frame(R1.FRAME)
    head15, dt15 = N.meter_energy_15min(frame)
    inp = {"base": base, "frame": frame, "head15": head15, "dt15": dt15, "dts": list(dt15.columns),
           "hh": N.read_household_daily(b["hh"]), "idx": N.read_consumer_index(R1.IDX),
           "ltech_day": N.ltech_daily(pd.read_parquet(R1.LTECH)).ltech_kw, "peak_months": R1.peak_months(dt15)}
    if with_truth:
        inp["truth"] = theft_truth(b["labels"])
    return inp


# --------------------------------------------------------------------------------------------------------- draws

SCENARIOS = C1.SCENARIOS                 # round-1 scenario table, unchanged (same runs)
G11_SWEEPS = C1.G11_SWEEPS               # round-1 G11 sweeps, unchanged
DRIFT_SCENARIOS = C1.DRIFT_SCENARIOS
DT_GAP_SHARE_PCT = C1.DT_GAP_SHARE_PCT

# F2b's own G11 sweeps (the shrinkage's assumptions); see design() in revision_f2b_score.py
G11B_GAP_LEVELS = [30.0, 40.0, 60.0]        # % extra household-days offline (+ 5 % DT-days), 3 seeds
G11B_SPIKES = [10.0, 20.0, 40.0, 80.0, 160.0]   # kWh one-day theft bursts on 2 % of DT-days, with 10 % gaps, 3 seeds
G11B_SPIKE_SHARE_PCT = 2.0
G11B_SPIKE_GAP_PCT = 10.0
G11B_SEEDS = 3
# parameter sweeps re-use the hh_episodes 10 % draws (seeds 0-2): only the shrink step changes
G11B_PARAM = {"tau2": [1.0, 4.0, 9.0, 100.0, 400.0, 1600.0],
              "half_window": [3, 7, 21, 30],
              "v_scale": [0.25, 0.5, 2.0, 4.0]}


def spikes(hh: pd.DataFrame, consumer_dt: pd.Series, dts, size_kwh: float, share_pct: float, rng
           ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One-day theft bursts (G11 of the smoothness assumption): on round(share x DT-days) DT-days drawn uniformly,
    the online households of the DT under-report together ``size_kwh`` that day (each in proportion to its reading;
    a DT-day with no online household reading at least ``size_kwh`` in total is skipped).  Returns (perturbed hh,
    days x DT added theft in kWh, to be added to the truth)."""
    days = pd.DatetimeIndex(hh.columns)
    n = len(days) * len(dts)
    k = int(round(share_pct / 100.0 * n))
    flat = np.zeros(n, bool)
    flat[rng.choice(n, size=k, replace=False)] = True
    pick = flat.reshape(len(days), len(dts))
    x = hh.to_numpy(float).copy()
    dt_of = consumer_dt.reindex(hh.index).to_numpy()
    add = np.zeros((len(days), len(dts)))
    for j, dt in enumerate(dts):
        rows = np.flatnonzero(dt_of == dt)
        for d in np.flatnonzero(pick[:, j]):
            col = x[rows, d]
            tot = np.nansum(col)
            if not np.isfinite(tot) or tot <= size_kwh:
                continue
            x[rows, d] = col * (1.0 - size_kwh / tot)
            add[d, j] = size_kwh
    return (pd.DataFrame(x, index=hh.index, columns=hh.columns),
            pd.DataFrame(add, index=days, columns=list(dts)))


def build_case(phase: str, scenario: str, li: int, level, si: int, inp: dict) -> dict:
    """Perturbed inputs of one run (round-1 generators, F2b streams).  Same dispatch as
    ``revision_f2_common.build_case``, plus the F2b G11 scenarios ``g11b_hh_episodes`` and ``g11b_spikes``."""
    days = pd.DatetimeIndex(inp["dt15"].index).normalize().unique()
    dts = inp["dts"]
    dt15, hh = inp["dt15"], inp["hh"]
    meta: dict = {}
    mask = None
    extra_truth = None
    noise = None
    rng = stream(phase, scenario, li, si)
    if scenario == "common_days":
        mask = C1.common_days(days, dts, level, rng)
    elif scenario == "group_days":
        mask = C1.group_days(days, dts, level, DT_GAP_SHARE_PCT, rng)
        meta["group"] = [c for c in mask.columns if mask[c].any()]
    elif scenario == "blocks_independent":
        mask = C1.blocks(days, dts, level, DT_GAP_SHARE_PCT, rng, common=False)
    elif scenario == "blocks_common":
        mask = C1.blocks(days, dts, level, DT_GAP_SHARE_PCT, rng, common=True)
    elif scenario == "peak_months":
        mask = C1.peak_month_blocks(days, dts, inp["peak_months"], level, rng)
    elif scenario == "long_blocks":
        mask = C1.blocks(days, dts, level, 100.0 * level / len(days), rng, common=True)
    elif scenario == "intraday":
        dt15 = C1.intraday(dt15, DT_GAP_SHARE_PCT, int(level), rng)
    elif scenario in ("ct_batch", "ct_step"):
        k, D = level
        fn = C1.ct_batch_linear if scenario == "ct_batch" else C1.ct_step
        fac, info = fn(dt15.index, dts, k, D, rng)
        dt15 = dt15 * fac[dts]
        meta.update(info)
        meta["energy_weighted_drift"] = C1.energy_weighted_drift(fac, inp["dt15"])
    elif scenario in ("hh_episodes", "g11b_hh_episodes"):
        hh = C1.household_episodes(hh, level, rng)
        mask = C1.uniform_dt_days(days, dts, DT_GAP_SHARE_PCT, rng)
    elif scenario == "g11b_spikes":
        hh = C1.household_episodes(hh, G11B_SPIKE_GAP_PCT, rng)
        mask = C1.uniform_dt_days(days, dts, DT_GAP_SHARE_PCT, rng)
        hh, extra_truth = spikes(hh, inp["idx"], dts, float(level), G11B_SPIKE_SHARE_PCT, rng)
        meta["spike_dt_days"] = int((extra_truth.to_numpy() > 0).sum())
    elif scenario == "hh_dcu":
        hh, dcu = C1.dcu_days(hh, inp["idx"], dts, level, rng)
        mask = C1.uniform_dt_days(days, dts, DT_GAP_SHARE_PCT, rng)
        meta["dcu_dt_days"] = int(dcu.to_numpy().sum())
    elif scenario == "hh_dcu_with_dt":
        hh, dcu = C1.dcu_days(hh, inp["idx"], dts, level, rng)
        mask = dcu
        meta["dcu_dt_days"] = int(dcu.to_numpy().sum())
    elif scenario == "g11_common_drift":
        fac = C1.common_linear(dt15.index, dts, level)
        dt15 = dt15 * fac[dts]
        meta["energy_weighted_drift"] = C1.energy_weighted_drift(fac, inp["dt15"])
    elif scenario in ("g11_head_drift", "g11_ltech_scale"):
        pass
    elif scenario in ("g11_ratio_noise", "g11_ratio_noise_drift"):
        noise = rng.standard_normal(len(days))
        if scenario == "g11_ratio_noise_drift":
            fac = C1.common_linear(dt15.index, dts, C1.G11_NOISE_DRIFT_PCT)
            dt15 = dt15 * fac[dts]
            meta["energy_weighted_drift"] = C1.energy_weighted_drift(fac, inp["dt15"])
    else:
        raise ValueError(scenario)
    if mask is not None:
        day_of = pd.DatetimeIndex(dt15.index).normalize()
        dt15 = dt15.mask(mask.reindex(day_of).to_numpy(bool))
    if hh is not inp["hh"]:
        meta["household_days_offline"] = int(hh.isna().to_numpy().sum())
    out = {"dt15": dt15, "hh": hh, "meta": meta, "scenario": scenario, "level": level}
    if noise is not None:
        out["noise"] = noise
    if extra_truth is not None:
        out["extra_truth"] = extra_truth
    return out


def case_truth(inp: dict, case: dict) -> dict:
    """The truth of a run: the base truth, plus the G11 spikes where present."""
    t = inp["truth"]
    if "extra_truth" not in case:
        return t
    add = case["extra_truth"]
    dt = t["dt_theft"].reindex(index=add.index, columns=add.columns).fillna(0.0) + add
    return {**t, "dt_theft": dt, "feeder_theft": t["feeder_theft"].reindex(add.index).fillna(0.0) + add.sum(axis=1)}


# --------------------------------------------------------------------------------------------------------- one run

def drift_factors(est: dict, dt_missing: pd.DataFrame, ltech_day: pd.Series, head_day: pd.Series) -> pd.Series:
    """The round-1 drift-track factors c_d exactly as ``balance_gaps.apply_layer`` computes them for f2."""
    ntl = est["ntl_dt"][0.0]
    m_dt = dt_missing.reindex(index=ntl.index, columns=ntl.columns).fillna(False).astype(bool)
    tr = G.drift_track(head_day, est["dt_day"], ltech_day, m_dt, RULES_F2.drift_half_window,
                       RULES_F2.drift_threshold, anchor_days=RULES_F2.drift_anchor_days)
    return tr["factors"]


def run_case(inp: dict, case: dict, shrink_rules: B.ShrinkRules, est0: dict | None = None, real_engine: bool = True,
             param_sweep: dict | None = None) -> dict:
    """One run: frozen engine on the perturbed inputs, the round-1 layer (every round-1 variant), then F2b.
    ``param_sweep`` ({name: [values]}): extra F2b outputs with one ShrinkRules field changed (G11 parameter sweeps)."""
    dt15, hh = case["dt15"], case["hh"]
    if real_engine or hh is not inp["hh"]:
        est = R1.engine(inp, dt15, hh)
    else:
        est = R1.fast_engine(est0, dt15)
    missing = G.dt_day_missing(dt15)
    present = G.dt_day_present_intervals(dt15)
    partial = missing & (present > 0)
    ltech_day = C1.ltech_day_for(case, inp["ltech_day"])
    head_day = C1.head_day_for(case, est["head_day"])
    lay = G.apply_layer(est, missing, RULES_F2, hh, inp["idx"], ltech_day, head_day=head_day, partial=partial)
    fac = drift_factors(est, missing, ltech_day, head_day)
    fb = B.apply_f2b(lay, est, hh, inp["idx"], shrink_rules, fac)
    truth = case_truth(inp, case)
    t = R1.truth_mwh(truth)
    out = {"scenario": case["scenario"], "level": case["level"], "meta": case["meta"], "truth_mwh": t,
           "variants": {}}
    frames = dict(lay.dt_day)
    frames["f2b"] = fb["frame"]
    kwh = dict(lay.estimates_kwh)
    kwh["f2b"] = fb["kwh"]
    for v in VARIANTS:
        mwh = kwh[v] / 1e3
        row = {"mwh": mwh, "error_mwh": mwh - t, "error_pct": 100.0 * (mwh - t) / t,
               "dt_day_jul_dec": R1.dt_day_mae(frames[v], truth)}
        if v in ("lf", "gaps", "f2", "f2b"):
            mk = lay.missing["dt" if v == "lf" else "f2"]
            row["dt_day_jul_dec_filled_only"] = R1.dt_day_mae(frames[v], truth, only=mk)
        out["variants"][v] = row
    sel = np.asarray(fb["V"].index >= R1.JUL_DEC[0])
    v_j = fb["V"].to_numpy(float)[sel]
    w_j = fb["weights"].to_numpy(float)[sel]
    out["f2b_info"] = {"V_mean_jul_dec": float(np.nanmean(v_j)), "w_mean_jul_dec": float(np.nanmean(w_j)),
                       "w_median_jul_dec": float(np.nanmedian(w_j))}
    if "extra_truth" in case:
        spike = case["extra_truth"] > 0
        out["spike_days"] = {v: R1.dt_day_mae(frames[v], truth, only=spike) for v in ("f2", "f2b")}
    if param_sweep:
        out["param_sweep"] = {}
        for name, values in param_sweep.items():
            rows = []
            for val in values:
                r2 = B.ShrinkRules(**{**shrink_rules.__dict__, name: val})
                f2 = B.apply_f2b(lay, est, hh, inp["idx"], r2, fac)
                mwh = f2["kwh"] / 1e3
                rows.append({"value": val, "error_pct": 100.0 * (mwh - t) / t,
                             "mae_kwh": R1.dt_day_mae(f2["frame"], truth)["mae_kwh"]})
            out["param_sweep"][name] = rows
    out["completeness"] = lay.completeness
    out["drift"] = lay.drift
    out["_frames"] = frames                      # removed before writing
    out["_lay"] = lay
    out["_est"] = est
    out["_f2b"] = fb
    return out
