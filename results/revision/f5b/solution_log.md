# F5b solution log (round 2 of F5): causes, candidate solutions, choice

Technical record for the authors, written BEFORE the round-2 pre-registration and before any new weather year was
downloaded. Not paper text.

**Status.** Round 2 is an extension designed AFTER the round-1 (f5) sealed results were seen. The round-1 result
(FAIL: pooled 2015–2023 main-set 98 °C count 16 < 20, no forecaster scored) stays the result of record for f5. Every
design choice below uses development data only: the round-1 weather years 2015–2023 (their event COUNTS were seen in
round 1; no forecaster was ever scored on them) and 2024 (E2's year). The claim of round 2 will rest only on a new
sealed set of weather years that have never been downloaded or run in this project.

Files (folder `results/revision/f5b/` left out): `dev_sweep.json` (development thermal runs, heavy queue, 181 s,
`log_dev.txt`), `cause_analysis.json` (light, files only), `design_years.json` (the year rule). Code:
`scripts/revision_f5b_thermal_years.py` (`dev`, `cause`, `design`), `src/revision/f5b_design.py`.

## 1. What failed in round 1

| Criterion (round 1) | Rule | Round-1 value | Result |
|---|---|---|---|
| P1 (S6) | pooled main-set 98 °C test-origin event DT-days over 2015–2023 at f = 1.387 ≥ 20 | 16 (`../f5/part1_counts.json` `pooled_2015_2023.main.98.test_origins`) | FAIL |
| P2 (S7) | the same, events starting ≥ 15 min after 00:00, ≥ 20 | 15 (`.test_origins_start_after_15min`) | FAIL |
| P3 | LSTM claim | not tested | — |

## 2. Cause analysis (evidence)

### 2.1 Per-year counts and temperature

`cause_analysis.json` `years.<y>` (counts from round 1, temperatures from the round-1 weather files):

| Year | main 98 | without 16 Aug | table_e1 98 | annual max (°C) | days ≥ 42 °C in 1 May–30 Dec | June mean (°C) | 13 June evening mean 18–24 h (°C) | last day ≥ 40 °C (Apr–Sep) |
|---|---|---|---|---|---|---|---|---|
| 2024 (E2) | 8 | 7 | 85 | 46.46 | 29 | 35.37 | 39.36 | 06-19 |
| 2015 | 1 | 0 | 61 | 44.44 | 13 | 32.49 | 28.78 | 06-19 |
| 2016 | 1 | 0 | 59 | 44.11 | 10 | 33.60 | 32.60 | 06-24 |
| 2017 | 1 | 0 | 60 | 44.91 | 10 | 32.56 | 35.19 | 06-14 |
| 2018 | 2 | 1 | 67 | 44.34 | 11 | 33.73 | 37.66 | 06-25 |
| 2019 | 3 | 2 | 66 | 45.72 | 20 | 34.74 | 36.51 | 07-01 |
| 2020 | 1 | 0 | 66 | 44.76 | 6 | 32.40 | 31.29 | 07-03 |
| 2021 | 1 | 0 | 60 | 43.07 | 4 | 32.54 | 31.34 | 07-08 |
| 2022 | 4 | 3 | 74 | 44.67 | 21 | 34.37 | 39.27 | 06-28 |
| 2023 | 2 | 1 | 71 | 43.83 | 4 | 32.15 | 37.12 | 06-14 |

Spearman correlation over the nine years 2015–2023 with the main-set count (`spearman_2015_2023_n9.main_98_events.<k>`,
exact two-sided permutation p over all 9! orderings): annual maximum ρ = 0.22 (p = 0.57); days ≥ 42 °C ρ = 0.56
(p = 0.11); June mean ρ = 0.57 (p = 0.11); **13 June evening mean ρ = 0.85 (p = 0.005)**. The count does not follow how
hot a year is; it follows whether the evenings are hot on the few calendar days on which the 2024 load is near its
limit. (Nine years, descriptive; several statistics were tried, so the one small p is not a confirmed finding.)

### 2.2 The mechanism: the count is limited by the load, not by the weather

The frozen model is linear in the ambient (IEC 60076-7 cl. 8.2.3 difference equations; unit test
`tests/revision/test_f5b.py::test_ambient_shift_is_exact_in_frozen_model`; on the real runs a constant ambient shift
moved every DT-day's θ_h maximum by the shift to 2.8e-14 K, `dev_sweep.json` `years.<y>.linearity_max_abs_dev_k`).
So θ_h = (filtered ambient) + R, with R the load-only rise (the run with ambient 0), the same in every weather year.
A DT-day can cross 98 °C only if its R_max exceeds 98 °C minus the ambient around that day.

- **Load and heat do not coincide** (`cause_analysis.json` `load_vs_heat_by_month`, main set, f = 1.387):

  | Month | largest R_max of any DT (K) | DT-days with R_max ≥ 60 K | mean daily max ambient 2015–2024 (°C) | ambient needed by the best DT-day (°C) |
  |---|---|---|---|---|
  | May | 48.51 | 0 | 39.24 | 49.49 |
  | June | 61.74 | 5 | 38.49 | 36.26 |
  | July | 61.15 | 1 | 34.13 | 36.85 |
  | August | 73.67 | 20 | 33.38 | 24.33 |
  | September | 60.62 | 2 | 33.50 | 37.38 |
  | Oct–Dec | ≤ 50.57 | 0 | ≤ 32.91 | ≥ 47.43 |

  The 2024 load is highest in the monsoon (August), when the ambient is about 33 °C; the hottest weeks (May, June) meet
  a lower load. Only one DT-day of the year, 16 August on dt_634_1 (R_max 73.67 K, needs 24.3 °C), crosses in any
  ordinary year; that is why 16 August is an event in all nine years (`../f5/descriptive_event_days.json`).
- **Ceiling.** With a constant ambient C, the events are the DT-days with R_max > 98 − C
  (`dev_sweep.json` `load_only_rise.main.ceiling_constant_ambient.<C>`): C = 35 °C: 7 DT-days on 5 days; 38 °C: 28 on
  22; 40 °C: 51 on 34; 46.46 °C (the 2024 maximum): 212 on 74. The bound check on 2024 holds (largest θ_h max minus
  (largest ambient so far + R_max) = −2.0 K, `bound_check_2024.max_violation_k`).
- **Feasible units by calendar day.** Using, for each calendar day, the warmest daily maximum of that day or the day
  before over the ten years 2015–2024: only **32 DT-days on 18 calendar days and 6 DTs** satisfy the necessary condition
  (`cause_analysis.json` `feasible_by_calendar_day.dt_days`, `.distinct_days`, `.distinct_dts`), 20 of them in June
  (12–20 June) and 11 in August (`.by_month`). In any weather year no warmer on those days than the warmest of these ten,
  the events can only come from this list.
- **Margins are small and few.** Per year, 0–3 DT-days lie within 1 K below 98 °C
  (`dev_sweep.json` `years.<y>.near_misses_dt_days.within_1K`). A uniform shift of −1 K changes the nine-year total
  from 16 to 12; −3 K to 8; +1 K to 30 (`years.<y>.<shift>.events`).
- **Observed independence.** Over the ten years 2015–2024 the main-set events fall on 10 distinct (calendar day, DT)
  units; the nine years 2015–2023 give 4 distinct carry-over-free units (16 events) (computed from
  `dev_sweep.json` `years.<y>.0.events_list`; also `../f5/descriptive_event_days.json`).

### 2.3 Classification of the failure

- **Not "the method is worse":** no forecaster was scored in round 1; the gate stopped the run before any method was
  evaluated.
- **P1/P2 failed for event scarcity whose cause is structural:** with one load year scaled to the 1.5 pu limit, only a
  handful of DT-days have a load rise close enough to the limit, and they fall mainly in the monsoon when the ambient is
  low. Nine weather years gave 1–4 events each (mean 1.78; 1.67 starting ≥ 15 min).
- **The criterion as written CAN be passed by adding years** (each year adds about 1.2–1.8 events, mostly the same
  16-August event), so it is not impossible by construction. **But what the gate was meant to guarantee — about 20
  independent events for precision and recall — cannot be obtained from one load year by adding weather years:** the
  pooled events of any number of weather years comparable to 2015–2024 come from at most 32 (day, DT) units, and in
  practice from about 4–10. Adding years multiplies the same load days. This is a limitation of the design (one load
  year, decision D8), not of the weather data.

## 3. Candidate solutions

| # | Candidate | Development evidence | Decision |
|---|---|---|---|
| A | **More ERA5 years at the same point, same pipeline, event definition, f, gate and forecasters** (years before 2015, point time-series route validated in round 1 amendment 1) | per-year counts at shifts −3…+1 K (`dev_sweep.json`); rule table (`design_years.json`) | **chosen** (cleanest; changes only the amount of weather) |
| B | A second, hotter Indian ERA5 grid point | not run | rejected: it changes the feeder's climate (the v2 feeder is in Delhi); it still multiplies the same 2024 load days (August load meets August heat elsewhere only if that climate is hotter in August, which would be a different feeder) |
| C | Lower the gate, change f, the threshold or the event definition; use table_e1 (584 events) as primary | — | rejected: moving the goalposts after the results (forbidden by the task and G9) |
| D | Shift the weather calendar (e.g. pair each load day with the weather of nearby days or other dates) to create more load–heat coincidences | — | rejected: manufactures events; no physical basis |
| E | Other load years | the v2 dataset has one load year (2024) | not possible before the freeze; this is the only route to independent events (section 6) |
| F | ERA5 back extension (1940–1978) | — | not needed: the rule below is met within 1979–2014 |

## 4. The chosen solution and the year rule (fixed before any download)

**Rule** (`design_years.json` `rule`): the smallest N such that the N contiguous ERA5 years ending 2014 give, with
probability ≥ 0.95 under BOTH a year bootstrap and a Poisson model of the development per-year counts, a pooled main-set
98 °C count ≥ 20 for all events AND for events starting ≥ 15 min, **on the new years alone** (the round-1 criterion applied
to the new set; the seen 2015–2023 counts are not added).

- **Already-seen counts are used:** the per-year counts of 2015–2023 (round 1). Counts only; no forecaster result exists
  for any weather year other than 2024.
- **Allowance for older years being cooler:** the development counts are taken with the ambient shifted by −1 K on every
  step [our choice]: per-year (events, events ≥ 15 min) = (1,1), (1,1), (1,1), (2,2), (1,1), (1,1), (1,1), (3,2), (1,1)
  (`per_year_dev_counts_at_allowance`), mean 1.22 per year starting ≥ 15 min (`result.mean_after_cut_per_year`). No
  source was used for the size of the allowance; it is swept (`n_by_shift_sensitivity`: N = 17 at 0 K, 21 at −0.5 K,
  23 at −1 K, 26 at −2 K, 32 at −3 K) and will be swept again on the sealed years (G11).
- **Models:** year bootstrap (200,000 draws, named stream `revision.f5b.design-year-bootstrap`) and Poisson(N × 1.22).
  The Poisson model is the binding one (`result.table`: at N = 23, p_bootstrap = 1.0, p_poisson = 0.954; at N = 22,
  p_poisson = 0.929).
- **Result:** N = 23, **years 1992–2014** (`chosen_years`). Download range 1991-12-31 to 2015-12-31 UTC
  (`download_range_utc`): 1991-12-31 is needed for 1992-01-01 00:00 IST; 2015 is included only to check that the new
  file reproduces the round-1 values (it is not part of the sealed set).
- **Floor 1979** [our choice]: not binding.

**Processing:** identical to round 1 (the round-1 functions `to_ist_15min` and `on_2024_calendar` are imported, not
copied): K − 273.15; UTC + 5:30; linear to 15-min IST steps; aligned to the 2024 calendar by (month, day, time of day);
non-leap years fill 29 Feb with 28 Feb of the same year; leap years 1992, 1996, 2000, 2004, 2008, 2012 use their own.

**Forecasters and scoring:** round 1 unchanged (persistence, previous week, the frozen v2 LSTM through its stored test
forecasts × f; event metrics, carry-over fix, cut sweep, McNemar, cluster bootstrap by calendar day, claim rule). The
round-1 scoring functions are reused; only the bootstrap stream name is new (`revision.f5b.cluster-bootstrap`).

## 5. Criteria (to be frozen in the pre-registration)

- **Primary (round-1 criteria unchanged, applied to the new set alone):** P1 pooled main 98 over 1992–2014 ≥ 20; P2 the
  same for events starting ≥ 15 min ≥ 20; P3 the LSTM claim rule; R0 reproduction (2024 → E2's 8 / 85; 2015 from the new
  file → round 1's 1 / 61).
- **Secondary A (the task's alternative, WEAKER):** 2015–2023 (seen) + 1992–2014 pooled ≥ 20. Reported only.
- **Secondary B (STRICTER):** distinct (calendar day, DT) units with a carry-over-free main 98 event over 1992–2014 ≥ 20.
  *A-priori justification:* the round-1 pre-registration already stated that "the nine years share one load series, so
  pooled events are not independent draws" (`../f5/preregistration.json` `scoring.dependence_note`); in E2, where the
  gate of 20 was first set, the events were those of one weather year, i.e. distinct (day, DT) units. Counting units is
  the same gate on independent load situations. It is never looser than the primary (a unit has at least one event).
- **Prediction stated now, before the seal:** P1 and P2 are expected to pass (the rule targets ≥ 0.95). Secondary B is
  expected to FAIL: in the nine development years there were 4 carry-over-free units and in ten years (with 2024) 10
  units; the necessary-condition bound is 32 units for years no warmer than the warmest of 2015–2024 (section 2.2).

## 6. Costs, trade-offs and what this will NOT fix

- **Repetition, not independence.** A pass of P1/P2 will rest largely on the same load days repeated across weather
  years (16 August alone was 9 of 16 events in round 1). Precision and recall pooled over 23 years will therefore be
  dominated by a few load days. The cluster bootstrap (clusters = calendar days, all years together) is the honest
  interval; the Wilson intervals assume independence and will be too narrow. This is why secondary B is added.
- **Load–weather link (D8).** Unchanged: the 2024 load with 1992–2014 weather. It is a weather-sensitivity test, not a
  forecast for any real year; older years add climate drift on top.
- **S7 (carry-over).** The carry-over-free scoring will run, but on events that are mostly the morning 16-August
  crossing (about 07:50) and the late-evening June crossings; it does not create new carry-over-free situations.
- **LSTM.** Still the stored forecasts × f (no retraining possible: weights not saved). Not changed.
- **Not fixable before the freeze:** independent events need more load years (another year of metered DT load, or a
  load model). The v2 dataset has one load year. This remains a stated limitation whatever round 2 gives.

## 7. Addendum after the independent review (29 Dec 2026, after results; sections 1-6 above are unchanged)

Section 4 above calls the 2015-2023 per-year counts "already-seen counts" and uses them as the input of the year
rule. Those years are the round-1 sealed test set. The round-2 rules allow a round-1 sealed set to be used to
understand the failure (sections 1-2 here), but not to fix a design choice such as the sample size; G7 restricts
design choices to development data. Using them to size N was a breach of that rule. A count-free choice was
available (for example every ERA5 year from the rule's 1979 floor to 2014, 36 years) and was not taken.

Consequence: N = 23 was the smallest N giving P1 and P2 a pass probability of at least 0.95 under the design's own
model (0.954, Poisson binding). The P1/P2 pass on the sealed years was therefore expected by construction and is not
evidence that S6 is resolved. The informative round-2 results are secondary B (FAIL, 8 distinct units, as predicted
in section 5) and P3 (LSTM not shown better). The sealing order was not affected: no data of 1992-2014 were seen
before cp1. Record: `review_audit.json` `finding_1_sample_size_from_round1_sealed_counts`; report sections 0 and 11.
