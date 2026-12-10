"""Phase 5 (owner decision D7), live: an alert published by the Layer 3 sink reaches a subscriber through a real
Mosquitto broker on the analytics alert topic."""

import pytest

from src.analytics import alerts as A
from src.ingestion import topics

FEEDER = "ieee13_11kv"


@pytest.mark.live
def test_live_alert_reaches_a_subscriber_through_the_broker(tmp_path):
    from devstack import Recorder, Stack, wait_for
    st = Stack()
    try:
        st.start_broker()
        rec = Recorder(st.mqtt_port, topic=topics.analytics_alert(FEEDER))
        sink = A.MqttSink("127.0.0.1", st.mqtt_port, FEEDER)
        wait_for(lambda: sink.client.is_connected(), 10, what="alert publisher")
        sink(A.make_alert(FEEDER, "live-1", "fault", "detected", "2024-03-11T10:00:00+05:30", "t", {}))
        wait_for(lambda: rec.snapshot(), 10, what="the alert")
        got = rec.snapshot()[0]
        assert got.topic == topics.analytics_alert(FEEDER) and got.json()["alert_id"] == "live-1"
        sink.close()
        rec.close()
    finally:
        st.close()
