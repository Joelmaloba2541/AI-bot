import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the UI runs on Vite and proxies /api to Django.
// In production the UI is built into frontend/dist and served by Django,
// so assets live under /static/.
export default defineConfig(({ command }) => ({
  plugins: [react()],
  base: command === "build" ? "/static/" : "/",
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
}));
