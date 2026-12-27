# Paper 1010 revision plan (iCONECCT-2027), version 2: checked against the repository

Date: 2026-12-27. Revised PDF due **2026-12-31** (IEEE PDF eXpress, similarity < 20 %, no AI-generated text).
The reviews were written on the **v1 manuscript**. Dataset v2 is final and merged into `main` (2ce6844).

This version replaces the plan of the same morning. Every number, path and runtime below was checked against the
repository by four read-only audits on 27 Dec: fault pipeline, theft pipeline, thermal pipeline, and the numbers together
with the v1 defaults. A file path with a line number is where the claim was checked.

**Rule for this revision: v2 everywhere. v1 is used only where section 1 says it is necessary, and never as an input to a
new experiment.**

---

## 0. What changed from the first plan

| Change | Why |
|---|---|
| v1 dropped from E2 (thermal) and from every new experiment | v1's loading comes from pinned household counts; its errors must not carry into new results |
| E2 redesigned around a measured growth factor | Under IS 1180 the first 98 °C event needs a 1.336 × load scale, and the IS 2026-7 1.5 pu limit is reached at about 1.39 × (thermal audit) |
| E1 now has three pre-registered rules (R1–R3) | The frozen engine treats a DT-meter current rise, an energising burst and a swell as faults (fault audit) |
| **E6b dropped** | The v2 loads were generated from Delhi's 2024 temperature (pooled K_oil–ambient r = 0.561). The ERA5 download script is fixed to 2024 and overwrites the v2 ambient files. 2024 is a leap year. |
| New **relay decision (D1)** | The v2 relay was computed from the **v1** year's peak current (218.3 A). The v2 peak is 177.28 A. |
| New **guardrails** (section 3) | About 30 constants and default arguments still point to v1 paths, and several scripts overwrite frozen v2 files without a guard |
| Corrections list (section 5) | Three numbers in the first plan were paired or worded wrongly |

---

## 1. Where v1 may appear

| Item | v1 use | Verdict |
|---|---|---|
| Response letter | Says the dataset changed, why and when | **Necessary.** The reviewers read v1 numbers. |
| Reason v1 was replaced | One measurement: v1 within-month shape correlation **0.99989** against **0.5102** for real eMARC, same method (addendum J). Cited from the **v1 file** `results/layer3/ntl_inj2/summary.json` `addendum_j.j1_shape_similarity.simulated_honest_2024.within_month_mean_corr.median` | **Necessary**, once, in the method or limitations |
| Replication of the fault zone and balances on v1 (zone 85 against 70; balance +2.6 %) | One sentence for comment 6 | **Optional (decision D2).** Its flaw does not touch these engines, but v1 loading came from pinned counts, and E6a gives v2-only evidence. Default: leave it out. |
| v1 detector, v1 thermal, v1 55 K events | – | **Not used.** The v1 detector result was the artefact; v1 thermal loading is a construction choice. |
| Fault event set and tune/test split (`config/fault_split.yaml`) | Ids were first written for v1 | **Not v1 data.** `make_event_set` draws from the dataset-independent stream `faults.events`; v1 and v2 `fault_events.parquet` are identical in all 400 rows (event_id, step, bus, type, phases, R_f). Use as is. |
| Relay settings (`config/relay.yaml`) | Is = 1.2 × 218.288 A, the **v1** year's head peak | **v1 carry-over inside the v2 results.** See D1. |
| SGCC data | Real SGCC is used in v2 only for the theft share and offline masks; E4 would use its real labels | **Not v1.** v1's flaw was the synthetic intraday shape, not SGCC. Never use the v1 pools (`sgcc.build_pools`, `map_to_sgcc`, `results/year_2024/sgcc_detector_*`). |

---

## 2. Comment → experiment map

| # | Reviewer comment | Answered by | How fully |
|---|---|---|---|
| 1 | Theft detector does not generalise to unseen attacks | E0 (v2 numbers), E3 (attack families outside h1–h6) | Mostly |
| 2 | No hot-spot events under IS 1180 | E2 (load-growth threshold, alerts near the limit, rated-load exceedance) | Mostly; also explains *why* there are none |
| 3 | Simulation only | **Not possible in 4 days; stated plainly.** E5 narrows the simulation-to-field gap. | Partly; stays a limitation |
| 4 | Synthetic attack models | E3, E4 (optional) | Partly |
| 5 | Fault threshold against normal switching | E1 | Fully at the RMS-envelope level |
| 6 | One feeder, year, topology | E6a (feeder and relay perturbations); D2 | Partly; no second topology or load year |

