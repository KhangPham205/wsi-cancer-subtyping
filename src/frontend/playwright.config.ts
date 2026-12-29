import { defineConfig } from "@playwright/test";

// Browser-level integration: globalSetup spawns two isolated FastAPI backends
// and two Vite preview servers, then the specs drive a real Chromium.
//   clean  -> backend A (:8000) behind preview :4173: one plain synthetic slide, no
//             patch data, no model (the honest empty states).
//   seeded -> backend B (:8001) behind preview :4174: the seed_e2e_fixture.py slides
//             and synthetic models (WSI_ALLOW_SYNTHETIC_MODELS=1).
// workers stays 1: four backends, four previews and Chromium share little RAM.
export default defineConfig({
  testDir: "./tests/browser",
  globalSetup: "./tests/browser/global.setup.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  use: {
    browserName: "chromium",
  },
  projects: [
    {
      name: "clean",
      use: { baseURL: "http://localhost:4173" },
      testMatch: /(viewer|screening-clean|upload)\.spec\.ts/,
    },
    {
      name: "seeded",
      use: { baseURL: "http://localhost:4174" },
      testMatch: /(navigation|analyze|screening|heatmap-perf|assistant|report|a11y)\.spec\.ts/,
    },
    // Phase 15 (15-03 D-64): the assistant-state backends, one spec each by
    // grep tag. Backend C (:8002 -> :4175) is llm-offline; D (:8003 -> :4176)
    // is index-missing. Both seed --only sample with synthetic models plus
    // fake LLM allowed, and never write into the repository data/ tree.
    {
      name: "llm-offline",
      use: { baseURL: "http://localhost:4175" },
      testMatch: /assistant-states\.spec\.ts/,
      grep: /@llm-offline/,
    },
    {
      name: "index-missing",
      use: { baseURL: "http://localhost:4176" },
      testMatch: /assistant-states\.spec\.ts/,
      grep: /@index-missing/,
    },
  ],
});
