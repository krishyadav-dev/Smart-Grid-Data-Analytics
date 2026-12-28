# F4 report: why the frozen C1 fails on the real SGCC labels (technical record for the authors)

Status: **complete** (diagnosis, sweep, single scoring done; tag `revision-f4-cp2`). Branch `revision/f4-sgcc-diagnosis`. Fix plan
`results/final/revision/revision_fix_plan.md` section F4, shortcoming S12 (reviewer comments 1, 3, 4). Pre-registration
`design.md` / `design.json` (commit `ea7e969`, tag `revision-f4-cp1`). This is a technical record, not paper text.

Author decision D7: everything here is an **extension designed after the E4 results were seen**. The E4 result stays the
result of record: frozen C1 on the 8,474 test rows, AUC 0.4238 (mean of 20 draws), AP 0.0782
(`results/revision/e4/results.json` `primary`).

**Result in brief.**
- Training split (33,898 rows, test labels not read): of the three causes E4 named, (a) whole-record theft is **not
  supported** (thieves consume *more* than their peers, level AUC 0.3830); (b) label-related missingness and (c) random
  peers **meet their pre-registered rules but explain little** (every fixed C1 stays below 0.5). The cause F4 added,
  (d) an **upward** step against peers inside the record, is clearly supported (AUC 0.6525 [0.6418, 0.6633]).
  (`diagnosis.json` `point_draw0`, `bootstrap.ci95`, `decision`.)
- Single scoring on the 8,474 E4 test rows (already opened by E4, so a second look, not fresh data), draw 0, 95 %:
  `d_up_t` **PASS** (AUC 0.6259 [0.6042, 0.6475], AP 0.1273 [0.1152, 0.1425] against thief share 0.0867; +0.16 to
  +0.24 AUC over frozen C1), also at the Bonferroni level; `c_c1_matched` **FAIL** (above frozen C1 but no signal,
  AUC 0.4395 [0.4159, 0.4626]); `b1_c1_imputed_zheng_eq1` **FAIL** (AUC 0.4391 [0.4173, 0.4602], not above frozen
  C1). The CNN (supervised) stays above every variant on every seed (CNN AUC 0.7672 mean).
  (`results.json` `verdict`, `bootstrap.ci.95`, `scores.*.per_draw[0]`, `cnn.mean_and_range`.)
- G11: `d_up_t` holds over peer group sizes 50–2,000 but breaks when the record is cut to its last 180 days
  (`sweep.json` `breaking_point`).
- So C1 fails on SGCC mainly because the SGCC theft labels go with consumption that **rises** against peers inside
  the record, the opposite direction of the step C1 looks for. Why the labels behave like this cannot be told from
  the data (no onset dates).

## 1. What was done

1. Pre-registered (before any SGCC label was read by F4) four candidate causes, a rule for "cause supported" for each,
   the variant that each supported cause would get, the selection rule inside the missingness family, the pass/fail
   criteria for the single test scoring, new random streams, and a G11 sweep (`design.md` §3–§6). Committed as
   `ea7e969`, tag `revision-f4-cp1`; the script and module hashes are locked in `design.json`.
2. Ran the diagnosis on the **33,898 training rows only** through the heavy queue (`diagnose`, 512 s,
   `diagnosis.json` `elapsed_s`). Training labels read at 2026-12-28T15:08:06 (`diagnosis.json`
   `training_labels_read_at`); `test_labels_read` = false. The decision followed mechanically from the rules.
3. Ran the G11 sweep on the training rows (`sweep`, `sweep.json`; heavy queue 16:25:05–16:31:43, rc 0). §4.
4. Froze the diagnosis and sweep in commit `001b170` (tag `revision-f4-cp1b`) and scored the three selected variants
   **once** on the 8,474 E4 test rows, next to the frozen C1 on the same 20 new peer draws and the stored CNN scores
   (heavy queue 18:50:57–19:46:13, 3,316 s, rc 0; `results.json` `elapsed_s` 3305.3). Every score was written to
   `test_scores_f4.npz` at 19:39:00 before the labels were read at 19:39:09 (`scored_once.json`
   `scores_written_at`, `labels_opened_at`; `preregistration_commit` ea7e969, `freeze_commit` 001b170). §5–§6.
   The scoring ran slower than the diagnosis because the machine was also under other load; this changes no number.

