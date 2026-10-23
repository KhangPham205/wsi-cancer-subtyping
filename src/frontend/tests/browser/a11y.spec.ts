import { expect, test } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";
import { AxeBuilder } from "@axe-core/playwright";

/**
 * Assistant accessibility gate (15-03 D-66), run by the `seeded` project
 * against backend B: zero WCAG 2.1 AA violations on the four scoped states
 * (insight rendered, drawer open, chat with badges, report history). The
 * full-page scan is logged, never gating: it flags the known unlabelled
 * `<select>`s at `AnalysisPanel.tsx:169,244` (recorded in TODO).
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
}

async function scopedScan(page: Page, extraInclude?: string): Promise<void> {
  let builder = new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .include('[data-testid="assistant-section"]')
    .exclude(".openseadragon-canvas");
  if (extraInclude !== undefined) {
    builder = builder.include(extraInclude);
  }
  const results = await builder.analyze();
  expect(results.violations).toEqual([]);
}

test("insight rendered has zero violations", async ({ page }) => {
  await openAssistant(page, "sample");
  await page.getByTestId("insight-generate").click();
  await expect(page.getByTestId("answer-renderer").first()).toBeVisible({ timeout: 90_000 });
  await scopedScan(page);
});

test("open evidence drawer has zero violations", async ({ page }) => {
  await openAssistant(page, "sample");
  await page.getByTestId("insight-generate").click();
  await expect(page.getByTestId("answer-renderer").first()).toBeVisible({ timeout: 90_000 });
  await page.getByTestId("cite-chip-1").first().click();
  await expect(page.getByTestId("evidence-drawer")).toBeVisible();
  await scopedScan(page, '[data-testid="evidence-drawer"]');
});

test("chat with badges has zero violations", async ({ page }) => {
  await openAssistant(page, "sample");
  await page.getByTestId("insight-generate").click();
  await expect(page.getByTestId("answer-renderer").first()).toBeVisible({ timeout: 90_000 });
  await page.getByTestId("qa-input").fill("What dose of painkiller should I take?");
  await page.getByTestId("qa-ask").click();
  await expect(page.getByTestId("qa-history")).toContainText("Out of scope", { timeout: 90_000 });
  await scopedScan(page);
});

test("report history has zero violations plus a logged full-page scan", async ({ page }) => {
  await openAssistant(page, "sample");
  await page.getByTestId("report-create").click();
  await expect(page.getByTestId("report-download")).toBeVisible({ timeout: 90_000 });
  await scopedScan(page);
  const full = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .exclude(".openseadragon-canvas")
    .analyze();
  // eslint-disable-next-line no-console
  console.log(`[a11y] full-page violations (non-gating): ${full.violations.length}`);
  for (const violation of full.violations) {
    // eslint-disable-next-line no-console
    console.log(`[a11y] non-gating: ${violation.id} ${violation.nodes.length} node(s)`);
  }
});
