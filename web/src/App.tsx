import { Component, useEffect, useState, type ReactNode } from "react";
import { useApi, type Json } from "./api";
import type { Mode } from "./theme";
import OpsApp from "./ops/OpsApp";

export type Ctx = { mode: Mode; config: Json; layout: Json; meta: Json };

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
      ? <div className="empty" style={{ margin: 16 }}>This view failed to render: {this.state.error}. Reload the page; other views still work.</div>
      : this.props.children;
  }
}

/** One dashboard, three tabs: "#/" Operations (operator / technician), "#/summary"
 *  Day summary (the day's incidents, actions and log) and "#/results/<section>" Results (the project, for presentation).  "#/analysis",
 *  the old engineering link, opens the fault-trigger section. */
export default function App() {
  const mode: Mode = "light";
  const route = useHash();
  const config = useApi("/api/config");
  const layout = useApi("/api/geo/layout");
  const meta = useApi("/api/meta");

  const results = route.startsWith("results") || route.startsWith("analysis");
  const summary = route.startsWith("summary");
  const section = route.startsWith("analysis") ? "trigger" : route.split("/")[1] || "overview";

  const err = config.error || layout.error || meta.error;
  if (err) return <div className="empty" style={{ margin: 16 }}>The dashboard API is not reachable ({err}). Start it with <code>python -m src.dashboard</code>.</div>;
  if (!config.data || !layout.data || !meta.data) return <div className="skeleton" style={{ position: "fixed", inset: 0 }} />;
  return (
    <Boundary page={results ? `results/${section}` : summary ? "summary" : "ops"}>
      <OpsApp mode={mode} config={config.data} layout={layout.data} meta={meta.data}
        view={results ? "results" : summary ? "summary" : "ops"} section={section} />
    </Boundary>
  );
}
