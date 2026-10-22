---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 25
subsystem: evaluation
tags: [gap-closure, gap-1, gap-2, protocol-v3, refit-rule, chance-level-guard, torch-free, tdd]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-10 protocol freeze/amendment functions (write_frozen_v1, record_pilot_g, check_amendment, check_shared_hparams); 07-24 TrainingConfig.restore_best"
provides:
  - "wsi_ai.evaluation.refit_rule: torch-free, numpy-free definition of E (lower median of CV best epochs), refit training overrides and the four-check chance-level guard"
  - "canonical_refit_block() / validate_refit_block(): the pre-registered protocol-v3 cv.refit block, validated in canonical and synthetic-fixture modes"
  - "protocol.record_refit_rule / check_refit_amendment / check_protocol_chain / protocol_refit_block and a v3-aware check_shared_hparams"
affects: [07-26, 07-27, 07-28, 07-29, 07-30, 07-31, phase-09-refits, phase-16]

actuals:
  tokens: 16500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Single shared definition (refit_rule.py) imported by protocol writer, refit script, registration and tests"
    - "Fail-closed guard: an undefined metric fails its check; two-part chance check passes only when its refusal is definitely false"
    - "Amendment chain v1 -> v2 -> v3 with from_sha256 byte pins and CV-run byte-copy integrity check"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/refit_rule.py
    - src/ai/tests/test_refit_rule.py
  modified:
    - src/ai/wsi_ai/evaluation/protocol.py
    - src/ai/tests/test_eval_protocol.py

key-decisions:
  - "inner_val_not_at_chance passes only when its refusal (AUC <= max AND |NLL - ln K| <= tol) is definitely false: a defined AUC above the maximum, or a defined NLL off the prior. An undefined NLL beside AUC <= 0.5, or an undefined AUC beside an on-prior NLL, is refused (fail closed)."
  - "The canonical block stores lr_scheduler and early_stopping as the strings 'none'; the training override maps lr_scheduler to {type: none} and early_stopping_patience to E (patience == epochs can never trigger inside E epochs)."
  - "check_shared_hparams ignores its protocol_sha256 argument for protocol_version >= 3 and expects the from_sha256 of the single amendment record with from_version 2; a v3 without exactly one such record cannot match any shared-hparams file."
  - "record_refit_rule keeps refit_block as a synthetic-fixture escape (structural validation only); a real cohort passes None and gets the canonical block. Canonical-ness for real cohorts is enforced by validate_refit_block(canonical=True) at the callers (07-31, refit/register scripts)."

patterns-established:
  - "ProtocolError.kind: None | 'state' (wrong protocol version/amendment state) | 'integrity' (byte copy differs) for new raisers; existing raisers unchanged"
  - "Messages name keys, never file contents; new problems from validate_refit_block are prefixed 'cv.refit: ' when surfaced through check_refit_amendment"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "refit_epochs returns the lower median of the CV best epochs (39 for the 15 real V0 counts, order independent, deterministic for even n) and refuses empty/bool/non-int/<1 input; refit_training_overrides gives fixed E epochs, constant lr, no early stopping, final weights"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_refit_rule.py#test_refit_epochs_lower_median"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_refit_rule.py#test_training_overrides_are_fixed_epochs_final_weights"
        status: pass
    human_judgment: false
  - id: D2
    description: "evaluate_refit_guard refuses an uninformative checkpoint with four fail-closed checks and decided boundaries; the halted 07-22 refit shape and the epoch-1 CV unit shape are refused, a trained shape passes"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_refit_rule.py#test_guard_passes_a_trained_model_and_refuses_the_plateau"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_refit_rule.py#test_guard_boundaries"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_refit_rule.py#test_guard_fails_closed_on_undefined"
        status: pass
    human_judgment: false
  - id: D3
    description: "canonical_refit_block / validate_refit_block define the pre-registered v3 cv.refit block; canonical=True accepts only it, canonical=False accepts structurally valid synthetic variants; module is torch-free"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_refit_rule.py#test_canonical_block_validation"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_refit_rule.py#test_refit_rule_is_torch_free"
        status: pass
    human_judgment: false
  - id: D4
    description: "record_refit_rule turns the committed-shape v2 into v3 (cv.refit + one amendment, ADR-38) with state/integrity refusals; check_refit_amendment, check_protocol_chain and the v3-aware check_shared_hparams keep the freeze (nothing but cv.refit changes; shared-hparams file unchanged)"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_record_refit_rule_writes_v3"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_record_refit_rule_refusals"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_check_refit_amendment_flags_other_changes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_check_protocol_chain_v2_and_v3"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_check_shared_hparams_v3_names_the_v2_sha"
        status: pass
    human_judgment: false
  - id: D5
    description: "Pre-registration integrity (prohibition): no v3 check accepts non-refit content that differs from v2, and no refit rule defaults silently (no default E, no default guard pass)"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol.py#test_check_refit_amendment_flags_other_changes"
        status: pass
    human_judgment: true
    rationale: "The thresholds and rule become pre-registered protocol v3 content (costly to reverse); the user-approved commit of v3 on the real configuration is 07-31, so a human must confirm the values before they are frozen."

duration: 17min
completed: 2026-10-16
status: complete
---

# Phase 7 Plan 25: Protocol-v3 refit rule and chance-level guard Summary

