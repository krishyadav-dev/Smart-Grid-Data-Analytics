// Operations API client (src/dashboard/ops.py via /api/ops/*).
import { useCallback, useEffect, useRef, useState } from "react";
import type { Json } from "../api";

export type Role = "operator" | "technician";
export type Incident = Json;

export async function send(path: string, body?: Json, init?: RequestInit): Promise<Json> {
  const r = await fetch(path, {
    method: "POST",
    headers: body instanceof Blob ? { "Content-Type": body.type } : { "Content-Type": "application/json" },
    body: body instanceof Blob ? body : JSON.stringify(body ?? {}),
    ...init,
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `${r.status} ${r.statusText}`);
  return d;
}

export const act = (id: string, action: string, role: Role, extra: Json = {}) =>
  send(`/api/ops/incidents/${id}/actions`, { action, role, ...extra });

/** Incidents, polled every few seconds so the operator and the crew see each other's changes. */
export function useIncidents(everyMs = 3000) {
  const [items, setItems] = useState<Incident[]>([]);
  const [error, setError] = useState<string | null>(null);
  const live = useRef(true);
  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/ops/incidents");
      if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
      const d = await r.json();
      if (live.current) {
        setItems(d);
        setError(null);
      }
    } catch (e) {
      if (live.current) setError(String((e as Error).message || e));
    }
  }, []);
  useEffect(() => {
    live.current = true;
    load();
    const t = window.setInterval(load, everyMs);
    const vis = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", vis);
    return () => {
      live.current = false;
      window.clearInterval(t);
      document.removeEventListener("visibilitychange", vis);
    };
  }, [load, everyMs]);
  /** Put a fresh copy (from an action's response) in the list right away. */
  const upsert = useCallback((inc: Incident) => {
    setItems((xs) => {
      const i = xs.findIndex((x) => x.id === inc.id);
      if (i < 0) return [inc, ...xs];
      const n = xs.slice();
      n[i] = inc;
      return n;
    });
  }, []);
  return { items, error, reload: load, upsert };
}

/** Phone photos are large: scale to at most 1600 px and re-encode as JPEG before upload. */
export async function shrinkPhoto(file: File, max = 1600): Promise<Blob> {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) && !file.type.startsWith("image/")) throw new Error("Choose an image file");
  let bmp: ImageBitmap;
  try {
    bmp = await createImageBitmap(file);
  } catch {
    throw new Error("This image format cannot be read; use a JPEG or PNG photo");
  }
  const k = Math.min(1, max / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * k);
  c.height = Math.round(bmp.height * k);
  c.getContext("2d")!.drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close();
  return await new Promise<Blob>((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error("Could not encode the photo"))), "image/jpeg", 0.85));
}

export function uploadPhoto(id: string, stage: "before" | "after", blob: Blob) {
  return send(`/api/ops/incidents/${id}/photos?stage=${stage}`, blob);
}

export function timeOf(iso?: string | null): string {
  if (!iso) return "–";
  return new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

export function ago(iso?: string | null): string {
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function tone(inc: Incident): "critical" | "warning" | "good" | "neutral" {
  if (!inc.open) return inc.status === "cancelled" ? "neutral" : "good";
  if (inc.status === "fixed") return "good";
  if (inc.level !== "feeder") return "warning";
  return inc.breaker === "open" || inc.status === "alarm" ? "critical" : "warning";
}

export const nf = (n: number | null | undefined) => (n == null ? "–" : Math.round(n).toLocaleString("en-IN"));

// ---------------------------------------------------------------- replay of the recorded live day
export type ReplayState = Json;

/** Replay clock (server side); polled every second while it plays so both roles see the same day. */
export function useReplay() {
  const [state, setState] = useState<ReplayState | null>(null);
  const live = useRef(true);
  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/ops/replay");
      if (r.ok && live.current) setState(await r.json());
    } catch { /* offline: keep the last state */ }
  }, []);
  const playing = state?.status === "playing";
  useEffect(() => {
    live.current = true;
    load();
    const t = window.setInterval(load, playing ? 1000 : 4000);
    return () => { live.current = false; window.clearInterval(t); };
  }, [load, playing]);
  const control = useCallback(async (action: string, speed?: number, date?: string) => {
    const s = await send("/api/ops/replay", { action, ...(speed ? { speed } : {}), ...(date ? { date } : {}) });
    setState(s);
    return s;
  }, []);
  return { state, control };
}

/** Live mode: is the pipeline running, its counters and its latest alerts (/api/ops/live). */
export function useLive() {
  const [state, setState] = useState<Json | null>(null);
  const running = !!state?.running;
  useEffect(() => {
    let live = true;
    const load = async () => {
      try {
        const r = await fetch("/api/ops/live");
        if (r.ok && live) setState(await r.json());
      } catch { /* offline: keep the last state */ }
    };
    load();
    const t = window.setInterval(load, running ? 2000 : 5000);
    return () => { live = false; window.clearInterval(t); };
  }, [running]);
  return state;
}

/** "25 Oct · 16:32" from an ISO time (the simulated clock, shown as written). */
export function simClock(iso?: string | null, withDate = true): string {
  if (!iso) return "–";
  const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
  if (!m) return String(iso);
  const mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(m[2]) - 1];
  return withDate ? `${Number(m[3])} ${mon} · ${m[4]}:${m[5]}` : `${m[4]}:${m[5]}`;
}

/** Today's calendar day and time, in the simulated year 2024. */
export function now2024(): { date: string; time: string } {
  const n = new Date();
  const day = n.getMonth() === 1 ? Math.min(n.getDate(), 28) : n.getDate();
  const q = Math.floor(n.getMinutes() / 15) * 15;
  return { date: `2024-${String(n.getMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`, time: `${String(n.getHours()).padStart(2, "0")}:${String(q).padStart(2, "0")}` };
}
