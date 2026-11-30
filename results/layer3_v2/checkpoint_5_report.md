# Checkpoint 5 report: the three engines on dataset v2

Date: 2026-11-30, updated 2026-12-01 (Checkpoint 1 approved; F4 interval addenda and the owner's wording instructions added). Branch `feat/dataset-v2`. Written for the project owner. Every number carries its source
(file and JSON key, `fault` = `results/layer3_v2/fault/summary.json`, `ntl` = `results/layer3_v2/ntl/summary.json`,
`thermal` = `results/layer3_v2/thermal/summary.json`; v1 files are `results/layer3/fault/summary.json`,
`results/layer3/ntl_inj2/summary.json` and `results/layer3/thermal/summary.json`). **[our choice]** marks a
choice without a cited source. Proportions carry Wilson 95 % intervals, differences a paired bootstrap. The F4
intervals (cluster, moving-block and paired bootstrap, 2,000 resamples, `results/layer3_v2/interval_addenda.json`)
are all **added after results, descriptive**: they use the stored outputs only, re-run nothing and change no point estimate.

## 1. Outcome

**Done.** Stage 5 (D1 to F4) is closed. Fault and theft results were committed earlier and are compiled here
without re-running anything; F4 adds the missing intervals. The thermal LSTM was frozen (F2) under your decision D1 and tested once (F3).

Headlines on v2, in one line each:

- **Fault:** detection 100/100, type 90/100, zone 91/100 against the deepest-DT baseline's 67/100.
- **Theft balances:** 171.90 MWh estimated against 169.78 MWh true for the year (v1: 283.04 against 275.74), 1.2 % high.
- **Theft detector (per customer), h1–h4, update, ungated:** pre-registered macro P 0.471 / R 0.156 / AP 0.254
  [0.202, 0.343] next to pooled P 0.333 / R 0.152 (§4.3). The macro averages folds that flagged 1, 125, 15 and 15
  households. The honest-day flag rate is 0.382.
- **Thermal:** the LSTM beats persistence by 0.101 K [0.073, 0.133] over all 96 steps, a small gain (about 6.6 % of a
  1.53 K error) that changes no operational decision, because v2 has 0 hot-spot events. **The temperature input
  adds nothing:** without it the LSTM is 0.005 K better, interval [−0.015, +0.004], so the gain does not come from
  temperature.
- **F4 intervals (descriptive, after results):** zone engine − baseline +0.24 [0.14, 0.34], exact McNemar p 3.9e-5;
  feeder-day bottom-up bias +5.2 kWh [3.4, 7.3]; detector intervals in §4.3.

## 2. Commits and tests

| Commit | Content | Tests after |
|---|---|---|
| `8298b96` D1 | fault engine on v2, parameters frozen on the tuning half | |
| `64692b8` D2 | fault test half, run once | 596 passed (`results/layer3_v2/progress.json`) |
| `a0022bf` E1 | theft balances and offline sweep on v2 | |
| `3d477f3` E2 | detector frozen on January–June | |
| `5ba8fae` E3 | detector July–December test, once | |
| `e779ace` F1 | thermal reference and persistence anchor | |
| `f1b9b4e` F2 | LSTM size frozen under decision D1; `decide` step and tests | **600 passed** (597 + 3 new), 859.8 s, live tests ran |
| `9510c52` F3 | thermal test once, evaluate, addendum I, this report | 600 passed |
| F4 (this commit, 2026-12-01) | interval addenda on stored outputs (descriptive, after results); report revised | full suite, count in the commit message |

F2 detail (`thermal` key `lstm_selection`, `config/layer3_thermal_params_v2.yaml`):

- Decision D1, 2026-11-30, recorded in `results/layer3_v2/progress.json` before the freeze ran and before
  `forecasts_test.npz` existed. A candidate with any seed failing the Stage 3 divergence check is not
  selectable. Among the rest the frozen criterion applies (lowest mean hot-spot RMSE, tie-break fewer parameters).
- All six direct candidates are excluded (16 of 18 seeds diverged; each candidate has at least one).
  Six residual candidates remain, 0.7785 to 0.7861 K.
- Chosen: **residual 2×64**, 0.7785 K, 63,584 parameters. It is also the lowest over all twelve, so the
  exclusion did not change the choice and the tie-break was not needed.
- The stored selection was used and **nothing was retrained** (GPU training is not bit-reproducible).
- April baselines on the same origins: persistence 0.8058 K, seasonal naive 0.8148 K (`lstm_selection.baselines_april`).
  The six residual candidates lie 0.020 to 0.027 K below persistence and within 0.0076 K of each other, so the April selection hardly separates the sizes.

## 3. Fault engine

Frozen on the tuning half, tested once on the test half (100 faults, 100 quiet windows, 2,800 documents).
Parameters (`config/layer3_params_v2.yaml`): ρ* 2.00 (v1 1.70), coincidence 1, balance tolerance 0.10, δ 1.75 pp.

| Metric | v2 | v1 | Source key (fault) |
|---|---|---|---|
| Detection recall | 100/100 [0.963, 1.000] | 100/100 [0.963, 1.000] | `detection.recall` |
| Detection precision | 100/100 [0.963, 1.000] | 100/100 | `detection.precision` |
| Quiet windows with an alarm | 0/100 [0.000, 0.037] | 0/100 | `detection.quiet_windows_with_alarm` |
| Faults with more than one alert | 0 | 0 | `detection.faults_with_more_than_one_alert` |
| Type, 4 classes | 90/100 [0.826, 0.945] | 91/100 [0.838, 0.952] | `type.accuracy_4class` |
| Type, two-phase classes merged | 100/100 [0.963, 1.000] | 100/100 | `type.accuracy_merged_two_phase` |
| Zone | 91/100 [0.838, 0.952] | 85/100 [0.767, 0.907] | `zone.accuracy` |
| Zone, deepest-DT baseline | 67/100 [0.573, 0.754] | 70/100 [0.604, 0.781] | `zone.baseline_deepest_dt_accuracy` |
| Bus level (74 faults with a bus label) | 58/74 [0.677, 0.862] | 56/74 [0.648, 0.840] | `zone.bus_level_accuracy` |
| No-dip faults (11) detected | 11/11 [0.741, 1.000] | 11/11 | `no_dip.detected` |
| Detected before the breaker clears | 100/100 (flat baseline 92/100) | same | `addendum_g.detected_before_breaker_clears` |
| ρ margin, smallest head ρ of the 11 no-dip faults against ρ* | 2.327 against 2.00 (margin 0.327) | 1.768 against 1.70 (margin 0.068) | `addendum_g.rho_margin` |
| 2024 stream, dip alarms | 0 | 0 | `stream_2024.engine_dip_alarms` |
| 2024 stream, DT-meter unbalance alarms | 0 | 12 (675 DTs) | `stream_2024.engine_unbalance_alarms_dt_meters` |
| Zone errors | 9 upstream | 9 up, 5 down, 1 wrong branch | `zone.error_direction` |

**F4 addendum (added after results, descriptive; `interval_addenda.json` key `fault_zone`).** Paired bootstrap over
the 100 test faults, 2,000 resamples, stream `addenda.f4.fault_zone`: zone accuracy engine − deepest-DT baseline =
**+0.24 [0.14, 0.34]** (91 against 67). Exact McNemar on the discordant faults: 29 the engine gets right and the baseline
wrong, 5 the reverse, two-sided p = 3.9e-5. (None for v2 against v1: different data.)

**Can claim on v2**

- Every injected fault in the test half was detected, with no false alarm in 100 quiet windows and exactly one
  alert per fault.
- Detection precedes the breaker in all 100 cases, including 11/11 faults with no voltage dip, where a flat
  threshold finds 3/11.
- The type is right in 90 % of cases (100 % once LL and LLG are merged), and the zone in 91 %, against 67 % for
  "deepest DT that dipped".
- The 2024 stream raises no false dip or unbalance alarm.

**Cannot claim**

- Detection is **saturated by construction** (one relay clears every fault, so every DT is interrupted). It does
  not measure the ability to find a fault that only some DTs see.
- Zone results are per bus on a 13-DT feeder: 9 errors, all upstream. Nothing here says how the engine behaves
  with sectionalising devices, other relay settings or different networks.
- Consumer meters took no part. They cannot capture sub-second dips (IS 15959-2 persistence times), so the
  engine reads the head and DT meters only.
- The ρ* change (1.70 to 2.00) was re-tuned for the lighter v2 load, not a model improvement.

**How v1 and v2 differ for this engine.** v2's load is lighter (5,824 households against 8,020; maximum DT
loading 1.081 pu against 1.327), so the same fault drives a larger ρ: the ρ margin grew from 0.068 to 0.327.
Persistence does not matter to this engine (it reads 1-second bursts, not day-to-day load). Peak timing does not
matter either: the engine reads transients, not the load profile.

