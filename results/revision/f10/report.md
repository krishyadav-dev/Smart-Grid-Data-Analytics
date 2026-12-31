# F10: rated-load (overload) alerting pooled over four simulated years (reviewer comment 2)

Technical report for the authors (not paper text). Package F10 of the paper-1010 revision. Branch
`revision/f10-overload-alerts` (worktree `D:\Projects\SmartGrid-wt\e2`), from `revision/integration` 2e2d621.
Tags: `revision-f10-cp0` (9e2fbfa, code and reproduction tolerance), `revision-f10-cp1` (152769a, pre-registration and
2024 reproduction), `revision-f10-cp2` (this report).

## Short names

| Short name | File |
|---|---|
| `PR` | `results/revision/f10/preregistration.md` (+ `preregistration.json`, tag `revision-f10-cp1`) |
| `RP` | `results/revision/f10/repro_2024.json` (LSTM recipe re-run on 2024 vs the stored forecasts) |
| `SC` | `results/revision/f10/scored.json` (the one scoring; `scored_once.json` beside it) |
| `DS` | `results/revision/f10/descriptive_after_results.json` (after results, descriptive) |
| `TB` | `results/revision/f10/report_tables.md` (every table below, generated from `RP` and `SC` by `revision_f10.py tables`) |
| `RS` | `results/revision/f10/results.json` (headline numbers, each with file + key) |
| `LR<Y>` | `results/revision/f10/<Y>/lstm_run.json` (LSTM recipe run of F9 year Y) |
| `E2P4` | `results/revision/e2/part4_rated_load.json` (2024 result of record for this target) |

## 0. Findings in brief

1. **LSTM recipe reproduced exactly.** Re-running the frozen v2 LSTM recipe on 2024 gives forecasts bit-identical to
   the stored test forecasts: `RP` `k_difference_rerun_minus_stored.<lstm | lstm_seed_*>.max_abs` = 0.0 and
   `share_exactly_equal` = 1.0 for the seed mean and each seed; hot-spot RMSE 1.430278 K re-run = frozen
   (`RP` `hot_spot_rmse_k.lstm.diff` = 0.0); gain persistence - LSTM 0.1007 K [0.0729, 0.1329] re-run = frozen
   (`RP` `gain_persistence_minus_lstm_k`). Pre-stated tolerance passed (`RP` `verdict.passed` = true). Every round's
   best validation MSE and best epoch equal the frozen run's (`TB` "Best validation MSE").
2. **Event counts.** Test-origin overload event DT-days (K_hs > 1.0 pu, unscaled): 2024 **8**, 2023 **11**, 2022 **1**,
   2019 **4**; pooled **24** (`SC` `years.<Y>.events_test_origins`, `pooled.events_test_origins`). The pooled gate of
   20 is passed (`SC` `pooled.gate_passed` = true), so precision / recall were computed (pooled only; no single year
   reaches 20). None of the 24 events is a carry-over event (`SC` `pooled.events_carryover_first_15min` = 0), so the
   carry-over-free version equals the primary.
3. **No forecaster alerts usefully on this target.** Pooled recall: persistence 0/24 = 0.000 [0.000, 0.138], previous
   week 3/24 = 0.125 [0.043, 0.310], LSTM (seed mean) 0/24 = 0.000 [0.000, 0.138] (Wilson 95 %; `SC`
   `pooled.models.<m>.all_events.recall`). Precision 0/24, 3/24, 0/27. The LSTM is **not shown different** from
   persistence (F1 difference 0.000 [0.000, 0.000]) or from previous week (F1 difference -0.125 [-0.286, 0.000])
   (`SC` `pooled.bootstrap.all_events.lstm_vs_<m>.f1_lstm_minus_<m>`).
4. **What this means for comment 2.** With 24 rated-load events the target is now scorable, and the answer is negative:
   the day-ahead forecasters, the LSTM included, do not anticipate these short morning overloads. This is overload
   alerting at operating load, **not** hot-spot alerting; the hot-spot margin (98 degC needs about 1.39x load, E2
   part 1) stays a finding.

