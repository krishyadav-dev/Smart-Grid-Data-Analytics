# F7b solution log (round 2 of F7: zone location on the IEEE 123-node feeder)

Technical record for the authors, not paper text. Written **before** the F7b pre-registration. Branch
`revision/f7b-zone-margin` (from `revision/integration` 66d9689).

**Status.** F7b is an extension designed **after** the round-1 (f7) sealed results were seen. The round-1 result
(verdict FAIL on C3; `results/revision/f7/criteria.json`) stays the result of record for f7. Every design choice
below was made on development data only (G7). The round-1 sealed set was **not** read in this round: the round-1
facts quoted here come from the committed round-1 files.

Short names: `DC` = `results/revision/f7b/dev/curves.json` (key prefix `sets.<set>`), `DB` =
`results/revision/f7b/dev/build_info.json`, `R1` = `results/revision/f7/report.md`, `R1C` =
`results/revision/f7/criteria.json`, `R1B` = `results/revision/f7/build/build_checks.json`.

## 1. Development data (G7)

| Set | What | Source |
|---|---|---|
| `n123_dev` | 123-node feeder, new draw `revision.f7b.dev`: 300 faults + 20 quiet windows, same generator, simulation and Layer 1/2 path as round 1; all 300 detected, 0 not cleared, 0 class mismatches | `DB` `n123` |
| `n13_tune_half` | 13-node v2 tune half (`config/fault_split.yaml` `faults_tune`, 100 faults; the half the frozen delta was tuned on) | stored v2 documents |
| `n13_dev_base`, `n13_dev_lines_x0.5`, `n13_dev_lines_x2` | 13-node, new draw `revision.f7b.dev13` (150 faults + 10 quiet) on the E6a base, lines x0.5 and lines x2 networks (F1 fresh-draw path) | `DB` `n13` |
| `*_noise_<lvl>` | E5 noise model (multiplicative Gaussian on every V and I sample) at 0.5, 1, 2 % on the `n123_dev` and `n13_dev_base` records (streams `revision.f7b.dev.noise.<net>.<lvl>`) | `DB` `noise` |

The frozen engine (delta 1.75 pp, v2 parameters) was run on every set; for every fault the DT dips of the first
matching alert were kept (`f7b_data.fault_table`), and every candidate rule re-computes the zone answer from those
dips (`f7b_zone`), so no engine file changes. Check: re-computing the frozen rule from the stored dips gives the
engine's zone for every fault (`DC` `sets.*.rules_vs_baseline.frozen_recomputed` = `frozen`; unit test
`test_answer_abs_is_engine_locate`), and the tune-half curve reproduces the stored v2 tuning curve (`DC`
`sets.n13_tune_half.curve_abs_delta` = `results/layer3_v2/fault/tuning.json` `delta_curve`, 92 at 1.75 pp).

## 2. Cause analysis (round-1 FAIL on C3: zone 87 vs baseline 80, one-sided p 0.095; `R1C` `C3_zone_vs_baseline`)

### 2.1 The frozen errors are upstream, and they occur where the zone separation in pp is below delta

On `n123_dev` the frozen engine is right on 266 of 300 faults; 33 of its 34 errors are upstream, 1 downstream
(`DC` `sets.n123_dev.frozen_error_direction`), as in round 1 (13 of 13 upstream, `R1` section 6.3).

The network model says how far apart two zones are for a given fault. For a fault at 11 kV bus k the dip change at
the 11 kV bus of DT j is Z1[j,k] I_f, so the dip of DT j relative to the deepest dip is r_jk = |Z1[j,k]| / |Z1[k,k]|
whatever the fault current and Rf (positive-sequence Thevenin matrix of the solved network, as F6). From these
ratios, `f7b_zone.intervals` gives for every fault bus k the interval [lo_k, hi_k) of **relative** margins that
answer the zone of k: hi_k is the first margin that admits a DT moving the answer to another zone (the relative
separation); lo_k > 0 when the answer needs a DT above k (e.g. a DT-less bus). The separation **in pp** for a given
fault is D x hi_k (D = deepest measured dip). The frozen engine's accuracy by that quantity (`DC`
`sets.n123_dev.frozen_by_model_separation_pp`):

