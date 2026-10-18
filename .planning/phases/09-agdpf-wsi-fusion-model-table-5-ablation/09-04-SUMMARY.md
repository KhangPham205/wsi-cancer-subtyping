---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 04
subsystem: model
tags: [contract-1.1, torch-free, validator, cross-branch, factory-roundtrip, dual-path]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-01: DualPathABMIL, DualPathABMILConfig, torch-free DUAL_PATH_* constants, factory entry dual_path_abmil"
provides:
  - "CheckpointContract._validate_dual_path: torch-free, dict-only, never-raising rule set for dual_path_abmil, called from _validate_core"
  - "CheckpointContract.summary()['fusion'] (model_config.fusion for dual_path_abmil, None for abmil), all existing keys kept"
  - "Synthetic V4 checkpoint round-trip through save_checkpoint / read_contract / load_checkpoint with a strict factory load"
  - "Cross-branch compatibility tests proving part k is checked against its own encoders[k] and that parts from different extractions or patch counts are refused"
  - "test_dual_path_validation_is_torch_free subprocess guard (listing a dual-path registry never imports torch)"
affects: [09-05, 09-06, ablation-runner, inference-multi-part, model-registry-listing, report-ui]

actuals:
  tokens: 4850
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Architecture-specific contract validation lives beside the generic rules and reads plain dicts, so the FastAPI process can list dual-path checkpoints without torch"
    - "Mutation table (case id -> contract mutation, expected message fragment) drives a parametrized rejection matrix, each case also checked through read_contract on a written copy"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/models/checkpoint.py
    - src/ai/tests/test_abmil_and_checkpoint.py

key-decisions:
  - "The legacy encoder == encoders[0] mirror rule stays single-sourced in _validate_v11; _validate_dual_path adds no second copy (a test pins that exactly one message is produced)"
  - "No cross-part rule was added: cross_part_problems already covers slide_id, slide_version, extraction_id, manifest_fingerprint and patch_count (D-15, RESEARCH A12); verified by mutation that removing extraction_id from CROSS_PART_IDENTITY_KEYS fails the cross-branch test"
  - "A 1.0 dual-path contract is an error, reported by _validate_dual_path (dual_path_abmil requires format_version '1.1')"

patterns-established:
  - "Dict-only validators for a new architecture: type-check every config value before use and turn malformed input into a message, never an exception"

requirements-completed: [FUS-01]

coverage:
  - id: D1
    description: "A dual-path contract is validated, listed with its fusion and loaded strictly through the factory, reproducing the saved model's logits"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_abmil_and_checkpoint.py#TestDualPathContract"
        status: pass
    human_judgment: false
  - id: D2
    description: "Malformed dual-path contracts (role order, dim sum, encoder dim, fusion, legacy encoder mismatch, format 1.0, scope, reduction, single branch, malformed values) are refused by validate() and by read_contract"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_abmil_and_checkpoint.py#TestDualPathRejections"
        status: pass
    human_judgment: false
  - id: D3
    description: "Branch parts from different extractions or with different patch counts are refused, and part k is checked against its own encoder entry"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_abmil_and_checkpoint.py#TestCrossBranchCompatibility"
        status: pass
    human_judgment: false
  - id: D4
    description: "Listing a registry holding a dual-path contract ends with torch absent from sys.modules"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_abmil_and_checkpoint.py#TestDualPathTorchFree::test_dual_path_validation_is_torch_free"
        status: pass
    human_judgment: false

duration: 17min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 04: Dual-path checkpoint contract validation Summary

**Torch-free `_validate_dual_path` rule set and `summary()["fusion"]` for the `dual_path_abmil` checkpoint contract, with a strict factory round-trip and cross-branch rejection tests (ROADMAP SC1 second sentence).**

## Performance

- **Duration:** 17 min
- **Started:** 2026-10-18T04:38:56Z
- **Completed:** 2026-10-18T04:56:31Z
- **Tasks:** 2 (1 tracer, 1 TDD-flagged auto)
- **Files modified:** 2

## Accomplishments

- `CheckpointContract._validate_dual_path` (called from `_validate_core` only when `architecture == "dual_path_abmil"`) rejects: a non-1.1 format; `branch_roles` malformed, repeated, unknown or not matching `encoders[k].role`; `branch_dims` malformed, not matching `encoders[k].embedding_dim`, or not summing to `embedding_dim` and `model_config.in_dim`; unknown fusion; a single branch with a non-concat fusion; `fusion_scope` inconsistent with the fusion; a `ca_reduction` that does not divide `align_dim * branches`. Every malformed value becomes a message, never an exception, and `torch` is never imported.
- `summary()` gains `fusion` (the fusion name for dual-path, `None` for `abmil`) and keeps every existing key.
- A synthetic V4 checkpoint (format 1.1, cnn then transformer, 16 + 16 = 32) round-trips `save_checkpoint` -> `read_contract` -> `load_checkpoint(allow_synthetic=True)` through `build_model` with a strict state-dict load; the loaded `DualPathABMIL` reproduces the saved model's logits within 1e-6.
- `check_features_compatibility` is shown (tests only, no code change) to check part k against its own `encoders[k]` entry and to refuse parts from different extractions (`extraction_id: parts disagree`), different patch counts, other identity keys, and a part naming the wrong encoder (`part 1 (transformer): encoder_id ...`).
- The subprocess guard proves that listing a registry holding a dual-path contract leaves `torch` out of `sys.modules`.

