# Architecture — Phases 1–3 (Viewer, Image Processing, AI Analysis) plus Phase 5 contracts

> Verified against source as of 2026-09-23; the Phase 5 modules and on-disk
> state were added on 2026-10-12. Rationale: `docs/DECISIONS.md`.
> Roadmap/status: `docs/PLAN.md`.

## System overview

```
Browser (React + OpenSeadragon 4.1)
  │  Phase 1  GET  /api/slides, /api/slides/{id}, slide.dzi, slide_files/...
  │  Phase 2  POST /api/slides/{id}/tissue-mask | patches/preview | patches/extract
  │  Phase 3  GET  /api/encoders, /api/models, /api/slides/{id}/analysis-status ...
  │           POST /api/slides/{id}/features/extract | predict  (202 + job)
  │  (same-origin via Vite proxy /api → :8000)
  ▼
FastAPI process (never imports PyTorch)
  ├─ SlideRegistry     opaque slide_id ↔ file, path/symlink safety, FileVersion
  ├─ SlideManager      bounded LRU OpenSlide pool, per-slide locks (tiles, Phase 2)
  ├─ TileService       DeepZoomGenerator → JPEG on demand
  ├─ TissueService     tissue masks (in-memory cache) + overlay PNG
  ├─ PatchService      patch grids, patch preview, manifest persistence
  ├─ AnalysisService   Phase 3 validation, cache/result lookup, job submission
  └─ JobService        dispatcher thread → worker processes (max 1 by default)
          │  SQLite job store (data/jobs/jobs.sqlite3): queued/running/completed/failed
          ▼
AI worker process  (python -m wsi_ai.workers.analysis_worker --job-id ...)
  owns its OpenSlide handles, encoder/MIL model, CUDA context
  └─ wsi_ai: manifest → streaming patches → frozen encoder → feature cache
             → ABMIL → result.json + attention.h5

src/ai/wsi_ai/  (shared package; imported by backend, worker, experiments/)
experiments/    (batch preparation, training, registration, benchmarks)
data/           raw/ slides · processed/ derived artifacts · models/ · jobs/  (git-ignored)
```

## Components

### Backend (`src/backend/app/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| Settings | `core/config.py` | `WSI_` env config: data/processed/models/encoder/jobs dirs, AI defaults |
| Schemas | `schemas/slides.py`, `tissue.py`, `analysis.py` | Pydantic contracts (no filesystem paths in Phase 3 schemas) |
| Registry | `services/slide_registry.py` | Discovery, opaque `slide_id` (via `wsi_ai.slide_identity`), path safety |
| Manager | `services/slide_manager.py` | LRU OpenSlide pool, per-slide locks, version invalidation |
| TileService | `services/tile_service.py` | Deep Zoom tiles, ICC→sRGB |
| TissueService | `services/tissue_service.py` | Tissue detection via `wsi_ai`, mask cache, overlay PNG |
| PatchService | `services/patch_service.py` | Grid preview, patch preview, manifest persistence via `wsi_ai` |
| AnalysisService | `services/analysis_service.py` | Manifest readiness, encoder availability, feature/inference IDs, job submission, status aggregation |
| JobService | `services/job_service.py` | Worker process lifecycle, bounded concurrency, crash/restart recovery |
| Routes | `api/routes/{slides,tiles,tissue,patches,analysis}.py` | HTTP endpoints |
| Errors | `errors.py` | `WsiError` hierarchy → `{error: {code, detail}}` |
| App | `main.py` | Factory, lifespan (starts/stops dispatcher), CORS, routers |

### AI package (`src/ai/wsi_ai/`)