## 4. Theft engine

### 4.1 Balances (A1–A4; Layer 1 truth h1–h4)

| Metric | v2 | v1 (injection 2) | Source key (ntl, v1 `balance`) |
|---|---|---|---|
| Annual bottom-up estimate (A2 primary) | 171.90 MWh | 283.04 MWh | `balance.annual_mwh.year.bottom_up_primary` |
| True h1–h4 theft | 169.78 MWh | 275.74 MWh | `...true_energy_theft_h1_h4` |
| Un-netted (C) | 397.57 MWh | 666.42 MWh | `...un_netted_C` |
| Jul–Dec feeder-day bias / MAE / corr | +5.21 / 9.20 kWh / 0.990 (mean truth 682 kWh) | +21.38 / 23.96 kWh / 0.906 (1,105 kWh) | `balance.feeder.jul_dec_test.bottom_up_primary` |
| Jul–Dec DT-day bias / MAE / corr (λ = 0) | +0.40 / 7.89 kWh / 0.945 (mean truth 52.5 kWh) | +1.64 / 11.86 kWh / 0.955 (85.0 kWh) | `balance.dt.jul_dec_test.netted_lambda_0.all_dt_days` |
| Ê_offline against truth, Jul–Dec test | 67.55 against 67.85 MWh | 95.45 against 99.29 MWh | `progress.json` `5_2_theft.balance` |
| A − L̂_tech | −38.46 MWh (0.37 % of head) | −58.09 MWh | same |

