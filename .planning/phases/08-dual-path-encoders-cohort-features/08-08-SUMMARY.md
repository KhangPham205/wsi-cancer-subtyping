---
phase: 08-dual-path-encoders-cohort-features
plan: 08
subsystem: workers
tags: [worker, encoder-ids, gpu-order, import-guard, sc2-scaffold, multi-encoder]

requires:
  - phase: 08-06
    provides: feature_job_key, raw dataset mode, finalize/publish writer split
  - phase: 08-07
    provides: extract_features_multi, MULTI_ENCODER_MIN_FREE_BYTES (F-01), effective_precision
  - phase: 08-11
    provides: runtime/memory.py, cohort_batch (modules covered by the import guard)
  - phase: 08-12
    provides: multi_encoder_benchmark (module covered by the import guard)
provides:
  - "feature_extraction worker job reads encoder_ids (fallback [encoder_id]) and extracts every missing encoder in one extract_features_multi pass"
  - "result keys: legacy part-0 keys plus feature_ids, encoder_ids, cache_hits, embedding_dims in spec order"
  - "stale-weights refusal (EncoderUnavailableError 'Installed encoder weights changed after the job was submitted.') only when the spec carries feature_ids"
  - "refusal of silent CPU fallback for timm encoders (DeviceUnavailableError unless device=cpu is explicit)"
  - "test_features_import_guard.py: 9-module torch-free import guard with a negative control"
  - "test_real_worker_multi_encoder_extraction_end_to_end (SC2), which already runs with real weights and CUDA"
affects: [08-02 SC2 real run, 08-09 backend composite job, 08-13 cohort CLI]

actuals:
  tokens: 5800
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Worker resolves specs, availability, torch-free FeatureCacheIdentity and cache hits for all encoder ids before importing/loading anything heavy; loads only the missing encoders"
    - "Single GPU order: gpu_session in main() (lease, unload, headroom) wraps run_job; the job function never calls check_cuda_headroom"
    - "Subprocess import guard: meta-path hook makes heavy packages unimportable, then sys.modules is asserted clean"

key-files:
  created:
    - src/ai/tests/test_features_import_guard.py
  modified:
    - src/ai/wsi_ai/workers/analysis_worker.py
    - src/ai/tests/test_worker.py

key-decisions:
  - "An all-hit job short-circuits inside the job function (progress 'cache_hit', no resolve_device, no load_encoder) and returns the cached entries in spec order"
  - "An empty patch manifest is rejected (EmptyManifestError) before any encoder is loaded"
  - "The timm CPU-fallback refusal only applies to missing timm encoders with device auto; an already cached timm encoder, a non-timm encoder and an explicit cpu are never refused"
  - "The import guard blocks the heavy packages with an import hook instead of relying on their absence from the venv, so it also holds where torch is installed"

patterns-established:
  - "Unavailable encoder reasons name the encoder id (same wording rule as AnalysisService._encoder)"

requirements-completed: [ENC-03, ENC-02, ENC-04]

coverage:
  - id: D1
    description: "Worker job extracts several encoders for one extraction in one pass, loading only missing encoders, and returns the legacy part-0 keys plus the four ordered list keys; a legacy encoder_id spec is unchanged"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_worker_multi_encoder_job_result_shape"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_worker_legacy_encoder_id_spec_unchanged"
        status: pass
    human_judgment: false
  - id: D2
    description: "Worker refuses stale weights (feature_ids mismatch) and silent CPU fallback for timm encoders, short-circuits all-hit jobs and releases encoders on failure"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_worker_rejects_weights_changed_after_submit"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_worker_all_hit_loads_nothing"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_worker_refuses_timm_encoder_on_cpu_fallback"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_worker_releases_encoders_on_failure"
        status: pass
    human_judgment: false
  - id: D3
    description: "The worker relies on the single Phase 5 gpu_session order: no check_cuda_headroom in the job function, MULTI_ENCODER_MIN_FREE_BYTES equals DEFAULT_MIN_FREE_BYTES, classify_error maps UnsupportedPreprocessingError and an unaccepted licence to encoder_unavailable without a new code"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_worker_relies_on_gpu_session_headroom"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_classify_unsupported_preprocessing_as_encoder_unavailable"
        status: pass
    human_judgment: false
  - id: D4
    description: "Nine Phase 8 torch-free modules import with torch, torchvision, timm, safetensors and huggingface_hub unimportable"
    requirement: ENC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_features_import_guard.py#test_torch_free_modules_import_without_torch_or_timm"
        status: pass
    human_judgment: false
  - id: D5
    description: "SC2 real test: three encoders for CMU-1 in one worker job (rows_loaded 4524, written_encoder_ids all three, resnet feature_id feat_4f087f39734f8c14, shared extraction_id)"
    requirement: ENC-03
    verification:
      - kind: integration
        ref: "src/ai/tests/test_worker.py#test_real_worker_multi_encoder_extraction_end_to_end"
        status: pass
    human_judgment: false

