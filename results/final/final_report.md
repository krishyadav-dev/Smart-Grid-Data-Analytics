# Smart Grid Analytics & Telemetry Platform: final technical report (draft)

Date: 2026-12-10. Branch `feat/dataset-v2`. Written for the project owner and the project's examiners.
Status: **draft for the owner's review at the final checkpoint** (Phase 6). It compiles results that are already committed;
the only new measurement is the end-to-end week of section 5.

**How to read the numbers.** Every number carries its source as `file` + JSON key. Short names for the files used most:

| Short name | File |
|---|---|
| `F2` | `results/layer3_v2/fault/summary.json` (fault engine, dataset v2) |
| `F1` | `results/layer3/fault/summary.json` (fault engine, dataset v1) |
| `N2` | `results/layer3_v2/ntl/summary.json` (theft engine, Stage 5, dataset v2) |
| `N1` | `results/layer3/ntl_inj2/summary.json` (theft engine, Stage 4, dataset v1, injection 2) |
| `T2` | `results/layer3_v2/thermal/summary.json` (thermal engine, dataset v2) |
| `T1` | `results/layer3/thermal/summary.json` (thermal engine, dataset v1) |
| `IA` | `results/layer3_v2/interval_addenda.json` (F4 interval addenda, added after results, descriptive) |
| `CV` | `results/layer3_v2/checkpoint_v.json` (dataset v2 validation, Checkpoint V) |
| `P3` | `results/final/phase3/test_results.json` (LV outage location, test half) |
| `P4` | `results/final/phase4/test_results.json` (theft improvement, injection 3) |
| `P4p` | `results/final/phase4/test_addendum_pooled.json` (pooled intervals, added after results, descriptive) |
| `W6` | `results/final/phase6/week_results.json` (end-to-end week, this phase) |

Proportions carry Wilson 95 % intervals; differences carry paired bootstrap intervals (the resampling unit is named each
time). **[our choice]** marks a value or rule without a cited source. "After results" marks anything decided or added after
the data it concerns had been seen.

---

## 1. Executive summary

The project simulates an Indian 11 kV distribution feeder (the IEEE 13-node test feeder re-based to 11 kV, Delhi weather and
calendar, 5,824 households built from 56 real Pune households) and runs a four-layer platform on it: simulation, ingestion,
analytics and a dashboard. The central intent was to make consumer smart meters, with the features Indian smart meters
already have (IS 15959 Part 2, IS 16444), the main source for finding faults and theft. Four results of record:

1. **LV outage location from consumer meters (Phase 3).** On an LV fuse overlay, the engine names the operated device and its
   phase in **0.933 [0.915, 0.948]** of LV-protection outages on the test half (811 of 869; `P3`
   `members.nominal.engine.primary_accuracy`). **Operation precision, quoted with it:** the engine predicted 1,137 operations at
   the nominal member, of which 128 are false (`P3` `members.nominal.predicted_ops`, `members.nominal.false_incident_ops`); with
   retries the false count rises to 248, 568, 2,636 and 4,937 at push loss 0.05, 0.1, 0.2 and 0.5
   (`results/final/checkpoint_3_report.md` §3 item 3). The DT meter alone scores 0 on this measure by construction, and
   customer calls score 0.079. The call baseline's time disadvantage (median −906 s) rests on an unsourced call model, and
   time-to-locate has no jitter at the nominal member.
2. **Theft detection (Phase 4).** Ranking improved (macro AP **+0.166 [+0.062, +0.383]** over the frozen Stage 5 detector on
   injection 3; `P4` `main_table_by_lambda_true_pct.0.minus_baseline.macro_average_precision`), **but there is no gain at the
   1 % monthly operating point** (precision 0.299 against 0.302; `P4` `main_table_by_lambda_true_pct.0.method.precision_at_1pct`,
   `baseline.precision_at_1pct`) and the method finds **half as many distinct thieves (105 against 210)**
   (`…method.pooled.thieves_found`, `baseline.pooled.thieves_found`).
3. **Thermal forecasting.** The day-ahead LSTM hot-spot forecast is **0.101 K [0.073, 0.133] better than persistence** on a
   1.531 K error (`T2` `metrics.main.bootstrap`), **changes no operational decision** (dataset v2 has 0 hot-spot events), and
   gains **nothing from the temperature input** (ablation −0.005 K [−0.015, +0.004]).
4. **Fault engine.** Zone **91/100 against 67/100** for the deepest-DT baseline (`F2` `zone.accuracy`,
   `zone.baseline_deepest_dt_accuracy`; paired difference +0.24 [0.14, 0.34], `IA` `fault_zone`). **Detection (100/100) is
   saturated by construction:** one relay at the feeder head clears every fault and interrupts every DT.

**Platform.** One week of 2024 (11 HV faults, 21 LV outages) replayed at 900× through every real process. All 15,456
readings, 276 bursts and 173,546 consumer-meter messages were accounted for, with 0 rejected and 0 dead-lettered. Every fault
and every LV outage raised an alert, 18 of the 21 outages with the device exactly right, plus 7 false LV operations
(`W6` `completeness`, `faults`, `lv_outages`). The fault alert took a median 0.86 s from the meter poll and at most 2.27 s.
That misses the plan's 1 s target, because each fault's 5,824-meter Last Gasp storm queues in the listener with the burst
(section 5.5).

What the project does **not** show: anything about real Indian feeders, real theft or real AMI latency. Every result is on
simulated data whose construction limits are listed in section 6.

---

## 2. Architecture as built

```
Layer 1  Data source (simulation)        Layer 2  Ingestion                      Layer 3  Analytics                 Layer 4
------------------------------------     -----------------------------------     -----------------------------     ---------------------
3-phase unbalanced power flow            Modbus TCP gateway (14 meters)  ---+    fault engine (head + DT bursts)    stub (this repo):
households, theft (Jokar h1-h6),         AMI head-end system (5,824 meters) |    LV outage location (pushes)        src/dashboard_stub/
faults (200 HV events), meters           -> Mosquitto MQTT                  +--> theft engine (balances,            -> replaced by the
Modbus meter server (14 physical)        -> FastAPI listener: validation,   |      Stage 5 + Phase 4b detectors)       teammates' Layer 4
AMI field process (5,824 consumer)          DLQ, TelemetryHub, REST, SSE ---+    thermal engine (IS 2026-7 + LSTM)  (TimescaleDB, React)
```

**Layer 1 (simulation).** IEEE 13-node feeder at 11 kV with 13 distribution transformers (DTs, 160–630 kVA), unbalanced
three-phase power flow at 15-minute steps for 2024, Delhi ERA5 temperature and the Delhi 2024 calendar. Households, theft
attacks h1–h6 (Jokar 2016), 200 HV fault events (sequence networks, Grainger & Stevenson) and meters with a fixed gain within
their accuracy class. A Modbus TCP meter server serves the 14 physical meters (feeder head and DT meters; the 9 `bus_virtual`
points are still polled, see section 9 and the cleanup list). **Phase 2** added the consumer meters as first-class telemetry: an AMI field
process serves all 5,824 consumer meters with IS 15959-2-aligned block-load profiles, daily energy, an event log and event
push (Last Gasp, First Breath) over TCP frames. **Phase 3** added an LV overlay (pillars, fuse circuits, consumer-to-circuit
placement) used only for protection and outage mapping; it carries no current and changes no energy or voltage value.

**Layer 2 (ingestion).** A gateway polls the Modbus meters and publishes schema 2.0 telemetry and fault bursts. A head-end
system (HES, Phase 2) reads the consumer meters in scheduled bulk reads (profiles hourly, daily energy after midnight, event
logs once a day) and forwards pushed events one by one, under schema 2.1 (additive). The listener validates every message
(parse, schema version, model, known meter, duplicate, ordering, plausibility, energy), never alters a value, sends rejects to
a dead-letter topic, republishes validated documents and serves a REST API plus a read-only server-sent-event stream
(Phase 5). `src/offline_pipeline.py` runs the same validation in batch.

