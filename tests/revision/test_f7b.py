"""F7b: zone margins from the network model (round 2 of F7)."""

from __future__ import annotations

import json
import logging
import warnings
from pathlib import Path

import numpy as np
import pytest

from src.revision import f7_feeder as G
from src.revision import f7_run as R
from src.revision import f7b_zone as ZR

ROOT = Path(__file__).resolve().parents[2]
warnings.filterwarnings("ignore")
logging.getLogger("src.data_source").setLevel(logging.WARNING)


@pytest.fixture(scope="module")
def m13():
    from src.data_source.feeder_model import build_network
    net = build_network("B")
    geo = ZR.geometry_current()
    r = ZR.model_ratios(net)
    return net, geo, r, ZR.ModelMargins.from_ratios(r, geo)


@pytest.fixture(scope="module")
def m123():
    net = G.build_network_b()
    topo = R.Topology(net)
    with topo.bind():
        geo = ZR.geometry_current()
        r = ZR.model_ratios(net)
    return net, topo, geo, r, ZR.ModelMargins.from_ratios(r, geo)


def test_geometry_matches_engine_zone_lookups(m13):
    from src.analytics import zones as Z
    _, geo, _, _ = m13
    for m, b in geo.meter_bus.items():
        assert b == Z.bus_of_meter(m)
        assert geo.zone[b] == Z.zone_of_meter(m)
    buses = list(geo.meter_bus.values())
    assert geo.cun(buses[:3]) == Z.common_upstream_node(buses[:3])


def test_f6_separation_reproduced_on_13node(m13):
    from src.revision import f1_rules as F1
    net, geo, r, _ = m13
    want = F1.zone_separations(net)
    got = ZR.f6_separations(r, geo)
    assert set(want) == set(got)
    assert all(abs(want[k] - got[k]) < 1e-9 for k in want)


def test_f6_separation_reproduced_on_123node(m123):
    from src.revision import f1_rules as F1
    net, topo, geo, r, _ = m123
    with topo.bind():
        want = F1.zone_separations(net)
    got = ZR.f6_separations(r, geo)
    assert all(abs(want[k] - got[k]) < 1e-9 for k in want)
    assert min(got, key=got.get) == "160"           # the cause of F6's near-zero eps (round-1 build_checks)


def test_corrected_separation_equals_f6_on_13node(m13):
    _, _, _, mm = m13
    assert mm.detail["hi_min_bus"] == "675"
    assert abs(mm.detail["hi_min"] - 0.05524570994498401) < 1e-9   # F1 dev curves zone_curves.separations.base


def test_switch_fused_buses_not_limiting_on_123(m123):
    *_, mm = m123
    assert mm.intervals["160"]["hi"] > 0.1 and mm.intervals["152"]["hi"] > 0.05
    assert mm.detail["hi_min_bus"] not in ("160", "152")


@pytest.mark.parametrize("which", ["m13", "m123"])
def test_f7b_exact_on_model_dips(which, request):
    """With the model ratios as dips (ideal radial model), F7b answers the zone of every fault bus."""
    fx = request.getfixturevalue(which)
    geo, r, mm = fx[-3], fx[-2], fx[-1]
    for k, rk in r.items():
        dips = {m: 50.0 * rk[b] for m, b in geo.meter_bus.items()}
        assert ZR.answer_f7b(dips, geo, mm)["zone"] == geo.zone[k], k


def test_answer_abs_is_engine_locate(m13):
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    _, geo, _, _ = m13
    docs = V.read_docs(ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz")
    split = V.load_split(ROOT / "config" / "fault_split.yaml")
    docs = V.select_docs(docs, split["faults_tune"][:30])
    params = E.load_params(ROOT / "config" / "layer3_params_v2.yaml")
    events, _ = E.run_batch(docs, params, E.load_relay(ROOT / "config" / "relay.yaml"))
    n = 0
    for ev in events:
        dts = {a.meter_id: a.dip_pp for a in ev.members if a.role == "dt"}
        if dts:
            assert ZR.answer_abs(dts, geo, params.delta_pp) == (ev.zone, ev.zone_node)
            n += 1
    assert n >= 20


def test_mcnemar_and_power():
    assert ZR.mcnemar_one_sided(14, 7) == R.mcnemar_one_sided(14, 7)
    assert abs(ZR.mcnemar_one_sided(14, 7) - 0.09462356567382812) < 1e-12     # round-1 criteria.json C3
    assert ZR.power_mcnemar(0.05, 0.05, 100) < 0.06                          # no effect: at most alpha
    assert ZR.power_mcnemar(0.15, 0.0, 100) > 0.99


def test_noisy_bursts_zero_noise_is_identity(tmp_path):
    from src.data_source import meter_server as ms
    from src.revision import f7b_data as D
    t = np.datetime64("2024-03-01T10:00")
    b = [{"trigger": str(t), "load_id": "x", "event_id": 1, "t_start": str(t), "v": np.ones((5, 3)) * 230.0,
          "i": np.ones((5, 3)), "v_base_ln_v": 230.0, "phases": "abc"}]
    ms.save_event_file(tmp_path / "e.npz", b)
    out = D.noisy_bursts(tmp_path / "e.npz", 0.0, None)
    assert np.array_equal(out[0]["v"], b[0]["v"]) and out[0]["event_id"] == 1
    out = D.noisy_bursts(tmp_path / "e.npz", 1.0, np.random.default_rng(0))
    assert not np.array_equal(out[0]["v"], b[0]["v"]) and (out[0]["v"] >= 0).all()


def test_stream_names_are_new():
    """No f7b stream name was used in round 1 (round-1 streams: revision.f7.*)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("revision_f7b", ROOT / "scripts" / "revision_f7b.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    names = [S.SEALED_STREAM_123, S.SEALED_STREAM_13, S.DEV_STREAM_123, S.DEV_STREAM_13]
    assert all(n.startswith("revision.f7b.") for n in names)
    assert len(set(names)) == len(names)
    r1 = json.loads((ROOT / "results" / "revision" / "f7" / "preregistration.json").read_text(encoding="utf-8"))
    assert r1["draw"]["stream"] not in names
