# Checkpoint 3: LV outage location from consumer meters (Phase 3)

Date: 2026-12-01. Branch `feat/dataset-v2`, built on `fb1e676` (Checkpoint 2). **[our choice]** marks values or choices without a cited
source. The design, the fuse data and their page references are in `results/final/phase3_design_gate.md` (§1–§12 the gate, §13 the
Siemens addendum, §14 the pre-registration additions). The pre-registration is `results/final/phase3/preregistration.md` (commit `83c29cc`).

## 1. Outcome

**Done; stopped at Checkpoint 3.** The test half was opened once (`scripts/run_lv_overlay.py test`, 2026-12-01 19:49–21:02, after
commit `83c29cc`). All 49 pre-registered members, both baselines, the ablation, the W curve and the call sweeps ran in that single run.
No setting was changed after the test. Every number below comes from `results/final/phase3/test_results.json`
(SHA-256 `a49ec101…`, recorded in `results/final/phase3/progress.json`).

**Primary (pre-registered):** operated-device accuracy, with phase for one- or two-phase operations, on the LV-protection outages of the
test half at the nominal member:

> **0.933, Wilson 95 % [0.915, 0.948]; 811 of 869.**
>
> **Operation precision, quoted with it:** the engine predicted 1,137 operations at nominal, of which 128 are false (unmatched to any
> true outage). The retry members (3 attempts) raise the false count to 248, 568, 2,636 and 4,937 at push loss 0.05, 0.1, 0.2 and 0.5
> while the primary stays near 0.93 (§3 item 3, §4.1).

The tune-half value at the frozen settings was 0.943 (804 of 853). The test interval contains it.

| Level (nominal, test half, n = 869) | Engine (pushes only) | Customer calls | DT meter (generous) |
|---|---|---|---|
| DT | 0.988 [0.979, 0.994] | 0.639 [0.606, 0.670] | 1.000 [0.996, 1.000] |
| Incomer | 0.983 [0.972, 0.990] | 0.618 [0.585, 0.650] | 0 |
| Circuit | 0.977 [0.965, 0.985] | 0.564 [0.531, 0.596] | 0 |
| Device (circuit or incomer) | 0.977 [0.965, 0.985] | 0.564 [0.531, 0.596] | 0 |
| **Device + phase (primary)** | **0.933 [0.915, 0.948]** | 0.079 [0.063, 0.099] | **0 [0, 0.004]** (by construction) |
| Extent, mean Jaccard (bootstrap 95 %) | 0.935 [0.926, 0.943] | 0.289 [0.269, 0.309] | – |
| Time to locate, median / p95 (correct only) | 36 s / 36 s | 759 s / 2,474 s | 0 s (by construction) |
| DT-failure class (device right) | 50/50 | 38/50 | 50/50 |
| Feeder outages recognised | 100/100 | 100/100 | 100/100 |

Split of the primary at nominal:

| Subset | Accuracy [95 %] |
|---|---|
| One- or two-phase operations (n = 780) | 0.932 [0.912, 0.948] |
| Three-phase operations (n = 89) | 0.944 [0.875, 0.976] |
| Circuit operations (n = 728) | 0.937 [0.917, 0.952] |
| Incomer operations (n = 141) | 0.915 [0.857, 0.951] |
| Log-confirmed, decision after the next daily event-log read | 0.932 [0.913, 0.947]; median 11.2 h, p95 22.7 h after the operation |

Other counts at nominal:
- 31 non-operations (`p_no_operation` 0.05), excluded from the primary and counted.
- 1,137 predicted operations, of which **128 are false operations**: unmatched to any true outage. §3 item 3 explains them.
- 1,273,633 pushes generated, none lost.

## 2. What consumer meters add

**Over the DT meter.**
- The DT-meter baseline is generous: it knows the DT and the phase of every operation, with zero delay. At DT level it is better than the
  engine (1.000 against 0.988) and faster (0 s against 36 s).
- What it cannot do is name the device. It scores **0 on the primary by construction**. With consumer meters the engine names:
  - the operated circuit or incomer in 97.7 % of LV-protection outages;
  - the device and its phase in 93.3 %;
  - the dark set with a mean Jaccard of 0.935.
- The DT-failure class does not depend on the DT meter at all. With every DT Last Gasp lost (`dt_lg_loss_1.0`), the engine still names
  all 50 DT failures, because all of the DT's consumers go dark.

**Over customer calls** (nominal call model: `p_call` 0.05, mean delay 900 s, window 600 s; paired on the same 869 outages):

| Paired comparison, nominal | Engine − calls [95 %, paired bootstrap, 2,000 resamples] | McNemar (engine only / calls only) |
|---|---|---|
| Accuracy at circuit level | **+0.413 [+0.377, +0.448]** | 366 / 7, p = 2e-98 |
| Accuracy at the primary level | **+0.854 [+0.829, +0.878]** | 747 / 5, p = 2e-214 |
| Median time to locate, outages both locate at circuit level (n = 483) | **−906 s [−949, −838]**; engine 36 s against calls 942 s; p95 36 s against 2,670 s | – |

Calls cannot name a phase. Their primary score (0.079) comes only from three-phase operations, where the right circuit is the right
answer. Across the call sweeps (§4.3), even the most favourable call member stays well below the engine:

