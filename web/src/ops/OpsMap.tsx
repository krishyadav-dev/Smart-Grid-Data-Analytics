// Full-screen operations map.  Provider: Mapbox GL JS when a public token is
// configured (MAPBOX_TOKEN in .env), else MapLibre GL over OpenFreeMap vector
// tiles (free, no key).  Satellite without a token: Esri World Imagery.
// Network: 11 kV feeder (config/geo_layout.geojson) + the LT network of the
// dataset-v2 GIS (/api/ops/network).  Placement is illustrative.
import { useEffect, useMemo, useRef, useState } from "react";
import type { Json } from "../api";
import { BLUE_RAMP, binColor, ORANGE_RAMP, SERIES, type Mode } from "../theme";
import type { Incident } from "./opsApi";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Basemap = "map" | "streets" | "satellite";
export type AreaColor = "none" | "consumers" | "loading" | "zones";
export type Layers = { ht: boolean; lt: boolean; poles: boolean; consumers: boolean; switches: boolean };

type Props = {
  mode: Mode;
  token: string | null;
  basemap: Basemap;
  layout: Json;
  net: Json;
  layers: Layers;
  areaColor: AreaColor;
  loading?: Record<string, number | null>;
  incident: Incident | null;
  focus: number;                       // bump to re-fit the view on the incident (or the network)
  pickMode?: "bus" | "dt" | null;
  picked?: string | null;
  onPick?: (id: string) => void;
  onReady?: (provider: string) => void;
  zoneColor?: string;                  // colour of the faulted 11 kV section (default red); results view: green / red
  faultTag?: string;                   // label on the fault marker (default "FAULT")
  lens?: "network" | "health" | "theft" | "meters";
  cond?: Json | null;                  // /api/ops/conditions for the lens views
};

const HEALTH_FILL: Record<string, string> = { ok: "#12a150", watch: "#e0a100", alarm: "#d92d20" };

const OFM = "https://tiles.openfreemap.org/styles/";
const ESRI_SAT = {
  version: 8,
  glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
  sources: {
    sat: {
      type: "raster", tileSize: 256, maxzoom: 19,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
      attribution: "Imagery © Esri, Maxar, Earthstar Geographics",
    },
  },
  layers: [{ id: "sat", type: "raster", source: "sat" }],
};

function styleFor(provider: "mapbox" | "maplibre", basemap: Basemap, mode: Mode): any {
  if (provider === "mapbox") {
    if (basemap === "satellite") return "mapbox://styles/mapbox/satellite-streets-v12";
    if (basemap === "streets") return mode === "dark" ? "mapbox://styles/mapbox/navigation-night-v1" : "mapbox://styles/mapbox/streets-v12";
    return mode === "dark" ? "mapbox://styles/mapbox/dark-v11" : "mapbox://styles/mapbox/light-v11";
  }
  if (basemap === "satellite") return ESRI_SAT;
  if (basemap === "streets") return mode === "dark" ? OFM + "fiord" : OFM + "liberty";
  return mode === "dark" ? OFM + "dark" : OFM + "positron";
}

const C = {
  fault: "#d92d20",
  off: "#98a2b3",
  ok: "#12a150",
};
function palette(dark: boolean) {
  return {
    ht: dark ? "#8fb0ff" : "#1e3a8a",
    htCase: dark ? "#0c0d10" : "#ffffff",
    lt: dark ? "#22b8cf" : "#0e7490",
    consumer: dark ? "#67d4e4" : "#0e7490",
    pole: dark ? "#c8cdd5" : "#667085",
    stroke: dark ? "#0c0d10" : "#ffffff",
  };
}

function loadColor(v: number | null | undefined): string | null {
  if (v == null || !isFinite(v)) return null;
  return v >= 100 ? "#d92d20" : v >= 80 ? "#e46a2e" : v >= 60 ? "#e0a100" : "#12a150";
}

function boundsOf(coords: number[][]): [[number, number], [number, number]] | null {
  if (!coords.length) return null;
  let w = 180, s = 90, e = -180, n = -90;
  for (const [x, y] of coords) { w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); }
  return [[w, s], [e, n]];
}
function flat(g: Json): number[][] {
  const out: number[][] = [];
  const visit = (c: Json) => (typeof c[0] === "number" ? out.push(c) : c.forEach(visit));
  visit(g.coordinates);
  return out;
}

