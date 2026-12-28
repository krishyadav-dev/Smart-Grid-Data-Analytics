# E2 — transformer hot-spot events on dataset v2 (reviewer comment 2)

Technical report for the authors. Not paper text. Plan: `results/final/revision/paper_revision_plan.md` section 4 E2,
decision D3 approved. Branch `revision/e2-thermal`. Dataset v2 only; ERA5 is the v2 file (grid point 28.50 N 77.25 E,
checked by `check_ambient_file()` on every run).

Every number below is quoted from a file written by `scripts/revision_e2_thermal.py` in this run, as `file` `key`.
Files are in `results/revision/e2/`; the file name alone is given.

## 0. Findings in brief

1. Under IS 1180 (the `main` set) the v2 DTs reach the 98 °C ageing reference only when every DT current is scaled by
   f\* = 1.3356 (`part1_limits.json` `f_star.0.f_hi_event`); the 1.5 pu IS 2026-7 limit is reached at f = 1.3876 (true
   loading, `f_1p5_pu_true`) or 1.3935 (metered, `f_1p5_pu_metered`). The first event therefore lies 3.7–4.2 % below the
   loading limit. The absence of events in v2 follows from the rating and the load level, not from the engine. The audit's
   values (1.336, 1.309, 1.183; K_p 1.438) are reproduced.
2. With the cited Delhi peak-demand growth rates (4.458 %, 5.247 %, 5.733 %) the first main-set event comes in year 7, 6,
   and not before the 1.5 pu limit (year 6), respectively (`part2_growth.json` `curves.*.first_98c_event_year`). No
   DT-day reaches 120 °C or 140 °C in any simulated year.
3. At the largest scale within 1.5 pu (f = 1.387) the main set has **8** 98 °C event DT-days on the 244 test origins
   (`part3_events.json` `sets.main.98.test_origins`): below the pre-registered gate of 20, so the pre-registered part 3
   result is the count only.
4. Decision D3: on unscaled v2 there are **8** test-origin DT-days with K_hs > 1.0 pu (`part4_rated_load.json`
   `events_test_origins`), also below the gate. Of the 8, persistence and the LSTM detect none and previous week
   detects 1 (`models.*.detected`).
5. After results, descriptive: on the table_e1 sensitivity set (85 events at f = 1.387) the forecasters have precision
   0.59–0.69 and recall 0.54–0.64 with overlapping Wilson intervals; a large part of the detections are events already
   under way at 00:00 (section 5.1).
6. Context (R6, CEA 2023): CEA assumes a DT failure rate of about 10 % in India against under 1 % in developed countries
   and lists sustained loading above the nameplate as a utility-side failure cause. This is context only; E2 does not
   model failures. The scaled years describe an un-augmented network: a utility would normally add or augment a DT
   before it carries 1.4 pu (section 8).

## 1. What was done

| Step | Command | Output | Status |
|---|---|---|---|
| Pre-registration (design, growth rates, event definitions, gate, scoring code) | `register` | `preregistration.json` | committed 3f4db36 (tag `revision-e2-cp1`) before any scaled run |
| Part 3: event count at the alert scale; gate | `count` | `part3_events.json` | committed e739513 (tag `revision-e2-cp1b`) |
| Part 4 (D3): rated-load exceedance, scored | `d3` | `part4_rated_load.json` | committed e739513 |
| Part 1: f\* bisection and the 1.5 pu factor | `limits` (heavy queue) | `part1_limits.json` | this run |
| Part 2: growth-year curves | `growth` (heavy queue) | `part2_growth.json` | this run |
| Part 3, **after results, descriptive**: scaled LSTM retrain and alert scoring although the gate failed | `lstm --descriptive` (heavy queue, CUDA), `score --descriptive` | `part3_lstm_run_descriptive.json`, `part3_scores_descriptive.json` | this run |
| **After results, descriptive**: dates and DTs of the events; carry-over split | `describe`, `carryover` | `descriptive_event_days.json`, `descriptive_carryover.json` | this run |
| Headline numbers with file + key | `collect` | `results.json` | this run |

Order note: the first agent committed the pre-registration, then ran `count` and `d3` (both scored once and committed),
then was stopped by a usage limit while `limits` was running in the queue. `limits`, `growth`, the descriptive LSTM run
and the descriptive scoring were run in this session from the committed code. Parts 1 and 2 do not score any alert; their
design (sets, bracket, tolerance, growth rates, years, stop rule) is in the committed `preregistration.json`
`part1` / `part2` and was not changed.

