# F4b solution log (round 2 of F4): causes, candidates, development evidence, chosen solution

Written 29 Dec 2026, about 00:10 IST, **before** the F4b pre-registration. Technical record for the authors, not paper
text. Round 1 (`results/revision/f4/`, tags `revision-f4-cp1` / `-cp1b` / `-cp2`) is the result of record for F4;
nothing here changes it. F4b is an extension designed **after** the round-1 sealed results were seen.

Development data in this log: the set **D** only (20,339 of the 33,898 SGCC training rows; `partition.json`, committed
in `508ba63` before any F4b label read). The held-out set **H** (13,559 training rows) and the 8,474 E4 test rows were
not labelled by F4b. Every development number below is from `results/revision/f4b/dev/explore_d{0,1,2}.json`
(script `scripts/revision_f4b_explore.py`, not pre-registered; peer streams `revision.f4b.dev.peers/g448/{0,1,2}`,
bootstrap `revision.f4b.dev.boot/{draw}`, 300 resamples of D).

## 1. Causes of the round-1 PARTIAL

Round-1 verdict (`results/revision/f4/results.json` `verdict`): `d_up_t` PASS, `c_c1_matched` FAIL,
`b1_c1_imputed_zheng_eq1` FAIL; overall PARTIAL because two variants failed and the test rows were not fresh. The report
also flagged two limits of `d_up_t`: weak top of the ranking, and no signal at 180 record days or less.

| # | What failed or was limited | Mechanism (evidence) | Kind |
|---|---|---|---|
| C-1 | Test rows not fresh | No unopened labelled SGCC row exists. Every one of the 42,372 rows of `data set.csv` is in the Zheng split (`data_check.json` `zheng_split.union_is_every_row` true); E4 opened the 8,474 test labels (`results/revision/e4/labels_opened.json`); the F4 diagnosis read the 33,898 training labels (`results/revision/f4/diagnosis.json` `training_labels_read_at`). The second file in the folder, `datasetsmall.csv`, holds 25,863 consumers over 26 days, all of them also in the main file (`data_check.json` `second_file.cons_no_also_in_main_file` 25,863, `cons_no_not_in_main_file` 0). The official release (GitHub henryRDlab/ElectricityTheftDetection, `references.md`) describes only the 42,372 customers. F8 found no other public real theft labels at a usable resolution (`results/revision/f8/report.md`, candidates C9, C10). Cause (d) itself was named after E4's 1 − AUC = 0.576 was seen. | **The test could not be passed by construction.** Cannot be fixed before the freeze. |
| C-2 | `b1_c1_imputed_zheng_eq1` and `c_c1_matched` FAIL (P1: AUC upper end 0.4602 / 0.4626) | Both repair real but minor defects of C1 (missingness, random peers) and keep C1's direction: C1 looks for a **downward** step, while the labelled thieves rise against their peers. On the training split every fixed C1 stayed below 0.5 with its whole interval (`diagnosis.json` `bootstrap.ci95.auc_b1_c1_imputed_zheng_eq1` [0.4186, 0.4396], `auc_matched` [0.3990, 0.4215]); the fixes closed 0.322 and 0.148 of C1's shortfall below 0.5 (`after_results_descriptive.json` `per_fix.*.share_of_shortfall`). On D, C1 is again below 0.5 (`explore_d0.json` `single.c1_t.auc` 0.3876). The failure was predictable from the training split. | **The method is worse** (the direction of C1 does not match the labels). Not a criterion problem. |
| C-3 | `d_up_t` weak at the top of the ranking (precision in the top 1 % 0.14 on the test rows; CNN 0.67–0.78) | Found on D: 86–88 % of the top 1 % of `d_up_t` are records whose present days **before** the step are all 0 kWh, and 71–73 % have the step in the first tenth of the record (`explore_d{0,1,2}.json` `top_profile.top1pct_of_up_t.share_zero_before_eq_1` 0.872 / 0.882 / 0.862, `share_tau_in_first_10pct` 0.729 / 0.734 / 0.714). On a 0-kWh day the peer log ratio is log(ε / (P + ε)) with ε = 0.1 kWh: it carries no information about the consumer, only about ε and the smooth peer mean, so a run of zero days forms a long, almost noise-free segment about 4 below the consumer's normal level. The rise out of it has a very large Welch t whatever the consumer does afterwards (median t in the top 1 % 219–239 against 6–15 over all rows; median upward shift 4.5–4.9 against 0.3–0.8; `explore_d0.json` `top_profile.up_t`, `top_profile.up_delta`). Such records (a meter that reads 0 for weeks and then starts) are mostly honest: 37 of 203 thieves in the top 1 % on D (`top_profile.thieves_in_top`). | **The method is worse at the top for a scoring reason** (a degenerate variance on 0-kWh runs), fixable without touching the engine. |
| C-4 | `d_up_t` has no signal at 180 record days or less (round-1 G11) | The upward steps of the labelled thieves are spread over the whole record (step position quantiles 10/50/90 % of τ/1,034: 0.054 / 0.684 / 0.971, `diagnosis.json` `descriptive.up_step_position.thieves_quantiles`), so a short window often contains no rise. | Property of the data and the score; no score change can put a rise into a window that has none. Reported again by the F4b G11 sweep. |

