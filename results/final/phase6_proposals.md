# Phase 6, Part C: proposals for the owner (not applied)

Date: 2026-12-10. Branch `feat/dataset-v2`. Written for the project owner. Nothing here has been applied: `docs/` is not
edited, `README.md` is not changed or staged, no file is deleted, nothing is merged or pushed.

## C1. `docs/Evaluation_Plan.md`

Line numbers are those of the current local file (399 lines, read 2026-12-10).

### C1.1 NTL section: the missing Stage 5 (dataset v2) result paragraph

**Insert** after line 251 (the Stage 4 paragraph, ending "the data limitation recorded in `docs/Layer3_plan.md` §8.") and
before line 253 (the Phase 4b paragraph, which you have already applied), with one blank line on each side:

> **Result, Stage 5 (Checkpoint 5 report, 30 Nov; dataset v2; details in `results/layer3_v2/checkpoint_5_report.md` §4).** Keys refer to `results/layer3_v2/ntl/summary.json` unless stated. The balance target is met on dataset v2: the primary bottom-up netted estimate gives 171.90 MWh for the year against 169.78 MWh true energy theft (h1–h4), and the un-netted balance 397.57 MWh (`balance.annual_mwh.year`). July–December feeder-day bias / MAE is +5.21 [3.37, 7.32] / 9.20 [7.40, 11.40] kWh on a mean daily theft of 682 kWh (`balance.feeder.jul_dec_test.bottom_up_primary`); at DT level, λ = 0, all DT-days, +0.40 [0.25, 0.56] / 7.89 [7.16, 8.72] kWh on a mean of 52.5 kWh (`balance.dt.jul_dec_test.netted_lambda_0.all_dt_days`). The intervals are a 7-day moving-block bootstrap over days, added after results and descriptive (`results/layer3_v2/interval_addenda.json` key `balance`). The annual estimate stays within 1.2 % of the truth when 0.7–5 % of household-days are offline (`results/layer3_v2/ntl/offline_sweep/summary.json`). The consumer target is still not met at a usable operating point, but the ranking now carries information. With the monthly benign update (B1), ungated, macro average precision over h1–h4 is 0.254 [0.202, 0.343] against a prevalence of 0.0125. The pre-registered macro precision / recall is 0.471 / 0.156; pooled, it is 0.333 [0.190, 0.746] / 0.152 [0.112, 0.198]. The macro averages four folds that flagged 1, 125, 15 and 15 households (`jokar.update.ungated`; intervals: cluster bootstrap over the 56 source groups, `interval_addenda.json` key `detector`, added after results, descriptive). Precision at a 1 % monthly inspection budget is 0.299 [0.265, 0.363] (`jokar.update.precision_at_budgets.macro_energy_theft_h1_h4`). The detector flags 38.2 % of honest July–December days, and the honest flag share rises from 0.04–0.07 in January–April to 0.34–0.51 in May–December (`jokar.honest_day_flag_rate`, `jokar.drift_honest_flag_share_by_month`). The change from v1 (macro AP 0.021) comes from the data: v1's honest days were near-copies within a month, while v2's vary as real eMARC days do (`addendum_j.j1_shape_similarity`). Zheng's CNN on SGCC is unchanged (AUC 0.767; not re-run).

### C1.2 NTL section: replacement for "Limitations to state" (lines 255–258)

**Replace** the paragraph that begins "**Limitations to state.** Single thieves cannot be found from balances: about 35" and
ends "not modelled physics." with:

> **Limitations to state.** Single thieves cannot be found from balances. On dataset v2, 343 energy-reducing thieves (h1–h4) sit on 13 DTs, about 26 per DT (`results/layer3_v2/ntl/summary.json` `injection.summary.thieves_per_attack`), and the DT-day balance MAE is 7.89 kWh [7.16, 8.72] (July–December, λ = 0) on a mean DT-day theft of 52.5 kWh (`balance.dt.jul_dec_test.netted_lambda_0.all_dt_days`). A per-thief daily theft figure is not stored for v2, so the v1 comparison (about 35 thieves per DT at about 1.7 kWh/day each, against an 8.71 kWh/day error) is not repeated with v2 numbers. In the Phase 4b development, the balance-based per-customer candidates (C2, C2-lin) lost to a step in the household's own energy relative to its DT peers (`results/final/checkpoint_4_report.md` §5). Dataset v2 households copy 56 eMARC sources (61.9 % of household-days have an identical twin on the same DT); same-source peers are excluded wherever peers are used, and the intervals resample the 56 source groups, which makes them wide. SGCC reflects Chinese consumption, reused for label validity, not as representative of Indian households. Meter error is a fixed gain per meter. LV loss is a swept parameter, not modelled physics.

### C1.3 Fault section: v2 result (the current text has v1 only)

**Insert** after line 123 (the last bullet of the Checkpoint 1 result, "- zone: 85 % against 70 % for the deepest single DT.") and
before line 125 ("**Limitations to state up front.**"), with one blank line on each side:

