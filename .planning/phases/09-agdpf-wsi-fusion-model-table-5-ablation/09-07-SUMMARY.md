---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 07
subsystem: inference
tags: [inference, multi-encoder, composite-id, extract_features_multi, guard-removal, channel-gate]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-04: dual-path contracts validate (format 1.1, branch roles, per-part encoders)"
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-06: predictor.validate_parts, bag_feature_key, load_attention_arrays, attention.h5 1.1 single-part writes"
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-01: DualPathABMIL with instance_stats['channel_gate_mean']"
provides:
  - "pipeline.run_slide_inference serves multi-part (dual-path) checkpoints: per-part checks, per-part cache lookup, one extract_features_multi pass for the missing parts, one validate_parts over all part manifests, contract-order concatenation"
  - "composite inference id from bag_feature_key(part feature ids in contract order); 1.1 result keys in contract order with part-0 legacy mirrors"
  - "attention.h5 channel_gate_mean [N, B] float32 (attrs branch_roles, note) for concat_channel_attention"
  - "the pipeline-side multi-encoder guard (08 D-33 / 05 D-25) is gone"
affects: [09-02, 09-08, 09-09, 09-26, phase-10-visualization, phase-14-persistence]

actuals:
  tokens: 8546
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "One per-part loop for every contract: a 1.0 checkpoint is one part, so the single-encoder path has no fast path that bypasses the loop"
    - "Part-k error prefix only when there are two or more parts, so one-part messages stay byte-identical"
    - "Missing multi-part preprocessing precondition is checked before any encoder load or patch read"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/inference/pipeline.py
    - src/ai/tests/test_inference.py

key-decisions:
  - "Row-count safety net after validate_parts: the loaded part arrays and every part patch_count must equal the manifest patch count, else IncompatibleCheckpointError (T-09-16); validate_parts runs first so differing extractions are reported by name"
  - "A one-part contract keeps its pre-extraction cache_hit semantics (False once it extracted); multi-part hits come from each extract_features_multi outcome, like the worker"
  - "runtime.feature_extraction is the runtime of the first part that was actually computed (the shared pass), null when every part hit"
  - "channel_gate_mean attrs sit on the dataset (D-20); branch_roles comes from model_config.branch_roles, falling back to the contract encoder roles"

patterns-established:
  - "DualEnv test helper: reuses Phase 8 Synthetic from test_worker, routes the pipeline's own load_encoder to it, spies extract_features_multi, builds registered synthetic V3/V4/V0 checkpoints"

requirements-completed: [FUS-02]

coverage:
  - id: D1
    description: "A synthetic V4 checkpoint predicts end to end from two branch caches and writes multi-part 1.1 artifacts (tracer)"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_dual_path_end_to_end_mechanics"
        status: pass
    human_judgment: false
  - id: D2
    description: "Only the missing parts are extracted, in one extract_features_multi pass; a repeat reuses the stored result"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_only_missing_parts_extracted"
        status: pass
    human_judgment: false
  - id: D3
    description: "Parts from different extractions and parts with unequal row counts are refused (incompatible_model), never concatenated, and no inference directory is written"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_parts_from_different_extractions_rejected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_parts_with_unequal_row_counts_rejected"
        status: pass
    human_judgment: false
  - id: D4
    description: "Compatibility is checked once over all part manifests; the one-part check_feature_compatibility and validate_features are never called for a dual-path contract; each part is checked against its own contract entry"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_dual_path_prediction_skips_single_part_check"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_failing_part_is_named"
        status: pass
    human_judgment: false
  - id: D5
    description: "A multi-part contract whose missing part has a legacy PIL-resize spec fails with UnsupportedPreprocessingError (encoder_unavailable) before any encoder load or extraction"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_multi_part_with_legacy_pil_spec_is_encoder_unavailable"
        status: pass
    human_judgment: false
  - id: D6
    description: "channel_gate_mean is written only for concat_channel_attention"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_gate_dataset_only_for_channel_attention"
        status: pass
    human_judgment: false
  - id: D7
    description: "An interrupted artifact write leaves no inference directory and no temporary directory; the retry publishes exactly one result and a repeat reuses it"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_interrupted_write_leaves_no_partial_result"
        status: pass
    human_judgment: false
  - id: D8
    description: "Invariant: a one-part V0 contract goes through the same per-part loop and keeps bag_feature_key == feature_cache_id and the unchanged one-part inference id; its cache miss still uses extract_features"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_single_part_contract_uses_multi_part_path"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestMultiEncoderPipeline::test_single_part_cache_miss_keeps_extract_features"
        status: pass
    human_judgment: false

