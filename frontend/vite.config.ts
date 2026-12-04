import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The UI talks only to our backend (/api). In dev, Vite proxies /api to it.
const backend = process.env.ARISTOTLE_APP_BACKEND ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, proxy: { "/api": { target: backend, changeOrigin: false } } },
});
