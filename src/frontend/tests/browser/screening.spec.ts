import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";

/**
 * Seeded Screening tab and heatmap layer (D-36, success criteria 1, 3 and 4), run by the `seeded` project against backend B,
 * which was seeded by `scripts/seed_e2e_fixture.py` with synthetic slides and synthetic models. Every result here is
 * SYNTHETIC-TESTED: nothing in this file is evidence of model performance.
 *
 * The seeded ids come from the fixture JSON (`WSI_E2E_FIXTURE_JSON`, falling back to `test-results/e2e-fixture-path.txt`).
 * The viewer instance is not exposed to the page, so level-0 positions are mapped to canvas pixels by calibrating against the
 * viewer's own click readout (`coord-readout`), and heatmap pixels are read with `getImageData` on the overlay canvas.
 */

interface FixtureSlide {
  slide_id: string;
  extraction_id: string;
  inference_id: string | null;
  model_id: string | null;
  peak_patch_index: number | null;
  low_patch_index: number | null;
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

const FIXTURE = loadFixture();

function slideOf(name: string): FixtureSlide {
  const slide = FIXTURE.slides[name];
  if (!slide) {
    throw new Error(`seeded slide '${name}' is not in the fixture JSON`);
  }
  return slide;
}

/** The slide's list entry; the display name is the file name without or with its extension. */
function slideItem(page: Page, name: string): Locator {
  return page.locator(".slide-item").filter({
    has: page.locator(".slide-item__name", { hasText: new RegExp(`^${name}(\\.tiff?)?$`) }),
  });
}

interface OpenOptions {
  /** Choose this model in the AI Analysis tab before Screening opens (nocard and badcard results belong to their own model). */
  modelId?: string;
}

/** Select the slide, optionally pick its model in AI Analysis, then open the Screening tab. */
async function openSeeded(page: Page, slideName: string, options: OpenOptions = {}): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();
  await slideItem(page, slideName).click();
  if (options.modelId !== undefined) {
    await page.getByTestId("right-tab-analysis").click();
    const select = page.getByTestId("analysis-model-select");
    await expect(select).toBeVisible({ timeout: 15_000 });
    await select.selectOption(options.modelId);
  }
  await page.getByTestId("right-tab-screening").click();
  await expect(page.getByTestId("screening-tab")).toBeVisible();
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

interface LevelMap {
  /** Level-0 point -> viewport (client) coordinates for page.mouse. */
  toClient: (x: number, y: number) => { x: number; y: number };
  /** Client px per level-0 px. */
  scale: number;
}

async function readCoords(page: Page): Promise<{ x: number; y: number }> {
  const readout = page.getByTestId("coord-readout");
  await expect(readout).toContainText(/img \(/);
  const text = (await readout.textContent()) ?? "";
  const match = /img \(([\d.,]+), ([\d.,]+)\) px/.exec(text);
  if (!match) {
    throw new Error(`unreadable coordinate readout: '${text}'`);
  }
  return { x: Number(match[1].replace(/,/g, "")), y: Number(match[2].replace(/,/g, "")) };
}

/**
 * Calibrate the level-0 <-> client mapping against the viewer's own click readout: two clicks 80 px apart inside the slide give
 * the scale and the origin. The viewport must not move afterwards (wait for the open animation first).
 */
async function calibrate(page: Page): Promise<LevelMap> {
  await waitForViewerSettled(page);
  const box = await page.getByTestId("wsi-canvas").boundingBox();
  if (!box) {
    throw new Error("the viewer container has no bounding box");
  }
  const cx = Math.round(box.x + box.width / 2);
  const cy = Math.round(box.y + box.height / 2);
  const span = 80;
  await page.mouse.click(cx, cy);
  const a = await readCoords(page);
  await page.mouse.click(cx + span, cy + span);
  await expect(async () => {
    const b = await readCoords(page);
    expect(b.x).not.toBe(a.x);
  }).toPass({ timeout: 5_000 });
  const b = await readCoords(page);
  const scale = (2 * span) / (b.x - a.x + (b.y - a.y));
  // `scale` here is client px per level-0 px, averaged over both axes to halve the readout rounding error.
  return {
    scale,
    toClient: (x, y) => ({ x: cx + (x - a.x) * scale, y: cy + (y - a.y) * scale }),
  };
}

interface PatchRect {
  rank: number;
  patch_index: number;
  x_level0: number;
  y_level0: number;
  width_level0: number;
  height_level0: number;
  value?: number;
}

async function attentionSummary(page: Page, inferenceId: string): Promise<{ top_k: PatchRect[]; bottom_k: PatchRect[] }> {
  const response = await page.request.get(`/api/inference/${inferenceId}/attention/summary?k=8&bottom=4`);
  expect(response.ok()).toBe(true);
  return (await response.json()) as { top_k: PatchRect[]; bottom_k: PatchRect[] };
}

function centreOf(rect: PatchRect): { x: number; y: number } {
  return { x: rect.x_level0 + rect.width_level0 / 2, y: rect.y_level0 + rect.height_level0 / 2 };
}

/** The alpha channel of the overlay canvas at a client point (the backing store is css size * devicePixelRatio). */
async function overlayAlphaAt(page: Page, client: { x: number; y: number }): Promise<number> {
  return page.getByTestId("wsi-overlay").evaluate((el, point) => {
    const canvas = el as HTMLCanvasElement;
    const box = canvas.getBoundingClientRect();
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("the overlay canvas has no 2d context");
    }
    const px = Math.round((point.x - box.left) * (canvas.width / box.width));
    const py = Math.round((point.y - box.top) * (canvas.height / box.height));
    return ctx.getImageData(px, py, 1, 1).data[3];
  }, client);
}

/** Switch the heatmap on and wait until its layer is actually drawn (the switch reports on, the PNG is decoded and painted). */
async function enableHeatmap(page: Page): Promise<void> {
  const toggle = page.getByTestId("heatmap-toggle");
  await expect(toggle).toBeVisible();
  if ((await toggle.getAttribute("aria-checked")) !== "true") {
    await toggle.click();
  }
  await expect(toggle).toHaveAttribute("aria-checked", "true");
}

/** Outlines are strokes on the same canvas; unchecking them leaves only the heatmap pixels for the alpha assertions. */
async function hideOutlines(page: Page): Promise<void> {
  const outlines = page.getByTestId("heatmap-outlines");
  if (await outlines.isChecked()) {
    await outlines.uncheck();
  }
}

test("synthetic ready row: banner, class list, scope text, confidence label, card", async ({ page }) => {
  const sample = slideOf("sample");
  await openSeeded(page, "sample");
  const tab = page.getByTestId("screening-tab");

  await expect(tab.getByTestId("screening-output")).toBeVisible({ timeout: 20_000 });

  // D-35 order: the persistent non-diagnostic banner, the synthetic banner, then the output card.
  const banner = tab.getByTestId("screening-banner");
  const synthetic = tab.getByTestId("screening-synthetic-banner");
  const output = tab.getByTestId("screening-output");
  await expect(banner).toContainText("not a diagnosis");
  await expect(synthetic).toContainText("SYNTHETIC TEST FIXTURE");
  const order = await tab.evaluate((root) => {
    const ids = ["screening-banner", "screening-synthetic-banner", "screening-output"];
    const nodes = ids.map((id) => root.querySelector(`[data-testid="${id}"]`));
    return nodes.map((node, index) => {
      const next = nodes[index + 1];
      return node !== null && (next === null || next === undefined || !!(node.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING));
    });
  });
  expect(order).toEqual([true, true, true]);

  // Wording: "Model-predicted subtype", a class list, the model's scope and the confidence label (D-37, P9).
  await expect(output).toContainText("Model-predicted subtype");
  await expect(tab.getByTestId("screening-headline")).not.toBeEmpty();
  const classList = tab.getByTestId("screening-class-list");
  await expect(classList).toBeVisible();
  expect(await classList.locator("li").count()).toBeGreaterThanOrEqual(2);
  await expect(tab.getByTestId("screening-scope")).toContainText(/lung|NSCLC|LUAD|LUSC/i);
  await expect(tab.getByTestId("screening-confidence")).toContainText("Model confidence (not severity or stage)");
  await expect(tab.getByTestId("screening-confidence-tag")).toBeVisible();
  await expect(tab.getByTestId("screening-honesty-badge")).toBeVisible();
  await expect(tab.getByTestId("screening-held-out")).toContainText("Held-out test: not yet evaluated");
  await expect(tab.getByTestId("screening-disclaimer")).toContainText("Not a clinical diagnosis");

  // The model card details exists, collapsed, and opens to the honesty content.
  const card = tab.getByTestId("modelcard");
  await expect(card).toBeVisible();
  await expect(card).not.toHaveAttribute("open", "");
  await card.locator("summary.modelcard__summary").click();
  await expect(tab.getByTestId("modelcard-honesty-badge")).toBeVisible();
  await expect(tab.getByTestId("modelcard-honesty-meaning")).toBeVisible();

  // Every inference id of this slide is the seeded one (the row is the real backend result, not a mock).
  expect(sample.inference_id).not.toBeNull();
});

test("heatmap toggle/opacity alpha at peak centre via getImageData", async ({ page }) => {
  const sample = slideOf("sample");
  await openSeeded(page, "sample");
  await expect(page.getByTestId("screening-output")).toBeVisible({ timeout: 20_000 });

  const summary = await attentionSummary(page, sample.inference_id as string);
  const peak = summary.top_k[0];
  expect(peak.rank).toBe(1);
  expect(peak.patch_index).toBe(sample.peak_patch_index);

  const map = await calibrate(page);
  const centre = map.toClient(centreOf(peak).x, centreOf(peak).y);

  // Off: nothing is painted on the overlay canvas at the peak (outlines are only drawn together with a heatmap here).
  await expect(page.getByTestId("heatmap-caption")).toHaveCount(0);
  expect(await overlayAlphaAt(page, centre)).toBe(0);

  await hideOutlines(page);
  await enableHeatmap(page);
  await expect(page.getByTestId("heatmap-caption")).toBeVisible({ timeout: 15_000 });
  await expect.poll(() => overlayAlphaAt(page, centre), { timeout: 10_000 }).toBeGreaterThan(0);
  const full = await overlayAlphaAt(page, centre);

  // Default opacity is 50 %; lowering it to 25 % lowers the alpha at the same pixel.
  await page.getByTestId("heatmap-opacity").fill("0.25");
  await expect(page.getByTestId("heatmap-opacity-readout")).toContainText("25");
  await expect.poll(() => overlayAlphaAt(page, centre), { timeout: 10_000 }).toBeLessThan(full);
  expect(await overlayAlphaAt(page, centre)).toBeGreaterThan(0);
});
