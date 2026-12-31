# E4 report: frozen C1 on the real SGCC theft labels (technical record for the authors)

Status: **completed, after review** (reviewer comment 4). Branch `revision/e4-sgcc`. Plan: `results/final/revision/paper_revision_plan.md`
section 4 E4. This is a technical record, not paper text.

**Result in one line:** on real SGCC labels the frozen C1 shows **no signal**. Its AUC is **below 0.5** (0.424 mean over 20
random peer partitions), and it is far below Zheng's CNN on the same 8,474 test rows (AUC 0.767). By the reading rules fixed
before scoring, this is "no signal shown" and "below the CNN" for every seed. It is a negative result and is reported as one.

## 1. What was done

1. Collected label-free facts of the raw SGCC matrix (`data_facts.json`; FLAG not read) to decide whether C1 transfers.
2. Froze the design and reading rules (`design.md`, `design.json`) and committed them with the scoring script and its tests
   **before** any C1 score on SGCC existed and before any label was read: commit `3064aea`, tag `revision-e4-cp1`
   (`design.json` `frozen_at` 2026-12-28T00:53:17). The scoring script checks its own hash against `design.json`.
3. Scored once through the heavy queue (`scripts/revision_e4_sgcc_c1.py score`, 1,800 s, `results.json` `elapsed_s`).
   All C1 scores were written at 01:47:28 and the labels were opened at 01:47:31 (`labels_opened.json`).
4. After the results, one descriptive analysis (not pre-registered) of why the AUC is below 0.5
   (`scripts/revision_e4_after.py`, `after_results_descriptive.json`).

Design in brief (full detail and sources in `design.md`): raw kWh from `sgcc.load_matrix` (not `zheng_preprocess`); the
Zheng split test rows (8,474, checked identical to the stored CNN test rows); frozen C1 = `C1__t__whole` (ε 0.1 kWh, L 14
valid days, Welch t at the largest-t downward step, whole 1,034-day record) through `ntl_step.c1_scores(..., exclude=None)`;
peers = random groups of 448 consumers (the v2 mean households per DT, [our choice]) from stream
`revision.e4.peers/g448/{draw}`, 20 draws; secondary = the same on data cleaned with `sgcc.feeder_preprocess`; group sizes
50 and 2,000 as descriptive sensitivity. The v1 pools were never used; no dataset v1 or v2 simulation file was read.

## 2. Results

Test rows: 8,474, thieves 735, thief share 0.0867 (`results.json` `data.test_rows`, `data.test_thieves`,
`data.test_thief_share`). All values below are from `results/revision/e4/results.json` unless another file is named.

### 2.1 Primary and comparison (mean, with min–max over draws or seeds)

| Method | AUC | AP | MAP@100 | MAP@200 | Key |
|---|---|---|---|---|---|
| C1 raw kWh, G 448, 20 draws (**primary**) | 0.4238 (0.4150–0.4300) | 0.0782 (0.0768–0.0794) | 0.1554 (0.1329–0.2124) | 0.1207 (0.1114–0.1540) | `primary` = `c1."raw\|g448\|t\|whole".mean_and_range` |
| C1 cleaned (`feeder_preprocess`), G 448, 20 draws | 0.4229 (0.4155–0.4283) | 0.0783 (0.0766–0.0796) | 0.1885 (0.1449–0.2571) | 0.1448 (0.1179–0.1867) | `secondary_cleaned` |
| Zheng Wide & Deep CNN, 3 seeds (stored scores) | 0.7672 (0.7591–0.7734) | 0.3421 (0.3326–0.3520) | 0.8420 (0.7971–0.8692) | 0.7625 (0.7069–0.8023) | `cnn.mean_and_range` |
| Random ranking | 0.5 | 0.0867 | – | – | `references_descriptive.random_ap_equals_prevalence` |
| Zheng et al. 2018, Table III, Wide & Deep CNN at 80 % (published, different split) | 0.7815 | – | 0.9503 | 0.9093 | Zheng, TII-17-2030, Table III, PDF p. 7 |

The CNN AUCs recomputed here from `results/layer3/sgcc_full/test_scores.npz` equal the earlier summary for all three seeds
(`cnn.auc_matches_summary`). The CNN AP values are computed here for the first time (the earlier summary had none).

Precision in the top 1 % (85 rows) and top 5 % (424 rows):

