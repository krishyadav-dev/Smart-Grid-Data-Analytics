"""Paper revision F3: shared paths and detector wrappers (no labels are read here).

Detectors expose what the E3 scoring code (:mod:`revision_e3_score`) expects: ``ids``, ``hh`` (the July-December
household score: data to 31 December), ``month(m)`` (the month's list inputs: ``primary``, ``tie``, ``eligible``,
``online_days``) and ``label``.

- :class:`NewScore`: one F3 score (``block``, ``peak``, ``frac``; :mod:`src.revision.theft_general`) from a store
  written by :func:`new_scores` (one array per score and monthly cut-off).
- :class:`Fusion`: the rank fusion of member detectors, fixed in the F3 pre-registration (``mean``: the mean of the
  members' ranks, :func:`ntl_step.rank_average`; ``max``: the largest member rank).  Household level: ranks of the
  members' household scores; month m: ranks of the members' month-m list scores.  No weight is learned.  A missing
  score ranks lowest.  Eligible in month m: online that month (the C1 rule), so every fused list ranks the same
  households.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.analytics import leakage as L  # noqa: E402
from src.revision import theft_general as G  # noqa: E402

F3 = ROOT / "results" / "revision" / "f3"
ROSTER = ROOT / "config" / "consumer_roster_v2.csv"
CUTOFFS = tuple(str(p.end_time.date()) for p in pd.period_range("2024-07", "2024-12", freq="M"))
MONTHS = tuple(range(7, 13))
FAMILIES_INJ4 = ("N1", "N2", "N3", "N4")
JOKAR_ATTACKS = ("h1", "h2", "h3", "h4", "h5", "h6")

# Data sets.  "dev" = the v2 development draw (Jokar h1-h6 thieves); "inj4" = injection 4 (E3, labels opened, now
# development data); "inj5" = the F3 sealed test.
SETS = {
    "dev": {"ami": ROOT / "results/layer3_v2/ntl/hes_archive/ami",
            "daily": ROOT / "results/layer3_v2/ntl/hes_archive/household_daily.parquet",
            "jokar": ROOT / "results/layer3_v2/ntl/jokar_test.npz",
            "c1": ROOT / "results/layer3_v2/ntl_4b/dev_scores.npz",
            "new": F3 / "dev" / "new_scores_dev.npz",
            "labels": ROOT / "results/year_2024_v2", "groups": JOKAR_ATTACKS},
    "inj4": {"ami": ROOT / "results/layer3_v2/ntl_inj4/hes_archive/ami",
             "daily": ROOT / "results/layer3_v2/ntl_inj4/hes_archive/household_daily.parquet",
             "jokar": ROOT / "results/layer3_v2/ntl_inj4/jokar_test_circular.npz",
             "c1": ROOT / "results/layer3_v2/ntl_inj4/c1_scores.npz",
             "new": F3 / "dev" / "new_scores_inj4.npz",
             "labels": ROOT / L.INJ4_SEALED_DIR, "groups": FAMILIES_INJ4},
    "inj5": {"ami": ROOT / "results/layer3_v2/ntl_inj5/hes_archive/ami",
             "daily": ROOT / "results/layer3_v2/ntl_inj5/hes_archive/household_daily.parquet",
             "jokar": ROOT / "results/layer3_v2/ntl_inj5/jokar_test_circular.npz",
             "c1": ROOT / "results/layer3_v2/ntl_inj5/c1_scores.npz",
             "new": ROOT / "results/layer3_v2/ntl_inj5/new_scores.npz",
             "labels": ROOT / L.INJ5_SEALED_DIR, "groups": None},
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --------------------------------------------------------------------------
# Engine step: the F3 scores of one data set (engine inputs only)
# --------------------------------------------------------------------------

def new_scores(ami_dir: Path, daily_path: Path, out_path: Path) -> dict:
    """The three F3 scores at every monthly cut-off (July-December) from a head-end archive; writes ``out_path``
    (``ids``, ``<score>__<month>``) and returns a run record."""
    from src.analytics import ntl_engine as N
    from src.analytics import ntl_step as S
    t0 = time.perf_counter()
    ids, days, H, M = G.hourly_from_ami(ami_dir)
    idx = N.read_roster_index(ROSTER)
    if sorted(ids) != sorted(idx.index):
        raise SystemExit("STOP: the archive households are not the roster's")
    daily = N.read_household_daily(daily_path)
    ser = G.Series(ids, days, H, M, daily, idx, S.same_source_mask(ids))
    del H, M
    arrays = {}
    for m, cut in zip(MONTHS, CUTOFFS):
        for k, v in G.scores_at(ser, cut).items():
            arrays[f"{k}__{m}"] = np.asarray(v, float)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_path, ids=np.array(ids, dtype="U12"), **arrays)
    return {"file": out_path.relative_to(ROOT).as_posix(), "sha256": sha256(out_path),
            "ami": Path(ami_dir).relative_to(ROOT).as_posix(), "daily": Path(daily_path).relative_to(ROOT).as_posix(),
            "daily_sha256": sha256(daily_path), "scores": list(G.SCORES), "cutoffs": list(CUTOFFS),
            "settings": {"block_hours": G.BLOCK_HOURS, "eps_share": G.EPS_SHARE, "eps_ratio": G.EPS_RATIO,
                         "frac_tau": G.FRAC_TAU, "frac_window_days": G.FRAC_WINDOW_DAYS,
                         "min_segment_days": S.MIN_SEGMENT_DAYS},
            "elapsed_s": round(time.perf_counter() - t0, 1)}


# --------------------------------------------------------------------------
# Detector wrappers
# --------------------------------------------------------------------------

class NewScore:
    def __init__(self, path: Path, kind: str, order, online: dict):
        z = np.load(path)
        ids = [str(x) for x in z["ids"]]
        pos = pd.Index(ids).get_indexer(list(order))
        if (pos < 0).any():
            raise SystemExit(f"STOP: {kind}: households differ")
        self.ids = list(order)
        self._m = {m: z[f"{kind}__{m}"][pos].astype(float) for m in MONTHS}
        self._on = online
        self.hh = self._m[12]
        self.label = f"F3 score {kind} (src/revision/theft_general.py)"

    def month(self, m: int) -> dict:
        return {"primary": self._m[m], "tie": np.zeros(len(self.ids)), "eligible": self._on[m] > 0,
                "online_days": self._on[m]}


def _ranks(v) -> np.ndarray:
    from scipy.stats import rankdata
    v = np.asarray(v, float)
    v = np.where(np.isnan(v), -np.inf, v)
    return rankdata(v, method="average") / len(v)


def fuse(scores, mode: str) -> np.ndarray:
    r = np.array([_ranks(s) for s in scores])
    if mode == "mean":
        return r.mean(axis=0)
    if mode == "max":
        return r.max(axis=0)
    raise ValueError(mode)


class Fusion:
    def __init__(self, members: dict, mode: str, online: dict, label: str = ""):
        self.members, self.mode, self._on = members, mode, online
        first = next(iter(members.values()))
        self.ids = first.ids
        if any(d.ids != self.ids for d in members.values()):
            raise SystemExit("STOP: fusion members differ in household order")
        self.hh = fuse([d.hh for d in members.values()], mode)
        self._m = {m: fuse([d.month(m)["primary"] for d in members.values()], mode) for m in MONTHS}
        self.label = label or f"rank fusion ({mode}) of {', '.join(members)}"

    def month(self, m: int) -> dict:
        return {"primary": self._m[m], "tie": np.zeros(len(self.ids)), "eligible": self._on[m] > 0,
                "online_days": self._on[m]}


def load_detectors(name: str, fusions: dict | None = None) -> dict:
    """Frozen detectors (Jokar update / static, circular fold; C1), the three F3 scores and the given fusions
    ({name: (mode, [member names])}) of one data set.  Reads engine outputs only."""
    import revision_e3_score as E
    s = SETS[name]
    ju = E.Jokar(s["jokar"], "update")
    dets = {"jokar_update": ju, "jokar_static": E.Jokar(s["jokar"], "static"), "c1": E.C1(s["c1"], ju.ids)}
    online = {m: dets["c1"].store[f"online__{m}"] for m in MONTHS}
    for k in G.SCORES:
        dets[k] = NewScore(s["new"], k, ju.ids, online)
    for fname, (mode, members) in (fusions or {}).items():
        dets[fname] = Fusion({m: dets[m] for m in members}, mode, online, f"{fname}: rank fusion ({mode}) of "
                                                                           f"{', '.join(members)}")
    return dets


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=float), encoding="utf-8")