## Tracer gate

Task 1 was the `type="tracer"` slice. After its commit its `<verify>` was re-run end to end (121 passed). **Tracer gate auto-approved (user policy: auto-approve if green).** Expansion (Task 2) then started.

## Task Commits

1. **Task 1: Synthetic V4 checkpoint round-trips through validation and the factory (tracer)** - `af901ed` (feat)
2. **Task 2: Rejection matrix, cross-branch rules and the torch-free listing guard** - `a5f1e8b` (test)

**Plan metadata:** recorded in the `docs(09-04)` commit that follows this summary.

## Files Created/Modified

- `src/ai/wsi_ai/models/checkpoint.py` - `_validate_dual_path`, its call in `_validate_core`, `summary()["fusion"]`. `cross_part_problems` and every one-part problem string are untouched.
- `src/ai/tests/test_abmil_and_checkpoint.py` - `make_dual_contract`, `dual_part_manifest` helpers and `TestDualPathContract`, `TestDualPathRejections`, `TestCrossBranchCompatibility`, `TestDualPathTorchFree` (32 new tests).

## Decisions Made

- The legacy-encoder mirror rule (D-13) is not duplicated: `_validate_v11` remains its only source, and `test_legacy_encoder_mirror_has_a_single_source_message` asserts exactly one message.
- No cross-part rule was added (D-15 resolves to "Phase 5 already has it"). To make sure the existing coverage is real, `CROSS_PART_IDENTITY_KEYS` was temporarily mutated to drop `extraction_id` and the cross-branch test failed as it should, then the file was restored byte-identical (not committed).
- A format 1.0 dual-path contract is reported by the dual-path rule set rather than by a separate gate, so the message names the architecture requirement.

## Deviations from Plan

### TDD gate note (Task 2)

Task 2 is marked `tdd="true"`, but the tracer (Task 1) already delivered `_validate_dual_path` as the plan prescribes ("Add `_validate_dual_path` ... from `_validate_core`" is in Task 1's action). The Task 2 behaviour tests therefore passed on first run and no RED commit exists, and no implementation change was needed ("only fix a validator message or ordering issue the tests reveal": none revealed). This is not a skipped RED: the fail-fast rule was honoured by investigating why the tests passed, and mutation checks proved they are discriminating. With `_validate_dual_path` disabled, 17 of the 32 Dual/CrossBranch tests failed; with `extraction_id` dropped from `CROSS_PART_IDENTITY_KEYS`, the cross-branch extraction test failed. Both mutations were reverted before committing.

**Total deviations:** 0 auto-fixed (Rules 1-3). **Impact on plan:** none; code and scope exactly as planned, only the RED commit is structurally absent.

## Issues Encountered

None. Pre-existing ruff findings in `test_abmil_and_checkpoint.py` (`C408` at `make_contract`, `RUF059` in `TestRegistry`) are out of scope and untouched; the new code adds none.

## Verification

- Plan verify: `pytest tests/test_abmil_and_checkpoint.py tests/test_checkpoint_v11.py tests/test_dual_path.py` -> 150 passed (was 118 before this plan).
- Task 2 selector (`-k "dual_path or cross_branch or torch_free or compat"`) -> 36 passed.
- Full suites at the end (GPU lease free, `{"held": false}`): src/ai **1672 passed, 1 skipped** (wave-1 baseline 1640 + 32 new), experiments **506 passed**, backend **196 passed**. Real data under `data/` and `experiments/runs` unchanged in `git status`.
- Acceptance: `grep -c "def _validate_dual_path"` = 1; `grep -c '"fusion":'` = 1; `git diff -U0 -- checkpoint.py | grep -c "def cross_part_problems"` = 0 and no `cross_part` line changed in either task commit.

## Known Stubs

None.

## Threat Flags

None. All four threats in the plan (T-09-05..T-09-08) are mitigated as planned: `_validate_dual_path` plus the rejection matrix (T-09-05), per-part entry check plus `cross_part_problems` plus cross-branch tests (T-09-06), `load_checkpoint`'s `weights_only=True` and SHA check unchanged with a strict factory load (T-09-07), dict-only validator plus the torch-free subprocess guard (T-09-08).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

The torch-free contract layer now validates, lists and loads dual-path checkpoints, so 09-05 and later plans can write and read dual-path contracts through `save_checkpoint` / `load_checkpoint` and rely on `check_features_compatibility` for multi-part safety.

## Self-Check: PASSED

- `src/ai/wsi_ai/models/checkpoint.py` and `src/ai/tests/test_abmil_and_checkpoint.py` exist and are committed.
- Commits `af901ed` and `a5f1e8b` exist in `git log`.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
