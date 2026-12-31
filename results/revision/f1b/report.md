# F1b (round 2 of F1 + F6): noise-split fix of the fault rules, new fuse / self-extinguishing cases (technical report for the authors)

Round-2 fix package f1b of the paper-1010 revision (reviewer comment 5; plan
`results/final/revision/revision_fix_plan.md` sections 0, F1, F6). Branch `revision/f1b-noise-split`, created from
`revision/integration` 66d9689. Dataset v2 only. Technical record for the authors, not paper text.

**Verdicts (read first).** On the new sealed set (streams `revision.f1b.*`, generated once after cp1, scored once):

| Verdict | Criteria | F1b rule set (round 2) | Round-1 final rule set on the same new set | Round 1, result of record (round-1 sealed set) |
|---|---|---|---|---|
| **Primary** (round-1 criteria C1-C7 **unchanged**, every run incl. the five 5 % noise runs) | F1 rules = C1, C2, C3, C4, C7 | **PASS** | FAIL (C7) | FAIL (C7) |
| | F6 zone / type = C5, C6 | **PASS** | FAIL (C6) | FAIL (C6) |
| Extended (primary + C8 new fuse / self-extinguishing cases not lost + C9 switching with noise; stricter, sets round 1 did not have) | F1 rules | **PASS** | FAIL (C8: 51 of 160 lost) | not tested |
| | F6 zone / type | **PASS** | FAIL (C6) | not tested |

Sources: `CR` `verdict.primary`, `verdict.extended`, `verdict.round1_method_on_new_set_primary`, `extended.<f1b|f1>`;
round 1: `results/revision/f1/criteria.json` `criteria.verdict`. **No secondary criterion was added and no criterion
was relaxed**: the extended criteria C8 and C9 are additions on new sets, never a replacement of C1-C7.

Two qualifications that belong next to the PASS (details in sections 6 and 8): (1) C6 passes at 5 % noise with
**zero margin**, because F1b returns the frozen engine's own type decision (by design, `SL` section 3.2); F1b does
not improve LL / LLG typing, it stops making it worse. (2) The G11 sweeps break F1b at white noise of 10 %
(persistence capped at m_max = 8), at AR(1) correlated noise rho = 0.8 at 5 % (the noise estimator under-reads
correlated noise), for inrush time constants >= 1.5 s or <= 0.03-0.05 s, and for faults shorter than 20 ms.

**Status of these results.** Round 2 is an **extension designed after the round-1 (f1) sealed results were seen**.
The round-1 result (`results/revision/f1/report.md`, tag `revision-f1-cp1`, verdict F1 FAIL / F6 FAIL) **stays the
result of record for f1**; round 2 is reported next to it. The round-1 sealed sets were used only to understand the
failure mechanism (section 1). Every design choice was fixed on development data (round-1 development sets and new
draws on streams `revision.f1b.dev.*`) and committed with the sealed-set generators, scoring code and criteria
before any round-2 sealed set existed (tag `revision-f1b-cp1` on `95ce404`). The claim of improvement rests only on
the new sealed set (streams `revision.f1b.*`), generated once after cp1 and scored once.

Short names: `SL` = `results/revision/f1b/solution_log.md`; `PR` = `results/revision/f1b/preregistration.json`
(readable copy `preregistration.md`); `CA` = `cause/cause_analysis.json`; `AG` = `cause/aggregate.json`; `DC` =
`dev/curves.json`; `SC` = `results/revision/f1b/scores.json` (keys under `scores.`); `CR` =
`results/revision/f1b/criteria.json`; `RT` = `results/revision/f1b/results_tables.md` (generated from `SC` and
`CR`); `BI` = `sealed/build_info.json`; `R1CR` = round-1 `results/revision/f1/criteria.json`. All paths below are
relative to `results/revision/f1b/` unless they start with `results/`. Proportions carry Wilson 95 % intervals.

## 0. Interruption record (read first)

The package was built by an agent that was killed when the machine shut down at about 03:40 IST on 29 Dec 2026.
State found by the continuing agent (`git log --oneline 66d9689..HEAD`, `git tag`, `git status`,
`git diff revision-f1b-cp1 -- scripts src`, heavy-queue log):

- Steps 1-3 were committed: `037ec19` (cause analysis, development curves, solution log) and `95ce404`
  (pre-registration), tag `revision-f1b-cp1` on `95ce404`; working tree clean; no change to `scripts/` or `src/`
  since the tag.
- The sealed job `f1b-seal-build-and-score` had been **queued** at 01:53:47 IST but **never started** (heavy-queue
  log: QUEUED, no START; `seal_and_score.log` held only the "queued behind f5b-run" line). No `sealed/` folder,
  no `scored_once.json`, no `labels_opened.json` existed: no sealed stream had been drawn.
