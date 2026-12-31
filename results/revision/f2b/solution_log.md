# F2b solution log (round 2 of F2): causes, candidates, chosen solution

Written 29 Dec 2026 before the F2b pre-registration. Branch `revision/f2b-household-gaps` (worktree `SmartGrid-wt/e5`),
from `revision/integration` 66d9689. Technical record for the authors, not paper text.

**Status of this round.** F2b is an extension designed **after the round-1 (f2) sealed results were seen**. The round-1
result (`results/revision/f2/report.md`, verdict **partial**) stays the result of record for F2; F2b is reported next
to it. The round-1 sealed set is used here only to re-report what failed. Every design choice below is fixed on
**development draws only**: base v2 (the simulated year F2 used for development), streams `revision.f2b.dev/*`. The
claim of improvement rests only on a new sealed set (§6).

Short names: `CAUSE` = `results/revision/f2b/dev/cause.json`, `CAND` = `results/revision/f2b/dev/candidates.json`,
`S1` = `results/revision/f2/summary.json` (round-1 sealed), `PR1` = `results/revision/f2/preregistration.json`,
`D1` = `results/revision/f2/dev/`. Development numbers are design evidence, not test results.

---

## 1. What failed in round 1

| Item | Round-1 result (sealed) | Criterion | Kind |
|---|---|---|---|
| F1. DT-day MAE, group C, `hh_episodes` 10 % | `f2` 11.27 … 12.01 kWh on 10/10 seeds (`S1` `scenarios.hh_episodes.levels[1].variants.f2.mae_kwh_min_median_max`) | ≤ 9.857 kWh (`PR1` `criteria.dt_day_mae_band.max_kwh`) | **fails the pre-registered verdict** (fix verdict partial) |
| F2. Head-meter drift | `f2` out of band at ±0.25 % end-of-year head drift (`S1` `g11.g11_head_drift.breaking.f2`) | G11 stress, no verdict | weakness |
| F3. Daily noise on balance A | `f2` out of band at s = 0.5 % (2 of 3 seeds); flag fires on noise alone from s = 0.05 % (`S1` `g11.g11_ratio_noise.levels`) | G11 stress, no verdict | weakness |
| F4. 60-day common outage block | `f2` −1.31 … +4.47 % (`S1` `scenarios.long_blocks.levels[1].variants.f2`) | stress level, no verdict | weakness |
| F5. No outage at all | error +1.25 % (frozen) → +1.09 % (`gaps`/`f2`) (`S1` `g11.g11_head_drift.levels[i].gaps.error_pct`) | none | reported as a cost |
| F6. Reviewer note | the sealed test re-randomised only perturbations on the development year and theft truth | – | test design |

## 2. Cause analysis (development draws; `CAUSE`)

### 2.1 F1, DT-day MAE with household gaps

How a household gap enters a DT-day estimate (code: `ntl_engine.balance_estimates`, `balance_gaps.offline_estimate_ratio_of_sums`):
NTL^_B = E_DT − billed_online − E^_offline. Each offline household-day is filled by E^ = ρ̂ × (mean of the DT's
online households that day), ρ̂ a ratio of sums over the household's online days of the same month and day type
(round 1). The DT-day error is therefore (error without any imputation) + Σ over that day's offline households of
(E^ − what the meter would have read).

Measured on the v2 year and `hh_episodes` development draws (3 seeds per level, `CAUSE` `hh_episodes[i]`):

1. **Error floor without imputation error.** Replacing E^_offline by the would-have-reported values of the labels
   (oracle, development base only) gives a Jul–Dec DT-day MAE of 7.54 kWh unperturbed and 7.54–7.61 kWh at every
   household-gap level (`CAUSE` `base_unperturbed.oracle_offline_mae_kwh`, `hh_episodes[i].mae_kwh.gaps_oracle_offline`).
   So all of the MAE growth (round-1 `f2` 9.43–9.74 kWh at 5 %, 11.47–11.67 at 10 %, 15.93–16.21 at 20 %,
   `…mae_kwh.f2`) comes from the imputation. The floor itself is mostly a constant per-DT offset (DT meter and LV
   terms): removing each DT's mean error leaves 2.69 kWh (`base_unperturbed.mae_after_removing_per_dt_bias_kwh`,
   per-DT biases −13.9 … +15.9 kWh in `…per_dt_bias_kwh`).
