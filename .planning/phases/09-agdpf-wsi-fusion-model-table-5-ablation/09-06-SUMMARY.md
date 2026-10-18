---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 06
subsystem: inference
tags: [inference, attention-h5-1.1, class-contribution, verify-cli, torch-free-reader]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-01: ABMIL.forward(return_contributions, return_instance_stats), ABMILOutput.class_contribution/instance_stats, supports_class_contribution"
provides:
  - "results.py: ATTENTION_SCHEMA_VERSION 1.1, ATTN_ATTENTION/ATTN_CLASS_CONTRIBUTION/ATTN_LOGITS/ATTN_CHANNEL_GATE_MEAN, the single torch-free reader load_attention_arrays, verify_inference_artifacts"
  - "predictor.py: Prediction.class_contribution/instance_stats/contribution_residual_max, predict(return_contributions, return_instance_stats), MILPredictor.validate_parts (validate_features kept as the one-part wrapper)"
  - "pipeline.py: single-encoder runs write attention.h5 1.1 (class_contribution [N,C], logits [C], schema/pipeline/class_names attrs) and the D-21 result keys; inference id built from bag_feature_key([feature_id]) (unchanged for one part)"
  - "experiments/verify_inference.py: one JSON verification report per stored inference, exit 0/1/2"
affects: [09-02, 09-07, 09-08, 09-09, 09-26, phase-10-visualization, phase-14-persistence]

actuals:
  tokens: 12700
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "One attention.h5 reader: load_attention_arrays; Phase 10 wraps it, nothing else opens the file"
    - "Verifier never raises for a bad artifact: every defect is a problems[] entry and ok is the conjunction"
    - "CLI: id pattern fullmatch before any path join; slide dir found by scanning names the CLI listed itself"

key-files:
  created:
    - experiments/verify_inference.py
    - experiments/tests/test_verify_inference.py
    - src/ai/tests/test_inference_results_v11.py
  modified:
    - src/ai/wsi_ai/inference/results.py
    - src/ai/wsi_ai/inference/predictor.py
    - src/ai/wsi_ai/inference/pipeline.py
    - src/ai/tests/test_inference.py

key-decisions:
  - "INFERENCE_PIPELINE_VERSION stays 1.0.0 (single bump is 09-02); artifacts written in between carry pipeline_version 1.0.0 and schema_version 1.1, the conservative direction for Phase 14 (R-47)"
  - "The verifier cross-checks result.json both ways: has_class_contribution in result.json must agree with the dataset's presence, and stored logits must equal result class_logits within 1e-5; contribution residual tolerance 1e-3 (D-12 real tolerance), attention sum tolerance 1e-4"
  - "class_contribution carries a note attr ('Association with the model output, not localisation; not a clinical explanation.') in addition to the definition and logit_space attrs, so the prohibition wording lives in the file itself"
  - "verify_inference.py reports exit 2 for an invalid id / unsafe slide id / relative WSI_PROCESSED_DIR, exit 1 for failed checks, not_found and ambiguous"

patterns-established:
  - "Hand-written 1.1 fixture builder (write_artifacts in test_inference_results_v11.py) shared with the experiments suite, as gdc_fixtures is"

requirements-completed: [FUS-02]

coverage:
  - id: D1
    description: "A single-encoder (V0) prediction writes attention.h5 schema 1.1 with exact class_contribution (column sums equal the logits, residual <= 1e-5) and the D-21 result keys; verify_inference_artifacts confirms it"
    requirement: FUS-02
    verification:
      - kind: integration
        ref: "src/ai/tests/test_inference.py#TestPipeline::test_v0_abmil_result_has_class_contribution"
        status: pass
    human_judgment: false
  - id: D2
    description: "Single-encoder results stay backward compatible (encoder_ids, feature_cache_ids, bag_feature_key == feature_cache_id, inference id unchanged) and calibration keeps the R-30 contract (softmax(class_logits/T), raw class_probabilities, no calibrated key)"
    requirement: FUS-02
    verification:
      - kind: integration
        ref: "src/ai/tests/test_inference.py#TestPipeline::test_single_encoder_result_backward_compatible"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_inference.py#TestCalibratedConfidence::test_calibrated_probabilities_use_checkpoint_temperature"
        status: pass
    human_judgment: false
  - id: D3
    description: "The attention reader and verifier are torch-free and strict: bad residual, schema, row count, attention sum, logits mismatch, missing files and invalid ids are detected"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference_results_v11.py#test_attention_reader_torch_free"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference_results_v11.py#test_verify_inference_artifacts_detects_bad_residual"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference_results_v11.py#test_verify_inference_artifacts_ok_and_missing"
        status: pass
    human_judgment: false
  - id: D4
    description: "experiments/verify_inference.py verifies a stored inference: exit 0 ok, 1 failed/not found/ambiguous, 2 invalid id; processed dir defaults from wsi_ai.runtime.paths"
    requirement: FUS-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_verify_inference.py (9 tests)"
        status: pass
    human_judgment: false

