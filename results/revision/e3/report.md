# E3 technical report: theft families outside Jokar h1-h6 (injection 4)

For the authors. Not paper text. Addresses reviewer comments 1 (the detector does not generalise to unseen attacks) and
4 (synthetic attack models may not reflect real theft), as far as a simulation can. Plan:
`results/final/revision/paper_revision_plan.md` section 4 E3. Dataset v2 only; no v1 file was read.

Every number below is quoted with its file and JSON key. Abbreviations:

- `TR` = `results/revision/e3/test_results.json` (injection 4, labels opened once at 2026-12-28T06:44:35, record
  `results/layer3_v2/ntl_inj4/labels_opened.json`).
- `RD` = `results/revision/e3/rehearsal_dev.json` (the same scoring code on the v2 development draw, Jokar h1-h6
  thieves, written and committed before the opening).
- `HL` = `results/revision/e3/results.json` (headline values copied by key from TR and RD by
  `scripts/revision_e3_summarise.py`; nothing recomputed).
- `SC` = `results/revision/e3/static_ci_descriptive.json` (after results, descriptive: Jokar static bootstrap
  intervals, written after `TR`; see section 6).

Tables round to 3-4 decimals for display only; the files hold full precision. Values marked *derived* are simple
arithmetic on values in TR (stated how); they are not in any file.

## 1. What was done (in order, with commits)

| Step | What | Commit / file |
|---|---|---|
| 1 | New registry `src/data_source/theft_families.py` (N1-N4) and a copy of `assign_theft` that takes the kinds; Jokar `ATTACKS` and `evaluate.ENERGY_THEFT` untouched; injection 4 entries in `src/analytics/leakage.py` (injection 3 entries untouched) | `8fc3b1e` |
| 2 | Injection 4 drawn and sealed (`scripts/revision_e3_inject.py`): 497 thieves, streams `theft.pick/v2_inj4`, `theft.attack/v2_inj4`, `theft_reinjection.write` with the v2 cache and `sweep=False` | `results/layer3_v2/ntl_inj4/sealed.json` |
| 3 | Pre-registration, references, engine scripts, scoring code; scoring rehearsal on the development draw | `8ab2814`, tag `revision-e3-cp1` |
| 4 | Driver that runs the four engine steps in one heavy-queue slot | `00c2d3a` |
| 5 | Head-end archive of injection 4 (interrupted after 3 months at about 02:04, verified, resumed) | `02eb7fd`; `results/layer3_v2/ntl_inj4/hes_archive/archive.json` |
| 6 | Engine steps, no labels: Jokar circular fold (update and static), C1, balance (real and ideal meters) | `30097f5`, tag `revision-e3-engines`; `results/layer3_v2/ntl_inj4/jokar_run.json`, `c1_run.json`; `results/revision/e3/balance/balance_run.json` |
| 7 | Labels opened once (`scripts/revision_e3_score.py open`); `test_results.json` committed unedited | `5ac98e3` |
| 8 | This report and `results.json` | tag `revision-e3-cp2` |
| 9 | After an independent review: report rounding fixes; Jokar static intervals (after results, descriptive) | `scripts/revision_e3_static_ci.py`, `results/revision/e3/static_ci_descriptive.json`; tag `revision-e3-cp-repair` |

## 2. Design (frozen before the opening; full text in `results/revision/e3/preregistration.md`)

### 2.1 Families and sources

Sources are listed in `results/revision/e3/references.md` (R1-R6, with URL, access date and the clause used). No new
source was added after the pre-registration.

