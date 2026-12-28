# F7b: zone margin from the network model, IEEE 123-node feeder (round 2 of F7)

Technical report for the authors (not paper text). Package f7b of the paper-1010 revision; reviewer comment 6;
plan `results/final/revision/revision_fix_plan.md` section F7. Branch `revision/f7b-zone-margin`, from
`revision/integration` 66d9689.

**Status.** Round 2 of F7: an extension designed **after** the round-1 (f7) sealed results were seen. The round-1
result (verdict **FAIL** on C3; `results/revision/f7/criteria.json`) stays the result of record for f7; round 2 is
reported next to it. Every design choice was made on development data; the claim rests only on two new sealed
draws (`revision.f7b.sealed123`, `revision.f7b.sealed13`), generated after the pre-registration and scored once.

**Primary verdict: PASS** (round-1 criteria C1-C5 unchanged on the new 123-node draw, plus the no-regression
criterion N1 on the new 13-node draw; `CR` `verdict`, `failing` = []). **No secondary criterion** was added, so
there is no second verdict; no criterion is looser than in round 1.

**Interruption.** The build was interrupted by a machine shutdown (about 03:40 IST, 29 Dec) **after** cp1 and
**before** sealing. The sealed job had been queued but never started; it ran for the first time after the restart
(section 5).

## Short names

| Short name | File |
|---|---|
| `SL` | `results/revision/f7b/solution_log.md` (cause analysis and solution log, commit 249157a) |
| `PR` | `results/revision/f7b/preregistration.json` (readable: `preregistration.md`), commit 92f01e1, tag `revision-f7b-cp1` |
| `DC` | `results/revision/f7b/dev/curves.json` (development curves; key prefix `sets.<set>`) |
| `CR` | `results/revision/f7b/criteria.json` |
| `SC` | `results/revision/f7b/scores.json` (key prefix `scores.<n123|n13>`) |
| `ZC123`, `ZC13` | `SC` `scores.n123.zone_compare`, `scores.n13.zone_compare` (rules `frozen`, `f6_eps`, `f7b`) |
| `G11` | `results/revision/f7b/g11.json` (pre-registered G11 sweeps on the sealed draws) |
| `GX` | `results/revision/f7b/g11_ext_dev.json` (G11 extension on development data; not pre-registered) |
| `GEN` | `results/revision/f7b/sealed/generated.json` |
| `RS` | `results/revision/f7b/results.json` (headline numbers, copied from the files above) |
| `R1`, `R1C` | `results/revision/f7/report.md`, `results/revision/f7/criteria.json` (round 1) |

Proportions carry Wilson 95 % intervals (`evaluate.wilson`, keys `.lo`, `.hi`); differences carry paired bootstrap
95 % intervals (2000 resamples, streams `revision.f7b.zone.bootstrap.*`); p values are exact one-sided McNemar
(rule better than the baseline).

## 1. Cause analysis (summary of `SL` section 2)

Round 1 failed only C3: frozen engine zone 87 vs deepest-DT baseline 80, b 14, c 7, one-sided p 0.095 (`R1C`
`C3_zone_vs_baseline`). The cause was established on a new 123-node development draw (`revision.f7b.dev`, 300
faults + 20 quiet) and 13-node development data; the round-1 sealed draw was not read for design.

1. **The absolute margin does not scale with the feeder (method worse on this topology).** For a fault at bus k
   the dip of DT j relative to the deepest dip is r_jk = |Z1[j,k]| / |Z1[k,k]|. From these ratios each bus has an
   interval [lo_k, hi_k) of relative margins that answer its zone; the separation in pp is D x hi_k. The frozen
   engine (delta 1.75 pp) is right on 4 of 29 development faults with D x hi < 1.75 pp and 262 of 271 above
   (`DC` `sets.n123_dev.frozen_by_model_separation_pp`). Two kinds of faults sit there: high-resistance SLG faults
   with small LV dips (D 2.5-7 pp), and faults at the far end of the trunk, where relative separations are smallest
   (hi 0.026-0.034). The smallest relative separation is 0.0552 on the 13-node feeder and 0.0258 on the 123-node
   feeder (`DC` `sets.n13_tune_half.params.hi_min`, `sets.n123_dev.params.hi_min`). 33 of the 34 development
   errors of the frozen engine point upstream (`DC` `sets.n123_dev.frozen_error_direction`), as in round 1.
