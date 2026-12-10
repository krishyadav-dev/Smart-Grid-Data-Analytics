import { useMemo } from "react";
import type { Ctx } from "../App";
import { fmt, p, useApi, type Json } from "../api";
import Chart from "../components/Chart";
import { Card, Gate, Kpi, PageHead } from "../components/ui";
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
    visualMap: { show: false, min: 0, max: Math.max(1, max), inRange: { color: [mode === "dark" ? "#232322" : "#f3f2ee", ...BLUE_RAMP.slice(2)] } },
    series: [{
      type: "heatmap", name: title, data,
      label: { show: true, color: c.ink, fontSize: 11, formatter: (q: Json) => (q.value[2] ? q.value[2] : "") },
      itemStyle: { borderColor: c.surface, borderWidth: 2, borderRadius: 3 },
    }],
  };
}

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

  return (
    <>
      <PageHead title="Fault detection"
        sub="The rule-based IS 17036 engine on the frozen test half: 100 simulated faults and 100 quiet windows, scored once. It outputs a zone, not a point. To see a single fault on the map with its meter bursts, open Fault trigger vs engine and replay it." />
      <Gate s={sum} h={84}>
        {(d) => (
          <div className="kpis">
            <Kpi label="Detection recall" value={fmt.pct(p(d.detection.recall), 0)} sub={`${d.detection.recall.k}/${d.detection.recall.n} faults`} />
            <Kpi label="Quiet-window alarms" value={fmt.int(d.detection.quiet_windows_with_alarm.k)} sub={`of ${d.detection.quiet_windows_with_alarm.n} windows`} />
            <Kpi label="Type accuracy" value={fmt.pct(p(d.type.accuracy_4class), 0)} sub={`LLG ${fmt.pct(p(d.type.per_type_accuracy.LLG), 0)} is the weak spot`} />
            <Kpi label="Zone accuracy" value={fmt.pct(p(d.zone.accuracy), 0)} sub={`deepest-dip baseline ${fmt.pct(p(d.zone.baseline), 0)}`} />
            <Kpi label="Live alarm latency p95" value={fmt.n(d.live?.pooled?.["900x"]?.alarm_latency_ms?.p95, 1)} unit="ms"
              sub={d.live ? `900x replay, live = batch ${d.live.pooled?.["900x"]?.live_batch_identical ? "✓" : "✕"}` : "live summary not present"} />
          </div>
        )}
      </Gate>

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
    </>
  );
}
