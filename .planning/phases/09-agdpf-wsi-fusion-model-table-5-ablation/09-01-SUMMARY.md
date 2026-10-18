---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 01
subsystem: model
tags: [model, dual-path, abmil-hook, class-contribution, factory, synthetic]

requires:
  - phase: 05-model-factory-and-checkpoint-contract
    provides: "build_model factory with lazy string targets, torch-free checkpoint.py contract layer, ABMIL with exact two-pass chunked pooling"
provides:
  - "wsi_ai.models.dual_path: DualPathABMILConfig, BranchAligner, ChannelAttentionFusion, ResidualMLPFusion, DualPathInstanceEncoder, DualPathABMIL, count_parameters (V1-V5 in one class)"
  - "ABMIL instance-encoder hook (_build_instance_encoder/_encode), supports_class_contribution, exact per-patch class_contribution, instance_stats"
  - "torch-free constants DUAL_PATH_ARCHITECTURE / DUAL_PATH_BRANCH_ROLES / DUAL_PATH_FUSIONS and SUPPORTED_ARCHITECTURES = (abmil, dual_path_abmil)"
  - "factory registry entry dual_path_abmil"
affects: [09-02, 09-04, 09-05, 09-06, ablation-runner, contract-validation, inference-contributions, report-ui]

actuals:
  tokens: 6900
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Instance-encoder hook on a base model so chunked inference and class contributions are inherited, not re-implemented"
    - "Stats sink dict passed through the encoder, collected only in the unchunked path and chunk pass 2"
    - "Validator enum accepts a not-yet-built option (late_channel_attention) and the model refuses it with a stable CheckpointError message"

key-files:
  created:
    - src/ai/wsi_ai/models/dual_path.py
    - src/ai/tests/test_dual_path.py
  modified:
    - src/ai/wsi_ai/models/abmil.py
    - src/ai/wsi_ai/models/checkpoint.py
    - src/ai/wsi_ai/models/factory.py
    - src/ai/tests/test_abmil_and_checkpoint.py

key-decisions:
  - "Default ABMIL._build_instance_encoder returns today's Sequential so instance_encoder.0.* keys and every 1.0 checkpoint are unchanged (pinned by test_abmil_state_dict_keys_unchanged)"
  - "V6 (late_channel_attention) stays in the config enum but DualPathABMIL.__init__ raises CheckpointError before building any module (D-10)"
  - "Config validation runs the structural checks (roles, lengths, in_dim sum) before the fusion/scope/reduction checks, and every message names the offending field"

patterns-established:
  - "Config coercion of JSON lists to tuples via object.__setattr__ in a frozen dataclass __post_init__"
  - "Exact param-count tests with the arithmetic recorded in the test docstring"

requirements-completed: [FUS-01]

coverage:
  - id: D1
    description: "ABMIL instance-encoder hook is backward compatible: V0 state-dict keys unchanged and all pre-existing ABMIL/checkpoint tests pass"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_abmil_and_checkpoint.py#TestABMIL::test_abmil_state_dict_keys_unchanged"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_checkpoint_v11.py (whole file, unchanged)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Exact per-patch class contributions: column sums equal the logits (atol 1e-5) for V0, V1 and V4, unchunked and chunked"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_class_contribution_sums_to_logits"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_abmil_class_contribution_sums_to_logits_unchunked_and_chunked"
        status: pass
    human_judgment: false
  - id: D3
    description: "V1-V5 built from one dual_path_abmil class via the factory with exact D-09 parameter counts, full D-06 config validation (8 invalid cases), pinned state-dict keys and explicit V6 refusal"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_param_counts_match_spec"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_config_validation"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_dual_path_state_dict_keys_pinned"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_factory_rejects_unimplemented_late_fusion"
        status: pass
    human_judgment: false
  - id: D4
    description: "Exact chunked inference for concat, concat_channel_attention and concat_residual_mlp, channel-gate statistics only for the channel-attention fusion, branch split in contract order, chunked evaluation refused in train mode"
    requirement: FUS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_chunked_equals_unchunked"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_channel_gates_only_for_channel_attention"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_split_branches_follows_contract_order"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_dual_path.py#test_chunked_refused_in_train_mode"
        status: pass
    human_judgment: false

duration: 26min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 01: AGDPF-WSI Dual-Path Model Summary

**V1-V5 dual-path fusion ABMIL in one factory-registered class on a backward-compatible ABMIL instance-encoder hook, with exact per-patch class contributions, exact chunked inference and the D-09 parameter counts (V0 328,835 ... V4/V5 627,875).**

## Performance

- **Duration:** 26 min (phase start 02:42Z to 03:08Z; Task 1 by the previous executor, Tasks 2-3 plus close-out by the continuation agent)
- **Started:** 2026-10-18T02:42:03Z
- **Completed:** 2026-10-18T03:08:40Z
- **Tasks:** 3
- **Files modified:** 6 (2 created, 4 modified)

## Accomplishments