2. **The zone partition (rule Z) is not the problem.** For 298 of 300 development faults some threshold on the
   measured dips gives the true zone (`DC` `sets.n123_dev.oracle_resolvable`).
3. **F6's epsilon had a definition error at switch-fused DT-less buses.** At buses 160 and 152 F6's separation
   counts the DT just above as a competitor, giving s_min 0.0015 and eps 0.00075 (`R1` 7.2), i.e. the baseline in
   practice (252 vs 250 on development data; `DC` `sets.n123_dev.rules_vs_baseline.f6_eps`).
4. **The round-1 test was under-powered for the frozen engine's real effect.** Development effect of the frozen
   engine: 266 vs 250 (b 35, c 19); power of the round-1 test at n 100: 0.27 (`DC` `power_123.frozen_curve.100`).
5. **Criterion penalised something harmless?** Mostly no: the upstream answers are wrong zones under the
   pre-registered metric, and the baseline is legitimately strong on a lateral-heavy feeder. Hence no secondary
   criterion.

So round 1 failed because of (1) and (3) (the method is weaker on this topology) combined with (4) (low power); it
was not impossible by construction.

## 2. Solution log summary and design (`SL` sections 3-6; `PR` `rule`)

Candidates (all computed from the network model by a fixed procedure), development zone correct counts (`DC`
`sets.<set>.rules_vs_baseline.<rule>.k`; minimum accuracy over the five noise-free development sets `DC`
`selection.min_accuracy`):

| Candidate | 123 dev (300) | 13 tune half (100) | 13 base (150) | 13 lines x0.5 (150) | 13 lines x2 (150) | min accuracy |
|---|---|---|---|---|---|---|
| Baseline (deepest DT) | 250 | 57 | 94 | 96 | 96 | |
| Frozen engine (delta 1.75 pp) | 266 | 92 | 138 | 127 | 145 | 0.847 |
| F6 eps (0.5 x F6 s_min) | 252 | 99 | 149 | 147 | 149 | 0.840 |
| F6 corrected (0.5 x min_k hi_k) | 292 | 99 | 149 | 147 | 149 | 0.973 |
| Global eps | 288 | 99 | 149 | 147 | 149 | 0.960 |
| Scaled delta (1.75 pp x separation ratio) | 284 | 92 | 138 | 128 | 141 | 0.853 |
| Local, own interval middle | 294 | 98 | 145 | 144 | 148 | 0.960 |
| **F7b** | **297** | **99** | **149** | **147** | **149** | **0.980** |

**F7b rule** (`src/revision/f7b_zone.py` `answer_f7b`; frozen at cp1). From the solved network model: r_jk as
above; intervals [lo_k, hi_k); feeder separation s* = min_k hi_k (123-node 0.02579 at bus 93; 13-node 0.05525 at bus
675; `PR` `rule.values_123.s_star`, `rule.values_13.s_star`). For an event: D = deepest DT dip; walk the buses on the
deepest DT's path to the root, deepest first; candidate n uses eps_n = (lo_n + s*) / 2; the answer is the zone of
the first candidate whose set {DT: dip >= D (1 - eps_n)} has its most upstream common node in zone(n); fallback the
middle of [max lo, min hi]. Two dimensionless choices (lambda 0.5, competitor side capped at s*) were picked by the
pre-stated selection rule (largest minimum development accuracy) from a 4 x 4 grid [our choice]. It changes only the
zone answer of the frozen engine's first alert; detection and type are the frozen engine's.

**Sample size** (`PR` `sample_size`): smallest n with power >= 0.80 under the conservative development effect,
not below the round-1 n: 100 faults + 100 quiet (conservative power 0.909 at n 100; `PR`
`sample_size.power.conservative.curve.100`).

**Costs** (`SL` section 5): needs the network model at the control centre; relative margins shrink in pp with small
dips (noise sensitivity); residual errors on bolted SLG faults and LLG faults with near-total LV collapse.
**Not fixed** (`SL` section 6): LLG typed as LL; the baseline's strength on lateral-heavy feeders; one extra
topology, rule-Z zones, symmetric lines, RMS model; f7 stays FAIL.

## 3. Pre-registered criteria (`PR` `criteria_primary`)

