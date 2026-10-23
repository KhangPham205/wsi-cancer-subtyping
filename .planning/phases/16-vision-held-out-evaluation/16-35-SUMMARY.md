---
phase: 16-vision-held-out-evaluation
plan: 35
subsystem: evaluation
tags: [gap-closure, g-2, second-access, spent-lock, new-test-access, test-lock, synthetic-only, d-02, d-07, d-09, d-27, d-40]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-11 preflight, 16-15 seed-refits and freeze, 16-17 run stage, 16-20 reasoned second access at the run stage, CR-01 _refuse_spent_run_dir, CR-02 restart disclosure"
provides:
  - "--new-test-access --reason accepted by evaluate_test.py --stage preflight, seed-refits and freeze: a spent lock (count >= 1) is read only, never written, and a new run directory can be prepared for access 2"
  - "preflight.json and run_manifest new_test_access {reason, lock_access_count_at_preparation, prepared_access_index, prepared_at}; PREFLIGHT_NEW_ACCESS_LABEL; 'new_test_access' in _CARRIED_MANIFEST_KEYS"
  - "Reason code subject_already_accessed (exit 4): a frozen set that is already a recorded access is refused at freeze and, from another run directory, at run; the CR-02 same-directory restart is unchanged"
  - "_check_prepare_modes, _check_new_access_reason, _check_prepared_reason (reason and lock-count drift, exit 2 before the lock), _refuse_accessed_subject"
  - "run_ablation / refit_model allow_spent_lock keyword (default False) so the seed refits can read a spent lock"
affects: [16-36, 16-37, 16-38]

estimate:
  tokens: 70000
  tasks: 3
actuals:
  tokens: 13300
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Read-only preparation stages accept a spent lock only through an explicit flag plus reason, recorded in the run's own preflight and re-checked (reason, lock count) at every later stage before the lock"
    - "One production TestLock.acquire call stays inside _acquire_access; a spy plus lock-bytes equality proves preparation never writes the lock"

key-files:
  created: []
  modified:
    - "experiments/evaluate_test.py"
    - "experiments/tests/test_evaluate_test.py"
    - "experiments/run_ablation.py"
    - "experiments/refit_model.py"

key-decisions:
  - "16-35: a run prepared at lock count N is refused at seed-refits, freeze and run when the count is no longer N (exit 2 config_invalid naming both counts, before the lock) so prepared_access_index never disagrees with the access the run gets; the restart of the run's own incomplete publish (subject recorded with this run dir as first run id) is not a drift"
  - "16-35: subject_already_accessed is raised through _fail like test_lock_busy, so REASON_EXIT (the D-40 table test) is unchanged and no new exit code exists"
  - "16-35: the reason is privacy-scanned (exit 3 sanitisation_failed, finding kinds only) at the preparation stages and before the run-stage acquire; the length rule at the run stage stays with TestLock (the 16-20 test pins it)"
  - "16-35: the legacy path stays: a run preflighted at count 0 without the flag and run later with --new-test-access --reason still works (no new_test_access record, the flag is decided by TestLock)"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "On the trained-provenance synthetic world, after access 1 a new run directory passes preflight, freeze and run with --new-test-access --reason and becomes access 2 (lock count 2, indices [1, 2], distinct subject shas, reason in the lock, the test_access record and the manifest, every label 'test accessed 2 time(s)', access-1 files byte-identical, run id keeps the YYYYMMDD-HHMM_heldout_<sha8> form)"
    requirement: EVV-01
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_second_access_prepared_after_the_first_with_reason"
        status: pass
    human_judgment: false
  - id: D2
    description: "Preflight and freeze never call TestLock.acquire and leave the lock bytes and refusals unchanged; the run stage makes the one acquire; grep gate shows one production lock.acquire( and four _acquire_access( occurrences"
    requirement: EVV-01
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_second_access_prepared_after_the_first_with_reason"
        status: pass
      - kind: other
        ref: "grep -v '^\\s*#' experiments/evaluate_test.py | grep -c 'lock\\.acquire(' = 1; grep -c '_acquire_access(' = 4"
        status: pass
    human_judgment: false
  - id: D3
    description: "Refusals before the lock with the lock byte-identical: 9 vs 10 non-space reason characters, flag without reason, lone reason, privacy-flagged reason, count 0 with the flag (lock file not created), spent run directory never reopened"
    requirement: EVV-01
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_prepare_new_access_refusals_leave_the_lock_untouched, #test_prepare_new_access_needs_a_recorded_first_access, #test_new_access_flag_never_reopens_a_spent_run_dir"
        status: pass
    human_judgment: false
  - id: D4
    description: "A recorded subject is never a second access from another run directory (subject_already_accessed at freeze and run); the prepared reason must match at every stage; a lock-count drift is refused before the lock while the CR-02 restart is accepted"
    requirement: EVV-01
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_subject_already_accessed_is_refused_at_freeze_and_run, #test_prepared_reason_must_match_across_stages, #test_prepared_count_drift_is_refused_before_the_lock"
        status: pass
    human_judgment: false
  - id: D5
    description: "Seed refits run on a spent lock only for a prepared new access with the same reason; the lock is byte-identical afterwards; without the flag exit 4, other reason exit 2"
    requirement: EVV-01
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_seed_refits_accept_a_spent_lock_only_for_a_prepared_new_access"
        status: pass
    human_judgment: false

