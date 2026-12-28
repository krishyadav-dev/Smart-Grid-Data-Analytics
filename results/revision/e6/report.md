# E6a: feeder and relay perturbations of the Stage B feeder (technical report for the authors)

Experiment E6a of the paper revision (plan `results/final/revision/paper_revision_plan.md` section 4, "E6a"; reviewer
comment 6: one feeder / topology, generalisation). Label: **after review**. Branch `revision/e6-perturb`.
This is a technical record for the authors, not paper text.

**What this is:** a sensitivity analysis on **one feeder tree** (the Stage B 11 kV feeder derived from IEEE 13). Each
variant perturbs one property of that tree or its relay and re-simulates the same 200 test-half events. It is **not** a
second topology, a second load year or field evidence. The plan names the IEEE 123-node feeder as the next step.

## Short names used for sources

| Short name | File |
|---|---|
| `R` | `results/revision/e6/results.json` (summary of all variants, written by `scripts/revision_e6_perturb.py compare`) |
| `V/<id>` | `results/revision/e6/variants/<id>/run.json` (one variant, test half, written by `... run --variant <id>`) |
| `D` | `results/revision/e6/descriptive.json` (after results, descriptive; `scripts/revision_e6_describe.py`) |
| `F2` | `results/layer3_v2/fault/summary.json` (frozen v2 fault engine results) |
| `PR` | `results/revision/e6/preregistration.md` / `preregistration.json` (commit f9ebafc, tag `revision-e6-cp1`) |

In `R`, `variants` is a list in the order of the table below; `R` `variants[<id>].<key>` means the row whose `variant`
equals `<id>`. Proportions carry Wilson 95 % intervals as computed by `evaluate.wilson` (keys `.lo`, `.hi`).

## 1. Design (pre-registered, unchanged)

The full design is in `PR`, committed before any test-half run (commit f9ebafc, 28 Dec 01:05; the first test-half job
started 01:12:57, `D:\Projects\SmartGrid\.git\revision_heavy.log`). In short:

- **Inputs, dataset v2 only.** Pre-fault DT P, Q and OLTC tap per step from `results/year_2024_v2` (passed explicitly);
  event set from `faults.make_event_set`, checked against `results/faults_2024_v2/fault_events.parquet`; split
  `config/fault_split.yaml` test half (100 faults `faults_test`, 100 quiet windows `quiet_test`); engine parameters loaded
  explicitly from `config/layer3_params_v2.yaml` (ρ* 2.0, coincidence 1, balance tolerance 0.1, δ 1.75 pp; never
  re-tuned); relay from `config/relay.yaml` unless the variant changes it. No v1 file was read.
- **Path.** `build_network("B")` → variant change → per event `faults.set_prefault` (× load factor) → OLTC rule →
  `faults.build_sequence_network` for that step → `faults.run_event` with the variant's relay → bursts →
  `meter_server.save_event_file`/`load_event_file` → `offline_pipeline.run_stream` → frozen `fault_engine.run_batch` →
  `evaluate` metric functions. New code only: `src/revision/e6_perturb.py`, `scripts/revision_e6_perturb.py`. No frozen
  file was edited (`config/relay.yaml`, `faults.py`, `fault_engine.py`, `evaluate.py` only imported).
- **Tap rule.** Network and load variants re-settle the OLTC with the frozen controller (`oltc.regulate`, at most 40
  moves); relay variants keep the cached tap. `base_regulated` is the control for this rule.
- **Variants (11):** `base`, `base_regulated`, `lines_x0.5`, `lines_x2`, `ssc_+50pct`, `ssc_-50pct`, `load_x0.5`,
  `load_x1.3`, `tms_0.05`, `tms_0.2`, `relay_v2peak` (definitions and sources in `PR` section 3 and `references.md`).
  All perturbation sizes are the plan's and are **[our choice]**; `ssc_+50pct` (37.8 kA) is above the 31.5 kA 66 kV
  equipment rating in the CEA planning manual (§5.1.5, PDF p. 35), so it is a stress case.
- **Checks recorded, never relaxed** (`PR` section 4): 3PH hand check at 632 within 2 %, Is < 730 A, remote margin ≥ 1.5,
  pickup above maximum load (approximation: v2 peak × load factor), pickup above the largest pre-fault head current of
  the 200 windows, EF security, classification self-consistency, no uncleared 3PH/LL fault.