| Module | Torch? | Responsibility |
|--------|:------:|----------------|
| `slide_identity.py` | no | `compute_slide_id`, `slide_file_version` |
| `imaging/tissue_detection.py` | no | HSV+Otsu detection, `read_thumbnail`, `compute_mask_id` |
| `imaging/coordinate_transform.py` | no | level-0 ↔ mask ↔ native level, ROI validation |
| `imaging/patch_extraction.py` | no | Footprints, level selection, `read_patch` |
| `imaging/patch_sampling.py` | no | Deterministic tissue-filtered grid (summed-area table) |
| `imaging/patch_manifest.py` | no | Manifest read/write (atomic), content fingerprint, `compute_extraction_id` |
| `features/encoder_specs.py` | no | Encoder registry, preprocessing config/fingerprint, weights availability |
| `features/weights.py` | CLI | Explicit, checksum-verified weight download |
| `features/encoder.py` | yes | `load_encoder`, `preprocess_patch`, `Encoder.encode_batch` |
| `features/patch_dataset.py` | yes | On-demand patch dataset, per-process OpenSlide handle |
| `features/extractor.py` | yes | Bounded DataLoader extraction, autocast, OOM policy, runtime metadata |
| `features/feature_store.py` | no | Feature identity, incremental locked writer, validated reader |
| `models/abmil.py` | yes | Gated-attention ABMIL, exact chunked pooling |
| `models/checkpoint.py` | lazy | Checkpoint contract, compatibility checks, safe save/load |
| `models/model_registry.py` | lazy | Trusted registry listing/loading by `model_id` |
| `models/factory.py` | lazy | Architecture registry, `build_model` (ADR-32) |
| `tasks/*` | no | `TaskConfig`, labeled CSV validation, leakage-free splits |
| `tasks/splits.py` | no | Single splits plus repeated site/patient CV: `CVConfig`, `make_cv_split`, `SITE_CV_5X3`, `cv-split/1.0` reader/writer (ADR-33) |
| `training/*` | yes | Bag datasets from caches (multi-part bags), training with validation selection |
| `training/runner.py` | yes | `run_training` seam under `experiments/train_mil.py` (ADR-32, ADR-34) |
| `evaluation/metrics.py` | no | Accuracy, macro-F1, balanced accuracy, confusion matrix, per-class P/R/F1/AUROC |
| `evaluation/calibration.py` | no | ECE, reliability bins and temperature scaling |
| `evaluation/uncertainty.py` | no | Wilson interval and the patient-cluster stratified bootstrap |
| `evaluation/stats.py` | no | The single implementation of intervals and paired tests (R-36) |
| `evaluation/protocol.py` | no | `eval-protocol/1.0` loader and validator, fails closed on a template |
| `evaluation/run_manifest.py` | no | `run-manifest/1.0` writer and snapshots, five honesty levels |
| `evaluation/test_lock.py` | no | Content-keyed held-out test lock and `status` CLI (ADR-33) |
| `inference/results.py` | no | `inference_id`, result storage/lookup |
| `inference/predictor.py`, `pipeline.py` | yes | Full-bag prediction; end-to-end slide inference |
| `runtime/device.py` | yes | auto/cpu/cuda policy, precision, OOM detection, post-init VRAM headroom check |
| `runtime/paths.py` | no | Repo-rooted paths and the absolute-only `WSI_*` policy; `--json` probe (ADR-34) |
| `runtime/filelock.py` | no | `FileLock` (flock with O_EXCL fallback) and `pid_alive` |
| `runtime/gpu_lease.py` | no | `GpuLease`, Ollama unload, pre-init headroom, `status`/`unload` CLI (ADR-34) |
| `runtime/gpu_session.py` | CLI | `gpu_session` order (lease, unload, headroom), shared lease flags, exit code 5 |
| `workers/job_store.py` | no | SQLite job state machine |
| `workers/analysis_worker.py` | yes | Worker entrypoint, progress reporting, error classification |

### Frontend (`src/frontend/src/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| App | `App.tsx` | Layout, Phase 2/3 state, refresh wiring |
| API client | `services/api.ts` | Typed fetch wrappers for Phases 1–3 |
| WSIViewer | `features/wsi-viewer/` | Single OSD viewer: tiles, tissue overlay, ROI, patch grid |
| ProcessingPanel | `features/processing/` | Tissue detection, ROI, grid preview, Extract & Save |
| AnalysisPanel | `features/analysis/` | Patch data → features → model → prediction; job progress; unavailable states |
| SlideBrowser / MetadataPanel / StatusBar | `features/*`, `components/` | Slide list, metadata, status |

## Data flows

### Phase 3 feature extraction

