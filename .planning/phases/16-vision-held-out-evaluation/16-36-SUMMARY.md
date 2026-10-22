---
phase: 16-vision-held-out-evaluation
plan: 36
subsystem: evaluation
tags: [gap-closure, g-3, g-4, help-text, in-02, in-03, in-04, synthetic-only, d-24, d-27, d-40]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-35 --new-test-access --reason on the preparation stages (the flags whose help is now derived), 16-21 attention stage, 16-25 deferred item on stale help"
provides:
  - "evaluate_test._stages_taking(name): the argparse help of --confirm-unlock, --new-test-access, --reason and --rerun names the stages that STAGE_FLAGS gives each flag"
  - "IN-02: a plan whose metrics.positive_class_for_auc is not the task's last class exits 2 config_invalid in load_heldout_inputs (preflight, before the lock)"
  - "IN-03: summarize_deletion takes the protocol bootstrap seed; attention_checks.json deletion block records bootstrap_seed next to the deletion seed (future runs only)"
  - "IN-04: evaluate_test._branch_roles(contract) -> list | None, a contract without model_config has no branch roles"
affects: [16-38]

estimate:
  tokens: 40000
  tasks: 2
actuals:
  tokens: 1900
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Help text of a stage-scoped flag is generated from STAGE_FLAGS, pinned by a test, so code and --help cannot drift"
    - "A spy on summarize_deletion and deletion_probe proves which seed reaches which consumer"

key-files:
  created: []
  modified:
    - "experiments/evaluate_test.py"
    - "experiments/tests/test_evaluate_test.py"

key-decisions:
  - "16-36: the deletion CI bootstrap uses the protocol bootstrap seed (plan metrics.bootstrap.seed, D-24 'B = protocol B, seed = 1337') while deletion_probe keeps the plan's deletion seed as its RNG seed; both are recorded in attention_checks.json (deletion.seed, deletion.bootstrap_seed)"
  - "16-36: IN-02 is enforced in the shared loader load_heldout_inputs (all stages read the plan through it), so an inconsistent plan fails at preflight with exit 2 before any lock access"

requirements-completed: [EVV-01, EVV-02]

coverage:
  - id: D1
    description: "The argparse help of the four lock-related flags is derived from STAGE_FLAGS: --new-test-access names preflight, seed-refits, freeze, run; --rerun names run, attention; --reason names all five stages; the stale 'stage run only' parentheticals are gone"
    requirement: EVV-01
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_flag_help_names_the_stages_that_take_it"
        status: pass
      - kind: other
        ref: "COLUMNS=400 evaluate_test.py --help | grep -q 'stages: run, attention'"
        status: pass
    human_judgment: false
  - id: D2
    description: "IN-02: a plan with positive_class_for_auc other than the task's last class exits 2 config_invalid at preflight (message names the expected class, preflight.json records the failure, no lock file); the correct class passes preflight; the real plan (LUSC) is unaffected"
    requirement: EVV-01
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_positive_class_must_be_the_last_task_class_exit_2"
        status: pass
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_real_heldout_plan_is_pinned"
        status: pass
    human_judgment: false
  - id: D3
    description: "IN-03: summarize_deletion receives the protocol bootstrap seed (1337) while deletion_probe receives the plan deletion seed (4242 in the test); attention_checks.json records both"
    requirement: EVV-02
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_deletion_bootstrap_uses_the_protocol_bootstrap_seed"
        status: pass
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_attention_checks_json_schema_recipes_and_caveats"
        status: pass
    human_judgment: false
  - id: D4
    description: "IN-04: _branch_roles returns None for model_config None, an empty config or a non-list value, and the list otherwise"
    requirement: EVV-02
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py#test_branch_roles_tolerates_a_contract_without_model_config"
        status: pass
    human_judgment: false
  - id: D5
    description: "The whole experiments/tests/test_evaluate_test.py module passes after both tasks (89 cases, 0 failed or errored)"
    verification:
      - kind: test
        ref: "experiments/tests/test_evaluate_test.py (whole module, junit 16-36-tee.xml)"
        status: pass
    human_judgment: false

duration: 100min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 36: STAGE_FLAGS-derived help and the IN-02/IN-03/IN-04 evaluate_test hardening Summary

**The `--help` of `--confirm-unlock`, `--new-test-access`, `--reason` and `--rerun` is now generated from `STAGE_FLAGS` (so it cannot drift again), a plan naming a positive class other than the task's last class exits 2 at preflight, the deletion CI bootstrap uses the protocol seed instead of the RNG seed, and a model contract without `model_config` no longer crashes the channel-gate summary; synthetic-only, no real number changed.**

## Performance

- **Duration:** about 100 min wall time, 59 min 20 s of them the whole-module run
- **Tasks:** 2 (a tracer, one TDD auto task)
- **Files:** 2 modified, none created

## Accomplishments

