/**
 * Export the frontend catalogues as JSON for the VI review packet (15-03 D-68).
 *
 * Usage (from src/frontend):
 *   npx vite-node scripts/export-i18n.ts --out ../../data/reviews/i18n_export.json
 *
 * Writes `{en, vi}` flat catalogues plus their sha256. Falls back to nothing:
 * when the transitive vite-node binary is absent, reimplement this file as a
 * plain node script over the same imports.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { dirname, resolve } from "node:path";
import { en } from "../src/i18n/en";
import { vi } from "../src/i18n/vi";

function sha(text: string): string {
  return createHash("sha256").update(text, "utf8").digest("hex");
}

const outIndex = process.argv.indexOf("--out");
if (outIndex === -1 || outIndex + 1 >= process.argv.length) {
  throw new Error("usage: export-i18n.ts --out PATH");
}
const out = resolve(process.argv[outIndex + 1] as string);
const payload = JSON.stringify({ en, vi }, null, 2, undefined) + "\n";
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, payload);
process.stdout.write(
  JSON.stringify(
    {
      out,
      en_keys: Object.keys(en).length,
      vi_keys: Object.keys(vi).length,
      sha256: sha(payload),
    },
    null,
    2,
  ) + "\n",
);
