/* PDF check helper for the report E2E (15-03 D-65).
 *
 * Resolves the venv python plus the B-backend processed `report.json` for a
 * downloaded report (the `rep_` id parses out of the attachment filename),
 * then runs `wsi_ai.reporting.pdf_checks check` and asserts every check is
 * true. Nothing here writes into the repository's data/ tree.
 */
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { Download } from "@playwright/test";

const __dirname = dirname(fileURLToPath(import.meta.url));

const REPO = resolve(__dirname, "../../../../..");
const BACKEND = join(REPO, "src/backend");
const VENV_PY = join(BACKEND, ".venv/bin/python");

interface FixtureSlide {
  slide_id: string;
  inference_id: string | null;
}

interface Fixture {
  processed_dir?: string;
  slides: Record<string, FixtureSlide>;
}

function loadFixture(): Fixture {
  const fromEnv = process.env.WSI_E2E_FIXTURE_JSON;
  const path =
    fromEnv !== undefined && fromEnv !== ""
      ? fromEnv
      : readFileSync(join(REPO, "src/frontend/test-results/e2e-fixture-path.txt"), "utf8").trim();
  return JSON.parse(readFileSync(path, "utf8")) as Fixture;
}

/** The `report.json` of a downloaded report on backend B. */
export function reportJsonFor(slideName: string, download: Download): string {
  const fixture = loadFixture();
  const slide = fixture.slides[slideName];
  if (!slide) {
    throw new Error(`seeded slide '${slideName}' is not in the fixture JSON`);
  }
  if (fixture.processed_dir === undefined || fixture.processed_dir === "") {
    throw new Error("fixture JSON has no processed_dir (re-seed with --only support)");
  }
  const suggested = download.suggestedFilename();
  const match = /rep_[0-9a-f]{16}/.exec(suggested);
  if (!match) {
    throw new Error(`download filename carries no rep_ id: ${suggested}`);
  }
  return join(fixture.processed_dir, slide.slide_id, "reports", match[0], "report.json");
}

/** Run `pdf_checks check` on a download; throws unless every check is true. */
export function expectPdfChecksOk(
  pdfPath: string,
  reportJson: string,
  extraExpected: string[] = [],
): Record<string, boolean> {
  const args = ["-m", "wsi_ai.reporting.pdf_checks", "check", pdfPath, "--report-json", reportJson];
  for (const expected of extraExpected) {
    args.push("--expect", expected);
  }
  const out = execFileSync(VENV_PY, args, { cwd: BACKEND, encoding: "utf8" });
  const results = JSON.parse(out) as Record<string, boolean>;
  const failed = Object.entries(results)
    .filter(([, value]) => value !== true)
    .map(([key]) => key);
  if (failed.length > 0) {
    throw new Error(`pdf_checks failures: ${failed.join(", ")}`);
  }
  return results;
}

export { VENV_PY };
