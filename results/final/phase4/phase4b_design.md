# Phase 4b design: method shortlist, out-of-sample selection and pre-registration draft

Written for the project owner, for approval before any 4b development and before the blind test. Date 2026-12-02.

Nothing in this document comes from a 4b experiment: no candidate method has been run on any data. Every number
quoted is an already-reported Stage 5 result (source key given) or a count of the data's construction.

## 1. Where 4b starts

- **Phase 4a is closed** (commit `6f90766`, `results/final/phase4/phase4a_equality.json`). The year of consumer
  block-load profiles and daily energies ran through the Phase 2 in-process path (meters → wire frames → `HesCore` →
  listener validation; 114,192 profile and 4,758 daily documents, 2,948 s, every block and day delivered exactly
  once) into an archive the theft engine now reads (`--source hes`; consumer index from the head-end roster).
  Equality: the input arrays are hash-equal (AMI at 96 and 24 samples, household daily matrix, consumer index), all
  12 monthly AMI files are byte-identical to the export, the balance re-run equals the committed
  `results/layer3_v2/ntl/summary.json` `balance` in all 861 leaves, and the day tables and the detector's gate input
  are equal. No detector re-run (D6). Full suite 700 passed.
- **Injection 3 is drawn and sealed** (2026-12-02 00:44, `results/layer3_v2/ntl_inj3/sealed.json`, 17 file hashes):
  streams `theft.pick/v2_inj3`, `theft.attack/v2_inj3`, the existing re-injection code
  (`theft_reinjection.redraw`, `write`), population reproduction check equal, prevalence and h1–h6 unchanged. The
  four label-bearing files are in `results/year_2024_v2_inj3/sealed/` and have not been opened; the draw's console
  output went to a file I have not opened, and the theft logger was silenced. A leakage-guard test checks the hashes
  on every run and that no engine module or script names the sealed directory.
- **Development data:** the v2 theft draw (`theft.pick/v2`, `theft.attack/v2`), both halves (decision D2). It is
  not a test set.

## 2. What the frozen Stage 5 detector misses (already-reported results only)

From `results/layer3_v2/checkpoint_5_report.md` §4.2–4.3 and `results/layer3_v2/ntl/summary.json`:

1. **It ranks above chance but its operating point is poor.** Macro AP h1–h4 0.254 [0.202, 0.343] against a
   prevalence of 0.0125; precision at a 1 % monthly budget 0.299 [0.265, 0.363]; 38.2 % of honest July–December days
   flagged (`jokar.honest_day_flag_rate.update`).
2. **It drifts with the season.** The honest flag share rises from 0.04–0.07 (January–April) to 0.34–0.51
   (May–December) (`jokar.drift_honest_flag_share_by_month`). The SVM sees a day's shape against the household's
   January–June days; a household whose own consumption changes with the season looks "attacked".
3. **It is trained on attacked days.** The benign set is the household's January–June days. Onsets are uniform
   over the year (`metering.assign_theft`), so about half of the thieves are already stealing during training, and
   the monthly update adds a further 31.5 % of thieves' attacked days to the benign set
   (`jokar.absorption_update`).
4. **It does not use the one physical fact that separates theft from a change in behaviour.** Energy stolen behind a
   consumer meter still flows through the DT meter. When an honest household uses less, its meter and its DT's
   meter both fall, and the DT balance B_DT = E_DT − Σ E_i does not move. When a thief starts under-reporting, the
   household's meter falls and B_DT rises by the stolen energy. Stage 5 dropped Jokar's DT condition because it was
   a gate that was open on 99.8 % of test DT-days (`jokar.gate_open_dt_days`); it was never used as continuous
   evidence.

h1–h4 make a household report on average about 0.45 of its true energy from the onset day on, every day after
(`theft_injector`: α, γ_t uniform on 0.1–0.8; h2 switches off at least 4 h a day). So an energy thief shows a
**persistent downward step** in its own reported energy and a **matching upward step** in its DT's balance. h5–h6
keep the daily energy and show neither; they are outside the primary metric (h1–h4), as in Stage 5.

## 3. Shortlist (justified before any result)

All candidates read only engine inputs: the consumer meters' daily energy from the head-end path (Phase 4a), the
DT and feeder-head meter frames, the head-end roster (household → DT), and, for the twin rule only, the
source-group file of decision D3 (§4). None reads voltage, labels, LV-overlay files or the GIS.

### C0. Frozen Stage 5 detector (reference and ensemble member)

Jokar SVM, update mode, ungated, `config/layer3_ntl_params_v2.yaml`, unchanged. On the development draw its stored
scores are used as they are; on injection 3 it is re-run once as the baseline.

### C1. Step in the household's own reported energy, normalised by its DT peers (twins excluded)