| D x hi at the true bus (pp) | faults | frozen correct | baseline correct |
|---|---|---|---|
| < 0.75 | 12 | 0 | 7 |
| 0.75 - 1.25 | 10 | 0 | 7 |
| 1.25 - 1.75 | 7 | 4 | 5 |
| 1.75 - 2.5 | 8 | 3 | 6 |
| 2.5 - 4 | 23 | 20 | 16 |
| >= 4 | 240 | 239 | 209 |

So the frozen engine fails almost exactly where the separation in pp is below its absolute margin of 1.75 pp: it
then admits the DTs of the next zone upstream and the most upstream common node climbs. Two kinds of faults fall
there (per-fault rows in `dev/answers_n123_dev.csv`): (a) high-resistance SLG faults (Rf 20-50 ohm) with small LV
dips (D 2.5-7 pp), where 1.75 pp is 25-70 % of the dip and the answer climbs as far as zone Z01; (b) faults at the
far end of the trunk (buses 89, 91, 93, 95, 197), whose relative separations are the smallest of the feeder
(hi 0.026-0.034; `DC` `sets.n123_dev.model.intervals`), so even deep dips give D x hi < 1.75 pp.

The absolute margin does not scale with either quantity. The feeders differ in exactly this: the smallest relative
separation is 0.0552 on the 13-node feeder (bus 675) and 0.0258 on the 123-node feeder (bus 93) (`DC`
`sets.n13_tune_half.params.hi_min`, `sets.n123_dev.params.hi_min`). The 13-node lines x0.5 network shows the same
effect inside one topology: hi_min 0.0371, frozen 127/150 against 138/150 on the base network, and the best
absolute margin of the grid moves from 1.00-1.25 pp to 1.00 pp (`DC` `sets.n13_dev_lines_x0.5.params.hi_min`,
`.rules_vs_baseline.frozen.k`, `.curve_abs_delta`; base `sets.n13_dev_base.curve_abs_delta`). The best absolute
margin on `n123_dev` is 0.75 pp (287/300; `DC` `sets.n123_dev.curve_abs_delta`), against 1.75 pp on the 13-node
tune half (`DC` `sets.n13_tune_half.curve_abs_delta`).

### 2.2 The zone partition (rule Z) is not the problem

For 298 of the 300 `n123_dev` faults some threshold on the measured dips gives the true zone (`DC`
`sets.n123_dev.oracle_resolvable`); 150/150 on every 13-node development set. The partition is resolvable from the
DT dips; the margin is what fails. With the model's own ratios as dips, the F7b rule (section 4) answers the right
zone for every fault bus of both feeders (unit test `test_f7b_exact_on_model_dips`).

### 2.3 Why F6's epsilon gave almost no margin here

F6 set eps = kappa x s_min with s_k from `f1_rules.zone_separations`. That definition takes as the target the zone
of the common node of the DTs at or below k, not the zone of k. At the two buses joined to their parent by a
closed switch and carrying no DT (160, 152), that common node lies in the next zone down, and the DT just above
(e.g. dt_60_1) is counted as a competitor although it is the DT that makes the answer right; its ratio is almost 1
(zero impedance), so s_160 = 0.0015 and eps = 0.00075 (`R1B` `f1_transfer.eps_detail`; reproduced by
`f7b_zone.f6_separations`, unit test `test_f6_separation_reproduced_on_123node`). With that eps the rule is the
deepest-DT baseline in practice: 252/300 against 250 (`DC` `sets.n123_dev.rules_vs_baseline.f6_eps`). With the
target set to the zone of k (`f7b_zone.intervals`), hi at 160 is 0.137 and at 152 is 0.090, and the smallest
separation becomes 0.0258 at bus 93. On the 13-node feeder both definitions give the same smallest separation
(0.0552 at 675; unit test `test_corrected_separation_equals_f6_on_13node`).

