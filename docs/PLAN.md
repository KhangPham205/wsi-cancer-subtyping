# Development Roadmap

> Single source of truth for the project roadmap. Last verified: 2026-09-23.
> See `docs/TODO.md` for actionable tasks.
>
> **2026-09-28: Milestone v1.0 "ClinicGraphRAG-WSI" (Phases 4–18) is planned in
> [`.planning/ROADMAP.md`](../.planning/ROADMAP.md)** (GSD format; requirements in
> `.planning/REQUIREMENTS.md`, decisions in `.planning/research/SUMMARY.md`, per-phase detail in
> `.planning/phases/`). That plan supersedes the "Phase 4–6 [FUTURE]" sections below. Their scope
> maps as follows:
> - old Phase 4 → new Phases 10 and 16;
> - old Phase 5 → new Phases 17 and 18;
> - old Phase 6 → milestone v2.0.
>
> Phases 1–3 below remain the historical record.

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

**Test status (verified 2026-09-20; updated 2026-09-23):**
- Backend: 28 automated tests passed. The 2 real-SVS integration tests were
  skipped until 2026-09-23 because of a wrong data path in the test; after the
  fix they run and pass against CMU-1.svs.
- Frontend: 10 unit tests passed. TypeScript typecheck clean.
- Browser integration (Playwright): 1 test passed (synthetic pyramidal TIFF).

**Performance (measured on synthetic 4096×4096, 4-level TIFF, single machine):**
- Metadata: mean 1.3 ms, p95 5.3 ms.
- Tile warm latency: 2.8–6.7 ms mean, 3.3–7.5 ms p95.
- Concurrency: 308 rps at 16 workers (100% OK).
- Backend RSS: 85 MB.
- These are **not universal guarantees** — they reflect synthetic-tile
  conditions on one machine. Real WSI tiles will differ.

**Commit:** `02efb84 feat: add phase 1 WSI viewer`.

---

## Phase 2 — WSI Image Processing ✅ IMPLEMENTED

Interactive image-processing workspace reusing the Phase 1 viewer and level-0
coordinate convention.

**Delivered:**
- `src/ai/wsi_ai/` reusable algorithm package:
  - `imaging/coordinate_transform.py` — level-0 ↔ mask ↔ native level conversions,
    ROI validation/clipping.
  - `imaging/tissue_detection.py` — HSV+Otsu tissue detection on thumbnails
    (`TissueDetectionConfig`, `detect_tissue` → `TissueMaskResult`).
  - `imaging/patch_extraction.py` — resolution-aware patch extraction
    (`target_mpp` / `native_level` modes), footprint computation, `read_patch`.
  - `imaging/patch_sampling.py` — deterministic patch grid with tissue-fraction
    filtering via summed-area table.
- Backend: tissue mask generation/caching/overlay (`tissue_service.py`),
  patch grid preview/extraction/persistence (`patch_service.py`, HDF5+JSON),
  6 new API endpoints, `processed_dir` config, new error types, CORS allows POST.
- Frontend: tissue-mask overlay (OSD overlay API), ROI drag selection,
  patch-grid canvas overlay, `ProcessingPanel.tsx` workspace, Phase 2 API client.

**Test status (verified 2026-09-20):**
- wsi_ai unit tests: 58 passed (coordinate transform, tissue detection, patch extraction).
- Backend: 54 passed, 2 skipped (Phase 1 real SVS fixtures).
- Frontend: 10 passed, TypeScript clean, Vite build success.
- Real SVS integration: 7 passed against CMU-1.svs (46000×32914, MPP=0.499,
  18.32% tissue, 4524 patches extracted).

**Directory boundaries:**
- `src/ai/` — reusable image-processing algorithms (✅ created).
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

## Phase 3 — Feature Extraction, MIL Training & WSI Inference ✅ ENGINEERING IMPLEMENTED · ⛔ REAL-DATA VALIDATION BLOCKED

Implemented 2026-09-23. See `docs/phase3-report.md` for the full report.

