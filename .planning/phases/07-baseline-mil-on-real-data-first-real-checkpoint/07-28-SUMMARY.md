---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 28
subsystem: training
tags: [gap-closure, protocol-v3, run-refit, refit-model, chance-level-guard, cr-01, wr-02, wr-05, exit-9]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-24 TrainingConfig.restore_best; 07-25 refit_rule (validate_refit_block, refit_epochs, refit_training_overrides, evaluate_refit_guard); 07-26 card builder reading refit/calibration flags; 07-27 cv_best_epochs, EXIT_REFIT_UNINFORMATIVE, v3 chain verification, v3 fixtures"
provides:
  - "runner.run_refit applying the pre-registered fixed-epoch, final-weights refit (required keyword-only refit_rule, refit_epochs, epochs_source)"
  - "refit_model.py under protocol v3: E from the variant's own CV run, chance-level guard, CR-01 ordering, exit 9, temperature fit flags, binding to the CV run's configuration"
affects: [07-29, 07-31, 07-32, phase-09-refits]

actuals:
  tokens: 60000
  tasks: 3
  commits: 7

tech-stack:
  added: []
  patterns:
    - "completed is the LAST manifest write: lock comparison, guard and scan are decided first; refused runs keep their directory as evidence"
    - "refit core refuses an invalid rule before any write and verifies the postcondition (history length == E, no early stop) after training"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/training/runner.py
    - src/ai/tests/test_cv_runner.py
    - experiments/refit_model.py
    - experiments/tests/test_refit_register.py

key-decisions:
  - "run_refit takes the pre-registered rule as required keyword-only arguments; guard thresholds are not copied into the checkpoint contract (they stay in report.json / manifest refit_guard)"
  - "Manifest status order of precedence: refused_test_lock, then refused_uninformative, else finalizing; a dirty scan overrides to refused_test_ids; exit precedence is scan (4), lock (4), guard (9)"
  - "The CV run's protocol copy is accepted if it equals the current file, or the v2 file the v3 amendment of THIS CV run started from (changed_keys == [cv.refit], cv_run_id equal)"
  - "RECIPE_KEYS config comparison exits 3 naming the differing keys; model_id_prefix, refit_model_id, model_version and lease may differ"
  - "--model-version default None: flag, else config model_version, else 1.0.0"

patterns-established:
  - "Refit CLI refuses a protocol without the v3 rule before a run dir exists"
  - "An at-bound pooled temperature is refused before the GPU lease; the contract carries at_bound, n_fits_at_bound, per_repeat_t"

requirements-completed: [BAS-04]

duration: "wall clock 7h 42m (includes the wait at the tracer human-verify gate); execution itself well under an hour"
completed: 2026-10-17
status: complete
---

# Phase 7 Plan 28: Protocol-v3 refit, chance-level guard, CR-01, WR-02, WR-05 Summary

**Pre-registered fixed-epoch, final-weights refit with E taken from the variant's own CV run, a chance-level guard that decides the manifest status (exit 9 and kept evidence when uninformative), "completed" written last, the temperature's fit flags in the checkpoint and the refit bound to the CV run's configuration.**

## Performance

- **Duration:** wall clock 7h 42m, mostly the wait at the tracer gate
- **Started:** 2026-10-16T17:32:22Z
- **Completed:** 2026-10-17T01:15Z
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files modified:** 4

## Accomplishments

- **Task 1 (tracer, GAP-1):** `runner.run_refit` requires `refit_rule`, `refit_epochs`, `epochs_source`; it validates the rule (`validate_refit_block(canonical=False)`), applies `refit_training_overrides(rule, E)` (epochs E, early_stopping_patience E, lr_scheduler none, restore_best False), trains through ONE `run_training` call and raises `RefitRuleError` if the history length is not E or training stopped early. The refit block records train_n, inner_val_n, seed, rule, epochs, epochs_from, median, weights, lr_scheduler, early_stopping, inner_val_role and epochs_source. `run_cv_unit` and `run_training` are untouched. `refit_model.py` refuses a protocol without the v3 rule (exit 2), derives `E = refit_epochs(cv_best_epochs(cv_run))`, records rule, E and source CV run in the contract, `report.json` and the manifest, and accepts the CV run's v2 protocol copy only when the v3 amendment names that CV run.
- **Task 2 (GAP-2, GAP-3 refit side):** `evaluate_refit_guard` judges the final weights; the verdict is written to `report.json` and the manifest (`refit_guard`). The lock comparison, guard and scan all run before status `completed`, which is the only `status="completed"` in the file and the last manifest update. Statuses: `refused_test_lock` (exit 4), `refused_uninformative` (exit 9, payload `{error: refit_uninformative, failed_checks, message}`, run dir and checkpoint kept), `refused_test_ids` (exit 4), transient `finalizing`. Stdout gains `refit_guard_passed` and `kept_epoch`.
- **Task 3 (GAP-4, WR-02, WR-05):** the calibration block carries `at_bound`, `n_fits_at_bound`, `per_repeat_t`; an at-bound pooled temperature is refused (exit 2) before the run dir and the lease. `check_cv_run_config` compares `RECIPE_KEYS` with the CV run's `config.yaml` copy (exit 3 naming the keys). The model version is `--model-version`, else the config's `model_version`, else `1.0.0`.

