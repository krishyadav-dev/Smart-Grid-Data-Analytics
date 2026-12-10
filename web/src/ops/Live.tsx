// Live side of the operations dashboard: the replay of the recorded live day, its
// scorecard, and the map views (network, health, theft, meters) with their card.
import { useState, type ReactNode } from "react";
import { useApi, type Json } from "../api";
import { nf, simClock, type ReplayState } from "./opsApi";
import "./live.css";

export type Lens = "network" | "health" | "theft" | "meters";

const svg = (d: ReactNode, fill = false) => (
  <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden fill={fill ? "currentColor" : "none"} stroke={fill ? "none" : "currentColor"} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{d}</svg>
);
const I = {
  play: svg(<path d="M7 4.5v15l12-7.5z" />, true),
  pause: svg(<><rect x="6" y="4.5" width="4" height="15" rx="1" /><rect x="14" y="4.5" width="4" height="15" rx="1" /></>, true),
  next: svg(<><path d="M5 5l9 7-9 7z" /><path d="M18 5v14" /></>),
  stop: svg(<rect x="6" y="6" width="12" height="12" rx="1.5" />, true),
  score: svg(<><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></>),
  close: svg(<path d="M6 6l12 12M18 6 6 18" />),
  check: svg(<path d="m5 12 5 5 9-10" />),
  x: svg(<path d="M7 7l10 10M17 7 7 17" />),
};

const SPEED_LABEL: Record<number, string> = { 1: "Real time", 10: "10×", 30: "30×", 60: "1 min/s", 300: "5 min/s", 900: "15 min/s", 3600: "1 h/s" };

// ======================================================================== view switcher
export function LensBar({ lens, setLens }: { lens: Lens; setLens: (l: Lens) => void }) {
  const items: [Lens, string][] = [["network", "Network"], ["health", "Health"], ["theft", "Theft"], ["meters", "Meters"]];
  return (
    <div className="lens-bar" role="tablist" aria-label="Map view">
      {items.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={lens === k} onClick={() => setLens(k)}>
          <span className={`lens-dot ${k}`} />{l}
        </button>
      ))}
    </div>
  );
}

// ======================================================================== condition card (one per view)
const STATUS_TXT: Record<string, string> = { ok: "OK", watch: "Watch", alarm: "Alarm", unknown: "No data" };
const CHECK_TXT: Record<string, (d: Json) => string> = {
  hotspot_c: (d) => `hot-spot ${d.hotspot_c} °C`,
  loading_pct: (d) => `load ${d.loading_pct} %`,
  vu_pct: (d) => `unbalance ${d.vu_pct} %`,
  unreachable_pct: (d) => `${d.unreachable} meters offline`,
};
/** Which checks set the DT's status, e.g. "unbalance 1.6 %". */
const why = (d: Json) => Object.entries(d.checks as Record<string, string>).filter(([, v]) => v === d.status).map(([k]) => CHECK_TXT[k]?.(d) ?? k).join(", ");