- The continuing agent re-ran the new F1b tests and the round-1 F1 tests (26 passed) and the engine tests of the
  fault engine, E1 switching and E5 perturbation (38 passed), then queued exactly the pre-registered command
  (`seal-build && score --workers 6 && tables`) at 03:45:32 IST. It started at 04:20:17 IST after two other
  packages' jobs (heavy-queue log), so **the sealed job ran for the first time after the restart**; nothing that
  cp1 froze was changed.

## 1. Cause analysis (why round 1 failed; full text `SL` section 1)

Round 1 failed C7 (untyped, F1 verdict) and C6 (type, F6 verdict), each only on the five 5 % noise runs; every
other criterion held on all 35 runs (`R1CR` `criteria.C7_late_untyped.per_run.noise_5_s<k>`: untyped 14, 8, 12,
13, 11 vs frozen 0; `criteria.C6_type.per_run.noise_5_s<k>`: type set accuracy 74, 78, 74, 70, 73 vs frozen 84, 85,
80, 87, 87). `scripts/revision_f1b.py cause` re-ran the round-1 rule set and the frozen engine on those five sealed
documents (descriptive use of opened data, to find the mechanism only).

| Failed criterion | Mechanism (evidence) | Kind of failure |
|---|---|---|
| C7 untyped | R4 with m = 2 leaves occasional 2-sample noise runs at 5 % i.i.d. noise. The engine gives each burst one onset and one end and represents the dip by its FIRST run, so a residual noise dip in a DT's 0.5 s pre-trigger window becomes that DT's whole detection, opens an event of its own before the fault, and is the scored (untyped) first alert. All 58 untyped first alerts end before the record's trigger sample (`AG` `split_events_ending_before_trigger`, `untyped_first_alerts_f1`); 54 of 58 are one DT meter with no head meter (`CA` `runs.<run>.split_first_event_single_dt_no_head`); in all 58 the split DT's real fault dip is missing from the fault event (`AG` `split_meter_missing_from_the_fault_event`). The frozen engine (m = 1) has noise crossings all through every burst, so all bursts overlap into one event that holds the head. | **The method is worse** (a real defect of R4 + first-run representation at high noise) |
| C6 type, part 1 | The same split: an untyped first alert counts as a wrong type; it alone costs 11, 8, 9, 11, 11 faults (`AG` `type_lost_to_the_split_f1`) | Method worse |
| C6 type, part 2 | Round 1 changed the type estimator as a side effect of R4 (m-sample persistent fault current instead of the engine's highest post-trigger sample). On the head event, round 1 minus frozen = 0, +1, +3, -6, -4 (`AG` `head_event_type_f1_minus_frozen`); only LL / LLG decisions differ (`AG` `non_two_phase_types_identical` = true); 18 of 31 LLG faults sit at or below the frozen balance tolerance on clean data (`AG` `llg_clean_balance_at_or_below_tol`); pooled flips 11 for round 1 vs 17 against, sign test p = 0.345 (`AG` `ll_llg_flips_pooled`) | **The criterion penalised a difference not shown to be worse**: two equally noisy estimators near a threshold; a per-run "not worse than frozen" test on five runs fails with high probability for either. Not passable reliably by construction unless the type decision IS the frozen one. Not used as a reason to relax C6. |

Other round-1 weaknesses addressed (task items a-d, `SL` section 1.3): (a) R5 stops recognising inrush at
tau >= 0.5 s (tau_break 0.39 s; NPAG section 16.3 p. 275 gives up to 1.0 s); (b) the round-1 switch-onto-fault set
could not lose a fault by construction (every fault breaker-cleared; R5 never removes a rise whose breaker opens);
(c) switching was scored clean only; (d) R4 with m = 2 passes 2-sample capacitor transients.

## 2. Solution log summary (`SL` sections 2-6, written and committed in `037ec19` before the pre-registration)

All choices were made on development data by selection rules written in `scripts/revision_f1b.py` before any F1b
development curve existed (`DC` `selection_rules`).

| Cause | Candidates (development evidence, `DC` key) | Chosen | Cost / what it does not fix |
|---|---|---|---|
| Split at 5 % noise (C7, C6 part 1) | fixed m = 2-6; R4a noise-adaptive m with alpha 1e-2 / 1e-3 / 1e-4; R8 ignore pre-trigger runs; merge rule (not implemented: needs new thresholds and leaves the split DT's dip lost) (`stages.A.rows`) | **R4a, alpha = 1e-4, m in [2, 8]**: 0, 0, 0 quiet alarms and 0 untyped at 5 % on development data, mean m 2.0 at 0.5 % and 6.87 at 5 %, no development new case lost; fixed m = 5 / 6 gave the same at 5 % but lost 5 short self-extinguishing faults | decision latency about 70 ms at 5 % noise (20 ms at <= 0.5 %); assumes i.i.d. Gaussian noise; faults shorter than m samples lost |
| LL / LLG flips (C6 part 2) | type source persistent / frozen x ambiguity flag round-1 / noise-scaled / none (`stages.B`, `stages.B2`) | **T1: frozen type quantities, no LL / LLG flag** (only candidate with min margin >= 0 over the 22 development fault runs) | no improvement of LL / LLG typing; no type ambiguity output |
| (b) self-extinguishing / fuse-cleared faults removed by R5 | R5c continuity ratio r 0.3 / 0.5 / 0.7 (`stages.C.rows`) | **R5c, r = 0.7**: new-case losses 20 of 60 (round-1 R5) -> 0 | an inrush with an abrupt end would alarm |
| (a) slow inrush | R5s second window (T 50-200 ms x tau 1.0-1.5 s) (`stages.D.rows`) | **R5s T = 50 ms, q = 0.9512 (tau 1.0 s)**: stress inrush alarms at tau >= 0.5 s 33 -> 0 of 36 | a fault decaying smoothly with tau <= 1 s and no abrupt end would be removed |
| (d) capacitor transients | R9 capacitive rule 0.5 / 1 / 2 pp (`stages.E.rows`) | **R9, 0.5 pp** (capacitor stress alarms 20 -> 0) | a fault depressing no voltage by > 0.5 pp would be removed |
| (c) switching with noise | scored, no rule change | development switching at 5 %: S1 still 21 / 30 per run | inrush at 5 % noise still alarms |

Stated in advance as **not fixed** (`SL` section 5): LL / LLG accuracy itself; inrush at 5 % noise; correlated
noise; faults shorter than m; smooth self-extinguishing faults; RMS model, one feeder, no field data.

## 3. Design (frozen at cp1; `PR` `f1b_rule_set`)

F1b = the round-1 final rule set (frozen engine + R1-R3 + R2x + R4-R7 + F6 zone, `src/revision/f1_rules.py`
unchanged, zone logic unchanged) with these changes (`src/revision/f1b_rules.py`):

| Option | Frozen value | What it does |
|---|---|---|
| R4a `m_mode = adaptive` | alpha = 1e-4, m_min = 2, m_max = 8 | per burst, m = smallest value with n x p^m <= alpha, p = per-sample probability of crossing the IS 17036 dip (90 %) / swell (110 %) threshold under Gaussian noise of the level estimated from the burst's own 50 pre-trigger samples (1.4826 x MAD of first differences / sqrt 2) |
| T1 `type_source` | frozen | type step reads the frozen engine's fault quantities of the head burst |
| `b_type_mode` | none | no LL / LLG ambiguity output |
| R5c `r5_abrupt` | 0.7 (tau_min 0.05 s) | R5 may call a rise a transient only if its excess current never drops abruptly |
| R5s `r5_slow` | (50 ms, 0.9512) | second decay window, tau_break 1.0 s |
| R9 `cap_dv_pp` | 0.5 pp | a head rise with no phase voltage more than 0.5 pp below pre-trigger at any meter is capacitive |
| R8 `pretrigger` | off | (candidate not chosen) |

## 4. Criteria (`PR` `criteria`; verbatim in `preregistration.md`)

- **Primary**: the round-1 criteria C1-C7 with the round-1 definitions, the round-1 thresholds (zone coverage
  0.55, type coverage 0.85) and the round-1 criteria code (`scripts/revision_f1.py` `evaluate_criteria`, called
  unchanged by `scripts/revision_f1b.py` `evaluate_all` with 'final' = F1b), every run including the five 5 % noise
  runs. Verdict F1 rules = C1, C2, C3, C4, C7; F6 = C5, C6.
- **Extended** (additions on sets round 1 did not have; never a replacement): C8, no new-case window (fuse-cleared or
  self-extinguishing) detected by the frozen engine is lost; C9, on every noisy switching run and every switching
  type, F1b has no more alarm windows than engine + R1-R3.
- **No secondary criterion** was registered; no round-1 criterion was changed or loosened.

## 5. Sealed sets: order of events and sizes

| Step | When | Record |
|---|---|---|
| Pre-registration commit `95ce404`, tag `revision-f1b-cp1` | 01:53:32 IST 29 Dec | `git show revision-f1b-cp1` |
| Machine shutdown (job queued, never started) | about 03:40 IST | section 0 |
| Sealed generation started (heavy-queue job `f1b-seal-build-and-score`, one job for build, scoring and tables) | 22:50:20 UTC 28 Dec = 04:20 IST 29 Dec | `sealed/generated.json` `started_utc`, `prereg_commit` = `head` = `95ce404…`, `previous` = null |
| Labels opened and scored, once | 23:08:59 UTC 28 Dec = 04:38 IST 29 Dec | `scored_once.json` (`previous_attempt` = null, `correction` = null, `head` = `95ce404…`), `labels_opened.json` |

`check_prereg()` refused to run unless the frozen files were committed and unchanged; HEAD was the cp1 commit for
both steps. One sealed draw, one scoring (build 1117.4 s, `BI` `run_s`; scoring 122.2 s, `SC` `run_s`).

| Set | Size (`BI`) | Stream |
|---|---|---|
| Switching (E1 generator, ids + 40000) | 300 windows, 4200 documents | `revision.f1b.switching` |
| Switching with noise | 6 runs (0.5, 2, 5 % x 2 seeds) on the sealed switching records, 4200 documents each | `revision.f1b.switching_noise.<level>.<seed>` |
| Switch-onto-fault (round-1 generator) | 150 windows (50 SOF_DT, 50 SOF_LINE, 50 FMS), 0 not cleared | `revision.f1b.sotf` |
| Fresh fault draw (ids + 35000) | 100 faults + 100 quiet on base, lines x0.5, lines x2, load x1.3, load x0.5; 0 not cleared, 0 class mismatches each | `revision.f1b.faults` |
| Noise / missing DT on base records | 25 noise runs (0.1, 0.5, 1, 2, 5 % x 5 seeds) + 5 missing-DT runs | `revision.f1b.sealed_noise.<level>.<seed>`, `revision.f1b.sealed_missing_dt.1.<seed>` |
| New cases (`src/revision/f1b_sets.py`) | 160 windows: FUSE_DT, SOF_FUSE, ARC_SELF, SOF_ARC x 40; t_dev 0.03-0.30 s (median 0.08), 29 capped by 0.9 x relay time | `revision.f1b.newcase` |
| G11 stress (round-1 grid) | 96 switching windows (72 inrush tau x severity, 24 capacitor L), 36 SOF_DT | `revision.f1b.stress` |
| G11 duration sweep | 40 windows (FUSE_DT, ARC_SELF x 10-80 ms x 4) | `revision.f1b.duration_sweep` |
| G11 noise sweep | 7 runs on base records: white 7.5 / 10 / 15 %, AR(1) rho 0.5 / 0.8 / 0.95 at 2 %, rho 0.8 at 5 % | `revision.f1b.g11_noise.<kind>.<level>` |

No stream name was used before (`PR` `sealed_sets.round1_streams_not_reused`, `retired_streams_dry_run`).

## 6. Sealed results (all four rule sets on the same new documents; full per-run table in `RT`)

### 6.1 The five 5 % noise runs (where round 1 failed)

| Run | Untyped: frozen / f1 / **f1b** | Type 4-class: frozen / f1 / **f1b** | Quiet windows with an alarm: frozen / r1r3 / f1 / **f1b** | Zone single answer: frozen / f1 / **f1b** | f1b mean m (voltage) |
|---|---|---|---|---|---|
| noise_5_s0 | 0 / 9 / **0** | 90 / 84 / **90** | 100 / 100 / 95 / **1** | 77 / 79 / **89** | 6.88 |
| noise_5_s1 | 0 / 11 / **0** | 90 / 82 / **90** | 100 / 100 / 95 / **0** | 75 / 82 / **88** | 6.93 |
| noise_5_s2 | 0 / 10 / **0** | 90 / 84 / **90** | 100 / 100 / 95 / **1** | 78 / 77 / **85** | 6.88 |
| noise_5_s3 | 0 / 13 / **0** | 90 / 80 / **90** | 100 / 100 / 96 / **0** | 81 / 73 / **85** | 6.90 |
| noise_5_s4 | 0 / 15 / **0** | 93 / 81 / **93** | 100 / 100 / 93 / **0** | 81 / 77 / **85** | 6.91 |

Sources: `SC` `scores.faults.noise_5_s<k>.<ruleset>.untyped_detections.k`, `.type_4class.k`,
`.quiet_windows_with_alarm.k`, `.zone.k`, `.f1b.rule_counts.m_voltage_mean`. C6 per run (`CR`
`primary_f1b.C6_type.per_run.noise_5_s<k>`): F1b set_k 90, 90, 90, 90, 93 = frozen_k 90, 90, 90, 90, 93 (margin 0);
round-1 method on the new set 85, 82, 85, 80, 81 (`round1_method_f1.C6_type.per_run…set_k`). C7 per run: F1b
untyped 0 in every run (`primary_f1b.C7_late_untyped.per_run`). The round-1 method fails C6 and C7 again on
exactly the five 5 % runs of the new set (`round1_method_f1.C6_type`, `.C7_late_untyped`), i.e. the round-1 failure
replicates on fresh data and F1b removes it.

Reading: the split mechanism of section 1 is gone (0 untyped); the type answer equals the frozen engine's (zero
margin, by design T1), so C6 passes because F1b no longer makes typing worse, not because it types better. R4a also
removes almost all 5 % quiet-window alarms (0-1 of 100 vs 93-96 for round 1 and 100 for the frozen engine), at
the cost of a mean voltage persistence of 6.9 samples (about 70 ms decision latency): at noise_5_s0, 1090 of 2800
bursts used the cap m_max = 8 (`SC` `scores.faults.noise_5_s0.f1b.rule_counts.m_voltage`).

### 6.2 Primary criteria on all runs (`CR` `primary_f1b`, round-1 method `round1_method_f1`)

| Criterion | F1b | Round-1 method, new set | Round 1, record (round-1 set) | Key numbers (F1b) |
|---|---|---|---|---|
| C1 no fault lost | PASS | PASS | PASS | 0 of 3500 frozen-detected, Wilson [0, 0.0011] (`C1_no_fault_lost.pooled_lost_over_frozen_detected`) |
| C2 no SOTF lost | PASS | PASS | PASS | 0 of 150, Wilson [0, 0.025] (`C2_no_sotf_lost.lost_rate_wilson`) |
| C3 quiet not worse | PASS | PASS | PASS | 5 %: 1, 0, 1, 0, 0 vs frozen 100 each; 2 %: 0 vs 10-16 (`C3_quiet_not_worse.final_vs_frozen_per_run`) |
| C4 switching better | PASS | PASS | PASS | S1 + S3: R1-R3 80 -> 0, discordant 80 / 0, one-sided exact McNemar p = 8.3e-25 (`C4_switching_better.s1_s3`) |
| C5 zone | PASS | PASS | PASS | single answer vs frozen: base 100 / 93, lines x0.5 99 / 83, lines x2 100 / 99, load x1.3 100 / 93, load x0.5 100 / 93 (`C5_zone.d_per_variant`); base coverage 72 / 100 >= 0.55 (`RT`) |
| C6 type | **PASS** | FAIL (5 % runs) | FAIL (5 % runs) | base set 91 vs frozen 90, coverage 1.00 (`C6_type.per_run.base`); 5 % runs margin 0 |
| C7 late / untyped | **PASS** | FAIL (5 % runs) | FAIL (5 % runs) | 0 late, 0 untyped in every run; the frozen engine has up to 1 late and 1 untyped per run (fault 35053 on base, `SC` `scores.faults.base.frozen.late_detections.ids`, `.untyped_detections.ids`) |

### 6.3 Switching, switch-onto-fault, new cases

Sealed switching set, clean (`SC` `scores.switching.switching.<ruleset>.per_stype`): frozen 200 / 300, R1-R3 85 / 300,
round-1 method 0 / 300, F1b 0 / 300 [0, 0.013] (S1 60 / 56 / 0 / 0; S3 29 / 24 / 0 / 0).

Switching with noise, alarm windows all types / S1 / S3 (`SC` `scores.switching_noise.<run>.<ruleset>`; C9 from
`CR` `extended.f1b.C9_switching_noise.per_run`):

| Run | Frozen | R1-R3 | Round-1 method | F1b |
|---|---|---|---|---|
| 0.5 % s0 / s1 | 203 / 60 / 31 | 85 / 56 / 24 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2 % s0 | 232 / 60 / 36 | 112 / 58 / 26 | 1 / 1 / 0 | 1 / 1 / 0 |
| 2 % s1 | 234 / 60 / 38 | 111 / 58 / 25 | 0 / 0 / 0 | 0 / 0 / 0 |
| 5 % s0 | 300 / 60 / 60 | 300 / 60 / 60 | 296 / 60 / 59 | **46 / 46 / 0** |
| 5 % s1 | 300 / 60 / 60 | 300 / 60 / 60 | 294 / 59 / 57 | **48 / 48 / 0** |

C9 passes (F1b <= R1-R3 for every type and run). Limiting: at 5 % noise F1b still alarms on 46 and 48 of 60 inrush
windows (development: 21 / 30, stated in advance, `SL` section 5 item 2); every other switching type is at 0.

Switch-onto-fault (150 windows; `SC` `scores.sotf.sotf.<ruleset>`): all four rule sets 150 / 150, none late or
untyped; type 68 / 68 / 69 / 68, zone 90 / 74 / 88 / 88 (frozen / R1-R3 / f1 / f1b). First alert before fault
inception 146 / 2 / 102 / 102 (`first_alert_before_fault_inception`).

New cases, faults that end without the feeder breaker (160 windows; `SC` `scores.newcase.newcase.<ruleset>`; C8 from
`CR` `extended.<f1b|f1>.C8_newcase_not_lost`):

| Rule set | Detected | FUSE_DT | SOF_FUSE | ARC_SELF | SOF_ARC | Lost vs frozen | Untyped | Type 4-class | Zone |
|---|---|---|---|---|---|---|---|---|---|
| Frozen | 160 / 160 [0.977, 1] | 40 | 40 | 40 | 40 | - | 0 | 115 | 116 |
| R1-R3 | 160 / 160 | 40 | 40 | 40 | 40 | 0 | 0 | 115 | 116 |
| Round-1 method | **109 / 160** [0.606, 0.748] | 40 | 40 | **22** | **7** | **51**, Wilson [0.252, 0.394] | 4 | 75 / 109 | 93 / 109 |
| **F1b** | **160 / 160** | 40 | 40 | 40 | 40 | **0**, Wilson [0, 0.023] | 0 | 115 | 126 |

This is the case round 1 could not test (`results/revision/f1/report.md` section 10 item 3): the round-1 R5 removes
18 of 40 self-extinguishing arcs and 33 of 40 switch-onto-arc windows because their current decays window after
window and ends without the breaker opening; R5c keeps all of them. Fuse-cleared faults are never lost by any rule
set (the DT stays dead after the fuse, which R5 never calls a transient).

### 6.4 Round 1 vs round 2, side by side (5 % noise runs)

| Quantity | Round 1, record (round-1 sealed set; `R1CR`) | Round-1 method, new set (`SC`) | F1b, new set (`SC`) |
|---|---|---|---|
| Untyped first alerts per run | 14, 8, 12, 13, 11 (frozen 0) | 9, 11, 10, 13, 15 (frozen 0) | **0, 0, 0, 0, 0** |
| Type set accuracy per run (frozen) | 74, 78, 74, 70, 73 (84, 85, 80, 87, 87) | 85, 82, 85, 80, 81 (90, 90, 90, 90, 93) | **90, 90, 90, 90, 93** (90, 90, 90, 90, 93) |
| Quiet windows with an alarm per run (frozen) | 96, 98, 95, 98, 94 (100) | 95, 95, 95, 96, 93 (100) | **1, 0, 1, 0, 0** (100) |
| Verdict F1 / F6 | FAIL / FAIL | FAIL / FAIL | **PASS / PASS** |

Round-1 keys: `criteria.C7_late_untyped.per_run.noise_5_s<k>.untyped_final`, `criteria.C6_type.per_run.noise_5_s<k>.set_k`
/ `frozen_k`, `criteria.C3_quiet_not_worse.final_vs_frozen_per_run.noise_5_s<k>`. New-set keys:
`CR` `round1_method_f1.*` and `primary_f1b.*` (same sub-keys).

## 7. G11: where the F1b assumptions break

### 7.1 Pre-registered sweeps (`CR` `stress`; sealed stress, duration and noise-sweep sets)

| Assumption | Frozen | Round-1 method | F1b | Breaking point of F1b |
|---|---|---|---|---|
| Inrush decay, tau 0.1-1.0 s x severity 0.25-1.5, 3 per cell (`stress.inrush.<rs>`) | alarms at every tau | alarms from tau 0.5 s at every severity (2-3 / 3) | 0 alarms everywhere except tau 1.0 s at severity 0.25 (1 / 3) | tau = 1.0 s at severity 0.25; not reached at severity >= 0.5 within the grid (see 7.2) |
| Capacitor transient held L = 1-12 samples (`stress.capacitor.<rs>.alarms_by_L`) | from L = 1 | L = 2: 4 / 4, L = 5: 3 / 4, L = 8, 12: 4 / 4 | 0 at every L | not reached (R9 does not depend on L) |
| SOF_DT tau 0.1-1.0 s x severity 0.5-1.5 (`stress.sof`) | 36 / 36 | 36 / 36 | 36 / 36, none late | not reached |
| Fault duration 10-80 ms, clean (`stress.duration.<rs>`) | 40 / 40 | ARC_SELF 10 ms 0 / 4, 30 ms 0 / 4, 50 ms 2 / 4, 80 ms 2 / 4; FUSE_DT 20 / 20 | ARC_SELF 10 ms **0 / 4**, 20-80 ms 16 / 16; FUSE_DT 20 / 20 | self-extinguishing faults of 10 ms (shorter than m = 2 samples) are lost, by construction |
| White noise 7.5 / 10 / 15 % (`stress.noise.<rs>.white_<l>`; quiet / untyped / type / detected) | 100 / 0 / 88; 100 / 0 / 86; 100 / 0 / 86 | 100 quiet at every level | 7.5 %: 0 / 0 / 88; **10 %: 29 / 0 / 86**; 15 %: 100 / 0 / 86 | **10 %** (quiet alarms > 5 / 100): m hits the cap m_max = 8 (all 2800 bursts at 10 %, 2776 at 7.5 %; `SC` `scores.faults.white_<l>.f1b.rule_counts.m_voltage`) |
| AR(1) noise rho 0.5 / 0.8 / 0.95 at 2 % | quiet 11 / 9 / 1 | 0 / 0 / 1 | 0 / 0 / 1 (untyped 0, type 91) | not reached at 2 % |
| AR(1) noise rho 0.8 at 5 % | quiet 100, untyped 1, type 86 | 100, 3, 82 | **100, 7, 80** | **broken**: quiet 100, untyped 7 > frozen 1, type 80 < 86. Mean m 2.92 vs 6.88 under white 5 % (`SC` `scores.faults.ar1_0.8_5.f1b.rule_counts.m_voltage_mean`): the MAD-of-first-differences estimator reads correlated noise as smaller (first differences of AR(1) noise have variance 2 sigma^2 (1 - rho)), so m is too small |

No fault of any noise-sweep run was lost by F1b (`stress.noise.f1b.<run>.lost_vs_frozen` = 0).

### 7.2 Post-hoc extension (NOT pre-registered; descriptive; no verdict depends on it)

Written after the sealed scoring because the pre-registered grids did not reach a breaking point for R5s / R5c
(inrush at severity >= 0.5) and for R9. Script `scripts/revision_f1b_g11ext.py` (new file; it replaces the round-1
stress grids at run time, `src/revision/f1_sets.py` is not edited), heavy-queue job `f1b-g11ext` (349 s), new streams
`revision.f1b.g11ext.inrush`, `revision.f1b.g11ext.rf`, `revision.f1b.g11ext.rf_noise.<level>`; a code-path trial ran
first on the throw-away streams `revision.f1b.g11ext.trial.*` (temporary folder outside the repository; those names
are retired). Outputs `g11ext/build_info.json`, `g11ext/scores.json`, `g11ext/summary.json`. Rule sets: the four
above plus F1b with R9, R5s or R5c switched off, for attribution only.

**Inrush tau outside the NPAG range** (3 windows per cell; `g11ext/summary.json` `inrush.<rs>.by_severity`):

| tau (s) | 0.02 | 0.03 | 0.05 | 0.07 | 1.5 | 2.0 | 3.0 | 5.0 |
|---|---|---|---|---|---|---|---|---|
| F1b, alarms at severity 0.25 / 0.5 / 1 / 1.5 | 3 / 2 / 3 / 3 | 3 / 3 / 3 / 3 | 0 / 0 / 1 / 0 | 0 / 0 / 0 / 0 | 2 / 3 / 3 / 3 | 3 / 3 / 3 / 3 | 2 / 3 / 3 / 3 | 3 / 3 / 3 / 3 |
| F1b with R5c off | 2 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 2 / 3 / 3 / 3 | 3 / 3 / 3 / 3 | 2 / 3 / 3 / 3 | 3 / 3 / 3 / 3 |
| Round-1 method | 2 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 3 / 3 / 3 / 3 | 3 / 3 / 3 / 3 | 2 / 3 / 3 / 3 | 3 / 3 / 3 / 3 |
| Frozen engine | 3 at every cell | | | | | | | |

Breaking points: **slow end between 1.0 s and 1.5 s** at every severity (R5s tau_break 1.0 s, the upper end of NPAG
section 16.3 p. 275); **fast end at tau <= 0.03 s** (and 1 of 12 windows at 0.05 s): R5c reads a very fast inrush
decay as an abrupt end and keeps it as a fault rise (its tau_min = 0.05 s). Both lie outside the NPAG range
0.1-1.0 s and the E1 lower end 0.079 s; R5c's cost is visible only below that range.

**SLG faults through a high fixed resistance** (10 per Rf, base network; `g11ext/summary.json`
`rf.<run>.<rs>.<rf>`; not cleared by the relay: 0, 2, 10, 10, 10, 10, 10 at Rf 50 … 3200 ohm,
`rf_not_cleared_per_rf`):

| Rf (ohm) | 50 | 100 | 200 | 400-3200 |
|---|---|---|---|---|
| Clean: frozen / f1 / f1b / f1b R9 off detected | 10 / 10 / 10 / 10 | 10 / 10 / 10 / 10 (frozen: 2 late and untyped; f1, f1b: 0) | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| 0.5 % noise | as clean | as clean | 0 for all | 0 for all |

R9 never removed a fault (F1b with and without R9 identical in every cell of every run): within the range where the
frozen engine detects anything (Rf <= 100 ohm), every fault depresses some phase voltage by more than 0.5 pp. The
breaking point of R9 was therefore **not reached**; the engine's own detection limit (between 100 and 200 ohm SLG,
where the relay no longer picks up and no rule set detects the fault on clean data) comes first. Under 2 % and 5 %
noise the frozen engine "detects" the 200-3200 ohm faults (2 %: 9-10 of 10, all untyped; 5 %: 10 of 10), and F1b
does not (2 %: 0; 5 %: 6 of 10 at 200 ohm, 0 above), so these appear as "lost vs frozen"
(`rf.noise_2.f1b.<rf>.lost_vs_frozen`). They are noise alarms in the 60 s records of not-cleared faults, not fault
detections: on clean records no rule set detects them, and the frozen engine alarms on 10-16 % of 1.5 s quiet
windows at 2 % noise (section 6.2). Under the strict C1 wording they would count as losses; this is the same
behaviour as the round-1 method (identical counts at 2 %).