duration: 24min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 06: Inference 1.1 artifacts and verifier Summary

**Single-encoder inference now writes attention.h5 schema 1.1 with exact per-patch class contributions (column sums equal the logits, residual <= 1e-5) plus stored logits and the D-21 result keys, read back by one torch-free reader and verified by `experiments/verify_inference.py`.**

## Performance

- **Duration:** 24 min (most of it the three full suites)
- **Started:** 2026-10-18T05:07:00Z
- **Completed:** 2026-10-18T05:31:00Z
- **Tasks:** 3
- **Files modified:** 7 (3 created, 4 modified)

## Accomplishments

- `results.py` gained the 1.1 constants, `load_attention_arrays` (the single reader; invalid inference id, unsafe slide id or missing/unreadable file give None) and `verify_inference_artifacts` returning the nine-key report; `INFERENCE_PIPELINE_VERSION` is untouched.
- `Prediction` carries `class_contribution`, `instance_stats` and `contribution_residual_max()` (float64); `predict(..., return_contributions=True, return_instance_stats=True)` passes the flags only to models with `supports_class_contribution`; `validate_parts` is the new check, `validate_features` its one-part wrapper.
- `run_slide_inference` writes the 1.1 datasets and attrs and the new result keys for one part; the inference id for one part is identical to the pre-existing one (CTR-03). The pipeline still refuses multi-encoder contracts (that guard goes in 09-02).
- `experiments/verify_inference.py` prints one JSON object (absolute paths, report, `model_confidence`) and exits 0/1/2.

## Task Commits

1. **Task 1 (tracer): a synthetic V0 prediction writes 1.1 artifacts and the verifier reads them back ok** - `518aa42` (feat)
2. **Task 2: backward compatibility, calibration semantics and torch-free reader/verifier tests** - `7b41916` (test)
3. **Task 3: experiments/verify_inference.py** - `0e1b99a` (feat)

**Plan metadata:** recorded in the docs commit that follows this file.

**Tracer gate auto-approved (user policy: auto-approve if green).** After committing `518aa42` the tracer verify (`tests/test_inference.py tests/test_worker.py`, 39 passed, tracer test not skipped) was re-run and was green, so expansion tasks started.

## Files Created/Modified

- `src/ai/wsi_ai/inference/results.py` - 1.1 constants, `load_attention_arrays`, `verify_inference_artifacts`
- `src/ai/wsi_ai/inference/predictor.py` - contributions on `Prediction`, new `predict` flags, `validate_parts`
- `src/ai/wsi_ai/inference/pipeline.py` - 1.1 result keys, `class_contribution`/`logits` datasets, schema attrs, composite-key inference id
- `src/ai/tests/test_inference.py` - tracer, backward-compat and calibration tests
- `src/ai/tests/test_inference_results_v11.py` - torch-free reader and verifier tests, shared `write_artifacts` fixture
- `experiments/verify_inference.py` - artifact verification CLI
- `experiments/tests/test_verify_inference.py` - nine subprocess tests

## Decisions Made

See `key-decisions` above. The three most relevant for later plans: the version constant is still `1.0.0` (09-02 bumps it and updates the pinned literals); `load_attention_arrays` is the only attention reader, so Phase 10's `load_attention` must wrap it; the report's `pipeline_version` prefers the file attr over result.json.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Extra consistency checks and a `note` attr beyond the listed problems**
- **Found during:** Task 1 (verifier) and Task 1 (writer)
- **Issue:** The plan lists the problem conditions but a file whose `has_class_contribution` disagrees with result.json, or one lacking `logits`/`attention`, would otherwise pass; and the prohibition on explanation wording needs to be in the contribution dataset itself.
- **Fix:** `verify_inference_artifacts` also reports a `has_class_contribution` disagreement, a missing `logits`/`attention` dataset, and class-count/row-count shape mismatches; `class_contribution` gets a `note` attr stating "association, not localisation; not a clinical explanation".
- **Files modified:** `src/ai/wsi_ai/inference/results.py`, `src/ai/wsi_ai/inference/pipeline.py`
- **Verification:** `test_verify_inference_artifacts_without_contribution_is_consistent_only_when_result_agrees`, `test_verify_inference_artifacts_flags_*`
- **Committed in:** `518aa42`

