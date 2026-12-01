# Checkpoint 2: consumer meters as first-class telemetry (Phase 2)

Date: 2026-12-01. Branch `feat/dataset-v2`, built on `4d1672d`. **[our choice]** marks values or choices without a cited
source. IS 15959 page numbers are PDF pages of `docs/References/IS 15959 Part 2.pdf` (printed page = PDF − 2), read from
the page images on 2026-12-01.

## 1. Outcome

**Done; stopped for your decision on Phase 3.** All 5,824 consumer meters now travel through Layer 2: a Layer 1 AMI field
process serves them, a new head-end system (HES) reads and decodes them, and the listener validates and republishes them
under schema 2.1. Acceptance:

| Check | Result |
|---|---|
| Decoded block energy (Wh) equals the AMI export | **exactly**, every meter and block (5,824 × 96 on the live day; synthetic fleets in the unit tests) |
| Decoded voltage equals the source | within 0.005 V (register quantum V × 100); max difference 0.0 on the real day because the source is rounded the same way |
| Decoded daily energy equals `household_daily.metered_kwh` | **exactly** (float32, NaN for offline days) |
| Existing 14-meter path unchanged | **identical**: `scripts/phase2_regression.py` (baseline written before any code change) gives the same SHA-256 for the five contract files and for 1,344 telemetry + 28 burst documents of dataset v2, 2024-01-01 |
| Live tests on real processes | 5 passed (Mosquitto, AMI field process, HES, listener; nominal run and a 20 % push-loss run) |
| Throughput at the operating speed | measured, §4; **not** a pass/fail check |

Commits and test counts: see §9 (filled when committed).

## 2. What was built

Reuse first. Nothing that worked was rewritten; existing files received additive edits only.

| Layer | New file | Reuses |
|---|---|---|
| 1 | `src/data_source/consumer_meters.py` (fleet, event log, push, field network) | the AMI export, `household_daily`, the DT LV voltage rows of `meter_frame_metered`, `config.rng` |
| 1 | `src/data_source/ami_field.py`, `scripts/run_ami_field.py` (TCP field process) | the replay-clock pattern of `meter_server` |
| 2 | `src/ingestion/ami_wire.py`, `ami_map.py` (frame codec, data-model map, roster) | the register-map idea (`config/register_map.yaml`) |
| 2 | `src/ingestion/hes.py` (head-end system) | gateway `DropOldestBuffer`, `OutMessage`, backoff, MQTT loop pattern |
| 2 | `src/ingestion/listener/ami_validation.py` | `Rejected`, DLQ, TelemetryHub, `Outbound` |
| config | `ami_map.yaml`, `ami_events.yaml`, `hes.yaml`, `consumer_roster_v2.csv`, `schemas/ami_v2_1.json` | |
| batch | `offline_pipeline.OfflineAmi` (+ `ami_blocks_from_docs`, `ami_daily_from_docs`) | the existing composition pattern |

Additive edits to existing files: `schema.py` (4 new message models; `SUPPORTED_SCHEMA_VERSIONS` = {2.0, 2.1}; every 2.0 model
and `schemas/telemetry_v2.json` untouched), `topics.py` (AMI topics, parse branch), `listener/service.py`, `api.py`,
`mqtt_client.py`, `config.py` (AMI path off unless `SG_AMI_ROSTER_FILE` is set), `devstack.py`, `leakage.py`
(`consumer_meters`, `ami_field` added to `LABEL_MODULES`: they read the placement and fault tables; engines must not import them).

**Design as decided (D5).** Layer 1 AMI field process → TCP frames → Layer 2 HES → MQTT → listener. Block-load profiles move as
**scheduled bulk reads** (one `AmiProfileBatch` per DT group per read, hourly [our choice]); the day's energy is one
`AmiDailyBatch` per group after midnight; events are **pushed individually** (`AmiEventPush`); an event-log catch-up read
once a day yields `AmiEventLog` per meter. Topics: `sg/v2/{feeder}/ami/{group|meter}/{profile|daily|event|eventlog}` and
`.../validated_ami_{kind}/{group|meter}`. Values are never altered; impossible values are flagged `SUSPECT_RANGE` and kept.

**IS 15959-2 alignment (verified on the page images).**

