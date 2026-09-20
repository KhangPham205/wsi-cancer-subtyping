# Architecture — Phases 1–2 (WSI Viewer + Image Processing)

> Verified against source as of 2026-09-20. See `docs/DECISIONS.md` for rationale.

## System overview

```
Browser (React + OpenSeadragon 4.1)
  │  GET /api/slides, /api/slides/{id}        → JSON metadata
  │  GET /api/slides/{id}/slide.dzi           → DZI XML descriptor
  │  GET /api/slides/{id}/slide_files/{L}/{C}_{R}.jpeg → tile JPEG
  │  POST /api/slides/{id}/tissue-mask        → tissue mask metadata + overlay
  │  POST /api/slides/{id}/patches/preview    → patch grid preview
  │  POST /api/slides/{id}/patches/extract    → persistent extraction (HDF5+JSON)
  │  (same-origin via Vite proxy /api → :8000)
  ▼
FastAPI backend
  ├─ SlideRegistry   discovery, stable opaque IDs, path/symlink safety
  ├─ SlideManager    bounded LRU pool, per-slide lock, FileVersion invalidation
  ├─ TileService     DeepZoomGenerator → PIL → JPEG bytes (on demand)
  ├─ TissueService   tissue mask generation, caching, overlay PNG rendering
  ├─ PatchService    patch grid preview, patch preview, HDF5+JSON persistence
  │
  └─ OpenSlide + libopenslide0 (native pyramidal I/O, never full-res in memory)

src/ai/wsi_ai/ (reusable algorithms, imported by backend)
  ├─ imaging/coordinate_transform.py  level-0 ↔ mask ↔ native level conversions
  ├─ imaging/tissue_detection.py      HSV+Otsu tissue detection on thumbnails
  ├─ imaging/patch_extraction.py      resolution-aware patch extraction + read_patch
  └─ imaging/patch_sampling.py        deterministic patch grid + tissue-fraction filter
```

## Component boundaries

### Backend (`src/backend/app/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| Settings | `core/config.py` | Env-driven config (`WSI_` prefix, pydantic-settings), `processed_dir` |
| Schemas | `schemas/slides.py`, `schemas/tissue.py` | Pydantic models (Health, Summary, Metadata, Error; Tissue, ROI, Patch) |
| Registry | `services/slide_registry.py` | File discovery (stat-only), opaque `slide_id`, path safety |
| Manager | `services/slide_manager.py` | LRU handle pool, per-slide locks, version invalidation, metadata extraction |
| TileService | `services/tile_service.py` | DeepZoomGenerator build, DZI XML, tile JPEG encode, ICC→sRGB |
| TissueService | `services/tissue_service.py` | Tissue mask generation, caching, overlay PNG rendering |
| PatchService | `services/patch_service.py` | Patch grid preview, patch preview, HDF5+JSON persistence |
| Routes | `api/routes/slides.py`, `tiles.py`, `tissue.py`, `patches.py` | HTTP endpoints, ETag/Cache-Control |
| Errors | `errors.py` | WsiError hierarchy + structured handlers (slide, tissue, patch errors) |
| App | `main.py` | `create_app()` factory, lifespan, CORS (GET+POST), router registration |

### Frontend (`src/frontend/src/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| App | `App.tsx` | Root layout (header / body / status bar), Phase 2 state management |
| API client | `services/api.ts` | Fetch wrappers, `ApiError`, Phase 2 tissue/patch functions |
| SlideBrowser | `features/slide-browser/` | Slide list, selection, refresh |
| WSIViewer | `features/wsi-viewer/WSIViewer.tsx` | OSD lifecycle, click→coords, zoom HUD, tissue overlay, ROI drag, patch grid |
| ProcessingPanel | `features/processing/ProcessingPanel.tsx` | Phase 2 processing workspace (tissue, ROI, patches) |
| MetadataPanel | `features/slide-metadata/` | Metadata display, level table |
| StatusBar | `components/StatusBar.tsx` | Slide count, error, zoom |
| Styles | `styles/global.css` | Flexbox layout, dark theme, processing panel + overlay styles |

