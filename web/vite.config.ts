import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the API runs on uvicorn (port 8700). In production nginx serves dist/ and
// proxies /api, so the app always calls relative /api paths.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.PROPCLUE_API ?? "http://127.0.0.1:8700", changeOrigin: false } },
  },
  build: {
    sourcemap: false,  // no source maps on the public site
    chunkSizeWarningLimit: 1200,
    rollupOptions: { output: { manualChunks: { maplibre: ["maplibre-gl"], react: ["react", "react-dom", "react-router", "@tanstack/react-query"] } } },
  },
});
