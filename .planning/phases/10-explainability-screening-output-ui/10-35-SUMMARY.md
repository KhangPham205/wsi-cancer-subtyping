---
phase: 10-explainability-screening-output-ui
plan: 35
subsystem: frontend
tags: [gap-closure, frontend, viewer, canvas, outlines, sc1, cr-fe-02, xai-03]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-VERIFICATION gap 4 (CR-FE-02): clamped rank chips of off-screen outlines"
provides:
  - "WSIViewer draw(): top-k outlines whose device-pixel-snapped box does not intersect the canvas get neither strokes nor a rank label"
  - "Boundary tests: on/off-screen, edge-touching, 1 px overlap clamp, DPR 2 snapped-box precision, pill-intersection property"
  - "10-UI-SPEC Rank label row states the intersect-the-canvas rule"
affects: [10-37 (frame-time re-measure on this code), 10-38 (real-slide image re-capture, UI-SPEC E13), 10-39 (full Playwright run)]

actuals:
  tokens: 2800
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Filter on the snapped box that is stroked, so stroke and label decisions agree at any DPR"
    - "Strict-inequality visibility test: a box that only touches a canvas edge is not visible"

key-files:
  created: []
  modified:
    - src/frontend/src/features/wsi-viewer/WSIViewer.tsx
    - src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx
    - .planning/phases/10-explainability-screening-output-ui/10-UI-SPEC.md

key-decisions:
  - "Visibility is applied while building the boxes list (one filter feeding the underlay pass, the ring pass and the label loop) rather than as three separate checks, so the three passes can never disagree"
  - "Tracer gate in this interactive config was satisfied by re-running the tracer verify after the commit (as 10-33 and 10-34 did) instead of a human-verify stop: the verify is a fully automated vitest run and parallelization.skip_checkpoints is true"

requirements-completed: [XAI-03]

duration: 4 min
completed: 2026-10-20
status: complete

coverage:
  - id: D1
    description: "A top-k outline whose snapped box does not intersect the canvas gets neither its rank label nor its strokes; with one on-screen and one off-screen outline exactly one fillText call is made"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#off-screen outlines get no label and no rings (CR-FE-02)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Edge-touching boxes (right edge at 0, bottom edge at 0, left edge at cssW, top edge at cssH) are not visible; 1 px overlaps are visible with the label clamped inside the canvas"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#a box that only touches a canvas edge is not visible: no label, no stroke"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#a box overlapping the canvas by 1 px is visible and its label is clamped inside the canvas"
        status: pass
    human_judgment: false
  - id: D3
    description: "The visibility test runs on the snapped box at DPR 2 (raw right edge 0.2 snaps to 0 and is hidden, raw 0.3 snaps to 0.5 and is shown)"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#at DPR 2 the visibility test runs on the snapped box"
        status: pass
    human_judgment: false
  - id: D4
    description: "Every drawn rank-label pill intersects a stroked outline that intersects the canvas, and labels never outnumber on-canvas boxes (no ghost chips)"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx#every label pill sits on a stroked outline that intersects the canvas (no ghost chips)"
        status: pass
    human_judgment: false
  - id: D5
    description: "On the real V0 development slide the re-captured UAT images 07 and 10-14 show rank chips only on visible outlines"
    requirement: XAI-03
    verification: []
    human_judgment: true
    rationale: "Real-slide image re-capture and the user's review happen in 10-38 (UI-SPEC E13); this plan only covers synthetic jsdom tests"
---

# Phase 10 Plan 35: Off-screen outline ghost-chip fix Summary

**WSIViewer now draws top-k outline strokes and rank labels only for boxes whose device-pixel-snapped rect intersects the canvas (strict inequalities), so off-screen outlines no longer leave clamped ghost chips on the canvas edges; boundary, DPR 2 and pill-intersection tests pin the rule.**

## Performance

- **Duration:** 4 min
- **Started:** 2026-10-19T19:23:30Z (approximate; start time was not captured at spawn)
- **Completed:** 2026-10-19T19:28:00Z
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 3

## Accomplishments

