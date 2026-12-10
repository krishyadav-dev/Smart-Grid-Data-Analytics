// Day summary tab: one day of operations on one page.  Every incident with how it
// was found, what was done and whether supply is back; the whole log in time
// order; and what the day's own records show.  Backend: ops.py IncidentStore.summary.
import { Fragment, useEffect, useState } from "react";
import type { Json } from "../api";
import { nf, simClock, timeOf } from "./opsApi";
import "./results.css";

type Filter = "handled" | "open" | "cancelled" | "all";
const longDate = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const mins = (m: number | null | undefined) => (m == null ? "–" : m < 1 ? `${Math.round(m * 60)} s` : m < 90 ? `${m.toFixed(m < 10 ? 1 : 0)} min` : `${(m / 60).toFixed(1)} h`);
const tone = (i: Json) => (i.cleared === true ? "good" : i.cleared === false ? "critical" : "neutral");

export default function SummaryView() {
  const [date, setDate] = useState<string | null>(null);
  const [d, setD] = useState<Json | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [allLog, setAllLog] = useState(false);

  useEffect(() => {
    let live = true;
    const load = async () => {
      try {
        const r = await fetch(`/api/ops/summary${date ? `?date=${date}` : ""}`);
        if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
        const j = await r.json();
        if (live) { setD(j); setErr(null); }
      } catch (e) { if (live) setErr(String((e as Error).message || e)); }
    };
    load();
    const t = window.setInterval(load, 8000);          // the day is still running
    return () => { live = false; window.clearInterval(t); };
  }, [date]);

  if (err && !d) return <div className="sm"><div className="rs-overview"><div className="alert">Could not load the summary: {err}</div></div></div>;
  if (!d) return <div className="ops-loading"><span className="spinner" /> Loading…</div>;

  const k = d.kpis;
  const items: Json[] = d.incidents;
  const count: Record<Filter, number> = {
    handled: items.filter((i) => i.cleared === true).length, open: items.filter((i) => i.open).length,
    cancelled: items.filter((i) => i.status === "cancelled").length, all: items.length,
  };
  const f: Filter = filter ?? (count.handled + count.open > 0 ? "handled" : "all");
  const shown = [...items].reverse().filter((i) => f === "all" || (f === "handled" ? i.cleared === true : f === "open" ? i.open : i.status === "cancelled"));
  const log: Json[] = [...d.log].reverse();
  const logShown = allLog ? log : log.slice(0, 60);

  return (
    <div className="sm">
      <div className="rs-overview">
        <header className="rs-hero sm-hero">
          <div>
            <h1>Day summary</h1>
            <p>Everything that happened on the feeder on {longDate(d.date)}: each fault and outage, how the system found it, what the control room and the crews did, and whether supply is back. It updates while the day runs.</p>
          </div>
          {d.days.length > 1 && (
            <label className="sm-date"><span className="cap">Day</span>
              <select className="select" value={d.date} onChange={(e) => { setDate(e.target.value); setOpenId(null); }}>
                {(d.days as string[]).map((x) => <option key={x} value={x}>{longDate(x)}</option>)}
              </select>
            </label>
          )}
        </header>

        {!items.length ? <div className="rs-card rs-prose"><p className="muted">No incidents were recorded on this day. Faults appear here when the system detects one, or when one is triggered from the Demo menu on the Operations tab.</p></div> : <>
        <div className="rs-facts">
          <div><b>{k.incidents}</b><span>incidents in all</span></div>
          <div><b>{k.ht}</b><span>faults on the 11 kV line</span></div>
          <div><b>{k.lt}</b><span>outages on the LT network</span></div>
          <div><b className="c-ok">{k.cleared}</b><span>handled, supply restored</span></div>
          <div><b className={k.open ? "c-crit" : ""}>{k.open}</b><span>still open</span></div>
          <div><b>{mins(k.median_restore_min)}</b><span>typical time to restore{k.longest_restore_min != null ? `; longest ${mins(k.longest_restore_min)}` : ""}</span></div>
        </div>

        <section>
          <h2 className="rs-h2">What the day shows</h2>
          <p className="rs-sub">Observations worked out from the day's own records. Each states the count it rests on.</p>
          <div className="sm-learn">
            {(d.learnings as Json[]).map((l, i) => (
              <div key={i} className={`rs-card sm-l ${l.tone}`}><b>{l.title}</b><p>{l.text}</p></div>
            ))}
          </div>
        </section>

        <section className="rs-card">
          <div className="rs-card-h">
            <b>Incidents</b>
            <div className="seg sm-seg">
              {([["handled", "Handled"], ["open", "Open"], ["cancelled", "Cancelled"], ["all", "All"]] as [Filter, string][]).map(([key, label]) => (
                <button key={key} aria-pressed={f === key} onClick={() => setFilter(key)}>{label} <span className="muted">{count[key]}</span></button>
              ))}
            </div>
          </div>
          {!shown.length && <p className="sm-empty muted">None in this group.</p>}
          {shown.length > 0 && (
            <div className="sm-tablewrap"><table className="sm-table">
              <thead><tr><th>Time</th><th>Incident</th><th>What and where</th><th className="num">Consumers off</th><th>Outcome</th><th className="num">Lasted</th><th /></tr></thead>
              <tbody>
                {shown.map((i) => (
                  <Fragment key={i.id}>
                    <tr className={`sm-row ${openId === i.id ? "on" : ""}`} onClick={() => setOpenId(openId === i.id ? null : i.id)}>
                      <td className="mono">{timeOf(i.created_at)}</td>
                      <td><span className="mono">INC-{i.number}</span><small>{i.network}</small></td>
                      <td><b>{i.title}</b><small>{i.where}{i.source === "replay" ? ` · recorded ${simClock(i.sim_time)}` : i.source === "live" ? " · live" : ""}</small></td>
                      <td className="num">{nf(i.affected)}</td>
                      <td><span className={`badge ${tone(i)}`}><span className="bdot" />{i.outcome}</span></td>
                      <td className="num">{i.open ? "ongoing" : mins(i.duration_min)}</td>
                      <td className="sm-chev">{openId === i.id ? "−" : "+"}</td>
                    </tr>
                    {openId === i.id && <tr className="sm-detail"><td colSpan={7}><Detail i={i} /></td></tr>}
                  </Fragment>
                ))}
              </tbody>
            </table></div>
          )}
        </section>

        <section className="rs-card">
          <div className="rs-card-h"><b>Full log of the day</b><span className="muted">{log.length} entries, newest first</span></div>
          <div className="sm-tablewrap"><table className="sm-table sm-log">
            <thead><tr><th>Time</th><th>Incident</th><th>Who</th><th>What happened</th></tr></thead>
            <tbody>
              {logShown.map((e, n) => (
                <tr key={n}><td className="mono">{timeOf(e.at)}</td><td><span className="mono">INC-{e.number}</span><small>{e.title}</small></td>
                  <td><span className={`sm-who ${String(e.who).toLowerCase()}`}>{e.who}</span></td><td>{e.text}{e.sim_at && <small>recorded at {simClock(e.sim_at)}</small>}</td></tr>
              ))}
            </tbody>
          </table></div>
          {log.length > logShown.length && <button className="lc-more sm-more" onClick={() => setAllLog(true)}>Show all {log.length} entries</button>}
        </section>
        </>}
      </div>
    </div>
  );
}

