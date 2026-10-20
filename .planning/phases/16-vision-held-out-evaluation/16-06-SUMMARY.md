---
phase: 16-vision-held-out-evaluation
plan: 06
subsystem: inference
tags: [batch-predict, milpredictor, app-path-parity, multi-part-bags, exit-6, d-11, d-12]

requires:
  - phase: 05-evaluation-libraries
    provides: "training.bag_dataset.resolve_bags and FeatureSelector, models.checkpoint (read_contract, load_checkpoint, check_features_compatibility), inference.predictor.MILPredictor"
  - phase: 09-dual-path-fusion
    provides: "dual_path_abmil checkpoints (contract 1.1 encoders[], concat_channel_attention gate), run_slide_inference result.json class_logits"
provides:
  - "wsi_ai.inference.batch_predict (torch; workers and CLIs only): predict_member, resolve_member_bags, MemberPrediction, BagResolutionError, torch_threads"
  - "one function that scores any frozen, fold or seed member on any slide list through the exact app predictor class and chunk size, on full pinned bags, with typed exit-6 data errors"
affects: [16-07 preflight parity gate, 16-17 evaluate_test predictions stage, 16-12 paired comparison inputs, attention stage]

actuals:
  tokens: 5900
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "one MILPredictor per member built from load_checkpoint; predict(return_contributions=False, return_instance_stats=<channel attention only>)"
    - "bag resolution classifies each slide (missing vs misaligned) from manifests only before any weight is loaded; all slides are resolved before any is scored"
    - "device is an already-resolved cpu or cuda ResolvedDevice (or the string cpu); the module never opens gpu_session and never resolves auto"

key-files:
  created:
    - src/ai/wsi_ai/inference/batch_predict.py
  modified:
    - src/ai/tests/test_inference.py

key-decisions:
  - "extractions is a Mapping slide_id -> pinned extraction_id and every scored slide needs a pin; a slide without one is refused as misaligned_features (fail-closed, D-11)"
  - "Reason split: no usable cache for a part (absent, or unreadable) is missing_test_features; a part that is present but not of the pinned extraction, parts of different extractions or patch tables, or any check_features_compatibility problem is misaligned_features"
  - "A ResolvedDevice that was resolved from 'auto' is refused as well as the string 'auto', so an unleased CUDA initialisation cannot be handed in by accident"
  - "predict_member takes an additive allow_synthetic=False keyword (default refuses synthetic checkpoints) so the synthetic plumbing tests can load their fixtures; real held-out callers never pass it"
  - "return_attention=False returns attention and channel_gate_mean as None (the logits do not change)"

patterns-established:
  - "Pattern: BagResolutionError(reason_code, message, slide_ids) carries only slide_id values, never paths or identifiers"
  - "Pattern: parity test converts result.json class_logits (dict by class name) to a vector in class_names order before comparing"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "predict_member builds one MILPredictor (app class, chunk size 16384) from load_checkpoint and predicts with return_contributions=False; logits equal run_slide_inference's result.json class_logits within 1e-5 and attention equals attention.h5 within 1e-6 for a V0-shaped and a dual-path V4-shaped synthetic checkpoint"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestBatchPredict::test_batch_predict_matches_run_slide_inference[v0]"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestBatchPredict::test_batch_predict_matches_run_slide_inference[v4]"
        status: pass
    human_judgment: false
  - id: D2
    description: "MemberPrediction carries channel_gate_mean [N, 2] only for concat_channel_attention (None for V0 and for concat)"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestBatchPredict::test_batch_predict_dual_path_gate_only_for_channel_attention"
        status: pass
    human_judgment: false
  - id: D3
    description: "resolve_member_bags raises BagResolutionError missing_test_features (absent or unreadable part) and misaligned_features (not the pin, sibling extraction, sibling patch table, unpinned slide, compatibility problem); the broken slide is named, no slide is skipped and no weight is loaded"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestBatchPredict::test_batch_predict_missing_or_misaligned_part_reason_codes"
        status: pass
    human_judgment: false
  - id: D4
    description: "The full bag is used: a 3000-row bag yields attention of length 3000 and patch_count 3000, independent of the chunk size"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestBatchPredict::test_batch_predict_full_bag_no_subsampling"
        status: pass
    human_judgment: false
  - id: D5
    description: "No GPU session and no auto resolution: auto, cuda strings and an auto-resolved ResolvedDevice raise ValueError before any checkpoint is opened; torch_threads() returns torch.get_num_threads()"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestBatchPredict::test_batch_predict_refuses_auto_device"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference.py#TestBatchPredict::test_batch_predict_torch_threads"
        status: pass
    human_judgment: false
  - id: D6
    description: "Parity on a real registered checkpoint with real caches (the preflight D-13 gate) is NOT part of this plan; the tests here use synthetic fixtures only and say nothing about real performance"
    requirement: EVV-01
    verification: []
    human_judgment: true
    rationale: "The real parity check runs in the Phase 16 preflight on dev slides before the unlock; it needs the registered V4 model and real caches, which this plan must not and does not touch."

