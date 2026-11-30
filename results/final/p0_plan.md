# Checkpoint P0: verification, Phase 3 feasibility on paper, and the plan for Phases 1–6

Date: 2026-11-30. Branch `feat/dataset-v2` at `e779ace`. Nothing was changed, run or committed except this
report and `results/final/progress.json` (both new, uncommitted). **[our choice]** marks values or choices
that have no cited source.

## 1. Outcome

**Done; stopped for approval.** The repository state and the headline numbers in the brief match the
result files (one wording point, §2.3). The full suite result is in §2.2. On paper, consumer-meter fault
location is **not yet feasible**: it needs sectionalising devices whose time-current data are not in
`docs/References/` (§4), and on this network it can add little spatial resolution over the DT meters' own
mandatory Last Gasp (§4.4). The plan (§5) runs Phases 1 and 2 first, which need no new documents, while
the Phase 3 documents are obtained.

## 2. Verification

### 2.1 Git

| Item | Brief | Found |
|---|---|---|
| Branch, HEAD | `feat/dataset-v2`, `e779ace` | same; log D1 `8298b96`, D2 `64692b8`, E1 `a0022bf`, E2 `3d477f3`, E3 `5ba8fae`, F1 `e779ace` |
| Uncommitted | `progress.json`, `thermal/summary.json` | those two **plus `README.md`** (one line: the tree root renamed `Smart Grid Data Analytics/` → `SmartGrid/`). Not mine; I will leave it unstaged unless you say otherwise |
| `progress.json` diff | stopped run | adds `stage5_engines.5_3_thermal.lstm_selection_stop` (the F2 stop record) |
| `thermal/summary.json` diff | stopped run | adds key `lstm_selection` (all 12 candidates; no `chosen` key) |

### 2.2 Test suite

`python -m pytest -q` on the working copy (2026-11-30): **597 passed, 0 failed, 0 skipped**, 28 warnings
(pandapower and starlette deprecation warnings, one torch UserWarning), 771.6 s. Nothing was skipped, so the
live tests (`tests/ingestion/test_live_*.py`, real Mosquitto at `C:\Program Files\mosquitto\mosquitto.exe`)
ran. The brief says "about 600"; `progress.json` recorded 596 at D2.

### 2.3 Headline numbers against the result files

| Brief | File and key | Value | Match |
|---|---|---|---|
| Fault detection 100/100 | `results/layer3_v2/fault/summary.json` `detection.recall` | 100/100 [0.963, 1.000] | yes |
| Fault type 90/100 | `type.accuracy_4class` | 90/100 [0.826, 0.945] | yes |
| Zone 91/100 vs baseline 67/100 | `zone.accuracy`, `zone.baseline_deepest_dt_accuracy` | 91/100 [0.838, 0.952]; 67/100 [0.573, 0.754] | yes |
| Frozen fault parameters | `config/layer3_params_v2.yaml` `frozen` | ρ* 2.00, coincidence 1, balance 0.10, δ 1.75 pp | yes |
| Theft balance 171.9 vs 169.8 MWh | `results/layer3_v2/ntl/summary.json` `balance.annual_mwh.year.bottom_up_primary` / `.true_energy_theft_h1_h4` | 171.897 / 169.778 | yes |
| Detector macro h1–h4 AP 0.254, P 0.471, R 0.156 | `jokar.update.ungated.macro_energy_theft_h1_h4` | AP 0.2540, P 0.4707, R 0.1555, F1 0.2481 | yes |
| Precision at 1 % budget 0.299 | `jokar.update.precision_at_budgets.macro_energy_theft_h1_h4.precision_at_0.01` | 0.2994 (prevalence 0.0125) | yes |
| Zheng AUC 0.767 | `results/layer3/sgcc_full/summary.json` `seeds.<s>.test.auc` | 0.7691, 0.7591, 0.7734; mean 0.7672 (Zheng Table III 0.7815) | yes; a **v1 (Stage 4 C1)** result, not re-run on v2 (SGCC unchanged, run sheet §5.2) |
| Thermal reference events, v2 0 / 0; v1 0 / 47 | `results/layer3_v2/thermal/summary.json` `reference.main/table_e1`; v1 `results/layer3/thermal/summary.json` | 0 / 0 at 98, 120, 140 °C; v1 0 and 47 at 98 °C | yes |
| Divergence fired on 16 of 18 direct seeds; residual EV 0.44–0.47 | `lstm_selection.candidates.*.seeds.*` | direct: 16/18 diverged, passing seeds 1×128/20261030 EV 0.026 and 2×128/20261030 EV 0.121; residual: 0/18, EV 0.436–0.475 | yes |
| Lowest error residual 2×64, 0.7785 K | `lstm_selection.candidates["residual 2x64"].mean_hot_spot_rmse_k` | 0.77849 K (63,584 parameters); next residual 2×128 0.78042, 2×32 0.78178 | yes |
| 5,824 households, 497 thieves, k = 10 | `config/dataset_v2.yaml` `counts`, `selection.k`; `ntl/summary.json` `injection` | 5,824; 497 (h1 85, h2 79, h3 97, h4 82, h5 73, h6 81); k 10 | yes |
| Twins about 62 % | `results/layer3_v2/checkpoint_v_report.md` §7 | 61.9 % of household-days (60.8 % non-zero days) | yes |

