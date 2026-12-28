"""F7: IEEE 123-node feeder build, rules and the engine topology binding."""

from __future__ import annotations

import logging
import math
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest
import yaml

from src.data_source import faults as F
from src.revision import f7_feeder as G
from src.revision import f7_ieee123_data as D
from src.revision import f7_run as R

ROOT = Path(__file__).resolve().parents[2]
warnings.filterwarnings("ignore")
logging.getLogger("src.data_source").setLevel(logging.WARNING)


@pytest.fixture(scope="module")
def net123():
    return G.build_network_b()


@pytest.fixture(scope="module")
def net13():
    from src.data_source.feeder_model import build_network
    return build_network("B")


def test_zone_rule_reproduces_platform_zones(net13):
    doc = yaml.safe_load((ROOT / "config" / "zones.yaml").read_text(encoding="utf-8"))
    tree = {str(k): str(v) for k, v in doc["feeder_tree"].items()}
    part = G.zone_partition(tree, {("671", "692")}, G.dt_load_kva(net13))
    got = [sorted(b) for _, _, b in part["zones"]]
    want = [sorted(str(x) for x in z["buses"]) for z in doc["zones"]]
    assert got == want                       # same partition in the same order (A..G)


def test_zone_rule_derived_tree_matches_config_on_13node(net13):
    """The tree derived from the 13-node network (lines + closed switches) gives the same zones as the
    hand-written config/zones.yaml once 634 (XFM-1 LV, a DT LV bus in Stage B) is attached to 633."""
    parent, sw = G.feeder_tree(net13)
    parent = {c: ("650" if p == "RG60" else p) for c, p in parent.items() if c != "RG60"}
    parent["634"] = "633"
    sw = {(("650" if p == "RG60" else p), c) for p, c in sw if c != "RG60"}
    part = G.zone_partition(parent, sw, G.dt_load_kva(net13))
    doc = yaml.safe_load((ROOT / "config" / "zones.yaml").read_text(encoding="utf-8"))
    assert [sorted(b) for _, _, b in part["zones"]] == [sorted(str(x) for x in z["buses"]) for z in doc["zones"]]


def test_123_network_build(net123):
    names = set(net123.bus.name.astype(str))
    assert {"650", "RG60", "1", "114", "300", "450"} <= names
    assert not ({"150", "149", "610", "251", "350", "451"} & names)
    assert F.HEAD_LINE in set(net123.line.name)
    assert len(net123.line) == 118
    d = net123["dts"]
    assert len(d) == len(D.SPOT_LOADS) == 85
    assert abs(d[["p_a_kw", "p_b_kw", "p_c_kw"]].to_numpy().sum() - 3490.0) < 1e-6
    assert set(d.rating_kva) <= set(G.SB.IS1180_RATINGS_KVA)
    assert len(F.fault_buses(net123)) == 122
    assert all(v["equal_605"] for v in G.check_605_identity().values())


def test_single_phase_lateral_uses_605_rule(net123):
    ln = net123.line[net123.line.name == "Line_9_14"].iloc[0]
    sp = G.SB.config_605_three_phase(50.0)
    assert math.isclose(ln.r_ohm_per_km, sp.r1_ohm_per_km) and math.isclose(ln.x0_ohm_per_km, sp.x0_ohm_per_km)
    assert math.isclose(ln.length_km, 425 * G.FT_TO_KM * G.SB.LENGTH_FACTOR)


def test_oltc_uses_rg1_settings(net123):
    c = net123["oltc"].iloc[0]
    assert math.isclose(c.set_point_pu, 1.0) and math.isclose(c.half_band_pu, 1.0 / 120)
    z = complex(3.0, 7.5) * 20 / 700 * (11 / 4.16) ** 2
    assert math.isclose(c.r_ldc_ohm, z.real) and math.isclose(c.x_ldc_ohm, z.imag * 50 / 60)


def test_sc_source_matches_published_thevenin():
    import pandapower as pp
    net = G.build_sc_network()
    pp.runpp_3ph(net)
    sn = F.build_sequence_network(net)
    z0, z1, _ = F.thevenin_ohm(sn, net, "650")
    k = (4.16 / 115.0) ** 2
    zsub = complex(0.01, 0.08) * 4.16 ** 2 / 5.0
    assert abs(z1 - (D.SC_Z1_OHM * k + zsub)) / abs(z1) < 0.01


