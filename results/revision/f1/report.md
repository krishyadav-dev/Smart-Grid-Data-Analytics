# F1 + F6: fault rules R4–R7, switch-onto-fault test and zone / type robustness (technical report for the authors)

Fix package f1 of the paper-1010 revision (plan `results/final/revision/revision_fix_plan.md`, sections 0, F1 and
F6; shortcomings S1–S4, S14, S16, S17; reviewer comments 5 and 6). Branch `revision/f1-rules`. Dataset v2 only.
This is a technical record for the authors, not paper text.

**Status of these results (decision D7).** Everything here is an **extension designed after the E1, E5 and E6a
results were seen**, tested once on **fresh sealed data**. The E1, E5 and E6a results stay the results of record.
The design was fixed on development data only (G7) and committed with its parameters, criteria, sealed-set
generators and scoring code before any sealed set existed (tag `revision-f1-cp1`, G8).

Short names: `PR` = `results/revision/f1/preregistration.json` (human-readable: `preregistration.md`); `DC` =
`results/revision/f1/dev/curves.json` (development curves); `DK` = `results/revision/f1/dev/checks.json`; `SC` =
`results/revision/f1/scores.json` (all sealed scores, key prefix `scores.`); `CR` = `results/revision/f1/criteria.json`;
`RT` = `results/revision/f1/results_tables.md` (tables generated from `SC` and `CR`). Proportions carry Wilson 95 %
intervals (`evaluate.wilson`).

## 0. Interruption record (read first)

The package was started by a builder agent that lost its API connection at about 16:20 IST on 28 Dec 2026. State at
the hand-over (checked by the continuing agent with `git log 6c93502..HEAD`, `git status`, `git tag --contains` and the
heavy-queue log):

- No commit on `revision/f1-rules` beyond `6c93502`; no `revision-f1-cp1` tag. Nothing was pre-registered and **no
  sealed set existed** (no `results/revision/f1/sealed/` folder; no sealed stream had been drawn).
- Untracked code (`src/revision/f1_rules.py`, `f1_sets.py`, `f1_score.py`, `scripts/revision_f1.py`,
  `tests/revision/test_f1_rules.py`), `references.md`, a report skeleton, and development data under
  `results/revision/f1/dev/` from the heavy job `f1-dev-build` (rc 0, 900 s, queue log 15:13–15:28).
