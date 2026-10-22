---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 16
subsystem: training-seam
tags: [training-seam, leakage, divergence, calibration-seam, review-closure, test-lock, d-03d]

requires:
  - phase: 05-training-evaluation-contracts
    provides: run_training seam, CheckpointContract 1.1, TestLock, assert_partitions_disjoint
provides:
  - "run_training refuses patient-level leaks across train, val and distinct eval sets (05-REVIEW WR-05)"
  - "run_training(calibration=...) writes the refit temperature block into the one saved checkpoint (RESEARCH C-04)"
  - "NonFiniteProbabilitiesError(ValueError) and TrainingDivergedError(RuntimeError, .stage); train_mil exit 1 (WR-02)"
  - "train_mil D-03(d) deny-by-default for cohort test access (exit 4, test_policy locked|evaluate)"
  - "train_mil keeps report.json and run_manifest.json after a granted access whose evaluation fails (WR-03)"
affects: [07-13, 07-17, 07-18, 07-20, phase-09, phase-16]

actuals:
  tokens: 8850
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "distinct-partition patient check built from train, val and eval sets that are not exact copies"
    - "typed divergence error mapped at the seam, CLI exit 1 with a stderr JSON payload"
    - "held-out access is always accounted for: report and manifest written before any failure exit"

key-files:
  created:
    - src/ai/tests/test_runner_hardening.py
  modified:
    - src/ai/wsi_ai/training/runner.py
    - src/ai/wsi_ai/evaluation/metrics.py
    - experiments/train_mil.py
    - experiments/tests/test_train_mil_contracts.py

key-decisions:
  - "C-04 resolved with an optional calibration kwarg on run_training (one save_checkpoint, validated by the contract before anything is written)"
  - "Divergence exits 1 (EXIT_ITEMS_FAILED), not 2 and not 3; stderr carries {error: training_diverged, stage, message}"
  - "Held-out evaluation failure after a grant exits 3 (6 for missing features) with status granted_evaluation_failed and test_access.eval_error"
  - "evaluate_ids also maps non-finite probabilities to TrainingDivergedError(stage evaluation)"

patterns-established:
  - "A shared-seam refusal is a PatientLeakageError (SplitError, ValueError) so existing ValueError handlers stay valid"
  - "Generic evaluation failure stderr names the exception class only, never str(exc)"

requirements-completed: [BAS-02, BAS-04]

duration: 28min
completed: 2026-10-15
status: complete

coverage:
  - id: D1
    description: "run_training refuses patient-level overlap between train, val and distinct eval sets; exact copies still accepted"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runner_hardening.py#test_run_training_refuses_patient_overlap"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runner_hardening.py#test_run_training_refuses_patient_overlap_with_eval_set"
        status: pass
    human_judgment: false
  - id: D2
    description: "run_training(calibration=...) saves one 1.1 checkpoint carrying the validated calibration block; a test-fitted block is refused before any write"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runner_hardening.py#test_run_training_saves_calibration_block"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runner_hardening.py#test_run_training_refuses_test_fitted_calibration"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_runner_hardening.py#test_run_training_without_calibration_unchanged"
        status: pass
    human_judgment: false
  - id: D3
    description: "Non-finite probabilities raise TrainingDivergedError at the seam and exit 1 in train_mil"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runner_hardening.py#test_run_training_maps_divergence"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_train_mil_contracts.py#test_train_mil_divergence_exit_1"
        status: pass
    human_judgment: false
  - id: D4
    description: "train_mil denies held-out access for cohort datasets by default (D-03(d)) and records every granted access (WR-03)"
    requirement: BAS-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_train_mil_contracts.py#test_train_mil_refuses_locked_test_policy"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_train_mil_contracts.py#test_train_mil_refuses_real_cohort_test_by_default"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_train_mil_contracts.py#test_test_eval_failure_after_grant_keeps_record"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_train_mil_contracts.py#test_lock_busy_maps_to_integrity"
        status: pass
    human_judgment: false
---

# Phase 7 Plan 16: Training-seam hardening Summary

