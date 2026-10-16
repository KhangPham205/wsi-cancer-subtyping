---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 26
subsystem: model-card
tags: [gap-closure, gap-3, gap-4, cr-01, wr-02, wr-06, model-card, honesty, tdd]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-03 model card builder; 07-25 refit_rule.WEIGHTS_FINAL_EPOCH and protocol v3"
provides:
  - "model card that cannot say 'not yet evaluated' while a manifest or the lock records a held-out access"
  - "calibration block with at_bound, n_fits_at_bound, per_repeat_t and a generated qualification sentence"
  - "describe_architecture(contract), variant from the refit manifest, description/architecture drift validation"
  - "_limitations(contract, encoders): conditional ImageNet item and the fixed-epoch refit-rule item"
affects: [07-27, 07-28, 07-30, phase-10-model-card-display, phase-16-held-out-evaluation]

actuals:
  tokens: 21000
  tasks: 2
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Card text generated from contract/temperature numbers only; nothing hard-coded"
    - "build refuses (ValueError -> register exit 7) rather than writing a card that misstates held-out or calibration status"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/models/model_card.py
    - src/ai/tests/test_model_card.py
    - src/backend/tests/test_analysis_api.py

key-decisions:
  - "The fixed-epoch refit limitation is inserted directly before the temperature-transfer item (both are about the refit model); the other D-30 items keep their order"
  - "A final_epoch refit contract without a positive integer training.refit.epochs makes build raise ValueError instead of printing a vague limitation"
  - "Synthetic cards carry model.variant null (not 'V0'); the variant pattern is checked whenever it is non-null"
  - "A missing manifest test_access_count is an error (honesty: absence is not zero); only a missing test_lock counts as zero"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "Held-out accounting: validate rejects not_yet_evaluated with a non-zero count; build refuses manifests with test_access_count or test_lock.access_count_after != 0"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_not_yet_evaluated_requires_zero_access_count"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_build_refuses_manifests_with_test_access"
        status: pass
    human_judgment: false
  - id: D2
    description: "Shipped temperature flags on the card (at_bound, n_fits_at_bound, per_repeat_t) and refusal of an at-bound temperature"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_card_carries_temperature_flags"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_card_refuses_at_bound_temperature"
        status: pass
    human_judgment: false
  - id: D3
    description: "Generated calibration qualification sentence (before/after cross-fitted Brier, ECE 5 equal-mass bins, NLL; lower is better; refit-model approximation)"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_calibration_qualification_is_generated"
        status: pass
    human_judgment: true
    rationale: "Tests pin the numbers and forbidden words; whether the wording reads as honest to a reviewer is a judgment call (prohibition verified by judgment)"
  - id: D4
    description: "Architecture description and variant derived from the contract and refit manifest, with drift validation"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_architecture_description_comes_from_the_contract"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_variant_comes_from_the_refit_manifest"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_validate_rejects_description_or_architecture_drift"
        status: pass
    human_judgment: false
  - id: D5
    description: "Limitations: fixed-epoch refit-rule item for final_epoch weights; ImageNet item only for ImageNet-pretrained encoders; D-30 order kept"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_refit_rule_limitation"
        status: pass
    human_judgment: false

duration: 63min (includes the tracer human-verify pause)
completed: 2026-10-16
status: complete
---

# Phase 7 Plan 26: Model card honesty fixes Summary

**Model card that refuses a held-out access or an at-bound temperature, qualifies "calibrated" with its own cross-fitted numbers, and derives its architecture, variant and refit-rule limitation from the contract**

## Performance

- **Duration:** 63 min wall clock, including the pause at the tracer gate
- **Started:** 2026-10-16T15:16:57Z
- **Completed:** 2026-10-16T16:20Z
- **Tasks:** 2 (both TDD; 4 task commits)
- **Files modified:** 3

## Accomplishments

