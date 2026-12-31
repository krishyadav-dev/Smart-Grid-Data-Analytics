# F4c report: does a drop come before the rise? (technical record for the authors, not paper text)

Status: **descriptive only.** Branch `revision/f4c-dip-recovery` (worktree `SmartGrid-wt/e4`, from `revision/integration`
ca51ebb). Design, streams and reading rules fixed in `preregistration.json` (commit 3688d8b, tag `revision-f4c-cp1`) before
any SGCC score or label was computed; scored once (`scored_once.json`, `score.log`, 525 s through the heavy queue). The
33,898 SGCC training labels were already read in aggregate by F4 and F4b, so this cannot validate anything; the 8,474 test
rows were never labelled. No independent review was run for this package.

## Question
F4 found that labelled SGCC thieves have a strong **upward** step against random peers. One reading: the labels mark theft
that **ended** inside the record (caught, then metered honestly again). That reading predicts a **drop followed by a
recovery**, not a plain rise. F4c measures that shape.

## Scores (on the peer log ratio, random groups of 448 as E4/F4; frozen `step_scan`, L 14)
- `t_up`: largest-t upward step over the whole record (F4's rise score).
- `t_down_pre`: largest-t downward step before that rise.
- `t_recovery`: largest-t upward step on the days after that drop.
- `dip = min(t_down_pre, t_recovery)`: high only for a clear drop then a clear recovery.
- control `bump`: the mirror shape (rise, then fall).

## Results (all from `results.json`; 33,898 rows, 2,880 thieves)

| Statistic (draw 0, raw kWh) | Point | 95 % interval | Key |
|---|---|---|---|
| AUC of `dip` (Q1) | 0.544 | [0.533, 0.555] | `primary_raw_draw0.point/ci95.auc_dip` |
| AUC of `t_up` (F4's rise) | 0.657 | [0.646, 0.667] | `...auc_up` |
| AUC(dip) − AUC(t_up) (Q2) | −0.112 | [−0.126, −0.100] | `...diff_dip_minus_up` |
| AUC of `t_down_pre` among rows with a rise (Q3) | 0.502 | [0.490, 0.513] | `...auc_down_pre_given_up` |
| AUC of `bump` (control) | 0.432 | [0.420, 0.444] | `...auc_bump` |

Reading by the pre-registered rule: Q1 higher, Q2 lower, Q3 no difference shown → **caught-thief reading INCONCLUSIVE**
(`reading`). Draws 1–2 give the same picture (dip 0.545 / 0.546, rise 0.653 / 0.652, drop-before-rise 0.504 / 0.503;
`stability_point_auc`).

Secondary (0-kWh days treated as missing, F4b rule): dip 0.572 [0.561, 0.583], rise 0.664 [0.653, 0.675], difference
−0.092 [−0.104, −0.081], drop-before-rise 0.514 [0.501, 0.526], bump 0.463 [0.452, 0.475]. By the same rule this reads
**SUPPORTED**, but only just: Q3's lower bound is 0.5008 (`secondary_zero_masked_draw0`, `secondary_reading`).

Descriptive (`descriptive_raw_draw0`): a drop before the rise exists for 77 % of thieves and 71 % of honest consumers, but
its strength is the same (median t 6.5 against 6.7); 12 % of thieves and 10 % of honest consumers exceed the honest 90th
percentile of drop strength. The rise itself is what differs (median t 14.1 against 6.3). Thieves' drops start somewhat
earlier in the record (median position 0.22 against 0.27).

## What this shows
- The thing that separates labelled thieves is the **rise**. A drop before it adds nothing: the dip shape separates far
  less than the rise alone (−0.11 AUC), and thieves' rises are not preceded by a stronger drop than honest consumers' rises
  (raw: no difference; zero-masked: a marginal 0.514).
- The mirror shape (rise then fall) is **less** common among thieves (0.43), consistent with use that ends higher.
- So SGCC gives no clear evidence of "theft, then recovery" inside the record. The data remain compatible with theft that
  began before the record started (only the recovery visible), with a metering change, or with a labelled group that
  differs for other reasons. Without dated labels these cannot be told apart.
- Consequence for comment 4 is unchanged: the per-customer detector C1 is not supported on real labels; the attack models
  are neither confirmed nor refuted by SGCC.

## Limits
Descriptive only (labels already read in aggregate); one dataset; peers are random groups, not feeders; the step scans use
the frozen L = 14 and whole-record segments; the zero-masked variant is the F4b rule, chosen before F4c.
