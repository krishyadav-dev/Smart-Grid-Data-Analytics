# E1: normal switching against the frozen v2 fault engine (technical report for the authors)

Reviewer comment 5: "No demonstrated fault threshold robustness against normal load switching".
Plan: `results/final/revision/paper_revision_plan.md` §4 E1. Branch `revision/e1-switching`. Dataset v2 only.
Everything here is **after review**. Design, set, rules and scoring code were committed before any scoring
(tag `revision-e1-cp1`, commit `b2474ad`; `results/revision/e1/preregistration.md`).

**Correction after review (read §0 first).** The cp1 model code for capacitor energising (S3 'on') did not implement
the pre-registered design text: it mixed per-unit and ampere head currents. The code was corrected (commit `cac711d`),
the switching set was rebuilt, and the switching windows were scored a second time (tag `revision-e1-cp-repair`). All
numbers below are the corrected run. S3 numbers and every total that contains S3 are **after results, correction**;
the cp2 values are kept in `results/revision/e1/cp2_before_s3_fix/` and compared in §0.

Short names used below: `SC` = `results/revision/e1/scores.json`, `DS` = `results/revision/e1/descriptive.json`
(after results, descriptive), `F2` = `results/layer3_v2/fault/summary.json`. Proportions carry Wilson 95 % intervals
(`evaluate.wilson`). This is a technical record, not paper text.

---

## 0. Repair after review (S3 units correction; after results, correction)

**What was wrong.** In `src/revision/switching.py` (`build_window`, S3 'on', first post-switching sample) the cp1 code
computed the feeder-head current as `np.abs(F.A @ ih0) + k * i_cap`, where `ih0` is the head current **in per unit**
and `k * i_cap` is the capacitor inrush **in A**. The pre-registered design text (`design.json` S3; table in §1:
|I_head| + k_cap·I_cap,rated, A per phase) was not changed; only the code did not follow it. The result: the first
post-switching head sample carried the inrush term plus a fraction of an ampere instead of the head load current plus
the inrush term. In 7 of the 31 energising windows (1134, 1138, 1142, 1143, 1150, 1152, 1178) the first sample was
even below the head load current, which is not physical (`results/revision/e1/s3_fix_check.json`
`s3_on_head_first_sample`: `first_sample_old_a` below `next_sample_a`; counted after results, descriptive).
The bug was found by an independent review of cp2, not by the scoring.

**What was done.**
1. Code corrected to the design text (commit `cac711d`, tag `revision-e1-cp-repair-pre`): both terms in A. A unit test
   (`test_s3_energising_head_current_in_amperes`, both capacitors) checks first sample = |I_head| + k_cap·I_cap,rated
   per phase in A; it fails on the cp1 code. The cp2 outputs were copied unchanged to `cp2_before_s3_fix/`.
2. The set was rebuilt with `scripts/revision_e1.py build` through the heavy-job queue (2026-12-28 05:47–05:49;
   `build_info.json`: 300 windows, 4,200 records, 4,200 documents). An earlier rebuild job (queued 01:25, started
   02:04) was killed before it wrote anything; its outputs were not used.
3. `scripts/revision_e1_s3check.py` compared the rebuild with the cp2 build record by record and document by document
   (`s3_fix_check.json`, `pass` = true): the only change is the head current of the first post-switching sample of the
   31 S3 'on' windows (`records_changed_outside_s3_on_head_first_sample` = [],
   `documents_changed_outside_s3_on_head_current` = [], `s3_on_head_documents_changed` = 31). The first-sample head
   current rose by 34.2–106.0 A per window (mean over phases; same file, `first_sample_new_a` − `first_sample_old_a`).
4. `scripts/revision_e1.py score --again --correction "..."` re-scored the switching windows **and** re-ran the fault
   test half (the scoring command does both). The switching test half was therefore scored twice because of this bug
   (three runs in total, counting the crashed first attempt of cp2: `scored.json` keeps all three, the correction text
   and the commit of each run). No rule, threshold, parameter, window, metric or scoring code changed between the
   second and third run (`git diff a991038 cf753af -- src/revision/fault_rules.py scripts/revision_e1.py` shows only
   the `--correction` flag); the only model change is the S3 line above.
5. `plot`, `revision_e1_describe.py` and `--headline` were re-run; `revision_e1_s3check.py --compare` wrote
   `s3_fix_comparison.json` (every headline item and every per-window alarm and ρ, cp2 against corrected).

