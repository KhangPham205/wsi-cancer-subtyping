---
phase: 10-explainability-screening-output-ui
plan: 33
subsystem: backend
tags: [gap-closure, backend, tile-latency, concurrency, openslide, etag, success-criterion-2]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-30 tile-latency measurement and the user decision 'Record; fix via gap plan'"
provides:
  - "SlideManager.lease_reader: dedicated explainability OpenSlide handles, own lock, bounded LRU, retire-on-change"
  - "overview thumbnail and patch image reads off the tile lock, single read per cold key"
  - "snap_overview_size / OVERVIEW_SIZE_BUCKETS (256, 512, 1024, 2048)"
  - "attention/summary validates attention before the 304 (WR-BE-01)"
affects: [10-37 (re-measures the tile gate), 10-39 (ADR-43 amendment, requirement statuses)]

actuals:
  tokens: 26000
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Second pool lock (_reader_lock) so opening a reader handle never delays a tile _acquire"
    - "Cache re-check under the reader lock, fill before release (single read per cold key)"
    - "Retired handle: a version change detaches a still-leased handle; its last release closes it"

key-files:
  created:
    - src/backend/tests/test_explainability_tile_isolation.py
  modified:
    - src/backend/app/services/slide_manager.py
    - src/backend/app/services/explainability_service.py
    - src/backend/app/api/routes/explainability.py
    - src/backend/tests/test_slide_manager.py
    - src/backend/tests/test_explainability_api.py

key-decisions:
  - "D-15/D-16 lock detail ('under manager.lease + entry.lock') is superseded for overview thumbnails and patch images only, per the user's 10-30 decision 'Record; fix via gap plan'; routes, schemas, error codes, the max_size range (D-11) and ETag rules (D-12) are unchanged"
  - "max_size is read as an upper bound on the served long side; the size read and served is the largest bucket of (256, 512, 1024, 2048) not above the request; the hm1 ETag params carry the post-snap value (D-11/D-12 interpretation for 10-39's ADR-43 amendment)"
  - "No new setting: max_reader_slides is a SlideManager constructor default of 2 (D-17); main.py, deps.py, config.py untouched"

requirements-completed: [XAI-03, XAI-01, XAI-02]

duration: 25 min
completed: 2026-10-20
status: complete
---

# Phase 10 Plan 33: Explainability reads off the tile lock Summary

**Overview and patch reads run on a dedicated, bounded OpenSlide reader pool (own lock, no shared cache), so a blocked cold read no longer delays tiles; max_size snaps to four buckets and the summary 304 only follows attention validation.**

## Performance

- **Duration:** about 25 min
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 6 (1 created)

## Accomplishments

- `SlideManager.lease_reader` gives overview and patch reads their own handle and lock, opened with `shared_cache=False`, pooled under a separate `_reader_lock`, bounded by `max_reader_slides` (default 2) and closed by `close_all`. A handle leased across a file version change is retired and closed only by its last release; an idle stale handle is closed at once.
- `_thumbnail` and `patch_image` re-check their cache after taking the reader lock and fill it before releasing it: 8 concurrent cold requests make exactly one slide read.
- `snap_overview_size` maps 256..2048 onto four buckets; route range unchanged (255 and 2049 still 422); one bucket gives one body and one ETag.
- `attention/summary` calls `load_validated` before the If-None-Match compare (409 `heatmap_unavailable` instead of a stale 304).
- Backend suite: 336 tests, all passed (no failures, no skips; baseline 316, 20 new: 4 isolation, 5 reader pool, 11 in test_explainability_api). The suite runs with `-qq` so no summary line prints; 336 from the progress dots equals `--collect-only`.

## Task Commits

1. **Task 1 (tracer): cold overview read no longer blocks a tile** - `9532360` (feat)
2. **Task 2: patch images on the reader handle; single read per cold key; reader pool tests** - `9327044` (feat)
3. **Task 3: max_size buckets and summary validation before 304** - `bab0f96` (feat)

