"""Paper revision F3: injection 5 families (src/data_source/theft_families_f3.py), the F3 scores
(src/revision/theft_general.py) and the sealing / scoring order."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.data_source import theft_families as F4
from src.data_source import theft_families_f3 as F5
from src.data_source import theft_injector as J
from src.revision import theft_general as G

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def _days(n=120, spd=96, seed=0):
    return np.random.default_rng(seed).uniform(0.05, 2.0, size=(n, spd))


# ---------------------------------------------------------------- families

def test_registries_untouched_and_new_names_disjoint():
    assert J.ATTACKS == ("h1", "h2", "h3", "h4", "h5", "h6")
    assert F4.FAMILIES == ("N1", "N2", "N3", "N4")
    assert F5.FAMILIES[:4] == F4.FAMILIES and F5.NEW_FAMILIES == ("N5", "N6")
    assert not set(F5.NEW_FAMILIES) & (set(J.ATTACKS) | set(F4.FAMILIES))
    for k in F4.FAMILIES:                                  # N1-N4 are E3's functions, unchanged
        assert F5.FAMILY_FUNCS[k] is F4.FAMILY_FUNCS[k]


def test_n5_is_a_floored_constant_offset():
    x = _days()
    r, p = F5.n5(x, np.random.default_rng(1))
    assert F5.OFFSET_LO <= p["offset_fraction"] <= F5.OFFSET_HI
    assert p["gamma_kw"] == pytest.approx(p["offset_fraction"] * x.mean())
    assert np.allclose(r, np.maximum(x - p["gamma_kw"], 0.0))
    assert p["gamma_kw"] < x.max() and (r <= x).all() and r.sum() < x.sum()
    assert F5.family_class("N5") == "energy-reducing"


def test_n5_differs_from_every_scaling_attack():
    """An offset is not a per-day or per-hour scaling (h1, h3, N1, N3, N4): the reported / true ratio varies within an
    hour of constant scale."""
    x = _days(5)
    r, _ = F5.n5(x, np.random.default_rng(2))
    ratio = r / x
    assert np.ptp(ratio.reshape(5, 24, 4), axis=2).max() > 0.01


def test_n6_moves_peak_energy_to_off_peak_and_keeps_the_day():
    x = _days(30)
    r, p = F5.n6(x, np.random.default_rng(3))
    pk, op = F5.peak_mask(96), F5.offpeak_mask(96)
    assert pk.sum() == 16 and op.sum() == 32 and not (pk & op).any()
    assert np.allclose(r.sum(axis=1), x.sum(axis=1))                   # energy unchanged (load-shifting)
    assert np.allclose(r[:, pk], (1 - p["shift_share"]) * x[:, pk])
    other = ~(pk | op)
    assert np.array_equal(r[:, other], x[:, other])
    assert (r[:, op] > x[:, op]).all()
    assert F5.SHIFT_LO <= p["shift_share"] <= F5.SHIFT_HI
    assert F5.family_class("N6") == "load-shifting"


def test_n6_is_not_h5_or_h6():
    x = _days(3)
    r, _ = F5.n6(x, np.random.default_rng(4))
    assert not np.allclose(r, J.h5(x)[0]) and not np.allclose(r, J.h6(x)[0])


def _fake_households(n=400, days=60, spd=96, seed=7):
    rng = np.random.default_rng(seed)
    prof = rng.uniform(0.2, 1.8, size=(5, spd))
    prof /= prof.mean(axis=1, keepdims=True)
    return SimpleNamespace(hh_id=np.array([f"hh_{i:05d}" for i in range(n)]),
                           days=pd.date_range("2024-01-01", periods=days, freq="D"),
                           mostly_zero=np.zeros(n, bool),
                           true_kwh=rng.uniform(2, 15, size=(n, days)).astype(np.float32),
                           profiles=prof, profile_id=rng.integers(0, 5, size=(n, days)),
                           offline=rng.random((n, days)) < 0.02, steps_per_day=spd)


def test_assign_families_f3_follows_the_e3_rules():
    hh = _fake_households()
    d = F5.assign_families(hh, 0.0853, np.random.default_rng(10), np.random.default_rng(11))
    t = d.theft
    assert t.thief.sum() == round(0.0853 * 400) == len(d.params)
    assert set(t.attack[t.thief]) <= set(F5.FAMILIES)
    # the pick draws are the same as E3's copy (same rng_pick, same order): same thieves, kinds from the larger set
    d4 = F4.assign_families(hh, 0.0853, np.random.default_rng(10), np.random.default_rng(11))
    assert np.array_equal(d.theft.thief_rows, d4.theft.thief_rows)
    for j, i in enumerate(t.thief_rows):
        a = t.onset_day[i]
        x = (hh.true_kwh[i].astype(float) / 24.0)[:, None] * hh.profiles[hh.profile_id[i]]
        on = ~hh.offline[i]
        assert np.allclose(t.reported_kw[j][:a][on[:a]], x[:a][on[:a]], rtol=1e-6)
        assert np.isnan(t.reported_kw[j][hh.offline[i]]).all()


def test_injection5_streams_are_new():
    import revision_f3_engines as EN
    from src.data_source import theft_reinjection as T
    assert EN.TAG not in EN.USED_STREAM_TAGS
    assert T.stream_names(EN.TAG) == ("theft.pick/v2_inj5", "theft.attack/v2_inj5")
    used = set()
    for p in (ROOT / "results").glob("layer3_v2/ntl_inj*/sealed.json"):
        if "ntl_inj5" not in p.as_posix():
            used |= set(json.loads(p.read_text(encoding="utf-8"))["streams"])
    assert not used & set(T.stream_names(EN.TAG))


# ---------------------------------------------------------------- scores

def test_score_module_reads_no_label():
    from src.analytics import leakage as L
    text = (ROOT / "src" / "revision" / "theft_general.py").read_text(encoding="utf-8")
    for f in L.LABEL_FILES:
        assert f not in text, f
    for m in L.LABEL_MODULES:
        assert not re.search(rf"^\s*(from\s+\S*\b{m}\b\s+import|import\s+\S*\b{m}\b|from\s+\S+\s+import\s+.*\b{m}\b)",
                             text, re.M), m


def test_block_shares_and_peak_ratio():
    H = np.ones((2, 3, 24))
    H[1, 2] = 0.0
    sh = G.block_shares(H)
    assert sh.shape == (2, 3, G.N_BLOCKS) and np.allclose(sh[0], 1 / G.N_BLOCKS)
    assert np.isnan(sh[1, 2]).all()
    M = np.full((2, 3), 0.5)
    assert np.allclose(G.peak_to_mean(H, M)[0], 0.5 / (24 / 96))


def _toy_series(attack, n=40, d=200, seed=0):
    """n households on two DTs with a common day pattern; household 0 attacked from day 120 by ``attack``."""
    rng = np.random.default_rng(seed)
    base = 0.2 + rng.uniform(0.5, 1.5, size=(n, 1, 24)) * (1 + 0.5 * np.sin(np.arange(24) / 24 * 2 * np.pi))
    H = base * rng.lognormal(0, 0.15, size=(n, d, 24))
    M = H.max(axis=2) / 4 * 1.3
    H, M = attack(H, M)
    ids = [f"hh_{i:05d}" for i in range(n)]
    days = pd.date_range("2024-01-01", periods=d, freq="D")
    daily = pd.DataFrame(H.sum(axis=2), index=ids, columns=days)
    dt = pd.Series(["a" if i % 2 else "b" for i in range(n)], index=ids)
    return G.Series(ids, days, H, M, daily, dt, None)


def test_block_score_finds_a_night_reduction():
    def night(H, M):
        H = H.copy()
        H[0, 120:, :6] *= 0.3
        return H, M
    s = G.score_block(_toy_series(night), 200)
    assert s.argmax() == 0


def test_peak_score_finds_clipping():
    def clip(H, M):
        M = M.copy()
        M[0, 120:] *= 0.5
        return H, M
    s = G.score_peak(_toy_series(clip), 200)
    assert s.argmax() == 0


def test_frac_score_finds_intermittent_days():
    def inter(H, M):
        H = H.copy()
        on = np.random.default_rng(1).random(80) < 0.4
        H[0, 120:][on] *= 0.3
        return H, M
    s = G.score_frac(_toy_series(inter), 200)
    assert s.argmax() == 0


def test_series_at_cutoff_equals_truncated_input():
    """A day's value uses that day only, so a cut-off on the full-year series equals a run on the truncated data."""
    ser = _toy_series(lambda H, M: (H, M))
    n = 150
    for f in (G.score_block, G.score_peak, G.score_frac):
        a = f(ser, n)
        ser_t = _toy_series(lambda H, M: (H, M))
        ser_t.y_block = [y[:, :n] for y in ser_t.y_block]
        ser_t.y_peak, ser_t.y_energy = ser_t.y_peak[:, :n], ser_t.y_energy[:, :n]
        assert np.allclose(a, f(ser_t, n), equal_nan=True)