**Wording point (not a mismatch):** the brief's "injection 2 on dataset v2" (Phase 4) does not exist as
such. Dataset v2 has one theft draw, on streams `theft.pick/v2` and `theft.attack/v2`
(`config/dataset_v2.yaml` `theft.streams`), which Stage 5.2 scored with the Stage 4 (injection 2) engine. I read
the Phase 4 development data as **that v2 draw, both halves** (decision D2 in §7).

### 2.4 Things that look wrong or are missing (said plainly)

1. **No outage duration exists in the fault model.** `faults.py` (docstring, line 80): "No auto-reclose";
   each burst ends 1.0 s after clearing, and the 15-min frames do not see the interruption. So the
   simulation has no restoration time: First Breath, "sustained outage", time-to-locate and a customer-call
   baseline all need a restoration model that does not exist yet and needs a source (§6, document 4).
2. **The DT meters already have mandatory Last Gasp.** IS 16444 (Part 2):2017 Cl. 10.2 (PDF p. 9) requires
   First Breath / Last Gasp on transformer-operated smart meters (References README, verified location).
   With no LV network (construction fact 3), a consumer meter's supply point is its DT's LV phase, so any
   outage that de-energises a consumer also de-energises the DT meter's phase. Consumer Last Gasp therefore
   adds **redundancy (5,824 senders instead of 13) and phase resolution, not finer location**, unless an LV
   network with its own fuses is added (a data-model change). The fair baseline for Phase 3 is "DT-meter Last
   Gasp" as well as the existing burst engine (§4.4).
3. **Modbus cannot carry 5,824 consumer meters as built.** The meter server is one Modbus TCP server with one
   unit id per meter (`meter_server.py` docstring); unit ids stop at 247. The consumer path needs its own
   transport (AMI head-end design, §5 Phase 2).
4. **Phase 4a "equal exactly" depends on two encodings.** The detector reads integer-Wh AMI files
   (`simulation.write_ami_export`, uint16 Wh) and the balances read `household_daily.metered_kwh`, a float32 of
   the unquantised value (`metering.daily_table`). The Phase 2 consumer data must carry both at the same
   precision (a block-load profile in Wh and a daily energy register), or Phase 4a cannot be exact (§5).
5. **The twin rule needs source groups at the engine.** Which eMARC source a household copies is in
   `households.parquet`, a label file only `evaluate.py` may read. Enforcing the twin rule inside an engine
   needs a separate construction-metadata file (household → source group), used only to exclude, never as a
   feature (decision D3).
6. **`docs/Layer3_plan.md` §6 lists "auto-reclose and protection coordination" as out of scope.** Phase 3 "go"
   brings protection coordination into scope; that needs the doc change proposed in §8.

## 3. What I read

`docs/References/README.md` (whole index); `docs/Layer3_prompt.md` Stage 3 run sheet and Stage 5 run sheet
§0–§9; `docs/Layer3_plan.md` §0, §1 (fault design), §3 (thermal design and v1 results), §4–§6, §8;
`docs/Evaluation_Plan.md` summary and §1; `docs/feeder_model_contract.md` §0; `docs/telemetry_schema.md`;
`docs/build_report_2CDE.md` (CP5 benchmark section); `results/layer3_v2/checkpoint_v_report.md`;
`results/layer3_v2/progress.json`; every module docstring in `src/data_source/`, `src/ingestion/` (including
`listener/`) and `src/analytics/`, and `src/offline_pipeline.py`; the CLI docstrings of the scripts I plan to
reuse. The PDF search for §4 was delegated to a sub-agent that read only `docs/References/` and wrote nothing
in the repository; its findings are reported with their pages and were spot-checked as stated in §4.

