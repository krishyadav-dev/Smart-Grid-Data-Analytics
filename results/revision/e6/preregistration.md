# E6a pre-registration: feeder and relay perturbations (after review)

Experiment E6a of the paper revision (plan `results/final/revision/paper_revision_plan.md` section 4, "E6a"; reviewer
comment 6). Written and committed **before any test-half run of any variant** (plan G5). The machine-readable copy is
`preregistration.json`; the code is `src/revision/e6_perturb.py` and `scripts/revision_e6_perturb.py` at the same
commit. `scripts/revision_e6_perturb.py run --half test` refuses to run unless these three files are committed
unchanged.

What this is: a **sensitivity analysis on one feeder tree** (the Stage B 11 kV feeder derived from IEEE 13). It is not a
second topology, a second load year or field evidence.

## 1. Fixed inputs (dataset v2 only, plan G1)

| Input | Path | Note |
|---|---|---|
| Pre-fault DT loads and OLTC tap per step | `results/year_2024_v2/` (`meter_frame_true.parquet`, `state.parquet`) | passed explicitly to `faults.steps_from_cache` |
| Event set | `faults.make_event_set` (stream `faults.events`) | checked column by column against `results/faults_2024_v2/fault_events.parquet` before any simulation |
| Split | `config/fault_split.yaml` | test half: `faults_test` (100) + `quiet_test` (100) |
| Labels | `results/faults_2024_v2/fault_events.parquet` | clearing time and relay element replaced per variant by the variant's own simulation |
| Engine parameters | `config/layer3_params_v2.yaml` | loaded explicitly: ρ* 2.0, coincidence 1, balance tolerance 0.1, δ 1.75 pp; never re-tuned |
| Relay (frozen) | `config/relay.yaml` | Is 261.946 A, EF 65.487 A, TMS 0.1 / 0.1, breaker 0.060 s, IEC SI k 0.14, α 0.02 |
| v2 year peak head current | 177.2765903614145 A | `results/faults_2024_v2/summary.json` `max_head_load_current_year_cache_a`, re-read and compared at run time |

No v1 file is read. `config/relay.yaml`, `src/data_source/faults.py`, `src/analytics/fault_engine.py` and
`src/analytics/evaluate.py` are imported, never edited.

## 2. Simulation path (one variant)

The `scripts/build_event_records.py --dataset v2` path, restricted to the 200 test-half events, on a perturbed copy of
the network:

