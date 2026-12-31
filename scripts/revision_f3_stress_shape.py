"""Paper revision F3, stress test part 2 (guardrail G11).  Development data only.  Added AFTER the sealed
injection 5 results, in response to the independent review: descriptive, changes no design element and no
sealed result.

The first stress test (``scripts/revision_f3_stress.py``, ``stress_g11.json``) did not reach a breaking point for
two sweeps.  Sweep (e) put independent lognormal noise on every household-day-hour; that noise is stationary in time,
so the step scan behind ``block`` does not see it.  The assumption that ``block`` and ``peak`` really rest on is that
an honest household's within-day shape has no *lasting* change against its DT peers.  This script sweeps lasting
benign changes in honest households (they stay negatives) next to the same synthetic attacks as the first test, and
extends sweep (a) to windows shorter than 2 h and windows that straddle the 4-h block edges.

Set-up as in ``revision_f3_stress.py``: v2 development draw, the same 200 synthetic thieves (stream
``revision.f3.g11``, same onsets), AP at 31 December against the honest households (the draw's real thieves left
out).  Benign changers are honest households other than the 200; they are drawn from the new stream
``revision.f3.g11.shape`` in one random order, so a larger share q contains every household of a smaller one.
Each changer gets its own onset day (uniform 0-300, as the attacks) and its own windows.

(a2) window attack (alpha ~ U(0.1, 0.8)) of length 1 h starting at 1, 5, 9, 13, 17, 21 (inside one block), and of
     length 2 h and 3 h starting at 3, 7, 11, 15, 19, 23 (1 h and 2 h on each side of a block edge): ``block``.
(f)  benign schedule shift on a share q = 0.2 [our choice] of the honest households: from the onset, a share delta of
     the energy in a 4-h source window (start hour uniform 0-23, not aligned to the blocks) is moved, spread evenly,
     into a non-overlapping 4-h destination window (daily energy unchanged; e.g. a changed routine or a timer).
     delta = 0, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9; attack = sweep (b)'s night window at alpha ~ U(0.1, 0.8): ``block``.
(g)  the same schedule shift at delta = 0.5 with q = 0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8: ``block``.
(h)  benign lasting peak reduction on a share q = 0.2 [our choice]: from the onset each day is capped at c_b times
     that day's largest 15-min value (e.g. a high-power appliance no longer used); c_b = 1.0 (none), 0.95, 0.9, 0.8,
     0.7, 0.6, 0.4; attack = sweep (c)'s clipping at c = 0.6: ``peak``.
(i)  the same peak reduction at c_b = 0.6 with q as in (g): ``peak``.

Breaking point: as in the first test, the first sweep value (listed order) with AP < 2 x prevalence [our choice].
For each benign run the share of benign changers ranked above the 99th percentile of the unchanged honest households
is also written (``benign_above_p99``).  Writes ``results/revision/f3/stress_g11_shape.json``.  Heavy (loads the
15-min archive): run through the revision queue::

    python scripts/revision_heavy.py --label f3-stress-shape -- python scripts/revision_f3_stress_shape.py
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
import revision_f3_stress as ST  # noqa: E402
from src.revision import theft_general as G  # noqa: E402

OUT = C.F3 / "stress_g11_shape.json"
STREAM_BENIGN = "revision.f3.g11.shape"       # new stream, used nowhere before
WIN_H = 4                                     # [our choice] benign source and destination window length (h)
Q_FIXED = 0.2                                 # [our choice] share of honest households with a benign change in (f), (h)
DELTA_FIXED = 0.5                             # [our choice] schedule-shift share in (g)
CB_FIXED = 0.6                                # [our choice] benign cap in (i)
ATTACK_CLIP_C = 0.6                           # sweep (c) value used as the attack in (h), (i)
Q_GRID = (0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8)
DELTA_GRID = (0.0, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9)
CB_GRID = (1.0, 0.95, 0.9, 0.8, 0.7, 0.6, 0.4)


def hour_window(start: int, length: int) -> np.ndarray:
    return ((np.arange(24) - start) % 24) < length


def benign_draw(rng, candidates: np.ndarray, onset_max: int) -> dict:
    """One random order of the candidate honest households with, per household, an onset day and a source and a
    non-overlapping destination window start (hours, the windows may wrap past midnight)."""
    order = rng.permutation(candidates)
    n = len(order)
    onset = rng.integers(0, onset_max, size=n)
    src = rng.integers(0, 24, size=n)
    # destination start in [src + WIN_H, src + 24 - WIN_H] mod 24, so the two windows never overlap
    dst = (src + WIN_H + rng.integers(0, 24 - 2 * WIN_H + 1, size=n)) % 24
    return {"order": order, "onset": onset, "src": src, "dst": dst}


def schedule_shift(H: np.ndarray, onset: int, src: int, dst: int, delta: float) -> np.ndarray:
    """Hourly energy (days, 24) of one household with a share delta of the source window moved into the destination
    window from ``onset`` on; daily energy unchanged (NaN days stay NaN)."""
    out = H.copy()
    s, d = hour_window(src, WIN_H), hour_window(dst, WIN_H)
    moved = delta * out[onset:, s]
    out[onset:, s] -= moved
    out[onset:, d] += moved.sum(axis=1, keepdims=True) / WIN_H
    return out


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
    # the same 200 synthetic thieves and onsets as revision_f3_stress.py (same stream, same calls in the same order)
    rng = config.rng(ST.STREAM)
    syn = np.sort(rng.choice(np.flatnonzero(honest), size=ST.N_SYN, replace=False))
    onset = rng.integers(0, ST.ONSET_MAX, size=ST.N_SYN)
    neg = honest.copy()
    neg[syn] = False
    y = np.zeros(len(ids))
    y[syn] = 1
    keep = neg.copy()
    keep[syn] = True
    prev = ST.N_SYN / keep.sum()
    bd = benign_draw(config.rng(STREAM_BENIGN), np.flatnonzero(neg), ST.ONSET_MAX)
    idx = N.read_roster_index(C.ROSTER)
    excl = S.same_source_mask(ids)
    H0, M0 = ST._hourly(X)
    X_syn = X[syn].astype(float)
    n_cut = int(np.searchsorted(days, pd.Timestamp(C.CUTOFFS[-1]), side="right"))

    def run(attack, score: str, seed_name: str, q: float = 0.0, benign: str = "", level: float = 0.0) -> dict:
        r = config.rng(f"{ST.STREAM}/{seed_name}")
        H, M = H0.copy(), M0.copy()
        for j, (row, a) in enumerate(zip(syn, onset)):
            x = X_syn[j].copy()
            x[a:] = attack(x[a:], r)
            H[row], M[row] = ST._hourly(x)
        nb = int(round(q * len(bd["order"])))
        brows = bd["order"][:nb]
        for k, row in enumerate(brows):
            if benign == "shift":
                H[row] = schedule_shift(H0[row], int(bd["onset"][k]), int(bd["src"][k]), int(bd["dst"][k]), level)
            elif benign == "cap":
                x = X[row].astype(float)
                a = int(bd["onset"][k])
                x[a:] = ST.attack_clip(x[a:], None, level)
                H[row], M[row] = ST._hourly(x)
        daily = pd.DataFrame(H.sum(axis=2), index=ids, columns=days)
        ser = G.Series(ids, days, H, M, daily, idx, excl)
        sc = G.SCORE_FUNCS[score](ser, n_cut)
        k = keep & ~np.isnan(sc)
        out = {"ap": float(V.weighted_pr(y[k], sc[k], np.ones(int(k.sum())))[0][0]), "n_benign": nb}
        if nb:
            unchanged = neg.copy()
            unchanged[brows] = False
            p99 = np.nanpercentile(sc[unchanged], 99)
            out["benign_above_p99"] = float(np.nanmean(sc[brows] > p99))
            out["thieves_above_p99"] = float(np.nanmean(sc[syn] > p99))
        return out

    night = lambda x, r: ST.attack_window(x, r, 22, 8)            # noqa: E731
    clip = lambda x, r: ST.attack_clip(x, r, ATTACK_CLIP_C)       # noqa: E731
    res = {"label": "F3 stress test part 2 (G11) on the v2 development draw: lasting benign shape changes in honest "
                    "households and short or block-straddling attack windows; development data only; added after "
                    "the sealed injection 5 results in response to the review (descriptive)",
           "synthetic_thieves": ST.N_SYN, "attack_stream": ST.STREAM, "benign_stream": STREAM_BENIGN,
           "honest_candidates_for_benign_change": int(len(bd["order"])), "prevalence": prev,
           "breaking_rule": "first sweep value with AP < 2 x prevalence [our choice]",
           "assumptions_our_choice": {"benign_window_h": WIN_H, "q_fixed": Q_FIXED, "delta_fixed": DELTA_FIXED,
                                      "cap_fixed": CB_FIXED, "attack_clip_c": ATTACK_CLIP_C},
           "sweeps": {}}

    def log(name, v, o):
        print(name, v, {k: round(x, 4) if isinstance(x, float) else x for k, x in o.items()},
              round(time.perf_counter() - t0), "s", flush=True)

    grid = {}
    cells = [(st, 1) for st in (1, 5, 9, 13, 17, 21)] + [(st, L) for L in (2, 3) for st in (3, 7, 11, 15, 19, 23)]
    for st, L in (cells[:1] if smoke else cells):
        o = run(lambda x, r, s0=st, LL=L: ST.attack_window(x, r, s0, LL), "block", seed_name=f"a2/{st}/{L}")
        grid[f"{st}+{L}h"] = o["ap"]
        log("a2", f"{st}+{L}h", o)
    res["sweeps"]["a2_short_and_straddling_windows"] = {
        "score": "block", "ap": grid, "below_2x_prevalence": [k for k, v in grid.items() if v < 2 * prev]}

    def sweep(name, values, score, attack, benign, fixed_q=None, fixed_level=None):
        rows = {}
        for v in (values[:1] if smoke else values):
            q = fixed_q if fixed_q is not None else v
            level = fixed_level if fixed_level is not None else v
            o = run(attack, score, seed_name=f"{name}/{v}", q=q, benign=benign, level=level)
            rows[str(v)] = o
            log(name, v, o)
        brk = next((v for v, o in rows.items() if o["ap"] < 2 * prev), None)
        res["sweeps"][name] = {"score": score, "runs": rows, "ap": {v: o["ap"] for v, o in rows.items()},
                               "breaking_point": brk}

    sweep("f_shift_delta_at_q0.2", DELTA_GRID, "block", night, "shift", fixed_q=Q_FIXED)
    sweep("g_shift_q_at_delta0.5", Q_GRID, "block", night, "shift", fixed_level=DELTA_FIXED)
    sweep("h_peak_cap_at_q0.2", CB_GRID, "peak", clip, "cap", fixed_q=Q_FIXED)
    sweep("i_peak_q_at_cap0.6", Q_GRID, "peak", clip, "cap", fixed_level=CB_FIXED)
    if smoke:
        print("smoke run: nothing written")
        return 0
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    C.dump(OUT, res)
    return 0


if __name__ == "__main__":
    sys.exit(main(smoke="--smoke" in sys.argv[1:]))
