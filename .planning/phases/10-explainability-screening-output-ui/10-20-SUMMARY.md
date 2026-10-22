---
phase: 10-explainability-screening-output-ui
plan: 20
subsystem: api
tags: [fastapi, openslide, patch-thumbnail, overview, jpeg, slide-lock]

requires:
  - phase: 10-17
    provides: ExplainabilityService (load_validated, etag, caches, validate_layer), explainability router, seeded_client test helper
  - phase: 10-14
    provides: AnalysisService.require_fresh_inference, ExplainCaches (rendered and thumbnails LRUs)
  - phase: 10-04
    provides: wsi_ai.visualization.heatmap (render_rgba, compose_overview, HeatmapGrid)
provides:
  - GET /api/inference/{id}/patches/{patch_index}/image?size=128|256 (manifest-backed JPEG q85, survives a restart)
  - GET /api/inference/{id}/overview.jpg?variant=original|heatmap&max_size=256..2048 (JPEG q85, synthetic watermark)
  - ExplainabilityService.patch_image, overview, validate_patch_index and a shared _heatmap_rgba builder
  - PatchImageSize query type; the stale/hidden/unknown/extraction-id guard tests now cover all five explainability routes
affects: [10-18 screening route, 10-02 Screening wiring, 10-01 backend closure, 10-26 performance gate, gallery and overview frontend plans]

actuals:
  tokens: 8100
  tasks: 2
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Slide reads go through manager.lease(slide_id) + entry.lock; decode, resize and JPEG encode happen outside the lock"
    - "Int query parameter with an AfterValidator and an enum in the JSON schema instead of a Literal of ints (pydantic does not coerce the query string)"
    - "One RGBA builder (_heatmap_rgba) feeds both heatmap.png and the overview, so the two can never drift"

key-files:
  created: []
  modified:
    - src/backend/app/services/explainability_service.py
    - src/backend/app/api/routes/explainability.py
    - src/backend/app/schemas/explainability.py
    - src/backend/tests/test_explainability_api.py
    - src/backend/tests/test_tcga_redaction.py

key-decisions:
  - "PatchImageSize is an int plus AfterValidator, not Literal[128, 256]: the Literal rejected the query string '256' with 422 (same cause as TopPct in 10-17)"
  - "The original overview variant ignores layer/norm/top_pct in its ETag and cache key, and validate_layer runs only for variant=heatmap, so an original overview never 409s because of a missing class_contribution"
  - "compose_overview takes the level-0 size from the manifest grid (grid.level0_width/height), so a thumbnail cache hit needs no slide handle for the dimensions; the manifest is the one the freshness check already tied to the current slide version"
  - "The patch_index bound is checked against the persisted manifest in the route before the ETag compare, so a forged If-None-Match can never turn an out-of-range index into a 304"

requirements-completed: [XAI-01, XAI-02]

coverage:
  - id: D1
    description: "Patch thumbnail endpoint reads the persisted manifest under lease and entry.lock and serves JPEG q85 on a freshly created app (MAE below 3 against read_patch -> LANCZOS -> JPEG q85)"
    requirement: "XAI-02"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_patch_image_after_restart"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_patch_image_out_of_range_404"
        status: pass
    human_judgment: false
  - id: D2
    description: "Overview thumbnail in original and heatmap variants (alpha 0.5 composite of the heatmap.png cell image), cached by slide version and max_size, with the server-side SYNTHETIC TEST FIXTURE watermark"
    requirement: "XAI-01"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_overview_original_and_heatmap"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_overview_synthetic_watermark"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_overview_is_cached_by_slide_version_and_size"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_overview_contribution_layer"
        status: pass
    human_judgment: false
  - id: D3
    description: "Concurrent patch thumbnail requests serialize on the slide lock: 8 same-patch threads return byte-identical bodies and ETags, 8 different-patch threads all succeed"
    requirement: "XAI-02"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_patch_image_concurrent_requests_identical"
        status: pass
    human_judgment: false
  - id: D4
    description: "Out-of-range sizes, max_size, variant, size and norm are 422 with FastAPI's default body; all five explainability routes answer stale (409), hidden synthetic (404), tampered extraction id and unknown ids before any cache or ETag use"
    requirement: "XAI-01"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_image_params_422"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_stale_inference_409_all_routes"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_hidden_synthetic_404_before_stale_check"
        status: pass
    human_judgment: false
  - id: D5
    description: "The in-memory /preview/{patch_id} route and patch_service are unchanged"
    requirement: "XAI-02"
    verification:
      - kind: other
        ref: "git diff --stat -- src/backend/app/api/routes/patches.py src/backend/app/services/patch_service.py (empty)"
        status: pass
    human_judgment: false

