---
phase: 10-explainability-screening-output-ui
plan: 13
subsystem: ui
tags: [openseadragon, canvas, dpr, culling, keyed-overlays, perf-hook, react]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-08 cullRects/Level0Rect (heatmapLayer.ts) and the jsdom shims (ResizeObserver registry, recording canvas context)"
  - phase: 10-explainability-screening-output-ui
    provides: "10-07 useT and the viewer.grid_dense_hint message key"
provides:
  - "WSIViewer overlay drawn through drawRef.current, redrawn synchronously on OSD update-viewport and resize with current = true conversions"
  - "DPR-correct overlay canvas sized by a ResizeObserver (window resize fallback); frames only clear"
  - "overlaysRef keyed DOM overlays (Map 'tissue'); production sources no longer call the OSD clear-all-overlays method"
  - "Patch grid culled in level-0 space with cullRects, MAX_RENDER = 4000, viewer-grid-dense-hint above it"
  - "window.__WSI_PERF__ frame-time hook (WsiPerfRecorder: frames, tileOnlyFrames, overlay, t0_source) for the D-53 gate in 10-31"
affects: [10-16 heatmap props on WSIViewer, 10-31 Playwright perf spec and heatmap_frame_time.json]

actuals:
  tokens: 7500
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Draw function published through a ref that is reassigned every render, so handlers registered once never run a stale closure"
    - "Canvas backing store sized on container resize only; a dpr setTransform lets draw code stay in CSS pixels"
    - "Perf instrumentation gated on a window global that only test pages define; no timing code runs otherwise"

key-files:
  created: []
  modified:
    - src/frontend/src/features/wsi-viewer/WSIViewer.tsx
    - src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx

key-decisions:
  - "Dense-hint span is rendered in the HUD outside the status === ready gate, so it shows whenever the grid is truncated"
  - "In the viewport-change fallback, tile-only frames are not recorded because their t0 is unknown; only marked frames are timed"
  - "Tissue overlay cleanup only calls removeOverlay while the viewer is still the live one (viewerRef.current === viewer); a destroyed viewer drops its overlays itself"
  - "Patch grid is mapped to level-0 rects in a useMemo keyed on patchGrid so a frame allocates nothing per patch"

patterns-established:
  - "drawRef.current = draw on every render; init-effect handlers call drawRef.current()"
  - "Hoisted vi.hoisted mock viewer with a fire(name, event) registry and identity coordinate model for OSD tests"

requirements-completed: [XAI-03]

coverage:
  - id: D1
    description: "Overlay redraws on update-viewport with the current props and current = true conversions (stale-closure and animation-target defects fixed)"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#redraws on update-viewport using current=true"
        status: pass
    human_judgment: false
  - id: D2
    description: "Overlay canvas sized to round(css * dpr) by a ResizeObserver with a dpr transform; frames only clear"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#canvas sized with devicePixelRatio"
        status: pass
    human_judgment: false
  - id: D3
    description: "Keyed tissue overlay replaced alone; the OSD clear-all-overlays method is never called and absent from production sources"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#never calls clearOverlays; replaces only tissue overlay"
        status: pass
      - kind: other
        ref: "grep -rn clearOverlays src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx' | wc -l -> 0"
        status: pass
    human_judgment: false
  - id: D4
    description: "Culled patch grid, 4000-rect cap and an honest dense-grid hint (4000 no hint, 4001 hint, out-of-view rects not drawn)"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#dense grid shows hint instead of silent truncation"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#culls patch rects outside the visible view"
        status: pass
    human_judgment: false
  - id: D5
    description: "D-53 frame-time hook records frame_main, tile-only and overlay durations with t0_source, and does nothing without __WSI_PERF__"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#perf hook records frame_main and overlay durations"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#perf hook falls back to the viewport-change handler when the wrapper cannot be installed"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#does not wrap viewport.update without __WSI_PERF__"
        status: pass
    human_judgment: false
  - id: D6
    description: "Hook behaviour on the real OSD 4.1.1 viewport in a browser (does the wrapper install, do frames record) is exercised by the 10-31 perf spec, not here"
    requirement: XAI-03
    verification: []
    human_judgment: true
    rationale: "No browser test sets window.__WSI_PERF__ in this plan; the OSD source was read (updateOnce calls viewer.viewport.update() as a property lookup) but the real-browser run belongs to 10-31"

duration: 4min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 13: WSIViewer redraw, DPR canvas, keyed overlays, culled grid and frame-time hook Summary

**WSIViewer now redraws its overlay on every OSD update-viewport with current props and current = true conversions, sizes the canvas once per resize for the device pixel ratio, keeps DOM overlays keyed, culls the patch grid to 4000 rects with an honest density hint, and records D-53 frame times through a perf-only viewport.update wrapper.**

## Performance

- **Duration:** 4 min
- **Started:** 2026-10-19T11:56:00Z
- **Completed:** 2026-10-19T12:00:00Z
- **Tasks:** 2 (tracer + TDD expansion)
- **Files modified:** 2

## Accomplishments

