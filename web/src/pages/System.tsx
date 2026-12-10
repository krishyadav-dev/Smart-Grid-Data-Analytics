import { useEffect, useMemo, useState } from "react";
import type { Ctx } from "../App";
import { fmt, get, useApi, type Json } from "../api";
import Chart from "../components/Chart";
import { Badge, Card, Gate, Kpi, PageHead, Pill, Explain } from "../components/ui";
import { SERIES } from "../theme";

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const SOURCES: [string, string][] = [
  ["/api/results/faults/events", "Fault events + fault set, dataset v1 (fault trigger lab)"],
  ["/api/results/grid/daily", "Simulated year state, dataset v1 (operations map)"],
  ["/api/results/unbalance/daily", "Metered meter frame, dataset v2"],
  ["/api/results/theft/dt-daily", "Theft per DT-day, dataset v2"],
  ["/api/results/theft/inspection?limit=1", "Stage 5 test scores, dataset v2"],
  ["/api/results/thermal/daily", "Thermal reference trajectories, dataset v2"],
  ["/api/results/thermal/day/2024-06-17", "Thermal day trajectories and forecasts, dataset v2"],
];

export default function System({ mode, layout }: Ctx) {
  const ing = useApi("/api/results/ingestion");
  const faults = useApi("/api/results/faults");
  const [avail, setAvail] = useState<Record<string, Json>>({});

  useEffect(() => {
    SOURCES.forEach(([u]) => get(u).then((d) => setAvail((a) => ({ ...a, [u]: d }))).catch((e) => setAvail((a) => ({ ...a, [u]: { available: false, how: String(e) } }))));
  }, []);

  const rows = useMemo(() => {
    const out: Json[] = [];
    for (const r of ing.data?.runs ?? []) for (const x of r.results) out.push({ file: r.file, os: r.metadata?.os, profile: r.metadata?.profiles, ...x });
    return out;
  }, [ing.data]);

  const lat = useMemo(() => {
    if (!rows.length) return null;
    const cats = rows.map((r) => { const d = r.file.replace("bench_", "").slice(0, 8); return `${Number(d.slice(6, 8))} ${MON[Number(d.slice(4, 6)) - 1]}\n${r.playback_speed}x`; });
    const q = (k: string) => rows.map((r) => r.latency_ms?.total?.[k] ?? null);
    return {
      grid: { left: 52, right: 16, top: 32, bottom: 48 },
      legend: {},
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${fmt.n(v, 1)} ms` },
      xAxis: { type: "category", data: cats, axisLabel: { interval: 0, fontSize: 10, lineHeight: 13 } },
      yAxis: { type: "value", name: "latency (ms)" },
      series: [["p50", 0], ["p95", 1], ["p99", 2]].map(([k, i]) => ({
        type: "bar", name: k, data: q(k as string), barMaxWidth: 14, barGap: "15%", itemStyle: { borderRadius: [4, 4, 0, 0] }, color: SERIES[mode][i as number],
      })),
    };
  }, [rows, mode]);

  const live: Json = faults.data?.v1_live;

  return (
    <>
      <PageHead title="System" sub={<>Early ingestion benchmarks (Layer 2, physical meters only), the dataset v1 live-replay check of the fault engine, and which regenerable data files this checkout has. The current end-to-end measurement is the Platform section (dataset v2). <Badge d={ing.data} /></>} />
      <Explain
        lead="Before any engine can use a meter reading, the reading has to travel from the meter to the analytics and be checked on the way. This section is about that plumbing: how long a reading takes, whether anything gets lost, and whether the fault engine gives the same answers when it runs on a live stream as when it runs on stored data."
        how={[
          "A gateway polls the meters over Modbus, the protocol such meters commonly speak.",
          "It publishes each reading and each fault burst as a message on an MQTT broker.",
          "A listener checks every message: it must parse, carry the right schema version, come from a known meter, not be a duplicate, arrive in order and hold plausible values. A message that fails goes to a separate rejects queue. A value is never altered.",
          "Checked messages are published again for the engines and the dashboard.",
          "Live replay: recorded weeks are pushed through this whole chain at real speed and at 900 times real speed, and the fault engine's live alerts are compared with its offline run on the same weeks.",
        ]}
        tested="Latency is measured from the gateway's poll to the checked message reaching a subscriber, per benchmark run and replay speed. The live replay passes only if the live events are identical to the batch events."
        limits={[
          "Everything runs on one computer over the local network. Real links to field meters are slower and drop messages.",
          "The meters are simulated devices that answer like real ones; no physical meter was connected.",
          "Latency at 900 times speed shows the software's headroom, not what an operator would experience.",
        ]}
        terms={[
          ["Modbus", "A simple request-and-reply protocol used by industrial meters."],
          ["MQTT", "A lightweight publish-and-subscribe messaging protocol."],
          ["Gateway", "The program that reads the meters and publishes their data."],
          ["Validation", "The checks a message must pass before anything uses it."],
          ["p50 / p95", "Half of the messages are faster than p50; 95 % are faster than p95."],
          ["Live = batch", "The live stream produced exactly the same events as the offline run."],
        ]}
      />

      <div className="kpis">
        <Kpi label="Base map" value="OpenStreetMap" sub="OpenFreeMap tiles, no key" />
        <Kpi label="Map layout" value="Schematic"
          sub={`${layout.features.length} features, worst length ratio ${fmt.n(Math.max(...Object.values(layout.metadata?.length_ratio ?? { x: 1 }).map((v) => Math.abs((v as number) - 1))) * 100, 1)} %`} />
        <Kpi label="Live replay (dataset v1)" value={live ? (live.passed ? <Pill status="good">Passed</Pill> : <Pill status="critical">Failed</Pill>) : "–"}
          sub={live ? `${Object.keys(live.pooled).join(", ")} replays` : "summary not present"} />
        <Kpi label="End-to-end week (dataset v2)" value={<a href="#/results/platform">Platform</a>} sub="every process, consumer meters included" />
      </div>

      <div className="grid g2">
        <Card title="Ingestion latency" sub={<>{ing.data?.label} <Badge d={ing.data} /></>}>
          <Gate s={ing}>{() => <Chart mode={mode} option={lat} className="chart tall" ariaLabel="Ingestion latency percentiles" />}</Gate>
        </Card>
        <Card title="Data files in this checkout" sub="Report pages read a committed extract, or say “available when run locally”, when a git-ignored file is missing.">
          <table>
            <thead><tr><th>Source</th><th>Status</th><th>How to make it</th></tr></thead>
            <tbody>
              {SOURCES.map(([u, label]) => {
                const a = avail[u];
                return (
                  <tr key={u}><td>{label}</td>
                    <td>{!a ? <Pill status="neutral">checking</Pill> : a.available === false ? <Pill status="warning">missing</Pill> : a.from_extract ? <Pill status="neutral">extract</Pill> : <Pill status="good">present</Pill>}</td>
                    <td className="note" style={{ whiteSpace: "normal" }}>{a?.available === false ? a.how : ""}</td></tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      </div>

      <Card title="Benchmark runs">
        <Gate s={ing}>
          {() => (
            <div className="tablewrap">
              <table>
                <thead><tr><th>Run</th><th>Profile</th><th className="num">Speed</th><th className="num">Expected</th><th className="num">Accepted</th><th className="num">Loss</th>
                  <th className="num">Msgs/s</th><th className="num">p50 ms</th><th className="num">p95 ms</th><th className="num">p99 ms</th><th>OS</th></tr></thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}><td className="mono">{r.file}</td><td>{r.profile}</td><td className="num">{r.playback_speed}x</td>
                      <td className="num">{fmt.int(r.expected_messages)}</td><td className="num">{fmt.int(r.accepted)}</td><td className="num">{fmt.pct(r.loss_fraction, 2)}</td>
                      <td className="num">{fmt.n(r.throughput_msgs_per_s, 1)}</td>
                      <td className="num">{fmt.n(r.latency_ms?.total?.p50, 1)}</td><td className="num">{fmt.n(r.latency_ms?.total?.p95, 1)}</td><td className="num">{fmt.n(r.latency_ms?.total?.p99, 1)}</td>
                      <td className="note">{r.os}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Gate>
      </Card>

      {live && (
        <Card title="Fault engine live replay" sub={<>Recorded weeks replayed through MQTT at 1x and 900x without consumer meters; live events must equal the batch run. <Badge d={live} /> Source: <code>{live.source}</code></>}>
          <div className="tablewrap">
            <table>
              <thead><tr><th>Speed</th><th className="num">Faults</th><th className="num">Alarms</th><th className="num">Bursts</th><th className="num">Telemetry</th><th className="num">Alarm p50 ms</th><th className="num">Alarm p95 ms</th><th>Live = batch</th></tr></thead>
              <tbody>
                {Object.entries(live.pooled).map(([k, v]: [string, Json]) => (
                  <tr key={k}><td>{k}</td><td className="num">{v.faults}</td><td className="num">{v.alarms}</td>
                    <td className="num">{v.bursts}/{v.bursts_expected}</td><td className="num">{v.telemetry}/{v.telemetry_expected}</td>
                    <td className="num">{fmt.n(v.alarm_latency_ms?.p50, 1)}</td><td className="num">{fmt.n(v.alarm_latency_ms?.p95, 1)}</td>
                    <td>{v.live_batch_identical ? <Pill status="good">identical</Pill> : <Pill status="critical">differs</Pill>}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}
