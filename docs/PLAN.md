# Development Roadmap

> Single source of truth for the project roadmap. Last verified: 2026-09-20.
> See `docs/TODO.md` for actionable tasks.

## Phase 1 — WSI Viewer ✅ IMPLEMENTED

React + TypeScript + OpenSeadragon frontend. FastAPI + OpenSlide + Deep Zoom
backend.

**Delivered:**
- Local SVS discovery and metadata (`.svs`, `.tif`, `.tiff`).
- Direct, on-demand Deep Zoom tile serving from original WSI files.
- Interactive multi-resolution zoom/pan with navigator.
- Coordinate readout (level-0 WSI pixels) and metadata panel.
- Bounded slide-handle management (LRU, max 4, per-slide locks).
- HTTP caching (ETag + Cache-Control).
- Tests and performance measurements.

**Test status (verified 2026-09-20):**
- Backend: 28 automated tests passed. 2 integration tests **skipped** — they
  require a genuine `.svs` in `data/raw/` and were not executed.
- Frontend: 10 unit tests passed. TypeScript typecheck clean.
- Browser integration (Playwright): 1 test passed (synthetic pyramidal TIFF).
- Real-SVS validation has **not** been performed.

**Performance (measured on synthetic 4096×4096, 4-level TIFF, single machine):**
- Metadata: mean 1.3 ms, p95 5.3 ms.
- Tile warm latency: 2.8–6.7 ms mean, 3.3–7.5 ms p95.
- Concurrency: 308 rps at 16 workers (100% OK).
- Backend RSS: 85 MB.
- These are **not universal guarantees** — they reflect synthetic-tile
  conditions on one machine. Real WSI tiles will differ.

**Commit:** `02efb84 feat: add phase 1 WSI viewer`.

---

## Phase 2 — WSI Image Processing [NEXT]

Interactive image-processing workspace, not a standalone preprocessing script.
Must reuse the existing WSI viewer and level-0 coordinate convention.

**Scope:**
- Tissue/background detection from WSI.
- Configurable tissue segmentation and visual quality inspection.
- Tissue-mask overlay aligned with the WSI viewer.
- Interactive ROI selection using OpenSeadragon.
- ROI coordinate conversion to native level-0 WSI pixels.
- Patch extraction directly from original SVS files.
- Explicit target spatial resolution, patch size, and magnification.
- Correct handling of MPP, native pyramid levels, and missing metadata.
- Patch-grid visualization and selected-patch inspection.
- Tissue coverage calculation and configurable patch filtering.
- Persistent patch coordinates and metadata.
- Deterministic, reproducible extraction.
- Chunked processing with bounded memory usage.

**Directory boundaries:**
- `src/ai/` — reusable image-processing algorithms (to be created).
- `src/backend/` — API integration.
- `src/frontend/` — interactive visualization and ROI selection.

**Dependencies on Phase 1:**
- `SlideManager` handle pool for reading tile regions.
- Level-0 pixel coordinate convention for patch alignment.
- `slide_id` opaque addressing.
- OpenSeadragon viewer for overlay and ROI selection.

**Acceptance criteria (verifiable, no arbitrary accuracy thresholds):**
- Patch extraction is deterministic: same slide + config → same patch coords.
- No full-resolution image loaded into memory; chunked with bounded RSS.
- MPP and magnification are read from slide metadata, not assumed.
- Native pyramid level is not equated with a specific magnification without
  checking metadata and spatial resolution.
- All coordinates are level-0 WSI pixels, consistent with Phase 1.
- Tissue-mask overlay aligns with the viewer.
- Unit + integration tests pass (synthetic; real SVS if available).
- Tissue detection accuracy is **not** a mandatory acceptance criterion — it
  requires annotated ground truth and a defined evaluation protocol (TBD).

**Key constraints:**
- Do not assume all slides are scanned at 40×.
- Do not equate a native pyramid level with a specific optical magnification
  without checking slide metadata and spatial resolution.

---

## Phase 3 — Feature Extraction & AI Pipeline [FUTURE]

**Scope:**
- On-demand patch reading from original SVS files.
- Streaming and bounded producer-consumer processing.
- Configurable batch processing for pathology feature encoders.
- GPU/CPU resource management.
- Persistent feature embeddings and coordinate caching.
- Cache identity based on slide, preprocessing config, encoder, and model version.
- Asynchronous background jobs with progress reporting.
- Multiple Instance Learning models.
- Cancer subtype training and evaluation in `experiments/`.
- MIL inference using the shared Python AI package (`src/ai/`).

**Constraints:**
- Avoid loading all WSI patches into memory at once.
- Training code in `experiments/` imports `src/ai/`; do not duplicate model or
  preprocessing code.
- If an AI worker runs in a separate process, it must manage its own OpenSlide
  resources safely — do not share the FastAPI process's slide handles.

**Acceptance criteria:** TBD — define after Phase 2 review.

---

## Phase 4 — Visualization & Evaluation [FUTURE]

**Scope:**
- Slide-level cancer subtype predictions.
- Class probabilities and model information.
- Attention heatmap overlay on the WSI.
- Spatial alignment between patch coordinates and viewer coordinates.
- Visualization of important patches.
- Classification metrics: Accuracy, Macro-F1, AUROC, confusion matrix, and
  other appropriate evaluation metrics.
- Model comparison and experiment result visualization.

**Constraint:** Attention maps must not be described as clinically validated
diagnostic evidence.

**Acceptance criteria:** TBD.

---

## Phase 5 — Performance Optimization & Packaging [FUTURE]

**Scope:**
- Reproducible viewer and AI performance benchmarks.
- Tile latency, throughput, memory usage, and cache hit rate.
- Patch extraction throughput.
- Feature extraction time and peak VRAM.
- End-to-end inference latency.
- Profiling and optimization of measured bottlenecks.
- Resource cleanup and deployment packaging.
- Final documentation and reproducible setup instructions.

**Constraint:** Do not introduce Rust, Go, Redis, distributed systems, or
additional infrastructure without evidence that the current architecture
requires them.

**Acceptance criteria:** TBD.
