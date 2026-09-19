import { defineConfig } from "@playwright/test";

// Browser-level integration: globalSetup spawns the FastAPI backend (with a
// synthetic WSI) and the Vite preview server, then the spec drives a real
// Chromium to open the viewer and render Deep Zoom tiles end-to-end.
export default defineConfig({
  testDir: "./tests/browser",
  globalSetup: "./tests/browser/global.setup.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: "http://localhost:4173",
    browserName: "chromium",
  },
});
