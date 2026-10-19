---
phase: 10-explainability-screening-output-ui
plan: 08
subsystem: ui
tags: [heatmap, geometry, pure-functions, jsdom-shims, vitest]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-07 i18n runtime: formatNumber, formatInteger, Lang, TranslateFn and the viewer.tooltip.* catalogue keys"
provides:
  - "heatmapLayer.ts: pure, canvas-free geometry (HeatmapGrid, visibleCellRect, cellAt, cellToLevel0, buildCellLookup, cullRects, expandRect, hoverHit, formatHover)"
  - "jsdom shims in src/test/setup.ts: ResizeObserver (globalThis.__resizeObservers), recording 2D canvas context (ctx.__calls), Image.decode, matchMedia"
affects: [10-13 WSIViewer heatmap, 10-16 Screening tab, every later viewer/Screening component test]

actuals:
  tokens: 6000
  tasks: 2
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Pure geometry module: level-0 maths and hover/format logic unit-tested with no browser globals; the viewer only converts to screen pixels and draws"
    - "Test shims installed only when the real API is absent; canvas getContext always replaced by a per-canvas recording fake"

key-files:
  created:
    - src/frontend/src/features/wsi-viewer/heatmapLayer.ts
    - src/frontend/src/features/wsi-viewer/heatmapLayer.test.ts
    - src/frontend/src/test/setup.test.ts
  modified:
    - src/frontend/src/test/setup.ts

key-decisions:
  - "cellToLevel0 and cullRects/expandRect use Level0Rect {x, y, width, height} (the plan prose said {w, h} for cellToLevel0 but declared Level0Rect with width/height; one rect type everywhere)"
  - "expandRect shifts the grown rect back inside the slide instead of cropping it, so the 4x focus context is kept near borders"
  - "hoverHit takes n from data.n, defaulting to rank.length, and returns null for a non-finite rank or value so formatNumber cannot throw at render time"
  - "cullRects uses strict comparisons: a rect that only touches the view edge has no area in view and is dropped"

patterns-established:
  - "heatmapLayer.ts imports only i18n/format (runtime) and a type from I18nProvider (erased), so it stays free of React"

requirements-completed: [XAI-03]

coverage:
  - id: D1
    description: "Viewport maps to a clamped integer cell sub-rectangle; hovered point maps to its cell with an exclusive far edge; overlap grids use the stride area; lookup is an Int32Array of -1"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/heatmapLayer.test.ts#visibleCellRect whole grid, clamps sub-cell view at extreme zoom, null outside grid, cellAt edges exclusive, overlap grid uses stride area, buildCellLookup empty = -1"
        status: pass
    human_judgment: false
  - id: D2
    description: "Patch culling, 4x focus expansion clamped to the slide, hover hit only on drawn cells, hover text with 3 significant digits and no percent"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/heatmapLayer.test.ts#cullRects level-0 filter, expandRect x4 clamped, hoverHit returns null outside drawn cells, formatHover uses significant digits"
        status: pass
    human_judgment: false
  - id: D3
    description: "jsdom shims (ResizeObserver, recording canvas context, Image.decode, matchMedia) added without breaking any pre-existing vitest test"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/test/setup.test.ts and the full `npx vitest run` (71 passed)"
        status: pass
    human_judgment: false

duration: 3min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 08: Heatmap geometry and jsdom shims Summary

**Pure canvas-free heatmap geometry (viewport-to-cell rect, O(1) hover lookup, culling, 4x focus expansion, 3-significant-digit hover text) plus ResizeObserver, recording-canvas, Image.decode and matchMedia shims for jsdom**

## Performance

- **Duration:** 3 min
- **Started:** 2026-10-19T10:42:17Z
- **Completed:** 2026-10-19T10:44:46Z
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 4 (3 created, 1 modified)

## Accomplishments
- `heatmapLayer.ts` holds all heatmap coordinate maths with no DOM, canvas or React: `visibleCellRect` returns integer cell units (floor start, ceil end, clamped, null outside the grid, 1 x 1 for a sub-cell view); `cellAt` treats the far edge as exclusive; `cellToLevel0` uses the stride area on overlapping grids; `buildCellLookup` gives an `Int32Array` of `cols*rows` filled with -1 and ignores out-of-range or non-integer cells (T-10-08-01).
- `cullRects`, `expandRect`, `hoverHit` and `formatHover` complete the D-29/D-30/D-31 maths. Hover values render through `formatNumber(..., {significantDigits: 3})` (0.00775 -> "0.00775", VI "0,00775") and rank/n through `formatInteger`; no percent (T-10-08-02).
- `src/test/setup.ts` now provides the jsdom shims research F9 calls for, with test hooks `globalThis.__resizeObservers` and `ctx.__calls`.
- Full frontend suite: 71 tests passed (all pre-existing tests unchanged), `tsc --noEmit` exit 0, `vite build` succeeds.

