# Audit of the household `emarc_row` field (Stage 5 step C)

In v1, `HouseholdSet.emarc_row` is a row of the eMARC shape library (`emarc.ShapeLibrary`, 116 households).
In dataset v2 it is an index into the 56-source pool, `generator_v2.SourceLibrary.households` (sorted ids).
Every use in `src/`, `scripts/` and `tests/` was found with a full-text search for `emarc_row`. Each use is
listed below with its check. Any other code that consumes `HouseholdSet` was searched for the fields it reads.

| # | Location | Use | Reached on the v2 path? | Check |
|---|---|---|---|---|
| 1 | `src/data_source/households.py:154` | Field definition of `HouseholdSet` | yes (field set) | The comment now gives both meanings (v1 library row, v2 pool index). No code in `households.py` reads it. |
| 2 | `src/data_source/households.py:257, 265, 283` | `build_households` (v1) takes and stores `emarc_row` | no | v2 builds the set with `generator_v2.build_households_v2`. The v1 output is unchanged (refactor compared on all 8,020 households, commit B). |
| 3 | `src/data_source/emarc.py:191-194` | `profile_ids(lib, emarc_row, days)`: library month profile per household | no | Called only from `simulation.build_population` (v1). It receives the v1 library rows and never a v2 pool index. |
| 4 | `src/data_source/simulation.py:104, 116` | `design_peak(..., emarc_row, ...)`: v1 pool-average series grouped by library row | no | v1 only. Its argument is the v1 assignment over the eligible pool, not `hh.emarc_row`. v2 counts come from `generator_v2.expected_series` (frozen in `config/dataset_v2.yaml`). |
| 5 | `src/data_source/simulation.py:152-175, 201` | v1 `build_population`: `e_row`, `emarc_households_used_by_feeder` | no | v1 only. v2 sets `emarc_households_used_by_feeder` from the source ids (`simulation_v2.build_population_v2`). |
| 6 | `src/data_source/generator_v2.py:418` | `build_households_v2` sets `emarc_row = searchsorted(lib.households, source)` | yes | `lib.households` is sorted, so the index is exact. Test `test_v2_emarc_row_points_into_the_pool`: `lib.households[hh.emarc_row] == source` and every `profile_id` row belongs to the household's own source. |
| 7 | `tests/test_households_shape.py:97, 101` | v1 population tests: determinism, `profile_id` = library month profile of `emarc_row` | no | v1 semantics, run on the v1 population only. |

**Consumers of `HouseholdSet` that do not read `emarc_row`.** These files were searched for `hh.<field>`:
`metering.py`, `theft_reinjection.py`, `ntl_inputs.py`, `offline_pipeline.py`, `src/analytics/`, `scripts/`.
None of them reads `emarc_row`. The fields they do read were checked for their v2 meaning:

| Field | v1 meaning | v2 meaning | Check |
|---|---|---|---|
| `true_kwh` | SGCC daily kWh (interpolated) | selected source day's kWh × f(d) | `test_load_is_the_source_day_times_factor_and_no_sgcc_energy` |
| `profiles`, `profile_id` | library month profile | each source day's mean-1 profile (zero for zero-energy days); the selected day's row | same test: `true_kw_day` = source day's 96 blocks × f(d) |
| `offline` | SGCC NaN days | SGCC NaN days of the feeder-pool consumers (V-b, as v1) | `build_population_v2` |
| `mostly_zero` | SGCC mostly-zero consumer | false for every household (§8 item 8 applies to the sources; no pool source is mostly zero) | `config/dataset_v2.yaml` `households.mostly_zero_flag`. Theft candidates are therefore every household. |
| `hh_id`, `consumer_id`, `bus`, `dt`, `dt_index`, `phase`, `qp_ratio`, `days` | as v1 | as v1 (placement by `households.place_households`, stream `households.placement`) | refactor identical on 8,020 households |

**Cache files.** `households.parquet` (`metering.ground_truth`) and `household_daily*.parquet` carry no eMARC
column. In `run_info.json`, `emarc_households_used_by_feeder` is the number of distinct sources (56).
The provenance of every v2 household-day (source, selected source date, continuation flag, factor) is in
`results/year_2024_v2/selection_v2.parquet`.

**Related finding: code that rebuilds a population (not an `emarc_row` use).**
`src/data_source/ntl_inputs.py:73` (theft-engine inputs) and `scripts/reinject_theft.py:57` call the v1
`simulation.build_population()` themselves. On v2 they must take the v2 population
(`simulation_v2.build_population_v2`). This is for step E (theft engine on v2). It is not used in step C.
`scripts/run_faults.py` now takes `--dataset v2` (step C).

**Result: no downstream use depends on the v1 meaning of `emarc_row`. No change needed beyond the field comment.**
