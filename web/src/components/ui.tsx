import type { ReactNode } from "react";
import type { Json, Load } from "../api";

export function Card({ title, sub, right, children, className = "" }: {
  title: string; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      <div className="card-head">
        <div>
          <h2>{title}</h2>
          {sub && <p>{sub}</p>}
        </div>
        {right}
      </div>
      {children}
    </section>
  );
}

export function Kpi({ label, value, unit, sub }: { label: string; value: ReactNode; unit?: string; sub?: ReactNode }) {
  return (
    <div className="kpi">
      <div className="label">{label}</div>
      <div className="value">
        {value}
        {unit && <small>{unit}</small>}
      </div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  );
}

export type Status = "good" | "warning" | "serious" | "critical" | "neutral";
const ICON: Record<Status, string> = { good: "✓", warning: "!", serious: "!", critical: "✕", neutral: "•" };

/** Status = colour + icon + label, never colour alone. */
export function Pill({ status, children }: { status: Status; children: ReactNode }) {
  return (
    <span className={`pill ${status}`}>
      <span className="dot" aria-hidden />
      <span aria-hidden>{ICON[status]}</span>
      {children}
    </span>
  );
}

export function Unavailable({ d }: { d: Json }) {
  return (
    <div className="empty">
      Not available in this checkout{d?.file ? <> (<code>{d.file}</code> missing)</> : null}.
      {d?.how && (
        <>
          {" "}Generate it with <code>{d.how}</code>.
        </>
      )}
    </div>
  );
}

/** Loading / error / unavailable gate around a view that needs one API response. */
export function Gate({ s, children, h = 120 }: { s: Load; children: (d: Json) => ReactNode; h?: number }) {
  if (s.error) return <div className="empty">Could not load: {s.error}</div>;
  if (!s.data) return <div className="skeleton" style={{ height: h }} />;
  if (s.data.available === false) return <Unavailable d={s.data} />;
  return <>{children(s.data)}</>;
}

export function Seg<T extends string>({ value, options, onChange, label }: {
  value: T; options: { v: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.v} aria-pressed={o.v === value} onClick={() => onChange(o.v)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function PageHead({ title, sub, right }: { title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="topbar">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {right}
    </div>
  );
}

/** Plain-language account of a results section: what it is, how it works, how it was
 *  tested, what it does not show, and the terms used on the page. */
export function Explain({ lead, how, tested, limits, terms }: {
  lead: ReactNode; how: ReactNode[]; tested: ReactNode; limits: ReactNode[]; terms?: [string, ReactNode][];
}) {
  return (
    <section className="card explain">
      <div className="card-head"><div><h2>About this section</h2></div></div>
      <p className="ex-lead">{lead}</p>
      <div className="ex-grid">
        <div>
          <h3>How it works</h3>
          <ol className="ex-steps">{how.map((x, i) => <li key={i}>{x}</li>)}</ol>
        </div>
        <div>
          <h3>How it was tested</h3>
          <p>{tested}</p>
          <h3>What it does not show</h3>
          <ul className="ex-limits">{limits.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </div>
      </div>
      {terms && terms.length > 0 && (
        <details className="ex-terms">
          <summary>Terms used on this page</summary>
          <dl>{terms.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        </details>
      )}
    </section>
  );
}

/** A short "how to read this" line under a chart or table. */
export function Read({ children }: { children: ReactNode }) {
  return <p className="ex-read"><b>How to read this.</b> {children}</p>;
}
