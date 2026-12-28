# E0: numbers sheet on dataset v2: technical report for the authors

Date: 2026-12-28. Branch `revision/e0-numbers`. Plan: `results/final/revision/paper_revision_plan.md` §4 (E0) and §5.
This is a technical record, not paper text. Every number below is in `numbers.json` with its file and JSON key. Short
file names (`F2`, `N2`, `IA`, `P4`, `P4p`, `T2`, `CV`, `W6`, `FS2`, `RELAY`, `ERA5`, `N1`) are listed at the top of `numbers.md`.

## 1. What was done

- `scripts/revision_numbers.py sheet` reads 159 numbers **by key** from 12 files and writes `numbers.json`, `numbers.md` and
  `results.json`. It also records 14 values derived by arithmetic (formula and inputs stored with each) and 2 values computed
  read-only from the frozen v2 meter frames (§3.3). No engine was run, re-tuned or re-scored. No heavy job.
- `scripts/revision_numbers.py timeline` writes `response_timeline.md` from `git show` and `git merge-base` only. For each
  commit, the script requires a quoted phrase to occur in the commit message and stops if it does not.
- `tests/revision/test_revision_numbers.py` (9 tests) checks the following:
  - every key resolves, and every stored value equals the value in its source file;
  - the SHA-256 of each input is unchanged (CRLF normalised, as in the guard);
  - the derived values recompute, and the two K_p maxima recompute from the frames;
  - the G1 rules hold;
  - the §5 corrections hold;
  - **all 57 plan numbers of §4 E0 and §5 match the sheet at the precision the plan quotes** (`PLAN_VALUES`).
- Guardrail G1 is enforced in code (`check_g1`).
  - Every input is dataset v2 or dataset-independent (`config/relay.yaml`, `data/era5/era5_meta.json`).
  - The one exception is `results/layer3/ntl_inj2/summary.json`. Only keys under `addendum_j.j1_shape_similarity` are read
    from it.
  - Files that carry a dataset marker are checked to say `v2`: `F2.dataset`, `FS2.dataset`, `FS2.year_cache`,
    `N2.balance.dataset` and `N2.jokar.dataset`.

## 2. Plan numbers, checked

All 57 values the plan quotes in §4 E0 and §5 match the files (test `test_plan_values_match_at_plan_precision`). These are the
headline rows. Full precision is in `numbers.json`.

