# TODO — Prioritized Actionable Checklist

> Single source of truth for task status. Verify against code before acting.
> Last updated: 2026-10-18.
> Mark `[x]` only when verified. See `docs/PLAN.md` for roadmap.

## Phase 1 — Completed (verified 2026-09-20)

- [x] Backend scaffolding (`src/backend/pyproject.toml`, app package structure)
- [x] Config + slide registry (`app/core/config.py`, `services/slide_registry.py`)
- [x] Slide manager + OpenSlide metadata (`services/slide_manager.py`)
- [x] DeepZoom tile service + API endpoints (`services/tile_service.py`, `api/routes/`)
- [x] Error handling + structured responses (`errors.py`)
- [x] FastAPI app factory + lifespan (`main.py`)
- [x] Backend tests: 28 passed, 2 skipped (`pytest -q`)
- [x] React + Vite + OpenSeadragon frontend (`src/frontend/src/`)
- [x] Metadata panel, slide browser, coordinate readout, status bar
- [x] HTTP caching (ETag + Cache-Control) on tiles and DZI
- [x] Frontend unit tests: 10 passed (`vitest run`)
- [x] TypeScript typecheck clean (`tsc --noEmit`)
- [x] Vite build success (`vite build`)
- [x] Playwright browser integration: 1 passed (`playwright test`)
- [x] Performance measured (`perf_results/phase1.json`, synthetic 4096×4096)
- [x] Documentation: README, `.env.example`, `docs/phase1-viewer.md`
- [x] Phase 1 committed (`02efb84`)
- [x] Fix extension list in docs → `.svs`, `.tif`, `.tiff` only

## Phase 1 — Remaining limitations

- [x] **Real .svs integration tests.** Fixed the test's data path (it pointed at
      `src/data/raw`) and its namespaced-DZI assertion; 2 tests pass on CMU-1.svs
      (2026-09-23).
- [ ] **Performance on real WSI.** Measured only on synthetic 4096×4096 TIFF.
      Large real SVS (>10 GB) behavior under sustained load is unverified.

## Phase 2 — WSI Image Processing ✅ Completed (verified 2026-09-20)

Dependency-ordered. Does not assume 40× or equate pyramid level with magnification.

### 2.1 Foundation
- [x] Create `src/ai/` Python package (`wsi_ai`) for reusable image-processing algorithms.
- [x] Define tissue segmentation interface (`TissueDetectionConfig`, `TissueMaskResult`,
      `detect_tissue`) — configurable, returns mask + level-0 scale metadata.
- [x] Implement MPP/magnification resolution from slide metadata with missing-data handling
      (`coordinate_transform.py`, `patch_extraction.py`).

### 2.2 Tissue detection
- [x] Implement tissue/background segmentation in `src/ai/imaging/tissue_detection.py`
      (HSV + Otsu, configurable, morphological cleanup, connected-component filtering).
- [x] Add backend API endpoints for tissue mask generation (`api/routes/tissue.py`).
- [x] Add tissue-mask overlay on the WSI viewer (`WSIViewer.tsx`, OSD overlay API).

### 2.3 ROI & patch extraction
- [x] Implement interactive ROI selection via OpenSeadragon (`WSIViewer.tsx`, drag mode).
- [x] Convert ROI to level-0 WSI pixel coordinates (`coordinate_transform.py`).
- [x] Implement patch extraction from original SVS at target resolution
      (`patch_extraction.py` — `target_mpp` / `native_level` modes).
- [x] Ensure deterministic, reproducible extraction (same config → same coords;
      `patch_sampling.py` grid generation, no random sampling).
- [x] Implement chunked processing with bounded memory (on-demand `read_region`,
      no full-res load; `patch_service.py` streams patches).
- [x] Add tissue coverage calculation and configurable patch filtering
      (summed-area table in `patch_sampling.py`, `min_tissue_fraction` filter).

### 2.4 Visualization & persistence
- [x] Patch-grid visualization and selected-patch inspection (`WSIViewer.tsx` canvas
      overlay, `ProcessingPanel.tsx` workspace).
- [x] Persistent patch coordinates and metadata (HDF5 + JSON manifest,
      `patch_service.persist_extraction`).
- [x] Backend API endpoints for patch list + extraction (`api/routes/patches.py`).