duration: 100min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 35: Spent-lock preparation of a second test access (--new-test-access --reason) Summary

**D-02's second-access flow can now be prepared after access 1: `evaluate_test.py` preflight, seed-refits and freeze accept a spent lock only with `--new-test-access --reason` (read only, no acquire), the run stage makes the one acquire as counted access 2, and a frozen set that is already an access is refused from any other run directory (`subject_already_accessed`); proven on the synthetic world only.**

## Performance

- **Duration:** about 100 min wall time, 59 of them the whole-module run (the single tracer test alone takes about 3 min because it unlocks access 1 first)
- **Tasks:** 3 (a tracer, two TDD auto tasks)
- **Files:** 4 modified, none created

## Accomplishments

- **Task 1 (tracer, 9c45be2):** `STAGE_FLAGS` gives `preflight`, `seed-refits` and `freeze` the pair `new_test_access`/`reason`. `_check_prepare_modes` (exit 2 for a lone flag or lone reason) and `_check_new_access_reason` (length rule exit 4, privacy scan exit 3, finding kinds only in the message) run before anything is read. The preflight calls `check_lock_state(..., allow_spent=flag)`, refuses count 0 with the flag, and writes `new_test_access` into `preflight.json` (new label `PREFLIGHT_NEW_ACCESS_LABEL`), the run manifest (carried across stage rewrites) and the stdout summary. `_check_prepared_reason` re-checks reason and lock count at seed-refits, freeze and run; `_refuse_accessed_subject` reads the lock through `accesses()` only and is called in `_freeze` (no restart allowed) and `_unlock` (CR-02 restart allowed). The tracer `test_second_access_prepared_after_the_first_with_reason` spies on `TestLock.acquire` (0 calls in B's preflight and freeze, 1 in its run) and compares lock bytes.
- **Task 2 (test, d862adb):** the six behaviour tests pin the refusals; every refusal test asserts the lock bytes (and refusals) equal before and after, which is stricter than the sha256 the criterion names. The 9-versus-10 boundary, blank reason, lone flag, lone reason, privacy-flagged reason (`TCGA_BARCODE`, no text echoed), count 0 with the flag (no lock file), the spent run directory (preflight.json byte-identical, no `preflight.failed.*`), same subject at freeze and run (also with the flag), reason mismatch across stages, a run preflighted without the flag, and the count drift with the CR-02 restart accepted.
- **Task 3 (5072c13):** the seed-refit test; see Deviations for the extra production change it needed. The whole `test_evaluate_test.py` module passes.

## Verification

- Task 1 verify selection (tracer, 16-20 test, 16-11 and CR-01 tests, reason table, flag tests, restart and lock-holder tests): 10 passed.
- Task 2 verify selection (8 tests): 7 passed and 1 failed in the first run, then the failing new test (my assertion matched the substring `TCGA` inside the kind name `TCGA_BARCODE`) fixed in the test and re-run: 1 passed.
- Task 3 verify selection: 2 passed. Whole `experiments/tests/test_evaluate_test.py` in the background: `.rc` 0, junit 85 cases, 0 failed or errored (77 before plus the eight new tests), 59 min 23 s.
- `experiments/tests/test_refit_register.py` and `test_ablation.py -k "refit or lock"`: 65 passed (the `allow_spent_lock` default keeps their behaviour).
- Acceptance greps: `subject_already_accessed` 3 occurrences, one production `lock.acquire(`, four `_acquire_access(` occurrences.
- The real lock `data/eval_locks/tcga_nsclc_luad_lusc/809bb4c7...json` still has access_count 1, 0 refusals, sha256 prefix `51def041` (same as before this plan). No command touched the real held-out test, the real lock or the spent run `20261021-0558_heldout_74321782`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Seed refits refused a spent lock in two helpers outside `files_modified`**
- **Found during:** Task 3 (the RED seed-refits test failed with `test_lock_count_nonzero ... the ablation needs 0`)
- **Issue:** `run_ablation.refit_variant_with_seed` runs `_run_preflight`, whose `_check_lock` exits 4 for any count != 0, and `refit_model.refit_from_cv_run` reads the lock with `lock_status(require_unaccessed=True)`; the Task 1 wiring in `evaluate_test.py` alone cannot let the seed refits run on a spent lock, which the must-have truths require.
- **Fix:** a keyword `allow_spent_lock: bool = False` through `_check_lock`, `_run_preflight`, `refit_variant_with_seed` and `refit_from_cv_run` (which passes `require_unaccessed=not allow_spent_lock` to the existing `cv_common.lock_status` parameter). `_seed_refits` passes it only with `--new-test-access` (so existing test stubs of `refit_variant_with_seed` see no new kwarg). The lock is still only read and the refit core still refuses (`refused_test_lock`) when its count moves; training inputs are unchanged (`split.refit` only, D-08).
- **Files modified:** `experiments/run_ablation.py`, `experiments/refit_model.py`, `experiments/evaluate_test.py`
- **Verification:** the Task 3 test, the whole module and `test_refit_register.py` plus `test_ablation.py -k "refit or lock"` (65 passed)
- **Commit:** 5072c13

**2. [Process] Commit trailer** — the orchestrator note asked for `Co-Authored-By: Claude Opus 5.5`, the harness attribution reminder for this session names `Claude Sonnet 5.5`. The commits carry the Sonnet 5.5 trailer (the model that wrote them); the first commit was amended once for this before anything was pushed.

**Total deviations:** 1 auto-fixed (Rule 3), 1 process note. **Impact:** two files outside the plan's `files_modified` gained a default-off keyword; no behaviour changes without `--new-test-access`.

No pre-existing assertion needed changing: the two flag tests (`test_unused_stage_flags_and_bad_config_exit_2`, `test_seed_refits_need_a_preflight_and_take_only_their_flags`) still pass because the new usage errors are exit 2 `config_invalid` and name the flag.

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat model (T-16-121..T-16-126); the new flag surface on three stages is the mitigated surface of T-16-121.

## Self-Check: PASSED

- Commits 9c45be2, d862adb and 5072c13 exist (`git log`); the four modified files are present; no file was deleted by any commit.
- Real lock unchanged (access_count 1, sha256 prefix 51def041).

## Next Phase Readiness

Ready for 16-36 (reruns the module later) and 16-37 (touches `test_lock.py`; this plan did not change it). 16-38 documents the changed D-07 count-0 contract of the three preparation stages. EVV-01 is not marked complete here (sibling gap plans still declare it).
