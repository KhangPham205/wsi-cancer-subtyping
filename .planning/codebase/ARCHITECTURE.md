<!-- refreshed: 2026-09-28 -->
# Architecture

**Analysis Date:** 2026-09-28

## System Overview

```text
┌──────────────────────────────────────────────────────────────────────┐
│              Frontend SPA (React 18 + TS + Vite + OpenSeadragon)       │
├──────────────┬───────────────┬────────────────┬───────────────────────┤
│ SlideBrowser │  WSIViewer    │ ProcessingPanel│  AnalysisPanel        │
│ features/    │ features/     │ features/      │  features/analysis/   │
│ slide-browser│ wsi-viewer/   │ processing/    │                       │
└──────┬───────┴──────┬────────┴───────┬────────┴──────────┬────────────┘
       │  all HTTP via `src/frontend/src/services/api.ts` (/api proxy)  │
       ▼                                                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│             FastAPI backend `src/backend/app/` (no torch import)       │
│ api/routes/{slides,tiles,tissue,patches,analysis}.py  → api/deps.py    │
│ services/{slide_registry,slide_manager,tile_service,tissue_service,    │
│           patch_service,analysis_service,job_service}.py               │
└──────┬──────────────────────────────────────┬────────────────────────┘
       │ in-process (CPU-light: imaging,       │ enqueue job (SQLite) +
       │ manifests, registries)                │ subprocess.Popen worker
       ▼                                       ▼
┌──────────────────────────────┐   ┌──────────────────────────────────┐
│ `wsi_ai` library             │   │ Worker process                    │
│ `src/ai/wsi_ai/`             │◄──│ `wsi_ai/workers/analysis_worker`  │
│ imaging/ features/ models/   │   │ owns OpenSlide + CUDA; torch here │
│ inference/ training/ tasks/  │   └──────────────────────────────────┘
└──────────────┬───────────────┘
               ▼
┌──────────────────────────────────────────────────────────────────────┐
│ Filesystem store (git-ignored `data/`)                                 │
│ raw/ slides · processed/<slide_id>/{<extraction_id>/, features/,       │
│ inference/} · models/{encoders,checkpoints}/ · jobs/jobs.sqlite3+logs/ │
└──────────────────────────────────────────────────────────────────────┘
        ▲ offline CLI: `experiments/{prepare_features,train_mil,register_model}.py`
```

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| App factory / lifespan | Build all services, attach to `app.state`, start/stop JobService | `src/backend/app/main.py` |
| DI accessors | `Depends(get_x)` reading `request.app.state` | `src/backend/app/api/deps.py` |
| Settings | pydantic-settings (`WSI_` env), resolved dirs | `src/backend/app/core/config.py` |
| Error model | `WsiError` subclasses with `code`/`status_code`, handlers | `src/backend/app/errors.py` |
| SlideRegistry | Scan raw dir, stable `slide_id` | `src/backend/app/services/slide_registry.py`, `src/ai/wsi_ai/slide_identity.py` |
| SlideManager / TileService | LRU OpenSlide handle pool, DeepZoom DZI/tiles | `src/backend/app/services/slide_manager.py`, `tile_service.py` |
| TissueService / PatchService | Phase 2 tissue masks, patch grid preview/extraction (sync) | `src/backend/app/services/tissue_service.py`, `patch_service.py` |
| AnalysisService | Validate Phase 3 requests, compute IDs, enqueue jobs, read results | `src/backend/app/services/analysis_service.py` |
| JobService | Dispatcher thread; launches/reaps worker subprocesses | `src/backend/app/services/job_service.py` |
| JobStore | SQLite job queue (submit/claim/progress/complete/fail/recover) | `src/ai/wsi_ai/workers/job_store.py` |
| Analysis worker | CLI entry, `run_job` dispatch by `job_type` | `src/ai/wsi_ai/workers/analysis_worker.py` |
| Encoder registry | `ENCODER_SPECS` dict of `EncoderSpec` | `src/ai/wsi_ai/features/encoder_specs.py` |
| Feature store | Content-keyed HDF5 caches, atomic writer + file lock | `src/ai/wsi_ai/features/feature_store.py` |
| MIL model | `ABMIL` / `ABMILConfig` | `src/ai/wsi_ai/models/abmil.py` |
| Checkpoint contract / registry | Trusted `weights_only` loading + compat checks | `src/ai/wsi_ai/models/checkpoint.py`, `model_registry.py` |
| Inference pipeline | Features → predictor → result + attention | `src/ai/wsi_ai/inference/pipeline.py`, `predictor.py`, `results.py` |
| Training | Bag dataset + trainer loop | `src/ai/wsi_ai/training/` |
| Tasks | Task config, validated label CSV, patient-grouped splits | `src/ai/wsi_ai/tasks/` |

