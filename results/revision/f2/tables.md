Band: annual error -1.82 % … +4.31 %; DT-day MAE ≤ 9.86 kWh. Cells: annual error % min … max (median) over seeds; ✔ = level passes (every seed in band and MAE ok), ✘ = fails; *stress* = G11 level, no verdict. Source `results/revision/f2/summary.json`.

**common_days** (A correlated DT outages; % of days; every DT missing on the same days (head-end / system outage)); `scenarios.common_days.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.5 | core | 26–26 | -41.8 … -25.3 (-32.7) ✘ | +0.85 … +1.73 (+1.37) ✔ | +1.18 … +1.27 (+1.24) ✔ | +1.03 … +1.12 (+1.08) ✔ | +1.02 … +1.11 (+1.07) ✔ | +0.68 … +1.56 (+1.20) ✔ | 7.76 … 7.84 (7.81) | 7.81 … 7.89 (7.89) |
| 2.0 | core | 91–91 | -137.9 … -95.3 (-122.8) ✘ | +0.67 … +1.70 (+1.14) ✔ | +1.08 … +1.28 (+1.25) ✔ | +0.94 … +1.13 (+1.09) ✔ | +0.93 … +1.12 (+1.08) ✔ | +0.50 … +1.52 (+0.97) ✔ | 7.77 … 7.86 (7.82) | 7.80 … 7.92 (7.87) |
| 5.0 | core | 234–234 | -336.0 … -274.8 (-299.7) ✘ | +0.23 … +2.42 (+1.29) ✔ | +1.08 … +1.31 (+1.23) ✔ | +0.94 … +1.14 (+1.08) ✔ | +0.93 … +1.13 (+1.07) ✔ | +0.10 … +2.24 (+1.12) ✔ | 7.79 … 7.89 (7.83) | 7.80 … 7.93 (7.90) |
| 10.0 | core | 481–481 | -651.1 … -592.6 (-603.4) ✘ | +0.22 … +2.25 (+0.96) ✔ | +1.04 … +1.44 (+1.30) ✔ | +0.90 … +1.30 (+1.14) ✔ | +0.89 … +1.29 (+1.13) ✔ | +0.04 … +2.10 (+0.80) ✔ | 7.84 … 7.94 (7.89) | 7.77 … 7.96 (7.90) |

Verdict (core levels passed / core levels; first failing level): frozen 0/4 (0.5); sas 4/4 (null); lf 4/4 (null); gaps 4/4 (null); f2 4/4 (null); f2_sas 4/4 (null)

**group_days** (A correlated DT outages; DTs in one random group, missing together on 5 % of days); `scenarios.group_days.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 3 | core | 54–54 | -84.5 … -44.0 (-57.8) ✘ | +0.95 … +1.56 (+1.27) ✔ | +1.17 … +1.33 (+1.26) ✔ | +1.02 … +1.17 (+1.10) ✔ | +1.02 … +1.16 (+1.09) ✔ | +0.80 … +1.39 (+1.11) ✔ | 7.78 … 7.85 (7.81) | 7.86 … 7.93 (7.90) |
| 6 | core | 108–108 | -172.5 … -116.5 (-131.3) ✘ | +0.62 … +1.66 (+1.25) ✔ | +1.16 … +1.29 (+1.22) ✔ | +1.00 … +1.14 (+1.07) ✔ | +0.99 … +1.13 (+1.06) ✔ | +0.46 … +1.49 (+1.10) ✔ | 7.81 … 7.84 (7.83) | 7.75 … 7.94 (7.89) |
| 9 | core | 162–162 | -264.3 … -184.4 (-209.0) ✘ | +0.17 … +1.72 (+1.12) ✔ | +1.11 … +1.32 (+1.27) ✔ | +0.96 … +1.17 (+1.12) ✔ | +0.96 … +1.16 (+1.11) ✔ | +0.00 … +1.56 (+0.95) ✔ | 7.79 … 7.91 (7.84) | 7.77 … 7.97 (7.88) |

Verdict (core levels passed / core levels; first failing level): frozen 0/3 (3); sas 3/3 (null); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 3/3 (null)