### 2.5 Tests
- [x] Unit tests for segmentation, coordinate conversion, patch extraction
      (`src/ai/tests/` — 58 passed).
- [x] Integration tests (synthetic; real SVS if available) — backend 54 passed,
      2 skipped; real SVS integration 7 passed against CMU-1.svs.
- [x] Verify mask overlay alignment with viewer (real SVS integration tests).

### Phase 2 — compatibility fixes made during Phase 3 (2026-09-23)
- [x] Manifest writer moved to `wsi_ai/imaging/patch_manifest.py` (same format,
      atomic publish) + reader; backend delegates to it.
- [x] Thumbnail/mask-ID/slide-ID helpers shared from `wsi_ai` (no duplicates).
- [x] Test fixtures isolate `processed_dir` (tests wrote into `data/processed/`;
      the leaked synthetic manifest `slide_5ba9d48a1b38abdf/` can be deleted).
- [x] `POST /patches/extract` still returns an absolute `output_dir` (minor leak)
      (fixed in Phase 4 / 04-01; `/api/health` data dir also removed).
- [ ] Tissue thumbnail reads a whole pyramid level; a non-pyramidal WSI would be
      read at full resolution (no such slide in use).

## Phase 3 — Feature Extraction, MIL & Inference (2026-09-23)

Status legend: **I** implemented · **S** tested with synthetic fixtures ·
**R** verified on real SVS · **L** trained/evaluated on real labeled data.

- [x] Task / label / split contracts (`wsi_ai/tasks/`) — I, S
- [x] Streaming patch dataset reusing Phase 2 `read_patch` — I, S, R (byte-identical to preview)
- [x] Frozen encoder `resnet50_trunc_imagenet` (ImageNet baseline) + weights CLI — I, S, R
- [x] Batched extraction: device policy, fp16/fp32, OOM split policy — I, S, R (CUDA)
- [x] Versioned, atomic, locked feature cache — I, S, R (CMU-1: 4524×1024, 18.4 MB)
- [x] ABMIL (variable bags, empty-bag error, exact chunked inference) — I, S
- [x] Training pipeline (patient-grouped split, val selection, test once) — I, S
- [x] Metrics (accuracy, macro-F1, confusion, per-class P/R/AUROC) — I, S
- [x] Checkpoint contract, trusted registry, safe loading — I, S
- [x] Inference pipeline + result/attention persistence — I, S (real features: mechanics only)
- [x] Background worker + SQLite job store + dispatcher — I, S, R
- [x] Backend API (10 endpoints) — I, S, R
- [x] Frontend AI Analysis panel — I, S (vitest + Playwright)
- [x] Performance measured (`experiments/benchmarks/`, numbers in `docs/phase3-report.md`)
- [x] **BLOCKED — real labeled dataset.** Needed to train/evaluate (L). See
      `experiments/README.md` for the exact steps.
      Closed at L (Phase 7): CV estimate; held-out test pending Phase 16 (cohort of 150 TCGA-NSCLC slides, Phase 6).
- [x] **BLOCKED — trained checkpoint.** Without it the app correctly reports
      "Model unavailable — training/checkpoint required."
      Closed at L (Phase 7): CV estimate; held-out test pending Phase 16 (V0 registered 2026-10-17, card says
      "Held-out test: not yet evaluated").
- [ ] Optional: pathology foundation-model encoder (needs license/access approval).
- [ ] Patient-level prediction unit (contract exists; training/inference are slide-level only).

## Phase 4 — Feasibility spikes & repo hygiene (milestone v1.0)

Plan: `.planning/phases/04-feasibility-spikes-repo-hygiene/`. Legend as in Phase 3
(**I** implemented · **S** synthetic tests · **R** real-hardware measurement).

