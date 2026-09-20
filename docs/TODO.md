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

## Phase 2 — WSI Image Processing ✅ Completed (verified 2026-09-20)

Dependency-ordered. Does not assume 40× or equate pyramid level with magnification.

### 2.1 Foundation
- [x] Create `src/ai/` Python package (`wsi_ai`) for reusable image-processing algorithms.
- [x] Define tissue segmentation interface (`TissueDetectionConfig`, `TissueMaskResult`,
      `detect_tissue`) — configurable, returns mask + level-0 scale metadata.
- [x] Implement MPP/magnification resolution from slide metadata with missing-data handling
      (`coordinate_transform.py`, `patch_extraction.py`).

### 2.2 Tissue detection
- [x] Implement tissue/background segmentation in `src/ai/imaging/tissue_detection.py`
      (HSV + Otsu, configurable, morphological cleanup, connected-component filtering).
- [x] Add backend API endpoints for tissue mask generation (`api/routes/tissue.py`).
- [x] Add tissue-mask overlay on the WSI viewer (`WSIViewer.tsx`, OSD overlay API).

### 2.3 ROI & patch extraction
- [x] Implement interactive ROI selection via OpenSeadragon (`WSIViewer.tsx`, drag mode).
- [x] Convert ROI to level-0 WSI pixel coordinates (`coordinate_transform.py`).
- [x] Implement patch extraction from original SVS at target resolution
      (`patch_extraction.py` — `target_mpp` / `native_level` modes).
- [x] Ensure deterministic, reproducible extraction (same config → same coords;
      `patch_sampling.py` grid generation, no random sampling).
- [x] Implement chunked processing with bounded memory (on-demand `read_region`,
      no full-res load; `patch_service.py` streams patches).
- [x] Add tissue coverage calculation and configurable patch filtering
      (summed-area table in `patch_sampling.py`, `min_tissue_fraction` filter).

### 2.4 Visualization & persistence
- [x] Patch-grid visualization and selected-patch inspection (`WSIViewer.tsx` canvas
      overlay, `ProcessingPanel.tsx` workspace).
- [x] Persistent patch coordinates and metadata (HDF5 + JSON manifest,
      `patch_service.persist_extraction`).
- [x] Backend API endpoints for patch list + extraction (`api/routes/patches.py`).

### 2.5 Tests
- [x] Unit tests for segmentation, coordinate conversion, patch extraction
      (`src/ai/tests/` — 58 passed).
- [x] Integration tests (synthetic; real SVS if available) — backend 54 passed,
      2 skipped; real SVS integration 7 passed against CMU-1.svs.
- [x] Verify mask overlay alignment with viewer (real SVS integration tests).

## Phase 3–5 — Future milestones (see `docs/PLAN.md`)

Not yet actionable. Define after each preceding phase review.
