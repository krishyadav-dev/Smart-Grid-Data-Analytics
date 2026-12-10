import { useMemo, useState } from "react";
import type { Ctx } from "../App";
import { dayLabel, fmt, monthAxis, useApi, type Json } from "../api";
import Chart from "../components/Chart";
import { Badge, Card, ci, Gate, Kpi, PageHead, Pill, Explain, Record, Source, Superseded } from "../components/ui";
import { BLUE_RAMP, CHROME, SERIES } from "../theme";

const MODELS: [string, string][] = [["persistence", "Persistence"], ["seasonal_naive", "Seasonal naive"], ["lstm", "LSTM (3-seed mean)"]];
const ALL_MODELS: [string, string][] = [...MODELS, ["lstm_no_temp", "LSTM without temperature (ablation)"]];
const sgn = (v?: number | null, d = 3) => (v == null ? "–" : `${v >= 0 ? "+" : ""}${v.toFixed(d)}`);
const diff = (x?: Json, d = 3) => (x ? `${sgn(x.point, d)} ${ci(x.ci95[0], x.ci95[1], d)}` : "–");

export default function Thermal({ mode, meta }: Ctx) {
  const sum = useApi("/api/results/thermal");
  const daily = useApi("/api/results/thermal/daily");
  const [dt, setDt] = useState("dt_634_1");
  const [day, setDay] = useState<string | null>(null);
  const c = CHROME[mode];
  const S = SERIES[mode];
  const d: Json = daily.data;
  const s: Json = sum.data;

  const peakDay = useMemo(() => {
    if (!d?.available) return null;
    const v: number[] = d.theta_h_max_c[dt];
    return d.days[v.indexOf(Math.max(...v))];
  }, [d, dt]);
  const shownDay = day ?? peakDay ?? "2024-06-25";
  const dayData = useApi(`/api/results/thermal/day/${shownDay}`);

  const heat = useMemo(() => {
    if (!d?.available) return null;
    const data: [number, number, number | null][] = [];
    d.dts.forEach((k: string, y: number) => d.theta_h_max_c[k].forEach((v: number | null, x: number) => data.push([x, y, v])));
    return {
      grid: { left: 70, right: 16, top: 8, bottom: 56 },
      tooltip: { formatter: (q: Json) => `${d.dts[q.value[1]]}, ${dayLabel(d.days[q.value[0]])}<br/>hot-spot max <b>${fmt.n(q.value[2], 1)} °C</b>` },
      xAxis: { ...monthAxis(d.days), splitArea: { show: false } },
      yAxis: { type: "category", data: d.dts, inverse: true, splitLine: { show: false } },
      visualMap: { min: 20, max: 100, calculable: false, orient: "horizontal", left: "center", bottom: 0, itemWidth: 10, itemHeight: 160,
        text: ["100 °C", "20 °C"], textStyle: { color: c.muted, fontSize: 11 }, inRange: { color: BLUE_RAMP } },
      series: [{ type: "heatmap", data, progressive: 0, emphasis: { itemStyle: { borderColor: c.ink, borderWidth: 1 } } }],
    };
  }, [d, mode]);

  const traj = useMemo(() => {
    const x: Json = dayData.data;
    if (!x?.available) return null;
    const series: Json[] = [{ type: "line", name: "Reference (metered load)", data: x.theta_h_c[dt], showSymbol: false, lineStyle: { width: 2.5 }, color: S[0], z: 3 }];
    if (x.forecast) MODELS.forEach(([m, label], i) => series.push({ type: "line", name: label, data: x.forecast[m][dt], showSymbol: false, lineStyle: { width: 1.5 }, color: S[i + 1] }));
    series[0].markLine = { silent: true, symbol: "none", data: [{ yAxis: 98, label: { formatter: "98 °C", color: c.muted, fontSize: 10 }, lineStyle: { color: "#d03b3b", width: 1, type: "solid" } }] };
    return {
      grid: { left: 44, right: 40, top: 52, bottom: 28 },
      legend: {},
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${fmt.n(v, 1)} °C` },
      xAxis: { type: "category", data: x.times, axisLabel: { interval: 15 } },
      yAxis: { type: "value", name: "°C", scale: true, max: (v: Json) => Math.max(100, Math.ceil(v.max / 5) * 5) },
      series,
    };
  }, [dayData.data, dt, mode]);

  const ambient = useMemo(() => {
    const x: Json = dayData.data;
    if (!x?.available || !x.ambient_c) return null;
    return {
      grid: { left: 44, right: 16, top: 16, bottom: 28 },
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${fmt.n(v, 1)} °C` },
      xAxis: { type: "category", data: x.times, axisLabel: { interval: 15 } },
      yAxis: { type: "value", name: "°C", scale: true },
      series: [{ type: "line", name: "Ambient (ERA5)", data: x.ambient_c, showSymbol: false, lineStyle: { width: 2 }, color: S[1] }],
    };
  }, [dayData.data, mode]);

  const rmse = (m: string, h: string) => s?.models?.[m]?.hot_spot_pooled?.[h]?.rmse;
  const boot = s?.bootstrap?.rmse_persistence_minus_lstm_k;
  const lol = useMemo(() => {
    if (!d?.available) return null;
    const tot = d.dts.map((k: string) => (d.loss_of_life_h[k] as number[]).reduce((a, b) => a + (b ?? 0), 0));
    return {
      grid: { left: 70, right: 24, top: 8, bottom: 28 },
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${fmt.n(v, 0)} h` },
      xAxis: { type: "value", name: "loss of life (hours)" },
      yAxis: { type: "category", data: d.dts, inverse: true, splitLine: { show: false } },
      series: [{ type: "bar", name: "Loss of life 2024", data: tot, barMaxWidth: 12, itemStyle: { borderRadius: [0, 4, 4, 0] }, color: S[0] }],
    };
  }, [d, mode]);

  return (
    <>
      <PageHead title="Transformer thermal"
        sub={<>IS 2026-7 hot-spot and top-oil model driven by the metered DT load and ERA5 ambient air temperature, plus a day-ahead load forecast turned into a hot-spot forecast. <Badge d={s} /></>} />
      <Explain
        lead="A distribution transformer heats up as it carries load, and the hottest point inside its winding, the hot-spot, decides how fast its insulation ages. Nobody measures that point directly on a transformer of this size, so it is calculated from the load the meter records and the outside air temperature. This section shows that calculated temperature for all 13 transformers through 2024, how much life each one used up, and whether tomorrow's hot-spot can be forecast."
        how={[
          "The transformer meter gives the load every 15 minutes; weather data (ERA5) gives the air temperature for Delhi.",
          "The thermal model of the standard IS 2026-7 (the same as IEC 60076-7) turns load and air temperature into oil temperature and hot-spot temperature, step by step through the year.",
          "The hot-spot temperature gives the ageing rate: at 98 °C the insulation ages at its normal rate, and the rate doubles for about every 6 °C above that.",
          "Forecast: a neural network (LSTM) predicts the next day's load; the same thermal model turns that into a hot-spot forecast.",
          "The forecast is compared with two simple rules: “tomorrow equals today” (persistence) and “tomorrow equals the same day last week” (seasonal naive).",
        ]}
        tested="The thermal model is first checked against the worked example in Annex E of the standard. The LSTM size was selected on April (candidates with any diverged seed were not selectable), then the forecast was tested once on 244 forecast days (May to December, monthly retrains, three seeds) for each of the 13 transformers. A second LSTM without the temperature input is the ablation."
        limits={[
          "The hot-spot is a calculated value from a standard model with typical transformer constants. It is not a measurement.",
          "Compare the forecast with persistence, not with zero: “tomorrow equals today” is already a strong rule, and the gain over it is the honest figure.",
          "Dataset v2 has no hot-spot event (no DT-day above 98 °C), so the forecast changes no alarm, lead time or loading decision: its operational value is untested.",
          "The temperature input adds nothing: the LSTM without it is not worse.",
          "Ageing uses the standard's formula for ordinary insulation paper; real units differ with age, oil condition and cooling.",
        ]}
        terms={[
          ["Hot-spot", "The hottest point of the transformer winding. It sets the insulation's ageing rate."],
          ["Top-oil", "The temperature of the oil at the top of the tank, the intermediate value in the model."],
          ["Loss of life", "Hours of insulation life used. One hour at 98 °C uses one hour; hotter uses more."],
          ["RMSE", "Root mean square error: the typical size of the forecast error, here in kelvin (same step as °C)."],
          ["Persistence", "The simplest forecast: tomorrow's curve is today's curve."],
          ["LSTM", "A type of neural network suited to sequences such as load curves."],
          ["ERA5", "A public hourly weather record from the European weather centre."],
        ]}
      />
      <Gate s={sum} h={84}>
        {(t) => (
          <Record>
            The day-ahead LSTM hot-spot forecast is <b>{diff(t.bootstrap?.rmse_persistence_minus_lstm_k)} K better than persistence</b> on a {fmt.n(rmse("persistence", "all_96"), 3)} K error (LSTM {fmt.n(rmse("lstm", "all_96"), 3)} K, all 96 steps):
            a small, statistically clear gain that <b>changes no operational decision</b> (dataset v2 has {t.reference.main.event_dt_days_total?.["2024"]?.["98"]} hot-spot events; peak {fmt.n(t.reference.main.peak_theta_h?.value_c, 2)} °C),
            and <b>the temperature input adds nothing</b> (without it − with it: {diff(t.bootstrap?.rmse_lstm_no_temp_minus_lstm_k)} K).
          </Record>
        )}
      </Gate>

      <Gate s={sum} h={84}>
        {(t) => (
          <div className="kpis">
            <Kpi label="Annex E acceptance" value={t.acceptance.passes ? <Pill status="good">Pass</Pill> : <Pill status="critical">Fail</Pill>}
              sub={`θh(30 min) ${fmt.n(t.acceptance.result?.theta_h_c?.["30"], 2)} °C vs ${t.acceptance.expected_theta_h_c?.["30"]}`} />
            <Kpi label="Peak hot-spot 2024" value={fmt.n(t.reference.main.peak_theta_h?.value_c, 1)} unit="°C"
              sub={`${t.reference.main.peak_theta_h?.dt} at ${String(t.reference.main.peak_theta_h?.at_step).slice(0, 16)}`} />
            <Kpi label="DT-days above 98 / 120 / 140 °C" value={`${t.reference.main.event_dt_days_total?.["2024"]?.["98"] ?? "–"} / ${t.reference.main.event_dt_days_total?.["2024"]?.["120"] ?? "–"} / ${t.reference.main.event_dt_days_total?.["2024"]?.["140"] ?? "–"}`} />
            <Kpi label="Hot-spot RMSE, all 96 steps" value={fmt.n(rmse("lstm", "all_96"), 3)} unit="K" sub={`LSTM; persistence ${fmt.n(rmse("persistence", "all_96"), 3)} K`} />
            <Kpi label="Persistence − LSTM RMSE" value={sgn(boot?.point, 3)} unit="K"
              sub={boot ? `95 % CI ${ci(boot.ci95[0], boot.ci95[1])}: LSTM ${boot.lstm_better ? "better" : "not better"}` : undefined} />
          </div>
        )}
      </Gate>
      <Gate s={sum} h={20}>{(t) => <Source d={t} />}</Gate>

      <Card title="Daily maximum hot-spot, every DT, 2024" sub="Click a cell to open that DT and day below.">
        <Gate s={daily}>
          {() => <Chart mode={mode} option={heat} className="chart" ariaLabel="Heatmap of daily max hot-spot per DT"
            onClick={(q) => { if (q?.value) { setDt(d.dts[q.value[1]]); setDay(d.days[q.value[0]]); } }} />}
        </Gate>
      </Card>

      <div className="grid g3">
        <Card className="span2" title={`${dt}, ${dayLabel(shownDay)}`}
          sub={dayData.data?.forecast ? dayData.data.forecast_note : "Reference trajectory. Forecasts exist for test origins 1 May – 30 Dec."}
          right={<div className="toolbar">
            <select className="select" value={dt} onChange={(e) => setDt(e.target.value)} aria-label="Transformer">
              {meta.meters.filter((x: Json) => x.role === "dt").map((x: Json) => <option key={x.load_id}>{x.load_id}</option>)}
            </select>
            <input className="select" type="date" min="2024-01-01" max="2024-12-31" value={shownDay} onChange={(e) => e.target.value && setDay(e.target.value)} aria-label="Day" />
          </div>}>
          <Gate s={dayData}>{() => <Chart mode={mode} option={traj} className="chart tall" ariaLabel="Hot-spot trajectory with forecasts" />}</Gate>
          <div className="honesty">{s?.result_of_record}</div>
        </Card>
        <div className="grid" style={{ alignContent: "start" }}>
          <Card title="Ambient air, same day" sub="ERA5 2 m temperature, 28.6 N 77.2 E (IST)">
            <Gate s={dayData}>{() => ambient ? <Chart mode={mode} option={ambient} className="chart short" ariaLabel="Ambient temperature" /> : <div className="empty">ERA5 file not present.</div>}</Gate>
          </Card>
          <Card title="Hot-spot forecast RMSE" sub="Pooled over 244 test origins and 13 DTs (K)">
            <Gate s={sum}>
              {(t) => (
                <>
                  <table>
                    <thead><tr><th>Model</th><th className="num">1 h</th><th className="num">6 h</th><th className="num">24 h</th><th className="num">all 96</th></tr></thead>
                    <tbody>
                      {ALL_MODELS.map(([m, label]) => (
                        <tr key={m}><td>{label}</td>{["1h", "6h", "24h", "all_96"].map((h) => <td key={h} className="num">{fmt.n(rmse(m, h), 3)}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                  <table>
                    <thead><tr><th>Paired bootstrap over 244 days (K)</th><th className="num">Difference</th></tr></thead>
                    <tbody>
                      <tr><td>Persistence − LSTM</td><td className="num">{diff(t.bootstrap?.rmse_persistence_minus_lstm_k)}</td></tr>
                      <tr><td>Seasonal naive − LSTM</td><td className="num">{diff(t.bootstrap?.rmse_seasonal_naive_minus_lstm_k)}</td></tr>
                      <tr><td>LSTM without temperature − LSTM</td><td className="num">{diff(t.bootstrap?.rmse_lstm_no_temp_minus_lstm_k)}</td></tr>
                    </tbody>
                  </table>
                  <p className="note">Selected size: {t.selection?.chosen}; {t.selection?.diverged} seeds diverged in selection.</p>
                </>
              )}
            </Gate>
          </Card>
        </div>
      </div>

      <Card title="Loss of life, 2024" sub="IS 2026-7 ageing hours per DT, summed over the year (reference trajectory).">
        <Gate s={daily}>{() => <Chart mode={mode} option={lol} className="chart" ariaLabel="Loss of life per DT" />}</Gate>
        {d?.available && <Source d={d}>{d.from_extract && <> (extract <code>{d.from_extract}</code>)</>}</Source>}
      </Card>

      <Gate s={sum} h={20}>
        {(t) => t.v1 && (
          <Superseded d={t.v1} title="Dataset v1 comparison">
            <div className="tablewrap"><table>
              <thead><tr><th>Metric (all 96 steps, main parameter set)</th><th className="num">Dataset v2 (final)</th><th className="num">Dataset v1 (superseded)</th></tr></thead>
              <tbody>
                <tr><td>Persistence RMSE / LSTM RMSE</td><td className="num">{fmt.n(rmse("persistence", "all_96"), 3)} / {fmt.n(rmse("lstm", "all_96"), 3)} K</td>
                  <td className="num">{fmt.n(t.v1.models.persistence.hot_spot_pooled.all_96?.rmse, 3)} / {fmt.n(t.v1.models.lstm.hot_spot_pooled.all_96?.rmse, 3)} K</td></tr>
                <tr><td>Persistence − LSTM</td><td className="num">{diff(t.bootstrap?.rmse_persistence_minus_lstm_k)}</td><td className="num">{diff(t.v1.bootstrap?.rmse_persistence_minus_lstm_k)}</td></tr>
                <tr><td>Seasonal naive − LSTM</td><td className="num">{diff(t.bootstrap?.rmse_seasonal_naive_minus_lstm_k)}</td><td className="num">{diff(t.v1.bootstrap?.rmse_seasonal_naive_minus_lstm_k)}</td></tr>
                <tr><td>Hot-spot events at 98 °C, main / table E.1</td><td className="num">{t.reference.main.event_dt_days_total?.["2024"]?.["98"]} / {t.reference.table_e1?.event_dt_days_total?.["2024"]?.["98"]}</td>
                  <td className="num">{t.v1.reference.main.event_dt_days_total?.["2024"]?.["98"]} / {t.v1.reference.table_e1?.event_dt_days_total?.["2024"]?.["98"]}</td></tr>
                <tr><td>Peak hot spot</td><td className="num">{fmt.n(t.reference.main.peak_theta_h?.value_c, 2)} °C</td><td className="num">{fmt.n(t.v1.reference.main.peak_theta_h?.value_c, 2)} °C</td></tr>
              </tbody>
            </table></div>
            <p className="note">On v1 the LSTM did not beat persistence (the interval contains zero). The daily heatmap and trajectories above are dataset v2.</p>
          </Superseded>
        )}
      </Gate>
    </>
  );
}
