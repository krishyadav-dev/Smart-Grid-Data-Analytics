# F2: balance with missing and correlated meter data (technical report for the authors)

Date: 2026-12-28. Branch `revision/f2-balance-gaps` (worktree folder `SmartGrid-wt/e5`, name historical).
Plan: `results/final/revision/revision_fix_plan.md` §2 F2 (shortcomings S13, S15; reviewer comment 3). This is a
technical record for the authors, not paper text.

**Status: PRE-REGISTERED, NOT YET SCORED.** The design, every parameter and threshold, the sealed-set
generators and the scoring code are frozen in `results/revision/f2/preregistration.json` and the code at tag
`revision-f2-cp1`. No sealed draw (`revision.f2.sealed/*`) exists yet. This file is completed after the single
scoring run.

Per decision D7 the F2 results are an **extension designed after the E5 results were seen, tested on fresh
sealed draws**, reported next to the E5 results, which stay the results of record.

## 1. What is pre-registered (summary; the JSON is the record)

- **Layer** `src/revision/balance_gaps.py` on top of the frozen `ntl_engine.balance_estimates` (never edited);
  rules in its module docstring. Variants scored on every sealed draw: `frozen` (engine as is), `sas` (E5
  skip-and-scale, the plan's fix), `lf` (local fill ±14 days), `gaps` (lf + zero-household-coverage rule +
  ratio-of-sums E^_offline), `f2` (gaps + drift track on balance A; **the recommended pipeline**), `f2_sas`.
- **Design data (G7).** Every choice was made on development draws only (streams `revision.f2.dev/*`):
  `results/revision/f2/dev/grid.json` (pass 1), `candidates.json` (pass 2), `final_dry_run.json` (the frozen
  pipeline on dev draws; written by the summary code before its annual/MAE verdicts were split, so its
  verdict fields have the older layout). The E5 test runs were not used for any choice; E5's committed
  summary is read only to set the band (below).
- **Scenarios** (`scripts/revision_f2_common.py` `SCENARIOS`), 10 sealed seeds per level: A correlated DT
  outages (`common_days`, `group_days`, `blocks_independent`, `blocks_common`, `peak_months`, `long_blocks`,
  `intraday`), B correlated gain drift (`ct_batch`, `ct_step`), C household gaps with DT gaps
  (`hh_episodes`, `hh_dcu`, `hh_dcu_with_dt`). G11 sweeps (`G11_SWEEPS`): common DT drift, head-meter
  drift, L^_tech scale error, daily noise on balance A (with and without drift).
- **Criteria** (`preregistration.json` `criteria`):
  - annual-error band = unperturbed +1.248 % ± 3.066 pp = **−1.818 % … +4.314 %** (the largest deviation from
    the unperturbed error over E5's within-class drift runs, `results/revision/e5/balances/summary.json`);
  - DT-day MAE band (Jul–Dec) = 1.25 × 7.885 kWh = **9.857 kWh** [our choice];
  - a level passes if every seed is inside the band (annual) and every seed's MAE is under the band (MAE);
    groups A, B, C pass if every scenario with core levels passes; **fix verdict** pass = `f2` passes A, B, C on
    both; partial = `f2` passes the annual criterion in A and C; fail otherwise;
  - drift flag: sensitivity ≥ 90 % on group-B runs whose frozen error is out of band; false-flag rate ≤ 5 %
    on groups A and C.