| Call member | Circuit level | Time difference |
|---|---|---|
| `p_call` 0.2 | 0.835 [0.809, 0.859] | −723 s [−747, −700] |
| window 0 | 0.565 | −490 s [−563, −402] |

The engine is at least 8 minutes faster in every call member. Calls do not depend on the AMI.

## 3. Findings you should know (said plainly)

1. **The pre-registered phase-group learning made the engine worse on the test half.**
   - Ablation with groups off: primary **0.965 [0.951, 0.976]** (839/869). Paired difference, groups on − off: **−0.032 [−0.045, −0.021]**.
     McNemar: 0 outages right only with groups, 28 right only without, p = 7e-9.
   - Circuit level is identical (0.977 both). The loss is entirely the named phases of one- and two-phase operations.
   - Cause, read from the frozen groups and the code (no re-run):
     - 21 of the 256 tune-learned groups contain meters of more than one true phase, and 6 have two phases each holding ≥ 25 % of the
       group. A one-phase dark set that covers ≥ 25 % of such a group (`GROUP_EXPAND_SHARE` [our choice]) pulls in the other phase, so
       the engine names two phases.
     - The groups were learned with merging at Jaccard ≥ 0.5 (`GROUP_MERGE_JACCARD` [our choice]), so a two-phase dark set can absorb a
       one-phase group.
     - In tuning, groups were learned from the tune half and scored on the same tune half. That is in-sample, so this harm could not
       show. All 200 tuning rows had groups on; groups-off was never scored on the tune half.
   - Data behind the groups: the tune half had 512 one-phase circuit operations, a median of 5 per circuit (0 to 13). One circuit had
     none and 5 had fewer than 3. The groups number 256 on 101 circuits, a median of 2 per circuit.
   - Per the rules, the frozen engine (groups on) is the reported result. Groups-off is a descriptive ablation and carries no claim.
2. **The edge-of-grid θ_part decides the remaining errors at dt_675.** In dataset v2, dt_675_1/2/3 are phase-imbalanced (275 a / 39 b /
   164 c households each). Their pillar P3 circuits each hold **one** phase-b meter among 19–22 GIS-mapped meters.
   - A phase-b fuse operation darkens one meter, a coverage of 1/20 to 1/22. That is below θ_part = 0.05 (the smallest grid value), so
     nothing is located. This accounts for **all 10 misses**, and therefore all 10 DT-level errors.
   - The same structure causes 5 of the 10 wrong-device cases: phase-b incomer operations at dt_675 P3 that the engine names as circuit
     C6, where most of the phase-b meters sit.
   - `n_min` = 1 would allow a one-meter partial; θ_part is what blocks it. This was stated as edge-of-grid before the test and was not
     changed.
3. **False operations.** Nominal has 128 unmatched predicted operations against 869 + 50 + 100 true outages.
   - They follow the GIS error almost one for one: **4 at 0 %**, 77 at 2 %, 128 at 5 %, 278 at 10 %, 601 at 20 %.
   - With θ_part = 0.05 and `n_min` = 1, a GIS-misplaced dark meter is enough to call a partial operation on a small neighbouring circuit.
   - Under push loss with 3 attempts, retries arrive 30 s apart, outside the 30 s window, and form extra incidents. False operations then
     rise to 248 at loss 0.05, 568 at 0.1, 2,636 at 0.2 and 4,937 at 0.5, while the primary stays at 0.933 (0.901 at loss 0.5): matching
     takes the best-Jaccard incident.
   - This is the W = 30 s trade-off stated before the test (pre-registration, "two things stated before the test", item 2). **An operator
     would see these as repeated or spurious alarms**; the primary does not show it.
4. **Five incomer operations are structurally unidentifiable from consumer meters.** dt_611_1, dt_645_1, dt_652_1 and dt_692_1 have a
   single pillar with a single incomer.
   - A three-phase operation of that incomer darkens exactly the DT's consumers, so the engine names a DT failure: 0 of 5 right.
   - Only the absence of the DT meter's own Last Gasp separates the two cases, and the frozen engine does not use absence of a push.
   - One- and two-phase incomer operations on the same DTs were all right (18/18).
5. **Log-confirmed decisions were not better at nominal.**
   - Primary 0.932 against 0.933; feeder 99/100 against 100/100. One outage and one feeder event became worse when the day's log entries
     were added. I did not trace them, because that needs a re-run on the test stream.
   - The log matters under heavy push loss: at loss 0.5 with one attempt, pushes give **0.690 [0.659, 0.720]** and the log-confirmed
     decision, taken after the next daily read, gives **0.911**.
6. **Timing members shift time only, as designed.**
   - Link delay and power-fail detection move time-to-locate one for one: 31–631 s and 35–335 s. They leave accuracy unchanged, because
     the shift is identical within an outage at nominal.
   - The p95 equals the median at every member: the timing model has no jitter at nominal, so time is a constant per member, not a
     distribution. This is a property of the meter model (Checkpoint 2 decision 4), not a finding about real AMI latency.

## 4. Robustness (one at a time around the nominal member; every member reported)

### 4.1 Engine, calls and the DT baseline per member

The primary interval is Wilson 95 %. The column definitions:
- "circuit" is circuit-level accuracy; "Jaccard" is the mean extent.
- "t50/t95" is time to locate for correct decisions.
- "calls" columns are the customer-call baseline at the nominal call model.
- The DT baseline is 1.000 at DT level and 0 at device level in every member, and names all 50 DT failures in every member.

