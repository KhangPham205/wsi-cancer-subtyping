# Phase 7: Baseline MIL on real data (first real checkpoint) - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** BAS-01, BAS-02, BAS-03, BAS-04 · **Honesty target:**
- BAS-01: R.
- BAS-02: I+S (synthetic suite) plus R (the real pilot G and CV runs).
- BAS-03: L.
- BAS-04: L+R.

Every performance number is a CV **"model-selection estimate"**. The site-disjoint held-out test stays **LOCKED with 0 accesses** and is unlocked only in Phase 16.

**Depends on:**
- Phase 5: CV splitter, checkpoint 1.1 and factory, trainer scheduler, statistics (R-36), run manifest, test lock, GpuLease (R-26), `wsi_ai.runtime.paths` (R-25), `patient_key` (R-27).
- Phase 6:
  - the cohort on disk and QC-complete;
  - the label CSV with `site_id` / `fold` and `mag_class` / `compression`. `fold` is CV repeat 0 only; there are no `fold_r1`/`fold_r2` columns (06 D-25);
  - `slides_qc.csv` acquisition columns (06 D-43) and the task YAML (06 D-31);
  - the `qc_slides.py add-failure` feedback path (06 D-46);
  - `wsi_ai.privacy` (R-28), `public_dataset_summary` and the acknowledgement constants (06 D-32, R-39).
- Phase 4, through both: `mpp_tolerance`, the explicit candidate-cap error, the `data/*` ignore rule.
- Plan-level `depends_on` and waves are explicit in the Plan Breakdown (R-37).

**Revision 2026-09-29.** This revision applies the adversarial review (`07-REVIEW-ISSUES.json`) and SUMMARY R-25..R-40. Decision numbers D-01..D-36 are unchanged.
- Training run dirs never contain a copy of the split file; they record its path and sha256 (review blocker 1).
- Every path, including the GPU lock, resolves through `wsi_ai.runtime.paths` and never from the CWD. There is no `--jobs-dir` flag (review blocker 2, R-25).
- GPU order: lease → Ollama unload → headroom check → `resolve_device` (R-26).
- `--min-patches` defaults to 1.
- `train_mil.py` refuses test access by default.
- The registered V0 is the Phase 16 V0 member (R-29).
- `result.json` has no `calibrated` key; consumers call `model_confidence()` (R-30).
- Aligned with the neighbouring contexts:
  - the split and the pinned extractions live at `data/splits/tcga_nsclc_luad_lusc/{cv_split_v1.json(.sha256), cohort_extractions_v1.json(.sha256)}` (08 D-38, 09 D-02, Phase 16);
  - CV repeats 1–2 are generated with seeds 1338/1339 (06 D-25);
  - prepare failures go through `qc_slides.py add-failure` (06 D-46);
  - pilot G also writes `tcga_nsclc_shared_hparams.yaml` (09 D-02(c)).

**Reconciliation 2026-09-29** (cross-phase review XR-01/02/03/09/11/12; SUMMARY R-41..R-44 win). D-01..D-36
keep their numbers, and D-37 is new.
- The held-out lock and preflight are keyed by `test_set_sha256` = `cv_split_v1.json`
  `test.slide_ids_sha256`. `cv_split_sha256` is provenance only (D-03(f), R-41).
- The frozen split comes from exactly **one** Phase 5 call,
  `make_cv_split(full_dataset, SITE_CV_5X3)`, and is read and written only through Phase 5
  `write_cv_split` / `load_cv_split` / `cv_split_canonical_bytes`. Phase 7 has no serialiser of its own
  (D-13, R-41).
- `CVContext` subclasses Phase 5 `TrainingContext`, and its `model_config` ≡ `model_overrides`. CV units
  run through Phase 5 `run_training`. The duplicated logits, lr/timing-history and extraction-pin tasks
  and tests are dropped, because Phase 5 delivers them. The lease is held per invocation by the caller
  (D-15/D-16, R-41; 09 D-29).
- Committed pilot JSON uses role labels (`pilot_01`..`pilot_10`) and aggregates only.
  `assert_public_json` wraps Phase 6 `assert_committed_json_clean`, which is `forbid_internal_ids=True`
  plus the `PATIENT_KEY` check. Per-slide registries (the prepare reports, `cohort_extractions_v1.json`)
  stay git-ignored under `experiments/runs/**` / `data/splits/**` and use the registry profile. Committed
  JSON cites them by `artifact_ref` (logical name + sha256). Absolute paths go to stdout only (D-02, D-05,
  D-08, D-09; R-25, R-43).
- 07-03 owns `format_confidence_percent` and the shared case file (D-37, R-44).
- The D-05 exit-code table is the shared convention for Phases 5–9 and 16 (R-41).

<domain>
## Phase Boundary

**Delivers** the first genuinely trained, calibrated and registered checkpoint: **V0 = `resnet50_trunc_imagenet` + gated ABMIL**. This clears the v0.3 blocker in `docs/TODO.md:108-111` and `experiments/README.md:7-10`.

1. **BAS-01 — batch preparation.**
   - Phase 2 manifests and resnet feature caches for **every** cohort slide, dev and test. This is label-free, and Phase 16 needs the test features.
   - Runs under the GpuLease, with a failure code per slide.
   - A 10-slide dev pilot produces the committed `experiments/benchmarks/tcga_resnet_pilot.json`. It replaces the E rows in SUMMARY "Key numbers".
   - A stable prepare report and the derived `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` pin **one `extraction_id` per slide** for Phases 8, 9 and 16.
2. **BAS-02 — CV machinery.**
   - Phase 5's `run_training()` seam (consumed) plus Phase 7's importable `run_cv_unit()` over it. Phase 9's `run_ablation.py` calls it (09 D-29).
   - `freeze_cv_split.py` builds the frozen `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` from one `make_cv_split(full_dataset, SITE_CV_5X3)` call (R-41). Repeat 0 comes from the CSV `fold` column; repeats 1–2 are generated by the Phase 5 splitter (seeds 1338/1339). Inner early-stopping splits and the refit split come from the same call and are frozen too.
   - `run_cv.py` runs site-preserved 5 folds × 3 repeats, exports OOF logits and writes a `report.json` per unit.
   - Pilot G tries lr ∈ {1e-4, 5e-4} on V0, repeat index 0. Indices are 0-based, so this is R-11's "repeat 1". The outcome is recorded as `eval_protocol.yaml` **v2**, plus the derived `tcga_nsclc_shared_hparams.yaml`. Phase 9 consumes both unchanged.
3. **BAS-03 — V0 results.**
   - Corrected fold-level CIs and pooled-OOF bootstrap CIs.
   - Calibration before and after temperature scaling (T fitted on the pooled OOF logits).
   - Site probe, scanner probe, confounder-only baselines, and strata by scanner, magnification, compression and institution.
   - `REPORT.md` is generated from JSON, and everything is labelled "model-selection estimate".
4. **BAS-04 — refit, registration and app.**
   - V0 is refit on the whole development set, using the inner early-stopping split, as a checkpoint 1.1 with a `calibration` block.
   - `register_model.py` writes `model_card.json` (`model-card/1.0`) with "Held-out test: not yet evaluated". This registered V0 is the V0 member of the Phase 16 frozen test set (R-29).
   - `result.json` gains the optional `calibration` / `calibrated_class_probabilities` fields. Consumers read them only through `wsi_ai.inference.results.model_confidence()` (R-30), and display a confidence string only through `wsi_ai.inference.results.format_confidence_percent()` (R-44, D-37).
   - The AnalysisPanel shows a calibrated real prediction and a model-card line for a TCGA **development** slide.

**Not in this phase:**

| Item | Owner |
|---|---|
| CV splitter (`SITE_CV_5X3`, `make_cv_split`, `write_cv_split` / `load_cv_split` / `cv_split_canonical_bytes`), checkpoint 1.1 + `build_model`, multi-part bags and extraction pins, scheduler, prediction logits and lr/timing history, the `run_training` seam and `TrainingContext`, statistics library (R-36), run-manifest writer, test lock (`TestLock.from_cv_split_dict`), GpuLease + `gpu_session` + `lease_required`, `wsi_ai.runtime.paths` (R-25/R-42, incl. `splits_dir`, `resolve_run_dir`), `patient_key` (R-27). All are consumed only, never re-implemented (R-41) | Phase 5 |
| Cohort download, QC, reserve replacement tooling (`qc_slides.py add-failure`), barcode redaction (`public_display_name`), `wsi_ai.privacy` (R-28), `public_dataset_summary` and the acknowledgement constants (R-39) | Phase 6 |
| ConvNeXtV2/Swin specs, repeatable `--encoder-id`, `extract_features_multi`, `--extractions-in` / `--split-file` | Phase 8 |
| `dual_path_abmil`, the V1–V5 ablation and refits (V0 is **not** refit again, R-29), `stats_compare.py`, paper-style Welch/Cohen's d, patient-grouped sensitivity (FUS-05), the single `INFERENCE_PIPELINE_VERSION` bump, `class_contribution`, `class_logits` in `result.json`, V4 registration | Phase 9 |
| Screening tab, full ModelCard component, `GET /api/models/{id}/card`, heatmap and top-k, i18n, confidence bands, the TS `formatPercent` mirror of D-37 (asserted against the shared case file) | Phase 10 |
| Cooperative lease yielding at slide boundaries (priority ≥ 10), job lanes | Phase 14 |
| Test unlock, test metrics, attention checks, the model-card test update (only when `weights_sha256` matches, R-29) | Phase 16 |
| Any LLM or RAG work | Phases 11–15 |

</domain>

<decisions>
## Implementation Decisions

### A. Honesty, inputs, test lock
- **D-01:** **Honesty labels (R-23; EVALUATION §8 "Honest reporting" 1 and 3).**
  - `run_manifest.honesty_level` depends on the artifact kind:
    - `"REAL-VERIFIED"`: the prepare run, the freeze-split run and the pilot benchmark JSON. They are measured on real slides and involve no training.
    - `"TRAINED-ON-REAL"`: the pilot G, CV and refit runs, and the registered model card.
    - `"SYNTHETIC-TESTED"`: every synthetic run.
  - Every metric table carries:
    - the label `"model-selection estimate (site-preserved 5×3 CV on the development set)"`;
    - n patients and n slides;
    - the CI method and the resampling unit;
    - the test-access count.
  - Pilot G numbers are labelled `"lr-selection pilot (repeat 0) — not a performance estimate"`.
  - A synthetic `REPORT.md` starts with `SYNTHETIC FIXTURE — pipeline check only, not performance` and never contains "model-selection estimate" (tested).
- **D-02:** **Consumed interfaces, paths and preflight.** `prepare_features.py … --preflight` and `run_cv.py --config … --preflight` print a PASS/FAIL line per item and exit 0 or 2.
  - **Paths (R-25).** These rules apply to every Phase 7 CLI (`prepare_features`, `freeze_cv_split`, `run_cv`, `analyze_cv`, `refit_model`, `register_model`):
    - Data locations come from `wsi_ai.runtime.paths`: `repo_root()`, `data_root()` / `raw_data_dir()` (what older text called `data_dir()`, R-42), `processed_dir()`, `models_dir()`, `jobs_dir()`, `gpu_lock_path()`, `eval_locks_dir()`, `splits_dir()`, `experiments_runs_dir()` and `resolve_run_dir()` (05 D-01). That means the `WSI_*` variables, or else the repo root. They **never** come from the CWD.
    - `WSI_*` values must be absolute; a relative value is refused with `PathConfigError` (exit 2) (05 D-01, R-42). A relative path *argument* is resolved against `repo_root()`. Absolute arguments are used as given; the existing tests pass absolute tmp paths.
    - The GPU lock is always `gpu_lock_path()`: `$WSI_JOBS_DIR/gpu.lock`, or else `<repo>/data/jobs/gpu.lock`. There is **no `--jobs-dir` flag** and no lock path in any YAML.
    - Run dirs must resolve inside `experiments_runs_dir()`, and so must the `--resume`, `--run`, `--cv-run`, `--refit-run` and `--run-dir` arguments. Anything else exits 2.
    - **Only the stdout summary JSON** prints the absolute resolved paths (Phase 5 `resolved_paths_summary`). Every file written to disk (reports, manifests, registries, committed JSON) holds repo-relative paths (`relative_to_repo`) or none (05 D-02, R-25; `PATH_LIKE` rejects absolute paths in registries, R-43).
    - Preflight prints `gpu_lock_path()` and asserts that it equals `<repo>/data/jobs/gpu.lock` unless `WSI_JOBS_DIR` is set. It shows the current holder via `GpuLease.read_holder(gpu_lock_path())`, which never probes the flock (14-CONTEXT). `run_cv.py --preflight` also prints the held-out lock line `test_lock: <lock_file_rel> key=test_set_sha256 access_count=0` (D-03(f)).
    - Phase 7 adds **nothing** to `paths.py` (created only by 05-04, R-42). `splits_dir()` (the `data/splits` resolver) and `resolve_run_dir()` come from 05 D-01, and any further need goes to the Phase 5 owner. CLIs never derive paths on their own.
  - **Phase 4:** `PatchExtractionConfig.mpp_tolerance` and the candidate-cap exception.
  - **Phase 5** (names verified against 05-CONTEXT, which is authoritative, R-41):
    - `wsi_ai.tasks.splits.{CVConfig, SITE_CV_5X3, PATIENT_SENSITIVITY_CV_5X3, make_cv_split, site_preserved_kfold, test_set_sha256, write_cv_split, load_cv_split, cv_split_canonical_bytes}` (05 D-10..D-16). `CVConfig` fields are `fold_columns` and `inner_val_fraction`; there is no `strategy`, `fold_column` or `inner_fraction`. Also `GroupingStrategy.SITE`, and first-class `site_id` / `fold` on the labeled samples (CV-02);
    - `wsi_ai.tasks.labels.patient_key(task_id, patient_id)` and `PATIENT_KEY_PATTERN` (R-27);
    - `TaskConfig.to_dict()` emitting `extra`, and `public_task_dict` (05 D-09);
    - `CheckpointContract` 1.1 (`encoders[]`, `calibration`, `training.cv`) and `wsi_ai.models.build_model`;
    - multi-selector `resolve_bags(..., extraction_ids=)` (05 D-21);
    - `TrainingConfig(lr_scheduler, selection_metric="val_loss", grad_accum_bags)` and `experiments/configs/train_paper_defaults.yaml`; prediction `logits` and history `lr` / `epoch_seconds` / `load_seconds` (05 D-28);
    - `wsi_ai.training.runner.{TrainingContext, TrainingRunOutput, run_training, evaluate_ids}` (05 D-30);
    - `wsi_ai.evaluation`:
      - metrics: balanced accuracy, AP, Brier, NLL;
      - calibration: ECE, reliability bins, `fit_temperature`;
      - uncertainty: patient-cluster stratified bootstrap, Wilson;
      - `stats`: `corrected_cv_mean_ci`, `cluster_bootstrap` with a generic cluster key, and `monte_carlo_p_value` with the +1 correction (R-36; 05 D-34);
      - the run-manifest writer, and the test lock with its access count (`TestLock`, `TestLock.from_cv_split_dict`, `TestAccessRefused`; 05 D-39);
    - the `experiments/configs/eval_protocol.yaml` template and `CVConfig.from_protocol_cv` (05 D-36/D-37);
    - `wsi_ai.runtime.gpu_lease.{GpuLease, GpuBusyError, read_holder, unload_ollama_models, check_cuda_headroom, lease_required}` and `wsi_ai.runtime.gpu_session.{gpu_session, add_gpu_lease_arguments, GPU_BUSY_EXIT_CODE}` (R-26; 05 D-41/D-44);
    - `wsi_ai.runtime.paths` (R-25, R-42).
  - **Phase 6:**
    - `experiments/configs/tcga_nsclc_luad_lusc.yaml` (06 D-31): `dataset.{cohort_id, label_csv_sha256, site_column: site_id, fold_column: fold, test_split: site_disjoint, n_folds}` and `class_display_names`;
    - `data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv` (06 D-28): `slide_id, slide_ref, patient_id, class_label, split, fold, site_id, …`, then `mag_class, compression, annotation_flags`;
    - `data/raw/tcga_nsclc/qc/slides_qc.csv` (06 D-43; the locked contract for `load_acquisition_metadata` and `select_pilot`): `patient_id, slide_id, split, site_id, mpp_x, mag_class, scanner_id, scan_year, compression, est_tissue_patches, qc_status`;
    - `data/raw/tcga_nsclc/qc/qc_final_v1.json`;
    - `qc_slides.py add-failure` and `tcga_nsclc.PREPARE_FAILURE_REASONS` (06 D-46);
    - `wsi_ai.privacy` (R-28/R-43, 06 D-56), used in three profiles:
      - committed measurement JSON: `assert_committed_json_clean(obj)` = `scan_public_payload(obj, forbid_internal_ids=True)`, plus the `PATIENT_KEY`, `experiments/runs/` and `artifact_ref` checks. Committed JSON cites git-ignored files only via `artifact_ref(name, sha256)`;
      - git-ignored registries and run files (`data/splits/**`, `experiments/runs/**`): `assert_public_payload_clean(obj)` (registry profile, `forbid_internal_ids=False`), which still rejects barcodes, UUIDs, file names and paths;
      - public payloads (model card, API): `scan_public_payload(obj, url_fields=…, forbid_internal_ids=True)`.
      - Phase 7 never passes its own flags or patterns beyond these three calls. The patterns are `PATH_LIKE`, `TCGA_BARCODE`, `GDC_UUID` and `INTERNAL_ID`;
    - `tcga_nsclc.public_dataset_summary(task)` (06 D-32), `TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION` (R-39);
    - `qc_final_v1.json.status == "complete"`, and `build_selection.py verify` exits 0.
