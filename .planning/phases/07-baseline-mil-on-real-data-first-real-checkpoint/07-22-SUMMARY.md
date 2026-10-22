---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 22
subsystem: real-data-checkpoint
tags: [real-data, refit, halted, register-not-done, early-stopping, protocol-v3-pending, main-checkout]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-21 real V0 CV run 20261015-2325_cv_v0_1d848a6d (temperature T, cv/summary.json), 07-18 refit_model.py / register_model.py, 07-11 real backend test"
provides:
  - "Git-ignored refit run 20261016-1203_refit_v0_1d848a6d kept as evidence (report.json, run_manifest.json, config.yaml, checkpoint/); NOT registered"
  - "Halt record: the pre-registered refit procedure early-stopped on the initial loss plateau, producing an essentially untrained checkpoint"
affects: [07-23 results docs (blocked), phase-09 run_ablation (needs a registered V0), phase-10, phase-13, phase-16 frozen test set (V0 member)]

actuals:
  tokens: 2900
  tasks: 1
  commits: 0

tech-stack:
  added: []
  patterns: []

key-files:
  created: []
  modified: []

key-decisions:
  - "07-22 is halted at a designed stop after the refit and before registration; nothing is registered, the refit run dir is kept untouched as evidence"
  - "Any change to the refit rule (fixed epoch count such as the CV-median best epoch, a minimum epoch count, or a larger refit patience) is a pre-registered-procedure change that needs protocol_version 3 plus a DECISIONS entry, planned via /gsd-plan-phase 7 --gaps - not an executor retry"

requirements-completed: []

duration: not recorded (halt-recording continuation only; the refit itself took about 23 s of GPU lease hold)
completed: 2026-10-16
status: halted
---

# Phase 7 Plan 22: Refit, register, real backend test and app check - HALTED before registration

**The V0 refit ran to completion (exit 0) but early-stopped at epoch 7 with best epoch 2 on the initial loss plateau (inner-val loss about 0.694, ROC-AUC 0.531), so the checkpoint is essentially untrained; on the user's decision ("Stop, plan the fix") nothing was registered and the refit-rule change is left to a protocol v3 plan.**

All numbers below are copied from the git-ignored run directory `experiments/runs/20261016-1203_refit_v0_1d848a6d` (`report.json`, `run_manifest.json`, `config.yaml`). Label for every refit number: **inner-validation / training-set figure on the development set - not a held-out result and not a statement about diagnosis.** Counts and 12-hex prefixes only; no slide ids, barcodes or paths.

## Status: HALTED (designed stop, not complete)

Plan 07-22 is not complete. Task 1 (approval) was answered, Task 2 (tracer: refit, register, real backend test) stopped after the refit and before registration, Task 3 (app restart, real API smoke, visual check) was not started.

## User decisions (verbatim)

1. **Task 1, approval of the V0 refit and its permanent registration:** `approve`. The shortcut-review trigger did not fire: real CV ROC-AUC mean 0.7393518518518517 from `cv/summary.json` is at or below the 0.95 trigger, so no shortcut-review note was required.
2. **Blocking-human checkpoint after the refit** (options presented: "Stop, plan the fix (Recommended)", "Amend refit rule now", "Register as-is + note"): `Stop, plan the fix (Recommended)`.

## Refit evidence (from the run files only)

| Item | Value |
|------|-------|
| Run id | `20261016-1203_refit_v0_1d848a6d` (kind `refit_v0`, status `completed`, honesty `TRAINED-ON-REAL`) |
| Model id (not registered) | `tcga_nsclc_v0_abmil_resnet50trunc_v1` |
| weights_sha256 prefix | `eb05735fbead` |
| Temperature T | 1.2048365 (carried from CV run `20261015-2325_cv_v0_1d848a6d`; report note: "T from CV fold models applied to the refit model (approximation)") |
| Learning rate / seed | 1e-4 / 1337 |
| train_n / inner_val_n | 102 / 18 |
| Early stopping | patience 5, selection metric `val_loss`; stopped early after epoch 7, best epoch 2 |
| Held-out test | `test_access_count` 0, `test_ids_absent` true, test lock status `locked` (access count 0 before and after) |
| Device | cuda (RTX 3050 laptop GPU), 7 epochs at about 2.7 s each |