Implementation (plan G1/G2): `scripts/run_layer3_thermal.py` is loaded as a module, `set_dataset("v2")` is called, its
input paths are asserted to contain `_v2`, and `OUT`, `SUMMARY`, `FORECASTS_TEST` are reassigned to this folder before
any helper is called. Load scaling is `inp["k"] = inp["k"] * f` after `load_inputs()`; the parquet files are not touched.
The scaled reference state is recomputed for every scale (a full-year `thermal.reference_run` from steady state at the
first step). The frozen engine (`src/analytics/thermal.py`, `forecast.py`, `evaluate.py`) is not edited.

The 1.5 pu check (it lives in `src/data_source/simulation.py`, `IS2026_7_NORMAL_CYCLIC_PU`, not in the thermal code) was
added in the E2 script: a scale f passes if f × (metered K_p max) ≤ 1.5 **and** f × (true per-phase loading max) ≤ 1.5.
The true loading max is `results/year_2024_v2/acceptance.json` `dt_loading_limit.max_loading_pu` = 1.081 (stored with 3
decimals); the metered K_p max is computed from the v2 meter frame.

## 2. Sources

Full citations, URLs, access dates and the exact page/table of every value are in `references.md`. Summary:

| Value | Source |
|---|---|
| 1.5 pu DT current limit, normal cyclic loading; 98 / 120 / 140 °C | IS 2026 (Part 7):2009 = IEC 60076-7:2005, Table 4 (R3) |
| Delhi peak demand 7329 MW (2021-22) → 12222 MW (2031-32), CAGR 5.247 % | CEA 20th EPS Vol. I, Table 2.11, PDF p. 40 (R1); Delhi row re-read from the page image in this session |
| Delhi peak demand 5846 MW (2015-16), 7323 MW (2021-22), 8656 MW (2024-25) | SLDC Delhi Annual Report 2024-25, section xi chart, PDF p. 17 (R2); data labels re-read from the text layer in this session |
| DT failure context: CEA's assumed ~10 % failure rate (≈1.3 million DTs/yr), < 1 % in developed countries, overloading as a cause | CEA DT O&M Guidelines, March 2023, PDF pp. 9, 27, 34 (R6); quotes re-checked in this session |
| +2 K ambient shift; uniform scaling of all DTs; system peak growth used as DT growth | **[our choice]**, no source |

The three growth rates (pre-registered, `preregistration.json` `part2.growth_rates.*.rate`):

| Name | Rate | From |
|---|---|---|
| low_historical_10y | 4.458 % | SLDC 5846 → 8656 MW, 2015-16 to 2024-25 (9 steps) |
| central_cea_20th_eps | 5.247 % | CEA 20th EPS 7329 → 12222 MW, 2021-22 to 2031-32 (10 steps) |
| high_realised_since_eps_base | 5.733 % | SLDC 7323 → 8656 MW, 2021-22 to 2024-25 (3 steps) |

## 3. Part 1 — scale of the first 98 °C DT-day and of the 1.5 pu limit

Unscaled check (`part1_limits.json` `unscaled_check`): 0 event DT-days at 98 / 120 / 140 °C in both parameter sets;
peak hot spot 78.348 °C (`main`, `unscaled_check.main.theta_h_max_c`), equal to the frozen v2 value 78.35 °C, and
86.055 °C (`table_e1`).

Limit factors (`part1_limits.json`):

| Quantity | Value | Key |
|---|---|---|
| Metered K_p max (v2) | 1.0764 pu | `metered_kp_max_pu` |
| True per-phase loading max (v2) | 1.081 pu | `true_loading_max_pu` |
| Factor at which metered K_p max reaches 1.5 pu | 1.3935 | `f_1p5_pu_metered` |
| Factor at which true loading max reaches 1.5 pu | 1.3876 | `f_1p5_pu_true` |

Smallest uniform scale with at least one 98 °C DT-day (multisection on [1.0, 1.6], 5 rounds, bracket width < 1e-4;
`f_hi_event` is the smallest tested scale with an event, `f_lo_no_event` the largest without):

