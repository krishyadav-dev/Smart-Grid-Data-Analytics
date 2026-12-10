"""Phase 3 LV outage location engine (src/analytics/lv_outage.py) and its evaluator (evaluate.lv_*)."""

from __future__ import annotations

import io
import tokenize
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics import evaluate as EV
from src.analytics import lv_outage as LO
from src.data_source import lv_overlay as LV

ENGINE = Path(LO.__file__)


def _toy():
    """dt_x: incomer I1 (circuits C1, C2: 9 meters each, phases a/b/c x 3); dt_y: incomer J1 (circuit D1: 6)."""
    dev = pd.DataFrame([
        {"device": "dt_x/P1/S1", "kind": "incomer", "dt": "dt_x", "pillar": "dt_x/P1", "pillar_type": "B-1",
         "incomer": "dt_x/P1/S1", "rating_a": 400, "incomer_a": 400, "pair": None},
        {"device": "dt_x/P1/S1/C1", "kind": "circuit", "dt": "dt_x", "pillar": "dt_x/P1", "pillar_type": "B-1",
         "incomer": "dt_x/P1/S1", "rating_a": 250, "incomer_a": 400, "pair": "250/400"},
        {"device": "dt_x/P1/S1/C2", "kind": "circuit", "dt": "dt_x", "pillar": "dt_x/P1", "pillar_type": "B-1",
         "incomer": "dt_x/P1/S1", "rating_a": 250, "incomer_a": 400, "pair": "250/400"},
        {"device": "dt_y/P1/S1", "kind": "incomer", "dt": "dt_y", "pillar": "dt_y/P1", "pillar_type": "C-1",
         "incomer": "dt_y/P1/S1", "rating_a": 250, "incomer_a": 250, "pair": None},
        {"device": "dt_y/P1/S1/C1", "kind": "circuit", "dt": "dt_y", "pillar": "dt_y/P1", "pillar_type": "C-1",
         "incomer": "dt_y/P1/S1", "rating_a": 100, "incomer_a": 250, "pair": "100/250"},
    ])
    circ = ["dt_x/P1/S1/C1"] * 9 + ["dt_x/P1/S1/C2"] * 9 + ["dt_y/P1/S1/C1"] * 6
    phase = list("aaabbbccc") * 2 + list("aabbcc")
    dt = ["dt_x"] * 18 + ["dt_y"] * 6
    inc = ["dt_x/P1/S1"] * 18 + ["dt_y/P1/S1"] * 6
    truth = pd.DataFrame({"row": range(24), "household": [f"h{i}" for i in range(24)],
                          "meter_id": [f"c{i:05d}" for i in range(24)], "dt": dt, "circuit": circ,
                          "incomer": inc, "phase": phase})
    gis = truth[["meter_id", "row", "dt", "circuit", "incomer"]].copy()
    return LV.Topology(dev, truth), gis


@pytest.fixture()
def toy():
    topo, gis = _toy()
    return topo, gis, LO.Grid.from_tables(gis, topo.devices)


P = LO.LocParams(window_s=60, theta_full=0.8, theta_part=0.2, n_min=2)
ALL = np.ones(24, bool)


def test_full_and_partial_circuit(toy):
    _, _, g = toy
    ops = LO.locate(np.arange(9), set(), ALL, g, P)
    assert [(o.level, o.device, o.partial) for o in ops] == [("circuit", "dt_x/P1/S1/C1", False)]
    ops = LO.locate(np.array([3, 4, 5]), set(), ALL, g, P)                 # phase b of C1
    assert [(o.level, o.device, o.partial) for o in ops] == [("circuit", "dt_x/P1/S1/C1", True)]
    assert list(ops[0].dark) == [3, 4, 5]


def test_incomer_dt_feeder(toy):
    _, _, g = toy
    assert [o.level for o in LO.locate(np.arange(18), set(), ALL, g, P)] == ["dt"]          # all of dt_x
    ops = LO.locate(np.array([0, 1, 2, 9, 10, 11]), set(), ALL, g, P)                     # phase a of the incomer
    assert [(o.level, o.partial) for o in ops] == [("incomer", True)]
    assert [o.level for o in LO.locate(np.array([0]), {"dt_x"}, ALL, g, P)] == ["dt"]      # DT meter Last Gasp
    assert [o.level for o in LO.locate(np.array([], int), {"dt_x", "dt_y"}, ALL, g, P)] == ["feeder"]


