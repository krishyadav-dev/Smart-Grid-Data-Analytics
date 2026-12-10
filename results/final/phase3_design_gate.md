# Phase 3 design and gate report: LV outage location from consumer meters (LV overlay)

Date: 2026-12-01. Branch `feat/dataset-v2` at `b2b51ba`. **Nothing has been built.** PDF page numbers are those of the
files in `docs/References/`; every fuse and pillar value was read from the **page image** on 2026-12-01. **[our choice]**
marks values or choices without a cited source.

Computation: `scripts/lv_overlay_gate.py` → `results/final/phase3_gate.json` (22 s). It reuses `faults.build_sequence_network`,
`simulate_fault`, `relay_operate`, `step_from_cache`, `set_prefault` and `config/relay.yaml` **unchanged**. Fuse values are
in the new file `config/lv_fuses_is13703.yaml`. All three files are **uncommitted** (see §11).

## 1. Outcome

**Stopped at the gate, as the spec requires, and with one gate failure.** The relay-against-fuse check **cannot be proven
from the folder** at 5 of the 13 DTs. With only the IS 13703 (1993) gates, a fuse's clearing time at the computed LV fault
currents can be bounded no tighter than "operating ≤ 5 s". At those 5 DTs the head relay operates in 1.5–5.0 s, so the
NPAG 0.4 s margin cannot be shown. This is a lack of evidence, not shown miscoordination: a real gG link at 12–19 × I_n
is far faster than 5 s. But no document in the folder says so. Spec: "Any failure is a stop." Decision 1 in §12.

Everything else the gate asks for is below: the mapping table, the fuse values, the selectivity verdict per pillar type, the relay
margins, the event-set design, the engine design and the pre-registration draft. Four further design points need your
yes or no (§12, decisions 2–5).

## 2. DT ratings and the pillar mapping

DT ratings verified against `results/year_2024_v2/acceptance.json` → `nominal_dt_table`: all 13 match the spec (160, 200,
250 × 2, 315, 500 × 5, 630 × 3 kVA).

**Pillar types.** BSES GN101-03-SP-17-01 Cl. 4, PDF p. 4 (confirmed on the image): A-1 8-way, 2 × 400 A TP fuse incoming
(4C × 300 mm²), 6 × 250 A TP outgoing (4C × 150). B-1 5-way, 1 × 400 A in, 4 × 250 A out. C-1 7-way, 1 × 250 A in
(4C × 150), 5 × 100 A + 1 × 250 A out (4C × 95). HRC fuses to IS 13703 (Cl. 2.5, PDF p. 3).

**Finding: the A-1 is a two-section board.** BSES Cl. 5.21, PDF p. 5: "Bus for 8-Way: Bolted type removable link to be
provided at middle of all the phases and neutral bus bar to adapt two incomers from separate source." The two 400 A
incomers are designed to feed two halves of the busbar, not to run in parallel. Decision 2.

**Rule (yours):** rated LV current I = kVA / (√3 × 0.433 kV). Take the smallest single type whose total incomer rating is ≥ I.
Only if none fits, take the combination with the smallest total incomer rating; ties go to fewer pillars, then fewer circuits.
An earlier draft of my script minimised over all combinations even when a single type fitted. That gave 3 × C-1 for
500 kVA. I corrected it to your wording before writing this report.

