# Codebase Structure

**Analysis Date:** 2026-09-28

## Directory Layout

```
wsi-cancer-subtyping/
├── AGENTS.md, CLAUDE.md, README.md   # AI-session entry points / overview
├── .env.example                       # Root env template (existence only)
├── docs/                              # PLAN, TODO, ARCHITECTURE, DECISIONS, DEV_GUIDE, phase reports
├── experiments/                       # Offline CLIs: prepare_features, train_mil, register_model
│   ├── configs/                       # YAML task + training configs
│   ├── benchmarks/                    # Perf benchmarks
│   └── tests/                         # pytest for experiment scripts
├── src/
│   ├── ai/                            # Python package `wsi_ai` (pyproject, extras [ml,dev])
│   │   ├── wsi_ai/
│   │   │   ├── imaging/               # tissue detection, patch sampling/extraction, manifests, coords
│   │   │   ├── features/              # encoder specs/loader, weights CLI, patch dataset, extractor, feature store
│   │   │   ├── models/                # ABMIL, checkpoint contract, model registry
│   │   │   ├── tasks/                 # task config, labels CSV, patient-grouped splits
│   │   │   ├── training/              # bag dataset, trainer
│   │   │   ├── evaluation/            # metrics
│   │   │   ├── inference/             # pipeline, predictor, results store
│   │   │   ├── workers/               # analysis_worker (subprocess CLI), job_store (SQLite)
│   │   │   ├── runtime/               # device/precision selection
│   │   │   └── slide_identity.py      # slide_id computation
│   │   └── tests/                     # test_<module>.py, conftest.py
│   ├── backend/                       # FastAPI app (pyproject)
│   │   ├── app/
│   │   │   ├── main.py                # create_app + lifespan wiring
│   │   │   ├── errors.py              # WsiError hierarchy + handlers
│   │   │   ├── core/config.py         # Settings (WSI_ env)
│   │   │   ├── api/deps.py            # app.state accessors
│   │   │   ├── api/routes/            # slides, tiles, tissue, patches, analysis
│   │   │   ├── schemas/               # slides, tissue, analysis Pydantic models
│   │   │   └── services/              # one class per service
│   │   ├── scripts/                   # make_synthetic_wsi.py, perf_check.py
│   │   └── tests/                     # API/service tests, fake_worker.py, real-SVS integration
│   └── frontend/                      # React + Vite
│       ├── src/
│       │   ├── App.tsx, main.tsx
│       │   ├── features/<kebab-name>/ # Component.tsx + useHook.ts + Component.test.tsx
│       │   ├── components/            # shared presentational (StatusBar.tsx)
│       │   ├── services/api.ts        # typed REST client + api.test.ts
│       │   ├── styles/global.css
│       │   └── test/setup.ts          # vitest setup
│       ├── tests/browser/             # Playwright specs
│       ├── public/osd-images/         # OpenSeadragon button assets (copied by script)
│       └── scripts/copy-osd-images.js
├── .planning/                         # GSD planning (phases/, research/PAPER.md, codebase/)
└── data/                              # git-ignored runtime data (raw, processed, models, jobs)
```

## Directory Purposes

**`src/ai/wsi_ai/`:**
- Purpose: all algorithms and ML; the single source of truth.
- Key files: `features/encoder_specs.py`, `features/feature_store.py`, `models/abmil.py`, `models/checkpoint.py`, `models/model_registry.py`, `inference/pipeline.py`, `workers/analysis_worker.py`, `imaging/patch_manifest.py`.

**`src/backend/app/services/`:**
- Purpose: orchestration classes instantiated in `main.py` lifespan.
- Key files: `analysis_service.py`, `job_service.py`, `patch_service.py`, `slide_manager.py`.

**`src/backend/app/api/routes/`:**
- Purpose: thin routers, `router = APIRouter(...)`, mounted under `/api`.

**`src/frontend/src/features/`:**
- Purpose: one folder per UI panel/feature, rendered from `App.tsx` (`app__right` column holds `ProcessingPanel`, `AnalysisPanel`).

**`experiments/`:**
- Purpose: reproducible offline pipelines; output run dirs, promote via `register_model.py`.

**`data/` (git-ignored):**
- `raw/` slides; `processed/<slide_id>/<extraction_id>/` (manifest.json + patches.h5), `processed/<slide_id>/features/`, `processed/<slide_id>/inference/<inference_id>/`; `models/encoders/`, `models/checkpoints/`; `jobs/jobs.sqlite3`, `jobs/logs/`.

## Key File Locations

**Entry Points:**
- `src/backend/app/main.py`: FastAPI app.
- `src/ai/wsi_ai/workers/analysis_worker.py`: worker CLI (`python -m`).
- `src/frontend/src/main.tsx`: SPA bootstrap.
- `experiments/train_mil.py`, `experiments/prepare_features.py`, `experiments/register_model.py`.

**Configuration:**
- `src/backend/app/core/config.py`: all runtime settings/paths.
- `src/backend/.env.example`, `.env.example`: env templates.
- `src/ai/pyproject.toml`, `src/backend/pyproject.toml`: packages, extras, pytest config.
- `src/frontend/vite.config.ts`, `tsconfig.json`, `playwright.config.ts`.
- `experiments/configs/train_abmil.yaml`, `task_template.yaml`.