- **Sources:** `results/revision/e6/references.md` (NPAG 2011, CEA 2025, project rule X.1). No new document was
  downloaded for E6a.

## 2. Procedure gate: the base variant reproduces the frozen results

| Check | Value | Source |
|---|---|---|
| Stored v2 bursts of the 200 test events reproduced | 4,600 bursts; 0 missing, 0 length and 0 t_start mismatches; max \|ΔV\| = 0.0, max \|ΔI\| = 0.0 | `V/base` `reproduction` |
| Frozen test-half headline reproduced | detection 100, quiet alarms 0, type 90, zone 91, baseline 67: equal | `V/base` `reproduces_frozen_test_scores.equal` = true; `F2` |
| Tap rule control | `base_regulated`: 0 tap moves; no fault changes on detection, type, zone or baseline against `base` | `V/base_regulated` `score.prefault.tap_moves_total`; `R` `paired_vs_reference.base_regulated` |

The gate passed. Because the cached v2 taps are already where the controller settles them at load × 1.0, the
regulated/cached distinction alone changes nothing; any change in the network and load variants comes from the
perturbation.

## 3. Results (test half, 100 faults + 100 quiet windows per variant)

### 3.1 Headline table

Every cell is from `R` `variants[<id>]`: `detection_k`, `quiet_alarm_k`, `type_k`, `zone_k`, `baseline_k`,
`zone_minus_baseline` and `zone_minus_baseline_ci95` (paired bootstrap over the 100 faults, 2,000 resamples, stream
`revision.e6.zone.<variant>`), `zone_minus_baseline_mcnemar_p`, `type_merged_k`, `asserts_failed`. The same table is in
`results/revision/e6/results_table.md`.

| Variant | Detection | Quiet windows with alarm | Type (4 classes) | Type (LL/LLG merged) | Zone | Zone baseline | Zone − baseline [95 % CI] | McNemar p (zone vs baseline) | Checks failed |
|---|---|---|---|---|---|---|---|---|---|
| base | 100/100 | 0/100 | 90 | 100 | 91 | 67 | +0.24 [+0.13, +0.34] | 3.9e-05 | none |
| base_regulated | 100/100 | 0/100 | 90 | 100 | 91 | 67 | +0.24 [+0.14, +0.35] | 3.9e-05 | none |
| lines_x0.5 | 100/100 | 0/100 | 87 | 100 | 83 | 67 | +0.16 [+0.04, +0.28] | 0.017 | none |
| lines_x2 | 100/100 | 0/100 | 91 | 100 | 96 | 68 | +0.28 [+0.18, +0.38] | 2.5e-07 | none |
| ssc_+50pct | 100/100 | 0/100 | 90 | 100 | 91 | 67 | +0.24 [+0.14, +0.34] | 3.9e-05 | none |
| ssc_-50pct | 100/100 | 0/100 | 90 | 100 | 91 | 67 | +0.24 [+0.13, +0.34] | 3.9e-05 | none |
| load_x0.5 | 100/100 | 0/100 | 87 | 100 | 91 | 66 | +0.25 [+0.15, +0.36] | 2.2e-05 | none |
| load_x1.3 | 100/100 | 0/100 | 90 | 99 | 91 | 68 | +0.23 [+0.13, +0.34] | 6.6e-05 | none |
| tms_0.05 | 100/100 | 0/100 | 90 | 100 | 91 | 67 | +0.24 [+0.14, +0.34] | 3.9e-05 | none |
| tms_0.2 | 100/100 | 0/100 | 90 | 100 | 91 | 67 | +0.24 [+0.14, +0.34] | 3.9e-05 | none |
| relay_v2peak | 100/100 | 0/100 | 90 | 100 | 91 | 67 | +0.24 [+0.14, +0.34] | 3.9e-05 | none |