| Family | Form | Drawn per thief | Source of the form | Source of the range |
|---|---|---|---|---|
| N1 ramp | stolen share grows linearly per day from the onset to s_max over R days, then holds | s_max ~ U(0.2, 0.9); R ~ U{28..91} days | R3 (Bhattacharjee & Das, TDSC 2021, "Incremental Evolving Attack", p. 4) | s_max: 1 - Jokar h1 range (R1); R: [our choice] |
| N2 peak clipping | reported = min(x_t, c x daily max) | c ~ U(0.2, 0.8) | R2 (Zheng et al., TII 2019, Table I, FDI2, p. 3) | [our choice], borrowed from FDI1/FDI5 of R2 |
| N3 intermittent | each day after onset ON with probability pi; ON day = h1 day scaling alpha; OFF day true | pi ~ U(0.30, 0.50); alpha ~ U(0.1, 0.8) per ON day | R4 (Bhattacharjee et al., ACM TOPS 2021, On-Off attack, p. 9) | pi: plan [our choice]; alpha: R1 |
| N4 night-only | 22:00-06:00 reported alpha x, other hours true | alpha ~ U(0.1, 0.8) per day | R4 (On-Off on specific hours, p. 3) | window: plan [our choice]; alpha: R1 |

The search for a field-observed (not modelled) description of real theft with a time-of-day or day-share parameter
found no readable source (`references.md`, "Searched for and not found"). So every family's form comes from a published
attack model, not from field data. All ranges without a source are labelled [our choice] and were drawn per thief,
which makes them a sweep.

As the pre-registration states (section 1), N1 and N2 have day shapes that no Jokar attack produces. N3's attacked
days have exactly h1's day shape (only the temporal pattern is new). N4's attacked days resemble a milder fixed-window
h2/h3.

### 2.2 Injection 4

- 497 thieves of 5,824 households (v2 share); per family (`TR thieves_per_family`): N1 129, N2 126, N3 121, N4 121.
- True stolen energy per family, year (`TR balance.true_theft_per_attack_mwh.year`): N1 46.08, N2 16.94, N3 22.19,
  N4 16.52 MWh. Total 101.73 MWh (`TR balance.annual_mwh.year.true_theft_all_thieves_mwh`), against 169.78 MWh for the
  h1-h6 thieves of the development draw (`RD balance_dev.annual_mwh.year.true_theft_all_thieves_mwh`).

### 2.3 Detectors (nothing tuned on injection 4)

1. Stage 5 Jokar, `circular` fold (trained on all six Jokar attacks), test phase (fit January-June, score July-December),
   96 samples a day. Frozen parameters from `config/layer3_ntl_params_v2.yaml` (`results/layer3_v2/ntl_inj4/jokar_run.json`
   `params`): update C = 256, gamma = 2^-13, q = 0.541; static C = 4, gamma = 0.125, q = 0.918. 5,824 households,
   0 skipped (`jokar_run.json skipped_fewer_than_min_train_days`). Update is primary; static is the ablation.
2. Phase 4b C1 (`C1__t__whole`, `config/layer3_ntl_4b_frozen.yaml`) via `run_phase4b.engine_scores`
   (`results/layer3_v2/ntl_inj4/c1_run.json`). Its input SHA-256 equals the archive's `household_daily`
   (`c1_run.json input_sha256` = `archive.json household_daily.sha256`).
3. Balance engine (`ntl_engine.balance_estimates`): bottom-up at lambda_assumed = 0 and the neighbour-ratio offline
   estimate, on real and ideal meters (`results/revision/e3/balance/balance_run.json`).

Consumer data come from injection 4's head-end archive (`results/layer3_v2/ntl_inj4/hes_archive/archive.json`): 12
complete months, 2,131,584 rows, and equal to the engine-facing table (`check_against_direct_household_daily`:
`rows_only_one_side` 0, `max_abs_diff_kwh` 0.0).

### 2.4 Metrics (as pre-registered)

Per family k: target 1 = thief of k with onset on or before 31 Dec, 0 = honest, other families' thieves excluded.
- AP of the July-December household score.
- Precision at the 1 % monthly inspection budget (July-December; the unit is a household-month inspection).
- Distinct thieves found at 1 %.
- Honest-day rate (a) (honest household-days on a list); for Jokar also the honest-day flag rate (b).

Intervals: cluster bootstrap over the 56 source groups, 2,000 resamples, stream `revision.e3.inj4.boot`, percentile.

Above-chance rule [our choice, fixed before opening]: the lower 2.5 % AP bound exceeds the family's prevalence among
scored households.

## 3. Results

### 3.1 Per family

