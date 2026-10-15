---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 06
subsystem: evaluation
tags: [cv-analysis, corrected-ci, bootstrap, temperature-scaling, run-dir-scan, r-36]

requires:
  - phase: 05-evaluation-protocol
    provides: stats.corrected_cv_mean_ci, uncertainty.patient_cluster_bootstrap, calibration.fit_temperature/apply_temperature/calibration_summary, metrics, privacy.scan_public_payload
provides:
  - "wsi_ai.evaluation.cv_analysis (torch-free): load_oof, unit_metrics, cv_test_train_ratio, summarize_cv, pooled_oof_metrics, fit_and_crossfit_temperature, scan_run_dir"
  - "D-20 cv/summary.json shape, D-21 calibration/temperature.json + oof_reliability.json shapes"
  - "D-03(e) run-directory leak scan (test ids + TCGA barcode / GDC UUID) usable at the end of every training run"
affects: [07-13 run_cv, 07-15 analyze_cv, 07-18 refit_model, 07-03 model card, phase-09 stats_compare]

actuals:
  tokens: 12400
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "cv_analysis only aggregates and delegates; no statistic is implemented locally (R-36)"
    - "one metric table (_METRIC_FNS) serves unit and pooled metrics so both use identical definitions"
    - "findings carry file + pointer + kind, never matched text"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/cv_analysis.py
    - src/ai/tests/test_cv_analysis.py
  modified: []

key-decisions:
  - "Metric blocks in summary.json add correction_factor, ci_reason and excluded_reasons beside the D-20 keys (additive, needed to record the 0.31667 factor and the Phase 5 reason for a missing CI)"
  - "per_repeat_t is a dict {rep_<r>: T}; at_bound is the pooled fit's flag; after_crossfit additionally carries n_fits / n_fits_at_bound so a bound-hitting fold fit is visible"
  - "unit_reports (best_epoch, stopped_early, epoch_seconds) feed best_epoch_distribution / stopped_early_count / epoch_seconds; all None when absent (07-13 supplies them)"
  - "scan_run_dir treats a missing run dir as ValueError so an empty scan can never read as clean; PATH_LIKE stays out of the scan (C-07)"

patterns-established:
  - "Single-class unit or repeat: metric is None plus a reason, excluded from mean/SD/CI, counted as n_excluded"
  - "J < 2 defined units: ci95 None with Phase 5's reason, never a zero-width interval"

requirements-completed: [BAS-03, BAS-02]

coverage:
  - id: D1
    description: "load_oof reads the D-19 schema, refuses patient_id, asserts each dev slide once per repeat (errors name repeat and counts only)"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_oof_each_dev_slide_once_per_repeat"
        status: pass
    human_judgment: false
  - id: D2
    description: "summarize_cv returns the D-20 summary with the Phase 5 corrected 95% CI (hand-computed J=15, ratio 0.25, factor 0.31667), single-class units excluded and counted, J<2 gives ci95 None"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_corrected_cv_mean_ci_hand_computed"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_summary_maps_meanci_keys"
        status: pass
    human_judgment: false
  - id: D3
    description: "pooled_oof_metrics equals a direct patient_cluster_bootstrap call (patient-cluster, class-stratified, seeded) and reports undefined resamples"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_pooled_bootstrap_class_stratified_seeded"
        status: pass
    human_judgment: false
  - id: D4
    description: "fit_and_crossfit_temperature: pooled T recovers planted 2.5, cross-fit fits only on other folds of the same repeat, exact D-21 keys with in-sample label and transfer note"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_temperature_recovers_planted_T"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_crossfit_uses_only_other_folds"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_temperature_dict_has_the_d21_keys"
        status: pass
    human_judgment: false
  - id: D5
    description: "scan_run_dir flags test slide ids / patient keys and TCGA barcodes / GDC UUIDs by file and kind (never matched text), ignores legitimate file names and binary files, honours check_test_ids=False"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_scan_run_dir_flags_test_ids_and_barcodes_not_filenames"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_scan_run_dir_check_test_ids_false_keeps_identifier_part"
        status: pass
    human_judgment: false
  - id: D6
    description: "cv_analysis imports without torch or scipy"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_cv_analysis_imports_without_torch"
        status: pass
    human_judgment: false

duration: 15min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 06: cv_analysis core Summary

**Torch-free `wsi_ai.evaluation.cv_analysis`: D-19 OOF loading, the D-20 summary with Nadeau-Bengio corrected CIs and a patient-cluster stratified pooled bootstrap, the D-21 pooled and cross-fitted temperature, and the D-03(e) run-directory leak scan, all delegating to Phase 5 statistics.**

## Performance

