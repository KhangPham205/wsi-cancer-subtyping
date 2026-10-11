---
phase: 05-training-evaluation-contracts
plan: 04
subsystem: runtime
tags: [paths, env-policy, test-isolation, parity, filelock, xr-08, pid-alive]

requires:
  - phase: 03-ai-analysis
    provides: feature_store._FileLock, backend Settings WSI_* env names, job_service worker launch
provides:
  - "wsi_ai.runtime.paths: repo-rooted, absolute-only WSI_* path policy, run-dir guards, leak checks, D-49 worker lock rule, --json probe"
  - "wsi_ai.runtime.filelock: FileLock (flock + O_EXCL fallback), LockBusyError, pid_alive, proc_start_ticks"
  - "autouse _isolate_wsi_env in all three pytest suites (src/ai, src/backend, experiments)"
  - "backend x CLI x worker path parity matrix with the single-gpu.lock-per-value-kind assertion"
affects: [05-09, 05-10, 05-11, 05-14, 05-15, phase-11, phase-12, phase-14]

actuals:
  tokens: 13000       # chars/4 over the added lines of non-.planning files (52119 chars)
  tasks: 3
  commits: 4          # MEASURED rev-list 7ff5c57..HEAD: 3 task commits + the orchestrator's decoupling docs commit 9bfcf51
plan_head_before: 7ff5c5795fc3ede8ab00c231a2cee7af7b9bfe76
plan_head_after: ebfc7638f5167fcc780e1e093f2aad082dda4420

tech-stack:
  added: []
  patterns:
    - "single env resolver (_env_dir): expanduser, absolute-only, unset/empty falls back to repo default, message never echoes the value"
    - "stdlib-only runtime modules (no numpy/torch import), asserted by subprocess tests"
    - "literal EXPECTED table keyed by (consumer, value kind, cwd) for cross-consumer parity"

key-files:
  created:
    - src/ai/wsi_ai/runtime/paths.py
    - src/ai/wsi_ai/runtime/filelock.py
    - src/ai/tests/test_runtime_paths.py
    - src/ai/tests/test_filelock.py
    - src/backend/tests/test_paths_parity.py
    - src/backend/tests/test_repo_hygiene_runtime_state.py
    - experiments/conftest.py
    - experiments/pytest.ini
  modified:
    - src/ai/wsi_ai/features/feature_store.py
    - src/ai/tests/conftest.py
    - src/backend/tests/conftest.py
    - src/frontend/tests/browser/global.setup.ts
    - .gitignore

key-decisions:
  - "Experiments suite isolation lives in Phase-5-owned experiments/conftest.py + experiments/pytest.ini; Phase 4's experiments/tests/conftest.py is never created or edited (05-DECOUPLING.md)"
  - "Runtime-state hygiene cases live in a new test_repo_hygiene_runtime_state.py and a top-of-file .gitignore block; Phase 4's test_repo_hygiene.py and Phase 1 data/ block untouched"
  - "feature_store._FileLock subclass keeps both historical FeatureCacheBusyError messages by choosing on FileLock.uses_flock()"
  - "Absolute-WSI_JOBS_DIR parity cells use the tmp base dir itself as jobs dir, so the expected lock is <tmp>/gpu.lock exactly as SF-4 states"

patterns-established:
  - "Later phases extend _isolate_wsi_env in place (07-01 adds WSI_PROCESSED_DIR, WSI_MODELS_DIR); Phase 11/12 append rows to PATH_CONSUMERS"
  - "Edits to CRLF source files preserve CRLF; new files are written CRLF to match neighbours"

requirements-completed: [RUN-01]

