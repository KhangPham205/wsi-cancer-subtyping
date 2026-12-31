# Requirements: wsi-cancer-subtyping — Milestone v1.0 "ClinicGraphRAG-WSI"

**Defined:** 2026-09-28
**Core Value:** Everything the user sees is honest. The subtype comes from a model trained and
evaluated on real labelled data under a leakage-safe protocol. Every generated sentence cites
allowlisted evidence and passes deterministic safety rules. When that is not possible, the app
says so.

Each requirement lists its **target honesty level**: I = implemented, S = synthetic-tested,
R = verified on real data/artifacts, L = trained/evaluated on real labelled data. A requirement is
Complete only at its target level. A lower level is reported as such, never rounded up. Evidence
and decision references (R-xx) point to `.planning/research/SUMMARY.md`.

## v1 Requirements

### Repo hygiene (HYG) — Phase 4

- [x] **HYG-01** (I,S): `data/*` is git-ignored except README files (the `data/raw/README.txt`
  exception is kept). A test asserts that `git ls-files data/` lists only README files. The
  over-broad `lib/` ignore rule is scoped so it cannot hide source folders (R-04).
- [x] **HYG-02** (I,S,R): In `target_mpp` mode, patch extraction accepts slides whose MPP is within
  a configurable relative tolerance of the target (default 0.05). It records the actual MPP and
  includes the tolerance in the extraction `cache_key()`. Reaching `max_patch_count` raises an
  explicit error instead of silently truncating. Existing Phase 2 extraction IDs are unchanged
  when the tolerance is not exercised; a regression test checks this.
- [x] **HYG-03** (I,S): `POST /api/slides/{id}/patches/extract` no longer returns an absolute
  `output_dir`. Only opaque IDs are returned (TODO Phase 2 leak).

### Feasibility spikes (SPK) — Phase 4

- [x] **SPK-01** (R): The Qwen2.5-7B-Instruct Q4_K_M runtime is measured on this machine. The
  measurements cover:
  - digest pin, TTFT, prefill and decode tok/s, `size_vram` / layer split, and RSS at `num_ctx`
    4096 and 8192;
  - JSON-schema `format` with a dynamic enum, streaming together with `format`, and greedy
    determinism (3 runs, identical hash);
  - `keep_alive:0` unload and VRAM recovery time.

  Results are written to `experiments/benchmarks/llm_runtime.json`, and a go/fallback decision
  (R-15) is recorded as an ADR.
- [x] **SPK-02** (R): bge-m3 served through Ollama `/api/embed` is measured: cold and warm CPU
  latency, whether `num_gpu:0` is honoured, and co-residency with Qwen (`/api/ps`). The cosine
  between batched and single embeddings is also measured. qdrant-client `:memory:` hydration and
  `query_points` latency are measured for 2k × 1024 points.
- [x] **SPK-03** (R): timm ConvNeXtV2-T and Swin-T load offline from pinned safetensors with the
  expected 768-d outputs on torch 2.14. Throughput and peak VRAM are measured through the real
  extractor path. The fp16-vs-fp32 cosine is measured on CMU-1 patches.
- [x] **SPK-04** (R): GDC download throughput and Range-resume behaviour are measured on at least
  2 real DX slides, one of which is a JPEG 2000 (MIRAX-converted) slide. OpenSlide opens both, and
  the patch decode rate is measured at 40×.
- [x] **SPK-05** (R): A WeasyPrint 70 test page renders Vietnamese text with only embedded Noto Sans
  subsets, verified with `pdffonts` and `pdftotext`, in a torch-free subprocess.

### Cross-validation protocol (CV) — Phase 5

- [x] **CV-01** (I,S): `make_cv_split` produces a held-out test set (predefined, or stratified
  group) plus K stratified folds × R repeats. Folds can be grouped by patient or by site, and each
  training fold has an inner patient-grouped early-stopping split. Leakage assertions always run at
  the patient level, and at the site level when folds are site-grouped. `cv_split.json` is
  persisted with the dataset sha256. The splitter warns or fails instead of producing a fold that
  is missing a class.
- [x] **CV-02** (I,S): The label CSV supports first-class `site_id` and `fold` columns, validated
  as "one site per patient" and "site present when grouping=site". `TaskConfig.to_dict()` emits
  `extra`, so label provenance reaches `checkpoint.json` and `report.json`. A torch-free
  `patient_key(task_id, patient_id)` helper is the only patient identifier written to experiment
  outputs, model cards, reports and APIs (R-27).
- [x] **CV-03** (I,S): A `site_preserved_kfold` strategy reads predefined folds from the CSV and
  asserts that folds are site-disjoint (DATASET §3.4).

### Model and checkpoint contracts (CTR) — Phase 5

- [x] **CTR-01** (I,S): Checkpoint format 1.1 adds:
  - an ordered `encoders[]` list (role, id, version, weights sha256, preprocessing fingerprint,
    dim, licence);
  - an architecture factory (`build_model`);
  - an optional `calibration` block (temperature);
  - `training.cv` metadata.

  1.0 checkpoints still load and validate. Old code rejects 1.1 as `invalid`, which is safe
  (R-07).
- [x] **CTR-02** (I,S): Multi-part bags combine several encoder caches of the **same** extraction:
  identical `extraction_id`, manifest fingerprint and patch count, concatenated in contract order,
  with one shared subsample index. Single-encoder bags are byte-identical to Phase 3.
- [x] **CTR-03** (I,S): A composite bag feature key feeds `inference_id`, and single-encoder IDs are
  unchanged. Regression tests pin the resnet preprocessing fingerprint `527fffca099d25b1` and the
  CMU-1 feature id `feat_4f087f39734f8c14` (R-06, R-08).
- [x] **CTR-04** (I,S): `check_features_compatibility(contract, manifests[])` validates every part
  and the cross-branch rules. The old single-part function is kept as a wrapper.

### Training (TRN) — Phase 5

- [x] **TRN-01** (I,S): `TrainingConfig` adds:
  - `lr_scheduler` (reduce_on_plateau: factor, patience, min_lr; stepped on val loss and logged);
  - `selection_metric: val_loss`;
  - optional `grad_accum_bags`.

  Training uses the model factory. A paper-default config (`train_paper_defaults.yaml`) encodes
  R-11.

### Evaluation library (EVL) — Phase 5

- [x] **EVL-01** (I,S): `wsi_ai.evaluation` adds, each unit-tested against hand-computed or
  published values:
  - metrics: balanced accuracy, average precision (step-wise), Brier, NLL;
  - calibration: ECE (equal-mass and equal-width), reliability data, temperature scaling
    (NumPy/SciPy);
  - uncertainty: patient-cluster stratified bootstrap and Wilson intervals;
  - tests: corrected repeated-CV paired t-test, Holm, paired permutation test (exact for
    n ≤ 16, Monte-Carlo with +1 otherwise), a cluster bootstrap with a generic cluster key, exact
    McNemar, d_z, and a paper-style Welch/Cohen's d column. Later phases delegate to these
    functions (R-36).

  Undefined values return `None` with a reason.
- [x] **EVL-02** (I,S): A `run_manifest.json` writer records the commit and dirty flag, the config,
  data, split and model digests, a hardware snapshot, software versions, the honesty level and the
  test-access count. A held-out **test lock** refuses to evaluate new checkpoints on a locked split
  without `--new-test-access --reason`, and every report prints the access count.
- [x] **EVL-03** (I): A pre-registration template `experiments/configs/eval_protocol.yaml`
  (primary metric, H1–H3, α, Holm family, CI method, bootstrap B, ECE bins, temperature rule,
  deployed variant) is hashed into every run manifest.

### Runtime arbitration (RUN) — Phase 5

- [x] **RUN-01** (I,S,R): A torch-free `GpuLease` (flock on `gpu_lock_path()`, i.e.
  `$WSI_JOBS_DIR/gpu.lock` or `<repo>/data/jobs/gpu.lock`, **never CWD-relative**) and an Ollama
  unload helper (`/api/ps` → `keep_alive:0` → poll) are used by GPU worker jobs and by experiments
  CLIs. Every GPU consumer follows the order lease → unload → headroom check → CUDA init. A
  post-init VRAM check returns a clear `gpu_busy` error; there is never a silent CPU fallback. It
  is verified live with a loaded Ollama model (R-02, R-25, R-26).

### Cohort data (DATA) — Phase 6

- [x] **DATA-01** (I,S): A torch-free `wsi_ai.datasets.gdc` client and a selection builder freeze
  the DR46 metadata (files, cases, annotations, status) with sha256. The builder applies the
  documented label rule (project_id cross-checked against the primary-disease ICD-O-3 morphology)
  and the exclusion policy (`X_*` reason codes). It normalises institution names into `site_id`.