**Layer 3 (analytics).** Four engines, each frozen on tuning data and scored once by a separate evaluator
(`src/analytics/evaluate.py`, the only module allowed to read labels; leakage-guard tests enforce this): the fault engine, the
LV outage-location engine (Phase 3), the theft engine (balances plus two per-customer detectors) and the thermal engine. The
live runner (`src/analytics/live_alerts.py`, Phase 5) runs the fault, LV-location and hot-spot engines on the validated stream
and publishes alerts on `sg/v2/{feeder}/analytics/alert` and a JSONL file.

**Layer 4 (dashboard).** Built by the owner's teammates on another machine (TimescaleDB, PostgreSQL, React + Mapbox, Telegram).
This repository has only a **read-only stub** (`src/dashboard_stub/`, Phase 5): one FastAPI app with one static page. Every
endpoint, topic and file it consumes is listed in `src/dashboard_stub/INTERFACE.md`, so the real Layer 4 can replace it without
changes to Layers 1–3.

---

## 3. Data

### 3.1 Dataset v1 and dataset v2

| | Dataset v1 | Dataset v2 (frozen 2026-11-20, `config/dataset_v2.yaml`) |
|---|---|---|
| Households | 8,020 (SGCC daily energy, one eMARC intraday shape per month) | **5,824** from **56 real Pune eMARC households**: each simulated day is a real source day matched on Delhi's temperature anomaly (k = 10, rule Z10), times a seasonal factor from Delhi SLDC FY 2023-24 energy |
| Household counts | pinned | diversity-aware (n × ADMD(n) = the DT phase's design load) |
| Thieves | 684 | **497** (h1 85, h2 79, h3 97, h4 82, h5 73, h6 81; `results/layer3_v2/checkpoint_v_report.md` §4) |
| Offline household-days (V-b) | SGCC masks | 13,924 (same rule) |
| Max DT loading | 1.327 pu | 1.081 pu |
| Feeder peak time | evening every month | late night (Apr–Jun), early morning (Jul–Mar) |

### 3.2 Checkpoint V (dataset v2 against real data)

Bands computed from the eMARC households before any v2 data existed (`results/layer3_v2/validation_bands.json`). Source: `CV`,
`results/layer3_v2/checkpoint_v_report.md` §3.

| Check | v2 | Real (eMARC band) | Result |
|---|---|---|---|
| V1 within-month shape correlation | 0.490 | 0.512 [0.485, 0.537] | pass |
| V2 share of zero-energy days | 0.026 | 0.028 [0.013, 0.045] | pass |
| **V3 household day-to-day persistence (lag-1)** | **0.633** | 0.805 [0.770, 0.847] | **failed** |
| V4 weekend/weekday ratio | 1.027 | 1.019 [1.008, 1.038] | pass |
| V5 energy vs temperature anomaly r | 0.148 | 0.154 [0.098, 0.213] | pass |
| **V6 load-duration shape vs Delhi SLDC 2024-25** (mean \|Δ % time\|) | **11.87** | rule: ≤ v1's 3.35 | **failed** |

**Decided after the results (owner, 2026-11-20):** the data model was **not** changed. V3 is reported as the measured cost of
the Z10 day-selection rule (consecutive simulated days usually come from different source days). V6 was reclassified as
descriptive, because the SLDC curve is system-level, not residential. A descriptive check added after the results shows that
the household-level shortfall does not carry over to DT level: the DT daily-energy lag-1 correlation is 0.981 (median over
DTs) on v2 against 0.946 on v1 (`results/layer3_v2/checkpoint_v_report.md`, "Failures").

### 3.3 Construction facts (they explain most results)

1. **One protective device on the HV feeder.** One relay at the feeder head clears every HV fault and interrupts every DT, so HV
   fault detection is saturated. The fault engine's value lies in type, zone, pre-clearing detection and one alert per fault.
2. **Identical twins.** 56 source households feed 5,824 simulated ones: 61.9 % of household-days have an identical curve on the
   same DT (`results/layer3_v2/checkpoint_v_report.md` §7). Any method that compares a household with copies of its own source
   cheats; the twin rule excludes same-source households wherever peers are used (decision D3). The exclusion removes a
   simulation artefact, not information a utility would have.
3. **No LV wires in the power flow.** DT meters sit on the LV side; LV loss λ can only be swept, never tuned. The Phase 3 LV
   overlay is a protection and outage-mapping topology only: it carries no current and no voltage drop.
4. **Fixed meter error.** Each meter has one fixed gain within its accuracy class (consumer 1.0, DT and head 0.5S).
5. **Consumer-meter limits.** Consumer meters log events only after utility-set persistence times (IS 15959-2), so they cannot
   capture sub-second dips; fault typing stays with the head and DT bursts. All 5,824 consumer meters are single phase and push
   only Last Gasp and First Breath (IS 15959-2 Table 10; `results/final/checkpoint_2_report.md` §3 item 1).
6. **Outages are given, not simulated in the energy data.** No outage appears in the frozen energy data; Last Gasp and First
   Breath exist only for given outages (feeder-wide after each HV fault, and LV-overlay outages), with swept durations.
7. **Every consumer reports exactly its DT's phase voltage** (no LV drop), so voltages would reveal a consumer's phase
   perfectly. No engine may infer phase from voltage (owner decision, Checkpoint 2 item 7), and voltage events are excluded
   from every claim (at the declared 230 V they fire for most of the year as an artefact; `results/final/phase2_voltage_event_count.json`).

---

## 4. Engines

### 4.1 Fault engine (HV faults; head and DT meter bursts)

**Method** (`src/analytics/fault_engine.py`, rule-based). Reads the fault bursts of the feeder-head and DT meters; classifies
dips and interruptions per IS 17036 (Tables 12–13) and detects a fault from the per-phase current rise ρ (peak current over the
pre-event mean) against ρ*; merges detections into one event per fault, types it from the head burst (3PH, LL, LLG, LG) and
locates the zone from the dip pattern of the DT meters under a common upstream node.

**Protocol.** Parameters tuned on the tuning half of the 200 HV events (100 faults, 100 quiet windows) and frozen in
`config/layer3_params_v2.yaml` (commit `8298b96`); test half run once (`64692b8`). v2 values: ρ* 2.00 (v1 1.70), coincidence 1,
balance tolerance 0.10, δ 1.75 pp.

| Metric | v2 | v1 | Source key (`F2`; v1 `F1`) |
|---|---|---|---|
| Detection recall | 100/100 [0.963, 1.000] | 100/100 [0.963, 1.000] | `detection.recall` |
| Quiet windows with an alarm | 0/100 [0.000, 0.037] | 0/100 | `detection.quiet_windows_with_alarm` |
| Faults with more than one alert | 0 | 0 | `detection.faults_with_more_than_one_alert` |
| Type, 4 classes | 90/100 [0.826, 0.945] | 91/100 [0.838, 0.952] | `type.accuracy_4class` |
| Type, LL and LLG merged | 100/100 [0.963, 1.000] | 100/100 | `type.accuracy_merged_two_phase` |
| **Zone** | **91/100 [0.838, 0.952]** | 85/100 [0.767, 0.907] | `zone.accuracy` |
| Zone, deepest-DT baseline | 67/100 [0.573, 0.754] | 70/100 [0.604, 0.781] | `zone.baseline_deepest_dt_accuracy` |
| Zone, engine − baseline (paired bootstrap over faults; after results, descriptive) | +0.24 [0.14, 0.34], McNemar p 3.9e-5 | – | `IA` `fault_zone` |
| No-dip faults detected | 11/11 [0.741, 1.000] (flat threshold 3/11) | 11/11 | `no_dip.detected` |
| Detected before the breaker clears | 100/100 | 100/100 | `addendum_g.detected_before_breaker_clears` |
| ρ margin (smallest no-dip head ρ against ρ*) | 2.327 against 2.00 | 1.768 against 1.70 | `addendum_g.rho_margin` |
| 2024 stream, false dip / DT unbalance alarms | 0 / 0 | 0 / 12 | `stream_2024.*` |

**Can claim (v2).** Every test fault detected with no false alarm in 100 quiet windows and exactly one alert per fault;
detection before the breaker in 100/100, including 11/11 no-dip faults; type 90 % (100 % with LL/LLG merged); zone 91 % against
67 % for "deepest DT that dipped".

**Cannot claim.** Detection skill beyond a saturated task (construction fact 1); zone behaviour with sectionalising devices,
other relay settings or other networks; location finer than bus level; any consumer-meter contribution (fact 5). The ρ* change
from 1.70 to 2.00 is a re-tune for the lighter v2 load, not a model improvement.

**Negative or limiting results.** All 9 zone errors on v2 are upstream (`F2` `zone.error_direction`). Telemetry carries
magnitudes only, so LL and LLG are partly confused. The event set has no nuisance events (motor starting, switching), so false
alarms are untested against them.

### 4.2 LV outage location from consumer meters (Phase 3; dataset v2 only)

**Design (owner decision 2026-12-01, "GO via an LV overlay").** With no LV network, consumer Last Gasp adds nothing over the DT
meter's own. The overlay adds BSES feeder pillars (GN101-03-SP-17-01 Cl. 4) with IS 13703 gG fuses (Siemens 3NA data as
representative links): 102 outgoing circuits and 25 incomer devices on the 13 DTs (`results/final/phase3_design_gate.md`). An LV
fault darkens one circuit, or one phase of it, while the DT meter stays energised; the consumer meters' pushes then name the
operated device. Coordination with the head relay passed at all 13 DTs (tightest spare 0.441 s; the EF element sees no LV fault
through Dyn11). Selectivity was proven for 100/250 A and for 250/400 A at 230 V; where it is not proven (250/400 A at 400 V,
250/250 A) the operating device is swept (`results/final/phase3_gate_addendum.json`).

