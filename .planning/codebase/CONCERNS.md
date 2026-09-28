# Codebase Concerns

**Analysis Date:** 2026-09-28

## Tech Debt

**Single-architecture model contract (blocks fusion MIL):**
- Issue: The checkpoint contract only accepts `SUPPORTED_ARCHITECTURES = ("abmil",)`, and loading instantiates `ABMIL`/`ABMILConfig` directly. The predictor imports `ABMIL` directly as well.
- Files: `src/ai/wsi_ai/models/checkpoint.py` (lines 43, 124, 267-289), `src/ai/wsi_ai/inference/predictor.py` (line 17), `src/ai/wsi_ai/models/abmil.py`
- Impact: An AGDPF-style dual-encoder fusion model cannot be registered, loaded or served without editing the checkpoint loader and predictor.
- Fix approach: Add an architecture factory (e.g. `src/ai/wsi_ai/models/factory.py` mapping `architecture` -> (config class, model class)). Put the new model in `src/ai/wsi_ai/models/fusion_mil.py`. Make `checkpoint.py` and `predictor.py` dispatch through the factory. Keep `abmil` as the default so existing checkpoints still validate.

**Single-encoder assumption in features, bags and checkpoints:**
- Issue: `ENCODER_SPECS` registers only `resnet50_trunc_imagenet` (`DEFAULT_ENCODER_ID`). A checkpoint declares one encoder. `BagDataset` filters caches by one `encoder_id` and uses the newest compatible cache.
- Files: `src/ai/wsi_ai/features/encoder_specs.py` (lines 85-121), `src/ai/wsi_ai/training/bag_dataset.py` (lines 40-106), `src/ai/wsi_ai/features/feature_store.py`, `src/backend/app/services/analysis_service.py` (`_encoder`, `_identity`, `submit_prediction`)
- Impact: Dual-encoder fusion needs two aligned feature caches for the same patch manifest. Nothing currently checks that both caches share the same `extraction_id`, patch order and count.
- Fix approach: Extend the checkpoint contract to `encoders: list[...]`, and keep reading the old single-encoder field. Add a paired-bag loader that requires the same manifest and identical coordinate ordering across caches. Have the inference job resolve one feature cache per encoder, or enqueue the missing extraction.

**Slide-level only prediction unit:**
- Issue: A patient-level contract exists, but training and inference only work per slide.
- Files: `src/ai/wsi_ai/tasks/task_config.py`, `src/ai/wsi_ai/tasks/labels.py`, `src/ai/wsi_ai/training/trainer.py`
- Impact: TCGA-NSCLC (LUAD vs LUSC) has several slides per patient. Evaluation stays patient-grouped through splits, but there is no patient-level aggregation.
- Fix approach: Add aggregation in `src/ai/wsi_ai/evaluation/` and `src/ai/wsi_ai/inference/`, and keep the patient-grouped split in `src/ai/wsi_ai/tasks/splits.py`.

**Hard-wired service wiring in the app factory:**
- Issue: Every service is built inline in `lifespan` and attached to `app.state`. Routers are included one by one.
- Files: `src/backend/app/main.py`, `src/backend/app/api/deps.py`
- Impact: New LLM/RAG services (ClinicGraphRAG) and fusion routes each need edits to `main.py`, `deps.py` and `app/api/routes/__init__.py`. Long-lived clients such as a vector DB or LLM also need clean shutdown.
- Fix approach: Put new services in `src/backend/app/services/` (e.g. `rag_service.py`), routes in `src/backend/app/api/routes/` (e.g. `reports.py`), and schemas in `src/backend/app/schemas/`. Build and close them in `lifespan` next to `job_service`.

**Minor path leak and legacy items (from `docs/TODO.md`):**
- Issue: `POST /api/slides/{id}/patches/extract` returns an absolute `output_dir`.
- Files: `src/backend/app/api/routes/patches.py` (`PatchExtractionResponse.output_dir`), `src/backend/app/services/patch_service.py`
- Impact: Exposes server filesystem layout.
- Fix approach: Return a relative path or only `extraction_id`. Update `src/frontend/src/services/api.ts` to match.

## Known Bugs

**Non-pyramidal WSI thumbnail read at full resolution:**
- Symptoms: Tissue detection reads a whole pyramid level. On a slide with a single level, the entire level-0 image is loaded into memory.
- Files: `src/ai/wsi_ai/imaging/tissue_detection.py`, `src/backend/app/services/tissue_service.py`
- Trigger: Upload a flat (non-pyramidal) `.tif`.
- Workaround: Only pyramidal SVS files are in use. Some TCGA files may need checking.

**Nothing trained or evaluated on real data:**
- Symptoms: The UI reports "Model unavailable — training/checkpoint required". Inference was only checked on mechanics, with synthetic checkpoints.
- Files: `experiments/train_mil.py`, `experiments/register_model.py`, `experiments/README.md`
- Trigger: Any real prediction request.
- Workaround: Tests only (`allow_synthetic_models` in `src/backend/app/core/config.py`).