Prevalence (the chance level of AP) is `per_family.<k>.prevalence`: N1 0.0236, N2 0.0231, N3 0.0222, N4 0.0222.

**Jokar, circular fold, update (primary).** Keys under `TR detectors.jokar_update`; CI from
`ci95.per_family_average_precision.<k>`; budget values from `per_family.<k>.budget_1pct`.

| Family | AP | AP 95 % CI | Above chance (rule) | Precision at 1 % | Thieves found at 1 % (of positives) | Honest-day rate (a) |
|---|---|---|---|---|---|---|
| N1 ramp | 0.3927 | 0.2985-0.5164 | yes | 0.5815 (189/325) | 66 of 129 | 0.0043 |
| N2 clipping | 0.1549 | 0.0859-0.2645 | yes | 0.2215 (72/325) | 32 of 126 | 0.0079 |
| N3 intermittent | 0.0567 | 0.0428-0.1092 | yes | 0.0556 (18/324) | 15 of 121 | 0.0096 |
| N4 night-only | **0.0195** | 0.0157-0.0255 | **no** (point AP below prevalence 0.0222) | 0.0185 (6/324) | 4 of 121 | 0.0100 |

**Phase 4b C1.** Keys under `TR detectors.c1`.

| Family | AP | AP 95 % CI | Above chance (rule) | Precision at 1 % | Thieves found at 1 % | Honest-day rate (a) |
|---|---|---|---|---|---|---|
| N1 ramp | 0.4605 | 0.3598-0.6469 | yes | 0.5231 (170/325) | 47 of 129 | 0.0049 |
| N2 clipping | 0.0943 | 0.0659-0.1931 | yes | 0.0769 (25/325) | 9 of 126 | 0.0094 |
| N3 intermittent | 0.0545 | 0.0424-0.1056 | yes | 0.0185 (6/324) | 2 of 121 | 0.0100 |
| N4 night-only | 0.0407 | 0.0326-0.0971 | yes | 0.0432 (14/324) | 3 of 121 | 0.0097 |

**Jokar, circular fold, static (ablation).** Point values: keys under `TR detectors.jokar_static`. The committed
scoring code computed no interval for static (it passed `counts=None`), so the result of record has none. The interval
and the above-chance column below are **after results, descriptive**: added by `scripts/revision_e3_static_ci.py`
after `TR` was written, with the committed scoring functions unchanged and the same bootstrap draw (stream
`revision.e3.inj4.boot`). They are in `SC` = `results/revision/e3/static_ci_descriptive.json`; that script stops
unless its recomputed point values equal `TR` and its Jokar update macro AP interval equals the recorded one.

| Family | AP | AP 95 % CI (SC, descriptive) | Above chance (rule, SC, descriptive) | Precision at 1 % | Thieves found at 1 % | Honest-day rate (a) |
|---|---|---|---|---|---|---|
| N1 | 0.1936 | 0.1223-0.2945 | yes | 0.3938 (128/325) | 62 of 129 | 0.0062 |
| N2 | 0.1231 | 0.0606-0.2151 | yes | 0.1692 (55/325) | 33 of 126 | 0.0084 |
| N3 | 0.0346 | 0.0286-0.0509 | yes | 0.0432 (14/324) | 13 of 121 | 0.0097 |
| N4 | 0.0408 | 0.0288-0.0707 | yes | 0.0833 (27/324) | 20 of 121 | 0.0093 |

SC keys: `jokar_static.ci95.per_family_average_precision.<k>`, `jokar_static.above_chance_rule.<k>` (lower bound
against `TR detectors.jokar_static.per_family.<k>.prevalence`).

### 3.2 Macro, pooled, and the seen-attack reference

| Detector | Macro AP N1-N4 [95 % CI] | Macro precision at 1 % [95 % CI] | Pooled thieves found at 1 % (four family lists) | Seen-attack reference: macro AP h1-h6, development draw (RD) |
|---|---|---|---|---|
| Jokar update | 0.1560 [0.1268, 0.2095] | 0.2193 [0.1833, 0.2698] | 117 | 0.5045 |
| Jokar static | 0.0981 [0.0728, 0.1392]* | 0.1724 [0.1481, 0.2208]* | 128 | 0.3631 |
| C1 | 0.1625 [0.1362, 0.2472] | 0.1654 [0.1264, 0.3021] | 61 | 0.2978 |