Members are named as in `preregistration.json`:
- `loss_x` is push loss with 1 attempt; `_attempts3` is 3 attempts.
- `fault_mix_a_b_c` is the shares of (line-neutral, line-line, three-phase).
- n changes with `p_no_operation` and `p_overlap`.

| Member | n | Primary [95 %] | Circuit | DT class | Feeder | Jaccard | t50/t95 (s) | False ops | Log-conf. primary | Calls primary | Calls circuit | Calls t50 (s) | Pushes lost / generated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| nominal | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 36/36 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| loss_0.01 | 869 | 0.936 [0.917, 0.950] | 0.977 | 50/50 | 100/100 | 0.932 | 36/36 | 127 | 0.932 | 0.079 | 0.564 | 759 | 12,812 / 1,273,633 |
| loss_0.01_attempts3 | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 36/36 | 133 | 0.932 | 0.079 | 0.564 | 759 | 1 / 1,273,633 |
| loss_0.05 | 869 | 0.928 [0.908, 0.943] | 0.968 | 50/50 | 100/100 | 0.915 | 36/36 | 134 | 0.931 | 0.079 | 0.564 | 759 | 63,718 / 1,273,633 |
| loss_0.05_attempts3 | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.934 | 36/36 | 248 | 0.932 | 0.079 | 0.564 | 759 | 155 / 1,273,633 |
| loss_0.1 | 869 | 0.928 [0.908, 0.943] | 0.967 | 50/50 | 100/100 | 0.899 | 36/36 | 132 | 0.930 | 0.079 | 0.564 | 759 | 127,252 / 1,273,633 |
| loss_0.1_attempts3 | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.932 | 36/36 | 568 | 0.932 | 0.079 | 0.564 | 759 | 1,226 / 1,273,633 |
| loss_0.2 | 869 | 0.917 [0.897, 0.934] | 0.960 | 50/50 | 100/100 | 0.866 | 36/36 | 127 | 0.925 | 0.079 | 0.564 | 759 | 254,220 / 1,273,633 |
| loss_0.2_attempts3 | 869 | 0.933 [0.915, 0.948] | 0.975 | 50/50 | 100/100 | 0.925 | 36/36 | 2,636 | 0.933 | 0.079 | 0.564 | 759 | 9,886 / 1,273,633 |
| loss_0.5 | 869 | 0.690 [0.659, 0.720] | 0.908 | 50/50 | 100/100 | 0.729 | 36/36 | 71 | 0.911 | 0.079 | 0.564 | 759 | 636,121 / 1,273,633 |
| loss_0.5_attempts3 | 869 | 0.901 [0.879, 0.919] | 0.951 | 50/50 | 100/100 | 0.843 | 36/36 | 4,937 | 0.928 | 0.079 | 0.564 | 759 | 158,874 / 1,273,633 |
| delay_0s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 31/31 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| delay_30s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 61/61 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| delay_120s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 151/151 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| delay_600s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 631/631 | 128 | 0.928 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| detection_0s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 35/35 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| detection_5s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 40/40 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| detection_60s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 95/95 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| detection_300s | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 335/335 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| dt_lg_loss_0.1 | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 36/36 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| dt_lg_loss_0.5 | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 36/36 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| dt_lg_loss_1.0 | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.935 | 36/36 | 128 | 0.932 | 0.079 | 0.564 | 759 | 0 / 1,273,633 |
| offline_0.007 | 869 | 0.934 [0.916, 0.949] | 0.978 | 50/50 | 100/100 | 0.934 | 36/36 | 128 | 0.933 | 0.079 | 0.564 | 759 | 0 / 1,273,490 |
| offline_0.02 | 869 | 0.934 [0.916, 0.949] | 0.978 | 50/50 | 100/100 | 0.931 | 36/36 | 135 | 0.933 | 0.079 | 0.564 | 759 | 0 / 1,257,136 |
| offline_0.05 | 869 | 0.929 [0.910, 0.944] | 0.978 | 50/50 | 100/100 | 0.922 | 36/36 | 170 | 0.928 | 0.079 | 0.564 | 759 | 0 / 1,218,159 |
| gis_0.0 | 869 | 0.937 [0.919, 0.951] | 0.992 | 50/50 | 100/100 | 0.989 | 36/36 | 4 | 0.936 | 0.083 | 0.582 | 721 | 0 / 1,273,633 |
| gis_0.02 | 869 | 0.939 [0.921, 0.953] | 0.987 | 50/50 | 100/100 | 0.967 | 36/36 | 77 | 0.938 | 0.082 | 0.573 | 723 | 0 / 1,273,633 |
| gis_0.1 | 869 | 0.921 [0.901, 0.937] | 0.960 | 50/50 | 100/100 | 0.904 | 36/36 | 278 | 0.919 | 0.078 | 0.532 | 865 | 0 / 1,273,633 |
| gis_0.2 | 869 | 0.880 [0.857, 0.900] | 0.925 | 50/50 | 100/100 | 0.859 | 36/36 | 601 | 0.879 | 0.071 | 0.470 | 981 | 0 / 1,273,633 |
| p_upstream_0.0 | 869 | 0.934 [0.916, 0.949] | 0.978 | 50/50 | 100/100 | 0.934 | 36/36 | 116 | 0.933 | 0.078 | 0.562 | 730 | 0 / 1,269,131 |
| p_upstream_0.05 | 869 | 0.932 [0.913, 0.947] | 0.976 | 50/50 | 100/100 | 0.935 | 36/36 | 131 | 0.931 | 0.079 | 0.566 | 786 | 0 / 1,276,681 |
| p_upstream_0.1 | 869 | 0.931 [0.912, 0.946] | 0.976 | 50/50 | 100/100 | 0.937 | 36/36 | 160 | 0.930 | 0.079 | 0.571 | 759 | 0 / 1,282,426 |
| p_upstream_0.25 | 869 | 0.923 [0.903, 0.939] | 0.967 | 50/50 | 100/100 | 0.934 | 36/36 | 206 | 0.922 | 0.078 | 0.575 | 723 | 0 / 1,295,756 |
| p_upstream_0.5 | 869 | 0.917 [0.897, 0.934] | 0.960 | 50/50 | 100/100 | 0.937 | 36/36 | 289 | 0.916 | 0.079 | 0.586 | 719 | 0 / 1,321,156 |
| p_upstream_equal_0.25 | 869 | 0.936 [0.917, 0.950] | 0.979 | 50/50 | 100/100 | 0.935 | 36/36 | 124 | 0.934 | 0.079 | 0.559 | 759 | 0 / 1,272,395 |
| p_upstream_equal_0.75 | 869 | 0.932 [0.913, 0.947] | 0.976 | 50/50 | 100/100 | 0.934 | 36/36 | 132 | 0.931 | 0.079 | 0.563 | 733 | 0 / 1,275,041 |
| p_no_operation_0.0 | 900 | 0.933 [0.915, 0.948] | 0.978 | 50/50 | 100/100 | 0.935 | 36/36 | 132 | 0.932 | 0.080 | 0.567 | 747 | 0 / 1,275,789 |
| p_no_operation_0.1 | 810 | 0.932 [0.913, 0.947] | 0.975 | 50/50 | 100/100 | 0.934 | 36/36 | 123 | 0.931 | 0.075 | 0.565 | 733 | 0 / 1,269,719 |
| p_no_operation_0.2 | 723 | 0.934 [0.913, 0.950] | 0.976 | 50/50 | 100/100 | 0.934 | 36/36 | 109 | 0.932 | 0.076 | 0.563 | 724 | 0 / 1,262,788 |
| fault_mix_0.333333_0.333333_0.333334 | 869 | 0.940 [0.922, 0.954] | 0.977 | 50/50 | 100/100 | 0.936 | 36/36 | 176 | 0.939 | 0.254 | 0.663 | 785 | 0 / 1,306,396 |
| fault_mix_1_0_0 | 869 | 0.934 [0.916, 0.949] | 0.975 | 50/50 | 100/100 | 0.929 | 36/36 | 90 | 0.933 | 0.000 | 0.496 | – | 0 / 1,249,425 |
| fault_mix_0.5_0.5_0 | 869 | 0.930 [0.911, 0.945] | 0.986 | 50/50 | 100/100 | 0.939 | 36/36 | 128 | 0.929 | 0.000 | 0.589 | – | 0 / 1,278,336 |
| p_busbar_0.05 | 869 | 0.934 [0.916, 0.949] | 0.979 | 50/50 | 100/100 | 0.934 | 36/36 | 109 | 0.933 | 0.081 | 0.554 | 854 | 0 / 1,265,382 |
| p_busbar_0.2 | 869 | 0.933 [0.915, 0.948] | 0.977 | 50/50 | 100/100 | 0.937 | 36/36 | 152 | 0.932 | 0.083 | 0.575 | 767 | 0 / 1,286,797 |
| p_overlap_0.05 | 906 | 0.935 [0.917, 0.949] | 0.978 | 50/50 | 100/100 | 0.935 | 36/36 | 130 | 0.934 | 0.078 | 0.546 | 733 | 0 / 1,275,849 |
| p_overlap_0.1 | 954 | 0.933 [0.915, 0.947] | 0.979 | 50/50 | 100/100 | 0.935 | 36/36 | 135 | 0.932 | 0.077 | 0.529 | 733 | 0 / 1,278,665 |
| p_overlap_0.25 | 1060 | 0.934 [0.917, 0.947] | 0.981 | 50/50 | 100/100 | 0.935 | 36/36 | 142 | 0.932 | 0.074 | 0.506 | 793 | 0 / 1,284,791 |
| p_partial_0.5 | 869 | 0.932 [0.913, 0.947] | 0.979 | 50/50 | 100/100 | 0.934 | 36/36 | 117 | 0.931 | 0.036 | 0.540 | 800 | 0 / 1,264,791 |
| p_partial_1.0 | 869 | 0.928 [0.908, 0.943] | 0.979 | 50/50 | 100/100 | 0.933 | 36/36 | 103 | 0.926 | 0.000 | 0.528 | – | 0 / 1,257,170 |

