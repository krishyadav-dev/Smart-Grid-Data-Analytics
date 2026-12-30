"""Paper revision F9: the frozen theft engines on an F9 load year (engine inputs only; no label is read here).

- :func:`build_hes`: the Phase 2 head-end path for every month of year Y (``scripts/build_hes_archive.py`` /
  ``scripts/revision_e3_hes_archive.py`` body, frozen ``consumer_meters.ConsumerFleet`` / ``offline_pipeline``),
  fleet from year Y's AMI export and engine-facing daily table, placement from ``placement/households.parquet``
  (household, dt, lv_phase; no label), DT frame from year Y.  Resumable per month (frozen rule).
- :func:`c1_scores`: ``run_phase4b.engine_scores`` restricted to the frozen configuration C1__t__whole, cut-offs the
  month ends of July-December of Y (frozen: of 2024) and the year's day count (frozen check: 366).
- :func:`balance`: ``ntl_engine.balance_estimates`` (frozen) on year Y's metered frame and head-end daily energies,
  Stage 4/5 primary choices (bottom-up sum_DT (B_DT - E^_offline,DT) at lambda_assumed = 0, neighbour-ratio offline
  estimate); without L^_tech (the feeder-netted secondary estimates need a second full-year power flow per year and
  are out of scope).
- :func:`jokar`: the frozen Stage 5 Jokar detector, circular fold (trained on h1-h6), frozen C, gamma, q of
  ``config/layer3_ntl_params_v2.yaml``; per-household models fitted on January-June of Y, July-December scored
  (``ntl_detector.PHASES['test']`` set to year Y's windows inside each worker; the module file is not edited).
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src.data_source import config

ROOT = config.PROJECT_ROOT
ROSTER = ROOT / "config" / "consumer_roster_v2.csv"
PARAMS = ROOT / "config" / "layer3_ntl_params_v2.yaml"
FROZEN_4B = ROOT / "config" / "layer3_ntl_4b_frozen.yaml"
FOLD = "circular"
VARIANTS = ("update", "static")
SEP = "__"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _rel(p) -> str:
    try:
        return Path(p).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return Path(p).as_posix()


def year_windows(year: int) -> dict:
    """ntl_detector.PHASES with year Y's dates (frozen: 2024)."""
    return {"validation": ((f"{year}-01-01", f"{year}-04-30"), (f"{year}-05-01", f"{year}-06-30"),
                           (f"{year}-01-01", f"{year}-06-30")),
            "test": ((f"{year}-01-01", f"{year}-06-30"), (f"{year}-07-01", f"{year}-12-31"),
                     (f"{year}-07-01", f"{year}-12-31"))}


def cutoffs(year: int) -> tuple:
    return tuple(str(p.end_time.date()) for p in pd.period_range(f"{year}-07", f"{year}-12", freq="M"))


# --------------------------------------------------------------------------
# Head-end archive
# --------------------------------------------------------------------------

def build_hes(year: int, root: Path, out: Path | None = None, window: tuple | None = None) -> dict:
    """revision_e3_hes_archive.build + finish with year Y's paths (frozen body otherwise).  ``window``: dry runs only,
    (first day, last day) inside one month, built as that month's single part."""
    from src.data_source import consumer_meters as C
    from src.ingestion.ami_map import AmiRoster
    from src.offline_pipeline import AmiArchive, OfflineAmi
    root = Path(root)
    out = root / "hes_archive" if out is None else Path(out)
    record = out / "archive.json"
    (out / "ami").mkdir(parents=True, exist_ok=True)
    parts = out / "daily_parts"
    parts.mkdir(exist_ok=True)
    rec = json.loads(record.read_text(encoding="utf-8")) if record.exists() else {}
    rec.setdefault("months", {})
    rec.update({"source": f"Phase 2 in-process path (offline_pipeline.OfflineAmi), F9 load year {year}",
                "events": "none (no outages, no voltage events, event-log reads off) [our choice, as Phase 4a]",
                "profile_read_blocks": 4, "roster": "config/consumer_roster_v2.csv",
                "cache": _rel(root),
                "placement": (_rel(root / "placement")),
                "code": "src/revision/f9_theft.py build_hes (body of scripts/revision_e3_hes_archive.py)"})
    roster = AmiRoster.load()
    months = pd.period_range(f"{year}-01", f"{year}-12", freq="M") if window is None else \
        [pd.Period(pd.Timestamp(window[0]), freq="M")]
    for per in months:
        key = str(per)
        f_ami, f_day = out / "ami" / f"ami_{key}.parquet", parts / f"daily_{key}.parquet"
        if key in rec["months"] and f_ami.exists() and f_day.exists() and rec["months"][key].get("complete"):
            continue
        t0 = time.perf_counter()
        start, end = per.start_time.normalize(), per.end_time.normalize()
        if window is not None:
            start, end = pd.Timestamp(window[0]).normalize(), pd.Timestamp(window[1]).normalize()
        fleet = C.ConsumerFleet.from_cache(start, end, root, placement_cache=root / "placement", frame_cache=root)
        arch = AmiArchive(roster, start, fleet.n_days)
        OfflineAmi(fleet, C.EventSet(log={}, pushes=[]), run_name=f"revision-f9-{year}-{key}", log_reads=False).run(arch)
        chk = arch.check_complete()
        if not chk["complete"]:
            rec["months"][key] = chk
            record.write_text(json.dumps(rec, indent=2), encoding="utf-8")
            raise SystemExit(f"STOP: month {key} incomplete: {chk}")
        arch.write_profile_month(f_ami)
        arch.daily_long().to_parquet(f_day, index=False)
        rec["months"][key] = {**chk, "days": fleet.n_days, "sha256_ami": sha256(f_ami),
                              "elapsed_s": round(time.perf_counter() - t0, 1)}
        record.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        print(key, rec["months"][key], flush=True)
    d = pd.concat([pd.read_parquet(p) for p in sorted(parts.glob("daily_*.parquet"))], ignore_index=True)
    d = d.sort_values(["household", "date"], kind="stable").reset_index(drop=True)
    path = out / "household_daily.parquet"
    d.to_parquet(path, index=False)
    rec["household_daily"] = {"rows": int(len(d)), "households": int(d.household.nunique()),
                              "days": int(d.date.nunique()), "sha256": sha256(path)}
    direct = pd.read_parquet(root / "household_daily.parquet", columns=["household", "date", "metered_kwh"])
    m = d.merge(direct, on=["household", "date"], how="outer", suffixes=("_hes", "_direct"), indicator=True)
    a, b = m.metered_kwh_hes.to_numpy(float), m.metered_kwh_direct.to_numpy(float)
    both = ~pd.isna(a) & ~pd.isna(b)
    rec["check_against_direct_household_daily"] = {
        "rows_only_one_side": int((m["_merge"] != "both").sum()),
        "same_offline_days": bool(((pd.isna(a)) == (pd.isna(b))).all()),
        "max_abs_diff_kwh": float(abs(a[both] - b[both]).max()) if both.any() else None}
    record.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec


