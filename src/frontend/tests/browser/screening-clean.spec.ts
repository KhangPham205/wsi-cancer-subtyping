import { expect, test } from "@playwright/test";

/**
 * Clean-backend Screening rows (D-36), run by the `clean` project against backend A: one synthetic slide, no saved
 * patch data, no trained model. The library shows no result; once a slide is opened, `no_patch_data`
 * wins over `no_model` by precedence, and nothing in the tab may look like a prediction (no percentage).
 */
test("no slide and no patch data rows", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();

  // The library shows no result of any kind.
  const tab = page.getByTestId("screening-tab");
  await expect(tab).toHaveCount(0);
  await expect(page.getByTestId("library-page")).not.toContainText("%");

  await page.locator(".slide-item").first().click();
  await page.getByTestId("right-tab-screening").click();
  await expect(tab).toBeVisible();
  await expect(tab.getByTestId("screening-banner")).toBeVisible();
  await expect(tab.getByTestId("screening-state-no_patch_data")).toBeVisible({ timeout: 15_000 });
  await expect(tab.getByTestId("screening-state-no_slide")).toHaveCount(0);
  await expect(tab.getByTestId("screening-state-no_model")).toHaveCount(0);

  // No prediction is shown on a slide without patch data, so no percentage may appear anywhere in the tab.
  await expect(tab.getByTestId("screening-output")).toHaveCount(0);
  await expect(tab).not.toContainText("%");
});
