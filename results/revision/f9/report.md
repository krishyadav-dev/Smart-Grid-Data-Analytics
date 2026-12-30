# F9: three more simulated load years of the v2 feeder (reviewer comment 6)

Technical report for the authors (not paper text). Package F9 of the paper-1010 revision. Branch
`revision/f9-load-years` (worktree `D:\Projects\SmartGrid-wt\e2`), started from `revision/integration` 27a5249.
Pre-registration `results/revision/f9/preregistration.md` (tag `revision-f9-cp1`, commit 7a14d8f) and amendment 1
(G11 stress tests, `preregistration_amend1.md`, tag `revision-f9-cp1-amend1`, commit a9069be, committed before any F9
label was read). Results tag `revision-f9-cp2`.

**Status.** All pre-registered stages ran to completion for 2023, 2022 and 2019 (no stage cut, no bug fix, no
re-run); each year was scored once (21:34-21:37 IST, 30 Dec) after the cp1 tag and amendment 1.

**Pre-registered verdicts (`RS` `years.<Y>.criteria`; section 4 of `PR`):** every per-year criterion passes in each
of the three F9 years: L (Layer 1 acceptance with energy identity), F1-F5 (faults; per-year verdict PASS), B1 and B2
(balance). 2024 passed the same criteria in its results of record (section 4.5 below), so for these criteria the
pre-registered statement "holds in each of the four simulated years" is allowed, **with the meaning given in section
1** (same feeder, same households, same 56 eMARC source households). Thermal gate T: pooled main-set 98 degC test-origin
events 55 >= 20 (`TP` `gate`), so the alert metrics were computed; more than half of these events (31 of 55) are
carry-over events (section 4.3).

**G11 (amendment 1, section 5):** Layer 1 acceptance, the DT loading limit and the relay margin hold under every swap
of the seasonal-factor source and of the calendar. The thermal event counts do not: with the 2024 SLDC rows the pooled
main-set count is 15 and with no seasonal factor 0, so the gate would fail. The K_p-at-f limit check flips under both
the factor swap and the calendar swap.

## Short names

| Short name | File |
|---|---|
| `PR` | `results/revision/f9/preregistration.md` (tag `revision-f9-cp1`) |
| `PA1` | `results/revision/f9/preregistration_amend1.md` (tag `revision-f9-cp1-amend1`) |
| `RS` | `results/revision/f9/results.json` (pre-registered verdicts and readings, written by `revision_f9_score.py collect`) |
| `SC<Y>` | `results/revision/f9/<Y>/scored.json` (the one scoring of year Y; `labels_opened.json`, `scored_once.json` beside it) |
| `LR<Y>` | `results/revision/f9/<Y>/load_record.json` (committed copy of `results/year_<Y>_f9/acceptance.json`, `run_info.json` `f9`, `reads_load.json`, `sealed.json`, `markers/load.done`) |
| `ST<Y>` | `results/revision/f9/<Y>/<stage>.json` (stage records: `faults`, `thermal`, `theft_hes`, `theft_balance`, `theft_c1`, `theft_jokar`) |
| `TP` | `results/revision/f9/thermal_pool.json` (pooled thermal gate, computed once) |
| `G11` | `results/revision/f9/g11.json` (stress tests); stage records `results/revision/f9/<Y>/g11_window.json`, `g11_cal2024.json` |
| `TB` | `results/revision/f9/report_tables.md` (every table below, generated from the files above by `scripts/revision_f9_report_tables.py tables`) |
| `E6` | `results/revision/e6/results.json` `variants[base]` (2024 fault results of record, 13-node test half) |
| `E2` | `results/revision/e2/part3_events.json` (2024 thermal events of record) |
| `E3R` | `results/revision/e3/rehearsal_dev.json` (2024 theft results on the same circular fold and scorer) |

Proportions carry Wilson 95 % intervals; detector metrics carry cluster-bootstrap 95 % intervals over the 56 source
groups (2,000 resamples, stream `revision.f9.<Y>.theft.boot`).

## 1. What "across N years" means here (independence statement)

