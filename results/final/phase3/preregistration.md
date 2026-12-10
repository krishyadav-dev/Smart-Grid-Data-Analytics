# Phase 3 pre-registration: LV outage location from consumer meters

Written before the test half is opened. It is committed together with the frozen settings
(`config/lv_outage_params_v2.yaml`) and the learned phase groups (`results/final/phase3/phase_groups.json`).
Design: `results/final/phase3_design_gate.md` §6–§10, §13–§14 (approved 2026-12-01). Code:
`src/data_source/lv_overlay.py` (Layer 1, label module), `src/analytics/lv_outage.py` (engine),
`src/analytics/evaluate.py` (`lv_match`, `lv_summary`, `lv_paired_time`, `lv_dt_baseline`) and `scripts/run_lv_overlay.py`.
**The test is run once (`run_lv_overlay.py test`), and whatever comes out is reported.**

## Data

- **Event set:** `results/final/phase3/lv_events.parquet` (stream `lv_overlay.events/v2`). It holds 1,800 LV events (circuit or busbar),
  100 DT failures and the 200 cleared HV faults of dataset v2. Split: `results/final/phase3/split.yaml`, committed before any engine run.
- **Test half:** the `test` ids of `split.yaml`. The engine never sees which event a push belongs to. The stream of a half holds only that half's events.

## Frozen settings

`config/lv_outage_params_v2.yaml`, tuned on the tune half only, at the nominal member with the GIS at 5 % error:
- grid: W ∈ {30, 60, 120, 300, 600} s, θ_full ∈ {0.5, …, 0.9}, θ_part ∈ {0.05, 0.1, 0.2, 0.3}, n_min ∈ {1, 2};
- objective: primary accuracy on the tune half; ties go to the smaller W, then the grid order;
- phase groups are learned from the tune-half incidents of the chosen settings.

Values: **W = 30 s, θ_full = 0.9, θ_part = 0.05, n_min = 1, phase groups on**.
- Tune-half primary: 0.9426 (804 of 853).
- Phase groups: 256 groups on 101 of the 102 circuits (`phase_groups.json`).
- The full grid is in `tuning.json` and the exact member list in `preregistration.json`.

Two things are stated **before the test**:
1. The optimum sits on the edge of the approved grid for θ_full (largest value), θ_part (smallest) and n_min (smallest).
   W = 30, 60, 120 and 600 s tie at 0.9426 and the tie rule picks 30 s. The grid is not widened after the fact.
2. At the nominal member there is no push loss and the delay is fixed, so all Last Gasps of one outage arrive together and the
   shortest window suffices. When retries spread the arrivals (30 s apart), a 30 s window can split one outage into several
   incidents. The loss-with-3-attempts members and the W curve will show this, and it is reported as found.

**Deviation from the gate design, made before any result:** the gate's spill share θ_spill is replaced by n_min, the minimum number of
dark meters for a partial circuit call. Spill is handled by θ_part, because a GIS error moves a meter only within its own DT.

## Primary metric

**Operated-device accuracy on the LV-protection outages of the test half at the nominal member, with a Wilson 95 % interval.**
- LV-protection outages are outages of class `lv` (circuit, busbar and partner faults) whose operated device is an outgoing circuit or an
  incomer. Non-operations are excluded and counted.
- **Correct** means the matched prediction names the same device, and the phases it names equal the phases of the true dark set.
  A full operation names every phase present on the device. A partial one names each phase whose true members on the device are
  at least half in its dark subset.
- **Decision:** at window close, from pushes only.
- Outages with no observable report, where every affected meter is offline or every push is lost, count as misses.
- **Matching:** each true outage is matched greedily, one to one, by the highest Jaccard between the true and predicted dark
  sets. The decision must be at or after the operation and within one day. Unmatched predicted operations are false
  operations, and they are counted.

## Secondary metrics

1. Hierarchical accuracy (DT / incomer / circuit / device / device + phase), with Wilson intervals. The same split by
   one- or two-phase against three-phase operations, and by circuit against incomer operations.
2. Log-confirmed accuracy: the decision after the next daily event-log read, with log entries added.
3. Extent: mean Jaccard of the predicted and true dark sets over the LV-protection outages (misses count 0), with a bootstrap 95 % interval.
4. Time-to-locate = decision time − operation time, in simulated time. Median and p95 over correctly located outages.
5. Against the call baseline, on the LV-protection outages both locate correctly at **circuit level** (calls cannot name a phase):
   - median and p95 of both methods;
   - a paired bootstrap of the median difference (2,000 resamples);
   - paired accuracy differences at circuit level and at the primary level, with paired bootstrap intervals and exact McNemar tests.
6. DT-failure and feeder-outage class accuracy (device correct). Feeder outages are recognised and handed to the fault engine.
7. False operations (unmatched predicted operations).
8. **Robustness, one at a time around the nominal member, every member reported:**
   - push loss 0.01–0.5, with 1 and 3 attempts;
   - link delay 0, 30, 120, 600 s;
   - power-fail detection 0, 5, 60, 300 s;
   - DT Last Gasp loss 0.1, 0.5, 1.0;
   - offline share: synthetic 0.7, 2 and 5 % against the real V-b mask;
   - GIS error 0, 2, 10, 20 %;
   - `p_upstream` 0–0.5 applied to every unequal pair;
   - `p_upstream_equal` 0.25 and 0.75;
   - `p_no_operation` 0, 0.1, 0.2;
   - fault mix (1/3 each; all line-neutral; 0.5/0.5/0);
   - `p_busbar` 0.05 and 0.2;
   - overlap 0.05, 0.1, 0.25;
   - `p_partial` 0.5 and 1.

   Both baselines are reported at every member.
9. **Call baseline sweeps** at the nominal event member: `p_call` 0.01–0.2, mean delay 5–60 min, window 0–30 min.
10. **Descriptive W curve** (owner decision 6): test accuracy and time-to-locate at every W of the tuning grid, other settings
    frozen. It is descriptive, not a re-tuning.
11. **Ablation** (owner decision 6): the engine with phase-group learning off at the nominal member, with a paired bootstrap of
    the difference. Its benefit depends on how many tune-half single-phase incidents each circuit had [our choice: groups are
    learned only from tune-half incidents], and that count is reported with the result.

## Baselines

- **DT meter (generous):** it knows the DT and the phase of every LV operation and every DT or feeder outage at the operation time,
  with zero delay. **It scores 0 on the primary by construction**, because it never names a circuit or pillar. Its comparisons
  are at DT + phase level and on time.
- **Customer calls:** every consumer in the dark, online or not, calls with `p_call` after an exponential delay. Calls are mapped
  through the same GIS. The baseline names the smallest device holding every caller within the window after the first call, and
  time counts from the first call (DERC 2017 Sch. I item 14(a)). It cannot name a phase.

## Claims

The nominal member is a demonstration setting and carries no claim. A claim is the primary at nominal with its interval, read
together with the robustness curves. Limitations stated in advance:
- outages are given and do not appear in the energy data;
- fault position within a circuit is not modelled;
- selectivity is swept where it is unproven;
- the GIS error is swept;
- voltage events are excluded;
- fuses are the 1993 IS 13703 edition with Siemens 3NA data as representative links;
- offline meters record nothing;
- consumers report their DT's terminal voltage, so voltage-derived phase is forbidden and not used.