| Item | Value | File | Key |
|---|---|---|---|
| Zone, engine / deepest-DT baseline | 91/100 [0.838, 0.952] / 67/100 | `F2` | `zone.accuracy.*`, `zone.baseline_deepest_dt_accuracy.k` |
| Zone difference, paired bootstrap (after results, descriptive) | +0.24 [0.14, 0.34] | `IA` | `fault_zone.difference_engine_minus_baseline.point`, `.ci95` |
| McNemar b / c / p | 29 / 5 / 3.86e-5 | `IA` | `fault_zone.difference_engine_minus_baseline.mcnemar.*` |
| Type (4 classes) / LL+LLG merged | 90/100 / 100/100 | `F2` | `type.accuracy_4class.k`, `type.accuracy_merged_two_phase.k` |
| No-dip faults detected | 11/11 | `F2` | `no_dip.detected.k` |
| Smallest no-dip head ρ / ρ\* / event | 2.3274 / 2.0 / 152 | `F2` | `addendum_g.rho_margin.min_head_rho_no_dip_faults`, `params.rho_star`, `addendum_g.rho_margin.min_at_event` |
| Annual theft estimate / truth (h1–h4) | 171.90 / 169.78 MWh | `N2` | `balance.annual_mwh.year.bottom_up_primary`, `.true_energy_theft_h1_h4` |
| Un-netted balance C | 397.57 MWh | `N2` | `balance.annual_mwh.year.un_netted_C` |
| DT-day correlation, λ = 0, Jul–Dec | 0.9450 | `N2` | `balance.dt.jul_dec_test.netted_lambda_0.all_dt_days.corr` |
| Stage 5 macro AP h1–h4, update variant | 0.2540 [0.2017, 0.3426] | `N2`; `IA` | `jokar.update.ungated.macro_energy_theft_h1_h4.average_precision`; `detector.variants.update.energy_theft_h1_h4.ci95.macro_pre_registered.average_precision` |
| Stage 5 macro AP, static variant | 0.2155 | `N2` | `jokar.static.ungated.macro_energy_theft_h1_h4.average_precision` |
| Per-fold AP h1…h6 (update) | 0.114, 0.291, 0.322, 0.289, 0.288, 0.382 | `N2` | `jokar.update.ungated.per_fold.<h>.pr_curve.average_precision` |
| Precision at 1 % / household-month prevalence | 0.29938 / 0.01250 | `N2` | `jokar.update.precision_at_budgets.macro_energy_theft_h1_h4.precision_at_0.01`, `.prevalence` |
| Honest-day flag rate (update) | 0.3818 | `N2` | `jokar.honest_day_flag_rate.update.p` |
| Phase 4b C1 / baseline macro AP | 0.4076 / 0.2419 | `P4` | `main_table_by_lambda_true_pct.0.method.average_precision`, `baseline.average_precision` |
| C1 − baseline | +0.1657 [+0.0617, +0.3835] | `P4` | `main_table_by_lambda_true_pct.0.minus_baseline.macro_average_precision.*` |
| Precision at 1 %, C1 / baseline | 0.29938 / 0.30170 | `P4` | `…0.method.precision_at_1pct`, `baseline.precision_at_1pct` |
| Distinct thieves at 1 %, C1 / baseline | 105 / 210 | `P4` | `…0.method.pooled.thieves_found`, `baseline.pooled.thieves_found` |
| C1 AP on h5 / h6 (baseline) | 0.0185 / 0.0192 (0.314 / 0.404) | `P4` | `descriptive.tariff_shift_h5_h6_ap.*` |
| Peak hot spot | 78.35 °C, dt_634_1, 2024-06-17 21:45 | `T2` | `reference.main.peak_theta_h.*` |
| Events at 98 °C, IS 1180 / Table E.1 sets | 0 / 0 | `T2` | `reference.{main,table_e1}.event_dt_days_total.2024.98` |
| Persistence − LSTM RMSE | +0.1007 [0.0729, 0.1329] K | `T2` | `metrics.main.bootstrap.rmse_persistence_minus_lstm_k.*` |
| Temperature ablation (no-temp − temp) | −0.0054 [−0.0152, +0.0043] K | `T2` | `metrics.main.bootstrap.rmse_lstm_no_temp_minus_lstm_k.*` |
| Checkpoint V: V3 simulated / eMARC band | 0.6326 / [0.7698, 0.8466], failed | `CV` | `V.V3.*` |
| Checkpoint V: V6 / threshold | 11.87 / 3.35, failed | `CV` | `V6.mean_abs_diff_pct_time`, `V6.threshold_v1_mean_abs_diff_pct_time`, `V6.passed` |
| Twins on the same DT | 0.6187 of household-days | `CV` | `twins.share_household_days_with_twin_same_dt` |
| v1 artefact (single v1 number) | 0.99989 against eMARC 0.5102 | `N1` | `addendum_j.j1_shape_similarity.{simulated_honest_2024,emarc_raw_reference}.within_month_mean_corr.median` |
| Same method on v2 | 0.4890 against eMARC 0.5102 | `N2` | same keys under `addendum_j` |

V1, V2, V4 and V5 of Checkpoint V, with their bands, and the end-to-end-week figures (15,456 readings, 276 bursts, 173,546
AMI messages, 0 rejected, 0 DLQ, 11/11 faults, 21/21 LV outages, 18/21 devices right, poll → alert median 855 ms, maximum
2,275 ms) are in `numbers.md`.

## 3. Section 5 corrections, checked against the files

1. **ρ margin.**
   - `F2` `addendum_g.rho_margin.min_head_rho_no_dip_faults` = 2.327415 (event 152) against `F2` `params.rho_star` = 2.0.
   - The margin is 0.3274 (`derived.rho_margin`). 2.327 is the smallest ρ, not the margin.
2. **v1 shape artefact.**
   - Values: `N1` simulated 0.9998873 against raw eMARC 0.5101783, from the same `addendum_j.j1_shape_similarity` block.
   - The timeline script also reads both values from `git show 5102e77:results/layer3/ntl_inj2/summary.json`. They are
     identical, so they were written on 2026-10-30.
   - Do not pair 0.99989 with 0.512. That is `CV` `V.V1.emarc_statistic`, the Checkpoint V band statistic over the 56 cleaned
     sources, a different eMARC subset.
