# AGENTS.md — AI Coding Entry Point

> **Reading order:** this file → `docs/TODO.md` → task-specific docs.
> Verify code before modifying; docs are navigation aids, not proof.

## Project

Cancer subtyping from histopathological whole-slide images (WSI). Five-phase
roadmap (see `docs/PLAN.md`):
1. WSI Viewer ✅ implemented
2. WSI Image Processing ✅ implemented (tissue detection, ROI, patches)
3. Feature Extraction & AI Pipeline (future) — **current priority**
4. Visualization & Evaluation (future)
5. Performance Optimization & Packaging (future)

## Tech stack (verified)

| Layer | Stack |
|-------|-------|
| Backend | FastAPI + OpenSlide + DeepZoomGenerator + Pillow + Pydantic v2 |
| Frontend | React 18 + TypeScript + Vite 5 + OpenSeadragon 4.1 |
| AI/Imaging | wsi_ai package: OpenCV + scikit-image + NumPy + HDF5 |
| Tests | pytest (backend + wsi_ai), vitest (frontend unit), Playwright (browser) |
| Runtime | Python ≥3.11,<3.15 · Node 18+ · libopenslide0 3.4.1 |

## Repository map

```
src/backend/app/            FastAPI application
  core/config.py            Settings (env prefix WSI_)
  schemas/                  slides.py, tissue.py (Pydantic models)
  services/                 slide_registry, slide_manager, tile_service,
                            tissue_service, patch_service
  api/routes/               slides.py, tiles.py, tissue.py, patches.py
  errors.py, main.py        Error handlers, app factory + lifespan
src/backend/tests/          54 passed, 2 skipped; 7 real-SVS passed
src/backend/scripts/        make_synthetic_wsi.py, perf_check.py
src/ai/wsi_ai/imaging/      Reusable algorithms: tissue_detection,
                            coordinate_transform, patch_extraction, patch_sampling
src/ai/tests/               58 passed (unit tests for algorithms)
src/frontend/src/           React app (features/, services/, components/)
src/frontend/tests/browser/ Playwright integration
experiments/                (planned) training/evaluation scripts
docs/                       Architecture, plan, decisions, dev guide
data/raw/                   WSI files (.svs, .tif, .tiff) — git-ignored
data/processed/             Generated masks, patch coords — git-ignored
```

## Critical conventions

- **Supported formats:** `.svs`, `.tif`, `.tiff` only
  (`slide_registry.py:SUPPORTED_EXTENSIONS`).
- **Coordinates:** level-0 WSI pixels, origin top-left, x right, y down.
- **slide_id:** opaque — `"slide_" + sha256(relative_path)[:16]`.
  API never accepts filesystem paths.
- **Tiles:** size=254, overlap=1, JPEG quality=85, `limit_bounds=False`.
- **Slide handles:** bounded LRU (max 4), per-slide `threading.Lock`.
- **MPP/magnification:** read from slide metadata, never assumed (not all
  slides are 40×; native pyramid level ≠ optical magnification).
- **Phase 2 code:** reusable algorithms in `src/ai/wsi_ai/`, API in `src/backend/`,
  UI in `src/frontend/`. Training in `experiments/` (Phase 3+).
- **Tissue detection:** HSV+Otsu on thumbnail (≤1024px), configurable. Mask is
  thumbnail-resolution — coarse at high zoom. Tissue fraction is descriptive, not accuracy.
- **Patch extraction:** target_mpp / native_level modes. Never assumes 40×.
  HDF5 + JSON manifest for persistence. Coordinates are level-0 WSI pixels.

## Development commands (verified)

```bash
cd src/backend && .venv/bin/python -m pytest     # 54 passed, 2 skipped
cd src/ai && <backend>/.venv/bin/python -m pytest  # 58 passed (wsi_ai)
cd src/backend && .venv/bin/uvicorn app.main:app --reload
cd src/frontend && npx vitest run                 # 10 passed
cd src/frontend && npx tsc --noEmit               # clean
cd src/frontend && npx vite build                 # success
cd src/frontend && npm run dev
cd src/frontend && npx playwright test            # 1 passed (browser)
```

See `docs/DEV_GUIDE.md` for full setup and troubleshooting.

## Documentation

| Doc | Content |
|-----|---------|
| `docs/ARCHITECTURE.md` | Component boundaries, data flows, API contracts |
| `docs/PLAN.md` | Roadmap, phase status, acceptance criteria |
| `docs/TODO.md` | Prioritized actionable checklist |
| `docs/DECISIONS.md` | Architectural decisions and rationale |
| `docs/DEV_GUIDE.md` | Setup, run, test, troubleshooting |
| `docs/phase1-viewer.md` | Phase 1 design detail (existing) |

## Updating context

- After a milestone: update `docs/TODO.md` + only the docs affected by the change.
- If code and docs disagree: inspect code, fix the discrepancy, update docs.
- Keep one source of truth per topic; link instead of duplicating.
- Never commit secrets, credentials, or patient data.