| Criterion | Content (round-1 F7 definitions and thresholds unchanged; code `scripts/revision_f7.py evaluate_criteria`, called unchanged) |
|---|---|
| C1 | frozen engine detects 100/100 sealed 123-node faults |
| C2 | 0/100 quiet windows with an alarm and 0 false-positive alerts |
| C3 | zone accuracy of the **F7b** answer above the deepest-single-DT baseline on the same faults, exact one-sided McNemar p < 0.05 |
| C4 | 4-class type accuracy >= 81/100 |
| C5 | late or untyped first alerts <= 1 |
| N1 | new 13-node draw: F7b zone correct >= frozen engine zone correct on the same detected faults |
| Verdict | PASS if C1-C5 and N1 all pass |

The only change against round 1 is the zone rule scored in C3 (the object of round 2); C1, C2, C4, C5 are
properties of the unchanged frozen engine on the new draw. Comparisons pre-registered next to it: the frozen engine
(delta 1.75 pp) and the F6 eps rule under C1-C5 on the same draw, the F1 final rule set (descriptive), and the
round-1 sealed draw re-scored with F7b (seen data, descriptive).

## 4. Integrity record

| Step | When | Record |
|---|---|---|
| Solution log commit 249157a | 29 Dec 00:32 IST | `git show 249157a` |
| Pre-registration commit 92f01e1, tag `revision-f7b-cp1` | 29 Dec 01:00 IST (prereg file written 2026-12-28T19:29:17Z) | `PR` `written_utc`, `head` 249157a |
| Sealed job queued (behind f4b-score), never started | 29 Dec 01:00 IST | heavy-queue log `D:\Projects\SmartGrid\.git\revision_heavy.log` (`QUEUED f7b-seal-and-score (e6)` at 2026-12-29T01:00:08) |
| **Machine shutdown**; queue and agent killed | about 03:40 IST | heavy-queue log: last entry before the restart `END f5b-g11 (e2) rc=1073807364` at 03:39:20 |
| After restart: checked no sealed output, no `scored_once.json` / `labels_opened.json`, no code change since the tag (`git diff revision-f7b-cp1 -- scripts src` empty) | 29 Dec ~03:45 IST | this report |
| Same command re-queued (`f7b-seal-and-score`), started after 1380 s wait | 04:08:24 IST | heavy-queue log |
| Sealed job: `check_prereg` (tag exists, no code change since the tag, guard PASS, no earlier sealed marker); draws started | 2026-12-28T22:38:32Z (04:08 IST) | `GEN` `started_utc`, `prereg_commit` 92f01e1…, `previous` null |
| Both draws built (123-node: 17 200 documents, 100 faults + 100 quiet, 0 not cleared, 0 class mismatches; 13-node: 2 800 documents, 100 faults, 0 / 0) | 22:41:04Z | `GEN` `built_utc`, `n123`, `n13` |
| Labels opened; scored once | 22:41:04Z; 22:41:28Z | `labels_opened.json` `opened_utc`; `scored_once.json` `scored_utc` (`previous_attempt` null, `correction` null, `prereg_commit` 92f01e1…) |
| G11 sweeps (same job, after the primary scoring); job end | 04:20:17 IST, 713 s | `G11` `run_s` 703 s; heavy-queue log |

Before cp1 the pipeline had been exercised on throw-away streams `revision.f7b.dryrun.*` written outside the
repository (`PR` `sealed_sets.streams_used_before`). Realised sealed type mix (`GEN` `n123.type_mix`): LL 31, LLG 27,
SLG 25, 3PH 17; 13-node: 3PH 32, LLG 26, LL 21, SLG 21 (`GEN` `n13.type_mix`).

## 5. Results (sealed draws, scored once)

### 5.1 Primary criteria (`CR` `primary`)

| Criterion | Value | Result |
|---|---|---|
| C1 detection | 100/100 [0.963, 1.000] | PASS |
| C2 quiet | 0/100 [0.000, 0.037], 0 false-positive alerts | PASS |
| C3 zone vs baseline (F7b) | **98/100** [0.930, 0.994] vs **86/100** [0.779, 0.915]; b 12, c 0; one-sided p **0.00024** | PASS |
| C4 type | 89/100 [0.814, 0.937] | PASS |
| C5 late / untyped | 0 / 0 | PASS |
| N1 13-node no regression | F7b 99 vs frozen 92 (n 100) | PASS |
| **Verdict** | | **PASS** |

