---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 10
subsystem: cv-runner-and-protocol
tags: [cv-runner, run-cv-unit, xr-03, protocol, pre-registration, amendment, pilot-g-rule]

requires:
  - phase: 05-training-evaluation-contracts
    provides: TrainingContext, run_training seam, TestLock / TestAccessRefused, GPU lease, eval-protocol/1.0 loader
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: 07-16 seam hardening (patient-level leak refusal, TrainingDivergedError, calibration kwarg), 07-19 protocol template fixture and test isolation, 07-04 frozen CV split
provides:
  - "CVContext, CVUnitSpec, CVUnitResult, unit_seed, run_cv_unit in wsi_ai.training.runner (the Phase 9 interface)"
  - "cv-unit-report/1.0 unit report and D-19 OOF rows (patient_key only)"
  - "protocol.write_frozen_v1, check_training_defaults, check_amendment, select_learning_rate, record_pilot_g, check_shared_hparams"
  - "pilot-g/1.0 and shared-hparams/1.0 schema constants, FROZEN_HEADER"
affects: [07-02, 07-13, 07-17, 07-18, 07-21, phase-09, phase-16]

actuals:
  tokens: 14000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "CV unit = exactly one run_training call; guards (empty outer_val, locked test ids, caller-held lease) run before any training or write"
    - "Provenance shas reach units through ctx.cfg (cv_provenance, config_sha256, variant, ablation); CVContext gains no further field"
    - "Protocol life cycle as tested pure functions over tmp files: template -> frozen v1 -> v2 (one amendment) with a derived shared-hparams file written first"

key-files:
  created:
    - src/ai/tests/test_cv_runner.py
    - src/ai/tests/test_eval_protocol.py
  modified:
    - src/ai/wsi_ai/training/runner.py
    - src/ai/wsi_ai/evaluation/protocol.py

key-decisions:
  - "run_cv_unit requires ctx.cfg['cv_provenance'] with the three shas and raises ValueError without it, so a unit checkpoint can never silently lack its training.cv provenance"
  - "run_cv_unit accepts an optional keyword-only log callable (default print) forwarded to run_training; the D-16 signature (spec, ctx) is unchanged"
  - "The unit report omits the per-slide predictions of run_training's report (OOF rows are the carrier); everything else is copied, none of it path-valued"
  - "select_learning_rate uses a 1e-12 float guard so a delta of exactly 0.005 (0.905 - 0.900 is 0.0050000000000000044 in floats) is still a tie"
  - "record_pilot_g recomputes the lr rule when pilot_g.json carries per_lr/fold_auc lists and refuses a chosen_lr that does not follow it; it writes the shared-hparams file before the protocol so a failure leaves v1 in place"
  - "check_amendment additionally requires protocol_version == v1 + 1 and a set v2 learning_rate (beyond the plan's list; both are conditions of a well-formed v2)"

patterns-established:
  - "Refusal messages carry reason codes, counts and set names, never slide ids or file contents (TestAccessRefused, ProtocolError)"
  - "Lazy imports of wsi_ai.tasks.splits and wsi_ai.datasets.cohort_batch inside write_frozen_v1 keep protocol.py torch-free and cycle-free"

requirements-completed: [BAS-02]

coverage:
  - id: D1
    description: "CVContext is a frozen TrainingContext subclass adding only cfg, test_ids, test_policy, lease; model_config aliases model_overrides and cannot be passed to the constructor"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_cv_context_is_training_context_and_model_config_aliases_overrides"
        status: pass
    human_judgment: false
  - id: D2
    description: "run_cv_unit makes one Phase 5 run_training call with the D-16 arguments, pinned extraction, effective model_config and OOF logits equal to the seam's outer_val predictions; report carries lr history and passes the privacy profile"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_run_cv_unit_goes_through_phase5_run_training"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_run_cv_unit_oof_logits_equal_seam_predictions"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_prediction_rows_carry_patient_key_not_patient_id"
        status: pass
    human_judgment: false
  - id: D3
    description: "A locked test id in any role raises TestAccessRefused(test_id_in_training_sets) before run_training with the read-only lock count; a CUDA unit without a held caller lease raises GpuLeaseConfigError; units never acquire or release a lease; divergence propagates"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_run_cv_unit_refuses_test_ids_when_locked"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_run_cv_unit_uses_caller_lease_never_acquires"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_run_cv_unit_propagates_divergence"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_runner.py#test_unit_seed_rule"
        status: pass
    human_judgment: false
  - id: D4
    description: "write_frozen_v1 freezes the template into v1 (schema kept, cv untouched, training_defaults_sha256 and repeat_index_base 0 at top level, SITE_CV_5X3 / PATIENT_SENSITIVITY_CV_5X3 round trip) and refuses re-freezing"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_frozen_v1_required_keys"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_write_frozen_v1_refuses_bad_inputs"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_training_defaults_sha_mismatch_detected"
        status: pass
    human_judgment: false
  - id: D5
    description: "select_learning_rate applies the pre-registered rule (inclusive 0.005 tie to 1e-4, undefined folds excluded and counted, undefined mean refused)"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_select_learning_rate_rule_and_tie_boundary"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_select_learning_rate_undefined_folds_excluded_and_counted"
        status: pass
    human_judgment: false
  - id: D6
    description: "record_pilot_g writes v2 with one amendment (from_sha256, cv_split_sha256, test_set_sha256), the matching derived shared-hparams YAML, refuses a re-record and a foreign pilot copy; check_amendment allows only shared_hparams changes"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_record_pilot_g_writes_v2_with_from_sha_and_split_sha"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_record_pilot_g_writes_matching_shared_hparams_yaml"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_record_pilot_g_refuses_foreign_pilot_copy_and_bad_summaries"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_check_amendment_allows_only_shared_hparams"
        status: pass
    human_judgment: false