**Delivered (in `src/ai/wsi_ai/`, shared by worker and `experiments/`):**
- `imaging/patch_manifest.py` — single reader/writer of Phase 2 manifests
  (content fingerprint, atomic publish); backend now delegates to it.
- `features/` — `encoder_specs` (torch-free), `encoder` (frozen ResNet-50
  trunc, ImageNet baseline), `patch_dataset` (on-demand `read_patch`, per-process
  OpenSlide handles), `extractor` (bounded DataLoader, fp16/fp32, OOM split
  policy), `feature_store` (versioned HDF5 cache, atomic, locked), `weights` CLI.
- `models/` — ABMIL (exact chunked inference), checkpoint contract + safe
  loading, trusted model registry.
- `tasks/` — task config, validated label manifest, patient-grouped splits.
- `training/` + `evaluation/` — MIL training with validation-based selection;
  accuracy, macro-F1, confusion matrix, per-class P/R/F1/AUROC (undefined → None).
- `inference/` — end-to-end slide inference callable without FastAPI;
  deterministic `inference_id`; result JSON + attention HDF5.
- `workers/` — SQLite job store + worker process entrypoint.
- Backend: `JobService` (dispatcher, max 1 concurrent worker, restart
  recovery), `AnalysisService`, 10 endpoints (`/api/encoders`, `/api/models`,
  `/api/slides/{id}/analysis-status|patch-extractions|features|features/extract|features/{fid}|predict`,
  `/api/inference/{id}`, `/api/jobs/{id}`). The API process never imports torch.
- Frontend: `AnalysisPanel` (patch data → features → model → prediction, real
  job progress, honest unavailable states).
- `experiments/`: `prepare_features.py`, `train_mil.py`, `register_model.py`,
  configs, benchmarks.

**Status by level (no success claimed beyond what was executed):**

| Level | Status |
|-------|--------|
| Implemented | ✅ all components above |
| Tested (automated) | ✅ wsi_ai 207 · backend 88 (75 synthetic + 13 real-SVS) · experiments 4 · frontend 16 · Playwright 1 |
| Verified on real SVS | ✅ CMU-1.svs: 4524 patches → 4524×1024 embeddings via API + worker on CUDA (8.98 s, 504 patches/s); cache reuse; pixel parity with Phase 2 preview |
| Trained on real labeled data | ⛔ BLOCKED — no labeled dataset available |
| Real WSI-level prediction | ⛔ BLOCKED — no trained checkpoint; API/UI report "Model unavailable — training/checkpoint required." |

**Encoder:** `resnet50_trunc_imagenet` — ImageNet-pretrained engineering
baseline (not a pathology foundation model). See ADR-18.

**Acceptance criteria:**
- Engineering (met): Phase 1/2 unchanged and passing; patches streamed from
  Phase 2 coordinates without loading the WSI; batched frozen encoder; versioned
  persistent embeddings; ABMIL trainable on a labeled feature dataset; checkpoint
  contract validated at load; background jobs do not block tiles; honest UI.
- Real-data validation (not met): requires a genuine labeled dataset, training
  with patient-level splits, and held-out evaluation. Steps: `experiments/README.md`.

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

**Inputs available from Phase 3:** per-slide `result.json` (probabilities,
model/encoder metadata) and `attention.h5` (attention per patch row with
level-0 coordinates) under `data/processed/<slide_id>/inference/<inference_id>/`;
per-slide train/val/test predictions in `experiments/runs/<run>/report.json`.
Phase 4 needs a real trained checkpoint first.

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

---

## Phase 6 — Data Management & Usability [FUTURE, NOT STARTED]

**Scope:**
- Browser-based SVS upload, including large-file resumable/chunked upload.
- Slide and dataset management (registration, labels, metadata).
- Persistent application records and processing/prediction history.
- Usability improvements for non-developer users.

**Compatibility already in place:** all phases address slides by opaque
`slide_id` resolved through the slide registry; generated artifacts live
outside `src/`; APIs never expose filesystem paths. Uploaded slides can reuse
the Phase 2/3 pipelines once they are registered.