---

## 3. Guardrails for every experiment

These come from the audits: the code still has many v1 defaults, and several scripts write into frozen v2 folders.

- **G1. Explicit v2 inputs only.** Each revision script passes every path and parameter file explicitly and asserts it
  contains `_v2` (or is dataset-independent). v1 defaults that a new script would otherwise pick up silently:
  - `config.YEAR_CACHE_DIR` (`src/data_source/config.py:62`) is `results/year_2024`. It is the default `cache=` of
    `faults.max_head_current_a`, `step_from_cache`, `steps_from_cache`, `head_residual_from_cache` and many `evaluate.*`
    functions.
  - `fault_engine.PARAMS_YAML` (`src/analytics/fault_engine.py:86`) is the v1 file, so `load_params()` gives **ρ\* = 1.7**.
  - `evaluate.FAULT_EVENTS` and `load_labels()` (`evaluate.py:47,87`).
  - `theft_reinjection.write(v1_cache=V1_CACHE, sweep=True)` (`theft_reinjection.py:96`).
  - Every script's `--dataset` default is `v1`. Module globals stay v1 until `set_dataset("v2")` is called.
- **G2. New output folders only.** Write to `results/revision/<exp>/` (and, for E3, the new folders
  `results/year_2024_v2_inj4/` and `results/layer3_v2/ntl_inj4/`). Never call these with their default outputs:
  - `cmd_docs`, `cmd_test` or `--dry-run-tuning-half` of `run_layer3_fault.py`;
  - `run_faults.py`, `build_event_records.py`, `layer3_*_addendum.py`;
  - `cmd_reference`, `_write_summary` or `cmd_evaluate` of `run_layer3_thermal.py`;
  - `cmd_balance` of `run_layer3_ntl_inj2.py`.

  Each of these rewrites frozen v2 files without a guard. When reusing the thermal helpers, call `set_dataset("v2")`, then
  reassign `OUT`, `SUMMARY` and `FORECASTS_TEST`.
- **G3. Hash guard.** `scripts/revision_guard.py` records SHA-256 of every frozen v2 input and output before work starts:
  - `results/layer3_v2/**`, `results/final/**`;
  - `results/year_2024_v2*/**`, `results/faults_2024_v2/**`;
  - `config/*_v2.yaml`, `config/relay.yaml`, `config/fault_split.yaml`, `config/layer3_ntl_4b_frozen.yaml`;
  - `data/era5/*`.

  It runs again after every experiment and fails on any change.
- **G4. Do not edit frozen code.**
  - Editing `src/analytics/ntl_step.py`, `src/analytics/evaluate.py` or `scripts/run_phase4b.py` breaks Phase 4b's
    frozen-commit check (`run_phase4b.py:565-572`).
  - Adding to `ATTACKS` or `ENERGY_THEFT` changes the Jokar training attacks and the parametrised tests.
  - New logic goes in new modules.
- **G5. Pre-register before opening.** Each new rule or new event set is drawn and frozen in a committed file before it is
  scored, the same pattern as Phases 3–4. Results are labelled "after review" in the reports.
- **G6. Tests as a second guard.** These pin v2 results and must stay green on every branch:
  - `tests/dashboard/test_results_v2.py`, `tests/analytics/test_stage5_intervals.py`, `test_live_alerts.py`;
  - `test_stage5_thermal.py`, `test_stub_feed.py`, `test_leakage.py` (injection 3 hashes), `test_theft_reinjection.py`.

---

## 4. Experiments

ETAs are working hours (code + compute + scoring). Compute figures are recorded runtimes:
- run_faults v2, 400 events: 728.9 s; build_event_records: 124.7 s; test-half scoring: 24.6 s;
- Jokar fit: 8,649 s (injection 3 baseline 8,080 s); C1: 7.6 s; HES archive for one injection: about 24 min;
- thermal reference: 28.2 s; LSTM test: 1,045 s on CUDA.

### E0. Numbers sheet on v2. Priority 1. ETA 2 h. No new runs. Answers comments 1 and 6.

