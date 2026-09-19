# TODO — Prioritized Actionable Checklist

> Single source of truth for task status. Verify against code before acting.
> Mark `[x]` only when verified. See `docs/PLAN.md` for roadmap.

## Phase 1 — Completed (verified 2026-09-20)

- [x] Backend scaffolding (`src/backend/pyproject.toml`, app package structure)
- [x] Config + slide registry (`app/core/config.py`, `services/slide_registry.py`)
- [x] Slide manager + OpenSlide metadata (`services/slide_manager.py`)
- [x] DeepZoom tile service + API endpoints (`services/tile_service.py`, `api/routes/`)
- [x] Error handling + structured responses (`errors.py`)
- [x] FastAPI app factory + lifespan (`main.py`)
- [x] Backend tests: 28 passed, 2 skipped (`pytest -q`)
- [x] React + Vite + OpenSeadragon frontend (`src/frontend/src/`)
- [x] Metadata panel, slide browser, coordinate readout, status bar
- [x] HTTP caching (ETag + Cache-Control) on tiles and DZI
- [x] Frontend unit tests: 10 passed (`vitest run`)
- [x] TypeScript typecheck clean (`tsc --noEmit`)
- [x] Vite build success (`vite build`)
- [x] Playwright browser integration: 1 passed (`playwright test`)
- [x] Performance measured (`perf_results/phase1.json`, synthetic 4096×4096)
- [x] Documentation: README, `.env.example`, `docs/phase1-viewer.md`
- [x] Phase 1 committed (`02efb84`)
- [x] Fix extension list in docs → `.svs`, `.tif`, `.tiff` only

## Phase 1 — Remaining limitations

- [ ] **Real .svs integration tests.** `tests/test_integration_real_svs.py` has 2
      skipped tests. Place a genuine `.svs` in `data/raw/` to exercise them.
      Real-SVS validation has not been performed.
- [ ] **Performance on real WSI.** Measured only on synthetic 4096×4096 TIFF.
      Large real SVS (>10 GB) behavior under sustained load is unverified.

## Phase 2 — WSI Image Processing [CURRENT PRIORITY]

Dependency-ordered. Do not assume 40× or equate pyramid level with magnification.

### 2.1 Foundation
- [ ] Create `src/ai/` Python package for reusable image-processing algorithms.
- [ ] Define tissue segmentation interface (configurable, returns level-0 mask).
- [ ] Implement MPP/magnification resolution from slide metadata (handle missing).

### 2.2 Tissue detection
- [ ] Implement tissue/background segmentation in `src/ai/` (configurable).
- [ ] Add backend API endpoint for tissue mask generation (`src/backend/`).
- [ ] Add tissue-mask overlay on the WSI viewer (`src/frontend/`).

### 2.3 ROI & patch extraction
- [ ] Implement interactive ROI selection via OpenSeadragon (`src/frontend/`).
- [ ] Convert ROI to level-0 WSI pixel coordinates.
- [ ] Implement patch extraction from original SVS at target resolution (`src/ai/`).
- [ ] Ensure deterministic, reproducible extraction (same config → same coords).
- [ ] Implement chunked processing with bounded memory.
- [ ] Add tissue coverage calculation and configurable patch filtering.

### 2.4 Visualization & persistence
- [ ] Patch-grid visualization and selected-patch inspection (`src/frontend/`).
- [ ] Persistent patch coordinates and metadata.
- [ ] Backend API endpoints for patch list + extraction (`src/backend/`).

### 2.5 Tests
- [ ] Unit tests for segmentation, coordinate conversion, patch extraction.
- [ ] Integration tests (synthetic; real SVS if available).
- [ ] Verify mask overlay alignment with viewer.

## Phase 3–5 — Future milestones (see `docs/PLAN.md`)

Not yet actionable. Define after each preceding phase review.