Wilson intervals (from `V/<id>` `score.detection.recall`, `score.detection.quiet_windows_with_alarm`,
`score.type.accuracy_4class`, `score.zone.accuracy`): detection 100/100 [0.963, 1.000] and quiet alarms 0/100 [0.000,
0.037] in every variant; false-positive alerts 0 in every variant (`score.detection.false_positives`). Zone 83/100
[0.745, 0.891] (`lines_x0.5`), 91/100 [0.838, 0.952] (frozen value and eight variants), 96/100 [0.902, 0.984]
(`lines_x2`). Type 87/100 [0.790, 0.922] (`lines_x0.5`, `load_x0.5`), 90/100 [0.826, 0.945], 91/100 [0.838, 0.952]
(`lines_x2`).

The base and base_regulated bootstrap intervals differ in the second decimal only because each variant has its own
pre-registered random stream (`PR` section 5).

### 3.2 Paired change against each variant's reference (exact McNemar, per fault)

From `R` `paired_vs_reference.<id>.<metric>` (`variant_correct`, `reference_correct`, `changed_faults`,
`mcnemar.b` = gained, `mcnemar.c` = lost, `mcnemar.p_two_sided`). References: network and load variants against
`base_regulated`; relay variants against `base`.

| Variant | Detection | Type | Zone | Zone baseline |
|---|---|---|---|---|
| lines_x0.5 | no change | 90 → 87 (lost 3: 34, 101, 139; p 0.25) | 91 → 83 (lost 8: 20, 52, 68, 105, 144, 145, 157, 197; gained 0; p 0.0078) | no change |
| lines_x2 | no change | 90 → 91 (gained 3, lost 2: 56, 77, 142, 181, 183; p 1.0) | 91 → 96 (gained 5: 39, 86, 87, 129, 187; lost 0; p 0.0625) | 67 → 68 (127; p 1.0) |
| ssc_+50pct | no change | no change | no change | no change |
| ssc_-50pct | no change | no change | no change | no change |
| load_x0.5 | no change | 90 → 87 (lost 3: 34, 101, 139; p 0.25) | no change | 67 → 66 (162; p 1.0) |
| load_x1.3 | no change | 90 → 90 (gained 56, lost 152; p 1.0) | no change | 67 → 68 (189; p 1.0) |
| tms_0.05 | no change | no change | no change | no change |
| tms_0.2 | no change | no change | no change | no change |
| relay_v2peak | no change | no change | no change | no change |

What changed, per fault (`D` `variants.<id>.faults.<event>`, after results, descriptive; the engine re-run on the stored
burst documents of the pre-registered run gives the same counts as `V/<id>`, checked by
`tests/revision/test_e6_results.py`):

- **Type.** All type changes are between LL and LLG; the merged two-phase type stays 100/100 except fault 152 under
  `load_x1.3` (section 3.4). `lines_x0.5` and `load_x0.5` both lose the same three 50 Ω LLG faults (34, 101, 139),
  now called LL. In `lines_x2`, three 50 Ω LLG faults (56, 142, 181) are now correctly LLG and two LL arc faults
  (77, 183) are now called LLG.
- **Zone.** Under `lines_x0.5` the 8 lost faults are all SLG; the engine now names a zone upstream of the true one
  (`V/lines_x0.5` `score.zone.error_direction` = upstream 17, against upstream 9 in `base`); 5 of the 8 move from G or F
  to E. Under `lines_x2` the 5 gained faults are SLG faults that `base_regulated` had placed upstream (in zone A); the
  upstream error count falls to 4 (`V/lines_x2` `score.zone.error_direction`). The δ 1.75 pp zone threshold was tuned
  on the frozen line lengths and was, by design, not re-tuned.

### 3.3 Clearing times and relay (simulated, cleared test faults)

From `R` `variants[<id>]` `t_clear_s_min`, `t_clear_s_p50`, `t_clear_s_max`, `not_cleared`, `element_counts`,
`remote_margin`, `is_over_max_load_approx`, and `V/<id>` `relay`, `score.simulated_clearing.t_clear_s_by_element`.

