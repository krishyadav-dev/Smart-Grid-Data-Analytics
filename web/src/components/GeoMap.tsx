// Street map of the feeder with no token: MapLibre GL over free raster tiles
// (CARTO streets from OpenStreetMap data, Esri World Imagery for satellite).
// Feeder layers come from config/geo_layout.geojson (illustrative Delhi placement).
import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Json } from "../api";
import { CHROME, STATUS, type Mode } from "../theme";

export type ZoneMark = { buses: string[]; status: "good" | "critical" | "neutral" };
export type Basemap = "streets" | "satellite";

type Props = {
  mode: Mode;
  layout: Json;
  basemap: Basemap;
  dtColor?: Record<string, string | null>;
  dtInfo?: Record<string, string>;
  zone?: ZoneMark | null;          // engine's predicted zone
  trueBus?: string | null;         // simulated fault bus (ground truth)
  pickedBus?: string | null;       // bus chosen in the trigger form
  selectedDt?: string | null;
  onBusClick?: (bus: string) => void;
  onDtClick?: (id: string) => void;
  showAreas?: boolean;             // DT service-area circles (off by default: clutter)
};

const ESRI = (svc: string) => [`https://server.arcgisonline.com/ArcGIS/rest/services/${svc}/MapServer/tile/{z}/{y}/{x}`];
const ATTR = "Tiles © Esri — Esri, HERE, Garmin, © OpenStreetMap contributors, and the GIS user community";
const ATTR_SAT = "Imagery © Esri, Maxar, Earthstar Geographics, and the GIS user community";

// Esri's public basemap tiles need no key (CARTO now requires one; OSM's own servers
// block apps).  Light / dark: the Light / Dark Gray Canvas with its label layer, quiet
// enough that the feeder stays the subject.  Satellite: World Imagery.
const STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: {
    light: { type: "raster", tiles: ESRI("Canvas/World_Light_Gray_Base"), tileSize: 256, attribution: ATTR, maxzoom: 16 },
    lightref: { type: "raster", tiles: ESRI("Canvas/World_Light_Gray_Reference"), tileSize: 256, maxzoom: 16 },
    dark: { type: "raster", tiles: ESRI("Canvas/World_Dark_Gray_Base"), tileSize: 256, attribution: ATTR, maxzoom: 16 },
    darkref: { type: "raster", tiles: ESRI("Canvas/World_Dark_Gray_Reference"), tileSize: 256, maxzoom: 16 },
    sat: { type: "raster", tiles: ESRI("World_Imagery"), tileSize: 256, attribution: ATTR_SAT, maxzoom: 19 },
  },
  layers: [
    { id: "bg", type: "background", paint: { "background-color": "#e9e7e1" } },
    { id: "light", type: "raster", source: "light", layout: { visibility: "none" } },
    { id: "lightref", type: "raster", source: "lightref", layout: { visibility: "none" } },
    { id: "dark", type: "raster", source: "dark", layout: { visibility: "none" } },
    { id: "darkref", type: "raster", source: "darkref", layout: { visibility: "none" } },
    { id: "sat", type: "raster", source: "sat", layout: { visibility: "none" } },
  ],
};

function bbox(fc: Json): [[number, number], [number, number]] {
  let w = 180, s = 90, e = -180, n = -90;
  const visit = (c: Json) => {
    if (typeof c[0] === "number") { w = Math.min(w, c[0]); e = Math.max(e, c[0]); s = Math.min(s, c[1]); n = Math.max(n, c[1]); }
    else c.forEach(visit);
  };
  fc.features.forEach((f: Json) => visit(f.geometry.coordinates));
  return [[w, s], [e, n]];
}

const esc = (x: unknown) => String(x ?? "–").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch]!);

