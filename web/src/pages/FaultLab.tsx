// Project results: fault trigger vs engine.  Simulate a fault (or replay a recorded
// test fault), then compare the simulation's ground truth with what the IS 17036
// engine estimated from the meter bursts alone.  Built to be presented: one flow,
// one verdict, details on demand, and a running scorecard for the session.
import { useEffect, useMemo, useState } from "react";
import type { Ctx } from "../App";
import { fmt, p, useApi, type Json } from "../api";
import Bursts from "../components/Bursts";
import GeoMap, { type Basemap } from "../components/GeoMap";
import SvgFeeder from "../components/SvgFeeder";
import { Pill, Seg } from "../components/ui";
import { binColor, ORANGE_RAMP } from "../theme";

type Tab = "new" | "recorded";
type View = "map" | "diagram";
type Form = { bus: string; ftype: string; phases: string; rf: string; custom: string; date: string; time: string };
type Req = { bus: string; ftype: string; phases: string; rf_ohm: number | null; time: string };
type Log = { req: Req; recorded: number | null; zone: string | null; trueZone: string; ftype: string | null; zoneOk: boolean; typeOk: boolean };

const DIP_MAX = 100;                                    // pp of declared voltage, colour ramp
const LOG_KEY = "sg-fault-lab-log";

async function post(path: string, body: Json): Promise<Json> {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `${r.status} ${r.statusText}`);
  return d;
}

function loadLog(): Log[] {
  try { return JSON.parse(sessionStorage.getItem(LOG_KEY) || "[]"); } catch { return []; }
}
function saveLog(l: Log[]) {
  try { sessionStorage.setItem(LOG_KEY, JSON.stringify(l.slice(0, 50))); } catch { /* storage blocked: log lives for this page only */ }
}

const ph = (s: string) => s.split("").join("–");
const when = (t: string) => String(t).replace("T", " ").slice(0, 16);
const rfText = (r: number | null) => (r == null ? "arc" : `${fmt.n(r, 0)} Ω`);