| Variant | Relay Is / EF (A), TMS | t_clear min / median / max (s) | Phase element median (s) | EF element median (s) | Not cleared | Elements (phase / EF) | Remote margin | Is / max load (approx.) |
|---|---|---|---|---|---|---|---|---|
| base | 261.95 / 65.49, 0.1 | 0.294 / 0.507 / 1.140 | 0.523 | 0.367 | 0 | 63 / 37 | 3.60 | 1.478 |
| lines_x0.5 | frozen | 0.266 / 0.422 / 1.103 | 0.434 | 0.330 | 0 | 63 / 37 | 5.54 | 1.478 |
| lines_x2 | frozen | 0.341 / 0.669 / 1.266 | 0.736 | 0.476 | 0 | 63 / 37 | 1.99 | 1.478 |
| ssc_+50pct | frozen | 0.294 / 0.506 / 1.140 | 0.522 | 0.367 | 0 | 63 / 37 | 3.61 | 1.478 |
| ssc_-50pct | frozen | 0.294 / 0.510 / 1.140 | 0.526 | 0.367 | 0 | 63 / 37 | 3.57 | 1.478 |
| load_x0.5 | frozen | 0.293 / 0.510 / 1.123 | 0.527 | 0.366 | 0 | 63 / 37 | 3.77 | 2.955 |
| load_x1.3 | frozen | 0.294 / 0.505 / 1.143 | 0.521 | 0.368 | 0 | 63 / 37 | 3.47 | 1.137 |
| tms_0.05 | 261.95 / 65.49, 0.05 | 0.177 / 0.284 / 0.600 | 0.291 | 0.213 | 0 | 63 / 37 | 3.60 | 1.478 |
| tms_0.2 | 261.95 / 65.49, 0.2 | 0.527 / 0.955 / 2.220 | 0.985 | 0.674 | 0 | 63 / 37 | 3.60 | 1.478 |
| relay_v2peak | 212.73 / 53.18, 0.1 | 0.278 / 0.453 / 0.875 | 0.465 | 0.340 | 0 | 63 / 37 | 4.43 | 1.200 |

(`base_regulated` equals `base` in every column; `R` `variants[base_regulated]`.)

- Every test fault is cleared in every variant (`not_cleared` 0), and the split between phase and earth-fault element
  is the same 63 / 37 in every variant.
- The engine's observed clearing minus the label is at most 0.010 s in every variant (`V/<id>`
  `score.timing.observed_clearing_minus_label_s.max`); every detected fault is detected before the
  breaker opens except one under `load_x1.3` (`V/<id>` `score.detected_before_breaker_clears`; section 3.4).

### 3.4 Margins: no-dip faults and ρ

From `R` `variants[<id>]` `no_dip_faults`, `no_dip_detected_k`, `min_head_rho_no_dip`, `max_head_rho_quiet`, and `V/<id>`
`score.rho.min_at_event`, `score.no_dip`.

| Variant | No-dip faults (head never below 90 %) | No-dip detected | Smallest head ρ among no-dip faults (event) | Largest head ρ in quiet windows |
|---|---|---|---|---|
| base / base_regulated | 11 | 11 | 2.327 (152) | 1.000 |
| lines_x0.5 | 11 | 11 | 2.371 (152) | 1.000 |
| lines_x2 | 18 | 18 | 2.224 (152) | 1.000 |
| ssc_+50pct | 11 | 11 | 2.327 (152) | 1.000 |
| ssc_-50pct | 11 | 11 | 2.328 (152) | 1.000 |
| load_x0.5 | 11 | 11 | 3.569 (152) | 1.000 |
| **load_x1.3** | 11 | 11 | **1.979 (152), below ρ\* 2.0** | 1.000 |
| tms_0.05, tms_0.2, relay_v2peak | 11 | 11 | 2.327 (152) | 1.000 |

**Negative result (load × 1.3).** With pre-fault load raised by 30 %, the head current of fault 152 (SLG, bus 692,
zone E, 50 Ω) rises to only 1.979 × its pre-fault value, below ρ* 2.0 (`R` `variants[load_x1.3].min_head_rho_no_dip`;
`V/load_x1.3` `score.rho.min_at_event` = 152). Fault 152 is still counted as detected, but only through a DT meter's
IS 17036 Step 1, not through a current rise (`V/load_x1.3` `score.no_dip.head_current_rise_detected` = 10 of 11), and
its first alert comes at the moment the breaker opens: onset delay 1,090 ms equal to the observed clearing 1,090 ms
(`D` `variants.load_x1.3.faults.152.onset_delay_ms`, `.observed_clearing_ms`;
`V/load_x1.3` `score.detected_before_breaker_clears.at_or_after` = 1). The engine gives it no type
(`D` `variants.load_x1.3.faults.152.pred_type` = null), so 4-class and merged type both lose it; its zone (A against
true E) was already wrong in the reference. So the detection count of 100/100 hides one late, untyped detection at
load × 1.3. The ρ margin of the frozen result (2.327 against 2.0, `F2` `addendum_g.rho_margin`) is therefore not robust
to a 30 % higher pre-fault load for this fault.

