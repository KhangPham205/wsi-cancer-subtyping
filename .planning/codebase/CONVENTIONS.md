# Coding Conventions

**Analysis Date:** 2026-09-28

Three codebases, one repo:
- `src/ai/wsi_ai/`: reusable Python package (imaging, features, MIL models, training, inference, workers). This is where PyTorch lives.
- `src/backend/app/`: FastAPI orchestration. It never imports torch.
- `src/frontend/src/`: React 18 + TypeScript + OpenSeadragon.
- `experiments/`: CLI scripts that train and register models, built on `wsi_ai`.

## Naming Patterns

**Files:**
- Python: `snake_case.py`, one concept per module, e.g. `src/ai/wsi_ai/models/abmil.py`, `src/ai/wsi_ai/features/feature_store.py`, `src/backend/app/services/analysis_service.py`.
- Backend services use the `*_service.py` suffix (`tile_service.py`, `tissue_service.py`, `patch_service.py`, `job_service.py`). The exceptions are `slide_manager.py` and `slide_registry.py`.
- Backend routes: each resource gets one noun file in `src/backend/app/api/routes/` (`slides.py`, `tiles.py`, `tissue.py`, `patches.py`, `analysis.py`).
- Schemas: `src/backend/app/schemas/<domain>.py` (`slides.py`, `tissue.py`, `analysis.py`).
- React components: `PascalCase.tsx` inside a kebab-case feature folder, e.g. `src/frontend/src/features/slide-browser/SlideBrowser.tsx`. Hooks go in `useX.ts` (`useSlides.ts`, `useSlideMetadata.ts`).
- Tests: Python uses `test_<topic>.py`. Frontend unit tests sit next to the file they test as `X.test.tsx` / `api.test.ts`. Playwright specs use `*.spec.ts`.

**Functions:**
- Python uses `snake_case` with verb-first names: `compute_slide_id`, `load_patch_manifest`, `write_patch_manifest`, `find_feature_cache`, `list_inference_results`, `encoder_availability`.
- Mark private helpers with a leading underscore (`_json`, `_cuda_available`, `_SCHEMA`).
- TypeScript uses `camelCase`. API functions are verb-first: `fetchAnalysisStatus`, `startFeatureExtraction`, `startPrediction`.

**Variables / constants:**
- Python module constants are `UPPER_SNAKE`: `STATUS_QUEUED`, `JOB_ID_PATTERN`, `DEFAULT_ENCODER_ID`, `MODEL_UNAVAILABLE_MESSAGE`, `ENCODER_SPECS`.
- Opaque ID formats are compiled regex constants next to their owner: `JOB_ID_PATTERN = re.compile(r"^job_[0-9a-f]{16}$")` in `src/ai/wsi_ai/workers/job_store.py`, and `EXTRACTION_ID_PATTERN`, `FEATURE_ID_PATTERN`, `INFERENCE_ID_PATTERN`. IDs are a prefix plus 16 hex characters (`ext_`, `feat_`, `job_`, `inf_`). Follow this format for any new ID, for example fusion-model or RAG document IDs.
- TypeScript constants are `UPPER_SNAKE` at module level (`POLL_MS`, `API_BASE`).

**Types:**
- Python config and data carriers are `@dataclass(frozen=True)` with `__post_init__` validation and `to_dict()` / `from_dict()` classmethods. See `ABMILConfig` in `src/ai/wsi_ai/models/abmil.py`.
- API contracts are Pydantic v2 `BaseModel` classes in `src/backend/app/schemas/`. Enums use `class X(str, Enum)` (`ProcessingStatus`, `PatchDataStatus`). Closed choices use `Literal` aliases (`DeviceChoice`, `PrecisionChoice`). Field regexes are constants such as `MODEL_ID_REGEX`.
- TypeScript API shapes are `interface`s in `src/frontend/src/services/api.ts`. They mirror the Pydantic field names exactly in snake_case (`slide_id`, `progress_done`). Do not camelCase wire fields.

## Code Style

