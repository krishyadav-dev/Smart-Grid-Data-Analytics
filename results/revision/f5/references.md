# F5 references (thermal events with more weather years)

Every external source F5 uses, with the place it was read. Access date: 2026-12-28. No new document was downloaded
into `docs/References/revision/f5/`: the paper source is already in the library and the dataset page is a web page.

| # | Source | Where it is | Used for | Read where |
|---|---|---|---|---|
| R1 | Copernicus Climate Change Service (C3S), Climate Data Store, *ERA5 hourly data on single levels from 1940 to present*, dataset id `reanalysis-era5-single-levels`, doi:10.24381/cds.adbb2d47. URL `https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels` (read 2026-12-28) | web page (licence CC-BY, as the page states) | The data: hourly 2 m temperature (`2m_temperature`), product type `reanalysis`, 0.25° × 0.25° grid, 2014-12-31 and 2015–2024, retrieved through the CDS API (`ecmwf-datastores` client, key in `~/.cdsapirc`) with the request of `scripts/download_era5.py` (area N 28.75, W 77.0, S 28.5, E 77.25), only the year changed. Job ids and retrieval times: `data/era5_years/request.json` (git-ignored; copied into `era5_years_meta.json`). | Dataset page: title, DOI, "1940 to present", hourly, 0.25° × 0.25° for the reanalysis, "updated daily with a latency of about 5 days", the early release ERA5T "could be different from the final release 2 to 3 months later" |
| R2 | H. Hersbach et al., "The ERA5 global reanalysis", *Q. J. R. Meteorol. Soc.* 146(730):1999–2049, 2020, doi:10.1002/qj.3803 | `docs/References/Quart J Royal Meteoro Soc - 2020 - Hersbach - The ERA5 global reanalysis.pdf` (library item, already cited for the 2024 file) | (a) one model system for every year: "ERA5 is based on the Integrated Forecasting System (IFS) Cy41r2" — the weather years come from the same reanalysis system as 2024; (b) the preliminary product is replaced by the final product with a delay of 2–3 months, so all of 2015–2024 is final data in Dec 2026; (c) production streams start in Jan 2015 and Mar 2019 (2015–2023 contains stream transitions; the paper reports discontinuities at the transitions for the mesosphere, stratospheric humidity and some soil parameters, not for 2 m temperature) | (a) Abstract, PDF p. 1; Table 2, PDF p. 5 (model cycle Cy41r2 (2016)); (b) Section 2 text, PDF p. 10 ("Once a month, one month of this preliminary product is replaced by a more thoroughly quality-checked final product with a delay of 2–3 months"); (c) Table 3 "Start months in the consolidated public ERA5 dataset", PDF p. 10, and Section 9 limitations, PDF pp. 40–41 |
| R3 | IS 2026 (Part 7):2009 = IEC 60076-7:2005 | library (as E2 R3) | 1.5 pu DT limit (normal cyclic loading), 98 / 120 / 140 °C thresholds — unchanged from E2 | Table 4, PDF p. 17 (via E2) |
| R4 | IS 1180 (Part 1):2014 | library (as E2 R4) | `main` parameter set — unchanged | via `src/analytics/thermal.py` |

## Choices without a source ([our choice])

- Calendar alignment of a weather year to the 2024 load: by (month, day, time of day IST); in a non-leap year
  29 Feb is filled with the 96 values of 28 Feb of the same year.
- Pairing the 2024 load with other years' temperature (decision D8): breaks the load-weather link; a
  weather-sensitivity test, not a load forecast.
- f sweep grid, carry-over cut sweep (15–480 min), cluster-bootstrap clusters (calendar test-origin day), the
  F1-difference claim rule.
- Alert scale f = 1.387 and the 20-event gate are E2's (pre-registered there).
