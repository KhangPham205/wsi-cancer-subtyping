import { defineConfig } from "vitest/config";
// loadEnv is not re-exported by vitest/config, so it comes from vite directly.
import { loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// Vite dev server and preview proxy /api -> FastAPI backend so the frontend uses
// same-origin /api requests (no hardcoded machine-specific URLs, no CDN assets).
// The target defaults to :8000 and is overridden by WSI_API_PROXY_TARGET (read
// through loadEnv, so no `process` / node:* types are needed). The browser test
// harness uses it to point a second preview at a second, seeded backend (D-52).
export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, ".", "WSI_").WSI_API_PROXY_TARGET ?? "http://localhost:8000";
  return {
    plugins: [react()],
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        "/api": {
          target,
          changeOrigin: true,
        },
      },
    },
    preview: {
      port: 4173,
      proxy: {
        "/api": {
          target,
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
  };
});
