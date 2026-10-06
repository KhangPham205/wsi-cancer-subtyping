---
phase: 05-training-evaluation-contracts
plan: 12
subsystem: evaluation
tags: [metrics, calibration, temperature-scaling, ece, brier, nll, average-precision, evl-01]

requires:
  - phase: 03-ai-analysis
    provides: evaluation/metrics.py (classification_metrics, binary_auroc, (value | None, reason) convention)
provides:
  - "metrics.py: balanced_accuracy, average_precision (step-wise, ties grouped), brier_score, negative_log_likelihood, nll_from_logits"
  - "classification_metrics additive keys: balanced_accuracy, brier, nll, per-class average_precision and prevalence (plus *_undefined_reason companions)"
  - "calibration.py: ReliabilityBin, CalibrationResult, TemperatureFit, equal_width_bin_index, expected_calibration_error (equal_width / equal_mass), calibration_summary, fit_temperature, apply_temperature"
  - "scipy>=1.11 declared in src/ai core dependencies"
affects: [05-04, phase-07, phase-09, phase-16, phase-17]

actuals:
  tokens: 7683        # chars/4 over the added lines of src/ (30732 chars)
  tasks: 3
  commits: 4          # MEASURED rev-list 18dda15..HEAD before the SUMMARY commit (tracer + RED/GREEN + RED-only)
plan_head_before: 18dda1563b7c4b9bbc39604343e7f5f047049d0c
plan_head_after: 56da03af8d4b362d24eceba09e0d0e639e31ddef

tech-stack:
  added: ["scipy>=1.11 (declared; 1.18.1 already installed in the project venv)"]
  patterns:
    - "NumPy at module top, SciPy imported inside functions, no torch (import checked in a subprocess)"
    - "every scalar returns (value | None, reason | None); structured results are frozen dataclasses with to_dict()"
    - "right-closed equal-width bins via clip(ceil(round(conf*n, 12)) - 1, 0, n-1)"
    - "temperature fit: minimize_scalar(bounded) over log T in [-3, 3], at_bound = min distance to a bound <= 10*xatol"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/calibration.py
    - src/ai/tests/test_calibration.py
    - src/ai/tests/test_eval_metrics_ext.py
  modified:
    - src/ai/wsi_ai/evaluation/metrics.py
    - src/ai/wsi_ai/evaluation/__init__.py
    - src/ai/pyproject.toml

key-decisions:
  - "calibration_summary returns the six contracted keys plus n and reason (None unless the input is empty), so an empty input yields None values with a reason instead of raising"
  - "apply_temperature on an empty input returns an empty (0, C) array rather than None: it produces probabilities, not a metric, so no number is invented"
  - "classification_metrics reports brier and nll as None with brier_nll_undefined_reason when y_prob holds non-finite values, so existing callers never start raising"
  - "equal-mass bins with fewer samples than bins yield empty parts whose lower/upper are None"

patterns-established:
  - "boundary tests sit exactly on bin edges (0.6, 0.7, 0.8, 0.9) so a floor rule is caught"

requirements-completed: [EVL-01]

duration: 22min
completed: 2026-10-07
status: complete
---

# Phase 05 Plan 12: Metrics and Calibration Library Summary

**Balanced accuracy, step-wise average precision, Brier, NLL, equal-width/equal-mass ECE with reliability bins and NumPy/SciPy temperature scaling (planted T = 2.5 recovered as 2.485), every value pinned to a hand computation and torch-free.**

## Performance

- **Duration:** about 22 min (approximate; start time was not captured at launch)
- **Tasks:** 3
- **Files modified:** 6 (3 created, 3 modified)

## Accomplishments

- Logits-to-calibrated-probabilities path works end to end without torch: `fit_temperature` -> `apply_temperature` -> `calibration_summary`. On the planted case (seed 7, n = 4000, N(0, 5.0) logits, labels from softmax(z / 2.5)) the fitted temperature is **2.4851** (log T 0.9103, converged, not at bound), NLL 0.5125 -> 0.3777.
- Hand values reproduced exactly: balanced accuracy 0.833333; AP 0.833333, 0.5 (ties grouped), 0.805556; Brier 0.065 (binary, halved), 0.13 (unhalved), 0.2 (3-class); NLL 0.366985; ECE 0.28125 (equal-width 10), 0.11875 (equal-mass 2), 0.28125 (equal-mass 4).
- Bin-edge rule verified by mutation: replacing the `ceil(round(...)) - 1` index with `floor(conf * n)` makes `test_ece_equal_width_hand` return 0.19375 and fail, as RESEARCH P6 predicts, so the boundary tests are not vacuous.
- Noise labels drive log T to 3.0 within 1e-5 and set `at_bound=True`; the planted case does not.
- `classification_metrics` keeps every pre-plan key (literal key sets asserted in the test) and gains `balanced_accuracy`, `brier`, `nll`, per-class `average_precision` and `prevalence`.
- `scipy>=1.11` is declared (exactly one added dependency line).