## 4. Phase 3 feasibility on paper

Evidence from `docs/References/` (PDF pages). The NPAG items marked ✓ were re-read by me in the text
layer; the IS 15959 / IS 16444 items were read from page images by the sub-agent and are to be re-checked
on the scan before they are cited in code.

### 4.1 Which devices would sectionalise this feeder

The 200 existing faults are on 11 kV buses; every one is cleared by the feeder-head breaker. Outages can
only locate a fault if a device below that breaker clears it:

| Device | Where | Clears | Effect on the existing 200 events |
|---|---|---|---|
| DT HV fuses | HV side of each of the 13 DTs | faults inside a DT or on its LV side | none (no existing fault is inside a DT): needs a new event set |
| Lateral fuses | take-offs 632–645 (zone C: 645, 646), 671–684 (zone G: 684, 611, 652), 692–675 (zone F) | faults on that lateral | zone C/G/F faults would be cleared by the fuse instead of the breaker: new event set |
| Recloser + fuse-saving, or sectionalisers | head or mid-line | transient faults (NPAG §14.1, p. 233: "80-90% of faults on any overhead line network are transient") | needs relay changes (your approval) and recloser/sectionaliser data that are **not in the folder** |
| — | main line, zones A, D, E | — | still cleared by the head breaker: outage maps carry no location, the burst engine stays |

**Recommended minimum for "go":** DT HV fuses and lateral fuses only, no relay change, no recloser.

### 4.2 Evidence against the gate items

**(a) Time-current characteristics**

| Need | In the folder? | Where |
|---|---|---|
| DT HV fuse rating per kVA | **Typical only**, HRC fuses: 100 kVA 16 A; 200 kVA 25 A; 315 kVA 36 A; 500 kVA 50 A; 1,000 kVA 90 A, with operating time at 3 × rating 3.0 / 3.0 / 10 / 20 / 30 s. "This table should be taken only as a typical example" | NPAG §16.6.1, Table 16.3, p. 276 ✓. **160, 250 and 630 kVA (6 of our 13 DTs) are not in the table** |
| Relay–fuse grading rule | Yes: relay primary setting ≈ 3 × fuse rating; margin ≥ 0.4 s or t′ = 0.4 t + 0.15 s, t = fuse operating time | NPAG §9.12.3, Eq. 9.4, p. 141 ✓ |
| Fuse–fuse grading rule | Yes: smaller fuse's total I²t ≤ larger fuse's pre-arcing I²t; rating ratio > 2 | NPAG §9.12.2, p. 141 |
| **Fuse curves** (minimum-melt, total-clearing, I²t), any type | **No.** NPAG Fig. 9.9 (p. 138) is a plotted curve with no data; no expulsion / drop-out (K/T) fuse appears anywhere | — |
| Recloser curves, shots, sectionaliser counts | **No** (NPAG Ch. 14 gives dead times 0.3–0.6 s and up to 3–4 shots, pp. 236, 243, but no recloser TCC; sectionalisers absent) | — |

**(b) Consumer-meter event settings**

| Need | In the folder? | Where |
|---|---|---|
| Last Gasp / First Breath definitions | Yes ("Last Gap", corrected to "Last Gasp" by Amd 1) | IS 15959-2 Cl. 3.3, 3.4, PDF p. 3; Amd 1, p. 24 |
| Mandatory on consumer and DT smart meters | Yes | IS 16444 Part 1 Cl. 11.7 and Part 2 Cl. 10.2, PDF p. 9 (README verified) |
| Event push object | Yes, **but the brief's OBIS 0.0.25.9.5.255 is the pre-amendment value**; Amd 1 replaces it with 0.4.25.9.0.255 | IS 15959-2 Cl. 6.1.5, PDF pp. 6–7; Amd 1, p. 24 |
| Event Status Word bits | Yes (bit 0–2 R/Y/B voltage missing, 3 over voltage, 4 low voltage, 5 unbalance, 11 over current, 85 Last Gasp, 86 First Breath, …); filter object ESWF decides which bits push | IS 15959-2 Table 10, p. 7; Amd 1, p. 25 |
| Event log capacity | Yes for single-phase meters: 20 power on/off, ≤ 50 others | IS 15959-2 Cl. 15, p. 12 |
| **Event timestamp resolution** | **HH:MM (minutes)** | IS 15959-2 Table A25 Note 4, p. 19 |
| Block load profile | 30 min default, programmable to 15 min (reading of the Amd 1 change is inferred); average voltage, block kWh/kVAh import and export; ≥ 35 power-on days | IS 15959-2 Cl. 12, Table A2, p. 11; Table A27 Note 2, p. 20; Amd 1, p. 29 |
| **Thresholds and persistence times** | **No, by design**: "shall be provided by the test requesting organization" | IS 15959-2 Cl. 15 and 21.1, pp. 12, 18 |
| Power-fail detection time, push retries, latency, success rate | **No** (Fig. 2 retries and delays are placeholders "to be decided between the buyer and the seller") | IS 15959-2 Fig. 2, Cl. 6.1.1, pp. 5–6; IS 16444 Parts 1–2: none |
| Sustained-outage definition | Yes, as a power-quality definition: interruption < 5 % on all phases; long interruption > 3 min | IS 17036 Cl. 3.19, PDF p. 5. Usable as a stated assumption, not a meter setting |
| Restoration time after a fuse operation | **No** | — |