- **Duration:** 15 min
- **Started:** 2026-10-15T09:20:01Z
- **Completed:** 2026-10-15T09:35:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2 (both new)

## Accomplishments

- `load_oof` / `summarize_cv` / `unit_metrics` / `cv_test_train_ratio`: OOF rows become per-unit metrics and the labelled D-20 headline. The corrected CI is `stats.corrected_cv_mean_ci` (`MeanCI.ci` mapped to `ci95`, `ci_method` `corrected_repeated_cv_t`, ratio recorded); a hand computation with J = 15 and ratio 0.25 (factor 0.31667) matches to 1e-12.
- `pooled_oof_metrics`: per-repeat pooled values with `patient_cluster_bootstrap` (cluster = `patient_key`, class-stratified, seed 1337, B configurable, default 10 000); each metric block equals a direct Phase 5 call. A full-size run (N = 120, B = 10 000, all 8 metrics) takes about 5.6 s per repeat.
- `fit_and_crossfit_temperature`: pooled T over all repeats (planted T = 2.5 recovered within 0.2), per-repeat T, cross-fitted after-metrics (fold k of repeat r scaled by a T from the other folds of r only, verified with a spy on `fit_temperature`), in-sample after-metrics labelled "in-sample for T", and `oof_reliability` bins.
- `scan_run_dir`: precise D-03(e) scan (test slide_id / patient_key substrings in every text file including checkpoints, plus TCGA_BARCODE / GDC_UUID from the registry-profile scanner); file names like `model_weights.pt` or a `*.csv` basename are not violations; findings are file + pointer + kind only.
- Tracer gate: after Task 1 the end-to-end verify (`pytest tests/test_cv_analysis.py`) was re-run before expansion and passed.

## Task Commits

1. **Task 1: OOF rows to per-unit metrics to corrected-CI summary (tracer)** - `142174b` (feat)
2. **Task 2: pooled bootstrap and pooled / cross-fitted temperature** - RED `620b1c6` (test), GREEN `31e5886` (feat)
3. **Task 3: scan_run_dir** - RED `eb35e72` (test), GREEN `b8c0eb4` (feat)

**Plan metadata:** committed separately (docs: complete plan).

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/cv_analysis.py` - OOF loader, D-20 summary, pooled bootstrap, D-21 temperature, run-dir scan
- `src/ai/tests/test_cv_analysis.py` - 18 tests (the 5 CONTEXT names plus summary key mapping, unit metrics, ratio, torch-free import, D-21 keys, scan variants)

## Decisions Made

- Metric blocks carry `correction_factor`, `ci_reason` and `excluded_reasons` beside the D-20 keys (additive).
- `per_repeat_t` is `{rep_<r>: T}`; top-level `at_bound` is the pooled fit's flag; `after_crossfit` also reports `n_fits` and `n_fits_at_bound`.
- `summarize_cv(unit_reports=...)` accepts mappings with `best_epoch`, `stopped_early`, `epoch_seconds` (number or list) and otherwise leaves those three fields `None`; 07-13 owns the producer side.
- `class_counts` counts distinct patients per class (equal to slides here).
- A missing `run_dir` raises `ValueError` rather than returning a vacuous "clean".

## Deviations from Plan

None - plan executed exactly as written. (Additive keys listed under Decisions were needed to meet the plan's own "correction factor recorded" requirement.)

## Issues Encountered

None. The full `src/ai` suite is green after the change (1287 passed, 1 skipped).

## Known Stubs

None.

## Threat Flags

None. `scan_run_dir` only reads files below a caller-supplied run dir, skips symlinks, and never emits matched text (T-07-21, T-07-22); CI and temperature math is delegated and hand-checked (T-07-20).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-13 (`run_cv.py`) can call `scan_run_dir` and `load_oof`; 07-15 (`analyze_cv.py`) can call `summarize_cv` and `fit_and_crossfit_temperature`; 07-18 refit uses the pooled temperature dict. `test_summary_label_and_synthetic_banner` and `test_modules_import_without_torch` remain for 07-15 as planned.

## Self-Check: PASSED

- Created files exist: `src/ai/wsi_ai/evaluation/cv_analysis.py`, `src/ai/tests/test_cv_analysis.py`.
- Commits found: 142174b, 620b1c6, 31e5886, eb35e72, b8c0eb4.
- Acceptance greps: 4 + 2 + 1 required `def` lines present; `corrected_cv_mean_ci`, `patient_cluster_bootstrap`, `fit_temperature`, `apply_temperature` all referenced; 5 CONTEXT test names exist and pass.
- Plan verification: `pytest tests/test_cv_analysis.py` 18 passed; torch not in `sys.modules` after import.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
