# Testing Patterns

**Analysis Date:** 2026-09-28

## Test Framework

**Runner:**
- Python: pytest >= 8.0, configured in `[tool.pytest.ini_options]` in `src/ai/pyproject.toml` and `src/backend/pyproject.toml` (`testpaths = ["tests"]`, `addopts = "-ra -q"`; since 11-03 `src/ai` uses `addopts = "-ra -q -m 'not ollama'"` and registers the `ollama` marker, so live-Ollama tests run only with `-m ollama`). The backend also sets `asyncio_mode = "auto"` (pytest-asyncio) and ignores DeprecationWarning.
- Frontend unit tests: Vitest 2 with jsdom and globals. Config is in the `test` block of `src/frontend/vite.config.ts`. The setup file is `src/frontend/src/test/setup.ts`, and `tests/browser/**` is excluded.
- Browser E2E: Playwright (`src/frontend/playwright.config.ts`). It runs Chromium with one worker, `globalSetup: ./tests/browser/global.setup.ts`, and baseURL `http://localhost:4173`, which is vite preview serving `dist/`.

**Assertion Library:**
- Python: plain `assert`, `pytest.raises(..., match=...)`, `torch.allclose` / `torch.isclose`, `np.testing`.
- Frontend: Vitest `expect` plus `@testing-library/jest-dom` matchers (`toBeInTheDocument`, `toHaveTextContent`, `toBeDisabled`).

**Run Commands (one shared venv at `src/backend/.venv`):**
```bash
cd src/ai && ../backend/.venv/bin/python -m pytest                   # wsi_ai (207 passed)
cd src/backend && .venv/bin/python -m pytest                         # backend (88 passed, 13 real-SVS)
cd experiments && ../src/backend/.venv/bin/python -m pytest tests    # experiments (4 passed)
cd src/frontend && npx vitest run                                    # unit (16 passed); watch: npm run test:watch
cd src/frontend && npx tsc --noEmit && npx vite build                # typecheck + build
cd src/frontend && npx playwright test                               # E2E (build first)
```
No coverage tool is configured.

## Test File Organization

**Location:**
- `src/ai/tests/`: flat, one file per `wsi_ai` area (`test_abmil_and_checkpoint.py`, `test_feature_cache_and_extraction.py`, `test_inference.py`, `test_worker.py`, `test_training.py`, `test_tasks_and_splits.py`, ...).
- `src/backend/tests/`: API-level tests per route group (`test_analysis_api.py`, `test_tissue_api.py`, `test_patch_api.py`), service tests (`test_job_service.py`, `test_registry.py`, `test_slide_manager.py`), and real-data suites (`test_integration_real_svs.py`, `test_phase2_real_svs.py`, `test_phase3_real_svs.py`). `fake_worker.py` is a stand-in worker subprocess.
- `experiments/tests/test_experiment_scripts.py`: tests for the CLI scripts.
- Frontend unit tests sit next to the file they test (`features/analysis/AnalysisPanel.test.tsx`, `services/api.test.ts`). E2E tests live in `src/frontend/tests/browser/`.

**Naming:**
- Python: `test_<area>.py`, with `class Test<Thing>:` grouping and `test_<behaviour>` methods (e.g. `TestABMIL.test_chunked_equals_full`).
- Frontend: `describe("<Component>")` with sentence-style `it("shows an honest unavailable state when ...")`.

**Placement for new work:**
- New fusion MIL model: `src/ai/tests/test_<model>.py`.
- RAG layer: `src/ai/tests/test_rag_*.py`, plus `src/backend/tests/test_<rag>_api.py`.
- New panel: `src/frontend/src/features/<name>/<Panel>.test.tsx`.
- Real TCGA data: a `test_<phase>_real_*.py` module guarded by a module-level `pytestmark` skipif.

## Test Structure

**Suite Organization (Python):**
```python
class TestABMIL:
    @pytest.mark.parametrize("n", [1, 7, 500])
    def test_variable_bag_sizes(self, n):
        model = ABMIL(CFG).eval()
        out = model(torch.randn(n, 32))
        assert out.logits.shape == (3,)
        assert torch.isclose(out.attention.sum(), torch.tensor(1.0))

    def test_empty_bag(self):
        with pytest.raises(EmptyBagError):
            ABMIL(CFG)(torch.zeros(0, 32))
```

**Backend API pattern (`src/backend/tests/conftest.py`):**
```python
@pytest.fixture
def settings(data_dir, tmp_path) -> Settings:
    return Settings(data_dir=data_dir, processed_dir=tmp_path / "processed",
                    models_dir=tmp_path / "models", encoder_weights_dir=tmp_path / "encoders",
                    jobs_dir=tmp_path / "jobs", ai_worker_enabled=False, ...)

@pytest.fixture
def app(settings): return create_app(settings)

@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
```
Every path setting must point into `tmp_path` so tests never write into the real `data/`. Tests exercise the app through `client.get/post("/api/...")` and assert with `resp.status_code == 200, resp.text`.

**Patterns:**
- Setup: fixture chains (`data_dir` -> `wsi_path` -> `settings` -> `app` -> `client` -> `slide_id`). Real-data suites use `scope="module"` fixtures built from `tmp_path_factory`.
- Async jobs: poll a helper until the job reaches a terminal status (`wait_job(client, job_id, timeout=300)` in `test_analysis_api.py`) and fail with an `AssertionError` that includes the last job state.
- Error assertions check status code, `error.code` and the exact user-facing text (e.g. `MODEL_UNAVAILABLE = "Model unavailable — training/checkpoint required."`).
- Path-traversal and ID validation use parametrized bad inputs: `["../outside", "/etc/passwd", "a/b", "", ".hidden"]`.

