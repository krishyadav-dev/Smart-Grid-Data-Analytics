"""F7 (paper revision, S18): fault detection, typing and zone location on the IEEE 123-node feeder.

Commands (run from the worktree root):

    python scripts/revision_f7.py build-checks   # network build, validation, rules -> results/revision/f7/build/
    python scripts/revision_f7.py prereg         # results/revision/f7/preregistration.{json,md}
    python scripts/revision_f7.py dryrun         # pipeline integrity on a throw-away stream (no scores kept)
    python scripts/revision_f7.py seal-and-score # ONCE, after tag revision-f7-cp1 (heavy queue)

Plan: results/final/revision/revision_fix_plan.md section F7.  Design notes: src/revision/f7_feeder.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_source import config  # noqa: E402
from src.data_source import faults as F  # noqa: E402
from src.revision import f7_feeder as G  # noqa: E402
from src.revision import f7_ieee123_data as D  # noqa: E402
from src.revision import f7_run as R  # noqa: E402

OUT = ROOT / "results" / "revision" / "f7"
BUILD = OUT / "build"
SEALED = OUT / "sealed"
PREREG_JSON = OUT / "preregistration.json"
TAG = "revision-f7-cp1"
YEAR_PEAK_TOP = 48
F1_PREREG = ROOT / "results" / "revision" / "f1" / "preregistration.json"
LOAD_VARIANT = 1.3

warnings.filterwarnings("ignore")
logging.basicConfig(level=logging.WARNING)


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    def default(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, complex):
            return {"re": o.real, "im": o.imag}
        if isinstance(o, (pd.Timestamp,)):
            return str(o)
        if isinstance(o, (set, tuple)):
            return list(o)
        return str(o)
    path.write_text(json.dumps(obj, indent=1, default=default, allow_nan=True) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------------------
# build-checks
# --------------------------------------------------------------------------------------------------

SC_CRITERION = ("short-circuit check against SCSTDS 123BUS.TXT (bolted 'Max' values, 4.16 kV model with the "
                "published 115 kV source): |relative error| median <= 5 % and max <= 15 % for 3PH (mean of the "
                "three phases, three-phase buses), SLG (each phase present) and LL (each phase pair present); "
                "written in the code before the full comparison was run (a 14-bus spot check had been seen)")


def sc_check() -> dict:
    import pandapower as pp
    net = G.build_sc_network()
    pp.runpp_3ph(net)
    sn = F.build_sequence_network(net)
    vp = F.prefault_v012(net, sn)
    z0, z1, _ = F.thevenin_ohm(sn, net, "650")
    rows = []
    for b in net.bus.name.astype(str):
        if b == "sourcebus":
            continue
        ib = G.ieee_name(b)
        pub = D.SC_RESULTS.get(ib)
        if not pub:
            continue
        present = sorted({p for f in pub.values() for p in f})
        if len(present) == 3 and pub.get("A-B-C"):
            r = F.simulate_fault(net, sn, b, "3PH", "abc", 0.0, vp)
            rows.append({"bus": ib, "fault": "3PH", "model_a": float(r.i_fault_ka.max() * 1e3),
                         "published_a": float(np.mean([v[0] for v in pub["A-B-C"].values()]))})
        for p in present:
            if p in pub.get("L-G", {}):
                r = F.simulate_fault(net, sn, b, "SLG", p, 0.0, vp)
                rows.append({"bus": ib, "fault": f"SLG_{p}", "model_a": float(r.i_fault_ka.max() * 1e3),
                             "published_a": float(pub["L-G"][p][0])})
        for pair, key in (("ab", "A-B"), ("ca", "A-C"), ("bc", "B-C")):
            if key in pub and pub[key]:
                r = F.simulate_fault(net, sn, b, "LL", pair, 0.0, vp)
                rows.append({"bus": ib, "fault": f"LL_{pair}", "model_a": float(r.i_fault_ka.max() * 1e3),
                             "published_a": float(np.mean([v[0] for v in pub[key].values()]))})
    df = pd.DataFrame(rows)
    df["rel_error"] = df.model_a / df.published_a - 1.0
    df.to_csv(BUILD / "sc_check.csv", index=False)
    summ = {}
    for kind in ("3PH", "SLG", "LL"):
        e = df[df.fault.str.startswith(kind)].rel_error.abs()
        summ[kind] = {"n": int(len(e)), "median_abs_rel_error": float(e.median()), "max_abs_rel_error": float(e.max()),
                      "worst": df.loc[e.idxmax(), ["bus", "fault", "model_a", "published_a"]].to_dict()}
    passed = all(v["median_abs_rel_error"] <= 0.05 and v["max_abs_rel_error"] <= 0.15 for v in summ.values())
    return {"criterion": SC_CRITERION, "passed": passed, "by_kind": summ,
            "source_thevenin_at_150_ohm": {"z1": z1, "z0": z0},
            "published_substation_plus_source_note": "Kersting & Shirek p. 4 eq. (15): Z1 0.7673+j4.7852, "
                                                     "Z0 0.3474+j8.5180 ohm at 115 kV",
            "buses_compared": int(df.bus.nunique()), "rows": int(len(df)), "file": "build/sc_check.csv"}


def network_checks(net) -> dict:
    import pandapower as pp
    pp.runpp_3ph(net)
    rb = net.res_bus_3ph
    mv = net.bus.vn_kv == 11.0
    lv = net.bus.vn_kv < 1.0
    vm = rb.loc[mv, ["vm_a_pu", "vm_b_pu", "vm_c_pu"]].to_numpy()
    vl = rb.loc[lv, ["vm_a_pu", "vm_b_pu", "vm_c_pu"]].to_numpy()
    p_in = float(sum(net.res_ext_grid_3ph[f"p_{p}_mw"].sum() for p in "abc"))
    line_loss = float(sum(net.res_line_3ph[f"pl_{p}_mw"].sum() for p in "abc"))
    rt = net.res_trafo_3ph[["pl_a_mw", "pl_b_mw", "pl_c_mw"]].sum(axis=1)
    dt_idx = net["dts"].trafo.astype(int)
    sub = int(net.trafo.index[net.trafo.name == "Sub_XFMR"][0])
    c = G.check_3ph_head(net)
    return {
        "state": "built network, nominal design-peak DT loads (IEEE spot loads), OLTC settled",
        "buses_11kv": int(mv.sum()), "lines": int(len(net.line)), "closed_switches": int(net.switch.closed.sum()),
        "dts": int(len(net["dts"])), "dt_ratings_kva": {str(k): int(v) for k, v in
                                                       net["dts"].groupby("rating_kva").size().items()},
        "line_length_total_km": float(net.line.length_km.sum()),
        "tap": float(net.trafo.at[sub, "tap_pos"]),
        "v_11kv_pu_min": float(vm.min()), "v_11kv_pu_max": float(vm.max()),
        "v_lv_pu_min": float(vl.min()), "v_lv_pu_max": float(vl.max()),
        "p_in_mw": p_in, "p_load_mw": 3.490, "losses_mw": p_in - 3.490, "losses_pct_of_input": (p_in - 3.490) / p_in,
        "line_losses_mw": line_loss, "dt_losses_mw": float(rt.loc[dt_idx].sum()), "sub_losses_mw": float(rt.loc[sub]),
        "published_4p16kv_losses_kw_with_regulators": D.FLOW_SUMMARY["losses_kw"][-1],
        "published_4p16kv_input_kw": D.FLOW_SUMMARY["input_kw"][-1],
        "head_current_a_design_peak": G.head_current_a(net),
        "hand_3ph_head_bus_1": c,
        "b5_605_identity": G.check_605_identity(),
    }


def relay_checks(net, relay: F.RelaySettings) -> dict:
    sn = F.build_sequence_network(net)
    v_pre = F.prefault_v012(net, sn)
    i3 = F.three_phase_currents_ka(net, sn, v_pre)
    remote = min(i3, key=i3.get)
    return {"is_a": relay.is_a, "ef_is_a": relay.ef_is_a, "tms": relay.tms, "ef_tms": relay.ef_tms,
            "breaker_s": relay.breaker_s, "remote_bus": remote, "remote_3ph_ka": i3[remote],
            "remote_margin": i3[remote] * 1e3 / relay.is_a, "margin_ok": i3[remote] * 1e3 / relay.is_a >= 1.5,
            "three_phase_ka_min": min(i3.values()), "three_phase_ka_max": max(i3.values()),
            "ampacity_check": "not made: the IEEE 123 package gives no conductor ampacity (the 13-node check used "
                              "730 A from the IEEE 13 data)"}


def f1_config(net, topo, relay):
    """F1 final rule set transferred by its own rules: m, T, q, b_zone, b_type, kappa as pre-registered in
    F1; dI* = Is / 6 with the 123-node Is; eps = kappa x s_min of the 123-node network model."""
    from src.revision import f1_rules as F1
    p = json.loads(F1_PREREG.read_text(encoding="utf-8"))["final_rule_set"]
    base = p["config_base_network"]
    with topo.bind():
        ze = F1.zone_eps(net, p["kappa"])
    cfg = F1.RuleConfig(m=base["m"], r2x=base["r2x"], r5=base["r5"], T_ms=base["T_ms"], q=base["q"],
                        dI_star_a=relay.is_a / 6.0, r6=base["r6"], eps=ze["eps"], b_zone_pp=base["b_zone_pp"],
                        b_type=base["b_type"], missing_dt_ambiguity=base["missing_dt_ambiguity"])
    return cfg, ze


def cmd_build_checks(a) -> int:
    t0 = time.time()
    BUILD.mkdir(parents=True, exist_ok=True)
    sc = sc_check()
    net = G.build_network_b()
    nc = network_checks(net)
    prof = G.profile_factors()
    peak = G.year_peak_head_current(net, prof, top=YEAR_PEAK_TOP)
    relay = G.relay_from_peak(peak["i_max_a"])
    net = G.build_network_b()
    rc = relay_checks(net, relay)
    topo = R.Topology(net)
    part = topo.partition
    cfg, ze = f1_config(net, topo, relay)
    fb = F.fault_buses(net)
    zone_rows = [{"zone": z, "top": top, "buses": b, "fault_buses": [x for x in b if x in fb],
                  "dts": sorted(str(d) for d, bb in topo.dt_bus.items() if bb in b)} for z, top, b in part["zones"]]
    net["dts"].drop(columns=["trafo", "hv_bus", "lv_bus", "load"]).to_csv(BUILD / "dts.csv", index=False)
    pd.DataFrame([{"meter_id": m.meter_id, "unit_id": m.unit_id, "load_id": m.load_id, "role": str(m.role),
                   "v_base_ln_v": m.v_base_ln_v, "i_rated_a": m.i_rated_a} for m in topo.meters_file.meters]
                 ).to_csv(BUILD / "meters.csv", index=False)
    out = {
        "written_utc": _now(), "head": _git("rev-parse", "HEAD"),
        "data": {"transcription": "src/revision/f7_ieee123_data.py (scripts/revision_f7_transcribe.py --check)",
                 "zip_sha256": D.ZIP_SHA256},
        "sc_check": sc,
        "network_11kv": nc,
        "profiles": {"source": "results/year_2024_v2/meter_frame_true.parquet (13 platform DTs, true values), "
                               "state.parquet (OLTC tap)", "steps": int(len(prof["steps"])),
                     "factor_p_max": float(np.nanmax(prof["fp"])), "factor_p_min": float(np.nanmin(prof["fp"])),
                     "map": "123-node DT i (table order, bus number ascending) -> 13-node DT i mod 13",
                     "names13": prof["names13"]},
        "year_peak": {k: v for k, v in peak.items() if k != "rows"},
        "year_peak_rows": peak["rows"],
        "relay": rc,
        "zones": {"n_zones": len(part["zones"]), "trunk": part["trunk"], "table": zone_rows,
                  "n_fault_buses": len(fb), "fault_buses": fb},
        "f1_transfer": {"config": cfg.__dict__, "eps_detail": ze},
        "run_s": time.time() - t0,
    }
    _dump(BUILD / "build_checks.json", out)
    print(json.dumps({"sc_passed": sc["passed"], "sc": sc["by_kind"], "v11": (nc["v_11kv_pu_min"], nc["v_11kv_pu_max"]),
                      "losses_mw": nc["losses_mw"], "peak_a": peak["i_max_a"], "relay": rc["is_a"],
                      "remote_margin": rc["remote_margin"], "zones": len(part["zones"]), "eps": ze["eps"],
                      "s_min_bus": ze["s_min_bus"]}, indent=1, default=str))
    return 0


# --------------------------------------------------------------------------------------------------
# Pre-registration
# --------------------------------------------------------------------------------------------------

CRITERIA = {
    "C1_detection": "frozen engine detects 100 / 100 sealed faults (13-node level: 100/100 on the v2 test half, "
                    "results/layer3_v2/fault/summary.json; 100/100 on the F1 fresh draw, "
                    "results/revision/f1/scores.json scores.faults.base.frozen.detected)",
    "C2_quiet": "0 / 100 sealed quiet windows with an alarm and 0 false-positive alerts (13-node level: 0/100)",
    "C3_zone_vs_baseline": "zone accuracy of the frozen engine above the deepest-single-DT baseline on the same "
                           "detected faults, exact one-sided McNemar p < 0.05 (13-node test half: 91 vs 67, "
                           "results/revision/e6/report.md section 3.1)",
    "C4_type": "4-class type accuracy >= 81 / 100 (lowest frozen-engine value of the 13-node feeder on a draw "
               "of the same generator: F1 fresh draw, scores.faults.base.frozen.type_4class = 81; v2 test "
               "half 90)",
    "C5_late_untyped": "faults whose first alert is late (at or after the breaker opens) or untyped: at most 1 "
                       "(13-node: 0 on the v2 test half, 1 on the F1 fresh draw, fault 5087)",
    "verdict": "transfer PASS if C1-C5 all pass; otherwise FAIL, reported as failed with the failing criteria",
}

SECONDARY = {
    "f1_final_rule_set": "F1 final rule set (src/revision/f1_rules.py) on the same sealed documents, "
                         "parameters transferred by the F1 rules (build/build_checks.json f1_transfer); "
                         "descriptive, no pass / fail (F1 / F6 pre-registered verdicts were FAIL)",
    "load_x1.3": "the same sealed events re-simulated with every pre-fault DT load x 1.3 (OLTC regulated, relay "
                 "unchanged), frozen engine; descriptive (the E6a S16 check on the second topology)",
    "delta_sweep": "zone accuracy of the frozen engine at every delta of evaluate.GRID_DELTA (0.25-3.00 pp) on "
                   "the sealed base documents; descriptive only, to show whether delta 1.75 pp transfers; "
                   "never used to change delta",
    "rho_margin": "smallest head rho among sealed faults with no head dip, and every fault with head rho <= rho*",
}


def cmd_prereg(a) -> int:
    b = json.loads((BUILD / "build_checks.json").read_text(encoding="utf-8"))
    pr = {
        "package": "f7", "shortcoming": "S18", "reviewer_comment": 6,
        "plan": "results/final/revision/revision_fix_plan.md section F7; decisions D7 (extension next to the "
                "results of record)",
        "label": "extension designed after the results were seen, tested on fresh sealed data (D7)",
        "dataset": "v2 only (results/year_2024_v2 load profiles); no v1 file read",
        "primary": "frozen fault engine src/analytics/fault_engine.py with frozen parameters "
                   "config/layer3_params_v2.yaml (rho* 2.0, coincidence 1, balance tol 0.1, delta 1.75 pp); "
                   "F1/F6 verdicts were FAIL, so the frozen engine is primary",
        "network": {
            "source": "official IEEE PES DSAS 123-node package feeder123.zip and Short Circuit Test Case sc.zip "
                      "(results/revision/f7/references.md)",
            "builder": "src/revision/f7_feeder.py build_network_b (rules B1-B9 of stage_b.py; module docstring "
                       "lists every simplification)",
            "checks": {"sc_check": {k: b["sc_check"][k] for k in ("criterion", "passed", "by_kind")},
                       "network_11kv": b["network_11kv"], "relay": b["relay"]},
        },
        "rules_fixed_before_any_draw": {
            "dt_placement": "one DT set per load bus, stage_b.size_dts (IS 1180 ratings up to 630 kVA), LV phasing "
                            "as households.lv_phasing (loads with < 3 phases split equally), 85 DTs, one meter each",
            "zones": "rule Z (f7_feeder.zone_partition), which reproduces config/zones.yaml A-G exactly on the "
                     "13-node tree (unit test); 35 zones on the 123-node feeder (build/build_checks.json zones)",
            "relay": "config/relay.yaml rule: Is = 1.2 x year peak head load current, EF = 0.30 x peak, TMS 0.1, "
                     "IEC SI, breaker 0.060 s; peak by the stated approximation (top 48 steps by complex-power "
                     "proxy solved); values in build/build_checks.json relay",
            "prefault": "per event: 123-node DT nominal (P, Q) x the per-phase load factors of 13-node DT (i mod 13) "
                        "at the event's v2 step; OLTC starts from the 13-node cached tap of that step and is "
                        "regulated by the frozen controller (at most 40 moves)",
            "roster": "meter m001 feeder head (11 kV), m002-m086 one per DT (0.433 kV); build/meters.csv",
        },
        "draw": {"generator": "faults.make_event_set(net, n_faults=100, n_quiet=100, rng=config.rng(stream)) "
                              "(same generator and uniform type / bus / Rf / phase draws as the 13-node set)",
                 "stream": R.SEALED_STREAM, "event_id_offset": R.EVENT_ID_OFFSET,
                 "dev_stream": "none: no topology-dependent quantity is set from a draw (the frozen engine has none; "
                               "the F1 eps comes from the network model by F1's own procedure)",
                 "dryrun_streams": "revision.f7.dryrun.* (pipeline integrity only; no score kept or read)",
                 "triggers": "f7_run.triggers (as E6a / build_event_records)",
                 "path": "f7_run.simulate -> f7_run.burst_documents (Layer 1/2 code paths, 123-node roster) -> "
                         "fault_engine.run_batch inside f7_run.Topology.bind()"},
        "metrics": "f7_run.score_frozen: detection recall, quiet windows with alarm, false-positive alerts, late "
                   "and untyped first alerts (f1_score.fault_metrics definitions), 4-class and merged type, zone "
                   "accuracy and the deepest-DT baseline (evaluate.zone_metrics), paired bootstrap 2000 resamples "
                   "(stream revision.f7.zone.bootstrap) and exact McNemar; Wilson 95 % intervals throughout",
        "criteria": CRITERIA,
        "secondary_descriptive": SECONDARY,
        "comparison_13node": {
            "v2_test_half": "results/layer3_v2/fault/summary.json; results/revision/e6/results.json variants[base]",
            "e6a_variants": "results/revision/e6/results.json",
            "f1_fresh_draw_frozen": "results/revision/f1/scores.json scores.faults.base.frozen",
        },
        "topology_specific_parameters": "delta 1.75 pp (tuned on the 13-node line lengths; E6a lines x0.5 lost 8 "
                                        "zones) and rho* 2.0 (relative to the pre-fault load; E6a load x1.3) are "
                                        "the frozen parameters that may not transfer; both stay frozen",
        "code": ["src/revision/f7_ieee123_data.py", "src/revision/f7_feeder.py", "src/revision/f7_run.py",
                 "scripts/revision_f7.py", "scripts/revision_f7_transcribe.py", "tests/revision/test_f7.py"],
        "written_utc": _now(),
    }
    _dump(PREREG_JSON, pr)
    md = ["# F7 pre-registration (IEEE 123-node feeder, frozen fault engine)", "",
          "Machine-readable record: `preregistration.json`. Build checks: `build/build_checks.json`.", "",
          "## Criteria (pass / fail)", ""]
    md += [f"- **{k}**: {v}" for k, v in CRITERIA.items()]
    md += ["", "## Secondary, descriptive (no pass / fail)", ""]
    md += [f"- **{k}**: {v}" for k, v in SECONDARY.items()]
    md += ["", "## Rules fixed before any draw", ""]
    md += [f"- **{k}**: {v}" for k, v in pr["rules_fixed_before_any_draw"].items()]
    md += ["", "## Draw", ""]
    md += [f"- **{k}**: {v}" for k, v in pr["draw"].items()]
    md += ["", "## Build checks (before any draw)", "",
           f"- Short-circuit check passed: {b['sc_check']['passed']} ({json.dumps(b['sc_check']['by_kind'])[:600]})",
           f"- Relay: Is {b['relay']['is_a']:.2f} A, EF {b['relay']['ef_is_a']:.2f} A, remote margin "
           f"{b['relay']['remote_margin']:.2f} at bus {b['relay']['remote_bus']}",
           f"- Zones: {b['zones']['n_zones']}; fault buses: {b['zones']['n_fault_buses']}",
           f"- F1 transfer eps: {b['f1_transfer']['eps_detail']['eps']:.4f} (s_min at bus "
           f"{b['f1_transfer']['eps_detail']['s_min_bus']})", ""]
    (OUT / "preregistration.md").write_text("\n".join(md), encoding="utf-8")
    print("wrote", PREREG_JSON.relative_to(ROOT))
    return 0


# --------------------------------------------------------------------------------------------------
# Dry run (integrity only)
# --------------------------------------------------------------------------------------------------

def cmd_dryrun(a) -> int:
    stream = f"revision.f7.dryrun.{a.n}"
    assert stream != R.SEALED_STREAM and not stream.startswith("revision.f7.faults")
    b = json.loads((BUILD / "build_checks.json").read_text(encoding="utf-8"))
    relay = G.relay_from_peak(b["year_peak"]["i_max_a"])
    net = G.build_network_b()
    prof = G.profile_factors()
    topo = R.Topology(net)
    ev = R.draw_events(net, stream, 6, 4)
    phys = {m.load_id for m in topo.meters_file.meters}
    bursts, sim = R.simulate(net, relay, ev, prof, physical=phys)
    with tempfile.TemporaryDirectory() as d:
        docs = R.burst_documents(bursts, Path(d) / "ev.npz", topo.meters_file, "f7-dryrun")
    print(json.dumps({"stream": stream, "events": len(ev), "bursts": len(bursts), "docs": len(docs),
                      "not_cleared": int((~sim.cleared[sim.kind == "fault"]).sum()),
                      "class_mismatches": int(sim.class_mismatches.sum())}))
    return 0


# --------------------------------------------------------------------------------------------------
# Seal and score (once)
# --------------------------------------------------------------------------------------------------

def check_prereg() -> str:
    """Refuse unless tag revision-f7-cp1 exists, every code / config / test file is unchanged since that
    tag (committed and in the working tree), the guard passes, and no sealed draw exists yet."""
    cp1 = _git("rev-list", "-n", "1", TAG)
    diff = _git("diff", "--name-only", cp1, "--", "src", "scripts", "config", "tests")
    if diff:
        raise SystemExit(f"code changed since {TAG}: {diff}")
    rc = subprocess.run([sys.executable, str(ROOT / "scripts" / "revision_guard.py"), "check"], cwd=ROOT,
                        capture_output=True, text=True)
    if rc.returncode != 0 or "PASS" not in rc.stdout:
        raise SystemExit("guard did not pass:\n" + rc.stdout + rc.stderr)
    if (SEALED / "generated.json").exists() or (OUT / "scored_once.json").exists():
        raise SystemExit("a sealed draw / scoring already exists: refusing a second one")
    return cp1


def cmd_seal_and_score(a) -> int:
    from src.analytics import evaluate as V
    cp1 = check_prereg()
    t0 = time.time()
    SEALED.mkdir(parents=True, exist_ok=True)
    _dump(SEALED / "generated.json", {"started_utc": _now(), "prereg_commit": cp1, "tag": TAG,
                                      "head": _git("rev-parse", "HEAD"), "stream": R.SEALED_STREAM,
                                      "previous": None})
    b = json.loads((BUILD / "build_checks.json").read_text(encoding="utf-8"))
    relay = G.relay_from_peak(b["year_peak"]["i_max_a"])
    net = G.build_network_b()
    prof = G.profile_factors()
    topo = R.Topology(net)
    cfg, ze = f1_config(net, topo, relay)
    events = R.draw_events(net, R.SEALED_STREAM, R.N_FAULTS, R.N_QUIET)
    events.to_csv(SEALED / "events.csv", index=False)
    phys = {m.load_id for m in topo.meters_file.meters}
    runs = {}
    for name, lf in (("base", 1.0), ("load_x1.3", LOAD_VARIANT)):
        n = G.build_network_b()
        bursts, sim = R.simulate(n, relay, events, prof, load_factor=lf, physical=phys)
        docs = R.burst_documents(bursts, SEALED / name / "events.npz", topo.meters_file, f"f7-sealed-{name}")
        sim.to_csv(SEALED / f"sim_{name}.csv", index=False)
        R.labels_frame(events, sim).to_parquet(SEALED / name / "labels.parquet")
        runs[name] = (docs, sim)
    gen = json.loads((SEALED / "generated.json").read_text(encoding="utf-8"))
    gen.update({"built_utc": _now(), "build_s": time.time() - t0,
                "events": {"faults": int((events.kind == "fault").sum()), "quiet": int((events.kind == "quiet").sum()),
                           "type_mix": {str(k): int(v) for k, v in events[events.kind == "fault"].ftype.value_counts().items()}},
                "runs": {k: {"documents": len(d), "not_cleared": int((~s.cleared[s.kind == "fault"]).sum()),
                             "class_mismatches": int(s.class_mismatches.sum())} for k, (d, s) in runs.items()}})
    _dump(SEALED / "generated.json", gen)
    # ---- labels opened, scored once
    _dump(OUT / "labels_opened.json", {"opened_utc": _now(), "prereg_commit": cp1, "head": _git("rev-parse", "HEAD"),
                                       "what": "sealed labels (events.csv, labels.parquet) read for scoring"})
    fault_ids = [int(x) for x in events.event_id[events.kind == "fault"]]
    quiet_ids = [int(x) for x in events.event_id[events.kind == "quiet"]]
    scores = {}
    with topo.bind():
        for name, (docs, sim) in runs.items():
            labels = V.load_labels(SEALED / name / "labels.parquet")
            scores[name] = {"frozen": R.score_frozen(topo, docs, labels, sim, relay, fault_ids, quiet_ids,
                                                     "revision.f7.zone.bootstrap" + ("" if name == "base" else f".{name}"))}
            if name == "base":
                scores[name]["f1_final"] = R.score_f1(topo, docs, labels, fault_ids, quiet_ids, relay, cfg)
            scores[name]["prefault"] = {"tap_moves_total": int(sim.tap_moves.sum()),
                                        "i_head_pre_max_a_windows": float(sim.i_head_pre_max_a.max()),
                                        "head_pre_residual_3i0_max_a": float(sim.head_pre_residual_3i0_a.max()),
                                        "u_pre_dt_min_pct": float(sim.u_pre_dt_min_pct.min()),
                                        "u_pre_dt_max_pct": float(sim.u_pre_dt_max_pct.max())}
            scores[name]["asserts"] = {
                "pickup_above_max_prefault_head_current_windows": bool(relay.is_a > sim.i_head_pre_max_a.max()),
                "ef_security_prefault_residual_lt_half_pickup": bool(sim.head_pre_residual_3i0_a.max() < 0.5 * relay.ef_is_a),
                "classification_matches_simulated": int(sim.class_mismatches.sum()) == 0,
                "all_faults_cleared": bool(sim.cleared[sim.kind == "fault"].all())}
    _dump(OUT / "scores.json", {"prereg_commit": cp1, "relay": relay.__dict__, "f1_config": cfg.__dict__,
                                "scores": scores})
    crit = evaluate_criteria(scores["base"]["frozen"])
    _dump(OUT / "criteria.json", crit)
    _dump(OUT / "scored_once.json", {"scored_utc": _now(), "prereg_commit": cp1, "head": _git("rev-parse", "HEAD"),
                                     "previous_attempt": None, "correction": None, "run_s": time.time() - t0})
    print(json.dumps(crit, indent=1, default=str))
    return 0


def evaluate_criteria(s: dict) -> dict:
    det = s["detection"]
    late = set(s["late_detections"]["ids"]) | set(s["untyped_detections"]["ids"])
    pb = s["zone_engine_minus_baseline"]
    c = {
        "C1_detection": {"value": det["recall"], "pass": det["recall"]["k"] == det["recall"]["n"] == 100},
        "C2_quiet": {"value": det["quiet_windows_with_alarm"], "false_positives": det["false_positives"],
                     "pass": det["quiet_windows_with_alarm"]["k"] == 0 and det["false_positives"] == 0},
        "C3_zone_vs_baseline": {"zone": s["zone"]["accuracy"], "baseline": s["zone"]["baseline_deepest_dt_accuracy"],
                                "mcnemar": pb["mcnemar"], "p_one_sided": pb["mcnemar_one_sided_p_engine_better"],
                                "pass": s["zone"]["accuracy"]["k"] > s["zone"]["baseline_deepest_dt_accuracy"]["k"]
                                and pb["mcnemar_one_sided_p_engine_better"] < 0.05},
        "C4_type": {"value": s["type"]["accuracy_4class"], "pass": s["type"]["accuracy_4class"]["k"] >= 81},
        "C5_late_untyped": {"late": s["late_detections"], "untyped": s["untyped_detections"],
                            "late_or_untyped_ids": sorted(late), "pass": len(late) <= 1},
    }
    c["verdict"] = "PASS" if all(v["pass"] for v in c.values()) else "FAIL"
    c["failing"] = [k for k, v in c.items() if isinstance(v, dict) and not v["pass"]]
    return c


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build-checks")
    sub.add_parser("prereg")
    d = sub.add_parser("dryrun")
    d.add_argument("--n", type=int, default=1)
    sub.add_parser("seal-and-score")
    a = ap.parse_args()
    return {"build-checks": cmd_build_checks, "prereg": cmd_prereg, "dryrun": cmd_dryrun,
            "seal-and-score": cmd_seal_and_score}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
