"""Layer 2, consumer-meter (AMI) path, schema 2.1: wire codec, data-model map, messages, topics, the listener's
validation, the head-end core, and the regression guard on the existing 14-meter path."""

from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.data_source import consumer_meters as C
from src.data_source.ami_field import FieldResponder
from src.ingestion import ami_wire as W
from src.ingestion import schema as S
from src.ingestion import topics
from src.ingestion.ami_map import AmiMap, AmiRoster
from src.ingestion.config import ListenerSettings, load_meters
from src.ingestion.hes import HesCore, HesError
from src.ingestion.listener.service import ListenerService
from src.ingestion.schema import RejectReason
from tests.ami_helpers import T0, make_fleet, write_roster

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 1, 6, 0, 0, tzinfo=timezone.utc)


# ---- wire -----------------------------------------------------------------------------------------------------------

def test_frame_round_trip_and_length_prefix():
    data = W.encode_frame(W.PUSH, {"meter": "c00001", "esw": "0" * 32}, b"\x01\x02")
    f = W.decode_frame(data)
    assert (f.type, f.header["meter"], f.blob) == (W.PUSH, "c00001", b"\x01\x02") and f.name == "PUSH"
    with pytest.raises(ValueError):
        W.decode_frame(data[:-1])


def test_profile_blob_keeps_the_no_data_sentinel():
    wh = np.array([[0, 1031, W.U16_MISSING], [5, 6, 7]], np.uint16)
    v = np.array([[25000, 25215, W.U16_MISSING], [1, 2, 3]], np.uint16)
    a, b = W.unpack_profile(W.pack_profile(wh, v), 2, 3)
    assert np.array_equal(a, wh) and np.array_equal(b, v)
    with pytest.raises(ValueError):
        W.unpack_profile(W.pack_profile(wh, v), 2, 4)


def test_daily_blob_is_float32_exact_with_nan():
    x = np.array([1.2345678, np.nan, 1031.9999], np.float32)
    y = W.unpack_daily(W.pack_daily(x), 3)
    assert np.array_equal(np.nan_to_num(x, nan=-1), np.nan_to_num(y, nan=-1)) and y.dtype == np.float32


def test_esw_hex_is_128_bit():
    h = W.esw_hex([85])
    assert len(h) == 32 and W.esw_int(h) == 1 << 85 and W.esw_hex([85, 86]) != h
    with pytest.raises(ValueError):
        W.esw_hex([128])


# ---- data-model map ----------------------------------------------------------------------------------------------------

def test_ami_map_objects_cite_is_15959_codes():
    m = AmiMap.load()
    o = m.raw["objects"]
    assert o["block_load_profile"]["obis"] == "1.0.99.1.0.255" and o["average_voltage"]["obis"] == "1.0.12.27.0.255"
    assert o["block_energy_kwh_import"]["obis"] == "1.0.1.29.0.255" and o["daily_load_profile"]["obis"] == "1.0.99.2.0.255"
    assert o["event_push_setup"]["obis"] == "0.4.25.9.0.255"          # Amendment No. 1, not 0.0.25.9.5.255
    assert o["event_status_word"]["obis"] == "0.0.94.91.18.255" and m.schema_version == "2.1"
    assert m.meter_id("hh_00042") == "c00042" and m.interval_minutes == 15


def test_roster_matches_the_consumer_index_and_has_no_phase():
    r = AmiRoster.load()
    assert len(r) == 5824 and len(r.groups) == 13 and sum(map(len, r.groups.values())) == 5824
    assert r.meter_ids[0] == "c00001" and r.dt["c00001"] == "dt_675_1"
    assert "lv_phase" not in Path(ROOT / "config" / "consumer_roster_v2.csv").read_text().splitlines()[0]
    idx = ROOT / "results" / "layer3_v2" / "ntl" / "consumer_index.parquet"
    if idx.exists():
        d = pd.read_parquet(idx)
        amap = AmiMap.load()
        assert [amap.meter_id(h) for h in d.household] == r.meter_ids
        assert list(d.dt) == [r.dt[m] for m in r.meter_ids]