2. **The imputation error is unbiased noise, independent across households.** Household-day error of the round-1
   imputer on the extra offline days: bias −0.007 … +0.015 kWh, s.d. 1.74–1.80 kWh (`…household_day_imputation_error_extra_days.round1_ratio_of_sums_month`).
   The DT-day sum of these errors has an RMS of 8.8–9.0 kWh at 5 % (≈ 26 offline households per DT-day), 12.8–13.0 kWh
   at 10 % (≈ 49) and ≈ 20 kWh at 20 % (≈ 99), equal to s.d. × √n within 0.97–1.05 at 5–10 % (1.12 at 20 %)
   (`…dt_day_imputation_error.rms_kwh_used_jul_dec`, `mean_offline_households_per_dt_day`, `independence_ratio`).
   The DT-day error variance therefore grows linearly with the number of offline households.
3. **No same-day imputer removes it.** On the same draws the household-day s.d. is 1.87–1.94 kWh for the frozen
   median of ratios, 1.66–1.72 for a ±14-day ratio of sums (`local14`), 1.69–1.75 for ±7 days, 1.72–1.79 and
   1.93–2.01 for adjacent-day bridges with weight 0.5 and 1 (persistence of a household's deviation does not help),
   and 1.65–1.68 kWh for the 30 most-correlated neighbours (`knn30_local14`, seed 0 of each level)
   (`…household_day_imputation_error_extra_days.<imputer>.sd_kwh`). The best reduction is about 6 % of the s.d.;
   the DT-day MAE at 10 % with the best full-run imputer is 11.24–11.64 kWh (`…mae_kwh.gaps_with_imputer.local14`),
   still above 9.857. The household's day-to-day consumption is not predictable from its neighbours or its own
   history on this data: the information is lost when the meter is offline.
4. **Where it lands.** It is spread over all DT-days (household coverage of used DT-days at 10 %: median 0.89, 5th
   percentile 0.86, `…household_coverage_used_dt_days`); |error| correlates only 0.29–0.31 with the day's number of
   offline households (`…corr_abs_error_vs_n_offline`). By DT, the MAE grows most where the per-DT offset is small
   (e.g. `dt_671_1`, `dt_645_1`) and least where the offset is large and keeps the error's sign (`dt_634_1`,
   `dt_671_3`) (`…per_dt_mae_kwh_round1` against `…per_dt_mae_kwh_oracle_offline`). The 5 % missing DT-days filled by
   local fill are not the source: their MAE is 8.33–9.12 kWh (`…mae_kwh.f2_filled_dt_days_only`).
5. **Round-1 sealed, re-reported:** the same mechanism; `f2` 11.27–12.01 kWh at 10 % and 15.80–16.41 at 20 %
   (`S1` `scenarios.hh_episodes.levels[1|2].variants.f2.mae_kwh_min_median_max`); round 1's dev dry run had shown
   11.38–11.92 at 10 % (`D1/final_dry_run.json`).

**Classification.** Not a bias and not a scoring artefact: a DT-day estimate whose error is about 50 % larger is a real
loss for any use of DT-day values. It is an information limit of *same-day* estimation: no same-day imputer we tried
can meet the criterion at 10 %, so with round 1's same-day design the criterion could not be passed. The criterion is
kept as it is (primary verdict). What can change is the estimator: the imputation error is independent from day to
day while the true DT-day theft moves slowly, so information can be pooled across days.

### 2.2 F5, the +1.25 → +1.09 % shift with no outage

On the unperturbed year (0.65 % of household-days offline, `CAUSE` `base_unperturbed.offline_share`) the annual error
is +1.248 % with the frozen median-of-ratios imputation, +1.092 % with the round-1 ratio of sums and +1.070 % with the
true values on the offline days (`…annual_error_pct`). The shift moves the estimate toward the oracle: it removes the
small low bias of the median of ratios (round 1, `D1/imputation_bias.json`). **Harmless**: it is a correction, not a
cost; no criterion is affected.