Offline sweep (V-b), `ntl/offline_sweep/summary.json`, annual bottom-up estimate against 169.78 MWh true:

| Offline rate (realised) | Bottom-up | Ê_offline (neighbour), estimate / truth | Feeder-day MAE |
|---|---|---|---|
| 0.7 % (0.710 %) | 171.43 MWh | 72.04 / 71.87 MWh | 8.9 kWh |
| 2 % (1.998 %) | 171.35 MWh | 201.96 / 201.70 MWh | 15.2 kWh |
| 5 % (5.041 %) | 171.84 MWh | 509.91 / 510.17 MWh | 30.1 kWh |

The annual estimate stays within 1.2 % of the truth at every rate; the day-level error grows with the rate.
**F4 addendum (added after results, descriptive; `interval_addenda.json` key `balance`).** Moving-block bootstrap over
days, 7-day blocks **[our choice: weekly autocorrelation]**, 2,000 resamples, stream `addenda.f4.balance`; a drawn day
carries all its DTs. Bias and MAE (kWh), stored point and 95 % interval:

| Estimate | Window | Bias | MAE |
|---|---|---|---|
| Feeder-day bottom-up (A2 primary) | Jul–Dec | +5.21 [3.37, 7.32] | 9.20 [7.40, 11.40] |
| Feeder-day head-netted, corrected | Jul–Dec | +5.14 [3.28, 7.30] | 9.17 [7.55, 11.22] |
| Feeder-day head-netted, raw | Jul–Dec | −106.12 [−115.66, −96.32] | 106.12 [96.32, 115.66] |
| Feeder-day un-netted C | Jul–Dec | +693.86 [563.98, 896.12] | 693.86 [563.98, 896.12] |
| Feeder-day bottom-up | Jan–Jun | +6.38 [3.65, 10.43] | 8.83 [6.10, 12.39] |
| DT-day netted, λ = 0, all DT-days (2,392) | Jul–Dec | +0.40 [0.25, 0.56] | 7.89 [7.16, 8.72] |
| DT-day netted, λ = 0, fully online (604) | Jul–Dec | −0.31 [−1.20, 0.41] | 6.63 [6.01, 7.40] |
| DT-day un-netted B, all DT-days | Jul–Dec | +17.20 [9.94, 30.82] | 20.10 [13.09, 33.28] |
| DT-day netted, λ = 0, all DT-days (2,366) | Jan–Jun | +0.49 [0.28, 0.80] | 6.95 [6.23, 7.79] |

The feeder-day bottom-up bias is positive with an interval that excludes zero, but small: +5.2 kWh on a mean daily
theft of 682 kWh (0.8 %). The DT-day bias is +0.40 kWh on 52.5 kWh and excludes zero too; on fully online DT-days it
does not. Not covered (not stored as daily tables, no re-run): the median-offline-rule DT series, the ideal-meter
series and the offline sweep's day series. The other windows and series are in the JSON.

### 4.2 Per-customer detector (Jokar SVM, leave-one-attack-out; tuned on January–June, tested July–December once)