# ---- schema 2.1 ------------------------------------------------------------------------------------------------------------

def test_ami_schema_file_is_up_to_date_and_telemetry_schema_untouched():
    on_disk = json.loads(S.AMI_SCHEMA_PATH.read_text(encoding="utf-8"))
    assert on_disk == S.build_ami_json_schema()
    assert json.loads(S.SCHEMA_PATH.read_text(encoding="utf-8")) == S.build_json_schema()
    assert S.SCHEMA_VERSION == "2.0" and S.AMI_SCHEMA_VERSION == "2.1"
    assert S.SUPPORTED_SCHEMA_VERSIONS == {"2.0", "2.1"}


def _ami_docs(tmp_path):
    f = make_fleet(n=12, n_days=1)
    roster = write_roster(tmp_path / "r.csv", f)
    es = C.build_events(f, [C.Outage(T0 + pd.Timedelta(minutes=60, seconds=7), 1800.0)],
                        C.EventParams(nominal_voltage_ln_v=250.0), C.LinkParams(),
                        np.random.default_rng(1))
    return f, es, roster


@pytest.fixture()
def rig(tmp_path):
    f, es, roster = _ami_docs(tmp_path)
    resp = FieldResponder(f, es)
    core = HesCore("ieee13_11kv", AmiRoster.load(roster), run_id=uuid.UUID(int=7))
    core.handle(W.decode_frame(resp.hello(900.0, T0)), NOW)
    svc = ListenerService(ListenerSettings(mqtt_enabled=False, ami_roster_file=str(roster), _env_file=None), load_meters())
    return f, es, resp, core, svc


def _msg(core, resp, kind, t=T0 + pd.Timedelta(days=1), **kw):
    if kind == "profile":
        req = core.request_profile(kw.get("group", "dt_634_1"), kw.get("lo", 0), kw.get("n", 4))
    elif kind == "daily":
        req = core.request_daily(kw.get("group", "dt_634_1"), "2024-03-11")
    else:
        req = core.request_log(kw.get("group", "dt_634_1"))
    out = core.handle(W.decode_frame(resp.respond(W.decode_frame(req), t)), NOW)
    return out


def _send(svc, out):
    return svc.handle(out.topic, out.model.to_wire(), NOW)


def test_valid_messages_are_accepted_and_values_untouched(rig):
    f, es, resp, core, svc = rig
    for kind in ("profile", "daily", "log"):
        for o in _msg(core, resp, kind):
            r = _send(svc, o)
            assert len(r) == 1 and "/validated_ami_" in r[0].topic
            doc = json.loads(r[0].payload)
            assert doc["ingest"]["ingest_seq"] > 0
            sent = json.loads(o.model.to_wire())
            doc.pop("ingest")
            assert doc == sent                                   # nothing altered, no flag added
    p = json.loads(_send(svc, _msg(core, resp, "profile", lo=4)[0])[0].payload)
    assert p["quality"]["flags"] == [] and len(p["meters"]) == 4
    assert svc.stats()["ami"]["accepted"]["profile"] == 2 and svc.stats()["rejected"] == 0
    assert svc.hub.published == 2 + 1 + 4                    # two profiles, one daily, four per-meter logs


def test_event_push_is_accepted_and_decoded(rig):
    f, es, resp, core, svc = rig
    p = es.pushes[0]
    out = core.handle(W.decode_frame(resp.push_frame(p)), NOW)[0]
    r = _send(svc, out)
    doc = json.loads(r[0].payload)
    assert r[0].topic.endswith(f"/validated_ami_event/{f.ids[p.meter]}")
    assert doc["bits"] == [85] and doc["event_ids"] == [101] and doc["group_id"] == f.dt_names[f.dt_idx[p.meter]]
    assert doc["push_setup_obis"] == "0.4.25.9.0.255" and doc["esw"] == W.esw_hex([85])