## 2. Integrity: what is and is not fresh

- The training split is development data (G7). E4 used its labels once, in one aggregate number (C1 on all 42,372
  consumers, AUC 0.4008, `results/revision/e4/results.json` `c1_all_consumers_raw_d0_descriptive.auc`); no design was
  made on it before F4.
- **The test rows are not fresh (deviation from G8, stated in the pre-registration §0).** E4 opened their labels at
  2026-12-28T01:47:31 (`results/revision/e4/labels_opened.json`). No unopened SGCC set exists, and the stored CNN scores
  exist only for these rows. The four causes were named after the E4 test results were seen, and E4 already reported
  that 1 − AUC of the frozen C1 is 0.576 on these rows (E4 report §2.4, "not claimable"). Any test number for a variant
  below is therefore a **second look at already-opened rows**, scored once with new peer streams after the freeze. The
  evidence of F4 that is independent of the test rows is the training-split diagnosis (§3).
- New random streams only: `revision.f4.dev.*` (diagnosis, sweep) and `revision.f4.score.*` (scoring)
  (`design.json` `settings`).

## 3. Training-split diagnosis (pre-registered rules)

Training rows 33,898, thieves 2,880, thief share 0.0850 (`diagnosis.json` `data`). Bootstrap: 2,000 training-row
resamples, stream `revision.f4.dev.boot` (`bootstrap.resamples`). Point values are draw 0 (`point_draw0`); intervals
from `bootstrap.ci95.<key>`.

### 3.1 The statistics behind each rule

| Statistic | Point | 95 % | Key (`bootstrap.ci95.` …) |
|---|---|---|---|
| Frozen C1 AUC (reference) | 0.3948 | [0.3833, 0.4055] | `auc_c1` |
| (a-i) C1 AUC among rows with a located downward step | 0.4411 | [0.4282, 0.4537] | `auc_c1_step_rows` |
| (a-iii) Level score −median y AUC | 0.3830 | [0.3725, 0.3936] | `auc_level` |
| (B1) Missing share AUC | 0.5661 | [0.5551, 0.5770] | `auc_missing_share` |
| C1 stratified by missing share, AUC | 0.4052 | [0.3926, 0.4170] | `strat_auc_c1` |
| (B2) stratified − pooled | – | [0.0062, 0.0143] | `diff_strat_minus_c1` |
| C1 on I1 (Zheng Eq. (1) fill) AUC | 0.4287 | [0.4186, 0.4396] | `auc_b1_c1_imputed_zheng_eq1` |
| (B3a) I1 − masked | – | [0.0225, 0.0450] | `diff_imp1_minus_c1` |
| C1 on I2 (linear interior fill) AUC | 0.4057 | [0.3938, 0.4168] | `auc_b2_c1_imputed_linear` |
| (B3b) I2 − masked | – | [0.0081, 0.0139] | `diff_imp2_minus_c1` |
| C1 percentile within missing stratum AUC | 0.4024 | [0.3906, 0.4133] | `auc_b3_c1_stratum_percentile` |
| C1 with level-matched peers AUC | 0.4104 | [0.3990, 0.4215] | `auc_matched` |
| (c) matched − random | – | [0.0111, 0.0197] | `diff_matched_minus_c1` |
| (d) Largest upward step t AUC | 0.6525 | [0.6418, 0.6633] | `auc_up_t` |

Over the five development peer draws (`dev_draw_mean_and_range`): frozen C1 AUC 0.3952 (0.3941–0.3982), AP 0.0705;
level AUC 0.3820 (0.3817–0.3830); upward step t AUC 0.6529 (0.6514–0.6548), AP 0.1398 (0.1393–0.1403); C1 among rows
with a step 0.4432 (0.4383–0.4487). AP at draw 0 (`point_draw0.*.ap`): frozen C1 0.0702, upward t 0.1397, missing
share 0.1057; the training thief share is 0.0850.

### 3.2 Decision (`diagnosis.json` `decision`)