| Metric (update mode, ungated, primary) | v2 | v1 (injection 2) | Source key |
|---|---|---|---|
| Macro h1–h4: precision / recall / F1 / AP | 0.471 / 0.156 / 0.248 / **0.254** | 0.022 / 0.633 / 0.042 / 0.021 | `jokar.update.ungated.macro_energy_theft_h1_h4` |
| Macro h5–h6 (tariff shift): F1 / AP | 0.344 / 0.335 | 0.037 / 0.016 | `...macro_tariff_shift_h5_h6` |
| Static ablation, macro h1–h4: P / R / F1 / AP | 0.578 / 0.093 / 0.211 / 0.216 | 0.021 / 0.637 / 0.041 / 0.021 | `jokar.static.ungated...` |
| Precision at a 1 % inspection budget (prevalence 0.0125) | 0.299 | 0.013 (prevalence 0.012) | `jokar.update.precision_at_budgets.macro_energy_theft_h1_h4` |
| Precision at 2 % / 5 % | 0.195 / 0.100 | 0.020 / 0.017 | same |
| Honest-day flag rate, Jul–Dec | 0.382 [0.381, 0.382] (static 0.414) | 0.449 (all folds, `addendum_j.j3_flagged_honest_days`, per `progress.json`) | `jokar.honest_day_flag_rate` |
| Honest flag share by month (update), Jan–Apr / May–Dec | 0.04–0.07 / 0.34–0.51 | 0.24–0.28 / 0.39–0.57 | `jokar.drift_honest_flag_share_by_month` |
| Absorption of thieves by monthly update | 0.315 | 0.251 | `jokar.absorption_update` |
| Gate (DT balance) open on test DT-days | 2,388/2,392 (99.8 %) [0.996, 0.999] | 2,392/2,392 | `jokar.gate_open_dt_days` |

### 4.3 Macro (pre-registered) and pooled metrics, side by side

Both are reported and neither replaces the other (owner decision, 2026-12-01). Per-fold counts are stored
(`jokar.update.ungated.per_fold`); the intervals are the F4 cluster bootstrap (**added after results, descriptive**,
`interval_addenda.json` key `detector`): the resampling unit is the eMARC source group (56 groups, decision D3, because
households that copy one source are not independent), 2,000 resamples, stream `addenda.f4.detector`, percentile
interval; every point estimate below is the stored one, reproduced from the stored scores before bootstrapping.

Update mode, ungated, folds h1–h4 (energy theft):

| Metric | Macro (pre-registered): mean of the four folds | Pooled: counts summed over the four folds |
|---|---|---|
| Precision | **0.471** [0.350, 0.802] | **0.333** [0.190, 0.746] (52/156) |
| Recall | **0.156** [0.118, 0.197] | **0.152** [0.112, 0.198] (52/343) |
| F1 | **0.248** [0.178, 0.335] | 0.208 [0.152, 0.277] (new) |
| Average precision | **0.254** [0.202, 0.343] | 0.196 [0.137, 0.290] (new: AP over the four folds' households stacked) |
| Precision at a 1 % inspection budget (prevalence 0.0125) | **0.299** [0.265, 0.363] | 0.299 [0.265, 0.363] (388/1,296; equal because every fold-month has the same budget) |

Static ablation, same folds: macro P 0.578 [0.447, 1.000], R 0.093 [0.058, 0.130], F1 0.211 [0.140, 0.282], AP 0.216
[0.150, 0.337]; pooled P 0.711 [0.418, 1.000] (32/45), R 0.093 [0.058, 0.134], F1 0.165, AP 0.215 [0.145, 0.332];
precision at 1 % 0.272 [0.245, 0.366].

**Fold imbalance.** The macro averages four folds that flagged 1, 125, 15 and 15 households, so it is carried by the
three small folds, while the pooled value (52 of 156) is carried by h2, which flagged 125.

| Fold | Flagged (tp + fp) | TP | FP | Precision [cluster CI] | Recall [cluster CI] | AP [cluster CI] | Prevalence |
|---|---|---|---|---|---|---|---|
| h1 | 1 | 0 | 1 | 0.000 (undefined in 719 of 2,000 resamples) | 0/85 [0.000, 0.000] | 0.114 [0.050, 0.231] | 0.0157 |
| h2 | 125 | 27 | 98 | 0.216 [0.115, 0.700] | 27/79 = 0.342 [0.231, 0.462] | 0.291 [0.205, 0.427] | 0.0146 |
| h3 | 15 | 13 | 2 | 0.867 [0.636, 1.000] | 13/97 = 0.134 [0.059, 0.220] | 0.322 [0.208, 0.485] | 0.0179 |
| h4 | 15 | 12 | 3 | 0.800 [0.500, 1.000] | 12/82 = 0.146 [0.067, 0.237] | 0.289 [0.180, 0.454] | 0.0152 |

Reading the intervals:

- The precision intervals are wide and skewed (macro [0.350, 0.802], pooled [0.190, 0.746]): a few flagged households
  carry the ratio, and which source groups enter a resample changes who is flagged. Recall is tighter (about ±0.04).
  The 0.471 and 0.333 are therefore not different from each other with any confidence.
- A resample in which a fold flags nobody has no precision for that fold, and the macro skips it, as
  `evaluate.macro` does. This happens for h1 in 719 of 2,000 resamples (and h1's F1 is undefined throughout: no
  thief is flagged).
- The earlier Wilson interval for pooled precision, [0.264, 0.411], treated the 156 flagged households as independent
  and was far too narrow against the cluster interval [0.190, 0.746]. Pooled recall's Wilson interval, [0.118, 0.193], was close to the cluster one.
- AP is above the prevalence in every fold, with intervals that stay above it (lowest lower bound 0.050 against 0.016), so the ranking carries information. The frozen threshold's operating point is a different matter: it flags almost nobody in h1, h3 and h4 and 125 households in h2.
- The detector's result is therefore: **it ranks thieves well above chance (AP 0.254 [0.202, 0.343] against a
  prevalence of 0.0125), its fixed threshold is poorly calibrated across folds, and 38 % of honest days are flagged.**