def test_duplicates_are_rejected(rig):
    f, es, resp, core, svc = rig
    o = _msg(core, resp, "profile")[0]
    assert "validated" in _send(svc, o)[0].topic
    r = _send(svc, o)
    assert r[0].topic.endswith("/dlq") and json.loads(r[0].payload)["reason"] == "DUPLICATE"
    push = core.handle(W.decode_frame(resp.push_frame(es.pushes[0])), NOW)[0]
    _send(svc, push)
    assert json.loads(_send(svc, push)[0].payload)["reason"] == "DUPLICATE"
    log = _msg(core, resp, "log")[0]
    _send(svc, log)
    assert json.loads(_send(svc, log)[0].payload)["reason"] == "DUPLICATE"
    d = _msg(core, resp, "daily")[0]
    _send(svc, d)
    assert json.loads(_send(svc, d)[0].payload)["reason"] == "DUPLICATE"


def _reason(svc, topic, doc):
    r = svc.handle(topic, json.dumps(doc).encode(), NOW)
    assert r[0].topic.endswith("/dlq"), r[0].topic
    return json.loads(r[0].payload)["reason"]


def test_tampered_messages_are_rejected_with_a_reason(rig):
    f, es, resp, core, svc = rig
    o = _msg(core, resp, "profile")[0]
    doc, topic = json.loads(o.model.to_wire()), o.topic
    bad = copy.deepcopy(doc); bad["meters"][0]["energy_wh"].pop()
    assert _reason(svc, topic, bad) == "SCHEMA_INVALID"                      # list lengths differ from n_blocks
    bad = copy.deepcopy(doc); bad["meters"][0]["meter_id"] = "c00002"
    assert _reason(svc, topic, bad) == "UNKNOWN_METER"                       # c00002 is not in group dt_634_1
    bad = copy.deepcopy(doc); bad["meters"][1]["meter_id"] = bad["meters"][0]["meter_id"]
    assert _reason(svc, topic, bad) == "SCHEMA_INVALID"                      # a meter twice
    bad = copy.deepcopy(doc); bad["schema_version"] = "3.0"
    assert _reason(svc, topic, bad) == "UNSUPPORTED_SCHEMA_VERSION"
    bad = copy.deepcopy(doc); bad["group_id"] = "dt_671_1"
    assert _reason(svc, topic, bad) == "SCHEMA_INVALID"                      # topic and payload disagree
    bad = copy.deepcopy(doc); bad["extra"] = 1
    assert _reason(svc, topic, bad) == "SCHEMA_INVALID"
    bad = copy.deepcopy(doc); bad["t_first_end"] = "2024-03-11T00:15:00Z"
    assert _reason(svc, topic, bad) == "SCHEMA_INVALID"                      # not IST
    bad = copy.deepcopy(doc); bad["interval_min"] = 30
    assert _reason(svc, topic, bad) == "SCHEMA_INVALID"
    bad = copy.deepcopy(doc); bad["group_id"] = "dt_999_9"
    assert _reason(svc, topics.ami("ieee13_11kv", "profile", "dt_999_9"), bad) == "UNKNOWN_METER"
    assert svc.handle(topic, b"{not json", NOW)[0].topic.endswith("/dlq")
    assert svc.stats()["ami"]["rejected"]["MALFORMED_JSON"] == 1


def test_event_with_inconsistent_decoding_is_rejected(rig):
    f, es, resp, core, svc = rig
    o = core.handle(W.decode_frame(resp.push_frame(es.pushes[0])), NOW)[0]
    doc = json.loads(o.model.to_wire())
    doc["event_ids"] = [102]
    assert _reason(svc, o.topic, doc) == "SCHEMA_INVALID"
    doc = json.loads(o.model.to_wire()); doc["meter_id"] = "c99999"
    assert _reason(svc, topics.ami("ieee13_11kv", "event", "c99999"), doc) == "UNKNOWN_METER"