**Engine.** Groups Last Gasp pushes in a 30 s window, maps meters to circuits through the utility GIS (no phase; swept GIS
error 0–20 %, nominal 5 % [our choice]), and names feeder / DT / incomer / circuit / circuit + phase. Only pushed events,
event-log reads, the GIS and the day's HES reachability are evidence; energy, voltage and read success are not.

**Protocol.** Event set (1,800 LV draws, 100 DT failures, the 200 HV events) split by event before any engine run (`2fbb904`);
settings and phase groups tuned on the tune half and frozen with the pre-registration (`83c29cc`); test half opened once
(2026-12-01, `ca103c6`). 49 pre-registered sweep members, all reported.

| Level (nominal, test half, n = 869 LV-protection outages) | Engine | Customer calls | DT meter (generous) | Source (`P3` `members.nominal.…`) |
|---|---|---|---|---|
| DT | 0.988 [0.979, 0.994] | 0.639 [0.606, 0.670] | 1.000 [0.996, 1.000] | `{engine,call_baseline,dt_baseline}.hierarchical.dt` |
| Circuit | 0.977 [0.965, 0.985] | 0.564 [0.531, 0.596] | 0 | `….hierarchical.circuit` |
| **Device + phase (primary)** | **0.933 [0.915, 0.948]** | 0.079 [0.063, 0.099] | **0** (by construction) | `….primary_accuracy` |
| Extent, mean Jaccard | 0.935 [0.926, 0.943] | 0.289 [0.269, 0.309] | – | `….extent_jaccard_mean` |
| Time to locate, median / p95 (correct only) | 36 s / 36 s | 759 s / 2,474 s | 0 s | `….time_to_locate_s_correct` |
| DT failures (device right) | 50/50 | 38/50 | 50/50 | `….dt_accuracy` |
| Feeder outages recognised | 100/100 | 100/100 | 100/100 | `….feeder_accuracy` |
| Predicted operations / false | 1,137 / 128 | – | – | `predicted_ops`, `false_incident_ops` |

Paired with calls on the same 869 outages: circuit level **+0.413 [+0.377, +0.448]** (`engine_vs_calls_accuracy_circuit`);
primary +0.854 [+0.829, +0.878] (`engine_vs_calls_accuracy_primary`); median time −906 s [−949, −838] on the 483 outages both
locate (`time_vs_calls_circuit`). The call model (`p_call` 0.05, mean delay 900 s, window 600 s) is [our choice]; the most
favourable call member (`p_call` 0.2) reaches 0.835 at circuit level and is still at least 8 minutes slower
(`call_sweeps`; `results/final/checkpoint_3_report.md` §2).

**Can claim.** On this overlay, consumer pushes name the operated LV device and its phase in 93.3 % of LV-protection outages,
where the DT meter can name neither (0 by construction) and customer calls name the phase only by accident (0.079). The engine
names all 50 DT failures even with every DT Last Gasp lost.

**Cannot claim.** Anything about real LV networks: outages are given, fault position within a circuit is not modelled,
selectivity is swept where unproven, LV fault statistics are [our choice] grids, the GIS error is swept, fuse data are from the
1993 IS 13703-1 edition with Siemens tables. The time advantage over calls rests on an unsourced call model, and time-to-locate
has no jitter at nominal (median = p95). No outage-duration claim.

**Negative results, stated plainly.**
- **Phase-group learning hurt out of sample.** Groups off: 0.965 [0.951, 0.976]; groups on − off **−0.032 [−0.045, −0.021]**,
  McNemar 0/28 (`groups_vs_no_groups_primary`). Cause: the groups were learned and scored on the same tune half, so tuning could
  not show the harm. The frozen engine (groups on, 0.933) stays the result of record; groups-off is a descriptive ablation.
  **Recommendation: drop group learning.**
- **False operations** follow the GIS error almost one for one: 4 at 0 %, 128 at 5 %, 601 at 20 %; with 3 push attempts the
  retries land outside the 30 s window and false operations reach 4,937 at loss 0.5 while the primary stays near 0.93. An
  operator would see repeated or spurious alarms that the primary does not show.