> **Result, Stage 5 (dataset v2; details in `results/layer3_v2/checkpoint_5_report.md` §3; keys in `results/layer3_v2/fault/summary.json`).** Parameters were re-tuned on the v2 tuning half (ρ* 2.00 against 1.70 on v1, for the lighter v2 load) and tested once on the v2 test half. Recall is 100/100 [0.963, 1.000], with 0/100 quiet windows alarmed and one alert per fault (`detection`); every fault is detected before the breaker clears, including 11/11 no-dip faults (`addendum_g`). Type is right in 90/100 [0.826, 0.945] (100/100 with LL and LLG merged; `type`), and zone in 91/100 [0.838, 0.952] against 67/100 [0.573, 0.754] for the deepest single DT (`zone`). The paired difference is +0.24 [0.14, 0.34], McNemar p 3.9e-5 (`results/layer3_v2/interval_addenda.json` key `fault_zone`, added after results, descriptive). Detection remains saturated by construction. Processing latency (wall clock, `t_poll_utc` → engine alert) on the Phase 6 end-to-end week at 900× is stated for two paths, and the target is kept. **The fault path alone**, with no consumer events in flight: about 10 ms (two of the week's 11 faults had none in flight), of which the engine is about 1 ms. **The full platform with consumer meters:** median 855 ms, p95 2,230 ms, maximum 2,275 ms over 11 faults (host baseline 7.8 % CPU; `results/final/phase6/week_results.json` `faults.alert_chain_ms.total_poll_to_alert`). **The p99 ≤ 1 s target is not met on the full platform**, because each HV fault's 5,824-meter Last Gasp storm queues in the listener with the fault burst (`results/final/final_report.md` §5.5). Planned remedy: prioritise fault bursts over consumer AMI events in the listener (final report §8, item 13).

**Append** to the fault "Limitations to state up front" paragraph (after "rather than leaving them for a panel to find."):

> Consumer smart meters take no part in fault typing or HV location: they log events only after utility-set persistence times (IS 15959-2) and cannot capture sub-second dips.

### C1.4 Thermal section: v2 result and v2 limitation (the current text has v1 only)

**Insert** after line 358 (the Addendum I paragraph, ending "(precision 0.050, recall 0.047).") and before line 360
("**Limitations to state.** Δθor …"), with one blank line on each side:

> **Result, Stage 5 (dataset v2; details in `results/layer3_v2/checkpoint_5_report.md` §5; keys in `results/layer3_v2/thermal/summary.json`).** The residual LSTM (2×64, chosen on April under the divergence rule decided before the test) beats persistence on May–December: hot-spot RMSE 1.430 against 1.531 K, a difference of +0.101 [+0.073, +0.133] K (`metrics.main.bootstrap`). The target is met in the statistical sense only. The gain is small and changes no operational decision: under both parameter sets no DT reaches 98 °C on v2 (peak 78.35 °C; `reference`), so there are no events, lead times, precision or recall. The loss-of-life error does not differ from persistence's (+0.00008 [−0.00010, +0.00025] h). Without the day-D temperature input the LSTM is no worse (−0.005 [−0.015, +0.004] K), so the gain is not attributable to temperature.

**Replace** in the thermal "Limitations to state" the sentence

> Load and ambient are generated independently (SGCC and eMARC load shapes are not from Delhi), so hot days and high load need not coincide and thermal stress is understated; the load–temperature correlation is reported.

with

> On dataset v1, load and ambient were generated independently (load–temperature correlation 0.098). On dataset v2 the load follows Delhi's temperature through the day selection (0.561; `results/layer3_v2/thermal/summary.json` `reference.load_temperature_correlation.pooled`), but the load is lighter (maximum DT loading 1.081 pu against 1.327) and no DT approaches a hot-spot limit, so the alarm function is untested on v2. The intraday shapes are Pune's, not Delhi's.

### C1.5 Fault section, latency target (decided at the final checkpoint, 2026-12-10)

Keep the target "p99 ≤ 1 s, measured at 1× and 900× playback" and state both paths, as the C1.3 paragraph does: the fault path alone
(about 10 ms with no consumer events in flight; engine about 1 ms) and the full platform with consumer meters (median 855 ms,
p95 2,230 ms, target missed). 1× was not measured in Phase 6.

## C2. `README.md` (done at the final checkpoint)

`README.md` is replaced by `results/final/README_proposed.md` with the licence table filled in as you decided, and a `LICENSE` file
(MIT, copyright 2026 Krish Yadav) is added. Your uncommitted one-line edit to the old README (`Smart Grid Data Analytics/` →
`SmartGrid/`) was discarded first (`git restore README.md`), as you decided. `README_proposed.md` stays in `results/final/` as a copy.

## C3. Cleanup (decided at the final checkpoint, 2026-12-10)

**Done**
1. `README.md` replaced and `LICENSE` added (C2).
2. `demo.py` and `read_meter.py` moved with `git mv` to `scripts/legacy/` (history kept). Each got a `sys.path` line for the repository
   root so it still runs from there; nothing referenced them.
3. **Deleted, local only (all git-ignored, 0 tracked files; no code, test, config or result file references them):**
   - `results/year_2024_preP3/` (616 MB, 30 files: the pre-P3 v1 year cache);
   - `results/year_2024_june/` (145 MB, 11 files: a one-month v1 run, command in `docs/phase2_progress.md`);
   - `results/faults_2024_preP3/` (132 kB, 3 files).
   Not deleted: `results/year_2024/`, `year_2024_inj2/`, `year_2024_v2/`, `year_2024_v2_inj3/`, `faults_2024/`, `faults_2024_v2/` (the v1 and v2 caches that results use).
   `docs/Layer3_plan.md` line 7 still says the pre-P3 caches are in those two folders; that sentence is now out of date (yours to edit).
4. The two `tap.jsonl.gz` files and the process logs are committed (the logs with `git add -f`, because `*.log` is ignored).
5. `scripts/phase6_analyse.py`: live = batch is matched on the classified alert's event onset; the analysis was regenerated from the
   same run files (no new run) and now says 11/11. Every other number is identical.

**Stale docs to archive (a list for you; `docs/` is yours and untouched).** Move to `docs/archives/`:
- `docs/data_source_layer_brief.md` and `docs/ingestion_layer_brief.md` (superseded layer briefs, named stale in the programme brief);
- `docs/phase2_progress.md` and `docs/ingestion_step0.md` (Phase 2 working notes);
- `docs/Codebase_Audit_2026-10-11.md` (the October audit; keep it only if the L1-xx audit ids cited in `Evaluation_Plan.md` §3 must stay resolvable);
- `docs/build_report_phase1.md`, `build_report_C.md`, `build_report_D.md` (superseded by `build_report_2A.md`, `2B.md`, `2CDE.md`);
- `docs/contract_issues.md`, `docs/line_sequence_data.md`, `docs/Phase_2_Modeling_Decisions_Brief_v2.md` (check each first; the last is cited by `config/dataset_v2.yaml` and the eMARC provenance).
These are suggestions from file names and headers; I did not read them all.

**Deferred (your decision)**
- Removing the 9 `bus_virtual` meters (future cleanup; it needs a regression baseline first, and the telemetry counts of Phases 2, 5 and 6 include them).
- Removing `results/superseded/` (16 tracked files).

## C4. Git steps for you: review, pull request into `main`, merge, push

Checked 2026-12-10 before the last commit:
- `git ls-files docs .claude` prints nothing (0 files); no tracked path contains "References"; no commit in `main..HEAD` touches `docs/` or `.claude/` (`docs/` stopped being tracked in `fc0491a`, already on `main`).
- No file name on the branch looks like a secret (`.env`, credentials, token).
- The branch has **no upstream** yet (`origin/feat/dataset-v2` does not exist). The first push publishes **41 commits** (`main..HEAD`).
- Authors: your identity only, no attribution trailers. Working tree after the last commit: clean.
- `README.md` is now the replacement from `results/final/README_proposed.md`; `LICENSE` (MIT) is new.

Run these yourself, in order (I ran none of the push or merge steps). PowerShell, from `D:\Projects\SmartGrid`:

```powershell
# 1. Review (nothing here changes anything)
git status --short                                   # expect no output
git switch feat/dataset-v2
git log --oneline main..feat/dataset-v2              # the 41 commits
git ls-files docs .claude                            # must print nothing
git log main..feat/dataset-v2 --format="%an <%ae>" | Sort-Object -Unique    # exactly one author
git log main..feat/dataset-v2 --format="%(trailers:key=Co-Authored-By)" | Where-Object { $_ }   # must print nothing
git diff --stat main..feat/dataset-v2 | Select-Object -Last 1

# 2. Publish the branch (first push of this branch)
git push -u origin feat/dataset-v2

# 3. Open the pull request into main. The GitHub CLI (gh) is not installed on this machine, so the simplest way is the web:
#    https://github.com/krishyadav-dev/Smart-Grid-Data-Analytics/compare/main...feat/dataset-v2   (base main, compare feat/dataset-v2)
#    With gh installed and logged in, this does the same:
gh pr create --base main --head feat/dataset-v2 --title "Dataset v2, consumer-meter path, LV outage location, theft method, Layer 4 stub, end-to-end run" --body-file results/final/final_report.md

# 4. Review the pull request on GitHub, then merge it there (Merge commit keeps the 41-commit history; Squash would hide the checkpoints)
#    or, locally instead of step 4:
#    git switch main
#    git pull origin main
#    git merge --no-ff feat/dataset-v2
#    git push origin main

# 5. After the merge
git switch main; git pull origin main
git log --oneline -3
```

Notes
- `--body-file results/final/final_report.md` puts the whole report in the PR description; if you prefer a short body, write two lines of your own and pass `--body "..."` instead.
- The branch carries about 12 MB more than before Phase 6 (the two tap files, 11.5 MB, and the process logs). Everything else is small.
- If `main` has moved since `a04b6d6`, step 4 may need a merge of `main` into the branch first (`git merge main` on `feat/dataset-v2`); the tests would then be worth re-running.