- Fixed the verified redraw defect: the init effect no longer captures the first-render draw closure. `drawRef.current = draw` is reassigned each render; `update-viewport` and `resize` redraw synchronously and `zoom`/`pan` only throttle the HUD through rAF. All viewport conversions pass `current = true` (`pixelFromPoint(p, true)`, `getBounds(true)`).
- Overlay canvas is sized by a `ResizeObserver` on the container (window `resize` fallback) to `round(cssW*dpr) x round(cssH*dpr)` with `setTransform(dpr,0,0,dpr,0,0)`; per-frame work is `clearRect` only, and a null `getContext` returns early.
- Tissue overlay is keyed in `overlaysRef` (Map "tissue"); the clear-all call is gone from production sources (D-26 exit grep returns 0).
- Patch grid converts the visible rect to level-0 once per frame, filters with `cullRects`, draws at most `MAX_RENDER = 4000` and shows `viewer-grid-dense-hint` (`viewer.grid_dense_hint`) when more were visible; exactly 4000 shows no hint.
- D-53 hook: with `window.__WSI_PERF__`, `open` wraps `viewport.update` to stamp t0; `update-viewport` pushes `t1 - t0` to `frames` (viewport-change frames) or `tileOnlyFrames`, plus the overlay draw time to `overlay`; `t0_source` is `"viewport.update"` or the `"viewport-change"` fallback.

## Task Commits

1. **Task 1 (tracer): A pan that leaves zoom unchanged redraws the overlay with current props, sized for DPR** - `bcbb681` (feat)
2. **Task 2 (tdd): Keyed overlay, culled grid with density hint, frame-time hook**
   - RED `9887a27` (test): 5 failing tests
   - GREEN `0880e5c` (feat)

**Plan metadata:** committed separately (docs: complete plan).

Tracer gate: ran in autonomous form per the user decision of 2026-10-19. After committing the tracer, its `<verify>` (`vitest run src/features/wsi-viewer` and `tsc --noEmit`) was re-run and passed ("Tracer verified end-to-end — expanding"). No checkpoint:human-verify was returned.

## Files Created/Modified

- `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` - drawRef redraw wiring, ResizeObserver DPR sizing, keyed overlays, level-0 culling with MAX_RENDER and dense hint, `WsiPerfRecorder` type, `Window.__WSI_PERF__` declaration and the perf wrapper.
- `src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx` - extended `vi.mock("openseadragon")` (hoisted mock viewer with handler registry and `fire`, viewport/world/tiled-image mocks with identity coordinates, overlay spies including `clearOverlays`, `Rect`, `Placement`) and 8 new tests; the 2 original tests are unchanged.

## t0_source on OSD 4.1.1 (plan output requirement)

Not yet observed in a real browser. The unit tests show the wrapper installs on `open` and records `t0_source = "viewport.update"` against the mock, and that a non-writable `update` falls back to `"viewport-change"`. Reading `openseadragon.js` 4.1.1 shows `updateOnce` calls `viewer.viewport.update()` as a property lookup on the instance (line 11325) and the viewport object exists before the `open` event (created before line 8258), so an instance-level wrapper should be seen. This is UNVERIFIED in a real browser until the 10-31 Playwright perf spec runs with `__WSI_PERF__` defined; that spec should read `t0_source` from the JSON rather than assume it. The existing `viewer.spec.ts` does not define `__WSI_PERF__`, so it passed without exercising the hook.

## Decisions Made

- The dense-hint span sits in the HUD outside the `status === "ready"` gate so it appears whenever the grid is truncated.
- In the viewport-change fallback, tile-only frames are not recorded (their t0 would be stale); only marked frames are timed.
- The tissue overlay cleanup calls `removeOverlay` only while the viewer is still live; a destroyed viewer takes its overlays with it.
- The patch grid is mapped to level-0 rects once per `patchGrid` change (`useMemo`).

## Deviations from Plan

None - plan executed exactly as written. Notes that are not deviations:

- The overlay effect still depends on `status`, so at mount it adds the tissue overlay more than once (idle, then loading, then ready as the world fills). Each rerun removes the previous keyed element first, so exactly one tissue element is ever attached. The test therefore counts `addOverlay` calls relative to the mount.
- The `getBounds(current = true)` assertion lives in the Task 2 culling test, because Task 1's draw path only used `pixelFromPoint`; both flags are asserted under test.

**Total deviations:** 0.

## Issues Encountered

None.

## Verification Results

- `npx vitest run`: 7 files, 84 tests passed.
- `npx tsc --noEmit`: exit 0. `npx vite build`: built.
- `npx playwright test`: 1 passed (viewer.spec.ts, unchanged UI).
- `grep -rn clearOverlays src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx' | wc -l`: 0.
- `grep -c "MAX_RENDER = 4000"`: 1. `grep -c "__WSI_PERF__"`: 5. `grep -c drawRef`: 9. `grep -c '"update-viewport"'`: 2.

## Known Stubs

None.

## Threat Flags

None. The only new surface is the test-only `window.__WSI_PERF__` global already covered by T-10-13-03 (installed by the test page, records numbers only).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 10-16 can add the heatmap props on top of `draw` and reuse `overlaysRef`, `cullRects` flow and the dpr-sized canvas.
- 10-31 must confirm `t0_source` and the frame metric in a real browser (DPR 1 and 2, heatmap on and off) and record an environment limit honestly if the heatmap-off baseline is already at or above 16 ms.
- The pre-existing `requirements.ready-ids` rule applies to XAI-03: sibling plans may also declare it, so it may stay unmarked until the last declaring plan finishes.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*

## Self-Check: PASSED

Created files: none (two existing files modified). Commits `bcbb681`, `9887a27`, `0880e5c` found in `git log`.
