import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The UI talks only to our backend (/api). In dev, Vite proxies /api to it.
const backend = process.env.ANTON_BACKEND ?? "http://127.0.0.1:8000";

// One setting for the server and the web app, so the two cannot disagree about who can sign in.
const signIn = process.env.VITE_DYNAMIC_ENVIRONMENT_ID || process.env.DYNAMIC_ENVIRONMENT_ID || "";

export default defineConfig({
  define: { "import.meta.env.VITE_DYNAMIC_ENVIRONMENT_ID": JSON.stringify(signIn) },
  plugins: [react()],
  server: { host: process.env.VITE_HOST ?? "127.0.0.1", port: Number(process.env.VITE_PORT ?? 5173), allowedHosts: [process.env.RAILWAY_PUBLIC_DOMAIN].filter(Boolean) as string[], proxy: { "/api": { target: backend, changeOrigin: false } } },
});