3. **ERA5 point.**
   - Values: `ERA5` `grid_point.grid_lat` 28.5 and `.grid_lon` 77.25, 12.14 km (`.distance_km`) from the target `target.lat`
     28.6 / `.lon` 77.2.
   - Temperature range: `t2m_c.min` 4.66 °C, `t2m_c.max` 46.46 °C.
4. **Relay.**
   - `RELAY` `is_a` = 261.946 A. Divided by `FS2` `max_head_load_current_a` = 218.288 A it gives exactly 1.2000
     (`derived.relay_is_over_v1_peak`). `ef_is_a` / 218.288 = 0.3000.
   - Against the v2 year's peak, `FS2` `max_head_load_current_year_cache_a` = 177.277 A, the ratio is 1.4776
     (`derived.relay_is_over_v2_peak`). This equals `FS2` `checks.pickup_margin.is_over_max_load`.
   - **Pitfall found:** in the **v2** fault summary, the key named `max_head_load_current_a` holds the **v1** year's peak
     (218.288 A). The v2 peak is the key `max_head_load_current_year_cache_a`. Anyone quoting "maximum head load current" from
     `results/faults_2024_v2/summary.json` must use the second key.
   - The E6a variant: 1.2 × 177.277 = 212.73 A and 0.30 × 177.277 = 53.18 A (`derived.relay_*_rederived_from_v2_a`). Derived
     only; no result uses them.
5. **Precision coincidence.**
   - The values are identical, with an absolute difference of exactly 0 (`derived.precision_coincidence_abs_diff`):
     - `N2` `jokar.update.precision_at_budgets.macro_energy_theft_h1_h4.precision_at_0.01` = 0.2993827;
     - `P4` `main_table_by_lambda_true_pct.0.method.precision_at_1pct` = 0.2993827.
   - The injection 3 baseline is `P4` `baseline.precision_at_1pct` = 0.3016975.
   - The two 0.29938 values come from different detectors on different theft draws, so they must be kept apart in the text.
6. **Detector variant.**
   - 0.2540 is the update variant (`N2` `jokar.update.ungated.macro_energy_theft_h1_h4.average_precision`).
   - The static variant is 0.2155 (`jokar.static.…`).
7. **Max DT loading.**
   - `CV` `dt_peak_loading_vs_v1[0].v2_max_a_pu` = 1.081 (dt_634_1, phase a). It is the maximum over all 13 DTs and 3 phases
     (`derived.loading_max_v2_pu_all_dts`, attained only at dt_634_1 phase a).
   - The value comes from the Layer 1 acceptance (`src/data_source/simulation.py:503`, power-flow loading, rounded to 3 d.p.).
   - E0 also computed K_p = I / I_r from the frames with the thermal engine's own readers (`computed.*`, new and descriptive):
     - true currents: 1.08075;
     - metered currents: 1.07642.
   - Both maxima are at dt_634_1 phase a, at 2024-08-16 07:45. The true-current value agrees with the 1.081 in `CV`. The
     metered 1.0764 is the value the plan cites without a file; it now has one (`numbers.json` `computed`).
   - 1.5 / 1.07642 = 1.3935 (`derived.thermal_k_limit_over_metered_kp_max`), the plan's "about 1.39×".
   - The thermal peak hot spot (78.35 °C) is at a different time, 2024-06-17 21:45. The largest hot-spot **rise** is at the
     K_p peak (`T2` `reference.main.peak_rise.at_step` = 2024-08-16 07:45).
   - The v1 maximum (1.327, dt_652_1) is read from the same `CV` table (`dt_peak_loading_vs_v1[3].v1_max_a_pu`).

## 4. Findings the authors should know before writing

