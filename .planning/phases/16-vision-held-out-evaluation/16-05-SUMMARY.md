---
phase: 16-vision-held-out-evaluation
plan: 05
subsystem: evaluation
tags: [heldout-metrics, cluster-bootstrap, wilson, torch-free, r-36, d-15, d-16]

requires:
  - phase: 05-evaluation-libraries
    provides: "stats.cluster_bootstrap_indices, metrics (binary_auroc, average_precision via classification_metrics, brier_score, nll_from_logits), calibration.calibration_summary, uncertainty.wilson_interval"
provides:
  - "wsi_ai.evaluation.heldout (torch-free): HELDOUT_PREDICTION_SCHEMA, AUX_LABEL, load_predictions, shared_bootstrap_indices, heldout_metrics, aux_metrics"
  - "the D-16 metric set per frozen member with patient-cluster stratified bootstrap CIs over one shared index list, Wilson intervals for accuracy and class recall, null + reason for every undefined value"
affects: [16-12 calibration_on_test / paired_comparison / strata, 16-17 evaluate_test writer and aggregation, 16-10 card block]

actuals:
  tokens: 8340
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "one stats.cluster_bootstrap_indices call from patient_key-sorted rows, list shared by every member (paired replicates)"
    - "one-pass _evaluate per index array returning (value, reason) tuples; _summarise applies the stats.cluster_bootstrap percentile rule"
    - "undefined = None + reason; floats unrounded; allow_nan=False safe"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/heldout.py
    - src/ai/tests/test_heldout_eval.py
  modified: []

key-decisions:
  - "Metrics are evaluated once per bootstrap index array over rows sorted by (patient_key, slide_id); heldout_metrics therefore gives the same dict for any input row order"
  - "heldout_metrics scores the member's own probabilities; temperature is validated (finite > 0 or None), recorded and never used to fit; no fit function is imported"
  - "load_predictions accepts an optional per-row schema key (must equal heldout-prediction/1.0 when present) because D-14 lists no schema field in the row"
  - "BCa is omitted with reason 'not provided by wsi_ai.evaluation.stats' (a bca entry with value null)"

patterns-established:
  - "Pattern: result tree of metric dicts {value, ci95, ci_method, n_patients, n_slides, undefined_resamples, reason}; Wilson entries add wilson95, wilson_confidence, wilson95_reason"
  - "Pattern: replicate-level undefined values are counted and explained ('k of B resamples undefined'), never dropped silently"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "load_predictions reads heldout-prediction/1.0 JSON lines, checks schema and required keys, refuses NaN/Infinity and an empty file; shared_bootstrap_indices sorts by patient_key, refuses two slides per patient and makes exactly one stats.cluster_bootstrap_indices call whose list is shared and seeded"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_bootstrap_indices_shared_across_members_and_seeded"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_cluster_bootstrap_delegates_to_stats_keeps_patients_together_and_both_classes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_load_predictions_roundtrip_and_empty_file"
        status: pass
    human_judgment: false
  - id: D2
    description: "heldout_metrics ROC-AUC (LUSC positive) with a patient-cluster percentile CI equal to the Phase 5 stats.cluster_bootstrap interval on the same seed; AUC symmetric across positive class; per-class PR-AUC with prevalence"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_heldout_metrics_match_hand_computed_toy"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_auc_symmetric_and_pr_auc_per_positive_class_with_prevalence"
        status: pass
    human_judgment: false
  - id: D3
    description: "Full D-16 metric set (balanced accuracy, accuracy, macro-F1, per-class P/R/F1, confusion matrix, Brier, NLL, ECE em5/ew10) matches hand-computed toy values; temperature recorded, never fitted; BCa omitted with its reason"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_heldout_metrics_full_set_hand_computed_toy"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_temperature_is_recorded_not_fitted_and_bca_is_omitted_with_reason"
        status: pass
    human_judgment: false
  - id: D4
    description: "Wilson 95 % intervals for accuracy and each class recall (27 of 30 gives [0.744, 0.965])"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_wilson_interval_reference_27_of_30"
        status: pass
    human_judgment: false
  - id: D5
    description: "Undefined values are null with a reason (single-class set, never-predicted class, replicate-level undefined counted); json.dumps(allow_nan=False) succeeds; results are identical for any row order"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_undefined_values_are_null_with_reason_and_json_safe"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_metrics_invariant_to_row_order"
        status: pass
    human_judgment: false
  - id: D6
    description: "aux_metrics returns only roc_auc, accuracy and the auxiliary label"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_aux_metrics_roc_auc_and_accuracy_only_labelled"
        status: pass
    human_judgment: false
  - id: D7
    description: "heldout.py is torch-free at import and imports no temperature-fitting function"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_heldout_module_is_torch_free"
        status: pass
      - kind: other
        ref: "grep -cE 'import .*fit_temperature|fit_temperature\\(' src/ai/wsi_ai/evaluation/heldout.py prints 0"
        status: pass
    human_judgment: false

