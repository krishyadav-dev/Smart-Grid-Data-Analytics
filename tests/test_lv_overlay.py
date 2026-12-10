"""Phase 3 LV overlay (Layer 1): topology, GIS, event realisation, meter-side stream (src/data_source/lv_overlay.py)."""

from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from src.data_source import config
from src.data_source import consumer_meters as CM
from src.data_source import lv_overlay as LV

ROOT = config.PROJECT_ROOT
V2 = ROOT / "results" / "year_2024_v2"
needs_v2 = pytest.mark.skipif(not (V2 / "households.parquet").exists(), reason="dataset v2 cache not present")


@pytest.fixture(scope="module")
def settings():
    return LV.load_settings()


@pytest.fixture(scope="module")
def topo(settings):
    if not (V2 / "households.parquet").exists():
        pytest.skip("dataset v2 cache not present")
    return LV.build_topology(settings=settings)


# -------------------------------------------------------------------------------------------------- topology
def test_pillar_rule(settings):
    p = settings["pillars"]
    assert LV.pillar_choice(LV.rated_lv_current_a(160), p) == ("C-1",)
    assert LV.pillar_choice(LV.rated_lv_current_a(200), p) == ("B-1",)
    assert LV.pillar_choice(LV.rated_lv_current_a(315), p) == ("A-1",)
    assert LV.pillar_choice(LV.rated_lv_current_a(500), p) == ("A-1",)
    assert LV.pillar_choice(LV.rated_lv_current_a(630), p) == ("B-1", "C-1", "C-1")


@needs_v2
def test_mapping_equals_gate(topo):
    gate = json.loads((ROOT / "results" / "final" / "phase3_gate.json").read_text(encoding="utf-8"))
    for m in gate["mapping"]:
        d = topo.devices[topo.devices.dt == m["dt"]]
        types = [g.pillar_type.iloc[0] for _, g in d.groupby("pillar", sort=True)]
        assert types == m["choice_rule"]["pillars"]
    assert len(topo.circuits) == 102 and len(topo.incomers) == 25


@needs_v2
def test_households_keep_phase_and_balance(topo):
    hh = pd.read_parquet(V2 / "households.parquet", columns=["household", "dt", "lv_phase"])
    t = topo.truth
    assert list(t.household) == list(hh.household)
    assert (t.phase.to_numpy() == hh.lv_phase.to_numpy()).all()          # nothing redrawn
    assert (t.dt.to_numpy() == hh.dt.to_numpy()).all()
    dev = topo.devices.set_index("device")
    assert (dev.dt.loc[t.circuit].to_numpy() == t.dt.to_numpy()).all()  # a circuit of the household's own DT
    # per DT and phase: counts proportional to fuse rating (largest remainder: within 1)
    for (d, ph), g in t.groupby(["dt", "phase"]):
        circ = topo.circuits[topo.circuits.dt == d]
        n = g.circuit.value_counts().reindex(circ.device, fill_value=0).to_numpy()
        w = circ.rating_a.to_numpy(float)
        assert np.all(np.abs(n - len(g) * w / w.sum()) < 1.0 + 1e-9)


@needs_v2
def test_topology_deterministic(settings, topo):
    again = LV.build_topology(settings=settings)
    pd.testing.assert_frame_equal(again.truth, topo.truth)


@needs_v2
def test_a1_has_two_sections(topo):
    a1 = topo.devices[(topo.devices.pillar_type == "A-1") & (topo.devices.kind == "incomer")]
    assert (a1.groupby("pillar").size() == 2).all()
    assert (topo.circuits[topo.circuits.pillar_type == "A-1"].groupby("incomer").size() == 3).all()


# -------------------------------------------------------------------------------------------------- GIS
@needs_v2
def test_gis_coupled_and_within_dt(settings, topo):
    dr = LV.gis_draws(len(topo.truth), settings)
    g0, g5, g10 = (LV.gis_table(topo, r, dr) for r in (0.0, 0.05, 0.10))
    assert (g0.circuit.to_numpy() == topo.truth.circuit.to_numpy()).all()
    wrong5 = g5.circuit.to_numpy() != topo.truth.circuit.to_numpy()
    wrong10 = g10.circuit.to_numpy() != topo.truth.circuit.to_numpy()
    assert not (wrong5 & ~wrong10).any()                                  # misplaced at 5 % => misplaced at 10 %
    assert (g10.circuit.to_numpy()[wrong5] == g5.circuit.to_numpy()[wrong5]).all()
    assert abs(wrong10.mean() - 0.10) < 0.02
    dev = topo.devices.set_index("device")
    assert (dev.dt.loc[g10.circuit].to_numpy() == topo.truth.dt.to_numpy()).all()
    assert "phase" not in g10.columns


# -------------------------------------------------------------------------------------------------- protection
def _ev_row(**kw):
    base = {c: 0.99 for c in LV.U_COLS}
    base.update(lv_event=0, cls="lv", t_fault=pd.Timestamp("2024-03-01 10:00:00"), u_dt=0.0, hv_fault=np.nan)
    base.update(kw)
    return pd.DataFrame([base])