Per-epoch history (train loss, inner-val loss, inner-val macro ROC-AUC):

| Epoch | Train loss | Inner-val loss | Inner-val ROC-AUC |
|-------|-----------|----------------|-------------------|
| 1 | 0.6946 | 0.6941 | 0.494 |
| 2 (best) | 0.6923 | 0.6940 | 0.531 |
| 3 | 0.6926 | 0.6944 | 0.494 |
| 4 | 0.6884 | 0.6947 | 0.494 |
| 5 | 0.6854 | 0.6973 | 0.494 |
| 6 | 0.6847 | 0.6964 | 0.494 |
| 7 | 0.6807 | 0.6955 | 0.506 |

(The learning rate halved from 1e-4 to 5e-5 at epoch 6 under the reduce-on-plateau scheduler.)

Inner-val metrics at the best epoch (n = 18): accuracy and balanced accuracy 0.444, macro ROC-AUC 0.531, macro F1 0.308, NLL 0.694 (chance level ln 2 is about 0.693), Brier 0.250; confusion matrix (rows true LUAD/LUSC, columns predicted) [[8, 1], [9, 0]], so LUAD was predicted for 17 of 18 inner-val slides. On the 102 training slides the same checkpoint has accuracy 0.559 with confusion [[49, 2], [43, 8]].

For comparison, in the real CV (run `20261015-2325_cv_v0_1d848a6d`) 14 of 15 units trained 22 to 78 epochs; the one exception (fold 0, repeat 1) also stopped at best epoch 1.

## Reason for the halt

The refit procedure (early stopping on inner-val loss with patience 5 on an 18-slide inner validation split) stopped while the loss was still on its initial plateau. The resulting checkpoint is essentially untrained: train loss fell only from 0.6946 to 0.6807 and inner-val loss never left chance level. Registering it would make an uninformative model the permanent V0 member of the Phase 16 frozen test set, and registration is one-way (a registered model is never overwritten). The refit is deterministic (seed 1337), so an unchanged rerun reproduces the same checkpoint; retrying is not a fix. Any change to the refit rule alters the pre-registered refit procedure, which requires `protocol_version` 3 and a DECISIONS entry - a planning decision, not an executor retry.

## What was done and what remains

Done:
- Task 1 approval obtained (verbatim above).
- `experiments/refit_model.py` ran once, exit 0; the run directory is kept as evidence (git-ignored, untouched by this halt recording).
- Held-out test set still locked, access count 0.

Not done (remains open):
- Registration: `data/models/checkpoints` does not exist; no model was registered, no model card written.
- The real backend prediction test `test_real_v0_prediction_on_dev_slide` was not run against a registered V0.
- App restart, real API smoke and visual check of the V0 prediction on the development slide (Task 3) not started.
- BAS-04 stays incomplete (REQUIREMENTS.md not changed).
- Plan 07-23 (results docs and phase exit checks) is blocked behind this plan through `depends_on`.

## Open decision

Decide the refit-rule change through `/gsd-plan-phase 7 --gaps`, recorded as protocol_version 3 plus a DECISIONS entry before any re-refit and registration. Candidate changes named at the checkpoint (none chosen, none applied): a fixed epoch count such as the CV-median best epoch, a minimum epoch count, or a larger refit patience. The split, configs, code and protocol were not changed by this halt.

## Task Commits

No task commits exist for this plan: Task 1 was a user decision, and the refit run writes only git-ignored artifacts. The only commit tied to this plan is the docs commit that records this halt (SUMMARY, STATE and ROADMAP note).

## Deviations from Plan

None - the plan reached a designed stop (a refit gate failure surfaced to the user and halted on the user's decision); no code, config, protocol or split was changed.

## Issues Encountered

The pre-registered refit procedure produced an essentially untrained checkpoint (see Reason for the halt). Not retried and not worked around, per the user's decision.

## Known Stubs

None (no code or UI files were created or modified).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

Blocked. 07-23 cannot start until a protocol v3 refit rule is planned and executed, V0 is registered, the real backend test passes and the app check is done.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Halted: 2026-10-16*

## Self-Check: PASSED

- The refit run directory exists with `report.json`, `run_manifest.json` and `config.yaml`; every number above was read from those files.
- `data/models/checkpoints` is absent (nothing registered).
- No task commits are claimed.