## 1. What was done

| Step | Command | Output | When / commit |
|---|---|---|---|
| Code, tests, reproduction tolerance | - | `src/revision/f10_overload.py`, `src/revision/f10_lstm.py`, `scripts/revision_f10.py`, `tests/revision/test_f10.py` | cp0 9e2fbfa, before any run |
| 2024 recipe reproduction (heavy queue `f10-repro`, CUDA) | `repro` | `RP`, `log_repro.txt` | 433.4 s training (`RP` `run.elapsed_s`), before cp1 |
| Pre-registration | `register` | `PR` | cp1 152769a, before any F10 count or score and before the F9-year LSTM runs |
| LSTM recipe on 2023, 2022, 2019 (heavy queue `f10-lstm`, one job, years in sequence on the GPU) | `lstm --years 2023 2022 2019` | `LR<Y>`, `<Y>/lstm_forecasts.npz` (git-ignored), `log_lstm.txt` | 497.5 / 398.8 / 399.6 s (`LR<Y>` `elapsed_s`), 1,305 s job |
| Counting and scoring, once | `score` | `SC`, `scored_once.json`, `log_score.txt` | 01:31:26-01:31:29 IST, HEAD = cp1 commit (`scored_once.json` `head`) |
| Tables, headline file | `tables`, `collect` | `TB`, `RS` | after scoring |
| After results, descriptive | `describe` | `DS` | decided after `SC` was written; not pre-registered |

Both GPU jobs' Python processes exited with code 0xC0000409 at interpreter teardown after their last output was written
(the CUDA teardown crash recorded in E2, `results/revision/e2/report.md` section 7 item 5). All npz files were checked
for shape (244, 96, 39) and no NaN per series, and no seed diverged (`LR<Y>` `diverged_seeds` = []).

## 2. Design (from `PR`, unchanged)

- Event (E2 part 4, decision D3): test-origin DT-day of the **unscaled** year data with K_hs = max over phases of K_p
  > 1.0 pu at any 15-min step; K_p = metered DT current / rated current. Alert: forecast K_hs > 1.0 pu at any step of
  the day. Detected = event and alert on the same DT-day; lead time = 00:00 to the reference first crossing.
- Years and origins: 2024 (`results/year_2024_v2`) and the F9 years 2023, 2022, 2019 (`results/year_<Y>_f9`), each with
  its own metered DT currents and ERA5 ambient; test origins 1 May - 30 Dec of each year, 244 per year, 976 pooled.
- Forecasters: persistence K_p(D-1), previous week K_p(D-7), LSTM seed mean (primary LSTM row) and seeds. 2024 LSTM =
  the stored v2 test forecasts (`results/layer3_v2/thermal/forecasts_test.npz`, read only), as in E2; F9 years = the
  frozen recipe re-run on that year (section 3).
- Primary = all events; carry-over-free reported beside it (reason in `PR` section 6).
- Gate 20 event DT-days; paired cluster bootstrap (origin days within year, 2,000 resamples, seed 20261231) of the F1
  difference (primary) and the recall difference (secondary); "LSTM shown better" only if the F1 interval's lower
  bound is > 0.

Check against E2: the 2024 slice of `SC` reproduces `E2P4` exactly: 8 events with the same per-DT counts
(dt_611_1 4, dt_634_1 2, dt_652_1 1, dt_692_1 1); detected / forecast-only persistence 0 / 8, previous week 1 / 7,
LSTM 0 / 8, seeds 0 / 8, 0 / 8, 0 / 10 (`SC` `years.2024.models.<m>.all_events.detected`,
`.forecast_only_dt_days`; `E2P4` `models.<m>.detected`, `.forecast_only_dt_days`).

## 3. LSTM: why re-run, and the reproduction check

