// Results tab of the operations dashboard: the project as it is presented.
// Same shell, tokens and components as the operator view (ops.css).  Sections:
//   Overview        what was built and the headline numbers, one card per engine
//   Fault trigger   simulate (or replay) a fault; the engine's estimate vs the truth
//   Fault detection / Energy & theft / Transformer thermal / Power quality / System
//                   the frozen Layer 3 results (report pages, restyled by .rs-page)
import { useMemo, useState, type ReactNode } from "react";
import type { Ctx } from "../App";
import { fmt, p as prop, useApi, type Json } from "../api";
import Bursts from "../components/Bursts";
import Faults from "../pages/Faults";
import LvOutage from "../pages/LvOutage";
import Platform from "../pages/Platform";
import PowerQuality from "../pages/PowerQuality";
import System from "../pages/System";
import Theft from "../pages/Theft";
import Thermal from "../pages/Thermal";
import OpsMap, { type Layers } from "./OpsMap";
import { send } from "./opsApi";
import "./results.css";

type Props = Ctx & { net: Json; section: string };

export const SECTIONS: { id: string; label: string; blurb: string }[] = [
  { id: "overview", label: "Overview", blurb: "What we built, in numbers" },
  { id: "trigger", label: "Fault trigger vs engine", blurb: "Simulate a fault, compare" },
  { id: "faults", label: "Fault detection", blurb: "100 test faults, scored once" },
  { id: "lv", label: "LV outage location", blurb: "Consumer meters name the fuse" },
  { id: "theft", label: "Energy & theft", blurb: "Energy balance, detectors" },
  { id: "thermal", label: "Transformer thermal", blurb: "Hot-spot, forecast" },
  { id: "pq", label: "Power quality", blurb: "Voltage unbalance" },
  { id: "platform", label: "Platform week", blurb: "Every process, end to end" },
  { id: "system", label: "System", blurb: "Early benchmarks, data files" },
];

const I = (d: ReactNode) => (
  <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{d}</svg>
);
const Icon = {
  chevron: I(<path d="m9 6 6 6-6 6" />),
  back: I(<path d="m15 6-6 6 6 6" />),
  target: I(<><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="2" /></>),
  check: I(<path d="m5 12 5 5 9-10" />),
  x: I(<path d="M6 6l12 12M18 6 6 18" />),
};

export default function ResultsView(p: Props) {
  const sec = SECTIONS.find((s) => s.id === p.section) ?? SECTIONS[0];
  const ctx: Ctx = { mode: p.mode, config: p.config, layout: p.layout, meta: p.meta };
  return (
    <div className="rs">
      <nav className="rs-nav" aria-label="Results sections">
        <div className="cap pad">Project results</div>
        {SECTIONS.map((s) => (
          <a key={s.id} href={`#/results/${s.id}`} aria-current={s.id === sec.id ? "page" : undefined}>
            <b>{s.label}</b><small>{s.blurb}</small>
          </a>
        ))}
        <div className="rs-nav-foot">Simulated Delhi 11 kV feeder (IEEE 13-bus, illustrative placement). Headlines are dataset v2, the final results; dataset v1 appears only as a labelled, superseded comparison. Numbers are from the frozen test half unless marked.</div>
      </nav>
      <div className={`rs-body ${sec.id === "trigger" ? "full" : ""}`}>
        {sec.id === "overview" && <Overview net={p.net} />}
        {sec.id === "trigger" && <TriggerLab {...p} />}
        {sec.id === "faults" && <div className="rs-page"><Faults {...ctx} /></div>}
        {sec.id === "lv" && <div className="rs-page"><LvOutage {...ctx} /></div>}
        {sec.id === "theft" && <div className="rs-page"><Theft {...ctx} /></div>}
        {sec.id === "platform" && <div className="rs-page"><Platform {...ctx} /></div>}
        {sec.id === "thermal" && <div className="rs-page"><Thermal {...ctx} /></div>}
        {sec.id === "pq" && <div className="rs-page"><PowerQuality {...ctx} /></div>}
        {sec.id === "system" && <div className="rs-page"><System {...ctx} /></div>}
      </div>
    </div>
  );
}

// ======================================================================== overview
const pctCI = (x?: Json) => (x ? `${x.k} of ${x.n}; 95 % range ${Math.round(x.lo * 100)}–${Math.round(x.hi * 100)} %` : undefined);