duration: 15min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 10: CV unit runner and pre-registration protocol functions Summary

**`run_cv_unit` / `CVContext` train one CV fold through the unchanged Phase 5 `run_training` with locked-test-id and caller-lease guards, D-19 OOF rows and a privacy-checked unit report, plus tested `protocol.py` functions that freeze v1 from the template, apply the pre-registered lr rule and record the pilot-G amendment v2 with its derived shared-hparams file.**

## Performance

- **Duration:** about 15 min
- **Started:** 2026-10-15T11:57:00Z (approximate)
- **Completed:** 2026-10-15T12:12:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 4 (2 created)

## Accomplishments

- `CVContext(TrainingContext)` is frozen and adds only `cfg`, `test_ids`, `test_policy`, `lease`; `ctx.model_config is ctx.model_overrides` (property alias) and `CVContext(model_config=...)` is a `TypeError` (D-15).
- `run_cv_unit(spec, ctx)` makes exactly one `run_training` call (`val_ids = inner_val_ids`, eval sets `{train, inner_val, outer_val}`, `training_meta = {cv: {repeat, fold, unit_seed, cv_split_sha256, test_set_sha256, eval_protocol_sha256}}`), builds D-19 OOF rows from the seam's `outer_val` predictions (`patient_key`, `site_id`, logits, class-keyed probabilities; no `patient_id`) and writes `<unit_dir>/report.json` (`cv-unit-report/1.0`) atomically after `assert_public_payload_clean`. Extraction pins reach `resolve_bags` (a newer non-pinned cache is ignored; control assertion in the test).
- Guards before any training or write: empty `outer_val_ids` is a `ValueError`; with `test_policy == "locked"` any test id in train, inner or outer raises Phase 5 `TestAccessRefused(reason_code="test_id_in_training_sets", access_count=<read-only lock count>)`; a device needing the lease without a held `ctx.lease` raises `GpuLeaseConfigError`. The unit never touches the lease and `TrainingDivergedError` propagates with no report written.
- `unit_seed(r, k) = 1337 + 100*r + k`, verified equal to `CVFold.unit_seed` for every fold of a Phase 5 split.
- `protocol.py` (still torch-free) gained `write_frozen_v1`, `check_training_defaults`, `check_amendment`, `select_learning_rate`, `record_pilot_g`, `check_shared_hparams` plus `PILOT_G_SCHEMA`, `SHARED_HPARAMS_SCHEMA`, `FROZEN_HEADER`. v1 keeps `schema: eval-protocol/1.0`, never touches `cv`, and round-trips to `SITE_CV_5X3` / `PATIENT_SENSITIVITY_CV_5X3`; v2 is v1 + `protocol_version 2` + filled `shared_hparams` + one amendment, with `check_amendment(<pilot byte copy of v1>, v2) == []`.

## Task Commits

1. **Task 1 (tracer): CVContext + run_cv_unit end to end** - `584f191` (feat)
2. **Task 2 (TDD): unit guards** - RED `4211913` (test), GREEN `e57d338` (feat)
3. **Task 3 (TDD): protocol freeze, lr rule, amendment v2** - RED `a30e948` (test), GREEN `e73b1d1` (feat)

**Plan metadata:** recorded in the docs(07-10) commit that follows this file.

Tracer gate: the Task 1 verify (`test_cv_runner.py` + `test_training_runner.py`, also `test_runner_hardening.py`) was re-run after the last Task 1 edit and passed before the guard work started.

## Files Created/Modified

- `src/ai/wsi_ai/training/runner.py` - `CVContext`, `CVUnitSpec`, `CVUnitResult`, `unit_seed`, `run_cv_unit` and two guard helpers; `run_training` untouched.
- `src/ai/wsi_ai/evaluation/protocol.py` - the six protocol functions and schema constants.
- `src/ai/tests/test_cv_runner.py` - 12 tests (the 6 CONTEXT names plus OOF-logit equality, policy `evaluate`, empty outer_val, lock-count read, held-lease path, divergence).
- `src/ai/tests/test_eval_protocol.py` - 10 tests (the 5 CONTEXT names plus lr rule with undefined folds, bad-input refusal, foreign pilot copy, rule recompute).