- [x] HYG-01 `data/` git boundary (`/data/*` block, anchored `/lib/`) + `test_repo_hygiene.py` — I, S (04-01)
- [x] HYG-02 MPP tolerance and explicit patch-count limits — I, S, R (04-02; R = real CMU-1 identity gate; the tolerance path itself was not run on a real 20x slide, no role C)
- [x] HYG-03 No filesystem path in Phase 2 JSON responses (extract, health) — I, S (04-01)
- [x] Spike framework `experiments/spikes/spikelib.py` + benchmark JSON guard — I, S (04-01)
- [x] SPK-01 Qwen2.5-7B runtime — R (04-03; verdict fallback on the swap criterion only, D2 kept by the user, swap risk open)
- [x] SPK-02 bge-m3 embedder + qdrant `:memory:` — R (04-03; go)
- [x] SPK-03 timm encoders on torch 2.14 — R (04-04; go, fp16 for both)
- [x] SPK-04 GDC download and J2K decode — R (04-04; direct API, low throughput, J2K usable)
- [x] SPK-05 WeasyPrint 70 Vietnamese PDF — R (04-04; go)
- [x] ADR-26 Repository data boundary and benchmark JSON policy — Accepted (04-01)
- [x] ADR-27 MPP tolerance and patch-count limits — Accepted (04-02)
- [x] ADR-28..31 spike go/fallback decisions — accepted by the user 2026-10-11 (ADR-29 amended: D2 kept, swap risk open)
- [x] Estimates ledger `experiments/benchmarks/estimates_ledger.json` and `docs/phase4-report.md` (04-04)
- [ ] Before Phase 13 sets its LLMSpec pins: re-measure SPK-01 in a quieter window (ADR-29 open risk)

## Phase 5 — Training & evaluation contracts (milestone v1.0)

Plan: `.planning/phases/05-training-evaluation-contracts/`. Legend as in Phase 3
(**I** implemented · **S** synthetic tests · **R** real-hardware verification).
No requirement below was trained or evaluated on real labelled data; the levels
are the ones reached, nothing is rounded up.

- [x] CV-01 Repeated site/patient CV: `make_cv_split`, `SITE_CV_5X3`, `cv-split/1.0` — I, S
- [x] CV-02 `site_id` / `fold` columns, `patient_key`, `TaskConfig.extra` in outputs — I, S
- [x] CV-03 `site_preserved_kfold` with site-disjointness checks — I, S
- [x] CTR-01 Checkpoint contract 1.1 (`encoders[]`, `calibration`) and the model factory — I, S
- [x] CTR-02 Extraction-grouped multi-part bags — I, S
- [x] CTR-03 Contract-order bag key feeding `inference_id`; single-encoder ids unchanged — I, S
- [x] CTR-04 `check_features_compatibility` across parts, regression pins — I, S
- [x] TRN-01 `TrainingConfig` additions, paper-defaults recipe, `run_training` seam — I, S
- [x] EVL-01 Evaluation library (metrics, calibration, uncertainty, tests) — I, S
- [x] EVL-02 Run manifest writer and held-out test lock — I, S
- [x] EVL-03 Pre-registration template `experiments/configs/eval_protocol.yaml` — I (a template; frozen by Phase 7)
- [x] RUN-01 GPU lease, Ollama unload, two-stage headroom — I, S, R (REAL-VERIFIED:
      `experiments/benchmarks/gpu_lease_live.json`, `passed: true`; the worker job and the
      `train_mil.py` run both completed on `cuda:0` after the lease unloaded a loaded
      `qwen2.5:7b-instruct-q4_K_M`; that 4.68 GB model was only partly GPU-resident on the
      4 GB card, about 2.0 GiB in VRAM, and the pass rule does not require full residency)
- [x] ADR-32..34 recorded in `docs/DECISIONS.md` (ADR-25 stays reserved for Phase 14)
- [x] Suites green: wsi_ai 577 passed, 1 skipped · backend 153 passed · experiments 237 passed,
      1 skipped · vitest 16 · Playwright 1 (see `AGENTS.md`)
- [x] Real labelled training and evaluation (L) remain BLOCKED until the cohort exists (Phases 6-7)
      Closed at L by Phase 7 (CV model-selection estimate; held-out test pending Phase 16), see the Phase 7 section
- [ ] The privacy scan of `gpu_lease_live.json` is skipped until `wsi_ai.privacy` lands (06-01)

## Phase 6 — TCGA-NSCLC cohort (milestone v1.0)

Plan: `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/`. Legend as in Phase 3
(**I** implemented · **S** synthetic tests · **R** verified on the real data). Runbook:
`docs/dataset-tcga-nsclc.md`; decision: ADR-35. The cohort is data only: no classification
performance exists yet. Levels below are the final ones recorded by plan 06-22; nothing is rounded up.
Real cohort: `coh_753356f030c51ef1`, 150 slides (75 LUAD + 75 LUSC, 28 sites, test 15 + 15 on 5 institutions),
all downloaded, MD5-verified and QC-passed; `qc_final_v1.json` is `complete`.

