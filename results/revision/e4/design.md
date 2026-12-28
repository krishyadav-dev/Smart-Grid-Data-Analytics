# E4 design and pre-registration: frozen C1 on the real SGCC theft labels

Status: **after review** (reviewer comment 4, synthetic attack models). Plan: `results/final/revision/paper_revision_plan.md`
section 4 E4. Written and committed **before** any C1 score on SGCC was computed and before any SGCC label was read in this
experiment. Machine-readable copy: `design.json` (the scoring script refuses to run if its own hash or settings differ
from it). Script: `scripts/revision_e4_sgcc_c1.py`. Tests: `tests/revision/test_e4_sgcc_c1.py`.

This is a **real-label sanity check, not a validation**: Chinese consumers, daily resolution, labels of unknown quality and
unknown onset, and peers that are random rather than a transformer's households.

## 1. Inputs

| Item | Value | Source |
|---|---|---|
| Data | `data/fallback/SGCC_theft_detecton_data/data set.csv`, SHA-256 `99ba49d4…cbcc4579` | `data_facts.json` `file_sha256` |
| Dataset description | 42,372 customers, 38,757 normal, 3,615 thieves, 2014-01-01 to 2016-10-31 ("1,035 days") | Zheng et al., IEEE TII 2018, author manuscript TII-17-2030, Table I, PDF p. 6 |
| What the file holds | 42,372 rows, **1,034** date columns (the paper says 1,035 days), 25.64 % missing, 5 all-missing rows, no negative value, 17.8 % of present values are 0, maximum 800,003.3 kWh, consumer median day 4.78 kWh (median over consumers) | `data_facts.json` (label-free: FLAG not read) |
| Loader | `sgcc.load_matrix` (raw kWh, file row order) | `src/data_source/sgcc.py` |
| Split | Zheng split of the earlier CNN check: `zheng_cnn.random_split`, rng 20261030, 20 % test, **8,474 test rows**; checked equal to `test_rows` in `results/layer3/sgcc_full/test_scores.npz` | `data_facts.json` `test_rows_match_cnn_npz` |
| Comparison | Zheng Wide & Deep CNN, three seeds, stored test scores of the once-scored run (`results/layer3/sgcc_full/test_scores.npz`; its test set was opened 2026-10-29, `test_opened.json`) | `results/layer3/sgcc_full/summary.json` |
| Method | Frozen C1, `config/layer3_ntl_4b_frozen.yaml` `configuration: C1__t__whole` (ε 0.1 kWh, L 14 days, score = Welch t at the largest-t downward step, window = whole record) | frozen config; `src/analytics/ntl_step.py` |

Not used, by rule: `zheng_preprocess` (its [0, 1] rescaling breaks the 0.1 kWh floor) and the v1 pools
(`sgcc.eligibility`, `build_pools`, `map_to_sgcc`, `results/year_2024/sgcc_detector_*`). No dataset v1 or v2 simulation
file is read.

## 2. Does C1 transfer to SGCC? Each point decided before scoring

| # | Question | Decision |
|---|---|---|
| T1 | Resolution | C1 is a daily method (v2 C1 reads daily energy). SGCC is daily. No change. |
| T2 | Record length | v2 "whole" = 1 January to the cut-off (≤ 366 days); SGCC "whole" = all 1,034 days. The label is one per consumer for the whole record, so the score is computed **once at the record end** (no monthly cut-offs, no inspection lists). |
| T3 | Missing days (25.6 %) | Kept missing: the engine treats NaN as offline and counts only valid days towards L. No filling in the primary. |
| T4 | Zero days (17.8 %) | Kept: the engine keeps genuine zeros, and ε = 0.1 kWh keeps the log finite. ε is about 2 % of SGCC's median consumer day (4.78 kWh), the same proportion the design gives for v2 (4.7 kWh). No change. |
| T5 | Outliers (up to 800,003 kWh) | **Primary: raw, unchanged** (the frozen engine has no outlier rule). **Secondary: cleaned** with the project's existing kWh-preserving SGCC rule `sgcc.feeder_preprocess` (leave-one-out Zheng Eq. (2) clip, isolated gaps filled from clipped neighbours, longer gaps left missing; maximum after it 27,180 kWh, `data_facts.json` `cleaned_max_kwh`). Both reported. |
| T6 | Peers | SGCC has **no DT topology** and no feeder. Each consumer's "DT" is a **random group** from a new named stream. The peer mean is then a population-wide daily normaliser (calendar, weather of the region), not a local one. |
| T7 | Twin rule | Not applicable: there are no eMARC source groups. `exclude=None`. |
| T8 | Rows with no located step (all-missing rows, < 2 × 14 valid days, no downward shift) | Score 0, the engine's rule. Kept in the test rows (the CNN scored them too). 3 test rows are all missing and 5 have < 28 valid days (`data_facts.json`). |
| T9 | Direction | C1 scores only one downward step. A consumer who stole for the whole record has no step: expected to be missed. Stated in advance as a limitation. |
| T10 | Theft share among peers | SGCC 8.5 % (all rows) against 1.25 % in v2: more thieves inside each peer mean. Stated, not corrected. |
| T11 | Chunking | The engine is called on chunks of 8 whole groups (memory only). A unit test proves equality with one call on the whole frame. |

