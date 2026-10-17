---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 29
subsystem: registration
tags: [gap-closure, gap-2, gap-3, gap-4, register-model, dry-run, exit-codes, runbook, one-way-guard]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-25 refit_rule (evaluate_refit_guard, canonical_refit_block); 07-26/07-28 refit manifests with refit_rule and refit_guard, calibration.at_bound, exit 9"
provides:
  - "register_model.py gate: guard verdict required and recomputed, canonical thresholds for TRAINED-ON-REAL, protocol v3 rule, zero held-out accesses, converged temperature (all exit 7, problems listed, nothing written)"
  - "register_model.py --dry-run: runs every check, prints {dry_run, model_id, weights_sha256_prefix, target_exists, card} and writes nothing"
  - "copytree inside the try (no hidden tmp dir after a failed copy)"
  - "exit-code table 0-9 in docs/DEV_GUIDE.md, v3 runbook in experiments/README.md, v3 refit in docs/ARCHITECTURE.md"
affects: [07-30, 07-31, 07-32, phase-9-refits, phase-16-held-out-test]

actuals:
  tokens: 28000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "registration refusals are collected as problems and listed together, exit 7 before any copy or mkdir"
    - "a recorded verdict is never trusted: the guard is recomputed from the run's own report.json metrics and recorded thresholds"
    - "dry run returns before the first filesystem write, after the same validation as the real run"

key-files:
  created: []
  modified:
    - experiments/register_model.py
    - experiments/tests/test_refit_register.py
    - docs/DEV_GUIDE.md
    - experiments/README.md
    - docs/ARCHITECTURE.md

key-decisions:
  - "Exit codes stay 0/2/3/7/8 for register_model.py (D-31: never 4, 5, 6); every new refusal is exit 7, the refit guard's own exit 9 is documented as refit-only and never registrable"
  - "target_exists in the dry-run JSON is always false because an existing target already exits 3 before the dry run prints"
  - "Docs name no cohort id, run id or E value (07-20 rule); ADR-38 is referenced as the entry the user commits together with protocol v3 (written by 07-31)"

patterns-established:
  - "Held-out accounting at registration: test_access_count and test_lock.access_count_after must both be the int 0 in the CV and the refit manifest (a bool or a missing value is refused)"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "register_model refuses a refit without a guard verdict, with a failed or non-reproducible verdict, or (real runs) non-canonical thresholds"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_refuses_a_refit_without_a_guard_verdict, test_register_refuses_a_failed_guard, test_register_refuses_an_inconsistent_guard, test_register_trained_real_thresholds_must_be_canonical"
        status: pass
    human_judgment: false
  - id: D2
    description: "register_model refuses a recorded held-out test access, a pre-v3 refit rule and an at-bound temperature"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_refuses_recorded_test_access, test_register_refuses_a_pre_v3_refit_rule, test_register_refuses_an_at_bound_calibration"
        status: pass
    human_judgment: false
  - id: D3
    description: "--dry-run prints the exact card, writes nothing and keeps every refusal; a failed copy leaves no tmp dir"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_register_dry_run_writes_nothing, test_register_dry_run_still_refuses, test_register_a_failed_copy_leaves_no_temporary_directory"
        status: pass
    human_judgment: false
  - id: D4
    description: "DEV_GUIDE exit table 0-9, README v3 runbook (record-refit-rule, exit 9, dry-run before register), ARCHITECTURE v3 refit text match the code"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "plan Task 3 automated verify (table codes 0 to 9 in order, row 9 names refit_uninformative, rows 0-8 unchanged, greps) + src/ai tests/test_datasets_docs.py"
        status: pass
    human_judgment: true
    rationale: "Prose accuracy against the code was checked by reading the CLI docstrings and flags, not asserted by a test"

duration: 75min
completed: 2026-10-17
status: complete
---

# Phase 7 Plan 29: Registration gate, --dry-run and the v3 docs Summary

**register_model.py now refuses (exit 7, nothing written) any checkpoint whose refit lacks a recomputable guard pass, predates the protocol v3 rule, recorded a held-out access or sits at its temperature bound, and `--dry-run` prints the exact model card without writing; the shared exit table, runbook and architecture document exit 9 and the v3 refit.**

## Performance

- **Duration:** about 75 min over two executors (Task 1 tracer, then Tasks 2 and 3 after the tracer gate was approved)
- **Completed:** 2026-10-17
- **Tasks:** 3 (Task 1 as a tracer with RED and GREEN commits, Task 2 TDD with RED and GREEN commits, Task 3 docs)
- **Files modified:** 5

## Accomplishments

- Registration gate (Task 1, tracer): `_load_runs` collects problems and lists them all on stderr as exit 7 before any copy or mkdir: held-out accounting for the CV and refit manifests (both counts must be the int 0); a guard verdict for every registration with runs (mapping, `passed` True, recomputed with `evaluate_refit_guard` from `report.json` `metrics.train` and `metrics.inner_val` under the recorded thresholds with matching `passed` and `failed`; TRAINED-ON-REAL thresholds must equal `canonical_refit_block()["guard"]`); the v3 rule for trained contracts (`training.refit` rule `fixed_epochs`, weights `final_epoch`, manifest `refit_rule.protocol_version` 3); `calibration.at_bound` exactly False.
- `--dry-run` (Task 2): after validation and the target check, prints `{dry_run, model_id, weights_sha256_prefix, target_exists, card}` and returns 0 before `target_root.mkdir`; the card printed equals the card a real registration writes (asserted by a test). `shutil.copytree` moved inside the `try` so a failed copy leaves no hidden tmp dir (07-REVIEW IN-06).
- Docs (Task 3): `docs/DEV_GUIDE.md` row 9 (refit only, `refit_uninformative`, status `refused_uninformative`, never registrable) with rows 0-8 byte-unchanged; `experiments/README.md` runbook steps 13 to 17 (record protocol v3 with `--record-refit-rule` and ONE user commit with the ADR-38 entry, the fixed-epoch refit with exit 9 as a designed stop, `--dry-run`, the permanent register, the real-data check); `docs/ARCHITECTURE.md` `evaluation/refit_rule.py` row, v3 refit data flow and CLI rows (the early-stopping text is gone), `--record-refit-rule`, `--dry-run` and exit 9.

