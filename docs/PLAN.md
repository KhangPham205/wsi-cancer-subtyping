# Development Roadmap

> Last verified: 2026-09-20. See `docs/TODO.md` for actionable tasks.

## Phase 1 — WSI Viewer ✅ Complete

**Goal:** Local-first web app that opens pyramidal WSI files from the backend
filesystem and displays them with smooth pan/zoom.

**Delivered:**
- FastAPI backend with OpenSlide + DeepZoom tile serving
- React + OpenSeadragon frontend with metadata panel + coordinate readout
- Bounded LRU slide manager, thread-safe, path-traversal-safe
- HTTP caching (ETag + Cache-Control)
- 28 backend tests + 10 frontend unit tests + 1 Playwright browser test
- Performance measured (tile <8ms, ~300 rps, 85MB RSS)

**Acceptance status:** all tests pass. 2 backend tests skipped (require real
.svs file in `data/raw/`).

## Phase 2 — Tissue Detection & Patch Extraction (planned, not started)

**Scope:**
- Tissue vs. background segmentation on WSI tiles
- Patch extraction at target resolution (e.g., 256×256 at 20× or 40×)
- Patch coordinates in level-0 WSI pixels (reuse Phase 1 convention)
- Storage of patch metadata (coordinates, tissue percentage)

**Dependencies on Phase 1:**
- OpenSlide handle pool (`SlideManager`) for reading tile regions
- Coordinate convention (level-0 pixels) for patch alignment
- `slide_id` opaque addressing for patch-to-slide linkage

**Acceptance criteria (proposed):**
- Tissue mask covers >90% of tissue area, <5% of background
- Patch extraction produces reproducible coordinates for a given slide
- No full-resolution image loaded into memory
- Unit + integration tests pass

## Phase 3 — MIL Model Training & Inference (future)

**Scope:**
- Multiple instance learning model for cancer subtyping
- Training pipeline on extracted patches
- Inference endpoint returning subtype prediction + attention heatmap
- Model lifecycle (loading, versioning, GPU/CPU fallback)

**Dependencies on Phase 2:**
- Patch extraction pipeline
- Tissue masks for patch selection

**Acceptance criteria:** TBD — define after Phase 2 review.

## Phase 4 — Interpretability & Deployment (future)

**Scope:** Attention visualization overlaid on WSI, model comparison,
deployment packaging. Acceptance criteria TBD.
