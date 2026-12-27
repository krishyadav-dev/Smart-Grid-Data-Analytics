# E3 pre-registration: theft families outside Jokar h1-h6 (injection 4)

Written and committed **before** injection 4's labels are opened and before any E3 score exists. Plan:
`results/final/revision/paper_revision_plan.md` section 4 E3; guardrails G1-G6. Reviewer comments 1 and 4.
Sources: `results/revision/e3/references.md` (R1-R6). Dataset v2 only.

## 1. Injection 4 (drawn and sealed 2026-12-28, record `results/layer3_v2/ntl_inj4/sealed.json`)

- Population: dataset v2 rebuilt by `simulation_v2.build_population_v2`, hash-checked against `results/year_2024_v2`
  (`check_reproduction` equal).
- Thieves: round(p x 5,824) with p the v2 prevalence (497 of 5,824 = 8.53 %), drawn by
  `theft_families.assign_families`, a copy of `metering.assign_theft` with the kinds as an argument; kind uniform over
  N1-N4; onset day uniform over 2024; attack persists after onset. Streams `theft.pick/v2_inj4`,
  `theft.attack/v2_inj4` (master seed 42). Thieves per family are sealed (only the total was printed).
- Files: `theft_reinjection.write` (v2 cache, `sweep=False`) into `results/year_2024_v2_inj4`; label files moved unread to
  `sealed/` with the drawn parameters (`family_params.parquet`); SHA-256 of every file in `sealed.json`.
- Jokar `ATTACKS` and `evaluate.ENERGY_THEFT` are unchanged (G4).

| Family | Form (source) | Parameters, drawn per thief unless stated | Source of the range |
|---|---|---|---|
| N1 ramp | stolen share grows linearly per day from the onset, s_d = s_max min(1, (d+1)/R); reported = (1 - s_d) x (R3, "incremental evolving attack") | s_max ~ U(0.2, 0.9); R ~ U{28..91} days | s_max: 1 - Jokar h1 range (R1); R: [our choice] |
| N2 peak clipping | reported = min(x_t, beta_d), beta_d = c x (day's max 15-min value) (R2 Table I FDI2) | c ~ U(0.2, 0.8) | [our choice], borrowed from FDI1/FDI5 of R2 |
| N3 intermittent | each day after onset ON with probability pi; ON days = Jokar h1 (alpha per day); OFF days true (R4, On-Off over time) | pi ~ U(0.30, 0.50); alpha ~ U(0.1, 0.8) per ON day | pi: plan [our choice]; alpha: R1 |
| N4 night-only | 22:00-06:00 reported alpha x, other hours true (R4, On-Off on specific hours) | alpha ~ U(0.1, 0.8) per day | window: plan [our choice]; alpha: R1 |

**What "outside h1-h6" means here, stated before the results.** N1 and N2 have day shapes no Jokar attack produces (a
slow multi-week ramp; a cap on the peak). N3's attacked days have exactly h1's day shape; only its temporal pattern
(30-50 % of days) is new. N4's attacked days resemble a milder, fixed-window h2/h3. So N3 and N4 test new temporal
patterns, not new day shapes, against a detector that was trained on h1-h6 day shapes.

## 2. Detectors (frozen; nothing tuned on injection 4)

1. **Stage 5 Jokar, `circular` fold** (trained on all six Jokar attacks), test phase (fit January-June, score
   July-December), 96 samples a day, C, gamma, q from `config/layer3_ntl_params_v2.yaml` `folds.<variant>.circular`.
   Variant **update** is primary (as Stage 5); **static** is the ablation. Code: `scripts/revision_e3_jokar.py` (calls
   `ntl_detector.prepare` / `run_fold` unchanged). Consumer data from injection 4's head-end archive
   (`scripts/revision_e3_hes_archive.py`, a parameterised copy of `build_hes_archive.py`).
2. **Phase 4b C1** (`config/layer3_ntl_4b_frozen.yaml`, C1__t__whole) via `run_phase4b.engine_scores` with the injection
   4 paths (`scripts/revision_e3_engines.py c1`).
3. **Balance engine** (`ntl_engine.balance_estimates`, Stage 4/5 primary: bottom-up at lambda_assumed = 0,
   neighbour-ratio offline estimate), on real and ideal meters (`scripts/revision_e3_engines.py balance`).

## 3. Metrics (scoring code `scripts/revision_e3_score.py`, committed with this file)

Per family k (targets as Stage 5 / Phase 4b `evaluate.fold_targets`: 1 = thief of k with onset on or before 31 Dec,
0 = honest, other families' thieves excluded), for Jokar update, Jokar static and C1:

- **Primary:** AP of the July-December household score; precision at the 1 % monthly inspection budget (July-December,
  `evaluate.inspection_lists` / `budget_metrics`); distinct thieves found at 1 %; honest-day rate (a) (honest
  household-days on a list); Jokar also honest-day flag rate (b). Macro over N1-N4 and pooled.
- **Intervals:** cluster bootstrap over the 56 source groups, 2,000 resamples, stream `revision.e3.inj4.boot`, percentile;
  per-family AP, macro AP, macro precision at 1 %; C1 - Jokar (update) macro AP paired. Wilson for proportions.
- **Rule for "ranked above chance" [our choice, stated now]:** a family counts as detected above chance by a detector if
  the lower 2.5 % bound of its AP interval exceeds the family's prevalence among scored households.
- **Balance:** annual (and July-December, January-June) bottom-up estimate against the true stolen energy of every
  thief (all four families reduce energy; truth = true - would-have-reported on attack-active days, from the sealed
  label table); feeder-day and DT-day bias, MAE, correlation; ideal meters alongside. Compared with Stage 5's +1.2 %
  (171.90 against 169.78 MWh) on the development draw.

**Seen-attack reference** (computed before opening, `results/revision/e3/rehearsal_dev.json`; the same code on the v2
development draw, h1-h6): circular update macro AP over h1-h6 0.504, C1 0.298 (C1 in sample on this draw). The code
reproduces the committed circular all-attack AP 0.695258… and the Stage 5 balance 171.897 MWh exactly
(`reproduction_checks.passed` = true).

**Expectations written before the results (from the plan, not tested as hypotheses):** C1 assumes a step change, so it
should be weak on N1 (gradual) and N3 (intermittent); the balance estimate should not depend on the attack form.

**Descriptive, pre-registered:** AP per parameter tercile within each family (N1 s_max and R; N2 c; N3 pi; N4 mean
alpha); AP by onset half (January-June against July-December); all four families as one target; Jokar static.

## 4. Order

1. Commit this file, the scoring code, the engine scripts and the rehearsal (tag `revision-e3-cp1`).
2. Engine steps (no labels): HES archive, Jokar, C1, balance.
3. `revision_e3_score.py open` once (it refuses if this file or the scoring code is not committed as is).
4. Report every family and every metric; anything added after opening is labelled "after results, descriptive".
