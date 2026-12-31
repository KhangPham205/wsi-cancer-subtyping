import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

const BACKEND = resolve(dirname(fileURLToPath(import.meta.url)), "../../../backend");

/** A real upload through the browser and the proxy, then a delete; the slide that was there before is untouched. */
test("upload a slide, open it, delete it", async ({ page }) => {
  const dir = mkdtempSync(join(tmpdir(), "wsi-upload-"));
  try {
    const file = join(dir, "zz uploaded.tif");
    const made = spawnSync(join(BACKEND, ".venv/bin/python"),
      ["scripts/make_synthetic_wsi.py", file, "--base", "2048", "--levels", "3"], { cwd: BACKEND });
    expect(made.status).toBe(0);

    await page.goto("/");
    await expect(page.getByRole("link", { name: /^sample/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Delete/ })).toHaveCount(0);

    await page.getByTestId("upload-input").setInputFiles(file);
    await page.getByRole("link", { name: "Open slide" }).click();
    await expect(page).toHaveURL(/\/slides\/slide_[0-9a-f]{16}/);
    await expect(page.locator(".openseadragon-canvas canvas").first()).toBeVisible();

    await page.goto("/");
    await page.getByTestId("upload-input").setInputFiles(file);
    await expect(page.getByTestId("upload-failed")).toContainText("already uploaded");

    await page.getByRole("button", { name: "Delete zz uploaded" }).click();
    await page.getByRole("button", { name: "Delete", exact: true }).click();
    await expect(page.getByRole("link", { name: /^zz uploaded/ })).toHaveCount(0);
    await expect(page.getByRole("link", { name: /^sample/ })).toBeVisible();
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
