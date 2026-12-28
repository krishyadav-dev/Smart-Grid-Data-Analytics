# F5 — thermal events with more weather years (reviewer comment 2; shortcomings S6, S7)

Technical report for the authors. Not paper text. Plan: `results/final/revision/revision_fix_plan.md` section F5;
decisions D7 (extension designed after the E2 results were seen, tested on fresh data, reported next to E2, which stays
the result of record) and D8 (2024 load with other years' weather) approved. Branch `revision/f5-thermal-years`
(worktree folder `SmartGrid-wt/e2`). Dataset v2 only.

Every number below is quoted from a committed file in `results/revision/f5/` as `file` `key` (the folder is left out).
Scripts: `scripts/revision_f5_era5_years.py` (ERA5 download and processing), `scripts/revision_f5_thermal_years.py`
(pre-registration, run, collect), `scripts/revision_f5_describe.py` (after results, descriptive).

## 0. Findings in brief

1. **P1 (S6) FAILED.** With the frozen thermal model, the v2 2024 load × f = 1.387 and the ERA5 temperature of each
   weather year 2015–2023, the pooled main-set (IS 1180) 98 °C test-origin event DT-days are **16**
   (`part1_counts.json` `pooled_2015_2023.main.98.test_origins`), below the pre-registered gate of 20
   (`P1_S6.passed` = false). As pre-registered, no alert was scored: the result is the counts only.
2. **P2 (S7) FAILED** on the count: after the carry-over fix (events must start ≥ 15 min after the 00:00 origin) the
   pooled main-set count is **15** (`P2_S7_count.pooled_main_98_start_after_15min`), below 20. The carry-over-free
   precision, recall and lead time are therefore not reported.
3. **G11 breaking point:** on the pre-registered f grid (1.20 … 1.387) the pooled main-set count never reaches 20
   (`part1_f_sweep.json` `smallest_grid_f_with_pooled_main_98_ge_gate` = null; 16 at f = 1.387). f = 1.387 is the
   largest scale within the 1.5 pu limit (E2), so more weather years do not rescue the gate within the loading limit.
4. Per weather year the main-set count is 1–4 against 8 for 2024 (`years.<year>.main.98.test_origins`); no year
   reaches 120 °C or 140 °C in either parameter set (`pooled_2015_2023.<set>.120/140.test_origins` = 0).
5. After results, descriptive (`descriptive_event_days.json`): the 16 pooled events fall on **5** calendar days only;
   **9** of them are the same day, 16 August, on dt_634_1 in every weather year — a load-driven event (scaled daily
   K_p max 1.493 pu) that occurs whatever the temperature (ambient max 30.5–36.7 °C). The 2024 June heatwave events
   (13–18 June, ambient max 43.9–45.6 °C) mostly vanish in the other years because no other year has the same heat on
   the same days as the 2024 load peak. The pooled count is not 16 independent events.
6. The 2024 pipeline check passed: the 2024 weather year through the F5 pipeline gives E2's 8 (main) and 85
   (table_e1) events (`part1_counts.json` `reproduction_2024`), and the ERA5 2024 re-processing check passed
   (section 2).

## 1. What was done, in order (including the interruption)

| Step | When (IST, 28 Dec) | Commit / file | Note |
|---|---|---|---|
| Pre-registration: design, event definition, gate, carry-over fix, scoring code, forecaster decision | written 14:50, committed 15:45:58 | 3acb00c, tag `revision-f5-cp1`; `preregistration.json` | before any weather-year temperature was converted or any weather-year run |
| Dry run of the run code on 2024 only (already-seen data, scratch folder; 2024 relabelled as a fake year) | 15:44 | outputs in the session scratchpad, not committed | reproduced E2's 8 / 85; the queue log shows its queue entry (f5-dry2024c) but no START line, so it was most likely run outside the queue (≈ 1 min of CPU) |
| Per-year CDS downloads (`download`) | 14:45–16:00 | `log_download.txt` | 2023 arrived (8 min); the others stayed queued ≈ 2 h; the CDS refused more jobs |
| Amendment 1: hourly values from the ERA5 point time-series dataset (R1b), validation rule stated | committed 16:03:47 | 582e246, tag `revision-f5-cp1a`; `preregistration_amendment_1.json`, `era5_timeseries_validation.json` | the file's own `written` field says 16:15, later than its commit; that field is wrong (the file cannot post-date its commit) |
| `convert`: 2015–2023 on the 2024 calendar | 16:03–16:04 | `data/era5_years/*.parquet` (git-ignored), `era5_years_meta.json` | input temperatures only; no thermal run |
| `f5-run` queued | 16:04 | `log_run.txt` first line | **never started**: the previous builder agent lost its API connection at ≈ 16:20 and the queue entry died with it (queue log 16:22:16) |
| Resume (this session): checks, records committed, reproduction check | 16:27:25 | fbc7be5 | see section 2 |
| `run` (heavy queue, 888 s) | 16:31:47–16:46:35 | `labels_opened.json` (16:31:52), `part1_counts.json`, `part1_f_sweep.json`, `log_run.txt` | the only run with the 2015–2023 weather years; gate failed, no scoring |
| After results, descriptive: event days; lock marker | 16:49 | `descriptive_event_days.json`, `scored_once.json` | `scored_once.json` records `alert_scoring_done` = false and locks the run against a later scoring |
| Headline numbers | — | `results.json` (`collect`) | file + key for every number |

No sealed draw existed before the resume: the "sealed set" of F5 is the nine ERA5 weather years, and the first thermal
run with them is the one recorded in `labels_opened.json` (one run, no repetition). `labels_opened.json`
`preregistration_commit` names 3acb00c (the commit that holds `preregistration.json`); the run itself used the code of
fbc7be5, in which the scoring and run code are unchanged since 3acb00c (only `revision_f5_era5_years.py` changed, in
582e246 and fbc7be5).

## 2. Weather years: source, processing and checks

**Source.** ERA5 2 m temperature (`2m_temperature`) at the grid point 28.50 N 77.25 E — the point of the frozen 2024
file (`data/era5/era5_meta.json`, 12.14 km from the T2 target; `era5_years_meta.json` `years.<y>.grid_point`). The
pre-registered route was the per-year request of `scripts/download_era5.py` (dataset `reanalysis-era5-single-levels`,
references R1) with only the year changed. Because those jobs stalled, amendment 1 took the hourly values from one
request to `reanalysis-era5-single-levels-timeseries` (R1b, "a regridded subset of the full ERA5 data set", nearest
grid point), 2014-12-31 00:00 to 2024-12-31 23:00 UTC, 87,696 hours. Job id and times:
`era5_timeseries_validation.json` `request`.

**Processing** (unchanged from `download_era5.convert`, generalised to any year): K − 273.15; UTC + 5:30 = IST (naive);
linear interpolation in time to 15-min IST steps; then aligned to the 2024 calendar by (month, day, time of day).
**29 February:** 2016 and 2020 use their own 29 Feb; in the seven non-leap years 29 Feb is filled with the 96 values
of 28 Feb of the same year [our choice] (`era5_years_meta.json` `years.<y>.feb29_filled_from_feb28`). 29 Feb lies outside
the test origins (1 May – 30 Dec), so the choice cannot affect an event count, only the thermal state carried forward.
Unit tests cover the leap / non-leap alignment (`tests/revision/test_f5_thermal_years.py`).

**Checks.**

| Check | Result | File `key` |
|---|---|---|
| Pre-registered 2024 reproduction, processing part: the frozen raw 2024 hours (`data/era5/raw`) re-processed with the F5 conversion equal the frozen parquet | bit-identical, timestamps identical | `era5_2024_reproduction.json` `a_frozen_raw_reprocessed_vs_frozen_parquet.bit_identical` = true |
| F5 conversion vs the frozen `download_era5.convert` on the same hours | bit-identical | `b_generalised_vs_frozen_convert_on_frozen_raw.bit_identical` |
| 2024 from the time-series route vs the frozen parquet | max 6.1e-5 °C, 0 steps above 1e-4 °C | `c_time_series_route_vs_frozen_parquet.max_abs_diff_c`, `steps_diff_gt_1e-4_c` |
| Time series vs the frozen raw hourly files (2023-12-31, 2024), 8,808 hours | max 6.1e-5 K | `era5_timeseries_validation.json` `comparisons.frozen_raw_2023-12-31_and_2024.max_abs_diff_k` |
| Time series vs the 2023 file downloaded in F5 by the per-year route, 8,760 hours | max 3.1e-5 K | `comparisons.f5_per_year_route_2023.max_abs_diff_k` |
| 2024 calendar alignment of 2024 is the identity | true | `era5_2024_reproduction.json` `d_calendar_identity_2024` |
| Year files on disk re-derived from the time-series file on resume | bit-identical (all nine years) | checked in this session before commit fbc7be5 (stated in its message; no JSON) |

The time-series differences are float32 rounding: 3.05e-5 K is one float32 step at 300 K (`float32_ulp_at_300k`); the
largest difference is two steps. The 2024 thermal run of F5 uses the frozen 2024 parquet, not the time-series copy.

**Not done:** the pre-registered form of the reproduction check was "2024 re-downloaded with the same per-year request".
That job stalled and was deleted (amendment 1). On resume a single 2024 per-year request was submitted again
(`log_download.txt`, job af25c36e…); it had not run when stopped (section 8). The checks above cover the same two questions
(is the processing the frozen processing; is the product the frozen product) on the frozen raw files and on the
2023 per-year re-download.

Input temperatures (descriptive of the inputs, not of any outcome; `era5_years_meta.json`): annual maximum 43.1–45.7 °C
in 2015–2023 against 46.5 °C in 2024 (`years.<y>.t2m_c.max`, `year_2024_frozen.max`); days with a maximum ≥ 45 °C: 7
in 2024, 2 in 2019, 0 in every other year (`days_max_ge_45c`).

## 3. Pre-registered design (summary of `preregistration.json`)

- **Thermal:** frozen `src/analytics/thermal.py`, `config/layer3_thermal_params_v2.yaml` through the E2 helpers
  (`scripts/revision_e2_thermal.py`, `run_layer3_thermal.py` with `set_dataset("v2")`); load
  `inp["k"] = inp["k"] * 1.387`; ambient `inp["ta"]` = the weather year; a full-year `thermal.reference_run` per
  weather year and parameter set from steady state at the first step (2024-01-01 is the warm-up day).
- **1.5 pu check:** f × metered K_p max = 1.387 × 1.0764 and f × true loading max = 1.387 × 1.081, both ≤ 1.5
  (`preregistration.json` `thermal.limit_check`; the load is the same in every weather year).
- **Event:** a test-origin DT-day (244 origins, 1 May – 30 Dec on the calendar) whose reference θ_h exceeds the
  threshold at any 0.1-min sub-step. Primary: main set (IS 1180), 98 °C. Secondary: table_e1 98 °C; 120 / 140 °C.
- **Gate:** alert scoring only if the pooled 2015–2023 main-set 98 °C count ≥ 20; otherwise counts only.
- **Forecasters (decided before any run):** persistence, previous week, and the frozen v2 LSTM through its stored test
  forecasts × f. The frozen weights were not saved (`forecast.py` keeps the best state in memory;
  `results/layer3_v2/thermal` holds `forecasts_test.npz`, no checkpoint), so the LSTM cannot be applied to new inputs
  without retraining. The frozen pipeline uses temperature only as an LSTM input (a load predictor); since the load is
  the 2024 load in every weather year, the stored forecasts × f are the frozen model's forecasts of exactly the load
  simulated, and the weather year enters only the thermal step. **Not used**, because the gate failed.
- **Carry-over fix (S7):** DT-days whose reference crosses before 15 min after 00:00 are removed from scoring (neither
  event nor alert); cut sweep 15–480 min (G11).
- **Pass / fail:** P1 (S6) pooled main 98 ≥ 20; P2 (S7) pooled main 98 starting ≥ 15 min ≥ 20; R0 2024 reproduces
  E2's 8 / 85, else stop.
- **Caveat (stated in the pre-registration):** the 2024 load with another year's temperature breaks the load-weather
  link; this is a weather-sensitivity test, not a load forecast.

## 4. Results (pre-registered)

### 4.1 Event counts per weather year, f = 1.387

`part1_counts.json` `years.<year>.<set>.98.<key>`:

| Weather year | main 98 °C | of which first 15 min (carry-over) | starting ≥ 15 min | table_e1 98 °C | table_e1 first 15 min | main θ_h max on test origins (°C) |
|---|---|---|---|---|---|---|
| 2024 (E2's year, R0 check) | 8 | 4 | 4 | 85 | 33 | 102.02 |
| 2015 | 1 | 0 | 1 | 61 | 17 | 100.28 |
| 2016 | 1 | 0 | 1 | 59 | 16 | 102.00 |
| 2017 | 1 | 0 | 1 | 60 | 13 | 102.81 |
| 2018 | 2 | 0 | 2 | 67 | 17 | 101.75 |
| 2019 | 3 | 0 | 3 | 66 | 15 | 101.35 |
| 2020 | 1 | 0 | 1 | 66 | 18 | 102.02 |
| 2021 | 1 | 0 | 1 | 60 | 9 | 103.16 |
| 2022 | 4 | 1 | 3 | 74 | 19 | 102.66 |
| 2023 | 2 | 0 | 2 | 71 | 17 | 102.76 |
| **Pooled 2015–2023** | **16** | **1** | **15** | **584** | **141** | — |

Pooled: `pooled_2015_2023.main.98.test_origins` = 16, `.test_origins_carryover_first_15min` = 1,
`.test_origins_start_after_15min` = 15; `pooled_2015_2023.table_e1.98.test_origins` = 584,
`.test_origins_start_after_15min` = 443. θ_h max column: `years.<year>.main.theta_h_max_test_c`.
120 °C and 140 °C: 0 DT-days in every year and both sets (`years.<year>.<set>.120/140.test_origins`).
All main-set events are on dt_634_1 (`years.<year>.main.98.test_origins_per_dt`), plus one on dt_692_1 in 2024.

R0: `reproduction_2024` `passed` = true (`e2` = `f5` = main 8, table_e1 85).

### 4.2 Pass / fail

| Criterion | Pre-registered rule | Value | Result |
|---|---|---|---|
| R0 | 2024 through the F5 pipeline gives 8 / 85 | 8 / 85 (`reproduction_2024`) | PASS |
| P1 (S6) | pooled main 98 ≥ 20 | 16 (`P1_S6.pooled_main_98`) | **FAIL** |
| P2 (S7) | pooled main 98 starting ≥ 15 min ≥ 20 | 15 (`P2_S7_count.pooled_main_98_start_after_15min`) | **FAIL** |
| P3 (LSTM claim) | cluster-bootstrap CI of the F1 difference above 0 | not tested (no scoring) | — |

Consequence, as pre-registered: no precision, recall, lead time, McNemar or bootstrap on the weather years; no LSTM
claim. `scored_once.json` (`alert_scoring_done` = false) locks the weather years so they cannot be scored later under
this pre-registration. The table_e1 set has 584 events, but the pre-registered gate is on the main set; scoring
table_e1 now would be a design change after the results and was not done.

### 4.3 G11 sweeps

**f sweep** (counts only; `part1_f_sweep.json` `pooled_2015_2023.main`):

| f | 1.20–1.32 | 1.33 | 1.34 | 1.35 | 1.36 | 1.37 | 1.38 | 1.387 |
|---|---|---|---|---|---|---|---|---|
| pooled main 98 °C, 2015–2023 | 0 | 4 | 7 | 9 | 10 | 12 | 13 | 16 |
| pooled table_e1 98 °C | 5 (1.20) … 168 (1.32) | 199 | 241 | 302 | 360 | 425 | 514 | 584 |

The gate is not reached at any grid value (`smallest_grid_f_with_pooled_main_98_ge_gate` = null); above 1.387 the true
loading exceeds 1.5 pu (E2). The sweep agrees with the main run at f = 1.387 (`consistency_at_alert_scale` = true).
Breaking point of the fix: the "more weather years" fix does not reach 20 main-set events at any scale within the loading
limit; the nine weather years give 16 events at f = 1.387, 4 short of the gate (E2's year is not pooled, by design).

**Leave one year out** (`leave_one_year_out_main_98`): 12–15; minimum 12 without 2022 (`leave_one_year_out_min`).
No single year carries the result; the gate fails in every case.

**Carry-over cut sweep:** pre-registered for the scoring only; not run because there was no scoring. The counts by
start time are in table 4.1 (1 of the 16 pooled events starts in the first 15 min).

## 5. After results, descriptive (not pre-registered)

`descriptive_event_days.json` (written after the gate failed; label in the file). Main set, 98 °C:

| Calendar day | Weather years with an event (2015–2023) | n | dt_634_1 scaled K_p max (pu) | Ambient max on that day in those years (°C) |
|---|---|---|---|---|
| 13 June | 2018, 2019, 2022, 2023 | 4 | 1.198 | 40.3–43.6 |
| 14 June | 2022 | 1 | 1.148 | 39.9 |
| 16 August | every year | 9 | 1.493 | 30.5–36.7 |
| 23 August | 2022 | 1 | 1.329 | 33.1 |
| 27 August | 2019 | 1 | 1.482 | 35.9 |

Keys: `pooled_2015_2023_by_calendar_day`, `years.<y>.events[*].ambient_max_c`, `.scaled_kp_max_pu`;
`distinct_calendar_days_2015_2023` = 5.

- **16 August is a load event.** dt_634_1 carries its highest scaled load of the year that day (1.493 pu) and crosses
  98 °C at about 07:50 (`first_cross_h` 7.79–7.88) with an ambient of only 30–37 °C. It counts in all nine years.
  Without it the pool has 7 events on 4 days.
- **The 2024 heatwave events depend on the 2024 heat coinciding with the 2024 load.** In 2024, 13–18 June had ambient
  maxima 43.9–45.6 °C (`ambient_max_on_2024_event_days_c.2024`). On the same calendar days the other years were mostly
  cooler (`ambient_max_on_2024_event_days_c.<y>`), so the 2024 load peak of mid June meets lower temperatures. Only
  13 June (scaled K_p 1.198 pu, crossing at about 23:20) still produces an event, in 2018, 2019, 2022 and 2023
  (ambient max 40.3–43.6 °C), but not in 2017 although its maximum that day was 41.2 °C: the daily maximum alone does
  not decide (the crossing is late in the evening, so the evening temperature matters; not analysed further).
- This is the stated caveat made visible: with the load fixed to 2024, the weather years can only re-weight the 2024
  load peaks, and those peaks were (in reality) partly caused by the 2024 heat. A different year's heat on other days
  meets an ordinary load. The pooled count is therefore a weather-sensitivity count, and it is strongly clustered
  (5 calendar days), so even a pass at 20 would not have meant 20 independent events (the pre-registration's
  dependence note anticipated this).
- Only one pooled main-set event is a carry-over event (14 June 2022, crossing at 00:00); the 2024 carry-over events of
  E2 came from the six-day heatwave chain, which the other years do not reproduce.

## 6. Deviations from the pre-registration and from the task

1. **Retrieval route** (amendment 1, before any weather-year run): ERA5 point time series instead of per-year gridded
   requests; validated on overlapping hours (section 2).
2. **Reproduction check form:** the per-year 2024 re-download was replaced by the processing check on the frozen raw
   files plus the product checks (section 2), because the per-year 2024 job stalled. A new single 2024 request was
   submitted on resume (section 8).
3. **Code changed after the pre-registration commit, before the run:** `revision_f5_era5_years.py` only (amendment 1
   in 582e246; `check-processing`, `download --keys`, check2024 output renamed to `era5_2024_redownload_check.json` in
   fbc7be5). The run and scoring code were unchanged at the run.
4. **Code changed after the run:** `revision_f5_thermal_years.py` `collect` (headline keys for the new reproduction
   file and the descriptive file only); new `scripts/revision_f5_describe.py` (after results, descriptive) which also
   writes the `scored_once.json` lock. The pre-registration says `scored_once.json` is written when scoring finishes;
   with no scoring it is written as a lock with `alert_scoring_done` = false.
5. **Dry run outside the queue** (previous agent, ≈ 1 min CPU, 2024 data only): see section 1.
6. **Time stamp error** in `preregistration_amendment_1.json` `written` (16:15 vs commit 16:03:47): section 1.
7. **LSTM:** the task allowed the frozen LSTM "only if it can be applied without retraining". The pre-registration
   decided to use its stored test forecasts × f (no inference) with the reasoning in section 3. Because the gate failed,
   no forecaster was scored, so the decision had no effect on any reported number.

## 7. Limitations

- The 2024 load with 2015–2023 temperatures breaks the load-weather link (D8). The result is a weather-sensitivity
  test of the event count, not evidence about future years.
- One grid point, one load year, one network; ERA5 2 m temperature at 0.25° is a grid-cell value, not a substation
  ambient (as in v2).
- The pooled events share one load series: 9 of 16 are the same load day. Any interval computed on such a pool would
  overstate the information.
- E2's results stay the results of record. F5 shows that the shortage of main-set events in E2 is not specific to the
  2024 weather: under the IS 1180 parameters the v2 DTs reach 98 °C only on a handful of days at any load within
  1.5 pu, in every one of ten weather years.
- S7 (carry-over) is not resolved by F5: the pre-registered carry-over-free scoring could not run. E2's descriptive
  carry-over split remains the only evidence on it.

## 8. Open items

- The single 2024 per-year CDS request submitted on resume (job af25c36e…) was still queued ("accepted") after about
  35 min; the downloader was stopped and the CDS job deleted before this commit (`log_download.txt`, last line). The
  per-year 2024 re-download therefore does not exist. If wanted later: `python scripts/revision_f5_era5_years.py
  download --keys 2024` then `check2024` (writes `era5_2024_redownload_check.json`). It cannot change any F5 number:
  the 2024 thermal run uses the frozen file, and the weather years come from the validated time-series file.

## 9. Tests

`tests/revision/test_f5_thermal_years.py` (12: named stream, carry-over removal, P/R/F1, McNemar, cluster bootstrap,
gate and claim rule, input scaling, design constants vs E2, generalised conversion vs frozen convert, leap / non-leap
calendar alignment, request fields), `tests/revision/test_e2_thermal.py`, `tests/analytics/test_stage5_thermal.py`,
`tests/dashboard/test_results_v2.py`: 41 passed. No full suite. Guard PASS before each commit.
