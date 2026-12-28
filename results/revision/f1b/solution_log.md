# F1b solution log (round 2 of package f1 = F1 + F6): causes, candidates, development evidence, choice

Written BEFORE the F1b pre-registration. Round 1 (`results/revision/f1/report.md`, tag `revision-f1-cp1`, scored once)
is the result of record for f1. Round 2 is an extension designed after the round-1 sealed results were seen. The
round-1 sealed sets are used here only to understand the failure mechanism (section 1); every design choice in
section 3 is fixed on development data (round-1 development sets in `results/revision/f1/dev/` and new development
draws on streams `revision.f1b.dev.*`), and the claim of improvement will rest only on a new sealed set.

Short names: `CA` = `results/revision/f1b/cause/cause_analysis.json`; `AG` = `results/revision/f1b/cause/aggregate.json`;
`DC` = `results/revision/f1b/dev/curves.json`; `R1` = round-1 `results/revision/f1/criteria.json`.

## 1. Cause analysis (what failed, by which mechanism, and what kind of failure it is)

Round 1 failed C7 (untyped detections, F1 verdict) and C6 (type, F6 verdict), each only on the five 5 % noise runs
(`R1` `criteria.C7_late_untyped.per_run.noise_5_s<k>`: untyped 14, 8, 12, 13, 11 vs frozen 0;
`criteria.C6_type.per_run.noise_5_s<k>`: type set accuracy 74, 78, 74, 70, 73 vs frozen 84, 85, 80, 87, 87).
`scripts/revision_f1b.py cause` re-ran the round-1 final rule set (exactly as pre-registered) and the frozen engine on
those five sealed documents and recorded, per fault, the first (scored) alert, the event that holds the head meter,
and the LL / LLG balance of the same fault in the clean base run.

### 1.1 C7 (untyped): a noise-only pre-trigger event split off the fault

- Every untyped first alert is an event whose detections all END BEFORE THE RECORD'S TRIGGER SAMPLE (fault
  inception): 14, 8, 12, 13, 11 of 14, 8, 12, 13, 11 (`AG` `split_events_ending_before_trigger`,
  `untyped_first_alerts_f1`). In 54 of the 58 the event is one DT meter with no head meter (`CA`
  `runs.<run>.split_first_event_single_dt_no_head`: 14, 8, 11, 12, 9); its signal is an IS 17036 dip (sometimes with a
  swell) of 2 to a few samples (`CA` `runs.<run>.split_events[*].members`).
- Mechanism (code): R4 with m = 2 removes most single-sample noise crossings but not the occasional 2-sample run at
  5 % i.i.d. noise. The engine's per-burst analysis gives each burst ONE onset and ONE end, and the dip signal is
  represented by its FIRST run (`fault_engine.analyse`: end of dip = first recovery - 1; round 1 kept this in
  `f1_rules.finish` via `_first_run_end`). A residual 2-sample noise dip in a DT's 0.5 s pre-trigger window therefore
  becomes that DT's whole detection: it closes one coincidence window (10 ms) later, opens an event of its own before
  the fault, and the scored first alert of the fault window is that untyped event. The frozen engine (m = 1) has
  noise crossings in every burst all through the record, so all bursts overlap and merge into one event that holds the
  head (first alert at -500 ms, typed; round-1 `after_results_descriptive.json`).
- Side effect: the split DT is missing from the fault event in every case (`AG`
  `split_meter_missing_from_the_fault_event` = all 58): its real fault dip is dropped, which also removes it from the
  zone evidence.
- Kind of failure: **the method is worse** (a real defect of the R4 + first-run combination at high noise, not a
  scoring artefact). It is not unpassable by construction: a rule set that leaves no noise-only run before the
  trigger passes C7.

### 1.2 C6 (type): two parts

- **Part 1, the same split.** An untyped first alert counts as a wrong type. Type of the first alert vs type of the
  event that holds the head (round-1 rule set): 73 / 84, 78 / 86, 74 / 83, 70 / 81, 72 / 83 (`AG` `type_first_alert`,
  `type_head_event`); the split alone costs 11, 8, 9, 11, 11 faults (`AG` `type_lost_to_the_split_f1`). Kind: method
  worse (as 1.1).