- The heavy job `f1-dev-curves` started at 16:20:06 and was killed at 16:22:16 with the agent ("killed: builder
  agents lost API connection"); it wrote no output.

What the continuing agent checked before going on:

1. **Development data are development data.** `dev-build` reads only `faults_tune` + `quiet_tune` of
   `config/fault_split.yaml` (noise draws, missing-DT draws, E6a variants: `dev/variants/build_info.json` 200 events =
   100 + 100 per variant) and the E1 switching **tune** half (`half == "tune"`, 150 windows, the corrected
   rebuild of 05:49 on 28 Dec). The development switch-onto-fault set is a new draw from stream
   `revision.f1.dev.sotf` (60 windows, ids 8001–8060). All development streams are named `revision.f1.dev.*`
   (`dev/noise/build_info.json` `*.stream`); the sealed streams are `revision.f1.switching`, `revision.f1.sotf`,
   `revision.f1.faults`, `revision.f1.noise.<level>.<seed>`, `revision.f1.missing_dt.1.<seed>`, `revision.f1.stress`
   (`PR` `sealed_sets.streams`): no name is shared.
2. **Code read in full** (rules, sets, scoring, script). The 13 unit tests pass. A dry run of the complete
   seal-build → score → criteria → tables path was made on tiny sets drawn from throw-away streams
   `revision.f1.dryrun.*` (outputs in a temporary folder outside the repository; the dry run asserted that it never
   called a sealed stream name). It found no fault in the code path.
3. **References re-checked**: every NPAG quotation in `references.md` was found on the stated PDF page.
4. One addition before pre-registration: a secondary, descriptive (no pass / fail) score of the line variants with
   the zone margin of the **base** network model (a network model that is wrong by the line factor; `PR`
   `criteria.secondary_descriptive`).
5. `dev-curves` was re-queued unchanged (selection rules as written by the first agent, before any curve existed).

## 1. What was done

1. Rules R2x, R4, R5, R6, R7 (F1) and the F6 zone margin and ambiguity outputs were written as a layer around the
   frozen engine (`src/revision/f1_rules.py`; the engine `src/analytics/fault_engine.py` is called unchanged and
   its own `merge` and `finalise` are used). With every new rule off and m = 1 the layer reproduces the engine
   analysis exactly (unit test `test_m1_rules_off_reproduces_the_engine_analysis`).
2. A switch-onto-fault generator (`src/revision/f1_sets.py`) with three sub-types: `SOF_DT` (a DT energised onto a
   fault at its 11 kV terminals), `SOF_LINE` (the feeder breaker closed onto a fault, with cold-load pickup and the
   inrush of every DT), `FMS` (a fault during a motor start).
3. Development data (§3) and development curves for m, (T, q), κ and the noise bounds (§4); the operating point was
   chosen by selection rules written before the curves were drawn.
4. Pre-registration: rules, operating point, sealed-set generators, scoring code and pass / fail criteria committed
   and tagged `revision-f1-cp1` (§5).
5. Fresh sealed sets drawn after cp1 from new streams (§6) and scored once, jointly: frozen engine, engine + R1–R3
   (E1) and the final rule set on the same documents (§7, §8). G11 stress sets (§9).

## 2. Design

### 2.1 Rules (final rule set = frozen engine + R1–R3 + R2x + R4–R7 + F6)

| Rule | What it does | Basis |
|---|---|---|
| R1, R2, R3 | As E1 (`src/revision/fault_rules.py`): head-only current rise; a burst with a dead pre-window is an energisation; no dip and no head rise = PQ event | E1 report |
| R2x | Exception to R2: a dead-pre burst whose meter loses supply again (all phases < 5 % for ≥ m samples) later in the record is kept: the feeder / DT was switched onto a fault and tripped | NPAG Ch. 11 p. 186, Ch. 14 p. 246 (switch-on-to-fault) |
| R4 | Every signal (IS 17036 dip / interruption, 110 % swell, current rise) counts only on runs of ≥ m consecutive 10 ms samples; gaps < m are bridged; depth quantities use the same m-sample persistence | [our choice]; m chosen on development data |
| R5 | A persistent head rise whose excess current falls to ≤ q × its value one window of T ms earlier, window after window, until the rise ends, with the breaker never opening, is an energising transient (removed, with every dip / swell run inside it) | NPAG §16.3 pp. 274–275 (inrush decays; τ 0.1–1.0 s); [our choice] T, q |
| R6 | One-member event, a DT meter, IS 17036 dip (not interruption), DT current > ρ* × pre-event: LV / PQ event | E1 S3 (motor dips); `DK` check below |
| R7 | Head phase rises if I > ρ* I_pre **or** I − I_pre ≥ ΔI*; ΔI* = Is / 6 = 43.66 A | NPAG Ch. 9 p. 138 + `config/relay.yaml` Is = 1.2 × max head load (see `references.md` row 2) |
| F6 zone | DT set = DTs whose persistent dip ≥ (1 − ε) × deepest dip; ε = κ × s_min, s_min the smallest zone separation computed from the network model's positive-sequence Thevenin matrix (dip ratios |Z1[j,k]| / |Z1[k,k]|); ambiguity: zones over thresholds within ± b_zone pp, and with each DT that is absent from a tripped event | [our choice] procedure; κ chosen on development data; b_zone from development noise draws |
| F6 type | LL / LLG decided by the frozen balance tolerance; within ± b_type of it, the answer is {LL, LLG} | b_type from development noise draws |

The rules never read labels or record identifiers; bursts are associated by time only, as in the engine.

### 2.2 Development checks behind R6 and R7 (`DK`, tune half and E1 switching tune half only)

- R6: of the 100 tune-half faults, 89 dip all 13 DT meters before the breaker opens, 2 dip 9, 1 dips exactly one
  (event 84, SLG through 20 Ω, zone G; head ρ 6.89, so the event also holds the head meter and R6 does not apply),
  and 8 dip none (`DK` `R6_tune_faults_by_dts_dipping_before_breaker`, `R6_tune_faults_dipping_exactly_one_dt`).
  No tune fault is a one-member DT event.
- R7: ΔI* = 43.66 A (`DK` `R7_dI_star_a`); the smallest head ΔI of a tune fault is 120.8 A and the smallest head ρ
  2.027 (`R7_tune_faults_head_dI_min_a`, `R7_tune_faults_head_rho_min`). On the switching tune half the head ΔI
  exceeds ΔI* for S1 inrush (max 794.6 A), Cap_675 on (494.7 A) and Cap_611 on (106.4 A), and stays below it for motor
  starts (DOL max 16.2 A) and the step changes (`R7_switching_tune_head_dI_max_by_sub_a`). R7 therefore adds alarm
  potential for exactly the events R4 / R5 must remove.

## 3. Development data (G7)

| Set | Content | Stream | Record (`results/revision/f1/dev/…`) |
|---|---|---|---|
| tune | `faults_tune` (100) + `quiet_tune` (100), stored v2 documents | – (v2 set) | `config/fault_split.yaml` |
| noise | tune half through the E5 noise model at 0.1, 0.5, 1, 2, 5 % × 3 seeds, and 1 missing DT burst per event × 3 seeds, and the clean re-encode | `revision.f1.dev.noise.<level>.<seed>`, `revision.f1.dev.missing_dt.1.<seed>` | `noise/build_info.json` |
| variants | tune half re-simulated on E6a lines ×0.5, ×2, load ×1.3, ×0.5 (200 events each, 0 not cleared) | – (E6a path) | `variants/build_info.json` |
| switching | E1 switching tune half (150 windows, corrected S3 build) clean and at 0.5 % and 2 % noise × 2 seeds | `revision.f1.dev.switching_noise.<level>.<seed>` | `switching_noise/build_info.json` |
| sotf | development switch-onto-fault set, 20 windows per sub-type (ids 8001–8060), 0 not cleared | `revision.f1.dev.sotf` | `sotf/build_info.json`, `sotf/windows.csv` |

No test half of E1, E3, E4, E5 or E6a is read by `dev-build`, `dev-curves`, `dev-checks` or `prereg`.

## 4. Development curves and the fixed operating point (`DC`)

`scripts/revision_f1.py dev-curves` (heavy queue job `f1-dev-curves2`, 3508 s, `DC` `run_s`). The selection rules
(`DC` `m_selection_rule`, `Tq_selection_rule`, `kappa_selection_rule`, `sigma_ref_rule`) were written in the code
before any curve existed and were applied mechanically.

**Development fix of R4 before pre-registration.** The first run of the curves (queue job `f1-dev-curves`, kept in
`dev/curves_before_r4_fix.json`) showed that at 5 % noise nearly every quiet window alarmed at every m (m = 8:
100 / 100 / 98, `curves_before_r4_fix.json` `curve_m[6].quiet_alarms_by_noise`). Cause: `persistent()` bridged
every gap shorter than m **before** testing run lengths, so sparse single-sample noise hits closer than m samples
merged into long runs, which contradicts the stated rule ("runs of at least m consecutive samples"). It was
rewritten as a two-state hysteresis (onset needs m consecutive samples; a started run ends after m consecutive
absent samples), with two new unit tests, and the curves were re-run. The chosen operating point did not change
(`curves_before_r4_fix.json` `chosen` = `DC` `chosen`). All numbers below are from the re-run.

**Curve A, persistence m** (R5 at the provisional T = 50 ms, q = 0.7; `DC` `curve_m[i]`; quiet windows with an
alarm out of 100 tune quiet windows; switching alarms out of 30 windows per type on the E1 tune half):

| m | Quiet alarms, noise 2 % (3 seeds) | Quiet alarms, noise 5 % (3 seeds) | Dev faults lost vs frozen (all fault sets) | Dev SOTF lost | S1 / S3 alarms (clean) | Switching alarms, noise 0.5 % ×2, 2 % ×2 |
|---|---|---|---|---|---|---|
| 1 | 1, 1, 1 | 100, 100, 100 | 0 | 0 | 3 / 14 | 17, 17, 26, 23 |
| **2** | 0, 0, 0 | 96, 95, 97 | 0 | 0 | 3 / 0 | 3, 3, 4, 2 |
| 3 | 0, 0, 0 | 28, 20, 23 | 0 | 0 | 3 / 0 | 3, 3, 3, 2 |
| 4 | 0, 0, 0 | 2, 2, 3 | 0 | 0 | 2 / 0 | 2, 2, 2, 2 |
| 5 | 0, 0, 0 | 0, 0, 0 | 0 | 0 | 2 / 0 | 2, 2, 2, 2 |
| 6 | 0, 0, 0 | 0, 0, 0 | 0 | 0 | 0 / 0 | 0, 0, 1, 1 |
| 8 | 0, 0, 0 | 0, 0, 0 | 0 | 0 | 0 / 0 | 0, 0, 3, 3 |

Reference (frozen engine / engine + R1–R3) on the same development sets: noise 2 % quiet alarms 13, 20, 16 / 1, 1, 1;
noise 5 %: 100 for all three seeds under both (`DC` `reference_per_set.noise/noise_<level>_s<seed>`).
The rule selects **m = 2** (the smallest m with zero quiet alarms at ≤ 2 % noise and with one missing DT, no dev fault
or SOTF lost, zero S3 alarms). Stated trade-off, not chosen: m = 5 would also remove the 5 % noise quiet alarms on
development data at the cost of 50 ms of persistence; the rule written before the curves targets ≤ 2 % (S14) and
was kept.

**Curve B, R5 window T and fraction q at m = 2** (`DC` `curve_Tq`): no (T, q) in the grid lost a development fault or
SOTF window or raised a quiet alarm (all 30 rows: `faults_lost_vs_frozen` all 0, `sotf_lost_vs_frozen` 0,
`quiet_alarms` all 0). S1 + S3 alarms on the switching tune half (clean + two 0.5 % noise draws, 90 S1 windows in
all) range from 0 to 90; only **T = 20 ms with q = 0.9 or 0.95** reach 0 (longer windows leave inrush rises that end
inside the first window, which R5 deliberately keeps as alarms: a rise that simply ends with no decay seen could be a
fuse-cleared fault). Tie-break (largest τ_break = T / ln(1/q)): **T = 20 ms, q = 0.95**, τ_break = 0.390 s. A pure
exponential inrush with τ above about 0.39 s is no longer recognised as decaying; the G11 stress test sweeps τ to
1.0 s to show this on sealed data.

**Noise bounds (F6)** at σ_ref = 0.5 % (fixed before the curves: class 0.5S, IS 14697 Table 11, as E5):
b_zone = 1.745 pp, b_type = 0.0061 (`DC` `noise_bounds.0.5`; 3900 DT bursts, 144 two-phase head bursts).

**Zone margin κ** (single answer, no ambiguity; zone correct out of 100 detected tune faults; `DC`
`zone_curves.sets.<set>`):

| Set | Frozen δ 1.75 pp | κ 0.25 | **κ 0.5** | κ 0.75 | κ 1.0 |
|---|---|---|---|---|---|
| tune | 92 | 98 | **99** | 98 | 97 |
| lines ×0.5 | 84 | 86 | **98** | 96 | 96 |
| lines ×2 | 99 | 99 | **100** | 99 | 98 |
| load ×1.3 | 91 | 95 | **99** | 98 | 97 |
| load ×0.5 | 92 | 100 | **99** | 99 | 97 |
| noise 2 % s0 | 88 | 85 | 84 | 88 | 89 |
| noise 5 % s0 | 76 | 74 | 83 | 81 | 81 |
| missing DT s0 | 91 | 97 | 98 | 97 | 96 |

κ = 0.5 maximises the minimum over the tune half and the four variants (98; `DC`
`kappa_scores_min_over_tune_and_variants`). Negative on development data: at 2 % noise the single answer with
κ = 0.5 is not better than the frozen δ (84 vs 88 on seed 0); the ambiguity output is meant for that case.
ε per network = κ × s_min: base 0.0276, lines ×0.5 0.0186, lines ×2 0.0361 (`PR`
`final_rule_set.eps_per_network`); s_min is at bus 675 in every network (`PR` `final_rule_set.eps_detail`).

**Coverage on development data** (final rule set, `PR` `dev_coverage`): zone coverage 69 / 100 on the tune half,
47 (lines ×0.5), 80 (lines ×2), 65 (load ×1.3), 72 (load ×0.5); zone set accuracy 100 / 100 on all five; type
coverage 97–100. The ambiguity output at σ_ref = 0.5 % is conservative: it gives a zone set for about a third of the
faults. The C5(b) / C6(b) thresholds follow from these (§5).

## 5. Pre-registration (tag `revision-f1-cp1`)

`PR` and `preregistration.md` hold the final rule set (m = 2, T = 20 ms, q = 0.95, ΔI* = 43.658 A, R2x and R6 on,
κ = 0.5, b_zone = 1.745 pp, b_type = 0.0061, missing-DT zone ambiguity on), the sealed-set generators and streams,
the scoring code and the criteria C1–C7 (verbatim in `PR` `criteria`):

| Criterion | Content (short) |
|---|---|
| C1 | No fault detected by the frozen engine is lost by the final rule set in any sealed fault run (35 runs) |
| C2 | No switch-onto-fault window detected by the frozen engine is lost (150 windows) |
| C3 | Quiet windows with an alarm: final ≤ frozen in every fault run |
| C4 | Switching (300 windows): per type final ≤ engine + R1–R3; S1 + S3 strictly fewer, exact one-sided McNemar p < 0.05 |
| C5 | Zone: (a) set accuracy ≥ frozen (count), every run; (b) base coverage ≥ 0.55; (c) accuracy on single answers ≥ frozen (proportion), every run; (d) single-answer zone accuracy ≥ frozen on base and the four variants (S17) |
| C6 | Type: (a) set accuracy ≥ frozen 4-class (count), every run; (b) base coverage ≥ 0.85; (c) accuracy on single answers ≥ frozen (proportion), every run |
| C7 | Late and untyped detections: final ≤ frozen in every fault run |
| Verdict | F1 passes = C1, C2, C3, C4, C7; F6 passes = C5, C6 |

Changes made by the continuing agent before cp1 (all on development data, all before any sealed set existed):
the R4 fix (§4); criterion C5(d) added (the S17 claim stated directly); the C5(b) / C6(b) thresholds, which the
first agent had set at 0.80 / 0.90 before any coverage was known, were replaced by a rule (`PR` `coverage_rule`:
tune-half coverage − 0.10, rounded down to 0.05; 0.55 and 0.85). A first version of that rule took the minimum over
the tune half and the four variants (it gave 0.35, driven by lines ×0.5, a different network from the base run);
it was replaced by the tune-half rule before cp1 because the criterion is about the base network. The secondary,
descriptive model-mismatch score (§0 item 4) was added.

## 6. Sealed sets (generated after cp1, scored once)

Order of events (all from the marker files):

| Step | When (UTC) | Record |
|---|---|---|
| Pre-registration commit `e6b7313`, tag `revision-f1-cp1` | before 15:33 | `git show revision-f1-cp1` |
| Sealed generation started (heavy queue job `f1-seal-build-and-score`, one job for build, scoring and tables) | 15:33:32 | `sealed/generated.json` `started_utc`, `prereg_commit` = `e6b7313…`, `previous` = null |
| Labels opened and scoring run, once | 16:05:00 | `scored_once.json` (`previous_attempt` = null, `correction` = null), `labels_opened.json` |

`check_prereg()` refused to run unless every frozen file was committed and unchanged against HEAD; HEAD was the
cp1 commit for both steps (`generated.json` `head`, `scored_once.json` `head`). There was **one** sealed draw and
**one** scoring.

| Set | Size (`sealed/build_info.json`) | Stream |
|---|---|---|
| Switching (E1 generator unchanged, ids + 10000) | 300 windows (60 per type), 4200 documents | `revision.f1.switching` |
| Switch-onto-fault | 150 windows (50 SOF_DT, 50 SOF_LINE, 50 FMS), 0 not cleared | `revision.f1.sotf` |
| Fresh fault draw (`make_event_set`, ids + 5000) | 100 faults + 100 quiet windows on base, lines ×0.5, lines ×2, load ×1.3, load ×0.5; 0 not cleared, 0 class mismatches each | `revision.f1.faults` |
| Noise / missing DT on the base-network records | 25 noise runs (5 levels × 5 seeds) + 5 missing-DT runs, 0 rejected | `revision.f1.noise.<level>.<seed>`, `revision.f1.missing_dt.1.<seed>` |
| G11 stress | 96 switching windows (72 inrush τ × severity, 24 capacitor L), 36 SOF_DT windows | `revision.f1.stress` |

## 7. Sealed results

All per-run numbers, with Wilson intervals, are in `RT` (generated from `SC` and `CR`). The headline rows:

**7.1 Faults lost (C1).** Final rule set, pooled over the 35 fault runs: 0 lost of 3500 frozen-detected faults,
Wilson [0.000, 0.0011] (`CR` `criteria.C1_no_fault_lost.pooled_lost_over_frozen_detected`); 0 in every run
(`lost_per_run`). Every rule set detected 100 / 100 faults in every run (`SC`
`scores.faults.<run>.<ruleset>.detected`).

**7.2 Switch-onto-fault (C2)** (`SC` `scores.sotf.sotf.<ruleset>`):

| Rule set | Detected | SOF_DT | SOF_LINE | FMS | Lost vs frozen | Late | Untyped | Type 4-class | Zone |
|---|---|---|---|---|---|---|---|---|---|
| Frozen engine | 150/150 [0.975, 1.000] | 50/50 | 50/50 | 50/50 | – | 0 | 0 | 73/150 [0.408, 0.566] | 76/150 [0.427, 0.586] |
| Engine + R1–R3 | 150/150 | 50/50 | 50/50 | 50/50 | 0 | 0 | 0 | 73/150 | 67/150 [0.369, 0.527] |
| Final rule set | 150/150 | 50/50 | 50/50 | 50/50 | 0, Wilson [0, 0.025] | 0 | 0 | 74/150 [0.414, 0.573] | 82/150 [0.467, 0.624] |

Negative / limiting: the switch-onto-fault set **did not make any rule set lose a fault**, so it does not show the
NPAG §16.9.1 trade-off in this model; the reason is in §10. Type and zone accuracy on these windows is low for every
rule set (inrush, cold-load pickup and the motor start distort the phase currents and the dip pattern); the first
alert precedes the fault inception in 141 (frozen), 2 (R1–R3) and 102 (final) of the 150 windows
(`first_alert_before_fault_inception`; dead-pre DT bursts kept by R2x and the motor-start dip in FMS start the event).

**7.3 Switching false alarms (C4)** (`SC` `scores.switching.switching.<ruleset>.per_stype`; windows with an alarm):

| Type | Frozen engine | Engine + R1–R3 | Final rule set |
|---|---|---|---|
| S1 inrush | 60/60 [0.940, 1.000] | 58/60 [0.886, 0.991] | **1/60 [0.003, 0.089]** |
| S2 motor | 51/60 [0.739, 0.919] | 0/60 [0.000, 0.060] | 0/60 [0.000, 0.060] |
| S3 capacitor | 31/60 [0.393, 0.638] | 26/60 [0.316, 0.559] | **0/60 [0.000, 0.060]** |
| S4 cold load | 60/60 [0.940, 1.000] | 0/60 [0.000, 0.060] | 0/60 [0.000, 0.060] |
| S5 step | 0/60 [0.000, 0.060] | 0/60 [0.000, 0.060] | 0/60 [0.000, 0.060] |
| All | 202/300 [0.618, 0.724] | 84/300 [0.232, 0.333] | 1/300 [0.001, 0.019] |

S1 + S3: 84 (R1–R3) → 1 (final); discordant 83 / 0, exact one-sided McNemar p = 1.0 × 10⁻²⁵ (`CR`
`criteria.C4_switching_better.s1_s3`). The one remaining alarm is window 11035, an inrush with severity 0.272 and
τ 0.096 s (`sealed/switching/switching_events.csv`): a low-severity rise that ends inside the first R5 window is kept
by design (§4). For comparison, the results of record (E1, test half, engine + R1–R3): S1 30/30, S3 13/30
(`results/revision/e1/report.md` §2.3, keys `switching.rules.R1_R3.test.per_type.*`; re-reported, not re-scored).

**7.4 Quiet windows (C3).** Final ≤ frozen in every run. Noise 2 %: frozen 8, 13, 10, 7, 14 quiet windows with an
alarm, final 0 in all five seeds; noise 5 %: frozen 100 in all seeds, final 96, 98, 95, 98, 94 (`CR`
`criteria.C3_quiet_not_worse.final_vs_frozen_per_run`). At 5 % noise the rules do not prevent false alarms (m = 2;
the development curve in §4 shows m = 5 would, at a cost not taken).

**7.5 Zone (C5) and S17** (`SC` `scores.faults.<run>.<ruleset>.zone` and `.final.f6.*`):

| Run | Frozen zone | Final single answer | Final coverage | Accuracy on covered | Zone set accuracy |
|---|---|---|---|---|---|
| base | 89/100 | **99/100** | 73/100 [0.636, 0.807] | 73/73 | 100/100 |
| lines ×0.5 | 81/100 | **99/100** | 46/100 [0.366, 0.557] | 46/46 | 100/100 |
| lines ×2 | 96/100 | 100/100 | 81/100 | 81/81 | 100/100 |
| load ×1.3 | 89/100 | 99/100 | 73/100 | 73/73 | 100/100 |
| load ×0.5 | 89/100 | 99/100 | 73/100 | 73/73 | 100/100 |
| noise 0.5 % (5 seeds) | 87–88 | 96–99 | 66–71 | all correct | 100 |
| noise 2 % (5 seeds) | 80–85 | 89–92 | 62–73 | 62/62 … 70/73 | 96–97 |
| noise 5 % (5 seeds) | 72–78 | 71–76 | 55–63 | 51/58 … 59/60 | 79–85 |
| missing DT (5 seeds) | 85–88 | 95–98 | 14–26 | 14/14 … 18/19 | 98–100 |

E6a result of record for comparison: lines ×0.5 zone 91 → 83 on the old test half (`results/revision/e6/report.md` §3.2,
table, re-reported). Model mismatch (secondary, descriptive, pre-registered): with ε from the **base** network
applied to the line variants, the single answer is 99/100 (lines ×0.5) and 98/100 (lines ×2), coverage 65 and 75
(`SC` `scores.faults.lines_x0.5.final_eps_from_base_model`, `…lines_x2…`). C5 passes on all four parts (`CR`
`criteria.C5_zone`: (a), (b) 0.73 ≥ 0.55, (c), (d) final / frozen single-answer zone: base 99 / 89, lines ×0.5 99 / 81, lines ×2 100 / 96, load ×1.3 99 / 89, load ×0.5 99 / 89, `d_per_variant`).

**7.6 Type (C6)** (`CR` `criteria.C6_type.per_run`): on the base draw, type set accuracy 83 vs frozen 81, coverage
0.99, accuracy on covered 0.828 vs frozen 0.81; the same pattern holds for the variants, 0.1–2 % noise and missing
DT. **Fails on all five 5 % noise runs**: type set accuracy 74, 78, 74, 70, 73 vs frozen 84, 85, 80, 87, 87
(`per_run.noise_5_s<k>.set_k`, `frozen_k`); accuracy on covered below frozen as well. Merged two-phase type on the
base draw: frozen 99, final 100 (`SC` `scores.faults.base.<ruleset>.type_merged_two_phase`). The 4-class type
accuracy of every rule set on the fresh draw (81–83 on base) is below the frozen v2 test-half figure of 90 (`results/revision/e1/report.md` §1, detection / type / zone 100 / 90 / 91): the LL / LLG split is the weak point on this draw for every rule set.

**7.7 Late and untyped (C7)** (`CR` `criteria.C7_late_untyped.per_run`): the final rule set removes the frozen
engine's late and untyped detections on the base draw (fault 5087: late and untyped under frozen and R1–R3, typed
in time under the final set) and on load ×1.3 (faults 5025 and 5087) (`SC`
`scores.faults.<run>.<ruleset>.late_detections.ids`, `untyped_detections.ids`). After results, descriptive
(`after_results_descriptive.json` `frozen_late_or_untyped_head.<run>.<id>`): every fault the frozen engine detects
late or untyped on the base draw and the variants (5087 on every network except load ×0.5, plus 5025 on load ×1.3) has
a head ρ below ρ* = 2.0 (1.61–1.91) and a head current increment of 114.5–127.5 A, above ΔI* = 43.66 A; none is late
or untyped under the final set. This is the S16 pattern (E6a fault 152); R7 is the only rule of the final set that adds a current criterion below ρ* (no ablation was run to isolate it).
**Fails on all five 5 % noise runs**: untyped 14, 8, 12, 13, 11 (final) vs 0 (frozen).