- GAP-3 / CR-01: `validate_model_card` rejects `not_yet_evaluated` with `test_access_count != 0`. `build_model_card` raises `ValueError` (register exit 7) when the CV or refit manifest has a non-zero, missing or non-integer `test_access_count`, or `test_lock.access_count_after != 0`.
- GAP-4 / WR-02: the trained card's calibration carries `at_bound`, `n_fits_at_bound` and `per_repeat_t` (contract first, `temperature.json` as fallback). A trained card is invalid unless `calibration.at_bound is False`, and a missing flag also fails.
- `calibration_qualification(temperature)` writes the before and cross-fitted after Brier, ECE (5 equal-mass bins) and NLL with three decimals, "lower is better", and that T comes from the CV fold models and is applied to a different (refit) model. No number is hard-coded.
- GAP-4 / WR-06: `describe_architecture(contract)` (V0: `resnet50_trunc_imagenet (frozen) → gated ABMIL (256/128, dropout 0.35) → linear head`). `model.variant` comes from the refit manifest and must match `^V[0-9]+$`. Validation with a contract rejects architecture or description drift.
- `_limitations(contract, encoders)`: the D-30 list in order, the ImageNet item only when every card encoder is ImageNet-pretrained, plus the fixed-epoch refit-rule limitation when `training.refit.weights == "final_epoch"` (E from `training.refit.epochs`).
- `load_model_card` is unchanged in behaviour (None for missing, invalid or stale cards; unknown keys ignored); the module stays torch-free.

## Task Commits

1. **Task 1 (tracer): held-out accounting and shipped temperature**
   - RED `1671f52` (test)
   - GREEN `a949645` (feat)
   - Tracer gate: approved by the user ("approved") before Task 2.
2. **Task 2: architecture, variant and limitations**
   - RED `7f95b90` (test)
   - GREEN `69d37b3` (feat)

**Plan metadata:** committed separately (docs: complete plan)

## Files Created/Modified

- `src/ai/wsi_ai/models/model_card.py` - builder and validator changes above; `ARCHITECTURE_DESCRIPTION` kept only as the documented V0 example string.
- `src/ai/tests/test_model_card.py` - nine new tests named in the plan plus fixtures (`REFIT_MANIFEST` gains `variant`, `v0_contract`, `build_for`).
- `src/backend/tests/test_analysis_api.py` - `write_trained_model_dir` fixture inputs only: temperature flags (Task 1) and refit manifest `variant: "V0"` (Task 2); no assertion changes.

## Decisions Made

- The fixed-epoch refit limitation sits right before the temperature-transfer item; every other D-30 item keeps its order (the plan fixes the content, not the slot).
- A `final_epoch` refit contract with no positive integer `training.refit.epochs` makes build raise rather than print a limitation without E.
- Synthetic cards carry `variant: null`; non-null variants must match the pattern.
- A missing manifest `test_access_count` is an error (absence is not evidence of zero accesses); a missing `test_lock` is treated as zero, as the plan specifies.

## Deviations from Plan

None - plan executed exactly as written.

Notes: the RED commit for Task 2 imports `describe_architecture` through the module object so the tests fail on behaviour rather than at collection. Two remaining `ruff` C408 findings in `tests/test_model_card.py` (`dict(` in older fixtures) were already present before this plan and were left alone (scope boundary).

## Issues Encountered

None.

## Verification

- `cd src/ai && pytest -q tests/test_model_card.py tests/test_inference.py` passed.
- `cd src/backend && pytest -q tests/test_analysis_api.py` passed (`test_models_list_exposes_card_summary` still sees variant V0).
- Full `src/ai` suite exits 0; full `src/backend` suite exits 0; `experiments/tests/test_refit_register.py` 12 passed.
- Acceptance: `grep '"variant": "V0"' model_card.py` prints nothing; `def describe_architecture` and `def _limitations` each appear once; `test_model_card_module_is_torch_free` passes.

## Known Stubs

None.

## Threat Flags

None. Mitigations T-07-91 (held-out accounting), T-07-92 (contract-derived description), T-07-93 (text generated from numbers, privacy scan unchanged) and T-07-94 (at_bound false required) are implemented and tested.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was added.

## Next Phase Readiness

- The real registration (07-28 adds `at_bound`, `n_fits_at_bound`, `per_repeat_t` to the refit contract calibration) can build a card that already refuses held-out access and at-bound T; until then `temperature.json` supplies the fallback.
- No blockers.

## Self-Check: PASSED

All four commits (1671f52, a949645, 7f95b90, 69d37b3) and the three modified files exist.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-16*
