**Sealed base, unperturbed** (`sealed_base_unperturbed`): truth 97.08 MWh; frozen +2.16 % / 7.91 kWh; sas +2.16 % / 7.91 kWh; lf +2.16 % / 7.91 kWh; gaps +1.89 % / 7.83 kWh; f2 +1.88 % / 7.83 kWh; f2_sas +1.88 % / 7.83 kWh; f2b +1.72 % / 7.69 kWh. By construction (`by_construction`): {"frozen_unperturbed_error_in_primary_band": true, "frozen_unperturbed_mae_within_primary_mae_band": true}.

### Primary verdict: round-1 criteria unchanged

Band: annual error -1.82 % … +4.31 %; DT-day MAE ≤ 9.86 kWh. Cells: annual error % min … max (median) over seeds, then DT-day MAE kWh min … max (median); ✔ / ✘ = level passes / fails (every seed in band and MAE ok); *stress* = G11 level, no verdict. Source `results/revision/f2b/summary.json` `primary`.

**common_days** (A correlated DT outages; % of days; every DT missing on the same days (head-end / system outage)); `primary.scenarios.common_days.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 0.5 | core | -73.7 … -38.6 (-50.2) ✘ | 7.91 … 38.59 (17.08) | +1.80 … +2.35 (+2.24) ✔ | 7.89 … 7.93 (7.92) | +1.79 … +1.95 (+1.87) ✔ | 7.83 … 7.84 (7.83) | +1.65 … +1.79 (+1.71) ✔ | 7.68 … 7.70 (7.69) |
| 2.0 | core | -201.9 … -166.8 (-185.2) ✘ | 26.15 … 82.50 (50.03) | +1.82 … +3.09 (+2.18) ✔ | 7.82 … 7.96 (7.92) | +1.80 … +1.97 (+1.91) ✔ | 7.77 … 7.86 (7.82) | +1.64 … +1.82 (+1.75) ✔ | 7.67 … 7.72 (7.69) |
| 5.0 | core | -550.4 … -446.4 (-500.4) ✘ | 73.71 … 140.27 (98.81) | +1.83 … +3.67 (+2.65) ✔ | 7.88 … 7.97 (7.92) | +1.68 … +2.01 (+1.87) ✔ | 7.79 … 7.88 (7.84) | +1.55 … +1.86 (+1.71) ✔ | 7.69 … 7.73 (7.70) |
| 10.0 | core | -1094.0 … -990.3 (-1082.1) ✘ | 175.09 … 270.69 (229.84) | +1.47 … +3.97 (+2.47) ✔ | 7.80 … 8.02 (7.90) | +1.42 … +2.10 (+1.82) ✔ | 7.78 … 7.91 (7.83) | +1.31 … +1.96 (+1.70) ✔ | 7.65 … 7.78 (7.71) |

Core levels passed / core levels (first failing level): frozen 0/4 (0.5); sas 4/4 (null); lf 4/4 (null); gaps 4/4 (null); f2 4/4 (null); f2_sas 4/4 (null); f2b 4/4 (null)

**group_days** (A correlated DT outages; DTs in one random group, missing together on 5 % of days); `primary.scenarios.group_days.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 3 | core | -150.1 … -63.2 (-94.4) ✘ | 20.44 … 36.07 (31.31) | +2.03 … +2.47 (+2.20) ✔ | 7.89 … 8.00 (7.93) | +1.81 … +1.95 (+1.91) ✔ | 7.81 … 7.85 (7.83) | +1.66 … +1.80 (+1.77) ✔ | 7.67 … 7.71 (7.69) |
| 6 | core | -279.8 … -208.2 (-248.9) ✘ | 43.43 … 74.08 (58.71) | +1.74 … +2.64 (+2.22) ✔ | 7.85 … 7.95 (7.89) | +1.83 … +2.07 (+1.90) ✔ | 7.81 … 7.88 (7.83) | +1.68 … +1.88 (+1.75) ✔ | 7.66 … 7.73 (7.70) |
| 9 | core | -443.6 … -346.5 (-375.4) ✘ | 70.23 … 147.49 (87.57) | +1.02 … +2.78 (+1.84) ✔ | 7.83 … 7.98 (7.92) | +1.55 … +1.90 (+1.84) ✔ | 7.80 … 7.85 (7.83) | +1.40 … +1.75 (+1.70) ✔ | 7.66 … 7.71 (7.69) |

Core levels passed / core levels (first failing level): frozen 0/3 (3); sas 3/3 (null); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 3/3 (null); f2b 3/3 (null)

