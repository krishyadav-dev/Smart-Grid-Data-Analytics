import { Component, useEffect, useState, type ReactNode } from "react";
import { useApi, type Json } from "./api";
import { useMode, type Mode } from "./theme";
import FaultLab from "./pages/FaultLab";
import Faults from "./pages/Faults";
import Theft from "./pages/Theft";
import Thermal from "./pages/Thermal";
import PowerQuality from "./pages/PowerQuality";
import System from "./pages/System";
import OpsApp from "./ops/OpsApp";

export type Ctx = { mode: Mode; config: Json; layout: Json; meta: Json };

// The project / jury view.  "full" pages fill the screen under the bar (map + panel).
const RESULTS: { id: string; label: string; full?: boolean; render: (c: Ctx) => ReactNode }[] = [
  { id: "trigger", label: "Fault trigger vs engine", full: true, render: (c) => <FaultLab {...c} /> },
  { id: "faults", label: "Fault engine", render: (c) => <Faults {...c} /> },
  { id: "theft", label: "Energy & theft", render: (c) => <Theft {...c} /> },
  { id: "thermal", label: "Transformer thermal", render: (c) => <Thermal {...c} /> },
  { id: "pq", label: "Power quality", render: (c) => <PowerQuality {...c} /> },
  { id: "system", label: "System", render: (c) => <System {...c} /> },
];

function useHash(): string {
  const read = () => window.location.hash.replace(/^#\/?/, "");
  const [h, setH] = useState(read);
  useEffect(() => {
    const on = () => setH(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return h;
}

class Boundary extends Component<{ children: ReactNode; page: string }, { error: string | null }> {
  state = { error: null as string | null };
  static getDerivedStateFromError(e: Error) {
    return { error: String(e?.message || e) };
  }
  componentDidUpdate(prev: { page: string }) {
    if (prev.page !== this.props.page && this.state.error) this.setState({ error: null });
  }
  render() {
    return this.state.error
      ? <div className="empty" style={{ margin: 16 }}>This view failed to render: {this.state.error}. Other views still work.</div>
      : this.props.children;
  }
}

const Bolt = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z" /></svg>
);

export default function App() {
  const [mode, setMode] = useMode();
  const route = useHash();
  const config = useApi("/api/config");
  const layout = useApi("/api/geo/layout");
  const meta = useApi("/api/meta");

  // "#/" is the operations dashboard (operator / technician).  "#/results/*" is the
  // project view for presenting the work; "#/analysis" (the ops menu's link) opens
  // its fault-trigger page.
  const inResults = route.startsWith("results") || route.startsWith("analysis");
  const inOps = !inResults;
  const sub = RESULTS.find((r) => route === `results/${r.id}`) ?? RESULTS[0];

  useEffect(() => {
    if (!inOps) document.title = `${sub.label} · Project results`;
  }, [inOps, sub]);

  const err = config.error || layout.error || meta.error;
  const ready = config.data && layout.data && meta.data;
  const ctx = ready ? { mode, config: config.data, layout: layout.data, meta: meta.data } : null;

  if (inOps) {
    if (config.error || layout.error) {
      return <div className="empty" style={{ margin: 16 }}>The dashboard API is not reachable ({config.error || layout.error}). Start it with <code>python -m src.dashboard</code>.</div>;
    }
    if (!config.data || !layout.data) return <div className="skeleton" style={{ position: "fixed", inset: 0 }} />;
    return <Boundary page="ops"><OpsApp mode={mode} setMode={setMode} config={config.data} layout={layout.data} /></Boundary>;
  }

  return (
    <div className="app">
      <header className="topnav">
        <div className="brand">
          <div className="brand-mark"><Bolt /></div>
          <div>
            <b>Project results</b>
            <small>IEEE 13-bus, 11 kV · Delhi (illustrative)</small>
          </div>
        </div>
        <nav className="tabs" aria-label="Project results">
          {RESULTS.map((r) => (
            <a key={r.id} href={`#/results/${r.id}`} aria-current={r.id === sub.id ? "page" : undefined}>{r.label}</a>
          ))}
        </nav>
        <a className="btn" href="#/" style={{ display: "inline-flex", alignItems: "center", textDecoration: "none", color: "inherit" }}>Operator view</a>
        <button className="btn" onClick={() => setMode(mode === "dark" ? "light" : "dark")} aria-label="Toggle colour theme">
          {mode === "dark" ? "☀" : "☾"}
        </button>
      </header>

      {err && <div className="empty" style={{ margin: 16 }}>The dashboard API is not reachable ({err}). Start it with <code>python -m src.dashboard</code>.</div>}
      {!err && !ready && <div className="skeleton" style={{ height: 480, margin: 16 }} />}
      {ctx && (sub.full
        ? <Boundary page={sub.id}>{sub.render(ctx)}</Boundary>
        : <main className="main results-main"><Boundary page={sub.id}>{sub.render(ctx)}</Boundary></main>)}
    </div>
  );
}