## 8. Pass / fail against the pre-registered criteria (`CR` `criteria`)

| Criterion | Result |
|---|---|
| C1 no fault lost | **PASS** (0 / 3500) |
| C2 no switch-onto-fault lost | **PASS** (0 / 150) |
| C3 quiet windows not worse | **PASS** |
| C4 switching better | **PASS** (S1 + S3: 84 → 1, p = 1.0 × 10⁻²⁵) |
| C5 zone | **PASS** |
| C6 type | **FAIL** (all five 5 % noise runs; passes on the other 30 runs) |
| C7 late / untyped | **FAIL** (all five 5 % noise runs; passes on the other 30 runs) |
| Verdict F1 rules (C1–C4, C7) | **FAIL** (because of C7) |
| Verdict F6 zone / type (C5, C6) | **FAIL** (because of C6) |

Both failures come from the 5 % noise level only. The pre-registered verdict is FAIL for both packages and is
reported as such.

**After results, descriptive (not pre-registered;** `scripts/revision_f1_describe.py`,
`results/revision/f1/after_results_descriptive.json`**).** At 5 % noise every first alert of every rule set starts
in the pre-window (median −500 ms frozen, −470 to −480 ms final; `runs.noise_5_s<k>.<ruleset>.first_onset_rel_ms_median`),
i.e. it is triggered by noise, not by the fault. The frozen engine merges the noise and the fault into one event, so
its first alert carries the fault type. The final rule set suppresses part of the noise with R4, so in 8–14 faults
per seed the noise alarm and the fault form **separate** events, and the first (scored) one is a noise-only event
with no head current rise: untyped (`first_alert_untyped` = 14, 8, 12, 13, 11). Counting a correct type in any alert
of the fault window instead of the first, the final set reaches 84, 86, 83, 81, 83 vs frozen 84, 85, 80, 87, 87
(`type_correct_in_any_alert_of_the_window`): the type loss is mostly, but not entirely (seeds 3 and 4), this
splitting effect. This does not change the verdict.

