---
phase: 10-explainability-screening-output-ui
plan: 25
subsystem: ui
tags: [react, heatmap-controls, gallery, overview, legend, r-19, i18n]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "useHeatmap / HeatmapController and useAttentionSummary (10-18), AttentionSummary, patchImageUrl, overviewUrl and safetyText (10-15), the compact Tabs variant with testIdPrefix (10-19), formatPercent / formatInteger and the heatmap.* / gallery.* / overview.* catalogue keys (10-07), UnverifiedMark and the screening fixtures / CSS (10-22, 10-24)"
provides:
  - "HeatmapControls({summary, heatmap, unavailableReason, texts}): switch (default off), layer / scale / opacity / top-% / outlines controls, nine-stop legend, concentration stats line, near-uniform note, heatmap_note / contribution_note caption, loading and error lines, and the single unavailable box"
  - "TopPatchGallery({summary, inferenceId, onShowInViewer, focusedRank, texts}): up to 8 lazy 128px tiles, always-rendered collapsed least-attended details, compact per-class contribution tabs, gallery_note caption, per-tile image fallback"
  - "OverviewThumbs({inferenceId, heatmapAvailable, params, texts}): original + heatmap overview pair at max_size 512 with the heatmap_caption directly under the heatmap image"
  - "attentionSummaryFor, heatmapStub, VIRIDIS_STOPS and PUOR_STOPS test fixtures"
affects: [10-26 ScreeningTab host (mounts all three and wires onShowInViewer to the viewer focus region), Phase 15 UI-05 (VI review of the shown safety captions), Phase 14 (reuses the heatmap and gallery captions)]

actuals:
  tokens: 16000
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Legend colours from the backend summary are filtered to plain hex / rgb() before they reach a style attribute"
    - "Image URLs are built only through patchImageUrl / overviewUrl inside try/catch; an unbuildable URL shows the unavailable box instead of throwing"
    - "Tile identity is section + rank (top, least, contribution:<class>) so the same rank in two lists never shares a test id or a current mark"
    - "Controlled-or-uncontrolled current tile: a parent-supplied focusedRank wins for the most-attended list, otherwise the gallery tracks the last click and drops it on an inference change"

key-files:
  created:
    - src/frontend/src/features/screening/HeatmapControls.tsx
    - src/frontend/src/features/screening/HeatmapControls.test.tsx
    - src/frontend/src/features/screening/TopPatchGallery.tsx
    - src/frontend/src/features/screening/TopPatchGallery.test.tsx
    - src/frontend/src/features/screening/OverviewThumbs.tsx
    - src/frontend/src/features/screening/OverviewThumbs.test.tsx
  modified:
    - src/frontend/src/features/screening/fixtures.ts
    - src/frontend/src/styles/screening.css

key-decisions:
  - "Gallery overlap note appears when patch_count <= top_k.length + bottom_k.length, exactly as D-40 / UI-SPEC state it, not only on a proven patch overlap; the note text says tiles 'can also appear'"
  - "The gallery grid carries test id gallery and the section carries gallery-section; least and contribution tiles use gallery-least-tile-<rank> and gallery-contribution-<class>-tile-<rank> so ids stay unique"
  - "The heatmap overview asks for norm=rank on a contribution layer, mirroring useHeatmap (the backend ignores the scale there)"
  - "OverviewThumbs puts the Original / Heatmap labels above the images so the safety caption is the element directly under the heatmap image and the two columns stay aligned"
  - "A missing heatmap_note / gallery_note / heatmap_caption renders the screening.texts_unavailable catalogue line instead of an empty caption"

patterns-established:
  - "heatmap-* / gallery-* / overview-* test ids on every row"

requirements-completed: [XAI-03, XAI-04, XAI-02]