Nothing in C1 is tuned: ε, L, the score, the window and the engine code are the frozen ones.

## 3. Peer groups and draws [our choice unless stated]

- Group size **G = 448**: the v2 mean households per DT, 5,824 / 13 (`results/final/dashboard/theft_inspection.json`
  `per_dt.*.households_scored`: 185 to 702, sum 5,824). 42,372 consumers give round(42,372 / 448) = 95 groups of 446 or 447.
  Groups use all 42,372 consumers (C1 reads no label, so training-split consumers can be peers).
- Partition: one permutation of stream `revision.e4.peers/g{G}/{draw}` (`config.rng`, master seed 42) cut into equal parts
  (`np.array_split`).
- **20 draws** at G = 448, for the primary and the cleaned variant (the same partition for both in each draw).
- Sensitivity (descriptive): G = 50 and G = 2,000, **5 draws** each, raw and cleaned.

## 4. Outcomes

All metrics on the same 8,474 test rows, labels from `evaluate.sgcc_full_flags` (the file's FLAG column), metrics by
scikit-learn (`roc_auc_score`, `average_precision_score`) and `evaluate.map_at_n` (Zheng Eq. (14)).

- **Primary:** AUC and AP of C1__t__whole, raw kWh, G = 448: mean and range over the 20 draws.
- **Comparison:** the same metrics for each CNN seed from the stored scores (AP is computed here for the first time; the
  earlier summary has AUC and MAP only; its AUCs are re-checked).
- **Secondary:** the cleaned variant (same summary); MAP@100, MAP@200; precision in the top 1 % (85 rows) and top 5 %
  (424 rows), ties kept in row order; 95 % percentile intervals of AUC and AP for draw 0 of raw and cleaned and for each
  CNN seed, and paired differences C1 − CNN seed, from the same **2,000 consumer resamples** (stream `revision.e4.boot`).
- **Descriptive, no claim:** the other five C1 configurations (size/t × w28/w56/whole; never selectable); the group-size
  sensitivity; two label-free reference scores (share of missing days; share of zero days among present days) to show
  whether C1's ranking is only a missing-data or zero-day signal; random ranking (AP = test thief share); the thief share
  among test rows with and without a located step (draw 0); C1 on all 42,372 consumers (draw 0; C1 is unsupervised, but
  the CNN trained on 33,898 of these labels, so this is not a comparison).

## 5. Reading rules fixed now

- **Signal on real labels:** the raw draw-0 AUC interval lies above 0.5 **and** its AP interval lies above the test thief
  share. Otherwise: "no signal shown".
- **Against the CNN:** for each seed, the paired-difference interval of AUC (and of AP) decides "below", "above" or "not
  distinguished". The CNN is supervised (33,898 labelled training consumers); C1 uses no label. A C1 below the CNN is the
  expected outcome and is reported as it is.
- The result is reported whatever it is. Anything computed after the labels are opened that is not listed here is labelled
  "after results, descriptive".

## 6. Score once

`score` computes every C1 score for every run and writes them before reading FLAG, then writes `labels_opened.json`,
reads the labels once and writes `results.json`. It refuses to run if either file exists, if this design is missing, or if
the script's hash (CRLF normalised) differs from `design.json` `script_sha256_lf`. The run goes through the shared heavy
queue (about 33 s per full draw × 60 runs; timed on a label-free subset of 4,480 rows: 3.5 s).

## 7. Limitations known before scoring

Chinese data, 2014–2016; daily resolution (Stage 5 cannot run: it needs 96 values a day); labels of unknown quality and no
onset date; random peers instead of a transformer's households; one step per consumer; outliers in the raw file. The CNN
comparison is supervised against unsupervised on the same rows, not like for like.