- **All 10 misses** are one phase-b meter per dt_675 P3 circuit, below θ_part = 0.05 (dataset v2's phase imbalance at dt_675).
- **Five three-phase incomer operations** at single-incomer DTs are named as DT failures (0/5); only the absence of the DT
  meter's own Last Gasp would separate them (future work).
- **Log-confirmed decisions** were not better at nominal (0.932 against 0.933); they matter under heavy loss (0.911 against 0.690
  at loss 0.5 with one attempt).

### 4.3 Theft engine (balances and per-customer detection)

**Methods.** (a) Energy balances at feeder and DT level, netted for estimated technical loss and offline meters (λ swept);
(b) Stage 5 per-customer detector: Jokar SVM with monthly update, leave-one-attack-out; (c) Phase 4b method C1: a step in the
household's daily energy relative to its DT peers (same-source twins excluded), Welch t over the whole segment.

**Protocol.** Stage 5: detector tuned on January–June, tested once on July–December (`3d477f3`, `5ba8fae`). Phase 4a: the
engine reads consumer data from the Phase 2 head-end path; equality with Stage 5 proven by input hashes and a key-by-key balance
re-run (`6f90766`). Phase 4b: injection 3 drawn and sealed before any development (`d1d962f`, streams `theft.pick/v2_inj3`,
`theft.attack/v2_inj3`); 43 configurations developed on the v2 development draw only; C1 selected out of sample (nested
estimate 0.438 [0.349, 0.681]) and frozen with the pre-registration (`56edd6f`); injection 3 labels opened once
(2026-12-02, `8efe42d`).

**Balances (Stage 5, v2 against v1).** Source `N2` (v1 `N1`).

| Metric | v2 | v1 | Key |
|---|---|---|---|
| Annual bottom-up theft estimate vs truth (h1–h4) | 171.90 vs 169.78 MWh (+1.2 %) | 283.04 vs 275.74 MWh | `balance.annual_mwh.year.*` |
| Un-netted balance (C) | 397.57 MWh | 666.42 MWh | `…un_netted_C` |
| Jul–Dec feeder-day bias / MAE (mean truth) | +5.21 [3.37, 7.32] / 9.20 [7.40, 11.40] kWh (682 kWh) | +21.38 / 23.96 kWh (1,105 kWh) | `balance.feeder.jul_dec_test.bottom_up_primary`; intervals `IA` `balance` |
| Jul–Dec DT-day bias / MAE, λ = 0 | +0.40 [0.25, 0.56] / 7.89 [7.16, 8.72] kWh (52.5 kWh) | +1.64 / 11.86 kWh (85.0 kWh) | `balance.dt.jul_dec_test.netted_lambda_0.all_dt_days` |
| Annual estimate at 0.7 / 2 / 5 % offline | 171.43 / 171.35 / 171.84 MWh | – | `results/layer3_v2/ntl/offline_sweep/summary.json` |

**Per-customer detection.**

| Metric (h1–h4, leave-one-attack-out) | Phase 4b C1 (injection 3) | Stage 5 Jokar (injection 3, baseline) | Stage 5 Jokar (v2 dev. draw, Jul–Dec) | v1 Jokar (inj. 2) |
|---|---|---|---|---|
| **Macro AP** | **0.408 [0.328, 0.640]** | 0.242 [0.202, 0.315] | 0.254 [0.202, 0.343] | 0.021 |
| Difference C1 − baseline (cluster bootstrap, 56 source groups, paired) | **+0.166 [+0.062, +0.383]** | – | – | – |
| Precision at 1 % monthly budget | 0.299 [0.232, 0.536] | 0.302 [0.257, 0.352] | 0.299 [0.265, 0.363] | 0.013 |
| Distinct thieves found at 1 % | **105** | **210** | – | – |
| Inspections per distinct thief | 12.3 [7.4, 15.6] | 6.2 [5.7, 7.0] | – | – |
| Recall at precision 0.5, macro | 0.348 [0.263, 0.623] | 0.195 [0.145, 0.273] | – | – |
| Pooled AP (after results, descriptive) | 0.411 [0.323, 0.641] | 0.157 [0.117, 0.222] | 0.196 [0.137, 0.290] | – |
| Honest-day flag rate | (a) 0.711 % of honest household-days on a list | (b) 38.19 % of honest days flagged | 0.382 | 0.449 |
| Source | `P4` `main_table_by_lambda_true_pct.0.method.*`, `…minus_baseline.*`; `P4p` | `P4` `baseline.*`; `P4p` | `N2` `jokar.update.*`; `IA` `detector` | `N1` `jokar.*` |

Stage 5 macro and pooled precision/recall on the development draw, side by side (owner instruction): macro P 0.471 / R 0.156,
pooled P 0.333 [0.190, 0.746] / R 0.152 [0.112, 0.198]. The macro averages four folds that flagged 1, 125, 15 and 15
households, so it is carried by the three small folds, and the pooled value by h2 (`N2` `jokar.update.ungated.per_fold`;
`results/layer3_v2/checkpoint_5_report.md` §4.3). Zheng's CNN on real SGCC labels (v1, not re-run): AUC 0.767 (0.759–0.773
over three seeds) against 0.782 reported (`results/layer3/sgcc_full/summary.json`).

**Can claim.** Balances recover the year's theft energy within 1.2 % and stay within 1.2 % at 0.7–5 % offline households;
DT-day balance correlation 0.945 with truth. C1 ranks h1–h4 thieves better than the frozen Stage 5 detector (+0.166 macro AP,
interval above zero). Both detectors rank far above the 0.0125 prevalence.

**Cannot claim.** A better inspection list: at the 1 % monthly budget C1's precision equals the baseline's and it finds half as
many distinct thieves, because the same households stay at the top of successive monthly lists. A usable fixed operating point
for Stage 5 (38 % of honest days flagged, with a seasonal drift the monthly update does not remove). Anything about real
Indian theft (the attacks are Jokar h1–h6 on Pune-derived loads; the only real-label check is a different method on Chinese
data). A tuned LV loss. Robustness to LV loss for C1: its λ_true 2 % and 4 % rows equal the 0 row only because it does not read
the balance.

**Negative results, stated plainly.**
- **The balance-based candidates lost in development** (C2 at best 0.125 and C2-lin 0.063 against C0 0.254 and C1 0.438; best
  balance ensemble 0.321; `results/final/phase4/phase4b_development.json`). The design's case was that energy stolen behind a
  consumer meter still flows through the DT meter; that did not become a better per-household detector here. Why is not
  established. Consumer-level detection here gains nothing from the DT meter.
- **h2 is C1's weak attack** (AP 0.214 against the baseline's 0.372 on injection 3). The development-only trace finds h2's daily
  energy the noisiest of the four attacks (off-window redrawn daily), which lowers C1's t at the same step size
  (`results/final/phase4/h2_trace_dev.json`).
- **h5 and h6 (tariff shift) are invisible to C1** (AP 0.019 each against 0.314 and 0.404). A deployed system would run both
  detectors side by side, C1 for h1–h4 and Stage 5 for h5–h6, as a design; **no combined score is claimed** or tested.
- The λ_true oddity (balance ensembles score higher with LV loss) is reported, not explained.

### 4.4 Thermal engine (DT hot spot, IS 2026-7)

**Method.** The IS 2026-7 (IEC 60076-7) thermal model run on the DT meters' currents and ERA5 ambient gives the reference
hot-spot trajectory; a day-ahead load forecast (residual LSTM) is pushed through the same equations and compared with
persistence and seasonal-naive forecasts.

**Protocol.** LSTM size selected on April (F2, owner decision D1 applied before any test: candidates with any diverged seed not
selectable; residual 2×64, 0.7785 K; `config/layer3_thermal_params_v2.yaml`, `f1b9b4e`). Tested once on May–December, 244
origins, 8 monthly retrains, 3 seeds (`9510c52`).

| Metric (all 96 steps, `main` parameter set) | v2 | v1 | Source |
|---|---|---|---|
| Persistence RMSE / LSTM (temp.) RMSE | 1.531 / 1.430 K | 1.538 / 1.561 K | `T2`/`T1` `metrics.main.models.*` |
| **Persistence − LSTM(temp.)** | **+0.101 [+0.073, +0.133] K** | −0.023 [−0.112, +0.065] K | `metrics.main.bootstrap` |
| Seasonal naive − LSTM(temp.) | +0.774 [+0.511, +1.037] K | +2.966 [+2.472, +3.440] K | same |
| **LSTM(no temp.) − LSTM(temp.)** | **−0.005 [−0.015, +0.004] K** | not run | same |
| Daily loss-of-life error, persistence − LSTM | +0.00008 [−0.00010, +0.00025] h | −0.0037 [−0.0102, +0.0024] h | same |
| Reference hot-spot events at 98 °C (`main` / `table_e1`) | 0 / 0 | 0 / 47 | `reference` |
| Peak hot spot | 78.35 °C | 95.97 °C | `reference` |

**Can claim.** A small, statistically clear reduction of day-ahead hot-spot error against a strong persistence baseline
(0.10 K of 1.53 K), with seeds that agree (range 0.0085 K).

**Cannot claim.** Any operational benefit: v2 has 0 hot-spot events, so no alarm, lead time or loading decision changes. A
benefit from temperature: the ablation is not better (the interval contains zero), so the gain is not attributable to the
day-D temperature input. A difference in loss-of-life error. Any hot-spot event detection (on v1, with Table E.1's 55 K, the LSTM
detected 17 of 43 events against persistence's 28; `T1` `addendum_i`).

**Negative results, stated plainly.** The temperature ablation is null; all six direct-LSTM candidates were excluded because
16 of 18 seeds diverged; on v1 the LSTM did not beat persistence.

---

## 5. Platform results (Part A: the end-to-end week)

### 5.1 The run

- **Week:** 2024-03-11 to 2024-03-17 of dataset v2. Rule: the ISO week of 2024 with the most v2 HV fault events, ties earliest
  [our choice]. It was recorded in `results/final/progress.json` (`phase_6.week_choice`) before the run.
  - It contains 11 HV faults, 1 quiet window and 276 burst records.
  - It also contains 21 LV-overlay outages (stream `phase6.week`), 3 per day: 7 pillar incomers, 7 whole circuits and 7
    one-phase circuit operations.
  - The truth (`results/final/phase6/week/scenario_2024-03-11.json`) is read only by the analysis.
- **Processes**, each a real OS process on one Windows host (all local):
  - Layer 1: the Modbus meter server (14 physical meters plus the week's fault bursts) and the AMI field process (5,824
    consumer meters; every HV fault interrupts every consumer for 1,800 s, a sweep value as in Phases 2 and 5).
  - Layer 2: the gateway, the head-end system (HES), Mosquitto and the listener.
  - Layer 3: the live runner (`scripts/run_live_runner.py`).
  - Layer 4: the dashboard stub.
  - Measurement only: a tap subscribed to `sg/#`.
- **Replay:** 900×. Wall time 744.6 s for 7 simulated days (`W6` `wall_s`). Exit 0, no timeout.
- **Host load.** The owner set the rule before the run. Two earlier attempts aborted on the script's own idle check before
  starting anything (baselines 14.0 % and 17.4 %; `progress.json` `phase_6.measured_run`).
  - The owner then stopped Windows Search, excluded the repository from Defender scanning, set the best-performance power
    plan and closed the IDE.
  - Gating sample 21.1 %, then 5.7 % two minutes later.
  - **The run's own baseline before any process started: 7.8 % mean CPU** (max 35.5 %; `W6`
    `host_cpu_total_pct.idle_baseline_before`). It is under the 10 % limit, so no background-load label applies.
  - During the run the platform itself loaded the host: mean 26.2 %, p95 73.5 %, max 91.6 % (`host_cpu_total_pct`).