- **D-03:** **Test policy = LOCKED (R-10).**
  - (a) Every Phase 7 config carries `test_policy: locked`.
  - (b) The runners filter to `split != "test"` **before** `resolve_bags`; test caches are never opened.
  - (c) `run_cv_unit` and `run_refit` raise Phase 5's `TestAccessRefused` (`reason_code="test_id_in_training_sets"`) **before** calling Phase 5 `run_training`, if any train, val or eval id is in `ctx.test_ids` while `ctx.test_policy == "locked"`. Phase 5's seam itself knows nothing of test ids (05 D-30), so the guard lives in the Phase 7 wrappers.
  - (d) **Legacy `experiments/train_mil.py` denies test access by default.**
    - The guard runs right after the dataset loads, before the run dir is created (`:98-101`) and before any bag is resolved (`:136-139`).
    - It triggers when the labeled dataset has any `split == "test"` row, or when the task YAML declares a cohort (`extra.dataset.cohort_id` or `extra.dataset.test_split`). `train_mil.py` then exits 4, with a message pointing to `run_cv.py`.
    - The only exception is a config with `test_policy: evaluate` **and** `--new-test-access --reason TEXT`, where the Phase 5 test lock grants and records the access. Phase 7 never uses this exception.
    - `test_policy: locked` with test rows also exits 4.
    - The synthetic fixture has no split column and no `cohort_id`, so `test_experiment_scripts.py:88-117` stays green.
    - This matters because `train_mil.py:136-139,175-182` would otherwise resolve and evaluate `test` without the Phase 5 lock ever seeing it.
  - (e) **Run-dir scan**, at the end of every *training* run (pilot G, CV, refit):
    - No test `slide_id` and no test `patient_key` string may appear in any file under the run dir.
    - No `TCGA_BARCODE` or `GDC_UUID` match may appear either (R-27/R-28 patterns, via the registry profile `assert_public_payload_clean` over every JSON/JSONL/YAML/MD file, R-43).
    - On success the run writes `run_manifest.test_ids_absent: true`; otherwise it exits 4.
    - `cv_split_v1.json` and `cohort_extractions_v1.json` are **never copied** into a run dir. `run_manifest.inputs` records their repo-relative path and sha256 (D-17).
    - The prepare and freeze-split run dirs are label-free and legitimately list test slides. They are exempt from the test-id part of the scan, but not from the barcode/UUID part.
  - (f) `test_access_count` is read from the Phase 5 lock (EVALUATION §3.3; 05 D-39, R-41) at `<eval_locks_dir()>/<task_id>/<test_set_sha256>.json`.
    - `test_set_sha256` is `cv_split_v1.json` `test.slide_ids_sha256`, the same key as 16 D-06 `test_slide_ids_sha256`. It is obtained only through `TestLock.from_cv_split_dict(<the cv_split_v1.json mapping, after load_cv_split has verified it>)` or `python -m wsi_ai.evaluation.test_lock status --cv-split <path>`.
    - `cv_split_sha256` is **provenance only**: it is recorded in `run_manifest.inputs`, `training.cv` and the v2 amendment, never in a lock path.
    - Re-freezing with other dev folds or another serialisation therefore leaves the lock path and count unchanged.
    - The count must be 0, and it is printed in every report and in `--preflight`. If `--preflight` finds a lock file named `<cv_split_sha256>.json` under `<eval_locks_dir()>/<task_id>/` (a legacy key), it fails with exit 3.
- **D-04:** **App-verification slide.**
  - It is the first dev slide (`partition == "dev"` in `cohort_extractions_v1.json`) by sorted `slide_id` that has its pinned manifest and cache.
  - It is in-sample for the refit, so the prediction is **not** evidence, and the UI shows no ground truth.
  - The rule "no predictions on test-institution slides until Phase 16" goes into `experiments/README.md` and `docs/DEV_GUIDE.md`. Phase 16 preflight checks it.

### B. Batch preparation and pilot (BAS-01)
- **D-05:** **`experiments/prepare_features.py` extensions.** Existing flags keep their meaning, and `--encoder-id` stays single (making it repeatable is Phase 8 D-38).
  - Path flags:
    - `--data-dir`, `--processed-dir` and `--weights-dir` stop being required (`:87-89`). Their defaults come from `wsi_ai.runtime.paths` (R-25).
    - Relative values resolve against `repo_root()`. Existing absolute-path callers are unchanged.
  - New flags:
    - `--mpp-tolerance FLOAT`, default 0.05, passed to `PatchExtractionConfig`. Add it only if Phase 4 did not.
    - `--partition {all,dev,test}`, default `all`; dev = `split ∈ {train, val}`.
    - `--slide-ids FILE`, `--limit N`, `--pilot N` (D-08; implies `dev`).
    - `--min-patches N`, **default 1**. This keeps today's behaviour, where only 0 patches fails (`:142-143`); the existing test's slides have ≤ 16 patches (`test_experiment_scripts.py:169`). The real commands (D-08, D-10) and `--preflight` pass `--min-patches 50` explicitly, matching Phase 6 `X_QC_TISSUE`.
    - `--gpu-lease {auto,on,off}` (default `auto`), `--lease-wait-s 1800`, `--ollama-host` (default `$WSI_OLLAMA_HOST`, else `http://127.0.0.1:11434`) and `--min-free-vram-gib` are **already added by Phase 5** (05 D-46, `add_gpu_lease_arguments`). Phase 7 keeps their meaning and adds no second definition. The decision rule is in D-06. `off` is allowed only together with `--device cpu`; otherwise the CLI exits 2 (R-26). There is no `--jobs-dir`.
    - `--allow-cpu`: without it, `--device auto` resolving to CPU exits 2. The check runs after the D-06 lease steps and replaces the NOTE at `:128-129`. An explicit `--device cpu` still works, as the existing test at `:164` needs.
    - `--extractions-out PATH` (D-09), `--benchmark-out PATH`, `--preflight`.
  - Report JSON (`schema: "prepare-report/1.0"`):
    - Rows are keyed by `slide_id`. The `slide_ref` at `:136` is dropped, and stdout prints the slide_id.
    - Rows add `partition, patient_key, extraction_id, feature_id, patch_count, grid_candidates, manifest_seconds, extract_seconds, patches_per_second, read_wait_share, peak_gpu_memory_allocated_bytes, process_peak_rss_bytes, from_cache, error_code, error`.
    - The existing row keys `manifest_reused` and `feature_cache_hit` are **kept**, because `test_experiment_scripts.py:173` reads them. `from_cache = manifest_reused and feature_cache_hit`.
    - `error` is the exception class plus a message redacted by `cohort_batch.redact_error(exc, slide_ref)`. It replaces the slide path, the file name, and `TCGA_BARCODE` / `GDC_UUID` / `PATH_LIKE` matches with placeholders (R-27/R-28), because OpenSlide messages contain paths and barcoded file names.
    - Runtime values come from the cache manifest runtime at `extractor.py:191-211`; `read_wait_share = main_process_wait_for_data_seconds / runtime_seconds` (`:202,204`).
    - The top level adds `label_csv_sha256, cohort_id, patch_config` (including `mpp_tolerance` and `min_patches`), `tissue_config_key`, `paths{data, processed, weights, lock}` (**repo-relative**, via `relative_to_repo`), `lease{required, acquired, lock_file_rel, wait_s, hold_s}` and `ollama_unload`. The absolute `paths{}` block is printed on **stdout only** (`resolved_paths_summary`), never written to the report (R-25/R-43).
    - In a `--pilot` run, rows also carry `pilot_role ∈ {pilot_01..pilot_10}`. This makes the report the git-ignored map from role to `slide_id` / `patient_key` (D-08).
    - The writer checks the report with `privacy.assert_public_payload_clean` (registry profile) before writing.
  - **Exit codes.** Every Phase 7 CLI uses one table, and no number is reused with another meaning. **This table is the shared convention for every CLI in Phases 5–9 and 16 (R-41, XR-12; 05 D-31).**
    - Codes 1, 7 and 8 are Phase 7 CLI-specific.
    - 5 always pairs with stderr `{"error": "gpu_busy", "reason", "message"}`, and 6 with `{"error": "missing_features", "n_missing", "message"}`.
    - Neither ever falls back to CPU.
    - Phase 16's former `75` and `5 = missing features` are retired.

    | Code | Meaning |
    |---|---|
    | 0 | ok |
    | 1 | ≥ 1 slide failed (prepare only; existing `:173`) |
    | 2 | usage, config, protocol or preflight |
    | 3 | integrity: split/sha mismatch, leakage, amendment check, refusal to overwrite |
    | 4 | test access refused, or a test id leaked |
    | 5 | `gpu_busy`, in GPU-using CLIs only |
    | 6 | missing or misaligned features (including an extraction-pin mismatch) |
    | 7 | model card invalid or registration inputs missing (register only) |
    | 8 | shortcut review required (register only) |
- **D-06:** **Lease (R-02, R-26).**
  - The lease decision is made before anything touches CUDA, by `lease_required(device, mode, cuda_available=torch.cuda.is_available())`. `torch.cuda.is_available()` creates no context.
    - `on`: always true.
    - `auto`: true iff the device string is `cuda`/`cuda:N`, or it is `auto` and CUDA is available.
    - `off` with any device other than `cpu`: exit 2.
    - The helper is Phase 5's `wsi_ai.runtime.gpu_lease.lease_required` (05 D-41). Phase 7 does not modify `gpu_lease.py`.
  - Order when the lease is required:
    1. `GpuLease(gpu_lock_path(), holder_kind="cli", holder_id=f"prepare_features:{pid}", purpose="batch_features").acquire(timeout_s=lease_wait_s)`;
    2. `unload_ollama_models(host)`;
    3. `check_cuda_headroom(2 GiB)` (VISION §7.3);
    4. **only then** `resolve_device(args.device)` (`:127`) and the `--allow-cpu` check. `resolve_device` calls `torch.cuda.get_device_properties` (`runtime/device.py:70-71`), which initialises CUDA;
    5. `load_encoder` (`:130`).
  - Without a lease (CPU only), `resolve_device` runs directly.
  - The lease is held for the whole run, because the encoder stays resident.
  - A failure in acquire, unload or headroom exits 5 `gpu_busy` with the reason. There is never a CPU fallback.
  - After each slide, the loop calls `lease.update_holder(progress={"done": i, "total": n})`. Keep the per-slide loop shape (`:134-154`): this is where Phase 14 D-15 inserts `maybe_yield`.
  - The steps above are exactly Phase 5's `gpu_session` (05 D-44), already wired into `prepare_features.py` by 05 D-46. Phase 7 keeps that session and adds only the `--allow-cpu` check after it.
  - The same decision and order apply to `run_cv.py` (**once per invocation**, D-16/D-17) and `refit_model.py` (D-28), each through `gpu_session(..., holder_kind="cli", purpose="cv_training" | "refit")`.
  - `freeze_cv_split.py`, `analyze_cv.py` and `register_model.py` are CPU-only. They never initialise CUDA and take no lease.
- **D-07:** **Failure codes.**
  - **Dataset load.** Load with `load_labeled_dataset(..., data_dir=None, require_files=False)`. With `data_dir` set, `labels.py:164-172` rejects the **whole** dataset on a single missing file or slide_id/slide_ref mismatch, so a per-slide code could never be reached.
  - **Per-slide pre-checks:** the file exists → otherwise `slide_missing`; `compute_slide_id(slide_ref) == slide_id` → otherwise `slide_id_mismatch`; then the MPP checks.
  - The torch-free `wsi_ai.datasets.cohort_batch.classify_failure(exc) -> str` maps exceptions by type or class name, never by message.
  - Codes:
    - `slide_missing`, `slide_unreadable` (OpenSlide error), `slide_id_mismatch`;
    - `no_mpp`, `mpp_out_of_tolerance` (pre-check `target_mpp / slide_mpp < 1 − tol`);
    - `candidate_cap_reached` (the Phase 4 error type), `too_few_patches` (< `--min-patches`);
    - `cuda_out_of_memory` (`ExtractionOOMError` / `OutOfMemoryError`);
    - `feature_cache_error`, `manifest_error`, `internal_error`.
  - **Routing (06 D-46..D-48).**
    - *Replaceable* codes are exactly the keys of `tcga_nsclc.PREPARE_FAILURE_REASONS`: `slide_unreadable → X_QC_OPEN`, `no_mpp → X_QC_NO_MPP`, `mpp_out_of_tolerance → X_QC_MPP_RANGE`, `candidate_cap_reached → X_QC_GRID_CAP`, `too_few_patches → X_QC_TISSUE`. `cohort_batch.REPLACEABLE_CODES` equals that key set, which is tested.
    - Each replaceable failure is fed back with `qc_slides.py add-failure --slide-id <id> --prepare-code <code> --source prepare --detail "phase7_prepare:<code>"`. `manual_review.csv` is never edited.
    - The loop continues per 06 D-48:
      1. `qc_slides.py run`;
      2. `build_selection.py draw --qc-failures qc/qc_failures.csv`;
      3. `download.py fetch`;
      4. `qc_slides.py run --only-new`;
      5. `qc_slides.py finalize`;
      6. `build_selection.py verify`.
    - The replacement inherits `split` and `fold` (06 D-47).
    - `slide_missing` is re-fetched with `download.py fetch` and `verify` (MD5). It is never replaced.
    - *Engineering* codes (`slide_id_mismatch`, `cuda_out_of_memory`, `feature_cache_error`, `manifest_error`, `internal_error`) are fixed and rerun, never replaced; Phase 6 refuses them with `E_NOT_REPLACEABLE`.
  - A replacement changes the label CSV, so `label_csv_sha256` and `cohort_id` change too. The full prepare run is therefore repeated (cache hits skip finished slides), so that the final report and `cohort_extractions_v1.json` carry the final dataset sha. All of this must finish before D-13.
  - Transient codes are rerun. TRAINED-ON-REAL runs reject `missing_features: skip` (exit 2).
- **D-08:** **Pilot.**
  - `cohort_batch.select_pilot(qc_rows, *, task_id, n=10, seed=1337) -> list[slide_id]` reads the dev rows (`split ∈ {train, val}`, `qc_status == pass`) of `slides_qc.csv`. That file is the locked contract for it (06 D-43).
    - Per class it takes 5 slides: first ≤ 1 with `mag_class=="20x"` and ≤ 1 with `compression=="J2K"` (when present), in `random.Random(f"1337|pilot|{class}")` order over sorted slide_ids.
    - It fills the rest with ≤ 1 slide per `site_id` while possible.
  - Run settings: `--pilot 10 --min-patches 50 --num-workers 2 --batch-size 32 --precision auto --report experiments/runs/tcga_nsclc_prepare_resnet_pilot_v1/prepare_report.json --benchmark-out experiments/benchmarks/tcga_resnet_pilot.json`.
  - Worker trial: if the median `read_wait_share` is > 0.10 (VISION §7.2), rerun the 2 slowest slides with `--num-workers 4` into `<repo>/data/cache/pilot_workers_trial`. This path resolves through `repo_root()`, never under `src/`. Delete it afterwards. Adopt 4 workers iff median patches/s improves by ≥ 15 % and peak RSS stays < 3 GiB.
  - Output `experiments/benchmarks/tcga_resnet_pilot.json` (schema `bench-tcga-prepare/1.0`, committed) contains:
    - `honesty_level: "REAL-VERIFIED"`, host and GPU snapshot, software, patch config;
    - per-slide rows keyed by **role labels only** (R-43, XR-09): `role ∈ {"pilot_01", …, "pilot_10"}`, assigned in `select_pilot` order. Rows hold `role, patch_count, grid_candidates, manifest_seconds, extract_seconds, patches_per_second, read_wait_share, peak_gpu_memory_allocated_bytes, process_peak_rss_bytes, from_cache, error_code, mpp, mag_class, compression`;
    - the committed file has **no `error` text**, no `patient_key`, no `slide_id` / `extraction_id` / `feature_id` / `job_id`, no barcode, UUID, file name, and no `data/…` or `experiments/runs/…` path;
    - `sources: [artifact_ref("tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", <sha256>)]` (Phase 6 `artifact_ref`). It cites the pilot run's git-ignored prepare report (`experiments/runs/tcga_nsclc_prepare_resnet_pilot_v1/prepare_report.json`), which holds the role → `slide_id` / `patient_key` map (`pilot_role` column, D-05). The citation is by **logical name + sha256, never by path**;
    - `aggregate{patches_per_slide{mean,median,p90,max}, patches_per_second{median,min}, read_wait_share{median,max}, peak_vram_bytes_max, peak_rss_bytes_max, projected_cohort_hours}`, where the projection uses `est_tissue_patches` from `slides_qc.csv`;
    - `num_workers_trial|null`, `adopted_num_workers`, `replaces_estimates[]`.
    - The key tree equals Phase 6's shape fixture `PHASE7_PILOT` (`src/ai/tests/fixtures/committed_artifact_shapes.py`).
  - `cohort_batch.assert_public_json(obj)` is a thin wrapper over Phase 6 `wsi_ai.privacy.assert_committed_json_clean(obj)` (R-28/R-43), with **no flags or patterns of its own**. `PATIENT_KEY`, `INTERNAL_ID`, `artifact_ref` shape and paths are all Phase 6's checks.
  - Git-ignored registries (the prepare report, `cohort_extractions_v1.json`) are checked with `privacy.assert_public_payload_clean` (registry profile).
  - `model_card.validate_model_card` uses `scan_public_payload(card, url_fields=…, forbid_internal_ids=True)` (D-30). The leak patterns are implemented once, and there is no bare "no `/`" rule.
- **D-09:** **Stable prepare artifacts.**
  - The full run writes `experiments/runs/tcga_nsclc_prepare_resnet_v1/{prepare_report.json, run_manifest.json}` under a fixed name (REAL-VERIFIED).
  - **Pinned extractions.** `--extractions-out` writes `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` plus `.sha256` (schema `cohort-extractions/1.0`), through `cohort_batch.write_cohort_extractions(report, out)`.
    - Fields: `{schema, task_id, cohort_id, dataset_sha256, label_csv_sha256, encoder_id, patch_config, tissue_config_key, prepare_report_sha256, slides: [{slide_id, partition, extraction_id, patch_count, feature_id}]}`.
    - It is sorted by `slide_id` and written as canonical JSON, with no timestamps, paths, labels or barcodes. It is git-ignored and carries internal ids, so it is checked with the registry profile `privacy.assert_public_payload_clean` (R-43). Committed JSON refers to it only as `artifact_ref("cohort_extractions_v1", sha256)`.
    - It is written only when every slide is ok; otherwise exit 1 and no file.
    - Different existing content → exit 3. Identical content → no-op.
  - `cohort_extractions_v1.json` is the **pinned extraction** for every later phase: 08 D-38 `--extractions-in`, 09 D-02(e), and Phase 16's extraction match.
  - Rerunning the identical command is idempotent: manifests are reused (`:73-75`) and caches hit.
