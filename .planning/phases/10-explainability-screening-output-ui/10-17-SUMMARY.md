---
phase: 10-explainability-screening-output-ui
plan: 17
subsystem: api
tags: [fastapi, heatmap-png, attention-summary, attention-cells, etag, gzip]

requires:
  - phase: 10-14
    provides: AnalysisService.require_fresh_inference, HeatmapUnavailableError, InvalidHeatmapParamsError, ExplainCaches
  - phase: 10-10
    provides: backend wiring state of main.py and deps.py
  - phase: 10-04
    provides: wsi_ai.visualization.heatmap (loaders, normalisation, ranking, render_rgba, encode_png, legend)
  - phase: 10-09
    provides: write_synthetic_inference test fixture
provides:
  - GET /api/inference/{id}/attention/summary (attention-summary/1, D-13)
  - GET /api/inference/{id}/heatmap.png (cols x rows RGBA PNG, layer/norm/top_pct)
  - GET /api/inference/{id}/attention/cells (attention-cells/1, D-14, route-level gzip)
  - ExplainabilityService with summary, heatmap_png, cells, load_validated, validate_layer, etag
  - app.state.explainability_service and deps.get_explainability_service
affects: [10-20 overview and patch image routes, 10-18 screening route, 10-02 Screening wiring, 10-01 backend closure, 10-26 performance gate]

actuals:
  tokens: 12500
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Fresh-first route skeleton: require_fresh_inference is the first statement of every handler, then validation, then cache key and ETag, then 304 or body"
    - "hm1 ETag = sha256(inference_id|route|sorted params|renderer version)[:16], exact-string If-None-Match compare, 304 only after the freshness check"
    - "Compressed JSON body cached next to the raw body; gzip applied in the route only, never by a global middleware"

key-files:
  created:
    - src/backend/app/services/explainability_service.py
    - src/backend/app/api/routes/explainability.py
    - src/backend/app/schemas/explainability.py
    - src/backend/tests/test_explainability_api.py
  modified:
    - src/backend/app/main.py
    - src/backend/app/api/deps.py

key-decisions:
  - "TopPct is an int validated by an AfterValidator, not Literal[100, 50, 20, 10], because pydantic does not coerce the query string '10' to a Literal int"
  - "heatmap.png and cells load the validated attention before the ETag (validate_layer needs class_names); summary computes the ETag first so its 304 path does no file work"
  - "contribution_top entries reuse PatchRankView: rank is the descending rank inside that class's contribution layer, attention is the patch's attention weight, so the frontend PatchRankEntry type is unchanged"
  - "rank_pct is the unrounded 100*rank/N, so clients and tests compare with a tolerance and no digits are lost"
  - "The raw and gzip cell bodies are two ByteLRU entries (the cache sizes values with len), recomputed together if either was evicted"

requirements-completed: [XAI-01, XAI-04]

coverage:
  - id: D1
    description: "Attention summary endpoint serves the D-13 payload (grid, layers, stats, top/bottom-k, contribution_top, legend) with manifest patch ids, rank_pct and no paths, behind the fresh check"
    requirement: "XAI-01"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_summary_grid_topk_bottomk"
        status: pass
    human_judgment: false
  - id: D2
    description: "Heatmap PNG endpoint returns exactly the library render for layer/norm/top_pct, caches it, and answers 304 only after the fresh check"
    requirement: "XAI-01"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_png_matches_renderer"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_png_etag_304_after_fresh_check"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_top_pct_threshold"
        status: pass
    human_judgment: false
  - id: D3
    description: "Cells endpoint serves attention-cells/1 in manifest-row order with 6-significant-digit values and a cached route-level gzip body"
    requirement: "XAI-01"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_cells_payload_and_gzip"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_cells_contribution_layer"
        status: pass
    human_judgment: false
  - id: D4
    description: "Stale, hidden-synthetic, tampered and unknown ids and invalid layers are answered with the D-09 codes on all three routes, before any cache or ETag use"
    requirement: "XAI-01"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_stale_inference_409_all_routes"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_hidden_synthetic_404_before_stale_check"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_invalid_params_422"
        status: pass
    human_judgment: false
  - id: D5
    description: "Top-k/bottom-k ordering is deterministic (ties to the lower patch_index) and repeated or cold-cache requests return byte-identical JSON and the same ETag"
    requirement: "XAI-04"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_explainability_api.py#test_summary_ordering_deterministic"
        status: pass
    human_judgment: false

