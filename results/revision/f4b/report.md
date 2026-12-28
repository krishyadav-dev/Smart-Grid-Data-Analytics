# F4b report (round 2 of F4): the upward-step score without 0-kWh runs, on held-out SGCC training rows

**Read first.**
- **Status: partial.** F4b is an extension designed **after** the round-1 (F4) sealed results were seen. The round-1
  result stays the result of record for F4 (`results/revision/f4/results.json`, tag `revision-f4-cp2`).
- **No fresh test exists.** No unopened labelled SGCC row is left (§1, C-1). The "sealed set" of F4b is **H**, 13,559
  of the SGCC training rows held out from every F4b design choice; the F4 diagnosis had already read these labels in
  aggregate. Every H number below is "held-out training rows, not a fresh test". The test-freshness cause of the
  round-1 PARTIAL is therefore **not fixed**.
- **Verdicts:** primary (round-1 criteria of F4, unchanged) **PASS** at 95 % and at the round-1 Bonferroni level;
  secondary S1 (top of the ranking) **PASS**. S1 is **stricter** than round 1: it is an extra requirement on top of
  the unchanged primary criteria, not a replacement.
- The 8,474 E4 test rows were not scored again and none of their labels was read by F4b.

Branch `revision/f4b-sgcc-followup`. Pre-registration `design.md` / `design.json` (commit `07dc9cd`, tag
`revision-f4b-cp1`). Solution log `solution_log.md` (commit `563f345`). Technical record for the authors, not paper
text.

## 0. Result in brief

- **Why round 1 was PARTIAL** (§1): (C-1) the test rows could not be fresh, and they still cannot: no unopened
  labelled SGCC row exists; (C-2) the two C1-direction variants failed because C1 looks for a drop while the labelled
  thieves rise against their peers: the method is worse, not the criterion; (C-3) the upward-step score `d_up_t` was
  weak at the top of the ranking because its top 1 % is filled by records that start with weeks of 0 kWh (on D 86–88 %
  of the top 1 %), whose Welch t is very large for a reason unrelated to the consumer; (C-4) the upward-step score
  needs a long record.
- **Solution** (only for C-3): `f4b_up_t_nz`, the round-1 upward-step score with every 0-kWh day treated as missing
  before the frozen peer ratio and step scan. Engine and frozen settings unchanged.
- **On H, scored once** (`results_h.json`, draw 0): AUC 0.6568 [0.6389, 0.6740], AP 0.1807 [0.1623, 0.2012] (thief
  share 0.0855), precision in the top 1 % 0.3162 [0.2500, 0.4118], against `d_up_t` 0.6484 / 0.1389 / 0.1618. Paired
  `f4b_up_t_nz` − `d_up_t`: AUC [−0.0046, 0.0208] (no AUC gain), AP [0.0286, 0.0562], top-1 % precision
  [0.0735, 0.2647]. The top of the ranking about doubles; the AUC does not change.
- **Still far from the supervised CNN** at the top: the stored CNN reached 0.67–0.78 precision in the top 1 % on the
  E4 test rows (a different set; no CNN comparison is possible on H because the CNN trained on it).
- **Robustness** (`robustness.json`, training split, not a fresh test): the upward-step direction holds in every
  missing-data stratum, zero-day stratum and consumption quintile; C1 stays below 0.5 in all of them. It does **not**
  hold inside a single calendar year for 2015 (and only weakly for 2014): the rise is mostly **between** years. The
  labelled thieves' level relative to their peers grows from 2014 to 2016 (level AUC 0.4501, 0.4087, 0.3502).
- **G11** (`sweep.json`, D only): no breaking point inside the pre-registered grid; the masking also keeps a weak
  signal at 90 record days (AUC 0.5220 [0.5071, 0.5346]) where `d_up_t` had none. Continued after results
  (`sweep_ext.json`, descriptive): the top-of-ranking gain **breaks at a 60-day record**; the AP gain reverses when
  every day up to 50 kWh is masked; the AUC never falls to 0.5 in the tested ranges but nearly does at 30 days and at
  segment length 480 (§7).

## 1. Cause analysis of the round-1 PARTIAL

Evidence in `solution_log.md` §1; key facts repeated here with file + key.

