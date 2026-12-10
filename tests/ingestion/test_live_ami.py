"""Consumer meters end to end on real processes (Phase 2 acceptance): Mosquitto, the Layer 1 AMI field process
(the 5,824 consumer meters of dataset v2), the Layer 2 head-end system and the listener.

One simulated day that contains a fault is replayed with a feeder-head outage after it.  Every decoded value must equal
the source: block-load energy (integer Wh) exactly, voltage within the register quantum (0.005 V), daily energy
(float32) exactly; every scheduled push must arrive once; the event-log catch-up must hold every power-class entry.
Skipped without the dataset v2 cache (``results/year_2024_v2``, not under version control).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

import numpy as np
import pandas as pd
import pytest

from devstack import ROOT, Recorder, Stack, wait_for
from src.data_source import consumer_meters as C
from src.offline_pipeline import ami_blocks_from_docs, ami_daily_from_docs

pytestmark = pytest.mark.live

SPEED = 1800.0                 # 48 s wall per simulated day
OUTAGE_S = 1800.0
FAULTS = ROOT / "results" / "faults_2024_v2" / "fault_events.parquet"
CACHE = C.V2_CACHE


def _day() -> str:
    fe = pd.read_parquet(FAULTS)
    f = fe[(fe.kind == "fault") & fe.cleared.astype(bool)].sort_values("fault_time")
    return str(pd.Timestamp(f.iloc[0].fault_time).date())


def _expected(day: str, extra: dict):
    """The fleet and events the field process builds (same code, same arguments)."""
    import run_ami_field as R
    ns = argparse.Namespace(cache=str(CACHE), start=day, end=day, faults=str(FAULTS), outage_duration=OUTAGE_S,
                            pf_detect=None, fb_delay=None, v_persist=None, over_pct=None, low_pct=None,
                            link_delay=None, loss=extra.get("loss"), attempts=extra.get("attempts"))
    return R.build(ns)


def _run(extra_args: list, extra: dict):
    if not (CACHE / "ami").exists() or not FAULTS.exists():
        pytest.skip("dataset v2 cache absent")
    day = _day()
    st = Stack()
    rec = None
    try:
        st.start_broker()
        rec = Recorder(st.mqtt_port, topic="sg/v2/ieee13_11kv/#")
        assert rec.connected.wait(10)
        st.start_listener(persistent=True, client_id="sg-listener-ami", ami=True)
        st.start_ami_field(day, day, SPEED, start_delay=3.0, outage_duration=OUTAGE_S, extra_args=extra_args)
        st.start_hes(profile_read_blocks=4)
        fleet, events = _expected(day, extra)

        def n(kind):
            return len(rec.snapshot(contains=f"validated_ami_{kind}/"))

        wait_for(lambda: n("daily") >= 13, timeout=240, interval=1.0, what="13 daily batches (day complete)")
        wait_for(lambda: n("profile") >= 24 * 13, timeout=60, interval=0.5, what="every hourly profile read")
        # wait on what the recorder has received: the listener republishes validated messages after accepting them
        wait_for(lambda: n("event") >= len(events.pushes), timeout=300, interval=0.5, what="every scheduled push")
        t_end = fleet.t0 + pd.Timedelta(days=1)
        n_logs = sum(1 for m in events.log if events.read_log(m, t_end))
        wait_for(lambda: n("eventlog") >= n_logs, timeout=300, interval=0.5, what="the event-log catch-up")
        import time
        time.sleep(1.0)
        docs = [m.json() for m in rec.snapshot(contains="/validated_ami_")]
        yield_ = {"day": day, "fleet": fleet, "events": events, "docs": docs, "stats": st.http("/api/v1/stats"),
                  "hes_log": st.log_text("hes"), "field_log": st.log_text("ami_field")}
        return yield_
    finally:
        if rec is not None:
            rec.close()
        st.close()


@pytest.fixture(scope="module")
def nominal():
    return _run([], {})


@pytest.fixture(scope="module")
def lossy():
    return _run(["--loss", "0.2"], {"loss": 0.2})


def _kinds(docs):
    out = {"profile": [], "daily": [], "event": [], "eventlog": []}
    for d in docs:
        k = ("profile" if "t_first_end" in d else "daily" if "day" in d and "meters" in d
             else "event" if "esw" in d else "eventlog")
        out[k].append(d)
    return out


def test_every_block_and_daily_value_equals_the_source(nominal):
    f = nominal["fleet"]
    k = _kinds(nominal["docs"])
    # one bulk read per group per hour; a read that races the field clock is answered short and re-issued, so
    # there may be more (smaller) batches, never fewer
    assert len(k["profile"]) >= 24 * 13 and len(k["daily"]) == 13
    wh, v = ami_blocks_from_docs(k["profile"], f.ids, f.t0, f.n_blocks)
    src = np.where(f.wh == C.U16_MISSING, np.nan, f.wh.astype(float))
    assert np.array_equal(np.nan_to_num(wh, nan=-1), np.nan_to_num(src, nan=-1))
    vs = np.where(f.wh == C.U16_MISSING, np.nan, f.v100[f.dt_idx, f.phase, :] / 100.0)
    assert np.nanmax(np.abs(v - vs)) <= 0.005 + 1e-9 and np.array_equal(np.isnan(v), np.isnan(vs))
    d = ami_daily_from_docs(k["daily"], f.ids, f.t0, f.n_days)
    assert np.array_equal(np.nan_to_num(d, nan=-1), np.nan_to_num(f.daily, nan=-1))


def test_nothing_was_rejected_and_nothing_duplicated(nominal):
    a = nominal["stats"]["ami"]
    assert sum(a["rejected"].values()) == 0 and a["dlq_published"] == 0 and nominal["stats"]["rejected"] == 0
    assert a["accepted"]["profile"] >= 24 * 13 and a["accepted"]["daily"] == 13
    assert a["profile_meter_blocks"] == 5824 * 96
    k = _kinds(nominal["docs"])
    keys = [(d["group_id"], d["t_first_end"]) for d in k["profile"]]
    assert len(keys) == len(set(keys))
    assert "ERROR" not in nominal["hes_log"] and "Traceback" not in nominal["hes_log"] + nominal["field_log"]


def test_every_scheduled_push_arrives_exactly_once(nominal):
    f, es = nominal["fleet"], nominal["events"]
    pushes = _kinds(nominal["docs"])["event"]
    assert len(pushes) == len(es.pushes) > 5000
    got = Counter((d["meter_id"], tuple(d["bits"])) for d in pushes)
    want = Counter((f.ids[p.meter], p.bits) for p in es.pushes)
    assert got == want and max(got.values()) == 1
    assert {tuple(d["event_ids"]) for d in pushes} <= {(101,), (102,)}
    rtc = {(d["meter_id"], tuple(d["bits"])): d["t_rtc"][:19] for d in pushes}
    for p in es.pushes[:50]:
        assert rtc[(f.ids[p.meter], p.bits)] == p.t_rtc.floor("s").strftime("%Y-%m-%dT%H:%M:%S")


def test_event_log_catch_up_matches_the_meter_logs(nominal):
    f, es = nominal["fleet"], nominal["events"]
    t_end = f.t0 + pd.Timedelta(days=1)
    want = {(f.ids[m], e.seq, e.event_id) for m in es.log for e in es.read_log(m, t_end)}
    got = {(d["meter_id"], e["seq"], e["event_id"]) for d in _kinds(nominal["docs"])["eventlog"] for e in d["entries"]}
    assert got == want and len(want) > 5000


def test_loss_drops_pushes_but_the_log_recovers_them(lossy):
    f, es = lossy["fleet"], lossy["events"]
    pushes = _kinds(lossy["docs"])["event"]
    assert 0 < len(pushes) == len(es.pushes) < es.n_push_generated
    assert es.n_push_lost > 0.1 * es.n_push_generated
    power = {(d["meter_id"], e["event_id"]) for d in _kinds(lossy["docs"])["eventlog"] for e in d["entries"]
             if e["event_id"] in (101, 102)}
    pushed = {(d["meter_id"], d["event_ids"][0]) for d in pushes}
    assert pushed <= power and len(power) > len(pushed)
    assert sum(1 for _ in lossy["stats"]["ami"]["rejected"].values() if _) == 0
