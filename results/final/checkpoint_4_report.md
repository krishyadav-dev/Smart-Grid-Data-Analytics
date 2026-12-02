# Checkpoint 4: theft detection through the head-end path and an improved method (Phase 4)

Date: 2026-12-02. Branch `feat/dataset-v2`. **[our choice]** marks values or choices without a cited source.

Sources:
- Phase 4a closed in `6f90766`.
- The Phase 4b design is `results/final/phase4/phase4b_design.md`. The owner approved it on 2026-12-02 with changes, recorded in
  `results/final/phase4/progress.json` under `owner_decisions_4b_2026_12_02`.
- The pre-registration is `results/final/phase4/phase4b_preregistration.md`. It was frozen with the method in `56edd6f`.
- Every test number below comes from `results/final/phase4/test_results.json`. Every development number comes from
  `results/final/phase4/phase4b_development.json`.

## 1. Outcome

**Done; stopped at Checkpoint 4.** Injection 3's labels were opened once (`scripts/run_phase4b.py inj3-open`, 2026-12-02 06:51:30, at
`bf478ba`). This was after the method, the pre-registration, the runner, the engine module and the evaluator had been committed.
None of the stop rules fired:
- every archive month arrived complete;
- the baseline scored all 5,824 households with 0 skipped;
- the labels' household set equals the scored set;
- every file named in pre-registration §2 was committed as it is.

Nothing was tuned after the labels were read.

**Headline (pre-registered form).**
- On injection 3, the frozen method ranks h1–h4 thieves better than the frozen Stage 5 detector:
  - the frozen method is C1: a step in the household's energy relative to its DT peers, twins excluded, t score, whole segment;
  - the Stage 5 detector is Jokar SVM, `update`, ungated.
- Dataset v2's DT balance has no technical LV loss at λ_true = 0. A claim that rests on the balance holds only as far as the
  λ_true = 2 % and 4 % results hold. This method does not read the balance, so its values at 2 % and 4 % are identical to those at 0
  by construction (§2).
- **At the 1 % monthly inspection budget, the method is not better than the baseline.** Its precision is the same, and it finds half
  as many distinct thieves (§3, item 1).

**Primary:** macro average precision over h1–h4, leave one attack out. Intervals are 95 %, from a cluster bootstrap over the 56 source
groups (2,000 resamples, stream `phase4.inj3.boot`), with method and baseline paired on the same resample.

> **Method 0.408 [0.328, 0.640]; baseline 0.242 [0.202, 0.315]; paired difference +0.166 [+0.062, +0.383].**
>
> **Next to it, the nested out-of-sample estimate from development: 0.438 [0.349, 0.681].** All 16 outer selections picked this
> configuration. The test value lies inside the development interval.
>
> **False alarms at the operating point, quoted with it:** at the 1 % monthly budget, 908 of the method's 1,296 inspections land on
> honest households (baseline: 905). The method's honest-day rate (a) is 0.711 % (baseline 0.709 %).

The intervals are skewed upward for both methods, as on development: the points sit in the lower part of the percentile intervals. The
bootstrap resamples only 56 clusters, and each serves 85–128 households (`results/layer3_v2/ntl/source_groups_v2.json`), which makes
the intervals wide. I have not traced the skew further.

## 2. Main table (λ_true = 0, 2 %, 4 %; owner decision 3)

| λ_true | Method macro AP | Baseline macro AP | Method − baseline, AP | Method − baseline, precision at 1 % | Method − baseline, recall at precision 0.5 | False inspections at 1 % (method / baseline, of 1,296) |
|---|---|---|---|---|---|---|
| 0 | 0.408 [0.328, 0.640] | 0.242 [0.202, 0.315] | **+0.166 [+0.062, +0.383]** | −0.002 [−0.071, +0.236] | +0.153 [+0.040, +0.412] | 908 / 905 |
| 2 % | 0.408 [0.328, 0.640] | 0.242 [0.202, 0.315] | +0.166 [+0.062, +0.383] | −0.002 [−0.071, +0.236] | +0.153 [+0.040, +0.412] | 908 / 905 |
| 4 % | 0.408 [0.328, 0.640] | 0.242 [0.202, 0.315] | +0.166 [+0.062, +0.383] | −0.002 [−0.071, +0.236] | +0.153 [+0.040, +0.412] | 908 / 905 |