**(c) Coordination with the existing relay** (`config/relay.yaml`: IEC SI, Is 261.95 A, EF 65.49 A, TMS 0.1)

What can be said without fuse curves:
- **NPAG's 3× rule** (relay setting ≈ 3 × fuse rating) caps a fuse at about 87 A under Is 261.95 A. Lateral
  load at DT rating (11 kV): 645 branch 565 kVA ≈ 29.7 A; 684 branch 360 kVA ≈ 18.9 A; **692–675, 3 × 630 kVA ≈
  99 A, above the cap**, so the 675 lateral cannot be fused under that rule without a relay change.
- **Time margin at high current:** a remote three-phase fault at 652 (0.943 kA, I/Is 3.60,
  `checkpoint_v_report.md` §6) operates the relay in 0.14·0.1/(3.60^0.02 − 1) ≈ 0.54 s. With Eq. 9.4 the fuse
  must clear in t ≤ (0.54 − 0.15)/1.4 ≈ 0.28 s. Plausible for small fuses, **unprovable without a curve**.
- **Earth faults:** the EF element (65.49 A) is below the fault currents of high-resistance SLG faults on the
  laterals (SLG 50 Ω at 652: residual 123.9 A, relay 1.09 s; plan §1 Step 4). NPAG §9.20.1 (p. 157) warns that
  "low-level earth faults may not be of sufficient magnitude to blow the fuse". Whether the fuse or the relay
  clears such faults cannot be decided without curves; some will still trip the whole feeder.

### 4.3 Verdict on paper

- **(a) not met:** grading rules and typical ratings exist; no fuse curve of any kind is in the folder, and the
  typical table misses half our DT sizes.
- **(b) not met by sources, by design of the standards:** thresholds, persistence, power-fail detection,
  push timing and restoration time are utility settings. They need a utility/CEA specification or your
  approval as **[our choice]**.
- **(c) partly decidable:** the 675 lateral fails the 3× rule outright; the rest needs curves.

### 4.4 What consumer meters can add on this network (honest framing)

- DT meters carry mandatory Last Gasp too (IS 16444-2 Cl. 10.2). With no LV wires, a consumer outage is always
  also an outage of its DT's phase, so **consumer meters cannot locate more finely than the DT meters** for
  any fault the new devices clear. They add redundancy (5,824 senders against 13), phase resolution, and
  confirmation of extent.
- Consumer-meter location would be finer than DT location only with an LV network and LV fuses, which is a
  data-model change (not proposed).
- Event timestamps are HH:MM (IS 15959-2 Table A25), so time-to-locate from logs has minute resolution;
  pushed events arrive with their communications delay.

So even with every document, Phase 3 "go" would show consumer Last Gasp matching DT-meter location, plus
robustness to message loss. It would not show consumer meters beating the DT meters. I recommend you weigh
that before asking for the documents in §6.

## 5. Plan for Phases 1–6

### Order and dependencies

```
P1 thermal F2-F3 + Checkpoint 5 report ─┐ (no new documents; ~30 min GPU)
P2 consumer meters through Layer 2 ─────┼─> P4a theft engine on the P2 path ─> P4b improvement (inj 3 blind)
                                         │
documents for §6 obtained by you ────────┴─> P3 gate report ─> go | fallback
P2 + P3 + P4 ─> P5 Layer 4 stub ─> P6 end-to-end week + final report
```