duration: 14 min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 07: Multi-part run_slide_inference Summary

**run_slide_inference now serves dual-path checkpoints end to end: per-part checks and cache lookup over contract.encoders, one extract_features_multi pass for the missing parts, one validate_parts over all part manifests, a composite bag_feature_key inference id, and multi-part 1.1 artifacts with a channel_gate_mean dataset, with the pipeline-side multi-encoder guard removed.**

## Performance

- **Duration:** 14 min
- **Started:** 2026-10-18T06:19:06Z
- **Completed:** 2026-10-18T06:33:30Z
- **Tasks:** 2 (Task 1 tracer, Task 2 behaviour tests)
- **Files modified:** 2

## Accomplishments

- The contract-handling block is a loop over `contract.encoders` (a 1.0 checkpoint is one part). Per part: spec, availability (licence included), weights sha and preprocessing fingerprint against that part's contract entry, then `FeatureCacheIdentity.build` and `find_feature_cache`. Messages gain a `part k (role): ` prefix only with two or more parts, so one-part strings are unchanged.
- Missing parts are extracted in one `extract_features_multi` call with `release_cuda_memory()` in `finally`. With two or more parts a missing spec that has `resize_to` set and a non-torch backend raises `UnsupportedPreprocessingError` (an `EncoderUnavailableError`) before any load or patch read. A one-part contract keeps `extract_features`.
- `predictor.validate_parts` runs once over all part manifests; the loaded parts and every patch count must equal the manifest patch count; the bag is the contract-order `np.concatenate`.
- `inference_id = compute_inference_id(bag_feature_key(ids), model_id, weights_sha)`; result.json lists `encoder_ids`/`feature_cache_ids`/`feature_cache_hits` in contract order, legacy keys are part 0, `feature_cache_hit == all(hits)`, `model_fusion` is the contract fusion, `runtime.feature_extraction` is null when every part hit.
- `attention.h5` gets `channel_gate_mean` [N, B] float32 with `branch_roles` (JSON) and the association-only `note`, only when the model reports it (concat_channel_attention).
- `test_multi_encoder_contract_refused_before_extraction` is replaced in the same commit by `test_dual_path_end_to_end_mechanics`; `TestMultiEncoderPipeline` has 11 tests (the plan's seven behaviours plus four extra: unequal row counts, failing part named, single-part cache miss, and the plan's tracer).

## Tracer gate

Tracer gate auto-approved (user policy: auto-approve if green). After committing Task 1 (`81bc70f`) the tracer verify `tests/test_inference.py tests/test_worker.py tests/test_inference_results_v11.py` was re-run: 51 passed.

## Task Commits

1. **Task 1: synthetic V4 checkpoint predicts end to end with two branch caches (tracer)** - `81bc70f` (feat)
2. **Task 2: missing-part extraction, misalignment refusal, preprocessing precondition, gates, atomicity, single-part invariant** - `f5de181` (test)

**Plan metadata:** recorded in the docs(09-07) commit that adds this summary.

_Note on Task 2 (tdd="true"): the pipeline was already complete after the tracer, so the behaviour tests passed on first run and no pipeline defect was revealed; there is no separate RED commit. To show the tests are not vacuous, each key guard was mutated and the matching test failed (skipping validate_parts, the PIL precondition, the row-count check, extracting all parts instead of the missing ones, the gate dataset, and the temporary-directory cleanup); the pipeline was restored byte-identically from the committed version._

