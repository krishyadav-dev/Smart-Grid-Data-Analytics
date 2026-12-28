# F3 pre-registration: theft detection on unseen attack forms (injection 5)

Package F3 of the fix plan (`results/final/revision/revision_fix_plan.md`, section F3; shortcomings S9, S10, S11;
reviewer comments 1 and 4). Written and committed **before** injection 5 exists (tag `revision-f3-cp1`). Dataset v2
only. Ground rules G7-G11 of the fix plan; G1-G6 of `results/final/revision/paper_revision_plan.md`.

**Status of everything below (decision D7, approved default):** an *extension designed after E3's results were seen*.
E3's results (`results/revision/e3/report.md`) stay the results of record. The design used only development data;
the test is one scoring of a fresh sealed injection 5.

## 1. Development data (G7) and what was looked at

| Data | Labels | Used for |
|---|---|---|
| Injection 4 (E3, N1-N4; `results/layer3_v2/ntl_inj4`, labels opened by E3 at 2026-12-28T06:44:35) | open | all F3 design choices |
| v2 development draw (Jokar h1-h6 thieves; `results/layer3_v2/ntl`, `ntl_4b`) | open since Stage 5 | the same choices, as a second development set |

No other test half was read. Injection 5 does not exist when this file is committed (`scripts/revision_f3_engines.py
inject` refuses to draw it unless tag `revision-f3-cp1` is an ancestor of HEAD and this file, the family registry,
the score module, `revision_f3_common.py` and `revision_f3_score.py` are unchanged since the tag).

Development records (committed with this file):
- `results/revision/f3/dev/design_dev.json` (`scripts/revision_f3_dev.py design`): the `frac` grid, the block-length
  grid, every detector and candidate fusion on both sets, and the two selection rules.
- `results/revision/f3/dev/lofo_inj4.json` (`... lofo`): leave-one-family-out on injection 4 (descriptive).
- `results/revision/f3/rehearsal_inj4.json` (`scripts/revision_f3_score.py rehearse`): the scoring code reproduces
  E3's committed Jokar update and C1 numbers on injection 4 exactly (macro AP, its interval, macro precision interval,
  per-family AP intervals; `reproduction_of_e3.passed` = true), and gives the F3 detectors' development values.

## 2. Frozen design

### 2.1 New scores (`src/revision/theft_general.py`; engine inputs only: head-end 15-min archive, roster, the C1 same-source mask)

Each is a household score at a cut-off day (data from 1 January to the cut-off), computed at the six month-ends
July-December; the 31 December value is the household score for AP; the month-end value ranks the month's 1 % list.

| Score | Day series | Household score | Aimed at | Settings |
|---|---|---|---|---|
| `block` | share of the day's energy in each 4-h block (00-04, ..., 20-24), log ratio to the mean share of the DT peers that day (C1's peers: other online households of the DT, same-source pairs excluded) | largest over the six blocks of C1's step t (`ntl_step.step_scan`, whole window, min 14 valid days a side, largest Welch t of a downward shift) | N4 (night-only), without fixing the night window | block 4 h [our choice, fixed before the block grid]; eps 0.01 [our choice] |
| `peak` | the day's largest 15-min value over its mean 15-min value, log ratio to the DT peers' mean | C1's step t | N2 (peak clipping) | eps 0.01 [our choice] |
| `frac` | C1's own series (log daily energy over the DT peers' mean, `ntl_step.peer_log_ratio`) | with m the household's median up to the cut-off and A = share of days below m - tau minus share above m + tau: A over the last W days minus A over the earlier days | N3 (intermittent) | tau = 0.5, W = 46 days, chosen by the rule below |

`frac` selection rule (written into `revision_f3_dev.py` before its grid was run): the grid point (form in
{level_asym, change_low, change_asym, low_only} x tau in {0.2, 0.3, 0.5, 0.7} x W in {31, 46, 61, 92}) with the largest
N3 AP on injection 4. Chosen: change_asym, tau 0.5, W 46 (`design_dev.json frac_selection.chosen`; N3 AP 0.192 against
0.189 for the runner-up change_asym 0.3/61, so the choice is within noise). An earlier exploratory pass, before the
grid script existed, tried level_asym (tau 0.3-1.0, W 31-366), change_low, change_asym and low_only (tau 0.3-0.7, W
61-92) on both development sets; its outcome is contained in the committed grid.

Block length: 4 h was fixed before the grid; the grid over 2, 3, 4, 6 h (`design_dev.json block_hours_grid`) is
descriptive (N4 AP 0.614 / 0.557 / 0.578 / 0.566 on injection 4).

