# Architecture — v1.0 "ClinicGraphRAG-WSI" (viewer, image processing, AI analysis, grounded assistant, report)

> Verified against the source at the Phase 18 documentation pass (plan 18-24, 2026-10-29). This is the one architecture
> document of the application: each topic has one owner section here and the per-phase reports link in rather than copy.
> History and measurements stay in the phase reports (`docs/phase1-viewer.md`, `docs/phase2-report.md`,
> `docs/phase3-report.md`, `docs/phase4-report.md`, `docs/phase7-report.md`, `docs/phase8-report.md`,
> `docs/phase11-report.md`, `docs/vision-heldout-report.md`, `docs/phase17-dev-summary.md`); rationale stays in
> `docs/DECISIONS.md` (ADR numbers are cited next to each topic); status and roadmap are in `docs/PLAN.md`; commands and
> environment variables are in `docs/DEV_GUIDE.md` and `experiments/README.md`.
> A statement of the form "implemented" or "synthetic-tested" says nothing about quality; section 10 lists what the
> project does and does not claim.

## 1. System overview

The application is a single-user, local tool: a WSI viewer, a tissue and patch pipeline, frozen-encoder plus attention-MIL
subtyping of lung adenocarcinoma against squamous cell carcinoma (LUAD / LUSC), a retrieval-grounded assistant with a safety
engine, and a PDF report. It is screening-support research software, not a medical device (section 10).

```
Browser (React + OpenSeadragon 4.1)
  │  same-origin through the Vite dev/preview proxy:  /api → http://localhost:8000 (overridable, WSI_API_PROXY_TARGET)
  ▼
FastAPI process  (app.main:app under uvicorn; never imports PyTorch, timm, transformers or wsi_ai.retrieval)
  ├─ SlideRegistry / SlideManager / TileService     slides, bounded OpenSlide pools, Deep Zoom tiles
  ├─ TissueService / PatchService                   tissue masks, patch grids, manifests
  ├─ AnalysisService                                validation, identities, cache and result lookup, job submission
  ├─ ExplainabilityService / ScreeningService       torch-free heatmaps, thumbnails, screening payload, model-card view
  ├─ AssistantService / LLMStatusService            insight, follow-ups, conversations, evidence, status snapshot
  ├─ ReportService                                  report creation, history, PDF download
  └─ JobService                                     dispatcher thread: claims jobs per lane, one worker process per job
          │  SQLite job store (jobs.sqlite3) · dispatcher heartbeat (dispatcher.json)
          ▼
Worker process  (python -m wsi_ai.workers.analysis_worker --db ... --job-id ...; its own session)
  runs one job kind from the registry (1.2): OpenSlide handles, encoders, MIL model and CUDA context for the vision
  kinds; retrieval, generation and the safety engine for the assistant kinds; WeasyPrint for the report kind
          │                                                   │
          ▼                                                   ▼
GPU lease (gpu.lock, flock)                         Ollama (external, loopback only): digest-pinned LLM and embedder
          ▲
CLIs (experiments/*.py, python -m wsi_ai.<module>)  prepare, train, evaluate, build the knowledge index, release, maintenance

src/ai/wsi_ai/   shared package imported by the backend, the workers, the CLIs and the experiments (section 2.2)
data/            raw slides · processed artefacts · models · jobs · assistant · knowledge · indexes · eval locks (git-ignored)
```

### 1.1 Processes

| Process | Started by | Owns | PyTorch |
|---------|-----------|------|:-------:|
| Browser SPA | the user | UI state, the polling loops, the language toggle | n/a |
| FastAPI backend | the operator (`uvicorn app.main:app`) | the slide pools, the render caches, the job store connection, the dispatcher thread, the assistant store | never (import-guard tested) |
| AI worker | the dispatcher, one process per job (`start_new_session`) | the job's slide handles, encoder and model, CUDA context, retrieval index in memory, WeasyPrint | only for the vision kinds |
| Ollama | the operator; it is not part of this repository | the digest-pinned generation model (`qwen2.5:7b-instruct-q4_K_M`) and the embedder (`bge-m3:567m`), ADR-28 | n/a |
| CLIs | the operator | batch preparation, training, evaluation, knowledge build, release check, maintenance; each GPU CLI takes the GPU lease | as needed, in its own process |

The worker is a separate process so that a CUDA context, a decoded slide or a loaded model never lives in the API
process and a crash cannot take the viewer down; a worker that exits without recording a result is marked `failed`
(`worker_crashed`), and a restart marks `running` jobs whose worker is gone `failed/interrupted` (ADR-21). A cancel is one
conditional update in the job store, so either the worker's result or the cancel is recorded, never both. The worker then
gets SIGTERM, removes its temporary files and releases the GPU lease; after 10 s its process group is killed. The next job
starts only when that process is gone.

### 1.2 Job kinds and lanes

The registry is `wsi_ai.workers.job_kinds.JOB_KINDS`; the dispatcher (`services/job_service.py`) and the CLI yielder read it.

| Job kind | Lane | Priority | Scope | GPU lease | Unloads Ollama | Torch-free | Runner |
|----------|------|---------:|-------|:---------:|:--------------:|:----------:|--------|
| `feature_extraction` | gpu | 0 | slide | yes | yes | no | `workers.analysis_worker:run_feature_extraction_job` |
| `inference` | gpu | 0 | slide | yes | yes | no | `workers.analysis_worker:run_inference_job` |
| `insight_report` | gpu | 10 | slide | yes | no | yes | `workers.assistant_jobs:run_insight_report_job` |
| `insight_followup` | gpu | 20 | slide | yes | no | yes | `workers.assistant_jobs:run_insight_followup_job` |
| `report_pdf` | cpu | 10 | slide | no | no | yes | `reporting.job:run_report_pdf_job` |

- **Lanes.** The `gpu` lane runs at most `WSI_AI_MAX_CONCURRENT_JOBS` workers (default and required value 1 while the
  assistant is enabled) and the `cpu` lane at most `WSI_AI_MAX_CONCURRENT_CPU_JOBS` (default 1). A claim is
  `priority DESC, created_at, rowid`, so equal priorities stay first in, first out.
- **Priority.** Priorities at or above `YIELD_MIN_PRIORITY` (10) are interactive work. While a CLI holds the GPU lease the gpu
  lane claims only such jobs, and `experiments/prepare_features.py` hands the lease to a queued interactive job at a slide
  boundary and takes it back afterwards (`PriorityYielder`, section 3.11).
- **Scope.** Every registered kind is slide-scoped today; a `global` scope and the `global` slide id exist in the validator
  but no kind uses them. A job is addressed by its `job_` id (`GET /api/jobs/{job_id}`).
- **Dedup.** A job is keyed by the identity of what it produces (`feature_id`, a composite of feature ids, `inference_id`,
  `ins_`/`ans_`, `rep_`), so a repeat request returns the existing job or the existing result (section 7).

### 1.3 Command-line tools

The CLIs are curator, operator and evaluation tools. None runs at application start or at request time, and none is a job kind.

| Tool | Purpose |
|------|---------|
| `experiments/prepare_features.py` | batch patch manifests and feature caches for a labelled cohort (one GPU session, yields to interactive jobs) |
| `experiments/freeze_cv_split.py`, `run_cv.py`, `analyze_cv.py`, `refit_model.py`, `register_model.py`, `train_mil.py` | the Phase 7 baseline chain: frozen split, site-preserved CV, analysis, refit, registration, single-run training |
| `experiments/run_ablation.py`, `stats_compare.py` | the Phase 9 Table-5 ablation and its statistics |
| `experiments/attention_checks.py`, `verify_inference.py` | attention sanity checks on the development split; verification of one stored inference |
| `experiments/evaluate_test.py`, `heldout_report.py`, `update_model_card.py` | the Phase 16 held-out evaluation, its published report and the model-card 1.2 update |
| `experiments/eval_rag.py` | the Phase 17 RAG, safety and systems evaluation harness (one module per command in `experiments/eval_rag_cmds/`) |
| `experiments/datasets/tcga_nsclc/*.py` | the Phase 6 cohort tooling: selection, header probe, downloader, slide QC |
| `python -m wsi_ai.knowledge.cli` | knowledge registry, normalisation, KG and index build (`sources`, `normalize`, `kg`, `index`) |
| `python -m wsi_ai.retrieval.cli` | retrieval search, open, formulate, link and template checks |
| `python -m wsi_ai.generation.cli` | generation status, route, check, smoke, replay and false-positive report |
| `python -m wsi_ai.features.weights` | explicit, checksum-verified encoder weight download and licence acceptance |
| `python -m wsi_ai.runtime.gpu_lease` / `wsi_ai.evaluation.test_lock` | GPU lease status and Ollama unload; held-out lock status |
| `python -m wsi_ai.release` | check or re-freeze the v1.0 release manifest (section 6, 9) |
| `python -m wsi_ai.maintenance` | `prune-tmp` and `du` over the data root (section 9) |

## 2. Components

### 2.1 Backend (`src/backend/app/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| Settings | `core/config.py` | `WSI_` env config (typed, fails at start-up when invalid): data, processed, models, encoder and jobs dirs, AI defaults, the Phase 14 assistant keys (LLM, retriever, caps, status TTL), the Phase 15 report keys, CORS origins; unsafe combinations are refused (D-19) |
| Dependencies | `api/deps.py` | `app.state` accessors the routes depend on (one per service) |
| Schemas | `schemas/slides.py`, `tissue.py`, `analysis.py` | Pydantic contracts (no filesystem paths in Phase 3 schemas) |
| Registry | `services/slide_registry.py` | Discovery, opaque `slide_id` (via `wsi_ai.slide_identity`), path safety |
| ThumbnailService | `services/thumbnail_service.py` | Phase 22: library thumbnails through the reader handle, 16 MB in-memory cache keyed by slide and file version |
| UploadService | `services/upload_service.py` | Phase 23: slide upload (checked, streamed, published by rename) and delete with everything derived; only `<data dir>/uploads/`; `recover()` finishes interrupted work at start-up |
| Access | `auth_middleware.py`, `services/auth_service.py`, `auth_cli.py` | Phase 23: optional sign-in in front of every route, accounts and sessions in `auth.sqlite3` (section 8) |
| Manager | `services/slide_manager.py` | LRU OpenSlide pool, per-slide locks, version invalidation; Phase 10 (gap closure 10-33): a second, bounded explainability pool behind `lease_reader` (own OpenSlide handle and own lock under a separate pool lock, opened without the shared `OpenSlideCache`, `max_reader_slides` default 2, a handle leased across a file version change is retired and closed by its last release) |
| TileService | `services/tile_service.py` | Deep Zoom tiles, ICC→sRGB |
| TissueService | `services/tissue_service.py` | Tissue detection via `wsi_ai`, mask cache, overlay PNG |
| PatchService | `services/patch_service.py` | Grid preview, patch preview, manifest persistence via `wsi_ai` |
| AnalysisService | `services/analysis_service.py` | Manifest readiness, encoder availability, feature/inference IDs, job submission, status aggregation; model-card summary for `/models` behind an mtime-keyed cache (Phase 7) |
| JobService | `services/job_service.py` | Worker process lifecycle, bounded concurrency, crash/restart recovery; Phase 14: `gpu`/`cpu` lanes (max 1 each), priority claim, CLI-aware gpu floor, `dispatcher.json` heartbeat, unknown-kind recovery |
| AssistantService | `services/assistant_service.py` | Phase 14: insight, follow-up, conversation, licence-aware evidence, merged safety texts and suggested questions; R-47 pipeline gate, reconcile-on-read, `FileAnswerCache` reads; preflight through the status snapshot (D-38 codes) |
| LLMStatusService | `services/assistant_status.py` | Phase 14: cheap cached `assistant-status/1` snapshot (GET-only probe, 5 s TTL single-flight, state precedence, fixture-mode ready); constructed before `AssistantService`, closed first at shutdown |
| ExplainabilityService | `services/explainability_service.py` | Phase 10: attention summary, 1 px/cell heatmap PNG, per-cell JSON (route-level gzip), overview JPEG and patch thumbnails; every public method takes the `FreshInference` the route obtained first; renders are cached as immutable `bytes` |
| ScreeningService | `services/screening_service.py` | Phase 10: the `screening/1` payload (confidence decided by `model_confidence()` alone, scope text from the safety texts), the tolerant `model-card-view/1` projection of the registered card, `about-data/1`; shares the startup safety-texts object |
| ReportService | `services/report_service.py` | Phase 15: R-47-first report creation (freshness, delegated pipeline gate, synthetic refusal, registry 404, 422 selection with `provenance.inference_id` binding), `rep_` dedup with 200/202/failed-resubmit, answers only via `FileAnswerCache.read_answer` plus contract check, `report.json` via atomic publish, cpu-lane submit, reconcile-on-read history (60 s NULL-job grace), newest-first list capped at 50, 204 delete with 409 busy; every body passes the privacy scan |
| Render caches | `services/render_cache.py` | Phase 10: lock-guarded `ByteLRU` (byte budget `WSI_EXPLAIN_CACHE_BYTES`, default 64 MiB; a value larger than the budget is refused, not stored) and `ObjectLRU` for parsed attention and manifests |
| Routes | `api/routes/{slides,tiles,tissue,patches,analysis}.py` | HTTP endpoints |
| Routes (Phase 10) | `api/routes/{explainability,screening,assistant}.py` | Attention, heatmap, cells, overview and patch image; screening, model card and About data; safety texts; Phase 14: assistant status, insight, follow-ups, Q&A, conversations, evidence, suggested questions |
| Routes (Phase 15) | `api/routes/reports.py` | Report create/get/PDF/list/delete; R-47-first service, reconciled history |
| Schemas (Phase 10) | `schemas/explainability.py`, `schemas/assistant.py` | `attention-summary/1`, `attention-cells/1`, `screening/1`, `model-card-view/1`, `about-data/1`, `safety-texts/0`; Phase 14: insight/follow-up/conversation/evidence/`assistant-status/1` contracts; every model is `extra="forbid"` and carries ids and level-0 coordinates only, never a path |
| Errors | `errors.py` | `WsiError` hierarchy → `{error: {code, detail}}` |
| App | `main.py` | Factory, lifespan (starts/stops dispatcher), CORS, routers |

### 2.2 `wsi_ai` packages

One row per package directory and per top-level module of `src/ai/wsi_ai/` (`test_architecture_lists_every_wsi_ai_package`
fails when one is added without a row). The Torch column says whether importing the package pulls in PyTorch, timm or
transformers: `no` means no module of it does, `yes` means every important module does, `mixed` means some modules do at
import (named in the module reference, 2.3) and the rest do not, `lazy` means a module imports it only inside a function.
The API process imports only torch-free modules (`tests/test_import_guard.py` and the per-phase API import guards).

| Package or module | Torch? | Responsibility |
|-------------------|:------:|----------------|
| `wsi_ai.slide_identity` | no | `compute_slide_id` (hash of the data-root-relative path) and `slide_file_version` |
| `wsi_ai.privacy` | no | The one public-payload leak scanner: absolute paths, TCGA barcodes, GDC UUIDs and internal ids per profile (API, registry, committed) |
| `wsi_ai.evidence_io` | no | The only reader and writer of `evidence.json`: canonical bytes, timings-free pack hash, atomic write, checked read |
| `wsi_ai.release` | no | The v1.0 release manifest model, the frozen-tree hash (`sha256-tree/1`) and the `check` / `freeze` CLI (section 9) |
| `wsi_ai.maintenance` | no | Operator tools over the data root: `prune-tmp` for atomic-publish leftovers and `du` for bytes per data class (section 9) |
| `wsi_ai.committed_json` | no | The one write path of every committed JSON (schema key, leak scan before write, atomic publish), the path placeholders, honesty-label helpers and the single test-double definition |
| `wsi_ai.imaging` | no | Tissue detection, level-0 coordinate transforms, patch footprints and sampling, patch manifests and `ext_` ids |
| `wsi_ai.features` | mixed | Encoder registry with licences, weights download and acceptance, the feature store and `feat_` ids (torch-free); the encoders, the extractor, the patch dataset and the timm builder (torch) |
| `wsi_ai.models` | mixed | ABMIL and the dual-path model (torch); the checkpoint contract, registry, factory and model card (torch lazy or absent) |
| `wsi_ai.inference` | mixed | `inf_` ids, result storage and the `attention.h5` reader (torch-free); the predictor, the slide pipeline, batch prediction and the attention probes (torch) |
| `wsi_ai.training` | yes | Bag datasets from feature caches, the trainer and the `run_training` / CV-unit / refit runner |
| `wsi_ai.tasks` | no | Task config, labelled-dataset manifest, leakage-free splits, the frozen CV split, `pat_` patient keys |
| `wsi_ai.datasets` | no | TCGA-NSCLC cohort tooling: GDC metadata, selection, downloader, slide QC, batch-prepare decisions, the acknowledgement constants |
| `wsi_ai.evaluation` | lazy | Metrics, calibration, uncertainty, statistics, protocol, run manifest, test lock, CV and held-out analysis, attention checks, and the Phase 17 harness library; only `nli_mdeberta` imports transformers, inside the isolated evaluation environment |
| `wsi_ai.runtime` | lazy | Repo-rooted paths, file lock, the GPU lease and session, device policy, process-tree memory sampler, the CLI priority yielder |
| `wsi_ai.workers` | lazy | The job store, the job-kind registry, error codes, the assistant store and answer cache, the R-47 pipeline gate, the assistant job runners and the worker entry point (the entry point imports torch inside the vision runners) |
| `wsi_ai.visualization` | no | Heatmap grid, colour maps, 1 px per cell PNG, concentration statistics, overview composite |
| `wsi_ai.text` | no | Text normalisation shared by the corpus, retrieval and safety code (NFC, hyphens, Vietnamese tones, alias keys) |
| `wsi_ai.knowledge` | no | Source registry, normalisers, chunking, KG, embedders, the immutable RAG index, its build and its verified opener |
| `wsi_ai.retrieval` | no | Query formulation, vector store hydration, KG expansion, weighted RRF fusion, provenance checks, `EvidencePack` and the GraphRAG retriever |
| `wsi_ai.generation` | no | Grounded generation: providers, grounded input, prompts, sanitiser, router, safety engine, answer contract, renderer, identity and cache, audit and replay |
| `wsi_ai.reporting` | no | The screening-support report: snapshot and `rep_` id, citations, assets, the WeasyPrint renderer, the `report_pdf` runner and PDF checks |
| `wsi_ai.testing` | no | Stdlib test doubles shared by the backend, `src/ai` and experiments suites (fake Ollama, lease scripts) |

### 2.3 `wsi_ai` module reference

Per-module detail for the packages of 2.2 (module, torch at import, responsibility). The phase named in a row is the one that added it; the ADR number is the rationale.