## 9. G11 stress test: where R4 and R5 break (`CR` `stress`; sealed stress set, 3 windows per cell)

| Assumption swept | Frozen engine | Engine + R1–R3 | Final rule set |
|---|---|---|---|
| Inrush τ 0.1–1.0 s × severity 0.25–1.5 (`stress.inrush.<ruleset>`) | alarms at every τ (breaking τ 0.1 s) | alarms at every τ | **0 alarms for τ ≤ 0.3 s at every severity; breaks at τ = 0.5 s** (1/3 windows at severity 0.25, 3/3 at the others; 3/3 at 0.75 and 1.0 s) |
| Capacitor transient held L samples (`stress.capacitor.<ruleset>.alarms_by_L`) | breaks at L = 1 | breaks at L = 1 | L = 1: 0/4; **L = 2: 4/4 (breaks)**; L = 3: 0/4; L = 5, 8, 12: 4/4 each |
| SOF_DT τ 0.1–1.0 s × severity 0.5–1.5 (`stress.sof`) | 36/36 detected | 36/36 | 36/36, none lost, none late |

Reading: R5 recognises an exponential inrush envelope as decaying only up to about τ_break = 0.39 s (T = 20 ms,
q = 0.95); NPAG §16.3 (p. 275) gives τ from 0.1 s (100 kVA) to 1.0 s (large units), so R5 covers the small-DT end
of that range only. R4 with m = 2 removes a capacitor transient only when it lasts one 10 ms sample, the E1 model's
assumption; a transient of 2 samples, or of 5 or more, alarms. L = 3 does not alarm only because R5's window means
mix in the post-transient sample (an artefact of the window definition, not a property to rely on). Switching onto a
fault was detected under every τ and severity of the grid.

