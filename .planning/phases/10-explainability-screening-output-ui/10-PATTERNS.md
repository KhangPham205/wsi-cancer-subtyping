# Phase 10: Explainability & screening output UI - Pattern Map

**Mapped:** 2026-10-17
**Files analyzed:** ~95 new/modified (grouped by plan)
**Analogs found:** 31 groups matched / 33 groups (2 with no analog)

Paths are relative to the repo root. Line numbers are from the current tree.

## File Classification

### 10-01 (backend + library)

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `src/ai/wsi_ai/visualization/{__init__,colormaps,heatmap}.py` | utility (torch-free lib) | transform | `src/ai/wsi_ai/evaluation/stats.py` (frozen dataclasses, `to_dict`, numpy only); import-guard from `src/ai/tests/test_datasets_torch_free.py` | role-match |
| `src/ai/wsi_ai/inference/synthetic_fixture.py` | utility (fixture writer) | file-I/O | `src/backend/tests/test_analysis_api.py::write_synthetic_checkpoint` (67-165) + `_write_result` (`pipeline.py:210-237`) | role-match |
| `src/ai/wsi_ai/generation/{__init__,safety_texts}.py`, `texts/safety_texts.v0.yaml` | utility (versioned YAML loader) | transform | none for YAML-text loader; privacy/NFC style from `src/ai/wsi_ai/privacy.py` | no analog |
| `src/ai/tests/test_visualization_heatmap.py`, `test_synthetic_fixture.py`, `test_safety_texts_v0.py` | test | transform | `src/ai/tests/test_datasets_torch_free.py` (subprocess import test), `test_stats.py` | role-match |
| `src/backend/app/services/explainability_service.py` | service | request-response (file I/O, image) | `src/backend/app/services/tissue_service.py` (lease+lock thumbnail, 70-110) | role-match |
| `src/backend/app/services/screening_service.py` | service | request-response (JSON projection) | `src/backend/app/services/analysis_service.py` (`submit_prediction` model lookup 272-277, `get_inference` 378-397) | role-match |
| `src/backend/app/services/render_cache.py` (`ByteLRU`) | service/utility | cache | `TissueService._cache` / `_slide_cache` in `tissue_service.py` | partial |
| `src/backend/app/schemas/{explainability,assistant}.py` | model (pydantic) | request-response | `src/backend/app/schemas/tissue.py` | exact |
| `src/backend/app/api/routes/{explainability,screening,assistant}.py` | route | request-response | `src/backend/app/api/routes/tissue.py` (binary `Response` + headers), `analysis.py` (service Depends) | exact |
| `src/backend/app/{errors.py,main.py,api/deps.py,core/config.py}` (modify) | config/wiring | - | themselves (patterns below) | exact |
| `src/backend/app/services/analysis_service.py` (add `require_fresh_inference`, `FreshInference`) | service | request-response | `get_inference` + `_slide_dirs` (378-402) | exact |
| `src/backend/scripts/seed_e2e_fixture.py` | script | file-I/O | `src/backend/scripts/make_synthetic_wsi.py` | role-match |
| `src/backend/tests/test_{explainability,screening,safety_texts,about_data}_api.py` | test | request-response | `src/backend/tests/test_analysis_api.py` + `tests/conftest.py` | exact |
| `src/backend/tests/test_analysis_api.py` (import guard) | test | subprocess | itself `test_api_process_does_not_import_torch` (454-483) | exact |
| `src/ai/pyproject.toml` (package-data) | config | - | existing file | exact |