- P1 first: it closes Stage 5 and needs only existing code.
- P2 before P3 and P4: both read consumer data through the P2 path.
- **P3 gate evidence is gathered in parallel** (you obtain documents while P1–P2 run); the gate report is
  written after Checkpoint 2, when the event model it depends on exists.
- P4 does not depend on the P3 outcome, so if the gate waits on documents I propose to run P4 before P3
  (your call at Checkpoint 2).
- P5 after P2–P4 so the interface contract describes real outputs; P6 last.

### Phase 1: close Stage 5 (thermal F2–F3, Checkpoint 5)

**Reuse:** `scripts/run_layer3_thermal.py` (`--dataset v2` `test`, `evaluate`; the ablation `lstm_no_temp` and
the §5.3 bootstrap set are already implemented), `scripts/layer3_thermal_addendum.py --dataset v2`
(addendum I split, pre-specified), `src/analytics/forecast.py`, `thermal.py`, `evaluate.py` unchanged.

**New:**
- F2 applies the decided rule to the **stored** selection, without retraining: a small `freeze-v2` step (or a
  `select --apply-decision` flag) reads `lstm_selection` from `results/layer3_v2/thermal/summary.json`, marks a
  candidate not selectable if any of its seeds failed the divergence check (all six direct candidates), takes
  the lowest mean hot-spot RMSE among the rest (tie-break fewer parameters; not needed), and writes
  `config/layer3_thermal_params_v2.yaml` through the existing `freeze()`. Expected: residual 2×64, 0.7785 K.
  Retraining is avoided on purpose: GPU training is not bit-reproducible, and the stored run is the one you
  decided on. The decision is recorded in `summary.json` (`lstm_selection.decision`) and in `progress.json`
  with its date and "decided before any test", **before** the test step exists. One unit test checks the rule
  on the stored candidates.
- F3: `test` once (May–December origins; persistence, seasonal naive, LSTM with day-D ERA5, LSTM without
  temperature), `evaluate` (paired bootstraps persistence − LSTM(temp), LSTM(no temp) − LSTM(temp), seasonal
  naive − LSTM(temp); 2,000 resamples, rng 20261028), addendum I on v2, event counts only (v2 has no events).
- Checkpoint 5 report `results/layer3_v2/checkpoint_5_report.md` per run sheet §7 and §9, fault and theft
  sections compiled from their committed summaries (no re-runs), v1 alongside, can / cannot claim per engine,
  v1 vs v2 differences (persistence, load level, peak timing).