## Security Considerations

**No authentication or authorization:**
- Risk: Every `/api` endpoint, including job submission that starts GPU worker processes, is open to anyone who can reach the port. `allow_headers=["*"]`.
- Files: `src/backend/app/main.py`, `src/backend/app/api/routes/*.py`
- Current mitigation: CORS is limited to Vite dev origins (`cors_origins` in `src/backend/app/core/config.py`). The app is meant for local use only.
- Recommendations: Keep it bound to localhost. Before adding LLM endpoints that cost money or send data outside, add an API key dependency in `src/backend/app/api/deps.py` and rate-limit job and LLM submission.

**LLM/RAG data egress (upcoming):**
- Risk: Clinical or slide-derived text sent to an external LLM provider. Prompt injection through retrieved documents.
- Files: Not present yet. Planned under `src/backend/app/services/` and `src/ai/wsi_ai/` (or a separate `src/rag/` package).
- Current mitigation: None.
- Recommendations: Load provider keys through `Settings` with the `WSI_` prefix and never commit them (`.env.example` only). Do not send identifiers. Treat retrieved text as untrusted. Log prompts only to local job logs under `data/jobs/logs`.

**Pickle-safe model loading (in place, keep it):**
- Risk: Arbitrary code execution from checkpoints or encoder weights.
- Files: `src/ai/wsi_ai/models/checkpoint.py` (line 282), `src/ai/wsi_ai/features/encoder.py` (line 169), `src/ai/wsi_ai/models/model_registry.py`
- Current mitigation: `torch.load(..., weights_only=True)`, checksum validation, a trusted registry root checked with `resolve()`, and a test in `src/ai/tests/test_abmil_and_checkpoint.py`.
- Recommendations: New encoders (e.g. foundation models loaded through `timm`/HF hub) must follow the same path. Do not use `trust_remote_code` or unrestricted `torch.load`.

**Path handling for slide IDs:**
- Risk: Path traversal through `slide_id`, `extraction_id`, `feature_id` or `job_id`.
- Files: `src/backend/app/services/slide_registry.py`, `src/ai/wsi_ai/slide_identity.py`, `src/ai/wsi_ai/workers/job_store.py` (`JOB_ID_PATTERN`)
- Current mitigation: Opaque hashed IDs, regex-validated job IDs, and job `spec` kept out of the public API.
- Recommendations: Any new ID type (report IDs, document IDs) needs the same regex validation.

## Performance Bottlenecks

**Synchronous heavy work in API threads:**
- Problem: Tissue mask generation and persistent patch extraction run inside request handlers (sync `def`, FastAPI threadpool). Only feature extraction and inference go through workers.
- Files: `src/backend/app/api/routes/tissue.py`, `src/backend/app/api/routes/patches.py`, `src/backend/app/services/patch_service.py` (`persist_extraction`)
- Cause: These are Phase 2 designs made before the job system existed.
- Improvement path: Move them to job types in `src/ai/wsi_ai/workers/analysis_worker.py`. Run LLM/RAG generation and fusion inference as worker jobs too, never inline.

**Unverified behavior on large real WSI:**
- Problem: Viewer performance was only measured on a synthetic 4096x4096 TIFF. Feature extraction was measured on CMU-1 only (4524 patches).
- Files: `src/backend/scripts/perf_check.py`, `experiments/benchmarks/`
- Improvement path: Benchmark on TCGA-NSCLC slides (often >50k patches at 20x) before running batch dual-encoder extraction.

**Frontend polling:**
- Problem: `AnalysisPanel` re-renders on a `setInterval` tick (`POLL_MS`) for job status.
- Files: `src/frontend/src/features/analysis/AnalysisPanel.tsx` (line 74)
- Improvement path: Fine at the current scale. Streaming LLM output would need SSE rather than more polling.

## Fragile Areas

**Job dispatcher / worker lifecycle:**
- Files: `src/backend/app/services/job_service.py`, `src/ai/wsi_ai/workers/job_store.py`, `src/ai/wsi_ai/workers/analysis_worker.py`
- Why fragile: Uses a daemon thread, PID liveness via `os.kill(pid, 0)` (PID reuse can make a dead worker look alive), orphan tracking across restarts, and SQLite WAL shared between processes. There is no cancel endpoint and no job-type registry. The worker branches on job type internally.
- Safe modification: Add new job types as separate handlers in `analysis_worker.py`. Keep the `queued -> running -> completed|failed` states and `dedup_key` semantics. Extend `src/backend/tests/fake_worker.py` and `src/ai/tests/test_worker.py`.
- Test coverage: Good for the happy path, crashes and interrupted jobs. Cancellation and timeouts are not tested because they do not exist.