## Task Commits

1. **Task 1: tracer, logits to calibrated probabilities** - `e7acead` (feat)
2. **Task 2: metric additions (TDD)** - RED `1e57f13` (test), GREEN `0bedb6a` (feat)
3. **Task 3: ECE / reliability / bound-flag tests (TDD)** - `56da03a` (test; no production change was needed, see TDD Gate Compliance)

**Plan metadata:** committed separately (docs: complete plan)

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/calibration.py` - ECE, reliability bins, calibration summary, temperature fit/apply
- `src/ai/wsi_ai/evaluation/metrics.py` - five new metric functions plus additive `classification_metrics` keys
- `src/ai/wsi_ai/evaluation/__init__.py` - module-list docstring, no imports
- `src/ai/pyproject.toml` - `scipy>=1.11`
- `src/ai/tests/test_calibration.py` - 20 tests (calibration and temperature)
- `src/ai/tests/test_eval_metrics_ext.py` - 9 tests (metric hand values, additive keys, undefined cases)

## Decisions Made

See `key-decisions` above. The tracer feedback gate (`HUMAN_VERIFY_MODE` end-of-phase, automated-only verify) was satisfied by re-running the tracer verify (26 passed, scipy grep hit) before expansion.

## TDD Gate Compliance

- Task 2: RED `1e57f13` (6 of 9 tests failed on the missing `balanced_accuracy`, `average_precision` and new keys; the 3 that passed cover functions the Task 1 tracer already delivered) then GREEN `0bedb6a`. The RED tests fail per test through module attribute access, not through a collection error.
- Task 3: the plan itself instructs Task 1 to implement the ECE/temperature formulas, so the Task 3 tests passed on first run (the "unexpected GREEN" fail-fast case). This was investigated rather than ignored: the implementation exists by design, and a floor-rule mutation confirmed the tests detect the planned bug. No `feat(05-12)` commit exists for Task 3 because there was nothing to implement. The plan frontmatter is `type: execute`, so `check tdd-red-evidence` (plan-level `type: tdd` only) was not run.

## Deviations from Plan

None - plan executed exactly as written. Interpretation choices (documented above under key-decisions): extra `n` / `reason` keys on `calibration_summary`, empty-array return for `apply_temperature` on n = 0, and the non-finite guard in `classification_metrics`. These are not deviations from a stated requirement.

## Issues Encountered

- `python` resolved on PATH in Git Bash is a broken shim ("failed to locate pyvenv.cfg"); all commands used `src/backend/.venv/bin/python`.
- One attempted scratch command would have copied a file to the drive root; the safety check blocked the accompanying removal and the command was not run. Nothing was created at `D:\` (verified); the mutation test was redone with a backup in the scratchpad.

## Environment and Verification

- Venv: `pip install -e "src/ai[ml,dev]" -e "src/backend[dev]"` run per EXECUTOR_ENV.md into `src/backend/.venv`; scipy 1.18.1 was already satisfied, only the two editable packages were reinstalled.
- `src/ai`: **339 passed, 4 skipped** (310 + 29 new: 20 calibration + 9 metrics-ext). `test_metrics_and_device.py` 13 and `test_training.py` pass unchanged.
- Torch-free import: `import wsi_ai.evaluation.metrics, wsi_ai.evaluation.calibration` leaves `torch` and `scipy` out of `sys.modules`.
- Backend and experiments suites were not run (no file under `src/backend` or `experiments` was touched).
- Windows host: nothing in this plan depends on `fcntl`, `/proc` or symlinks; all tests ran rather than skipped.
- No Phase 4-owned file was created or edited.

## Known Stubs

None.

## Threat Flags

None - no new network, auth, file-access or schema surface. T-05-SC: scipy declared only; already installed.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

Metric and calibration numbers for Phases 7, 9, 16 and 17 can delegate to these functions. Pending in other plans: uncertainty, stats, protocol, run_manifest and test_lock modules named in the `evaluation/__init__.py` docstring do not exist yet.

## Self-Check: PASSED

- Created files present: calibration.py, test_calibration.py, test_eval_metrics_ext.py, 05-12-SUMMARY.md.
- Commits found: e7acead, 1e57f13, 0bedb6a, 56da03a.
- All task acceptance criteria and plan-level verification re-run: pass.

---
*Phase: 05-training-evaluation-contracts*
*Completed: 2026-10-07*
