# Phase 7: Baseline MIL on real data (first real checkpoint) - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** BAS-01, BAS-02, BAS-03, BAS-04 · **Honesty target:**
- BAS-01: R.
- BAS-02: I+S (synthetic suite) plus R (the real pilot G and CV runs).
- BAS-03: L.
- BAS-04: L+R.

Every performance number is a CV **"model-selection estimate"**. The site-disjoint held-out test stays **LOCKED with 0 accesses** and is unlocked only in Phase 16.

**Depends on:**
- Phase 5: CV splitter, checkpoint 1.1 and factory, trainer scheduler, statistics, run manifest, test lock, GpuLease.
- Phase 6: cohort on disk and QC-complete; label CSV with `site_id` / `fold` / `fold_r1` / `fold_r2` and acquisition columns; task YAML; replacement loop.
- Phase 4, through both: `mpp_tolerance`, the explicit candidate-cap error, the `data/*` ignore rule.

<domain>
## Phase Boundary

**Delivers** the first genuinely trained, calibrated and registered checkpoint: **V0 = `resnet50_trunc_imagenet` + gated ABMIL**. This clears the v0.3 blocker in `docs/TODO.md:108-111` and `experiments/README.md:7-10`.

1. **BAS-01 — batch preparation.**
   - Phase 2 manifests and resnet feature caches for **every** cohort slide, dev and test. This is label-free, and Phase 16 needs the test features.
   - Runs under the GpuLease, with a failure code per slide.
   - A 10-slide dev pilot produces the committed `experiments/benchmarks/tcga_resnet_pilot.json`. It replaces the E rows in SUMMARY "Key numbers".
   - A stable prepare report pins **one `extraction_id` per slide** for Phases 8, 9 and 16.
2. **BAS-02 — CV machinery.**
   - A `run_training()` seam plus an importable `run_cv_unit()`. Phase 9's `run_ablation.py` calls it (09 D-22).
   - `freeze_cv_split.py` builds a frozen `cv_split.json` from the CSV fold columns, with frozen inner early-stopping splits.
   - `run_cv.py` runs site-preserved 5 folds × 3 repeats, exports OOF logits and writes a `report.json` per unit.
   - Pilot G tries lr ∈ {1e-4, 5e-4} on V0, repeat 0. Its outcome is recorded as `eval_protocol.yaml` **v2**, which Phase 9 consumes unchanged.
3. **BAS-03 — V0 results.**
   - Corrected fold-level CIs and pooled-OOF bootstrap CIs.
   - Calibration before and after temperature scaling (T fitted on the pooled OOF logits).
   - Site probe, scanner probe, confounder-only baselines, and strata by scanner, magnification, compression and institution.
   - `REPORT.md` is generated from JSON, and everything is labelled "model-selection estimate".
4. **BAS-04 — refit, registration and app.**
   - V0 is refit on the whole development set, using the inner early-stopping split, as a checkpoint 1.1 with a `calibration` block.
   - `register_model.py` writes `model_card.json` (`model-card/1.0`) with "Held-out test: not yet evaluated".
   - `result.json` gains optional calibrated fields.
   - The AnalysisPanel shows a calibrated real prediction and a model-card line for a TCGA **development** slide.

**Not in this phase:**

| Item | Owner |
|---|---|
| CV splitter, checkpoint 1.1 + `build_model`, multi-part bags, scheduler, statistics library, run-manifest writer, test lock, GpuLease (consumed only, not re-implemented) | Phase 5 |
| Cohort download, QC, reserve replacement tooling, barcode redaction (`public_display_name`) | Phase 6 |
| ConvNeXtV2/Swin specs, repeatable `--encoder-id`, `extract_features_multi`, `--require-existing-manifest` | Phase 8 |
| `dual_path_abmil`, V1–V5 ablation, `stats_compare.py`, paper-style Welch/Cohen's d, patient-grouped sensitivity (FUS-05), the single `INFERENCE_PIPELINE_VERSION` bump, `class_contribution`, `class_logits` in `result.json`, V4 registration | Phase 9 |
| Screening tab, full ModelCard component, `GET /api/models/{id}/card`, heatmap and top-k, i18n, confidence bands | Phase 10 |
| Cooperative lease yielding at slide boundaries (priority ≥ 10), job lanes | Phase 14 |
| Test unlock, test metrics, attention checks, model-card test update | Phase 16 |
| Any LLM or RAG work | Phases 11–15 |

</domain>

<decisions>
## Implementation Decisions

### A. Honesty, inputs, test lock
- **D-01 Honesty labels (R-23; EVALUATION §8 "Honest reporting" 1 and 3).**
  - Real runs write `run_manifest.honesty_level: "TRAINED-ON-REAL"`.
  - Every metric table carries:
    - the label `"model-selection estimate (site-preserved 5×3 CV on the development set)"`;
    - n patients and n slides;
    - the CI method and the resampling unit;
    - the test-access count.
  - Pilot G numbers are labelled `"lr-selection pilot (repeat 0) — not a performance estimate"`.
  - Synthetic runs write `SYNTHETIC-TESTED`. Their `REPORT.md` starts with `SYNTHETIC FIXTURE — pipeline check only, not performance` and never contains "model-selection estimate" (tested).
  - Benchmark JSON carries `honesty_level: "REAL-VERIFIED"`.
- **D-02 Consumed interfaces and preflight.** `prepare_features.py … --preflight` and `run_cv.py --config … --preflight` print a PASS/FAIL line per item and exit 0 or 2.
  - **Phase 4:** `PatchExtractionConfig.mpp_tolerance` and the candidate-cap exception.
  - **Phase 5** (05-CONTEXT is not written yet, so these names are UNVERIFIED; use the 05-PLAN names and keep these semantics):
    - `wsi_ai.tasks.splits.{CVConfig, make_cv_split, site_preserved_kfold}` and `GroupingStrategy.SITE`;
    - `TaskConfig.to_dict()` emitting `extra`;
    - `CheckpointContract` 1.1 (`encoders[]`, `calibration`, `training.cv`) and `wsi_ai.models.build_model`;
    - multi-selector `resolve_bags`;
    - `TrainingConfig(lr_scheduler, selection_metric="val_loss", grad_accum_bags)` and `experiments/configs/train_paper_defaults.yaml`;
    - `wsi_ai.evaluation` metrics (balanced accuracy, AP, Brier, NLL), calibration (ECE, reliability bins, `fit_temperature`), uncertainty (patient-cluster stratified bootstrap, Wilson), `stats`, the run-manifest writer, and the test lock with its access count;
    - the `experiments/configs/eval_protocol.yaml` template;
    - `wsi_ai.runtime.gpu_lease.{GpuLease, GpuBusyError, unload_ollama_models, check_cuda_headroom}`, using the signatures in 14-CONTEXT's table.
  - **Phase 6:**
    - `experiments/configs/tcga_nsclc_luad_lusc.yaml` (`dataset.cohort_id`, `dataset.label_csv_sha256`, `dataset.cv_fold_columns: [fold, fold_r1, fold_r2]`, `class_display_names`, `acknowledgement`, `attribution`);
    - `data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv` (06 D-27 columns, including `mag_class, scanner_id, scan_year, compression`);
    - `data/raw/tcga_nsclc/qc/{slides_qc.csv, manual_review.csv, qc_final_v1.json}`;
    - `qc_final_v1.json.status == "complete"`, and `build_selection.py verify` exits 0.
- **D-03 Test policy = LOCKED (R-10).**
  - (a) Every Phase 7 config carries `test_policy: locked`.
  - (b) The runners filter to `split != "test"` **before** `resolve_bags`; test caches are never opened.
  - (c) `run_training` raises `TestAccessRefused` if any train, val or eval id is a test id while the policy is locked.
  - (d) Legacy `experiments/train_mil.py`: with `test_policy: locked` in its config and a non-empty `split.test`, it exits 4 before resolving bags. Without the key, behaviour is unchanged, so `test_experiment_scripts.py:88-117` stays green. The guard matters because `train_mil.py:136-139,175-182` resolves and evaluates `test`.
  - (e) At the end of each run, a scan asserts that no test `slide_id` string appears in any file under the run dir. It writes `run_manifest.test_ids_absent: true`, or exits 4.
  - (f) `test_access_count` is read from the Phase 5 lock (EVALUATION §3.3, `data/eval_locks/<task_id>/<split_sha>.json`). It must be 0, and it is printed in every report.
- **D-04 App-verification slide.**
  - It is the first dev slide (`split ∈ {train, val}`) by sorted `slide_id` that has the pinned manifest and cache.
  - It is in-sample for the refit, so the prediction is **not** evidence, and the UI shows no ground truth.
  - The rule "no predictions on test-institution slides until Phase 16" goes into `experiments/README.md` and `docs/DEV_GUIDE.md`.

### B. Batch preparation and pilot (BAS-01)
- **D-05 `experiments/prepare_features.py` extensions.** Existing flags are unchanged, and `--encoder-id` stays single (making it repeatable is Phase 8 D-37).
  - New flags:
    - `--mpp-tolerance FLOAT`, default 0.05, passed to `PatchExtractionConfig`. Add it only if Phase 4 did not.
    - `--partition {all,dev,test}`, default `all`; dev = `split ∈ {train, val}`.
    - `--slide-ids FILE`, `--limit N`, `--pilot N` (D-08; implies `dev`), `--min-patches 50`.
    - `--gpu-lease {auto,on,off}`, default `auto` = on iff the device resolves to cuda. Also `--lease-wait-s 1800`, `--jobs-dir data/jobs`, and `--ollama-host` (default `$WSI_OLLAMA_HOST`, else `http://127.0.0.1:11434`).
    - `--allow-cpu`: without it, `--device auto` resolving to CPU exits 2. This replaces the NOTE at `:127-129`. An explicit `--device cpu` still works, as the existing test at `:164` needs.
    - `--benchmark-out PATH`, `--preflight`.
  - Report JSON (`schema: "prepare-report/1.0"`):
    - Rows are keyed by `slide_id` only; the `slide_ref` at `:136` is dropped, and stdout prints the slide_id.
    - Rows add `partition, extraction_id, feature_id, patch_count, grid_candidates, manifest_seconds, extract_seconds, patches_per_second, read_wait_share, peak_gpu_memory_allocated_bytes, process_peak_rss_bytes, from_cache, error_code, error`.
    - Runtime values come from the cache manifest runtime at `extractor.py:191-211`; `read_wait_share = main_process_wait_for_data_seconds / runtime_seconds` (`:202,204`).
    - The top level adds `label_csv_sha256, cohort_id, patch_config` (including `mpp_tolerance`), `tissue_config_key, lease{acquired, wait_s, hold_s}, ollama_unload`.
  - Exit codes: 0 all ok · 1 ≥ 1 slide failed (existing `:173`) · 2 usage, config or preflight · **5 `gpu_busy`**. Code 5 means gpu_busy in every Phase 7 and Phase 9 CLI.