Keys: `CR` `primary.n123_C1_C5_f7b.C1_detection.value`, `.C2_quiet.value`, `.C2_quiet.false_positives`,
`.C3_zone_vs_baseline.zone`, `.baseline`, `.mcnemar`, `.p_one_sided`, `.C4_type.value`, `.C5_late_untyped`;
`primary.N1_no_regression_13node`; `verdict`, `failing`.

### 5.2 Frozen engine, F6 eps and F7b side by side (same first alerts)

123-node sealed draw (`ZC123` `rules.<rule>`; baseline `ZC123` `baseline`):

| Rule | Zone correct | Minus baseline [95 % CI] | b / c vs baseline | one-sided p | vs frozen (rule-only / frozen-only) | C1-C5 verdict |
|---|---|---|---|---|---|---|
| Baseline (deepest DT) | 86 [0.779, 0.915] | | | | | |
| Frozen engine (delta 1.75 pp) | 86 [0.779, 0.915] | 0.00 [-0.09, +0.10] | 11 / 11 | 0.584 | | **FAIL** (C3) |
| F6 eps (0.00075) | 87 [0.790, 0.922] | +0.01 [0.00, +0.03] | 1 / 0 | 0.500 | 11 / 10 | **FAIL** (C3) |
| **F7b** | **98** [0.930, 0.994] | **+0.12** [+0.06, +0.19] | **12 / 0** | **0.00024** | **12 / 0** (p 0.00024) | **PASS** |

Keys: `.accuracy`, `.vs_baseline.point`, `.vs_baseline.ci95`, `.vs_baseline.mcnemar`,
`.vs_baseline.mcnemar_one_sided_p_engine_better`, `.vs_frozen`; verdicts `CR`
`comparisons.n123_C1_C5_frozen_engine.verdict`, `comparisons.n123_C1_C5_f6_eps.verdict`, `primary.n123_C1_C5_f7b.verdict`.

13-node sealed draw (`ZC13`):

| Rule | Zone correct | Minus baseline [95 % CI] | b / c vs baseline | one-sided p | vs frozen |
|---|---|---|---|---|---|
| Baseline | 60 [0.502, 0.691] | | | | |
| Frozen engine | 92 [0.850, 0.959] | +0.32 [+0.21, +0.44] | 38 / 6 | 4.7e-07 | |
| F6 eps (0.0276) | 99 [0.946, 0.998] | +0.39 [+0.29, +0.49] | 40 / 1 | 1.9e-11 | 7 / 0 |
| **F7b** | **99** [0.946, 0.998] | +0.39 [+0.29, +0.48] | 40 / 1 | 1.9e-11 | **7 / 0** (p 0.0078) |

On the 13-node draw F7b and F6 eps give the same answers (as on every 13-node development set, `SL` section 4).
C1-C5 on the 13-node draw (descriptive): PASS for both F7b and the frozen engine (`CR`
`comparisons.n13_C1_C5_f7b_descriptive`, `n13_C1_C5_frozen_descriptive`).

### 5.3 Round 1 vs round 2

| Draw | Status | Frozen engine | F6 eps | F7b | Baseline | Verdict (C1-C5) | Source |
|---|---|---|---|---|---|---|---|
| Round-1 sealed `revision.f7.faults` | result of record for f7 | 87 (b 14, c 7, p 0.095) | 82 (F1 final rule set) | - | 80 | **FAIL** (C3) | `R1C` `C3_zone_vs_baseline`; `R1` 7.2 |
| Round-1 sealed, re-scored with F7b (**seen data, descriptive, no claim**) | descriptive | 87 (p 0.095) | 82 (b 2, c 0, p 0.25) | 98 (b 18, c 0, p 3.8e-06) | 80 | - | `G11` `round1_sealed_rescored_descriptive` |
| **Round-2 sealed `revision.f7b.sealed123`** | **claim of round 2** | 86 (b 11, c 11, p 0.584) | 87 (b 1, c 0, p 0.5) | **98** (b 12, c 0, p 0.00024) | 86 | frozen **FAIL**; F6 **FAIL**; **F7b PASS** | `ZC123`; `CR` |

Note that the frozen engine scored no better than the baseline on the new draw (86 vs 86), where round 1 had +7: the
frozen engine's effect on this feeder is small (development +16/300) and varies from draw to draw. The re-scored
round-1 draw is the draw that motivated round 2 and is reported only for comparison.

