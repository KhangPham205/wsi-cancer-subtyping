---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 14
subsystem: testing
tags: [refactor, behaviour-preserving, dr-12, unit-loop-helpers, cv_common, run_cv]

requires:
  - phase: 07-baseline-v0-and-cv-protocol
    provides: run_cv.py unit-loop helpers and the Phase 7 test suites that pin their behaviour
provides:
  - "cv_common public unit-loop helpers shared by run_cv.py and the future run_ablation.py (DR-12)"
  - "experiments/tests/test_cv_common_units.py direct tests of the promoted helpers"
affects: [09-run-ablation, FUS-03, run_ablation.py]

actuals:
  tokens: 7900
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Promote-and-alias: a script keeps its private names as module-level aliases of the shared public functions so call sites and monkeypatches keep working"
    - "Patch seam as keyword: final_scan takes an optional scan callable so run_cv's module-level scan_run_dir patch still steers the scan"

key-files:
  created:
    - experiments/tests/test_cv_common_units.py
  modified:
    - experiments/cv_common.py
    - experiments/run_cv.py

key-decisions:
  - "final_scan gained an optional keyword-only scan argument (default scan_run_dir) and run_cv keeps a thin _final_scan wrapper, because test_run_cv.py patches run_cv.scan_run_dir and must pass unchanged"
  - "open_gpu_session takes keyword-only holder_id and purpose; run_cv's _open_session wrapper passes run_cv:<pid> and cv_training so the lease record is byte-for-byte as before"

patterns-established:
  - "Shared CV unit-loop helpers live in cv_common under public names; CLIs alias them"

requirements-completed: [FUS-03]

coverage:
  - id: D1
    description: "cv_common exports the 15 run_cv unit-loop helpers as public functions with bodies unchanged (DR-12)"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_run_cv.py + test_analyze_cv.py + test_refit_register.py (86 passed, unchanged)"
        status: pass
      - kind: other
        ref: "grep -c '^def open_gpu_session' experiments/cv_common.py = 1; grep -c '^def _aggregate_oof' experiments/run_cv.py = 0"
        status: pass
    human_judgment: false
  - id: D2
    description: "run_cv.py keeps its private names as aliases, holder id run_cv:<pid> and purpose cv_training"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_run_cv.py (lease holder/purpose assertions, unchanged)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Direct tests of unit_complete, reset_unit_dir containment (T-09-48), aggregate_oof and runtime_errors"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_cv_common_units.py (13 passed)"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 14: Promote the run_cv unit-loop helpers into cv_common Summary

**Fifteen run_cv unit-loop helpers (resume check, unit reset with cv-dir containment, OOF aggregation, lease session, lock blocks, final test-id scan, exit-code mapping) moved unchanged into cv_common as public functions, with run_cv.py aliasing them and 13 new direct tests.**

## Performance

- **Duration:** 25 min
- **Started:** 2026-10-18T03:55:36Z
- **Completed:** 2026-10-18T04:21:22Z
- **Tasks:** 2 (1 tracer, 1 auto/tdd)
- **Files modified:** 3 (cv_common.py, run_cv.py modified; test_cv_common_units.py created)

## Accomplishments

- `cv_common.py` now exports `write_jsonl_atomic`, `read_jsonl`, `runtime_errors`, `unit_complete`, `reset_unit_dir`, `write_unit_failure`, `check_no_test_ids`, `preflight_features`, `aggregate_oof`, `open_gpu_session`, `lease_block`, `lock_block`, `final_scan`, `lock_changed`, `raise_lock_changed` (DR-12), so `run_ablation.py` can reuse them instead of importing private script functions.
- `run_cv.py` replaced each body with a module-level alias (`_unit_complete = cv_common.unit_complete`, ...), kept `_create_run_dir`, `_unit_log` and the pilot-G code, and kept the lease identity (`run_cv:<pid>`, `cv_training`) through a two-line `_open_session` wrapper. Imports that only the moved bodies needed were dropped from run_cv.py.
- `test_cv_common_units.py` pins the helpers directly: resume completeness rules, the `reset_unit_dir` containment check (also against `..` escapes and a name-prefix sibling), OOF sort order, duplicate/outside/partial-coverage refusal, and the exit-code and error-name mapping of every typed runtime failure.

## Task Commits

1. **Task 1: Move the helpers into cv_common and run a full synthetic run_cv through the promoted code** (tracer) - `3d56408` (refactor)
2. **Task 2: Direct tests of the promoted helpers that run_ablation relies on** - `71b22d0` (test)

**Plan metadata:** committed with this SUMMARY (docs: complete plan)

