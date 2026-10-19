---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 24
subsystem: training
tags: [gap-closure, gap-1, trainer, xr-03-exception, final-weights, tdd]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: GAP-1 user decision (protocol v3 refit keeps final weights), 07-VERIFICATION gaps
provides:
  - "TrainingConfig.restore_best opt-in (default True) so a protocol-v3 refit can keep the last epoch's weights"
  - "Seam-level proof that restore_best reaches checkpoint contract training.config and report training_config"
affects: [07-23, 07-28, 07-31, 07-32, protocol-v3-refit]

actuals:
  tokens: 6500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Opt-in behaviour flag appended as the LAST dataclass field with a default equal to prior behaviour"
    - "restore_best=False re-binds best_epoch/best_value/best_val from last-epoch bookkeeping so the TrainingResult return statement stays byte-unchanged"

key-files:
  created:
    - src/ai/tests/test_trainer_final_weights.py
  modified:
    - src/ai/wsi_ai/training/trainer.py

key-decisions:
  - "XR-03 exception, exactly one opt-in: TrainingConfig.restore_best (default True); no default, selection rule, early-stopping counter, scheduler or class weighting changed"
  - "restore_best must be a real bool; ints (0/1), strings and None raise TrainingConfigError so the recorded flag is unambiguous"
  - "With restore_best=False, best_epoch means 'epoch whose weights the model carries' (the last epoch), documented in a TrainingResult comment"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "TrainingConfig.restore_best opt-in: default True is behaviour-identical, False keeps the final epoch's weights and reports the last epoch's best_epoch/best_value/val_metrics/val_predictions"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_trainer_final_weights.py#test_default_and_explicit_restore_best_are_identical"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_trainer_final_weights.py#test_restore_best_false_keeps_final_epoch_weights"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_trainer_final_weights.py#test_restore_best_false_reports_last_epoch_values"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_trainer_final_weights.py#test_restore_best_must_be_a_bool"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_trainer_final_weights.py#test_to_dict_records_restore_best"
        status: pass
    human_judgment: false
  - id: D2
    description: "The opt-in is recorded in the checkpoint contract and report through run_training; CV, runner and pinned-history suites pass unchanged"
    requirement: BAS-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_trainer_final_weights.py#test_run_training_records_restore_best_false"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_trainer_final_weights.py#test_run_training_default_records_restore_best_true"
        status: pass
      - kind: unit
        ref: "pytest tests/test_trainer_scheduler.py tests/test_training.py tests/test_training_runner.py tests/test_cv_runner.py tests/test_contract_regression_pins.py"
        status: pass
    human_judgment: false

duration: 15min
completed: 2026-10-16
status: complete
---

# Phase 7 Plan 24: restore_best final-weights opt-in Summary

**One opt-in field, `TrainingConfig.restore_best` (default True), lets a protocol-v3 refit keep its final epoch's weights; every default and the CV path are proven unchanged (explicit XR-03 exception for GAP-1).**

## Performance

- **Duration:** about 15 min
- **Started:** 2026-10-16T14:42Z (approx.)
- **Completed:** 2026-10-16T14:57Z
- **Tasks:** 2
- **Files modified:** 2 (1 production, 1 new test file)

## Accomplishments
- `TrainingConfig.restore_best: bool = True` added as the last field; non-bool values (0, 1, "no", None) raise `TrainingConfigError`; `to_dict()` records it so every checkpoint `training.config` and report `training_config` states which weights were kept.
- `train_mil` tracks `last_value` / `last_val` each epoch; with `restore_best=False` it skips the best-state load and re-binds `best_epoch`, `best_value`, `best_val` from the last epoch, so the `TrainingResult(...)` return statement is byte-unchanged.
- Seven new tests (5 trainer-level, 2 seam-level through `run_training`); `test_default_config_history_unchanged` (both pinned histories), `test_val_loss_selection_restores_best_state` and `test_early_stopping_patience_on_val_loss` pass without edits.

## Task Commits

1. **Task 1: final-weights opt-in through train_mil, default proven unchanged (tracer, TDD)** - `c1163fb` (feat; subject carries "07-24" and "XR-03 exception")
2. **Task 2: opt-in reaches the checkpoint contract through run_training** - `8e9ba96` (test)

**Plan metadata:** committed separately as `docs(07-24): complete restore_best opt-in plan`.

## XR-03 exception record (for 07-23's exit check)

- Exactly one opt-in: `TrainingConfig.restore_best`, default True.
- trainer.py commits of this plan: `c1163fb` only (Task 2 touched tests only).
- `git diff --numstat` for trainer.py: 12 added, 2 removed (limit 40/6). Every `-U0` hunk names `restore_best`, `last_val` or `last_value`.
- `bag_dataset.py`, `runtime/paths.py`, `runtime/gpu_lease.py` and `experiments/configs/train_paper_defaults.yaml` untouched (empty `git diff --name-only`).

## Test counts

- Full `src/ai` suite: **1367 passed, 1 skipped** (07-21 baseline 1357 passed / 1 skipped; +10 = 7 test functions with the bool test parametrised over 4 values). The single skip is pre-existing (`tests/test_filelock.py:133`, Linux /proc).
- Tracer gate and Task 1 verify: `test_trainer_final_weights.py`, `test_trainer_scheduler.py`, `test_training.py` all pass (35 tests at the tracer stage).

## Decisions Made
- Followed the plan as specified; the only semantic choice made explicit is the documented meaning of `best_epoch` when `restore_best=False` (the epoch whose weights the model carries).

## Deviations from Plan

None - plan executed exactly as written. One process note, not a deviation: the tracer feedback gate for an interactive run would normally stop for a `checkpoint:human-verify`. The tracer's `<verify>` is a fully automated pytest command and `workflow.human_verify_mode` is the default (end-of-phase, no mid-flight halts), so the executor re-ran the tracer verify after the commit (pass) and continued; no human judgement was involved.

**Total deviations:** 0.

## Issues Encountered
- `ruff check` reports F811/PLR0402-style findings on the new test file; they are the same fixture re-export pattern already present in `test_trainer_scheduler.py` (`from test_training import synthetic_setup`), which the plan explicitly prescribes. Not changed.

## Known Stubs

None.

## Threat Flags

None. No new network, auth or file-access surface; T-07-84 and T-07-85 mitigations implemented as planned (default True with pinned-history tests green; flag recorded in contract and report).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- 07-23 Task 1 can check the XR-03 exception shape on the phase diff; 07-28 (runner) and the protocol v3 refit plans can set `restore_best=False` through the training config without touching `runner.py`.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-16*

## Self-Check: PASSED

- FOUND: src/ai/tests/test_trainer_final_weights.py, src/ai/wsi_ai/training/trainer.py
- FOUND commits: c1163fb, 8e9ba96