duration: 18min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 05: Held-out aggregation part 1 Summary

**Torch-free `heldout.py` that loads `heldout-prediction/1.0` rows, makes one shared patient-cluster bootstrap index list, and returns the full D-16 metric set (ROC-AUC, PR-AUC with prevalence, balanced accuracy, macro-F1, per-class P/R/F1, confusion matrix, Brier, NLL, ECE) with percentile CIs, Wilson intervals and null-plus-reason for every undefined value, delegating every statistic to the Phase 5 owners.**

## Performance

- **Duration:** 18 min (about 8 min of work plus the full `src/ai` suite run)
- **Started:** 2026-10-20T14:40:00Z
- **Completed:** 2026-10-20T14:58:00Z
- **Tasks:** 2 (tracer + TDD)
- **Files modified:** 2 (both created)

## Accomplishments

- `load_predictions`, `shared_bootstrap_indices`, `heldout_metrics` and `aux_metrics` exist in `src/ai/wsi_ai/evaluation/heldout.py`. Importing it leaves `torch` out of `sys.modules`; it contains one `stats.cluster_bootstrap_indices(` call and no fit function.
- The tracer slice (ROC-AUC with a shared, seeded patient-cluster CI) passed its end-to-end verify on first run and again after expansion. The CI matches `stats.cluster_bootstrap` on the same seed to 1e-12.
- The full metric set matches hand-computed values on a six-patient toy (accuracy 4/6, F1 2/3, LUSC AP (1+1+3/5)/3, Brier 0.18875, ECE em5 0.225, ECE ew10 0.35833). Wilson 27 of 30 gives [0.744, 0.965] within 1e-3.
- Real-size timing (30 patients, B=10000, all statistics): indices 0.10 s, one member's metrics 4.7 s on this host.

## Task Commits

1. **Task 1: Predictions in, shared indices, ROC-AUC with a patient-cluster CI out** (tracer) - `5a23326` (feat)
2. **Task 2: The full D-16 metric set, Wilson intervals, undefined values and the auxiliary set** (TDD)
   - RED `21dbafe` (test): failed with `TypeError ... unexpected keyword argument 'wilson_alpha'`, the missing API
   - GREEN `8f2fb55` (feat): all 12 tests pass; no refactor commit