### 2.3 F2 and F3, drift reference and noise on balance A

Balance A has two sides: r_d = (Σ_DT E_DT + L^_tech) / E_head. A change in r_d is equally explained by the DT meters
or by the head meter; nothing else in the data is free of theft (the billed sum contains theft, which rises through
the year as onsets accumulate, so a shared DT drift of either sign cannot be separated from theft growth on the
households' side). Round 1 chose the head meter as reference; the alternative (no correction) is exposed to DT drift
instead (frozen out of band at ±0.1 % common DT drift, `S1` `g11.g11_common_drift.levels`). **This is a limit of the
available meters, not a defect of the method**; a second theft-free reference (e.g. a check meter at the substation)
would be needed. The noise weakness (F3) is the same track seeing noise as drift; a noise-dependent flag threshold
could reduce false flags but would change the drift-flag criterion that round 1 passed, and there is no source for the
field noise of balance A. **No clear solution; not changed in F2b** (the round-1 drift layer is reused unchanged).

### 2.4 F4, the 60-day common block

Inside a 60-day common DT outage the local fill (±14 days, doubled until 3 used days) reaches days 30 or more days away
while theft rises through the year; the error then depends on where the block falls (`S1`
`scenarios.long_blocks.levels[1].variants.f2`: −1.31 … +4.47 %). A fill from the head meter (top-down balance on the
outage days) would use the very reference whose drift is the round-1 weakness (§2.3). It is a stress level with no
verdict. **Considered, not pursued.**

### 2.5 F6, the sealed base

Round 1 drew its sealed perturbations on the development year and its theft truth. A new base exists: injection 5
(F3), a fresh theft draw on the v2 year that F2 never used (§6).

## 3. Candidate solutions for F1 (development evidence, `CAND`)

All candidates act on the round-1 `f2` DT-day estimates; 3 development seeds per level; `CAND`
`aggregate_shrink_grid.<key>.<scenario|level>.mae_max` is the worst seed; `aggregate_f2` is round 1 on the same draws.

| Candidate | Unperturbed MAE | `hh_episodes` 5 / 10 / 20 % MAE (worst seed) | Annual error | Verdict |
|---|---|---|---|---|
| round-1 `f2` (reference) | 7.81 | 9.74 / 11.67 / 16.21 | within −0.21 … +3.05 % | fails at 10 % |
| better imputer (`local14` ratio, no shrinkage) | – | 9.33–9.59 / 11.24–11.64 / – (`runs[i].imputer_local14.mae_kwh_no_shrink`) | – | rejected: ≤ 4 % gain (§2.1 item 3) |
| completeness rule: withhold DT-days whose noise s.d. √V > s | 7.37–7.73 issued | at 10 %: s = 15 kWh issues 82 % of DT-days with MAE 9.89–9.95; s = 10 issues 46–47 % with 7.64–7.92 (`runs[i].withhold`) | – | rejected: meets the MAE only by withholding more than half of the DT-days; changes what is scored |
| unconditional smoothing (local trend only, w = 0, ±7 / ±14 days) | 8.32 / 8.38 | 10 %: 8.41–8.83 / 8.26–8.63 (`runs[i].unconditional_smoothing`) | – | rejected: worse than `f2` with no gaps |
| shrinkage, **trailing** trend (no future days), ±14 days, τ² 25 | 7.58 | 8.16 / 8.58 / 9.31 | **−5.79 … +2.07 %** (`aggregate_shrink_grid.trailing|hw14|tau25`) | rejected: the trend lags rising theft; annual biased low (down to −8.4 % at ±21) |
| **shrinkage, centred trend, ±14 days, τ² 25 (chosen)** | **7.64** | **8.34 / 8.50 / 9.08** | −0.17 … +3.07 % | chosen |
| shrinkage, centred, ±7 / ±21 / ±30 days, τ² 25 | 7.64 / 7.65 / 7.65 | 8.48 / 8.71 / 9.66; 8.28 / 8.45 / 8.97; 8.24 / 8.43 / 8.84 | as chosen | see choice |
| shrinkage, centred ±14, τ² 1 / 9 / 36 / 400 | 7.96 / 7.67 / 7.65 / 7.74 | 8.54 / 8.61 / 9.11; 8.38 / 8.51 / 9.07; 8.36 / 8.54 / 9.14; 9.15 / 10.02 / 11.79 | as chosen | see choice |
| `local14` imputer + chosen shrinkage | – | 8.03–8.31 / 8.07–8.61 / – (`runs[i].imputer_local14.mae_kwh_with_shrink_hw14_tau25`) | – | rejected: no consistent gain over the round-1 imputer |

The chosen shrinkage also leaves every other development scenario at or below round 1 (worst-seed MAE 7.64–7.75 kWh
for `hh_dcu`, `hh_dcu_with_dt`, `common_days` 10 %, `peak_months` 25 %, `blocks_common` 14, `ct_batch` [13, 0.5],
`ct_step` [13, 0.5], `long_blocks` 60, `intraday` 12, against 7.81–7.92 for `f2`; `aggregate_shrink_grid.centred|hw14|tau25`).

**The chosen solution (`src/revision/f2b_shrink.py`, variant `f2b`).** For each DT-day:

1. V_j,d = the variance of that day's imputation error, estimated **without labels** from the households' own online
   days: each household's in-sample spread around its neighbour ratio (s_i²), summed over the day's offline
   households and scaled by the day's neighbour mean². On development draws V is 8–33 % below the actual squared
   error (`CAUSE` `…dt_day_imputation_error.label_free_V_mean_kwh2` against `actual_mean_sq_kwh2`; the shortfall grows
   with the gap level); this is swept in G11 (`v_scale`).
2. A local trend T_j,d: the DT's ratio of netted estimate to DT energy summed over ±14 used days, times the day's DT
   energy.
3. NTL~ = T + w (NTL^ − T), w = τ² / (τ² + V), τ² = 25 kWh². A day with no offline household keeps its own value; a
   day with 49 offline households (V ≈ 135 kWh²) keeps about 16 % of it. Missing DT-days keep the round-1 fill. The
   annual estimate is the sum of NTL~.

**Why this one.** It attacks the mechanism (independent day-to-day noise of known size) and does not change the
annual sum materially; it needs no truth; on development draws it is the only candidate that meets the MAE band at
every household-gap level while also improving the gap-free case. **Choice of the parameters.** Centred, not trailing
(annual bias). ±14 days: ±21 and ±30 gain at most 0.07 kWh at 10 % (0.24 kWh at the 20 % stress level) while doubling
the delay and the window over which short changes are averaged; ±3 and ±7 are worse at every gap level. τ² = 25 kWh²:
the MAE is flat for τ² 9–36 at ±14 days and 25 gives the lowest unperturbed MAE.

**Costs.** (a) The estimate of a day is final only 14 days later. (b) On days with many offline households, a theft
change shorter than about the window is pulled toward the trend (swept in G11 `g11b_spikes`). (c) The DT-day
estimate is no longer a pure same-day balance: it pools neighbouring days in proportion to the day's noise; this must
be stated wherever DT-day values are used. (d) τ² is an assumption about how fast true DT-day theft moves; it is
not measured in the field.

**What it will not fix.** The per-DT offset that sets the gap-free floor (≈ 7.5 kWh); the head-meter reliance of the
drift layer (§2.3); balance-A noise (§2.3); long common DT outages (§2.4); the information itself (it pools, it does
not recover the offline readings). Data-concentrator days with no household online stay missing (round-1 rule).

## 4. Other weaknesses: summary of decisions

| Weakness | Decision | Reason |
|---|---|---|
| F2 head drift | not changed | two-sided identifiability of balance A (§2.3) |
| F3 noise on balance A | not changed | as F2; a noise-adaptive threshold would trade the passed flag criteria; no field-noise source |
| F4 60-day block | not changed | head-based fill relies on the head meter; stress level only |
| F5 +1.25 → +1.09 % | no action | a correction toward the oracle value (§2.2) |
| F6 sealed base | new base | injection 5 (§6) |

## 5. Criteria

**Primary (unchanged).** The round-1 criteria are copied from `PR1` `criteria` without change: annual band
−1.818 … +4.314 %, DT-day MAE band 9.857 kWh (Jul–Dec, every DT-day for the lf variants), level / scenario / group /
fix-verdict rules, drift-flag sensitivity ≥ 90 % and false-flag rate ≤ 5 %; the same 37 scenario levels × 10 seeds and
52 G11 runs. The recommended variant is `f2b`; `frozen`, `sas` (E5 skip-and-scale) and `f2` (round 1) are scored on
the same draws. `f2b` issues an estimate for every DT-day, so the MAE coverage is the same as for `f2` (nothing is
withheld).

**Secondary (re-anchored), justified before scoring.** Round 1 defined both bands relative to the unperturbed frozen
engine on the base it scored: the annual band as "unperturbed error ± the largest within-class-drift deviation"
(`PR1` `criteria.annual_error_band`: +1.248 % ± 3.066 pp) and the MAE band as "1.25 × the unperturbed Jul–Dec MAE"
(`criteria.dt_day_mae_band`). Both anchors are properties of the v2 theft draw. On a new theft draw the same
definitions give that base's own anchors: annual band = (frozen unperturbed error on the sealed base) ± 3.066 pp; MAE
band = 1.25 × (frozen unperturbed MAE on the sealed base). This is the round-1 definition, not a new tolerance. It is
not known before scoring whether it is looser or tighter than the primary; the report states which in its first lines.
If the sealed base's unperturbed frozen error already lies outside the primary band (or its MAE above the primary MAE
band), the primary criterion cannot be passed by construction and the report says so.