### 4.2 Paired comparisons with calls, per member

"Time" is the median of (engine − calls) on outages that both locate correctly at circuit level. The accuracy differences are paired over
all LV-protection outages. McNemar b/c counts outages right only by the engine / only by calls.

| Member | Time: engine − calls, median (s) [95 %], n | Circuit-level acc. diff [95 %], McNemar b/c | Primary acc. diff [95 %] | Non-ops |
|---|---|---|---|---|
| nominal | −906 [−949, −838], 483 | +0.413 [+0.377, +0.448], 366/7 | +0.854 [+0.829, +0.878] | 31 |
| loss_0.01 | −906 [−949, −838], 483 | +0.413 [+0.379, +0.445], 366/7 | +0.856 [+0.832, +0.879] | 31 |
| loss_0.01_attempts3 | −906 [−949, −838], 483 | +0.413 [+0.381, +0.448], 366/7 | +0.854 [+0.829, +0.878] | 31 |
| loss_0.05 | −906 [−949, −837], 482 | +0.404 [+0.371, +0.436], 359/8 | +0.848 [+0.823, +0.872] | 31 |
| loss_0.05_attempts3 | −906 [−949, −838], 483 | +0.413 [+0.379, +0.446], 366/7 | +0.854 [+0.829, +0.876] | 31 |
| loss_0.1 | −906 [−949, −837], 483 | +0.403 [+0.369, +0.435], 357/7 | +0.848 [+0.823, +0.872] | 31 |
| loss_0.1_attempts3 | −906 [−949, −838], 483 | +0.413 [+0.380, +0.446], 366/7 | +0.854 [+0.831, +0.878] | 31 |
| loss_0.2 | −906 [−949, −836], 486 | +0.396 [+0.365, +0.428], 348/4 | +0.838 [+0.812, +0.863] | 31 |
| loss_0.2_attempts3 | −906 [−949, −837], 483 | +0.411 [+0.379, +0.445], 364/7 | +0.854 [+0.830, +0.878] | 31 |
| loss_0.5 | −900 [−946, −828], 475 | +0.344 [+0.312, +0.380], 314/15 | +0.611 [+0.573, +0.647] | 31 |
| loss_0.5_attempts3 | −906 [−948, −833], 485 | +0.387 [+0.354, +0.420], 341/5 | +0.822 [+0.796, +0.847] | 31 |
| delay_0s | −911 [−954, −842], 483 | +0.413 [+0.381, +0.446], 366/7 | +0.854 [+0.830, +0.878] | 31 |
| delay_30s | −881 [−924, −813], 483 | +0.413 [+0.380, +0.445], 366/7 | +0.854 [+0.829, +0.878] | 31 |
| delay_120s | −791 [−834, −723], 483 | +0.413 [+0.380, +0.449], 366/7 | +0.854 [+0.830, +0.877] | 31 |
| delay_600s | −311 [−354, −242], 483 | +0.413 [+0.380, +0.445], 366/7 | +0.854 [+0.829, +0.879] | 31 |
| detection_0s | −907 [−950, −838], 483 | +0.413 [+0.380, +0.449], 366/7 | +0.854 [+0.830, +0.877] | 31 |
| detection_5s | −902 [−945, −834], 483 | +0.413 [+0.380, +0.445], 366/7 | +0.854 [+0.829, +0.877] | 31 |
| detection_60s | −847 [−890, −779], 483 | +0.413 [+0.383, +0.446], 366/7 | +0.854 [+0.829, +0.878] | 31 |
| detection_300s | −607 [−650, −539], 483 | +0.413 [+0.381, +0.448], 366/7 | +0.854 [+0.827, +0.878] | 31 |
| dt_lg_loss_0.1 | −906 [−949, −838], 483 | +0.413 [+0.380, +0.446], 366/7 | +0.854 [+0.829, +0.878] | 31 |
| dt_lg_loss_0.5 | −906 [−949, −837], 483 | +0.413 [+0.379, +0.448], 366/7 | +0.854 [+0.829, +0.877] | 31 |
| dt_lg_loss_1.0 | −906 [−949, −838], 483 | +0.413 [+0.381, +0.448], 366/7 | +0.854 [+0.830, +0.879] | 31 |
| offline_0.007 | −906 [−948, −837], 484 | +0.414 [+0.381, +0.448], 366/6 | +0.855 [+0.830, +0.878] | 31 |
| offline_0.02 | −906 [−949, −837], 484 | +0.414 [+0.381, +0.448], 366/6 | +0.855 [+0.829, +0.879] | 31 |
| offline_0.05 | −906 [−949, −837], 484 | +0.414 [+0.380, +0.448], 366/6 | +0.849 [+0.824, +0.873] | 31 |
| gis_0.0 | −873 [−925, −809], 500 | +0.410 [+0.376, +0.446], 362/6 | +0.854 [+0.830, +0.878] | 31 |
| gis_0.02 | −887 [−930, −817], 491 | +0.414 [+0.381, +0.448], 367/7 | +0.857 [+0.833, +0.881] | 31 |
| gis_0.1 | −925 [−1004, −876], 455 | +0.428 [+0.395, +0.463], 379/7 | +0.842 [+0.818, +0.868] | 31 |
| gis_0.2 | −1071 [−1152, −949], 397 | +0.456 [+0.421, +0.490], 407/11 | +0.809 [+0.782, +0.835] | 31 |
| p_upstream_0.0 | −914 [−952, −846], 482 | +0.417 [+0.384, +0.451], 368/6 | +0.856 [+0.831, +0.879] | 31 |
| p_upstream_0.05 | −906 [−954, −835], 484 | +0.410 [+0.376, +0.444], 364/8 | +0.853 [+0.827, +0.877] | 31 |
| p_upstream_0.1 | −868 [−920, −799], 488 | +0.405 [+0.368, +0.440], 360/8 | +0.852 [+0.826, +0.876] | 31 |
| p_upstream_0.25 | −837 [−916, −785], 490 | +0.391 [+0.356, +0.425], 350/10 | +0.845 [+0.817, +0.870] | 31 |
| p_upstream_0.5 | −782 [−825, −749], 496 | +0.374 [+0.341, +0.409], 338/13 | +0.838 [+0.811, +0.863] | 31 |
| p_upstream_equal_0.25 | −914 [−958, −841], 481 | +0.420 [+0.387, +0.452], 370/5 | +0.856 [+0.831, +0.880] | 31 |
| p_upstream_equal_0.75 | −902 [−946, −828], 482 | +0.413 [+0.377, +0.446], 366/7 | +0.853 [+0.829, +0.877] | 31 |
| p_no_operation_0.0 | −906 [−949, −838], 503 | +0.411 [+0.380, +0.442], 377/7 | +0.853 [+0.829, +0.878] | 0 |
| p_no_operation_0.1 | −913 [−955, −833], 451 | +0.410 [+0.375, +0.446], 339/7 | +0.857 [+0.831, +0.881] | 90 |
| p_no_operation_0.2 | −915 [−985, −837], 402 | +0.414 [+0.378, +0.450], 304/5 | +0.858 [+0.828, +0.885] | 177 |
| fault_mix_0.333333_0.333333_0.333334 | −823 [−882, −783], 564 | +0.314 [+0.282, +0.349], 285/12 | +0.686 [+0.654, +0.718] | 31 |
| fault_mix_1_0_0 | −947 [−1018, −899], 429 | +0.479 [+0.446, +0.511], 418/2 | +0.934 [+0.917, +0.951] | 31 |
| fault_mix_0.5_0.5_0 | −866 [−915, −798], 511 | +0.397 [+0.366, +0.432], 346/1 | +0.930 [+0.913, +0.946] | 31 |
| p_busbar_0.05 | −920 [−999, −863], 476 | +0.426 [+0.391, +0.458], 375/5 | +0.854 [+0.830, +0.878] | 31 |
| p_busbar_0.2 | −836 [−906, −778], 493 | +0.402 [+0.366, +0.434], 356/7 | +0.850 [+0.825, +0.873] | 31 |
| p_overlap_0.05 | −917 [−974, −854], 488 | +0.432 [+0.398, +0.464], 398/7 | +0.857 [+0.833, +0.881] | 32 |
| p_overlap_0.1 | −918 [−979, −856], 498 | +0.450 [+0.416, +0.482], 436/7 | +0.856 [+0.831, +0.879] | 32 |
| p_overlap_0.25 | −945 [−1028, −890], 529 | +0.475 [+0.445, +0.506], 511/7 | +0.860 [+0.837, +0.881] | 39 |
| p_partial_0.5 | −917 [−971, −856], 466 | +0.440 [+0.406, +0.474], 385/3 | +0.896 [+0.876, +0.917] | 31 |
| p_partial_1.0 | −923 [−985, −868], 457 | +0.451 [+0.418, +0.486], 394/2 | +0.928 [+0.909, +0.945] | 31 |