- **Code:** commit `12b8d32` (full suite 846 passed). Analysis: `scripts/phase6_analyse.py`, giving `W6`.
- **Raw files** in `results/final/phase6/live_week/`, all committed (owner decision, 2026-12-10): `run.json`, `alerts.jsonl`,
  `cpu.csv`, `live_state.json`, `tap_counts.json`, `tap.jsonl.gz` (10.4 MB; SHA-256 in `progress.json`) and `logs/` (the
  `*.log` files were added with `git add -f` because the repository ignores `*.log`). With them the analysis can be re-run.

### 5.2 Completeness: every message accounted for

| Stream | Expected | On the broker (raw) | Validated | Rejected / DLQ | Key (`W6` `completeness.…`) |
|---|---|---|---|---|---|
| Physical-meter telemetry (23 polled points × 672 steps) | 15,456 | 15,456 | 15,456 unique, 0 duplicates, 0 quality flags | 0 / 0 | `telemetry` |
| Fault bursts (12 events × 23 points) | 276 | 276 | 276 | 0 / 0 | `bursts` |
| Consumer event pushes | 130,886 generated, 0 lost | 130,886 | 130,886 | 0 / 0 | `ami.expected_pushes`, `ami.validated` |
| Profile bulk reads (13 groups × 24 × 7) | 2,184 | 2,184 | 2,184 | 0 / 0 | `ami.expected_by_schedule` |
| Daily energy reads (13 groups × 7) | 91 | 91 | 91 | 0 / 0 | same |
| Event-log reads | 40,340 meter-days with entries | 40,385 | 40,385 | 0 / 0 | `ami.expected_eventlog_reads_meter_days` |

- Listener totals:
  - physical path: 15,732 received, 15,456 + 276 accepted, 0 rejected, DLQ 0;
  - AMI path: 173,546 received, all accepted, 0 rejected, DLQ 0;
  - hub: 189,278 documents published, no subscriber, so no hub drop;
  - gateway: `buffer_dropped` 0, no "missed" or "buffer full" log line.
  Keys: `listener_stats`, `listener_ami_stats`, `gateway_status_last`, `gateway_log`.
- **The 45 extra event-log documents are not duplicates.** Every (meter, read time) pair is unique, and raw equals validated.
  - The analysis expects one document per meter and calendar day with entries. The HES reads each meter's new entries once
    per 96 blocks of its own clock.
  - A meter whose entries for one day are split across two reads therefore yields one extra document. This is the likely
    cause. **I did not verify it** against the field process's clock.
  - Almost every meter has log entries every day. These are the over-voltage entries that fire as an artefact at the 230 V
    base (Checkpoint 2 decision 6). They are excluded from every claim; the live LV engine reads pushes only.
- The live runner processed 9,408 physical-meter readings (14 meters × 672), 168 bursts, 130,886 pushes and 2,275 bulk
  batches with **0 errors** (`runner`).

### 5.3 Every alert matched to its scenario event

| | Result | Key (`W6`) |
|---|---|---|
| HV faults alerted | **11/11**, each with one `detected` and one `classified` stage; 0 alerts without a fault; 0 in the quiet window | `faults` |
| Live = batch (type, zone) | **11/11** | `faults.live_equals_batch` |
| Feeder-wide Last Gasp storms recognised | 11/11, each matched to its fault | `lv_outages.feeder_alerts_matched_to_faults` |
| LV outages alerted | **21/21** | `lv_outages.scenario_outages_alerted` |
| LV outages with the device (and partial flag) right | **18/21** | `lv_outages.device_named_correctly` |
| Extra (false) LV operations | 7, each partial with 1–2 dark meters | `lv_outages.extra_operations` |
| Hot-spot alerts | 0, as expected: no DT approaches a limit on dataset v2 | `hotspot_alerts` |
| Alert stages seen by the stub | 61/61 | `stub_probe` |

- **Live = batch.** 11/11 (`faults.live_equals_batch`: 11 compared, 11 equal, no differences).
  - The first analysis run reported 10/11. It matched the batch event on the live alert id, which carries the *first alarm's*
    onset. For `fault-1710231826500` (2024-03-12 13:53, event 39) that is 13:53:46.500 (m11), while the batch event's onset is
    13:53:45.380. The batch engine on the same documents gives SLG, zone A, as the live engine did. Checkpoint 5 (stub)
    recorded this id rule as deviation 1.
  - Fixed at the final checkpoint (owner decision, 2026-12-10): `scripts/phase6_analyse.py` now matches on the classified
    alert's event onset (`event_onset_ms`), and the analysis was regenerated from the same run files, with no new run. Against
    the first output only `live_equals_batch` and the new `event_onset_ms` key differ; every other number is identical.
- **The three LV outages not named exactly**, each explained from the stored data:
  - **Two pillar-incomer operations named as DT outages:** dt_652_1 on 03-13 and dt_611_1 on 03-16. These DTs have a single
    pillar with a single incomer, so a three-phase incomer operation darkens exactly the DT's consumers. This is the
    structural case of Checkpoint 3 (0 of 5 told apart); only the absence of the DT meter's own Last Gasp would separate them
    (future work).
  - **dt_645_1/P1/S1/C2** (three-phase, 66 dark meters) was named as the right circuit but as a partial operation:
    - c04510 and c05465 were offline that day (V-b mask: `metered_kwh` NaN in `household_daily.parquet`), so they recorded
      nothing (Checkpoint 2 decision 2);
    - of the 64 pushes, the GIS maps 60 to C2, and it maps 68 meters to C2 in all;
    - coverage was therefore 60/68 = 0.882, below θ_full = 0.9 (`config/lv_outage_params_v2.yaml`).
- **The seven extra operations** are one- or two-meter partials on neighbouring circuits of a DT with a real outage. This is the
  GIS-error behaviour behind "1,137 predicted, 128 false" in Checkpoint 3. Of the 28 non-feeder LV alerts this week, 21 are
  true and 7 are false.

### 5.4 Latency per hop (wall clock, ms; median / p95 / max)

Stamps come from the documents themselves (`t_poll_utc`, `t_pub_utc`, `ingest.t_recv_utc`, `t_field_utc`, `t_recv_hes_utc`,
`t_read_utc`). The validated-topic time is the tap's arrival time, so it includes one broker delivery to the tap. All processes
share one clock.

**Normal traffic (physical meters and bulk reads).** The physical-meter rows include the minutes when storms queue in the
listener; they are not split by storm.

