import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Cloud previews expose the dev server under a per-session hostname. Keep the
// allowlist env-driven rather than pinning a hostname into the repository.
const previewHosts = (process.env.LNCRAWL_PREVIEW_HOSTS ?? "")
  .split(",")
  .map((host) => host.trim())
  .filter(Boolean);

const backendProxy = {
  "/api": {
    target: "http://127.0.0.1:8181",
    changeOrigin: true,
  },
  "/static": {
    target: "http://127.0.0.1:8181",
    changeOrigin: true,
  },
  "/health": {
    target: "http://127.0.0.1:8181",
    changeOrigin: true,
  },
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: true,
    port: 5173,
    allowedHosts: previewHosts.length > 0 ? previewHosts : undefined,
    proxy: backendProxy,
  },
  preview: {
    host: true,
    port: 3000,
    allowedHosts: previewHosts.length > 0 ? previewHosts : undefined,
    proxy: backendProxy,
  },
});