The 2 % and 4 % rows equal the 0 row because neither C1 nor the baseline reads the DT balance
(`main_table_by_lambda_true_pct.*.same_as_lambda_0`). The rows are therefore **not** evidence that the result is robust to LV loss.
They show only that the result does not depend on it.

## 3. Secondary (pre-registration §4), macro and pooled side by side

Rules for this table:
- Macro values are means over the four attack folds and carry cluster-bootstrap intervals.
- Pooled values stack the four folds' rows.
- Pooled proportions carry Wilson intervals. Pooled counts per thief carry cluster intervals.
- Pooled AP and pooled recall at precision 0.5 have **point values only**; see §7, deviation 2.

| Metric | Method | Baseline | Difference [95 %] |
|---|---|---|---|
| AP, macro | 0.408 [0.328, 0.640] | 0.242 [0.202, 0.315] | +0.166 [+0.062, +0.383] |
| AP, pooled | 0.411 | 0.157 | – |
| Recall at precision 0.5, macro | 0.348 [0.263, 0.623] | 0.195 [0.145, 0.273] | +0.153 [+0.040, +0.412] |
| Recall at precision 0.5, pooled | 0.340 | 0.112 | – |
| Precision at 1 % monthly budget, macro | 0.299 [0.232, 0.536] | 0.302 [0.257, 0.352] | −0.002 [−0.071, +0.236] |
| Precision at 1 %, pooled (true / inspected) | 0.299 [0.275, 0.325] (388 / 1,296) | 0.302 [0.277, 0.327] (391 / 1,296) | – |
| **False inspections at 1 %, pooled** | **908** | **905** | – |
| Honest-day rate (a) at 1 %, pooled: honest household-days on a list / honest online household-days | 0.711 %; Wilson [0.703, 0.720]; cluster [0.471, 0.778] (27,690 / 3,892,872) | 0.709 %; Wilson [0.700, 0.717]; cluster [0.657, 0.752] (27,592 / 3,892,872) | – |
| Honest-day rate (b), baseline only: Stage 5 flagged-day share, six folds | – | **38.19 % [38.15, 38.23]** (2,230,216 / 5,839,308) | – |
| Distinct thieves found at 1 %, pooled over h1–h4 | **105** | **210** | – |
| Inspections per distinct thief found | **12.3 [7.4, 15.6]** | **6.2 [5.7, 7.0]** | – |
| Inspections per true positive (= 1 / precision) | 3.34 | 3.31 | – |

Notes:
- The method has no day flag, so it has no rate (b). Its false alarms are the inspections it spends on honest households: 908.
- Rate (b) shows how the baseline produces its list. It flags 38.2 % of honest July–December days, the same as on development
  (38.18 %, Stage 5), and its monthly list is the top 1 % by flag share.

**Per attack** (descriptive; points without intervals; positives / scored households per fold: h1 80 / 5,407, h2 84 / 5,411, h3
71 / 5,398, h4 86 / 5,413):

| Attack | Method AP (test / dev) | Baseline AP (test / dev) | Method precision at 1 %, Wilson; false of 324 | Baseline precision at 1 %, Wilson; false of 324 | Distinct thieves found (method / baseline) |
|---|---|---|---|---|---|
| h1 | 0.294 / 0.374 | 0.103 / 0.114 | 0.191 [0.152, 0.238]; 262 | 0.241 [0.197, 0.290]; 246 | 19 / 52 |
| h2 | **0.214 / 0.174** | **0.372 / 0.291** | 0.093 [0.066, 0.129]; 294 | 0.327 [0.278, 0.380]; 218 | 11 / 52 |
| h3 | 0.559 / 0.649 | 0.251 / 0.322 | 0.429 [0.376, 0.483]; 185 | 0.315 [0.267, 0.367]; 222 | 34 / 54 |
| h4 | 0.564 / 0.557 | 0.242 / 0.289 | 0.485 [0.431, 0.539]; 167 | 0.324 [0.275, 0.377]; 219 | 41 / 52 |

## 4. Findings you should know (said plainly)