```
POST /api/slides/{id}/features/extract {extraction_id}
 → AnalysisService: resolve slide → load manifest (must match current slide version,
   non-empty) → encoder spec + weights SHA-256 → feature_id (torch-free)
 → cache hit? 200 {status: completed}
 → else JobStore.submit(dedup_key=feature_id) → 202 {status: queued, job}
JobService thread: claim → spawn worker process
Worker: load manifest → ManifestPatchDataset (read_patch per item, own OpenSlide handle)
 → DataLoader(batch_size, num_workers, prefetch) → Encoder (eval, inference_mode, autocast)
 → FeatureCacheWriter (row i = manifest row i) → atomic publish → job completed
UI polls GET /api/slides/{id}/analysis-status every 1 s while jobs are active.
```

### Phase 3 prediction

```
POST /api/slides/{id}/predict {extraction_id, model_id}
 → registry contract (404 model_unavailable if none) → patch-definition + encoder checks
   (422 incompatible_model) → feature_id → inference_id (deterministic)
 → stored result? 200 completed : 202 job
Worker: run_slide_inference → cache hit or extract → MILPredictor (full bag, chunked)
 → data/processed/<slide_id>/inference/<inference_id>/{result.json, attention.h5}
```

## API contracts

All under `/api`. Errors: `{error: {code, detail}}`, no internal paths.

| Method | Path | Notes |
|--------|------|-------|
| GET | `/health`, `/slides`, `/slides/{id}` | Phase 1 |
| GET | `/slides/{id}/slide.dzi`, `/slides/{id}/slide_files/{L}/{C}_{R}.jpeg` | Phase 1, ETag |
| POST/GET | `/slides/{id}/tissue-mask[/{mask_id}[/overlay]]` | Phase 2 |
| POST | `/slides/{id}/patches/preview`, `/slides/{id}/patches/extract` | Phase 2 |
| GET | `/slides/{id}/patches/{extraction_id}/preview/{patch_id}` | Phase 2, JPEG |
| GET | `/encoders` | Encoder specs + weight availability |
| GET | `/models` | Trusted checkpoints (synthetic fixtures hidden) |
| GET | `/slides/{id}/analysis-status` | Aggregate for the AI panel |
| GET | `/slides/{id}/patch-extractions` | Saved manifests (`ready`/`stale`/`empty`) |
| GET | `/slides/{id}/features`, `/slides/{id}/features/{feature_id}` | Caches / status |
| POST | `/slides/{id}/features/extract` | 200 cached · 202 queued/running |
| POST | `/slides/{id}/predict` | 200 stored result · 202 job · 404 `model_unavailable` · 422 `incompatible_model` |
| GET | `/inference/{inference_id}`, `/jobs/{job_id}` | Status/result |

## On-disk artifacts (outside `src/`)

```
data/processed/<slide_id>/
  <extraction_id>/patches.h5, patch_manifest.json        Phase 2 manifest
  features/<feature_id>/features.h5, feature_manifest.json  Phase 3 cache
  features/.tmp-* , .lock-*                               in-progress (never read as cache)
  inference/<inference_id>/result.json, attention.h5      Phase 3 results
data/models/encoders/<encoder_id>/<weights file>          installed encoder weights
data/models/checkpoints/<model_id>/checkpoint.json, model_weights.pt   trusted registry
data/jobs/jobs.sqlite3, logs/<job_id>.log                 job store + worker logs
data/jobs/gpu.lock, gpu.lock.json                         GPU lease (flock) and holder sidecar
data/eval_locks/<task_id>/<test_set_sha256>.json          held-out test lock (+ .lock while written)
data/splits/                                              cv_split.json files and cohort registries (git-ignored)
experiments/runs/<run>/report.json, split.json, checkpoint/<model_id>/
experiments/runs/<run>/run_manifest.json                  run-manifest/1.0 (repo-relative paths only)
experiments/runs/<run>/test/test_access.json              test-access/1.0 record of a held-out access
data/raw/tcga_nsclc/metadata/                             Phase 6 frozen GDC snapshot + freeze_v1.json (git-ignored)
data/raw/tcga_nsclc/manifest/                             frame, selection, reserve, exclusions, replacements, summary_v1.json
data/raw/tcga_nsclc/labels/                               label CSV (holds barcodes and file names; never committed)
data/raw/tcga_nsclc/qc/                                   header records, slides_qc.csv, qc_failures.csv, qc_final_v1.json, manual review
data/raw/tcga_nsclc/slides/<gdc_file_id>/                 slide + .verified.json sidecar (+ .part while downloading)
data/raw/tcga_nsclc/quarantine/<gdc_file_id>/             pruned slides renamed <file_name>.quarantined + quarantine.json
data/raw/tcga_nsclc/_logs/                                download events, failures CSV, download_status.json
```

