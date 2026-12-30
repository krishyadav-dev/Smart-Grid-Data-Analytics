# F9 risk register (written before any F9 run code; paper revision F9, reviewer comment 6)

Package F9: three more simulated load years of the same Delhi 11 kV feeder (same network, same 5,824 households and
their eMARC sources, same placement and meters, frozen settings), each with its own ERA5 weather, Delhi holiday
calendar and weekdays, SLDC seasonal factor, theft draw and fault draw; every load-dependent engine re-run frozen.
Branch `revision/f9-load-years` (worktree `D:\Projects\SmartGrid-wt\e2`), started 30 Dec 2026 15:45 from
`revision/integration` 27a5249.  Technical record for the authors, not paper text.

Scale: L = likelihood, I = impact (H/M/L).  "Check" = the test or record that proves the mitigation works; every
check named here is either a test in `tests/revision/test_f9_*.py` or a key of a JSON written by an F9 script.

## A. Hard-coded 2024 in frozen code

| # | Risk | L / I | Mitigation | Check |
|---|---|---|---|---|
| A1 | `dataset_v2.YEAR_2024` (366 days) drives the Delhi day types, the Delhi temperature reindex, the seasonal factor's `year_days` and the household slice (`build_households_v2` i0) | H / H | Year-generic copies in `src/revision/f9_years.py` (`build_library_y`, `candidate_options_y`, `select_days_y`, `build_households_y`, `build_population_y`) that take `year_days` explicitly; line-for-line the frozen code apart from the year parameter | `test_f9_years.py::test_reproduces_frozen_2024_*`: on the 2024 inputs the copies give the frozen arrays exactly (library z, day types, factor, candidate rows, selection rows of all 5,824 households, population fingerprint sha256 of `results/year_2024_v2`) |
| A2 | `candidate_options` measures the +/-30-day window between the target day's POSITION in the year (0..365) and the source day's `doy_2024`; in a 365-day year every day after 28 Feb would be one position off | H / M | Target days are placed on the same 2024 month-day ring as the source days (`doy_2024(year_days)`), circular distance on 366 positions as frozen [our choice; identity on 2024] | test: on 2024 the target doy equals 0..365 (frozen behaviour); on 2023 1 Mar maps to position 60 (= 2024's 1 Mar) |
| A3 | 29 Feb: source days 2020-02-29 exist in the pool; candidate years 2023/2022/2019 have no 29 Feb | H / L | With A2 the 29 Feb source days stay candidates for days within 30 days (as in 2024); no target 29 Feb exists in a non-leap year (365 columns) | test: year arrays have 365 columns for 2023, 2022, 2019 |
| A4 | Seasonal factor: `generator_v2.seasonal_shares` reads the FY 2023-24 rows only | H / H | `seasonal_shares_y(pool_days, sldc_rows)` takes the 12 (calendar_year, month) rows; for 2024 the frozen FY 2023-24 rows; for year Y the 12 calendar months of Y from `data/delhi_sldc_monthly_f9.csv`; `seasonal_factor` / `mid_month_doy` are frozen and already take `year_days` | test: 2024 shares table and factor equal the frozen ones exactly; year-Y factor has len(year_days) values and the frozen normalisation (sum f E = sum E) holds to 1e-12 |
| A5 | Counts: `build_population_v2` recomputes the counts from the expected series and asserts the frozen ADMD anchor; in year Y the anchor differs | H / H | Counts are the frozen per-bus counts (5,824; same households); the recomputation and the anchor assertion run for 2024 only; year Y records its expected-series peak descriptively | test: year-Y population has the frozen per-bus counts; 2024 run keeps the assertion |
| A6 | Eligibility, feeder pool, offline mask: `sgcc.eligibility` / `build_pools` use the 2024 calendar mapping (`map_to_sgcc`, anchor 2015-01-05); 2019 would map outside the SGCC range | H / H | Eligibility and pools computed with the 2024 calendar exactly as frozen (same 5,824 SGCC identities); the offline mask of year Y = the frozen 2024 mask taken at each Y day's 2024 month-day position (deterministic, no random stream) [our choice] | test: year-Y feeder pool rows equal the 2024 ones; offline mask column for 1 Mar Y equals 2024's 1 Mar column |
| A7 | Delhi daily temperature file is 2024 only (`era5_t2m_delhi_2024_daily_ist.parquet`) | H / H | `scripts/revision_f9_era5.py` builds year-Y daily IST means with the frozen `download_era5.daily_mean_ist` and the 15-min IST series with F5's `to_ist_15min` (imported unchanged), native calendar | `results/revision/f9/era5_f9_meta.json` `passed` (overlap with the F5 file 0 hours > 1e-4 K; the route reproduces the frozen 2024 daily and 15-min files within 1e-4 degC) |
| A8 | Thermal ambient: `thermal.read_ambient()` reads the 2024 15-min file; `T.STEPS_2024` | H / H | F9 thermal driver passes year Y's 15-min ambient explicitly (F5 `year_inputs` pattern) and asserts its timestamps equal year Y's meter-frame steps (35,040) | dry-run record `dry_run.json` `thermal.ambient_timestamps_equal` |
| A9 | Fault event times: `faults.make_event_set` draws steps over `config.SIMULATION_YEAR` | H / H | Year-generic copy `make_event_set_y(net, year_steps, rng)` (frozen body, steps passed in); reproduction test on 2024 with stream `faults.events` gives the frozen event set | test: equals `results/faults_2024_v2/fault_events.parquet` columns kind/step/offset_s/bus/ftype/phases/rf_model |
| A10 | Theft onset / pick: `metering.assign_theft` draws onsets over `hh.days` (generic) but the Jokar / C1 / balance scripts carry 2024 cut-offs (July-December test, `2024-07-31` .. `2024-12-31`, January-June tuning) | H / H | Every cut-off is derived from year Y (`f"{Y}-07-31"` ...) in the F9 driver; the frozen engine functions take the dates as arguments | test: no literal `2024` in `src/revision/f9_*.py` / `scripts/revision_f9_*.py` outside the reproduction paths (grep test with an allow-list) |
| A11 | Holiday calendar: `load_holidays` merges every `delhi_*` list into one set | M / M | Year Y uses only `delhi_<Y>` from `config/revision_f9_holidays.yaml`; the Maharashtra source-day calendars come from the frozen file unchanged | test: Delhi set for Y has 17 dates, all in Y |

## B. Path defaults (v1 and 2024 leaking in)

| # | Risk | L / I | Mitigation | Check |
|---|---|---|---|---|
| B1 | Frozen scripts default to `results/year_2024_v2`, `results/layer3_v2/...` or v1 folders | H / H | F9 drivers pass every path explicitly; module-level constants of imported revision scripts are reassigned before use (never edited) | `test_f9_paths.py`: static scan of F9 sources for `year_2024` / `layer3/` (v1) / `results/year_2024/` outside an allow-list (frozen config files, the 2024 reproduction test); runtime guard `f9_paths.assert_f9_path()` on every write |
| B2 | A run reads the 2024 cache silently through a default argument | M / H | `f9_paths.ReadGuard`: every F9 driver records the files it opens through pandas/np readers in `reads.json` per stage; the stage fails if any path under `results/year_2024_v2` (other than the allow-listed frozen configs) or any v1 path appears | dry run records `reads.json`; test asserts the allow-list logic |
| B3 | Dataset v1 used by accident | L / H | Same scan; `simulation.build_population` (v1) is never imported by F9 code | grep test |

## C. Frozen files and integrity

| # | Risk | L / I | Mitigation | Check |
|---|---|---|---|---|
| C1 | A frozen file is edited (G10) | L / H | New code only in `src/revision/f9_*.py`, `scripts/revision_f9_*.py`, `tests/revision/test_f9_*.py`; data in new files | `scripts/revision_guard.py check` PASS before every commit |
| C2 | Frozen engine settings retuned on new years | L / H | Engines loaded from their frozen config files (`layer3_params_v2.yaml`, `relay.yaml`, `layer3_ntl_4b_frozen.yaml`, `layer3_ntl_params_v2.yaml` grid, thermal params); the only per-year fitting is what the frozen procedures fit themselves (Jokar SVM tuning on the year's January-June, as Stage 5) | pre-registration lists every file with sha256; drivers assert the sha256 at start |
| C3 | Random stream reused | M / H | New streams `revision.f9.<Y>.<what>` only; registry in `src/revision/f9_years.py STREAMS` | `test_f9_years.py::test_streams_new`: none of the names appears in any earlier script, config or results JSON (grep) and all are distinct |
| C4 | Label leakage: a label file read before the scoring step | M / H | Per year, labels (households.parquet thief columns, household_daily_labels, family/attack parameters, fault labels) are written into `results/year_<Y>_f9/sealed/` with sha256 in `sealed.json`; engine-facing files carry no label column; only `scripts/revision_f9_score.py` reads `sealed/`, once per year, writing `labels_opened.json` and `scored_once.json` with the cp1 commit | test: engine drivers never reference `sealed/` (grep); the scorer refuses a second run |
| C5 | Fault labels are the event set itself (types, buses), needed to simulate | H / M | The simulator needs them (as E6a); the ENGINE never sees them: only burst documents enter `fault_engine.run_batch`; the event table stays in `sealed/` and is read by the scorer only | grep test as C4 |

## D. Data transcription

| # | Risk | L / I | Mitigation | Check |
|---|---|---|---|---|
| D1 | Holiday dates misread from scans | M / M | Two readings at different resolutions (2019: two different copies); weekday printed beside each date checked | `test_f9_inputs.py::test_holiday_weekdays` (every date's weekday = printed weekday); 17 compulsory holidays per year |
| D2 | SLDC chart misread (overprinted labels, series colours swapped) | M / M | Text-layer values + visual reading; series years from the legends AND from a second official source (AR 2024-25 for FY 2023-24, AR 2022-23 integer labels for FY 2022-23); 2019 from tables (no chart) | `test_f9_inputs.py`: cross-source differences < 1 MU; FY sums equal the reports' annual totals (FY 2018-19 32,270.543; FY 2019-20 33,081.689; FY 2021-22 31,115 vs 31,116 printed; FY 2022-23 35,050.30) |
| D3 | 2019 SLDC quantity (table row "NET CONSUMPTION OF DELHI") differs from the charts' "energy consumption" | M / L | Both are the quantity each report's Salient Features table calls "Energy Consumed during the year" (FY 2019-20: table 33,081.689 = 33,082 in Salient Features); the factor uses monthly SHARES only | recorded in `inputs_check.json` |
| D4 | Seasonal-factor year mismatch with 2024 (2024 used FY 2023-24 = Apr 2023-Mar 2024, F9 uses calendar year Y) | H / L | Stated in the pre-registration and report: F9 applies the user's rule "SLDC monthly energy of that year" (calendar months of Y); the 2024 result of record keeps its frozen FY 2023-24 factor | report |
| D5 | Separate holiday declarations after the annual O.M. (14 Apr 2023 Ambedkar Jayanti; moon-sighting changes) | M / L | Not applied (same rule as frozen 2024: printed Annexure I dates only); listed in `config/revision_f9_holidays.yaml` | report |

## E. Simulation outcomes in a new year

| # | Risk | L / I | Mitigation | Check |
|---|---|---|---|---|
| E1 | Run-sheet stop K = 5: a source has fewer than 5 same-type candidates within +/-30 days under year Y's day types | M / H | Checked first, before any power flow (`candidate_options_y` raises); a stop is reported and the year is NOT used (no change to K or window); the next candidate year is NOT substituted after results (only for a stop found during preparation) | `prep_checks.json` per year: minimum candidates per (source, type) |
| E2 | Acceptance check fails (IS 17036 band, DT phase loading <= 1.5 pu, DT loss check, energy identity) | M / H | Reported as a failure for that year, never adjusted; the year's engine results are still produced and labelled "acceptance failed" | `results/year_<Y>_f9/acceptance.json` `passed_with_energy_identity` |
| E3 | Relay pickup set on the 2024 v2 peak; a hotter year may carry more load | M / M | The pre-fault head-current check of E6a (pickup above the largest pre-fault head current of the 400 windows) recorded per year; reported, relay not changed | `faults/run.json` `network_checks` |
| E4 | Thermal scale f = 1.387 (E2) gives > 1.5 pu in a heavier year | M / M | Recorded (`limit_check`), never re-derived; counts reported as they are | thermal record per year |
| E5 | Too few thermal events (F5 pooled 16 < 20 over nine weather years with the 2024 load) | H / M | Pre-registered gate (>= 20 pooled main-set 98 degC test-origin events over the F9 years) as F5; below the gate: counts only | thermal record |
| E6 | Frozen LSTM weights do not exist (forecast.py keeps `best_state` in memory; no checkpoint anywhere in results/) | certain / M | F9 forecasters on new load: persistence and seasonal-naive (deterministic, frozen); the LSTM can only be re-trained with the frozen recipe (not frozen weights); pre-registered as secondary and run only if the gate passes and time allows | pre-registration |
| E7 | Same 56 eMARC households (2018-Feb 2020 days) behind every simulated year: years are not independent in household behaviour | certain / H | Stated in every report: per-year draws are new (weather, calendar, seasonal factor, day selection, theft, faults) but the behavioural source is shared | report wording checked in review |

## F. Compute, storage, interruptions

| # | Risk | L / I | Mitigation | Check |
|---|---|---|---|---|
| F1 | Parallel runs corrupt shared files or the queue | M / H | Each year writes only `results/year_<Y>_f9/` and `results/revision/f9/<Y>/`; k workers run inside ONE heavy-queue job (`scripts/revision_heavy.py --label f9-...`), never several queue jobs at once; no shared temp files (per-worker log files) | parallel test record; drivers refuse an output folder of another year |
| F2 | Parallel speed-up smaller than expected (memory bandwidth, BLAS threads) | M / M | Measured before deciding (`parallel_test.json`: 1-4 copies of a 2-day power flow, wall time, CPU per process); BLAS threads pinned to 1 per worker (`OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`) | `parallel_test.json` |
| F3 | Disk space (one year ~0.6 GB cache + AMI + HES archive + frames ~2 GB) | L / M | `shutil.disk_usage` check before each year (stop below 20 GB free); 205 GB free at start | stage log |
| F4 | Machine shutdown mid-run | M / H | Per-year, per-stage done markers (`results/year_<Y>_f9/markers/<stage>.done` with sha256 of outputs); a stage with a marker is skipped; partial outputs of an unfinished stage are deleted and redone; the HES archive resumes per month (frozen behaviour); the scorer marker prevents re-scoring an opened set | `test_f9_markers.py` |
| F5 | Time budget: PDF uploaded 31 Dec; results needed by about 08:00 31 Dec | H / H | Dry runs time every stage; projection in the pre-registration; pre-registered order of years 2023 -> 2022 -> 2019 and stage order load -> faults -> thermal -> theft (C1, balance, Jokar); stop rule by time only, whole years (or whole stages of a year) only, never by results | `dry_run.json` timings, `handoff_prep.md` |
| F6 | Memory: three populations at once (~3 GB each in the 2024 run) | M / M | Peak memory measured in the parallel test; k chosen so k x peak < 80 % of RAM | `parallel_test.json` |

## G. Interpretation

| # | Risk | L / I | Mitigation | Check |
|---|---|---|---|---|
| G1 | "Across N independent years" over-claimed | H / H | Every report states: same feeder, same 5,824 households and placements, same meters, same 56 eMARC source households and their 2018-Feb 2020 days; new per year: ERA5 weather, Delhi calendar, SLDC seasonal factor, day-selection draw, theft draw, fault draw.  The years are independent draws of weather, calendar and events, NOT independent samples of household behaviour | report text review |
| G2 | Reading consistency after the results | M / H | The descriptive reading rule (each year's metric against the 2024 result of record and its interval) is written in the pre-registration before any scoring | pre-registration commit precedes `labels_opened.json` |

## Addendum at cp1 (after the code and dry runs; the table above is unchanged from cp0)

- The checks named `test_f9_paths.py` and `test_f9_markers.py` above were written into `tests/revision/test_f9_years.py`
  (`test_no_2024_cache_or_v1_paths_in_f9_sources`, `test_write_guard`, `test_read_guard`, `test_stage_markers`,
  `test_streams_new_and_distinct`, the 2024 reproduction tests) and `tests/revision/test_f9_inputs.py`; 35 passed.
- A1, A4, A9 and the engine paths: every 2024 reproduction is exact (`results/revision/f9/dry_run.json` `part_b`).
- E1: no run-sheet stop in any F9 year (minimum 5 weekday / 6-7 weekend candidates).
- E6: confirmed; the F9 forecasters are persistence and previous-week (pre-registration section 3).
- F2 / F6: `results/revision/f9/parallel_test.json`: speed-up 2.64 at k = 3; 2.5-2.8 GB per process.
- New risk found: the worktree lacks git-ignored frozen artifacts (e.g. `results/layer3_v2/ntl/source_groups_v2.parquet`);
  F9 builds the twin / bootstrap source groups from the year's own selection table (mask identical to the frozen one on
  2024: `part_b.source_groups_mask_equal`).  Engine tests that need the v1 cache `results/year_2024` (absent in this
  worktree) error out for that reason only (`tests/test_faults.py` 5 setup errors, `tests/analytics/test_thermal.py::
  test_dt_parameters`); unrelated to F9.