duration: 10min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 20: Patch Thumbnails and Overview Summary

**Manifest-backed patch thumbnail route that survives an API restart and an original/heatmap overview JPEG route with a server-side synthetic watermark, both read under the per-slide lock and covered by the five-route freshness guards.**

## Performance

- **Duration:** 10 min
- **Started:** 2026-10-19T12:52:30Z
- **Completed:** 2026-10-19T13:02:30Z
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 5 (all modifications, no new files)

## Accomplishments

- `GET /api/inference/{id}/patches/{patch_index}/image?size=128|256` reads the patch through `load_patch_manifest` -> `patch_record` -> `read_config` -> `read_patch` under `manager.lease(slide_id)` and `entry.lock`, downsizes with LANCZOS only when larger, encodes JPEG q85 outside the lock and caches the bytes. A new app instance on the same settings serves it with no preview cache (fixes F4). `patch_index >= N` is 404 `patch_not_found`; a negative index or `size` outside {128, 256} is FastAPI's 422.
- `GET /api/inference/{id}/overview.jpg?variant=original|heatmap&max_size=256..2048` caches the thumbnail by `(slide_id, slide_version, max_size)` in the thumbnail LRU. The heatmap variant composites the same cell image `heatmap.png` serves (for layer, norm, top_pct) at alpha 0.5; a synthetic result gets the `SYNTHETIC TEST FIXTURE` watermark; encoded bytes are cached next to the other renders.
- Both routes run `require_fresh_inference` first, use the `hm1` ETag (304 only after the freshness and index/layer checks) and `Cache-Control: private, max-age=3600`.
- `test_explainability_api.py` now has 54 tests; the stale, hidden-synthetic, synthetic-hidden, extraction-id-revalidation and unknown-id tests are parametrised over all five routes (`ALL_ROUTES`), as 10-17's summary asked.

## Task Commits

1. **Task 1: patch thumbnail from the persisted manifest (tracer)** - `89e849f` (feat)
2. **Task 2: overview thumbnails, concurrency and the five-route guards (TDD)** - RED `07112f8` (test), GREEN `186a9f3` (feat)

**Plan metadata:** recorded by the docs commit that adds this file.

The tracer feedback gate ran in its autonomous form per the user decision of 2026-10-19: after `89e849f` the tracer `<verify>` (`pytest -k patch_image`) was re-run end to end, passed (`Tracer verified end-to-end - expanding`), and execution continued; no human-verify checkpoint was returned.

TDD gate: `test(10-20)` commit `07112f8` precedes `feat(10-20)` commit `186a9f3`. At RED eleven tests failed (the overview route did not exist); `test_patch_image_concurrent_requests_identical` already passed at RED because the patch route came from the tracer and it asserts a property of that route, not of the overview.

## Files Created/Modified

- `src/backend/app/services/explainability_service.py` - `patch_image`, `validate_patch_index`, `_thumbnail`, `overview`, `_heatmap_rgba` (shared by `heatmap_png`), `_encode_jpeg`, `OVERVIEW_ALPHA`, `SYNTHETIC_WATERMARK`
- `src/backend/app/api/routes/explainability.py` - the `patches/{patch_index}/image` and `overview.jpg` routes
- `src/backend/app/schemas/explainability.py` - `PatchImageSize` query type
- `src/backend/tests/test_explainability_api.py` - patch, overview, concurrency, 422 and five-route guard tests
- `src/backend/tests/test_tcga_redaction.py` - `patch_index` added to the route-enumeration placeholders

## Decisions Made

See `key-decisions` above. The `read_thumbnail(` and `compose_overview(` call sites each appear once in the service (acceptance greps); `read_patch(` appears once.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `size` query value rejected by a `Literal[128, 256]` annotation**
- **Found during:** Task 1 (first run of `test_patch_image_after_restart`)
- **Issue:** pydantic does not coerce the query string `"256"` to a `Literal` of ints, so `size=256` returned 422 (the same failure 10-17 hit with `top_pct`).
- **Fix:** `PatchImageSize = Annotated[int, AfterValidator(...)]` with an `enum` in the JSON schema; `size=64` and `size=x` still produce FastAPI's default 422 list body.
- **Files modified:** `src/backend/app/schemas/explainability.py`, `src/backend/app/api/routes/explainability.py`
- **Verification:** `test_patch_image_after_restart` (size=256 returns 200), `test_image_params_422` (size=64 and size=x give 422)
- **Committed in:** `89e849f`

