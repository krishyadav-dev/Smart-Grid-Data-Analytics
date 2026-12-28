"""Paper revision F3: design on development data only (guardrail G7).

Development data: injection 4 (E3; theft families N1-N4; its labels were opened by E3 and it is now development
data) and the v2 development draw (Jokar h1-h6 thieves; labels open since Stage 5).  No sealed file of injection 5
exists when this runs.

Subcommands:

- ``scores``: the three F3 scores (:mod:`src.revision.theft_general`) on both data sets at the six monthly cut-offs
  -> ``results/revision/f3/dev/new_scores_<set>.npz`` (+ ``.json`` run records).  Engine inputs only.
- ``design``: the development record -> ``results/revision/f3/dev/design_dev.json``:
  1. the ``frac`` grid (forms x tau x trailing window) and its selection rule (largest N3 AP on injection 4; N3 is
     the family the score is aimed at), with the development-draw h1-h4 APs beside it;
  2. the block-length grid (2, 3, 4, 6 h; descriptive: 4 h was fixed beforehand [our choice]);
  3. every single detector and candidate fusion on both data sets (per-group AP, macro AP, macro precision at 1 %,
     distinct thieves found at 1 %, honest-day rate (a)), and the selection rule for the primary F3 detector:
     largest mean of the two macro APs (injection 4 N1-N4, development draw h1-h6);
- ``lofo``: leave-one-family-out on injection 4 (descriptive, after E3's results) -> ``lofo_inj4.json``:
  (a) selection: for each held-out family, the detector or fusion with the best mean AP on the other three
  families, and its AP on the held-out one; (b) supervised: a logistic regression on the household ranks of the six
  scores, trained on three families' thieves and the honest households of half of the source groups, scored on the
  held-out family against the honest households of the other half.

    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_f3_dev.py scores
    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_f3_dev.py design
    D:\\Projects\\SmartGrid\\venv\\Scripts\\python.exe scripts/revision_f3_dev.py lofo
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402

import revision_f3_common as C  # noqa: E402
from src.revision import theft_general as G  # noqa: E402

DEV = C.F3 / "dev"
DESIGN = DEV / "design_dev.json"
LOFO = DEV / "lofo_inj4.json"
DEV_SETS = ("inj4", "dev")
SINGLES = ("jokar_update", "jokar_static", "c1", "block", "peak", "frac")
CANDIDATE_FUSIONS = {
    "fuse3_mean": ("mean", ["c1", "jokar_static", "jokar_update"]),          # the plan's fusion, fixed in advance
    "fuse6_mean": ("mean", ["c1", "jokar_static", "jokar_update", "block", "peak", "frac"]),
    "fuse6_max": ("max", ["c1", "jokar_static", "jokar_update", "block", "peak", "frac"]),
    "fuse_new3_max": ("max", ["block", "peak", "frac"]),
}
FRAC_FORMS = ("level_asym", "change_low", "change_asym", "low_only")
FRAC_TAUS = (0.2, 0.3, 0.5, 0.7)
FRAC_WINDOWS = (31, 46, 61, 92)
BLOCK_HOURS_GRID = (2, 3, 4, 6)


def _series(name: str):
    from src.analytics import ntl_engine as N
    from src.analytics import ntl_step as S
    s = C.SETS[name]
    ids, days, H, M = G.hourly_from_ami(s["ami"])
    idx = N.read_roster_index(C.ROSTER)
    ser = G.Series(ids, days, H, M, N.read_household_daily(s["daily"]), idx, S.same_source_mask(ids))
    return ser, H, idx, S.same_source_mask(ids)


def _ap_per_group(name: str, ids, hh) -> dict:
    import revision_e3_score as E
    from src.analytics import evaluate as V
    labels = V.load_household_labels(C.SETS[name]["labels"])
    out = {}
    for k in C.SETS[name]["groups"]:
        y, _ = E._targets(labels, ids, (k,))
        keep = ~np.isnan(y) & ~np.isnan(hh)
        out[k] = float(V.weighted_pr(y[keep], hh[keep], np.ones(int(keep.sum())))[0][0])
    return out


def _frac_variant(ser, n: int, form: str, tau: float, w: int) -> np.ndarray:
    y = ser.y_energy[:, :n]
    with np.errstate(all="ignore"):
        med = np.nanmedian(y, axis=1, keepdims=True)
    split = max(0, n - w)

    def share(a, lo: bool):
        v = ~np.isnan(a)
        c = v.sum(axis=1)
        hit = ((a < med - tau) if lo else (a > med + tau)) & v
        return np.where(c > 0, hit.sum(axis=1) / np.maximum(c, 1), np.nan)

    rec, pre = y[:, split:], y[:, :split]
    if form == "level_asym":
        return share(rec, True) - share(rec, False)
    if form == "low_only":
        return share(rec, True)
    if form == "change_low":
        return share(rec, True) - np.nan_to_num(share(pre, True))
    if form == "change_asym":
        return (share(rec, True) - share(rec, False)) - np.nan_to_num(share(pre, True) - share(pre, False))
    raise ValueError(form)


def cmd_scores(args) -> int:
    for name in DEV_SETS:
        s = C.SETS[name]
        rec = C.new_scores(s["ami"], s["daily"], s["new"])
        rec["label"] = f"F3 scores on {name} (development data)"
        C.dump(s["new"].with_suffix(".json"), rec)
        print(name, rec["elapsed_s"], "s", flush=True)
    return 0


def _metrics(name: str, dets: dict) -> dict:
    import revision_e3_score as E
    from src.analytics import evaluate as V
    labels = V.load_household_labels(C.SETS[name]["labels"])
    out = {}
    for dn, det in dets.items():
        r = E.detector_metrics(det, labels, C.SETS[name]["groups"], None)
        out[dn] = {"label": det.label,
                   "per_group_ap": {k: v["average_precision"] for k, v in r["per_family"].items()},
                   "per_group_prevalence": {k: v["prevalence"] for k, v in r["per_family"].items()},
                   "per_group_thieves_found_at_1pct": {k: v["budget_1pct"]["thieves_found"]
                                                       for k, v in r["per_family"].items()},
                   "macro_ap": r["macro"]["average_precision"], "macro_precision_at_1pct": r["macro"]["precision_at_1pct"],
                   "pooled_thieves_found_at_1pct": r["pooled"]["thieves_found_at_1pct"],
                   "honest_day_rate_a_per_group": {k: v["budget_1pct"]["honest_day_rate"]
                                                   for k, v in r["per_family"].items()},
                   "all_groups_one_target_ap": r["all_families_one_target"]["average_precision"]}
    return out


def cmd_design(args) -> int:
    t0 = time.perf_counter()
    res = {"label": "F3 design on development data only (injection 4 N1-N4, labels opened by E3; v2 development "
                    "draw h1-h6). After E3's results were seen: every choice here is an extension designed after "
                    "the results, to be tested once on the sealed injection 5.",
           "frac_grid": {}, "block_hours_grid": {}}
    for name in DEV_SETS:
        ser, H, idx, excl = _series(name)
        n = ser.cut(C.CUTOFFS[-1])
        res["frac_grid"][name] = {f"{form}|{tau}|{w}": _ap_per_group(name, ser.ids, _frac_variant(ser, n, form, tau, w))
                                  for form in FRAC_FORMS for tau in FRAC_TAUS for w in FRAC_WINDOWS}
        dt_of = idx.reindex(ser.ids).to_numpy()
        for bh in BLOCK_HOURS_GRID:
            sh = G.block_shares(H, bh)
            ys = [G.peer_log_ratio(sh[:, :, k], dt_of, excl, G.EPS_SHARE) for k in range(sh.shape[2])]
            res["block_hours_grid"].setdefault(name, {})[str(bh)] = _ap_per_group(
                name, ser.ids, np.max([G.step_t(y[:, :n]) for y in ys], axis=0))
        del ser, H
        print(name, "grids done", round(time.perf_counter() - t0), "s", flush=True)
    g = res["frac_grid"]["inj4"]
    best = max(g, key=lambda k: g[k]["N3"])
    form, tau, w = best.split("|")
    res["frac_selection"] = {"rule": "largest N3 AP on injection 4 over the grid (N3 is the family the score is "
                                     "aimed at); the development-draw h1-h4 APs are shown beside it",
                             "chosen": {"form": form, "tau": float(tau), "window_days": int(w)},
                             "inj4": g[best], "dev": res["frac_grid"]["dev"][best],
                             "module_setting": {"form": "change_asym", "tau": G.FRAC_TAU,
                                                "window_days": G.FRAC_WINDOW_DAYS}}
    res["frac_selection"]["module_matches_rule"] = (form == "change_asym" and float(tau) == G.FRAC_TAU
                                                    and int(w) == G.FRAC_WINDOW_DAYS)
    res["detectors"] = {}
    for name in DEV_SETS:
        dets = C.load_detectors(name, CANDIDATE_FUSIONS)
        res["detectors"][name] = _metrics(name, dets)
    cands = list(CANDIDATE_FUSIONS)
    score = {c: 0.5 * (res["detectors"]["inj4"][c]["macro_ap"] + res["detectors"]["dev"][c]["macro_ap"])
             for c in cands}
    res["fusion_selection"] = {"rule": "primary F3 detector = the candidate fusion with the largest mean of the "
                                       "macro APs on injection 4 (N1-N4) and on the development draw (h1-h6); "
                                       "fuse3_mean (the plan's fusion) is reported regardless",
                               "mean_macro_ap": score, "chosen": max(score, key=score.get)}
    res["note_in_sample"] = ("On the development draw Jokar was trained on h1-h6 and C1 was selected on it, so every "
                             "detector that contains them is in sample there; on injection 4 every choice in this "
                             "file was made after E3's results were seen. Neither is a test.")
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    C.dump(DESIGN, res)
    for name in DEV_SETS:
        for dn, r in res["detectors"][name].items():
            print(name, dn, round(r["macro_ap"], 4), {k: round(v, 3) for k, v in r["per_group_ap"].items()},
                  r["pooled_thieves_found_at_1pct"])
    print("frac:", res["frac_selection"]["chosen"], "module matches:", res["frac_selection"]["module_matches_rule"])
    print("fusion:", res["fusion_selection"])
    return 0


def cmd_lofo(args) -> int:
    import revision_e3_score as E
    from sklearn.linear_model import LogisticRegression
    from src.analytics import evaluate as V
    t0 = time.perf_counter()
    name = "inj4"
    fams = C.FAMILIES_INJ4
    dets = C.load_detectors(name, CANDIDATE_FUSIONS)
    labels = V.load_household_labels(C.SETS[name]["labels"])
    ids = dets["c1"].ids
    ap = {dn: {k: v["average_precision"] for k, v in E.detector_metrics(d, labels, fams, None)["per_family"].items()}
          for dn, d in dets.items()}
    sel = {}
    for k in fams:
        rest = [f for f in fams if f != k]
        pick = max(ap, key=lambda dn: np.mean([ap[dn][f] for f in rest]))
        sel[k] = {"chosen_on_other_three": pick, "mean_ap_other_three": float(np.mean([ap[pick][f] for f in rest])),
                  "held_out_ap": ap[pick][k], "best_single_or_fusion_on_held_out": max(ap, key=lambda dn: ap[dn][k]),
                  "best_held_out_ap": max(ap[dn][k] for dn in ap), "jokar_update_held_out_ap": ap["jokar_update"][k]}
    # (b) supervised: features = household ranks of the six single scores
    X = np.column_stack([C._ranks(dets[d].hh) for d in SINGLES])
    src = V.load_source_groups(C.SETS["dev"]["labels"]).reindex(ids)
    codes = np.asarray(src.astype("category").cat.codes)
    half_a = codes % 2 == 0                                      # [our choice] even / odd source-group codes
    sup = {}
    for k in fams:
        rest = tuple(f for f in fams if f != k)
        y_tr, _ = E._targets(labels, ids, rest)
        y_te, _ = E._targets(labels, ids, (k,))
        tr = ~np.isnan(y_tr) & (half_a | (y_tr == 1))            # honest of half A + the three families' thieves
        te = ~np.isnan(y_te) & (~half_a | (y_te == 1)) & ~(tr & (y_tr == 1))   # honest of half B + held-out thieves
        clf = LogisticRegression(max_iter=2000).fit(X[tr], y_tr[tr])
        s = clf.predict_proba(X[te])[:, 1]
        a, _ = V.weighted_pr(y_te[te], s, np.ones(int(te.sum())))
        a_ju, _ = V.weighted_pr(y_te[te], dets["jokar_update"].hh[te], np.ones(int(te.sum())))
        sup[k] = {"held_out_ap": float(a[0]), "jokar_update_ap_same_rows": float(a_ju[0]),
                  "prevalence": float(y_te[te].mean()), "train_rows": int(tr.sum()), "test_rows": int(te.sum()),
                  "coefficients": dict(zip(SINGLES, map(float, clf.coef_[0])))}
    res = {"label": "leave-one-family-out on injection 4 (descriptive; after E3's results; development data)",
           "per_family_ap_all_detectors": ap, "selection_lofo": sel, "supervised_lofo": sup,
           "supervised_note": "logistic regression (scikit-learn defaults, max_iter 2000) on the household ranks of "
                              f"{list(SINGLES)}; honest households split by source group (even / odd code) so no "
                              "source appears on both sides; held-out-family thieves never in training",
           "elapsed_s": round(time.perf_counter() - t0, 1)}
    C.dump(LOFO, res)
    for k in fams:
        print(k, sel[k], {kk: (round(v, 4) if isinstance(v, float) else v) for kk, v in sup[k].items()
                          if kk != "coefficients"})
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scores").set_defaults(fn=cmd_scores)
    sub.add_parser("design").set_defaults(fn=cmd_design)
    sub.add_parser("lofo").set_defaults(fn=cmd_lofo)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
