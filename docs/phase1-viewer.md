# Phase 1 — WSI Viewer: Design & Implementation

## Overview

Phase 1 delivers a local-first web application that opens genuine pyramidal
whole-slide image (WSI) files directly from the backend filesystem and displays
them in a browser viewer with smooth pan/zoom. No AI models, training, tissue
detection, or cancer inference are implemented in this phase.

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  Browser (React + OpenSeadragon)                     │
│  ── /api/slides, /api/slides/{id} (JSON)             │
│  ── /api/slides/{id}/slide.dzi (DZI XML)             │
│  ── /api/slides/{id}/slide_files/{L}/{C}_{R}.jpeg    │
└──────────────────────┬──────────────────────────────┘
                       │ HTTP (same-origin via Vite proxy)
┌──────────────────────▼──────────────────────────────┐
│  FastAPI backend                                     │
│  ├─ SlideRegistry  (discovery, stable IDs, safety)   │
│  ├─ SlideManager   (bounded LRU, per-slide lock)     │
│  └─ TileService    (DeepZoomGenerator → JPEG bytes)  │
│  ── OpenSlide + libopenslide0 (native pyramidal I/O) │
└─────────────────────────────────────────────────────┘
```

### Backend (FastAPI + OpenSlide + DeepZoom + Pillow + Pydantic)

- **OpenSlide** (`openslide-python` + `libopenslide0` 3.4.1) reads pyramidal
  WSI formats (.svs, .tif, .tiff — see `SUPPORTED_EXTENSIONS`) without loading
  the full image.
- **DeepZoomGenerator** wraps OpenSlide to produce Deep Zoom Image (DZI) tiles
  on demand. Tile size = 254, overlap = 1 (→ 256px effective), JPEG quality 85.
  `limit_bounds=False` preserves the full level-0 coordinate system.
- **SlideManager** — bounded LRU pool (default max 4 handles). Each slide has a
  `threading.Lock` because OpenSlide is not thread-safe. FileVersion
  (size + mtime_ns + inode) invalidation re-opens changed files. `OpenSlideCache`
  is used when the binding exposes it (feature-detected, not assumed).
- **SlideRegistry** — discovers files via stat-only scanning (directory mtime
  cached). Opaque `slide_id = "slide_" + sha256(relative_path)[:16]`. The API
  accepts only `slide_id`, never a path, so path traversal is impossible.
  Symlinks outside `data_dir` are rejected.
- **Endpoints** (all under `/api` prefix):
  - `GET /api/health` — liveness probe.
  - `GET /api/slides` — list of slide summaries (id, name, size, mtime).
  - `GET /api/slides/{id}` — full metadata (dimensions, levels, mpp, objective).
  - `GET /api/slides/{id}/slide.dzi` — DZI XML descriptor.
  - `GET /api/slides/{id}/slide_files/{level}/{col}_{row}.jpeg` — tile JPEG.
- **Caching** — tiles carry `ETag` + `Cache-Control: public, max-age=300,
  must-revalidate`. Blocking native I/O runs in FastAPI's threadpool.
- **Error handling** — structured `ErrorResponse` (code, message). No internal
  path leakage in error messages.

### Frontend (React + TypeScript + Vite + OpenSeadragon)

- **OpenSeadragon 4.1** renders DZI tiles with hardware-accelerated canvas.
  Navigation/zoom controls + minimap navigator. Nav images vendored locally
  (`public/osd-images/`) — no CDN dependency.
- **Layout** — flexbox column: header / body (slide browser + viewer + metadata
  panel) / status bar. The viewer container is sized with `width/height: 100%`
  (not `position: absolute; inset: 0`) because OpenSeadragon sets
  `position: relative` on its element.
- **StrictMode-safe** — callback refs avoid re-init; cleanup calls
  `viewer.destroy()`.
- **Coordinate readout** — click → `tiled.viewportToImageCoordinates()` →
  level-0 pixel coordinates displayed in the HUD. Zoom changes throttled via
  `requestAnimationFrame`.
- **API layer** (`services/api.ts`) — `API_BASE = "/api"`; Vite dev proxy
  forwards `/api` → `:8000` for same-origin requests.

## Coordinate Convention

All coordinates are **level-0 WSI pixels**, origin top-left, x right, y down.
This matches OpenSlide's native convention and ensures future patch/ROI overlays
align with the full-resolution image without offset corrections.

## Testing

### Backend (pytest) — 28 passed, 2 skipped

- `test_registry.py` (7) — discovery, stable IDs, path traversal, symlinks.
- `test_slide_manager.py` (5) — LRU eviction, version invalidation, concurrency.
- `test_api_slides.py` (6) — health, list, metadata, error responses.
- `test_api_tiles.py` (9) — DZI XML, tile JPEG, ETag, cache-control, bounds.
- `test_integration_synthetic.py` (2) — end-to-end on synthetic pyramidal TIFF.
- `test_integration_real_svs.py` (2, **skipped**) — real .svs tests; skipped
  when no genuine .svs file is present in `data/raw`.

### Frontend (vitest) — 10 passed

- Component tests for SlideBrowser, MetadataPanel, StatusBar, API service.

### Browser integration (Playwright) — 1 passed

- `viewer.spec.ts` — spawns backend + Vite preview, drives real Chromium to
  open the viewer, verifies Deep Zoom tiles are fetched (HTTP 200), the OSD
  canvas renders, and click → pixel coordinate readout works end-to-end.

### Synthetic fixture

Tests use a synthetic pyramidal TIFF generated with `tifffile.TiffWriter`
(`subfiletype=1` / NewSubfileType for pyramid levels), so the full pipeline is
exercised without requiring a real .svs file.

## Performance (synthetic 4096×4096, 4 levels)

| Metric | Value |
|--------|-------|
| Metadata latency (mean / p95) | 1.3 ms / 5.3 ms |
| Tile latency warm (mean) | 2.8–6.7 ms |
| Tile latency p95 | 3.3–7.5 ms |
| Concurrency (16 workers) | 308 rps, 100% OK |
| Backend RSS | 85 MB |

Measured via `scripts/perf_check.py` against a real uvicorn HTTP server.
Results written to `perf_results/phase1.json`.

## Test Limitations

1. **Real .svs files** — two integration tests are skipped unless a genuine
   .svs is placed in `data/raw`. The synthetic TIFF exercises the same code
   path (OpenSlide → DeepZoom → JPEG) but does not validate format-specific
   metadata (MPP, objective power) extraction from real scanner tags.
2. **Browser test** — uses a synthetic WSI; real .svs files would test
   larger pyramids and format-specific rendering.
3. **Concurrency** — measured on a synthetic image; real WSI tiles (especially
   high-resolution) will be larger and slower to decode.

## Running

```bash
# Backend
cd src/backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload          # http://localhost:8000

# Frontend
cd src/frontend
npm install
npm run dev                            # http://localhost:5173

# Tests
cd src/backend && pytest               # backend
cd src/frontend && npx vitest run      # unit
cd src/frontend && npx playwright test # browser integration

# Performance
cd src/backend && python scripts/perf_check.py
```
