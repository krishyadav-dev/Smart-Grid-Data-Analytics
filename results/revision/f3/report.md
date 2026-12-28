# F3 technical report: theft detection on unseen attack forms (injection 5)

For the authors. Not paper text. Package F3 of `results/final/revision/revision_fix_plan.md` (shortcomings S9, S10,
S11; reviewer comments 1 and 4). Dataset v2 only; no v1 file was read.

**Status (decision D7):** everything here is an **extension designed after E3's results were seen**, tested once on a
fresh sealed injection 5. E3's results (`results/revision/e3/report.md`) remain the results of record.

Abbreviations for sources (every number below is quoted with its file and key):

- `TR` = `results/revision/f3/test_results.json` (injection 5, scored once; opening record
  `results/layer3_v2/ntl_inj5/labels_opened.json`, completion record `results/revision/f3/scored_once.json`).
- `DD` = `results/revision/f3/dev/design_dev.json` (development: injection 4 and the v2 development draw).
- `LO` = `results/revision/f3/dev/lofo_inj4.json` (leave-one-family-out on injection 4, descriptive).
- `RH` = `results/revision/f3/rehearsal_inj4.json` (scoring code on injection 4: E3 reproduction and development
  values with intervals).
- `SG` = `results/revision/f3/stress_g11.json` (G11 stress test, development data).
- `S2` = `results/revision/f3/stress_g11_shape.json` (second G11 stress test, development data; added after the
  sealed results in response to the review, descriptive; section 8, item 7a).
- `RC` = `results/revision/f3/resume_check.json` (identity check after the interrupted engine run).
- `SJ` = `results/layer3_v2/ntl_inj5/sealed.json` (draw record); `AJ` = `results/layer3_v2/ntl_inj5/hes_archive/archive.json`.
- `HL` = `results/revision/f3/results.json` (headline values copied by key by `scripts/revision_f3_summarise.py`).

Tables round for display; the files hold full precision.

## 1. What was done (in order, with commits)

| Step | What | Commit / file |
|---|---|---|
| 1 | F3 scores (`src/revision/theft_general.py`), detector wrappers and fusions (`scripts/revision_f3_common.py`), development record (`scripts/revision_f3_dev.py`: scores, design grid, LOFO), scoring code with an E3 reproduction rehearsal (`scripts/revision_f3_score.py`), injection 5 registry (`src/data_source/theft_families_f3.py`), engine driver (`scripts/revision_f3_engines.py`), leakage entries `INJ5_*`, tests; pre-registration and references | `5930548`, tag `revision-f3-cp1` |
| 2 | Stress-test script (G11), committed after the tag but before injection 5 existed; run on development data through the heavy queue (184 s) | `a4599cb`, `8eb5c66`; `SG` |
| 3 | Heavy job `f3-inj5` (`revision_f3_engines.py all`, start 15:43:44): injection 5 drawn (`SJ drawn` = 2026-12-28T15:44:33, `SJ preregistration_commit` = `5930548`); head-end archive 2024-01 to 2024-10; **killed at about 16:20 during 2024-11** (section 2) | `SJ`, `AJ months` |
| 4 | Identity check (no label read), then the same driver resumed in one heavy job `f3-inj5-resume` (3515 s): archive 2024-11 and 2024-12, Jokar update and static, C1, the three F3 scores | `63c8c13` (`RC`, `SJ`), `2e3ebea` (engine records) |
| 5 | Labels opened once (`revision_f3_score.py open`, heavy job `f3-open`); `TR` committed unedited | `labels_opened.json`, `scored_once.json` |
| 6 | This report and `HL` | tag `revision-f3-cp2` |
| 7 | Review repair (after the sealed results; no sealed set re-scored): second stress test on development data (`scripts/revision_f3_stress_shape.py`, heavy job `f3-stress-shape`, 378 s); report tables regenerated with single rounding (`scripts/revision_f3_tables.py`); wrong statements corrected (section 9a) | tag `revision-f3-cp-repair`; `S2` |

## 2. Interruption of the engine run and the identity check

The builder agent that started step 3 lost its API connection at about 16:20 IST; the queue log
(`.git/revision_heavy.log`, line of 2026-12-28T16:22:16) records "killed: builder agents lost API connection ... f3-inj5
(e3) ... also gone". At that point injection 5 had been drawn and sealed, the archive held 2024-01 to 2024-10, and no
Jokar, C1 or F3 score had been computed; no label had been opened (no `labels_opened.json`). The draw was **not**
repeated.

Why a resumed run neither redraws nor reuses a half-written month (from the code):

- `revision_f3_engines.py all` skips every step whose output exists; the `inject` output is `SJ`, which existed.
  `cmd_inject` itself also stops if `results/year_2024_v2_inj5` or `SJ` exists.
- `revision_e3_hes_archive.build` skips a month only if `AJ months.<m>` is marked complete **and** both
  `ami/ami_<m>.parquet` and `daily_parts/daily_<m>.parquet` exist. A month's files are written only after the whole
  month has run, so the killed month 2024-11 left no file (checked: `RC archive_months.files_of_unfinished_months` = []);
  nothing had to be deleted.

Identity check (`scripts/revision_f3_resume.py`, run in the resumed heavy job before the driver; `RC`):

| Check | Result | Key |
|---|---|---|
| All files of `results/year_2024_v2_inj5` (engine files and the five sealed label files) have the SHA-256 recorded at the draw; none added or missing | 18 of 18 equal | `RC draw_files` (`passed` = true) |
| Ten finished archive months: file hash = `AJ sha256_ami` = the AMI export hash recorded at the draw | all ten equal | `RC archive_months.months.<m>.passed` |
| 2024-01 re-derived from scratch (same code, cache, roster and run-name prefix, into a folder outside the repository) | `sha256_ami` 3cc84296... equal to the recorded value (200 s) | `RC rederived_month` (`passed` = true) |

