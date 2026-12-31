# F4 design and pre-registration: why the frozen C1 fails on the real SGCC labels

Status: **pre-registration**, written and committed (tag `revision-f4-cp1`) **before** the F4 diagnosis read any SGCC
label and before any F4 score on the test rows existed. Fix plan: `results/final/revision/revision_fix_plan.md` section
F4, shortcoming S12 (reviewer comments 1, 3, 4). Machine-readable copy: `design.json` (the script refuses to run if its
own hash, the module's hash or its settings differ from it). Code: `scripts/revision_f4_sgcc.py`,
`src/revision/f4_sgcc.py`. Tests: `tests/revision/test_f4_sgcc.py`. This is a technical record, not paper text.

Author decision D7 applies: anything F4 finds is an **extension designed after the E4 results were seen**, reported next
to the E4 result, which stays the result of record (frozen C1, AUC 0.424, `results/revision/e4/results.json` `primary`).

## 0. What is already known, and what that means for this design (read first)

| Already seen | Where | Consequence |
|---|---|---|
| E4 opened the 8,474 test-row labels once (2026-12-28 01:47:31) | `results/revision/e4/labels_opened.json` | The test rows are **not fresh**. |
| On those rows: frozen C1 AUC 0.424; missing-day share alone AUC 0.581; thief share 0.160 without a located downward step against 0.075 with one; C1 among rows with a step AUC 0.48; the other five C1 configurations up to AUC 0.56; 1 − AUC = 0.576 noted as not claimable | `results/revision/e4/results.json` `primary`, `references_descriptive`, `located_step_raw_d0`, `c1`; `after_results_descriptive.json` | Causes (a)–(c) and the cause (d) added here were **named after** these results. |
| E4 also reported one aggregate on all 42,372 consumers (C1 AUC 0.4008), which used the training labels | `results.json` `c1_all_consumers_raw_d0_descriptive` | The training labels were used once, in aggregate, never for a design. |

Therefore:
1. **G7.** Every design step here uses the **training split only** (the 33,898 non-test rows of the same Zheng split;
   2,880 thieves per `results/layer3/sgcc_full/summary.json` `split`). The diagnosis reads training labels through
   `f4_sgcc.training_labels`, which drops every test-row value before returning (unit-tested). No test-row label is read
   until `score`.
2. **G8, deviation stated in advance.** No unopened SGCC set exists. The plan (F4 item 3) names the 8,474 E4 test rows
   as the scoring set; they are also the only rows with stored CNN scores. So the final scoring is **once, with new
   random streams, after the freeze commit**, but on rows whose labels were opened by E4. A variant's test number is a
   second look at those rows, not a fresh-data confirmation. The evidence F4 adds that is free of the test rows is the
   **training-split diagnosis**. The report states this next to every test number.
3. **G9.** The rules below decide; failures are reported as failures. Anything else is "after results, descriptive".

## 1. Inputs (unchanged from E4)

| Item | Value | Source |
|---|---|---|
| Data | `data/fallback/SGCC_theft_detecton_data/data set.csv`, raw kWh via `sgcc.load_matrix` (42,372 × 1,034, 25.6 % missing) | `results/revision/e4/data_facts.json` |
| Split | `zheng_cnn.random_split`, seed 20261030, 20 % test: 8,474 test rows (checked against `results/layer3/sgcc_full/test_scores.npz` `test_rows`), 33,898 training rows | E4 `design.md` §1 |
| Frozen C1 | `C1__t__whole`: `ntl_step.peer_log_ratio` (ε 0.1 kWh, exclude=None) then `ntl_step.step_scan(y, None)` (L 14 valid days), score = Welch t at the largest-t downward step, 0 without a step. `f4_sgcc.scan_whole` calls exactly these (unit test: equal to `c1_scores[("t","whole")]`) | `config/layer3_ntl_4b_frozen.yaml`, `src/analytics/ntl_step.py` (not edited) |
| Peers | Random groups of 448 (E4's rule `random_groups`), all 42,372 consumers as peers (label-free) | E4 `design.md` §3 |
| CNN | Stored test scores, three seeds | `results/layer3/sgcc_full/test_scores.npz` |

Not used: `zheng_preprocess`, the v1 pools (`sgcc.eligibility`, `build_pools`, `map_to_sgcc`,
`results/year_2024/sgcc_detector_*`), any dataset v1 or v2 simulation file.

Label-free facts used to fix settings (training rows; computed before this commit, no label read): missing share
quartiles 0 / 0.1 / 0.6, 39 % of rows have leading missing days (36 % more than 100), 87 % have interior gaps, 2 % have
trailing gaps; 16 % of consumers have a median day of 0 kWh. Missing-share strata counts in the training rows with the
edges below: 7,261 / 9,566 / 5,607 / 3,011 / 8,453.

## 2. Settings [our choice unless a source is named]

| Setting | Value |
|---|---|
| Development peer draws | 5, stream `revision.f4.dev.peers/g448/{draw}`; the bootstrap and all extra scores use draw 0 |
| Level-matched peers (cause c) | consumers ordered by median present-day kWh (ties broken by a permutation of stream `revision.f4.dev.matched`; at scoring `revision.f4.score.matched/{draw}`), cut into 95 contiguous groups (round(42,372 / 448)) |
| Missing-share strata (cause b) | [0, 0.01], (0.01, 0.10], (0.10, 0.30], (0.30, 0.60], (0.60, 1] of the record's days |
| Imputation I1 (cause b) | Zheng et al. 2018 Eq. (1) on raw kWh: isolated gap → mean of its neighbours, other gaps → 0 (`sgcc.zheng_eq1`; Zheng, TII-17-2030, §IV-A, Eq. (1), PDF p. 3, see `references.md`) |
| Imputation I2 (cause b) | interior gaps linearly interpolated in time; leading and trailing gaps stay missing |
| Bootstrap | 2,000 resamples of training rows, stream `revision.f4.dev.boot`, the same resamples for every statistic; percentile 95 % intervals |
| Scoring | 20 new peer draws `revision.f4.score.peers/g448/{draw}`; bootstrap 2,000 test-row resamples, stream `revision.f4.score.boot` |
| G11 sweep | training split; record window = last W days, W ∈ {1,034 (whole), 730, 365, 180, 90} at G 448; group size G ∈ {50, 2,000} at the whole record; peers `revision.f4.dev.sweep.peers/g{G}`; 500 resamples |

All stream names are new (none starts with `revision.e4`; unit-tested).

## 3. Hypotheses and the rule for "cause supported" (training split only)

Notation: y_i,d = frozen peer log ratio; "C1" = frozen C1 t on random peers draw 0; AUC with thieves as positives;
[lo, hi] = 95 % bootstrap interval.

| Cause | What it predicts | Statistics | **Supported if** |
|---|---|---|---|
| (a) whole-record theft, no onset inside the record | thieves' downward steps are no stronger than honest consumers'; thieves sit lower than their peers throughout | a-i: AUC of C1 among rows with a located downward step. a-iii: AUC of the level score −median_d y_i,d | a-i lo ≤ 0.5 **and** a-iii lo > 0.5 |
| (b) label-related missingness | the missing share differs by label, and C1's ranking is distorted by it | B1: AUC of the missing share. B2: stratified AUC of C1 (thief–honest pairs within a stratum only) minus pooled C1 AUC. B3a / B3b: AUC of C1 on I1 / I2 minus C1 on the masked data (the engine's NaN rule) | B1 interval excludes 0.5 **and** at least one of B2, B3a, B3b has lo > 0 |
| (c) random peers | peers matched by consumption level remove a level confound | AUC(C1 with level-matched peers) − AUC(C1 random peers) | lo > 0 |
| (d) theft ended inside the record (**added by F4**, not in E4's list) | thieves show an upward step against their peers | AUC of the largest-t **upward** step (frozen `step_scan` on −y; 0 without a step) | lo > 0.5 |

Paired differences use the same resamples. Several causes may be supported at once. Implemented in `f4_sgcc.decide`
(unit-tested on constructed intervals).

Descriptive, pre-registered, no rule: AUC and AP of every score per development draw (mean and range); the step position
(τ / 1,034) in tenths and its quantiles, and the step t quantiles, for thieves and honest consumers, downward and upward,
with the two-sample KS statistic; thief share with and without a located step (both directions); per missing stratum:
rows, thieves, C1 / upward-t / level AUC, share with a downward step; AUC of the leading-missing-day count.

## 4. The variant scored for each supported cause (fixed now)

| Cause | Variant id | Score (unsupervised; no label, nothing fitted) |
|---|---|---|
| (a) | `a_level` | −median over present days of y_i,d (random peers); 0 if no valid day |
| (b) | one of `b1_c1_imputed_zheng_eq1` (C1 on I1), `b2_c1_imputed_linear` (C1 on I2), `b3_c1_stratum_percentile` (C1 t's average-rank percentile within its missing stratum, ranked among all 42,372 rows, label-free) | **selection rule:** the member with the highest training AUC (draw 0); ties → the first listed |
| (c) | `c_c1_matched` | frozen C1 t with level-matched peers |
| (d) | `d_up_t` | Welch t of the largest-t upward step (frozen `step_scan` on −y) |

If **no** cause is supported: stop. `score` writes `scored_once.json` with `scored: false`; no variant and no test label
is touched.

Order of work: this commit (`revision-f4-cp1`) → `diagnose` (heavy queue) → `sweep` (heavy queue) → commit of
`diagnosis.json` and `sweep.json` (the variant freeze, tag `revision-f4-cp1b`) → `score` once (heavy queue).

## 5. Final scoring and pass / fail (fixed now)

On the 8,474 test rows, for each variant to score and for the frozen C1 (both on the same 20 new peer draws), AUC, AP,
MAP@100, MAP@200, precision in the top 1 % and 5 %: mean and range over draws; the CNN seeds from the stored scores.
Intervals: draw 0, 2,000 resamples, the same for every score; paired differences variant − frozen C1 and
variant − each CNN seed.

| Criterion | Rule (draw 0) |
|---|---|
| P1 signal (E4's rule) | AUC lo > 0.5 **and** AP lo > test thief share |
| P2 better than frozen C1 | paired AUC difference (variant − frozen C1) lo > 0 |
| **PASS** | P1 and P2 at 95 %. Also reported at the Bonferroni level 1 − 0.05 / k (k = number of variants scored); a pass only at 95 % is stated as such |
| Against the CNN | per seed: "above" / "below" / "not distinguished" from the paired AUC interval; supervised against unsupervised, reported as it is |

A variant that fails is reported as failed. Because the test rows were opened by E4 (section 0), even a PASS is worded
as "consistent with the training-split diagnosis on the already-opened E4 test rows", not as fresh-data validation.

## 6. Once only

`diagnose`, `sweep` and `score` each refuse to run if their output exists; all three check the script and module hashes
against `design.json`. `score` also requires `diagnosis.json` to be committed and unchanged, writes every score to
`test_scores_f4.npz` (git-ignored) before reading FLAG, then writes `scored_once.json` (pre-registration commit,
freeze commit, times, hashes) and reads FLAG once.

## 7. Limitations known before the diagnosis

Chinese daily data 2014–2016; labels without onset date and of unknown quality; no transformer topology (random or
level-matched peers only); the test rows are not fresh (section 0); the diagnosis can show which explanation the
training labels support, not why the data provider labelled a consumer; several causes are tested on the same rows
(each rule at 95 %, no family-wise correction at the diagnosis stage).
