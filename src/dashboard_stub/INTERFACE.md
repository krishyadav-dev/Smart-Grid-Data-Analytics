# Layer 4 interface contract (written for the stub; the real Layer 4 replaces the stub without changes to Layers 1-3)

**Status:** the contract for the teammates' Layer 4. Everything below is what the stub consumes today. A real Layer 4 that reads
the same endpoints, topics and files shows the same platform. Layers 1-3 are not changed by replacing the stub.

**Marked as a stub.** The page says "STUB" in its banner and is read-only (every stub endpoint is `GET`).
**Demonstration data:** dataset v2 (synthetic households on a simulated 11 kV feeder). `[our choice]` marks values with no cited source.

## 0. Rules the Layer 4 must keep

1. **Never read a label or a truth file.** Not `results/year_2024*`, `results/faults_2024*`, the sealed blind-test draw, `results/final/phase3/lv_*`, `*_truth*`, `*labels*`, or the demo scenario (`results/final/phase5/demo/`). The stub enforces this with a whitelist (`app.Files`) and `tests/dashboard_stub/test_guard.py`.
2. **Values are never altered.** Show what the listener and the engines publish. The event record's `event_id` is not an engine field and is not sent on the stream.
3. **No phase from voltage.** Consumer voltages equal their DT's phase voltage in this model, so they would name the phase perfectly. That is an artefact. Layer 4 must not infer a consumer's phase from voltage values (owner decisions at Checkpoints 2 and 4). The LV alert says "one phase of the circuit" and names no phase because the GIS holds none.
4. **Quote operation precision wherever 0.933 is quoted** (owner decision 4, Checkpoint 3): 1,137 predicted operations, 128 false at the nominal sweep member; the call-baseline time advantage rests on an unsourced call model; time to locate has no jitter at nominal. Alerts of kind `lv_outage` carry this in `caveat`; show it.
5. **Show each theft list with its method and its tested metrics** (`claims.json`), and the 1 % monthly list with the repeated-inspection caveat.

## 1. Run the demo (PowerShell, one command)

```powershell
venv\Scripts\python scripts\run_demo.py
```