What the curves show:

| Sweep | Effect on the primary (0.933 at nominal) | Notes |
|---|---|---|
| Push loss, 1 attempt | 0.928 at 0.05; 0.917 at 0.2; **0.690 at 0.5** | Strongest effect of any sweep. |
| Push loss, 3 attempts | 0.933 at up to 0.2; 0.901 at 0.5 | False operations rise sharply (§3 item 3). |
| GIS error | 0.937 at 0 %, **0.880 at 20 %** | Circuit level falls from 0.992 to 0.925. |
| `p_upstream` on every unequal pair | 0.934 at 0, **0.917 at 0.5** | Unproven selectivity costs little in accuracy but adds false operations (116 to 289). |
| Synthetic offline share up to 5 % | 0.929–0.934 | – |
| `p_no_operation` | 0.932–0.934 | – |
| `p_busbar` | 0.933–0.934 | – |
| Overlap up to 0.25 | 0.933–0.935 | – |
| `p_partial` | 0.928–0.932 | – |
| Fault mix | 0.930–0.940 | – |
| DT Last Gasp loss | no effect on any LV metric or on the DT class | – |

### 4.3 Call-baseline sweeps (nominal event member)

The nominal call model is `p_call` 0.05, mean delay 900 s and window 600 s; each row changes one of them.