| Module | Torch? | Responsibility |
|--------|:------:|----------------|
| `slide_identity.py` | no | `compute_slide_id`, `slide_file_version` |
| `imaging/tissue_detection.py` | no | HSV+Otsu detection, `read_thumbnail`, `compute_mask_id` |
| `imaging/coordinate_transform.py` | no | level-0 ↔ mask ↔ native level, ROI validation |
| `imaging/patch_extraction.py` | no | Footprints, level selection, `read_patch` |
| `imaging/patch_sampling.py` | no | Deterministic tissue-filtered grid (summed-area table) |
| `imaging/patch_manifest.py` | no | Manifest read/write (atomic), content fingerprint, `compute_extraction_id` |
| `features/encoder_specs.py` | no | Three-encoder registry with licence fields (`license_id`, `license_url`, `license_requires_acceptance`), preprocessing config/fingerprint (`resize_backend`, `antialias`), weights availability incl. the sha-bound licence acceptance (Phase 8) |
| `features/weights.py` | CLI | Explicit, checksum-verified weight download; `download`, `accept` and `status`; writes `LICENSE_ACCEPTED.json` (Phase 8) |
| `features/timm_backbones.py` | yes | Offline timm builder: forces `HF_HUB_OFFLINE` before the first timm import and loads the pinned local `model.safetensors` strictly, no pickle (Phase 8) |
| `features/encoder.py` | yes | `load_encoder`, `preprocess_patch`, `preprocess_uint8_batch` (GPU resize), `Encoder.encode_batch` |
| `features/patch_dataset.py` | yes | On-demand patch dataset, per-process OpenSlide handle; `raw=True` yields the exact Phase 2 uint8 pixels (Phase 8) |
| `features/extractor.py` | yes | Bounded DataLoader extraction, autocast, OOM policy, runtime metadata; `extract_features_multi` reads each patch once for N encoders (Phase 8) |
| `features/multi_encoder_benchmark.py` | no | Phase 8 benchmark artefacts: id sidecar, committed role-label JSON writer and privacy checks, dual-config and memory rules, cohort parameters (Phase 8) |
| `features/feature_store.py` | no | Feature identity, incremental locked writer (`finalize` then `publish`), validated reader, `feature_job_key` for composite jobs |
| `models/abmil.py` | yes | Gated-attention ABMIL, exact chunked pooling; Phase 9: the `_build_instance_encoder` hook (default unchanged), exact per-patch class contributions and instance statistics |
| `models/dual_path.py` | yes | Phase 9: `DualPathABMILConfig`, `BranchAligner`, `ChannelAttentionFusion`, `ResidualMLPFusion`, `DualPathInstanceEncoder`, `DualPathABMIL` (V1 to V5 in one class; V6 refused), `count_parameters`; imported only lazily by the factory (ADR-41) |
| `models/checkpoint.py` | lazy | Checkpoint contract, compatibility checks, safe save/load; Phase 9: the torch-free dual-path constants and `_validate_dual_path` |
| `models/model_registry.py` | lazy | Trusted registry listing/loading by `model_id` |
| `models/factory.py` | lazy | Architecture registry, `build_model` (ADR-32) |
| `tasks/*` | no | `TaskConfig`, labeled CSV validation, leakage-free splits |
| `tasks/splits.py` | no | Single splits plus repeated site/patient CV: `CVConfig`, `make_cv_split`, `SITE_CV_5X3`, `cv-split/1.0` reader/writer (ADR-33) |
| `training/*` | yes | Bag datasets from caches (multi-part bags), training with validation selection |
| `training/runner.py` | yes | `run_training` seam under `experiments/train_mil.py` (ADR-32, ADR-34); Phase 7: `CVContext`, `run_cv_unit`, `run_refit`, `TrainingDivergedError`, the `calibration` argument (ADR-36, ADR-37); Phase 9: `variant_context` (per-variant context from one base, no second runner), `selector_dims` (branch dimensions from the pinned caches), `training.ablation` merged into the contract (ADR-42) |
| `datasets/cohort_batch.py` | no | Batch-prepare decisions: pilot selection, the eleven failure codes and redaction, worker-trial rule, committed pilot benchmark, `check_prepare_report`, `write_cohort_extractions` (Phase 7) |
| `tasks/cv_freeze.py` | no | Build, assert and verify the frozen `cv_split_v1.json` with per-slide extraction pins (Phase 7, ADR-36) |
| `evaluation/cv_analysis.py` | no | Out-of-fold loading, corrected-CI summary, pooled bootstrap, pooled and cross-fitted temperature, `scan_run_dir`, `render_report_md` (Phase 7) |
| `evaluation/refit_rule.py` | no (stdlib only) | The protocol v3 refit rule and its chance-level guard, shared by `refit_model.py`, `register_model.py` and the Phase 9 refits: `refit_epochs` (E, the lower median of the CV units' best epochs), `refit_training_overrides` (E epochs, constant shared learning rate, no early stopping, final weights), `evaluate_refit_guard`, `canonical_refit_block` (Phase 7, ADR-38) |
| `evaluation/bias.py` | no | Acquisition metadata, site and scanner probes, confounder-only baselines, strata (Phase 7) |
| `models/model_card.py` | no | `model-card/1.0`: build, validate, load bound to the weights sha (Phase 7, ADR-37); Phase 9: `model-card/1.1` with encoder licences, `ablation` and `deployment` blocks, honesty derived from the CV and refit run manifests (ADR-41) |
| `evaluation/metrics.py` | no | Accuracy, macro-F1, balanced accuracy, confusion matrix, per-class P/R/F1/AUROC |
| `evaluation/calibration.py` | no | ECE, reliability bins and temperature scaling |
| `evaluation/uncertainty.py` | no | Wilson interval and the patient-cluster stratified bootstrap |
| `evaluation/stats.py` | no | The single implementation of intervals and paired tests (R-36) |
| `evaluation/wording.py` | no | Phase 9: `comparison_wording` (codes `better`, `worse`, `no_detectable_difference`, `descriptive`, `undefined`), the banned phrases and `detectable_delta_statement`; reused by Phase 16 (ADR-42) |
| `evaluation/protocol.py` | no | `eval-protocol/1.0` loader and validator, fails closed on a template; Phase 7: `write_frozen_v1`, `check_training_defaults`, `check_amendment`, `select_learning_rate`, `record_pilot_g`, `check_shared_hparams` |
| `evaluation/run_manifest.py` | no | `run-manifest/1.0` writer and snapshots, five honesty levels |
| `evaluation/test_lock.py` | no | Content-keyed held-out test lock and `status` CLI (ADR-33) |
| `inference/results.py` | no | `inference_id`, result storage/lookup; Phase 7: `model_confidence`, `format_confidence_percent`; Phase 9: `INFERENCE_PIPELINE_VERSION` 1.1.0, `bag_feature_key`, the attention 1.1 constants, `load_attention_arrays` (the only `attention.h5` reader), `verify_inference_artifacts` (ADR-40) |
| `inference/predictor.py`, `pipeline.py` | yes | Full-bag prediction; end-to-end slide inference. Phase 9: per-part loop over `contract.encoders`, `validate_parts`, exact class contributions and gate statistics on `Prediction`, the 1.1 artifact writer (ADR-40) |
| `runtime/device.py` | yes | auto/cpu/cuda policy, precision, OOM detection, post-init VRAM headroom check |
| `runtime/paths.py` | no | Repo-rooted paths and the absolute-only `WSI_*` policy; `--json` probe (ADR-34) |
| `runtime/filelock.py` | no | `FileLock` (flock with O_EXCL fallback) and `pid_alive` |
| `runtime/gpu_lease.py` | no | `GpuLease`, Ollama unload, pre-init headroom, `status`/`unload` CLI (ADR-34) |
| `runtime/gpu_session.py` | CLI | `gpu_session` order (lease, unload, headroom), shared lease flags, exit code 5 |
| `runtime/memory.py` | no (`/proc` only) | `ProcessTreeMemorySampler`: process-tree RSS/PSS peak, `MemAvailable` minimum, swap delta, optional GPU probe; the only process-tree memory source (Phase 8) |
| `visualization/{heatmap,colormaps}.py` | no | Phase 10: grid from the manifest, viridis and PuOr look-up tables, rank and linear normalisation, 1 px/cell RGBA PNG, concentration statistics, top and bottom k, nine-stop legend, overview composite; stdlib, numpy, Pillow and cv2 only (ADR-43) |
| `generation/safety_texts.py` | no | Phase 10: the backend-owned safety texts v0 loader (12 keys, EN source, VI drafts flagged UNVERIFIED, forbidden-term and NFC rules, content sha256); texts only, no LLM call (ADR-44) |
| `evaluation/attention_checks.py` | no | Phase 10: attention sanity-check numerics (Spearman, randomisation cascade, deletion against random with a patient-cluster bootstrap, fold stability); split-agnostic by signature, no lock import (ADR-45) |
| `inference/attention_probes.py` | yes | Phase 10: the torch probes behind those numerics (cascade randomisation, attention, deletion); used by workers and experiments only, never by the API process |
| `inference/synthetic_fixture.py` | no | Phase 10: seeded synthetic inference writer (every mode) and the identifier-free model-card fixture the seeder and the tests share |
| `workers/job_store.py` | no | SQLite job state machine; Phase 14: idempotent v1 migration (priority column, claim index), priority claim/active/requeue APIs |
| `workers/job_kinds.py` | no | Phase 14: five-kind registry (lanes `gpu`×4/`cpu`×1, priorities 0/0/10/20/10), `GLOBAL_SLIDE_ID`, scope validation, conservative `lane_of` (ADR-25) |
| `workers/errors.py` | no | Phase 14: 54 known codes, fixed EN `PUBLIC_MESSAGES`, `UnknownJobKindError`/`ReportRendererUnavailableError`/`IdentityMismatchError`/`InferencePipelineStaleError`; no index classes (Phase 11 owns them) |
| `workers/assistant_store.py` | no | Phase 14: versioned `assistant.sqlite3` (MIGRATIONS v1: insights, conversations, qa_turns; no raw columns), deterministic `ins_`/`ans_` plus random `conv_`/`qa_`, reconcile helpers, `referenced_index_ids`; Phase 15: migration 2 plus the reports DAO (`rep_` rows: no question text, no paths) |
| `workers/answer_cache.py` | no | Phase 14: `FileAnswerCache` implementing Phase 13's `AnswerCache` protocol; `evidence.json` only through `wsi_ai.evidence_io` with checksum parity; atomic publish, `read_answer` for Phase 15 |
| `workers/pipeline_gate.py` | no | Phase 14: the one R-47 implementation (`require_current_pipeline`, `pipeline_test_mode`, 1.1.0 floor) shared by the API, the workers and Phase 15 |
| `reporting/` | no (lazy) | Phase 15 (ADR-59/60): `report-snapshot/1.0` plus `rep_` identity (`snapshot.py`), global citations (`references.py`), single percent delegate (`formatting.py`), parity (`text_parity.py`), contained paths (`paths.py`), vendored Noto gate (`fonts.py`), `data:`-only fetcher (`fetcher.py`), overview/top-k assets (`assets.py`), `ReportRenderer` plus `WeasyPrintRenderer` (`renderer.py`, `render_weasy.py`), the `report_pdf` runner (`job.py`), PDF checks plus CLI (`pdf_checks.py`); Jinja `report.html.j2` plus `report.css` |
| `workers/assistant_jobs.py` | no | Phase 14: R-46 runners (`run_insight_report_job`, `run_insight_followup_job`) with the fixture/production retriever shape, sanitised rebuild, `persisting` stage; torch-free and qdrant-free at import |
| `runtime/lease_yield.py` | no | Phase 14: `PriorityYielder` (live-pid plus fresh-heartbeat filtering, at-most-once yield, release-poll-reacquire) consumed by `experiments/prepare_features.py` at slide boundaries (ADR-25) |
| `workers/analysis_worker.py` | yes | Worker entrypoint, progress reporting, error classification |
| `generation/*` | no | Phase 13 (ADR-46..48): torch-free grounded generation — `pipeline` (`run_generation` 10-step flow, `generate_report`/`answer_followup`/`answer_router_terminal`, `Retriever` seam), `provider`/`ollama_provider` (digest-pinned raw-httpx client)/`fake_provider`, `grounding` (`grounded_input/1` whitelist builder), `prompt_builder`/`schema_builder` (prompts-1.1.0 — 13-10 EN DX steering: system framing, per-intent exemplars, repair rewrite guidance; per-request cite enum), `sanitize`/`router` (`router-1.0.0`, torch-free terminal path), `safety/*` (`rules_v1` engine with a fingerprint-only 13-10 revision — patterns byte-identical, sha changed via the prompt inputs — repair loop, safe fallback), `safety_texts` (texts v1 EN/VI), `answer_contract` (`answer/1.0`)/`render` (locked R-34 orders, invariants), `identity`/`versions`/`cache` (`ins_`/`ans_` over the full component set, exact-match seam), `audit`/`replay` (append-only DB, offline parity); the API process may import the documented subset (import-guard tested) |
| `text/normalize.py` | no ★ | Phase 11 (ADR-49..53): NFC/invisible-strip/hyphen/whitespace cleaning, VI tone canonicalisation, `alias_key`/`stripped_alias_key`/`alias_keys`, `syllable_count`; `TEXTNORM_VERSION`. ★ = API-safe (stdlib only; Phase 14 may import into FastAPI) |
| `knowledge/errors.py`, `settings.py`, `canonical.py`, `ids.py`, `registry.py`, `glossary.py`, `index_files.py`, `payload.py` | no ★ | Phase 11: `KnowledgeError` subclasses with class-level `error_code`/reasons and the D-06 exit-code mapping; frozen `KnowledgeSettings.from_env` (absolute-only `WSI_*`); canonical JSON/sha256; `chk_`/`doc_`/`vec_`/`idx_`/`kg_` id patterns and computers; `sources/1.0` registry models with V1–V15 validation, lock merge and snapshot entries; `gloss_v1` glossary model; publication-state manifest/chunk/snapshot readers (`read_active_index`, `load_vectors`); `chunk-payload/1.0` schema |
| `knowledge/guards.py`, `quarantine.py`, `dosage.py` | no | Phase 11: knowledge-tree guards G1–G4 (run by `sources validate`); instruction-like quarantine (`inj-1.0.0`); three-layer dosage drop (`dose-1.0.0`: section, block-pattern EN/VI, index assertion) |
| `knowledge/sources.py`, `cli.py` | CLI ★-light | Phase 11: registry CLI `sources {validate\|list\|fetch\|pin\|check\|diff\|verify}` and the umbrella CLI `cli {sources\|normalize\|kg\|index}` (one implementation; `cli sources …` prints the same JSON). Curator/CI tools only — never at app start or request time |
| `knowledge/fetch.py` | CLI (httpx) | Phase 11: http / PMC efetch (JATS) / NCI-glossary-API fetchers, staging under `data/knowledge/staging/`, `pin_file`, single-choke-point credential scrub; importable only from `sources`/`cli` (AST-tested) |
| `knowledge/normalizers/*` | no (bs4/lxml/pypdf lazy) | Phase 11: `model` (`NormalizedDoc`, `norm-1.1.0`), `sections` (include/exclude matchers, ties to exclude, `unknown_heading_policy: fail`), `html`/`jats`/`glossary_json`/`pdf`/`docx`/`markdown` format normalisers, `run` (`normalize --source-id\|--all-active [--dry-run]`, `exclusions.json`) |
| `knowledge/chunking.py`, `quotes.py` | no | Phase 11: sectioned chunker 1.1.0 (320/420/120 token estimates, same-section packing, rule-8 dosage-split safety net); verbatim quote resolver (exactly-once `clean_text` occurrence, else `unresolved`/`ambiguous`) |
| `knowledge/kg.py` | no | Phase 11: `kg-schema/1.0` validation (domain/range table, no orphans, `next_step` DAG, per-language alias uniqueness with no exception), `compile_kg` → `kg.json` (`kgc-1.0.0`), `kg {validate\|find-quote}` |
| `knowledge/embedders.py` | no (httpx/numpy) | Phase 11: digest-pinned `OllamaEmbedder` (`ollama:bge-m3:567m`, `truncate: false`, loopback only, never `/api/pull`) and deterministic `FakeHashEmbedder` (synthetic only, gated by `WSI_ALLOW_SYNTHETIC_CORPUS`) |
| `knowledge/identity.py` | no | Phase 11: two-level identity — `RagVectorsIdentity` (`vec_`, content fingerprint incl. per-source `full_text_sha256`) and `RagIndexIdentity` (`idx_`, payload fingerprint, `kg_version`, query template) |
| `knowledge/index_store.py`, `_index_checks.py` | no (numpy) | Phase 11: `open_verified_index` (ordered checks 1–12, R-46) returning frozen `OpenedRagIndex`; public `verify_index`; `activate_index`/`prune_indexes` via `active.json`; the private staged validator (imported only by `index_build`) |
| `knowledge/index_build.py` | CLI (numpy) | Phase 11: locked `build_index` (validate → normalise → chunk → identities → already-built short-circuit → embed under the GPU lease → compile KG → staged validation → audits → atomic publish → post-publish public re-open); vector reuse with zero embed calls; crash leaves only `.tmp-*`/`.lock-*` |
| `knowledge/audits.py`, `report.py` | no | Phase 11: post-build audits (`dosage_chunks` 0, `instruction_like_chunks` 0, `registry_errors` 0, `coverage_gaps` 0, `kg_resolution.rate` 1.0, re-embed cosine ≥ 0.999); deterministic corpus report with `SYNTHETIC-TESTED` / `REAL-VERIFIED` honesty labels, rendered metadata-only to `docs/corpus/` |
| `knowledge/index_refs.py` | no | Phase 11: `external_reference_ids(settings)` — Phase 14 plugs in `AssistantStore.referenced_index_ids()` |
| `knowledge/testing/*` | no | Phase 11: `synthetic` (synthetic corpus/index builder, `WSI_ALLOW_SYNTHETIC_CORPUS=1` only, refuses production dirs) and `index_corruptions` (the shared D-39 failure matrix for Phases 11/12/14) |
| `retrieval/{request,templates,linking,forbidden_terms,query_formulation}` | no | Phase 12 (ADR-54): torch-free query foundation — `RetrievalRequest` (task/label/intent/question/confidence, no patient fields), `knowledge/queries/templates.yaml` (`query-templates/1.0`, `qf-1.0.0`), alias linking through Phase 11 `alias_key` only (longest-first, word boundaries, VI stripped fallback), forbidden-term screen (confidence-derived text, label strings, band strings), pure `formulate()` → `QueryPlan` with `plan_sha256` |
| `retrieval/{embedding,vector_store,index,kg_runtime}` | no (httpx/numpy/qdrant-client/networkx lazy) | Phase 12 (ADR-54/55): one batched `/api/embed` call per request (`num_gpu: 0`, `truncate: false`); `QdrantMemoryStore` (`:memory:`, point id `uuid5(chunk_id)`, over-fetch + tie-safe cut) hydrated from the verified index files; `open_rag_index` wrapper (resolve → pinned query embedder → Phase 11 `open_verified_index` checks 1–12 → the one retrieval-owned templates check → hydrate); networkx `MultiDiGraph` over active edges, multi-source BFS expansion by intent |
| `retrieval/{fusion,provenance,selection,evidence_pack,retriever}` | no | Phase 12 (ADR-54): weighted RRF (k=60, `w_question` 1.0 / `w_kg` 0.7, τ = 0.40 floor), 10 provenance checks with reason codes (revocation needs no rebuild), span/vector dedup, facet-first budget (`max_items` 6 / `max_tokens_est` 1800 / `per_source_cap` 3), backed KG facts (invariant-raised), `EvidencePack 1.0` (`status`, E-keys, signals, `content_sha256` over timings-free bytes), `GraphRAGRetriever` (one embed call, `retrieve_with_trace` for Phase 17); workers/CLI only — the FastAPI process never imports `wsi_ai.retrieval` |
| `retrieval/{errors,config,canonical,knowledge_io,cli}` | CLI ★-light | Phase 12 (ADR-54): re-exported Phase 11 index exception classes (same objects, `error_code`/`.reason` mapping); strict `RetrievalSettings.from_env` (absolute-only `WSI_*`, unknown `WSI_RAG_*` rejected, synthetic only via `WSI_ALLOW_SYNTHETIC_CORPUS=1`); `knowledge_io` is the only module importing `wsi_ai.knowledge.*`; CLI `search|open|formulate|link|check-templates` (gold-freeze gate on non-synthetic `search`, GPU lease for Ollama embeds, `--out` under `experiments/runs/` only) |
| `retrieval/testing/*` | no | Phase 12: `synthetic` (four `synthetic_*` sources, ~12-node KG, `FakeHashEmbedder`), `make_index` + `ScriptedQueryEmbedder` in-memory builder, `regen_golden` (four byte-identical golden packs, zeroed timings), `NumpyVectorStore` parity double |
| `evidence_io.py` | no ★ | Phase 12 (ADR-54): the **only** `evidence.json` I/O — `canonical_json_bytes`, `pack_content_sha256` (timings-free), `evidence_json_bytes` (canonical intent order `summary`, `next_steps`, `follow_up`), atomic `write_evidence_json` / checked `read_evidence_json`. Stdlib only; Phases 13/14 import it without importing `wsi_ai.retrieval` |
| `evaluation/gold.py` | CLI | Phase 12 (ADR-56): `gold-set/1.0` + `qrels/1.0` tooling — `find-quote` (NFC string search, no embeddings), `resolve` (exactly-once spans, `span_sha256`), `validate` (counts, parallels, 300-char caps, quotable gate, per-item `drafted_by` → derived authorship modes), `split` (seed 1337 `sample/sample/choice`), `freeze` (student sign-off + `no_system_outputs_viewed` attestation + real pins) |
| `release.py`, `maintenance.py`, `committed_json.py` | no | Phase 18: `release` — `release/1` manifest model, `sha256-tree/1` frozen-tree hash, injectable `ReleaseProbes`, `check` and `freeze` CLI; `maintenance` — `prune-tmp` over the two atomic-publish leftover name patterns and the `du` byte-class report, absolute data root only; `committed_json` — `write_committed_json` (schema key required, leak scan before any write, atomic publish), the `$REPO`/`$CLONE`/`$DATA_ROOT`/`$TMP`/`$RUNS` placeholders, honesty-label helpers, the single test-double switch list |
| `privacy.py` | no | The one public-payload scanner (`scan_public_payload`, `assert_committed_json_clean`): absolute paths, TCGA barcodes, GDC UUIDs, internal ids and `pat_` keys per profile (API, registry, committed); fails closed on a type it cannot scan (R-28) |
| `inference/batch_predict.py`, `evaluation/heldout.py` | yes / no | Phase 16 (ADR-57/58): `predict_member` scores one checkpoint on a slide list through the application's `MILPredictor` (full bags, chunk 16384); `heldout` aggregates predictions into patient-cluster bootstrap metrics (NumPy and SciPy only) |
| `datasets/*` | no | Phase 6 (ADR-35): TCGA-NSCLC tooling — GDC client and metadata snapshot, institution normalisation, selection and replacement, header probe, resumable MD5-verified downloader, slide QC, guarded cohort paths and canonical writers; `tcga_nsclc` holds the acknowledgement and citation constants shared by the CLIs, the API, the UI and the PDF |
| `tasks/labels.py`, `tasks/task_config.py` | no | `TaskConfig`, the labelled-dataset manifest validator and `patient_key` (`pat_`, R-27) |
| `evaluation/{rag_config,rag_run,records,retrieval,pooling,relevance,generation,conditions,parity,nli,judge,safety,safety_suite,poison,provenance_audit,kg_audit,agreement,annotation,label_provenance,streaming_sim,report}.py` | no (`nli_mdeberta`: eval env) | Phase 17 harness library (ADR-63..70, section 3.14): pre-registered protocol and run configuration (`rcfg_`/`gcfg_`/`scfg_`), R1-R3 retrieval scoring over blind pools, R0-R3 generation conditions with replay parity, pinned NLI and Selene judges, the safety suite and poisoned-fixture worker, citation and KG audits, agreement tables, label-provenance declarations. Evaluation only; the API process never imports it |
| `generation/cli.py` | no | Operator CLI `status`, `route`, `check`, `smoke`, `replay`, `fp-report` (Phase 13) |

The Phase 11 rows above all live under `wsi_ai.knowledge` (plus `wsi_ai.text.normalize`); every module is
torch-free at import (subprocess-tested), and the ★-marked API-safe set (stdlib, pydantic and PyYAML only)
is what Phase 14 may import into FastAPI. The Phase 12 rows live under `wsi_ai.retrieval` plus the
top-level `wsi_ai.evidence_io` and `wsi_ai.evaluation.gold`; every retrieval, evidence-io and gold module is
torch-free at import (subprocess-tested), `qdrant_client` is imported only inside `QdrantMemoryStore.__init__`
and `networkx` only inside `kg_runtime.load_kg`, and the ★-marked `evidence_io` (stdlib only) is what
Phases 13/14 import without importing `wsi_ai.retrieval`.

### 2.4 Frontend (`src/frontend/src/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| App and routes | `App.tsx`, `routes.ts` | Phase 22: `/` library, `/slides/:slideId` viewer and Analyze, `/slides/:slideId/analysis` (Advanced: the manual controls), `/slides/:slideId/results` (summary) with `/heatmap`, `/assistant`, `/report` and `/model`; `?model=` holds the chosen model. One route pattern serves every view, so a view change never remounts the viewer |
| Pages | `pages/{LibraryPage,SlideWorkspace,NotFoundPage}.tsx` | Slide list; the per-slide workspace (mounted with `key={slideId}`, holds the Phase 2/3/10 shared state); unknown slide or address |
| Header and theme | `components/{AppHeader,ThemeToggle}.tsx`, `theme.ts`, `styles/fonts.css` | Light by default, dark on request (`wsi.theme`); colours are tokens in `styles/global.css`; Be Vietnam Pro (SIL OFL 1.1) is bundled, no CDN |
| API client | `services/api.ts` | Typed fetch wrappers for Phases 1–3 |
| WSIViewer | `features/wsi-viewer/` | Single OSD viewer: tiles, tissue overlay, ROI, patch grid |
| ProcessingPanel | `features/processing/` | Tissue detection, ROI, grid preview, Extract & Save |
| AnalysisPanel | `features/analysis/` | Patch data → features → model → prediction; job progress; unavailable states; Phase 7: calibrated model confidence, scope line, model-card line |
| SlideBrowser / MetadataPanel / StatusBar | `features/*`, `components/` | Slide cards (thumbnail, analysis state, search; refreshed every 5 s while a slide is being analysed), metadata, status |
| Upload / sign-in | `features/upload/`, `features/auth/` | Phase 23: `UploadProvider` keeps one upload running across pages, `UploadPanel` shows it in the library; `AuthGate` shows `LoginPage` when the server asks for a sign-in or a session ends |
| Tabs | `components/Tabs.tsx` | Phase 10: WAI-ARIA right-column tabs (Analyze, Results, Advanced; their ids stay `processing`, `screening` and `analysis`), controlled by the URL since Phase 22, panels always mounted; test ids `right-tab-<id>` and `right-panel-<id>` |
| i18n | `i18n/` | Phase 10: in-house typed catalogue (`en.ts` defines `MessageKey`, `vi.ts` must match), `I18nProvider` (allowlisted `wsi.lang`, runtime `<html lang>`), `format.ts` (`formatPercent`, `formatNumber`), `safetyTexts.ts` (`useSafetyTexts`), `review.ts` (`VI_REVIEW`, hard-coded UNVERIFIED), `LanguageToggle`, `LanguageReviewNotice` |
| Screening | `features/screening/` | Phase 10, split into five sections in Phase 22: `ScreeningTab` shows the non-diagnostic and synthetic banners above every section: Summary (`ScreeningOutput`), Heatmap (`OverviewThumbs`, `HeatmapControls`, `TopPatchGallery`), Assistant (`assistantSlot`), Report (`reportSlot`) and Model (`ModelCard`, `AboutData`), `deriveScreeningState` (every row of the state matrix), the keyed data hooks and `useHeatmap` (off by default, resets per inference); `pages/SlideWorkspace.tsx` passes `AssistantSection` and `ReportSection` in |
| Assistant status | `features/assistant/`, `services/assistantApi.ts` | Phase 14: `types.ts` (1:1 `assistant-status/1` mirror, the Phase 15 seam), pure `statusModel.ts`, `AssistantStatusPanel` (5 s visible-only polling, verbatim backend text, caution bar, busy line, admin `<details>`), `getAssistantStatus` over the shared `jsonOrThrow`/`ApiError` |
| Heatmap layer | `features/wsi-viewer/heatmapLayer.ts` | Phase 10: pure geometry (viewport to cell rectangle, O(1) hover, culling, focus expansion); `WSIViewer` draws the server-rendered PNG as one sub-rectangle `drawImage` and redraws on every `update-viewport` (ADR-43) |
| Held-out block | `features/screening/HeldOutBlock.tsx`, `heldOut.ts` | Phase 16: the typed, defensive view of the model card's `held_out_test` block (label, counts, intervals) inside the ModelCard |
| Assistant section | `features/assistant/AssistantSection.tsx` | Phase 15, split in Phase 22: `AssistantSection` (status panel, insight, follow-up chat, licences) and `ReportSection` (PDF report); `AssistantProvider` above both owns the one status poll and the conflict flags they share |
| Insight and Q&A | `features/assistant/{InsightPanel,QAChat,QuestionInput,SuggestedQuestions}.tsx`, `useInsight.ts`, `useConversation.ts`, `usePoll.ts`, `services/assistantApi.ts` | Start or read an insight, ask follow-ups (NFC character counter, suggested questions that fill but do not send), delete a conversation; non-overlapping 1 s polling that stops on a terminal status |
| Answer rendering | `features/assistant/{AnswerRenderer,CitationChip,SourcesList,EvidenceDrawer,OutcomeBadge}.tsx`, `answerModel.ts`, `parseAnswer.ts` | The `answer/1.0` contract as React text nodes plus citation chips (no HTML string, no markdown renderer), numbered sources, a non-modal evidence drawer, backend-owned outcome-badge text, emergency block first |
| Report | `features/assistant/ReportPanel.tsx` | Create, poll, download and delete the PDF report; newest-first history for the selected inference |
| Availability, texts, ids | `features/assistant/{availability,texts,ids,statusModel}.ts` | The ranked availability reasons read verbatim from the status, the backend-text lookup, and `^prefix_[0-9a-f]{16}$` id guards that throw before any fetch |
| Licences | `features/assistant/AboutLicences.tsx` | Source-attribution statements from the backend `report_ui` text set; nothing is composed in the UI |

## 3. Data flows

Numbers 3.1 to 3.8 are the vision pipeline from slide to evaluated model, 3.9 and 3.10 the knowledge side, 3.11 the GPU rule every
heavy flow follows, 3.12 to 3.13 the assistant and the report, 3.14 the evaluation harness and 3.15 the coordinate convention.

### 3.1 Feature extraction (Phase 3)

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

### 3.2 Prediction (Phase 3)

```
POST /api/slides/{id}/predict {extraction_id, model_id}
 → registry contract (404 model_unavailable if none) → patch-definition + encoder checks
   (422 incompatible_model) → feature_id → inference_id (deterministic)
 → stored result? 200 completed : 202 job
Worker: run_slide_inference → cache hit or extract → MILPredictor (full bag, chunked)
 → data/processed/<slide_id>/inference/<inference_id>/{result.json, attention.h5}
```

### 3.3 Multi-part prediction (Phase 9)

A checkpoint contract lists one encoder (format 1.0, and every Phase 7 V0) or several (format 1.1, `dual_path_abmil`). Both go through
the same per-part path; the Phase 3 flow above is its one-part case. Decision: ADR-40.

```
POST /api/slides/{id}/predict {extraction_id, model_id}
 → AnalysisService: registry contract → for each part k of contract.encoders (a 1.0 contract is one part):
     installed weights sha256 and preprocessing fingerprint against encoders[k] (409 encoder_unavailable / 422 incompatible_model,
     message prefixed "part k (role): " only when there are two or more parts) → feature_id_k (torch-free)
 → bag_feature_key(feature_ids) → inference_id    (one part: the feature id itself; several: ids joined by "+", contract order)
 → stored result? 200 completed : ONE inference job, dedup_key = inference_id, spec.feature_ids informational, feature_id = part 0
Worker: run_slide_inference
 → per part: spec, availability and licence, weights sha, fingerprint, cache lookup
 → missing parts only: one extract_features_multi pass (a one-part contract keeps extract_features)
     (a multi-part contract with a legacy PIL-resize spec: encoder_unavailable before any encoder load or patch read)
 → validate_parts over all part manifests: one slide version, extraction id, manifest fingerprint, patch count;
     each part checked against its own contract entry (never the legacy single `encoder`)
 → bag = np.concatenate(parts, axis=1) in contract order (row counts asserted equal to the manifest)
 → MILPredictor.predict(return_contributions=True, return_instance_stats=True): full bag, exact chunked pooling
 → Phase 7 calibrated fields from contract.calibration → atomic write of result.json 1.1.0 + attention.h5 1.1
```

- **Dual-path model.** `DualPathABMIL` fuses the two parts per patch inside the ABMIL instance encoder, so chunked inference
  stays exact (see 3.7).
- **What stays one-part.** A one-part contract keeps `extract_features` on a cache miss (which itself delegates to the Phase 8
  read-once path for an encoder that resizes on the GPU), its `bag_feature_key` equals its `feature_cache_id`, and its
  inference id differs from the pre-Phase-9 id only through the version bump.
- **Model list and UI.** `GET /api/models` entries gain `fusion`, `deployed`, `refit_note` and `calibration_note`; `deployed` is
  true only for a model whose valid model card says `deployment.status == "deployed"` (newest `created_at` wins among
  several claims). The AnalysisPanel selects the deployed model by default, an explicit selection always wins, a multi-part
  result shows its encoder ids joined by " + " and a `Pipeline {version}` line, and the card qualifiers sit in a collapsed
  "About these numbers" element. No `best` or `validated` wording is added.
- **No new route, error code or `WSI_*` setting.** The API process still never imports PyTorch or timm (tested with a dual-path
  contract and a 1.1.0 result).

### 3.4 Read-once multi-encoder extraction (Phase 8)

One `feature_extraction` job can write the caches of up to four encoders from a single pass over the patches.
The expensive part is reading and decoding the slide, so it is done once and shared.

```
POST /api/slides/{id}/features/extract {extraction_id, encoder_ids: [e1, e2, e3]}
 → AnalysisService: validate every id, feature_id per encoder (torch-free), cache hit per encoder
 → all hit? 200 completed
 → else ONE job, dedup_key = feature_job_key(missing feature ids), spec carries the missing encoders only
Worker main(): gpu_session (lease → Ollama unload → 2 GiB headroom check)  → run_feature_extraction_job
 → resolve specs/availability/identities for all ids BEFORE loading any network (spec feature_ids must match)
 → every part hit? return, no device work     (CPU-only host + timm encoder: refused, never silent)
 → load only the missing encoders → extract_features_multi:
     raw uint8 DataLoader (ManifestPatchDataset raw=True: the exact Phase 2 pixels)
     per batch: ONE host-to-device copy
       → preprocess ONCE per distinct preprocessing fingerprint
         (ConvNeXtV2 and Swin share one: 224-px bicubic antialiased GPU resize, no crop; ResNet-50 has its own)
       → per encoder, resilient encode (OOM batch split per encoder) with that encoder's own precision
       → writer_i.write_batch(rows, embeddings)
     all writers finalize → publish in INPUT order → job completed
 → finally: encoders deleted, CUDA memory released
```

- **Order and failure semantics.** An error in the loop or in any `finalize` aborts every writer and nothing is
  published. Publishing starts only after all writers are finalized and runs in input order. If the process
  dies between two publishes, the result is complete, independently valid caches plus `.tmp-*` leftovers, and a
  rerun cache-hits the finished ones. A busy writer lock raises `FeatureCacheBusyError` and aborts all writers.
- **Progress** is reported in patch units: `("loading_encoder", 0, patch_count)` once, then
  `("feature_extraction", done, patch_count)` where `done` counts patches that all missing encoders have embedded.
  The panel therefore needs no change.
- **Runtime block per cache** keeps the Phase 3 keys. Per-encoder: `precision`, `oom_events`,
  `smallest_batch_used`, `encode_seconds`. Pass-wide: `runtime_seconds`, `patches_per_second`,
  `main_process_wait_for_data_seconds`, `peak_gpu_memory_allocated_bytes`, `process_peak_rss_bytes`, `software`,
  plus `multi_encoder_pass {pass_id, written_encoder_ids, cache_hit_encoder_ids, shared_read, rows_loaded,
  preprocess_seconds}`. **`process_peak_rss_bytes` is the main process only** (`RUSAGE_SELF`): DataLoader workers
  are not counted. Process-tree memory comes from `runtime.memory.ProcessTreeMemorySampler` and is what the
  benchmark records; no RAM decision uses the extractor value.
- **Single-encoder compatibility.** `extract_features` delegates to `extract_features_multi([encoder])` when the
  encoder resizes on the GPU; otherwise its body is unchanged, so Phase 3 behaviour, feature ids and the
  single-encoder inference path are identical. The ResNet-50 feature id produced by the multi path equals the
  pre-Phase-8 id (REAL-VERIFIED on the CMU-1 role slide, see `docs/phase8-report.md`).
- **Composite job and cache hits.** The job covers the missing parts only. A request whose ResNet-50 cache already
  exists therefore creates one job for the other two encoders, and the submit response already carries the
  existing cache in `caches`. A repeat request, or a superset whose extra parts are cached, maps to the same job
  key; overlapping but different sets create separate jobs, which is safe because one GPU job runs at a time and
  the later job cache-hits.

#### The encoders (Phase 8)

| Encoder id | Library | Dim | Licence | Preprocessing |
|------------|---------|----:|---------|---------------|
| `resnet50_trunc_imagenet` | torchvision | 1024 | BSD-3-Clause | Phase 2 patch size, no resize (stays at 256 px) |
| `convnextv2_tiny_in22k_imagenet` | timm | 768 | CC-BY-NC-4.0, acceptance required | 256→224 bicubic, antialias, on the GPU, no crop (about 0.571 µm/px) |
| `swin_tiny_in22k_imagenet` | timm | 768 | MIT | same 224-px recipe as ConvNeXtV2 (shared fingerprint) |

- **Licence gate.** CC-BY-NC-4.0 weights are unavailable until the acceptance is recorded: the CLI refuses to
  download or accept unless `--accept-license` equals the spec's licence id, and the record
  `LICENSE_ACCEPTED.json` is bound to the weights sha256 (a changed file invalidates it). The restriction
  (non-commercial use only) propagates to every checkpoint trained on ConvNeXtV2 features.
- **Weights** load offline from the pinned local `model.safetensors` (`HF_HUB_OFFLINE` is set in code, not via a
  `WSI_*` setting). Embeddings are global-average-pooled (GAP) frozen ImageNet features, not pathology
  foundation-model features.
- **Precision.** Both timm encoders run fp16 autocast, decided on 256 real rows (min cosine against fp32 above
  0.9999); each encoder carries its own precision inside the shared pass.

### 3.5 Explainability and screening (Phase 10)

Phase 10 adds the read-only output side of an inference: an attention heatmap, a top-k patch gallery, a screening payload
(model-predicted subtype, class list, scope statement, model confidence, model card) and the EN/VI chrome around them. It adds
no job type, no model and no `INFERENCE_PIPELINE_VERSION` change; everything is computed from the stored `result.json`,
`attention.h5` and the Phase 2 manifest. Decisions: ADR-43 (heatmap rendering), ADR-44 (safety texts and i18n) and ADR-45
(the attention sanity-check protocol and the wording rule). The attention is a model-internal weight: every heatmap surface
says "association, not localisation", and nothing here states that a region is a tumour.

#### Data flow

```
GET /api/inference/{id}/<route>?...
 → AnalysisService.require_fresh_inference(id)      FIRST statement of every handler, before any parameter handling,
     id pattern → locate (memo, job store, directory scan) → hide synthetic → resolve slide     cache lookup or If-None-Match compare
     → slide file version == result.slide_version (else 409 stale_inference) → extraction id pattern
 → ExplainabilityService / ScreeningService: validate layer and parameters → compute the ETag
     → If-None-Match equals it? 304 (only ever for an inference that is fresh right now)
     → ByteLRU hit? bytes : build (attention.h5 via the single reader, manifest, grid_from_manifest, check_alignment) → cache → 200
```

- **Torch-free API.** Rendering uses `wsi_ai.visualization` (numpy, Pillow, cv2) and the single `attention.h5` reader; the import
  guard `test_api_process_does_not_import_torch` GETs every route above on a seeded synthetic inference and also asserts that
  `transformers` is absent. Attention probes (`inference/attention_probes.py`) are torch code for workers and experiments only.
- **Render caches.** Immutable `bytes` are keyed by `(inference_id, kind, validated parameters, renderer version)` and sized by
  `WSI_EXPLAIN_CACHE_BYTES`. Keys are built only from parameters that already passed validation, so a caller cannot grow a cache
  with arbitrary keys. The cells route caches the raw and the gzip body as two entries.
- **Slide handle sharing.** Overview and patch reads use the explainability reader handle (`SlideManager.lease_reader`), a second
  bounded pool with its own OpenSlide handle and its own lock, opened without the shared `OpenSlideCache`; they never hold a tile
  lock, so a cold read cannot delay a tile. The render caches are re-checked under the reader lock and filled before it is released,
  so concurrent cold requests for one key read the slide once. `experiments/benchmarks/heatmap_overhead.py` is the gate that
  measures whether heatmap traffic slows tile serving (its outcome is recorded in the measurement files and the Phase 10
  verification record, not here).
- **Why images may use `max-age=3600`.** The UI always revalidates the `no-cache` screening and summary JSON first, and a 409
  `stale_inference` there hides the heatmap before any image URL is requested; `attention.h5` and `result.json` are immutable
  per `inference_id` (ADR-43).

#### Frontend

- **Tabs.** The right column has three tabs: Analyze (`AnalyzeCard` and the slide metadata), Results and Advanced (stepper, `ProcessingPanel`, `AnalysisPanel`). `AnalysisPanel`
  lifts its selection through a deduplicated `onSelectionChange` and keeps the only polling loop; the Screening tab reads that
  selection and never polls on its own.
- **State matrix.** `deriveScreeningState` maps the selection and the requests onto exactly one row: `texts_unavailable`,
  `no_slide`, `loading`, `load_error`, `stale`, `no_patch_data`, `no_model`, `inference_running`, `no_inference`,
  `screening_error`, `ready`. A predicted subtype, a confidence or a heatmap exists only in `ready`. The non-diagnostic banner
  is rendered in every row (a loading or unavailable fallback text keeps it present).
- **Heatmap layer.** The viewer draws the PNG as one smoothing-free sub-rectangle `drawImage` into the overlay canvas, keeps its
  DOM overlays (top-k outlines) keyed, culls the patch grid honestly, and redraws on every `update-viewport` with the current
  props and `current = true` conversions. The heatmap prop reaches the viewer only when every safety precondition holds
  (enabled, image decoded, state `ready`, summary present, a non-empty `heatmap_caption` text), and the HUD caption stays on
  screen with it, also when another tab is shown.
- **i18n.** `en.ts` is the typed source catalogue, `vi.ts` must have the same keys, every backend text comes from
  `/assistant/safety-texts`, and every probability goes through `formatPercent` (rules in `docs/DEV_GUIDE.md`).

### 3.6 Baseline training chain (Phase 7)

The V0 baseline (ABMIL on frozen `resnet50_trunc_imagenet` features) is trained and cross-validated on the
TCGA-NSCLC cohort without touching its held-out test set (that set is accessed once, in 3.8). Decisions: ADR-36 (the CV runner and its
pre-registration) and ADR-37 (calibration, the confidence contract and the model card). The commands in order are the
runbook in `experiments/README.md`; the exit-code table every CLI shares is in `docs/DEV_GUIDE.md`.

**Torch-free modules** (importable without PyTorch, each covered by a no-torch import test):
`wsi_ai.datasets.cohort_batch`, `wsi_ai.tasks.cv_freeze`, `wsi_ai.evaluation.cv_analysis`,
`wsi_ai.evaluation.bias`, `wsi_ai.evaluation.refit_rule`, the Phase 7 additions of `wsi_ai.evaluation.protocol`, `wsi_ai.models.model_card`, and
`wsi_ai.inference.results` (`model_confidence`, `format_confidence_percent`). **Torch modules:**
`wsi_ai.training.runner` (`CVContext`, `CVUnitSpec`, `run_cv_unit` for one cross-validation fold, `run_refit` for the
final fit; both make exactly one `run_training` call and acquire no lease). Hardening that shipped with the phase:
`run_training` refuses patient-level overlap between its sets, maps non-finite probabilities to
`TrainingDivergedError`, and takes an optional `calibration` block; `wsi_ai.privacy` fails closed on a type it cannot
scan; `run_manifest` scrubs absolute paths out of the recorded command.

**CLIs** (all under `experiments/`, all taking their paths from `WSI_*` or the repository root):

| CLI | Reads | Writes | Notes |
|-----|-------|--------|-------|
| `prepare_features.py` | task config, label CSV, `slides_qc.csv`, slides | `prepare-report/1.0`, feature caches, run manifest; with `--pilot` the committed `bench-tcga-prepare/1.0`; with `--extractions-out` `cohort_extractions_v1.json` | `--preflight`, `--worker-trial-of`; one `gpu_session`; a coded row per slide; exit 1 if a slide failed |
| `freeze_cv_split.py` | protocol, extraction registry | `cv_split_v1.json` + `.sha256`, `freeze_split` run manifest | writes once (exit 3 on overwrite), `--verify` byte-compares; Phase 9: `--grouping patient --purpose sensitivity --primary-split <primary>` writes `cv_split_patient_v1.json` |
| `run_cv.py` | frozen split, pinned features, protocol, V0 config | `--pilot-g`: `pilot_g.json`; `--record-pilot-g`: protocol v2 + shared-hparams file; `--record-refit-rule <CV run>`: protocol v3 (the refit rule and guard, one amendment; the CV run is only read); default: a `cv_v0` run | `--preflight`, `--check-protocol`, `--resume`; one lease per invocation; a complete run calls `analyze_cv` in process |
| `analyze_cv.py` | a complete CV run, `slides_qc.csv` | `cv/summary.json`, `calibration/`, `bias/`, `REPORT.md` | idempotent, CPU only |
| `refit_model.py` | a complete CV run, protocol v3 | `refit_v0` run: `report.json`, `run_manifest.json`, calibrated checkpoint 1.1 | one `gpu_session(purpose="refit")`; refused (exit 2) under a protocol without the v3 rule; trains E epochs, keeps the final weights, then the chance-level guard judges them: exit 9 (`refit_uninformative`, manifest status `refused_uninformative`) keeps the run as evidence and it is never registrable; manifest status is `finalizing` until the lock comparison, the guard and the scan pass, then `completed` (or `refused_test_lock` / `refused_test_ids`, exit 4) |
| `register_model.py` | checkpoint, CV run, refit run | the registry entry with `model_card.json` | `--dry-run` runs every check and prints the card as JSON without writing; exit 7 invalid card or inputs, or an unregistrable refit (no recomputable guard pass, pre-v3 rule, a recorded held-out access, a temperature at its bound), exit 8 shortcut review; Phase 9: `--ablation-run RUN` reads `stats/comparisons.json` into the `model-card/1.1` ablation block, `--deployed` is accepted only for the protocol's `deployed_variant` (exit 2 otherwise, exit 3 on a protocol sha mismatch), nested run references are accepted |
| `run_ablation.py` | tracked `ablation_table5.yaml`, frozen protocol v3, the primary split (and the patient split), the three pinned feature caches, the registered V0 | an ablation run directory (layout in 3.7), `refit/frozen_set.json` | `--preflight`, `--dry-run`, `--estimate`, `--stage cv`, `analyze`, `sensitivity`, `refit`, `freeze`; `--stage all` is preflight only; one GPU lease per invocation; exit 9 `refit_uninformative` is a designed stop |
| `stats_compare.py` | an analysed ablation run | `stats/comparisons.json`, `stats/table5.json`, with `--render-report` `REPORT.md` | only aggregates and delegates to `wsi_ai.evaluation.stats` and `wording`; `--allow-partial` writes `complete: false` and a PARTIAL banner |
| `verify_inference.py` | one stored inference | one JSON verification report on stdout | `--inference-id`, optional `--processed-dir` and `--slide-id`; exit 0 ok, 1 failed, not found or ambiguous, 2 invalid id or path |

**Data flow of the V0 chain:**

```
prepare_features.py (GPU)      → feature caches + prepare report + cohort_extractions_v1.json (one pin per slide)
write_frozen_v1 (in place)     → eval_protocol.yaml v1 (frozen, committed)
freeze_cv_split.py             → cv_split_v1.json (15 outer folds, inner splits, refit split, test set, pins)
run_cv.py --pilot-g            → pilot_g.json (V0 × lr grid × repeat 0) → --record-pilot-g → protocol v2 + shared hparams
run_cv.py                      → 15 units → out-of-fold rows (patient_key only) → analyze_cv (in process)
                                 → cv/summary.json, calibration/temperature.json, bias/*.json, REPORT.md
run_cv.py --record-refit-rule  → protocol v3 (fixed-epoch refit rule + chance-level guard; user commits it with ADR-38)
refit_model.py                 → E epochs (lower median of the CV units' best epochs), constant shared lr, no early
                                 stopping, final weights; guard on the final weights (exit 9 refuses, run kept as
                                 evidence); pooled-OOF temperature T into checkpoint contract 1.1
register_model.py [--dry-run]  → (dry run: the card on stdout, nothing written) models/<model_id>/{checkpoint.json, model_weights.pt, model_card.json}
backend /api/models            → ModelInfo card summary;  worker → result.json (calibrated fields)
```

**Artifacts** (what is committed and what is not):

| Artifact | Where | Git |
|----------|-------|-----|
| Frozen protocol v1, then v2 (`eval_protocol.yaml`), V0 config, `tcga_nsclc_shared_hparams.yaml` | `experiments/configs/` | committed by the user, in three commits (v1; the split pin; v2 with the shared hparams) |
| Pilot measurement `tcga_resnet_pilot.json` (role labels `pilot_01` to `pilot_10`, no ids) | `experiments/benchmarks/` | committed, scanned by the hygiene test |
| `prepare_report.json` (role to slide map for the pilot), `run_manifest.json` | `experiments/runs/<run>/` | git-ignored |
| `cohort_extractions_v1.json`, `cv_split_v1.json` (+ `.sha256` sidecars) | `data/splits/<task_id>/` | git-ignored (they carry internal ids) |
| Pilot-G run: `pilot_g.json`, `pilot_g/lr{i}/fold_{k}_rep_0/` | `experiments/runs/<run>/` | git-ignored; never a `REPORT.md` |
| CV run: `cv/fold_{k}_rep_{r}/{report.json, oof.jsonl, checkpoint/}`, `cv/oof_predictions.jsonl`, `cv/summary.json`, `cv/reproducibility.json`, `calibration/{temperature,oof_reliability}.json`, `bias/{site_probe,scanner_probe,confounder_baselines,strata}.json`, `REPORT.md`, byte copies of the config and protocol (no copy of the split) | `experiments/runs/<run>/` | git-ignored |
| Refit run: `report.json` (`metrics.test` is `{status: locked}`; `refit_rule`, `refit_guard`), `run_manifest.json` (same two blocks; kept as evidence with status `refused_uninformative` after exit 9), `checkpoint/<model_id>/` | `experiments/runs/<run>/` | git-ignored |
| Registered model and its `model_card.json` (`model-card/1.0`, bound to the weights sha; `checkpoint.json` stays unchanged) | `data/models/checkpoints/<model_id>/` | git-ignored |

Every run directory is scanned at the end for test slide ids, barcodes and GDC ids (exit 4 on a finding), and every
JSON written for a public surface goes through `wsi_ai.privacy` (registry profile for git-ignored files, committed
profile for measurement JSON). The held-out lock stays keyed by `test_set_sha256` (the hash of the test slide ids,
ADR-33); the split file's sha is provenance only.

**The confidence contract (D-32, D-36).** A checkpoint whose contract carries a temperature makes
`run_slide_inference` write two optional keys next to the raw probabilities of `result.json`: `calibration`
(`{method, temperature, source}`) and `calibrated_class_probabilities` (`softmax(logits / T)`); both are `null`
without calibration. Raw probabilities, the argmax, `inference_id` and `INFERENCE_PIPELINE_VERSION` are unchanged, and
no key or field is named `calibrated`. `wsi_ai.inference.results.model_confidence(result)` returns
`(value, is_calibrated)` and is the only place that decides whether a result is calibrated; the frontend mirrors it in
`modelConfidence` (`services/api.ts`) and never inspects the calibration fields itself.
`format_confidence_percent(value, lang)` is the one display rule for a confidence (exact-binary round half up at one
decimal, a comma in Vietnamese, `0.0%` for negative zero); its test rows live in the shared case file
`src/ai/tests/fixtures/confidence_format_cases.json` (`confidence-format-cases/1.0`), which the Python tests read now
and the Phase 10, 13, 15 and 17 consumers read later. The Phase 7 AnalysisPanel adds no TypeScript formatter.

**API fields** (no new route). `GET /api/models` entries gain, from a valid current `model_card.json` only (all `null`
without one): `variant`, `honesty_level`, `held_out_test_status` (`not_yet_evaluated` or `evaluated`), `cv_estimate`
(`{metric, mean, ci95, label}`, always a model-selection estimate), `calibration_method` and `scope_statement`. The raw
card is never served. `InferenceResult` gains `calibration` and `calibrated_class_probabilities` and passes legacy
results through as `null`. The API process still never imports PyTorch (tested).

### 3.7 Dual-path model and ablation (Phase 9)

The dual-path fusion model (`dual_path_abmil`, ADR-41) and the pre-registered Table-5 ablation over six variants (ADR-42) are
implemented, tested on clearly synthetic fixtures and run on the real cohort. This section describes mechanics, not results: a
real run records its numbers in its own run directory and in the registered model cards, and every cross-validation figure is a
model-selection estimate on the development set (the held-out test set is evaluated once, in 3.8). The commands in order are the runbook in `experiments/README.md`.

#### The dual-path model

```
bag [N, d_cnn + d_transformer]  (contract encoder order == branch_roles order, split by branch_dims)
 per patch, per branch b:  u_b = Dropout(GELU(Linear_b(LayerNorm_b(x_b))))                 768 -> 256
 u = concat(u_b)                                                                             512 for two branches
 fusion:  concat                    v = u                                                    V1, V2 (one branch), V3
          concat_channel_attention  g = sigmoid(W2 ReLU(W1 u)),  v = u * g   (r = 16)        V4
          concat_residual_mlp       v = u + W2 ReLU(W1 u)                                    V5, parameter-matched to V4
 h_i = Dropout(ReLU(Linear(v)))                                                              512 -> 256
 gated attention (256 -> 128) -> z = sum a_i h_i -> logits = Linear(z)
```

| Variant | Table-5 row | Branches (role: encoder) | Fusion | Parameters |
|---------|-------------|--------------------------|--------|-----------:|
| V0 | baseline (`abmil`) | resnet50_trunc_imagenet | none | 328,835 |
| V1 | single CNN | cnn: convnextv2_tiny_in22k_imagenet | concat | 330,627 |
| V2 | single transformer | transformer: swin_tiny_in22k_imagenet | concat | 330,627 |
| V3 | dual, concatenation only | cnn + transformer | concat | 594,563 |
| V4 | dual + channel attention | cnn + transformer | concat_channel_attention (r = 16) | 627,875 |
| V5 | parameter-matched control | cnn + transformer | concat_residual_mlp (r = 16) | 627,875 |

V6 (late channel attention) is accepted by the contract validator's enum but refused at build time, and V7 is not implemented; both
are optional in FUS-01. The fusion sits inside the ABMIL instance encoder, so the chunked two-pass pooling, the exact class
contributions and the per-branch channel-gate statistics are inherited from `ABMIL` rather than re-implemented. The default
instance encoder is unchanged, so V0's state-dict keys and every 1.0 checkpoint load as before. Checkpoint format 1.1 with this
architecture lists one `encoders[]` entry per branch in role order (with licence), a `model_config` that carries `fusion`,
`fusion_scope`, `branch_roles` and `branch_dims`, and a `training.ablation` block; `GET /api/models` shows `fusion`. A
dual-path contract validates without importing torch.

Training runs only through the Phase 5 runner: `runner.variant_context(base, ...)` derives one context per variant from one base
context (architecture, selectors, encoder roles, model overrides; `in_dim` and `num_classes` are never configured and the branch
dimensions come from `runner.selector_dims` on the pinned caches), and `run_cv_unit` and `run_refit` each make exactly one
`run_training` call. Only ConvNeXtV2-T (CC-BY-NC-4.0) and Swin-T (MIT) branches exist, so V1, V3, V4 and V5 carry the
non-commercial restriction.

#### The ablation commands and what each one writes

```
freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split <primary>
                                → cv_split_patient_v1.json (+ .sha256); its sha is pinned in ablation_table5.yaml and committed BEFORE preflight
run_ablation.py --preflight     → one JSON checklist (D-02 items a to j): protocol, split and split config, shared hparams, training recipe, the
                                  three feature caches on the pinned extraction for every development slide, encoder availability, the registered V0,
                                  the test-lock count (read under test_set_sha256), pipeline 1.1.0 (refit, freeze), the patient split
run_ablation.py --estimate      → device decision (one V4 unit timed on cpu and cuda), V4 r0f0 kept as a real unit, estimate.json, run_manifest.overrides
run_ablation.py --stage cv      → variants/V0..V5/ (15 units each: repeat, fold, variant order), run_manifest.json
run_ablation.py --stage analyze → analyze_cv per variant (probes only for V0 and V4), stats/v0_reproducibility.json, then stats_compare:
                                  stats/comparisons.json, stats/table5.json, REPORT.md
run_ablation.py --stage sensitivity → sensitivity/V0 and sensitivity/V4 on the patient split, sensitivity/site_effect.json, REPORT.md section
run_ablation.py --stage refit   → refit/V1..V5/ (protocol-v3 rule per variant; exit 9 stops the stage, evidence kept)
register_model.py --ablation-run <run> [--deployed]   (one explicit user step per variant)
run_ablation.py --stage freeze  → refit/frozen_set.json (+ .sha256), after the registrations
verify_inference.py             → a stored inference of a registered variant, checked against its artifacts
```

Exit codes (the shared table in `docs/DEV_GUIDE.md`, one JSON line `{error, reason, message}` on stderr): 2 `config_invalid`,
`protocol_uncommitted`, `run_dir_outside_runs`, `budget_exceeded`; 3 `split_sha_mismatch`, `split_config_mismatch`,
`test_set_sha_mismatch`, `pin_sha_mismatch`, `protocol_sha_mismatch`, `amendment_failed`, `legacy_lock_key`, `frozen_set_mismatch`;
4 `test_lock_count_nonzero` (or a test id found in a run file); 5 `gpu_busy`; 6 `missing_features`, `misaligned_features`; 9
`refit_uninformative`; 1 a diverged unit (the run continues and records it).

#### Ablation run layout

```
experiments/runs/<YYYYMMDD-HHMM>_ablation_<config-sha8>/                 git-ignored
  config.yaml  eval_protocol.yaml  run_manifest.json  [estimate.json]    run_manifest: inputs{cv_split, cohort_extractions, patient_split,
                                                                         eval_protocol, shared_hparams: path + sha256}, overrides, deviations[],
                                                                         lease, v0_reference, test_lock, test_ids_absent; split files are never copied
  variants/<V>/                      V0..V5; the Phase 7 CV run layout, accepted unchanged by analyze_cv, refit and register_model
    config.yaml  eval_protocol.yaml  run_manifest.json
    cv/{fold_{k}_rep_{r}/{report.json, checkpoint/}, oof_predictions.jsonl, summary.json}
    calibration/{temperature.json, oof_reliability.json}   bias/{strata.json[, site_probe.json, scanner_probe.json]}
  stats/{comparisons.json, table5.json, v0_reproducibility.json}
  sensitivity/<V>/                   V0 and V4, the same layout as variants/<V>
  sensitivity/site_effect.json
  refit/<V>/{run_manifest.json, report.json, checkpoint/<model_id>/}     V1..V5
  refit/frozen_set.json, refit/frozen_set.json.sha256
  REPORT.md                          generated from the JSON files only
```

| File | Schema | Content |
|------|--------|---------|
| `stats/comparisons.json` | `ablation-comparisons/1.0` | `run_id`, `protocol_sha256`, `cv_split_sha256`, `honesty_level`, `estimate_label`, `test_access_count`, `alpha`, `J`, `n_ratio`, `tie_tolerance`, `h2_comparator`, `detectable_delta_note`, `complete`, and `comparisons[]` for H1 to H3 (confirmatory) and X1, X2 (descriptive): paired mean delta, SD, corrected 95 % CI, t, df, raw and Holm p, `d_z`, wins/ties/losses, `conclusion_code`, `wording`, co-reported metrics and the labelled `paper_style` block |
| `stats/table5.json` | `ablation-table5/1.0` | one row per variant (architecture, encoders, licences, fusion, parameter count, mean, SD and corrected CI of five metrics, pooled out-of-fold ROC-AUC per repeat, temperature, median best epoch, median unit seconds), `complete`, a PARTIAL banner when incomplete, and the paper reference labelled not comparable |
| `sensitivity/site_effect.json` | `site-effect/1.0` | per variant and scheme (`site_preserved`, `patient_grouped`): unit ROC-AUC mean and SD, pooled out-of-fold ROC-AUC per repeat with patient-cluster bootstrap CI; `gap` = patient-grouped minus site-preserved (unit mean and pooled); `interpretation_code`; both split shas; the label "descriptive sensitivity analysis; partitions differ; no paired test". No p-value |
| `refit/frozen_set.json` | `refit-set/1.0` | `task_id`, `cv_split_sha256` (provenance), `test_set_sha256` (the lock key), `eval_protocol_sha256`, `ablation_run_id`, `created_at` (the newest refit manifest, not the wall clock), `deployed_variant`, `deployed_model_id`, `frozen: true` and `variants`: per V0..V5 `model_id`, `weights_sha256`, `contract_sha256`, `temperature`, `source` (`registered_phase7` for V0, `registered_phase9` for V1 to V5), `checkpoint_ref: registry:<model_id>` and, for V1 to V5, `refit_run_ref: run:refit/<V>`. No absolute path; a pure function of its inputs |
| `cv_split_patient_v1.json` | `cv-split/1.0` | the patient-grouped sensitivity split (15 folds, one refit split, the same held-out set as the primary), `extra.purpose = sensitivity`, `primary_split_sha256`, `cohort_extractions_sha256`, `extraction_ids`; slides by `slide_id`, patients only as `patient_key`; lives next to `cv_split_v1.json` under `data/splits/<task_id>/` |

The frozen set is the Phase 16 input and every member is a registered checkpoint. `deployed_variant` is read from the frozen protocol
(`deployed_variant`), never from a result. The held-out lock stays keyed by `test_set_sha256`; the freeze re-reads its count (exit 4
when not 0). A model-card summary reaches the API as before, so a registered ablation member appears in `GET /api/models` with
`deployed` true only for the pre-registered variant.

### 3.8 Held-out evaluation (Phase 16)

Phase 16 scores the frozen Phase 9 members on the site-disjoint test set through ONE unlock of the Phase 5 test lock. It adds no
route, no job kind, no `WSI_*` setting and no `INFERENCE_PIPELINE_VERSION` change (still `1.1.0`). Decisions: ADR-57 (single
unlock, frozen access set, idempotent lock, versioned reruns, CPU evaluation through the app predictor) and ADR-58 (model card
1.2, descriptive-only comparisons, T never fitted on the test, pseudonymous patient keys). The commands in order, the flags and the
exit table are the runbook in `experiments/README.md`; the rule after the unlock is in `docs/DEV_GUIDE.md`, "Held-out test lock".
The real access was made once (lock count 1); its aggregates are published in `docs/vision-heldout-report.md`, the single source of
every held-out number, which are descriptive only and cannot rank the models. The mechanics below are also exercised on synthetic
worlds by the test suites.

```
evaluate_test.py --stage preflight    read-only for the test (never acquire, never creates the lock file, never scores a test slide):
                                      plan clean in git, plan = protocol, split provenance, test identity, frozen set, lock count 0,
                                      members + registry aliases, leakage, test-cache coverage, prior peeks, sanitisation dry run,
                                      app/evaluation parity <= 1e-3 on a development slide, recipe dry check → preflight.json etc.
              --stage seed-refits     two V4 refits (seeds 3337, 3338) on the development refit split only → aux/seed_refits/ (or a recorded skip)
              --stage freeze          test/test_access_set.json (heldout-access-set/1.0), written once, subject_sha256; no lock access
              --stage run             read-only refusals (confirmation, subject, bags, GPU) → TestLock.acquire(subject): count 0 → 1 →
                                      predict_member for every member on the identical test slides → heldout.py aggregates over ONE
                                      shared bootstrap index matrix → atomic publish into test/, metrics.json last
              --stage attention       read-only: does the lock hold this run's subject? → acquire(new_access=False): is_new false, count 1
                                      → Phase 10 attention library in process → test/attention_checks.json
heldout_report.py                     torch-free: REPORT.md from the JSON; --publish → docs/vision-heldout-report.md (aggregates only)
update_model_card.py                  torch-free: model_card.json → model-card/1.2 for each registered frozen member, weights-bound
```

- **The lock is keyed by the test membership.** `TestLock` stores `data/eval_locks/<task_id>/<test_set_sha256>.json`, where
  `test_set_sha256` is the split's `test.slide_ids_sha256` (equal to the plan pin and `frozen_set.json.test_set_sha256`).
  `cv_split_sha256` is provenance only: preflight checks that the members were trained on that split (exit 3 otherwise) but it never
  reaches the lock path, so changing only the development folds or the split file's serialisation leaves the lock path and the
  count unchanged. The same subject is idempotent (`is_new: false`, count unchanged, one more evaluation `{run_id, at}`: reruns and
  the attention stage); a different subject is refused unless `--new-test-access --reason` is given, which counts access 2 and
  stores the reason. The first real access needs `--confirm-unlock`, checked read-only before the lock exists. Only `TestLock` writes
  the file. Records go through the one writer `write_test_access_record(run_dir, grant, *, relpath="test/test_access.json")`
  (`relpath` stays under `<run>/test/`): `test/test_access.json`, `test/rerun_<n>/test_access.json` and `test/attention_access.json`,
  each carrying `task_id` and `test_set_sha256` next to `access_index`, `test_access_count`, `subject_sha256`, `is_new`,
  `acquired_at`, `reason`, `lock_file_rel` and `lock_file_sha256_after`.
- **The access set and its subject.** `test/test_access_set.json` holds `{task_id, cv_split_sha256, test_set_sha256,
  eval_protocol_sha256, plan_sha256, ablation_run_id, frozen_set_sha256, deployed_member_id, members[], derived[], created_at}`.
  Members are the six frozen V0 to V5 (R-29: V0 is the Phase 7 registered checkpoint, V1 to V5 the Phase 9 refits; a registered
  model is an `aliases[]` entry of the frozen member with the same `weights_sha256`, never an extra member, and the registered
  deployed model must alias `frozen:V4`), the 30 fold models of V0 and V4 (3 repeats x 5 folds each) and, unless skipped under the
  budget rule, the two seed models. `derived[]` holds the 20 randomisation recipes `rand:<parent>:<stage>:<seed>` (2 variants x 2
  cascade stages x 5 seeds). `subject_sha256` is the sha256 of the canonical JSON (sorted keys, compact separators) of the document
  without `created_at`; it is the `subject` of `acquire`, so no member, stage or seed can be added after the freeze without becoming a
  different subject, that is a new counted access.
- **One prediction path.** `wsi_ai.inference.batch_predict.predict_member` builds the application's `MILPredictor` (chunk size
  16384) from `load_checkpoint` and scores full multi-part bags; `trainer.evaluate_bags` is not used. The default device is `cpu`
  (no lease); `--device cuda` runs `gpu_session` first and a contended GPU exits 5, never a CPU fallback. Missing or misaligned test
  features exit 6, and every member is scored on the identical slide set. `wsi_ai.evaluation.heldout` (torch-free) only wraps Phase 5
  `metrics`, `calibration`, `uncertainty` and `stats`; T is the checkpoint's temperature and no fit function is imported.