**2. [Rule 2 - Missing critical] Unsafe slide id guard in the reader**
- **Found during:** Task 1 (T-09-11)
- **Issue:** `load_attention_arrays` joins a slide id into a path; only the inference id was pattern-guarded.
- **Fix:** the reader rejects a slide id that is empty, `.`/`..` or not a single directory name.
- **Files modified:** `src/ai/wsi_ai/inference/results.py`
- **Verification:** `test_verify_inference_artifacts_ok_and_missing` (bad slide ids)
- **Committed in:** `518aa42`

---

**Total deviations:** 2 auto-fixed (2 missing critical)
**Impact on plan:** Both strengthen the T-09-11/T-09-12/T-09-14 mitigations; no scope creep.

## TDD Notes (Task 2, Task 3)

The tracer (Task 1) already delivered the implementation Task 2's behaviours exercise, and Task 3's CLI was written before its tests, so a literal RED run was not available for those tasks; no test passed "unexpectedly" against missing behaviour. As a substitute the residual test was mutation-checked: raising `_CONTRIBUTION_RESIDUAL_TOLERANCE` to 1.0 made `test_verify_inference_artifacts_detects_bad_residual` fail, and the constant was restored (no diff). The fixture helper `write_artifacts` was extended once during Task 3 with `predicted_class`/`class_probabilities` so the CLI's `model_confidence` field is populated (real results always carry them).

## Issues Encountered

- A stray `git stash -q` was typed at the end of a ruff check command in Task 1 and stashed the working tree (including the session lock file `.planning/milestone.lock`). It was popped immediately (`git stash pop`), the stash list is empty, and all tracked changes and the lock file's modified state were restored byte-for-byte; nothing was committed from the stash and no file was lost.
- Pre-existing ruff findings in the touched files (I001 import wrapping, C408, RUF009, TRY004) are not from this plan and were left alone.

## Verification Results

- Plan verify: `tests/test_inference.py tests/test_inference_results_v11.py tests/test_worker.py` and `tests/test_verify_inference.py` green.
- Full suites (GPU lease free, `{"held": false}`): src/ai **1690 passed, 1 skipped** (baseline 1677 + 13 new; skip is `tests/test_filelock.py:133`), experiments **515 passed** (506 + 9), backend **196 passed**.
- Real files under `data/` and `experiments/runs` unchanged by size; only the known CMU-1 `patch_manifest.json`/`patches.h5` mtime refresh from the backend persistent-extraction test (pre-existing, sizes identical).
- Acceptance greps: `INFERENCE_PIPELINE_VERSION = "1.0.0"` count 1; `def load_attention_arrays` 1; `def verify_inference_artifacts` 1; `def validate_parts` 1; `"calibrated":` in pipeline.py 0; `def test_attention_reader_torch_free` 1; `verify_inference_artifacts` in `experiments/verify_inference.py` 3.

## Known Stubs

None.

## Threat Flags

None beyond the plan's register: the CLI reads local files only and its stdout carries slide/inference ids and absolute local paths (T-09-15, accepted). T-09-11 (id pattern before any path join, scan by listed names), T-09-12 (residual and logits recomputed), T-09-13 (`test_attention_reader_torch_free`) and T-09-14 (dataset attrs) are mitigated and tested.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-02 can bump `INFERENCE_PIPELINE_VERSION` once, update the pins (`test_contract_regression_pins.py`, `test_inference.py` version literal and the new `test_inference_results_v11.py::test_pipeline_version_constant_unchanged_in_this_plan`, which must be replaced by the final 1.1.0 test), remove the multi-encoder guard and generalise `run_slide_inference` to several parts using `validate_parts`.
- 09-26 can run `experiments/verify_inference.py` on real stored inferences.
- Phase 10's attention reader must wrap `load_attention_arrays`.

## Self-Check: PASSED

- Files exist: `results.py`, `verify_inference.py`, `test_inference_results_v11.py`, `test_verify_inference.py`.
- Commits found: `518aa42`, `7b41916`, `0e1b99a`.
- Acceptance criteria re-run after the full suites: all pass.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
