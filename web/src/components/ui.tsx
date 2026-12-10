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
  if (d?.local_only) return (
    <div className="empty">
      Available when run locally: this panel reads a git-ignored detail file{d?.file ? <> (<code>{d.file}</code>)</> : null} that the deployment does not have.
      {d?.how && <> Generate it with <code>{d.how}</code>.</>}
    </div>
  );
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

/** Dataset badge: "dataset v2 (final)", "dataset v1 (superseded)" or another label the API gives. */
export function Badge({ d }: { d?: Json }) {
  if (!d?.dataset_label) return null;
  return <span className={`ds ${d.dataset ?? ""}`}>{d.dataset_label}</span>;
}

/** The badge and the source line every results panel carries. */
export function Source({ d, children }: { d?: Json; children?: ReactNode }) {
  if (!d) return null;
  return (
    <p className="src"><Badge d={d} /> <span>Source: <code>{d.source}</code>{children}</span></p>
  );
}

/** A dataset v1 comparison, set apart from the v2 headline and labelled superseded. */
export function Superseded({ d, title, children }: { d?: Json; title: string; children: ReactNode }) {
  if (!d) return null;
  return (
    <section className="card v1">
      <div className="card-head"><div><h2>{title}</h2><p><Badge d={d} /> {d.why}</p></div></div>
      {children}
      <p className="src">Source: <code>{d.source}</code></p>
    </section>
  );
}

/** The result-of-record sentence of a section, from results/final/final_report.md. */
export function Record({ children }: { children: ReactNode }) {
  return <div className="record"><span className="cap">Result of record</span><div>{children}</div></div>;
}

/** [lo, hi] as in the final report. */
export function ci(lo?: number | null, hi?: number | null, d = 3): string {
  if (lo == null || hi == null) return "";
  const f = (v: number) => v.toFixed(d);
  return `[${f(lo)}, ${f(hi)}]`;
}

/** "91/100 [0.838, 0.952]" from a {k, n, lo, hi} proportion. */
export function kn(x?: Json, d = 3): string {
  if (!x) return "–";
  return `${x.k}/${x.n} ${ci(x.lo, x.hi, d)}`;
}