**Formatting:**
- Python: ruff settings in `src/backend/pyproject.toml` are `line-length = 100` and `target-version = "py311"`. E501 is ignored, so some lines exceed 100 characters (see the route signatures in `src/backend/app/api/routes/analysis.py`). Aim for 100 anyway.
- Every Python module starts with `from __future__ import annotations`.
- Use modern typing: `list[str]`, `dict[str, Any]`, `X | None`, `collections.abc.Iterator`.
- TypeScript: no Prettier config. The observed style is double quotes, semicolons, 2-space indent and trailing commas.

**Linting / type checking:**
- `ruff` with `select = ["E", "F", "I", "B", "UP", "W"]` (pyflakes, isort, bugbear, pyupgrade). `mypy` runs with `ignore_missing_imports = true` and `warn_unused_ignores = true`. Both are dev dependencies in `src/backend/pyproject.toml`. `src/ai/pyproject.toml` has no lint config, so apply the same rules there.
- TypeScript runs with `strict`, `noUnusedLocals`, `noUnusedParameters` and `noFallthroughCasesInSwitch` (`src/frontend/tsconfig.json`). `npm run build` runs `tsc --noEmit` first, so type errors fail the build.

## Import Organization

**Order (isort via ruff "I"):**
1. `from __future__ import annotations`
2. Standard library (`json`, `re`, `sqlite3`, `pathlib.Path`, `typing`)
3. Third-party (`fastapi`, `pydantic`, `numpy`, `torch`)
4. First-party: `wsi_ai.*` before `app.*` (see `src/backend/app/services/analysis_service.py`)

When a `wsi_ai` exception name collides with a backend one, alias it: `from wsi_ai.features.encoder_specs import UnknownEncoderError as AiUnknownEncoderError`.

**Path Aliases:** None. The backend uses absolute package imports (`app.services...`). The frontend uses relative imports (`../../services/api`). Use `import type { ... }` for type-only imports.

**Hard boundary:** `src/backend/app/**` must never import `torch` or any `wsi_ai` module that imports torch at module level. Heavy work goes to worker subprocesses (`src/ai/wsi_ai/workers/analysis_worker.py`). Any new ML (a dual-encoder fusion MIL) or LLM/RAG code that needs heavy dependencies follows the same rule: put the dependency in a `wsi_ai` optional extra (like `[ml]`) and run it from a worker, not from the API process.

## Error Handling

**Backend (`src/backend/app/errors.py`):**
- Every domain error subclasses `WsiError` and sets two class attributes: a stable `code` (snake_case) and an HTTP `status_code`:
  ```python
  class ModelUnavailableError(WsiError):
      code = "model_unavailable"
      status_code = 404
  ```
- Status codes: 404 for not found or unavailable, 422 for invalid config or input, 409 for state conflicts (`stale_patch_manifest`, `encoder_unavailable`, `empty_patch_manifest`).
- `register_exception_handlers` returns `{"error": {"code", "detail"}}` (`ErrorResponse` / `ErrorDetail` in `app/schemas/slides.py`). A catch-all handler logs the exception and returns `internal_error` / "An internal error occurred."
- Services translate `wsi_ai` exceptions (`PatchManifestError`, `CheckpointError`, `ModelNotFoundError`) into `WsiError` subclasses. Route handlers stay thin and contain no try/except.
- Never leak absolute filesystem paths or stack traces in responses. Schemas address resources only by opaque ID (see the docstring of `app/schemas/analysis.py`).
- Add new error classes to `app/errors.py`, grouped with their feature, and document new codes in the `docs/DEV_GUIDE.md` troubleshooting table.

**AI package (`src/ai/wsi_ai/`):**
- Define narrow exceptions next to the code that raises them, usually subclassing a builtin: `class EmptyBagError(ValueError)` in `models/abmil.py`.
- Validate inputs early and raise `ValueError` with a message that names the field (`"ABMIL requires num_classes >= 2."`).
- Workers record failures in the `JobStore` with an `error_code` (e.g. `cuda_out_of_memory`, `device_unavailable`, `interrupted`). They do not raise to the caller.
- Report device fallbacks explicitly. An explicit `cuda` request never silently falls back to CPU (`runtime/device.py`).