| Set | Ambient | f\* (`f_star.i.f_hi_event`) | K_p max at f\* (`kp_max_at_f_star_pu`) | True loading at f\* | f\* / f(1.5 pu, metered) | Plan (audit) f\* / K_p |
|---|---|---|---|---|---|---|
| main (IS 1180) | as is | 1.33560 | 1.4377 | 1.4438 | 0.9584 | 1.336 / 1.438 |
| main | +2 K | 1.30842 | 1.4084 | 1.4144 | 0.9389 | 1.309 / 1.408 |
| table_e1 (55 K) | as is | 1.18327 | 1.2737 | 1.2791 | 0.8491 | 1.183 / 1.274 |
| table_e1 | +2 K | 1.15399 | 1.2422 | 1.2475 | 0.8281 | not in plan |

The audit's values are reproduced to the stated decimals. Under IS 1180 the first 98 °C DT-day needs 33.6 % more load on
every DT; at that scale the most loaded phase is at 1.438 pu, 4.2 % below the scale at which the metered maximum reaches
1.5 pu (f\* / f(1.5) = 0.9584) and 3.7 % below the scale set by the true loading (1.33560 / 1.3876).

Where the first event falls (`part1_limits.json` `first_event_main_as_is`): dt_634_1 on 2024-08-16, first crossing at
480 min (08:00), θ_h max 98.0008 °C. This is the day of the year's maximum metered K_hs (1.0764 pu on dt_634_1,
`descriptive_event_days.json` `part4_rated_load_events`, 2024-08-16 entry), with a daily ambient maximum of 32.4 °C — not
the June heat wave in which the unscaled v2 peak (78.35 °C, dt_634_1, 17 June) occurs. At f\* the threshold is first
reached by a morning load peak, not by heat.

## 4. Part 2 — growth-year curves

Year n has scale f_n = (1 + g)^n applied to every DT current; years are simulated until the first year that fails the
1.5 pu check (that year is reported and not simulated). Counts are DT-days over 2024 without 2024-01-01 (365 days × 13
DTs), not only the test origins. Loss of life (LoL) is the IS 2026-7 ageing in hours at the 98 °C reference rate
(normal ageing is 24 h per DT-day); "worst DT" is the largest annual sum over the 13 DTs. Run time 146.8 s
(`part2_growth.json` `elapsed_s`).

**low_historical_10y**, g = 4.458 % (`part2_growth.json` `curves.low_historical_10y.years`); stop year 8 (`stop_year_over_1p5_pu`).

| Year | f | K_p max (pu) | True max (pu) | DT-days K_hs > 1.0 pu | 98 °C DT-days main / +2 K | 98 °C DT-days table_e1 / +2 K | θ_h max main (°C) | LoL main: mean h per DT-day / worst DT h per year |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0764 | 1.0810 | 8 | 0 / 0 | 0 / 0 | 78.35 | 0.0596 / 40.5 |
| 1 | 1.0446 | 1.1244 | 1.1292 | 18 | 0 / 0 | 0 / 0 | 80.60 | 0.0666 / 47.7 |
| 2 | 1.0911 | 1.1745 | 1.1795 | 52 | 0 / 0 | 0 / 0 | 83.03 | 0.0754 / 56.9 |
| 3 | 1.1398 | 1.2269 | 1.2321 | 101 | 0 / 0 | 0 / 0 | 85.79 | 0.0864 / 69.2 |
| 4 | 1.1906 | 1.2816 | 1.2870 | 170 | 0 / 0 | 4 / 8 | 88.77 | 0.1005 / 85.7 |
| 5 | 1.2437 | 1.3387 | 1.3444 | 278 | 0 / 0 | 14 / 18 | 91.97 | 0.1189 / 108.4 |
| 6 | 1.2991 | 1.3984 | 1.4043 | 404 | 0 / 0 | 25 / 39 | 95.41 | 0.1435 / 140.3 |
| 7 | 1.3570 | 1.4607 | 1.4669 | 542 | 5 / 8 | 52 / 85 | 99.66 | 0.1771 / 186.3 |
| 8 | 1.4175 | 1.5258 | 1.5323 | over 1.5 pu: stop, not simulated | | | | |

First 98 °C event year (`first_98c_event_year.<set>.curve_year`; formula n = ⌈ln f\* / ln(1 + g)⌉ in brackets): main_ambient+0K: 7 (7); main_ambient+2K: 7 (7); table_e1_ambient+0K: 4 (4); table_e1_ambient+2K: 4 (4)

**central_cea_20th_eps**, g = 5.247 % (`part2_growth.json` `curves.central_cea_20th_eps.years`); stop year 7 (`stop_year_over_1p5_pu`).