## 6. Sealed test design

- **Base: injection 5** (`results/year_2024_v2_inj5`, F3's sealed theft draw, streams `theft.pick/v2_inj5`,
  `theft.attack/v2_inj5`; F2 never used it). New: the thieves, their families (N1–N6) and onsets, and the thieves'
  metered readings (726 households have at least one different reading from v2; `results/revision/f2b/dev/inj5_check.json`).
  Not new: theft does not change the network, so the non-thieves' readings, the offline mask, the DT and head meters
  and L^_tech are those of the v2 year (`inj5_check.json` `same_offline_mask_as_v2` = true). The frozen engine runs on
  it unchanged (`engine_ran` = true; checked without reading any label). Truth: the frozen `evaluate.theft_truth`
  definition with the energy-reducing families (h1–h4 and N1–N5; N6 is load shifting like h5/h6),
  `revision_f2b_common.theft_truth` (equal to the frozen function on v2, unit test). The injection-5 labels were opened
  by F3 for its own scoring; F2b reads them only in the sealed run, after writing `labels_opened.json`.
- **Draws:** new streams `revision.f2b.sealed/<scenario>/L<i>/s<k>` (no `revision.f2b` name is used by any committed
  round-1 file; exploratory scratch runs before this log used `revision.f2b.explore/*` on the development base and are
  not reported).
- **G11 of the F2b assumptions** (no verdict, breaking point reported): `g11b_hh_episodes` 30 / 40 / 60 % extra
  offline household-days; `g11b_spikes` one-day theft bursts of 10–160 kWh on 2 % of DT-days with 10 % gaps (breaks the
  slow-trend assumption); parameter sweeps on the `hh_episodes` 10 % sealed draws (seeds 0–2): τ² 1 … 1600, half-window
  3 … 30, `v_scale` 0.25 … 4.
- **No full dry run before cp1.** A dry run of the frozen design on development draws of every scenario was queued (heavy job `f2b-dev-dry-run`, 00:39 IST) but was still waiting behind other packages' jobs at 01:20 IST and was withdrawn so that the sealed run can be queued in time for the freeze. The design rests on the candidate grid (`CAND`: unperturbed, all six group-C levels and seven group-A/B levels, 3 seeds each); every scenario type, the F2b G11 scenarios and the parameter sweeps were run through the scoring code on development draws in an unsaved smoke run (no number from it is used).