- **D-06 Lease (R-02).**
  - Order: `GpuLease(jobs_dir/"gpu.lock", holder_kind="cli", holder_id=f"prepare_features:{pid}", purpose="batch_features").acquire(timeout_s=lease_wait_s)` → `unload_ollama_models(host)` → `check_cuda_headroom(2 GiB)` (VISION §7.3) → `load_encoder` (`:130`).
  - The lease is held for the whole run, because the encoder stays resident.
  - Any failure exits 5 `gpu_busy`. There is never a CPU fallback.
  - After each slide, the loop calls `lease.update_holder(progress={"done": i, "total": n})`. Keep the per-slide loop shape (`:134-154`): this is where Phase 14 D-15 inserts `maybe_yield`.
- **D-07 Failure codes.**
  - The torch-free `wsi_ai.datasets.cohort_batch.classify_failure(exc) -> str` maps exceptions by type or class name, never by message, and is backed by explicit pre-checks.
  - Codes: `slide_missing`, `slide_unreadable` (OpenSlide error), `slide_id_mismatch`, `no_mpp`, `mpp_out_of_tolerance` (pre-check `target_mpp / slide_mpp < 1 − tol`), `candidate_cap_reached` (the Phase 4 error type), `too_few_patches` (< 50, matching Phase 6 `X_QC_TISSUE`), `cuda_out_of_memory` (`ExtractionOOMError` / `OutOfMemoryError`), `feature_cache_error`, `manifest_error`, `internal_error`.
  - Slide-property failures (everything except `cuda_out_of_memory` and `internal_error`) go back through **Phase 6's loop**, with no new Phase 6 contract:
    1. Append a row to `qc/manual_review.csv`: `decision=fail`, `detail="phase7_prepare:<code>"`.
    2. `qc_slides.py run`.
    3. `build_selection.py draw --qc-failures qc/qc_failures.csv`.
    4. `download.py fetch`.
    5. `qc_slides.py run --only-new`.
    6. `finalize`.
    7. `verify` (06 D-44/D-45).
  - The replacement inherits `split` and every fold column. This must finish before D-13.
  - Transient codes are rerun; cache hits skip completed slides.
  - TRAINED-ON-REAL runs reject `missing_features: skip` (exit 2).
- **D-08 Pilot.**
  - `cohort_batch.select_pilot(samples, n=10, seed=1337) -> list[slide_id]` draws from dev rows only.
    - Per class it takes 5 slides: first ≤ 1 with `mag_class=="20x"` and ≤ 1 with `compression=="J2K"` (when present), in `random.Random(f"1337|pilot|{class}")` order over sorted slide_ids.
    - It fills the rest with ≤ 1 slide per `site_id` while possible.
  - Run settings: `--pilot 10 --num-workers 2 --batch-size 32 --precision auto`.
  - Worker trial: if the median `read_wait_share` is > 0.10 (VISION §7.2), rerun the 2 slowest slides with `--num-workers 4` into `--processed-dir data/cache/pilot_workers_trial`, then delete that dir. Adopt 4 workers iff median patches/s improves by ≥ 15 % and peak RSS stays < 3 GiB.
  - Output `experiments/benchmarks/tcga_resnet_pilot.json` (schema `bench-tcga-prepare/1.0`, committed) contains:
    - `honesty_level`, host and GPU snapshot, software, patch config;
    - per-slide rows (D-05 fields plus `mpp, mag_class, compression`);
    - `aggregate{patches_per_slide{mean,median,p90,max}, patches_per_second{median,min}, read_wait_share{median,max}, peak_vram_bytes_max, peak_rss_bytes_max, projected_cohort_hours}`, where the projection uses `est_tissue_patches` from `slides_qc.csv`;
    - `num_workers_trial|null`, `adopted_num_workers`, `replaces_estimates[]`.
  - `cohort_batch.assert_public_json(obj)` rejects `slide_ref`, `TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}`, GDC-UUID patterns and absolute paths.
- **D-09 Stable prepare artifacts.**
  - The full run writes `experiments/runs/tcga_nsclc_prepare_resnet_v1/{prepare_report.json, run_manifest.json}` under a fixed name. This is "the Phase 7 prepare report" that 08 D-37/D-40 and 09 D-23 read.
  - `slides[].extraction_id` is the **pinned extraction** for every later phase.
  - Rerunning the identical command is idempotent: manifests are reused (`:73-75`) and caches hit.
- **D-10 Fixed patch definition** (identical for Phases 8–9):
  - target_mpp 0.5 × 0.5, 256 × 256 px, `mpp_tolerance` 0.05, `min_tissue_fraction` 0.1, `max_patches` 100 000;
  - `TissueDetectionConfig()` defaults (`:124`), batch 32, precision auto, `num_workers` from D-08.

  Command (from `src/backend`):
  ```
  .venv/bin/python ../../experiments/prepare_features.py --task-config ../../experiments/configs/tcga_nsclc_luad_lusc.yaml --data-dir ../../data/raw --processed-dir ../../data/processed --weights-dir ../../data/models/encoders --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --partition all --device cuda --num-workers <2|4> --report ../../experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json
  ```