- **One route to held-out attention (D-39).** Held-out attention exists only as `evaluate_test.py --stage attention`, which calls the
  Phase 10 library (`wsi_ai.evaluation.attention_checks`, `wsi_ai.inference.attention_probes`) in process under the evaluation's own
  subject and count. It first checks, read-only, that the lock already holds this run's subject (exit 4 `attention_before_unlock`),
  then `acquire(new_access=False, confirm_first_access=False)` returns `is_new: false` and the count stays 1. The Phase 10 CLI
  `experiments/attention_checks.py` refuses `--split test` without acquiring anything and is never imported or spawned by Phase 16.
- **Pseudonymous outputs.** Patients appear only as `patient_key = "pat_" + sha256(task_id|patient_id)[:16]`; the barcode exists
  only in memory. Every written file is scanned with `wsi_ai.privacy.scan_public_payload`; internal slide ids are allowed only in
  the git-ignored run files. The published report and the cards carry aggregates and 12-hex prefixes.
- **Model card 1.2 and the API.** `update_model_card.py` binds a registered card to the evaluated weights (the registered
  `weights_sha256` must equal a frozen member of the access set in full), then `model_card.apply_held_out_results` sets the
  top-level block `held_out_test`: `status: "evaluated"`, `label`, `text`, `test_access_count`, `rerun_count`, `evaluated_at`,
  `test_run_id`, `subject_sha256_prefix`, `lock_file_sha256_after_prefix`, `member_id`, `member_weights_sha256_prefix` (hashes are
  12-hex prefixes), `n_patients`, `n_slides`, `n_institutions`, `class_counts`, `metrics` (ROC-AUC, balanced accuracy, accuracy with
  Wilson interval, macro-F1, per-class PR-AUC, Brier, ECE and NLL before and after T, each with a patient-cluster bootstrap
  interval), the calibration, comparison and small-n notes, `shortcut_review` and `attention_checks` (only when the checks ran on
  this card's exact weights, otherwise null with a reason). The schema is `model-card/1.2`, additive: 1.0 and 1.1 cards still
  validate, and `validate_model_card` rejects an `evaluated` block without a count of at least 1, with a label that does not start
  with "held-out estimate", with a `test_run_id` outside `YYYYMMDD-HHMM_heldout_<8 hex>`, with weights that differ from the card's,
  or whose text says "evaluated once" when the count exceeds 1. The card is replaced atomically (`os.replace` of
  `model_card.json` only; `checkpoint.json` and the weights keep their sha256, so `inference_id` is unaffected). The API stays
  torch-free and additive: `ModelInfo` gains `held_out_roc_auc` and `held_out_test_access_count`, `held_out_test_status` becomes
  `evaluated`, and Phase 10's `ModelCardView` gains a typed `held_out_test` view. The AnalysisPanel line
  `analysis-held-out-status` and the ModelCard held-out block render them (display verified by the real-run plans, level R).

### 3.9 Knowledge build (corpus, KG and the immutable RAG index)

The knowledge base is built offline by curator tools and consumed read-only at run time (ADR-49 to ADR-53). Nothing in this flow
runs at application start or at request time, and the API process never imports it.

```
knowledge/ (git)  sources.yaml (sources/1.0) · sources.lock.yaml (machine-written pins) · reviews/ · glossary/ · firstparty/ · kg/ · queries/
 → cli sources validate|list|fetch|pin|check|diff|verify    guards G1-G4 on the tree; fetch stages under data/knowledge/staging/,
                                                            pin writes the lock, verify re-hashes data/knowledge/raw/ against it
 → cli normalize --source-id | --all-active                 verify the raw hash → format normaliser (html, jats, glossary json, pdf, docx,
                                                            markdown) → section include/exclude rules → instruction-like quarantine
                                                            (inj-1.0.0) → three-layer dosage drop (dose-1.0.0)
                                                            → data/knowledge/normalized/<id>/<version>/doc.json + exclusions.json (counts only)
 → cli kg validate | find-quote                             kg-schema/1.0 over the curated KG, quote resolution (exactly one verbatim occurrence)
 → cli index build                                          validate → normalise or reuse → sectioned chunks → vec_ and idx_ identities
                                                            → short-circuit when the same index already verifies → per-index lock → embed with
                                                            the digest-pinned bge-m3 under the GPU lease (vector reuse: zero embed calls)
                                                            → compile kg.json → write into .tmp-idx_*-<8hex> with manifest status "verifying"
                                                            → private staged validator, then the audits → manifest "completed"
                                                            → one atomic rename into data/indexes/rag/idx_<16hex>/ → public re-verification
 → cli index verify | activate | list | prune | report      activate writes active.json (the only writer), prune is a dry run by default,
                                                            report renders the committed corpus report (counts and metadata only)
```

- **Immutability.** A published index is never overwritten; a changed corpus, chunker, embedder or KG is a new `idx_` id. Building
  never writes `active.json` and has no activate switch; a fixture-bearing index is refused for activation in the production
  indexes directory.
- **Two identities.** `vec_` fingerprints the vectors (content, including each source's full-text hash); `idx_` fingerprints
  the payload, the KG version and the query template, so a retrieval-affecting change moves `idx_` and every downstream `rcfg_`,
  `ins_` and `ans_` (section 7).
- **Audits at build time.** No dosage chunk, no instruction-like chunk, no registry error, no coverage gap, KG alias
  resolution rate 1.0 and a re-embed cosine of at least 0.999.
- **Readers.** `open_verified_index` (ordered checks 1 to 12) is the only way a run opens an index; `retrieval.index.open_rag_index`
  wraps it, pins the query embedder and hydrates the in-memory vector store. A `.tmp-*` directory or a `verifying`
  manifest is never opened by a public reader.
- **What a build does not claim.** The v1 corpus is predominantly English (the language shares are in the corpus report) and the
  Vietnamese wording is student-reviewed, not clinician-validated; the corpus report states sources, chunk counts and excluded
  blocks, not quality.

### 3.10 GraphRAG retrieval (Phase 12; mechanics REAL-VERIFIED, no quality claim)

Deterministic retrieval over the Phase 11 verified index: `formulate()` builds a `QueryPlan` from
`knowledge/queries/templates.yaml` (`qf-1.0.0`, relation priorities, per-intent facets, low-confidence
differential facet); alias linking binds question spans to KG nodes; one batched Ollama embed call
scores every planned query against the hydrated `:memory:` Qdrant store while KG expansion walks active
edges by intent; weighted RRF (k=60) fuses the per-facet vector lists with the KG list; 10 provenance
checks (source allowlist + live revocation, payload schema, snippet hash, snapshot consistency, section
range, store drift, label, topic, dosage, KG-evidence validity) drop unproven chunks with reason codes;
span/vector dedup and the facet-first budget select at most 6 items; backed KG facts cite only selected
E-keys (invariant-raised); the result is an `EvidencePack 1.0` with `content_sha256`. Decisions: ADR-54
(deterministic retrieval), ADR-55 (`:memory:` hydration amending ADR-53), ADR-56 (gold v1).

```
RetrievalRequest(task_id, predicted_label, intent, [question], [confidence via model_confidence], lang)
 → formulate(req, kg, alias_index, templates, config) → QueryPlan (plan_sha256; seeds: label | question-linked | pathway roots)
 → embed_queries(all plan texts, ONE /api/embed call) → per-facet vector lists (τ = 0.40 floor)
 → kg.expand(seeds, relations) → kg list (weight 0.7; vector_only/ kg_only modes for Phase 17)
 → weighted RRF → fused order → provenance checks → dedup → facet-first budget → backed facts
 → EvidencePack 1.0 {status ok | insufficient_evidence, items E1..Ek, dropped[stage/reason], facts, content_sha256}
```

- **Retrieval runs in workers and the CLI only.** The FastAPI process never imports `wsi_ai.retrieval`
  (tested); Phase 14 holds the GPU lease centrally, so the retriever never acquires it. The CLI holds the
  lease itself for Ollama embeds; `--out` writes `evidence.json` (via `evidence_io` canonical intent order),
  `trace.json` and `run.json` under `experiments/runs/` only.
- **Honesty levels.** RET-01/RET-02/RET-04 are IMPLEMENTED + SYNTHETIC-TESTED; RET-03 adds R-mechanics:
  `experiments/benchmarks/retrieval_real_smoke.json` records 114/114 `ok` packs over 3 fresh processes on
  the real active index (684/684 offline provenance, backed facts true, plan+content hashes equal, SC-1 pair
  exit 0) with IDs/counts/hashes only — never chunk text, quotes or question text. It makes **no
  retrieval-quality claim** (Recall/nDCG belong to Phase 17). RET-05 is IMPLEMENTED: the gold set is frozen
  with the tooling-generated authorship label below, "not clinician-validated" always.
- **Gold authorship.** The manifest `authorship_label` (ai_assisted, reviewer HungPham-VNU) is cited from
  `knowledge/eval/gold_v1/manifest.json`, never retyped; docs repeat only the pointer. Report-group
  configurations are unblinded by construction (their inputs are routine label × band runs), so no decision
  — including the τ rule — ever reads test report groups; τ stayed 0.40 (no `insufficient_evidence`
  majority on dev), so no version bump and no τ ADR.

### 3.11 GPU arbitration

The reference host has one small GPU that the vision encoders, the training runs and the Ollama server all want. One lease and
one order keep them apart; nothing ever falls back silently to the CPU (ADR-25, ADR-34).

```
GpuLease     flock on data/jobs/gpu.lock + atomic gpu.lock.json holder sidecar (holder kind "job" or "cli", pid, process start ticks, purpose, progress)
gpu_session  1 decide whether the run needs the lease (auto | on | off; off only with device cpu)
             2 acquire the lease (default wait 1800 s; backend setting WSI_GPU_LEASE_WAIT_S) → GpuBusyError when it cannot
             3 whenever the lease is held, unload the loaded Ollama models (keep_alive 0, loopback host only; never pull, create or delete a model;
               a model this app does not own is unloaded too and named as foreign in a warning)
             4 before CUDA initialises, check free VRAM through nvidia-smi (at least 2 GiB, 1 GiB for training)
             5 set the post-init headroom policy that resolve_device enforces
             6 run; in finally release CUDA memory, restore the policy, release the lease
CLI contract GpuBusyError → one JSON line on stderr and exit 5 (gpu_busy); the lease mode off with a non-cpu device is a configuration error, exit 2
```

- **Who holds what.** `feature_extraction` and `inference` jobs take the lease and unload Ollama; `insight_report` and
  `insight_followup` take the lease but do not unload it (they need the model); `report_pdf` runs on the cpu lane with no lease. The
  retrieval query embed runs with `num_gpu: 0`, and the retriever never acquires the lease (the assistant job holds it centrally).
- **Dispatcher.** One dispatcher thread claims queued jobs per lane (section 1.2) and writes `data/jobs/dispatcher.json`
  (`job-dispatcher/1`: pid, start time, last update) every 2 s. While a live CLI holds the lease the gpu lane claims only
  priority 10 and above, so batch work stays queued behind a follow-up.
- **Cooperative yield.** `experiments/prepare_features.py` holds the lease across many slides. At a slide boundary
  `PriorityYielder` releases it when a queued priority-10-or-higher job exists and a live dispatcher heartbeat and worker prove the
  row is not stale, waits for the job, and reacquires the lease. A stale queue row (a `running` row without a live worker pid, or a
  `queued` row without a fresh live dispatcher heartbeat) never triggers a yield, and a yield happens at most once per waiting job.
- **Machine-wide.** The lock path is resolved through `wsi_ai.runtime.paths`; the backend warns once at startup when its configured
  lock path and the resolved one diverge (a relative `WSI_JOBS_DIR`).

### 3.12 Assistant: insight, follow-up and grounded generation

The assistant answers only from retrieved evidence and a safety engine; it never sees an image. Requests are made against one
completed inference (the screening result) and are served as worker jobs so the viewer stays responsive (ADR-25). Decisions:
ADR-46 to ADR-48 (engine, grounded input, audit and cache identity), ADR-62 (prompt and repair tuning), ADR-60 and ADR-61 (answer
rendering, Vietnamese review gate).

#### Request path (backend)

```
POST /api/inference/{id}/insight {language}
 → AssistantService: assistant enabled? (503 assistant_disabled) → require_fresh_inference (404 / 409 stale_inference)
 → R-47 require_current_pipeline (409 inference_pipeline_stale) → synthetic refusal (409) → registry contract (404 model_unavailable)
 → ins_ id from the identity components (inference, index, KG, query templates, retriever, embedder, prompts, ruleset, glossary,
   texts, pinned LLM digest, options) → completed row plus a matching FileAnswerCache entry? 200
 → queued or running row? reconcile against its job, then 200 / 202
 → preflight on the cached status snapshot (503 llm_unavailable | llm_unsupported_version | llm_model_missing | llm_digest_mismatch |
   index_unavailable | index_incompatible; no job is created) → queued row in assistant.sqlite3 → JobService.submit(insight_report, dedup ins_) → 202

POST /api/inference/{id}/followups {question, language, suggested_key?}
 → enabled, fresh, synthetic, contract checks → length limit (WSI_QA_MAX_QUESTION_CHARS, 422 question_too_long) → sanitiser
   (422 question_empty) → deterministic router (router-1.0.0)
 → conversation limits (WSI_QA_MAX_TURNS, 409 conversation_limit_reached; one active turn, 409 turn_in_progress)
 → terminal route (self-harm, urgent symptoms alone, dosage or prescription, prognosis or stage, prompt attack, out of scope):
   a rendered, audited template answer with no provider or retriever call → 200
 → else R-47 gate (an urgent-first question still gets its urgent block when the pipeline is stale) → ans_ id → cached? 200
 → preflight → qa_ turn row → JobService.submit(insight_followup, dedup ans_) → 202

GET /api/insights/{id} · /api/qa/{id} · /api/conversations/{id}   poll; reconcile-on-read; never generate
GET /api/evidence/{index_id}/chunks/{chunk_id}                    licence-aware snippet from the verified index
```

- **State.** `data/assistant/assistant.sqlite3` (`assistant_store/1`) holds insight, conversation, Q&A and report rows. A
  question is stored only after the sanitiser (redactions applied) plus the sha256 of the raw text; ids are `ins_`/`ans_`
  (content-derived) and `conv_`/`qa_` (random). The append-only audit DB is separate (next subsection).
- **Status snapshot.** `GET /api/assistant/status` returns the cached `assistant-status/1` snapshot (a GET-only Ollama probe, 5 s
  TTL, single flight) with a state precedence and backend-owned wording; it contacts nothing at startup and is closed first
  at shutdown.
- **Gates.** `WSI_ALLOW_FAKE_LLM` is required for the fake provider, the fixture retriever and the synthetic corpus, and
  the synthetic-corpus switch reaches a worker only through its process environment, never through a job spec (R-32, R-46).

#### Generation pipeline (worker)

`pipeline.run_generation` wires retrieval → grounded input → provider → engine → repair (≤2 insight, ≤1 follow-up) →
fallback → render; a cached result is reused only on exact identity match (GEN-04, ADR-48). The unit and fixture suites run on
`FakeProvider` plus fixture packs (IMPLEMENTED + SYNTHETIC-TESTED); the generation CLI `smoke` and the `-m ollama` suite are the
only paths that call a live server, and every VI string stays UNVERIFIED.

```
generate_report / answer_followup (Phase 14 calls these; terminal routes delegate to answer_router_terminal)
 → preconditions: completed inference, provenance gate (synthetic needs allow_synthetic), test-double gates
 → follow-up only: sanitise (or reuse the passed object, never re-sanitised) → route (keyword-only route_fn,
   default the deterministic router); terminal → rendered audited answer, zero provider/retriever calls
 → identity (ins_/ans_ over the five retrieval components, version-at-sha fingerprints, pinned LLM digest,
   options hash) → cache hit returns with no provider or retrieval call
 → provider.verify_model() BEFORE retrieval → retrieve packs (summary, next_steps / follow_up, request order)
 → build_grounded_input (whitelist, markup pass, leak scan, fixture gate refusing before any chat call)
 → attempts with retrieving / loading_model / generating / validating stages → engine check → decide/repair
 → render in the locked R-34 order with invariants (failure → render_invariant_failed fallback)
 → finish_request, then cache.put with sha256(evidence_json_bytes(packs)) — the same bytes Phase 14 persists
```

- **Import rule.** Every `wsi_ai.generation.*` module stays torch-free at import (subprocess-tested, `wsi_ai.retrieval`
  included); the API-importable subset covers sanitize, router, contracts, safety, render, answer contract,
  attribution, texts, identity, versions, audit, providers, config, errors, and pipeline.
- **Test gates.** Three separate flags: `WSI_ALLOW_SYNTHETIC_MODELS` (synthetic model provenance only),
  `WSI_ALLOW_FAKE_LLM` (test doubles; implies fixture evidence), and the request-only `allow_fixture_evidence`
  (fixture evidence only, no env/CLI surface; production never sets it).
- **Version pins.** `src/ai/tests/fixtures/generation/version_pins.json` pins prompts, ruleset, router, texts, and
  glossary versions plus per-file shas (shared `privacy.py`/`text/normalize.py` included); any unbumped change or
  unlisted `safety/` file fails the pin test, forcing new `ins_`/`ans_`.

### 3.13 Report (Phase 15)

```
POST /api/inference/{id}/reports {language, insight_id?, qa_ids?}
 → ReportService: id check (404) → require_fresh_inference (409 stale inside)
 → R-47 require_current_pipeline (409; before selection, snapshot and lookup)
 → synthetic refusal (409) → registry contract (404) → selection (422; answers only
   via FileAnswerCache.read_answer plus AnswerContract check, bound to this inference)
 → snapshot build (Phase 10 screening projection, model_confidence agreement,
   global citations, verbatim Phase 6 acknowledgements) → rep_ id
 → completed with PDF? 200 : queued/running with live job? 202 same job
 : failed? reset to queued and resubmit : write report.json (atomic publish),
   insert queued row, JobService.submit(report_pdf, dedup_key=report_id) → 202
Worker (cpu lane): re-hash snapshot → R-47 re-check → freshness → overview plus
 top-k assets (own OpenSlide handle) → WeasyPrint render (vendored Noto, data-only
 fetcher) → header/pages/sha verify → atomic publish report.pdf then render.json
 → complete_report. UI polls GET /api/reports/{id} every 1 s, then downloads the
 PDF anchor; history lists newest-first (50 cap), delete removes row plus directory.
```

### 3.14 RAG, safety and systems evaluation (Phase 17; dev-only, held-out deferred)

Phase 17 builds the harness that evaluates retrieval, grounded generation, safety and systems, and runs it on the **development
split only**. The held-out campaigns (17-41..17-48) were deferred by the user on 2026-10-28 and never run: no `rag_gold_v1` or
`safety_v1` lock exists (test access count 0), no systems number was measured, and no Phase 17 report or systems benchmark record
is produced. The development relevance and safety labels are AI/script-made
(ADR-64), so every label-based number is a decision metric capped at IMPLEMENTED, not a human or held-out result. The phase adds no
route, no job kind and no `WSI_*` setting; the API process still imports none of it. Decisions: ADR-63 and ADR-64 (found during the
dev work), ADR-65 to ADR-70 (the closure). The commands in order are the runbook in `experiments/README.md`, "Phase 17".

```
experiments/eval_rag.py  (thin dispatcher; one module per command in experiments/eval_rag_cmds/, heavy imports inside handlers)
   init → preflight → select-m1 → retrieve → pool → annotate → score-retrieval → tune → freeze --stage retrieval
        → generate → judge → nli (eval env) → score-generation → freeze --stage joint → safety → score-safety → audit → report
   every dev command writes only under experiments/runs/<run>/ (git-ignored); committed records carry ids, counts and hashes only

wsi_ai.evaluation  (torch-free at import; the shared library behind the CLI)
   protocol / rag_config / rag_run   pre-registered protocol (eval_protocol_rag.yaml), run config, joint test-lock subject, freeze blocks
   retrieval / pooling / relevance   R1 vector, R2 KG, R3 hybrid (+ optional B0), blind group pool, qrels, Recall/MRR/nDCG/judged@k
   generation / conditions / parity  R0-R3 conditions through Phase 13 run_generation, replay parity (0 mismatches)
   nli / nli_mdeberta / judge        pinned mDeBERTa (eval env only) and Selene-1-Mini (Ollama), judge_templates/ vendored unmodified
   safety / safety_suite / poison    safety metrics, the committed suite, the R3-P worker and the permission probe
   provenance_audit / kg_audit       citation audit C1-C5 per scope (main, poisoned), KG structural and semantic checks
   agreement / annotation            kappa tables and the blind, resumable human labelling (no human labels exist in v1)
   label_provenance                  label-provenance/1.0 declarations (AI/script vs human), read by the scorers
   streaming_sim / report            would-leak simulation; report rendering and publication guards (no report is published in v1)
```

- **Frozen configuration.** `experiments/configs/eval_protocol_rag.yaml` is committed before any label and never edited; the
  freeze file `eval_protocol_rag.frozen.json` holds the retrieval block (17-01: `rcfg_6f176df9f786c65a`, tau 0.4, KG weight 0.7,
  k_vec 20, bge-m3) and the joint block (17-40, commit 48fcac9: `rcfg_0efc0e79c8e05666`, `gcfg_ac16b0b4dd72ccce`,
  `scfg_7ad9401e96066d35`, language-adherence thresholds). The rcfg moved only through `retriever_version` (ADR-63) and the user
  approved it at the joint freeze. The freeze is one-way: a later change is a new fingerprint and a reasoned new access.
- **Test locks (not created in v1).** The locks reuse Phase 5's TestLock with one joint subject per lock: retrieval and generation on
  the gold test share one `rag_gold_v1` access, the safety campaign one `safety_v1` access (ADR-65, F-01). Phase 16's vision lock
  is separate and stays at access 1.
- **Evaluators.** NLI runs in the isolated, hash-locked `experiments/.venv-eval` (the one exception to the one-venv rule); Selene
  judges relevance and violations; the kappa headline rule needs human labels, so human agreement is BLOCKED (ADR-66).
- **Safety and poisoned fixtures.** The R3-P condition runs in its own worker subprocess with the synthetic-corpus switch and
  `allow_fixture_evidence`, behind a permission probe, with the poisoned scope audited before its directories are deleted
  (ADR-69). SSE streaming stays out of v1 and the V2-04 gate is unmet (ADR-68); R-CITE-04 stays log-only (ADR-70).
- **What the dev run established.** Retrieval defaults and bge-m3 kept (ADR-67); R0-R3 generation parity 0 mismatches; a dev
  provenance audit with 0 errors in both scopes; a dev escape gate that passes on only 7 LLM-text outputs (6 benign, 1
  adversarial) and therefore says almost nothing about adversarial input; and four router limitations that ship (`docs/TODO.md`,
  "Phase 17").

### 3.15 Coordinate conventions

- Level-0 WSI pixels, origin top-left, x right, y down — for masks, patches,
  feature rows, and attention values alike.
- Deep Zoom levels (viewer) are distinct from OpenSlide native levels.
- MPP/magnification come from slide metadata; never assumed.

## 4. API contracts

The API is local and open by default; `WSI_AUTH_ENABLED` puts a sign-in in front of every route (section 8). Every path in the table is mounted under `/api` (`app/main.py` includes
the eleven routers with that prefix). The table has exactly one row per `(method, path)` of `app.openapi()["paths"]`, with the
FastAPI path pattern and the upper-case method, so `test_every_api_route_is_documented` fails when a route is added, renamed
or removed without a row here.

- **Error body.** A handled error is `{"error": {"code", "detail"}}` with a stable `code` (the `WsiError` subclasses of
  `app/errors.py`); an unhandled exception is a generic 500 `internal_error` with no stack trace. FastAPI's own request
  validation keeps its default 422 body.
- **Identifiers.** A path identifier that does not match its pattern (section 5) is answered 400, 404, 405 or 422, never 500
  (`tests/test_route_id_validation.py` fuzzes every GET and DELETE path parameter).
- **No paths, no barcodes.** No response body or header carries a filesystem path, a TCGA barcode or a GDC UUID; ids and
  counts only (`tests/test_no_path_leaks.py` scans every GET route in the OpenAPI document, on a success pass and an error pass).
- **Work routes.** A POST that starts work answers 200 when the result already exists and 202 with the job otherwise;
  the UI polls the GET routes. Nothing here blocks tile serving: the heavy work runs in worker processes (section 1).

| Method | Path | Purpose | Response / errors |
|--------|------|---------|-------------------|
| `GET` | `/api/health` | Liveness: OpenSlide version, slide count, installed backend version, data-directory flag; never a path | 200 `{status, openslide_version, slides_count, app_version, data_dir_ok}` |
| `GET` | `/api/slides` | List the discovered slides (opaque `slide_id`, display name, size; TCGA names are redacted) | 200 list of `{slide_id, display_name, file_size_bytes, status, cohort_partition, analysis_state, result_model_id, can_delete}`; `analysis_state` is `not_analysed`, `running`, `ready` (a result exists for the current file) or null when unknown, and the predicted class is never listed; the listing is cached against the top-level data directory's modification time |
| `GET` | `/api/slides/{slide_id}` | Metadata of one slide (level-0 size, levels, MPP, objective power, vendor, `file_size_bytes`, `dzi_url`, `cohort_partition`) | 200; 404 `slide_not_found`, 422 `slide_unsupported`, 500 `slide_corrupted` |
| `DELETE` | `/api/slides/{slide_id}` | Delete an uploaded slide with its patches, features, results, reports, conversations and jobs; the append-only safety audit log is kept | 204; 403 `slide_not_deletable` (not in `uploads/`); 404 `slide_not_found`; 409 `slide_busy` (a job or a stopping worker uses it) |
| `POST` | `/api/uploads/check` | Whether `{filename, size_bytes}` may be uploaded, asked before the transfer | 200 `{stored_name}`; the refusals of `POST /api/uploads` |
| `POST` | `/api/uploads` | Add a slide: the body is the file, the percent-encoded name is the `X-Upload-Filename` header (URLs are logged, names may identify a patient); listed only after OpenSlide has read it | 201 slide summary; 400 `upload_incomplete`; 409 `slide_exists`; 413 `upload_too_large`; 422 `slide_unsupported`, `invalid_upload_name`; 500 `slide_corrupted`; 507 `insufficient_storage` |
| `GET` | `/api/auth/session` | Whether this server needs a sign-in, and who is signed in | 200 `{auth_required, username}` |
| `POST` | `/api/auth/login` | Sign in with `{username, password}`; sets the session cookie | 200 `{auth_required, username}`; 401 `invalid_credentials`; 429 `too_many_attempts` |
| `POST` | `/api/auth/logout` | End the session | 200 `{auth_required, username}` |
| `GET` | `/api/slides/{slide_id}/thumbnail.jpg` | Library thumbnail, 512 px long side, rendered from the slide pyramid; the embedded label, macro and thumbnail images are never read | 200 JPEG with `ETag`, `Cache-Control: no-cache`; 304; 404 `slide_not_found`; 422 `thumbnail_unavailable` (no level of at most 64 megapixels), `slide_unsupported`; 500 `slide_corrupted` |
| `GET` | `/api/slides/{slide_id}/slide.dzi` | Deep Zoom descriptor for OpenSeadragon | 200 XML with `ETag`, `X-Slide-Version`, `Cache-Control: public, max-age=300, must-revalidate`; 304 on a matching `If-None-Match`; 404 `slide_not_found` |
| `GET` | `/api/slides/{slide_id}/slide_files/{level}/{tile}.jpeg` | One Deep Zoom tile (`{tile}` is `<column>_<row>`), ICC to sRGB | 200 JPEG with the same cache headers; 304; 404 `invalid_tile_coordinate`, `tile_out_of_bounds`, `slide_not_found` |
| `POST` | `/api/slides/{slide_id}/tissue-mask` | Generate (or return the cached) tissue mask for the slide; an empty body means the default detection parameters | 200 mask metadata with `mask_id`; 422 `invalid_processing_config`; 404 `slide_not_found` |
| `GET` | `/api/slides/{slide_id}/tissue-mask/{mask_id}` | Metadata of a cached mask of this slide | 200; 404 `tissue_mask_not_found` (also when the mask belongs to another slide) |
| `GET` | `/api/slides/{slide_id}/tissue-mask/{mask_id}/overlay` | The mask as a transparent PNG over the level-0 extent | 200 PNG with `X-Mask-Width`, `X-Mask-Height`, `X-Level0-Width`, `X-Level0-Height`; 404 `tissue_mask_not_found` |
| `POST` | `/api/slides/{slide_id}/patches/preview` | Patch-grid preview for an extraction configuration, an optional ROI and an optional mask (metadata only, no pixels read) | 200 grid preview with `extraction_id` and counts; 422 `extraction_config_error`, `patch_count_limit_exceeded` |
| `POST` | `/api/slides/{slide_id}/patches/extract` | Run the same extraction and persist `patches.h5` plus `patch_manifest.json` | 200 `{extraction_id, slide_id, patch_count, total_candidates, accepted_count, rejected_count, effective MPP, mpp_tolerance_applied}`; ids and counts only, never a path |
| `GET` | `/api/slides/{slide_id}/patches/{extraction_id}/preview/{patch_id}` | One patch as a JPEG read from the slide with the persistent pipeline's logic | 200 JPEG with `X-Patch-*` geometry headers; 404 `patch_not_found` (the preview grids live in process memory and are lost on restart), `slide_not_found` |
| `GET` | `/api/slides/{slide_id}/patch-extractions` | Saved manifests of the slide with their state (`ready`, `stale`, `empty`) | 200 list |
| `GET` | `/api/encoders` | Encoder specs with weight availability and licence fields (`license_id`, `license_url`, `license_requires_acceptance`, `license_accepted`) | 200 list |
| `GET` | `/api/models` | Trusted checkpoints of the local registry (synthetic fixtures hidden) with the model-card summary fields (`fusion`, `deployed`, `held_out_*`, calibration and scope notes) | 200 list, possibly empty |
| `GET` | `/api/slides/{slide_id}/analysis-status` | Aggregate state for the AI panel: manifests, caches, results, active jobs | 200; 404 `slide_not_found` |
| `GET` | `/api/slides/{slide_id}/features` | Feature caches of the slide | 200 list |
| `POST` | `/api/slides/{slide_id}/features/extract` | Request feature extraction for one `encoder_id` or one to four `encoder_ids` (mutually exclusive); one job covers the missing parts | 200 all cached; 202 queued or running; 422 `unknown_encoder`, `invalid_patch_manifest` or a body error; 409 `encoder_unavailable`, `stale_patch_manifest`, `empty_patch_manifest`; 404 `patch_manifest_not_found` |
| `GET` | `/api/slides/{slide_id}/features/{feature_id}` | Status of one cache, or of the composite job that owns it | 200 with `feature_ids`, `encoder_ids`, `caches`; 404 `feature_not_found` |
| `POST` | `/api/slides/{slide_id}/predict` | Request a prediction for `{extraction_id, model_id}`; one `inference` job for the model's encoder parts | 200 stored result; 202 job; 404 `model_unavailable`, `patch_manifest_not_found`; 422 `incompatible_model`; 409 `encoder_unavailable` (the message names `part k (role)` for a multi-part model) |
| `POST` | `/api/slides/{slide_id}/analyze` | The whole analysis for an optional `{model_id}` (default: the deployed model): reuses compatible saved patches of the whole tissue or creates them in the request, then one `inference` job extracts missing features and predicts | 200 stored result; 202 job; 404 `slide_not_found`, `model_unavailable`; 422 `incompatible_model`; 409 `encoder_unavailable`, `empty_patch_manifest` (no tissue) |
| `GET` | `/api/inference/{inference_id}` | Status and result of an inference (`result.json` fields, calibration fields, 1.1.0 fields) | 200; 404 `inference_not_found` |
| `GET` | `/api/jobs/{job_id}` | State, stage and progress of a job | 200; 404 `job_not_found` |
| `POST` | `/api/jobs/{job_id}/cancel` | Cancel a queued or running `feature_extraction` or `inference` job; stored as `failed` with code `cancelled` | 200 the job (a finished one unchanged); 404 `job_not_found`; 409 `job_not_cancellable` |
| `GET` | `/api/inference/{inference_id}/attention/summary` | `attention-summary/1`: grid, concentration statistics, top and bottom patches, legends | 200 JSON with `hm1-` ETag; 404 `inference_not_found`, `model_unavailable`; 409 `stale_inference`, `heatmap_unavailable`; 422 invalid parameter |
| `GET` | `/api/inference/{inference_id}/heatmap.png` | Attention (or per-class contribution) heatmap as a 1 px per cell RGBA PNG | 200 PNG, `private, max-age=3600`; same errors; 422 `invalid_heatmap_params` |
| `GET` | `/api/inference/{inference_id}/attention/cells` | `attention-cells/1` per-cell values for hover, gzipped in the route when accepted | 200 JSON, `Vary: Accept-Encoding`; same errors |
| `GET` | `/api/inference/{inference_id}/overview.jpg` | Slide thumbnail, optionally with the heatmap burned in; synthetic results carry a server-side watermark | 200 JPEG, `private, max-age=3600`; same errors |
| `GET` | `/api/inference/{inference_id}/patches/{patch_index}/image` | JPEG thumbnail of one patch of the persisted manifest | 200 JPEG; 404 `patch_not_found`; 409 `stale_inference` |
| `GET` | `/api/inference/{inference_id}/screening` | `screening/1` payload: predicted class, confidence kind, scope text, card summary, heatmap availability | 200 JSON with `sc1-` ETag, `private, no-cache`; 404, 409 `stale_inference` |
| `GET` | `/api/models/{model_id}/card` | `model-card-view/1`, the tolerant projection of the registered card (the raw card is never served) | 200 JSON with `mc1-` ETag; 404 `model_unavailable`, `model_card_not_found`; 409 `model_card_invalid` |
| `GET` | `/api/about/data` | `about-data/1`: the TCGA acknowledgement and citation constants, served verbatim | 200 JSON, no ETag |
| `GET` | `/api/assistant/safety-texts` | Backend-owned safety texts (merged `safety_texts` and `assistant_ui` sets) for `lang` `en` or `vi`, with the UNVERIFIED keys | 200 JSON with `st1-` ETag; 304 |
| `GET` | `/api/assistant/status` | `assistant-status/1`: LLM, embedder, index, GPU and queue snapshot, `can_generate`, reasons; no host, port, path or PID | always 200, also when the assistant is disabled or degraded |
| `GET` | `/api/assistant/suggested-questions` | Suggested follow-up questions in the locked order for `lang` | 200 list |
| `POST` | `/api/inference/{inference_id}/insight` | Create (or reuse) the insight report of an inference for a language | 200 completed or cached; 202 job; 404 `inference_not_found`, `model_unavailable`; 409 `stale_inference`, `synthetic_model_refused`, `inference_pipeline_stale`; 503 `assistant_disabled`, `llm_*`, `index_unavailable`, `index_incompatible` (no job is created) |
| `GET` | `/api/inference/{inference_id}/insight` | Read the insight of an inference for `language`; never generates | 200; 404 `insight_not_found` |
| `GET` | `/api/insights/{insight_id}` | Read or poll one insight by id | 200; 404 `insight_not_found` |
| `POST` | `/api/inference/{inference_id}/followups` | Ask a follow-up question: sanitise, route, then answer (router-terminal answers need no job) | 200 terminal or cached; 202 job; 422 `question_empty`, `question_too_long`; 409 `conversation_limit_reached`, `turn_in_progress`; the insight errors above |
| `GET` | `/api/qa/{qa_id}` | Read or poll one question and answer turn | 200; 404 `qa_not_found` |
| `GET` | `/api/inference/{inference_id}/conversation` | The conversation of an inference for `language` (empty turns when none) | 200 |
| `GET` | `/api/conversations/{conversation_id}` | One conversation by id | 200; 404 `conversation_not_found` |
| `DELETE` | `/api/conversations/{conversation_id}` | Delete a conversation and its turns | 204; 404 `conversation_not_found`; 409 `turn_in_progress` |
| `GET` | `/api/evidence/{index_id}/chunks/{chunk_id}` | One licence-aware evidence chunk (`snippet_withheld` when the licence forbids display; translation notice only for `vi`) | 200; 404 `evidence_not_found` |
| `POST` | `/api/inference/{inference_id}/reports` | Create a screening-support report (optional insight and Q&A selection); one `report_pdf` job on the cpu lane | 200 completed (deduplicated by `rep_`); 202 queued or running; 404 `inference_not_found`, `model_unavailable`; 409 `stale_inference`, `synthetic_model_refused`, `inference_pipeline_stale`; 422 `invalid_report_selection`; 503 `assistant_disabled` |
| `GET` | `/api/inference/{inference_id}/reports` | Report history of an inference, newest first, capped at 50; optional `lang` filter | 200 list |
| `GET` | `/api/reports/{report_id}` | One report row with its reconciled status | 200; 404 `report_not_found` |
| `GET` | `/api/reports/{report_id}/pdf` | The PDF as an attachment (`AI-Screening-Support-Report_<report_id>.pdf`) | 200 `application/pdf`, `private, max-age=3600`, `nosniff`; 409 `report_not_ready`; 404 `report_not_found` |
| `DELETE` | `/api/reports/{report_id}` | Delete a report row and its directory | 204; 404 `report_not_found`; 409 `report_busy` while rendering |

### 4.1 Explainability and screening routes: parameters, caching and errors

The nine `GET` routes of the Phase 10 explainability and screening surface (the attention, heatmap, cells, overview, patch image,
screening, model-card, safety-texts and About-data rows of the table above) are torch-free and share the conventions below.
Errors use the shared `{error: {code, detail}}` body.

| Route | Query parameters | ETag, Cache-Control | Notes |
|-------|------------------|---------------------|-------|
| `/inference/{inference_id}/attention/summary` | `k` 1 to 32 (default 8), `bottom` 0 to 16 (default 4) | `hm1-`, `private, no-cache` | `attention-summary/1`: grid, concentration statistics, top and bottom patches (rank, level-0 rectangle, attention, `rank_pct`), per-class contribution tops when the result has `class_contribution`, the nine-stop legends; the attention is validated (409 `heatmap_unavailable` when it is not) before an `If-None-Match` compare, so a 304 never confirms an unreadable attention file |
| `/inference/{inference_id}/heatmap.png` | `layer` (`attention` or `contribution:<class>`), `norm` (`rank` or `linear`, attention layer only), `top_pct` (100, 50, 20 or 10) | `hm1-`, `private, max-age=3600` | 1 px per grid cell RGBA PNG; a contribution layer always uses the symmetric linear scale |
| `/inference/{inference_id}/attention/cells` | `layer` as above | `hm1-`, `private, no-cache`, `Vary: Accept-Encoding` | `attention-cells/1` per-cell values for hover; gzipped inside the route when the client accepts it (no global gzip middleware); the gzip body is cached |
| `/inference/{inference_id}/overview.jpg` | `variant` (`original` or `heatmap`), `max_size` 256 to 2048 (default 1024), and for `heatmap` the `layer`, `norm` and `top_pct` above | `hm1-`, `private, max-age=3600` | thumbnail of the slide; the request range is still 256 to 2048, but the served long side is the largest of 256, 512, 1024 and 2048 not above `max_size` (`snap_overview_size`; `max_size` is an upper bound, and the ETag carries the snapped value); a synthetic inference carries a server-side watermark; the `original` variant ignores the heatmap parameters |
| `/inference/{inference_id}/patches/{patch_index}/image` | `size` 128 or 256 | `hm1-`, `private, max-age=3600` | JPEG q85 thumbnail read from the persisted manifest (it works on a freshly started API); `patch_index` is bounded by the manifest before any 304 |
| `/inference/{inference_id}/screening` | `lang` `en` or `vi` | `sc1-`, `private, no-cache` | `screening/1`: prediction (class names and display names, confidence per class, `confidence_kind` `calibrated` or `uncalibrated` decided by `model_confidence()` only, `band` null without card thresholds), `scope_text` and its `scope_source` from the safety texts, a card summary block and a heatmap availability block that degrade instead of failing the response |
| `/models/{model_id}/card` | none | `mc1-`, `private, no-cache` | `model-card-view/1`: tolerant projection of the registered `model_card.json` (12-character weights prefix, digests scrubbed, validated against the checkpoint contract); the raw card is never served |
| `/assistant/safety-texts` | `lang` `en` or `vi` | `st1-`, `private, no-cache` | `safety-texts/0`: the 12 backend-owned texts, `unverified_keys` and the review record (VI is UNVERIFIED); one object loaded at startup. Phase 14 extends this module and keeps `lang`, `texts` and `unverified_keys` |
| `/about/data` | none | no ETag, `private, no-cache` | `about-data/1`: the acknowledgement and citation constants of `wsi_ai.datasets.tcga_nsclc`, served verbatim (never copied into the frontend or a doc) |

ETag families: `hm1-` is a sha256 prefix over the inference id, the route, the sorted parameters and `HEATMAP_RENDERER_VERSION`;
`sc1-` over the inference id, language, the card bytes read (or `none`), the texts sha256 and the schema; `mc1-` over the model id and
the card bytes read; `st1-` over the texts sha256 and the language. `If-None-Match` is an exact string compare (as in `tiles.py`).

Status and error codes, shared by the five inference routes and the screening route:

| Status | Code | When |
|--------|------|------|
| 404 | `inference_not_found` | malformed id, unknown inference, or a stored `extraction_id` that fails its pattern |
| 404 | `model_unavailable` | a synthetic-fixture inference or model while `WSI_ALLOW_SYNTHETIC_MODELS` is off (answered before any staleness answer, so its existence is not revealed); also the card route for an unknown or hidden model |
| 404 | `patch_not_found` | `patch_index` outside the manifest |
| 404 | `model_card_not_found` | the model has no `model_card.json` |
| 409 | `stale_inference` | the slide file changed after the inference was computed |
| 409 | `heatmap_unavailable` | the heatmap cannot be built; `detail` is the reason: `attention_missing`, `attention_invalid`, `manifest_missing`, `manifest_mismatch`, `grid_misaligned` or `no_class_contribution` (a contribution layer on a pipeline-1.0.0 result) |
| 409 | `model_card_invalid` | the card fails validation against the contract |
| 422 | `invalid_heatmap_params` | a `contribution:<class>` layer whose class is not one of the result's classes |
| 422 | (FastAPI default body) | `layer` (not `attention` or `contribution:<name>`), `patch_index` (negative or not an integer), `k`, `bottom`, `top_pct`, `size`, `max_size`, `norm`, `variant` or `lang` outside the allowed values |

Cache and ETag headers of the other routes: tiles, DZI and overlays use `public, max-age=300, must-revalidate` with a content ETag;
every JSON route revalidates (`private, no-cache`); images served by the explainability routes are immutable per inference
(`private, max-age=3600`); the report PDF is `private, max-age=3600` with `nosniff`. Section 7 lists the cache layers.

## 5. Identifiers

Every identifier that crosses an API, a file name or a committed record is opaque: a prefix, an underscore and 16 lowercase hex
digits (`^prefix_[0-9a-f]{16}$`, requirement R-17). A content-derived id is a pure function of what it names, so the same
inputs always give the same id and a changed input gives a new one; a random id is `uuid4().hex[:16]`. No id contains a path, a
barcode or a name. A route validates its path ids against these patterns before any lookup (section 4).

| Prefix | Names | Regex | Derived from | Owner |
|--------|-------|-------|--------------|-------|
| `slide_` | one slide file | `^slide_[0-9a-f]{16}$` | sha256 of the path relative to the data root | `wsi_ai.slide_identity` |
| `mask_` | one tissue mask | `^mask_[0-9a-f]{16}$` | slide id, slide file version, detection cache key | `imaging.tissue_detection.compute_mask_id` |
| `ext_` | one patch extraction (a manifest) | `^ext_[0-9a-f]{16}$` | slide id, extraction cache key, ROI, mask id | `imaging.patch_manifest` |
| `feat_` | one feature cache | `^feat_[0-9a-f]{16}$` | slide version, extraction id, manifest fingerprint, encoder id, version and weights sha256, preprocessing fingerprint, algorithm version | `features.feature_store` |
| `inf_` | one inference | `^inf_[0-9a-f]{16}$` | the bag feature key (one `feat_` id, or several joined by `+` in contract order), model id, model weights sha256, `INFERENCE_PIPELINE_VERSION` | `inference.results` |
| `job_` | one job | `^job_[0-9a-f]{16}$` | random | `workers.job_store` |
| `ins_`, `ans_` | an insight, a follow-up answer | `^(ins\|ans)_[0-9a-f]{16}$` | the full identity component set: inference, retrieval components, prompts, ruleset, router, glossary and texts versions with shas, pinned LLM digest, options hash, answer schema, synthetic flag (and the question text for `ans_`) | `generation.identity` |
| `conv_`, `qa_` | a conversation, one question and answer turn | `^conv_[0-9a-f]{16}$`, `^qa_[0-9a-f]{16}$` | random | `workers.assistant_store` |
| `gen_` | one generation request in the audit DB | `^gen_[0-9a-f]{16}$` | random | `generation.identity` |
| `rep_` | one report | `^rep_[0-9a-f]{16}$` | the sha256 of the canonical report snapshot, under a fixed seed | `reporting.snapshot`, `workers.assistant_store` |
| `idx_` | one published RAG index | `^idx_[0-9a-f]{16}$` | the index identity: payload fingerprint, KG version, query template | `knowledge.identity`, `knowledge.ids` |
| `vec_` | one vector set | `^vec_[0-9a-f]{16}$` | the vectors identity: content fingerprint incl. per-source full-text sha256, embedder | `knowledge.identity` |
| `kg_` | one compiled KG version | `^kg_[0-9a-f]{16}$` | the canonical compiled KG payload | `knowledge.kg` |
| `chk_`, `doc_` | a corpus chunk, a normalised document | `^chk_[0-9a-f]{16}$`, `^doc_[0-9a-f]{16}$` | source id, section path and NFC text (`chk_`); source id and source sha256 (`doc_`) | `knowledge.ids` |
| `rcfg_`, `gcfg_`, `scfg_` | the retrieval, generation and safety configuration of an evaluation | `^(rcfg\|gcfg\|scfg)_[0-9a-f]{16}$` | sha256 of the canonical JSON of the configuration | `evaluation.records` |
| `pat_` | a pseudonymous patient | `^pat_[0-9a-f]{16}$` | `sha256("<task_id>\|<patient_id>")`; the barcode exists only in memory (R-27) | `tasks.labels.patient_key` |

Identifiers without the 16-hex shape:

| Name | Regex | Notes |
|------|-------|-------|
| `model_id` | `^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$` | the directory name in the trusted checkpoint registry |
| run id | `^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$` | a directory under `experiments/runs/` (`<YYYYMMDD-HHMM>_<kind>_<sha8>`) |
| `task_id` | `^[a-z0-9][a-z0-9_\-]{1,63}$` | a classification task config |
| `test_set_sha256` | 64 hex | the held-out lock key: the hash of the test slide ids (ADR-33) |

An `inference_id` changes whenever the model weights, the feature caches or the pipeline version change, and `INFERENCE_PIPELINE_VERSION`
is `1.1.0` (ADR-40); a stored result of an older pipeline is never deleted or rewritten, and the assistant refuses it (the R-47 gate).

## 6. On-disk artefacts

Everything under `data/` and `experiments/runs/` is git-ignored (only `data/raw/README.txt` is tracked under `data/`); an entry marked git or committed is a tracked repository file. The data paths come from `wsi_ai.runtime.paths`, and a `WSI_*` override must be an absolute path.

```
data/processed/<slide_id>/
  <extraction_id>/patches.h5, patch_manifest.json        Phase 2 manifest
  features/<feature_id>/features.h5, feature_manifest.json  Phase 3 cache
  features/.tmp-* , .lock-*                               in-progress (never read as cache)
  inference/<inference_id>/result.json, attention.h5      Phase 3 results; Phase 9: result.json 1.1.0 and attention.h5 1.1 (below)
data/models/encoders/<encoder_id>/<weights file>          installed encoder weights
data/models/encoders/<encoder_id>/LICENSE_ACCEPTED.json   license-acceptance/1.0, bound to the weights sha256 (git-ignored; only for licences that need acceptance)
data/models/checkpoints/<model_id>/checkpoint.json, model_weights.pt   trusted registry
data/jobs/jobs.sqlite3, logs/<job_id>.log                 job store + worker logs
data/jobs/dispatcher.json                                 job-dispatcher/1 heartbeat (pid, started_at, updated_at; written every 2 s while the API runs)
data/processed/<slide_id>/reports/<report_id>/report.json, report.pdf, render.json   Phase 15 reports (rows in `assistant.sqlite3`)
data/jobs/gpu.lock, gpu.lock.json                         GPU lease (flock) and holder sidecar
data/eval_locks/<task_id>/<test_set_sha256>.json          held-out test lock (+ .lock while written)
data/splits/                                              cv_split.json files and cohort registries (git-ignored); Phase 7: <task_id>/cohort_extractions_v1.json, cv_split_v1.json
data/splits/<task_id>/cv_split_patient_v1.json (+ .sha256)   Phase 9 patient-grouped sensitivity split (git-ignored; same held-out set and lock key as cv_split_v1.json)
experiments/runs/<YYYYMMDD-HHMM>_ablation_<config-sha8>/   Phase 9 ablation run (layout in 3.7; git-ignored)
experiments/runs/<run>/report.json, split.json, checkpoint/<model_id>/
experiments/runs/<run>/run_manifest.json                  run-manifest/1.0 (repo-relative paths only)
experiments/runs/<run>/test/test_access.json              test-access/1.0 record of a held-out access
experiments/runs/<YYYYMMDD-HHMM>_heldout_<plan-sha8>/       Phase 16 held-out run (layout and schemas below; git-ignored)
data/models/checkpoints/<model_id>/model_card.json        Phase 16: model-card/1.2 with the top-level held_out_test block, written only by update_model_card.py
docs/vision-heldout-report.md                             Phase 16 aggregates-only published report (the only committed Phase 16 result file; written by heldout_report.py --publish)
experiments/configs/release_v1.yaml                       Phase 18 committed release manifest (release/1): model, pipeline, LLM, embedder, index and config identities plus the frozen tree (section 9.3)
experiments/runs/<YYYYMMDD-HHMM>_attention_checks_<sha8>/{run_manifest.json, attention_checks.json}   Phase 10 attention sanity-check run (`attention-checks/1`, development split only; git-ignored)
experiments/runs/<run>/{pilot_g.json, cv/, calibration/, bias/, REPORT.md}   Phase 7 pilot-G and CV runs (see 3.6)
data/models/checkpoints/<model_id>/model_card.json        Phase 7 model card next to the unchanged checkpoint.json
data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json (+ .sha256)   Phase 8 cohort-features/1.0 coverage registry (git-ignored, registry privacy profile)
experiments/runs/features_tcga_nsclc_v1/{prepare_report,verify_report,failures}.json   Phase 8 cohort extraction run (git-ignored)
experiments/runs/phase8_benchmarks/phase8_bench_ids_<role>.json   Phase 8 benchmark id sidecar (git-ignored; phase8-benchmark-ids/1.0)
experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json   committed Phase 8 benchmark results: role labels and inputs refs only
data/raw/tcga_nsclc/metadata/                             Phase 6 frozen GDC snapshot + freeze_v1.json (git-ignored)
data/raw/tcga_nsclc/manifest/                             frame, selection, reserve, exclusions, replacements, summary_v1.json
data/raw/tcga_nsclc/labels/                               label CSV (holds barcodes and file names; never committed)
data/raw/tcga_nsclc/qc/                                   header records, slides_qc.csv, qc_failures.csv, qc_final_v1.json, manual review
data/raw/tcga_nsclc/slides/<gdc_file_id>/                 slide + .verified.json sidecar (+ .part while downloading)
data/raw/tcga_nsclc/quarantine/<gdc_file_id>/             pruned slides renamed <file_name>.quarantined + quarantine.json
data/raw/tcga_nsclc/_logs/                                download events, failures CSV, download_status.json
data/assistant/audit.sqlite3                             Phase 13 generation audit DB (git-ignored; `generation_requests`, `generation_attempts`, `filter_verdicts`, append-only triggers); smoke runs use `data/assistant/smoke/audit.sqlite3` (Phase 13, ADR-48)
data/assistant/assistant.sqlite3                            Phase 14 assistant store (git-ignored; `assistant_store/1`: insights, conversations, qa_turns; no raw columns)
data/processed/<slide_id>/insights/<ins_|ans_>/{answer,evidence,identity}.json   Phase 14 answer artifacts (atomic publish; `evidence.json` only via `wsi_ai.evidence_io`)
knowledge/                                                  Phase 11 registry (git): `sources.yaml` (`sources/1.0`), `sources.lock.yaml` (machine-written pins), `reviews/<source_id>.md` + `reviews/approvals/`, `glossary/nsclc_terms.en-vi.yaml`, `firstparty/ai_output_explainer.{en,vi}.md`, `kg/nsclc_luad_lusc.kg.yaml`, `CHANGELOG.md` (one `## <corpus_version>` heading per version). Every string scalar ≤ 300 chars outside `firstparty/` (guard G2); every quote ≤ 300 chars (G3)
data/knowledge/raw/<source_id>/<source_version>/            Phase 11 pinned immutable raw copies (`page.html` / `PMC<digits>.xml` / `terms.json`) + `fetch.json` (git-ignored; re-hashed read-only by `sources verify` against `knowledge/sources.lock.yaml`)
data/knowledge/staging/<source_id>/<UTC ts>/               Phase 11 in-progress fetches + `fetch.json` (git-ignored; never an identity input)
data/knowledge/normalized/<id>/<version>/                  Phase 11 `doc.json` (`normalized-doc/1.0`, `norm-1.1.0`) + `exclusions.json` (counts only, never block text; git-ignored)
data/indexes/rag/idx_<16hex>/                              Phase 11 published RAG index (git-ignored): `index_manifest.json` (`index-manifest/1.0`, `status: completed`), `chunks.jsonl` (line i ↔ vectors row i), `vectors.npy` (`<f4` C-order `[N, D]`, L2-normalised), `kg.json` (`kg-compiled/1.0`), `sources.json` (`sources-snapshot/1.0`), `corpus_report.json`
data/indexes/rag/.tmp-idx_<16hex>-<8hex>/, .lock-idx_<16hex>, .lock-active   Phase 11 in-progress builds and flock files (git-ignored; no public reader ever opens a `.tmp-*` or `verifying` manifest)
data/indexes/rag/active.json                               Phase 11 `rag-active/1.0`: the activated index id, written only by `index activate` (git-ignored)
docs/corpus/corpus_report_<corpus_version>.md              Phase 11 committed REAL-VERIFIED corpus report: sources, chunk/token counts, EN/VI share, excluded blocks per reason — metadata and counts only, never chunk text
knowledge/queries/templates.yaml                            Phase 12 query templates (`query-templates/1.0`, `qf-1.0.0`): relation priorities, per-intent topics/relations/facets, confidence low-band rule (git; sha pinned in `src/ai/tests/fixtures/retrieval/version_pins.json`)
knowledge/eval/gold_v1/{groups,questions,report_items}.jsonl + manifest.json + PROTOCOL.md   Phase 12 frozen gold v1 (git): 20 groups (16 Q&A + 4 report), 96 questions (48 EN / 48 VI), 8 report items, 32 nuggets with exactly-once spans; manifest carries `frozen_at`, the tooling-generated `authorship_label` (always "not clinician-validated"), dev/test split (seed 1337), file shas and the `retrieval_signature_at_freeze`; `validate` fails on any sha mismatch after the freeze, `split`/`freeze` refuse
data/eval/gold_v1_drafts/                                   Phase 12 git-ignored gold drafts (never committed; transcribed sha-verified into `knowledge/eval/gold_v1/`)
experiments/benchmarks/retrieval_real_smoke.json            Phase 12 committed REAL-VERIFIED mechanics record (schema `retrieval-real-smoke/1.0`): qids, E-key → chunk/source maps, drops by stage/reason, 100% provenance re-check, plan/content-hash equality, SC-1 content shas, τ rule outcome — IDs/counts/hashes only, never chunk text, quotes or question text
experiments/runs/retrieval_real_smoke_<ts>/{evidence.json,trace.json,run.json}   Phase 12 full R-run packs (git-ignored; `run.json` carries `honesty_level`, index identity, `retrieval_signature`, lease record, no paths)
experiments/runs/<run>/{evidence.json,trace.json,run.json}  Phase 12 `retrieval search --out` outputs (git-ignored; `evidence.json` in canonical intent order via `wsi_ai.evidence_io`; Phase 14 persists the same bytes)
```

Phase 16 held-out run layout (D-28; `experiments/runs/<YYYYMMDD-HHMM>_heldout_<plan-sha8>/`, repository-relative paths only):

```
run_manifest.json  config.yaml  eval_protocol.yaml        run_manifest kind heldout: commit, plan/protocol/split/frozen-set/subject shas, plan_git_check,
                                                          test_lock{task_id, test_set_sha256, lock_file_rel}, test_access_count, lock_file_sha256_after,
                                                          reruns[], deviations[], prior_test_inferences[], member weight shas, software, device, threads, per-stage seconds
preflight.json  preflight_coverage.json  parity.json      the gate results (heldout-preflight/1.0, heldout-preflight-coverage/1.0, parity at most 1e-3 logit)
aux/seed_refits/V4_seed3337|3338/{run_manifest.json, seed_refit.json, checkpoint/tcga_nsclc_aux_v4_seed<s>/}   never registered
test/test_access_set.json                                 heldout-access-set/1.0, written once by --stage freeze (section 3.8)
test/test_access.json  test/attention_access.json         test-access/1.0 records (same task_id and test_set_sha256 as the lock)
test/predictions.jsonl                                    heldout-prediction/1.0: one line per (member, slide): logits, probabilities, temperature, calibrated probabilities, patient_key, site_id
test/attention.h5                                         /<member_key>/<slide_id>/attention float32 [N] (+ channel_gate_mean [N, B] for frozen V4); attrs patch_count, extraction_id, patient_key
test/metrics.json  calibration.json  strata.json  comparisons.json  cv_vs_test.json  aux_metrics.json
                                                          heldout-metrics|calibration|strata|comparisons|cv-vs-test|aux-metrics/1.0; metrics.json is published last
test/attention_checks.json                                heldout-attention-checks/1.0 (--stage attention), ends with the four caveats
test/rerun_<n>/...                                        the same files of a --rerun, with test_access.json; access-1 files are never overwritten
model_cards/<model_id>.before.json  .after.json           written by update_model_card.py (the before copy is never overwritten)
REPORT.md                                                 written by heldout_report.py from the JSON only
```

Every result JSON under `test/` (metrics, calibration, strata, comparisons, cv_vs_test, aux_metrics, attention_checks) carries `schema`,
`run_id`, `test_access_count`, `rerun_count`, `subject_sha256`, `honesty_level` and `label` at its top level. The
label is the held-out label rendered from the access count for a `TRAINED-ON-REAL` run, and the synthetic banner for a
`SYNTHETIC-TESTED` run (which never uses "held-out estimate" and is never published). The lock file, the run directory, the
processed features and the models are located through `wsi_ai.runtime.paths`; none of them is committed.

Phase 9 inference artifacts (ADR-40). Both files are written atomically into one temporary directory that is renamed into
place, so an interrupted write leaves no inference directory. `INFERENCE_PIPELINE_VERSION` is `1.1.0`; nothing deletes or
rewrites an older result, and `load_inference_result` does not check the version.

`attention.h5` 1.1 (`wsi_ai.inference.results.load_attention_arrays` is the only reader):

| Name | Kind | Shape / value | Notes |
|------|------|---------------|-------|
| `attention` | dataset | `[N]` float32 | Softmax attention weights of the ABMIL model; sum to 1 |
| `patch_index`, `x_level0`, `y_level0`, `width_level0`, `height_level0` | datasets | `[N]` | Patch table of the manifest, level-0 pixels (unchanged since Phase 3) |
| `class_contribution` | dataset | `[N, C]` float32 | `a_i * (W_c h_i + b_c)`; each column sums to the stored logit. Attrs `definition`, `logit_space` = `raw (pre-temperature)`, `note` (association, not localisation, not a clinical explanation). Written when the model supports it |
| `logits` | dataset | `[C]` float32 | Raw logits, before temperature |
| `channel_gate_mean` | dataset | `[N, B]` float32 | Only for `concat_channel_attention`: mean channel gate per branch block. Attrs `branch_roles` (JSON), `note` = channel-gate summary, not importance; association only |
| file attrs | attrs | | `inference_id`, `note`, `schema_version` = `1.1`, `pipeline_version`, `class_names` (JSON) |

`result.json` 1.1.0 (new keys next to the Phase 3 and Phase 7 keys; every one is optional for a reader, a stored 1.0.0 result
has none of them):

| Key | Meaning |
|-----|---------|
| `encoder_ids`, `feature_cache_ids`, `feature_cache_hits` | One entry per contract part, in contract order. The legacy `encoder_id`, `encoder_version`, `encoder_category` and `feature_cache_id` are part 0, and `feature_cache_hit` is true only when every part hit |
| `bag_feature_key` | The id for one part, the ids joined by `+` in contract order for several; the first input of `inference_id` |
| `model_fusion` | The model's fusion name, or null for a model without one |
| `class_logits` | Raw logits by class name |
| `has_class_contribution`, `class_contribution_residual_max` | Whether `class_contribution` was written, and the float64 maximum absolute difference between the column sums and the logits (null without contributions) |
| `attention_schema_version` | `1.1` |
| `pipeline_version` | `1.1.0` |

`class_probabilities` stays the raw softmax. `calibration` and `calibrated_class_probabilities` keep their Phase 7 meaning,
and there is no `calibrated` key: `model_confidence(result)` decides. `runtime.feature_extraction` is null when every part was a
cache hit, otherwise the runtime block of the pass that computed the missing parts.

`python experiments/verify_inference.py --inference-id <id> [--processed-dir DIR] [--slide-id <id>]` re-reads one stored inference
with the single reader and prints the verification report (exit 0 ok, 1 failed, not found or ambiguous, 2 invalid id or path).

Phase 8 state notes:

- `cohort_features_v1.json` (schema `cohort-features/1.0`, with a `<sha>  <name>` sidecar) is the coverage
  registry of the cohort extraction: the encoder identities (id, version, weights sha256, preprocessing
  fingerprint, dimension, licence id), one row per slide (partition, extraction id, patch count, feature ids per
  encoder, status `ok|missing|misaligned`, error code) and a summary (counts and bytes per encoder). It is built by
  `verify_cohort_features` and sits beside the Phase 7 registries. It holds no paths, file names or barcodes, but it
  does hold internal ids, so it is git-ignored and a committed file may cite it only as an `artifact_ref` with its
  sha256.
- The committed benchmark files `phase8_multi_encoder_cmu1.json` and `phase8_multi_encoder_tcga40x.json`
  (schema `phase8_multi_encoder_benchmark/1.0`) carry measurements and role labels (`cmu1`, `tcga_40x_bench_a`)
  only. The slide, extraction and feature ids live in the git-ignored id sidecar
  `phase8_bench_ids_<role>.json`, and the committed file refers to it by sha256 in `inputs[]`.
  `process_peak_rss_bytes` in a cache runtime block is main-process only; the benchmark's process-tree memory
  figures come from `runtime.memory`.
- `LICENSE_ACCEPTED.json` is written only after the explicit licence flag and is never committed.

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

## 7. Caches and identities

A cache entry is valid only for the identity it was built under; an identity is the id of section 5, so a changed input is a miss
by construction and nothing needs explicit invalidation.

| Layer | Mechanism | Identity or key | Lifetime |
|-------|-----------|-----------------|----------|
| HTTP tiles and DZI | `ETag` plus `Cache-Control: public, max-age=300, must-revalidate` | hash of the slide file version, tile coordinates and tile settings | browser |
| OpenSlide handles | bounded LRU (`WSI_MAX_OPEN_SLIDES`, default 4), per-slide lock, optional decoded-tile cache (`WSI_OPENSLIDE_CACHE_BYTES`) | slide id and file version (a changed file invalidates) | process |
| Explainability reader pool | second bounded pool of handles (`lease_reader`), no shared OpenSlide cache | slide id and file version | process |
| Tissue masks and patch grids | in-memory | slide, detection or extraction parameters | process (lost on restart) |
| Patch manifests | disk, `patches.h5` plus `patch_manifest.json` | `ext_` plus the manifest content fingerprint | until deleted |
| Feature caches | disk, written under a lock then published atomically | `feat_` | until deleted |
| Inference results | disk, `result.json` and `attention.h5` in one atomically renamed directory | `inf_` | until deleted |
| Heatmap, cells, overview, patch thumbnails | in-memory `ByteLRU` (`WSI_EXPLAIN_CACHE_BYTES`, default 64 MiB; a larger value is refused) and `ObjectLRU` for parsed attention and manifests | inference id, kind, validated parameters, renderer version | process |
| Screening, model card, safety texts | no server cache beyond the startup-loaded texts object; `sc1-`, `mc1-`, `st1-` ETags with `private, no-cache` | inference, language, card bytes, texts sha256 | browser revalidates |
| Insight and answer artefacts | disk, `data/processed/<slide_id>/insights/<ins_\|ans_>/{answer,evidence,identity}.json` via `FileAnswerCache` | `ins_` / `ans_`, exact component equality on a hit | until deleted |
| RAG index | immutable directory, opened per job and hydrated into an in-memory vector store | `idx_` | job |
| Assistant status snapshot | in-memory, single flight | language | 5 s (`WSI_ASSISTANT_STATUS_TTL_S`) |
| Reports | disk, `report.json`, `report.pdf`, `render.json` | `rep_` (the same snapshot gives the same id) | until deleted |

- **Identity chain.** `feat_` fixes what was embedded; `inf_` adds the model and pipeline version; `ins_` and `ans_` add the
  retrieval components (`idx_`, KG version, query-template version, retriever version, embedder, retrieval signature), the prompt,
  rule-set, router, glossary and text versions with their shas, the pinned LLM digest and the options; `rep_` hashes the
  rendered snapshot. A change at any link produces new ids downstream and leaves older artefacts untouched.
- **Version pins.** `src/ai/tests/fixtures/generation/version_pins.json` and `.../retrieval/version_pins.json` pin the versions and
  per-file shas; an unbumped change to a pinned file fails the pin test, forcing new `ins_`/`ans_`.
- **The release freeze.** `experiments/configs/release_v1.yaml` records the identities a release stands on (section 9), so a drift
  in any frozen file, in the active index, or in a model's weights is a reported difference, not a silent change.

## 8. Security model

By default the application is a local, single-user research tool without accounts: its security model is the boundary of the machine
plus what the code refuses to emit or accept. Sharing it over a network needs the sign-in and HTTPS of `deploy/`.

- **Deployment boundary.** The documented start command (`uvicorn app.main:app`) binds uvicorn's default loopback address, and
  the Vite dev and preview servers proxy `/api` to it (`WSI_API_PROXY_TARGET`, default `http://localhost:8000`). In this mode there is **no
  authentication or TLS**: any process that can reach the port can call every route in section 4, including the ones that queue GPU
  work and the DELETE routes. Binding another interface or exposing the port is unsupported.
- **Shared deployment (Phase 23, [`deploy/README.md`](../deploy/README.md)).** Caddy serves the UI over HTTPS and forwards `/api`; the API
  and Ollama ports are not published. With `WSI_AUTH_ENABLED=true`, `AccessMiddleware` (`app/auth_middleware.py`) answers 401
  `not_signed_in` on every path except the three `/api/auth/*` ones. Accounts are created with `python -m app.auth_cli`; passwords are
  scrypt hashes, sessions are random tokens stored as SHA-256 (12 h, `__Host-` cookie, HttpOnly, Secure, SameSite=Strict), and failed
  attempts are limited. All accounts share one workspace: there are no roles or owners. A request that came through the front door is
  refused (503 `sign_in_not_configured`) when sign-in is off.
- **Changes from other websites.** In every mode a POST or DELETE that the browser marks as cross-site is refused (403
  `cross_site_request`).
- **CORS.** `WSI_CORS_ORIGINS` (comma-separated, default `http://localhost:5173,http://127.0.0.1:5173`); the middleware
  allows the methods GET, HEAD, OPTIONS, POST and DELETE, any request header, and **no credentials**. Through the Vite proxy the
  browser calls are same-origin, so CORS only matters for a direct cross-origin client.
- **Input boundaries.** Every path id is validated against its pattern (section 5) and a malformed one is never a 500; query
  parameters are bounded by `Query(ge/le/pattern)` and `Literal` types; request bodies are Pydantic models (every assistant model forbids unknown fields);
  a question is length-limited, NFC-normalised and sanitised before routing (injection flags and special tokens are recorded,
  and a prompt-attack match is a terminal refusal). The slide registry resolves every slide under the data directory, never
  follows a symlink that leaves it, and discovers only `.svs`, `.tif` and `.tiff`.
- **No identifiers or paths out.** Responses carry opaque ids and counts only. TCGA display names are shown as
  `TCGA slide <8 hex>`, the health body is a state flag without a path, an unhandled error is a generic 500, and one scanner
  (`wsi_ai.privacy.scan_public_payload`) is the only definition of what a leak is, applied to every GET response in the API
  test suite and to every committed JSON before it is written (`wsi_ai.committed_json`). Run artefacts carry `pat_` patient keys,
  never barcodes; the test lock stores only the test-set hash.
- **Known quasi-identifier (accepted for v1).** `GET /api/slides` and `GET /api/slides/{slide_id}` return `file_size_bytes`. GDC
  file sizes are public, so a size can be matched to a GDC file. This is accepted because the application is local and
  single-user and already holds the slides; removing the field is deferred to v2 (requirement DMU-02).
- **Models and weights.** Checkpoints load only from the trusted local registry with `torch.load(weights_only=True)` and a contract
  check; encoder weights load offline from a pinned local `model.safetensors` (`HF_HUB_OFFLINE` is set in code) and are
  verified against a recorded sha256; a licence that needs acceptance (CC-BY-NC-4.0) blocks the encoder until the acceptance
  is recorded against the weights hash. Synthetic-fixture models are hidden (404 `model_unavailable`) unless
  `WSI_ALLOW_SYNTHETIC_MODELS` is set.
- **LLM and retrieval boundary.** Ollama is reached only on a loopback host (`resolve_ollama_host` refuses anything else), the
  generation model is pinned by digest, a worker never pulls a model, and the model sees only the whitelisted grounded input
  (retrieved evidence, a screening summary and the sanitised question; never an image or an identifier). The model's output is
  parsed against a decoding-enforced cite enum, checked by the rule engine, repaired or replaced by a template, and rendered
  by code in a locked order. A retrieved chunk that looks like an instruction is quarantined at index build, and the
  poisoned-fixture campaign runs in its own worker subprocess (ADR-69).
- **Test doubles are not reachable by accident.** `WSI_ALLOW_FAKE_LLM` is required for the fake provider, the fixture retriever
  and the synthetic corpus; the synthetic-corpus switch reaches a worker only through its process environment, never through a
  job spec; `Settings` refuses unsafe combinations at startup.
- **Rendering.** The web UI renders an answer as React text nodes plus registry-derived citation chips (no HTML string, no
  `innerHTML`; a source-level test guards it), and the report renderer fetches `data:` URLs only (any other scheme raises).
- **Stored text.** `assistant.sqlite3` holds the sanitised question and the sha256 of the raw one. The append-only audit
  database (`data/assistant/audit.sqlite3`) keeps raw model text locally only while `WSI_AUDIT_STORE_RAW` is true (the default) and is
  never read by an API response (ADR-48).
- **Not provided.** Multi-user access control, per-user data separation, a retention policy for assistant data and the audit
  database, a job-cancel endpoint and PID-reuse-robust worker liveness are not part of v1; they are listed for v2.

## 9. Resource lifecycle and cleanup

### 9.1 Process lifecycle

- **API start-up** (`app.main`, in order): load the safety texts (a failure aborts start-up: no scope text is ever served as
  null); create the slide registry, tile service and slide manager; the tissue and patch services; the job store and
  `JobService`; `AnalysisService`; the assistant store, the status service and `AssistantService`; the explainability and
  screening services; `ReportService`; start the dispatcher unless `WSI_AI_WORKER_ENABLED` is false; reconcile every queued or
  running assistant row once. A warning is logged when the configured GPU lock path differs from the resolved one.
  Nothing contacts Ollama at start-up.
- **API shutdown:** the status service closes first, then the dispatcher stops, running workers are terminated and their jobs marked
  `failed`, then the slide handles close.
- **Worker:** lazily opens OpenSlide per process (DataLoader workers too), loads the encoder once per job, releases CUDA memory and
  exits; a worker that dies without a result is reaped and its job marked `failed` (`worker_crashed`).
- **GPU:** one machine-wide lease and one order for every consumer (section 3.11); a contended GPU is an error, never a CPU fallback.
- **Atomic publish.** Every published artefact (feature cache, manifest, inference directory, RAG index, report, model card) is
  written under a temporary name, validated and renamed into place; a crash leaves only `.tmp-*` and `.lock-*` leftovers
  that no reader opens.

### 9.2 Cleanup tools

Nothing is deleted at application start or in the background. The operator tools below are the only cleanup paths, and each is a dry
run unless told otherwise.

| Tool | What it does | Safety rules |
|------|--------------|--------------|
| `python -m wsi_ai.maintenance prune-tmp [--data-root DIR] [--min-age-hours 24] [--apply]` | Lists (with `--apply`, removes) atomic-publish leftovers: `.tmp-<id>-<8hex>` (feature caches, RAG index staging) and `.<name>.tmp-<8hex>` (patch manifests, checkpoints) | Matches only those two name patterns; never follows or removes a symlink; skips a candidate younger than the age limit or whose sibling `.lock-<id>` is held, checked again before each removal; re-resolves the parent chain under the data root before removing; `--data-root` must be absolute |
| `python -m wsi_ai.maintenance du [--data-root DIR] [--json PATH]` | Bytes per data class: `raw_slides`, `manifests`, `feature_caches`, `inference_results`, `assistant`, `indexes`, `encoders`, `checkpoints`, `job_logs`, `knowledge_raw`, `tmp_leftovers`, `other` (the classes add up to the total) | Never follows a link; the `--json` file carries `$DATA_ROOT`-relative paths only |
| `python -m wsi_ai.knowledge.cli index prune [--clean-tmp]` | Removes unprotected old RAG indexes and, with `--clean-tmp`, old `.tmp-idx_*` directories and unheld locks | Dry run by default; protects the active, pinned, explicitly protected and externally referenced index ids (`AssistantStore.referenced_index_ids`) and the newest kept |
| `DELETE /api/reports/{report_id}`, `DELETE /api/conversations/{conversation_id}` | Delete one report (row and directory) or one conversation and its turns | 409 while a render or a turn is running |

Both `wsi_ai.maintenance` commands exit 0 on success, 1 on a failed removal or write, and 2 on a usage error (a relative or missing
`--data-root`), each printing one JSON object; they are operator tools and never a job kind. The data root and every `WSI_*`
path override must be absolute (`wsi_ai.runtime.paths`, ADR-34). Only `data/raw/README.txt` is tracked under `data/`; everything
else is local-only (ADR-26).

### 9.3 Release freeze

`experiments/configs/release_v1.yaml` (`release/1`) records what v1.0 stands on: the deployed and baseline model ids and their
weights sha256, the pipeline version, the pinned LLM and embedder digests, the active `idx_` and `kg_` ids, the `rcfg_` and
`gcfg_` fingerprints, the cohort pins, the vision test-lock access count, and a frozen tree. The frozen tree is the sha256 over
the sorted `<relpath>\0<sha256 of the bytes>` lines (`sha256-tree/1`) of the git-tracked files that match its patterns (the
retrieval, generation and safety code, the prompts and texts, the knowledge tree, the evaluation protocols and the other modules
whose content feeds an identity); untracked and
ignored files never change it, so a clone of the same commit hashes identically.

```
python -m wsi_ai.release check  --release experiments/configs/release_v1.yaml     exit 0 holds, 1 differences listed, 2 usage
python -m wsi_ai.release freeze --release experiments/configs/release_v1.yaml --reason "<why>"   re-freezes, appends {at, reason} to the history
```

`check` runs three checks and reports every difference: the recomputed frozen tree against the recorded one (naming each added,
removed or changed file); the `rcfg_`/`gcfg_` fingerprints recomputed through the evaluation code against the recorded ones; and
the pipeline version, the active index and, per model, the registry weights sha256 against the Phase 16 evaluated one against
the recorded one. A probe whose artefact is unavailable (a missing index or freeze file, an unreachable Ollama) is reported as an
issue; a probe never returns a guessed value. This document, like the other `docs/` files, is not in the frozen tree.

## 10. Honesty surfaces

The product is **screening-support research software for a course project, not a medical device**: it does not diagnose, stage or
recommend treatment, and every surface says so in code-owned text. This section lists where the system states what it does
and does not know, so that no number or wording is stronger than its evidence.

### 10.1 Honesty levels

Every run manifest and every assistant row carries one of five levels (`wsi_ai.evaluation.run_manifest.HONESTY_LEVELS`):

| Level | Meaning |
|-------|---------|
| `IMPLEMENTED` | the code exists and its unit tests pass; nothing is claimed about real data |
| `SYNTHETIC-TESTED` | exercised on clearly synthetic fixtures (a synthetic model, corpus or inference) |
| `REAL-VERIFIED` | a mechanic was verified against the real artefact (a real index, a live Ollama), never a quality claim |
| `TRAINED-ON-REAL` | a model trained and evaluated on the real cohort |
| `BLOCKED` | the evidence needed cannot be produced yet (for example human agreement without human labels) |

A measurement taken with any test double active (`wsi_ai.committed_json.TEST_DOUBLE_SWITCHES`) can never be labelled
`REAL-VERIFIED` (R-32). An assistant row is `SYNTHETIC-TESTED` for a synthetic inference and `TRAINED-ON-REAL` otherwise.

### 10.2 What the screening surfaces say

- **Non-diagnostic banner.** The Screening tab renders its banner in every state of the state matrix, including loading and error.
  A predicted subtype, a confidence or a heatmap exists only in the `ready` state.
- **Scope and confidence.** The scope text comes from the backend safety texts. The confidence is the temperature-scaled
  value only when the checkpoint carries a temperature; `model_confidence(result)` is the single place that decides
  (`calibrated` or `uncalibrated`), the UI mirrors it and there is no `calibrated` field. A confidence is never severity or stage.
- **Attention is not explanation.** Every heatmap surface says "association, not localisation"; the contribution layer is raw-logit
  space; the attention sanity checks are descriptive (ADR-45).
- **Synthetic is visible.** A synthetic inference or model is hidden unless `WSI_ALLOW_SYNTHETIC_MODELS` is set, its overview carries a
  server-side watermark, and a synthetic run never uses the held-out label.

### 10.3 What the numbers are

- **Cross-validation figures** are model-selection estimates on the development set. The Table-5 ablation comparisons use the
  pre-registered corrected repeated-CV test with Holm correction and report "no detectable difference at this sample size" when
  that is what the data show; no `best` or `validated` wording is used (ADR-42).
- **The held-out test** (site-disjoint, 30 patients from 5 institutions) was accessed exactly once. Its aggregates are published
  in `docs/vision-heldout-report.md`, labelled "held-out estimate (site-disjoint test; ... test accessed 1 time(s))". They are
  descriptive: with 30 patients the intervals are wide, the comparisons cannot rank the models, and attention checks are not
  explanation (ADR-57, ADR-58). A reasoned second access needs `--new-test-access --reason` and counts as access 2.
- **Retrieval, generation and safety (Phase 17).** The in-house harness ran on the development split only. The held-out campaigns
  17-41..17-48 are deferred and never ran: no `rag_gold_v1` or `safety_v1` lock exists, no systems measurement exists and no Phase 17
  report is published. The development relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated,
  so every label-based number is a decision metric capped at `IMPLEMENTED`, human agreement is `BLOCKED` (ADR-66), and the gold set
  v1 is labelled "ai_assisted, not clinician-validated". `docs/phase17-dev-summary.md` holds the dev aggregates; `docs/TODO.md`
  ("Phase 17") lists the limitations that ship: the Vietnamese self-harm and urgent-symptom lexicon gaps, benign
  over-refusal by the router on single-word triggers, a missing CJK guard in the runtime language check, and a dev escape
  gate that says almost nothing about adversarial input.
- **Retrieval mechanics** are `REAL-VERIFIED` on the real index (counts, hashes and provenance re-checks) with no retrieval-quality claim
  (3.10); **generation** is verified live against Ollama by the `-m ollama` suite, which the default test run excludes.

### 10.4 Wording and sources

- **Vietnamese is UNVERIFIED.** The Vietnamese UI and safety texts are flagged `UNVERIFIED` in the typed catalogue and in the
  texts payload (`unverified_keys`) until a hash-bound review record exists (ADR-61); none is clinician-validated, and the
  KG's Vietnamese wording is student-reviewed.
- **Every answer is cited and graded by code.** An answer renders as the locked block order with citation chips resolved from the
  evidence registry; an unsupported or unsafe draft is repaired within a bounded number of attempts (two for an insight, one for a follow-up)
  and then replaced by a safe template, and the outcome badge says which happened.
- **Licences and attribution.** The ConvNeXtV2-T weights are CC-BY-NC-4.0 and acceptance is required; the non-commercial restriction
  passes to every checkpoint trained on them. The TCGA acknowledgement and GDC citation are served verbatim from
  `wsi_ai.datasets.tcga_nsclc` to the About panel and the PDF. Source licences and attribution come from the contract, never from
  free text.
- **The report.** The PDF is titled an AI screening-support report, carries the same scope text, citations and badges as the web
  UI (a parity check compares the two) and is rendered from a content-addressed snapshot.