The four simulated years (2024, 2023, 2022, 2019) are four calendar years of the **same** Delhi 11 kV feeder (Stage B,
IEEE-13-derived network) with the **same** 5,824 simulated households: the same eMARC source household behind each
simulated household, the same placement on DTs and phases, the same meters (gains), the same SGCC identities and the
same offline-day pattern (the 2024 mask at each day's month-day position), under frozen engine settings. This is what a
real multi-year record of one feeder would look like.

New in each F9 year, drawn or taken independently of 2024 and of the other years:

| What | Per-year source |
|---|---|
| Weather | ERA5 2 m temperature of that calendar year at 28.50 N 77.25 E (`data/era5_years_f9/`), native calendar |
| Calendar | the year's own weekdays and its own DoPT holiday list (`config/revision_f9_holidays.yaml`), holidays folded into the weekend type |
| Seasonal factor | the frozen formula on Delhi SLDC energy of the 12 calendar months of that year (`data/delhi_sldc_monthly_f9.csv`) |
| Day selection | stream `revision.f9.<Y>.day` |
| Theft draw | streams `revision.f9.<Y>.theft.pick`, `revision.f9.<Y>.theft.attack` (497-per-5,824 prevalence rule, Jokar h1-h6 uniform, onset uniform) |
| Fault draw | stream `revision.f9.<Y>.faults.events` (200 faults + 200 quiet windows) |

**What is not independent.** Every simulated household day in every year is a day of the same 56 Pune eMARC
households recorded in 2018 to February 2020 (Prayas eMARC, doi:10.7910/DVN/YJ5SP1). The years share the behavioural
source: the same households, appliance stock and day shapes. They are independent draws of weather, calendar, seasonal
level, day choice, theft and faults; they are **not** independent samples of household behaviour, of the feeder or of
the network. "Across N years" in this report means only "in each of N simulated years of the same feeder and the same
households". It does not mean N independent feeders, N independent populations or N years of real measured load.

## 2. Years and inputs

Year rule (`PR` section 2, verbatim there): candidate years in descending order from 2023, 2020 and 2021 excluded
(COVID-19), first three years with (a) native-calendar ERA5, (b) the official DoPT holiday O.M., (c) 12 official Delhi
SLDC monthly energies. Chosen: **2023, 2022, 2019** (`results/revision/f9/inputs_check.json` `chosen`). Sources, URLs,
access dates and pages: `results/revision/f9/references.md`. Input checks are in `PR` section 2 (ERA5 route
reproduces the frozen 2024 files; SLDC FY sums match the printed totals; 17 holidays per year, every weekday checked).

## 3. What was run (all frozen; nothing retuned)

| Group (one heavy-queue job each) | Content | Wall time (`results/revision/f9/logs_run_all.txt`; per stage `results/revision/f9/timings.json`) |
|---|---|---|
| `load` | Layer 1 year of 2023, 2022, 2019 at once (3 single-threaded workers) | 5,505 s (16:43-18:14); power flow 5,330-5,352 s per year (`LR<Y>` `load_done.info.time_power_flow_s`) |
| `light` | per year: faults (400 events) -> thermal -> head-end archive -> balance, 3 workers | 3,264 s (18:14-19:09); archive 3,056-3,059 s per year |
| `c1` | C1 (C1__t__whole) per year in turn | 45 s |
| `jokar` | Jokar circular fold, variants update and static, per year in turn (7 joblib workers) | 8,545 s (19:10-21:32); 2,673-2,956 s per year |
| `score` | each year once, then the thermal pool | 21:34:28-21:37:30 |
| G11 (amendment 1) | per year a 3-day window x 2 factor variants, then a full year on the 2024 calendar; then the analysis | 6,663 s (21:37-23:28); windows 220 s, calendar years 5,876-5,896 s, analysis 530 s |

Engines and settings as `PR` section 3: fault engine `config/layer3_params_v2.yaml` with relay `config/relay.yaml`
(E6a base variant); C1 `config/layer3_ntl_4b_frozen.yaml`; Jokar `config/layer3_ntl_params_v2.yaml` (update: C 256,
gamma 2^-13, q 0.541; static: C 4, gamma 0.125, q 0.918; `ST<Y>` `theft_jokar.params`), per-household models fitted on
January-June of the year and July-December scored; balance `ntl_engine.balance_estimates` (bottom-up primary,
lambda_assumed 0); thermal `thermal.py` main / table_e1 at the E2 alert scale f = 1.387. Every stage's read guard
passed (`ST<Y>` `reads.passed`, `LR<Y>` `reads_load.passed`; no read of `results/year_2024_v2` or any v1 folder).
Head-end archive equals the direct household daily table in each year (`ST<Y>` `theft_hes.check_against_direct_household_daily`:
0 rows on one side only, same offline days, max difference 0 kWh). Jokar skipped no household
(`theft_jokar.skipped_fewer_than_min_train_days` = 0). Each year has 497 thieves (`SC<Y>` `parts.theft.thieves_per_attack`
sums), as the dataset-v2 rule gives.

## 4. Results per year, with the 2024 result of record

All tables: `TB` (generated from the named files). 2024 columns: faults `E6` base (13-node test half, n = 100); thermal
`E2`; theft `E3R` (2024 v2 year, same circular fold, same scorer); Layer 1 `results/layer3_v2/checkpoint_v_report.md`
section 5. F9 fault rows have n = 200 faults and 200 quiet windows per year (all events scored; `PR` deviation 5), so
their intervals are narrower than 2024's.

### 4.1 Layer 1 (`LR<Y>` `acceptance.*`)

| Quantity | 2024 | 2023 | 2022 | 2019 |
|---|---|---|---|---|
| Acceptance with energy identity (`passed_with_energy_identity`) | pass | pass | pass | pass |
| 11 kV voltage range (pu) (`band.v_min_11kv_pu`, `v_max_11kv_pu`) | 0.984-1.053 | 0.985-1.053 | 0.988-1.052 | 0.982-1.052 |
| Max DT phase loading (pu, limit 1.5) (`dt_loading_limit.max_loading_pu`) | 1.081 | 1.097 | 1.159 | 1.053 |
| Energy identity residual (kWh) (`energy_identity.residual_kwh`) | -0.195 | -0.192 | -0.188 | -0.190 |
| Steps outside the 0.95-1.05 target (`target_095_105_steps_with_violation`) | 6 | 16 | 1 | 2 |
| LV voltage range (pu) (`lv.v_min_pu`, `lv.v_max_pu`) | 0.953-1.032 | 0.948-1.029 | 0.955-1.031 | 0.952-1.037 |
| Energy losses (`losses_energy.fraction_total`) | 2.16 % | 2.17 % | 2.17 % | 2.19 % |
| Household true energy (MWh) (`energy_identity.true`) | - | 10,254.4 | 10,299.2 | 10,309.1 |
| Theft energy at generation (MWh) (`energy_identity.theft`) | - | 154.1 | 157.3 | 158.1 |
| Seasonal factor range (`run_info_f9.seasonal_factor`) | 0.669-1.557 | 0.656-1.579 | 0.695-1.418 | 0.624-1.436 |
| Weekend-type days / holidays on weekdays (`run_info_f9.weekend_days`, `delhi_holidays_weekdays`) | - | 119 / 14 | 118 / 13 | 116 / 12 |

2024 seasonal-factor range: `results/layer3_v2/source_checks.json` `step_b_generator.seasonal_factor.min` / `.max`
(0.6686 / 1.557). Annual household energy is nearly the same in every year (the
factor is energy-normalised by construction); what changes is its distribution over the year.

### 4.2 Faults (`SC<Y>` `parts.faults`; verdicts `RS` `years.<Y>.criteria`)

| Quantity | 2024 (n = 100) | 2023 (n = 200) | 2022 (n = 200) | 2019 (n = 200) |
|---|---|---|---|---|
| Detection (F1: all detected) | 100/100 [0.963, 1.000] | 200/200 [0.981, 1.000] | 200/200 [0.981, 1.000] | 200/200 [0.981, 1.000] |
| Quiet windows with alarm (F2: 0) | 0/100 [0.000, 0.037] | 0/200 [0.000, 0.019] | 0/200 [0.000, 0.019] | 0/200 [0.000, 0.019] |
| False-positive alerts (F2: 0) | 0 | 0 | 0 | 0 |
| Type, 4 classes (F4: >= 0.81) | 90/100 [0.826, 0.945] | 175/200 [0.822, 0.914] | 179/200 [0.845, 0.930] | 175/200 [0.822, 0.914] |
| Zone | 91/100 [0.838, 0.952] | 188/200 [0.898, 0.965] | 178/200 [0.839, 0.926] | 180/200 [0.851, 0.934] |
| Zone baseline (deepest single DT) | 67/100 | 132/200 | 123/200 | 131/200 |
| Zone - baseline [paired bootstrap 95 %] | +0.24 [+0.13, +0.34] | +0.280 [+0.210, +0.355] | +0.275 [+0.190, +0.360] | +0.245 [+0.160, +0.325] |
| McNemar p, engine better (F3: < 0.05) | 3.9e-05 (two-sided) | 1.5e-11 | 9.8e-10 | 2.8e-08 |
| Late / untyped first alerts (F5: <= 2) | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Faults not cleared in simulation | 0 | 0 | 0 | 0 |
| Relay pickup / max head load current of the year | 1.478 (approx.) | 1.434 | 1.517 | 1.488 |
| Max pre-fault head current in the 400 windows (A) | 137.4 | 161.4 | 141.6 | 153.7 |
| **Per-year verdict (F1-F5)** | PASS (F7 report 6.1, 13-node row) | **PASS** | **PASS** | **PASS** |

Keys: `wilson.detection`, `detection.quiet_windows_with_alarm`, `detection.false_positives`, `wilson.type`,
`wilson.zone`, `wilson.baseline`, `zone_engine_minus_baseline.point / .ci95 / .mcnemar_one_sided_p_engine_better`,
`late_or_untyped.late / .untyped`, `simulated_clearing.not_cleared`, `prefault.i_head_pre_max_a_windows`; pickup ratio
`ST<Y>` `faults.network_checks.pickup_margin.is_over_max_load`. 2024 late / untyped: `results/revision/f7/report.md`
section 6.1 (13-node test half row). Every asserted network check of E6a holds in each year (`ST<Y>`
`faults.network_asserted`: hand 3PH at 632 within 2 %, pickup below 730 A, remote margin >= 1.5, EF security, pickup above
the year's maximum load current), classification self-consistency mismatches 0 (`SC<Y>`
`parts.faults.classification_self_consistency_mismatches`).

Reading against 2024 (`RS` `years.<Y>.readings`): type, zone, quiet alarms and zone - baseline are "consistent with
2024" in all three years. Fault detection reads "differs from 2024 (above)" in all three years. This is an artefact of
the mechanical rule, not a difference: the point estimate is 1.0 in every year including 2024, and the stored upper
Wilson bound of 100/100 is 0.9999999999999999 (`RS` `references_2024.fault_detection.ci95`), so 1.0 falls "above" it.
The rule and its output are left as written (no re-scoring).

### 4.3 Thermal (`SC<Y>` `parts.thermal_counts`; `ST<Y>` `thermal`; pool `TP`)

| Quantity | 2024 | 2023 | 2022 | 2019 |
|---|---|---|---|---|
| K_p max at f = 1.387 (pu; IS 2026-7 limit 1.5) (`kp_max_at_f_pu`) | 1.493 | **1.514** | **1.599** | 1.454 |
| `kp_at_f_within_limit` | yes | **no** | **no** | yes |
| theta_h max of the year, main / table_e1 (degC) | - | 100.7 / 114.0 | 111.3 / 125.1 | 110.1 / 124.8 |
| Events main 98 degC at test origins (carry-over in the first 15 min) | 8 | 8 (3) | 21 (13) | 26 (15) |
| Events main 120 / 140 degC | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Events table_e1 98 degC (carry-over) | 85 | 112 (23) | 90 (63) | 122 (67) |
| Events table_e1 120 degC (carry-over) | 0 | 0 (0) | 2 (1) | 6 (2) |

Keys: `main.98.test_origins`, `.test_origins_carryover_first_15min` etc.; 2024 from `E2` `sets.<set>.<thr>.test_origins`
and `kp_max_at_f_pu`. The alert scale f = 1.387 was fixed in E2 so that 2024's peak reaches the 1.5 pu limit; in the
heavier years 2023 and 2022 the scaled peak exceeds it (pre-registered: reported, f not changed). The counts depend on
weather and load together: 2019 has the lowest peak loading but the most main-set events.

**Pooled gate T** (`TP` `gate`): 55 main-set 98 degC events over the three F9 years, gate 20: **passed**; the
pre-registered alert metrics were computed once (`TP` `scoring`):

| Set / threshold | Forecaster | Events | Precision [Wilson 95 %] | Recall [Wilson 95 %] | Lead time median (h) |
|---|---|---|---|---|---|
| main 98 | persistence, original | 55 | 36/41 = 0.878 [0.745, 0.947] | 36/55 = 0.655 [0.523, 0.766] | 0.002 |
| main 98 | persistence, carry-over fixed | 24 | 5/10 = 0.500 [0.237, 0.763] | 5/24 = 0.208 [0.092, 0.405] | 23.4 |
| main 98 | previous week, original | 55 | 32/44 = 0.727 [0.582, 0.837] | 32/55 = 0.582 [0.450, 0.703] | 0.002 |
| main 98 | previous week, carry-over fixed | 24 | 2/14 = 0.143 [0.040, 0.399] | 2/24 = 0.083 [0.023, 0.258] | 21.5 |
| table_e1 98 | persistence, original | 324 | 207/287 = 0.721 [0.667, 0.770] | 207/324 = 0.639 [0.585, 0.689] | 0.002 |
| table_e1 98 | persistence, carry-over fixed | 171 | 56/136 = 0.412 [0.333, 0.496] | 56/171 = 0.327 [0.262, 0.401] | 9.0 |
| table_e1 98 | previous week, original | 324 | 185/312 = 0.593 [0.538, 0.646] | 185/324 = 0.571 [0.517, 0.624] | 0.002 |
| table_e1 98 | previous week, carry-over fixed | 171 | 41/168 = 0.244 [0.185, 0.314] | 41/171 = 0.240 [0.182, 0.309] | 9.0 |

Keys `TP` `scoring.<set>.<thr>.<persistence|seasonal_naive>.<original|carryover_fix>.precision / .recall /
.lead_time_h.median`. Main 120 and 140 degC: no events; table_e1 120 degC: 8 events, fewer than 10, metrics not reported
(T4 rule). Reading: the "original" numbers are dominated by carry-over events (31 of 55 main-set events cross in the first
15 min after the origin, `TP` `pooled.main.98.test_origins_carryover_first_15min`; median lead time 0.002 h). On
carry-over-free events the deterministic forecasters detect 5 / 24 (persistence) and 2 / 24 (previous week) main-set
events. This matches F5b with the 2024 load under 21 weather years (carry-over-free main 98: persistence 3/38,
previous week 4/38; `results/revision/f5b/part2_scores.json` `sets.main.98.carryover_free.models.<m>.recall`). The LSTM
was not run (no stored weights; `PR` deviation 1).

### 4.4 Theft (`SC<Y>` `parts.theft`; circular fold, h1-h6 draw: a seen-attack result)

| Detector / metric | 2024 [95 %] | 2023 [95 %] | 2022 [95 %] | 2019 [95 %] |
|---|---|---|---|---|
| Jokar update: macro AP | 0.504 [0.425, 0.677] | 0.453 [0.394, 0.640] | 0.511 [0.448, 0.621] | 0.441 [0.374, 0.645] |
| Jokar update: macro precision at 1 % budget | 0.490 [0.452, 0.566] | 0.453 [0.404, 0.520] | 0.458 [0.408, 0.563] | 0.456 [0.418, 0.527] |
| Jokar update: honest-day flag rate (b) | 0.229 | 0.216 | 0.248 | 0.233 |
| Jokar static: macro AP | 0.363 | 0.356 | 0.371 | 0.364 |
| C1: macro AP | 0.298 [0.238, 0.454] | 0.301 [0.245, 0.489] | 0.281 [0.222, 0.440] | 0.303 [0.253, 0.457] |
| C1: macro precision at 1 % budget | 0.251 [0.198, 0.428] | 0.223 [0.177, 0.408] | 0.209 [0.165, 0.381] | 0.219 [0.169, 0.391] |
| Balance, bottom-up annual error (B1: -1.818 % to +4.314 %) | +1.248 % | **+1.556 %** | **+1.135 %** | **+1.121 %** |
| True theft energy, all thieves (MWh) | 169.78 | 154.09 | 157.25 | 158.12 |
| Jul-Dec DT-day MAE, netted, lambda 0 (B2: <= 9.857 kWh) | 7.885 | **7.939** | **7.425** | **7.693** |

Keys: `detectors.<jokar_update|jokar_static|c1>.macro.average_precision`, `.macro.precision_at_1pct`,
`.ci95.macro_average_precision`, `.ci95.macro_precision_at_1pct`, `.honest_day_flag_rate_b.p`;
`balance.annual_mwh.year.bottom_up_primary.error_pct`, `balance.annual_mwh.year.true_theft_all_thieves_mwh`,
`balance.dt_day.jul_dec_test.netted_lambda_0.all_dt_days.mae_kwh`. Same keys in `E3R` for 2024. B1 and B2 pass in
each year (`RS` `years.<Y>.criteria.B1_annual_error`, `.B2_dt_day_mae`). Reading against 2024: Jokar update macro AP
and C1 macro AP are "consistent with 2024" in all three years (`RS` `years.<Y>.readings`). The Jokar static variant has
no 2024 interval and is listed only. Thieves per attack differ by draw (`SC<Y>` `parts.theft.thieves_per_attack`):
2023 h1 64, h2 101, h3 99, h4 71, h5 87, h6 75; 2022 87, 77, 99, 77, 78, 79; 2019 68, 78, 76, 87, 100, 88.

### 4.5 Primary and secondary verdicts (pre-registered rules only)

| Criterion (`PR` section 4) | 2024 (record) | 2023 | 2022 | 2019 | Holds in each of the four simulated years? |
|---|---|---|---|---|---|
| L Layer 1 acceptance with energy identity | pass | pass | pass | pass | yes |
| F1 detection 200/200 (2024: 100/100) | pass | pass | pass | pass | yes |
| F2 0 quiet alarms, 0 false positives | pass | pass | pass | pass | yes |
| F3 zone above baseline, one-sided McNemar p < 0.05 | pass | pass | pass | pass | yes |
| F4 type >= 0.81 | pass (0.90) | pass (0.875) | pass (0.895) | pass (0.875) | yes |
| F5 late or untyped <= 1 % | pass (0) | pass (0) | pass (0) | pass (0) | yes |
| B1 bottom-up annual error in band | pass (+1.248 %) | pass | pass | pass | yes |
| B2 DT-day MAE <= 9.857 kWh | pass (7.885) | pass | pass | pass | yes |
| T thermal gate (pooled over the F9 years) | 2024 alone: 8 (E2 gate failed) | pooled 55: passed | | | not a per-year criterion |

`RS` `holds_in_each_simulated_year` (the three F9 years) is true for every key. 2024 sources: L
`results/layer3_v2/checkpoint_v_report.md` section 5; F1-F5 `E6` base and `results/revision/f7/report.md` section 4 and
6.1 (13-node levels); B1 / B2 `results/revision/f2/preregistration.json` `criteria` (the bands are built around the 2024
values 1.248 % and 7.885 kWh, so 2024 passing them is by construction). Secondary (descriptive) readings: every metric
with a 2024 interval is "consistent with 2024" in every F9 year except fault detection, whose "differs" is the
floating-point artefact of section 4.2.

## 5. G11 stress tests: seasonal-factor source and calendar (`PA1`; `G11`; full tables in `TB` section "G11")

Descriptive; no label read (`G11` `reads.passed` = true); no primary result changes. Measured on each year: maximum
DT loading K_p (unscaled; Layer 1 limit 1.5 pu) and at f = 1.387, relay pickup over the year's maximum head current, and
the thermal event counts (main / table_e1, 98 / 120 degC, test origins).

### 5.1 Is the load-rescaling proxy good enough? (`G11` `years.<Y>.window_validation`)

| Year | Variant (ratio r on the window) | K_p max: power flow / proxy | max rel. K_p diff | max rel. head-current diff | Adequate (<= 2 %, fixed in `PA1`) |
|---|---|---|---|---|---|
| 2023 | `sldc_2024` (0.986) | 1.073 / 1.076 | 1.26 % | 1.12 % | yes |
| 2022 | `sldc_2024` (1.074-1.076) | 1.234 / 1.240 | 1.04 % | 1.29 % | yes |
| 2019 | `sldc_2024` (0.999-1.006) | 1.051 / 1.051 | 1.36 % | 1.32 % | yes |
| 2023 | `alpha_2.0` (1.293-1.309) | 1.485 / 1.420 | 4.35 % | 4.80 % | **no** |
| 2022 | `alpha_2.0` (1.265-1.267) | 1.470 / 1.460 | 2.12 % | 2.68 % | **no** |
| 2019 | `alpha_2.0` (1.295-1.295) | 1.386 / 1.357 | 3.02 % | 4.07 % | **no** |

By the fixed rule the proxy is adequate at the ratios of the `sldc_2024` windows (0.986-1.076) and **not adequate at
a = 2** (ratios 1.27-1.31 on the peak days). The error grows with |r - 1|. The full-year swaps contain days with ratios
between these two checked levels (`sldc_2024` 0.80-1.20, `fy_basis` 0.86-1.23, `G11` `.ratio_min` / `.ratio_max`), so
their values carry an error between the two measured levels. The calendar swap is a power flow and has no proxy error. There it under-predicts the peak loading and head current by up
to 4.4 % and 4.8 %: rescaling ignores the lower voltage and the tap changes at higher load. Sweep results for
a >= 1.5 are therefore approximate and optimistic. A limit that the proxy places at a = 2.5 may already fail near
a = 2 in a power flow.

### 5.2 Seasonal-factor source (`G11` `years.<Y>.seasonal.<variant>`; full-year values by proxy)

| Year | Variant | K_p max (pu) | K_p max at f | pickup / max head current | main 98 events (carry-over) | table_e1 98 events |
|---|---|---|---|---|---|---|
| 2023 | as run (calendar months of 2023) | 1.092 | 1.514 | 1.434 | 8 (3) | 112 |
| 2023 | `fy_basis` (FY 2022-23, the 2024 convention) | 1.005 | 1.393 | 1.564 | 17 (9) | 71 |
| 2023 | `sldc_2024` (FY 2023-24 rows) | 1.076 | 1.493 | 1.455 | 4 (1) | 79 |
| 2023 | `flat` | 0.857 | 1.188 | 1.882 | 0 | 16 |
| 2022 | as run | 1.153 | 1.599 | 1.517 | 21 (13) | 90 |
| 2022 | `sldc_2024` | 1.240 | 1.719 | 1.413 | 6 (3) | 85 |
| 2022 | `flat` | 0.847 | 1.174 | 1.885 | 0 | 25 |
| 2019 | as run | 1.048 | 1.454 | 1.488 | 26 (15) | 122 |
| 2019 | `sldc_2024` | 1.116 | 1.548 | 1.466 | 5 (1) | 80 |
| 2019 | `flat` | 0.828 | 1.148 | 1.881 | 0 | 24 |

`fy_basis` exists for 2023 only (2022 would need April-December 2021, an excluded year; 2019 would need April-December
2018, never transcribed; `G11` `years.<Y>.seasonal.fy_basis.note`). Every variant keeps annual household energy
(`energy_ratio` = 1 to 1e-12 in every row).

Pooled main 98 degC events over the three F9 years (gate 20; `TB` "Pooled ... per variant"):

| Variant | 2023 + 2022 + 2019 | Pooled | Gate |
|---|---|---|---|
| as run (each year's own factor) | 8 + 21 + 26 | 55 | pass |
| 2024 calendar (power flow) | 8 + 20 + 25 | 53 | pass |
| `sldc_2024` (2024 factor rows) | 4 + 6 + 5 | **15** | **fail** |
| `flat` (no factor) | 0 + 0 + 0 | **0** | **fail** |
| a = 0.5 | 0 + 6 + 8 | **14** | **fail** |
| a = 1.25 | 35 + 29 + 47 | 111 | pass |
| a = 1.5 | 154 + 60 + 90 | 304 | pass (approximate) |

Break points of the sweep (`G11` `years.<Y>.breaking_points_alpha`; proxy, approximate for a >= 1.5):

| Check | 2023 | 2022 | 2019 |
|---|---|---|---|
| K_p (unscaled) <= 1.5 pu (Layer 1 limit) | fails at a = 2.5 (1.678); 1.481 at a = 2 | fails at a = 2.5 (1.613); 1.460 at a = 2 | fails at a = 2.5 (1.521); 1.363 at a = 2 |
| K_p at f <= 1.5 pu | fails at a = 1 (the run itself) | fails at a = 1 (the run itself) | fails at a = 1.25 |
| pickup above max head current | fails at a = 2.5 (0.951) | holds to a = 2.5 (1.086) | holds to a = 2.5 (1.022) |

What changes with the seasonal-factor source:

- **The thermal event counts, and with them the pooled gate, depend on the seasonal factor.** With each year's own
  factor the pooled count is 55. With the 2024 rows it is 15, with no factor 0, and with half the seasonal amplitude
  (a = 0.5) 14: the gate fails in all three cases. The counts also do not follow peak loading alone. In 2022 the 2024
  rows raise the peak loading (1.153 to 1.240 pu) but cut main-set events from 21 to 6, so what matters is how the
  factor's monthly shape lines up with that year's hot spells. The gate passing (section 4.3) is therefore conditional
  on the SLDC calendar-month factor; it is not robust to the factor source.
- **The K_p-at-f limit check is not robust.** It flips with the factor source: 2023 passes with `fy_basis` (1.393) and
  2019 fails with `sldc_2024` (1.548).
- **Layer 1 loading limit and relay margin are robust over every swap** (largest swapped K_p 1.240 pu; pickup over max
  head current >= 1.413). In the proxy they break only at a = 2.5 (K_p 1.521-1.678 pu; pickup over max head 0.951 in 2023). Since the proxy
under-predicts by up to 4.4 % at a = 2, the real break may lie between a = 2 and 2.5, i.e. at about twice the year's
seasonal amplitude.

### 5.3 Calendar (`G11` `years.<Y>.calendar`; full-year power flow, paired: same streams, weather and factor)

| Year | Days whose type changes | Acceptance with energy identity | Max DT loading (acceptance) own -> 2024 calendar | K_p at f own -> 2024 calendar | pickup / max head own -> 2024 | main 98 own -> 2024 | table_e1 98 own -> 2024 | head energy (MWh) own -> 2024 |
|---|---|---|---|---|---|---|---|---|
| 2023 | 194 | pass | 1.097 -> 1.102 | 1.514 -> 1.522 | 1.434 -> 1.438 | 8 -> 8 | 112 -> 97 | 10,451.4 -> 10,402.3 |
| 2022 | 221 | pass | 1.159 -> 1.031 | **1.599 -> 1.423** | 1.517 -> 1.540 | 21 -> 20 | 90 -> 85 | 10,496.7 -> 10,499.9 |
| 2019 | 33 | pass | 1.053 -> 1.123 | **1.454 -> 1.550** | 1.488 -> 1.489 | 26 -> 25 | 122 -> 118 | 10,508.4 -> 10,512.0 |

Keys: `days_type_differs`, `acceptance.*`, `cal2024.kp_max_at_f_pu`, `.pickup_over_max_head`,
`.counts.<set>.98.test_origins`, `.head_energy_mwh`, against `years.<Y>.primary`; own-calendar acceptance from `LR<Y>`.
2019 changes few days because after February the 2019 weekdays fall on the same month-days as 2024's (2024 is a leap
year); 2023 and 2022 change about 200 days.

What changes with the calendar: Layer 1 acceptance, the relay margin and the main-set event counts barely move (pooled
55 -> 53, gate still passes). The **peak** loading moves by up to 0.13 pu (2022: 1.159 -> 1.031; 2019: 1.053 -> 1.123).
The K_p-at-f limit check flips in two of three years (2022 now passes, 2019 now fails). The calendar changes the
candidate sets, so the paired design re-draws the source day wherever a day's candidates changed. The movement of the
annual peak therefore measures day-selection variability on the few peak days as much as the calendar itself. Either
way, single-peak quantities (K_p max, the K_p-at-f check) are not stable at the 0.1 pu level from one simulated year to
another. Energy and event-count quantities are stable.

### 5.4 Not stress-tested

Fault detection, C1, Jokar and balance under the variants (they need labels of the varied data; `PA1` section 3.3).
The fault-network checks that depend on load (pickup margin) and the Layer 1 checks are covered above.


## 6. Negative and limiting results

1. **Independence is limited** (section 1): the four years share the 56 eMARC source households (2018 to Feb 2020 days),
   the feeder, placement, meters, SGCC identities and offline pattern. "Holds in each of four simulated years" is not
   evidence about other feeders, other populations or measured multi-year load.
2. **Thermal events are mostly carry-over.** The pooled gate passed on count (55), but 31 of the 55 main-set events are
   already crossing at the forecast origin; on the 24 carry-over-free events the deterministic forecasters detect 5
   (persistence) and 2 (previous week). The F9 years do not give evidence of useful day-ahead thermal alerts; they
   confirm F5b's finding with the load as well as the weather varying.
3. **The alert scale exceeds the 1.5 pu limit in two years** (2023: 1.514 pu, 2022: 1.599 pu at f = 1.387). The
   f = 1.387 stress scale was fitted to 2024's peak; in heavier years it drives the DTs above the IS 2026-7 normal cyclic
   limit. Reported, f not changed.
4. **Relay pickup margin is load-year dependent**: pickup over the year's maximum head load current 1.434 (2023) to
   1.517 (2022), against 1.478 (2024, approximate). It stays above 1 in every year, with no fault-detection consequence
   here; the margin is thinner in heavier years.
5. **Detector point values move between years** (Jokar update macro AP 0.441-0.511, C1 macro AP 0.281-0.303), all
   inside the 2024 intervals; precision at the 1 % budget is lower than 2024 in every year for both detectors (Jokar
   0.453-0.458 vs 0.490; C1 0.209-0.223 vs 0.251), each still inside the 2024 interval where one exists.
6. **Jokar is the circular (seen-attack) fold only**, not the Phase 4b leave-one-attack-out primary; no pre-registered
   pass / fail exists for the detector APs (`PR` deviation 2).
7. **Balance is bottom-up only** (no head-netted estimates, no ideal meters; `PR` deviation 3). LV outage location is not
   run (`PR` deviation 4).
8. **The LSTM is not run** (no stored weights; `PR` deviation 1).
9. **Seasonal-factor basis differs from 2024** (calendar months vs FY 2023-24) and the two older-source shortcuts of `PR`
   section 2 remain (2022 Jan-Mar SLDC integer chart labels; 2022 and 2019 DoPT O.M.s from Wayback captures of the
   official servers). Section 5 measures how much the factor basis and the calendar matter.
10. **Thermal results depend on the seasonal-factor assumption (G11).** The pooled thermal gate passes with each year's
    own SLDC factor (55) but would fail with the 2024 rows (15), with half the seasonal amplitude (14) or with no factor
    (0). The thermal event counts of F9 are conditional on that modelling choice. They are not a property of the
    feeder that holds across plausible factor sources.
11. **Peak-loading quantities vary at the 0.1 pu level** between simulated variants of the same year (calendar swap:
    2022 1.159 -> 1.031 pu, 2019 1.053 -> 1.123 pu). Checks that hinge on one annual peak (K_p at f <= 1.5) are not
    stable; checks with a wide margin (1.5 pu Layer 1 limit, relay pickup) are.
12. **G11 covers load, limits and thermal counts only**; the fault and theft engines were not stress-tested under the
    variants (section 5.4). The sweep values at a >= 1.5 come from a proxy that under-predicts peaks by up to 4.4 %
    (section 5.1).

## 7. Deviations and run notes

1. **Amendment 1 (G11)** was added during the run, before any F9 label was read: commit a9069be at 16:56:21 IST (the
   amendment's own text says "about 17:30"; the commit time is the record), while the `load` group ran; the first label
   was opened at 21:34:28 with `head` = a9069be (`results/revision/f9/2023/labels_opened.json`). It adds stress tests
   only; nothing pre-registered changed.
2. **No bug was fixed during the run** and no stage was re-run; no year was scored twice (`scored_once.json` per year,
   `thermal_pool_once.json`).
3. **Timing projection was low**: the head-end archive took about 51 min per year with three in parallel (projected
   25-30 min) and Jokar 45-49 min per year (projected 31-36 min). The whole pre-registered run took 16:43-21:37 (about
   4 h 54 min, projected 4 h 15 min). The stop rule was not needed.
4. **Reading-rule artefact** for fault detection (section 4.2): left as written.
5. **Scorer key name**: `SC<Y>` `parts.faults.asserted.no_3ph_ll_no_trip` is computed from arc faults not cleared (frozen
   scorer code). The pre-registered check "no uncleared 3PH / LL fault" is settled by `simulated_clearing.not_cleared` = 0
   (no fault of any type uncleared) in every year.
6. The pre-registered deviations of `PR` section 3 (no LSTM, circular fold only, bottom-up balance only, no LV outage
   location, all 400 events scored, dry-run scratch labels read for the code path only) apply unchanged.
7. Engine-facing records are committed (`results/revision/f9/<Y>/*.json`); the large year folders
   `results/year_<Y>_f9/` are git-ignored. `LR<Y>` and `results/revision/f9/timings.json` are verbatim copies of their
   git-ignored sources, made by `scripts/revision_f9_report_tables.py records` (no label read).

## 8. Integrity record

| Step | When (IST, 30 Dec 2026) | Record |
|---|---|---|
| Pre-registration, tag `revision-f9-cp1` | 16:41:49 (commit time) | commit 7a14d8f |
| Load group started | 16:43:09 | `results/revision/f9/timings.json` |
| Amendment 1 (G11), tag `revision-f9-cp1-amend1` | 16:56:21 (commit time) | commit a9069be |
| Last engine stage finished (Jokar 2019) | 21:32:24 | `timings.json` |
| Labels opened / scored once: 2023 | 21:34:28 / 21:35:23 | `results/revision/f9/2023/labels_opened.json`, `scored_once.json` (`cp1_commit` 7a14d8f, `head` a9069be) |
| 2022 | 21:35:28 / 21:36:24 | same files under `2022/` |
| 2019 | 21:36:30 / 21:37:25 | same files under `2019/` |
| Thermal pool, once | 21:37:30 | `results/revision/f9/thermal_pool_once.json` |
| G11 job | 21:37:36-23:28:39 (after the scoring) | `results/revision/f9/g11.json`, `logs/g11_run.txt` |