**What.** `scripts/revision_numbers.py` reads every number the paper needs **by key** (nothing copied by hand) and writes
`results/revision/e0/numbers.json` and `numbers.md`. It contains:
- **Fault:** zone 91/100 against 67/100, paired +0.24 [0.14, 0.34], McNemar b = 29, c = 5, p = 3.9e-5; type 90/100;
  no-dip 11/11; smallest no-dip head ρ 2.327.
- **Balances:** 171.90 against 169.78 MWh; un-netted 397.57 MWh; DT-day r 0.945.
- **Stage 5 detector** (update variant), leave-one-attack-out:
  - macro AP 0.254 [0.202, 0.343], precision at 1 % 0.299, prevalence 0.0125;
  - per-fold AP h1 0.114, h2 0.291, h3 0.322, h4 0.289, h5 0.288, h6 0.382;
  - honest-day rate 0.382.
- **Phase 4b:** C1 0.408 against 0.242, +0.166 [+0.062, +0.383]; precision at 1 % 0.299 against 0.302; thieves 105
  against 210.
- **Thermal:** peak 78.35 °C; 0 events in both parameter sets; persistence − LSTM +0.101 [0.073, 0.133] K.
- **Checkpoint V:** V1–V6; twins 61.9 %.
- **The single v1 number from section 1.**

Leave-one-attack-out is confirmed in the code: `ntl_engine.py:426` builds each fold from the five other attacks.

**Answers #1:** on v2 the detector, tested on the attack it never saw, ranks thieves at 20 times prevalence.

**Timeline for the response letter** (from git):

| Date | What happened | Where recorded |
|---|---|---|
| 27 Oct | Addendum H finds that the detector's flags follow each household's monthly shape | `cdc1c67` |
| 28 Oct | v2 proposed | `docs/Layer3_plan.md` §8; **untracked, so git cannot confirm** |
| 30 Oct | Addendum J measures 0.9999 | `5102e77` |
| 18 Nov | v2 decisions; J's method adopted as check V1 | – |
| 20 Nov | Validation bands written **before** the data model was frozen and before any v2 data existed | `1d3f821`, then `aa2d7a0` (frozen), `7131075` (Checkpoint V) |

So the artefact was suspected before v2 was designed, and the realism bands were fixed before v2 existed.

**Gaps a reviewer can raise.**
- "Dataset changed after a failure."
- Twin share 61.9 %.
- v2 fails V3 (household persistence 0.633 against 0.805) and V6.
- C1 finds half as many distinct thieves and cannot see h5/h6.

**Closing steps.**
- Quote the timeline with commit ids.
- State V3 and V6 as failed.
- State the twin rule and the 56-group bootstrap.
- Quote 105 against 210 and the h5/h6 blind spot.

### E1. Normal switching against the fault engine. Priority 1. ETA 10–12 h. Answers comment 5.

**Engine facts that decide the design** (`src/analytics/fault_engine.py`):
- `analyse` (218–265) flags a burst on any of three signals: a dip or interruption (below 90 %), a swell (above 110 %), or a
  current rise `i > ρ*·i_pre` with `i_pre > 0`.
- `merge` (312–327) accepts a detection from **any meter, DT meters included**.
- In the fault model, DT-meter current is held at its pre-fault value (`faults.py:45-46, 408-409`). The DT current path was
  therefore **never exercised in tuning**.
- When `i_pre = 0` there is no current path. A burst with a dead pre-window classifies as an **interruption** and alerts
  (`faults.py:492-508`); the feeder head is silent for it.

**Expected outcome.** The frozen engine is likely to alarm on:
- motor starts and inrush seen at DT meters;
- energising and cold-load pickup;
- any capacitor overshoot above 110 %.

That is reported first, as the primary result.

**Switching set (pre-registered).** About 300 windows drawn from a new stream `switching.events/v2`, at steps of the v2
year, built with the same 10 ms RMS format from the v2 pre-event state. Pass the cache, relay and parameters explicitly
(G1).

| Type | Model | Parameters (cite) |
|---|---|---|
| S1 DT energising inrush | Head current = load + k·I_r·e^(−t/τ), k 6–12, τ by size; the energised DT meter starts from a dead pre-window | IEEE C37.91 / IEEE Std 242 |
| S2 Motor start on a DT's LV side | 5–7 × FLC, 2–10 s, 15–75 kW | IEC 60034-12 / IEEE Std 399 |
| S3 Capacitor switching (675, 611) | Short voltage and current step; overshoot swept across 110 % | IEEE Std 1036 |
| S4 Cold-load pickup after reclose | All DT meters dead in the pre-window; load × 1.5–3, decaying | To select from the literature |
| S5 OLTC tap and block-load step | One 1.25 % tap step; current step | `src/data_source/oltc.py` |