| DT | kVA | I rated (A) | Households (a / b / c) | Pillars (rule) | Incomer total (A) | Circuits |
|---|---|---|---|---|---|---|
| dt_652_1 | 160 | 213.3 | 185 (62 / 62 / 61) | C-1 | 250 | 6 (5 × 100 + 1 × 250 A) |
| dt_611_1 | 200 | 266.7 | 262 (88 / 87 / 87) | B-1 | 400 | 4 |
| dt_645_1, dt_692_1 | 250 | 333.3 | 262 each | B-1 | 400 | 4 |
| dt_646_1 | 315 | 420.0 | 374 | A-1 (B-1's 400 A < 420 A) | 800 | 6 |
| dt_634_1, dt_670_1, dt_671_1–3 | 500 | 666.7 | 702; 324; 673 / 673 / 672 | A-1 | 800 | 6 |
| dt_675_1–3 | 630 | 840.0 | 479 / 478 / 478 (275 / 39 / 164–165) | **B-1 + C-1 + C-1** | 900 | 16 (4 × 250; 2 × (5 × 100 + 250)) |

**630 kVA (840 A) does not fit one A-1 (800 A).** The smallest combination is B-1 + 2 × C-1 (900 A, 3 pillars). The fewest-pillar
alternative is A-1 + C-1 (1,050 A, 2 pillars, 12 circuits). I follow the rule unless you say otherwise (decision 3).
Totals under the rule: 19 pillars (6 A-1 with 12 sections, 6 B-1, 7 C-1), 25 incomer devices and 102 outgoing circuits,
about 57 households per circuit on average.

**Households to circuits [our choice].** Each household keeps the LV phase it already has in dataset v2 (Layer 1 wiring;
nothing is redrawn). For each DT and each phase, a new stream `lv_overlay.topology/v2` shuffles that phase's households
and deals them to the DT's outgoing circuits in proportion to the circuits' fuse ratings, by largest remainder.
Every circuit therefore carries a rating-proportional share of each phase. The phase imbalance of the 675 and 670 DTs
(phase b has 39 of 479 households at 675) comes from the IEEE 13 phasing and stays. This mapping is the simulation's truth
and a label file.

**The engine's GIS:** meter → DT → pillar → (section) → circuit, **no phase**. A swept GIS error moves a fraction of meters
to a wrong circuit of the same DT. Grid 0, 2, 5, 10, 20 %; nominal 5 % [our choice], no claim. Draws are coupled: a meter
misplaced at 5 % is also misplaced, and to the same wrong circuit, at 10 %. Stream `lv_overlay.gis/v2`.

## 3. Fuse values (IS 13703 (Part 1):1993, page images)

| Rating | I_min(10 s) | I_max(5 s) | I_min(0.1 s) | I_max(0.1 s) | Pre-arcing I²t at 0.01 s, min / max (10³ A²s) |
|---|---|---|---|---|---|
| 100 A | 290 | 580 | 820 | 1,450 | 27 / 86 |
| 250 A | 750 | 1,650 | 2,590 | 4,500 | 250 / 760 |
| 400 A | 1,420 | 2,840 | 4,500 | 8,060 | 760 / 2,250 |

- Gates: Table III, Cl. 5.6.3, **PDF p. 21**. Footnote: I_min(10 s) is the minimum current for a pre-arcing time ≥ 10 s.
  I_max(5 s) is the maximum current for an **operating** time ≤ 5 s. The 0.1 s columns are pre-arcing gates.
- Conventional values: Table II, Cl. 5.6.2, **PDF p. 20**. I_nf = 1.25 I_n and I_f = 1.6 I_n; conventional time 2 h (63–160 A),
  3 h (160–400 A), 4 h (> 400 A).
- Pre-arcing I²t: **Table VI is on PDF p. 28**, not p. 27 (p. 27 holds Table V, arc voltage). Cl. 7.7 is on p. 27.
- Discrimination: Cl. 3.9, **PDF p. 17**: "Limits of discrimination for times greater than 0.1 s are given in Tables II and III.
  Pre-arcing I²t values are given in Table VI; operating I²t values will be given in subsequent parts". Cl. 7.8, **PDF p. 28**:
  overcurrent-discrimination requirements "may be given in subsequent parts". **The 1993 text states no rating-ratio rule.**
- **Part 2/Sec 1 checked** (all 13 pages). Cl. 7.7, **PDF p. 11**: gG pre-arcing I²t limits are those of Part 1; "Examples for operating
  I²t values may be given in IEC Publication 269-2-1" (not in the folder). The only maximum operating I²t table (Table C) is
  for **aM** links. Table B, PDF p. 10: minimum breaking capacity 50 kA at ≤ 660 V. The largest computed LV fault current is
  13.6 kA, so every link is within its breaking capacity.
- **Operating I²t of gG links is therefore not in the folder. Selectivity in the sub-0.1 s region is not provable.**

Outside the IS, NPAG §9.12.2, PDF p. 141 states: "satisfactory grading between the two fuses will generally be achieved if the
current rating ratio between them is greater than two" (from tests). It is not the 1993 text, so per the spec I do not use it
(decision 4).

## 4. Selectivity verdict per pillar type

What the gates prove for a downstream link d in series with an upstream link u:
- **Long-time window:** at currents from I_max,d(5 s) to I_min,u(10 s), d operates within 5 s and u has not started arcing at 10 s.
- **0.1 s window:** at currents from I_max,d(0.1 s) to I_min,u(0.1 s), d pre-arcs within 0.1 s and u does not. This covers
  **pre-arcing only**; d's arcing time is not in the folder.

| Pillar, pair | Ratio | Long-time window | 0.1 s window | Bolted currents at the pillar | Verdict |
|---|---|---|---|---|---|
| A-1 (per section) and B-1: 250 A behind 400 A | 1.6 | **none** (1,650 > 1,420) | **zero width** (4,500 = 4,500) | 4.1–11.3 kA | **not proven at any current → sweep** |
| C-1: 100 A behind 250 A | 2.5 | 580–750 A | 1,450–2,590 A (pre-arcing only) | 3.3–13.6 kA (above 2,590 A) | not proven at the modelled currents (sub-0.1 s, operating I²t missing) → sweep; NPAG's ratio rule would call it selective (decision 4) |
| C-1: 250 A behind 250 A | 1.0 | none | none | 3.3–13.6 kA | **not selective** → sweep |

**Correction to the spec's "only just selective for times ≥ 0.1 s".** Confirmed: the 250 A maximum at 0.1 s equals the
400 A minimum at 0.1 s (both 4,500 A, PDF p. 21), and the pre-arcing I²t also touches at 0.01 s (250 A max = 400 A min =
760 × 10³ A²s, PDF p. 28). That equality is the 1.6 rating step of the series, but it has zero margin and holds in pre-arcing
terms only. **At longer times the gates prove nothing:** the 250 A link's I_max(5 s) = 1,650 A exceeds the 400 A link's
I_min(10 s) = 1,420 A. Between 1,420 A and 4,500 A, the gates allow the 400 A link to melt before the 250 A link clears.
So the verdict for 250/400 is "not provable at any current", not "just selective above 0.1 s".

Every modelled LV fault is bolted at the pillar: position within a circuit is not modelled. All of them lie in the sub-0.1 s
or unbounded region. **So the operated device is a sweep for every pillar type:**

- `p_upstream`: the probability that the incomer operates instead of the outgoing link, for 250/400 and 100/250. Grid 0, 0.05,
  0.1, 0.25, 0.5; nominal 0.1 [our choice].
- `p_upstream_equal`: the same for C-1's 250/250. Grid 0.25, 0.5, 0.75; nominal 0.5 [our choice]: equal ratings, and
  nothing favours either link.

When the upstream link operates, the dark set is the whole pillar, or the A-1 section, on the operated phase(s). That also
covers the case where both links blow, because the dark set is the same.

## 5. Head relay check (LV faults through the Dyn11 DT)

Bolted faults (Rf = 0) at every DT LV bus, using the existing sequence-network code: source plus DT at IS 1180 4.5 %, Dyn11
with the 30° shifts and the zero sequence blocked. Three pre-fault states:
- the v2 step with the year's highest feeder-head current (2024-08-23 07:30, 177.3 A);
- the v2 step with the lowest (2024-12-14 03:30, 35.1 A);
- the IEEE design load (215.3 A).

Relay as frozen in `config/relay.yaml`: Is 261.9 A, EF 65.5 A, TMS 0.1, IEC SI. For each fault type the worst phase
choice (fastest relay) is kept.

**Largest DT (dt_675_1, 630 kVA)**

| State | Type | LV fault current | Head phase current (pre-fault → fault) | Head 3I₀ | Relay operating time |
|---|---|---|---|---|---|
| v2 peak | 3PH | 11.27 kA | 177.3 → 573.7 A (I/Is 2.19) | 0 | 0.886 s |
| v2 peak | L-N | 12.96 kA | 177.3 → 468.1 A (1.79) | **0** | 1.199 s |
| v2 light | 3PH | 11.92 kA | 35.1 → 464.7 A | 0 | 1.214 s |
| v2 light | L-N | 13.64 kA | 35.1 → 318.4 A | 0 | 3.582 s |

- **The EF element sees nothing** for any LV fault: 3I₀ is at most 7 × 10⁻¹³ A over all 117 cases, because the delta blocks
  the zero sequence. A line-neutral fault reaches the HV side reduced, at 0.82 of the 3PH head current at peak load. The phase
  element alone decides.
- At light load, LV faults at the 160, 200 and 250 kVA DTs, and line-neutral faults at 315 kVA, **do not pick up the relay**.
  There the fuse is the only device.
- NPAG §9.12.3, PDF p. 141: "the primary current setting of the relay should be approximately three times the current rating of
  the fuse". The 400 A LV link referred to 11 kV is 15.7 A, against Is = 261.9 A, so this is met.

**Coordination per DT.** The worst case is the shortest relay time over all states and fault types. The margin is NPAG §9.12.3
(PDF p. 141): at least 0.4 s fixed, or t′ = 0.4 t + 0.15 s (Eq. 9.4).

| DT (kVA) | Link | Gate bound on the link at its bolted current | Shortest relay time | Verdict |
|---|---|---|---|---|
| 634, 670, 671 × 3 (500) | 250 A | pre-arcing ≤ 0.01–0.1 s | 0.88–0.96 s | holds if the link's **arcing time** is below 0.46–0.48 s |
| same | 400 A incomer | pre-arcing ≤ 0.1 s | 0.88–0.96 s | holds if arcing < 0.38–0.46 s |
| 675 × 3 (630) | 100 / 250 / 400 A | ≤ 0.01 / ≤ 0.01 / ≤ 0.1 s | 0.84 s | holds if arcing < 0.43 / 0.43 / 0.34 s |
| 645, 692 (250) | 250 A | pre-arcing ≤ 0.1 s | 1.54–1.66 s | holds if arcing < 1.0 s |
| 645, 692 (250) | **400 A incomer** | **operating ≤ 5 s** (5.3–6.7 kA < 8,060 A) | 1.54–1.66 s | **not provable** |
| 646 (315) | **400 A incomer** | **operating ≤ 5 s** | 1.27 s | **not provable** |
| 611 (200) | **250 A and 400 A** | **operating ≤ 5 s** (LL 4.1 kA < 4,500 A) | 2.14 s | **not provable** |
| 652 (160) | 100 A | pre-arcing ≤ 0.01 s | 2.87 s | holds |
| 652 (160) | **250 A (outgoing and incomer)** | **operating ≤ 5 s** (3.3–4.3 kA < 4,500 A) | 2.87 s (v2 peak: 5.00 s) | **not provable** |

Two caveats apply even where it "holds":
1. The folder gives no arcing time. The margins leave at least 0.34 s for arcing, which I believe is far above what a gG link
   needs at these currents. That is my judgement, not a source.
2. Only bolted faults at the pillar are checked. Faults further down a circuit, or through impedance, have lower currents, a
   slower fuse and a slower relay. The model does not create those faults (position not modelled), so they are not checked.

**Gate result: fails, as "not provable", for the 400 A incomers at 611, 645, 692 and 646 and the 250 A links at 611 and 652.**
Those five DTs carry 1,345 of 5,824 households. The other eight carry 4,479.

## 6. Event set (new files, new streams; nothing frozen is touched)

**Files:**
- `results/final/phase3/lv_topology_truth.parquet`: household → pillar, section, circuit, phase. Label.
- `config/lv_gis_v2.csv`: meter → DT, pillar, section, circuit, no phase. Engine input, at 0 % GIS error.
- `results/final/phase3/gis_error/*.csv`: the error members.
- `results/final/phase3/lv_events.parquet`: truth. Label.
- `results/final/phase3/split.yaml`: committed before any engine run.

**Streams:** `lv_overlay.topology/v2`, `.gis/v2`, `.events/v2`, `.split/v2`, `.link/v2`, `.calls/v2`. The offline-share sweep
reuses `offline_sweep.episode_mask` with its own stream `meters.offline_sweep` and rates 0.7 / 2 / 5 % from
`config/dataset_v2.yaml`, so the masks are identical to the theft V-b sweep.

**Classes, all [our choice] in composition (no LV fault statistics in the folder; README "Missing"):**

| Class | Count | What operates | Dark meters | DT meter |
|---|---|---|---|---|
| LV circuit fault | about 1,800 drawn | outgoing link(s), or the incomer with `p_upstream`; nothing with `p_no_operation` | circuit (operated phases), or pillar/section (operated phases) | energised |
| Pillar busbar fault | share `p_busbar` of LV faults (grid 0.05, 0.1, 0.2; nominal 0.1) | incomer link(s) (A-1: one section) | pillar/section, operated phases | energised |
| DT failure (given, no protection model) | 100 | the DT | all of the DT's consumers | **Last Gasp** (IS 16444 (Part 2):2017 Cl. 10.2, PDF p. 9) |
| Feeder outage | the 200 existing HV events (start = fault_time + t_clear_s) | head relay | all 5,824 | all 13 Last Gasp |
| Overlap | with `p_overlap` (grid 0, 0.05, 0.1, 0.25; nominal 0), a second LV event within 0–120 s on a uniformly drawn other circuit | | | |

**Draws, coupled across sweep members.** Each event carries fixed uniforms, and each sweep member thresholds the same uniforms:
- Event day: uniform over the 366 days of 2024, so the real V-b offline mask of that day applies. Time: uniform over the day, at 1 s resolution.
- Location: uniform over the 102 circuits; busbar faults uniform over the 25 incomer devices.
- Fault type mix (L-N, L-L, 3PH): nominal (0.7, 0.2, 0.1); members (1/3, 1/3, 1/3), (1, 0, 0) and (0.5, 0.5, 0) [our choice, no source].
- `p_no_operation` (high-impedance fault, no fuse operates; NPAG §9.20.2, PDF p. 157: "low-level earth faults may not be of
  sufficient magnitude to blow the fuse"): grid 0, 0.05, 0.1, 0.2; nominal 0.05. Counted, not located.
- Restoration duration: the existing `outage_duration_s` grid (60 s–6 h, nominal 1,800 s), capped per class at the DERC 2017
  Sch. I item 14(a) maximum (PDF p. 112): 6 h for ≤ 100 consumers, 4 h for > 100, 6 h for DT replacement. Upper bounds only.
  First Breath follows from the existing `first_breath_delay_s`.
- Meter side, reusing `consumer_meters.build_events` and its link model (`power_fail_detection_s`, `link.delay_s`, `loss_prob`,
  `attempts`, all existing grids). One additive change is needed: `Outage` gets an optional `meters` field for circuit and
  phase sets. It has a regression test showing the existing outputs are unchanged.
- DT-meter Last Gasp: new, with its own loss sweep `dt_last_gasp_loss`, grid 0, 0.1, 0.5, 1.0; nominal 0.
- Offline meters record nothing: decision 2 of Checkpoint 2, unchanged.

**Split:** by event, stratified by class × DT, 50 / 50, stream `lv_overlay.split/v2`, committed before any engine run. Feeder events
keep the existing `config/fault_split.yaml` halves.

## 7. Location engine (`src/analytics/lv_outage.py`, new)

**Inputs (only):**
- delivered pushes (Last Gasp and First Breath, consumer and DT meters: meter id, meter clock, arrival);
- event-log entries 101/102 from the daily catch-up read (Phase 2 default, `log_read_blocks: 96`);
- the GIS;
- day reachability: a meter with a null profile read that day is **unknown**, not energised.

It does not read energy, voltage, or read success during an outage, and it never infers phase from voltage (decision 7 of
Checkpoint 2). A test enforces this: the engine module may not import or open any profile or daily path.

**Steps:**
1. **Incident.** Open an incident at the first Last Gasp arrival not explained by an open incident. Collect Last Gasp arrivals for a
   window **W** (tuned).
2. **Candidates.** Feeder, each DT, each incomer device (C-1 and B-1 whole pillar, A-1 section) and each circuit. For each
   candidate d, with its GIS members restricted to known meters: coverage c_d = dark ∩ d / known ∩ d, and spill = dark
   outside d / dark.
3. **Choice.** The smallest candidate with c_d ≥ **θ_full** and spill ≤ **θ_spill** is a full operation. If none qualifies, a
   circuit or incomer with c_d ≥ **θ_part** is a partial operation: k phases with k = round(3 c_d) capped at 2, and the phase
   named by its dark meter subset. If dark meters remain unexplained, repeat on the rest (greedy cover), which handles overlaps.
   All DTs dark, or Last Gasp from all DT meters, means feeder: recognised and handed to the fault engine. A DT meter Last Gasp
   or full coverage of a DT means DT.
4. **Phase groups**, allowed from the tune half only. Meters of one circuit that went dark together in a single-phase tune event
   form a group. In test, a partial dark set inside a known group is assigned that group's phase identity. That fixes the
   1/3-coverage assumption on circuits with unequal phases, such as phase b at 675. Groups are learned only from tune-half
   events, and the learned file is committed with the frozen settings.
5. **Outputs** per incident: operated device, operated phases (as the dark subset), predicted dark meter set and decision time
   (window close). A **log-confirmed** decision is recomputed after the next daily log read, which recovers lost pushes.

**Tuning on the tune half only, nominal member:**
- W ∈ {30, 60, 120, 300, 600} s;
- θ_full ∈ {0.5, 0.6, 0.7, 0.8, 0.9};
- θ_part ∈ {0.1, 0.2, 0.3};
- θ_spill ∈ {0, 0.05, 0.1, 0.2}.

The objective is the primary metric on the tune half; ties go to the smaller W, then the grid order. The settings are frozen into
`config/lv_outage_params_v2.yaml` and committed with the pre-registration.

## 8. Baselines (generous)

- **DT meter.** Perfect knowledge of the DT and the phase of every LV fault, at the operation time with zero delay, and of DT
  outages. It names a DT (+ phase), never a circuit or pillar. Its operated-device accuracy is therefore exactly its share of DT
  and feeder events. Reported per class.
- **Customer calls.** Every consumer in the dark, **including offline meters**, calls with probability `p_call` (grid 0.01, 0.05,
  0.1, 0.2; nominal 0.05). The delay is exponential with mean μ (grid 5, 15, 30, 60 min; nominal 15) [our choice; no source].
  Calls are mapped through the same GIS. The baseline names the smallest GIS device containing every call received by first call
  + W_call, with W_call ∈ {0, 10, 30} min and nominal 10. Time-to-locate counts from the first call (DERC Sch. I item 14(a): "from the
  time 1st consumer has made the complaint"). It cannot name a phase, so it is reported at circuit level both with and without phase.

## 9. Timing

Time-to-locate = decision time − device operation time, in simulated time. It is built from the power-fail detection time, the
link delay, loss and retries (`ami.link/v2` grids, drawn on `lv_overlay.link/v2`) and the log-read schedule. Live-pipeline
latency is not included (Checkpoint 2, decision 4).

## 10. Pre-registration draft (committed before the test half is opened)

- **Primary:** operated-device accuracy on the **LV-protection events** (circuit, busbar and upstream operations, excluding
  non-operations) of the test half, at the nominal member, with a Wilson 95 % interval.
  - A prediction is correct when the device is right. For one- or two-phase operations it must also name the right phases: the
    majority true phase of the predicted dark subset, scored by the evaluator, must equal the operated phase(s).
  - Decision at window close (pushes only). Events with no outage observable (every affected meter offline) count as misses.
  - Feeder and DT events are excluded from the primary because they are easy and would inflate it. They are reported separately.
- **Secondary:**
  - hierarchical accuracy (DT / pillar / circuit / circuit + phase), and the log-confirmed accuracy;
  - extent: Jaccard of the predicted and true dark sets, with a bootstrap interval;
  - time-to-locate, median and p95, against the call baseline, with a paired bootstrap of the difference;
  - feeder and DT class accuracy;
  - false incidents;
  - robustness curves (one at a time around nominal) over push loss, attempts, link delay, offline share (real mask; 0.7 / 2 / 5 %),
    GIS error, power-fail detection and DT Last Gasp loss, plus the event-set sweeps (`p_upstream`, `p_no_operation`, fault mix,
    `p_busbar`, overlap);
  - both baselines at every member.
- **Matching:** each true outage is matched to the incident with the highest dark-set Jaccard (greedy, one-to-one). An unmatched
  true outage is a miss; an unmatched incident is a false incident. Only `src/analytics/evaluate.py` reads the truth.
- **Every sweep member is reported.** The nominal member is a demonstration setting and carries no claim. Test once.

## 11. Compute, files and guards

- **Compute:** event generation and location are set operations on at most about 6,000 meters per event, so minutes per sweep
  member. The whole Phase 3 run should take under an hour on this machine. The full suite before each commit takes about 20 min.
- **Leakage guard:** `lv_topology_truth.parquet`, `lv_events.parquet` and the call truth go into `LABEL_FILES`. The overlay
  generator goes into `LABEL_MODULES`. A new test checks that `lv_outage.py` reads only the push/log stream, the GIS and
  reachability.
- **Uncommitted now:** `config/lv_fuses_is13703.yaml`, `scripts/lv_overlay_gate.py` and `results/final/phase3_gate.json`. I would commit
  them as the first Phase 3 commit after your approval, with the full suite run first. `README.md` stays unstaged.

## 12. Decisions needed

1. **Gate failure: relay against fuse not provable at 611, 645, 692, 646 and 652.** Options:
   - **(a) Recommended:** obtain a **manufacturer gG fuse-link datasheet** with time-current curves and operating I²t for 100, 250
     and 400 A. Examples: L&T HRC fuse-links to IS 13703 / IEC 60269, Siemens 3NA, ABB OFAF, Eaton Bussmann NH gG. It would settle
     relay coordination and also make the 250/400 and 100/250 selectivity provable or disprovable at the modelled currents,
     replacing part of the `p_upstream` sweep with a sourced answer.
   - **(b)** Keep all 13 DTs and make "the head relay operates first" a further sweep at those five DTs. A trip of the head relay
     turns the event into a feeder outage.
   - **(c)** Restrict LV fault events to the eight 500/630 kVA DTs (4,479 households, 78 circuits). DT failures stay on all 13.
     State it as a limitation.

   With (a), building waits for the document. (b) and (c) can start on approval. The choice must be made before the event set is
   drawn, so that no redraw is needed later.
2. **A-1 as two sections** (BSES Cl. 5.21): each 400 A incomer feeds its own half with 3 outgoing circuits, link open. A busbar
   fault darkens one section. Alternative: link closed with both incomers from the same DT in parallel; a busbar fault then
   darkens the whole pillar, and the outgoing-fault current splits between the incomers. Recommended: sections.
3. **630 kVA:** B-1 + 2 × C-1 (rule, 900 A) or A-1 + C-1 (fewest pillars, 1,050 A).
4. **NPAG's ratio-over-two rule** (§9.12.2) for C-1's 100 A circuits: keep the `p_upstream` sweep, as the spec says, or treat them
   as selective. Recommended: keep the sweep. Its 0 member is NPAG's case.
5. **Series links in L-L and 3PH faults.** An L-L fault's current passes through two links in series, so the first to melt can
   interrupt it and leave the other intact. A 3PH fault likewise may leave one link intact. Your spec has all faulted phases'
   links operate. Proposed: `p_partial` (one fewer link operates; grid 0, 0.5, 1; nominal 0, which is your model). Recommended: add it.
6. Approve the event-set composition, the engine design, the tuning grid and the pre-registration draft (§6–§10). In particular,
   the primary is **restricted to LV-protection events**.

## 13. Gate addendum (2026-12-01, after your decisions)

**Your decisions:**
1. Option (a): Siemens 3NA data, used as representative IS 13703 gG links [our choice; BSES names no make].
2. A-1 as two sections with the link open.
3. 630 kVA as B-1 + 2 × C-1.
4. `p_upstream` kept for the 100 A circuits.
5. `p_partial` added (grid 0, 0.5, 1; nominal 0).
6. §6–§10 approved, with three pre-registration additions (§14).

**Result: the gate passes at all 13 DTs. Option (c) is not needed.**

**Sources, read from the page images.**
- Siemens *Fuse Systems Configuration Manual 2012*:
  - PDF p. 59: 3NA3 1, size 1.
  - PDF p. 61: 3NA3 2, size 2.
  - Pre-arcing I²t_s is tabled at a pre-arcing time of **1 ms and 4 ms** (the column headers). Total-clearing I²t_a is tabled at 230 / 400 / 500 V.

| Link | I²t_s 1 ms / 4 ms (A²s) | I²t_a 230 / 400 V (A²s) |
|---|---|---|
| 100 A (3NA3 130) | 24,000 / 30,600 | 40,800 / 56,200 |
| 250 A (3NA3 144 = 3NA3 244) | 205,000 / 230,000 | 420,000 / 551,000 |
| 400 A (3NA3 260) | 529,000 / 676,000 | 1,155,000 / 1,515,000 |

- **Selectivity statements**, quoted, not used as the verdict:
  - manual PDF p. 6: gG "at an operational voltage of up to 400 V AC and a ratio of 1:1.25, are interselective", with a spread of ± 5 % of the time/current characteristics;
  - India catalogue PDF p. 3: "up to ~230V … mutually selective in the ratio 1:1.25", ± 5 %.
- **Pre-arcing time-current charts:** India catalogue PDF p. 9 (3NA7 1, top curve 250 A) and p. 10 (3NA7 2, top curve 400 A). The charts are images, so the top curve was traced by `scripts/lv_fuse_curve_read.py` and stored in `results/final/phase3/fuse_curve_readings.json`.
  - Calibration on the decade grid lines: residuals ≤ 2.1 px at about 206 px per decade.
  - Each reading was checked by eye on a marker image. Readings where the trace crosses the curve's printed label are marked invalid: 250 A at 2.75–3.15 kA, 400 A at 5.05–6.9 kA.
  - Cross-checks against independent values: 250 A reads 4.5 ms at 7.5 kA, against the manual's 4 ms point at 7.58 kA; 400 A reads 3.9 ms at 13 kA, against 4 ms at 13.0 kA. At the IS 13703 gate currents the readings satisfy the gates (for example 400 A: 0.39 s at 4.5 kA ≥ 0.1 s; 0.019 s at 8 kA ≤ 0.1 s).
  - The 100 A link needs no curve: every modelled current is above 2.77 kA, where the table bounds its pre-arcing time to ≤ 4 ms.
- **Bounds used:**
  - the ± 5 % tolerance as a current shift: the slow link is read at I / 1.05, the fast link at 1.05 I;
  - between readings, the monotone bound from the nearest valid reading on the safe side;
  - beyond the charts, the table: pre-arcing ≤ 4 ms (≤ 1 ms) above the 4 ms (1 ms) current, and pre-arcing I²t ≥ I²t_s(1 ms) at any current.

**Relay against fuse total clearing** (NPAG §9.12.3, PDF p. 141; both the fixed 0.4 s and Eq. 9.4 checked). Total clearing is the pre-arcing upper bound plus a virtual arcing time, (I²t_a(V) − I²t_s(1 ms)) / I². Results are in `results/final/phase3_gate_addendum.json` (`coordination_worst_per_dt_fuse`): 261 DT × fuse × state × fault-type cases, 235 pass and in 26 the relay does not pick up.

| DT (kVA) | Tightest link | Current | Total clearing ≤ | Relay | Spare over 0.4 s | Spare over Eq. 9.4 |
|---|---|---|---|---|---|---|
| 611 (200) | 400 A | 4.08 kA (L-L, design load) | 1.107 s | 2.141 s | 0.634 s | **0.441 s** |
| 692 (250) | 400 A | 5.00 kA (L-L) | 0.430 s | 1.663 s | 0.833 s | 0.912 s |
| 645 (250) | 400 A | 5.27 kA (L-L) | 0.232 s | 1.536 s | 0.903 s | 1.060 s |
| 646 (315) | 400 A | 6.26 kA (L-L) | 0.222 s | 1.273 s | 0.651 s | 0.812 s |
| 652 (160) | 250 A | 3.33 kA (L-L) | 0.333 s | 2.872 s | 2.139 s | 2.256 s |
| 634, 670, 671 × 3 (500) | 400 A | 8.4–9.2 kA | ≤ 0.034 s | 0.88–0.96 s | 0.455–0.526 s | ≥ 0.69 s |
| 675 × 3 (630) | 400 A | 9.67 kA | 0.023 s | 0.838 s | **0.415 s** | 0.655 s |

Every case passes; the worst is the design-load state, which is heavier than any v2 step. The arcing time is the virtual value derived from the tabled I²t. A real arc lasts longer than its virtual time when the current is limited, but every case still has at least 0.41 s to spare over the margin.

**Selectivity by I²t: downstream total clearing against upstream pre-arcing, per pair and fault voltage.** "Proven" requires both tests:
1. **Generic test** (table only): I²t_a,down(V) ≤ I²t_s,up(1 ms).
2. **At the modelled currents:** the curve-based I²t at every DT, state and fault type that holds the pair. Downstream = I²·t_pre,max(I/1.05) + (I²t_a(V) − I²t_s(1 ms)); upstream = max(I²t_s(1 ms), I²·t_pre,min(1.05 I)).

The second test is needed because the table I²t_a is the high-current value. At 3–10 kA a 250 A link pre-arcs for up to 90 ms, and its I²t can exceed the tabled I²t_a.

| Pair | 230 V (line-neutral faults) | 400 V (line-line and 3PH faults) |
|---|---|---|
| C-1 100 A behind 250 A | generic 5.0 × ✓; at current 12 / 12 ✓ → **proven, `p_upstream` nominal 0** | 3.6 × ✓; 24 / 24 ✓ → **proven, nominal 0** |
| B-1 and A-1 section, 250 A behind 400 A | 1.26 × ✓; 36 / 36 ✓ → **proven, nominal 0** | **0.96 × ✗**; 58 / 72 → **not proven, sweep, nominal 0.1** |
| C-1 250 A behind 250 A | 0.49 × ✗; 0 / 12 → **not selective, nominal 0.5** | 0.37 × ✗; 0 / 24 → **nominal 0.5** |

Your expectation holds: 250/400 at 400 V and 250/250 stay swept. The Siemens 1:1.25 statements would call 250/400 at 400 V selective. Their own I²t table does not support that (551,000 > 529,000 A²s), so the I²t verdict stands. The sweep grids are unchanged, and a nominal of 0 is now sourced where the pair is proven.

**What changes in the event model:**
- `p_upstream` applies per (pair, fault voltage): its nominal is 0 for 100/250 (all faults) and for 250/400 line-neutral faults; 0.1 for 250/400 line-line and 3PH; 0.5 for C-1's 250/250.
- The relay never operates before a fuse for any modelled LV fault. The "relay first" class does not exist.

## 14. Pre-registration additions (your decision 6)

1. Test accuracy and time-to-locate are reported at every W of the tuning grid as a **descriptive curve**. The frozen settings are unchanged and there is no re-tuning.
2. **Ablation:** the engine with phase-group learning off, pre-registered. Its benefit depends on the number of tune events per circuit [our choice], and that dependence is stated with the result.
3. The **DT-meter baseline scores 0 on the primary by construction**: it never names a circuit or pillar. Its comparisons are at DT + phase level and on time.
