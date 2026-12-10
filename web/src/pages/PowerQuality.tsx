import { useMemo, useState } from "react";
import type { Ctx } from "../App";
import { dayLabel, fmt, monthAxis, useApi, type Json } from "../api";
import Chart from "../components/Chart";
import { Badge, Card, Gate, Kpi, PageHead, Pill, Seg, Explain, Source, Superseded } from "../components/ui";
import { BLUE_RAMP, CHROME, SERIES } from "../theme";

type Stat = "max_pct" | "p95_pct";

export default function PowerQuality({ mode }: Ctx) {
  const daily = useApi("/api/results/unbalance/daily");
  const sum = useApi("/api/results/unbalance");
  const [stat, setStat] = useState<Stat>("p95_pct");
  const c = CHROME[mode];
  const d: Json = daily.data;
  const s: Json = sum.data;

  const heat = useMemo(() => {
    if (!d?.available) return null;
    const ids: string[] = d.meters.map((m: Json) => m.load_id);
    const labels = d.meters.map((m: Json) => `${m.meter_id} ${m.load_id}`);
    const data: [number, number, number | null][] = [];
    ids.forEach((k, y) => (d[stat][k] as (number | null)[]).forEach((v, x) => data.push([x, y, v])));
    return {
      grid: { left: 130, right: 16, top: 8, bottom: 56 },
      tooltip: { formatter: (q: Json) => `${labels[q.value[1]]}, ${dayLabel(d.days[q.value[0]])}<br/>VU ${stat === "max_pct" ? "max" : "p95"} <b>${fmt.n(q.value[2], 2)} %</b> (limit ${d.limit_pct} %)` },
      xAxis: { ...monthAxis(d.days), splitArea: { show: false } },
      yAxis: { type: "category", data: labels, inverse: true, splitLine: { show: false } },
      visualMap: {
        type: "piecewise", orient: "horizontal", left: "center", bottom: 0, itemWidth: 14, itemHeight: 10,
        textStyle: { color: c.ink2, fontSize: 11 },
        pieces: [
          { lt: 0.5, color: BLUE_RAMP[0], label: "< 0.5 %" },
          { gte: 0.5, lt: 1, color: BLUE_RAMP[2], label: "0.5–1 %" },
          { gte: 1, lt: 1.5, color: BLUE_RAMP[3], label: "1–1.5 %" },
          { gte: 1.5, lt: 2, color: BLUE_RAMP[5], label: "1.5–2 %" },
          { gte: 2, color: "#d03b3b", label: "≥ 2 % (above limit)" },
        ],
      },
      series: [{ type: "heatmap", data, progressive: 0 }],
    };
  }, [d, stat, mode]);

  const scen = useMemo(() => {
    if (!s?.per_s_per_meter) return null;
    const ss = Object.keys(s.per_s_per_meter).sort((a, b) => Number(a) - Number(b));
    const dts = Object.keys(s.per_s_per_meter[ss[0]]);
    const pick = ["dt_634_1", "dt_675_1", "dt_611_1"].filter((x) => dts.includes(x));
    return {
      grid: { left: 44, right: 16, top: 32, bottom: 36 },
      legend: {},
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${fmt.n(v, 2)} %` },
      xAxis: { type: "category", data: ss, name: "scenario severity s", nameLocation: "middle", nameGap: 24 },
      yAxis: { type: "value", name: "VU max %" },
      series: [
        ...pick.map((k, i) => ({ type: "line", name: k, data: ss.map((x) => s.per_s_per_meter[x][k]?.vu_max_pct ?? null), showSymbol: true, symbolSize: 8, lineStyle: { width: 2 }, color: SERIES[mode][i] })),
      ].map((x, i) => (i === 0 ? { ...x, markLine: { silent: true, symbol: "none", data: [{ yAxis: s.limit_pct, label: { formatter: `limit ${s.limit_pct} %`, color: c.muted, fontSize: 10 }, lineStyle: { color: "#d03b3b", width: 1, type: "solid" } }] } } : x)),
    };
  }, [s, mode]);

  const per = s?.year_2024_per_meter?.per_meter as Record<string, Json> | undefined;

  return (
    <>
      <PageHead title="Power quality"
        sub={<>Voltage unbalance (IS 17036:2018 Cl. 4.2.4: 2 % for 95 % of each week) at the feeder head and the 13 DT LV supply points, from the metered 15-min voltages of the simulated year. <Badge d={s} /></>}
        right={<Seg label="Daily statistic" value={stat} onChange={setStat} options={[{ v: "p95_pct", label: "Daily p95" }, { v: "max_pct", label: "Daily max" }]} />} />
      <Explain
        lead="Electricity is supplied on three phases, and their voltages should be equal. When homes are spread unevenly across the phases the voltages drift apart. That unbalance overheats motors and wastes energy, so the standard limits it. This section measures the unbalance at the substation and at each transformer for every 15 minutes of 2024 and checks it against the limit."
        how={[
          "Each meter records the three voltages every 15 minutes.",
          "The unbalance (VU, in percent) is calculated from the three line-to-line voltage magnitudes.",
          "The standard IS 17036 allows VU above 2 % for no more than 5 % of the readings in any week. The engine checks every meter, week by week, and raises one alarm per meter and week that fails.",
          "Missing readings are treated as missing. They are never counted as zero or as compliant.",
          "To prove the alarm works, weeks with deliberately uneven loading were simulated and run through the same check.",
        ]}
        tested="The engine's weekly verdicts for 2024 are compared with the simulation's own voltages, week by week. The injected scenarios show at what severity the alarm starts to fire."
        limits={[
          "The low-voltage wires between a transformer and the homes are not modelled, so unbalance at a customer's own socket is not covered.",
          "Only unbalance is checked here. Harmonics and flicker are outside the scope.",
          "The check uses 15-minute readings, so an unbalance that lasts only seconds is not seen.",
        ]}
        terms={[
          ["VU", "Voltage unbalance: how far the three phase voltages are from equal, in percent."],
          ["Weekly compliance", "A week passes when VU stays at or below 2 % for at least 95 % of its readings."],
          ["Feeder head", "The substation end of the 11 kV line."],
          ["DT", "Distribution transformer. The check is made on its low-voltage side."],
          ["Scenario", "A simulated week with a chosen severity of uneven loading across the phases."],
        ]}
      />

      <Gate s={sum} h={84}>
        {(u) => (
          <div className="kpis">
            <Kpi label="Feeder head VU max, 2024" value={fmt.n(u.year_2024_feeder_head?.truth_vu_max_pct, 2)} unit="%"
              sub={`${u.year_2024_feeder_head?.truth_weeks_exceeding ?? "–"} of ${u.year_2024_feeder_head?.weeks ?? "–"} weeks exceeding`} />
            <Kpi label="Engine weekly alarms, 2024" value={per ? fmt.int(Object.values(per).reduce((a, v) => a + v.engine_weekly_alarms, 0)) : "–"}
              sub={per ? `truth weeks exceeding: ${Object.values(per).reduce((a, v) => a + v.truth_weeks_exceeding, 0)}` : undefined} />
            <Kpi label="Scenario week" value={u.n_scenarios} unit="scenarios" sub={`${String(u.week?.[0]).slice(0, 10)}; baseline check ${u.baseline_check_passed ? "✓" : "✕"}`} />
            <Kpi label="Scenario feeder-head VU max" value={fmt.n(u.feeder_head_vu_max_pct, 2)} unit="%" sub="worst injected scenario" />
          </div>
        )}
      </Gate>
      <Gate s={sum} h={20}>{(u) => <Source d={u} />}</Gate>

      <Card title="Voltage unbalance per meter and day, 2024" sub={d?.method}>
        <Gate s={daily}>{() => <Chart mode={mode} option={heat} className="chart tall" ariaLabel="Voltage unbalance heatmap" />}</Gate>
        {d?.available && <Source d={d}>{d.from_extract && <> (extract <code>{d.from_extract}</code>)</>}</Source>}
      </Card>

      <div className="grid g2">
        <Card title="Weekly compliance per meter, 2024" sub={s?.year_2024_per_meter?.label}>
          <Gate s={sum}>
            {() => per ? (
              <div className="tablewrap">
                <table>
                  <thead><tr><th>Meter</th><th className="num">Weeks</th><th className="num">VU max %</th><th className="num">Engine alarms</th><th className="num">Truth exceeding</th><th>Agreement</th></tr></thead>
                  <tbody>
                    {Object.entries(per).map(([k, v]) => (
                      <tr key={k}><td>{k}</td><td className="num">{v.weeks}</td><td className="num">{fmt.n(v.vu_max_pct_engine, 2)}</td>
                        <td className="num">{v.engine_weekly_alarms}</td><td className="num">{v.truth_weeks_exceeding}</td>
                        <td>{v.agreement_weeks === v.weeks ? <Pill status="good">{v.agreement_weeks}/{v.weeks}</Pill> : <Pill status="warning">{v.agreement_weeks}/{v.weeks}</Pill>}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="empty">Per-meter 2024 summary not present.</div>}
          </Gate>
        </Card>
        <Card title="Injected unbalance scenarios" sub={s?.note?.replace(/^s and /, "Severity s and ")}>
          <Gate s={sum}>{() => <Chart mode={mode} option={scen} className="chart tall" ariaLabel="VU max against scenario severity" />}</Gate>
        </Card>
      </div>

      <Gate s={sum} h={20}>
        {(u) => u.v1 && (
          <Superseded d={u.v1} title="Dataset v1 comparison">
            <div className="tablewrap"><table>
              <thead><tr><th>Metric</th><th className="num">Dataset v2 (final)</th><th className="num">Dataset v1 (superseded)</th></tr></thead>
              <tbody>
                <tr><td>Worst injected scenario, feeder-head VU max</td><td className="num">{fmt.n(u.feeder_head_vu_max_pct, 2)} %</td><td className="num">{fmt.n(u.v1.feeder_head_vu_max_pct, 2)} %</td></tr>
                <tr><td>2024 stream, DT-meter unbalance alarms</td><td className="num">{u.stream_2024?.engine_unbalance_alarms_dt_meters ?? "–"}</td><td className="num">{u.v1.stream_2024_dt_unbalance_alarms ?? "–"}</td></tr>
              </tbody>
            </table></div>
          </Superseded>
        )}
      </Gate>
    </>
  );
}