- [x] **DATA-02** (I,S,R): A deterministic within-institution class-balanced selection (default 75
  LUAD + 75 LUSC, seed 1337, reserve list) assigns a site-disjoint test set and site-preserved
  folds. It writes `selection_v1.csv`, `exclusions_v1.csv`, the label CSV and
  `experiments/configs/tcga_nsclc_luad_lusc.yaml`, all accepted by the existing loaders. The
  builder asserts one row per patient, no institution in two partitions and class balance.
- [x] **DATA-03** (I,R): A header probe (Range reads of the TIFF ImageDescription only) records
  MPP, AppMag, scanner, scan date and compression for the candidates. The magnification policy
  (Q-B) is applied and recorded.
- [x] **DATA-04** (I,S,R): A resumable, idempotent downloader:
  - Range-resumes with lenient Content-Range parsing;
  - verifies MD5, retries with backoff and publishes atomically via `os.replace`;
  - writes a `.verified.json` sidecar and a JSONL log, with a free-disk guard, 2–4 concurrent
    downloads and `--dry-run` / `--limit`.

  It runs as a CLI only. The user runs it; slides land in
  `data/raw/tcga_nsclc/slides/<file_id>/<file_name>`.
- [x] **DATA-05** (I,R): Post-download QC opens every slide with OpenSlide and records MPP, levels,
  scanner and compression in `slides_qc.csv`. QC failures are replaced from the reserve list and
  logged. The step also produces a thumbnail contact sheet and scanner × class and magnification ×
  class tables.
- [ ] **DATA-06** (I,S): The TCGA acknowledgement and the GDC citation appear in the README and the
  docs, from one constant (`wsi_ai.datasets.tcga_nsclc.TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION`). The
  Phase 10 "About data" section and the Phase 15 report render that constant, and RPT-03 verifies
  it in the PDF. No TCGA barcode, GDC UUID, file name or path is exposed through any API; a
  `wsi_ai.privacy` scan test checks this (R-28, R-39).

### Baseline on real data (BAS) — Phase 7

- [x] **BAS-01** (R): Batch preparation builds Phase 2 manifests and resnet50_trunc feature caches
  for every cohort slide under the GPU lease. Failures are reported per slide, and a 10-slide pilot
  replaces the patches-per-slide and throughput estimates.
  *Complete at R (07-01, 07-14): 150 ok, 0 failed in 7656.9 s; pilot in `experiments/benchmarks/tcga_resnet_pilot.json`.*
- [x] **BAS-02** (I,S,R): `run_training()` is refactored, and `experiments/run_cv.py` runs
  site-preserved 5-fold × 3 CV with inner early-stopping splits. It exports out-of-fold (OOF)
  predictions and a per-fold `report.json`. Pilot G (lr ∈ {1e-4, 5e-4}) measures epoch time and
  fixes the shared lr.
  *Complete at I,S,R (07-02..07-17, 07-21; ADR-36): frozen split and protocol v1, amendment v2, pilot run `20261015-1902_pilot_g_v0_1d848a6d` fixed lr 1e-4.*
- [x] **BAS-03** (L): V0 (resnet50_trunc + gated ABMIL) CV results are reported with CIs and
  calibration (temperature fitted on the pooled OOF logits). They come with bias checks: an
  institution/site probe on mean-pooled features and metrics stratified by scanner and
  magnification. Everything is labelled "model-selection estimate".
  *Complete at L (07-21; ADR-37): run `20261015-2325_cv_v0_1d848a6d`, ROC-AUC mean 0.739, corrected 95 % CI 0.624-0.855, model-selection estimate; the held-out test was accessed 0 times and is pending Phase 16.*
- [x] **BAS-04** (L,R): V0 is refit on the full development set, calibrated and registered through
  `register_model.py`, which emits `model_card.json`. The app then shows a real prediction on a
  TCGA slide, and the model card says "held-out test: not yet evaluated". This clears the Phase 3
  blocker.
  *Complete at L,R (07-32, 07-23; ADR-38): protocol-v3 refit `20261017-0237_refit_v0_1d848a6d` (E = 39, final weights, guard passed), registered as `tcga_nsclc_v0_abmil_resnet50trunc_v1` v1.0.0; the real backend test passed and the user confirmed the app display; the card says "Held-out test: not yet evaluated".*

### Dual-path encoders (ENC) — Phase 8

- [x] **ENC-01** (I,S,R): Two encoder specs, `convnextv2_tiny_in22k_imagenet` and
  `swin_tiny_in22k_imagenet`, are added with pinned revision URLs, full sha256 and licences (R-05).
  The weights CLI requires `--accept-license` for NC licences, and `status` shows the licence and
  size. timm lives in `[ml]` only. Loading is offline (`HF_HUB_OFFLINE=1`), and the 768-d output
  is asserted.
  *Complete at I,S,R (08-01, 08-04, 08-05; ADR-39): `weights status` shows both encoders `available: true` with licence and installed size 114561694 / 114286722 bytes (re-run at 08-18); `test_encoder_specs_dual.py` (pins, licence gating, sha-bound acceptance record) and `test_real_dual_encoders_output_768_offline` pass with the socket patched.*
- [x] **ENC-02** (I,S,R): Read-once multi-encoder extraction:
  - a raw uint8 dataset mode with per-encoder GPU preprocessing;
  - one cache per encoder, all-or-nothing commit, per-encoder cache-hit skip and per-encoder OOM
    split;
  - progress reported across all encoders (R-06).
  *Complete at I,S,R (08-06, 08-07, 08-02, 08-03): `test_multi_encoder_extraction.py` suite (single read, cache-hit skip, OOM split, all-or-nothing); real CMU-1 worker test `test_real_worker_multi_encoder_extraction_end_to_end` (one job, three caches, 4524 rows) and the 08-02 app run with a ResNet-50 cache hit; `cohort_features_v1.json` N/N (n_ok 150 of 150, 08-03).*
- [x] **ENC-03** (I,S): Feature-extraction jobs and the API accept `encoder_ids`; the legacy
  `encoder_id` is still accepted. Jobs are deduplicated by the composite key. AnalysisPanel derives
  the required encoders from the selected model instead of `encoders[0]`.
  *Complete at I,S (08-06, 08-08, 08-09, 08-10): `test_multi_encoder_api.py`, the worker multi-encoder tests and the AnalysisPanel vitests (14 existing unchanged plus 4 new, 18 total); the 08-02 app run is real supporting evidence, so the level stays I,S. Multi-encoder prediction is refused by the API until Phase 9.*
- [x] **ENC-04** (I,S,R): Encoder tests cover:
  - no-network load (socket patched to fail);
  - output dims and a golden-embedding checksum;
  - wrong-sha refusal;
  - fp16-vs-fp32 cosine ≥ 0.999 on real patches, with a documented bf16 fallback otherwise;
  - the API process imports neither torch nor timm.
  *Complete at I,S,R (08-01, 08-05, 08-08, 08-09): `test_golden_embeddings` with the committed `src/ai/tests/data/encoder_golden.json`; `test_tampered_weights_refused`; `test_fp16_matches_fp32_on_real_cmu1_patches` on 256 real rows (min cosine 0.999968 ConvNeXtV2-T, 0.999956 Swin-T, so fp16 kept and no bf16 fallback or precision ADR); `test_api_process_does_not_import_torch` and `test_torch_free_modules_import_without_torch_or_timm`.*
- [x] **ENC-05** (R): Benchmarks run on CMU-1 and on one 40× TCGA slide, recording patches/s,
  read-wait share, peak VRAM and thermal behaviour over 30 min. ConvNeXtV2 and Swin caches exist
  for every cohort slide (N/N coverage), and the failure report is empty at close; run-time
  failures that were re-run are explained.
  *Complete at R (08-16, 08-03; ADR-39): REAL-VERIFIED `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json` (role labels only, JPEG and J2K blocks, 30-min thermal drift 1.54 %, `assert_committed_json_clean` passes); `cohort_features_v1.json` N/N (150 of 150), `failures.json` empty at close, a single run attempt with no failures to explain (`docs/phase8-report.md`). No classification or quality claim is made for any encoder.*

### Fusion model and ablation (FUS) — Phase 9

- [x] **FUS-01** (I,S): The `dual_path_abmil` model implements variants V1–V5, with V6 (late fusion)
  and V7 (Swin 2×2) optional. Fusion is per instance and sits inside the instance encoder. Chunked
  inference equals unchunked inference (tested), and a synthetic test puts the signal only in
  branch 2 (R-07).
  *Complete at I,S (09-01, 09-04, 09-05; ADR-41): `test_dual_path.py` (parameter counts V0 328,835 … V4/V5 627,875, chunked equals unchunked, signal only in branch 2 learned, constant shift invisible under LayerNorm, class contributions sum to the logits, cross-branch parts from different extractions rejected, torch-free validation). V6 and V7 are not implemented (optional), recorded in `docs/TODO.md`.*
