import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: the FastAPI service (python -m src.dashboard) on 8100; /api is proxied.
// Build: web/dist, served by the same service.
export default defineConfig({
  plugins: [react()],
  // SG_API overrides the API origin (e.g. a second backend on another port).
  server: { host: "127.0.0.1", port: 5173, proxy: { "/api": (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env.SG_API || "http://127.0.0.1:8100" } },
  build: {
    outDir: "dist",
    chunkSizeWarningLimit: 1800,
    rollupOptions: { output: { manualChunks: { mapbox: ["mapbox-gl"], maplibre: ["maplibre-gl"], echarts: ["echarts"] } } },
  },
});