**Zheng CNN on real SGCC labels** (v1 result, not re-run on v2: SGCC is unchanged, run sheet §5.2):
AUC 0.769, 0.759, 0.773 over three seeds, mean 0.767 against Zheng et al. Table III's 0.782
(`results/layer3/sgcc_full/summary.json` `seeds.<s>.test.auc`).

**Can claim on v2**

- The balances recover the year's theft energy within 1.2 % (171.9 against 169.8 MWh); the Jul–Dec feeder-day MAE
  is 1.3 % of the mean daily theft energy (9.2 of 682 kWh); the annual estimate stays within 1.2 % when 0.7 to 5 % of household-days are offline.
- At DT level the balance tracks theft with correlation 0.945, for a DT-day MAE of 7.9 kWh on a mean of 52.5 kWh.
- The per-customer ranking beats chance on v2 (AP 0.254 [0.202, 0.343], 20 times the 0.0125 prevalence); on v1 it was near chance
  (AP 0.021 against prevalence 0.012, 1.7 times). The detector can narrow a 1 % inspection list to about 30 % precision [0.265, 0.363].

**Cannot claim**

- The detector does **not** meet a useful operating point: macro precision 0.471 and recall 0.156, pooled precision 0.333 [0.190, 0.746] and recall 0.152, with 38 % of
  honest days flagged. The honest-day rate rises from 0.04–0.07 in January–April to 0.34–0.51 in May–December
  (a seasonal drift the monthly update does not remove; v1 drifted the same way, 0.24–0.28 to 0.39–0.57).
- Nothing about **real** Indian theft: the attacks are Jokar h1–h6 on Pune-derived loads, and the only
  real-label check (Zheng on SGCC, AUC 0.767) is a different method on Chinese data.
- Balances need a DT-level λ they cannot learn (no LV wires, so λ is only swept).
- 62 % of v2 household-days have an identical-curve twin on the same DT (56 sources for 5,824 households), so
  any neighbour-based result on v2 is partly inflated. Stage 5's detector uses each household's own history, not
  neighbours, but the tuning sample was drawn by whole source groups for this reason (run sheet §9).
- v2 honest days are noisier than real ones (V3 failed: household day-to-day persistence 0.633 against 0.805),
  so false-flag rates on v2 are probably **pessimistic** for real data. The direction is an inference, not a measurement.

**How v1 and v2 differ for this engine.** v1's honest days were nearly identical within a month (within-month
shape correlation 0.9999, 82 % of household-months at 0.999 or more); the Jokar detector therefore flagged
almost everything (v1 AP 0.021, honest-day rate 0.449). v2's honest days vary (median 0.489, real eMARC 0.510)
which exposes the detector's calibration instead (`ntl.addendum_j.j1_shape_similarity`, `progress.json`).
Load level: 5,824 households and 169.8 MWh theft, against 8,020 households and 275.7 MWh. Peak timing is not an
input to either balance or detector.

## 5. Thermal engine