| Call member | Primary | Circuit level [95 %] | DT class | Calls t50 / t95 (s) | Engine − calls, median time (s) [95 %], n |
|---|---|---|---|---|---|
| nominal | 0.079 | 0.564 [0.531, 0.596] | 38/50 | 759 / 2,474 | −906 [−949, −838], 483 |
| p_call 0.01 | 0.031 | 0.188 [0.163, 0.215] | 25/50 | 910 / 2,646 | −1,207 [−1,331, −1,060], 160 |
| p_call 0.1 | 0.090 | 0.731 [0.700, 0.759] | 38/50 | 702 / 2,433 | −808 [−841, −770], 625 |
| p_call 0.2 | 0.098 | 0.835 [0.809, 0.859] | 38/50 | 711 / 1,548 | −723 [−747, −700], 714 |
| mean delay 300 s | 0.074 | 0.555 [0.521, 0.587] | 38/50 | 641 / 1,273 | −672 [−684, −650], 475 |
| mean delay 1,800 s | 0.077 | 0.554 [0.520, 0.586] | 38/50 | 866 / 3,878 | −1,275 [−1,422, −1,174], 475 |
| mean delay 3,600 s | 0.076 | 0.520 [0.487, 0.553] | 37/50 | 1,457 / 7,424 | −1,984 [−2,253, −1,798], 446 |
| window 0 s | 0.058 | 0.565 [0.532, 0.598] | 0/50 | 294 / 12,073 | −490 [−563, −402], 489 |
| window 1,800 s | 0.070 | 0.522 [0.489, 0.555] | 36/50 | 1,924 / 3,827 | −2,106 [−2,147, −2,033], 447 |

