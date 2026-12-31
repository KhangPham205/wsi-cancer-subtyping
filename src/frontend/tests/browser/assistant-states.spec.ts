import { expect, test } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";

/**
 * Assistant availability states (15-03 D-65): the PDF stays allowed while
 * insight and Q&A are disabled, once per degraded backend.
 *
 * - `@llm-offline` runs on the `llm-offline` project (backend C: ollama
 *   provider against a dead-port host, fixture retriever).
 * - `@index-missing` runs on the `index-missing` project (backend D:
 *   graphrag retriever with an empty indexes dir, fake LLM).
 * Every result is SYNTHETIC-TESTED.
 */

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

test("disabled insight and Q&A with the LLM reason while PDF stays allowed @llm-offline", async ({
  page,
}) => {
  await openAssistant(page, "sample");
  await expect(page.getByTestId("assistant-disabled-reason").first()).toContainText(
    "language model service",
    { timeout: 30_000 },
  );
  // Fully-blocking reasons omit the Generate CTA by design (InsightPanel
  // renders the reason line only; pinned by InsightPanel.test.tsx) — so
  // absence, not a disabled button, proves insight cannot run.
  await expect(page.getByTestId("insight-generate")).toHaveCount(0);
  await expect(page.getByTestId("qa-ask")).toBeDisabled();
  await page.getByTestId("results-tab-report").click();
  await expect(page.getByTestId("report-panel")).toBeVisible();
  await expect(page.getByTestId("report-create")).toBeEnabled();
});

test("disabled insight and Q&A with the index reason while PDF stays allowed @index-missing", async ({
  page,
}) => {
  await openAssistant(page, "sample");
  await expect(page.getByTestId("assistant-disabled-reason").first()).toContainText(
    "Evidence index not built",
    { timeout: 30_000 },
  );
  // Fully-blocking reasons omit the Generate CTA by design (InsightPanel
  // renders the reason line only; pinned by InsightPanel.test.tsx) — so
  // absence, not a disabled button, proves insight cannot run.
  await expect(page.getByTestId("insight-generate")).toHaveCount(0);
  await expect(page.getByTestId("qa-ask")).toBeDisabled();
  await page.getByTestId("results-tab-report").click();
  await expect(page.getByTestId("report-panel")).toBeVisible();
  await expect(page.getByTestId("report-create")).toBeEnabled();
});
