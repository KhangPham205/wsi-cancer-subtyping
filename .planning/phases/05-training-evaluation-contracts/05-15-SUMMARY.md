---
phase: 05-training-evaluation-contracts
plan: 15
subsystem: evaluation
tags: [held-out-test-lock, test-once, integrity, xr-01]
status: complete

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-04 runtime paths and FileLock; 05-14 HONESTY_LEVELS and git_state"
provides:
  - "evaluation/test_lock.py: content-keyed TestLock, TestAccessGrant, TestAccessRefused, write_test_access_record, status CLI"
affects: [phase-07, phase-09, phase-16]

key-files:
  created:
    - src/ai/wsi_ai/evaluation/test_lock.py
    - src/ai/tests/test_test_lock.py
  modified: []

key-decisions:
  - "Lock file keyed only by task_id + test.slide_ids_sha256 (XR-01); lock sidecar is <sha>.json.lock"
  - "Idempotent grants rewrite the file (evaluations appended), so lock_file_sha256_after is always the post-write sha"

requirements-completed: [EVL-02]

actuals:
  tokens: 9000
  tasks: 3
  commits: 1
plan_head_before: ade975f6f2c02bb0618843e21c549f5e63cc970c
plan_head_after: e1941626786d3b9339b7eb8d058f342f3b6f29e6

coverage:
  - id: D1
    description: "Content-keyed lock, acquire rules, refusal log, access records, status CLI"
    requirement: EVL-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py"
        status: pass
    human_judgment: false
  - id: D2
    description: "XR-01: counter follows test membership only"
    requirement: EVL-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py#test_lock_key_invariant_to_dev_folds_and_serialisation"
        status: pass
    human_judgment: false
---

# Phase 5 Plan 15: Held-out Test Lock Summary

Content-keyed held-out test lock: one access counter per (task, test-set sha256), idempotent grants, reasoned new accesses, first-real-access confirmation, logged refusals, per-run access records and a read-only status CLI.

## Accomplishments

- `TestLock.from_cv_split_dict` validates schema `cv-split/1.0` and recomputes the test-set sha from `test.slide_ids`; the lock path ignores file sha, folds, seeds and serialisation.
- `acquire()` implements rules 1-3 under `FileLock(...).acquire(timeout_s=30)` with atomic `os.replace`; every refusal is logged and raises `TestAccessRefused`.
- `write_test_access_record` writes `<run_dir>/test/test_access.json` (`test-access/1.0`) with no absolute paths.
- Module imports stdlib plus wsi_ai runtime/task_config/run_manifest only; numpy and torch stay out of `sys.modules`.

## Test results

- `tests/test_test_lock.py`: 19 passed (the concurrency test ran, Linux, 2 processes x 10 accesses, indexes 1..20).
- `src/ai` full suite: 482 passed, 14 skipped (baseline 463/14 + 19).

## Deviations from Plan

**1. [Process] Single commit for all three tasks.** Tasks 1-3 share two files and the full rule set was written in one pass, so one `feat(05-15)` commit covers them; the tracer gate was satisfied by re-running the tracer tests green before expanding. No TDD RED-only commit was produced (TDD gate compliance: RED commit missing, flagged).

**2. [Style] ruff TRY004** on a `ValueError` for a non-mapping `test` block was suppressed with `noqa`, because the plan contract mandates `ValueError`.

**Total deviations:** 2 (process 1, style 1). **Impact:** none on behavior.

## Known Stubs

None.

## Threat Flags

None.

## Self-Check: PASSED

Both created files exist; commit e194162 is HEAD; all acceptance greps and plan verification commands pass.
