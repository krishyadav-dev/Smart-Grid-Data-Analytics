"""Consumer smart meters (Layer 1, Phase 2): profiles, event log, pushes, field network, and the in-process
batch path (meters -> HES -> listener) on synthetic fleets."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from src.data_source import config
from src.data_source import consumer_meters as C
from src.offline_pipeline import OfflineAmi, ami_blocks_from_docs, ami_daily_from_docs
from tests.ami_helpers import T0, make_fleet, write_roster

EV = C.EventParams(nominal_voltage_ln_v=250.0)    # explicit: these tests exercise mechanics on synthetic fleets near 252 V
LINK = C.LinkParams()


def _rng(seed=1):
    return np.random.default_rng(seed)


def _outage(minutes_after_midnight=60, duration_s=1800.0, dts=None):
    return C.Outage(T0 + pd.Timedelta(minutes=minutes_after_midnight, seconds=7), duration_s, dts)


# ---- fleet reads -------------------------------------------------------------------------------------------

def test_read_profile_group_clips_to_window_and_masks_offline_voltage():
    f = make_fleet(offline=[(3, 0)])
    rows, wh, v = f.read_profile("dt_634_1", 0, 4)
    assert list(rows) == [0, 3, 6, 9] and wh.shape == (4, 4)
    assert (wh[1] == C.U16_MISSING).all() and (v[1] == C.U16_MISSING).all()      # row 3: offline day 0
    assert (wh[0] != C.U16_MISSING).all() and (v[0] != C.U16_MISSING).all()
    _, wh2, _ = f.read_profile("dt_634_1", f.n_blocks - 2, 10)
    assert wh2.shape == (4, 2)
    assert f.read_profile("dt_634_1", f.n_blocks + 5, 4)[1].shape == (4, 0)


def test_meter_voltage_is_its_dt_phase_voltage():
    f = make_fleet()
    rows, _, v = f.read_profile("dt_671_1", 5, 3)
    for r, vr in zip(rows, v):
        assert (vr == f.v100[f.dt_idx[r], f.phase[r], 5:8]).all()


def test_offline_day_mask_and_daily():
    f = make_fleet(offline=[(2, 1)])
    assert f.offline_day.sum() == 1 and f.offline_day[2, 1]
    _, d = f.read_daily("dt_675_1", 1)
    assert np.isnan(d).sum() == 1


# ---- power failures --------------------------------------------------------------------------------------

def test_outage_logs_last_gasp_and_first_breath_and_pushes_both():
    f = make_fleet()
    es = C.build_events(f, [_outage()], EV, LINK, _rng())
    assert set(es.log) == set(range(f.n_meters))
    for m in range(f.n_meters):
        a, b = es.log[m]
        assert (a.seq, a.event_id, b.seq, b.event_id) == (1, 101, 2, 102)
        assert a.t == T0 + pd.Timedelta(minutes=60, seconds=7)
        assert b.t == a.t + pd.Timedelta(seconds=1800 + EV.first_breath_delay_s)
    assert len(es.pushes) == 2 * f.n_meters and es.n_push_lost == 0
    bits = sorted({p.bits for p in es.pushes})
    assert bits == [(85,), (86,)]
    lg = [p for p in es.pushes if p.bits == (85,)][0]
    assert lg.arrival - lg.t_rtc == pd.Timedelta(seconds=LINK.delay_s)
    assert lg.t_rtc == T0 + pd.Timedelta(minutes=60, seconds=7 + EV.power_fail_detection_s)
    assert [p.arrival for p in es.pushes] == sorted(p.arrival for p in es.pushes)


def test_outage_on_one_dt_only_touches_its_meters():
    f = make_fleet()
    es = C.build_events(f, [_outage(dts=("dt_671_1",))], EV, LINK, _rng())
    assert set(es.log) == set(f.groups["dt_671_1"].tolist())


def test_outage_shorter_than_detection_time_is_not_recorded():
    f = make_fleet()
    es = C.build_events(f, [_outage(duration_s=0.5)], replace(EV, power_fail_detection_s=1.0), LINK, _rng())
    assert es.log == {} and es.pushes == []
    es0 = C.build_events(f, [_outage(duration_s=0.5)], replace(EV, power_fail_detection_s=0.0), LINK, _rng())
    assert len(es0.log) == f.n_meters


def test_offline_meter_records_nothing_that_day():
    f = make_fleet(offline=[(4, 0)])
    es = C.build_events(f, [_outage()], EV, LINK, _rng())
    assert 4 not in es.log and len(es.log) == f.n_meters - 1
    assert all(p.meter != 4 for p in es.pushes)
    # the same meter online on day 1 records an outage that day
    es2 = C.build_events(f, [_outage(minutes_after_midnight=24 * 60 + 30)], EV, LINK, _rng())
    assert 4 in es2.log


def test_event_ids_follow_table_10_and_a20():
    from src.ingestion.ami_map import AmiMap
    a = AmiMap.load()
    assert a.esw_push_bits == (85, 86) and a.bit_last_gasp == 85 and a.bit_first_breath == 86
    assert a.esw_event_ids(1 << 85) == [101] and a.esw_event_ids(1 << 86) == [102]
    assert (a.capacity_power, a.capacity_other) == (20, 50)
    # single-phase consumer meters: no voltage bit is ever pushed
    assert not {0, 1, 2, 3, 4, 5} & set(a.esw_push_bits)


# ---- the field network ---------------------------------------------------------------------------------------

def _delivered(es):
    return {(p.meter, p.bits) for p in es.pushes}


def test_loss_is_coupled_across_rates_and_extremes():
    f = make_fleet(n=60)
    out = [_outage(), _outage(minutes_after_midnight=300)]
    sets = []
    for p in (0.0, 0.2, 0.5, 1.0):
        es = C.build_events(f, out, EV, replace(LINK, loss_prob=p), _rng(3))
        sets.append(_delivered(es))
        assert es.n_push_lost == es.n_push_generated - len(es.pushes)
    assert sets[0] >= sets[1] >= sets[2] >= sets[3] and len(sets[3]) == 0 and len(sets[0]) > len(sets[2]) > 0
    # the meter log is unaffected by loss
    a = C.build_events(f, out, EV, replace(LINK, loss_prob=0.0), _rng(3))
    b = C.build_events(f, out, EV, replace(LINK, loss_prob=1.0), _rng(3))
    assert a.log == b.log


def test_retries_deliver_more_and_arrive_later():
    f = make_fleet(n=60)
    lk = replace(LINK, loss_prob=0.5, retry_gap_s=30.0, delay_s=5.0)
    one = C.build_events(f, [_outage()], EV, replace(lk, attempts=1), _rng(4))
    three = C.build_events(f, [_outage()], EV, replace(lk, attempts=3), _rng(4))
    assert len(three.pushes) > len(one.pushes)
    assert _delivered(three) >= _delivered(one)
    delays = {(p.arrival - p.t_rtc).total_seconds() for p in three.pushes}
    assert delays <= {5.0, 35.0, 65.0} and len(delays) > 1


def test_default_stream_is_named_and_reproducible():
    f = make_fleet(n=30)
    lk = replace(LINK, loss_prob=0.3)
    a = C.build_events(f, [_outage()], EV, lk)
    b = C.build_events(f, [_outage()], EV, lk)
    assert _delivered(a) == _delivered(b)
    assert C.load_settings()["random_stream"] == "ami.link/v2"
    assert "ami.link/v2" not in config.__dict__


# ---- event log ring buffers --------------------------------------------------------------------------------------

def test_ring_buffer_keeps_the_last_20_power_entries():
    f = make_fleet(n=3, n_days=2)
    outs = [C.Outage(T0 + pd.Timedelta(minutes=40 * k + 5), 600.0) for k in range(25)]     # 50 power events
    es = C.build_events(f, outs, EV, LINK, _rng())
    assert len(es.log[0]) == 50
    held = es.read_log(0, T0 + pd.Timedelta(days=2))
    assert len(held) == 20 and [e.seq for e in held] == list(range(31, 51))
    assert [e.seq for e in es.read_log(0, T0 + pd.Timedelta(days=2), after_seq=45)] == [46, 47, 48, 49, 50]
    # a read earlier in the day sees only what had happened by then
    assert max(e.seq for e in es.read_log(0, T0 + pd.Timedelta(minutes=100))) == 6


def test_ring_buffer_is_separate_for_other_events():
    f = make_fleet(n=3, n_days=2)
    es = C.EventSet({0: [C.LogEntry(i + 1, 7 if i % 2 == 0 else 8, T0 + pd.Timedelta(minutes=i)) for i in range(80)]
                     + [C.LogEntry(81 + i, 101, T0 + pd.Timedelta(hours=3, minutes=i)) for i in range(5)]}, [])
    got = es.read_log(0, T0 + pd.Timedelta(days=1))
    assert sum(e.event_id in C.POWER_CLASS for e in got) == 5 and sum(e.event_id not in C.POWER_CLASS for e in got) == 50


# ---- voltage events -----------------------------------------------------------------------------------------------

def _low_run_fleet(blocks=(10, 11, 12), v=235.0):
    f = make_fleet(n=9, n_days=1, v_ln=252.0)
    f.v100[1, 0, list(blocks)] = int(v * 100)             # dt_671_1, phase a
    return f


def test_low_voltage_event_with_persistence_and_restoration():
    f = _low_run_fleet()
    p = replace(EV, low_voltage_pct=5.0, voltage_persistence_s=900.0)       # 250 x 0.95 = 237.5 V
    es = C.build_events(f, [], p, LINK, _rng())
    meters = [m for m in range(f.n_meters) if f.dt_idx[m] == 1 and f.phase[m] == 0]
    assert set(es.log) == set(meters)
    a, b = es.log[meters[0]]
    assert (a.event_id, b.event_id) == (C.EV_LOW_V, C.EV_LOW_V_END)
    assert a.t == T0 + 10 * C.STEP + pd.Timedelta(seconds=900) and b.t == T0 + 13 * C.STEP
    assert a.v100 == 23500 and es.pushes == []                              # logged, never pushed (single phase)
    # a run shorter than the persistence time is not an event
    es2 = C.build_events(f, [], replace(p, voltage_persistence_s=3600.0), LINK, _rng())
    assert es2.log == {}
    # over-voltage threshold does not fire on a low run, and a looser band fires nothing
    assert C.build_events(f, [], replace(p, low_voltage_pct=10.0), LINK, _rng()).log == {}


def test_over_voltage_event_ids():
    f = make_fleet(n=9, n_days=1)
    f.v100[2, 1, [20, 21]] = 27000
    es = C.build_events(f, [], replace(EV, over_voltage_pct=6.0, voltage_persistence_s=0.0), LINK, _rng())
    ids = {e.event_id for lg in es.log.values() for e in lg}
    assert ids == {C.EV_OVER_V, C.EV_OVER_V_END}


def test_voltage_events_skip_offline_days():
    f = make_fleet(n=18, n_days=1, offline=[(0, 0)])
    f.v100[0, 0, [10, 11]] = 23000                        # dt 0, phase a: meters 0 (offline) and 9
    es = C.build_events(f, [], replace(EV, low_voltage_pct=3.0, voltage_persistence_s=0.0), LINK, _rng())
    assert 0 not in es.log and 9 in es.log


# ---- in-process batch path: meters -> HES -> listener ------------------------------------------------------------

@pytest.fixture(scope="module")
def batch(tmp_path_factory):
    f = make_fleet(n=12, n_days=2, offline=[(5, 0), (7, 1)])
    roster = write_roster(tmp_path_factory.mktemp("roster") / "roster.csv", f)
    es = C.build_events(f, [_outage(minutes_after_midnight=100), _outage(minutes_after_midnight=1500)],
                        replace(EV, low_voltage_pct=3.0, voltage_persistence_s=0.0), replace(LINK, loss_prob=0.25), _rng(9))
    docs = OfflineAmi(f, es, run_name="t", roster_path=roster).run()
    return f, es, docs, roster


def test_batch_profiles_equal_the_source_exactly(batch):
    f, es, docs, _ = batch
    wh, v = ami_blocks_from_docs(docs, f.ids, f.t0, f.n_blocks)
    src = np.where(f.wh == C.U16_MISSING, np.nan, f.wh.astype(float))
    assert np.array_equal(np.nan_to_num(wh, nan=-1), np.nan_to_num(src, nan=-1))
    vs = np.where(f.wh == C.U16_MISSING, np.nan, f.v100[f.dt_idx, f.phase, :] / 100.0)
    assert np.nanmax(np.abs(v - vs)) <= 0.005 + 1e-9 and np.array_equal(np.isnan(v), np.isnan(vs))


def test_batch_daily_energy_is_the_float32_source(batch):
    f, _, docs, _ = batch
    d = ami_daily_from_docs(docs, f.ids, f.t0, f.n_days)
    assert d.dtype == np.float32 and np.array_equal(np.nan_to_num(d, nan=-1), np.nan_to_num(f.daily, nan=-1))


def test_batch_events_match_the_scheduled_pushes_and_the_log(batch):
    f, es, docs, _ = batch
    pushes = [d for d in docs if "esw" in d]
    assert len(pushes) == len(es.pushes) > 0
    assert {tuple(d["bits"]) for d in pushes} == {(85,), (86,)}
    assert all(d["event_ids"] in ([101], [102]) for d in pushes)
    assert all(d["t_rtc"].endswith("+05:30") for d in pushes)
    logs = [d for d in docs if "entries" in d]
    seen = {(d["meter_id"], e["seq"]) for d in logs for e in d["entries"]}
    held = {(f.ids[m], e.seq) for m in es.log for e in es.read_log(m, f.t0 + pd.Timedelta(days=2))}
    assert seen == held
    # offline-day meters have no events that day (meter 5 offline on day 0: only day-1 outage; meter 7 vice versa)
    assert not any(d["meter_id"] == f.ids[5] and d["t_rtc"] < "2024-03-12" for d in pushes)


def test_batch_loss_drops_pushes_but_not_the_log(batch):
    f, es, docs, _ = batch
    n_lg_fb = sum(len([e for e in lg if e.event_id in C.POWER_CLASS]) for lg in es.log.values())
    assert len(es.pushes) < n_lg_fb and es.n_push_lost > 0


def test_batch_has_no_rejections_and_is_deterministic(batch):
    f, es, docs, roster = batch
    again = OfflineAmi(f, es, run_name="t", roster_path=roster).run()
    assert docs == again


def test_hello_with_other_meters_than_the_roster_is_refused(tmp_path):
    f = make_fleet(n=12)
    roster = write_roster(tmp_path / "r.csv", make_fleet(n=15))
    es = C.build_events(f, [], EV, LINK, _rng())
    with pytest.raises(Exception, match="different meters"):
        OfflineAmi(f, es, roster_path=roster)


# ---- voltage base (owner decision 2026-12-01: 230 V, DERC 2017 Reg. 4(2)(i)(a)) --------------------------------------------

def test_the_default_voltage_base_is_the_declared_230_v():
    assert C.EventParams().nominal_voltage_ln_v == 230.0
    assert C.load_settings()["nominal_voltage_ln_v"] == 230.0 and C.nominal_params()[0].nominal_voltage_ln_v == 230.0


def test_voltage_event_count_equals_the_entries_build_events_makes():
    f = make_fleet(n=18, n_days=2, offline=[(0, 0), (4, 1)], v_ln=252.0)
    f.v100[0, 0, 5:20] = 26000                    # a long over-voltage run on dt 0, phase a (meters 0, 9)
    f.v100[1, 2, 40:44] = 21000                   # a low-voltage run on dt 1, phase c
    for p in (C.EventParams(), C.EventParams(nominal_voltage_ln_v=250.0, over_voltage_pct=3.0, low_voltage_pct=3.0,
                                            voltage_persistence_s=0.0)):
        c = C.count_voltage_events(f, p)
        es = C.build_events(f, [], p, LINK, _rng())
        got = {"over": 0, "low": 0}
        for lg in es.log.values():
            for e in lg:
                got["over" if e.event_id in (C.EV_OVER_V, C.EV_OVER_V_END) else "low"] += 1
        assert c["log_entries"] == got and sum(got.values()) > 0
        assert c["meters_with_a_voltage_event"] == len(es.log)