**Tracer gate auto-approved (user policy: auto-approve if green).** After the tracer commit its `<verify>` (`tests/test_run_cv.py tests/test_analyze_cv.py tests/test_refit_register.py`) was re-run on the committed tree: 86 passed, `test_run_cv.py` unchanged. Expansion (Task 2) started only after that.

## Files Created/Modified

- `experiments/cv_common.py` - receives the 15 public unit-loop helpers (appended section) and the imports they need.
- `experiments/run_cv.py` - aliases for the promoted helpers, `_open_session` and `_final_scan` wrappers, unused imports removed.
- `experiments/tests/test_cv_common_units.py` - 13 direct tests (4 plan-named behaviours plus schema-shape, outside-dev/coverage and pass-through cases).

## Decisions Made

- `final_scan(run_dir, inputs, *, scan=None)` takes an optional scan callable. `test_run_cv.py::test_dirty_scan_sets_refused_status` patches `run_cv.scan_run_dir`; with the body moved into `cv_common` that patch would silently stop steering the scan (or fail with `AttributeError`). `run_cv._final_scan` therefore stays a wrapper that passes run_cv's own `scan_run_dir`. Default behaviour for other callers (run_ablation) is the real `scan_run_dir`.
- `open_gpu_session` takes keyword-only `holder_id` and `purpose` and otherwise calls `gpu_session` exactly as before.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `final_scan` needed a patch seam to keep `test_run_cv.py` unchanged**
- **Found during:** Task 1 (first verify run: 1 failed, 85 passed; `run_cv` had no attribute `scan_run_dir` after the unused import was removed)
- **Issue:** The plan's must-have requires `test_run_cv.py` to pass unchanged. One test monkeypatches `run_cv.scan_run_dir`, which only worked while `_final_scan`'s body lived in run_cv.py. My pre-move grep of the tests only looked for `run_cv._...` and missed the `monkeypatch.setattr(run_cv, "scan_run_dir", ...)` form.
- **Fix:** `cv_common.final_scan` gained a keyword-only optional `scan` argument defaulting to `scan_run_dir`; run_cv keeps `scan_run_dir` imported and a `_final_scan` wrapper passing it. Public signature `final_scan(run_dir, inputs)` still works.
- **Files modified:** experiments/cv_common.py, experiments/run_cv.py
- **Verification:** the failing test passes; full verify 86 passed twice (before and after the commit)
- **Committed in:** 3d56408 (Task 1)

---

**Total deviations:** 1 auto-fixed (1 blocking)
**Impact on plan:** No behaviour change; the optional argument is the smallest way to honour "tests pass unchanged".

## TDD note

Task 2 is `tdd="true"` but characterises helpers that already exist (a behaviour-preserving refactor), so there is no RED commit: the tests passed on first run by design, and a single `test(09-14)` commit was made. To show they can fail, the `reset_unit_dir` containment check was temporarily mutated out: `test_reset_unit_dir_refuses_outside_cv_dir` failed (1 failed, 12 passed), and the file was restored from git before commit (T-09-48).

## Issues Encountered

- The first verify run took about 4.5 minutes (real synthetic CV runs); each of the three verify runs was started in the background and awaited.

## Verification Results

- Task 1 verify: `tests/test_run_cv.py tests/test_analyze_cv.py tests/test_refit_register.py` 86 passed (twice, last after the commit).
- Task 2 verify: `tests/test_cv_common_units.py` 13 passed.
- Plan verification: `cd experiments && pytest tests` 506 passed (baseline 493 + 13).
- Acceptance greps: `^def open_gpu_session` count 1, `^def aggregate_oof` count 1 in cv_common.py; `^def _aggregate_oof` count 0 in run_cv.py; `cv_common.unit_complete` present in run_cv.py.
- Ruff F-rules clean on cv_common.py, run_cv.py and the new test file.
- Real files untouched: sha256 of every file under `experiments/runs` and `data/` (outside `data/raw`) identical before and after the full suite, and `data/raw` path/size/mtime listing identical; the GPU lease was free before the suite (no pytest, run_cv or run_ablation process running).

## Known Stubs

None.

## Threat Flags

None - no new network, auth, file-access or schema surface; T-09-48 (containment check kept and tested) and T-09-49 (bodies moved unchanged, Phase 7 suites unchanged and green) are mitigated as planned.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- `run_ablation.py` can import `cv_common.open_gpu_session`, `unit_complete`, `reset_unit_dir`, `aggregate_oof`, `final_scan` and the rest directly.
- Baselines for later plans: experiments 506 passed; src/ai unchanged by this plan.

## Self-Check: PASSED

- FOUND: experiments/cv_common.py, experiments/run_cv.py, experiments/tests/test_cv_common_units.py
- FOUND commits: 3d56408, 71b22d0
- All acceptance criteria re-run and passing; plan-level verification green.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