No trained weights were saved (`forecast.train` keeps the best state in memory only), so the LSTM cannot be applied to
the F9 years as a fitted model. The frozen method includes its training: residual, 2 x 64, lookback 672, horizon 96,
Adam 1e-3, batch 256, <= 50 epochs with patience 5, seeds 20261028/29/30 averaged, one training round per month of
test origins, training targets from day 2 of the year to 15 days before the round's first origin, early stopping on
the 14 days before it, ERA5 temperature channels of the year standardised on the round's training samples. F10 re-runs
it per year through the frozen helpers (`src/revision/f10_lstm.py`). The only year-dependent value is
`forecast.DATA_START`, set to Y-01-02 for the run and restored after (frozen value 2024-01-02; the module file is not
edited). No tuning, size selection or change.

Reproduction on 2024 (`RP`, tolerance fixed in cp0): pass required |seed-mean hot-spot RMSE - 1.430278 K| <= 0.02 K
and the re-run gain inside the frozen interval [0.0729, 0.1329] K.

| Series | K_p max abs diff (`RP` `k_difference_rerun_minus_stored.<s>.max_abs`) | Hot-spot RMSE re-run / frozen (K) (`RP` `hot_spot_rmse_k.<s>`) |
|---|---|---|
| LSTM seed mean | 0.0 | 1.4303 / 1.4303 |
| seed 20261028 | 0.0 | 1.4349 / 1.4349 |
| seed 20261029 | 0.0 | 1.4339 / 1.4339 |
| seed 20261030 | 0.0 | 1.4424 / 1.4424 |
| persistence (sanity) | - | 1.5309 / 1.5309 |
| previous week (sanity) | - | 2.2045 / 2.2045 |

Gain persistence - LSTM: re-run 0.1007 [0.0729, 0.1329] K = frozen (`RP` `gain_persistence_minus_lstm_k.rerun`,
`.frozen`). Verdict: **reproduced** (`RP` `verdict.label`). The re-run is bit-identical, not just within tolerance:
`forecast.train` sets `cudnn.deterministic = True`, and on this machine and driver the training is deterministic. So
the F9-year LSTM rows carry the label "recipe re-run (2024 reproduction passed)" (`SC` `lstm_label`).

F9-year runs: one seed in one round stopped near the epoch cap (2023-07, seed 20261029, best epoch 49 of at most 50;
`LR2023` `rounds.2023-07.seeds.20261029.best_epoch`); this is inside the frozen recipe and was not changed.

## 4. Events (`SC` `years.<Y>`; `TB` "Events per year", "Events per DT")

| Year | K_hs max of the year (pu) | Events (test origins) | Carry-over (first 15 min) | Distinct days | DTs (events) |
|---|---|---|---|---|---|
| 2024 | 1.076 | 8 | 0 | 6 | dt_611_1 4, dt_634_1 2, dt_652_1 1, dt_692_1 1 |
| 2023 | 1.092 | 11 | 0 | 8 | dt_611_1 6, dt_634_1 3, dt_692_1 2 |
| 2022 | 1.153 | 1 | 0 | 1 | dt_611_1 1 |
| 2019 | 1.048 | 4 | 0 | 4 | dt_611_1 4 |
| pooled | - | **24** | 0 | - | dt_611_1 15, dt_634_1 5, dt_692_1 3, dt_652_1 1 |

Keys: `k_hs_max_pu_year`, `events_test_origins`, `events_test_origins_carryover_first_15min`, `distinct_event_days`,
`events_test_origins_per_dt`. Every year has the same count on the whole year without day 1
(`events_year_without_day1`), so no event falls in January to April. Pooled gate: passed, 24 >= 20 (`SC`
`pooled.gate_passed`); carry-over-free also 24 (`pooled.gate_passed_carryover_free`). No single year reaches 20, so
per-year rows give counts only.

