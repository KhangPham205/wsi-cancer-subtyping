---
phase: 10-explainability-screening-output-ui
plan: 14
subsystem: api
tags: [freshness, stale-inference, errors, lru-cache, settings, synthetic-hiding]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-09 write_synthetic_inference fixture (seeded manifest, model dir, result.json, attention.h5)"
provides:
  - "AnalysisService.require_fresh_inference(inference_id) -> FreshInference (D-08, seven ordered steps)"
  - "Five Phase 10 error classes: stale_inference, heatmap_unavailable, invalid_heatmap_params, model_card_not_found, model_card_invalid"
  - "Settings.explain_cache_bytes (WSI_EXPLAIN_CACHE_BYTES, default 64 MiB)"
  - "ByteLRU, ObjectLRU, ExplainCaches thread-safe render caches"
affects: [10-17, 10-20, 10-21, 10-23, phase-14]

actuals:
  tokens: 28000
  tasks: 2
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Single freshness decision shared by every explain/screening route"
    - "Lock-guarded LRU caches with oversize refusal; render bytes immutable"

key-files:
  created:
    - src/backend/app/services/render_cache.py
    - src/backend/tests/test_fresh_inference.py
  modified:
    - src/backend/app/errors.py
    - src/backend/app/core/config.py
    - src/backend/app/services/analysis_service.py

key-decisions:
  - "Synthetic-provenance hiding (404 model_unavailable) runs before the staleness check so a hidden result never answers 409"
  - "ByteLRU.put returns bool (False when the value exceeds the budget) so callers can tell a refused store from a cached one"
  - "inference_id -> slide_id memo is re-validated on every hit by re-reading result.json; a vanished result falls back to the directory scan"

patterns-established:
  - "Freshness: str(registry.file_version(path)) compared with result['slide_version']; no pipeline-version check here"
  - "Error details carry ids and reasons only, never filesystem paths"

requirements-completed: [XAI-01]

coverage:
  - id: D1
    description: "require_fresh_inference runs the D-08 steps in order and returns FreshInference(slide_id, record, result, inference_dir, manifest_dir)"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_require_fresh_inference_returns_paths"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_require_fresh_unknown_and_invalid_ids"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_require_fresh_extraction_id_revalidated"
        status: pass
    human_judgment: false
  - id: D2
    description: "A replaced slide file turns a stored inference into 409 stale_inference"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_require_fresh_stale_after_utime_409"
        status: pass
    human_judgment: false
  - id: D3
    description: "A hidden synthetic result on a touched slide answers 404 model_unavailable, never 409"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_require_fresh_hidden_synthetic_404_before_stale"
        status: pass
    human_judgment: false
  - id: D4
    description: "Five new error classes with the D-09 codes and statuses, and the explain_cache_bytes setting"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_new_error_codes"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_explain_cache_bytes_setting"
        status: pass
    human_judgment: false
  - id: D5
    description: "Thread-safe bounded render caches (ByteLRU, ObjectLRU, ExplainCaches)"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_fresh_inference.py#test_byte_lru_thread_safe_and_bounded"
        status: pass
    human_judgment: false

duration: 14min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 14: Fresh-inference check, error classes and render caches Summary

**`AnalysisService.require_fresh_inference` enforcing the D-08 order (id, lookup, synthetic hiding, resolve, slide-version 409, extraction-id re-validation), five Phase 10 error classes, the `explain_cache_bytes` setting and lock-guarded ByteLRU/ObjectLRU render caches**

## Performance

- **Duration:** about 14 min
- **Completed:** 2026-10-19T12:07Z
- **Tasks:** 2 (1 tracer, 1 TDD auto)
- **Files modified:** 5 (2 created, 3 modified)

## Accomplishments

- One freshness decision for every explainability and screening route: `require_fresh_inference` returns a frozen `FreshInference` or raises `InferenceNotFoundError` / `ModelUnavailableError` / `SlideNotFoundError` / `StaleInferenceError`. Phase 14 D-28 calls `require_fresh_inference` and applies R-47 (pipeline-version check) after it; no pipeline-version check lives here.
- Synthetic-hiding rule (ADR-22): a synthetic-fixture result with `allow_synthetic_models` false answers 404 `model_unavailable` before any staleness 409, so a hidden result's existence is not revealed (test with a touched slide).
- Path-traversal guards: `INFERENCE_ID_PATTERN.fullmatch` before any disk access, and `EXTRACTION_ID_PATTERN.fullmatch` re-validated on the value read from `result.json` before `manifest_dir` is built.
- `render_cache.py`: `ByteLRU` (byte budget, `sizeof` callable, oversize refused, `put` returns bool), `ObjectLRU` (entry count), frozen `ExplainCaches.from_settings` (rendered 3/4 budget, thumbnails 1/4 with `nbytes`, attention and manifests 8 entries). Every get/put holds a `threading.Lock`; test hammers `ByteLRU(10_000)` with 8 threads x 500 operations.
- `Settings.explain_cache_bytes: int = 67_108_864` is the only new setting (D-17).