**Frontend:**
- `jsonOrThrow<T>()` in `src/frontend/src/services/api.ts` converts a non-OK response into `ApiError(message, code, status)` using the backend's `error.code` / `error.detail`. Every new API call goes through it.
- Components hold separate `loadError` / `actionError` state and render explicit unavailable states. They never show placeholder or example results.

## Logging

**Framework:** stdlib `logging`, one logger per module: `logger = logging.getLogger(__name__)`.

**Patterns:**
- Use %-style lazy args: `logger.info("Launched worker pid=%d for %s job %s.", proc.pid, job.job_type, job.job_id)` (`app/services/job_service.py`).
- Use `logger.exception` only in catch-all handlers and the dispatcher loop. Use `warning` for recoverable problems (cannot stat a file, interrupted jobs recovered).
- Worker output goes to per-job log files at `data/jobs/logs/<job_id>.log`.
- The frontend has no logging framework. Avoid `console.log` in shipped code.

## Comments

**When to comment:**
- Every Python module has a docstring that states its purpose, scope limits and honesty caveats (e.g. "This is ABMIL only — not CLAM", "never imports PyTorch", "SYNTHETIC ... says nothing about cancer-classification performance"). Keep this style, especially for new models: cite the paper and state what is and is not implemented.
- Separate sections with ruler comments: `# ----------------------------------------------------------------- Handlers` or `# ------------------- ABMIL`.
- Put inline comments on the reasons behind non-obvious decisions (e.g. isolating `processed_dir` in the test settings).

**Docstrings / TSDoc:**
- Python docstrings are short and descriptive. There is no enforced Google or NumPy style.
- React components get a `/** ... */` block describing the behaviour contract (see `AnalysisPanel`). Props interface fields get `/** */` comments where the meaning is non-obvious.

## Function Design

**Size:** Keep route handlers to one to five lines that delegate to a service. Put orchestration in services and algorithms in `wsi_ai`.

**Parameters:** Services get their dependencies through FastAPI `Depends(get_x_service)`, with accessors in `src/backend/app/api/deps.py` that read `request.app.state.<name>`. Construct app-scoped services in `create_app(settings)` in `src/backend/app/main.py`.

**Return values:**
- Routes declare `response_model=`. POST endpoints that enqueue work return 202 Accepted with a job reference. If the result already exists (dedup via content-addressed IDs), they return 200 (`extract_features` in `routes/analysis.py`).
- `wsi_ai` functions return dataclasses or typed dicts, never raw tuples for multi-field results.

## Module Design

**Exports:** Import from concrete submodules (`wsi_ai.features.encoder_specs`, `wsi_ai.models.checkpoint`). The package `__init__.py` files are thin, so do not rely on re-exports.

**Barrel Files:** Not used in the frontend. Import components from their file directly.

**Where new milestone code goes:**
- New MIL architecture (dual-encoder fusion): `src/ai/wsi_ai/models/<name>.py` with a frozen `*Config` dataclass and a checkpoint contract compatible with `models/checkpoint.py` and `models/model_registry.py`.
- New encoder: add its entry to `src/ai/wsi_ai/features/encoder_specs.py` (`ENCODER_SPECS`) and its weights handling to `features/weights.py`. The loader never downloads implicitly.
- Dataset or labels (TCGA-NSCLC): `src/ai/wsi_ai/tasks/`, with task YAML in `experiments/configs/`.
- LLM/RAG: a new `wsi_ai` subpackage (e.g. `src/ai/wsi_ai/rag/`) behind its own optional extra. Expose it through a new backend service (`app/services/<x>_service.py`), schema file, route file, `deps.py` accessor and `WsiError` codes.
- Frontend panel: `src/frontend/src/features/<kebab-name>/<Pascal>Panel.tsx` plus a co-located test. Add API types and calls to `src/frontend/src/services/api.ts`.
- UI test hooks: `data-testid="<feature>-<thing>"` (e.g. `analysis-model-unavailable`).

---

*Convention analysis: 2026-09-28*