### 4.4 Descriptive W curve (owner decision 6; other settings frozen, no re-tuning)

| W (s) | Primary [95 %] | Time to locate, median = p95 (s) |
|---|---|---|
| **30 (frozen)** | 0.933 [0.915, 0.948] | 36 |
| 60 | 0.933 [0.915, 0.948] | 66 |
| 120 | 0.930 [0.911, 0.945] | 126 |
| 300 | 0.928 [0.908, 0.943] | 306 |
| 600 | 0.926 [0.907, 0.942] | 606 |

At nominal (no loss), accuracy is flat to slightly falling with W, while time grows by W. A wider window merges unrelated nearby events.
The cost of the short window shows up in the false operations under retries (§3 item 3), not in this curve.

## 5. Limitations (stated in the pre-registration and confirmed)

- **Outages are given, not in the energy data.** LV outages exist only in the event stream; the dataset v2 profiles, daily energy and
  power flow do not show them (the overlay is for protection and mapping only).
- **Fault position within a circuit is not modelled.** A circuit fault is cleared by that circuit's link(s), wherever it is; fault
  impedance and arc resistance are not modelled. The gate used bolted faults at the DT LV bus.
- **Selectivity is swept where it is unproven.** 250/400 at 400 V (nominal 0.1) and 250/250 (nominal 0.5). The `p_upstream` and
  `p_upstream_equal` curves are part of the result.
- **The GIS error is swept** (0–20 %, nominal 5 % [our choice]). It moves a meter only within its own DT. It is the main source of false
  operations.
- **Voltage events are excluded**, and voltage-derived phase is forbidden (Checkpoint 2 decision 7). The engine's code is checked by a
  token test for forbidden names.
- **Fuses: the 1993 edition** of IS 13703-1, with Siemens 3NA data as representative gG links (owner decision 1). The coordination and
  I²t selectivity rest on the Siemens tables and on readings from the catalogue's pre-arcing charts (±5 % current tolerance).
- **Offline meters record nothing** on an offline day (Checkpoint 2 decision 2). Such meters are "unknown" to the engine, and their
  outages count as misses when no meter reports.
- **The timing model has no jitter at nominal.** Time-to-locate is a constant per member (§3 item 6); real HES latency is not measured
  here.
- **The tuned optimum sits on the grid edge** for θ_full, θ_part and n_min (stated before the test). The test confirms that the θ_part edge
  matters (§3 item 2).
- **Phase groups were tuned in-sample** and hurt out of sample (§3 item 1).
- **No LV fault statistics** in `docs/References`: `p_busbar`, the fault mix, `p_no_operation`, `p_partial` and the overlap are [our choice]
  grids, reported member by member. NPAG §9.20.1 is noted for `p_no_operation`, as in the gate.
- **The household-to-phase allocation of dataset v2 is kept.** It is strongly imbalanced at dt_675, and that drives §3 item 2.

## 6. Deviations from the brief and the gate design

| Deviation | When | Where recorded |
|---|---|---|
| The gate's spill share θ_spill was replaced by `n_min`, the minimum dark meters for a partial call. Spill is handled by θ_part, because a GIS error stays within the DT. | Before any result | `preregistration.md` |
| Pillar mapping rule corrected to "single type first, else the smallest combination". The first draft minimised over all combinations (3 × C-1 for 500 kVA). | At the gate, before your decisions | gate report §1–§12 |
| A-1 pillars as two sections with the link open (owner decision 2). 630 kVA as B-1 + 2 × C-1 (owner decision 3). | Owner decisions | gate §13 |
| `Outage.meters` and `build_events(voltage_events=False)` added to `src/data_source/consumer_meters.py`. Both are additive with defaults that keep Phase 2 behaviour. | Build | code, tests |
| No re-run on the test stream for diagnosis. §3 uses only the saved results, the frozen groups, the GIS and the truth tables. The tune-half counts in §3 item 1 come from the label module on the tune half, with no engine run. | After the test | this report |

## 7. Proposed doc changes (exact text; I did not edit `docs/`)

**`docs/Layer3_plan.md` §6, line 764.** Replace

> **Out of scope:** TimescaleDB and the dashboard, the LV network model, auto-reclose and protection coordination.

with