| Year | f | K_p max (pu) | True max (pu) | DT-days K_hs > 1.0 pu | 98 °C DT-days main / +2 K | 98 °C DT-days table_e1 / +2 K | θ_h max main (°C) | LoL main: mean h per DT-day / worst DT h per year |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0764 | 1.0810 | 8 | 0 / 0 | 0 / 0 | 78.35 | 0.0596 / 40.5 |
| 1 | 1.0525 | 1.1329 | 1.1377 | 21 | 0 / 0 | 0 / 0 | 81.01 | 0.0680 / 49.1 |
| 2 | 1.1077 | 1.1923 | 1.1974 | 63 | 0 / 0 | 0 / 0 | 83.95 | 0.0789 / 60.8 |
| 3 | 1.1658 | 1.2549 | 1.2602 | 136 | 0 / 0 | 0 / 4 | 87.31 | 0.0932 / 77.1 |
| 4 | 1.2270 | 1.3208 | 1.3264 | 246 | 0 / 0 | 9 / 17 | 90.96 | 0.1127 / 100.5 |
| 5 | 1.2914 | 1.3901 | 1.3960 | 386 | 0 / 0 | 22 / 31 | 94.93 | 0.1397 / 135.2 |
| 6 | 1.3591 | 1.4630 | 1.4692 | 545 | 5 / 9 | 53 / 87 | 99.83 | 0.1785 / 188.3 |
| 7 | 1.4304 | 1.5398 | 1.5463 | over 1.5 pu: stop, not simulated | | | | |

First 98 °C event year (`first_98c_event_year.<set>.curve_year`; formula n = ⌈ln f\* / ln(1 + g)⌉ in brackets): main_ambient+0K: 6 (6); main_ambient+2K: 6 (6); table_e1_ambient+0K: 4 (4); table_e1_ambient+2K: 3 (3)

**high_realised_since_eps_base**, g = 5.733 % (`part2_growth.json` `curves.high_realised_since_eps_base.years`); stop year 6 (`stop_year_over_1p5_pu`).

| Year | f | K_p max (pu) | True max (pu) | DT-days K_hs > 1.0 pu | 98 °C DT-days main / +2 K | 98 °C DT-days table_e1 / +2 K | θ_h max main (°C) | LoL main: mean h per DT-day / worst DT h per year |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.0000 | 1.0764 | 1.0810 | 8 | 0 / 0 | 0 / 0 | 78.35 | 0.0596 / 40.5 |
| 1 | 1.0573 | 1.1381 | 1.1430 | 24 | 0 / 0 | 0 / 0 | 81.26 | 0.0689 / 50.0 |
| 2 | 1.1179 | 1.2034 | 1.2085 | 76 | 0 / 0 | 0 / 0 | 84.53 | 0.0812 / 63.3 |
| 3 | 1.1820 | 1.2724 | 1.2778 | 159 | 0 / 0 | 0 / 6 | 88.26 | 0.0979 / 82.6 |
| 4 | 1.2498 | 1.3453 | 1.3510 | 290 | 0 / 0 | 14 / 20 | 92.35 | 0.1214 / 111.4 |
| 5 | 1.3214 | 1.4224 | 1.4285 | 461 | 0 / 5 | 32 / 49 | 96.91 | 0.1554 / 156.3 |
| 6 | 1.3972 | 1.5040 | 1.5104 | over 1.5 pu: stop, not simulated | | | | |

First 98 °C event year (`first_98c_event_year.<set>.curve_year`; formula n = ⌈ln f\* / ln(1 + g)⌉ in brackets): main_ambient+0K: none before the stop year (6); main_ambient+2K: 5 (5); table_e1_ambient+0K: 4 (4); table_e1_ambient+2K: 3 (3)

120 / 140 °C DT-days, all rates, years, sets and shifts: 0 (`event_dt_days.120` / `.140` of every simulated column).

Formula-only sweep, **[our choice]** g = 2 … 10 % (`part2_growth.json` `formula_sweep`, no simulation; f\* from part 1,
limit f = 1.3876):

| g | first event year, main as is | main +2 K | first year over 1.5 pu |
|---|---|---|---|
| 2 % | 15 | 14 | 17 |
| 3 % | 10 | 10 | 12 |
| 4 % | 8 | 7 | 9 |
| 5 % | 6 | 6 | 7 |
| 6 % | 5 | 5 | 6 |
| 7 % | 5 | 4 | 5 |
| 8 % | 4 | 4 | 5 |
| 9 % | 4 | 4 | 4 |
| 10 % | 4 | 3 | 4 |