## 10. Negative and limiting results, deviations, remaining limitations

**Negative / limiting results.**
1. Pre-registered verdict: **F1 rules FAIL, F6 zone / type FAIL**, both only through the 5 % noise runs (C7 untyped,
   C6 type). Below 5 % noise every criterion holds on every run.
2. At 5 % noise the final rule set still alarms in 94–98 of 100 quiet windows (frozen: 100); the rules do not make
   the detector usable at that noise level. On development data m = 5 would have removed those alarms (§4); the
   pre-written selection rule chose m = 2.
3. The switch-onto-fault set did not produce a single lost or late fault under any rule set, in the sealed set
   (150 windows) or the stress set (36 windows). Reason, read from the rule definitions: R5 calls a rise a transient
   only if it ends **without the breaker opening**, and every fault in this model is cleared by the feeder breaker
   (0 not cleared in every sealed set); R2x keeps dead-pre bursts that trip again. So in this RMS model R5 cannot lose
   a breaker-cleared fault "by construction"; the set confirms there is no other path to a loss, but it cannot test
   a fault cleared by a downstream fuse, a fault whose current decays by itself, or a fault below both relay pickups
   that runs to the 60 s cap (none was drawn).
4. G11: R5 breaks for inrush τ ≥ 0.5 s (τ_break ≈ 0.39 s); NPAG §16.3 gives τ up to 1.0 s for large units. R4 with
   m = 2 breaks for a capacitor transient of 2 samples, and of 5 or more; it relies on the E1 one-sample model.