function Detail({ i }: { i: Json }) {
  const t = i.times;
  const steps: [string, number | null][] = [["Fault to crew dispatched", t.to_dispatch], ["Dispatch to job accepted", t.to_accept], ["Travel to site", t.travel], ["Repair on site", t.repair], ["Repair reported to supply restored", t.to_restore]];
  const timed = steps.filter(([, v]) => v != null);
  return (
    <div className="sm-d">
      <div>
        <h3>What happened</h3>
        <dl className="dl">
          <dt>Detected</dt><dd>{timeOf(i.created_at)}{i.source === "replay" ? ` (recorded ${simClock(i.sim_time)})` : ""}</dd>
          <dt>Found by</dt><dd>{i.source === "live" ? "The system, from the live meter stream" : i.source === "replay" ? "The system, from the recorded meter data" : "The system, after a fault was triggered from the Demo menu"}</dd>
          <dt>Place</dt><dd>{i.where}</dd>
          {i.ftype && <><dt>Fault type</dt><dd>{i.ftype_plain} ({i.ftype})</dd></>}
          {i.level === "feeder" && <><dt>Breaker</dt><dd>{i.tripped ? `Tripped${i.clearing_ms != null ? ` in ${(i.clearing_ms / 1000).toFixed(2)} s` : ""}` : "Did not trip"}</dd></>}
          {i.i_fault_a != null && <><dt>Current at substation</dt><dd>{nf(i.i_fault_a)} A</dd></>}
          <dt>Consumers off supply</dt><dd>{nf(i.affected)}</dd>
          <dt>Outcome</dt><dd>{i.outcome}</dd>
          <dt>Closed</dt><dd>{i.closed_at ? `${timeOf(i.closed_at)}, after ${mins(i.duration_min)}` : "Still open"}</dd>
          {i.check?.cause && <><dt>True cause (demo)</dt><dd>{i.check.cause}{i.check.temporary != null ? (i.check.temporary ? ", temporary" : ", permanent") : ""}</dd></>}
          {i.check?.zone_ok != null && <><dt>Engine check (demo)</dt><dd>Zone {i.check.zone_ok ? "right" : `wrong (was ${i.check.true_zone})`}, type {i.check.type_ok ? "right" : "wrong"}</dd></>}
        </dl>
        {i.caveat && <p className="caveat">{i.caveat}</p>}
        <h3>What was done</h3>
        {i.did.length ? <ul className="ex-limits sm-did">{(i.did as string[]).map((x) => <li key={x}>{x}</li>)}</ul> : <p className="muted">No operator or crew action was taken.</p>}
        {timed.length > 0 && <dl className="dl sm-times">{timed.map(([l, v]) => <Fragment key={l}><dt>{l}</dt><dd>{mins(v)}</dd></Fragment>)}</dl>}
      </div>
      <div>
        <h3>How the system found it</h3>
        {i.evidence.length ? (
          <ol className="ex-steps">{(i.evidence as Json[]).map((s, n) => <li key={n}><b>{s.title}</b> <span className="sm-src">{s.src}</span><br />{s.text}</li>)}</ol>
        ) : <p className="muted">No evidence log is stored for this incident.</p>}
        <h3>Log</h3>
        <ol className="sm-tl">
          {(i.timeline as Json[]).map((e, n) => <li key={n}><span className="mono">{e.sim_at ? simClock(e.sim_at, false) : timeOf(e.at)}</span><b>{e.who}</b><span>{e.text}</span></li>)}
        </ol>
      </div>
    </div>
  );
}