`lines_x2` (fault currents lower) moves seven more faults into the no-dip group (18 against 11) and lowers the
smallest margin to 2.224, still above ρ*; all 18 are detected before the breaker opens. Quiet windows never exceed
ρ = 1.000 at the head in any variant.

### 3.5 Network and pre-fault state per variant

From `V/<id>` `network_checks` and `score.prefault`.

| Variant | 3PH at 632 (kA, engine) | Remote 3PH (kA, bus 652) | Largest pre-fault head current over 200 windows (A) | Pre-fault DT voltage min–max (%) | Tap moves (events with a move) |
|---|---|---|---|---|---|
| base | 1.677 | 0.943 | 137.42 | 97.49–102.70 | 0 (0) |
| lines_x0.5 | 2.113 | 1.452 | 134.93 | 99.12–102.74 | 0 (0) |
| lines_x2 | 1.160 | 0.521 | 143.47 | 93.38–103.73 | 7 (7) |
| ssc_+50pct | 1.685 | 0.946 | 137.42 | 97.49–102.70 | 0 (0) |
| ssc_-50pct | 1.652 | 0.935 | 137.42 | 97.48–102.70 | 0 (0) |
| load_x0.5 | 1.788 | 0.987 | 65.69 | 99.89–103.10 | 209 (170) |
| load_x1.3 | 1.603 | 0.909 | 186.42 | 94.85–102.26 | 114 (106) |
| relay_v2peak | 1.677 | 0.943 | 137.42 | 97.49–102.70 | 0 (0) |

(3PH and remote currents: `network_checks.hand_3ph_632.engine_full_ka`, `network_checks.relay_margins.remote_3ph_ka`;
head current, voltages and tap moves: `score.prefault.i_head_pre_max_a_windows`, `u_pre_dt_min_pct`, `u_pre_dt_max_pct`,
`tap_moves_total`, `events_with_tap_moved`.) The two 3PH columns are measured on the built network with nominal
Stage B loads × load factor; the head-current, voltage and tap columns are over the 200 simulated windows. The 3PH 632
hand check passed in every variant.

The source short-circuit level moves the 3PH current at bus 632 by +0.5 % (`ssc_+50pct`) and −1.5 % (`ssc_-50pct`)
(1.685 and 1.652 against 1.677 kA). Consistently, neither variant changed any fault outcome.

### 3.6 Protection checks

No pre-registered check failed in any variant (`R` `variants[<id>].asserts_failed` empty, `asserts_passed` true for all
11). The closest to a limit: `lines_x2` remote margin 1.99 against the required 1.5 (`R`
`variants[lines_x2].remote_margin`); `load_x1.3` Is over the approximated maximum load current 1.137
(`R` `variants[load_x1.3].is_over_max_load_approx`; the approximation is 177.28 A × 1.3 = 230.46 A, `V/load_x1.3`
`network_checks.pickup_margin.max_head_load_current_year_approx_a`); `relay_v2peak` 1.200 by construction.

## 4. Decision D1 check (relay re-derived from the v2 peak)

`relay_v2peak` uses Is = 212.73 A and EF = 53.18 A (`V/relay_v2peak` `relay.is_a`, `relay.ef_is_a`), the frozen rule
applied to the v2 year peak 177.28 A (checked against `results/faults_2024_v2/summary.json`
`max_head_load_current_year_cache_a` at run time). Against `base`:

- detection, quiet-window alarms, type, zone and zone baseline: **identical on every one of the 100 test faults**
  (`R` `paired_vs_reference.relay_v2peak`: 0 changed faults in each metric);
- clearing is faster: median 0.453 s against 0.507 s, maximum 0.875 s against 1.140 s; the same 63 / 37 element split;
  no fault was uncleared in either (`R` `variants[relay_v2peak]`, `variants[base]`);
- all protection checks pass; remote margin 4.43 against 3.60.