const esc = (x: unknown) => String(x ?? "–").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch]!);
const row = (k: string, v: unknown) => `<div class="pop-row"><span>${esc(k)}</span><b>${esc(v)}</b></div>`;

// IEC-style transformer symbol (two coupled windings) and a bolt for the substation
const ICON_TX = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6"><circle cx="8.5" cy="12" r="5.5"/><circle cx="15.5" cy="12" r="5.5"/></svg>`;
const ICON_SUB = `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/></svg>`;

export default function OpsMap(p: Props) {
  const el = useRef<HTMLDivElement>(null);
  const mapRef = useRef<any>(null);
  const libRef = useRef<any>(null);
  const providerRef = useRef<"mapbox" | "maplibre">("maplibre");
  const [styleTick, setStyleTick] = useState(0);              // bumps after every (re)loaded style
  const [failed, setFailed] = useState<string | null>(null);
  const pRef = useRef(p);
  pRef.current = p;
  const dtMarkers = useRef<Map<string, { m: any; el: HTMLDivElement }>>(new Map());
  const faultMarker = useRef<any>(null);
  const popup = useRef<any>(null);

  // ---------------------------------------------------------------- state -> feature properties
  // Polling hands a new incident object every few seconds: rebuild only when the
  // parts that colour the map change.
  const inc0 = p.incident;
  const incKey = JSON.stringify([inc0?.id, inc0?.open, inc0?.level, inc0?.off, inc0?.location?.faulty_segments,
    inc0?.location?.faulty_circuits, inc0?.isolated, inc0?.breaker, inc0?.switch_id]);
  const lens = p.lens ?? "network";
  const cond = p.cond ?? null;
  const condKey = JSON.stringify([lens, cond?.date, cond?.time, cond?.month, cond?.suspects?.length]);
  const data = useMemo(() => {
    const inc = p.incident;
    const sus: Record<string, Json> = {};
    if (lens === "theft") for (const x of (cond?.suspects ?? []) as Json[]) sus[x.meter_id] = x;
    const bal = Object.values((cond?.dts ?? {}) as Record<string, Json>).map((d) => d.theft_balance_kwh ?? 0);
    const balMax = Math.max(1, ...bal);
    const offSeg = new Set<string>(inc?.off?.segments ?? []);
    const faultySeg = new Set<string>(inc?.open ? inc?.location?.faulty_segments ?? [] : []);
    const offCirc = new Set<string>(inc?.off?.circuits ?? []);
    const faultyCirc = new Set<string>(inc?.open ? inc?.location?.faulty_circuits ?? [] : []);
    const offDt = new Set<string>(inc?.off?.dts ?? []);
    const zoneIdx: Record<string, number> = {};
    (p.net.zones as Json[]).forEach((z, i) => (zoneIdx[z.id] = i));
    const cons: Record<string, number> = {};
    for (const d of p.net.dts as Json[]) cons[d.load_id] = d.consumers;
    const cmin = Math.min(...Object.values(cons)), cmax = Math.max(...Object.values(cons));
    const pillarOf = (c: string) => c.split("/").slice(0, 2).join("/");
    const offPillar = new Set([...offCirc].map(pillarOf));
    const faultyPillar = new Set(inc?.level === "incomer" || inc?.level === "dt" ? [...faultyCirc].map(pillarOf) : []);
    const sw = inc?.open && inc?.isolated ? inc.switch_id : null;
    const dim = !!inc?.open;                      // during an incident, healthy LT recedes
    const cbOpen = inc?.breaker === "open";

    const feats: Json[] = [];
    for (const f of p.layout.features as Json[]) {
      const q = f.properties;
      if (q.kind === "segment") feats.push({ ...f, properties: { ...q, off: offSeg.has(q.segment), faulty: faultySeg.has(q.segment) } });
      else if (q.kind === "service_area") {
        let fill: string | null = null;
        const cd = cond?.dts?.[q.load_id];
        if (lens === "health" && cd) fill = HEALTH_FILL[cd.status] ?? null;
        else if (lens === "theft" && cd) fill = cd.theft_balance_kwh > 0 ? binColor(cd.theft_balance_kwh, 0, balMax, ORANGE_RAMP) : null;
        else if (lens !== "network") fill = null;
        else if (p.areaColor === "zones") fill = SERIES.light[zoneIdx[q.zone] % 8];
        else if (p.areaColor === "consumers") fill = binColor(cons[q.load_id], cmin, cmax, BLUE_RAMP);
        else if (p.areaColor === "loading") fill = loadColor(p.loading?.[q.load_id]);
        feats.push({ ...f, properties: { ...q, fill, off: offDt.has(q.load_id) } });
      } else if (q.kind === "bus") feats.push({ ...f, properties: { ...q, off: offSeg.size > 0 && q.bus !== "650" && [...offSeg].some((s) => s.endsWith(`-${q.bus}`)) } });
    }
    for (const f of p.net.features as Json[]) {
      const q = f.properties;
      if (q.kind === "lt_line") feats.push({ ...f, properties: { ...q, off: offCirc.has(q.circuit), faulty: faultyCirc.has(q.circuit), dim: dim && !faultyCirc.has(q.circuit) } });
      else if (q.kind === "consumer") {
        const x = sus[q.meter_id];
        feats.push({ ...f, properties: { ...q, off: offCirc.has(q.circuit),
          suspect: x ? (x.methods.length > 1 ? "both" : x.methods[0]) : null,
          rank_c1: x?.rank_c1 ?? null, rank_s5: x?.rank_stage5 ?? null, drop: x?.drop_kwh_per_day ?? null,
          step_day: x?.step_day ?? null, household: x?.household ?? null } });
      } else if (q.kind === "lt_pole") feats.push({ ...f, properties: { ...q, off: offCirc.has(q.circuit) } });
      else if (q.kind === "lt_cable") feats.push({ ...f, properties: { ...q, off: offPillar.has(q.pillar), faulty: faultyPillar.has(q.pillar) } });
      else if (q.kind === "pillar") feats.push({ ...f, properties: { ...q, off: offPillar.has(q.pillar), faulty: faultyPillar.has(q.pillar) } });
      else if (q.kind === "switch") feats.push({ ...f, properties: { ...q, open: q.switch_id === "CB-1" ? cbOpen : q.switch_id === sw } });
      else feats.push(f);
    }
    return { type: "FeatureCollection", features: feats };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.layout, p.net, incKey, p.areaColor, p.loading, condKey]);
  const dataRef = useRef(data);
  dataRef.current = data;

  // ---------------------------------------------------------------- create the map once
  useEffect(() => {
    let cancelled = false;
    let ro: ResizeObserver | null = null;
    (async () => {
      const useMapbox = !!p.token;
      let lib: any;
      try {
        if (useMapbox) {
          lib = (await import("mapbox-gl")).default;
          await import("mapbox-gl/dist/mapbox-gl.css");
          lib.accessToken = p.token;
        } else {
          lib = (await import("maplibre-gl")).default;
          await import("maplibre-gl/dist/maplibre-gl.css");
        }
      } catch (e) {
        setFailed(String((e as Error).message || e));
        return;
      }
      if (cancelled || !el.current) return;
      libRef.current = lib;
      providerRef.current = useMapbox ? "mapbox" : "maplibre";
      const all = flat({ coordinates: (p.layout.features as Json[]).map((f) => f.geometry.coordinates) });
      const m = new lib.Map({
        container: el.current,
        style: styleFor(providerRef.current, p.basemap, p.mode),
        bounds: boundsOf(all)!,
        fitBoundsOptions: { padding: 80 },
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false,
        maxZoom: 19.5,
        ...(useMapbox ? { projection: "mercator" } : {}),
      });
      mapRef.current = m;
      m.touchZoomRotate?.disableRotation?.();
      m.addControl(new lib.AttributionControl({ compact: true }), "bottom-right");
      m.addControl(new lib.NavigationControl({ showCompass: false }), "bottom-right");
      m.addControl(new lib.ScaleControl({ unit: "metric" }), "bottom-right");
      m.addControl(new lib.GeolocateControl({ positionOptions: { enableHighAccuracy: true }, trackUserLocation: true }), "bottom-right");
      ro = new ResizeObserver(() => m.resize());
      ro.observe(el.current);
      m.on("style.load", () => {
        addLayers(m);
        setStyleTick((t) => t + 1);
      });
      m.on("error", (ev: any) => {
        const msg = String(ev?.error?.message || "");
        if (/access token|401|Unauthorized/i.test(msg)) setFailed("The Mapbox token was refused; check MAPBOX_TOKEN.");
        else if (msg && !/Image .* could not be loaded/.test(msg)) console.error("map:", msg);
      });
      popup.current = new lib.Popup({ closeButton: false, closeOnClick: false, offset: 10, maxWidth: "280px", className: "ops-pop" });
      wireEvents(m);
      buildMarkers(m, lib);
      pRef.current.onReady?.(useMapbox ? "Mapbox" : "OpenFreeMap");
    })();
    return () => {
      cancelled = true;
      ro?.disconnect();
      dtMarkers.current.forEach(({ m }) => m.remove());
      dtMarkers.current.clear();
      faultMarker.current?.remove();
      popup.current?.remove();
      mapRef.current?.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.token]);

  // ---------------------------------------------------------------- layers (re-added after every style change)
  function addLayers(m: any) {
    const dark = pRef.current.mode === "dark" || pRef.current.basemap === "satellite";
    const k = palette(dark);
    if (m.getSource("net")) return;
    m.addSource("net", { type: "geojson", data: dataRef.current });
    const is = (kind: string) => ["==", ["get", "kind"], kind];
    const off = ["==", ["get", "off"], true];
    const faulty = ["==", ["get", "faulty"], true];
    const shaded = ["all", is("service_area"), ["to-boolean", ["get", "fill"]]];
    m.addLayer({ id: "area-fill", type: "fill", source: "net", filter: shaded,
      paint: { "fill-color": ["get", "fill"], "fill-opacity": 0.28 } });
    m.addLayer({ id: "area-line", type: "line", source: "net", filter: shaded,
      paint: { "line-color": ["get", "fill"], "line-width": 1, "line-opacity": 0.6 } });
    // LT network
    m.addLayer({ id: "lt-glow", type: "line", source: "net", filter: ["all", ["any", is("lt_line"), is("lt_cable")], faulty],
      layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": C.fault, "line-width": 9, "line-opacity": 0.25, "line-blur": 3 } });
    // dashes cannot be data-driven: "no supply" lines are their own layer
    const ltW = ["interpolate", ["linear"], ["zoom"], 13, 0.8, 16, 1.8, 18, 3];
    const deadOnly = ["all", off, ["!", faulty]];
    m.addLayer({ id: "lt-lines", type: "line", source: "net", filter: ["all", ["any", is("lt_line"), is("lt_cable")], ["!", deadOnly]],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": ["case", faulty, C.fault, k.lt], "line-width": ltW,
        "line-opacity": ["case", ["==", ["get", "dim"], true], 0.35, 1] } });
    m.addLayer({ id: "lt-lines-off", type: "line", source: "net", filter: ["all", ["any", is("lt_line"), is("lt_cable")], deadOnly],
      layout: { "line-join": "round" },
      paint: { "line-color": C.off, "line-width": ltW, "line-dasharray": [2, 1.5] } });
    m.addLayer({ id: "lt-poles", type: "circle", source: "net", filter: is("lt_pole"), minzoom: 16,
      paint: { "circle-radius": 2.2, "circle-color": k.pole, "circle-stroke-color": k.stroke, "circle-stroke-width": 0.8 } });
    m.addLayer({ id: "consumers", type: "circle", source: "net", filter: is("consumer"), minzoom: 15,
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 15, 1.6, 18, 4.5],
        "circle-color": ["case", off, C.off, k.consumer],
        "circle-stroke-color": k.stroke, "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 15, 0, 17, 1],
        "circle-opacity": ["case", off, 0.7, 0.9],
      } });
    m.addLayer({ id: "suspects", type: "circle", source: "net", filter: ["all", is("consumer"), ["to-boolean", ["get", "suspect"]]],
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 3, 15, 5, 18, 8],
        "circle-color": "#ffffff",
        "circle-stroke-color": ["match", ["get", "suspect"], "stage5", "#7a5af8", "#d92d20"],
        "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 11, 1.5, 16, 2.5],
      } });
    // HT 11 kV
    const zc = pRef.current.zoneColor ?? C.fault;
    m.addLayer({ id: "ht-glow", type: "line", source: "net", filter: ["all", is("segment"), faulty],
      layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": zc, "line-width": 14, "line-opacity": 0.25, "line-blur": 4 } });
    m.addLayer({ id: "ht-case", type: "line", source: "net", filter: is("segment"),
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": k.htCase, "line-width": ["interpolate", ["linear"], ["zoom"], 12, 4.5, 17, 8.5], "line-opacity": 0.9 } });
    const htW = ["interpolate", ["linear"], ["zoom"], 12, 2.5, 17, 5];
    m.addLayer({ id: "ht-lines", type: "line", source: "net", filter: ["all", is("segment"), ["!", deadOnly]],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": ["case", faulty, zc, k.ht], "line-width": htW } });
    m.addLayer({ id: "ht-lines-off", type: "line", source: "net", filter: ["all", is("segment"), deadOnly],
      layout: { "line-join": "round" },
      paint: { "line-color": C.off, "line-width": htW, "line-dasharray": [2, 1.2] } });
    m.addLayer({ id: "ht-poles", type: "circle", source: "net", filter: is("ht_pole"), minzoom: 14.5,
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 14.5, 2, 18, 4], "circle-color": k.htCase, "circle-stroke-color": k.ht, "circle-stroke-width": 1.6 } });
    m.addLayer({ id: "pillars", type: "circle", source: "net", filter: is("pillar"), minzoom: 13.5,
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 13.5, 2.5, 17, 5.5],
        "circle-color": ["case", faulty, C.fault, off, C.off, k.lt],
        "circle-stroke-color": k.stroke, "circle-stroke-width": 1.5,
      } });
    m.addLayer({ id: "switches", type: "circle", source: "net", filter: is("switch"),
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 3.5, 17, 6.5],
        "circle-color": ["case", ["==", ["get", "open"], true], k.stroke, C.ok],
        "circle-stroke-color": ["case", ["==", ["get", "open"], true], C.fault, k.stroke],
        "circle-stroke-width": 2,
      } });
    m.addLayer({ id: "buses-hit", type: "circle", source: "net", filter: is("bus"),
      paint: { "circle-radius": 14, "circle-opacity": 0 } });
    applyVisibility(m);
  }

  function applyVisibility(m: any) {
    const L = pRef.current.layers;
    const vis = (ids: string[], on: boolean) => ids.forEach((id) => m.getLayer(id) && m.setLayoutProperty(id, "visibility", on ? "visible" : "none"));
    vis(["ht-glow", "ht-case", "ht-lines", "ht-lines-off"], L.ht);
    vis(["lt-glow", "lt-lines", "lt-lines-off", "pillars"], L.lt);
    vis(["lt-poles", "ht-poles"], L.poles);
    const lensNow = pRef.current.lens ?? "network";
    vis(["consumers"], L.consumers || lensNow === "meters");
    vis(["suspects"], lensNow === "theft");
    if (m.getLayer("consumers")) m.setLayerZoomRange("consumers", lensNow === "meters" ? 12.5 : 15, 24);
    vis(["switches"], L.switches);
    vis(["area-fill", "area-line"], true);
  }

  // ---------------------------------------------------------------- DOM markers: substation, transformers, fault
  function buildMarkers(m: any, lib: any) {
    const sub = (pRef.current.layout.features as Json[]).find((f) => f.properties.kind === "bus" && f.properties.role === "substation");
    if (sub) {
      const d = document.createElement("div");
      d.className = "mk-sub";
      d.innerHTML = `<div class="mk-sym">${ICON_SUB}</div><div class="mk-tag">Substation<span>66/11 kV</span></div>`;
      new lib.Marker({ element: d }).setLngLat(sub.geometry.coordinates).addTo(m);
    }
    for (const dt of pRef.current.net.dts as Json[]) {
      const d = document.createElement("div");
      d.className = "mk-dt";
      d.innerHTML = `<div class="mk-sym">${ICON_TX}</div><span class="mk-badge"></span><div class="mk-tag">${esc(dt.name)}<span>${esc(dt.rating_kva)} kVA</span></div>`;
      d.addEventListener("mouseenter", () => showDtPopup(dt));
      d.addEventListener("mouseleave", () => popup.current?.remove());
      d.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const P = pRef.current;
        if (P.pickMode === "dt") P.onPick?.(dt.load_id);
        else if (P.pickMode === "bus") P.onPick?.(dt.bus);
        else showDtPopup(dt);
      });
      const mk = new lib.Marker({ element: d }).setLngLat(dt.lnglat).addTo(m);
      dtMarkers.current.set(dt.load_id, { m: mk, el: d });
    }
  }

  function showDtPopup(dt: Json) {
    const m = mapRef.current;
    if (!m) return;
    const inc = pRef.current.incident;
    const off = (inc?.off?.dts ?? []).includes(dt.load_id) || (inc?.level === "dt" && inc?.device === dt.load_id && inc?.open);
    const load = pRef.current.loading?.[dt.load_id];
    popup.current.setLngLat(dt.lnglat).setHTML(
      `<div class="pop"><div class="pop-h"><b>${esc(dt.name)}</b><i class="${off ? "bad" : "ok"}">${off ? "No supply" : "On supply"}</i></div>` +
      row("Rating", `${dt.rating_kva} kVA`) + row("Consumers", dt.consumers.toLocaleString("en-IN")) +
      row("Feeder pillars", dt.pillars.length) + row("LT circuits", dt.circuits) +
      row("Zone · bus", `${dt.zone} · ${dt.bus}`) + row("DT meter", dt.meter_id) +
      (() => {
        const cd = pRef.current.cond?.dts?.[dt.load_id];
        if (!cd) return load != null ? row("Peak loading today", `${Math.round(load)} %`) : "";
        const st = cd.status === "alarm" ? "bad" : cd.status === "watch" ? "muted" : "ok";
        return `<div class="pop-sep"></div>` +
          `<div class="pop-row"><span>Health</span><b><i class="pill-${st}">${esc(cd.status)}</i></b></div>` +
          (cd.hotspot_c != null ? row("Hot-spot now", `${cd.hotspot_c} °C${cd.hotspot_forecast_c != null ? ` (next 4 h ≤ ${cd.hotspot_forecast_c})` : ""}`) : "") +
          (cd.loading_pct != null ? row("Peak load (day)", `${cd.loading_pct} %`) : "") +
          (cd.vu_pct != null ? row("Voltage unbalance", `${cd.vu_pct} %`) : "") +
          (cd.meters != null ? row("Meters reporting", `${cd.reporting} / ${cd.meters}`) : "") +
          (pRef.current.lens === "theft" ? row("Theft suspects", cd.suspects) +
            (cd.theft_balance_kwh != null ? row("Unexplained energy", `${Math.round(cd.theft_balance_kwh).toLocaleString("en-IN")} kWh`) : "") : "");
      })() + "</div>").addTo(m);
  }

  function wireEvents(m: any) {
    const hover = (layer: string, html: (q: Json) => string, cursor = "pointer") => {
      m.on("mousemove", layer, (ev: any) => {
        const f = ev.features?.[0];
        if (!f) return;
        m.getCanvas().style.cursor = pRef.current.pickMode ? "crosshair" : cursor;
        popup.current.setLngLat(ev.lngLat).setHTML(html(f.properties)).addTo(m);
      });
      m.on("mouseleave", layer, () => {
        m.getCanvas().style.cursor = "";
        popup.current.remove();
      });
    };
    const state = (q: Json) => (q.faulty ? `<i class="bad">Fault</i>` : q.off ? `<i class="muted">No supply</i>` : `<i class="ok">Live</i>`);
    const htHtml = (q: Json) => `<div class="pop"><div class="pop-h"><b>11 kV line ${esc(String(q.segment).replace("-", "–"))}</b>${state(q)}</div>` +
      row("Zone", q.zone) + row(q.element === "line" ? "Length" : "Element", q.element === "line" ? `${(q.model_length_m / 1000).toFixed(2)} km` : "transformer") +
      (pRef.current.pickMode === "bus" ? `<div class="pop-hint">Click to place the fault here</div>` : "") + "</div>";
    hover("ht-lines", htHtml);
    hover("ht-lines-off", htHtml);
    const ltHtml = (q: Json) => q.kind === "lt_cable"
      ? `<div class="pop"><div class="pop-h"><b>LT cable to pillar</b>${state(q)}</div>${row("Pillar", q.pillar.split("/")[1])}</div>`
      : `<div class="pop"><div class="pop-h"><b>LT circuit ${esc(q.name)}</b>${state(q)}</div>` +
        row("Fuse", `${q.rating_a} A`) + row("Consumers", q.consumers) + row("Voltage", "433 V") + "</div>";
    hover("lt-lines", ltHtml);
    hover("lt-lines-off", ltHtml);
    hover("pillars", (q) => `<div class="pop"><div class="pop-h"><b>Feeder pillar ${esc(q.name)}</b>${state(q)}</div>` +
      row("Type", q.pillar_type) + row("Incomers", q.incomers) + row("Outgoing circuits", q.circuits) + row("Consumers", q.consumers) + "</div>");
    hover("switches", (q) => `<div class="pop"><div class="pop-h"><b>${esc(q.label)}</b>${q.open ? `<i class="bad">Open</i>` : `<i class="ok">Closed</i>`}</div>` +
      row("Device", q.device) + row("Zone", q.zone) + "</div>");
    hover("consumers", (q) => `<div class="pop"><div class="pop-h"><b>Smart meter ${esc(q.meter_id)}</b>${q.off ? `<i class="muted">No supply</i>` : `<i class="ok">On supply</i>`}</div>` +
      row("Circuit", String(q.circuit).split("/").filter((x: string) => x !== "S1").slice(1).join(" · ")) + "</div>");
    hover("suspects", (q) => `<div class="pop"><div class="pop-h"><b>Inspect ${esc(q.meter_id)}</b><i class="bad">Suspect</i></div>` +
      (q.rank_c1 != null && q.rank_c1 !== "null" ? row("Step-drop list (C1)", `rank ${q.rank_c1}`) : "") +
      (q.rank_s5 != null && q.rank_s5 !== "null" ? row("Tariff-shift list (Stage 5)", `rank ${q.rank_s5}`) : "") +
      (q.drop != null && q.drop !== "null" ? row("Drop in use", `${Number(q.drop).toFixed(1)} kWh/day`) : "") +
      (q.step_day && q.step_day !== "null" ? row("Since", q.step_day) : "") +
      row("Circuit", String(q.circuit).split("/").filter((x: string) => x !== "S1").slice(1).join(" · ")) + "</div>");
    hover("ht-poles", () => `<div class="pop"><b>11 kV pole</b></div>`);
    hover("lt-poles", () => `<div class="pop"><b>LT pole</b></div>`);
    m.on("click", "ht-lines", (ev: any) => {
      const q = ev.features?.[0]?.properties;
      if (q && pRef.current.pickMode === "bus") pRef.current.onPick?.(q.to);
    });
    m.on("click", "buses-hit", (ev: any) => {
      const q = ev.features?.[0]?.properties;
      if (q && q.role !== "substation" && pRef.current.pickMode === "bus") pRef.current.onPick?.(q.bus);
    });
  }

  // ---------------------------------------------------------------- reactions
  // basemap / theme -> style (custom layers come back on style.load)
  const firstStyle = useRef(true);
  useEffect(() => {
    const m = mapRef.current;
    if (!m) return;
    if (firstStyle.current) { firstStyle.current = false; return; }
    m.setStyle(styleFor(providerRef.current, p.basemap, p.mode));
  }, [p.basemap, p.mode]);

  useEffect(() => {
    const m = mapRef.current;
    if (!m || !styleTick) return;
    m.getSource("net")?.setData(data);
  }, [data, styleTick]);

  useEffect(() => {
    const m = mapRef.current;
    if (m && styleTick) applyVisibility(m);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.layers, styleTick, lens]);

  // transformer markers: state classes
  useEffect(() => {
    const inc = p.incident;
    const offDt = new Set<string>(inc?.off?.dts ?? []);
    const zoneDts = new Set<string>(inc?.open && inc?.level === "feeder" ? inc?.location?.dts_in_zone ?? [] : []);
    const lvDt = inc?.open && inc?.level !== "feeder" && inc?.device ? String(inc.device).split("/")[0] : null;
    dtMarkers.current.forEach(({ el }, id) => {
      el.classList.toggle("is-off", offDt.has(id));
      el.classList.toggle("is-fault", zoneDts.has(id) || id === lvDt);
      el.classList.toggle("is-picked", p.picked === id);
      el.classList.toggle("pickable", !!p.pickMode);
      const cd = cond?.dts?.[id];
      for (const k of ["ok", "watch", "alarm"]) el.classList.toggle(`h-${k}`, lens === "health" && cd?.status === k);
      const n = lens === "theft" ? cd?.suspects ?? 0 : 0;
      el.classList.toggle("show-badge", n > 0);
      const b = el.querySelector(".mk-badge");
      if (b) b.textContent = n ? String(n) : "";
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incKey, p.picked, p.pickMode, styleTick, condKey]);

  // fault marker + fly to
  useEffect(() => {
    const m = mapRef.current, lib = libRef.current;
    if (!m || !lib || !styleTick) return;
    faultMarker.current?.remove();
    faultMarker.current = null;
    const inc = p.incident;
    if (inc?.open && inc.location?.center) {
      const d = document.createElement("div");
      d.className = `mk-fault ${inc.level === "feeder" ? "" : "lv"}`;
      d.innerHTML = `<span class="ring"></span><span class="ring r2"></span><div class="mk-fault-dot"></div>` +
        `<div class="mk-fault-tag">${pRef.current.faultTag ?? (inc.level === "feeder" ? "FAULT" : "LT FAULT")}</div>`;
      faultMarker.current = new lib.Marker({ element: d }).setLngLat(inc.location.center).addTo(m);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.incident?.id, p.incident?.open, styleTick]);

  useEffect(() => {
    const m = mapRef.current;
    if (!m || !styleTick) return;
    const inc = p.incident;
    let pts: number[][] = [];
    if (inc?.open) {
      const segs = new Set(inc.location?.faulty_segments ?? []);
      const circs = new Set(inc.location?.faulty_circuits ?? []);
      for (const f of data.features as Json[]) {
        const q = f.properties;
        if ((q.kind === "segment" && segs.has(q.segment)) || (q.kind === "lt_line" && circs.has(q.circuit))) pts.push(...flat(f.geometry));
      }
      if (!pts.length && inc.location?.center) pts = [inc.location.center];
    }
    if (!pts.length) pts = flat({ coordinates: (p.layout.features as Json[]).map((f) => f.geometry.coordinates) });
    const b = boundsOf(pts)!;
    // the side panel docks beside the map (the container shrinks), so resize first
    m.resize();
    m.fitBounds(b, { padding: 64, maxZoom: inc?.open ? (inc.level === "feeder" ? 15.2 : 17) : 15, duration: 700 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.focus, p.incident?.id, styleTick > 0]);

  // faulted-section colour (results view: engine zone right / wrong)
  useEffect(() => {
    const m = mapRef.current;
    if (!m || !styleTick || !m.getLayer("ht-lines")) return;
    const zc = p.zoneColor ?? C.fault;
    const dark = p.mode === "dark" || p.basemap === "satellite";
    m.setPaintProperty("ht-glow", "line-color", zc);
    m.setPaintProperty("ht-lines", "line-color", ["case", ["==", ["get", "faulty"], true], zc, palette(dark).ht]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.zoneColor, styleTick]);

  // pulse the faulty lines
  useEffect(() => {
    const m = mapRef.current;
    if (!m || !styleTick || !p.incident?.open) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0, last = 0;
    const tick = (t: number) => {
      raf = requestAnimationFrame(tick);
      if (t - last < 70) return;
      last = t;
      const a = 0.12 + 0.28 * (0.5 + 0.5 * Math.sin(t / 320));
      if (m.getLayer("ht-glow")) m.setPaintProperty("ht-glow", "line-opacity", a);
      if (m.getLayer("lt-glow")) m.setPaintProperty("lt-glow", "line-opacity", a);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [p.incident?.id, p.incident?.open, styleTick]);

  return (
    <div className={`opsmap ${p.pickMode ? "picking" : ""}`}>
      <div ref={el} className="opsmap-canvas" />
      {failed && <div className="opsmap-error">Map could not load: {failed}</div>}
    </div>
  );
}
