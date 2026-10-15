---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 18
subsystem: refit-registration
tags: [refit, contract-1-1, calibration, model-card, register, r-29, shortcut-review]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-03 build_model_card / validate_model_card / load_model_card / build_synthetic_card, 07-06 pooled temperature, 07-10 CVContext and run_cv_unit guard pattern, 07-13 cv_common, 07-15 analyze_cv outputs, 07-16 run_training(calibration=...), 07-17 complete CV runs"
provides:
  - "wsi_ai.training.runner.run_refit(ctx, split, *, model_id, learning_rate, seed=1337, calibration, out_dir, training_cv, log=print): D-03(c) test-id guard and caller-lease check, then ONE run_training call on split.refit.train with early stopping on split.refit.inner_val (eval_sets train + inner_val)"
  - "run_training completes a training_meta['refit'] mapping with best_epoch and stopped_early (D-29) without mutating the caller's mapping"
  - "experiments/refit_model.py (--config, --cv-run, --model-id, --model-version, --run-dir; main(argv) importable): run kind refit_v0, report.json with metrics.test {status: locked}, checkpoint/<model_id>/ as a calibrated contract 1.1, test-id scan, D-05 exits (1 divergence)"
  - "experiments/register_model.py --cv-run / --refit-run / --shortcut-review-note, default --models-dir = models_dir(), exits 7 and 8, model_card.json written into the tmp copy before the rename"
  - "cv_common.load_completed_cv_run / load_run_task / resolve_run_ref / read_json_file shared by refit and registration"
affects: [07-19, 07-20, 07-22, phase-09, phase-10, phase-12, phase-16]

actuals:
  tokens: 18500
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "A refit is the CV unit pattern again: guard, lease check, one run_training call, nothing acquired by the seam"
    - "Registration binds a card to its checkpoint three ways: refit manifest lists (model_id, weights_sha256), card model.weights_sha256, contract_sha256 of the registered checkpoint.json bytes"
    - "Failed refit leaves no stub run dir (removed when no manifest was written); a finished one keeps its evidence even when the scan fails"

key-files:
  created:
    - experiments/refit_model.py
    - experiments/tests/test_refit_register.py
  modified:
    - src/ai/wsi_ai/training/runner.py
    - src/ai/tests/test_cv_runner.py
    - experiments/register_model.py
    - experiments/cv_common.py

key-decisions:
  - "run_refit adds out_dir and training_cv to the D-28 signature (plan decision) and also a keyword-only log=print like run_cv_unit; the shared guard moved into _refuse_locked_ids (CV units unchanged, same message and reason code)"
  - "A synthetic cohort has placeholder feature identities, so the whole synthetic chain runs with synthetic provenance; model-card tests use as_trained(), a COPY of the refit checkpoint whose contract says trained provenance (weights and weights_sha256 untouched)"
  - "Runs recorded as SYNTHETIC-TESTED can only be registered with --allow-synthetic (exit 2 otherwise), so a trained-provenance checkpoint from a synthetic cohort cannot slip into the registry"
  - "The shortcut rule reads cv/summary.json metrics.roc_auc.mean only and is strict (> 0.95): 0.95 registers, 0.9501 exits 8; the note is stored in the card as shortcut_review {triggered: true, note}"
  - "Any problem with a run's content (incomplete, not listing the checkpoint, another cv_run_id or split) is exit 7 with a list; only a path outside the runs dir or a synthetic refusal is exit 2; exits 4, 5, 6 are never used by register_model.py"

patterns-established:
  - "check_cv_run_matches: the refit inputs must equal the CV run's (split sha, held-out sha, protocol bytes, honesty, lr across protocol, shared-hparams file, CV protocol copy and CV manifest) else exit 3"
  - "Phase 9 reuse: --run-dir <runs>/refit/<V> is accepted, --refit-run takes the same nested path"

requirements-completed: [BAS-04]

duration: 28 min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 18: Refit V0 and register it with a model card Summary

