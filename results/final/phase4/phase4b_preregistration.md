# Phase 4b pre-registration: blind test on injection 3

Committed together with the frozen method (`config/layer3_ntl_4b_frozen.yaml`), before injection 3's head-end
archive is built, before the baseline is re-run on it and before its labels are read. Design
`results/final/phase4/phase4b_design.md` §6, approved by the owner on 2026-12-02 with changes (recorded in
`results/final/phase4/progress.json`, `owner_decisions_4b_2026_12_02`). Nothing here changes after the test.

## 1. What is frozen

- **Method: C1, t score, whole segment** (`C1__t__whole`). For every household, the daily ratio
  y = log((E + 0.1 kWh) / (P + 0.1 kWh)) is computed, where P is the mean energy that day of the other online
  households on the same DT, **excluding households of the same eMARC source** (twin rule; source-group file of
  decision D3, `ntl_step.same_source_mask`). The step day is the day with the largest Welch t among downward
  mean shifts, with at least 14 valid days on each side. The household's score is that t, computed from data from
  1 January to the cut-off. Code: `src/analytics/ntl_step.py`; runner: `scripts/run_phase4b.py`. Settings are
  fixed in the frozen file and the engine module (ε 0.1 kWh, L 14, all [our choice]).
- **How it was chosen.** It was picked from 42 configurations plus C0 by the pre-stated rule: the largest macro
  AP over h1–h4 on the v2 development draw at λ_true = 0, with ties going to the earlier configuration and C0
  first. The configurations were C1 6, C2 6, C2-lin 6, C3 {C0, C2x} 12 and C3 {C0, C1, C2x} 12.
  - **Nested out-of-sample estimate of the selection procedure:** macro AP **0.438 [0.349, 0.681]**. It comes from
    4 source-group folds × leave one attack out, with stream `phase4.select/v2` and a cluster bootstrap with the
    choices held fixed.
  - **Every one of the 16 outer selections picked this configuration.** So the nested estimate equals the
    in-sample value, and the selection itself shows no optimism. The interval comes from the 56 source groups.
  - Source: `results/final/phase4/phase4b_development.json`.
- **The method does not use the DT balance.** C2, C2-lin and every ensemble lost the selection. Its injection 3
  values are therefore the same at λ_true = 0, 2 % and 4 % by construction; they are still reported in one table
  as the owner decided (§3).
- **Baseline:** the frozen Stage 5 detector (Jokar SVM, `update`, ungated, `config/layer3_ntl_params_v2.yaml`
  unchanged), re-run once on injection 3. Only the test phase is run: models fitted on January–June, July–December
  scored, the Stage 5 code path.

## 2. Test data

- **Injection 3** (`results/layer3_v2/ntl_inj3/sealed.json`): drawn and sealed at 2026-12-02T00:44:30, before any 4b
  development; streams `theft.pick/v2_inj3` and `theft.attack/v2_inj3`.
- **Consumer data comes through the Phase 2 head-end path.** `scripts/build_hes_archive.py --injection inj3` writes
  it to `results/layer3_v2/ntl_inj3/hes_archive/`. The fleet takes the AMI export and the engine columns of the
  daily energy from injection 3; the placement and the DT frame come from dataset v2. A month that does not arrive
  complete is a stop.
- **Scoring:**
  - July–December is scored.
  - The household score uses data up to 31 December.
  - Each monthly inspection list uses data up to that month's end (the score is recomputed at each month-end).
  - The baseline's monthly list follows the Stage 5 convention: rank by that month's flag share, ties broken by
    the mean day score.
- **Labels are read once,** by `scripts/run_phase4b.py inj3-open` through `evaluate.load_inj3_household_labels`.
  - The command refuses to run unless this file, the frozen file, the runner, the engine module and the evaluator
    are committed as they are.
  - It writes `results/layer3_v2/ntl_inj3/labels_opened.json` before it reads the labels, and refuses if that
    file exists.

## 3. Primary

- **Metric:** macro average precision over h1–h4, leave one attack out (`evaluate.fold_targets`).
  - Fold h_k's positives are the h_k thieves with onset on or before 31 December.
  - The negatives are the honest households.
  - Other thieves are excluded from the fold.
  - A household with no C0 score in a fold is left out of that fold for both methods (none were in Stage 5).
- **Interval:** cluster bootstrap over the 56 source groups, 2,000 resamples, stream `phase4.inj3.boot`,
  percentile 2.5–97.5.
- **Paired difference:** frozen method minus baseline in macro AP, with method and baseline on the same resample.
- **Main results table:** the method's primary and the paired difference at **λ_true = 0, 2 % and 4 %**
  (identical here, since the method does not read the DT balance).
- **The headline sentence will state** that dataset v2's DT balance has no technical LV loss at λ_true = 0, and
  that any claim holds only as far as the λ_true = 2 % and 4 % results hold. It will also say that these are
  identical for this method because it does not use the balance.
- **The nested development estimate (0.438 [0.349, 0.681]) is reported next to the test primary.**

## 4. Secondary (each with its interval, false alarms beside every detection metric)

- **Precision at a 1 % monthly inspection budget.**
  - Per fold, pooled over July–December, then the macro over h1–h4.
  - Intervals: Wilson for the pooled count and the cluster bootstrap for the macro.
  - Also the paired difference against the baseline.
- **Recall at precision 0.5** (macro over h1–h4), with the paired difference.
- **Honest-day rate (a) at the 1 % budget:** honest household-days on a monthly list over all honest online
  household-days, pooled over the h1–h4 folds. Wilson and cluster intervals. For the baseline, definition (b) as
  well: Stage 5's flagged-day share.
- **Inspections per distinct true thief found at the 1 % budget,** pooled over the h1–h4 folds, with a cluster
  interval. Also inspections per true positive (= 1 / precision).
- **Pooled values beside macro** (owner rule of 2026-12-01): pooled AP over the stacked fold rows, pooled
  precision at 1 % and pooled recall at precision 0.5.

## 5. Descriptive (no claim)

- AP per attack (h1–h4); AP on h5 and h6 (tariff shifts keep the daily energy, so an energy step cannot see them,
  and the development draw shows C1 at chance there: 0.017 and 0.016 against the baseline's 0.29 and 0.38).
- By onset month: the thieves' median rank share and the share in the top 1 % of their fold. An onset in early
  January leaves no pre-period; an onset late in the year leaves a short post-period.
- The twin-included variant of the frozen method (its peer mean keeps same-source households). It measures the twin
  artefact and is never selectable; on development it is 0.452 against 0.438.

## 6. Known limits, stated before the result

- C1 relies on the attack model of h1–h4: the household reports a reduced share every day from the onset on
  (`theft_injector`). A thief who steals intermittently, or whose reduction drifts, shows no single clean step. The
  test cannot speak to that, because injection 3 uses the same attack model.
- On development, C1's inspection lists keep returning the same households month after month. At the 1 % budget it
  needed 10.2 inspections per distinct thief found, against C0's 6.3, although its precision per inspection was
  higher (0.367 against 0.299). Both are reported, and neither is dropped.
- The test is reported whether or not the method beats the baseline. Nothing is re-tuned after the labels are read.

## 7. Stop rules

The run stops, and the reason goes into `results/final/phase4/progress.json`, if any of these happens:

- an injection 3 archive month does not arrive complete;
- the baseline's household set or skip count is inconsistent with the roster;
- the labels' household set differs from the scored households;
- any file named in §2 is not committed as it is when the labels are opened.