Notes on the set:
- Ids from 1001 up, with their own label rows. `load_labels` sizes quiet windows at 150 samples; motor starts need up to
  1,000 samples, and the register map allows 6,150.
- Window times must not overlap fault events, or `match_onsets` merges them.
- Split into tune and test halves by type.

**Rules, pre-registered before the test half is opened.** Each is motivated by physics, not chosen from the data.
- **R1.** A current rise counts only at the **feeder-head** meter. An upstream HV fault lowers, not raises, DT load
  current. Caveat to state: in this model DT current is flat during faults, so R1 cannot lose a fault *here*.
- **R2.** A burst whose pre-window is dead (all phases below 5 % for 50 samples) is an **energisation**, reported as a
  restoration, not a fault.
- **R3.** A swell with no dip and no head overcurrent is reported as a power-quality event, not a fault.

**Scoring.**
1. Frozen engine on all switching windows: false alarms per type with Wilson intervals, plus the ρ separation plot (head ρ
   of switching windows against the 2.327 minimum of the no-dip faults).
2. Engine + R1–R3: on the switching test half, **and** re-scored on the fault test half and quiet windows. Detection,
   type and zone must stay 100 / 90 / 91; any change is reported.

**Gaps a reviewer can raise.** RMS envelopes, not EMT; parameters from the literature; R1 relies on a model property; no
recloser.

**Closing steps.** Cite and sweep every parameter range; report the frozen engine first; name EMT (PSCAD or ATP) and field
switching records as future work.

### E2. Why there are no hot-spot events, and what alerts do near the limit. Priority 1. ETA 6–7 h. Answers comment 2.

**Measured by the thermal audit** (in-memory bisection on the v2 reference, nothing saved; E2 reproduces it).

Under IS 1180 (main set) the first 98 °C DT-day appears only when every DT current is scaled by **f\* = 1.336**. At that
point the peak phase is at K_p 1.438. The IS 2026-7 1.5 pu limit is reached at about **1.39×** (1.5 / 1.0764).

| Set | Ambient | f\* | K_p max at f\* |
|---|---|---|---|
| main (IS 1180) | as is | 1.336 | 1.438 |
| main | +2 °C | 1.309 | 1.408 |
| table_e1 (55 K) | as is | 1.183 | 1.274 |

At the v2 peak (dt_634_1, 17 Jun 21:45): θ_a 39.65 °C, top-oil rise 22.60 K, gradient 16.10 K, K_oil 0.652, K_hs 0.801.
The peak comes from heat plus sustained load, not from the maximum K.

**What E2 reports.**
1. **Event curve against growth year.**
   - n = ⌈ln f / ln(1 + g)⌉ for three cited growth rates (CEA 20th Electric Power Survey, Delhi; low, central, high). At 5 %
     a year the first event comes in year 6; at 7 %, year 5.
   - Each year reports events at 98 / 120 / 140 °C, loss of life, and the **1.5 pu check** (it lives in
     `simulation.py:383`, not in the thermal code, so E2 must add it). Scaling stops at 1.5 pu.
   - Same curve at +2 °C.
2. **Alerts near the limit.**
   - At the largest scale below 1.5 pu, score day-ahead alerts: persistence, previous week and the residual LSTM retrained
     on the scaled data with the frozen v2 size (`frozen()` only reads the yaml).
   - The scaled **reference state** is recomputed per scenario, because `thermal_from_forecast` starts from it.
   - Precision, recall and lead time, with Wilson intervals. The event count is measured first; if it is under about 20
     DT-days, report the count only and no alert metrics.
3. **Rated-load exceedance (decision D3).** DT-days with K_hs > 1.0 pu on **unscaled** v2 (K_p max 1.076, so they exist),
   scored with the same forecasters. The threshold is the nameplate rating, not chosen from data. This is a real positive
   event set under IS 1180 with no scenario.

**Implementation.**
- `inp["k"] = inp["k"] * f` immediately after `load_inputs()`; the parquet is untouched.
- Own `OUT` folder (G2).
- The ERA5 input stays the v2 file: grid point 28.50 N 77.25 E, 4.66–46.46 °C.