## Pattern Overview

**Overall:** Layered monorepo — thin FastAPI orchestration layer over a pure-Python domain library (`wsi_ai`), with heavy ML offloaded to out-of-process workers through a SQLite job queue; filesystem as the artifact store.

**Key Characteristics:**
- Single implementation of algorithms in `wsi_ai`; backend and `experiments/` both import it.
- API process never imports torch (`src/backend/tests/test_analysis_api.py` guards this); torch-requiring code only runs inside the worker or experiments.
- Content-addressed, deterministic IDs (`extraction_id`, `feature_id`, `model_id`, `inference_id`, `job_id`); APIs expose IDs, never paths.
- Artifacts written atomically (tmp dir + rename) and read via dedicated modules (`patch_manifest.py`, `feature_store.py`, `inference/results.py`).
- Registries are plain dicts / directories (`ENCODER_SPECS`, `WSI_MODELS_DIR`) — explicit, no auto-download.

## Layers

**Frontend (UI):**
- Purpose: slide browsing, viewing, Phase 2 processing controls, Phase 3 analysis UI.
- Location: `src/frontend/src/`
- Contains: feature folders (component + hook + test), `services/api.ts` typed client, `App.tsx` state owner.
- Depends on: backend `/api/*` via Vite proxy (`src/frontend/vite.config.ts`).
- Used by: user browser.

**API routes:**
- Purpose: HTTP contract; parse, delegate, return Pydantic schema.
- Location: `src/backend/app/api/routes/`
- Contains: `APIRouter` modules, mounted with `prefix="/api"` in `main.py`.
- Depends on: `app/api/deps.py`, `app/schemas/`, services.
- Used by: frontend, tests.

**Backend services:**
- Purpose: orchestration, validation, ID computation, job submission, reading artifacts.
- Location: `src/backend/app/services/`
- Depends on: `wsi_ai` (non-torch modules), `app/errors.py`, `app/core/config.py`.
- Used by: routes (via `app.state`).

**Domain library (`wsi_ai`):**
- Purpose: imaging, features, models, training, inference, tasks, worker, runtime/device.
- Location: `src/ai/wsi_ai/`
- Depends on: OpenSlide, OpenCV, NumPy, h5py; `[ml]` extra for torch/torchvision.
- Used by: backend services, worker, `experiments/`.

**Offline experiments:**
- Purpose: feature prep, training, model registration, benchmarks.
- Location: `experiments/`
- Depends on: `wsi_ai`; YAML configs in `experiments/configs/`.

## Data Flow

### Primary Request Path (tile viewing)

1. `GET /api/slides/{id}/slide.dzi` and `/slide_files/{level}/{tile}.jpeg` (`src/backend/app/api/routes/tiles.py:30`, `:48`)
2. `SlideManager` resolves `slide_id` via `SlideRegistry`, pooled OpenSlide handle (`src/backend/app/services/slide_manager.py`)
3. `TileService` renders DeepZoom JPEG with ETag (`src/backend/app/services/tile_service.py`, `tiles.py:90`)

### Phase 2 processing (synchronous, in API process)

1. `POST /api/slides/{id}/tissue-mask` (`src/backend/app/api/routes/tissue.py:15`) → `TissueService` → `wsi_ai.imaging.tissue_detection`
2. `POST .../patches/preview` / `.../patches/extract` (`src/backend/app/api/routes/patches.py:33`, `:55`) → `PatchService` → `wsi_ai.imaging.patch_sampling` / `patch_extraction`
3. Manifest persisted to `data/processed/<slide_id>/<extraction_id>/` by `src/ai/wsi_ai/imaging/patch_manifest.py`