| Cause | Rule | Result | Supported |
|---|---|---|---|
| (a) whole-record theft, no onset | a-i lo ≤ 0.5 and a-iii lo > 0.5 | a-i holds (0.4282 ≤ 0.5); a-iii fails: the level AUC is **below** 0.5 ([0.3725, 0.3936]): thieves consume **more** than their random peers, not less | **no** |
| (b) label-related missingness | B1 excludes 0.5 and one of B2, B3a, B3b lo > 0 | B1 [0.5551, 0.5770]; B2, B3a, B3b all lo > 0 | **yes** (rule met) |
| (c) random peers | matched − random lo > 0 | [0.0111, 0.0197] | **yes** (rule met) |
| (d) theft ended inside the record (added by F4) | upward-t AUC lo > 0.5 | [0.6418, 0.6633] | **yes** |

Variant selected inside the missingness family by the pre-registered rule (highest training AUC):
`b1_c1_imputed_zheng_eq1` (0.4287, against 0.4057 and 0.4024). Variants to score: `b1_c1_imputed_zheng_eq1`,
`c_c1_matched`, `d_up_t` (`decision.variants_to_score`).

### 3.3 Reading of the diagnosis (descriptive)

- **Rules met is not the same as cause explained.** Causes (b) and (c) pass their rules, but the fixes close only a
  small part of the shortfall below 0.5 (after results, descriptive, `after_results_descriptive.json` `per_fix.*`):
  stratifying by missing share closes 0.099 of the shortfall, the Zheng Eq. (1) fill 0.322, the linear fill 0.104, the
  stratum percentile 0.071, level-matched peers 0.148. Every fixed C1 stays below 0.5 with its whole interval. C1's AUC
  is below 0.5 inside **every** missing-share stratum (5 of 5; `descriptive.missing_strata.*.c1_auc` 0.3488–0.4245).
  So label-related missingness and random peers are real but **minor** contributors.
- **The main pattern is the direction of the step.** Thieves' best **downward** steps are weaker than honest
  consumers' (median t 9.76 against 11.81, `descriptive.down_step_t`), and 0.160 of the rows without any located
  downward step are thieves against 0.073 of the rows with one (`thief_share_without_down_step`,
  `thief_share_with_down_step`). Their best **upward** steps are much stronger (median t 16.30 against 8.18, KS 0.2615,
  `descriptive.up_step_t`); the upward-step score ranks thieves above honest consumers in every missing stratum (AUC
  0.5838–0.7076, `missing_strata.*.up_t_auc`).
- Upward-step positions are spread over the whole record for both groups (quantiles 10/50/90 % of τ / 1,034: thieves
  0.054 / 0.684 / 0.971, honest 0.047 / 0.718 / 0.978; KS 0.0785; `descriptive.up_step_position`). There is no single
  date at which thieves' consumption rises, so the data do not point to one campaign.
- Thieves consume more than their random peers (level score quantiles 10/50/90 %: thieves −1.24 / 0.24 / 3.61, honest
  −0.49 / 0.63 / 4.34; a higher level score means lower consumption; `descriptive.level_quantiles`). This is the opposite
  of what cause (a) predicted.
- What this supports: the SGCC theft labels go with consumers whose metered consumption **rises** against their peers
  inside the record, which is what one would see if theft ended inside the record (for example after an inspection) or
  if the labelled group is otherwise different. The labels carry no dates (`references.md`), so **why** they behave like
  this cannot be established from the data. C1's model (one persistent reduction starting inside the scored window) does
  not match this.

## 4. G11 sweep (training split, descriptive)

Pre-registered sweep (`design.md` §2), run once on the training rows after the diagnosis and before the variant freeze
(398 s, `sweep.json` `elapsed_s` 396.0). Assumptions swept: the record window (the last W record days, at G 448) and the
peer group size G (whole record). Own peer streams `revision.f4.dev.sweep.peers/g{G}`, 500 training-row resamples per
setting. Each cell: AUC on the training rows [95 % interval], `sweep.json` `rows[i].<score>.auc` / `.auc_ci95`.
Window dates from `sweep_windows.json` (label-free; the file has 1,034 date columns over a 1,035-day span, so a window
is counted in record columns).