# --------------------------------------------------------------------------
# C1 (Phase 4b frozen configuration)
# --------------------------------------------------------------------------

def source_groups(selection: Path, out: Path) -> Path:
    """household -> eMARC source (the twin groups of ntl_step.same_source_mask and of the cluster bootstrap), from
    the year's selection table; the sources are the frozen v2 ones (same assignment stream)."""
    sel = pd.read_parquet(selection, columns=["household", "source"]).drop_duplicates("household")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"household": sel.household.to_numpy(), "source_group": sel.source.to_numpy()}).to_parquet(out, index=False)
    return out


def c1_scores(year: int, hh_path: Path, out_path: Path, n_days: int, groups: Path) -> dict:
    """run_phase4b.engine_scores, kinds C1 only (frozen body with the year's cut-offs and day count)."""
    import yaml
    from joblib import Parallel, delayed

    import run_phase4b as P
    from src.analytics import ntl_engine as N
    from src.analytics import ntl_step as S
    frozen = yaml.safe_load(FROZEN_4B.read_text(encoding="utf-8"))
    if frozen["configuration"] != "C1__t__whole" or frozen["uses_dt_balance"]:
        raise SystemExit("STOP: the frozen Phase 4b configuration is not C1__t__whole")
    hh_path, out_path = Path(hh_path), Path(out_path)
    t0 = time.perf_counter()
    idx = N.read_roster_index(ROSTER)
    hh_full = N.read_household_daily(hh_path).reindex(idx.index)
    if hh_full.shape[1] != n_days or hh_full.isna().all(axis=1).any():
        raise SystemExit("STOP: the household daily matrix is not a full year for every roster household")
    exclude = S.same_source_mask(idx.index, groups)
    cuts = cutoffs(year)
    res = Parallel(n_jobs=min(len(cuts), P.R.N_JOBS), verbose=5)(
        delayed(P._cutoff_job)(hh_full, idx, exclude, {}, c, ("C1",)) for c in cuts)
    arrays = {k: v for _, o, _ in res for k, v in o.items()}
    days = pd.DatetimeIndex(hh_full.columns)
    on = ~np.isnan(hh_full.to_numpy(float))
    for m in range(7, 13):
        arrays[f"online{SEP}{m}"] = on[:, np.asarray(days.month == m)].sum(axis=1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_path, ids=np.array(idx.index, dtype="U12"), **arrays)
    return {"file": _rel(out_path), "sha256": sha256(out_path), "arrays": len(arrays),
            "input_sha256": sha256(hh_path), "kinds": ["C1"], "cutoffs": list(cuts),
            "source_groups": str(groups), "source_groups_sha256": sha256(groups),
            "configuration": frozen["configuration"], "frozen_sha256": sha256(FROZEN_4B),
            "job_s": {c: round(s, 1) for c, _, s in res}, "elapsed_s": round(time.perf_counter() - t0, 1)}


# --------------------------------------------------------------------------
# Balance engine
# --------------------------------------------------------------------------