duration: 35min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 08: Multi-encoder worker job and torch-free import guard Summary

**The feature_extraction worker now extracts every missing encoder of an extraction in one shared-read pass (encoder_ids with aligned feature_ids, stale-weights and silent-CPU-fallback refusals, no second GPU arbitration step), and a 9-module subprocess guard keeps the Phase 8 torch-free modules free of torch/timm.**

## Performance

- **Duration:** about 35 min
- **Started:** 2026-10-17T07:40:00Z (approximate)
- **Completed:** 2026-10-17T08:15:00Z
- **Tasks:** 3 (1 tracer, 1 TDD, 1 auto)
- **Files modified:** 3 (1 created)

## Accomplishments

- `run_feature_extraction_job` reads `spec.get("encoder_ids") or [spec["encoder_id"]]`, resolves specs, availability, torch-free identities and cache hits for all ids first, loads only the missing encoders (one `loading_encoder` progress call), calls `extract_features_multi` once, and deletes the encoders and calls `release_cuda_memory()` in `finally`.
- Result keeps the legacy part-0 keys and adds `feature_ids`, `encoder_ids`, `cache_hits`, `embedding_dims` in spec order; a legacy `encoder_id`-only spec runs unchanged.
- Stale-weights check (only when the spec carries `feature_ids`) and the timm CPU-fallback refusal (device `auto`, no CUDA, missing timm encoder) were added test-first; `classify_error` and `main()`'s `gpu_session(` call are untouched (verified with `git diff 90329bc`: only `run_feature_extraction_job` changed).
- `test_features_import_guard.py` imports each of the 9 listed modules in a clean interpreter where an import hook makes `torch`, `torchvision`, `timm`, `safetensors` and `huggingface_hub` unimportable, then asserts `sys.modules` is clean; 9 parametrised cases pass with no skips, plus a negative control proving the hook blocks each heavy package.
- The SC2 test `test_real_worker_multi_encoder_extraction_end_to_end` was written here and, because 08-01 already accepted the ConvNeXtV2 licence and the GPU was free, it already runs (not skipped) and passes against the real weights: `cache_hits == [False, False, False]`, `rows_loaded == 4524`, all three ids in `written_encoder_ids`, resnet `feature_id == "feat_4f087f39734f8c14"`, shared extraction id. It writes into a tmp `processed_dir`.

## Task Commits

1. **Task 1 (tracer): Multi-encoder job end to end** - `22d1a69` (feat)
2. **Task 2 (TDD): stale-weights check, all-hit, CPU-fallback refusal, single GPU order, error mapping**
   - RED: `d7034b2` (test)
   - GREEN: `a6eb131` (feat)
3. **Task 3: import guard and SC2 real test** - `5f970c7` (test)

**Plan metadata:** recorded in the docs(08-08) commit following this file.

## Tracer feedback gate

User standing decision (Phase 8): the tracer's human-verify gate is pre-approved when the automated verify passes. After `22d1a69` the tracer `<verify>` (`pytest tests/test_worker.py tests/test_worker_gpu_arbitration.py -q`) was re-run end to end and passed (20 passed), so execution continued to Task 2 without a checkpoint.

## TDD Gate Compliance

RED (`d7034b2`) then GREEN (`a6eb131`) are present. At the RED run only `test_worker_rejects_weights_changed_after_submit` and `test_worker_refuses_timm_encoder_on_cpu_fallback` failed. The other four behaviour tests (`test_worker_all_hit_loads_nothing`, `test_worker_relies_on_gpu_session_headroom`, `test_classify_unsupported_preprocessing_as_encoder_unavailable`, `test_worker_releases_encoders_on_failure`) passed at RED because the tracer implementation already contains those behaviours (the all-hit short-circuit is needed to avoid calling `extract_features_multi` with no encoders; the release `finally` is part of D-23). This was investigated per the fail-fast rule: each asserts a real behaviour (zero `resolve_device`/`load_encoder` calls, no headroom call, error code mapping, release on failure) and none could pass vacuously. They are kept as regression guards.