def test_spill_and_unknown(toy):
    _, _, g = toy
    ops = LO.locate(np.r_[np.arange(9), 12], set(), ALL, g, P)              # one stray meter in C2 (GIS error)
    assert [(o.device, o.partial) for o in ops] == [("dt_x/P1/S1/C1", False)]
    known = ALL.copy()
    known[[6, 7, 8]] = False                                               # offline that day: unknown
    ops = LO.locate(np.arange(6), set(), known, g, P)
    assert [(o.device, o.partial) for o in ops] == [("dt_x/P1/S1/C1", False)]


def test_groups_expand_partial(toy):
    _, _, g = toy
    learned = {0: [np.array([3, 4, 5])]}
    ops = LO.locate(np.array([3, 4]), set(), ALL, g, LO.LocParams(60, 0.8, 0.2, 2, True), learned)
    assert list(ops[0].dark) == [3, 4, 5] and list(ops[0].raw) == [3, 4]
    ops = LO.locate(np.array([3, 4]), set(), ALL, g, LO.LocParams(60, 0.8, 0.2, 2, False), learned)
    assert list(ops[0].dark) == [3, 4]


def test_learn_groups_merges_by_jaccard():
    op = lambda s, c=0.3: LO.Op("circuit", "C", True, np.array(s), c, np.array(s))
    incs = [LO.Incident(pd.Timestamp(0), pd.Timestamp(0), [op([1, 2, 3])]),
            LO.Incident(pd.Timestamp(0), pd.Timestamp(0), [op([2, 3, 4])]),
            LO.Incident(pd.Timestamp(0), pd.Timestamp(0), [op([7, 8, 9])]),
            LO.Incident(pd.Timestamp(0), pd.Timestamp(0), [op([1, 2, 3, 4, 5, 6, 7], 0.8)])]
    g = LO.learn_groups(incs)
    assert [list(x) for x in g["C"]] == [[1, 2, 3, 4], [7, 8, 9]]


def test_incidents_by_window():
    t = pd.Timestamp("2024-01-01 10:00:00")
    pushes = pd.DataFrame({"src": ["c", "c", "dt", "c"], "row": [1, 2, -1, 3], "dt": [None, None, "dt_x", None],
                           "bit": [85, 85, 85, 85], "t_rtc": [t] * 4,
                           "arrival": [t, t + pd.Timedelta(seconds=30), t + pd.Timedelta(seconds=50),
                                       t + pd.Timedelta(seconds=200)]})
    inc = LO.incidents(pushes, 60)
    assert len(inc) == 2 and list(inc[0][1]) == [1, 2] and inc[0][2] == {"dt_x"} and list(inc[1][1]) == [3]


def test_log_confirmed_recovers_lost_pushes(toy):
    _, _, g = toy
    t = pd.Timestamp("2024-01-01 10:00:00")
    det = 1.0
    pushes = pd.DataFrame({"src": "c", "row": [0, 1, 2, 3], "dt": None, "bit": 85,
                           "t_rtc": [t + pd.Timedelta(seconds=det)] * 4,
                           "arrival": [t + pd.Timedelta(seconds=6)] * 4})            # 5 of C1's 9 pushes lost
    rows = np.arange(9)
    logs = pd.DataFrame({"row": np.r_[rows, 20], "ev": 101, "t_min": [t.floor("min")] * 10,
                         "available_at": [pd.Timestamp("2024-01-02")] * 9 + [pd.NaT]})
    reach = np.ones((24, 366), bool)
    p = LO.LocParams(60, 0.8, 0.2, 2, False)
    inc = LO.run(pushes, logs, reach, pd.Timestamp("2024-01-01"), g, p, det)
    assert len(inc) == 1
    assert [(o.device, o.partial) for o in inc[0].ops] == [("dt_x/P1/S1/C1", True)]
    assert [(o.device, o.partial) for o in inc[0].ops_log] == [("dt_x/P1/S1/C1", False)]
    assert inc[0].t_log == pd.Timestamp("2024-01-02")