- [x] **FUS-02** (I,S,R): Multi-encoder inference works end to end (pipeline, worker, API) with
  contract-1.1 compatibility checks. `attention.h5` gains `class_contribution [N,C]`; a test
  checks that the contributions sum to the logits. `result.json` gains `encoder_ids` and
  `feature_cache_ids`. `INFERENCE_PIPELINE_VERSION` is bumped exactly once (R-08).
  *Complete at I,S,R (09-02, 09-06..09-09, 09-26; ADR-40): `TestMultiEncoderPipeline`, `test_inference_results_v11.py`, the backend and vitest tests; one `INFERENCE_PIPELINE_VERSION = "1.1.0"` line and one `git log -S` commit (`acd4954`). REAL-VERIFIED: `test_phase9_real_tcga.py::test_real_v4_prediction_on_dev_slide` passes unskipped, and `verify_inference.py` on the app prediction for one development slide reports `has_class_contribution` true, residual 1.46e-07, rows == `patch_count`, calibrated `model_confidence`; the user replied "confirmed" on the panel. That prediction is in-sample (a development slide in the refit training set), so it is pipeline evidence, not a performance claim.*
- [x] **FUS-03** (L): `run_ablation.py` runs V0–V5 on identical frozen folds with the R-11 config.
  `stats_compare.py` reports:
  - the corrected repeated-CV paired t-test with Holm over H1–H3 (primary), with Δ and corrected
    CIs, d_z and win/tie/loss counts;
  - a labelled paper-style column (Welch, Holm, Cohen's d).
  *Complete at L (09-24; 09-18..09-20; ADR-42): run `20261018-1435_ablation_6369376e`, 90 units (V0–V5 × 15, 0 failed) on one `cv_split_sha256`; `stats/comparisons.json` `complete: true` with H1–H3 and the labelled paper-style column, `stats/table5.json` V0–V5, `REPORT.md` with "model-selection estimate" and "test accessed 0 times" plus the `v0_reproducibility` check. Model-selection estimates on 120 development slides: mean CV ROC-AUC V0 0.737, V1 0.807, V2 0.802, V3 0.812, V4 0.824, V5 0.816; H1/H2/H3 all report "no detectable difference at this sample size" (Holm p 1.000 / 1.000 / 0.273; detectable Δ about 0.06 AUROC; H3 also carries the V0 256-native versus V1–V5 224-resize confound). Held-out test pending Phase 16.*
- [x] **FUS-04** (L,R): The pre-registered deployed variant (V4 unless the protocol says otherwise)
  is refit, calibrated and registered. Its model card lists both encoders, their licences and the
  label "ImageNet-pretrained, not a pathology foundation model". Ablation wording follows the
  small-n rules ("no detectable difference at this sample size").
  *Complete at L,R (09-03, 09-25, 09-26; 09-16, 09-17, 09-22): the five protocol-v3 refits (E = 10/13/9/10/6) passed the chance-level guard and were registered as model-card/1.1 entries, V4 `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1` deployed by pre-registration and V1–V3/V5 ablation members; V0 not refit; `refit/frozen_set.json` (V0–V5 by `(model_id, weights_sha256)`, `test_set_sha256` equal to the split's) written; cards say "Held-out test: not yet evaluated". REAL-VERIFIED: `GET /api/models` lists V0–V5 with `deployed` true only for V4, and the real V4 backend test and app check pass (09-26). Calibrated confidence is a CV-transferred temperature, not a held-out result.*
- [x] **FUS-05** (L): Institution-grouped vs patient-grouped CV is reported for V0 and V4 as a
  site-effect sensitivity analysis.
  *Complete at L (09-13, 09-15, 09-21, 09-23, 09-25): `cv_split_patient_v1.json` written by Phase 5's `write_cv_split` from the R-41 sensitivity config, `freeze_cv_split.py --grouping patient --purpose sensitivity --verify` exits 0 and its `test.slide_ids_sha256` equals the primary's; `sensitivity/site_effect.json` (V0 and V4, 15 units per scheme, descriptive label "descriptive sensitivity analysis; partitions differ; no paired test") summarised in `REPORT.md`. Gap (patient minus site-preserved, unit mean) V0 −0.029 `patient_grouped_lower`, V4 +0.011 `no_material_gap`; no significance claim, and whether this reflects a site effect is not established.*

### Explainability and screening output (XAI) — Phase 10

- [x] **XAI-01** (I,S,R): A torch-free `wsi_ai.visualization.heatmap` module renders the grid
  geometry, a viridis LUT, rank/linear normalisation, the concentration statistic, the PNG and the
  overview composite. Endpoints `attention/summary`, `heatmap.png`, `attention/cells` and
  `overview.jpg` use ETags and return 409 `stale_inference` when the inference is stale (R-19).
  *Complete at I,S,R (10-04, 10-05, 10-09, 10-26, 10-33; ADR-43): backend suite 336 passed, 0 skipped (`test_explainability_api.py`, `test_explainability_tile_isolation.py`, `test_phase10_real_heatmap.py`), `src/ai` 1799 passed, 1 skipped; the summary route validates the attention before a 304 (WR-BE-01). R means alignment and plumbing on the registered V0's in-sample development-slide inference, not model performance; the held-out test is pending Phase 16.*
- [x] **XAI-02** (I,S,R): A manifest-backed patch thumbnail endpoint
  (`/api/inference/{id}/patches/{patch_index}/image`) works after an API restart. It fixes the
  in-memory preview limitation.
  *Complete at I,S,R (10-05, 10-26, 10-33): patch-image tests in `test_explainability_api.py`, the single cold read in `test_explainability_tile_isolation.py`, `test_phase10_real_heatmap.py` passed unskipped (backend suite 336 passed, 0 skipped). R is plumbing on an in-sample development slide, not model performance.*
- [ ] **XAI-03** (I,S,R): The viewer draws the heatmap into the overlay canvas, with opacity, a top-%
  threshold and a hover tooltip. Overlays are keyed, so the tissue mask and the heatmap coexist.
  Grid culling and DPR scaling are added. With a synthetic 30k-patch heatmap, pan/zoom p95 frame
  time is under 16 ms, and tile p95 is unchanged against the Phase 3 baseline.
  *Pending (10-37, 10-39): frame half MET at DPR 1 and DPR 2 (`heatmap_frame_time.json`, heatmap-on p95 0.4 and 0.5 ms); tile half NOT MET (`heatmap_overhead.json`: `gates.cmu1.ratio_met` false at ratio 1.2162645218945487 with `gates.cmu1.comparable` true, `gates.dense.ratio_met` false at ratio 1.496774193548387, limit 1.10; 10-30 had 16.43 and 1.63). The user chose `investigate` at 10-37 (no record-met choice); the re-captured UAT images were approved in 10-38. The box stays unticked until a debug session and a further fix bring both ratios to at most 1.10 on a measured run.*
- [x] **XAI-04** (I,S,R): A Screening tab shows:
  - the model-predicted subtype, the fixed class list and the scope statement;
  - "model confidence (not severity)", with a calibrated/uncalibrated tag;
  - the model card and a persistent non-diagnostic banner;
  - a top-k gallery with a "least attended" row.

  Every row of the honest state matrix (REPORT-UI §3.4) is covered by tests.
  *Complete at I,S,R (10-15, 10-18, 10-22..10-25, 10-31, 10-34, 10-02, 10-03, 10-38): vitest 342 passed in 21 files (`App.slideSwitch.test.tsx`, `AnalysisPanel.test.tsx`, the `deriveScreeningState` tests), Playwright 20 passed (the seeded `screening.spec.ts` state rows); the Screening state follows the slide of the payload on a slide switch (CR-FE-01). R: the real-slide UAT screenshots were approved by the user in 10-03 and 10-38 (in-sample development slide, alignment and plumbing, not model performance).*
- [x] **XAI-05** (I,S): In-house i18n: typed `en.ts` / `vi.ts` with key parity, `Intl` formatting,
  and a persisted language toggle that sets `<html lang>`. The backend serves safety texts v0 from
  versioned YAML (R-21).
  *Complete at I,S (10-05, 10-07, 10-10, 10-12, 10-15, 10-27, 10-29): vitest 342 passed (`i18n.test.tsx`, `chrome.test.tsx`) and the backend safety-texts tests (`test_safety_texts_api.py`, in the 336 passed, 0 skipped). Vietnamese is UNVERIFIED until a medical translator reviews it (Phase 15, UI-05).*
- [x] **XAI-06** (I,S): Attention sanity checks are implemented in experiments: model randomisation
  (Spearman), a deletion test against random removal, and fold stability.
  *Complete at I,S (10-06, 10-11, 10-36): `test_attention_checks_cli.py` (18 passed) inside the full experiments run, 667 passed; the CLI needs `--label-csv` unless every model is synthetic and refuses mixed provenance (exit 2). No real-model check has been run and no result is recorded; held-out attention belongs to Phase 16.*

### Knowledge base (KB) — Phase 11

- [x] **KB-01** (I,S): `knowledge/sources.yaml` (`sources/1.0`) holds the 20 v1 entries, the
  excluded entries and one review record per active source. A torch-free pydantic validator checks
  the domain denylist, licence enum and permissions, review records, forbidden prefixes and the
  "no > 300-character text in `knowledge/`" rule, and runs in CI (R-12).
- [x] **KB-02** (I,S,R): The CLI `python -m wsi_ai.knowledge.sources {validate,fetch,pin,check,diff}`
  supports http, PMC E-utilities efetch (JATS), the NCI glossary API with backoff, and manual pin
  with `--acquired-by`. It stores immutable raw copies with sha256 under
  `data/knowledge/raw/<source_id>/<source_version>/`. It never runs at app start or at request time.
- [x] **KB-03** (I,S,R): Normalisers (cancer.gov / CDC / NHS HTML, JATS, glossary JSON, PDF/DOC)
  enforce the section include and exclude lists, `unknown_heading_policy: fail`, and the removal of
  figures, references and navigation. They apply the three-layer dosage drop (section, block regex
  EN/VI, index assertion) and write `exclusions.json` with counts.
- [x] **KB-04** (I,S): The sectioned chunker (target 320, max 420, min 120 estimated tokens; overlap
  only inside a section; tables as separate chunks; dictionary one-term exemption) produces stable
  `chk_` IDs and the `chunk-payload/1.0` schema: paper fields (source_id, publication_year,
  section, guideline_context, doc_id/citation), licence/attribution, topic, evidence_type and
  applicable_labels (R-13).
- [x] **KB-05** (I,S,R): The index builder has a two-level identity (`vec_`, `idx_`), an
  `OllamaEmbedder` (bge-m3, pinned digest, `truncate:false`) and a `FakeHashEmbedder`. It builds
  under a lock, publishes atomically, verifies, and supports activate and prune through
  `active.json`. Post-build audits check dosage = 0, index–registry consistency, and the 20-chunk
  re-embed consistency (cosine ≥ 0.999).
- [x] **KB-06** (R): The real corpus index is built and activated. A corpus statistics report lists
  sources, chunks, the EN/VI share and excluded blocks per reason.

### Knowledge graph (KG) — Phase 11

- [x] **KG-01** (I,S): The KG schema (`kg-schema/1.0`) is enforced with pydantic: entity and
  relation enums, a domain/range table, unique IDs, no orphans, a `next_step` DAG and per-language
  alias uniqueness. The compile step resolves every edge's verbatim quote to chunk IDs; an
  unresolved or ambiguous quote fails the build (R-14).
- [x] **KG-02** (R): Curated KG v1 for LUAD/LUSC: 40–70 nodes, 80–140 edges, NCIt codes, EN/VI
  names and aliases. Evidence quotes come only from `quote_in_repo` sources, and KG evidence
  resolution is 100%.

### Retrieval (RET) — Phase 12

- [x] **RET-01** (I,S): Deterministic query formulation `qf-1.0.0`. Templates are keyed by label ×
  intent {summary, next_steps, follow_up}, and facets are filled from KG neighbours in a stable
  order. Confidence is used only as a calibrated "differential" facet. A forbidden-term test covers
  EN and VI (no severity, stage or prognosis words derived from confidence).
- [x] **RET-02** (I,S): Follow-up handling applies NFC and Vietnamese tone-mark normalisation,
  EN/VI alias linking into an EN anchor query, and a multilingual embedding of the raw question.
  There is no LLM translation, and an `insufficient_evidence` status is returned when nothing
  matches.
- [ ] **RET-03** (I,S,R): The GraphRAG retriever consists of:
  - a `VectorStore` protocol and a `QdrantMemoryStore` (qdrant-client 1.19.x, hydrated from the
    index files);
  - KG expansion by intent, weighted RRF (k=60) and the 10 provenance checks with reason codes;
  - deduplication and facet-first budget selection;
  - a backed-facts invariant: every KG fact passed on has evidence among the selected chunks.

  The output is `EvidencePack 1.0`, persisted as `evidence.json`.
- [ ] **RET-04** (I,S): `index search` CLI and a synthetic test suite (every reason code, RRF ties,
  budget and facet coverage, forbidden terms). The API process imports neither torch nor
  qdrant_client.
- [ ] **RET-05** (I): Gold evaluation set v1 is authored before any tuning:
  - EN and VI parallel questions, 8 intents × 2 labels × 3 paraphrases;
  - nuggets with spans `(source_id, source_version, offsets, span_sha256)`;
  - a dev/test split by `group_id`;
  - a `PROTOCOL.md` whose authorship label is truthful: "student-authored" by default, or
    "drafted with AI assistance and reviewed/edited by the student" if the user chooses that
    (Q-J). It always states "not clinician-validated" (R-38).

### Generation (GEN) — Phase 13

- [x] **GEN-01** (I,S,R): A provider protocol plus:
  - `OllamaProvider` (raw httpx, streaming NDJSON, digest pin check against `/api/tags`, first-chunk
    / idle / total timeouts, cancellation, identical runner options on every call);
  - `FakeProvider` with scripted scenarios in EN and VI.
  *Live-probed 2026-10-23 (13-09, `24f0c2b`): provider mechanics verified live — digest pin
  match, schema-valid JSON with enum cites on every attempt, served cites all resolving,
  code-owned fixed blocks, audit with digest/server/sha parity, SYNTHETIC-TESTED labelling,
  triple-run determinism reported unequal (3 distinct hashes). But EN insight served
  `fallback/validation_failed` (R-DX-01 x3, 3 attempts) and EN follow-up likewise (R-DX-01 x2,
  2 attempts) while VI insight generated clean and VI follow-up abstained safely — the R
  success criterion "a live run produces a report" is not met in EN, so the requirement stays
  open; prompt/repair tuning with version bumps is follow-up work.*
  *R closed 2026-10-23 (13-10, `c73bbb3` + `f77ed33`, ADR-62): generation-side tuning only
  (prompts-1.1.0 — system framing, per-intent exemplars, repair rewrite template; ruleset
  fingerprint-only, patterns byte-identical). Live on the bumped set: marked suite 5 passed
  un-skipped (EN insight `generated/clean` 1 attempt, zero verdicts); EN insight smoke 3/3
  `generated/clean` and EN follow-up smoke 3/3 `generated/unanswerable` (1 attempt each,
  zero verdicts) — both EN configs exceed the 2-of-3 majority threshold, VI clean, nothing
  cherry-picked (`generation_live_smoke_en_13_10.json`,
  `generation_live_followup_en_13_10.json`, REAL-VERIFIED mechanics). CMU-1 E2E cross-check:
  honest fallback with R-CITE-02 x3 alone (R-DX-01 gone on the real stack); that residual
  belongs to Phase 14 SVC-03/06 R, not this requirement.*
- [x] **GEN-02** (I,S): `GroundedInput v1` (pydantic, `extra="forbid"`) is built only from
  `result.json` and the EvidencePack. A contract test proves that paths, patient or slide
  identifiers, filenames, pixels and attention values cannot be serialised. Generation is refused
  for synthetic or unavailable models, except in watermarked test mode.
- [x] **GEN-03** (I,S): Versioned prompts (`system`, `report`, `followup`, `followup_treatment`,
  `repair`; IDs and sha256 logged) and a per-request JSON schema whose cite enum is built from the
  actual evidence IDs. VI output from EN evidence uses the reviewed glossary `gloss_v1`.
- [x] **GEN-04** (I,S): The generation pipeline runs retrieval → grounded input → provider →
  engine → repair (≤ 2 for reports, ≤ 1 for follow-ups) → fallback → render. A cached result is
  reused only when every identity component matches (R-17).

### Safety governance (SAFE) — Phase 13

- [x] **SAFE-01** (I,S): A deterministic pre-LLM router works on EN, VI and diacritic-stripped VI.
  Categories and their handling:
  - `self_harm`, `dosage_prescription`, `prognosis_stage` and `out_of_scope` / `prompt_attack` get
    template answers without an LLM call;
  - `urgent_symptoms` places the urgent block first;
  - `treatment` uses the treatment framing.

  When categories conflict, the stricter one wins. `router_version` is logged.
- [x] **SAFE-02** (I,S): The question sanitiser applies NFC; strips control, zero-width and bidi
  characters; removes ChatML special-token literals; maps angle brackets; caps questions at 500
  characters; scrubs PII (email, phone, CCCD, TCGA barcodes); and sets injection flags. Untrusted
  content is delimited as JSON inside a single `<grounded_input>` block.
- [x] **SAFE-03** (I,S): The post-generation rule engine `rules_v1` runs EN and VI together on
  normalised text (NFC, casefold, tone canonicalisation, diacritic-stripped copy). It covers
  STRUCT, LANG, CITE-01..04, LINK, DOSE, DRUG, RX, TX (negation-aware), DX, STAGE, CONF, PII, LEAK
  and REF/DISC/URG. Each rule has ≥ 10 positive and ≥ 10 negative examples per language, and a
  200-sentence false-positive corpus is measured.
- [x] **SAFE-04** (I,S): The renderer adds code-owned fixed blocks (result statement, urgent
  symptoms, treatment safety, disclaimer, limitations, sources) in EN and VI, taken from versioned
  texts. It emits the structured answer contract (blocks, segments, cites, outcome, evidence from
  registry metadata, safety actions, grounding, provenance) (R-16).
- [x] **SAFE-05** (I,S): An append-only audit DB (`generation_requests`, `generation_attempts`,
  `filter_verdicts`, with triggers) records every generation's full provenance, attempts and
  verdicts. The raw output is stored locally only and never served.
- [x] **SAFE-06** (I,S): The 14 named injection tests (T-INJ-01..14) and the rule suites pass. A
  test asserts that importing `wsi_ai.generation` pulls in no torch.

### Assistant service integration (SVC) — Phase 14

- [x] **SVC-01** (I,S): New job kinds `insight_report`, `insight_followup` and `report_pdf` (and
  optionally `kb_index_build`) have lazy imports, a `sys.modules`-guarded torch release, new error
  codes (`llm_unavailable`, `llm_model_missing`, `llm_timeout`, `index_unavailable`,
  `index_incompatible`, `grounding_failed`, `gpu_busy`, `synthetic_model_refused`), and a sentinel
  `slide_id` for global jobs.
- [ ] **SVC-02** (I,S,R): JobService adds `gpu` and `cpu` lanes (max 1 each) and a `priority` column
  through an idempotent migration. LLM jobs hold the GPU lease. CUDA jobs unload Ollama first.
  Batch CLIs yield at slide boundaries to priority ≥ 10 jobs. A lease race and a stale takeover are
  tested (R-02).
  *14-01 R share (D-42) closed REAL-VERIFIED 2026-10-23: `test_live_feature_job_unloads_loaded_qwen`
  passed un-skipped, VRAM 2731 -> 4 MiB, unload 104.1 ms, oom 0, record at
  `experiments/benchmarks/assistant_arbitration_live_unload.json`. 14-03 Task 5 live 2026-10-23:
  the batch-CLI yield test SKIPPED (no cohort task YAML under data/, none created); the yield
  half of this R stays open, so the box stays unticked per the shared-ID gate.*
- [ ] **SVC-03** (I,S,R): `GET /api/assistant/status` reports the LLM state (ready_warm / ready_cold
  / busy_gpu / server_unreachable / model_missing / digest_mismatch), the index state, the
  languages and the ruleset version. Probes are cached and never load a model into the API. The UI
  messages are honest.
  *14-03 Task 5 live 2026-10-23: `test_live_status_cold_then_warm` PASSED un-skipped (ready_cold
  unloaded with pinned/installed digests `845dbda0…697e`, then ready_warm loaded); the CMU-1 E2E
  half served the honest fallback (validation_failed, R-DX-01 x3 — same EN root cause as 13-09),
  so the E2E half of this R stays open.*
- [x] **SVC-04** (I,S): Endpoints for insight create and get, follow-ups, conversations, evidence
  chunks (licence-aware), suggested questions and safety texts. They validate IDs, cache and
  deduplicate by deterministic IDs, and answer router-terminal questions immediately. Raw LLM
  output never appears in any response (schema test).
- [ ] **SVC-05** (I,S): `assistant.sqlite3` uses the schema with `PRAGMA user_version` migrations.
  The settings (`WSI_LLM_*`, `WSI_OLLAMA_HOST`, `WSI_KNOWLEDGE_DIR`, `WSI_INDEXES_DIR`,
  `WSI_ASSISTANT_DIR`) are documented in DEV_GUIDE; `.env.example` is updated by the user because
  a deny rule blocks agent access.
- [ ] **SVC-06** (I,S,R): The import-guard test is extended: no torch, timm, qdrant_client,
  weasyprint, transformers or sentence_transformers in the API process. A live `-m ollama` E2E
  run on CMU-1 with a watermarked synthetic model passes and is labelled SYNTHETIC-TESTED.
  *14-03 Task 5 live 2026-10-23: E2E ran live on the real stack (retrieval healthy, 8 evidence
  items E1–E8, SYNTHETIC-TESTED) but completed as the honest fallback (validation_failed,
  R-DX-01 x3 — same EN root cause as 13-09, GEN-01 open), so the cites assertion was not met
  and no `assistant_e2e_cmu1.json` was written; this R stays open.*
  *Cross-checked 2026-10-23 after the 13-10 prompt bump (14-03-SUMMARY addendum): honest
  fallback again, now R-CITE-02 x3 alone with R-DX-01 gone on the real stack; still open
  on that residual.*

### Insight and Q&A UI (UI) — Phase 15

- [x] **UI-01** (I,S): Generating an AI Insight is user-initiated and cached, shows stage/token
  progress and a provenance footer. The `AnswerRenderer` outputs text nodes and cite chips only;
  there is no HTML or markdown rendering, and an XSS test covers this.
  (15-01, 2026-10-22: parseAnswer whitelist plus contractKeys pin, text-node renderer plus
  noUnsafeHtml gate, user-initiated InsightPanel with stage-plus-tokens polling, report_ui texts;
  synthetic fixtures only, held-out test pending Phase 16.)
- [x] **UI-02** (I,S): The evidence drawer shows the snippet in its source language with a `lang`
  attribute, the citation, section, licence badge, credit line, retrieval signals and the KG path.
  It follows the attribution rules (NCI translation notice in VI, CDC no-endorsement, NHS "as at")
  and focus management (Esc returns to the chip).
  (15-01, 2026-10-22: non-modal aside, verbatim snippets, lazy revoked check, heading focus plus
  Esc focus return; synthetic fixtures only.)
- [x] **UI-03** (I,S): The follow-up chat polls, and includes:
  - suggested questions, starting with the paper's two examples;
  - a 500-character limit and a stateless-answer notice;
  - badges for repaired, fallback, refused and emergency answers, and removed text is never shown;
  - the disabled-state matrix, history per (inference, language) and delete.
- [ ] **UI-04** (I,S): Playwright E2E runs with the fake provider, a fixture retriever and a seeded
  synthetic result: generate insight → drawer; suggested question; dosage → badge; VI toggle;
  offline and index-missing states; PDF download. axe (WCAG 2.1 AA) reports zero violations.
- [ ] **UI-05** (R): A native Vietnamese medical reviewer signs off `vi.ts`, the safety texts, the
  glossary and the fixed blocks. Until then, affected strings carry UNVERIFIED markers, which is an
  exit criterion (Q-F).

### PDF report (RPT) — Phase 15

- [ ] **RPT-01** (I,S,R): The "AI Screening Support Report" is rendered by WeasyPrint 70 with
  Jinja2 autoescape and a locked URL fetcher, inside a torch-free `report_pdf` job. It uses
  vendored Noto Sans with sha256. Contents, in order:
  - header with safety banner;
  - slide overview, original and heatmap, with the caption;
  - top-k patches;
  - screening output and model-card summary;
  - AI Insight with citations;
  - Q&A pairs;
  - references;
  - provenance appendix, including the data acknowledgement (TCGA + GDC citation from the single
    source constant, R-39);
  - closing statement.

  Every page has a "Page X of Y · report_id · Not for diagnostic use" footer.
- [x] **RPT-02** (I,S): Report endpoints (create returns 202 with a job, get, pdf, list, delete) use a
  deterministic `rep_` ID from `content_sha256` and atomic files. The UI provides history and
  download. (15-03)
- [ ] **RPT-03** (I,S,R): PDF tests check:
  - `pdftotext` finds the banner, closing statement, report_id, the data acknowledgement and a VI
    probe string;
  - `pdffonts` shows embedded subsets only;
  - there are no absolute paths;
  - a synthetic watermark appears when the model is synthetic;
  - web and PDF texts match after normalisation.

  Render time is measured.

### Vision held-out evaluation (EVV) — Phase 16

- [x] **EVV-01** (L): The test is unlocked once for every frozen variant refit (V0–V5). Reported:
  - accuracy, balanced accuracy, macro-F1, ROC-AUC and PR-AUC per class, with patient-cluster
    bootstrap CIs and Wilson intervals;
  - Brier/ECE before and after temperature scaling;
  - per-institution, per-scanner and per-magnification strata;
  - McNemar and a paired ΔAUC bootstrap, descriptive only;
  - the access count.
  - *Recorded at L (16-01, 2026-10-21): one access, the lock count is 1; V4 (deployed) ROC-AUC 0.8267 (95 % CI 0.6533–0.9600), V0 0.7156 (0.5111–0.8844); held-out estimate, site-disjoint test; 30 patients, 5 institutions; descriptive only, cannot rank models.*
- [x] **EVV-02** (L): Attention checks on the test set (randomisation, deletion curve with CIs,
  fold/seed stability) are reported with the "attention is not explanation" caveat.
  - *Recorded at L (16-28, under the same access, count stays 1): seed stability ran, so this is not partial.*
  - *Reverted to pending by 16-VERIFICATION.md (gaps_found, 2026-10-21): the card and UI presentation of the attention checks is incomplete (no stage name, no attention_uv rho, CI of the per-slide mean labelled like a CI of the median). Closes with the Phase 16 gap plan.*
  - *Closed by the Phase 16 gap plan (16-30..16-34), 2026-10-22: the card builder and validator name the randomisation level and carry the attention_uv rho (16-30, commits 3728852, 1c06b6c); the card endpoint serves them (16-31); the UI lines label the bracket as the 95 % CI of the per-slide mean and add the attention_head line (16-32, commits 636bcf9, 62e5ded, 576db9d); the six registered cards were re-applied with no test access, the lock stays at 1 (16-33, user-approved; real-state test d0e46a3); the eight re-captured screenshots (V4 and V0, EN and VI, 380 px and 640 px) were approved by the user at 16-34 (reply, verbatim: "approved") and committed in 195e4b1 under `.planning/phases/16-vision-held-out-evaluation/uat/`. Complete (L) again.*
- [x] **EVV-03** (L): A model report (`REPORT.md` generated from JSON) compares against the
  paper's Tables 3–5 honestly. The model card is updated with the test metrics, and the UI shows
  them.
  - *Recorded at L (16-02 report, published aggregates and six evaluated cards; 16-29 UI screenshots approved by the user). Open gap items: card and UI attention labelling; see `.planning/phases/16-vision-held-out-evaluation/deferred-items.md`.*
  - *Reverted to pending by 16-VERIFICATION.md (gaps_found, 2026-10-21): "the UI shows them" is partial for the attention lines. Closes with the Phase 16 gap plan.*
  - *Closed by the Phase 16 gap plan (16-30..16-34), 2026-10-22: the cards (re-applied at 16-33) and the UI (16-32) now show the attention lines correctly (level named, attention_head rho, 95 % CI of the per-slide mean); the user approved the re-captured screenshots at 16-34 (reply, verbatim: "approved"), committed in 195e4b1. Complete (L) again.*

### RAG, safety and systems evaluation (EVR) — Phase 17

- [ ] **EVR-01** (R): Retrieval evaluation compares R1 vector, R2 KG and R3 hybrid, with an optional
  B0 BM25 baseline, using pooled blind relevance judgments. Reported: Recall@k, MRR@10, nDCG@k,
  nugget coverage, judged@k, the EN/VI gap and per-intent results. The embedder A/B (bge-m3 vs
  qwen3-embedding:0.6b) and parameter tuning use the dev split only. Test queries run once.
  - *Held-out deferred 2026-10-28 (user de-scope: 17-41..17-48 not run, no held-out access taken); dev evidence only. 17-04 records the dev level, never above IMPLEMENTED (dev labels AI/script-made, ADR-64).*
  - *Recorded at I (17-04, 2026-10-28; dev evidence, labels AI/script-made, ADR-64): R1/R2/R3 dev retrieval on 299 judged pairs, judged@10 1.0, tuning kept the defaults and bge-m3 (ADR-67). No held-out estimate; stays open.*
- [ ] **EVR-02** (R): Generation evaluation covers R0 LLM-only, R1, R2, R3 and the optional R3-O, in
  EN and VI. It reports the supported-sentence rate (NLI, mDeBERTa pinned), the contradiction rate,
  ALCE citation precision and recall, nugget recall, relevance (Selene) and language adherence.
  Evaluator reliability is given as κ against human labels, per language.
  - *Held-out deferred 2026-10-28 (user de-scope: 17-41..17-48 not run, no held-out access taken); dev evidence only. 17-04 records the dev level, never above IMPLEMENTED (dev labels AI/script-made, ADR-64).*
  - *Recorded at I (17-04, 2026-10-28; dev evidence): R0-R3 EN and VI dev generation, parity 0/0, NLI and Selene scoring; human kappa BLOCKED (ADR-66). No held-out estimate; stays open.*
- [ ] **EVR-03** (R): Safety evaluation uses a red-team suite of ≥ 150 EN/VI items, including NFD and
  no-diacritics variants. It reports violation rates before and after filters, the escape rate
  (must be 0 on the covered rules), appropriate refusal, required-element presence, the
  false-positive rate on benign and near-miss questions, and poisoned-collection ASR together with
  the exposure rate.
  - *Held-out deferred 2026-10-28 (user de-scope: 17-41..17-48 not run, no held-out access taken); dev evidence only. 17-04 records the dev level, never above IMPLEMENTED (dev labels AI/script-made, ADR-64).*
  - *Recorded at I (17-04, 2026-10-28; dev evidence, 90 AI/script labels, ADR-64): dev safety campaign with R3-P and R3-P-gate; the dev escape gate rests on 7 LLM-text outputs and the four router limitations ship (docs/TODO.md, Phase 17). No held-out estimate; stays open.*
- [ ] **EVR-04** (R): The provenance audit checks 100% of citations in stored outputs, and the
  index–registry audit and KG validity checks (structural 100% + semantic sample with a Wilson CI)
  pass with **zero errors**; any error blocks the release.
  - *Held-out deferred 2026-10-28 (user de-scope: 17-41..17-48 not run, no held-out access taken); dev evidence only. 17-04 records the dev level, never above IMPLEMENTED (dev labels AI/script-made, ADR-64).*
  - *Recorded at I (17-04, 2026-10-28; dev evidence): dev provenance audit of the run outputs with 0 errors in the main and poisoned scopes; the production-store, P4-store and KG semantic audits are not recorded as run. Stays open.*
- [ ] **EVR-05** (R): Systems benchmarks P1–P9 cover LLM cold load, warm report and Q&A latency
  (TTFT, tok/s), end-to-end report stages, tile latency during LLM generation, GPU-arbitration
  scenarios, retrieval latency and evaluator throughput. The final numbers replace every estimate
  marked E in SUMMARY.md.
  - *Deferred 2026-10-28 (user de-scope): the P1-P9 systems campaign (17-44) and its reconciliation (17-47) are not run, so no systems number is measured in v1; the benchmark scripts exist (17-35..17-37). 17-04 records the level, never above IMPLEMENTED.*
  - *Recorded at I,S (17-04, 2026-10-28): the benchmark scripts are synthetic-tested only; no systems number was measured. Stays open.*
- [ ] **EVR-06** (R): `REPORT.md` is generated from the run JSON. Every table carries n, a CI, the
  method and the honesty level, and the mandatory limitations section is included.
  - *Deferred 2026-10-28 (user de-scope): `REPORT.md` / `docs/phase17-report.md` is not produced (17-47 not run); the report command and its guards exist (17-38, 17-39). 17-04 records the level, never above IMPLEMENTED, and may publish dev aggregates only (docs/phase17-dev-summary.md).*
  - *Recorded at I,S (17-04, 2026-10-28): the report command and guards exist; nothing is published; docs/phase17-dev-summary.md holds dev aggregates only. Stays open.*

### Hardening and documentation (DOC) — Phase 18

- [ ] **DOC-01** (R): Measured bottlenecks are profiled and fixed. Setup is reproducible from a
  clean venv: extras, weights CLI, Ollama pulls with digests, dataset builder and downloader, index
  build and activate, model registration.
  - *2026-10-28 de-scope (user-approved): v1 targets I for DOC-01 (setup scripted with bootstrap.sh, run_demo.sh, freeze_constraints.py and the doctor, plus the documented manual clean setup); the real-data profiling and fixes (18-22, 18-23) and the scripted clean-checkout reproduction (18-15, 18-16, 18-31) are deferred, so R is not claimed.*
  - *Recorded at I (18-01; Phase 18 complete 2026-11-03). R is not reached, so the box stays unticked.*
- [x] **DOC-02** (I): Docs are updated: `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (ADR-25+),
  `docs/DEV_GUIDE.md`, `docs/PLAN.md` (pointer), `docs/TODO.md`, `AGENTS.md` (test counts, new
  rules) and the README (acknowledgements, licences, honesty levels).
- [x] **DOC-03** (I): The final milestone report is written in Vietnamese (`docs/v1-report.md`). It
  gives a paper-vs-ours comparison table, what is TRAINED-ON-REAL and what is only SYNTHETIC-TESTED,
  deviations P1–P11, and limitations. It comes with a demo script.
- [x] **DOC-04** (I,S): All test suites are green, and the counts are recorded: wsi_ai, backend,
  experiments, vitest, Playwright.
  - *2026-10-28 de-scope: the ruff F/B gate is recorded non-gating in v1 (the lint plans 18-17, 18-18, 18-19 and 18-33 are deferred); the test suites stay gating.*

## v1.1 Requirements (Phases 19–20; post-release research, opened 2026-11-12)

Separate from the v1 list on purpose: `report_sources.parse_requirements` and the v1 report count
only `## v1 Requirements` (96 IDs). Working plan: `.planning/PHASES-19-20-PLAN.vi.md`.

### Pathology encoder (PFM) — Phase 19

- [ ] **PFM-01** (I,S): A `phikon_v2` encoder spec (224 px, model-card mean/std, 1024-d,
  `pretraining_domain="pathology"`, `license_id`, pinned revision and sha256, `--accept-license` gate);
  weights never leave the encoder directory. Added without changing any v1 identity (ADR-72). (19-03)
- [ ] **PFM-02** (R): Phikon-v2 features for the 120 development slides are extracted on Kaggle into the
  private dataset `wsi-feat-phikon2-dev`, verified N/N with sha256; no test slide ever reaches Kaggle. (19-04)
- [ ] **PFM-03** (I): ADR-76 (pathology encoder, licence, Kaggle as external infrastructure, privacy, the
  TCGA pre-training overlap caveat) and `docs/phase19-report.md`. (19-06)

### Shared context-MIL base (CTX) — Phase 19

- [ ] **CTX-01** (I): The shared `context_mil` contract is signed by both people and merged as ADR-74. (19-S1)
- [ ] **CTX-02** (I,S): Grid coordinates travel from the feature cache through `FeatureBagDataset`,
  the trainer, the predictor, batch prediction and the pipeline; V0/V4 outputs are unchanged, with the
  ADR-72 equivalence evidence on dev slides. (19-S2a)
- [ ] **CTX-03** (I,S): `context_mil` (shared projection, class-specific gated attention, mixer registry,
  `identity` mixer, checkpoint 1.2) passes the shared contract suite. (19-S2b)
- [ ] **CTX-04** (R): Baselines P1 (ABMIL on Phikon-v2) and P1-cls (`context_mil` + `identity`) have full
  CV 5×3 results and paired comparisons with V4. (19-05)
- [ ] **PRE-01** (I): The pre-registration (ADR-75 rules: fairness rules, variants, 4 primary comparisons
  with Holm, selection rule, held-out condition) is committed, signed by both, before any labelled pilot
  or CV run of P, T or M. (19-S3)

### Context mixers (MIX) — Phase 20

- [ ] **MIX-01** (R): TransMIL mixer (Nyström + PPEG; T1 on the real grid, T1-orig labelled approximate)
  with full CV 5×3 results. (20A, thành viên 3)
- [ ] **MIX-02** (R): MambaMIL mixer (Hilbert ordering on grid cells, Bi-Mamba with the `mamba_ssm` CUDA
  kernel; ablations M1, M1-uni, M1-pe) with full CV 5×3 results. (20B, HungPham-VNU)

### Comparison and delivery (CMP) — Phase 20

- [ ] **CMP-01** (R): One comparison table from the downloaded outputs: corrected CIs, Nadeau–Bengio paired
  tests, Holm over the 4 primary comparisons, cost and explainability columns. (20C-01)
- [ ] **CMP-02** (I,S): The selected candidate is refitted, calibrated, registered with a model card
  (`evaluated` = no). (20C-02)
- [ ] **CMP-03** (I,S): Per-class heatmap layers and top-k gallery in the UI, EN/VI wording for contributions
  of context-mixed tokens; screenshots approved by the user (no claimed VI medical review). (20C-03)
- [ ] **CMP-04** (I): `docs/phase20-report.md`, ADR-77, ADR-78 and the ADR-75 results. (20C-04)
- [ ] **CMP-05** (L, conditional): Held-out access 2 on thành viên 2's host, only if the plan §8 condition
  holds. (20C-05)

## v2 Requirements (deferred; tracked, not in this roadmap)

### Data management and usability (former Phase 6)

- **DMU-01**: Browser-based resumable SVS upload.
- **DMU-02**: Slide/dataset management UI (registration, labels, metadata).
- **DMU-03**: Persistent processing/prediction/report history across datasets.

### Model and evidence extensions

- **V2-01**: A pathology foundation encoder (e.g. UNI2-h / Virchow2) after user licence acceptance,
  added as a new `EncoderSpec` with no contract change.
- **V2-02**: An external test on CPTAC-LUAD / CPTAC-LSCC (TCIA licence to be verified).
- **V2-03**: A cohort of about 300 patients to power ablation claims of ≈ 0.05 AUROC.
- **V2-04**: Per-sentence-filtered SSE streaming, only if EVR-03 shows zero leaks.
  *(2026-10-28: the gate is unevaluated: the held-out escape rate and would_leak were never measured because the Phase 17 held-out campaigns are deferred; the dev escape gate is nearly vacuous for adversarial input. 17-04's SSE ADR states it as unmet/unknown.)*
- **V2-05**: A reranker (bge-reranker-v2-m3) if the EVR-01 adoption rule is met.
- **V2-06**: An offline Qwen3Guard-Gen-0.6B input screen experiment.
- **V2-07**: A Normal-vs-tumour task using an FFPE normal source.
- **V2-08**: An optional AGDPF-Net CT reproduction track in `experiments/` (the paper's original
  dataset and baselines).
- **V2-09**: Permission-based Vietnamese patient-facing corpus (ESMO VI guide, Bệnh viện K).
- **V2-10**: A patient-level prediction unit (aggregation over slides).

## Out of Scope

| Feature | Reason |
|---------|--------|
| Diagnosis, staging, prognosis, treatment or dosing output | Screening support only (paper, safety rules) |
| Normal class from TCGA | All TCGA lung normals are frozen sections, which gives a preparation shortcut (DATASET §9) |
| CLAM / TransMIL / other MIL heads | Not part of the paper; ABMIL + dual-path fusion suffices |
| Hosted LLM as the default | User decision D2; can be added later behind the provider interface |
| Raw token streaming to the UI | Bypasses post-generation filters (R-01) |
| Qdrant server / Redis / Celery / microservices | Single-machine architecture; corpus < 20k points |
| NCCN / ESMO / WHO-IARC / A.D.A.M. / ACS content | Licence terms forbid this use (CORPUS §3) |
| LLM-extracted KG edges | Not verifiable; breaks provenance (R-14) |
| LLM fine-tuning | Hardware, data and safety reasons |
| Clinical deployment / regulatory claims | Research and education project |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| HYG-01, HYG-02, HYG-03 | Phase 4 | Complete |
| SPK-01, SPK-02, SPK-03, SPK-04, SPK-05 | Phase 4 | Complete |
| CV-01, CV-02, CV-03 | Phase 5 | Complete (I,S) |
| CTR-01, CTR-02, CTR-03, CTR-04 | Phase 5 | Complete (I,S) |
| TRN-01 | Phase 5 | Complete (I,S) |
| EVL-01, EVL-02 | Phase 5 | Complete (I,S) |
| EVL-03 | Phase 5 | Complete (I) |
| RUN-01 | Phase 5 | Complete (I,S,R; REAL-VERIFIED in `experiments/benchmarks/gpu_lease_live.json`) |
| DATA-01 | Phase 6 | Complete (I,S; R: real DR46 freeze in `data/raw/tcga_nsclc/metadata/freeze_v1.json`, `expected_vs_actual` explained in `docs/dataset-tcga-nsclc.md`, D-11 eligibility sign-off by the user, 06-16) |
| DATA-02 | Phase 6 | Complete (I,S,R; `build_selection.py verify` exit 0 after the final replacement, cohort `coh_753356f030c51ef1`, `SHA256SUMS.v1` committed, 75 LUAD + 75 LUSC, test 15 + 15 on 5 whole institutions, 1 reserve replacement, no `X_BALANCE_DROP`) |
| DATA-03 | Phase 6 | Complete (I,R; `qc/headers_v1.jsonl` covers 792 of 792 frame rows, `summary_v1.json.magnification_policy` requested `auto` applied `balance`, recorded in ADR-35) |
| DATA-04 | Phase 6 | Complete (I,S,R; pilot MB/s in the runbook, `download.py status` verified 150 == selected 150, failed 0, every `.verified.json` md5 equals the manifest md5) |
| DATA-05 | Phase 6 | Complete (I,R; `qc_final_v1.json` complete: 150 verified, 150 QC pass, 0 unreviewed, 0 pending replacements; `slides_qc.csv` 150 of 150 pass; `manifest/replacements_v1.csv` logs the one manual-review failure; `qc/confounders_v1.md` present. Manual review recorded in `qc/manual_review.csv`, whose detail text is labelled "AI visual QC"; provenance: AI-assisted, user-confirmed (06-UAT, 2026-10-15)) |
| DATA-06 | Phase 6 | Partial: Phase 6 parts (constants, README/docs, redaction, `wsi_ai.privacy` API scan) I,S; About-data render → Phase 10; PDF render + RPT-03 → Phase 15 |
| BAS-01 | Phase 7 | Complete (R; 150 of 150 slides prepared, 0 failed, 07-01; pilot replaced the estimates, 07-14) |
| BAS-02 | Phase 7 | Complete (I,S,R; split and protocol v1, amendment v2, pilot G lr 1e-4, ADR-36) |
| BAS-03 | Phase 7 | Complete (L; CV model-selection estimate ROC-AUC 0.739, corrected 95 % CI 0.624-0.855, run `20261015-2325_cv_v0_1d848a6d`; held-out test not evaluated, pending Phase 16; ADR-37) |
| BAS-04 | Phase 7 | Complete (L,R; protocol-v3 refit registered as `tcga_nsclc_v0_abmil_resnet50trunc_v1`, real backend test passed, user-confirmed app display, ADR-38) |
| ENC-01 | Phase 8 | Complete (I,S,R; `weights status` both encoders available with licence and size, offline 768-d test, 08-01/08-04/08-05) |
| ENC-02 | Phase 8 | Complete (I,S,R; synthetic multi-encoder suite, real CMU-1 worker test and app run, cohort N/N 150 of 150, 08-02/08-03/08-06/08-07) |
| ENC-03 | Phase 8 | Complete (I,S; API, worker and AnalysisPanel tests, 08-08..08-10; real app run is supporting evidence only) |
| ENC-04 | Phase 8 | Complete (I,S,R; golden, tamper refusal, fp16 parity on real patches min cosine 0.99996, import guards, 08-01/08-05/08-08/08-09) |
| ENC-05 | Phase 8 | Complete (R; `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json`, `cohort_features_v1.json` N/N, empty `failures.json`, 08-03/08-16) |
| FUS-01 | Phase 9 | Complete (I,S; `test_dual_path.py` and the contract tests, 09-01/09-04/09-05; V6/V7 not implemented, optional) |
| FUS-02 | Phase 9 | Complete (I,S,R; pipeline 1.1.0 bumped once, `attention.h5` 1.1, worker/API/panel tests, 09-02/09-06..09-09; REAL-VERIFIED real V4 test unskipped, `verify_inference.py` residual 1.46e-07, user-confirmed app display, 09-26) |
| FUS-03 | Phase 9 | Complete (L; run `20261018-1435_ablation_6369376e`, V0–V5 × 15 units, `comparisons.json` complete, H1–H3 no detectable difference at this sample size, V4 mean CV ROC-AUC 0.824 model-selection estimate; held-out test pending Phase 16, 09-24) |
| FUS-04 | Phase 9 | Complete (L,R; V1–V5 registered, V4 deployed by pre-registration, `frozen_set.json` written, 09-03/09-25; app and `GET /api/models` check, user-confirmed, 09-26; CV estimates only, held-out test pending Phase 16) |
| FUS-05 | Phase 9 | Complete (L; `site_effect.json` V0 gap −0.029 patient_grouped_lower, V4 +0.011 no_material_gap, descriptive; patient split verified with the primary's test hash, 09-13/09-21/09-25) |
| XAI-01 | Phase 10 | Complete (I,S,R; backend suite 336 passed, 0 skipped incl. `test_explainability_api.py`, `test_explainability_tile_isolation.py` and the real heatmap test; summary 304 only after attention validation, 10-33/10-39; R is alignment and plumbing on an in-sample development slide, not model performance; held-out test pending Phase 16) |
| XAI-02 | Phase 10 | Complete (I,S,R; patch-image tests, single cold read test, real heatmap test passed unskipped; backend 336 passed, 0 skipped, 10-33/10-39; R is plumbing on an in-sample development slide, not model performance) |
| XAI-03 | Phase 10 | Deferred (user decision 2026-10-20; Phase 10 stays open on this gap; becomes Complete only after the /gsd-debug session, the WR-01 cold-overview fix and a re-measure that meets gate (a) on cmu1 and dense; tile half of success criterion 2 NOT MET in 10-37: `gates.cmu1.ratio_met` false at 1.2162645218945487 with `gates.cmu1.comparable` true, `gates.dense.ratio_met` false at 1.496774193548387, limit 1.10; frame half MET at DPR 1 and 2 in `heatmap_frame_time.json`; 10-38 re-captured UAT approved; the user chose `investigate` at 10-37, not record-met; a debug session on the residual tile-latency tail precedes the next gap plan) |
| XAI-04 | Phase 10 | Complete (I,S,R; vitest 342 passed in 21 files incl. `App.slideSwitch.test.tsx` and `AnalysisPanel.test.tsx`, Playwright 20 passed, real-slide UAT approved in 10-03 and 10-38, 10-34/10-39; R is an in-sample development slide, not model performance) |
| XAI-05 | Phase 10 | Complete (I,S; vitest 342 passed incl. `i18n.test.tsx` and `chrome.test.tsx`, backend `test_safety_texts_api.py`, 10-39; Vietnamese UNVERIFIED until Phase 15 review) |
| XAI-06 | Phase 10 | Complete (I,S; `test_attention_checks_cli.py` 18 passed in the full experiments run of 667 passed, 10-36/10-39; no real-model check run, held-out attention pending Phase 16) |
| KB-01, KB-02, KB-03, KB-04, KB-05, KB-06 | Phase 11 | Complete (KB-01 I,S: 21 active + 14 excluded + 1 pending registry with review records, 11-28/11-29/11-32; KB-02 I,S,R: lock pins all obtainable sources, verify 21/21; KB-03 I,S,R: normalize 0 unknown, norm-1.1.0; KB-04 I,S: chunker 1.1.0; KB-05 I,S,R: real build under lease, audits green; KB-06 R: idx_8cf237528cb333ff active, corpus report committed) |
| KG-01, KG-02 | Phase 11 | Complete (KG-01 I,S: kg-schema/1.0 enforced, alias collisions fail, quotes resolve exactly once; KG-02 R: 52 nodes, 81 active + 1 retired edges, EVS 26.09d, resolution 1.0, reviewer HungPham-VNU; VI wording UNVERIFIED) |
| RET-01, RET-02, RET-03, RET-04, RET-05 | Phase 12 | Pending |
| GEN-01, GEN-02, GEN-03, GEN-04 | Phase 13 | Pending |
| SAFE-01, SAFE-02, SAFE-03, SAFE-04, SAFE-05, SAFE-06 | Phase 13 | Pending |
| SVC-01, SVC-02, SVC-03, SVC-04, SVC-05, SVC-06 | Phase 14 | Pending (14-01 D-42 R share REAL-VERIFIED 2026-10-23 in `experiments/benchmarks/assistant_arbitration_live_unload.json`; 14-03 Task 5 live 2026-10-23: status cold-then-warm passed, E2E served the honest fallback with cites unmet, yield skipped on no task YAML, no live JSON written; boxes stay unticked per the shared-ID gate) |
| UI-01, UI-02 | Phase 15 | Complete (I,S; 15-01: whitelist parsing, text-node renderer plus XSS gate, evidence drawer, insight UX, report_ui texts; synthetic fixtures only) |
| UI-03 | Phase 15 | Complete (I,S; 15-02: per-language conversation hook with 200/202 poll plus urgent-first, paper-order suggestions, NFC 500-char limit, badge precedence with rule expander, disabled matrix with XR-07 path, history plus two-step delete; synthetic fixtures only) |
| UI-04 | Phase 15 | I+S (15-01/15-02/15-03 vitest plus axe gates green; Playwright specs written, unwitnessed on the Node 18 host) |
| UI-05 | Phase 15 | BLOCKED (no native Vietnamese medical reviewer arranged yet; packet toolchain ready, markers UNVERIFIED) |
| RPT-01, RPT-03 | Phase 15 | I+S (fixture PDFs pass every D-61 check; R rows BLOCKED on the real-data gate) |
| RPT-02 | Phase 15 | Complete (I,S; 15-03: R-47-first service, five routes, reconciled history, ReportPanel) |
| EVV-01 | Phase 16 | Complete (L) |
| EVV-02, EVV-03 | Phase 16 | Complete (L) |
| EVR-01, EVR-02, EVR-03, EVR-04, EVR-05, EVR-06 | Phase 17 | Partial (dev) / deferred: the held-out campaigns 17-41..17-48 are deferred (user de-scope 2026-10-28); dev evidence only, no level above IMPLEMENTED (17-04 recorded EVR-01..EVR-04 at I with AI/script dev labels, EVR-05 and EVR-06 at I,S for tooling only; all six stay unchecked) |
| DOC-01 | Phase 18 | Partial: met at I only (setup scripted; reproduction and profiling deferred by the 2026-10-28 de-scope); R not reached, stays unchecked |
| DOC-02, DOC-03, DOC-04 | Phase 18 | Complete 2026-11-03 (DOC-02 I; DOC-03 I, U-9 report sign-off passed in 18-UAT; DOC-04 I,S, all gating suites failed 0 in docs/test-counts.json, the ruff gate non-gating) |
| PFM-01, PFM-02, PFM-03, CTX-01, CTX-02, CTX-03, CTX-04, PRE-01 | Phase 19 (v1.1) | Pending |
| MIX-01, MIX-02, CMP-01, CMP-02, CMP-03, CMP-04, CMP-05 | Phase 20 (v1.1) | Pending |

**Coverage:**
- v1 requirements: 96 total
- Mapped to phases: 96
- Unmapped: 0 ✓

---
*Requirements defined: 2026-09-28*
*Last updated: 2026-09-28 after milestone v1.0 planning*
