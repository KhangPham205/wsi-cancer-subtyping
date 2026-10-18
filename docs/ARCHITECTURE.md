# Architecture — Phases 1–3 (Viewer, Image Processing, AI Analysis) plus Phase 5 contracts, the Phase 7 baseline, the Phase 8 dual-path encoders and the Phase 9 inference 1.1 path

> Verified against source as of 2026-09-23; the Phase 5 modules and on-disk
> state were added on 2026-10-12, the Phase 7 modules, CLIs and artifacts on 2026-10-16
> (section "Phase 7: baseline MIL on real data"), the Phase 8 encoders, multi-encoder extraction,
> API additions and artifacts on 2026-10-17 (sections "Phase 8 read-once multi-encoder extraction",
> "Phase 8: dual-path encoders", API contracts and On-disk artifacts), the Phase 9 multi-part prediction
> flow and the `attention.h5` 1.1 / `result.json` 1.1.0 artifacts on 2026-10-18 (sections "Phase 9 multi-part
> prediction" and "Phase 9 inference artifacts"). Rationale: `docs/DECISIONS.md`.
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
| AnalysisService | `services/analysis_service.py` | Manifest readiness, encoder availability, feature/inference IDs, job submission, status aggregation; model-card summary for `/models` behind an mtime-keyed cache (Phase 7) |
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
| `features/encoder_specs.py` | no | Three-encoder registry with licence fields (`license_id`, `license_url`, `license_requires_acceptance`), preprocessing config/fingerprint (`resize_backend`, `antialias`), weights availability incl. the sha-bound licence acceptance (Phase 8) |
| `features/weights.py` | CLI | Explicit, checksum-verified weight download; `download`, `accept` and `status`; writes `LICENSE_ACCEPTED.json` (Phase 8) |
| `features/timm_backbones.py` | yes | Offline timm builder: forces `HF_HUB_OFFLINE` before the first timm import and loads the pinned local `model.safetensors` strictly, no pickle (Phase 8) |
| `features/encoder.py` | yes | `load_encoder`, `preprocess_patch`, `preprocess_uint8_batch` (GPU resize), `Encoder.encode_batch` |
| `features/patch_dataset.py` | yes | On-demand patch dataset, per-process OpenSlide handle; `raw=True` yields the exact Phase 2 uint8 pixels (Phase 8) |
| `features/extractor.py` | yes | Bounded DataLoader extraction, autocast, OOM policy, runtime metadata; `extract_features_multi` reads each patch once for N encoders (Phase 8) |
| `features/multi_encoder_benchmark.py` | no | Phase 8 benchmark artefacts: id sidecar, committed role-label JSON writer and privacy checks, dual-config and memory rules, cohort parameters (Phase 8) |
| `features/feature_store.py` | no | Feature identity, incremental locked writer (`finalize` then `publish`), validated reader, `feature_job_key` for composite jobs |
| `models/abmil.py` | yes | Gated-attention ABMIL, exact chunked pooling |
| `models/checkpoint.py` | lazy | Checkpoint contract, compatibility checks, safe save/load |
| `models/model_registry.py` | lazy | Trusted registry listing/loading by `model_id` |
| `models/factory.py` | lazy | Architecture registry, `build_model` (ADR-32) |
| `tasks/*` | no | `TaskConfig`, labeled CSV validation, leakage-free splits |
| `tasks/splits.py` | no | Single splits plus repeated site/patient CV: `CVConfig`, `make_cv_split`, `SITE_CV_5X3`, `cv-split/1.0` reader/writer (ADR-33) |
| `training/*` | yes | Bag datasets from caches (multi-part bags), training with validation selection |
| `training/runner.py` | yes | `run_training` seam under `experiments/train_mil.py` (ADR-32, ADR-34); Phase 7: `CVContext`, `run_cv_unit`, `run_refit`, `TrainingDivergedError`, the `calibration` argument (ADR-36, ADR-37) |
| `datasets/cohort_batch.py` | no | Batch-prepare decisions: pilot selection, the eleven failure codes and redaction, worker-trial rule, committed pilot benchmark, `check_prepare_report`, `write_cohort_extractions` (Phase 7) |
| `tasks/cv_freeze.py` | no | Build, assert and verify the frozen `cv_split_v1.json` with per-slide extraction pins (Phase 7, ADR-36) |
| `evaluation/cv_analysis.py` | no | Out-of-fold loading, corrected-CI summary, pooled bootstrap, pooled and cross-fitted temperature, `scan_run_dir`, `render_report_md` (Phase 7) |
| `evaluation/refit_rule.py` | no (stdlib only) | The protocol v3 refit rule and its chance-level guard, shared by `refit_model.py`, `register_model.py` and the Phase 9 refits: `refit_epochs` (E, the lower median of the CV units' best epochs), `refit_training_overrides` (E epochs, constant shared learning rate, no early stopping, final weights), `evaluate_refit_guard`, `canonical_refit_block` (Phase 7, ADR-38) |
| `evaluation/bias.py` | no | Acquisition metadata, site and scanner probes, confounder-only baselines, strata (Phase 7) |
| `models/model_card.py` | no | `model-card/1.0`: build, validate, load bound to the weights sha (Phase 7, ADR-37) |
| `evaluation/metrics.py` | no | Accuracy, macro-F1, balanced accuracy, confusion matrix, per-class P/R/F1/AUROC |
| `evaluation/calibration.py` | no | ECE, reliability bins and temperature scaling |
| `evaluation/uncertainty.py` | no | Wilson interval and the patient-cluster stratified bootstrap |
| `evaluation/stats.py` | no | The single implementation of intervals and paired tests (R-36) |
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
| `workers/job_store.py` | no | SQLite job state machine |
| `workers/analysis_worker.py` | yes | Worker entrypoint, progress reporting, error classification |

### Frontend (`src/frontend/src/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| App | `App.tsx` | Layout, Phase 2/3 state, refresh wiring |
| API client | `services/api.ts` | Typed fetch wrappers for Phases 1–3 |
| WSIViewer | `features/wsi-viewer/` | Single OSD viewer: tiles, tissue overlay, ROI, patch grid |
| ProcessingPanel | `features/processing/` | Tissue detection, ROI, grid preview, Extract & Save |
| AnalysisPanel | `features/analysis/` | Patch data → features → model → prediction; job progress; unavailable states; Phase 7: calibrated model confidence, scope line, model-card line |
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

### Phase 9 multi-part prediction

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
  stays exact (see "Phase 9: the dual-path model and the ablation").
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

### Phase 8 read-once multi-encoder extraction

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

### Phase 8: dual-path encoders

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

## Phase 7: baseline MIL on real data

The V0 baseline (ABMIL on frozen `resnet50_trunc_imagenet` features) is trained and cross-validated on the
TCGA-NSCLC cohort without ever touching its held-out test set. Decisions: ADR-36 (the CV runner and its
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
| `freeze_cv_split.py` | protocol, extraction registry | `cv_split_v1.json` + `.sha256`, `freeze_split` run manifest | writes once (exit 3 on overwrite), `--verify` byte-compares |
| `run_cv.py` | frozen split, pinned features, protocol, V0 config | `--pilot-g`: `pilot_g.json`; `--record-pilot-g`: protocol v2 + shared-hparams file; `--record-refit-rule <CV run>`: protocol v3 (the refit rule and guard, one amendment; the CV run is only read); default: a `cv_v0` run | `--preflight`, `--check-protocol`, `--resume`; one lease per invocation; a complete run calls `analyze_cv` in process |
| `analyze_cv.py` | a complete CV run, `slides_qc.csv` | `cv/summary.json`, `calibration/`, `bias/`, `REPORT.md` | idempotent, CPU only |
| `refit_model.py` | a complete CV run, protocol v3 | `refit_v0` run: `report.json`, `run_manifest.json`, calibrated checkpoint 1.1 | one `gpu_session(purpose="refit")`; refused (exit 2) under a protocol without the v3 rule; trains E epochs, keeps the final weights, then the chance-level guard judges them: exit 9 (`refit_uninformative`, manifest status `refused_uninformative`) keeps the run as evidence and it is never registrable; manifest status is `finalizing` until the lock comparison, the guard and the scan pass, then `completed` (or `refused_test_lock` / `refused_test_ids`, exit 4) |
| `register_model.py` | checkpoint, CV run, refit run | the registry entry with `model_card.json` | `--dry-run` runs every check and prints the card as JSON without writing; exit 7 invalid card or inputs, or an unregistrable refit (no recomputable guard pass, pre-v3 rule, a recorded held-out access, a temperature at its bound), exit 8 shortcut review |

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

## API contracts

All under `/api`. Errors: `{error: {code, detail}}`, no internal paths.

| Method | Path | Notes |
|--------|------|-------|
| GET | `/health`, `/slides`, `/slides/{id}` | Phase 1 |
| GET | `/slides/{id}/slide.dzi`, `/slides/{id}/slide_files/{L}/{C}_{R}.jpeg` | Phase 1, ETag |
| POST/GET | `/slides/{id}/tissue-mask[/{mask_id}[/overlay]]` | Phase 2 |
| POST | `/slides/{id}/patches/preview`, `/slides/{id}/patches/extract` | Phase 2 |
| GET | `/slides/{id}/patches/{extraction_id}/preview/{patch_id}` | Phase 2, JPEG |
| GET | `/encoders` | Encoder specs + weight availability; Phase 8 adds `library`, `license_id`, `license_url`, `license_requires_acceptance`, `license_accepted`, `weights_size_bytes` |
| GET | `/models` | Trusted checkpoints (synthetic fixtures hidden); Phase 7 adds the model-card summary fields (below); Phase 8 adds `ModelInfo.encoder_ids` (the checkpoint's encoder list, `[encoder_id]` for single-encoder models); Phase 9 adds `fusion`, `deployed`, `refit_note` and `calibration_note` (all optional; empty without a valid card) |
| GET | `/slides/{id}/analysis-status` | Aggregate for the AI panel |
| GET | `/slides/{id}/patch-extractions` | Saved manifests (`ready`/`stale`/`empty`) |
| GET | `/slides/{id}/features`, `/slides/{id}/features/{feature_id}` | Caches / status; the status response carries `feature_ids`, `encoder_ids` and `caches` (request order) next to the part-0 `feature_id`, `encoder_id`, `cache`; a part of a composite job is also found by its own `feature_id` |
| POST | `/slides/{id}/features/extract` | 200 cached · 202 queued/running. Phase 8: body takes `encoder_ids` (1 to 4, unique ids), mutually exclusive with `encoder_id` (both set: 422); unknown id 422 `unknown_encoder`; unavailable (weights missing or licence not accepted) 409 `encoder_unavailable`; one job for the missing parts under a composite dedup key |
| POST | `/slides/{id}/predict` | 200 stored result · 202 job · 404 `model_unavailable` · 422 `incompatible_model`. Phase 9: a multi-encoder (dual-path) model is accepted and submits one `inference` job; the Phase 8 refusal is gone. A missing branch weight is 409 `encoder_unavailable` and a checksum or fingerprint mismatch 422 `incompatible_model`, both naming `part k (role)` and creating no job |
| GET | `/inference/{inference_id}`, `/jobs/{job_id}` | Status/result; Phase 9: the result carries the nine optional 1.1.0 fields, the status response carries `feature_ids`, and a stored 1.0.0 result still validates |

## On-disk artifacts (outside `src/`)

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
data/jobs/gpu.lock, gpu.lock.json                         GPU lease (flock) and holder sidecar
data/eval_locks/<task_id>/<test_set_sha256>.json          held-out test lock (+ .lock while written)
data/splits/                                              cv_split.json files and cohort registries (git-ignored); Phase 7: <task_id>/cohort_extractions_v1.json, cv_split_v1.json
experiments/runs/<run>/report.json, split.json, checkpoint/<model_id>/
experiments/runs/<run>/run_manifest.json                  run-manifest/1.0 (repo-relative paths only)
experiments/runs/<run>/test/test_access.json              test-access/1.0 record of a held-out access
experiments/runs/<run>/{pilot_g.json, cv/, calibration/, bias/, REPORT.md}   Phase 7 pilot-G and CV runs (see "Phase 7: baseline MIL on real data")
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
```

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
