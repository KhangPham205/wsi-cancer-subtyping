// Copy OpenSeadragon's bundled navigation-control PNGs into public/osd-images/
// so the viewer loads nav icons same-origin (no runtime CDN dependency).
// Runs on `npm install` via the postinstall script. Idempotent.
import { cpSync, existsSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = resolve(__dirname, "..");
const src = resolve(root, "node_modules/openseadragon/build/openseadragon/images");
const dest = resolve(root, "public/osd-images");

if (!existsSync(src)) {
  console.warn(`[copy-osd-images] source not found: ${src} — skipping (run after npm install).`);
  process.exit(0);
}
mkdirSync(dest, { recursive: true });
cpSync(src, dest, { recursive: true });
console.log(`[copy-osd-images] copied OpenSeadragon nav images -> ${dest}`);