| Item | Where | Used as |
|---|---|---|
| Block load profile 1.0.99.1.0.255; average voltage 1.0.12.27.0.255; block energy 1.0.1.29.0.255 | Cl. 12, Table A2, PDF p. 11 | profile content; block stamped at the **end** of its period (note 7) |
| Daily load profile 1.0.99.2.0.255, cumulative energy 1.0.1.8.0.255 at midnight | Cl. 13, Table A3, PDF p. 11 | daily energy (carried as the day's float32, see §5 item 6) |
| Event push: device id, push setup id, clock, ESW; ESW 0.0.94.91.18.255 | Cl. 6.1.5, Tables 8, 9, PDF p. 7 | push content; setup object **0.4.25.9.0.255** per Amendment No. 1, PDF p. 24 |
| Event Status Word bits | Table 10, PDF p. 7 | bits 85 Last Gasp, 86 First Breath pushed |
| Event log 20 power ON/OFF + 50 others | Cl. 15, PDF p. 12 | ring buffers |
| Voltage events 7–10 (over/low), power failure 101/102 | Tables A18, A20, PDF p. 18 | log entries; A20 note 3: time and event id only |
| Event capture time format HH:MM | Table A25 note 4, PDF p. 19 | log entries at minute resolution; pushes carry the clock with seconds |

## 3. Findings you should know (said plainly)

1. **Table 10 puts the voltage bits (0–5: phase voltage missing, over, low, unbalance) under "Three phase meter".** A single-phase
   meter has bit 51 (earth loading) and the common bits 81–87. All 5,824 consumer meters are single phase, so **the brief's
   "phase voltage missing, low voltage" ESW events cannot be pushed by them**. Over- and low-voltage are logged (Table A18, note 1:
   "generally recorded in consumer meters") and reach the head-end by the event-log read. The pushed set is Last Gasp and First Breath.
2. **No outage exists in the data, so there are no natural Last Gasp or First Breath events.** The fault model has no restoration
   (`faults.py`: "No auto-reclose"; the 15-min frames never show an interruption). Consumer power-failure events therefore exist
   only when an outage is *given*: one feeder-head outage per cleared fault (the single relay interrupts every DT), with a
   **duration that is a sweep value**. The year energy profile stays frozen and shows no interruption during such an outage (stated limit).
3. **(Superseded by section 10 item 6: the 250 V base was wrong; at the declared 230 V the over-voltage events fire for most of the year, as an artefact.)** **No natural voltage events either.** DT LV phase voltages on dataset v2 lie in 238–258 V (mean 252 V); at ±10 % (nominal sweep
   member) or ±6 % thresholds on a 250 V base nothing fires. The path is exercised on synthetic runs and at tight thresholds (±3 %).
4. **Event storms are slow end to end.** One feeder-head outage makes all 5,824 meters push Last Gasp (and later First Breath):
   11,554 pushes for one day with one outage. See §4: they take about 60 s to reach the validated topic, and they delay the
   profile reads queued behind them. I did not change the design; a batch envelope for events is offered in §7.
5. **A bug found and fixed during live testing (before any result was used):** the HES capped its simulated clock at the window
   end and then subtracted a read margin, so it never read the last blocks or the day's energy. Fixed (margin before cap);
   the live tests now check the complete day.
6. **A second clock bug fixed (found by a live-test run under machine load):** if the HES connected during the field process's start
   delay it treated the replay as already running and ran ahead of it by up to `start_delay x speed`, so its reads came back short and were
   re-issued as many small batches (1,157 instead of 312). The HELLO now carries `start_in_s` and the HES holds its clock at t0 until then.
   A short or failed read is always re-issued, so no data were lost either way; the live test now asserts "at least 312 batches, every
   value equal" rather than exactly 312.
7. **A test race fixed:** the live tests first waited on the listener's accept counter, but the validated republish trails it.
   They now wait on what the recorder received.
8. Meter `c`-ids are `c` + the household number (`hh_00001` → `c00001`). The roster (`config/consumer_roster_v2.csv`) has meter,
   household, DT and bus, **no LV phase** (your 27 Oct decision); a meter's phase is only its own wiring in Layer 1.

## 4. Throughput (reported, no budget asserted)

`scripts/bench_ami.py --speed 900 --start 2024-01-01 --end 2024-01-01`, outage after the day's fault, nominal link
(5 s delay, no loss), hourly profile reads. Source: `results/final/phase2_throughput_900x_1day.json`. Real processes on this
Windows machine (the same machine ran all processes and the recorder).

| Message kind | Messages | Mean size | Total |
|---|---|---|---|
| profile (13 groups × 24 reads, 4 blocks each) | 312 | 40.3 kB | 12.6 MB (559,104 meter-blocks) |
| daily (13 groups) | 13 | 24.1 kB | 0.31 MB |
| event push | 11,554 | 415 B | 4.8 MB |
| event-log read (per meter) | 5,777 | 397 B | 2.3 MB |

- Completeness: every block, every daily energy and every scheduled push arrived once; DLQ 0; hub drops 0 (no subscriber).
- Output rate of the listener: mean 105 messages/s over the 168 s run; **peak 774 messages/s in one second**.
- Profile reads **without** a storm: HES receive → validated topic 0.47 s median (`profile: total`, p50).
- **With the storm** (11,554 pushes in the same simulated second window): meter push → validated topic median 61.6 s, p95 66.9 s, max 67.9 s.
  Split of the median: field → HES 0.7 s (p95 11.8 s), HES receive → HES publish 11.1 s, HES publish → listener 11.0 s, listener receive → validated topic 29.6 s.
  Profile reads queued behind the storm waited up to 60 s; the daily batches arrived 56 s after being read.
- Interpretation: three one-at-a-time QoS 1 stages (HES publish, listener ingest, listener republish) each drain about 200–400 messages/s here.
  The delay is wall time and is independent of the replay speed (at 900× it is 15 simulated minutes, at 1× it would still be about a minute).
  `hes_stopped_line` is null because the harness stops processes hard; the HES read round-trip table is not in this record.

## 5. Choices and limits (all [our choice] unless a source is named)

1. Every event setting and every network parameter is a **sweep value** (D4): `config/ami_events.yaml` gives a grid and a `nominal`
   member for each (power-fail detection 0–300 s, First Breath delay, voltage persistence 0–1800 s, thresholds ±3–10 %, outage
   duration 60 s–6 h, link delay 0–600 s, loss 0–50 %, attempts 1–3). The nominal member is a demonstration setting and carries no claim.
   Anchors named in the file: IS 17036 Cl. 3.19 and Table 12 (interruptions), DERC 2017 Sch. II Reg. 3(2)(ii) (≤ 5 min is momentary,
   PDF p. 117), DERC Sch. I item 14(a) (guaranteed restoration 2–6 h, PDF p. 112: upper bound only).
2. **Offline meters record nothing on an offline day** (confirmed 2026-12-01; a stated limitation, section 10 item 2) (V-b mask = the export's nulls): no blocks, no events, no push. Alternative: the
   meter keeps logging and the head-end reads the log later. I chose the first so every report is consistent with the frozen export. **Please confirm.**
3. Push loss is per attempt, with retries; delivery is coupled across loss rates and attempt counts (fixed random matrix on the new
   stream `ami.link/v2`): a push delivered at loss p is delivered at every smaller loss. The meter's log is never affected by loss,
   so the event-log read recovers lost pushes (until a ring buffer overwrites them).
4. Voltage events use the 15-min block-average voltage (no sub-interval variation exists); persistence above 15 min needs consecutive blocks.
5. Event capture parameters: time, event code and phase voltage only (Table A25 lists 13; currents and power factor are not simulated per household;
   cumulative energy would need the would-have-reported label on offline days).
6. Daily energy is carried as the float32 of the metered day (not a cumulative register that the head-end differences): this is what
   makes Phase 4a exact. A cumulative register at register resolution would not reproduce the float32 values.
7. Reads: hourly profiles, daily energy after midnight, event-log catch-up once a day; a 0.3 s wall read margin. Real head-end schedules are utility settings.
8. `consumer_meters.py` imports nothing from Layer 3; `hes.py`, `ami_wire.py`, `ami_map.py` and `ami_validation.py` import nothing from `data_source`
   (tested), like the gateway. The wire codec lives in Layer 2 and Layer 1 imports it (one codec, no drift).

## 6. Deviations from the brief

| Deviation | When |
|---|---|
| The ESW "phase voltage missing / low voltage" events are not pushed (§3 item 1) | before results; found in the standard |
| Events exist only for given outages; voltage events only at tight thresholds (§3 items 2–3) | before results |
| Event-log catch-up read added (not named in the brief) | before results |
| `OBIS 0.4.25.9.0.255` used for the push setup object, as you decided | before results |
| Live-test and HES-clock corrections (§3 items 5–6) | before the final results; they changed no data value |

No data model, validation target or evaluation protocol was changed; no frozen file was touched; no test set was opened.

## 7. Phase 3 input and decisions needed

**Where Phase 2 leaves the location question.** With no LV network, a consumer's supply point is its DT's LV terminal, so every
consumer Last Gasp coincides with the DT meter's own mandatory Last Gasp (IS 16444-2 Cl. 10.2). The 5,824-meter path adds redundancy
and loss-robustness, not finer location. That is unchanged by Phase 2.

**GO via an LV network: what would still be missing.** I read only the "LV network sources" section of `docs/References/README.md`, as instructed,
not the PDFs. From that section:

| Need | Status in the folder |
|---|---|
| gG fuse operating characteristics (conventional times and currents, gates, verification of time-current characteristics) | IS 13703 Part 1 and Part 2/Sec 1 (**1993 edition**; IEC 60269-1 itself is not in the folder). Per the README these give conventional times/currents and gates, i.e. points on the characteristic; whether a usable time-current curve per rating can be built from them is unchecked |
| Delhi LV feeder-pillar configuration, outgoing fused circuits and ratings | BSES pillar specification (2010): 400 A incomers, 250/100 A outgoing fuses, **no mapping to DT kVA** |
| LV circuits per DT, 250–630 kVA | MSEDCL covers only 63–200 kVA and uses MCCBs, not fuses. **Missing** |
| LV circuit length and consumers per circuit | **Not found** (README, searched 2026-11-30). Would be derived from the DERC voltage limit and ABC resistance and marked [our choice] |
| LV conductor reactance | only maximum DC resistance (MSEDCL ABC spec) is listed; reactance **missing** |
| Consumer service cut-out (consumer fuse) rating | not searched yet |
| LV fault types, fault resistance and fault rates | none (Dagenhart 2000 is 11 kV); **missing** |
| Restoration times | DERC guaranteed maxima only (2–6 h): upper bounds for a sweep, not measured |
| Event thresholds and persistence times (IS 15959-2 Cl. 15, 21.1) | still a utility setting; the smart-meter functional specification (your "document 3") has not arrived |

**What the LV option changes.** Consumer Last Gasp would locate an LV circuit, a resolution the DT meters (on the LV side of the transformer) cannot give; that
is the only way the 5,824 meters add information over 13. It needs a household → LV circuit assignment (new stream), LV fuses, an LV fault set
and a fault-current calculation for the LV network. It touches construction fact 3 ("no LV wires"; λ only swept). My recommendation, if you choose GO, is
an **overlay**: LV topology used only for protection and outage mapping (new file, new stream), with the dataset v2 power flow, loads and
the 200 existing faults untouched. Any LV network that feeds back into the power flow would be a new dataset, not v2.

**Decisions needed from you**

1. **Phase 3: fallback, or GO via the LV overlay** (and whether to obtain the missing items above first). D8 (order if documents are late) depends on it.
2. Confirm: offline meters record nothing on an offline day (§5 item 2).
3. Accept that single-phase consumer meters push only Last Gasp and First Breath (§3 item 1).
4. The event-storm latency (§4): leave as measured, or approve an additive **batch envelope for event pushes** (per DT per second) and concurrent publishing in the HES and listener? (D5 chose individual pushes; I changed nothing.)
5. Read schedule defaults (hourly profile, daily energy, daily log read): keep, or set others.

## 8. Proposed doc changes (exact text; I did not edit `docs/`)

**`docs/telemetry_schema.md`**, new section after "Telemetry fields":

> ## Consumer meters (schema 2.1, additive)
>
> Schema 2.1 adds the consumer-meter (AMI) messages. Every 2.0 message is unchanged and the gateway still stamps `2.0`; the listener accepts `2.0` and `2.1`. Models: `src/ingestion/schema.py` (`AmiProfileBatch`, `AmiDailyBatch`, `AmiEventPush`, `AmiEventLog`); exported JSON Schema `schemas/ami_v2_1.json` (a test fails if the file and the models differ). Data model: `config/ami_map.yaml` (IS 15959 Part 2 objects). Roster: `config/consumer_roster_v2.csv` (meter id, household, DT, bus; no LV phase). The AMI path in the listener is on only when `SG_AMI_ROSTER_FILE` is set.
>
> | Topic | Publisher | QoS | Content |
> |---|---|---|---|
> | `sg/v2/{feeder_id}/ami/{dt}/profile` | HES | 1 | block-load profiles of one DT group from one bulk read (Wh, V; stamped at the end of each 15-min block) |
> | `sg/v2/{feeder_id}/ami/{dt}/daily` | HES | 1 | daily energy (kWh) of one DT group |
> | `sg/v2/{feeder_id}/ami/{meter}/event` | HES | 1 | one pushed Event Status Word (Last Gasp bit 85, First Breath bit 86) |
> | `sg/v2/{feeder_id}/ami/{meter}/eventlog` | HES | 1 | event-log entries read from one meter (minute resolution) |
> | `sg/v2/{feeder_id}/validated_ami_{profile,daily}/{dt}`, `.../validated_ami_{event,eventlog}/{meter}` | listener | 1 | the same messages after validation, plus an `ingest` block |
>
> `meter_id` for consumers is `c` + the household number. Values are never altered; impossible values are flagged `SUSPECT_RANGE` (kept). Offline meters have `null` blocks. Every event threshold, persistence time, communications delay and loss rate is a sweep value (`config/ami_events.yaml`), not a finding.

**`docs/References/README.md`**, rows to add under "IS 15959 (Parts 2 and 3)" (PDF page numbers, read from page images 2026-12-01):

> | Part 2 Table 8, Table 9, PDF p. 7 | Event push object list: device id 0.0.96.1.2.255, push setup id, clock 0.0.1.0.0.255, ESW 1 0.0.94.91.18.255 |
> | Part 2 Table 10, PDF p. 7 | ESW bits 0–12 are listed under "Three phase meter" (0–2 voltage missing R/Y/B, 3 over voltage, 4 low voltage, 5 unbalance); "Single phase meter": bit 51 earth loading; common: 81–87 (85 Last Gasp occurrence, 86 First Breath restoration). Note 2: bits not applicable to a meter type are always 0 |
> | Part 2 Cl. 12, 13, Tables A2, A3, PDF p. 11 | Block load profile 1.0.99.1.0.255 (average voltage 1.0.12.27.0.255, block kWh import 1.0.1.29.0.255, time stamp at the end of the period, last 35 power-on days at 1800 s); daily profile 1.0.99.2.0.255 (cumulative kWh import 1.0.1.8.0.255 at midnight) |
> | Part 2 Cl. 15, PDF p. 12 | Event log: 20 events for power ON/OFF, not more than 50 for all others; threshold values and persistence times are provided by the test requesting organization |
> | Part 2 Tables A18, A20, A25, PDF pp. 18–19 | Voltage events 1–12 (7/8 over, 9/10 low); power failure 101/102 (date, time and event id only); capture parameters, event time format HH:MM |
> | Part 2 Amendment No. 1, PDF p. 24 | Push setup object 0.4.25.9.0.255 replaces 0.0.25.9.5.255 (Cl. 6.1.5) and 0.0.25.9.3.255 (Table 8 ii) |

## 9. Commits and tests

- Full suite on the working copy before the commit: **659 passed, 0 failed**, 1,187 s (597 at P0, 600 after Phase 1, +59 new: 22 Layer 1 / batch, 25 Layer 2, 5 live AMI, 2 layering and leakage, 5 others counted in those files).
- Two earlier full runs on this machine, while other heavy applications were using 65-70 % of the CPU, had timing-sensitive **older** live tests fail
  (`test_live_day.py` setup timeout; `test_c4_meter_server_restart`). Each passes in isolation (8 passed in 91 s; 1 passed in 98 s) and both passed in the final
  full run. I did not change those tests or the code they run. They are load-sensitive (the day fixture took 92-114 s against a 138 s limit); I mention it so a failure
  there is not read as a Phase 2 regression.
- The throughput record (§4) was taken before the clock fix of §3 item 6; it had exactly 312 profile batches, so the fix does not change it.
- Commit `424a8c4` "Phase 2: consumer meters through Layer 2 (schema 2.1, additive)" (this report was committed with it; the hash is added afterwards).

## 10. Owner decisions at Checkpoint 2 (2026-12-01)

Checkpoint 2 was approved. Decisions, also recorded in `results/final/progress.json` (`owner_decisions_checkpoint_2`):

| # | Decision |
|---|---|
| 1 | **Phase 3: GO via an LV overlay.** LV topology is used only for protection and outage mapping; the dataset v2 power flow, loads, AMI export, the 200 HV events and the relay stay untouched. The full Phase 3 specification comes at the start of the Phase 3 session; Phase 3 was not started in the Phase 2 session. |
| 2 | **Offline meters record nothing on an offline day: confirmed.** Limitation, to be stated in every report that uses consumer events: a meter that is offline on a day (the V-b mask, the AMI export's nulls) contributes no profile blocks, no events and no push for that day, so a consumer outage on such a day is invisible to the head-end even if the meter was powered. |
| 3 | Single-phase meters push only Last Gasp and First Breath: accepted (IS 15959-2 Table 10). |
| 4 | **Event-storm latency: no redesign.** Reported as measured (section 4). Phase 3 timing will use meter timestamps plus the link model, not live-pipeline wall time. |
| 5 | Read schedule: the defaults stay, as [our choice]. |
| 6 | **Voltage base 230 V** (below). |
| 7 | **Phase rule for all later phases.** In this model every consumer reports exactly its DT's phase voltage (no LV drop, no LV network), so voltage values reveal the phase perfectly. **No engine (Phase 3 location, Phase 4 theft) may infer a consumer's phase from voltage values.** The roster has no phase (your decision of 2026-10-27); this rule closes the back door through the profile voltage. |
| 8 | The doc changes of section 8 are approved; the owner applies them. `docs/` is not edited. |

### Item 6: the voltage base (own commit)

`config/ami_events.yaml` `nominal_voltage_ln_v` is now **230.0 V**, the consumer's declared voltage: DERC (Supply Code and Performance
Standards) Regulations 2017, **Reg. 4(2)(i)(a)**, PDF p. 9 ("Single Phase: 230 volts between phase and neutral"; read on the page image
2026-12-01). The earlier 250 V was the DT no-load secondary (433/sqrt(3), IS 1180), which is also the base of the 14 physical meters; it is not what a consumer is
declared. The same page, **Reg. 4(4)(i)**, limits the LT supply voltage to **+/- 6 %**; that is a regulatory limit, not a meter setting, and is now named as the anchor of the 6 % member of the two
threshold grids (the 10 % nominal member still has no source). `EventParams.nominal_voltage_ln_v` in the code defaults to 230.0; the mechanics tests keep an explicit
250 V base because their synthetic fleets sit near 252 V.

Only the voltage-event count was re-run (`scripts/ami_voltage_event_count.py`, `results/final/phase2_voltage_event_count.json`; whole year 2024 of dataset v2, all 5,824
meters, nominal thresholds: 10 % over and under, persistence 300 s). The count uses the same `voltage_runs` code as the event generator (a test compares the two).

| Setting | Over-voltage threshold | DT-phase episodes | Log entries (occurrence + restoration) | Meters affected |
|---|---|---|---|---|
| **Nominal: 230 V, +/- 10 %** | 253.0 V | **82,539** over, 0 low | 23,051,878 (11,528,506 occurrences) | 5,824 of 5,824 |
| For information: 230 V, +/- 6 % (DERC Reg. 4(4)(i)) | 243.8 V | 975 over, 0 low | 279,144 | 5,804 |
| Before: 250 V, +/- 10 % (the first version) | 275.0 V | 0 | 0 | 0 |

The DT-phase voltage on the year lies in 238.2-258.1 V (median 252.5 V). With the 253 V threshold, 38.6 % of all DT-phase blocks are above it; at the 6 % threshold (243.8 V)
99.9 % are. **Over-voltage events therefore fire for most of the year: 82,539 episodes on the 39 DT phases (about 2,100 per DT phase), and about 63,000 log entries per simulated day;
no low-voltage event fires.** They are an **artefact of the model**: every consumer reports exactly its DT's terminal voltage because there is no LV network and so no LV voltage drop,
and a real LV network would pull consumer voltages below the DT's. **Voltage events stay out of all claims** (Phase 3 location, Phase 4 theft, the final report). Practical consequence:
the 50-entry "other events" ring buffer of every meter is filled by over-voltage entries almost at once, and a year-long event build holds tens of millions of log entries; Phase 3 should
build events for its own windows and not rely on the nominal voltage thresholds.

Phase 2 results that do not use voltage values are unchanged (block energy, daily energy, power-failure events, pushes).
