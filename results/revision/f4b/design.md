# F4b design and pre-registration (round 2 of F4): the upward-step score without 0-kWh runs, scored once on H

Status: **pre-registration**, committed and tagged `revision-f4b-cp1` before any F4b score on H exists and before any
H label is read by F4b. Machine-readable copy: `design.json` (the script refuses to run if its own hash, the two module
hashes or the settings differ). Code: `scripts/revision_f4b_sgcc.py`, `src/revision/f4b_sgcc.py` (new), using
`src/revision/f4_sgcc.py` (round 1, unchanged) and the frozen `src/analytics/ntl_step.py` (unchanged). Tests:
`tests/revision/test_f4b_sgcc.py`. Causes, candidates and development evidence: `solution_log.md` (commit `563f345`).
Technical record, not paper text.

**F4b is an extension designed after the round-1 (F4) sealed results were seen.** The round-1 result stays the result
of record for F4 (`results/revision/f4/results.json`, tag `revision-f4-cp2`); F4b is reported next to it.

## 0. What is already known (read first)

| Already seen | Where | Consequence |
|---|---|---|
| E4 opened the 8,474 test labels; F4 scored them again | `results/revision/e4/labels_opened.json`, `results/revision/f4/scored_once.json` | F4b never reads a test-row label and does not score the test rows. |
| The F4 diagnosis read the 33,898 training labels: upward-step AUC 0.6525 [0.6418, 0.6633], frozen C1 0.3948, level 0.3830 | `results/revision/f4/diagnosis.json` | Every training row, H included, has been used in aggregate. |
| No unopened labelled SGCC row exists | `data_check.json`; `solution_log.md` C-1 | **No fresh sealed set is possible.** The "new sealed set" of this package is H (below), which is fresh only with respect to F4b's own design choices. |
| F4b development: on D the 0-kWh rule raised P@1 % from about 0.18 to 0.35 and AP from 0.14 to 0.185 | `dev/explore_d{0,1,2}.json` | The direction of the H result for the new score is expected; the test is whether it holds on rows not used for the F4b choice. |

Therefore the test-freshness cause of the round-1 PARTIAL (`solution_log.md` C-1) is **not fixed** by F4b, whatever the
H result. Every H number is labelled "held-out training rows, not a fresh test".

## 1. Sets

| Set | Rows | Use | Source |
|---|---|---|---|
| D (development) | 20,339 training rows | all F4b design choices (done, `solution_log.md`); the G11 sweep (§6) | `partition.json` (stream `revision.f4b.partition`, commit `508ba63`, before any F4b label read) |
| H (held out) | 13,559 training rows | scored **once** (§4–§5) | `partition.json` `h_sha256` |
| Training split (D ∪ H) | 33,898 | robustness strata (§5.3), read after the H scoring | Zheng split as E4 / F4 |
| Test rows | 8,474 | **not used** (peers only, label-free, as E4 / F4) | – |

Peers: random groups of 448 over all 42,372 consumers (label-free), E4's rule `f4_sgcc.random_groups`.

## 2. The F4b score (frozen)

`f4b_up_t_nz` (`f4b_sgcc.f4b_up_t_nz`): every present day with exactly 0 kWh is set to missing (`mask_low`, q = 0);
then the frozen `ntl_step.peer_log_ratio` (ε 0.1 kWh, exclude None) on the masked matrix, so the day leaves both the
consumer's series and its peers' daily mean; then the frozen `ntl_step.step_scan` on −y, whole record, frozen L 14;
score = Welch t of the largest-t upward step, 0 without a step. Unsupervised: no label, nothing fitted.

Reason (`solution_log.md` C-3, §3): on a 0-kWh day y = log(ε / (P + ε)) is set by ε and the peer mean, not by the
consumer; runs of such days made 86–88 % of the round-1 score's top 1 % on D.

Comparisons on the same draws (round-1 definitions, `scripts/revision_f4_sgcc.py` `scores_for_draw`, re-implemented
with the same frozen functions in `scripts/revision_f4b_sgcc.py` `scores_for_draw`): frozen C1 (`c1_frozen`), the
round-1 final design `d_up_t`, and the round-1 failed variants `c_c1_matched` and `b1_c1_imputed_zheng_eq1`. No CNN
comparison: the stored CNN was trained on the training rows, H included.

## 3. Settings [our choice unless a source is named]