| Setting (`rows[i]`) | Window | Frozen C1 | b1 (C1 on Zheng Eq. 1 fill) | c (C1, level-matched peers) | d (upward step t) |
|---|---|---|---|---|---|
| 0: W 1,034, G 448 | 2014-01-01 – 2016-10-31 | 0.3904 [0.3795, 0.4018] | 0.4273 [0.4170, 0.4382] | 0.4070 [0.3964, 0.4177] | 0.6568 [0.6461, 0.6674] |
| 1: W 730, G 448 | 2014-11-01 – | 0.3840 [0.3725, 0.3957] | 0.3930 [0.3837, 0.4038] | 0.4074 [0.3958, 0.4189] | 0.6269 [0.6157, 0.6379] |
| 2: W 365, G 448 | 2015-11-01 – | 0.4110 [0.4003, 0.4223] | 0.3908 [0.3805, 0.4000] | 0.4484 [0.4363, 0.4603] | 0.5594 [0.5479, 0.5710] |
| 3: W 180, G 448 | 2016-05-04 – | 0.4356 [0.4239, 0.4470] | 0.4506 [0.4389, 0.4617] | 0.4746 [0.4634, 0.4857] | 0.4921 [0.4813, 0.5043] |
| 4: W 90, G 448 | 2016-08-02 – | 0.5330 [0.5232, 0.5433] | 0.5385 [0.5284, 0.5489] | 0.5108 [0.5005, 0.5214] | 0.4473 [0.4368, 0.4573] |
| 5: W 1,034, G 50 | whole | 0.4006 [0.3897, 0.4118] | 0.4327 [0.4231, 0.4426] | 0.4095 [0.3987, 0.4208] | 0.6433 [0.6317, 0.6540] |
| 6: W 1,034, G 2,000 | whole | 0.3909 [0.3806, 0.4014] | 0.4267 [0.4161, 0.4372] | 0.4084 [0.3971, 0.4189] | 0.6577 [0.6466, 0.6674] |

Breaking points (`sweep.json` `breaking_point`; rule in the script: the first setting, in the order listed, whose
AUC interval no longer lies above 0.5):

- `d_up_t`: window **180 days** (AUC 0.4921 [0.4813, 0.5043]); group size: **none** (the signal holds at G 50, 448 and
  2,000). The upward-step score needs a long record: its AUC falls steadily as the window shrinks (0.6568, 0.6269,
  0.5594, 0.4921, 0.4473 for 1,034 / 730 / 365 / 180 / 90 days) and inverts at 90 days.
- Frozen C1, b1 and c: "breaking point" 1,034 days and G 50, i.e. the first setting tested, because their interval is
  below 0.5 already on the whole record. They have no signal on the training rows that could break.
- Descriptive, no claim, not scored: on the last 90 record days (2016-08-02 – 2016-10-31) the frozen C1 interval lies
  above 0.5 (0.5330 [0.5232, 0.5433]), and b1 and c likewise. Why this happens on the late window was not examined. F4 did not
  pre-register a window variant, so no test number exists for it; it would need its own pre-registration and data
  not yet seen.
- **Code defect found after the freeze (not changed, the script is hash-locked):** in the group-size rows the
  level-matched peers stay at 448 per group (`scores_for_draw` calls `matched_groups(kwh, F.GROUP_SIZE, ...)`, not G).
  Rows 5–6 therefore do **not** sweep the matched group size for variant c; only its random-peer counterpart moves. The
  window rows are unaffected.
- The W 1,034 / G 448 row (0.3904) differs from the diagnosis draw 0 (0.3948, `diagnosis.json`
  `point_draw0.c1_frozen.auc`) because the sweep uses its own peer stream.

## 5. Single scoring on the 8,474 E4 test rows

8,474 test rows, 735 thieves, thief share 0.0867 (`results.json` `data`). The test rows were opened by E4 (§2): every
number in this section is a **second look at already-opened rows**, scored once after the freeze with new peer streams
`revision.f4.score.peers/g448/{draw}` (20 draws) and `revision.f4.score.matched/{draw}`.

### 5.1 Mean over the 20 peer draws (min–max), CNN over its 3 seeds

