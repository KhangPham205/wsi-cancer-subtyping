---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 27
subsystem: evaluation-cli
tags: [gap-closure, gap-1, gap-3, protocol-v3, cr-01, run-cv, preregistration-chain, exit-9]

requires:
  - phase: 07-25
    provides: protocol.record_refit_rule, check_protocol_chain, refit_rule.canonical_refit_block / validate_refit_block / refit_epochs
  - phase: 07-17
    provides: pilot G, protocol v2 amendment, shared-hparams file
  - phase: 07-18
    provides: run_cv CV mode, cv_common preregistration, completed CV run loader
provides:
  - "run_cv.py --record-refit-rule RUN_DIR (v2 -> v3 from a complete CV run)"
  - "v3-aware verify_amendment / check_preregistration (returns refit_rule) / check_protocol"
  - "cv_common.cv_best_epochs(cv_run) -> list[int] (the input of refit_epochs)"
  - "cv_common.EXIT_REFIT_UNINFORMATIVE = 9 (refit_uninformative)"
  - "CR-01 for CV runs: refused_test_lock / refused_test_ids statuses, loader refuses a recorded held-out access"
  - "describe_architecture no longer crashes on a contract without dropout / dims (07-26 regression fix)"
affects: [07-28, 07-31, phase-09-preflight]

actuals:
  tokens: 12300   # chars/4 over the lines added by the four plan commits plus the regression fix (49,125 chars)
  tasks: 2
  commits: 5

tech-stack:
  added: []
  patterns:
    - "decide the held-out lock outcome before the completed manifest is written (CR-01)"
    - "v3 chain verified from byte-copies of the pilot run (v1) and the CV run (v2)"
    - "describe values the contract records; never default or print None"

key-files:
  created: []
  modified:
    - experiments/cv_common.py
    - experiments/run_cv.py
    - experiments/tests/test_run_cv.py
    - src/ai/tests/site_cohort_fixtures.py
    - src/ai/wsi_ai/models/model_card.py
    - src/ai/tests/test_model_card.py

key-decisions:
  - "A run that is not verified test-id-clean exits 4 (shared exit table); an incomplete run exits 2 (Task 1, shown to the user at the tracer gate)"
  - "describe_architecture describes only values the contract records; the torch default dropout 0.25 is never substituted (user-approved)"
  - "A refused manifest status (refused_test_lock / refused_test_ids) is caught by the loader's existing status != completed check (exit 2); the new recorded-access check (exit 4) guards a status-completed manifest that records a non-zero count"

requirements-completed: [BAS-02, BAS-04]

coverage:
  - id: D1
    description: "run_cv.py --record-refit-rule records v3 from the committed v2 and a complete test-id-clean CV run, with refusals (incomplete run, second record, run outside the runs dir, foreign split)"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_record_refit_rule_cli_writes_v3_and_check_protocol_passes"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_record_refit_rule_refusals"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every CLI accepts v2 and v3 in the cv and refit modes, verifies the v1 -> v2 -> v3 chain from the run copies, requires the canonical refit block on a real cohort, and returns refit_rule"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_preregistration_accepts_v2_and_v3_and_reports_the_refit_rule"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_v3_chain_refuses_a_tampered_or_missing_cv_copy"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_real_cohort_v3_requires_the_canonical_refit_block"
        status: pass
    human_judgment: false
  - id: D3
    description: "cv_best_epochs returns the unit best epochs as ints, accepts the real run's float-valued summary distribution and refuses non-integral, bool, short or mismatching input"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_cv_best_epochs_matches_the_unit_reports_and_the_summary"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_cv_best_epochs_accepts_a_float_valued_summary_distribution"
        status: pass
    human_judgment: false
  - id: D4
    description: "CR-01 for CV runs: a lock change writes refused_test_lock and exits 4 with no analysis; a dirty scan sets refused_test_ids; the loader refuses a recorded access"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_cv_lock_change_writes_refused_manifest_and_exits_4"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_dirty_scan_sets_refused_status"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_pilot_g_lock_change_writes_refused_manifest_and_exits_4"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_load_completed_cv_run_refuses_a_recorded_access"
        status: pass
    human_judgment: false
  - id: D5
    description: "EXIT_REFIT_UNINFORMATIVE = 9 with the stderr error name refit_uninformative"
    verification:
      - kind: other
        ref: "grep -n 'EXIT_REFIT_UNINFORMATIVE = 9' experiments/cv_common.py"
        status: pass
    human_judgment: false
  - id: D6
    description: "describe_architecture omits values the contract does not record (07-26 regression); V0's line is unchanged"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_architecture_description_omits_values_the_contract_does_not_record"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_card_for_a_contract_without_dropout_builds_and_validates"
        status: pass
    human_judgment: false

