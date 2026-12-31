# Development Roadmap

> Single source of truth for the project roadmap. Last verified: 2026-10-29 (Phases 19-24: 2026-12-31).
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
>
> **2026-10-29: v1.0 summary.** The v1.0 goal is an end-to-end course-project demo with honest documentation (Phase 18 was
> de-scoped to it on 2026-10-28). The table below gives each phase's status and the honesty levels it reached; the
> per-requirement levels, open items and deferred plans are in [`docs/TODO.md`](TODO.md) ("v1.0 status"), the progress table is in
> [`.planning/ROADMAP.md`](../.planning/ROADMAP.md), and the final report is [`docs/v1-report.md`](v1-report.md) (Vietnamese; the first part was written by plan 18-29 and the
> rest follows in 18-32 and 18-34).

### v1.0 summary (phase, status, honesty level)

Levels: **I** IMPLEMENTED · **S** SYNTHETIC-TESTED · **R** REAL-VERIFIED · **L** TRAINED-ON-REAL · BLOCKED (README legend). Nothing is
rounded up; a held-out or clinical claim is made nowhere.

| Phase | Name | Status (2026-10-29) | Levels reached |
|-------|------|---------------------|----------------|
| 1 | WSI Viewer | Complete | I, S, R |
| 2 | WSI Image Processing | Complete | I, S, R |
| 3 | Feature Extraction, MIL and Inference | Complete (engineering); real training moved to Phase 7 | I, S, R |
| 4 | Feasibility spikes and repo hygiene | Complete | I, S, R |
| 5 | Training and evaluation contracts | Complete | I, S (RUN-01 R) |
| 6 | TCGA-NSCLC cohort acquisition and QC | Complete (DATA-06 partial) | I, S, R |
| 7 | Baseline MIL on real data | Complete | L, R (CV model-selection estimate) |
| 8 | Dual-path encoders and cohort features | Complete | I, S, R |
| 9 | Fusion model and Table-5 ablation | Complete | I, S, R, L (CV model-selection estimates) |
| 10 | Explainability and screening UI | Open on XAI-03 (tile latency NOT met, deferred) | I, S, R |
| 11 | Knowledge base, corpus and KG | Executed | I, S, R |
| 12 | GraphRAG retrieval | Executed | I, S, R (mechanics) |
| 13 | Grounded generation and safety engine | Executed | I, S (GEN-01 R, EN mechanics) |
| 14 | Assistant service integration | Open: live R parts of SVC-02, SVC-03, SVC-06 | I, S |
| 15 | AI Insight, Q&A and PDF report UI | Held open: UI-05 BLOCKED (no Vietnamese medical reviewer), R rows open | I, S |
| 16 | Vision held-out evaluation | Complete (test accessed once, 30 patients) | L (descriptive, cannot rank models) |
| 17 | RAG, safety and systems evaluation | Closed dev-only (17-41..17-48 deferred); EVR-01..EVR-06 open | I at dev level (AI/script labels) |
| 18 | Hardening, packaging and final docs | In progress (de-scoped; 9 plans deferred) | I, S, R (DOC-01 targets I) |

Phases 1-18 are the v1.0 milestone. The work after it, status 2026-12-31:

| Phase | Name | Status | Levels reached |
|-------|------|--------|----------------|
| 19 | Pathology encoder (Phikon-v2) and shared context-MIL base | Executed; [report](phase19-20-report.md) | I, S, R, L (CV model-selection estimates) |
| 20 | TransMIL vs Bi-Mamba, refit of M1, UI polish | Executed; M1 is experimental in the app | I, S, R, L |
| 21 | PathText evaluation of the assistant, demo rehearsal | Executed, except two items that need a user decision ([`docs/TODO.md`](TODO.md)) | I, S, R (descriptive) |
| 22 | Web app: slide library, URLs, one-click analysis | Complete, screenshots approved by the user | I, S, R |
| 23 | Slide upload and delete, sign-in, HTTPS, Docker | Complete; the GPU setup inside Docker was never run | I, S, R |
| 24 | P1 (ABMIL on Phikon-v2) as the default model | Complete; [evidence and limits](phase24-abmil-p1.md) | R, L |

"Dataset improvements", once listed as Phase 20, is still future work and has no phase number.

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

## Phases 4–6 of the old plan — superseded by milestone v1.0

The three FUTURE sections that stood here (old Phase 4 "Visualization & Evaluation", old Phase 5 "Performance Optimization &
Packaging", old Phase 6 "Data Management & Usability") were replaced on 2026-10-29 by this mapping; their scope lives in the milestone
plan [`.planning/ROADMAP.md`](../.planning/ROADMAP.md):

| Old section | Where its scope went |
|-------------|----------------------|
| Phase 4 — visualisation: predictions, attention heatmap, important patches, metrics | v1.0 Phase 10 (explainability and screening UI) and Phase 16 (vision held-out evaluation) |
| Phase 5 — performance, packaging, final documentation | v1.0 Phase 17 (evaluation) and Phase 18 (hardening, packaging, final docs); profiling and performance fixes are deferred (see [`docs/TODO.md`](TODO.md)) |
| Phase 6 — data management and usability (upload, dataset management, history) | upload and delete: done in Phase 23; dataset management and analysis history: milestone v2.0, not started |

Constraints that carried over: attention maps are never described as clinically validated evidence, and no new infrastructure
(Rust, Go, Redis, distributed systems) is introduced without evidence that the current architecture needs it. Phases 19 to 24 came after
v1.0; see the second table of the summary above.