- **Task 1 (tracer, 757bcb1):** `_stages_taking(name)` returns `"stages: " + ", ".join(stage for stage in STAGES if name in STAGE_FLAGS[stage])`. The four help strings are rebuilt around it with the wording of the plan (for example `--rerun`: "recompute a code-only fix into test/rerun_<n>/ under the same access (stages: run, attention)"). `COLUMNS=400 evaluate_test.py --help` shows "stages: preflight, seed-refits, freeze, run" for `--new-test-access` and "stages: run, attention" for `--rerun`. `test_flag_help_names_the_stages_that_take_it` finds each argparse action by `dest`, compares the stage list with the `STAGE_FLAGS` membership and with the literal expected lists, and asserts the stale "run only" text is gone. The 16-25 deferred item (stale help of `--reason` and `--rerun`) is closed.
- **Task 2 (46c7ba3):** three hardening fixes with their tests (written first, RED confirmed for each reason: preflight passed with the wrong class, the spy saw 4242 at `summarize_deletion`, `_branch_roles` did not exist).
  - **IN-02:** `load_heldout_inputs` raises `_config_error` naming the expected class when `plan["metrics"]["positive_class_for_auc"]` is present and not `task.class_names[-1]`. `calibration_on_test` and `selective_prediction` score the last class, and every stage reads the plan through this loader, so the failure comes at preflight, before the lock; the failing `preflight.json` records `config_invalid` and the message.
  - **IN-03:** `summarize_deletion(..., seed=settings.boot_seed)`; `deletion_probe` keeps `settings.deletion_seed`. `_attention_payload` records `bootstrap_seed` beside the deletion `seed`.
  - **IN-04:** `_branch_roles(contract)` returns the `branch_roles` list when `(contract.model_config or {})` holds one, else `None`; `_attention_channel_gate` calls it.

## IN-03: no published number changes

The real plan `experiments/configs/heldout_eval.yaml` sets both seeds to the same value, so the seed handed to the bootstrap is 1337 before and after the fix:

- line 54: `bootstrap: {B: 10000, seed: 1337, ci: percentile, ...}   # = protocol bootstrap {B, seed, method}`
- line 79: `deletion: {q_percent: [1, 5, 10, 20], random_draws: 20, seed: 1337, ...}`

The published `attention_checks.json` of the real run is never recomputed (no `--rerun` was run) and gains no `bootstrap_seed` key; the key appears in future attention runs only. The real plan also names `positive_class_for_auc: LUSC` (line 52), the last class, so IN-02 does not touch it (`test_real_heldout_plan_is_pinned` passes in the main checkout).

## Verification

- Task 1 verify selection (`flag_help_names_the_stages or unused_stage_flags or reason_exit_table`): 3 passed, and the `--help | grep "stages: run, attention"` command passed.
- Task 2 verify selection (`positive_class_must_be_the_last or deletion_bootstrap_uses_the_protocol or branch_roles_tolerates or attention_checks_json_schema or real_heldout_plan_is_pinned`): 5 passed (3 min 25 s).
- Whole `experiments/tests/test_evaluate_test.py` in the background: `.rc` 0, junit 89 cases, 0 failed or errored, 59 min 20 s (85 before this plan plus four new tests).
- Acceptance greps: `def _stages_taking` 1, `def _branch_roles` 1, `seed=settings.boot_seed` 3 (it was 2).
- The real lock `data/eval_locks/tcga_nsclc_luad_lusc/*.json` still has `access_count` 1 and sha256 prefix `51def041`. No command touched the real held-out test, the real lock or a real run directory.

## Deviations from Plan

### Auto-fixed Issues

None - plan executed exactly as written, with two notes:

- The module docstring already carried the 16-35 paragraph on the prepared second access (`--new-test-access --reason TEXT` at preflight, seed-refits and freeze, the lock-count rules, `subject_already_accessed`) and the exit table entry, so step 3 of Task 1 needed no further edit; the docstring was checked against `STAGE_FLAGS` and is accurate.
- The tracer feedback gate: the tracer's `<verify>` (selection plus the help grep) passed before Task 2 started. The run was non-interactive, so no human checkpoint was returned.

**Pre-existing, left alone (out of scope):** `ruff check` reports import-order and unused-`noqa` findings in `evaluate_test.py` (one `RUF100` at the same line in HEAD before this plan) and several `RUF059`/`I001`/`PLC3002` findings in `tests/test_evaluate_test.py`; none comes from the lines of this plan.

**Total deviations:** 0. **Impact:** none.

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat model (T-16-127..T-16-130, all mitigated: help generated from `STAGE_FLAGS` and test-pinned; positive class checked in the shared loader; bootstrap seed equals the protocol seed with both recorded and spy-tested; `_branch_roles` returns `None` instead of raising).

## Self-Check: PASSED

- Commits 757bcb1 and 46c7ba3 exist (`git log`); `experiments/evaluate_test.py` and `experiments/tests/test_evaluate_test.py` are present; no commit deleted a file.
- Real lock unchanged (access_count 1, sha256 prefix 51def041).

## Next Phase Readiness

Ready for the remaining Phase 16 gap plans (16-38 documents the changed D-07 count-0 contract and can cite the help text). EVV-01 and EVV-02 are not marked complete here (sibling gap plans still declare them).