**Feature cache (versioned, atomic, locked):**
- Files: `src/ai/wsi_ai/features/feature_store.py` (452 lines, the largest module)
- Why fragile: Identity combines the manifest, encoder spec and weights SHA-256. Any change to identity fields invalidates or duplicates caches. Publishing depends on locking and atomic rename.
- Safe modification: Add identity fields only with backward-compatible defaults. Run `src/ai/tests/test_feature_cache_and_extraction.py`.

**Patch manifest and coordinate transforms:**
- Files: `src/ai/wsi_ai/imaging/patch_manifest.py`, `src/ai/wsi_ai/imaging/coordinate_transform.py`, `src/ai/wsi_ai/imaging/patch_sampling.py`
- Why fragile: Level-0 coordinates, MPP resolution and deterministic grid order are shared by the viewer overlay, features and attention maps. `limit_bounds=False` in config is required for overlays to line up.
- Safe modification: Never reorder patches. Add a new manifest version rather than changing the old one.

**Frontend API client:**
- Files: `src/frontend/src/services/api.ts` (424 lines), `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` (404 lines)
- Why fragile: Hand-written types mirror the backend Pydantic schemas with no codegen. The viewer holds several overlay modes (tissue, ROI, patch grid, attention).
- Safe modification: Put new panels in `src/frontend/src/features/<feature>/` (e.g. `features/fusion/`, `features/report/`). Update `api.ts` types together with `src/backend/app/schemas/`.

## Scaling Limits

**Single GPU, single job:**
- Current capacity: `ai_max_concurrent_jobs = 1`. `max_open_slides = 4` OpenSlide handles.
- Limit: Batch extraction over a TCGA cohort with two encoders runs one job at a time, through the API.
- Scaling path: Run cohort-scale extraction offline with `experiments/prepare_features.py`, which writes the same cache format. Keep the API for single slides.

**Local filesystem storage:**
- Current capacity: Everything lives under `data/` (raw, processed, models, jobs). About 18 MB of features per slide per encoder.
- Limit: TCGA-NSCLC (~1000 slides, hundreds of GB of raw data) with two encoders needs disk planning.
- Scaling path: Make `WSI_DATA_DIR` / `WSI_PROCESSED_DIR` point to external storage.

## Dependencies at Risk

**Loose lower-bound pins:**
- Risk: `torch>=2.4`, `fastapi>=0.110` and similar have no upper bounds. There is no Python lockfile (the frontend does have `package-lock.json`).
- Files: `src/ai/pyproject.toml`, `src/backend/pyproject.toml`
- Impact: Hard-to-reproduce environments. `weights_only` defaults and behavior changed across torch versions.
- Migration plan: Add a constraints or lock file before adding LLM/RAG dependencies, which change often.

**OpenSlide system library:**
- Risk: Needs native libopenslide. The `OpenSlideCache` feature is detected at runtime.
- Files: `src/backend/app/services/slide_manager.py`

## Missing Critical Features

**Real labeled dataset and trained checkpoint:**
- Problem: BLOCKED according to `docs/TODO.md`. There is no real training or evaluation.
- Blocks: Meaningful predictions, attention heatmaps and any RAG report grounded in model output.

**Job cancellation, history and data management:**
- Problem: No cancel endpoint, no browser upload and no dataset management (Phase 6, roadmap only).
- Blocks: Long fusion and LLM jobs cannot be stopped from the UI.

**Pathology foundation-model encoder:**
- Problem: Only the ImageNet ResNet-50 is available. Foundation models need license approval.
- Blocks: The second branch of a dual-encoder fusion model.

## Test Coverage Gaps

**Real-data paths:**
- What's not tested: Training or evaluation on real labels. Inference with a real checkpoint. Large-slide performance.
- Files: `src/backend/tests/test_phase3_real_svs.py` (skips without data), `experiments/tests/test_experiment_scripts.py`
- Risk: Metric or label-mapping bugs go unnoticed.
- Priority: High

**Frontend processing panel:**
- What's not tested: `ProcessingPanel.tsx` and `MetadataPanel.tsx` have no unit tests. Only `AnalysisPanel`, `SlideBrowser` and `WSIViewer` do.
- Files: `src/frontend/src/features/processing/ProcessingPanel.tsx`, `src/frontend/src/features/slide-metadata/MetadataPanel.tsx`
- Risk: UI regressions in ROI and patch workflows.
- Priority: Medium

**Concurrency and restart edge cases:**
- What's not tested: PID reuse and concurrent SQLite writers under load.
- Files: `src/backend/app/services/job_service.py`, `src/ai/wsi_ai/workers/job_store.py`
- Risk: Jobs stuck in `running` or failed by mistake.
- Priority: Medium

---

*Concerns audit: 2026-09-28*
