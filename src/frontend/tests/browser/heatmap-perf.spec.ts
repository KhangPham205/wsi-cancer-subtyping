import { spawnSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { loadavg } from "node:os";
import { chromium, expect, test } from "@playwright/test";
import type { Browser, Locator, Page } from "@playwright/test";

/**
 * Frame-time measurement of the heatmap layer (D-53, success criterion 2, XAI-03), run by the `seeded` project against backend B
 * on the dense.tif fixture (31,329 overlapping cells). SYNTHETIC-TESTED: this measures the viewer and the heatmap layer, it is no
 * evidence of model performance.
 *
 * `frame_main_ms` (the gated value) is the span from OpenSeadragon's `viewport.update` to the end of our `update-viewport`
 * handler for frames that carry a `viewport-change`. It covers the spring update, tile selection, the canvas tile draw and our
 * overlay draw. It excludes browser style/paint/composite and asynchronous tile decode. `overlay_ms` is a diagnostic only.
 *
 * For each device pixel ratio (1 and 2, separate browser contexts) the same scripted wheel-zoom and drag sequence runs with the
 * heatmap off (the baseline) and then with the heatmap and outlines on, until at least 300 viewport-change frames exist.
 *
 * The spec fails only when a measurement is invalid (fewer than 300 frames, no `t0_source`, heatmap not drawn); it never fails on
 * the 16 ms value itself, which is reported with its status string (D-53) in `test-results/heatmap-perf.json`.
 *
 * `WSI_PERF_CHROMIUM_ARGS` (space separated) adds Chromium launch flags, for the GPU-flags retry; they are recorded in the JSON.
 */

const MIN_FRAMES = 300;
const MAX_BLOCKS = 60;
const GATE_MS = 16;
const VIEWPORT = { width: 1440, height: 900 };
const OUTPUT = "test-results/heatmap-perf.json";
const EXCLUDES = "style/paint/composite and asynchronous tile decode";

interface FixtureSlide {
  slide_id: string;
  extraction_id: string;
  inference_id: string | null;
  model_id: string | null;
  patch_count: number;
}

interface Fixture {
  slides: Record<string, FixtureSlide>;
}

function loadFixture(): Fixture {
  const fromEnv = process.env.WSI_E2E_FIXTURE_JSON;
  const path =
    fromEnv !== undefined && fromEnv !== ""
      ? fromEnv
      : readFileSync("test-results/e2e-fixture-path.txt", "utf8").trim();
  return JSON.parse(readFileSync(path, "utf8")) as Fixture;
}

function slideItem(page: Page, name: string): Locator {
  return page.locator(".slide-item").filter({
    has: page.locator(".slide-item__name", { hasText: new RegExp(`^${name}(\\.tiff?)?$`) }),
  });
}

/** Percentile by linear interpolation between order statistics (the numpy default). */
function percentile(values: number[], p: number): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const rank = (p / 100) * (sorted.length - 1);
  const low = Math.floor(rank);
  const high = Math.ceil(rank);
  return sorted[low] + (sorted[high] - sorted[low]) * (rank - low);
}

function round(value: number | null): number | null {
  return value === null ? null : Math.round(value * 1000) / 1000;
}

interface Dist {
  n: number;
  p50: number | null;
  p95: number | null;
  max: number | null;
}

function dist(values: number[]): Dist {
  return {
    n: values.length,
    p50: round(percentile(values, 50)),
    p95: round(percentile(values, 95)),
    max: round(values.length === 0 ? null : Math.max(...values)),
  };
}

interface Collected {
  frames: number[];
  tileOnlyFrames: number[];
  overlay: number[];
  t0_source: string;
  raf: number[];
  loaf_count: number;
  loaf_total_ms: number;
  loaf_supported: boolean;
}