def test_impossible_values_are_flagged_not_clipped(rig):
    f, es, resp, core, svc = rig
    o = _msg(core, resp, "profile")[0]
    doc = json.loads(o.model.to_wire())
    doc["meters"][0]["energy_wh"][0] = -5
    doc["meters"][1]["voltage_v"][1] = 0.0
    r = svc.handle(o.topic, json.dumps(doc).encode(), NOW)
    out = json.loads(r[0].payload)
    assert out["quality"]["flags"] == ["SUSPECT_RANGE"] and len(out["quality"]["suspect_meters"]) == 2
    assert out["meters"][0]["energy_wh"][0] == -5 and out["meters"][1]["voltage_v"][1] == 0.0       # untouched


def test_ami_path_off_by_default_sends_ami_to_the_dlq(rig):
    f, es, resp, core, _ = rig
    plain = ListenerService(ListenerSettings(mqtt_enabled=False, _env_file=None), load_meters())
    assert not plain.ami_enabled and plain.stats()["ami"] == {}
    o = _msg(core, resp, "profile")[0]
    r = plain.handle(o.topic, o.model.to_wire(), NOW)
    assert r[0].topic.endswith("/dlq") and json.loads(r[0].payload)["reason"] == "UNKNOWN_METER"
    assert plain.stats()["received"] == 0                                # the 14-meter counters are not touched


def test_existing_schema_2_0_message_still_validates_alongside(rig):
    f, es, resp, core, svc = rig
    golden = (ROOT / "tests" / "ingestion" / "golden" / "valid_three_phase.json").read_bytes()
    r = svc.handle("sg/v2/ieee13_11kv/m05/telemetry", golden, NOW)
    assert "/validated/" in r[0].topic and svc.stats()["accepted"] == 1


# ---- head-end core ------------------------------------------------------------------------------------------------------------

def test_hes_requires_hello_and_a_matching_roster(rig, tmp_path):
    f, es, resp, core, _ = rig
    fresh = HesCore("ieee13_11kv", AmiRoster.load(write_roster(tmp_path / "r2.csv", f)))
    with pytest.raises(HesError, match="HELLO"):
        fresh.handle(W.decode_frame(core.request_profile("dt_634_1", 0, 1) and resp.respond(
            W.decode_frame(core.request_profile("dt_634_1", 0, 1)), T0 + pd.Timedelta(days=1))), NOW)
    other = HesCore("ieee13_11kv", AmiRoster.load(write_roster(tmp_path / "r3.csv", make_fleet(n=15))))
    with pytest.raises(HesError, match="different meters"):
        other.handle(W.decode_frame(resp.hello(900.0, T0)), NOW)


def test_hes_requests_only_blocks_that_are_complete(rig):
    f, es, resp, core, _ = rig
    out = _msg(core, resp, "profile", t=T0 + pd.Timedelta(minutes=30), lo=0, n=4)       # 2 of 4 blocks done
    assert len(out) == 1 and out[0].model.n_blocks == 2
    assert _msg(core, resp, "profile", t=T0, lo=0, n=4) == []                            # nothing complete
    assert core.counters["empty_profile_reads"] == 1
    assert core.pending == {}                                                            # answered requests are settled


def test_block_stamps_are_period_ends(rig):
    f, es, resp, core, _ = rig
    m = _msg(core, resp, "profile", lo=8, n=2)[0].model
    assert m.t_first_end == datetime(2024, 3, 11, 2, 15, tzinfo=m.t_first_end.tzinfo) and m.t_first_end.utcoffset().total_seconds() == 19800


def test_unreachable_meters_are_flagged_partial(tmp_path):
    f = make_fleet(n=12, n_days=1, offline=[(0, 0)])
    roster = write_roster(tmp_path / "r.csv", f)
    es = C.build_events(f, [], C.EventParams(nominal_voltage_ln_v=250.0), C.LinkParams(), np.random.default_rng(1))
    resp = FieldResponder(f, es)
    core = HesCore("ieee13_11kv", AmiRoster.load(roster))
    core.handle(W.decode_frame(resp.hello(900.0, T0)), NOW)
    m = _msg(core, resp, "profile")[0].model
    assert m.quality.unreachable_meters == ["c00001"] and m.quality.flags == ["PARTIAL_READ"]
    assert m.meters[0].energy_wh == [None] * 4 and m.meters[0].voltage_v == [None] * 4