duration: 8min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 17: Explainability API Summary

**Torch-free attention summary, 1 px/cell heatmap PNG and per-cell JSON endpoints behind the fresh-first check, with hm1 content ETags and a cached route-level gzip body.**

## Performance

- **Duration:** 8 min
- **Started:** 2026-10-19T12:25:09Z
- **Completed:** 2026-10-19T12:33:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 6 (4 created, 2 modified)

## Accomplishments

- `ExplainabilityService` builds `attention-summary/1` from the one heatmap library (patch ids from the manifest, `rank_pct = 100*rank/N`, `contribution_top` 4 per class, viridis and PuOr legends), renders the PNG byte-identically to the library and builds `attention-cells/1` with values rounded to 6 significant digits.
- Three routes call `require_fresh_inference` as their first statement; `If-None-Match` is compared exactly and a 304 is only reachable for a fresh inference (a touched slide gives 409, never 304; a hidden synthetic result gives 404 even when also stale).
- Contribution layers force `symmetric_linear`; a missing `class_contribution` is 409 `heatmap_unavailable` (`no_class_contribution`), an unknown class 422 `invalid_heatmap_params`, any bad `layer`/`norm`/`top_pct`/`k`/`bottom` keeps FastAPI's default 422 body, a missing attention file is 409 `attention_missing`.
- Cells are compressed once (`gzip.compress(level 6, mtime=0)`, deterministic) and cached next to the raw body; gzip is sent only when accepted (`q=0` respected) with `Vary: Accept-Encoding`; no `GZipMiddleware` exists.

## Task Commits

1. **Task 1: tracer, attention summary served end to end through the fresh check** - `73e1197` (feat)
2. **Task 2: heatmap.png** - RED `6e7a1d7` (test), GREEN `b6af9fc` (feat)
3. **Task 3: attention/cells and the guards across all routes** - RED `cb75bba` (test), GREEN `094d90f` (feat)

**Plan metadata:** recorded by the docs commit that adds this file (docs: complete plan).

The tracer feedback gate ran in its autonomous form per the user decision of 2026-10-19: after `73e1197` the tracer `<verify>` was re-run end to end, passed, and execution expanded (no human-verify checkpoint was returned).

## Measured sizes (seeded synthetic fixture, indicative only; the gate numbers come from 10-26)

Fixture: 32 x 32 grid, N = 1024 patches, two classes with contribution.

| Payload | Bytes |
|---|---|
| `heatmap.png` (attention, rank, 100) | 923 |
| `attention/summary` (k=8, bottom=4) | 4547 |
| `attention/cells` raw JSON | 19465 |
| `attention/cells` gzip level 6 | 3559 |

These are synthetic numbers for plumbing, not model performance. The real-slide figures measured in research (N = 19,462: cells 437 KB raw, 163 KB gzip) are the better indication of production sizes.

## Files Created/Modified

- `src/backend/app/services/explainability_service.py` - `ExplainabilityService`, `accepts_gzip`; manifest/attention caching, validation, ETag, summary, PNG, cells
- `src/backend/app/api/routes/explainability.py` - the three GET routes and the cache-control constants
- `src/backend/app/schemas/explainability.py` - `LAYER_PATTERN`, `HeatmapNorm`, `TopPct`, strict response models
- `src/backend/app/main.py` - lifespan builds `ExplainCaches` and the service; router included under `/api`
- `src/backend/app/api/deps.py` - `get_explainability_service`
- `src/backend/tests/test_explainability_api.py` - 34 tests with the `seeded_client(...)` helper

