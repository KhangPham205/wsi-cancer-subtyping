# External Integrations

**Analysis Date:** 2026-09-28

## APIs & External Services

**Model weights (the only outbound network call):**
- PyTorch model hub CDN at `https://download.pytorch.org/models/resnet50-0676ba61.pth`. This URL is declared in `src/ai/wsi_ai/features/encoder_specs.py`.
  - SDK/Client: `torch.hub.download_url_to_file`, called in `src/ai/wsi_ai/features/weights.py`
  - Behavior: runs only through an explicit CLI (`python -m wsi_ai.features.weights download|status`). The download is verified against `weights_sha256_prefix`. The runtime loader never downloads anything.
  - Auth: none
- Gated pathology foundation models (UNI, CONCH) are not integrated. `EncoderSpec.weights_url` may be `None`, which means the weights must be installed manually. To add a new encoder (for example, the second branch of a dual-encoder fusion model), register another `EncoderSpec` in `src/ai/wsi_ai/features/encoder_specs.py`.

**LLM / RAG providers:**
- Not detected. The codebase has no LLM SDK, embedding service, vector store or graph DB. A ClinicGraphRAG layer would be the first external API integration. Follow these conventions for it:
  - Put credentials in `Settings` (`src/backend/app/core/config.py`) using `WSI_`-prefixed variables
  - Make outbound calls from a new service in `src/backend/app/services/`, or from a worker job, never from route handlers
  - Keep heavy clients out of the API process, just as torch is kept out

**Public datasets (TCGA-NSCLC):**
- Not integrated. The project has no GDC API client. Slides are expected to be placed manually in `data/raw/`, which `WSI_DATA_DIR` points to.

## Data Storage

**Databases:**
- SQLite (standard library `sqlite3`, WAL mode, 30s busy timeout)
  - Connection: file path `<WSI_JOBS_DIR>/jobs.sqlite3`, wired in `src/backend/app/main.py`
  - Client: raw SQL in `src/ai/wsi_ai/workers/job_store.py` (`JobStore`). There is no ORM. It is shared by the backend dispatcher (`src/backend/app/services/job_service.py`) and the worker (`src/ai/wsi_ai/workers/analysis_worker.py`).

**File Storage:**
- Local filesystem only:
  - `data/raw/` holds the WSI slides (`.svs` and other OpenSlide formats). It is read-only.
  - `data/processed/` holds tissue masks, patch manifests (`src/ai/wsi_ai/imaging/patch_manifest.py`), HDF5 feature caches (`src/ai/wsi_ai/features/feature_store.py`) and inference results (`src/ai/wsi_ai/inference/results.py`)
  - `data/models/checkpoints/<model_id>/` is the trusted MIL checkpoint registry (`src/ai/wsi_ai/models/model_registry.py`, `checkpoint.py`)
  - `data/models/encoders/<encoder_id>/` holds the encoder weights
  - `data/jobs/` holds the SQLite DB and per-job worker logs
  - `experiments/runs/` holds training outputs and is git-ignored

**Caching:**
- In-process only. `src/backend/app/services/slide_manager.py` keeps an LRU pool of OpenSlide handles (`WSI_MAX_OPEN_SLIDES`) and an optional `OpenSlideCache` (`WSI_OPENSLIDE_CACHE_BYTES`). Feature caches on disk are keyed by encoder, preprocessing fingerprint and patch definition.

## Authentication & Identity

**Auth Provider:**
- None. The API is unauthenticated and meant for local, single-user use. Slide access is protected by path confinement through `src/backend/app/services/slide_registry.py` and `src/ai/wsi_ai/slide_identity.py`. Internal job specs (local paths) are never exposed (`JobRecord.public_dict()`).

## Monitoring & Observability

**Error Tracking:**
- None. Structured API errors are defined in `src/backend/app/errors.py` (for example `encoder_unavailable` returns 409).

**Logs:**
- The standard library `logging` handles backend logs. Each job's worker writes stdout/stderr to a log file under `data/jobs/` (`job_service.py`). There are no metrics or tracing.
- Benchmarks live in `src/backend/scripts/perf_check.py` and `experiments/benchmarks/`, and write output to `perf_results/`.

## CI/CD & Deployment

**Hosting:**
- Local machine only: uvicorn on :8000, with Vite on :5173 (dev) or :4173 (preview). The frontend proxies `/api` to the backend (`src/frontend/vite.config.ts`). The project has no Docker files.

**CI Pipeline:**
- None. There is no `.github/` directory. Tests are run manually as described in `docs/DEV_GUIDE.md`.

## Environment Configuration

**Required env vars:**
- None are strictly required, because every setting has a default. The commonly overridden ones are `WSI_DATA_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR`, `WSI_ENCODER_WEIGHTS_DIR`, `WSI_JOBS_DIR`, `WSI_AI_DEVICE` and `WSI_CORS_ORIGINS`.

**Secrets location:**
- The project currently uses no secrets. The `.env.example` (root) and `src/backend/.env.example` templates exist. The runtime reads `src/backend/.env`. Put future API keys (LLM providers) only in that git-ignored `.env`.

## Webhooks & Callbacks

**Incoming:**
- None. The frontend polls job status over REST (`src/backend/app/api/routes/analysis.py`, `src/frontend/src/services/api.ts`).

**Outgoing:**
- None

## Internal Process Integration

- Backend to worker: the `JobService` dispatcher starts `python -m wsi_ai.workers.analysis_worker --db <jobs.sqlite3> --job-id <id>` as a subprocess. The job's state is recorded in SQLite. Concurrency is capped by `WSI_AI_MAX_CONCURRENT_JOBS`. New long-running job types (dual-encoder feature extraction, fusion MIL inference, RAG indexing) should follow this path: add a `job_type` handled by the worker module under `src/ai/wsi_ai/workers/`, and enqueue it through `src/backend/app/services/job_service.py`.

---

*Integration audit: 2026-09-28*
