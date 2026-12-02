# Checkpoint 5 (stub): the Layer 4 stub and the live alert path (Phase 5)

Date: 2026-12-02. Branch `feat/dataset-v2`. **[our choice]** marks values or choices without a cited source.
Written for: the project owner, reviewing Phase 5.

## 1. Outcome

**Done; stopped at Checkpoint 5 (stub).** The stub runs end to end on real processes: one simulated day of dataset v2
(2024-10-25) replayed at 900x through the meter server, the 5,824-meter consumer field process, gateway, head-end system,
Mosquitto and listener, with the Layer 3 live runner and the stub on top. Nothing in Layers 1-2 changed behaviour; the
three additions are below. Both required results of Phases 3 and 4 appear on the page with their intervals and caveats.

What the demo run produced (`results/final/phase5/live/alerts.jsonl`, `live_state.json`; replay wall time 114 s, 0 engine errors):

| | Result |
|---|---|
| Fault alerts | 4 faults, 4 `detected` and 4 `classified` alerts (one `alert_id` per fault): types LL, LL, LL, LL; zones C, D, C, A |
| LV outage alerts | 9 `located` alerts: 4 feeder-wide (handed to the fault engine, one per fault), the whole circuit, the incomer and the one-phase circuit outage of the scenario, plus 2 extra operations (below) |
| Hot-spot alerts | 0 (no DT approaches a limit on dataset v2; stated on the page) |
| Page | feeder one-line with the 14 meters, live readings, alerts, consumer-meter summary per DT, both theft lists, DT-balance estimate, hot-spot chart (live, reference, LSTM and persistence forecast), tested claims per engine |

Findings you should know (said plainly):

1. **The one-phase LV outage came with a second, false operation.** The scenario's one-phase outage on `dt_675_1/P2/S1/C3` was named
   correctly as a partial circuit operation (9 of its dark meters). The engine also named `dt_675_1/P2/S1/C2` (partial, 1 dark meter),
   because the GIS puts one dark meter on the wrong circuit of the same DT (swept GIS error, nominal 5 %). This is the false-operation
   behaviour behind "1,137 predicted operations, 128 false at nominal" (Checkpoint 3, decision 4), seen live. The page shows
   that sentence on circuit and incomer alerts (after Checkpoint 5 fix 3; feeder and DT alerts carry their own class result).
2. **Fault alarm latency in this run was 0.15 s to 14.7 s** (alarm minus burst poll: 5.5, 14.7, 12.1, 0.15 s; the three slow ones
   coincide with the 5,824-meter Last Gasp storm of the feeder-wide outage). One run, not on an idle host (I took screenshots
   while it ran). It is not a measured latency; Phase 6 measures every hop with the host otherwise idle.
3. **The live runner does less than the batch engines in two places:** no log-confirmed re-location (the daily log read is a day of
   simulated time away) and no DT-meter Last Gasp (the Phase 2 path has none). Reachability comes from the latest bulk read's quality
   block. Both are in `INTERFACE.md` section 7.
4. **The theft lists are not live.** They are computed from the head-end archive of the v2 development draw (injection 2) by
   `scripts/build_stub_feed.py`, month by month for July-December; the blind-test draw is not read. The page says "demonstration data".
5. **The live hot-spot line starts from steady state at its first step**, so it differs from the reference trajectory for the first
   hours. The page says so.
6. **Playwright is not installed** in the venv or system Python, so the screenshots come from headless Microsoft Edge
   (`--headless=new --screenshot`, isolated profile). They are real renderings of the running page.

## 2. What was built

**Additions outside the stub (owner decision D7, each tested):**
- `GET /api/v1/stream` on the listener (`src/ingestion/listener/stream.py`, route in `api.py`): read-only SSE over the existing hub. Documents are sent unchanged;
  fault bursts and AMI bulk batches as summaries; `event_id` is not sent.
- `sg/v2/{feeder}/analytics/alert` (`topics.analytics_alert`, parse kind `analytics_alert`); the listener does not handle it.
- `scripts/run_ami_field.py --outages-file` (Layer 1, additive, default off): lets the demo add LV-overlay outages to the consumer meters.
  Without the flag the script is unchanged.