## 8. Negative and limiting results

1. **C6 passes with zero margin at 5 % noise**: F1b's type answer is the frozen engine's (T1, no LL / LLG flag). LL /
   LLG typing is not improved; F1b gives no type ambiguity output any more (round 1's flag did not help, `SL` 3.2).
2. **Inrush at 5 % switching noise still alarms**: 46 and 48 of 60 S1 windows (R1-R3 60 / 60); R5 cannot confirm the
   decay window by window at that noise. C9 passes only because R1-R3 is worse.
3. **Decision latency at high noise**: mean voltage persistence 6.9 samples at 5 % noise (about 70 ms instead of
   20 ms); 39 % of bursts at noise_5_s0 use the cap m = 8. Onset times are not shifted.
4. **Noise beyond the assumption**: F1b breaks at 10 % white noise (m capped at 8) and at AR(1) rho = 0.8 with 5 %
   (untyped 7 vs frozen 1, type 80 vs 86, quiet 100 / 100): the noise estimator assumes i.i.d. noise.
5. **Short faults**: a self-extinguishing fault of 10 ms is lost (frozen detects it); the duration floor at 5 % noise
   (m up to 8, i.e. up to 80 ms) was not swept on sealed data (duration sweep clean only).
6. **Inrush tau outside 0.1-1.0 s**: alarms for tau >= 1.5 s and tau <= 0.03 s (post-hoc, section 7.2).
7. **First alert before fault inception** in 102 of 150 switch-onto-fault windows (same as round 1; dead-pre DT bursts
   kept by R2x start the event); type accuracy on these windows is low for every rule set (68-69 / 150).
8. The new-case generator (fuse timing, arc elongation, quasi-static arc, linear superposition) is our model; no
   fuse time-current curve and no field record of self-extinguishing 11 kV arcs was used (`references.md`).

## 9. Deviations from the plan / task

1. **The build was interrupted by a machine shutdown after cp1 and before sealing** (section 0). The sealed job had
   been queued at 01:53 IST but had not started; **it ran for the first time after the restart** (04:20 IST), with
   exactly the pre-registered command. Nothing frozen at cp1 was changed and no tag was moved.
2. Sealed build, scoring and tables ran as one heavy-queue job (as round 1); the build was not inspected before
   scoring.
3. The G11 extension of section 7.2 is post-hoc (designed after the sealed results); it is descriptive only.
4. Development pass 2 of stage B (`dev-curves-b2`, 244 s, single worker) ran outside the heavy queue before cp1
   (`SL` section 3.2); it is a light job and touched no sealed data.
5. The headline `results.json` is the file generated by `scripts/revision_f1b.py tables` (formatting only); the
   post-hoc G11 extension is in `g11ext/summary.json`, not in `results.json`.

## 10. Remaining limitations (state in the paper if used)

RMS 10 ms model, not EMT; no harmonics, so R5 is not protection-grade inrush restraint; inrush envelope exponential
by construction; one feeder topology (zone transfer is F7b's subject; F6 zone logic unchanged here); noise model i.i.d.
Gaussian except the G11 AR(1) runs; no field data. As round 1, IEEE C37.91, IEEE 242, IEEE 399, IEC 60034-12,
IEEE 1036 and IEC 60282 were not read.

## 11. Files

| File | What |
|---|---|
| `src/revision/f1b_rules.py`, `f1b_sets.py`, `f1b_score.py`, `scripts/revision_f1b.py` | Rules, new-case generator, scoring, commands (frozen at cp1) |
| `scripts/revision_f1b_g11ext.py` | Post-hoc G11 extension (section 7.2) |
| `tests/revision/test_f1b_rules.py` | 13 unit tests (F1b) |
| `solution_log.md`, `cause/*.json`, `dev/*` | Cause analysis, solution log, development curves |
| `preregistration.json` / `.md`, `references.md` | Pre-registration (cp1) and sources |
| `sealed/generated.json`, `scored_once.json`, `labels_opened.json` | Integrity markers |
| `sealed/build_info.json`, `sealed/*/build_info.json`, `sealed/*/windows.csv`, `sealed/switching/switching_events.csv` | Sealed set records (records and documents git-ignored) |
| `scores.json`, `criteria.json`, `results_tables.md`, `results.json` | Sealed results |
| `g11ext/*.json` | Post-hoc G11 extension |