| Score | P top 1 % | P top 5 % | Key |
|---|---|---|---|
| C1 raw, draw 0 | 0.0824 | 0.0825 | `c1."raw\|g448\|t\|whole".per_draw[0]` |
| C1 raw, range over 20 draws | 0.0824–0.0941 | 0.0731–0.0873 | same, `per_draw[*]` |
| C1 cleaned, draw 0 | 0.0941 | 0.0802 | `c1."cleaned\|g448\|t\|whole".per_draw[0]` |
| CNN seeds 20261030 / 31 / 32 | 0.6706 / 0.7765 / 0.7529 | 0.4505 / 0.4552 / 0.4505 | `cnn.per_seed.*` |

### 2.2 Intervals and the pre-registered readings

2,000 consumer resamples, stream `revision.e4.boot`, the same resamples for every score (`bootstrap.resamples`,
`bootstrap.ci95`, `bootstrap.paired_difference_ci95`).

| Score | AUC 95 % | AP 95 % |
|---|---|---|
| C1 raw, draw 0 | [0.3999, 0.4480] | [0.0716, 0.0882] |
| C1 cleaned, draw 0 | [0.3991, 0.4468] | [0.0719, 0.0898] |
| CNN seed 20261030 | [0.7496, 0.7882] | [0.2985, 0.3690] |
| CNN seed 20261031 | [0.7383, 0.7785] | [0.3078, 0.3784] |
| CNN seed 20261032 | [0.7536, 0.7928] | [0.3181, 0.3895] |

| Paired difference (C1 − CNN) | AUC 95 % | AP 95 % | Reading |
|---|---|---|---|
| raw d0 − seed 20261030 | [−0.3784, −0.3100] | [−0.2905, −0.2197] | below |
| raw d0 − seed 20261031 | [−0.3694, −0.3004] | [−0.2998, −0.2277] | below |
| raw d0 − seed 20261032 | [−0.3833, −0.3132] | [−0.3100, −0.2391] | below |
| cleaned d0 − seed 20261030 | [−0.3798, −0.3111] | [−0.2899, −0.2181] | below |
| cleaned d0 − seed 20261031 | [−0.3701, −0.3017] | [−0.2986, −0.2263] | below |
| cleaned d0 − seed 20261032 | [−0.3839, −0.3142] | [−0.3096, −0.2382] | below |

- **Signal rule** (design §5: AUC interval above 0.5 and AP interval above 0.0867): **not met.** The AUC interval
  [0.3999, 0.4480] lies wholly **below** 0.5; the AP interval [0.0716, 0.0882] contains the thief share. Reading:
  **no signal shown**. The AUC is in fact significantly below random.
- **Against the CNN:** below for every seed, AUC and AP, raw and cleaned.

### 2.3 Descriptive (pre-registered, no claim)

Other C1 configurations and group sizes (mean over draws; `c1.<variant>|g<G>|<score>|<window>.mean_and_range`):

| Configuration | G 448 raw (20 draws) AUC / AP | G 50 raw (5) AUC | G 2,000 raw (5) AUC | G 448 cleaned (20) AUC |
|---|---|---|---|---|
| t, whole (**frozen**) | 0.4238 / 0.0782 | 0.4300 | 0.4196 | 0.4229 |
| size, whole | 0.4817 / 0.1025 | 0.4806 | 0.4832 | 0.4829 |
| t, w56 | 0.4831 / 0.0935 | 0.4791 | 0.4834 | 0.4844 |
| size, w56 | 0.5614 / 0.1165 | 0.5477 | 0.5622 | 0.5625 |
| t, w28 | 0.5142 / 0.0988 | 0.5124 | 0.5145 | 0.5135 |
| size, w28 | 0.5594 / 0.1173 | 0.5544 | 0.5636 | 0.5565 |

- The group size changes the frozen configuration's AUC by at most about 0.01 (0.4196–0.4300). Cleaning the outliers
  changes almost nothing (0.4238 against 0.4229).
- The best of the six configurations on SGCC (size, w56 or w28: AUC about 0.56) was **not** the one frozen on v2; picking it
  now would be selection on the test labels, so it is reported only as a description.
- Label-free reference scores (`references_descriptive`): the share of missing days alone gives AUC **0.5812**, AP 0.1173,
  i.e. more than the frozen C1; the share of zero days gives AUC 0.4625, AP 0.0771.
- Located step, raw draw 0 (`located_step_raw_d0`): 7,298 test rows have a located downward step and 1,176 do not. The
  thief share is **0.0750** with a step and **0.1599** without one.