After the resumed run, all twelve months of `AJ months.<m>.sha256_ami` equal the export hashes of `SJ sha256.ami/ami_<m>.parquet`
(checked after the run; 2024-11 = 0f109b13..., 2024-12 = b2875307...), and the archive's daily file equals the draw's
engine-facing daily file (`AJ check_against_direct_household_daily`: 0 rows on one side only, same offline days,
max abs diff 0.0 kWh). The injected draw scored is therefore the one sealed in `SJ`, and the head-end path is
bit-reproducible. One cosmetic note: during the interrupted run `AJ source` still carried the injection 4 text of the
copied E3 archive script; the driver overwrote it after the archive finished (`AJ source` now names injection 5).

## 3. Development work (G7; injection 4 and the v2 development draw only)

### 3.1 Leave-one-family-out on injection 4 (descriptive; task item 1)

Per-family AP of every detector on injection 4 (`LO per_family_ap_all_detectors.<d>.<k>`):

| Detector | N1 ramp | N2 clipping | N3 intermittent | N4 night-only |
|---|---|---|---|---|
| Jokar update | 0.393 | 0.155 | 0.057 | 0.019 |
| Jokar static | 0.194 | 0.123 | 0.035 | 0.041 |
| C1 | 0.460 | 0.094 | 0.055 | 0.041 |
| block (F3) | 0.026 | 0.084 | 0.021 | 0.578 |
| peak (F3) | 0.028 | 0.733 | 0.028 | 0.016 |
| frac (F3) | 0.471 | 0.062 | 0.192 | 0.035 |
| fuse3_mean | 0.426 | 0.132 | 0.073 | 0.029 |
| fuse6_max | 0.601 | 0.561 | 0.082 | 0.460 |

Two LOFO views (`LO selection_lofo.<k>`, `LO supervised_lofo.<k>`):

- **Selection LOFO** (pick the fusion with the best mean AP on three families, apply it to the fourth): held-out AP N1
  0.434, N2 0.561, N3 0.121, N4 0.460 (`selection_lofo.<k>.held_out_ap`), against Jokar update 0.393, 0.155, 0.057,
  0.019 (`.jokar_update_held_out_ap`). The rule never picks the single score that is best on the held-out family
  (`.best_single_or_fusion_on_held_out`: N2 peak, N3 frac, N4 block).
- **Supervised LOFO** (logistic stacking of the six scores trained with three families, tested on the fourth;
  `supervised_lofo.<k>.held_out_ap` vs `.jokar_update_ap_same_rows`): N1 0.511 vs 0.459, N2 0.055 vs 0.216,
  N3 0.104 vs 0.105. A learned weighting does **not** transfer to a family it has not seen (N2 drops below Jokar
  update; the stacker gives `peak` a negative weight when N2 is held out, `supervised_lofo.N2.coefficients.peak`
  = -1.94). This is why the pre-registration used a fixed, weight-free fusion.

### 3.2 Design choices (frozen in `results/revision/f3/preregistration.md` section 2)

- `block`: largest over six 4-h blocks of C1's step t on the day's block share against the DT peers (aimed at N4).
  Block-length grid, descriptive: N4 AP 0.614 / 0.557 / 0.578 / 0.566 for 2 / 3 / 4 / 6 h
  (`DD block_hours_grid`); 4 h was fixed before the grid.
- `peak`: step t on the day's peak-to-mean ratio against the peers (aimed at N2).
- `frac`: change in the asymmetry of anomalously low vs high days (tau 0.5, last 46 days vs earlier), chosen by the
  written rule "largest N3 AP on injection 4" (`DD frac_selection.chosen`; N3 AP 0.192, `DD frac_selection.inj4.N3`;
  runner-up within noise, see the pre-registration).
- Primary detector `fuse6_max` (largest member rank over Jokar update, Jokar static, C1, block, peak, frac), chosen by
  the written rule "largest mean of the two development macro APs" (`DD fusion_selection.mean_macro_ap`: fuse6_max
  0.621, fuse_new3_max 0.557, fuse3_mean 0.329, fuse6_mean 0.326). The plan's mean-rank fusion `fuse3_mean` is
  reported beside it.

Development values with intervals (injection 4, N1-N4; `RH inj4_development.detectors.<d>.family_sets.all_six`):

| Detector | Macro AP [95 % CI] | Macro precision at 1 % | Pooled thieves found at 1 % |
|---|---|---|---|
| fuse6_max | 0.426 [0.363, 0.517] | 0.460 | 183 |
| fuse3_mean | 0.165 [0.128, 0.317] | 0.195 | 113 |
| Jokar update | 0.156 [0.127, 0.209] | 0.219 | 117 |
| Jokar static | 0.098 [0.073, 0.138] | 0.172 | 128 |
| C1 | 0.162 [0.135, 0.242] | 0.165 | 61 |

The scoring code reproduces E3's committed Jokar update and C1 numbers on injection 4 exactly
(`RH reproduction_of_e3.passed` = true). On the development draw (h1-h6), Jokar was trained on h1-h6 and C1 was
selected there, so those values are in sample (`DD note_in_sample`).

## 4. Injection 5 (the sealed test)

Drawn once, after the tag: `SJ preregistration_commit` = `5930548`, streams `theft.pick/v2_inj5`,
`theft.attack/v2_inj5` (`SJ streams`; never used before: the earlier draws used no tag, `inj2`, `v2`, `v2_inj3`,
`v2_inj4`, `revision_f3_engines.USED_STREAM_TAGS`), 497 thieves among 5,824 households (`SJ thieves_total`,
`SJ households`; v2 share `SJ theft_prevalence_p` = 0.0853), population hash-checked against dataset v2 (`SJ code`:
"population check: simulation_v2.check_reproduction equal"). Kind uniform over N1-N6; onset uniform over 2024.

Families and mapping (sources in `results/revision/f3/references.md`):