What the curves show:
- Main set (IS 1180), ambient as is: the first 98 °C DT-day comes in year 7 at 4.458 % and in year 6 at 5.247 %; at
  5.733 % there is **no** event before the year in which the 1.5 pu limit is passed (year 6 is the first event year by the
  formula and also the stop year). In the formula sweep the first event year equals the stop year at 7 %, 9 % and 10 %,
  so at these rates the loading limit is passed no later than the first 98 °C event. The plan's "at 7 % a year, year 5"
  is correct by the formula, but in year 5 the loading is already above 1.5 pu.
- +2 K brings the main-set event one year earlier only at the high rate (year 5); at the two lower rates the year does
  not change.
- table_e1 (55 K top-oil rise) reaches 98 °C in years 3–4, two to three years before the main set.
- No DT-day reaches 120 °C or 140 °C in any simulated year, set or shift (sum over all of them: 0).
- The number of DT-days above the nameplate rating (K_hs > 1.0 pu) grows from 8 in year 0 to 461–545 in the last year
  within the limit, while the main set has 0–9 98 °C DT-days: rated-load exceedance is far more frequent than
  hot-spot exceedance under IS 1180.
- The worst DT's annual loss of life in the main set is at most 237.3 h (`curves.central_cea_20th_eps.years.6`,
  `main_ambient+2K.lol_max_dt_annual_h`) in any simulated year and shift; ageing at the reference rate over the 365
  counted days would be 8,760 h.

## 5. Part 3 — events at the largest scale below 1.5 pu

Pre-registered alert scale: the largest multiple of 0.001 passing the 1.5 pu check, f = 1.387
(`part3_events.json` `alert_scale_f`); metered K_p max there 1.4930 pu (`kp_max_at_f_pu`), true loading 1.4993 pu
(`true_loading_at_f_pu`). The binding constraint is the true loading (1.3876 < 1.3935).

Event DT-days on the 244 test origins 2024-05-01 … 2024-12-30 (`part3_events.json` `sets.<set>.<thr>.test_origins`):

| Set | 98 °C | 120 °C | 140 °C | Peak θ_h (°C) | Mean loss of life, test (h per DT-day) |
|---|---|---|---|---|---|
| main (primary) | **8** | 0 | 0 | 102.02 | 0.2835 |
| table_e1 (sensitivity) | 85 | 0 | 0 | 113.56 | 0.7650 |

The same counts hold for all of 2024 without 2024-01-01 (`sets.<set>.98.year_2024`: 8 and 85), so no event falls in
January–April. Main-set events by DT: dt_634_1 7, dt_692_1 1 (`sets.main.98.test_origins_per_dt`).

**Pre-registered result: the gate failed.** 8 < 20 event DT-days in the primary set (`gate_passed_main_98` = false), so
part 3 reports the count only, with no precision, recall or lead time. This is the pre-registered outcome.

### 5.1 After results, descriptive: what the forecasters do at f = 1.387

This was decided after the count of 8 was known (code change committed in e739513) and is **not** a pre-registered
result. The residual LSTM was retrained on the scaled data with the frozen v2 size (`part3_lstm_run_descriptive.json`
`frozen`: residual, 2 × 64, 63,584 parameters, lookback 672, horizon 96), the v2 test protocol (8 monthly retrains at
the first origin of each month, 244 origins, 3 seeds), on CUDA in 401.7 s (`elapsed_s`), no diverged seed
(`diverged_seeds` = []). Each forecast is pushed through the same thermal equations from the scaled reference state at
00:00 with the actual ambient (`thermal_from_forecast`). Scoring is `evaluate.event_metrics` (detected = the forecast
trajectory also crosses on that DT-day; lead time = issue 00:00 to the reference first crossing). Precision and recall
with Wilson 95 % intervals are kept only where the set has ≥ 20 events (the same gate).

98 °C, `part3_scores_descriptive.json` `sets.<set>.<model>.events.98`:

