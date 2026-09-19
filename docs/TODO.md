# TODO — Prioritized Actionable Checklist

> Verify against code before acting. Mark items `[x]` only when verified.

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
- [x] Performance measured (`perf_results/phase1.json`)
- [x] Documentation: README, `.env.example`, `docs/phase1-viewer.md`

## Phase 1 — Remaining issues

- [ ] **Commit Phase 1 work to git.** All changes are uncommitted (only initial
      commit exists). `git status` shows modified `.gitignore`, `README.md` and
      untracked `.env.example`, `data/`, `docs/`, `src/`.
- [ ] **Real .svs integration tests.** `tests/test_integration_real_svs.py` has 2
      skipped tests. Place a genuine .svs in `data/raw/` to exercise them.
- [x] **Fix extension list in docs.** `docs/phase1-viewer.md` and `README.md`
      previously listed `.ndpi`, `.mrxs` — corrected to `.svs`, `.tif`, `.tiff`
      (matches `slide_registry.py:SUPPORTED_EXTENSIONS`).

## Phase 2 — Tissue detection & patch extraction (not started)

- [ ] Define tissue segmentation approach (Otsu? ML-based? on tiles or downscaled)
- [ ] Implement tissue mask generation service (reuse `SlideManager` handles)
- [ ] Implement patch extraction at target resolution with level-0 coordinates
- [ ] Add API endpoints for tissue mask + patch list
- [ ] Add tests (synthetic + real .svs if available)
- [ ] Update `docs/ARCHITECTURE.md` and `docs/TODO.md` after implementation

## Phase 3+ — Future (see `docs/PLAN.md`)

Not yet actionable. Define after Phase 2.