## Files Created/Modified

- `src/ai/wsi_ai/workers/analysis_worker.py` - multi-encoder `run_feature_extraction_job`
- `src/ai/tests/test_worker.py` - synthetic multi-encoder harness, 8 new tests, SC2 real test
- `src/ai/tests/test_features_import_guard.py` - torch-free module import guard (new)

## Decisions Made

- All-hit jobs short-circuit in the job function with a `cache_hit` progress event and never resolve a device or load an encoder.
- An empty patch manifest is rejected before any encoder is loaded.
- The CPU-fallback refusal applies only to a missing timm encoder with device `auto`; cached timm encoders, non-timm encoders (documented auto fallback) and an explicit `cpu` are never refused.
- The import guard uses an import hook so it holds even where torch is installed, and a negative control keeps it honest.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical functionality] Early EmptyManifestError before loading encoders**
- **Found during:** Task 1
- **Issue:** The old path got `EmptyManifestError` from `extract_features` only after loading the encoder; with all ids resolved first, a zero-patch manifest would load encoders needlessly (and an all-"hit" check on 0 rows is meaningless).
- **Fix:** Raise `EmptyManifestError` right after the manifest checks (still mapped to `empty_patch_manifest` by `classify_error`).
- **Files modified:** src/ai/wsi_ai/workers/analysis_worker.py
- **Committed in:** 22d1a69

**2. [Rule 1 - Test bug] Headroom test counted the synthetic builder's own resolve_device calls**
- **Found during:** Task 2 (RED run)
- **Issue:** The recorder on `resolve_device` also saw the calls made by `make_tiny_encoder`, giving 3 instead of 1.
- **Fix:** The recorder counts only calls whose caller is `run_feature_extraction_job`.
- **Files modified:** src/ai/tests/test_worker.py
- **Committed in:** d7034b2

---

**Total deviations:** 2 auto-fixed (1 missing critical, 1 test bug)
**Impact on plan:** No scope change.

Notes outside the deviation rules:
- The plan said the SC2 test "skips today"; at execution time the weights are installed, the licence is accepted and the GPU is free, so it ran and passed. 08-02 can reuse that result but should still run it as its own gate.
- The import-guard negative control is one extra test beyond the 9 parametrised cases required.
- Pre-existing ruff findings in the touched files (S110/BLE001 in `main`, PLW1510 on the subprocess test, import-format findings on lines I did not write) were left alone; the import blocks I added were wrapped to the formatter's style.

## Issues Encountered

None. Full `src/ai` suite green with the 1 known skip (`test_filelock.py:133`, Linux /proc); `src/backend` suite green. Neither known intermittent flake appeared in this run.

## Authentication Gates

None.

## User Setup Required

None - no external service configuration required. (No new `WSI_*` setting was introduced, so nothing to add to `.env.example`.)

## Known Stubs

None.

## Threat Flags

None. T-08-31 (stale feature_ids), T-08-32 (silent CPU fallback), T-08-33 (double lease/headroom) and T-08-34 (torch creeping into API modules) are each mitigated and covered by a named test.

## Next Phase Readiness

- 08-09's composite job spec (`encoder_ids` + `feature_ids` of the missing parts) is consumed as designed.
- 08-02 can run the SC2 real test and the lease-order behaviour end to end.
- No blockers.

## Self-Check: PASSED

- FOUND: src/ai/tests/test_features_import_guard.py, src/ai/wsi_ai/workers/analysis_worker.py, src/ai/tests/test_worker.py
- FOUND commits: 22d1a69, d7034b2, a6eb131, 5f970c7
- `grep -c 'spec.get("encoder_ids")'` prints 1; `grep -c check_cuda_headroom` prints 0 in analysis_worker.py
- `pytest tests/test_features_import_guard.py -rs`: 10 passed, no skips; `pytest tests/test_worker.py tests/test_worker_gpu_arbitration.py`: all passed including the SC2 real test; full `src/ai` and `src/backend` suites green

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