duration: 29min
completed: 2026-10-17
status: complete
---

# Phase 7 Plan 27: Protocol v3 through the CV CLIs and CR-01 for CV runs Summary

**`run_cv.py --record-refit-rule` records v3 from the committed v2 and a complete CV run, every preregistration check verifies the v1 -> v2 -> v3 chain from run copies, `cv_best_epochs` and exit 9 are in place, and a CV run whose lock count changed or whose directory leaked can no longer load as complete.**

## Performance

- **Duration:** about 29 min of wall clock across the continuation (Task 1 ran in the earlier executor session)
- **Started:** 2026-10-16T23:59:11+07:00 (after the previous plan's close-out)
- **Completed:** 2026-10-17T00:27:33+07:00 (last code commit)
- **Tasks:** 2, plus one user-approved regression fix
- **Files modified:** 6

## Accomplishments

- Task 1 (tracer, approved by the user): `--record-refit-rule RUN_DIR` (mutually exclusive with the pilot flags, `--config` only) requires a complete test-id-clean `cv_v0` run inside the runs dir, split and held-out shas equal to the config's (exit 3), a TRAINED-ON-REAL run and a git-clean v2 for a real cohort (exit 2), computes the E preview before any write, calls `record_refit_rule` (ProtocolError integrity -> 3, else 2), reloads and rechecks the chain and shared hparams, and prints `cv_run_id`, `protocol_version`, `v3_sha256`, `from_sha256`, `refit`, `refit_epochs_preview`, an empty `check_protocol_chain` and a reminder.
- `verify_amendment` verifies the whole v3 chain (pilot copy = v1, the CV run's v2 copy named by `amendments[1].cv_run_id`, `check_protocol_chain == []`); `check_preregistration` accepts v2/v3 in cv and refit modes and returns `refit_rule`; a real cohort's v3 `cv.refit` must equal the canonical block; `check_protocol` prints the v3 chain and `refit_rule` PASS lines.
- `cv_best_epochs` reads every unit report, accepts the real run's float-valued `best_epoch_distribution` (40.0, 53.0, ...), refuses non-integral, bool, short, duplicate or mismatching input; `EXIT_REFIT_UNINFORMATIVE = 9`.
- Task 2 (CR-01): `_run` and `_pilot_g` decide `lock_changed` before the manifest exists and write `refused_test_lock` (no reproducibility, no analysis); `_final_scan(run_dir, inputs)` is scan-only and sets `refused_test_ids` on a leak; `load_completed_cv_run` refuses (exit 4) a manifest whose `test_access_count` or `test_lock.access_count_after` is not the int 0.
- 07-26 regression fixed (see Deviations).

## Task Commits

1. **Task 1: Protocol v3 through the CLIs end to end (tracer)** - `cb91ca5` (feat)
2. **Regression fix (07-26, Rule 1, user-approved)** - `7ad0f6e` (fix; test and fix in one commit)
3. **Task 2: CR-01 for CV runs** (TDD) - RED `965aa97` (test), GREEN `a3069a1` (feat); no refactor commit needed

**Plan metadata:** the docs commit that carries this SUMMARY, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/cv_common.py` - exit 9, v3 chain verification, `cv_best_epochs`, `_is_zero` / `_lock_after_count`, CR-01 loader check
- `experiments/run_cv.py` - `--record-refit-rule`, `_record_refit_rule`, `RECORD_V3_REMINDER`, `_final_scan(run_dir, inputs)`, `_lock_changed` / `_raise_lock_changed`, refused statuses in `_run` and `_pilot_g`
- `experiments/tests/test_run_cv.py` - 7 Task 1 tests, 4 Task 2 tests (one extra: the pilot-G lock change)
- `src/ai/tests/site_cohort_fixtures.py` - `PERMISSIVE_GUARD`, `IMPOSSIBLE_GUARD`, `synthetic_refit_block`, `make_v3_protocol`
- `src/ai/wsi_ai/models/model_card.py` - `describe_architecture` describes only recorded values (torch-free, unchanged imports)
- `src/ai/tests/test_model_card.py` - regression tests for a contract without dropout and without the dims

## Decisions Made

- A run not verified test-id-clean exits 4 and an incomplete run exits 2 in `--record-refit-rule` (shared exit table).
- Architecture line: both dims -> `256/128`; only one -> `hidden 256` or `attention 128`; dropout only when recorded; no detail at all -> no parentheses. A default is never invented.
- Followed the plan for the loader: refused statuses are caught by the existing `status != completed` check (exit 2); the exit-4 recorded-access check is for a status-completed manifest carrying a non-zero or missing count, and a missing `test_lock` block also refuses.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] 07-26 regression: `describe_architecture` crashed on a contract without `dropout`**
- **Found during:** orchestrator verification before Task 2 (not in the plan's task list; user approved the fix at the tracer gate)
- **Issue:** `model_card.py::describe_architecture` (07-26, commit 69d37b3) formatted `config.get('dropout'):g` and raised `TypeError: unsupported format string passed to NoneType.__format__` when `model_config` had no `dropout`. `experiments/tests/test_experiment_scripts.py::test_train_evaluate_and_register` and `experiments/tests/test_train_mil_contracts.py::test_two_encoder_config_contract_11_registers` failed identically on the pre-07-27 HEAD. 07-26-SUMMARY.md's suite claims covered `src/ai` only and missed the experiments suite, which is how this slipped through.
- **Fix:** the line is built only from values the contract records; missing `dropout`, `hidden_dim` or `attention_dim` are omitted, never defaulted (the torch default 0.25 is deliberately not substituted) and never printed as `None`. V0's contract still gives `ARCHITECTURE_DESCRIPTION` exactly. `validate_model_card` compares against `describe_architecture(contract)`, so the drift check stays consistent (covered by a build-and-validate test).
- **Files modified:** `src/ai/wsi_ai/models/model_card.py`, `src/ai/tests/test_model_card.py`
- **Verification:** the two named tests and `tests/test_model_card.py` pass; the regression tests failed first with the same TypeError
- **Committed in:** `7ad0f6e`

**2. [Rule 2 - Missing critical] Extra pilot-G lock-change test**
- **Found during:** Task 2
- **Issue:** the plan applies the new ordering to `_pilot_g` but lists no test for it.
- **Fix:** added `test_pilot_g_lock_change_writes_refused_manifest_and_exits_4`.
- **Files modified:** `experiments/tests/test_run_cv.py`
- **Committed in:** `965aa97` (RED) / `a3069a1`

---

**Total deviations:** 2 auto-fixed (1 Rule 1 regression fix approved by the user, 1 Rule 2 test)
**Impact on plan:** no scope creep; the fix repairs a 07-26 defect that blocked the experiments suite, so Task 2's whole-suite acceptance criterion needed it.

## Issues Encountered

- A first draft of two Task 2 tests used `monkeypatch.undo()`, which also dropped the autouse runs-dir environment patch and failed with `RunDirError`. The tests now restore only `cv_common.read_lock`.
- Observation, not changed: if a run is both dirty and lock-changed, `_final_scan` raises first, so the status becomes `refused_test_ids` and the stderr reason is `test_ids_in_run_dir`; both exit 4 and the manifest still records `access_count_after`. The loader refuses either.

## Verification

- `cd experiments && ../src/backend/.venv/bin/python -m pytest -q tests`: 401 passed, 0 skipped (7 min 4 s).
- `cd src/ai && ../backend/.venv/bin/python -m pytest`: 1419 passed, 1 skipped (`tests/test_filelock.py:133`, Linux reads /proc), 2 min 52 s.
- Task 2 verify subset (`-k "lock or scan or recorded_access or pilot"`): 11 passed. Acceptance greps: `refused_test_lock|refused_test_ids` in `run_cv.py` print 6 lines; `EXIT_REFIT_UNINFORMATIVE = 9` and `--record-refit-rule` present.
- The real `eval_protocol.yaml` (still v2) and the real CV run `20261015-2325_cv_v0_1d848a6d` were not touched; `--record-refit-rule` was not run against them (07-31).

## TDD Gate Compliance

Task 2: RED `965aa97` (`test(07-27)`, failed because the manifest status was `completed` and the loader did not raise) then GREEN `a3069a1` (`feat(07-27)`). The regression fix has one `fix(07-26)` commit holding its failing-first tests and the fix (RED confirmed by running before editing).

## Known Stubs

None.

## Threat Flags

None. The new surface (`--record-refit-rule`) is covered by the plan's T-07-95 and T-07-97 mitigations; no new network or auth path.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was added.

## Next Phase Readiness

- 07-28 (refit_model.py) can call `check_preregistration("refit", ...)`, read `refit_rule` (None under v2, so a v2 refit is refused there), take E from `cv_best_epochs`, and exit 9 on an uninformative refit.
- 07-31 runs `--record-refit-rule` on the real CV run, commits v3 with the ADR-38 entry and checks `cv_best_epochs` on the real float-valued distribution.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-17*

## Self-Check: PASSED

All commits (cb91ca5, 7ad0f6e, 965aa97, a3069a1) found in git log; all six modified files exist; both suites green.
