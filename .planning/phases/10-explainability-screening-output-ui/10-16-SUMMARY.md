---
phase: 10-explainability-screening-output-ui
plan: 16
subsystem: ui
tags: [openseadragon, canvas, heatmap-layer, hover, focus, r-19-caption]

requires:
  - phase: 10-08
    provides: heatmapLayer.ts pure geometry (visibleCellRect, expandRect, cullRects, cellAt)
  - phase: 10-13
    provides: drawRef redraw wiring, DPR canvas sizing, extended OSD mock and recording canvas context
  - phase: 10-07
    provides: i18n keys viewer.heatmap_rotated, viewer.heatmap_size_mismatch, heatmap.image_error
provides:
  - WSIViewer props heatmap, highlights, focusRegion, heatmapTooltip (D-24)
  - heatmap drawn into the overlay canvas as one smoothing-free 9-argument drawImage
  - R-19 HUD caption, layer chip and synthetic badge whenever a heatmap is set
  - dual-ring top-k outlines with rank labels and a focused ring
  - focus-to-patch fitBounds and a rAF-throttled hover tooltip
affects: [10-02 Screening wiring, 10-30 perf and DPR, 10-03 frontend closure, D-55 UAT screenshots]

actuals:
  tokens: 22000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Canvas layers drawn in fixed order heatmap -> patch grid -> outlines -> ROI from one drawRef function"
    - "Visible level-0 rect read once per frame through a lazy per-frame cache shared by heatmap and grid"
    - "Tooltip state changes only when the hovered text changes; handlers are native listeners throttled with rAF"

key-files:
  created: []
  modified:
    - src/frontend/src/features/wsi-viewer/WSIViewer.tsx
    - src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx
    - src/frontend/src/styles/global.css

key-decisions:
  - "Two additive optional heatmap fields beyond D-24 (legend, syntheticLabel) feed the UI-SPEC layer chip and synthetic badge text; the viewer owns no strings"
  - "heatmap.image_error is shown by the viewer when drawImage throws on a broken image source, because decoding itself belongs to the caller (10-02)"
  - "Tooltip position is fixed when the hovered text changes (cell change), per the UI-SPEC rule that DOM writes happen only when the hovered cell changes"
  - "focusRegion is applied once per nonce and waits for an open slide; a mount with an already-set region fits as soon as the slide is open"

patterns-established:
  - "Size and rotation guards skip the heatmap draw with a visible HUD note and keep the caption on screen"
  - "Outline pass structure: all dark underlays first, then rings, then labels, bounded to MAX_OUTLINES = 36"

requirements-completed: [XAI-03]

duration: 9min
completed: 2026-10-19
status: complete

coverage:
  - id: D1
    description: "Heatmap prop draws one smoothing-free 9-argument sub-rectangle at the given opacity into the overlay canvas, before grid and ROI, never as an OSD DOM overlay"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#draws heatmap sub-rect with smoothing off and globalAlpha"
        status: pass
    human_judgment: false
  - id: D2
    description: "R-19 caption (plus layer chip and synthetic badge) shown on the HUD whenever heatmap is set, absent otherwise"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#heatmap caption shown whenever heatmap is set, absent otherwise"
        status: pass
    human_judgment: false
  - id: D3
    description: "Rotated view, size mismatch and undrawable image skip the heatmap with a HUD note (loading and empty states draw nothing)"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#rotated or mismatched heatmap is skipped with a HUD note"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#an image that throws on drawImage draws nothing and shows the image error"
        status: pass
    human_judgment: false
  - id: D4
    description: "Top-k dual-ring outlines, focused ring and rank labels, bounded and device-pixel snapped"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#outlines draw dual rings and a rank label"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#outlines draw at most k + 4 rects and snap to device pixels"
        status: pass
    human_judgment: false
  - id: D5
    description: "focusRegion nonce fits the viewport to the 4x expanded slide-clamped rect, immediately under reduced motion"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#focusRegion nonce triggers fitBounds(expanded)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#focusRegion near the slide edge is clamped and honours reduced motion"
        status: pass
    human_judgment: false
  - id: D6
    description: "Hover tooltip for drawn cells only, rAF throttled, flips inside the container, no aria-live"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#hover over drawn cell shows tooltip with rank and attention"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#tooltip flips left and up near the container edge"
        status: pass
    human_judgment: false
  - id: D7
    description: "Heatmap aligns with level-0 patch coordinates on a real TCGA prediction, and outlines read over both viridis ends and tissue (D-55 UAT screenshots at 3 zoom levels)"
    requirement: XAI-03
    verification: []
    human_judgment: true
    rationale: "Visual alignment and ring contrast on real tissue are a backstop truth confirmed by the D-55 UAT screenshots; jsdom cannot judge pixels, and the real top-1 cell-colour test belongs to the closure plans"