**Acceptance:** F2 config equals the rule's pick and is committed before `forecasts_test.npz` exists (the
existing `test` guard refuses to run twice); no NaN trajectory (existing stop); every metric with an interval;
full suite green before each commit.
**Compute:** F2 seconds; F3 test about 20 min on the RTX 3050 (v1's one-LSTM test took 505 s; v2 trains two);
evaluate and addendum a few minutes.

### Phase 2: consumer meters as first-class telemetry

**Design [our choice, for approval as D5]:**

| Piece | Layer | Reuses | New |
|---|---|---|---|
| Consumer meter model: block-load profile (15-min import Wh, average voltage), daily energy register, event log, ESW push | 1 | `metering.reported_kw_day`, `metering.daily_table`, gains and V-b offline masks of `simulation`/`simulation_v2`; DT LV phase voltage from the year cache (no LV wires, so a consumer sees its DT phase voltage) | `src/data_source/consumer_meters.py` |
| AMI field network: push and pull with delay and loss | 1 | config streams `config.rng(...)` | `src/data_source/ami_network.py`; loss is a **sweep**; delay needs a source or approval (§6) |
| Wire: data-model-aligned frames (OBIS-tagged, not DLMS/COSEM) over local TCP, like the Modbus register map | 1 → 2 | the register-map idea (`config/register_map.yaml`, `ingestion/register_map.py`) | `config/ami_map.yaml` |
| Head-end system (HES): decodes frames, publishes MQTT | 2 | gateway's MQTT client, backoff, buffering and status topics | `src/ingestion/hes.py` |
| Topics `sg/v2/{feeder}/ami/{meter}/profile`, `.../ami/{meter}/event`; validated `.../validated_ami/...` | 2 | `topics.py`, listener validation steps, DLQ, `TelemetryHub` | schema **2.1** (additive: new message models; every 2.0 model unchanged; listener accepts {2.0, 2.1}); `schemas/telemetry_v2.json` regenerated by the existing export |
| Batch mode | 1+2 | `src/offline_pipeline.py` composition pattern | `offline_pipeline.ami_documents()` through the same encoder, HES decoder and listener |

- Role `consumer` already exists in `schema.MeterRole`; no breaking change.
- Offline (V-b) days: the head-end receives neither profile nor events for that day [our choice: the
  meter is unreachable, matching the AMI file's nulls]; the meter's own log still holds the events, and
  whether they are read later is a stated choice for Checkpoint 2.
- Theft: profiles carry **reported × gain** (what the head-end sees), exactly the AMI export's quantity.

**Acceptance:**
- decoded profile Wh equal `ami_YYYY-MM.parquet` exactly for every meter and block (both are integer Wh);
  decoded daily register reproduces `household_daily.metered_kwh` (float32) exactly; voltages within the
  register quantum;
- existing 14-meter path unchanged: hashes of the validated documents from `offline_pipeline` and of a
  `run_week_e2e.py` week, before and after (stored baseline file);
- live tests with real processes (Mosquitto, Layer 1 AMI field process, HES, listener) in the style of
  `tests/ingestion/test_live_*.py`;
- throughput for 5,824 meters at 900× measured and reported (messages/s, per-hop latency, listener lag, hub
  drops); no budget asserted. If per-meter messages saturate the listener, I report it and propose an
  additive batch envelope at Checkpoint 2 rather than changing the design silently.

**Compute:** the consumer model is cheap (the year cache already holds what it needs); one simulated day at
900× is 96 s wall per run; the benchmark a few runs. About 1–2 h of runs in total.

### Phase 3: gate, then go or fallback

- **Gate report first** (items a–c of the brief), with the evidence table of §4 completed from the documents
  you obtain. Coordination (c) is computed on the network model (`faults.py` sequence networks at every bus;
  relay from `config/relay.yaml`, unchanged), not read from the label file.
- **Go:** Stage B extension `B10 protection` in `stage_b.py` (devices as switches with fuse data in a new
  `config/protection.yaml`); all Stage B and CP3/CP4 acceptance checks re-run; a new event set
  `results/faults_2024_v2_sect/` on stream `faults.sectionalised/v2` [our choice] with DT and lateral faults
  (the 200 events untouched); consumer events from P2's model; an outage-location engine
  `src/analytics/outage_engine.py` rolling events up `config/zones.yaml` (reuses `zones.py`) and merged with
  `fault_engine` alerts; metrics pre-registered in a committed file before the test half is opened; baselines:
  the DT-meter burst engine, **DT-meter Last Gasp**, and a customer-call model swept.
- **Fallback:** the DT-meter burst engine stays the locator; consumer events confirm sustained outages and
  their extent (count of meters, phases, duration) where a restoration model is sourced; the report states the
  limitation and the exact missing evidence.

### Phase 4: theft engine on consumer meters, then improvement

**4a (integration).** The theft engine's two readers (`ntl_engine.ami_hourly`/`ntl_detector.ami_vectors` and
`ntl_engine.read_household_daily`) gain a P2-path source; the file readers stay. Proof of equality in two
steps: (1) the arrays the engine receives are hash-equal to the file path's; (2) balances re-run and compared
key by key with the committed `results/layer3_v2/ntl/summary.json` (2 min). Re-running the July–December
detector test to compare its outputs too costs about 2.7 h (validation 1,269 s + test 8,649 s); with (1)
proven the outputs are determined, so I propose (1)+(2) and the detector re-run only if you want it (D6).

**4b (improvement).**
- First, before any development: injection 3 with `scripts/reinject_theft.py --dataset v2 --tag v2_inj3`
  (a small extension; today `--dataset v2` only runs the reproduction check), streams `theft.pick/v2_inj3`,
  `theft.attack/v2_inj3`. Label files go to a sealed directory, their SHA-256 recorded in
  `results/layer3_v2/ntl_inj3/sealed.json`; the leakage guard is extended to those paths; the script's
  console output is redirected to a file I do not open, because it prints counts per attack.
- Development on the v2 draw only (both halves; labels allowed there, as it is not a test set).
- Candidate methods, justified before any result:
  1. **Onset (change-point) evidence against the household's own history**: h1–h4 lower reported energy from an
     onset day and persist (`metering.py`: "the attack persists after onset"); a one-sided CUSUM-type statistic
     on the household's energy and shape ratio to its own pre-period [stated reasoning; the CUSUM reference is
     not in `docs/References/`, so it is cited as reasoning only unless you add a source].
  2. **Drift-resistant normalisation**: Stage 5's honest flag share rises from 0.04–0.07 (January–April) to
     0.34–0.51 (May–December) (`jokar.drift_honest_flag_share_by_month`); dividing by the DT's aggregate of
     honest-looking households, **excluding same-source households**, removes the shared seasonal factor
     f(d) and weather anomaly.
  3. **DT-balance evidence**: Jokar 2016 uses the DT condition; Stage 5 dropped the gate because it was open on
     97.98 % of DT-days. A continuous B_DT score instead of a gate.
  4. **Rank ensemble** of the Stage 5 SVM score with 1–3.
