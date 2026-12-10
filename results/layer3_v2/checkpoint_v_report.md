# Checkpoint V report: dataset v2 (Stage 5, steps A–C)

Branch `feat/dataset-v2`, from `main` at `a04b6d6`. Values are taken from `results/layer3_v2/checkpoint_v.json` unless another file is named. **[our choice]** marks values that are not in a cited source.

## Failures: V3 and V6

Both failed under rules fixed before any v2 result existed. The decisions below were made by the user on 2026-11-20, **after the results were seen**, and are labelled that way.

| Target | v2 | Pre-set rule | Result | Decision after the results |
|---|---|---|---|---|
| **V3**: lag-1 autocorrelation of a household's daily energy | **0.6326** | inside the eMARC band [0.7698, 0.8466] (eMARC 0.8053) | **FAILED** | Data model **not** changed. V3 is reported as the measured cost of the dry-run choice (below). |
| **V6**: feeder load-duration shape vs Delhi SLDC 2024-25 | mean \|Δ % time\| **11.87** | ≤ v1's recorded 3.3515 | **FAILED** | Data model **not** changed. V6 is **reclassified as descriptive** from here on. |

**V6 reasons (user):**
- The SLDC reference is system-level, not residential.
- The v1 bar reflects v1's averaged monthly shapes.

**V3 as the cost of the Z10 choice (dry-run items d–e).** Z10 was chosen from the selection-only dry run before any V1–V6 value existed. It trades continuation (real day-to-day sequences) against lockstep (twin households that repeat the same days):

| Dry-run variant | Continuation share (item e) | Household-days in lockstep runs ≥ 7 days (item d) |
|---|---|---|
| Z5 | 0.109 | 8.8 % |
| **Z10 (chosen)** | **0.199** | **4.9 %** |
| Z20 | 0.342 | 10.0 % |
| BL (temperature-blind) | 0.732 | 58.9 % |

- **On the generated year:** continuation is 0.1997 (0.2002 after day 1) and lockstep is 4.5 %. 80 % of household-days are a uniform pick from the 10 nearest candidates, so consecutive days usually come from different source dates. The household-level persistence that V3 measures falls to 0.633.
- **Not measured:** V3 was not computed for the other variants; the dry run computed no V1–V6 values, by design. The cost is therefore measured for Z10 only.

**Post-hoc, descriptive, no pass rule (user decision 2026-11-20, after the results): lag-1 autocorrelation of each DT's daily energy.**
- **Definition:** a DT's daily kWh is the sum of its households' true daily kWh (`household_daily.parquet`, honest households and thieves). The statistic is the lag-1 Pearson correlation over consecutive 2024 days, using the V3 function (`validation_v2.v3_lag1`).

| DT | v1 | v2 |
|---|---|---|
| dt_611_1 | 0.9434 | 0.9807 |
| dt_634_1 | 0.9488 | 0.9838 |
| dt_645_1 | 0.9438 | 0.9741 |
| dt_646_1 | 0.9467 | 0.9784 |
| dt_652_1 | 0.9402 | 0.9763 |
| dt_670_1 | 0.9374 | 0.9815 |
| dt_671_1 | 0.9460 | 0.9845 |
| dt_671_2 | 0.9506 | 0.9807 |
| dt_671_3 | 0.9469 | 0.9813 |
| dt_675_1 | 0.9341 | 0.9801 |
| dt_675_2 | 0.9486 | 0.9810 |
| dt_675_3 | 0.9475 | 0.9809 |
| dt_692_1 | 0.9221 | 0.9726 |
| **Median over DTs** | **0.9460** | **0.9807** |
| Feeder total | 0.9504 | 0.9836 |

