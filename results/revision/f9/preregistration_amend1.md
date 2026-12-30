# F9 pre-registration amendment 1: G11 stress tests of the seasonal-factor source and the calendar

Technical record for the authors, not paper text.  Written 30 Dec 2026 about 17:30 IST, while the pre-registered
`load` group was running, before any F9 label was read (no `results/revision/f9/<Y>/labels_opened.json` exists).
Committed and tagged `revision-f9-cp1-amend1`.  `preregistration.md` is not changed (the scorer checks it against
`revision-f9-cp1`).

## 1. Why

Rule G11 (`results/final/revision/revision_fix_plan.md` section 0): where a result relies on a modelling assumption,
sweep or swap the assumption and report what changes.  Two assumptions are new in F9 and had no stress test in the
cp1 pre-registration:

1. the seasonal-factor source: the frozen formula on Delhi SLDC energy of the year's own 12 calendar months (2024 used
   FY 2023-24);
2. the calendar: the year's own weekdays and DoPT holidays (2024 used its own).

## 2. What does not change

Years, inputs, code of the primary run, streams, criteria, reading rule, parallel groups and order of
`preregistration.md`.  No primary result is re-run, re-drawn or re-scored.  G11 is descriptive: it adds a table of
what changes; it gives no pass / fail of its own and changes no primary verdict.

## 3. Design (code: `src/revision/f9_g11.py`, `scripts/revision_f9_g11.py`; tests `tests/revision/test_f9_g11.py`)

### 3.1 Seasonal factor (sweep and swaps)

The factor multiplies every household's day d by the same f(d) and does not enter the day selection
(`generator_v2.household_kwh`).  A variant f_alt therefore scales the load of day d by r(d) = f_alt(d) / f(d) for
all households.  Variants, each built by the frozen formula (energy normalisation kept; the test checks
sum f E = sum E for every variant):

| Variant | Definition | Years |
|---|---|---|
| `fy_basis` | SLDC rows of the FY starting April of year-1 (the 2024 convention) | 2023 only (FY 2022-23).  2022 would need April-December 2021 (excluded COVID-19 year); 2019 would need April-December 2018 (never transcribed).  Not estimated. |
| `sldc_2024` | the frozen 2024 rows (FY 2023-24) on the year's days: what keeping the 2024 factor would give | all |
| `flat` | f = 1 (no seasonal factor) | all |
| `alpha_a` | f_a = 1 + a (f - 1), a in {0, 0.5, 1, 1.25, 1.5, 1.75, 2, 2.5} (a = 1 is the run; a = 2.5 is the largest grid value that keeps f > 0 in every F9 year: 2019 reaches 0 at a = 2.66) | all |

Measurement (no power flow): the primary year's metered DT loading K_p and feeder-head current and power rescaled by
r(d) (`f9_g11.proxy_eval`).  Voltage and loss effects are ignored.  Their size is measured, not assumed: for each year,
a 3-day power-flow window centred on the primary run's day of maximum DT loading is re-simulated with the variants
`sldc_2024` and `alpha_2.0` (same streams, same selection), and the proxy is compared with it step by step
(`window` stage).  Fixed before running: the proxy is called adequate if the largest relative K_p difference (steps
with K_p > 0.1) and the largest relative head-current difference are both <= 2 %; otherwise the proxy results are
reported with the measured error and labelled approximate.

### 3.2 Calendar (swap)

Alternative: the 2024 Delhi day types (frozen calendar, `config/holidays_v2.yaml`) at each day's 2024 month-day
position, i.e. what mapping onto the 2024 calendar would have given.  The calendar changes which source days are
selected, so this is a full-year power flow per year (`cal2024` stage) with the year's own F9 streams
(`revision.f9.<Y>.*`).  The reuse is deliberate: the comparison is paired (same random numbers, same theft and fault
draws, same weather and factor), so every difference comes from the calendar.  It is not a new test set and no new
stream is created.  The label-carrying files of these runs are sealed unread in `results/year_<Y>_f9/g11/cal2024/sealed/`
and are never scored.

### 3.3 Quantities reported per variant and year (none needs a label)

- maximum metered DT phase loading K_p (unscaled; Layer 1 limit 1.5 pu) and at the E2 alert scale f = 1.387 (limit
  1.5 pu);
- maximum feeder-head current against the frozen relay pickup (`config/relay.yaml` via `e6_perturb.variant_relay`),
  head energy and peak;
- thermal event DT-day counts at the 244 test origins, both parameter sets, 98 / 120 / 140 degC (frozen reference run,
  the `f9_thermal.counts` rule; the same counts the scorer computes for the primary run);
- calendar run only: Layer 1 acceptance with energy identity (frozen checks), number of days whose type changes.

Break points (sweep): the smallest swept a at which K_p (unscaled) > 1.5 pu, K_p at f > 1.5 pu, or the pickup is not
above the maximum head current.  "Robust" may be said of a check only if no variant flips it; the thermal counts are
reported side by side (the pooled gate of 20 main-set 98 degC events is stated for each variant that covers all three
years).

Not covered, and why: fault detection, C1, Jokar and balance under the variants.  These need labels of the varied
data (a second reading of sealed sets or new sealed sets and a new scorer); time and rule G8 / no-re-scoring keep them
out.  Reported as a limit.

## 4. Compute and order

One heavy-queue job after the four pre-registered groups and after the scoring: `revision_f9_g11.py run` = per year one
worker running `window` then `cal2024` (single-threaded, 3 workers at once as the measured `load` group), then
`analyse` (`results/revision/f9/g11.json`).  Projected: windows about 5 min, calendar years about 1 h 45 min (as the
primary `load`), analysis about 5 min.  Resumable per-stage markers in `results/year_<Y>_f9/g11/markers/`.  Stop rule
of `preregistration.md` section 7 applies; G11 is the first thing cut.

Scratch check before this commit (not a result): a 1-day window of 2023 on the 2024-calendar library ran through the
frozen run_year, the acceptance checks and the energy identity (passed), and sealing, with the read guard passing
(`results/year_scratch_f9/g11test/`, git-ignored).
