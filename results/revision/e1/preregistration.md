# E1 pre-registration (frozen before any scoring)

Written and committed (tag `revision-e1-cp1`) **before** the switching bursts were built for the drawn set and before
any engine, rule or metric was run on them or re-run on the fault test half. Plan: `results/final/revision/paper_revision_plan.md`
section 4, E1 (decision D4: R1–R3 pre-registered). Everything here is "after review" (after the reviewers' comments).

## Frozen at this commit

| Item | File |
|---|---|
| Switching set: 300 windows, ids 1001–1300, 60 per type, parameters per window, times, tune/test split (30/30 per type) | `results/revision/e1/switching_events.csv` |
| Design: model per type, every parameter range with its source or [our choice], stream `switching.events/v2` (master seed 42), record lengths, guard gap, rules text, scoring text, input paths | `results/revision/e1/design.json` |
| Model code | `src/revision/switching.py` |
| Rules R1–R3 (wrapper; `fault_engine.py` unchanged) | `src/revision/fault_rules.py` |
| Build and scoring code | `scripts/revision_e1.py` (`build`, `score`; `score` refuses to run if these files are not committed, and runs once: marker `scored.json`) |
| Sources | `results/revision/e1/references.md` |
| Tests | `tests/revision/test_e1_switching.py` |

## What was run before this commit

- A **smoke check** on a different stream (`switching.smoke/v2`, 10 windows, ids 9001–9010) to debug the build and the
  pipeline. It found one sign error (cold-load pickup raised the voltage instead of lowering it), fixed before the
  draw. The smoke windows are not part of the set, were deleted, and are not reported.
- The unit tests above (synthetic bursts and the 2024-06-17 21:45 v2 step only).
- `draw` (twice: the second run, after correcting a page number in a source string, reproduced the CSV byte for byte).

## Primary and secondary analyses

1. **Primary.** Frozen v2 engine (`config/layer3_params_v2.yaml`, ρ\* 2.0; `config/relay.yaml`) on all 300 windows:
   false-alarm windows per type with Wilson 95 % intervals; feeder-head ρ against 2.327 and ρ\* 2.0.
2. **Primary.** Engine + R1–R3 (R2 at burst level, as the plan states) on the switching **test** half, and on
   `faults_test` + `quiet_test`: detection, type and zone against the frozen 100 / 90 / 91; every change listed.
3. **Secondary (pre-registered).** R2e (event level) in place of R2, on the same data. Tune-half results of the rules
   are reported next to the test half; nothing is chosen on the tune half.
4. Anything computed after the scoring run is labelled "after results, descriptive".

## Addendum after review (2026-12-28; not part of the frozen design)

1. **Smoke check disclosure.** Besides building the 10 smoke windows, the smoke command ran the frozen engine and
   R1–R3 on them and printed the engine events, rule faults, power-quality events, restorations and the event table
   (`scripts/revision_e1.py`, `cmd_smoke`). These outputs were seen before the design was frozen at cp1, and R2e
   was added as a secondary analysis before cp1. R1–R3 as scored are the plan's text.
2. **S3 units bug (after results, correction).** The cp1 code for capacitor energising (S3 'on') added the
   feeder-head current in per unit to `k_cap * I_cap,rated` in A, so the first post-switching head sample lost the
   head load current. The design text above (|I_head| + k_cap · I_cap,rated, A per phase) was not changed; the code
   was corrected to match it (commit `cac711d`), the set was rebuilt (2026-12-28 05:47, `s3_fix_check.json`), and
   the switching windows were scored a second time (at commit `cf753af`; `scored.json`). See `report.md`, section
   "0. Repair after review".