| Set | Model | Events | Detected | Forecast-only DT-days | Precision [95 % CI] | Recall [95 % CI] | Lead time median / max (h) |
|---|---|---|---|---|---|---|---|
| main | persistence | 8 | 6 | 2 | not reported (< 20) | not reported | 0.0017 / 23.62 |
| main | previous week | 8 | 4 | 1 | not reported | not reported | 0.0017 / 0.0017 |
| main | LSTM (seed mean) | 8 | 6 | 2 | not reported | not reported | 0.0017 / 23.62 |
| table_e1 | persistence | 85 | 54 | 27 | 0.667 [0.559, 0.760] | 0.635 [0.529, 0.730] | 0.0017 / 23.16 |
| table_e1 | previous week | 85 | 46 | 32 | 0.590 [0.479, 0.692] | 0.541 [0.436, 0.643] | 0.0017 / 11.46 |
| table_e1 | LSTM (seed mean) | 85 | 53 | 24 | 0.688 [0.578, 0.781] | 0.624 [0.517, 0.719] | 0.0017 / 23.16 |

LSTM single seeds on table_e1 (`sets.table_e1.lstm_seed_*.events.98`): detected 55 / 50 / 55, forecast-only 25 / 19 / 23.
On main every seed detects 6 with 2 forecast-only. Hot-spot RMSE over all 96 steps (`hot_spot_rmse_all_96_k`), main:
persistence 2.621 K, previous week 3.795 K, LSTM 2.456 K; table_e1: 2.944, 4.415, 2.748 K.

The LSTM and persistence intervals overlap almost entirely on table_e1; no model is shown to be better at detecting
events. The median lead time of 0.0017 h (6 s, the first sub-step) shows that most detected events are already under way
at 00:00. `descriptive_carryover.json` (after results, descriptive) splits the events by when the reference first
crosses:

| Set | Model | Events crossing in the first 15 min | detected | Events crossing later | detected |
|---|---|---|---|---|---|
| main | persistence | 4 | 4 | 4 | 2 |
| main | previous week | 4 | 4 | 4 | 0 |
| main | LSTM | 4 | 4 | 4 | 2 |
| table_e1 | persistence | 33 | 32 | 52 | 22 |
| table_e1 | previous week | 33 | 30 | 52 | 16 |
| table_e1 | LSTM | 33 | 33 | 52 | 20 |

An event that crosses in the first step is carried over from the previous evening; the forecast trajectory starts from
the reference state at 00:00 (the v2 protocol), so it inherits the high hot spot and detects it whatever the load
forecast. For events that start later in the day, detection is 22/52 (persistence), 16/52 (previous week), 20/52 (LSTM)
on table_e1, and 2/4, 0/4, 2/4 on main.

Main-set event days (`descriptive_event_days.json` `part3_main_98c_events_at_alert_scale`): dt_634_1 on 13–18 June
(six consecutive days, daily ambient max 43.9–45.6 °C) and 16 August (ambient max 32.4 °C, scaled K_hs 1.493 pu);
dt_692_1 on 16 June.

## 6. Part 4 (decision D3) — rated-load exceedance on unscaled v2

Event: a test-origin DT-day of the **unscaled** v2 data with K_hs = max over phases of K_p > 1.0 pu at any 15-min step.
The threshold is the nameplate rating, not chosen from data. Scored once and committed in e739513.

| Quantity | Value | `part4_rated_load.json` key |
|---|---|---|
| Event DT-days, test origins | **8** | `events_test_origins` |
| Event DT-days, 2024 without 2024-01-01 | 8 | `events_year_2024` |
| 15-min steps with K_hs > 1.0 pu in 2024 | 11 | `steps_over_1pu_year_2024` |
| Max K_hs | 1.0764 pu | `k_hs_max_pu` |
| By DT | dt_611_1 4, dt_634_1 2, dt_652_1 1, dt_692_1 1 | `events_test_origins_per_dt` |
| Gate (≥ 20) passed | false | `gate_passed` |

Pre-registered result: 8 < 20, so precision and recall are not reported. Counts (`models.<model>`):

| Model | Detected | Forecast K_hs > 1.0 pu DT-days | Forecast-only DT-days |
|---|---|---|---|
| persistence | 0 | 8 | 8 |
| previous week | 1 | 8 | 7 |
| LSTM (seed mean) | 0 | 8 | 8 |
| LSTM seeds 20261028 / 29 / 30 | 0 / 0 / 0 | 8 / 8 / 10 | 8 / 8 / 10 |
| LSTM without temperature | 0 | 7 | 7 |

