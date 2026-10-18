# Technology Stack

**Analysis Date:** 2026-09-28

## Languages

**Primary:**
- Python >=3.11,<3.15 (verified 3.12.3 per `docs/DEV_GUIDE.md`). Used for the reusable AI/imaging package `src/ai/wsi_ai/`, the FastAPI backend `src/backend/app/`, and experiment scripts in `experiments/`.
- TypeScript ^5.5.3. Used for the React viewer frontend in `src/frontend/src/`.

**Secondary:**
- YAML. Task and training configs in `experiments/configs/` (`task_template.yaml`, `train_abmil.yaml`).
- SQL (SQLite DDL, embedded). Job schema in `src/ai/wsi_ai/workers/job_store.py`.
- JavaScript (Node). Postinstall script `src/frontend/scripts/copy-osd-images.js`.

## Runtime

**Environment:**
- CPython 3.11+, with one shared venv at `src/backend/.venv` for the API, the worker, and experiments (`docs/DEV_GUIDE.md`)
- Node.js >=18 for the Vite dev server and build
- System library: `libopenslide0` 3.4.1 (`openslide-tools`), needed by `openslide-python`
- Optional CUDA GPU. PyTorch verified at torch 2.14.0+cu130. Device and precision are chosen in `src/ai/wsi_ai/runtime/device.py`.

**Package Manager:**
- pip with setuptools editable installs: `pip install -e "../ai[ml,dev]" -e ".[dev]"` (run from `src/backend`)
- Python lockfile: missing (dependencies are ranges in the `pyproject.toml` files)
- npm, with lockfile present at `src/frontend/package-lock.json`
- No `.python-version` or `.nvmrc` file

## Frameworks

**Core:**
- FastAPI >=0.110 plus uvicorn[standard] >=0.27. HTTP API in `src/backend/app/main.py`, with routes in `src/backend/app/api/routes/` (`slides.py`, `tiles.py`, `tissue.py`, `patches.py`, `analysis.py`)
- Pydantic >=2.6 and pydantic-settings >=2.2. Schemas live in `src/backend/app/schemas/` and settings in `src/backend/app/core/config.py`.
- PyTorch >=2.4 and torchvision >=0.19 (`wsi-ai[ml]` extra). Used for the encoder (`src/ai/wsi_ai/features/encoder.py`), ABMIL (`src/ai/wsi_ai/models/abmil.py`), training (`src/ai/wsi_ai/training/trainer.py`) and inference (`src/ai/wsi_ai/inference/`). Only worker and experiment processes import it; the API process never does.
- React ^18.3.1 with OpenSeadragon ^4.1.1. Deep Zoom viewer in `src/frontend/src/features/wsi-viewer/WSIViewer.tsx`.

**Testing:**
- pytest >=8.0 with pytest-asyncio >=0.23 (`asyncio_mode = "auto"`) and httpx >=0.27 for API tests
- tifffile >=2024.1 for synthetic WSI fixtures (`src/backend/scripts/make_synthetic_wsi.py`)
- vitest ^2.0.3, jsdom ^24.1.0, and @testing-library/react ^15 / jest-dom ^6 for the frontend
- @playwright/test ^1.63.0 for browser E2E tests (`src/frontend/playwright.config.ts`, `src/frontend/tests/browser/`)

**Build/Dev:**
- Vite ^5.3.3 with @vitejs/plugin-react ^4.3.1 (`src/frontend/vite.config.ts`). Dev server on :5173 proxies `/api` to `http://localhost:8000`.
- tsc (`npm run build` = `tsc --noEmit && vite build`)
- ruff >=0.4 (line-length 100, rules E,F,I,B,UP,W, target py311) and mypy >=1.10 (`ignore_missing_imports`), configured in `src/backend/pyproject.toml`
- setuptools >=68 as the build backend for both Python packages

## Key Dependencies

