import type { Ctx } from "../App";
import { fmt, useApi, type Json } from "../api";
import { Badge, Card, Explain, Gate, Kpi, PageHead, Pill, Record, Source } from "../components/ui";

const q = (x?: Json, d = 0) => (x ? `${fmt.n(x.p50, d)} / ${fmt.n(x.p95, d)} / ${fmt.n(x.max, d)}` : "–");
const HOPS: [string, string, [string, string][], string][] = [
  ["telemetry", "Telemetry (physical meters)", [["gateway_poll_to_publish", "poll → publish"], ["broker_to_listener", "broker → listener"], ["listener_to_validated_topic", "listener → validated"]], "total_poll_to_validated_topic"],
  ["ami_profile_bulk", "Profile bulk reads", [["hes_read_to_publish", "HES read → publish"], ["broker_to_listener", "broker → listener"], ["listener_to_validated_topic", "listener → validated"]], "total_read_to_validated_topic"],
  ["ami_daily_bulk", "Daily bulk reads", [["hes_read_to_publish", "HES read → publish"], ["broker_to_listener", "broker → listener"], ["listener_to_validated_topic", "listener → validated"]], "total_read_to_validated_topic"],
];
const PUSH_HOPS: [string, string][] = [["field_to_hes", "field → HES"], ["hes_receive_to_publish", "HES → publish"], ["broker_to_listener", "broker → listener"], ["listener_to_validated_topic", "listener → validated"], ["total_field_to_validated_topic", "total"]];

