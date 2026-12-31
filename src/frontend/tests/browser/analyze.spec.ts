import { expect, test } from "@playwright/test";
import { AxeBuilder } from "@axe-core/playwright";

/**
 * Phase 22 step 4, run by the `seeded` project: one click, progress, cancel, retry, result. The worker is replaced by routed
 * responses (this setup has no encoder weights); the real worker and cancel are covered by the backend tests.
 */
test("analyze, leave, cancel, retry and open the result", async ({ page }) => {
  let job: Record<string, unknown> | null = null;
  let finished = false;
  const started: unknown[] = [];
  await page.route("**/api/slides/*/analysis-status", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const active = job !== null && job.status === "running";
    await route.fulfill({
      response,
      json: {
        ...body,
        active_jobs: active ? [job] : [],
        recent_jobs: job ? [job] : [],
        inference_results: finished ? body.inference_results : [],
      },
    });
  });
  await page.route("**/api/slides/*/analyze", async (route) => {
    started.push(route.request().postDataJSON());
    job = {
      job_id: "job_00000000000000aa", job_type: "inference", slide_id: "x", status: "running", stage: "feature_extraction",
      progress_done: 320, progress_total: 3605, created_at: new Date().toISOString(), started_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    await route.fulfill({ status: 202, json: { status: "queued", job } });
  });
  await page.route("**/api/jobs/*/cancel", async (route) => {
    job = { ...job, status: "failed", error_code: "cancelled", error_message: "The job was cancelled." };
    await route.fulfill({ json: job });
  });

  await page.goto("/");
  await page.locator(".slide-item", { hasText: "sample" }).first().click();
  await page.getByTestId("analyze-start").click();
  await expect(page.getByTestId("analyze-progress")).toContainText("320 / 3,605 patches");
  expect(started).toHaveLength(1);
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).include('[data-testid="analyze-card"]').analyze();
  expect(axe.violations).toEqual([]);

  await page.reload(); // the job belongs to the server, not to the page
  await expect(page.getByTestId("analyze-progress")).toContainText("320 / 3,605 patches");
  await page.getByTestId("right-tab-screening").click();
  await page.getByTestId("screening-go-analyze").click();
  await page.getByTestId("analyze-cancel").click();
  await expect(page.getByRole("heading", { name: "Analysis cancelled" })).toBeVisible();

  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByTestId("analyze-cancel")).toBeVisible();
  finished = true;
  job = { ...job, status: "completed" };
  await page.getByTestId("analyze-view-result").click();
  await expect(page).toHaveURL(/\/results/);
  await expect(page.getByTestId("screening-output")).toBeVisible({ timeout: 20_000 });
});