### 2.4 The test had little power for the frozen engine's real effect

On `n123_dev` the frozen engine beats the baseline by 266 vs 250 (b 35, c 19, one-sided p 0.020 at n 300; `DC`
`sets.n123_dev.rules_vs_baseline.frozen`). At that effect the exact one-sided McNemar test at n 100 has power 0.27
(`DC` `power_123.frozen_curve.100`). The round-1 sealed result (87 vs 80, b 14, c 7) is in line with it. So the
round-1 FAIL combines a method that is weaker on this topology (2.1) with a test that would have failed about
three times in four even for the frozen engine's true effect.

### 2.5 Which kind of failure this is

- **The method is worse on this topology**: yes (2.1, 2.3). The absolute margin was tuned on one feeder and does not
  carry over; F6's transfer procedure has a definition error at switch-fused DT-less buses.
- **Under-powered test**: yes for the frozen engine (2.4). Not "impossible by construction": the test can be
  passed by a rule with a larger effect (section 4).
- **Criterion penalised something harmless**: mostly no. The upstream answers are coarser (the true zone lies below
  the answered node), but they are wrong zone answers under the pre-registered metric, and the baseline is
  legitimately strong on the 123-node feeder because most faults lie in laterals whose own DTs dip deepest
  (baseline 250/300 on `n123_dev` against 57/100 on the 13-node tune half; `DC` `sets.*.baseline`). No secondary
  criterion is added.

## 3. Candidate solutions and development evidence

All are computed from the network model by fixed procedures; none is fitted to fault draws except the two
dimensionless choices of the F7b variant grid (lambda, cap), chosen as stated in section 4.

| Candidate | What | 123 dev (300) | 13 tune (100) | 13 base (150) | 13 lines x0.5 (150) | 13 lines x2 (150) | min accuracy |
|---|---|---|---|---|---|---|---|
| Baseline (deepest DT) | | 250 | 57 | 94 | 96 | 96 | |
| Frozen engine | absolute delta 1.75 pp | 266 | 92 | 138 | 127 | 145 | 0.847 |
| F6 eps | 0.5 x F6 s_min (123: 0.00075; 13: 0.0276) | 252 | 99 | 149 | 147 | 149 | 0.840 |
| F6 corrected | 0.5 x s* with s* = min_k hi_k (123: 0.0129; 13: 0.0276) | 292 | 99 | 149 | 147 | 149 | 0.973 |
| Global eps | middle of [max_k lo_k, min_k hi_k] (123: 0.0239; 13: 0.0321) | 288 | 99 | 149 | 147 | 149 | 0.960 |
| Scaled delta | 1.75 pp x s*(feeder) / s*(13-node base) (123: 0.82 pp) | 284 | 92 | 138 | 128 | 141 | 0.853 |
| Local, own interval middle | walk from the deepest DT; candidate n uses (lo_n + hi_n) / 2; first self-consistent | 294 | 98 | 145 | 144 | 148 | 0.960 |
| **F7b** | as local, but the competitor side of every interval is the feeder's s*: eps_n = (lo_n + s*) / 2 | **297** | **99** | **149** | **147** | **149** | **0.980** |

Sources: counts `DC` `sets.<set>.rules_vs_baseline.<rule>.k` (`frozen`, `f6_eps`, `f6_corrected_eps`, `global_eps`,
`scaled_delta`, `local_mid`, `f7b`) and `sets.<set>.baseline.k`; parameters `sets.<set>.params`; minimum accuracy
`selection.min_accuracy`. Every F7b answer against the baseline on the development sets: b 43-56, c 0-2 (`DC`
`sets.<set>.rules_vs_baseline.f7b`).