## Task Commits

1. **Task 1: viewport to clamped cell sub-rectangle and hovered point to its cell (tracer)** - `0fc2a87` (feat)
2. **Task 2: culling, focus expansion, hover formatting and shims (TDD)**
   - RED: `dcb8fa4` (test) - 9 new tests failing because the functions did not exist
   - GREEN: `b9e09a4` (feat) - implementation, shims and shim tests; all 71 tests pass

**Plan metadata:** committed separately as `docs(10-08)` (SUMMARY, STATE, ROADMAP, REQUIREMENTS).

**Tracer gate:** ran in autonomous form per the user decision of 2026-10-19. After committing the tracer, its `<verify>` (vitest for heatmapLayer plus `tsc --noEmit`) was re-run end-to-end and passed (11 tests, tsc 0), logged as "Tracer verified end-to-end - expanding"; no checkpoint:human-verify was returned.

## Files Created/Modified
- `src/frontend/src/features/wsi-viewer/heatmapLayer.ts` - pure heatmap geometry and hover formatting
- `src/frontend/src/features/wsi-viewer/heatmapLayer.test.ts` - 20 unit tests at the geometry boundaries
- `src/frontend/src/test/setup.ts` - jsdom shims (ResizeObserver, recording canvas context, Image.decode, matchMedia)
- `src/frontend/src/test/setup.test.ts` - 3 tests proving the shims behave as documented

## Decisions Made
- One rect type: `cellToLevel0` returns `Level0Rect {x, y, width, height}` rather than the `{w, h}` spelling in the plan prose, matching the declared artifact types.
- `expandRect` shifts back inside the slide rather than cropping, which keeps the focus zoom level constant near slide borders (the plan said "keeps its centre where possible and is clamped to [0, 1000]").
- `hoverHit` returns null for non-finite rank/value so a malformed summary cannot make the tooltip render throw.
- `cullRects` drops edge-touching rects (zero visible area).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Added `src/test/setup.test.ts`**
- **Found during:** Task 2 (jsdom shims)
- **Issue:** the plan listed no test for the shims, so a broken shim would only surface when 10-13/10-16 component tests fail in confusing ways.
- **Fix:** 3 small tests assert ResizeObserver recording and trigger, per-canvas recording context with `__calls`, and Image.decode/matchMedia behaviour.
- **Files modified:** src/frontend/src/test/setup.test.ts (outside the plan's `files_modified`)
- **Committed in:** b9e09a4

**2. [Rule 1 - Bug] Typing fixes in the new tests**
- **Found during:** Task 2 verification (`tsc --noEmit`)
- **Issue:** the first draft of the test translators and the shim test did not type-check (`reduce` over a literal-typed catalogue, `Array.prototype.at` outside the ES2020 lib, an index-signature context).
- **Fix:** a `makeT(catalogue: Record<string, string>)` helper, plain index access, and an exported `RecordingCanvasContext` type in setup.ts.
- **Committed in:** b9e09a4

---

**Total deviations:** 2 auto-fixed (1 missing critical, 1 bug)
**Impact on plan:** both limited to test code; no scope creep into production files.

## Issues Encountered
None. The known timing-sensitive `src/ai` tests were not touched by this frontend-only plan and were not run.

## Known Stubs
None.

## Threat Flags
None. No new network, auth or file surface; T-10-08-01 (bounded lookup, out-of-range cells ignored) and T-10-08-02 (hover value is a 3-significant-digit number, never a percent) are mitigated and covered by tests.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- 10-13 and 10-16 can import the geometry and rely on the shims; the viewer only needs level-0 to screen conversion and drawing.
- `heatmapLayer.ts` is not yet imported by `WSIViewer.tsx`; the swap away from the per-frame overlay maths is 10-13's job.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*

## Self-Check: PASSED

- Files exist: heatmapLayer.ts, heatmapLayer.test.ts, setup.ts, setup.test.ts (all FOUND)
- Commits exist: 0fc2a87, dcb8fa4, b9e09a4 (all FOUND in `git log`)
- Acceptance: heatmapLayer.ts grep for `document|window|getContext|from "react"` = 0; `ResizeObserver` and `matchMedia` present in setup.ts; `formatNumber(` present in heatmapLayer.ts
- Plan verification: `npx vitest run` 71 passed, `npx tsc --noEmit` exit 0, `npx vite build` OK
- TDD gate: `test(10-08)` commit `dcb8fa4` precedes `feat(10-08)` commit `b9e09a4`