5. A low-severity inrush whose rise ends inside the first 20 ms window stays an alarm by design (sealed window 11035).
6. Zone ambiguity at σ_ref = 0.5 % is conservative: coverage 73 / 100 on the base draw, 46 / 100 on lines ×0.5,
   14–26 / 100 with one missing DT burst; the zone set contains the true zone in 96–100 / 100 below 5 % noise and in 79–85 / 100 at 5 % (`RT` fault-run table, `final.f6.zone_set_accuracy`).
7. 4-class type accuracy on the fresh draw is 81–83 / 100 for every rule set (LL vs LLG); the type ambiguity bound
   (b_type = 0.0061) is too narrow to help (type coverage 0.97–1.00).

**Deviations from the plan / task.**
1. Interruption and continuation (§0). The R4 persistence function was corrected on development data before cp1
   (§4); the C5(b) / C6(b) thresholds were set by a rule from development coverage before cp1, replacing 0.80 / 0.90
   written before any coverage was known; C5(d) and the secondary model-mismatch score were added before cp1 (§5).
2. Sealed build, scoring and tables ran as **one** heavy-queue job (`f1-seal-build-and-score`, 2167 s) to avoid a
   second queue wait; the build was not inspected before scoring.
3. The task named "E5 noise levels and 1 missing DT burst on the fresh faults/quiet windows": done on the base
   network only (5 seeds per level), not on the line / load variants.