Local-rule variant grid (lambda in {0.25, 0.33, 0.5, 0.67} x cap on hi in {none, 1, 2, 4} x s*): `DC`
`sets.<set>.local_variants`, minimum accuracies `selection.min_accuracy.local_<lambda>_<cap>`; best 0.98 at lambda
0.5 / cap 1 x s* (= F7b), next 0.96; lambda 0.25 drops to 0.927-0.94 (lines x0.5: 139-141), lambda 0.67 to
0.91-0.96.

Why the uncapped local rule loses on the 13-node feeder: its errors are bolted SLG faults (buses 633, 645, 652,
684; D about 33-39 pp) (`dev/answers_n13_dev_base.csv`). The LV worst-phase dip of a bolted SLG fault
seen through the Dyn11 DTs is nearly the same at every DT, so the measured separation there is far below the
model's hi at well-separated buses (hi up to 0.22, or 1.0 for the root zone, giving margins of 0.1-0.5); the walk
then stops at an upstream candidate with a large margin. Capping the competitor side at the feeder's smallest
separation s* removes that, and keeps the bus's own lo (needed at DT-less buses and at the root zone).

Model check against the measurements (`DC` `sets.<set>.measured_vs_model`): the measured competitor gap minus the
model's hi has median +0.011 (123 dev) and +0.016 (13 tune half), i.e. the model's separations are close to the
measured ones; the measured spread of the DTs at or below the fault has median 0.002 and 90th percentile 0.015
(123 dev), which F7b's margins (0.013-0.024 on the 123-node feeder) exceed.

**Noise (development, E5 model).** F7b stays above the frozen engine and the baseline at every development noise
level (`DC` `sets.<set>_noise_<lvl>.rules_vs_baseline`):

| Set | frozen | F7b | baseline | F7b b / c vs baseline |
|---|---|---|---|---|
| 123 dev, 0.5 % | 262 | 291 | 250 | 41 / 0 |
| 123 dev, 1 % | 262 | 283 | 247 | 37 / 1 |
| 123 dev, 2 % | 243 | 258 | 225 | 34 / 1 |
| 13 dev base, 0.5 % | 136 | 142 | 95 | 50 / 3 |
| 13 dev base, 1 % | 130 | 139 | 96 | 48 / 5 |
| 13 dev base, 2 % | 130 | 134 | 96 | 42 / 4 |

**Zone set (ambiguity output, descriptive).** The zones answered by F7b at lambda 0.25, 0.5 and 0.75: single zone
for 290/300 (123 dev), 97/100 (13 tune half), 147, 137 and 149 of 150 (13 dev base, lines x0.5, lines x2); true
zone in the set 298/300, 100/100, 150, 148 and 150 of 150 (`DC` `sets.<set>.zone_set_f7b`). Reported, not a
criterion.

## 4. Chosen solution: F7b

**Rule** (`src/revision/f7b_zone.py` `answer_f7b`). On the solved network model: r_jk = |Z1[j,k]| / |Z1[k,k]|;
for every fault bus k the interval [lo_k, hi_k) of relative margins that answer zone(k); the feeder separation
s* = min_k hi_k. For an event: D = deepest DT dip; walk the buses on the deepest DT's path to the root, deepest
first; candidate n uses eps_n = (lo_n + s*) / 2 (eps_n = lo_n if lo_n >= s*); the answer is the zone of the first
candidate whose set {DT: dip >= D (1 - eps_n)} has its most upstream common node in zone(n). Fallback (no
self-consistent candidate): eps_global = middle of [max lo, min hi]; 0 fallbacks on every development set (`DC`
`sets.<set>.f7b_fallbacks`). It is applied to the first alert of every detected fault of the frozen engine; the
engine, its detection and its type answer are unchanged.

