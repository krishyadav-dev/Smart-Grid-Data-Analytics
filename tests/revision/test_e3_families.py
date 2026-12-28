"""Paper revision E3: the theft-family registry N1-N4 (src/data_source/theft_families.py)."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.data_source import theft_families as F
from src.data_source import theft_injector as J


def _days(n=120, spd=96, seed=0):
    rng = np.random.default_rng(seed)
    return rng.uniform(0.05, 2.0, size=(n, spd))


def test_jokar_registry_untouched():
    assert J.ATTACKS == ("h1", "h2", "h3", "h4", "h5", "h6")
    assert not set(F.FAMILIES) & set(J.ATTACKS)
    with pytest.raises(ValueError):
        J.attack_class("N1")


@pytest.mark.parametrize("kind", F.FAMILIES)
def test_every_family_reduces_energy_and_never_over_reports(kind):
    x = _days()
    r, _ = F.apply_family(kind, x, np.random.default_rng(1))
    assert r.shape == x.shape
    assert (r <= x + 1e-12).all()
    assert r.sum() < x.sum()
    assert F.family_class(kind) == "energy-reducing"


def test_n1_ramp_grows_then_holds():
    x = np.ones((200, 96))
    r, p = F.n1(x, np.random.default_rng(2))
    share = 1.0 - r[:, 0]
    assert F.RAMP_SHARE_LO <= p["s_max"] <= F.RAMP_SHARE_HI
    assert F.RAMP_DAYS_LO <= p["ramp_days"] <= F.RAMP_DAYS_HI
    assert np.all(np.diff(share) >= -1e-12)
    assert share[0] == pytest.approx(p["s_max"] / p["ramp_days"])
    assert np.allclose(share[p["ramp_days"] - 1:], p["s_max"])


def test_n2_clips_at_fraction_of_daily_max():
    x = _days(10)
    r, p = F.n2(x, np.random.default_rng(3))
    beta = p["clip_fraction"] * x.max(axis=1)
    assert np.allclose(r.max(axis=1), beta)
    below = x <= beta[:, None]
    assert np.array_equal(r[below], x[below])


def test_n3_on_days_are_h1_off_days_true():
    x = _days(2000)
    r, p = F.n3(x, np.random.default_rng(4))
    ratio = r[:, 0] / x[:, 0]
    on = ~np.isclose(ratio, 1.0)
    assert np.allclose(r[~on], x[~on])
    assert ((ratio[on] >= F.ALPHA_LO) & (ratio[on] <= F.ALPHA_HI)).all()
    assert np.allclose(r[on] / x[on], ratio[on][:, None])         # one alpha per ON day
    assert F.ON_SHARE_LO <= p["on_share"] <= F.ON_SHARE_HI
    assert abs(on.mean() - p["on_share"]) < 0.05 and p["on_days"] == on.sum()


def test_n4_changes_only_night_hours():
    m = F.night_mask(96)
    assert m.sum() == 32                                          # 8 hours x 4 samples
    assert m[:24].all() and m[88:].all() and not m[24:88].any()     # 00:00-06:00 and 22:00-24:00
    x = _days(50)
    r, _ = F.n4(x, np.random.default_rng(5))
    assert np.array_equal(r[:, ~m], x[:, ~m])
    ratio = r[:, m] / x[:, m]
    assert np.allclose(ratio, ratio[:, :1])
    assert ((ratio >= F.ALPHA_LO) & (ratio <= F.ALPHA_HI)).all()
    assert F.night_mask(24).sum() == 8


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


def test_assign_families_rules():
    hh = _fake_households()
    d = F.assign_families(hh, 0.0853, np.random.default_rng(10), np.random.default_rng(11))
    t = d.theft
    assert t.thief.sum() == round(0.0853 * 400) == len(d.params)
    assert set(t.attack[t.thief]) <= set(F.FAMILIES) and set(t.attack[~t.thief]) == {""}
    assert (t.onset_day[~t.thief] == -1).all() and (t.onset_day[t.thief] >= 0).all()
    assert list(d.params.household) == list(hh.hh_id[t.thief_rows])
    assert list(d.params.family) == list(t.attack[t.thief_rows])
    # reported equals true before the onset and is NaN on offline days
    for j, i in enumerate(t.thief_rows):
        a = t.onset_day[i]
        x = (hh.true_kwh[i].astype(float) / 24.0)[:, None] * hh.profiles[hh.profile_id[i]]
        on = ~hh.offline[i]
        assert np.allclose(t.reported_kw[j][:a][on[:a]], x[:a][on[:a]], rtol=1e-6)
        assert np.isnan(t.reported_kw[j][hh.offline[i]]).all()
        assert (t.would_have_reported_kwh[j] <= x.sum(axis=1) * 0.25 + 1e-4).all()
    # deterministic
    d2 = F.assign_families(hh, 0.0853, np.random.default_rng(10), np.random.default_rng(11))
    assert np.array_equal(d2.theft.reported_kw, t.reported_kw, equal_nan=True)


def test_injection4_is_sealed_and_unchanged():
    """Injection 4's label files sit in the sealed directory with the SHA-256 recorded at the draw; the engine-facing
    files carry no label column; no script or engine module other than the E3 evaluator names the sealed directory."""
    import hashlib
    import json
    from pathlib import Path

    import pyarrow.parquet as pq

    from src.analytics import leakage as L
    root = Path(__file__).resolve().parents[2]
    rec_path = root / L.INJ4_RECORD
    if not rec_path.exists():
        pytest.skip("injection 4 not drawn yet")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    base = root / L.INJ4_DIR
    on_disk = {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}
    assert on_disk == set(rec["sha256"]), "files added to or removed from injection 4 since the draw"
    for rel, h in rec["sha256"].items():
        assert hashlib.sha256((base / rel).read_bytes()).hexdigest() == h, rel
    for rel, cols in L.INJ4_ENGINE_FILES.items():
        assert tuple(pq.read_schema(root / rel).names) == cols
    for p in (base / "ami").glob("*.parquet"):
        names = pq.read_schema(p).names
        assert names[0] == "timestamp" and all(n.startswith("hh_") for n in names[1:])
    allowed = {"revision_e3_score.py", "revision_e3_inject.py"}          # the evaluator step and the writer
    for p in [*sorted((root / "src" / "analytics").glob("*.py")), *sorted((root / "scripts").glob("*.py"))]:
        if p.name in allowed or p.name == "leakage.py":
            continue
        assert "v2_inj4/sealed" not in p.read_text(encoding="utf-8"), f"{p.name} names the sealed directory"


def test_e3_scoring_code_reproduced_stage5_before_opening():
    """The E3 scoring code, rehearsed on the v2 development draw, reproduced the committed Stage 5 numbers."""
    import json
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "results" / "revision" / "e3" / "rehearsal_dev.json"
    if not p.exists():
        pytest.skip("rehearsal not run")
    r = json.loads(p.read_text(encoding="utf-8"))["reproduction_checks"]
    assert r["passed"] and r["jokar_circular_update_all_six_ap"]["equal_1e-9"]
    assert abs(r["balance_bottom_up_year_mwh"]["this_code"] - 171.8966587612418) < 1e-6


def test_e3_headline_numbers_are_copies_of_the_scored_file():
    """results.json only copies values from test_results.json (scored once); the opening record exists."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    e3 = root / "results" / "revision" / "e3"
    if not (e3 / "test_results.json").exists():
        pytest.skip("injection 4 not scored yet")
    assert (root / "results" / "layer3_v2" / "ntl_inj4" / "labels_opened.json").exists()
    t = json.loads((e3 / "test_results.json").read_text(encoding="utf-8"))
    h = json.loads((e3 / "results.json").read_text(encoding="utf-8"))
    assert h["thieves_per_family"]["value"] == t["thieves_per_family"]
    assert sum(t["thieves_per_family"].values()) == 497
    for name, d in t["detectors"].items():
        assert h["detectors"][name]["macro_average_precision"]["value"] == d["macro"]["average_precision"]
        for k in F.FAMILIES:
            assert h["detectors"][name]["per_family"][k]["average_precision"] == d["per_family"][k]["average_precision"]
    assert h["balance"]["year"]["truth_mwh"] == t["balance"]["annual_mwh"]["year"]["true_theft_all_thieves_mwh"]


def test_e3_static_intervals_are_descriptive_and_match_the_record():
    """The after-results static intervals keep test_results.json's point values and are labelled descriptive."""
    import json
    from pathlib import Path
    e3 = Path(__file__).resolve().parents[2] / "results" / "revision" / "e3"
    if not (e3 / "static_ci_descriptive.json").exists():
        pytest.skip("static intervals not computed")
    t = json.loads((e3 / "test_results.json").read_text(encoding="utf-8"))["detectors"]["jokar_static"]
    s = json.loads((e3 / "static_ci_descriptive.json").read_text(encoding="utf-8"))
    assert s["label"].startswith("after results, descriptive")
    assert "ci95" not in t                     # the result of record stays as scored
    st = s["jokar_static"]
    assert st["macro"]["average_precision"] == t["macro"]["average_precision"]
    for k in F.FAMILIES:
        lo, hi = st["ci95"]["per_family_average_precision"][k]
        assert st["per_family_average_precision"][k] == t["per_family"][k]["average_precision"]
        assert lo <= t["per_family"][k]["average_precision"] <= hi
        assert st["above_chance_rule"][k]["above_chance"] == (lo > t["per_family"][k]["prevalence"])