**Patient-level leak refusal, a calibration kwarg that lands in the single saved checkpoint, a named divergence failure (exit 1), and train_mil held-out protections (D-03(d) deny-by-default, access always recorded) closing 05-REVIEW WR-05, WR-02 and WR-03.**

## Performance

- **Duration:** 28 min
- **Started:** 2026-10-15T09:57:54Z
- **Completed:** 2026-10-15T10:25:18Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 5 (1 created)

## Accomplishments

- `run_training` now runs `assert_partitions_disjoint(..., check_sites=False)` on the distinct partitions (train, val, every eval set that is not an exact copy of either). A patient with one slide in train and another in val or an outer eval set raises `PatientLeakageError` naming `pat_` keys only. `run_cv_unit`, `run_refit`, Phase 9 and `train_mil.py` inherit it.
- `run_training(..., calibration=<mapping>)` passes the block into the one `CheckpointContract`, so `validate()` refuses a `fitted_on` naming a test set before any file exists, and the block reaches `checkpoint.json` in a single write (C-04, no orphan uncalibrated checkpoint).
- `classification_metrics` raises `NonFiniteProbabilitiesError(ValueError)`; the seam maps it to `TrainingDivergedError(RuntimeError)` with `stage` `training` or `evaluation` (also in `evaluate_ids`); nothing is saved. `train_mil.py` exits 1 with `{"error": "training_diverged", "stage", "message"}`.
- `train_mil.py` refuses cohort-style datasets (any `split == test` row, or `dataset.cohort_id` / `dataset.test_split` in the task YAML) with exit 4, reason `cohort_test_locked`, pointing to `experiments/run_cv.py`, before any run dir or bag exists; it passes only with `test_policy: evaluate` plus `--new-test-access --reason`. An unknown `test_policy` exits 2.
- A failure of the held-out evaluation after a granted access now writes `report.json` and `run_manifest.json` with `test_access.status = granted_evaluation_failed` and `eval_error`, then exits 3 (6 for missing test features). `LockBusyError` and an unreadable lock file exit 3.

## Task Commits

1. **Task 1: patient-level leak refusal and calibration end to end (tracer)** - `c7c93fa` (feat)
2. **Task 2: divergence as a named failure** - `bf593c5` (test, RED) and `cf5ba27` (feat, GREEN)
3. **Task 3: held-out protections in train_mil** - `fa9ac87` (test, RED) and `1e62143` (feat, GREEN)

**Plan metadata:** recorded in the docs(07-16) commit that follows this file.

Tracer gate (auto-chain active): the Task 1 verify (`test_runner_hardening.py`, `test_training_runner.py`, `test_training.py`) was re-run after the last edit and passed before expansion.

## Files Created/Modified

- `src/ai/wsi_ai/training/runner.py` - `TrainingDivergedError`, patient-level `_check_sets(..., dataset)`, `calibration` kwarg, divergence mapping in `run_training` and `evaluate_ids`.
- `src/ai/wsi_ai/evaluation/metrics.py` - `NonFiniteProbabilitiesError(ValueError)`.
- `experiments/train_mil.py` - `EXIT_ITEMS_FAILED = 1`, D-03(d) guard, `test_policy` key, post-grant failure record, lock error mapping.
- `src/ai/tests/test_runner_hardening.py` - 7 tests (WR-05, C-04, WR-02).
- `experiments/tests/test_train_mil_contracts.py` - 9 new tests (divergence, post-grant record x2, lock busy x2, D-03(d) x4).

## Decisions Made