### 5.4 Errors (`ZC123` `per_fault`, `ZC13` `per_fault`; `rules.<rule>.error_direction`)

- **F7b, 123-node: 2 errors.** Fault 12049 (bus 91, zone Z31, LLG, Rf class 20 ohm, D 99.2 pp) answered Z29, one
  trunk step upstream (zone set Z29, Z31); fault 12095 (bus 2, zone Z02, SLG 0 ohm, D 41.9 pp) answered Z08, wrong
  branch (zone set Z05, Z08, Z17). Both are of the kinds predicted on development data (bolted SLG, LLG with
  near-total LV collapse; `SL` section 5).
- **F7b, 13-node: 1 error.** Fault 14065 (bus 684, zone G, SLG 0 ohm, D 33.2 pp) answered E (upstream; set E, G),
  the bolted-SLG kind named in `SL` section 3. F6 eps makes the same error.
- **Frozen engine, 123-node: 14 errors, all upstream** (`ZC123` `rules.frozen.error_direction`). Seven are SLG
  faults with Rf class 50 ohm and D 2.6-6.6 pp (12009, 12019, 12023, 12048, 12053, 12055, 12097); the others
  include far-end trunk / lateral faults (buses 91, 95, 97, 197) and bolted SLG faults. F7b answers 12 of the 14
  right. The baseline's 14 errors are 13 downstream and 1 wrong branch (`SC`
  `scores.n123.frozen_engine.zone.baseline_error_direction`).
- **Frozen engine, 13-node: 8 errors, all upstream**, 6 of them SLG Rf 20-50 ohm (D 4.3-11.8 pp); F7b answers 7 of
  the 8 right (the 8th is 14065 above).
- **Fallbacks:** 0 on both draws (`ZC123` / `ZC13` `f7b_fallbacks`). **Zone set** (descriptive): single zone 96/100
  and 97/100, true zone in the set 99/100 and 100/100, mean size 1.05 and 1.03 (`.f7b_zone_set_descriptive`).

### 5.5 Other quantities of the frozen engine on the new draws (`SC` `scores.<net>.frozen_engine`)

- **Type:** 89/100 on both draws; all 11 errors on each draw are LLG typed LL (`type.ll_llg_confusion`; LLG
  16/27 and 15/26, `type.per_type_accuracy`), the same weakness as round 1 and the 13-node results; not addressed.
- **Detection path:** smallest head rho of a no-dip fault 2.19 (123-node, fault 12055; 11 no-dip faults, all
  detected) and 2.88 (13-node) against rho* 2.0 (`rho`, `no_dip`). All faults cleared; 123-node t_clear
  0.239-0.875 s, phase element 63, earth-fault element 37 (`simulated_clearing`).
- **delta sweep of the frozen engine on the new 123-node draw** (descriptive, pre-registered as such in round 1's
  scoring code; `SC` `scores.n123.frozen_engine.zone_delta_sweep_descriptive`): 0.25 pp 89, 0.50 91, **0.75 93**,
  1.00 92, 1.25 91, 1.50 87, **1.75 86**, 2.00 82, 3.00 79. Even the best delta of the grid on this draw (93) stays
  below F7b (98). On the 13-node draw: 1.00 pp 93, 1.75 pp 92 (`scores.n13.frozen_engine.zone_delta_sweep_descriptive`).
- **F1 final rule set** (descriptive, `SC` `scores.n123.f1_final_rule_set_descriptive`): detection 100/100, quiet
  0/100, type 89/100, single zone answer 87/100, zone coverage 75/100 with 75/75 right on covered faults, zone-set
  accuracy 99/100 (`zone`, `f6.zone_coverage`, `f6.zone_accuracy_on_covered`, `f6.zone_set_accuracy`).

## 6. G11: modelling assumptions swept until they break

F7b relies on (a) the network model (line impedances) at the control centre, (b) measured dips close to the model
ratios (meter noise), (c) the pre-fault load. Breaking rule (pre-registered, `PR` `g11.breaking_point`): F7b no
longer beats the baseline at one-sided p < 0.05, or falls below the frozen engine. Summaries and the breaking points
are in `RS` `g11` (written by `scripts/revision_f7b_results.py` from `G11`).

### 6.1 Pre-registered sweeps on the sealed 123-node draw (`G11`)

