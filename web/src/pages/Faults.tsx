import { useMemo } from "react";
import type { Ctx } from "../App";
import { fmt, p, useApi, type Json } from "../api";
import Chart from "../components/Chart";
import { Badge, Card, ci, Explain, Gate, kn, Kpi, PageHead, Pill, Read, Record, Source, Superseded } from "../components/ui";
import { BLUE_RAMP, CHROME, SERIES, type Mode } from "../theme";

function confusion(mode: Mode, m: Record<string, Record<string, number>>, order: string[], title: string) {
  const c = CHROME[mode];
  const data: [number, number, number][] = [];
  let max = 0;
  order.forEach((t, y) => order.forEach((pr, x) => {
    const v = m[t]?.[pr] ?? 0;
    max = Math.max(max, v);
    data.push([x, y, v]);
  }));
  return {
    grid: { left: 56, right: 12, top: 12, bottom: 44 },
    tooltip: { formatter: (q: Json) => `true <b>${order[q.value[1]]}</b> → predicted <b>${order[q.value[0]]}</b>: ${q.value[2]}` },
    xAxis: { type: "category", data: order, name: "predicted", nameLocation: "middle", nameGap: 26, splitArea: { show: false } },
    yAxis: { type: "category", data: order, name: "true", nameLocation: "middle", nameGap: 40, inverse: true, splitLine: { show: false } },
    visualMap: { show: false, min: 0, max: Math.max(1, max), inRange: { color: ["#f5f5f7", ...BLUE_RAMP.slice(2)] } },
    series: [{
      type: "heatmap", name: title, data,
      label: { show: true, color: c.ink, fontSize: 11, formatter: (q: Json) => (q.value[2] ? q.value[2] : "") },
      itemStyle: { borderColor: c.surface, borderWidth: 2, borderRadius: 3 },
    }],
  };
}

type Prop = { k: number; n: number; p: number; lo: number; hi: number };
const TYPE_NAME: Record<string, string> = { SLG: "One wire to ground", LL: "Two wires touching", LLG: "Two wires to ground", "3PH": "All three wires shorted" };
const RF_NAME: Record<string, string> = { "0": "0 Ω (solid contact)", "5": "5 Ω", "20": "20 Ω", "50": "50 Ω", arc: "Arc" };
/** "22 of 23" with the share and its 95 % range. */
const Share = ({ x }: { x?: Prop }) => x ? <>{x.k} of {x.n} <small className="ci">{Math.round(x.p * 100)} % ({Math.round(x.lo * 100)}–{Math.round(x.hi * 100)})</small></> : <>–</>;
const ms = (s: number | undefined) => (s == null ? "–" : `${fmt.n(s * 1000, 0)} ms`);