- Followed the plan's recorded decisions (C-04 kwarg, WR-05 in the seam, divergence exit 1). Added `evaluate_ids` to the divergence mapping so a held-out evaluation that diverges also carries a stage name.
- The post-grant failure message for a generic exception names the exception class only; `str(exc)` is never printed because it could carry a slide id.
- `TEST_POLICIES = ("locked", "evaluate")`; the guard treats an absent key like `locked` for datasets that trigger it.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug in plan expectation] Uncalibrated checkpoint.json keeps `"calibration": null`**
- **Found during:** Task 1 (`test_run_training_without_calibration_unchanged`)
- **Issue:** The plan says the file has no `calibration` key when the kwarg is omitted. Contract 1.1 has always written `"calibration": null` (pinned by `tests/test_checkpoint_v11.py:166`), so the plan's literal assertion contradicts the existing byte shape the plan wants to preserve.
- **Fix:** The test asserts the key is present and `null`, plus `format_version == "1.1"`; no source change. Intent (omitted kwarg leaves today's shape untouched) is met.
- **Files modified:** `src/ai/tests/test_runner_hardening.py`
- **Committed in:** `c7c93fa`

**2. [Rule 2 - Missing critical] `evaluate_ids` also maps divergence**
- **Found during:** Task 2
- **Issue:** The held-out evaluation path (`evaluate_ids`, called by `train_mil` after a grant) would still surface a non-finite probability as a plain `ValueError`.
- **Fix:** Wrapped it the same way, stage `evaluation`.
- **Files modified:** `src/ai/wsi_ai/training/runner.py`
- **Committed in:** `cf5ba27`

**3. [Plan note] Test placement and style**
- The two D-03(d) tests live in `experiments/tests/test_train_mil_contracts.py` (as the plan records). In-process tests load `train_mil.py` through `importlib` (the existing `test_run_dir_exists_exit_3` pattern) so names such as `evaluate_ids` and `TestLock.acquire` can be monkeypatched.
- Added `test_train_mil_refuses_cohort_declared_in_task_yaml`, `test_train_mil_unknown_test_policy_exit_2` and `test_unreadable_lock_file_maps_to_integrity` beyond the plan's list.

---

**Total deviations:** 2 auto-fixed (1 plan-expectation correction, 1 missing-critical), 1 placement note.
**Impact on plan:** No scope creep; every locked decision honoured.

## Issues Encountered

None. The plan's own tracer gate and acceptance greps all passed. `trainer.py`, `bag_dataset.py`, `runtime/paths.py` and `runtime/gpu_lease.py` are untouched (`git diff --name-only c3e1858..HEAD` lists only the five files above).

## Verification

- `wsi_ai.__file__` for all runs: `<repo>/src/ai/wsi_ai/__init__.py` (inside this checkout; main working tree, no worktree).
- src/ai suite: before 1301 passed, 1 skipped (`tests/test_filelock.py:133`, Linux reads /proc); after 1308 passed, 1 skipped. Delta +7 = the new `test_runner_hardening.py` tests. Skip count unchanged.
- experiments suite: before 320 passed, 0 skipped; after 329 passed, 0 skipped. Delta +9 = the new train_mil tests.
- Plan acceptance greps: `assert_partitions_disjoint`, `calibration=` (call site), `class NonFiniteProbabilitiesError(ValueError)`, `class TrainingDivergedError(RuntimeError)`, `EXIT_ITEMS_FAILED = 1` and `granted_evaluation_failed` all present; the `TrainingDivergedError` handler sits above the generic `ValueError` handler.

## Known Stubs

None.

## Threat Flags

None. All five mitigations in the plan's register (T-07-01, T-07-02, T-07-02b, T-07-03, T-07-04) are implemented and tested; no new network, auth or file surface.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-13, 07-17 and 07-18 can map `TrainingDivergedError` to exit 1 in `run_cv.py` / `refit_model.py` and pass `calibration=` for the V0 refit; 07-20 adds the exit-1 row to DEV_GUIDE.
- STATE.md blocker "Close 05-REVIEW WR-01, WR-03, WR-05" is now partly closed: WR-03 and WR-05 are closed here (WR-02 as well); WR-01 (manifest path scrub) remains for its own plan.

## Self-Check: PASSED

- Files exist: `src/ai/tests/test_runner_hardening.py`, edited `runner.py`, `metrics.py`, `train_mil.py`, `test_train_mil_contracts.py`.
- Commits found in `git log`: c7c93fa, bf593c5, cf5ba27, fa9ac87, 1e62143.
- Plan-level verification commands re-run: both full suites green (counts above).

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
