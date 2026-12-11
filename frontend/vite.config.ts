import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The UI talks only to our backend (/api). In dev, Vite proxies /api to it.
const backend = process.env.ARISTOTLE_APP_BACKEND ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { host: process.env.VITE_HOST ?? "127.0.0.1", port: Number(process.env.VITE_PORT ?? 5173), allowedHosts: [process.env.RAILWAY_PUBLIC_DOMAIN].filter(Boolean) as string[], proxy: { "/api": { target: backend, changeOrigin: false } } },
});