- Pre-registration file committed before the injection 3 test: primary macro AP h1–h4 (leave-one-attack-out);
  secondary precision at 1 % budget, recall at precision 0.5, honest-day flag rate; frozen Stage 5 detector
  re-run on injection 3 as the baseline; paired bootstrap of the difference with **source groups as the
  resampling unit** [our choice: twins make households dependent]; neighbour methods scored with and without
  same-source exclusion.
- Test once; report whatever comes out.

**Compute:** baseline on injection 3 about 2.7 h; development runs several hours in the background.

### Phase 5: Layer 4 stub

`src/dashboard_stub/` (FastAPI + one static HTML page + plain JS + a static SVG of the 13-node feeder).
Reads the listener REST API (`/api/v1/meters`, `/latest`, `/history`, `/stats`), the Layer 3 output files, and
a live feed. Two additions outside the stub, both read-only and tested (D7):
- `GET /api/v1/stream` (server-sent events) on the listener, backed by a `TelemetryHub` subscription, because
  the hub is in-process and a separate stub process cannot subscribe to it otherwise;
- an alert topic `sg/v2/{feeder}/analytics/alert` plus a JSONL file written by the Layer 3 live runner, so the
  stub and the real Layer 4 read alerts the same way.
`src/dashboard_stub/INTERFACE.md` lists every endpoint, topic and file with fields and units.
**Acceptance:** TestClient tests for every endpoint; Layer 2 regression unchanged; "STUB" banner in the UI.

### Phase 6: end-to-end week and final report

Reuse `scripts/devstack.py`, `run_week_e2e.py`, `run_layer3_live.py`, `bench_ingestion.py`. One week of 2024 at
900× (672 steps, about 11.5 min wall per run) with fault events and the v2 theft draw, every process real
(meter server, AMI field process, gateway, HES, Mosquitto, listener, three engines, stub); latency per hop and
per alert. Final report under `results/final/`; cleanup proposals only (bus_virtual removal, README, doc text).

## 6. Documents you would need to obtain