**What changed** (`results/revision/e1/s3_fix_comparison.json`; `windows_changed_outside_S3` = []):

| Item (key in `SC`) | cp2 (bug) | Corrected (of record) |
|---|---|---|
| Frozen engine, all types (`switching.frozen_engine.false_alarm_windows_all`) | 194/300 [0.591, 0.699] | **198/300 [0.605, 0.711]** |
| Frozen engine, S3 (`switching.frozen_engine.per_type.S3_capacitor`) | 25/60 [0.301, 0.543] | **29/60 [0.362, 0.607]** |
| Frozen engine, S3 energising (`...per_type_sub.S3_capacitor/Cap_611_on`, `.../Cap_675_on`) | 25/31 (12/17, 13/14) | **29/31 (15/17, 14/14)** |
| Engine + R1–R3, test half, all (`switching.rules.R1_R3.test.false_alarm_windows`) | 42/150 [0.214, 0.357] | **46/150 [0.238, 0.385]** |
| Engine + R1–R3, test half, S3 (`switching.rules.R1_R3.test.per_type.S3_capacitor`) | 9/30 [0.167, 0.479] | **13/30 [0.274, 0.608]** |
| Engine + R1–R3 with R2e, test half, all (`switching.rules.R1_R3_R2e.test.false_alarm_windows`) | 12/150 [0.046, 0.135] | **16/150 [0.067, 0.166]** |
| Head ρ max, S3 (`switching.rho_separation.per_type.S3_capacitor.head_rho_max`) | 9.99 | **11.26** |
| S3 windows with head ρ > 2.0 / ≥ 2.327 (`...S3_capacitor.head_rho_above_rho_star`, `head_rho_at_or_above_2327`) | 15 / 15 | **25 / 20** |
| Tune half, R1–R3 / R2e (`switching.rules.R1_R3.tune`, `...R1_R3_R2e.tune`) | 37/150 / 7/150 | **43/150 / 13/150** |

Per window: the frozen alarm changed in 4 windows (1128, 1133, 1149, 1168, all tune half, all no alarm → alarm); the
R1–R3 alarm in 10 (test half: 1145, 1160, 1167, 1178; tune half: 1128, 1133, 1149, 1163, 1168, 1171), all no alarm →
alarm; no alarm disappeared. The frozen engine on the S3 test half stays 15/30. The fault test half is unchanged
(100 / 90 / 91, 0 quiet alarms; `faults_test_half.frozen_rerun_equals_reference` = true): its documents are the
stored v2 fault documents and do not depend on the switching model. The cp2 reading "for Cap_611 the head rise needs
k_cap ≥ 14.0, and some windows up to 19.8 still do not rise" was an artefact of the bug and is withdrawn (window 1133:
k_cap 19.845, head ρ 1.22 at cp2, 2.20 corrected; `switching_windows_scored.csv` and `cp2_before_s3_fix/`).

Every S3 change goes in the same direction: the bug made capacitor energising look **less** harmful to the engine.

---

## 1. What was done

1. **Switching set** (`results/revision/e1/switching_events.csv`, `design.json`): 300 windows, ids 1001–1300, drawn from
   the stream `switching.events/v2` (`config.rng`, master seed 42), 60 per type, split 30 tune / 30 test per type.
   Times are 15-min steps of 2024 plus a uniform offset, with no overlap (60 s guard) with the 400 fault / quiet windows
   of `results/faults_2024_v2/fault_events.parquet` or with each other.