## Tracer gate

The tracer gate ran in its autonomous form per the user decision of 2026-10-19: after committing Task 1 (`b8e3b9a`) its `<verify>` (`pytest tests/test_fresh_inference.py`) was re-run end to end, passed, and execution continued to Task 2 (`Tracer verified end-to-end - expanding`). No `checkpoint:human-verify` was returned.

## Task Commits

1. **Task 1 (tracer): seeded synthetic inference resolves to FreshInference and turns stale after the slide file changes** - `b8e3b9a` (feat)
2. **Task 2 (TDD): order and id guards, cache-size setting, render caches**
   - RED: `4bf64b3` (test) - failing tests committed; cache and setting tests failed on missing module / attribute
   - GREEN: `73c37ef` (feat)

**Plan metadata:** the docs(10-14) commit that follows this file.

## Files Created/Modified

- `src/backend/app/services/render_cache.py` - ByteLRU, ObjectLRU, ExplainCaches (new)
- `src/backend/tests/test_fresh_inference.py` - 9 tests (freshness order, id guards, error codes, setting, caches) (new)
- `src/backend/app/services/analysis_service.py` - `FreshInference`, `require_fresh_inference`, `_locate_inference`, `_load_result`, inference-to-slide memo (additive edits)
- `src/backend/app/errors.py` - StaleInferenceError, HeatmapUnavailableError, InvalidHeatmapParamsError, ModelCardNotFoundError, InvalidModelCardError
- `src/backend/app/core/config.py` - `explain_cache_bytes`

## Decisions Made

- Hiding (step 4) is evaluated before `registry.resolve` and the version compare, so even a missing or replaced slide cannot disclose a hidden synthetic result.
- `ByteLRU.put` returns `bool` rather than `None` so the services in 10-17/10-20 can distinguish a refused oversize render.
- The slide memo is a plain dict of ids (no paths); each hit re-reads `result.json`, so it can never serve a deleted result.

## Deviations from Plan

### Auto-fixed Issues

None needed. Two small additions beyond the plan text, both within scope:

**1. [Rule 2 - Missing critical] Extra test `test_require_fresh_cached_slide_falls_back_when_result_disappears`**
- **Found during:** Task 2 (the plan requires the cached slide to be re-validated but lists no test for it)
- **Fix:** added one test; the file therefore has 9 tests rather than the 8 the acceptance criterion names
- **Files modified:** `src/backend/tests/test_fresh_inference.py`
- **Committed in:** `4bf64b3`

**2. [Rule 2 - Missing critical] Extra `_SLIDE_DIR_PATTERN` guard in `_load_result`**
- **Found during:** Task 1 (a job record's `slide_id` is used to build a path)
- **Fix:** the candidate slide id must match `slide_<16 hex>` before any disk access, so a tampered job row cannot traverse
- **Files modified:** `src/backend/app/services/analysis_service.py`
- **Committed in:** `b8e3b9a`

---

**Total deviations:** 2 auto-added (both Rule 2, defensive)
**Impact on plan:** no scope creep; no change to the specified interfaces.

## Issues Encountered

None. Full backend suite green after Task 2 (`cd src/backend && .venv/bin/python -m pytest -q`).

## User Setup Required

**One manual step (agents are blocked from editing `.env.example` by a deny rule).** Add this exact line to `.env.example`:

```
WSI_EXPLAIN_CACHE_BYTES=67108864
```

Default is 64 MiB (D-17); the app works without the line, it only documents the setting.

## Known Stubs

None.

## Threat Flags

None. The mitigations T-10-14-01 through T-10-14-05 are implemented and tested (id regexes, extraction-id re-validation, provenance-before-staleness, file-version 409, byte budget with oversize refusal and locks, id-only error details).

## Next Phase Readiness

- 10-17, 10-20, 10-21 and 10-23 can call `app.state.analysis_service.require_fresh_inference` and build `ExplainCaches.from_settings(settings)`; D-12 cache keys are theirs to build after validation.
- Phase 14 D-28 reuses `require_fresh_inference` and applies R-47 (pipeline-version check) after it.

## Self-Check: PASSED

- Created files exist: `render_cache.py`, `test_fresh_inference.py`.
- Commits found: `b8e3b9a`, `4bf64b3`, `73c37ef`.
- Acceptance greps: `def require_fresh_inference` 1, `class StaleInferenceError` 1, `explain_cache_bytes: int = 67_108_864` 1, `threading.Lock` 3.
- `pytest tests/test_fresh_inference.py` 9 passed; full backend suite passed.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