| Score | AUC | AP | MAP@100 | MAP@200 | Key |
|---|---|---|---|---|---|
| Frozen C1 (same new draws) | 0.4246 (0.4199–0.4298) | 0.0784 (0.0775–0.0795) | 0.1495 | 0.1177 | `scores.c1_frozen.mean_and_range` |
| b1: C1 on Zheng Eq. (1) fill | 0.4373 (0.4350–0.4396) | 0.0796 (0.0786–0.0804) | 0.2033 | 0.1693 | `scores.b1_c1_imputed_zheng_eq1.mean_and_range` |
| c: C1, level-matched peers | 0.4387 (0.4370–0.4402) | 0.0824 (0.0821–0.0828) | 0.2717 | 0.1847 | `scores.c_c1_matched.mean_and_range` |
| d: largest upward step t | 0.6232 (0.6175–0.6277) | 0.1265 (0.1238–0.1289) | 0.1521 | 0.1370 | `scores.d_up_t.mean_and_range` |
| CNN (stored, supervised) | 0.7672 (0.7591–0.7734) | 0.3421 (0.3326–0.3520) | 0.8420 | 0.7625 | `cnn.mean_and_range` |

The frozen C1 on the new draws (AUC 0.4246) agrees with E4's record (0.4238, `results/revision/e4/results.json`
`primary.auc.mean`). For variant c the draws change only the tie-breaking of the level order, hence its narrow range.

### 5.2 Draw 0 (the interval draw), point values

| Score | AUC | AP | MAP@100 | Precision top 1 % | Precision top 5 % | Key |
|---|---|---|---|---|---|---|
| Frozen C1 | 0.4272 | 0.0786 | 0.1315 | 0.0824 | 0.0802 | `scores.c1_frozen.per_draw[0]` |
| b1 | 0.4391 | 0.0799 | 0.1960 | 0.1294 | 0.0778 | `scores.b1_c1_imputed_zheng_eq1.per_draw[0]` |
| c | 0.4395 | 0.0827 | 0.2865 | 0.0706 | 0.0943 | `scores.c_c1_matched.per_draw[0]` |
| d | 0.6259 | 0.1273 | 0.1817 | 0.1412 | 0.0967 | `scores.d_up_t.per_draw[0]` |
| CNN seed 20261030 / 31 / 32 | 0.7691 / 0.7591 / 0.7734 | 0.3326 / 0.3417 / 0.3520 | 0.7971 / 0.8692 / 0.8598 | 0.6706 / 0.7765 / 0.7529 | 0.4505 / 0.4552 / 0.4505 | `cnn.per_seed.*` |

### 5.3 Intervals (draw 0, 2,000 test-row resamples, stream `revision.f4.score.boot`, the same for every score)

`results.json` `bootstrap.ci.95.<name>` and `bootstrap.ci.bonferroni.<name>` (level 1 − 0.05 / 3 = 0.9833,
`bootstrap.levels`).

| Name | AUC 95 % | AP 95 % | AUC 98.33 % | AP 98.33 % |
|---|---|---|---|---|
| `c1_frozen` | [0.4033, 0.4499] | [0.0717, 0.0874] | [0.3977, 0.4545] | [0.0697, 0.0896] |
| `b1_c1_imputed_zheng_eq1` | [0.4173, 0.4602] | [0.0730, 0.0898] | [0.4113, 0.4664] | [0.0716, 0.0920] |
| `c_c1_matched` | [0.4159, 0.4626] | [0.0747, 0.0924] | [0.4108, 0.4673] | [0.0730, 0.0945] |
| `d_up_t` | [0.6042, 0.6475] | [0.1152, 0.1425] | [0.5999, 0.6509] | [0.1126, 0.1450] |
| `cnn_seed_20261030` | [0.7498, 0.7876] | [0.2986, 0.3692] | [0.7465, 0.7919] | [0.2920, 0.3768] |
| `cnn_seed_20261031` | [0.7394, 0.7774] | [0.3061, 0.3768] | [0.7342, 0.7816] | [0.2977, 0.3854] |
| `cnn_seed_20261032` | [0.7536, 0.7919] | [0.3163, 0.3894] | [0.7489, 0.7945] | [0.3084, 0.3970] |
| `b1_c1_imputed_zheng_eq1 - c1_frozen` | [−0.0110, 0.0347] | [−0.0037, 0.0077] | [−0.0157, 0.0401] | [−0.0050, 0.0096] |
| `c_c1_matched - c1_frozen` | [0.0041, 0.0197] | [0.0016, 0.0068] | [0.0023, 0.0219] | [0.0012, 0.0078] |
| `d_up_t - c1_frozen` | [0.1584, 0.2377] | [0.0357, 0.0633] | [0.1501, 0.2489] | [0.0325, 0.0664] |
| `d_up_t - cnn_seed_20261030` | [−0.1657, −0.1189] | [−0.2377, −0.1723] | [−0.1722, −0.1149] | [−0.2419, −0.1659] |
| `d_up_t - cnn_seed_20261031` | [−0.1570, −0.1086] | [−0.2446, −0.1793] | [−0.1613, −0.1028] | [−0.2515, −0.1713] |
| `d_up_t - cnn_seed_20261032` | [−0.1703, −0.1229] | [−0.2570, −0.1894] | [−0.1756, −0.1172] | [−0.2626, −0.1830] |