def balance(year: int, frame: Path, hh: Path, bal: Path) -> dict:
    from src.analytics import ntl_engine as N
    frame, hh, bal = Path(frame), Path(hh), Path(bal)
    bal.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    idx = N.read_roster_index(ROSTER)
    est = N.balance_estimates(N.read_meter_frame(frame), N.read_household_daily(hh).reindex(idx.index), idx, None,
                              lambdas_assumed=(0.0,), offline="neighbour")
    pd.DataFrame({"A": est["A"], "C": est["C"], "billed": est["billed"], "eoff": est["eoff_day"],
                  "bottom_up": est["bottom_up"]}).to_parquet(bal / "feeder_day_real.parquet")
    est["ntl_dt"][0.0].to_parquet(bal / "dt_ntl_lambda0_real.parquet")
    est["B"].to_parquet(bal / "dt_un_netted_B_real.parquet")
    return {"label": f"balance engine on F9 year {year}; engine inputs only, no labels",
            "primary": "bottom-up sum_DT (B_DT - E^_offline,DT) at lambda_assumed = 0 (A2), offline estimate = "
                       "neighbour ratio (A3); consumer index = head-end roster (Phase 4a)",
            "ltech": "not computed (secondary feeder-netted estimates out of scope)",
            "inputs": {"frame": _rel(frame), "household_daily": _rel(hh),
                       "household_daily_sha256": sha256(hh)},
            "offline_rule_counts": est["eoff_info"].get("rule_counts"),
            "head_mwh_year": float(est["head_day"].sum() / 1e3),
            "files": sorted(p.name for p in bal.glob("*.parquet")), "elapsed_s": round(time.perf_counter() - t0, 1)}


# --------------------------------------------------------------------------
# Jokar (Stage 5, circular fold, frozen parameters)
# --------------------------------------------------------------------------

def jokar_job(cid, rows, xs, days, params, windows, variants):
    """revision_e3_jokar.job with ntl_detector.PHASES set to year Y's windows in this worker."""
    from threadpoolctl import threadpool_limits

    from src.analytics import ntl_detector as D
    D.PHASES.update(windows)
    out = []
    with threadpool_limits(1):
        for r, x in zip(rows, xs):
            p = D.prepare(x, days, r, "test")
            if p is None:
                out.append(None)
                continue
            res = {"k_star": p["base"]["cl"]["k_star"], "k_prime": p["base"]["cl"]["k_prime"],
                   "n_train_days": p["n_train_days"], "runs": {}}
            for v in variants:
                q = params[v][FOLD]
                res["runs"][v] = D.run_fold(p, D.FOLDS[FOLD], q["C"], q["gamma"], v)
            out.append(res)
    return cid, out


def jokar(year: int, ami: Path, out: Path, variants=VARIANTS, chunk: int = 20, rows=None) -> dict:
    """``rows``: household positions to run (default all; dry runs pass a few)."""
    import yaml

    import run_layer3_ntl_inj2 as R
    from src.analytics import ntl_detector as D
    from src.analytics import ntl_engine as N
    ami, out = Path(ami), Path(out)
    parts = out.parent / "jokar_parts_96_circular"
    t0 = time.perf_counter()
    p = yaml.safe_load(PARAMS.read_text(encoding="utf-8"))
    params, samples = p["folds"], p["samples_per_day"]
    windows = year_windows(year)
    D.PHASES.update(windows)
    ids, days, X = D.ami_vectors(ami, samples)
    if days[0] != pd.Timestamp(f"{year}-01-01") or days[-1] != pd.Timestamp(f"{year}-12-31"):
        raise SystemExit(f"STOP: AMI days {days[0].date()}..{days[-1].date()} are not year {year}")
    sel = list(range(len(ids))) if rows is None else list(rows)
    ids = [ids[i] for i in sel]
    scored = R._run_chunks(jokar_job, sel, X, days, parts, params, windows, tuple(variants), chunk=chunk)
    out_days = days[N.window_mask(days, windows["test"][2])]
    arrays = {}
    for v in variants:
        fl = np.full((len(scored), len(out_days)), -2, np.int8)
        sc = np.full((len(scored), len(out_days)), np.nan, np.float32)
        ad = np.zeros((len(scored), len(out_days)), bool)
        for i, s in enumerate(scored):
            if s is not None:
                r = s["runs"][v]
                fl[i], sc[i], ad[i] = r["flag"], r["score"], r["added"]
        arrays.update({f"flag__{v}__{FOLD}": fl, f"score__{v}__{FOLD}": sc, f"added__{v}__{FOLD}": ad})
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, ids=np.array(ids), days=np.asarray(out_days.strftime("%Y-%m-%d"), dtype="U10"), **arrays)
    return {"file": _rel(out), "sha256": sha256(out),
            "params_file": "config/layer3_ntl_params_v2.yaml", "params_sha256": sha256(PARAMS),
            "params": {v: params[v][FOLD] for v in variants}, "fold": FOLD, "fold_attacks": list(D.FOLDS[FOLD]),
            "variants": list(variants), "samples_per_day": samples, "households": len(ids), "windows": windows,
            "skipped_fewer_than_min_train_days": int(sum(s is None for s in scored)),
            "ami": _rel(ami), "elapsed_s": round(time.perf_counter() - t0, 1)}
