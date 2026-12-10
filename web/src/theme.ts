// Dataviz reference palette (validated; see the dataviz skill's palette.md).
// The dashboard is light only.
export type Mode = "light";

export const SERIES: Record<Mode, string[]> = {
  light: ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"],
};

// Sequential: one hue (blue), light -> dark.  Bins for maps and heatmaps.
export const BLUE_RAMP = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"];
// Second sequential context (orange), used when blue is already on screen as magnitude.
export const ORANGE_RAMP = ["#fde0d2", "#f8b89c", "#f29066", "#eb6834", "#c4501f", "#9a3c14", "#6e2a0c"];

export const STATUS = { good: "#0ca30c", warning: "#fab219", serious: "#ec835a", critical: "#d03b3b" };
// Diverging blue <-> red with a neutral gray midpoint.
export const DIVERGING: Record<Mode, { neg: string; mid: string; pos: string }> = {
  light: { neg: "#2a78d6", mid: "#f0efec", pos: "#e34948" },
};

export const CHROME: Record<Mode, { surface: string; ink: string; ink2: string; muted: string; grid: string; axis: string }> = {
  light: { surface: "#ffffff", ink: "#1d1d1f", ink2: "#424245", muted: "#6e6e73", grid: "#e8e8ed", axis: "#d2d2d7" },
};

/** Base ECharts option for a mode: recessive hairline axes, system sans, palette order. */
export function baseOption(mode: Mode) {
  const c = CHROME[mode];
  const axis = {
    axisLine: { lineStyle: { color: c.axis } },
    axisTick: { show: false },
    axisLabel: { color: c.muted, fontSize: 11 },
    splitLine: { lineStyle: { color: c.grid, type: "solid" as const } },
    nameTextStyle: { color: c.muted, fontSize: 11 },
  };
  return {
    color: SERIES[mode],
    backgroundColor: "transparent",
    textStyle: { fontFamily: '-apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, system-ui, sans-serif', color: c.ink2 },
    grid: { left: 48, right: 16, top: 28, bottom: 32, containLabel: false },
    legend: { textStyle: { color: c.ink2, fontSize: 12 }, icon: "roundRect", itemWidth: 10, itemHeight: 10, top: 0, right: 0 },
    tooltip: {
      backgroundColor: "rgba(255,255,255,0.78)",
      borderColor: "rgba(255,255,255,0.8)",
      textStyle: { color: c.ink, fontSize: 12 },
      extraCssText: "border-radius:14px;backdrop-filter:blur(24px) saturate(180%);-webkit-backdrop-filter:blur(24px) saturate(180%);box-shadow:0 0 0 .5px rgba(0,0,0,.08),0 10px 30px rgba(0,0,0,.14);",
    },
    xAxis: { ...axis, splitLine: { show: false } },
    yAxis: { ...axis },
  };
}

export function binColor(v: number | null | undefined, lo: number, hi: number, ramp = BLUE_RAMP): string | null {
  if (v === null || v === undefined || !isFinite(v)) return null;
  const f = hi > lo ? (v - lo) / (hi - lo) : 0;
  const k = Math.max(0, Math.min(ramp.length - 1, Math.floor(f * ramp.length)));
  return ramp[k];
}