function Overview({ net }: { net: Json }) {
  const f = useApi("/api/results/faults").data as Json;
  const t = useApi("/api/results/theft").data as Json;
  const th = useApi("/api/results/thermal").data as Json;
  const u = useApi("/api/results/unbalance").data as Json;
  const lv = useApi("/api/results/lv-outage").data as Json;
  const w = useApi("/api/results/platform").data as Json;
  const p4 = t?.phase4b;
  const n3 = (v?: number | null) => (v == null ? "–" : v.toFixed(3));
  const tot = net?.totals;
  const steps: [string, string, string, string[]][] = [
    ["Simulate", "Layer 1", "A computer model of one 11 kV feeder for every 15 minutes of 2024.",
      ["IEEE 13-node feeder re-based to 11 kV, with 13 distribution transformers", "Household load curves from real meter data, Delhi weather and calendar", "200 faults and six kinds of meter tampering injected, with the true answer recorded"]],
    ["Measure", "Layer 2", "The model is read the way a utility reads its network: through meters.",
      ["14 meters at the substation and transformers, read over Modbus", "Every reading and fault recording published over MQTT", "Each message checked against a schema; rejects set aside, values never altered"]],
    ["Analyse", "Layer 3", "Engines that see only the checked meter data, never the true answer.",
      ["Fault engine: detects, types and places 11 kV faults", "Theft engine: energy balance and a per-household ranking", "Thermal and power-quality engines: transformer heating, voltage unbalance"]],
    ["Operate", "Layer 4", "This dashboard, for the control room and the field crew.",
      ["Operations: the live map, incidents with their evidence log, crew dispatch", "Results: what each engine scored, and how it was tested", "Fault trigger: try a fault yourself and compare with the truth"]],
  ];
  const Card = ({ id, title, about, reads, takeaway, children }: { id: string; title: string; about: string; reads: string; takeaway: ReactNode; children: ReactNode }) => (
    <section className="rs-card">
      <div className="rs-card-h"><b>{title}</b><a href={`#/results/${id}`}>Details {Icon.chevron}</a></div>
      <p className="rs-about">{about}</p>
      <p className="rs-reads"><span className="cap">Reads</span>{reads}</p>
      <div className="rs-kpis">{children}</div>
      <p className="rs-take"><b>What this means.</b> {takeaway}</p>
    </section>
  );
  const K = ({ v, unit, label, sub }: { v: ReactNode; unit?: string; label: string; sub?: ReactNode }) => (
    <div><b>{v}{unit && <small> {unit}</small>}</b><span>{label}</span>{sub && <em>{sub}</em>}</div>
  );
  return (
    <div className="rs-overview">
      <header className="rs-hero">
        <h1>Smart-grid analytics on a simulated Delhi feeder</h1>
        <p>A power utility has meters at its substations, its transformers and, increasingly, in every home. This project asks how much those meters alone can tell the control room: where a fault is, where energy is being stolen, which transformer is running hot. We built a full year of a simulated 11 kV feeder, metered it the way a utility would, and wrote engines that work only from the meter data. Because the feeder is simulated, the true answer is always known, so every engine can be scored exactly.</p>
      </header>

      {tot && (
        <div className="rs-facts">
          <div><b>{tot.dts}</b><span>distribution transformers</span></div>
          <div><b>{fmt.int(tot.consumers)}</b><span>consumer meters on the map</span></div>
          <div><b>{fmt.n(tot.ht_km, 1)} <small>km</small></b><span>of 11 kV line</span></div>
          <div><b>{fmt.int(tot.circuits)}</b><span>low-voltage circuits</span></div>
          <div><b>35,136</b><span>15-minute steps in 2024</span></div>
          <div><b>10 <small>ms</small></b><span>between samples in a fault recording</span></div>
        </div>
      )}

      <section>
        <h2 className="rs-h2">How it fits together</h2>
        <p className="rs-sub">Four layers, each feeding the next. An engine in layer 3 can only see what layer 2 delivered.</p>
        <ol className="rs-steps">
          {steps.map(([h, l, d, pts]) => <li key={h}><span className="cap">{l}</span><b>{h}</b><p>{d}</p><ul>{pts.map((x) => <li key={x}>{x}</li>)}</ul></li>)}
        </ol>
      </section>

      <section>
        <h2 className="rs-h2">What each engine found</h2>
        <p className="rs-sub">Headline figures, each scored against the simulation's true answer on data the engine had not seen while being set up. Open a card for the method, the full tables and the limits.</p>
        <div className="rs-grid">
          <Card id="faults" title="Fault detection" reads="10 ms voltage and current recordings from the substation meter and the 13 transformer meters"
            about="When a wire on the 11 kV line touches the ground or another wire, the engine says that a fault happened, what kind it is, and which of seven sections of the feeder it is on."
            takeaway={<>The section is right in {f ? fmt.pct(prop(f.zone?.accuracy), 0) : "–"} of faults against {f ? fmt.pct(prop(f.zone?.baseline), 0) : "–"} for the simple rule “transformer with the deepest dip”. Detection is saturated by construction: one breaker cuts everything. On the full platform the alert misses its 1 s target, because the consumer meters' Last Gasp storm queues with the fault recording.</>}>
            <K v={f ? fmt.pct(prop(f.detection?.recall), 0) : "–"} label="faults detected" sub={f ? `${f.detection.recall.k} of ${f.detection.recall.n}; ${f.detection.quiet_windows_with_alarm.k} false alarms in ${f.detection.quiet_windows_with_alarm.n} quiet periods` : undefined} />
            <K v={f ? fmt.pct(prop(f.zone?.accuracy), 0) : "–"} label="placed on the right section" sub={pctCI(f?.zone?.accuracy)} />
            <K v={f ? fmt.pct(prop(f.type?.accuracy_4class), 0) : "–"} label="fault type correct" sub={pctCI(f?.type?.accuracy_4class)} />
            <K v={f?.latency ? fmt.n(f.latency.alert_chain_ms.total_poll_to_alert.p50, 0) : "–"} unit="ms" label="alert delay, median, full platform" sub={f?.latency ? `p95 ${fmt.n(f.latency.alert_chain_ms.total_poll_to_alert.p95, 0)} ms; 1 s target missed` : undefined} />
          </Card>
          <Card id="theft" title="Energy & theft" reads="15-minute energy from the substation, transformer and household meters"
            about="Compares the energy sent out with the energy billed to estimate how much is stolen and under which transformer, then ranks households by how suspicious their readings look."
            takeaway={<>The year's stolen energy is recovered closely. The new ranking method ranks thieves better, but at a realistic inspection budget it is no more precise than the old detector and finds half as many distinct thieves: a ranked list is a place to start inspecting, not proof.</>}>
            <K v={t?.balance ? fmt.n(t.balance.annual_mwh.year.bottom_up_primary, 1) : "–"} unit="MWh" label="theft estimated, 2024"
              sub={t?.balance ? `true figure ${fmt.n(t.balance.annual_mwh.year.true_energy_theft_h1_h4, 1)} MWh` : undefined} />
            <K v={p4 ? n3(p4.method.average_precision) : "–"} label="ranking quality (macro AP), new method" sub={p4 ? `old detector ${n3(p4.baseline.average_precision)}` : undefined} />
            <K v={p4 ? n3(p4.method.precision_at_1pct) : "–"} label="precision at a 1 % monthly budget" sub={p4 ? `old detector ${n3(p4.baseline.precision_at_1pct)}; thieves found ${p4.method.pooled.thieves_found} against ${p4.baseline.pooled.thieves_found}` : undefined} />
          </Card>
          <Card id="lv" title="LV outage location" reads={`Last Gasp pushes from ${t?.injection_summary ? fmt.int(t.injection_summary.households) : "the"} consumer meters and the utility's network records`}
            about="When a street fuse blows, the transformer meter sees nothing. The homes' meters send a last message as their supply fails; the engine names the fuse or incomer that operated and its phase."
            takeaway={<>The consumer meters name the operated device and its phase where the transformer meter cannot (0 by construction) and customer calls rarely do. Each correct answer comes with some false operations, shown beside it.</>}>
            <K v={lv?.nominal ? n3(lv.nominal.engine.primary_accuracy.p) : "–"} label="device and phase named correctly" sub={lv?.nominal ? `${lv.nominal.engine.primary_accuracy.k} of ${lv.nominal.engine.primary_accuracy.n} LV outages` : undefined} />
            <K v={lv?.nominal ? `${fmt.int(lv.nominal.predicted_ops)} / ${lv.nominal.false_incident_ops}` : "–"} label="operations reported / false" />
            <K v={lv?.nominal ? n3(lv.nominal.call_baseline.primary_accuracy.p) : "–"} label="customer calls, same measure" />
          </Card>
          <Card id="thermal" title="Transformer thermal" reads="15-minute transformer load and the outside air temperature"
            about="Calculates the hottest point inside each transformer through the year, how much insulation life that used, and a forecast of the next day's temperature."
            takeaway={<>The forecast beats “tomorrow equals today” by a small, statistically clear margin, but no transformer reaches 98 °C in the year, so it changes no operational decision, and the temperature input adds nothing.</>}>
            <K v={th?.bootstrap ? `+${th.bootstrap.rmse_persistence_minus_lstm_k.point.toFixed(3)}` : "–"} unit="K" label="forecast gain over persistence" sub={th?.models ? `on a ${fmt.n(th.models.persistence.hot_spot_pooled.all_96.rmse, 3)} K error` : undefined} />
            <K v={th?.reference ? fmt.n(th.reference.main.peak_theta_h?.value_c, 0) : "–"} unit="°C" label="highest hot-spot in 2024" sub={th?.reference?.main?.peak_theta_h?.dt ? `at ${th.reference.main.peak_theta_h.dt}` : undefined} />
          </Card>
          <Card id="pq" title="Power quality" reads="15-minute voltages on all three phases at every meter"
            about="Checks that the three phase voltages stay close to equal. Unequal voltages overheat motors, so the standard limits the unbalance to 2 % for 95 % of each week."
            takeaway={<>At the substation the worst reading of the year stays well inside the 2 % limit. Deliberately unbalanced test scenarios confirm the alarm does fire when it should.</>}>
            <K v={u?.year_2024_feeder_head ? fmt.n(u.year_2024_feeder_head.truth_vu_max_pct, 2) : "–"} unit="%" label="worst unbalance at the substation" sub="limit 2 %" />
            <K v={u ? u.n_scenarios ?? "–" : "–"} label="unbalance scenarios tested" sub="to prove the alarm works" />
          </Card>
          <Card id="platform" title="Platform week" reads="Every process of the platform, run together for one simulated week"
            about="One week of 2024 replayed at 900 times real speed through the meter servers, gateway, head-end, broker, listener, live analytics and dashboard."
            takeaway={<>Nothing was lost, rejected or dead-lettered, and every scripted fault and LV outage raised an alert. The fault alert misses its 1 s target because of the consumer meters' storm; the engine itself takes a median {w?.faults ? fmt.n(w.faults.alert_chain_ms.validated_topic_to_alert.p50, 1) : "–"} ms.</>}>
            <K v={w?.faults ? `${w.faults.alerted}/${w.faults.scenario}` : "–"} label="faults alerted" />
            <K v={w?.lv_outages ? `${w.lv_outages.scenario_outages_alerted}/${w.lv_outages.scenario}` : "–"} label="LV outages alerted" sub={w?.lv_outages ? `${w.lv_outages.extra_operations.length} false LV operations` : undefined} />
            <K v={w?.completeness ? w.completeness.dlq.messages : "–"} label="messages dead-lettered" sub={w?.completeness ? `${fmt.int(w.completeness.listener.received + w.completeness.listener_ami.received)} received` : undefined} />
          </Card>
        </div>
      </section>

      <section className="rs-two">
        <div className="rs-card rs-prose">
          <div className="rs-card-h"><b>How the numbers were produced</b></div>
          <ol className="ex-steps">
            <li>The simulation writes down the true answer for everything it injects: where each fault is, who steals, how hot each transformer runs.</li>
            <li>The data is split in two. Engine settings are chosen on the first half only, then frozen.</li>
            <li>The second half is run once. A separate scoring program, the only one allowed to read the true answers, compares them with what the engine said.</li>
            <li>Shares come with a 95 % range, because a score from 100 cases is only known to within several points.</li>
            <li>Each engine is compared with a simple alternative, so a good-looking number is not mistaken for skill.</li>
          </ol>
        </div>
        <div className="rs-card rs-prose">
          <div className="rs-card-h"><b>What to keep in mind</b></div>
          <ul className="ex-limits">
            <li>This is a simulation. It shows what the methods can do when the data is as described, not how a real Delhi feeder behaves.</li>
            <li>The feeder has one breaker at the substation. Every fault trips it, so detecting a fault is easy here; naming its type and section is the real test.</li>
            <li>The low-voltage wires to homes are not part of the electrical model. Their losses are an assumption, and outages on them are located from meter alarms and the network map.</li>
            <li>Theft follows six tampering patterns from the research literature. Real theft may look different.</li>
            <li>The map places the feeder on Delhi streets for illustration. The geometry is not a real utility network.</li>
          </ul>
        </div>
      </section>

      <section className="rs-card rs-prose">
        <div className="rs-card-h"><b>Terms used across the results</b></div>
        <dl className="rs-terms">
          {([
            ["Feeder", "One 11 kV line leaving a substation, with everything it supplies."],
            ["Substation / feeder head", "Where the feeder starts. The breaker, its relay and one meter sit here."],
            ["Distribution transformer (DT)", "Steps 11 kV down to 433 V for a neighbourhood. Each has a meter."],
            ["Zone", "One of seven sections of the feeder (A to G) that can be switched off separately."],
            ["Breaker and relay", "The relay watches the current and tells the breaker to open when it is too high for too long."],
            ["Fault", "An unintended contact: a wire to ground, or wires to each other."],
            ["Burst", "A meter's recording of an event, one value every 10 ms."],
            ["Last Gasp", "The alarm a home meter sends with its last stored energy when its supply fails."],
            ["Hot-spot", "The hottest point inside a transformer winding."],
            ["Voltage unbalance", "How far the three phase voltages are from equal, in percent."],
            ["Baseline", "The simple method each engine is compared with."],
            ["95 % range", "Where the true value plausibly lies, given how many cases were tested."],
          ] as [string, string][]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      </section>

      <a className="rs-cta" href="#/results/trigger">
        <span><b>Try it: trigger a fault</b><small>Pick a place and a fault type. The engine sees only the meter recordings; its answer is shown next to the truth, with the recordings it used.</small></span>
        {Icon.chevron}
      </a>
    </div>
  );
}

// ======================================================================== fault trigger vs engine
type Form = { bus: string; ftype: string; phases: string; rf: string; custom: string; date: string; time: string };
type Req = { bus: string; ftype: string; phases: string; rf_ohm: number | null; time: string };
type Log = { req: Req; recorded: number | null; zone: string | null; ftype: string | null; zoneOk: boolean; typeOk: boolean };
type Tab = "simulate" | "tests" | "score";

const LOG_KEY = "sg-results-log";
const LAYERS: Layers = { ht: true, lt: false, poles: false, consumers: false, switches: true };
const ph = (s: string) => s.split("").join("–");
const when = (t: string) => String(t).replace("T", " ").slice(0, 16);
const loadLog = (): Log[] => { try { return JSON.parse(sessionStorage.getItem(LOG_KEY) || "[]"); } catch { return []; } };
const saveLog = (l: Log[]) => { try { sessionStorage.setItem(LOG_KEY, JSON.stringify(l.slice(0, 50))); } catch { /* storage blocked */ } };

function TriggerLab({ mode, layout, net }: Props) {
  const opts = useApi("/api/faults/options");
  const recorded = useApi("/api/results/faults/events");
  const study = useApi("/api/results/faults");
  const [tab, setTab] = useState<Tab>("simulate");
  const [form, setForm] = useState<Form>({ bus: "692", ftype: "SLG", phases: "a", rf: "0", custom: "10", date: "2024-06-25", time: "14:05" });
  const [result, setResult] = useState<Json | null>(null);
  const [recId, setRecId] = useState<number | null>(null);
  const [runNo, setRunNo] = useState(0);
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
  const fromForm = (f: Form): Req => ({
    bus: f.bus, ftype: f.ftype, phases: f.phases,
    rf_ohm: f.rf === "arc" ? null : f.rf === "custom" ? Number(f.custom) : Number(f.rf), time: `${f.date}T${f.time}:00`,
  });

  const run = async (req: Req, rec: number | null, record = true) => {
    setBusy(true);
    setErr(null);
    try {
      const d = await send("/api/faults/simulate", req);
      setResult(d);
      setRecId(rec);
      setRunNo((n) => n + 1);
      if (record) {
        const e = d.engine;
        setLog((l) => {
          const n = [{ req, recorded: rec, zone: e.zone ?? null, ftype: e.ftype ?? null, zoneOk: !!e.zone_ok, typeOk: !!e.type_ok }, ...l];
          saveLog(n);
          return n;
        });
      }
    } catch (e) {
      setErr(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };
  const random = () => {
    const pick = <T,>(a: T[]) => a[Math.floor(Math.random() * a.length)];
    const ftype = pick<string>(o?.types ?? ["SLG", "LL", "LLG", "3PH"]);
    const f: Form = {
      ...form, bus: pick<Json>(o?.buses ?? [{ bus: "692" }]).bus, ftype, phases: pick<string>(o?.phases?.[ftype] ?? ["a"]),
      rf: arcTypes.includes(ftype) ? "arc" : pick(["0", "5", "20", "50"]),
      date: new Date(Date.UTC(2024, 0, 1 + Math.floor(Math.random() * 366))).toISOString().slice(0, 10),
      time: `${String(Math.floor(Math.random() * 24)).padStart(2, "0")}:${String(Math.floor(Math.random() * 60)).padStart(2, "0")}`,
    };
    setForm(f);
    run(fromForm(f), null);
  };
  const replay = (e: Json) => run({ bus: e.true_bus, ftype: e.true_ftype, phases: e.phases,
    rf_ohm: e.rf_model === "arc" ? null : e.rf_ohm, time: e.fault_time }, e.matched);

  // the result drawn with the operator map: engine's zone (green right / red wrong), true bus marked
  const eng: Json = result?.engine;
  const incident = useMemo(() => {
    if (!result) return null;
    const zb = new Set<string>((eng?.detected ? eng.zone_buses : []) as string[]);
    zb.delete("650");
    const feats = layout.features as Json[];
    const segs = feats.filter((f) => f.properties.kind === "segment" && zb.has(f.properties.to)).map((f) => f.properties.segment);
    const bus = feats.find((f) => f.properties.kind === "bus" && f.properties.bus === result.truth.bus);
    return { id: `lab-${runNo}`, open: true, level: "feeder", breaker: "closed", isolated: false,
      location: { center: bus?.geometry.coordinates, faulty_segments: segs, faulty_circuits: [], dts_in_zone: [] },
      off: { segments: [], dts: [], circuits: [] } };
  }, [result, eng, layout, runNo]);

  const recEvents: Json[] = recorded.data?.events ?? [];
  const recRows = recEvents.filter((e) => filter === "all" || (filter === "hit" ? e.zone_hit : !e.zone_hit));
  const s: Json = study.data;
  const zoneHits = log.filter((l) => l.zoneOk).length, typeHits = log.filter((l) => l.typeOk).length;
  const picking = !result && tab === "simulate";

  return (
    <div className={`rs-lab ${result ? "has-result" : ""}`}>
      <div className="rs-lab-map">
        <OpsMap mode={mode} basemap="map" layout={layout} net={net} layers={LAYERS} padRight={window.matchMedia("(max-width: 760px)").matches ? 0 : 420}
          areaColor="none" incident={incident} focus={runNo}
          pickMode={picking ? "bus" : null} picked={picking ? form.bus : null} onPick={(b) => set({ bus: b })}
          zoneColor={eng?.zone_ok ? "#12a150" : "#d92d20"} faultTag="TRUE FAULT" />
        {result && (
          <div className="rs-legend">
            <span><i className="lg-fault" />True fault location (simulation)</span>
            <span><i className={`lg-zone ${eng?.zone_ok ? "ok" : "bad"}`} />Engine's zone {eng?.detected ? (eng.zone_ok ? "· correct" : "· wrong") : "· not found"}</span>
          </div>
        )}
        {picking && <div className="rs-hint">{Icon.target}Click an 11 kV line or bus to place the fault</div>}
      </div>

      <aside className="ops-side rs-side" aria-label="Fault trigger">
        {result ? (
          <>
            <div className="sp-head">
              <div className="sp-head-main">
                <div className="sp-meta"><span>{recId != null ? `Test fault #${recId}` : "Simulated fault"}</span><span>·</span><span className="mono">{when(result.input.time)}</span></div>
                <h2>{result.truth.ftype} fault at bus {result.truth.bus}</h2>
                {eng.detected
                  ? (eng.zone_ok && eng.type_ok ? <span className="badge good"><span className="bdot" />Engine correct</span>
                    : eng.zone_ok ? <span className="badge warning"><span className="bdot" />Zone right, type wrong</span>
                    : <span className="badge critical"><span className="bdot" />Zone wrong</span>)
                  : <span className="badge critical"><span className="bdot" />Not detected</span>}
              </div>
            </div>
            <div className="sp-body">
              <Verdict d={result} mode={mode} />
            </div>
            <div className="sp-foot">
              <button className="btn ghost" onClick={() => setResult(null)}>{Icon.back}Back</button>
              <span style={{ flex: 1 }} />
              <button className="btn" onClick={random} disabled={busy}>{busy && <span className="spinner" />}Random fault</button>
              <button className="btn primary" onClick={() => { setResult(null); setTab("simulate"); }}>New fault</button>
            </div>
          </>
        ) : (
          <>
            <div className="sp-head">
              <div className="sp-head-main">
                <div className="sp-meta"><span className="badge neutral">Demo</span> <span className="ds v1">dataset v1 (superseded)</span></div>
                <h2>Can the engine find the fault?</h2>
                <p className="sp-sub">We simulate a fault on the feeder. The engine sees only the 14 meters' readings and must say where it is and what kind it is. This lab runs the dataset v1 engine settings on the dataset v1 year; the results of record are in Fault detection.</p>
              </div>
            </div>
            <nav className="tabs" role="tablist">
              {([["simulate", "Simulate"], ["tests", "Test faults"], ["score", "Scorecard"]] as [Tab, string][]).map(([k, l]) => (
                <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}{k === "score" && log.length > 0 && <span className="tab-n">{log.length}</span>}</button>
              ))}
            </nav>
            <div className="sp-body">
              {tab === "simulate" && <>
                <section className="sp-sec">
                  <div className="sp-sec-h"><span className="cap">Location</span></div>
                  <select className="select" value={form.bus} onChange={(e) => set({ bus: e.target.value })} aria-label="Bus">
                    {(o?.buses ?? []).map((b: Json) => <option key={b.bus} value={b.bus}>Bus {b.bus} — zone {b.zone}</option>)}
                  </select>
                  <p className="hint">{Icon.target}Or click the map.</p>
                </section>
                <section className="sp-sec">
                  <div className="sp-sec-h"><span className="cap">Fault</span></div>
                  <div className="seg">
                    {(o?.types ?? ["SLG", "LL", "LLG", "3PH"]).map((t: string) => (
                      <button key={t} aria-pressed={form.ftype === t} onClick={() => set({ ftype: t })}>{t}</button>
                    ))}
                  </div>
                  <p className="muted">{({ SLG: "One phase to earth", LL: "Two phases touching", LLG: "Two phases to earth", "3PH": "All three phases" } as Record<string, string>)[form.ftype]}</p>
                  <div className="rs-row">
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
                    {form.rf === "custom" && <label>Ω<input className="select" type="number" min={0} max={500} value={form.custom} onChange={(e) => set({ custom: e.target.value })} /></label>}
                  </div>
                </section>
                <section className="sp-sec">
                  <div className="sp-sec-h"><span className="cap">When (2024)</span></div>
                  <div className="rs-row">
                    <label>Date<input className="select" type="date" min="2024-01-01" max="2024-12-31" value={form.date} onChange={(e) => set({ date: e.target.value })} /></label>
                    <label>Time (IST)<input className="select" type="time" value={form.time} onChange={(e) => set({ time: e.target.value })} /></label>
                  </div>
                  <p className="muted">The feeder's load at that moment comes from the simulated year.</p>
                </section>
                {err && <section className="sp-sec"><div className="alert">{err}</div></section>}
              </>}

              {tab === "tests" && <>
                <section className="sp-sec">
                  <p className="muted">The 100 faults the engine was scored on. Pick one to replay it through the same simulation.</p>
                  <div className="seg">
                    <button aria-pressed={filter === "all"} onClick={() => setFilter("all")}>All {recEvents.length}</button>
                    <button aria-pressed={filter === "hit"} onClick={() => setFilter("hit")}>Found {recEvents.filter((e) => e.zone_hit).length}</button>
                    <button aria-pressed={filter === "miss"} onClick={() => setFilter("miss")}>Missed {recEvents.filter((e) => !e.zone_hit).length}</button>
                  </div>
                </section>
                <div className="list">
                  {recRows.map((e) => (
                    <button key={e.matched} className="irow" onClick={() => replay(e)} disabled={busy}>
                      <span className={`sbar ${e.zone_hit ? "good" : "critical"}`} />
                      <span className="irow-main">
                        <span className="irow-top"><span className="mono">#{e.matched}</span><span className="mono">{when(e.fault_time ?? e.onset)}</span></span>
                        <b>{e.true_ftype} at bus {e.true_bus}</b>
                        <small>Engine: zone {e.zone} {e.zone_hit ? "✓" : `✕ (true ${e.true_zone})`} · {e.ftype} {e.type_hit ? "✓" : "✕"}</small>
                      </span>
                      {Icon.chevron}
                    </button>
                  ))}
                </div>
                {err && <section className="sp-sec"><div className="alert">{err}</div></section>}
              </>}

              {tab === "score" && <>
                <div className="kpi-strip">
                  <div><b>{log.length ? `${zoneHits}/${log.length}` : "–"}</b><span>Zone right, now</span></div>
                  <div><b>{log.length ? `${typeHits}/${log.length}` : "–"}</b><span>Type right, now</span></div>
                  <div><b>{s?.zone ? fmt.pct(prop(s.zone.accuracy), 0) : "–"}</b><span>Zone, 100 tests</span></div>
                </div>
                {!log.length && <p className="empty-note">Faults you trigger or replay are counted here, next to the engine's score on the 100 test faults.</p>}
                <div className="list">
                  {log.map((l, i) => (
                    <button key={i} className="irow" onClick={() => run(l.req, l.recorded, false)} disabled={busy}>
                      <span className={`sbar ${l.zoneOk && l.typeOk ? "good" : l.zoneOk ? "warning" : "critical"}`} />
                      <span className="irow-main">
                        <span className="irow-top"><span>{l.recorded != null ? `Test #${l.recorded}` : "Simulated"}</span><span className="mono">{when(l.req.time)}</span></span>
                        <b>{l.req.ftype} at bus {l.req.bus}</b>
                        <small>Engine: zone {l.zone ?? "–"} {l.zoneOk ? "✓" : "✕"} · {l.ftype ?? "–"} {l.typeOk ? "✓" : "✕"}</small>
                      </span>
                      {Icon.chevron}
                    </button>
                  ))}
                </div>
                {log.length > 0 && <section className="sp-sec"><button className="btn ghost sm" onClick={() => { setLog([]); saveLog([]); }}>Clear scorecard</button></section>}
              </>}
            </div>
            {tab === "simulate" && (
              <div className="sp-foot">
                <button className="btn" onClick={random} disabled={busy || !o}>Random</button>
                <button className="btn danger" onClick={() => run(fromForm(form), null)} disabled={busy || !o}>
                  {busy ? <><span className="spinner inv" />Reading meters…</> : "Trigger fault"}
                </button>
              </div>
            )}
          </>
        )}
      </aside>
    </div>
  );
}

function Verdict({ d, mode }: { d: Json; mode: Ctx["mode"] }) {
  const t = d.truth, e = d.engine, inp = d.input;
  const ms = (s: number | null | undefined) => (s == null ? "–" : `${fmt.n(s * 1000, 0)} ms`);
  const Mark = ({ ok }: { ok: boolean }) => <span className={`rs-mark ${ok ? "ok" : "bad"}`}>{ok ? Icon.check : Icon.x}</span>;
  return (
    <>
      <div className="kpi-strip">
        <div><b className={e.zone_ok ? "c-ok" : "c-crit"}>{e.detected ? `Zone ${e.zone}` : "–"}</b><span>Engine's location</span></div>
        <div><b className={e.type_ok ? "c-ok" : "c-crit"}>{e.ftype ?? "–"}</b><span>Engine's type</span></div>
        <div><b>{e.clearing_ms != null ? `${fmt.n(e.clearing_ms, 0)}` : "–"}<small> ms</small></b><span>Cleared in</span></div>
      </div>
      <section className="sp-sec">
        <div className="sp-sec-h"><span className="cap">Truth vs engine</span></div>
        <table className="rs-cmp">
          <thead><tr><th /><th>Simulated</th><th>Engine</th><th /></tr></thead>
          <tbody>
            <tr><td>Location</td><td>Bus {t.bus} (zone {t.zone})</td><td>{e.detected ? <>Zone {e.zone}<small>{(e.zone_buses ?? []).join(", ")}</small></> : "–"}</td><td>{e.detected && <Mark ok={e.zone_ok} />}</td></tr>
            <tr><td>Type</td><td>{t.ftype} ({ph(t.phases)})</td><td>{e.ftype ?? "–"}</td><td>{e.detected && <Mark ok={e.type_ok} />}</td></tr>
            <tr><td>Cleared in</td><td>{t.cleared ? ms(t.t_clear_s) : "not tripped"}</td><td>{e.clearing_ms != null ? `${fmt.n(e.clearing_ms, 0)} ms` : "–"}</td><td /></tr>
          </tbody>
        </table>
        <p className="muted">The engine outputs a zone, not a point. Zone E (671, 680, 692) cannot be split: 671–692 is a switch.</p>
      </section>
      <section className="sp-sec">
        <details className="truth">
          <summary>More detail</summary>
          <dl className="dl">
            <dt>Fault resistance</dt><dd>{inp.rf_model === "arc" ? `arc, ${fmt.n(inp.rf_ohm, 2)} Ω` : `${fmt.n(inp.rf_ohm, 0)} Ω`}</dd>
            <dt>Current at the fault</dt><dd>{fmt.int(t.i_fault_a)} A</dd>
            <dt>Current at substation</dt><dd>{e.detected ? `${fmt.int(e.i_head_max_a)} A` : "–"}</dd>
            <dt>Relay</dt><dd>{t.relay_element === "earth_fault" ? "Earth-fault" : t.relay_element === "phase" ? "Phase overcurrent" : "Did not trip"}</dd>
            <dt>IDMT expects</dt><dd>{ms(e.t_expected_clear_s)}</dd>
            <dt>Lowest voltage</dt><dd>{e.detected ? `${fmt.n(e.residual_pct, 1)} % of nominal` : "–"}</dd>
            <dt>Deepest-dip baseline</dt><dd>{e.detected ? `zone ${e.baseline_zone} (bus ${e.baseline_bus})` : "–"}</dd>
            <dt>Pre-fault loads</dt><dd>{inp.prefault}</dd>
          </dl>
        </details>
      </section>
      <section className="sp-sec">
        <details className="truth">
          <summary>Voltage and current at the meters</summary>
          <div className="rs-page rs-bursts"><Bursts key={`${inp.time}-${t.bus}-${t.ftype}`} mode={mode} burst={d.burst} compact /></div>
        </details>
      </section>
    </>
  );
}
