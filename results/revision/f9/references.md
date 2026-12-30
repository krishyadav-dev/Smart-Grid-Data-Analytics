# F9 references (paper revision F9, reviewer comment 6)

Local copies are in `docs/References/revision/f9/` (git-ignored, never committed).  Access date for every item:
30 Dec 2026.

## Delhi SLDC annual reports (seasonal factor, `data/delhi_sldc_monthly_f9.csv`)

List served by `https://delhisldc.org/app-api/annual-reports` (the SLDC website's "Annual Reports" page); files at
`https://www.delhisldc.org/Resources/<file>`.

| Short name | File (URL-encoded on the server) | Used | Pages |
|---|---|---|---|
| AR 2023-24 | `ANNUAL REPORT 2023-24.pdf` | 2023 all months (FY 2022-23 series Jan-Mar, FY 2023-24 series Apr-Dec); 2022 Apr-Dec (FY 2022-23 series); FY 2022-23 total (Salient Features) | p. 13 chart v; p. 20 |
| AR 2022-23 | `ANNUAL REPORT 2022-23.doc final.pdf` | 2022 Jan-Mar (FY 2021-22 series); cross-check of FY 2022-23 (integer labels); FY 2021-22 total | p. 13 chart v; p. 20 |
| AR 2019-20 | `ANNUAL REPORT 2019-20.pdf` | 2019 Apr-Dec; FY 2019-20 total | pp. 22, 25, 27, 30, 33, 35, 38, 40, 43 (tables 9.1-9.9, row U); p. 54 (consolidated); p. 13 |
| AR 2018-19 | `ANNUAL REPORT 2018-19.pdf` | 2019 Jan-Mar; FY 2018-19 total | pp. 54, 56, 59 (tables 9.10-9.12, row V); p. 62 (consolidated); p. 14 |
| AR 2021-22 | `ANNUAL REPORT 2021-22.doc (1).pdf` | FY 2021-22 total only (31116) | p. 11 |
| AR 2017-18 | `Annual Report.pdf` | downloaded for the fallback candidate 2018; not used (2018 not needed) | - |
| AR 2024-25 | (frozen; `docs/References/DELHI sldc ANNUAL REPORT 2024-25.pdf`) | cross-check of FY 2023-24 (frozen file `data/delhi_sldc_monthly_2023_25.csv`) | p. 14 |

## DoPT holiday O.M.s (Delhi calendars, `config/revision_f9_holidays.yaml`)

| Year | Document | URL (retrieved) | Page |
|---|---|---|---|
| 2023 | DoPT O.M. F.No.12/5/2022-JCA, 16 Jun 2022, Annexure I | `https://documents.doptcirculars.nic.in/D2/D02est/Naresh_NIC_1_20220616164953373JH62n.pdf` (direct; link found on staffnews.in's page for the O.M.) | 4 |
| 2022 | DoPT O.M. F.No.12/3/2021-JCA-2, 8 Jun 2021, Annexure I | `https://documents.doptcirculars.nic.in/D2/D02est/holiday%20list%2020220rsMX.pdf` via the Wayback Machine capture `20210924071153` (file name found in the Wayback CDX index of the DoPT circulars server; the live server's search needs a captcha) | 4 |
| 2019 | DoPT O.M. F.No.12/2/2018-JCA-2, 11 Jul 2018, Annexure I | `http://documents.doptcirculars.nic.in/D2/D02est/holiday%20list%202019%202m8fCo.pdf` via Wayback capture `20180827190646`; second copy `https://dopt.gov.in/sites/default/files/holiday%20list%202019%202_1.pdf` via Wayback capture `20201022211018` (link from staffnews.in) | 4 |
| 2019 | DoPT corrigendum F.No.12/2/2018-JCA-2, 12 Nov 2018 (Annexure II entry 8 only; not used) | `https://documents.doptcirculars.nic.in/D2/D02est/Corrigendum6J16d.pdf` | 1 |

## ERA5

Hersbach et al. 2020, QJRMS 146(730):1999-2049, doi:10.1002/qj.3803.  CDS dataset
`reanalysis-era5-single-levels-timeseries`, point 28.50 N 77.25 E, 2017-12-31 to 2023-12-31; request and job id in
`data/era5_years_f9/timeseries/request.json` and `results/revision/f9/era5_f9_meta.json`.
