# Developer Guide

> Verified commands as of 2026-09-20. Run from repository root unless noted.

## Prerequisites

| Requirement | Version | Check |
|-------------|---------|-------|
| Python | ≥3.11, <3.15 | `python3 --version` |
| Node.js | ≥18 | `node --version` |
| libopenslide0 | 3.4.1 | `openslide-show-properties` or check backend health |
| C compiler | system | needed for `openslide-python` wheel build on some platforms |

### Installing libopenslide0

```bash
# Debian/Ubuntu
sudo apt install openslide-tools libopenslide0

# macOS
brew install openslide
```

## Backend setup

```bash
cd src/backend
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

**Verified:** `.venv/bin/python` exists and runs all tests.

## Frontend setup

```bash
cd src/frontend
npm install          # postinstall copies OSD nav images to public/osd-images/
```

**Verified:** `node_modules/` populated, `npx vitest run` passes.

## Running dev servers

```bash
# Terminal 1 — backend (http://localhost:8000)
cd src/backend && .venv/bin/uvicorn app.main:app --reload

# Terminal 2 — frontend (http://localhost:5173, proxies /api → :8000)
cd src/frontend && npm run dev
```

Open http://localhost:5173. Place WSI files in `data/raw/`.

## Configuration

Copy `.env.example` to `src/backend/.env` and adjust. All variables use `WSI_`
prefix. Key settings:

| Variable | Default | Description |
|----------|---------|-------------|
| `WSI_DATA_DIR` | `../../data/raw` | Slide file directory |
| `WSI_TILE_SIZE` | `254` | Deep Zoom tile size |
| `WSI_JPEG_QUALITY` | `85` | Tile JPEG quality |
| `WSI_MAX_OPEN_SLIDES` | `4` | LRU handle pool size |
| `WSI_CORS_ORIGINS` | `http://localhost:5173,...` | Allowed CORS origins |

## Testing

```bash
# Backend (28 passed, 2 skipped without real .svs)
cd src/backend && .venv/bin/python -m pytest

# Frontend unit (10 passed)
cd src/frontend && npx vitest run

# TypeScript typecheck (clean)
cd src/frontend && npx tsc --noEmit

# Browser integration (1 passed — spawns backend + Vite preview + Chromium)
cd src/frontend && npx playwright test
```

### Real .svs tests

Place a genuine `.svs` file in `data/raw/` and re-run backend tests. The 2
skipped tests in `test_integration_real_svs.py` will execute.

## Performance check

```bash
cd src/backend && .venv/bin/python scripts/perf_check.py
```

Writes `perf_results/phase1.json`. Last measured: tile 2.8–6.7ms, 308 rps,
85MB RSS.

## Build

```bash
cd src/frontend && npx vite build    # outputs to dist/
```

**Verified:** build succeeds, 40 modules, ~399KB JS + 3.6KB CSS.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `ModuleNotFoundError: openslide` | libopenslide0 not installed | Install system package (see above) |
| `OpenSlideCache not available` | Older openslide-python binding | Harmless log; cache disabled, tiles still served |
| Playwright: `wsi-canvas height: 0` | OSD sets `position: relative` on element | Use `width/height: 100%` (already fixed — see `global.css`) |
| Playwright: no tile `<img>` | OSD 4.x renders to `<canvas>` | Test asserts on network requests + canvas, not `<img>` |
| `tifffile` import error in tests | Dev deps not installed | `pip install -e ".[dev]"` |
| Frontend `Cannot find module openseadragon` | `npm install` not run | Run `npm install` (postinstall copies nav images) |

## Unverified / notes

- **Production deployment:** only dev/preview servers tested. No reverse-proxy
  or container config verified.
- **GPU:** not used in Phase 1. Phase 3+ will need CUDA/GPU setup.
- **Large WSI files (>10GB):** not tested. LRU pool and on-demand tiling should
  handle them, but memory under sustained load is unverified.