### C. Pre-registration and frozen split
- **D-11 `experiments/configs/eval_protocol.yaml` v1**, frozen by the user **before pilot G**. Phase 5's template supplies the key names; the values are fixed here. This file covers everything Phase 9 needs (09 D-20..D-26), so Phase 9's freeze step becomes a confirmation.
  ```yaml
  protocol_version: 1
  status: frozen
  task_id: tcga_nsclc_luad_lusc
  cohort_id: <task YAML dataset.cohort_id>
  label_csv_sha256: <task YAML dataset.label_csv_sha256>
  primary_metric: cv_roc_auc
  co_reported: [balanced_accuracy, accuracy, macro_f1, brier]
  cv: {grouping: site, n_folds: 5, n_repeats: 3, fold_columns: [fold, fold_r1, fold_r2],
       inner_split: {grouping: patient, stratified: true, fraction: 0.15, seed_rule: "1337+100*r+k"},
       unit_seed_rule: "1337+100*r+k", refit: {inner_fraction: 0.15, seed: 1337}}
  training_defaults: train_paper_defaults.yaml
  lr_selection: {grid: [1.0e-4, 5.0e-4], variant: V0, repeat: 0, metric: mean_fold_roc_auc,
                 tie_tolerance_auc: 0.005, tie_break: lower_lr}
  shared_hparams: {learning_rate: null, selected_by: pilot_g, pilot_run_id: null, pilot_summary_sha256: null}
  hypotheses: {H1: {a: V4, b: V3}, H2: {a: V3, b: best_single_branch, comparator_rule: "V1 or V2 with higher CV mean ROC-AUC"},
               H3: {a: V4, b: V0}, descriptive: [[V1, V2], [V5, V4]]}
  alpha: 0.05
  multiplicity: {method: holm, family: [H1, H2, H3]}
  tests: {primary: corrected_repeated_cv_t, paper_style: welch_holm_cohen_d_comparability_only}
  stats: {tie_tolerance: 0.0}
  ci: {fold_level: corrected_repeated_cv_t, pooled_oof: patient_cluster_stratified_bootstrap, test: [patient_cluster_stratified_bootstrap, wilson]}
  bootstrap: {B: 10000, seed: 1337, method: percentile}
  ece_bins: {equal_mass: 5, equal_width: 10}
  calibration: {method: temperature, fitted_on: pooled_oof_logits, repeats: 3, log_t_bounds: [-3.0, 3.0],
                apply_to: refit, never_fit_on_test: true, headline_metric: brier}
  deployed_variant: V4
  baseline_variant: V0
  test: {policy: locked_until_phase16, unlock_phase: 16}
  shortcut_review_trigger: {cv_roc_auc_mean_gt: 0.95}
  amendments: []
  ```
  - The torch-free `wsi_ai.evaluation.protocol` (extend Phase 5's loader if one exists) provides:
    - `load_protocol(path) -> dict` (validates required keys and `status: frozen`);
    - `protocol_file_sha256(path)` (the sha of the file bytes, as Phase 5 run manifests use);
    - `check_amendment(v1, v2) -> list[str]`;
    - `record_pilot_g(path, pilot_run_dir)`.
  - `run_cv.py --check-protocol` prints the validation result and the sha.
- **D-12 Amendment v2** (records the pilot outcome under the pre-registered rule).
  - `run_cv.py --record-pilot-g <pilot_run_dir>` rewrites the file as v1 + `protocol_version: 2` + filled `shared_hparams{learning_rate, pilot_run_id, pilot_summary_sha256}` + `amendments: [{from_version: 1, from_sha256, changed_keys: [shared_hparams], reason: "record pilot-G outcome under the pre-registered lr_selection rule", recorded_at}]`.
  - It writes with `yaml.safe_dump(sort_keys=False)` behind a fixed header comment.
  - `check_amendment(<pilot_run>/eval_protocol.yaml byte copy, v2)` must return `[]`: only `protocol_version`, `shared_hparams` and `amendments` may differ.
  - The user commits v2.
  - Guards:
    - `--pilot-g` requires v1 with `learning_rate: null`.
    - CV and refit require v2, a passing amendment check, and a git-clean file (`git status --porcelain experiments/configs/eval_protocol.yaml` empty); otherwise exit 2.
    - Synthetic runs skip the git check.
  - Any later change needs `protocol_version: 3` and a DECISIONS entry. Phase 9 pins the v2 sha.
- **D-13 Frozen split.**
  - CLI: `experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --protocol experiments/configs/eval_protocol.yaml --prepare-report experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json --out experiments/runs/tcga_nsclc_cv_split_v1/cv_split.json`.
    - It refuses to overwrite (exit 3) and writes `cv_split.json.sha256` plus `run_manifest.json`.
    - `--verify` recomputes and byte-compares (exit 0 or 3).
  - Construction:
    - Repeat r comes from Phase 5 `site_preserved_kfold(dataset, fold_column=protocol.cv.fold_columns[r])`, reading Phase 6's `fold` / `fold_r1` / `fold_r2`.
    - Inner splits use Phase 5's stratified patient-grouped logic (`_stratified_group_split` semantics, `splits.py:140-196`, test_fraction 0): 15 % of each outer-train, seed `1337+100r+k`.
    - The refit inner split is 15 % of all dev patients, seed 1337.
  - Content (Phase 5's schema is authoritative; add any missing field):
    - `{schema, task_id, cohort_id, dataset_sha256, label_csv_sha256, eval_protocol_sha256 (v1), grouping: "site", n_folds, n_repeats, fold_columns, extraction_ids{slide_id: ext_…} (from D-09, dev+test)`;
    - `test{slide_ids, site_ids, class_counts}`;
    - `repeats[{repeat, fold_column, folds[{fold, train_slide_ids, inner_val_slide_ids, val_slide_ids, site_ids, class_counts}]}]`;
    - `refit{train_slide_ids, inner_val_slide_ids}, warnings, created_at}`.
  - Assertions (exit 3):
    - patient- **and** site-disjointness of {outer train, outer val, test};
    - no test id in any fold;
    - inner-val ⊂ outer-train;
    - both classes in every fold, with per-fold |LUAD − LUSC| ≤ 2;
    - fold sizes within ±25 % of the mean;
    - every dev slide exactly once as outer val per repeat;
    - every slide has a pinned extraction_id.
  - This file is the pairing guarantee that Phases 8, 9 and 16 use unchanged. Its sha is committed in `tcga_nsclc_v0_cv.yaml: cv.split_sha256`, and the file itself stays git-ignored (it is reproducible with `--verify`).

### D. Training machinery (BAS-02)
- **D-14 `experiments/configs/tcga_nsclc_v0_cv.yaml`.** Paths are relative to the file, following the `train_mil.py` `_resolve` convention.
  - Identity and paths:
    - `run_kind: cv`, `variant: V0`, `architecture: abmil`, `provenance: trained_on_labeled_data`, `test_policy: locked`;
    - `task_config: tcga_nsclc_luad_lusc.yaml`, `data_dir: ../../data/raw`, `processed_dir: ../../data/processed`, `output_dir: ../runs`;
    - `prepare_report: ../runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json`;
    - `cv: {split_file: ../runs/tcga_nsclc_cv_split_v1/cv_split.json, split_sha256: <hex>}`;
    - `eval_protocol: eval_protocol.yaml`, `training_defaults: train_paper_defaults.yaml`;
    - `model_id_prefix: tcga_nsclc_v0_abmil_resnet50trunc`, `refit_model_id: tcga_nsclc_v0_abmil_resnet50trunc_v1`.
  - Features and model:
    - `features` = `train_abmil.yaml:13-22` (resnet50_trunc_imagenet, weights dir, patch signature D-10);
    - `missing_features: error`;
    - `model: {hidden_dim: 256, attention_dim: 128, dropout: 0.35, gated: true}`.
  - Training (R-11; asserted equal to `train_paper_defaults.yaml`, and `learning_rate` is taken **only** from the protocol):
    - `{epochs: 100, weight_decay: 5.0e-4, lr_scheduler: {type: reduce_on_plateau, factor: 0.5, patience: 2, min_lr: 1.0e-6}, selection_metric: val_loss, early_stopping_patience: 5, class_weighting: inverse_frequency, max_instances_train: 8192, grad_accum_bags: 1, device: cuda, deterministic: true}`.
    - `device: cpu` is allowed only as an explicit edit. It is recorded, pilot G and CV must match, and there is never an auto fallback.
  - Lease: `lease: {enabled: auto, wait_s: 1800}`.
- **D-15 Runner seam** in `src/ai/wsi_ai/training/runner.py` (torch). If Phase 5 (05-03) put `run_training` elsewhere, move it here and keep a re-export; `train_mil.py` imports it.
  - `run_training(ctx: CVContext, *, train_ids, val_ids, eval_sets: dict[str, list[str]], out_dir: Path, model_id: str, seed: int, learning_rate: float, training_meta: dict) -> TrainingRunOutput(checkpoint_dir, report, predictions: dict[str, list[dict]], metrics: dict[str, dict | None], history, best_epoch, stopped_early, epoch_seconds)`. `val_ids` is the inner split only.
  - Additive trainer keys:
    - `evaluate_bags` per-slide dicts (`trainer.py:214-222`) gain `"logits": [float, …]`;
    - history records (`:143-151`) gain `lr`, `epoch_seconds` and `load_seconds` (time spent in `train_ds[i]`).
  - Extraction pinning: `resolve_bags(..., extraction_ids: Mapping[str, str] | None = None)` keeps only candidates whose `identity.extraction_id` matches (filter at `bag_dataset.py:98`; use Phase 5's multi-selector signature). A mismatch counts as missing (exit 6). This stops an app-created, newer, ROI-limited cache from being picked (`:102-104`).
  - The checkpoint and report `task` blocks are path-sanitised: every `*_manifest`, `*_path` or `*_dir` value, including inside `extra.dataset`, is reduced to its basename. This extends the `train_mil.py:190` rule.
- **D-16 `run_cv_unit` (the Phase 9 interface).**
  - Signature: `run_cv_unit(spec: CVUnitSpec, ctx: CVContext) -> CVUnitResult`.
    - `CVUnitSpec(variant, repeat, fold, train_ids, inner_val_ids, outer_val_ids, seed, learning_rate, model_id, unit_dir)`.
    - `CVContext(cfg, task, dataset, processed_dir, selectors, extraction_ids, architecture, model_config, training_config, provenance, test_ids, test_policy, lease)`.
    - `CVUnitResult(report, oof_rows, checkpoint_dir, best_epoch, stopped_early, epoch_seconds, unit_seconds)`.
  - Seeds: `unit_seed(r, k) = 1337 + 100*r + k`, identical across variants.
  - Lease: acquired per unit (`purpose="cv_training"`) and released between units (09 D-22).
  - Outputs:
    - `cv/fold_{k}_rep_{r}/report.json` and `checkpoint/<prefix>__r{r}f{k}/` are written atomically;
    - fold checkpoints are contract 1.1 with `training.cv={repeat, fold, unit_seed, cv_split_sha256, eval_protocol_sha256}` and are **kept** (≈1–2 MB each) for the Phase 16 stability checks.
  - Class weights (`trainer.py:86-94`) are computed on the unit's outer-train bags only. Val loss is also class-weighted (`:113,142`); this is recorded.
- **D-17 `experiments/run_cv.py`.**
  - CLI: `--config PATH [--pilot-g] [--record-pilot-g RUN_DIR] [--repeats 0,1,2] [--folds 0-4] [--resume RUN_DIR] [--preflight] [--check-protocol]`.
  - `run_id = YYYYMMDD-HHMM_{pilotg-v0|cv-v0}_<config-sha8>` (EVALUATION §7).
  - Layout of `experiments/runs/<run_id>/`:
    - `run_manifest.json`, `config.yaml`, `eval_protocol.yaml` (byte copy), `cv_split.json` (byte copy, sha verified; this replaces EVALUATION §7 `cv/folds.json`, following the 08/09 naming);
    - `cv/fold_{k}_rep_{r}/…`, `cv/oof_predictions.jsonl`, `cv/summary.json`;
    - `cv/reproducibility.json` (cv runs) or `pilot_g.json` (pilot runs);
    - `calibration/{temperature.json, oof_reliability.json}`;
    - `bias/{site_probe,scanner_probe,confounder_baselines,strata}.json`;
    - `REPORT.md`.
  - Unit `report.json` follows the train_mil schema: `unit{variant, repeat, fold, seed, lr}`, `metrics{train, inner_val, outer_val}`, `test: {status: "locked"}`, history, device, `lease{wait_s, hold_s}`.
  - `--resume` skips units whose report and checkpoint exist with the same config sha.
  - Exit codes: 0 · 2 config or protocol · 3 split sha, leakage or amendment · 4 test access refused or leaked · 5 gpu_busy · 6 missing features.
- **D-18 Pilot G** (`--pilot-g`, protocol v1).
  - Runs V0 × {1e-4, 5e-4} × repeat 0 × 5 folds = 10 units.
  - `pilot_g.json` (`pilot-g/1.0`) contains:
    - per lr: `fold_auc[5]`, mean, `epoch_seconds{median, p90}`, `load_share`, `epochs_run[5]`, `best_epoch[5]`, `unit_seconds[5]`;
    - the rule, `chosen_lr` and `tie`;
    - a projection: V0 CV hours = 15 × median unit s, refit hours, and Phase 9 hours ≈ 126 units × median unit s × 1.5 (the dual-cache I/O factor, E).
  - Rule: pick the higher mean fold ROC-AUC; if |Δ| ≤ 0.005, pick 1e-4. Undefined fold AUCs are excluded and counted. If a mean is undefined, exit 2.
  - Then run `--record-pilot-g` (D-12). The V0 CV run **re-runs** repeat 0 with the chosen lr, together with repeats 1–2 (15 units). `cv/reproducibility.json` holds the max |Δ fold AUC| against the pilot; > 0.02 is flagged, not a gate (EVALUATION §8 eng. 8).
  - REPORT.md states: "lr chosen on V0 repeat 0; its CV score is slightly optimistic" (EVALUATION §3.2.4).
- **D-19 OOF schema.** One line per (repeat, dev slide): `{"repeat", "fold", "slide_id", "patient_id", "site_id", "true_index", "true_label", "logits": [z_LUAD, z_LUSC], "probabilities": {"LUAD", "LUSC"}, "unit_model_id", "seed", "lr"}`. Each dev slide appears exactly once per repeat, which is asserted. Phase 9 appends the same schema per variant.

### E. Metrics, calibration and wording (BAS-03)
- **D-20 Metrics.**
  - Computed per unit and pooled: ROC-AUC (primary, `binary_auroc` at `metrics.py:97`), balanced accuracy, accuracy, macro-F1, per-class P/R/F1, AP per positive class next to its prevalence, Brier, NLL, ECE (5 equal-mass and 10 equal-width bins), and the confusion matrix. They use `classification_metrics` (`metrics.py:22`) plus the Phase 5 functions; undefined values are `None` plus a reason.
  - **Headline:** over J = 15 units, the mean, SD, repeat means, SD of repeat means, and the corrected 95 % CI `mean ± t₀.₉₇₅,J−1 · √((1/J + n_te/n_tr)·s²)`. `n_te/n_tr` is the mean over units of |outer val| / |outer train including inner|, ≈ 0.25, the same definition as 09 D-26.
    - Add `stats.corrected_cv_mean_ci(values, ratio)` only if Phase 5 lacks it.
  - **Secondary:** pooled OOF per repeat (N ≈ 120), with a patient-cluster class-stratified bootstrap (B 10 000, seed 1337, percentile) and the count of undefined resamples. Patient-level metrics equal slide-level ones here (one slide per patient); state this.
  - `cv/summary.json`: `{variant, label, n_patients, n_slides, class_counts, n_institutions, metrics{<m>: {unit_values[15], mean, sd, repeat_means[3], sd_repeat_means, ci95, ci_method, ratio}}, pooled_oof{rep_r: {<m>: {value, ci95, ci_method, n, undefined_resamples}}}, best_epoch_distribution, stopped_early_count, epoch_seconds, test_access_count}`.
- **D-21 Temperature (EVALUATION §3.6).**
  - A single T minimises NLL over **all pooled OOF logits of the 3 repeats** (3 × n_dev), using Phase 5 `fit_temperature` over log T ∈ [−3, 3]. T per repeat is also reported.
  - "After" metrics are **cross-fitted**: within repeat r, fold k is scaled with a T fitted on the other 4 folds. The in-sample after-T values are also given, labelled "in-sample for T", which is comparable with 09 D-24.
  - `calibration/temperature.json`: `{method: "temperature", temperature, log_t, n_predictions, fitted_on: "pooled_oof_logits", repeats: 3, per_repeat_t, bounds, before{brier, ece_em5, ece_ew10, nll}, after_crossfit{…}, after_insample{…}, transfer_note: "T from CV fold models applied to the refit model (approximation)"}`.
  - `oof_reliability.json` holds per-bin count, mean confidence and accuracy, before and after.
  - Brier is the headline calibration number; ECE is secondary.
- **D-22 Wording and the shortcut trigger.**
  - EVALUATION §3.8 wording applies: "no detectable difference at this sample size"; "better" is never used, because there is no comparison in this phase.
  - REPORT.md shows the expected AUC range 0.85–0.93 (DATASET §7.3, labelled E) as context only.
  - If the mean CV ROC-AUC is > 0.95, REPORT.md adds a "Shortcut review required" section (scanner and magnification × class tables, probes, strata). `register_model.py` then exits 6 unless `--shortcut-review-note "…"` is given; the note is stored in the card.

### F. Bias checks (BAS-03; DATASET §3.4)
- **D-23 Acquisition metadata.**
  - `bias.load_acquisition_metadata(dataset, qc_csv: Path | None) -> dict[slide_id, dict]` reads `mag_class, scanner_id, compression, scan_year, site_id` from `LabeledSample.extra` (06 D-27; `labels.py:183`).
  - It cross-checks against `slides_qc.csv` (06 D-41, joined on `slide_id`; `mpp_x`, `mag_class`, `scanner_id`, `compression`). A mismatch is a warning; a missing value is `None` plus a reason. Values are never inferred from filenames.
- **D-24 Site probe (Howard-style).**
  - Features: each dev slide's 1024-d cache is mean-pooled (`FeatureCacheEntry.load_embeddings`, `feature_store.py:133-137`, torch-free).
  - Model: leave-one-patient-out. On the training part: z-score, then PCA-32, then multinomial L2 logistic regression (λ = 1/n_train, SciPy L-BFGS-B, no scikit-learn) predicting `site_id`.
  - Reported: top-1 accuracy, balanced accuracy, chance (1/n_sites), the majority baseline, and a permutation p-value (200 site-label permutations, seed 1337, p = (1+#≥obs)/201).
  - Interpretation text: "site is identifiable from features; within-site class balance plus site-preserved folds mean this does not by itself inflate the LUAD/LUSC CV estimate".
- **D-25 Scanner probe and confounder-only baselines.**
  - The scanner probe uses the same method with `scanner_id`; levels with fewer than 2 slides become `other`.
  - `confounder_baselines.json`: for c ∈ {scanner_id, mag_class, compression, scan_year, site_id}, a per-level LUSC rate is fitted on each unit's outer-train (Laplace 1/2) and scored on its outer val. The pooled OOF ROC-AUC is reported per repeat.
  - `site_id` must equal 0.5 exactly: val sites are unseen, so every score is the prior. This is asserted.
  - Any AUC > 0.60 is flagged in REPORT.md. It is a flag, not a gate.
- **D-26 Strata.**
  - OOF metrics are stratified by `mag_class`, `compression`, `scanner_id`, `site_id` and `scan_year`: repeat 0 in REPORT.md, all repeats in the JSON.
  - Each stratum reports n and accuracy with a Wilson CI, and AUC only when both classes are present (else `None` plus a reason).
  - A single-level stratum, for example under a `40x_only` policy, is reported as such.
- **D-27 Placement.**
  - Torch-free modules, with a subprocess no-torch import test:
    - `src/ai/wsi_ai/evaluation/cv_analysis.py`: `load_oof`, `summarize_cv`, `pooled_oof_metrics`, `fit_and_crossfit_temperature`;
    - `src/ai/wsi_ai/evaluation/bias.py`: `load_acquisition_metadata`, `mean_pooled_features`, `site_probe`, `confounder_baselines`, `stratified_metrics`;
    - `src/ai/wsi_ai/evaluation/protocol.py`.
  - The CLI `experiments/analyze_cv.py --run DIR [--qc-csv PATH] [--summary-md PATH]` is idempotent and is also called at the end of `run_cv.py`. It renders REPORT.md from JSON only.

### G. Refit, contract, model card, registration and app (BAS-04)
- **D-28 Refit.**
  - The core is `runner.run_refit(ctx, split, *, model_id, learning_rate, seed=1337, calibration)`; the CLI is `experiments/refit_model.py --config PATH --cv-run DIR [--model-id ID] [--model-version 1.0.0]`. It is generic by config, so Phase 9 can reuse it.
  - It trains on `cv_split.refit.train_slide_ids`, early-stops on `refit.inner_val_slide_ids`, and uses the protocol-v2 lr (asserted equal to the CV run's) and T from `<cv-run>/calibration/temperature.json`.
  - It writes `experiments/runs/<stamp>_refit-v0_<sha8>/{run_manifest.json, config.yaml, report.json (metrics.test {status: "locked"}), checkpoint/<model_id>/}`. Exit codes are as in D-17.
  - Default id: `tcga_nsclc_v0_abmil_resnet50trunc_v1`.
- **D-29 Contract 1.1 content.**
  - `format_version "1.1"`, `architecture "abmil"`, `provenance "trained_on_labeled_data"`.
  - `encoders[0]` = resnet with preprocessing fingerprint `527fffca099d25b1` (R-06 pin). `encoder` equals `encoders[0]`, because `analysis_service.py:284-288` reads it.
  - `calibration = {method: "temperature", temperature, fitted_on: "pooled_oof_logits", n_predictions, repeats: 3, log_t_bounds, source_run_id, after_crossfit{brier, ece_em5, nll}, note}`. These are the 09 D-10 key names.
  - `training.cv = {cv_run_id, cv_split_sha256, eval_protocol_sha256, grouping: "site", n_folds: 5, n_repeats: 3, label: "model-selection estimate", summary{roc_auc, balanced_accuracy, accuracy, brier: {mean, sd, ci95, ci_method}}, lr_selection{pilot_run_id, learning_rate}}`.
  - `training.refit = {train_n, inner_val_n, best_epoch, stopped_early, seed}`.
- **D-30 `model_card.json` (`model-card/1.0`).**
  - Torch-free module `src/ai/wsi_ai/models/model_card.py`:
    - `build_model_card(contract, *, cv_summary, calibration, bias, cv_manifest, refit_manifest, task_extra, shortcut_note=None) -> dict`;
    - `validate_model_card(card) -> list[str]`;
    - `load_model_card(model_dir) -> dict | None` (None when missing or invalid);
    - `HELD_OUT_NOT_EVALUATED = "Held-out test: not yet evaluated"`;
    - `SCOPE_STATEMENT_EN` (the REPORT-UI §3.2 text).
  - **Model, encoders and task:**
    - `schema`, `model{model_id, model_version, created_at, weights_sha256_prefix(12), variant: "V0", architecture: "abmil", architecture_description: "resnet50_trunc (frozen, ImageNet) → gated ABMIL (256/128, dropout 0.35) → linear head"}`;
    - `encoders[{role, encoder_id, encoder_version, display_name, license, category, note: "ImageNet-pretrained, not a pathology foundation model"}]`;
    - `task{task_id, task_name, class_names, class_display_names (from task.extra; 06 D-30), vi_status: "UNVERIFIED", scope_statement{en, vi: null}}`.
  - **Data and protocol:**
    - `training_data{dataset, cohort_id, source, gdc_data_release, label_source, n_patients{LUAD, LUSC}, n_slides, n_institutions, label_csv_sha256, selection_manifest_sha256, acknowledgement, attribution}`;
    - `protocol{cv{…}, refit{…}, eval_protocol_sha256, cv_split_sha256, lr{value, selected_by: "pilot_g", pilot_run_id}}`.
  - **Estimates and calibration:**
    - `cv_estimate{metric: "roc_auc", mean, sd, ci95, ci_method, J: 15, label: "model-selection estimate"}`;
    - `metrics{cv{…D-20 headline}, pooled_oof{…}}`;
    - `held_out_test{status: "not_yet_evaluated", text: HELD_OUT_NOT_EVALUATED, test_access_count: 0}`. 09 D-29's `held_out_test: "not yet evaluated"` means this object.
    - `calibration` (D-29 plus `before`), `confidence_bands: null`.
  - **Bias, honesty and limitations:**
    - `bias_checks{site_probe, scanner_probe, confounder_baselines, flags[]}`, `shortcut_review: null | {triggered, note}`;
    - `honesty_level`, `honesty_note: "CV model-selection estimate; held-out test not yet evaluated"`;
    - `limitations[]`: TCGA is not a screening population; FFPE DX only; ImageNet encoder; no external test; site and scanner effects; attention is not explanation; lr chosen on repeat 0; T transfer is an approximation; the model outputs LUAD or LUSC for any slide.
  - **Provenance:** `provenance{git_commit, git_dirty, software, pilot_run_id, cv_run_id, refit_run_id, task_config_sha256, run_manifest_sha256}`.
  - Validation rules:
    - no absolute path, `data/raw`, `.svs`, barcode regex or GDC UUID in any value (acknowledgement texts containing "TCGA-LUAD" are allowed);
    - a trained card requires `cv_estimate`, `calibration` and `training.refit`, so fold checkpoints are refused;
    - `held_out_test.status == "evaluated"` requires `test_access_count ≥ 1` (Phase 16's job);
    - a synthetic card must have `honesty_level: SYNTHETIC-TESTED`.
  - `checkpoint.json` stays immutable. Phase 16 replaces `model_card.json` atomically, and Phase 9 extends the builder (encoders' licence notice, ablation block).
- **D-31 `experiments/register_model.py`.**
  - New flags: `--cv-run DIR`, `--refit-run DIR`, `--shortcut-review-note TEXT`.
  - It builds and validates the card, writes it into the tmp copy (`:46-47`) before the rename (`:48`), and prints the card's held-out line.
  - Existing exit codes stay: 2 synthetic, 3 exists. New exit codes: 4 = trained without `--cv-run` / `--refit-run`; 5 = card invalid (errors listed); 6 = shortcut review required.
  - `--allow-synthetic` without runs still succeeds, writing a minimal SYNTHETIC-TESTED card. This keeps `test_experiment_scripts.py:88-117` green.
- **D-32 Calibrated inference output (no version bump).**
  - `Prediction.calibrated_probabilities(temperature) -> np.ndarray = softmax(logits / T)` in NumPy (`predictor.py:27-36`; the same name as 09 D-13).
  - In `run_slide_inference`, after `predict` (`pipeline.py:151`), `result.json` gains:
    - `calibrated: bool`;
    - `calibration: {"method": "temperature", "temperature": T, "source": "checkpoint"} | null`;
    - `calibrated_class_probabilities: dict | null`.
    - These are the 09 D-15 names, and Phase 13 reads `calibrated` and `calibrated_class_probabilities`.
  - `class_probabilities` (`:176`) stays the raw softmax. The argmax is unchanged, which is asserted.
  - `compute_inference_id` (`results.py:28-31`) and `INFERENCE_PIPELINE_VERSION` (`results.py:25`) are **untouched**: the single bump is Phase 9's (R-08), and registered model_ids are never overwritten, so no cached result can go stale.
- **D-33 Backend (additive, torch-free, no new route or `WSI_*` key).**
  - `ModelInfo` (`schemas/analysis.py:60-72`) gains `variant: str | None`, `honesty_level: str | None`, `held_out_test_status: Literal["not_yet_evaluated", "evaluated"] | None`, `cv_estimate: dict[str, Any] | None` (`{metric, mean, ci95, label}`), `calibrated: bool = False` and `scope_statement: str | None`.
  - These are filled in `AnalysisService.list_models()` (`analysis_service.py:119-137`) from `load_model_card(self.model_registry.resolve_dir(id))`, for `available` entries only. The read may be cached by mtime, because `analysis_status` (`:354`) is polled every second. The raw card is never served.
  - `InferenceResult` (`:134-161`) gains `calibrated: bool = False`, `calibration: dict[str, Any] | None = None` and `calibrated_class_probabilities: dict[str, float] | None = None`. They pass through `_result_fields` (`:386-387`).
- **D-34 AnalysisPanel (minimal; the Screening tab is Phase 10).**
  - The TS `ModelInfo` (`api.ts:278-291`) and `InferenceResult` (`:333-361`) mirror the new fields.
  - In `PredictionView` (`AnalysisPanel.tsx:322-369`):
    - the heading reads "Model confidence (not severity)" (`analysis-confidence-heading`);
    - calibrated values carry the tag `temperature-calibrated` (`analysis-confidence-calibrated`), with the raw softmax in a `<details>` block;
    - otherwise the tag reads `uncalibrated softmax` (`analysis-confidence-uncalibrated`);
    - the scope line `analysis-scope-statement` is taken from `ModelInfo.scope_statement`.
  - Below the model select (`:244-255`), `analysis-model-card-line` reads "{honesty_level} · CV ROC-AUC {mean} (95 % CI {lo}–{hi}), model-selection estimate · " followed by `analysis-held-out-status` "Held-out test: not yet evaluated".
  - No "severity", "diagnosis" or "detected" wording, and strings stay English.
- **D-35 Real verification.**
  - `src/backend/tests/test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` is skipped unless the registered model dir, the label CSV, the prepare report and a D-04 slide with its pinned manifest and cache all exist.
  - It uses `Settings(data_dir=data/raw, processed_dir=data/processed, models_dir=data/models/checkpoints, jobs_dir=tmp)` and runs `POST /predict` with the pinned `extraction_id` → worker → result.
  - It asserts:
    - `model_provenance == "trained_on_labeled_data"`, `predicted_class ∈ {LUAD, LUSC}`, `calibrated is True`;
    - calibrated probabilities sum to 1 ± 1e-6, and their argmax equals the raw one;
    - `feature_cache_hit`;
    - `GET /api/models` shows `honesty_level == "TRAINED-ON-REAL"` and `held_out_test_status == "not_yet_evaluated"`;
    - no barcode regex in `/api/slides` or the slide metadata. A failure there is a Phase 6 D-46 defect, not something to work around.
  - Manual check: in the app, select the extraction whose id equals the pinned one. `list_patch_manifests` sorts newest first, so an app-made extraction could be the default. Then Run prediction and put a screenshot in the 07-03 SUMMARY.

### H. Docs and ADRs
- **D-36 Documentation.**
  - `experiments/README.md`: replace `:7-10`; add the TCGA runbook (prepare → protocol v1 → freeze split → pilot G → record v2 → CV → analyze → refit → register) and the dev-slide rule.
  - `docs/TODO.md:108-111`: closed at L ("CV estimate; held-out test pending Phase 16").
  - `docs/DEV_GUIDE.md` (commands), `docs/ARCHITECTURE.md` (modules, CLIs, artifacts), `AGENTS.md` (status and test counts).
  - `docs/phase7-report.md`: in Vietnamese, following the phase2/3 reports; every number is copied from run JSON with its honesty level.
  - `.planning/research/SUMMARY.md` Key numbers (M, Phase 7) and the `.planning/REQUIREMENTS.md` traceability.
  - Two ADRs, using the next free numbers at landing (ADR-25 is reserved by ROADMAP 14-03):
    - (a) "Site-preserved 5×3 CV runner: frozen cv_split.json from CSV fold columns, frozen inner splits, per-slide pinned extraction, locked test policy, V0 lr pilot recorded as protocol amendment v2";
    - (b) "Pooled-OOF temperature scaling in checkpoint 1.1; calibrated probabilities as optional result.json fields without a pipeline-version bump; model-card/1.0 at registration".

### Claude's Discretion
- Internal structure, logging and progress output of `run_cv.py`, `analyze_cv.py` and `refit_model.py`.
- HDF5 I/O, if pilot G shows `load_share` > 0.5:
  - rely on the page cache;
  - read only the sampled rows with sorted fancy indexing, which must give byte-identical bags for a fixed seed (add a test);
  - an in-RAM per-unit cache only if RSS stays < 3 GiB.
  - Cache formats do not change.
- The PCA dimension (16–64) if 32 is ill-conditioned (record the value used). Probe permutations may use 5-fold site-stratified CV instead of LOPO if LOPO × 200 takes more than 30 min (recorded).
- An optional OOF risk–coverage curve `calibration/risk_coverage.json` (descriptive; the card keeps `confidence_bands: null`).
- Figure rendering from JSON (never the only record) and caching of the model-card read in AnalysisService.

</decisions>

<plan_breakdown>
## Plan Breakdown

`REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"` (quote it; the path has spaces).

### 07-01: Batch Phase 2 manifests + resnet caches under the GPU lease; 10-slide pilot measurements
- **Objective:**
  - Every cohort slide has a Phase 2 manifest and a resnet cache on a pinned extraction.
  - The pilot replaces the E estimates.
  - Slide-property failures are resolved through Phase 6 before the split is frozen.
- **Requirements:** BAS-01.
- **Files:**
  - Create: `src/ai/wsi_ai/datasets/cohort_batch.py`, `src/ai/tests/test_cohort_batch.py`, `experiments/tests/test_prepare_features_batch.py`.
  - Outputs: `experiments/benchmarks/tcga_resnet_pilot.json` (committed) and `experiments/runs/tcga_nsclc_prepare_resnet_v1/` (ignored).
  - Modify: `experiments/prepare_features.py`, `.planning/research/SUMMARY.md` (Key numbers).
- **Tasks:**
  1. `cohort_batch.py` (torch-free): `select_pilot`, `classify_failure`, `read_wait_share`, `summarize_runtime(rows) -> aggregate`, `assert_public_json`, `PREPARE_REPORT_SCHEMA`. Verify with unit tests.
  2. `prepare_features.py`: D-05 flags and report, D-06 lease, D-07 pre-checks and codes, D-08 pilot and worker trial, `--preflight`. Verify with script tests on synthetic TIFFs (`--device cpu --gpu-lease off`); the existing `test_prepare_features_on_synthetic_slides` stays green.
  3. **User-approved:** the real pilot, once Phase 6 is complete. Verify that the JSON passes `assert_public_json` and its aggregate is filled.
  4. **User-approved:** the full cohort run (D-10 command). Verify that `ok == n_slides`, or that every failure has a code.
  5. Feed slide-property failures into the Phase 6 loop (D-07), then rerun step 4 (cache hits skip). Verify that every row is ok and that Phase 6 `verify` exits 0.
  6. Update SUMMARY.md Key numbers ("Patches / slide", resnet rate with reads: M, Phase 7).
- **Tests:**
  - `test_cohort_batch.py`:
    - `::test_select_pilot_deterministic_class_balanced_dev_only` (same ids on rerun; 5/5; no test rows; ≤ 1 per site when possible);
    - `::test_select_pilot_includes_rare_acquisition_kinds` (a 20× or J2K row is picked when present);
    - `::test_classify_failure_codes` (each exception type → its code; 49 patches → `too_few_patches`);
    - `::test_summarize_runtime_and_read_wait_share`;
    - `::test_assert_public_json_rejects_barcode_uuid_path_slide_ref`.
  - `test_prepare_features_batch.py` (skipped without resnet weights, like `test_experiment_scripts.py:142`):
    - `::test_partition_dev_excludes_test_rows`;
    - `::test_report_rows_have_runtime_fields_and_no_slide_ref`;
    - `::test_refuses_silent_cpu_fallback` (`--device auto`, `CUDA_VISIBLE_DEVICES=""`, no `--allow-cpu` → exit 2);
    - `::test_too_few_patches_reported_with_code` (`--min-patches 10000` → exit 1 with `too_few_patches`);
    - `::test_pilot_benchmark_json_public`.
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_cohort_batch.py -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO" && src/backend/.venv/bin/python -c "import json;from wsi_ai.datasets.cohort_batch import assert_public_json;assert_public_json(json.load(open('experiments/benchmarks/tcga_resnet_pilot.json')))"`
- **Done when:**
  - the pilot JSON is committed;
  - `prepare_report.json` lists every cohort slide with status ok and an `extraction_id`;
  - Phase 6 `qc_final_v1.json` is `complete` after any replacement;
  - SUMMARY Key numbers are updated.
- **Wave:** 1. Tasks 1–2 are code and can run in parallel with the code tasks of 07-02 and 07-03 (separate files). Tasks 3–5 need Phase 6 complete and **must precede** the 07-02 real tasks.

### 07-02: `run_cv.py` (inner early-stopping split, OOF export), pilot G lr grid, V0 site-preserved CV, calibration, bias checks
- **Objective:** A pre-registered, reproducible V0 site-preserved 5×3 CV with calibration and bias checks, labelled "model-selection estimate", plus the reusable per-unit interface for Phase 9.
- **Requirements:** BAS-02, BAS-03.
- **Files:**
  - Create:
    - `src/ai/wsi_ai/training/runner.py`;
    - `src/ai/wsi_ai/evaluation/{protocol,cv_analysis,bias}.py`;
    - `experiments/{freeze_cv_split,run_cv,analyze_cv}.py`, `experiments/configs/tcga_nsclc_v0_cv.yaml`;
    - `src/ai/tests/{test_training_runner,test_eval_protocol,test_cv_analysis,test_bias_checks}.py`, `experiments/tests/test_run_cv.py`.
  - Modify:
    - `src/ai/wsi_ai/training/{trainer,bag_dataset}.py`, `experiments/train_mil.py`;
    - `experiments/configs/eval_protocol.yaml` (v1, then v2);
    - `src/ai/wsi_ai/evaluation/stats.py` (only if `corrected_cv_mean_ci` is missing).
- **Tasks:**
  1. The runner (D-15/D-16), the trainer additive keys and `resolve_bags(extraction_ids=)`. Verify that `test_training.py` and `test_abmil_and_checkpoint.py` stay green and the runner tests pass.
  2. `protocol.py` (D-11/D-12). Verify with unit tests.
  3. `freeze_cv_split.py` (D-13). Verify with a synthetic site cohort.
  4. `run_cv.py` (D-17..D-19) with the D-03 lock and the `train_mil.py` guard. Verify with synthetic end-to-end tests.
  5. `cv_analysis.py`, `bias.py`, `analyze_cv.py` and the REPORT.md generator (D-20..D-27). Verify with hand-computed and planted-signal tests.
  6. **User:** freeze and commit protocol v1. Then `freeze_cv_split.py` on the real cohort, and pin its sha in `tcga_nsclc_v0_cv.yaml`. Verify that the assertions pass and `--verify` exits 0.
  7. **User-approved:** the real pilot G, then `--record-pilot-g` → the user commits v2. Verify `pilot_g.json` and that `check_amendment == []`.
  8. **User-approved:** the real V0 CV (15 units), then `analyze_cv.py`. Verify that every D-17 file exists, `test_access_count == 0` and `test_ids_absent == true`.
- **Tests:**
  - `test_training_runner.py`:
    - `::test_evaluate_bags_returns_logits_consistent_with_probabilities`;
    - `::test_history_has_lr_epoch_and_load_seconds`;
    - `::test_run_training_refuses_test_ids_when_locked`;
    - `::test_resolve_bags_extraction_pin_skips_other_caches`;
    - `::test_task_block_paths_sanitised`;
    - `::test_unit_seed_rule`.
  - `test_eval_protocol.py`:
    - `::test_frozen_v1_required_keys`;
    - `::test_check_amendment_allows_only_shared_hparams`;
    - `::test_record_pilot_g_writes_v2_with_from_sha`.
  - `test_cv_analysis.py`:
    - `::test_corrected_cv_mean_ci_hand_computed` (J = 15, ratio 0.25 → factor 0.31667);
    - `::test_oof_each_dev_slide_once_per_repeat`;
    - `::test_temperature_recovers_planted_T` (logits × 1/2.5 → T = 2.5 ± 0.2);
    - `::test_crossfit_uses_only_other_folds`;
    - `::test_pooled_bootstrap_class_stratified_seeded`;
    - `::test_summary_label_and_synthetic_banner`;
    - `::test_modules_import_without_torch` (subprocess).
  - `test_bias_checks.py`:
    - `::test_site_probe_detects_planted_site_offset` (balanced accuracy ≫ chance, p < 0.05);
    - `::test_site_probe_null_near_chance`;
    - `::test_site_confounder_baseline_exactly_half`;
    - `::test_stratified_metrics_single_class_undefined_reason`;
    - `::test_acquisition_metadata_mismatch_warns`.
  - `test_run_cv.py` (synthetic: 36 patients × 6 balanced sites, fold columns for 3 folds × 2 repeats, 4 epochs, cpu, lease off):
    - `::test_freeze_split_disjoint_pins_extractions_refuses_overwrite`;
    - `::test_run_cv_end_to_end_synthetic` (D-17 files; OOF rows = n_dev × repeats; no test id in the run dir; honesty SYNTHETIC-TESTED; T > 0);
    - `::test_pilot_g_rule_and_record_v2`;
    - `::test_cv_refuses_v1_protocol_or_bad_amendment` (exit 2/3);
    - `::test_run_cv_refuses_test_in_eval_sets` (exit 4);
    - `::test_train_mil_refuses_locked_test_policy` (exit 4);
    - `::test_resume_skips_completed_units`;
    - `::test_v0_config_training_matches_paper_defaults`;
    - `::test_missing_features_exit_6`.
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --preflight`
  - then `--check-protocol`, `--pilot-g`, `--record-pilot-g experiments/runs/<pilot_run>`, the full run, and `src/backend/.venv/bin/python experiments/analyze_cv.py --run experiments/runs/<cv_run> --qc-csv data/raw/tcga_nsclc/qc/slides_qc.csv`.
- **Done when:**
  - the V0 CV run dir is complete;
  - REPORT.md shows the corrected-CI headline, the pooled-OOF CIs, calibration before and after (cross-fitted), probes, baselines and strata, all labelled, with the test accessed 0 times;
  - protocol v2 is committed; the split sha is pinned.
- **Wave:** Code tasks 1–5 run in wave 1. Real tasks 6–8 are wave 2, after 07-01 tasks 3–5.

### 07-03: V0 refit + `register_model.py` model card + app verification on real slides
- **Objective:** A registered, calibrated TRAINED-ON-REAL V0, visible in the app, with an honest model card.
- **Requirements:** BAS-04.
- **Files:**
  - Create:
    - `src/ai/wsi_ai/models/model_card.py`, `experiments/refit_model.py`;
    - `src/ai/tests/test_model_card.py`, `experiments/tests/test_refit_register.py`, `src/backend/tests/test_phase7_real_tcga.py`;
    - `docs/phase7-report.md`.
  - Modify:
    - `experiments/register_model.py`, `src/ai/wsi_ai/inference/{pipeline,predictor}.py`, `src/ai/tests/test_inference.py`;
    - `src/backend/app/schemas/analysis.py`, `src/backend/app/services/analysis_service.py`, `src/backend/tests/test_analysis_api.py`;
    - `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `AnalysisPanel.test.tsx`;
    - the D-36 docs.
- **Tasks:**
  1. `model_card.py` (D-30). Verify with unit tests.
  2. Predictor and pipeline calibrated fields (D-32). Verify with inference tests.
  3. Backend (D-33). Verify with the backend tests and the import guard.
  4. Frontend (D-34). Verify with vitest and `tsc`.
  5. `register_model.py` (D-31). Verify with the synthetic registration tests; the existing test stays green.
  6. `refit_model.py` and `run_refit` (D-28/D-29), after 07-02 task 1. Verify with a synthetic refit test.
  7. **User-approved:** the real refit → register with `--cv-run --refit-run` → `test_phase7_real_tcga.py` → the manual app check (D-35).
  8. Docs and ADRs (D-36).
- **Tests:**
  - `test_model_card.py`:
    - `::test_trained_card_requires_cv_calibration_refit`;
    - `::test_held_out_text_when_no_access`;
    - `::test_evaluated_status_requires_access`;
    - `::test_card_rejects_paths_barcodes_uuids_allows_ack_text`;
    - `::test_synthetic_card_honesty_level`;
    - `::test_load_model_card_missing_or_invalid_returns_none`.
  - `test_inference.py`:
    - `::test_calibrated_probabilities_when_contract_has_temperature` (T = 2 → equals softmax(logits/2); argmax unchanged; `inference_id` equals `compute_inference_id(...)` with pipeline "1.0.0");
    - `::test_no_calibration_keys_without_temperature` (`calibrated is False`, nulls).
  - `test_refit_register.py`:
    - `::test_refit_register_synthetic_writes_card` (format "1.1"; `calibration.temperature` equals the CV T; held-out status `not_yet_evaluated`);
    - `::test_register_trained_requires_runs` (exit 4);
    - `::test_register_shortcut_review_required` (exit 6);
    - `::test_register_refuses_fold_checkpoint` (exit 5).
  - `test_analysis_api.py`:
    - `::test_models_list_exposes_card_summary`;
    - `::test_inference_result_passes_calibrated_fields`;
    - the existing `test_api_process_does_not_import_torch` (`:178-196`) stays green.
  - `AnalysisPanel.test.tsx`:
    - `it("shows temperature-calibrated model confidence, scope and held-out-not-evaluated line")`;
    - `it("tags uncalibrated softmax when no calibration is present")`.
  - `test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` (skip-guarded).
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/refit_model.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --cv-run experiments/runs/<cv_run>`
  - `src/backend/.venv/bin/python experiments/register_model.py --checkpoint experiments/runs/<refit_run>/checkpoint/tcga_nsclc_v0_abmil_resnet50trunc_v1 --models-dir data/models/checkpoints --cv-run experiments/runs/<cv_run> --refit-run experiments/runs/<refit_run>`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest tests/test_phase7_real_tcga.py -rs`
- **Done when:**
  - `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/{checkpoint.json (1.1, calibration, training.cv/refit), model_weights.pt, model_card.json}` exist;
  - the real test passes without skipping;
  - the AnalysisPanel shows the calibrated prediction and "Held-out test: not yet evaluated";
  - TODO no longer lists the Phase 3 blocker.
- **Wave:** Tasks 1–5 run in wave 1 on synthetic data. Task 6 follows 07-02 task 1. Task 7 is wave 3, after the 07-02 CV run. Phase 10 may consume the card schema once task 1 lands.

</plan_breakdown>

<specifics>
## Specific Ideas

**Paper elements reproduced:**
- The paper's ResNet50 comparator row becomes V0. Its Table 4 CV accuracy of 94.01 ± 0.34 is on CT and is not comparable. V0 is H3's reference in Phase 9.
- The Table 2 recipe, mapped per R-11: AdamW, wd 5e-4, ReduceLROnPlateau (0.5/2), early stopping with patience 5 on val loss with restore-best, dropout 0.35, w_c = N/(K·n_c) on the training fold, ≤ 100 epochs.
- The paper's 5-fold CV, upgraded to site-preserved 5×3.
- The Fig. 2 "Predicted Disease Class" entry signal, now produced by a real model (PAPER §9, previously "⛔ blocked").

**Beyond the paper** (PAPER §7 admits it did none of these): calibration (temperature scaling, Brier/ECE/NLL, reliability data), site and scanner bias checks, and corrected CIs.

**Deviations** (PAPER §8, R-24):

| ID | Deviation | Why |
|---|---|---|
| P1 | WSI MIL instead of a CT image classifier | D1 |
| P2 | lr grid {1e-4, 5e-4}, chosen on V0 repeat 0 with a pre-registered tie-break (EVALUATION §3.10 planned V0+V4; V4 does not exist until Phase 9, and choosing on the baseline avoids tuning toward H1/H3) | The paper's lr/bs are inconsistent |
| P3 | CV is a model-selection estimate; the test stays locked until Phase 16 | The paper conflates test and validation |
| P4 | Patient- **and** institution-grouped folds | TSS codes are label proxies (DATASET §3.2) |
| P5 | No image augmentation; seeded 8192-instance subsampling plus class weights | Augmentation does not transfer to frozen-feature MIL |
| R-24 | One bag per step (`grad_accum_bags: 1`); resnet keeps its native 256 px (only the new encoders resize, R-06) | Bags have variable size |
| — | No paper-style Welch/Cohen's d here | There is no comparison until Phase 9 |

**Reference values** (E unless marked M):
- Expected V0: AUC ≈ 0.85–0.93, accuracy ≈ 0.78–0.88 (DATASET §7.3).
- ABMIL with ImageNet ResNet-50 on TCGA-NSCLC: 0.772 / 0.866 (Shao 2021) and 85.1 % / 0.899 (Wong 2024). CLAM with the same encoder: 0.956.
- A mean CV AUC above 0.95 triggers the shortcut review.
- CI widths: pooled OOF with N = 120 at AUC 0.90 gives ≈ ±0.06 (DATASET §7.2 interpolation). The corrected CV variance factor is 0.317 vs a naive 0.067, so the SE is ≈ 2.2× larger (EVALUATION §3.7).
- Throughput: resnet ≈ 470–529 patches/s GPU-bound (M, Phase 3 / VISION §7.1). A 40× slide needs ≈ 508² level-0 reads per patch, and J2K decodes more slowly (UNVERIFIED; the pilot measures both).
- Cohort: 10k patches/slide on average (≈ 1–3 h of extraction). Fold training time is UNVERIFIED (≈ 41 MB per bag per epoch read); pilot G measures it.

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-02, R-06, R-08, R-09, R-10, R-11, R-23, R-24, and "Key numbers".
- `.planning/ROADMAP.md`: §Phase 7, plus §Phases 8, 9, 10 and 16 for the interfaces.
- `.planning/REQUIREMENTS.md`:
  - BAS-01..04;
  - consumed: CV-01..03, CTR-01..04, TRN-01, EVL-01..03, RUN-01, DATA-02/05/06;
  - downstream: ENC-02/05, FUS-03..05, XAI-04, EVV-01..03.
- `.planning/PROJECT.md` §Constraints; `AGENTS.md`; `CLAUDE.md`.

### Protocol and statistics
- `.planning/research/EVALUATION.md` §3.2–3.6, §3.8, §3.10, §7, §8, §9.
- `.planning/research/DATASET.md` §2.2, §3.4, §4.3–4.4, §6, §7.1–7.3, §8.
- `.planning/research/VISION.md` §7.1–7.3, §8.
- `.planning/research/PAPER.md` §3, §4, §7, §8, §9.

### Integration
- `.planning/research/CODEBASE-INTEGRATION.md` §1, §2.1–2.3, §2.5, §2.9, §5.
- `.planning/research/REPORT-UI.md` §3.2 (card fields, class names, scope text) and §3.4 (row "Real model, test not yet evaluated").
- `docs/DECISIONS.md` ADR-20..24; `docs/phase3-report.md`; `experiments/README.md`; `docs/TODO.md`.

### Neighbouring phase contexts (exist)
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md`: D-10, D-24, D-26/27, D-30, D-41, D-44..D-48.
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md`: D-37, D-40.
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md`: D-10, D-12..D-17, D-20..D-29.
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: the GpuLease API table and D-15 (the yield hook).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` (calibrated keys read from `result.json`).

### Created by earlier phases (must exist before the real tasks)
- **Phase 4:** the `.gitignore` `data/*` rule, `PatchExtractionConfig.mpp_tolerance` and the cap error, and the `experiments/benchmarks/*` SPK-04 JSON.
- **Phase 5:**
  - `.planning/phases/05-*/05-CONTEXT.md`;
  - `experiments/configs/{eval_protocol.yaml, train_paper_defaults.yaml}`;
  - `src/ai/wsi_ai/runtime/gpu_lease.py`;
  - `src/ai/wsi_ai/evaluation/{calibration,uncertainty,stats}.py`, the run manifest and test lock (names per 05-PLAN);
  - `wsi_ai.models.build_model`.
- **Phase 6:**
  - `src/ai/wsi_ai/datasets/`, `experiments/datasets/tcga_nsclc/{build_selection,download,qc_slides}.py`;
  - `experiments/configs/tcga_nsclc_luad_lusc.yaml`;
  - `data/raw/tcga_nsclc/{labels,qc,manifest,slides}/`;
  - `docs/dataset-tcga-nsclc.md`.

### Code read for this context
- `experiments/{prepare_features,train_mil,register_model}.py`, `experiments/configs/train_abmil.yaml`, `experiments/tests/test_experiment_scripts.py`.
- `src/ai/wsi_ai/training/{trainer,bag_dataset}.py`, `models/{checkpoint,model_registry}.py`, `inference/{pipeline,predictor,results}.py`, `tasks/{splits,task_config,labels}.py`, `features/{extractor,feature_store}.py`, `evaluation/metrics.py`.
- `src/backend/app/services/{analysis_service,slide_registry}.py`, `app/schemas/analysis.py`, `app/core/config.py`, `tests/{test_analysis_api,test_phase3_real_svs}.py`.
- `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `services/api.ts`, `tests/browser/global.setup.ts`.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`prepare_manifest`** (`experiments/prepare_features.py:53-83`): idempotent create-or-reuse keyed by the deterministic `extraction_id` (`:70`). Other structure:
  - the encoder is loaded once (`:130`);
  - the per-slide try/except loop is at `:134-154`;
  - the summary is built at `:156-168`, with exit 1 on failures at `:173`;
  - the dataset is loaded with `require_files=True` (`:109`).
- **Extractor runtime block** (`features/extractor.py:191-211`): patches/s, `main_process_wait_for_data_seconds`, encode seconds, peak GPU bytes and peak RSS. The pilot only aggregates these.
- **`train_mil` / `evaluate_bags`** (`training/trainer.py:97-187`, `:190-226`):
  - class weights = N/(K·n_c) (`:86-94`);
  - restore-best (`:156-160,174`) and early stopping (`:168-171`);
  - per-slide dicts at `:214-222`.
- **Bags:**
  - `FeatureSelector` (`training/bag_dataset.py:38-67`) and `resolve_bags` (`:81-125`, newest-candidate choice at `:102-104`);
  - subsampling seeded by `(seed, epoch, i)` (`:162`) after a full-bag read (`:160`).
- **Metrics and splits:**
  - `classification_metrics` and `binary_auroc` (`evaluation/metrics.py:22,97`): the `None` + reason convention;
  - `_stratified_group_split` (`tasks/splits.py:140-196`) and `assert_no_group_leakage` (`:104-120`).
- **Checkpoints:** `save_checkpoint` (`models/checkpoint.py:235-260`) publishes atomically; `CheckpointContract.from_dict` ignores unknown keys (`:105-116`).
- **Inference and features:**
  - `Prediction.logits` (`inference/predictor.py:27-36,81-89`);
  - `FeatureCacheEntry.load_embeddings` (`features/feature_store.py:133-137`, h5py, torch-free);
  - `_FileLock` (`:259`), which Phase 5's GpuLease reuses.
- **Synthetic fixtures:** `synthetic_cache()` and the fixture at `experiments/tests/test_experiment_scripts.py:37-85` are the template for the synthetic site cohorts (add `site_id`, `fold` and `fold_r1`).

### Established Patterns
- **One implementation:** algorithms live in `wsi_ai`; `experiments/` holds thin argparse CLIs tested through subprocess (`test_experiment_scripts.py:32-34`). The API imports torch-free modules only, guarded by `src/backend/tests/test_analysis_api.py:178-196`.
- **IDs, not paths:** the checkpoint stores the manifest basename (`train_mil.py:190`), asserted at `test_experiment_scripts.py:107`. `TaskConfig.to_dict()` currently drops `extra` (`tasks/task_config.py:79-92`; filled at `:136`), which Phase 5 fixes.
- **Honest unavailable states:**
  - `MODEL_UNAVAILABLE_MESSAGE` (`models/model_registry.py:32`);
  - synthetic checkpoints are hidden unless `allow_synthetic` (`:69`, `:92-93`);
  - `register_model.py` refuses synthetic checkpoints (`:35-37`, exit 2) and never overwrites (`:41-44`, exit 3).
- **Additive schema evolution:** `_result_fields` filters unknown keys (`analysis_service.py:386-387`). `InferenceResult` fields are required unless given defaults (`schemas/analysis.py:134-161`).
- **Test isolation:**
  - real-data tests skip when artifacts are absent (`test_phase3_real_svs.py:29-35`), and that test uses an empty tmp models dir (`:42`);
  - backend fixtures use a tmp `models_dir` (`conftest.py:71`, `test_analysis_api.py:58`);
  - Playwright uses its own `WSI_MODELS_DIR` (`tests/browser/global.setup.ts:52`) and expects "Model unavailable" (`viewer.spec.ts:67-68`). Registering V0 therefore changes no existing test.

### Integration Points
- **`experiments/train_mil.py`:** the single split (`:103-109`), test resolution (`:136-139`) and test evaluation (`:175-182`) are replaced by the runner plus the D-03d guard. The contract 1.0 build (`:185-212`) becomes 1.1 through Phase 5.
- **`inference/pipeline.py:151-188`:** after `predictor.predict` (`:151`), add the D-32 keys next to `class_probabilities` (`:176`). `inference_id` (`:136`) and the pipeline version (`results.py:25`, used at `:185`) stay unchanged.
- **Backend:**
  - `analysis_service.py:119-137` (`list_models`) fills the card fields;
  - `:284-291` (encoder check plus `compute_inference_id`) is unchanged, because the 1.1 `encoder == encoders[0]`;
  - `analysis_status` (`:346-361`) embeds `list_models()` at `:354`.
- **Schemas and TS types:** `schemas/analysis.py:60-72, 134-161` and `src/frontend/src/services/api.ts:278-291, 333-361` get the optional fields.
- **`AnalysisPanel.tsx`:**
  - `encoders[0]` at `:83` (Phase 8 D-34 replaces it);
  - default model `availableModels[0]` at `:89` (registry order is sorted, `model_registry.py:59`);
  - results matched by model + extraction at `:99-102`;
  - model select `:244-255` and synthetic warning `:256-260`;
  - `PredictionView` `:322-369`, probabilities `:329-340`, provenance `:349-350`, disclaimer `:366`.
- **Slide discovery** walks `data/raw` (`services/slide_registry.py:77`). `display_name=path.stem` (`:125`) is redacted by Phase 6 D-46; D-35 asserts this.
- **Ignore rules and settings:**
  - `.gitignore:225-232` covers `data/processed/`, `data/models/`, `data/jobs/` and `experiments/runs/`; Phase 4's `data/*` covers `data/cache/` and `data/eval_locks/`;
  - `experiments/benchmarks/` is committed;
  - settings: `models_dir` defaults to `../../data/models/checkpoints` (`app/core/config.py:53`). No new `WSI_*` key is needed.

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| The test set is evaluated through the legacy `train_mil.py` predefined path (`:175-182`) | Protocol violation; biased Phase 16 | D-03: locked policy, dev-only filter before `resolve_bags`, `TestAccessRefused`, post-run id scan | `test_run_cv_refuses_test_in_eval_sets`, `test_train_mil_refuses_locked_test_policy`, `test_ids_absent` |
| Informal app predictions on test-institution slides | Peeking at the test | D-04 rule in README and DEV_GUIDE; the real test uses dev slides | Review; `test_phase7_real_tcga.py` slide choice |
| A newer app-made cache (ROI, other mask) is picked instead of the batch cache | Wrong bags; Phase 8/9 misalignment | D-09/D-13 pinned `extraction_ids` plus the D-15 filter | `test_resolve_bags_extraction_pin_skips_other_caches` |
| HDF5 re-reads dominate epoch time (full-bag read, `bag_dataset.py:160`) | V0 CV takes days; the Phase 9 budget is unknown | Pilot G measures `load_share` and projects hours; Discretion I/O options; `--resume` | `pilot_g.json` |
| RAM pressure (4–5 GiB free) with 40× reads and 4 workers | OOM or swap | Pilot peak RSS; 4 workers only if RSS < 3 GiB | Pilot JSON `peak_rss_bytes_max` |
| Slide failures (J2K decode, cap reached, MPP outside tolerance, < 50 patches) | Missing bags; class/site-biased losses | D-07 codes; Phase 6 same-stratum replacement before the freeze; no `skip` in real runs | `prepare_report.failed`; `qc_final_v1.json` |
| Scanner, date or magnification confounding inflates CV despite site-preserved folds | Over-optimistic estimate | D-23..D-26 probes, baselines and strata; the > 0.95 trigger blocks registration | `bias/*.json` flags; register exit 6 |
| Noisy early stopping on a ≈14-patient inner split | High unit variance | Pre-registered patience 5; best_epoch distribution reported; corrected CI | `cv/summary.json` |
| T fitted on the fold models and transferred to the refit | Mis-calibrated deployed probabilities | Documented approximation; cross-fitted after-T; Phase 16 measures test ECE | `temperature.json` transfer_note |
| Protocol edited after the freeze, or the amendment does more than record the lr | Pre-registration broken; Phase 9 pairing broken | D-12 `check_amendment`, git-clean check, exit 2/3 | `test_cv_refuses_v1_protocol_or_bad_amendment` |
| Phase 5/6 names differ from those assumed | Plans fail at import | `--preflight`; adapt names, not semantics | Preflight exit 2 |
| The GPU lease is held for hours during the prepare run | App jobs wait, then fail `gpu_busy` | Run overnight; CV takes the lease per unit; yielding comes in Phase 14 | Lease wait and hold times in reports |
| GPU non-determinism between pilot G and CV repeat 0 | Irreproducible folds | Deterministic flags; `reproducibility.json` flags \|Δ\| > 0.02 | `cv/reproducibility.json` |
| Laptop sleep or crash mid-run | Lost hours | Atomic per-unit outputs; `--resume`; idempotent prepare | `test_resume_skips_completed_units` |
| Calibrated confidence read as the probability of disease or its severity | Misleading UI | "Model confidence (not severity)", scope line, no diagnosis words; full wording in Phase 10 | vitest text assertions |
| TCGA barcode leaks through committed JSON or the model card | DATA-06 violation; the class is revealed by the TSS code | `assert_public_json`, card validation, D-35 check | Unit tests; `test_phase7_real_tcga.py` |

</risks>

<user_actions>
## User Actions & Approvals

1. **Blocking prerequisite: Phase 6 complete.** This means slides MD5-verified, `qc_final_v1.json` `complete`, `build_selection.py verify` exit 0, and the label CSV and YAML loading. Until then only the code tasks (07-01 tasks 1–2, 07-02 tasks 1–5, 07-03 tasks 1–6) can run.
2. **Approve the long runs.** Stop any use of Ollama and other GPU apps beforehand; the lease and unload handle the rest.
   - Pilot: ≈ 10–20 min (E).
   - Full extraction: ≈ 1–3 h (E; the pilot refines it).
   - Pilot G: 10 fits. V0 CV: 15 fits. Refit: 1 fit. Fit time is UNVERIFIED; pilot G projects it.
3. **Replacements:** if a slide-property failure occurs, approve the Phase 6 replacement loop (D-07; it downloads ≈ 1 GB per slide). This blocks the split freeze.
4. **Pre-registration:** review and commit `eval_protocol.yaml` v1 (D-11). *Default applied:* exactly the listed values. After pilot G, commit v2 (D-12). Both commits block the respective runs.
5. **Commit policy (Q-G spirit):**
   - commit `eval_protocol.yaml`, `tcga_nsclc_v0_cv.yaml` (including the split sha) and `experiments/benchmarks/tcga_resnet_pilot.json`;
   - keep `cv_split.json`, the prepare report, runs and checkpoints git-ignored.
6. **Registration:** approve registering `tcga_nsclc_v0_abmil_resnet50trunc_v1` into `data/models/checkpoints`. If the shortcut review triggers (mean CV AUC > 0.95), *default:* pause and report; register only with a written `--shortcut-review-note`.
7. **Manual app check** on the D-04 dev slide, with a screenshot. Never predict on test-institution slides before Phase 16.
8. **No new installs, downloads (other than replacements), licences or `.env` changes.** Resnet weights are installed and scipy is declared by Phase 5.

</user_actions>

<exit_checklist>
## Exit Checklist

- **BAS-01 (R):**
  - `experiments/benchmarks/tcga_resnet_pilot.json` is committed, passes `assert_public_json`, and has 10 dev slides with measured patches/slide, read_wait_share, patches/s, peak VRAM and RSS;
  - `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json` covers every cohort slide with status ok, a pinned `extraction_id` and lease info;
  - SUMMARY Key numbers are marked M (Phase 7);
  - `test_cohort_batch.py::*` and `test_prepare_features_batch.py::*` pass.
- **BAS-02 (I, S, R):**
  - I+S: `test_training_runner.py`, `test_eval_protocol.py`, `test_cv_analysis.py` and `test_run_cv.py` pass.
  - R:
    - `experiments/runs/tcga_nsclc_cv_split_v1/cv_split.json` exists, `--verify` exits 0, and its sha is pinned in the config;
    - `<pilotg_run>/pilot_g.json` exists, and `eval_protocol.yaml` v2 is committed with `check_amendment == []`;
    - `<cv_run>/cv/fold_{0..4}_rep_{0..2}/report.json`, `oof_predictions.jsonl` (n_dev × 3 rows) and `reproducibility.json` exist;
    - `run_manifest.json` has `test_access_count: 0` and `test_ids_absent: true`.
- **BAS-03 (L):**
  - `<cv_run>/cv/summary.json` has the corrected-CI headline, labelled "model-selection estimate";
  - `calibration/temperature.json` and `oof_reliability.json` hold the before and cross-fitted after values;
  - `bias/{site_probe,scanner_probe,confounder_baselines,strata}.json` exist;
  - the generated `REPORT.md` has n, CI method, TRAINED-ON-REAL, "test accessed 0 times" and the limitations;
  - `test_bias_checks.py::*` passes.
- **BAS-04 (L, R):**
  - `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/` contains checkpoint 1.1 with `calibration`, `training.cv` and `training.refit`, and `model_card.json` with `held_out_test.text == "Held-out test: not yet evaluated"`;
  - `test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` passes without skipping;
  - the screenshot is in the 07-03 SUMMARY;
  - `test_model_card.py`, the new `test_inference.py` / `test_analysis_api.py` / `test_refit_register.py` tests and the vitest cases pass.
- **Suites:**
  - wsi_ai, backend, experiments, vitest and Playwright are all green;
  - counts equal the Phase 6 exit counts (baseline 207 / 88 / 4 / 16 / 1 before Phase 4) plus ≥ 31 (wsi_ai), ≥ 3 (backend, 1 skip-guarded), ≥ 18 (experiments), 2 (vitest) and 0 (Playwright);
  - exact numbers go into AGENTS.md, and `test_api_process_does_not_import_torch` is green.
- **Docs:** `experiments/README.md`, `docs/TODO.md`, `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md`, `AGENTS.md`, `docs/phase7-report.md` (VI), `.planning/research/SUMMARY.md`, `.planning/REQUIREMENTS.md` traceability.
- **ADRs:** two, per D-36 (a) and (b), using the next free numbers and not ADR-25.

</exit_checklist>

<deferred>
## Deferred Ideas

| Item | Owner |
|---|---|
| V1–V5 ablation, `stats_compare.py`, paper-style column, patient-grouped sensitivity for V0/V4 (FUS-05), V4 refit/registration (reusing `run_cv_unit`, `run_refit`, `model_card.py`, `cv_split.json`, protocol v2), `class_logits`, the pipeline bump | Phase 9 |
| Repeatable `--encoder-id`, `extract_features_multi` on the pinned `extraction_id`s, `--require-existing-manifest`, `--split-file` | Phase 8 |
| `GET /api/models/{id}/card`, ModelCard component, Screening tab, VI class names, confidence bands, heatmap/top-k, attention sanity-check scripts | Phase 10 |
| Cooperative lease yielding in `prepare_features.py`, lanes and priorities | Phase 14 |
| Test unlock, test metrics, attention stability on the kept fold checkpoints, model-card test update | Phase 16 |
| fp16 cache format; stain/colour augmentation as a cached experiment (P5); a ≈300-patient cohort (V2-03); CPTAC external test (V2-02); patient-level unit (V2-10); pathology foundation encoders (V2-01) | v2 / optional |

</deferred>

---

*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Context gathered: 2026-09-28*
