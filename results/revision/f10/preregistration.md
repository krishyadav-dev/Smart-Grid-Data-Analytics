# F10 pre-registration: rated-load (overload) alerting pooled over four simulated years (reviewer comment 2)

Technical record for the authors, not paper text. Branch `revision/f10-overload-alerts` (worktree
`D:\Projects\SmartGrid-wt\e2`), from `revision/integration` 2e2d621. Code tag `revision-f10-cp0` (9e2fbfa: event code,
LSTM harness, reproduction tolerance, committed before the 2024 re-run). This file and `preregistration.json`
(written by `scripts/revision_f10.py register`) are committed under tag `revision-f10-cp1` **before any F10 event count
or alert score is computed** and before the LSTM recipe is run on any F9 year. The scorer (`revision_f10.py score`)
refuses to run if this file, `preregistration.json` or `src/revision/f10_overload.py` differ from the cp1 tag, and runs
once (`scored_once.json`).

## 1. What is tested

E2 part 4 (decision D3) defined a target fixed by the nameplate, not by data: rated-load exceedance. In 2024 it had 8
test-origin event DT-days (`results/revision/e2/part4_rated_load.json` `events_test_origins`), below the 20-event
gate, so no precision / recall was reported. F9 built three more simulated years of the same feeder (2023, 2022, 2019).
F10 pools the four years for this target and scores the forecasters once.

This is **overload alerting at operating load**, not hot-spot alerting. On this feeder a 98 degC hot spot needs about
1.39x load (E2 part 1); that margin stays a finding and is not tested here.

## 2. Event, alert, gate (E2 part 4, unchanged)

- Event: a test-origin DT-day of the **unscaled** year data with K_hs = max over phases of K_p > 1.0 pu at any 15-min
  step, K_p = metered DT current / rated current (`thermal.load_factor`, `thermal.rated_current`). First crossing =
  start of the first such step. Code: `src/revision/f10_overload.py` `rated_first_cross_min` (same body as
  `scripts/revision_e2_thermal.py` `rated_first_cross_min`; tested equal, and on 2024 it gives E2's 8 events and E2's
  per-DT counts: `tests/revision/test_f10.py`).
- Alert: the day-ahead K_p forecast (issued 00:00 on D from data up to D-1 23:45) has K_hs > 1.0 pu at any step of
  day D. Detected = event and alert on the same DT-day. Forecast-only = alert on a DT-day without event. Lead time =
  00:00 to the reference first crossing, in hours.
- Gate: precision / recall / F1 / bootstrap only with >= 20 event DT-days in the set scored. Below it: counts only.
  Applied to the pooled set (primary), and separately to each year and to the carry-over-free sets: per-year rows
  always give TP / FP / FN counts; per-year precision / recall with Wilson intervals only where that year has >= 20
  events.

## 3. Years, inputs, test origins