### 5.1 Reference trajectories (F1, `thermal.reference`; v1 in brackets)

| Item | v2 | v1 |
|---|---|---|
| Annex E acceptance | passes | passes |
| Reference hot-spot events at 98 / 120 / 140 °C, `main` | 0 / 0 / 0 | 0 / 0 / 0 |
| Reference events, `table_e1`, at 98 °C | **0** | **47** |
| Peak θh, `main` | 78.35 °C (dt_634_1, 2024-06-17 21:45) | 95.97 °C (dt_634_1, 2024-06-25 21:30) |
| Peak rise over top oil, `main` | 45.29 K (dt_634_1, 2024-08-16 07:45) | 64.15 K (dt_634_1, 2024-02-14 20:30) |
| Loss of life, test window, mean per DT-day, `main` | 0.0804 h | 0.2155 h |
| True-current check, max abs θh difference | 0.297 K | 0.455 K (`reference.true_current_check.max_abs_diff_theta_h_k`) |
| Load–temperature correlation (daily mean K_oil against ERA5), pooled | **0.561** | 0.098 |

The brief's 69 K peak-rise estimate was a v1 plan figure; v1's recomputed peak is 64.15 K (`thermal.metrics.peak_rise_recompute`).

### 5.2 LSTM size selection (F2): see §2. All twelve candidates in `thermal.lstm_selection.candidates`

| Candidate | Mean hot-spot RMSE (K, April) | Parameters | Diverged seeds | April EV (seed mean) |
|---|---|---|---|---|
| residual 2×64 (**chosen**) | 0.7785 | 63,584 | 0/3 | 0.478 |
| residual 2×128 | 0.7804 | 225,376 | 0/3 | 0.477 |
| residual 2×32 | 0.7818 | 19,552 | 0/3 | 0.476 |
| residual 1×32 | 0.7820 | 11,104 | 0/3 | 0.469 |
| residual 1×64 | 0.7828 | 30,304 | 0/3 | 0.467 |
| residual 1×128 | 0.7861 | 93,280 | 0/3 | 0.463 |
| direct 2×128 (best direct) | 1.1050 | 225,376 | 2/3 | 0.050 |
| direct 1×128 | 1.2130 | 93,280 | 2/3 | 0.038 |
| direct 2×64 / 1×64 / 2×32 / 1×32 | 1.30 / 1.41 / 1.52 / 1.95 | | 3/3 each | negative |
| *Persistence* (April) | 0.8058 | | | 0.460 |
| *Seasonal naive* (April) | 0.8148 | | | 0.448 |

The v1 selection chose residual 1×64 (0.7732 K).

### 5.3 Test, once: May–December 2024, 244 origins, 8 monthly retrains, 3 seeds (F3)

`thermal.test_run` (1,045 s on the RTX 3050, no NaN), `thermal.metrics`. Seed-mean LSTM forecast. Pooled over
13 DTs and 244 origin days. θh error (K), forecast against reference, `main` parameter set (`table_e1` alongside).

| Model | 1 h RMSE | 6 h | 24 h | **All 96 steps RMSE / MAE** | `table_e1` all-96 RMSE |
|---|---|---|---|---|---|
| Persistence | 0.909 | 1.631 | 1.334 | **1.531** / 0.972 | 1.711 |
| Seasonal naive | 2.049 | 2.348 | 2.919 | 2.205 / 1.372 | 2.553 |
| LSTM with day-D ERA5 temperature | 0.900 | 1.551 | 1.324 | **1.430** / 0.908 | 1.591 |
| LSTM without temperature | 0.911 | 1.539 | 1.328 | 1.425 / 0.908 | 1.584 |
| *v1: persistence / LSTM (no temperature)* | 0.954 / 0.944 | 1.425 / 1.428 | 1.826 / 1.822 | 1.538 / 1.561 | 1.842 / 1.869 |

**Paired bootstrap** (resample test days, 2,000 times, rng 20261028, a day carries all 13 DTs; positive means
the LSTM with temperature is better; `thermal.metrics.main.bootstrap`):