1. **Better ranking, not a better inspection list.**
   - Over the year, C1 puts thieves higher in the household ranking: AP +0.166, recall at precision 0.5 +0.153, both with intervals
     above 0.
   - At the 1 % monthly budget, precision is unchanged: 0.299 against 0.302.
   - It reaches **105 distinct thieves against the baseline's 210**: 12.3 inspections per thief found against 6.2.
   - Its 388 true inspections fall on 105 thieves, 3.7 visits each. The baseline's 391 fall on 210 thieves, 1.9 each.
   - The reason is that each month's list is recomputed from data up to that month-end. A household with a clear step stays at the
     top month after month. The pre-registration stated this before the test (§6: 10.2 against 6.3 on development). The test
     confirms it, and it is larger here.
   - For an operator who inspects each household once, the method as frozen would need a rule that drops households already
     inspected. That rule is a method change and was not tested (§9, decision 2).
2. **h2 is the method's weak attack, and the baseline beats it there.**
   - Test: AP 0.214 against 0.372; precision at 1 % 0.093 against 0.327.
   - Development: 0.174 against 0.291. The direction is the same.
   - h2 switches the meter off for at least 4 h a day (`theft_injector`). I have not traced why its daily step is weaker in C1's
     score. Tracing it would need a development run; injection 3 is not reused.
   - On h1, h3 and h4 the method's AP is higher than the baseline's. On h1 its precision at 1 % is still lower (0.191 against 0.241;
     19 thieves found against 52).
3. **Test against development.**
   - Method: 0.408 on test against 0.438 in development (in-sample and nested, which are equal). The test value is inside the nested
     interval [0.349, 0.681].
   - Baseline: 0.242 on test against 0.254 on development.
   - The paired difference is +0.166 on test against +0.184 on development.
   - Nothing suggests that the selection overfit the development draw.
4. **Tariff-shift attacks are invisible to the method, as stated before the test.**
   - h5 AP: 0.019 against the baseline's 0.314. h6 AP: 0.019 against 0.404.
   - h5 and h6 keep the daily energy. An energy step cannot see them, and they are outside the primary.
   - A deployed system would keep the Stage 5 detector for them.
5. **Onset timing** (descriptive; median rank share is the thieves' rank in their own fold, 0 = top; Wilson interval on the share in
   the top 1 %):

   | Onset | Thieves | Method: median rank share | Method: share in top 1 % | Baseline: median rank share | Baseline: share in top 1 % |
   |---|---|---|---|---|---|
   | January | 29 | 0.111 | 0.28 [0.15, 0.46] | 0.256 | **0 [0, 0.12]** |
   | February | 18 | 0.026 | 0.39 [0.20, 0.61] | 0.226 | 0.06 [0.01, 0.26] |
   | March | 28 | 0.007 | 0.57 [0.39, 0.73] | 0.192 | 0.07 [0.02, 0.23] |
   | April | 22 | 0.005 | 0.55 [0.35, 0.73] | 0.082 | 0.32 [0.16, 0.53] |
   | May | 32 | 0.017 | 0.31 [0.18, 0.49] | 0.041 | 0.28 [0.16, 0.45] |
   | June | 30 | 0.024 | 0.30 [0.17, 0.48] | 0.047 | 0.30 [0.17, 0.48] |
   | July | 21 | 0.028 | 0.29 [0.14, 0.50] | 0.008 | 0.57 [0.37, 0.76] |
   | August | 27 | 0.026 | 0.37 [0.22, 0.56] | 0.012 | 0.44 [0.28, 0.63] |
   | September | 21 | 0.041 | 0.38 [0.21, 0.59] | 0.012 | 0.48 [0.28, 0.68] |
   | October | 30 | 0.057 | 0.23 [0.12, 0.41] | 0.111 | 0.20 [0.10, 0.37] |
   | November | 30 | 0.060 | 0.23 [0.12, 0.41] | 0.164 | 0.20 [0.10, 0.37] |
   | December | 33 | 0.334 | 0.09 [0.03, 0.24] | 0.509 | 0.03 [0.01, 0.15] |

   - The baseline misses January–March onsets. Those thieves are already stealing in its January–June training set (design §2,
     item 3).
   - The method finds those thieves, but is weaker for January onsets, which leave no clean pre-period.
   - Both methods are weak for December onsets, which leave a short post-period.
   - The baseline is stronger for July–September onsets.
   - The two methods' strengths complement each other by onset month. No ensemble with C0 won the selection on development (§5), so
     this is an observation, not a claim.
