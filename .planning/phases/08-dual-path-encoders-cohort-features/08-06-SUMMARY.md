---
phase: 08-dual-path-encoders-cohort-features
plan: 06
subsystem: feature-cache
tags: [feature-cache, raw-dataset, atomic-publish, job-dedup, torch-free, sqlite]

requires:
  - phase: 03-feature-extraction
    provides: FeatureCacheWriter/FeatureCacheIdentity, ManifestPatchDataset, JobStore
  - phase: 08-dual-path-encoders-cohort-features
    provides: 08-04 encoder specs (distinct encoder ids for multi-encoder caches)
provides:
  - "ManifestPatchDataset(..., *, raw=True): exact Phase 2 uint8 [3,H,W] pixels, no resize or normalisation"
  - "FeatureCacheWriter.finalize(runtime) / publish(); commit() == finalize + publish (finalize-all-then-publish for N writers)"
  - "feature_store.feature_job_key(feature_ids): composite dedup key, byte-identical for one id"
  - "JobStore.latest_containing(token, *, job_type): exact '+'-token lookup with bound parameters"
affects: [08-07, 08-08, 08-09, multi-encoder extraction, worker, analysis API]

actuals:
  tokens: 21000
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "two-phase cache publish: finalize every writer, then publish in order; a finalized-unpublished writer is aborted on exit"
    - "exact-token SQL match via instr('+' || key || '+', '+' || ? || '+') with bound parameters only"

key-files:
  created:
    - src/ai/tests/test_multi_encoder_extraction.py
  modified:
    - src/ai/wsi_ai/features/patch_dataset.py
    - src/ai/wsi_ai/features/feature_store.py
    - src/ai/wsi_ai/workers/job_store.py
    - src/ai/tests/test_worker.py

key-decisions:
  - "feature_job_key validates every element with FEATURE_ID_PATTERN and returns the id itself for a single unique id, so single-encoder dedup keys do not change"
  - "latest_containing refuses '+' and '%' tokens itself (ValueError) and relies on callers (08-09) to validate FEATURE_ID_PATTERN first"
  - "JobStore.submit dedups on dedup_key across job types, so the job_type filter test uses distinct composite keys for the other job type"

patterns-established:
  - "Multi-encoder publish is all-or-nothing per finalize step; a crash between publishes leaves complete independent caches plus .tmp-* that a rerun cache-hits"

requirements-completed: [ENC-02, ENC-03]

coverage:
  - id: D1
    description: "Raw uint8 dataset mode returns exactly the Phase 2 pixels; raw=False without preprocessing raises; positional callers unchanged"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_raw_dataset_returns_phase2_uint8_pixels"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_dataset_requires_preprocessing_unless_raw"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_positional_callers_are_unchanged"
        status: pass
    human_judgment: false
  - id: D2
    description: "Raw DataLoader with 2 workers preserves manifest row order"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_raw_multiworker_loader_preserves_order"
        status: pass
    human_judgment: false
  - id: D3
    description: "Writer finalize/publish split: commit equals finalize+publish, two writers publish in order after both finalize, finalized-unpublished writer is aborted on exit, publish requires finalize"
    requirement: ENC-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_raw_dataset_feeds_two_writers_published_in_order"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_writer_commit_equals_finalize_then_publish"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_finalized_unpublished_writer_is_aborted_on_exit"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_feature_cache_and_extraction.py (19 existing cache tests, unedited)"
        status: pass
    human_judgment: false
  - id: D4
    description: "feature_job_key composite dedup key and JobStore.latest_containing exact-token lookup (no prefix matches, job_type filter, newest first, bound parameters, '+'/'%' refused)"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_extraction.py#test_feature_job_key"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_job_store_latest_containing_exact_token"
        status: pass
    human_judgment: false

duration: 40min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 06: Storage half of read-once multi-encoder extraction Summary

**Raw uint8 patch dataset mode, a finalize/publish split of the feature-cache writer for all-or-nothing multi-encoder publish, a composite `feat_a+feat_b` job key and an exact-token SQLite job lookup using bound-parameter `instr()`.**

## Performance

- **Duration:** about 40 min across two executor sessions (tracer, checkpoint, continuation)
- **Completed:** 2026-10-17
- **Tasks:** 2 (1 tracer, 1 TDD auto)
- **Files modified:** 5 (1 created, 4 modified)