Phase 5 state notes:

- `gpu.lock` is the one machine-wide GPU lease. The worker, `prepare_features.py`,
  `train_mil.py` and the feature benchmark all take it through `gpu_session`
  (ADR-34). `python -m wsi_ai.runtime.gpu_lease status` reads the sidecar.
- The test-lock file is keyed by the content of the test set
  (`test_set_sha256`), never by a split file hash (ADR-33). `python -m
  wsi_ai.evaluation.test_lock status` reads the access count.
- Locations of `data/jobs`, `data/eval_locks`, `data/splits` and
  `experiments/runs` are resolved by `wsi_ai.runtime.paths`; the `WSI_*`
  overrides must be absolute (see `docs/DEV_GUIDE.md`, "Paths and environment").

- Phase 6 writes the whole TCGA-NSCLC cohort below `data/raw/tcga_nsclc/` and nothing
  to `data/staging/`. The slide registry discovers only `.svs`, `.tif` and `.tiff`, so a
  `.part` file and a quarantined slide (`.quarantined` suffix) are invisible to the app;
  its listing is cached against the top-level data directory's modification time, so the
  backend must be restarted after downloads and after `prune`. Only two generated files
  of the cohort are committed: `experiments/configs/tcga_nsclc_luad_lusc.yaml` and
  `experiments/datasets/tcga_nsclc/SHA256SUMS.v1`. Commands and rules:
  `docs/dataset-tcga-nsclc.md`; decision: ADR-35.
- Only `data/raw/README.txt` is tracked under `data/`; everything else is
  local-only (ADR-26). Feasibility-spike artifacts live under `data/spikes/`
  (`data/spikes/backup/` holds local safety copies of real artifacts).
- `patch_manifest.json` carries a top-level `resolution` block (resolution mode,
  slide / target / effective MPP, signed relative MPP error, `mpp_tolerance`,
  `mpp_tolerance_applied`). It is informational and not part of the manifest
  fingerprint; manifests without it (written before ADR-27) load unchanged.
- `extraction_config.mpp_tolerance` and the `|mpt=` suffix of the extraction
  cache key appear only when the MPP tolerance changed the footprint (ADR-27),
  so existing extraction IDs and fingerprints are unchanged.

## Coordinate conventions

- Level-0 WSI pixels, origin top-left, x right, y down — for masks, patches,
  feature rows, and attention values alike.
- Deep Zoom levels (viewer) are distinct from OpenSlide native levels.
- MPP/magnification come from slide metadata; never assumed.

## Resource lifecycle

- API lifespan creates registry, manager, services, `JobService`; on shutdown
  the dispatcher stops, running workers are terminated (jobs → failed), handles close.
- Worker process: lazily opens OpenSlide per process (DataLoader workers too),
  loads the encoder once per job, releases CUDA memory, exits.
- One GPU job at a time by default (`WSI_AI_MAX_CONCURRENT_JOBS=1`), and a
  machine-wide GPU lease (`data/jobs/gpu.lock`) so the worker and the CLIs never
  share the card with each other or with a loaded Ollama model (ADR-34).

## Cache strategy

| Layer | Mechanism |
|-------|-----------|
| HTTP tiles/DZI | ETag + `Cache-Control: public, max-age=300, must-revalidate` |
| Slide handles | LRU (max 4), per-slide lock, `FileVersion` invalidation |
| Tissue masks / grids | In-memory, keyed by slide + config (lost on restart) |
| Patch manifests | Disk; content fingerprint |
| Feature caches | Disk; `feature_id` = slide version + manifest fingerprint + encoder weights + preprocessing + algorithm |
| Inference results | Disk; `inference_id` = feature_id + model weights |
