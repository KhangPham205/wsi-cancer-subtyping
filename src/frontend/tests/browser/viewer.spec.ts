import { expect, test } from "@playwright/test";

/**
 * Browser-level integration: open the viewer on a synthetic pyramidal WSI and
 * verify real Deep Zoom tiles are fetched and rendered end-to-end through
 * OpenSeadragon. OSD 4.x draws tiles to a <canvas> (not <img>), so we assert
 * on tile network requests + a drawn canvas rather than <img> elements.
 */
test("viewer opens a WSI and renders real Deep Zoom tiles", async ({ page }) => {
  const logs: string[] = [];
  const tileRequests: string[] = [];
  page.on("console", (m) => logs.push(`[${m.type()}] ${m.text()}`));
  page.on("pageerror", (e) => logs.push(`[pageerror] ${e.message}`));
  page.on("requestfailed", (r) => logs.push(`[reqfail] ${r.url()} ${r.failure()?.errorText}`));
  page.on("response", (r) => {
    const u = r.url();
    if (u.includes("slide_files/") && u.endsWith(".jpeg")) {
      tileRequests.push(`${r.status()} ${u}`);
    }
  });

  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();
  await page.locator(".slide-item").first().click();
  await expect(page.getByTestId("metadata-panel")).toContainText("4,096 px");

  // The zoom readout only appears once status === "ready" (image opened).
  const dump = async () => {
    const box = await page.getByTestId("wsi-canvas").boundingBox();
    const hud = await page.getByTestId("wsi-hud").textContent();
    const canvasCount = await page.locator(".openseadragon-canvas").count();
    await page.screenshot({ path: "test-results/viewer-state.png", fullPage: true });
    return `box=${JSON.stringify(box)} hud="${hud}" osdCanvasCount=${canvasCount}\nTILES:\n${tileRequests.join("\n")}\nCONSOLE:\n${logs.join("\n")}`;
  };

  // Wait for the viewer to report a zoom level (image opened successfully).
  try {
    await expect(page.getByTestId("wsi-hud")).toContainText(/zoom [\d.]+×/, { timeout: 15_000 });
  } catch {
    throw new Error(`Viewer never reached ready state.\n${await dump()}`);
  }

  // Tiles load progressively after the open event — poll until at least one
  // Deep Zoom tile request arrives, then assert all returned HTTP 200.
  await expect.poll(
    () => tileRequests.length,
    { timeout: 15_000, message: "waiting for Deep Zoom tile requests" },
  ).toBeGreaterThan(0);
  for (const entry of tileRequests) {
    expect(entry.startsWith("200")).toBeTruthy();
  }

  // OSD canvas element must exist and have non-zero size.
  const canvasBox = await page.locator(".openseadragon-canvas").first().boundingBox();
  expect(canvasBox).not.toBeNull();
  expect(canvasBox!.height, `osd canvas has 0 height\n${await dump()}`).toBeGreaterThan(0);

  // Click the viewer → level-0 pixel coordinate readout appears.
  await page.getByTestId("wsi-canvas").click();
  await expect(page.getByTestId("coord-readout")).toBeVisible({ timeout: 5_000 });
  await expect(page.getByTestId("coord-readout")).toContainText(/img \(\d+, \d+\) px/);

  // Phase 3: the Advanced tab reports real prerequisites honestly
  // (no saved patch data, no encoder weights, no trained model in this setup).
  await page.getByTestId("right-tab-analysis").click();
  const analysis = page.getByTestId("analysis-panel");
  await expect(analysis.getByTestId("analysis-no-patch-data")).toBeVisible({ timeout: 10_000 });
  await expect(analysis.getByTestId("analysis-model-unavailable")).toContainText(
    "Model unavailable — training/checkpoint required.",
  );
  await expect(analysis.getByTestId("analysis-encoder-unavailable")).toBeVisible();
  await expect(analysis.getByTestId("analysis-prediction")).toHaveCount(0);
});

test("the overlay canvas covers exactly the viewer on a scaled display", async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, deviceScaleFactor: 1.5 });
  try {
    const page = await context.newPage();
    await page.goto("/");
    await page.locator(".slide-item").first().click();
    await expect(page.getByTestId("wsi-hud")).toContainText(/zoom [\d.]+×/, { timeout: 15_000 });
    const viewer = await page.getByTestId("wsi-canvas").boundingBox();
    const overlay = await page.getByTestId("wsi-overlay").boundingBox();
    expect(overlay).toEqual(viewer);
  } finally {
    await context.close();
  }
});
