"""Dataset v2 dry run (user specification 2026-11-20): selection only over all 2024 days,
no Layer 1, no power flow, no V1-V6, no SLDC 2024-25 comparison.

Variants (calibration ON for all; each with its own calibrated provisional household
count from the expected series and the normal placement) [user's choice of k values]:
    Z5  anomaly matching, k = 5      Z10 anomaly matching, k = 10
    Z20 anomaly matching, k = 20     BL  temperature-blind (every same-type candidate in +/-30 days)

Per variant, items a-g of the specification.  "Twins" = households with an identical
96-block curve on the same day (identity of the kW rows, so zero-energy days of
different sources are identical too; shares without them are reported alongside).

    python scripts/dataset_v2_dry_run.py [Z5 Z10 Z20 BL]

Writes results/layer3_v2/dry_run/<variant>.json and summary.json only.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.data_source import config  # noqa: E402
from src.data_source import dataset_v2 as V  # noqa: E402
from src.data_source import generator_v2 as G  # noqa: E402
from src.data_source import households as H  # noqa: E402
from src.data_source import sgcc  # noqa: E402

OUT = ROOT / "results" / "layer3_v2" / "dry_run"
VARIANTS = {"Z5": G.GenOptions(True, True, 5), "Z10": G.GenOptions(True, True, 10),
            "Z20": G.GenOptions(True, True, 20), "BL": G.GenOptions(False, True, V.K)}
RUN_LONG = 7


def _q(x, qs=(10, 50, 90)) -> dict:
    x = np.asarray(x, float)
    p = np.percentile(x, qs)
    return {"n": int(x.size), "min": float(x.min()), **{f"p{q}": float(v) for q, v in zip(qs, p)},
            "max": float(x.max()), "mean": float(x.mean())}


def group_sizes(code: np.ndarray) -> np.ndarray:
    """Size of each element's group (same code)."""
    inv, _ = pd.factorize(code.ravel())
    return np.bincount(inv)[inv].reshape(code.shape)