- **Finding:** v2's day-to-day persistence is higher than v1's at every DT and at the feeder. The household-level shortfall (V3 0.633 against eMARC's 0.805) does not carry over to DT or feeder daily energy.
- **Likely reason (not tested):** every household shares the smooth seasonal factor f(d) and Delhi's weather anomaly through the selection. Summing hundreds of households averages out the uniform picks.

## 1. Commits and sources added

| Commit | Hash | Message |
|---|---|---|
| A | `1d3f821` | feat(dataset-v2-A): sources, holidays, ERA5 Pune, audit and validation bands |
| B | `fe56de6` | feat(dataset-v2-B): day-selection generator with seasonal calibration |
| C0 | `aa2d7a0` | feat(dataset-v2-C0): freeze the data model (rule Z10) before generation |
| C1 | `00e75cb` | feat(dataset-v2-C1): diversity-aware household counts after the DT 652 stop |
| C | this commit | feat(dataset-v2-C): Checkpoint V. Data model frozen; V3 and V6 failed |

**Sources added**
- **ERA5 2 m temperature at Pune:**
  - grid point 18.50 N 73.75 E, the point nearest the Pune district HQ (GeoNames 1259229, cross-checked with Wikipedia), 11.32 km away;
  - 2017-12-31 to 2020-02-29, hourly, converted to daily IST means: 790 days, no gaps.
  - Delhi ERA5 2024 as in v1.
  - The other regions' ERA5 requests were cancelled once the pool was decided.
- **Holiday calendars** (`config/holidays_v2.yaml`) from `docs/References/Holidays/`:
  - Delhi 2024: DoPT O.M. F.No.12/2/2023-JCA, Annexure I.
  - Maharashtra 2018–2020: state gazette, GAD public-holiday tables.
  - UP 2019–2020: transcribed but marked `used: false`.
- **Delhi SLDC monthly values:** `data/delhi_sldc_monthly_2023_25.csv`, from the SLDC Annual Report 2024-25, Section 8. Maximum and minimum demand from p. 12, energy from p. 14, for FY 2023-24 and FY 2024-25.
  - FY 2023-24 energy drives the seasonal calibration.
  - FY 2023-24 maximum demand drives the calibration on/off rule.
  - The p. 67 table gives the 2024-25 monthly peak times.
- **eMARC** (Prayas Energy Group, doi:10.7910/DVN/YJ5SP1, CC0 1.0): 56-source pool, Pune city 42 and Pune 14, cleaned to 33,980 complete days.

## 2. Audit table, source pool and holiday branch

- **Audit table:** `results/layer3_v2/emarc_audit.md` and `.csv`. All 116 mainline households: complete days, zero-energy days, complete holiday days, and complete days per day type and calendar month. Totals: 49,236 complete days, 2,031 of them zero-energy.
- **Mostly-zero exclusion** (§8 item 8, more than half of complete days at 0 kWh): H100 (0.736) and H111 (0.783), both Kanpur rural. That leaves 114 eligible households.
- **Source pool (approved deviation, 2026-11-19): 56 sources.**
  - **Excluded for the supply-cut signature (checks 1b/1c):** Gonda (12) and Kanpur rural (8 eligible). 27.4 % and 30.4 % of readings are exactly 0. More than half the households read 0 at once on 86 % and 80 % of dates, mostly 07–17 h. 92.4 % and 90.5 % of complete days are affected.
  - **Excluded for having no pre-monsoon coverage (check 1a):** Aurangabad (27) and 11 short Pune households. Their April–May fills would come from February or June–July, at a 5th-nearest median distance of 48 days (Aurangabad) and 45 days (Pune).
- **Supply-cut cleaning** (amended 2026-11-20; at least 3 households reporting **[our choice]**, counted either over all of a region's households or over its pool households):
  - Pune 2019-03-19, 00:00–14:45;
  - Pune 2019-09-26, 10:45–11:00 and 11:30–11:45;
  - Pune 2019-10-04, 15:15–15:30;
  - no Pune city dates.
  - 29 pool complete days were removed, leaving 33,980. The minimum candidate count is 6, above K = 5.
- **Re-assignment** (same stream rule as v1):
  - eligible SGCC consumers: 10,717 of 20,872;
  - feeder households: 3,016 of 5,824 (by v1 source region: Aurangabad 1,363, Gonda 616, short Pune 541, Kanpur rural 496).
  - Each of the 56 sources serves 85–128 feeder households (median 103.5).
- **Holiday branch: holidays folded into the weekend type on both sides** (user decision 2026-11-19). The LSTM holiday flag is dropped.
  - The run sheet's 80 % / 3-day test was not the deciding rule. It would have passed anyway: 116/116 mainline households and 56/56 pool households have at least 3 complete holiday days (pool minimum 19).
  - Calendars used: Delhi 2024 for simulated days, Maharashtra 2018–2020 for source days.
- **README caveats:** the Delhi list is the central-government offices' list, and the UP lists are Kanpur Nagar district copies of the state notification. UP is unused.

## 3. Bands and V1–V6

**Bands:** `results/layer3_v2/validation_bands.json`, committed in A before any v2 data.
- 2,000 household resamples, rng 20261118 **[our choice]**, 2.5–97.5 %.
- Computed over the 56 cleaned sources.

**Simulated side:**
- 5,327 honest households (of 5,824), all 366 days, true load × f(d);
- the median within each source, then over the 56 sources (V2: means).

| # | v2 | eMARC [band] | Band width | Result |
|---|---|---|---|---|
| V1 within-month shape correlation | 0.4895 | 0.5120 [0.4852, 0.5371] | 0.0519 | pass |
| V2 share of zero-energy days (mean) | 0.0264 | 0.0276 [0.0131, 0.0452] | 0.0321 | pass |
| **V3 lag-1 autocorrelation, household** | **0.6326** | 0.8053 [0.7698, 0.8466] | 0.0768 | **FAIL** |
| V4 weekend/weekday ratio | 1.0266 | 1.0191 [1.0081, 1.0380] | 0.0299 | pass |
| V5 energy vs temperature anomaly r | 0.1481 | 0.1540 [0.0980, 0.2133] | 0.1153 | pass |
| V5 null (eMARC year swap) | n/a | 0.0244 [0.0059, 0.0502] | 0.0443 | no pass rule |
| V5 raw-temperature r | 0.4634 | 0.4695 [0.3688, 0.6069] | 0.2381 | no pass rule (inside) |
| **V6 mean \|Δ % time\| vs SLDC 2024-25** | **11.87** | v1: 3.3515 | n/a | **FAIL** (now descriptive) |

**V5 details**
- **Rule:** V5 kept its pass rule, because the real and null eMARC bands do not overlap.
- **Edge days:** days whose ±30-day window is cut off by a series edge are excluded on both sides **[our choice]**. That leaves 30,741 eMARC days (3,239 excluded) and 60 days per simulated household.

**V6, reported alongside without a pass rule.** V6 is partly calibrated: the seasonal calibration was fitted on Delhi FY 2023-24 monthly energy, and calibration is ON.
- **Assumptions:** SLDC energy is system-wide; intraday shapes remain Pune's.
- **Maximum \|Δ % time\|:** 28.06 (v1: 11.30).
- **Min/peak:** 0.147 (SLDC: 0.168; v1: 0.282).
- **% time above each level, v2 feeder vs SLDC:** the curves diverge in the middle. At 0.51 of peak, the feeder is above the level 22.2 % of the time and SLDC 45.8 %. At 0.37 of peak, 54.3 % and 80.8 %.

**Monthly peak time of day vs Delhi 2024-25 (p. 67).** No pass rule. The SLDC reference is system-level, not residential.

| Month | v2 feeder (date) | SLDC | v1 feeder |
|---|---|---|---|
| Apr | 23:15 (04-18) | 15:20 | 20:30 |
| May | 00:00 (05-31) | 15:36 | 21:45 |
| Jun | 23:15 (06-18) | 15:05 | 20:45 |
| Jul | 08:30 (07-30) | 15:17 | 21:00 |
| Aug | 07:45 (08-23) | 15:22 | 21:00 |
| Sep | 07:45 (09-05) | 15:22 | 20:45 |
| Oct | 06:45 (10-01) | 15:30 | 20:15 |
| Nov | 06:45 (11-01) | 18:03 | 20:00 |
| Dec | 08:45 (12-23) | 10:50 | 19:30 |
| Jan | 09:00 (01-18) | 11:44 | 20:00 |
| Feb | 08:45 (02-03) | 10:00 | 20:00 |
| Mar | 07:45 (03-06) | 19:05 | 20:00 |

v2 peaks late at night in April–June and in the early morning in the other months. Delhi peaks in the afternoon from April to October. v1 peaked every month in the evening.

**Items reported without a pass rule (run sheet §3)**
- **Flat honest days repeated on v2:** **0**. These are honest household-days with positive energy and a constant 96-block profile, in qualifying household-months (addendum J1 rule), out of 1,892,508. v1 had 1,363 (injection 2); raw eMARC has 0. No complete day in the pool is flat.
- **Continuation share:** 0.1997 (0.2002 after day 1).
- **Truncation, standardised-anomaly basis (the selection basis):** z_D outside the source's candidate range on 2.07 % of source-days.

  | Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | Outside range (%) | 0 | 0 | 2.9 | 0 | 1.1 | 13.0 | 4.5 | 0.3 | 3.1 | 0 | 0 | 0 |

- **Truncation, absolute-temperature basis** (`source_checks.json` `truncation_56`, the reason for the anomaly matching): 73.7 % overall.

  | Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | Outside range (%) | 100 | 57 | 29 | 16 | 91 | 100 | 88 | 100 | 95 | 88 | 29 | 90 |

- **Household counts:** section 4.
- **Holiday branch:** section 2.
- **DT peak loadings against v1:** section 5.
- **Transcription disagreements:** section 7.

## 4. Population under the diversity-aware counts

| Bus | v2 diversity-aware (frozen) | V-a rule (C0, stopped run) | v1 pinned |
|---|---|---|---|
| 611 | 262 | 340 | 393 |
| 634 | 702 | 799 | 926 |
| 645 | 262 | 340 | 393 |
| 646 | 374 | 460 | 532 |
| 652 | 185 | 256 | 296 |
| 670 | 324 | 400 | 463 |
| 671 | 2,018 | 2,308 | 2,673 |
| 675 | 1,435 | 1,685 | 1,951 |
| 692 | 262 | 340 | 393 |
| **Total** | **5,824** | **6,928** | **8,020** |

- **Thieves:** 497 of 5,824 (v1: 684 of 8,020). By attack: h1 85, h2 79, h3 97, h4 82, h5 73, h6 81. Streams `theft.pick/v2` and `theft.attack/v2` **[our choice]**, with SGCC prevalence p as in v1.
- **Honest households:** 5,327.
- **Count rule:**
  - For each DT phase, n solves n × ADMD(n) = the phase's design load (the bus LV phase P × the DT's share of rating).
  - ADMD(n) is the median over 1,000 draws (stream `diagnosis.admd/v2` **[our choice]**) of the 2024 maximum of the mean load of n households.
  - It is linear in 1/n **[our choice]** and anchored at 1/n = 0 on the expected-series peak, 0.50044 kW, so the V-a rule is recovered for large n.
  - Bus N = round(sum of its phases' n) **[our choice]**.
  - The curve is frozen in `config/dataset_v2.yaml`.
- **Offline masks (V-b):** 13,924 household-days.

## 5. Layer 1 acceptance (v2 year, 35,136 steps)

| Check | v2 | v1 | Result |
|---|---|---|---|
| IS 17036 band at the 11 kV buses [0.90, 1.10] | 0.984–1.053 pu, 0 steps out | 0.982–1.066 pu, 0 steps out | pass |
| DT phase loading ≤ 1.5 pu (IEC 60076-7 Table 4) | max 1.081 pu | max 1.327 pu | pass |
| DT loss check (within 5 %) | max \|rel\| 0.0039 | 0.0034 | pass |
| Energy identity | residual −0.195 kWh (tol 1.448) | n/a | pass |
| SLDC shape validation (V6) | see section 3 | n/a | V6 failed |

**Reported alongside:**
- LV voltage 0.953–1.032 pu (v1: 0.936–1.026);
- steps outside the 0.95–1.05 target: 6 (v1: 1,369);
- energy losses 2.16 % (v1: 2.61 %);
- maximum 11 kV VUF 1.55 % (v1: 1.68 %);
- OLTC taps 1–6, 6.9 operations a day on average (v1: taps 2–8, 8.8);
- feeder balance residual 2.5e-8 MW.

**DT peak loading per phase, v2 against v1** (buses 652, 611 and 645 flagged). Hours above 1 pu are in brackets where they are not zero.

| DT | v2 a | v2 b | v2 c | v1 a | v1 b | v1 c |
|---|---|---|---|---|---|---|
| **dt_652_1** | 0.997 | 0.951 | 0.924 | 1.327 (78.25 h) | 1.099 (13.5 h) | 1.072 (1.75 h) |
| **dt_611_1** | 1.054 (0.75 h) | 0.836 | 1.078 (0.75 h) | 1.085 (21.75 h) | 1.008 (0.5 h) | 1.066 (0.75 h) |
| **dt_645_1** | 0.923 | 0.778 | 0.922 | 1.110 (5.25 h) | 0.897 | 0.943 |
| dt_634_1 | 1.081 (1.0 h) | 0.933 | 0.919 | 1.247 (139.75 h) | 0.915 | 0.890 |
| dt_646_1 | 0.850 | 0.823 | 0.787 | 0.802 | 0.845 | 1.044 (2.75 h) |
| dt_670_1 | 0.165 | 0.460 | 0.781 | 0.112 | 0.552 | 0.940 |
| dt_671_1 | 0.855 | 0.898 | 0.899 | 0.965 | 1.017 (1.0 h) | 1.003 (0.25 h) |
| dt_671_2 | 0.845 | 0.935 | 0.890 | 0.890 | 0.880 | 0.938 |
| dt_671_3 | 0.941 | 0.832 | 0.932 | 1.037 (3.5 h) | 0.939 | 0.941 |
| dt_675_1 | 0.731 | 0.191 | 0.628 | 0.877 | 0.140 | 0.603 |
| dt_675_2 | 0.744 | 0.207 | 0.580 | 0.918 | 0.142 | 0.634 |
| dt_675_3 | 0.811 | 0.225 | 0.632 | 0.884 | 0.148 | 0.720 |
| dt_692_1 | 0.959 | 0.742 | 1.005 (0.25 h) | 1.003 (0.25 h) | 0.994 | 1.141 (1.75 h) |

**Prediction against the result:** the no-power-flow prediction (`counts_prediction.json`, variant a) gave a maximum of 1.057 pu on dt_634_1_a. The run gave 1.081 pu on the same phase, within the 8.4 % pu-conversion bias reported with the prediction.

**Stopped run (V-a counts, 6,928 households), kept in `results/layer3_v2/stopped_run_va_counts/`:**
- dt_652_1 phase A reached 1.604 pu and phase C 1.702 pu, failing the 1.5 pu limit.
- That led to the diagnosis (`dt_diagnosis.json`) and to the diversity-aware counts (C1).

## 6. Fault events and feeder-head current (v1 relay, `config/relay.yaml`)

**Feeder-head current, v2 against v1**

| | v2 | v1 |
|---|---|---|
| Maximum head load current over the year | **177.28 A** | **218.29 A** |
| Relay pickup Is / maximum head load current | 261.95 / 177.28 = 1.478 | 261.95 / 218.29 = 1.200 |
| Maximum feeder-head power | 2,994.1 kW (2024-08-23 07:45) | 3,635.0 kW (2024-02-14 20:00) |

**Network checks** (`results/faults_2024_v2/summary.json`; all asserted checks passed, relay not re-set):
- 632 three-phase hand check: relative error ~0.
- Is below the 601 ampacity of 730 A.
- Remote three-phase fault at 652: 0.943 kA, I/Is 3.60 (≥ 1.5).
- Earth-fault residual over the year: ~2e-13 A, below 0.5 × EF pickup (65.49 A). This is a model-symmetry check, not evidence of relay security, as in v1.
- Pickup above the maximum load current: margin 1.478.
- Classification matches the simulated bins: 9,200 of 9,200 bursts.
- No 3PH or LL fault fails to trip.

**Events** (same 200 definitions as v1):
- 200 faults and 200 quiet windows. Types: 3PH 57, LLG 49, LL 47, SLG 47.
- 200/200 cleared, 127 by the phase element and 73 by the earth-fault element.
- Clearing time: median 0.50 s, range 0.29–1.14 s.

## 7. Twins, lockstep and transcription disagreements

**Twins and lockstep, recomputed on the generated year (dry-run items c–d)**

| Statistic | Generated year | Dry run (Z10) |
|---|---|---|
| Household-days with a twin, same DT | 61.9 % (non-zero days 60.8 %) | 67 % |
| Household-days with a twin, feeder-wide | 99.96 % | n/a |
| Largest identical group, feeder-wide | 78 (non-zero) | n/a |
| Largest identical group, same DT | 16 (non-zero) | n/a |
| Household-days in lockstep runs ≥ 7 days | 4.5 % | 4.9 % |
| Lockstep run length (median, p90, max) | 1, 2, 27 days | n/a |

- **Largest identical group per DT:** 611 20, 634 55, 645 30, 646 31, 652 18, 670 20, 671_1 55, 671_2 40, 671_3 52, 675_1 38, 675_2 30, 675_3 32, 692 20. These counts include zero-energy days.

**Transcription disagreements**
- **Holidays** (`holiday_transcription.md`): both readings agree in every set, with no weekday mismatches (Delhi 2024 0 of 17; Maharashtra 0 of 24 each year; UP 0 of 25 and 0 of 26).
  - One anomaly is recorded, not resolved: UP 2020's Guru Gobind Singh Jayanti (2 Jan, Thursday) is an executive-order holiday. It is not used, and UP is unused anyway.
- **SLDC monthly values:**
  - 23 overprinted chart labels across 13 quantity-months. Those values are from the PDF text layer and are flagged in the CSV.
  - The p. 14 energy legend says 2023-24 for both series; the years were assigned from the p. 21 annual totals.
  - The 2024-25 maximum demand for November and February disagrees with the p. 67 table.
- **FY 2023-24 maximum demand** (calibration rule, Apr→Mar, MW; ‡ = overprinted):

  | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Jan | Feb | Mar |
  |---|---|---|---|---|---|---|---|---|---|---|---|
  | 5,422‡ | 6,916 | 7,226 | 7,398 | 7,438 | 6,993‡ | 5,583 | 4,320‡ | 4,884 | 5,816‡ | 5,406 | 4,482‡ |

  - The peak is August, which is not overprinted, so calibration is ON.
  - Jul–Sep / May–Jun = 1.029.

## 8. emarc_row audit

`results/layer3_v2/emarc_row_audit.md` lists every use of the household `emarc_row` field in `src/`, `scripts/` and `tests/` (7 uses).
- **On the v2 path:** only the field definition and `generator_v2.build_households_v2`. In v2 the field is an exact index into the 56-source pool (tested).
- **Other consumers of `HouseholdSet`:** none reads `emarc_row`. The fields they do read were checked for their v2 meaning.
- **Result:** no downstream use depends on the v1 meaning, and no change is needed beyond the field comment.

## 9. Step E switches (for Stage 5.2; not touched)

Two places rebuild the v1 population with `simulation.build_population()`. In Stage 5.2 both must take the v2 population (`simulation_v2.build_population_v2`):
- `src/data_source/ntl_inputs.py:73`: the theft-engine input builder;
- `scripts/reinject_theft.py:57`: theft re-injection.

`scripts/run_faults.py` already takes `--dataset v2`. No engine was started.

## 10. Deviations from the run sheet, with reasons

Approved by the user before the results they affect, unless marked otherwise.

| Date | Deviation | Reason |
|---|---|---|
| 2026-11-19 | Holidays folded into the weekend type on both sides; LSTM holiday flag dropped | User decision at the step A stop; the 80 % / 3-day branch rule was not used |
| 2026-11-19 | Source pool of 56 (Pune city 42 and Pune 14); Gonda, Kanpur rural, Aurangabad and 11 short Pune households excluded | Supply-cut signature (checks 1b/1c); no pre-monsoon coverage (check 1a). Numbers in section 2 |
| 2026-11-19 | ERA5 at the Pune point only | Follows from the pool |
| 2026-11-19 | V2 as the mean, not the median | As a median, V2 is 0 on the eMARC side and tests nothing |
| 2026-11-20 | Supply-cut cleaning: all-zero block with at least 3 reporting **[our choice]**, over all of a region's households or its pool alone | User decision after checks 1b/1c (amended rule); dates in section 2 |
| 2026-11-20 | Selection by standardised temperature anomaly (z_D vs z_P, ±30 days) instead of absolute temperature | Absolute matching left Delhi outside the candidate range on 73.7 % of source-days |
| 2026-11-20 | V5 on ±30-day anomalies; edge days excluded **[our choice]**; year-swap null; the pass rule kept only if the bands do not overlap (it was kept) | User decision before the bands were committed; the raw-temperature r is still reported |
| 2026-11-20 | Seasonal calibration f(d) from Delhi FY 2023-24 monthly energy, interpolated (circular **[our choice]**) and normalised | Pool monthly shares differ from Delhi's (ratio 0.67–1.56); replaces the recorded V6 fallback |
| 2026-11-20 | k = 10 (Z10), keeping up to k candidates (stop below K = 5) | Chosen from dry-run items a–g before any V1–V6 or SLDC 2024-25 comparison |
| 2026-11-20 | V6 pass rule: mean \|Δ % time\| ≤ v1's 3.3515 | Set before any v2 result |
| 2026-11-20 | Fault events with the v1 relay; network checks on the v2 year first | Run sheet: relay unchanged |
| 2026-11-20 | Diversity-aware household counts (5,824 instead of the V-a 6,928) | Step C stopped on DT 652 above 1.5 pu with V-a counts. Set before the rerun |
| 2026-11-20 | Calibration ON by the pre-set rule (FY 2023-24 peak in August) | Pre-set rule recorded before the rerun |
| 2026-11-20 | **After the results:** V6 recorded FAILED and reclassified as descriptive; data model unchanged | SLDC is system-level, not residential; the v1 bar reflects v1's averaged monthly shapes |
| 2026-11-20 | **After the results:** V3 recorded FAILED; data model unchanged; reported as the cost of Z10; DT-level lag-1 added (descriptive) | User decision |

**Other [our choice] values** (all recorded in `config/dataset_v2.yaml`):
- the expected-series weighting;
- the 2020-02-29 null mapping;
- one-sided anomaly windows at calendar-year edges;
- the ADMD stream, grid and interpolation;
- bus-level rounding;
- the theft streams.

## 11. Files

**Committed in C:**
- `config/dataset_v2.yaml`: the frozen data model, with the Checkpoint V status in its header.
- `scripts/dataset_v2_checkpoint.py`: adds the flat-days check, the post-hoc DT lag-1, the population and the feeder-head current.
- `results/layer3_v2/checkpoint_v.json`.
- This report.
- `results/layer3_v2/progress.json`.

**Generated caches** (git-ignored, regenerable): `results/year_2024_v2/` and `results/faults_2024_v2/`.

Stop after commit C. Next: the Stage 5.1–5.3 instructions.
