import { expect, test } from "@playwright/test";
import type { Download, Locator, Page } from "@playwright/test";
import { expectPdfChecksOk, reportJsonFor } from "./helpers/pdf";

/**
 * Seeded report E2E (15-03 D-65), run by the `seeded` project against
 * backend B: create to download in EN plus VI, with `pdf_checks check`
 * all-true on both downloads. Every result is SYNTHETIC-TESTED.
 */

test.setTimeout(120_000);

function slideItem(page: Page, name: string): Locator {
  return page.locator(".slide-item").filter({
    has: page.locator(".slide-item__name", { hasText: new RegExp(`^${name}(\\.tiff?)?$`) }),
  });
}

async function openAssistant(page: Page, slideName: string): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();
  await slideItem(page, slideName).click();
  await page.getByTestId("right-tab-screening").click();
  await expect(page.getByTestId("screening-tab")).toBeVisible();
  await expect(page.getByTestId("assistant-section")).toBeVisible();
  await expect(page.getByTestId("report-panel")).toBeVisible();
}

async function createAndDownload(page: Page, slideName: string): Promise<Download> {
  await page.getByTestId("report-create").click();
  await expect(page.getByTestId("report-download")).toBeVisible({ timeout: 90_000 });
  const pending = page.waitForEvent("download");
  await page.getByTestId("report-download").click();
  return pending;
}

test("EN report create to download passes every pdf check", async ({ page }) => {
  await openAssistant(page, "sample");
  const download = await createAndDownload(page, "sample");
  const pdfPath = await download.path();
  if (!pdfPath) {
    throw new Error("download produced no path");
  }
  expectPdfChecksOk(pdfPath, reportJsonFor("sample", download));
});

test("VI report create to download passes every pdf check", async ({ page }) => {
  await openAssistant(page, "sample");
  await page.getByTestId("report-language").selectOption("vi");
  const download = await createAndDownload(page, "sample");
  const pdfPath = await download.path();
  if (!pdfPath) {
    throw new Error("download produced no path");
  }
  expectPdfChecksOk(pdfPath, reportJsonFor("sample", download));
});