export default function FaultLab({ mode, layout }: Ctx) {
  const opts = useApi("/api/faults/options");
  const recorded = useApi("/api/results/faults/events");
  const study = useApi("/api/results/faults");

  const [tab, setTab] = useState<Tab>("new");
  const [view, setView] = useState<View>("map");
  const [basemap, setBasemap] = useState<Basemap>("streets");
  const [form, setForm] = useState<Form>({ bus: "692", ftype: "SLG", phases: "a", rf: "0", custom: "10", date: "2024-06-25", time: "14:05" });
  const [editing, setEditing] = useState(true);
  const [result, setResult] = useState<Json | null>(null);
  const [recId, setRecId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "hit" | "miss">("all");
  const [log, setLog] = useState<Log[]>(loadLog);

  const o: Json = opts.data;
  const arcTypes: string[] = o?.arc_types ?? ["LL", "3PH"];
  const set = (k: Partial<Form>) => setForm((f) => {
    const n = { ...f, ...k };
    const phs: string[] = o?.phases?.[n.ftype] ?? [];
    if (phs.length && !phs.includes(n.phases)) n.phases = phs[0];
    if (k.ftype) n.rf = arcTypes.includes(n.ftype) ? "arc" : "0";
    if (n.rf === "arc" && !arcTypes.includes(n.ftype)) n.rf = "0";
    return n;
  });

  const run = async (req: Req, recorded: number | null) => {
    setBusy(true);
    setErr(null);
    try {
      const d = await post("/api/faults/simulate", req);
      setResult(d);
      setRecId(recorded);
      setEditing(false);
      const e = d.engine;
      const entry: Log = { req, recorded, zone: e.zone ?? null, trueZone: d.truth.zone, ftype: e.ftype ?? null,
        zoneOk: !!e.zone_ok, typeOk: !!e.type_ok };
      setLog((l) => {
        const n = [entry, ...l];
        saveLog(n);
        return n;
      });
    } catch (e) {
      setErr(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };
  const fromForm = (f: Form): Req => ({
    bus: f.bus, ftype: f.ftype, phases: f.phases,
    rf_ohm: f.rf === "arc" ? null : f.rf === "custom" ? Number(f.custom) : Number(f.rf),
    time: `${f.date}T${f.time}:00`,
  });
  const random = () => {
    const pick = <T,>(a: T[]) => a[Math.floor(Math.random() * a.length)];
    const ftype = pick<string>(o?.types ?? ["SLG", "LL", "LLG", "3PH"]);
    const doy = Math.floor(Math.random() * 366);
    const f: Form = {
      ...form, bus: pick<Json>(o?.buses ?? [{ bus: "692" }]).bus, ftype, phases: pick<string>(o?.phases?.[ftype] ?? ["a"]),
      rf: arcTypes.includes(ftype) ? "arc" : pick(["0", "5", "20", "50"]),
      date: new Date(Date.UTC(2024, 0, 1 + doy)).toISOString().slice(0, 10),
      time: `${String(Math.floor(Math.random() * 24)).padStart(2, "0")}:${String(Math.floor(Math.random() * 60)).padStart(2, "0")}`,
    };
    setForm(f);
    run(fromForm(f), null);
  };
  const replay = (e: Json) => run({ bus: e.true_bus, ftype: e.true_ftype, phases: e.phases,
    rf_ohm: e.rf_model === "arc" ? null : e.rf_ohm, time: e.fault_time }, e.matched);
  const reopen = (l: Log) => {
    if (l.recorded == null) {
      const [date, t] = l.req.time.split("T");
      setForm((f) => ({ ...f, bus: l.req.bus, ftype: l.req.ftype, phases: l.req.phases,
        rf: l.req.rf_ohm == null ? "arc" : ["0", "5", "20", "50"].includes(String(l.req.rf_ohm)) ? String(l.req.rf_ohm) : "custom",
        custom: String(l.req.rf_ohm ?? 10), date, time: t.slice(0, 5) }));
    }
    setBusy(true);
    post("/api/faults/simulate", l.req).then((d) => { setResult(d); setRecId(l.recorded); setEditing(false); })
      .catch((e) => setErr(String(e.message || e))).finally(() => setBusy(false));
  };

  useEffect(() => {
    document.querySelector(".lab-panel .panel-body")?.scrollTo({ top: 0, behavior: "smooth" });
  }, [result]);

  // ---- map colouring: DTs by the dip the engine saw
  const eng: Json = result?.engine;
  const dtColor = useMemo(() => {
    const c: Record<string, string | null> = {};
    for (const [id, v] of Object.entries((result?.dips_pp ?? {}) as Record<string, number>)) c[id] = binColor(v, 0, DIP_MAX, ORANGE_RAMP);
    return c;
  }, [result]);
  const dtInfo = useMemo(() => {
    const c: Record<string, string> = {};
    for (const [id, v] of Object.entries((result?.dips_pp ?? {}) as Record<string, number>)) c[id] = `voltage dip ${fmt.n(v, 1)} pp`;
    return c;
  }, [result]);
  const zone = result && eng?.detected ? { buses: eng.zone_buses as string[], status: (eng.zone_ok ? "good" : "critical") as "good" | "critical" } : null;
  const trueBus = result ? result.truth.bus : null;
  const picking = tab === "new" && editing;

  // ---- benchmarks
  const recEvents: Json[] = recorded.data?.events ?? [];
  const recRows = recEvents.filter((e) => filter === "all" || (filter === "hit" ? e.zone_hit : !e.zone_hit));
  const s: Json = study.data;
  const benchZone = s?.zone ? p(s.zone.accuracy) : null;
  const benchType = s?.type ? p(s.type.accuracy_4class) : null;
  const zoneHits = log.filter((l) => l.zoneOk).length, typeHits = log.filter((l) => l.typeOk).length;

  return (
    <div className="lab">
      <section className="lab-map">
        {view === "map"
          ? <GeoMap mode={mode} layout={layout} basemap={basemap} dtColor={dtColor} dtInfo={dtInfo} zone={zone} trueBus={trueBus}
              pickedBus={picking ? form.bus : null} onBusClick={picking ? (b) => set({ bus: b }) : undefined} />
          : <SvgFeeder mode={mode} layout={layout} dtColor={dtColor} dtInfo={dtInfo} highlight={zone} trueBus={trueBus}
              onSelectBus={picking ? (b) => set({ bus: b }) : undefined} />}
        <div className="map-switch">
          <Seg label="View" value={view} onChange={setView} options={[{ v: "map", label: "Map" }, { v: "diagram", label: "Single-line" }]} />
          {view === "map" && <Seg label="Base map" value={basemap} onChange={setBasemap} options={[{ v: "streets", label: "Plain" }, { v: "satellite", label: "Satellite" }]} />}
        </div>
        {result && (
          <div className="map-legend floating">
            <div className="legend-inline" style={{ flexDirection: "column", gap: 4 }}>
              <span><i className="bolt" />simulated fault (truth)</span>
              <span><i style={{ background: eng?.zone_ok ? "#0ca30c" : "#d03b3b" }} />engine's zone</span>
              <span><i style={{ background: ORANGE_RAMP[4] }} />transformer voltage dip</span>
            </div>
          </div>
        )}
        {!result && picking && <div className="map-hint">Click a bus on the map to place the fault there</div>}
      </section>

      <aside className="lab-panel">
        <div className="panel-tabs">
          <Seg label="Source" value={tab} onChange={(v) => { setTab(v); if (v === "new") setEditing(true); }} options={[
            { v: "new", label: "Trigger a fault" }, { v: "recorded", label: "Replay a test fault" }]} />
        </div>
        <div className="panel-body">
          {tab === "new" && (editing || !result ? (
            <section className="block form">
              <label>Bus
                <select className="select" value={form.bus} onChange={(e) => set({ bus: e.target.value })}>
                  {(o?.buses ?? []).map((b: Json) => <option key={b.bus} value={b.bus}>Bus {b.bus} · zone {b.zone}</option>)}
                </select>
              </label>
              <label>Fault type
                <Seg label="Fault type" value={form.ftype} onChange={(v) => set({ ftype: v })}
                  options={(o?.types ?? ["SLG", "LL", "LLG", "3PH"]).map((t: string) => ({ v: t, label: t }))} />
              </label>
              <div className="form-row">
                <label>Phases
                  <select className="select" value={form.phases} onChange={(e) => set({ phases: e.target.value })}>
                    {(o?.phases?.[form.ftype] ?? []).map((x: string) => <option key={x} value={x}>{ph(x)}</option>)}
                  </select>
                </label>
                <label>Resistance
                  <select className="select" value={form.rf} onChange={(e) => set({ rf: e.target.value })}>
                    {arcTypes.includes(form.ftype) && <option value="arc">Arc</option>}
                    {["0", "5", "20", "50"].map((r) => <option key={r} value={r}>{r} Ω</option>)}
                    <option value="custom">Other…</option>
                  </select>
                </label>
                {form.rf === "custom" && (
                  <label>Ω
                    <input className="select" type="number" min={0} max={500} value={form.custom} style={{ width: 76 }}
                      onChange={(e) => set({ custom: e.target.value })} />
                  </label>
                )}
              </div>
              <div className="form-row">
                <label>Date
                  <input className="select" type="date" min="2024-01-01" max="2024-12-31" value={form.date} onChange={(e) => set({ date: e.target.value })} />
                </label>
                <label>Time (IST)
                  <input className="select" type="time" value={form.time} onChange={(e) => set({ time: e.target.value })} />
                </label>
              </div>
              <div className="form-row">
                <button className="btn primary" onClick={() => run(fromForm(form), null)} disabled={busy || !o}>{busy ? "Simulating…" : "⚡ Trigger fault"}</button>
                <button className="btn" onClick={random} disabled={busy || !o}>Random</button>
              </div>
            </section>
          ) : (
            <div className="summary-line">
              <span>Bus <b>{form.bus}</b> · {form.ftype} {ph(form.phases)} · {form.rf === "arc" ? "arc" : `${form.rf === "custom" ? form.custom : form.rf} Ω`} · {form.date} {form.time}</span>
              <span className="toolbar">
                <button className="btn" onClick={() => setEditing(true)}>Change</button>
                <button className="btn" onClick={random} disabled={busy}>Random</button>
              </span>
            </div>
          ))}

          {tab === "recorded" && (
            <section className="block">
              <Seg label="Filter" value={filter} onChange={setFilter} options={[
                { v: "all", label: `All ${recEvents.length}` },
                { v: "hit", label: `Found ${recEvents.filter((e) => e.zone_hit).length}` },
                { v: "miss", label: `Missed ${recEvents.filter((e) => !e.zone_hit).length}` }]} />
              <div className="tablewrap" style={{ maxHeight: 220 }}>
                <table>
                  <thead><tr><th>Time</th><th>Fault</th><th>Engine</th></tr></thead>
                  <tbody>
                    {recRows.map((e) => (
                      <tr key={e.matched} className="clickable" aria-selected={recId === e.matched} onClick={() => replay(e)}>
                        <td className="mono">{when(e.fault_time ?? e.onset)}</td>
                        <td>{e.true_ftype} at {e.true_bus}</td>
                        <td>{e.zone_hit ? "✓" : "✕"} zone {e.zone}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {err && <div className="error">{err}</div>}
          {busy && <div className="muted small">Simulating the fault and running the engine…</div>}
          {result && <Verdict mode={mode} d={result} recId={recId} />}

          <Scorecard log={log} zoneHits={zoneHits} typeHits={typeHits} benchZone={benchZone} benchType={benchType}
            onOpen={reopen} onClear={() => { setLog([]); saveLog([]); }} />
        </div>
      </aside>
    </div>
  );
}

function Verdict({ mode, d, recId }: { mode: Ctx["mode"]; d: Json; recId: number | null }) {
  const t = d.truth, e = d.engine, inp = d.input;
  const ms = (s: number | null | undefined) => (s == null ? "–" : `${fmt.n(s * 1000, 0)} ms`);
  const ok = (b: boolean) => <span className={b ? "ok" : "bad"}>{b ? "✓" : "✕"}</span>;
  return (
    <section className="block verdict">
      <div className="row-between">
        <h2>{recId != null ? `Test fault #${recId}` : "Result"}</h2>
        {e.detected
          ? (e.zone_ok && e.type_ok ? <Pill status="good">Engine correct</Pill>
            : e.zone_ok ? <Pill status="warning">Zone right, type wrong</Pill>
            : <Pill status="critical">Zone wrong</Pill>)
          : <Pill status="critical">Not detected</Pill>}
      </div>
      <table className="compare">
        <thead><tr><th /><th>Simulated</th><th>Engine estimate</th></tr></thead>
        <tbody>
          <tr><td>Location</td><td>Bus {t.bus} (zone {t.zone})</td>
            <td>{e.detected ? <>{ok(e.zone_ok)} Zone {e.zone} <span className="muted">({(e.zone_buses ?? []).join(", ")})</span></> : "–"}</td></tr>
          <tr><td>Type</td><td>{t.ftype} ({ph(t.phases)})</td><td>{e.detected ? <>{ok(e.type_ok)} {e.ftype ?? "undetermined"}</> : "–"}</td></tr>
          <tr><td>Cleared in</td><td>{t.cleared ? ms(t.t_clear_s) : "not tripped"}</td>
            <td>{e.detected && e.clearing_ms != null ? `${fmt.n(e.clearing_ms, 0)} ms` : "–"}</td></tr>
        </tbody>
      </table>
      <details>
        <summary>More detail</summary>
        <table className="compare">
          <tbody>
            <tr><td>Time</td><td colSpan={2}>{when(inp.time)} IST · pre-fault loads: {inp.prefault}</td></tr>
            <tr><td>Resistance</td><td>{inp.rf_model === "arc" ? `arc ${fmt.n(inp.rf_ohm, 2)} Ω` : `${fmt.n(inp.rf_ohm, 0)} Ω`}</td><td className="muted">not estimated</td></tr>
            <tr><td>Current</td><td>{fmt.int(t.i_fault_a)} A at the fault</td><td>{e.detected ? `${fmt.int(e.i_head_max_a)} A at the feeder head` : "–"}</td></tr>
            <tr><td>Protection</td><td>{t.relay_element === "earth_fault" ? "earth-fault" : t.relay_element === "phase" ? "phase" : "no"} relay</td>
              <td>{e.t_expected_clear_s != null ? `IDMT curve expects ${ms(e.t_expected_clear_s)}` : "–"}</td></tr>
            <tr><td>Lowest voltage</td><td className="muted">–</td><td>{e.detected ? `${fmt.n(e.residual_pct, 1)} % of declared` : "–"}</td></tr>
            <tr><td>Baseline</td><td className="muted">deepest single dip</td><td>{e.detected ? `zone ${e.baseline_zone} (bus ${e.baseline_bus})` : "–"}</td></tr>
          </tbody>
        </table>
        <p className="muted small">The engine sees only the 14 physical meters' validated bursts and outputs a zone, not a point. Zone E (671, 680, 692) cannot be split: 671–692 is a switch.</p>
      </details>
      <details>
        <summary>Voltage and current at the meters</summary>
        <Bursts key={`${inp.time}-${t.bus}-${t.ftype}`} mode={mode} burst={d.burst} compact />
      </details>
    </section>
  );
}

function Scorecard({ log, zoneHits, typeHits, benchZone, benchType, onOpen, onClear }: {
  log: Log[]; zoneHits: number; typeHits: number; benchZone: number | null; benchType: number | null;
  onOpen: (l: Log) => void; onClear: () => void;
}) {
  return (
    <section className="block scorecard">
      <div className="row-between">
        <h3>Scorecard</h3>
        {log.length > 0 && <button className="btn link" onClick={onClear}>Reset</button>}
      </div>
      <div className="score-row">
        <div className="score"><span className="muted small">This session</span>
          <b>{log.length ? `${zoneHits}/${log.length}` : "–"}</b><span className="muted small">zone · {log.length ? `${typeHits}/${log.length}` : "–"} type</span></div>
        <div className="score"><span className="muted small">Test study (100 faults)</span>
          <b>{benchZone != null ? fmt.pct(benchZone, 0) : "–"}</b><span className="muted small">zone · {benchType != null ? fmt.pct(benchType, 0) : "–"} type</span></div>
      </div>
      {log.length > 0 && (
        <ul className="log">
          {log.slice(0, 8).map((l, i) => (
            <li key={i}>
              <button className="log-item" onClick={() => onOpen(l)}>
                <span>{l.recorded != null ? `#${l.recorded} ` : ""}{l.req.ftype} at {l.req.bus} <span className="muted">· {rfText(l.req.rf_ohm)}</span></span>
                <span><span className={l.zoneOk ? "ok" : "bad"}>{l.zoneOk ? "✓" : "✕"}</span> zone {l.zone ?? "–"} <span className={l.typeOk ? "ok" : "bad"}>{l.typeOk ? "✓" : "✕"}</span> {l.ftype ?? "–"}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