| Statistic (all 96 steps) | v2 `main` | v2 `table_e1` | v1 `main` |
|---|---|---|---|
| RMSE persistence − LSTM(temp), K | **+0.101 [+0.073, +0.133]** | +0.119 [+0.086, +0.158] | −0.023 [−0.112, +0.065] |
| RMSE seasonal naive − LSTM(temp), K | **+0.774 [+0.511, +1.037]** | +0.961 [+0.636, +1.285] | +2.966 [+2.472, +3.440] |
| RMSE LSTM(no temp) − LSTM(temp), K | −0.005 [−0.015, +0.004] | −0.007 [−0.019, +0.005] | not run |
| Daily LoL error, persistence − LSTM, h | +0.00008 [−0.00010, +0.00025] | +0.00015 [−0.00026, +0.00056] | −0.0037 [−0.0102, +0.0024] |
| Daily LoL error, LSTM(no temp) − LSTM(temp), h | −0.000006 [−0.00016, +0.00014] | −0.00002 [−0.00038, +0.00032] | not run |

Reading it (every statement is on the stored numbers):

- **The LSTM beats persistence on v2 and did not on v1, by a small margin.** The v2 interval is entirely above zero:
  0.101 K, 6.6 % of persistence's 1.531 K. The gain is small and **changes no operational decision**: v2 has 0
  hot-spot events, so no alarm, lead time or loading decision differs between the two forecasts. The gain comes mostly from the 6 h horizon (1.631 against 1.551 K, point
  values; 1 h and 24 h differ by 0.009 and 0.010 K). The horizon-wise differences have no interval (the
  pre-registered bootstrap is on the pooled 96 steps).
- **Temperature does not help.** The ablation is nominally better by 0.005 K and the interval contains zero. The
  gain over persistence is therefore **not** attributable to the day-D temperature input; the ablation does not
  say what it is attributable to (the architecture, the training on the v2 load shape, or both). This is why the
  "can claim" below is limited to the small error reduction.
- The loss-of-life error is indistinguishable from persistence (intervals contain zero). Reference loss of life is
  small on v2 (0.081 h per DT-day).
- **Seed spread** (`seed_spread_hot_spot_rmse_k`, `main`, all 96 steps): LSTM(temp) 1.434 to 1.442 K, range
  0.0085 K (v1: 1.528 to 1.624 K, range 0.096 K). The seeds agree on v2.
- Negative forecasts clipped at 0: 211, 209 and 57 values for the three seeds with temperature and 190, 150 and
  154 without (`thermal.test_run.clipped_lstm_values`), out of 244 × 96 × 39 = 913,536 values per seed. Negligible (at most 0.023 %).
- K_p (diagnostic) RMSE: LSTM 0.0500, no-temperature LSTM 0.0499, persistence 0.0520, seasonal naive 0.0613
  (v1: 0.0284 for the LSTM and 0.0282 for persistence; `metrics.load_k_p`).

### 5.4 Events and addendum I (`thermal.metrics.<ps>.models.*.events`, `thermal.addendum_i`)

**Event counts only** (the T4 rule needs 10 events for precision and recall): reference events on the test window
are **0, 0, 0** at 98, 120 and 140 °C for both parameter sets, for all four models. Hence no detection, no lead
time and no crossing-time error exist on v2 (v1 `table_e1` at 98 °C: 47 event DT-days; of the 43 that start below 98 °C its LSTM detected 17 and persistence 28,
`thermal` v1 `addendum_i`). Addendum I (the split by the state at
issue time) is pre-specified, has 0 events in both groups, and 0 DT-days starting at or above 98 °C; every cell is empty.
Every forecast, including the LSTM's, also has **0 forecast-only crossings** of 98 °C (no false alarm).

## 6. What each engine can and cannot claim on v2, in one table

| Engine | Can claim | Cannot claim |
|---|---|---|
| Fault | 100/100 detection, 0/100 false windows, one alert per fault; type 90 %, zone 91 % against 67 % for the baseline (+0.24 [0.14, 0.34], McNemar p 3.9e-5); detection before clearing in 100/100 | Detection skill beyond a saturated task; zone behaviour with sectionalising devices; any consumer-meter contribution; deeper than bus-level location |
| Theft balances | Year's theft energy within 1.2 %; Jul–Dec feeder-day bias +5.2 kWh [3.4, 7.3] and MAE 9.2 kWh [7.4, 11.4] on a mean of 682 kWh; DT-day MAE 7.9 kWh [7.2, 8.7]; robust to 0.7–5 % offline (point values) | A tuned LV loss (λ is swept only); theft on real feeders; a zero bias (the feeder-day interval excludes zero) |
| Theft detector | Ranks h1–h4 thieves at AP 0.254 [0.202, 0.343] (20 × prevalence), 30 % precision at a 1 % budget [0.265, 0.363] | A usable fixed operating point (macro P/R 0.471/0.156, pooled P/R 0.333/0.152, the precisions with intervals reaching down to 0.19; 38 % of honest days flagged); drift immunity; real-world performance |
| Thermal | A small, statistically clear reduction of day-ahead hot-spot error against persistence (0.10 K of 1.53 K, [0.07, 0.13]) | Any operational benefit (0 hot-spot events on v2, so no decision changes); any hot-spot event detection or lead time; a benefit from temperature (the ablation is not better); a difference in loss-of-life error |