def test_zone_table_covers_every_fault_bus(net123):
    zt, part = G.zone_table(net123)
    zone_of = part["zone_of"]
    assert all(b in zone_of for b in F.fault_buses(net123))
    assert zone_of["650"] == zone_of["1"] == "Z01"
    assert len({z for z, _, _ in part["zones"]}) == len(part["zones"])


def test_profile_rule_shapes(net123):
    assert G.profile_map(net123)[:14] == list(range(13)) + [0]
    prof = {"fp": np.ones((2, 13, 3)), "fq": np.ones((2, 13, 3)) * 0.5}
    p, q = G.dt_loads_at(net123, prof, 1)
    d = net123["dts"]
    assert np.allclose(p, d[["p_a_kw", "p_b_kw", "p_c_kw"]].to_numpy())
    assert np.allclose(q, 0.5 * d[["q_a_kvar", "q_b_kvar", "q_c_kvar"]].to_numpy())


def test_binding_reproduces_unbound_engine_on_13node(net13):
    """Bound to the 13-node roster and zones, the engine path gives the same events as unbound."""
    from src.analytics import evaluate as V
    from src.analytics import fault_engine as E
    from src.analytics import meters as M
    from src.analytics import zones as Z
    from src.ingestion.config import load_meters
    p = ROOT / "results" / "layer3_v2" / "fault" / "batch" / "bursts.jsonl.gz"
    if not p.exists():
        pytest.skip("stored v2 burst documents absent")
    docs = V.read_docs(p)
    ids = sorted({int(d["event_id"]) for d in docs})[:12] + sorted({int(d["event_id"]) for d in docs})[-6:]
    docs = V.select_docs(docs, ids)
    params = E.load_params(ROOT / "config" / "layer3_params_v2.yaml")
    ev0, _ = E.run_batch(docs, params)
    rec0 = [e.record() for e in ev0]
    zt = Z.load()
    dtb = Z.dt_bus()
    with R.topology(zt, load_meters(), dtb):
        ev1, _ = E.run_batch(docs, params)
    assert [e.record() for e in ev1] == rec0
    assert M.meter("m10").role == "feeder_head"           # restored after the block


def test_pipeline_round_trip_one_quiet_window(net123, tmp_path):
    topo = R.Topology(net123)
    prof = {"fp": np.full((1, 13, 3), 0.5), "fq": np.full((1, 13, 3), 0.5),
            "tap13": np.array([0.0]), "steps": __import__("pandas").DatetimeIndex(["2024-03-01 12:00"])}
    import pandas as pd
    ev = pd.DataFrame([{"event_id": 1, "kind": "quiet", "step": pd.Timestamp("2024-03-01 12:00"), "offset_s": 10.0,
                        "bus": "", "ftype": "none", "phases": "", "rf_model": "", "rf_ohm": np.nan}])
    phys = {m.load_id for m in topo.meters_file.meters}
    bursts, sim = R.simulate(net123, G.relay_from_peak(175.0), ev, prof, physical=phys)
    assert len(bursts) == 86
    docs = R.burst_documents(bursts, tmp_path / "e.npz", topo.meters_file, "f7-test")
    assert len(docs) == 86
    from src.analytics import fault_engine as E
    with topo.bind():
        events, an = E.run_batch(docs, E.load_params(ROOT / "config" / "layer3_params_v2.yaml"),
                                 R.engine_relay(G.relay_from_peak(175.0)))
    assert events == [] and len(an) == 86


def test_mcnemar_one_sided():
    assert R.mcnemar_one_sided(0, 0) == 1.0
    assert math.isclose(R.mcnemar_one_sided(5, 0), 1 / 32)


def test_transcription_matches_official_files():
    if not (ROOT / "docs" / "References" / "revision" / "f7" / "csv").exists():
        pytest.skip("reference files absent")
    rc = subprocess.run([sys.executable, str(ROOT / "scripts" / "revision_f7_transcribe.py"), "--check"],
                        capture_output=True, text=True, cwd=ROOT)
    assert rc.returncode == 0, rc.stdout + rc.stderr