## Accomplishments

- `ManifestPatchDataset(..., raw=True)` yields the exact Phase 2 uint8 `[3,H,W]` contiguous tensor; `raw=False` without a preprocessing config raises `ValueError`; existing positional callers are unchanged.
- `FeatureCacheWriter.commit` is now `finalize` followed by `publish`. N writers can finalize first and publish in order; a finalized but unpublished writer is aborted on exit (tmp dir removed, lock released). The 19 existing cache tests pass unedited.
- `feature_job_key` returns the id itself for one id (single-encoder keys unchanged) and the sorted unique `+`-joined ids otherwise; invalid or empty input raises `ValueError`.
- `JobStore.latest_containing` matches the exact `+`-delimited token only, filters by `job_type`, binds every value, returns the newest job and refuses tokens containing `+` or `%`.

## Task Commits

1. **Task 1 (tracer): Storage slice, raw uint8 loader, two writers, finalize all, publish in order** - `9a74964` (feat)
2. **Task 2: Loader order with workers, composite feature-job key and exact-token job lookup** - `9fb5ba8` (feat; TDD tests and implementation in one commit)

**Tracer feedback gate:** the first executor returned a `checkpoint:human-verify` after `9a74964`; the user replied "approved" (this also matches the standing Phase 8 decision that tracer gates are pre-approved when the automated verify passes). The tracer verify (`test_multi_encoder_extraction.py`, `test_feature_cache_and_extraction.py`, `test_encoder_and_dataset.py`) was green before and after expansion.

**Plan metadata:** recorded in the docs commit that carries this file.

## Files Created/Modified

- `src/ai/wsi_ai/features/patch_dataset.py` - keyword-only `raw` mode and the preprocessing guard
- `src/ai/wsi_ai/features/feature_store.py` - `finalize`/`publish` split, `feature_job_key`
- `src/ai/wsi_ai/workers/job_store.py` - `latest_containing`
- `src/ai/tests/test_multi_encoder_extraction.py` (new) - raw dataset, ordering, writer split, job-key tests (08-07 extends it)
- `src/ai/tests/test_worker.py` - `test_job_store_latest_containing_exact_token`

## Decisions Made

- `latest_containing` validates `+`/`%` itself; `FEATURE_ID_PATTERN` validation stays with the caller (08-09), as the plan states.
- `test_raw_multiworker_loader_preserves_order` was written during the tracer task; Task 2 did not duplicate it.

## Deviations from Plan

None - plan executed exactly as written. Two test-design adjustments inside the new test (not plan deviations): `JobStore.submit` dedups on `dedup_key` across job types and `complete` only transitions a running job, so the job_type filter case uses a composite key for the second job type and the "newest wins" case claims the oldest job before completing it.

## Issues Encountered

- Full `src/ai` suite: 1471 tests collected (baseline 1459 + 12 new). Complete runs showed one unrelated, non-reproducible failure each time, and each passes when run alone: `test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` (HTTP test double recorded `[429, 0]` instead of `[429, 206]`) and `test_encoder_and_dataset.py::TestRealResNetEncoder::test_cuda_fp16_matches_fp32` (real-GPU test). One earlier complete run with `-x` finished clean. Neither file nor code path was touched by this plan; logged in `deferred-items.md` (out of scope).
- Ruff reports pre-existing findings in the touched files (bare `except Exception: pass` in cleanup code, `PYI034`, test-style notes); only the two findings introduced by this plan (import ordering of `Sequence`) were fixed. No new findings from this plan remain in `feature_store.py` or `job_store.py`.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 08-07 can build the multi-encoder extractor on `raw=True`, `finalize`/`publish` and the shared test module.
- 08-09 can key composite jobs with `feature_job_key` and look them up with `latest_containing` (after validating `FEATURE_ID_PATTERN`).
- Torch-free check: importing `wsi_ai.features.feature_store` and `wsi_ai.workers.job_store` does not import torch (verified).

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*

## Self-Check: PASSED

- Files found: patch_dataset.py, feature_store.py, job_store.py, test_multi_encoder_extraction.py, test_worker.py.
- Commits found: `9a74964`, `9fb5ba8`.
- Acceptance greps: `def feature_job_key` = 1, `def latest_containing` = 1, `instr('+' || dedup_key || '+'` = 1; torch-free import check exits 0.