**blocks_independent** (A correlated DT outages; block length (days); blocks per DT drawn independently, 5 % of each DT's days); `scenarios.blocks_independent.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 3 | core | 234–234 | -319.0 … -289.5 (-303.0) ✘ | +0.70 … +1.54 (+1.35) ✔ | +1.09 … +1.37 (+1.25) ✔ | +0.94 … +1.19 (+1.10) ✔ | +0.96 … +1.17 (+1.10) ✔ | +0.56 … +1.42 (+1.19) ✔ | 7.83 … 7.90 (7.85) | 7.83 … 7.93 (7.89) |
| 7 | core | 234–234 | -316.4 … -272.7 (-294.9) ✘ | +0.18 … +2.03 (+1.24) ✔ | +0.93 … +1.35 (+1.24) ✔ | +0.79 … +1.19 (+1.09) ✔ | +0.82 … +1.18 (+1.10) ✔ | +0.05 … +1.90 (+1.11) ✔ | 7.80 … 7.89 (7.86) | 7.83 … 7.98 (7.88) |
| 14 | core | 234–234 | -325.2 … -266.7 (-303.7) ✘ | +0.44 … +1.65 (+1.08) ✔ | +1.11 … +1.42 (+1.26) ✔ | +0.96 … +1.26 (+1.11) ✔ | +0.98 … +1.29 (+1.10) ✔ | +0.30 … +1.49 (+0.96) ✔ | 7.80 … 7.92 (7.84) | 7.76 … 8.01 (7.86) |

Verdict (core levels passed / core levels; first failing level): frozen 0/3 (3); sas 3/3 (null); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 3/3 (null)

**blocks_common** (A correlated DT outages; block length (days); one block pattern for every DT, 5 % of days); `scenarios.blocks_common.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 3 | core | 234–234 | -315.4 … -234.3 (-293.7) ✘ | -0.04 … +3.39 (+1.56) ✔ | +0.92 … +1.45 (+1.29) ✔ | +0.79 … +1.29 (+1.14) ✔ | +0.77 … +1.28 (+1.13) ✔ | -0.20 … +3.24 (+1.39) ✔ | 7.80 … 7.92 (7.84) | 7.84 … 7.97 (7.89) |
| 7 | core | 234–234 | -358.1 … -209.4 (-322.5) ✘ | -1.59 … +2.60 (+1.42) ✔ | +0.91 … +1.49 (+1.29) ✔ | +0.73 … +1.32 (+1.14) ✔ | +0.72 … +1.31 (+1.13) ✔ | -1.77 … +2.46 (+1.25) ✔ | 7.81 … 7.93 (7.85) | 7.68 … 8.05 (7.89) |
| 14 | core | 234–234 | -399.6 … -242.1 (-303.4) ✘ | -1.45 … +4.33 (+0.96) ✘ | +1.09 … +2.02 (+1.35) ✔ | +0.89 … +1.84 (+1.19) ✔ | +0.88 … +1.83 (+1.18) ✔ | -1.64 … +4.20 (+0.80) ✔ | 7.74 … 7.99 (7.83) | 7.53 … 8.10 (7.87) |

Verdict (core levels passed / core levels; first failing level): frozen 0/3 (3); sas 2/3 (14); lf 3/3 (null); gaps 3/3 (null); f2 3/3 (null); f2_sas 3/3 (null)

**peak_months** (A correlated DT outages; % of the peak-month days missing in common 7-day blocks (every DT)); `scenarios.peak_months.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 10.0 | core | 117–117 | -227.1 … -180.8 (-196.6) ✘ | -0.34 … +0.63 (+0.20) ✔ | +0.54 … +1.57 (+1.32) ✔ | +0.41 … +1.41 (+1.19) ✔ | +0.40 … +1.40 (+1.18) ✔ | -0.49 … +0.47 (+0.06) ✔ | 7.74 … 7.86 (7.80) | 7.64 … 7.89 (7.80) |
| 25.0 | core | 299–299 | -523.0 … -471.0 (-494.9) ✘ | -2.23 … -0.63 (-1.32) ✘ | +0.49 … +2.22 (+1.45) ✔ | +0.39 … +2.06 (+1.29) ✔ | +0.38 … +2.05 (+1.28) ✔ | -2.41 … -0.76 (-1.46) ✘ | 7.76 … 7.90 (7.86) | 7.51 … 7.86 (7.75) |
| 50.0 | *stress* | 598–598 | -1050.2 … -982.7 (-1015.9) | -5.82 … -3.94 (-4.39) | -0.07 … +2.21 (+0.86) | -0.15 … +2.03 (+0.73) | -0.16 … +2.01 (+0.73) | -5.88 … -3.99 (-4.49) | 7.81 … 8.02 (7.91) | 7.31 … 7.60 (7.52) |
| 75.0 | *stress* | 897–897 | -1538.9 … -1512.0 (-1524.5) | -9.45 … -8.00 (-8.72) | -0.69 … +1.63 (+0.49) | -0.83 … +1.41 (+0.27) | -0.82 … +1.40 (+0.25) | -9.53 … -8.09 (-8.78) | 7.87 … 8.19 (7.99) | 6.97 … 7.20 (7.11) |
| 100.0 | *stress* | 1196–1196 | -2027.8 … -2027.8 (-2027.8) | -13.01 … -13.01 (-13.01) | +0.25 … +0.25 (+0.25) | +0.15 … +0.15 (+0.15) | +0.14 … +0.14 (+0.14) | -13.01 … -13.01 (-13.01) | 8.34 … 8.34 (8.34) | 6.80 … 6.80 (6.80) |

Verdict (core levels passed / core levels; first failing level): frozen 0/2 (10.0); sas 1/2 (25.0); lf 2/2 (null); gaps 2/2 (null); f2 2/2 (null); f2_sas 1/2 (25.0)

**long_blocks** (A correlated DT outages (G11 stress of the gap rules); one common block of this many days (every DT)); `scenarios.long_blocks.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 30 | *stress* | 390–390 | -654.6 … -360.8 (-527.8) | -4.74 … +7.47 (-1.21) | +1.18 … +2.45 (+1.61) | +1.02 … +2.19 (+1.48) | +1.01 … +2.18 (+1.47) | -4.88 … +7.37 (-1.37) | 7.81 … 8.11 (7.94) | 7.60 … 8.37 (7.89) |
| 60 | *stress* | 780–780 | -1319.3 … -784.6 (-1142.4) | -10.37 … +17.87 (-4.92) | -1.31 … +4.64 (+0.99) | -1.31 … +4.49 (+0.80) | -1.31 … +4.47 (+0.80) | -10.55 … +17.65 (-5.04) | 7.81 … 9.21 (8.10) | 6.85 … 8.85 (7.89) |
| 90 | *stress* | 1170–1170 | -1986.2 … -1162.4 (-1596.1) | -17.89 … +26.72 (+5.15) | -3.71 … +6.61 (+1.53) | -3.87 … +6.32 (+1.44) | -3.87 … +6.30 (+1.43) | -18.03 … +26.56 (+5.06) | 7.81 … 8.69 (7.99) | 6.12 … 7.89 (7.57) |

Verdict (core levels passed / core levels; first failing level): frozen 0/0 (30); sas 0/0 (30); lf 0/0 (60); gaps 0/0 (60); f2 0/0 (60); f2_sas 0/0 (30)

**intraday** (A correlated DT outages; head-end outages of U{1..H} hours on 5 % of days, every DT (partial DT-days)); `scenarios.intraday.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 6 | core | 234–234 | -51.0 … -29.3 (-39.6) ✘ | -0.21 … +1.69 (+0.84) ✔ | +1.11 … +1.31 (+1.22) ✔ | +0.95 … +1.16 (+1.06) ✔ | +0.94 … +1.15 (+1.05) ✔ | -0.37 … +1.54 (+0.67) ✔ | 7.80 … 7.89 (7.83) | 7.78 … 7.95 (7.88) |
| 12 | core | 234–234 | -92.9 … -52.0 (-65.3) ✘ | +0.34 … +2.68 (+1.01) ✔ | +1.06 … +1.38 (+1.23) ✔ | +0.90 … +1.23 (+1.07) ✔ | +0.89 … +1.23 (+1.07) ✔ | +0.17 … +2.53 (+0.84) ✔ | 7.79 … 7.87 (7.84) | 7.83 … 7.91 (7.89) |

Verdict (core levels passed / core levels; first failing level): frozen 0/2 (6); sas 2/2 (null); lf 2/2 (null); gaps 2/2 (null); f2 2/2 (null); f2_sas 2/2 (null)

**ct_batch** (B correlated gain drift; [DTs in the batch, D %]: one linear drift delta ~ U(-D, D) shared by the batch); `scenarios.ct_batch.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| [4, 0.25] | core | 0–0 | -0.4 … +3.4 (+2.1) ✔ | -0.39 … +3.44 (+2.12) ✔ | -0.39 … +3.44 (+2.12) ✔ | -0.55 … +3.29 (+1.96) ✔ | +0.93 … +1.35 (+1.18) ✔ | +0.93 … +1.35 (+1.18) ✔ | 7.30 … 8.72 (7.75) | 7.42 … 9.01 (7.88) |
| [4, 0.5] | core | 0–0 | -3.4 … +4.6 (+1.8) ✘ | -3.40 … +4.65 (+1.79) ✘ | -3.40 … +4.65 (+1.79) ✘ | -3.55 … +4.49 (+1.63) ✘ | +0.73 … +1.49 (+1.14) ✔ | +0.73 … +1.49 (+1.14) ✔ | 7.12 … 8.15 (7.56) | 7.36 … 8.60 (7.77) |
| [4, 1.0] | *stress* | 0–0 | -7.0 … +10.9 (+6.5) | -6.97 … +10.95 (+6.54) | -6.97 … +10.95 (+6.54) | -7.12 … +10.79 (+6.38) | +0.43 … +2.14 (+1.71) | +0.43 … +2.14 (+1.71) | 6.93 … 10.06 (8.76) | 7.79 … 11.06 (9.22) |
| [13, 0.25] | core | 0–0 | -6.3 … +7.3 (+1.3) ✘ | -6.28 … +7.33 (+1.30) ✘ | -6.28 … +7.33 (+1.30) ✘ | -6.44 … +7.17 (+1.14) ✘ | +0.49 … +1.79 (+1.11) ✔ | +0.49 … +1.79 (+1.11) ✔ | 7.76 … 7.86 (7.81) | 7.67 … 8.66 (7.94) |
| [13, 0.5] | core | 0–0 | -9.3 … +16.4 (+2.7) ✘ | -9.25 … +16.38 (+2.70) ✘ | -9.25 … +16.38 (+2.70) ✘ | -9.41 … +16.22 (+2.54) ✘ | +0.21 … +2.70 (+1.25) ✔ | +0.21 … +2.70 (+1.25) ✔ | 7.75 … 7.93 (7.82) | 7.81 … 10.32 (8.13) |
| [13, 1.0] | *stress* | 0–0 | -24.1 … +23.7 (-2.6) | -24.09 … +23.67 (-2.58) | -24.09 … +23.67 (-2.58) | -24.24 … +23.51 (-2.73) | -1.24 … +3.43 (+0.78) | -1.24 … +3.43 (+0.78) | 7.66 … 8.00 (7.78) | 7.69 … 13.32 (9.16) |

Verdict (core levels passed / core levels; first failing level): frozen 1/4 ([4, 0.5]); sas 1/4 ([4, 0.5]); lf 1/4 ([4, 0.5]); gaps 1/4 ([4, 0.5]); f2 4/4 ([4, 1.0]); f2_sas 4/4 ([4, 1.0])

**ct_step** (B correlated gain drift; [DTs, D %]: one gain step delta ~ U(-D, D) on a random day, shared by the batch); `scenarios.ct_step.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| [13, 0.5] | core | 0–0 | -12.4 … +11.5 (+1.3) ✘ | -12.44 … +11.46 (+1.33) ✘ | -12.44 … +11.46 (+1.33) ✘ | -12.60 … +11.30 (+1.17) ✘ | +0.82 … +1.27 (+1.08) ✔ | +0.82 … +1.27 (+1.08) ✔ | 7.77 … 7.83 (7.81) | 7.66 … 10.74 (7.94) |
| [13, 1.0] | *stress* | 0–0 | -27.0 … +46.3 (+3.5) | -27.01 … +46.34 (+3.45) | -27.01 … +46.34 (+3.45) | -27.16 … +46.19 (+3.30) | +0.54 … +1.92 (+1.12) | +0.54 … +1.92 (+1.12) | 7.76 … 7.88 (7.81) | 8.08 … 20.83 (9.22) |

Verdict (core levels passed / core levels; first failing level): frozen 0/1 ([13, 0.5]); sas 0/1 ([13, 0.5]); lf 0/1 ([13, 0.5]); gaps 0/1 ([13, 0.5]); f2 1/1 (null); f2_sas 1/1 (null)

**hh_episodes** (C household gaps with DT gaps; % extra household-days offline (V-b episode model) + 5 % independent DT-days); `scenarios.hh_episodes.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 5.0 | core | 238–238 | -322.5 … -287.2 (-306.2) ✘ | +1.67 … +2.89 (+2.39) ✘ | +1.89 … +3.10 (+2.37) ✘ | +0.54 … +1.65 (+0.96) ✔ | +0.53 … +1.66 (+0.96) ✔ | +0.34 … +1.44 (+1.04) ✘ | 9.37 … 9.83 (9.58) | 9.63 … 10.29 (10.00) |
| 10.0 | core | 238–238 | -317.3 … -282.2 (-302.0) ✘ | +2.90 … +5.38 (+3.80) ✘ | +3.08 … +5.55 (+3.64) ✘ | +0.56 … +2.76 (+1.48) ✘ | +0.53 … +2.74 (+1.45) ✘ | +0.32 … +2.63 (+1.65) ✘ | 11.27 … 12.01 (11.64) | 12.05 … 12.69 (12.26) |
| 20.0 | *stress* | 238–238 | -320.4 … -284.8 (-301.3) | +4.74 … +8.38 (+5.78) | +4.49 … +8.49 (+5.94) | -0.20 … +3.14 (+0.97) | -0.22 … +3.13 (+0.95) | -0.19 … +2.93 (+0.87) | 15.80 … 16.41 (16.17) | 17.07 … 18.07 (17.43) |

Verdict (core levels passed / core levels; first failing level): frozen 0/2 (5.0); sas 0/2 (5.0); lf 0/2 (5.0); gaps 1/2 (10.0); f2 1/2 (10.0); f2_sas 0/2 (5.0)

**hh_dcu** (C household gaps with DT gaps; % DT-days with every household of the DT offline (data concentrator) + 5 % independent DT-days); `scenarios.hh_dcu.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 2.0 | core | 238–238 | -318.1 … -283.2 (-301.2) ✘ | -0.39 … +5.52 (+2.85) ✘ | -0.20 … +5.67 (+3.14) ✘ | +1.00 … +1.26 (+1.06) ✔ | +0.98 … +1.25 (+1.06) ✔ | +0.56 … +1.26 (+1.06) ✔ | 7.80 … 7.93 (7.87) | 9.20 … 10.53 (9.63) |
| 5.0 | core | 238–238 | -308.8 … -290.6 (-300.5) ✘ | -1.14 … +7.53 (+4.05) ✘ | -1.23 … +7.28 (+3.87) ✘ | +0.91 … +1.24 (+1.06) ✔ | +0.93 … +1.22 (+1.08) ✔ | +0.74 … +1.48 (+0.99) ✔ | 7.83 … 7.94 (7.86) | 12.21 … 13.85 (13.26) |

Verdict (core levels passed / core levels; first failing level): frozen 0/2 (2.0); sas 0/2 (2.0); lf 0/2 (2.0); gaps 2/2 (null); f2 2/2 (null); f2_sas 2/2 (null)

**hh_dcu_with_dt** (C household gaps with DT gaps; % DT-days with every household and the DT meter offline together); `scenarios.hh_dcu_with_dt.levels[i].variants.<v>`

| level | kind | DT-days missing | frozen | sas | lf | gaps | f2 | f2_sas | f2 MAE kWh | sas MAE kWh (used days) |
|---|---|---|---|---|---|---|---|---|---|---|
| 5.0 | core | 238–238 | -312.3 … -286.2 (-296.7) ✘ | +0.94 … +1.63 (+1.29) ✔ | +1.08 … +1.37 (+1.21) ✔ | +0.97 … +1.20 (+1.07) ✔ | +0.98 … +1.18 (+1.07) ✔ | +0.85 … +1.43 (+1.16) ✔ | 7.79 … 7.87 (7.84) | 7.84 … 7.97 (7.89) |

Verdict (core levels passed / core levels; first failing level): frozen 0/1 (5.0); sas 1/1 (null); lf 1/1 (null); gaps 1/1 (null); f2 1/1 (null); f2_sas 1/1 (null)

**G11 sweeps** (`g11.<sweep>.levels[i]`): annual error % per run; in band ✔ / ✘

*g11_common_drift* (% end-of-year drift of every DT meter (linear), head stable)

| level | seed | drift max abs dev | flag | frozen | sas | gaps | f2 |
|---|---|---|---|---|---|---|---|
| -1.0 | 0 | 9.34e-03 | True | -29.69 ✘ | -29.69 ✘ | -29.85 ✘ | -1.79 ✔ |
| -0.5 | 0 | 4.68e-03 | True | -14.22 ✘ | -14.22 ✘ | -14.38 ✘ | -0.27 ✔ |
| -0.25 | 0 | 2.35e-03 | True | -6.49 ✘ | -6.49 ✘ | -6.64 ✘ | +0.47 ✔ |
| -0.1 | 0 | 9.33e-04 | True | -1.85 ✘ | -1.85 ✘ | -2.00 ✘ | +0.83 ✔ |
| -0.05 | 0 | 4.61e-04 | False | -0.30 ✔ | -0.30 ✔ | -0.46 ✔ | +0.94 ✔ |
| 0.05 | 0 | 4.69e-04 | False | +2.80 ✔ | +2.80 ✔ | +2.64 ✔ | +1.26 ✔ |
| 0.1 | 0 | 9.27e-04 | True | +4.34 ✘ | +4.34 ✘ | +4.19 ✔ | +1.45 ✔ |
| 0.25 | 0 | 2.31e-03 | True | +8.98 ✘ | +8.98 ✘ | +8.83 ✘ | +1.96 ✔ |
| 0.5 | 0 | 4.63e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +2.73 ✔ |
| 1.0 | 0 | 9.27e-03 | True | +32.19 ✘ | +32.19 ✘ | +32.03 ✘ | +4.26 ✔ |

*g11_head_drift* (% end-of-year drift of the head meter (linear), DT meters stable)

| level | seed | drift max abs dev | flag | frozen | sas | gaps | f2 |
|---|---|---|---|---|---|---|---|
| -0.5 | 0 | 4.74e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -13.00 ✘ |
| -0.25 | 0 | 2.36e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -5.91 ✘ |
| -0.1 | 0 | 9.44e-04 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -1.70 ✔ |
| -0.05 | 0 | 4.78e-04 | False | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -0.31 ✔ |
| 0.05 | 0 | 4.69e-04 | False | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +2.52 ✔ |
| 0.1 | 0 | 9.50e-04 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +3.98 ✔ |
| 0.25 | 0 | 2.38e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +8.34 ✘ |
| 0.5 | 0 | 4.75e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +15.47 ✘ |

*g11_ltech_scale* (factor on L^_tech in the drift check (loss-model error), no drift)

| level | seed | drift max abs dev | flag | frozen | sas | gaps | f2 |
|---|---|---|---|---|---|---|---|
| 0.5 | 0 | 1.29e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +1.80 ✔ |
| 0.75 | 0 | 6.41e-04 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +1.45 ✔ |
| 1.25 | 0 | 6.31e-04 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +0.76 ✔ |
| 1.5 | 0 | 1.26e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +0.43 ✔ |

*g11_ratio_noise* (% daily noise on the head energy seen by the drift track, N(0, s) x reading independent per day (field noise of balance A), no drift)

| level | seed | drift max abs dev | flag | frozen | sas | gaps | f2 |
|---|---|---|---|---|---|---|---|
| 0.02 | 0 | 1.78e-04 | False | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +1.13 ✔ |
| 0.02 | 1 | 1.69e-04 | False | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +1.14 ✔ |
| 0.02 | 2 | 2.48e-04 | False | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +0.91 ✔ |
| 0.05 | 0 | 4.84e-04 | False | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -0.25 ✔ |
| 0.05 | 1 | 6.82e-04 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +3.12 ✔ |
| 0.05 | 2 | 4.14e-04 | False | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +1.33 ✔ |
| 0.1 | 0 | 9.51e-04 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +1.44 ✔ |
| 0.1 | 1 | 1.15e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +2.92 ✔ |
| 0.1 | 2 | 1.20e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +3.99 ✔ |
| 0.25 | 0 | 2.28e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -0.28 ✔ |
| 0.25 | 1 | 2.52e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +3.04 ✔ |
| 0.25 | 2 | 2.52e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +2.10 ✔ |
| 0.5 | 0 | 3.87e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -1.27 ✔ |
| 0.5 | 1 | 4.37e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | -4.52 ✘ |
| 0.5 | 2 | 4.69e-03 | True | +1.25 ✔ | +1.25 ✔ | +1.09 ✔ | +6.85 ✘ |

*g11_ratio_noise_drift* (as g11_ratio_noise, with a common linear drift of every DT meter (+0.5 % at year end))

| level | seed | drift max abs dev | flag | frozen | sas | gaps | f2 |
|---|---|---|---|---|---|---|---|
| 0.02 | 0 | 4.67e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +2.58 ✔ |
| 0.02 | 1 | 4.59e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +3.22 ✔ |
| 0.02 | 2 | 4.56e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +2.59 ✔ |
| 0.05 | 0 | 4.61e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +3.59 ✔ |
| 0.05 | 1 | 5.24e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +1.92 ✔ |
| 0.05 | 2 | 4.48e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +3.49 ✔ |
| 0.1 | 0 | 4.92e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +3.75 ✔ |
| 0.1 | 1 | 5.53e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +0.82 ✔ |
| 0.1 | 2 | 5.36e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +0.47 ✔ |
| 0.25 | 0 | 5.64e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +1.16 ✔ |
| 0.25 | 1 | 6.62e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +5.31 ✘ |
| 0.25 | 2 | 5.87e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +1.39 ✔ |
| 0.5 | 0 | 1.03e-02 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +7.29 ✘ |
| 0.5 | 1 | 7.31e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | -0.68 ✔ |
| 0.5 | 2 | 7.18e-03 | True | +16.72 ✘ | +16.72 ✘ | +16.56 ✘ | +0.67 ✔ |

**Drift flag** (`drift_flag`): group-B runs with the frozen error out of band 43, flagged 43 (sensitivity 1.0); group A and C runs 290, flagged 0 (false-flag rate 0.0); pass = True.

**Group verdicts** (`group_pass.<variant>.<group>.<annual|mae|both>`)

| variant | A annual | A MAE | B annual | B MAE | C annual | C MAE | verdict |
|---|---|---|---|---|---|---|---|
| frozen | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | fail |
| sas | ✘ | ✔ | ✘ | ✘ | ✘ | ✘ | fail |
| lf | ✔ | ✔ | ✘ | ✘ | ✘ | ✘ | fail |
| gaps | ✔ | ✔ | ✘ | ✘ | ✔ | ✘ | partial |
| f2 | ✔ | ✔ | ✔ | ✔ | ✔ | ✘ | partial |
| f2_sas | ✘ | ✔ | ✔ | ✔ | ✔ | ✘ | fail |

**Fix verdict** (`fix_verdict`): recommended `f2` → **partial**; plan's skip-and-scale (`sas`) → fail.