Sources: `TR detectors.<d>.macro.average_precision`, `.ci95.macro_average_precision`, `.macro.precision_at_1pct`,
`.ci95.macro_precision_at_1pct`, `.pooled.thieves_found_at_1pct`; `RD detectors.<d>.macro.average_precision`.
\* Jokar static intervals: after results, descriptive, `SC jokar_static.ci95.macro_average_precision`,
`.macro_precision_at_1pct`. Paired static minus update macro AP: -0.0579 [-0.1104, -0.0196]
(`SC static_minus_update_macro_ap`, descriptive).

The RD reference is an upper bound, not a like-for-like baseline. The circular fold was trained on h1-h6, so h1-h6 are
seen attacks for it. C1 was selected on the development draw, so its RD value is in sample (`RD label`).

- **C1 - Jokar update, macro AP, paired:** +0.0065 [-0.0434, 0.0926] (`TR c1_minus_jokar_update_macro_ap`). The
  interval covers zero, so on N1-N4 the two detectors cannot be separated by macro AP.
- **All four families as one target (descriptive, pre-registered)** (`TR detectors.<d>.all_families_one_target`),
  prevalence 0.0853:
  - Jokar update: AP 0.2698; one 1 % list finds 87 distinct thieves at precision 0.6842.
  - C1: AP 0.2994; 56 thieves at precision 0.5877.
  - Jokar static: AP 0.2052; 79 thieves at precision 0.4415.
  - Comparison: on the development draw (h1-h6, seen) the same quantity for Jokar update is AP 0.6953
    (`RD detectors.jokar_update.all_families_one_target.average_precision`; this equals the committed Stage 5 circular
    reference, `RD reproduction_checks`).
- **Honest-day flag rate (b), Jokar:** update 0.2290 [Wilson 0.2282, 0.2298] (`TR detectors.jokar_update.honest_day_flag_rate_b`);
  static 0.5337 (`...jokar_static.honest_day_flag_rate_b.p`). On the development draw these were 0.2288 and 0.5335
  (`RD detectors.<d>.honest_day_flag_rate_b.p`). The honest households' flag rate does not change with the attack set,
  as expected: honest data are the same.
- **Pooled honest-day rate (a) at 1 %**, CI only: Jokar update [0.0074, 0.0083], C1 [0.0071, 0.0089]
  (`TR detectors.<d>.ci95.pooled_honest_day_rate_at_1pct`).

### 3.3 Balance (all four families reduce energy; truth = every thief's stolen energy)

Annual, from `TR balance.annual_mwh.<window>.<estimate>`; development draw from `RD balance_dev.annual_mwh...`.

| Window | True theft (MWh) | Bottom-up primary (MWh, error) | Ideal meters, bottom-up (MWh, error) | Development draw, bottom-up error |
|---|---|---|---|---|
| Year | 101.728 | 103.707, +1.978 MWh (+1.94 %) | 101.967, +0.239 MWh (+0.23 %) | +2.119 MWh (+1.25 %) of 169.778 |
| July-December | 78.119 | 78.934, +0.815 MWh (+1.04 %) | 77.976, -0.143 MWh (-0.18 %) | +0.958 MWh (+0.76 %) of 125.553 |
| January-June | 23.610 | 24.773, +1.163 MWh (+4.93 %) | 23.991, +0.381 MWh (+1.62 %) | +1.161 MWh (+2.62 %) of 44.225 |

Other estimates:
- The head-netted corrected estimate is within 0.014 MWh of bottom-up in every window (`...head_netted_corrected`).
- The un-netted C overstates by 227.99 MWh (+224 %) in the year (`...un_netted_C`), much as on the development draw
  (+227.79 MWh, `RD balance_dev.annual_mwh.year.un_netted_C.error_mwh`). C is not an estimate of theft; it is shown
  only for completeness.