1. `build_network("B")`, then the variant's network change (section 3), solved with `runpp_3ph`.
2. For each event in the frozen order (step, offset): the step's DT P and Q from the v2 cache × the variant's load
   factor and the cached OLTC tap → `faults.set_prefault`. **Tap rule:** variants that change the network or the load
   then settle the OLTC with the frozen controller (`oltc.regulate`, LDC settings unchanged, at most 40 moves, the
   same limit as the year run's initial settling, `feeder_model.py:761`); a utility's OLTC would follow the changed
   voltage profile. The relay variants keep the cached tap (pre-fault state identical to the frozen run).
3. `faults.build_sequence_network` for that step (its own sequence network), `faults.run_event` with the variant's
   relay, bursts kept. Record triggers as `build_event_records.build` assigns them over all 400 events.
4. Bursts → `meter_server.save_event_file` → `load_event_file` → `offline_pipeline.run_stream` (Layer 1/2 code paths
   without the broker, as `run_layer3_fault.py docs`) → validated burst documents.
5. Frozen engine `fault_engine.run_batch` with the frozen v2 parameters; the engine's relay configuration is the
   variant's relay (same IEC SI curve). Scored with `evaluate` functions (read only).

## 3. Variants (11, fixed here)

| Id | Change | Tap | Relay | Paired reference | Source of the value |
|---|---|---|---|---|---|
| `base` | none | cached | frozen | – | frozen pipeline; **reproduction check** |
| `base_regulated` | none | regulated | frozen | `base` | control for the tap rule |
| `lines_x0.5` | every line `length_km` × 0.5 | regulated | frozen | `base_regulated` | [our choice] (plan) |
| `lines_x2` | every line `length_km` × 2 | regulated | frozen | `base_regulated` | [our choice] (plan) |
| `ssc_+50pct` | 66 kV source `s_sc_max_mva` (and `s_sc_min_mva`) × 1.5 → 37.8 kA | regulated | frozen | `base_regulated` | [our choice] (plan); frozen 25.2 kA = 0.8 × 31.5 kA, CEA Manual on Transmission Planning Criteria 2025 §5.1.5, PDF p. 35. +50 % lies above the 31.5 kA 66 kV equipment rating there: a stress case, not a planning case |
| `ssc_-50pct` | same × 0.5 → 12.6 kA | regulated | frozen | `base_regulated` | [our choice] (plan) |
| `load_x0.5` | step DT P and Q × 0.5 | regulated | frozen | `base_regulated` | [our choice] (plan) |
| `load_x1.3` | step DT P and Q × 1.3 | regulated | frozen | `base_regulated` | [our choice] (plan) |
| `tms_0.05` | TMS 0.05, phase and EF elements | cached | Is, EF frozen | `base` | [our choice] (plan): half and double the frozen TMS 0.1 (`config/relay.yaml`, itself marked "verify"; a relay at TMS = 0.1 appears in the NPAG 2011 worked example, PDF p. 156); both values are settable on a relay with TMS steps of 0.025 and a maximum of 1.2 (NPAG PDF pp. 166 and 156). No source gives a "typical range"; see `references.md` |
| `tms_0.2` | TMS 0.2, both elements | cached | Is, EF frozen | `base` | as above |
| `relay_v2peak` | Is = 1.2 × 177.2766 A = 212.73 A; EF = 0.30 × 177.2766 A = 53.18 A; TMS 0.1 | cached | `faults.relay_settings` | `base` | the frozen relay rule (Is factor 1.2, project rule X.1; EF 30 % of full-load current, NPAG §9.16 PDF p. 145) applied to the v2 peak. **Decision D1 check**: the frozen relay stays primary |

## 4. Checks (recorded per variant, never relaxed)

Network checks on the built network (nominal Stage B loads × load factor, OLTC regulated where the tap rule says so):

- 3PH hand check at 632 within 2 % (`faults.check_3ph_632`);
- Is < 730 A (config 601 ampacity) and remote-bus bolted 3PH current / Is ≥ 1.5 (`faults.relay_margins`);
- pickup above the maximum load current: Is > 177.28 A × load factor (**approximation**: the year is not re-run for a
  variant), plus Is > the largest pre-fault head current over the 200 simulated windows;
- earth-fault security: largest pre-fault head |3I0| over the 200 windows < 0.5 × EF pickup (model-symmetry check, as
  in `run_faults.py`; the year-cache version is not variant-specific);
- run-level: IS 17036 classification of every simulated burst equals the bins of its simulated residual and duration;
  no 3PH or LL (arc) test fault left uncleared.

A variant that fails any check is **still simulated and scored**, and the failure is reported as a result next to its
scores. No threshold is changed.

## 5. Metrics (per variant, test half)

Primary (same definitions as `results/layer3_v2/fault/summary.json`):

1. detection recall over the 100 test faults, Wilson interval;
2. quiet windows with an alarm (of 100) and false-positive alerts;
3. type, 4 classes (and LL/LLG merged);
4. zone accuracy; deepest-DT baseline zone accuracy; engine − baseline, paired bootstrap over the faults (2,000
   resamples, stream `revision.e6.zone.<variant>`, master seed 42) and exact McNemar;
5. clearing times: simulated `t_clear_s` of the cleared test faults (min / median / max, by element), faults not
   cleared, element counts; the engine's observed-minus-label clearing and IDMT-expected-minus-observed.

Secondary: no-dip faults (feeder head never below 90 %) and their detection, smallest head ρ among them and the
largest head ρ in quiet windows (margins to ρ* 2.0); detection before the breaker opens; pre-fault DT voltage range;
tap moves; zone error direction.

Paired, per fault, against the variant's reference (table above): exact McNemar on detection, type, zone and baseline
correctness, with the list of faults that change.

## 6. Pass/fail gates of the procedure (not of the results)

- `base` must reproduce the stored v2 records of the 200 test events exactly (every burst present, same length and
  t_start, max |ΔV| and |ΔI| < 1e-6) and the frozen test-half headline counts (detection 100, quiet alarms 0, type 90,
  zone 91, baseline 67). If it does not, the experiment stops and reports that.
- Each variant runs once on the test half, through the heavy-job queue. A crash is reported; a variant is re-run only
  for a code fault that does not depend on its results, and any such re-run is listed as a deviation.

## 7. Development runs before this commit (tuning half only)

To test the code, `base` was run on the whole **tuning half** (`faults_tune` + `quiet_tune`) into
`results/revision/e6/dev/variants/base/run.json`. It reproduced the stored v2 records of those 200 events exactly
(4,600 bursts, max |ΔV| = max |ΔI| = 0) and the stored tuning-curve values at the frozen parameters (type 90/100 at
tolerance 0.10, zone 92/100 at δ 1.75 pp; `results/layer3_v2/fault/tuning.json` `tol_curve`, `delta_curve`).
`lines_x2`, `relay_v2peak` and `load_x1.3` were smoke-tested on 8 tuning faults and 4 tuning quiet windows (scratch
output, not kept) to exercise the regulated-tap, relay and scoring code paths; all checks passed there. No test-half
event was simulated or scored before this commit. The variant list and rules above come from the plan and were not
changed after any development run.

## 8. Expectations written before the run (to be checked, not tuned to)

- Detection stays 100/100 in every variant (one relay clears every fault; fault currents rise far above ρ* at the
  head for most faults). The no-dip faults are the sensitive subset.
- `relay_v2peak` and the TMS variants change clearing times and burst lengths only; type and zone should not change,
  because ρ, the dip pattern and the zone rule do not depend on the relay. Faults below the frozen pickups may now be
  cleared under `relay_v2peak`.
- `lines_x2` and `ssc_-50pct` lower fault currents; `load_x1.3` raises the pre-fault current and so lowers ρ. These are
  where ρ-based detection of no-dip faults could fall below ρ* 2.0.
