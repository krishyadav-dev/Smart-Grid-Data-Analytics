import { useMemo } from "react";
import type { Ctx } from "../App";
import { fmt, useApi, type Json } from "../api";
import Chart from "../components/Chart";
import { Badge, Card, ci, Explain, Gate, Kpi, kn, PageHead, Record, Source } from "../components/ui";
import { SERIES } from "../theme";

const LEVELS: [string, string][] = [["dt", "Transformer (DT)"], ["incomer", "Pillar incomer"], ["circuit", "Circuit"], ["device", "Device"], ["phase", "Device + phase (primary)"]];
const WHO: [string, string][] = [["engine", "Engine (consumer pushes)"], ["call_baseline", "Customer calls"], ["dt_baseline", "DT meter (generous)"]];
const sgn = (v?: number | null, d = 3) => (v == null ? "–" : `${v >= 0 ? "+" : ""}${v.toFixed(d)}`);

// LV outage location from consumer meters (Phase 3, dataset v2 only).
export default function LvOutage({ mode }: Ctx) {
  const sum = useApi("/api/results/lv-outage");
  const s: Json = sum.data;

  const curve = (name: string, xlabel: string) => {
    const c = s?.curves?.[name];
    if (!c) return null;
    const pts: Json[] = c.points;
    return {
      grid: { left: 48, right: 52, top: 32, bottom: 40 },
      legend: {},
      tooltip: { trigger: "axis" },
      xAxis: { type: "category", data: pts.map((q) => String(q.x)), name: xlabel, nameLocation: "middle", nameGap: 26 },
      yAxis: [
        { type: "value", name: "primary accuracy", min: 0, max: 1 },
        { type: "value", name: "false operations", splitLine: { show: false } },
      ],
      series: [
        { type: "line", name: "Primary accuracy", data: pts.map((q) => q.primary_accuracy.p), showSymbol: true, symbolSize: 7, lineStyle: { width: 2 }, color: SERIES[mode][0],
          tooltip: { valueFormatter: (v: number) => fmt.n(v, 3) } },
        { type: "bar", name: "False operations", yAxisIndex: 1, data: pts.map((q) => q.false_incident_ops), barMaxWidth: 14, itemStyle: { borderRadius: [3, 3, 0, 0], opacity: 0.55 }, color: SERIES[mode][2] },
      ],
    };
  };
  const charts = useMemo(() => s?.curves ? {
    loss1: curve("push loss, 1 attempt", "push loss (1 attempt)"),
    loss3: curve("push loss, 3 attempts", "push loss (3 attempts)"),
    gis: curve("GIS error", "GIS error (share of meters mis-mapped)"),
    up: curve("p_upstream", "p_upstream"),
  } : null, [s, mode]);

  return (
    <>
      <PageHead title="LV outage location"
        sub={<>Naming the operated low-voltage fuse or incomer, and its phase, from the consumer meters' Last Gasp pushes. Phase 3, dataset v2 only. <Badge d={s} /></>} />
      <Explain
        lead="When a fuse in a street pillar blows, the homes behind it lose supply but the transformer meter stays energised, so the transformer meter cannot say anything happened. Smart meters in those homes send a Last Gasp message as their supply fails. The engine groups those messages and names the device that operated (a circuit fuse or a pillar incomer) and, for a single-phase operation, its phase."
        how={[
          "An LV overlay adds BSES feeder pillars with IS 13703 fuses to the 13 transformers: 102 outgoing circuits and 25 incomer devices. It is a protection and mapping topology only; it carries no current.",
          "The engine groups Last Gasp pushes that arrive within a 30 s window.",
          "It maps each meter to a circuit through the utility's GIS records (which do not hold the phase, and whose error is swept).",
          "It names the lowest device whose meters went dark: transformer, incomer, circuit, or circuit plus phase.",
          "It is compared with two baselines: the transformer meter alone, and customers phoning in.",
        ]}
        tested="An event set of 1,800 LV outage draws, 100 transformer failures and the 200 HV events was split in two before any engine run. Settings and phase groups were tuned on one half and frozen with a pre-registration; the test half was opened once. All 49 pre-registered sweep members are reported."
        limits={s?.caveats ?? []}
        terms={[
          ["Last Gasp", "The message a smart meter sends with its last stored energy when its supply fails."],
          ["Primary accuracy", "Share of LV-protection outages where the engine names the operated device and its phase exactly."],
          ["Operation precision", "Of the operations the engine reports, how many really happened. Reported beside the primary accuracy."],
          ["GIS error", "The share of meters the utility's records place on the wrong circuit."],
          ["p_upstream", "The chance that an upstream device operates instead of the expected one (selectivity sweep)."],
        ]}
      />

      <Gate s={sum} h={84}>
        {(d) => (
          <Record>
            On the LV fuse overlay the engine names the operated device and its phase in <b>{d.nominal.engine.primary_accuracy.k} of {d.nominal.engine.primary_accuracy.n}</b> LV-protection outages,
            {" "}<b>{fmt.n(d.nominal.engine.primary_accuracy.p, 3)} {ci(d.nominal.engine.primary_accuracy.lo, d.nominal.engine.primary_accuracy.hi)}</b>.
            {" "}<b>Operation precision, quoted with it:</b> it predicted {fmt.int(d.nominal.predicted_ops)} operations at the nominal member, of which <b>{d.nominal.false_incident_ops} are false</b>.
            {" "}The DT meter alone scores {fmt.n(d.nominal.dt_baseline.primary_accuracy.p, 0)} on this measure by construction; customer calls score {fmt.n(d.nominal.call_baseline.primary_accuracy.p, 3)}.
          </Record>
        )}
      </Gate>

      <Gate s={sum} h={84}>
        {(d) => (
          <div className="kpis">
            <Kpi label="Primary accuracy (device + phase)" value={fmt.n(d.nominal.engine.primary_accuracy.p, 3)} sub={kn(d.nominal.engine.primary_accuracy)} />
            <Kpi label="Operations predicted / false" value={`${fmt.int(d.nominal.predicted_ops)} / ${d.nominal.false_incident_ops}`} sub="nominal member: 5 % GIS error, no push loss" />
            <Kpi label="Engine − calls, primary" value={sgn(d.nominal.engine_vs_calls_accuracy_primary?.point, 3)}
              sub={`${ci(d.nominal.engine_vs_calls_accuracy_primary?.ci95?.[0], d.nominal.engine_vs_calls_accuracy_primary?.ci95?.[1])}, paired over ${d.nominal.engine_vs_calls_accuracy_primary?.n_items} outages`} />
            <Kpi label="Transformer failures, device right" value={`${d.nominal.engine.dt_accuracy.k}/${d.nominal.engine.dt_accuracy.n}`} sub={`calls ${d.nominal.call_baseline.dt_accuracy.k}/${d.nominal.call_baseline.dt_accuracy.n}`} />
            <Kpi label="Time to locate, median" value={fmt.n(d.nominal.engine.time_to_locate_s_correct.median, 0)} unit="s"
              sub={`calls ${fmt.n(d.nominal.call_baseline.time_to_locate_s_correct.median, 0)} s (unsourced call model; no jitter at nominal)`} />
          </div>
        )}
      </Gate>
      <Gate s={sum} h={20}>{(d) => <Source d={d} />}</Gate>

      <Gate s={sum}>
        {(d) => (
          <div className="grid g2">
            <Card title="Hierarchical accuracy against the baselines" sub={`Nominal member, test half, n = ${d.nominal.engine.n_lv_protection} LV-protection outages. Wilson 95 % intervals.`}>
              <div className="tablewrap"><table>
                <thead><tr><th>Level</th>{WHO.map(([k, l]) => <th key={k} className="num">{l}</th>)}</tr></thead>
                <tbody>
                  {LEVELS.map(([k, l]) => (
                    <tr key={k} className={k === "phase" ? "total" : undefined}><td>{k === "phase" ? <b>{l}</b> : l}</td>
                      {WHO.map(([w]) => { const x = d.nominal[w]?.hierarchical?.[k]; return <td key={w} className="num">{x ? <>{fmt.n(x.p, 3)} <small className="ci">{ci(x.lo, x.hi)}</small></> : "–"}</td>; })}</tr>
                  ))}
                  <tr><td>Extent, mean Jaccard</td>{WHO.map(([w]) => { const x = d.nominal[w]?.extent_jaccard_mean; return <td key={w} className="num">{x ? <>{fmt.n(x.point, 3)} <small className="ci">{ci(x.ci95[0], x.ci95[1])}</small></> : "–"}</td>; })}</tr>
                  <tr><td>Feeder outages recognised</td>{WHO.map(([w]) => { const x = d.nominal[w]?.feeder_accuracy; return <td key={w} className="num">{x ? `${x.k}/${x.n}` : "–"}</td>; })}</tr>
                </tbody>
              </table></div>
              <p className="note">The DT meter scores 1.000 at transformer level and 0 below it by construction: it cannot see an LV device. Paired with calls on the same outages, circuit level: {sgn(d.nominal.engine_vs_calls_accuracy_circuit?.point)} {ci(d.nominal.engine_vs_calls_accuracy_circuit?.ci95?.[0], d.nominal.engine_vs_calls_accuracy_circuit?.ci95?.[1])}; median time {sgn(d.nominal.time_vs_calls_circuit?.median_diff_s, 0)} s {ci(d.nominal.time_vs_calls_circuit?.median_diff_ci95?.[0], d.nominal.time_vs_calls_circuit?.median_diff_ci95?.[1], 0)} on the {d.nominal.time_vs_calls_circuit?.n} outages both locate. The time advantage rests on an unsourced call model.</p>
            </Card>
            <Card title="Groups-off ablation (descriptive, no claim)" sub={d.ablation_no_groups.label}>
              <div className="kpis">
                <Kpi label="Primary, groups off" value={fmt.n(d.ablation_no_groups.primary_accuracy.p, 3)} sub={kn(d.ablation_no_groups.primary_accuracy)} />
                <Kpi label="Groups on − off" value={sgn(d.ablation_no_groups.groups_vs_no_groups_primary?.point)}
                  sub={`${ci(d.ablation_no_groups.groups_vs_no_groups_primary?.ci95?.[0], d.ablation_no_groups.groups_vs_no_groups_primary?.ci95?.[1])}; McNemar ${d.ablation_no_groups.groups_vs_no_groups_primary?.mcnemar?.b}/${d.ablation_no_groups.groups_vs_no_groups_primary?.mcnemar?.c}`} />
              </div>
              <p className="note">The phase groups were learned and scored on the same tune half, so tuning could not show that they hurt out of sample. The frozen engine (groups on, {fmt.n(d.nominal.engine.primary_accuracy.p, 3)}) stays the result of record.</p>
              <p className="note">Frozen settings: window {d.frozen.window_s} s, θ_full {d.frozen.theta_full}, θ_part {d.frozen.theta_part}, groups {d.frozen.use_groups ? "on" : "off"}.</p>
            </Card>
          </div>
        )}
      </Gate>

      <Card title="Robustness: primary accuracy and false operations across the sweeps" sub="Each point is one pre-registered sweep member on the test half; the bars are the false operations it reported. False operations follow the GIS error almost one for one, and with 3 push attempts the retries land outside the 30 s window.">
        <Gate s={sum}>
          {() => (
            <div className="grid g2">
              <Chart mode={mode} option={charts?.loss1} className="chart" ariaLabel="Primary accuracy against push loss, one attempt" />
              <Chart mode={mode} option={charts?.loss3} className="chart" ariaLabel="Primary accuracy against push loss, three attempts" />
              <Chart mode={mode} option={charts?.gis} className="chart" ariaLabel="Primary accuracy against GIS error" />
              <Chart mode={mode} option={charts?.up} className="chart" ariaLabel="Primary accuracy against p_upstream" />
            </div>
          )}
        </Gate>
      </Card>
    </>
  );
}