duration: 12min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 06: Batch checkpoint scoring Summary

**`predict_member` scores one checkpoint on a slide list through the app's own `MILPredictor` (same class, chunk size 16384, full pinned multi-part bags), with typed `missing_test_features` / `misaligned_features` errors and no GPU session.**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-20T17:11:33Z
- **Completed:** 2026-10-20T17:23:30Z
- **Tasks:** 2 (3 commits: tracer, TDD RED, TDD GREEN)
- **Files modified:** 2 (1 created, 1 extended)

## Accomplishments

- New torch module `src/ai/wsi_ai/inference/batch_predict.py` (never imported by the API): `MemberPrediction` (frozen), `BagResolutionError(reason_code, message, slide_ids)`, `resolve_member_bags`, `predict_member`, `torch_threads`.
- Parity with the app path: on the same synthetic checkpoint and caches, `predict_member` logits differ from `run_slide_inference`'s `result.json.class_logits` (dict converted to a vector in `class_names` order) by at most 1e-5 and the attention vectors match `attention.h5` within 1e-6, for a V0-shaped and a dual-path V4-shaped checkpoint. `trainer.evaluate_bags` is never used (grep 0).
- Typed data errors: a part with no usable cache gives `missing_test_features`; a part not of the pinned extraction, parts of different extractions or patch tables, an unpinned slide, or a `check_features_compatibility` problem gives `misaligned_features`. Every slide is resolved before any weight is loaded, so no slide is skipped and nothing is scored on a partial set.
- Device discipline: only the string `cpu` or an already-resolved `ResolvedDevice` is accepted; `auto`, bare `cuda` strings and an auto-resolved `ResolvedDevice` raise `ValueError` before the checkpoint is opened. The module contains no `gpu_session` call and no `resolve_device`.

## Task Commits

1. **Task 1: One member, one slide list, the app path, parity with run_slide_inference (tracer)** - `7904a87` (feat)
2. **Task 2 RED: failing tests for typed bag errors, device discipline, torch_threads** - `3cebaf1` (test)
3. **Task 2 GREEN: typed bag errors, device discipline, torch_threads** - `16db28a` (feat)

**Plan metadata:** the docs(16-06) commit that follows this file.

Tracer feedback gate: the tracer verify was re-run after the commit and passed (`pytest tests/test_inference.py -k batch_predict`, 1 passed), so the expansion task proceeded.

## Files Created/Modified

- `src/ai/wsi_ai/inference/batch_predict.py` - the torch module described above.
- `src/ai/tests/test_inference.py` - new `TestBatchPredict` class (9 test cases from the 5 plan tests: the parity and gate tests are parametrised, plus a `torch_threads` test) and the helper `_syn_member_checkpoint`; the synthetic caches for the error and full-bag tests reuse `test_multipart_bags` helpers (`write_cache`, `make_dataset`).

## Decisions Made

