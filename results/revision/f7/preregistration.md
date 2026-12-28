# F7 pre-registration (IEEE 123-node feeder, frozen fault engine)

Machine-readable record: `preregistration.json`. Build checks: `build/build_checks.json`.

## Criteria (pass / fail)

- **C1_detection**: frozen engine detects 100 / 100 sealed faults (13-node level: 100/100 on the v2 test half, results/layer3_v2/fault/summary.json; 100/100 on the F1 fresh draw, results/revision/f1/scores.json scores.faults.base.frozen.detected)
- **C2_quiet**: 0 / 100 sealed quiet windows with an alarm and 0 false-positive alerts (13-node level: 0/100)
- **C3_zone_vs_baseline**: zone accuracy of the frozen engine above the deepest-single-DT baseline on the same detected faults, exact one-sided McNemar p < 0.05 (13-node test half: 91 vs 67, results/revision/e6/report.md section 3.1)
- **C4_type**: 4-class type accuracy >= 81 / 100 (lowest frozen-engine value of the 13-node feeder on a draw of the same generator: F1 fresh draw, scores.faults.base.frozen.type_4class = 81; v2 test half 90)
- **C5_late_untyped**: faults whose first alert is late (at or after the breaker opens) or untyped: at most 1 (13-node: 0 on the v2 test half, 1 on the F1 fresh draw, fault 5087)
- **verdict**: transfer PASS if C1-C5 all pass; otherwise FAIL, reported as failed with the failing criteria

## Secondary, descriptive (no pass / fail)

- **f1_final_rule_set**: F1 final rule set (src/revision/f1_rules.py) on the same sealed documents, parameters transferred by the F1 rules (build/build_checks.json f1_transfer); descriptive, no pass / fail (F1 / F6 pre-registered verdicts were FAIL)
- **load_x1.3**: the same sealed events re-simulated with every pre-fault DT load x 1.3 (OLTC regulated, relay unchanged), frozen engine; descriptive (the E6a S16 check on the second topology)
- **delta_sweep**: zone accuracy of the frozen engine at every delta of evaluate.GRID_DELTA (0.25-3.00 pp) on the sealed base documents; descriptive only, to show whether delta 1.75 pp transfers; never used to change delta
- **rho_margin**: smallest head rho among sealed faults with no head dip, and every fault with head rho <= rho*

## Rules fixed before any draw

- **dt_placement**: one DT set per load bus, stage_b.size_dts (IS 1180 ratings up to 630 kVA), LV phasing as households.lv_phasing (loads with < 3 phases split equally), 85 DTs, one meter each
- **zones**: rule Z (f7_feeder.zone_partition), which reproduces config/zones.yaml A-G exactly on the 13-node tree (unit test); 35 zones on the 123-node feeder (build/build_checks.json zones)
- **relay**: config/relay.yaml rule: Is = 1.2 x year peak head load current, EF = 0.30 x peak, TMS 0.1, IEC SI, breaker 0.060 s; peak by the stated approximation (top 48 steps by complex-power proxy solved); values in build/build_checks.json relay
- **prefault**: per event: 123-node DT nominal (P, Q) x the per-phase load factors of 13-node DT (i mod 13) at the event's v2 step; OLTC starts from the 13-node cached tap of that step and is regulated by the frozen controller (at most 40 moves)
- **roster**: meter m001 feeder head (11 kV), m002-m086 one per DT (0.433 kV); build/meters.csv

## Draw

- **generator**: faults.make_event_set(net, n_faults=100, n_quiet=100, rng=config.rng(stream)) (same generator and uniform type / bus / Rf / phase draws as the 13-node set)
- **stream**: revision.f7.faults
- **event_id_offset**: 7000
- **dev_stream**: none: no topology-dependent quantity is set from a draw (the frozen engine has none; the F1 eps comes from the network model by F1's own procedure)
- **dryrun_streams**: revision.f7.dryrun.* (pipeline integrity only; no score kept or read)
- **triggers**: f7_run.triggers (as E6a / build_event_records)
- **path**: f7_run.simulate -> f7_run.burst_documents (Layer 1/2 code paths, 123-node roster) -> fault_engine.run_batch inside f7_run.Topology.bind()

## Build checks (before any draw)

- Short-circuit check passed: True ({"3PH": {"n": 66, "median_abs_rel_error": 0.004091302734450575, "max_abs_rel_error": 0.007954868396522041, "worst": {"bus": "197", "fault": "3PH", "model_a": 3182.147118023433, "published_a": 3157.0333333333333}}, "SLG": {"n": 259, "median_abs_rel_error": 0.004108742269559595, "max_abs_rel_error": 0.011609674300897987, "worst": {"bus": "152", "fault": "SLG_a", "model_a": 4437.52699728832, "published_a": 4386.6}}, "LL": {"n": 201, "median_abs_rel_error": 0.01538586087196192, "max_abs_rel_error": 0.04972141978450595, "worst": {"bus": "56", "fault": "LL_ca", "model_a": 3442.4564240413088, "publis)
- Relay: Is 209.67 A, EF 52.42 A, remote margin 3.47 at bus 114
- Zones: 35; fault buses: 122
- F1 transfer eps: 0.0007 (s_min at bus 160)