/** Installed before any page script: the D-53 recorder plus informational rAF-interval and long-animation-frame probes. */
function installProbes(): void {
  const w = window as unknown as Record<string, unknown>;
  w.__WSI_PERF__ = { frames: [], tileOnlyFrames: [], overlay: [], t0_source: "" };
  const extra = { collecting: false, raf: [] as number[], loaf_count: 0, loaf_total_ms: 0, loaf_supported: false };
  w.__WSI_PERF_EXTRA__ = extra;
  let last = 0;
  const tick = (now: number) => {
    if (extra.collecting && last > 0) extra.raf.push(now - last);
    last = now;
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  try {
    const observer = new PerformanceObserver((list) => {
      if (!extra.collecting) return;
      for (const entry of list.getEntries()) {
        extra.loaf_count += 1;
        extra.loaf_total_ms += entry.duration;
      }
    });
    observer.observe({ type: "long-animation-frame", buffered: false });
    extra.loaf_supported = true;
  } catch {
    extra.loaf_supported = false;
  }
}

async function resetCollection(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as {
      __WSI_PERF__: { frames: number[]; tileOnlyFrames: number[]; overlay: number[] };
      __WSI_PERF_EXTRA__: { collecting: boolean; raf: number[]; loaf_count: number; loaf_total_ms: number };
    };
    w.__WSI_PERF__.frames.length = 0;
    w.__WSI_PERF__.tileOnlyFrames.length = 0;
    w.__WSI_PERF__.overlay.length = 0;
    w.__WSI_PERF_EXTRA__.raf.length = 0;
    w.__WSI_PERF_EXTRA__.loaf_count = 0;
    w.__WSI_PERF_EXTRA__.loaf_total_ms = 0;
    w.__WSI_PERF_EXTRA__.collecting = true;
  });
}

async function readCollection(page: Page): Promise<Collected> {
  return page.evaluate(() => {
    const w = window as unknown as {
      __WSI_PERF__: { frames: number[]; tileOnlyFrames: number[]; overlay: number[]; t0_source: string };
      __WSI_PERF_EXTRA__: {
        collecting: boolean;
        raf: number[];
        loaf_count: number;
        loaf_total_ms: number;
        loaf_supported: boolean;
      };
    };
    w.__WSI_PERF_EXTRA__.collecting = false;
    return {
      frames: [...w.__WSI_PERF__.frames],
      tileOnlyFrames: [...w.__WSI_PERF__.tileOnlyFrames],
      overlay: [...w.__WSI_PERF__.overlay],
      t0_source: w.__WSI_PERF__.t0_source,
      raf: [...w.__WSI_PERF_EXTRA__.raf],
      loaf_count: w.__WSI_PERF_EXTRA__.loaf_count,
      loaf_total_ms: w.__WSI_PERF_EXTRA__.loaf_total_ms,
      loaf_supported: w.__WSI_PERF_EXTRA__.loaf_supported,
    };
  });
}

async function frameCount(page: Page): Promise<number> {
  return page.evaluate(() => (window as unknown as { __WSI_PERF__: { frames: number[] } }).__WSI_PERF__.frames.length);
}

/** Number of non-transparent samples on a coarse grid of the overlay canvas: the heatmap is painted when this is > 0. */
async function paintedSamples(page: Page): Promise<number> {
  return page.getByTestId("wsi-overlay").evaluate((el) => {
    const canvas = el as HTMLCanvasElement;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("the overlay canvas has no 2d context");
    let painted = 0;
    for (let i = 1; i < 32; i += 1) {
      for (let j = 1; j < 20; j += 1) {
        const px = Math.round((canvas.width * i) / 32);
        const py = Math.round((canvas.height * j) / 20);
        if (ctx.getImageData(px, py, 1, 1).data[3] > 0) painted += 1;
      }
    }
    return painted;
  });
}

/** Wait until the viewer reports a zoom level and the zoom has stopped changing (the open animation is over). */
async function waitForViewerSettled(page: Page): Promise<void> {
  const hud = page.getByTestId("wsi-hud");
  await expect(hud).toContainText(/zoom [\d.]+×/, { timeout: 15_000 });
  let previous = "";
  await expect
    .poll(
      async () => {
        const text = (await hud.textContent()) ?? "";
        const settled = text === previous;
        previous = text;
        return settled;
      },
      { intervals: [400], timeout: 15_000 },
    )
    .toBe(true);
}

