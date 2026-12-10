"""Phase 5 (owner decision D7): the live alert sources equal the batch engines on the same inputs."""

import json

import numpy as np
import pandas as pd
import pytest

from src.analytics import alerts as A
from src.analytics import fault_engine as E
from src.analytics import live_alerts as L
from src.analytics import lv_outage as LO
from src.analytics import thermal as T

ROOT = L.ROOT
BURSTS = ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz"


class Sink:
    def __init__(self):
        self.docs = []

    def __call__(self, doc):
        A.validate(doc)
        self.docs.append(doc)
        return doc


# ------------------------------------------------------------------------------------------------------ faults
@pytest.fixture(scope="module")
def burst_groups():
    if not BURSTS.exists():
        pytest.skip("dataset v2 burst documents absent")
    from src.analytics import evaluate as V
    docs = V.read_docs(BURSTS)
    by = {}
    for d in docs:
        by.setdefault(d["event_id"], []).append(d)               # tests may group by the record id; engines may not
    return by


def test_one_alert_per_fault_and_it_equals_the_batch_event(burst_groups):
    params = E.load_params(L.FAULT_PARAMS)
    n_checked = 0
    for eid, docs in sorted(burst_groups.items()):
        batch_events, _ = E.run_batch(docs, params)
        sink = Sink()
        fa = L.FaultAlerts(sink, params=params, settle_s=1.0)
        for d in docs:
            fa.on_burst(d, now=0.0)
        fa.tick(now=0.5)
        assert [a["stage"] for a in sink.docs] == (["detected"] if batch_events else []) or batch_events
        fa.tick(now=2.0)
        if not batch_events:
            assert sink.docs == []                               # a quiet window raises nothing
            continue
        ids = {a["alert_id"] for a in sink.docs}
        assert len(ids) == len(batch_events)                      # one alert id per detected event
        for ev in batch_events:
            # the alert id is the first alarm's onset; an event is matched through the meters it contains
            cls = [a for a in sink.docs if a["stage"] == "classified" and a["detail"]["meters"] == list(ev.meters)]
            assert len(cls) == 1 and cls[0]["alert_id"] in ids
            d = cls[0]["detail"]
            assert (d["ftype"], d["zone"], d["residual_pct"], d["duration_ms"]) == (
                ev.ftype, ev.zone, L.finite(ev.residual_pct), L.finite(ev.duration_ms))
        n_checked += 1
        if n_checked >= 12:
            break
    assert n_checked >= 5


def test_detected_alert_comes_before_the_event_is_complete(burst_groups):
    params = E.load_params(L.FAULT_PARAMS)
    for eid, docs in sorted(burst_groups.items()):
        if not E.run_batch(docs, params)[0]:
            continue
        sink = Sink()
        fa = L.FaultAlerts(sink, params=params, settle_s=5.0)
        for d in docs:
            fa.on_burst(d, now=0.0)
            if sink.docs:
                break
        assert [a["stage"] for a in sink.docs] == ["detected"]
        assert sink.docs[0]["severity"] == "critical" and "latency_ms" in sink.docs[0]["detail"]
        return
    pytest.fail("no detectable event in the burst documents")


# ------------------------------------------------------------------------------------------------------ LV
@pytest.fixture(scope="module")
def lv():
    grid, p, groups, row_of = L.load_lv_engine()
    return grid, p, groups, row_of


def push(meter_id, t, bit=85):
    return {"meter_id": meter_id, "bits": [bit], "t_rtc": t}


def make(lv, sink=None, groups=False):
    grid, p, g, row_of = lv
    sink = sink or Sink()
    return sink, L.LvAlerts(sink, grid, p, g if groups else None, row_of, settle_s=1.0)


def meters_of(lv, rows):
    _, _, _, row_of = lv
    inv = {r: m for m, r in row_of.items()}
    return [inv[int(r)] for r in rows]


def test_full_circuit_outage_names_the_circuit(lv):
    grid = lv[0]
    c = max(range(len(grid.circuits)), key=lambda k: len(grid.members_c[k]))
    sink, la = make(lv)
    for m in meters_of(lv, grid.members_c[c]):
        la.on_push(push(m, "2024-03-11T10:00:05+05:30"), now=0.0)
    assert la.tick(now=0.5) == []                                   # still inside the settle time
    out = la.tick(now=2.0)
    assert len(out) == 1 and out[0]["kind"] == "lv_outage"
    d = out[0]["detail"]
    assert (d["level"], d["device"], d["partial"]) == ("circuit", grid.circuits[c], False)
    assert d["n_dark_meters"] == len(grid.members_c[c]) and "0.933" in out[0]["caveat"]
    assert "operation precision" in out[0]["caveat"]
    assert la.tick(now=9.0) == []                                   # the incident is reported once