coverage:
  - id: D1
    description: "wsi_ai.runtime.paths implements the full D-01/D-02 API (absolute-only env policy, repo-root defaults, run-dir guards, leak check, D-49 worker lock rule) and a --json CLI probe that exits 2 on relative values"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runtime_paths.py"
        status: pass
    human_judgment: false
  - id: D2
    description: "All three pytest suites run under an autouse _isolate_wsi_env (closed Ollama port, tmp WSI_JOBS_DIR / EVAL_LOCKS_DIR / SPLITS_DIR / EXPERIMENTS_RUNS_DIR); real data/ tree untouched"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_paths_parity.py#test_isolation_fixture_active"
        status: pass
      - kind: command
        ref: "pytest experiments/tests --setup-plan lists _isolate_wsi_env; git status --porcelain data/ empty"
        status: pass
    human_judgment: false
  - id: D3
    description: "18-cell backend x CLI x worker parity matrix proves one acceptance/refusal policy and at most one gpu.lock per WSI_JOBS_DIR value kind (SF-4)"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_paths_parity.py#test_paths_parity"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_paths_parity.py#test_single_gpu_lock_per_value_kind"
        status: pass
    human_judgment: false
  - id: D4
    description: "One stdlib-only advisory FileLock plus Windows-safe pid_alive shared by the feature cache, the future GPU lease and test lock; feature cache locking unchanged"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_filelock.py"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_feature_cache_and_extraction.py (19 passed, before and after)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Linux-only behaviour (kernel-released flock after holder death, /proc start-ticks PID-reuse guard) is implemented but could not be exercised on the Windows executor host"
    requirement: RUN-01
    verification: []
    human_judgment: true
    rationale: "test_lock_released_when_holder_process_dies and test_proc_start_ticks_parses_comm_with_parens are skipif guarded; they must be run on the Linux reference host"

duration: 25min (continuation session) plus the earlier Task 1 session
completed: 2026-10-06
status: complete
---

# Phase 5 Plan 04: Path policy, suite isolation, parity matrix and shared file lock Summary

**Repo-rooted absolute-only WSI_* path module with a CWD-independent `--json` probe, autouse env isolation in all three pytest suites, an 18-cell backend x CLI x worker parity matrix proving one `gpu.lock` per configuration, and a single stdlib file-lock plus Windows-safe `pid_alive`.**

## Performance