| Path | Hop 1 | Hop 2 | Hop 3 | Total | Key (`W6` `hops.…`) |
|---|---|---|---|---|---|
| Telemetry, 15,456 | gateway poll → publish 8 / 12 / 41 | broker → listener 2 / 350 / 1,182 | listener → validated topic 2 / 808 / 1,594 | poll → validated **12 / 1,274 / 2,594** | `telemetry` |
| Fault bursts, 276 | meter write → poll 153 / 280 / 302; poll → publish 28 / 36 / 40 | broker → listener 161 / 892 / 933 | listener → validated 676 / 1,557 / 1,581 | write → validated **924 / 2,611 / 2,657** | `bursts` |
| Profile bulk reads, 2,184 (40.5 kB each) | HES read → publish 45 / 2,129 / 3,571 | broker → listener 25 / 519 / 957 | listener → validated 15 / 1,086 / 1,499 | read → validated **84 / 3,417 / 5,878** | `ami_profile_bulk` |
| Daily bulk reads, 91 (24.2 kB) | 60 / 70 / 71 | 43 / 91 / 101 | 16 / 34 / 52 | **119 / 183 / 190** | `ami_daily_bulk` |

**Consumer event pushes: Last Gasp storms reported separately.** A "storm" is a push group of at least 1,000 meters with the
same meter clock and bit: the feeder-wide outage after each HV fault.

| Pushes | Field → HES | HES receive → publish | Broker → listener | Listener → validated | Total field → validated | Key (`W6` `hops.pushes.…`) |
|---|---|---|---|---|---|---|
| Normal (LV outages), 4,376 | 0.3 / 0.7 / 61 | 40 / 1,791 / 4,261 | 11 / 748 / 784 | 9 / 1,405 / 1,499 | **60 / 3,966 / 6,488** | `normal (LV outage)` |
| Storm (feeder-wide), 126,510 | 0.3 / 4.2 / 495 | 2,101 / 3,540 / 4,301 | 370 / 997 / 1,184 | 750 / 1,414 / 1,627 | **3,243 / 5,714 / 6,609** | `storm (feeder-wide)` |
| Storm, Last Gasp only (63,255) | | | | | 2,069 / 3,839 / 4,728 | `….total_last_gasp` |

The normal pushes' p95 is high because some LV outages fell while a storm was still draining. For example, a fault's First
Breath storm arrives 1,800 simulated seconds (2 s wall) after its Last Gasp storm. Broker throughput over the run: 378,642
messages (raw and validated counted separately), mean 522/s, **peak 4,635/s** (`broker_rate`).

### 5.5 Latency per alert

| Alert | n | Measure | Median / p95 / max | Key (`W6`) |
|---|---|---|---|---|
| Fault `detected` | 11 | gateway poll → alert | **855 / 2,230 / 2,275 ms** | `faults.alert_chain_ms.total_poll_to_alert` |
| | | meter write → alert | 985 / 2,321 / 2,427 ms | `….total_meter_write_to_alert` |
| | | validated topic → alert (engine) | 1.1 / 1.3 / 1.3 ms | `….validated_topic_to_alert` |
| | | alert → stub feed | 51 / 82 / 86 ms | `….alert_to_stub_feed` |
| Fault `classified` | 11 | after `detected` (fixed 3.0 s wall settle) | 3.2 / 5.8 / 8.4 s | `faults.classified_after_detected_s` |
| LV outage `located`, normal | 21 incidents | first field push → alert | 1.66 / 4.91 / 8.13 s | `lv_chain.normal.first_field_to_alert_s` |
| | | last validated push → alert (fixed 1.5 s wall settle) | 1.60 / 1.70 / 1.74 s | `lv_chain.normal.last_validated_to_alert_s` |
| LV feeder-wide, storm | 11 incidents (63,255 pushes) | first field push → alert | 6.58 / 7.37 / 7.41 s | `lv_chain.storm.first_field_to_alert_s` |
| | | first push → last push validated | 4.91 / 5.70 / 5.78 s | `lv_chain.storm.field_first_to_last_validated_s` |
| Any alert stage → visible on the stub | 61 | | 65 / 94 / 104 ms | `stub_probe.lag_ms` |

**Fault latency against the Evaluation Plan target** (`docs/Evaluation_Plan.md` §1: processing latency, `t_poll_utc` →
engine alert, p99 ≤ 1 s at 900×):
- **State both, keep the target (owner decision, 2026-12-10).**
  - **The fault path alone**, with no consumer events in flight: about 10 ms poll → alert (the two faults with no push in
    flight), of which the engine is about 1 ms. Dataset v1 met the target on this path (p99 51.6 ms at 900×, Checkpoint 1).
  - **The full platform with consumer meters**: median 855 ms, p95 2,230 ms, maximum 2,275 ms over 11 faults. **The target is
    not met**, because each HV fault's 5,824-meter Last Gasp storm queues with the fault burst. With n = 11 the p99 is close to
    the maximum.
- **The cause is measured, not inferred.** Each HV fault interrupts all 5,824 consumers, so its burst reaches the listener
  together with the fault's Last Gasp storm.
  - Nine faults had 704–3,438 consumer pushes validated while their burst was in flight. Their poll → alert latency was
    0.51–2.28 s, almost all of it in the two listener hops.
  - Two faults (2024-03-14 22:22 and 2024-03-17 02:34) had none in flight. Their latency was 10 ms.
  - The engine itself takes about 1 ms.
  - Counts from `tap.jsonl.gz`, computed on 2026-12-10 for this report; the per-fault latencies are `faults.rows[*].chain_ms`.
- This is the event-storm queueing measured at Checkpoint 2: one-at-a-time QoS 1 stages in the HES and the listener. Checkpoint 2
  decision 4 was "no redesign, report as measured". A batch envelope for event pushes, or a separate listener for the AMI path,
  would be the change. Neither is built here; the owner's future-work item is to prioritise fault bursts over consumer AMI
  events in the listener (section 8, item 13).

**What the live timings are not.**
- They are not the Phase 3 time-to-locate (36 s in simulated time, from the meter model). The live LV alert waits a fixed 1.5 s
  of **wall** time after the last push, and fault classification waits 3.0 s of wall time (`src/analytics/live_alerts.py`
  `settle_s`, a Phase 5 [our choice]). At 900× these are 22.5 and 45 simulated minutes. That is a property of the demo path,
  not of the engines.
- The meter model's timing has no jitter at its nominal setting (power-fail detection, link delay 5 s and loss 0 are
  nominal sweep members), so per-push field timings are not a model of real AMI latency.

### 5.6 Stated limits, carried over

- No log-confirmed re-location live, and no DT-meter Last Gasp on the live path (Checkpoint 5).
- The theft lists on the stub are offline, from the development draw; the theft engine does not run live.
- The timing has no jitter at the meter model's nominal setting.
- **No hot-spot alert is expected on dataset v2, and none occurred.**
- Everything ran on one host with all processes local: no network latency, no real meters, no TLS.

### 5.7 What the week shows

- Every message is accounted for end to end: about 190,000 documents on the validated topics, none lost, rejected or sent to
  the DLQ.
- Every scripted fault and LV outage raised an alert, and every alert reached the stub within about 0.1 s.
- The engines' live results match their batch results.
- The consumer-meter storms that accompany every HV fault delay the fault alert from 10 ms to up to 2.3 s. That is above the
  1 s target, and the cause is in the ingestion path, not the engine.

---

## 6. Limitations (one consolidated list)

