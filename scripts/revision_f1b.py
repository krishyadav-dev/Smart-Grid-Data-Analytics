"""F1b (paper revision, round 2 of package f1 = F1 + F6): why round 1 failed C6 / C7 at 5 % noise, and the fix.

Round 1: results/revision/f1/report.md (result of record for f1).  Round 2 is an extension designed AFTER the round-1
sealed results were seen; every design choice below is fixed on development data only, and the claim rests on a NEW
sealed set (streams 'revision.f1b.*').

    python scripts/revision_f1b.py cause                     # cause analysis (round-1 sealed sets, descriptive)
    python scripts/revision_f1b.py dev-build [--part ...]    # new development sets (heavy)
    python scripts/revision_f1b.py dev-curves                # staged development selection (heavy)
    python scripts/revision_f1b.py prereg                    # pre-registration (commit + tag revision-f1b-cp1 next)
    python scripts/revision_f1b.py seal-build                # fresh sealed sets after cp1 (heavy)
    python scripts/revision_f1b.py score                     # score once (heavy)
    python scripts/revision_f1b.py evaluate | tables         # criteria and tables from scores.json
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import revision_f1 as R  # noqa: E402  (round-1 driver: loaders, paths, criteria code; never edited)

OUT = ROOT / "results" / "revision" / "f1b"
DEV = OUT / "dev"
SEALED = OUT / "sealed"
PREREG = OUT / "preregistration.json"
CAUSE = OUT / "cause"

DEV_STREAMS = {"newcase": "revision.f1b.dev.newcase", "switching_noise": "revision.f1b.dev.switching_noise.<level>.<seed>",
               "stress": "revision.f1b.dev.stress"}
DEV_NEWCASE_PER_TYPE = 15
DEV_NEWCASE_FIRST_ID = 8501
DEV_SW_NOISE = ((5.0, 0), (5.0, 1))
DEV_STRESS_FIRST_ID = 28001

ROUND1_STREAMS_USED = ["revision.f1.switching", "revision.f1.sotf", "revision.f1.faults", "revision.f1.noise.*",
                       "revision.f1.missing_dt.1.*", "revision.f1.stress", "revision.f1.dev.*"]


def write_json(path: Path, obj) -> None:
    R.write_json(path, obj)


def read_json(path: Path):
    return R.read_json(path)


# --------------------------------------------------------------------------------------------------
# cause analysis (round-1 sealed sets: descriptive use only, to understand the failure mechanism)
# --------------------------------------------------------------------------------------------------

def _first_alerts(events, lab, ids):
    from src.analytics import evaluate as V
    t = V.events_table(events, lab)
    t["k"] = np.arange(len(t))
    t = t[t.matched.isin(set(ids))].sort_values("onset_ms")
    return t.groupby("matched").head(1).set_index("matched"), t


def _head_type_facts(ev, params):
    from src.analytics import fault_engine as E
    h = next((a for a in ev.members if a.role == "feeder_head"), None)
    if h is None:
        return None
    ph = h.oc_phases or h.dip_phases
    bal = None
    if len(ph) == 2:
        i = [h.i_fault_max["abc".index(p)] for p in ph]
        bal = abs(i[0] - i[1]) / max(i)
    return {"ftype": E.fault_type(h, params.balance_tol), "phases": ph, "balance": bal}


def cmd_cause(args) -> int:
    """C7 / C6 mechanism on the round-1 sealed 5 % noise runs (round-1 final rule set, as frozen at cp1) and the
    balance values of the same faults in the clean base run.  Nothing here selects a design."""
    from src.analytics import fault_engine as E
    from src.revision import f1_rules as F1
    from src.revision import f1_sets as FS
    params, relay, _ = R.engine_inputs()
    sim = pd.read_parquet(R.SEALED / "faults" / "base" / "sim.parquet")
    lab = FS.fault_labels(sim)
    ft = sorted(int(i) for i in lab.index[lab.kind == "fault"])
    cfg = R.final_cfg_for("base")
    clean_docs = R.read_docs(R.SEALED / "faults" / "base" / "bursts.jsonl.gz")
    ev_c, _ = E.run_batch(clean_docs, params, relay)
    first_c, _ = _first_alerts(ev_c, lab, ft)
    clean = {}
    for e, r in first_c.iterrows():
        f = _head_type_facts(ev_c[int(r.k)], params)
        clean[int(e)] = f
    out = {"what": "CAUSE ANALYSIS of the round-1 C6 / C7 failures (round-1 sealed 5 % noise runs, descriptive; the "
                   "round-1 final rule set exactly as pre-registered at revision-f1-cp1)",
           "round1_prereg_commit": read_json(R.OUT / "scored_once.json")["prereg_commit"],
           "balance_tol": params.balance_tol, "coincidence_ms": params.coincidence_samples * E.SAMPLE_MS,
           "clean_base_frozen_type_correct": int(sum((clean[e] or {}).get("ftype") == lab.ftype[e] for e in ft)),
           "runs": {}}
    for s in R.SEALED_SEEDS:
        run = f"noise_5_s{s}"
        docs = R.read_docs(R.SEALED / "noise" / f"{run}.jsonl.gz")
        ev_f, _ = E.run_batch(docs, params, relay)
        fr = F1.run_batch(docs, params, relay, cfg)
        first_f, _ = _first_alerts(ev_f, lab, ft)
        first_1, all_1 = _first_alerts(fr.faults, lab, ft)
        split = []
        for e, r in first_1.iterrows():
            ev = fr.faults[int(r.k)]
            if ev.ftype is not None:
                continue
            mem = [{"meter": a.meter_id, "role": a.role, "by": list(a.by),
                    "onset_rel_trigger_ms": int(a.onset_ms - lab.t_event_ms[e]),
                    "last_rel_trigger_ms": int(a.last_ms - lab.t_event_ms[e])} for a in ev.members]
            later = all_1[(all_1.matched == e) & (all_1.k != r.k)]
            split_meters = {x["meter"] for x in mem}
            same_dt_in_fault_event = any(any(a.meter_id in split_meters for a in fr.faults[int(k)].members)
                                         for k in later.k)
            split.append({"event": int(e), "true": lab.ftype[e], "members": mem,
                          "ends_before_trigger": all(m["last_rel_trigger_ms"] < 0 for m in mem),
                          "head_in_first_event": any(m["role"] == "feeder_head" for m in mem),
                          "later_alert_types": [fr.faults[int(k)].ftype for k in later.k],
                          "split_meter_also_in_a_later_event": bool(same_dt_in_fault_event)})
        # type: head event of each fault, frozen vs round-1 final, and the clean balance
        rows = []
        _, tf = _first_alerts(ev_f, lab, ft)
        for e in ft:
            def head_ev(evs, tab):
                g = tab[tab.matched == e]
                for k in g.sort_values("onset_ms").k:
                    if any(a.role == "feeder_head" for a in evs[int(k)].members):
                        return evs[int(k)]
                return None
            hf, h1 = head_ev(ev_f, tf), head_ev(fr.faults, all_1)
            ff = _head_type_facts(hf, params) if hf is not None else None
            f1f = _head_type_facts(h1, params) if h1 is not None else None
            rows.append({"event": e, "true": lab.ftype[e],
                         "frozen_first_type": first_f.ftype.get(e) if isinstance(first_f.ftype.get(e), str) else None,
                         "f1_first_type": first_1.ftype.get(e) if isinstance(first_1.ftype.get(e), str) else None,
                         "frozen_head_type": ff and ff["ftype"], "f1_head_type": f1f and f1f["ftype"],
                         "frozen_balance": ff and ff["balance"], "f1_balance": f1f and f1f["balance"],
                         "clean_balance": (clean.get(e) or {}).get("balance"),
                         "clean_frozen_type": (clean.get(e) or {}).get("ftype")})
        d = pd.DataFrame(rows)
        ok = lambda c: int((d[c] == d.true).sum())  # noqa: E731
        two = d[d.true.isin(["LL", "LLG"])]
        flips = two[(two.frozen_head_type != two.f1_head_type)]
        out["runs"][run] = {
            "first_alert_untyped_f1": int(d.f1_first_type.isna().sum()),
            "split_events": split,
            "split_first_event_single_dt_no_head": int(sum(len(x["members"]) == 1 and not x["head_in_first_event"]
                                                           for x in split)),
            "split_first_event_ends_before_trigger": int(sum(x["ends_before_trigger"] for x in split)),
            "split_meter_lost_from_fault_event": int(sum(not x["split_meter_also_in_a_later_event"] for x in split)),
            "type_correct_first_alert": {"frozen": ok("frozen_first_type"), "f1": ok("f1_first_type")},
            "type_correct_head_event": {"frozen": ok("frozen_head_type"), "f1": ok("f1_head_type")},
            "type_correct_head_event_by_true_type": {
                t: {"n": int((d.true == t).sum()), "frozen": int(((d.true == t) & (d.frozen_head_type == t)).sum()),
                    "f1": int(((d.true == t) & (d.f1_head_type == t)).sum()),
                    "clean_frozen": int(((d.true == t) & (d.clean_frozen_type == t)).sum())}
                for t in ("SLG", "LL", "LLG", "3PH")},
            "ll_llg_head_type_differs_frozen_vs_f1": int(len(flips)),
            "ll_llg_flips_f1_right_frozen_wrong": int(((flips.f1_head_type == flips.true)).sum()),
            "ll_llg_flips_frozen_right_f1_wrong": int(((flips.frozen_head_type == flips.true)).sum()),
            "two_phase_balance_abs_dev_from_clean_median": {
                "frozen": float((two.frozen_balance - two.clean_balance).abs().median()),
                "f1": float((two.f1_balance - two.clean_balance).abs().median())},
            "two_phase_balance_minus_clean_median": {
                "frozen": float((two.frozen_balance - two.clean_balance).median()),
                "f1": float((two.f1_balance - two.clean_balance).median())},
            "llg_with_clean_balance_at_or_below_tol": int(((d.true == "LLG") & (d.clean_balance <= params.balance_tol)).sum()),
            "llg_clean_wrong_now_right": {
                "frozen": int(((d.true == "LLG") & (d.clean_frozen_type != "LLG") & (d.frozen_head_type == "LLG")).sum()),
                "f1": int(((d.true == "LLG") & (d.clean_frozen_type != "LLG") & (d.f1_head_type == "LLG")).sum())},
            "per_fault": d.to_dict(orient="records"),
        }
        print(run, {k: v for k, v in out["runs"][run].items() if k not in ("split_events", "per_fault")}, flush=True)
    write_json(CAUSE / "cause_analysis.json", out)
    return 0


def cmd_cause_aggregate(args) -> int:
    """Pooled numbers over the five 5 % runs of cause/cause_analysis.json (no new computation on data)."""
    from scipy.stats import binomtest
    d = read_json(CAUSE / "cause_analysis.json")
    runs = d["runs"]
    a = sum(x["ll_llg_flips_f1_right_frozen_wrong"] for x in runs.values())
    b = sum(x["ll_llg_flips_frozen_right_f1_wrong"] for x in runs.values())
    out = {"source": "results/revision/f1b/cause/cause_analysis.json runs.*",
           "untyped_first_alerts_f1": {r: x["first_alert_untyped_f1"] for r, x in runs.items()},
           "split_events_ending_before_trigger": {r: x["split_first_event_ends_before_trigger"] for r, x in runs.items()},
           "split_meter_missing_from_the_fault_event": {r: x["split_meter_lost_from_fault_event"] for r, x in runs.items()},
           "type_first_alert": {r: x["type_correct_first_alert"] for r, x in runs.items()},
           "type_head_event": {r: x["type_correct_head_event"] for r, x in runs.items()},
           "type_lost_to_the_split_f1": {r: x["type_correct_head_event"]["f1"] - x["type_correct_first_alert"]["f1"]
                                         for r, x in runs.items()},
           "head_event_type_f1_minus_frozen": {r: x["type_correct_head_event"]["f1"] - x["type_correct_head_event"]["frozen"]
                                               for r, x in runs.items()},
           "ll_llg_flips_pooled": {"f1_right_frozen_wrong": a, "frozen_right_f1_wrong": b,
                                   "two_sided_sign_test_p": float(binomtest(a, a + b, 0.5).pvalue)},
           "non_two_phase_types_identical": all(
               x["type_correct_head_event_by_true_type"][t]["frozen"] == x["type_correct_head_event_by_true_type"][t]["f1"]
               for x in runs.values() for t in ("SLG", "3PH")),
           "llg_clean_balance_at_or_below_tol": {r: x["llg_with_clean_balance_at_or_below_tol"] for r, x in runs.items()},
           "clean_base_frozen_type_correct": d["clean_base_frozen_type_correct"]}
    write_json(CAUSE / "aggregate.json", out)
    print(json.dumps(out, indent=1))
    return 0


# --------------------------------------------------------------------------------------------------
# dev-build (new development sets; streams revision.f1b.dev.*)
# --------------------------------------------------------------------------------------------------

def build_newcase_set(stream: str, n_per_type: int, first_id: int, folder: Path, types=None, sweep: bool = False) -> dict:
    from src.analytics import meters as M
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source import meter_server as ms
    from src.data_source.feeder_model import build_network
    from src.offline_pipeline import run_stream
    from src.revision import f1b_sets as NS
    net = build_network("B")
    rng = config.rng(stream)
    if sweep:
        ev = NS.draw_duration_sweep(net, R.busy_windows(), rng, first_id)
    else:
        ev = NS.draw_newcases(net, R.busy_windows(), n_per_type, rng, first_id, types=types or NS.NEW_TYPES)
    cache = F.steps_from_cache(net, pd.to_datetime(ev.step), cache=R.YEAR_V2)
    bursts, table = NS.build_newcases(ev, net, cache, R.frozen_relay_settings())
    if sweep:
        table = table.merge(ev[["event_id", "sweep_t_dev_s"]], on="event_id")
    folder.mkdir(parents=True, exist_ok=True)
    ms.save_event_file(folder / "records.npz", bursts)
    _, docs = run_stream(None, ms.load_event_file(folder / "records.npz"), M.physical_meters(), run_name=f"f1b-{stream}")
    R.write_docs(folder / "bursts.jsonl.gz", docs)
    table.to_parquet(folder / "windows.parquet")
    table.drop(columns=["step"]).assign(step=table.step.astype(str)).to_csv(folder / "windows.csv", index=False)
    info = {"stream": stream, "windows": int(len(table)), "records": len(bursts), "documents": len(docs),
            "per_stype": table.stype.value_counts().to_dict(),
            "t_dev_s": {"min": float(table.t_dev_s.min()), "median": float(table.t_dev_s.median()),
                        "max": float(table.t_dev_s.max())},
            "t_dev_capped_by_relay": int((table.t_dev_s + 1e-9 < table.t_dev_drawn_s - 0.01).sum())}
    write_json(folder / "build_info.json", info)
    return info


def build_switch_noise(lab_ids, records: Path, runs, stream_fmt: str, folder: Path, tag: str) -> dict:
    from src.data_source import config
    items = R.load_items(records, set(lab_ids))
    info = {}
    for lv, s in runs:
        name = f"noise_{lv:g}_s{s}"
        stream = stream_fmt.format(level=f"{lv:g}", seed=s)
        docs, rej = R.records_to_docs(R.perturb_items(items, "noise", lv, config.rng(stream)), f"{tag}-{name}")
        R.write_docs(folder / f"{name}.jsonl.gz", docs)
        info[name] = {"documents": len(docs), "rejected": rej, "stream": stream}
        print(name, info[name], flush=True)
    write_json(folder / "build_info.json", info)
    return info


def build_stress(stream: str, first_id: int, folder: Path) -> dict:
    from src.analytics import meters as M
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source import meter_server as ms
    from src.data_source.feeder_model import build_network
    from src.offline_pipeline import run_stream
    from src.revision import f1_sets as FS
    net = build_network("B")
    sw, sof = FS.draw_stress(net, R.busy_windows(), config.rng(stream), first_id)
    folder.mkdir(parents=True, exist_ok=True)
    cache = F.steps_from_cache(net, pd.to_datetime(pd.concat([sw.step, sof.step])), cache=R.YEAR_V2)
    b1 = FS.build_switch_stress(sw, net, cache)
    ms.save_event_file(folder / "switch_records.npz", b1)
    _, d1 = run_stream(None, ms.load_event_file(folder / "switch_records.npz"), M.physical_meters(), run_name=f"{stream}-sw")
    R.write_docs(folder / "switch_bursts.jsonl.gz", d1)
    sw.to_parquet(folder / "switch_windows.parquet")
    b2, table = FS.build_sotf(sof, net, cache, R.frozen_relay_settings())
    ms.save_event_file(folder / "sof_records.npz", b2)
    _, d2 = run_stream(None, ms.load_event_file(folder / "sof_records.npz"), M.physical_meters(), run_name=f"{stream}-sof")
    R.write_docs(folder / "sof_bursts.jsonl.gz", d2)
    table.to_parquet(folder / "sof_windows.parquet")
    info = {"stream": stream, "switch_windows": int(len(sw)), "sof_windows": int(len(table))}
    write_json(folder / "build_info.json", info)
    return info


def cmd_dev_build(args) -> int:
    from src.revision import switching as S
    parts = args.part or ["newcase", "switching_noise", "stress"]
    t0 = time.perf_counter()
    if "newcase" in parts:
        print(build_newcase_set(DEV_STREAMS["newcase"], DEV_NEWCASE_PER_TYPE, DEV_NEWCASE_FIRST_ID, DEV / "newcase"), flush=True)
    if "switching_noise" in parts:
        lab = S.labels_frame(pd.read_csv(R.E1_EVENTS, parse_dates=["step"]))
        build_switch_noise(lab.index[lab.half == "tune"], R.E1_RECORDS, DEV_SW_NOISE,
                           "revision.f1b.dev.switching_noise.{level}.{seed}", DEV / "switching_noise", "f1b-dev-sw")
    if "stress" in parts:
        print(build_stress(DEV_STREAMS["stress"], DEV_STRESS_FIRST_ID, DEV / "stress"), flush=True)
    print("dev-build done", round(time.perf_counter() - t0, 1), "s")
    return 0


# --------------------------------------------------------------------------------------------------
# dev-curves: staged selection on development data (rules written here before any curve existed)
# --------------------------------------------------------------------------------------------------

ROUND1_CFG = {"m": 2, "m_mode": "fixed", "m_max": 8, "alpha": 1e-3, "pretrigger": False, "type_source": "persistent",
              "r5_abrupt": None, "r5_slow": None, "cap_dv_pp": None, "b_type_mode": "fixed"}

STAGE_A = {"fixed_m2": {}, "fixed_m3": {"m": 3}, "fixed_m4": {"m": 4}, "fixed_m5": {"m": 5}, "fixed_m6": {"m": 6},
           "adaptive_a1e-2": {"m_mode": "adaptive", "alpha": 1e-2}, "adaptive_a1e-3": {"m_mode": "adaptive", "alpha": 1e-3},
           "adaptive_a1e-4": {"m_mode": "adaptive", "alpha": 1e-4}, "pretrigger_m2": {"pretrigger": True}}
STAGE_B = {"persistent": {"type_source": "persistent", "b_type_mode": "fixed"},
           "frozen": {"type_source": "frozen", "b_type_mode": "fixed"},
           "persistent_scaled": {"type_source": "persistent", "b_type_mode": "scaled"},
           "frozen_scaled": {"type_source": "frozen", "b_type_mode": "scaled"}}
# Second development pass of stage B (written after pass 1 of dev-curves, before any F1b sealed data): pass 1 found
# no admissible candidate because, for every type source, the round-1 LL / LLG ambiguity flag (b_type 0.0061 at the
# reference noise) flagged correct answers as often as wrong ones on some development runs (C6(c) margins < 0 on
# 0.5 %, 1 % and load x0.5 runs: dev/curves.json stages.B.rows.*.margin_per_run).  Pass 2 adds the two candidates
# without the flag and applies the unchanged stage-B rule to all six.  Type options do not change any detection, so
# stages C-E (detections, losses, alarms) are not affected.
STAGE_B2_NEW = {"frozen_noflag": {"type_source": "frozen", "b_type_mode": "none"},
                "persistent_noflag": {"type_source": "persistent", "b_type_mode": "none"}}
B_ORDER_2 = ["frozen", "persistent", "frozen_scaled", "persistent_scaled", "frozen_noflag", "persistent_noflag"]

STAGE_C = {"off": {"r5_abrupt": None}, "r0.3": {"r5_abrupt": 0.3}, "r0.5": {"r5_abrupt": 0.5}, "r0.7": {"r5_abrupt": 0.7}}
STAGE_D = {"off": {"r5_slow": None}}
for _T in (50, 100, 200):
    for _tau in (1.0, 1.5):
        STAGE_D[f"T{_T}_tau{_tau:g}"] = {"r5_slow": (_T, round(math.exp(-(_T / 1000.0) / _tau), 4))}
STAGE_E = {"off": {"cap_dv_pp": None}, "dv0.5": {"cap_dv_pp": 0.5}, "dv1": {"cap_dv_pp": 1.0}, "dv2": {"cap_dv_pp": 2.0}}

SELECTION_RULES = {
    "A_persistence": "Candidates STAGE_A (R5c, R5s, R9 off; type source persistent). Feasible: on every development "
                     "fault run (tune, noise 0.1-5 % x 3 seeds, 1 missing DT x 3 seeds, 4 variants) first-alert "
                     "untyped <= frozen engine, late <= frozen, quiet windows with an alarm <= frozen, no fault "
                     "detected by the frozen engine lost; no development switch-onto-fault window lost vs the frozen "
                     "engine; no development new-case window lost that the round-1 rule set (fixed_m2) detects; zero "
                     "S3 capacitor alarms on the clean switching tune half; on every development fault run zone set accuracy "
                     ">= frozen zone accuracy (count) and zone accuracy on single-zone answers >= frozen (proportion) "
                     "(C5 a, c definitions); on every development switching run "
                     "(clean, 0.5 % x 2, 2 % x 2, 5 % x 2) alarms per type <= engine + R1-R3. Choice: fewest quiet "
                     "alarms summed over the three 5 % noise runs; ties: smallest mean voltage persistence over the "
                     "bursts of the three 0.5 % noise runs (detection latency at the reference noise); then the "
                     "order of STAGE_A.",
    "B_type_source": "At the A choice: type source 'persistent' (round 1) or 'frozen' (T1), each with the round-1 "
                     "type ambiguity bound ('fixed') or the noise-scaled bound (F6t, 'scaled') (STAGE_B). A candidate "
                     "is admissible if on every development fault run its type set accuracy >= the frozen engine's "
                     "4-class type accuracy (count) and its accuracy on single-type answers >= the frozen engine's "
                     "(proportion) (C6 a, c definitions). Choice: among admissible candidates (all candidates if none "
                     "is admissible) the largest minimum over the development fault runs of the smaller of the two C6 "
                     "margins (set accuracy - frozen, in faults / 100; single-answer accuracy - frozen accuracy); ties: "
                     "the order frozen, persistent, frozen_scaled, persistent_scaled (no change beyond round 1 first).",
    "C_r5_continuity": "At A + B: R5c ratio r in STAGE_C. Choice: fewest development new-case and switch-onto-fault "
                       "windows lost vs the frozen engine (summed); among those, no development fault lost vs frozen "
                       "on any run; then fewest S1 + S3 alarms summed over the development switching runs; ties: the "
                       "largest r (keeps more rises as faults).",
    "D_r5_slow": "At A + B + C: R5s in STAGE_D. Admissible: development new-case, switch-onto-fault (development set "
                 "and development stress SOF_DT) and fault losses vs the frozen engine not above the C choice on any "
                 "set. Choice: fewest alarms in the development stress inrush windows with tau >= 0.5 s; then fewest "
                 "S1 + S3 alarms summed over the development switching runs; if no setting has fewer stress alarms "
                 "than 'off', 'off'; ties: smaller T, then smaller tau.",
    "E_capacitive": "At A-D: R9 in STAGE_E. Admissible: development new-case, switch-onto-fault and fault losses vs "
                    "the frozen engine not above the D choice on any set. Choice: fewest alarms in the development "
                    "stress capacitor windows (all L) plus S3 alarms over the development switching runs; if none "
                    "has fewer than 'off', 'off'; ties: the smallest cap_dv_pp.",
}


def _cfg_obj(d: dict, vid: str):
    from dataclasses import replace
    from src.revision import f1b_rules as B
    base = R.final_cfg_for(vid)
    base = replace(base, m=int(d.get("m", 2)))
    return B.F1bConfig(base=base, m_mode=d["m_mode"], m_max=int(d["m_max"]), alpha=float(d["alpha"]),
                       pretrigger=bool(d["pretrigger"]), type_source=d["type_source"],
                       r5_abrupt=d["r5_abrupt"], r5_slow=tuple(d["r5_slow"]) if d["r5_slow"] else None,
                       cap_dv_pp=d["cap_dv_pp"], b_type_mode=d.get("b_type_mode", "fixed"))


def dev_sets() -> dict:
    sets = dict(R.dev_sets())
    for f in sorted((DEV / "switching_noise").glob("*.jsonl.gz")):
        sets["switching_noise5/" + f.name.replace(".jsonl.gz", "")] = ("switching", str(f), "e1")
    sets["newcase"] = ("newcase", str(DEV / "newcase" / "bursts.jsonl.gz"), "newcase_dev")
    sets["stress_switch"] = ("stress_switch", str(DEV / "stress" / "switch_bursts.jsonl.gz"), "stress")
    sets["stress_sof"] = ("stress_sof", str(DEV / "stress" / "sof_bursts.jsonl.gz"), "stress")
    return sets


_CACHE: dict = {}


def _load(name: str):
    if name in _CACHE:
        return _CACHE[name]
    from src.analytics import evaluate as V
    from src.revision import f1_sets as FS
    from src.revision import f1b_sets as NS
    from src.revision import switching as S
    kind, path, key = dev_sets()[name]
    if kind in ("faults", "sotf") or (kind == "switching" and not name.startswith("switching_noise5/")):
        out = R._load_set(name)
    elif kind == "switching":
        lab = S.labels_frame(pd.read_csv(R.E1_EVENTS, parse_dates=["step"]))
        lab = lab[lab.half == "tune"]
        out = (kind, V.select_docs(R.read_docs(Path(path)), list(lab.index)), lab, None, None)
    elif kind == "newcase":
        out = (kind, R.read_docs(Path(path)), NS.newcase_labels(pd.read_parquet(DEV / "newcase" / "windows.parquet")),
               None, None)
    elif kind == "stress_switch":
        lab = FS.stress_labels(pd.read_parquet(DEV / "stress" / "switch_windows.parquet"))
        out = (kind, R.read_docs(Path(path)), lab, None, None)
    else:
        lab = FS.sotf_labels(pd.read_parquet(DEV / "stress" / "sof_windows.parquet"))
        sw = pd.read_parquet(DEV / "stress" / "sof_windows.parquet").set_index("event_id")
        lab["stype"] = [f"tau{t:g}_s{s:g}" for t, s in zip(sw.loc[lab.index].tau_s, sw.loc[lab.index].severity)]
        out = (kind, R.read_docs(Path(path)), lab, None, None)
    while len(_CACHE) >= 2:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[name] = out
    return out


def _vid(name: str) -> str:
    return name.split("/")[1] if name.startswith("variant/") else "base"


def _metrics(kind, ev, lab, ft, qt, extra=None):
    from src.analytics import evaluate as V
    from src.revision import f1_score as SC
    if kind == "faults":
        m = SC.fault_metrics(ev, lab, ft, qt, with_sets=hasattr(ev[0], "f6") if ev else False)
        r = {"detected_ids": m["detected_ids"], "quiet": m["quiet_windows_with_alarm"]["k"],
             "untyped": m["untyped_detections"]["k"], "late": m["late_detections"]["k"], "type": m["type_4class"]["k"],
             "zone": m["zone"]["k"], "n_first": m["type_4class"]["n"]}
        if "f6" in m:
            r.update({"type_set": m["f6"]["type_set_accuracy"]["k"], "type_cov_acc": m["f6"]["type_accuracy_on_covered"]["p"],
                      "zone_set": m["f6"]["zone_set_accuracy"]["k"], "zone_cov_acc": m["f6"]["zone_accuracy_on_covered"]["p"],
                      "zone_cov": m["f6"]["zone_coverage"]["k"]})
        else:
            r.update({"type_set": m["type_4class"]["k"], "type_cov_acc": m["type_4class"]["p"]})
        return r
    t = V.events_table(ev, lab)
    hit = set(t.matched.dropna().astype(int))
    if kind in ("switching", "stress_switch"):
        col = "stype"
        r = {"all": len(hit & set(lab.index)), "per_type": {str(g): len(hit & set(gg.index)) for g, gg in lab.groupby(col)}}
        if "sub" in lab:
            r["per_sub"] = {f"{a}/{b}": len(hit & set(g.index)) for (a, b), g in lab.groupby(["stype", "sub"])}
        return r
    det = sorted(hit & set(lab.index))
    first = SC._first(SC._table(ev, lab), list(lab.index))
    l2 = lab.loc[first.index]
    late = int((np.isfinite(l2.t_clear_abs_ms) & (first.onset_ms >= l2.t_clear_abs_ms)).sum())
    return {"detected_ids": det, "late": late,
            "per_stype": {str(s): len(set(det) & set(g.index)) for s, g in lab.groupby("stype")}}


def _eval_set(task):
    """All configs of one stage on one development set (and the references once)."""
    import warnings as _w
    _w.simplefilter("ignore")
    logging.basicConfig(level=logging.WARNING)
    from src.analytics import fault_engine as E
    from src.revision import f1b_rules as B
    from src.revision import fault_rules as RR
    name, cfgs, refs = task
    params, relay, _ = R.engine_inputs()
    kind, docs, lab, ft, qt = _load(name)
    kk = "faults" if kind == "faults" else kind
    out = {"refs": {}, "cfgs": {}}
    if refs:
        ev, _ = E.run_batch(docs, params, relay)
        out["refs"]["frozen"] = _metrics(kk, ev, lab, ft, qt)
        out["refs"]["r1r3"] = _metrics(kk, RR.run_batch_rules(docs, params, relay).faults, lab, ft, qt)
    for cname, d in cfgs.items():
        fr = B.run_batch(docs, params, relay, _cfg_obj(d, _vid(name)))
        r = _metrics(kk, fr.faults, lab, ft, qt)
        mv = np.array([x[2] for x in fr.m_used])
        r["m_voltage_mean"] = float(mv.mean())
        out["cfgs"][cname] = r
    return name, out


def _run_stage(sets, cfgs, refs, workers):
    from concurrent.futures import ProcessPoolExecutor
    res = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for name, r in ex.map(_eval_set, [(n, cfgs, refs) for n in sets], chunksize=1):
            res[name] = r
            print("  ", name, flush=True)
    return res


def _lost(a_ids, b_ids) -> int:
    return len(set(a_ids) - set(b_ids))


def _b_rows(rB, refs, fault_runs, cands):
    rows = {}
    for c in cands:
        diffs = {n: rB[n]["cfgs"][c]["type"] - refs[n]["frozen"]["type"] for n in fault_runs}
        m_a = {n: (rB[n]["cfgs"][c]["type_set"] - refs[n]["frozen"]["type"]) / max(1, refs[n]["frozen"]["n_first"])
               for n in fault_runs}
        m_c = {n: (rB[n]["cfgs"][c]["type_cov_acc"] if rB[n]["cfgs"][c]["type_cov_acc"] is not None else 0.0)
               - refs[n]["frozen"]["type"] / max(1, refs[n]["frozen"]["n_first"]) for n in fault_runs}
        margin = {n: min(m_a[n], m_c[n]) for n in fault_runs}
        rows[c] = {"admissible": all(v >= -1e-12 for v in margin.values()), "min_margin": min(margin.values()),
                   "margin_per_run": margin, "type_minus_frozen": diffs,
                   "type_set": {n: rB[n]["cfgs"][c]["type_set"] for n in fault_runs},
                   "type_cov_acc": {n: rB[n]["cfgs"][c]["type_cov_acc"] for n in fault_runs},
                   "frozen_type": {n: refs[n]["frozen"]["type"] for n in fault_runs}}
    return rows


def cmd_dev_curves_b2(args) -> int:
    """Stage B, second development pass (STAGE_B2_NEW): the two new candidates on the development fault runs at the
    stage-A choice; the unchanged stage-B rule over all six; C-E choices kept (type options change no detection)."""
    t0 = time.perf_counter()
    log = read_json(DEV / "curves.json")
    sets = dev_sets()
    fault_runs = [n for n in sets if sets[n][0] == "faults"]
    a_cfg = {**ROUND1_CFG, **STAGE_A[log["stages"]["A"]["choice"]]}
    cB = {k: {**a_cfg, **v} for k, v in STAGE_B2_NEW.items()}
    rB = _run_stage(fault_runs, cB, False, int(args.workers))
    rows = dict(log["stages"]["B"]["rows"])
    rows.update(_b_rows(rB, log["references"], fault_runs, list(cB)))
    pool = [c for c in B_ORDER_2 if rows[c]["admissible"]] or B_ORDER_2
    b_star = sorted(pool, key=lambda c: (-round(rows[c]["min_margin"], 9), B_ORDER_2.index(c)))[0]
    log["stages"]["B2"] = {"why": "pass 1 had no admissible candidate (round-1 type flag); see STAGE_B2_NEW comment",
                           "new_rows": {c: rows[c] for c in cB}, "choice": b_star, "order": B_ORDER_2,
                           "rule": SELECTION_RULES["B_type_source"] + " (pass 2: tie order B_ORDER_2)",
                           "run_s": round(time.perf_counter() - t0, 1)}
    all_b = {**STAGE_B, **STAGE_B2_NEW}
    chosen = dict(log["chosen"])
    chosen.update(all_b[b_star])
    log["chosen_pass1"] = log["chosen"]
    log["chosen"] = chosen
    write_json(DEV / "curves.json", log)
    print("B2:", b_star, {c: (r["admissible"], round(r["min_margin"], 4)) for c, r in rows.items()})
    print("chosen", json.dumps(chosen))
    return 0


def cmd_dev_curves(args) -> int:
    t0 = time.perf_counter()
    workers = int(args.workers)
    sets = dev_sets()
    names = list(sets)
    kinds = {n: sets[n][0] for n in names}
    fault_runs = [n for n in names if kinds[n] == "faults"]
    sw_runs = [n for n in names if kinds[n] == "switching"]
    n5 = [n for n in fault_runs if n.startswith("noise/noise_5_")]
    n05 = [n for n in fault_runs if n.startswith("noise/noise_0.5_")]
    log = {"what": "F1b development curves (development data only)", "selection_rules": SELECTION_RULES,
           "round1_cfg": ROUND1_CFG, "stages": {}}

    def full(d):
        return {**ROUND1_CFG, **d}

    # ---- stage A
    cA = {k: full(v) for k, v in STAGE_A.items()}
    rA = _run_stage(names, cA, True, workers)
    refs = {n: rA[n]["refs"] for n in names}
    rowsA = {}
    for c in cA:
        g = {n: rA[n]["cfgs"][c] for n in names}
        fe = refs
        row = {
            "untyped_le_frozen": all(g[n]["untyped"] <= fe[n]["frozen"]["untyped"] for n in fault_runs),
            "late_le_frozen": all(g[n]["late"] <= fe[n]["frozen"]["late"] for n in fault_runs),
            "quiet_le_frozen": all(g[n]["quiet"] <= fe[n]["frozen"]["quiet"] for n in fault_runs),
            "faults_lost": {n: _lost(fe[n]["frozen"]["detected_ids"], g[n]["detected_ids"]) for n in fault_runs},
            "sotf_lost": _lost(fe["sotf"]["frozen"]["detected_ids"], g["sotf"]["detected_ids"]),
            "newcase_lost_vs_round1": _lost(rA["newcase"]["cfgs"]["fixed_m2"]["detected_ids"], g["newcase"]["detected_ids"]),
            "newcase_lost_vs_frozen": _lost(fe["newcase"]["frozen"]["detected_ids"], g["newcase"]["detected_ids"]),
            "s3_clean": g["switching"]["per_type"].get("S3_capacitor", 0),
            "switching_le_r1r3": all(g[n]["per_type"].get(t, 0) <= fe[n]["r1r3"]["per_type"].get(t, 0)
                                     for n in sw_runs for t in fe[n]["r1r3"]["per_type"]),
            "switching_alarms": {n: g[n]["per_type"] for n in sw_runs},
            "quiet_5pct": {n: g[n]["quiet"] for n in n5}, "quiet_5pct_sum": sum(g[n]["quiet"] for n in n5),
            "untyped_5pct": {n: g[n]["untyped"] for n in n5}, "type_5pct": {n: g[n]["type"] for n in n5},
            "m_mean_0p5pct": float(np.mean([g[n]["m_voltage_mean"] for n in n05])),
            "m_mean_5pct": float(np.mean([g[n]["m_voltage_mean"] for n in n5])),
            "newcase_detected_per_stype": g["newcase"]["per_stype"],
            "zone_ok": all(g[n].get("zone_set", 0) >= fe[n]["frozen"]["zone"]
                           and (g[n].get("zone_cov_acc") or 0) >= fe[n]["frozen"]["zone"] / max(1, fe[n]["frozen"]["n_first"])
                           for n in fault_runs),
            "zone_5pct": {n: (g[n].get("zone_set"), g[n].get("zone_cov_acc"), fe[n]["frozen"]["zone"]) for n in n5},
        }
        row["feasible"] = (row["untyped_le_frozen"] and row["late_le_frozen"] and row["quiet_le_frozen"]
                           and all(v == 0 for v in row["faults_lost"].values()) and row["sotf_lost"] == 0
                           and row["newcase_lost_vs_round1"] == 0 and row["s3_clean"] == 0 and row["switching_le_r1r3"]
                           and row["zone_ok"])
        rowsA[c] = row
    feas = [c for c in cA if rowsA[c]["feasible"]]
    order = list(cA)
    a_star = sorted(feas, key=lambda c: (rowsA[c]["quiet_5pct_sum"], round(rowsA[c]["m_mean_0p5pct"], 6),
                                         order.index(c)))[0] if feas else None
    log["references"] = refs
    log["stages"]["A"] = {"rows": rowsA, "feasible": feas, "choice": a_star}
    print("A:", a_star, {c: (r["feasible"], r["quiet_5pct_sum"], round(r["m_mean_0p5pct"], 3)) for c, r in rowsA.items()}, flush=True)
    if a_star is None:
        write_json(DEV / "curves.json", {**log, "stop": "no stage-A candidate is feasible"})
        return 1
    cur = full(STAGE_A[a_star])

    # ---- stage B
    cB = {k: {**cur, **v} for k, v in STAGE_B.items()}
    rB = _run_stage(fault_runs, cB, False, workers)
    rowsB = {}
    for c in cB:
        diffs = {n: rB[n]["cfgs"][c]["type"] - refs[n]["frozen"]["type"] for n in fault_runs}
        m_a = {n: (rB[n]["cfgs"][c]["type_set"] - refs[n]["frozen"]["type"]) / max(1, refs[n]["frozen"]["n_first"])
               for n in fault_runs}
        m_c = {n: (rB[n]["cfgs"][c]["type_cov_acc"] if rB[n]["cfgs"][c]["type_cov_acc"] is not None else 0.0)
               - refs[n]["frozen"]["type"] / max(1, refs[n]["frozen"]["n_first"]) for n in fault_runs}
        margin = {n: min(m_a[n], m_c[n]) for n in fault_runs}
        rowsB[c] = {"admissible": all(v >= -1e-12 for v in margin.values()), "min_margin": min(margin.values()),
                    "margin_per_run": margin, "type_minus_frozen": diffs,
                    "type_set": {n: rB[n]["cfgs"][c]["type_set"] for n in fault_runs},
                    "type_cov_acc": {n: rB[n]["cfgs"][c]["type_cov_acc"] for n in fault_runs},
                    "frozen_type": {n: refs[n]["frozen"]["type"] for n in fault_runs}}
    b_order = ["frozen", "persistent", "frozen_scaled", "persistent_scaled"]
    pool = [c for c in b_order if rowsB[c]["admissible"]] or b_order
    b_star = sorted(pool, key=lambda c: (-round(rowsB[c]["min_margin"], 9), b_order.index(c)))[0]
    log["stages"]["B"] = {"rows": rowsB, "choice": b_star}
    print("B:", b_star, {c: (r["admissible"], round(r["min_margin"], 4)) for c, r in rowsB.items()}, flush=True)
    cur = {**cur, **STAGE_B[b_star]}

    # ---- stage C
    c_sets = fault_runs + sw_runs + ["sotf", "newcase", "stress_sof", "stress_switch"]
    cC = {k: {**cur, **v} for k, v in STAGE_C.items()}
    rC = _run_stage(c_sets, cC, False, workers)

    def losses(res, c):
        return {"newcase": _lost(refs["newcase"]["frozen"]["detected_ids"], res["newcase"]["cfgs"][c]["detected_ids"]),
                "sotf": _lost(refs["sotf"]["frozen"]["detected_ids"], res["sotf"]["cfgs"][c]["detected_ids"]),
                "stress_sof": _lost(refs["stress_sof"]["frozen"]["detected_ids"], res["stress_sof"]["cfgs"][c]["detected_ids"]),
                "faults": {n: _lost(refs[n]["frozen"]["detected_ids"], res[n]["cfgs"][c]["detected_ids"]) for n in fault_runs}}

    def s1s3(res, c):
        return sum(res[n]["cfgs"][c]["per_type"].get("S1_inrush", 0) + res[n]["cfgs"][c]["per_type"].get("S3_capacitor", 0)
                   for n in sw_runs)

    rowsC = {}
    for c in cC:
        L = losses(rC, c)
        rowsC[c] = {"losses": L, "nc_sotf_lost": L["newcase"] + L["sotf"], "faults_lost_any": any(v > 0 for v in L["faults"].values()),
                    "s1s3_switching": s1s3(rC, c), "newcase_detected_per_stype": rC["newcase"]["cfgs"][c]["per_stype"],
                    "stress_switch_per_sub": rC["stress_switch"]["cfgs"][c].get("per_sub")}
    okC = [c for c in cC if not rowsC[c]["faults_lost_any"]]
    rval = {"off": -1.0, "r0.3": 0.3, "r0.5": 0.5, "r0.7": 0.7}
    c_star = sorted(okC, key=lambda c: (rowsC[c]["nc_sotf_lost"], rowsC[c]["s1s3_switching"], -rval[c]))[0]
    log["stages"]["C"] = {"rows": rowsC, "choice": c_star}
    print("C:", c_star, {c: (r["nc_sotf_lost"], r["s1s3_switching"], r["faults_lost_any"]) for c, r in rowsC.items()}, flush=True)
    cur = {**cur, **STAGE_C[c_star]}
    baseC = rowsC[c_star]["losses"]

    def not_worse(L, base):
        return (L["newcase"] <= base["newcase"] and L["sotf"] <= base["sotf"] and L["stress_sof"] <= base["stress_sof"]
                and all(L["faults"][n] <= base["faults"][n] for n in fault_runs))

    # ---- stage D
    cD = {k: {**cur, **v} for k, v in STAGE_D.items()}
    rD = _run_stage(c_sets, cD, False, workers)
    rowsD = {}
    for c in cD:
        L = losses(rD, c)
        ps = rD["stress_switch"]["cfgs"][c].get("per_sub", {})
        slow = sum(v for k, v in ps.items() if k.startswith("S1_inrush/tau") and float(k.split("tau")[1].split("_")[0]) >= 0.5)
        rowsD[c] = {"losses": L, "admissible": not_worse(L, baseC), "stress_inrush_alarms_tau_ge_0p5": slow,
                    "stress_inrush_per_sub": {k: v for k, v in ps.items() if k.startswith("S1")},
                    "s1s3_switching": s1s3(rD, c)}
    admD = [c for c in cD if rowsD[c]["admissible"]]
    d_order = list(cD)
    d_star = sorted(admD, key=lambda c: (rowsD[c]["stress_inrush_alarms_tau_ge_0p5"], rowsD[c]["s1s3_switching"],
                                         d_order.index(c)))[0]
    if rowsD[d_star]["stress_inrush_alarms_tau_ge_0p5"] >= rowsD["off"]["stress_inrush_alarms_tau_ge_0p5"]:
        d_star = "off"
    log["stages"]["D"] = {"rows": rowsD, "choice": d_star}
    print("D:", d_star, {c: (r["admissible"], r["stress_inrush_alarms_tau_ge_0p5"], r["s1s3_switching"]) for c, r in rowsD.items()}, flush=True)
    cur = {**cur, **STAGE_D[d_star]}
    baseD = rowsD[d_star]["losses"]

    # ---- stage E
    cE = {k: {**cur, **v} for k, v in STAGE_E.items()}
    rE = _run_stage(c_sets, cE, False, workers)
    rowsE = {}
    for c in cE:
        L = losses(rE, c)
        ps = rE["stress_switch"]["cfgs"][c].get("per_sub", {})
        cap = sum(v for k, v in ps.items() if k.startswith("S3"))
        s3 = sum(rE[n]["cfgs"][c]["per_type"].get("S3_capacitor", 0) for n in sw_runs)
        rowsE[c] = {"losses": L, "admissible": not_worse(L, baseD), "stress_cap_alarms": cap, "s3_switching": s3,
                    "stress_cap_per_sub": {k: v for k, v in ps.items() if k.startswith("S3")},
                    "s1s3_switching": s1s3(rE, c)}
    admE = [c for c in cE if rowsE[c]["admissible"]]
    dv = {"off": 99.0, "dv0.5": 0.5, "dv1": 1.0, "dv2": 2.0}
    e_star = sorted(admE, key=lambda c: (rowsE[c]["stress_cap_alarms"] + rowsE[c]["s3_switching"], dv[c]))[0]
    if rowsE[e_star]["stress_cap_alarms"] + rowsE[e_star]["s3_switching"] >= rowsE["off"]["stress_cap_alarms"] + rowsE["off"]["s3_switching"]:
        e_star = "off"
    log["stages"]["E"] = {"rows": rowsE, "choice": e_star}
    print("E:", e_star, {c: (r["admissible"], r["stress_cap_alarms"], r["s3_switching"]) for c, r in rowsE.items()}, flush=True)
    cur = {**cur, **STAGE_E[e_star]}
    # final development table of the chosen config (stage E row of the choice) for the report
    log["chosen"] = cur
    log["chosen_dev"] = {n: rE[n]["cfgs"][e_star] for n in c_sets}
    log["run_s"] = round(time.perf_counter() - t0, 1)
    write_json(DEV / "curves.json", log)
    print("chosen", json.dumps(cur))
    return 0


# --------------------------------------------------------------------------------------------------
# pre-registration, sealed sets, scoring
# --------------------------------------------------------------------------------------------------

SEALED_STREAMS = {"switching": "revision.f1b.switching", "switching_noise": "revision.f1b.switching_noise.<level>.<seed>",
                  "sotf": "revision.f1b.sotf", "faults": "revision.f1b.faults",
                  "noise": "revision.f1b.sealed_noise.<level>.<seed>",
                  "missing_dt": "revision.f1b.sealed_missing_dt.1.<seed>",
                  "newcase": "revision.f1b.newcase", "stress": "revision.f1b.stress",
                  "duration_sweep": "revision.f1b.duration_sweep", "noise_sweep": "revision.f1b.g11_noise.<kind>.<level>"}
# Stream names drawn once by the pre-cp1 dry run on throw-away records (outside the repository, never scored),
# because the dry run did not yet route these families through SEALED_STREAMS: retired, never used for a sealed set.
RETIRED_STREAMS = ["revision.f1b.noise.5.0", "revision.f1b.missing_dt.1.0", "revision.f1b.noise_sweep.white.10",
                   "revision.f1b.noise_sweep.ar1_0.8.2"]


def stream_name(family: str, **kw) -> str:
    s = SEALED_STREAMS[family]
    for k, v in kw.items():
        s = s.replace(f"<{k}>", str(v))
    assert "<" not in s and s not in RETIRED_STREAMS, s
    return s
SEALED_VARIANTS = R.SEALED_VARIANTS
SEALED_NOISE_LEVELS = R.SEALED_NOISE_LEVELS
SEALED_SEEDS = R.SEALED_SEEDS
SEALED_SW_NOISE = ((0.5, 0), (0.5, 1), (2.0, 0), (2.0, 1), (5.0, 0), (5.0, 1))
SEALED_SOTF_PER_TYPE = 50
SEALED_SOTF_FIRST_ID = 33001
SEALED_FAULT_ID_OFFSET = 35000
SEALED_SWITCH_ID_OFFSET = 40000
SEALED_NEWCASE_PER_TYPE = 40
SEALED_NEWCASE_FIRST_ID = 36001
STRESS_FIRST_ID = 50001
SWEEP_FIRST_ID = 52001
G11_NOISE = (("white", 7.5), ("white", 10.0), ("white", 15.0), ("ar1_0.5", 2.0), ("ar1_0.8", 2.0), ("ar1_0.95", 2.0),
             ("ar1_0.8", 5.0))
FROZEN_FILES = ["src/revision/f1b_rules.py", "src/revision/f1b_sets.py", "src/revision/f1b_score.py",
                "scripts/revision_f1b.py", "results/revision/f1b/preregistration.json"]


def criteria_text() -> dict:
    """Round-1 criteria C1-C7 verbatim (revision_f1.CRITERIA, round-1 thresholds), applied with 'final' = the F1b
    rule set; plus the extended criteria on the new sets."""
    c = {k: v for k, v in R.CRITERIA.items() if k.startswith("C")}
    c["verdict_primary"] = ("unchanged from round 1: F1 rules pass = C1 and C2 and C3 and C4 and C7; F6 passes = C5 and "
                            "C6; 'final' = the F1b rule set; every run including the 5 % noise runs; thresholds "
                            "thresholds.zone_coverage_base and type_coverage_base of the round-1 pre-registration")
    c["C8_newcase_not_lost"] = ("new-case set (FUSE_DT, SOF_FUSE, ARC_SELF, SOF_ARC; 40 windows each): no window "
                                "detected by the frozen engine is missed by the F1b rule set (lost = 0); Wilson "
                                "interval of lost / frozen-detected and losses per sub-type reported")
    c["C9_switching_noise"] = ("sealed switching set with noise (0.5, 2, 5 % x 2 seeds): in every noisy run, for "
                               "every switching type, windows with an alarm under the F1b rule set <= engine + R1-R3")
    c["verdict_extended"] = "primary verdict and C8 and C9 (extended, on sets that round 1 did not have)"
    return c


def cmd_prereg(args) -> int:
    from src.revision import f1b_rules as B
    from src.revision import f1b_sets as NS
    from src.revision import f1_sets as FS
    curves = read_json(DEV / "curves.json")
    cur = curves["chosen"]
    r1 = read_json(R.PREREG)
    pr = {
        "package": "f1b (round 2 of f1 = F1 + F6), paper revision 1010; extension designed AFTER the round-1 sealed "
                   "results were seen; round 1 stays the result of record",
        "round1": {"prereg_commit": read_json(R.OUT / "scored_once.json")["prereg_commit"],
                   "report": "results/revision/f1/report.md"},
        "dataset": "v2",
        "solution_log": "results/revision/f1b/solution_log.md",
        "rules": {"code": "src/revision/f1b_rules.py", "docstring": B.__doc__},
        "f1b_rule_set": {"options": cur, "base": "round-1 final rule set per network (results/revision/f1/"
                         "preregistration.json final_rule_set, eps_per_network)", "tau_min_s_R5c": B.TAU_MIN_S},
        "development": {"curves": "results/revision/f1b/dev/curves.json", "selection_rules": SELECTION_RULES,
                        "choices": {k: v["choice"] for k, v in curves["stages"].items()}},
        "comparisons": {"frozen": "fault_engine.run_batch", "r1r3": "fault_rules.run_batch_rules (E1)",
                        "f1": "round-1 final rule set (f1_rules.run_batch, round-1 pre-registered config)"},
        "sealed_sets": {
            "streams": SEALED_STREAMS, "retired_streams_dry_run": RETIRED_STREAMS,
            "round1_streams_not_reused": ROUND1_STREAMS_USED,
            "switching": f"switching.draw_events, rng {SEALED_STREAMS['switching']}, 300 windows, ids + {SEALED_SWITCH_ID_OFFSET}",
            "switching_noise": f"E5 noise model on the sealed switching records at {list(SEALED_SW_NOISE)} (level %, seed)",
            "sotf": f"f1_sets.draw_sotf, {SEALED_SOTF_PER_TYPE} per sub-type, ids from {SEALED_SOTF_FIRST_ID}",
            "faults": f"faults.make_event_set(n_faults=100, n_quiet=100), ids + {SEALED_FAULT_ID_OFFSET}, on "
                      f"{list(SEALED_VARIANTS)} with f1_sets.simulate_events",
            "noise": f"base-network records: noise {list(SEALED_NOISE_LEVELS)} % x seeds {list(SEALED_SEEDS)}; 1 missing DT x seeds",
            "newcase": f"f1b_sets.draw_newcases, {SEALED_NEWCASE_PER_TYPE} per sub-type {list(NS.NEW_TYPES)}, ids from "
                       f"{SEALED_NEWCASE_FIRST_ID}; t_dev log-uniform {NS.T_DEV_RANGE_S} s; arc elongation "
                       f"{NS.G_RANGE_MPS} m/s",
            "stress": {"round1_grid": {"inrush_tau_s": FS.STRESS_TAU_S, "inrush_severity": FS.STRESS_SEVERITY,
                                       "sof_tau_s": FS.STRESS_SOF_TAU_S, "sof_severity": FS.STRESS_SOF_SEVERITY,
                                       "cap_transient_samples": FS.STRESS_CAP_L, "repeats": FS.STRESS_REPEATS},
                       "duration_sweep_s": NS.SWEEP_T_DEV_S, "duration_repeats": NS.SWEEP_REPEATS,
                       "noise_sweep": G11_NOISE,
                       "breaking_points": "inrush: smallest tau per severity with an alarm; capacitor: smallest L with an "
                                          "alarm; duration: largest t_dev with a frozen-detected window lost; noise: "
                                          "smallest level with quiet alarms > frozen or > 5 / 100"},
            "order": "generated only after this file is committed and tagged revision-f1b-cp1; scored once",
        },
        "criteria": criteria_text(),
        "thresholds": r1["thresholds"],
        "metrics_code": "src/revision/f1b_score.py, src/revision/f1_score.py, scripts/revision_f1.evaluate_criteria",
    }
    write_json(PREREG, pr)
    md = ["# F1b pre-registration (generated by `scripts/revision_f1b.py prereg` from preregistration.json)", "",
          "Round 2 of package f1, designed after the round-1 sealed results were seen; round 1 is the result of "
          "record. Design fixed on development data (`dev/curves.json`, `solution_log.md`).", "",
          "## F1b rule set", "", "```json", json.dumps(cur, indent=1), "```", "",
          "Stage choices: " + json.dumps(pr["development"]["choices"]), "", "## Criteria", ""]
    md += [f"- **{k}**: {v}" for k, v in pr["criteria"].items()]
    md += ["", f"Thresholds (round 1, unchanged): {json.dumps(pr['thresholds'])}", "", "## Sealed sets", ""]
    md += [f"- {k}: {json.dumps(v) if not isinstance(v, str) else v}" for k, v in pr["sealed_sets"].items()]
    (OUT / "preregistration.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(pr["development"]["choices"]), json.dumps(cur))
    return 0


def check_prereg() -> str:
    import subprocess
    if not PREREG.exists():
        raise SystemExit("no pre-registration")
    for f in FROZEN_FILES:
        R._git("ls-files", "--error-unmatch", f)
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", f], cwd=ROOT).returncode != 0:
            raise SystemExit(f"{f} has uncommitted changes")
    return R._git("rev-list", "-n", "1", "revision-f1b-cp1")


def f1b_cfg_for(vid: str):
    return _cfg_obj(read_json(PREREG)["f1b_rule_set"]["options"], vid)


def add_noise_ar1(items, sigma_pct: float, rho: float, rng):
    """G11: multiplicative AR(1) noise per record column with the same marginal sigma (white noise: rho = 0)."""
    import revision_e5_common as C
    s = sigma_pct / 100.0
    out = []
    for it in items:
        r = C._copy_rec(it["rec"])
        for attr in ("voltage_v", "current_a"):
            x = getattr(r, attr)
            e = rng.standard_normal(x.shape)
            z = np.empty_like(e)
            z[0] = e[0]
            c = math.sqrt(1.0 - rho * rho)
            for k in range(1, len(e)):
                z[k] = rho * z[k - 1] + c * e[k]
            setattr(r, attr, np.clip(x * (1.0 + s * z), 0.0, None))
        out.append({**it, "rec": r})
    return out


def cmd_seal_build(args) -> int:
    from src.data_source import config
    from src.data_source import faults as F
    from src.data_source import meter_server as ms
    from src.data_source.feeder_model import build_network
    from src.revision import e6_perturb as P
    from src.revision import f1_sets as FS
    from src.revision import switching as S
    import revision_e1 as E1S
    tag = check_prereg()
    marker = SEALED / "generated.json"
    if marker.exists() and not args.again:
        raise SystemExit("sealed sets already generated")
    write_json(marker, {"started_utc": pd.Timestamp.now(tz="UTC").isoformat(), "prereg_commit": tag,
                        "head": R._git("rev-parse", "HEAD"), "streams": SEALED_STREAMS,
                        "previous": read_json(marker) if marker.exists() else None})
    t0 = time.perf_counter()
    info = read_json(SEALED / "build_info.json") if (SEALED / "build_info.json").exists() else {}
    parts = args.part or ["switching", "sotf", "faults", "noise", "newcase", "stress", "sweeps"]
    net = build_network("B")
    if "switching" in parts:
        ev = S.draw_events(list(net["dts"].name), S.lv_circuits(R.LV_DEVICES), E1S.fault_labels(),
                           rng=config.rng(SEALED_STREAMS["switching"]))
        ev["event_id"] = ev.event_id + SEALED_SWITCH_ID_OFFSET
        d = SEALED / "switching"
        d.mkdir(parents=True, exist_ok=True)
        ev.to_csv(d / "switching_events.csv", index=False)
        recs = E1S.build_records(ev)
        ms.save_event_file(d / "records.npz", recs)
        info["switching"] = {"windows": int(len(ev)), "records": len(recs),
                             "documents": E1S.to_docs(d / "records.npz", d / "bursts.jsonl.gz")}
        info["switching_noise"] = build_switch_noise(ev.event_id, d / "records.npz", SEALED_SW_NOISE,
                                                     SEALED_STREAMS["switching_noise"].replace("<level>", "{level}")
                                                     .replace("<seed>", "{seed}"), d / "noise", "f1b-sw")
        print(info["switching"], flush=True)
    if "sotf" in parts:
        info["sotf"] = R.build_sotf_set(SEALED_STREAMS["sotf"], SEALED_SOTF_PER_TYPE, SEALED_SOTF_FIRST_ID, SEALED / "sotf")
        print(info["sotf"], flush=True)
    if "faults" in parts:
        events = F.make_event_set(net, n_faults=100, n_quiet=100, rng=config.rng(SEALED_STREAMS["faults"]))
        events["event_id"] = events.event_id + SEALED_FAULT_ID_OFFSET
        (SEALED / "faults").mkdir(parents=True, exist_ok=True)
        events.to_parquet(SEALED / "faults" / "events.parquet")
        info["faults"] = {}
        for vid in SEALED_VARIANTS:
            t1 = time.perf_counter()
            bursts, sim = FS.simulate_events(P.VARIANTS[vid], events, R.YEAR_V2)
            folder = SEALED / "faults" / vid
            docs = P.burst_documents(bursts, folder / "records.npz", f"f1b-sealed-{vid}")
            R.write_docs(folder / "bursts.jsonl.gz", docs)
            sim.to_parquet(folder / "sim.parquet")
            info["faults"][vid] = {"documents": len(docs), "events": int(len(sim)),
                                   "not_cleared": int((~sim[sim.kind == "fault"].cleared).sum()),
                                   "class_mismatches": int(sim.class_mismatches.sum()), "run_s": round(time.perf_counter() - t1, 1)}
            print(vid, info["faults"][vid], flush=True)
    if "noise" in parts:
        sim = pd.read_parquet(SEALED / "faults" / "base" / "sim.parquet")
        items = R.load_items(SEALED / "faults" / "base" / "records.npz", set(sim.event_id.astype(int)))
        info["noise"] = {}
        runs = [("noise", lv, s) for lv in SEALED_NOISE_LEVELS for s in SEALED_SEEDS] + \
               [("missing_dt", 1, s) for s in SEALED_SEEDS]
        for kind, lv, s in runs:
            stream = stream_name(kind, level=f"{lv:g}", seed=s) if kind == "noise" else stream_name(kind, seed=s)
            docs, rej = R.records_to_docs(R.perturb_items(items, kind, lv, config.rng(stream)), f"f1b-sealed-{kind}-{lv:g}-{s}")
            R.write_docs(SEALED / "noise" / f"{kind}_{lv:g}_s{s}.jsonl.gz", docs)
            info["noise"][f"{kind}_{lv:g}_s{s}"] = {"documents": len(docs), "rejected": rej, "stream": stream}
        print("noise", len(info["noise"]), flush=True)
    if "newcase" in parts:
        info["newcase"] = build_newcase_set(SEALED_STREAMS["newcase"], SEALED_NEWCASE_PER_TYPE, SEALED_NEWCASE_FIRST_ID,
                                            SEALED / "newcase")
        print(info["newcase"], flush=True)
    if "stress" in parts:
        info["stress"] = build_stress(SEALED_STREAMS["stress"], STRESS_FIRST_ID, SEALED / "stress")
        print(info["stress"], flush=True)
    if "sweeps" in parts:
        info["duration_sweep"] = build_newcase_set(SEALED_STREAMS["duration_sweep"], 0, SWEEP_FIRST_ID,
                                                   SEALED / "duration_sweep", sweep=True)
        sim = pd.read_parquet(SEALED / "faults" / "base" / "sim.parquet")
        items = R.load_items(SEALED / "faults" / "base" / "records.npz", set(sim.event_id.astype(int)))
        info["noise_sweep"] = {}
        for kind, lv in G11_NOISE:
            stream = stream_name("noise_sweep", kind=kind, level=f"{lv:g}")
            rng = config.rng(stream)
            pert = R.perturb_items(items, "noise", lv, rng) if kind == "white" else \
                add_noise_ar1(items, lv, float(kind.split("_")[1]), rng)
            docs, rej = R.records_to_docs(pert, f"f1b-g11-{kind}-{lv:g}")
            R.write_docs(SEALED / "noise_sweep" / f"{kind}_{lv:g}.jsonl.gz", docs)
            info["noise_sweep"][f"{kind}_{lv:g}"] = {"documents": len(docs), "rejected": rej, "stream": stream}
        print("sweeps", info["duration_sweep"], info["noise_sweep"], flush=True)
    info["run_s"] = round(time.perf_counter() - t0, 1)
    write_json(SEALED / "build_info.json", info)
    return 0


def _sealed_task(task):
    import warnings as _w
    _w.simplefilter("ignore")
    logging.basicConfig(level=logging.WARNING)
    from src.revision import f1_sets as FS
    from src.revision import f1b_score as SB
    from src.revision import f1b_sets as NS
    from src.revision import switching as S
    kind, name = task
    params, relay, _ = R.engine_inputs()
    if kind == "faults":
        vid = name if name in SEALED_VARIANTS else "base"
        sim = pd.read_parquet(SEALED / "faults" / vid / "sim.parquet")
        lab = FS.fault_labels(sim)
        ft = sorted(int(i) for i in lab.index[lab.kind == "fault"])
        qt = sorted(int(i) for i in lab.index[lab.kind == "quiet"])
        if name in SEALED_VARIANTS:
            path = SEALED / "faults" / vid / "bursts.jsonl.gz"
        elif name.startswith(("white_", "ar1_")):
            path = SEALED / "noise_sweep" / f"{name}.jsonl.gz"
        else:
            path = SEALED / "noise" / f"{name}.jsonl.gz"
        return kind, name, SB.score_fault_set(R.read_docs(path), lab, ft, qt, params, relay, R.final_cfg_for(vid),
                                              f1b_cfg_for(vid))
    if kind in ("switching", "switching_noise"):
        ev = pd.read_csv(SEALED / "switching" / "switching_events.csv", parse_dates=["step"])
        lab = S.labels_frame(ev)
        lab["stype_sub"] = lab.stype + "/" + lab["sub"]
        path = SEALED / "switching" / ("bursts.jsonl.gz" if kind == "switching" else f"noise/{name}.jsonl.gz")
        return kind, name, SB.score_windows(R.read_docs(path), lab, params, relay, R.final_cfg_for("base"),
                                            f1b_cfg_for("base"), group_cols=("stype", "stype_sub"))
    if kind == "sotf":
        lab = FS.sotf_labels(pd.read_parquet(SEALED / "sotf" / "windows.parquet"))
        return kind, name, SB.score_sotf(R.read_docs(SEALED / "sotf" / "bursts.jsonl.gz"), lab, params, relay,
                                         R.final_cfg_for("base"), f1b_cfg_for("base"))
    if kind in ("newcase", "duration_sweep"):
        folder = SEALED / kind
        tab = pd.read_parquet(folder / "windows.parquet")
        lab = NS.newcase_labels(tab)
        if kind == "duration_sweep":
            lab["stype"] = [f"{s}/t{t:g}" for s, t in zip(tab.set_index("event_id").loc[lab.index].stype,
                                                           tab.set_index("event_id").loc[lab.index].sweep_t_dev_s)]
        return kind, name, SB.score_sotf(R.read_docs(folder / "bursts.jsonl.gz"), lab, params, relay,
                                         R.final_cfg_for("base"), f1b_cfg_for("base"))
    if kind == "stress_switch":
        lab = FS.stress_labels(pd.read_parquet(SEALED / "stress" / "switch_windows.parquet"))
        return kind, name, SB.score_windows(R.read_docs(SEALED / "stress" / "switch_bursts.jsonl.gz"), lab, params, relay,
                                            R.final_cfg_for("base"), f1b_cfg_for("base"), group_cols=("stype", "sub"))
    if kind == "stress_sof":
        lab = FS.sotf_labels(pd.read_parquet(SEALED / "stress" / "sof_windows.parquet"))
        sw = pd.read_parquet(SEALED / "stress" / "sof_windows.parquet").set_index("event_id")
        lab["stype"] = [f"tau{t:g}_s{s:g}" for t, s in zip(sw.loc[lab.index].tau_s, sw.loc[lab.index].severity)]
        return kind, name, SB.score_sotf(R.read_docs(SEALED / "stress" / "sof_bursts.jsonl.gz"), lab, params, relay,
                                         R.final_cfg_for("base"), f1b_cfg_for("base"))
    raise ValueError(kind)


def cmd_score(args) -> int:
    from concurrent.futures import ProcessPoolExecutor
    tag = check_prereg()
    if not (SEALED / "generated.json").exists():
        raise SystemExit("sealed sets not generated")
    marker = OUT / "scored_once.json"
    if marker.exists() and not args.again:
        raise SystemExit("already scored once")
    write_json(marker, {"scored_utc": pd.Timestamp.now(tz="UTC").isoformat(), "prereg_commit": tag,
                        "head": R._git("rev-parse", "HEAD"), "correction": args.correction,
                        "previous_attempt": read_json(marker) if marker.exists() else None})
    write_json(OUT / "labels_opened.json", {"opened_utc": pd.Timestamp.now(tz="UTC").isoformat(), "prereg_commit": tag,
                                            "sets": "all sealed sets of results/revision/f1b/sealed/generated.json"})
    t0 = time.perf_counter()
    tasks = [("faults", v) for v in SEALED_VARIANTS]
    tasks += [("faults", f"noise_{lv:g}_s{s}") for lv in SEALED_NOISE_LEVELS for s in SEALED_SEEDS]
    tasks += [("faults", f"missing_dt_1_s{s}") for s in SEALED_SEEDS]
    tasks += [("faults", f"{k}_{lv:g}") for k, lv in G11_NOISE]
    tasks += [("switching", "switching")] + [("switching_noise", f"noise_{lv:g}_s{s}") for lv, s in SEALED_SW_NOISE]
    tasks += [("sotf", "sotf"), ("newcase", "newcase"), ("duration_sweep", "duration_sweep"),
              ("stress_switch", "stress_switch"), ("stress_sof", "stress_sof")]
    res = {}
    with ProcessPoolExecutor(max_workers=int(args.workers)) as ex:
        for kind, name, r in ex.map(_sealed_task, tasks, chunksize=1):
            res.setdefault(kind, {})[name] = r
            print("scored", kind, name, flush=True)
    write_json(OUT / "scores.json", {"package": "f1b", "prereg_commit": tag, "head": R._git("rev-parse", "HEAD"),
                                     "run_s": round(time.perf_counter() - t0, 1), "scores": res})
    return cmd_evaluate(args)


def _view(sc: dict, final: str) -> dict:
    """scores with rule set ``final`` renamed 'final' (frozen and r1r3 kept): the input shape of the round-1
    criteria code (revision_f1.evaluate_criteria)."""
    def pick(d):
        return {"frozen": d["frozen"], "r1r3": d["r1r3"], "final": d[final]}
    out = {"faults": {r: pick(v) for r, v in sc["faults"].items() if not r.startswith(("white_", "ar1_"))},
           "sotf": {"sotf": pick(sc["sotf"]["sotf"])}, "switching": {"switching": pick(sc["switching"]["switching"])}}
    for r in out["faults"]:
        out["faults"][r]["final"] = dict(out["faults"][r]["final"])
    return out


def evaluate_all(sc: dict) -> dict:
    """Primary verdict: round-1 criteria code unchanged (revision_f1.evaluate_criteria, round-1 thresholds), with
    its sealed switching path pointed at the F1b sealed switching set; for 'final' = f1b (primary) and = f1 (the
    round-1 method on the new set, comparison).  Extended criteria C8, C9."""
    from src.analytics import evaluate as V
    old = R.SEALED
    try:
        R.SEALED = SEALED
        prim = R.evaluate_criteria(_view(sc, "f1b"))
        r1 = R.evaluate_criteria(_view(sc, "f1"))
    finally:
        R.SEALED = old
    ext = {}
    for k in ("f1b", "f1"):
        nc = sc["newcase"]["newcase"]
        a, b = set(nc["frozen"]["detected_ids"]), set(nc[k]["detected_ids"])
        c8 = {"pass": len(a - b) == 0, "lost": sorted(a - b), "lost_rate_wilson": V.wilson(len(a - b), len(a)) if a else None,
              "per_stype": nc[k]["lost_per_stype"]}
        sn = sc["switching_noise"]
        per = {r: {t: {"final": sn[r][k]["per_stype"][t]["k"], "r1r3": sn[r]["r1r3"]["per_stype"][t]["k"],
                       "frozen": sn[r]["frozen"]["per_stype"][t]["k"]} for t in sn[r][k]["per_stype"]} for r in sorted(sn)}
        c9 = {"pass": all(v["final"] <= v["r1r3"] for x in per.values() for v in x.values()), "per_run": per}
        ext[k] = {"C8_newcase_not_lost": c8, "C9_switching_noise": c9}
    verdict = {"primary": prim["verdict"],
               "extended": {"F1_rules": prim["verdict"]["F1_rules"] and ext["f1b"]["C8_newcase_not_lost"]["pass"]
                            and ext["f1b"]["C9_switching_noise"]["pass"], "F6_zone_type": prim["verdict"]["F6_zone_type"]},
               "round1_method_on_new_set_primary": r1["verdict"]}
    return {"primary_f1b": prim, "round1_method_f1": r1, "extended": ext, "verdict": verdict}


def stress_breaks(sc: dict) -> dict:
    import re
    out = {"inrush": {}, "capacitor": {}, "sof": {}, "duration": {}, "noise": {}}
    st = sc["stress_switch"]["stress_switch"]
    for rs in ("frozen", "r1r3", "f1", "f1b"):
        per = st[rs]["per_sub"]
        tau_alarm = {}
        for sub, w in per.items():
            m = re.match(r"tau([\d.]+)_s([\d.]+)", sub)
            if m:
                tau_alarm.setdefault(float(m.group(2)), {})[float(m.group(1))] = w["k"]
        out["inrush"][rs] = {f"severity_{s:g}": {"alarms_by_tau": {f"{t:g}": k for t, k in sorted(d.items())},
                                                  "breaking_tau_s": min([t for t, k in d.items() if k > 0], default=None)}
                             for s, d in sorted(tau_alarm.items())}
        cap = {int(sub.split("_L")[1]): w["k"] for sub, w in per.items() if "_L" in sub}
        out["capacitor"][rs] = {"alarms_by_L": {str(L): k for L, k in sorted(cap.items())},
                                "breaking_L_samples": min([L for L, k in cap.items() if k > 0], default=None)}
        so = sc["stress_sof"]["stress_sof"][rs]
        out["sof"][rs] = {"detected_per_tau_severity": {k: v["k"] for k, v in so["per_stype"].items()},
                          "late": so["late_detections"], "lost_vs_frozen": so.get("lost_vs_frozen")}
        du = sc["duration_sweep"]["duration_sweep"][rs]
        out["duration"][rs] = {"detected_per_stype_duration": {k: f"{v['k']}/{v['n']}" for k, v in du["per_stype"].items()},
                               "lost_vs_frozen_per": du.get("lost_per_stype")}
        fz = sc["faults"]
        out["noise"][rs] = {r: {"quiet": fz[r][rs]["quiet_windows_with_alarm"]["k"], "untyped": fz[r][rs]["untyped_detections"]["k"],
                                "type_4class": fz[r][rs]["type_4class"]["k"], "detected": fz[r][rs]["detected"]["k"],
                                "lost_vs_frozen": fz[r][rs].get("paired", {}).get("lost_k")}
                            for r in fz if r.startswith(("white_", "ar1_", "noise_5"))}
    return out


def cmd_evaluate(args) -> int:
    sc = read_json(OUT / "scores.json")
    crit = evaluate_all(sc["scores"])
    write_json(OUT / "criteria.json", {"prereg_commit": sc["prereg_commit"], **crit, "stress": stress_breaks(sc["scores"])})
    print(json.dumps(crit["verdict"]))
    print({k: v["pass"] for k, v in crit["primary_f1b"].items() if isinstance(v, dict) and "pass" in v})
    return 0


RS_T = ("frozen", "r1r3", "f1", "f1b")


def _p(x) -> str:
    return "-" if x is None else f"{x:.3f}"


def _w(x) -> str:
    if not x or x.get("n") in (None, 0):
        return "-"
    return f"{x['k']}/{x['n']} [{x['lo']:.3f}, {x['hi']:.3f}]"


def cmd_tables(args) -> int:
    """results_tables.md and results.json from scores.json and criteria.json (formatting only)."""
    sc = read_json(OUT / "scores.json")["scores"]
    cr = read_json(OUT / "criteria.json")
    fr = sc["faults"]
    order = list(SEALED_VARIANTS) + [f"noise_{lv:g}_s{s}" for lv in SEALED_NOISE_LEVELS for s in SEALED_SEEDS] + \
        [f"missing_dt_1_s{s}" for s in SEALED_SEEDS]
    L = ["# F1b sealed results (generated by scripts/revision_f1b.py tables from scores.json / criteria.json)", "",
         "Rule sets: frozen engine / engine + R1-R3 / round-1 final rule set (f1) / F1b rule set (f1b), all on the "
         "same new sealed documents.", "",
         "## Fault runs (fresh draw, 100 faults + 100 quiet windows per run)", "",
         "Source: `results/revision/f1b/scores.json` `scores.faults.<run>.<ruleset>`.", "",
         "| Run | Lost vs frozen (f1 / f1b) | Quiet alarms frozen / r1r3 / f1 / f1b | Late frozen / f1 / f1b | "
         "Untyped frozen / f1 / f1b | Type 4-class frozen / f1 / f1b | f1b type set / cov. acc. | Zone frozen / f1 / f1b | "
         "f1b zone set / coverage / acc. on covered | f1b mean m (voltage) |", "|" + "---|" * 10]
    for r in order:
        if r not in fr:
            continue
        x = fr[r]
        f6 = x["f1b"]["f6"]
        L.append("| " + " | ".join([
            r, f"{x['f1']['paired']['lost_k']} / {x['f1b']['paired']['lost_k']}",
            " / ".join(str(x[k]["quiet_windows_with_alarm"]["k"]) for k in RS_T),
            " / ".join(str(x[k]["late_detections"]["k"]) for k in ("frozen", "f1", "f1b")),
            " / ".join(str(x[k]["untyped_detections"]["k"]) for k in ("frozen", "f1", "f1b")),
            " / ".join(str(x[k]["type_4class"]["k"]) for k in ("frozen", "f1", "f1b")),
            f"{f6['type_set_accuracy']['k']} / {_p(f6['type_accuracy_on_covered']['p'])}",
            " / ".join(str(x[k]["zone"]["k"]) for k in ("frozen", "f1", "f1b")),
            f"{f6['zone_set_accuracy']['k']} / {f6['zone_coverage']['k']} / {_p(f6['zone_accuracy_on_covered']['p'])}",
            f"{x['f1b']['rule_counts'].get('m_voltage_mean', float('nan')):.2f}"]) + " |")
    sw = sc["switching"]["switching"]
    L += ["", "## Sealed switching set (300 windows, clean): windows with an alarm", "",
          "Source: `scores.switching.switching.<ruleset>.per_stype`.", "",
          "| Type | Frozen | R1-R3 | f1 | f1b |", "|---|---|---|---|---|"]
    for t in sorted(sw["f1b"]["per_stype"]):
        L.append(f"| {t} | " + " | ".join(_w(sw[k]["per_stype"][t]) for k in RS_T) + " |")
    L.append("| **All** | " + " | ".join(_w(sw[k]["all"]) for k in RS_T) + " |")
    sn = sc["switching_noise"]
    L += ["", "## Sealed switching set with noise: windows with an alarm (all types / S1 / S3)", "",
          "Source: `scores.switching_noise.<run>.<ruleset>`.", "", "| Run | Frozen | R1-R3 | f1 | f1b |", "|---|---|---|---|---|"]
    for r in sorted(sn):
        L.append(f"| {r} | " + " | ".join(f"{sn[r][k]['all']['k']} / {sn[r][k]['per_stype']['S1_inrush']['k']} / "
                                         f"{sn[r][k]['per_stype']['S3_capacitor']['k']}" for k in RS_T) + " |")
    for key, title in (("sotf", "switch-onto-fault set (150 windows)"), ("newcase", "new-case set (fuse / self-extinguishing, 160 windows)")):
        so = sc[key][key]
        L += ["", f"## Sealed {title}", "", f"Source: `scores.{key}.{key}.<ruleset>`.", "",
              "| Rule set | Detected | Per sub-type | Lost vs frozen | Late | Untyped | Type 4-class | Zone |",
              "|---|---|---|---|---|---|---|---|"]
        for k in RS_T:
            y = so[k]
            L.append(f"| {k} | {_w(y['detected'])} | " + ", ".join(f"{a} {b['k']}/{b['n']}" for a, b in y["per_stype"].items())
                     + f" | {len(y.get('lost_vs_frozen') or [])} | {y['late_detections']['k']} | {y['untyped_detections']} | "
                     f"{_w(y['type_4class'])} | {_w(y['zone'])} |")
    st = cr["stress"]
    L += ["", "## G11", "", "Source: `results/revision/f1b/criteria.json` `stress`.", "",
          "| Rule set | Inrush breaking tau per severity (s) | Capacitor breaking L | Duration sweep detected per sub-type/duration |",
          "|---|---|---|---|"]
    for k in RS_T:
        inr = "; ".join(f"{sv}: {v['breaking_tau_s']}" for sv, v in st["inrush"][k].items())
        L.append(f"| {k} | {inr} | {st['capacitor'][k]['breaking_L_samples']} | "
                 + ", ".join(f"{a} {b}" for a, b in st["duration"][k]["detected_per_stype_duration"].items()) + " |")
    L += ["", "Noise sweep (quiet alarms / untyped / type / detected per rule set; `stress.noise.<ruleset>.<run>`):", "",
          "| Run | " + " | ".join(RS_T) + " |", "|---|---|---|---|---|"]
    for r in sorted(st["noise"]["f1b"]):
        L.append(f"| {r} | " + " | ".join(f"{st['noise'][k][r]['quiet']} / {st['noise'][k][r]['untyped']} / "
                                         f"{st['noise'][k][r]['type_4class']} / {st['noise'][k][r]['detected']}" for k in RS_T) + " |")
    L += ["", "Capacitor alarms by L (f1 / f1b): " + json.dumps(st["capacitor"]["f1"]["alarms_by_L"]) + " / "
          + json.dumps(st["capacitor"]["f1b"]["alarms_by_L"]),
          "", "Inrush alarms by tau (f1b): " + json.dumps({sv: v["alarms_by_tau"] for sv, v in st["inrush"]["f1b"].items()}),
          "", "Inrush alarms by tau (f1): " + json.dumps({sv: v["alarms_by_tau"] for sv, v in st["inrush"]["f1"].items()})]
    p, r1 = cr["primary_f1b"], cr["round1_method_f1"]
    L += ["", "## Pre-registered criteria", "", "| Criterion | F1b (primary) | round-1 method on the new set |", "|---|---|---|"]
    for k in [k for k in p if isinstance(p[k], dict) and "pass" in p[k]]:
        L.append(f"| {k} | {'PASS' if p[k]['pass'] else 'FAIL'} | {'PASS' if r1[k]['pass'] else 'FAIL'} |")
    for k in ("C8_newcase_not_lost", "C9_switching_noise"):
        L.append(f"| {k} (extended) | {'PASS' if cr['extended']['f1b'][k]['pass'] else 'FAIL'} | "
                 f"{'PASS' if cr['extended']['f1'][k]['pass'] else 'FAIL'} |")
    L.append(f"| verdict | {json.dumps(cr['verdict'])} | |")
    (OUT / "results_tables.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    b = fr["base"]
    head = {"source": "results/revision/f1b/scores.json (scores.*) and criteria.json",
            "verdict": cr["verdict"],
            "criteria_pass_primary_f1b": {k: v["pass"] for k, v in p.items() if isinstance(v, dict) and "pass" in v},
            "criteria_pass_round1_method_on_new_set": {k: v["pass"] for k, v in r1.items() if isinstance(v, dict) and "pass" in v},
            "extended": {k: {c: v[c]["pass"] for c in v} for k, v in cr["extended"].items()},
            "noise5_untyped": {r: {k: fr[r][k]["untyped_detections"]["k"] for k in RS_T} for r in fr if r.startswith("noise_5")},
            "noise5_type_4class": {r: {k: fr[r][k]["type_4class"]["k"] for k in RS_T} for r in fr if r.startswith("noise_5")},
            "noise5_quiet": {r: {k: fr[r][k]["quiet_windows_with_alarm"]["k"] for k in RS_T} for r in fr if r.startswith("noise_5")},
            "faults_lost_pooled_f1b": p["C1_no_fault_lost"]["pooled_lost_over_frozen_detected"],
            "switching_all": {k: sw[k]["all"] for k in RS_T},
            "sotf_detected": {k: sc["sotf"]["sotf"][k]["detected"] for k in RS_T},
            "newcase_detected": {k: sc["newcase"]["newcase"][k]["detected"] for k in RS_T},
            "newcase_lost": {k: sc["newcase"]["newcase"][k].get("lost_vs_frozen") for k in ("r1r3", "f1", "f1b")},
            "base": {k: {"type_4class": b[k]["type_4class"], "zone": b[k]["zone"], "late": b[k]["late_detections"]["k"],
                         "untyped": b[k]["untyped_detections"]["k"]} for k in RS_T},
            "stress": st}
    write_json(OUT / "results.json", head)
    print("\n".join(L[-14:]))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("cause")
    sub.add_parser("cause-aggregate")
    d = sub.add_parser("dev-build")
    d.add_argument("--part", action="append", choices=["newcase", "switching_noise", "stress"])
    dc = sub.add_parser("dev-curves")
    dc.add_argument("--workers", default=6)
    db2 = sub.add_parser("dev-curves-b2")
    db2.add_argument("--workers", default=6)
    sub.add_parser("prereg")
    sb = sub.add_parser("seal-build")
    sb.add_argument("--again", action="store_true")
    sb.add_argument("--part", action="append", choices=["switching", "sotf", "faults", "noise", "newcase", "stress", "sweeps"])
    s = sub.add_parser("score")
    s.add_argument("--again", action="store_true")
    s.add_argument("--correction", default=None)
    s.add_argument("--workers", default=6)
    sub.add_parser("evaluate")
    sub.add_parser("tables")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    warnings.simplefilter("ignore")
    return {"cause": cmd_cause, "cause-aggregate": cmd_cause_aggregate, "dev-build": cmd_dev_build, "dev-curves": cmd_dev_curves, "dev-curves-b2": cmd_dev_curves_b2, "prereg": cmd_prereg,
            "seal-build": cmd_seal_build, "score": cmd_score, "evaluate": cmd_evaluate,
            "tables": cmd_tables}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
