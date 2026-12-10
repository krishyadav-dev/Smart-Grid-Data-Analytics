// Operations dashboard: the first page.  The map fills the screen; the top bar
// and every card float over it as glass, and a side sheet opens only for a
// fault, a job or the fault simulator.  Two roles:
//   Operator (control room) - sees the feeder, gets the fault, clears it remotely
//     or isolates and dispatches a crew, restores power after the crew's report.
//   Technician (field crew) - gets the job, navigates there, works through the
//     checklist, reports it fixed.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useApi, type Json } from "../api";
import type { Mode } from "../theme";
import OpsMap, { type AreaColor, type Basemap, type Layers } from "./OpsMap";
import ResultsView from "./ResultsView";
import SummaryView from "./SummaryView";
import { act, ago, nf, now2024, send, simClock, timeOf, tone, useIncidents, useLive, useReplay, type Incident, type Role } from "./opsApi";
import { LensBar, LensCard, LivePanel, ReplayBar, ReplayCalendar, ScorecardPanel, type Lens } from "./Live";
import "./ops.css";

type Props = { mode: Mode; config: Json; layout: Json; meta: Json; view: "ops" | "summary" | "results"; section: string };

const store = {
  get(k: string): string | null {
    try { return localStorage.getItem(k); } catch { return null; }
  },
  set(k: string, v: string) {
    try { localStorage.setItem(k, v); } catch { /* storage blocked */ }
  },
};

// the side panel floats over the map (bottom sheet on narrow screens): the map frames around it
const narrow = () => window.matchMedia("(max-width: 760px)").matches;

const ACTION_LABEL: Record<string, string> = {
  reclose: "Reclose breaker",
  isolate: "Isolate section",
  dispatch: "Dispatch crew",
  restore: "Restore supply",
  cancel: "Cancel incident",
};