All 24 events are July to September (`SC` `years.<Y>.event_list`), with the first crossing between 06:00 and 09:15
(`first_cross_min` 360-555) and peaks of 1.000-1.153 pu; 4 of 13 DTs carry all events, dt_611_1 15 of 24. The 2022
year maximum (1.153 pu) is one DT-day (2022-09-11, dt_611_1). The event count does not follow the year's peak: 2022
has the highest peak and the fewest events.

## 5. Alerts (`SC` `pooled.models.<m>.all_events`; `TB` "Alerts, pooled")

Primary version, all events (identical to carry-over-free here, since there are no carry-over events):

| Forecaster | Events | TP | FP | FN | Precision [Wilson 95 %] | Recall [Wilson 95 %] | F1 | Lead time median (range) h |
|---|---|---|---|---|---|---|---|---|
| persistence | 24 | 0 | 24 | 24 | 0/24 = 0.000 [0.000, 0.138] | 0/24 = 0.000 [0.000, 0.138] | 0.000 | - |
| previous week | 24 | 3 | 21 | 21 | 3/24 = 0.125 [0.043, 0.310] | 3/24 = 0.125 [0.043, 0.310] | 0.125 | 7.50 (7.50-7.75) |
| LSTM seed mean | 24 | 0 | 27 | 24 | 0/27 = 0.000 [0.000, 0.125] | 0/24 = 0.000 [0.000, 0.138] | 0.000 | - |
| LSTM seed 20261028 | 24 | 1 | 28 | 23 | 1/29 = 0.034 [0.006, 0.172] | 1/24 = 0.042 [0.007, 0.202] | 0.038 | 7.50 |
| LSTM seed 20261029 | 24 | 0 | 26 | 24 | 0/26 = 0.000 [0.000, 0.129] | 0/24 = 0.000 [0.000, 0.138] | 0.000 | - |
| LSTM seed 20261030 | 24 | 0 | 27 | 24 | 0/27 = 0.000 [0.000, 0.125] | 0/24 = 0.000 [0.000, 0.138] | 0.000 | - |

Per year (`SC` `years.<Y>.models.<m>.all_events`, counts only): detections come from previous week in 2024 (1 of 8)
and 2023 (2 of 11), and from LSTM seed 20261028 in 2023 (1 of 11); none in 2022 or 2019 for any forecaster.

Paired cluster bootstrap (`SC` `pooled.bootstrap.all_events`; 976 origin-day clusters in 4 strata, 2,000 resamples):

| Comparison | F1 difference [95 %] (primary) | Recall difference [95 %] (secondary) | Reading |
|---|---|---|---|
| LSTM - persistence | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | not shown different |
| LSTM - previous week | -0.125 [-0.286, 0.000] | -0.125 [-0.310, 0.000] | not shown different |

Both forecasters in the first row have zero true positives in every resample, hence the degenerate interval. In the
second row the upper bound is exactly 0, so "shown worse" (upper bound < 0) does not apply under the pre-registered
rule; previous week is not shown better either (no test of that direction was pre-registered beyond this interval).

## 6. After results, descriptive (`DS`; decided after `SC` was written; not a pre-registered result)

- Forecast K_hs peak on the 24 event DT-days (`DS` `pooled_forecast_peak_on_event_dt_days_pu`): median 0.842 pu
  (persistence), 0.862 (previous week), 0.847 (LSTM seed mean); maximum 0.966, 1.063, 0.990; DT-days with a forecast
  peak >= 0.95 pu: 1, 5, 2 of 24. The forecasts are not near misses in general: they sit about 0.15 pu below the rating
  on event days.
- Every forecast-only alert of persistence is on the day after an event of the same DT (`DS`
  `years.<Y>.persistence_forecast_only_day_after_event_same_dt` = 8, 11, 1, 4, equal to
  `persistence_forecast_only`). The events are isolated single-day peaks, so persistence alerts one day late every
  time; E2 had noted the same in 2024 (previous-day maximum 0.69-0.92 pu on every event day, `results/revision/e2/report.md`
  section 6).

## 7. What this does and does not show for reviewer comment 2