4. Comparison "engine + R1–R3" uses the burst-level R2 of E1 (primary); R2e is not scored.

**Remaining limitations (state in the paper if used).** RMS 10 ms model, not EMT; no harmonics, so R5 is not
protection-grade inrush restraint (NPAG §16.9.2); the inrush envelope is exponential by construction while NPAG
§16.3 notes it is not strictly exponential; the switch-onto-fault set superposes inrush on the fault linearly and
computes the relay time from the fault current alone; one feeder topology; no field data. IEEE C37.91, IEEE 242,
IEEE 399, IEC 60034-12 and IEEE 1036 were not read (as E1).

## 11. Files

| File | What |
|---|---|
| `src/revision/f1_rules.py`, `f1_sets.py`, `f1_score.py`, `scripts/revision_f1.py` | Rules, sets, scoring, commands (frozen at cp1) |
| `scripts/revision_f1_describe.py` | After results, descriptive (§8, §7.7) |
| `tests/revision/test_f1_rules.py` | 14 unit tests |
| `preregistration.json` / `.md` | Pre-registration (cp1) |
| `dev/curves.json`, `dev/curves_before_r4_fix.json`, `dev/checks.json`, `dev/*/build_info.json` | Development data records |
| `sealed/generated.json`, `scored_once.json`, `labels_opened.json` | Integrity markers |
| `sealed/build_info.json`, `sealed/switching/switching_events.csv`, `sealed/sotf/windows.csv` | Sealed set records (records and documents are git-ignored) |
| `scores.json`, `criteria.json`, `results_tables.md`, `results.json` | Sealed results |
| `after_results_descriptive.json` | After results, descriptive |
| `references.md` | Sources read |
