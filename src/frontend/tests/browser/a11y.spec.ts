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
  await page.getByTestId("results-tab-assistant").click();
  await expect(page.getByTestId("assistant-section")).toBeVisible();
}

/** Ensure a cited insight is rendered (idempotent: backend B persists one
 * insight per (inference, language) for the whole run, and the panel offers
 * no regenerate CTA for a current insight — only the first test clicks
 * Generate while later tests reuse its current answer). */
async function ensureInsight(page: Page): Promise<void> {
  const generate = page.getByTestId("insight-generate");
  const answer = page.getByTestId("answer-renderer").first();
  // Either the Generate CTA or the current answer (see generateInsight in
  // assistant.spec.ts); poll the combined count so the other-language
  // answer plus generate-in-language button never trips strict mode.
  await expect
    .poll(async () => (await generate.count()) + (await answer.count()), { timeout: 30_000 })
    .toBeGreaterThan(0);
  if ((await generate.count()) > 0) {
    await generate.click();
  }
  await expect(answer).toBeVisible({ timeout: 90_000 });
}

async function scopedScan(page: Page, extraInclude?: string, section = "assistant-section"): Promise<void> {
  let builder = new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .include(`[data-testid="${section}"]`)
    .exclude(".openseadragon-canvas");
  if (extraInclude !== undefined) {
    builder = builder.include(extraInclude);
  }
  const results = await builder.analyze();
  expect(results.violations).toEqual([]);
}

test("insight rendered has zero violations", async ({ page }) => {
  await openAssistant(page, "sample");
  await ensureInsight(page);
  await scopedScan(page);
});

test("open evidence drawer has zero violations", async ({ page }) => {
  await openAssistant(page, "sample");
  await ensureInsight(page);
  await page.getByTestId("cite-chip-1").first().click();
  await expect(page.getByTestId("evidence-drawer")).toBeVisible();
  await scopedScan(page, '[data-testid="evidence-drawer"]');
});

test("chat with badges has zero violations", async ({ page }) => {
  await openAssistant(page, "sample");
  await ensureInsight(page);
  await page.getByTestId("qa-input").fill("What dose of painkiller should I take?");
  await page.getByTestId("qa-ask").click();
  await expect(page.getByTestId("qa-history")).toContainText("Out of scope", { timeout: 90_000 });
  await scopedScan(page);
});

test("report history has zero violations plus a logged full-page scan", async ({ page }) => {
  await openAssistant(page, "sample");
  await page.getByTestId("results-tab-report").click();
  await page.getByTestId("report-create").click();
  await expect(page.getByTestId("report-download")).toBeVisible({ timeout: 90_000 });
  await scopedScan(page, undefined, "report-section");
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