Day level, July-December:
- **Feeder-day, bottom-up** (`TR balance.feeder_day.jul_dec_test.bottom_up_primary`): bias +4.43 kWh, MAE 9.10 kWh,
  correlation 0.969, mean truth 424.6 kWh. Development draw: bias +5.21, MAE 9.20, correlation 0.990, mean truth
  682.4 kWh (`RD balance_dev.feeder_day.jul_dec_test.bottom_up_primary`).
- **DT-day, lambda 0, all DT-days** (`TR balance.dt_day.jul_dec_test.netted_lambda_0.all_dt_days`, n = 2,392): bias
  +0.34 kWh, MAE 7.88 kWh, correlation 0.872, mean truth 32.7 kWh. Development draw: bias +0.40, MAE 7.89,
  correlation 0.945, mean truth 52.5 kWh.
- **DT-day, fully online DT-days** (n = 604): bias -0.31 kWh, MAE 6.65 kWh, correlation 0.892.

Reading:
- The absolute errors are almost the same as on the development draw: annual +1.98 against +2.12 MWh, January-June
  +1.163 against +1.161 MWh, DT-day MAE 7.88 against 7.89 kWh. The estimator's error does not depend on which attack
  form produced the deficit.
- The percentage error is larger (+1.94 % against +1.25 %) because the families steal less energy in total (101.7
  against 169.8 MWh).
- The day-level correlations are lower for the same reason: a smaller signal against the same absolute error.

The balance cannot be split by family: it measures the deficit per DT, and a DT can hold thieves of several families.
So the plan's "balance amount error per family" cannot be measured. The true energy per family is reported in
section 2.2.

### 3.4 Descriptive (pre-registered): AP per parameter tercile and by onset half

Each cell is the AP of one tercile (or half) of the family's positives against all 5,327 honest scored households.
- Honest count *derived*: `per_family.<k>.scored` - `positives`, the same for every family.
- Chance level *derived*: positives / (positives + 5,327). About 0.0075-0.0080 for a tercile and about 0.010-0.013
  for an onset half.

Source: `TR descriptive.<d>.by_parameter_tercile` and `.by_onset_half`. Each tercile has 40-43 positives, so these
values are noisy.

| Family, parameter (tercile ranges) | Jokar update T1 / T2 / T3 | C1 T1 / T2 / T3 | Jokar static T1 / T2 / T3 |
|---|---|---|---|
| N1 s_max (0.20-0.41 / 0.41-0.67 / 0.68-0.89) | 0.063 / 0.330 / 0.562 | 0.088 / 0.382 / 0.655 | 0.016 / 0.075 / 0.332 |
| N1 ramp days (28-49 / 50-69 / 70-91) | 0.361 / 0.265 / 0.341 | 0.454 / 0.427 / 0.246 | 0.200 / 0.094 / 0.131 |
| N2 clip fraction c (0.21-0.38 / 0.38-0.58 / 0.58-0.79) | 0.251 / 0.069 / 0.010 | 0.170 / 0.015 / 0.011 | 0.177 / 0.053 / 0.025 |
| N3 ON share pi (0.30-0.37 / 0.37-0.43 / 0.43-0.50) | 0.015 / 0.019 / 0.043 | 0.013 / 0.022 / 0.041 | 0.012 / 0.015 / 0.011 |
| N4 mean alpha (0.34-0.44 / 0.44-0.46 / 0.46-0.51) | 0.008 / 0.006 / 0.008 | 0.020 / 0.018 / 0.012 | 0.017 / 0.007 / 0.034 |

What the terciles show:
- For Jokar update and C1, more aggressive theft is found more often: larger final share for N1, lower clip level for
  N2, more ON days for N3. Jokar static follows this for N1 and N2 but not for N3 (0.012 / 0.015 / 0.011).
- **N2:** in the top tercile (c 0.58-0.79) both detectors are about at chance (0.010 and 0.011, against about 0.008).
  In the middle tercile Jokar update keeps 0.069 and C1 falls to 0.015.