### 2.2 Detectors scored on injection 5

| Name | What | Role |
|---|---|---|
| `fuse6_max` | rank fusion, **largest member rank** over Jokar update, Jokar static, C1, block, peak, frac (ranks over all households; a missing score ranks lowest; no weights) | **primary F3 detector** |
| `fuse3_mean` | mean rank of C1, Jokar static, Jokar update (the plan's fusion, fixed in advance) | reported |
| `block`, `peak`, `frac` | the single new scores | reported |
| `jokar_update`, `jokar_static`, `c1` | frozen Stage 5 Jokar circular fold (update primary, static ablation) and Phase 4b C1, run exactly as in E3 | comparison |

Fusion selection rule (written into `revision_f3_dev.py` before it ran): among the candidate fusions fuse3_mean,
fuse6_mean, fuse6_max and fuse_new3_max (max rank of block, peak, frac), the one with the largest mean of the two macro
APs (injection 4 N1-N4; development draw h1-h6). Chosen: fuse6_max (`design_dev.json fusion_selection`: 0.621 against
0.557 fuse_new3_max, 0.329 fuse3_mean, 0.326 fuse6_mean). On the development draw Jokar was trained on h1-h6 and C1 was
selected on it, so every value there is in sample.

Month-m list of a fusion: the members' month-m list scores are ranked and fused the same way; eligible = online in
month m (the C1 rule). Ties: household order (`evaluate.inspection_lists`).

### 2.3 Development values (not a test; for orientation only)

From `results/revision/f3/rehearsal_inj4.json`, key `inj4_development.detectors.<d>.family_sets.all_six` (here N1-N4):
fuse6_max macro AP 0.426 [0.363, 0.517], 183 distinct thieves at 1 %; Jokar update 0.156 [0.127, 0.209], 117; C1
0.163 [0.135, 0.242], 61; fuse3_mean 0.165 [0.128, 0.317], 113. Per family, fuse6_max: N1 0.601, N2 0.561, N3 0.082,
N4 0.460. The frac score alone reaches N3 0.192, but the max fusion dilutes it (N3 0.082); this is expected to show on
injection 5 too.

## 3. Injection 5 (the sealed test)

- Drawn by `scripts/revision_f3_engines.py inject` only after this commit is tagged. Population: dataset v2 rebuilt and
  hash-checked (`simulation_v2.check_reproduction`). Thieves: round(p x 5,824), p the v2 share (497), among households
  not "mostly zero"; kind uniform over N1-N6; onset uniform over 2024; the attack persists after onset
  (`theft_families_f3.assign_families`, the E3 rules). **New named streams** `theft.pick/v2_inj5`,
  `theft.attack/v2_inj5` (never used before: the earlier draws used no tag, `inj2`, `v2`, `v2_inj3`, `v2_inj4`).
- Files: `theft_reinjection.write` (v2 cache, `sweep=False`, no ideal meters) into `results/year_2024_v2_inj5`; label
  files moved unread to `sealed/` with the drawn parameters; SHA-256 in `results/layer3_v2/ntl_inj5/sealed.json`
  (with this pre-registration's commit id). Leakage entries `INJ5_*` added to `src/analytics/leakage.py` (injection 3
  and 4 entries unchanged).
- Engine steps, no labels, one heavy-queue slot (`revision_f3_engines.py all`): head-end archive (E3's archive code,
  paths only), Jokar circular fold update and static (E3's Jokar code, paths only), C1 (`run_phase4b.engine_scores`),
  the three F3 scores.

| Family | Form | Drawn per thief | Source of the form | New relative to h1-h6 and N1-N4? |
|---|---|---|---|---|
| N1-N4 | E3's forms and ranges, unchanged | fresh draws on the injection 5 streams | E3 (R3, R2, R4) | no: an in-family check of the design |
| N5 offset | reported = max(x - gamma, 0), gamma constant per thief | gamma = g x the thief's mean true value over the attacked days, g ~ U(0.2, 0.8) [our choice of range: FDI1/FDI5 of R2] | R2 Table I FDI3 | yes: no h or N form subtracts a constant (h1/N3/N4 scale, h2 zeroes a window, h3 scales per hour, h4/h5 use the day mean, h6 reverses, N1 ramps a scale, N2 caps) |
| N6 peak-to-off-peak shift | a share s of the 18:00-22:00 energy is removed there and added evenly over 22:00-06:00, same day; energy unchanged | s ~ U(0.2, 0.9) [our choice]; windows [our choice] | R5 Attack Class 3A | yes: h5 flattens the whole day and h6 reverses it; N1-N4 reduce energy. Load-shifting, like h5/h6 |

Considered and not added (`references.md`): Bhattacharjee-Das deductive mode (same class as N5), camouflage and
F-DETA 1B/2B/3B (need honest neighbours over-reported, not drawable as a thief family here), F-DETA 1A/2A (scaling
class), 4B (needs ADR and real-time pricing).

## 4. Metrics and pass / fail criteria (G9)

Scoring code `scripts/revision_f3_score.py open`, once; it writes `results/layer3_v2/ntl_inj5/labels_opened.json`
before reading a label and `results/revision/f3/scored_once.json` after. Targets as E3 (`evaluate.fold_targets`:
1 = thief of family k with onset by 31 December; 0 = honest; other families excluded). For every detector of 2.2 and
family k: AP of the household score and its prevalence; cluster-bootstrap interval (56 source groups, 2,000 resamples,
stream `revision.f3.inj5.boot`, percentile); above-chance rule (lower AP bound > prevalence; E3's rule); precision at
the 1 % monthly budget (July-December), distinct thieves found, honest-day rate (a); Jokar also honest-day flag rate
(b). Macro AP and macro precision at 1 % with intervals over three family sets: all six, re-drawn N1-N4, new forms
N5-N6. Paired differences (same resample) of each F3 detector minus each frozen detector: per-family AP, macro AP and
macro precision at 1 % per family set.

| Id | Criterion (fuse6_max = primary) | Pass if |
|---|---|---|
| **H1** | macro AP over N1-N6, fuse6_max - Jokar update | lower 95 % bound > 0 |
| H2 | the same against C1 and against Jokar static | both lower bounds > 0 |
| **H3** | macro AP over the new forms N5-N6, fuse6_max - Jokar update | lower bound > 0 |
| H4 | AP on each of N2, N3, N4 (E3's failure families), fuse6_max - Jokar update | lower bound > 0, each reported |
| H5 | fuse6_max above chance on every family N1-N6 | all six |
| H6 | macro precision at 1 % over N1-N6, fuse6_max - Jokar update | lower bound > 0 |
| H7 | in-family check: fuse6_max macro AP over the re-drawn N1-N4 | upper 95 % bound >= the injection 4 development value 0.4257 (`design_dev.json detectors.inj4.fuse6_max.macro_ap`) |

**Verdict:** pass = H1 and H3 pass; partial = H1 passes and H3 fails; fail = H1 fails. H2 and H4-H7 are secondary and
each reported as pass or fail. A failed criterion is reported as failed. Anything computed after the opening and not
listed here is labelled "after results, descriptive". Pre-registered descriptive outputs: AP per parameter tercile per
family (N1 s_max and ramp days, N2 clip fraction, N3 ON share, N4 mean alpha, N5 offset fraction, N6 shift share) for
the frozen detectors and fuse6_max; all six families as one target.

## 5. Stress test (G11; development data only, any time)

The new scores rely on two modelling assumptions: honest households' within-day shape is stable against their DT
peers (block, peak), and the attack windows and depths of the E3 families. `scripts/revision_f3_stress.py` applies
synthetic attacks in memory to 200 honest households of the development draw (stream `revision.f3.g11`; onset uniform
over days 0-300) and reports the AP of the aimed-at score at 31 December against the remaining honest households:
(a) a window-limited scaling (alpha ~ U(0.1, 0.8) per day) with start 0, 4, 8, 12, 16, 20, 22 h and length 2, 4, 8 h
(block); (b) the 22:00-06:00 window at fixed alpha 0.1-0.95 (block); (c) clipping at fixed c 0.2-0.95 (peak);
(d) intermittent days at fixed ON share 0.05-0.9 (frac); (e) day-to-day hourly shape noise added to every household
(lognormal sigma 0-0.8) with (b) at alpha ~ U(0.1, 0.8) (block). Breaking point [our choice]: the first sweep value
at which AP falls below 2 x the prevalence. Reported with the full curves; it changes no design element.

## 6. Order

1. Commit this file, the development records, the code and tests; tag `revision-f3-cp1`.
2. `revision_heavy.py --label f3-inj5 -- python scripts/revision_f3_engines.py all` (draw, archive, engines).
3. Commit the engine run records (no labels).
4. `revision_f3_score.py open` once; commit `test_results.json` unedited; report (`report.md`, `results.json`);
   tag `revision-f3-cp2`.