---

# Phase 10 Plan 16: Viewer heatmap layer Summary

**WSIViewer draws the server-rendered 1 px/cell heatmap as one smoothing-free sub-rectangle drawImage with the R-19 "association, not localisation" caption pinned to the HUD, plus dual-ring top-k outlines, focus-to-patch fitBounds and an rAF-throttled hover tooltip.**

## Performance

- **Duration:** about 9 min
- **Started:** 2026-10-19T12:15:00Z (approximate; the start timestamp was not captured at spawn)
- **Completed:** 2026-10-19T12:24:00Z
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 3

## Accomplishments

- The heatmap is painted into the existing overlay canvas first in the order heatmap, patch grid, outlines, ROI. It is one `drawImage(image, sx, sy, sw, sh, dx, dy, dw, dh)` of the `visibleCellRect` sub-rectangle with `imageSmoothingEnabled = false` and `globalAlpha = opacity`, with no gradients, filters, shadows, `getImageData` or per-cell loops. It is never an OSD DOM overlay (acceptance grep returns 0).
- R-19: `caption` is a required string on the `heatmap` prop, so `tsc` enforces it at the call site. The HUD shows the layer chip and `data-testid="heatmap-caption"` whenever `heatmap` is non-null, independent of the right-column tab, and `heatmap-synthetic-watermark` for synthetic heatmaps.
- Guards: a rotated view (`viewer.heatmap_rotated`), a size mismatch (`viewer.heatmap_size_mismatch`, `console.warn` once per episode) and a throwing image source (`heatmap.image_error`) skip the draw and show `viewer-heatmap-note`; the caption stays visible.
- Outlines: at most 36 (k + 4) rects in two passes, black 4 px then white 1.5 px; the focused rect gets black 6 px, accent 3 px and a dashed `[4, 3]` white ring 4 px outside; edges snapped with `Math.round(v * dpr) / dpr`; rank pill labels only on rects at least 24 px wide, clamped inside the canvas.
- Focus: a new `focusRegion.nonce` calls `viewport.fitBounds` on `expandRect(r, 4, slide)` converted with `imageToViewportRectangle`, immediately under `prefers-reduced-motion` (feature-detected `matchMedia`).
- Hover: a native `pointermove` listener on the container, active only in navigate mode with a drawn heatmap and no pressed button, resolves once per animation frame, shows `heatmap-tooltip` (no `aria-live`) only for cells the caller's `heatmapTooltip` returns text for, rewrites the DOM only when the text changes, and flips left/up within 160 x 48 px of the container edge.
- CSS: HUD wraps within `max-width: 70%`; new `.wsi-viewer__caption-chip`, `__caption`, `__badge--synthetic`, `__note` and `__tooltip` classes.

## Task Commits

1. **Task 1 (tracer): heatmap draw and HUD caption** - `8ebc665` (feat)
2. **Task 2 RED: failing tests for outlines, focus and hover** - `af9bd3e` (test)
3. **Task 2 GREEN: outlines, focus-to-patch fit, hover tooltip** - `17ae24a` (feat)

**Plan metadata:** committed separately (docs: complete plan)

