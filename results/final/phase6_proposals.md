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

> **Result, Stage 5 (dataset v2; details in `results/layer3_v2/checkpoint_5_report.md` §3; keys in `results/layer3_v2/fault/summary.json`).** Parameters were re-tuned on the v2 tuning half (ρ* 2.00 against 1.70 on v1, for the lighter v2 load) and tested once on the v2 test half. Recall is 100/100 [0.963, 1.000], with 0/100 quiet windows alarmed and one alert per fault (`detection`); every fault is detected before the breaker clears, including 11/11 no-dip faults (`addendum_g`). Type is right in 90/100 [0.826, 0.945] (100/100 with LL and LLG merged; `type`), and zone in 91/100 [0.838, 0.952] against 67/100 [0.573, 0.754] for the deepest single DT (`zone`). The paired difference is +0.24 [0.14, 0.34], McNemar p 3.9e-5 (`results/layer3_v2/interval_addenda.json` key `fault_zone`, added after results, descriptive). Detection remains saturated by construction. Processing latency on the Phase 6 end-to-end week at 900× (wall clock, `t_poll_utc` → engine alert, live on real processes with the consumer-meter path on, host baseline 7.8 % CPU) is a median of 855 ms, p95 2,230 ms and maximum 2,275 ms over 11 faults (`results/final/phase6/week_results.json` `faults.alert_chain_ms.total_poll_to_alert`). **The p99 ≤ 1 s target is not met there.** Each HV fault's 5,824-meter Last Gasp storm queues in the listener with the fault burst: faults with no push in flight took 10 ms, and the engine itself takes about 1 ms (`results/final/final_report.md` §5.5).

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

### C1.5 Fault section, latency target (for your decision; no text proposed until Part A is in)

The fault section sets a processing-latency target "p99 ≤ 1 s, measured at 1× and 900× playback". Part A measured it at 900× on
the full platform, and it was **not met** (median 0.86 s, max 2.27 s, n = 11). The C1.3 paragraph states this. One more decision
is yours: whether the target is read as "fault path alone", which v1 met at p99 51.6 ms, or "full platform with consumer meters",
which v2 misses. I propose stating both, as C1.3 does, and not changing the target. 1× was not measured in Phase 6.

## C2. `README.md`

A full replacement is in `results/final/README_proposed.md`. The current `README.md` also has an uncommitted one-line change
that is not mine (`Smart Grid Data Analytics/` → `SmartGrid/` in the project tree); it stays unstaged, as you decided.

## C3. Cleanup proposals (a list only; nothing done)

1. **Remove the 9 `bus_virtual` meters** (decided earlier, deferred). They are points 1–9 in `config/meters.yaml` (13 lines
   mention them). They are still polled: the gateway publishes 23 points, of which only the 14 physical meters are used. Every
   validated-telemetry count in Phases 2, 5 and 6 includes them (15,456 = 23 × 672). The removal changes the Layer 2 outputs, so it
   needs a regression baseline written first, the 14-meter path proven identical, and the counts in `INTERFACE.md` and the tests
   updated.
2. **Replace `README.md`** with `results/final/README_proposed.md`. The current file is stale; it also has the uncommitted
   one-line change that is not mine.
3. **Archive stale docs** (your action under `docs/`, which is untracked): `docs/data_source_layer_brief.md`,
   `docs/ingestion_layer_brief.md`, and probably `docs/phase2_progress.md`, `docs/ingestion_step0.md` and
   `docs/Codebase_Audit_2026-10-11.md` → `docs/archives/`. Apply the approved doc texts of Checkpoints 2, 3 and 4, and C1 above.
4. **Root scripts:**
   - `demo.py` (tracked) predates `scripts/run_demo.py` and runs a v1 one-day simulation with a meter server: remove it, or move
     it to `scripts/legacy/`.
   - `read_meter.py` (tracked) is a small Modbus read tool: keep it, or move it to `scripts/`.
   - `docker-compose.yml` (Mosquitto only): keep, and mention it in the README.
5. **`results/superseded/`** (tracked, 16 files: October bench records): remove from the tree; history keeps them.
6. **Local caches, git-ignored** (disk only, about 0.8 GB): `results/year_2024_preP3/` (616 MB), `results/year_2024_june/`
   (145 MB) and `results/faults_2024_preP3/` can be deleted. `results/year_2024/` and `year_2024_inj2/` are v1 caches that are
   still needed for any v1 re-run.
7. **Root bench files** (`results/bench_2026101*`, `cp5_week_*.json`, 9 tracked files): Phase 2 C/D/E records. Move them to
   `results/layer2/` if you want `results/` tidy; nothing reads them.
8. **The Phase 6 tap files** (not committed; their SHA-256 is in `progress.json`):
   - `results/final/phase6/live_week/tap.jsonl.gz` (10.4 MB, `43b56338…`): commit it if the raw measurement should be
     reproducible from git; otherwise keep it locally;
   - `results/final/phase6/live/tap.jsonl.gz` (smoke, 1.1 MB, `e2ddef7d…`): same choice.
   - The process logs `results/final/phase6/live*/logs/*.log` (about 80 kB per run) are excluded by the repository's `*.log`
     rule. `scripts/phase6_analyse.py` reads `meter.log` and `gateway.log`, so committing them (`git add -f`) belongs to the
     same decision.
9. **`scripts/phase6_analyse.py`:** make the live = batch comparison match through the meter set instead of the onset in ms (the
   10/11 artefact, final report §5.3). This is a code change, so it needs a suite run; the corrected reading is already in the
   report.

## C4. Git steps for your review before merging and pushing `feat/dataset-v2`

Checked 2026-12-10, before the Phase 6 results commit:
- `git ls-files docs .claude` returns nothing (0 files), and no file path contains "References".
- `git log main..HEAD -- docs .claude` returns no commit. `docs/` stopped being tracked in `fc0491a`, which is already on
  `main`.
- No file name on the branch looks like a secret (`.env`, credentials, token).
- The branch has **no upstream** (`origin/feat/dataset-v2` does not exist). A push publishes every commit in `main..HEAD`:
  39 after the three Phase 6 commits. The diff against `main` is about 234 files and 184,000 inserted lines (before Phase 6).
  The largest tracked files are `results/layer3_v2/ntl/summary.json` (860 kB) and the three stub screenshots (about 0.5 MB each).
- Commit authors: your identity only, with no attribution trailers.

Steps for you, in order (I run none of them):

```powershell
git status --short                                   # expect only README.md (your change) and the two untracked tap files
git log --oneline main..feat/dataset-v2              # review the 39 commits
git ls-files docs .claude                            # must print nothing
git log main..feat/dataset-v2 --format="%an <%ae>%n%(trailers)" | Sort-Object -Unique   # one author, no trailers
git diff --stat main..feat/dataset-v2 | Select-Object -Last 1
git push -u origin feat/dataset-v2                   # publishes the branch; then open a pull request into main on GitHub
# after review: merge the pull request on GitHub (or locally: git switch main; git merge --no-ff feat/dataset-v2; git push)
```

Before the push, decide on C3 item 8 (tap files) and on the `README.md` change, which is uncommitted and not part of any commit.