- **Part 2, LL / LLG flips of the type estimator.** On the head event, round 1 minus frozen = 0, +1, +3, -6, -4
  (`AG` `head_event_type_f1_minus_frozen`). SLG and 3PH are identical in every run (`AG`
  `non_two_phase_types_identical` = true); every difference is an LL / LLG decision. Round 1 replaced the frozen
  engine's fault current (highest post-trigger sample per phase) by the highest m-sample persistent current (R4 depth
  persistence), and both estimators carry noise of the same order: median |balance - clean balance| 0.012-0.020 for
  both (`CA` `runs.<run>.two_phase_balance_abs_dev_from_clean_median`). 18 of the 31 LLG faults of this draw have a
  clean balance at or below the frozen tolerance 0.10 (`AG` `llg_clean_balance_at_or_below_tol`), i.e. the frozen
  engine calls them LL without noise (clean frozen type 81 / 100, `AG` `clean_base_frozen_type_correct`); 5 % noise
  pushes some of them across the tolerance in either direction, so frozen at 5 % noise scores 84, 85, 80, 87, 87,
  above its own clean 81. Pooled over the five runs, the round-1 estimator is right where the frozen one is wrong 11
  times and wrong where the frozen one is right 17 times; two-sided sign test p = 0.345 (`AG` `ll_llg_flips_pooled`).
- Kind of failure for part 2: **the criterion penalised a difference that is not shown to be worse**: two equally
  noisy estimators of a quantity whose true value lies near the decision threshold. Under a per-run "not worse than
  frozen" rule on five runs, such a pair fails on some run with high probability whichever is better on average;
  the per-run comparison at 5 % noise cannot be passed reliably by construction unless the type decision IS the
  frozen engine's decision. This is not a reason to relax C6 (section 4): it is a reason not to change the type
  estimator without development evidence that the change is better (round 1 changed it as a side effect of R4).

### 1.3 Other round-1 weaknesses (task items a-d)

- (a) R5 recognises an inrush as decaying only up to tau_break = T / ln(1/q) = 0.39 s (T = 20 ms, q = 0.95); NPAG
  §16.3 p. 275 gives tau up to 1.0 s (round-1 report §9: breaks at tau = 0.5 s).
- (b) The switch-onto-fault set could not lose a fault (every modelled fault is breaker-cleared; R5 never removes a
  rise whose breaker opens). A new generator (`src/revision/f1b_sets.py`) builds faults that end without the feeder
  breaker: cleared by the DT's 11 kV fuse (`FUSE_DT`, `SOF_FUSE`), or self-extinguishing arcs whose current decays as
  the arc lengthens (`ARC_SELF`, `SOF_ARC`). A dry run on a throw-away stream (8 windows) already showed the round-1
  rule set losing 3 of 8 (two self-extinguishing arcs at switch-on and one on its own) while the frozen engine detects
  all 8 (code check only; no design choice was taken from it).
- (c) The switching set was scored clean only: development switching noise at 5 % is added (`revision.f1b.dev.switching_noise.5.<s>`), and the sealed switching set is scored at 0.5, 2 and 5 % noise.
- (d) R4 with m = 2 passes 2-sample capacitor transients (round-1 stress: L = 2 alarms 4 / 4).

## 2. Candidate solutions considered

(Development evidence in section 3; the candidates and their selection rules are in `DC` `selection_rules` and were
written in `scripts/revision_f1b.py` before any F1b development curve existed.)