**2. [Rule 3 - Blocking] TCGA redaction route enumerator did not know the new path parameter**
- **Found during:** Task 2 (full backend suite)
- **Issue:** `test_openapi_enumeration_not_blind` and `test_no_barcode_uuid_filename_or_path_in_api_bodies` fill every `{param}` of every GET path from `UNKNOWN_IDS`; the new `{patch_index}` had no entry, so both failed with an assertion/KeyError on the new route.
- **Fix:** added `"patch_index": "0"` to `UNKNOWN_IDS`, so the new route is now also scanned for barcode, UUID and path leaks (it returns 404 for the unknown inference id).
- **Files modified:** `src/backend/tests/test_tcga_redaction.py`
- **Verification:** the two tests pass; full backend suite green
- **Committed in:** `186a9f3`

**3. [Plan wording] Level-0 size for the overview comes from the manifest grid, not `osr.dimensions`**
- **Found during:** Task 2
- **Issue:** the plan says to read `osr.dimensions` with the thumbnail and cache only the array. The thumbnail LRU is sized with `ndarray.nbytes`, so it cannot also hold the dimensions, and a cache hit would then need a slide handle just for two integers.
- **Fix:** `compose_overview` receives `(grid.level0_width, grid.level0_height)` from the validated manifest grid. The manifest is tied to the current slide version by the freshness check and the alignment check; the test compares the response against `compose_overview` fed `osr.dimensions` and the match is within JPEG noise.
- **Files modified:** `src/backend/app/services/explainability_service.py`
- **Committed in:** `186a9f3`

---

**Total deviations:** 3 (1 Rule 1, 1 Rule 3, 1 wording note)
**Impact on plan:** No scope creep. One typing fix shared with 10-17's pattern, one test-fixture list entry, one internal simplification with equal behaviour.

## Issues Encountered

- The planned "pixel outside the grid" check cannot work on the seeded fixture: with no tissue mask the 32 x 32 grid covers the whole 4096 px slide, so no pixel lies outside it. The test uses `top_pct=10` instead and checks the lowest-attention cell, which is fully transparent in that render, differs from the original by JPEG noise only (mean absolute difference below 3) while the peak cell differs by more than 20.
- `ruff check` reports 63 pre-existing findings across `app/` and the backend tests (for example `zip()` without `strict=` also in 10-17's tests) and `ruff format --check` would reformat 12 files; this plan does not enforce them and left them alone (out of scope).

## Known Stubs

None.

## Threat Flags

None. The new surface (two GET routes with a bounded `patch_index` and `max_size`) is the plan's T-10-20-01..04 register: bounds check against the manifest plus `Path(ge=0)` (tests: out-of-range 404, negative 422), `max_size` limited to 256..2048 with a thumbnail LRU and a rendered-bytes cache (the lock-contention number is measured in 10-26), image-only bodies with `private` caching and no ids or paths in headers, and the server-side watermark test.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was added, `.env.example` was not touched.

## Next Phase Readiness

- Ready for the screening plan (10-18) and the frontend plans that show gallery thumbnails and the overview image.
- 10-26 should measure tile latency while overview thumbnails and patch reads hold `entry.lock` (D-54); the thumbnail LRU and rendered-bytes cache keep repeat requests off the slide lock.

## Self-Check: PASSED

- Modified files exist: `explainability_service.py`, `routes/explainability.py`, `schemas/explainability.py`, `tests/test_explainability_api.py`, `tests/test_tcga_redaction.py` (FOUND).
- Commits `89e849f`, `07112f8`, `186a9f3` (FOUND in `git log`).
- Acceptance: `entry.lock` in the service = 2 (>= 1), `read_thumbnail(` = 1, `compose_overview(` = 1; `git diff --stat` for `patches.py` and `patch_service.py` is empty.
- `pytest tests/test_explainability_api.py` passes (54 tests) and the full backend suite is green.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
