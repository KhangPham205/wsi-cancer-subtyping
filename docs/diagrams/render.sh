#!/usr/bin/env bash
# Re-render every diagram in src/ to svg/ and png/.
# Needs mermaid-cli in ~/.cache/mmdc (PUPPETEER_SKIP_DOWNLOAD=1 npm i @mermaid-js/mermaid-cli@11)
# and a Chromium path in puppeteer.json (here: Playwright's Chromium).
set -euo pipefail
cd "$(dirname "$0")"
MMDC="${MMDC:-$HOME/.cache/mmdc/node_modules/.bin/mmdc}"
mkdir -p svg png
for f in src/*.mmd; do
  b=$(basename "$f" .mmd)
  "$MMDC" -q -p puppeteer.json -c mermaid-config.json -i "$f" -o "svg/$b.svg" -b white
  "$MMDC" -q -p puppeteer.json -c mermaid-config.json -i "$f" -o "png/$b.png" -b white -s 2
  echo "rendered $b"
done