def test_fusion_ranks():
    import revision_f3_common as C
    a, b = np.array([1.0, 2.0, 3.0]), np.array([3.0, np.nan, 1.0])
    assert np.allclose(C.fuse([a, b], "max"), [1.0, 2 / 3, 1.0])
    assert np.allclose(C.fuse([a, b], "mean"), [(1 / 3 + 1) / 2, (2 / 3 + 1 / 3) / 2, (1 + 2 / 3) / 2])


# ---------------------------------------------------------------- order and records

def test_injection5_is_drawn_only_after_the_preregistration_tag():
    import revision_f3_engines as EN
    rec = ROOT / "results" / "layer3_v2" / "ntl_inj5" / "sealed.json"
    if not rec.exists():
        pytest.skip("injection 5 not drawn yet")
    r = json.loads(rec.read_text(encoding="utf-8"))
    assert r["preregistration_commit"]
    assert r["streams"] == ["theft.pick/v2_inj5", "theft.attack/v2_inj5"]
    import subprocess
    tag = subprocess.run(["git", "rev-parse", "--short", f"{EN.CP1_TAG}^{{commit}}"], cwd=ROOT, capture_output=True,
                         text=True).stdout.strip()
    assert tag and r["preregistration_commit"] == tag


def test_injection5_is_sealed():
    import hashlib

    import pyarrow.parquet as pq

    from src.analytics import leakage as L
    rec_path = ROOT / L.INJ5_RECORD
    if not rec_path.exists():
        pytest.skip("injection 5 not drawn yet")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    base = ROOT / L.INJ5_DIR
    on_disk = {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}
    assert on_disk == set(rec["sha256"])
    for rel, h in rec["sha256"].items():
        assert hashlib.sha256((base / rel).read_bytes()).hexdigest() == h, rel
    for rel, cols in L.INJ5_ENGINE_FILES.items():
        assert tuple(pq.read_schema(ROOT / rel).names) == cols
    # revision_f2b_score.py: F2b (round 2 of F2) used injection 5 as its sealed base.  It reads the labels only in its
    # 'run' step, after writing results/revision/f2b/labels_opened.json (29 Dec 02:09 IST), which is after F3 scored
    # injection 5 once (741ded6, 28 Dec 19:55 IST); F2b's design scripts read the engine side only (with_truth=False).
    allowed = {"revision_f3_score.py", "revision_f3_engines.py", "leakage.py", "revision_f2b_score.py"}
    for p in [*sorted((ROOT / "src").rglob("*.py")), *sorted((ROOT / "scripts").glob("*.py"))]:
        if p.name in allowed:
            continue
        assert "v2_inj5/sealed" not in p.read_text(encoding="utf-8"), f"{p.name} names the sealed directory"