## 2. Candidate solutions and development evidence (D only)

Metrics on D (thief share 0.0846, 1,721 thieves; `explore_d0.json` `d_thief_share`), draw 0 / 1 / 2.
P@1 % = precision among the top round(0.01 × 20,339) = 203 rows, i.e. Zheng's P@k (Eq. (13)) at k = 203.

| Candidate | What it is | AUC | AP | P@1 % | Key (`explore_d{k}.json`) |
|---|---|---|---|---|---|
| `up_t` (round 1, reference) | largest-t upward step, frozen step_scan on −y, L 14 | 0.659 / 0.657 / 0.658 | 0.142 / 0.141 / 0.141 | 0.182 / 0.158 / 0.163 | `single.up_t` |
| **`up_t_nz`** | the same, with every 0-kWh day treated as missing (consumer and peer mean) | **0.668 / 0.667 / 0.667** | **0.185 / 0.186 / 0.183** | **0.345 / 0.350 / 0.360** | `single.up_t_nz` |
| `up_t_nz_L60` | `up_t_nz` with segment length L 60 | 0.662 / 0.662 / 0.660 | 0.192 / 0.193 / 0.190 | 0.419 / 0.409 / 0.409 | `single.up_t_nz_L60` |
| `up_t_L60` | `up_t` with L 60 (zeros kept) | 0.666 / 0.662 / 0.663 | 0.155 / 0.155 / 0.153 | 0.168 / 0.163 / 0.177 | `single.up_t_L60` |
| `up_delta` | size of the largest-t upward step | 0.664 / 0.661 / 0.662 | 0.145 / 0.144 / 0.144 | 0.286 / 0.291 / 0.281 | `single.up_delta` |
| `trend_t_nz` | OLS slope t of y (zeros masked) | 0.639 / 0.638 / 0.635 | 0.189 / 0.189 / 0.186 | 0.424 / 0.483 / 0.438 | `single.trend_t_nz` |
| `up_t_nz` + missing share (rank mean) | label-free combination with missingness | 0.670 / 0.670 / 0.669 | 0.178 / 0.175 / 0.176 | 0.364 / 0.340 / 0.340 | `combos.up_t_nz+missing_share` |
| `up_t` + missing share | round-1 score with missingness | 0.662 | 0.156 | 0.305 | `explore_d0.json` `combos.up_t+missing_share` |
| `up_t_nz` + `trend_t_nz` | two rise scores | 0.659 / 0.658 / 0.657 | 0.196 / 0.196 / 0.195 | 0.453 / 0.453 / 0.438 | `combos.up_t_nz+trend_t_nz` |
| `up_t_nz` + median kWh | rise plus absolute consumption level | 0.678 / 0.678 / 0.678 | 0.216 / 0.214 / 0.217 | 0.522 / 0.493 / 0.517 | `combos.up_t_nz+median_kwh` |
| frozen C1 | downward step | 0.388 / 0.391 / 0.396 | 0.070 / 0.070 / 0.071 | 0.084 / 0.079 / 0.084 | `single.c1_t` |

Paired differences against `up_t` on D (95 % over 300 resamples, draw 0; `paired_minus_up_t_ci95.up_t_nz`):
AUC [−0.0022, 0.0188], AP [0.0325, 0.0535], P@1 % [0.0762, 0.2365]. The AP and P@1 % intervals lie above 0 on all
three draws; the AUC interval includes 0 on draws 0 and 2 (lower end 0.0005 on draw 1). Masking zeros
moves the zero-start records out of the top: their share in the top 1 % falls from 0.87 to 0.04
(`top_profile.top1pct_of_up_t_nz.share_zero_before_eq_1` 0.039 on all three draws), and the thieves in the top 1 %
rise from 32–37 to 70–73 of 203.

## 3. Chosen solution and why