export function LensCard(p: {
  lens: Lens; cond: Json | null; loading: boolean; net: Json; incidentsOpen: Json[];
  when: { date: string; time: string }; setWhen?: (w: { date: string; time: string }) => void; fromReplay: boolean;
  month: string | null; setMonth: (m: string) => void;
}) {
  const [all, setAll] = useState(false);
  if (p.lens === "network") return null;
  const c = p.cond;
  const name = (id: string) => (p.net.dts as Json[]).find((d) => d.load_id === id)?.name ?? id;
  const head = (title: string, sub: ReactNode) => (
    <div className="lc-h"><b>{title}</b><span className="lc-sub">{sub}</span></div>
  );
  const when = p.fromReplay
    ? <span className="lc-when">{simClock(`${p.when.date}T${p.when.time}`)} · replay</span>
    : p.setWhen && (
      <span className="lc-when edit">
        <input type="date" min="2024-01-01" max="2024-12-31" value={p.when.date} onChange={(e) => e.target.value && p.setWhen!({ ...p.when, date: e.target.value })} aria-label="Date" />
        <input type="time" step={900} value={p.when.time} onChange={(e) => e.target.value && p.setWhen!({ ...p.when, time: e.target.value })} aria-label="Time" />
      </span>
    );

  if (!c) return <section className="lens-card">{head(p.lens === "health" ? "Transformer health" : p.lens === "theft" ? "Theft suspects" : "Meters", p.loading ? "Loading…" : "No data")}</section>;

  if (p.lens === "health") {
    const rows = Object.entries(c.dts as Record<string, Json>)
      .sort((a, b) => ({ alarm: 0, watch: 1, ok: 2, unknown: 3 } as Record<string, number>)[a[1].status] - ({ alarm: 0, watch: 1, ok: 2, unknown: 3 } as Record<string, number>)[b[1].status]
        || (b[1].hotspot_c ?? 0) - (a[1].hotspot_c ?? 0));
    const hc = c.health_counts;
    return (
      <section className="lens-card">
        {head("Transformer health", when)}
        <div className="lc-counts">
          <span className="ok"><b>{hc.ok}</b> OK</span><span className="watch"><b>{hc.watch}</b> Watch</span><span className="alarm"><b>{hc.alarm}</b> Alarm</span>
        </div>
        <table className="lc-table">
          <thead><tr><th>Transformer</th><th>Hot-spot</th><th>Load</th><th /></tr></thead>
          <tbody>
            {(all ? rows : rows.slice(0, 5)).map(([id, d]) => (
              <tr key={id}>
                <td>{name(id)}{d.status !== "ok" && <small className="why">{why(d)}</small>}</td>
                <td className="num">{d.hotspot_c != null ? `${d.hotspot_c.toFixed(0)} °C` : "–"}{d.hotspot_forecast_c != null && <small> → {d.hotspot_forecast_c.toFixed(0)}</small>}</td>
                <td className="num">{d.loading_pct != null ? `${d.loading_pct.toFixed(0)} %` : "–"}</td>
                <td><span className={`st ${d.status}`}>{STATUS_TXT[d.status]}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length > 5 && <button className="lc-more" onClick={() => setAll((v) => !v)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
        <p className="lc-note">Alarm at {c.limits.hotspot_c.alarm} °C hot-spot, {c.limits.loading_pct.alarm} % load or {c.limits.vu_pct.alarm} % unbalance. Hot-spot: {c.sources.hotspot}.</p>
      </section>
    );
  }

  if (p.lens === "theft") {
    const byDt: Record<string, number> = {};
    for (const s of c.suspects as Json[]) byDt[s.dt] = (byDt[s.dt] ?? 0) + 1;
    const top = Object.entries(byDt).sort((a, b) => b[1] - a[1]).slice(0, all ? 13 : 4);
    const both = (c.suspects as Json[]).filter((s) => s.methods.length > 1).length;
    return (
      <section className="lens-card">
        {head("Theft suspects", (
          <select className="lc-month" value={p.month ?? c.month} onChange={(e) => p.setMonth(e.target.value)} aria-label="Month">
            {(c.theft.months as string[]).map((m) => <option key={m} value={m}>{new Date(m + "-01T00:00:00").toLocaleDateString("en-GB", { month: "long", year: "numeric" })}</option>)}
          </select>
        ))}
        <div className="lc-big"><b>{c.suspects.length}</b><span>households to inspect, of {nf(c.theft.eligible)}</span></div>
        <div className="lc-split">
          <span><i className="sus c1" />Step drop (C1) <b>{c.theft.list_size_c1}</b></span>
          <span><i className="sus s5" />Tariff shift (Stage 5) <b>{c.theft.list_size_stage5}</b></span>
          {both > 0 && <span>On both lists <b>{both}</b></span>}
        </div>
        <table className="lc-table">
          <thead><tr><th>Transformer</th><th>Suspects</th><th>Unexplained</th></tr></thead>
          <tbody>
            {top.map(([id, n]) => (
              <tr key={id}><td>{name(id)}</td><td className="num">{n}</td>
                <td className="num">{c.dts[id]?.theft_balance_kwh != null ? `${nf(c.dts[id].theft_balance_kwh)} kWh` : "–"}</td></tr>
            ))}
          </tbody>
        </table>
        <button className="lc-more" onClick={() => setAll((v) => !v)}>{all ? "Show fewer" : "Show all transformers"}</button>
        <p className="lc-note">Ranked lists for inspection, not proof of theft. Demonstration data from dataset v2. Unexplained energy is the DT meter minus its households' meters for the month.</p>
      </section>
    );
  }

  // meters
  const dark = p.incidentsOpen.reduce((s: number, i: Json) => s + (i.off?.consumers ?? 0), 0);
  return (
    <section className="lens-card">
      {head("Meters", <span className="lc-when">last bulk read · recorded day</span>)}
      <div className="lc-grid">
        <div><b>{nf(c.meters.consumers)}</b><span>Consumer meters</span></div>
        <div><b>{nf(c.meters.reporting)}</b><span>Reporting</span></div>
        <div><b>{nf(c.meters.unreachable)}</b><span>Unreachable</span></div>
        <div><b>{c.meters.dt_meters.length}</b><span>Feeder and DT meters</span></div>
      </div>
      <div className={`lc-live ${dark ? "bad" : ""}`}><span className="sd" />{dark ? `${nf(dark)} meters without supply now (open incidents)` : "No meters without supply now"}</div>
      <p className="lc-note">Zoom in to see each smart meter. Grey meters have no supply. Hover a transformer for its meter count.</p>
    </section>
  );
}

// ======================================================================== replay day calendar
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
/** Month grid of 2024: days with a live recording or a batch run of the fault engine can be picked. */
export function ReplayCalendar({ days, value, onChange }: { days: Json[]; value: string | null; onChange: (d: string) => void }) {
  const by = new Map<string, Json>(days.map((d) => [d.date as string, d]));
  const year = Number((value ?? days[0]?.date ?? "2024-01-01").slice(0, 4));
  const [month, setMonth] = useState(() => Number((value ?? days[0]?.date ?? "2024-01-01").slice(5, 7)) - 1);
  const first = (new Date(year, month, 1).getDay() + 6) % 7;            // Monday first
  const n = new Date(year, month + 1, 0).getDate();
  const cells: (number | null)[] = [...Array(first).fill(null), ...Array.from({ length: n }, (_, i) => i + 1)];
  const key = (d: number) => `${year}-${String(month + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  const inMonth = (m: number) => days.filter((d) => Number(d.date.slice(5, 7)) - 1 === m).length;
  return (
    <div className="cal">
      <div className="cal-h">
        <button className="x" onClick={() => setMonth((m) => Math.max(0, m - 1))} disabled={month === 0} aria-label="Previous month">{svg(<path d="m15 6-6 6 6 6" />)}</button>
        <b>{MONTHS[month]} {year}</b><span className="muted">{inMonth(month)} day{inMonth(month) === 1 ? "" : "s"}</span>
        <button className="x" onClick={() => setMonth((m) => Math.min(11, m + 1))} disabled={month === 11} aria-label="Next month">{svg(<path d="m9 6 6 6-6 6" />)}</button>
      </div>
      <div className="cal-grid" role="grid">
        {["M", "T", "W", "T", "F", "S", "S"].map((w, i) => <span key={i} className="cal-w">{w}</span>)}
        {cells.map((d, i) => {
          if (d == null) return <span key={i} />;
          const rec = by.get(key(d));
          return (
            <button key={i} className={`cal-d ${rec ? rec.kind : ""} ${value === key(d) ? "on" : ""}`} disabled={!rec} onClick={() => onChange(key(d))}
              title={rec ? `${rec.faults} fault${rec.faults === 1 ? "" : "s"}, ${rec.lv} LT outage${rec.lv === 1 ? "" : "s"} · ${rec.kind === "live" ? "live recording" : "engine batch run"}` : undefined}>
              {d}{rec && <i />}
            </button>
          );
        })}
      </div>
      <div className="cal-legend"><span><i className="live" />Live recording</span><span><i className="batch" />Fault engine batch run</span></div>
    </div>
  );
}

// ======================================================================== replay bar
export function ReplayBar({ st, control, canControl, onScore }: {
  st: ReplayState; control: (a: string, s?: number) => Promise<Json>; canControl: boolean; onScore: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const run = async (a: string, s?: number) => { setBusy(true); try { await control(a, s); } finally { setBusy(false); } };
  const playing = st.status === "playing";
  const ended = st.status === "ended";
  return (
    <div className="replay-bar" role="region" aria-label="Replay">
      <div className="rb-top">
        <span className="rb-tag">Replay</span>
        <b className="rb-clock mono">{simClock(st.sim_time)}</b>
        <span className="rb-src">{ended ? "Day complete" : playing ? (st.kind === "batch" ? "Playing the fault engine's batch results" : "Playing the recorded live day") : "Paused"}</span>
      </div>
      <div className="rb-track" aria-label="Day progress">
        <div className="rb-fill" style={{ width: `${(st.progress * 100).toFixed(2)}%` }} />
        {(st.released as Json[]).map((e) => {
          const t = new Date(e.t);
          const f = (t.getHours() * 3600 + t.getMinutes() * 60 + t.getSeconds()) / 86400;
          return <span key={e.incident_id} className={`rb-tick ${e.kind}`} style={{ left: `${(f * 100).toFixed(2)}%` }} title={`${simClock(e.t, false)} ${e.title}`} />;
        })}
        <span className="rb-hours"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></span>
      </div>
      {canControl && (
        <div className="rb-controls">
          {!ended && <button className="rb-btn main" onClick={() => run(playing ? "pause" : "resume")} disabled={busy} aria-label={playing ? "Pause" : "Play"}>{playing ? I.pause : I.play}</button>}
          {!ended && <button className="rb-btn" onClick={() => run("next")} disabled={busy} title="Skip to the next event">{I.next}<span>Next event</span></button>}
          <label className="rb-speed">
            <span>Pace</span>
            <select value={st.speed} onChange={(e) => run("speed", Number(e.target.value))} aria-label="Replay pace">
              {(st.speeds as number[]).map((s) => <option key={s} value={s}>{SPEED_LABEL[s] ?? `${s}×`}</option>)}
            </select>
          </label>
          <span className="rb-flex" />
          {st.has_score && <button className={`rb-btn ${ended ? "primary" : ""}`} onClick={onScore}>{I.score}<span>Scorecard</span></button>}
          <button className="rb-btn" onClick={() => run("stop")} disabled={busy} title="End the replay and close its incidents">{I.stop}<span>End</span></button>
        </div>
      )}
    </div>
  );
}

// ======================================================================== live pipeline panel
export function LivePanel({ st, onClose }: { st: Json | null; onClose: () => void }) {
  const on = !!st?.running;
  const c = st?.counts ?? {};
  const L = st?.listener;
  const n = (v: unknown) => (v == null ? "–" : nf(Number(v)));
  const steps: [string, string, [string, string][]][] = [
    ["Meters", "Simulated meters that answer over Modbus like real ones: one at the substation, one at each transformer" + (st?.consumers ? ", and the consumer meters behind a head-end system." : "."),
      [["Substation and transformer meters reporting", L ? `${L.meters_reporting} of ${L.meters}` : "–"], ...(st?.consumers ? [["Consumer meters answering reads", `${n(st.consumers.reporting)} of ${n(st.consumers.meters)}`] as [string, string]] : [])]],
    ["Gateway and broker", "The gateway polls the meters and publishes every reading and fault recording to the MQTT broker.",
      [["Broker connection", L ? (L.broker_connected ? "Connected" : "Down") : "–"], ["Messages received", n(L?.received)]]],
    ["Validation", "The listener checks each message (format, known meter, duplicates, order, plausible values) and republishes the good ones. A value is never changed.",
      [["Accepted", n(L?.accepted)], ["Rejected", n(L?.rejected)], ["Delay, meter poll to validated (typical / 95 %)", L?.latency_ms?.p50 != null ? `${Math.round(L.latency_ms.p50)} / ${Math.round(L.latency_ms.p95)} ms` : "–"]]],
    ["Engines", "The analytics read only the validated stream and raise one alert per fault or outage.",
      [["Readings processed", n(c.telemetry)], ["Fault recordings processed", n(c.bursts)], ...(st?.consumers ? [["Consumer-meter alarms processed", n(c.ami_event)] as [string, string]] : []), ["Alerts raised", n(st?.alerts_emitted)], ["Engine errors", n(st?.errors)]]],
    ["Dashboard", "Each alert opens an incident here the moment it is written.", [["Alerts received by the dashboard", n(st?.alerts_read)]]],
  ];
  return (
    <aside className="ops-side" aria-label="Live pipeline">
      <div className="sp-head">
        <div className="sp-head-main">
          <div className="sp-meta"><span className={`badge ${on ? "good" : "neutral"}`}><span className="bdot" />{on ? "Running" : "Not running"}</span>{on && st?.sim_time && <span>simulated clock {simClock(st.sim_time)}</span>}</div>
          <h2>Live pipeline</h2>
          <p className="sp-sub">{on ? "The meters, gateway, broker, validation and engines are running now. Faults appear on the map as the engines find them." : "The dashboard is not attached to a running pipeline. What you see comes from the Demo menu."}</p>
        </div>
        <button className="x" onClick={onClose} aria-label="Close">{I.close}</button>
      </div>
      <div className="sp-body">
        {!on && (
          <section className="sp-sec">
            <div className="sp-sec-h"><span className="cap">Start it</span></div>
            <p>Run this in the project folder. It starts the meters, the gateway, the broker, the listener, the engines and this dashboard together:</p>
            <pre className="lv-cmd">{st?.how_to_start ?? "python scripts/run_live.py"}</pre>
            <p className="lc-note">Needs a Mosquitto broker and a simulated year of meter data. With the full (v2) data it runs every meter including the consumer meters; without it, the substation and transformer meters and the fault engine. The meters are simulated devices: no physical meter is connected.</p>
            {st?.attached && <p className="lc-note">Last sign of a run: {st.state_age_s != null ? `${Math.round(st.state_age_s)} s ago` : "unknown"}.</p>}
          </section>
        )}
        {on && (
          <section className="sp-sec">
            <div className="sp-sec-h"><span className="cap">From meter to incident</span></div>
            <ol className="ev">
              {steps.map(([title, text, facts]) => (
                <li key={title}><b>{title}</b><p>{text}</p>
                  <dl className="ev-facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></li>
              ))}
            </ol>
            <p className="lc-note">{L ? "Counters are read from the listener and the engines every two seconds." : "The listener's address is not set, so its counters are not shown."} The meters are simulated devices; everything after them is the real software path.</p>
          </section>
        )}
        {st?.recent?.length > 0 && (
          <section className="sp-sec">
            <div className="sp-sec-h"><span className="cap">Latest alerts from the engines</span></div>
            <table className="sc-table">
              <tbody>
                {(st.recent as Json[]).map((a, i) => (
                  <tr key={i}><td className="mono">{simClock(a.t_sim, false)}</td><td><b>{a.title}</b><small>{a.kind === "fault" ? "Fault engine" : a.kind === "lv_outage" ? "LV outage engine" : "Thermal engine"} · {a.stage}</small></td></tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </div>
    </aside>
  );
}

// ======================================================================== scorecard (after the replay)
export function ScorecardPanel({ onClose }: { onClose: () => void }) {
  const s = useApi("/api/ops/replay/score");
  const d: Json = s.data;
  const pct = (w: Json) => `${Math.round(w.p * 100)} %`;
  const ok = (b: boolean) => <span className={`yn ${b ? "y" : "n"}`}>{b ? I.check : I.x}</span>;
  return (
    <aside className="ops-side" aria-label="Replay scorecard">
      <div className="sp-head">
        <div className="sp-head-main">
          <div className="sp-meta"><span className="badge neutral">Replay</span><span>{d?.date}</span></div>
          <h2>How the system did</h2>
          <p className="sp-sub">The recorded day checked against what really happened. Computed offline by scripts/score_replay.py; the dashboard never reads the truth itself.</p>
        </div>
        <button className="x" onClick={onClose} aria-label="Close">{I.close}</button>
      </div>
      <div className="sp-body">
        {!d && <section className="sp-sec">{s.error ? <div className="alert">{s.error}</div> : <span className="spinner" />}</section>}
        {d && <>
          <div className="kpi-strip four">
            <div><b>{d.summary.faults_detected}/{d.summary.faults}</b><span>Faults detected</span></div>
            <div><b>{d.summary.lv_correct}/{d.summary.lv_outages}</b><span>LT outages located</span></div>
            <div><b className={d.summary.false_operations ? "c-warn" : ""}>{d.summary.false_operations}</b><span>False alarms</span></div>
            <div><b>{Math.max(...(d.summary.alarm_latency_s as number[])).toFixed(0)} s</b><span>Slowest alarm</span></div>
          </div>
          <section className="sp-sec">
            <div className="sp-sec-h"><span className="cap">11 kV faults</span></div>
            <table className="sc-table">
              <thead><tr><th>Time</th><th>Found</th><th>Engine said</th><th>Alarm</th></tr></thead>
              <tbody>{(d.faults as Json[]).map((f) => (
                <tr key={f.t_true}><td className="mono">{simClock(f.t_true, false)}</td><td>{ok(f.detected)}</td>
                  <td>{f.engine_type} · zone {f.engine_zone}<small>first meter {f.first_meter}</small></td>
                  <td className="num">{f.alarm_latency_s?.toFixed(1)} s</td></tr>
              ))}</tbody>
            </table>
            <p className="lc-note">{d.not_scored} Tested: type {pct(d.tested.fault.type_4class)} ({d.tested.fault.type_4class.k}/{d.tested.fault.type_4class.n}), zone {pct(d.tested.fault.zone)} ({d.tested.fault.zone.k}/{d.tested.fault.zone.n}), detection {d.tested.fault.detected.k}/{d.tested.fault.detected.n} with {d.tested.fault.quiet_windows_alarmed.k} false alarms in {d.tested.fault.quiet_windows_alarmed.n} quiet windows.</p>
          </section>
          <section className="sp-sec">
            <div className="sp-sec-h"><span className="cap">LT outages</span></div>
            <table className="sc-table">
              <thead><tr><th>Time</th><th>Right device</th><th>What failed</th><th>Located</th></tr></thead>
              <tbody>{(d.lv_outages as Json[]).map((o) => (
                <tr key={o.t_start}><td className="mono">{simClock(o.t_start, false)}</td><td>{ok(o.correct)}</td>
                  <td>{o.kind === "incomer" ? "Pillar incomer" : o.one_phase ? "One phase of a circuit" : "LT circuit"}<small className="mono">{o.device_true}</small></td>
                  <td className="num">{o.time_to_locate_s != null ? `${o.time_to_locate_s.toFixed(0)} s` : "–"}</td></tr>
              ))}</tbody>
            </table>
          </section>
          {(d.false_operations as Json[]).length > 0 && (
            <section className="sp-sec">
              <div className="sp-sec-h"><span className="cap">False alarms</span></div>
              {(d.false_operations as Json[]).map((f) => (
                <div key={f.t + f.device} className="fa"><b className="mono">{f.device}</b><span>{simClock(f.t, false)} · {f.n_dark_meters} meter · {f.why}</span></div>
              ))}
              <p className="lc-note">Expected at this rate: in testing, {d.tested.lv.false_ops} of {nf(d.tested.lv.predicted_ops)} predicted operations were false; the right device was named {pct(d.tested.lv.device_named)} of the time ({d.tested.lv.device_named.k}/{d.tested.lv.device_named.n}).</p>
            </section>
          )}
          <section className="sp-sec">
            <div className="sp-sec-h"><span className="cap">What ran</span></div>
            <p className="muted">{d.what}</p>
          </section>
        </>}
      </div>
    </aside>
  );
}
