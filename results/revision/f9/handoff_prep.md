# F9 hand-off from the PREPARE stage to the RUN stage

Worktree `D:\Projects\SmartGrid-wt\e2`, branch `revision/f9-load-years`.  Python
`D:\Projects\SmartGrid\venv\Scripts\python.exe` (below: `PY`).  All commands from the worktree root.  Never merge, never
push, never touch `D:\Projects\SmartGrid`.  Technical record for the authors, not paper text.

## 0. State at hand-off

- Tags: `revision-f9-cp0` (risk register, inputs), `revision-f9-cp1` (pre-registration, code, dry runs).
- Years (year rule): 2023, 2022, 2019 (`results/revision/f9/inputs_check.json`).
- Inputs present (git-ignored): `data/era5_years_f9/era5_t2m_delhi_<Y>_daily_ist.parquet` and `..._ist_15min.parquet`.
- Dry runs: `results/revision/f9/dry_run.json` (part A: three scratch years end to end; part B: every 2024
  reproduction exact).  Scratch outputs in `results/year_scratch_f9/` (git-ignored; may be deleted).
- Nothing of the real F9 years exists yet: no `results/year_<Y>_f9/`, no label read.

## 1. Before starting

```
PY scripts/revision_guard.py check                 # must PASS
PY scripts/revision_heavy.py --status              # the queue must be free (or wait for it)
PY scripts/revision_f9_run.py status               # every stage false
```
Disk: each year needs about 2 GB; the load stage stops itself below 20 GB free.

## 2. Run (each group is one heavy-queue job; order fixed by the pre-registration)

Simplest: one command that queues the groups one after another (start it with `run_in_background`):

```
PY scripts/revision_f9_run.py all          # load -> light -> c1 -> jokar, each via scripts/revision_heavy.py
```

Or group by group (same effect; use this to resume after an interruption):

| Step | Command | What runs | Projected |
|---|---|---|---|
| 1 | `PY scripts/revision_heavy.py --label f9-load -- PY scripts/revision_f9_run.py load` | 3 workers: `revision_f9_year.py load --year Y` for 2023, 2022, 2019 at once | ~1 h 45 min |
| 2 | `PY scripts/revision_heavy.py --label f9-light -- PY scripts/revision_f9_run.py light` | 3 workers, one per year: faults -> thermal -> theft hes -> theft balance | ~35 min |
| 3 | `PY scripts/revision_heavy.py --label f9-c1 -- PY scripts/revision_f9_run.py c1` | C1 per year in turn (joblib) | ~1 min |
| 4 | `PY scripts/revision_heavy.py --label f9-jokar -- PY scripts/revision_f9_run.py jokar` | Jokar per year in turn (joblib, 7 workers) | ~1 h 45 min |
| 5 | `PY scripts/revision_f9_run.py score` | `revision_f9_score.py score --year Y` for each year (once), then `pool` | ~5 min |
| 6 | `PY scripts/revision_f9_score.py collect` | `results/revision/f9/results.json` (verdicts, readings; no label read) | seconds |

Logs: `results/revision/f9/logs/` (one file per worker / stage); heavy-queue log in the git common dir
(`revision_heavy.log`).  Poll a log with sleeps of at most 5 minutes, or wait for the background notification.

## 3. Markers and resuming

- Per year and stage: `results/year_<Y>_f9/markers/<stage>.started` / `<stage>.done` (stages: `load`, `faults`,
  `thermal`, `theft_hes`, `theft_balance`, `theft_c1`, `theft_jokar`).  A stage with `.done` is skipped; a stage with
  `.started` and no `.done` is cleaned and redone (the head-end archive keeps complete months; Jokar keeps finished
  chunk files in `results/year_<Y>_f9/theft/jokar_parts_96_circular/`).
- After a shutdown: re-run the same group command (or `all`); finished work is not repeated.
- Scoring markers: `results/revision/f9/<Y>/labels_opened.json`, `scored_once.json` (per year), `thermal_pool_once.json`.
  The scorer refuses a second run.  NEVER delete these to re-score.
- Per-stage records (committed): `results/revision/f9/<Y>/<stage>.json` (timings, checks, read guard).

## 4. Checks to make after each group (report, never adjust)

- `load`: `results/year_<Y>_f9/acceptance.json` `passed_with_energy_identity`; `reads_load.json` `passed`;
  `run_info.json` `f9` block (streams, seasonal factor, weekday holidays).
- `light`: `results/revision/f9/<Y>/faults.json` `network_asserted` (pickup margin against the year's max head
  current); `thermal.json` `kp_at_f_within_limit`; `theft_hes.json` `check_against_direct_household_daily`
  (rows_only_one_side 0, same_offline_days true, max_abs_diff 0).
- `c1` / `jokar`: `theft_c1.json`, `theft_jokar.json` (`skipped_fewer_than_min_train_days`, elapsed).
- `reads.passed` true in every stage record.

## 5. Stop rule (pre-registered; time only)

If at 06:30 on 31 Dec a group is still running: let the running stage finish only if its projected end is before
07:30; otherwise stop it (kill the worker processes of that group only), then run
`PY scripts/revision_f9_run.py score --allow-missing` and `collect`; report which stages were not run.  Whole stages
only; never stop because of a result.

## 6. Commit cp2

Commit the per-year records, `scored.json`, `labels_opened.json`, `scored_once.json`, `thermal_pool*.json`,
`results.json`, the logs and the report (`results/revision/f9/report.md`, technical, no paper prose; every number with
file + JSON key; the independence statement of preregistration section 1 verbatim in substance).  Run the guard and the
F9 tests (`PY -m pytest -q tests/revision/test_f9_inputs.py tests/revision/test_f9_years.py`) first; commit message
states the tests run, no Co-Authored-By trailer; tag `revision-f9-cp2`.
