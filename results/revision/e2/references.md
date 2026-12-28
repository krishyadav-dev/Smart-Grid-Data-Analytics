# E2 references (transformer hot-spot events)

Every external value E2 uses, with the place it was read. Local copies are in `docs/References/` (git-ignored,
not redistributed). Access date for downloads: 2026-12-28.

## New sources (downloaded for E2)

| # | Source | Where it is | Value used | Read where |
|---|---|---|---|---|
| R1 | Central Electricity Authority (Ministry of Power, Government of India), *Report on Twentieth Electric Power Survey of India, Volume I*, New Delhi, November 2022 (file name `20th_EPS____Report___Final___16.11.2022.pdf`). Original URL `https://cea.nic.in/wp-content/uploads/ps___lf/2022/11/20th_EPS____Report___Final___16.11.2022.pdf` (no longer served by cea.nic.in on 2026-12-28); copy retrieved from the Internet Archive snapshot of 2024-01-11 17:19:12 UTC: `https://web.archive.org/web/20240111171912id_/https://cea.nic.in/wp-content/uploads/ps___lf/2022/11/20th_EPS____Report___Final___16.11.2022.pdf` | `docs/References/revision/cea_20th_eps_vol1/20th_EPS_Report_Final_16.11.2022.pdf` (195 pages, 17,366,754 bytes, SHA-256 7eb0ab90765be8f12f44e8abffe8f7f7519934f31763c50eb2d96a7c622ad0d2, equal to the archived length; an earlier resumed download with a damaged cross-reference table was replaced by this clean copy and both pages were re-read on it) | Delhi peak electricity demand, ex-bus: **7329 MW (2021-22)** and **12222 MW (2031-32)** → CAGR 5.247 %. Delhi electrical energy requirement, ex-bus: 31527 MU (2021-22) and 52792 MU (2031-32) → CAGR 5.29 % (note only, not a curve) | Table 2.11 "State/UT Wise Peak Electricity Demand – Ex Bus (in MW)", printed p. 39 = PDF p. 40; Table 2.9 "State/UT Wise Electrical Energy Requirement – Ex Bus (in MU)", printed p. 37 = PDF p. 38. Both read from the rendered page image (the text layer of these tables is column-shifted and gives wrong values, e.g. 50702 instead of 52792) |
| R6 | Central Electricity Authority (Ministry of Power, Government of India), *Guidelines and Best Practices for Operation & Maintenance of Distribution Transformers*, March 2023 (87 pages). Original URL `https://cea.nic.in/wp-content/uploads/notification/2023/03/Guidelines_for_OM_of_DTs.pdf` (cea.nic.in returned an HTML page to a script on 2026-12-28); copy from the Internet Archive snapshot of 2024-05-09 00:50:43 UTC: `https://web.archive.org/web/20240509005043id_/https://cea.nic.in/wp-content/uploads/notification/2023/03/Guidelines_for_OM_of_DTs.pdf` | `docs/References/revision/cea_dt_om_guidelines_2023/Guidelines_for_OM_of_DTs.pdf` | DT failure statistics for the context sentence (plan E2 closing step): "In case we assume an Avg high 10 % DT failure rate in the country, the number of DT failure would be around about 1.3 million/year" (an assumption stated by CEA, not a measured rate); "this failure rate is less than 1 % in developed countries compared to around 10 % in India in some utilities"; overloading listed as a utility-side cause: "Transformer that experiences sustained loading that exceeds the name plate capacity often faces failure due to overloading"; about 1.3 crore DTs installed, over 6 lakh MVA (March 2021) | Introduction, printed p. 3 = PDF p. 9 (10 % / 1.3 million); printed p. 2 = PDF p. 8 (1.3 crore DTs); Chapter 2 (C) Utility Side Defect, printed p. 21 = PDF p. 27 (overloading); Chapter 3 A, printed p. 28 = PDF p. 34 (< 1 % vs ~10 %). Text layer. The discom-wise 2020-21 failure-rate table on PDF p. 8 has a column-shifted text layer (state and discom names misaligned) and is **not** cited from the text |

Attempted and not used:
- CEA 20th EPS Volume II (NCR) and the Internet Archive copy of Vol. I of 2026-02-15: both truncated downloads
  (incomplete PDF); the truncated NCR file was deleted.
- CEA 20th EPS Volume III (Mega Cities), Dec. 2024 (`docs/References/revision/cea_20th_eps_megacities/`): complete, but
  Delhi is not one of its cities (chapters 5–49 list the cities), so it gives no Delhi rate.

## Sources already in the project library

| # | Source | Value used | Read where |
|---|---|---|---|
| R2 | State Load Despatch Centre Delhi (Delhi Transco Ltd.), *Annual Report 2024-25* (`docs/References/DELHI sldc ANNUAL REPORT 2024-25.pdf`) | Delhi maximum (peak) demand by year: 2015-16 **5846**, 2016-17 6261, 2017-18 6526, 2018-19 7016, 2019-20 7409, 2020-21 6314, 2021-22 **7323**, 2022-23 7695, 2023-24 7438, 2024-25 **8656** MW. Used: 5846 → 8656 (CAGR 4.458 %, 9 steps) and 7323 → 8656 (CAGR 5.733 %, 3 steps) | Section xi "Maximum demand in MW from 2015-16 to 2024-25", bar chart "Peak demand in MW", printed p. 17 = PDF p. 17 (read from the page image; year order checked on the axis) |
| R3 | IS 2026 (Part 7):2009 = IEC 60076-7:2005, *Loading guide for oil-immersed power transformers* | Current limit for distribution transformers under normal cyclic loading **1.5 pu**; ageing reference 98 °C; 120 / 140 °C hot-spot limits | Table 4, PDF p. 17 (printed p. 12), as already cited in `src/data_source/simulation.py` (`IS2026_7_NORMAL_CYCLIC_PU`) and `src/analytics/thermal.py` (`THRESHOLDS_C`, Cl. 6.2 eq. (2)) |
| R4 | IS 1180 (Part 1):2014 | Top-oil rise limits 35 K (≤ 200 kVA) / 40 K (> 200 kVA), the `main` set | as in `src/analytics/thermal.py` (Cl. 6.10.2, 7.10.2) |
| R5 | Hersbach et al., "The ERA5 global reanalysis", QJRMS 146(730):1999–2049, 2020 | ERA5 2 m temperature, grid point 28.50 N 77.25 E (v2 input, unchanged) | `data/era5/era5_meta.json` |

## Choices without a source (labelled [our choice])

- **+2 K ambient**: a uniform shift of every ERA5 step, a sensitivity case from the plan; no climate projection is
  cited for it.
- **Uniform scaling**: every DT current is multiplied by the same factor; the 2024 load shape is kept. Growth of Delhi's
  system peak (R1, R2) is used as a proxy for DT load growth; no DT-level growth rate is published in R1 or R2.
- **Formula-only sweep of g = 2 … 10 %**: first-event and stop years from n = ⌈ln f / ln(1 + g)⌉, no simulation.
- **Rated-load exceedance threshold K_hs > 1.0 pu** (decision D3): the nameplate rating itself (K = 1 by definition of
  the load factor in R3), not a value chosen from data.