| # | Limitation | Where documented |
|---|---|---|
| 1 | One protective device on the HV feeder: fault detection saturated by construction; zone tested on one relay setting and one network | §3.3 fact 1; `results/layer3_v2/checkpoint_5_report.md` §3 |
| 2 | Identical twins: 56 sources for 5,824 households (61.9 % of household-days have a same-DT twin); twin rule applied wherever peers are used; bootstrap over 56 groups makes intervals wide | `checkpoint_v_report.md` §7; `checkpoint_4_report.md` §6 |
| 3 | No LV wires in the power flow: λ swept, never tuned; consumers see the DT terminal voltage | §3.3 fact 3; `docs/Layer3_plan.md` N3 |
| 4 | Fixed meter error (one gain per meter) | §3.3 fact 4 |
| 5 | Consumer meters cannot capture sub-second dips; single-phase meters push only Last Gasp and First Breath | `checkpoint_2_report.md` §3 item 1 |
| 6 | V3 failed (household persistence 0.633 against 0.805) and V6 failed (load-duration 11.87 against ≤ 3.35); data model not changed (after results) | `checkpoint_v_report.md` "Failures" |
| 7 | Pune households stand in for Delhi households; selection on Delhi's temperature anomaly and an SLDC seasonal factor, but the intraday shapes are Pune's | `checkpoint_v_report.md` §1, §3 |
| 8 | Peak timing: v2 peaks late at night (Apr–Jun) and early morning (Jul–Mar); Delhi SLDC peaks in the afternoon Apr–Oct; neither v1 nor v2 matches | `checkpoint_5_report.md` §7 |
| 9 | The SLDC reference is system-level, not residential | `checkpoint_v_report.md` "Failures" |
| 10 | Outages are given, not in the energy data; no restoration model; outage durations are sweeps up to DERC upper bounds | `checkpoint_2_report.md` §3 item 2; `checkpoint_3_report.md` §5 |
| 11 | Offline meters record nothing on an offline day (consistent with the frozen export) | Checkpoint 2 decision 2 |
| 12 | Every consumer-meter setting (thresholds, persistence, power-fail detection, link delay and loss, read schedule) is a sweep or [our choice]; no utility smart-meter specification was obtained | P0 decision D4; `config/ami_events.yaml` |
| 13 | Voltage events are an artefact (consumers report the DT voltage) and excluded; voltage-derived phase forbidden | Checkpoint 2 decisions 6–7 |
| 14 | LV overlay: fault position within a circuit not modelled; selectivity swept where unproven; IS 13703-1:1993 edition with Siemens 3NA tables; LV fault statistics are [our choice] grids; GIS error swept; dt_675 phase imbalance drives all 10 misses | `checkpoint_3_report.md` §5 |
| 15 | Timing model has no jitter at nominal: time-to-locate is a constant per member | `checkpoint_3_report.md` §3 item 6 |
| 16 | Call baseline rests on an unsourced call model | Checkpoint 3 decision 4 |
| 17 | Phase groups and θ settings tuned in-sample; θ optimum on the grid edge | `checkpoint_3_report.md` §3 items 1–2 |
| 18 | Theft attacks are Jokar h1–h6 on Pune-derived loads; C1 assumes a persistent reduction from onset; injection 3 is a new theft draw on the same households, not new consumption data | `checkpoint_4_report.md` §6 |
| 19 | C1 revisits the same households month after month (105 distinct thieves against 210) | `checkpoint_4_report.md` §4 item 1 |
| 20 | Stage 5 detector: 38 % of honest days flagged, seasonal drift not removed by the monthly update | `checkpoint_5_report.md` §4.2 |
| 21 | Thermal: v2 has no hot-spot events, so the alarm function is untested; Δθor and H·g_r are standard values, not nameplate data | `checkpoint_5_report.md` §5; `docs/Evaluation_Plan.md` §3 |
| 22 | Live path: no log-confirmed re-location, no DT-meter Last Gasp; theft lists on the stub are computed offline from the development draw | `checkpoint_5_stub_report.md`; `src/dashboard_stub/INTERFACE.md` §7 |
| 23 | Event storms are slow end to end (several seconds at the validated topic); no redesign, reported as measured | Checkpoint 2 decision 4; section 5 |
| 24 | All platform measurements are on one Windows host with every process local; no network, no real meters | section 5 |
| 25 | The event set has no nuisance events (motor starting, switching); telemetry carries magnitudes only | `docs/Evaluation_Plan.md` §1 |

---

## 7. Deviations from the plans

| Date | Deviation | Before / after results | Where recorded |
|---|---|---|---|
| 2026-11-19 | eMARC source pool of 56 Pune households (other regions excluded: supply-cut signature, no pre-monsoon coverage) | Before | `checkpoint_v_report.md` §10 |
| 2026-11-19 | Holidays folded into the weekend type; LSTM holiday flag dropped | Before | same |
| 2026-11-20 | Day selection by standardised temperature anomaly instead of absolute temperature | Before | same |
| 2026-11-20 | Seasonal calibration from Delhi SLDC FY 2023-24 energy | Before | same |
| 2026-11-20 | Diversity-aware household counts (5,824 instead of 6,928) after DT 652 exceeded 1.5 pu | Before | same |
| 2026-11-20 | V3 and V6 recorded as failed; data model not changed; V6 made descriptive; DT-level lag-1 added | **After** | same |
| 2026-11-30 | F2: stored LSTM selection used with the divergence rule (D1), no retraining | Before any test | `checkpoint_5_report.md` §8 |
| 2026-12-01 | F4 interval addenda (fault zone, balances, detector) on stored outputs | **After**, descriptive | same |
| 2026-12-01 | Detector reported as macro and pooled side by side | **After** | same |
| 2026-12-01 | ESW voltage events not pushed (single-phase meters); event-log catch-up read added | Before | `checkpoint_2_report.md` §6 |
| 2026-12-01 | Event push setup object OBIS 0.4.25.9.0.255 (IS 15959-2 Amendment 1) | Before | P0 decision |
| 2026-12-01 | Consumer voltage base 250 V → 230 V (DERC 2017 Reg. 4(2)(i)(a)) | **After** the Phase 2 voltage count | `checkpoint_2_report.md` §10 |
| 2026-12-01 | Phase 3 changed from feasibility gate to GO via an LV overlay | Before Phase 3 | Checkpoint 2 decision 1 |
| 2026-12-01 | Pillar mapping rule corrected (single type first); A-1 two sections; 630 kVA = B-1 + 2 × C-1; Siemens 3NA as representative links | Before any engine run | `phase3_design_gate.md` §13 |
| 2026-12-01 | θ_spill replaced by n_min | Before | `checkpoint_3_report.md` §6 |
| 2026-12-01 | Groups-off reported as a descriptive ablation; recommendation to drop group learning | **After** | Checkpoint 3 decision 1 |
| 2026-12-02 | 4b pre-open amendment: baseline honest-day rate (b) added to the report code | After scoring, **before** the labels were opened | `checkpoint_4_report.md` §7 |
| 2026-12-02 | Pooled AP and pooled recall intervals added (second read of injection 3 labels) | **After**, descriptive | Checkpoint 4 decision 3 |
| 2026-12-02 | h2 traced on development data | **After**, descriptive | Checkpoint 4 decision 5 |
| 2026-12-02 | Stub screenshots from headless Edge over a DevTools client (Playwright not installed) | Before | `checkpoint_5_stub_report.md` §6 |
| 2026-12-02 | DT alerts on the stub quote the DT class result (50/50) | After the Phase 3 results | Checkpoint 5 (stub) §1 |
| 2026-12-02 | Phase 6 smoke day (2024-03-11 only) run on a busy host (36.4 % baseline); used only to find defects (the state-file `PermissionError`, fixed), not as the measurement | Before the measured run | `results/final/phase6_smoke_results.json`; `progress.json` `phase_6.smoke_run` |
| 2026-12-10 | Week runner given `--out-dir` (keeps the smoke files) and `--max-idle-cpu` (aborts before starting anything on a busy host) | Before the measured run | commit `12b8d32` |
| 2026-12-10 | Owner rule for the idle baseline (up to 3 samples 2 minutes apart; ≤ 10 % start; ≤ 15 % with Windows-only load start with a label; else stop), and run started with `--max-idle-cpu 15` under that rule | Before the measured run (two attempts had aborted with nothing started) | `progress.json` `phase_6.measured_run.owner_rule_2026_12_10` |
| 2026-12-10 | Live = batch: the first analysis output said 10/11 (id-keyed matching artefact on event 39). The matching in `scripts/phase6_analyse.py` was fixed and the analysis regenerated from the same run files (no new run): 11/11, all other numbers identical | **After** results; owner decision at the final checkpoint | section 5.3 |
| 2026-12-10 | Final checkpoint cleanup: `demo.py` and `read_meter.py` moved to `scripts/legacy/`; local caches `results/year_2024_preP3/`, `results/year_2024_june/`, `results/faults_2024_preP3/` deleted (git-ignored, referenced by no code, test, config or result file); `README.md` replaced; `LICENSE` (MIT) added; the two tap files and the process logs committed | After results; no result changed | `results/final/phase6_proposals.md` §C3 |
| 2026-12-10 | Per-fault count of pushes in flight, and the offline / GIS check of dt_645_1 C2, computed from the run's files while writing | **After**, descriptive | sections 5.3, 5.5 |