| Family | Form | Drawn per thief | Source | Duplicates h1-h6 or N1-N4? |
|---|---|---|---|---|
| N1-N4 | E3's forms and ranges | fresh draws on the injection 5 streams | E3 | in-family check (same forms) |
| N5 offset | reported = max(x - gamma, 0), gamma constant per thief | gamma = g x the thief's mean true value over the attacked days, g ~ U(0.2, 0.8) [our choice of range] | Zheng et al. 2019, Table I FDI3 | no: no h or N form subtracts a constant (h1/N3/N4 scale, h2 zeroes a window, h3 scales per hour, h4/h5 use the day mean, h6 reverses, N1 ramps a scale, N2 caps) |
| N6 peak-to-off-peak shift | share s of the 18:00-22:00 energy removed and added evenly over 22:00-06:00, same day; energy unchanged | s ~ U(0.2, 0.9) [our choice]; windows [our choice] | F-DETA (Krishna et al. 2016), Attack Class 3A | no: h5 flattens the whole day, h6 reverses it; N1-N4 reduce energy |

Considered and not added: Bhattacharjee-Das deductive mode (same class as N5), camouflage and F-DETA 1B/2B/3B (need
honest neighbours over-reported; not drawable as a thief family in this data model), F-DETA 1A/2A (scaling class),
4B (needs automated demand response and real-time pricing).

Note on design awareness (reasoning, not a measured result): N5 removes a constant, so the low-load hours (night) lose
the largest share of their energy and can reach zero; the `block` score, which looks for a drop in any 4-h block's
share, was designed for N4 and may also respond to N5. N6 moves energy from the 18-22 h block into the night, which
`block` and `peak` can also see. The new forms were not used in any design choice, but they are not orthogonal to
what the new scores measure.

## 5. Pre-registered criteria (G9; `results/revision/f3/preregistration.md` section 4)

| Id | Criterion (fuse6_max = primary) | Pass if |
|---|---|---|
| **H1** | macro AP over N1-N6, fuse6_max - Jokar update | lower 95 % bound > 0 |
| H2 | the same against C1 and against Jokar static | both lower bounds > 0 |
| **H3** | macro AP over the new forms N5-N6, fuse6_max - Jokar update | lower bound > 0 |
| H4 | AP on each of N2, N3, N4, fuse6_max - Jokar update | lower bound > 0, each reported |
| H5 | fuse6_max above chance on every family N1-N6 | all six |
| H6 | macro precision at 1 % over N1-N6, fuse6_max - Jokar update | lower bound > 0 |
| H7 | fuse6_max macro AP over the re-drawn N1-N4 | upper 95 % bound >= 0.4257 (injection 4 development value) |

Verdict: pass = H1 and H3 pass; partial = H1 passes and H3 fails; fail = H1 fails.

## 6. Sealed test results (injection 5, scored once)

Opening: `results/layer3_v2/ntl_inj5/labels_opened.json` (`opened_at` 2026-12-28T19:46:33, `preregistration_commit`
5930548, `head_commit` 2e3ebea, input hashes of the Jokar, C1 and F3 score files, the draw record and the archive
daily file); completion `results/revision/f3/scored_once.json`. Heavy job `f3-open`, 416 s. `TR` committed unedited
in `741ded6`.

Thieves per family (`TR thieves_per_family`): N1 82, N2 91, N3 85, N4 80, N5 75, N6 84 (497 in all). Intervals:
cluster bootstrap over the 56 source groups, 2,000 resamples, stream `revision.f3.inj5.boot`, percentile; detectors
paired on the same resample (`TR interval`).

### 6.1 Per-family AP [95 % CI]; * = above chance by the rule (lower bound > prevalence)

Keys: `TR detectors.<d>.per_family.<k>.average_precision`, `.ap_ci95`, `.above_chance_rule`, `.prevalence`.

