"""Phase 5 (owner decision D7): the analytics alert document, its JSONL sink and its MQTT topic."""

import json

import pytest

from src.analytics import alerts as A
from src.ingestion import topics

FEEDER = "ieee13_11kv"


def alert(**kw):
    base = dict(feeder_id=FEEDER, alert_id="fault-1", kind="fault", stage="detected",
                t_sim="2024-03-11T10:00:00+05:30", title="t", detail={"meter": "m10"},
                engine={"name": "fault"})
    base.update(kw)
    return A.make_alert(**base)


def test_topic_and_parse():
    t = topics.analytics_alert(FEEDER)
    assert t == "sg/v2/ieee13_11kv/analytics/alert"
    pt = topics.parse(t)
    assert pt.kind == "analytics_alert" and pt.feeder_id == FEEDER
    # the other topics still parse as before
    assert topics.parse(topics.validated(FEEDER, "m11")).kind == "validated"
    assert topics.parse(topics.telemetry(FEEDER, "m11")).kind == "telemetry"
    assert topics.parse(topics.dlq(FEEDER)).kind == "dlq"


def test_make_alert_required_fields_and_caveat():
    a = alert(caveat="read the precision next to the accuracy")
    assert all(k in a for k in A.REQUIRED) and a["caveat"].startswith("read")
    assert a["schema_version"] == "2.1"
    assert "caveat" not in alert()


@pytest.mark.parametrize("bad", [dict(kind="theft"), dict(stage="x"), dict(severity="fatal")])
def test_bad_enums_are_refused(bad):
    with pytest.raises(ValueError):
        alert(**bad)


@pytest.mark.parametrize("field", A.FORBIDDEN_FIELDS)
def test_truth_like_fields_are_refused_even_nested(field):
    with pytest.raises(ValueError, match="forbidden"):
        alert(detail={"zone": {"inner": {field: 1}}})


def test_nan_is_refused():
    with pytest.raises(ValueError):
        alert(detail={"x": float("nan")})


def test_jsonl_sink_numbers_appends_and_resumes(tmp_path):
    p = tmp_path / "sub" / "alerts.jsonl"
    s = A.JsonlSink(p, truncate=True)
    a1 = s(alert(alert_id="a"))
    a2 = s(alert(alert_id="a", stage="classified"))
    assert (a1["seq"], a2["seq"]) == (1, 2)
    rows = A.read_jsonl(p)
    assert [r["stage"] for r in rows] == ["detected", "classified"] and rows[1]["seq"] == 2
    s2 = A.JsonlSink(p)                                     # a restarted runner continues the numbering
    assert s2(alert(alert_id="b"))["seq"] == 3
    assert [r["seq"] for r in A.read_jsonl(p, tail=2)] == [2, 3]


def test_read_jsonl_ignores_a_half_written_last_line(tmp_path):
    p = tmp_path / "a.jsonl"
    p.write_text(json.dumps(alert()) + "\n" + '{"alert_id": "half', encoding="utf-8")
    assert len(A.read_jsonl(p)) == 1
    assert A.read_jsonl(tmp_path / "none.jsonl") == []


def test_mqtt_sink_publishes_on_the_alert_topic_qos1():
    class Fake:
        def __init__(self):
            self.sent = []

        def publish(self, topic, payload, qos):
            self.sent.append((topic, json.loads(payload), qos))

    c = Fake()
    sink = A.MqttSink("x", 0, FEEDER, client=c)
    sink(alert())
    topic, doc, qos = c.sent[0]
    assert topic == topics.analytics_alert(FEEDER) and qos == 1 and doc["alert_id"] == "fault-1"


def test_bus_fans_out_and_passes_the_numbered_copy(tmp_path):
    class Fake:
        def __init__(self):
            self.docs = []

        def publish(self, topic, payload, qos):
            self.docs.append(json.loads(payload))

    c = Fake()
    bus = A.AlertBus(A.JsonlSink(tmp_path / "a.jsonl", truncate=True), A.MqttSink("x", 0, FEEDER, client=c))
    bus.emit(alert())
    assert c.docs[0]["seq"] == 1 and bus.emitted[0]["seq"] == 1
