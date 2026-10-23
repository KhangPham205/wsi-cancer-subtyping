---
phase: 16-vision-held-out-evaluation
plan: 37
subsystem: evaluation
tags: [gap-closure, g-3, in-01, in-06, test-lock, wording, single-source, d-01, d-07]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-REVIEW.md Info findings IN-01 and IN-06a; wording.SYNTHETIC_FIXTURE_BANNER (09-10); TestLock rules 1-3 (05-15)"
provides:
  - "TestLock.acquire waits for the file lock for LOCK_TIMEOUT_S seconds: the module constant is the one value in effect (IN-01)"
  - "cv_analysis.SYNTHETIC_BANNER is wording.SYNTHETIC_FIXTURE_BANNER, one object with unchanged text; the name is kept for every importer (IN-06a)"
affects: [16-38, 16-39]

estimate:
  tokens: 20000
  tasks: 2
actuals:
  tokens: 450
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "A constant that gates behaviour is read at the call site (a test monkeypatches the module attribute and sees it reach FileLock.acquire)"
    - "A label shared by several reports is one object in wording.py; other modules alias it by name and an identity test pins it"

key-files:
  created: []
  modified:
    - "src/ai/wsi_ai/evaluation/test_lock.py"
    - "src/ai/tests/test_test_lock.py"
    - "src/ai/wsi_ai/evaluation/cv_analysis.py"
    - "src/ai/tests/test_evaluation_wording.py"

key-decisions:
  - "16-37: both fixes are single-source refactors with no behaviour change; the 30 s lock wait and the banner text are byte-for-byte the values of before"
  - "16-37: cv_analysis imports the wording module (wording imports only the standard library, so no cycle) and keeps the public name SYNTHETIC_BANNER, so analyze_cv.py and its tests need no edit"

patterns-established:
  - "Pattern: identity test (`is`) for an aliased label next to the equality test of its text"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "TestLock.acquire passes LOCK_TIMEOUT_S to FileLock.acquire (IN-01); no lock rule changed"
    requirement: "EVV-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py#test_acquire_uses_the_module_lock_timeout"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py (all 28 tests)"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py -k 'lock or new_test_access' (21 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "cv_analysis.SYNTHETIC_BANNER is the wording constant, text unchanged (IN-06a)"
    requirement: "EVV-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_evaluation_wording.py#test_cv_analysis_banner_is_the_wording_constant"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py (with test_evaluation_wording.py: 59 tests)"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_analyze_cv.py (10 tests)"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 37: Info-finding single-source fixes Summary

**The test-lock wait now reads `LOCK_TIMEOUT_S` and `cv_analysis.SYNTHETIC_BANNER` is the one `wording.SYNTHETIC_FIXTURE_BANNER` object, closing review items IN-01 and IN-06a with no behaviour change.**

## Performance

- **Duration:** 25 min (the experiments lock subset alone took 23 min 35 s)
- **Started:** 2026-10-21T19:32:46Z
- **Completed:** 2026-10-21T19:58:00Z
- **Tasks:** 2
- **Files modified:** 4

## Accomplishments
- IN-01: `TestLock.acquire` called `lock.acquire(timeout_s=30)` while `LOCK_TIMEOUT_S = 30` sat unused. It now passes the constant. A test sets the constant to 7, records the `timeout_s` that reaches `FileLock.acquire`, and checks the grant is still access 1.
- IN-06a: `cv_analysis` held its own copy of the synthetic banner. It now sets `SYNTHETIC_BANNER = wording.SYNTHETIC_FIXTURE_BANNER`. The name is kept, so `experiments/analyze_cv.py` and its tests are unchanged. A test pins identity (`is`) and the text `SYNTHETIC FIXTURE — pipeline check only, not performance`.
- No lock rule changed: rules 1-3 of `acquire`, the refusal log and the idempotent same-subject access behave as before. The 27 existing `test_test_lock.py` tests pass unmodified. The 16-35 spent-lock tests (`test_evaluate_test.py -k "lock or new_test_access"`, 21 tests) still pass after the change.
- No command in this plan touched the held-out test or the real lock (all tests use tmp lock roots and synthetic data).

## Task Commits

1. **Task 1: IN-01 acquire reads LOCK_TIMEOUT_S** (tracer) - `12a1b54` (fix). RED first: the new test failed with `30 != 7`, then passed after the one-line change. The tracer verify (`test_test_lock.py`, 28 passed) was re-run before expanding.
2. **Task 2: IN-06a one source for the synthetic banner** (tdd) - `bea684e` (refactor). RED first: the identity test failed, then passed after the import and alias.

**Plan metadata:** the docs commit that follows this file (docs: complete plan).

## Files Created/Modified
- `src/ai/wsi_ai/evaluation/test_lock.py` - `acquire` uses `LOCK_TIMEOUT_S`
- `src/ai/tests/test_test_lock.py` - `test_acquire_uses_the_module_lock_timeout`
- `src/ai/wsi_ai/evaluation/cv_analysis.py` - imports `wording`, aliases the banner
- `src/ai/tests/test_evaluation_wording.py` - `test_cv_analysis_banner_is_the_wording_constant`

## Verification

- `grep -c "timeout_s=LOCK_TIMEOUT_S" src/ai/wsi_ai/evaluation/test_lock.py` = 1; `grep -c "wording.SYNTHETIC_FIXTURE_BANNER" src/ai/wsi_ai/evaluation/cv_analysis.py` = 1.
- `src/ai`: `tests/test_test_lock.py` 28 passed; `tests/test_evaluation_wording.py tests/test_cv_analysis.py` 59 passed.
- `experiments`: `tests/test_analyze_cv.py` 10 passed; `tests/test_evaluate_test.py -k "lock or new_test_access"` 21 passed (64 deselected; the whole file was not run).
- The full `src/ai` suite was not run: only two modules gained a one-line edit each and the touched test files all pass.

## Decisions Made
- Both fixes are single-source refactors; the 30 s wait and the banner text keep their exact values (D-07 lock rules, D-01 banner text).
- `cv_analysis` imports `wording` (standard-library-only, no cycle) and keeps the name `SYNTHETIC_BANNER` so no importer changes.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

None. The 23-minute experiments lock subset was run in the background while the Task 2 tests ran.

## Known Stubs

None.

## Threat Flags

None. T-16-131 (lock wait drifting from its constant) and T-16-132 (two banner copies diverging) are mitigated by the two new tests.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- IN-01 and IN-06a are closed. IN-06b and IN-05 belong to 16-31 and 16-32. EVV-01 stays open because sibling gap plans still declare it.

## Self-Check: PASSED

- FOUND: `src/ai/wsi_ai/evaluation/test_lock.py`, `src/ai/tests/test_test_lock.py`, `src/ai/wsi_ai/evaluation/cv_analysis.py`, `src/ai/tests/test_evaluation_wording.py`
- FOUND commits: `12a1b54`, `bea684e`

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-22*
