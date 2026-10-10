---
phase: 05-training-evaluation-contracts
plan: 02
subsystem: ai-training-inference-contracts
tags: [multi-part-bags, feature-compatibility, bag-feature-key, inference-guard]
requires:
  - phase: 05-training-evaluation-contracts (05-06)
    provides: CheckpointContract.encoders normalisation, ENCODER_IDENTITY_KEYS, IncompatibleCheckpointError
provides:
  - BagPart, BagRecord.parts/extraction_id, extraction-grouped resolve_bags (selectors + extraction_ids pin)
  - multi-part FeatureBagDataset (concat, per-part row check, one shared keep set)
  - bag_feature_key, check_features_compatibility, cross_part_problems, one-part wrapper
  - D-25 multi-encoder inference guard
affects: [05-07 trainer, Phase 7 extraction pins, Phase 8 API guard, Phase 9 dual-path model]
plan_head_before: 55b350f6118843e4767cf6c7a0c59943ace1dd07
plan_head_after: 7bc7be863d00c5f231eb70df392f29d947246c9a
actuals:
  tokens: 14000
  tasks: 3
  commits: 6   # git rev-list --count 55b350f..HEAD; includes 2dbfb8c and the orchestrator docs commit e7e6422 carried in from the resume base
coverage:
  - id: D1
    description: "Two-part bag of one extraction is resolved, aligned, subsampled once, concatenated in contract order and keyed by bag_feature_key; single-part bags byte-identical to Phase 3"
    requirement: CTR-02
    verification:
      - {kind: unit, ref: "src/ai/tests/test_multipart_bags.py#test_two_part_bag_concat_order_and_shared_keep", status: pass}
      - {kind: unit, ref: "src/ai/tests/test_multipart_bags.py#test_single_part_bag_byte_identical_to_phase3_subsample", status: pass}
    human_judgment: false
  - id: D2
    description: "Per-part and cross-part compatibility with stable one-part strings; parts never combined across extractions"
    requirement: CTR-04
    verification:
      - {kind: unit, ref: "src/ai/tests/test_multipart_bags.py#test_check_features_compatibility_multi_part_and_cross_part_errors", status: pass}
      - {kind: unit, ref: "src/ai/tests/test_multipart_bags.py#test_parts_from_different_extractions_never_combined", status: pass}
    human_judgment: false
  - id: D3
    description: "bag_feature_key contract order; single-encoder inference id unchanged; multi-encoder inference refused before extraction"
    requirement: CTR-03
    verification:
      - {kind: unit, ref: "src/ai/tests/test_contract_regression_pins.py#test_bag_feature_key_contract_order_and_validation", status: pass}
      - {kind: unit, ref: "src/ai/tests/test_inference.py#test_multi_encoder_contract_refused_before_extraction", status: pass}
    human_judgment: false
tech-stack:
  added: []
  patterns: ["extraction-grouped candidate resolution", "one-part wrapper over a list-based check keeps legacy strings"]
key-files:
  created: [src/ai/tests/test_multipart_bags.py]
  modified:
    - src/ai/wsi_ai/training/bag_dataset.py
    - src/ai/wsi_ai/inference/results.py
    - src/ai/wsi_ai/models/checkpoint.py
    - src/ai/wsi_ai/inference/pipeline.py
    - src/ai/tests/test_contract_regression_pins.py
    - src/ai/tests/test_inference.py
key-decisions:
  - "Multi-selector resolve_bags reports a slide missing with a note when no single (extraction_id, manifest_fingerprint) group covers every selector; plain missing when some selector has no candidate at all"
  - "Part-count mismatch in check_features_compatibility is returned as the single problem 'feature parts: model expects N part(s), got M'"
requirements-completed: [CTR-02, CTR-03, CTR-04]
duration: ~25 min
completed: 2026-10-10
status: complete
---

# Phase 5 Plan 02: Multi-part bags and feature compatibility Summary

**Bags can combine several encoder caches of one extraction (aligned rows, contract order, one shared subsample) with per-part and cross-part validation, a contract-order bag feature key, and an honest refusal of multi-encoder inference until Phase 9; single-encoder bags and ids are byte-identical to Phase 3.**

## Resume note

This plan was resumed in place. Already present at the base: pin commit `2038607` (`test(05-02)`, only `test_multipart_bags.py`: `test_single_selector_behaviour_unchanged`, `test_single_part_bag_byte_identical_to_phase3_subsample`, digests captured on the unmodified `bag_dataset.py`) and commit `2dbfb8c` ("add half phase 05", not plan-tagged) which added `FEATURE_ID_PATTERN`/`bag_feature_key` (results.py) and `CROSS_PART_IDENTITY_KEYS`/`cross_part_problems` (checkpoint.py). I reviewed both against the spec: they match (id returned for one id, `+`-join in order, ValueError on empty/duplicate/malformed; one message per differing key plus patch_count) and were kept unchanged.

Byte-identity digests (sha256 of tensor bytes, seed 3, max_instances 12): epoch 1 `697828ba...c949030`, epoch 2 `d2cd4d36...beefd`, full `fde65c05...bb07` - all still pass after the edit.

## Commits

- `2038607` test(05-02): pin tests (pre-existing)
- `2dbfb8c` helpers (pre-existing)
- `571adf1` feat: multi-part bags, shared-keep concat, bag key pin test (Task 1)
- `83c7f7c` feat: check_features_compatibility + one-part wrapper + edge-case tests (Task 2)
- `7bc7be8` feat: D-25 multi-encoder guard + test (Task 3)

## Tests

`test_multipart_bags.py` 10 tests; `src/ai` full suite 407 passed / 14 skipped (baseline 397 / 14); experiments 3 passed / 1 skipped.

## Deviations from Plan

**1. [Resume] Task 1 started from the pre-existing helpers** - described above; no change made to them.

**2. [Environment, not a code deviation] src/backend suite: 93 passed, 4 failed, 17 skipped** (baseline 97 passed). The 4 failures are path-resolution tests (`path_config` refusal, `processed_dir` resolving inside `.claude/worktrees/...` instead of the main checkout's `data/processed`). They depend on the worktree location, touch no file changed by this plan (backend untouched), and should pass on the main checkout after merge. Not verified there from this worktree.

**3. [Process]** Per-task `<verify>` ran with the worktree's `src/ai` as cwd (PYTHONPATH injection is refused by the sandbox); `wsi_ai.__file__` confirmed to resolve inside the worktree. The Task 1 tracer `<verify>` and the Task 3 full-suite run passed; the RED check for Task 3 failed first (EncoderUnavailableError reached, guard absent) before the guard was added.

Total deviations: 0 auto-fixes to code.

## Known Stubs

None.

## Threat Flags

None (threat register T-05-04 and T-05-05 mitigated and tested).

## Self-Check: PASSED

Created/modified files exist; commits 571adf1, 83c7f7c, 7bc7be8 are ancestors of HEAD; `predictor.py` untouched; `INFERENCE_PIPELINE_VERSION = "1.0.0"` intact; acceptance greps matched.