**Gaps a reviewer can raise.**
- At f\* the DT is already at 1.44 pu, so a utility would have augmented it.
- Uniform scaling keeps the 2024 shape.
- Few events, so wide intervals.
- GPU training is not bit-reproducible (mean of 3 seeds, as before).

**Closing steps.**
- State the finding plainly: under IS 1180, v2's DTs reach the ageing reference only within about 4 % of the IS 2026-7
  loading limit. The absence of events is a property of the rating, not a gap in the engine.
- Cite DT overload and failure statistics.
- State the augmentation caveat.

### E3. Attack families outside Jokar h1–h6. Priority 2. ETA 8–9 h (about 3 h of it compute). Answers comments 1 and 4.

**What.** A sealed injection 4 on the v2 population, with thieves at the same 8.53 % share, uniform over four new
families:

| Family | Behaviour |
|---|---|
| N1 | Ramp: theft share grows over weeks |
| N2 | Peak clipping |
| N3 | Intermittent: a random 30–50 % of days |
| N4 | Night-only, 22:00–06:00 |

All four reduce energy.

**How (from the theft audit).**
- **New registry.** Put N1–N4 in a new registry (`src/data_source/theft_families.py`) plus a copy of `assign_theft`
  that takes the kinds. **Do not** add them to `ATTACKS` (`theft_injector.py:40`), which also drives the Jokar training
  attacks and the tests.
- **Streams.** `theft.pick/v2_inj4` and `theft.attack/v2_inj4` (`theft_reinjection.stream_names`).
- **Write.** Call `theft_reinjection.write` with the **v2** base cache and `sweep=False`, into `results/year_2024_v2_inj4`
  (labels in `sealed/`). Takes about 2 min. Then the HES archive into `results/layer3_v2/ntl_inj4` (about 24 min).
  `build_hes_archive` has fixed targets and labels any non-v2 cache "injection 3", so it needs a parameterised copy.
- **Leakage.** Add the injection 4 paths to `src/analytics/leakage.py`. Do not touch the injection 3 files: their hashes
  are pinned by `test_leakage.py:197-223`.
- **Detectors.**
  - Stage 5 Jokar trained on **all six** attacks: the `circular` fold, update variant, frozen C, γ and q from
    `config/layer3_ntl_params_v2.yaml`, in a new parts directory (`_run_chunks` resumes from old parts). One fold rather
    than seven.
  - C1: `run_phase4b.engine_scores(hh_path, out_path, …)` with the new paths (7.6 s).
- **Balances.** A new script around `ntl_engine.balance_estimates` (pure), with a freshly built `dt_ntl_lambda0` and
  ideal-meter table. Truth counts N1–N4 (`V.theft_truth` counts only h1–h4, so new scoring code is needed; `evaluate.py`
  must not be edited, G4).
- **Metrics.** Per family: AP, precision at 1 %, distinct thieves; and the balance amount error.

**Gaps a reviewer can raise.** Still synthetic and author-designed; C1 assumes a step, so it should be weak on N1 and N3;
same 56 sources.

**Closing steps.** Take each family from a published description, with a citation; report every family; stress that the
balance estimate does not depend on the attack form.

### E4. C1 on real SGCC labels. Priority 3, optional. ETA 4–5 h. Answers comment 4.

**Input.** `data/fallback/SGCC_theft_detecton_data/data set.csv`, present locally: 42,372 consumers, 25.6 % missing
values, 5 rows all missing, a maximum of 800,003 kWh.

**Split.** The Zheng split: `zheng_cnn.random_split`, seed 20261030, 20 % test, 8,474 test rows.

**Pipeline.**
- Load with `sgcc.load_matrix` (raw kWh). Not `zheng_preprocess`: its rescaling to [0, 1] breaks C1's 0.1 kWh floor.
- Peer groups: random groups from a new stream.
- Score with `c1_scores(..., exclude=None)` and compare against `V.sgcc_full_flags`.
- Never use the v1 pools.

**Gaps.** Chinese data, daily resolution, labels of unknown quality, random peers; Stage 5 cannot run (it needs 96 values
a day).

**Closing step.** Present it as a real-label sanity check, not validation.

### E5. Measurement non-idealities. Priority 2. ETA 5–6 h. Narrows comment 3.

