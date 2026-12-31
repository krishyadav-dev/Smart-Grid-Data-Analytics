"""Paper revision E3, step 5 (evaluator): score the detectors and the balance on injection 4 (theft families
N1-N4), with the pre-registered metrics of ``results/revision/e3/preregistration.md``.

Subcommands:

- ``rehearse``: the same scoring code on the v2 development draw (Jokar h1-h6 thieves, labels already open
  since Stage 5): the Stage 5 Jokar ``circular`` scores (``results/layer3_v2/ntl/jokar_test.npz``), the
  Phase 4b C1 development scores (``results/layer3_v2/ntl_4b/dev_scores.npz``) and the Stage 5 balance day
  tables.  Two jobs: a check that this code reproduces committed numbers (the circular fold's all-attack
  AP in ``results/layer3_v2/ntl/summary.json``; the Stage 5 annual balance), and the seen-attack reference
  for the same detectors.  -> ``results/revision/e3/rehearsal_dev.json``
- ``open``: once, after this file and the pre-registration are committed.  Reads injection 4's sealed
  labels (``leakage.INJ4_SEALED_DIR``) and writes ``results/revision/e3/test_results.json``.

Only this script reads injection 4's labels.  Metrics, per family k in N1-N4 (targets as Stage 5 /
Phase 4b, :func:`evaluate.fold_targets`: 1 = thief of family k with onset on or before 31 December,
0 = honest, other thieves excluded):

- AP over the July-December household score (Jokar: share of online scored days flagged; C1: the
  t-statistic score with data to 31 December), :func:`evaluate.weighted_pr`;
- monthly inspection at a 1 % budget (July-December, :func:`evaluate.inspection_lists`,
  :func:`evaluate.budget_metrics`): precision, distinct thieves found, honest-day rate (a);
- Jokar only: honest-day flag rate (b), honest households' scored online July-December days flagged;
- macro over N1-N4 (unweighted mean) and pooled; cluster-bootstrap 95 % intervals over the 56 source
  groups (2,000 resamples, stream ``revision.e3.inj4.boot``; percentile), as Phase 4b;
- balance: annual and July-December bottom-up estimate against the true theft energy of all thieves
  (every family reduces energy), feeder-day and DT-day bias / MAE / correlation.

    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_e3_score.py rehearse
    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_e3_score.py open
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.analytics import evaluate as V  # noqa: E402
from src.analytics import leakage as L  # noqa: E402

FAMILIES = ("N1", "N2", "N3", "N4")
JOKAR_ATTACKS = ("h1", "h2", "h3", "h4", "h5", "h6")
TEST_WINDOW = (pd.Timestamp("2024-07-01"), pd.Timestamp("2024-12-31"))
CUTOFFS = tuple(str(p.end_time.date()) for p in pd.period_range("2024-07", "2024-12", freq="M"))
N_BOOT = V.F4_RESAMPLES
STREAMS = {"open": "revision.e3.inj4.boot", "rehearse": "revision.e3.dev.boot"}
C1_KEY = "C1__t__whole"
FOLD = "circular"

E3 = ROOT / "results" / "revision" / "e3"
PREREG = E3 / "preregistration.md"
INJ4 = ROOT / "results" / "layer3_v2" / "ntl_inj4"
INJ4_JOKAR = INJ4 / "jokar_test_circular.npz"
INJ4_C1 = INJ4 / "c1_scores.npz"
INJ4_BAL = E3 / "balance"
OPENED = INJ4 / "labels_opened.json"
TEST_RESULTS = E3 / "test_results.json"
DEV_LABELS = ROOT / "results" / "year_2024_v2"
DEV_JOKAR = ROOT / "results" / "layer3_v2" / "ntl" / "jokar_test.npz"
DEV_C1 = ROOT / "results" / "layer3_v2" / "ntl_4b" / "dev_scores.npz"
DEV_SUMMARY = ROOT / "results" / "layer3_v2" / "ntl" / "summary.json"
DEV_FEEDER = ROOT / "results" / "layer3_v2" / "ntl" / "feeder_day.parquet"
DEV_DT = ROOT / "results" / "layer3_v2" / "ntl" / "dt_day.parquet"
REHEARSAL = E3 / "rehearsal_dev.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def _committed(path: Path) -> bool:
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", str(path)], cwd=ROOT, capture_output=True)
    clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(path)], cwd=ROOT)
    return tracked.returncode == 0 and clean.returncode == 0


# --------------------------------------------------------------------------
# Detectors: household scores and monthly list inputs
# --------------------------------------------------------------------------

class Jokar:
    """Stage 5 Jokar, one fold and variant, from a saved phase file (flags 1 / 0 / -1 offline / -2 skipped)."""

    def __init__(self, path: Path, variant: str, fold: str = FOLD):
        z = np.load(path)
        self.ids = [str(x) for x in z["ids"]]
        self.days = pd.DatetimeIndex(z["days"])
        self.flag = z[f"flag__{variant}__{fold}"]
        self.score = z[f"score__{variant}__{fold}"]
        on = self.flag >= 0
        n = on.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.hh = np.where(n > 0, (self.flag == 1).sum(axis=1) / np.where(n > 0, n, 1), np.nan)
        self._ms = V.monthly_shares(self.flag, self.score, self.days)
        self.label = f"Stage 5 Jokar, fold {fold} (trained on h1-h6), variant {variant}"

    def month(self, m: int) -> dict:
        share, mean, n = self._ms[m]
        return {"primary": share, "tie": mean, "eligible": n > 0, "online_days": n}

    def honest_day_rate_b(self, honest: np.ndarray) -> dict:
        fl = self.flag[honest]
        return {"definition": "(b) honest households' scored online July-December days flagged",
                **V.wilson(int((fl == 1).sum()), int((fl >= 0).sum()))}


class C1:
    """Phase 4b C1 (frozen C1__t__whole) from an engine_scores store."""

    def __init__(self, path: Path, order=None):
        self.store = dict(np.load(path))
        ids = [str(x) for x in self.store["ids"]]
        if order is not None and list(order) != ids:          # align to the Jokar household order
            pos = pd.Index(ids).get_indexer(list(order))
            if (pos < 0).any():
                raise SystemExit("STOP: C1 and Jokar households differ")
            self.store = {k: (v[pos] if k != "ids" and len(v) == len(ids) else v) for k, v in self.store.items()}
            ids = list(order)
        self.ids = ids
        self.hh = self.store[f"{C1_KEY}__{CUTOFFS[-1]}"].astype(float)
        self.label = "Phase 4b C1 (frozen, C1__t__whole)"

    def month(self, m: int) -> dict:
        prim = self.store[f"{C1_KEY}__{CUTOFFS[m - 7]}"].astype(float)
        on = self.store[f"online__{m}"]
        return {"primary": prim, "tie": np.zeros(len(prim)), "eligible": on > 0, "online_days": on}


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

def _targets(labels: pd.DataFrame, ids, kinds) -> tuple[np.ndarray, dict]:
    y = V.fold_targets(labels, ids, kinds, TEST_WINDOW).to_numpy()
    ym = {m: V.month_targets(labels, ids, kinds, pd.Timestamp(CUTOFFS[m - 7])).to_numpy() for m in range(7, 13)}
    return y, ym


def _group_point(det, labels, kinds) -> tuple[dict, tuple, list]:
    y, ym = _targets(labels, det.ids, kinds)
    keep = ~np.isnan(y) & ~np.isnan(det.hh)
    hs = (y[keep], det.hh[keep], np.flatnonzero(keep))
    ap, r05 = V.weighted_pr(hs[0], hs[1], np.ones(int(keep.sum())))
    lists = V.inspection_lists([{**det.month(m), "y": ym[m]} for m in range(7, 13)])
    bm = V.budget_metrics(lists)
    pos = int(hs[0].sum())
    return ({"average_precision": float(ap[0]), "recall_at_precision_0.5": float(r05[0]), "positives": pos,
             "scored": int(keep.sum()), "prevalence": pos / int(keep.sum()) if keep.any() else None,
             "ap_over_prevalence": float(ap[0]) / (pos / int(keep.sum())) if pos else None,
             "budget_1pct": {k: bm[k] for k in ("tp", "inspected", "precision", "thieves_found", "honest_day_rate",
                                                "inspections_per_thief")},
             "precision_at_1pct_wilson": V.wilson(bm["tp"], bm["inspected"])}, hs, lists)


def detector_metrics(det, labels: pd.DataFrame, groups, counts=None) -> dict:
    """Per group (family) AP and 1 % budget metrics, the macro and pooled summaries; with ``counts`` the cluster-
    bootstrap intervals of the per-group AP, macro AP and macro precision at 1 % (paired by resample)."""
    import run_phase4b as P
    per, hs, lists = {}, {}, {}
    for k in groups:
        per[k], hs[k], lists[k] = _group_point(det, labels, (k,))
    tot = {key: sum(per[k]["budget_1pct"][key] for k in groups) for key in ("tp", "inspected", "thieves_found")}
    yy = np.concatenate([hs[k][0] for k in groups])
    ss = np.concatenate([hs[k][1] for k in groups])
    pap, _ = V.weighted_pr(yy, ss, np.ones(len(yy)))
    out = {"label": det.label, "per_family": per,
           "macro": {"average_precision": float(np.mean([per[k]["average_precision"] for k in groups])),
                     "precision_at_1pct": float(np.mean([per[k]["budget_1pct"]["precision"] for k in groups])),
                     "recall_at_precision_0.5": float(np.mean([per[k]["recall_at_precision_0.5"] for k in groups]))},
           "pooled": {"average_precision": float(pap[0]), "precision_at_1pct": V.wilson(tot["tp"], tot["inspected"]),
                      "thieves_found_at_1pct": tot["thieves_found"], "inspections": tot["inspected"]}}
    all_point, all_hs, _ = _group_point(det, labels, tuple(groups))
    out["all_families_one_target"] = {"label": "every thief of the listed groups positive at once (descriptive)",
                                      **all_point}
    if counts is not None:
        boot = P.boot_config(hs, lists, counts, tuple(groups))
        out["ci95"] = {"macro_average_precision": V.percentile_ci(boot["macro_ap"]),
                       "macro_precision_at_1pct": V.percentile_ci(boot["macro_p1"]),
                       "pooled_honest_day_rate_at_1pct": V.percentile_ci(boot["honest_day_rate"]),
                       "per_family_average_precision": {
                           k: V.percentile_ci(V.weighted_pr(hs[k][0], hs[k][1], counts[:, hs[k][2]])[0])
                           for k in groups}}
        out["_boot_macro_ap"] = boot["macro_ap"]
    return out


def _strip(res: dict) -> dict:
    return {k: v for k, v in res.items() if not k.startswith("_")}


def cluster_counts(ids, stream: str) -> np.ndarray:
    import run_phase4b as P
    return P.cluster_counts(ids, N_BOOT, stream)[0]


def by_parameter(det, labels: pd.DataFrame, params: pd.DataFrame) -> dict:
    """Descriptive (pre-registered): per family and drawn parameter, AP of the family's positives in each tercile
    of the parameter against all honest households."""
    p = params.set_index("household")
    out = {}
    cols = {"N1": ("s_max", "ramp_days"), "N2": ("clip_fraction",), "N3": ("on_share",), "N4": ("alpha_mean",)}
    for k, names in cols.items():
        y, _ = _targets(labels, det.ids, (k,))
        keep = ~np.isnan(y) & ~np.isnan(det.hh)
        out[k] = {}
        for name in names:
            v = p.reindex(det.ids)[name].to_numpy(float)
            posv = v[keep & (y == 1)]
            if len(posv) < 3:
                continue
            edges = np.quantile(posv, [1 / 3, 2 / 3])
            terc = np.digitize(v, edges)
            rows = {}
            for t in range(3):
                sel = keep & ((y == 0) | ((y == 1) & (terc == t)))
                ap, _ = V.weighted_pr(y[sel], det.hh[sel], np.ones(int(sel.sum())))
                inside = posv[np.digitize(posv, edges) == t]
                rows[f"tercile_{t + 1}"] = {"positives": int(((y == 1) & (terc == t) & keep).sum()),
                                            "range": [float(inside.min()), float(inside.max())] if len(inside) else None,
                                            "average_precision": float(ap[0])}
            out[k][name] = rows
    return out


def by_onset_half(det, labels: pd.DataFrame, groups) -> dict:
    """Descriptive (pre-registered): AP per group of the thieves with onset January-June against those with onset
    July-December (each against all honest households)."""
    out = {}
    lab = labels.reindex(det.ids)
    early = (lab.onset < TEST_WINDOW[0]).to_numpy()
    for k in groups:
        y, _ = _targets(labels, det.ids, (k,))
        keep = ~np.isnan(y) & ~np.isnan(det.hh)
        out[k] = {}
        for name, half in (("onset_jan_jun", early), ("onset_jul_dec", ~early)):
            sel = keep & ((y == 0) | ((y == 1) & half))
            n_pos = int((sel & (y == 1)).sum())
            ap = V.weighted_pr(y[sel], det.hh[sel], np.ones(int(sel.sum())))[0][0] if n_pos else None
            out[k][name] = {"positives": n_pos, "average_precision": None if ap is None else float(ap)}
    return out


# --------------------------------------------------------------------------
# Balance (truth = every thief's stolen energy)
# --------------------------------------------------------------------------

def theft_truth_all(label_dir: Path) -> dict:
    """Daily theft truth of every thief (true - would-have-reported on attack-active days, offline days
    included; ``household_daily_labels``), per feeder-day and DT-day, and per attack kind."""
    hh = V.load_household_labels(label_dir)
    lab = pd.read_parquet(Path(label_dir) / "household_daily_labels.parquet",
                          columns=["household", "date", "offline", "theft_kwh"])
    lab["dt"] = lab.household.map(hh.dt)
    lab["attack"] = lab.household.map(hh.attack)
    lab["date"] = pd.to_datetime(lab.date)
    gd = lab.groupby(["date", "dt"])
    return {"feeder_theft": lab.groupby("date").theft_kwh.sum(), "dt_theft": gd.theft_kwh.sum().unstack(),
            "dt_offline_meters": gd.offline.sum().unstack(),
            "per_attack_mwh": {"year": {str(k): float(v / 1e3) for k, v in
                                        lab[lab.attack != ""].groupby("attack").theft_kwh.sum().items()},
                               "jul_dec": {str(k): float(v / 1e3) for k, v in
                                           lab[(lab.attack != "") & (lab.date >= TEST_WINDOW[0])]
                                           .groupby("attack").theft_kwh.sum().items()}}}


def balance_scores(feeder: dict, dt: dict, truth: dict) -> dict:
    t = truth["feeder_theft"]
    annual = {}
    for w, r in {"year": V.NTL_YEAR, **V.NTL_WINDOWS}.items():
        tw = float(t[V._in(t.index, r)].sum() / 1e3)
        annual[w] = {"true_theft_all_thieves_mwh": tw}
        for name, s in feeder.items():
            e = float(s[V._in(s.index, r)].sum() / 1e3)
            annual[w][name] = {"estimate_mwh": e, "error_mwh": e - tw, "error_pct": 100.0 * (e - tw) / tw}
    return {"annual_mwh": annual, "feeder_day": V.score_feeder(feeder, truth), "dt_day": V.score_dt(dt, truth),
            "true_theft_per_attack_mwh": truth["per_attack_mwh"]}


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_rehearse(args) -> int:
    t0 = time.perf_counter()
    labels = V.load_household_labels(DEV_LABELS)
    counts = cluster_counts([str(x) for x in np.load(DEV_JOKAR)["ids"]], STREAMS["rehearse"])
    res = {"label": "rehearsal of the E3 scoring code on the v2 development draw (Jokar h1-h6 thieves; labels open "
                    "since Stage 5). Seen-attack reference for the circular fold, which was trained on h1-h6: an upper "
                    "bound. C1 was selected on this draw (in sample).", "detectors": {}}
    ju = Jokar(DEV_JOKAR, "update")
    dets = {"jokar_update": ju, "jokar_static": Jokar(DEV_JOKAR, "static"), "c1": C1(DEV_C1, ju.ids)}
    for name, det in dets.items():
        if det.ids != [str(x) for x in np.load(DEV_JOKAR)["ids"]]:
            raise SystemExit(f"STOP: {name}: household order differs")
        r = detector_metrics(det, labels, JOKAR_ATTACKS, counts if name != "jokar_static" else None)
        if isinstance(det, Jokar):
            r["honest_day_flag_rate_b"] = det.honest_day_rate_b(~labels.reindex(det.ids).thief.astype(bool).to_numpy())
        res["detectors"][name] = _strip(r)
    # reproduction checks against committed Stage 5 numbers
    s = json.loads(DEV_SUMMARY.read_text(encoding="utf-8"))
    ref_ap = s["jokar"]["update"]["ungated"]["circular_reference"]["average_precision"]
    got = res["detectors"]["jokar_update"]["all_families_one_target"]["average_precision"]
    bal_ref = s["balance"]["annual_mwh"]["year"]
    fd = pd.read_parquet(DEV_FEEDER)
    fd.index = pd.DatetimeIndex(fd.index)
    dtd = pd.read_parquet(DEV_DT)["ntl_dt_lambda_0"]
    dtd.index = pd.DatetimeIndex(dtd.index)
    truth = theft_truth_all(DEV_LABELS)
    bal = balance_scores({"bottom_up_primary": fd.bottom_up, "head_netted_corrected": fd.ntl_feeder_corrected,
                          "un_netted_C": fd.C}, {"netted_lambda_0": dtd}, truth)
    res["balance_dev"] = bal
    res["reproduction_checks"] = {
        "jokar_circular_update_all_six_ap": {"committed": ref_ap, "this_code": got,
                                             "equal_1e-9": abs(ref_ap - got) < 1e-9,
                                             "source": "results/layer3_v2/ntl/summary.json jokar.update.ungated."
                                                       "circular_reference.average_precision"},
        "balance_bottom_up_year_mwh": {"committed": bal_ref["bottom_up_primary"],
                                       "this_code": bal["annual_mwh"]["year"]["bottom_up_primary"]["estimate_mwh"],
                                       "source": "results/layer3_v2/ntl/summary.json balance.annual_mwh.year."
                                                 "bottom_up_primary"},
        "balance_truth_year_mwh": {"committed_h1_h4": bal_ref["true_energy_theft_h1_h4"],
                                   "this_code_all_attacks": bal["annual_mwh"]["year"]["true_theft_all_thieves_mwh"],
                                   "note": "h5/h6 keep the daily energy, so all attacks and h1-h4 agree up to float "
                                           "rounding"}}
    res["reproduction_checks"]["passed"] = bool(
        res["reproduction_checks"]["jokar_circular_update_all_six_ap"]["equal_1e-9"]
        and abs(res["reproduction_checks"]["balance_bottom_up_year_mwh"]["committed"]
                - res["reproduction_checks"]["balance_bottom_up_year_mwh"]["this_code"]) < 1e-6
        and abs(bal_ref["true_energy_theft_h1_h4"] - bal["annual_mwh"]["year"]["true_theft_all_thieves_mwh"]) < 0.01)
    res["inputs"] = {"jokar": DEV_JOKAR.relative_to(ROOT).as_posix(), "c1": DEV_C1.relative_to(ROOT).as_posix(),
                     "labels": DEV_LABELS.relative_to(ROOT).as_posix(), "bootstrap_stream": STREAMS["rehearse"],
                     "resamples": N_BOOT}
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    REHEARSAL.write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    print(json.dumps(res["reproduction_checks"], indent=2, default=float))
    return 0 if res["reproduction_checks"]["passed"] else 1


def cmd_open(args) -> int:
    for p in (Path(__file__), PREREG, ROOT / "src" / "data_source" / "theft_families.py"):
        if not _committed(p):
            raise SystemExit(f"STOP: {p.relative_to(ROOT)} is not committed as it is (pre-register before opening)")
    if OPENED.exists():
        raise SystemExit("injection 4's labels were already opened (once)")
    inputs = {p: p for p in (INJ4_JOKAR, INJ4_C1, INJ4_BAL / "feeder_day_real.parquet",
                             INJ4_BAL / "dt_ntl_lambda0_real.parquet", INJ4_BAL / "feeder_day_ideal.parquet")}
    for p in inputs:
        if not p.exists():
            raise SystemExit(f"{p.relative_to(ROOT)} missing: run the engine steps first")
    rec = {"opened_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "head_commit": _git("rev-parse", "--short", "HEAD"),
           "inputs_sha256": {p.relative_to(ROOT).as_posix(): sha256(p) for p in inputs},
           "scoring_code_sha256": sha256(Path(__file__)), "preregistration_sha256": sha256(PREREG)}
    OPENED.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    t0 = time.perf_counter()
    sealed = ROOT / L.INJ4_SEALED_DIR
    labels = V.load_household_labels(sealed)
    params = pd.read_parquet(sealed / "family_params.parquet")
    ju = Jokar(INJ4_JOKAR, "update")
    dets = {"jokar_update": ju, "jokar_static": Jokar(INJ4_JOKAR, "static"), "c1": C1(INJ4_C1, ju.ids)}
    ids = dets["jokar_update"].ids
    if sorted(labels.index) != sorted(ids) or any(d.ids != ids for d in dets.values()):
        raise SystemExit("STOP: the labels and the scored households differ")
    counts = cluster_counts(ids, STREAMS["open"])
    res = {"label": "E3 test on injection 4 (theft families N1-N4), labels opened once after the pre-registration "
                    "was committed", "opened": rec, "detectors": {}, "descriptive": {}}
    honest = ~labels.reindex(ids).thief.astype(bool).to_numpy()
    boots = {}
    for name, det in dets.items():
        r = detector_metrics(det, labels, FAMILIES, counts if name != "jokar_static" else None)
        if isinstance(det, Jokar):
            r["honest_day_flag_rate_b"] = det.honest_day_rate_b(honest)
        if "_boot_macro_ap" in r:
            boots[name] = r["_boot_macro_ap"]
        res["detectors"][name] = _strip(r)
        res["descriptive"][name] = {"by_parameter_tercile": by_parameter(det, labels, params),
                                    "by_onset_half": by_onset_half(det, labels, FAMILIES)}
    res["c1_minus_jokar_update_macro_ap"] = {
        "point": res["detectors"]["c1"]["macro"]["average_precision"]
        - res["detectors"]["jokar_update"]["macro"]["average_precision"],
        "ci95": V.percentile_ci(boots["c1"] - boots["jokar_update"])}
    res["thieves_per_family"] = {k: int(v) for k, v in labels[labels.thief.astype(bool)].attack.value_counts()
                                 .sort_index().items()}
    fd = pd.read_parquet(INJ4_BAL / "feeder_day_real.parquet")
    fi = pd.read_parquet(INJ4_BAL / "feeder_day_ideal.parquet")
    dtd = pd.read_parquet(INJ4_BAL / "dt_ntl_lambda0_real.parquet")
    for f in (fd, fi, dtd):
        f.index = pd.DatetimeIndex(f.index)
    truth = theft_truth_all(sealed)
    res["balance"] = balance_scores({"bottom_up_primary": fd.bottom_up, "head_netted_corrected": fd.ntl_feeder_corrected,
                                     "un_netted_C": fd.C, "ideal_bottom_up": fi.bottom_up},
                                    {"netted_lambda_0": dtd}, truth)
    res["interval"] = (f"cluster bootstrap over the 56 source groups, {N_BOOT} resamples, stream {STREAMS['open']}, "
                       "percentile 2.5-97.5; detectors paired on the same resample; Wilson for proportions")
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    TEST_RESULTS.write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    print(json.dumps({n: d["macro"] for n, d in res["detectors"].items()}, indent=2, default=float))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rehearse").set_defaults(fn=cmd_rehearse)
    sub.add_parser("open").set_defaults(fn=cmd_open)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