- Daily ratio y_i,d = log((E_i,d + ε) / (P_i,d + ε)), where P_i,d is the mean reported energy that day of the other
  households on the same DT that are online and **do not share household i's eMARC source** (twin rule), and
  ε = 0.1 kWh **[our choice: keeps near-zero days finite; about 2 % of the mean household day, 4.7 kWh]**.
  Dividing by the peers removes what all households on the DT share: the season, the weather and the calendar
  (the cause of the Stage 5 drift, §2 item 2).
- A single downward change point in the mean of y_i: for every candidate day τ with at least L days on each side,
  the shift Δ(τ) = mean(y before τ) − mean(y from τ) and its two-sample t statistic; τ̂_i = the τ with the largest
  t among Δ > 0. **[stated reasoning: the attack persists after onset, so theft is one step down in the
  household's level; a mean-shift statistic is the standard test for one step. No change-point reference is in
  `docs/References/`, so this is cited as reasoning, not as a source.]** L = 14 days **[our choice]**.
- Score: the step's size Δ̂_i or its t statistic, and the comparison window W (§5).
- It is a **neighbour-based** method, so it is also scored with same-source households kept in the peer mean, as
  the rule requires; that variant is descriptive (it measures the twin artefact), never selectable.

### C2. Balance-attributed step (C1 plus the DT balance)

- For each DT j, the daily balance b_j,d = E_DT,j,d − Σ_{i online} E_i,d − Ê_offline,j,d, with Ê_offline from the
  household's **own history** (the Stage 2 median rule, `ntl_engine.offline_estimate`) **[our choice: the Stage 4
  neighbour rule compares a household with its DT peers including same-source households, which the twin rule
  forbids for a feature]**.
- Attribution: b_j,d = c_j + Σ_i s_i · 1[d ≥ τ̂_i] + e_d over the DT's households with a downward step (C1), by
  bounded least squares with 0 ≤ s_i ≤ 2 u_i, where u_i is the household's drop in reported kWh per day across τ̂_i
  **[our choice: stolen energy cannot be negative, and with a steady true load it equals the reported drop; the
  factor 2 leaves room for a true-load change at the same time]**. Score: ŝ_i, the stolen kWh per day that both the
  household's step and the DT balance agree on.
- Why it should resist the season: an honest household's seasonal step has no counterpart in b_j, so its ŝ_i is
  near 0 whatever its own step. Why it should resist twins: b_j is an aggregate in which an honest twin's true and
  metered energy cancel; no household is compared with another's curve.
- **Construction fact 3 matters here and must be said:** dataset v2 has no LV wires, so b_j carries no technical
  LV loss that would vary with the load. C2 is therefore also run on the λ_true = 2 % and 4 % DT inputs that already
  exist (`results/layer3_v2/ntl/lambda_true_{2,4}/`) as a robustness sweep, on development and test data alike.
  Losses vary smoothly with load, so they should blur the step only a little, but that is the claim being checked.
- Meter error: each meter has a fixed gain (construction fact 4), so it scales the step by at most about 1 % and
  cannot create one.

### C3. Rank ensemble of C0 with C2 (and C1)

