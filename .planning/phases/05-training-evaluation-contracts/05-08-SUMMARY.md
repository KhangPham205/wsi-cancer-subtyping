---
phase: 05-training-evaluation-contracts
plan: 08
subsystem: training
tags: [training-seam, run-training, paper-defaults, consumer-contract, xr-03, xr-02]
status: complete

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-07 trainer, 05-02 multi-part bags, 05-01 CVConfig constants, 05-14 protocol template"
provides:
  - "wsi_ai.training.runner: TrainingContext (frozen, subclassable), TrainingRunOutput, run_training, evaluate_ids, MissingFeaturesError, FeatureIdentityError, load_training_defaults, merge_training_config"
  - "experiments/configs/train_paper_defaults.yaml (train-defaults/1.0, R-11)"
affects: [05-03, phase-07, phase-09]

requirements-completed: [TRN-01, CV-02]

actuals:
  tokens: 14000
  tasks: 3
  commits: 4
plan_head_before: ade975f6f2c02bb0618843e21c549f5e63cc970c
plan_head_after: d59f261af717a29f9c8868b8d4b91dcb2bd3a690

key-files:
  created:
    - src/ai/wsi_ai/training/runner.py
    - src/ai/tests/test_training_runner.py
    - experiments/configs/train_paper_defaults.yaml
  modified:
    - src/ai/wsi_ai/training/__init__.py

key-decisions:
  - "run_training records the effective model config verbatim ({in_dim, num_classes, **model_overrides}), not ABMILConfig.to_dict(), so contract.model_config equals what the consumer specified"
  - "training_meta is merged and the contract validated (CheckpointError) before save_checkpoint, so an invalid cv block leaves no checkpoint directory"
  - "FeatureIdentityError / MissingFeaturesError are checked across train, val and every eval set together"

duration: ~25 min
completed: 2026-10-10
---

# Phase 5 Plan 08: Training seam Summary

`run_training` trains through `train_mil`, evaluates only the sets it is handed, and writes a validated, path-free 1.1 contract; a Phase 7-shaped frozen subclass and a Phase 9-shaped overrides-only variant both run through it unchanged, and the paper-default recipe cannot be used without an explicit learning rate.

## Accomplishments

- **Seam (Task 1, tracer):** `TrainingContext` (five required fields, rest defaulted, `model_overrides` via `default_factory`), `run_training`, `evaluate_ids`, count-only `MissingFeaturesError`, `FeatureIdentityError`; contract built with `public_task_dict`, encoders from part identities, `test_metrics` excluded.
- **Consumer shapes (Task 2):** `_CVLike(TrainingContext)` with cfg/test_ids/test_policy/lease and a `model_config` property runs end to end (effective hidden size, logits consistent with probabilities, lr/epoch_seconds/load_seconds history, extraction pin beats a newer cache, unsatisfiable pin raises). The variant test changes only architecture, selectors, model_overrides and encoder_roles.
- **Recipe (Task 3):** `train_paper_defaults.yaml` is the D-29 document with no device key; loader/merge raise `TrainingConfigError` for unknown keys or a missing `learning_rate`. `test_template_cv_block_equals_r41_configs` pins the committed template to `SITE_CV_5X3` / `PATIENT_SENSITIVITY_CV_5X3`.

## Observed two-part contract (SC-3 test)

Encoders enc_a (16) + enc_b (8), selection_metric val_loss, ReduceLROnPlateau, patience 3, 12 epochs max: `encoders[].role == ["part0", "part1"]`, `embedding_dim == 24`, `model_config.in_dim == 24`, history rows carry `lr`, `contract.validate() == []`.

## Tests

- `test_training_runner.py`: 13 collected, all pass (the 11 plan tests plus `test_missing_features_skip_warns_and_continues` and `test_mixed_identities_raise_feature_identity_error`).
- src/ai: 476 passed / 14 skipped (baseline 463/14). experiments: 3 passed / 1 skipped. src/backend not run (untouched). `wsi_ai.__file__` resolved inside the worktree.

## TDD note

Task 3 followed RED (`5fb6e00`, ImportError on the not-yet-existing loader; the template-mapping test passed immediately because 05-01/05-14 already provide it) then GREEN (`d59f261`). Tasks 1-2 are tracer/behavior tests of one function written together.

## Deviations from Plan

**1. [Process] Task 2 tests passed on first run.** `run_training` was written complete in Task 1 (roles, pins, training_meta are inseparable from the contract build), so Task 2 has a test-only commit (`0f9fc00`) with no separate implementation commit. No behaviour differs from the plan.

**2. [Process] Plan commit ledger file not written** (git-dir path outside the worktree is blocked); `plan_head_before` is the known spawn base, `commits` measured with `git rev-list --count ade975f..HEAD` (4).

**3. [Rule 2 - extra tests]** Added two tests beyond the plan list (skip mode, mixed identities) covering must_haves not otherwise exercised.

**Total deviations:** 3 process-level, none affecting code.

## Known Stubs

None.

## Threat Flags

None. T-05-20 (required_overrides, unknown keys, safe_load) and T-05-21 (public_task_dict, count-only message, validate-before-save) are covered by named tests.

## Self-Check: PASSED

- runner.py, test_training_runner.py, train_paper_defaults.yaml present; commits c1fdc8c, 0f9fc00, 5fb6e00, d59f261 on branch.