- [x] DATA-01 GDC metadata freeze, label rule, `X_*` exclusions, institution sites — I, S, R
      (real freeze of Data Release 46.0 with no drift, 792-row frame, annotation and alias sign-off by the user)
- [x] DATA-02 Within-site balanced hash-rank draw, site-disjoint test, `fold` column — I, S, R
      (`verify` exit 0 after the one reserve replacement, `SHA256SUMS.v1` committed, loader accepts the cohort with files present)
- [x] DATA-03 Header probe and magnification policy — I, S, R (792 of 792 slides probed ok; `auto` resolved to `balance`)
- [x] DATA-04 Resumable MD5-verified downloader (`download.py fetch|status|prune`) — I, S, R
      (pilot throughput in the runbook; `status` verified 150 == selected 150, failed 0)
- [x] DATA-05 Slide QC, blinded contact sheet, failure intake, reserve replacement — I, S, R
      (150 of 150 QC pass, `qc/manual_review.csv` has no blank decision, `qc_final_v1.json` complete; the review detail
      text in the file is labelled "AI visual QC")
- [ ] DATA-06 stays **Partial** at Phase 6 exit: constants, README and runbook texts, redaction and the `wsi_ai.privacy`
      API scan are I, S; the About-data render is Phase 10 and the PDF render with the RPT-03 `pdftotext` check is Phase 15
- [x] ADR-35 recorded in `docs/DECISIONS.md` (ADR-25 stays reserved for Phase 14)
- [x] Throughput of parallel download streams measured in the 06-21 pilot (assumption A1) and written into the runbook
- [x] `download.py prune --apply` was dry-run first; the unselected spike slides and the one replaced slide are in `quarantine/` (moves only)
- [ ] **Registry live refresh.** `slide_registry.py` caches its listing keyed on the top-level data directory's modification
      time, so the backend lists new or pruned cohort slides only after a restart. Make the cache see changes in
      `data/raw/tcga_nsclc/slides/` (or add an explicit refresh) so the restart rule can go away. Restart the backend
      now so it lists the final 150 slides
- [ ] **`file_size_bytes` quasi-identifier.** `GET /api/slides` returns each slide's byte size, which can be matched against
      the public GDC metadata to identify a TCGA file. Accepted and documented for the course use; decide whether to
      remove or coarsen the field before any public deployment
- [ ] Optional (Phase 18): point `spikelib.sanitize` at `wsi_ai.privacy` so one scanner remains; the tested difference is in ADR-35
- [x] Suites green at plan 06-22: wsi_ai 1180 passed, 1 skipped · backend 160 passed · experiments 308 passed ·
      vitest 16 · Playwright 1 (see `AGENTS.md`)
- [x] Real labelled training and evaluation (L) stays BLOCKED until Phase 7 runs on this cohort (Phase 7 preflight can now start)
      Closed at L by Phase 7 (see the Phase 7 section)

## Phase 7 — Baseline MIL on real data (milestone v1.0)

Plan: `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/`. Legend as in Phase 3
(**I** implemented · **S** synthetic tests · **R** verified on the real data · **L** trained/evaluated on real labeled data).
Report (Vietnamese): `docs/phase7-report.md`; decisions: ADR-36, ADR-37, ADR-38 (protocol v3). Every performance number is a
**model-selection estimate** (site-preserved 5×3 CV on the 120-slide development set); the held-out test was accessed 0 times
and is pending Phase 16. Levels are the ones reached, nothing is rounded up.

- [x] BAS-01 Batch preparation of all 150 cohort slides (manifests + resnet50_trunc caches under the GPU lease) — R
      (150 ok, 0 failed in 7656.9 s with 4 workers, 07-01; 10-slide pilot replaced the estimates, `experiments/benchmarks/tcga_resnet_pilot.json`, 07-14)
- [x] BAS-02 `run_training` seam, site-preserved 5×3 CV runner, pilot G fixing the shared lr 1e-4 — I, S, R
      (frozen split and protocol v1, amendment v2 committed 0c0033c; pilot run `20261015-1902_pilot_g_v0_1d848a6d`; ADR-36)
