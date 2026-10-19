---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 16
subsystem: models
tags: [model-card-1.1, cr-01, honesty, licence-notice, deployment, ablation-block, dual-path]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-04 dual-path contract validation (encoders[], branch_roles, fusion); 09-12 refit/ablation contract blocks"
provides:
  - "model-card/1.1: encoders with licence fields, license_notice, ablation, deployment and model.fusion blocks"
  - "dual-path describe_architecture derived from model_config and the encoder ids only (exact V4 line pinned)"
  - "07-REVIEW CR-01 closed: card honesty derived from the CV and refit run manifests, recorded as provenance.run_honesty_levels"
  - "validate_model_card(card, *, contract=None, deployed_variant=None) with the deployment, licence, encoder-count and ablation rules"
  - "REFIT_LIMITATION_PREFIX, card_refit_note, card_calibration_note for the API (07-REVIEW WR-04)"
affects: [09-17 register_model --ablation-run/--deployed, 09-08 backend ModelInfo notes, 09-23..09-26 real registration, Phase 16 held-out block (card 1.2)]

actuals:
  tokens: 10800
  tasks: 3
  commits: 7

tech-stack:
  added: []
  patterns:
    - "schema-gated validation: 1.1 rules apply to model-card/1.1 only, so 1.0 and future 1.2 cards stay readable"
    - "card encoders[] re-derived from the contract on validation, so a hand-edited licence flag is caught"
    - "honesty is derived from run manifests, never a constant; a run that records no level counts as not trained"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/models/model_card.py
    - src/ai/tests/test_model_card.py
    - experiments/tests/test_refit_register.py
    - src/backend/tests/test_analysis_api.py

key-decisions:
  - "model-card/1.1 is emitted for ablation/deployment/dual_path_abmil, otherwise the 1.0 card is byte-identical to Phase 7"
  - "1.1 rules are keyed on schema == model-card/1.1 exactly, so a 1.2 card with other ablation shapes still validates (forward compatibility test kept)"
  - "a dual-path contract refuses a 1.0 card, and build_synthetic_card emits 1.1 for dual-path contracts, so licences and encoder count are never unchecked"
  - "a trained-provenance contract may carry SYNTHETIC-TESTED only when provenance.run_honesty_levels is recorded and not all trained; absent levels (the registered V0 card) keep the blanket refusal"
  - "a 1.1 TRAINED-ON-REAL card must record run_honesty_levels; 1.0 cards without them (registered V0) stay valid"

patterns-established:
  - "Deployment is pre-registered: deployed needs selected_by 'eval_protocol.deployed_variant' and variant_id == deployed_variant when the caller supplies it"

requirements-completed: [FUS-04]

coverage:
  - id: D1
    description: "A deployed V4 model-card/1.1 lists both encoders with licences and the ImageNet label, the ablation wording and the exact architecture line, and loads through load_model_card"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_v4_card_1_1_builds_validates_and_loads"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_dual_path_card_lists_encoders_and_license_notice"
        status: pass
    human_judgment: false
  - id: D2
    description: "Card honesty follows the CV and refit runs; a synthetic-cohort run can never produce a TRAINED-ON-REAL card (CR-01)"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_card_honesty_follows_runs"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_validate_refuses_trained_card_for_synthetic_runs"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_trained_contract_synthetic_runs_card_is_valid"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_refit_register.py#test_refit_register_synthetic_writes_card"
        status: pass
    human_judgment: false
  - id: D3
    description: "Deployment pre-registration, ablation-member, encoder-count and licence-notice rules, plus note helpers for the API"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_deployment_requires_protocol_variant"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_single_branch_card_needs_one_encoder"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_card_1_0_still_valid"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_card_note_helpers"
        status: pass
    human_judgment: false

duration: 26min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 16: Model card 1.1 and CR-01 Summary

**model-card/1.1 for the dual-path variants (encoder licences, non-commercial notice, ablation, pre-registered deployment, exact V4 architecture line) and 07-REVIEW CR-01 closed by deriving card honesty from the CV and refit run manifests.**

## Performance