| Year | Folder (passed explicitly) | Ambient | Test origins |
|---|---|---|---|
| 2024 | `results/year_2024_v2` | `data/era5/era5_t2m_delhi_2024_ist_15min.parquet` | 2024-05-01 .. 2024-12-30 (the E2 / v2 test origins; asserted equal to the stored forecasts' origins) |
| 2023 | `results/year_2023_f9` | `data/era5_years_f9/era5_t2m_delhi_2023_ist_15min.parquet` | 2023-05-01 .. 2023-12-30 |
| 2022 | `results/year_2022_f9` | same folder, 2022 | 2022-05-01 .. 2022-12-30 |
| 2019 | `results/year_2019_f9` | same folder, 2019 | 2019-05-01 .. 2019-12-30 |

Origin rule: 1 May to 30 Dec of the year, the month-days of the frozen `forecast.TEST_ORIGINS`
(`f9_thermal.origins_y`), 244 origins per year, 976 pooled. K_p per year from that year's metered DT currents
(`f9_thermal.load_inputs_y`). Dataset v1 is never read (`f10_overload.check_not_v1`).

## 4. Forecasters

| Name | 2024 | F9 years |
|---|---|---|
| persistence | K_p(D-1) (equals the stored array, asserted) | K_p(D-1) of the year |
| seasonal naive (previous week) | K_p(D-7) (equals the stored array, asserted) | K_p(D-7) of the year |
| LSTM (seed mean, primary LSTM row) | stored v2 test forecasts `results/layer3_v2/thermal/forecasts_test.npz` `lstm` (read only), as E2 | frozen recipe re-run on the year (below) |
| LSTM seeds 20261028 / 29 / 30 | stored `lstm_seed_*` | re-run seeds; descriptive only |

The LSTM without temperature is not scored (not in the F10 forecaster list).

**LSTM recipe re-run.** No trained weights were saved (`forecast.train` keeps the best state in memory only). The
frozen method includes its training, so it is re-run per F9 year, as the Jokar SVM was per year in F9:
`src/revision/f10_lstm.py` `run_recipe` calls the `cmd_test` 'lstm' branch helpers of `scripts/run_layer3_thermal.py`
(`forecast_inputs`, `train_seeds`, `frozen()` = `config/layer3_thermal_params_v2.yaml` `lstm`: residual, 2 x 64,
lookback 672, horizon 96) and the frozen `src/analytics/forecast.py` (Adam 1e-3, batch 256, <= 50 epochs, patience 5,
seeds 20261028/29/30, seed mean). One training round per month of origins (first origin of the month); training
targets from day 2 of the year to 15 days before that origin, early stopping on the 14 days before it; ERA5
temperature channels of the year standardised on the round's training samples. The one year-dependent value is
`forecast.DATA_START` (frozen 2024-01-02, day 2 of the year): set to Y-01-02 for the run and restored after
(`f10_lstm.data_start`; the module file is not edited). No tuning, no size selection, no change. Runs on the GPU one
year after another (heavy queue).

## 5. Reproduction check of the recipe (2024), tolerance fixed in cp0

`revision_f10.py repro` re-runs the recipe on 2024 and compares with the stored forecasts: per seed and seed mean, the
K_p difference (max abs, RMSE, share exactly equal) and the hot-spot RMSE (main set, all 96 steps, against the frozen
`reference_main.npz`) and the paired-bootstrap gain persistence - LSTM (`evaluate.paired_bootstrap`, frozen seed).
Tolerance (constants in `scripts/revision_f10.py`, committed in cp0 before the run): pass if (T1) |seed-mean hot-spot
RMSE - 1.430278 K| <= 0.02 K (`results/layer3_v2/thermal/summary.json` `metrics.main.models.lstm.hot_spot.pooled.all_96.rmse`)
and (T2) the re-run gain point lies inside the frozen interval [0.0729, 0.1329] K
(`metrics.main.bootstrap.rmse_persistence_minus_lstm_k.ci95`). If it fails, every F9-year LSTM row is labelled "recipe
re-run, not reproduced". The 2024 pooled LSTM rows always use the stored forecasts, not the re-run. The result of the
check is recorded in `preregistration.json` `lstm_reproduction_result` (it is a check of the method, not an F10 score).

## 6. Primary version and carry-over

Event DT-days whose reference K_hs is above 1.0 pu already in the first 15-min step (first crossing < 15 min, 00:00 to
00:15) are counted separately (as F5b / F9 did for hot spots). The carry-over-free version removes those DT-days from
scoring (from TP and FN; an alert on them is not counted as FP).

**Primary = all events.** Reason: for this target the forecast of step 0 is a K_p forecast from data up to D-1 23:45;
it does not start from the observed 00:00 value (the hot-spot trajectory did start from the reference thermal state at
00:00, which made carry-over hot-spot events trivial to detect). An overload already present at 00:00 is therefore not
detected for free. The carry-over-free version is reported next to the primary in every table.

## 7. Metrics and reading rule

- Per year and pooled, per forecaster, both versions: events, TP, FP, FN, alerts; precision and recall with Wilson 95 %
  intervals (`evaluate.wilson`); F1 = 2TP / (2TP + FP + FN); lead time mean / median / min / max (h).
- Comparison (pooled, only if the gate passes for that version): LSTM vs persistence and LSTM vs seasonal naive, paired
  cluster bootstrap. Cluster = origin day (a day carries all 13 DTs, as `evaluate.paired_bootstrap`); days resampled
  with replacement within each year (stratified by year); 2,000 resamples, seed 20261231; the same resamples for both
  models; 2.5-97.5 percentiles of F1(LSTM) - F1(X) (primary) and recall(LSTM) - recall(X) (secondary).
- Reading: "LSTM shown better than X" only if the lower bound of the F1-difference interval is > 0; "shown worse" only
  if its upper bound is < 0; otherwise "not shown different". A recall interval that excludes 0 is reported as such
  (secondary) and does not by itself support "better". Single seeds: descriptive, no bootstrap.
- If the pooled count is < 20: counts only (events per year and DT; detected and forecast-only per forecaster); no
  precision, recall, F1 or bootstrap.

## 8. Independence limits (as F9 section 1)

The four years are four calendar years of the same feeder and the same 5,824 simulated households built from the same
56 Pune eMARC source households. They are independent draws of weather, calendar, seasonal level and day choice, not
independent samples of household behaviour, feeder or network. Pooling them gives more events of the same feeder, not
evidence from other feeders.

## 9. Order and stop rule

cp0 code and tolerance -> 2024 reproduction run -> this pre-registration (cp1) -> LSTM recipe on 2023, 2022, 2019 (one
heavy-queue job, years in sequence on the GPU) -> `score` once -> `tables`, report, cp2. Time stop: at 05:00 IST on
31 Dec whatever is done is reported as it stands; a stage is never stopped or repeated because of a result.

## 10. Reproduction result (run before this file was committed; method check, not an F10 score)

`results/revision/f10/repro_2024.json`: `verdict.passed` = true, label "reproduced". The re-run seeds and seed mean are
bit-identical to the stored forecasts (`k_difference_rerun_minus_stored.<series>.max_abs` = 0.0,
`share_exactly_equal` = 1.0); `hot_spot_rmse_k.lstm.diff` = 0.0. The heavy-queue job's Python process exited with code
0xC0000409 at interpreter teardown after writing the file (the same CUDA teardown crash E2 recorded,
`results/revision/e2/report.md` section 7 item 5); the file is complete.