coverage:
  - id: D1
    description: "HeatmapControls: default-off switch, layer select with contribution options only when available (norm disabled and explained for them), opacity / top-% / layer / scale / outlines callbacks, opacity readout and aria-valuetext as a percentage"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/HeatmapControls.test.tsx#HeatmapControls"
        status: pass
    human_judgment: false
  - id: D2
    description: "Legend gradient from the nine stops (viridis and PuOr with direction labels), concentration stats via formatInteger / formatPercent, near-uniform note, and the heatmap_note / contribution_note caption containing 'association, not'"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/HeatmapControls.test.tsx#draws the legend / captions the heatmap"
        status: pass
    human_judgment: false
  - id: D3
    description: "Heatmap unavailable replaces the controls with one box and reason; aria-busy plus a status line while the PNG decodes; retry hint on a PNG error"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/HeatmapControls.test.tsx#replaces the whole control set / marks the switch busy / shows the retry hint"
        status: pass
    human_judgment: false
  - id: D4
    description: "TopPatchGallery: 8 lazy 128px tiles with rank alt text, rank / rank_pct / coordinates, Show in viewer emitting the patch rectangle with a current-tile mark, collapsed least-attended details, contribution tabs only when contribution_top exists, gallery_note caption, N = 1 and overlap note, image-error fallback"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/TopPatchGallery.test.tsx#TopPatchGallery"
        status: pass
    human_judgment: false
  - id: D5
    description: "OverviewThumbs: both variants at max_size 512, heatmap_caption directly under the heatmap image, unavailable slot and per-image error fallback, reserved aspect ratio"
    requirement: XAI-02
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/OverviewThumbs.test.tsx#OverviewThumbs"
        status: pass
      - kind: integration
        ref: "cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build"
        status: pass
    human_judgment: false
  - id: D6
    description: "Visual quality of the three components in the real 380px right column (switch look, legend, tile grid at 2 and 4 columns, long VI labels, aspect-ratio stability) when mounted in the Screening tab"
    verification: []
    human_judgment: true
    rationale: "jsdom does not lay out CSS; the components are not mounted in the app until plan 10-26, so spacing, wrapping and layout shift are only judgeable in a real browser (covered by the Phase 10 E2E / UAT)"

duration: 7min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 25: Heatmap controls, patch gallery and overview thumbnails Summary

**Three Screening components, each carrying its "association, not localisation" safety caption: HeatmapControls (default-off switch, layer / scale / opacity / top-% / outlines, nine-stop legend, concentration stats, near-uniform note), TopPatchGallery (8 lazy tiles, always-present least-attended row, per-class contribution tabs) and OverviewThumbs (original + heatmap pair with the heatmap_caption directly under the image).**

## Performance

- **Duration:** 7 min
- **Started:** 2026-10-19T14:02:42Z
- **Completed:** 2026-10-19T14:09:30Z
- **Tasks:** 3
- **Files modified:** 8 (6 created, 2 modified)

## Accomplishments

- HeatmapControls renders every D-39 element: the `role="switch"` toggle (off by default, no PNG requested by the component), a layer select offering contribution layers only when `has_class_contribution`, a scale select that is disabled and explained (`heatmap.norm_fixed_hint`, also as `title`) for contribution layers, an opacity range 0-1 step 0.05 whose readout and `aria-valuetext` are percentages, a top-% select 100/50/20/10 and an outlines checkbox. The legend is a CSS gradient of the summary's nine stops with low/high or "Supports {class}" / "Supports the other class" labels and the scale text; the stats line uses `formatInteger` / `formatPercent`; `heatmap_note` (or `contribution_note` with `class_a` / `class_b`) is the caption.
- TopPatchGallery shows up to 8 tiles (`loading="lazy"`, `patchImageUrl(..., 128)`, alt "Patch rank r of N") with rank, `rank_pct` via `formatPercent(rank_pct / 100, lang, 2)`, level-0 coordinates and a full-width "Show in viewer" that emits `{x, y, width, height}`; the last-sent tile is `aria-current="true"` with the accent border. The least-attended `<details data-testid="gallery-least">` is always present, with the overlap note when N <= k + bottom; compact contribution tabs appear only when `contribution_top` exists.
- OverviewThumbs shows the original and heatmap overview at `max_size=512` with the heatmap variant following the current heatmap parameters; `overview-heatmap-caption` (backend `heatmap_caption`) is the element directly under the heatmap image. Each image has its own error fallback, an unavailable heatmap leaves the original in place, and both boxes reserve the aspect ratio of the first loaded image.
- 34 new tests (13 + 12 + 9); the full frontend suite (281 tests), `tsc --noEmit` and `vite build` pass.

## Task Commits

Each task was committed atomically:

1. **Task 1 (tracer): HeatmapControls** - `25c186a` (feat; includes the shared `attentionSummaryFor` / `heatmapStub` fixtures)
2. **Task 2: TopPatchGallery** - `0ed7af3` (feat; tests and implementation in one commit, see Deviations)
3. **Task 3: OverviewThumbs** - `ba40dc0` (test, RED: import of the missing component failed) then `e9f4166` (feat, GREEN)

**Plan metadata:** recorded by the docs(10-25) commit that carries this file.

Tracer gate: ran in its AUTONOMOUS form per the user decision of 2026-10-19. After `25c186a` the tracer's own `<verify>` (HeatmapControls vitest file + `tsc --noEmit`) was re-run end-to-end, passed, and the run logged `⚡ Tracer verified end-to-end — expanding` before Task 2. No checkpoint was returned.

## Files Created/Modified