**A completed CV run now yields a calibrated contract 1.1 through one `run_refit` seam call (`refit_model.py`), and `register_model.py` registers it only with a validated model-card/1.0 bound to its weights sha, refusing fold checkpoints (exit 7) and unreviewed CV AUC above 0.95 (exit 8).**

## Performance

- **Duration:** 28 min (wall clock, dominated by three full Python suites)
- **Started:** 2026-10-15T18:06:18Z
- **Completed:** 2026-10-15T18:34:28Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 6 (2 created, 4 modified)

## Accomplishments

- `runner.run_refit` trains once on the frozen refit split (`split.refit.train`, early stopping on `split.refit.inner_val`, eval sets `train` and `inner_val` only) with the 07-16 `calibration=` kwarg. It applies the D-03(c) test-id guard before any bag is resolved and the caller-lease check, acquires nothing and builds no split of its own (D-28, R-41). `run_training` fills `training.refit {train_n, inner_val_n, best_epoch, stopped_early, seed}` after training.
- `refit_model.py` requires a complete `cv_v0` run (kind, all units done, `cv/summary.json` and `calibration/temperature.json`), runs `check_preregistration("refit")`, asserts the learning rate equal across the v2 protocol, the shared-hparams file, the CV run's protocol copy and manifest, and the split, held-out set, protocol bytes and honesty equal to the CV run's (exit 3). It holds one `gpu_session(purpose="refit")`, writes `config.yaml`, `report.json` (`metrics.test == {status: locked}`), `run_manifest.json` (kind `refit_v0`, models list with `weights_sha256`) and the checkpoint, then scans the run dir for test ids and identifiers. The checkpoint's `calibration` block carries the CV temperature with the approximation note, `training.cv` the D-29 provenance (`cv_split_sha256` and `test_set_sha256` equal the split file's and the split's held-out sha, no `fold` key).
- `register_model.py` builds the card from the CV run's summary, temperature and bias files, the two manifests and the CV run's task config, validates it against the contract, writes `model_card.json` into the tmp copy before the rename and re-loads it with `load_model_card`; `checkpoint.json` bytes are never touched. A trained checkpoint without both runs, a fold checkpoint, a refit manifest that does not list the checkpoint, a CV run it was not calibrated from, or an invalid card is exit 7 with the problems listed; CV mean ROC-AUC strictly above 0.95 without `--shortcut-review-note` is exit 8.
- Existing register flows (`test_experiment_scripts`, `test_train_mil_contracts`) pass unchanged: `--allow-synthetic` without runs still writes the minimal SYNTHETIC-TESTED card.

## Task Commits

1. **Task 1 (tracer): run_refit and refit_model.py, synthetic refit end to end** - `274a3f0` (feat). Tracer gate in auto mode: the verify command was re-run and passed before any later task.
2. **Task 2 (TDD): registration with a validated card, exits 7 and 8** - RED `d05a07b` (test), GREEN `120d731` (feat)
3. **Task 3 (TDD): fold checkpoints refused, run-dir confinement, divergence** - `949d9bc` (test). The behaviours (fold check, run-dir validation, exit mapping) landed with Tasks 1-2, so there was no separate RED; the tests pin them and all passed on first run.

**Plan metadata:** the docs commit that carries this file (docs: complete plan)

## Files Created/Modified

- `src/ai/wsi_ai/training/runner.py` - `run_refit`, `_refuse_locked_ids`, `training.refit` completion in `run_training`
- `src/ai/tests/test_cv_runner.py` - `test_run_refit_uses_refit_split_and_records_refit_block` plus guard, lease and divergence tests
- `experiments/refit_model.py` - the refit CLI (kind `refit_v0`)
- `experiments/register_model.py` - card-binding registration, exits 7 and 8
- `experiments/cv_common.py` - `load_completed_cv_run`, `load_run_task`, `resolve_run_ref`, `read_json_file`, `CompletedCVRun`
- `experiments/tests/test_refit_register.py` - the five CONTEXT tests, plus divergence, exit table, incomplete CV run, lr mismatch and synthetic-flag tests (12 in all)