def lockstep(curve: np.ndarray) -> dict:
    """Pair runs of consecutive identical days.  key_L(i, d) identifies household i's
    curves on days d-L+1..d; N_L = number of (pair, d) with equal key_L = sum over maximal
    pair runs R >= L of (R - L + 1), so runs of length >= L = N_L - N_{L+1}."""
    n, T = curve.shape
    nc = int(curve.max()) + 1
    key = (np.arange(T, dtype=np.int64)[None, :] * nc + curve).astype(np.int64)
    key = pd.factorize(key.ravel())[0].reshape(n, T)
    N = []
    flag = np.zeros((n, T), bool)
    L = 1
    while True:
        inv = pd.factorize(key.ravel())[0]
        cnt = np.bincount(inv).astype(np.int64)
        g = cnt[inv].reshape(key.shape)
        pairs = int((cnt * (cnt - 1) // 2).sum())
        N.append(pairs)
        if L == RUN_LONG:
            end = g >= 2                                          # run >= 7 ending at column c (day c + 6)
            for s in range(RUN_LONG):
                flag[:, s:s + end.shape[1]] |= end
        if pairs == 0 or key.shape[1] == 1:
            break
        nxt = key[:, :-1].astype(np.int64) * nc + curve[:, L:]
        key = pd.factorize(nxt.ravel())[0].reshape(n, -1)
        L += 1
    N = np.array(N + [0, 0], dtype=np.int64)
    ge = N[:-1] - N[1:]                                           # runs of length >= L (L = 1..)
    exact = ge[:-1] - ge[1:]                                      # runs of length exactly L
    lengths = np.arange(1, len(exact) + 1)
    runs = int(exact.sum())
    if runs == 0:
        return {"pair_runs": 0}
    c = np.cumsum(exact) / runs
    pct = lambda q: int(lengths[np.searchsorted(c, q)])          # noqa: E731
    return {"pair_runs": runs, "run_length_median": pct(0.5), "run_length_p90": pct(0.9),
            "run_length_max": int(lengths[exact > 0].max()),
            "pair_runs_ge_7": int(ge[RUN_LONG - 1]) if len(ge) >= RUN_LONG else 0,
            "share_household_days_in_runs_ge_7": float(flag.mean()),
            "twin_pair_days": int(N[0])}


def run_variant(name: str, opts: G.GenOptions, lib: G.SourceLibrary, a: dict, dts: pd.DataFrame,
                curve_id: np.ndarray, zero_curve: int) -> dict:
    t0 = time.perf_counter()
    m, el = a["matrix"], a["eligibility"]
    v2 = a["v2_source"]
    w = pd.Series(v2[v2 != ""]).value_counts()
    cnt = G.counts_from_series(G.expected_series(lib, w, opts))
    counts = cnt["counts"]
    n = cnt["total"]
    pools = sgcc.build_pools(m, el, n, config.rng("sgcc.feeder_pool"), config.rng("sgcc.detector_split"))
    src = np.asarray(v2[pools.feeder]).astype(str)
    place = H.place_households(counts, dts, config.rng("households.placement"))
    sel = G.select_days(lib, src, opts)
    rows = sel.rows
    T = rows.shape[1]
    dt = place["dt_index"]
    n_dt = len(dts)

    # k actually kept per source-day (k > candidates keeps every candidate)
    kept = np.concatenate([(G.candidate_options(lib, s, opts) >= 0).sum(axis=1) for s in lib.households])

    # a. households per source, per source per DT
    per_src = pd.Series(src).value_counts().reindex(lib.households, fill_value=0)
    ct = pd.crosstab(pd.Series(src, name="src"), pd.Series(dt, name="dt")).reindex(
        index=lib.households, columns=range(n_dt), fill_value=0)
    a_res = {"households": n, "sources_on_feeder": int((per_src > 0).sum()),
             "per_source": _q(per_src.to_numpy()),
             "per_source_per_dt_present": _q(ct.to_numpy()[ct.to_numpy() > 0]),
             "per_source_per_dt_all_pairs": _q(ct.to_numpy().ravel()),
             "dts": n_dt}

    # b. distinct source days per source per 2024 day
    distinct = []
    for s in lib.households:
        r = np.sort(rows[src == s], axis=0)
        if len(r):
            distinct.append(1 + (np.diff(r, axis=0) != 0).sum(axis=0))
    distinct = np.concatenate(distinct)
    b_res = _q(distinct)

    # c. twins
    curve = curve_id[rows]
    day = np.arange(T)[None, :]
    nc = int(curve_id.max()) + 1
    g_feed = group_sizes(day * nc + curve)
    g_dt = group_sizes((day * n_dt + dt[:, None]) * nc + curve)
    nz = curve != zero_curve
    per_dt_max = {str(dts.name.iloc[k]): int(g_dt[dt == k].max()) for k in range(n_dt)}
    c_res = {"share_household_days_with_twin_feeder": float((g_feed >= 2).mean()),
             "share_household_days_with_twin_same_dt": float((g_dt >= 2).mean()),
             "share_nonzero_household_days_with_twin_feeder": float((g_feed[nz] >= 2).mean()),
             "share_nonzero_household_days_with_twin_same_dt": float((g_dt[nz] >= 2).mean()),
             "zero_energy_household_days": float((~nz).mean()),
             "largest_group_feeder": int(g_feed.max()),
             "largest_group_feeder_nonzero": int(g_feed[nz].max()),
             "largest_group_feeder_daily_median": float(np.median(g_feed.max(axis=0))),
             "largest_group_per_dt": per_dt_max,
             "largest_group_same_dt_nonzero": int(g_dt[nz].max())}

    # d. lockstep
    d_res = lockstep(curve)

    # e. continuation / re-draw
    cont = sel.by_continuation
    e_res = {"continuation_share": float(cont.mean()), "redraw_share": float(1 - cont.mean()),
             "continuation_share_days_2_366": float(cont[:, 1:].mean()),
             "redraw_share_days_2_366": float(1 - cont[:, 1:].mean())}

    # f. weather fidelity
    dz = np.abs(lib.z_delhi[None, :] - lib.days.z.to_numpy()[rows])
    month = V.YEAR_2024.month.to_numpy()
    f_res = {"all": {"median": float(np.median(dz)), "p90": float(np.percentile(dz, 90))},
             "by_month": {int(mm): {"median": round(float(np.median(dz[:, month == mm])), 4),
                                    "p90": round(float(np.percentile(dz[:, month == mm], 90)), 4)}
                          for mm in range(1, 13)}}

    # g. household-count check: realised bus peaks from the selected days (x f)
    buses = sorted(counts)
    b_idx = np.searchsorted(buses, place["bus"])
    onehot = np.zeros((len(buses), n))
    onehot[b_idx, np.arange(n)] = 1.0
    bus_peak = np.zeros(len(buses))
    bus_at = [None] * len(buses)
    feeder_peak, feeder_at = 0.0, None
    for d in range(T):
        kw = G.household_kw_day(lib, sel, d)                      # (n, 96) kW incl. f(d)
        bus = onehot @ kw
        k = bus.argmax(axis=1)
        v = bus[np.arange(len(buses)), k]
        up = v > bus_peak
        for j in np.flatnonzero(up):
            bus_at[j] = (d, int(k[j]))
        bus_peak = np.maximum(bus_peak, v)
        tot = kw.sum(axis=0)
        if tot.max() > feeder_peak:
            feeder_peak, feeder_at = float(tot.max()), (d, int(tot.argmax()))
    stamp = lambda x: str(V.YEAR_2024[x[0]] + pd.Timedelta(minutes=15 * x[1]))   # noqa: E731
    bus_p = {b: float(v[0].sum()) for b, v in H.lv_phase_loads().items()}
    exp_peak = cnt["pool_avg_peak_kw"]
    g_res = {"expected_series_peak_kw_per_household": exp_peak, "expected_peak_at": cnt["peak_at"],
             "by_bus": {b: {"households": counts[b],
                            "realised_peak_kw_per_household": round(float(bus_peak[j] / counts[b]), 4),
                            "ratio_realised_over_expected": round(float(bus_peak[j] / counts[b] / exp_peak), 4),
                            "realised_bus_peak_kw": round(float(bus_peak[j]), 1),
                            "design_p_bus_kw": round(bus_p[b], 1),
                            "peak_at": stamp(bus_at[j])} for j, b in enumerate(buses)},
             "feeder": {"realised_peak_kw": round(feeder_peak, 1),
                        "realised_peak_kw_per_household": round(feeder_peak / n, 4),
                        "ratio_realised_over_expected": round(feeder_peak / n / exp_peak, 4),
                        "design_p_total_kw": round(sum(bus_p.values()), 1),
                        "peak_at": stamp(feeder_at)}}

    res = {"variant": name, "options": {"temperature_matching": opts.temperature_matching,
                                        "calibration": opts.calibration, "k": opts.k},
           "counts_provisional": cnt, "k_kept_per_source_day": _q(kept),
           "source_days_with_fewer_than_k_kept": float((kept < opts.k).mean()) if opts.temperature_matching else None,
           "a_households_per_source": a_res, "b_distinct_source_days_per_source_day": b_res,
           "c_twins": c_res, "d_lockstep": d_res, "e_continuation": e_res,
           "f_weather_fidelity_abs_dz": f_res, "g_household_count_check": g_res,
           "seconds": round(time.perf_counter() - t0, 1)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    return res


def main(argv=None) -> int:
    names = (argv if argv is not None else sys.argv[1:]) or list(VARIANTS)
    lib = G.build_library()
    a = G.assign_sources()
    from src.data_source.feeder_model import build_network
    dts = build_network("B")["dts"]
    uniq, curve_id = np.unique(lib.kw, axis=0, return_inverse=True)
    curve_id = curve_id.ravel()
    zero = np.flatnonzero(~uniq.any(axis=1))
    zero_curve = int(zero[0]) if len(zero) else -1
    summary = {"specification": "user 2026-11-20: selection only, calibration ON, own provisional counts, "
                                "normal placement; no V1-V6, no SLDC 2024-25 comparison",
               "distinct_curves_in_library": int(len(uniq)), "source_days": int(len(lib.kw)), "variants": {}}
    for nm in names:
        t0 = time.perf_counter()
        r = run_variant(nm, VARIANTS[nm], lib, a, dts, curve_id, zero_curve)
        print(f"=== {nm} ({time.perf_counter() - t0:.0f} s): N {r['counts_provisional']['total']}", flush=True)
        summary["variants"][nm] = {"households": r["counts_provisional"]["total"], "file": f"{nm}.json"}
    prev = json.loads((OUT / "summary.json").read_text()) if (OUT / "summary.json").exists() else {}
    prev.update({k: v for k, v in summary.items() if k != "variants"})
    prev.setdefault("variants", {}).update(summary["variants"])
    (OUT / "summary.json").write_text(json.dumps(prev, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