def test_partial_circuit_outage_is_one_phase(lv):
    grid = lv[0]
    c = max(range(len(grid.circuits)), key=lambda k: len(grid.members_c[k]))
    members = grid.members_c[c]
    third = members[::3]
    sink, la = make(lv)
    for m in meters_of(lv, third):
        la.on_push(push(m, "2024-03-11T10:00:05+05:30"), now=0.0)
    out = la.tick(now=2.0)
    ops = [(a["detail"]["level"], a["detail"]["device"], a["detail"]["partial"]) for a in out]
    assert ("circuit", grid.circuits[c], True) in ops
    assert all(a["detail"]["phase_note"] for a in out if a["detail"]["partial"])


def test_every_meter_dark_is_a_feeder_event(lv):
    grid = lv[0]
    sink, la = make(lv)
    for m in meters_of(lv, range(grid.n)):
        la.on_push(push(m, "2024-03-11T10:00:05+05:30"), now=0.0)
    out = la.tick(now=2.0)
    assert [a["detail"]["level"] for a in out] == ["feeder"] and "fault engine" in out[0]["title"]


def test_unreachable_meters_are_unknown_not_energised(lv):
    grid, p, _, row_of = lv
    c = max(range(len(grid.circuits)), key=lambda k: len(grid.members_c[k]))
    members = list(grid.members_c[c])
    dark, unknown = members[: len(members) // 2], members[len(members) // 2:]
    sink, la = make(lv)
    dt = str(grid.dts[grid.dt_of_inc[grid.inc_of_c[c]]])
    la.on_batch({"group_id": dt, "quality": {"unreachable_meters": meters_of(lv, unknown)}})
    for m in meters_of(lv, dark):
        la.on_push(push(m, "2024-03-11T10:00:05+05:30"), now=0.0)
    out = la.tick(now=2.0)
    # with the other half unknown the whole known circuit is dark: a full circuit outage, not a partial one
    assert [(a["detail"]["level"], a["detail"]["partial"]) for a in out] == [("circuit", False)]


def test_two_incidents_apart_in_simulated_time_are_two_alerts(lv):
    grid = lv[0]
    cs = [k for k in range(len(grid.circuits)) if len(grid.members_c[k]) >= 3][:2]
    sink, la = make(lv)
    for c, t in zip(cs, ("2024-03-11T10:00:05+05:30", "2024-03-11T10:05:05+05:30")):
        for m in meters_of(lv, grid.members_c[c]):
            la.on_push(push(m, t), now=0.0)
    out = la.tick(now=2.0)
    assert sorted(a["detail"]["device"] for a in out) == sorted(grid.circuits[c] for c in cs)


def test_first_breath_and_unknown_meters_do_not_open_an_incident(lv):
    sink, la = make(lv)
    la.on_push(push("c00001", "2024-03-11T10:30:00+05:30", bit=86), now=0.0)
    la.on_push(push("c99999", "2024-03-11T10:30:00+05:30"), now=0.0)
    assert la.tick(now=5.0) == [] and la.n_first_breath == 1


# ------------------------------------------------------------------------------------------------------ thermal
def dt_doc(meter, t, amps):
    return {"meter_id": meter, "t_sim": t, "measurements": {"current_a": dict(zip("abc", amps))}}


def test_hotspot_tracker_equals_the_reference_run_and_alerts_on_crossings():
    from src.analytics import meters as M
    amb = T.read_ambient()
    sink = Sink()
    tr = L.HotSpotTracker(sink, ambient=amb)
    dts = M.dt_meters()
    rated = T.rated_current()
    steps = pd.date_range("2024-07-01 12:00", periods=6, freq="15min")
    k_true = np.array([[0.4 + 0.1 * j + 0.15 * s, 0.5 + 0.1 * s, 0.3] for s in range(6) for j in range(13)]).reshape(6, 13, 3)
    k_true[3:, 5, :] = 2.2                                           # DT 5 overloaded from the fourth step
    for s, t in enumerate(steps):
        for j, m in enumerate(dts):
            tr.on_telemetry(dt_doc(m.meter_id, t.strftime("%Y-%m-%dT%H:%M:%S+05:30"), k_true[s, j] * rated[j]))
    ref = T.reference_run(T.dt_params(T.read_dts(L.DTS_FILE)), k_true, amb.reindex(steps).to_numpy())
    got = np.array([h["theta_h"] for h in tr.history])
    assert np.allclose(got, np.round(ref["theta_h_end"], 3), atol=1e-9)
    names = {a["detail"]["dt"] for a in sink.docs}
    assert tr.names[5] in names and len(tr.history) == 6
    one = [a for a in sink.docs if a["detail"]["dt"] == tr.names[5] and a["detail"]["threshold_c"] == 98.0]
    assert len(one) == 1                                             # one alert per rising crossing, not per step
    assert tr.snapshot()["dts"] == tr.names


def test_tracker_ignores_non_dt_meters_and_late_duplicates():
    tr = L.HotSpotTracker(Sink(), ambient=T.read_ambient())
    assert tr.on_telemetry(dt_doc("m10", "2024-07-01T12:00:00+05:30", (100, 100, 100))) is None
    assert tr.history == deque_empty()


def deque_empty():
    from collections import deque
    return deque()


# ------------------------------------------------------------------------------------------------------ runner
def test_runner_routes_documents_and_writes_state(tmp_path):
    bus = A.AlertBus(A.JsonlSink(tmp_path / "alerts.jsonl", truncate=True))
    r = L.LiveRunner(bus, tmp_path / "live_state.json", mqtt_port=1)    # not started: no broker needed
    grid, _, _, row_of = r.lv.grid, None, None, r.lv.row_of
    dt = grid.dts[0]
    members = meters_of((grid, None, None, row_of), grid.members_dt[0])
    for m in members:
        r.handle(f"sg/v2/{L.FEEDER}/validated_ami_event/{m}", push(m, "2024-03-11T10:00:05+05:30"), now=0.0)
    r.handle(f"sg/v2/{L.FEEDER}/validated_ami_daily/{dt}",
             {"group_id": dt, "day": "2024-03-10", "meters": [{}] * len(members),
              "quality": {"unreachable_meters": members[:2]}}, now=0.0)
    r.lv.tick(now=5.0)
    st = r.state()
    cons = next(c for c in st["consumers"] if c["dt"] == dt)
    assert cons["last_gasp_pushes"] == len(members) and cons["unreachable"] == 2
    assert cons["reporting"] == len(members) - 2 and cons["meters"] == len(members)
    assert st["counts"]["ami_event"] == len(members) and st["lv"]["incidents"] == 1
    r._write_state(force=True)
    on_disk = json.loads((tmp_path / "live_state.json").read_text(encoding="utf-8"))
    assert on_disk["alerts_emitted"] >= 1
    rows = A.read_jsonl(tmp_path / "alerts.jsonl")
    assert rows and rows[0]["kind"] == "lv_outage" and rows[0]["detail"]["level"] in ("dt", "incomer", "circuit")


def test_state_write_survives_a_reader_holding_the_file(tmp_path, monkeypatch):
    """Phase 6: on Windows os.replace fails while the stub reads the state file; the write retries and is not an error."""
    import os
    bus = A.AlertBus(A.JsonlSink(tmp_path / "alerts.jsonl", truncate=True))
    r = L.LiveRunner(bus, tmp_path / "live_state.json", mqtt_port=1)
    real, calls = os.replace, {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError(5, "Access is denied")
        return real(src, dst)

    monkeypatch.setattr(L.os, "replace", flaky)
    r._write_state(force=True)
    assert calls["n"] == 3 and (tmp_path / "live_state.json").exists()
    assert r.state()["counts"]["errors"] == 0
    # a reader that never lets go: the write is skipped, no exception, no error counted
    monkeypatch.setattr(L.os, "replace", lambda s, d: (_ for _ in ()).throw(PermissionError(5, "denied")))
    r._write_state(force=True)
    assert r.state()["counts"]["errors"] == 0


# ------------------------------------------------------------------------------------------------------ caveats
def _levels(lv, rows_by_case):
    out = {}
    for name, rows in rows_by_case.items():
        sink, la = make(lv)
        for m in meters_of(lv, rows):
            la.on_push(push(m, "2024-03-11T10:00:05+05:30"), now=0.0)
        out[name] = la.tick(now=2.0)
    return out


def test_the_primary_accuracy_note_is_only_on_lv_protection_alerts(lv):
    grid = lv[0]
    c = max(range(len(grid.circuits)), key=lambda k: len(grid.members_c[k]))
    multi = [i for i in range(len(grid.incomers)) if (grid.dt_of_inc == grid.dt_of_inc[i]).sum() >= 2]
    cases = {"circuit": grid.members_c[c], "dt": grid.members_dt[0], "feeder": np.arange(grid.n)}
    if multi:
        cases["incomer"] = grid.members_inc[multi[0]]
    out = _levels(lv, cases)
    for name, alerts_ in out.items():
        assert [a["detail"]["level"] for a in alerts_] == [name], name
        cav = alerts_[0]["caveat"]
        assert ("0.933" in cav) == (name in ("circuit", "incomer")), name
    feeder = out["feeder"][0]["caveat"]
    assert "100/100" in feeder and "[0.963, 1.000]" in feeder and "fault engine handles the fault" in feeder
    assert "operation precision" not in feeder and "1,137" not in feeder
    dt = out["dt"][0]["caveat"]
    assert "50/50" in dt and "0 of 5" in dt and "not a circuit-level result" in dt
    for name in ("circuit", "incomer"):
        if name in out:
            assert "operation precision" in out[name][0]["caveat"] and "1,137" in out[name][0]["caveat"]


def test_class_caveat_numbers_equal_the_phase3_result_file():
    p = ROOT / "results" / "final" / "phase3" / "test_results.json"
    if not p.exists():
        pytest.skip("phase 3 results absent")
    e = json.loads(p.read_text(encoding="utf-8"))["members"]["nominal"]["engine"]
    assert (e["feeder_accuracy"]["k"], e["feeder_accuracy"]["n"]) == (100, 100)
    assert (e["dt_accuracy"]["k"], e["dt_accuracy"]["n"]) == (50, 50)
    assert round(e["feeder_accuracy"]["lo"], 3) == 0.963 and round(e["dt_accuracy"]["lo"], 3) == 0.929
