# F7: fault detection, typing and zone location on a second topology (IEEE 123-node feeder)

Technical report for the authors (not paper text). Package f7 of the paper-1010 revision; plan
`results/final/revision/revision_fix_plan.md` section F7; shortcoming S18; reviewer comment 6 ("single feeder,
single year, single topology"). Branch `revision/f7-topology`, started from `revision/integration` 41ab400.

**Status (decision D7).** This is an **extension designed after the results were seen, tested on fresh sealed
data**. The 13-node results (v2 test half, E6a, F1) stay the results of record; nothing here changes them. Because the
F1 / F6 pre-registered verdicts were FAIL, the **primary result is the frozen fault engine with its frozen v2
parameters** (ρ\* 2.0, coincidence 1, balance tolerance 0.1, δ 1.75 pp); the F1 final rule set is a secondary,
descriptive comparison.

**Pre-registered verdict: FAIL** (C3: zone accuracy above the deepest-DT baseline was not shown at p < 0.05). C1, C2,
C4 and C5 pass (section 6).

## Short names

| Short name | File |
|---|---|
| `PR` | `results/revision/f7/preregistration.json` (readable: `preregistration.md`), commit fce6a71, tag `revision-f7-cp1` |
| `BC` | `results/revision/f7/build/build_checks.json` (network build, validation, rules; written before any draw) |
| `SC` | `results/revision/f7/scores.json` (all sealed scores; key prefix `scores.<run>.<engine>`) |
| `CR` | `results/revision/f7/criteria.json` |
| `GEN` | `results/revision/f7/sealed/generated.json` |
| `AR` | `results/revision/f7/after_results_descriptive.json` (after results, descriptive) |
| `RS` | `results/revision/f7/results.json` (headline numbers, copied from `SC`, `CR`, `BC` and the 13-node files) |
| `E6` | `results/revision/e6/results.json` (13-node v2 test half and the E6a variants) |
| `F1S` | `results/revision/f1/scores.json` (13-node F1 fresh draw) |

Proportions carry Wilson 95 % intervals (`evaluate.wilson`; keys `.lo`, `.hi`).

## 1. What was done

1. Downloaded the **official IEEE PES DSAS 123-node package** (`feeder123.zip`) and the official **Short Circuit Test
   Case** package (`sc.zip`, with the 123-bus short-circuit results) from the DSAS resources page, into
   `docs/References/revision/f7/` (`references.md`: URLs, SHA-256, exact tables / pages used).
2. Transcribed the package into a generated module (`src/revision/f7_ieee123_data.py`, written by
   `scripts/revision_f7_transcribe.py`, which also checks it against the files: `--check` OK; unit test).
3. Built the feeder at 11 kV with the **same B1–B9 re-basing steps as the 13-node platform feeder** (`stage_b.py`),
   in new code (`src/revision/f7_feeder.py`); validated it (section 2).
4. Fixed the DT, zone, relay, pre-fault and roster rules before any fault draw (section 3) and pre-registered
   build, rules, draw settings, scoring code and criteria (`PR`, tag `revision-f7-cp1`).
5. Drew **one** sealed set (stream `revision.f7.faults`, 100 faults + 100 quiet windows) after cp1 and scored it
   **once** (heavy-queue job `f7-seal-and-score`, 253 s): frozen engine (primary), F1 final rule set, a load × 1.3
   re-simulation of the same events and a δ sweep (all three descriptive, pre-registered as such).

No frozen file was edited (`scripts/revision_guard.py check`: PASS before cp1 and before cp2).

## 2. Network build and validation (before any draw; `BC`)

### 2.1 Re-basing rules (same steps as the 13-node feeder, `src/data_source/stage_b.py`)

| Step | 13-node platform feeder | 123-node feeder (this package) |
|---|---|---|
| B1 | 4.16 → 11 kV | same |
| B2 | line lengths × (11/4.16)² (per-unit line impedance kept) | same (total 83.65 km at 11 kV, `BC` `network_11kv.line_length_total_km`) |
| B3 | 50 Hz: X × 5/6, C unchanged | same |
| B4 | 66 kV source (CEA 25.2 kA, rx 0.1), IEEE substation transformer 5 MVA R 1 % X 8 %, Dyn, OLTC −4..+12 × 1.25 % | identical values: the source and Sub_XFMR rows are copied from the built 13-node network; the 123 package's substation transformer data equal the 13-node data (5000 kVA, R 1 %, X 8 %; `Transformer Data.xls`) |
| B5 | laterals three-phase, three-wire; 603/604 keep two-phase-derived data; 605 (1/0 ACSR, spacing 510) gets its own Zs and the 603/604 Zm | two-phase configs 7, 8 keep two-phase-derived data; single-phase configs 9, 10, 11 are the same conductor, spacing and matrix entry as 605 (`BC` `network_11kv.b5_605_identity`: equal) and get `stage_b.config_605_three_phase` |
| B6 | capacitors three-phase at their published total kvar | same: 83 → 600 kvar, 88 / 90 / 92 → 50 kvar each |
| B7 | regulator → closed switch; OLTC with LDC from the IEEE 13 regulator settings | RG1 → closed switch; OLTC with LDC from the **123-node RG1 settings** (120 V, band 2 V, R 3 V, X 7.5 V, PT 20, CT 700), converted as `oltc.py` does (unit test). Line regulators RG2 (9-14), RG3 (25-26), RG4 (160-67): **not modelled** (unity tap, zero impedance, the official short-circuit study's assumption, Kersting & Shirek p. 4) |
| B8 | DTs per load bus by `size_dts` (IS 1180), LV phasing rule | same: 85 DTs, one per load bus (25 kVA × 31, 63 × 47, 100 × 2, 160 × 1, 315 × 3, 400 × 1; `BC` `network_11kv.dt_ratings_kva`) |
| B9 | constant-PQ loads, OLTC settled | same |

Other simplifications (all stated in the module docstring of `f7_feeder.py`): normally open switches stay open, so
buses 251, 350, 451 are not built; XFM-1 (61-610, 150 kVA) has no load in the published data and is not built (bus
610 dropped); load model "PR" at node 4 read as constant PQ; lines are symmetric sequence elements (Kron mean),
as for the 13-node feeder. The frozen `faults.py` finds the feeder head, the regulator-output bus and the relay line
by name, so IEEE node 150, node 149 and line 149-1 carry the platform names `650`, `RG60` and `Line_RG60_632`.

### 2.2 Validation

| Check | Result | Source |
|---|---|---|
| Short-circuit currents against the official 123-bus results (4.16 kV model, published 115 kV source Z1 0.7673 + j4.7852 Ω, Z0 0.3474 + j8.518 Ω, no load, no capacitors, unity-tap regulators) | 3PH: 66 buses, median \|error\| 0.41 %, max 0.80 % (bus 197); SLG: 259 bus-phases, median 0.41 %, max 1.16 % (152, phase a); LL: 201 bus-pairs, median 1.54 %, max 4.97 % (56, C-A). Pre-stated tolerance (median ≤ 5 %, max ≤ 15 %): **passed** | `BC` `sc_check.by_kind`, `sc_check.passed`; per row `build/sc_check.csv` |
| Load flow at 11 kV, nominal design-peak loads (3490 kW / 1920 kvar), OLTC settled (tap +5) | 11 kV buses 0.982–1.028 pu; DT LV buses 0.945–0.995 pu; losses 192.3 kW = 5.2 % of input (lines 94.7, DTs 64.7, substation 32.9 kW). Published 4.16 kV flow (with all four regulators): input 3620.5 kW, losses 95.6 kW | `BC` `network_11kv.v_11kv_pu_min/max`, `v_lv_pu_min/max`, `losses_mw`, `line_losses_mw`, `dt_losses_mw`, `sub_losses_mw`, `published_4p16kv_*` |
| 3PH hand check at node 1 (end of the relay line), as `faults.check_3ph_632` | hand 2.537 kA = engine without shunts 2.537 kA (error < 1e-14); engine with shunts 2.494 kA; passed | `BC` `network_11kv.hand_3ph_head_bus_1` |
| Relay margins | Is 209.67 A, EF 52.42 A; remote 3PH 0.727 kA at node 114, margin 3.47 (≥ 1.5) | `BC` `relay` |

The line losses at 11 kV are close to the published 4.16 kV losses, as B2 keeps per-unit line impedance; the
remainder is DT and substation losses that the published flow does not have. The published 4.16 kV power flow itself
was **not** reproduced (it needs per-phase regulator taps, which `runpp_3ph` cannot hold; section 9).

## 3. Rules fixed before any draw (`PR` `rules_fixed_before_any_draw`)

- **DTs and meters.** One DT set per load bus (85), one class-0.5S meter per DT plus the feeder-head meter (86
  physical meters; `build/meters.csv`). No bus_virtual meters reach the engine (as on the 13-node feeder, the engine
  reads physical meters only).
- **Zones (rule Z, `f7_feeder.zone_partition`).** `config/zones.yaml` was written by hand; its notes and
  `docs/Layer3_plan.md` Step 7 give no general rule. Rule Z was written to reproduce it and then applied unchanged:
  (1) buses joined by a zero-impedance switch are fused; (2) the trunk follows, from the root, the child whose subtree
  carries the largest nominal DT load; (3) every trunk bus starts a zone, the root joins the first; (4) each lateral
  off the trunk is one zone with its whole subtree, unless it has no DT load (then it joins its trunk bus); (5) zones
  are ordered by depth and bus number. On the 13-node tree it reproduces A–G exactly, in order (unit tests
  `test_zone_rule_reproduces_platform_zones`, `test_zone_rule_derived_tree_matches_config_on_13node`). On the
  123-node feeder it gives **35 zones** over 122 fault buses; 9 trunk zones have no DT (as zone A on the 13-node
  feeder); the two largest laterals hold 36 (node 18 onward) and 21 buses (node 97 onward) (`BC` `zones.table`).
- **Relay.** `config/relay.yaml` rule: Is = 1.2 × the year's highest feeder-head load current, EF = 0.30 × that
  current, TMS 0.1, IEC standard inverse, breaker 0.060 s. Year peak 174.73 A (`BC` `year_peak.i_max_a`), from the
  48 steps with the largest complex-power proxy solved with the OLTC (approximation; the proxy's top step was also the
  current maximum, `year_peak.proxy_rank_of_max` = 0).
- **Pre-fault state.** Each 123-node DT's nominal per-phase P and Q times the per-phase load factor of 13-node DT
  (*i* mod 13) at the event's v2 step (`results/year_2024_v2`, true meter frame); OLTC starts from the 13-node cached
  tap of that step and is regulated by the frozen controller (≤ 40 moves), as E6a's regulated variants.
- **Draw.** `faults.make_event_set(net, 100, 100, rng=config.rng("revision.f7.faults"))`, event ids + 7000. No
  development draw: no topology-dependent quantity is set from a draw (the frozen engine has none; F1's ε comes from
  the network model by F1's own procedure).
- **Engine binding.** The frozen engine reads its meter roster (`analytics/meters.py`) and zone table
  (`analytics/zones.py`) through module functions. `f7_run.topology` binds those look-ups to the 123-node roster and
  zone table for the duration of the scoring call; no engine, zones or evaluate file is changed. With the 13-node
  objects the bound path gives events identical to the unbound engine on stored v2 documents (unit test
  `test_binding_reproduces_unbound_engine_on_13node`). Burst documents pass through the unchanged Layer 1/2 code
  (register encoding, gateway poller, listener validation) with the 123-node roster (`f7_run.burst_documents`).

## 4. Pre-registered criteria (`PR` `criteria`)

| Criterion | Content | 13-node level used |
|---|---|---|
| C1 | frozen engine detects 100 / 100 sealed faults | v2 test half 100/100; F1 fresh draw 100/100 |
| C2 | 0 / 100 quiet windows with an alarm and 0 false-positive alerts | 0/100 |
| C3 | zone accuracy above the deepest-single-DT baseline, exact one-sided McNemar p < 0.05 | 91 vs 67, p 3.9e-05 (two-sided) |
| C4 | 4-class type accuracy ≥ 81 / 100 | v2 test half 90; F1 fresh draw 81 |
| C5 | late (at or after breaker opening) or untyped first alerts ≤ 1 | 0 (test half); 1 (F1 fresh draw, fault 5087) |
| Verdict | PASS if C1–C5 all pass | |

## 5. Integrity record

| Step | When (UTC) | Record |
|---|---|---|
| Pre-registration commit fce6a71, tag `revision-f7-cp1` | 17:16:22 (commit time) | `git show revision-f7-cp1` |
| Sealed draw started (one heavy job for draw, simulation, documents and scoring) | 17:16:35 | `GEN` `started_utc`, `prereg_commit` = fce6a71…, `previous` = null |
| Sealed set built (2 runs × 17 200 documents; 0 not cleared, 0 classification mismatches) | 17:20:25 | `GEN` `built_utc`, `runs` |
| Labels opened; scored once | 17:20:25; 17:20:42 | `labels_opened.json` `opened_utc`; `scored_once.json` `scored_utc` (`previous_attempt` null, `correction` null) |

`check_prereg` refused to run unless the tag existed, no file under `src/`, `scripts/`, `config/`, `tests/` differed
from it, the guard passed, and no earlier sealed marker existed. Before cp1, the pipeline was exercised on throw-away
streams `revision.f7.dryrun.1` (10 events, integrity counts only, printed by `revision_f7.py dryrun`) and
`revision.f7.dryrun.2` (7 events, to run the scoring code end to end; only the output keys were printed, no score was
read). No design choice was changed after these runs.

**Realised sealed mix** (`GEN` `events.type_mix`; `sealed/events.csv`): LL 30, LLG 27, 3PH 25, SLG 18; Rf 0 Ω 12,
5 Ω 14, 20 Ω 8, 50 Ω 11, arc 55. The 13-node v2 test half (stratified from a draw of the same generator): 3PH 28, LLG
25, SLG 24, LL 23; arc 51. The generator draws types uniformly, so the realised mixes differ by chance only.

## 6. Results (sealed set, frozen engine, primary)

### 6.1 Headline, next to the 13-node results of record

| Feeder / run | Detection | Quiet windows with alarm | Type (4 classes) | Type (LL/LLG merged) | Zone | Zone baseline (deepest DT) | Zone − baseline | Late / untyped |
|---|---|---|---|---|---|---|---|---|
| **IEEE 123, sealed draw (this package)** | **100/100** [0.963, 1.000] | **0/100** [0.000, 0.037] | **88/100** [0.802, 0.930] | 100/100 | **87/100** [0.790, 0.922] | 80/100 [0.711, 0.867] | +0.07 [−0.02, +0.15]; McNemar b 14, c 7, one-sided p 0.095 | 0 / 0 |
| IEEE 123, load × 1.3 (same events; descriptive) | 100/100 | 0/100 | 89/100 [0.814, 0.937] | 100/100 | 86/100 [0.779, 0.915] | 80/100 | +0.06 [−0.03, +0.15]; b 13, c 7 | 0 / 0 |
| 13-node v2 test half (results of record) | 100/100 | 0/100 | 90/100 | 100/100 | 91/100 | 67/100 | +0.24 [+0.13, +0.34]; p 3.9e-05 (two-sided) | 0 / 0 |
| 13-node F1 fresh draw, frozen engine | 100/100 | 0/100 | 81/100 | 99/100 | 89/100 | – | – | 1 (5087) / 1 (5087) |

Sources: IEEE 123 rows `SC` `scores.base.frozen` and `scores.load_x1.3.frozen`: `detection.recall`,
`detection.quiet_windows_with_alarm`, `detection.false_positives` (0 in both), `type.accuracy_4class`,
`type.accuracy_merged_two_phase`, `zone.accuracy`, `zone.baseline_deepest_dt_accuracy`, `zone_engine_minus_baseline`
(`point`, `ci95`, `mcnemar`, `mcnemar_one_sided_p_engine_better`; paired bootstrap 2000 resamples, stream
`revision.f7.zone.bootstrap`), `late_detections`, `untyped_detections`. 13-node test half: `E6` `frozen_test_scores`
and `variants[base]` (`type_merged_k`, `zone_minus_baseline`, `_ci95`, `_mcnemar_p`). F1 fresh draw: `F1S`
`scores.faults.base.frozen` (`detected`, `quiet_windows_with_alarm`, `type_4class`, `type_merged_two_phase`, `zone`,
`late_detections`, `untyped_detections`). The zone counts are **not directly comparable** across feeders: the 123-node
feeder has 35 zones, the 13-node feeder 7.

E6a variants of the 13-node feeder (`E6` `variants[<id>]`, detection / quiet / type / zone / baseline): every
variant 100 / 0; type 87–91; zone 83 (lines × 0.5) to 96 (lines × 2), 91 for the other eight; baseline 66–68.
`RS` `thirteen_node_reference.e6a_variants` holds every row.

### 6.2 Pass / fail (`CR`)

| Criterion | Value | Result |
|---|---|---|
| C1 detection | 100/100 | **PASS** |
| C2 quiet | 0/100, 0 false-positive alerts | **PASS** |
| C3 zone vs baseline | 87 vs 80; discordant 14 engine-only / 7 baseline-only; one-sided p 0.095 | **FAIL** |
| C4 type | 88/100 | **PASS** |
| C5 late / untyped | 0 | **PASS** |
| Verdict | | **FAIL** (C3) |

### 6.3 Other recorded quantities (`SC` `scores.base.frozen`)

- **Detection path.** Every fault detected before the breaker opened (`detected_before_breaker_clears`: 100 before,
  0 at or after); detection delay 0 ms for all 100 (`timing.detection_delay_ms`); observed clearing minus label
  0.0002–0.0098 s (`timing.observed_clearing_minus_label_s`).
- **No-dip faults and ρ.** 8 faults with no head dip, all detected, all with a head current rise
  (`no_dip`); smallest head ρ among them 2.429 (fault 7033) against ρ\* 2.0; no fault has head ρ ≤ 2.0; quiet-window
  head ρ ≤ 1.000 (`rho`). Under load × 1.3 the smallest is 2.072 (same fault; `scores.load_x1.3.frozen.rho`), still
  above ρ\*, and no detection is late or untyped.
- **Clearing.** All 100 faults cleared; phase element 67, earth-fault element 33; t_clear 0.286–0.884 s, median
  0.436 s (`simulated_clearing`).
- **Type errors.** All 12 are LLG called LL (`type.ll_llg_confusion`); by resistance class the 0 Ω (4/12 correct)
  and 50 Ω (7/11) ground faults carry them (`type.per_rf_class_accuracy`). SLG, LL and 3PH: 18/18, 30/30, 25/25
  (`type.per_type_accuracy`). The LL/LLG split is also the weak point on the 13-node feeder (E6a, F1 §7.6).
- **Zone errors.** All 13 wrong zones are **upstream** of the true zone (`zone.error_direction`); the baseline's 20
  errors are 17 downstream and 3 wrong branch (`zone.baseline_error_direction`). Zone accuracy by type: SLG 13/18,
  LL 27/30, LLG 25/27, 3PH 22/25 (`zone.per_type`).
- **Pre-fault state.** Head pre-fault current at most 138.6 A in the 200 windows (Is 209.7 A); pre-fault DT voltage
  94.7–101.5 %; 285 tap moves in total; head residual ≈ 0 (`scores.base.prefault`); every recorded assert true
  (`scores.base.asserts`).

## 7. Secondary, descriptive (pre-registered as descriptive)

**7.1 δ sweep** (`SC` `scores.base.frozen.zone_delta_sweep_descriptive`; zone correct out of 100, frozen engine, same
documents, δ in pp):

| δ | 0.25 | 0.50 | 0.75 | 1.00 | 1.25 | 1.50 | **1.75** | 2.00 | 2.25 | 2.50 | 2.75 | 3.00 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | 89 | 92 | **96** | 95 | 94 | 91 | **87** | 86 | 86 | 83 | 83 | 82 |
| load × 1.3 | 91 | 93 | 96 | 94 | 91 | 89 | 86 | 86 | 86 | 83 | 83 | 82 |

On this draw the frozen δ = 1.75 pp is not near the best value of the grid (0.75 pp, 96); 0.50–1.50 pp all score
above 1.75 pp. This is read on the sealed set and is **not** adopted: choosing δ here and claiming the result would be
circular (G7). It says δ is topology-specific (the 13-node tuning half chose 1.75 pp, `config/layer3_params_v2.yaml`
`results.delta_plateau`; E6a showed the same sensitivity to line length). A transferable δ would need a topology
rule fixed on development data and a fresh test (F6 tried an impedance-derived margin; its verdict was FAIL).

**7.2 F1 final rule set** (`SC` `scores.base.f1_final`; parameters transferred by F1's rules, `SC` `f1_config`):
detection 100/100, quiet 0/100, type 88/100, merged 100/100, late 0, untyped 0; zone single answer **82/100**
[0.733, 0.883] (below the frozen engine's 87); zone coverage 73/100, zone-set accuracy 100/100, mean set size 1.67;
type coverage 97/100. F1's ε procedure gives ε = 0.00075 on this network (s_min 0.0015 at bus 160, the switch-fused
60/160 node next to the RG4 position; `BC` `f1_transfer.eps_detail`), i.e. almost no margin, so the single zone answer
rests on the few deepest DTs. Descriptive only.

**7.3 Load × 1.3** (S16 check on the second topology): see 6.1 and 6.3; no ρ failure, no late or untyped detection.

## 8. After results, descriptive (not pre-registered; `AR`, `scripts/revision_f7_describe.py`)

- Of the 100 faults, 78 lie in lateral zones and 22 in trunk zones; 6 lateral and 7 trunk faults get a wrong zone
  (`AR` `runs.base.faults_by_true_zone_kind`, `zone_wrong_by_true_zone_kind`). 12 faults lie in DT-less trunk
  zones: the engine gets 8 right, the baseline 0 (it can only name a zone that holds a DT; `faults_in_dt_less_zones`,
  `zone_wrong_in_dt_less_zones`, `baseline_correct_in_dt_less_zones`).
- The engine's wrong zones are mostly one trunk step upstream near the far end of the trunk (e.g. true 89 → 87,
  91 → 89, 93 → 91, 76 → 72, 54 → 53; `AR` `runs.base.zone_wrong`), where trunk zones are single buses a short
  electrical distance apart: δ = 1.75 pp pulls DTs of the next zone upstream into the deepest set. This matches the δ
  sweep (section 7.1).
- The baseline is stronger here than on the 13-node feeder (80 vs 67) because 78 % of the faults fall in laterals whose
  own DTs dip deepest; 45 of the 100 faults fall in the two large laterals (33 in the node-18 lateral, 12 in the
  node-97 lateral; `SC` `scores.base.frozen.zone.per_true_zone`), where both methods are almost always right
  (engine 33/33 and 11/12).

## 9. What this says about transfer

- **Transferred (on this draw):** detection (100/100), quiet-window security (0/100), timely and typed detection
  (0 late, 0 untyped, also at load × 1.3), and type accuracy (88/100 four-class, 100/100 merged). ρ\* = 2.0 held with
  margin (smallest no-dip head ρ 2.43; 2.07 at load × 1.3), although ρ\* is relative to the pre-fault load and so
  remains topology- and load-dependent (E6a load × 1.3 fell to 1.979 on the 13-node feeder).
- **Not shown:** the zone advantage over the deepest-DT baseline (+7 points, p 0.095 one-sided; CI includes 0). The
  frozen δ = 1.75 pp was tuned on the 13-node line lengths and is not the best value on this topology (section 7.1).
  The zone result on the 123-node feeder is therefore a **negative result for the claim that zone location
  transfers with frozen parameters**, and a positive one for detection and typing.
- Topology-specific frozen parameters: **δ** (clearly), **ρ\*** (load-relative; held here). The balance tolerance 0.1
  gave the same LL/LLG weakness as on the 13-node feeder.

## 10. Negative and limiting results, deviations, remaining limitations

**Negative / limiting results.**
1. Pre-registered verdict **FAIL** (C3). Zone 87 vs baseline 80, one-sided p 0.095.
2. With the frozen δ every zone error is upstream; the δ sweep shows a better value exists on this draw, but it was
   found on the sealed set and cannot be claimed.
3. The F1 final rule set does worse on single-answer zone (82) than the frozen engine (87) here; its ε procedure
   gives an almost-zero margin on this network.
4. 12 of 27 LLG faults are typed LL (all type errors).
5. Uniform bus draw: 45 % of the faults fall in two large lateral zones where location is easy for both methods; the
   per-zone counts of the trunk zones are 1–3 faults each (`zone.per_true_zone`), so per-zone accuracy is not
   estimable.

**Deviations from the task / plan.**
1. The published 4.16 kV power flow was not reproduced (per-phase regulator taps cannot be held by `runpp_3ph`); the
   build was validated against the official short-circuit results instead, plus an 11 kV load-flow plausibility check
   and the 3PH hand check. The short-circuit tolerance was written after a 14-bus spot check had been seen (stated in
   `BC` `sc_check.criterion`).
2. Line regulators RG2–RG4 and XFM-1 are not modelled (stated rules).
3. Relay year peak from 48 solved steps, not the full year (stated approximation).
4. Pre-fault loads use the 13 platform DT profiles mapped *i* mod 13 [our choice]; no household population was
   built for the 123-node feeder; not swept.
5. The sealed draw is a fresh uniform draw of the same generator (100 + 100), not stratified like the 13-node split;
   the realised type and Rf mixes differ by chance (section 5).
6. The draw, simulation, document build and scoring ran as one heavy job; the build was not inspected before scoring.
7. Existing tests: 5 cases of `tests/test_faults.py` error because they read the v1 year cache, which is deliberately
   absent in this worktree; all other engine tests run (section 11) pass.

**Remaining limitations.** One additional topology (a public test feeder re-based by the platform's rules, not an
Indian feeder); symmetric line models (untransposed coupling lost); RMS 10 ms quasi-steady model; one sealed draw of
100 faults; no field data; zone rule Z is our generalisation of a hand-made partition (it reproduces the 13-node one,
but other partitions of the 123-node feeder are possible and would change zone accuracy and the baseline).

## 11. Tests run

- New: `tests/revision/test_f7.py`, 12 passed (zone rule reproduces A–G, derived-tree variant, 123 build, 605 rule,
  OLTC RG1 settings, short-circuit source Thevenin, zone coverage, profile rule, engine binding reproduces the unbound
  engine on stored v2 documents, Layer 1/2 round trip, McNemar helper, transcription check).
- Engine tests: `tests/analytics/test_fault_engine.py`, `test_zones.py`, `test_evaluate.py`,
  `tests/revision/test_f1_rules.py`, `test_e6_perturb.py` (56 passed, 1 skipped); `tests/test_stage_b.py`,
  `tests/test_offline_pipeline.py`, `tests/test_faults.py` (55 passed, 1 skipped, 5 errors from the absent v1 cache).
  No full suite.

## 12. Files

| File | What |
|---|---|
| `scripts/revision_f7_transcribe.py`, `src/revision/f7_ieee123_data.py` | Transcription of the official package (generated) |
| `src/revision/f7_feeder.py` | 11 kV build, rules (DT, zone Z, relay, pre-fault), short-circuit check model |
| `src/revision/f7_run.py` | Engine binding, simulation, Layer 1/2 documents, scoring |
| `scripts/revision_f7.py` | build-checks, prereg, dryrun, seal-and-score (frozen at cp1) |
| `scripts/revision_f7_describe.py` | After results, descriptive (`AR`) and `results.json` |
| `tests/revision/test_f7.py` | 12 unit tests |
| `build/build_checks.json`, `build/sc_check.csv`, `build/dts.csv`, `build/meters.csv` | Build and validation records (before any draw) |
| `preregistration.json` / `.md` | Pre-registration (cp1) |
| `sealed/generated.json`, `labels_opened.json`, `scored_once.json` | Integrity markers |
| `sealed/events.csv`, `sealed/sim_base.csv`, `sealed/sim_load_x1.3.csv` | Sealed events and per-event simulation records (documents and labels parquet git-ignored) |
| `scores.json`, `criteria.json`, `results.json`, `after_results_descriptive.json` | Results |
| `references.md` | Sources (URLs, hashes, exact places used) |
| `seal_and_score.log` | Output of the scoring job (git-ignored, local; its criteria printout equals `criteria.json`) |