6. **The twin artefact is small.** The twin-included variant (same-source peers kept; never selectable) scores 0.421 [0.342, 0.645]
   against 0.408. That is +0.013 on test and +0.014 on development. Excluding twins costs a little AP and removes a construction
   artefact of dataset v2.

## 5. Development results behind the choice (from `phase4b_development.json`; development data, not a test)

**Configurations and selection.**
- There were 42 configurations plus C0: C1 6, C2 6, C2-lin 6, C3 {C0, C2x} 12 and C3 {C0, C1, C2x} 12 (owner decision 1 added C2-lin).
- `C1__t__whole` won in-sample (0.438) and in all 16 nested selections.
- The runners-up were C3b__C2__t__whole (0.321), C1__t__w28 (0.312), C3b__C2lin__t__w28 (0.260) and C0 (0.254).

**C2 and C2-lin lost.**
- The balance-attributed steps score low on their own: C2__t__whole 0.125 and C2lin__t__whole 0.063. The best setting of each, at
  λ_true = 0, is below C0.
- The trade-off of C2-lin was stated with owner decision 1: theft present all year is partly absorbed by the k·E_DT term.
  - C2-lin is below C2 on the whole segment: t score 0.063 against 0.125, size score 0.044 against 0.088.
  - On the 28- and 56-day windows it is slightly above C2, but every one of those four settings is below 0.05.
  - I did not test the cause separately.
- Each DT balance holds the steps of all its thieves at once. I did not measure, for v2, how much each household's step is masked by
  the others. The v1 figures in `docs/Evaluation_Plan.md` (Limitations) are not quoted here for v2.

**λ_true oddity (reported, not explained).**
- Ensembles that contain C2 score *higher* with LV loss in the balance than without it:

  | Configuration | λ_true 0 | 2 % | 4 % |
  |---|---|---|---|
  | C3b__C2__t__whole | 0.321 | 0.367 [0.304, 0.499] | 0.344 [0.275, 0.479] |
  | C3a__C2__t__whole | 0.248 | 0.289 [0.249, 0.364] | 0.281 [0.231, 0.356] |

- C2 alone falls with λ_true: 0.125, then 0.118, then 0.105. C2-lin alone: 0.063, then 0.050, then 0.056.
- I have not traced the cause. Tracing it would need development runs only, not the test data.
- It does not affect the frozen method, which does not read the balance. It matters only if a balance-based method is proposed later.

## 6. Limitations (stated in the pre-registration and confirmed)

- **Attack model.** C1 relies on h1–h4 reporting a reduced share every day from onset (`theft_injector`). A thief who steals
  intermittently, or whose reduction drifts, shows no clean step. Injection 3 uses the same attack model, so the test cannot speak to
  that.
- **Repeated inspections.** At the 1 % budget the method revisits the same households (§4, item 1). The pre-registered precision
  counts each inspection. Inspections per distinct thief is the operator's number. Both are reported, and neither is dropped.
- **h5 and h6 are blind** to an energy step (§4, item 4).
- **No LV loss in the v2 balance at λ_true = 0.** This method does not use the balance, so the λ rows are identical by construction (§2).
- **Twins.** Dataset v2 draws on 56 eMARC source households, each serving 85–128 feeder households. Same-source peers are excluded
  from C1's peer mean (twin rule). The interval resamples the 56 groups, so it is wide.
- **Copies in the bootstrap.** When a resample repeats a household, its copies count as separate households in the inspection-list
  metrics. The point values have no copies.
- **One synthetic population.** Injection 3 is a third theft draw on the same 5,824 households, each with its own label seal. It is
  not new consumption data.

## 7. Deviations