- `ABMIL` gained `_build_instance_encoder` / `_encode` hooks, `supports_class_contribution`, and `forward(..., return_contributions, return_instance_stats)` returning `ABMILOutput.class_contribution [N, C] = a_i * (W_c h_i + b_c)` whose column sums equal the logits. The default encoder is still the original `Sequential`, so V0 keys and every existing checkpoint are untouched.
- `wsi_ai.models.dual_path` implements the AGDPF-WSI instance encoder (per-branch LayerNorm + Linear + GELU + Dropout alignment, optional channel-attention or residual-MLP fusion, projection) as a drop-in encoder for `DualPathABMIL`; one class covers V1-V5 and is registered lazily in the factory.
- `DualPathABMILConfig` enforces the full D-06 rule set (eight invalid configurations plus unsupported activation, gate, input norm, align dropout) with messages that name the field; V6 is accepted by the enum but refused at build time with `CheckpointError("fusion 'late_channel_attention' (V6) is not implemented in v1.0")`.
- Exact parameter counts verified against D-09: V0 328,835; V1 = V2 = 330,627; V3 594,563; V4 = V5 627,875.
- Chunked inference is exact for every fusion (N=1000, chunk 128, atol 1e-5) including contributions and `channel_gate_mean`, which exists only for `concat_channel_attention` and only on request.

## Task Commits

1. **Task 1: V4 end to end through the factory (tracer)** - `341e0c5` (feat)
2. **Task 2: Full config validation, all fusions, exact counts, pinned keys, V6 refusal**
   - RED `ad86a76` (test): 10 of 60 tests fail (7 validation cases, 2 extra validation tests, V6 message)
   - GREEN `2c24339` (feat): full `__post_init__` rules and `DualPathABMIL.__init__` V6 refusal
3. **Task 3: Channel-gate statistics, exact chunking, contribution identity** - `ebfb25d` (test; no production change needed)

**Plan metadata:** recorded in the docs(09-01) commit that carries this file.

## Files Created/Modified

- `src/ai/wsi_ai/models/dual_path.py` - config, aligner, fusions, instance encoder, `DualPathABMIL`, `count_parameters`
- `src/ai/wsi_ai/models/abmil.py` - instance-encoder hook, contributions, stats sink, chunked pass 1/2 via `_encode`
- `src/ai/wsi_ai/models/checkpoint.py` - torch-free dual-path constants, `SUPPORTED_ARCHITECTURES`
- `src/ai/wsi_ai/models/factory.py` - `dual_path_abmil` lazy registry entry
- `src/ai/tests/test_dual_path.py` - 31 FUS-01 model tests (sizes, validation, keys, V6, round trip, chunking, contributions, gates)
- `src/ai/tests/test_abmil_and_checkpoint.py` - `test_abmil_state_dict_keys_unchanged`

## Decisions Made

- Kept the V0 `Sequential` encoder as the hook default so the checkpoint-binding prohibition (T-09-01) holds structurally, not just by test.
- Validate structure (roles, lengths, `in_dim` sum) before fusion/scope/reduction so the first failing field is the most fundamental one.
- Refuse V6 in `DualPathABMIL.__init__` before `super().__init__()`, so no module is built for an unimplemented fusion; the encoder keeps a defensive "Unsupported dual-path fusion" branch for unknown values.

## Deviations from Plan

None - plan executed exactly as written.

TDD note (not a deviation): `tdd="true"` Task 2 had a partial RED. The parameter-count, pinned-key, round-trip and `in_dim`-sum tests passed on first run because the Task 1 tracer already built the real model, so they act as spec pins; the validation and V6 tests failed first, for the expected reason (`DID NOT RAISE`, wrong message), then went green. Task 3 behaviours (stats, chunking, contribution identity) were already implemented by the tracer, so its tests passed immediately and no production change was needed; the plan's "fix any non-exactness the tests reveal" step found nothing to fix. I added one test beyond the plan (`test_channel_gate_mean_is_per_branch_block_mean`) because the other gate tests would not catch a wrong block ordering in `channel_gate_mean`.

## Issues Encountered

- Baseline vs final suite: baseline before Task 1 was 1590 collected, 1589 passed, 0 failed, 1 skipped (`tests/test_filelock.py:133`). Final (GPU lease free, `{"held": false}`): 1621 passed, 1 skipped, 0 failed = baseline 1589 + 32 new tests (31 in `test_dual_path.py`, 1 in `test_abmil_and_checkpoint.py`).
- Acceptance counts: 6 param-count cases and 8 validation cases pass; `grep` counts match (`def _build_instance_encoder` 1, `def _encode` 1, factory target 1, `DUAL_PATH_FUSIONS = ` 1, V6 message 1, `"channel_gate_mean"` 1); `checkpoint.py` has no torch import.
- Out-of-scope findings logged in `deferred-items.md`: two pre-existing ruff findings in `test_abmil_and_checkpoint.py` and pre-existing mypy errors outside this plan's files.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Next Phase Readiness

- Ready for the plans that consume the model: contract validation for `dual_path_abmil` (09-04) can import the torch-free constants; the ablation runner can build V1-V5 through `build_model`; contributions and gate stats are available for the explanation layer.
- No blockers. V6/V7 intentionally not implemented in v1.0 (D-10).

## Self-Check: PASSED

- Files exist: `src/ai/wsi_ai/models/dual_path.py`, `src/ai/tests/test_dual_path.py` (FOUND).
- Commits exist: `341e0c5`, `ad86a76`, `2c24339`, `ebfb25d` (FOUND via `git log`).
- Plan verification: `tests/test_dual_path.py tests/test_abmil_and_checkpoint.py tests/test_checkpoint_v11.py tests/test_training_runner.py` 136 passed; full `src/ai` suite 1621 passed, 1 skipped.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