**Model line lengths x f (data unchanged)** (`G11` `model_line_factor.<f>`; baseline 86, frozen 86 in every row):

| f | 0.25 | 0.5 | 0.67 | 0.8 | 0.9 | **1** | 1.1 | 1.25 | 1.5 | 2 | 4 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| F7b correct | 95 | 98 | 99 | 99 | 99 | **98** | 98 | 97 | 97 | 96 | 94 |
| b / c vs baseline | 9/0 | 12/0 | 13/0 | 13/0 | 13/0 | 12/0 | 12/0 | 12/1 | 12/1 | 12/2 | 9/1 |
| p | 0.0020 | 0.00024 | 0.00012 | 0.00012 | 0.00012 | 0.00024 | 0.00024 | 0.0017 | 0.0017 | 0.0065 | 0.011 |
| s* | 0.0127 | 0.0194 | 0.0222 | 0.0239 | 0.0249 | 0.0258 | 0.0266 | 0.0275 | 0.0287 | 0.0303 | 0.0198 |

No break in 0.25-4 (`RS` `g11.breaking_points.model_line_factor_down`, `_up`: `first_breaking` null).

**Per-line model error x (1 + sigma N(0,1)), clipped at 0.1** (`G11` `model_line_sigma.<sigma>_s<seed>`): F7b correct
99/99/98 (sigma 0.1), 99/97/99 (0.2), 99/99/99 (0.3), **99/94/89 (0.5)**. At sigma 0.5 seed 2 (s* 0.0044, against
0.0258 nominal) F7b gives 89 vs baseline 86, b 3, c 0, p 0.125: **breaks** (p rule); it stays above the frozen
engine (86). Breaking point on the sealed draw: **sigma 0.5** (1 of 3 seeds; `RS`
`g11.breaking_points.model_line_sigma`).

**Measurement noise (E5 model) on the sealed records** (`G11` `noise_123.<level>`; the frozen engine is re-run on
the noisy documents):

| Noise % | 0.1 | 0.25 | 0.5 | 1 | 2 | 5 |
|---|---|---|---|---|---|---|
| Detected | 100 | 100 | 100 | 100 | 100 | 100 |
| Quiet windows with alarm | 0 | 0 | 0 | 0 | **13** | **100** |
| Baseline | 86 | 86 | 85 | 84 | 79 | 76 |
| Frozen | 85 | 86 | 84 | 83 | 80 | 79 |
| F6 eps | 87 | 87 | 86 | 84 | 79 | 77 |
| F7b (b / c, p) | 98 (12/0, 0.00024) | 97 (11/0, 0.00049) | 96 (11/0, 0.00049) | 94 (10/0, 0.00098) | 87 (10/2, 0.019) | 83 (8/1, 0.020) |

F7b's zone claim does not break up to 5 % noise; its margin over the baseline shrinks from +12 to +7. The
**system** breaks first through the frozen engine's quiet-window security (C2): 13/100 quiet windows alarm at 2 %,
100/100 at 5 % (`noise_123.<level>.quiet_windows_with_alarm`). 13-node sealed records (`G11` `noise_13`): F7b 98 vs
frozen 91 at 0.5 %, 95 vs 93 at 2 %, both p < 1e-8 vs baseline (`RS`
`g11.breaking_points.noise_13_no_regression`: F7b >= frozen at both levels).

**Load x 1.3 (events re-simulated, model at nominal load)** (`G11` `load_x1.3`): F7b 96 vs baseline 86, b 12, c 2,
p 0.0065; frozen 85, F6 eps 86. Holds.

### 6.2 Extension beyond the pre-registered grid (development data; not pre-registered)

Written after the sealed results were seen, because the pre-registered grid reached no breaking point for the
uniform line factor and only one seed at sigma 0.5 for the per-line error. Run on the 123-node **development** draw
(300 faults; frozen engine 266, baseline 250, F7b 297 at the nominal model; `GX` `nominal`), so the opened sealed
draw is not re-scored; model perturbation only (data unchanged), same code path as the pre-registered sweep
(`scripts/revision_f7b_g11_ext.py`; streams `revision.f7b.g11ext.lines.<sigma>.<seed>`, bootstrap
`revision.f7b.g11ext.dev.bootstrap`; heavy-queue job `f7b-g11-ext-dev-2`, 281 s, `GX` `run_s`). Same breaking rule;
with n 300 the p rule is easier to meet than at n 100, so on this draw the binding condition is "F7b below the frozen
engine" (266).

