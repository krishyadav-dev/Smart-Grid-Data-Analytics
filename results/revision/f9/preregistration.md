# F9 pre-registration: three more simulated load years of the v2 feeder (reviewer comment 6)

Technical record for the authors, not paper text.  Written 30 Dec 2026 before any F9 full-year run and before any F9
label was read (the only labels read so far are the dry-run scratch labels of three 3-day windows, which are not F9
results).  Branch `revision/f9-load-years`; committed and tagged `revision-f9-cp1`.  The scorer
(`scripts/revision_f9_score.py`) refuses to run unless this file is committed unchanged since that tag.

## 1. What is being tested, and what "independent" means here

Reviewer comment 6 (one feeder, one simulated year).  The second topology was done in F7/F7b.  F9 adds load years:
the SAME Delhi 11 kV feeder (Stage B, IEEE-13-derived network), the SAME 5,824 simulated households with the same
eMARC source households, the same placement on DTs and phases and the same meters (gains), the frozen settings,
simulated over three more calendar years.  This is what a real multi-year record of one feeder would look like.

New in each F9 year (drawn or taken independently of 2024 and of each other):

| What | Source / stream |
|---|---|
| Weather | ERA5 2 m temperature of that year, native calendar (`data/era5_years_f9/`, `results/revision/f9/era5_f9_meta.json`) |
| Calendar | the year's own weekdays and its own Delhi DoPT holiday list (`config/revision_f9_holidays.yaml`), holidays folded into the weekend type |
| Seasonal factor | the frozen formula on Delhi SLDC monthly energy of the 12 calendar months of that year (`data/delhi_sldc_monthly_f9.csv`) |
| Day selection | new stream `revision.f9.<Y>.day` |
| Theft draw | new streams `revision.f9.<Y>.theft.pick`, `revision.f9.<Y>.theft.attack` (dataset-v2 rules: prevalence 497 / 5,824, Jokar h1-h6 uniform, onset uniform over the year) |
| Fault draw | new stream `revision.f9.<Y>.faults.events` (200 faults + 200 quiet windows, `faults.make_event_set` rules) |