## Task Commits

1. **Task 1 RED:** `00dc93d` (test) failing tests for the v3 refit
2. **Task 1 GREEN:** `4802db5` (feat) protocol-v3 refit end to end
3. **Task 2 RED:** `3e0e64c` (test) failing tests for the guard and CR-01 ordering
4. **Task 2 GREEN:** `072fe6f` (feat) chance-level guard, completed written last, exit 9
5. **Task 3 RED:** `63e539a` (test) failing tests for the fit flags and config binding
6. **Task 3 GREEN:** `b4e983d` (feat) WR-02 and WR-05

**Plan metadata:** the docs commit that adds this summary.

## Files Created/Modified

- `src/ai/wsi_ai/training/runner.py` - `run_refit` applies the v3 rule (fixed epochs, final weights, postcondition check)
- `src/ai/tests/test_cv_runner.py` - refit rule tests, CV-unit training config unchanged test
- `experiments/refit_model.py` - v3 refit CLI: E from the CV run, guard, CR-01 ordering, exit 9, fit flags, `RECIPE_KEYS`/`check_cv_run_config`, model version resolution
- `experiments/tests/test_refit_register.py` - `completed_cv_world(protocol=, refit_guard=)`, v3, guard, lock, scan, completed-last, WR-02, WR-05 and model version tests

## Decisions Made

See `key-decisions`. No new `WSI_*` environment setting was introduced (nothing for `.env.example`).

## Deviations from Plan

None - plan executed exactly as written. Task 3's `test_refit_model_version_defaults_to_1_0_0` is an extra control test; it passes before and after the change, as intended for a default-preserving behaviour.

## Issues Encountered

- A `ruff` import-order finding in the new test imports was fixed with `ruff --fix` (included in the Task 3 commit). Pre-existing `ruff` findings reported when linting `src/ai` files from the repo root use a different config than `src/ai`'s own and are unrelated to this plan.
- A `-q -q` test run hid the pytest summary line; the counts below were taken from the per-test progress characters and `--collect-only` (experiments: 413 collected, 413 passed) and, for the backend, from a plain re-run.

## Verification (full suites, run after the last commit)

| Suite | Command | Result |
| --- | --- | --- |
| experiments | `cd experiments && python -m pytest tests` | 413 passed, 0 skipped, 0 failed |
| src/ai | `cd src/ai && python -m pytest` | 1427 passed, 1 skipped, 0 failed |
| src/backend | `cd src/backend && python -m pytest` | 176 passed, 1 skipped (real V0 prerequisite, 07-22), 0 failed |

`experiments/tests/test_refit_register.py` alone: 24 passed.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Threat Flags

None. All five register threats (T-07-98 to T-07-102) are mitigated as planned: the guard decides the status and `completed` is written last (T-07-98), the lock is compared before the manifest (T-07-99), `RECIPE_KEYS` and the protocol-copy rule bind the refit to the CV run (T-07-100), an at-bound temperature is refused before the lease (T-07-101), the existing D-03(c) guard in `run_refit` is unchanged (T-07-102).

## Next Phase Readiness

- 07-29 (registration side) can rely on manifest status `completed` meaning guard passed, lock unchanged, directory clean; refused and `finalizing` runs are not registrable.
- 07-31 commits the real v3 protocol; this plan changed no real protocol, config, split, CV run or refit run directory and ran no real refit.

## TDD Gate Compliance

Tasks 1, 2 and 3 each have a `test(07-28)` RED commit followed by a `feat(07-28)` GREEN commit (00dc93d/4802db5, 3e0e64c/072fe6f, 63e539a/b4e983d). RED runs failed for the expected reasons (missing exit 9, status `completed` instead of `refused_*`, missing `refit_guard_passed`, missing `at_bound`, no config comparison, model version ignored).

## Self-Check: PASSED

- Files modified exist: runner.py, test_cv_runner.py, refit_model.py, test_refit_register.py.
- Commits 00dc93d, 4802db5, 3e0e64c, 072fe6f, 63e539a, b4e983d present in `git log`.
- Acceptance criteria: `grep status="completed" experiments/refit_model.py` prints exactly one line (the final update); `RECIPE_KEYS`/`check_cv_run_config`/`at_bound` greps print 2+ lines; refused status and exit-9 greps print 4+ lines.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-17*