**Torch-free refit rule (E = lower median of CV best epochs, constant lr, no early stopping, final weights), a four-check fail-closed chance-level guard, and protocol v2 -> v3 record/check functions that change nothing but `cv.refit`.**

## Performance

- **Duration:** 17 min
- **Started:** 2026-10-16T14:57:45Z
- **Completed:** 2026-10-16T15:14:23Z
- **Tasks:** 2
- **Files modified:** 4 (2 created, 2 modified)

## Accomplishments

- `refit_rule.py` (stdlib only) is the single definition of E, the refit training overrides and the guard. The 15 real V0 best-epoch counts give E = 39 in any order; even counts take the lower middle value (never a mean); empty, bool, float, zero or negative input raises `RefitRuleError`.
- `evaluate_refit_guard` runs `train_nll_below_chance` (<= ln K - 0.025), `train_balanced_accuracy` (>= 0.60), `inner_val_auroc_defined` and `inner_val_not_at_chance` (refused only when AUC <= 0.5 AND |NLL - ln K| <= 0.005) on the kept weights. Boundaries carry a 1e-12 inclusive float guard and are tested at the exact threshold values; K = 3 uses ln 3; output is JSON-safe (`allow_nan=False` round-trips).
- `protocol.py` gains `record_refit_rule`, `check_refit_amendment`, `check_protocol_chain`, `protocol_refit_block`, `FROZEN_HEADER_V3`, `REFIT_AMENDMENT_REASON` and `ProtocolError.kind`; `check_shared_hparams` accepts a v3 protocol whose shared-hparams file still names the v2 sha, so `tcga_nsclc_shared_hparams.yaml` stays unchanged. A scratch-copy dry run on the committed v2 shape (live file untouched) produced a v3 whose `check_refit_amendment` is empty and whose block passes `validate_refit_block(canonical=True)`.

## Task Commits

1. **Task 1: refit_rule.py end to end (tracer)** - `ddc03c8` (feat)
2. **Task 2: protocol v3 record/check functions** - `74165bb` (feat)

**Plan metadata:** committed with this SUMMARY (docs: complete plan)

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/refit_rule.py` - constants, `RefitRuleError`, canonical block and validator, `refit_epochs`, `refit_training_overrides`, `evaluate_refit_guard`
- `src/ai/tests/test_refit_rule.py` - 14 tests (parametrised bad-input and undefined-metric cases included)
- `src/ai/wsi_ai/evaluation/protocol.py` - v3 amendment writer, chain and amendment checks, v3-aware shared-hparams check
- `src/ai/tests/test_eval_protocol.py` - 8 new v3 tests; the 12 pre-existing tests are unchanged and pass

## Decisions Made

See `key-decisions` above. In short: fail-closed three-valued logic for the two-part chance check; patience set to E so it cannot trigger inside a fixed-epoch refit; the v3 shared-hparams expectation is the v2 sha from the record with `from_version` 2; `refit_block` override kept for synthetic fixtures only.

## Deviations from Plan

None - plan executed exactly as written.

Notes that are not deviations: (1) Task 1 is a `tracer`; auto mode is off (`workflow.auto_advance` and `_auto_chain_active` are false) and the run is a sequential executor that is never resumed, so no mid-flight `checkpoint:human-verify` was emitted: the tracer `<verify>` is a fully automated pytest, it passed before Task 2 started, and it was re-run green at the end together with Task 2's verify (`workflow.human_verify_mode` is unset, so the end-of-phase default applies). (2) The tracer was committed as one `feat` commit (tests plus module) as the plan instructs; the plan is `type: execute`, so the RED/GREEN split of the TDD gate does not apply.

## Issues Encountered

- `ruff` reports two pre-existing `I001` import-order findings in `protocol.py` (they were present at HEAD before this plan); left untouched as out of scope. The new code adds no findings.
- The `<verification>` full-suite run (`cd src/ai && pytest -q`) exited 0 (one pre-existing skip: `tests/test_filelock.py` reads `/proc`).

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was introduced.

## Known Stubs

None.

## Threat Flags

None. New surface is pure functions plus an atomic rewrite of a caller-supplied protocol path; `experiments/configs/eval_protocol.yaml` was neither modified nor committed (`git diff --stat -- experiments/configs/` is empty).

## Next Phase Readiness

- 07-31 can call `record_refit_rule` on the real v2 (user-approved commit) and then `validate_refit_block(..., canonical=True)`, `refit_epochs`, `refit_training_overrides(block, E)` with `restore_best: False` (07-24) and `evaluate_refit_guard` from the refit and registration scripts.
- Open for the user at 07-31: the guard thresholds and the lower-median rule are pre-registered content once v3 is committed; changing any of them afterwards needs `protocol_version` 4 and a DECISIONS entry. ADR-38 is referenced by the v3 amendment record and header but is not yet written in `docs/DECISIONS.md` (the DECISIONS entry belongs to the plan that commits v3).

## Self-Check: PASSED

- FOUND: src/ai/wsi_ai/evaluation/refit_rule.py
- FOUND: src/ai/tests/test_refit_rule.py
- FOUND commits: ddc03c8, 74165bb
- Task verify commands and the plan-level full-suite run pass; acceptance criteria re-run: 14 `def test_` in test_refit_rule.py (>= 9), `refit_epochs` prints 39, no torch/numpy import in refit_rule.py, 4 `def` lines in protocol.py, `git diff --stat -- experiments/configs/` empty.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-16*