See `key-decisions` above. The two that later plans must know: every slide needs an extraction pin in `extractions` (a Mapping slide_id -> extraction_id built from `cv_split.json.extraction_ids`), and `device` must be `"cpu"` or a `ResolvedDevice` the caller obtained under `gpu_session`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Additive `allow_synthetic` keyword on `predict_member`**
- **Found during:** Task 1
- **Issue:** the plan's signature has no way to load a synthetic fixture checkpoint, and `load_checkpoint` refuses synthetic provenance by default, so the plan's own parity test could not run.
- **Fix:** `allow_synthetic: bool = False` passed straight to `load_checkpoint`; the default keeps the real path synthetic-refusing, and only the tests pass `True`.
- **Files modified:** `src/ai/wsi_ai/inference/batch_predict.py`
- **Verification:** all `TestBatchPredict` tests pass; real callers never pass it (later plans own that call site).
- **Committed in:** `7904a87`

**2. [Rule 2 - Missing critical] Pin required for every slide, duplicate and unknown slide ids refused**
- **Found during:** Task 2
- **Issue:** `resolve_bags` ignores the pin for a slide absent from `extraction_ids`, which would let an unpinned slide be scored from whatever extraction is newest, against T-16-10 and D-11 ("must equal the Phase 7 pin"). Duplicate slide ids would silently double-score a slide.
- **Fix:** an unpinned slide is `misaligned_features`; duplicate ids and ids not in the dataset raise `ValueError`.
- **Files modified:** `src/ai/wsi_ai/inference/batch_predict.py`, `src/ai/tests/test_inference.py`
- **Verification:** the `unpinned` scenario of `test_batch_predict_missing_or_misaligned_part_reason_codes`.
- **Committed in:** `16db28a`

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 missing critical).
**Impact on plan:** both are small and strictly tighten the plan's contract; no scope creep, no file outside `files_modified`.

## TDD Gate Compliance

Task 2 (`tdd="true"`): RED commit `3cebaf1` (`test(16-06)`) precedes GREEN commit `16db28a` (`feat(16-06)`). At RED, 3 tests failed (reason codes, auto device, `torch_threads`); the V0/V4 parity, channel-gate and full-bag tests already passed at RED because Task 1's tracer commit had built the generic multi-part and gate path they exercise. No REFACTOR commit (none needed).

## Issues Encountered

None.

## Verification

- `cd src/ai && pytest tests/test_inference.py -q`: 39 passed (30 pre-existing, 9 new), 0 failed, 0 skipped.
- Acceptance greps: `MILPredictor(` count 1, `evaluate_bags` count 0, `missing_test_features` count 2, `misaligned_features` count 2; `gpu_session` / `resolve_device` appear only in text, never as a call.
- Full `src/ai` suite, run alone (log `16-06-ai-suite` in the session scratchpad): 4619 selected (7 deselected), 218 failed or errored, 1 skipped (`test_filelock.py:133`), 4400 passed. Against 16-05's 4610 selected / 218 / 1 / 4391, that is exactly +9 passed and the same 218 count. All 218 sit in `test_knowledge_*` and `test_retrieval_linking.py` (Phase 11 knowledge tests; the log shows `No module named 'lxml'` / `'pypdf'`, the missing `[rag-build]` extra). Pre-existing, not touched.
- `ruff check` on `batch_predict.py` is clean; `test_inference.py` keeps its 3 pre-existing findings (I001 header block, 2 x C408 at lines 60 and 91), none new.
- The real held-out test is untouched: `data/eval_locks/` still does not exist; nothing here acquires a TestLock, scores a test slide or reads `data/`.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

Ready for the other wave-1 plans and the preflight parity gate (16-07 onwards): `predict_member` is the single scoring function for frozen, fold and seed members. Callers must pass the extraction pins and either `"cpu"` or a `ResolvedDevice` from a `gpu_session` holder, and map `BagResolutionError.reason_code` to exit 6.

## Self-Check: PASSED

- `src/ai/wsi_ai/inference/batch_predict.py` exists; commits `7904a87`, `3cebaf1`, `16db28a` found in the log; `git log --grep="(16-06)"` returns the 3 commits; all task acceptance criteria re-run and passing.