**Uniform model line factor** (`GX` `line_factor.<f>.f7b.k`, `.s_star`):

| f | 0.05 | 0.1 | 0.15 | 0.2 | 0.25 | 0.33 | 0.5 | 0.67 | 0.8 | 0.9 | 1 | 1.1-2 | 4 | 6, 8, 12, 16 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F7b correct (of 300) | **255** | **261** | 273 | 280 | 283 | 288 | 292 | 295 | 296 | 298 | 297 | 296 | 285 | model load flow does not converge |
| s* | 0.0027 | 0.0054 | 0.0079 | 0.0104 | 0.0127 | 0.0153 | 0.0194 | 0.0222 | 0.0239 | 0.0249 | 0.0258 | 0.0266-0.0303 | 0.0198 | - |

Breaks (F7b < frozen 266) at **f = 0.1** going down (`GX` `summary.line_factor_down.first_breaking_prereg_rule`);
no break going up to 4; from f = 6 the perturbed model network has no load-flow solution
(`summary.line_factor_model_not_solved`), so the upward axis ends at the model's physical limit rather than at a
break.

**Per-line model error, 10 seeds per sigma** (`GX` `summary.line_sigma.<sigma>`):

| sigma | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.75 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| F7b correct, min / median / max | 296 / 297 / 298 | 295 / 296.5 / 298 | 291 / 295 / 298 | 253 / 287 / 296 | 267 / 284.5 / 297 | 253 / 265.5 / 295 | 253 / 260.5 / 295 | 253 / 258 / 269 |
| seeds breaking (of 10) | 0 | 0 | 0 | **1** | 0 | **5** | 6 | 9 |

First sigma with a breaking seed: **0.4**; first with half the seeds breaking: **0.6** (`GX`
`summary.line_sigma_first_any_seed_breaking`, `line_sigma_first_half_seeds_breaking`). No setting brings F7b to or
below the baseline (minimum 253 vs 250; `seeds_f7b_le_baseline` 0 everywhere, `first_f7b_le_baseline` null).

**What breaks it.** Across both axes, every breaking setting has a model separation s* of at most 0.0054 (23
settings), against 0.0258 for the true model; every setting with a larger s* holds; between 0.0044 and 0.0054 the
outcome is mixed, and the settings that hold there score 266-271, i.e. at the frozen engine's level (`GX` `line_factor.*.s_star`,
`line_sigma.*.s_star`, `.breaks_prereg_rule`). The same holds on the sealed draw: the one breaking seed there
(sigma 0.5, seed 2) has s* 0.0044 (`G11` `model_line_sigma.0.5_s2.s_star`). So F7b breaks when the model
**under-states the feeder's smallest zone separation by a factor of about 5 or more**: the margin then shrinks
toward zero and the rule degrades toward the deepest-DT baseline. A uniform error in line lengths moves s* only
slowly (f 0.25 still gives s* 0.0127); per-line errors of 40 % or more can make one short line's separation collapse.

**Breaking points (summary).**

| Assumption | Sealed draw, pre-registered grid | Development extension |
|---|---|---|
| Model line lengths, uniform x f | none in 0.25-4 | f = 0.1 (down); none up to 4; no model solution from 6 |
| Model line lengths, per line (1 + sigma N) | sigma 0.5 (1 of 3 seeds) | sigma 0.4 (1 of 10 seeds); sigma 0.6 (5 of 10) |
| Measurement noise (E5) | none for the F7b zone claim up to 5 %; system C2 breaks at 2 % (frozen engine) | not extended |
| Pre-fault load x 1.3 | holds | not extended |

## 7. Negative and limiting results

1. **The frozen engine does not transfer on zone**: on the new draw it ties the baseline (86 vs 86, p 0.58), so its
   round-1 FAIL is confirmed on fresh data (`CR` `comparisons.n123_C1_C5_frozen_engine`). F6 eps also fails C3
   (87 vs 86).
2. **The pass rests on a model-derived margin**: F7b needs the feeder's impedance model. With per-line model errors
   of sigma 0.5 one of three seeds lost significance on the sealed draw (section 6.1); on development data a seed
   breaks from sigma 0.4 and half the seeds from sigma 0.6, and a uniform under-statement of line lengths breaks it
   at f 0.1 (section 6.2). The rule degrades when the model under-states the smallest zone separation by a factor of
   about 5. How accurate utility line data are was not checked against any source.
