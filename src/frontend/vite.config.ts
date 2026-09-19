import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Vite dev server proxies /api -> FastAPI backend on :8000 so the frontend uses
// same-origin /api requests (no hardcoded machine-specific URLs, no CDN assets).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: true,
    exclude: ["**/node_modules/**", "**/dist/**", "tests/browser/**"],
  },
});