| Cause | Candidate | Idea | Risk / cost |
|---|---|---|---|
| 1.1, 1.2 part 1 | Larger fixed m (3, 4, 5, 6) | round-1 curve A already showed m = 5 gives 0 quiet alarms at 5 % | +30 ms or more of persistence at every noise level; self-clearing faults shorter than m samples are lost |
| 1.1, 1.2 part 1 | R4a noise-adaptive m (alpha 1e-2, 1e-3, 1e-4) | per burst, m from the pre-trigger noise estimate so that the expected number of noise-only runs per record is <= alpha | relies on i.i.d. Gaussian noise (G11: AR(1) noise); a burst with a disturbed pre-window gets a wrong m |
| 1.1, 1.2 part 1 | R8 pre-trigger rule (m = 2) | ignore runs that end before the trigger sample | leaves the 5 % quiet alarms; relies on the fault starting at the trigger |
| 1.1 | Merge rule (a noise-only event joins an event starting within W) | considered, not implemented: needs a "noise-only" test with new thresholds, does not remove the cause (the split DT's fault dip stays lost) | |
| 1.2 part 2 | T1 type source = frozen | type step reads the frozen engine's own fault quantities | none expected beyond round 1's own estimator |
| 1.2 part 2 | F6t noise-scaled type ambiguity | b_type x max(1, sigma_i / 0.5 %) | lower type coverage at high noise |
| (b) | R5c continuity test (r 0.3, 0.5, 0.7) | an inrush envelope with tau >= 0.05 s cannot fall abruptly; a fuse / arc end does | an inrush that ends abruptly in the record (none in the model) would alarm |
| (a) | R5s slow-decay path (T 50, 100, 200 ms x tau 1.0, 1.5 s) | second R5 window with q = exp(-T / tau) | more rises removed: any smooth slow-decaying fault that fades out without an abrupt end |
| (d) | R9 capacitive rule (0.5, 1, 2 pp) | a head rise with no voltage drop anywhere is a leading (capacitive) current | a fault with a very small voltage drop |

## 3. Development evidence and choices

Development data: the round-1 development sets (tune half; noise 0.1-5 % x 3 seeds and 1 missing DT x 3 seeds on the
tune half; four E6a variants; E1 switching tune half clean, 0.5 % and 2 % x 2 seeds; development switch-onto-fault
set, 60 windows) plus three new development draws (`dev/*/build_info.json`): new-case set `revision.f1b.dev.newcase`
(60 windows, 15 per sub-type, fault duration 0.03-0.30 s), switching tune half at 5 % noise
`revision.f1b.dev.switching_noise.5.<0,1>`, development stress set `revision.f1b.dev.stress` (round-1 G11 grid: 72
inrush windows tau 0.1-1.0 s x severity 0.25-1.5, 24 capacitor windows L 1-12 samples, 36 SOF_DT windows). Selection
was staged; the rules (`DC` `selection_rules`) were in the code before any F1b curve existed; pass 1 of
`dev-curves` (heavy job `f1b-dev-build-and-curves`, 1266 s, kept as `dev/curves_pass1.json`), then a second pass
of stage B (section 3.2). The frozen engine on the development new-case set detects 60 / 60
(`DC` `references.newcase.frozen.per_stype`).

### 3.1 Stage A, persistence (`DC` `stages.A.rows.<candidate>`)

| Candidate | Feasible | Quiet alarms, 5 % x 3 (frozen 100 each) | Untyped first alerts, 5 % | Type, 5 % (frozen 88, 87, 91) | Mean m, 0.5 % / 5 % | New cases lost vs round-1 m = 2 | Reason if not feasible |
|---|---|---|---|---|---|---|---|
| fixed m = 2 (round 1) | no | 96, 95, 97 | 9, 6, 7 | 82, 86, 84 | 2.0 / 2.0 | 0 | untyped > frozen (reproduces the round-1 failure on development data) |
| fixed m = 3 | no | 28, 20, 23 | 5, 5, 5 | 85, 85, 86 | 3.0 / 3.0 | 2 | untyped; new cases lost |
| fixed m = 4 | no | 2, 2, 3 | 0, 0, 2 | 89, 90, 89 | 4.0 / 4.0 | 4 | untyped; new cases lost |
| fixed m = 5 | no | 0, 0, 0 | 0, 0, 0 | 88, 91, 91 | 5.0 / 5.0 | 5 | loses 5 short self-extinguishing faults that m = 2 detects |
| fixed m = 6 | no | 0, 0, 0 | 0, 0, 0 | 89, 90, 90 | 6.0 / 6.0 | 5 | as m = 5 |
| R4a alpha 1e-2 | yes | 2, 6, 6 | 0, 0, 0 | 89, 90, 89 | 2.0 / 5.09 | 0 | |
| R4a alpha 1e-3 | yes | 0, 1, 1 | 0, 0, 0 | 89, 90, 89 | 2.0 / 6.08 | 0 | |
| **R4a alpha 1e-4** | **yes (chosen)** | **0, 0, 0** | **0, 0, 0** | 89, 90, 89 | **2.0 / 6.87** | 0 | |
| R8 pre-trigger, m = 2 | yes | 92, 91, 94 | 0, 0, 0 | 89, 90, 89 | 2.0 / 2.0 | 0 | |

Rule: fewest 5 % quiet alarms among the feasible, ties by the smallest mean m at 0.5 % noise -> **R4a, alpha = 1e-4**.
Trade-offs shown: a fixed larger m buys the same 5 % result only by persisting 50-60 ms at every noise level, which
loses self-extinguishing faults of 30-50 ms that m = 2 detects (development new-case set); R4a keeps m = 2 (20 ms) at
and below the reference noise and raises m only where the burst's own pre-trigger samples show noise (mean 6.87 at
5 %): the detection decision then needs about 70 ms instead of 20 ms at 5 % noise (onset times are not shifted; the
decision latency is m samples). R8 removes the split too but leaves 91-94 quiet alarms at 5 %.