### AI algorithms (`src/ai/wsi_ai/`)

| Module | Responsibility |
|--------|----------------|
| `imaging/coordinate_transform.py` | Level-0 ↔ mask ↔ native level conversions, ROI validation/clipping |
| `imaging/tissue_detection.py` | HSV+Otsu tissue detection on thumbnails (`TissueDetectionConfig`, `detect_tissue`) |
| `imaging/patch_extraction.py` | Resolution-aware patch extraction (`target_mpp`/`native_level`), `read_patch` |
| `imaging/patch_sampling.py` | Deterministic patch grid generation, tissue-fraction filtering (summed-area table) |

## Request / data flow

### Tile render flow (SVS → OpenSlide → Deep Zoom → OpenSeadragon)

```
1. Browser: OpenSeadragon.open(dziUrl)
2. GET /api/slides/{id}/slide.dzi
   → SlideManager.get_dzi(id)
     → Registry.resolve(id) → SlideRecord (path safety check)
     → Manager._acquire(id) → OpenSlide.open(path) [lazy, LRU]
     → TileService.dzi_xml(DeepZoomGenerator) → XML string
3. Browser: OSD parses DZI XML, computes tile URLs
4. GET /api/slides/{id}/slide_files/{level}/{col}_{row}.jpeg
   → SlideManager.get_tile(id, level, col, row)
     → Manager._acquire(id) → reuse or open handle
     → TileService.tile_bytes(dzg, level, col, row)
       → dzg.get_tile(level, (col, row)) → PIL Image
       → _to_srgb (ICC→sRGB best-effort, RGB fallback)
       → JPEG encode (quality 85)
   → Response with ETag + Cache-Control
5. Browser: OSD draws tile to <canvas>
```

### Metadata flow

```
GET /api/slides/{id}
  → SlideManager.get_metadata(id)
    → OpenSlide.dimensions, .level_dimensions, .level_downsamples
    → properties: mpp-x, mpp-y, objective-power, vendor
    → SlideMetadata (level-0 pixel dimensions)
```

## API contracts

All endpoints under `/api` prefix. CORS: `GET, HEAD, OPTIONS` only.

| Method | Path | Response | Notes |
|--------|------|----------|-------|
| GET | `/api/health` | `HealthResponse` | openslide_version, data_dir, slides_count |
| GET | `/api/slides` | `list[SlideSummary]` | slide_id, display_name, file_size, status |
| GET | `/api/slides/{id}` | `SlideMetadata` | width, height, levels, mpp, objective_power, vendor |
| GET | `/api/slides/{id}/slide.dzi` | `application/xml` | DZI descriptor; ETag + Cache-Control |
| GET | `/api/slides/{id}/slide_files/{L}/{C}_{R}.jpeg` | `image/jpeg` | Tile; ETag + Cache-Control |

Errors return `ErrorResponse` (`{error: {code, detail}}`) with no internal path leakage.

## Coordinate conventions

- **Level-0 WSI pixels**: origin top-left, x right, y down (OpenSlide native).
- **Deep Zoom levels**: 0 = smallest overview, `level_count-1` = full resolution
  (distinct from OpenSlide native pyramid levels).
- **Tile coordinates**: `(column, row)` at a Deep Zoom level.
- Frontend click → `tiled.viewportToImageCoordinates()` → level-0 pixels.

## Cache strategy

| Layer | Mechanism |
|-------|-----------|
| HTTP tiles | `ETag` (sha256 of version+coords+tile params) + `Cache-Control: public, max-age=300, must-revalidate` |
| HTTP DZI | Same ETag + Cache-Control |
| Slide handles | Bounded LRU (`OrderedDict`, max 4), per-slide `threading.Lock` |
| File invalidation | `FileVersion` (size + mtime_ns + inode) — changed file re-opened |
| OpenSlide cache | `OpenSlideCache` feature-detected; silently ignored if unavailable |
| ICC transforms | Bounded cache (max 8) of ICC→sRGB transforms keyed by profile hash |