**Why this one.** The selection rule (largest minimum accuracy, as a proportion, over the five noise-free
development sets; `DC` `selection.rule`) picks F7b (0.980; `DC` `selection.best`); F6 corrected is second (0.973).
lambda 0.5 is the a-priori middle of the interval (F6 also chose kappa 0.5 on 13-node development data, F1
`dev/curves.json` `kappa_star`). Honest record: the selection rule and the lambda / cap grid were written after the
first curves (frozen, F6, F6 corrected, global, scaled, local middle) had been read on these development sets;
nothing was read on a sealed set. On the 13-node feeder F7b gives the same answer as F6 with kappa 0.5 for every fault
of every development set (per-fault columns `z_f7b` and `z_f6` of `dev/answers_n13_*.csv` agree; counts `DC`
`sets.n13_*.rules_vs_baseline.f7b` = `.f6_eps`), so its 13-node behaviour is that of the F6 rule already tested in
F1.

**Sample size** (`DC` `power_123`). Development effect against the baseline on the 123-node feeder: b 47/300,
c 0/300. Power of the exact one-sided McNemar test at alpha 0.05: 0.9998 at n 100 (`power_123.curve.100`); with
the conservative effect (Wilson lower bound of the F7b-only rate 0.120, upper bound of the baseline-only rate
0.013) 0.909 at n 100 and 0.785 at n 75 (`power_123.conservative.curve`). Rule: the smallest n of the grid with
conservative power >= 0.80, not below the round-1 n of 100. Result: **100 faults + 100 quiet windows**, the round-1
sizes, so C1-C5 keep their round-1 numbers unchanged. Queue cost: about 4 min for the 123-node draw (dev build
430 s for 320 events, `DB` `n123.run_s`).

**Primary verdict (pre-registered next).** Round-1 C1-C5 unchanged (round-1 code `evaluate_criteria`), with the
F7b zone answer in C3, on a new 123-node sealed draw (`revision.f7b.sealed123`, 100 + 100), plus a no-regression
criterion on a new 13-node sealed draw (`revision.f7b.sealed13`, 100 + 100): F7b zone correct >= frozen engine zone
correct on the same faults (development: +7 to +20 on every 13-node set). No secondary criterion: the round-1
criteria are kept as they are (2.5).

## 5. Costs and trade-offs

- F7b needs the network model (line impedances and the DT-to-bus map) at the control centre; the frozen rule needed
  only the tree. Errors in that model change s* and the lo values: swept in G11 (model line lengths uniform and per
  line).
- Relative margins are small in pp when the dip is small: F7b's advantage shrinks with meter noise (development:
  +29 over frozen at 0.5 %, +15 at 2 %, 123 dev), and is swept in G11 to 5 %.
- Two bolted SLG faults (buses 34 and 9, D about 38 pp) and one LLG fault with near-total LV collapse (bus 76,
  D 98.6 pp) give F7b's remaining errors on `n123_dev` (3/300, all one step upstream; `dev/answers_n123_dev.csv`).
- One more scalar (s*) and a per-bus table (lo) to keep with the network model; both are re-computed when the
  network changes.

## 6. What F7b will not fix

- Type errors (LLG typed as LL, all 12 round-1 type errors) and detection: F7b changes only the zone answer.
- The baseline's strength on lateral-heavy feeders: F7b must still beat a strong baseline.
- No field data; one extra topology; zones remain rule Z; symmetric line models; the RMS 10 ms model.
- The round-1 result: f7 stays FAIL; F7b is reported next to it, and its claim rests only on the new sealed draws.

## 7. Files

`src/revision/f7b_zone.py` (model, intervals, rules, power), `src/revision/f7b_data.py` (draws, builds, per-fault
dip tables, noise), `scripts/revision_f7b.py` (`dev-build`, `dev-noise`, `dev-curves`, `prereg`,
`seal-and-score`), `tests/revision/test_f7b.py`; outputs `dev/curves.json`, `dev/build_info.json`,
`dev/answers_<set>.csv` (per-fault answers; the documents, records and parquet tables are git-ignored).