> **Out of scope:** TimescaleDB and the dashboard, an LV power-flow network model (LV voltage drop and LV losses), and auto-reclose. **LV overlay (Phase 3):** an LV fuse topology (BSES feeder pillars, Cl. 4–5; IS 13703 gG links with Siemens 3NA data as representative links) is used only for protection and outage mapping. It does not change the dataset v2 power flow, loads, AMI export, the 200 HV events or the relay. Coordination with the head relay was checked at all 13 DTs (NPAG §9.12.3) and I²t selectivity per fuse pair and fault voltage (`results/final/phase3_design_gate.md` §13); where selectivity is not proven, upstream operation is swept. Consumer-meter outage location on this overlay: operated-device accuracy 0.933 [0.915, 0.948] on the test half, with 1,137 predicted operations of which 128 are false at nominal (`results/final/checkpoint_3_report.md`).

**Construction fact 3** (programme brief). Replace

> No LV wires. DT meters sit on the LV side. LV loss λ can only be swept, never tuned.

with

> No LV wires in the power flow. DT meters sit on the LV side. LV loss λ can only be swept, never tuned. Phase 3 adds an LV overlay (pillars, fuse circuits, consumer-to-circuit placement) used only for protection and outage mapping. It carries no current and no voltage drop, so it does not change λ or any energy or voltage value.

**`docs/Layer3_plan.md` line 299, N3.** Replace the first sentence

> **N3:** λ is reported as a sweep and never tuned (the simulation has no LV wires, so tuning would only recover the injected value).

with

> **N3:** λ is reported as a sweep and never tuned (the simulation has no LV wires in its power flow, so tuning would only recover the injected value; the Phase 3 LV overlay is a protection and outage-mapping topology only and carries no current).

## 8. Files

- **Results** (`results/final/phase3/`):
  - `test_results.json`: every member, the baselines, paired tests, ablation, W curve and call sweeps.
  - `lv_outages_test_nominal.parquet`: true test outages at nominal; a label file.
  - `test_scores_nominal_engine.parquet` and `test_scores_nominal_calls.parquet`: per-outage scores at nominal; label files.
  - `progress.json`.
- **Label files** are in `leakage.LABEL_FILES`, and `lv_overlay` is in `LABEL_MODULES`. Only `src/analytics/evaluate.py` reads labels in
  `src/`. The §3 diagnostics are one-off evaluation reads, kept out of the repository.
- **Earlier Phase 3 commits:**
  - `f92da9d`: gate and Siemens addendum;
  - `2fbb904`: topology, GIS, event set, tune/test split, engine, before any engine run;
  - `83c29cc`: frozen settings, phase groups, pre-registration.

## 9. Commits and tests

- Full suite on the working copy before this commit, machine otherwise idle: **689 passed, 0 failed**, 1,220 s.
  - The count is unchanged from `83c29cc`. The Phase 3 tests (`tests/test_lv_overlay.py`, `tests/analytics/test_lv_outage.py`, the
    leakage guards) were added in `2fbb904`/`83c29cc`. No code changed after the test.
- **Phase 3 commits:**
  - `f92da9d`: gate and Siemens addendum;
  - `2fbb904`: topology, GIS, event set, split, engine;
  - `83c29cc`: frozen settings and pre-registration; full suite 689 passed.
  - "Phase 3: test half opened once; Checkpoint 3 report" (`ca103c6`: this report and the test results).
  - "Phase 3: owner decisions at Checkpoint 3" (§11 and the progress file; hash not recorded here).
- On the `83c29cc` suite run: `test_live_day` had a fixture timeout under host load, then passed in isolation and in the full re-run
  (recorded in that commit message).

## 10. Decisions for you

1. **Phase groups.** The frozen engine (groups on) is the result of record: 0.933. Do you want the report and the paper to lead with
   that and show groups-off (0.965) as the ablation? The alternative is to drop group learning from the method in later phases. Either
   way, this test half cannot be used again to choose.
2. **Absence of the DT meter's Last Gasp** would separate single-incomer outages from DT failures (§3 item 4). This is a method change,
   so it would need a new event set and test, or to be stated as future work.
3. **The doc text of §7.**

## 11. Owner decisions at Checkpoint 3 (2026-12-01)

Checkpoint 3 was approved. Decisions, also recorded in `results/final/progress.json` (`owner_decisions_checkpoint_3`):

| # | Decision |
|---|---|
| 1 | **Phase groups.** The frozen engine (groups on, **0.933 [0.915, 0.948]**) is the result of record and leads in every report. Groups-off (0.965) is shown only as a descriptive ablation, with no claim, and with its cause stated: the groups were learned and scored on the same tune half, so tuning could not show the harm. The final report recommends **dropping group learning**, and names out-of-sample tuning of learned components as future work. |
| 2 | **Absence of the DT meter's Last Gasp** for single-incomer DTs (§3 item 4): future work. No new event set and no new test. |
| 3 | **Doc text of §7:** approved; the owner applies it. `docs/` is not edited. |
| 4 | **Reporting rules.** Wherever the 0.933 primary is quoted (this report, the final report, the Phase 5 stub), operation precision is quoted next to it: 1,137 predicted operations and 128 false at nominal, plus the retry members. Also stated each time: (a) the call-baseline time advantage rests on an **unsourced call model** (`p_call`, mean delay and window are [our choice]; the sweeps in §4.3 show the dependence); (b) time to locate has **no jitter at nominal** (median equals p95; §3 item 6). |

Phase 4 runs in a new session.