// The end-to-end platform week (Phase 6, dataset v2).
export default function Platform(_: Ctx) {
  const sum = useApi("/api/results/platform");
  const s: Json = sum.data;
  return (
    <>
      <PageHead title="Platform: one week end to end"
        sub={<>One week of 2024 replayed at 900× through every real process: meter server, AMI field process, gateway, head-end, broker, listener, live analytics runner and the dashboard stub. <Badge d={s} /></>} />
      <Explain
        lead="The engines are scored offline on stored data. This week checks the platform around them: does every message arrive, is every event alerted, and how long does it take, when all 5,824 consumer meters and the 14 physical meters run together as separate processes."
        how={[
          s ? `The ISO week with the most HV faults in dataset v2 (${s.scenario.faults} faults, ${s.scenario.quiet_windows} quiet window) plus ${s.scenario.lv_outages} scripted LV outages.` : "The ISO week with the most HV faults in dataset v2, plus scripted LV outages.",
          "Every process runs as its own operating-system process on one host; a tap subscribed to every topic records each message.",
          "Every message is counted against what the scenario should produce, and every alert is matched to its scenario event.",
          "Latency is measured per hop from timestamps in the documents themselves; all processes share one clock.",
        ]}
        tested={s ? <>Wall time {fmt.n(s.wall_s, 1)} s for 7 simulated days at {fmt.n(s.speed, 0)}×; the host's CPU baseline before any process started was {fmt.n(s.host_cpu_total_pct.idle_baseline_before.cpu_total_pct_mean, 1)} % (rule: under 10 %).</> : "–"}
        limits={s?.limits ?? []}
        terms={[
          ["HES", "Head-end system: reads the consumer meters in bulk and forwards their pushed events."],
          ["DLQ", "Dead-letter queue: where the listener sends a message that fails validation."],
          ["Last Gasp storm", "The burst of pushes from all 5,824 consumer meters when an HV fault interrupts the whole feeder."],
          ["p50 / p95 / max", "Median, 95th percentile and worst case."],
        ]}
      />

      <Gate s={sum} h={84}>
        {(d) => (
          <Record>
            All {fmt.int(d.completeness.telemetry.expected)} readings, {d.completeness.bursts.expected} bursts and {fmt.int(d.completeness.ami.validated_total)} consumer-meter messages were accounted for, with {d.completeness.listener.rejected + d.completeness.listener_ami.rejected_total} rejected and {d.completeness.dlq.messages} dead-lettered.
            {" "}Every fault (<b>{d.faults.alerted}/{d.faults.scenario}</b>) and every LV outage (<b>{d.lv_outages.scenario_outages_alerted}/{d.lv_outages.scenario}</b>) raised an alert, {d.lv_outages.device_named_correctly} of the {d.lv_outages.scenario} outages with the device exactly right, plus <b>{d.lv_outages.extra_operations.length} false LV operations</b>.
            {" "}The fault alert took a median {fmt.n(d.faults.alert_chain_ms.total_poll_to_alert.p50, 0)} ms from the meter poll and at most {fmt.n(d.faults.alert_chain_ms.total_poll_to_alert.max, 0)} ms: <span className="miss">the 1 s target is missed</span>. {d.latency_target.why}
          </Record>
        )}
      </Gate>

      <Gate s={sum} h={84}>
        {(d) => (
          <div className="kpis">
            <Kpi label="Week" value={`${d.week[0].slice(5)} → ${d.week[1].slice(5)}`} sub={`2024, ${d.scenario.faults} HV faults, ${d.scenario.lv_outages} LV outages`} />
            <Kpi label="Messages lost / rejected / DLQ" value={`${d.completeness.ami.expected_pushes.lost} / ${d.completeness.listener.rejected + d.completeness.listener_ami.rejected_total} / ${d.completeness.dlq.messages}`} sub={`${fmt.int(d.completeness.listener.received + d.completeness.listener_ami.received)} received by the listener`} />
            <Kpi label="Faults alerted" value={`${d.faults.alerted}/${d.faults.scenario}`} sub={`live = batch ${d.faults.live_equals_batch.equal}/${d.faults.live_equals_batch.compared}`} />
            <Kpi label="LV outages alerted" value={`${d.lv_outages.scenario_outages_alerted}/${d.lv_outages.scenario}`} sub={`${d.lv_outages.device_named_correctly} device right; ${d.lv_outages.extra_operations.length} false operations`} />
            <Kpi label="Broker peak" value={fmt.int(d.broker_rate.peak_per_s)} unit="msg/s" sub={`mean ${fmt.n(d.broker_rate.mean_per_s, 0)}/s, ${fmt.int(d.broker_rate.messages_total)} messages`} />
          </div>
        )}
      </Gate>
      <Gate s={sum} h={20}>{(d) => <Source d={d} />}</Gate>

      <Gate s={sum}>
        {(d) => (
          <div className="grid g2">
            <Card title="Completeness: every message accounted for" sub="Expected from the scenario against what the broker carried and the listener validated.">
              <div className="tablewrap"><table>
                <thead><tr><th>Stream</th><th className="num">Expected</th><th className="num">On the broker</th><th className="num">Validated</th></tr></thead>
                <tbody>
                  <tr><td>Physical-meter telemetry</td><td className="num">{fmt.int(d.completeness.telemetry.expected)}</td><td className="num">{fmt.int(d.completeness.telemetry.raw_on_broker)}</td><td className="num">{fmt.int(d.completeness.telemetry.validated_unique)}</td></tr>
                  <tr><td>Fault bursts</td><td className="num">{d.completeness.bursts.expected}</td><td className="num">{d.completeness.bursts.raw_on_broker}</td><td className="num">{d.completeness.bursts.validated_unique}</td></tr>
                  <tr><td>Consumer event pushes</td><td className="num">{fmt.int(d.completeness.ami.expected_pushes.generated)}</td><td className="num">{fmt.int(d.completeness.ami.raw_on_broker.event)}</td><td className="num">{fmt.int(d.completeness.ami.validated.event)}</td></tr>
                  <tr><td>Profile bulk reads</td><td className="num">{fmt.int(d.completeness.ami.expected_by_schedule.profile)}</td><td className="num">{fmt.int(d.completeness.ami.raw_on_broker.profile)}</td><td className="num">{fmt.int(d.completeness.ami.validated.profile)}</td></tr>
                  <tr><td>Daily energy reads</td><td className="num">{d.completeness.ami.expected_by_schedule.daily_per_day_x_groups}</td><td className="num">{d.completeness.ami.raw_on_broker.daily}</td><td className="num">{d.completeness.ami.validated.daily}</td></tr>
                  <tr><td>Event-log reads (meter-days with entries)</td><td className="num">{fmt.int(d.completeness.ami.expected_eventlog_reads_meter_days)}</td><td className="num">{fmt.int(d.completeness.ami.raw_on_broker.eventlog)}</td><td className="num">{fmt.int(d.completeness.ami.validated.eventlog)}</td></tr>
                </tbody>
              </table></div>
              <p className="note">Listener: physical path {fmt.int(d.completeness.listener.received)} received, {d.completeness.listener.rejected} rejected, DLQ {d.completeness.listener.dlq_published}; AMI path {fmt.int(d.completeness.listener_ami.received)} received, {d.completeness.listener_ami.rejected_total} rejected. The extra event-log documents are not duplicates (every meter and read time is unique); a meter's entries for one day split across two reads is the likely cause, not verified (final report §5.2).</p>
            </Card>
            <Card title="Alerts matched to scenario events" sub={`${d.alerts.total} alert stages: ${Object.entries(d.alerts.by_kind_stage).map(([k, v]) => `${k} ${v}`).join(", ")}.`}>
              <div className="tablewrap"><table>
                <tbody>
                  <tr><td>HV faults alerted</td><td className="num"><b>{d.faults.alerted}/{d.faults.scenario}</b></td></tr>
                  <tr><td>Alerts without a fault / in the quiet window</td><td className="num">{d.faults.alerts_without_fault.length} / {d.faults.alerts_in_quiet_windows.length}</td></tr>
                  <tr><td>Live = batch (type, zone)</td><td className="num">{d.faults.live_equals_batch.equal}/{d.faults.live_equals_batch.compared}</td></tr>
                  <tr><td>Feeder-wide Last Gasp storms matched to their fault</td><td className="num">{d.lv_outages.feeder_alerts_matched_to_faults}/{d.lv_outages.feeder_class_alerts}</td></tr>
                  <tr><td>LV outages alerted</td><td className="num"><b>{d.lv_outages.scenario_outages_alerted}/{d.lv_outages.scenario}</b></td></tr>
                  <tr><td>LV outages with the device (and partial flag) right</td><td className="num">{d.lv_outages.device_named_correctly}/{d.lv_outages.scenario}</td></tr>
                  <tr><td>Extra (false) LV operations</td><td className="num">{d.lv_outages.extra_operations.length}</td></tr>
                  <tr><td>Hot-spot alerts (none expected on dataset v2)</td><td className="num">{d.hotspot_alerts}</td></tr>
                  <tr><td>Alert stages seen by the dashboard stub</td><td className="num">{d.stub_probe.alerts_seen_by_stub}/{d.stub_probe.alerts_emitted_stages}</td></tr>
                </tbody>
              </table></div>
              <p className="note">The false operations are one- or two-meter partials on neighbouring circuits of a DT with a real outage: the GIS-error behaviour behind “1,137 predicted, 128 false” on the LV outage page.</p>
            </Card>
          </div>
        )}
      </Gate>

      <Gate s={sum}>
        {(d) => (
          <Card title="Latency per alert" sub="Wall clock, ms unless marked; median / p95 / max.">
            <div className="tablewrap"><table>
              <thead><tr><th>Alert</th><th>Measure</th><th className="num">Median / p95 / max</th></tr></thead>
              <tbody>
                <tr><td rowSpan={4}>Fault <code>detected</code> ({d.faults.scenario})</td><td><b>gateway poll → alert</b> <Pill status="critical">1 s target missed</Pill></td><td className="num"><b>{q(d.faults.alert_chain_ms.total_poll_to_alert)}</b></td></tr>
                <tr><td>meter write → alert</td><td className="num">{q(d.faults.alert_chain_ms.total_meter_write_to_alert)}</td></tr>
                <tr><td>validated topic → alert (engine)</td><td className="num">{q(d.faults.alert_chain_ms.validated_topic_to_alert, 1)}</td></tr>
                <tr><td>alert → stub feed</td><td className="num">{q(d.faults.alert_chain_ms.alert_to_stub_feed)}</td></tr>
                <tr><td>Fault <code>classified</code></td><td>after <code>detected</code> (fixed 3.0 s wall settle), s</td><td className="num">{q(d.faults.classified_after_detected_s, 1)}</td></tr>
                <tr><td rowSpan={2}>LV outage, normal ({d.lv_chain.normal.incidents})</td><td>first field push → alert, s</td><td className="num">{q(d.lv_chain.normal.first_field_to_alert_s, 2)}</td></tr>
                <tr><td>last validated push → alert (fixed 1.5 s wall settle), s</td><td className="num">{q(d.lv_chain.normal.last_validated_to_alert_s, 2)}</td></tr>
                <tr><td rowSpan={2}>LV feeder-wide, storm ({d.lv_chain.storm.incidents}; {fmt.int(d.lv_chain.storm.pushes)} pushes)</td><td>first field push → alert, s</td><td className="num">{q(d.lv_chain.storm.first_field_to_alert_s, 2)}</td></tr>
                <tr><td>first push → last push validated, s</td><td className="num">{q(d.lv_chain.storm.field_first_to_last_validated_s, 2)}</td></tr>
                <tr><td>Any alert stage</td><td>→ visible on the stub</td><td className="num">{q(d.stub_probe.lag_ms)}</td></tr>
              </tbody>
            </table></div>
            <div className="honesty">{d.latency_target.target}. <b>Not met on the full platform.</b> {d.latency_target.why} The fastest faults, with no consumer events in flight, took {fmt.n(d.per_fault_poll_to_alert_ms[0], 0)} and {fmt.n(d.per_fault_poll_to_alert_ms[1], 0)} ms, and the engine itself a median {fmt.n(d.faults.alert_chain_ms.validated_topic_to_alert.p50, 1)} ms: the cause is in the ingestion path, not the engine.</div>
          </Card>
        )}
      </Gate>

      <Gate s={sum}>
        {(d) => (
          <div className="grid g2">
            <Card title="Latency per hop, normal traffic" sub="Wall clock ms, median / p95 / max. The physical-meter rows include the minutes when storms queue in the listener.">
              <div className="tablewrap"><table>
                <thead><tr><th>Path</th><th>Hop</th><th className="num">ms</th></tr></thead>
                <tbody>
                  {HOPS.map(([k, label, hops, total]) => d.hops[k] && [
                    ...hops.map(([h, hl], i) => <tr key={k + h}>{i === 0 && <td rowSpan={hops.length + 1}>{label} ({fmt.int(d.hops[k].n ?? d.hops[k][h]?.n)})</td>}<td>{hl}</td><td className="num">{q(d.hops[k][h])}</td></tr>),
                    <tr key={k + "t"} className="total"><td><b>total</b></td><td className="num"><b>{q(d.hops[k][total])}</b></td></tr>,
                  ])}
                </tbody>
              </table></div>
            </Card>
            <Card title="Consumer event pushes: Last Gasp storms shown separately" sub="A storm is a push group of at least 1,000 meters with the same meter clock: the feeder-wide outage after each HV fault.">
              <div className="tablewrap"><table>
                <thead><tr><th>Hop</th>{Object.keys(d.hops.pushes).map((k) => <th key={k} className="num">{k} ({fmt.int(d.hops.pushes[k].n)})</th>)}</tr></thead>
                <tbody>
                  {PUSH_HOPS.map(([h, hl]) => (
                    <tr key={h} className={h.startsWith("total") ? "total" : undefined}><td>{hl}</td>
                      {Object.keys(d.hops.pushes).map((k) => <td key={k} className="num">{q(d.hops.pushes[k][h])}</td>)}</tr>
                  ))}
                </tbody>
              </table></div>
              <p className="note">The normal pushes' p95 is high because some LV outages fell while a storm was still draining.</p>
            </Card>
          </div>
        )}
      </Gate>

      <Gate s={sum}>
        {(d) => (
          <Card title="Host load" sub="One Windows host, all processes local.">
            <div className="kpis">
              <Kpi label="Baseline before the run" value={fmt.n(d.host_cpu_total_pct.idle_baseline_before.cpu_total_pct_mean, 1)} unit="% CPU" sub={`max ${fmt.n(d.host_cpu_total_pct.idle_baseline_before.cpu_total_pct_max, 1)} %, ${d.host_cpu_total_pct.idle_baseline_before.samples} samples; rule: under 10 %`} />
              <Kpi label="During the run, mean" value={fmt.n(d.host_cpu_total_pct.mean, 1)} unit="% CPU" sub={`p95 ${fmt.n(d.host_cpu_total_pct.p95, 1)} %, max ${fmt.n(d.host_cpu_total_pct.max, 1)} %`} />
              <Kpi label="Live runner" value={`${d.runner.errors} errors`} sub={`${fmt.int(d.runner.telemetry)} readings, ${d.runner.bursts} bursts, ${fmt.int(d.runner.ami_event)} pushes`} />
            </div>
          </Card>
        )}
      </Gate>
    </>
  );
}