---

## 8. Future work (as named by the owner at each checkpoint, plus items recorded in the reports)

1. **Skip-already-inspected list rule** for the theft inspection list (Checkpoint 4 decision 2).
2. **Absence of DT-meter Last Gasp** as evidence, to separate single-incomer outages from DT failures (Checkpoint 3 decision 2).
3. **Out-of-sample tuning of learned components**, and dropping phase-group learning (Checkpoint 3 decision 1).
4. **C1 and the Stage 5 detector combined by onset month** (they are complementary by onset month; observation only,
   `checkpoint_4_report.md` §4 item 5).
5. **An LV power-flow model** (LV voltage drop and LV losses), which would make λ tunable and consumer voltages informative.
6. Log-confirmed re-location and DT-meter Last Gasp on the live path (Checkpoint 5).
7. A spread estimate for C1 that resists near-zero days, for h2 (`checkpoint_4_report.md` §11 item 5; a method change).
8. Trace of the λ_true oddity in balance ensembles (report only so far).
9. A utility smart-meter specification (event thresholds, persistence, push retries, latency) to replace the swept settings.
10. Sectionalising devices on the HV feeder, to test fault location where detection is not saturated.
11. Nuisance events in the fault event set; a measured 15/30-minute load profile (audit L1-16).
12. Batch envelope for event pushes, if storm latency matters (offered at Checkpoint 2, not adopted).
13. **Prioritise fault bursts over consumer AMI events in the listener** (owner, final checkpoint): a feeder-wide Last Gasp
    storm then no longer delays the fault alert past the 1 s target (section 5.5). A batch envelope for pushes or a separate
    listener for the AMI path would also work.
14. Live settle times in simulated rather than wall time, so the live LV and classification timings track the batch metric.

---

## 9. Reproducibility

**Environment.** Windows, PowerShell, Python venv at `venv\`; Mosquitto at `C:\Program Files\mosquitto\mosquitto.exe` (or
`SG_MOSQUITTO_BIN`). Tests: `venv\Scripts\python -m pytest`: **846 passed**, 0 failed, 783 s on 2026-12-10 before commit
`12b8d32` (597 at P0; 600 after Phase 1; 661 after Phase 2; 689 after Phase 3; 721 after Phase 4; 845 after Phase 5).

**Main commands.**

| Purpose | Command |
|---|---|
| Demo (all processes, one day, stub at http://127.0.0.1:8080) | `venv\Scripts\python scripts\run_demo.py` |
| End-to-end week (Phase 6) | `venv\Scripts\python scripts\build_week_scenario.py`, then `scripts\run_week_phase6.py --out-dir results\final\phase6\live_week`, then `scripts\phase6_analyse.py --live-dir results\final\phase6\live_week` |
| Ingestion benchmark | `venv\Scripts\python scripts\bench_ingestion.py`; AMI: `scripts\bench_ami.py` |
| Fault engine; theft Stage 5; SGCC check | `scripts\run_layer3_fault.py`; `scripts\run_layer3_ntl.py`; `scripts\run_layer3_sgcc_full.py` (stages and arguments as recorded in `results/layer3_v2/progress.json`) |
| LV overlay (Phase 3) | `scripts\lv_overlay_gate.py`, `scripts\run_lv_overlay.py` |
| Theft 4b | `scripts\run_phase4b.py` |
| Thermal | `scripts\run_layer3_thermal.py` |

**Commits of record** (branch `feat/dataset-v2`): dataset v2 `1d3f821`–`7131075`; Stage 5 `8298b96` (D1), `64692b8` (D2),
`a0022bf`–`5ba8fae` (E1–E3), `e779ace` (F1), `f1b9b4e` (F2), `9510c52` (F3), `4d1672d` (F4); Phase 2 `424a8c4`, `b2b51ba`;
Phase 3 `f92da9d`, `2fbb904`, `83c29cc`, `ca103c6`, `2771427`; Phase 4 `6f90766`, `d1d962f`, `e15f1f2`, `56edd6f`, `bf478ba`,
`8efe42d`, `297f3b6`, `6e3dd23`, `0d99185`; Phase 5 `8981c60`, `d3373e9`, `3bfcff3`; Phase 6 `12b8d32` (run code) and the results commit that holds this report
(named in its message and in `progress.json`).

**Frozen configuration files.** `config/dataset_v2.yaml` (data model), `config/layer3_params_v2.yaml` (fault engine),
`config/layer3_ntl_params_v2.yaml` (theft, Stage 5), `config/layer3_ntl_4b_frozen.yaml` (C1), `config/layer3_thermal_params_v2.yaml`
(thermal), `config/lv_outage_params_v2.yaml` (LV location), `config/lv_overlay.yaml`, `config/lv_devices_v2.csv`,
`config/lv_gis_v2.csv`, `config/lv_fuses_is13703.yaml`, `config/lv_fuses_siemens.yaml`, `config/fault_split.yaml`,
`config/relay.yaml`, `config/ami_events.yaml`, `config/ami_map.yaml`, `config/hes.yaml`, `config/consumer_roster_v2.csv`;
v1: `config/layer3_params.yaml`, `config/layer3_ntl_params*.yaml`, `config/layer3_thermal_params.yaml`.

**Random streams** (`src/data_source/config.rng(name)`; each new dataset, injection or event set has its own):
`households.shape`, `households.v2_day`, `households.placement`, `diagnosis.admd/v2`, `sgcc.feeder_pool`, `sgcc.detector_split`,
`meters.household`, `meters.dt`, `meters.feeder_head`, `meters.offline_sweep`, `faults.events`, `unbalance.scenarios`,
`theft.pick/v2`, `theft.attack/v2`, `theft.pick/v2_inj3`, `theft.attack/v2_inj3`, `ami.link/v2`, `lv_overlay.topology/v2`,
`lv_overlay.gis/v2`, `lv_overlay.events/v2`, `lv_overlay.split/v2`, `lv_overlay.link/v2`, `lv_overlay.dtlink/v2`,
`lv_overlay.calls/v2`, `phase4.dev.boot`, `phase4.inj3.boot`, `phase4.rehearsal`, `addenda.f4.*`, `phase5.demo`, `phase6.week`.

**Data sources and licences.** Code: MIT (`LICENSE`, copyright 2026 Krish Yadav). None of the data below is redistributed in
this repository, except the two small Delhi SLDC tables.

| Data | Source | Licence / terms |
|---|---|---|
| Household load (v2) | Prayas (Energy Group) eMARC, Harvard Dataverse doi:10.7910/DVN/YJ5SP1 | CC0 1.0 (`config/dataset_v2.yaml`) |
| Daily consumption and theft labels (v1; SGCC check) | SGCC data set as used by Zheng et al., IEEE TII 2018 | No licence stated by the publishers; released for research with a request to cite Zheng et al. (2018). Not redistributed here. |
| Temperature | ERA5 single levels (Hersbach et al. 2020), Delhi 2024 and Pune 2018–2020 | CC BY 4.0 (Copernicus Climate Change Service). Cite the CDS entry, doi:10.24381/cds.adbb2d47, and attribute C3S. Not redistributed here. |
| Feeder | IEEE PES "IEEE 13 Node Test Feeder" (2004) | Published openly by the IEEE PES Test Feeder Working Group for research use; no separate licence stated. Line data transcribed in `src/data_source/ieee13_data.py` with citation (Kersting 1991/2001). |
| Delhi demand | Delhi SLDC Annual Report 2024-25 | Public annual report; no licence stated. Figures transcribed in `data/delhi_sldc_*.csv` with citation. |
| Standards and regulations | IS 15959, IS 16444, IS 17036, IS 2026-7, IS 1180, IS 13703, NPAG, CEA, DERC 2017, BSES GN101-03-SP-17-01 | in `docs/References/` (local, never committed) |