## Files Created/Modified

- `src/ai/wsi_ai/inference/pipeline.py` - multi-part `run_slide_inference`, `_feature_extraction_runtime`, `_branch_roles`, `_write_result(..., contract)` writing `channel_gate_mean`; guard removed; docstring updated
- `src/ai/tests/test_inference.py` - `DualEnv` helper and `dual` fixture, `TestMultiEncoderPipeline` (11 tests); the old guard test is removed

## Decisions Made

See `key-decisions` above. Notably the row-count check sits after `validate_parts` so cross-extraction and cross-patch-count disagreements are reported with their names, and the extra check only guards against a cache whose file rows drift from its manifest.

## Deviations from Plan

### Auto-fixed Issues

None needed for correctness. One test-authoring correction (not a product deviation): the first version of `test_interrupted_write_leaves_no_partial_result` counted `h5py.Group.create_dataset` calls from the start, so the simulated failure landed inside the feature-cache writers instead of the result write. The mutation check exposed this (removing the temporary-directory cleanup did not fail the test). The test now pre-caches both parts and asserts the failure is the third dataset of `attention.h5`; with the cleanup removed it fails, with it present it passes.

### Extras beyond the plan's list

- Added `test_parts_with_unequal_row_counts_rejected`, `test_failing_part_is_named` (T-09-17/T-09-20 per-part sha and availability, part prefix) and `test_single_part_cache_miss_keeps_extract_features`, because the threat register assigns mitigations to those branches and the plan's seven behaviours did not exercise them.

**Total deviations:** 0 auto-fixed product deviations, 3 extra tests. **Impact on plan:** none; scope stayed inside `pipeline.py` and `test_inference.py`.

## Issues Encountered

- A first draft of the single-part invariant test counted two `FeatureCacheIdentity.build` calls because `extract_features` builds its own identity on a cache miss; the test now pre-caches so only the pipeline's per-part loop builds an identity, and a separate test covers the one-part cache-miss path.
- `INFERENCE_PIPELINE_VERSION` stays 1.0.0 (the single bump is 09-02), so 1.1 multi-part artifacts written now carry pipeline_version 1.0.0 (see the 09-06 decision); the new tests assert equality with the constant, not a literal.

## Verification

- `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_inference.py tests/test_worker.py tests/test_inference_results_v11.py`: 61 passed.
- `-k "MultiEncoderPipeline or single_part or interrupted"`: 11 passed.
- Full src/ai suite: 1701 passed, 1 skipped (tests/test_filelock.py:133). Baseline 1691 + 11 new tests - 1 replaced test.
- Acceptance greps: "Multi-encoder inference is not available" in pipeline.py = 0; `extract_features_multi(` = 1; `bag_feature_key(` = 1; removed test = 0, `test_dual_path_end_to_end_mechanics` = 1; `class TestMultiEncoderPipeline` = 1.
- ruff: no new findings in the two files (pre-existing I001, C408 x2, RUF009 unchanged).
- Backend and experiments suites were not re-run: this plan touches only `src/ai`. The backend API guard (`analysis_service.py`, "Multi-encoder inference is not available in this version.") is out of this plan's scope and remains for 09-08.

## Threat Flags

None. No new network endpoint, auth path or schema at a trust boundary; T-09-16..T-09-20 mitigations are implemented and tested as listed above.

## Known Stubs

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready: 09-08 can remove the API guard and submit multi-encoder predict jobs; the worker's `run_inference_job` already returns `feature_cache_id` (part 0) and may want the list keys.
- 09-02 owns the pipeline version bump; the dual-path tests assert against `INFERENCE_PIPELINE_VERSION`, so they follow the bump.
- AGENTS.md and docs/ARCHITECTURE.md still say the API refuses multi-encoder prediction; that text changes with 09-08.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: src/ai/wsi_ai/inference/pipeline.py
- FOUND: src/ai/tests/test_inference.py
- FOUND commits: 81bc70f, f5de181
