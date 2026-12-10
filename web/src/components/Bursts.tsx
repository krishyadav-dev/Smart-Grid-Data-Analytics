// Half-cycle RMS voltage and current of one meter during a fault (what the engine read).
import { useMemo, useState } from "react";
import { fmt, type Json } from "../api";
import { SERIES, type Mode } from "../theme";
import Chart from "./Chart";

/** Meter with the deepest dip while energised (the breaker drops every meter to ~0 afterwards). */
export function deepestMeter(meters: Json[]): string | null {
  let best: string | null = null, v = Infinity;
  for (const m of meters) {
    if (m.role === "feeder_head") continue;
    for (const ph of ["a", "b", "c"]) {
      const live = (m.v_pu[ph] as (number | null)[]).filter((y): y is number => y != null && y > 0.05);
      const x = live.length ? Math.min(...live) : Infinity;
      if (x < v) { v = x; best = m.load_id; }
    }
  }
  return best;
}

export default function Bursts({ mode, burst, compact = false }: { mode: Mode; burst: Json; compact?: boolean }) {
  const meters: Json[] = burst?.meters ?? [];
  const deepest = useMemo(() => deepestMeter(meters), [meters]);
  const [pick, setPick] = useState<string | null>(null);
  const shown = meters.find((m) => m.load_id === pick) ?? meters.find((m) => m.load_id === deepest) ?? meters[0];
  if (!shown) return null;

  const opt = (kind: "v_pu" | "i_a") => ({
    grid: { left: 46, right: 10, top: 28, bottom: 30 },
    legend: { data: ["Phase a", "Phase b", "Phase c"] },
    tooltip: { trigger: "axis", valueFormatter: (v: number) => (kind === "v_pu" ? `${fmt.n(v, 3)} pu` : `${fmt.n(v, 0)} A`) },
    xAxis: { type: "category", data: burst.t_ms, name: "time from record start (ms)", axisLabel: { interval: Math.max(1, Math.round(burst.t_ms.length / 5)) - 1 } },
    yAxis: { type: "value", name: kind === "v_pu" ? "V (pu)" : "I (A)", min: kind === "v_pu" ? 0 : undefined },
    series: ["a", "b", "c"].map((ph, j) => ({
      type: "line", name: `Phase ${ph}`, data: shown[kind][ph], showSymbol: false, lineStyle: { width: 2 }, color: SERIES[mode][j], step: "end",
    })),
  });

  return (
    <div className="bursts">
      <div className="row-between">
        <h3>Meter bursts (10 ms RMS)</h3>
        <select className="select" value={shown.load_id} onChange={(e) => setPick(e.target.value)} aria-label="Meter">
          {meters.map((m) => (
            <option key={m.load_id} value={m.load_id}>
              {m.load_id}{m.load_id === deepest ? " (deepest dip)" : ""}{m.role === "feeder_head" ? " (feeder head)" : ""}
            </option>
          ))}
        </select>
      </div>
      <div className={compact ? "" : "grid g2"}>
        <Chart mode={mode} option={opt("v_pu")} className="chart short" ariaLabel={`Voltage burst at ${shown.load_id}`} />
        <Chart mode={mode} option={opt("i_a")} className="chart short" ariaLabel={`Current burst at ${shown.load_id}`} />
      </div>
    </div>
  );
}
