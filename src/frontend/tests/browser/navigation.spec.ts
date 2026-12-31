import { expect, test } from "@playwright/test";

/** Phase 22 step 1, run by the `seeded` project: the URL restores the slide, the view and the model; small screens fit. */
test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await page.locator(".slide-item", { hasText: "sample" }).first().click();
  await expect(page).toHaveURL(/\/slides\/slide_[0-9a-f]{16}$/);
});

test("reload, Back, Forward and a pasted link restore slide, view and model", async ({ page, context }) => {
  const name = await page.getByTestId("slide-heading").textContent();
  await page.getByTestId("right-tab-analysis").click();
  const select = page.getByTestId("analysis-model-select");
  await expect(select).toBeVisible({ timeout: 15_000 });
  const initial = await select.inputValue();
  const other = await select.locator("option").evaluateAll(
    (options, current) => options.map((o) => (o as HTMLOptionElement).value).find((v) => v !== current),
    initial,
  );
  expect(other, "the seeded backend offers a second model").toBeTruthy();
  await select.selectOption(other!);
  await expect(page).toHaveURL(new RegExp(`/analysis\\?model=${other}$`));

  await page.reload();
  await expect(page.getByTestId("slide-heading")).toHaveText(name!);
  await expect(select).toHaveValue(other!, { timeout: 15_000 });

  await page.getByTestId("right-tab-screening").click();
  await expect(page).toHaveURL(new RegExp(`/results\\?model=${other}$`));
  await page.goBack();
  await expect(page.getByTestId("right-tab-analysis")).toHaveAttribute("aria-selected", "true");
  await page.goForward();
  await expect(page.getByTestId("right-tab-screening")).toHaveAttribute("aria-selected", "true");

  const pasted = await context.newPage();
  await pasted.goto(page.url());
  await expect(pasted.getByTestId("slide-heading")).toHaveText(name!);
  await expect(pasted.getByTestId("right-tab-screening")).toHaveAttribute("aria-selected", "true");
  await expect(pasted.getByTestId("analysis-model-select")).toHaveValue(other!, { timeout: 15_000 });
});

test("an unknown slide id shows the not-found page and a way back", async ({ page }) => {
  await page.goto("/slides/slide_0000000000000000/results");
  await expect(page.getByTestId("not-found-slide")).toBeVisible();
  await page.getByRole("link", { name: "Go to all slides" }).click();
  await expect(page.getByTestId("slides-list")).toBeVisible();
});

test("nothing overflows sideways at phone width, in the library or on a slide", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["", "/analysis", "/results", "/results/heatmap", "/results/assistant", "/results/report", "/results/model"]) {
    const base = page.url().replace(/\/(analysis|results.*)$/, "");
    await page.goto(base + path);
    await expect(page.getByTestId("slide-heading")).toBeVisible();
    await page.waitForTimeout(1000);
    const body = await page.locator(".app__body").evaluate((el) => [el.scrollWidth, el.clientWidth]);
    expect(body[0], `slide${path}`).toBeLessThanOrEqual(body[1]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  }
  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("the theme choice survives a reload", async ({ page }) => {
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByTestId("theme-toggle").click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("the library shows thumbnails and states, filters by name, and opens a result", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("slides-list")).toBeVisible();
  const cards = page.locator(".slide-card");
  const total = await cards.count();
  expect(total).toBeGreaterThan(1);
  const image = cards.first().locator("img");
  await expect.poll(() => image.evaluate((el) => (el as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await expect(page.getByTestId("library-page")).not.toContainText("%"); // no prediction without its scope statement

  await page.getByTestId("slides-search").fill("sample");
  await expect(page.getByTestId("slides-count")).toHaveText(new RegExp(`of ${total} slides`));
  expect(await cards.count()).toBeLessThan(total);
  const ready = cards.filter({ has: page.locator(".slide-item__name", { hasText: /^sample(\.tiff?)?$/ }) });
  await ready.getByRole("link", { name: /^View result for/ }).click();
  await expect(page).toHaveURL(/\/results\?model=/);
  await expect(page.getByTestId("right-tab-screening")).toHaveAttribute("aria-selected", "true");
});

test("each results section restores from its address, keeps the banner, and the summary fits a laptop window", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByTestId("right-tab-screening").click();
  await expect(page.getByTestId("screening-output")).toBeVisible({ timeout: 20_000 });
  const column = await page.locator(".app__right").evaluate((el) => [el.scrollHeight, el.clientHeight]);
  expect(column[0]).toBeLessThanOrEqual(column[1]);

  await page.getByRole("button", { name: "See what the model weighted" }).click();
  await expect(page).toHaveURL(/\/results\/heatmap$/);
  await expect(page.getByTestId("results-tab-heatmap")).toBeFocused();
  for (const section of ["heatmap", "assistant", "report", "model"]) {
    await page.getByTestId(`results-tab-${section}`).click();
    await page.reload();
    await expect(page.getByTestId(`results-panel-${section}`)).toBeVisible();
    await expect(page.getByTestId("screening-banner")).toContainText("not a diagnosis");
  }
});