def test_scored_once_record_matches_the_results():
    f3 = ROOT / "results" / "revision" / "f3"
    if not (f3 / "test_results.json").exists():
        pytest.skip("injection 5 not scored yet")
    import revision_f3_common as C
    s = json.loads((f3 / "scored_once.json").read_text(encoding="utf-8"))
    # The record holds the sha256 of the file as the scorer wrote it on Windows (CRLF line endings); git stores and
    # checks it out with LF (.gitattributes eol=lf).  Compare the content with line endings normalised, so a checkout
    # that differs only in line endings passes and any other change fails.
    import hashlib
    lf = (f3 / "test_results.json").read_bytes().replace(b"\r\n", b"\n")
    assert s["test_results_sha256"] in {hashlib.sha256(lf).hexdigest(),
                                        hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest()}
    assert (ROOT / "results" / "layer3_v2" / "ntl_inj5" / "labels_opened.json").exists()


def test_rehearsal_reproduced_e3():
    p = ROOT / "results" / "revision" / "f3" / "rehearsal_inj4.json"
    if not p.exists():
        pytest.skip("rehearsal not run")
    assert json.loads(p.read_text(encoding="utf-8"))["reproduction_of_e3"]["passed"]


# ---------------------------------------------------------------- stress test part 2 (after the review)

def test_benign_schedule_shift_keeps_daily_energy_and_moves_the_share():
    import revision_f3_stress_shape as SS
    rng = np.random.default_rng(3)
    H = rng.uniform(0.1, 1.0, size=(50, 24))
    H[7] = np.nan
    out = SS.schedule_shift(H, onset=20, src=22, dst=8, delta=0.5)
    assert np.array_equal(out[:20], H[:20], equal_nan=True)                     # nothing before the onset
    assert np.isnan(out[7]).all()                                 # a missing day stays missing
    np.testing.assert_allclose(np.nansum(out, axis=1), np.nansum(H, axis=1))
    s, d = SS.hour_window(22, 4), SS.hour_window(8, 4)
    assert s[22] and s[23] and s[0] and s[1] and s.sum() == 4     # wraps past midnight
    np.testing.assert_allclose(out[20:, s], 0.5 * H[20:, s])
    assert (out[20:, d] > H[20:, d]).all()


def test_benign_draw_windows_never_overlap_and_streams_are_new():
    import revision_f3_stress as ST
    import revision_f3_stress_shape as SS
    bd = SS.benign_draw(np.random.default_rng(0), np.arange(5000), 300)
    assert sorted(bd["order"].tolist()) == list(range(5000))
    for s0, d0 in zip(bd["src"], bd["dst"]):
        assert not (SS.hour_window(int(s0), SS.WIN_H) & SS.hour_window(int(d0), SS.WIN_H)).any()
    assert bd["onset"].min() >= 0 and bd["onset"].max() < 300
    assert SS.STREAM_BENIGN not in (ST.STREAM, "revision.f3.inj5.boot", "revision.f3.inj4.boot")