**Faults.** Perturb the full-precision records (`results/faults_2024_v2/event_records.npz`) of the test half, rebuild
documents into `results/revision/e5/`, and score with the frozen v2 parameters. The sweep covers:
- Gaussian RMS noise from 0.1 to 2 %;
- gain drift up to the class limit;
- 1–3 DT bursts missing, and the feeder-head burst missing (which changes the type);
- inter-meter timestamp jitter of 0–50 ms. This is critical: the coincidence window is 1 sample (10 ms).

Notes:
- Noise inside the 50-sample pre-window moves ρ's denominator.
- The stored validated documents are already quantised.
- `offline_pipeline.py:98-103` raises on a rejected document.

**Balances.** Gain drift over the year (within class) and 1–10 % missing DT-days, through `balance_estimates` into a new
folder.

**Reporting.** Breakpoints, not single values.

**Gaps.** The noise models are assumed. **Closing steps.** Take levels from IS 14697 / IS 16444 and keep comment 3 as a
limitation.

### E6a. Feeder and relay perturbations. Priority 3. ETA 6–8 h. Answers comment 6, in part.

**What.** Re-simulate the 100 test-half faults and 100 quiet windows through the `build_event_records` path (pre-fault from
the v2 cache, which produced the stored bursts; do not mix with `run_faults`' population path). Score with frozen v2
parameters.

Variants:
- line lengths × 0.5 and × 2;
- source short-circuit level ± 50 %;
- pre-fault load × 0.5 and × 1.3;
- TMS 0.05 and 0.2;
- **relay pickup re-derived from the v2 peak:** Is 212.73 A, EF 53.18 A. This doubles as the check for D1.

Each variant rebuilds its own network and sequence network per step. Compute is a few minutes per variant.

**Pitfall.** `run_faults`' asserts (remote margin 1.5, pickup above the maximum load) can stop a variant. Record that as a
result; do not relax it.

**Gaps.** Perturbations of one tree are not a second topology. **Closing steps.** Call it a sensitivity analysis; name the
IEEE 123-node feeder as next.

### Dropped or not feasible by 31 Dec (stated plainly)

- **Hardware or field validation.** Not possible. The paper says so and cites what exists:
  - real eMARC, SGCC and ERA5 inputs;
  - the software-in-the-loop week (15,456 readings, 276 bursts, 173,546 consumer messages, all accounted for, none
    rejected);
  - E5.
- **E6b, a second weather year.** Dropped. The v2 loads were generated from 2024 temperature (r = 0.561), so swapping the
  ambient breaks that coupling. `scripts/download_era5.py` is fixed to 2024 and overwrites the v2 ambient files. 2024 has
  35,136 steps against 35,040 for other years, and `read_ambient` and `load_inputs` reject a mismatch.
- **A second topology** (IEEE 123-node: about 2–3 days) **and a second load year** (the generator is tied to the 2024
  calendar and holidays).

---

## 5. Corrections to carry into the paper (checked against the files)

| Topic | Correct wording | Source |
|---|---|---|
| ρ margin | "smallest feeder-head ρ among no-dip faults 2.327 against ρ\* 2.00" (margin 0.327, fault 152). 2.327 is not the margin. | `F2` `addendum_g.rho_margin.min_head_rho_no_dip_faults` |
| v1 shape artefact | 0.99989 against **0.5102**, same addendum J method. Do not pair it with 0.512, which is the Checkpoint V V1 band statistic. | v1 `results/layer3/ntl_inj2/summary.json` (the key exists in both files) |
| ERA5 point | Grid point **28.50 N 77.25 E** (12 km from the 28.6 N 77.2 E target), 4.66–46.46 °C. The v1 paper was right; the final report's "28.6 N 77.2 E" is the target. | `data/era5/era5_meta.json` |
| Relay text | "1.2 × highest feeder-head load current of the year" is **false for v2**: 218.3 A was the v1 year's peak. The v2 peak is 177.28 A, so Is = 1.478 × the v2 peak. Rewrite according to D1. | `config/relay.yaml`; `results/faults_2024_v2/summary.json` |
| Precision at 1 % | Stage 5 on the development draw and C1 on injection 3 are both 0.29938. The injection 3 baseline is 0.3017. Keep them apart. | `N2`, `P4` |
| Detector variant | AP 0.254 is the **monthly-update** variant (static 0.215) | `N2` `jokar.update…` |
| Max DT loading | 1.081 pu (true, dt_634_1) is in `checkpoint_v.json`, not in the thermal file. Metered K_p max is 1.0764. | `CV` `dt_peak_loading_vs_v1` |

---

## 6. Branches and worktrees

**Yes, the experiments can run on separate branches.** One `git worktree` per experiment, branched from `main` at 2ce6844
(the only worktree today):

| Branch | Experiment | Writes to |
|---|---|---|
| `revision/e0-numbers` | E0 | `results/revision/e0/` |
| `revision/e1-switching` | E1 | `results/revision/e1/` |
| `revision/e2-thermal` | E2 | `results/revision/e2/` |
| `revision/e3-families` | E3, E4 | `results/year_2024_v2_inj4/`, `results/layer3_v2/ntl_inj4/`, `results/revision/e3/`, `e4/` |
| `revision/e5-noise` | E5 | `results/revision/e5/` |
| `revision/e6-perturb` | E6a | `results/revision/e6/` |

**Inputs.** A worktree has none of the git-ignored data.
- **Junction** the large inputs that are never written: `data/` (521 MB), `results/year_2024_v2/` (624 MB),
  `results/faults_2024_v2/`.
- **Copy, don't junction,** the ignored files needed from `results/layer3_v2/`: `source_groups_v2.parquet`,
  `lambda_true_*`, `ltech_*`, `reference_main.npz`, `fault/batch/bursts.jsonl.gz`. That folder is partly tracked, and a
  copy isolates writes.
- G3 hash-checks the junctioned folders.

**Merge.** Each branch runs the full suite and G3 before merging into `revision/integration`.

**What parallel work buys.** Development speed, not compute. The machine has 8 cores and one GPU. E3's Jokar fit (CPU,
hours) and E2's LSTM retrains (GPU) can overlap; E1, E5 and E6a are light.

