import { useMemo, useState } from "react";
import type { Ctx } from "../App";
import { fmt, monthAxis, p, useApi, type Json } from "../api";
import Chart from "../components/Chart";
import { Badge, Card, ci, Explain, Gate, Kpi, PageHead, Pill, Record, Source, Superseded } from "../components/ui";
import { CHROME, SERIES } from "../theme";

const sgn = (v?: number | null, d = 3) => (v == null ? "–" : `${v >= 0 ? "+" : ""}${v.toFixed(d)}`);
const pm = (x?: Json, d = 3) => (x ? `${sgn(x.point, d)} ${ci(x.ci95?.[0], x.ci95?.[1], d)}` : "–");
const pt = (x?: Json, d = 3) => (x ? `${x.point.toFixed(d)} ${ci(x.ci95?.[0], x.ci95?.[1], d)}` : "–");
const n3 = (v?: number | null) => (v == null ? "–" : v.toFixed(3));
const ATTACK: Record<string, string> = { h1: "h1", h2: "h2", h3: "h3", h4: "h4", h5: "h5 (tariff shift)", h6: "h6 (tariff shift)" };

export default function Theft({ mode, meta }: Ctx) {
  const sum = useApi("/api/results/theft");
  const daily = useApi("/api/results/theft/dt-daily");
  const [dt, setDt] = useState("dt_634_1");
  const insp = useApi(`/api/results/theft/inspection?dt=${dt}&limit=25`);
  const c = CHROME[mode];
  const S = SERIES[mode];
  const s: Json = sum.data;
  const d: Json = daily.data;
  const ins: Json = insp.data;
  const b: Json = s?.balance;
  const st5: Json = s?.stage5;
  const p4: Json = s?.phase4b;

  const sankey = useMemo(() => {
    if (!b?.worked_example) return null;
    const w = b.worked_example;
    const root = "Unbilled (head − billed)";
    const nodes = [root, "Line losses (est.)", "DT losses (est.)", "Offline (est.)", "Head-netted estimate"];
    const vals = [w.technical_losses_lines, w.technical_losses_dts, w.offline, w.netted_estimate];
    const col = [S[0], c.axis, c.axis, S[3], S[1]];
    return {
      tooltip: { trigger: "item", valueFormatter: (v: number) => `${fmt.n(v, 1)} MWh` },
      series: [{
        type: "sankey", left: 150, right: 190, top: 12, bottom: 12, nodeWidth: 12, nodeGap: 18, draggable: false,
        layoutIterations: 0,
        data: nodes.map((n, i) => ({ name: n, itemStyle: { color: col[i], borderWidth: 0 }, label: i === 0 ? { position: "left" } : undefined })),
        links: vals.map((v, i) => ({ source: root, target: nodes[i + 1], value: v })),
        lineStyle: { color: "target", opacity: 0.3, curveness: 0.5 },
        label: { color: c.ink, fontSize: 12, formatter: (q: Json) => `${q.name}\n${fmt.n(q.value, 0)} MWh` },
        emphasis: { focus: "adjacency" },
      }],
    };
  }, [b, mode]);

  const dtChart = useMemo(() => {
    if (!d?.available) return null;
    const series: Json[] = [
      { type: "line", name: "Engine estimate (netted, λ = 0)", data: d.estimate_kwh[dt], showSymbol: false, lineStyle: { width: 2 }, color: S[0],
        markArea: { silent: true, itemStyle: { color: "rgba(11,11,11,0.035)" },
          label: { show: true, position: "insideTopLeft", color: c.muted, fontSize: 10, formatter: "test window (scored once)" },
          data: [[{ xAxis: d.test_window[0] }, { xAxis: d.test_window[1] }]] } },
    ];
    if (d.truth_available) series.push({ type: "line", name: "True energy theft h1–h4 (evaluation only)", data: d.true_theft_kwh[dt], showSymbol: false, lineStyle: { width: 2 }, color: S[1] });
    return {
      grid: { left: 48, right: 12, top: 32, bottom: 28 },
      legend: {},
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${fmt.n(v, 1)} kWh` },
      xAxis: monthAxis(d.days),
      yAxis: { type: "value", name: "kWh/day" },
      series,
    };
  }, [d, dt, mode]);

  const lambda = useMemo(() => {
    if (!b?.lambda_sweep_dt) return null;
    const ks = Object.keys(b.lambda_sweep_dt);
    return {
      grid: { left: 52, right: 12, top: 16, bottom: 36 },
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${fmt.n(v, 1)} kWh` },
      xAxis: { type: "category", data: ks, name: "assumed λ (true λ = 0)", nameLocation: "middle", nameGap: 24 },
      yAxis: { type: "value", name: "bias, kWh per DT-day" },
      series: [{ type: "bar", name: "Bias", data: ks.map((k) => b.lambda_sweep_dt[k].bias_kwh), barMaxWidth: 26, itemStyle: { borderRadius: 4 }, color: S[0] }],
    };
  }, [b, mode]);

  const drift = useMemo(() => {
    const m = st5?.drift_honest_flag_share_by_month?.update;
    if (!m) return null;
    const ks = Object.keys(m).sort((a, z) => Number(a) - Number(z));
    return {
      grid: { left: 48, right: 12, top: 16, bottom: 28 },
      tooltip: { trigger: "axis", valueFormatter: (v: number) => fmt.pct(v, 1) },
      xAxis: { type: "category", data: ks.map((k) => ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(k) - 1]) },
      yAxis: { type: "value", axisLabel: { formatter: (v: number) => `${Math.round(v * 100)}%` } },
      series: [{ type: "bar", name: "Honest days flagged", data: ks.map((k) => m[k].p), barMaxWidth: 18, itemStyle: { borderRadius: [4, 4, 0, 0] }, color: S[0] }],
    };
  }, [st5, mode]);

  return (
    <>
      <PageHead title="Energy balance and theft"
        sub={<>Energy balances at feeder and transformer level, the Stage 5 per-household detector and the Phase 4b method of record, on dataset v2. <Badge d={s} /></>} />
      <Explain
        lead="Some energy that leaves the substation is never billed. Part of that is ordinary loss in wires and transformers; the rest is theft, for example a tampered or bypassed meter. This section does two separate jobs: it estimates how much energy is stolen and under which transformer, and it ranks individual households so that inspectors know where to go first."
        how={[
          "Energy balance: energy at the substation and at each of the 13 transformer meters is compared with the sum of the consumer meters below it. The estimated technical loss and the offline meters are subtracted; what remains is the theft estimate, per transformer and per day.",
          "Stage 5 detector (Jokar method): a classifier learns each household's normal daily curves and the known tampering patterns, flags days that look tampered and is retrained every month.",
          "Phase 4b method C1: a step in a household's daily energy relative to its transformer peers (households built from the same real source household are excluded), scored over the whole test window.",
          "Second check (Zheng method): a neural network from the literature, run on a public data set from China with real theft labels. It was not re-run on dataset v2.",
        ]}
        tested="Stage 5 was tuned on January to June and tested once on July to December. Phase 4b drew and sealed a new theft injection (injection 3) before any development, selected C1 out of sample on the development draw, froze it with a pre-registration, and opened the injection 3 labels once. For each tampering pattern the detectors are trained without that pattern (leave one attack out). Intervals: cluster bootstrap over the 56 real source households."
        limits={[
          "A ranked list is an order to inspect in, not proof. Read the precision at the 1 % budget before the list.",
          "Theft is simulated with six tampering patterns from the literature (Jokar h1 to h6) on loads built from 56 real Pune households. It says nothing about real theft in Delhi.",
          "The low-voltage wires are not modelled, so their loss (λ) can only be swept, never tuned.",
          "Patterns h5 and h6 only shift use to cheaper hours; they steal no energy, so the balance and C1 cannot see them.",
        ]}
        terms={[
          ["Energy balance", "Energy in minus energy out over the same period. A gap that loss does not explain points to theft."],
          ["λ (lambda)", "The assumed share of energy lost in the low-voltage wires."],
          ["AP", "Average precision: the area under the precision-recall curve of a ranking. The share of thieves (prevalence, about 0.0125) is what a random ranking scores."],
          ["Macro / pooled", "Macro averages the per-attack results; pooled counts every flag once. Both are shown."],
          ["1 % monthly budget", "Inspect the top 1 % of households each month; precision is the share of those inspections that find a thief."],
          ["h1 to h6", "Six ways of falsifying readings: h1 to h4 under-report energy, h5 and h6 move use to cheaper hours."],
        ]}
      />

      {/* ------------------------------------------------ Phase 4b: the theft result of record */}
      <Gate s={sum} h={84}>
        {() => p4 && (
          <Record>
            Phase 4b method C1 against the frozen Stage 5 detector on injection 3: <b>ranking improved</b> (macro AP {n3(p4.method.average_precision)} against {n3(p4.baseline.average_precision)}, {pm(p4.minus_baseline.macro_average_precision)}),
            {" "}<b>but there is no gain at the 1 % monthly operating point</b> (precision {n3(p4.method.precision_at_1pct)} against {n3(p4.baseline.precision_at_1pct)})
            {" "}<b>and the method finds half as many distinct thieves</b> ({p4.method.pooled.thieves_found} against {p4.baseline.pooled.thieves_found}).
            <ul>
              <li>The balance-based candidates lost in development; consumer-level detection here gains nothing from the DT meter.</li>
              <li>C1 cannot see h5 and h6 (tariff shift); those need the Stage 5 detector. The deployed design runs both detectors side by side, C1 for h1–h4 and Stage 5 for h5–h6. <b>No combined score is claimed</b> or tested.</li>
            </ul>
          </Record>
        )}
      </Gate>

      <Gate s={sum}>
        {() => p4 && (
          <Card title="Phase 4b method C1 against the Stage 5 baseline (injection 3, h1–h4)" sub={p4.label}>
            <div className="tablewrap"><table>
              <thead><tr><th>Metric</th><th className="num">C1 (method)</th><th className="num">Stage 5 (baseline)</th><th className="num">C1 − baseline</th></tr></thead>
              <tbody>
                <tr><td><b>Macro AP</b></td><td className="num">{n3(p4.method.average_precision)} <small className="ci">{ci(p4.method.ci95.macro_average_precision[0], p4.method.ci95.macro_average_precision[1])}</small></td>
                  <td className="num">{n3(p4.baseline.average_precision)} <small className="ci">{ci(p4.baseline.ci95.macro_average_precision[0], p4.baseline.ci95.macro_average_precision[1])}</small></td>
                  <td className="num"><b>{pm(p4.minus_baseline.macro_average_precision)}</b></td></tr>
                <tr><td><b>Precision at the 1 % monthly budget</b>, macro</td><td className="num">{n3(p4.method.precision_at_1pct)} <small className="ci">{ci(p4.method.ci95.macro_precision_at_1pct[0], p4.method.ci95.macro_precision_at_1pct[1])}</small></td>
                  <td className="num">{n3(p4.baseline.precision_at_1pct)} <small className="ci">{ci(p4.baseline.ci95.macro_precision_at_1pct[0], p4.baseline.ci95.macro_precision_at_1pct[1])}</small></td>
                  <td className="num">{pm(p4.minus_baseline.macro_precision_at_1pct)}</td></tr>
                <tr><td><b>Distinct thieves found</b> at 1 %</td><td className="num"><b>{p4.method.pooled.thieves_found}</b></td><td className="num"><b>{p4.baseline.pooled.thieves_found}</b></td><td className="num">–</td></tr>
                <tr><td>Inspections per distinct thief</td><td className="num">{fmt.n(p4.method.pooled.inspections_per_thief_at_1pct, 1)} <small className="ci">{ci(p4.method.ci95.pooled_inspections_per_thief_at_1pct[0], p4.method.ci95.pooled_inspections_per_thief_at_1pct[1], 1)}</small></td>
                  <td className="num">{fmt.n(p4.baseline.pooled.inspections_per_thief_at_1pct, 1)} <small className="ci">{ci(p4.baseline.ci95.pooled_inspections_per_thief_at_1pct[0], p4.baseline.ci95.pooled_inspections_per_thief_at_1pct[1], 1)}</small></td><td className="num">–</td></tr>
                <tr><td>Recall at precision 0.5, macro</td><td className="num">{n3(p4.method["recall_at_precision_0.5"])}</td><td className="num">{n3(p4.baseline["recall_at_precision_0.5"])}</td><td className="num">{pm(p4.minus_baseline["macro_recall_at_precision_0.5"])}</td></tr>
                {p4.pooled_addendum && <tr><td>Pooled AP <small className="ci">after results, descriptive</small></td>
                  <td className="num">{pt(p4.pooled_addendum.pooled.average_precision.method)}</td><td className="num">{pt(p4.pooled_addendum.pooled.average_precision.baseline)}</td>
                  <td className="num">{pm(p4.pooled_addendum.pooled.average_precision.method_minus_baseline)}</td></tr>}
                <tr><td>Honest household-days on a list (C1) / honest days flagged (Stage 5)</td><td className="num">{fmt.pct(p(p4.method.pooled.honest_day_rate_at_1pct), 3)}</td><td className="num">{fmt.pct(p(p4.baseline.honest_day_flag_rate_definition_b), 2)}</td><td className="num">different definitions</td></tr>
              </tbody>
            </table></div>
            <div className="grid g2">
              <div className="tablewrap"><table>
                <thead><tr><th>Attack</th><th className="num">C1 AP</th><th className="num">Stage 5 AP</th></tr></thead>
                <tbody>
                  {Object.keys(p4.method_per_fold).map((f) => (
                    <tr key={f}><td>{f}</td><td className="num">{n3(p4.method_per_fold[f].average_precision)}</td><td className="num">{n3(p4.baseline_per_fold?.[f]?.average_precision)}</td></tr>
                  ))}
                  {p4.tariff_shift_h5_h6_ap && ["h5", "h6"].map((f) => (
                    <tr key={f}><td>{ATTACK[f]}</td><td className="num">{n3(p4.tariff_shift_h5_h6_ap.method[f])}</td><td className="num">{n3(p4.tariff_shift_h5_h6_ap.baseline[f])}</td></tr>
                  ))}
                </tbody>
              </table></div>
              <div>
                <p className="note">h2 is C1's weak attack; h5 and h6 are invisible to it. Selection estimate on the development draw (nested, out of sample): macro AP {n3(p4.nested_estimate_development.macro_ap)} {ci(p4.nested_estimate_development.macro_ap_ci95[0], p4.nested_estimate_development.macro_ap_ci95[1])}.</p>
                <p className="note">{p4.interval}.</p>
                <p className="note">{p4.headline_condition}</p>
                <p className="note">{p4.design_note}</p>
              </div>
            </div>
            <Source d={p4} />
          </Card>
        )}
      </Gate>

      {/* ------------------------------------------------ balances */}
      <Gate s={sum} h={84}>
        {() => (
          <div className="kpis">
            <Kpi label="Theft energy, 2024 (bottom-up)" value={fmt.n(b.annual_mwh.year.bottom_up_primary, 1)} unit="MWh"
              sub={`truth ${fmt.n(b.annual_mwh.year.true_energy_theft_h1_h4, 1)} MWh (evaluation only)`} />
            <Kpi label="Feeder-day bias, Jul–Dec" value={sgn(b.feeder.jul_dec_test.bottom_up_primary.bias_kwh, 2)} unit="kWh"
              sub={b.intervals ? `${ci(b.intervals.feeder_jul_dec.bias_kwh.ci95[0], b.intervals.feeder_jul_dec.bias_kwh.ci95[1], 2)}; MAE ${fmt.n(b.feeder.jul_dec_test.bottom_up_primary.mae_kwh, 2)} ${ci(b.intervals.feeder_jul_dec.mae_kwh.ci95[0], b.intervals.feeder_jul_dec.mae_kwh.ci95[1], 2)}` : undefined} />
            <Kpi label="DT-day bias, Jul–Dec, λ = 0" value={sgn(b.dt.jul_dec_test.netted_lambda_0.bias_kwh, 2)} unit="kWh"
              sub={b.intervals ? `${ci(b.intervals.dt_jul_dec.bias_kwh.ci95[0], b.intervals.dt_jul_dec.bias_kwh.ci95[1], 2)}; MAE ${fmt.n(b.dt.jul_dec_test.netted_lambda_0.mae_kwh, 2)} ${ci(b.intervals.dt_jul_dec.mae_kwh.ci95[0], b.intervals.dt_jul_dec.mae_kwh.ci95[1], 2)}; corr ${fmt.n(b.dt.jul_dec_test.netted_lambda_0.corr, 3)}` : undefined} />
            <Kpi label="Energy identity, Jul–Dec" value={b.energy_identity.closes ? "Closes" : "Open"}
              sub={`residual ${fmt.n(b.energy_identity.residual_kwh, 2)} kWh over ${fmt.int(b.energy_identity.steps)} steps`} />
          </div>
        )}
      </Gate>
      <Gate s={sum} h={20}>{() => <Source d={s}>{b?.intervals && <>; intervals <code>{b.intervals.source}</code> ({b.intervals.method})</>}</Source>}</Gate>

      <div className="grid g2">
        <Card title="Where the unbilled energy goes, 2024"
          sub={b ? `Head ${fmt.n(b.worked_example.head_energy, 0)} MWh, billed ${fmt.n(b.worked_example.household_metered, 0)} MWh. Head-side split before the head-gain correction; the bottom-up estimate of record is ${fmt.n(b.annual_mwh.year.bottom_up_primary, 1)} MWh against ${fmt.n(b.annual_mwh.year.true_energy_theft_h1_h4, 1)} MWh true (evaluation only).` : undefined}>
          <Gate s={sum}>{() => <Chart mode={mode} option={sankey} className="chart tall" ariaLabel="Energy flow from feeder head" />}</Gate>
        </Card>
        <Card title="Sensitivity to the assumed loss factor λ" sub="Bias of the DT-day estimate on the test window when the engine assumes λ but the truth is 0. λ cannot be tuned: the LV wires are not modelled.">
          <Gate s={sum}>{() => <Chart mode={mode} option={lambda} className="chart tall" ariaLabel="Bias against assumed lambda" />}</Gate>
        </Card>
      </div>

      <Card title={`Daily NTL at ${dt}`}
        sub={d?.truth_available ? d.truth_note : d?.notice ? undefined : "Engine estimate only (ground-truth labels not present)."}
        right={<select className="select" value={dt} onChange={(e) => setDt(e.target.value)} aria-label="Transformer">
          {meta.meters.filter((x: Json) => x.role === "dt").map((x: Json) => <option key={x.load_id}>{x.load_id}</option>)}
        </select>}>
        <Gate s={daily}>{() => <Chart mode={mode} option={dtChart} className="chart tall" ariaLabel={`Daily theft estimate and truth for ${dt}`} />}</Gate>
        {d?.available && <Source d={d}>{d.from_extract && <> (extract <code>{d.from_extract}</code>)</>}</Source>}
      </Card>

      <Card title={`Inspection list, ${dt} (Stage 5)`} sub={ins?.rule ?? "Stage 5 ranking over the test window"}>
        <div className="honesty">An order to inspect in, not a verdict: at the 1 % monthly budget {st5 ? fmt.pct(st5.energy_theft_h1_h4.budget_1pct?.macro, 0) : "–"} of inspections find an energy thief (h1–h4 macro, Stage 5 table below); no budget precision is scored for h5–h6. The TRUTH column is <b>evaluation only: ground truth from the simulation</b>; this is a report page.</div>
        <Gate s={insp}>
          {(r) => (
            <>
              {r.per_dt?.[dt] && <p className="note">
                {r.per_dt[dt].flagged_by_any_fold} of {r.per_dt[dt].households_scored} households flagged by at least one fold, {r.per_dt[dt].flagged_by_all_folds} by all {r.folds.length}
                {r.truth_available ? `; under this DT ${r.per_dt[dt].true_energy_thieves} true energy thieves (h1–h4) and ${r.per_dt[dt].true_tariff_shift_thieves} tariff-shift thieves (h5–h6), evaluation only` : ""}.
              </p>}
              <div className="tablewrap">
                <table>
                  <thead><tr><th>#</th><th>Household</th><th className="num">Folds flagging</th>
                    {r.folds.map((f: string) => <th key={f} className="num">{f}</th>)}
                    {r.truth_available && <th>Truth (evaluation only)</th>}</tr></thead>
                  <tbody>
                    {r.rows.map((x: Json, i: number) => (
                      <tr key={x.household}>
                        <td className="mono">{i + 1}</td><td className="mono">{x.household}</td>
                        <td className="num">{x.folds_flagging}/{r.folds.length}</td>
                        {r.folds.map((f: string) => <td key={f} className="num">{x.scores[f] == null ? "–" : fmt.n(x.scores[f], 2)}</td>)}
                        {r.truth_available && <td>{x.true_attack ? <Pill status="serious">{x.true_attack}</Pill> : <span className="note">honest</span>}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="note">Fold score = share of online test days flagged; q per fold: {Object.entries(r.q).map(([f, q]) => `${f} ${fmt.n(q as number, 2)}`).join(", ")}. {r.phase4b_list}</p>
              <Source d={r}>{r.from_extract && <> (extract <code>{r.from_extract}</code>)</>}</Source>
            </>
          )}
        </Gate>
      </Card>

      {/* ------------------------------------------------ Stage 5 detector */}
      <Gate s={sum}>
        {() => (
          <Card title="Stage 5 Jokar detector (v2 development draw, July–December, h1–h4 leave one attack out)" sub={st5.label}>
            <div className="grid g2">
              <div className="tablewrap"><table>
                <thead><tr><th>Measure (h1–h4)</th><th className="num">Macro</th><th className="num">Pooled</th></tr></thead>
                <tbody>
                  <tr><td><b>Average precision</b></td><td className="num"><b>{n3(st5.energy_theft_h1_h4.macro?.average_precision)}</b> <small className="ci">{ci(st5.energy_theft_h1_h4.macro_ci95?.average_precision?.[0], st5.energy_theft_h1_h4.macro_ci95?.average_precision?.[1])}</small></td>
                    <td className="num">{n3(st5.energy_theft_h1_h4.pooled?.average_precision)} <small className="ci">{ci(st5.energy_theft_h1_h4.pooled_ci95?.average_precision?.[0], st5.energy_theft_h1_h4.pooled_ci95?.average_precision?.[1])}</small></td></tr>
                  <tr><td>Precision</td><td className="num">{n3(st5.energy_theft_h1_h4.macro?.precision)} <small className="ci">{ci(st5.energy_theft_h1_h4.macro_ci95?.precision?.[0], st5.energy_theft_h1_h4.macro_ci95?.precision?.[1])}</small></td>
                    <td className="num">{n3(st5.energy_theft_h1_h4.pooled?.precision)} <small className="ci">{ci(st5.energy_theft_h1_h4.pooled_ci95?.precision?.[0], st5.energy_theft_h1_h4.pooled_ci95?.precision?.[1])}</small></td></tr>
                  <tr><td>Recall</td><td className="num">{n3(st5.energy_theft_h1_h4.macro?.recall)} <small className="ci">{ci(st5.energy_theft_h1_h4.macro_ci95?.recall?.[0], st5.energy_theft_h1_h4.macro_ci95?.recall?.[1])}</small></td>
                    <td className="num">{n3(st5.energy_theft_h1_h4.pooled?.recall)} <small className="ci">{ci(st5.energy_theft_h1_h4.pooled_ci95?.recall?.[0], st5.energy_theft_h1_h4.pooled_ci95?.recall?.[1])}</small></td></tr>
                  <tr><td>Precision at the 1 % monthly budget</td><td className="num">{n3(st5.energy_theft_h1_h4.budget_1pct?.macro)} <small className="ci">{ci(st5.energy_theft_h1_h4.budget_1pct_ci95?.macro?.[0], st5.energy_theft_h1_h4.budget_1pct_ci95?.macro?.[1])}</small></td>
                    <td className="num">{n3(st5.energy_theft_h1_h4.budget_1pct?.pooled)} <small className="ci">{ci(st5.energy_theft_h1_h4.budget_1pct_ci95?.pooled?.[0], st5.energy_theft_h1_h4.budget_1pct_ci95?.pooled?.[1])}</small></td></tr>
                  <tr><td>Precision at the 2 % / 5 % budget, macro</td><td className="num" colSpan={2}>{n3(st5.precision_at_budgets?.["precision_at_0.02"])} / {n3(st5.precision_at_budgets?.["precision_at_0.05"])} (prevalence {n3(st5.precision_at_budgets?.prevalence)})</td></tr>
                  <tr><td>Honest days flagged, July–December</td><td className="num" colSpan={2}>{fmt.pct(st5.honest_day_flag_rate.update.p, 1)} <small className="ci">{ci(st5.honest_day_flag_rate.update.lo, st5.honest_day_flag_rate.update.hi)}</small> (static model {fmt.pct(st5.honest_day_flag_rate.static.p, 1)})</td></tr>
                </tbody>
              </table></div>
              <div>
                <p className="note">{st5.macro_vs_pooled_note} Intervals: {st5.energy_theft_h1_h4.interval_unit}, {st5.energy_theft_h1_h4.interval_label}.</p>
                <Chart mode={mode} option={drift} className="chart short" ariaLabel="Share of honest days flagged per month" />
                <p className="note">Share of honest household-days flagged per month: a seasonal drift the monthly update does not remove, so there is no usable fixed operating point. {st5.drift_honest_flag_share_by_month.note}.</p>
              </div>
            </div>
            <div className="tablewrap"><table>
              <thead><tr><th>Fold</th><th className="num">Positives</th><th className="num">Flagged</th><th className="num">TP</th><th className="num">FP</th><th className="num">Precision</th><th className="num">Recall</th><th className="num">AP</th></tr></thead>
              <tbody>
                {Object.entries(st5.per_fold).map(([f, v]: [string, Json]) => (
                  <tr key={f}><td>{ATTACK[f] ?? f}</td><td className="num">{v.positives}</td><td className="num">{v.tp + v.fp}</td><td className="num">{v.tp}</td><td className="num">{v.fp}</td>
                    <td className="num">{n3(p(v.precision))} <small className="ci">{ci(v.precision?.lo, v.precision?.hi, 2)}</small></td>
                    <td className="num">{n3(p(v.recall))} <small className="ci">{ci(v.recall?.lo, v.recall?.hi, 2)}</small></td>
                    <td className="num">{n3(v.average_precision)}</td></tr>
                ))}
              </tbody>
            </table></div>
            <p className="note">The four h1–h4 folds flagged very different numbers of households, so the macro precision is carried by the small folds and the pooled value by h2. {st5.b8_note}</p>
            <Source d={st5} />
          </Card>
        )}
      </Gate>

      <div className="grid">
        <div className="grid g2" style={{ alignItems: "start" }}>
          {s?.zheng && (
            <Card title="Zheng Wide & Deep CNN" sub={s.zheng.label}>
              <div className="kpis">
                <Kpi label="AUC" value={fmt.n(s.zheng.mean_and_range.auc.mean, 3)} sub={`range ${fmt.n(s.zheng.mean_and_range.auc.min, 3)}–${fmt.n(s.zheng.mean_and_range.auc.max, 3)}; paper ${s.zheng.paper.auc}`} />
                <Kpi label="MAP@100" value={fmt.n(s.zheng.mean_and_range.map_at_100?.mean, 3)} sub={`paper ${s.zheng.paper.map_at_100}`} />
                <Kpi label="MAP@200" value={fmt.n(s.zheng.mean_and_range.map_at_200?.mean, 3)} sub={`paper ${s.zheng.paper.map_at_200}`} />
              </div>
              <p className="note">{s.zheng.note}</p>
              <Source d={s.zheng} />
            </Card>
          )}
          <Gate s={sum} h={20}>
            {() => s.v1 && (
              <Superseded d={s.v1} title="Dataset v1 Jokar detector per fold (injection 2)">
                <div className="tablewrap"><table>
                  <thead><tr><th>Fold</th><th className="num">Positives</th><th className="num">TP</th><th className="num">FP</th><th className="num">Precision</th><th className="num">Recall</th></tr></thead>
                  <tbody>
                    {Object.entries(s.v1.per_fold).map(([f, v]: [string, Json]) => (
                      <tr key={f}><td>{ATTACK[f] ?? f}</td><td className="num">{v.positives}</td><td className="num">{v.tp}</td><td className="num">{v.fp}</td>
                        <td className="num">{n3(v.precision)}</td><td className="num">{n3(v.recall)}</td></tr>
                    ))}
                  </tbody>
                </table></div>
                <p className="note">v1 macro AP (h1–h4) {n3(s.v1.macro_energy_theft_h1_h4.average_precision)}; precision at the 1 % budget {n3(s.v1.precision_at_budgets?.["precision_at_0.01"])}.</p>
                <p className="note"><b>Why v2 was built:</b> {s.v1.why_detail} Within-month shape correlation of honest days, median: v1 {fmt.n(s.v1.honest_shape.simulated_within_month_median_corr, 4)} against {fmt.n(s.v1.honest_shape.real_emarc_within_month_median_corr, 3)} for the real eMARC households (<code>{s.v1.honest_shape.source}</code>).</p>
              </Superseded>
            )}
          </Gate>
        </div>
      </div>
    </>
  );
}
