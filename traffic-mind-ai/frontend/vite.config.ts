import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const target = process.env.TM_BACKEND || "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: "127.0.0.1",
    proxy: { "/api": target, "/ws": { target, ws: true } },
  },
  build: { chunkSizeWarningLimit: 1500 },
});