The b1 and c differences to each CNN seed are all below zero (AUC upper ends −0.2852 or lower at 95 %,
`bootstrap.ci.95.<variant> - cnn_seed_*`). The frozen C1 again fails E4's signal rule on these draws
(`frozen_c1_signal_rule_95` false).

Descriptive, no claim: on the top of the ranking, variant c reaches MAP@100 0.2717 (mean) against 0.1521 for d,
although its AUC is below 0.5; the variants differ in where on the ranking they help.

## 6. Pass / fail against the pre-registered criteria

Criteria from `design.md` §5 (draw 0): P1 signal = AUC lo > 0.5 and AP lo > test thief share (0.0867); P2 = paired
AUC difference (variant − frozen C1) lo > 0; PASS = P1 and P2. k = 3 variants scored. `results.json`
`verdict.<variant>.{95,bonferroni}`.

| Variant (cause) | P1 at 95 % | P2 at 95 % | **Verdict at 95 %** | At 98.33 % (Bonferroni) | Against each CNN seed |
|---|---|---|---|---|---|
| `d_up_t` (d) | yes: AUC lo 0.6042, AP lo 0.1152 | yes: lo 0.1584 | **PASS** | PASS (AUC lo 0.5999, AP lo 0.1126, diff lo 0.1501) | below (all 3) |
| `c_c1_matched` (c) | no: AUC hi 0.4626 | yes: lo 0.0041 | **FAIL** | FAIL (P2 holds, lo 0.0023) | below (all 3) |
| `b1_c1_imputed_zheng_eq1` (b) | no: AUC hi 0.4602 | no: lo −0.0110 | **FAIL** | FAIL | below (all 3) |

Reading, worded as pre-registered: the `d_up_t` pass is **consistent with the training-split diagnosis on the
already-opened E4 test rows**; it is not a fresh-data validation. The two fixes of the causes E4 named
(missingness, random peers) fail: they do not give C1 a signal on SGCC. The unsupervised scores stay well below the
supervised CNN, as before.

## 7. Negative and limiting results

- **Cause (a), the one E4 named first, is not supported.** Thieves do not sit below their random peers over the
  record; they sit above them (§3.2). A level-against-peers score was therefore not scored.
- **Causes (b) and (c) meet their rules but explain little.** Every missingness or matched-peer fix of C1 stays below
  0.5 on the training rows with its whole interval (§3.1), and C1 is below 0.5 in all five missing strata. The rules
  were written as "does the fix move C1 at all", not "does it repair C1"; a supported (b) or (c) means a real but small
  effect.
- **Cause (d) was added by F4 after E4's test result was seen** (E4 had already noted that 1 − AUC = 0.576 on the test
  rows). Its rule was pre-registered and tested on the training rows only, but the idea that the direction is reversed
  came from the E4 test rows.
- **The upward-step score is not a theft detector in the sense of the paper's model.** C1 looks for consumption that
  drops; `d_up_t` rewards consumption that rises against peers. On SGCC this ranks labelled thieves higher, but the
  labels carry no dates, so whether the rise marks the end of theft (for example after an inspection), a metering
  change, or something else about the labelled group cannot be told from the data (`references.md`, Zheng et al.
  §V-A). It would also flag every consumer whose load grows.