- [x] BAS-03 V0 CV estimate with calibration and bias checks — L (run `20261015-2325_cv_v0_1d848a6d`: ROC-AUC mean 0.739,
      corrected 95 % CI 0.624-0.855, model-selection estimate; temperature T 1.205 gave no cross-fitted gain; site and scanner
      identifiable from features; ADR-37)
- [x] BAS-04 V0 refit under protocol v3, calibrated, registered and shown in the app — L·R
      (refit run `20261017-0237_refit_v0_1d848a6d`, E = 39 fixed epochs, final weights, chance-level guard passed; registered model id
      `tcga_nsclc_v0_abmil_resnet50trunc_v1` v1.0.0, weights sha256 prefix `dd5681a1820a`; real backend test passed; the user confirmed the
      app display; card: "Held-out test: not yet evaluated"; ADR-38)
- [x] ADR-36, ADR-37, ADR-38 recorded in `docs/DECISIONS.md` (ADR-25 stays reserved for Phase 14)
- [x] XR-03 exit check: `bag_dataset.py`, `runtime/paths.py` and `runtime/gpu_lease.py` untouched since the phase base; the one recorded
      exception is `TrainingConfig.restore_best` in `trainer.py` (07-24, commit c1163fb: 7 hunks, 12 lines added, 2 removed)
- [x] Suites green at plan 07-23: wsi_ai 1427 passed, 1 skipped · backend 177 passed · experiments 426 passed ·
      vitest 24 · Playwright 1 (see `AGENTS.md`)
- [ ] Held-out test evaluation of V0 (Phase 16); until then the card and the app say "Held-out test: not yet evaluated"
- [ ] The CV estimate (0.739) is below the 0.85-0.93 literature context range; read it as a baseline, not a target. The registered model was
      refit for a fixed 39 epochs and differs from the early-stopped fold models that produced the estimate (ADR-38)
- [ ] Card provenance records `git_dirty: true`, caused only by the unrelated tracked `.planning/milestone.lock`

## Phase 8 — Dual-path encoders & cohort features (milestone v1.0)

Plan: `.planning/phases/08-dual-path-encoders-cohort-features/`. Report: `docs/phase8-report.md`; decision: ADR-39.
Legend as in Phase 3 (**I** implemented · **S** synthetic tests · **R** verified on the real data). Levels are the ones
reached, nothing is rounded up. **No classification or quality claim is made for any encoder**: ConvNeXtV2-T and Swin-T are
frozen IN-22k ImageNet encoders, not pathology foundation models, and nothing was trained or evaluated in this phase.

What shipped, per plan:

- [x] 08-01 Q-C licence acceptance (user: "non-commercial use only"), real dual-path weights verified offline, committed numbers-only golden, fp16 autocast kept for both encoders (min cosine 0.999968 ConvNeXtV2 / 0.999956 Swin on 256 real CMU-1 rows) — ENC-01, ENC-04 (I,S,R)
- [x] 08-02 Real CMU-1 evidence: one worker job reads 4,524 patches once and writes three caches; the running app serves a composite request from the ResNet-50 hit plus one job for the other two — ENC-02 (R); the app run is real evidence for ENC-03, which stays at I,S
- [x] 08-03 Cohort run: ConvNeXtV2-T and Swin-T for all 150 slides under one GPU lease, 4 workers, 3.08 h, 150 ok / 0 failed; `cohort_features_v1.json` N/N and `failures.json` empty — ENC-05 (R)
- [x] 08-04, 08-05 Two pinned timm encoder specs with a sha-bound `LICENSE_ACCEPTED.json`, weights CLI (`download`, `accept`, `status`; exit codes 0-3), offline timm/safetensors loaders and one fp32 GPU-resize preprocessing path
- [x] 08-06, 08-07 Raw uint8 patch dataset, finalize/publish split of the cache writer, composite job key, `extract_features_multi` (single read, per-encoder cache-hit skip and OOM split, all-or-nothing publish)
- [x] 08-08, 08-09, 08-10 Worker, API (`encoder_ids`, composite GET, licence fields, `ModelInfo.encoder_ids`) and AnalysisPanel (required encoder set from the selected model, per-encoder rows, non-commercial badge)
- [x] 08-11..08-15 Torch-free N/N cohort-features verifier and registry writer, benchmark writer and shape fixture, `prepare_features.py` multi-encoder mode with `--verify-only`, `benchmark_feature_extraction.py --multi` and `--auto-select 40x` (JPEG and J2K slides, 30-min thermal loop)
- [x] 08-16 REAL-VERIFIED benchmarks `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json` (role labels only; id sidecars git-ignored); D-43 rule chose 4 workers, dual path projected 3.23 h
- [x] 08-17 `docs/phase8-report.md`, ADR-39, DEV_GUIDE and `experiments/README.md` runbooks
- [x] 08-18 Exit checks and traceability: ENC-01..ENC-05 recorded at their evidenced levels in `.planning/REQUIREMENTS.md`, README licence note, Phase 9/7 hand-off wording
- [x] Suites green at plan 08-18 (Phase 8 start in brackets): wsi_ai 1586 passed, 1 skipped [1427 + 1] · backend 196 passed, 0 skipped [177] ·
      experiments 475 passed, 0 skipped [426] · vitest 28 [24] · `tsc --noEmit` clean · `vite build` ok · Playwright 1 [1] (see `AGENTS.md`).
      The only skip is `src/ai/tests/test_filelock.py:133` ("Linux reads /proc"). Counts exceed the planned additions
      (about +64 / +9 / +9 / +4) because of parametrised tests and extra tests added during execution.