**Layer 3 (new modules, all under the leakage guard because they are in `src/analytics`):**
- `alerts.py`: the alert document, the JSONL sink, the MQTT sink; refuses any label column, `event_id` or "truth" key.
- `live_alerts.py`: `FaultAlerts` (frozen v2 fault engine, one alert per fault), `LvAlerts` (frozen Phase 3 engine on Last Gasp pushes),
  `HotSpotTracker` (IS 2026-7 model stepped from the DT meters' currents; equal to `thermal.reference_run`), `LiveRunner` (MQTT, state file).
- `stub_feed.py`: the feed builders (C1 lists with the twin rule, Stage 5 lists, DT-balance months, thermal days).

**Stub (`src/dashboard_stub/`):** `app.py` (FastAPI, whitelisted file access, 15 read-only endpoints), `static/index.html` (one page, plain JavaScript, no
build step, no external assets), `claims.json` (tested figures with sources), `INTERFACE.md` (the contract, with the demo command).

**Scripts:** `scripts/run_demo.py` (the one command: `venv\Scripts\python scripts\run_demo.py`), `scripts/build_stub_feed.py`,
`scripts/build_demo_scenario.py` (Layer 1 side; its output directory holds truth and is never read by the stub).

## 3. Rules kept

| Rule | How it is enforced |
|---|---|
| Stub never reads labels, truth, the blind-test draw | `app.Files` whitelist (`config`: meters, zones, GIS; `feed`: 5 files; `live`: 2 files), `tests/dashboard_stub/test_guard.py` (no leakage-list name, no truth/labels file, no forbidden path, no engine or Layer 1 import, every label file refused, feed files carry no label key) |
| Stub package in the leakage guard | the same tests; the three new engine-side modules are scanned by the existing `tests/analytics/test_leakage.py` |
| Operation precision beside 0.933 | `claims.json` and the `caveat` of every circuit / incomer alert (feeder and DT alerts carry their own class result, fix 3); `test_app.py::test_claims_are_served_with_both_numbers_for_the_lv_engine` |
| Result of record for theft (decision 1, Checkpoint 4) | the C1 claim block says: ranking improved, no gain at the 1 % list (0.299 against 0.302), 105 against 210 distinct thieves, the balance-based candidates lost, h5/h6 go to Stage 5; no combined score |
| No phase from voltage | no stub or live-runner code reads a voltage for a consumer; the LV alert names "one phase" only |
| No Layer 2 behaviour change | existing ingestion tests pass unchanged (suite below); the stream endpoint only reads the hub |
| Every claim figure checked | `tests/dashboard_stub/test_claims.py` re-reads the result files |

One point for your attention: the live runner loads the learned phase groups from `results/final/phase3/phase_groups.json` (frozen with the Phase 3 engine, learned from
tune-half incidents as approved). That file is an engine setting, not read by the stub.

## 4. Tests and commits

- New test files: `tests/ingestion/test_stream.py` (7), `tests/ingestion/test_live_alert.py` (1, real broker), `tests/analytics/test_alerts.py` (26 incl. parametrised),
  `tests/analytics/test_live_alerts.py` (11: the live fault alerts equal the batch engine on 12 events, LV cases, hot-spot equals the reference run, runner routing),
  `tests/analytics/test_stub_feed.py` (7), `tests/dashboard_stub/` (guard 16, app 18, claims).
- Full suite on the idle machine before the code commit: **835 passed** (`results/final/phase5/pytest_full.log`), 702 s.
  The first full run (829 passed) had 5 errors that were my regression: `build()` in `scripts/run_ami_field.py` read `args.outages_file`, which the existing
  live-AMI test's own `Namespace` does not carry. Fixed with `getattr(args, "outages_file", None)` (behaviour without the flag unchanged), then the
  affected live files passed (10) and the full suite was rerun clean. That first run also had `test_c4_meter_server_restart` fail, a timing-sensitive
  old test that passes in isolation and in the clean run (the same pattern recorded at Checkpoint 2).
- Commits: `8981c60` (code, tests, scripts, `INTERFACE.md`); this report, the screenshots, the feed files and the demo outputs in the next commit
  (report and result files only, no suite run, said in its message).

## 5. Files and screenshots

- `results/final/phase5/stub_full.png` (1500 px wide, the whole page after the replay), `stub_theft_stage5.png` (Stage 5 tab), `stub_narrow.png` (700 px, phone width).
- `results/final/phase5/live/` (alerts and state of the demo run), `feed/` (the feed files, `meta.json` with input hashes), `demo/` (the scenario with its **truth**; the stub never reads it).

## 6. Deviations

| # | Deviation | When |
|---|---|---|
| 1 | The fault alert id is the first alarm's onset, so an alert and the batch event match through their meter set, not through an equal onset | before results |
| 2 | The alert carries a one-sentence `caveat` for LV alerts; the figures live in `claims.json` | before results |
| 3 | Screenshots from headless Edge instead of Playwright (not installed); after Checkpoint 5 they are taken over a small DevTools client (`scripts/cdp_min.py`, `scripts/screenshot_stub.py`) because Edge's own `--screenshot` hangs on a page with an open stream | before results |
| 4 | Thresholds of the one-line colour scale (0.5, 0.8 of rated current) are a display choice `[our choice]`, labelled "not an alarm" on the page | before results |

## 7. What I need from you

1. Approval of the stub, or changes to the page.
2. Whether the live runner should also run the log-confirmed re-location in Phase 6 (the demo day is too short to include the next-day log read; a two-day replay would).
3. Phase 6 plan as in `p0_plan.md`: one week of 2024 at 900x with every process real; I will measure latency per hop with the host idle, which this checkpoint did not.

## Owner decisions at Checkpoint 5 (stub), 2026-12-02

Checkpoint 5 (stub) was **approved with three fixes**. The decisions are also in `results/final/progress.json`
(`owner_decisions_checkpoint_5_stub`). Fixes commit: `d3373e9` (full suite 845 passed before it).

| # | Decision | Status |
|---|---|---|
| 1 | The live-readings table shows all 14 meters (m10-m23); it showed m10-m21 only. A test is required. | Done |
| 2 | Confirm the page gets live updates through `GET /api/v1/stream` (not only polling) and that the indicator reflects the connection; fix if not, with a test. | Done (it did not; fixed) |
| 3 | The "tested primary accuracy (0.933)" note appears only on LV-protection alerts (circuit / incomer / phase). Feeder-wide alerts quote the feeder class result (recognised 100/100 on the Phase 3 test half) and say the fault engine handles the fault. | Done |
| - | Re-take the three screenshots after the fixes; full suite before the code commit. | Done |
| - | Live log-confirmed re-location: **not needed.** State it as a limitation of the live path; the batch Phase 3 results stand. | Done (`INTERFACE.md` section 7) |
| - | **Phase 6: go, in a new session.** | Next |

### What I found for each fix (said plainly)

1. **Readings table.** The endpoint always returned the 14 physical meters. The table sat in a scroll box with a 330 px height cap, which hid the last
   two rows (m22, m23); my first screenshot showed the clipped box and I did not catch it. The box has no height cap now. The page publishes
   `data-readings-rows` and `data-readings-clipped` on `<body>`, and `tests/dashboard_stub/test_page.py` loads the page in headless Edge and requires
   14 rows `m10` to `m23`, none clipped. I checked that the test fails with the old scroll box (`readingsClipped` = `true`).
2. **Stream.** Before the fix the answer was **no**: the page opened the stream but only counted events in a pill, every refresh came from polling,
   and the "stream: -" in `stub_full.png` came from `?nostream` in the URL I used for the screenshots, so the pill did not show the connection at all.
   Now `telemetry` events trigger a debounced refresh of the readings and `event` / `ami_event` of the alerts and consumer summary; polling is a
   10 s safety net while connected and runs every 2-3 s when not; the header pill reads `connecting`, `live · N events`, `down, polling` or
   `disabled (?nostream)`. Evidence: `stub_stream_live_header.png`, taken mid-replay, reads `stream: live · 161 events` after 6 s; the test
   `test_stream_events_drive_the_refreshes_not_only_polling` needs at least 6 table refreshes in 4 s (polling alone would give about 2), and further tests
   cover the connected, disabled and down states. Testing found a second defect, also fixed: with the listener unreachable the stub answered 200 and then sent
   an error event, so the pill flapped. The stub now answers **502 before any byte**, and the page retries every 3 s and keeps saying "down" until the
   connection opens (`INTERFACE.md` section 2.1).
3. **Caveats.** `live_alerts.py` now has one caveat per outage class. Circuit and incomer alerts carry the 0.933 with the operation precision (1,137
   predicted, 128 false at nominal). Feeder-wide alerts say: recognised in 100/100 feeder-wide outages of the Phase 3 test half (Wilson [0.963, 1.000]), not
   located by this engine, the fault engine handles the fault. **One addition of mine you did not specify:** DT alerts quote the DT class result (50/50,
   [0.929, 1.000], and that a three-phase operation of the only incomer is also named a DT outage, 0 of 5 told apart, from Checkpoint 3) and contain no
   circuit-level figure. Say if you want that text changed. `claims.json` has two new entries with checks against the result file, and
   `test_the_primary_accuracy_note_is_only_on_lv_protection_alerts` requires the 0.933 only on circuit / incomer alerts.

### Other changes in this round

- **Tooling.** Edge's own `--screenshot` and `--dump-dom` never return on a page with an open stream, which is also why my first screenshot attempt after the demo hung.
  `scripts/cdp_min.py` is a standard-library DevTools client (load, wait in real time, read the page, capture); `scripts/screenshot_stub.py` uses it. Playwright is still not installed.
- **Tests:** 845 passed (835 before): `test_page.py` (5 tests in headless Edge, skipped when no browser is found), 2 caveat tests, and the stream tests of `test_app.py` extended (502, mid-stream cut).
- **Screenshots** re-taken after the fixes (`stub_full.png`, `stub_theft_stage5.png`, `stub_narrow.png`) plus `stub_stream_live_header.png`. In the post-replay shots the pill reads
  `stream: live · 0 events` because the replay has finished and the connection is idle; it is connected, with nothing to deliver.
- **Limitation, as decided:** the live path does not run the log-confirmed re-location (the daily log read is a day of simulated time away); the batch Phase 3 results stand.

Next: Phase 6 in a new session.