def test_call_baseline(toy):
    _, _, g = toy
    t = pd.Timestamp("2024-01-01 10:00:00")
    calls = pd.DataFrame({"row": [0, 12, 20], "t_call": [t, t + pd.Timedelta(minutes=5), t + pd.Timedelta(hours=2)]})
    incs = LO.call_baseline(calls, g, 600)
    assert [(i.ops[0].level, i.ops[0].device) for i in incs] == [("incomer", "dt_x/P1/S1"),
                                                                ("circuit", "dt_y/P1/S1/C1")]


def test_engine_code_names_no_forbidden_input():
    """Code tokens (not the docstring) of the engine: no energy, voltage or profile-read names, and no Layer 1/2 import."""
    forbidden = {"v100", "wh", "daily", "metered_kwh", "voltage_v", "read_profile", "read_daily", "ConsumerFleet",
                 "phase", "lv_phase", "truth"}
    src = ENGINE.read_text(encoding="utf-8")
    names = {tok.string for tok in tokenize.generate_tokens(io.StringIO(src).readline) if tok.type == tokenize.NAME}
    assert not (names & forbidden), names & forbidden
    assert "data_source" not in names and "ingestion" not in names


# -------------------------------------------------------------------------------------------------- evaluator
def _outages(rows):
    base = {"lv_event": 0, "part": "main", "cls": "lv", "t_op": pd.Timestamp("2024-01-01 10:00:00"),
            "operated": True, "duration_s": 600.0}
    return pd.DataFrame([{**base, **r} for r in rows])


def test_match_scores_device_and_phase(toy):
    topo, _, g = toy
    out = _outages([{"lv_event": 0, "kind": "circuit", "device": "dt_x/P1/S1/C1", "phases": "b"},
                    {"lv_event": 1, "kind": "incomer", "device": "dt_x/P1/S1", "phases": "abc"}])
    t = pd.Timestamp("2024-01-01 10:01:00")
    incs = [LO.Incident(t, t, [LO.Op("circuit", "dt_x/P1/S1/C1", True, np.array([3, 4, 5]), 0.33)]),
            LO.Incident(t, t, [LO.Op("circuit", "dt_x/P1/S1/C2", False, g.members_c[1], 1.0)])]
    sc = EV.lv_match(out, topo, incs)
    a, b = sc.iloc[0], sc.iloc[1]
    assert a.ok_phase and a.ok_device and a.ok_circuit and a.t_to_locate_s == 60.0
    assert b.matched and not b.ok_device and b.ok_dt and b.ok_incomer and not b.ok_phase   # named a circuit too fine
    s = EV.lv_summary(sc, [0, 1])
    assert s["primary_accuracy"]["k"] == 1 and s["primary_accuracy"]["n"] == 2


def test_match_wrong_phase(toy):
    topo, _, _ = toy
    out = _outages([{"kind": "circuit", "device": "dt_x/P1/S1/C1", "phases": "b"}])
    t = pd.Timestamp("2024-01-01 10:01:00")
    full = [LO.Incident(t, t, [LO.Op("circuit", "dt_x/P1/S1/C1", False, np.arange(9), 1.0)])]
    sc = EV.lv_match(out, topo, full)
    assert sc.ok_device.iat[0] and not sc.ok_phase.iat[0]                  # full op named for a one-phase op


def test_dt_baseline_scores_zero_on_primary(toy):
    topo, _, _ = toy
    out = _outages([{"kind": "circuit", "device": "dt_x/P1/S1/C1", "phases": "b"},
                    {"lv_event": 1, "cls": "dt", "kind": "dt", "device": "dt_x", "phases": "abc"}])
    b = EV.lv_dt_baseline(out, topo)
    s = EV.lv_summary(b, [0, 1])
    assert s["primary_accuracy"]["k"] == 0 and s["dt_accuracy"]["k"] == 1