## Decisions Made

See `key-decisions` above. The plan's own decisions (provenance through `ctx.cfg`, divergence propagates, `record_pilot_g` refuses a foreign pilot copy) were followed as written.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug in plan expectation] 0.905 - 0.900 is not <= 0.005 in floating point**
- **Found during:** Task 3 design (`test_select_learning_rate_rule_and_tie_boundary`)
- **Issue:** The rule is inclusive (`|delta| <= 0.005`) and the plan's boundary case is exactly 0.900 vs 0.905, but `0.905 - 0.900` evaluates to `0.0050000000000000044`, so a plain `<=` would pick 5e-4.
- **Fix:** A `1e-12` guard on the comparison; 0.9051 vs 0.900 still selects 5e-4.
- **Files modified:** `src/ai/wsi_ai/evaluation/protocol.py`
- **Committed in:** `e73b1d1`

**2. [Rule 2 - Missing critical] Extra integrity checks in the protocol functions**
- **Found during:** Task 3
- **Issue:** The plan lists the amendment conditions but not (a) that v2's `protocol_version` is v1 + 1, (b) that v2's learning rate is actually set, (c) that `write_frozen_v1` is given the defaults file the protocol names, (d) that a `chosen_lr` in `pilot_g.json` follows the rule when per-lr fold AUCs are present. Each one closes a way to record a malformed or unrelated amendment.
- **Fix:** Added as `check_amendment` / `write_frozen_v1` / `record_pilot_g` problems; all covered by tests.
- **Files modified:** `src/ai/wsi_ai/evaluation/protocol.py`, `src/ai/tests/test_eval_protocol.py`
- **Committed in:** `e73b1d1`

**3. [Plan note] Test-fixture adaptation**
- `LabeledSample` is a frozen dataclass, so the two-site OOF tests build their dataset with `dataclasses.replace(sample, site_id=...)` instead of assigning. The seed-rule test builds its own six-site dataset with `test_strategy="none"` (no held-out rows are needed to compare `unit_seed`).

---

**Total deviations:** 2 auto-fixed (1 bug in a plan expectation, 1 missing-critical), 1 fixture note
**Impact on plan:** No scope creep; every locked decision honoured.

## Issues Encountered

None blocking. `ruff` reports import-order findings in the touched files (the same style already present in untouched parts of `runner.py` and `protocol.py`); no project lint config enforces them, so they were left as is.

## Flagged assumption (edge probe)

- BAS-02 empty `outer_val` is a `ValueError` before training (implemented and tested); an empty `inner_val` is refused by Phase 5 `run_training` (unchanged); OOF rows keep `run_training`'s prediction order (sorted slide ids), as the plan assumed.

## Verification

- Plan checks: `test_cv_runner.py` + `test_eval_protocol.py` + `test_training_runner.py` + `test_eval_protocol_template.py` green; `import wsi_ai.evaluation.protocol` does not load torch (`python -I` assertion passed).
- Acceptance greps: five `runner.py` definitions found; six `protocol.py` definitions found; `test_id_in_training_sets` appears once in `runner.py`; the six CONTEXT `test_cv_runner` names exist; `git status --porcelain experiments/configs/eval_protocol.yaml` is empty; `git diff --name-only` for the plan lists only the four files above (no `trainer.py` or `bag_dataset.py`).
- Full suites from the main working tree: src/ai 1349 passed, 1 skipped (`tests/test_filelock.py:133`, Linux reads /proc); experiments 347 passed.

## Known Stubs

None.

## Threat Flags

None. T-07-35 (test-id guard before `run_training`, spy test), T-07-36 (`check_amendment`, re-record and foreign pilot copy refused, training-defaults sha), T-07-37 (units never acquire; `GpuLeaseConfigError`) and T-07-38 (`patient_key` only, registry-profile check before the report write) are implemented and tested. No new network, auth or file-access surface beyond atomic writes inside caller-provided paths.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-13 / 07-17 can call `run_cv_unit` with `ctx.cfg = {cv_provenance, config_sha256, variant}` and map `TrainingDivergedError` to exit 1; 07-02 / 07-21 can call `write_frozen_v1` and `record_pilot_g` on the real files (the live `eval_protocol.yaml` is still the template and was not modified here).
- `pilot_g.json` writers must emit `schema: pilot-g/1.0`, `chosen_lr`, `cv_split_sha256`, `test_set_sha256` and optionally `run_id` and `per_lr{<lr>: {fold_auc: [...]}}`.

## Self-Check: PASSED

- Files exist: `src/ai/tests/test_cv_runner.py`, `src/ai/tests/test_eval_protocol.py`, edited `runner.py` and `protocol.py`.
- Commits found in `git log`: 584f191, 4211913, e57d338, a30e948, e73b1d1.
- Plan-level verification re-run: both full suites green (counts above).

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