| # | Deviation | When | Where recorded |
|---|---|---|---|
| 1 | **Pre-open amendment.** `blind_test_report` gained the baseline's honest-day rate (b), which pre-registration §4 promised but the report code did not compute. On development it came from Stage 5's stored summary; injection 3 has none. Regression proof: on development it equals Stage 5's stored value exactly (k 2,229,985, n 5,840,004). The rehearsal re-run differs from the committed one only by the added key. There is also a unit test. The method, frozen file, engine module, evaluator and pre-registration are unchanged. | After the injection 3 scores, **before** the labels were opened; commit `bf478ba`, full suite 720 passed | `progress.json` `phase_4b.pre_open_amendment` |
| 2 | **Pooled AP and pooled recall at precision 0.5 have no interval.** The report code bootstraps the macro values and the pooled inspection-list values, but not these two pooled ranking values. This is the same as the development and rehearsal outputs, and was not noticed before opening. Computing the intervals would read injection 3's labels a second time. I did not do it; it is your decision (§9, decision 3). The macro values, which carry the claim, have intervals. | Found when writing this report | this report |
| 3 | Per-attack AP and the onset-month medians are points without intervals. They are descriptive items (pre-registration §5). The onset-month top-1 % shares carry Wilson intervals. | By design | pre-registration §5 |

## 8. Proposed doc text (exact text; I did not edit `docs/`)

**`docs/Evaluation_Plan.md`, NTL section.** Insert after the Stage 4 result paragraph, which ends at line 251 with
"`docs/Layer3_plan.md` §8.". If the Stage 5 paragraph from Checkpoint 5 has been applied, insert after that instead:

> **Result, Phase 4b (Checkpoint 4, 2 Dec; dataset v2, injection 3; details in `results/final/checkpoint_4_report.md`).** Consumer data reach the theft engine through the Phase 2 head-end path. A step detector on each household's daily energy relative to its DT peers (same-source twins excluded; Welch t, whole segment; chosen out of sample from 43 configurations on the v2 development draw, nested estimate 0.438 [0.349, 0.681]) was frozen and tested once on a third theft draw. Macro average precision over h1–h4 is 0.408 [0.328, 0.640] against 0.242 [0.202, 0.315] for the frozen Stage 5 Jokar detector; paired difference +0.166 [+0.062, +0.383] (cluster bootstrap over the 56 source groups). The DT balance has no technical LV loss at λ_true = 0; the method does not read the balance, so its results at λ_true = 2 % and 4 % are identical. At a 1 % monthly inspection budget it is not better: precision 0.299 against 0.302, with 908 and 905 of 1,296 inspections on honest households, and 105 distinct thieves found against 210, because the same households stay at the top of successive monthly lists. It cannot see h5–h6 (AP 0.019 against 0.31–0.40) and is weaker than the baseline on h2 (0.214 against 0.372).

## 9. Decisions for you

1. **Result of record.** The frozen method's primary (+0.166 over the baseline) and its operating point (no gain in precision at 1 %;
   half the distinct thieves) are both the result. Should the report and the paper lead with both in one sentence, as §1 does?
2. **Repeated inspections.** A list rule that skips households already inspected would change the operator numbers in §4, item 1.
   It is a method change, so it would need development work and a new test draw. Alternatively, state it as future work.
3. **Pooled AP and pooled recall intervals** (§7, deviation 2). Do you want them computed? That would read injection 3's labels a
   second time, after the one-time opening, with the code fixed in advance and no other change. Or should they stay as points?
4. **The doc text in §8.**
5. **The λ_true oddity and h2** (§4, item 2; §5). Should these be traced on development data, or only reported?

## 10. Files and commits

**Results.**
- `results/final/phase4/test_results.json`: every pre-registered number.
- `results/layer3_v2/ntl_inj3/labels_opened.json`: the one-time opening record, with hashes of the frozen file, the method scores
  and the baseline.
- `results/layer3_v2/ntl_inj3/baseline_run.json` and `method_run.json`.
- `results/layer3_v2/ntl_inj3/hes_archive/archive.json`.
- `results/final/phase4/progress.json`.
- The score arrays are git-ignored. Their hashes are in the run records:

  | Array | SHA-256 |
  |---|---|
  | `jokar_test.npz` | `eba8f1f9…` |
  | `method_scores.npz` | `13e2a400…` |

**Commits.**
- `d1d962f`: injection 3 sealed; 4b design.
- `e15f1f2`: source-group file and guard; suite 707 passed.
- `56edd6f`: method frozen with the pre-registration; suite 718 passed, 1 skipped.
- `bf478ba`: injection 3 archive, baseline and method scored, pre-open amendment; suite 720 passed.
- The commit holding this report is named in its message and in `progress.json`.

**Run times.**
- Injection 3 head-end archive: 1,435 s.
- Baseline re-run: 8,080 s.
- Method: 7.6 s.
- Opening: 21.4 s.