- Closed CR-FE-02 (gap 4): in `draw()` a box is pushed into the `boxes` list only if `b.x + b.w > 0 && b.y + b.h > 0 && b.x < cssW && b.y < cssH` on the snapped coordinates. The same list feeds the underlay pass, the ring pass and the label loop, so stroke and label decisions cannot disagree. The `b.w < 24` skip, the clamp (now only reachable by partially visible boxes), `MAX_OUTLINES` and all stroke styles are unchanged.
- Pinned the boundary: edge-touching boxes get nothing, 1 px overlaps are labelled with the pill clamped to `x = 800 - 14` and `y = 600 - 19`, DPR 2 snapping decides visibility (raw right edge 0.2 hidden, 0.3 shown), and a 21-box row from x -100 to 900 yields 16 labels and 32 strokes with every pill on a stroked on-canvas box.
- Amended the "Rank label" row of the Viewer Canvas Contract in `10-UI-SPEC.md` with the rule (rects entirely outside get neither, edge-touching counts as outside, the clamp applies to partially visible rects, the test runs on the snapped rect).

## RED evidence

- Task 1: the new test "off-screen outlines get no label and no rings (CR-FE-02)" failed on the old code with `expected [ '1', '2' ] to deeply equal [ '1' ]` (the rank-2 label was clamped onto the right edge). It passes after the change.
- Task 2: the boundary tests are regression pins on top of the Task 1 fix. With the filter temporarily replaced by an unconditional push, 4 tests failed (the Task 1 test, edge-touching, DPR 2 and the pill-intersection property); the 1 px overlap test passes on both versions because the clamp existed before. The filter was restored and the suite re-run green.

## Task Commits

1. **Task 1 (tracer): off-screen outlines draw no strokes and no rank label** - `35a5d32` (fix)
2. **Task 2: edge-touching, 1 px overlap, DPR 2 and pill-intersection tests plus the UI-SPEC row** - `79b89de` (test)

**Plan metadata:** recorded in the docs commit that follows this summary.

Tracer gate: the tracer `<verify>` (`vitest run src/features/wsi-viewer`, 42 passed at the tracer commit) was re-run and passed before the expansion task, and again inside the later full-suite run.

## Files Created/Modified

- `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` - on-canvas filter while building the outline boxes (CR-FE-02 comment)
- `src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx` - `sizeOverlay` helper, 5 new tests (1 + a 4-test boundary describe); the two existing outline tests now size the canvas through the ResizeObserver
- `.planning/phases/10-explainability-screening-output-ui/10-UI-SPEC.md` - "Rank label" row of the Viewer Canvas Contract

## Decisions Made

- One filter at box-building time feeds all three passes instead of three separate checks.
- Interactive-mode tracer checkpoint replaced by an automated re-run of the tracer verify (same treatment as 10-33 and 10-34).

## Deviations from Plan

None - plan executed exactly as written. The existing outline tests ran with jsdom's 0 x 0 canvas size and were given the same 800 x 600 size through the ResizeObserver trigger pattern, as the task action prescribed; no assertion was weakened.

## Verification

- `npx vitest run`: 21 files, 342 passed (was 337 before this plan: 328 documented in AGENTS.md plus the 10-33/10-34 additions; this plan adds 5).
- `npx tsc --noEmit`: clean. `npx vite build`: built (the usual chunk-size warning only).
- `grep -c "CR-FE-02" WSIViewer.tsx` = 1 (acceptance: at least 1); `grep -c "intersect the canvas" 10-UI-SPEC.md` = 1 (acceptance: at least 1).
- Playwright was not run (10-34 ran in the same wave on fixed ports; 10-39 runs the full suite). The real-slide images are re-captured by 10-38 and the frame time re-measured by 10-37.

## Issues Encountered

None.

## Known Stubs

None.

## Threat Flags

None. T-10-35-01 (display integrity) is mitigated by the intersection filter and its tests; T-10-35-02 (frame budget) accepted, the filter only removes work.

## Next Phase Readiness

- Ready for the remaining gap-closure plans; 10-37 re-measures frame time on this code and 10-38 re-captures the real-slide UAT images (the plan's backstop truth).

## Self-Check: PASSED

- FOUND: src/frontend/src/features/wsi-viewer/WSIViewer.tsx, WSIViewer.test.tsx, 10-UI-SPEC.md (modified)
- FOUND commits: 35a5d32, 79b89de

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-20*