Needed only for Phase 3 "go" (and item 3 also for Phase 2's sourced event settings):

| # | Document | Gives | Gate item |
|---|---|---|---|
| 1 | A manufacturer's catalogue of **11 kV fuse links with tabulated or digitisable minimum-melt and total-clearing curves** (expulsion/drop-out K or T links, or 11 kV HRC links to match NPAG Table 16.3), for ratings about 10–60 A; or IEC 60282-1 / IEEE C37.41-type published curves | fuse TCC for DT HV and lateral fuses | (a), (c) |
| 2 | A **utility or CEA/REC DT protection / pole-mounted substation standard** giving the DT HV fuse rating per kVA for 160–630 kVA (NPAG's table is "typical" and misses 160, 250, 630 kVA); IS 9385 if Indian fuse designations are to be cited | fuse sizing | (a) |
| 3 | A **smart-meter functional or technical specification** with event thresholds and persistence times, power-fail (Last Gasp) behaviour, push retries and data-availability or latency figures: CEA *Functional Requirements of AMI / Technical Specification for Smart Meters* (June 2013, cited in the IS 16444 foreword) or later CEA AMI guidelines; or the MoP/REC AMISP standard bidding document; or a Delhi discom smart-meter tender specification | (b); and the Phase 2 comms model, if it has latency/availability figures | (b) |
| 4 | **DERC (Supply Code and Performance Standards) Regulations, 2017** (Delhi), or the regulator's current standards of performance | restoration times after fuse-off, line breakdown and DT failure (First Breath timing; the customer-call baseline) | (b) |
| 5 | Optional, only for a recloser/sectionaliser design: IEEE Std 321 or a recloser/sectionaliser application guide | recloser curves, shots, sectionaliser counts | (a), (c) |

Already in the folder and still to be read when needed: IS 15959 Part 1 and Part 3 (DT-meter event log and
profile retention for three-phase CT meters), IS 1180 beyond the pages read.

## 7. Decisions needed from you

| # | Question | My proposal |
|---|---|---|
| D1 | F2 as you decided it, applied to the stored selection without retraining | Yes; record "decided 2026-11-30, before any test" |
| D2 | Phase 4 development data | The v2 theft draw (`theft.pick/v2`), both halves |
| D3 | Twin rule inside engines | A construction-metadata file (household → source group), engines may read it only to exclude; leakage guard enforces "no other use" by test |
| D4 | Consumer-meter parameters without a source (event thresholds, persistence times, power-fail detection, comms delay, restoration time) | Obtain the §6 documents; until then, sweeps only, and nothing in Phase 3 uses an unsourced value |
| D5 | Phase 2 transport and schema | Layer 1 AMI field process → TCP frames → Layer 2 HES → MQTT; schema 2.1, additive |
| D6 | Phase 4a proof of equality | Input arrays hash-equal + balances re-run; detector re-run only on request |
| D7 | Phase 5 additions to Layer 2 | Read-only SSE stream endpoint + alert topic, both tested |
| D8 | Order if Phase 3 documents are late | Run P4 before P3 |

## 8. Proposed doc changes (exact text, for you to apply or approve)

None are needed before Phase 1. If Phase 3 goes ahead, `docs/Layer3_plan.md` §6, line "**Out of scope:**",
would change from

> **Out of scope:** TimescaleDB and the dashboard, the LV network model, auto-reclose and protection coordination.

to

> **Out of scope:** TimescaleDB and the dashboard (a read-only stub only, Phase 5), the LV network model, and auto-reclose. Protection coordination of the sectionalising devices with the existing feeder-head relay is in scope from Phase 3 (gate decided on <date>).

## 9. Owner decisions at P0 (2026-11-30)

Checkpoint P0 was approved on 2026-11-30 with the decisions below. They were recorded before Phase 1 started
and are also in `results/final/progress.json` (`owner_decisions_2026_11_30`).

| # | Decision |
|---|---|
| Phase 3 | **Deferred to Checkpoint 2**: fallback, or GO via an LV network. Phases 1 and 2 do not depend on it. |
| D1 | **Approved.** The F2 rule is applied to the stored selection (`results/layer3_v2/thermal/summary.json`, `lstm_selection`) without retraining. A candidate with any seed failing the Stage 3 divergence check is not selectable; the lowest mean hot-spot RMSE among the rest wins (tie-break: fewer parameters). Recorded as decided 2026-11-30, before any test. |
| D2 | **Approved.** Phase 4 development uses the v2 theft draw (`theft.pick/v2`, `theft.attack/v2`), both halves. |
| D3 | **Approved.** Engines may read a household → eMARC source-group file only to exclude same-source households; the leakage guard enforces this by test. The report states that this exclusion only removes a simulation artefact (identical twins from 56 source households), not information a utility would have. |
| D4 | **Approved.** No unsourced values: consumer-meter thresholds, persistence times, power-fail detection, communications delay and restoration time are sweeps only. Document 3 (smart-meter functional specification) may follow; work does not wait for it. |
| D5 | **Approved with one change.** Block-load profiles move as **scheduled bulk reads by the HES in a batch envelope** (the realistic HES pattern); events (Last Gasp, First Breath, ESW) are **pushed individually**. Throughput is measured for both. Transport: Layer 1 AMI field process → TCP frames → Layer 2 HES → MQTT; schema 2.1, additive. |
| D6 | **Approved.** Phase 4a equality is shown by input-array hashes plus a balance re-run compared key by key; no detector re-run. |
| D7 | **Approved.** A read-only SSE stream endpoint on the listener and an analytics alert topic (plus JSONL file), both tested. |
| D8 | **Decided at Checkpoint 2**, together with Phase 3. |
| OBIS | Event push uses **0.4.25.9.0.255**, citing IS 15959 Part 2 Amendment No. 1 (April 2017), PDF p. 24, which replaces 0.0.25.9.5.255 of Cl. 6.1.5. |
| README | `README.md` stays unstaged and is not committed. |

Next: Phase 1 (thermal F2–F3, Checkpoint 5 report), in a new session.