## Resource lifecycle

- **Lifespan** (`main.py`): `SlideRegistry`, `TileService`, `SlideManager` created
  at startup, stored in `app.state`. `manager.close_all()` on shutdown.
- **Slide handles**: opened lazily on first request, evicted by LRU when capacity
  exceeded (only idle handles evicted; busy handles block eviction temporarily).
- **DeepZoomGenerator**: built once per opened slide, reused across tile requests.
- **Frontend viewer**: OpenSeadragon instance created once (callback ref),
  `viewer.destroy()` on cleanup (StrictMode-safe).

## Operation types (clarification)

| Type | Description | Phase |
|------|-------------|-------|
| Viewer tile requests | HTTP GET for DZI/tile JPEG, served by `TileService` via OpenSlide. Stateless, cacheable, low-latency. | 1 ✅ |
| Image-processing operations | Tissue segmentation, patch extraction on WSI regions. CPU-bound, chunked, bounded memory. Reads via `SlideManager` or dedicated OpenSlide handles. | 2 (planned) |
| AI background jobs | Feature extraction, MIL inference. Long-running, async with progress reporting. Separate process manages own OpenSlide resources. | 3–4 (future) |

## Directory boundaries

| Directory | Status | Purpose |
|-----------|--------|---------|
| `src/backend/` | ✅ Exists | FastAPI API integration |
| `src/frontend/` | ✅ Exists | Interactive visualization, ROI selection |
| `src/ai/` | ❌ Not yet created | Reusable image-processing + AI algorithms (Phase 2+) |
| `experiments/` | ❌ Not yet created | Training/evaluation scripts importing `src/ai/` (Phase 3+) |

## Planned Phase 2 integration

Phase 2 adds an interactive image-processing workspace that reuses Phase 1
components. **None of this exists yet** — this section describes the plan only.

```
src/ai/                    (new) reusable algorithms: tissue segmentation, patch extraction
src/backend/app/api/routes/  (extend) tissue mask + patch endpoints
src/frontend/src/features/   (extend) ROI selection, mask overlay, patch grid
```

**Reuse from Phase 1:**
- `SlideManager` for reading WSI regions (or dedicated OpenSlide handles in `src/ai/`).
- Level-0 pixel coordinate convention for mask/patch alignment.
- `slide_id` opaque addressing.
- OpenSeadragon viewer for overlay and interactive ROI selection.

**Key constraint:** MPP and magnification are read from slide metadata, not
assumed. Native pyramid level ≠ optical magnification without verification.

## Implemented vs. future

| Component | Status | Phase |
|-----------|--------|-------|
| WSI file serving (OpenSlide + Deep Zoom) | ✅ Implemented | 1 |
| OpenSeadragon viewer (pan/zoom/navigator) | ✅ Implemented | 1 |
| Metadata display + coordinate readout | ✅ Implemented | 1 |
| Bounded LRU + thread safety | ✅ Implemented | 1 |
| HTTP caching (ETag + Cache-Control) | ✅ Implemented | 1 |
| Path traversal / symlink protection | ✅ Implemented | 1 |
| Synthetic pyramidal TIFF test fixture | ✅ Implemented | 1 |
| Browser integration test (Playwright) | ✅ Implemented | 1 |
| Tissue detection / segmentation | ❌ Planned | 2 |
| Interactive ROI selection | ❌ Planned | 2 |
| Patch extraction | ❌ Planned | 2 |
| Tissue-mask overlay | ❌ Planned | 2 |
| Feature extraction + AI pipeline | ❌ Future | 3 |
| MIL training / inference | ❌ Future | 3 |
| Visualization & evaluation | ❌ Future | 4 |
| Performance optimization & packaging | ❌ Future | 5 |