// 16px line icons, one stroke weight
const I = (d: ReactNode, fill = false) => (
  <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden fill={fill ? "currentColor" : "none"} stroke={fill ? "none" : "currentColor"} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{d}</svg>
);
const Icon = {
  bolt: I(<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z" />, true),
  layers: I(<><path d="m12 3 9 5-9 5-9-5 9-5z" /><path d="m3 13 9 5 9-5" /></>),
  close: I(<path d="M6 6l12 12M18 6 6 18" />),
  nav: I(<path d="M3 11 21 3l-8 18-2-8-8-2z" />),
  target: I(<><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="2" /></>),
  check: I(<path d="m5 12 5 5 9-10" />),
  chevron: I(<path d="m9 6 6 6-6 6" />),
  down: I(<path d="m6 9 6 6 6-6" />),
  headset: I(<><path d="M4 14v-2a8 8 0 0 1 16 0v2" /><rect x="3" y="13" width="4" height="6" rx="1" /><rect x="17" y="13" width="4" height="6" rx="1" /></>),
  wrench: I(<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z" />),
  flask: I(<path d="M9 3h6M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3" />),
};

// ======================================================================== shell
export default function OpsApp({ mode, config, layout, meta, view, section }: Props) {
  const net = useApi("/api/ops/network");
  const grid = useApi("/api/results/grid/daily");
  const { items, error, upsert } = useIncidents();
  const [role, setRoleState] = useState<Role | null>(() => (store.get("sg-role") as Role | null));
  const setRole = (r: Role | null) => {
    setRoleState(r);
    if (r) store.set("sg-role", r);
  };
  const [basemap, setBasemap] = useState<Basemap>(() => (store.get("sg-basemap") as Basemap) || "map");
  // a clean map by default: poles and the 5,824 meter points are opt-in
  const [layers, setLayers] = useState<Layers>({ ht: true, lt: true, poles: false, consumers: false, switches: true });
  const [areaColor, setAreaColor] = useState<AreaColor>("none");
  const [layersOpen, setLayersOpen] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [simOpen, setSimOpen] = useState(false);
  const [focus, setFocus] = useState(0);
  const [provider, setProvider] = useState("");
  const [pick, setPick] = useState<{ mode: "bus" | "dt"; cb: (id: string) => void } | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [lens, setLensState] = useState<Lens>(() => (store.get("sg-lens") as Lens) || "network");
  const setLens = (l: Lens) => { setLensState(l); store.set("sg-lens", l); };
  const [when, setWhen] = useState(now2024);
  const [theftMonth, setTheftMonth] = useState<string | null>(null);
  const [scoreOpen, setScoreOpen] = useState(false);
  const { state: rp, control: replayControl } = useReplay();
  const replayOn = !!rp && rp.status !== "idle";
  const liveSt = useLive();
  const [liveOpen, setLiveOpen] = useState(false);
  // the moment the condition views show: the replay clock while it runs, else the chosen date and time
  const moment = replayOn && rp.sim_time
    ? { date: rp.sim_time.slice(0, 10), time: `${rp.sim_time.slice(11, 13)}:${String(Math.floor(Number(rp.sim_time.slice(14, 16)) / 15) * 15).padStart(2, "0")}` }
    : when;
  const condDate = lens === "theft" && theftMonth ? `${theftMonth}-15` : moment.date;
  const cond = useApi(net.data && lens !== "network" ? `/api/ops/conditions?date=${condDate}&time=${moment.time}` : null);

  useEffect(() => { store.set("sg-basemap", basemap); }, [basemap]);
  useEffect(() => { setFocus((f) => f + 1); }, [role]);            // re-frame the map for the new role
  useEffect(() => {
    document.title = view === "results" ? "Results · Grid Operations" : view === "summary" ? "Day summary · Grid Operations" : role === "technician" ? "Field jobs · Grid Operations" : "Grid Operations";
  }, [role, view]);

  // peak loading per DT on today's calendar day of the simulated year
  const loading = useMemo(() => {
    const g = grid.data;
    if (!g?.available) return undefined;
    const now = new Date();
    const key = `2024-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const i = Math.max(0, (g.days as string[]).indexOf(key));
    const out: Record<string, number | null> = {};
    for (const [id, v] of Object.entries(g.dt_load_pct_max as Record<string, (number | null)[]>)) out[id] = v[i];
    return out;
  }, [grid.data]);

  const open = items.filter((i) => i.open);
  const jobs = items.filter((i) => i.crew && (i.open || i.status === "fixed"));
  const current: Incident | null = items.find((i) => i.id === selected) ?? null;
  const mapIncident = current ?? (role === "operator" ? open[0] ?? null : null);
  const panelOpen = !!current || simOpen || scoreOpen || liveOpen;

  const select = (id: string | null) => {
    setSelected(id);
    if (id) { setSimOpen(false); setScoreOpen(false); setLiveOpen(false); }
    setFocus((f) => f + 1);
  };
  const startSim = () => { setSelected(null); setLayersOpen(false); setScoreOpen(false); setLiveOpen(false); setSimOpen(true); };
  const openLive = () => { setSelected(null); setSimOpen(false); setScoreOpen(false); setLayersOpen(false); setLiveOpen(true); };
  const startReplay = async (date?: string) => {
    setSelected(null); setSimOpen(false); setScoreOpen(false); setLayersOpen(false);
    await replayControl("start", undefined, date);
    setFocus((f) => f + 1);
  };
  const openScore = () => { setSelected(null); setSimOpen(false); setLiveOpen(false); setScoreOpen(true); };
  const setPickMode = (m: "bus" | "dt" | null, cb?: (id: string) => void) => {
    setPick(m ? { mode: m, cb: cb! } : null);
    if (!m) setPicked(null);
  };

  if (net.error) return <div className="ops-fatal">The operations API is not reachable ({net.error}). Start it with <code>python -m src.dashboard</code>.</div>;

  if (view !== "ops") {
    return (
      <div className="ops role-none">
        <TopBar
          view={view} role={role} setRole={setRole} open={open} totals={net.data?.totals}
          onLayers={() => {}} layersOpen={false} onSelect={() => {}} error={error} onSimulate={() => {}} simOpen={false}
          onReplay={() => {}} replayOn={false}
        />
        {view === "summary" ? <SummaryView /> : net.data ? <ResultsView mode={mode} config={config} layout={layout} meta={meta} net={net.data} section={section} />
          : <div className="ops-loading"><span className="spinner" /> Loading…</div>}
      </div>
    );
  }

  return (
    <div className={`ops role-${role ?? "none"} ${panelOpen ? "has-panel" : ""} ${replayOn ? "has-replay" : ""}`}>
      <div className="ops-mapwrap">
        {net.data ? (
          <OpsMap
            mode={mode} basemap={basemap} layout={layout} net={net.data}
            layers={layers} areaColor={areaColor} loading={loading} incident={mapIncident} focus={focus}
            lens={lens} cond={lens !== "network" ? cond.data ?? null : null}
            pickMode={pick?.mode ?? null} picked={picked} padRight={panelOpen && !narrow() ? 420 : 0}
            onPick={(id) => { pick?.cb(id); setPicked(id); }}
            onReady={setProvider}
          />
        ) : <div className="ops-loading"><span className="spinner" /> Loading network…</div>}
      </div>

      {net.data && (
        <>
          <TopBar
            view="ops" role={role} setRole={setRole} open={open} totals={net.data.totals}
            onLayers={() => setLayersOpen((v) => !v)} layersOpen={layersOpen} onSelect={select}
            error={error} onSimulate={startSim} simOpen={simOpen} onReplay={startReplay} replayOn={replayOn}
            replayDays={rp?.days} replayDate={rp?.date} live={liveSt} onLive={openLive}
          />
          {layersOpen && (
            <LayersPanel
              basemap={basemap} setBasemap={setBasemap} layers={layers} setLayers={setLayers}
              areaColor={areaColor} setAreaColor={setAreaColor} hasLoading={!!loading}
              provider={provider} onClose={() => setLayersOpen(false)}
            />
          )}

          {role && <LensBar lens={lens} setLens={setLens} />}
          {role && lens !== "network" && (
            <LensCard
              lens={lens} cond={cond.data ?? null} loading={cond.loading} net={net.data} incidentsOpen={open}
              when={moment} setWhen={replayOn ? undefined : setWhen} fromReplay={replayOn}
              month={theftMonth} setMonth={setTheftMonth}
            />
          )}
          {role && replayOn && rp && (
            <ReplayBar st={rp} control={replayControl} canControl={role === "operator"} onScore={openScore} />
          )}
          {scoreOpen && <ScorecardPanel onClose={() => setScoreOpen(false)} />}
          {liveOpen && <LivePanel st={liveSt} onClose={() => setLiveOpen(false)} />}

          {role === "operator" && (
            <>
              {!panelOpen && lens === "network" && open.length > 1 && <IncidentList title="Active incidents" items={open} onSelect={select} />}
              {!(lens === "network" && open.length > 1) && (
                <div className="ops-feeder" aria-label="Feeder">
                  <span><b>{net.data.totals.dts}</b> transformers</span><i /><span><b>{nf(net.data.totals.consumers)}</b> consumers</span><i /><span><b>{net.data.totals.ht_km}</b> km of 11 kV line</span>
                </div>
              )}
              {simOpen && (
                <SimulatePanel
                  net={net.data} setPick={setPickMode}
                  onClose={() => { setSimOpen(false); setPickMode(null); }}
                  onDone={(inc) => { upsert(inc); setSimOpen(false); setPickMode(null); select(inc.id); }}
                />
              )}
              {current && <IncidentPanel inc={current} net={net.data} onClose={() => select(null)} upsert={upsert} />}
              <Notifier items={items} currentId={current?.id ?? null} onOpen={select} />
            </>
          )}
          {role === "technician" && (
            current && current.crew
              ? <JobPanel job={current} onClose={() => select(null)} upsert={upsert} />
              : <JobList jobs={jobs} onSelect={select} />
          )}
          {!role && <RoleGate onPick={setRole} />}
        </>
      )}
    </div>
  );
}

// ======================================================================== top bar
function TopBar(p: {
  view: "ops" | "summary" | "results"; role: Role | null; setRole: (r: Role | null) => void;
  open: Incident[]; totals: Json; onLayers: () => void; layersOpen: boolean; onSelect: (id: string) => void;
  error: string | null; onSimulate: () => void; simOpen: boolean; onReplay: (date?: string) => void; replayOn: boolean;
  replayDays?: Json[]; replayDate?: string | null; live?: Json | null; onLive?: () => void;
}) {
  const [menu, setMenu] = useState(false);
  const [demo, setDemo] = useState(false);
  const days: Json[] = p.replayDays ?? [];
  const [day, setDay] = useState<string | null>(null);
  const chosen = day ?? p.replayDate ?? days[0]?.date ?? null;
  const chosenDay = days.find((d) => d.date === chosen);
  const dayLabel = (d: Json) => `${new Date(`${d.date}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" })} · ${d.faults} fault${d.faults === 1 ? "" : "s"}, ${d.lv} LT outage${d.lv === 1 ? "" : "s"}`;
  const n = p.open.length;
  const critical = p.open.some((i) => tone(i) === "critical");
  const state = n ? (critical ? "critical" : "warning") : "good";
  return (
    <header className="ops-top">
      <div className="tb-left">
        <span className="tb-mark">{Icon.bolt}</span>
        <span className="tb-name">Grid Operations</span>
      </div>
      <nav className="tb-views" aria-label="Views">
        <a href="#/" aria-current={p.view === "ops" ? "page" : undefined}>Operations</a>
        <a href="#/summary" aria-current={p.view === "summary" ? "page" : undefined}>Day summary</a>
        <a href="#/results/overview" aria-current={p.view === "results" ? "page" : undefined}>Results</a>
      </nav>
      {p.view === "ops" && (
        <button className={`tb-status ${state}`} onClick={() => n && p.onSelect(p.open[0].id)} disabled={!n}>
          <span className="sdot" />
          {n ? `${n} active incident${n > 1 ? "s" : ""}` : "System normal"}
        </button>
      )}
      {p.view === "ops" && p.live?.running && (
        <button className="tb-live" onClick={p.onLive} title="The pipeline is running: meters, gateway, broker, validation, engines">
          <span className="sdot" />Live{p.live.sim_time && <span className="mono hide-sm">{simClock(p.live.sim_time, false)}</span>}
        </button>
      )}
      <div className="tb-right">
        {p.view === "ops" && p.error && <span className="tb-offline">Reconnecting…</span>}
        {p.view === "ops" && p.role === "operator" && (
          <div className="tb-demo-wrap">
            <button className={`tb-btn ${p.simOpen || demo ? "on" : ""}`} onClick={() => setDemo((v) => !v)} aria-expanded={demo} aria-haspopup="menu" title="Demo">
              {Icon.flask}<span className="hide-sm">Demo</span>{Icon.down}
            </button>
            {demo && (
              <div className="tb-demo-menu" role="menu">
                <div className="tb-demo-replay">
                  <b>Replay a recorded day</b>
                  <small>Pick a day of 2024. The faults and outages the system found are played back on the map.</small>
                  <ReplayCalendar days={days} value={chosen} onChange={setDay} />
                  {chosenDay && (
                    <p className="cal-sel"><b>{dayLabel(chosenDay)}</b>
                      {chosenDay.kind === "live" ? "Recorded from the full pipeline: meters, gateway, MQTT, validation, engines." : "From the fault engine's batch run on the 2024 test faults. Not a live recording; 11 kV faults only."}</p>
                  )}
                  <button className="btn primary" disabled={!chosen} onClick={() => { setDemo(false); p.onReplay(chosen ?? undefined); }}>
                    {p.replayOn && chosen === p.replayDate ? "Restart this day" : "Start replay"}
                  </button>
                </div>
                <div className="tb-menu-sep" />
                <button role="menuitem" onClick={() => { setDemo(false); p.onSimulate(); }}>
                  <b>Simulate a fault</b><small>Choose a cause, a place and a time</small>
                </button>
                <button role="menuitem" onClick={() => { setDemo(false); p.onLive?.(); }}>
                  <b>Live pipeline</b><small>{p.live?.running ? "Running now: see what each stage has counted" : "Not running: how to start the meters, broker and engines"}</small>
                </button>
              </div>
            )}
          </div>
        )}
        {p.view === "ops" && <button className={`tb-icon ${p.layersOpen ? "on" : ""}`} onClick={p.onLayers} aria-label="Map layers" title="Map layers">{Icon.layers}</button>}
        {p.role && (
          <div className="tb-user-wrap">
            <button className={`tb-user avatar ${p.role}`} onClick={() => setMenu((v) => !v)} aria-expanded={menu} aria-haspopup="menu"
              aria-label={`Account: ${p.role}`} title={p.role === "operator" ? "Operator" : "Technician"}>
              {p.role === "operator" ? "O" : "T"}
            </button>
            {menu && (
              <div className="tb-menu" role="menu" onMouseLeave={() => setMenu(false)}>
                <div className="tb-menu-h">Signed in as<b>{p.role === "operator" ? "Operator · Control room" : "Technician · Field crew"}</b></div>
                <button role="menuitem" onClick={() => { p.setRole(p.role === "operator" ? "technician" : "operator"); setMenu(false); }}>
                  Switch to {p.role === "operator" ? "Technician" : "Operator"}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </header>
  );
}

// ======================================================================== role gate
function RoleGate({ onPick }: { onPick: (r: Role) => void }) {
  return (
    <div className="ops-gate">
      <div className="gate">
        <div className="gate-brand"><span className="tb-mark">{Icon.bolt}</span>Grid Operations</div>
        <h1>Choose your workspace</h1>
        <p>You can switch later from the account menu.</p>
        <button className="gate-opt" onClick={() => onPick("operator")}>
          <span className="gate-ic">{Icon.headset}</span>
          <span><b>Operator</b><small>Control room. Monitor the network, clear faults, dispatch crews, restore supply.</small></span>
          {Icon.chevron}
        </button>
        <button className="gate-opt" onClick={() => onPick("technician")}>
          <span className="gate-ic">{Icon.wrench}</span>
          <span><b>Technician</b><small>Field crew. Receive jobs, find the fault on the map, report repairs.</small></span>
          {Icon.chevron}
        </button>
      </div>
    </div>
  );
}

// ======================================================================== layers popover
function LayersPanel(p: {
  basemap: Basemap; setBasemap: (b: Basemap) => void; layers: Layers; setLayers: (l: Layers) => void;
  areaColor: AreaColor; setAreaColor: (a: AreaColor) => void; hasLoading: boolean; provider: string; onClose: () => void;
}) {
  const T = (k: keyof Layers, label: string, sw: ReactNode) => (
    <label className="ly-row">
      <span className="ly-sw">{sw}</span>
      <span className="ly-label">{label}</span>
      <input type="checkbox" className="toggle" checked={p.layers[k]} onChange={(e) => p.setLayers({ ...p.layers, [k]: e.target.checked })} />
    </label>
  );
  return (
    <aside className="ops-pop-panel" aria-label="Map layers">
      <div className="pp-h"><b>Map layers</b><button className="x" onClick={p.onClose} aria-label="Close">{Icon.close}</button></div>
      <div className="pp-sec">
        <div className="cap">Base map</div>
        <div className="seg">
          {(["map", "streets", "satellite"] as Basemap[]).map((b) => (
            <button key={b} aria-pressed={p.basemap === b} onClick={() => p.setBasemap(b)}>{b === "map" ? "Minimal" : b === "streets" ? "Streets" : "Satellite"}</button>
          ))}
        </div>
      </div>
      <div className="pp-sec">
        <div className="cap">Network</div>
        {T("ht", "11 kV lines", <i className="sw-line ht" />)}
        {T("lt", "LT circuits and pillars", <i className="sw-line lt" />)}
        {T("switches", "Breaker and sectionalisers", <i className="sw-sq" />)}
        {T("poles", "Poles", <i className="sw-dot pole" />)}
        {T("consumers", "Consumer meters", <i className="sw-dot meter" />)}
      </div>
      <div className="pp-sec">
        <div className="cap">Area shading</div>
        {([
          ["none", "None"],
          ["consumers", "Consumers per transformer"],
          ["loading", "Transformer loading (today)"],
          ["zones", "Protection zones"],
        ] as [AreaColor, string][]).map(([k, l]) => (
          <label key={k} className={`ly-row ${k === "loading" && !p.hasLoading ? "disabled" : ""}`}>
            <input type="radio" className="radio" name="area" checked={p.areaColor === k} disabled={k === "loading" && !p.hasLoading} onChange={() => p.setAreaColor(k)} />
            <span className="ly-label">{l}</span>
          </label>
        ))}
        {p.areaColor === "loading" && <div className="ramp"><span style={{ background: "#12a150" }} />&lt;60<span style={{ background: "#e0a100" }} />60<span style={{ background: "#e46a2e" }} />80<span style={{ background: "#d92d20" }} />100 %</div>}
        {p.areaColor === "consumers" && <div className="ramp"><span style={{ background: "#cde2fb" }} />fewer<span style={{ background: "#184f95" }} />more</div>}
      </div>
      <div className="pp-sec">
        <div className="cap">Legend</div>
        <div className="legend">
          <span><i className="sw-line fault" />Faulted section</span>
          <span><i className="sw-line off" />De-energised</span>
          <span><i className="lg-dt" />Transformer</span>
          <span><i className="lg-sub" />Substation</span>
          <span><i className="sw-dot pillar" />Feeder pillar</span>
          <span><i className="sw-sq" />Switch closed</span>
          <span><i className="sw-sq open" />Switch open</span>
        </div>
      </div>
      <div className="pp-foot">
        Map data © OpenStreetMap contributors (OpenFreeMap tiles) · network geometry is illustrative
      </div>
    </aside>
  );
}

// ======================================================================== left cards (operator)
function IncidentList({ title, items, onSelect }: { title: string; items: Incident[]; onSelect: (id: string) => void }) {
  return (
    <section className="ops-card">
      <div className="oc-h"><b>{title}</b><span className="count">{items.length}</span></div>
      <div className="list">{items.map((i) => <IncidentRow key={i.id} inc={i} onClick={() => onSelect(i.id)} />)}</div>
    </section>
  );
}

function IncidentRow({ inc, onClick, sub }: { inc: Incident; onClick: () => void; sub?: string }) {
  return (
    <button className="irow" onClick={onClick}>
      <span className={`sbar ${tone(inc)}`} />
      <span className="irow-main">
        <span className="irow-top"><span className="mono">INC-{inc.number}</span><span>{ago(inc.created_at)}</span></span>
        <b>{inc.title}</b>
        <small>{sub ?? inc.status_label}</small>
      </span>
      {Icon.chevron}
    </button>
  );
}

function Notifier({ items, currentId, onOpen }: { items: Incident[]; currentId: string | null; onOpen: (id: string) => void }) {
  const seen = useRef<Set<string> | null>(null);
  const [toast, setToast] = useState<Incident | null>(null);
  useEffect(() => {
    const keys = new Set(items.map((i) => `${i.id}:${i.status}`));
    if (seen.current) {
      const fresh = items.find((i) => !seen.current!.has(`${i.id}:${i.status}`) && ["fixed", "tripped", "outage", "alarm"].includes(i.status) && i.id !== currentId);
      if (fresh) setToast(fresh);
    }
    seen.current = keys;
  }, [items, currentId]);
  useEffect(() => {                                        // opened elsewhere: nothing to announce
    if (toast && toast.id === currentId) setToast(null);
  }, [toast, currentId]);
  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 12000);
    return () => window.clearTimeout(t);
  }, [toast]);
  if (!toast) return null;
  return (
    <div className="toast" role="status">
      <span className={`sbar ${tone(toast)}`} />
      <div><b>{toast.status === "fixed" ? "Crew reported a repair" : "New incident"}</b><span>{toast.title}</span></div>
      <button className="btn sm" onClick={() => { onOpen(toast.id); setToast(null); }}>View</button>
      <button className="x" onClick={() => setToast(null)} aria-label="Dismiss">{Icon.close}</button>
    </div>
  );
}

// ======================================================================== side panel frame
function Panel({ children, onClose, head, foot, label, tabs }: { children: ReactNode; onClose: () => void; head: ReactNode; foot?: ReactNode; label: string; tabs?: ReactNode }) {
  return (
    <aside className="ops-side" aria-label={label}>
      <div className="sp-head">
        <div className="sp-head-main">{head}</div>
        <button className="x" onClick={onClose} aria-label="Close">{Icon.close}</button>
      </div>
      {tabs}
      <div className="sp-body">{children}</div>
      {foot && <div className="sp-foot">{foot}</div>}
    </aside>
  );
}

const Sec = ({ title, aside, children, className = "" }: { title?: string; aside?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`sp-sec ${className}`}>
    {title && <div className="sp-sec-h"><span className="cap">{title}</span>{aside}</div>}
    {children}
  </section>
);

// ---------------------------------------------------------------- simulate
function SimulatePanel(p: { net: Json; setPick: (m: "bus" | "dt" | null, cb?: (id: string) => void) => void; onClose: () => void; onDone: (i: Incident) => void }) {
  const causes: Json[] = p.net.causes;
  const [network, setNetwork] = useState<"HT 11 kV" | "LT 433 V">("HT 11 kV");
  const [cause, setCause] = useState<string>("tree");
  const [where, setWhere] = useState<string>("");
  const [at, setAt] = useState(now2024);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const c = causes.find((x) => x.id === cause)!;
  const lt = network === "LT 433 V";

  useEffect(() => {
    setWhere("");
    setCause(causes.find((x) => x.network === network)!.id);
    p.setPick(lt ? "dt" : "bus", (id) => setWhere(id));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [network]);

  const go = async () => {
    setBusy(true);
    setErr(null);
    try {
      const body: Json = { cause, time: `${at.date}T${at.time}:00` };
      if (where) {
        if (lt) {
          body.bus = (p.net.dts as Json[]).find((d) => d.load_id === where)?.bus;
          if (c.level === "dt") body.device = where;
          else {
            const devs = (p.net.lv_devices as Json[]).filter((d) => d.load_id === where && d.kind === c.level && d.consumers > 0);
            if (devs.length) body.device = devs[Math.floor(Math.random() * devs.length)].id;
          }
        } else body.bus = where;
      }
      p.onDone(await send("/api/ops/incidents", body));
    } catch (e) {
      setErr(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      label="Simulate a fault" onClose={p.onClose}
      head={<><div className="sp-meta"><span className="badge neutral">Demo</span></div><h2>Simulate a fault</h2><p className="sp-sub">The meters see it and the system responds as it would to a real fault.</p></>}
      foot={<>
        <button className="btn" onClick={p.onClose}>Cancel</button>
        <button className="btn danger" onClick={go} disabled={busy}>{busy ? <><span className="spinner inv" />Reading meters…</> : "Trigger fault"}</button>
      </>}
    >
      <Sec title="Network">
        <div className="seg">
          <button aria-pressed={!lt} onClick={() => setNetwork("HT 11 kV")}>11 kV line</button>
          <button aria-pressed={lt} onClick={() => setNetwork("LT 433 V")}>LT network (433 V)</button>
        </div>
      </Sec>
      <Sec title="Cause">
        <div className="radio-list">
          {causes.filter((x) => x.network === network).map((x) => (
            <label key={x.id} className={`rl-row ${cause === x.id ? "on" : ""}`}>
              <input type="radio" className="radio" name="cause" checked={cause === x.id} onChange={() => setCause(x.id)} />
              <span><b>{x.label}</b><small>{x.level === "feeder" ? (x.temporary_hint ? "Temporary · a reclose usually holds" : "Permanent · needs repair") : x.level === "dt" ? "Transformer out · HT crew" : "Fuse operates · local team"}</small></span>
            </label>
          ))}
        </div>
      </Sec>
      <Sec title="Location">
        <select className="select" value={where} onChange={(e) => setWhere(e.target.value)} aria-label="Location">
          <option value="">Random location</option>
          {lt
            ? (p.net.dts as Json[]).map((d) => <option key={d.load_id} value={d.load_id}>{d.name} — {d.consumers} consumers</option>)
            : (p.net.buses as Json[]).map((b) => <option key={b.bus} value={b.bus}>Bus {b.bus} — zone {b.zone}</option>)}
        </select>
        <p className="hint">{Icon.target}{lt ? "Or click a transformer on the map." : "Or click an 11 kV line on the map."}</p>
      </Sec>
      <Sec title="When">
        <div className="when-row">
          <input className="select" type="date" min="2024-01-01" max="2024-12-31" value={at.date} onChange={(e) => e.target.value && setAt({ ...at, date: e.target.value })} aria-label="Date" />
          <input className="select" type="time" value={at.time} onChange={(e) => e.target.value && setAt({ ...at, time: e.target.value })} aria-label="Time" />
          <button className="btn sm ghost" onClick={() => setAt(now2024())}>Now</button>
        </div>
        <p className="hint">{lt ? "LT outages are located from the meters at this time." : "The network's load at this time of the simulated year sets the fault current."}</p>
      </Sec>
      {err && <div className="alert">{err}</div>}
    </Panel>
  );
}

// ---------------------------------------------------------------- incident (operator)
function IncidentPanel({ inc, net, onClose, upsert }: { inc: Incident; net: Json; onClose: () => void; upsert: (i: Incident) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [team, setTeam] = useState<string>(inc.dispatch.team);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [tab, setTab] = useState<"overview" | "log" | "checklist" | "guidance">("overview");
  useEffect(() => { setTeam(inc.dispatch.team); setErr(null); setConfirm(null); }, [inc.id, inc.dispatch.team]);
  useEffect(() => { setTab("overview"); }, [inc.id]);

  const run = async (action: string) => {
    if ((action === "cancel" || action === "reclose") && confirm !== action) { setConfirm(action); return; }
    setConfirm(null);
    setBusy(action);
    setErr(null);
    try { upsert(await act(inc.id, action, "operator", action === "dispatch" ? { team } : {})); }
    catch (e) { setErr(String((e as Error).message || e)); }
    finally { setBusy(null); }
  };
  const ops = (inc.actions as string[]).filter((a) => ["reclose", "isolate", "dispatch", "restore"].includes(a));
  const primary = inc.next?.action && ops.includes(inc.next.action) ? inc.next.action : null;
  const secondary = ops.filter((a) => a !== primary);
  const t = tone(inc);
  const isHT = inc.level === "feeder";
  const rules: Json[] = net.dispatch_rules;
  const ruleOn = inc.open ? (inc.status === "tripped" && (inc.actions as string[]).includes("reclose") ? "remote" : inc.dispatch.team) : null;
  const showTeam = primary === "dispatch";

  const label = (a: string) => confirm === a ? (a === "reclose" ? "Confirm reclose" : "Confirm cancel")
    : a === "dispatch" ? `Dispatch ${team === "main" ? "main line crew" : "local team"}` : ACTION_LABEL[a];
  const Btn = ({ a, kind = "" }: { a: string; kind?: string }) => (
    <button className={`btn ${kind} ${confirm === a ? "warn" : ""}`} onClick={() => run(a)} disabled={!!busy}>
      {busy === a && <span className={`spinner ${kind === "primary" ? "inv" : ""}`} />}{label(a)}
    </button>
  );

  const TABS: [typeof tab, string][] = [["overview", "Overview"], ["log", "Log"], ["checklist", "Checklist"], ["guidance", "Guidance"]];
  return (
    <Panel
      label="Incident" onClose={onClose}
      head={<>
        <div className="sp-meta"><span className="mono">INC-{inc.number}</span><span>·</span><span>{inc.network}</span><span>·</span>
          <span>{inc.source === "replay" ? simClock(inc.sim_time) : timeOf(inc.created_at)}</span>
          {inc.source === "replay" && <><span>·</span><span className="auto-tag">Detected automatically</span></>}
          {inc.source === "live" && <><span>·</span><span className="auto-tag live"><span className="sdot" />Detected live</span></>}</div>
        <h2>{inc.title}</h2>
        <span className={`badge ${t}`}><span className="bdot" />{inc.status_label}</span>
      </>}
      tabs={<nav className="tabs" role="tablist">{TABS.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}{k === "log" && <span className="tab-n">{(inc.evidence?.steps?.length ?? 0) + inc.timeline.length}</span>}</button>
      ))}</nav>}
    >
      {tab === "overview" && <>
      <div className="kpi-strip">
        <div><b className={inc.off.consumers ? "c-crit" : ""}>{nf(inc.off.consumers)}</b><span>Consumers off</span></div>
        <div><b>{isHT ? inc.off.dts.length : inc.off.circuits.length}</b><span>{isHT ? "Transformers off" : "Circuits off"}</span></div>
        <div><b className={inc.breaker === "open" ? "c-crit" : ""}>{inc.breaker === "open" ? "Open" : "Closed"}</b><span>Breaker CB-1</span></div>
      </div>

      <Sec title="Recommended action">
        <div className={`rec-box ${inc.open ? "" : "done"}`}>
          <b>{inc.next.title}</b>
          {inc.next.why && <p>{inc.next.why}</p>}
          {showTeam && (
            <div className="team" role="radiogroup" aria-label="Crew">
              {(["local", "main"] as const).map((k) => (
                <label key={k} className={`team-row ${team === k ? "on" : ""}`}>
                  <input type="radio" className="radio" name="team" checked={team === k} onChange={() => setTeam(k)} />
                  <span><b>{net.teams[k].name}</b><small>{net.teams[k].base} · ETA {net.teams[k].eta_min} min</small></span>
                  {k === inc.dispatch.team && <span className="badge info">Recommended</span>}
                </label>
              ))}
            </div>
          )}
          {(primary || secondary.length > 0) && (
            <div className="actions">
              {primary && <Btn a={primary} kind="primary" />}
              {secondary.map((a) => <Btn key={a} a={a} />)}
            </div>
          )}
          {err && <div className="alert">{err}</div>}
        </div>
      </Sec>

      <Sec title="Location" aside={<button className="lc-more" onClick={() => setTab("log")}>How we know</button>}>
        <p className="strong">{inc.location.label}</p>
        {isHT && inc.ftype && (
          <dl className="dl">
            <dt>Fault type</dt><dd>{inc.ftype_plain} ({inc.ftype})</dd>
            {inc.clearing_ms != null && <><dt>Cleared in</dt><dd>{(inc.clearing_ms / 1000).toFixed(2)} s</dd></>}
            {inc.i_fault_a != null && <><dt>Current at substation</dt><dd>{nf(inc.i_fault_a)} A</dd></>}
          </dl>
        )}
        {!isHT && <p className="muted">Located from smart-meter power-fail alarms and the utility GIS. The 11 kV feeder is healthy.</p>}
        {inc.caveat && <p className="caveat">{inc.caveat}</p>}
      </Sec>

      {inc.crew && <CrewSection inc={inc} />}
      </>}

      {tab === "guidance" && <>
      <Sec title="When to send a team">
        <div className="rules">
          {rules.map((r) => (
            <div key={r.id} className={`rule ${r.id === ruleOn ? "on" : ""}`}>
              <div className="rule-h"><b>{r.title}</b>{r.id === ruleOn && <span className="badge info">Applies</span>}</div>
              <p>{r.when}</p>
            </div>
          ))}
        </div>
      </Sec>

      {isHT && (
        <Sec title="Clearing a fault from the dashboard">
          <ol className="steps">{(net.remote_clear_steps as string[]).map((s, i) => <li key={i}>{s}</li>)}</ol>
        </Sec>
      )}
      </>}

      {tab === "checklist" && <Checklist inc={inc} />}

      {tab === "log" && <>
      <EvidenceLog inc={inc} />
      <Sec title="Actions taken">
        <ol className="activity">
          {[...inc.timeline].reverse().map((e: Json, i: number) => (
            <li key={i}><div className="act-h"><b className={`who ${e.who.toLowerCase()}`}>{e.who}</b><span className="mono">{e.sim_at ? simClock(e.sim_at, false) : timeOf(e.at)}</span></div><p>{e.text}</p></li>
          ))}
        </ol>
      </Sec>

      <Sec>
        <details className="truth">
          <summary>{inc.source !== "simulation" ? "Source" : "Simulation details"}</summary>
          {inc.source !== "simulation" ? (
            <dl className="dl">
              <dt>Source</dt><dd>{inc.source === "live" ? "Live pipeline (running now)" : "Recorded run"}</dd>
              <dt>Alerts</dt><dd className="mono">{(inc.alert_ids as string[]).join(", ")}</dd>
              <dt>Engine time</dt><dd className="mono">{String(inc.sim_time).slice(0, 19).replace("T", " ")}</dd>
            </dl>
          ) : (
          <dl className="dl">
            <dt>Cause</dt><dd>{inc.sim.cause_label}</dd>
            <dt>Nature</dt><dd>{inc.sim.temporary ? "Temporary" : "Permanent"}</dd>
            {inc.sim.true_bus && <><dt>True location</dt><dd>Bus {inc.sim.true_bus}, zone {inc.sim.true_zone}</dd></>}
            {inc.sim.true_device && <><dt>True device</dt><dd className="mono">{inc.sim.true_device}</dd></>}
            {inc.sim.zone_ok != null && <><dt>Engine zone</dt><dd>{inc.sim.zone_ok ? "Correct" : "Wrong"}</dd></>}
            <dt>Sim. time (2024)</dt><dd className="mono">{String(inc.sim.time).replace("T", " ")}</dd>
          </dl>
          )}
        </details>
        {inc.open && (inc.actions as string[]).includes("cancel") && (
          <button className={`btn ghost sm cancel ${confirm === "cancel" ? "warn" : ""}`} onClick={() => run("cancel")} disabled={!!busy}>{label("cancel")}</button>
        )}
      </Sec>
      </>}
    </Panel>
  );
}

// How the system reached its conclusion: the engines' own steps and the meter
// measurements behind them (backend: ops.py _evidence_*; never the simulation truth).
const PH = ["A", "B", "C"];
function EvidenceLog({ inc }: { inc: Incident }) {
  const ev: Json | null = inc.evidence ?? null;
  const steps: Json[] = ev?.steps ?? [];
  const meters: Json[] = ev?.meters ?? [];
  const dts = meters.filter((m) => m.role === "dt");
  const head = meters.find((m) => m.role === "feeder_head");
  const max = Math.max(1, ...dts.map((m) => m.dip_pp as number));
  const dtName = (id: string) => { const [, bus, k] = id.split("_"); return `DT ${bus}-${k}`; };
  return (
    <>
      <Sec title="How the system reached this" aside={steps.length ? <span className="mono muted">{steps.length} steps</span> : undefined}>
        {!steps.length && <p className="muted">No evidence log is stored for this incident. It was opened before the log was added; new incidents carry one.</p>}
        <ol className="ev">
          {steps.map((s, i) => (
            <li key={i}>
              <div className="ev-h"><span className={`ev-src ${String(s.src).toLowerCase().replace(/[^a-z]+/g, "-")}`}>{s.src}</span>{s.at && <span className="mono">{s.at}</span>}</div>
              <b>{s.title}</b>
              <p>{s.text}</p>
              {s.facts?.length > 0 && (
                <dl className="ev-facts">{(s.facts as [string, unknown][]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{String(v ?? "–")}</dd></div>)}</dl>
              )}
            </li>
          ))}
        </ol>
        {ev?.note && <p className="lc-note">{ev.note}</p>}
      </Sec>
      {meters.length > 0 && (
        <Sec title="What each meter measured" aside={<span className="muted">{meters.length} meters</span>}>
          {head && (
            <div className="ev-head">
              <b>Feeder-head meter</b><span className="muted">peak current per phase, and how many times the pre-fault level</span>
              <div className="ev-ph">
                {PH.map((ph, j) => {
                  const hot = String(head.oc_phases).includes(ph.toLowerCase());
                  return <div key={ph} className={hot ? "hot" : ""}><span>Phase {ph}</span><b>{nf(Math.round(head.i_fault_max_a[j] ?? 0))} A</b><small>{head.rho[j] != null ? `${Number(head.rho[j]).toFixed(1)}×` : "–"}</small></div>;
                })}
              </div>
            </div>
          )}
          {dts.length > 0 && (
            <table className="ev-table">
              <thead><tr><th>Transformer meter</th><th>Voltage dip</th><th className="num">Lowest</th><th className="num">Seen at</th></tr></thead>
              <tbody>
                {dts.map((m) => (
                  <tr key={m.meter_id} className={m.in_zone_set ? "sel" : ""}>
                    <td>{dtName(m.load_id)}{m.in_zone_set && <span className="badge info">used</span>}</td>
                    <td><span className="ev-bar"><i style={{ width: `${Math.max(2, (m.dip_pp / max) * 100)}%` }} /></span><span className="ev-dip">{Number(m.dip_pp).toFixed(1)}</span></td>
                    <td className="num">{Math.round(Math.min(...(m.u_min_pct as number[]).filter((x) => x != null)))} %</td>
                    <td className="num">{m.onset_ms != null ? `${m.onset_ms} ms` : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="lc-note">Dip in percentage points of nominal voltage, worst phase. “Used” marks the transformers whose dips place the fault. Times are from the start of the event.</p>
        </Sec>
      )}
    </>
  );
}

function CrewSection({ inc }: { inc: Incident }) {
  const steps = ["assigned", "en_route", "on_site", "done"];
  const labels = ["Assigned", "En route", "On site", "Completed"];
  const k = steps.indexOf(inc.crew.status);
  return (
    <Sec title="Crew" aside={<span className="mono muted">ETA {timeOf(inc.crew.eta)}</span>}>
      <p className="strong">{inc.crew.name}</p>
      <ol className="progress">
        {labels.map((l, i) => <li key={l} className={i < k ? "done" : i === k ? "now" : ""}>{l}</li>)}
      </ol>
      {inc.fix_note && <blockquote className="note">{inc.fix_note}</blockquote>}
    </Sec>
  );
}

function Checklist({ inc }: { inc: Incident }) {
  const key = `sg-check-${inc.id}`;
  const read = () => { try { return JSON.parse(store.get(key) || "{}"); } catch { return {}; } };
  const [done, setDone] = useState<Record<string, boolean>>(read);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => setDone(read()), [key]);
  const toggle = (id: string) => setDone((d) => {
    const n = { ...d, [id]: !d[id] };
    store.set(key, JSON.stringify(n));
    return n;
  });
  const items: Json[] = inc.checklist;
  const n = items.filter((x) => done[x.id]).length;
  return (
    <Sec title="Checklist" aside={<span className="mono muted">{n}/{items.length}</span>}>
      <ul className="checklist">
        {items.map((x) => (
          <li key={x.id}><label><input type="checkbox" className="check" checked={!!done[x.id]} onChange={() => toggle(x.id)} /><span>{x.text}</span></label></li>
        ))}
      </ul>
    </Sec>
  );
}

// ======================================================================== technician
const crewLabel = (s: string) => ({ assigned: "New", en_route: "En route", on_site: "On site", done: "Completed" } as Record<string, string>)[s] ?? s;

function JobList({ jobs, onSelect }: { jobs: Incident[]; onSelect: (id: string) => void }) {
  const active = jobs.filter((j) => j.crew.status !== "done");
  const done = jobs.filter((j) => j.crew.status === "done");
  return (
    <section className="ops-card jobs">
      <div className="oc-h"><b>My jobs</b><span className="count">{active.length}</span></div>
      {!active.length && <p className="empty-note">No open jobs. Jobs appear here when the control room dispatches a crew.</p>}
      <div className="list">
        {active.map((j) => <IncidentRow key={j.id} inc={j} onClick={() => onSelect(j.id)} sub={`${j.crew.name} · ${crewLabel(j.crew.status)}`} />)}
      </div>
      {done.length > 0 && <>
        <div className="cap pad">Awaiting restoration</div>
        <div className="list">{done.map((j) => <IncidentRow key={j.id} inc={j} onClick={() => onSelect(j.id)} sub={`Reported ${ago(j.crew.done_at)}`} />)}</div>
      </>}
    </section>
  );
}

function JobPanel({ job, onClose, upsert }: { job: Incident; onClose: () => void; upsert: (i: Incident) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const s = job.crew.status;
  const [lng, lat] = job.location.center;

  const run = async (fn: () => Promise<Incident>, tag: string) => {
    setBusy(tag);
    setErr(null);
    try { upsert(await fn()); } catch (e) { setErr(String((e as Error).message || e)); } finally { setBusy(null); }
  };
  const stepNo = s === "assigned" ? 0 : s === "en_route" ? 1 : s === "on_site" ? 2 : 3;

  return (
    <Panel
      label="Job" onClose={onClose}
      head={<>
        <div className="sp-meta"><span className="mono">INC-{job.number}</span><span>·</span><span>{job.network}</span><span>·</span><span>{job.crew.name}</span></div>
        <h2>{job.title}</h2>
        <span className={`badge ${tone(job)}`}><span className="bdot" />{crewLabel(s)}</span>
      </>}
    >
      <Sec title="Location">
        <p className="strong">{job.location.label}</p>
        <p className="muted">{nf(job.off.consumers)} consumers without supply.</p>
        <a className="btn" href={`https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`} target="_blank" rel="noreferrer">{Icon.nav}Navigate</a>
      </Sec>

      <Sec title="Work steps">
        <ol className="wsteps">
          <Step n={1} state={stepNo > 0 ? "done" : "now"} title="Accept the job">
            {s === "assigned" && <button className="btn primary" disabled={!!busy} onClick={() => run(() => act(job.id, "accept", "technician"), "accept")}>{busy === "accept" && <span className="spinner inv" />}Accept job</button>}
          </Step>
          <Step n={2} state={stepNo > 1 ? "done" : stepNo === 1 ? "now" : "todo"} title="Travel to site">
            {s === "en_route" && <button className="btn primary" disabled={!!busy} onClick={() => run(() => act(job.id, "arrive", "technician"), "arrive")}>{busy === "arrive" && <span className="spinner inv" />}Arrived on site</button>}
          </Step>
          <Step n={3} state={stepNo > 2 ? "done" : stepNo === 2 ? "now" : "todo"} title="Repair and report" hint="Work through the checklist, then report the repair. The control room restores supply.">
            {s === "on_site" && (
              <>
                <textarea className="textarea" placeholder="Findings and work done (optional)" value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={1000} />
                <button className="btn primary" disabled={!!busy} onClick={() => run(() => act(job.id, "fixed", "technician", { note }), "fixed")}>{busy === "fixed" && <span className="spinner inv" />}Report fixed</button>
              </>
            )}
            {s === "done" && <p className="ok-line">{Icon.check}{job.open ? "Reported. Waiting for the control room to restore supply." : "Supply restored. Job closed."}</p>}
          </Step>
        </ol>
        {err && <div className="alert">{err}</div>}
      </Sec>

      <Checklist inc={job} />
    </Panel>
  );
}

function Step({ n, state, title, hint, children }: { n: number; state: "done" | "now" | "todo"; title: string; hint?: string; children?: ReactNode }) {
  return (
    <li className={`ws ${state}`}>
      <span className="ws-n">{state === "done" ? Icon.check : n}</span>
      <div className="ws-b"><b>{title}</b>{hint && state === "now" && <small>{hint}</small>}{children}</div>
    </li>
  );
}