def test_unknown_pusher_is_published_for_the_listener_to_reject(rig):
    f, es, resp, core, svc = rig
    frame = W.encode_frame(W.PUSH, {"meter": "c99999", "setup": "0.4.25.9.0.255", "rtc": "2024-03-11T01:00:08+05:30",
                                    "esw": W.esw_hex([85])})
    out = core.handle(W.decode_frame(frame), NOW)[0]
    assert out.model.group_id == "unknown" and core.counters["push_unknown_meter"] == 1
    assert _send(svc, out)[0].topic.endswith("/dlq")


def test_log_reads_resume_after_the_last_sequence(rig):
    f, es, resp, core, svc = rig
    first = _msg(core, resp, "log", t=T0 + pd.Timedelta(minutes=70))
    assert first and all(o.model.entries[-1].seq == 1 for o in first)                  # only the Last Gasp so far
    second = _msg(core, resp, "log", t=T0 + pd.Timedelta(hours=3))
    assert second and all([e.seq for e in o.model.entries] == [2] for o in second)
    assert _msg(core, resp, "log", t=T0 + pd.Timedelta(hours=4)) == []


# ---- topics ------------------------------------------------------------------------------------------------------------------

def test_ami_topics_round_trip_and_do_not_collide():
    t = topics.ami("ieee13_11kv", "profile", "dt_671_1")
    assert t == "sg/v2/ieee13_11kv/ami/dt_671_1/profile"
    pt = topics.parse(t)
    assert (pt.kind, pt.meter_id) == ("ami_profile", "dt_671_1")
    assert topics.parse(topics.ami("ieee13_11kv", "event", "c00001")).kind == "ami_event"
    v = topics.validated_ami("ieee13_11kv", "eventlog", "c00001")
    assert topics.parse(v).kind == "validated_ami_eventlog" and topics.ami_filter("ieee13_11kv") == "sg/v2/ieee13_11kv/ami/+/+"
    # the existing topics parse exactly as before
    assert topics.parse("sg/v2/ieee13_11kv/m05/telemetry").kind == "telemetry"
    assert topics.parse("sg/v2/ieee13_11kv/validated_event/m05").kind == "validated_event"
    assert topics.parse("sg/v2/ieee13_11kv/ami/dt_671_1/bogus") is None
    with pytest.raises(ValueError):
        topics.ami("ieee13_11kv", "bogus", "x")


# ---- the existing 14-meter path is unchanged ----------------------------------------------------------------------------------

def test_existing_contract_files_and_documents_are_byte_identical_to_the_baseline():
    """Phase 2 regression (owner brief, acceptance): the files that define the 14-meter path, and the validated
    documents it produces for one day with a fault burst, are identical to the baseline taken before the change."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import phase2_regression as R
    base_file = R.BASELINE
    if not base_file.exists():
        pytest.skip("baseline file absent")
    base = json.loads(base_file.read_text(encoding="utf-8"))
    assert {f: R.sha((ROOT / f).read_bytes()) for f in R.FILES} == base["files"]
    if not (R.CACHE.exists() and R.EVENTS.exists()):
        pytest.skip("dataset v2 cache absent: only the file hashes were checked")
    assert R.docs_hash() == base["validated_documents"]


# ---- layering and leakage ------------------------------------------------------------------------------------------------------

def test_layer_2_ami_modules_import_nothing_from_layer_1():
    """Like the gateway: the head-end and the listener never import the simulation (``data_source``)."""
    for rel in ("src/ingestion/hes.py", "src/ingestion/ami_wire.py", "src/ingestion/ami_map.py",
                "src/ingestion/listener/ami_validation.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "data_source" not in text.replace("Layer 1", ""), rel


def test_the_leakage_guard_lists_the_consumer_meter_modules():
    from src.analytics import leakage as L
    assert {"consumer_meters", "ami_field"} <= set(L.LABEL_MODULES)