@needs_v2
def test_slg_operates_one_link(settings, topo):
    m = LV.EventMember(p_busbar=0.0, fault_mix=(1.0, 0.0, 0.0), p_no_operation=0.0, p_upstream=0.0)
    out = LV.realise(_ev_row(u_kind=0.5, u_circ=0.0, u_ph=0.5, u_nonop=0.9, u_up=0.9), topo, m, settings)
    r = out.iloc[0]
    assert r.kind == "circuit" and r.phases == "b" and r.ftype == "SLG"
    rows = LV.dark_rows(topo, r.kind, r.device, r.phases)
    t = topo.truth.iloc[rows]
    assert (t.circuit == r.device).all() and (t.phase == "b").all()
    assert len(rows) == int(((topo.truth.circuit == r.device) & (topo.truth.phase == "b")).sum())


@needs_v2
def test_upstream_busbar_nonop_partial(settings, topo):
    m = LV.EventMember(p_busbar=0.0, fault_mix=(0.0, 0.0, 1.0), p_no_operation=0.0, p_upstream=0.5, p_partial=1.0)
    up = LV.realise(_ev_row(u_kind=0.9, u_up=0.1, u_partial=0.0, u_which=0.0), topo, m, settings).iloc[0]
    assert up.kind == "incomer" and up.upstream and up.phases == "bc"                   # one fewer link (a dropped)
    bus = LV.realise(_ev_row(u_kind=0.0), topo, replace(m, p_busbar=0.5, p_partial=0.0), settings).iloc[0]
    assert bus.kind == "incomer" and not bus.upstream and bus.phases == "abc"
    non = LV.realise(_ev_row(u_nonop=0.01), topo, replace(m, p_no_operation=0.05), settings).iloc[0]
    assert non.kind == "none" and not non.operated
    assert len(LV.dark_rows(topo, non.kind, non.device, non.phases)) == 0


@needs_v2
def test_p_upstream_nominal_per_pair_and_voltage(settings, topo):
    m = LV.nominal_member(settings)
    assert LV._p_up("100/250", "v400", m, settings) == 0.0
    assert LV._p_up("250/400", "v230", m, settings) == 0.0
    assert LV._p_up("250/400", "v400", m, settings) == 0.1
    assert LV._p_up("250/250", "v230", m, settings) == 0.5
    assert LV._p_up("250/400", "v230", replace(m, p_upstream=0.25), settings) == 0.25


# -------------------------------------------------------------------------------------------------- meter side
def test_outage_meters_field_matches_dts():
    """The additive Outage.meters gives the same events as naming the DT (regression of build_events)."""
    n, days = 30, 2
    off = np.zeros((n, days), bool)
    off[3, 0] = True
    fleet = LV.DayMaskFleet(off, pd.Timestamp("2024-01-01"),
                            groups={"dt_a": np.arange(0, 15), "dt_b": np.arange(15, 30)})
    t = pd.Timestamp("2024-01-01 09:00:00")
    p, lk = CM.EventParams(), CM.LinkParams(loss_prob=0.2, attempts=3)
    a = CM.build_events(fleet, [CM.Outage(t, 600.0, ("dt_a",))], p, lk, rng=np.random.default_rng(1),
                        voltage_events=False)
    b = CM.build_events(fleet, [CM.Outage(t, 600.0, None, meters=tuple(range(15)))], p, lk,
                        rng=np.random.default_rng(1), voltage_events=False)
    assert a.pushes == b.pushes and a.log == b.log
    assert 3 not in a.log                                                  # offline that day: records nothing


@needs_v2
def test_stream_dt_last_gasp_and_logs(settings, topo):
    t0 = pd.Timestamp("2024-01-01")
    out = pd.DataFrame([{"lv_event": 0, "part": "main", "cls": "dt", "kind": "dt", "device": "dt_652_1",
                         "phases": "abc", "t_op": pd.Timestamp("2024-01-05 12:00:00"), "duration_s": 600.0,
                         "operated": True}])
    off = np.zeros((len(topo.truth), 366), bool)
    st = LV.build_stream(out, topo, off, t0, CM.EventParams(), CM.LinkParams(), 0.0, settings)
    dtp = st.pushes[st.pushes.src == "dt"]
    assert list(dtp.dt) == ["dt_652_1"] and (dtp.bit == 85).all()
    lg = st.pushes[(st.pushes.src == "c") & (st.pushes.bit == 85)]
    assert set(lg.row) == set(LV.dark_rows(topo, "dt", "dt_652_1", "abc"))
    assert (st.logs.available_at == pd.Timestamp("2024-01-06")).all()
    st_all_lost = LV.build_stream(out, topo, off, t0, CM.EventParams(), CM.LinkParams(), 1.0, settings)
    assert not (st_all_lost.pushes.src == "dt").any()


@needs_v2
def test_real_offline_mask_matches_ami_export():
    m = LV.real_offline_mask()
    ami = pd.read_parquet(V2 / "ami" / "ami_2024-01.parquet")
    ts = pd.DatetimeIndex(ami.pop("timestamp"))
    x = ami.to_numpy(np.float64, na_value=np.nan)
    day = (ts.normalize() - pd.Timestamp("2024-01-01")).days.to_numpy()
    for d in range(31):
        null_day = np.isnan(x[day == d]).all(axis=0)
        assert (null_day == m[:, d]).all()