| # | Failed or limited in round 1 | Mechanism | Kind | Fixed by F4b? |
|---|---|---|---|---|
| C-1 | Test rows not fresh | All 42,372 rows of `data set.csv` are in the Zheng split (`data_check.json` `zheng_split.union_is_every_row` true); E4 opened the test labels, the F4 diagnosis the training labels. `datasetsmall.csv`: 25,863 consumers, 26 days, all in the main file (`data_check.json` `second_file.cons_no_also_in_main_file` 25,863, `cons_no_not_in_main_file` 0). The official release describes only the 42,372 customers (`references.md`). F8 found no other public real theft labels at a usable resolution (`results/revision/f8/report.md` C9, C10). | The test could not be passed by construction | **No** |
| C-2 | `c_c1_matched`, `b1_c1_imputed_zheng_eq1` FAIL | They repair minor defects of C1 and keep its downward direction; on the training split every fixed C1 stayed below 0.5 (`results/revision/f4/diagnosis.json` `bootstrap.ci95.auc_b1_c1_imputed_zheng_eq1` [0.4186, 0.4396], `auc_matched` [0.3990, 0.4215]). Predictable from development data. | The method is worse | No (no fix within C1's direction; reported again on H, §4) |
| C-3 | `d_up_t` weak at the top (round 1: top-1 % precision 0.1412) | On a 0-kWh day the peer log ratio is log(ε / (P + ε)), set by ε = 0.1 kWh and the peer mean; a run of such days is a long, almost noise-free low segment, and the rise out of it gets a huge Welch t (median t in the top 1 % on D 219–239 against 6–15 overall). 86–88 % of the top 1 % on D are such records, mostly honest (`dev/explore_d{0,1,2}.json` `top_profile`). | The method is worse at the top, for a scoring reason | **Yes, on H** (§4) |
| C-4 | `d_up_t` no signal at 180 days or less | Thieves' upward steps are spread over the record (`diagnosis.json` `descriptive.up_step_position`), and the rise is mostly between years (§5). | Property of data and score | Partly (§7: the masked score keeps a weak signal at 90 days on D) |

## 2. Solution log summary

Full log: `solution_log.md` (committed before the pre-registration). Candidates tried on D only (`dev/explore_d*.json`):
masking 0-kWh days (chosen), masking plus L 60, L 60 alone, step size instead of t, a trend score, rank combinations
with the missing share, the trend score and the median kWh. Chosen because it removes the C-3 mechanism with one input
rule, changes no frozen setting, and improved the top of the ranking on all three development peer draws without
losing AUC. Rejected: L 60 (tunes a frozen engine setting), missing-share combination (no gain), trend combination
(lower AUC), median-kWh combination (ranks by absolute consumption, a property of who SGCC labelled, not of a change
in use). Costs: a theft that reads exactly 0 kWh and then returns to normal is no longer seen as a rise; fewer days per
consumer (17.8 % of present SGCC values are 0, `results/revision/e4/data_facts.json` `zero_share_of_present`).

## 3. Design and criteria (pre-registered, `design.md`)

- Sets: D (20,339 training rows, design), H (13,559 training rows, scored once), `partition.json` (stream
  `revision.f4b.partition`, committed in `508ba63` before any F4b label read). Peers: random groups of 448 over all
  42,372 consumers (label-free).
- Scores on the same 20 new peer draws (`revision.f4b.score.peers/g448/{draw}`): `f4b_up_t_nz`, and as comparisons the
  frozen C1, the round-1 final design `d_up_t`, and the round-1 failed variants `c_c1_matched` and
  `b1_c1_imputed_zheng_eq1`. Intervals: draw 0, 2,000 resamples of H (`revision.f4b.score.boot`), percentile.
- **Primary (round-1 F4 criteria, unchanged):** P1 AUC lo > 0.5 and AP lo > thief share; P2 paired AUC difference
  against frozen C1 lo > 0; PASS = P1 and P2 at 95 %; also at the round-1 Bonferroni level 0.9833.
- **Secondary S1 (stricter, added; a-priori justification `solution_log.md` §4):** paired difference against `d_up_t`
  in precision among the top 1 % (Zheng's P@k, Eq. (13), `references.md`) lo > 0 **and** in AP lo > 0, at 95 %.

## 4. Results on H (scored once)

H: 13,559 rows, 1,159 thieves, thief share 0.0855 (`results_h.json` `data`). Every score was written to
`scores_f4b.npz` at 00:59:59 before the H labels were read (`scored_once.json` `scores_written_at`,
`h_labels_opened_at`; `preregistration_commit` 07dc9cd, equal to `head_at_scoring`). Heavy queue 00:38:29–01:05:46,
1,637 s, rc 0.

### 4.1 Mean over the 20 peer draws (min–max)

`results_h.json` `scores.<name>.mean_and_range`.

| Score | AUC | AP | Precision top 1 % | Precision top 5 % | MAP@100 |
|---|---|---|---|---|---|
| Frozen C1 | 0.3990 (0.3933–0.4029) | 0.0712 (0.0706–0.0717) | 0.0430 (0.0368–0.0441) | 0.0650 (0.0546–0.0737) | 0.2296 (0.0881–0.3131) |
| `d_up_t` (round 1 final design) | 0.6462 (0.6430–0.6491) | 0.1397 (0.1385–0.1408) | 0.1577 (0.1324–0.1765) | 0.1299 (0.1239–0.1386) | 0.2642 (0.1900–0.3145) |
| `c_c1_matched` (round 1) | 0.4157 (0.4144–0.4178) | 0.0738 (0.0735–0.0743) | 0.0441 (0.0441–0.0441) | 0.0647 (0.0605–0.0708) | 0.1994 (0.1985–0.2005) |
| `b1_c1_imputed_zheng_eq1` (round 1) | 0.4330 (0.4305–0.4351) | 0.0742 (0.0738–0.0747) | 0.0599 (0.0515–0.0735) | 0.0626 (0.0560–0.0708) | 0.0495 (0.0388–0.0593) |
| **`f4b_up_t_nz`** | **0.6549 (0.6501–0.6584)** | **0.1788 (0.1756–0.1813)** | **0.3165 (0.2941–0.3382)** | **0.2833 (0.2743–0.2935)** | **0.4164 (0.3716–0.4620)** |

### 4.2 Draw 0 and 95 % intervals

Point values `results_h.json` `scores.<name>.per_draw[0]`; intervals `bootstrap.ci.95.<name>` (`p1` = precision in
the top 1 %); Bonferroni `bootstrap.ci.round1_bonferroni.<name>`.

| Score | AUC | AP | P top 1 % | AUC 95 % | AP 95 % | P top 1 % 95 % | AUC 98.33 % | AP 98.33 % |
|---|---|---|---|---|---|---|---|---|
| Frozen C1 | 0.3950 | 0.0713 | 0.0368 | [0.3778, 0.4131] | [0.0662, 0.0773] | [0.0074, 0.0735] | [0.3737, 0.4171] | [0.0651, 0.0787] |
| `d_up_t` | 0.6484 | 0.1389 | 0.1618 | [0.6313, 0.6658] | [0.1283, 0.1521] | [0.0956, 0.2206] | [0.6274, 0.6685] | [0.1259, 0.1546] |
| `c_c1_matched` | 0.4161 | 0.0741 | 0.0441 | [0.3979, 0.4338] | [0.0690, 0.0807] | [0.0147, 0.0809] | [0.3943, 0.4371] | [0.0679, 0.0823] |
| `b1_c1_imputed_zheng_eq1` | 0.4335 | 0.0743 | 0.0588 | [0.4168, 0.4512] | [0.0692, 0.0799] | [0.0221, 0.1029] | [0.4137, 0.4554] | [0.0678, 0.0810] |
| **`f4b_up_t_nz`** | **0.6568** | **0.1807** | **0.3162** | [0.6389, 0.6740] | [0.1623, 0.2012] | [0.2500, 0.4118] | [0.6353, 0.6778] | [0.1595, 0.2055] |

Paired differences (same resamples), `bootstrap.ci.95.<a - b>`:

| Difference | AUC 95 % | AP 95 % | P top 1 % 95 % | AUC 98.33 % |
|---|---|---|---|---|
| `f4b_up_t_nz` − frozen C1 | [0.2324, 0.2907] | [0.0920, 0.1290] | [0.2059, 0.3750] | [0.2257, 0.2969] |
| `f4b_up_t_nz` − `d_up_t` | [−0.0046, 0.0208] | [0.0286, 0.0562] | [0.0735, 0.2647] | [−0.0076, 0.0239] |
| `d_up_t` − frozen C1 | [0.2227, 0.2839] | [0.0573, 0.0800] | [0.0515, 0.1912] | [0.2159, 0.2918] |
| `c_c1_matched` − frozen C1 | [0.0140, 0.0275] | [0.0016, 0.0045] | [0.0000, 0.0221] | [0.0126, 0.0288] |
| `b1_c1_imputed_zheng_eq1` − frozen C1 | [0.0219, 0.0554] | [−0.0005, 0.0063] | [−0.0221, 0.0662] | [0.0186, 0.0589] |

### 4.3 Verdicts (`results_h.json` `verdict`)

| Verdict | Rule | Result | Outcome |
|---|---|---|---|
| **Primary** (round-1 criteria, unchanged), `f4b_up_t_nz`, 95 % | P1: AUC lo > 0.5 and AP lo > 0.0855; P2: diff vs C1 lo > 0 | AUC lo 0.6389, AP lo 0.1623, diff lo 0.2324 | **PASS** |
| Primary at 0.9833 | same | AUC lo 0.6353, AP lo 0.1595, diff lo 0.2257 | **PASS** |
| **Secondary S1** (stricter), 95 % | P top 1 % diff vs `d_up_t` lo > 0 and AP diff lo > 0 | lo 0.0735 and lo 0.0286 | **PASS** |
| Round-1 criteria on `d_up_t` (descriptive) | P1, P2 | both hold at both levels | pass |
| Round-1 criteria on `c_c1_matched` (descriptive) | P1, P2 | P1 fails (AUC hi 0.4338); P2 holds | fail |
| Round-1 criteria on `b1_c1_imputed_zheng_eq1` (descriptive) | P1, P2 | P1 fails (AUC hi 0.4512); P2 holds (lo 0.0219; in round 1 it failed) | fail |
| Frozen C1 signal rule (E4's rule) | P1 | fails | – |

Worded as pre-registered: the PASS is "consistent with the development result on held-out training rows that F4b did
not use for its design (not a fresh test; the F4 diagnosis read these labels in aggregate)".

### 4.4 Round 1 against round 2, side by side

Different row sets: round 1 on the 8,474 E4 test rows (opened by E4; `results/revision/f4/results.json`
`scores.<name>.per_draw[0]`, `cnn.per_seed`), round 2 on H. Draw 0 values.

| | Round 1: E4 test rows (8,474; thief share 0.0867) | Round 2: H (13,559; thief share 0.0855) |
|---|---|---|
| Frozen C1 AUC / AP / P top 1 % | 0.4272 / 0.0786 / 0.0824 | 0.3950 / 0.0713 / 0.0368 |
| `d_up_t` AUC / AP / P top 1 % | 0.6259 / 0.1273 / 0.1412 | 0.6484 / 0.1389 / 0.1618 |
| `f4b_up_t_nz` AUC / AP / P top 1 % | not scored (F4b does not touch the test rows) | 0.6568 / 0.1807 / 0.3162 |
| `c_c1_matched` AUC | 0.4395 | 0.4161 |
| `b1_c1_imputed_zheng_eq1` AUC | 0.4391 | 0.4335 |
| Stored CNN (3 seeds) AUC / P top 1 % | 0.7591–0.7734 / 0.6706–0.7765 | not comparable (CNN trained on these rows) |
| Verdict of the round's own score | `d_up_t` PASS; `c`, `b1` FAIL; overall PARTIAL (test rows not fresh) | primary PASS, secondary PASS; overall partial (H not fresh) |

## 5. Robustness of the upward-step finding (training split, not a fresh test)

`robustness.json` `strata.<kind>.per_stratum.<s>`: AUC [95 %, 500 resamples] on the 33,898 training rows (D and H; D
was used for the F4b design), peer draw 0. `a_level` = −median peer log ratio; **AUC < 0.5 means the thieves consume
more than their peers**. Year rows: every score recomputed on that year's columns only.

| Stratum | Rows | Thieves | Share | `d_up_t` | `f4b_up_t_nz` | Frozen C1 | Level |
|---|---|---|---|---|---|---|---|
| All | 33,898 | 2,880 | 0.085 | 0.6518 [0.6413, 0.6621] | 0.6613 [0.6496, 0.6730] | 0.3939 [0.3827, 0.4050] | 0.3826 [0.3718, 0.3934] |
| Missing ≤ 0.01 | 7,261 | 488 | 0.067 | 0.6735 [0.6467, 0.6996] | 0.6594 [0.6296, 0.6866] | 0.3995 [0.3722, 0.4307] | 0.4393 [0.4142, 0.4678] |
| Missing (0.01, 0.10] | 9,566 | 618 | 0.065 | 0.6782 [0.6570, 0.6989] | 0.6993 [0.6777, 0.7231] | 0.3956 [0.3718, 0.4194] | 0.3622 [0.3380, 0.3854] |
| Missing (0.10, 0.30] | 5,607 | 568 | 0.101 | 0.6801 [0.6565, 0.6993] | 0.7023 [0.6791, 0.7245] | 0.3984 [0.3730, 0.4246] | 0.3638 [0.3420, 0.3870] |
| Missing (0.30, 0.60] | 3,011 | 396 | 0.132 | 0.7016 [0.6725, 0.7319] | 0.6963 [0.6656, 0.7251] | 0.3548 [0.3266, 0.3817] | 0.3200 [0.2925, 0.3462] |
| Missing > 0.60 | 8,453 | 810 | 0.096 | 0.5833 [0.5615, 0.6037] | 0.6100 [0.5874, 0.6310] | 0.4240 [0.4031, 0.4446] | 0.4055 [0.3839, 0.4271] |
| Zero share 0 | 11,618 | 1,123 | 0.097 | 0.6777 [0.6593, 0.6967] | 0.6746 [0.6562, 0.6937] | 0.4089 [0.3890, 0.4261] | 0.4098 [0.3917, 0.4284] |
| Zero share (0, 0.05] | 10,825 | 814 | 0.075 | 0.6851 [0.6660, 0.7032] | 0.7039 [0.6832, 0.7228] | 0.3878 [0.3644, 0.4077] | 0.4043 [0.3837, 0.4282] |
| Zero share (0.05, 0.25] | 4,003 | 488 | 0.122 | 0.5577 [0.5304, 0.5832] | 0.5865 [0.5551, 0.6127] | 0.4172 [0.3907, 0.4436] | 0.3596 [0.3313, 0.3865] |
| Zero share > 0.25 | 7,452 | 455 | 0.061 | 0.6183 [0.5914, 0.6478] | 0.6161 [0.5887, 0.6450] | 0.3849 [0.3585, 0.4137] | 0.3355 [0.3090, 0.3612] |
| Consumption Q1 (≤ 0.32 kWh/day) | 6,752 | 309 | 0.046 | 0.5976 [0.5612, 0.6330] | 0.6061 [0.5731, 0.6396] | 0.3746 [0.3393, 0.4098] | 0.4296 [0.3998, 0.4649] |
| Q2 (0.32, 3.34] | 6,879 | 487 | 0.071 | 0.6330 [0.6084, 0.6591] | 0.6376 [0.6151, 0.6647] | 0.4226 [0.3949, 0.4502] | 0.4568 [0.4313, 0.4819] |
| Q3 (3.34, 6.30] | 6,752 | 545 | 0.081 | 0.6489 [0.6259, 0.6740] | 0.6432 [0.6178, 0.6689] | 0.4178 [0.3922, 0.4437] | 0.5405 [0.5116, 0.5646] |
| Q4 (6.30, 10.23] | 6,719 | 517 | 0.077 | 0.6504 [0.6269, 0.6779] | 0.6506 [0.6264, 0.6806] | 0.4229 [0.3939, 0.4512] | 0.5398 [0.5139, 0.5613] |
| Q5 (> 10.23) | 6,796 | 1,022 | 0.150 | 0.6902 [0.6703, 0.7089] | 0.6777 [0.6572, 0.6963] | 0.3960 [0.3766, 0.4164] | 0.3733 [0.3516, 0.3910] |
| Year 2014 (365 columns) | 33,898 | 2,880 | 0.085 | 0.5029 [0.4925, 0.5139] | 0.5163 [0.5065, 0.5279] | 0.4899 [0.4788, 0.5012] | 0.4501 [0.4400, 0.4623] |
| Year 2015 (365 columns) | 33,898 | 2,880 | 0.085 | 0.4747 [0.4637, 0.4854] | 0.4986 [0.4876, 0.5097] | 0.4351 [0.4233, 0.4458] | 0.4087 [0.3992, 0.4192] |
| Year 2016 (2016-01-01 – 10-31, 304 columns) | 33,898 | 2,880 | 0.085 | 0.5396 [0.5282, 0.5513] | 0.5776 [0.5662, 0.5892] | 0.4388 [0.4279, 0.4506] | 0.3502 [0.3394, 0.3614] |

Consumption quintile edges (median present-day kWh, all 42,372 rows, label-free): 0.32, 3.34, 6.30, 10.23
(`strata.consumption_quintile.edges`). The 2016 year has 304 of its 305 calendar days in the file (the file has 1,034
date columns for a 1,035-day span).

Reading (descriptive):
- **Holds across data quality and size.** Both upward scores rank thieves above honest consumers (interval above 0.5)
  in all 5 missing strata, all 4 zero-share strata and all 5 consumption quintiles; the frozen C1 is below 0.5 in all
  14. So the direction F4 found is not produced by missing data, by zero days or by one consumption class.
- **Not only a level effect.** In the middle quintiles Q3 and Q4 the thieves do **not** consume more than their peers
  (level AUC 0.5405, 0.5398, intervals above 0.5) and the upward scores still rank them higher (0.64–0.65).
- **Mostly between years.** Inside a single calendar year the upward signal is weak or absent (2015: `d_up_t` 0.4747,
  `f4b_up_t_nz` 0.4986 with 0.5 inside the interval; 2014 near 0.5; 2016 0.54–0.58). The level of the thieves
  relative to their peers rises from year to year (level AUC 0.4501 → 0.4087 → 0.3502). The labelled thieves'
  consumption grows relative to their peers over 2014–2016, and the largest step of a whole-record scan picks this up.
  This also explains C-4 (short windows lose the signal).
- C1 inside 2014 is not below 0.5 (0.4899 [0.4788, 0.5012]); in 2015 and 2016 it is.

## 6. What this implies for the platform's theft model

| Reading | Evidence for | Evidence against or missing |
|---|---|---|
| Platform model: theft is a reduction of the metered energy from an onset (Jokar h1–h4 report at most 0.8 of the energy; h5–h6 keep it; `src/data_source/theft_injector.py` docstring) and C1 looks for a persistent drop from an onset (`results/final/final_report.md`, limitations row 18) | On SGCC: none. C1 is below 0.5 overall and in 14 of 14 data-quality and size strata (§5) | Thieves consume more than peers (level AUC 0.3826 overall); their consumption rises against peers, not falls |
| SGCC labels mark consumers whose theft **ended** inside the record (for example after an inspection), so their metered use rises | The upward step ranks thieves higher in every stratum; the level relative to peers rises from 2014 to 2016 | The labels carry no dates or procedure (`results/revision/f4/references.md`); upward step positions are spread over the whole record with no common date (`diagnosis.json` `descriptive.up_step_position`); cannot be confirmed |
| The labelled group is **selected differently** (for example larger or growing consumers are inspected and labelled) | Thief share 0.150 in the top consumption quintile against 0.046 in the lowest (§5); on D, median kWh alone has AUC 0.62 (`dev/explore_d0.json` `single.median_kwh`) | Cannot be separated from the previous reading without onset or inspection dates |

What can be said plainly: the SGCC labels go with metered consumption that is higher and rising relative to peers; the
platform's simulated theft lowers the metered consumption. SGCC therefore cannot test C1's model either way: a low C1
AUC on SGCC measures the mismatch between what the labels mark and what C1 looks for, not C1's ability to find a drop
when one exists. The evidence for C1 detecting a drop rests on the simulated injections only. The F4b score is not a
detector of the platform's theft model; it is a better description of what the SGCC labels go with.

## 7. G11 sweep (development rows D only)

`sweep.json` `rows[i]`: one assumption changed at a time from q 0, W 1,034, G 448, L 14; `f4b_up_t_nz` and `d_up_t`
at the same setting; paired differences F4b − `d_up_t` (500 resamples of D). Breaking rules (`design.md` §6):
(i) first setting with F4b AUC lo ≤ 0.5; (ii) first setting with paired top-1 % precision difference lo ≤ 0.

Rows 1–17: `sweep.json` (pre-registered grid); rows 18–26: `sweep_ext.json` (after results, descriptive, not
pre-registered; same locked code, wider grid). Each cell: value on D; F4b AUC with 95 %; P top 1 % of each; the paired
P top 1 % difference; AP of each and the paired AP difference (`rows[i].d_up_t.*`, `rows[i].f4b_up_t_nz.*`,
`rows[i].diff_ci95.*`).

| Setting | `d_up_t` AUC | F4b AUC [95 %] | `d_up_t` P1 % | F4b P1 % | Diff P1 % [95 %] | `d_up_t` AP | F4b AP | Diff AP [95 %] |
|---|---|---|---|---|---|---|---|---|
| q 0 (chosen) | 0.6584 | 0.6646 [0.6497, 0.6800] | 0.163 | 0.350 | [0.103, 0.266] | 0.1408 | 0.1844 | [0.0324, 0.0542] |
| q 0.1 kWh | 0.6584 | 0.6660 [0.6528, 0.6798] | 0.163 | 0.369 | [0.143, 0.296] | 0.1408 | 0.1911 | [0.0387, 0.0630] |
| q 0.5 | 0.6584 | 0.6677 [0.6541, 0.6821] | 0.163 | 0.453 | [0.197, 0.369] | 0.1408 | 0.2067 | [0.0535, 0.0803] |
| q 1 | 0.6584 | 0.6703 [0.6561, 0.6839] | 0.163 | 0.478 | [0.232, 0.409] | 0.1408 | 0.2164 | [0.0599, 0.0913] |
| q 2 | 0.6584 | 0.6707 [0.6568, 0.6839] | 0.163 | 0.562 | [0.310, 0.490] | 0.1408 | 0.2239 | [0.0660, 0.1009] |
| q 5 | 0.6584 | 0.6564 [0.6425, 0.6701] | 0.163 | 0.537 | [0.278, 0.448] | 0.1408 | 0.1960 | [0.0405, 0.0700] |
| W 1,034 | 0.6584 | 0.6646 [0.6517, 0.6771] | 0.163 | 0.350 | [0.108, 0.271] | 0.1408 | 0.1844 | [0.0328, 0.0562] |
| W 730 | 0.6240 | 0.6288 [0.6158, 0.6440] | 0.163 | 0.291 | [0.049, 0.212] | 0.1381 | 0.1642 | [0.0169, 0.0360] |
| W 365 | 0.5531 | 0.5833 [0.5677, 0.5978] | 0.153 | 0.227 | [0.005, 0.133] | 0.1132 | 0.1268 | [0.0063, 0.0208] |
| W 180 | 0.4923 | 0.5539 [0.5377, 0.5683] | 0.128 | 0.246 | [0.059, 0.192] | 0.0977 | 0.1136 | [0.0085, 0.0221] |
| W 90 | 0.4487 | 0.5220 [0.5071, 0.5346] | 0.044 | 0.103 | [0.012, 0.099] | 0.0731 | 0.0865 | [0.0100, 0.0164] |
| G 50 | 0.6501 | 0.6592 [0.6429, 0.6735] | 0.153 | 0.350 | [0.121, 0.286] | 0.1389 | 0.1805 | [0.0302, 0.0538] |
| G 2,000 | 0.6626 | 0.6682 [0.6547, 0.6826] | 0.182 | 0.335 | [0.059, 0.236] | 0.1435 | 0.1865 | [0.0314, 0.0542] |
| L 30 | 0.6600 | 0.6630 [0.6494, 0.6775] | 0.167 | 0.374 | [0.133, 0.291] | 0.1445 | 0.1908 | [0.0344, 0.0583] |
| L 60 | 0.6629 | 0.6564 [0.6417, 0.6712] | 0.163 | 0.394 | [0.163, 0.310] | 0.1531 | 0.1917 | [0.0278, 0.0494] |
| L 120 | 0.6487 | 0.6380 [0.6235, 0.6531] | 0.153 | 0.424 | [0.192, 0.350] | 0.1474 | 0.1822 | [0.0237, 0.0456] |
| L 240 | 0.5956 | 0.5846 [0.5701, 0.5986] | 0.128 | 0.424 | [0.232, 0.379] | 0.1322 | 0.1624 | [0.0192, 0.0394] |
| *ext.* q 10 | 0.6584 | 0.6221 [0.6089, 0.6362] | 0.163 | 0.458 | [0.209, 0.372] | 0.1408 | 0.1682 | [0.0152, 0.0425] |
| *ext.* q 20 | 0.6584 | 0.6162 [0.6039, 0.6283] | 0.163 | 0.365 | [0.128, 0.276] | 0.1408 | 0.1551 | [0.0007, 0.0290] |
| *ext.* q 50 | 0.6584 | 0.5531 [0.5452, 0.5603] | 0.163 | 0.379 | [0.128, 0.306] | 0.1408 | 0.1247 | [−0.0274, −0.0038] |
| *ext.* W 60 | 0.4599 | 0.5260 [0.5133, 0.5396] | 0.079 | 0.079 | [−0.044, 0.044] | 0.0762 | 0.0867 | [0.0071, 0.0137] |
| *ext.* W 30 | 0.5053 | 0.5183 [0.5056, 0.5306] | 0.148 | 0.089 | [−0.103, −0.012] | 0.0938 | 0.0905 | [−0.0082, 0.0003] |
| *ext.* G 10 | 0.6338 | 0.6483 [0.6353, 0.6622] | 0.128 | 0.345 | [0.138, 0.286] | 0.1302 | 0.1663 | [0.0261, 0.0469] |
| *ext.* G 5 | 0.6089 | 0.6271 [0.6121, 0.6401] | 0.143 | 0.281 | [0.066, 0.219] | 0.1234 | 0.1490 | [0.0172, 0.0355] |
| *ext.* L 360 | 0.5632 | 0.5477 [0.5354, 0.5588] | 0.108 | 0.320 | [0.145, 0.271] | 0.1139 | 0.1251 | [0.0049, 0.0187] |
| *ext.* L 480 | 0.5210 | 0.5142 [0.5052, 0.5228] | 0.118 | 0.271 | [0.099, 0.217] | 0.0965 | 0.1017 | [0.0008, 0.0103] |

Breaking points (`sweep.json` `breaking_point`; `sweep_ext.json` `breaking_point`):

- **Pre-registered grid: no breaking point** for any assumption under either rule.
- **Record window: the top-of-ranking gain breaks at 60 record columns** (paired P top 1 % [−0.044, 0.044]; at 30
  columns F4b is worse at the top, [−0.103, −0.012]). The AUC rule does not break down to 30 columns, but the F4b AUC
  is barely above 0.5 there (0.5183 [0.5056, 0.5306]). Compared with round 1 (`d_up_t` broke at 180 days on the
  training split, `results/revision/f4/sweep.json`; here 0.4923 at 180 on D), the masked score keeps a weak signal in
  short windows; why was not examined.
- **Zero threshold q** (the assumption behind the fix: a day at or below q carries no information about the consumer):
  no break under either rule up to 50 kWh, but the AP gain shrinks from q 2 kWh on and **reverses at q 50 kWh** (AP
  difference [−0.0274, −0.0038]); at that point most days of most consumers are masked (the consumption quintile
  edges are 0.32–10.23 kWh/day, §5). The rise in P top 1 % for q between 0.1 and 2 kWh was seen after the H scoring
  and is not claimable (§8).
- **Group size G**: no break from 5 to 2,000 peers.
- **Segment length L**: no break up to 480 days, but the AUC approaches 0.5 (0.5142 [0.5052, 0.5228] at L 480), as
  longer segments leave fewer candidate change days in a 1,034-day record.

## 8. Negative and limiting results

- **Not a fresh test.** H is part of the training split; the F4 diagnosis read its labels in aggregate (for example
  the upward-step AUC over all training rows). The direction of the H result for `d_up_t` was known in aggregate before
  F4b; only the F4b design choice is independent of H.
- **No AUC gain.** The zero rule does not improve the AUC (paired [−0.0046, 0.0208] on H); it improves the top of the
  ranking and AP.
- **Still far below the supervised CNN at the top** (0.32 against 0.67–0.78 precision in the top 1 %, on different
  sets).
- **The C1-direction variants stay failed** on H (P1 fails for `c_c1_matched` and `b1_c1_imputed_zheng_eq1`).
- **Within one calendar year the upward signal is weak or absent** (§5); the score depends on a multi-year record.
- **The score rewards rising consumption**, which would flag every consumer whose load grows; it is not a theft
  detector in the platform's sense (§6).
- **The zero rule hides a theft that reads exactly 0 kWh** and then returns to normal.
- On D, masking low days up to 2 kWh gave a higher top-1 % precision than the chosen q = 0 (§7). This was seen after
  the H scoring and is **not claimable**; choosing q from it would be tuning on development results after the test.
- MAP@100 is unstable under ties (for example C1 MAP@100 ranges 0.0881–0.3131 over the draws on H); it is reported,
  not used.

## 9. Deviations

1. **Extra commit before the solution log:** the D/H partition and the label-free data check were committed first
   (`508ba63`), so that H was fixed before any F4b label read. Not a change of plan.
2. **Development runs outside the queue.** Feature builds for development draws 1 and 2 (62 s and 98 s) and the
   development analysis (light bootstrap, a few minutes, single process) ran outside the heavy queue; draw 0 ran
   through it (`f4b-dev-features`, 56 s). The once-only scoring and both sweeps ran through the queue.
3. **G11 continued after results** (`sweep_ext.json`, script `scripts/revision_f4b_sweep_ext.py`, not
   pre-registered, D only, the locked sweep code with a wider grid), because the pre-registered grid reached no
   breaking point.
4. **Bonferroni level.** The design kept round 1's 1 − 0.05 / 3 = 0.9833 for comparability, though F4b scores one new
   variant; this is stricter than 1 − 0.05 / 1.
5. Year 2016 has 304 columns in the file (§5); the windows follow the file's date columns.

## 10. Files

| File | What |
|---|---|
| `data_check.json`, `partition.json` | Label-free data check (C-1); D / H partition (commit `508ba63`) |
| `solution_log.md`, `dev/explore_d{0,1,2}.json` | Causes, candidates, development evidence on D (commit `563f345`) |
| `design.md`, `design.json` | Pre-registration (tag `revision-f4b-cp1`), hashes |
| `references.md` | Zheng et al. 2018 (P@k, MAP@N); SGCC release page |
| `scored_once.json` | Once-only marker: times, pre-registration commit, H hash |
| `results_h.json` | H metrics, intervals, verdicts |
| `robustness.json` | Robustness strata on the training split |
| `sweep.json`, `sweep_ext.json` | G11 sweep on D (pre-registered; extension after results) |
| `results.json` | Headline numbers (`scripts/revision_f4b_tables.py`) |
| `scores_f4b.npz`, `dev/features_d*.npz`, `*.log` (git-ignored) | Every score of every row; development features; logs |
| `scripts/revision_f4b_sgcc.py`, `src/revision/f4b_sgcc.py` | Data check, partition, scoring, robustness, sweep |
| `scripts/revision_f4b_explore.py`, `scripts/revision_f4b_sweep_ext.py`, `scripts/revision_f4b_tables.py` | Development exploration; sweep extension; tables and headline file |
| `tests/revision/test_f4b_sgcc.py` | 10 tests (partition, label guard, frozen-engine equality of the upward scan, features, zero rule, end-to-end score and sweep on synthetic data) |