/** One deterministic block: zoom in six notches, drag away and back, zoom out six notches. */
async function scriptedBlock(page: Page, centre: { x: number; y: number }): Promise<void> {
  await page.mouse.move(centre.x, centre.y);
  for (let i = 0; i < 6; i += 1) {
    await page.mouse.wheel(0, -120);
    await page.waitForTimeout(60);
  }
  await page.waitForTimeout(400);
  for (const sign of [1, -1]) {
    await page.mouse.move(centre.x, centre.y);
    await page.mouse.down();
    for (let step = 1; step <= 12; step += 1) {
      await page.mouse.move(centre.x + sign * step * 18, centre.y + sign * step * 10);
      await page.waitForTimeout(16);
    }
    await page.mouse.up();
    await page.waitForTimeout(250);
  }
  for (let i = 0; i < 6; i += 1) {
    await page.mouse.wheel(0, 120);
    await page.waitForTimeout(60);
  }
  await page.waitForTimeout(500);
}

async function runSequence(page: Page, centre: { x: number; y: number }): Promise<number> {
  await resetCollection(page);
  let blocks = 0;
  while ((await frameCount(page)) < MIN_FRAMES && blocks < MAX_BLOCKS) {
    await scriptedBlock(page, centre);
    blocks += 1;
  }
  return blocks;
}

interface RunResult {
  blocks: number;
  frames: Dist;
  tile_only_frames: Dist;
  overlay_ms: Dist;
  raf_interval_ms: Dist;
  long_animation_frames: { supported: boolean; count: number; total_ms: number };
  t0_source: string;
  overlay_painted_samples_before: number;
  overlay_painted_samples_after: number;
}

async function measure(page: Page, centre: { x: number; y: number }): Promise<RunResult> {
  // Warm-up (unmeasured): one block so tile fetches, JIT and the first overlay draws are out of the way.
  await scriptedBlock(page, centre);
  await waitForViewerSettled(page);
  const before = await paintedSamples(page);
  const blocks = await runSequence(page, centre);
  const collected = await readCollection(page);
  const after = await paintedSamples(page);
  return {
    blocks,
    frames: dist(collected.frames),
    tile_only_frames: dist(collected.tileOnlyFrames),
    overlay_ms: dist(collected.overlay),
    raf_interval_ms: dist(collected.raf),
    long_animation_frames: {
      supported: collected.loaf_supported,
      count: collected.loaf_count,
      total_ms: round(collected.loaf_total_ms) ?? 0,
    },
    t0_source: collected.t0_source,
    overlay_painted_samples_before: before,
    overlay_painted_samples_after: after,
  };
}

/** D-53: MET only on frame_main_ms p95 < 16 ms with the heatmap on; environment-limited when the baseline already misses. */
function frameStatus(onP95: number | null, offP95: number | null): string {
  if (onP95 !== null && onP95 < GATE_MS) return "MET";
  if (offP95 !== null && offP95 >= GATE_MS) return "NOT MET, environment-limited";
  return "NOT MET";
}

async function openDense(page: Page, slideName: string, modelId: string): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();
  await slideItem(page, slideName).click();
  await page.getByTestId("right-tab-analysis").click();
  const select = page.getByTestId("analysis-model-select");
  await expect(select).toBeVisible({ timeout: 15_000 });
  await select.selectOption(modelId);
  await page.getByTestId("right-tab-screening").click();
  await expect(page.getByTestId("screening-tab")).toBeVisible();
  await expect(page.getByTestId("screening-output")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("results-tab-heatmap").click();
}

async function enableHeatmapWithOutlines(page: Page): Promise<void> {
  const toggle = page.getByTestId("heatmap-toggle");
  await expect(toggle).toBeVisible();
  if ((await toggle.getAttribute("aria-checked")) !== "true") {
    await toggle.click();
  }
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  const outlines = page.getByTestId("heatmap-outlines");
  if (!(await outlines.isChecked())) {
    await outlines.check();
  }
  await expect(page.getByTestId("heatmap-caption")).toBeVisible({ timeout: 20_000 });
  // The PNG is decoded and painted once the overlay canvas holds non-transparent pixels.
  await expect.poll(() => paintedSamples(page), { timeout: 20_000, intervals: [250] }).toBeGreaterThan(0);
}