| Setting | Value |
|---|---|
| Score draws | 20 peer draws `revision.f4b.score.peers/g448/{draw}`; level-matched tie-break `revision.f4b.score.matched/{draw}` (as round 1: 20 draws) |
| Intervals | draw 0; 2,000 resamples of H, stream `revision.f4b.score.boot`, the same resamples for every score; percentile intervals (as round 1) |
| Levels | 95 % (primary), and the round-1 Bonferroni level 1 − 0.05 / 3 = 0.9833 (round 1 had k = 3 variants; kept for comparability, stricter than 1 − 0.05 / 1) |
| Top of the ranking | P@1 % = precision among the top round(0.01 n) rows (Zheng Eq. (13), `references.md`); P@5 %; MAP@100, MAP@200 reported |
| Robustness strata | calendar years 2014, 2015, 2016 (scores recomputed on each year's columns, peer draw 0); consumption quintiles (median present-day kWh, edges over all 42,372 rows, label-free); round-1 missing strata (edges 0.01, 0.10, 0.30, 0.60); zero-share strata {0}, (0, 0.05], (0.05, 0.25], (0.25, 1]; 500 resamples per stratum, stream `revision.f4b.robust.boot/{kind}/{stratum}` |
| G11 sweep (D) | zero threshold q ∈ {0, 0.1, 0.5, 1, 2, 5} kWh (days ≤ q masked); window = last W ∈ {1,034, 730, 365, 180, 90} record columns; group size G ∈ {50, 2,000}; segment length L ∈ {30, 60, 120, 240}; peers `revision.f4b.dev.sweep.peers/g{G}`; 500 resamples of D, `revision.f4b.dev.sweep.boot/{kind}/{value}` |

All stream names start with `revision.f4b.` and are new (round 1 used `revision.f4.dev.*`, `revision.f4.score.*`;
E4 `revision.e4.*`).

## 4. Pass / fail (fixed now)

Thief share s_H = share of thieves in H (read at scoring). [lo, hi] = interval at draw 0.

**Primary verdict: the round-1 criteria of F4, unchanged** (`results/revision/f4/design.md` §5), for `f4b_up_t_nz`:

| Criterion | Rule |
|---|---|
| P1 signal | AUC lo > 0.5 **and** AP lo > s_H |
| P2 better than frozen C1 | paired AUC difference (`f4b_up_t_nz` − `c1_frozen`) lo > 0 |
| **PASS** | P1 and P2 at 95 %; also reported at 0.9833; a pass only at 95 % is stated as such |

**Secondary verdict S1 (stricter, added; justification `solution_log.md` §4):** paired difference
`f4b_up_t_nz` − `d_up_t` in P@1 % with 95 % lo > 0 **and** paired AP difference with 95 % lo > 0. S1 is an extra
requirement, not a replacement of the primary.

Reported, no rule: the round-1 criteria applied to `d_up_t`, `c_c1_matched` and `b1_c1_imputed_zheng_eq1` on H; means
and ranges over the 20 draws of AUC, AP, MAP@100, MAP@200, P@1 %, P@5 %.

Wording fixed now: a PASS on H is "consistent with the development result on held-out training rows that F4b did not
use for its design (not a fresh test; the F4 diagnosis read these labels in aggregate)". F4b's overall status is
**partial** whatever the H result, because the test-freshness cause cannot be fixed (§0). A FAIL is reported as a fail.

## 5. Robustness of the upward-step finding (descriptive, after the H scoring)

On the 33,898 training rows, per stratum (§3): rows, thieves, thief share; AUC [95 %] of `d_up_t`, `f4b_up_t_nz`,
`c1_frozen` and the level score `a_level` (−median y; AUC < 0.5 means thieves consume more than their peers); flags
"upward score above 0.5", "C1 below 0.5", "thieves above peers" from the intervals. Labelled "training split, not a
fresh test". It answers whether the direction found by F4 holds across years, consumption size and data quality.

## 6. G11 sweep (development rows D only, descriptive)

For each setting in §3 (one assumption changed at a time from q 0, W 1,034, G 448, L 14): `f4b_up_t_nz` and `d_up_t`
at the same setting on D, AUC, AP, P@1 % with intervals and the paired differences. Breaking points, per assumption, in
the order listed: (i) the first setting where the F4b AUC interval no longer lies above 0.5 (round-1 rule); (ii) the
first setting where the paired P@1 % difference against `d_up_t` no longer has lo > 0 (the secondary aim).

## 7. Once only, order of work

This commit (tag `revision-f4b-cp1`) → `score` (heavy queue): every score of every row written to `scores_f4b.npz`
(git-ignored) before the H labels are read; `scored_once.json` records the times and the pre-registration commit; then
H metrics and verdicts (`results_h.json`), then the training labels for the robustness strata (`robustness.json`) →
`sweep` (heavy queue, D labels only; `sweep.json`) → report (`report.md`, `results.json`, tag `revision-f4b-cp2`).
`score` and `sweep` refuse to run if their output exists or the design differs.

## 8. Limitations known now

- Not a fresh test (§0); the cause of the round-1 PARTIAL that concerns test freshness remains.
- The 0-kWh rule hides a theft that reads 0 kWh and then returns to normal (`solution_log.md` §3, costs).
- Chinese daily data 2014–2016; labels without onset date or labelling procedure; random peers, no topology.
- No supervised comparison on H.
- The score rewards consumption that rises against peers; this is the opposite of the platform's theft model (a
  reduction from an onset). F4b shows what the SGCC labels go with; it does not validate C1.