**Tracer gate:** ran in autonomous form per the user decision of 2026-10-19. After committing Task 1 its own `<verify>` (`npx vitest run src/features/wsi-viewer && npx tsc --noEmit`) was re-run end to end and passed (34 tests, tsc clean): "Tracer verified end-to-end - expanding". No checkpoint was returned.

## Files Created/Modified

- `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` - heatmap layer, outlines, focus effect, hover tooltip, HUD caption and notes; exports `ViewerHeatmap`, `ViewerHighlight`, `ViewerFocusRegion`
- `src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx` - 11 new tests (4 heatmap layer, 7 outlines/focus/hover); mock gains a controllable `getRotation`
- `src/frontend/src/styles/global.css` - HUD wrap and max-width, chip, caption, synthetic badge, note and tooltip styles

## Decisions Made

- **Two additive heatmap prop fields:** `legend?: string[]` (gradient stops for the 24 x 8 chip, viridis fallback) and `syntheticLabel?: string` (text of the synthetic badge). The D-24 shape has no place for either, the UI-SPEC HUD needs both, and the viewer owns no user-visible strings, so the caller (10-02) passes the localized text.
- **`heatmap.image_error` in the viewer:** the image arrives already decoded (a `CanvasImageSource`), so the true decode failure is handled by the caller. The viewer additionally catches a `drawImage` throw (broken or detached source), draws nothing and shows the same message, which makes the plan's "[UI E13 error]" truth hold at this layer.
- **Tooltip position follows the cell, not the pointer:** the UI-SPEC says DOM text changes only when the hovered cell changes and the cost contract forbids DOM writes otherwise, so the tooltip stays where the cell was entered.
- **Hover requires a drawn heatmap:** a ref set by the draw function suppresses the tooltip when the heatmap is hidden by a rotation or size guard.

## Deviations from Plan

None - plan executed exactly as written. (The two extra heatmap fields and the `drawImage` try/catch are the plan's own stated additions or fall within its listed truths; they are recorded under Decisions Made.)

**Total deviations:** 0
**Impact on plan:** none.

## Issues Encountered

- Two test-authoring slips fixed before commit: the flip test initially used a constant tooltip text (so the by-design "update only on text change" rule kept the first position), and two tsc errors in the new tests (`at()` on a pre-ES2022 lib, a spread into `strokeRect`). No production behaviour changed for any of them.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was introduced.

## Next Phase Readiness

- 10-02 can wire `heatmap` (with `caption` from the `heatmap_caption` safety text, `legend`, `syntheticLabel`), `highlights`, `focusRegion` (bump `nonce` per "Show in viewer" click) and `heatmapTooltip` (built on `hoverHit` and `formatHover` from `heatmapLayer.ts`) from the Screening state. It must pass a decoded image whose natural size equals `grid.cols x grid.rows`, and must reset `focusRegion` when the slide changes.
- Backstop truths (real TCGA alignment, ring contrast over both viridis ends) remain for the D-55 UAT screenshots at 3 zoom levels and the real top-1 cell-colour test in the closure plans; they cannot be confirmed in jsdom.
- Per-frame cost contract (success criterion 2 at DPR 2) is for 10-30 to measure; this plan only guarantees one `drawImage`, at most 36 outline rects, and a lazily cached single `getBounds(true)` read per frame.

## Self-Check: PASSED

- Modified files exist: WSIViewer.tsx, WSIViewer.test.tsx, global.css (FOUND).
- Commits exist: 8ebc665, af9bd3e, 17ae24a (FOUND).
- Acceptance greps: `data-testid="heatmap-caption"` 1, `addOverlay(...heatmap` 0, `data-testid="heatmap-tooltip"` 1, `aria-live` 0, `fitBounds` 1.
- Plan verification: `npx vitest run` 107 passed (7 files), `npx tsc --noEmit` exit 0, `npx vite build` exit 0.
- TDD gate: `test(10-16)` RED commit precedes the `feat(10-16)` GREEN commit.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