## Decisions Made

See `key-decisions` above. In short: `TopPct` is an int plus a validator (a `Literal` int rejects the string `"10"`); the validated attention is loaded before the PNG/cells ETag because `validate_layer` needs `class_names`; `contribution_top` reuses the `PatchRankEntry` shape; raw and gzip cell bodies are two cache entries.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `top_pct` query value rejected by a `Literal[100, 50, 20, 10]` annotation**
- **Found during:** Task 2 (GREEN run)
- **Issue:** Pydantic does not coerce the query string `"10"` to a `Literal` of ints, so every `top_pct` request returned 422.
- **Fix:** `TopPct` is now `Annotated[int, AfterValidator(...)]` with an `enum` in the JSON schema; a value outside {100, 50, 20, 10} still yields FastAPI's default 422 list body.
- **Files modified:** `src/backend/app/schemas/explainability.py`
- **Verification:** `test_top_pct_threshold`, `test_png_matches_renderer[...-20-...]`, `test_invalid_params_422` (`top_pct=30`)
- **Committed in:** `b6af9fc`

**2. [Rule 1 - Bug] Two test assumptions about the synthetic fixture were wrong**
- **Found during:** Task 1 and Task 3 test runs
- **Issue:** (a) the lowest-attention patch is not descending rank N because the floor value is tied and ties go to the lower index; (b) the fixture's LUAD contribution margin is not signed.
- **Fix:** (a) the test compares every rank with the library's `descending_rank`; (b) the signed-range assertion was replaced by exact equality with `layer_values` plus "not the attention layer". Service behaviour did not change.
- **Files modified:** `src/backend/tests/test_explainability_api.py`
- **Committed in:** `73e1197`, `094d90f`

---

**Total deviations:** 2 auto-fixed (2 Rule 1)
**Impact on plan:** No scope creep. One genuine API-typing fix, one test-expectation correction.

## Issues Encountered

- The plan says every route calls `require_fresh_inference` "before parameter validation". FastAPI validates `Query` parameters before the handler runs, so a malformed `layer`, `norm`, `top_pct`, `k` or `bottom` returns 422 before the freshness check. This reveals nothing about any inference (the 422 is independent of inference state), the 304/cache/ETag ordering the plan protects is respected, and the plan itself requires FastAPI's default 422 body for these. Class-level validation (`contribution:<class>`) does run after the fresh check.
- A full-suite `pytest -q` run with a count was started a second time and interrupted for time; the earlier full run completed with no failures and all 34 new tests pass.

## Known Stubs

None.

## Threat Flags

None. All new surface (three GET routes on opaque ids with bounded parameters) is covered by the plan's T-10-17-01..05 register: id and `extraction_id` revalidation tests, fresh-before-ETag/cache tests, bounded parameters with cache keys built after validation, cached gzip body without global middleware, and a path scan of the summary body.

## User Setup Required

None - no external service configuration required. `WSI_EXPLAIN_CACHE_BYTES` already exists from 10-14; `.env.example` was not touched.

## Next Phase Readiness

- Ready for 10-20 (overview and patch image routes extend `ExplainabilityService` and the stale-route test list) and for the screening plans that consume the summary.
- `test_stale_inference_409_all_routes` is parametrised over the route table `_route_urls`; 10-20 should add the overview and patch routes there.

## Self-Check: PASSED

- Created files exist: `explainability_service.py`, `routes/explainability.py`, `schemas/explainability.py`, `tests/test_explainability_api.py` (FOUND).
- Commits `73e1197`, `6e7a1d7`, `b6af9fc`, `cb75bba`, `094d90f` (FOUND in `git log`).
- Acceptance greps: `explainability.router` in main.py = 1, `def get_explainability_service` = 1, `GZipMiddleware` = 0, `private, max-age=3600` in the route = 1, `Content-Encoding` in the route = 1.
- `pytest tests/test_explainability_api.py` passes (34 tests); the full backend suite had no failures.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