So re-deriving the relay from the v2 peak changes only clearing times and burst lengths in this test half, which is the
outcome expected in `PR` section 8 for decision D1 (a). The pre-registered expectation that "faults below the frozen
pickups may now be cleared" did not arise: no test fault was uncleared under the frozen relay.

## 5. Pre-registered expectations against outcomes (`PR` section 8)

| Expectation | Outcome |
|---|---|
| Detection stays 100/100 in every variant | Held as a count. One detection under `load_x1.3` (fault 152) is late (at breaker opening) and untyped (section 3.4) |
| Relay variants change clearing times only | Held: 0 changed faults in detection, type, zone, baseline for `tms_0.05`, `tms_0.2`, `relay_v2peak` |
| `lines_x2`, `ssc_-50pct`, `load_x1.3` are where ρ could fall below ρ* | Only `load_x1.3` fell below (1.979). `lines_x2` 2.224, `ssc_-50pct` 2.328 stayed above |

Not anticipated in `PR`: the zone accuracy drop under `lines_x0.5` (91 → 83, p 0.0078 paired) and the rise under
`lines_x2` (91 → 96, p 0.0625).

## 6. Limitations

- One feeder tree. Perturbations are uniform scalings (every line, every load, the one source) of the same topology,
  same fault positions and same 200 events; they do not show behaviour on a different topology (the plan names IEEE
  123-node as next) or a different load year.
- All perturbation sizes are [our choice] from the plan; `ssc_+50pct` is above the 66 kV equipment rating (stress case).
- The pickup-above-maximum-load check under the load variants is an approximation (v2 year peak × load factor); the year
  was not re-run per variant. The second pickup check uses the 200 simulated windows only.
- The OLTC re-settling rule (frozen controller, at most 40 moves) is an assumption about how a utility's OLTC follows a
  changed feeder; at load × 1.0 it is inert (0 moves).
- Engine parameters (ρ*, δ, balance tolerance) were deliberately not re-tuned per variant; the zone results of the line
  variants show the zone rule's dependence on the line lengths it was tuned on.
- n = 100 faults per variant: paired changes of 3–5 faults are not significant by McNemar (section 3.2).

## 7. Run record and deviations

- Pre-registration commit f9ebafc (tag `revision-e6-cp1`), committed before any test-half run. Every `V/<id>` records
  `preregistration_commit` = `head` = f9ebafc (`tests/revision/test_e6_results.py` checks the commit is the same for all
  11). Each variant ran once on the test half, through the heavy queue; all exited 0.
- **Interruption.** The session was stopped at about 02:04 on 28 Dec by an API usage limit after `base`,
  `base_regulated`, `lines_x0.5` and `lines_x2` had completed (heavy log 01:12:57–01:18:59). `ssc_+50pct` was queued at
  01:18:59 but never started. On resume (05:29) the four completed outputs were checked whole (run.json, sim.parquet with
  200 rows, event_records.npz with all arrays loadable, bursts.jsonl.gz with 2,800 documents each) and kept; they were
  not re-run or re-scored. The remaining seven variants ran 05:29–05:35 on the same unchanged commit.
- `compare` first stopped on a Windows console encoding error while printing the table, after it had written
  `results.json` and `results_table.md`; it was re-run with `PYTHONIOENCODING=utf-8`. No code or result changed.
- **After results, descriptive:** `scripts/revision_e6_describe.py` and `D` (per-fault detail of the changed faults and
  of late detections) and `tests/revision/test_e6_results.py` (consistency of the summary with the run files) were
  written after the scores were seen. They add no metric and change no score.
- No deviation from the pre-registered variant list, rules, checks or metrics.

## 8. Files

- Design: `results/revision/e6/preregistration.md`, `preregistration.json`, `references.md`.
- Code: `src/revision/e6_perturb.py`, `scripts/revision_e6_perturb.py`, `scripts/revision_e6_describe.py`.
- Results: `results/revision/e6/results.json`, `results_table.md`, `variants/<id>/run.json`, `descriptive.json`.
  Git-ignored and regenerable: `variants/<id>/sim.parquet`, `event_records.npz`, `bursts.jsonl.gz`, `logs/`.
- Tests: `tests/revision/test_e6_perturb.py` (8), `tests/revision/test_e6_results.py` (4).