**Core Logic:**
- `src/ai/wsi_ai/` (see above).

**Testing:**
- `src/ai/tests/`, `src/backend/tests/`, `experiments/tests/`, `src/frontend/src/**/*.test.ts(x)`, `src/frontend/tests/browser/`.

## Naming Conventions

**Files:**
- Python: `snake_case.py`; services `<noun>_service.py`; tests `test_<topic>.py`.
- React components: `PascalCase.tsx` (`AnalysisPanel.tsx`); hooks `useCamelCase.ts`; tests `<Name>.test.tsx`.

**Directories:**
- Python subpackages: lowercase single word (`features`, `inference`).
- Frontend feature dirs: kebab-case (`slide-browser`, `wsi-viewer`).

**IDs / symbols:**
- IDs suffix `_id`; job type constants `JOB_<NAME>`; errors `<Thing>Error`; Pydantic schemas `<Thing>Request` / `<Thing>Response` / `<Thing>Info`.

## Where to Add New Code

**New encoder (e.g. pathology foundation model for dual-encoder fusion):**
- Spec: add entry to `ENCODER_SPECS` in `src/ai/wsi_ai/features/encoder_specs.py`
- Builder/loader: `src/ai/wsi_ai/features/encoder.py`; weights install: `src/ai/wsi_ai/features/weights.py`
- Tests: `src/ai/tests/test_encoder_and_dataset.py` or new `test_<encoder>.py`

**New MIL model (AGDPF-style fusion MIL):**
- Model: `src/ai/wsi_ai/models/<name>.py` (e.g. `fusion_mil.py`) alongside `abmil.py`
- Contract: extend `src/ai/wsi_ai/models/checkpoint.py` (multi-feature compatibility, architecture field) and `model_registry.py` load dispatch
- Bag dataset for multiple feature caches: `src/ai/wsi_ai/training/bag_dataset.py`; trainer `training/trainer.py`
- Predictor: `src/ai/wsi_ai/inference/predictor.py` / `pipeline.py`
- Experiment config: `experiments/configs/train_<model>.yaml`; driver `experiments/train_mil.py`
- Tests: `src/ai/tests/test_<model>.py`

**New dataset (TCGA-NSCLC):**
- Task/label logic: `src/ai/wsi_ai/tasks/` (e.g. `tasks/datasets/tcga.py` or extend `labels.py`)
- Config: `experiments/configs/tcga_nsclc_task.yaml`
- Data itself: `data/raw/` (never committed); manifest CSVs outside git

**New worker job type:**
- Constant + `run_<name>_job(spec, progress)` + `run_job` branch: `src/ai/wsi_ai/workers/analysis_worker.py` (or a sibling `workers/<name>_worker.py` reusing `JobStore`)
- Submit from backend service via `JobService.submit(...)`
- Tests: `src/ai/tests/test_worker.py`, backend `src/backend/tests/fake_worker.py` pattern

**New backend feature (e.g. LLM/RAG ClinicGraphRAG):**
- Domain logic (retrieval, graph, prompt building): new subpackage `src/ai/wsi_ai/<name>/` (e.g. `wsi_ai/rag/`) — or separate package under `src/` if dependencies are heavy
- Service: `src/backend/app/services/<name>_service.py`, instantiate in `main.py` lifespan, accessor in `app/api/deps.py`
- Routes: `src/backend/app/api/routes/<name>.py`, include in `main.py` with `prefix="/api"`
- Schemas: `src/backend/app/schemas/<name>.py`
- Errors: new `WsiError` subclasses in `src/backend/app/errors.py`
- Settings (API keys by env var name, model ids, index dirs): `src/backend/app/core/config.py`
- Long-running indexing/generation: job type in worker, not in route
- Tests: `src/backend/tests/test_<name>_api.py`

**New UI panel:**
- `src/frontend/src/features/<kebab-name>/<Name>Panel.tsx` + `use<Name>.ts` + `<Name>Panel.test.tsx`
- API types/functions: `src/frontend/src/services/api.ts`
- Mount in `src/frontend/src/App.tsx` (`app__right` column); styles in `src/frontend/src/styles/global.css`

**Utilities:**
- Python shared helpers: nearest `wsi_ai` subpackage (`runtime/` for device, `imaging/` for coords); frontend shared components: `src/frontend/src/components/`.

## Special Directories

**`data/`:**
- Purpose: slides, processed artifacts, models, job DB
- Generated: Yes · Committed: No

**`.planning/`:**
- Purpose: GSD plans, research (`research/PAPER.md`), codebase maps
- Generated: Yes (by tooling) · Committed: per orchestrator

**`src/frontend/public/osd-images/`:**
- Purpose: OpenSeadragon UI images
- Generated: Yes (`scripts/copy-osd-images.js`) · Committed: Yes

**`src/backend/.venv/`, `node_modules/`, `.ruff_cache/`, `perf_results/`:**
- Generated: Yes · Committed: No

---

*Structure analysis: 2026-09-28*