- [x] Regression exit checks: resnet fingerprint `527fffca099d25b1` and CMU-1 `feat_4f087f39734f8c14` unchanged
      (`test_contract_regression_pins.py`, 7 passed, none skipped); `FEATURE_ALGORITHM_VERSION == "1.0.0"`;
      `INFERENCE_PIPELINE_VERSION == "1.0.0"` (not bumped, Phase 9 owns the bump); `src/ai/wsi_ai/inference/pipeline.py` untouched by Phase 8

Remaining limitations and hand-offs:

- [ ] V0 versus V1..V4 carries a resolution confound: ResNet-50 stays at 256 px native while the dual-path encoders see a GPU 256→224 resize, so a V0-vs-V1..V4 difference mixes encoder and input resolution (documented in the report and ADR-39); the confound is not present within V1..V4
- [ ] The ConvNeXtV2-T weights are CC-BY-NC-4.0 (non-commercial use only); the restriction propagates to every dual-path checkpoint trained on its features (README "Model weights and licences")
- [ ] Phase 9 (09-02) must remove or invert the API multi-encoder predict guards (422) and Phase 5's pipeline guard (`test_inference.py::test_multi_encoder_contract_refused_before_extraction`) and bump `INFERENCE_PIPELINE_VERSION` once
- [ ] 08-03 observed a system-wide swap increase of +8.4 MiB during the cohort run (swap area already near full); the cause is unattributed and the other D-43 memory limits held with margin
- [ ] `qc_final_v1.json` (Phase 6) has no `.sha256` sidecar; the extraction CLI does not read it
- [ ] Two intermittent src/ai tests are logged in `.planning/phases/08-dual-path-encoders-cohort-features/deferred-items.md` (a GDC test double and the real-GPU fp16-vs-fp32 test under GPU contention); neither failed in the 08-18 runs
- [x] Found at 08-18: `test_benchmark_refuses_missing_upstream_artifacts` (and two sibling tests) called `monkeypatch.undo()`, which dropped the experiments isolation env, so a full suite run overwrote the git-ignored real id sidecars in `experiments/runs/phase8_benchmarks/`; fixed with a scoped patcher and the sidecars were restored byte-identically (sha256 equals the refs in the committed benchmark JSON)
- [x] Found at 08-18: `src/backend/tests/test_phase3_real_svs.py::test_real_embeddings_flow_through_mil_predictor` picked the newest cache of the extraction, which is a 768-d ConvNeXtV2/Swin cache once the 08-02 app run exists; it now selects the ResNet-50 cache

## Phase 4–6 — Future milestones (see `docs/PLAN.md`)

Superseded by milestone v1.0 (`.planning/ROADMAP.md`; Phase 4 above). Historical note: not yet actionable. Phase 4 needs a real trained checkpoint. Phase 6 (data
management & usability: browser upload, dataset management, history) is on
the roadmap only.
