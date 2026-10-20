---
phase: 11-knowledge-base-corpus-kg
plan: 11
subsystem: knowledge-base
tags: [pin, lock-file, immutable-raw, verify, read-only, offline, r-51, cli, ast-boundary]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg/11-05
    provides: sources CLI skeleton (build_parser, main, _COMMANDS), errors.run_cli payload_extra merge
  - phase: 11-knowledge-base-corpus-kg/11-10
    provides: Fetcher, StagedFetch, FetchOutcome, fetch_all_auto, staging layout, JATS licence helpers
provides:
  - fetch.pin_file/verify_pins with immutable raw versions and a sorted atomic lock
  - sources fetch/pin/verify sub-commands (KB-02 acquisition CLI)
  - LockBusyError to lock_busy/exit-4 mapping (D-06 completion)
  - AST import boundary keeping fetch out of app code
affects: [11-15 synthetic corpus, 11-17 check/diff, 11-27 real pins, 11-28 real pins, 12-graphrag-retrieval]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 23080
  tasks: 3
  commits: 5
  plan_head_before: 218f8cd5dc28974025f5922391ca969e6bdb3306
  plan_head_after: e3578c38c2650039b1ed2a2411a36c06485a9578

# Tech tracking
tech-stack:
  added: []
  patterns: [validate-before-write two-phase pin, whole read-modify-write under FileLock, V12-at-pin-time via shared _check_pin, worst-exit-code fetch summary]

key-files:
  created:
    - src/ai/tests/test_knowledge_pin_verify.py
    - src/ai/tests/test_knowledge_import_boundaries.py
  modified:
    - src/ai/wsi_ai/knowledge/fetch.py
    - src/ai/wsi_ai/knowledge/sources.py
    - src/ai/wsi_ai/knowledge/errors.py
    - src/ai/tests/test_knowledge_sources_cli.py

key-decisions:
  - "Whole pin read-modify-write runs under raw_root/.lock-pin (registry reloaded inside); loading the lock before acquiring loses concurrent updates"
  - "pin_file validates fully before touching the lock, so a V12 refusal writes nothing, not even the raw root"
  - "_PIN_LOCK_TIMEOUT_S=60 module constant keeps the must_haves pin_file signature exact and is monkeypatchable for the busy-path test"
  - "bot_check vocabulary pass/not_applicable/fail/not_checked (Q5 q5-keep); efetch rows prefer the staged JATS licence URL"
  - "Only --file is CWD-relative; --original-file resolves at the repo root (must_haves truth and D-17 win over the Task 2 action line)"
  - "Excluded --source-id fetch is refused fail-closed (fetch stages content, check/diff own change detection)"

patterns-established:
  - "Refusals before writes: read-only validation phase precedes lock acquisition for operator CLIs"
  - "CLI error payloads carry structured issues via payload_extra (mirrors 11-05 validate)"

requirements-completed: [KB-02]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "pin_file/verify_pins plus sources pin/verify: immutable raw versions, sorted atomic lock, read-only offline re-hash"
    requirement: "KB-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_pin_verify.py (16 tests)"
        status: pass
      - kind: integration
        ref: "tests/test_knowledge_pin_verify.py#test_verify_readonly_raw_dirs_no_writes_no_network"
        status: pass
    human_judgment: false
  - id: D2
    description: "Concurrent pins serialize on raw_root/.lock-pin; contention surfaces as lock_busy, exit 4"
    requirement: "KB-02"
    verification:
      - kind: integration
        ref: "tests/test_knowledge_pin_verify.py#test_concurrent_pins_serialize"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_pin_verify.py#test_pin_lock_busy_exit_4"
        status: pass
    human_judgment: false
  - id: D3
    description: "sources fetch --source-id/--all-auto with per-source rows and worst-exit-code partial failure"
    requirement: "KB-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_sources_cli.py#test_fetch_cli_source_id_and_all_auto"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_sources_cli.py#test_fetch_cli_partial_failure_exit_4"
        status: pass
    human_judgment: false
  - id: D4
    description: "AST import boundary: wsi_ai.knowledge.fetch reachable only from CLI modules, never app code"
    requirement: "KB-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_import_boundaries.py#test_fetch_only_reachable_from_cli"
        status: pass
    human_judgment: false

# Metrics
duration: 23min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 11: Pin/Verify/Fetch Acquisition CLI Summary

**KB-02 acquisition CLI: staged/manual/repo pins into immutable raw versions with V12 checks at pin time, an offline read-only verify, serialized locking, and the fetch sub-command behind an AST-enforced app-code boundary**

## Performance