**Versioning.** `docs/` is git-ignored, so this plan is untracked. Move it to `results/final/revision/`, which is tracked,
if it should be versioned (decision D5).

---

## 7. Schedule (27–31 Dec)

| When | Work |
|---|---|
| Sat 27, evening | G3 guard and worktrees; E0; E1 and E2 code started |
| Sun 28 | E1 set and pre-registration, run, R1–R3 test; E2 run and scoring; E3 registry, injection, HES; **E3 Jokar overnight** |
| Mon 29 | E3 scoring; E5; E6a; E4 only if everything else is done. **Experiments frozen at end of day.** |
| Tue 30 | Authors write the revision and response letter (no AI-generated text); Claude supplies tables, figures and numbers only |
| Wed 31 | Page-limit cuts, PDF eXpress, similarity check, upload; half a day of buffer |

Order if time runs short: **E0, E1, E2** → **E3, E5** → **E6a, E4**.

---

## 8. Decisions for you

- **D1. Relay.**
  - (a) Keep the frozen relay; state it honestly as a protection setting from the original load study, 1.48 × the v2 peak;
    E6a shows whether re-deriving it from v2 changes anything. **Recommended:** the relay sets only clearing time and burst
    length, not ρ or the zone rule.
  - (b) Re-derive the relay from v2 and re-run the primary v2 fault results. This is a second opening of the test half, and
    every pinned fault number would need re-checking.
- **D2. v1 replication sentence** for comment 6 (fault zone and balances). Default: leave it out.
- **D3. Rated-load exceedance** as E2's second event set. Recommended: yes.
- **D4. R1–R3** as E1's pre-registered rules. Recommended: yes, frozen before the test half.
- **D5. Plan location:** keep it in `docs/` (untracked) or move it to `results/final/revision/`.

---

## Appendix: v1 leftovers in code (none changes a paper number)

| Where | What | Paper impact |
|---|---|---|
| `scripts/run_live.py:84`, `src/dashboard/trigger.py:69` | Load `config/layer3_params.yaml` (ρ\* 1.7) | None (dashboard and demo only) |
| `scripts/layer3_interval_addenda.py:320` | `V.load_labels()` with no path reads v1 `fault_events.parquet` for the v2 zone addendum | None: the event sets are identical row for row. Latent. |
| `src/dashboard/detail.py:238` | v1 burst records | None |
| Every `--dataset` default | `v1` | None today; a trap for new scripts (G1) |
| `config/relay.yaml` | v1-derived pickup used in v2 | Text only (section 5), and D1 |

Recommended after the deadline: one small change that makes `v2` the default everywhere and passes explicit paths in the
three places above.