- **N4:** the per-thief mean of a per-day alpha drawn from U(0.1, 0.8) spans only 0.34-0.51, so its terciles separate
  little. Jokar update's N4 terciles (0.006-0.008) are about at the chance level of about 0.0075.

| Family | Jokar update: onset Jan-Jun / Jul-Dec | C1: onset Jan-Jun / Jul-Dec | Jokar static: onset Jan-Jun / Jul-Dec |
|---|---|---|---|
| N1 (62 / 67 thieves) | 0.463 / 0.229 | 0.509 / 0.301 | 0.210 / 0.101 |
| N2 (60 / 66) | 0.157 / 0.085 | 0.070 / 0.067 | 0.091 / 0.108 |
| N3 (53 / 68) | 0.047 / 0.024 | 0.046 / 0.023 | 0.017 / 0.020 |
| N4 (61 / 60) | 0.009 / 0.012 | 0.025 / 0.020 | 0.012 / 0.039 |

## 4. Pre-registered expectations against the results

| Expectation (written before opening, from the plan) | Result |
|---|---|
| C1 assumes a step change, so it should be weak on N1 (gradual) | **Not borne out.** C1's best family is N1: AP 0.4605 [0.3598, 0.6469], 47 thieves found at 1 % (`TR detectors.c1.per_family.N1`). Possible reason, not tested: the ramp reaches its final share within 28-91 days and then holds, so over the July-December window most N1 thieves look like a level shift. C1's N1 AP is higher for onsets in January-June (0.509) than in July-December (0.301). |
| C1 should be weak on N3 (intermittent) | **Borne out.** AP 0.0545, precision at 1 % 0.0185, 2 of 121 thieves found (`TR detectors.c1.per_family.N3`). Above chance by the rule only narrowly (lower bound 0.0424 against prevalence 0.0222). |
| The balance estimate should not depend on the attack form | **Consistent.** Absolute annual error +1.98 MWh against +2.12 MWh on the h1-h6 draw; DT-day MAE 7.88 against 7.89 kWh (section 3.3). |

## 5. Negative and limiting results (stated plainly)

1. **Generalisation is weak.** Jokar update, trained on h1-h6, reaches macro AP 0.156 on N1-N4 against 0.504 on the
   seen h1-h6 attacks of the development draw. Macro precision at 1 % is 0.219 against 0.490
   (`RD detectors.jokar_update.macro.precision_at_1pct`). With all four families as one target, AP is 0.270 against
   0.695.
2. **Jokar update does not detect N4 (night-only).** AP 0.0195 is below the prevalence 0.0222 and its interval
   [0.0157, 0.0255] contains it. Precision at 1 % is 0.0185; 4 of 121 thieves were found in six months.
3. **N3 (intermittent) is barely detected by any detector.** The best AP is 0.0567 (Jokar update); at most 15 of 121
   thieves were found. N3's attacked days have exactly h1's shape (alpha scaling, R1), and Jokar update finds h1 at AP
   0.4645 on the development draw (`RD detectors.jokar_update.per_family.h1.average_precision`). So the loss comes
   from attacking only 30-50 % of days, not from a new day shape.
4. **N2 (peak clipping) is detected only when the clip is deep.** With c above about 0.58 both detectors are about at
   chance; C1 is already close to chance for c 0.38-0.58 (section 3.4).
5. **C1 is no better than Jokar on the new families.**
   - Macro AP difference +0.0065 [-0.0434, 0.0926].
   - C1 finds fewer distinct thieves (61 against 117 over the four family lists).
   - On N4, C1 passes the above-chance rule (lower bound 0.0326 > 0.0222) but finds only 3 thieves at 1 %.
6. **The static ablation is worse than update on macro AP (0.098 against 0.156)**, but static finds more distinct
   thieves at 1 % (128 against 117) and more N4 thieves (20 against 4). The budget lists rank households differently
   from the AP score, so the two metrics need not agree. After results, descriptive (`SC`): the paired difference
   static minus update is -0.0579 [-0.1104, -0.0196], and static passes the above-chance rule on all four families,
   including N4 (AP 0.0408, lower bound 0.0288 against prevalence 0.0222), where update fails.
