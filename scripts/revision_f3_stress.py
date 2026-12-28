"""Paper revision F3, stress test (guardrail G11; pre-registration section 5).  Development data only.

The F3 scores rely on two modelling assumptions: an honest household's within-day shape is stable against its DT
peers (``block``, ``peak``), and the window and depth of the E3 attack families.  Synthetic attacks are applied in
memory to 200 honest households of the v2 development draw (stream ``revision.f3.g11``; onset uniform over days
0-300) and the AP of the aimed-at score at 31 December is computed against the remaining honest households (the
draw's real thieves are left out).  Sweeps:

(a) window-limited scaling (alpha ~ U(0.1, 0.8) per day), start 0, 4, 8, 12, 16, 20, 22 h x length 2, 4, 8 h: block;
(b) the 22:00-06:00 window at fixed alpha 0.1 ... 0.95: block;
(c) clipping at fixed c 0.2 ... 0.95: peak;
(d) intermittent days (alpha ~ U(0.1, 0.8) on ON days) at fixed ON share 0.05 ... 0.9: frac;
(e) day-to-day hourly shape noise on every household (lognormal sigma 0 ... 0.8) with (b)'s window at
    alpha ~ U(0.1, 0.8): block.

Breaking point [our choice]: the first sweep value (in the listed order) at which AP < 2 x prevalence.  Writes
``results/revision/f3/stress_g11.json``.  Heavy (loads the 15-min archive): run through the revision queue::

    python scripts/revision_heavy.py --label f3-stress -- python scripts/revision_f3_stress.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f3_common as C  # noqa: E402
from src.revision import theft_general as G  # noqa: E402

OUT = C.F3 / "stress_g11.json"
STREAM = "revision.f3.g11"
N_SYN = 200
ONSET_MAX = 300
ALPHA_LO, ALPHA_HI = 0.1, 0.8


def _hourly(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    bad = np.isnan(x).any(axis=-1)
    h = x.reshape(*x.shape[:-1], 24, 4).sum(axis=-1)
    m = x.max(axis=-1)
    h[bad] = np.nan
    m[bad] = np.nan
    return h, m


def window_mask(start: int, length: int) -> np.ndarray:
    hour = np.arange(96) // 4
    return ((hour - start) % 24) < length


def attack_window(x, rng, start, length, alpha=None):
    a = rng.uniform(ALPHA_LO, ALPHA_HI, size=(len(x), 1)) if alpha is None else np.full((len(x), 1), alpha)
    return np.where(window_mask(start, length)[None, :], a * x, x)


def attack_clip(x, rng, c):
    return np.minimum(x, c * np.nanmax(x, axis=1, keepdims=True))


def attack_intermittent(x, rng, pi):
    on = rng.random(len(x)) < pi
    a = rng.uniform(ALPHA_LO, ALPHA_HI, size=len(x))
    return np.where(on, a, 1.0)[:, None] * x


def main(smoke: bool = False) -> int:
    from src.analytics import evaluate as V
    from src.analytics import ntl_detector as D
    from src.analytics import ntl_engine as N
    from src.analytics import ntl_step as S
    from src.data_source import config
    t0 = time.perf_counter()
    s = C.SETS["dev"]
    ids, days, X = D.ami_vectors(s["ami"], 96)
    labels = V.load_household_labels(s["labels"]).reindex(ids)
    honest = ~labels.thief.astype(bool).to_numpy()
    rng = config.rng(STREAM)
    syn = np.sort(rng.choice(np.flatnonzero(honest), size=N_SYN, replace=False))
    onset = rng.integers(0, ONSET_MAX, size=N_SYN)
    neg = honest.copy()
    neg[syn] = False
    y = np.zeros(len(ids))
    y[syn] = 1
    keep = neg.copy()
    keep[syn] = True
    prev = N_SYN / keep.sum()
    idx = N.read_roster_index(C.ROSTER)
    excl = S.same_source_mask(ids)
    H0, M0 = _hourly(X)
    X_syn = X[syn].astype(float)
    del X
    n_cut = int(np.searchsorted(days, pd.Timestamp(C.CUTOFFS[-1]), side="right"))

    def run(attack, score: str, noise_sigma: float = 0.0, seed_name: str = "") -> float:
        r = config.rng(f"{STREAM}/{seed_name}")
        H, M = H0.copy(), M0.copy()
        for j, (row, a) in enumerate(zip(syn, onset)):
            x = X_syn[j].copy()
            x[a:] = attack(x[a:], r)
            H[row], M[row] = _hourly(x)
        if noise_sigma > 0:
            H = H * r.lognormal(0.0, noise_sigma, size=H.shape)
        daily = pd.DataFrame(H.sum(axis=2), index=ids, columns=days)
        ser = G.Series(ids, days, H, M, daily, idx, excl)
        sc = G.SCORE_FUNCS[score](ser, n_cut)
        k = keep & ~np.isnan(sc)
        return float(V.weighted_pr(y[k], sc[k], np.ones(int(k.sum())))[0][0])

    res = {"label": "F3 stress test (G11) on the v2 development draw: synthetic attacks on honest households, "
                    "in memory; development data only", "synthetic_thieves": N_SYN, "stream": STREAM,
           "prevalence": prev, "breaking_rule": "first sweep value with AP < 2 x prevalence [our choice]",
           "sweeps": {}}

    def sweep(name, values, make, score, noise=None):
        rows = {}
        for v in values:
            if noise is None:
                rows[str(v)] = run(make(v), score, seed_name=f"{name}/{v}")
            else:
                rows[str(v)] = run(make(None), score, noise_sigma=v, seed_name=f"{name}/{v}")
            print(name, v, round(rows[str(v)], 4), round(time.perf_counter() - t0), "s", flush=True)
        brk = next((v for v in rows if rows[v] < 2 * prev), None)
        res["sweeps"][name] = {"score": score, "ap": rows, "breaking_point": brk}

    grid = {}
    for start in ((22,) if smoke else (0, 4, 8, 12, 16, 20, 22)):
        for length in ((8,) if smoke else (2, 4, 8)):
            grid[f"{start}+{length}h"] = run(lambda x, r, s0=start, L=length: attack_window(x, r, s0, L), "block",
                                             seed_name=f"a/{start}/{length}")
            print("a", start, length, round(grid[f"{start}+{length}h"], 4), round(time.perf_counter() - t0), "s",
                  flush=True)
    res["sweeps"]["a_window_position_length"] = {"score": "block", "ap": grid,
                                                 "below_2x_prevalence": [k for k, v in grid.items() if v < 2 * prev]}
    if smoke:
        sweep("c_clip_fraction", (0.4,), lambda c: (lambda x, r: attack_clip(x, r, c)), "peak")
        sweep("d_on_share", (0.5,), lambda p: (lambda x, r: attack_intermittent(x, r, p)), "frac")
        sweep("e_shape_noise_sigma", (0.4,), lambda _: (lambda x, r: attack_window(x, r, 22, 8)), "block", noise=True)
        print("smoke run: nothing written")
        return 0
    sweep("b_night_depth_alpha", (0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95),
          lambda a: (lambda x, r: attack_window(x, r, 22, 8, a)), "block")
    sweep("c_clip_fraction", (0.2, 0.4, 0.6, 0.7, 0.8, 0.9, 0.95), lambda c: (lambda x, r: attack_clip(x, r, c)), "peak")
    sweep("d_on_share", (0.9, 0.7, 0.5, 0.3, 0.2, 0.1, 0.05),
          lambda p: (lambda x, r: attack_intermittent(x, r, p)), "frac")
    sweep("e_shape_noise_sigma", (0.0, 0.1, 0.2, 0.4, 0.8), lambda _: (lambda x, r: attack_window(x, r, 22, 8)),
          "block", noise=True)
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    C.dump(OUT, res)
    return 0


if __name__ == "__main__":
    sys.exit(main(smoke="--smoke" in sys.argv[1:]))