- **Duration:** 23 min
- **Started:** 2026-10-18T18:34:40Z
- **Completed:** 2026-10-18T18:57:54Z
- **Tasks:** 3
- **Files modified:** 6

## Accomplishments

- `fetch.pin_file` promotes staging/manual/repo payloads to `raw/<id>/<version>/` via `.tmp-<8hex>` + rename, writes `fetch.json`, rewrites `sources.lock.yaml` atomically sorted, enforces V12 host rules through the shared `registry._check_pin` before any write, and treats same bytes as a byte-identical idempotent rewrite vs `raw_version_conflict` (exit 3) for changed bytes
- `fetch.verify_pins` re-hashes pins read-only/offline (R-51: `open(rb)` only, no mkdir, first `--raw-dir` match wins); the CLI raises `RawIntegrityError` for the first failure while listing all checks
- Concurrent pins serialize on `raw_root/.lock-pin` (whole read-modify-write under the lock, 60 s wait); contention exits 4 with `lock_busy` (D-06 completion beside `gpu_busy` in `errors.py`)
- `sources fetch --source-id/--all-auto` stages over 11-10's `Fetcher` with per-source rows (staging ts, sha256, bytes, licence url/quote with JATS licence preference, headers, Q5 `bot_check`); partial failure exits with the highest failure code; `main(argv, _transport)` test seam keeps tests offline
- AST boundary test pins `wsi_ai.knowledge.fetch` to `sources.py`/`cli.py`/`testing/synthetic.py` (pin_file only) over `src/ai/wsi_ai` and `src/backend/app`
- Full `src/ai` suite green (1693 collected, exit 0); plan verify commands all pass

## Task Commits

Each task was committed atomically (TDD tasks as RED `test()` then GREEN `feat()`):

1. **Task 1: Pin tracer** - `9735610` (feat)
2. **Task 2: Manual/repo pins, V12, lock, read-only verify**
   - RED tests - `2744b5b` (test; gate `RED_EVIDENCE_OK` on `test_same_bytes_pin_idempotent`)
   - GREEN implementation - `1ef03a6` (feat)
3. **Task 3: fetch sub-command and import boundary**
   - RED tests - `346d7ea` (test; gate `RED_EVIDENCE_OK` on `test_fetch_cli_source_id_and_all_auto`)
   - GREEN implementation - `e3578c3` (feat)