- **Duration:** 26 min
- **Started:** 2026-10-18T07:00:13Z
- **Completed:** 2026-10-18T07:26:20Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 4 (2 in the plan list, 2 fixture/expectation updates)

## Accomplishments

- `build_model_card(..., *, ablation=None, deployment=None)` emits `model-card/1.1` when either is given or the architecture is `dual_path_abmil`; otherwise the Phase 7 1.0 card is unchanged (the registered V0 card still validates and loads).
- 1.1 `encoders[]` entries carry `license_id` and `license_requires_acceptance`; `license_notice` ("Non-commercial use only (ConvNeXtV2 weights CC-BY-NC-4.0)") is required whenever any encoder needs acceptance (V1, V3, V4, V5; not V2). The model block gains `fusion`; the full 64-hex `weights_sha256` stays beside the prefix.
- `describe_architecture` for `dual_path_abmil` reads only `model_config` and the encoder ids; the real V4 contract gives exactly `ConvNeXtV2-T + Swin-T (frozen, ImageNet-22k→1k) → per-patch LN/align 256 + SE channel attention (r=16) → gated ABMIL (256/128, dropout 0.35) → linear head`, with concatenation (V3), residual MLP (r=16) (V5) and single-branch (V1/V2) forms. The V0 text is produced by the same shared `_abmil_head` helper and is unchanged.
- CR-01: the honesty level is TRAINED-ON-REAL only when both run manifests record it, otherwise SYNTHETIC-TESTED with the synthetic note. `provenance.run_honesty_levels {cv, refit}` records the levels; validation refuses TRAINED-ON-REAL when either is not trained and allows SYNTHETIC-TESTED on a trained-provenance contract only when the recorded runs are not trained.
- Validation rules (error-accumulating, never raising): deployed needs `selected_by == "eval_protocol.deployed_variant"` and `variant_id == deployed_variant` when given; `ablation_member` needs `variant_id` and `ablation.run_id`; dual-path cards need one encoder entry per branch (1 for V1/V2, 2 for V3-V5); encoders must match those derived from the contract.
- `REFIT_LIMITATION_PREFIX` (used by `_limitations`), `card_refit_note(card)` and `card_calibration_note(card)` expose the validated qualifiers for the API.

**Tracer gate auto-approved (user policy: auto-approve if green).** After the tracer commit `aeda5e4` its `<verify>` (`pytest tests/test_model_card.py`) was re-run: 34 passed, so the expansion tasks continued.

## Task Commits

1. **Task 1: V4 card 1.1 builds, validates and loads (tracer)** - `aeda5e4` (feat)
2. **Task 2: CR-01 card honesty follows the runs** - RED `c4f4c5e` (test), GREEN `d52fb4b` (fix)
3. **Task 3: deployment, ablation-member, encoder-count and licence rules; note helpers** - RED `4375e17` (test), GREEN `a207472` (feat)

**Plan metadata:** recorded in the docs(09-16) commit that follows this file.

## Files Created/Modified

- `src/ai/wsi_ai/models/model_card.py` - schema 1.1, dual-path description, run-derived honesty, 1.1 validation rules, note helpers.
- `src/ai/tests/test_model_card.py` - ten new tests plus dual-path fixtures (`dual_trained_contract`, `build_dual`, `ABLATION`, `DEPLOYMENT`); the shared CV/refit manifest fixtures now record `TRAINED-ON-REAL`.
- `experiments/tests/test_refit_register.py` - the synthetic-cohort registration now asserts SYNTHETIC-TESTED, the synthetic note and `run_honesty_levels` (see changed assertions below).
- `src/backend/tests/test_analysis_api.py` - the card fixture's run manifests record `TRAINED-ON-REAL`.

### CR-01 assertion changes in test_refit_register.py

`test_refit_register_synthetic_writes_card`, the trained-provenance copy registered with `--allow-synthetic` over SYNTHETIC-TESTED runs (after the `schema == "model-card/1.0"` assertion), gained three assertions:
- `card["honesty_level"] == "SYNTHETIC-TESTED"` (before the card said TRAINED-ON-REAL implicitly; no assertion existed),
- `card["honesty_note"]` equals the synthetic note,
- `card["provenance"]["run_honesty_levels"] == {"cv": "SYNTHETIC-TESTED", "refit": "SYNTHETIC-TESTED"}`.