- C1 raw draw 0 on all 42,372 consumers (`c1_all_consumers_raw_d0_descriptive`): AUC 0.4008, AP 0.0719 (3,615 thieves).
  Not a comparison with the CNN, which trained on 33,898 of these labels.

### 2.4 After results, descriptive (not pre-registered)

`after_results_descriptive.json` (`mean_and_range`, 20 raw draws):

| Quantity | Mean (range) |
|---|---|
| AUC of "has a located step" as the score | 0.4362 (0.4331–0.4413) |
| C1 AUC among rows with a located step only | 0.4809 (0.4717–0.4914) |
| C1 AP among rows with a located step only | 0.0753 (0.0733–0.0767) |
| Thief share among rows with a located step | 0.0750 (0.0744–0.0759) |

Reading (descriptive): most of the shortfall below 0.5 comes from rows with **no located downward step**, which score 0
under the engine's rule and are about twice as often thieves. Among rows that do have a step, C1's t ranks thieves about at
random (AUC 0.48). So C1 has no positive real-label signal on SGCC here; it does not rank thieves in reverse in any useful
way either. Turning the score upside down (1 − 0.424 = 0.576) would be a direction chosen after seeing the labels and is not
claimable.

## 3. Interpretation limits (stated, not tested)

Why the SGCC thieves lack a downward step is not established. Possible reasons, none checked: the labels may mark consumers
who stole for the whole record (no onset inside it, so no step, design T9); the labels carry no onset date and are of
unknown quality; the random peers (8.5 % thieves) normalise only the regional day pattern, not a local transformer; SGCC
missingness is related to the label (the missing share alone gives AUC 0.58). C1 was designed for one persistent reduction
from a known-to-exist onset within the scored year (Jokar h1–h4 on v2); SGCC does not supply that structure.

What this does and does not show:
- It **does** show that C1's v2 performance (macro AP 0.408 on injection 3, `results/final/phase4/test_results.json` `main_table_by_lambda_true_pct.0.method.average_precision` = 0.4076, as
  reported in `results/final/final_report.md` §4.3) does **not** carry over to the real SGCC labels under this protocol.
- It does **not** show that C1 fails on real Indian theft with true transformer peers and 15-minute AMI data: daily Chinese
  data, random peers and unlabelled onsets are a different setting. It is a sanity check, not a validation, as planned.
- The CNN comparison is supervised (33,898 labelled training consumers) against unsupervised (no labels) on the same rows.

## 4. Deviations from the plan and from this experiment's own steps

1. Plan says "compare against `V.sgcc_full_flags`": the labels were read with `evaluate.sgcc_full_flags` (explicit path) and
   the CNN was compared through its stored test scores, as the task allowed. Not a change of substance.
2. The paper states 1,035 days; the CSV has 1,034 date columns (`data_facts.json` `days`). Recorded, not corrected.
3. Plan calls E4 "light compute"; scoring took 1,800 s (60 full-data C1 runs × 6 configurations plus 2,000 bootstrap
   resamples), so it went through the heavy queue.
4. One after-results analysis (§2.4) was added, labelled as such.
5. `docs/References/README.md` asks that verified locations be added to its index; `docs/` is a read-only junction here, so
   they are recorded in `references.md` instead.
6. Process note: a test command that also ran `tests/revision/test_revision_infra.py` waited in the heavy queue (its queue
   test needs the lock) and was stopped; that test file was not rerun here. The checkpoint 1 commit was made with
   `core.hooksPath` set empty; no hook exists in this repository (none in the hooks folder, no hooksPath, no pre-commit
   config), so no check was skipped.

## 5. Files

| File | What |
|---|---|
| `design.md`, `design.json` | Pre-registration (committed in `revision-e4-cp1` before scoring) |
| `data_facts.json` | Label-free facts of the raw matrix |
| `references.md` | Source read (Zheng et al. 2018) with tables and pages |
| `labels_opened.json` | Time the labels were opened (once) |
| `results.json` | All pre-registered results (headline keys: `primary`, `secondary_cleaned`, `cnn`, `bootstrap`) |
| `after_results_descriptive.json` | §2.4 |
| `c1_scores.npz` (git-ignored, regenerable) | Every C1 score of every run, all 42,372 rows |
| `scripts/revision_e4_sgcc_c1.py`, `scripts/revision_e4_after.py`, `scripts/revision_e4_tables.py` | Scoring, after-results analysis, table printer |
| `tests/revision/test_e4_sgcc_c1.py` | 8 tests (groups, chunked C1 equals one engine call, metrics, bootstrap, design lock) |