**Plan metadata:** pending `docs(11-knowledge-base-corpus-kg-11)` commit (this SUMMARY plus STATE/ROADMAP updates)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/fetch.py` - `PinCheck`, `pin_file` (+`_pin_entry`/`_build_pin`/`_write_lock`/`_clean_stale_tmp`), `verify_pins`, `_PIN_LOCK_TIMEOUT_S`
- `src/ai/wsi_ai/knowledge/sources.py` - `fetch`/`pin`/`verify` sub-commands, `_transport` seam, issue-enriched pin errors, JATS/bot-check row builders
- `src/ai/wsi_ai/knowledge/errors.py` - `LockBusyError` → `lock_busy`, exit 4
- `src/ai/tests/test_knowledge_pin_verify.py` - 16 pin/verify/lock tests (tracer + Task 2)
- `src/ai/tests/test_knowledge_sources_cli.py` - fetch CLI + pin/verify path tests (Task 3)
- `src/ai/tests/test_knowledge_import_boundaries.py` - AST boundary tests (Task 3)

## Decisions Made

- Whole pin read-modify-write under the lock with the registry reloaded inside: the first GREEN cut loaded the lock before acquiring and the concurrent test still showed a lost update (both exit 0, one pin missing); moving the load inside fixed it deterministically (3/3 repeat runs green)
- Validate-before-write two-phase pin: `FileLock` mkdirs the raw root on acquire, so Phase A validates everything (refusals write nothing) and Phase B mutates; helpers `_pin_entry`/`_build_pin`
- Stale `.tmp-*` cleanup is raw-root-recursive: the behavior test plants inside the version dir while the action text said source dir only; behavior contract wins
- `--original-file` resolves against the repo root like other path flags; only `--file` is CWD-relative (must_haves truth + CONTEXT D-17 win over the Task 2 action line)
- Excluded `--source-id` fetch refused fail-closed; single-source fetch failures propagate with their own exit code, all-auto raises the worst
- Test-local eutils `alt_url` for the efetch fixture entry: the shared fixture names only the article page so D-18 host refusal is correct; real entries carry fetch endpoints the same way (shared fixture untouched)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Lost update: registry load moved inside the FileLock**
- **Found during:** Task 2 GREEN verification (`test_concurrent_pins_serialize` still lost a pin with the lock in place)
- **Issue:** The lock serialized the publish but the lock file itself was read before acquiring, so two pins read the same pins and the second rewrite dropped the first
- **Fix:** `pin_file` acquires first, then reloads the registry inside the critical section; Phase A still validates before any write
- **Files modified:** `src/ai/wsi_ai/knowledge/fetch.py`
- **Verification:** concurrent test green 3/3 repeats; full file green
- **Committed in:** `1ef03a6` (part of task commit)

**2. [Rule 2 - Missing Critical] Refusals must not create the raw root**
- **Found during:** Task 2 GREEN verification (host-refusal test: `raw/` existed after the refusal)
- **Issue:** `FileLock.try_acquire` mkdirs parents on acquire, which ran before V12 validation
- **Fix:** two-phase pin (read-only Phase A incl. `_check_pin`, mutating Phase B under the lock)
- **Files modified:** `src/ai/wsi_ai/knowledge/fetch.py`
- **Verification:** refusal tests assert no raw dir and byte-identical lock
- **Committed in:** `1ef03a6` (part of task commit)

**3. [Rule 2 - Missing Critical] Pin errors surface lock issues structurally**
- **Found during:** Task 2 GREEN verification (`payload["issues"]` KeyError: refusal code unobservable)
- **Issue:** `pin_file`-raised `RegistryError` carried `lock_host_mismatch` only in memory
- **Fix:** `_call_pin_file` attaches `payload_extra.issues` (mirrors the 11-05 validate pattern in `errors.run_cli`)
- **Files modified:** `src/ai/wsi_ai/knowledge/sources.py`
- **Verification:** host tests assert `lock_host_mismatch` issue details
- **Committed in:** `1ef03a6` (part of task commit)

**4. [Rule 3 - Blocking] pytest console output rejected by the TDD gate; JUnit XML accepted**
- **Found during:** Task 2/3 RED evidence (`INVALID_RED`/`invalid_record`, unsupported format)
- **Issue:** The `tdd-red-evidence` classifier has no pytest-console adapter
- **Fix:** Re-ran targets with `--junitxml`; both gates returned `RED_EVIDENCE_OK`/`target_test_failed`. No product-code impact
- **Verification:** gate verdicts recorded below; in-repo record files removed after the verdict
- **Committed in:** n/a (process only)

---

**Total deviations:** 4 auto-fixed (1 bug, 2 missing-critical, 1 blocking/process)
**Impact on plan:** All required for correctness and provability. No scope creep: no new commands, flags, or lock fields beyond the must_haves.

## TDD Gate Compliance

- Task 2 RED: `RED_EVIDENCE_OK` (`target_test_failed` on `test_same_bytes_pin_idempotent`; 10 failed on planned assertions; `test_raw_version_conflict`, `test_verify_readonly_raw_dirs_no_writes_no_network`, `test_verify_raw_dir_first_match_wins` passed as Task 1 pre-coverage, investigated per fail-fast rule 1)
- Task 3 RED: `RED_EVIDENCE_OK` (`target_test_failed` on `test_fetch_cli_source_id_and_all_auto`; boundary + path tests passed as pre-coverage: import layout and absolute-path summaries predate Task 3)
- Commit chain per task: `test()` RED → `feat()` GREEN (no refactor commits needed)

## Issues Encountered

- The fixture efetch entry (`test_pmc_article`) names only the article page, so D-18 host refusal correctly blocks staging it; fetch tests use a tree copy with the eutils `alt_url` added. Real registry entries (11-09) must carry their fetch endpoints the same way or `fetch` will refuse them — flagged for 11-27/11-28, no code change here
- `test_synthetic_may_use_only_pin_file` skips until 11-15 creates `testing/synthetic.py` (intentional forward reference, not a defect)

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-02 acquisition CLI complete at I,S: fetch, pin (staging/manual/repo), verify with R-51 read-only/offline proof; `check`/`diff` land in 11-17, real pins in 11-27/11-28
- KB-02 requirement ID is shared with sibling plans (11-01/03/05/08/10/17/27/28/32); it must not read Complete until the last declaring plan lands (shared-ID gate)
- Ready for 11-13 (next plan in wave order per orchestrator dispatch)

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- All 6 created/modified key-files exist on disk (verified with `[ -f ]`)
- All 5 task commits are ancestors of HEAD (verified with `git merge-base --is-ancestor`)
- `commits: 5` measured via `git rev-list --count ${PLAN_HEAD_BEFORE}..HEAD` (before this SUMMARY commit)
