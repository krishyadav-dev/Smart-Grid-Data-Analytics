# F5b references (round 2 of F5)

Access date 2026-12-29. No new document was downloaded into `docs/References/revision/f5b/`. Round 2 uses the sources
of round 1 (`results/revision/f5/references.md`: R1 ERA5 single levels, R1b ERA5 point time series, R2 Hersbach et al.
2020, R3 IS 2026 (Part 7):2009 = IEC 60076-7:2005, R4 IS 1180 (Part 1):2014) for the same purposes, plus one further
reading of R2 below.

| # | Source | Where | Used for | Read where |
|---|---|---|---|---|
| R1b | ERA5 hourly time-series data on single levels, `reanalysis-era5-single-levels-timeseries`, doi:10.24381/1cf1ad76 (round 1 R1b) | web page, read in round 1 | the new sealed years 1992–2014 (request 1991-12-31/2015-12-31 at 28.50 N 77.25 E) through the route validated in round 1 amendment 1; identity with the round-1 file is checked again on the overlapping hours (`era5_f5b_validation.json`) | as round 1 |
| R2 | H. Hersbach et al., "The ERA5 global reanalysis", Q. J. R. Meteorol. Soc. 146(730):1999–2049, 2020, doi:10.1002/qj.3803 | `docs/References/Quart J Royal Meteoro Soc - 2020 - Hersbach - The ERA5 global reanalysis.pdf` | caveat for the older years: the consolidated ERA5 1979–2019 is a collation of production streams; HRES streams start, among others, Sep 1995, Jan 2000, Oct 2000–Oct 2006 (repair runs), Jan 2008, Jan 2010, Jan 2015 (Table 3), so 1992–2014 crosses several stream transitions; the most serious discontinuity named is in stratospheric and upper-tropospheric temperature on 1 Jan 2000, and the 2000–2006 re-run (ERA5.1) "differs very little in the troposphere" | Table 3 and the text below it, PDF p. 10 (journal p. 2008) |

## Choices without a source ([our choice])

- The −1 K allowance for older years being cooler in the year rule, and its sweep (−3 … +1 K).
- Probability 0.95 in the year rule; the year bootstrap and Poisson models of the per-year counts.
- The contiguous block of years ending 2014 and the floor 1979.
- Secondary criterion B (distinct (calendar day, DT) units ≥ 20): justified in `solution_log.md` section 5 by the
  round-1 dependence note, not by a standard.
- All round-1 [our choice] items (calendar alignment and 29 Feb, decision D8, sweep grids, clusters, claim rule).