// Fault detection results on the frozen test half.  Single events (map, bursts)
// are explored in Results > Fault trigger vs engine, which replays any of them.
export default function Faults({ mode }: Ctx) {
  const sum = useApi("/api/results/faults");
  const s: Json = sum.data;

  const perZone = useMemo(() => {
    if (!s?.zone) return null;
    const zs = Object.keys(s.zone.per_true_zone);
    return {
      grid: { left: 40, right: 12, top: 16, bottom: 40 },
      tooltip: {
        trigger: "axis",
        formatter: (q: Json) => {
          const z = zs[q[0].dataIndex], v = s.zone.per_true_zone[z];
          return `Zone <b>${z}</b>: ${v.k}/${v.n} (${fmt.pct(v.p, 0)})`;
        },
      },
      xAxis: { type: "category", data: zs.map((z) => `${z}\nn=${s.zone.per_true_zone[z].n}`), axisLabel: { interval: 0, lineHeight: 14 } },
      yAxis: { type: "value", max: 1, axisLabel: { formatter: (v: number) => `${Math.round(v * 100)}%` } },
      series: [{
        type: "bar", name: "Engine", data: zs.map((z) => p(s.zone.per_true_zone[z])), barMaxWidth: 22,
        itemStyle: { borderRadius: [4, 4, 0, 0] }, color: SERIES[mode][0],
      }],
    };
  }, [s, mode]);

  const lat: Json = s?.latency;
  const latChart = useMemo(() => {
    if (!lat) return null;
    const v: number[] = lat.per_fault_poll_to_alert_ms;
    return {
      grid: { left: 52, right: 16, top: 16, bottom: 36 },
      tooltip: { trigger: "axis", valueFormatter: (x: number) => `${fmt.n(x, 0)} ms` },
      xAxis: { type: "category", data: v.map((_, i) => `${i + 1}`), name: "fault (sorted)", nameLocation: "middle", nameGap: 22 },
      yAxis: { type: "value", name: "poll → alert, ms" },
      series: [{
        type: "bar", name: "Poll → alert", data: v, barMaxWidth: 18, itemStyle: { borderRadius: [4, 4, 0, 0] }, color: SERIES[mode][0],
        markLine: { silent: true, symbol: "none", data: [{ yAxis: lat.target_ms, label: { formatter: "1 s target", fontSize: 10 }, lineStyle: { color: "#d03b3b", width: 1, type: "solid" } }] },
      }],
    };
  }, [lat, mode]);

  return (
    <>
      <PageHead title="Fault detection"
        sub={<>How well the system finds faults on the 11 kV line, names their type and places them on the right section, measured on 100 simulated faults and 100 quiet periods it had never seen. To watch a single fault on the map with its meter recordings, open Fault trigger vs engine. <Badge d={s} /></>} />
      <Explain
        lead="When a wire on the 11 kV feeder touches the ground or another wire, a large current flows from the substation and the voltage falls at every transformer nearby. The fault engine reads the short recordings the meters save at that moment and answers three questions: was there a fault, what kind, and on which section of the feeder. It uses fixed rules from the Indian power-quality standard IS 17036, not a trained model, so every answer can be traced to a measurement."
        how={[
          "Each of the 14 meters (one at the substation, 13 at the transformers) saves a burst of voltage and current values, one every 10 ms, when a voltage leaves 90–110 % of normal or a current jumps.",
          "The gateway reads the bursts, checks them and passes them on. The engine never sees anything else.",
          <>Detection: a phase current that rises above {s?.params ? fmt.n(s.params.rho_star, 2) : "–"} times its level just before the event, or a voltage below 90 %, counts as a fault. Bursts that overlap in time become one event, so one fault gives one alert.</>,
          "Type: read at the substation meter from how many phases carry fault current (one, two or three). For two phases, near-equal currents mean the wires touch each other; unequal currents mean the ground is involved.",
          <>Zone: the transformers with the deepest voltage dip (within {s?.params ? fmt.n(s.params.delta_pp, 2) : "–"} points of the deepest) are grouped; the point furthest upstream that they share on the feeder gives the zone.</>,
          "Relay check: the time the breaker took to open is compared with what the relay curve predicts for that current.",
        ]}
        tested={<>Dataset v2's year contains 200 simulated events. Half were used to choose the engine's four settings, which were then frozen. The other half, {s?.detection ? `${s.detection.recall.n} faults and ${s.detection.quiet_windows_with_alarm.n} quiet windows` : "100 faults and 100 quiet windows"}, was run once and scored by a separate program, the only one allowed to read the true answers. Shares are shown with a 95 % range because 100 faults is a small sample.</>}
        limits={[
          "Detection is easy here by construction: one relay at the substation clears every fault and cuts every transformer, so every fault is visible. The engine's value is in the type, the zone and giving exactly one alert.",
          "It names a zone (a section of feeder), not an exact point.",
          "The meters record magnitudes only, not angles, so the two two-phase types are partly confused.",
          "The test set has no harmless look-alikes such as large motors starting, so false alarms against those are untested.",
          "Results hold for this feeder and this relay setting; other networks are not tested.",
          "The change of the current-rise threshold between dataset v1 and v2 is a re-tune for the lighter v2 load, not a model improvement.",
        ]}
        terms={[
          ["Feeder head", "The substation end of the 11 kV line, where the breaker, the relay and one meter sit."],
          ["DT", "Distribution transformer: steps 11 kV down to 433 V for homes. Each has a meter."],
          ["Zone", "One of seven sections of the feeder (A to G) between switching points."],
          ["Burst", "The meter's recording of an event: 0.5 s before the trigger and the time after, one value every 10 ms."],
          ["Dip", "A short fall of voltage below 90 % of normal."],
          ["Baseline", "The simple alternative the engine is compared with: take the zone of the single transformer with the deepest dip."],
          ["Recall", "Of the real faults, the share the engine found."],
          ["95 % range", "The Wilson interval: where the true share plausibly lies given the sample size."],
        ]}
      />

      <Gate s={sum} h={84}>
        {(d) => (
          <Record>
            Zone <b>{kn(d.zone.accuracy)}</b> against <b>{kn(d.zone.baseline)}</b> for the deepest-DT baseline
            {d.zone_difference && <> (paired difference {d.zone_difference.point >= 0 ? "+" : ""}{fmt.n(d.zone_difference.point, 2)} {ci(d.zone_difference.ci95[0], d.zone_difference.ci95[1], 2)}, McNemar p {d.zone_difference.mcnemar.p_two_sided.toExponential(1)})</>};
            type <b>{d.type.accuracy_4class.k}/{d.type.accuracy_4class.n}</b>; detection <b>{d.detection.recall.k}/{d.detection.recall.n}</b>, <b>saturated by construction</b>: one relay at the feeder head clears every fault and interrupts every DT.
          </Record>
        )}
      </Gate>

      <Gate s={sum} h={84}>
        {(d) => (
          <div className="kpis">
            <Kpi label="Zone accuracy" value={fmt.pct(p(d.zone.accuracy), 0)} sub={`${kn(d.zone.accuracy)}; deepest-DT baseline ${kn(d.zone.baseline)}`} />
            <Kpi label="Type accuracy" value={fmt.pct(p(d.type.accuracy_4class), 0)} sub={`${kn(d.type.accuracy_4class)}; LL and LLG merged ${d.type.accuracy_merged_two_phase.k}/${d.type.accuracy_merged_two_phase.n}`} />
            <Kpi label="Detection recall" value={fmt.pct(p(d.detection.recall), 0)} sub={`${d.detection.recall.k}/${d.detection.recall.n}: saturated by construction`} />
            <Kpi label="Quiet-window alarms" value={fmt.int(d.detection.quiet_windows_with_alarm.k)} sub={`of ${d.detection.quiet_windows_with_alarm.n} windows; ${d.detection.faults_with_more_than_one_alert} faults with more than one alert`} />
            <Kpi label="Fault alert, full platform" value={fmt.n(d.latency?.alert_chain_ms?.total_poll_to_alert?.p50, 0)} unit="ms"
              sub={d.latency ? <>median; p95 {fmt.n(d.latency.alert_chain_ms.total_poll_to_alert.p95, 0)} ms. <span className="miss">1 s target missed</span></> : "week results not present"} />
          </div>
        )}
      </Gate>
      <Gate s={sum} h={20}>{(d) => <Source d={d}>{d.zone_difference && <>; interval <code>{d.zone_difference.source}</code></>}</Source>}</Gate>

      <Gate s={sum}>
        {(d) => (
          <div className="grid g3">
            <Card title="Type confusion" sub="Rows: true type, columns: predicted">
              <Chart mode={mode} option={confusion(mode, d.type.confusion_true_rows, ["SLG", "LL", "LLG", "3PH"], "type")} ariaLabel="Fault type confusion matrix" />
            </Card>
            <Card title="Zone confusion" sub="Rows: true zone, columns: predicted. Zone E cannot be split.">
              <Chart mode={mode} option={confusion(mode, d.zone.confusion_true_rows, "ABCDEFG".split(""), "zone")} ariaLabel="Zone confusion matrix" />
            </Card>
            <Card title="Zone accuracy by true zone" sub="Small n per zone: read with the counts.">
              <Chart mode={mode} option={perZone} ariaLabel="Zone accuracy per true zone" />
            </Card>
          </div>
        )}
      </Gate>
      <Read>In the two grids each row is what really happened and each column is what the engine said. Numbers on the diagonal are correct answers; anything off the diagonal is a mistake, and its column shows what it was mistaken for. Most type mistakes are “two wires to ground” read as “two wires touching”.</Read>

      <Gate s={sum}>
        {(d) => (
          <div className="grid g2">
            <Card title="Results by fault type" sub="Same 100 test faults, split by the true type.">
              <div className="tablewrap"><table>
                <thead><tr><th>True type</th><th>Detected</th><th>Type correct</th><th>Zone correct</th><th>Zone, baseline</th></tr></thead>
                <tbody>
                  {["SLG", "LL", "LLG", "3PH"].map((t) => (
                    <tr key={t}><td><b>{TYPE_NAME[t]}</b> <small className="ci">{t}</small></td>
                      <td><Share x={d.detection.per_type?.[t]} /></td><td><Share x={d.type.per_type_accuracy?.[t]} /></td>
                      <td><Share x={d.zone.per_type?.[t]} /></td><td><Share x={d.zone.baseline_per_type?.[t]} /></td></tr>
                  ))}
                  <tr className="total"><td><b>All faults</b></td><td><Share x={d.detection.recall} /></td><td><Share x={d.type.accuracy_4class} /></td>
                    <td><Share x={d.zone.accuracy} /></td><td><Share x={d.zone.baseline} /></td></tr>
                </tbody>
              </table></div>
              <p className="note">With the two two-phase types counted as one, the type is right in {d.type.accuracy_merged_two_phase.k} of {d.type.accuracy_merged_two_phase.n}.</p>
            </Card>
            <Card title="Results by fault resistance" sub="How good the contact at the fault is. A high resistance gives a weaker fault, which is harder to place.">
              <div className="tablewrap"><table>
                <thead><tr><th>Resistance</th><th>Detected</th><th>Type correct</th><th>Zone correct</th></tr></thead>
                <tbody>
                  {["0", "5", "20", "50", "arc"].filter((r) => d.detection.per_rf_class?.[r]).map((r) => (
                    <tr key={r}><td><b>{RF_NAME[r]}</b></td><td><Share x={d.detection.per_rf_class[r]} /></td>
                      <td><Share x={d.type.per_rf_class_accuracy?.[r]} /></td><td><Share x={d.zone.per_rf_class?.[r]} /></td></tr>
                  ))}
                </tbody>
              </table></div>
              <p className="note">Solid (0 Ω) two-phase faults are where the type is most often wrong; 50 Ω faults are where the zone is most often wrong.</p>
            </Card>
            <Card title="When the zone is wrong, where does it point?" sub="Engine against the deepest-dip baseline.">
              <div className="tablewrap"><table>
                <thead><tr><th>Direction of the error</th><th className="num">Engine</th><th className="num">Baseline</th></tr></thead>
                <tbody>
                  {[["upstream", "Too close to the substation"], ["downstream", "Too far down the line"], ["wrong_branch", "On a different branch"]].map(([k, l]) => (
                    <tr key={k}><td>{l}</td><td className="num">{d.zone.error_direction?.[k] ?? 0}</td><td className="num">{d.zone.baseline_error_direction?.[k] ?? 0}</td></tr>
                  ))}
                  <tr className="total"><td><b>Wrong in total</b></td><td className="num">{d.zone.accuracy.n - d.zone.accuracy.k}</td><td className="num">{d.zone.baseline.n - d.zone.baseline.k}</td></tr>
                </tbody>
              </table></div>
              <p className="note">An error towards the substation still sends the crew to a section the fault current passed through. The baseline mostly errs down the line or onto another branch, which sends them past the fault.</p>
            </Card>
            <Card title="Timing" sub="From the burst samples, which are 10 ms apart.">
              <div className="tablewrap"><table>
                <thead><tr><th>Measure</th><th className="num">Typical</th><th className="num">95 % within</th><th className="num">Worst</th></tr></thead>
                <tbody>
                  <tr><td>Fault start to detection</td><td className="num">{fmt.n(d.timing.detection_delay_ms.p50, 0)} ms</td><td className="num">{fmt.n(d.timing.detection_delay_ms.p95, 0)} ms</td><td className="num">{fmt.n(d.timing.detection_delay_ms.max, 0)} ms</td></tr>
                  <tr><td>Breaker opening: engine's reading against the true time</td><td className="num">{ms(d.timing.observed_clearing_minus_label_s.p50)}</td><td className="num">{ms(d.timing.observed_clearing_minus_label_s.p95)}</td><td className="num">{ms(d.timing.observed_clearing_minus_label_s.max)}</td></tr>
                  {d.timing.idmt_expected_minus_observed_s_by_element?.phase && (
                    <tr><td>Relay curve against observed, phase faults ({d.timing.idmt_expected_minus_observed_s_by_element.phase.n})</td>
                      <td className="num">{ms(d.timing.idmt_expected_minus_observed_s_by_element.phase.p50)}</td><td className="num">{ms(d.timing.idmt_expected_minus_observed_s_by_element.phase.p95)}</td><td className="num">{ms(d.timing.idmt_expected_minus_observed_s_by_element.phase.max)}</td></tr>
                  )}
                </tbody>
              </table></div>
              <p className="note">
                0 ms means the fault is seen in the first sample after it starts, before the breaker opens.
                {d.timing.idmt_expected_minus_observed_s_by_element?.earth_fault && <> For the {d.timing.idmt_expected_minus_observed_s_by_element.earth_fault.n} faults cleared by the relay's earth-fault element the phase curve predicts a longer time than observed (typically {ms(d.timing.idmt_expected_minus_observed_s_by_element.earth_fault.p50)} longer): the meters do not carry the earth current, so that element cannot be checked.</>}
              </p>
            </Card>
            <Card title="Faults that cause no voltage dip" sub="Weak faults where no transformer voltage falls below 90 % at the substation.">
              <div className="kpis">
                <Kpi label="Such faults in the test" value={fmt.int(d.no_dip.no_dip_faults)} />
                <Kpi label="Detected" value={`${d.no_dip.detected.k} of ${d.no_dip.detected.n}`} />
                <Kpi label="Seen as a current rise at the substation" value={fmt.int(d.no_dip.head_current_rise_detected)} />
                {d.addendum_g?.detected_before_breaker_clears && <Kpi label="All faults detected before the breaker clears" value={`${d.addendum_g.detected_before_breaker_clears.before_breaker_clears} of ${d.addendum_g.detected_before_breaker_clears.detected}`} />}
              </div>
              {d.addendum_g?.rho_margin && <p className="note">Smallest substation current rise among the no-dip faults: {fmt.n(d.addendum_g.rho_margin.min_head_rho_no_dip_faults, 3)}× against the threshold ρ* {fmt.n(d.addendum_g.rho_margin.rho_star, 2)} (addendum G).</p>}
              <p className="note">A plain “voltage outside 90–110 %” alarm at the substation would miss these; the current-rise rule is what catches them.</p>
            </Card>
            <Card title="Engine settings" sub="Chosen on the tuning half, then frozen before the test.">
              <div className="tablewrap"><table>
                <thead><tr><th>Setting</th><th className="num">Value</th><th>Meaning</th></tr></thead>
                <tbody>
                  <tr><td>Current-rise threshold</td><td className="num">{fmt.n(d.params.rho_star, 2)}×</td><td>A phase current above this many times its pre-event level is a fault</td></tr>
                  <tr><td>Dip tolerance</td><td className="num">{fmt.n(d.params.delta_pp, 2)} points</td><td>Transformers this close to the deepest dip are used for the zone</td></tr>
                  <tr><td>Phase-balance tolerance</td><td className="num">{fmt.pct(d.params.balance_tol, 0)}</td><td>Two fault currents closer than this: wires touching, no ground</td></tr>
                  <tr><td>Relay pickup, phase</td><td className="num">{fmt.n(d.relay.is_a, 0)} A</td><td>Current above which the substation relay starts timing</td></tr>
                  <tr><td>Relay pickup, earth fault</td><td className="num">{fmt.n(d.relay.ef_is_a, 0)} A</td><td>The same for current returning through the ground</td></tr>
                  <tr><td>Breaker time</td><td className="num">{fmt.n(d.relay.breaker_s * 1000, 0)} ms</td><td>Time the breaker needs to open once told to</td></tr>
                </tbody>
              </table></div>
              <p className="note">{d.window}. Frozen at commit {String(d.params_commit).slice(0, 7)}.</p>
            </Card>
          </div>
        )}
      </Gate>

      {lat && (
        <Card title="Fault alert latency: the 1 s target is missed on the full platform"
          sub={`The platform week ${lat.week[0]} to ${lat.week[1]} replayed at ${fmt.n(lat.speed, 0)}× through every real process, ${lat.alerted} of ${lat.faults} faults alerted. Wall-clock time from the gateway's poll to the engine's alert.`}>
          <div className="grid g2">
            <div className="tablewrap"><table>
              <thead><tr><th>Path</th><th className="num">Median</th><th className="num">p95</th><th className="num">Max</th></tr></thead>
              <tbody>
                <tr><td><b>Full platform</b>, poll → alert (consumer meters in flight)</td><td className="num">{fmt.n(lat.alert_chain_ms.total_poll_to_alert.p50, 0)} ms</td><td className="num">{fmt.n(lat.alert_chain_ms.total_poll_to_alert.p95, 0)} ms</td><td className="num">{fmt.n(lat.alert_chain_ms.total_poll_to_alert.max, 0)} ms</td></tr>
                <tr><td><b>Fault path alone</b>: the fastest faults, no consumer pushes in flight</td><td className="num" colSpan={3}>{fmt.n(lat.per_fault_poll_to_alert_ms[0], 0)} ms and {fmt.n(lat.per_fault_poll_to_alert_ms[1], 0)} ms</td></tr>
                <tr><td>Engine only, validated topic → alert</td><td className="num">{fmt.n(lat.alert_chain_ms.validated_topic_to_alert.p50, 1)} ms</td><td className="num">{fmt.n(lat.alert_chain_ms.validated_topic_to_alert.p95, 1)} ms</td><td className="num">{fmt.n(lat.alert_chain_ms.validated_topic_to_alert.max, 1)} ms</td></tr>
                <tr><td>Meter write → alert</td><td className="num">{fmt.n(lat.alert_chain_ms.total_meter_write_to_alert.p50, 0)} ms</td><td className="num">{fmt.n(lat.alert_chain_ms.total_meter_write_to_alert.p95, 0)} ms</td><td className="num">{fmt.n(lat.alert_chain_ms.total_meter_write_to_alert.max, 0)} ms</td></tr>
              </tbody>
            </table></div>
            <Chart mode={mode} option={latChart} className="chart short" ariaLabel="Poll to alert latency per fault" />
          </div>
          <div className="honesty"><Pill status="critical">Target missed</Pill> {lat.target}. {lat.why}</div>
          <p className="src">Source: <code>{lat.source}</code></p>
        </Card>
      )}

      <Gate s={sum} h={20}>
        {(d) => d.v1 && (
          <Superseded d={d.v1} title="Dataset v1 comparison">
            <div className="tablewrap"><table>
              <thead><tr><th>Metric</th><th className="num">Dataset v2 (final)</th><th className="num">Dataset v1 (superseded)</th></tr></thead>
              <tbody>
                <tr><td>Detection recall</td><td className="num">{kn(d.detection.recall)}</td><td className="num">{kn(d.v1.detection.recall)}</td></tr>
                <tr><td>Type, 4 classes</td><td className="num">{kn(d.type.accuracy_4class)}</td><td className="num">{kn(d.v1.type.accuracy_4class)}</td></tr>
                <tr><td>Zone</td><td className="num">{kn(d.zone.accuracy)}</td><td className="num">{kn(d.v1.zone.accuracy)}</td></tr>
                <tr><td>Zone, deepest-DT baseline</td><td className="num">{kn(d.zone.baseline)}</td><td className="num">{kn(d.v1.zone.baseline)}</td></tr>
                <tr><td>Current-rise threshold ρ*</td><td className="num">{fmt.n(d.params.rho_star, 2)}</td><td className="num">{fmt.n(d.v1.params.rho_star, 2)}</td></tr>
                <tr><td>2024 stream, DT-meter unbalance alarms</td><td className="num">{d.stream_2024?.engine_unbalance_alarms_dt_meters ?? "–"}</td><td className="num">{d.v1.stream_2024?.engine_unbalance_alarms_dt_meters ?? "–"}</td></tr>
                {d.v1_live?.pooled?.["900x"] && <tr><td>Live replay at 900×, alarm latency p95 (physical meters only, no consumer meters)</td><td className="num">see the latency card</td><td className="num">{fmt.n(d.v1_live.pooled["900x"].alarm_latency_ms?.p95, 1)} ms</td></tr>}
              </tbody>
            </table></div>
            {d.v1_live && <p className="note">The v1 live replay (<code>{d.v1_live.source}</code>) ran without consumer meters, so no Last Gasp storm queued with the fault bursts.</p>}
          </Superseded>
        )}
      </Gate>
    </>
  );
}
