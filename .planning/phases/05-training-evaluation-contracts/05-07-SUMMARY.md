---
phase: 05-training-evaluation-contracts
plan: 07
subsystem: training
tags: [trainer, reduce-on-plateau, early-stopping, grad-accumulation, logits, trn-01]
status: complete

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-06 wsi_ai.models.factory.build_model"
provides:
  - "trainer.LRSchedulerConfig (+coerce) and TrainingConfigError(ValueError)"
  - "TrainingConfig.lr_scheduler (coerced) and grad_accum_bags"
  - "train_mil(..., *, architecture='abmil') built through build_model; ReduceLROnPlateau stepped on finite val loss"
  - "history keys lr, epoch_seconds, load_seconds; evaluate_bags per-slide 'logits'"
affects: [05-08, phase-07, phase-09]

requirements-completed: [TRN-01]

actuals:
  tokens: 5200
  tasks: 3
  commits: 4
plan_head_before: e7e6422ecc2cc6a311dc7ca62de741cca2f2c0ef
plan_head_after: c656769

key-files:
  created:
    - src/ai/tests/test_trainer_scheduler.py
  modified:
    - src/ai/wsi_ai/training/trainer.py

key-decisions:
  - "Scheduler steps once per epoch on val_loss only when finite, whatever selection_metric is; no verbose kwarg"
  - "grad_accum_bags == 1 keeps the original zero_grad/backward/step-per-bag branch verbatim, so default numerics are bit-identical"

duration: 20 min
completed: 2026-10-10
---

# Phase 5 Plan 07: Trainer scheduler, accumulation and logits Summary

ReduceLROnPlateau (val-loss, finite-only), optional gradient accumulation, factory-built models, lr/timing history and raw logits in the trainer, with a literal pin proving a Phase 3 config trains exactly as before.

## Accomplishments

- History pin committed alone on the unmodified trainer (sha 77bf40e): `test_default_config_history_unchanged`, seed 4 / 3 epochs / cpu, rel=1e-5. Still green after all changes.
- `LRSchedulerConfig` / `TrainingConfigError` / extended `TrainingConfig` with validation and coercion (None | str | Mapping | instance); `to_dict()` nests the scheduler.
- `train_mil` uses `build_model`, steps the plateau scheduler (plateau test: lr 1e-3 x5 then 5e-4), logs lr changes, accumulates gradients (10 bags, k=4 gives 3 steps), records `lr`, `epoch_seconds`, `load_seconds`; `evaluate_bags` returns `logits`; `compute_class_weights` docstring corrected.

## Tests

- `test_trainer_scheduler.py`: 18 collected, all pass. src/ai suite: 415 passed / 14 skipped (baseline 397/14). `test_training.py` unchanged and passing. experiments: 3 passed / 1 skipped (note: ran against the main checkout's editable wsi_ai, not this worktree's code).

## Deviations from Plan

**1. [Process] Task 1 commit contains the full trainer implementation**
- Task 1 commit (17cc0cc) carries the trainer changes for Tasks 1 and 2 (written together); Task 2 and Task 3 commits (595afdb, c656769) contain their tests. No behaviour differs from the plan.

**2. [Environment] Tests run with `-o pythonpath=.`** because inline PYTHONPATH was refused in the worktree sandbox; `wsi_ai` resolved from the worktree src/ai (the new tests pass only with the worktree trainer).

**3. [Process] Plan commit ledger file not written** (path outside worktree is blocked); `plan_head_before` is the known spawn base e7e6422, `commits` measured by `git log e7e6422..HEAD` (4).

**Total deviations:** 3 process-level, none affecting code. 

## Known Stubs

None.

## Threat Flags

None.

## Self-Check: PASSED

- src/ai/tests/test_trainer_scheduler.py and trainer.py present; commits 77bf40e, 17cc0cc, 595afdb, c656769 on branch.