Equal-weight average of the ranks **[our choice: no learned weights, so nothing is fitted on the data that scores
it]**. Members: {C0, C2} and {C0, C1, C2}. Ranks are taken within one attack fold (C0's score differs by fold).

### Considered and not shortlisted (reasons, not results)

- **Retraining the SVM on peer-normalised days** (P0 plan candidate 2): needs a new (C, γ, q) tuning per fold,
  about 3 h per grid, and it addresses the drift only; C1 and C2 address the drift directly at a cost of minutes.
- **Consumer-meter events:** the simulation has no tamper events (magnet, cover open, neutral disturbance; IS 15959-2
  Table 10 lists them), so events carry no theft information in this model. Using them would need an invented tamper
  model.
- **Voltage-derived phase** (phase-level DT balance): forbidden (owner rule, Phase 2 decision 7).
- **LV circuits** (`config/lv_gis_v2.csv`): the overlay has no circuit meters, so a circuit gives no balance; a
  circuit-level peer comparison would be a narrower C1 with fewer peers. Not shortlisted.

## 4. Construction metadata for the twin rule (decision D3)

A new file `results/layer3_v2/ntl/source_groups_v2.parquet` with exactly two columns, `household` and
`source_group` (an integer 0–55; the eMARC home names are not carried), written by a Layer 1 script from
`selection_v2.parquet`. Engines may read it **only** to drop same-source households from a peer set. The leakage
guard enforces by test: the file has those two columns; the engine module names it in one function, which only
returns a boolean exclusion mask. The report will say that the exclusion removes a simulation artefact (identical
twins from 56 source homes), not information a utility would have.

## 5. Out-of-sample selection on the development draw

Configurations (24, plus C0): C1 and C2, each with score ∈ {Δ̂ (size), t} and W ∈ {28 days, 56 days,
the whole segment} (6 each); C3 with each C2 setting in two member sets (12). C0 alone is also a candidate, so "no improvement" can
be selected.

Selection metric: macro average precision over the h1–h4 folds, households scored on July–December exactly as in
Stage 5 (`evaluate.fold_targets`: fold h_k's positives are h_k thieves with onset on or before 31 December,
negatives the honest households).

Out of sample, twice over:

- **Grouped by source.** The 56 source groups are split into 4 folds of 14 groups (stream
  `phase4.select/v2` [our choice]); all households of a group are in the same fold.
- **Leave one attack out.** For held-out group fold g and attack h_k, the configuration is chosen by macro AP over
  the other three attacks on the households of the other three group folds; it is then scored on h_k in fold g.
  The held-out scores are pooled per attack and give the nested estimate of the **selection procedure**.
- The method frozen for the test is the configuration the same rule picks on all development data. The nested
  estimate, how often each configuration was picked, and the in-sample value of every configuration are reported
  together, so in-sample optimism is visible (the Phase 3 lesson).

Settings with no data-driven choice stay fixed and are listed as [our choice]: ε, L, the ×2 bound, equal ensemble
weights, ranking ties.

**False alarms beside every number.** For each configuration on development data and for the test: the honest-day
flag rate and inspections per true thief at the 1 % budget. The honest-day flag rate is defined twice and both are
reported: (a) at the budget: honest household-days spent on a monthly inspection list, over honest online
household-days; (b) Stage 5's day-flag definition, for C0 only (the other candidates do not flag days).

## 6. Pre-registration draft (committed before injection 3's labels are read)

- **Test data:** injection 3 on dataset v2, consumer data through the Phase 2 head-end path (an archive built from
  injection 3 exactly as in Phase 4a), scored July–December. Opened once, after the frozen method and this
  pre-registration are committed.
- **Primary:** macro AP over h1–h4, leave one attack out (`evaluate.fold_targets`, `evaluate.macro`), of the frozen
  method, with a cluster bootstrap interval (source groups as the unit, 2,000 resamples, stream
  `phase4.inj3.boot` [our choice]).
- **Baseline:** the frozen Stage 5 detector re-run once on injection 3 (test phase only: January–June training,
  July–December scored; `config/layer3_ntl_params_v2.yaml` unchanged). **Paired difference** in macro AP, frozen
  method minus baseline, paired cluster bootstrap.
- **Secondary:** precision at a 1 % monthly budget (pooled months, Wilson and cluster intervals); recall at
  precision 0.5 (macro over h1–h4); the honest-day flag rate (both definitions, §5); inspections per true thief at
  the 1 % budget; pooled P/R beside macro (owner rule of 2026-12-01).
- **Descriptive, no claim:** the twin-included variant of any neighbour-based component; C2 on λ_true = 2 % and 4 %;
  results per onset month (an onset in early January leaves no pre-period, so no step can be seen); per-attack AP.
- **Monthly lists use only data up to each month's end** (the score is recomputed at each month-end), as a utility
  would; the July–December household score uses data up to 31 December, as Stage 5's did.
- Report the result whether or not it beats the baseline.

## 7. Compute and order

| Step | Estimate |
|---|---|
| Source-group file, C1/C2 scores for all 24 configurations at 7 cut-off dates (6 month-ends + 31 Dec), development | under 30 min |
| Nested selection | minutes (scores are computed once) |
| Injection 3 through the head-end path | about 50 min (Phase 4a measured 4.2 min a month) |
| Frozen Stage 5 detector on injection 3 | about 2.4 h (Stage 5 test phase 8,649 s) |
| Frozen method on injection 3, metrics, bootstrap | under 30 min |

Order after your approval: source-group file and guard (commit) → development and nested selection → freeze the
method and commit it with the pre-registration (full suite first) → injection 3 archive → baseline and method on
injection 3 → open the labels once → Checkpoint 4 report.

## 8. What I need from you

1. Approve or change the shortlist (C0–C3) and the configurations of §5.
2. Approve the twin-rule handling: C1 primary with same-source peers excluded; C2's balance keeps every household
   in the aggregate (§3 C2 gives the reason); the D3 file as specified in §4.
3. Approve the pre-registration draft of §6, in particular the primary (macro AP h1–h4) with the source-group
   cluster bootstrap and the two honest-day definitions.
4. Approve running the injection 3 test through the head-end path (§6), about 50 min more than reading the export.