## Mocking

**Framework:** pytest `monkeypatch`, Vitest `vi`, and stand-in processes rather than mock objects.

**Patterns:**
```python
def test_explicit_cuda_never_silently_falls_back(self, monkeypatch):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
```
```typescript
function mockFetch(handler: (url: string, init?: RequestInit) => unknown) {
  const fn = vi.fn(async (url: string, init?: RequestInit) =>
    new Response(JSON.stringify(handler(url, init)), { status: 200, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fn);
  return fn;
}
afterEach(() => { vi.unstubAllGlobals(); });
```
- Worker process handling is tested with `src/backend/tests/fake_worker.py`, a real subprocess driven by `job.spec["behavior"]` (`complete` / `crash` / `sleep`) that talks to the real `JobStore`.

**What to mock:**
- Hardware (CUDA availability) and global `fetch` in frontend tests.
- The worker subprocess, when the test is about dispatcher concurrency, crash or shutdown behaviour.
- For LLM/RAG, stub the LLM client at its boundary with a deterministic fake. Do not call remote APIs in the default suite, and gate any real-provider test behind a skipif on its env var.

**What NOT to mock:**
- OpenSlide / DeepZoom: use real synthetic pyramidal TIFFs.
- SQLite `JobStore`, the filesystem (`tmp_path`) and model forward passes: use tiny real models.
- End-to-end analysis tests run the real worker subprocess and the real ResNet-50 when its weights are installed.

## Fixtures and Factories

**Test Data:**
```python
def make_pyramidal_tiff(path, base=4096, num_levels=4):   # backend conftest: gradient image
def make_textured_tiff(path, base=1024, levels=2, seed=0):  # ai conftest: blocky random texture
def make_corrupt_svs(path):                                # invalid bytes
def build_manifest(slide_path, data_dir, ...):             # ai conftest: real Phase 2 manifest
```
- TIFFs are written with `tifffile`, tiled 256x256, with sub-resolution IFDs marked `subfiletype=1`.
- Models are tiny, randomly initialized CNN encoders or synthetic checkpoints. They are accepted only when `Settings(allow_synthetic_models=True)` is set, which is for tests only.
- Frontend factories are `status(overrides)` and `job(overrides)`: builder functions that return complete typed objects with spread overrides (`AnalysisPanel.test.tsx`).
- **Honesty rule:** synthetic fixtures verify software behaviour only, never classification performance. State this in the module docstrings of new test files.

**Location:**
- `src/ai/tests/conftest.py`: also defines `REPO_ROOT`, `REAL_ENCODER_WEIGHTS_DIR` (overridable via the `WSI_TEST_ENCODER_WEIGHTS_DIR` env var) and the `requires_real_encoder` / `requires_cuda` markers.
- `src/backend/tests/conftest.py`: the synthetic WSI helpers and the app/client fixtures.

## Coverage

**Requirements:** None enforced (no pytest-cov and no Vitest coverage config).

**View Coverage:** Not configured. If needed: `pip install pytest-cov && python -m pytest --cov=wsi_ai`.

## Test Types

**Unit Tests:**
- `wsi_ai` algorithms: tissue detection, coordinate transforms, patch manifests, ABMIL math (chunked vs. full equivalence, determinism, gradients), metrics, splits, trainer.

**Integration Tests:**
- Backend API through `TestClient` on synthetic TIFFs (`test_integration_synthetic.py`, `test_analysis_api.py`).
- Real-data suites run only when `data/raw/*.svs` exists. Phase 3 additionally needs encoder weights and a persisted Phase 2 manifest created by `test_phase2_real_svs.py`, so the real-data suites depend on running in order. Guard them with:
  ```python
  pytestmark = pytest.mark.skipif(not REAL_SVS or not HAS_WEIGHTS, reason="needs a real .svs and encoder weights")
  ```
- Skip with an explicit reason whenever weights or CUDA are missing. Never let such a test fail for that reason.

**E2E Tests:**
- Playwright: `src/frontend/tests/browser/viewer.spec.ts`. `global.setup.ts` spawns the backend with a synthetic WSI plus vite preview. The spec asserts tile network requests and a drawn canvas, because OSD renders to `<canvas>`, not `<img>`. Selectors use `getByTestId`.

## Common Patterns

**Async Testing (frontend):**
```typescript
render(<AnalysisPanel slideId="slide_a" />);
expect(await screen.findByTestId("analysis-patch-ready")).toHaveTextContent("40 patches");
fireEvent.click(screen.getByTestId("analysis-extract-features"));
await waitFor(() => expect(fetchMock.mock.calls.some(([u, init]) =>
  String(u).endsWith("/features/extract") && init?.method === "POST")).toBe(true));
```

**Error Testing:**
```python
with pytest.raises(ValueError, match="in_dim"):
    ABMIL(CFG)(torch.randn(5, 16))

@pytest.mark.parametrize("model_id", ["../secret", "/abs/path", "a b"])
def test_rejects_bad_model_id(client, slide_id, model_id): ...  # expect 422/404 structured error
```
- UI tests assert the absence of fabricated output as well: `expect(screen.queryByText(/%$/)).not.toBeInTheDocument()` checks that no fake probabilities are shown.

---

*Testing analysis: 2026-09-28*