**Plan metadata:** recorded in the docs(16-05) commit that carries this file.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/heldout.py` - held-out aggregation (part 1); statistics delegate to `wsi_ai.evaluation.{stats, metrics, calibration, uncertainty}`
- `src/ai/tests/test_heldout_eval.py` - 12 tests: hand-computed toy, shared-index and spy tests, Wilson reference, order invariance, null-and-reason, aux, torch-free, loader

## Decisions Made

- One pass per index array (`_evaluate`) over rows sorted by `(patient_key, slide_id)`; the percentile CI uses the `stats.cluster_bootstrap` rule (undefined replicates counted and excluded) and is cross-checked against `stats.cluster_bootstrap` in a test.
- Optional per-row `schema` key in `load_predictions` (must equal `heldout-prediction/1.0` when present).
- `heldout_metrics` keyword defaults: `wilson_alpha=0.05`, `ece_bins={"equal_mass": 5, "equal_width": 10}`, `temperature=None`, `positive_class="LUSC"`. `indices` is required. The `ece_em5`/`ece_ew10` key names stay fixed whatever bin counts are passed (as in `calibration_summary`).

### Interface notes for downstream plans (16-12, 16-17)

- `shared_bootstrap_indices(rows, *, B, seed)` takes the rows of one member; the arrays index the `patient_key`-sorted order, which `heldout_metrics` and `aux_metrics` also use for any input order. Pass any member's rows (all members hold the same patients).
- Result keys of `heldout_metrics`: `n_patients, n_slides, class_names, positive_class, temperature, wilson_alpha, ece_bins, roc_auc, balanced_accuracy, accuracy (+wilson95), macro_f1, per_class.{LUAD,LUSC}.{support, precision, recall (+wilson95), f1}, confusion_matrix.{matrix, axes, class_names}, pr_auc.{LUAD,LUSC} (+prevalence), brier, nll, ece_em5, ece_ew10, bca`.
- The writer in 16-17 may add `"schema": "heldout-prediction/1.0"` to each row; the reader accepts it.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Input validation beyond the plan text**
- **Found during:** Task 1 and Task 2 (`_prepare`, `heldout_metrics`)
- **Issue:** the plan names the one-slide-per-patient check only; wrong `true_label` for a `true_index`, non-finite probabilities or logits, an out-of-range bootstrap index and a non-positive temperature would otherwise produce silently wrong held-out numbers.
- **Fix:** each raises `ValueError` (messages carry counts only, never patient or slide ids); `load_predictions` also rejects NaN/Infinity literals.
- **Files modified:** `src/ai/wsi_ai/evaluation/heldout.py`
- **Verification:** covered by `test_load_predictions_roundtrip_and_empty_file`, `test_cluster_bootstrap_delegates_...` and the toy tests; full file passes.
- **Committed in:** `5a23326`, `8f2fb55`

**2. [Rule 1 - Lint] Two ruff findings fixed in place**
- **Found during:** Task 1 (TRY004 on the non-object row check, kept as `ValueError` per the plan and marked `noqa`) and the RED commit (PTH123 `open()` in a test, replaced by `Path.read_text` in the GREEN commit; import order auto-fixed).
- **Files modified:** `src/ai/wsi_ai/evaluation/heldout.py`, `src/ai/tests/test_heldout_eval.py`
- **Committed in:** `5a23326`, `8f2fb55`

---

**Total deviations:** 2 auto-fixed (1 missing critical validation, 1 lint)
**Impact on plan:** no scope creep; both stay inside the two declared files.

## Issues Encountered

- The first version of the tracer test asserted that a different seed changes the 6-patient CI; at n=6 the percentile endpoints coincide, so the assertion was dropped (the shared-index tests already prove the seeds change the replicates).

## TDD Gate Compliance

Task 2 (`tdd="true"`): RED `21dbafe` (`test(16-05)`), GREEN `8f2fb55` (`feat(16-05)`), no REFACTOR commit. Task 1 is a tracer and was committed as one `feat` commit.

## Verification

- `tests/test_heldout_eval.py`: 12 passed (plan-level `<verification>`); torch-free import check exits 0; `grep -c "cluster_bootstrap_indices(" heldout.py` prints 1; fit-function grep prints 0; BCa-reason grep prints 1.
- `src/ai` suite run on its own: 4610 selected (7 deselected), 218 failed or errored, 1 skipped (`test_filelock.py:133`), 4391 passed. The 218 are all in `test_knowledge_*` files plus 3 in `test_retrieval_linking.py`, the Phase 11 tests that raise `ModuleNotFoundError` for the missing `[rag-build]` extra (counted by test id; same count as the known 218). Nothing under `test_heldout_eval`, `test_stats`, `test_evaluation_*` or `test_uncertainty` fails.
- The experiments suite was not run: this plan touches no `experiments/` file.
- `data/eval_locks/` still does not exist; nothing in this plan touched the held-out test.

## Known Stubs

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 16-12 can build `calibration_on_test`, `strata_metrics`, `paired_comparison` and `selective_prediction` on `shared_bootstrap_indices` and `heldout_metrics`.
- No blockers.

## Self-Check: PASSED

- `src/ai/wsi_ai/evaluation/heldout.py` and `src/ai/tests/test_heldout_eval.py` exist; commits `5a23326`, `21dbafe`, `8f2fb55` are in `git log`; all task acceptance criteria re-run green.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*