**blocks_independent** (A correlated DT outages; block length (days); blocks per DT drawn independently, 5 % of each DT's days); `primary.scenarios.blocks_independent.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 3 | core | -540.7 … -492.8 (-515.5) ✘ | 102.88 … 150.75 (117.11) | +1.60 … +3.08 (+2.05) ✔ | 7.88 … 7.96 (7.91) | +1.68 … +2.11 (+1.88) ✔ | 7.78 … 7.88 (7.86) | +1.56 … +1.99 (+1.73) ✔ | 7.65 … 7.74 (7.72) |
| 7 | core | -535.8 … -489.8 (-518.5) ✘ | 81.12 … 146.64 (132.31) | +1.56 … +2.91 (+2.18) ✔ | 7.74 … 7.97 (7.90) | +1.74 … +2.11 (+1.87) ✔ | 7.79 … 7.87 (7.83) | +1.59 … +1.92 (+1.72) ✔ | 7.66 … 7.73 (7.70) |
| 14 | core | -559.4 … -457.5 (-537.2) ✘ | 37.07 … 175.06 (111.98) | +0.11 … +3.89 (+2.10) ✔ | 7.82 … 8.00 (7.92) | +1.55 … +2.42 (+1.82) ✔ | 7.78 … 7.89 (7.83) | +1.43 … +2.20 (+1.70) ✔ | 7.66 … 7.74 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/3 (3); sas 3/3 (null); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 3/3 (null); f2b 3/3 (null)

**blocks_common** (A correlated DT outages; block length (days); one block pattern for every DT, 5 % of days); `primary.scenarios.blocks_common.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 3 | core | -584.7 … -446.6 (-499.6) ✘ | 81.87 … 165.81 (134.22) | +0.68 … +3.04 (+2.35) ✔ | 7.86 … 8.01 (7.92) | +1.72 … +2.03 (+1.95) ✔ | 7.82 … 7.86 (7.83) | +1.61 … +1.87 (+1.82) ✔ | 7.68 … 7.72 (7.69) |
| 7 | core | -668.1 … -449.2 (-578.7) ✘ | 115.84 … 221.67 (161.21) | -0.96 … +2.55 (+0.52) ✔ | 7.79 … 8.08 (7.85) | +0.84 … +2.25 (+1.95) ✔ | 7.79 … 7.89 (7.85) | +0.76 … +2.11 (+1.82) ✔ | 7.65 … 7.75 (7.71) |
| 14 | core | -591.1 … -435.6 (-462.2) ✘ | 7.91 … 207.78 (169.96) | -0.23 … +6.78 (+0.65) ✘ | 7.74 … 8.11 (7.90) | +1.65 … +2.01 (+1.89) ✔ | 7.75 … 7.90 (7.83) | +1.52 … +1.85 (+1.73) ✔ | 7.67 … 7.76 (7.69) |

Core levels passed / core levels (first failing level): frozen 0/3 (3); sas 2/3 (14); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 2/3 (14); f2b 3/3 (null)

**peak_months** (A correlated DT outages; % of the peak-month days missing in common 7-day blocks (every DT)); `primary.scenarios.peak_months.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 10.0 | core | -402.9 … -315.7 (-345.7) ✘ | 7.91 … 150.83 (117.75) | +0.57 … +1.78 (+1.10) ✔ | 7.78 … 7.91 (7.82) | +0.99 … +2.27 (+1.95) ✔ | 7.78 … 7.86 (7.83) | +0.89 … +2.14 (+1.80) ✔ | 7.65 … 7.73 (7.69) |
| 25.0 | core | -947.6 … -837.5 (-879.6) ✘ | 131.70 … 361.63 (241.91) | -1.60 … +0.41 (-0.49) ✔ | 7.56 … 7.84 (7.71) | +0.91 … +2.72 (+1.92) ✔ | 7.75 … 7.90 (7.86) | +0.78 … +2.58 (+1.77) ✔ | 7.68 … 7.77 (7.74) |
| 50.0 | *stress* | -1801.0 … -1719.3 (-1773.6) | 371.94 … 619.29 (538.25) | -4.30 … -2.04 (-3.69) | 7.21 … 7.67 (7.47) | +1.00 … +3.16 (+1.72) | 7.66 … 7.97 (7.87) | +0.83 … +3.07 (+1.62) | 7.62 … 7.85 (7.75) |
| 75.0 | *stress* | -2706.9 … -2618.3 (-2670.2) | 636.16 … 828.29 (756.13) | -8.19 … -5.63 (-6.71) | 7.00 … 7.39 (7.10) | +0.24 … +4.33 (+1.12) | 7.60 … 8.08 (7.84) | +0.16 … +4.19 (+1.04) | 7.56 … 7.98 (7.77) |
| 100.0 | *stress* | -3546.2 … -3546.2 (-3546.2) | 964.26 … 964.26 (964.26) | -10.72 … -10.72 (-10.72) | 6.82 … 6.82 (6.82) | +1.37 … +1.37 (+1.37) | 7.90 … 7.90 (7.90) | +1.30 … +1.30 (+1.30) | 7.86 … 7.86 (7.86) |

Core levels passed / core levels (first failing level): frozen 0/2 (10.0); sas 2/2 (50.0); lf 2/2 (75.0); gaps 2/2 (75.0); f2 2/2 (75.0); f2_sas 1/2 (25.0); f2b 2/2 (null)

**long_blocks** (A correlated DT outages (G11 stress of the gap rules); one common block of this many days (every DT)); `primary.scenarios.long_blocks.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 30 | *stress* | -1195.3 … -625.3 (-1100.1) | 7.91 … 481.33 (157.86) | -2.71 … +10.75 (-0.23) | 7.38 … 8.36 (7.90) | -0.85 … +4.19 (+2.03) | 7.81 … 7.98 (7.83) | -0.86 … +4.07 (+1.89) | 7.68 … 7.86 (7.72) |
| 60 | *stress* | -2285.9 … -1289.3 (-1883.9) | 7.91 … 933.13 (355.05) | -10.51 … +17.16 (-1.36) | 6.87 … 8.25 (7.91) | -1.24 … +4.24 (+2.05) | 7.50 … 8.01 (7.83) | -1.24 … +4.12 (+1.88) | 7.35 … 7.98 (7.69) |
| 90 | *stress* | -3468.6 … -2069.2 (-2152.2) | 7.91 … 1378.68 (444.67) | -16.98 … +23.97 (+4.74) | 6.17 … 9.55 (7.91) | -2.05 … +6.41 (+4.69) | 7.54 … 9.42 (7.83) | -2.23 … +6.27 (+4.54) | 7.52 … 9.30 (7.69) |

Core levels passed / core levels (first failing level): frozen 0/0 (30); sas 0/0 (30); lf 0/0 (30); gaps 0/0 (90); f2 0/0 (90); f2_sas 0/0 (30); f2b 0/0 (90)

**intraday** (A correlated DT outages; head-end outages of U{1..H} hours on 5 % of days, every DT (partial DT-days)); `primary.scenarios.intraday.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 6 | core | -101.2 … -47.4 (-70.7) ✘ | 15.03 … 31.97 (18.97) | +1.74 … +2.95 (+2.39) ✔ | 7.82 … 7.96 (7.94) | +1.75 … +1.99 (+1.89) ✔ | 7.80 … 7.84 (7.82) | +1.59 … +1.82 (+1.76) ✔ | 7.67 … 7.72 (7.68) |
| 12 | core | -158.0 … -92.3 (-121.5) ✘ | 25.09 … 41.81 (33.81) | +0.52 … +2.75 (+1.99) ✔ | 7.86 … 7.95 (7.90) | +1.79 … +2.11 (+1.87) ✔ | 7.79 … 7.85 (7.83) | +1.66 … +1.97 (+1.73) ✔ | 7.65 … 7.71 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/2 (6); sas 2/2 (null); lf 2/2 (null); gaps 2/2 (null); f2 2/2 (null); f2_sas 2/2 (null); f2b 2/2 (null)

**ct_batch** (B correlated gain drift; [DTs in the batch, D %]: one linear drift delta ~ U(-D, D) shared by the batch); `primary.scenarios.ct_batch.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| [4, 0.25] | core | -1.0 … +4.3 (+2.4) ✘ | 7.77 … 8.16 (7.91) | -0.99 … +4.33 (+2.39) ✘ | 7.77 … 8.16 (7.91) | +1.60 … +2.11 (+1.90) ✔ | 7.56 … 7.98 (7.84) | +1.44 … +1.96 (+1.75) ✔ | 7.41 … 7.83 (7.69) |
| [4, 0.5] | core | -5.6 … +8.4 (+1.3) ✘ | 7.56 … 9.78 (8.03) | -5.56 … +8.37 (+1.33) ✘ | 7.56 … 9.78 (8.03) | +1.30 … +2.61 (+1.82) ✔ | 7.35 … 9.74 (7.87) | +1.14 … +2.46 (+1.66) ✔ | 7.19 … 9.61 (7.73) |
| [4, 1.0] | *stress* | -9.0 … +17.7 (+5.0) | 7.21 … 10.42 (8.48) | -8.95 … +17.74 (+5.00) | 7.21 … 10.42 (8.48) | +1.01 … +3.60 (+2.21) | 6.08 … 10.63 (7.67) | +0.85 … +3.45 (+2.05) | 5.84 … 10.47 (7.50) |
| [13, 0.25] | core | -8.5 … +14.6 (+4.0) ✘ | 7.69 … 8.84 (8.06) | -8.54 … +14.65 (+4.04) ✘ | 7.69 … 8.84 (8.06) | +1.05 … +3.31 (+2.14) ✔ | 7.80 … 7.89 (7.84) | +0.89 … +3.15 (+1.98) ✔ | 7.65 … 7.75 (7.70) |
| [13, 0.5] | core | -22.0 … +27.8 (+13.3) ✘ | 8.11 … 10.20 (8.78) | -21.96 … +27.79 (+13.27) ✘ | 8.11 … 10.20 (8.78) | -0.20 … +4.62 (+3.17) ✘ | 7.75 … 7.95 (7.88) | -0.36 … +4.47 (+3.02) ✘ | 7.60 … 7.81 (7.74) |
| [13, 1.0] | *stress* | -26.2 … +46.6 (-7.9) | 7.69 … 14.24 (8.41) | -26.19 … +46.57 (-7.90) | 7.69 … 14.24 (8.41) | -0.62 … +6.49 (+1.10) | 7.74 … 8.05 (7.80) | -0.77 … +6.34 (+0.95) | 7.59 … 7.91 (7.65) |

Core levels passed / core levels (first failing level): frozen 0/4 ([4, 0.25]); sas 0/4 ([4, 0.25]); lf 0/4 ([4, 0.25]); gaps 1/4 ([4, 0.5]); f2 3/4 ([4, 1.0]); f2_sas 3/4 ([4, 1.0]); f2b 3/4 ([4, 1.0])

**ct_step** (B correlated gain drift; [DTs, D %]: one gain step delta ~ U(-D, D) on a random day, shared by the batch); `primary.scenarios.ct_step.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| [13, 0.5] | core | -16.6 … +32.6 (-3.3) ✘ | 7.71 … 11.79 (8.43) | -16.56 … +32.61 (-3.30) ✘ | 7.71 … 11.79 (8.43) | +1.52 … +2.46 (+1.75) ✔ | 7.80 … 7.87 (7.82) | +1.37 … +2.30 (+1.60) ✔ | 7.66 … 7.72 (7.68) |
| [13, 1.0] | *stress* | -17.9 … +86.2 (+17.3) | 7.90 … 21.88 (10.14) | -17.90 … +86.25 (+17.30) | 7.90 … 21.88 (10.14) | +1.50 … +3.44 (+2.16) | 7.81 … 7.90 (7.85) | +1.35 … +3.28 (+2.01) | 7.67 … 7.76 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/1 ([13, 0.5]); sas 0/1 ([13, 0.5]); lf 0/1 ([13, 0.5]); gaps 0/1 ([13, 0.5]); f2 1/1 (null); f2_sas 1/1 (null); f2b 1/1 (null)

**hh_episodes** (C household gaps with DT gaps; % extra household-days offline (V-b episode model) + 5 % independent DT-days); `primary.scenarios.hh_episodes.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 5.0 | core | -551.6 … -492.6 (-533.9) ✘ | 106.43 … 138.03 (125.06) | +2.76 … +5.76 (+4.28) ✘ | 9.81 … 10.33 (10.13) | +1.18 … +3.45 (+1.96) ✘ | 9.46 … 9.88 (9.64) | +1.15 … +3.38 (+1.97) ✔ | 7.86 … 8.33 (7.99) |
| 10.0 | core | -536.3 … -479.2 (-520.4) ✘ | 109.11 … 139.49 (124.36) | +2.99 … +10.11 (+6.17) ✘ | 11.90 … 12.85 (12.37) | -1.44 … +4.14 (+2.36) ✘ | 11.22 … 12.02 (11.59) | -1.37 … +4.10 (+2.31) ✔ | 7.73 … 8.72 (8.15) |
| 20.0 | *stress* | -545.5 … -485.0 (-517.4) | 122.70 … 146.70 (129.85) | +6.23 … +15.32 (+10.35) | 16.98 … 18.00 (17.45) | -1.35 … +6.10 (+1.81) | 15.75 … 16.56 (16.26) | -1.41 … +6.06 (+1.84) | 8.11 … 8.98 (8.60) |

Core levels passed / core levels (first failing level): frozen 0/2 (5.0); sas 0/2 (5.0); lf 0/2 (5.0); gaps 0/2 (5.0); f2 0/2 (5.0); f2_sas 0/2 (5.0); f2b 2/2 (20.0)

**hh_dcu** (C household gaps with DT gaps; % DT-days with every household of the DT offline (data concentrator) + 5 % independent DT-days); `primary.scenarios.hh_dcu.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 2.0 | core | -548.7 … -510.0 (-529.1) ✘ | 105.10 … 143.63 (130.97) | +0.10 … +7.57 (+2.57) ✘ | 9.43 … 10.74 (9.85) | +1.70 … +2.14 (+1.88) ✔ | 7.83 … 7.90 (7.87) | +1.55 … +1.94 (+1.73) ✔ | 7.69 … 7.75 (7.73) |
| 5.0 | core | -544.2 … -512.9 (-529.4) ✘ | 124.76 … 144.51 (134.16) | -0.45 … +14.54 (+5.74) ✘ | 11.48 … 14.21 (12.56) | +1.66 … +1.98 (+1.83) ✔ | 7.81 … 7.92 (7.85) | +1.56 … +1.84 (+1.70) ✔ | 7.68 … 7.78 (7.73) |

Core levels passed / core levels (first failing level): frozen 0/2 (2.0); sas 0/2 (2.0); lf 0/2 (2.0); gaps 2/2 (null); f2 2/2 (null); f2_sas 2/2 (null); f2b 2/2 (null)

**hh_dcu_with_dt** (C household gaps with DT gaps; % DT-days with every household and the DT meter offline together); `primary.scenarios.hh_dcu_with_dt.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 5.0 | core | -553.4 … -504.1 (-518.0) ✘ | 108.29 … 135.19 (122.67) | +1.63 … +2.40 (+2.08) ✔ | 7.85 … 7.97 (7.92) | +1.71 … +2.03 (+1.85) ✔ | 7.80 … 7.87 (7.84) | +1.58 … +1.89 (+1.69) ✔ | 7.67 … 7.74 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/1 (5.0); sas 1/1 (null); lf 1/1 (null); gaps 1/1 (null); f2 1/1 (null); f2_sas 1/1 (null); f2b 1/1 (null)

**Drift flag** (`primary.drift_flag`): group-B runs with the frozen error out of band 61, flagged 59 (sensitivity 0.9672131147540983); group A and C runs 290, flagged 0 (false-flag rate 0.0); pass = True.

**Group verdicts** (`primary.group_pass.<variant>.<group>.<annual|mae|both>`)

| variant | A annual | A MAE | B annual | B MAE | C annual | C MAE | verdict |
|---|---|---|---|---|---|---|---|
| frozen | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | fail |
| sas | ✘ | ✔ | ✘ | ✘ | ✘ | ✘ | fail |
| lf | ✔ | ✔ | ✘ | ✘ | ✘ | ✘ | fail |
| gaps | ✔ | ✔ | ✘ | ✘ | ✔ | ✘ | partial |
| f2 | ✔ | ✔ | ✘ | ✔ | ✔ | ✘ | partial |
| f2_sas | ✘ | ✔ | ✘ | ✔ | ✘ | ✘ | fail |
| f2b | ✔ | ✔ | ✘ | ✔ | ✔ | ✔ | partial |

**Fix verdict** (`primary.fix_verdict`): recommended `f2b` → **partial**; skip-and-scale (`sas`) → fail; all variants: frozen fail, sas fail, lf fail, gaps partial, f2 partial, f2_sas fail, f2b partial.

### Secondary verdict: round-1 definitions re-anchored on the sealed base

Band: annual error -0.90 % … +5.23 %; DT-day MAE ≤ 9.89 kWh. Cells: annual error % min … max (median) over seeds, then DT-day MAE kWh min … max (median); ✔ / ✘ = level passes / fails (every seed in band and MAE ok); *stress* = G11 level, no verdict. Source `results/revision/f2b/summary.json` `secondary`.

**common_days** (A correlated DT outages; % of days; every DT missing on the same days (head-end / system outage)); `secondary.scenarios.common_days.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 0.5 | core | -73.7 … -38.6 (-50.2) ✘ | 7.91 … 38.59 (17.08) | +1.80 … +2.35 (+2.24) ✔ | 7.89 … 7.93 (7.92) | +1.79 … +1.95 (+1.87) ✔ | 7.83 … 7.84 (7.83) | +1.65 … +1.79 (+1.71) ✔ | 7.68 … 7.70 (7.69) |
| 2.0 | core | -201.9 … -166.8 (-185.2) ✘ | 26.15 … 82.50 (50.03) | +1.82 … +3.09 (+2.18) ✔ | 7.82 … 7.96 (7.92) | +1.80 … +1.97 (+1.91) ✔ | 7.77 … 7.86 (7.82) | +1.64 … +1.82 (+1.75) ✔ | 7.67 … 7.72 (7.69) |
| 5.0 | core | -550.4 … -446.4 (-500.4) ✘ | 73.71 … 140.27 (98.81) | +1.83 … +3.67 (+2.65) ✔ | 7.88 … 7.97 (7.92) | +1.68 … +2.01 (+1.87) ✔ | 7.79 … 7.88 (7.84) | +1.55 … +1.86 (+1.71) ✔ | 7.69 … 7.73 (7.70) |
| 10.0 | core | -1094.0 … -990.3 (-1082.1) ✘ | 175.09 … 270.69 (229.84) | +1.47 … +3.97 (+2.47) ✔ | 7.80 … 8.02 (7.90) | +1.42 … +2.10 (+1.82) ✔ | 7.78 … 7.91 (7.83) | +1.31 … +1.96 (+1.70) ✔ | 7.65 … 7.78 (7.71) |

Core levels passed / core levels (first failing level): frozen 0/4 (0.5); sas 4/4 (null); lf 4/4 (null); gaps 4/4 (null); f2 4/4 (null); f2_sas 4/4 (null); f2b 4/4 (null)

**group_days** (A correlated DT outages; DTs in one random group, missing together on 5 % of days); `secondary.scenarios.group_days.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 3 | core | -150.1 … -63.2 (-94.4) ✘ | 20.44 … 36.07 (31.31) | +2.03 … +2.47 (+2.20) ✔ | 7.89 … 8.00 (7.93) | +1.81 … +1.95 (+1.91) ✔ | 7.81 … 7.85 (7.83) | +1.66 … +1.80 (+1.77) ✔ | 7.67 … 7.71 (7.69) |
| 6 | core | -279.8 … -208.2 (-248.9) ✘ | 43.43 … 74.08 (58.71) | +1.74 … +2.64 (+2.22) ✔ | 7.85 … 7.95 (7.89) | +1.83 … +2.07 (+1.90) ✔ | 7.81 … 7.88 (7.83) | +1.68 … +1.88 (+1.75) ✔ | 7.66 … 7.73 (7.70) |
| 9 | core | -443.6 … -346.5 (-375.4) ✘ | 70.23 … 147.49 (87.57) | +1.02 … +2.78 (+1.84) ✔ | 7.83 … 7.98 (7.92) | +1.55 … +1.90 (+1.84) ✔ | 7.80 … 7.85 (7.83) | +1.40 … +1.75 (+1.70) ✔ | 7.66 … 7.71 (7.69) |

Core levels passed / core levels (first failing level): frozen 0/3 (3); sas 3/3 (null); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 3/3 (null); f2b 3/3 (null)

**blocks_independent** (A correlated DT outages; block length (days); blocks per DT drawn independently, 5 % of each DT's days); `secondary.scenarios.blocks_independent.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 3 | core | -540.7 … -492.8 (-515.5) ✘ | 102.88 … 150.75 (117.11) | +1.60 … +3.08 (+2.05) ✔ | 7.88 … 7.96 (7.91) | +1.68 … +2.11 (+1.88) ✔ | 7.78 … 7.88 (7.86) | +1.56 … +1.99 (+1.73) ✔ | 7.65 … 7.74 (7.72) |
| 7 | core | -535.8 … -489.8 (-518.5) ✘ | 81.12 … 146.64 (132.31) | +1.56 … +2.91 (+2.18) ✔ | 7.74 … 7.97 (7.90) | +1.74 … +2.11 (+1.87) ✔ | 7.79 … 7.87 (7.83) | +1.59 … +1.92 (+1.72) ✔ | 7.66 … 7.73 (7.70) |
| 14 | core | -559.4 … -457.5 (-537.2) ✘ | 37.07 … 175.06 (111.98) | +0.11 … +3.89 (+2.10) ✔ | 7.82 … 8.00 (7.92) | +1.55 … +2.42 (+1.82) ✔ | 7.78 … 7.89 (7.83) | +1.43 … +2.20 (+1.70) ✔ | 7.66 … 7.74 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/3 (3); sas 3/3 (null); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 3/3 (null); f2b 3/3 (null)

**blocks_common** (A correlated DT outages; block length (days); one block pattern for every DT, 5 % of days); `secondary.scenarios.blocks_common.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 3 | core | -584.7 … -446.6 (-499.6) ✘ | 81.87 … 165.81 (134.22) | +0.68 … +3.04 (+2.35) ✔ | 7.86 … 8.01 (7.92) | +1.72 … +2.03 (+1.95) ✔ | 7.82 … 7.86 (7.83) | +1.61 … +1.87 (+1.82) ✔ | 7.68 … 7.72 (7.69) |
| 7 | core | -668.1 … -449.2 (-578.7) ✘ | 115.84 … 221.67 (161.21) | -0.96 … +2.55 (+0.52) ✘ | 7.79 … 8.08 (7.85) | +0.84 … +2.25 (+1.95) ✔ | 7.79 … 7.89 (7.85) | +0.76 … +2.11 (+1.82) ✔ | 7.65 … 7.75 (7.71) |
| 14 | core | -591.1 … -435.6 (-462.2) ✘ | 7.91 … 207.78 (169.96) | -0.23 … +6.78 (+0.65) ✘ | 7.74 … 8.11 (7.90) | +1.65 … +2.01 (+1.89) ✔ | 7.75 … 7.90 (7.83) | +1.52 … +1.85 (+1.73) ✔ | 7.67 … 7.76 (7.69) |

Core levels passed / core levels (first failing level): frozen 0/3 (3); sas 1/3 (7); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 1/3 (7); f2b 3/3 (null)

**peak_months** (A correlated DT outages; % of the peak-month days missing in common 7-day blocks (every DT)); `secondary.scenarios.peak_months.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 10.0 | core | -402.9 … -315.7 (-345.7) ✘ | 7.91 … 150.83 (117.75) | +0.57 … +1.78 (+1.10) ✔ | 7.78 … 7.91 (7.82) | +0.99 … +2.27 (+1.95) ✔ | 7.78 … 7.86 (7.83) | +0.89 … +2.14 (+1.80) ✔ | 7.65 … 7.73 (7.69) |
| 25.0 | core | -947.6 … -837.5 (-879.6) ✘ | 131.70 … 361.63 (241.91) | -1.60 … +0.41 (-0.49) ✘ | 7.56 … 7.84 (7.71) | +0.91 … +2.72 (+1.92) ✔ | 7.75 … 7.90 (7.86) | +0.78 … +2.58 (+1.77) ✔ | 7.68 … 7.77 (7.74) |
| 50.0 | *stress* | -1801.0 … -1719.3 (-1773.6) | 371.94 … 619.29 (538.25) | -4.30 … -2.04 (-3.69) | 7.21 … 7.67 (7.47) | +1.00 … +3.16 (+1.72) | 7.66 … 7.97 (7.87) | +0.83 … +3.07 (+1.62) | 7.62 … 7.85 (7.75) |
| 75.0 | *stress* | -2706.9 … -2618.3 (-2670.2) | 636.16 … 828.29 (756.13) | -8.19 … -5.63 (-6.71) | 7.00 … 7.39 (7.10) | +0.24 … +4.33 (+1.12) | 7.60 … 8.08 (7.84) | +0.16 … +4.19 (+1.04) | 7.56 … 7.98 (7.77) |
| 100.0 | *stress* | -3546.2 … -3546.2 (-3546.2) | 964.26 … 964.26 (964.26) | -10.72 … -10.72 (-10.72) | 6.82 … 6.82 (6.82) | +1.37 … +1.37 (+1.37) | 7.90 … 7.90 (7.90) | +1.30 … +1.30 (+1.30) | 7.86 … 7.86 (7.86) |

Core levels passed / core levels (first failing level): frozen 0/2 (10.0); sas 1/2 (25.0); lf 2/2 (null); gaps 2/2 (null); f2 2/2 (null); f2_sas 1/2 (25.0); f2b 2/2 (null)

**long_blocks** (A correlated DT outages (G11 stress of the gap rules); one common block of this many days (every DT)); `secondary.scenarios.long_blocks.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 30 | *stress* | -1195.3 … -625.3 (-1100.1) | 7.91 … 481.33 (157.86) | -2.71 … +10.75 (-0.23) | 7.38 … 8.36 (7.90) | -0.85 … +4.19 (+2.03) | 7.81 … 7.98 (7.83) | -0.86 … +4.07 (+1.89) | 7.68 … 7.86 (7.72) |
| 60 | *stress* | -2285.9 … -1289.3 (-1883.9) | 7.91 … 933.13 (355.05) | -10.51 … +17.16 (-1.36) | 6.87 … 8.25 (7.91) | -1.24 … +4.24 (+2.05) | 7.50 … 8.01 (7.83) | -1.24 … +4.12 (+1.88) | 7.35 … 7.98 (7.69) |
| 90 | *stress* | -3468.6 … -2069.2 (-2152.2) | 7.91 … 1378.68 (444.67) | -16.98 … +23.97 (+4.74) | 6.17 … 9.55 (7.91) | -2.05 … +6.41 (+4.69) | 7.54 … 9.42 (7.83) | -2.23 … +6.27 (+4.54) | 7.52 … 9.30 (7.69) |

Core levels passed / core levels (first failing level): frozen 0/0 (30); sas 0/0 (30); lf 0/0 (60); gaps 0/0 (60); f2 0/0 (60); f2_sas 0/0 (30); f2b 0/0 (60)

**intraday** (A correlated DT outages; head-end outages of U{1..H} hours on 5 % of days, every DT (partial DT-days)); `secondary.scenarios.intraday.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 6 | core | -101.2 … -47.4 (-70.7) ✘ | 15.03 … 31.97 (18.97) | +1.74 … +2.95 (+2.39) ✔ | 7.82 … 7.96 (7.94) | +1.75 … +1.99 (+1.89) ✔ | 7.80 … 7.84 (7.82) | +1.59 … +1.82 (+1.76) ✔ | 7.67 … 7.72 (7.68) |
| 12 | core | -158.0 … -92.3 (-121.5) ✘ | 25.09 … 41.81 (33.81) | +0.52 … +2.75 (+1.99) ✔ | 7.86 … 7.95 (7.90) | +1.79 … +2.11 (+1.87) ✔ | 7.79 … 7.85 (7.83) | +1.66 … +1.97 (+1.73) ✔ | 7.65 … 7.71 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/2 (6); sas 2/2 (null); lf 2/2 (null); gaps 2/2 (null); f2 2/2 (null); f2_sas 2/2 (null); f2b 2/2 (null)

**ct_batch** (B correlated gain drift; [DTs in the batch, D %]: one linear drift delta ~ U(-D, D) shared by the batch); `secondary.scenarios.ct_batch.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| [4, 0.25] | core | -1.0 … +4.3 (+2.4) ✘ | 7.77 … 8.16 (7.91) | -0.99 … +4.33 (+2.39) ✘ | 7.77 … 8.16 (7.91) | +1.60 … +2.11 (+1.90) ✔ | 7.56 … 7.98 (7.84) | +1.44 … +1.96 (+1.75) ✔ | 7.41 … 7.83 (7.69) |
| [4, 0.5] | core | -5.6 … +8.4 (+1.3) ✘ | 7.56 … 9.78 (8.03) | -5.56 … +8.37 (+1.33) ✘ | 7.56 … 9.78 (8.03) | +1.30 … +2.61 (+1.82) ✔ | 7.35 … 9.74 (7.87) | +1.14 … +2.46 (+1.66) ✔ | 7.19 … 9.61 (7.73) |
| [4, 1.0] | *stress* | -9.0 … +17.7 (+5.0) | 7.21 … 10.42 (8.48) | -8.95 … +17.74 (+5.00) | 7.21 … 10.42 (8.48) | +1.01 … +3.60 (+2.21) | 6.08 … 10.63 (7.67) | +0.85 … +3.45 (+2.05) | 5.84 … 10.47 (7.50) |
| [13, 0.25] | core | -8.5 … +14.6 (+4.0) ✘ | 7.69 … 8.84 (8.06) | -8.54 … +14.65 (+4.04) ✘ | 7.69 … 8.84 (8.06) | +1.05 … +3.31 (+2.14) ✔ | 7.80 … 7.89 (7.84) | +0.89 … +3.15 (+1.98) ✔ | 7.65 … 7.75 (7.70) |
| [13, 0.5] | core | -22.0 … +27.8 (+13.3) ✘ | 8.11 … 10.20 (8.78) | -21.96 … +27.79 (+13.27) ✘ | 8.11 … 10.20 (8.78) | -0.20 … +4.62 (+3.17) ✔ | 7.75 … 7.95 (7.88) | -0.36 … +4.47 (+3.02) ✔ | 7.60 … 7.81 (7.74) |
| [13, 1.0] | *stress* | -26.2 … +46.6 (-7.9) | 7.69 … 14.24 (8.41) | -26.19 … +46.57 (-7.90) | 7.69 … 14.24 (8.41) | -0.62 … +6.49 (+1.10) | 7.74 … 8.05 (7.80) | -0.77 … +6.34 (+0.95) | 7.59 … 7.91 (7.65) |

Core levels passed / core levels (first failing level): frozen 0/4 ([4, 0.25]); sas 0/4 ([4, 0.25]); lf 0/4 ([4, 0.25]); gaps 0/4 ([4, 0.25]); f2 4/4 ([4, 1.0]); f2_sas 4/4 ([4, 1.0]); f2b 4/4 ([4, 1.0])

**ct_step** (B correlated gain drift; [DTs, D %]: one gain step delta ~ U(-D, D) on a random day, shared by the batch); `secondary.scenarios.ct_step.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| [13, 0.5] | core | -16.6 … +32.6 (-3.3) ✘ | 7.71 … 11.79 (8.43) | -16.56 … +32.61 (-3.30) ✘ | 7.71 … 11.79 (8.43) | +1.52 … +2.46 (+1.75) ✔ | 7.80 … 7.87 (7.82) | +1.37 … +2.30 (+1.60) ✔ | 7.66 … 7.72 (7.68) |
| [13, 1.0] | *stress* | -17.9 … +86.2 (+17.3) | 7.90 … 21.88 (10.14) | -17.90 … +86.25 (+17.30) | 7.90 … 21.88 (10.14) | +1.50 … +3.44 (+2.16) | 7.81 … 7.90 (7.85) | +1.35 … +3.28 (+2.01) | 7.67 … 7.76 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/1 ([13, 0.5]); sas 0/1 ([13, 0.5]); lf 0/1 ([13, 0.5]); gaps 0/1 ([13, 0.5]); f2 1/1 (null); f2_sas 1/1 (null); f2b 1/1 (null)

**hh_episodes** (C household gaps with DT gaps; % extra household-days offline (V-b episode model) + 5 % independent DT-days); `secondary.scenarios.hh_episodes.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 5.0 | core | -551.6 … -492.6 (-533.9) ✘ | 106.43 … 138.03 (125.06) | +2.76 … +5.76 (+4.28) ✘ | 9.81 … 10.33 (10.13) | +1.18 … +3.45 (+1.96) ✔ | 9.46 … 9.88 (9.64) | +1.15 … +3.38 (+1.97) ✔ | 7.86 … 8.33 (7.99) |
| 10.0 | core | -536.3 … -479.2 (-520.4) ✘ | 109.11 … 139.49 (124.36) | +2.99 … +10.11 (+6.17) ✘ | 11.90 … 12.85 (12.37) | -1.44 … +4.14 (+2.36) ✘ | 11.22 … 12.02 (11.59) | -1.37 … +4.10 (+2.31) ✘ | 7.73 … 8.72 (8.15) |
| 20.0 | *stress* | -545.5 … -485.0 (-517.4) | 122.70 … 146.70 (129.85) | +6.23 … +15.32 (+10.35) | 16.98 … 18.00 (17.45) | -1.35 … +6.10 (+1.81) | 15.75 … 16.56 (16.26) | -1.41 … +6.06 (+1.84) | 8.11 … 8.98 (8.60) |

Core levels passed / core levels (first failing level): frozen 0/2 (5.0); sas 0/2 (5.0); lf 0/2 (5.0); gaps 1/2 (10.0); f2 1/2 (10.0); f2_sas 0/2 (5.0); f2b 1/2 (10.0)

**hh_dcu** (C household gaps with DT gaps; % DT-days with every household of the DT offline (data concentrator) + 5 % independent DT-days); `secondary.scenarios.hh_dcu.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 2.0 | core | -548.7 … -510.0 (-529.1) ✘ | 105.10 … 143.63 (130.97) | +0.10 … +7.57 (+2.57) ✘ | 9.43 … 10.74 (9.85) | +1.70 … +2.14 (+1.88) ✔ | 7.83 … 7.90 (7.87) | +1.55 … +1.94 (+1.73) ✔ | 7.69 … 7.75 (7.73) |
| 5.0 | core | -544.2 … -512.9 (-529.4) ✘ | 124.76 … 144.51 (134.16) | -0.45 … +14.54 (+5.74) ✘ | 11.48 … 14.21 (12.56) | +1.66 … +1.98 (+1.83) ✔ | 7.81 … 7.92 (7.85) | +1.56 … +1.84 (+1.70) ✔ | 7.68 … 7.78 (7.73) |

Core levels passed / core levels (first failing level): frozen 0/2 (2.0); sas 0/2 (2.0); lf 0/2 (2.0); gaps 2/2 (null); f2 2/2 (null); f2_sas 2/2 (null); f2b 2/2 (null)

**hh_dcu_with_dt** (C household gaps with DT gaps; % DT-days with every household and the DT meter offline together); `secondary.scenarios.hh_dcu_with_dt.levels[i].variants.<v>`

| level | kind | frozen annual | frozen MAE | sas annual | sas MAE | f2 annual | f2 MAE | f2b annual | f2b MAE |
|---|---|---|---|---|---|---|---|---|---|
| 5.0 | core | -553.4 … -504.1 (-518.0) ✘ | 108.29 … 135.19 (122.67) | +1.63 … +2.40 (+2.08) ✔ | 7.85 … 7.97 (7.92) | +1.71 … +2.03 (+1.85) ✔ | 7.80 … 7.87 (7.84) | +1.58 … +1.89 (+1.69) ✔ | 7.67 … 7.74 (7.70) |

Core levels passed / core levels (first failing level): frozen 0/1 (5.0); sas 1/1 (null); lf 1/1 (null); gaps 1/1 (null); f2 1/1 (null); f2_sas 1/1 (null); f2b 1/1 (null)

**Drift flag** (`secondary.drift_flag`): group-B runs with the frozen error out of band 62, flagged 62 (sensitivity 1.0); group A and C runs 290, flagged 0 (false-flag rate 0.0); pass = True.

**Group verdicts** (`secondary.group_pass.<variant>.<group>.<annual|mae|both>`)

| variant | A annual | A MAE | B annual | B MAE | C annual | C MAE | verdict |
|---|---|---|---|---|---|---|---|
| frozen | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | fail |
| sas | ✘ | ✔ | ✘ | ✘ | ✘ | ✘ | fail |
| lf | ✔ | ✔ | ✘ | ✘ | ✘ | ✘ | fail |
| gaps | ✔ | ✔ | ✘ | ✘ | ✘ | ✘ | fail |
| f2 | ✔ | ✔ | ✔ | ✔ | ✘ | ✘ | fail |
| f2_sas | ✘ | ✔ | ✔ | ✔ | ✘ | ✘ | fail |
| f2b | ✔ | ✔ | ✔ | ✔ | ✘ | ✔ | fail |

**Fix verdict** (`secondary.fix_verdict`): recommended `f2b` → **fail**; skip-and-scale (`sas`) → fail; all variants: frozen fail, sas fail, lf fail, gaps fail, f2 fail, f2_sas fail, f2b fail.

**Round-1 G11 sweeps** (`primary.g11.<sweep>.levels[i]`): annual error % per run; in band ✔ / ✘

*g11_common_drift* (% end-of-year drift of every DT meter (linear), head stable)

| level | seed | drift max abs dev | flag | frozen | sas | f2 | f2b |
|---|---|---|---|---|---|---|---|
| -1.0 | 0 | 9.34e-03 | True | -51.94 ✘ | -51.94 ✘ | -3.14 ✘ | -3.29 ✘ |
| -0.5 | 0 | 4.68e-03 | True | -24.89 ✘ | -24.89 ✘ | -0.49 ✔ | -0.64 ✔ |
| -0.25 | 0 | 2.35e-03 | True | -11.36 ✘ | -11.36 ✘ | +0.80 ✔ | +0.65 ✔ |
| -0.1 | 0 | 9.33e-04 | True | -3.25 ✘ | -3.25 ✘ | +1.44 ✔ | +1.29 ✔ |
| -0.05 | 0 | 4.61e-04 | False | -0.54 ✔ | -0.54 ✔ | +1.63 ✔ | +1.48 ✔ |
| 0.05 | 0 | 4.69e-04 | False | +4.87 ✘ | +4.87 ✘ | +2.19 ✔ | +2.03 ✔ |
| 0.1 | 0 | 9.27e-04 | True | +7.57 ✘ | +7.57 ✘ | +2.52 ✔ | +2.36 ✔ |
| 0.25 | 0 | 2.31e-03 | True | +15.69 ✘ | +15.69 ✘ | +3.41 ✔ | +3.25 ✔ |
| 0.5 | 0 | 4.63e-03 | True | +29.22 ✘ | +29.22 ✘ | +4.77 ✘ | +4.61 ✘ |
| 1.0 | 0 | 9.27e-03 | True | +56.27 ✘ | +56.27 ✘ | +7.44 ✘ | +7.29 ✘ |

*g11_head_drift* (% end-of-year drift of the head meter (linear), DT meters stable)

| level | seed | drift max abs dev | flag | frozen | sas | f2 | f2b |
|---|---|---|---|---|---|---|---|
| -0.5 | 0 | 4.74e-03 | True | +2.16 ✔ | +2.16 ✔ | -22.76 ✘ | -22.91 ✘ |
| -0.25 | 0 | 2.36e-03 | True | +2.16 ✔ | +2.16 ✔ | -10.36 ✘ | -10.51 ✘ |
| -0.1 | 0 | 9.44e-04 | True | +2.16 ✔ | +2.16 ✔ | -2.99 ✘ | -3.14 ✘ |
| -0.05 | 0 | 4.78e-04 | False | +2.16 ✔ | +2.16 ✔ | -0.57 ✔ | -0.72 ✔ |
| 0.05 | 0 | 4.69e-04 | False | +2.16 ✔ | +2.16 ✔ | +4.39 ✘ | +4.23 ✔ |
| 0.1 | 0 | 9.50e-04 | True | +2.16 ✔ | +2.16 ✔ | +6.95 ✘ | +6.80 ✘ |
| 0.25 | 0 | 2.38e-03 | True | +2.16 ✔ | +2.16 ✔ | +14.57 ✘ | +14.41 ✘ |
| 0.5 | 0 | 4.75e-03 | True | +2.16 ✔ | +2.16 ✔ | +27.03 ✘ | +26.88 ✘ |

*g11_ltech_scale* (factor on L^_tech in the drift check (loss-model error), no drift)

| level | seed | drift max abs dev | flag | frozen | sas | f2 | f2b |
|---|---|---|---|---|---|---|---|
| 0.5 | 0 | 1.29e-03 | True | +2.16 ✔ | +2.16 ✔ | +3.14 ✔ | +2.92 ✔ |
| 0.75 | 0 | 6.41e-04 | True | +2.16 ✔ | +2.16 ✔ | +2.52 ✔ | +2.33 ✔ |
| 1.25 | 0 | 6.31e-04 | True | +2.16 ✔ | +2.16 ✔ | +1.32 ✔ | +1.19 ✔ |
| 1.5 | 0 | 1.26e-03 | True | +2.16 ✔ | +2.16 ✔ | +0.73 ✔ | +0.63 ✔ |

*g11_ratio_noise* (% daily noise on the head energy seen by the drift track, N(0, s) x reading independent per day (field noise of balance A), no drift)

| level | seed | drift max abs dev | flag | frozen | sas | f2 | f2b |
|---|---|---|---|---|---|---|---|
| 0.02 | 0 | 2.71e-04 | False | +2.16 ✔ | +2.16 ✔ | +2.99 ✔ | +2.83 ✔ |
| 0.02 | 1 | 2.80e-04 | False | +2.16 ✔ | +2.16 ✔ | +1.16 ✔ | +1.01 ✔ |
| 0.02 | 2 | 3.64e-04 | False | +2.16 ✔ | +2.16 ✔ | +1.37 ✔ | +1.23 ✔ |
| 0.05 | 0 | 5.20e-04 | True | +2.16 ✔ | +2.16 ✔ | +2.56 ✔ | +2.39 ✔ |
| 0.05 | 1 | 5.06e-04 | True | +2.16 ✔ | +2.16 ✔ | +2.16 ✔ | +2.03 ✔ |
| 0.05 | 2 | 4.68e-04 | False | +2.16 ✔ | +2.16 ✔ | +2.07 ✔ | +1.92 ✔ |
| 0.1 | 0 | 1.10e-03 | True | +2.16 ✔ | +2.16 ✔ | +5.58 ✘ | +5.42 ✘ |
| 0.1 | 1 | 8.44e-04 | True | +2.16 ✔ | +2.16 ✔ | +4.20 ✔ | +4.06 ✔ |
| 0.1 | 2 | 1.11e-03 | True | +2.16 ✔ | +2.16 ✔ | +0.43 ✔ | +0.23 ✔ |
| 0.25 | 0 | 2.86e-03 | True | +2.16 ✔ | +2.16 ✔ | -10.60 ✘ | -10.80 ✘ |
| 0.25 | 1 | 2.17e-03 | True | +2.16 ✔ | +2.16 ✔ | +5.52 ✘ | +5.43 ✘ |
| 0.25 | 2 | 3.31e-03 | True | +2.16 ✔ | +2.16 ✔ | -11.76 ✘ | -11.81 ✘ |
| 0.5 | 0 | 4.50e-03 | True | +2.16 ✔ | +2.16 ✔ | +1.90 ✔ | +1.68 ✔ |
| 0.5 | 1 | 6.28e-03 | True | +2.16 ✔ | +2.16 ✔ | -9.40 ✘ | -9.49 ✘ |
| 0.5 | 2 | 4.40e-03 | True | +2.16 ✔ | +2.16 ✔ | +1.18 ✔ | +1.21 ✔ |

*g11_ratio_noise_drift* (as g11_ratio_noise, with a common linear drift of every DT meter (+0.5 % at year end))

| level | seed | drift max abs dev | flag | frozen | sas | f2 | f2b |
|---|---|---|---|---|---|---|---|
| 0.02 | 0 | 4.66e-03 | True | +29.22 ✘ | +29.22 ✘ | +4.73 ✘ | +4.57 ✘ |
| 0.02 | 1 | 4.78e-03 | True | +29.22 ✘ | +29.22 ✘ | +4.36 ✘ | +4.20 ✔ |
| 0.02 | 2 | 4.51e-03 | True | +29.22 ✘ | +29.22 ✘ | +5.45 ✘ | +5.28 ✘ |
| 0.05 | 0 | 4.60e-03 | True | +29.22 ✘ | +29.22 ✘ | +4.13 ✔ | +3.99 ✔ |
| 0.05 | 1 | 4.51e-03 | True | +29.22 ✘ | +29.22 ✘ | +6.47 ✘ | +6.33 ✘ |
| 0.05 | 2 | 4.74e-03 | True | +29.22 ✘ | +29.22 ✘ | +2.56 ✔ | +2.41 ✔ |
| 0.1 | 0 | 5.28e-03 | True | +29.22 ✘ | +29.22 ✘ | +3.97 ✔ | +3.80 ✔ |
| 0.1 | 1 | 4.59e-03 | True | +29.22 ✘ | +29.22 ✘ | +6.99 ✘ | +6.87 ✘ |
| 0.1 | 2 | 5.16e-03 | True | +29.22 ✘ | +29.22 ✘ | +4.61 ✘ | +4.45 ✘ |
| 0.25 | 0 | 5.38e-03 | True | +29.22 ✘ | +29.22 ✘ | +10.43 ✘ | +10.24 ✘ |
| 0.25 | 1 | 5.35e-03 | True | +29.22 ✘ | +29.22 ✘ | +11.84 ✘ | +11.62 ✘ |
| 0.25 | 2 | 5.64e-03 | True | +29.22 ✘ | +29.22 ✘ | +3.04 ✔ | +2.97 ✔ |
| 0.5 | 0 | 7.21e-03 | True | +29.22 ✘ | +29.22 ✘ | +12.27 ✘ | +11.96 ✘ |
| 0.5 | 1 | 7.94e-03 | True | +29.22 ✘ | +29.22 ✘ | +8.16 ✘ | +8.27 ✘ |
| 0.5 | 2 | 7.95e-03 | True | +29.22 ✘ | +29.22 ✘ | -2.31 ✘ | -2.25 ✘ |

**F2b G11 sweeps** (`g11b_primary_band`; primary band and MAE band)

*g11b_hh_episodes* (`g11b_primary_band.g11b_hh_episodes.levels[i]`); first level failing band or MAE: {"f2": 30.0, "f2b": 40.0}

| level | frozen annual % | frozen MAE kWh | sas annual % | sas MAE kWh | f2 annual % | f2 MAE kWh | f2b annual % | f2b MAE kWh | f2b mean w |
|---|---|---|---|---|---|---|---|---|---|
| 30.0 | -525.44 … -491.84 | 135.87 … 137.13 | +10.33 … +15.86 | 23.70 … 24.82 | -0.05 … +3.16 | 22.17 … 22.49 | -0.07 … +3.42 | 9.12 … 9.38 | 0.13 |
| 40.0 | -528.46 … -497.25 | 149.03 … 156.19 | +12.21 … +20.71 | 33.19 … 34.03 | -0.40 … +4.08 | 30.96 … 31.63 | -0.21 … +4.37 | 10.09 … 10.86 | 0.11 |
| 60.0 | -529.82 … -497.31 | 178.24 … 183.66 | +11.59 … +24.22 | 73.00 … 75.50 | -5.24 … +11.94 | 69.95 … 72.00 | -3.49 … +12.73 | 16.02 … 17.75 | 0.09 |

*g11b_spikes* (`g11b_primary_band.g11b_spikes.levels[i]`); first level failing band or MAE: {"f2": 10.0, "f2b": 40.0}

| level | frozen annual % | frozen MAE kWh | sas annual % | sas MAE kWh | f2 annual % | f2 MAE kWh | f2b annual % | f2b MAE kWh | f2b mean w | spike-day MAE f2 | spike-day MAE f2b |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 10.0 | -536.23 … -512.01 | 126.58 … 131.06 | +3.94 … +6.14 | 11.83 … 12.16 | +0.59 … +2.27 | 11.29 … 11.61 | +0.66 … +2.28 | 7.72 … 7.93 | 0.25 | 12.4 … 14.3 | 9.9 … 11.2 |
| 20.0 | -514.35 … -465.00 | 116.11 … 136.83 | +5.67 … +6.98 | 12.45 … 12.60 | +2.46 … +3.08 | 11.74 … 11.82 | +2.48 … +3.09 | 8.35 … 8.49 | 0.25 | 9.4 … 11.7 | 11.3 … 13.8 |
| 40.0 | -519.13 … -510.24 | 118.33 … 128.92 | +5.98 … +8.69 | 12.32 … 12.54 | +0.65 … +5.08 | 11.62 … 11.87 | +0.69 … +4.97 | 8.40 … 8.83 | 0.25 | 12.4 … 15.0 | 26.4 … 30.4 |
| 80.0 | -487.75 … -459.61 | 116.91 … 141.67 | +5.02 … +6.89 | 11.89 … 12.46 | +1.09 … +2.96 | 11.29 … 11.86 | +1.20 … +3.09 | 8.67 … 9.42 | 0.25 | 14.5 … 21.3 | 56.9 … 60.5 |
| 160.0 | -454.01 … -446.26 | 128.79 … 138.39 | +6.36 … +8.01 | 12.57 … 13.00 | +2.55 … +4.18 | 11.99 … 12.27 | +3.06 … +4.88 | 10.99 … 12.19 | 0.25 | 26.6 … 32.2 | 101.8 … 110.0 |

*Parameter sweeps* (`g11b_primary_band.param_sweeps.sweeps.<name>.values[i]`; hh_episodes 10 %, seeds 0-2, 3 runs)

| parameter | design | value | f2b annual % (min … max) | f2b MAE kWh (min … max) | in band / MAE ok |
|---|---|---|---|---|---|
| tau2 | 25.0 | 1.0 | +0.76 … +4.02 | 7.72 … 8.17 | ✔ / ✔ |
| tau2 | 25.0 | 4.0 | +0.75 … +4.02 | 7.69 … 8.15 | ✔ / ✔ |
| tau2 | 25.0 | 9.0 | +0.74 … +4.03 | 7.68 … 8.14 | ✔ / ✔ |
| tau2 | 25.0 | 100.0 | +0.71 … +4.07 | 8.34 … 8.77 | ✔ / ✔ |
| tau2 | 25.0 | 400.0 | +0.73 … +4.08 | 9.70 … 10.00 | ✔ / ✘ |
| tau2 | 25.0 | 1600.0 | +0.74 … +4.07 | 10.82 … 11.00 | ✔ / ✘ |
| half_window | 14 | 3 | +0.77 … +4.13 | 8.30 … 8.86 | ✔ / ✔ |
| half_window | 14 | 7 | +0.69 … +4.12 | 7.86 … 8.36 | ✔ / ✔ |
| half_window | 14 | 21 | +0.69 … +4.07 | 7.73 … 8.12 | ✔ / ✔ |
| half_window | 14 | 30 | +0.63 … +4.01 | 7.75 … 8.11 | ✔ / ✔ |
| v_scale | 1.0 | 0.25 | +0.71 … +4.07 | 8.34 … 8.77 | ✔ / ✔ |
| v_scale | 1.0 | 0.5 | +0.71 … +4.07 | 7.93 … 8.36 | ✔ / ✔ |
| v_scale | 1.0 | 2.0 | +0.73 … +4.04 | 7.68 … 8.14 | ✔ / ✔ |
| v_scale | 1.0 | 4.0 | +0.75 … +4.03 | 7.68 … 8.14 | ✔ / ✔ |