**`f4b_up_t_nz`: the round-1 upward-step score with 0-kWh days treated as missing.** Every present day with exactly
0 kWh is set to missing before the frozen `ntl_step.peer_log_ratio` (so it leaves both the consumer's series and its
peers' daily mean); then the frozen `ntl_step.step_scan` on −y, whole record, frozen L 14; the score is the Welch t of
the largest-t upward step, 0 without a step. Random peer groups of 448, as E4 and F4.

Why this one:
1. It removes the mechanism found in C-3 and nothing else: one input rule, the engine and every frozen setting
   (ε, L, group size) unchanged. The reason is physical, not fitted: a 0-kWh day gives a log ratio set by ε and the
   peer mean, not by the consumer, so it cannot be evidence of a change in the consumer's use relative to its peers.
2. On D it improves the top of the ranking clearly on all three peer draws (P@1 % about 0.18 → 0.35, AP 0.14 → 0.185)
   without losing AUC (paired interval includes 0).
3. Not chosen:
   - L 60 (`up_t_nz_L60`) is better at the top on D (P@1 % about 0.41) but changes a frozen engine setting; picking L
     on D would tune a second parameter for a small further gain. L is swept in G11 instead.
   - Combination with the missing share: no gain over `up_t_nz` (AP 0.176–0.178 against 0.183–0.186; P@1 % similar),
     and it would tie the score to a data-quality property of the SGCC file.
   - Combination with the trend score: slightly better at the top (P@1 % 0.44–0.45) but lower AUC; two scores of the
     same "rise" idea; not needed to remove the mechanism of C-3.
   - Combination with median kWh: best on D (P@1 % about 0.5), but it ranks consumers by **absolute** consumption.
     C1 compares a consumer with its peers precisely to remove consumption level; the gain is a property of who SGCC
     labelled (larger consumers), not of a change in use. Rejected.

What it costs:
- A consumer whose meter reads 0 kWh because of the theft itself (a full bypass that reads 0) then returns to normal
  is no longer scored on that rise. Those days are now missing; the score only sees the days with use. On SGCC the
  zero-start records were mostly honest (C-3), but on another utility's data this could hide a real case.
- About 17.8 % of the present SGCC values are 0 kWh (`results/revision/e4/data_facts.json` `zero_share_of_present`),
  so the score uses fewer days for some consumers.

What it will NOT fix:
- C-1 (test freshness): no unopened labelled SGCC set exists. The claim rests on H, a part of the training split whose
  labels F4 read in aggregate; H is free only of F4b's own design choices. Stated next to every H number.
- C-2: the C1-direction variants stay failed; F4b does not try to rescue them (they are scored again on H only as
  comparisons).
- C-4: the need for a long record. G11 will sweep the window again.
- The gap to the supervised CNN: no CNN comparison is possible on H (the stored CNN was trained on these rows).
- The meaning of the labels: the score still rewards consumption that rises against peers, the opposite of the
  platform's theft model (§4).

## 4. Secondary criterion (a priori justification)

The primary verdict uses the round-1 criteria unchanged (P1 signal: AUC lo > 0.5 and AP lo > thief share; P2: paired
AUC difference against frozen C1 lo > 0; draw 0, 95 %; also at the round-1 Bonferroni level 0.9833). These were
already met by `d_up_t` on the training split, so they cannot show the improvement F4b aims at. A **secondary**
criterion is added, stricter than round 1 (it is an extra requirement, not a replacement):

- S1: paired difference `f4b_up_t_nz` − `d_up_t` in precision among the top 1 % (Zheng's P@k, Eq. (13), §V-A item 3,
  PDF p. 6, at k = round(0.01 n)) with 95 % lower end > 0, **and** paired AP difference lower end > 0.

Justification: Zheng et al. evaluate theft rankings with P@k and MAP@N over the top of the list (§V-A item 3), because
a utility inspects a limited number of top-ranked consumers; round 1's stated weakness of `d_up_t` was exactly this
(precision in the top 1 % 0.14). MAP@100 is reported, not used as a criterion: on D it is unstable under ties (for
example `explore_d0.json` `single.zero_share.map100` = 1.0 with P@1 % 0.0099).

## 5. Robustness of the upward-step finding (planned, descriptive)

On the whole training split, after the single H scoring (so H labels are read once, at the scoring): AUC of
`d_up_t`, `f4b_up_t_nz`, frozen C1 and the level score per calendar-year window (2014, 2015, 2016), per consumption
quintile (label-free edges), per round-1 missing stratum and per zero-share stratum. All labelled "training split,
not a fresh test". This answers whether "thieves rise against their peers" holds across time, size and data quality.

## 6. If no solution had survived

C-1 and C-4 have none (above). C-2 has none within C1's direction. Only C-3 has a solution on development data.