The one detection (previous week) has a lead time of 7.5 h and a crossing-time error of 30 min
(`models.seasonal_naive.lead_time_h`, `crossing_time_error_min`). The events are isolated morning peaks in August and
September (first step 06:00–08:00; `descriptive_event_days.json` `part4_rated_load_events`): on every event day the
previous day's maximum K_hs is between 0.69 and 0.92 pu, so persistence has no signal; the forecasters alert on other
days instead.

## 7. Deviations from the plan and the task text

1. **Part 4 LSTM not retrained.** The task text asked for an LSTM retrain for D3 through the heavy queue. The
   pre-registration (`preregistration.json` `part4.forecasters`) instead uses the frozen v2 test forecasts
   (`results/layer3_v2/thermal/forecasts_test.npz`, read only): part 4 is on the unscaled v2 data, which is exactly the
   data and protocol of the v2 test, so a retrain would reproduce the same model up to GPU non-determinism. The script
   asserts that the frozen persistence and previous-week arrays equal the recomputed ones.
2. **Part 3 alert scoring run although the gate failed** — after results, descriptive (section 5.1). The pre-registered
   result is the count only.
3. **Extra sensitivity case** table_e1 at +2 K in part 1 (pre-registered in `part1.sets`; not in the plan's table).
4. The 1.5 pu check uses both the metered K_p max and the true loading max from the v2 acceptance file; the true one
   binds (alert scale 1.387 rather than 1.393).
5. The descriptive LSTM job's Python process exited with code 0xC0000409 (3221226505) after printing "scaled LSTM done"
   and after both output files were written; `forecasts_scaled.npz` was checked to load with 244 origins, 96 steps,
   39 series per model and no NaN. The crash is at interpreter teardown (CUDA), not in training.
6. Run order: `count` and `d3` were scored before `limits` and `growth` were run (the interruption). Parts 1 and 2 do not
   use any scored result.
7. **Growth rates.** The plan named three rates from the CEA 20th EPS for Delhi (low, central, high). Table 2.11 of the EPS gives one
   Delhi projection, so the pre-registration uses one EPS rate (central) and two realised rates from the SLDC Delhi annual
   report (low: 2015-16 to 2024-25; high: 2021-22 to 2024-25). All three are cited in `references.md`.
8. **Plan wording to correct.** "At 7 % a year, year 5" (plan E2.1) holds by the formula, but at 7 % year 5 is also the
   first year over 1.5 pu (`part2_growth.json` `formula_sweep["0.07"]`), so the event comes no earlier than the loading
   limit is passed.
9. **Descriptive commands added after results**: `describe` and `carryover` (and the `--descriptive` flag of `lstm` and
   `score`, committed in e739513). Their outputs carry the label "after results, descriptive".

## 8. Limitations

- **Uniform scaling** keeps the 2024 shape of every DT; real growth is uneven across DTs and hours.
- **Augmentation.** At f\* the most loaded DT is already at 1.44 pu; a utility would normally augment or add a DT well
  before that, so the scaled years describe an un-augmented network, not a forecast of Delhi DT failures.
- **System peak growth as DT growth.** No DT-level growth rate is published in R1 or R2.
- **Few events.** 8 primary events at the alert scale and 8 rated-load events: below the pre-registered 20-event gate,
  so no precision/recall is claimed for either.
- **Carry-over events.** In the v2 protocol the forecast trajectory starts from the reference hot-spot state at 00:00;
  events already under way at midnight are detected trivially (section 5.1).
- **+2 K** is a uniform shift, not a climate projection.
- **GPU training is not bit-reproducible**; the descriptive LSTM is the mean of 3 seeds, seeds reported separately.

## 9. Files

`preregistration.json`, `part1_limits.json`, `part2_growth.json`, `part3_events.json`, `part3_lstm_run_descriptive.json`,
`part3_scores_descriptive.json`, `part4_rated_load.json`, `descriptive_event_days.json`, `descriptive_carryover.json`,
`results.json`, `references.md`, logs `log_*.txt`. Git-ignored (regenerable): `reference_scaled_main.npz`,
`reference_scaled_table_e1.npz` (written by `count`), `forecasts_scaled.npz` (written by `lstm --descriptive`).

Tests: `tests/revision/test_e2_thermal.py` (12, synthetic inputs). G6 pinning tests run for the thermal engine:
`tests/analytics/test_stage5_thermal.py`, `tests/dashboard/test_results_v2.py`.