## 7. How v1 and v2 differ

- **Persistence.** The brief's V3 failure applies at household level (0.633 against 0.805); at DT level the
  lag-1 correlation is higher than v1's (median 0.981 against 0.946; feeder 0.984 against 0.950,
  `checkpoint_v.json`) and the aggregate anchor matches real data (real 0.968 and simulated 0.965 lag-1; consecutive-day
  profile correlation 0.673 and 0.689; `thermal/persistence_anchor.json`). Persistence is therefore a **strong**
  baseline on v2 at DT level, which makes the LSTM's 6.6 % win more meaningful than a win over a weak baseline.
  It is also a reminder that the LSTM won on a small margin.
- **Load level.** 5,824 households against 8,020. Maximum DT loading 1.081 pu against 1.327, loss of life 0.08 against
  0.22 h per DT-day, peak rise 45 against 64 K, peak θh 78 against 96 °C. v2 never approaches a hot-spot limit, so
  the thermal engine's alarm function is untested by v2. An error of 1.43 K is 3.2 % of the v2 peak rise
  (45.3 K); v1's 1.56 K was 2.4 % of its 64.1 K.
- **Peak timing** (`checkpoint_v_report.md` §3). v1's feeder peaked in the evening every month (19:30–21:45).
  v2 peaks late at night in April–June (23:15–00:00) and in the early morning from July to March (06:45–09:00).
  Delhi's SLDC peaks in the afternoon from April to October. Neither dataset matches the SLDC (system-level, so
  not a residential reference). Peak timing shapes the thermal engine's problem (when a DT is hottest) and the
  stored V6 failure (mean |Δ % time| 11.87 against v1's 3.35).
- **Load–temperature correlation** 0.561 against 0.098: v2's load follows temperature as the SLDC energy does;
  v1's did not. This is why a temperature input was worth trying; the ablation shows it adds nothing over what
  the load history already carries.

## 8. Deviations and things that looked wrong

| # | Item | Before / after results | Note |
|---|---|---|---|
| 1 | F2: the stored selection was used and the divergence rule applied without retraining | **Before** any test result | Owner decision D1, 2026-11-30. Changing the pick would have needed retraining; it did not change it |
| 2 | `decide` step and `decide_lstm` added to `run_layer3_thermal.py`; `freeze()` writes the decision into the config | Before | Three tests; `select` unchanged and still refuses once a config exists |
| 3 | The brief called the Stage 5 theft data "injection 2"; v2 has one theft draw (`theft.pick/v2`) that the Stage 4 engine scored | n/a | Wording only |
| 4 | `README.md` has an uncommitted change that is not mine; left unstaged | n/a | Per your decision |
| 5 | Interval gaps (balances, macro and pooled detector metrics, zone engine against baseline) | Filled **after results** in F4 (2026-12-01, owner-approved) | Descriptive addenda on stored outputs only, no re-run, no point estimate changed (each reproduced from the stored arrays first). 7-day blocks **[our choice]**; `selection_v2.parquet` added to the leakage list (evaluator only); new helpers in `evaluate.py`; `scripts/layer3_interval_addenda.py`; tests in `test_stage5_intervals.py` |
| 6 | The detector's macro precision 0.471 averages four folds that flagged 1, 125, 15 and 15 households; the pooled value is 0.333 | After results (E3) | Not a deviation from the protocol: the pre-registered metric stays the primary one. Owner instruction 2026-12-01: this report and the final report show macro and pooled P/R side by side with the fold-imbalance sentence, neither dropped (§4.3) |
| 7 | The temperature ablation (premise of the V-c temperature input) is negative | After results | Reported as a finding. Nothing was re-tuned |
| 8 | Persistence at 6 h (1.631 K) is worse than at 24 h (1.334 K) for the same forecast | After results | Not analysed. The pooled all-96 result is what was pre-registered |

## 9. What I need from you

- Nothing is blocked. Checkpoint 1 was approved and the interval addenda (F4) are done. Phase 2
  (consumer meters through Layer 2) runs in a new session, as approved at P0.

## 10. Proposed doc changes (exact text, for you to apply or approve)

None for Phase 1.