2. **Bursts** (`src/revision/switching.py`): the same 10 ms RMS record as the fault events, 0.5 s pre-trigger, written
   by all 14 physical meters (head m10 and 13 DT meters) for every window. Pre-event state = the v2 cache step
   (`results/year_2024_v2`, passed explicitly). Switching currents act on the network by superposition on that step's
   sequence impedance matrices (the fault engine's own method); capacitor switching and the tap step by a full
   `runpp_3ph`. The records went through the Layer 1/2 code paths without the broker (`offline_pipeline.run_stream`):
   4,200 records, 4,200 validated documents, none rejected (`results/revision/e1/build_info.json`).
3. **Scoring** (`scripts/revision_e1.py score`): the frozen engine with `config/layer3_params_v2.yaml` (ρ\* 2.0, asserted)
   and `config/relay.yaml`; then the engine with rules R1–R3 (`src/revision/fault_rules.py`, a wrapper; `fault_engine.py`
   unchanged) on the switching windows and on `faults_test` + `quiet_test` (stored v2 documents
   `results/layer3_v2/fault/batch/bursts.jsonl.gz`, v2 labels).

### Switching types (all ranges and sources in `design.json`; citations in `references.md`)

| Type | Model | Parameters (drawn uniformly per window) | Source |
|---|---|---|---|
| S1 DT energising inrush (60) | One DT energised from 11 kV; its meter dead in the pre-window; inrush drawn at the DT's 11 kV bus, purely reactive, balanced; RMS envelope I(t) = s·25·I_r·e^(−(t−0.01)/τ), τ = 0.09 / ln(25/k01) | k01 8–12; s 0.25–1.0; DT uniform over 13 | 25× FLA at 0.01 s and 8–12× at 0.1 s: Mersen WP-AFN6 p. 3 (citing IEEE Buff Book 10.8.3.3); implied τ 0.079–0.123 s, NPAG §16.3 p. 275 gives 0.1 s (100 kVA) to 1.0 s; s [our choice] |
| S2 motor start on a DT's LV side (60) | Constant starting current for the run-up time, then running current | 15–75 kW; DOL or star-delta (½ each); k 4–8 × FLC (star-delta k/3); start pf 0.2–0.5; run-up 2–10 s | k and constant current: NPAG §19.4 p. 353; star-delta 1/3: same; kW, pf, run-up, η·cosφ 0.8, running pf 0.85: [our choice] |
| S3 capacitor switching (60) | Cap_675 (0.6 Mvar) or Cap_611 (0.1 Mvar), on or off, full power flow both states; on energising the first 10 ms sample carries a voltage overshoot (1+o) at all meters and head current \|I\| + k_cap·I_cap,rated | o 0–0.2; k_cap 1–20 | ≤ 2 pu instantaneous: EPRI 1017221 p. 1; ~20× peak inrush: NPAG §18.11.3 p. 343; mapping to one RMS sample: [our choice] |
| S4 cold-load pickup (60) | Feeder re-energised: all DT meters dead before; head shows the no-load bus voltage and 0 A; all DT loads pick up at m × cache load, constant for the 60 s record | m 1.28–3.50 | Bu et al. 2019 (arXiv 1810.05734v2) Table II, 19 real outages; constant over 60 s [our choice] |
| S5 OLTC tap step (30) and block-load step (30) | Tap ±1 step (1.25 %), full power flow; one LV circuit re-energised: DT current (1−sh)I → (1−sh+sh·m)I | sh = 1 / circuits of the DT (`config/lv_devices_v2.csv`); m as S4 | GETCO R13 data sheet A1 item 12 p. 28; equal shares [our choice] |

Superposition check (unit test `test_dt_currents_and_superposition_match_power_flow`, 2024-06-17 21:45, 50 kW + 30 kvar
per phase at dt_652_1): DT-meter currents equal `res_trafo_3ph` (rtol 1e-6); LV voltage within 2.5 V of the full power
flow (measured during development: 1.9 V on 250 V; head current within 1.4 A).

### Rules (pre-registered; `src/revision/fault_rules.py`)

- **R1.** Current rise counts only at the feeder-head meter.
- **R2 (primary, burst level, as the plan states).** A burst whose 50 pre-trigger samples are all below 5 % of V_ref on
  every phase is an energisation (restoration), not a fault detection.
- **R2e (secondary, pre-registered).** Every merged event that contains such a burst is a restoration event.
- **R3.** A merged event with no IS 17036 dip/interruption at any member and no head current rise is a power-quality
  event.

---

## 2. Results

### 2.1 Frozen engine on all 300 switching windows (primary)

| Type | Windows with a false alarm | Source (`SC`) |
|---|---|---|
| **All** | **198/300 [0.605, 0.711]** | `switching.frozen_engine.false_alarm_windows_all` |
| S1 inrush | 60/60 [0.940, 1.000] | `switching.frozen_engine.per_type.S1_inrush` |
| S2 motor start | 47/60 [0.664, 0.869] (DOL 28/30, star-delta 19/30) | `...per_type.S2_motor`; `...per_type_sub` |
| S3 capacitor | 29/60 [0.362, 0.607] (energising 29/31: Cap_611 15/17, Cap_675 14/14; de-energising 0/29) | `...per_type.S3_capacitor`; `...per_type_sub` |
| S4 cold-load pickup | 60/60 [0.940, 1.000] | `...per_type.S4_cold_load` |
| S5 tap / block step | 2/60 [0.009, 0.114] (tap 0/30, block 2/30) | `...per_type.S5_step`; `...per_type_sub` |

Each alarmed window gave exactly one engine event (`switching.frozen_engine.events_per_window_max` = 1); no engine event
fell outside a window (`events_outside_any_window` = 0). Predicted types: 83 3PH, 1 SLG, 1 LL, 113 undetermined (no
head detection) (`predicted_type_counts`).

**What raised the alarms** (`switching.frozen_engine.signals`):
- S1: head current rise in 60/60 windows, DT IS 17036 detection in 60/60 (the energised DT's dead pre-window is
  classified as an interruption; other DTs dip with the inrush). DT voltage minimum 37.8–93.9 % of V_ref, head minimum
  74.5–98.6 % (`DS` `S1.dt_u_min_pct_range`, `S1.head_u_min_pct_range`).
- S2: DT current rise at the motor's DT in 47/60; DT IS 17036 dip in 4/60; head never.
- S3: head current rise in 25/60, swell at some meter in 18/60, no dip anywhere (all in energising windows).
- S4: every DT meter (dead pre-window → interruption) in 60/60; the head never detects (pre-window current 0 A, so ρ is
  undefined; head voltage minimum 97.2–102.2 %, `DS` `S4.head_u_min_pct_range`).
- S5: DT current rise in the 2 block-step windows (dt_611_1 and dt_645_1, share 0.25, m 3.09 and 3.33, DT ρ 2.03 and
  2.11; `DS` `S5.block_alarm_windows`).

### 2.2 ρ separation (primary)

Smallest head ρ of the no-dip v2 test faults: **2.327** (`F2` `addendum_g.rho_margin.min_head_rho_no_dip_faults`);
the 11 no-dip faults span 2.327–5.657 (`F2` `addendum_g.rho_margin.head_rho_no_dip_faults`). Figure:
`results/revision/e1/rho_separation.svg` (data: `switching_windows_scored.csv`, column `head_rho`).

| Type | Head ρ max | Windows with head ρ > ρ\* 2.0 | Windows with head ρ ≥ 2.327 | Max DT ρ | Source (`SC` `switching.rho_separation.per_type.<type>`) |
|---|---|---|---|---|---|
| S1 inrush | 17.84 (median 6.05; min 2.20, `DS` `S1.head_rho_min`) | 60/60 | 59/60 | 1.00 | `head_rho_max`, `head_rho_p50`, `head_rho_above_rho_star`, `head_rho_at_or_above_2327`, `dt_rho_max` |
| S2 motor | 1.40 | 0/60 | 0/60 | 26.81 (47 windows > 2.0) | same keys; `dt_rho_above_rho_star_windows` |
| S3 capacitor | 11.26 (energising: Cap_675 2.47–11.26, Cap_611 1.22–4.65; de-energising ≤ 1.21) | 25/60 | 20/60 | 1.03 | same keys; ranges by sub-type from `switching_windows_scored.csv` (after results, descriptive) |
| S4 cold load | undefined in 60/60 (i_pre = 0) | – | – | undefined (dead pre-window) | `head_rho_n_undefined_i_pre_0` |
| S5 step | 1.08 | 0/60 | 0/60 | 2.11 (2 windows > 2.0) | same keys |

**Reading.** At the feeder head, motor starts, tap steps and block steps stay far below ρ\* (≤ 1.40). Inrush overlaps the
no-dip fault range completely (2.20–17.84 against 2.327–5.657), and capacitor energising does when the first-sample
inrush is large relative to the pre-event head load: for Cap_675 (0.6 Mvar) every energising window gave a head rise
(smallest k_cap 2.91); for Cap_611 (0.1 Mvar) 11 of 17 did, from k_cap 6.62 upwards, while some windows up to k_cap
10.84 did not, depending on the pre-event load (`DS` `S3.energising.<cap>.smallest_k_cap_with_head_rise`,
`largest_k_cap_without_head_rise`, `head_current_rise`). ρ alone cannot separate inrush from a no-dip fault at the
head. At the DT meters, motor starts reach ρ 26.8, which is why R1 exists.

### 2.3 Engine + R1–R3 on the switching test half (primary)

| Type | Frozen engine, test half | Engine + R1–R3, test half | Engine + R1–R3 with R2e (secondary) | Source (`SC`) |
|---|---|---|---|---|
| **All** | 98/150 (sum of the rows) | **46/150 [0.238, 0.385]** | **16/150 [0.067, 0.166]** | `switching.rules.R1_R3.test.false_alarm_windows`; `switching.rules.R1_R3_R2e.test.false_alarm_windows` |
| S1 inrush | 30/30 | 30/30 [0.886, 1.000] | 0/30 [0.000, 0.114] | `...test.per_type.S1_inrush` |
| S2 motor | 22/30 | 3/30 [0.035, 0.256] | 3/30 | `...test.per_type.S2_motor` |
| S3 capacitor | 15/30 | 13/30 [0.274, 0.608] (Cap_675_on 8/8, Cap_611_on 5/7) | 13/30 | `...test.per_type.S3_capacitor`; `...test.per_type_sub` |
| S4 cold load | 30/30 | 0/30 [0.000, 0.114] | 0/30 | `...test.per_type.S4_cold_load` |
| S5 step | 1/30 | 0/30 [0.000, 0.114] | 0/30 | `...test.per_type.S5_step` |

Frozen engine test-half counts: `SC` `switching.frozen_engine.per_type_half.<type>/test`. Tune half, same rules
(reported, nothing chosen on it): R1–R3 43/150, R2e 13/150 (`switching.rules.R1_R3.tune`, `...R1_R3_R2e.tune`).
Two test-half windows became power-quality events under R3 (`switching.rules.R1_R3.test.pq_event_windows`; 6 at cp2,
`cp2_before_s3_fix/scores.json`, same key).

**What remains under R1–R3** (all halves; `DS` `rules_residual_events`, `S2.rules_alarms_all_halves`):
- S1: all 60 windows, every residual event includes the head (38 by current rise only, the rest with a head dip);
  types 59 3PH, 1 LL. R2 at burst level removes only the energised DT's own burst; the head rise and the other DTs'
  dips remain. R2e removes them because the dead burst joins the same event.
- S2: 4 windows (3 test, 1 tune): IS 17036 dips at the motor's own DT (84.5–89.8 % of V_ref) for DOL starts of 44–73 kW
  at k 6.0–7.9 on dt_692_1, dt_645_1 and dt_652_1 (250, 250 and 160 kVA). No head detection; type undetermined. These
  are real voltage dips by the IS 17036 definition.
- S3: 25 windows (13 test, 12 tune), all capacitor energising with a head current rise (types 24 3PH, 1 SLG); 11 by
  head current rise only (`DS` `rules_residual_events.S3_capacitor`).

### 2.4 Engine + R1–R3 on the fault test half and quiet windows (primary)

| Metric | Frozen (`F2`) | Frozen, re-run here | Engine + R1–R3 | Engine + R1–R3 (R2e) | Source (`SC` `faults_test_half.<variant>`) |
|---|---|---|---|---|---|
| Detection | 100/100 | 100/100 | **100/100 [0.963, 1.000]** | 100/100 | `recall` |
| Type, 4 classes | 90/100 | 90/100 | **90/100 [0.826, 0.945]** | 90/100 | `type_4class` |
| Zone | 91/100 | 91/100 | **91/100 [0.838, 0.952]** | 91/100 | `zone` |
| Quiet windows with an alarm | 0/100 | 0/100 | 0/100 [0.000, 0.037] | 0/100 | `quiet_windows_with_alarm` |
| No-dip faults detected | 11/11 | 11/11 | 11/11 | 11/11 | `no_dip.detected` |
| Faults with more than one alert | 0 | 0 | 0 | 0 | `faults_with_more_than_one_alert` |

No fault lost, no type or zone changed, no fault turned into a power-quality or restoration event
(`faults_test_half.R1_R3.changes_vs_frozen`, same for `R1_R3_R2e`). The re-run of the frozen engine on the same 2,800
documents reproduces `F2` exactly (`faults_test_half.frozen_rerun_equals_reference` = true).

### 2.5 Headline numbers

`results/revision/e1/results.json` lists the headline numbers, each with its `SC` key.

---

## 3. Negative and limiting results (plainly)

1. **The frozen engine alarms on normal switching.** 198/300 windows. Transformer energising and cold-load pickup alarm
   in every window; motor starts in 78 %; capacitor energising in 29 of 31 energising windows.
2. **R1–R3 do not fix transformer energising.** With the primary (burst-level) R2, inrush still alarms in 30/30 test
   windows, through the head current rise (ρ up to 17.8, inside and above the no-dip fault range) and the dips at the
   other DTs. Only the secondary R2e removes them, and R2e would also suppress a genuine switch-onto-fault (a fault during
   energisation), which this event set does not contain.
3. **Capacitor energising stays a false alarm** whenever the first-sample head current exceeds ρ\* = 2.0 times its
   pre-event value: 13/30 test windows under R1–R3 (every Cap_675 energising window, 8/8). R3 removes only
   swell-only events. At cp2 this was 9/30; the bug had hidden four of them (§0).
4. **Motor starts on small DTs produce real IS 17036 dips** (3/30 test windows under R1–R3); no ρ or rule here separates
   them from a fault dip seen at one DT meter.
5. **The rules cannot lose a fault in this data set by construction:** DT current is flat during faults (R1), no fault
   burst has a dead pre-window (R2/R2e), and every no-dip fault has a head current rise (R3). The 100/90/91 result shows
   the rules are harmless here, not that they are safe on real faults.
6. **ρ is not a discriminator against inrush.** Transformer protection restrains on the second harmonic of the inrush
   current ("In practice, only the second harmonic is used"; "Normal fault currents do not contain second or other even
   harmonics", NPAG §16.9.2, PDF p. 280). The 10 ms RMS record carries no harmonic content, so the engine cannot use it.
   NPAG §16.9.1 (same page) also notes that a time-delay restraint delays operation for a fault at switch-on, the same
   trade-off R2e makes.

## 4. Limitations of the model (stated)

- RMS envelopes, not EMT (no PSCAD/ATP): the inrush, the capacitor transient and the motor start are represented by
  their 10 ms RMS values. The inrush RMS is treated as fundamental-frequency current drawn through the network, which
  overstates the voltage dip it causes at other meters (inrush is offset and rich in harmonics). The capacitor transient
  is mapped onto one RMS sample by an assumed rule ([our choice]).
- The inrush envelope uses fuse-withstand design points (25× at 0.01 s, 8–12× at 0.1 s), scaled by s 0.25–1.0 ([our
  choice]); real inrush depends on residual flux and point on wave. The inrush is balanced across phases.
- Motor start: constant current and power factor during run-up (NPAG practice), no voltage dependence; LV motor size,
  start pf, run-up time and η·cosφ are [our choice]. Utilities may forbid DOL starts of these sizes on public LV
  networks (ABB guide p. 11), so the DOL half of S2 is a severe case.
- Superposition keeps loads out of the ΔV network (constant current), as in the fault model; other DTs keep their
  pre-event current.
- Every physical meter writes a record for every window (no meter trigger model); this exposes the engine to every
  burst and is conservative for false alarms.
- Cold-load pickup: no DT inrush superposed at reclose, ratio constant over 60 s, no recloser modelled (as in the
  fault model).
- One network, one year, one set of pre-event states (v2); 60 windows per type, so intervals are wide.
- Source quality: IEEE C37.91, IEEE 242, IEEE 399, IEC 60034-12 and IEEE 1036 were not read (not freely available);
  the Buff Book values enter only through the Mersen white paper.

## 5. Deviations from the plan

| Plan | Done | Why | Before / after results |
|---|---|---|---|
| S1 "k 6–12, τ by size" (IEEE C37.91 / Std 242) | Two-point envelope 25× at 0.01 s and 8–12× at 0.1 s with severity s 0.25–1.0 | The cited IEEE standards were not available; the Mersen paper states the Buff Book points; the implied τ matches NPAG's small-unit value | Before cp1, but after the smoke outputs had been seen (see the smoke row) |
| S2 "5–7 × FLC" (IEC 60034-12 / IEEE 399) | 4–8 × FLC (DOL), star-delta at 1/3 | NPAG §19.4 p. 353 is the source in the library; IEC 60034-12 not available | Before |
| S4 "load × 1.5–3, decaying" | m 1.28–3.50, constant over 60 s | Bu et al. 2019 Table II range; decay is over hours | Before |
| ~300 windows | Exactly 300 (60 per type; S5 30 tap + 30 block) | – | Before |
| R2 | Burst level as written (primary); event-level R2e added as a pre-registered secondary | The burst-level reading leaves the head and other DTs of an energising event untouched | Before cp1, but after the smoke outputs had been seen (see the smoke row) |
| – | Smoke check before cp1 ran the frozen engine and R1–R3 on 10 smoke windows (stream `switching.smoke/v2`, ids 9001–9010, not part of the set) and printed engine events, rule faults, power-quality events and restorations (`scripts/revision_e1.py` `cmd_smoke`) | Pipeline debugging. The S1 envelope and R2e were decided after these outputs were seen, so they may have been influenced by them. R2 at burst level stays primary; R2e is reported as secondary only. The paper should state this | Before cp1; disclosed after review (`preregistration.md`, addendum item 1) |
| S3 model as pre-registered (\|I_head\| + k_cap·I_cap,rated, A) | cp1 code mixed per unit and A; corrected, set rebuilt, switching windows scored a second time (§0) | Bug in the frozen model code found by the review of cp2; the design text was not changed | **After results, correction** (tag `revision-e1-cp-repair`) |
| ρ separation "plot" | SVG written by a separate `plot` subcommand | matplotlib is not installed; the first scoring run crashed at the figure step before writing or printing any result; the figure code was moved out, committed (`E1 scoring: move the rho figure...`), and `score --again` was run. No metric, rule, parameter or window changed; `scored.json` keeps every attempt | After the first (crashed, unread) run; before any result was seen |
| – | `descriptive.json` (breakpoints, residual-event breakdown), regenerated after the correction; cp2 version in `cp2_before_s3_fix/` | Explains where alarms begin | **After results, descriptive** |

## 6. Tests and checks

- New tests: `tests/revision/test_e1_switching.py`, 11 passed at the repair commit (9 at cp1/cp2: rules on synthetic
  bursts; superposition against power flow; physics directions of S1, S2, S4, S5; reproducible, disjoint draw; plus
  `test_s3_energising_head_current_in_amperes` for both capacitors, added with the S3 correction, which fails on the
  cp1 code).
- Fault-related G6 pinning tests run on this branch before cp1: `test_fault_engine`, `test_stage5_fault`,
  `test_stage5_intervals`, `test_leakage`, `test_live_alerts`, `tests/dashboard/test_results_v2`: 116 passed, 5 skipped,
  1 failed (`test_injection3_is_sealed_and_unchanged`): the injection-3 cache `results/year_2024_v2_inj3` is not present
  in this worktree (E1 does not use it). It should pass in the main checkout. No full suite (the integration step runs it).
  The S3 correction touched only `src/revision/switching.py` (no frozen engine file; guard PASS). A re-run of the same
  pinning tests after the correction was queued but did not start within about 55 min (another experiment's long job
  held the heavy queue) and was cancelled at hand-over, so the pinning tests were **not** re-run after the correction.
  They must be confirmed in the integration full-suite run, together with `test_injection3_is_sealed_and_unchanged`.
- `scripts/revision_guard.py check`: PASS before each commit.

## 7. Files

| File | Content |
|---|---|
| `switching_events.csv`, `design.json`, `preregistration.md`, `references.md` | Frozen design (cp1) |
| `scores.json` | All scored numbers |
| `results.json` | Headline numbers with keys |
| `descriptive.json` | After results, descriptive breakdown |
| `switching_windows_scored.csv` | One row per window: labels, alarms (frozen, R1–R3, R2e), head ρ, max DT ρ, minimum voltages |
| `rho_separation.svg` | ρ separation figure |
| `build_info.json`, `scored.json` | Build counts; scoring-run marker (all three scoring runs, with the correction reason) |
| `s3_fix_check.json`, `s3_fix_comparison.json` | Rebuild check (only the S3 'on' head first sample changed) and cp2-against-corrected comparison (§0) |
| `cp2_before_s3_fix/` | The cp2 outputs (bug), kept unchanged for comparison |
| `switching_records.npz`, `switching_bursts.jsonl.gz` | Regenerable records and validated documents (git-ignored) |

Reproduce: `python scripts/revision_e1.py build` (about 3.5 min), `score` (about 1 min; runs once, `--again` after a
crash; `--again --correction "reason"` after a bug fix), `plot`; `python scripts/revision_e1_describe.py` and `--headline`;
`python scripts/revision_e1_s3check.py` (after a rebuild) and `--compare` (after re-scoring).