## Decisions Made

See `key-decisions`. In short: the synthetic chain uses synthetic provenance and card tests use a trained-provenance copy of the checkpoint; SYNTHETIC-TESTED runs need `--allow-synthetic`; the shortcut rule is strict and reads `cv/summary.json`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical functionality] Runs recorded as SYNTHETIC-TESTED need --allow-synthetic**
- **Found during:** Task 2
- **Issue:** `build_model_card` always writes honesty level TRAINED-ON-REAL for a trained contract, so a trained-provenance checkpoint refitted on a synthetic cohort could enter the registry with a TRAINED-ON-REAL card (honesty, R-29).
- **Fix:** For a trained contract, either run's `honesty_level` other than TRAINED-ON-REAL exits 2 unless `--allow-synthetic` is given. `test_register_trained_run_needs_the_synthetic_flag` covers it.
- **Files modified:** experiments/register_model.py, experiments/tests/test_refit_register.py
- **Committed in:** 120d731, d05a07b

**2. [Rule 3 - Blocking] Synthetic cohort cannot produce a trained-provenance checkpoint**
- **Found during:** Task 1
- **Issue:** trained provenance pins the real encoder weights and preprocessing fingerprint, which synthetic caches do not carry (missing_features exit 6), and `build_model_card` refuses synthetic contracts, yet three plan tests need a full card (shortcut note, calibration, bias).
- **Fix:** the synthetic chain runs with synthetic provenance; `as_trained()` copies the refit checkpoint and rewrites only `provenance` in the copy. A synthetic-provenance checkpoint registered with runs gets the minimal SYNTHETIC-TESTED card (also tested, with `checkpoint.json` bytes identical to the refit run's).
- **Files modified:** experiments/tests/test_refit_register.py
- **Committed in:** 274a3f0, d05a07b

**3. [Rule 3 - Blocking] Shared run-loading helpers added to cv_common.py**
- **Found during:** Task 1 and 2
- **Issue:** both CLIs need the same completed-CV-run loader; `cv_common.py` is not in the plan's file list.
- **Fix:** `load_completed_cv_run`, `load_run_task`, `resolve_run_ref`, `read_json_file` added as a new section; nothing existing changed. (The prohibited files of XR-03 are untouched.)
- **Committed in:** 274a3f0

---

**Total deviations:** 3 auto-fixed (1 missing critical, 2 blocking)
**Impact on plan:** honesty guard and test scaffolding only; no change to any contract or CLI surface named in the plan.

## Issues Encountered

- The synthetic world's task YAML lacks the public dataset block, so `public_dataset_summary` raised in the card build; the test helper adds `gdc_data_release`, `dbgap_accession`, `counts`, `label_source` and `class_display_names` to the synthetic task before the freeze (still marked synthetic).
- `build_model_card` marks a card TRAINED-ON-REAL from the contract alone; for the real V0 (07-22) the guard above is moot because both runs are TRAINED-ON-REAL.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None. No placeholder or empty-data stubs in the files created or modified.

## Next Phase Readiness

- 07-22 can run `refit_model.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --cv-run <real cv run>` and register with `register_model.py --cv-run ... --refit-run ...`; the real model id is `tcga_nsclc_v0_abmil_resnet50trunc_v1`. Nothing real was trained or registered here.
- Verification: experiments suite 390 passed (378 before plus 12 new), `src/ai` and `src/backend` suites exit 0 (backend skips only the real-V0 test that waits for 07-22). Diff over this plan touches neither trainer.py, bag_dataset.py, runtime/paths.py nor runtime/gpu_lease.py (XR-03).

## Self-Check: PASSED

- Files exist: experiments/refit_model.py, experiments/register_model.py, experiments/tests/test_refit_register.py
- Commits exist: 274a3f0, d05a07b, 120d731, 949d9bc
- Task acceptance greps: `def run_refit` once in runner.py; `run_refit(` used in refit_model.py; three flags in register_model.py; five CONTEXT test names counted 5.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