- `src/frontend/src/features/screening/HeatmapControls.tsx` - heatmap switch, selects, opacity, outlines, legend, stats, near-uniform note and caption, or the single unavailable box
- `src/frontend/src/features/screening/TopPatchGallery.tsx` - most-attended grid, least-attended details, contribution tabs, gallery_note caption, per-tile image fallback
- `src/frontend/src/features/screening/OverviewThumbs.tsx` - original + heatmap overview pair with the R-19 caption and fallbacks
- `src/frontend/src/features/screening/*.test.tsx` (three files) - 13, 12 and 9 tests
- `src/frontend/src/features/screening/fixtures.ts` - added `attentionSummaryFor`, `heatmapStub`, `VIRIDIS_STOPS`, `PUOR_STOPS`
- `src/frontend/src/styles/screening.css` - heatmap row / switch / legend, gallery grid and tile, overview pair rules

## Decisions Made

- The overlap note follows the spec condition `patch_count <= top_k.length + bottom_k.length` rather than a proven shared patch; its text only says tiles "can also appear" in the most-attended list, so it stays truthful.
- Gallery test ids: `gallery` is the main grid, `gallery-section` the section, and least / contribution tiles are `gallery-least-tile-<rank>` and `gallery-contribution-<class>-tile-<rank>` (the plan's `gallery-tile-<rank>` would otherwise repeat across lists).
- A contribution layer's heatmap overview requests `norm=rank`, as `useHeatmap` does for the PNG.
- OverviewThumbs labels sit above the images (UI-SPEC says "beneath") so the safety caption is directly under the heatmap image and both columns stay aligned; no plan truth fixes the label position.
- Legend stops are accepted only as `#hex` or plain `rgb()/rgba()` colours; anything else is dropped before a style is built.
- A missing safety text shows the `screening.texts_unavailable` line rather than an empty caption, so a caption is never silently absent.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Shared test fixtures added to fixtures.ts**
- **Found during:** Task 1 (HeatmapControls tests)
- **Issue:** All three test files need an `AttentionSummary` and a `HeatmapController`, and no fixture existed; `fixtures.ts` is not in the plan's `files_modified`.
- **Fix:** Added `attentionSummaryFor`, `heatmapStub`, `VIRIDIS_STOPS` and `PUOR_STOPS` to `fixtures.ts` (test-only, never imported by production code) rather than duplicating them in three tests.
- **Files modified:** `src/frontend/src/features/screening/fixtures.ts`
- **Verification:** all three test files and `tsc --noEmit` pass
- **Committed in:** `25c186a`

**2. [Rule 2 - Missing Critical] Legend colour allow-list and unbuildable-URL fallbacks**
- **Found during:** Tasks 1-3 (threat model T-10-25-02)
- **Issue:** Backend-provided legend stops would otherwise go straight into a `style`, and `patchImageUrl` / `overviewUrl` throw on a bad id or index.
- **Fix:** Stops are filtered to plain colours; URL builders run in try/catch and fall back to the unavailable box. Tests cover an injected stop and an invalid inference id.
- **Files modified:** `HeatmapControls.tsx`, `TopPatchGallery.tsx`, `OverviewThumbs.tsx` and their tests
- **Committed in:** `25c186a`, `0ed7af3`, `e9f4166`

**3. [Process] Task 2 tdd="true" committed tests and implementation together**
- **Found during:** Task 2
- **Issue:** The separate RED commit was skipped for TopPatchGallery (the test file was written first but the first run happened after the component existed). Task 3 followed the RED / GREEN commit sequence.
- **Impact:** None on behaviour; the plan is `type: execute`, so the plan-level TDD gate does not apply.

---

**Total deviations:** 3 (1 blocking, 1 missing critical, 1 process)
**Impact on plan:** No scope creep; the fixtures and guards are required for the planned tests and the T-10-25-02 mitigation.

## Issues Encountered

None.

## Known Stubs

None. The components are complete but unmounted: plan 10-26 mounts them in the Screening tab and wires `onShowInViewer` to the viewer focus region (intentional, planned).

## Threat Flags

None. All three trust-boundary threats of the plan are mitigated and tested: T-10-25-01 (caption on every surface plus least-attended row and near-uniform note), T-10-25-02 (URLs only from `patchImageUrl` / `overviewUrl`, legend colour allow-list), T-10-25-03 (`loading="lazy"`, size 128, overview max_size 512).

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was added.

## Next Phase Readiness

- 10-26 can mount `HeatmapControls`, `TopPatchGallery` and `OverviewThumbs` in the Screening tab: pass `useHeatmap`'s controller, the `AttentionSummary`, the `heatmap.reason` code from the screening payload as `unavailableReason`, and the safety texts. For a most-attended tile to show as current, pass `focusedRank` from the heatmap focus state; omit it to let the gallery track its own last click.
- No blockers.

## Self-Check: PASSED

All six created files and the four commits (`25c186a`, `0ed7af3`, `ba40dc0`, `e9f4166`) exist; `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build` passed; `grep -c 'role="switch"'` prints 1 and `grep -c 'data-testid="overview-heatmap-caption"'` prints 1.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