### 3.2 Stage B, type source and LL / LLG ambiguity (`DC` `stages.B`, `stages.B2`)

C6 margins per development fault run = the smaller of (type set accuracy - frozen type accuracy) and (accuracy on
single-type answers - frozen accuracy); the minimum over the 22 runs:

| Candidate | Min margin | Runs with a negative margin |
|---|---|---|
| persistent (round 1) | -0.0234 | noise 0.5 % s1, s2; 1 % s1; 2 % s0; 5 % s2; load x0.5 |
| frozen (T1), round-1 flag | -0.0028 | noise 0.5 % s2; 1 % s1; 5 % s1; load x0.5 |
| persistent, scaled flag | -0.0022 | noise 0.5 % s1, s2; load x0.5 |
| frozen, scaled flag | -0.0028 | noise 0.5 % s2; 1 % s1; load x0.5 |
| **frozen, no flag (pass 2)** | **0.0** | none |
| persistent, no flag (pass 2) | -0.0200 | |

(`DC` `stages.B.rows.<c>.min_margin`, `.margin_per_run`; `stages.B2.new_rows.<c>`.) Pass 1 had no admissible
candidate. Reading the rows: with the frozen type quantities every single answer equals the frozen engine's, so a
negative margin can only come from the ambiguity flag, and it does whenever the one or two faults inside the narrow
band (b_type = 0.0061) happen to be typed correctly: on development data the round-1 flag does not select the wrong
answers (round 1 already reported type coverage 0.97-1.00, "too narrow to help"). The round-1 persistent estimator
also loses LL / LLG decisions against the frozen one on 6 of 22 runs (type 1-2 below frozen; `type_minus_frozen`).
Pass 2 therefore added the two no-flag candidates, with the stage-B rule unchanged; it was run after pass 1 and
before any F1b sealed data existed (single-worker light job, `dev/dev_curves_b2.log`, 244 s). Choice: **T1, no type
flag** (the only admissible candidate). Cost: F1b gives no LL / LLG ambiguity output; its type answer is the frozen
engine's type answer for the event that carries the head meter (no improvement of the LL / LLG split itself).

### 3.3 Stage C, R5 continuity (`DC` `stages.C.rows`)

| r | New-case windows lost vs frozen (of 60) | SOTF / stress SOF lost | Any development fault lost | S1 + S3 alarms, all development switching runs |
|---|---|---|---|---|
| off (round-1 R5) | **20** (ARC_SELF 8, SOF_ARC 12 lost) | 0 / 0 | no | 44 |
| 0.3 | 1 | 0 / 0 | no | 44 |
| 0.5 | 0 | 0 / 0 | no | 44 |
| **0.7 (chosen)** | **0** | 0 / 0 | no | 44 |

(Per sub-type detections `newcase_detected_per_stype`: off ARC_SELF 7/15, SOF_ARC 3/15, FUSE_DT 15/15, SOF_FUSE 15/15.)
The round-1 R5 removes self-extinguishing arcs because their current decays window after window and the rise ends
without a breaker opening, exactly the "by construction" gap of round 1. R5c keeps them; it costs no switching alarm
on development data (44 for every r; these 44 are S1 alarms under 2 % and 5 % switching noise, section 3.6). Tie
between 0.5 and 0.7 broken by the rule (largest r).

### 3.4 Stage D, slow-decay path R5s (`DC` `stages.D.rows`)

Development stress inrush windows with tau >= 0.5 s that alarm: off 33 of 36 (3 of 3 in every cell except tau 0.5 s with
severity 0.25; `stress_inrush_per_sub`), T50/tau1.0 **0**, T50/tau1.5 0, T100 and T200 3 each; no setting adds a loss
(new case, SOTF, stress SOF, faults). Choice **T = 50 ms, q = exp(-0.05 / 1.0) = 0.9512** (tau_break 1.0 s).