1. **"20 times prevalence" (plan, Answers #1) pairs two different base rates.**
   - The macro AP is computed on household-level PR curves. Their own base rate (mean of `N2`
     `jokar.update.ungated.per_fold.h1..h4.pr_curve.prevalence`) is 0.01584. AP / that base rate = **16.0**
     (`derived.detector_macro_ap_over_pr_prevalence`).
   - The 0.0125 in the plan is the household-month base rate of the inspection budget. AP / 0.0125 = 20.3
     (`derived.detector_macro_ap_over_budget_prevalence`). This mixes a household-level AP with a household-month base rate.
   - The like-for-like household-month figure is precision at the 1 % budget / 0.0125 = **24.0**
     (`derived.detector_precision_1pct_over_budget_prevalence`).
   - Recommendation: quote 16× for AP, or 24× for precision at the 1 % budget. Do not quote 20×.
2. **Relay key name** (§3 item 4 above).
3. **Timeline wording that git does not support** (`response_timeline.md`):
   - **27 Oct (`cdc1c67`).** The commit records that addendum H measured the share of honest households' days flagged by
     calendar month. The finding ("flags follow each household's monthly shape") is not in the message. It would have to be
     quoted from the v1 result file of that commit, which E0 does not read (v1 rule).
   - **28 Oct and 18 Nov.** No commit supports either date. The only sources are `docs/Layer3_plan.md` §8 ("proposed 28 Oct;
     decisions recorded 18 Nov"), which is git-ignored, and the same section's statement that the paper was submitted on
     18 Nov before v2 ran. The script lists the commits on any ref dated between `a04b6d6` (11 Nov) and `1d3f821` (20 Nov):
     there are none.
   - **What git does support.**
     - `5102e77` (30 Oct) wrote 0.99989 against 0.5102 (value checked at that commit).
     - `5102e77` is in `a04b6d6`, a merge made on GitHub on 11 Nov whose committer is `GitHub`. This is a third-party date.
     - The validation bands were committed in `1d3f821` (20 Nov 05:17; the file says "created 2026-11-20 05:05" and "bands
       fixed before any v2 data is generated"). That is before the data-model freeze `aa2d7a0` (06:33) and before Checkpoint V
       `7131075` (13:45). The ancestry checks pass.
   - **An amendment the response letter must not hide.**
     - The data model frozen in `aa2d7a0` was amended once, in `00e75cb` (20 Nov 10:11).
     - The amendment made the household counts diversity-aware after the Layer 1 acceptance stopped on DT 652 above 1.5 pu.
     - The message says the deviations were "set before any rerun result". This was before any Checkpoint V value.
     - The V3 and V6 decisions were taken **after** the results (`7131075` message; final report §3.2).
4. **Two inputs are not under version control.** `results/faults_2024_v2/summary.json` (the v2 peak current) and
   `data/era5/era5_meta.json` (the grid point) are git-ignored. They are protected only by the revision hash guard
   (`results/revision/guard/frozen_manifest.json`). `numbers.json` records their SHA-256. A reader of the repository cannot
   check them from git alone.

## 5. Negative or limiting results

- E0 adds no new evidence about any engine. It verifies that the numbers in the plan are the numbers in the files.
- Git author dates come from the committer's clock and are not signed. Only the three GitHub merges (`f3c91d7`, `a04b6d6`,
  `0e5cf5f`) carry a date written by a third party.
- The plan's "28 Oct" and "18 Nov" dates cannot be confirmed from git (§4 item 3).
- `fault.mcnemar_p` is 3.856e-5. The plan's 3.9e-5 is the same value rounded.

## 6. Deviations from the plan

- **Added, not in the plan's E0 list:**
  - the two K_p maxima computed from the frozen v2 frames (read-only; the plan cites 1.0764 with no file);
  - the derived ratios in §4 item 1, and the relay and margin arithmetic;
  - C1's h5/h6 AP, the temperature ablation, Checkpoint V V1–V5 bands and the end-to-end-week figures;
  - the v2 counterpart of the J1 statistic (`N2` `addendum_j…`: 0.4890 against 0.5102).
- **Timeline:** the timeline covers 17 commits, not 5, so that the relay origin (`9d7602f`), the C1 amendment (`00e75cb`) and
  the GitHub merges are visible.
- **Pinned v1 values:** the test checks values to the plan's precision. The plan's v1 artefact pairing (0.99989 / 0.5102) is
  checked in `test_section5_corrections_hold`.

## 7. Files

- `scripts/revision_numbers.py`, `tests/revision/test_revision_numbers.py`
- `results/revision/e0/numbers.json`, `numbers.md`, `results.json`, `response_timeline.md`, `report.md`

**Tests run:**
- `tests/revision/test_revision_numbers.py` (new): 9 passed; `tests/revision/test_revision_infra.py` (existing): 3 passed.
- G6 pinning test `tests/dashboard/test_results_v2.py`: 11 passed.
- No full suite.
- Guard check: PASS.