- `d_up_t` needs a long record: on the training rows its signal is gone at 180 record days (§4).
- `d_up_t` is weak where an inspector would look: precision in the top 1 % is 0.1412 and in the top 5 % 0.0967 at
  draw 0, against 0.67–0.78 and 0.45–0.46 for the CNN seeds (`results.json` `scores.d_up_t.per_draw[0]`,
  `cnn.per_seed.*`); its MAP@100 (0.1521 mean) is below that of the failed variant c (0.2717).
- Several causes were tested on the same rows, each at 95 %, without family-wise correction at the diagnosis stage
  (stated in `design.md` §7).
- Chinese daily data 2014–2016; no transformer topology (random or level-matched peers only); not Indian AMI data
  (fix plan F4, "What it cannot claim").

## 8. Deviations

1. **Test rows not fresh (G8), stated in the pre-registration §0.** See §2. There is no unopened SGCC set; the plan
   (F4 item 3) names the E4 test rows.
2. **Interruption.** The builder agent that wrote the pre-registration and ran the diagnosis lost its API connection at
   about 16:20 IST on 2026-12-28; the heavy-queue log (`.git/revision_heavy.log`, shared) records the jobs that died
   with it. For F4 no sealed draw and no test scoring had happened at that point: the diagnosis had finished
   (15:04:54–15:13:29, rc 0), and the sweep job had been queued at 15:16:21 but had never started (no `sweep.json`
   existed). A resumed agent checked `diagnosis.json` against the rules (the decision recomputed with
   `f4_sgcc.decide` from the stored intervals is identical), committed it unchanged (`dca3ca5`), queued the sweep once
   (16:25–16:31, rc 0), made the freeze commit (`001b170`, tag `revision-f4-cp1b`), and then ran the single scoring.
   The script, module and design hashes were unchanged from `revision-f4-cp1` throughout (`design.json`; the script
   refuses to run otherwise). Nothing was run twice.
3. **Order of commits.** The pre-registration says diagnosis and sweep are committed together as the freeze; here the
   diagnosis output was committed first on its own (`dca3ca5`) and the sweep output in the freeze commit. Both precede
   the scoring.
4. **Matched group size not swept** (code defect, §4). Found after the freeze; left as is.
5. **After results, descriptive** (not pre-registered): `after_results_descriptive.json` (share of the training C1
   shortfall below 0.5 closed by each fix, arithmetic on `diagnosis.json`, written after the diagnosis and before the
   scoring) and `sweep_windows.json` (window dates, label-free). Everything else in this report is pre-registered.

## 9. Files

| File | What |
|---|---|
| `design.md`, `design.json` | Pre-registration (tag `revision-f4-cp1`), script and module hashes |
| `references.md` | Source read (Zheng et al. 2018, Eq. (1), §V-A) |
| `diagnosis.json`, `diagnose.log` (log git-ignored) | Training-split hypothesis tests, decision, descriptive statistics |
| `sweep.json`, `sweep.log` (log git-ignored) | G11 sweep (training split) |
| `sweep_windows.json` | Calendar dates of the sweep windows (label-free; `scripts/revision_f4_windows.py`) |
| `after_results_descriptive.json` | After results, descriptive: share of the shortfall closed by each fix |
| `scored_once.json` | The single test scoring: commits, times, hashes |
| `results.json`, `score.log` (log git-ignored) | Test-row results, intervals, verdict |
| `test_scores_f4.npz` (git-ignored, regenerable) | Every score of every draw on all 42,372 rows |
| `scripts/revision_f4_sgcc.py`, `src/revision/f4_sgcc.py` | Diagnosis, sweep, scoring |
| `scripts/revision_f4_after.py`, `scripts/revision_f4_tables.py`, `scripts/revision_f4_windows.py` | After-results arithmetic; table printer; window dates |
| `tests/revision/test_f4_sgcc.py` | 13 tests (frozen-engine equality, groups, scores, statistics, rules, label guard, end-to-end) |