**Critical:**
- `openslide-python` >=1.3.1. All WSI reading: Deep Zoom tiles (`src/backend/app/services/tile_service.py`, `slide_manager.py`) and patch reads (`src/ai/wsi_ai/imaging/patch_extraction.py`)
- `torch` / `torchvision`. Frozen ResNet-50 truncated encoder (1024-d features) and ABMIL
- `h5py` >=3.10. Feature caches in `src/ai/wsi_ai/features/feature_store.py`
- `opencv-python-headless` >=4.8 and `scikit-image` >=0.22. Tissue detection in `src/ai/wsi_ai/imaging/tissue_detection.py`
- `numpy` >=1.26 and `Pillow` >=10.0. Array and image handling, JPEG tile encoding
- `PyYAML` >=6.0. Task and training configs (`src/ai/wsi_ai/tasks/task_config.py`)

**Infrastructure:**
- `sqlite3` (standard library). Job store in WAL mode at `data/jobs/jobs.sqlite3` (`src/ai/wsi_ai/workers/job_store.py`)
- `subprocess.Popen`. The backend dispatcher starts worker processes (`python -m wsi_ai.workers.analysis_worker`) from `src/backend/app/services/job_service.py`.

**Package layout:**
- `wsi-ai` 0.2.0 (`src/ai/pyproject.toml`) is the torch-free core (core deps include `httpx` and, since 11-03, `pydantic>=2.6,<3`), with `[ml]`, `[dev]` and `[rag-build]` (beautifulsoup4, lxml>=6.1.3, pypdf; Phase 11 normalisers) extras
- `wsi-backend` 0.3.0 (`src/backend/pyproject.toml`) depends on `wsi-ai[ml]>=0.2.0`
- `wsi-frontend` 0.1.0 (`src/frontend/package.json`)

**Not present (new milestone would add):** there is no LLM SDK, vector DB, embedding library, graph DB, scikit-learn, experiment tracker (wandb/mlflow), or pathology foundation model (UNI/CONCH/timm/huggingface_hub). Metrics are hand-written in `src/ai/wsi_ai/evaluation/metrics.py`. Add new ML dependencies as optional extras in `src/ai/pyproject.toml` (for example a new `[rag]` or `[fm]` extra next to `[ml]`), so the API process stays light.

## Configuration

**Environment:**
- Configuration comes from pydantic-settings `Settings` in `src/backend/app/core/config.py`, with the `WSI_` prefix and an optional `src/backend/.env`
- Templates: `.env.example` (root) and `src/backend/.env.example`. These files exist; this document does not quote them.
- Key variables: `WSI_DATA_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR`, `WSI_ENCODER_WEIGHTS_DIR`, `WSI_JOBS_DIR`, `WSI_AI_DEVICE`, `WSI_AI_PRECISION`, `WSI_AI_BATCH_SIZE`, `WSI_AI_NUM_WORKERS`, `WSI_AI_MAX_CONCURRENT_JOBS`, `WSI_AI_WORKER_ENABLED`, `WSI_ALLOW_SYNTHETIC_MODELS`, `WSI_TILE_SIZE`, `WSI_OVERLAP`, `WSI_JPEG_QUALITY`, `WSI_MAX_OPEN_SLIDES`, `WSI_OPENSLIDE_CACHE_BYTES`, `WSI_CORS_ORIGINS`
- Relative paths resolve against the process CWD, which is normally `src/backend`
- To add settings for a new feature (such as an LLM endpoint or RAG index directory), add typed fields to `Settings` with `WSI_` names, and document them in `docs/DEV_GUIDE.md` and `.env.example`.

**Build:**
- `src/ai/pyproject.toml`, `src/backend/pyproject.toml` (ruff, mypy and pytest config)
- `src/frontend/package.json`, `src/frontend/tsconfig.json`, `src/frontend/vite.config.ts`, `src/frontend/playwright.config.ts`
- `experiments/configs/*.yaml` for ML runs (`experiments/train_mil.py`, `prepare_features.py`, `register_model.py`)

## Platform Requirements

**Development:**
- Linux or macOS with libopenslide installed, Python 3.11+, Node 18+, and an optional CUDA GPU
- Encoder weights are installed explicitly with `python -m wsi_ai.features.weights download --encoder resnet50_trunc_imagenet --dest data/models/encoders`

**Production:**
- The app runs locally on one machine: uvicorn on :8000 plus Vite build/preview on :4173. There is no container or deployment config.
- All data lives on the local filesystem under `data/` (raw, processed, models, jobs)

---

*Stack analysis: 2026-09-28*