Shows:
- Rated-load exceedance (K_hs > 1.0 pu, a nameplate threshold not chosen from data) occurs at operating load on this
  feeder in each of the four simulated years (8, 11, 1, 4 test-origin DT-days), enough when pooled (24) to pass the
  pre-registered gate.
- On this target none of the day-ahead forecasters is useful: recall 0/24 for persistence and the LSTM, 3/24 for
  previous week, with Wilson upper bounds of 0.138 to 0.310. The LSTM is not shown different from either baseline.
- The LSTM used is the frozen recipe, reproduced bit-identically on 2024.

Does not show:
- Anything about hot-spot (98 / 120 / 140 degC) alerting. F10 is overload alerting at operating load, a different
  target. The hot-spot margin (the first 98 degC DT-day needs about 1.39x load, E2 part 1) remains a finding of E2 and
  F9, not something F10 tests.
- That alerting would fail or succeed on other feeders, or on real metered DT currents: same feeder, same households.
- Whether a forecaster built for peaks (for example a quantile or peak-targeted model) would do better: not run, not
  pre-registered.

## 8. Limitations and independence (as F9 section 1)

- The four years are four calendar years of the **same** feeder with the **same** 5,824 simulated households built from
  the **same** 56 Pune eMARC source households (2018 to February 2020). They are independent draws of weather,
  calendar, seasonal level and day choice, not independent samples of household behaviour, feeder or network. The 24
  pooled events are 24 events of one feeder; 15 of them on one DT (dt_611_1).
- 24 is just above the gate of 20; Wilson intervals are wide (recall upper bounds 0.138-0.310).
- Events cluster in July to September mornings; on 976 origin days and 13 DTs (12,688 DT-days) they are rare
  (24 / 12,688), so precision is dominated by how often a forecaster alerts at all.
- The LSTM temperature input is the actual ERA5 temperature of day D (decision V-c, an idealised perfect weather
  forecast), as frozen.
- 2024 LSTM rows use the stored v2 test forecasts, not the re-run (they are identical, `RP`).

## 9. Deviations and run notes

1. The LSTM without temperature (`lstm_no_temp`, the v2 ablation) is not scored; the task's forecaster list did not
   include it (`PR` section 4).
2. A cp0 commit (code and the reproduction tolerance) was added before the 2024 re-run so that the tolerance is on
   record before the run; the task named cp1 and cp2 only.
3. After cp1, `scripts/revision_f10.py` gained the `collect` and `describe` commands and the round-by-round table in
   `tables`. The scorer, the event code (`src/revision/f10_overload.py`) and the pre-registration were not changed after
   cp1 (the scorer checks the latter two against the tag; `scored_once.json` records HEAD = cp1 commit at scoring).
4. The `describe` output is after results, descriptive (section 6).
5. Two existing tests fail in this worktree for a missing dataset-v1 input, unrelated to F10:
   `tests/analytics/test_thermal.py::test_dt_parameters` and
   `tests/analytics/test_thermal_evaluate.py::test_true_current_check_is_zero_on_the_true_run` need
   `results/year_2024/dts.parquet` (v1 cache), which is absent here; F10 never reads v1.

## 10. Integrity record

- Frozen files not edited; guard PASS before every commit (`scripts/revision_guard.py check`).
- New logic only in `src/revision/f10_*.py` and `scripts/revision_f10.py`; outputs only in `results/revision/f10/`.
- Dataset v1 never used: year folders passed explicitly and checked (`f10_overload.check_not_v1`; test
  `test_year_folders_are_v2_or_f9`).
- Scored once (`scored_once.json`, started 2026-12-31T01:31:26, HEAD 152769a = cp1).
- Tests: `tests/revision/test_f10.py` 16 passed (reproduction harness, E2 event definition on 2024 = 8 events and E2
  per-DT counts, origin rule for the four years, carry-over rule, metrics and bootstrap, no-v1 paths); existing
  thermal / forecast / E2 tests: see the cp2 commit message. No full suite.