**What CANNOT be independent.**  Every simulated household day of every year is a day of the same 56 Pune eMARC
households, recorded in 2018 to February 2020 (Prayas eMARC, doi:10.7910/DVN/YJ5SP1).  The years therefore share the
behavioural source: the same households, the same appliance stock, the same day shapes.  They are independent draws
of weather, calendar, seasonal level, day choice, theft and faults; they are NOT independent samples of household
behaviour, of the feeder or of the network.  Also shared: SGCC identities and the offline-day pattern (the 2024 mask at
each day's month-day position), meter gains, placement.  Every F9 report must say this in these terms.  Any claim
"across N years" means "in each of N simulated years of the same feeder and households (2024 and the three F9 years)".

## 2. Years (year rule, verbatim) and inputs

Year rule, fixed by the user's instruction and the coordinator before any data was looked at:

> Candidate calendar years in descending order from 2023; exclude 2020 and 2021 (COVID-19 lockdowns in Delhi changed
> demand in ways the 2018-Feb 2020 household source data cannot represent; the SLDC seasonal factor of those years would
> impose lockdown demand on pre-lockdown behaviour).  A year qualifies only if ALL of: (a) ERA5 2 m temperature at the
> Delhi grid point used by v2 (data/era5/era5_meta.json: grid 28.50 N 77.25 E) for the whole native calendar year
> (365/366 days, NOT mapped onto the 2024 calendar); (b) the official Government of India DoPT holiday O.M. for central
> government offices in Delhi for that year, obtained and transcribed into a NEW config file with the same rules as
> config/holidays_v2.yaml (compulsory holidays only, every date read twice, checked against the printed weekday,
> holidays folded into the weekend day type); (c) Delhi SLDC monthly energy for all 12 calendar months of that year
> from an official Delhi SLDC document (annual reports on delhisldc.org or Delhi Transco), transcribed with the same
> double-reading discipline as data/delhi_sldc_monthly_2023_25.csv.  Take the first THREE qualifying years (expected
> 2023, 2022, 2019, but follow the rule).  If a year fails (b) or (c) for want of a reliable source, record why and move
> to the next candidate; never fill a gap with another year's data or an estimate.  If fewer than three years qualify,
> stop and return status "partial" with the reason.

Result (`results/revision/f9/inputs_check.json` `chosen` = [2023, 2022, 2019]; 2021 and 2020 excluded; 2018 not needed).
Sources with URLs, access dates and pages: `results/revision/f9/references.md`.  Input checks:

- ERA5: `era5_f9_meta.json` `passed` = true (overlap with the F5 time-series file: 52,608 hours, max difference 0 K;
  the route reproduces the frozen 2024 daily means within 1.1e-5 degC and the 15-min series within 6.1e-5 degC).
- Holidays: 17 Annexure I holidays per year, every weekday matches (`tests/revision/test_f9_inputs.py`).  Not applied
  (same rule as 2024, printed dates only): the separate DoPT declaration of 14 Apr 2023 (Friday) and any moon-sighting
  change.
- SLDC: `inputs_check.json` `fy_sum_checks`: FY 2018-19 and FY 2019-20 month sums equal the reports' consolidated
  totals exactly; FY 2022-23 equals the printed 35,050.30; FY 2021-22 31,115 vs 31,116 printed (integer labels).  The
  2019 values come from the monthly power-supply tables (row "NET CONSUMPTION OF DELHI"), the 2022 and 2023 values from
  chart v "Energy consumption"; both are the quantity each report's Salient Features call "Energy Consumed during the
  year".  21 months have a second official source within 1 MU.
- Seasonal-factor year: 2024's frozen factor uses FY 2023-24 (April 2023 - March 2024); F9 uses the calendar months
  of each year, as the user's rule says.  Stated, not changed.
- Run-sheet stop K = 5: no source has fewer than 5 same-type candidates within +/-30 days on any day of any F9 year
  (minimum 5 weekday, 6-7 weekend; `tests/revision/test_f9_years.py::test_year_library_and_seasonal_factor`).

## 3. Code (new files only; no frozen file edited, guard PASS)

| File | Role |
|---|---|
| `src/revision/f9_years.py` | year-generic copies of `generator_v2` / `simulation_v2` (library, candidate options, selection, households, population, selection table) |
| `src/revision/f9_faults.py` | year-generic `make_event_set`; E6a base-variant simulation and scoring with the year's cache, labels and stream; F7 C5 definitions |
| `src/revision/f9_thermal.py` | E2 / F5 thermal path with the year's meter frame and ambient |
| `src/revision/f9_theft.py` | head-end archive, C1 (frozen C1__t__whole), balance (bottom-up primary), Jokar circular fold (frozen C, gamma, q) on the year |
| `src/revision/f9_markers.py` | resumable stage markers, write / read path guards |
| `scripts/revision_f9_year.py` | per-year stages `load`, `faults`, `thermal`, `theft --part hes|c1|balance|jokar` (no label read) |
| `scripts/revision_f9_run.py` | parallel groups and order (section 6) |
| `scripts/revision_f9_score.py` | the only label reader: `score --year Y` once per year, `pool` (thermal), `collect` |
| `scripts/revision_f9_era5.py`, `revision_f9_inputs.py`, `revision_f9_parallel_test.py`, `revision_f9_dryrun.py` | inputs, parallel test, dry runs |

Reproduction of the frozen 2024 outputs by the year-generic code (`results/revision/f9/dry_run.json` `part_b`, all
exact): population fingerprint sha256 4c56ead7... = the generated v2 year; selection rows and factors of all 5,824 x 366
household-days; fault event set (stream `faults.events`); 10 simulated events' bursts against the stored v2 records
(max |dV| = |dI| = 0); thermal counts 8 (main) / 85 (table_e1) at 98 degC = E2; C1 arrays = Phase 4b dev scores; balance
bottom-up = Stage 5 (max difference 0 kWh); Jokar flags / scores of 40 households = Stage 5 `jokar_test.npz`; theft scorer
point values = E3 rehearsal (Jokar update all-six AP 0.6953, macro 0.5045; C1 macro 0.2978; bottom-up 171.90 MWh).

Engines and settings, frozen and applied unchanged: fault engine `config/layer3_params_v2.yaml`, relay
`config/relay.yaml`; C1 `config/layer3_ntl_4b_frozen.yaml` (C1__t__whole); Jokar `config/layer3_ntl_params_v2.yaml`
(circular fold C, gamma, q; per-household models fitted on January-June of the year, July-December scored, exactly the
frozen test-phase procedure; no hyper-parameter retuning); balance `ntl_engine.balance_estimates` (neighbour offline
rule, lambda_assumed = 0); thermal `thermal.py` parameter sets main / table_e1 and the E2 alert scale f = 1.387.

Deviations from the task text, stated before any run:

1. **No frozen LSTM weights exist** (forecast.py keeps `best_state` in memory; no checkpoint anywhere in results/;
   F5 pre-registration `forecasters.why_lstm_stored_forecasts`).  The frozen forecasters that can run on new load are
   persistence and previous-week (seasonal naive).  The LSTM is not run in F9.
2. **Jokar: circular fold only** (trained on h1-h6; the E3 set-up); the leave-one-attack-out folds of the Phase 4b
   primary are not run (time).  On an h1-h6 draw the circular fold is a seen-attack result; its 2024 reference is the
   E3 rehearsal on the same fold (`results/revision/e3/rehearsal_dev.json`).
3. **Balance: bottom-up primary only.**  The head-netted secondary estimates need L^_tech, a second full-year power
   flow per year (2.25 h each in Stage 5); not run.  The ideal-meter balance is not run.
4. **LV outage location is excluded** (it barely depends on load).
5. Faults: all 400 events of each year are scored (the engine is frozen; no tuning half needed).
6. Labels of a 3-day scratch window per year were read by the dry-run fault scorer (code path only, not results).

## 4. Criteria (per year; reused from the results of record), written before scoring

Source of each criterion in brackets.  "PASS / FAIL" criteria are verdicts; "reading" rules are descriptive.

**L. Layer 1 acceptance** [scripts/run_year_v2.py, frozen]: `results/year_<Y>_f9/acceptance.json`
`passed_with_energy_identity` (IS 17036 band, DT phase loading <= 1.5 pu, DT loss check, energy identity).  A failure is
reported as a failure of that year; the engine results of the year are still produced and marked.

**F. Faults** [F7 criteria C1-C5, `results/revision/f7/preregistration.md`, adapted to 200 + 200 events of one year]:
- F1 detection: 200 / 200 faults detected;
- F2 quiet: 0 / 200 quiet windows with an alarm and 0 false-positive alerts;
- F3 zone vs baseline: zone accuracy above the deepest-single-DT baseline on the same detected faults, exact one-sided
  McNemar p < 0.05;
- F4 type: 4-class type accuracy >= 0.81 (F7: >= 81 / 100);
- F5 late or untyped first alerts (F1 definitions) <= 1 % of faults (<= 2 / 200; F7: <= 1 / 100);
- per-year verdict PASS if F1-F5 pass.  Asserted network checks of E6a recorded (pickup above the year's maximum head
  load current and above the largest pre-fault head current of the 400 windows; EF security; classification
  self-consistency; no uncleared 3PH / LL fault); a failed check is reported, the relay is not changed.

**T. Thermal** [E2 / F5 gate, `results/revision/f5/preregistration.json` `gate`]: event DT-days at the 244 test
origins (1 May - 30 Dec) per year, parameter set and threshold (98 / 120 / 140 degC), at f = 1.387, carry-over split
(events crossing in the first 15 min).  Gate: pooled main-set 98 degC test-origin events over the three F9 years
>= 20.  If it passes, persistence and previous-week alert metrics (precision, recall with Wilson 95 %, lead time;
original and carry-over-fixed) are computed once on the pooled F9 events (`scripts/revision_f9_score.py pool`);
otherwise counts only.  The limit check `kp_max_at_f_pu <= 1.5` is recorded per year, never used to change f.

**B. Balance** [F2 bands, `results/revision/f2/preregistration.json` `criteria`]:
- B1 annual error of the bottom-up estimate against the true theft energy of all thieves inside
  [-1.818 %, +4.314 %] (`annual_error_band`);
- B2 July-December DT-day MAE (netted, lambda_assumed = 0, all DT-days) <= 9.857 kWh (`dt_day_mae_band`).

**D. Detectors (C1, Jokar)**: no pre-registered pass / fail exists for these quantities on a fresh Jokar draw (the
Phase 4b primary is a leave-one-attack-out macro AP, not run here).  Reported per year with cluster-bootstrap 95 %
intervals (56 source groups, 2,000 resamples, stream `revision.f9.<Y>.theft.boot`): Jokar update and static (circular
fold) and C1: macro AP over h1-h6, all-attacks-one-target AP, precision at the 1 % monthly inspection budget, honest-day
flag rate (Jokar).  Reading rule below.

### Descriptive reading rule (consistency across years), fixed before scoring

For every metric with a 2024 result of record and an interval, the F9 year is called **"consistent with 2024"** if the
F9 point estimate lies inside the 2024 95 % interval, and **"differs from 2024"** otherwise (direction stated).  2024
references (file and key):

| Metric | 2024 value [95 % interval] | Source |
|---|---|---|
| Fault detection | 100 / 100 [0.963, 1.000] | `results/revision/e6/results.json` `variants[base].detection_k` (E6a base, test half) |
| Quiet windows with alarm | 0 / 100 [0.000, 0.037] | same, `quiet_alarm_k` |
| Type (4 classes) | 90 / 100 [0.826, 0.945] | same, `type_k`; Wilson as `results/revision/e6/report.md` 3.1 |
| Zone | 91 / 100 [0.838, 0.952] | same, `zone_k` |
| Zone baseline | 67 / 100 | same, `baseline_k` |
| Zone - baseline | +0.24 [+0.13, +0.34] | same, `zone_minus_baseline`, `zone_minus_baseline_ci95` |
| Thermal events main 98 (f = 1.387) | 8 | `results/revision/e2/part3_events.json` `sets.main.98.test_origins` |
| Thermal events table_e1 98 | 85 | same, `sets.table_e1.98.test_origins` |
| Jokar update macro AP (h1-h6, circular) | 0.504 [0.425, 0.677] | `results/revision/e3/rehearsal_dev.json` `detectors.jokar_update.macro.average_precision`, `.ci95.macro_average_precision` |
| C1 macro AP (h1-h6) | 0.298 [0.238, 0.454] | same, `detectors.c1.macro.average_precision`, `.ci95.macro_average_precision` |
| Balance bottom-up annual error | +1.25 % | same, `balance_dev.annual_mwh.year.bottom_up_primary.error_pct` |

Fault proportions use the Wilson interval of the 2024 value (n = 100); counts (thermal) have no interval and are only
listed side by side (they depend on the year's weather; F5 showed 1-4 main 98 events per weather year with the 2024
load).  A statement "the result holds in each of the four simulated years" may be made for a criterion only if 2024
and all three F9 years pass it (or, for a reading, all three are "consistent"); otherwise the per-year outcome is
reported as it is.  Nothing is re-scored, re-drawn or re-tuned after a result is seen.

Read guard: every stage records the files it opens (`reads` in its record; load: `results/year_<Y>_f9/reads_load.json`)
and fails on any read of a 2024 v2 cache or a v1 folder.  The load stage opens
`data/era5/v2_regions/era5_t2m_delhi_2024_daily_ist.parquet` because the frozen loader `generator_v2.load_era5_v2`
returns the Pune and Delhi series together; only its Pune series is used in an F9 year (the Delhi series is year Y's).

## 5. Sealing and order of reading

Per year, every label-carrying file goes to `results/year_<Y>_f9/sealed/` at generation (households.parquet,
household_daily.parquet with true / reported energy, household_daily_labels.parquet, fault_events.parquet,
fault_sim.parquet) with sha256 in `sealed.json`; engine-facing files carry no label column.  The Layer 1 energy identity
(frozen acceptance check) sums the year's theft and offline energy at generation; only totals leave that step.  All
engine stages of a year finish before its labels are read.  `score --year Y` writes `labels_opened.json` (time, cp1
commit, sha256 of every engine output and of the scorer) before it reads `sealed/`, and `scored_once.json` after; it
refuses a second run.  `pool` (thermal) runs once over the scored years.

## 6. Parallel plan (measured, `results/revision/f9/parallel_test.json`)

k identical 2-day v2 runs at once: throughput speed-up 1.83 (k = 2), 2.64 (k = 3), 3.23 (k = 4); CPU use 0.95-0.98 per
process (single-threaded power flow); peak working set 2.5-2.8 GB per process (RAM 23.7 GB).  Decision: stages that
use one core run 3 workers (one per year) inside ONE heavy-queue job; stages that use all cores (joblib) run alone,
one year after another.  BLAS / OpenMP threads pinned to 1 per worker.

| Group (one heavy-queue job each, in this order) | Content | Workers |
|---|---|---|
| `load` | Layer 1 year runs of 2023, 2022, 2019 | 3 at once |
| `light` | per year: faults -> thermal -> head-end archive -> balance | 3 at once |
| `c1` | C1 of 2023, 2022, 2019 in turn | joblib 6, alone |
| `jokar` | Jokar of 2023, 2022, 2019 in turn | joblib 7, alone |
| `score` | score 2023, 2022, 2019 once each, then the thermal pool | 1 |

## 7. Time projection and stop rule

Dry runs (`results/revision/f9/dry_run.json`): power flow 0.162-0.170 s per step with 3 workers (288 steps in
46.7-49.1 s), population 61 s; head-end archive 26 s for 3 days (E3 full year: about 24 min); Jokar 40 households in
52.5 s as 2 parallel chunks (E3 full year with both variants: 2,132 s); C1 9 s; balance 11 s; thermal 25 s; 10 fault
events 9 s (2024 reproduction runs, full year where the stage needs one).  Projection from cp1: `load` about 1 h 45 min
(35,040 steps x 0.165 s + writing), `light` about 35 min (head-end archive about 25-30 min), `c1` 1 min, `jokar` about
1 h 45 min (3 x 31-36 min), `score` about 5 min: about 4 h 15 min, finishing well before 08:00 on 31 Dec.

Pre-registered order of years: 2023, 2022, 2019.  Stop rule (time only, never results): if at 06:30 on 31 Dec a group
is still running, the run stage lets the stage in progress finish only if its projected end is before 07:30; otherwise
it stops it, scores whatever whole stages are complete (`score --allow-missing`; a part not finished is reported as
"not run"), and reports which stages were cut.  Whole years or whole stages only; no partial year is scored as if
complete.