export default function GeoMap(p: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const [ready, setReady] = useState(false);
  const pRef = useRef(p);
  pRef.current = p;
  const markers = useRef<maplibregl.Marker[]>([]);
  const faultMarker = useRef<maplibregl.Marker | null>(null);

  const data = useMemo(() => {
    const hl = new Set(p.zone?.buses ?? []);
    const hlColor = p.zone ? (p.zone.status === "neutral" ? "#6250d6" : STATUS[p.zone.status]) : null;
    return {
      type: "FeatureCollection",
      features: p.layout.features.map((f: Json) => {
        const q = f.properties;
        const props: Json = { ...q, hlColor };
        if (q.kind === "dt") {
          props.fill = p.dtColor?.[q.load_id] ?? null;
          props.selected = q.load_id === p.selectedDt;
        }
        if (q.kind === "segment") props.hl = hl.has(q.to);
        if (q.kind === "bus") {
          props.hl = hl.has(q.bus);
          props.picked = q.bus === p.pickedBus;
        }
        return { ...f, properties: props };
      }),
    };
  }, [p.layout, p.dtColor, p.zone, p.selectedDt, p.pickedBus]);
  const dataRef = useRef(data);
  dataRef.current = data;

  // create once
  useEffect(() => {
    if (!el.current) return;
    const m = new maplibregl.Map({
      container: el.current, style: STYLE, bounds: bbox(p.layout), fitBoundsOptions: { padding: 56 },
      attributionControl: { compact: true }, dragRotate: false, pitchWithRotate: false,
    });
    map.current = m;
    let touched = false;                                // re-fit the feeder on resize until the user moves the map
    m.on("dragstart", () => { touched = true; });
    m.on("zoomstart", (ev) => { if ((ev as Json).originalEvent) touched = true; });
    const ro = new ResizeObserver(() => {
      m.resize();
      if (!touched) m.fitBounds(bbox(pRef.current.layout), { padding: 56, animate: false });
    });
    ro.observe(el.current);
    m.touchZoomRotate.disableRotation();
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");
    m.on("load", () => {
      m.addSource("feeder", { type: "geojson", data: dataRef.current as Json });
      const areaVis = pRef.current.showAreas ? "visible" : "none";
      m.addLayer({ id: "areas", type: "fill", source: "feeder", filter: ["==", ["get", "kind"], "service_area"], layout: { visibility: areaVis },
        paint: { "fill-color": "#6da7ec", "fill-opacity": 0.08 } });
      m.addLayer({ id: "areas-line", type: "line", source: "feeder", filter: ["==", ["get", "kind"], "service_area"], layout: { visibility: areaVis },
        paint: { "line-color": "#6da7ec", "line-width": 1, "line-opacity": 0.5 } });
      m.addLayer({ id: "seg-hl", type: "line", source: "feeder",
        filter: ["all", ["==", ["get", "kind"], "segment"], ["==", ["get", "hl"], true]],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ["coalesce", ["get", "hlColor"], "#6250d6"], "line-width": 16, "line-opacity": 0.45 } });
      m.addLayer({ id: "seg-casing", type: "line", source: "feeder", filter: ["==", ["get", "kind"], "segment"],
        layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#ffffff", "line-width": 6, "line-opacity": 0.9 } });
      m.addLayer({ id: "segments", type: "line", source: "feeder", filter: ["==", ["get", "kind"], "segment"],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#1f2a44", "line-width": ["match", ["get", "element"], "line", 3, 2] } });
      m.addLayer({ id: "dts", type: "circle", source: "feeder", filter: ["==", ["get", "kind"], "dt"],
        paint: { "circle-radius": ["interpolate", ["linear"], ["get", "rating_kva"], 160, 9, 630, 13],
          "circle-color": ["coalesce", ["get", "fill"], "#9a9890"],
          "circle-stroke-color": ["case", ["==", ["get", "selected"], true], "#0b0b0b", "#ffffff"],
          "circle-stroke-width": ["case", ["==", ["get", "selected"], true], 3.5, 2] } });
      m.addLayer({ id: "bus-picked", type: "circle", source: "feeder",
        filter: ["all", ["==", ["get", "kind"], "bus"], ["==", ["get", "picked"], true]],
        paint: { "circle-radius": 15, "circle-color": "rgba(98,80,214,0.15)", "circle-stroke-color": "#6250d6", "circle-stroke-width": 2.5 } });
      m.addLayer({ id: "buses", type: "circle", source: "feeder", filter: ["==", ["get", "kind"], "bus"],
        paint: { "circle-radius": ["case", ["==", ["get", "role"], "substation"], 9, 6],
          "circle-color": ["case", ["==", ["get", "hl"], true], ["coalesce", ["get", "hlColor"], "#1f2a44"], "#1f2a44"],
          "circle-stroke-color": "#ffffff", "circle-stroke-width": 2.5 } });
      m.moveLayer("dts");                               // transformers above the bus dots
      // bus labels as DOM markers (raster styles carry no glyphs)
      for (const f of p.layout.features) {
        const q = f.properties;
        if (q.kind !== "bus") continue;
        const d = document.createElement("div");
        d.className = "bus-label";
        d.innerHTML = q.role === "substation" ? `<b>650</b> substation` : `<b>${esc(q.bus)}</b> <span>${esc(q.zone)}</span>`;
        markers.current.push(new maplibregl.Marker({ element: d, anchor: "bottom-left", offset: [7, -5] })
          .setLngLat(f.geometry.coordinates).addTo(m));
      }
      setReady(true);
    });

    const pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, maxWidth: "260px" });
    m.on("mousemove", "dts", (ev) => {
      const q = ev.features?.[0]?.properties as Json;
      if (!q) return;
      m.getCanvas().style.cursor = "pointer";
      const extra = pRef.current.dtInfo?.[q.load_id];
      pop.setLngLat((ev.features![0].geometry as Json).coordinates).setHTML(
        `<div class="popup"><b>${esc(q.load_id)}</b>` +
        `<div class="row"><span>Meter</span><span>${esc(q.meter_id)}</span></div>` +
        `<div class="row"><span>Bus / zone</span><span>${esc(q.bus)} / ${esc(q.zone)}</span></div>` +
        `<div class="row"><span>Rating</span><span>${esc(q.rating_kva)} kVA</span></div>` +
        `<div class="row"><span>Households</span><span>${esc(q.households)}</span></div>` +
        (extra ? `<div class="row"><span>Shown</span><span>${esc(extra)}</span></div>` : "") + "</div>").addTo(m);
    });
    m.on("mouseleave", "dts", () => { m.getCanvas().style.cursor = ""; pop.remove(); });
    m.on("click", "dts", (ev) => {
      const id = (ev.features?.[0]?.properties as Json)?.load_id;
      if (id) pRef.current.onDtClick?.(id);
    });
    m.on("mousemove", "buses", (ev) => {
      const q = ev.features?.[0]?.properties as Json;
      if (!q) return;
      m.getCanvas().style.cursor = pRef.current.onBusClick ? "crosshair" : "";
      pop.setLngLat((ev.features![0].geometry as Json).coordinates).setHTML(
        `<div class="popup"><b>${q.role === "substation" ? esc(q.label) : `Bus ${esc(q.bus)}`}</b>` +
        `<div class="row"><span>Zone</span><span>${esc(q.zone)}</span></div>` +
        (pRef.current.onBusClick && q.role !== "substation" ? `<div class="hint">Click to place a fault here</div>` : "") + "</div>").addTo(m);
    });
    m.on("mouseleave", "buses", () => { m.getCanvas().style.cursor = ""; pop.remove(); });
    m.on("click", "buses", (ev) => {
      const q = ev.features?.[0]?.properties as Json;
      if (q && q.role !== "substation") pRef.current.onBusClick?.(q.bus);
    });
    return () => {
      ro.disconnect();
      pop.remove();
      markers.current.forEach((x) => x.remove());
      markers.current = [];
      m.remove();
      map.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // basemap / theme: toggle raster layers
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const on = p.basemap === "satellite" ? "sat" : p.mode === "dark" ? "dark" : "light";
    for (const id of ["light", "lightref", "dark", "darkref", "sat"])
      m.setLayoutProperty(id, "visibility", id === on || id === `${on}ref` ? "visible" : "none");
    m.setPaintProperty("bg", "background-color", p.mode === "dark" ? "#141413" : "#e9e7e1");
    const dark = p.mode === "dark" || p.basemap === "satellite";
    m.setPaintProperty("segments", "line-color", dark ? "#f0efec" : "#1f2a44");
    m.setPaintProperty("seg-casing", "line-color", dark ? "#0b0b0b" : "#ffffff");
    m.setPaintProperty("buses", "circle-color",
      ["case", ["==", ["get", "hl"], true], ["coalesce", ["get", "hlColor"], "#1f2a44"], dark ? "#f0efec" : "#1f2a44"]);
    m.setPaintProperty("buses", "circle-stroke-color", dark ? "#0b0b0b" : "#ffffff");
    el.current?.classList.toggle("on-dark", dark);
  }, [p.basemap, p.mode, ready]);

  // values -> setData
  useEffect(() => {
    if (!ready) return;
    (map.current?.getSource("feeder") as maplibregl.GeoJSONSource | undefined)?.setData(data as Json);
  }, [data, ready]);

  // the simulated fault: pulsing marker at the true bus, and fly the zone into view
  useEffect(() => {
    const m = map.current;
    faultMarker.current?.remove();
    faultMarker.current = null;
    if (!m || !ready) return;
    if (!p.trueBus) {                                    // no fault: back to the whole feeder
      m.fitBounds(bbox(p.layout), { padding: 56, duration: 600 });
      return;
    }
    const f = p.layout.features.find((x: Json) => x.properties.kind === "bus" && x.properties.bus === p.trueBus);
    if (!f) return;
    const d = document.createElement("div");
    d.className = "fault-marker";
    d.title = `Simulated fault at bus ${p.trueBus} (ground truth)`;
    d.innerHTML = `<span class="ring"></span><svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/></svg>`;
    faultMarker.current = new maplibregl.Marker({ element: d }).setLngLat(f.geometry.coordinates).addTo(m);
    // zoom to the fault: the true bus, the engine's zone and their DTs
    const buses = new Set([p.trueBus, ...(p.zone?.buses ?? [])]);
    const near = p.layout.features.filter((x: Json) =>
      (x.properties.kind === "bus" || x.properties.kind === "dt") && buses.has(x.properties.bus));
    m.fitBounds(bbox({ features: near }), { padding: { top: 130, bottom: 120, left: 70, right: 70 }, maxZoom: 14.3, duration: 900 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.trueBus, p.zone?.buses.join(","), ready, p.layout]);

  const c = CHROME[p.mode];
  return <div ref={el} className="geomap" style={{ background: c.surface }} />;
}