- **Duration:** about 25 min for this continuation (Tasks 2-3); Task 1 was done in an earlier session
- **Completed:** 2026-10-06
- **Tasks:** 3 of 3
- **Files:** 8 created, 5 modified (13 plan-owned files, all inside the plan's `files_modified` list)

## Accomplishments

- `wsi_ai.runtime.paths` (Task 1, `3f6e227`): one `_env_dir` resolver for every WSI_* directory (expanduser, absolute-only, unset or empty means repo default), run-dir guards, `assert_no_absolute_paths`, `worker_gpu_lock_path` (D-49 rule) and `python -m wsi_ai.runtime.paths --json` (exit 2, one stderr line, no traceback on a relative value). 30 passed, 1 skipped (symlink privilege).
- `_isolate_wsi_env` autouse fixture in `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` and the new Phase-5-owned `experiments/conftest.py` (loaded through `experiments/pytest.ini`); `WSI_OLLAMA_HOST` closed-port line added to the Playwright backend env.
- `test_paths_parity.py`: 18 parametrised cells plus `test_single_gpu_lock_per_value_kind` (SF-4), `test_backend_dirs_match_helpers_from_launch_cwd`, `test_backend_relative_jobs_dir_is_cwd_relative` (documents why D-49 exists) and `test_isolation_fixture_active`.
- `wsi_ai.runtime.filelock`: `FileLock`, `LockBusyError`, `pid_alive` (OpenProcess/GetExitCodeProcess on Windows, `os.kill` plus start-ticks on POSIX) and `proc_start_ticks`; `feature_store._FileLock` is now a subclass with both historical messages preserved.
- `data/eval_locks/` is git-ignored through a top-of-file `.gitignore` block, checked by `test_repo_hygiene_runtime_state.py`.

## Task Commits

1. **Task 1: path policy tracer (paths.py + test_runtime_paths.py)** - `3f6e227` (feat)
2. **Task 2: suite isolation fixtures and parity matrix** - `227e72b` (test)
3. **Task 3: shared FileLock/pid_alive, feature-store subclass, hygiene cases** - `ebfc763` (feat)

**Plan metadata:** committed separately (docs: complete plan).

Creating commit of `paths.py` carries `05-04`: `git log --diff-filter=A --format=%s -- src/ai/wsi_ai/runtime/paths.py` prints exactly one subject, `feat(05-04): add repo-rooted absolute-only path policy (wsi_ai.runtime.paths)`.

## Parity cell table as observed

All 18 cells matched the literal `EXPECTED` table. `backend` = backend Settings DB path through the D-49 rule; `cli` = `python -m wsi_ai.runtime.paths --json`; `worker` = `worker_gpu_lock_path` on the jobs dir a launcher would pass.

| WSI_JOBS_DIR | CWD | backend | cli | worker |
|---|---|---|---|---|
| unset | src/backend | `<repo>/data/jobs/gpu.lock` | same | same |
| unset | tmp outside repo | refused (CWD-relative jobs dir outside repo) | `<repo>/data/jobs/gpu.lock` | same |
| absolute | src/backend | `<tmp>/gpu.lock` | same | same |
| absolute | tmp outside repo | `<tmp>/gpu.lock` | same | same |
| relative | src/backend | refused | refused (exit 2) | refused |
| relative | tmp outside repo | refused | refused (exit 2) | refused |

Accepted lock sets per value kind: unset gives exactly `{<repo>/data/jobs/gpu.lock}`, absolute gives exactly `{<tmp>/gpu.lock}`, relative gives the empty set (SF-4).

## Suite counts (Windows executor host, `-o addopts=""`)

| Suite | Baseline (9bfcf51) | After this plan |
|---|---|---|
| `src/ai` | 237 passed, 1 skipped | 244 passed, 3 skipped |
| `src/backend` | 72 passed, 13 skipped, 3 failed | 98 passed, 13 skipped, 3 failed |
| `experiments` | 4 passed | 4 passed |
| `test_feature_cache_and_extraction.py` | 19 passed | 19 passed |

The 3 backend failures are the pre-existing Windows-only ones (`test_job_service.py` x2 via `os.kill(pid, 0)` WinError 87, `test_registry.py::test_symlink_escape_skipped` WinError 1314); no new failure. New skips: `test_lock_released_when_holder_process_dies` (needs fcntl) and `test_proc_start_ticks_parses_comm_with_parens` (needs /proc). `git status --porcelain data/` is empty after every run.

## Files Created/Modified

- `src/ai/wsi_ai/runtime/paths.py` - path policy, guards, probe (Task 1)
- `src/ai/wsi_ai/runtime/filelock.py` - FileLock, LockBusyError, pid_alive, proc_start_ticks
- `src/ai/tests/test_runtime_paths.py`, `src/ai/tests/test_filelock.py` - unit tests
- `src/backend/tests/test_paths_parity.py` - parity matrix
- `src/backend/tests/test_repo_hygiene_runtime_state.py` - git-ignore cases for runtime state
- `experiments/conftest.py`, `experiments/pytest.ini` - Phase-5-owned experiments isolation
- `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` - `_isolate_wsi_env`
- `src/frontend/tests/browser/global.setup.ts` - `WSI_OLLAMA_HOST` env line
- `src/ai/wsi_ai/features/feature_store.py` - `_FileLock(FileLock)` subclass, unused `os` import removed
- `.gitignore` - top-of-file `/data/eval_locks/` block

## Decisions Made

- Followed the amended (decoupled) plan: no Phase 4-owned file was created or edited (`experiments/tests/conftest.py`, `test_repo_hygiene.py`, the Phase 1 `data/` block of `.gitignore`).
- `_FileLock.acquire` selects between the two legacy messages with `FileLock.uses_flock()`, so messages stay byte-identical on both POSIX and the O_EXCL fallback.
- In the absolute-value parity cells the jobs dir is the tmp base itself (not a subfolder) so the expected lock is literally `<tmp>/gpu.lock`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Removed now-unused `import os` from feature_store.py**
- **Found during:** Task 3
- **Issue:** after moving the lock body to `filelock.py`, `os` had no remaining use in `feature_store.py` (ruff F401)
- **Fix:** dropped the import; the 19 feature-cache tests still pass
- **Files modified:** src/ai/wsi_ai/features/feature_store.py
- **Committed in:** `ebfc763`

**2. [Process] TDD tasks committed once per task, not as separate RED/GREEN commits**
- The plan is `type: execute` (not `type: tdd`), and the orchestrator asked for one atomic commit per task. RED evidence was still observed locally: `test_runtime_state_is_git_ignored[data/eval_locks/t/x.json]` failed on its assertion before the `.gitignore` block was added, then passed. The parity matrix and filelock tests exercise code that did not exist (filelock) or that Task 1 already shipped (parity), so the parity tests passed on first run by design.

---

**Total deviations:** 1 auto-fixed (Rule 3), 1 process note. **Impact:** none on behaviour or scope.

## Issues Encountered

- The plain `python` on the executor PATH is a broken launcher; all commands used the project venv (`src/backend/.venv/bin/python`).
- `npx playwright test` was not run: it needs browsers and live servers and the only change is one env line in `global.setup.ts`. `npx tsc --noEmit` in `src/frontend` was run and printed no errors.
- `plan_head_before` is `7ff5c57` (the commit before Task 1), so the measured commit count of 4 includes the orchestrator's decoupling docs commit `9bfcf51`; the plan itself made 3 task commits.
- The estimate was 90000 tokens; the realized diff measures about 13000 tokens on the same chars/4 scale (the estimate counted reading and verification effort, the actuals count only the diff).
- Pre-existing ruff findings in `feature_store.py` (PYI034 on `FeatureCacheWriter.__enter__`, S110/BLE001 around line 421) and `paths.py` (PIE810) were left untouched as out of scope.

## Known Stubs

None.

## Threat Flags

None. The new surface (path env policy, run-dir guards, test isolation) is exactly what the plan's threat model T-05-10..T-05-13 covers.

## User Setup Required

None - no external service configuration required.

## Not verified on this host

- Kernel-released `flock` after the holder dies, and `/proc/<pid>/stat` start-ticks parsing against a real process, are Linux-only; their tests skip here and must be re-run on the Linux reference host after the merge.
- The Windows `O_EXCL` fallback does not self-heal after a crash (documented in the `filelock.py` docstring).

## Next Phase Readiness

- 05-09 (GPU lease), 05-10 (worker wiring of `worker_gpu_lock_path`), 05-11, 05-14 and 05-15 can import `paths` and `filelock`.
- Phase 11 must wait for 05-04, 05-09 and 05-10; it appends a `KnowledgeSettings` row to `PATH_CONSUMERS` (Phase 12 a `RetrievalSettings` row).
- After the Phase 4 merge: optionally fold `test_repo_hygiene_runtime_state.py` into `test_repo_hygiene.py` and drop the redundant `/data/eval_locks/` rule.

## TDD Gate Compliance

Plan type is `execute`; the RED/GREEN gate sequence is not enforced. See the process note above.

## Self-Check: PASSED

- All created files exist; commits `3f6e227`, `227e72b`, `ebfc763` are on `phase05`.
- Acceptance greps: 21 `def` helpers in `paths.py`, 4 definitions in `filelock.py`, 18 collected `test_paths_parity[...]` cells, 1 `_isolate_wsi_env` per conftest, 0 `fcntl.flock` in `feature_store.py`, exactly one `WSI_OLLAMA_HOST` line in `global.setup.ts`, `git check-ignore` succeeds for both runtime-state paths, no 05-04 commit touches `experiments/tests/conftest.py`.

---
*Phase: 05-training-evaluation-contracts*
*Completed: 2026-10-06*