## Task Commits

1. **Task 1 RED: registration gate tests** - `a7f7916` (test)
2. **Task 1 GREEN: registration gate** - `293c6ce` (feat)
3. **Task 2 RED: dry-run and failed-copy tests** - `9d5885a` (test)
4. **Task 2 GREEN: --dry-run and copytree inside the try** - `eedd3fc` (feat)
5. **Task 3: exit table 0-9, v3 runbook, architecture** - `5092492` (docs)

**Plan metadata:** the `docs(07-29)` commit that adds this summary, STATE.md, ROADMAP.md and REQUIREMENTS.md.

## Files Created/Modified

- `experiments/register_model.py` - gate (held-out accounting, guard recomputation, v3 rule, at-bound T), `--dry-run`, copytree inside the try, docstring
- `experiments/tests/test_refit_register.py` - new tests for the gate (Task 1), the dry run and the failed copy (Task 2); 223 lines added
- `docs/DEV_GUIDE.md` - exit-code table 0 to 9 (row 9)
- `experiments/README.md` - tool rows and runbook section D steps 13 to 17, refusal list
- `docs/ARCHITECTURE.md` - refit_rule module row, CLI rows, data flow, refit artifact row

## Decisions Made

- Every new registration refusal is exit 7; 4, 5 and 6 are never used by `register_model.py` (D-31).
- `target_exists` is always `false` in the dry-run JSON: an existing target exits 3 first (the plan's behavior, kept).
- Docs carry no cohort id, run id or E value; ADR-38 is named as the DECISIONS entry the user commits with protocol v3 (07-31 writes it, so it is not in DECISIONS.md yet).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Test structure] failed_or_inconsistent test split in two**
- **Found during:** Task 1 (previous executor)
- **Issue:** the plan's `test_register_refuses_a_failed_or_inconsistent_guard` needs two synthetic worlds that cannot share one `tmp_path`.
- **Fix:** split into `test_register_refuses_a_failed_guard` and `test_register_refuses_an_inconsistent_guard`; same coverage.
- **Committed in:** a7f7916

**2. [Rule 2 - Missing coverage] extra tests**
- **Found during:** Tasks 1 and 2
- **Fix:** added `test_register_refuses_a_pre_v3_refit_rule` (the contract-side v3 refusal had no test) and `test_register_a_failed_copy_leaves_no_temporary_directory` (IN-06 fix had no test).
- **Committed in:** a7f7916, 9d5885a

---

**Total deviations:** 2 (one test split, one pair of added tests). **Impact on plan:** none on behavior; scope unchanged.

## Issues Encountered

- A failed `copytree` surfaces as exit 7 with "the card could not be written: OSError." (the existing OSError handler); the message is slightly broader than the failure but nothing is left behind.
- `ruff check` reports I001 (import order) on `experiments/register_model.py` and `experiments/tests/test_refit_register.py`; the same finding exists at the pre-plan commit 98f3202, so it is pre-existing and out of scope (not fixed here).

## Verification (final, after Task 3)

| Suite | Result |
|-------|--------|
| `experiments`: `pytest tests` | 426 passed, 0 skipped, 0 failed (8 warnings) |
| `src/ai`: `pytest` | 1427 passed, 1 skipped (`test_filelock.py:133` Linux /proc), 0 failed |
| `src/backend`: `pytest` | 176 passed, 1 skipped (`test_phase7_real_tcga.py`: no registered V0, expected until 07-22 reruns), 0 failed |
| Task 2 verify (`test_refit_register.py`, `test_experiment_scripts.py`, `test_train_mil_contracts.py`) | 66 passed |
| Task 3 verify (table codes 0 1 2 3 4 5 6 7 8 9, row 9 names `refit_uninformative`, rows 0-8 unchanged, greps, `test_datasets_docs.py`) | all pass |
| Acceptance: `grep "EXIT_[A-Z]* = [4-6]$"` in register_model.py | nothing; `grep "early stop on the refit inner split"` in ARCHITECTURE.md | nothing |

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was added.

## Next Phase Readiness

- The registration side is closed for 07-30/07-31: only a guard-passed, protocol-v3, unaccessed, converged-temperature refit can reach the registry, and the user can read the exact card with `--dry-run` first.
- Nothing real was registered or run: `experiments/configs/eval_protocol.yaml` (still v2), the real CV run, the halted refit run and `data/models` are untouched.
- DECISIONS.md has no ADR-38 yet; 07-31 writes it and the user commits it with protocol v3 as the README runbook says.

## Self-Check: PASSED

- Files modified exist; commits `a7f7916`, `293c6ce`, `9d5885a`, `eedd3fc`, `5092492` are in `git log`.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-17*