/** Competing load around a run (D-54 drift handling): 1-minute load average and GPU utilisation, numbers only. */
function loadSnapshot(): { load1: number; gpu_util_percent: number | null } {
  const smi = spawnSync("nvidia-smi", ["--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], { encoding: "utf8" });
  const first = smi.status === 0 ? Number(smi.stdout.split("\n")[0].trim()) : Number.NaN;
  return { load1: Math.round(loadavg()[0] * 100) / 100, gpu_util_percent: Number.isFinite(first) ? first : null };
}

function launchFlags(): string[] {
  const raw = process.env.WSI_PERF_CHROMIUM_ARGS;
  return raw === undefined || raw.trim() === "" ? [] : raw.trim().split(/\s+/);
}

test("heatmap frame time on dense.tif at DPR 1 and 2, heatmap on versus off", async ({}, testInfo) => {
  test.setTimeout(900_000);
  const fixture = loadFixture();
  const dense = fixture.slides.dense;
  if (!dense || dense.model_id === null) {
    throw new Error("the seeded dense slide or its model is missing from the fixture JSON");
  }
  const baseURL = testInfo.project.use.baseURL;
  if (baseURL === undefined) {
    throw new Error("the seeded project has no baseURL");
  }

  const flags = launchFlags();
  const loadBefore = loadSnapshot();
  const browser: Browser = await chromium.launch({ args: flags });
  const perDpr: Record<string, unknown>[] = [];
  const t0Sources = new Set<string>();
  try {
    for (const dpr of [1, 2]) {
      const context = await browser.newContext({ baseURL, deviceScaleFactor: dpr, viewport: VIEWPORT });
      try {
        await context.addInitScript(installProbes);
        const page = await context.newPage();
        await openDense(page, "dense", dense.model_id);
        await waitForViewerSettled(page);
        const box = await page.getByTestId("wsi-canvas").boundingBox();
        if (!box) throw new Error("the viewer container has no bounding box");
        const centre = { x: Math.round(box.x + box.width / 2), y: Math.round(box.y + box.height / 2) };

        // Heatmap off: the baseline. The Screening tab is open but the heatmap switch is off by default.
        await expect(page.getByTestId("heatmap-toggle")).toHaveAttribute("aria-checked", "false");
        const off = await measure(page, centre);

        // Heatmap and outlines on, same sequence.
        await enableHeatmapWithOutlines(page);
        const on = await measure(page, centre);

        // Validity (the only assertions): enough frames, a t0 source, and the heatmap actually drawn.
        expect(off.frames.n, `DPR ${dpr} heatmap-off frames`).toBeGreaterThanOrEqual(MIN_FRAMES);
        expect(on.frames.n, `DPR ${dpr} heatmap-on frames`).toBeGreaterThanOrEqual(MIN_FRAMES);
        expect(on.t0_source, `DPR ${dpr} t0_source`).not.toBe("");
        expect(off.t0_source, `DPR ${dpr} t0_source (off)`).not.toBe("");
        expect(on.overlay_painted_samples_before, `DPR ${dpr} heatmap drawn before the sequence`).toBeGreaterThan(0);
        expect(on.overlay_painted_samples_after, `DPR ${dpr} heatmap drawn after the sequence`).toBeGreaterThan(0);
        t0Sources.add(on.t0_source);
        t0Sources.add(off.t0_source);

        const onP95 = on.frames.p95;
        const offP95 = off.frames.p95;
        perDpr.push({
          dpr,
          viewport: VIEWPORT,
          heatmap_on: on,
          heatmap_off: off,
          delta_p95_on_minus_off_ms: onP95 !== null && offP95 !== null ? round(onP95 - offP95) : null,
          gate_ms: GATE_MS,
          status: frameStatus(onP95, offP95),
        });
      } finally {
        await context.close();
      }
    }
    const chromiumVersion = browser.version();
    const result = {
      schema_note: "raw spec output; experiments/benchmarks/record_frame_time.py adds the schema and the hardware block",
      honesty_level: "SYNTHETIC-TESTED",
      role: "dense",
      cells: dense.patch_count,
      t0_source: [...t0Sources].sort().join(" | "),
      excludes: EXCLUDES,
      min_frames: MIN_FRAMES,
      chromium_version: chromiumVersion,
      launch_flags: flags,
      competing_load: { before: loadBefore, after: loadSnapshot() },
      per_dpr: perDpr,
    };
    mkdirSync("test-results", { recursive: true });
    writeFileSync(OUTPUT, `${JSON.stringify(result, null, 2)}\n`);
  } finally {
    await browser.close();
  }
});