### Phase 3 analysis (async jobs)

1. `POST /api/slides/{id}/features/extract` (`src/backend/app/api/routes/analysis.py:60`) → `AnalysisService.submit_feature_extraction` (`src/backend/app/services/analysis_service.py:224`) validates manifest + encoder, computes `FeatureCacheIdentity`, calls `JobService.submit(job_type, slide_id, dedup_key, spec)` (`job_service.py:103`)
2. `JobService._dispatch` claims next job and `_launch`es `python -m wsi_ai.workers.analysis_worker --db ... --job-id ...` (`job_service.py:156`, `:166`)
3. Worker `run_job` dispatches on `job_type` (`src/ai/wsi_ai/workers/analysis_worker.py:52`) → `run_feature_extraction_job` (extractor + `FeatureCacheWriter`) or `run_inference_job` → `run_slide_inference` (`src/ai/wsi_ai/inference/pipeline.py:75`)
4. Progress via `ThrottledProgress` → `JobStore.update_progress`; result via `complete`/`fail` with `classify_error` codes
5. Frontend polls `GET /api/jobs/{job_id}`, `GET /api/inference/{inference_id}`, `GET /api/slides/{id}/analysis-status` (`analysis.py:93-99`, `:42`)

### Offline training

1. `experiments/prepare_features.py` builds caches → `experiments/train_mil.py --config experiments/configs/train_abmil.yaml` (task config, grouped split, train/val, single test eval, `report.json`)
2. `experiments/register_model.py` promotes checkpoint + contract into `data/models/checkpoints/` (trusted registry)

**State Management:**
- Backend: service singletons on `app.state`; durable state on disk + SQLite `data/jobs/jobs.sqlite3`; `recover_interrupted` on startup.
- Frontend: `useState` in `src/frontend/src/App.tsx` lifted and passed as props; per-feature hooks (`useSlides`, `useSlideMetadata`); `analysisRefreshKey` counter to trigger reloads. No global store library.

## Key Abstractions

**EncoderSpec / PreprocessingConfig:**
- Purpose: declarative encoder identity (dim, weights file + sha, preprocessing fingerprint).
- Examples: `src/ai/wsi_ai/features/encoder_specs.py`, loaded by `src/ai/wsi_ai/features/encoder.py`, weights via `features/weights.py`.
- Pattern: registry dict keyed by `encoder_id`. Add a new encoder (e.g. pathology FM for dual-encoder fusion) as a new entry here.

**FeatureCacheIdentity / FeatureCacheEntry / FeatureCacheWriter:**
- Purpose: one cache per (slide version, manifest fingerprint, encoder weights, preprocessing); row i == manifest row i.
- Examples: `src/ai/wsi_ai/features/feature_store.py`.

**CheckpointContract:**
- Purpose: model metadata + compatibility (patch signature, feature manifest, labels) validated on load.
- Examples: `src/ai/wsi_ai/models/checkpoint.py`; consumed by `ModelRegistry` and `MILPredictor` (`src/ai/wsi_ai/inference/predictor.py`).
- Pattern: currently assumes a single `feature_id`/encoder per model — fusion MIL must extend the contract to a list of required feature identities.

**JobRecord / job_type:**
- Purpose: generic queued unit of work with `spec` dict, dedup key, progress, error code.
- Examples: `src/ai/wsi_ai/workers/job_store.py`, constants `JOB_FEATURE_EXTRACTION` / `JOB_INFERENCE` in `analysis_worker.py`.
- Pattern: add a new job type = new constant + `run_*_job(spec, progress)` + branch in `run_job` + submitter method in a backend service.

**Task config:**
- Purpose: explicit label mapping + validated CSV + grouped splits.
- Examples: `src/ai/wsi_ai/tasks/task_config.py`, `labels.py`, `splits.py`, `experiments/configs/task_template.yaml`.

## Entry Points

**Backend API:**
- Location: `src/backend/app/main.py` (`app = create_app()`)
- Triggers: `uvicorn app.main:app`
- Responsibilities: build services, mount routers, start job dispatcher.