No existing assertion in that file expected TRAINED-ON-REAL for a synthetic cohort (the earlier assertion at the synthetic-provenance card was already SYNTHETIC-TESTED); real-card assertions are unchanged.

## Decisions Made

See `key-decisions` in the frontmatter. In short: 1.1 rules are keyed on the exact schema string; dual-path contracts refuse a 1.0 card; encoders are re-derived from the contract on validation; absent run levels keep the registered V0 card valid.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Backend card fixture needed run honesty levels**
- **Found during:** Task 2 (CR-01 GREEN)
- **Issue:** `src/backend/tests/test_analysis_api.py::write_trained_model_dir` builds a card from manifests with no `honesty_level`; under CR-01 that now (correctly) yields SYNTHETIC-TESTED and the backend assertions for `TRAINED-ON-REAL` would fail.
- **Fix:** the fixture's CV and refit manifests now record `"honesty_level": "TRAINED-ON-REAL"` (they model real runs). No production backend code changed.
- **Files modified:** `src/backend/tests/test_analysis_api.py`
- **Verification:** backend suite 196 passed.
- **Committed in:** `d52fb4b`

**2. [Rule 2 - Missing critical] Dual-path cards must be 1.1, and encoders re-derived from the contract**
- **Found during:** Task 3
- **Issue:** a dual-path checkpoint with a 1.0 card, or a 1.1 card whose `license_requires_acceptance` flag was edited, would skip the licence notice and encoder-count rules (T-09-57).
- **Fix:** validation refuses a 1.0 card for a dual-path contract, compares the card's `encoders` with those derived from the contract, and `build_synthetic_card` emits 1.1 for dual-path contracts.
- **Files modified:** `src/ai/wsi_ai/models/model_card.py`
- **Verification:** `test_dual_path_card_lists_encoders_and_license_notice`, `test_card_1_0_still_valid`.
- **Committed in:** `a207472`

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 missing critical)
**Impact on plan:** both are needed for correctness of the stated threats; no scope creep.

## Issues Encountered

- `test_card_weights_sha_full_64_hex` passed in its RED run: the existing validator already rejects a prefix-only `model.weights_sha256`. The test is kept as a regression guard for the edge probe; it is not a new rule.
- Plan test-ID listing had no experiments tests to add; `test_refit_register.py` was only edited for CR-01 expectations (38 passed).

## Known Stubs

None.

## Threat Flags

None. The new card blocks pass the existing `scan_public_payload(forbid_internal_ids=True)` check (T-09-56); no new endpoint, file access or trust boundary.

## Verification

- `src/ai/tests/test_model_card.py`: 43 passed. `experiments/tests/test_refit_register.py`: 38 passed.
- Full suites: src/ai 1725 passed, 1 skipped (baseline 1715 + 10 new tests); experiments 525 passed; backend 196 passed (incl. the real V0 test).
- Real files under `data/models` and `experiments/runs` are byte-identical before and after the final suite run; the registered V0 model/card were never rewritten.
- Acceptance greps: `MODEL_CARD_SCHEMA_1_1 = "model-card/1.1"` 1, `SE channel attention (r=16)` in test file 1+, `run_honesty_levels` in model_card.py 2+, `def card_refit_note` 1.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-17 can pass `ablation=` from `stats/comparisons.json` and `deployment=` with `selected_by=DEPLOYED_SELECTED_BY` and the protocol's `deployed_variant` to `validate_model_card(..., deployed_variant=)`.
- 09-08/backend can read `card_refit_note` and `card_calibration_note` instead of searching free text.
- The registered V0 1.0 card is unaffected and still loads.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: src/ai/wsi_ai/models/model_card.py, src/ai/tests/test_model_card.py, experiments/tests/test_refit_register.py, src/backend/tests/test_analysis_api.py
- FOUND commits: aeda5e4, c4f4c5e, d52fb4b, 4375e17, a207472