Tracer gate: the tracer `<verify>` (isolation, API and slide manager tests) passed at commit time and again inside the later full-suite run before any expansion work was merged.

## RED evidence

- `test_cold_overview_read_does_not_block_tiles`: on the pre-change code `AssertionError: the tile GET is still waiting while a cold read holds the slide` (tile thread still alive after 5 s).
- `test_cold_patch_read_does_not_block_tiles`: same assertion on the pre-change `patch_image` (checked again against the committed Task 1 tree).
- `test_concurrent_cold_overview_reads_once`: `assert 8 == 1` (counter) on the pre-change code.
- `test_concurrent_cold_patch_reads_once`: `assert 8 == 1` on the pre-change `patch_image`.
- Task 3 tests: the snap tests failed with `ImportError: cannot import name 'snap_overview_size'`; `test_overview_max_size_boundaries_http` failed on the byte comparison (max_size 1000 differed from 512). `test_summary_304_requires_valid_attention` was written together with the others; its pre-change failure was not run in isolation (the fix is the `load_validated` call, covered by the 409 assertion).
- The five reader-pool tests in `test_slide_manager.py` exercise Task 1's `lease_reader` and passed when written (as the plan expected); `test_reader_lease_survives_version_change` passed without a fix to `_acquire_reader`/`_release_reader`.

## max_size sender table

| Sender | max_size | Served as |
|--------|----------|-----------|
| OverviewThumbs `MAX_SIZE` (original and heatmap variants) | 512 | 512, a bucket |
| `overviewUrl` default (`options.maxSize ?? 1024`, api.test.ts only) | 1024 | 1024, a bucket |
| `heatmap_overhead.py` traffic, `range(2048, 255, -64)` (benchmark only) | 29 values | 2048 (1), 1024 (16), 512 (8), 256 (4) |

Greps confirmed: only `services/api.ts` and `features/screening/OverviewThumbs.tsx` call `overviewUrl(` outside tests; `const MAX_SIZE = 512;` and `options.maxSize ?? 1024` each appear once. No frontend request is snapped down.

## Decisions Made

See key-decisions. For 10-39's ADR-43 amendment: D-15/D-16 lock detail superseded for these two reads (user decision at 10-30); `max_size` is an upper bound on the served long side and the hm1 ETag params carry the post-snap value.

## Deviations from Plan

- **Docstring placement (minor):** the plan asked for a `get_overview` docstring about the bucket interpretation; it is a code comment in the route instead, because a route docstring becomes the OpenAPI description and the plan forbids touching the response schema surface. The interpretation is documented in `snap_overview_size`, `overview()` and the route module docstring.
- **Test hygiene (Rule 1):** the isolation helper releases and joins both threads in a `finally` block; without it a failing RED run left a blocked thread reading a slide that app shutdown had closed, which core-dumped the interpreter.

`experiments/benchmarks/heatmap_overhead.py`, `main.py`, `deps.py` and `config.py` were not edited (empty `git diff --name-only`).

## Issues Encountered

None beyond the RED-run core dump above (fixed in the test helper).

## Known Stubs

None.

## Threat Flags

None. New surface is internal (reader handle pool); no new endpoint, auth path or schema.

## Next Phase Readiness

10-37 can re-measure tile p95 under heatmap traffic. Requirement IDs XAI-01..03 are declared by sibling gap plans (`requirements.ready-ids` returned 0/3 ready), so they stay Pending until 10-39 sets them from evidence, as STATE.md records. Real-data tests ran in the main checkout and passed here; 10-39 re-runs them.

## Self-Check: PASSED

- Files exist: slide_manager.py, explainability_service.py, routes/explainability.py, test_explainability_tile_isolation.py, test_slide_manager.py, test_explainability_api.py.
- Commits present: 9532360, 9327044, bab0f96.
- Acceptance greps: `def lease_reader` 1; `lease_reader` in explainability_service at least 2; `shared_cache` at least 2; `snap_overview_size` and `svc.load_validated(fresh)` present in the route; `max_size: int = Query(1024, ge=256, le=2048)` unchanged.