**AI worker:**
- Location: `src/ai/wsi_ai/workers/analysis_worker.py:179` (`main`)
- Triggers: `JobService._launch` subprocess.
- Responsibilities: execute one job, report progress/result to SQLite.

**Frontend:**
- Location: `src/frontend/src/main.tsx` → `App.tsx`
- Triggers: `npm run dev` / built bundle.

**CLIs:**
- `experiments/prepare_features.py`, `experiments/train_mil.py`, `experiments/register_model.py`, `python -m wsi_ai.features.weights download`, `src/backend/scripts/make_synthetic_wsi.py`, `src/backend/scripts/perf_check.py`.

## Architectural Constraints

- **Threading:** FastAPI sync endpoints (threadpool); one JobService dispatcher thread (`_loop`); worker concurrency `ai_max_concurrent_jobs` (default 1).
- **Process isolation:** torch/CUDA only in worker or experiments; never import torch-dependent `wsi_ai` modules (`models/abmil.py`, `features/encoder.py`, `training/`) at backend module import time.
- **Global state:** `app.state` singletons (`main.py`); `ENCODER_SPECS` module dict; `get_settings()` cached settings.
- **Trust boundary:** models only from `WSI_MODELS_DIR` with `weights_only` load; synthetic models blocked unless `allow_synthetic_models`.
- **Coordinates:** level-0 pixels, top-left; MPP from metadata only (`src/ai/wsi_ai/imaging/coordinate_transform.py`).
- **Circular imports:** none detected; dependency direction is frontend → backend → `wsi_ai`, never reverse.
- **External network:** none at runtime; any LLM/RAG layer is a new outbound dependency and should be isolated behind a backend service with config in `app/core/config.py`.

## Anti-Patterns

### Running heavy compute inside the API process

**What happens:** tempting to call feature extraction/inference (or LLM/embedding generation) directly from a route.
**Why it's wrong:** imports torch into API, blocks threadpool, breaks the no-torch test.
**Do this instead:** submit via `JobService.submit` from a service like `AnalysisService.submit_prediction` (`src/backend/app/services/analysis_service.py:270`) and implement a `run_*_job` in `src/ai/wsi_ai/workers/analysis_worker.py`.

### Passing filesystem paths through the API

**What happens:** returning or accepting paths to caches/checkpoints.
**Why it's wrong:** leaks layout, bypasses validation; errors must not leak absolute paths (`src/backend/app/errors.py`).
**Do this instead:** accept/return IDs and resolve with `feature_store.find_feature_cache`, `ModelRegistry.resolve_dir`, `inference/results.py`.

### Duplicating algorithms in backend or experiments

**What happens:** reimplementing model/eval code in `experiments/` or `app/services/`.
**Why it's wrong:** divergence between training and serving.
**Do this instead:** put logic in `src/ai/wsi_ai/<subpackage>/` and import it.

## Error Handling

**Strategy:** typed domain exceptions mapped to structured `ErrorResponse` JSON.

**Patterns:**
- Backend: raise `WsiError` subclasses (`code`, `status_code`) from `src/backend/app/errors.py`; handlers registered via `register_exception_handlers(app)`.
- `wsi_ai`: module-specific exceptions (`FeatureCacheError`, `CheckpointError`, `IncompatibleCheckpointError`, `ModelNotFoundError`, `UnknownEncoderError`, `EmptyBagError`).
- Worker: `classify_error` (`analysis_worker.py:136`) → stable `error_code` + safe message stored in JobStore.
- Frontend: `ApiError` class in `src/frontend/src/services/api.ts`.

## Cross-Cutting Concerns

**Logging:** stdlib `logging` (`logging.basicConfig` in `main.py`); worker stdout/stderr to `data/jobs/logs/<job_id>.log`.
**Validation:** Pydantic v2 schemas in `src/backend/app/schemas/`; contract `validate()` + compat checks in `wsi_ai.models.checkpoint`; task/label validation in `wsi_ai.tasks`.
**Authentication:** none (local single-user tool; CORS restricted to Vite origins in `config.py`).

---

*Architecture analysis: 2026-09-28*
