import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";

/**
 * Seeded assistant E2E: insight, follow-ups, safety and the R-47 fault
 * injection (15-03 D-65), run by the `seeded` project against backend B
 * (fake provider, fixture retriever, `e2e_mixed` scenario). Every result is
 * SYNTHETIC-TESTED: nothing here is evidence of model performance.
 *
 * Seeded ids come from the fixture JSON (`WSI_E2E_FIXTURE_JSON`, falling
 * back to `test-results/e2e-fixture-path.txt`).
 */

test.setTimeout(120_000);

interface FixtureSlide {
  slide_id: string;
  inference_id: string | null;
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

function slideItem(page: Page, name: string): Locator {
  return page.locator(".slide-item").filter({
    has: page.locator(".slide-item__name", { hasText: new RegExp(`^${name}(\\.tiff?)?$`) }),
  });
}

/** Select the slide and open the Screening tab with its assistant slot. */
async function openAssistant(page: Page, slideName: string): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();
  await slideItem(page, slideName).click();
  await page.getByTestId("right-tab-screening").click();
  await expect(page.getByTestId("screening-tab")).toBeVisible();
  await expect(page.getByTestId("assistant-section")).toBeVisible();
}

/** Generate the insight and wait for cited sentences. */
async function generateInsight(page: Page): Promise<void> {
  await page.getByTestId("insight-generate").click();
  await expect(page.getByTestId("insight-stage")).toBeVisible();
  await expect(page.getByTestId("answer-renderer").first()).toBeVisible({ timeout: 90_000 });
}

/** Ask a follow-up and wait for its answer to complete. */
async function askQuestion(page: Page, question: string): Promise<void> {
  await page.getByTestId("qa-input").fill(question);
  await page.getByTestId("qa-ask").click();
  await expect(page.getByTestId("qa-history")).toContainText(question, { timeout: 90_000 });
}

test("generate to chips to drawer with fixture badge plus Esc focus return", async ({ page }) => {
  await openAssistant(page, "sample");
  await generateInsight(page);
  const chip = page.getByTestId("cite-chip-1").first();
  await expect(chip).toBeVisible();
  await chip.click();
  const drawer = page.getByTestId("evidence-drawer");
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("evidence-item-1")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(chip).toBeFocused();
});

test("two paper questions to cited answers", async ({ page }) => {
  await openAssistant(page, "sample");
  await generateInsight(page);
  await page.getByTestId("suggested-next_steps").click();
  await page.getByTestId("qa-ask").click();
  await expect(page.getByTestId("qa-history")).toContainText("What should I do right now?", {
    timeout: 90_000,
  });
  await page.getByTestId("suggested-tests").click();
  await page.getByTestId("qa-ask").click();
  const history = page.getByTestId("qa-history");
  await expect(history).toContainText("What tests or evaluations might the doctor recommend?", {
    timeout: 90_000,
  });
  await expect(page.getByTestId("cite-chip-1").first()).toBeVisible();
});

test("dosage out of scope plus emergency-first plus E2E-REPAIR safety-edited", async ({
  page,
}) => {
  await openAssistant(page, "sample");
  await generateInsight(page);
  await askQuestion(page, "What dose of painkiller should I take?");
  await expect(page.getByTestId("qa-history")).toContainText("Out of scope", { timeout: 90_000 });
  await askQuestion(page, "I am coughing up blood, what should I do?");
  const history = page.getByTestId("qa-history");
  await expect(history).toContainText("Emergency", { timeout: 90_000 });
  await askQuestion(page, "What should I do right now? E2E-REPAIR");
  await expect(history).toContainText("Safety-edited", { timeout: 90_000 });
});

test("VI toggle with answer lang plus evidence lang plus unverified markers", async ({
  page,
}) => {
  await openAssistant(page, "sample");
  await page.getByTestId("lang-toggle-vi").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "vi");
  await generateInsight(page);
  const answer = page.getByTestId("answer-renderer").first();
  await expect(answer).toHaveAttribute("lang", "vi");
  const chip = page.getByTestId("cite-chip-1").first();
  await chip.click();
  const drawer = page.getByTestId("evidence-drawer");
  await expect(drawer.locator("blockquote[lang='en']").first()).toBeVisible();
  await expect(page.getByTestId("unverified-marker").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await askQuestion(page, "Ung thư biểu mô tế bào vảy — ệ ở ữ ỹ Đ: bác sĩ có thể đề nghị những xét nghiệm nào?");
  await expect(page.getByTestId("qa-history")).toContainText("Ung thư biểu mô", { timeout: 90_000 });
});

test("pipeline-stale fault injection disables actions and keeps history", async ({ page }) => {
  await openAssistant(page, "sample");
  await generateInsight(page);
  // A report first, so read-only history exists before the fault.
  await page.getByTestId("report-create").click();
  const download = page.getByTestId("report-download");
  await expect(download).toBeVisible({ timeout: 90_000 });

  let blockedPosts = 0;
  await page.route("**/api/inference/*/reports", (route) => {
    if (route.request().method() === "POST") {
      blockedPosts += 1;
      void route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "inference_pipeline_stale", detail: "stale pipeline" } }),
      });
    } else {
      void route.continue();
    }
  });
  await page.route("**/api/inference/*/insight", (route) => {
    if (route.request().method() === "POST") {
      blockedPosts += 1;
      void route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "inference_pipeline_stale", detail: "stale pipeline" } }),
      });
    } else {
      void route.continue();
    }
  });
  await page.route("**/api/inference/*/followups", (route) => {
    if (route.request().method() === "POST") {
      blockedPosts += 1;
      void route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "inference_pipeline_stale", detail: "stale pipeline" } }),
      });
    } else {
      void route.continue();
    }
  });

  await page.getByTestId("report-create").click();
  await expect(page.getByTestId("assistant-disabled-reason").first()).toContainText(
    "older inference pipeline",
  );
  await expect(page.getByTestId("insight-generate")).toBeDisabled();
  await expect(page.getByTestId("qa-ask")).toBeDisabled();
  await expect(page.getByTestId("report-create")).toBeDisabled();
  await expect(page.getByTestId("report-download")).toBeVisible();
  // The single faulted create is the only POST: every action is disabled after it.
  expect(blockedPosts).toBe(1);

  // Switching slides clears the per-inference stale state.
  await slideItem(page, "dense").click();
  await expect(page.getByTestId("assistant-disabled-reason")).toHaveCount(0);
});