| Detector | N1 ramp | N2 clipping | N3 intermittent | N4 night-only | N5 offset (new) | N6 peak shift (new) |
|---|---|---|---|---|---|---|
| **fuse6_max** (primary) | 0.616 [0.521, 0.733] * | 0.535 [0.438, 0.657] * | 0.072 [0.042, 0.131] * | 0.324 [0.212, 0.519] * | 0.581 [0.486, 0.712] * | 0.360 [0.265, 0.466] * |
| fuse3_mean (plan's fusion) | 0.440 [0.325, 0.690] * | 0.064 [0.031, 0.162] * | 0.068 [0.048, 0.287] * | 0.022 [0.018, 0.066] * | 0.243 [0.133, 0.573] * | 0.057 [0.033, 0.200] * |
| block | 0.016 [0.013, 0.020] | 0.021 [0.016, 0.057] | 0.016 [0.013, 0.021] | 0.558 [0.455, 0.709] * | 0.319 [0.192, 0.516] * | 0.352 [0.250, 0.507] * |
| peak | 0.016 [0.014, 0.039] | 0.616 [0.519, 0.797] * | 0.019 [0.014, 0.038] | 0.011 [0.009, 0.014] | 0.009 [0.007, 0.012] | 0.022 [0.016, 0.055] * |
| frac | 0.483 [0.380, 0.599] * | 0.063 [0.023, 0.124] * | 0.114 [0.071, 0.220] * | 0.026 [0.020, 0.044] * | 0.522 [0.385, 0.654] * | 0.018 [0.014, 0.026] |
| Jokar update (frozen) | 0.379 [0.287, 0.538] * | 0.086 [0.041, 0.200] * | 0.071 [0.048, 0.129] * | **0.013** [0.011, 0.017] | 0.044 [0.025, 0.145] * | 0.162 [0.102, 0.280] * |
| Jokar static (frozen) | 0.250 [0.162, 0.366] * | 0.027 [0.017, 0.060] * | 0.036 [0.028, 0.057] * | 0.034 [0.017, 0.067] * | 0.280 [0.197, 0.402] * | 0.105 [0.051, 0.197] * |
| C1 (frozen) | 0.492 [0.375, 0.701] * | 0.053 [0.039, 0.123] * | 0.027 [0.023, 0.058] * | 0.034 [0.028, 0.084] * | 0.279 [0.168, 0.501] * | **0.016** [0.013, 0.022] |
| prevalence (chance) | 0.0152 | 0.0168 | 0.0157 | 0.0148 | 0.0139 | 0.0155 |

Thieves found at the 1 % monthly budget / precision at 1 % / honest-day rate (a), per family
(`TR detectors.<d>.per_family.<k>.budget_1pct.thieves_found`, `.precision`, `.honest_day_rate`):

| Detector | N1 | N2 | N3 | N4 | N5 | N6 |
|---|---|---|---|---|---|---|
| fuse6_max | 52 / 0.568 / 0.0044 | 47 / 0.549 / 0.0046 | 13 / 0.049 / 0.0096 | 31 / 0.299 / 0.0071 | 45 / 0.333 / 0.0068 | 33 / 0.284 / 0.0073 |
| fuse3_mean | 52 / 0.451 / 0.0056 | 18 / 0.099 / 0.0092 | 9 / 0.052 / 0.0096 | 6 / 0.031 / 0.0099 | 33 / 0.216 / 0.0080 | 12 / 0.080 / 0.0094 |
| block | 1 / 0.019 / 0.0099 | 3 / 0.040 / 0.0097 | 1 / 0.019 / 0.0099 | 37 / 0.438 / 0.0057 | 21 / 0.179 / 0.0083 | 28 / 0.265 / 0.0074 |
| peak | 3 / 0.025 / 0.0099 | 52 / 0.654 / 0.0035 | 3 / 0.019 / 0.0100 | 0 / 0.000 / 0.0101 | 1 / 0.003 / 0.0101 | 7 / 0.028 / 0.0099 |
| frac | 44 / 0.370 / 0.0064 | 12 / 0.043 / 0.0097 | 18 / 0.083 / 0.0093 | 4 / 0.022 / 0.0099 | 39 / 0.269 / 0.0074 | 5 / 0.028 / 0.0099 |
| Jokar update | 49 / 0.481 / 0.0053 | 24 / 0.136 / 0.0088 | 14 / 0.049 / 0.0097 | 4 / 0.012 / 0.0100 | 23 / 0.136 / 0.0088 | 28 / 0.204 / 0.0081 |
| Jokar static | 53 / 0.340 / 0.0067 | 13 / 0.062 / 0.0095 | 10 / 0.037 / 0.0098 | 10 / 0.043 / 0.0097 | 45 / 0.256 / 0.0075 | 28 / 0.160 / 0.0085 |
| C1 | 34 / 0.420 / 0.0059 | 5 / 0.031 / 0.0098 | 1 / 0.012 / 0.0100 | 2 / 0.025 / 0.0099 | 19 / 0.145 / 0.0087 | 1 / 0.012 / 0.0100 |

Jokar honest-day flag rate (b) (`TR detectors.<d>.honest_day_flag_rate_b.p`): update 0.2280, static 0.5337 (E3 on
injection 4, `results/revision/e3/test_results.json` same keys: 0.2290 and 0.5337). The rates are close, but the
honest sets are **not** the same: injection 5 drew its thieves again, so a different set of households is honest
and the scored honest days differ (`.n` 973,304 here vs 973,291 in E3; update `.k` 221,913 vs 222,891). (Corrected
after the review; the first version of this report said the honest households were the same.)

### 6.2 Macro values over the three family sets

Keys: `TR detectors.<d>.family_sets.<set>.macro_average_precision`, `.macro_average_precision_ci95`,
`.macro_precision_at_1pct`, `.macro_precision_at_1pct_ci95`, `.pooled_thieves_found_at_1pct`.

| Detector | Macro AP N1-N6 | Macro P@1 % N1-N6 | Thieves found N1-N6 | Macro AP re-drawn N1-N4 | Macro AP new N5-N6 | Thieves found N5-N6 |
|---|---|---|---|---|---|---|
| **fuse6_max** | **0.415** [0.371, 0.497] | 0.347 [0.298, 0.412] | 221 | 0.387 [0.339, 0.475] | 0.470 [0.406, 0.562] | 78 |
| fuse3_mean | 0.149 [0.114, 0.308] | 0.155 [0.131, 0.231] | 130 | 0.149 [0.115, 0.288] | 0.150 [0.091, 0.368] | 45 |
| block | 0.214 [0.178, 0.285] | 0.160 [0.123, 0.236] | 91 | 0.153 [0.127, 0.194] | 0.336 [0.254, 0.489] | 49 |
| peak | 0.115 [0.099, 0.149] | 0.121 [0.094, 0.155] | 66 | 0.165 [0.142, 0.214] | 0.015 [0.013, 0.032] | 8 |
| frac | 0.204 [0.172, 0.255] | 0.136 [0.114, 0.186] | 122 | 0.171 [0.138, 0.227] | 0.270 [0.201, 0.337] | 44 |
| Jokar update | 0.126 [0.107, 0.198] | 0.170 [0.139, 0.208] | 142 | 0.137 [0.114, 0.204] | 0.103 [0.077, 0.201] | 51 |
| Jokar static | 0.122 [0.100, 0.166] | 0.150 [0.129, 0.198] | 159 | 0.087 [0.066, 0.123] | 0.193 [0.141, 0.280] | 73 |
| C1 | 0.150 [0.121, 0.231] | 0.108 [0.083, 0.191] | 62 | 0.152 [0.123, 0.227] | 0.148 [0.092, 0.259] | 20 |

All six families as one target (pre-registered, descriptive; `TR detectors.<d>.all_families_one_target.average_precision`,
prevalence 0.0853): fuse6_max 0.595, frac 0.343, block 0.339, fuse3_mean 0.329, C1 0.286, Jokar update 0.277, Jokar
static 0.249, peak 0.208.

### 6.3 Paired differences, F3 detector minus frozen detector (same resample)

Keys: `TR paired_differences.<a>_minus_<b>.family_sets.<set>.macro_ap` (`point`, `ci95`),
`.family_sets.all_six.macro_precision_at_1pct`, `.family_sets.all_six.pooled_thieves_found_difference`.

| Pair | Macro AP N1-N6 | Macro AP N1-N4 | Macro AP N5-N6 | Macro P@1 % N1-N6 | Thieves found N1-N6 |
|---|---|---|---|---|---|
| fuse6_max - Jokar update | **+0.289 [0.224, 0.351]** | +0.250 [0.188, 0.321] | **+0.367 [0.274, 0.434]** | +0.177 [0.136, 0.225] | +79 |
| fuse6_max - Jokar static | +0.293 [0.245, 0.360] | +0.300 [0.247, 0.379] | +0.278 [0.193, 0.361] | +0.198 [0.143, 0.248] | +62 |
| fuse6_max - C1 | +0.264 [0.214, 0.301] | +0.235 [0.182, 0.285] | +0.323 [0.240, 0.386] | +0.240 [0.172, 0.274] | +159 |
| fuse3_mean - Jokar update | +0.023 [-0.043, 0.166] | +0.011 [-0.047, 0.132] | +0.047 [-0.048, 0.236] | -0.015 [-0.040, 0.050] | -12 |
| fuse3_mean - Jokar static | +0.027 [-0.022, 0.183] | +0.062 [0.029, 0.197] | -0.043 [-0.138, 0.178] | +0.005 [-0.033, 0.072] | -29 |
| fuse3_mean - C1 | -0.001 [-0.073, 0.143] | -0.003 [-0.066, 0.117] | +0.002 [-0.099, 0.202] | +0.047 [-0.014, 0.105] | +68 |
| block - Jokar update | +0.088 [0.010, 0.158] | +0.016 [-0.054, 0.065] | +0.232 [0.117, 0.376] | -0.010 [-0.061, 0.066] | -51 |
| peak - Jokar update | -0.010 [-0.078, 0.020] | +0.028 [-0.033, 0.069] | -0.088 [-0.186, -0.056] | -0.048 [-0.092, -0.008] | -76 |
| frac - Jokar update | +0.078 [0.009, 0.120] | +0.034 [-0.033, 0.083] | +0.167 [0.067, 0.229] | -0.034 [-0.058, 0.010] | -20 |

The single scores against Jokar static and C1 are in `TR paired_differences.{block,peak,frac}_minus_{jokar_static,c1}`.
Per-family AP, fuse6_max - Jokar update (`TR paired_differences.fuse6_max_minus_jokar_update.per_family_ap.<k>`):
N1 +0.237 [0.107, 0.335], N2 +0.449 [0.331, 0.552], N3 +0.001 [-0.057, 0.034], N4 +0.312 [0.199, 0.506],
N5 +0.537 [0.428, 0.640], N6 +0.198 [0.071, 0.284].

### 6.4 Descriptive (pre-registered): AP per parameter tercile (`TR descriptive_by_parameter_tercile.<d>.<k>.<param>.tercile_<t>.average_precision`)

Each tercile's positives against all honest households; ~25-31 positives per tercile, so these are coarse.

| Family, parameter (tercile ranges) | fuse6_max | Jokar update | Jokar static | C1 |
|---|---|---|---|---|
| N1 s_max (0.20-0.46 / 0.47-0.71 / 0.72-0.90) | 0.099 / 0.668 / 0.872 | 0.035 / 0.321 / 0.566 | 0.051 / 0.171 / 0.370 | 0.035 / 0.594 / 0.612 |
| N2 clip fraction c (0.20-0.41 / 0.41-0.56 / 0.56-0.80; larger c = milder) | 0.867 / 0.363 / 0.114 | 0.150 / 0.015 / 0.009 | 0.024 / 0.012 / 0.007 | 0.094 / 0.008 / 0.008 |
| N3 ON share (0.30-0.34 / 0.35-0.40 / 0.41-0.50) | 0.013 / 0.015 / 0.102 | 0.014 / 0.014 / 0.099 | 0.012 / 0.012 / 0.020 | 0.007 / 0.010 / 0.016 |
| N4 mean alpha (0.39-0.44 / 0.44-0.46 / 0.46-0.56) | 0.199 / 0.236 / 0.227 | 0.005 / 0.004 / 0.005 | 0.045 / 0.009 / 0.009 | 0.019 / 0.008 / 0.014 |
| N5 offset fraction g (0.21-0.36 / 0.36-0.55 / 0.55-0.79) | 0.248 / 0.519 / 0.707 | 0.009 / 0.015 / 0.037 | 0.215 / 0.287 / 0.202 | 0.055 / 0.174 / 0.451 |
| N6 shift share s (0.20-0.41 / 0.42-0.66 / 0.67-0.90) | 0.084 / 0.368 / 0.488 | 0.082 / 0.155 / 0.116 | 0.009 / 0.116 / 0.093 | 0.005 / 0.006 / 0.006 |

## 7. Pre-registered criteria: pass / fail

Keys: `TR criteria.<id>.value`, `TR criteria.<id>.passed`, `TR criteria.verdict.value`.

| Id | Value | Result |
|---|---|---|
| **H1** fuse6_max - Jokar update, macro AP N1-N6 | +0.289 [0.224, 0.351] | **pass** |
| H2 vs C1; vs Jokar static | +0.264 [0.214, 0.301]; +0.293 [0.245, 0.360] | pass |
| **H3** fuse6_max - Jokar update, macro AP N5-N6 | +0.367 [0.274, 0.434] | **pass** |
| H4 N2; N3; N4 | +0.449 [0.331, 0.552]; **+0.001 [-0.057, 0.034]**; +0.312 [0.199, 0.506] | N2 pass, **N3 fail**, N4 pass (criterion as a whole: **fail**) |
| H5 above chance on N1-N6 | all six true | pass |
| H6 fuse6_max - Jokar update, macro precision at 1 % N1-N6 | +0.177 [0.136, 0.225] | pass |
| H7 fuse6_max macro AP re-drawn N1-N4, upper bound >= 0.4257 | 0.387 [0.339, 0.475] | pass (point value below the development value; see section 8, item 8) |

**Verdict (pre-registered rule): pass** (`TR criteria.verdict.value` = "pass"; `TR criteria.verdict.secondary_all_passed`
= false because H4 fails on N3).

## 8. Negative and limiting results (stated plainly)

1. **Intermittent theft (N3) is still not solved.** fuse6_max N3 AP 0.072 [0.042, 0.131] against Jokar update 0.071;
   the paired difference covers zero (H4 fails on N3). The `frac` score designed for N3 reaches 0.114 [0.071, 0.220]
   alone (`TR detectors.frac.per_family.N3`), lower than on injection 4 (0.192, `DD frac_selection.inj4.N3`), and the
   max fusion dilutes it (as anticipated in the pre-registration, section 2.3). By ON-share tercile, fuse6_max AP is 0.013
   and 0.015 for the two lower terciles (0.30-0.40 of days attacked) and 0.102 for the top one (0.41-0.50) (section
   6.4). The stress test (d) puts the `frac` breaking
   point at ON share 0.1 on development data (`SG sweeps.d_on_share.breaking_point`), but at the injection's ON shares
   of 0.30-0.50 its AP is already low.
2. **The plan's mean-rank fusion of the frozen detectors (fuse3_mean) gives nothing**: every paired macro AP interval
   against Jokar update and C1 covers zero (section 6.3). The gain comes from the three new scores, not from fusing
   the frozen ones.
3. **Jokar update stays below chance on night-only theft** (N4 AP 0.013, prevalence 0.0148, `above_chance_rule`
   false) on fresh draws, as in E3. **C1 is at chance on N6** (0.016 vs 0.0155): C1 looks at daily energy and N6
   keeps the daily energy unchanged. `frac` is also not above chance on N6.
4. **The gain is carried by scores that look for the families' shapes.** `block` finds N4 (0.558), `peak` finds N2
   (0.616), and both new forms are found mainly by `block` (N5 0.319, N6 0.352) and `frac` (N5 0.522). N5 and N6 were
   not used in the design, but both change the within-day shape in ways that the time-of-day `block` score measures
   (section 4, design note). The test shows generalisation to two further synthetic forms, not to theft in general.
5. **Weak attacks are missed by every detector.** The tercile table (6.4) shows fuse6_max AP 0.099 for the mildest N1
   tercile, 0.114 for the mildest N2 tercile, 0.084 for the smallest N6 shifts and 0.248 for the smallest N5 offsets.
6. **Max-rank fusion has no protection against one noisy member**: a household is listed if any member ranks it high.
   Its honest-day rate (a) at the 1 % budget is still at or below the frozen detectors' on every family (section 6.1),
   but this was not stress-tested against a member that degrades on honest data.
7. **Stress test (G11, development data, `SG`)**: breaking points (AP < 2 x prevalence) at night-window depth alpha 0.9
   (only 10 % removed; `SG sweeps.b_night_depth_alpha.breaking_point`), clip fraction 0.95
   (`SG sweeps.c_clip_fraction.breaking_point`) and ON share 0.1 (`SG sweeps.d_on_share.breaking_point`). Two sweeps did
   **not** reach a breaking point within the swept range: window position and length (a), where 2-h windows that do
   not align with the 4-h blocks fall to AP 0.113-0.296 but stay above 2 x prevalence (0.075; `SG
   sweeps.a_window_position_length.ap`), and day-to-day hourly shape noise up to lognormal sigma 0.8 (e), where AP did
   not fall (`SG sweeps.e_shape_noise_sigma.ap`, 0.672 at sigma 0 to 0.729 at 0.8).
   **Correction (after the review):** the first version of this item said that in (e) the noise is shared with the DT
   peers so that the peer ratio cancels it, and that noise hitting one household but not its peers was not swept.
   Both statements were wrong. `scripts/revision_f3_stress.py` draws the noise independently for every
   household-day-hour (`H * r.lognormal(0, sigma, size=H.shape)`), so the one-household case *was* swept. (e) cannot
   break the scores for a different reason: the noise is stationary in time, and `block` and `peak` are step scans
   (largest Welch t of a downward mean shift), which a stationary disturbance does not produce. What (e) left untested
   is a **lasting** change in an honest household's daily shape (a new or retired appliance, a changed routine), which
   is exactly what a step scan on shape flags. That case and the short windows missing from (a) are covered by the
   second stress test, item 7a.
7a. **Second stress test (G11, development data, `S2` = `results/revision/f3/stress_g11_shape.json`; added after the
   sealed results in response to the review, descriptive; it changes no design element and no sealed result).**
   Same draw, same 200 synthetic thieves and onsets as `SG` (stream `revision.f3.g11`); benign changers are honest
   households drawn from the new stream `revision.f3.g11.shape` (one random order, so a larger share contains every
   smaller one; 5,127 candidates, `S2 honest_candidates_for_benign_change`). They stay negatives. Each gets its own
   onset (uniform over days 0-300) and windows. 2 x prevalence = 0.075 (`S2 prevalence` = 0.0375). The schedule-shift
   model, the 4-h windows, q = 0.2, delta = 0.5, cap 0.6 and the attack clip 0.6 are [our choice]
   (`S2 assumptions_our_choice`); no source gives the rate or size of lasting shape changes in Indian households.

   - **(a2) short and block-straddling attack windows, `block`** (`S2 sweeps.a2_short_and_straddling_windows.ap`,
     key `<start>+<length>h`): **breaks.** 1-h windows: 0.079 (1+1h), 0.047, 0.045, 0.044, 0.045, 0.059 (5, 9, 13,
     17, 21 h); five of six are below 0.075. 2-h windows with 1 h on each side of a block edge: 0.071, 0.051, 0.043,
     0.041, 0.057, 0.078 (start 3, 7, 11, 15, 19, 23 h); five of six below. 3-h windows across an edge: 0.085-0.253,
     none below. Together with `SG` (a), the breaking point in window length is between 2 h and 3 h when the window
     straddles a block edge, and between 1 h and 2 h when it lies inside one block (`SG` 2-h cells 0.113-0.296).
   - **(f) benign schedule shift, share delta of a 4-h window's energy moved to another 4-h window, q = 0.2 of the
     honest households (1,025), attack = (b)'s night window at alpha ~ U(0.1, 0.8), `block`**
     (`S2 sweeps.f_shift_delta_at_q0.2.runs.<delta>`):

     | delta | 0 | 0.1 | 0.2 | 0.3 | 0.5 | 0.7 | 0.9 |
     |---|---|---|---|---|---|---|---|
     | AP (`.ap`) | 0.673 | 0.667 | 0.592 | 0.402 | 0.145 | 0.095 | 0.080 |
     | share of changers above the honest 99th percentile (`.benign_above_p99`) | 0.01 | 0.01 | 0.04 | 0.13 | 0.46 | 0.70 | 0.84 |

     The formal rule is not met (0.080 > 0.075 at delta 0.9; `breaking_point` null), but AP falls 8-fold, and from
     delta 0.5 on, the changers clear the honest 99th percentile about as often as the thieves (`.thieves_above_p99`
     0.56 at every delta) or more often. The score cannot tell a lasting benign shift from theft that has the same
     shape.
   - **(g) the same shift at delta 0.5, share q swept, `block`** (`S2 sweeps.g_shift_q_at_delta0.5.runs.<q>.ap`):
     q 0.01 (51 changers) 0.517, 0.02 0.448, 0.05 (256) 0.317, 0.1 0.220, 0.2 0.144, 0.4 (2,051) 0.086, 0.8 (4,102)
     0.048. **Breaking point q = 0.8** (`S2 sweeps.g_shift_q_at_delta0.5.breaking_point`). AP halves (0.673 to 0.317)
     when there are about 1.3 benign changers per thief (q 0.05).
   - **(h) benign lasting peak reduction, each day capped at c_b x its own maximum from the onset, q = 0.2, attack =
     clipping at c = 0.6, `peak`** (`S2 sweeps.h_peak_cap_at_q0.2.runs.<c_b>`): c_b 1.0 (none) 0.656, 0.95 0.646, 0.9
     0.626, 0.8 0.534, 0.7 0.336, 0.6 0.164, 0.4 0.086; `breaking_point` null (0.086 > 0.075 at c_b 0.4); changers
     above the honest 99th percentile 0.51 at c_b 0.6 and 0.84 at 0.4 (thieves 0.52).
   - **(i) the same cap at c_b 0.6, q swept, `peak`** (`S2 sweeps.i_peak_q_at_cap0.6.runs.<q>.ap`): 0.528, 0.465, 0.336,
     0.239, 0.164, 0.095, 0.054 for q 0.01 ... 0.8. **Breaking point q = 0.8.**

   Reading: the step scans behind `block` and `peak` are robust to stationary noise but not to lasting honest shape
   changes. Their usefulness on real data depends on how many honest households change their daily shape for good
   within the scored window, relative to the number of thieves. That rate is unknown for this population, and the v2
   simulation's honest households were not examined for such changes. The sealed injection 5 result says nothing
   about it. The breaking rule (2 x prevalence) is lax: AP is already 4-5 times lower at delta 0.5, q 0.2.
   Sweeps (f) and (h) stop just above the rule at their largest magnitude; their formal breaking points lie beyond
   the swept range.
8. **In-family drop**: fuse6_max macro AP over the re-drawn N1-N4 is 0.387 against 0.426 on injection 4 (H7 passes
   because the interval reaches 0.475). The design was selected on injection 4; some of the development value was
   selection on that draw.

## 9. Deviations and process notes

- **Interruption** (section 2): the first engine run was killed mid-archive; it was resumed after an identity check,
  with no redraw. The identity check script (`scripts/revision_f3_resume.py`) was written after the interruption; it
  reads no label and only checks hashes and re-derives one month.
- **Scoring through the heavy queue**: `open` was run through the queue (416 s); the pre-registration's order did not
  require that.
- **The F3 stress script** (`a4599cb`) was committed after the cp1 tag but before injection 5 existed; it implements
  pre-registration section 5 as written and changes no design element.
- **After the opening**, only these were computed: `results.json` (copied by key by the committed summariser), this
  report, and, after the review, the second stress test `S2` on **development data only** (section 9a). No sealed
  label or score was read again and nothing was re-scored. The comparisons of sealed values with the development
  values in section 8 juxtapose two committed files; they are descriptive.
- **Task scope covered**: (1) LOFO on injection 4 (section 3.1); (2) design on development data with a fixed
  weight-free fusion (section 3.2); (3) injection 5 with N5 (Zheng FDI3), N6 (F-DETA class 3A) and re-drawn N1-N4
  (section 4); (4) one scoring with the E3 metrics and paired differences (sections 6-7). Not done: E3's energy
  balance and lambda sweep on injection 5 (the balance is not part of F3, pre-registration section 3), and the
  leave-one-attack-out Jokar folds (only the circular fold, as in E3).

## 9a. Review repair (after the sealed results; tag `revision-f3-cp-repair`)

An independent review found one major and three minor issues. None required re-scoring the opened injection 5; the
sealed result of record (`TR`, sha256 in `scored_once.json`) is unchanged.

- **Major: G11 on the shape-stability assumption had no breaking point, and the report explained sweep (e) wrongly.**
  Corrected in section 8, item 7, and a second stress test was run on development data (`S2`, item 7a;
  `scripts/revision_f3_stress_shape.py`, new stream `revision.f3.g11.shape`, heavy job `f3-stress-shape`, 378 s).
  It is labelled "after results, descriptive". It found breaking points for short and block-straddling windows and
  for the share of honest households with a lasting shape change (q = 0.8 for both `block` and `peak` at the fixed
  change size). It also showed that a lasting benign change of the same size as an attack is flagged as often as the
  attack. This is a new limitation (section 10). The design and the pre-registered verdict are unchanged.
- **Minor: double rounding.** Some table values had been rounded to 4 decimals and then to 3, so a few cells were
  0.001 too high. All tables in sections 3.2 and 6 are now printed once from the full-precision files by
  `scripts/revision_f3_tables.py`, and every row was checked against that output. Cells changed: development C1
  0.163 -> 0.162, fuse3_mean P@1 0.196 -> 0.195; 6.2 fuse6_max N1-N4 upper 0.476 -> 0.475 (now equal to section 7),
  fuse3_mean N1-N4 lower 0.116 -> 0.115, block N1-N6 upper 0.286 -> 0.285 and N1-N4 upper 0.195 -> 0.194, peak N1-N6
  lower 0.100 -> 0.099 and N1-N4 0.166 -> 0.165, frac N5-N6 lower 0.202 -> 0.201, Jokar update N1-N4 upper 0.205 ->
  0.204 and N5-N6 upper 0.202 -> 0.201, Jokar static N5-N6 lower 0.142 -> 0.141; 6.3 fuse6_max - Jokar static P@1
  lower 0.144 -> 0.143, fuse6_max - C1 N1-N4 lower 0.183 -> 0.182, block - Jokar update N5-N6 +0.233 -> +0.232, peak -
  Jokar update N1-N6 -0.011 -> -0.010; 6.4 tercile ranges N2 0.57 -> 0.56 and N3 0.30-0.35 / 0.35-0.41 -> 0.30-0.34 /
  0.35-0.40 (and the N3 range quoted in section 8, item 1). No conclusion changes.
  **Erratum to the pre-registration** (not edited, because its sha256 is recorded in
  `results/layer3_v2/ntl_inj5/labels_opened.json`): section 2.3 gives the development C1 macro AP as 0.163; the file
  value is 0.16248 (`RH inj4_development.detectors.c1.family_sets.all_six.macro_average_precision`), i.e. 0.162. It
  was for orientation only and enters no criterion (H7 uses fuse6_max's 0.4257).
- **Minor: section 6.1 said the honest households were the same as in E3.** They are not (the thieves were drawn
  again); corrected with the `.n` and `.k` values.
- **Minor: wrong cross-reference** in the H7 row of section 7 ("see 8.3"); it now points to section 8, item 8.

## 10. Limitations that remain

- **Lasting honest shape changes (G11, `S2`)**: `block` and `peak` flag a lasting benign change in an honest
  household's daily shape as readily as theft of the same shape. With 20 % of honest households shifting half of a
  4-h window's energy, `block` AP on the synthetic night attack falls from 0.673 to 0.145
  (`S2 sweeps.f_shift_delta_at_q0.2.ap`). How often such changes happen in real Indian households was not measured
  and no source was found; the field value of the two scores depends on it.
- Attack windows of 1 h, or of 2 h across a 4-h block edge, push `block` below 2 x prevalence in 10 of 12 cells
  (`S2 sweeps.a2_short_and_straddling_windows.below_2x_prevalence`).
- Injection 5 is synthetic (the plan's "What it cannot claim"): reviewer comment 4 stays partly open. No field theft
  data were used.
- One draw of 497 thieves, 75-91 per family; per-family intervals are wide (e.g. fuse6_max N4 [0.212, 0.519]).
- The N5 gamma range, the N6 windows and shift share are [our choice] (`references.md`); the N6 windows are not tied
  to any Indian tariff document.
- Forms not drawn: Bhattacharjee-Das camouflage and F-DETA 1B/2B/3B (need honest neighbours over-reported) and 4B
  (needs demand response and real-time pricing) could not be represented in this data model.
- On the development draw every Jokar and C1 value is in sample (`DD note_in_sample`); the fusion was selected partly
  on it.
- The F3 scores use the DT peers of the same feeder; a DT where most households steal the same way was not tested.

## 11. Reproduction

```
python scripts/revision_f3_dev.py design | lofo            # development records (DD, LO)
python scripts/revision_f3_score.py rehearse              # RH (E3 reproduction on injection 4)
python scripts/revision_heavy.py --label f3-stress -- python scripts/revision_f3_stress.py      # SG
python scripts/revision_heavy.py --label f3-stress-shape -- python scripts/revision_f3_stress_shape.py   # S2 (after the review)
python scripts/revision_f3_tables.py                     # report tables from TR and RH, rounded once (prints only)
python scripts/revision_heavy.py --label f3-inj5 -- python scripts/revision_f3_engines.py all  # draw (once), archive, engines
python scripts/revision_f3_resume.py --scratch <dir outside the repo> [--check-only]          # RC (identity check)
python scripts/revision_f3_score.py open                  # once; refuses a second opening
python scripts/revision_f3_summarise.py                   # HL
```

Tests: `tests/revision/test_f3_theft_general.py` (18 passed after the scoring), plus `tests/revision/test_e3_families.py`,
`tests/analytics/test_leakage.py`, `tests/revision/test_revision_infra.py` (84 passed, 2 skipped). No full suite.
After the review repair: the F3 test file has 20 tests (two new ones for the stress-test helpers); with the three
other files, 104 passed, 2 skipped. No full suite.