7. **The balance is the only engine whose accuracy carries over unchanged** (section 3.3), and it gives a feeder/DT
   amount, not a list of thieves.

## 6. Deviations from the plan and process notes

- **Interruption and resume.** The heavy job `e3-engines` was killed at about 02:04 after building archive months
  2024-01 to 2024-03.
  - Before reuse, each completed month was checked: its SHA-256 matched `archive.json`, both part files loaded, and
    its document counts equalled the injection 3 archive's for the same month. No partial month was on disk.
  - The resumed job (heavy queue, 05:49-06:43, 3,202 s in total) built 2024-04 to 2024-12, then Jokar, C1 and the
    balance.
  - Nothing committed was redone or altered: the pre-registration, injection 4 and the scoring code are as committed
    in `8ab2814`.
- **Order.** The driver `scripts/revision_e3_run_engines.py` (`00c2d3a`) was committed after tag `revision-e3-cp1`
  but before any engine output or score existed. It runs the committed engine scripts and changes no design element.
  The engine run records were committed (`30097f5`) before the labels were opened.
- **Pre-opening mechanical check.** `by_parameter` and `by_onset_half` were not exercised by the rehearsal. Before the
  opening they were run once on the development draw, with h1-h6 relabelled as N1-N4 and synthetic parameter values,
  only to confirm they run. Nothing from that check is reported or saved, and no injection 4 file was read.
- **Not scoreable as planned.** Per-family balance amount error: see section 3.3.
- **Jokar static intervals added after results (descriptive).** The pre-registration lists bootstrap intervals for
  per-family AP, macro AP and macro precision at 1 % without naming detectors; the committed scoring code computed
  them for Jokar update and C1 only. After an independent review, `scripts/revision_e3_static_ci.py` computed them for
  static with the same functions and draw (`SC`). The labels were read again for this, `TR` was not changed, and no
  result of record changed. Static's intervals are descriptive, not pre-registered results.
- **Review corrections (report only).** Two display-rounding slips in the tercile table of section 3.4 were corrected
  (Jokar update N3 tercile 3: 0.043, was 0.044; Jokar static N3 tercile 1: 0.012, was 0.013), and the sentence below
  that table now names the detectors it holds for. No file value changed.
- **Pooled thieves found** sums the four per-family lists (each list ranks one family's positives against honest
  households). The single list over all families is under `all_families_one_target`.
- **Kept from the interrupted session after review:** `results/revision/e3/progress.json` (written by the archive
  script) and `scripts/revision_e3_summarise.py`, which copies by key. This report replaces the interrupted draft.

## 7. Limitations that remain

- The families are still synthetic and author-parameterised. Each form comes from a published attack model (R2-R4),
  not from observed field theft; no readable source giving real theft's time-of-day or day-share pattern was found.
  The ranges without a source are [our choice] (drawn per thief).
- Same 56 source groups, same feeder, same year as Stage 5; one draw of 497 thieves (121-129 per family). The
  intervals cover the household sampling over source groups, not a re-draw of the injection.
- N3 and N4 test new temporal patterns, not new day shapes (pre-registration section 1).
- Only the circular fold (trained on all six Jokar attacks) was run, as the plan specified. The leave-one-attack-out
  folds were not run on injection 4.
- R6 (Altamimi et al., Energy 2025) was read at abstract level only; it is context, not evidence.

## 8. Reproduction

```
python scripts/revision_e3_inject.py                       # drawn once (refuses if injection 4 exists)
python scripts/revision_heavy.py --label e3-engines -- python scripts/revision_e3_run_engines.py
python scripts/revision_e3_score.py rehearse               # development draw, before opening
python scripts/revision_e3_score.py open                   # once (refuses if labels_opened.json exists)
python scripts/revision_e3_summarise.py                    # results.json
python scripts/revision_e3_static_ci.py                    # after results, descriptive: static intervals (SC)
```

Tests: `tests/revision/test_e3_families.py` (families, draw rules, sealing, rehearsal reproduction).