- Starts Mosquitto, the listener (with the consumer-meter path), the Layer 1 meter server (14 meters and the day's fault bursts), the Layer 1 consumer-meter field process (5,824 meters), the Layer 2 gateway and head-end system, the Layer 3 live runner and the stub.
- Replays 2024-10-25 (four faults, four LV outages) at 900x (about 2 min of wall time after about 1 min of start-up; the meter server loads the year cache).
- Open `http://127.0.0.1:8080` (stub port `--stub-port`). The page stays up after the replay; Ctrl+C stops everything. `--no-hold` exits when the replay is done; `--hold-s N` stays N seconds.
- The first run builds the feed files and the scenario if they are missing (`scripts/build_stub_feed.py`, `scripts/build_demo_scenario.py`).
- Pieces alone: `venv\Scripts\python scripts\build_stub_feed.py`; `venv\Scripts\python -m src.dashboard_stub --listener http://127.0.0.1:8000 --port 8080`; the live runner is `src/analytics/live_alerts.py` (`LiveRunner`), started by `run_demo.py`.

## 2. Layer 2 listener (existing, read-only)

Base URL: the listener (`python -m src.ingestion.listener --port N`).

| Endpoint | Returns | Fields the stub uses |
|---|---|---|
| `GET /health` | `{ok, broker_connected, last_message_age_s, gateway_state}` | `ok`, `broker_connected` |
| `GET /api/v1/meters` | list of meters | `meter_id`, `load_id`, `role` (`feeder_head`, `dt`, `bus_virtual`), `v_base_ln_v` (V), `i_rated_a` (A), `link_state`, `messages`, `last_t_sim`. The stub shows only `role != bus_virtual` (the 14 physical meters m10-m23) |
| `GET /api/v1/meters/{id}/latest` | the latest validated telemetry document (404 before the first) | `t_sim` (IST ISO), `measurements.voltage_v.{a,b,c}` (V, line to neutral), `measurements.current_a.{a,b,c}` (A), `measurements.active_power_kw.total` (kW), `quality.flags`, `ingest.t_recv_utc` |
| `GET /api/v1/meters/{id}/history?limit=` | recent documents | not used by the stub |
| `GET /api/v1/stats` | counters | `received`, `accepted`, `rejected`, `dlq_published`, `events.accepted`, `latency_ms.total.{n,p50,p95}` (ms), `ami.*` (consumer path: `received`, `profile_blocks`, `rejected`, `latency_ms`) |
| **`GET /api/v1/stream`** (new, Phase 5, owner decision D7) | server-sent events | below |

### 2.1 `GET /api/v1/stream` (server-sent events)

- Query: `kinds` (comma list of `telemetry`, `event`, `ami_event`, `ami_eventlog`, `ami_profile`, `ami_daily`; default all; others give 422), `max_events` (close after n; for tests and curl).
- Each frame: `event: <kind>`, `id: <ingest_seq>`, `data: <JSON>`. A comment line `: heartbeat` every 15 s.
- `telemetry`, `ami_event` and `ami_eventlog` carry the validated document unchanged. The large kinds are summaries (the full documents stay on the MQTT `validated_*` topics): `event` -> `{kind, meter_id, n_samples, t_start, ingest}` (no `event_id`); `ami_profile` -> `{kind, group_id, n_meters, n_blocks, t_first_end, quality, ingest}`; `ami_daily` -> `{kind, group_id, n_meters, day, quality, ingest}`.
- Read-only and bounded: a slow client drops its oldest messages (see `stats.hub.subscribers[].dropped`) and never stalls ingestion.
- The stub passes it through at `GET /api/stub/live/stream` (kinds `telemetry,event,ami_event`) so the page needs one same-origin connection. If the listener is unreachable the stub answers **502 before any byte** (so the page sees a failed connection); if the listener goes away mid-stream the stub sends one `event: stub_error` and ends the stream.
- **How the page uses it:** `telemetry` events trigger a debounced (0.4 s) refresh of the readings, `event` and `ami_event` of the alerts and the consumer summary; polling stays as a 10 s safety net while the stream is connected and runs every 2-3 s when it is not. The header pill is the connection state: `connecting`, `live · N events`, `down, polling` (retries every 3 s after a refused connection; the browser reconnects by itself after a dropped one) or `disabled (?nostream)`. The state is also on `<body data-stream=... data-stream-events=...>`, which `tests/dashboard_stub/test_page.py` reads in headless Edge.

## 3. MQTT topics (QoS 1; prefix `sg/v2`, feeder `ieee13_11kv`)

Existing (unchanged): `{meter}/telemetry`, `{meter}/event`, `validated/{meter}`, `validated_event/{meter}`, `dlq`, status topics, and the consumer-meter family (schema 2.1): `ami/{group}/profile|daily`, `ami/{meter}/event|eventlog`, `validated_ami_profile|daily/{group}`, `validated_ami_event|eventlog/{meter}`.

**New (Phase 5, owner decision D7): `sg/v2/ieee13_11kv/analytics/alert`**: one JSON alert per message (section 4), published by the Layer 3 live runner. The listener does not handle it. The same alerts are appended to `alerts.jsonl` (section 5).

## 4. Alert document (topic and JSONL; `src/analytics/alerts.py`)

One alert per physical event; later stages reuse `alert_id`.

| Field | Type / unit | Meaning |
|---|---|---|
| `schema_version` | string | `"2.1"` |
| `feeder_id` | string | `ieee13_11kv` |
| `alert_id` | string | `fault-<onset epoch ms>`, `lv-<YYYYMMDDTHHMMSS>-<level>-<k>`, `hotspot-<dt>-<threshold>-<time>` |
| `seq` | int | per JSONL file, from 1 (added by the file sink; the topic copy carries it too) |
| `kind` | `fault` \| `lv_outage` \| `hotspot` | |
| `stage` | `detected` \| `classified` \| `located` \| `confirmed` | |
| `severity` | `info` \| `warning` \| `critical` | |
| `t_sim` | IST ISO | simulated time of the event |
| `t_alert_utc` | UTC ISO | wall clock at emission |
| `title` | string | one line |
| `detail` | object | kind-specific, below |
| `engine` | `{name, settings}` | the frozen engine and its settings file |
| `caveat` | string, optional | text the display must show with the alert |

`detail` for **fault** (fault engine, IS 17036; frozen `config/layer3_params_v2.yaml`):
- stage `detected`: `first_meter` (e.g. `m23`), `latency_ms` (ms from the burst poll to the alarm).
- stage `classified` (type and zone, once the other bursts are in, 3 s after the first alarm): `ftype` (`SLG`, `LL`, `LLG`, `3PH` or null), `type_source`, `zone` (A-G of `config/zones.yaml`, or null), `zone_node` (bus), `zone_set` (DT meters at the deepest dip), `baseline_zone`, `residual_pct` (% of declared voltage), `duration_ms`, `clearing_ms`, `i_head_max_a` (A), `t_expected_clear_s` (s; null when the relay would not pick up), `n_meters`, `meters`, `head_detected`.

`detail` for **lv_outage** (frozen `config/lv_outage_params_v2.yaml`; stage `located`): `level` (`feeder` = every DT dark, handed to the fault engine; `dt`; `incomer`; `circuit`), `device` (GIS device name, e.g. `dt_671_2/P1/S1/C3`), `partial` (true = one phase of it), `phase_note`, `n_dark_meters`, `coverage` (dark share of the device's reachable meters), `dts`, `n_last_gasp`, `t_decision` (IST ISO), `time_to_locate_s` (the engine's collection window, s). Inputs: consumer Last Gasp pushes, the utility GIS (no phase), reachability. A false operation next to a true one is possible (GIS error moves meters between circuits of one DT); that is why the caveat is attached.

The `caveat` depends on the outage class (owner decision at Checkpoint 5): the **0.933 primary accuracy with its operation precision appears only on LV-protection alerts** (`level` = `circuit` or `incomer`, including the one-phase case). A `feeder` alert quotes the feeder-class result instead (recognised 100/100 on the Phase 3 test half, Wilson [0.963, 1.000]) and says the fault engine handles the fault. A `dt` alert quotes the DT-class result (50/50, [0.929, 1.000]; a three-phase operation of the only incomer is also named a DT outage, 0 of 5 told apart) and no circuit-level figure.

`detail` for **hotspot** (thermal engine, IS 2026-7; stage `detected`): `dt`, `threshold_c` (98, 120 or 140), `theta_h_max_c`, `k_hs`. None occurs on dataset v2.

## 5. Files the stub reads

All paths are relative to the repository root. The stub reads **only** these names (`app.CONFIG_FILES`, `FEED_FILES`, `LIVE_FILES`, `claims.json`).

**Configuration** (`config/`): `meters.yaml` (14 physical meters: `meter_id`, `load_id`, `role`, `v_base_ln_v` V, `i_rated_a` A), `zones.yaml` (`feeder_tree` bus -> parent, `zones`), `lv_gis_v2.csv` (utility GIS: `meter_id,row,dt,circuit,incomer`; the stub counts meters per DT).

**Live** (`results/final/phase5/live/`, written by the live runner; `--live-dir` of the stub):
- `alerts.jsonl`: one alert per line (section 4), appended and flushed; a half-written last line is to be ignored.
- `live_state.json`, replaced atomically about every second: `updated_utc`, `feeder_id`, `counts` (`telemetry`, `bursts`, `ami_event`, `ami_batches`, `errors`), `alerts_emitted`, `errors`, `lv` (`last_gasp_pushes`, `first_breath_pushes`, `incidents`), `consumers[]` (per DT: `dt`, `meters`, `reporting` (meters the latest bulk read answered), `unreachable` (unknown, not energised), `last_read_sim`, `last_gasp_pushes`, `first_breath_pushes`), `thermal` (`t_sim`, `ambient_c` degC, `dts[]`, `theta_h_c[]` degC, `k_hs[]` per unit of rated current, `lol_h_since_start[]` hours of normal life, `history[]` of the last 96 steps: `t_sim`, `ambient_c`, `theta_h[]`, `k_hs[]`).

**Feed** (`results/final/phase5/feed/`, written by `scripts/build_stub_feed.py` from label-free engine outputs; `--feed-dir`):
- `theft_c1.json`: `{method, twin_rule, months[]}`; per month: `month`, `cutoff`, `n_eligible`, `list_size` (round(1 % x eligible), at least 1), `list_1pct[]`, `per_dt{dt: top 5}`. Entry: `rank`, `household`, `meter_id`, `dt`, `score_t` (Welch t of the step), `step_day` (date of the detected downward step), `drop_kwh_per_day` (kWh/day); per-DT entries add `overall_rank`. Method: frozen Phase 4b C1. For energy-reducing attacks h1-h4 only.
- `theft_stage5.json`: `{method, folds, months[]}`, same shape; entry fields `flag_share` (share of the month's online days flagged), `mean_day_score`. Frozen Stage 5 detector, for the tariff-shift attacks h5 and h6.
- `theft_balance.json`: `{unit: "kWh", assumed_lv_loss_pct, method, months[], per_dt{dt: [kWh per month]}, feeder_corrected[], year_feeder_corrected_kwh}`. LV technical loss is swept; 0 % here. Negative months are estimation noise.
- `thermal_days.json`: `{dts[], unit: "degC", step_min: 15, params, variants, days{date: {reference_theta_h[96][13], forecast_lstm_theta_h[96][13] | null, forecast_persistence_theta_h[96][13] | null}}}`.
- `meta.json`: build time, the data used (dataset v2 development draw; the blind-test draw is not read), every input path with its SHA-256.

**Claims** (`src/dashboard_stub/claims.json`, shipped with the stub): per engine `engine`, `tested_on`, `metrics[]` (`name`, `value` with intervals, `note`, `source` = result file and key) and `cannot_claim`. Figures are re-checked against the result files by `tests/dashboard_stub/test_claims.py`.

## 6. The stub's own endpoints (`/api/stub/*`, all `GET`)

`/` (page), `meta`, `health`, `feeder` (physical meters with their bus, the bus tree, zones), `live/readings` (14 meters: latest values, `voltage_pu`, `loading_pu` = max phase current / `i_rated_a`), `live/stats`, `live/stream` (SSE), `alerts?limit=&kind=` (grouped by `alert_id`, newest first, with the stage history), `consumers`, `thermal`, `theft?method=c1|stage5&month=`, `theft/months`, `theft/balance`, `claims`. A real Layer 4 does not need these; they exist so the page has one origin.

## 7. What the interface does not cover (stated limits)

- The live path does not run the log-confirmed re-location (the daily event-log read is a day of simulated time away). **The owner decided it is not needed** (Checkpoint 5, 2026-12-02): it stays a limitation of the live path and the batch Phase 3 results stand. The live runner also receives no DT-meter Last Gasp (the Phase 2 path has none); unreachable meters come from the latest bulk read's quality block.
- Live fault alerts under the 5,824-meter push storm showed alarm latencies of 0.1 s to 15 s on this machine in the first demo run (single run, host not idle). The measured latency per hop is Phase 6.
- Theft lists are computed offline from the head-end archive of the development draw, not live.