- **D-10:** **Fixed patch definition** (identical for Phases 8–9):
  - target_mpp 0.5 × 0.5, 256 × 256 px, `mpp_tolerance` 0.05, `min_tissue_fraction` 0.1, `max_patches` 100 000;
  - `--min-patches 50`. This is an acceptance threshold, not part of the `extraction_id`;
  - `TissueDetectionConfig()` defaults (`:124`), batch 32, precision auto, `num_workers` from D-08.

  Command, runnable from any directory. Path defaults come from `wsi_ai.runtime.paths`, relative arguments are resolved against the repo root, and the lock is `gpu_lock_path()`:
  ```
  cd "$REPO" && src/backend/.venv/bin/python experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-patches 50 --partition all --device cuda --num-workers <2|4> --report experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json --extractions-out data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json
  ```

### C. Pre-registration and frozen split
- **D-11:** **`experiments/configs/eval_protocol.yaml` v1**, frozen by the user **before pilot G**.
  - Phase 5's template supplies the key names; the values are fixed here.
  - This file covers everything Phase 9 needs (09 D-20..D-26), so Phase 9's freeze step becomes a confirmation.
  - Repeat indices are **0-based** everywhere (`repeat: 0`, `rep_0..rep_2`, `r0f0`). R-11 / EVALUATION §3.2.4 / §3.10 "repeat 1" means index 0.
  ```yaml
  protocol_version: 1
  status: frozen
  task_id: tcga_nsclc_luad_lusc
  cohort_id: <task YAML dataset.cohort_id>
  label_csv_sha256: <task YAML dataset.label_csv_sha256>
  primary_metric: cv_roc_auc
  co_reported: [balanced_accuracy, accuracy, macro_f1, brier]
  cv: {grouping: site, n_folds: 5, n_repeats: 3, repeat_index_base: 0, test_strategy: predefined,
       fold_columns: [fold, null, null],     # repeat 0 = CSV fold column; repeats 1-2 = seeded (1338/1339)
       seed: 1337, fold_class_balance_tolerance: 2, fold_size_tolerance: 0.25,
       inner_split: {grouping: patient, stratified: true, fraction: 0.15, seed_rule: "1337+100*r+k"},
       unit_seed_rule: "1337+100*r+k", refit: {inner_val_fraction: 0.15, seed: 1337},
       sensitivity: {grouping: patient, test_strategy: predefined, fold_columns: null, variants: [V0, V4]}}
       # CVConfig.from_protocol_cv(cv) == SITE_CV_5X3; with sensitivity=True == PATIENT_SENSITIVITY_CV_5X3 (05 D-10, R-41)
  training_defaults: train_paper_defaults.yaml
  training_defaults_sha256: <sha256 of train_paper_defaults.yaml bytes>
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
  test: {policy: locked_until_phase16, unlock_phase: 16, lock_key: test_set_sha256}
  shortcut_review_trigger: {cv_roc_auc_mean_gt: 0.95}
  amendments: []
  ```
  - The `cv` block uses the Phase 5 template key names (05 D-37). It must map onto `SITE_CV_5X3` field for field, and `cv.sensitivity` onto `PATIENT_SENSITIVITY_CV_5X3`. `run_cv.py --check-protocol` and `freeze_cv_split.py` assert this through `CVConfig.from_protocol_cv` and exit 2 (protocol error) on drift. The old `repeat_sources` list is dropped, because it restated `fold_columns` and the seed rule a second time.
  - `training_defaults_sha256` pins `train_paper_defaults.yaml`. A later edit to that file without an amendment makes every run exit 3.
  - The split sha **cannot** be in v1: the split is frozen after v1 and records v1's sha. It is carried by the v2 amendment record instead (D-12).
  - For Phase 9: 09 D-02(a)'s `holm_family` and `temperature_rule` refer to `multiplicity.family` and `calibration` here. The Phase 5 template names win, and Phase 9 reads these keys.
  - The torch-free `wsi_ai.evaluation.protocol` (extend Phase 5's loader if one exists) provides:
    - `load_protocol(path) -> dict` (validates required keys and `status: frozen`);
    - `protocol_file_sha256(path)` (the sha of the file bytes, as Phase 5 run manifests use);
    - `check_amendment(v1, v2) -> list[str]`;
    - `record_pilot_g(path, pilot_run_dir, *, shared_hparams_out)`.
  - `run_cv.py --check-protocol` prints the validation result, the protocol sha and the `training_defaults` sha check.
- **D-12:** **Amendment v2** (records the pilot outcome under the pre-registered rule).
  - `run_cv.py --record-pilot-g <pilot_run_dir>` rewrites the file as:
    - v1 + `protocol_version: 2`;
    - filled `shared_hparams{learning_rate, pilot_run_id, pilot_summary_sha256}`;
    - `amendments: [{from_version: 1, from_sha256, changed_keys: [shared_hparams], reason: "record pilot-G outcome under the pre-registered lr_selection rule", pilot_run_id, cv_split_sha256, test_set_sha256, recorded_at}]`. `cv_split_sha256` is provenance; `test_set_sha256` is the lock key (R-41).
  - It writes with `yaml.safe_dump(sort_keys=False)` behind a fixed header comment.
  - It also writes the derived `experiments/configs/tcga_nsclc_shared_hparams.yaml` (`schema: shared-hparams/1.0`, `learning_rate`, `selected_by: pilot_g`, `pilot_run_id`, `pilot_summary_sha256`, `eval_protocol_sha256` of v2). 09 D-02(c) reads this file.
    - Its `learning_rate` must equal v2's `shared_hparams.learning_rate`.
    - `run_cv`, `refit_model` and Phase 9 preflight assert this; a mismatch exits 3.
  - `check_amendment(<pilot_run>/eval_protocol.yaml byte copy, v2)` must return `[]`: only `protocol_version`, `shared_hparams` and `amendments` may differ.
  - The user commits v2 and the shared-hparams file together.
  - Guards (all synthetic runs skip the git checks):
    - `--pilot-g` requires:
      - v1 with `learning_rate: null`;
      - a matching `training_defaults_sha256`;
      - `tcga_nsclc_v0_cv.yaml` with the split sha pinned;
      - both files **committed and git-clean**: `git ls-files --error-unmatch <file>` succeeds and `git status --porcelain <file>` is empty.
    - CV and refit require:
      - v2 and a passing amendment check;
      - a matching `training_defaults_sha256`;
      - the shared-hparams file consistent with v2;
      - the protocol, the shared-hparams file and the v0 config committed and git-clean.
    - Failures exit 2; sha or amendment mismatches exit 3.
  - Any later change needs `protocol_version: 3` and a DECISIONS entry. Phase 9 pins the v2 sha.
- **D-13:** **Frozen split.**
  - CLI (thin): `experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --protocol experiments/configs/eval_protocol.yaml --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json --out data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`.
    - It writes `cv_split_v1.json` and `cv_split_v1.json.sha256`.
    - `created_at` and the provenance go into `experiments/runs/tcga_nsclc_cv_split_v1/run_manifest.json` (REAL-VERIFIED), **not** into the split file.
    - It refuses to overwrite (exit 3).
    - `--verify` rebuilds the split with the same single call, then byte-compares Phase 5 `cv_split_canonical_bytes(split, dataset, extra=…)` with the file (exit 0 or 3). The bytes are Phase 5's D-16 canonical form (`indent=2, sort_keys=True, ensure_ascii=True` + `"\n"`, no timestamps). Phase 7 has **no serialiser of its own** and never calls `json.dumps` on a split (R-41, XR-02).
  - **Construction (one implementation, one call).** A torch-free `src/ai/wsi_ai/tasks/cv_freeze.py` provides `build_frozen_split(full_dataset, protocol, extractions, *, sensitivity: bool = False) -> tuple[CrossValidationSplit, dict]` (split + extra) and `verify_frozen_split(path, full_dataset, protocol, extractions, *, sensitivity=False)`.
    - `sensitivity=True` is the hook Phase 9 D-39/D-43 uses for `cv_split_patient_v1.json`. It swaps the config for `PATIENT_SENSITIVITY_CV_5X3` (via `CVConfig.from_protocol_cv(protocol["cv"], sensitivity=True)`) and changes nothing else.
    - Phase 7 itself builds only the primary split. It makes **exactly one** Phase 5 call:
    ```python
    split = make_cv_split(full_dataset, SITE_CV_5X3)
    # ≡ CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15,
    #            seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25)   (R-41)
    ```
    - `full_dataset` is the whole labeled dataset, including the `split == "test"` rows. `test_strategy="predefined"` takes the test set from them, and `split.test_set_sha256` becomes the held-out identity (D-03(f)).
    - The config is `CVConfig.from_protocol_cv(protocol["cv"])`. For any non-synthetic task (TRAINED-ON-REAL path) it must equal `SITE_CV_5X3` (exit 2 on drift). Synthetic fixtures (SYNTHETIC-TESTED) may use a reduced `dataclasses.replace(SITE_CV_5X3, n_folds=3, n_repeats=2, fold_columns=("fold", None))` for speed. The exact R-41 5×3 shape is proven separately by `test_cv_freeze.py` on a 5-fold fixture.
    - From that one call come:
      - repeat 0, read from Phase 6's `fold` column (`fold_source: "column:fold"`, CV-03);
      - repeats 1–2, seeded 1338/1339 (06 D-25);
      - the inner splits (stratified, patient-grouped, 15 % of each outer-train, seed `1337+100r+k`);
      - the refit split (`split.refit`: 15 % of all dev patients, seed 1337).
    - Phase 7 never calls `make_cv_split` per repeat and builds no inner or refit split itself.
    - Phase 7 adds only extraction pinning and the provenance extras, written through Phase 5 `write_cv_split(path, split, full_dataset, extra=…)`.
    - If Phase 5's generated site-grouped folds cannot meet the balance tolerances, `make_cv_split` raises `CVSplitError` and the run exits 3. The fix goes into Phase 5's splitter, never into a Phase 7 re-implementation.
  - Content: Phase 5's `cv-split/1.0` schema (05 D-16) is authoritative and unchanged:
    - `test{strategy, slide_ids, patient_keys, n_slides, n_patients, site_ids, class_counts, slide_ids_sha256}`;
    - `repeats[{repeat, seed, fold_source, folds[…]}]`, `refit{…}`, `config`, `warnings`.
    - Phase 7's extensions go **only** under the owner schema's `extra` object: `{cohort_id, label_csv_sha256, eval_protocol_sha256 (v1), cohort_extractions_sha256, repeat_index_base: 0, extraction_ids{slide_id: ext_…} (dev+test)}`.
    - There is no `created_at` and no `patient_id` (R-27; `write_cv_split` enforces it).
  - Assertions (exit 3). Phase 5's D-14/D-15 checks already run inside `make_cv_split`/`load_cv_split`; Phase 7 re-asserts them on the loaded file:
    - patient- **and** site-disjointness of {outer train, outer val, test};
    - no test id in any fold;
    - inner-val ⊂ outer-train;
    - both classes in every fold, with per-fold |LUAD − LUSC| ≤ 2;
    - fold sizes within ±25 % of the mean;
    - every dev slide exactly once as outer val per repeat;
    - exactly 15 outer folds, one refit split and one `test.slide_ids_sha256`;
    - every slide has a pinned extraction_id.
  - This file, identified by its sha, is the pairing guarantee that Phases 8, 9 and 16 use unchanged. Its `test.slide_ids_sha256` is the held-out identity. The file sha is provenance for pairing, never the lock key.
    - Run dirs reference it by logical name, repo-relative path and sha (`run_manifest.inputs`) and never copy it (D-03e).
    - Its sha is committed in `tcga_nsclc_v0_cv.yaml: cv.split_sha256` and in the v2 amendment record.
    - The file itself stays git-ignored under `<splits_dir()>/tcga_nsclc_luad_lusc/` and is reproducible with `--verify`.

### D. Training machinery (BAS-02)
- **D-14:** **`experiments/configs/tcga_nsclc_v0_cv.yaml`.**
  - Path rules (R-25):
    - Data directories (raw, processed, splits, runs) are **not** in the YAML. They come from `wsi_ai.runtime.paths`, so `WSI_*` overrides and tmp test dirs work, and run dirs are created inside `experiments_runs_dir()`.
    - File references are relative to the file (the `train_mil.py` `_resolve` convention). They are anchored to the repo, never to the CWD. This is config, not a committed JSON artifact. Committed JSON (the pilot benchmark) refers to git-ignored registries only by logical name + sha256 (D-08, R-43).
  - Identity and references:
    - `run_kind: cv`, `variant: V0`, `architecture: abmil`, `provenance: trained_on_labeled_data`, `test_policy: locked`;
    - `task_config: tcga_nsclc_luad_lusc.yaml`, `eval_protocol: eval_protocol.yaml`, `training_defaults: train_paper_defaults.yaml`, `shared_hparams: tcga_nsclc_shared_hparams.yaml` (consistency check only);
    - `cohort_extractions: ../../data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json`;
    - `cv: {split_file: ../../data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json, split_sha256: <hex>}`. `split_sha256` pins the file (provenance). The TestLock key is **derived** from the loaded split's `test.slide_ids_sha256` (D-03(f)) and is never configured separately, as in 09 D-42;
    - `model_id_prefix: tcga_nsclc_v0_abmil_resnet50trunc`, `refit_model_id: tcga_nsclc_v0_abmil_resnet50trunc_v1`.
  - Features and model:
    - `features` = `train_abmil.yaml:13-22` (resnet50_trunc_imagenet, weights dir, patch signature D-10);
    - `missing_features: error`;
    - `model: {hidden_dim: 256, attention_dim: 128, dropout: 0.35, gated: true}`.
  - Training (R-11; asserted equal to `train_paper_defaults.yaml`, and `learning_rate` is taken **only** from the protocol):
    - `{epochs: 100, weight_decay: 5.0e-4, lr_scheduler: {type: reduce_on_plateau, factor: 0.5, patience: 2, min_lr: 1.0e-6}, selection_metric: val_loss, early_stopping_patience: 5, class_weighting: inverse_frequency, max_instances_train: 8192, grad_accum_bags: 1, device: cuda, deterministic: true}`.
    - `device: cpu` is allowed only as an explicit edit. It is recorded, pilot G and CV must match, and there is never an auto fallback.
  - Lease: `lease: {enabled: auto, wait_s: 1800}`.
    - `enabled ∈ {auto, true, false}` follows the D-06 rule.
    - `false` is allowed only with `training.device: cpu`; otherwise exit 2.
    - The lock path is always `gpu_lock_path()` and is never configured.
- **D-15:** **Runner seam: consumed from Phase 5 (R-41, XR-03; reconciled 2026-09-29).** `src/ai/wsi_ai/training/runner.py` is **created by 05-03**. Phase 7 only **adds** `CVContext`, `CVUnitSpec`, `CVUnitResult`, `run_cv_unit` (07-02) and `run_refit` (07-03) to it. There is no second runner and no training loop.
  - The seam is Phase 5's `run_training(ctx: TrainingContext, *, train_ids, val_ids, eval_sets, out_dir, model_id, seed=None, learning_rate=None, training_meta=None, log=print) -> TrainingRunOutput` (05 D-30), unchanged. `val_ids` is the inner split only.
  - **`CVContext` subclasses Phase 5's `TrainingContext`:**
    ```python
    @dataclass(frozen=True)
    class CVContext(TrainingContext):          # inherits task, dataset, processed_dir, selectors, training_config, architecture,
                                               # model_overrides, provenance, model_version, extraction_ids, missing_features, encoder_roles
        cfg: Mapping[str, Any] = MappingProxyType({})
        test_ids: frozenset[str] = frozenset()
        test_policy: str = "locked"            # "locked" | "evaluate" (D-03)
        lease: "GpuLease | None" = None        # held by the caller for the whole invocation (D-16)
        @property
        def model_config(self) -> Mapping[str, Any]:   # Phase 7's name IS model_overrides: an alias, never a second field
            return self.model_overrides
    ```
    - It is built with `model_overrides=MappingProxyType(cfg["model"])`. Passing `model_config=` to the constructor is a `TypeError` (tested).
    - `extraction_ids` = the `cohort_extractions_v1.json` pin, and `missing_features="error"`.
  - **Delivered by Phase 5, not re-implemented here.** Phase 7 schedules no task and no test for them:
    - prediction `logits` (05 D-28);
    - the history keys `lr` / `epoch_seconds` / `load_seconds` (05 D-28);
    - extraction pinning through `TrainingContext.extraction_ids` → `resolve_bags(..., extraction_ids=)` (05 D-21). A pin mismatch counts as missing (exit 6), which stops an app-created, newer, ROI-limited cache from being picked;
    - path-sanitised `task` blocks via `public_task_dict` (05 D-09).
  - OOF rows written by `run_cv_unit` (D-19) carry `patient_key` (Phase 5 `patient_key(task_id, patient_id)`, R-27), never `patient_id`. The logits are copied from the `TrainingRunOutput.predictions` rows.
- **D-16:** **`run_cv_unit` (the Phase 9 interface).**
  - Signature: `run_cv_unit(spec: CVUnitSpec, ctx: CVContext) -> CVUnitResult`.
    - `CVUnitSpec(variant, repeat, fold, train_ids, inner_val_ids, outer_val_ids, seed, learning_rate, model_id, unit_dir)`, filled from the loaded split's `CVFold` (05 D-12).
    - `ctx` is the D-15 `CVContext(TrainingContext)`. Phase 9 derives per-variant contexts with `dataclasses.replace(ctx, architecture=…, selectors=…, encoder_roles=…, model_overrides=…)` (09 D-25).
    - `CVUnitResult(report, oof_rows, checkpoint_dir, best_epoch, stopped_early, epoch_seconds, unit_seconds)`.
  - Body: the D-03(c) test-id guard, then **one** call to Phase 5
    `run_training(ctx, train_ids=spec.train_ids, val_ids=spec.inner_val_ids, eval_sets={"train": …, "inner_val": …, "outer_val": spec.outer_val_ids}, out_dir=spec.unit_dir, model_id=spec.model_id, seed=spec.seed, learning_rate=spec.learning_rate, training_meta={"cv": {…}, **ctx.cfg.get("ablation") and {"ablation": …}})`.
    Then OOF rows are built from `predictions["outer_val"]` and the unit report is written.
  - Seeds: `unit_seed(r, k) = 1337 + 100*r + k`, 0-based r and k, identical across variants.
  - Lease (**per invocation, held by the caller**; aligned with 09 D-29 and 05 D-44 "a process keeps the lease while it holds a CUDA context"):
    - `run_cv.py` acquires it **once** through Phase 5 `gpu_session(..., purpose="cv_training")`, in the R-26 order acquire → unload → headroom → CUDA init. It passes it in `ctx.lease`, calls `ctx.lease.update_holder(progress={"done": i, "total": n})` after each unit, and releases it at exit;
    - `run_cv_unit` **never acquires or releases** a lease. When the device targets CUDA it asserts `ctx.lease is not None and ctx.lease.held` (else `GpuLeaseConfigError` → exit 2);
    - `ctx.lease` is `None` only for `training.device: cpu`.
  - Outputs:
    - `cv/fold_{k}_rep_{r}/report.json` and `checkpoint/<prefix>__r{r}f{k}/` are written atomically;
    - fold checkpoints are contract 1.1 with `training.cv={repeat, fold, unit_seed, cv_split_sha256, test_set_sha256, eval_protocol_sha256}` and are **kept** (≈1–2 MB each) for the Phase 16 stability checks. `cv_split_sha256` is provenance, and `test_set_sha256` is the lock key (R-41).
  - Class weights (`trainer.py:86-94`) are computed on the unit's outer-train bags only. Val loss is also class-weighted (`:113,142`); this is recorded.
- **D-17:** **`experiments/run_cv.py`.**
  - CLI: `--config PATH [--pilot-g] [--record-pilot-g RUN_DIR] [--repeats 0,1,2] [--folds 0-4] [--resume RUN_DIR] [--preflight] [--check-protocol]`.
  - `run_id = YYYYMMDD-HHMM_{pilotg-v0|cv-v0}_<config-sha8>` (EVALUATION §7). The run dir is `experiments_runs_dir()/<run_id>/`.
  - Layout of the run dir:
    - `run_manifest.json`, which includes `inputs{cv_split{path, sha256}, cohort_extractions{path, sha256}, eval_protocol{sha256}, training_defaults{sha256}, shared_hparams{sha256}|null}` with repo-relative paths;
    - `config.yaml` and `eval_protocol.yaml` (byte copies);
    - **no copy of `cv_split_v1.json`**. Its sha is verified at start (exit 3) and again at the end. This replaces EVALUATION §7 `cv/folds.json`;
    - `cv/fold_{k}_rep_{r}/…`, `cv/oof_predictions.jsonl`, `cv/summary.json`;
    - `cv/reproducibility.json` (cv runs) or `pilot_g.json` (pilot runs);
    - `calibration/{temperature.json, oof_reliability.json}`;
    - `bias/{site_probe,scanner_probe,confounder_baselines,strata}.json`;
    - `REPORT.md`.
  - Unit `report.json` follows the train_mil schema: `unit{variant, repeat, fold, seed, lr}`, `metrics{train, inner_val, outer_val}`, `test: {status: "locked"}`, history, device. The lease is run-level: `run_manifest.lease = {mode: "per_invocation", wait_s, hold_s}`, or `{mode: "not_required"}` for cpu (D-16).
  - `run_manifest.test_lock = {task_id, test_set_sha256, lock_file_rel, access_count_before, access_count_after}`, read under the D-03(f) key. `cv_split_sha256` stays under `inputs` as provenance.
  - `--resume` (resolved by Phase 5 `resolve_run_dir`, a direct child of `experiments_runs_dir()`) skips units whose report and checkpoint exist with the same config sha.
  - Exit codes: the D-05 shared table (0 · 2 config or protocol · 3 split sha, leakage or amendment · 4 test access refused or leaked · 5 gpu_busy · 6 missing or misaligned features).
- **D-18:** **Pilot G** (`--pilot-g`, protocol v1).
  - Runs V0 × {1e-4, 5e-4} × repeat 0 × 5 folds = 10 units. Repeat index 0 is R-11's "repeat 1".
  - `pilot_g.json` (`pilot-g/1.0`) contains:
    - per lr: `fold_auc[5]`, mean, `epoch_seconds{median, p90}`, `load_share`, `epochs_run[5]`, `best_epoch[5]`, `unit_seconds[5]`;
    - the rule, `chosen_lr`, `tie`, and `cv_split_sha256`;
    - a projection: V0 CV hours = 15 × median unit s, refit hours, and Phase 9 hours ≈ 126 units × median unit s × 1.5 (the dual-cache I/O factor, E).
  - Rule: pick the higher mean fold ROC-AUC; if |Δ| ≤ 0.005, pick 1e-4. Undefined fold AUCs are excluded and counted. If a mean is undefined, exit 2.
  - Then run `--record-pilot-g` (D-12). The V0 CV run **re-runs** repeat 0 with the chosen lr, together with repeats 1–2 (15 units). `cv/reproducibility.json` holds the max |Δ fold AUC| against the pilot; > 0.02 is flagged, not a gate (EVALUATION §8 eng. 8).
  - REPORT.md states: "lr chosen on V0 repeat 0; its CV score is slightly optimistic" (EVALUATION §3.2.4).
- **D-19:** **OOF schema.**
  - One line per (repeat, dev slide): `{"repeat", "fold", "slide_id", "patient_key", "site_id", "true_index", "true_label", "logits": [z_LUAD, z_LUSC], "probabilities": {"LUAD", "LUSC"}, "unit_model_id", "seed", "lr"}`.
  - There is no `patient_id`, barcode, GDC UUID or file name (R-27). `slide_id` is the internal pseudonymous id and stays in git-ignored run files only.
  - Each dev slide appears exactly once per repeat, which is asserted. Phase 9 appends the same schema per variant.

### E. Metrics, calibration and wording (BAS-03)
- **D-20:** **Metrics.**
  - Computed per unit and pooled: ROC-AUC (primary, `binary_auroc` at `metrics.py:97`), balanced accuracy, accuracy, macro-F1, per-class P/R/F1, AP per positive class next to its prevalence, Brier, NLL, ECE (5 equal-mass and 10 equal-width bins), and the confusion matrix.
  - They use `classification_metrics` (`metrics.py:22`) plus the Phase 5 functions. Undefined values are `None` plus a reason.
  - **One implementation of statistics (R-36).** `cv_analysis` only aggregates and delegates to Phase 5 `wsi_ai.evaluation.stats` / `uncertainty` / `calibration`. A missing generic function (for example `corrected_cv_mean_ci(values, ratio)`) is added **in** `wsi_ai.evaluation.stats`, never in a Phase 7 module.
  - **Headline:** over J = 15 units, report the mean, SD, repeat means, SD of repeat means, and the corrected 95 % CI `mean ± t₀.₉₇₅,J−1 · √((1/J + n_te/n_tr)·s²)`.
    - `n_te/n_tr` is the mean over units of |outer val| / |outer train including inner|, ≈ 0.25. This is the same definition as 09 D-26.
  - **Secondary:** pooled OOF per repeat (N ≈ 120).
    - The CI comes from the Phase 5 cluster bootstrap, with cluster key = `patient_key`, class-stratified, B 10 000, seed 1337, percentile. The count of undefined resamples is reported.
    - Patient-level metrics equal slide-level ones here (one slide per patient); state this.
  - `cv/summary.json`: `{variant, label, n_patients, n_slides, class_counts, n_institutions, metrics{<m>: {unit_values[15], mean, sd, repeat_means[3], sd_repeat_means, ci95, ci_method, ratio}}, pooled_oof{rep_r: {<m>: {value, ci95, ci_method, n, undefined_resamples}}}, best_epoch_distribution, stopped_early_count, epoch_seconds, test_access_count}`.
- **D-21:** **Temperature (EVALUATION §3.6).**
  - A single T minimises NLL over **all pooled OOF logits of the 3 repeats** (3 × n_dev). It uses Phase 5 `fit_temperature` over log T ∈ [−3, 3]. T per repeat is also reported.
  - "After" metrics are **cross-fitted**: within repeat r, fold k is scaled with a T fitted on the other 4 folds. The in-sample after-T values are also given, labelled "in-sample for T", which is comparable with 09 D-24.
  - `calibration/temperature.json`: `{method: "temperature", temperature, log_t, n_predictions, fitted_on: "pooled_oof_logits", repeats: 3, per_repeat_t, bounds, before{brier, ece_em5, ece_ew10, nll}, after_crossfit{…}, after_insample{…}, transfer_note: "T from CV fold models applied to the refit model (approximation)"}`.
  - `oof_reliability.json` holds per-bin count, mean confidence and accuracy, before and after.
  - Brier is the headline calibration number; ECE is secondary.
- **D-22:** **Wording and the shortcut trigger.**
  - EVALUATION §3.8 wording applies: "no detectable difference at this sample size"; "better" is never used, because there is no comparison in this phase.
  - REPORT.md shows the expected AUC range 0.85–0.93 (DATASET §7.3, labelled E) as context only.
  - If the mean CV ROC-AUC is > 0.95, REPORT.md adds a "Shortcut review required" section (scanner and magnification × class tables, probes, strata). `register_model.py` then exits **8** unless `--shortcut-review-note "…"` is given; the note is stored in the card.

### F. Bias checks (BAS-03; DATASET §3.4)
- **D-23:** **Acquisition metadata.**
  - `bias.load_acquisition_metadata(dataset, qc_csv: Path | None = None) -> dict[slide_id, dict]`, keyed by `slide_id` (the argument order Phase 16 calls with):
    - `site_id` comes through Phase 5's first-class accessor (CV-02), not from `extra`;
    - `mpp_x, mag_class, scanner_id, compression, scan_year` come from `slides_qc.csv` (06 D-43, the locked contract, joined on `slide_id`);
    - `mag_class` and `compression` also exist in the label CSV `extra` (06 D-28; `labels.py:183`). They are cross-checked, and a mismatch is a warning.
  - A missing value is `None` plus a reason. Values are never inferred from filenames.
  - `run_cv.py --preflight` checks that the columns exist. Joins are on `slide_id`, never on a barcode.
- **D-24:** **Site probe (Howard-style).**
  - Features: each dev slide's 1024-d cache is mean-pooled (`FeatureCacheEntry.load_embeddings`, `feature_store.py:133-137`, torch-free).
  - Model: leave-one-patient-out. On the training part: z-score, then PCA-32, then multinomial L2 logistic regression predicting `site_id` (λ = 1/n_train, SciPy L-BFGS-B, no scikit-learn).
  - Reported: top-1 accuracy, balanced accuracy, chance (1/n_sites), the majority baseline, and a permutation p-value.
    - The p-value uses 200 site-label permutations with seed 1337.
    - `bias.py` runs the refits and delegates p = (1+#≥obs)/201 to Phase 5 `stats.monte_carlo_p_value(observed, null_values, alternative="greater")` (05 D-34, R-36).
  - Interpretation text: "site is identifiable from features; within-site class balance plus site-preserved folds mean this does not by itself inflate the LUAD/LUSC CV estimate".
- **D-25:** **Scanner probe and confounder-only baselines.**
  - The scanner probe uses the same method with `scanner_id`; levels with fewer than 2 slides become `other`.
  - `confounder_baselines.json` covers c ∈ {scanner_id, mag_class, compression, scan_year, site_id}:
    - a per-level LUSC rate is fitted on each unit's outer-train (Laplace 1/2), and scored on its outer val;
    - a level unseen in outer-train gets the outer-train overall rate;
    - the pooled OOF ROC-AUC is reported per repeat.
  - `site_id`: val sites are unseen, so every score in a fold is that fold's prior.
    - The assertion is **per fold**: AUC == 0.5 exactly, or undefined when a fold lacks a class.
    - The pooled value is reported but not asserted, because priors differ between folds when |LUAD − LUSC| ≤ 2.
  - Any AUC > 0.60 is flagged in REPORT.md. It is a flag, not a gate.
- **D-26:** **Strata.**
  - OOF metrics are stratified by `mag_class`, `compression`, `scanner_id`, `site_id` and `scan_year`: repeat 0 in REPORT.md, all repeats in the JSON.
  - Each stratum reports n and accuracy with a Wilson CI (Phase 5 `uncertainty`), and AUC only when both classes are present (else `None` plus a reason).
  - A single-level stratum, for example under a `40x_only` policy, is reported as such.
- **D-27:** **Placement.**
  - Torch-free modules, with a subprocess no-torch import test:
    - `src/ai/wsi_ai/evaluation/cv_analysis.py`: `load_oof`, `summarize_cv`, `pooled_oof_metrics`, `fit_and_crossfit_temperature`;
    - `src/ai/wsi_ai/evaluation/bias.py`: `load_acquisition_metadata`, `mean_pooled_features`, `site_probe`, `confounder_baselines`, `stratified_metrics`;
    - `src/ai/wsi_ai/evaluation/protocol.py`;
    - `src/ai/wsi_ai/tasks/cv_freeze.py` (D-13) and `src/ai/wsi_ai/datasets/cohort_batch.py`.
  - The CLI `experiments/analyze_cv.py --run DIR [--qc-csv PATH] [--summary-md PATH]` is idempotent and CPU-only, and is also called at the end of `run_cv.py`. It renders REPORT.md from JSON only.

### G. Refit, contract, model card, registration and app (BAS-04)
- **D-28:** **Refit.**
  - The core is `runner.run_refit(ctx: CVContext, split: CrossValidationSplit, *, model_id, learning_rate, seed=1337, calibration)`, a thin wrapper like `run_cv_unit`: the D-03(c) guard, then one Phase 5 `run_training(ctx, train_ids=split.refit.train, val_ids=split.refit.inner_val, eval_sets={"train": …, "inner_val": …}, …)`, and the `calibration` block goes into the contract.
  - The CLI is `experiments/refit_model.py --config PATH --cv-run DIR [--model-id ID] [--model-version 1.0.0] [--run-dir DIR]`.
    - `main(argv)` is importable.
    - `--run-dir` must resolve inside `experiments_runs_dir()` (`assert_run_dir_allowed`); Phase 9 D-35 passes `refit/<V>`. `--cv-run` goes through `resolve_run_dir` (05 D-01).
    - It is generic by config, so Phase 9 can reuse it for V1–V5.
    - It follows the D-06 lease order: one Phase 5 `gpu_session(purpose="refit")` for the invocation, held in `ctx.lease`.
  - It trains on the Phase 5 refit split (`split.refit.train`, i.e. `refit.train_slide_ids`) from the same single `make_cv_split` call, and early-stops on `refit.inner_val_slide_ids`. Phase 7 builds no refit split of its own.
  - **Amendment 2026-10 (ADR-38, protocol v3; additions only).** Early stopping on the refit inner-validation split and the best-epoch weights are superseded for the refit by the v3 rule: fixed E = the lower median of the CV-unit best epochs (E = 39 for V0), constant shared lr, final weights through `TrainingConfig.restore_best=False`, the inner-validation split only evaluated for the chance-level guard, exit 9 when the guard refuses. The lr source and the split of this decision are unchanged. See ADR-38.
  - It uses the protocol-v2 lr (asserted equal to the CV run's and the shared-hparams file's) and T from `<cv-run>/calibration/temperature.json`.
  - It writes `{run_manifest.json, config.yaml, report.json (metrics.test {status: "locked"}), checkpoint/<model_id>/}` into the run dir. The default run dir is `experiments/runs/<stamp>_refit-v0_<sha8>/`. Exit codes follow the D-05 table.
  - Default id: `tcga_nsclc_v0_abmil_resnet50trunc_v1`.
  - **The tested checkpoint is the registered checkpoint (R-29).**
    - The registered output of this refit, identified by `(model_id, weights_sha256, contract_sha256)`, is the **V0 member of the Phase 16 frozen test set**.
    - Phase 9 references it (09 D-35/D-36 `source: "registered_phase7"`) and never refits V0. Phase 16 evaluates exactly this checkpoint.
- **D-29:** **Contract 1.1 content.**
  - `format_version "1.1"`, `architecture "abmil"`, `provenance "trained_on_labeled_data"`, and `weights_sha256` (set by `save_checkpoint`, `checkpoint.py:250`).
  - `encoders[0]` = resnet with preprocessing fingerprint `527fffca099d25b1` (R-06 pin). `encoder` equals `encoders[0]`, because `analysis_service.py:284-288` reads it.
  - `calibration = {method: "temperature", temperature, fitted_on: "pooled_oof_logits", n_predictions, repeats: 3, log_t_bounds, source_run_id, after_crossfit{brier, ece_em5, nll}, note}`. These are the 09 D-10 key names.
  - `training.cv = {cv_run_id, cv_split_sha256, test_set_sha256, eval_protocol_sha256, grouping: "site", n_folds: 5, n_repeats: 3, label: "model-selection estimate", summary{roc_auc, balanced_accuracy, accuracy, brier: {mean, sd, ci95, ci_method}}, lr_selection{pilot_run_id, learning_rate}}`. `cv_split_sha256` is provenance; `test_set_sha256` is the lock key Phase 16 checks (R-41).
  - `training.refit = {train_n, inner_val_n, best_epoch, stopped_early, seed}`.
  - **Amendment 2026-10 (ADR-38, protocol v3; additions only).** `training.refit` additionally records the v3 rule keys exactly as built (07-28): `rule`, `epochs`, `epochs_from`, `median`, `weights`, `lr_scheduler`, `early_stopping`, `inner_val_role`, `epochs_source`, next to `train_n`, `inner_val_n`, `seed`; `best_epoch` is the kept final epoch and `stopped_early` is false. See ADR-38.
- **D-30:** **`model_card.json` (`model-card/1.0`).**
  - Torch-free module `src/ai/wsi_ai/models/model_card.py`:
    - `build_model_card(contract, *, cv_summary, calibration, bias, cv_manifest, refit_manifest, task, shortcut_note=None) -> dict`;
    - `validate_model_card(card, *, contract=None) -> list[str]`;
    - `load_model_card(model_dir) -> dict | None`. It returns None when the card is missing or invalid, or when its `weights_sha256` differs from `checkpoint.json`'s, so a stale card is never shown. Unknown keys are ignored, which keeps it forward-compatible with Phase 9's `model-card/1.1` and Phase 16's `model-card/1.2`. The version chain is 1.0 (this phase) → 1.1 (Phase 9) → 1.2 (Phase 16);
    - `HELD_OUT_NOT_EVALUATED = "Held-out test: not yet evaluated"`;
    - `SCOPE_STATEMENT_EN` (the REPORT-UI §3.2 text).
  - **Model, encoders and task:**
    - `schema`;
    - `model{model_id, model_version, created_at, weights_sha256 (full, equal to checkpoint.json), weights_sha256_prefix(12), contract_sha256, variant: "V0", architecture: "abmil", architecture_description: "resnet50_trunc (frozen, ImageNet) → gated ABMIL (256/128, dropout 0.35) → linear head"}`;
    - `encoders[{role, encoder_id, encoder_version, display_name, license, category, note: "ImageNet-pretrained, not a pathology foundation model"}]`;
    - `task{task_id, task_name, class_names, class_display_names (06 D-31 via public_dataset_summary), vi_status: "UNVERIFIED", scope_statement{en, vi: null}}`.
  - **Data and protocol:**
    - `training_data` is built from Phase 6 `tcga_nsclc.public_dataset_summary(task)` (06 D-32, an allowlist projection). The acknowledgement, attribution and GDC citation come from `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` (R-39). It holds `{dataset, cohort_id, source, gdc_data_release, label_source, n_patients{LUAD, LUSC}, n_slides, n_institutions, label_csv_sha256, selection_manifest_sha256, acknowledgement, attribution, gdc_citation}`;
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
    - `wsi_ai.privacy.scan_public_payload(card, url_fields=…, forbid_internal_ids=True)` runs, the same scanner and setting as D-08 (R-28/R-43). There are no paths, barcodes, GDC UUIDs, slide/ext/feat ids or file names. URLs and DOIs are allowed only in `acknowledgement`, `attribution` and `gdc_citation`. Acknowledgement texts containing "TCGA-LUAD" pass, because they do not match `TCGA_BARCODE`.
    - A trained card requires `cv_estimate`, `calibration` and `training.refit`, so fold checkpoints are refused.
    - With `contract` given, `model.weights_sha256 == contract.weights_sha256`.
    - `held_out_test.status == "evaluated"` requires `test_access_count ≥ 1` (Phase 16's job).
    - A synthetic card must have `honesty_level: SYNTHETIC-TESTED`.
  - `checkpoint.json` stays immutable.
    - Phase 16 replaces `model_card.json` atomically, **only if** the card's `weights_sha256` equals the evaluated checkpoint's (R-29).
    - Phase 9 extends the builder (encoders' licence notice, ablation block).
- **D-31:** **`experiments/register_model.py`.**
  - New flags: `--cv-run DIR`, `--refit-run DIR` (both inside `experiments_runs_dir()`), `--shortcut-review-note TEXT`.
  - `--models-dir` defaults via `wsi_ai.runtime.paths` (`WSI_MODELS_DIR` or `<repo>/data/models/checkpoints`); an explicit value, as in the tests, wins.
  - It builds and validates the card against the checkpoint's contract, writes it into the tmp copy (`:46-47`) before the rename (`:48`), and prints the card's held-out line.
  - Exit codes:
    - existing: 2 synthetic, 3 exists;
    - new: 7 = a trained checkpoint without `--cv-run` / `--refit-run`, or an invalid card (errors listed; includes a weights-sha mismatch); 8 = shortcut review required;
    - it never uses 4, 5 or 6, which keep their D-05 meanings.
  - `--allow-synthetic` without runs still succeeds, writing a minimal SYNTHETIC-TESTED card. This keeps `test_experiment_scripts.py:88-117` green.
- **D-32:** **Calibrated inference output and the model-confidence contract (R-30; no version bump).**
  - `Prediction.calibrated_probabilities(temperature) -> np.ndarray = softmax(logits / T)` in NumPy (`predictor.py:27-36`; the same name as 09 D-13).
  - In `run_slide_inference`, after `predict` (`pipeline.py:151`), `result.json` gains exactly two keys:
    - `calibration: {"method": "temperature", "temperature": T, "source": "checkpoint"} | null`;
    - `calibrated_class_probabilities: dict | null`.
    - **There is no `calibrated` key** in `result.json`, the API schema or the TS types.
  - Phase 7 **owns** the torch-free helper `wsi_ai.inference.results.model_confidence(result) -> tuple[float, bool]` (`results.py` imports no torch).
    - It returns `(calibrated_class_probabilities[predicted_class], True)` when calibrated probabilities are present and non-null.
    - Otherwise it returns `(class_probabilities[predicted_class], False)`, which also covers legacy results.
    - It is the only way any consumer decides calibrated-ness: this phase's tests, the backend and the frontend mirror here, and Phases 9, 10, 12, 13 and 15.
  - `class_probabilities` (`:176`) stays the raw softmax. The argmax is unchanged, which is asserted.
  - `compute_inference_id` (`results.py:28-31`) and `INFERENCE_PIPELINE_VERSION` (`results.py:25`) are **untouched**. The single bump is Phase 9's (R-08), and registered model_ids are never overwritten, so no cached result can go stale.
- **D-33:** **Backend (additive, torch-free, no new route or `WSI_*` key).**
  - `ModelInfo` (`schemas/analysis.py:60-72`) gains:
    - `variant: str | None`, `honesty_level: str | None`;
    - `held_out_test_status: Literal["not_yet_evaluated", "evaluated"] | None`;
    - `cv_estimate: dict[str, Any] | None` (`{metric, mean, ci95, label}`);
    - `calibration_method: str | None` (for example `"temperature"`; it replaces a `calibrated` flag, R-30);
    - `scope_statement: str | None`.
  - These are filled in `AnalysisService.list_models()` (`analysis_service.py:119-137`) from `load_model_card(self.model_registry.resolve_dir(id))`, for `available` entries only.
    - The read may be cached by the mtimes of the card and `checkpoint.json`, because `analysis_status` (`:354`) is polled every second.
    - The raw card is never served.
  - `InferenceResult` (`:134-161`) gains `calibration: dict[str, Any] | None = None` and `calibrated_class_probabilities: dict[str, float] | None = None`, and no `calibrated` field. They pass through `_result_fields` (`:386-387`).
- **D-34:** **AnalysisPanel (minimal; the Screening tab is Phase 10).**
  - The TS `ModelInfo` (`api.ts:278-291`) and `InferenceResult` (`:333-361`) mirror the new fields.
  - `api.ts` adds `modelConfidence(result)`, which mirrors the Python rule: calibrated iff `calibrated_class_probabilities` is non-null.
  - In `PredictionView` (`AnalysisPanel.tsx:322-369`):
    - the heading reads "Model confidence (not severity)" (`analysis-confidence-heading`);
    - calibrated values carry the tag `temperature-calibrated` (`analysis-confidence-calibrated`), with the raw softmax in a `<details>` block;
    - otherwise the tag reads `uncalibrated softmax` (`analysis-confidence-uncalibrated`);
    - the scope line `analysis-scope-statement` is taken from `ModelInfo.scope_statement`.
  - Below the model select (`:244-255`), `analysis-model-card-line` reads "{honesty_level} · CV ROC-AUC {mean} (95 % CI {lo}–{hi}), model-selection estimate · " followed by `analysis-held-out-status` "Held-out test: not yet evaluated".
  - **Wording rule:** no severity, diagnosis or detection claims. The only allowed occurrence of "severity" is the "(not severity)" disclaimer in the heading. The vitest assertion checks exactly this: the rendered panel text, minus that disclaimer, matches no `/severity|diagnos|detect/i`. Strings stay English.
- **D-35:** **Real verification (R-40 test isolation).**
  - `src/backend/tests/test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` is skipped unless the registered model dir, the label CSV, `cohort_extractions_v1.json` and a D-04 slide with its pinned manifest and cache all exist.
  - It also skips, with the reason "GPU lease held by …", while `GpuLease.read_holder(gpu_lock_path())` reports a live holder. The test's own worker lease is on a tmp lock and would not exclude a real CLI; this matches Phase 8's `gpu_lease_free`.
  - `Settings` (keys as in `test_phase3_real_svs.py`):
    - `data_dir = <repo>/data/raw` (read-only);
    - `processed_dir = tmp`, holding a **copy** of the D-04 slide's pinned manifest dir and resnet cache (≈ 40 MB). Results are written to tmp, never to the real `data/processed`;
    - `models_dir = tmp`, holding a copy of the registered V0 dir (sha-checked on load);
    - `encoder_weights_dir = tmp`, holding a symlink to the installed `resnet50_trunc_imagenet` dir (the service only reads it for its sha check);
    - `jobs_dir = tmp`; every other data dir the Settings has is tmp as well. The autouse `WSI_JOBS_DIR` (absolute tmp, 05 D-04) is set, so the 05 D-49 worker jobs-dir guard accepts the tmp DB.
  - It runs `POST /predict` with the pinned `extraction_id` → worker → result.
  - It asserts:
    - `model_provenance == "trained_on_labeled_data"`, `predicted_class ∈ {LUAD, LUSC}`;
    - `model_confidence(result) == (calibrated_class_probabilities[predicted_class], True)`;
    - calibrated probabilities sum to 1 ± 1e-6, and their argmax equals the raw one;
    - `feature_cache_hit`;
    - `GET /api/models` shows `honesty_level == "TRAINED-ON-REAL"`, `held_out_test_status == "not_yet_evaluated"` and `calibration_method == "temperature"`;
    - `wsi_ai.privacy.scan_public_payload` finds no barcode, UUID or file name in `/api/slides`, the slide metadata, `/api/models` or the result. A failure there is a Phase 6 D-49 redaction defect, not something to work around.
  - Manual check: in the app, select the extraction whose id equals the pinned one. `list_patch_manifests` sorts newest first, so an app-made extraction could be the default. Then Run prediction and put a screenshot in the 07-03 SUMMARY.
- **D-37:** **Confidence display formatter (R-44, XR-11; added 2026-09-29). 07-03 owns it.**
  - **API** (stdlib only; in the torch-free `src/ai/wsi_ai/inference/results.py`, next to `model_confidence`):
    ```python
    def format_confidence_percent(value: float, lang: Literal["en", "vi"]) -> str
    ```
  - **Rule.**
    1. `d = Decimal(value) * 100`, using the exact binary value of the float: never `Decimal(str(value))`, never float `value * 100`.
    2. `d.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)`.
    3. Always one decimal; EN `"87.4%"`, VI `"87,4%"` (comma decimal separator, no space, no grouping, since values are ≤ 100.0).
    - `-0.0` renders as `"0.0%"`.
    - Validation: `value` must be a finite real in `[0, 1]` and not a `bool`, and `lang ∈ {"en", "vi"}`. Anything else raises `ValueError`.
    - Stored contracts (`result.json`, API, evidence packs, audit) keep **numeric** probabilities. This function produces display strings only. Calibrated-ness still comes only from `model_confidence()` (R-30), so the formatter takes a number, never a result.
  - **Shared case file** `src/ai/tests/fixtures/confidence_format_cases.json`, created by 07-03 (schema `confidence-format-cases/1.0`). The values below were computed on 2026-09-29 with Python `decimal`:

    | value | en | vi | why it is in the file |
    |---|---|---|---|
    | 0.874 | 87.4% | 87,4% | canonical example |
    | 0 | 0.0% | 0,0% | lower bound |
    | 1 | 100.0% | 100,0% | upper bound |
    | 0.8745 | 87.5% | 87,5% | binary value just above the half |
    | 0.9995 | 100.0% | 100,0% | rounds up to 100 |
    | 0.00049 | 0.0% | 0,0% | tiny value rounds down |
    | 0.05 | 5.0% | 5,0% | trailing zero kept |
    | 0.0005 | 0.1% | 0,1% | half case at the smallest step |
    | 0.0015 | 0.2% | 0,2% | float `v*100` + `toFixed(1)` gives 0.1 (trap) |
    | 0.6785 | 67.8% | 67,8% | binary value below the half; ICU `Intl.NumberFormat` gives 67.9% (trap) |
    | 0.8755 | 87.5% | 87,5% | binary value below the half; ICU gives 87.6% (trap) |
    | 0.99949 | 99.9% | 99,9% | just below the 100 boundary |
    | -0.0 | 0.0% | 0,0% | negative zero normalised |

  - The case file's header states the semantics: `"rule": "exact-binary ROUND_HALF_UP: Decimal(value)*100 quantized to 0.1; -0 → 0.0"`. The ICU trap rows (0.6785 → "67.8%", 0.8755 → "87.5%") and −0 → "0.0%" are **mandatory rows** (R-44). Removing them fails `test_case_file_schema`.
  - **Consumers (interface exported to other phases):**
    - Phase 10: the TS `formatPercent` pre-rounds with `v.toFixed(3)` (exact-binary half-up) before `Intl` (corrected R-44). A vitest reads the same file.
    - Phase 13: drops `f"{x:.2f}"` and calls this function.
    - Phase 15: `format_percent` delegates to it.
    - Phase 17: the C5 cross-surface check reads the same file.
    - Phase 7 adds no TS formatter: its AnalysisPanel keeps its current rendering until Phase 10's Screening tab.
  - Why raw ICU is not used (measured 2026-09-29, Node 24.18 / ICU 78.3): ICU rounds the shortest round-trip decimal, so 0.6785 → 67.9% and 0.8755 → 87.6%. The exact-binary rule gives 67.8% / 87.5%. This matches the corrected R-44.

### H. Docs and ADRs
- **D-36:** **Documentation.**
  - `experiments/README.md`: replace `:7-10`; add the TCGA runbook (prepare → protocol v1 → freeze split → pilot G → record v2 → CV → analyze → refit → register) and the dev-slide rule. Every command runs from the repo root, and paths come from `WSI_*` or the repo root (R-25).
  - `docs/TODO.md:108-111`: closed at L ("CV estimate; held-out test pending Phase 16").
  - `docs/DEV_GUIDE.md` (commands, the exit-code table), `docs/ARCHITECTURE.md` (modules, CLIs, artifacts, `model_confidence`, `format_confidence_percent` and the shared case file), `AGENTS.md` (status and test counts).
  - `docs/phase7-report.md`: in Vietnamese, following the phase2/3 reports; every number is copied from run JSON with its honesty level.
  - `.planning/research/SUMMARY.md` Key numbers (M, Phase 7) and the `.planning/REQUIREMENTS.md` traceability.
  - Two ADRs, using the next free numbers at landing (ADR-25 is reserved by ROADMAP 14-03):
    - (a) "Site-preserved 5×3 CV runner: frozen `cv_split_v1.json` (repeat 0 from the CSV fold column, repeats 1–2 generated), frozen inner splits, per-slide pinned extraction, locked test policy, V0 lr pilot recorded as protocol amendment v2";
    - (b) "Pooled-OOF temperature scaling in checkpoint 1.1; calibrated probabilities as optional result.json fields read through `model_confidence()`, without a pipeline-version bump; model-card/1.0 at registration bound to the weights sha".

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

**Waves are per plan (R-37).** A plan is never split across waves, and each plan lists `depends_on` explicitly. Execution is 07-01 → 07-02 → 07-03. User-approved real runs are checkpoint tasks inside their plan; a plan completes only after them.

**Test isolation (R-40).** Phase 5 (05-04, 05 D-04) creates `experiments/tests/conftest.py` with the autouse `_isolate_wsi_env`, which already sets `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR` and a closed `WSI_OLLAMA_HOST`. 07-01 **extends** that fixture in place with `WSI_PROCESSED_DIR` and `WSI_MODELS_DIR` (absolute tmp) and never re-creates the file. Explicit CLI path arguments still win. Backend tests build Settings with every data dir in tmp.

### 07-01: Batch Phase 2 manifests + resnet caches under the GPU lease; 10-slide pilot measurements
- **Objective:**
  - Every cohort slide has a Phase 2 manifest and a resnet cache on a pinned extraction (`cohort_extractions_v1.json`).
  - The pilot replaces the E estimates.
  - Slide-property failures are resolved through Phase 6 before the split is frozen.
- **Requirements:** BAS-01.
- **Wave:** 1. **depends_on:**
  - 04-01 (`data/*`), 04-02 (`mpp_tolerance`, cap error);
  - 05-01 (first-class `site_id`/`fold`, `patient_key`), and 05-04 (GpuLease + Ollama unload + `gpu_session` + `lease_required`, run manifest, the experiments `conftest.py`, and `wsi_ai.runtime.paths`, which 05-04 alone creates, R-42);
  - 06-01 (label CSV, task YAML, redaction), 06-02 (`download.py`), 06-03 (QC, `qc_slides.py add-failure`, `PREPARE_FAILURE_REASONS`, `qc_final_v1.json`), and the 06 plan that lands `wsi_ai.privacy` (R-28).
- **Files:**
  - Create: `src/ai/wsi_ai/datasets/cohort_batch.py`, `src/ai/tests/test_cohort_batch.py`, `experiments/tests/test_prepare_features_batch.py`.
  - Modify: `experiments/prepare_features.py`, `experiments/tests/conftest.py` (extend Phase 5's `_isolate_wsi_env`), `.planning/research/SUMMARY.md` (Key numbers). Phase 7 does **not** modify `runtime/gpu_lease.py` or `runtime/paths.py` (Phase 5 delivers `lease_required`, `splits_dir`, `resolve_run_dir`).
  - Outputs:
    - committed: `experiments/benchmarks/tcga_resnet_pilot.json` (role labels `pilot_01..pilot_10` + aggregates + `artifact_ref` only, R-43);
    - ignored: `experiments/runs/tcga_nsclc_prepare_resnet_pilot_v1/` (the pilot report with the `pilot_role` map), `experiments/runs/tcga_nsclc_prepare_resnet_v1/` and `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json(.sha256)`.
- **Tasks:**
  1. `cohort_batch.py` (torch-free): `select_pilot`, `classify_failure`, `REPLACEABLE_CODES`, `redact_error`, `read_wait_share`, `summarize_runtime(rows) -> aggregate`, `assert_public_json` (a thin wrapper over `wsi_ai.privacy.assert_committed_json_clean`, with no own flags), `write_cohort_extractions` (registry profile `assert_public_payload_clean`), `PREPARE_REPORT_SCHEMA`, `COHORT_EXTRACTIONS_SCHEMA`. Verify with unit tests.
  2. `prepare_features.py`: the D-05 flags, path defaults and report; the D-06 lease decision and order; the D-07 per-slide pre-checks and codes; the D-08 pilot and worker trial; `--extractions-out`; `--preflight`. Verify with script tests on synthetic TIFFs (`--device cpu --gpu-lease off`). The existing `test_prepare_features_on_synthetic_slides` stays green unchanged: `--min-patches` defaults to 1 and the legacy row keys are kept.
  3. **User-approved:** the real pilot, once Phase 6 is complete. Verify that the JSON passes `assert_public_json` and its aggregate is filled.
  4. **User-approved:** the full cohort run (D-10 command). Verify that `ok == n_slides`, or that every failure has a code.
  5. Feed replaceable failures into the Phase 6 loop via `qc_slides.py add-failure` (D-07), then rerun step 4 (cache hits skip). Verify that every row is ok, Phase 6 `verify` exits 0, and `cohort_extractions_v1.json` is written with the final dataset sha.
  6. Update SUMMARY.md Key numbers ("Patches / slide", resnet rate with reads: M, Phase 7).
- **Tests:**
  - `test_cohort_batch.py`:
    - `::test_select_pilot_deterministic_class_balanced_dev_only` (same ids on rerun; 5/5; no test rows; ≤ 1 per site when possible);
    - `::test_select_pilot_includes_rare_acquisition_kinds` (a 20× or J2K row is picked when present);
    - `::test_classify_failure_codes` (each exception type → its code; 49 patches with min 50 → `too_few_patches`);
    - `::test_replaceable_codes_match_phase6_map` (`REPLACEABLE_CODES == set(tcga_nsclc.PREPARE_FAILURE_REASONS)`);
    - `::test_redact_error_strips_paths_barcodes_uuids`;
    - `::test_summarize_runtime_and_read_wait_share`;
    - `::test_assert_public_json_is_assert_committed_json_clean` (a spy shows it delegates to `privacy.assert_committed_json_clean` with no extra flags; a barcode, UUID, path, `slide_…` id or `pat_<16 hex>` patient key → `PrivacyLeakError`);
    - `::test_write_cohort_extractions_canonical_no_paths_no_labels` (byte-identical rerun; different content → refused);
    - `::test_prepare_report_registry_profile_allows_ids_rejects_barcodes_and_abs_paths` (R-43/XR-09): a pilot prepare report with `slide_…`/`ext_…`/`feat_…` ids, `patient_key` and `pilot_role` passes `assert_public_payload_clean`. An injected TCGA barcode, GDC UUID, `.svs` file name or absolute path still fails. `git check-ignore` covers `experiments/runs/**`.
    - (The `lease_required` rule is Phase 5's `test_lease_required_matrix`; it is not duplicated here.)
  - `test_prepare_features_batch.py` (skipped without resnet weights, like `test_experiment_scripts.py:142`):
    - `::test_partition_dev_excludes_test_rows`;
    - `::test_report_rows_have_runtime_fields_keep_legacy_keys_no_slide_ref`;
    - `::test_refuses_silent_cpu_fallback` (`--device auto`, `CUDA_VISIBLE_DEVICES=""`, no `--allow-cpu` → exit 2);
    - `::test_gpu_lease_off_requires_device_cpu` (`--gpu-lease off --device cuda` → exit 2);
    - `::test_lease_and_unload_precede_device_resolution` (in-process `main()` with GpuLease/unload/headroom/`resolve_device` monkeypatched to record the call order);
    - `::test_too_few_patches_reported_with_code` (`--min-patches 10000` → exit 1 with `too_few_patches`);
    - `::test_missing_slide_reported_per_slide_not_fatal` (one file absent → that row `slide_missing`, the other ok, exit 1);
    - `::test_paths_independent_of_cwd_and_preflight_lock_path`: run from a tmp CWD, nothing is created there. Stdout's summary prints absolute paths, the written report holds only repo-relative paths (no absolute path anywhere in the file), and preflight prints `$WSI_JOBS_DIR/gpu.lock`;
    - `::test_pilot_benchmark_json_public` (XR-09, R-43): the exact payload `prepare_features.py --pilot` writes passes `assert_public_json` (= `assert_committed_json_clean`), and its key tree equals Phase 6's `PHASE7_PILOT`. Rows are keyed by `pilot_01`..`pilot_10` only. There is no `error` text, `patient_key`, `slide_…`/`ext_…`/`feat_…`/`job_…` id, barcode, UUID, file name or path. `sources[0]` is `artifact_ref("tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", sha)`, where sha is the written pilot report's. An injected `slide_…` id or `pat_…` key makes it fail.
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_cohort_batch.py -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO" && src/backend/.venv/bin/python -c "import json;from wsi_ai.datasets.cohort_batch import assert_public_json;assert_public_json(json.load(open('experiments/benchmarks/tcga_resnet_pilot.json')))"`
  - `cd "$REPO" && src/backend/.venv/bin/python -c "import json;from wsi_ai.privacy import assert_committed_json_clean;assert_committed_json_clean(json.load(open('experiments/benchmarks/tcga_resnet_pilot.json')))"` (R-43)
- **Done when:**
  - the pilot JSON is committed with role labels `pilot_01..pilot_10` + aggregates only, and it cites the pilot prepare report by `artifact_ref` (logical name + sha256);
  - `prepare_report.json` lists every cohort slide with status ok and an `extraction_id`, with repo-relative paths only, and `cohort_extractions_v1.json` plus its `.sha256` exist;
  - Phase 6 `qc_final_v1.json` is `complete` after any replacement;
  - SUMMARY Key numbers are updated.

### 07-02: `run_cv.py` (inner early-stopping split, OOF export), pilot G lr grid, V0 site-preserved CV, calibration, bias checks
- **Objective:** A pre-registered, reproducible V0 site-preserved 5×3 CV with calibration and bias checks, labelled "model-selection estimate", plus the reusable per-unit interface for Phase 9.
- **Requirements:** BAS-02, BAS-03.
- **Wave:** 2. **depends_on:** 07-01, 05-01 (`make_cv_split`, `SITE_CV_5X3`, `write_cv_split`/`load_cv_split`/`cv_split_canonical_bytes`, `CVConfig.from_protocol_cv`), 05-02 (checkpoint 1.1, multi-part `resolve_bags` with extraction pins), 05-03 (trainer logits/history, `run_training` seam + `TrainingContext` in `runner.py`), 05-04 (evaluation library, stats incl. `monte_carlo_p_value`, run manifest, test lock + `TestLock.from_cv_split_dict`, `gpu_session`, `eval_protocol.yaml` template + `protocol.py`).
- **Files:**
  - Create:
    - `src/ai/wsi_ai/evaluation/{cv_analysis,bias}.py`, `src/ai/wsi_ai/tasks/cv_freeze.py`;
    - `experiments/{freeze_cv_split,run_cv,analyze_cv}.py`, `experiments/configs/tcga_nsclc_v0_cv.yaml`;
    - `experiments/configs/tcga_nsclc_shared_hparams.yaml` (written by `--record-pilot-g`);
    - `src/ai/tests/{test_cv_runner,test_eval_protocol,test_cv_freeze,test_cv_analysis,test_bias_checks}.py`, `experiments/tests/test_run_cv.py`. `test_training_runner.py` is Phase 5's file (05-03) and is not re-created.
  - Modify:
    - `src/ai/wsi_ai/training/runner.py` (created by 05-03; add `CVContext`, `CVUnitSpec`, `CVUnitResult`, `run_cv_unit` only);
    - `src/ai/wsi_ai/evaluation/protocol.py` (created by 05-04; add `check_amendment`, `record_pilot_g`);
    - `experiments/train_mil.py` (D-03d guard only);
    - `experiments/configs/eval_protocol.yaml` (v1, then v2).
  - Not modified (Phase 5 delivers them; R-41): `training/{trainer,bag_dataset}.py` (logits, lr/timing history, extraction pins), `evaluation/stats.py` (`corrected_cv_mean_ci`, `monte_carlo_p_value`), `runtime/{paths,gpu_lease}.py`, and any CV serialiser.
- **Tasks:**
  1. `CVContext(TrainingContext)`, `CVUnitSpec`, `CVUnitResult` and `run_cv_unit` (D-15/D-16) over Phase 5 `run_training`, with the D-03(c) guard, a caller-held lease, and `patient_key` OOF rows. There are no trainer or bag edits. Verify: `test_cv_runner.py`, and Phase 5's `test_training_runner.py` / `test_training.py` stay green.
  2. `protocol.py` additions (D-11/D-12), including the shared-hparams writer. Verify with unit tests.
  3. `cv_freeze.py` + `freeze_cv_split.py` (D-13): one `make_cv_split` call, Phase 5 I/O only, and the `sensitivity` hook for Phase 9. Verify with a synthetic site cohort.
  4. `run_cv.py` (D-17..D-19) with the D-03 lock (key `test_set_sha256`), one `gpu_session` per invocation, the run-dir scan and the `train_mil.py` deny-by-default guard. Verify with synthetic end-to-end tests.
  5. `cv_analysis.py`, `bias.py`, `analyze_cv.py` and the REPORT.md generator (D-20..D-27). Verify with hand-computed and planted-signal tests.
  6. **User:** freeze and commit protocol v1. Then run `freeze_cv_split.py` on the real cohort, pin its sha in `tcga_nsclc_v0_cv.yaml`, and commit the config. Verify that the assertions pass and `--verify` exits 0.
  7. **User-approved:** the real pilot G, then `--record-pilot-g`. The user commits v2 and `tcga_nsclc_shared_hparams.yaml`. Verify `pilot_g.json`, that `check_amendment == []`, and that the shared lr equals v2's.
  8. **User-approved:** the real V0 CV (15 units), then `analyze_cv.py`. Verify that every D-17 file exists, `test_access_count == 0` and `test_ids_absent == true`.
- **Tests:**
  - `test_cv_runner.py` (XR-03). The logits, history, extraction-pin and task-sanitisation tests are **Phase 5's** (`test_trainer_scheduler.py`, `test_multipart_bags.py`, `test_training_runner.py`) and are not duplicated here:
    - `::test_cv_context_is_training_context_and_model_config_aliases_overrides`: `issubclass(CVContext, TrainingContext)`; `ctx.model_config is ctx.model_overrides`; `CVContext(model_config=…)` → `TypeError`; the only added fields are `cfg`, `test_ids`, `test_policy` and `lease`;
    - `::test_run_cv_unit_goes_through_phase5_run_training` (synthetic 2-site bags). A spy wraps Phase 5 `run_training` and shows:
      - it is called exactly once per unit, with `val_ids == spec.inner_val_ids` and `eval_sets` keys `{train, inner_val, outer_val}`;
      - the effective `contract.model_config == {in_dim, num_classes, **model_overrides}`;
      - OOF logits equal `predictions["outer_val"]` logits;
      - the report history has `lr`;
      - `ctx.extraction_ids` reaches `resolve_bags` (a newer non-pinned cache is ignored);
    - `::test_run_cv_unit_refuses_test_ids_when_locked` (D-03(c); `TestAccessRefused` before `run_training` is called);
    - `::test_run_cv_unit_uses_caller_lease_never_acquires` (a spy lease records no `acquire`/`release` inside the unit; a CUDA device with `ctx.lease=None` → `GpuLeaseConfigError`);
    - `::test_unit_seed_rule`;
    - `::test_prediction_rows_carry_patient_key_not_patient_id`.
  - `test_eval_protocol.py`:
    - `::test_frozen_v1_required_keys` (including the Phase 5 `cv` keys, `cv.sensitivity`, `test.lock_key` and `training_defaults_sha256`; `CVConfig.from_protocol_cv(v1["cv"]) == SITE_CV_5X3`, and with `sensitivity=True` == `PATIENT_SENSITIVITY_CV_5X3`);
    - `::test_check_amendment_allows_only_shared_hparams`;
    - `::test_record_pilot_g_writes_v2_with_from_sha_and_split_sha`;
    - `::test_record_pilot_g_writes_matching_shared_hparams_yaml`;
    - `::test_training_defaults_sha_mismatch_detected`.
  - `test_cv_freeze.py` (XR-02). A 5-fold fixture has the Phase 6 shape: 10 dev sites × 6 patients (3 + 3), 2 whole test sites, and a CSV `fold` column with 2 sites per fold for repeat 0 only:
    - `::test_single_make_cv_split_call_r41_shape`: a spy on `make_cv_split` sees exactly **one** call, whose config `== SITE_CV_5X3` (the R-41 literal) and whose dataset includes the test rows. The result has 15 outer folds, one refit split, repeat seeds 1337/1338/1339, `fold_source` `column:fold` for r = 0, and one `test.slide_ids_sha256` equal to `test_set_sha256(<split == test ids>)`;
    - `::test_freeze_verify_byte_identical_via_phase5_bytes`: the written file equals `cv_split_canonical_bytes(...)`. `--verify` in a fresh subprocess exits 0. A one-byte edit → exit 3. `cv_freeze.py` source contains no `json.dump`, so there is no own serialiser;
    - `::test_extensions_stored_under_extra_only`: `cohort_id`, `label_csv_sha256`, `eval_protocol_sha256`, `cohort_extractions_sha256`, `repeat_index_base` and `extraction_ids` sit under `extra`, and the top-level keys equal Phase 5's schema;
    - `::test_refit_split_comes_from_the_same_call` (`split.refit` is Phase 5's `RefitSplit`, seed 1337, patient-grouped; Phase 7 builds none);
    - `::test_protocol_cv_drift_exit_2` (a frozen protocol whose `cv` block differs from `SITE_CV_5X3` → exit 2);
    - `::test_sensitivity_hook_uses_patient_config_same_test_hash` (`sensitivity=True` → one call with `PATIENT_SENSITIVITY_CV_5X3`; the same `test.slide_ids_sha256` as the primary);
    - `::test_assertions_detect_site_leak_test_in_fold_and_imbalance`;
    - `::test_split_file_has_patient_keys_not_patient_ids`.
  - `test_cv_analysis.py`:
    - `::test_corrected_cv_mean_ci_hand_computed` (J = 15, ratio 0.25 → factor 0.31667);
    - `::test_oof_each_dev_slide_once_per_repeat`;
    - `::test_temperature_recovers_planted_T`: labels are drawn from softmax(z / 2.5) and T is fitted on z, giving T = 2.5 ± 0.2;
    - `::test_crossfit_uses_only_other_folds`;
    - `::test_pooled_bootstrap_class_stratified_seeded` (delegates to Phase 5 `stats`; the result equals a direct call);
    - `::test_summary_label_and_synthetic_banner`;
    - `::test_modules_import_without_torch` (subprocess over `cv_analysis`, `bias`, `protocol`, `cv_freeze`, `cohort_batch`, `model_card`, `inference.results`).
  - `test_bias_checks.py`:
    - `::test_site_probe_detects_planted_site_offset` (balanced accuracy ≫ chance, p < 0.05);
    - `::test_site_probe_null_near_chance`;
    - `::test_site_confounder_baseline_half_per_fold` (per fold 0.5 or undefined; pooled only reported);
    - `::test_stratified_metrics_single_class_undefined_reason`;
    - `::test_acquisition_metadata_from_slides_qc_mismatch_warns`.
  - `test_run_cv.py`. The synthetic cohort has 8 sites × 6 patients (3 LUAD + 3 LUSC per site, one slide each):
    - 2 whole sites are test (12 patients, `split=test`, empty `fold`) and 6 sites are dev (36 patients);
    - the CSV `fold` column puts 2 dev sites in each of 3 folds, so every fold has 12 patients and |LUAD − LUSC| = 0;
    - 2 repeats: repeat 0 from the column, repeat 1 generated with seed 1338. The synthetic protocol's `cv` block is the reduced `dataclasses.replace(SITE_CV_5X3, n_folds=3, n_repeats=2, fold_columns=("fold", None))` allowed for SYNTHETIC-TESTED runs (D-13);
    - 4 epochs, cpu, lease off.
    - Tests:
      - `::test_freeze_split_disjoint_pins_extractions_refuses_overwrite`;
      - `::test_run_cv_end_to_end_synthetic`: the D-17 files exist, with no split copy in the run dir; `run_manifest.inputs` holds the split sha; OOF rows = n_dev × repeats, with `patient_key` and no `patient_id`; no test slide_id or patient_key appears anywhere in the run dir; honesty is SYNTHETIC-TESTED; T > 0;
      - `::test_pilot_g_rule_and_record_v2`;
      - `::test_cv_refuses_v1_protocol_or_bad_amendment` (exit 2/3);
      - `::test_run_cv_refuses_test_in_eval_sets` (exit 4);
      - `::test_train_mil_refuses_locked_test_policy` (exit 4);
      - `::test_train_mil_refuses_real_cohort_test_by_default` (a CSV with `split=test` rows and no `test_policy` key → exit 4; no run dir is created);
      - `::test_resume_skips_completed_units`;
      - `::test_v0_config_training_matches_paper_defaults`;
      - `::test_missing_features_exit_6`;
      - `::test_lease_off_requires_cpu_device` (exit 2);
      - `::test_run_dir_outside_runs_root_refused` (exit 2);
      - `::test_preflight_lock_key_is_test_set_sha256` (XR-01):
        - preflight prints `<eval_locks_dir>/<task>/<test.slide_ids_sha256>.json` and `access_count=0`;
        - re-freezing with a different repeat-1 seed (dev folds changed) into a new file, or re-serialising the same split with another key order, changes the file sha, but the printed lock path and count stay identical;
        - after a Phase 5 `TestLock.acquire` on that key in the test, both variants read count 1;
        - no lock file is named after a `cv_split_sha256`, and a planted legacy-named file → preflight exit 3;
      - `::test_run_cv_gpu_busy_exit_5_distinct_from_missing_features_exit_6` (XR-12): a held Phase 5 lease with `training.device: cuda` (the lease helpers are monkeypatched, so no GPU is needed) → exit 5 with stderr `{"error": "gpu_busy"}` and no unit trained on CPU; a missing pinned cache → exit 6 with `{"error": "missing_features"}`;
      - `::test_run_cv_holds_one_lease_per_invocation` (the lease is acquired once for 2 units, `update_holder` is called after each unit, and it is released at exit).
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --preflight`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --protocol experiments/configs/eval_protocol.yaml --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json --out data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`, then the same with `--verify`.
  - Then `--check-protocol`, `--pilot-g`, `--record-pilot-g experiments/runs/<pilot_run>`, the full run, and `src/backend/.venv/bin/python experiments/analyze_cv.py --run experiments/runs/<cv_run> --qc-csv data/raw/tcga_nsclc/qc/slides_qc.csv`.
- **Done when:**
  - the V0 CV run dir is complete;
  - REPORT.md shows the corrected-CI headline, the pooled-OOF CIs, calibration before and after (cross-fitted), probes, baselines and strata, all labelled, with the test accessed 0 times;
  - protocol v2 and `tcga_nsclc_shared_hparams.yaml` are committed; the split sha is pinned.

### 07-03: V0 refit + `register_model.py` model card + app verification on real slides
- **Objective:** A registered, calibrated TRAINED-ON-REAL V0, visible in the app, with an honest model card bound to its weights sha. It is the checkpoint Phase 16 will test.
- **Requirements:** BAS-04.
- **Wave:** 3. **depends_on:**
  - 07-02 and 07-01;
  - 05-02 (checkpoint 1.1, `build_model`), 05-04 (calibration, run manifest);
  - 06-01 (`public_dataset_summary`, `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION`, redaction), and the 06 plan that lands `wsi_ai.privacy`.
- **Files:**
  - Create:
    - `src/ai/wsi_ai/models/model_card.py` (created here only; Phase 10 consumes it), `experiments/refit_model.py`;
    - `src/ai/tests/fixtures/confidence_format_cases.json` (the D-37 shared case file; consumed by Phases 10, 13, 15, 17);
    - `src/ai/tests/test_model_card.py`, `src/ai/tests/test_confidence_format.py`, `experiments/tests/test_refit_register.py`, `src/backend/tests/test_phase7_real_tcga.py`;
    - `docs/phase7-report.md`.
  - Modify:
    - `experiments/register_model.py`;
    - `src/ai/wsi_ai/training/runner.py` (add `run_refit` next to 07-02's `run_cv_unit`);
    - `src/ai/wsi_ai/inference/{pipeline,predictor,results}.py` (`model_confidence` and `format_confidence_percent` go in `results.py`), `src/ai/tests/test_inference.py`;
    - `src/backend/app/schemas/analysis.py`, `src/backend/app/services/analysis_service.py`, `src/backend/tests/test_analysis_api.py`;
    - `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `AnalysisPanel.test.tsx`;
    - the D-36 docs.
- **Tasks:**
  **Order (reconciled 2026-09-29).** Code tasks 1–6 run on synthetic fixtures and complete **before** the real refit (task 7). Tasks 1–2 form the partial-plan gate that 10-01 **hard-depends** on: `model_card.py`, `model_confidence`, `format_confidence_percent` and `src/ai/tests/fixtures/confidence_format_cases.json`. Phase 10 creates none of this Phase 7 code.
  1. **Create** `model_card.py` (D-30), with the D-30 names. Verify with unit tests.
  2. **Create** the predictor and pipeline calibrated fields, `model_confidence` (D-32), `format_confidence_percent` and the shared case file (D-37, R-44). This plan **owns** all of them, and Phases 10, 13, 15 and 17 consume them. Verify with inference tests and `test_confidence_format.py`.
  3. Backend (D-33). Verify with the backend tests and the import guard.
  4. Frontend (D-34). Verify with vitest and `tsc`.
  5. `register_model.py` (D-31). Verify with the synthetic registration tests; the existing test stays green.
  6. `refit_model.py` and `run_refit` (D-28/D-29). Verify with a synthetic refit test.
  7. **User-approved:** the real refit → register with `--cv-run --refit-run` → `test_phase7_real_tcga.py` → the manual app check (D-35).
  8. Docs and ADRs (D-36).
- **Tests:**
  - `test_model_card.py`:
    - `::test_trained_card_requires_cv_calibration_refit`;
    - `::test_held_out_text_when_no_access`;
    - `::test_evaluated_status_requires_access`;
    - `::test_card_privacy_scan_rejects_paths_barcodes_uuids_internal_ids_allows_ack_urls`;
    - `::test_synthetic_card_honesty_level`;
    - `::test_card_weights_sha_must_equal_contract`;
    - `::test_load_model_card_none_when_missing_invalid_or_stale_sha`;
    - `::test_load_model_card_ignores_unknown_keys`.
  - `test_inference.py`:
    - `::test_calibrated_probabilities_when_contract_has_temperature`: T = 2 → equals softmax(logits/2); argmax unchanged; no `calibrated` key; `inference_id` equals `compute_inference_id(...)` with pipeline "1.0.0";
    - `::test_no_calibration_keys_without_temperature` (`calibration` and `calibrated_class_probabilities` are null);
    - `::test_model_confidence_helper_calibrated_raw_and_legacy` (calibrated → (cal[pred], True); none or legacy → (raw[pred], False)).
  - `test_confidence_format.py` (XR-11, R-44):
    - `::test_shared_case_file_en_vi` (parametrised over every case in `fixtures/confidence_format_cases.json`: `format_confidence_percent(v, "en") == en` and `(v, "vi") == vi`, including 0.874 → "87.4%"/"87,4%", 0, 1, 0.8745, 0.9995, 0.00049, 0.05, 0.0005);
    - `::test_exact_binary_rounding_traps` (0.0015 → "0.2%", 0.6785 → "67.8%", 0.8755 → "87.5%"; the test also shows that `Decimal(str(v))` would give 67.9/87.6, so the rule is the exact-binary one);
    - `::test_negative_zero_and_trailing_zero` (-0.0 → "0.0%"; 0.05 → "5.0%");
    - `::test_rejects_nan_inf_out_of_range_bool_bad_lang` (`ValueError`);
    - `::test_case_file_schema` (`schema == "confidence-format-cases/1.0"`; the `rule` header states exact-binary ROUND_HALF_UP; each case has `value`, `en`, `vi` and `why`; values are unique; the mandatory rows 0.874, 0, 1, 0.6785, 0.8755 and −0 are present, R-44);
    - `::test_formatter_stdlib_only` (a subprocess imports `wsi_ai.inference.results` and no torch is imported; an AST check shows the function body uses only `decimal` and builtins).
  - `test_refit_register.py`:
    - `::test_refit_register_synthetic_writes_card` (format "1.1"; `calibration.temperature` equals the CV T; held-out status `not_yet_evaluated`; card `weights_sha256` equals the contract's);
    - `::test_register_trained_requires_runs` (exit 7);
    - `::test_register_shortcut_review_required` (exit 8);
    - `::test_register_refuses_fold_checkpoint` (exit 7);
    - `::test_refit_run_dir_must_be_inside_runs_root` (`--run-dir` as Phase 9 D-35 uses it; outside → exit 2).
  - `test_analysis_api.py` (tmp dirs only):
    - `::test_models_list_exposes_card_summary`;
    - `::test_inference_result_passes_calibration_fields_without_calibrated_key`;
    - the existing `test_api_process_does_not_import_torch` (`:178-196`) stays green.
  - `AnalysisPanel.test.tsx`:
    - `it("shows temperature-calibrated model confidence, scope and held-out-not-evaluated line")`;
    - `it("tags uncalibrated softmax when no calibration is present")`;
    - `it("modelConfidence prefers calibrated probabilities and flags raw ones")`.
  - `test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` (skip-guarded).
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/refit_model.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --cv-run experiments/runs/<cv_run>`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/register_model.py --checkpoint experiments/runs/<refit_run>/checkpoint/tcga_nsclc_v0_abmil_resnet50trunc_v1 --models-dir data/models/checkpoints --cv-run experiments/runs/<cv_run> --refit-run experiments/runs/<refit_run>`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest tests/test_phase7_real_tcga.py -rs`
- **Done when:**
  - `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/` holds `checkpoint.json` (1.1, calibration, training.cv/refit), `model_weights.pt`, and `model_card.json` whose `weights_sha256` equals the contract's;
  - the real test passes without skipping;
  - the AnalysisPanel shows the calibrated prediction and "Held-out test: not yet evaluated";
  - TODO no longer lists the Phase 3 blocker.
  - `format_confidence_percent` and `src/ai/tests/fixtures/confidence_format_cases.json` exist, and `test_confidence_format.py` is green.
  - Phase 10 may consume the card schema once this plan lands. Phases 10, 13, 15 and 17 consume the D-37 formatter and case file (the exported interface).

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
| P2 | lr grid {1e-4, 5e-4}, chosen on V0 repeat index 0 (R-11's "repeat 1") with a pre-registered tie-break. EVALUATION §3.10 planned V0+V4, but V4 does not exist until Phase 9, and choosing on the baseline avoids tuning toward H1/H3 | The paper's lr/bs are inconsistent |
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
- `.planning/research/SUMMARY.md`: R-02, R-06, R-08, R-09, R-10, R-11, R-23, R-24; the cross-phase interface decisions R-25 (paths), R-26 (GPU order), R-27 (`patient_key`), R-28 (privacy scan), R-29 (tested = registered), R-30 (model confidence), R-36 (one stats implementation), R-37 (per-plan waves), R-39 (acknowledgement source), R-40 (test isolation); the contract reconciliation R-41 (Phase 5 contracts authoritative: lock key, one CV call, `CVContext(TrainingContext)`, shared exit codes), R-42 (paths), R-43 (committed JSON: role labels + aggregates) and R-44 (confidence formatter, owned by 07-03); and "Key numbers".
- `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md`, `findings.json` (XR-01, XR-02, XR-03, XR-09, XR-11, XR-12) and `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-REVIEWS.md`.
- `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md` "Consumer contract (resolved 2026-09-29)" in the exit checklist: the owner names this phase uses.
- `.planning/ROADMAP.md`: §Phase 7, plus §Phases 4, 5 and 6 (plan IDs for `depends_on`) and §Phases 8, 9, 10 and 16 for the interfaces.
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
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md`: D-24 (test split), D-25 (fold column = repeat 0; repeats 1–2 seeds 1338/1339), D-28 (label CSV), D-31 (task YAML), D-32 (`public_dataset_summary`), D-43 (`slides_qc.csv`), D-44 (manual review), D-46 (failure intake, `add-failure`, `PREPARE_FAILURE_REASONS`), D-47 (replacement), D-48 (QC loop), D-49 (redaction).
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md`: D-38 (`--extractions-in`, `--split-file`), D-39, D-42 (`cohort_batch` extensions).
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md`: D-02 (preflight inputs), D-10, D-12..D-17, D-20..D-29, D-35..D-37 (refit set with the registered V0, card 1.1).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` (confidence read from `result.json`; switches to `model_confidence`, and to `format_confidence_percent` for display, R-44).
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md` (TS `formatPercent` asserted against the D-37 case file; 10-01 hard-depends on 07-03 tasks 1–2), `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` (`format_percent` delegates to D-37), `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` (C5 reads the D-37 case file).
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: the GpuLease API table (`read_holder`, sidecar) and D-15 (the yield hook).
- `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md`: the frozen access set (registered V0), the card update (D-33/D-34), and the test lock keyed by `test_set_sha256` = `test.slide_ids_sha256` (R-41; `cv_split_sha256` is provenance only).

### Created by earlier phases (must exist before the real tasks)
- **Phase 4:** the `.gitignore` `data/*` rule (it also covers `data/splits/`), `PatchExtractionConfig.mpp_tolerance` and the cap error, and the `experiments/benchmarks/*` SPK-04 JSON.
- **Phase 5:**
  - `.planning/phases/05-*/05-CONTEXT.md`;
  - `experiments/configs/{eval_protocol.yaml, train_paper_defaults.yaml}`;
  - `src/ai/wsi_ai/runtime/{gpu_lease,paths}.py`;
  - `src/ai/wsi_ai/evaluation/{calibration,uncertainty,stats,protocol,run_manifest,test_lock}.py` (names per 05-CONTEXT, authoritative per R-41);
  - `src/ai/wsi_ai/training/runner.py` (`TrainingContext`, `run_training`) and `src/ai/wsi_ai/runtime/gpu_session.py`;
  - `experiments/tests/conftest.py` (`_isolate_wsi_env`, extended by 07-01);
  - `wsi_ai.tasks.labels.patient_key`, first-class `site_id` / `fold`;
  - `wsi_ai.models.build_model`.
- **Phase 6:**
  - `src/ai/wsi_ai/datasets/` (incl. `tcga_nsclc.{PREPARE_FAILURE_REASONS, public_dataset_summary, TCGA_ACKNOWLEDGEMENT, GDC_CITATION}`), `src/ai/wsi_ai/privacy.py`;
  - `experiments/datasets/tcga_nsclc/{build_selection,download,qc_slides}.py`;
  - `experiments/configs/tcga_nsclc_luad_lusc.yaml`;
  - `data/raw/tcga_nsclc/{labels,qc,manifest,slides}/`;
  - `docs/dataset-tcga-nsclc.md`.

### Code read for this context
- `experiments/{prepare_features,train_mil,register_model}.py`, `experiments/configs/train_abmil.yaml`, `experiments/tests/test_experiment_scripts.py`.
- `src/ai/wsi_ai/training/{trainer,bag_dataset}.py`, `models/{checkpoint,model_registry}.py`, `inference/{pipeline,predictor,results}.py`, `tasks/{splits,task_config,labels}.py`, `features/{extractor,feature_store}.py`, `evaluation/metrics.py`, `runtime/device.py`, `slide_identity.py`.
- `src/backend/app/services/{analysis_service,slide_registry}.py`, `app/schemas/analysis.py`, `app/core/config.py`, `tests/{test_analysis_api,test_phase3_real_svs}.py`.
- `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `services/api.ts`, `tests/browser/global.setup.ts`.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`prepare_manifest`** (`experiments/prepare_features.py:53-83`): idempotent create-or-reuse keyed by the deterministic `extraction_id` (`:70`). Other structure:
  - `--data-dir` / `--processed-dir` / `--weights-dir` are `required=True` and CWD-relative today (`:87-89`). D-05 gives them defaults from `wsi_ai.runtime.paths`;
  - the dataset is loaded with `require_files=True` (`:109`). D-07 moves to per-slide pre-checks;
  - `resolve_device` runs before the encoder load (`:127`), and the CPU-fallback NOTE is at `:128-129`. D-06 moves both after the lease steps;
  - the encoder is loaded once (`:130`);
  - the per-slide try/except loop is at `:134-154`, and the zero-patch check at `:142-143` (becomes `--min-patches`, default 1);
  - the summary is built at `:156-168`, with exit 1 on failures at `:173`.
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
  - `_stratified_group_split` (`tasks/splits.py:140-196`) and `assert_no_group_leakage` (`:104-120`); Phase 5's `make_cv_split` builds on them.
- **Checkpoints:**
  - `save_checkpoint` (`models/checkpoint.py:235-260`) publishes atomically and records `weights_sha256` (`:79`, set at `:250`, verified at `:279-280`). The card binds to that sha (R-29);
  - `CheckpointContract.from_dict` ignores unknown keys (`:105-116`).
- **Inference and features:**
  - `Prediction.logits` (`inference/predictor.py:27-36,81-89`);
  - `inference/results.py` is torch-free (`:1-25`) and hosts `model_confidence` (D-32);
  - `FeatureCacheEntry.load_embeddings` (`features/feature_store.py:133-137`, h5py, torch-free);
  - `_FileLock` (`:259`), which Phase 5's GpuLease reuses.
- **Synthetic fixtures:** `synthetic_cache()` and the fixture at `experiments/tests/test_experiment_scripts.py:37-85` are the template for the synthetic site cohorts. Add `split`, `site_id` and `fold`; the existing fixture has no split column, which keeps the D-03d guard inactive for it.

### Established Patterns
- **One implementation:** algorithms live in `wsi_ai`; `experiments/` holds thin argparse CLIs tested through subprocess (`test_experiment_scripts.py:32-34`). The API imports torch-free modules only, guarded by `src/backend/tests/test_analysis_api.py:178-196`.
- **IDs, not paths:**
  - the checkpoint stores the manifest basename (`train_mil.py:190`), asserted at `test_experiment_scripts.py:107`;
  - `TaskConfig.to_dict()` currently drops `extra` (`tasks/task_config.py:79-92`; filled at `:136`), which Phase 5 fixes;
  - `slide_id = "slide_" + sha256(relative path)[:16]` (`slide_identity.py:7,23-29`). It matches R-28's `INTERNAL_ID`, so it stays out of committed and public JSON (pilot JSON, model card, API text), and experiment outputs add `patient_key` (R-27).
- **Honest unavailable states:**
  - `MODEL_UNAVAILABLE_MESSAGE` (`models/model_registry.py:32`);
  - synthetic checkpoints are hidden unless `allow_synthetic` (`:69`, `:92-93`);
  - `register_model.py` refuses synthetic checkpoints (`:35-37`, exit 2) and never overwrites (`:41-44`, exit 3).
- **Additive schema evolution:** `_result_fields` filters unknown keys (`analysis_service.py:386-387`). `InferenceResult` fields are required unless given defaults (`schemas/analysis.py:134-161`).
- **Test isolation:**
  - real-data tests skip when artifacts are absent (`test_phase3_real_svs.py:29-35`), and that test uses an empty tmp models dir (`:42`);
  - backend fixtures use a tmp `models_dir` (`conftest.py:71`, `test_analysis_api.py:58`);
  - Playwright uses its own `WSI_MODELS_DIR` (`tests/browser/global.setup.ts:52`) and expects "Model unavailable" (`viewer.spec.ts:67-68`). Registering V0 therefore changes no existing test;
  - Phase 7 tests follow R-40: every data dir is tmp, and D-35 copies its inputs into tmp.

### Integration Points
- **`experiments/train_mil.py`:**
  - the D-03d deny-by-default guard goes right after the dataset load, before the run dir is created (`:98-101`);
  - the single split (`:103-109`), test resolution (`:136-139`) and test evaluation (`:175-182`) are otherwise unchanged for synthetic fixtures;
  - the contract 1.0 build (`:185-212`) becomes 1.1 through Phase 5.
- **`runtime/device.py`:** `resolve_device` (`:54-88`) calls `torch.cuda.get_device_properties` (`:70-71`), which initialises CUDA. It must run only after the lease, the Ollama unload and the headroom check (R-26).
- **`tasks/labels.py:164-172`:** with `data_dir`, a slide_id mismatch or (with `require_files`) a missing file rejects the whole dataset. That is why D-07 loads with `data_dir=None, require_files=False`.
- **`inference/pipeline.py:151-188`:** after `predictor.predict` (`:151`), add the two D-32 keys next to `class_probabilities` (`:176`). `inference_id` (`:136`) and the pipeline version (`results.py:25`, used at `:185`) stay unchanged.
- **Backend:**
  - `analysis_service.py:119-137` (`list_models`) fills the card fields;
  - `:270-291` (encoder sha check against `encoder_weights_dir`, plus `compute_inference_id`) is unchanged, because the 1.1 `encoder == encoders[0]`. D-35 therefore needs a real (symlinked) encoder dir;
  - `analysis_status` (`:346-361`) embeds `list_models()` at `:354`.
- **Schemas and TS types:** `schemas/analysis.py:60-72, 134-161` and `src/frontend/src/services/api.ts:278-291, 333-361` get the optional fields, with no `calibrated` field (R-30).
- **`AnalysisPanel.tsx`:**
  - `encoders[0]` at `:83` (Phase 8 D-35 replaces it);
  - default model `availableModels[0]` at `:89` (registry order is sorted, `model_registry.py:59`);
  - results matched by model + extraction at `:99-102`;
  - model select `:244-255` and synthetic warning `:256-260`;
  - `PredictionView` `:322-369`, probabilities `:329-340`, provenance `:349-350`, disclaimer `:366`.
- **Slide discovery** walks `data/raw` (`services/slide_registry.py:77`). `display_name=path.stem` (`:125`) is redacted by Phase 6 D-49; D-35 asserts this.
- **Ignore rules and settings:**
  - `.gitignore:225-232` covers `data/processed/`, `data/models/`, `data/jobs/` and `experiments/runs/`. Phase 4's `data/*` covers `data/cache/`, `data/splits/` and `data/eval_locks/`;
  - `experiments/benchmarks/` is committed;
  - settings (`WSI_` prefix): `models_dir` defaults to `../../data/models/checkpoints` (`app/core/config.py:53`) and `jobs_dir` to `../../data/jobs` (`:57`), relative to `src/backend`. R-25's helper resolves the same `gpu.lock` from any CWD, and Phase 5 tests the equality. No new `WSI_*` key is needed.

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| The test set is evaluated through the legacy `train_mil.py` path (`:136-139,175-182`) | Protocol violation; biased Phase 16 | D-03: deny by default for any dataset with test rows or a declared cohort; locked policy; dev-only filter before `resolve_bags`; `TestAccessRefused`; post-run id scan | `test_train_mil_refuses_real_cohort_test_by_default`, `test_run_cv_refuses_test_in_eval_sets`, `test_ids_absent` |
| CWD-relative lock or data paths (for example a run from `src/backend`) | Two GPU users do not exclude each other; data created under `src/` | R-25: every path via `wsi_ai.runtime.paths`, no `--jobs-dir`, relative args against the repo root, preflight prints and asserts the lock path | `test_paths_independent_of_cwd_and_preflight_lock_path`, preflight |
| CUDA initialised before the lease and Ollama unload | VRAM contention with a loaded LLM; OOM | R-26 order; lease decision from the device string + `is_available()`; `off` only with cpu | `test_lease_and_unload_precede_device_resolution`, `test_gpu_lease_off_requires_device_cpu` |
| Informal app predictions on test-institution slides | Peeking at the test | D-04 rule in README and DEV_GUIDE; the real test uses dev slides; Phase 16 preflight scans for such results | Review; `test_phase7_real_tcga.py` slide choice |
| A newer app-made cache (ROI, other mask) is picked instead of the batch cache | Wrong bags; Phase 8/9 misalignment | D-09 `cohort_extractions_v1.json` pins plus the D-15 filter | `test_resolve_bags_extraction_pin_skips_other_caches` |
| HDF5 re-reads dominate epoch time (full-bag read, `bag_dataset.py:160`) | V0 CV takes days; the Phase 9 budget is unknown | Pilot G measures `load_share` and projects hours; Discretion I/O options; `--resume` | `pilot_g.json` |
| RAM pressure (4–5 GiB free) with 40× reads and 4 workers | OOM or swap | Pilot peak RSS; 4 workers only if RSS < 3 GiB | Pilot JSON `peak_rss_bytes_max` |
| Slide failures (J2K decode, cap reached, MPP outside tolerance, < 50 patches) | Missing bags; class/site-biased losses | D-07 per-slide codes; Phase 6 same-stratum replacement via `add-failure` before the freeze; no `skip` in real runs | `prepare_report.failed`; `qc_final_v1.json` |
| Phase 5's generated site-grouped repeats cannot meet the balance assertions | The split freeze fails | Exit 3 with the violated assertion; the fix goes into Phase 5's splitter, not a Phase 7 copy | `freeze_cv_split.py` exit 3; `test_assertions_detect_site_leak_test_in_fold_and_imbalance` |
| Scanner, date or magnification confounding inflates CV despite site-preserved folds | Over-optimistic estimate | D-23..D-26 probes, baselines and strata; the > 0.95 trigger blocks registration | `bias/*.json` flags; register exit 8 |
| Noisy early stopping on a ≈14-patient inner split | High unit variance | Pre-registered patience 5; best_epoch distribution reported; corrected CI | `cv/summary.json` |
| T fitted on the fold models and transferred to the refit | Mis-calibrated deployed probabilities | Documented approximation; cross-fitted after-T; Phase 16 measures test ECE | `temperature.json` transfer_note |
| Protocol or training defaults edited after the freeze, or the amendment does more than record the lr | Pre-registration broken; Phase 9 pairing broken | D-12 `check_amendment`, `training_defaults_sha256`, git-clean checks (pilot G too), exit 2/3 | `test_cv_refuses_v1_protocol_or_bad_amendment`, `test_training_defaults_sha_mismatch_detected` |
| The tested V0 differs from the registered V0, or a card carries another checkpoint's metrics | EVALUATION §3.3 broken | R-29: Phase 9 references the registered V0 by sha; the card holds the full `weights_sha256`; `load_model_card` hides a stale card; Phase 16 updates only on a sha match | `test_card_weights_sha_must_equal_contract`, `test_load_model_card_none_when_missing_invalid_or_stale_sha` |
| `calibrated` flags drift between producers and consumers | V4 shown as uncalibrated, or the reverse | R-30: no `calibrated` key anywhere; one helper `model_confidence()` plus its TS mirror | `test_model_confidence_helper_calibrated_raw_and_legacy`, vitest |
| Phase 5/6 names differ from those assumed | Plans fail at import | Names verified against 05-CONTEXT (R-41 owner); `--preflight`; adapt names, not semantics | Preflight exit 2 |
| The held-out lock is read under the split-file sha, so a preflight reads 0 from the wrong file | Test-once invariant defeated | Key = `test.slide_ids_sha256` via `TestLock.from_cv_split_dict`; `cv_split_sha256` is provenance only; a legacy-named lock → exit 3 (D-03(f), R-41) | `test_preflight_lock_key_is_test_set_sha256` |
| Per-repeat `make_cv_split` calls, old `CVConfig` names, or a Phase 7 serialiser | TypeError; stray repeat sets; pinned hashes differ from Phase 9/16 readers | One call with `SITE_CV_5X3`; Phase 5 `write_cv_split`/`load_cv_split`/`cv_split_canonical_bytes`; extensions under `extra` (D-13) | `test_single_make_cv_split_call_r41_shape`, `test_freeze_verify_byte_identical_via_phase5_bytes` |
| A second runner, or a context that is not a `TrainingContext` | Divergent training paths between V0 and V1–V5 | `CVContext(TrainingContext)`; `run_cv_unit`/`run_refit` wrap Phase 5 `run_training`; no trainer/bag edits (D-15) | `test_run_cv_unit_goes_through_phase5_run_training` |
| Confidence strings diverge between insight, UI and PDF | The same output shown two ways; C5 parity fails | One formatter plus a shared case file with ICU and float trap rows (D-37, R-44) | `test_confidence_format.py`; Phase 10 vitest on the same file |
| The GPU lease is held for hours during the prepare run | App jobs wait, then fail `gpu_busy` | Run overnight; CV takes the lease per unit; yielding comes in Phase 14 | Lease wait and hold times in reports |
| GPU non-determinism between pilot G and CV repeat 0 | Irreproducible folds | Deterministic flags; `reproducibility.json` flags \|Δ\| > 0.02 | `cv/reproducibility.json` |
| Laptop sleep or crash mid-run | Lost hours | Atomic per-unit outputs; `--resume`; idempotent prepare | `test_resume_skips_completed_units` |
| Calibrated confidence read as the probability of disease or its severity | Misleading UI | "Model confidence (not severity)", scope line, no severity/diagnosis/detection claims; full wording in Phase 10 | vitest text assertions |
| TCGA barcode leaks through committed JSON, run files, error text or the model card | DATA-06 violation; the class is revealed by the TSS code | `patient_key` (R-27); one `wsi_ai.privacy` scanner for the pilot JSON and the card (R-28); `redact_error`; run-dir barcode scan; D-35 check | Unit tests; `test_phase7_real_tcga.py` |

</risks>

<user_actions>
## User Actions & Approvals

1. **Blocking prerequisite: Phase 6 complete.** This means slides MD5-verified, `qc_final_v1.json` `complete`, `build_selection.py verify` exit 0, and the label CSV and YAML loading.
   - Until then only 07-01 tasks 1–2 can run. 07-02 and 07-03 start after 07-01 completes, because waves are per plan (R-37).
   - If earlier synthetic-only progress is wanted, code-only work can be split into its own plan through a ROADMAP edit. That is not done here; the plan IDs are fixed.
2. **Approve the long runs.** Stop any use of Ollama and other GPU apps beforehand; the lease and unload handle the rest. Run the commands from the repo root; paths never depend on the CWD (R-25).
   - Pilot: ≈ 10–20 min (E).
   - Full extraction: ≈ 1–3 h (E; the pilot refines it).
   - Pilot G: 10 fits. V0 CV: 15 fits. Refit: 1 fit. Fit time is UNVERIFIED; pilot G projects it.
3. **Replacements:** if a replaceable failure occurs, approve the Phase 6 replacement loop (D-07 via `qc_slides.py add-failure`; it downloads ≈ 1 GB per slide). This blocks the split freeze.
4. **Pre-registration:**
   - Review and commit `eval_protocol.yaml` v1 (D-11). *Default applied:* exactly the listed values, including `training_defaults_sha256`.
   - Commit `tcga_nsclc_v0_cv.yaml` with the split sha before pilot G.
   - After pilot G, commit v2 together with `tcga_nsclc_shared_hparams.yaml` (D-12).
   - Each commit blocks the run that follows it.
5. **Commit policy (Q-G spirit):**
   - commit `eval_protocol.yaml`, `tcga_nsclc_shared_hparams.yaml`, `tcga_nsclc_v0_cv.yaml` (including the split sha) and `experiments/benchmarks/tcga_resnet_pilot.json`;
   - keep `data/splits/**` (`cv_split_v1.json`, `cohort_extractions_v1.json` and their `.sha256`), the prepare report, runs and checkpoints git-ignored.
6. **Registration:** approve registering `tcga_nsclc_v0_abmil_resnet50trunc_v1` into `data/models/checkpoints`.
   - It becomes the V0 that Phase 16 tests (R-29), and it is never overwritten.
   - If the shortcut review triggers (mean CV AUC > 0.95), *default:* pause and report; register only with a written `--shortcut-review-note`.
7. **Manual app check** on the D-04 dev slide, with a screenshot. Never predict on test-institution slides before Phase 16. Run `test_phase7_real_tcga.py` while no CLI holds the GPU lease; otherwise it skips.
8. **No new installs, downloads (other than replacements), licences or `.env` changes.** Resnet weights are installed and scipy is declared by Phase 5.

</user_actions>

<exit_checklist>
## Exit Checklist

- **BAS-01 (R):**
  - `experiments/benchmarks/tcga_resnet_pilot.json` is committed and passes `assert_public_json` = `assert_committed_json_clean` (XR-09/R-43: rows `pilot_01..pilot_10`, no `error` text, internal ids, `patient_key` or paths; `sources` is an `artifact_ref`; key tree = `PHASE7_PILOT`; `test_pilot_benchmark_json_public` green). It has 10 dev slides with measured patches/slide, read_wait_share, patches/s, peak VRAM and RSS;
  - `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json` covers every cohort slide with status ok, a pinned `extraction_id` and lease info. Its paths are repo-relative (absolute paths only on stdout), and it passes the registry profile (`test_prepare_report_registry_profile_…` green);
  - `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` and its `.sha256` exist;
  - SUMMARY Key numbers are marked M (Phase 7);
  - `test_cohort_batch.py::*` and `test_prepare_features_batch.py::*` pass.
- **BAS-02 (I, S, R):**
  - I+S: `test_training_runner.py`, `test_eval_protocol.py`, `test_cv_freeze.py`, `test_cv_analysis.py` and `test_run_cv.py` pass.
  - R:
    - `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` exists, `--verify` exits 0, and its sha is pinned in the config and in the v2 amendment;
    - `<pilotg_run>/pilot_g.json` exists; `eval_protocol.yaml` v2 and `tcga_nsclc_shared_hparams.yaml` are committed, with `check_amendment == []`;
    - `<cv_run>/cv/fold_{0..4}_rep_{0..2}/report.json`, `oof_predictions.jsonl` (n_dev × 3 rows, with `patient_key`) and `reproducibility.json` exist, and there is no split copy in the run dir;
    - `run_manifest.json` has `test_access_count: 0`, `test_ids_absent: true` and the input shas.
- **BAS-03 (L):**
  - `<cv_run>/cv/summary.json` has the corrected-CI headline, labelled "model-selection estimate";
  - `calibration/temperature.json` and `oof_reliability.json` hold the before and cross-fitted after values;
  - `bias/{site_probe,scanner_probe,confounder_baselines,strata}.json` exist;
  - the generated `REPORT.md` has n, CI method, TRAINED-ON-REAL, "test accessed 0 times" and the limitations;
  - `test_bias_checks.py::*` passes.
- **BAS-04 (L, R):**
  - `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/` contains:
    - checkpoint 1.1 with `calibration`, `training.cv` and `training.refit`;
    - `model_card.json` with `held_out_test.text == "Held-out test: not yet evaluated"` and `model.weights_sha256 == checkpoint.json.weights_sha256`;
  - `result.json` for the D-04 slide has `calibration` and `calibrated_class_probabilities`, and no `calibrated` key; `model_confidence()` returns `(…, True)`;
  - `test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` passes without skipping;
  - the screenshot is in the 07-03 SUMMARY;
  - `test_model_card.py`, the new `test_inference.py` / `test_analysis_api.py` / `test_refit_register.py` tests and the vitest cases pass.
- **Cross-phase contracts (R-41..R-44; findings XR-01/02/03/09/11/12).** Each line is proven by the named tests:
  - **XR-01 (lock key):** `test_preflight_lock_key_is_test_set_sha256` is green: the lock path and count stay unchanged when only dev folds or serialisation change, and no lock is keyed by `cv_split_sha256`. The real CV `run_manifest.test_lock.test_set_sha256` equals `cv_split_v1.json` `test.slide_ids_sha256`, with `access_count_after == 0`.
  - **XR-02 (one call, Phase 5 I/O):**
    - `test_single_make_cv_split_call_r41_shape` (one call, 15 outer folds, one refit split, one test hash),
      `test_freeze_verify_byte_identical_via_phase5_bytes`, `test_extensions_stored_under_extra_only`,
      `test_protocol_cv_drift_exit_2` and `test_sensitivity_hook_uses_patient_config_same_test_hash` are green;
    - the real `freeze_cv_split.py --verify` exits 0;
    - `grep -n "json.dump" src/ai/wsi_ai/tasks/cv_freeze.py` is empty.
  - **XR-03 (runner):**
    - `test_cv_context_is_training_context_and_model_config_aliases_overrides`, `test_run_cv_unit_goes_through_phase5_run_training`, `test_run_cv_unit_uses_caller_lease_never_acquires` and `test_run_cv_holds_one_lease_per_invocation` are green;
    - `git diff` for 07-02/07-03 touches neither `training/{trainer,bag_dataset}.py` nor `runtime/{paths,gpu_lease}.py`.
    - **Amendment 2026-10 (ADR-38, protocol v3; additions only).** The one recorded exception is 07-24's `TrainingConfig.restore_best` opt-in (default `True`) in `training/trainer.py`; 07-23 Task 1 checked it on the trainer.py diff since the phase base (7 hunks, +12/-2 lines). `bag_dataset.py`, `runtime/paths.py` and `runtime/gpu_lease.py` stay untouched. See ADR-38.
  - **XR-09 (committed JSON):** `test_pilot_benchmark_json_public` (`assert_committed_json_clean`, rows `pilot_01..pilot_10`, key tree = `PHASE7_PILOT`) and `test_prepare_report_registry_profile_…` are green, and the 07-01 verify command on the committed file passes.
  - **XR-11 (confidence format):**
    - `test_confidence_format.py::*` is green;
    - `src/ai/tests/fixtures/confidence_format_cases.json` exists with the mandatory rows 0.874, 0, 1, 0.6785, 0.8755 and −0 and the exact-binary ROUND_HALF_UP rule header;
    - the function is exported as `wsi_ai.inference.results.format_confidence_percent` for Phases 10, 13, 15 and 17.
  - **XR-12 (exit codes):** `test_run_cv_gpu_busy_exit_5_distinct_from_missing_features_exit_6` and `test_missing_features_exit_6` are green, and DEV_GUIDE shows the D-05 table as the shared convention for Phases 5–9 and 16.
- **Suites:**
  - wsi_ai, backend, experiments, vitest and Playwright are all green;
  - counts equal the Phase 6 exit counts (baseline 207 / 88 / 4 / 16 / 1 before Phase 4) plus ≥ 57 (wsi_ai), ≥ 3 (backend, 1 skip-guarded), ≥ 29 (experiments), 3 (vitest) and 0 (Playwright);
  - exact numbers go into AGENTS.md, and `test_api_process_does_not_import_torch` is green.
- **Docs:** `experiments/README.md`, `docs/TODO.md`, `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md`, `AGENTS.md`, `docs/phase7-report.md` (VI), `.planning/research/SUMMARY.md`, `.planning/REQUIREMENTS.md` traceability.
- **ADRs:** two, per D-36 (a) and (b), using the next free numbers and not ADR-25.

</exit_checklist>

<deferred>
## Deferred Ideas

| Item | Owner |
|---|---|
| V1–V5 ablation, `stats_compare.py`, paper-style column, patient-grouped sensitivity for V0/V4 (FUS-05), V1–V5 + V4 refit/registration (reusing `run_cv_unit`, `run_refit`, `model_card.py`, `cv_split_v1.json`, protocol v2, `tcga_nsclc_shared_hparams.yaml`), `class_logits`, the pipeline bump. V0 is referenced from the Phase 7 registration, never refit (R-29) | Phase 9 |
| Repeatable `--encoder-id`, `extract_features_multi` on the pinned `extraction_id`s (`--extractions-in cohort_extractions_v1.json`), `--split-file`, the `cohort_batch` extensions | Phase 8 |
| `GET /api/models/{id}/card`, ModelCard component, Screening tab, VI class names, confidence bands, heatmap/top-k, attention sanity-check scripts | Phase 10 |
| Cooperative lease yielding in `prepare_features.py`, lanes and priorities | Phase 14 |
| Test unlock, test metrics, attention stability on the kept fold checkpoints, model-card test update (only on a `weights_sha256` match) | Phase 16 |
| fp16 cache format; stain/colour augmentation as a cached experiment (P5); a ≈300-patient cohort (V2-03); CPTAC external test (V2-02); patient-level unit (V2-10); pathology foundation encoders (V2-01) | v2 / optional |

</deferred>

---

*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Context gathered: 2026-09-28 · revised 2026-09-29 (07-REVIEW-ISSUES.json + SUMMARY R-25..R-40)*