### 3.5 Stage E, capacitive rule R9 (`DC` `stages.E.rows`)

Development stress capacitor windows that alarm (L = 1, 2, 3, 5, 8, 12 samples, 4 each): off 20 (4 at every L >= 2),
0.5 / 1 / 2 pp **0**; no setting adds a loss. Choice **0.5 pp** (smallest).

### 3.6 Chosen F1b rule set on development data (`DC` `chosen_dev`, stage-E rows; type choice from B2)

`DC` `chosen` = {m_mode adaptive, alpha 1e-4, m_min 2, m_max 8, type_source frozen, b_type_mode none, r5_abrupt 0.7,
r5_slow (50 ms, 0.9512), cap_dv_pp 0.5}, on top of the round-1 final rule set. On the development fault runs: no
fault lost; 0 quiet alarms on every run including 5 % (frozen 100, 100, 100); 0 untyped; new cases 60 / 60;
switch-onto-fault 60 / 60; stress SOF 36 / 36. Limit seen on development data: switching at 5 % noise, S1 inrush
alarms 21 / 30 and 21 / 30 (R1-R3: 30 / 30), at 2 % noise 2 / 30 and 0 / 30 (`chosen_dev.switching_noise5/*`,
`switching_noise/*`): R5 cannot confirm an inrush decay window by window under 5 % noise.

### 3.7 Candidate not implemented

Merge rule for noise-only events: not implemented. It needs a new "noise-only event" test with its own thresholds and
does not remove the cause (the split DT's fault dip would still be missing from the fault event, section 1.1).
R4a removes the cause at the burst level.

## 4. Criteria for round 2

PRIMARY verdict: the round-1 criteria C1-C7 unchanged (same definitions, same thresholds 0.55 / 0.85 of the round-1
pre-registration, every run including the five 5 % noise runs), applied by the round-1 criteria code
(`scripts/revision_f1.py` `evaluate_criteria`) to the new sealed set with 'final' = the F1b rule set. No secondary
criterion replaces or relaxes any of C1-C7. EXTENDED criteria on sets that round 1 did not have (stricter, reported
next to the primary verdict): C8, no new-case window (fuse-cleared / self-extinguishing) detected by the frozen engine
is lost; C9, on the noisy switching runs no switching type alarms more under F1b than under engine + R1-R3.

## 5. What the chosen solution will NOT fix (stated before the sealed test)

1. LL / LLG accuracy itself: F1b reproduces the frozen type decision; 18 of 31 LLG faults of the round-1 draw sit at
   or below the frozen balance tolerance on clean data (`AG`). No F6 type ambiguity output any more.
2. Inrush at 5 % noise: R5 does not confirm the decay; F1b still alarms on most inrush windows at 5 % switching
   noise (development 21 / 30 per run).
3. R4a assumes i.i.d. Gaussian noise; correlated (AR(1)) noise or a disturbed pre-window can give too small an m
   (G11 sweep on the sealed base records).
4. Faults shorter than the burst's persistence m are lost by R4 / R4a by construction: 20 ms at the reference noise,
   about 70 ms at 5 % noise (G11 duration sweep 10-80 ms).
5. A self-extinguishing fault whose current fades smoothly through the detection threshold (no abrupt end) is
   indistinguishable from inrush in 10 ms RMS data; R5c relies on the abrupt end (arc extinction / fuse).
6. RMS model, one feeder, no field data; the new-case generator's fuse timing and arc elongation are assumptions.

## 6. Trade-offs of the chosen solution (summary)

- Decision latency: 20 ms at <= 0.5 % noise (as round 1), about 70 ms at 5 % (R4a).
- Short faults: anything shorter than m samples is lost, at 5 % noise up to about 70-80 ms.
- R5c: an inrush with an abrupt end in the record would alarm (none in the model).
- R5s: a fault whose current decays smoothly with tau <= 1 s and ends below threshold without an abrupt drop and
  without a breaker would be removed (none in the development sets).
- R9: a fault that depresses no phase voltage by more than 0.5 pp at any meter during its head rise would be removed
  (none in the development sets; noise makes R9 fire less, not more).