3. **Noise**: F7b's margin over the baseline halves between 0 and 5 % noise; at 2 % the frozen engine itself raises
   alarms in 13/100 quiet windows (C2 would fail), so F7b's zone advantage is only usable where detection holds.
4. **Residual errors** on bolted SLG and LLG faults with near-total LV collapse (2/100 and 1/100), as predicted on
   development data.
5. **Type**: 11/27 LLG typed LL on the 123-node draw; unchanged, and not part of F7b.
6. **The baseline is strong** on this feeder (86/100); the margin F7b adds is 12 faults out of 100, all from 12
   discordant pairs.
7. The 13-node no-regression check (N1) compares F7b with the frozen engine, which F7b beats; F7b and F6 eps are
   identical on the 13-node feeder, so N1 says nothing new about F6.

## 8. Deviations

1. **Machine shutdown.** The build was interrupted by a machine shutdown after cp1 and before sealing; the sealed
   job had only been queued. After the restart the absence of sealed outputs and markers and the absence of code
   changes since the tag were checked, and the same pre-registered command ran for the first time (section 4).
   Nothing frozen at cp1 was changed and cp1 was not re-tagged.
2. **G11 extension (section 6.2)** was added after the sealed results were seen, because the pre-registered grid did
   not reach a breaking point for the uniform line factor and for noise. It runs on development data only (the
   opened sealed draw is not re-scored) and is descriptive.
3. A bootstrap stream `revision.f7b.g11ext.timing` was used once on development data for a timing check of the
   extension (no number reported from it). The first queued run of the extension (`f7b-g11-ext-dev`) stopped at
   f = 6 because the perturbed model network had no load-flow solution; the script was changed to record such
   settings as "model not solved" and re-run in full (`f7b-g11-ext-dev-2`); its output replaced the partial log,
   and the rows both runs computed (nominal, f 0.05-4) are identical in the two logs.
4. `scripts/revision_f7b_results.py` (summary and breaking points) and `scripts/revision_f7b_g11_ext.py` were
   written after cp1; they read result files and development data and change no score.

## 9. Remaining limitations

One extra topology (a public test feeder re-based by the platform's rules); zones by rule Z; symmetric line models;
RMS 10 ms quasi-steady model; no field data; sealed draws of 100 faults each; the zone claim needs the network model
at the control centre; F7b's lambda and cap are [our choice], selected on development data.

## 10. Tests run

- New: `tests/revision/test_f7b.py` 11 passed; `tests/revision/test_f7b_results.py` 2 passed.
- Engine tests of the code used: `tests/revision/test_f7.py`, `tests/analytics/test_fault_engine.py`,
  `test_zones.py`, `test_evaluate.py`, `tests/revision/test_f1_rules.py`, `test_e6_perturb.py`: 68 passed, 1 skipped.
- No full suite. `scripts/revision_guard.py check`: PASS before every commit.

## 11. Files

| File | What |
|---|---|
| `src/revision/f7b_zone.py`, `src/revision/f7b_data.py`, `scripts/revision_f7b.py` | Rule, model margins, draws, scoring (frozen at cp1) |
| `scripts/revision_f7b_results.py` | Writes `results.json` and the G11 breaking points from the result files |
| `scripts/revision_f7b_g11_ext.py` | G11 extension on development data (`g11_ext_dev.json`) |
| `tests/revision/test_f7b.py`, `tests/revision/test_f7b_results.py` | Unit tests |
| `solution_log.md`, `preregistration.json` / `.md`, `references.md` | Cause analysis and solution log, pre-registration, sources |
| `dev/curves.json`, `dev/build_info.json`, `dev/answers_*.csv` | Development evidence |
| `sealed/generated.json`, `labels_opened.json`, `scored_once.json` | Integrity markers |
| `sealed/n123/events.csv`, `sealed/n123/sim.csv`, `sealed/n123_load_x1.3/sim.csv`, `sealed/n13/events.csv` | Sealed events and simulation records (documents, records and parquet tables git-ignored) |
| `criteria.json`, `scores.json`, `g11.json`, `g11_ext_dev.json`, `results.json` | Results |
| `seal_and_score.log`, `g11_ext_dev.log` | Job output (git-ignored, local) |