### 10-02 (frontend)

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` (+test) | component | event-driven canvas | itself (60-110, 295-404) | exact |
| `.../wsi-viewer/heatmapLayer.ts` (+test) | utility (pure) | transform | none in frontend; only `modelConfidence` pure helper in `services/api.ts` | no analog |
| `src/frontend/src/components/Tabs.tsx` (+test) | component | event-driven | `src/frontend/src/components/StatusBar.tsx` (shape only) | partial |
| `src/frontend/src/features/screening/*.tsx`, `use*.ts`, `screeningState.ts` | component/hook | request-response | `features/analysis/AnalysisPanel.tsx` + `features/slide-metadata/useSlideMetadata.ts` | role-match |
| `src/frontend/src/i18n/*` | provider/utility | transform | none | no analog |
| `src/frontend/src/services/api.ts` (+test) | service | request-response | itself (`jsonOrThrow`, `fetchAnalysisStatus`) | exact |
| `src/frontend/src/App.tsx`, `AnalysisPanel.tsx` (modify) | component | - | themselves | exact |
| `*.test.tsx` for screening components | test | - | `features/analysis/AnalysisPanel.test.tsx` | exact |
| `src/frontend/src/styles/screening.css`, `global.css` | config | - | `global.css:132-138` | exact |
| `tests/browser/viewer.spec.ts` (modify) | test | e2e | itself (60-72) | exact |

### 10-03

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `src/ai/wsi_ai/evaluation/attention_checks.py`, `inference/attention_probes.py` | utility | batch/transform | `src/ai/wsi_ai/evaluation/stats.py`, `evaluation/bias.py` | role-match |
| `experiments/attention_checks.py` (+ `experiments/tests/test_attention_checks_cli.py`) | CLI | batch | `experiments/analyze_cv.py` | exact |
| `experiments/benchmarks/heatmap_overhead.py` | CLI/benchmark | batch | existing `experiments/benchmarks/*` (not read; planner to open the closest one) | role-match |
| `src/frontend/tests/browser/{screening,screening-clean,heatmap-perf}.spec.ts`, `playwright.config.ts`, `global.setup.ts` | test | e2e | `tests/browser/viewer.spec.ts`, `playwright.config.ts` | exact |
| `src/backend/tests/test_phase10_real_heatmap.py` | test | real-data | `src/backend/tests/test_phase7_real_tcga.py` | exact |
| i18n migration in existing components | modify | - | n/a | n/a |

## Pattern Assignments

### `src/backend/app/errors.py` (add 5 error classes)
**Analog:** same file, lines 17-31 and 125-135
```python
class WsiError(Exception):
    code: str = "wsi_error"
    status_code: int = 500
    def __init__(self, detail: str) -> None:
        super().__init__(detail); self.detail = detail

class StalePatchManifestError(WsiError):   # model for StaleInferenceError (409)
    code = "stale_patch_manifest"
    status_code = 409
class InferenceNotFoundError(WsiError):    # reused for D-08 steps 1,3,7
    code = "inference_not_found"
    status_code = 404
```
Add `StaleInferenceError`, `HeatmapUnavailableError`, `InvalidHeatmapParamsError`, `ModelCardNotFoundError`, `InvalidModelCardError` the same way. Handlers (`wsi_error_handler`) emit `{"error": {"code","detail"}}`; no handler change needed. `ModelUnavailableError` (404 `model_unavailable`) already exists.

### `src/backend/app/api/deps.py`, `main.py`, `core/config.py` (10-01 only)
**deps.py:1-41** pattern: one accessor per service, `request.app.state.<name>`.
```python
def get_analysis_service(request: Request) -> AnalysisService:
    return request.app.state.analysis_service
```
**main.py** wiring: lifespan builds services and assigns `app.state.*` (lines ~55-72); `app.analysis_service = AnalysisService(settings, registry, job_service)`; routers at the end:
```python
app.include_router(analysis.router, prefix="/api")
register_exception_handlers(app)
```
Add `explainability`, `screening`, `assistant` routers here. Note `allow_methods` already includes GET/HEAD, so no CORS change. Build `app.state.safety_texts` in lifespan (shared with `ScreeningService`; startup failure must raise).
**config.py** AI block (`allow_synthetic_models: bool = False` at ~line 64): add `explain_cache_bytes: int = 67_108_864` in the same block with a comment. `.env.example` is edited by the user, not the executor.

### `src/backend/app/api/routes/{explainability,screening,assistant}.py`
**Analog:** `routes/tissue.py` (binary responses) and `routes/analysis.py:1-40` (service via Depends, `router = APIRouter(tags=[...])`).
```python
from fastapi import APIRouter, Depends, Response
from app.api.deps import get_analysis_service
router = APIRouter(tags=["analysis"])

@router.get("/slides/{slide_id}/tissue-mask/{mask_id}/overlay")
def get_tissue_overlay(...) -> Response:
    return Response(content=cached.overlay_png, media_type="image/png",
        headers={"Cache-Control": "public, max-age=300, must-revalidate", ...})
```
Routes are sync `def` (FastAPI threadpool), prefix `/api` is added in `main.py`. For D-12 use the same `Response(content=..., media_type=..., headers={...})` and add ETag/304 handling after `require_fresh_inference`. Use `Query(..., pattern=...)`/`Literal` for param validation so FastAPI's default 422 body stays (D-09).

### `src/backend/app/services/analysis_service.py::require_fresh_inference`
**Analog:** `get_inference`, lines 378-402
```python
if not INFERENCE_ID_PATTERN.match(inference_id):
    raise InferenceNotFoundError(f"Invalid inference id '{inference_id}'.")
job = self.jobs.latest(inference_id)
slide_ids = [job.slide_id] if job is not None else self._slide_dirs()
for sid in slide_ids:
    result = load_inference_result(self.processed_dir, sid, inference_id)
```
Also reuse `self.registry.resolve(slide_id)` and `registry.file_version(abs_path)` (staleness idiom from `tissue_service.py:80-84`, `str(cached.slide_version) == str(current_version)`). Follow D-08 step order exactly. `EXTRACTION_ID_PATTERN` is in `wsi_ai/imaging/patch_manifest.py:54`; `INFERENCE_ID_PATTERN`/`load_inference_result`/`inference_dir` in `wsi_ai/inference/results.py:23-95`.

### `src/backend/app/services/explainability_service.py` (thumbnail + patch image)
**Analog:** `tissue_service.py:86-93` lease + lock pattern
```python
with manager.lease(slide_id) as entry:
    with entry.lock:
        osr = entry.osr
        level0_w, level0_h = osr.dimensions
        thumb = read_thumbnail(osr, config.thumbnail_max_dimension)
        current_version = manager.registry.file_version(entry.record.abs_path)
```
`read_thumbnail` is in `wsi_ai/imaging/tissue_detection.py`. For patches use `load_patch_manifest(dir)` (`patch_manifest.py:354`), `manifest.patch_record(i)` (`:321`), `manifest.read_config()` (`:303`) and `read_patch(...)` (`patch_extraction.py:435`; check its exact signature before coding). Slide-version cache invalidation: key by `str(registry.file_version(...))` as `tissue_service` does.

### `src/backend/app/services/screening_service.py`
**Analog:** `analysis_service.submit_prediction` (model lookup, lines ~272-277)
```python
try:
    contract = self.model_registry.load_contract(req.model_id)
except ModelNotFoundError as exc:
    raise ModelUnavailableError(str(exc)) from exc
except CheckpointError as exc:
    raise ModelUnavailableError(f"Model '{req.model_id}' has an invalid checkpoint: {exc}") from exc
```
D-20 requires returning `MODEL_UNAVAILABLE_MESSAGE` and never the exception text, so deviate on the message only. The existing `test_models_card_read_is_cached_by_mtime` (test_analysis_api.py:422-450) shows how `/api/models` already reads the card with an mtime cache; check how `analysis_service` calls `load_model_card` and do not duplicate it. Symbols consumed from Phase 7 (already present): `wsi_ai.models.model_card.{validate_model_card, HELD_OUT_NOT_EVALUATED, MODEL_CARD_FILE, load_model_card}` (`model_card.py:41-45,434,527`), `wsi_ai.inference.results.{model_confidence, format_confidence_percent}` (`results.py:31,45`), and `wsi_ai.privacy.scan_public_payload` (`privacy.py:240`). `load_model_card` returns None for both missing and invalid, so `_read_card` must read `model_dir / MODEL_CARD_FILE` itself (D-20). Confidence:
```python
value, calibrated = model_confidence(result)   # results.py:31, the only calibration test
```
About-data constants: `TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` at `wsi_ai/datasets/tcga_nsclc.py:34,39`.

### `src/backend/app/schemas/{explainability,assistant}.py`
**Analog:** `schemas/tissue.py:1-40`
```python
from __future__ import annotations
from pydantic import BaseModel, Field
class TissueDetectionParams(BaseModel):
    thumbnail_max_dimension: int = Field(default=1024, ge=64, le=8192)
```
For `ModelCardView` and `SafetyTextsResponse` use `model_config = ConfigDict(extra="forbid")` on responses (test `test_response_schema_forbids_extra`); the card projection ignores unknown input keys by building from explicit `.get()` reads.

### `src/ai/wsi_ai/visualization/*` (torch-free library)
**Analog:** `src/ai/wsi_ai/evaluation/stats.py:1-40` conventions: module docstring stating import rule, `from __future__ import annotations`, numpy at top, frozen dataclasses with `to_dict()`, input check helpers raising `ValueError`/`TypeError`.
**Torch-free test analog:** `src/ai/tests/test_datasets_torch_free.py:21-50`
```python
HEAVY = ("torch", "timm", "qdrant_client", "transformers", "weasyprint")
def _env(): ...                      # PYTHONPATH=AI_ROOT, strips WSI_*
def _run(code): return subprocess.run([sys.executable, "-c", code], env=_env(), capture_output=True, text=True, timeout=120)
```
Copy this for `test_visualization_import_is_torch_free` and `test_import_is_torch_free` (safety texts).
**attention.h5 layout to read** (single reader, `inference/pipeline.py:204-212`): datasets `attention, patch_index, x_level0, y_level0, width_level0, height_level0`; attrs `inference_id`, `note`. Do not touch the writer (D-02).

### `src/ai/wsi_ai/inference/synthetic_fixture.py`
**Analog:** `write_synthetic_checkpoint` (`test_analysis_api.py:67-165`) and `write_trained_model_dir` (`:215-270`, creates a Phase-7-shaped model dir with `model_card.json`). Note these import torch (acceptable for the fixture writer, not for the API read path). `_write_result` (`pipeline.py:210-`) uses atomic temp-dir then rename; copy for atomicity. `_card_task()`/`_CARD_CV`/`_CARD_CALIBRATION` (`:171-212`) are reusable shapes for a valid card.

### `src/backend/tests/test_*_api.py`
**Analog:** `test_analysis_api.py` helpers `ai_settings`, `make_client`, `save_extraction` (lines 33-66) and conftest `data_dir`/`wsi_path`/`make_pyramidal_tiff` (`tests/conftest.py:30-123`). Staleness trigger idiom: `os.utime(wsi_path, ns=(1, 1))` (`test_analysis_api.py` ~line 111). Hidden-synthetic idiom: `test_synthetic_checkpoints_hidden_from_real_api` (167-176).

### `src/backend/tests/test_analysis_api.py` import guard (extend)
**Analog:** lines 454-483, a subprocess running a script string, then assertions on `sys.modules`:
```python
for url in ["/api/encoders", "/api/models", f"/api/slides/{{sid}}/analysis-status"]:
    assert c.get(url).status_code == 200, url
assert "torch" not in sys.modules, "torch was imported by the API process"
assert "qdrant_client" not in sys.modules, ...
proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1], timeout=120)
```
The list already asserts torch/torchvision/timm/safetensors.torch/qdrant_client/weasyprint; add `transformers` and the new GETs.

### `src/frontend/src/features/wsi-viewer/WSIViewer.tsx`
**Analog:** itself. Current defects to fix (D-25..D-29):
- init-effect closure captures first-render `redrawOverlay` (lines 92-103: `viewer.addHandler("zoom"/"pan", onViewportChange)` calls `redrawOverlay()` inside rAF). Replace with a `drawRef.current = draw` assigned each render.
- Canvas resized every frame (`redrawOverlay` lines ~310-311: `canvas.width = containerRect.width`).
- `viewer.viewport.pixelFromPoint(vp1)` lacks `current=true`; `MAX_RENDER = 2000` silent cap; `viewer.clearOverlays()` at ~157.
Existing HUD and testid conventions to keep (`wsi-viewer`, `wsi-canvas`, `wsi-overlay`, `wsi-hud`, `coord-readout`, `viewer-error`):
```tsx
<div className="wsi-viewer__hud" data-testid="wsi-hud">
  {status === "ready" && (<> {zoom !== null && <span>zoom {zoom.toFixed(2)}×</span>} ...</>)}
```
Props are optional so existing callers compile; ref pattern `const onZoomRef = useRef(onZoom); onZoomRef.current = onZoom;` is the house style for callbacks.
**Test analog:** `WSIViewer.test.tsx:1-47`: `vi.mock("openseadragon", ...)` returns a `makeViewer` factory with `addHandler`, `viewport`, `world`; extend this single mock (add `addOverlay/removeOverlay/clearOverlays` spies, `getItemAt`, `getBounds`, `getRotation`, `fitBounds`, `getContext` stub), then `const { WSIViewer } = await import("./WSIViewer");` after the mock.

### `src/frontend/src/services/api.ts` (add types and fetchers)
**Analog:** same file, lines 5-60 and 447-465
```ts
const API_BASE = "/api";
async function jsonOrThrow<T>(resp: Response): Promise<T> { ... throw new ApiError(detail, code, resp.status); }
export class ApiError extends Error { constructor(message: string, readonly code: string, readonly status: number) {...} }
export async function fetchAnalysisStatus(slideId: string): Promise<AnalysisStatusResponse> {
  return jsonOrThrow(await fetch(`${API_BASE}/slides/${encodeURIComponent(slideId)}/analysis-status`));
}
```
New fetchers follow this shape; `INFERENCE_ID_RE` guard throws `new ApiError("invalid_id", "invalid_id", 0)` before fetch. `modelConfidence` already exists in api.ts (used by `AnalysisPanel.test.tsx`); do not re-implement calibration logic. `formatPercent` lives only in `i18n/format.ts` (grep gate) and is tested against `src/ai/tests/fixtures/confidence_format_cases.json` (imported by path, not copied).

### `src/frontend/src/features/screening/*` hooks and components
**Analog:** `features/analysis/AnalysisPanel.tsx:60-110` (load effect with `cancelled` flag, reset-on-slide effect, polling with `setInterval`, derived `useMemo` lists)
```tsx
useEffect(() => {
  if (!slideId) return;
  let cancelled = false;
  fetchAnalysisStatus(slideId).then((s) => { if (!cancelled) {...} })
    .catch((e: unknown) => { if (!cancelled) setLoadError(e instanceof Error ? e.message : "..."); });
  return () => { cancelled = true; };
}, [slideId, refreshKey, tick]);
```
Copy this for `useScreening/useModelCard/useAttentionSummary/useAboutData`. `AnalysisPanel` also needs the optional `onSelectionChange` effect keyed per D-34; derived values are at lines 78-102 (`selectedExtraction`, `availableModels`, `selectedModel`). Test analog: `AnalysisPanel.test.tsx:1-25` (fixtures as typed consts, `vi.fn` fetch mocks, `waitFor`).

### `src/frontend/src/App.tsx`
**Analog:** itself. Right column at lines ~79-100 is `<div className="app__right">` containing ProcessingPanel, AnalysisPanel, MetadataPanel. State is lifted in `App` via `useState` (`analysisRefreshKey`, etc.); add `selection` state and Tabs here. `global.css:132-138` defines `.app__right` (340px today, change per D-33). `viewer.spec.ts:65-71` gains a tab click for `analysis-panel` assertions.

### `experiments/attention_checks.py`
**Analog:** `experiments/analyze_cv.py:1-50` conventions: module docstring with usage and exit-code table (0 ok, 2 usage, 3 integrity, 4 test-id leak), `argparse`, atomic deterministic JSON (`json.dumps(indent=2, sort_keys=True)`), CPU-only, privacy scan on outputs, no wall-clock in JSON. Library analog for `attention_checks.py`: `evaluation/stats.py` (cluster bootstrap functions, `(value | None, reason | None)` return convention, SciPy imported inside functions only). Run-manifest writer is `evaluation/run_manifest.py`; paths via `wsi_ai.runtime.paths`; GPU via `GpuLease` (Phase 5; R-25/R-26). The no-test-lock rule (R-49): do not import `evaluation/test_lock.py`.

### Playwright specs and config
**Analog:** `src/frontend/playwright.config.ts` (single project, `globalSetup`, `baseURL` 4173, `workers: 1`) and `tests/browser/viewer.spec.ts`. `global.setup.ts` spawns FastAPI + Vite preview; 10-03 extends it to two backends (clean/seeded projects). Use `page.route` fulfill/fetch-and-patch for fault rows (D-36).

### `src/backend/tests/test_phase10_real_heatmap.py`
**Analog:** `src/backend/tests/test_phase7_real_tcga.py` (real-data test with skip when the artifact is absent, `-rs` reporting).

## Shared Patterns

### Torch-free API process
**Source:** `test_analysis_api.py:454-483`
**Apply to:** every module imported by `app/*` (`wsi_ai.visualization`, `wsi_ai.generation.safety_texts`, `model_card`, `privacy`, `datasets.tcga_nsclc`). Heavy imports (`h5py` is fine, torch/timm/scipy are not) stay inside functions or in worker-only modules.

### Error contract
**Source:** `app/errors.py:17-31,115-135`
**Apply to:** all new services/routes. Raise `WsiError` subclasses; never return exception text or filesystem paths. Payloads pass `wsi_ai.privacy.scan_public_payload` (`privacy.py:240`) in tests.

### Freshness and slide-version staleness
**Source:** `tissue_service.py:80-84`, `analysis_service.py:378-402`
**Apply to:** every inference route (always via `require_fresh_inference` first, then ETag/304).

### Slide handle access
**Source:** `tissue_service.py:86-93` (`manager.lease(slide_id)` then `entry.lock`)
**Apply to:** overview thumbnail and patch image reads.

### Service wiring
**Source:** `deps.py` accessor + `main.py` lifespan `app.state.*` + `include_router(..., prefix="/api")`
**Apply to:** the three new services/routers (10-01 only edits these files).

### Frontend fetch/hook pattern
**Source:** `api.ts` `jsonOrThrow`/`ApiError`; `AnalysisPanel.tsx` cancelled-flag effect
**Apply to:** all new fetchers and hooks.

### Testing conventions
Backend: pytest + `TestClient`, fixtures from `tests/conftest.py`, synthetic checkpoints hidden unless `allow_synthetic_models=True`. AI: pytest in `src/ai/tests`, subprocess import checks. Frontend: vitest + Testing Library, OSD mocked via `vi.mock("openseadragon")`, `await import` after mock.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `src/ai/wsi_ai/generation/safety_texts.py` + YAML | utility | transform | No `generation` package or YAML text catalogue exists (`src/ai/wsi_ai/generation` is absent). Use RESEARCH.md/CONTEXT D-45/D-46; PyYAML is already used by `experiments/analyze_cv.py` (`import yaml`) but confirm it is a declared dependency of `src/ai/pyproject.toml` and the backend (package-data change is listed). |
| `src/frontend/src/i18n/*` | provider/utility | transform | No i18n or context provider exists in the frontend. |
| `heatmapLayer.ts` | utility | transform | No pure geometry module in the frontend; follow D-32 signatures. |
| `Tabs.tsx` | component | event-driven | No ARIA widget exists; follow D-33 and WAI-ARIA tabs. |

## Metadata

**Analog search scope:** `src/backend/app`, `src/backend/tests`, `src/ai/wsi_ai`, `src/ai/tests`, `src/frontend/src`, `src/frontend/tests`, `experiments/`
**Files scanned:** ~40 read or grepped (not exhaustive; `experiments/benchmarks/*` and `test_phase7_real_tcga.py` were not opened)
**Pattern extraction date:** 2026-10-17
**Caveat:** 10-RESEARCH.md and 10-UI-SPEC.md were not read in full; the file list comes from CONTEXT `<plan_breakdown>`, which is explicit. The planner should check RESEARCH's drift register for line-number drift in `WSIViewer.tsx` and `analysis_service.py` before citing lines.
