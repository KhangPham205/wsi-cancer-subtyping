---
phase: 10-explainability-screening-output-ui
plan: 34
subsystem: frontend
tags: [gap-closure, frontend, honesty, stale-selection, react, r-19, xai-04]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-VERIFICATION gap 3 (CR-FE-01) and 10-REVIEW WR-FS-01"
provides:
  - "AnalysisPanel statusForSlide: every derived value, render branch, polling flag and the lifted report read a status that belongs to the current slide"
  - "App payload check: a reported selection is used only when its status is null or status.slide_id equals the selected slide"
  - "App-level slide-switch regression test with the real AnalysisPanel"
  - "OverviewThumbs renders no heatmap image without the heatmap_caption safety text"
affects: [10-39 (full Playwright run, requirement statuses XAI-04)]

actuals:
  tokens: 7700
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Derive from a slide-consistent view (statusForSlide) instead of trusting async state across a key change"
    - "Defence in depth: producer derives per slide, consumer re-checks the payload slide id"

key-files:
  created:
    - src/frontend/src/App.slideSwitch.test.tsx
  modified:
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/App.tsx
    - src/frontend/src/features/screening/OverviewThumbs.tsx
    - src/frontend/src/features/screening/fixtures.ts
    - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
    - src/frontend/src/App.test.tsx
    - src/frontend/src/features/screening/OverviewThumbs.test.tsx

key-decisions:
  - "statusForSlide is a plain derived const (status.slide_id === slideId, else null) rather than clearing status in render; setStatus and the fetch effect are unchanged"
  - "Tracer gate in this interactive config was satisfied by re-running the tracer verify after the commit (as 10-33 did) instead of a human-verify stop: the verify is a fully automated vitest run and parallelization.skip_checkpoints is true"

requirements-completed: [XAI-04]

duration: 9 min
completed: 2026-10-20
status: complete

coverage:
  - id: D1
    description: "After slide A is ready with the heatmap on, selecting slide B never commits a render with screening-output or screening-headline and never passes a heatmap or highlights to the viewer before B's own status arrives"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/frontend/src/App.slideSwitch.test.tsx#slide A's output never renders for slide B"
        status: pass
    human_judgment: false
  - id: D2
    description: "AnalysisPanel never reports a selection pairing slide B with slide A's status (switch, A -> B -> A, polling of the old slide stops)"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#reported selections stay slide-consistent across a slide switch (CR-FE-01)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#A -> B -> A: a report carries A's status only after A's refetch resolves (adjacency)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#switching away from a slide with an active job stops polling that slide"
        status: pass
    human_judgment: false
  - id: D3
    description: "App ignores a reported selection whose status.slide_id differs from the selected slide, and shows no_slide / loading rows in the empty cases"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/App.test.tsx#a reported selection whose status belongs to another slide renders no output and no heatmap (CR-FE-01)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/App.slideSwitch.test.tsx#with no slide selected the Screening tab shows no_slide and the viewer gets no heatmap"
        status: pass
    human_judgment: false
  - id: D4
    description: "OverviewThumbs shows no heatmap image without heatmap_caption (unavailable box with screening.texts_unavailable); with the caption the E7 layout is unchanged"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/OverviewThumbs.test.tsx#renders no heatmap image without the heatmap_caption safety text (WR-FS-01, R-19)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/OverviewThumbs.test.tsx#puts the association caption directly under the heatmap image"
        status: pass
    human_judgment: false
---

# Phase 10 Plan 34: Slide-switch honesty and OverviewThumbs caption gate Summary

**A slide switch can no longer show slide A's prediction, confidence or heatmap under slide B: AnalysisPanel derives everything from a per-slide `statusForSlide`, App re-checks the payload's slide id, and OverviewThumbs draws no heatmap pixels without their caption.**

## Performance

- **Duration:** 9 min
- **Started:** 2026-10-19T19:10:00Z (approximate; start time was not captured at spawn)
- **Completed:** 2026-10-19T19:19:25Z
- **Tasks:** 3
- **Files modified:** 8 (1 created, 7 modified)

## Accomplishments

- Closed CR-FE-01 at the producer: in the commit where `slideId` changes, `status` still holds A's payload until the reset effect runs. Every derived value (extractions, models, encoders, caches, jobs, result, polling flag, render branches) and the `onSelectionChange` report now read `statusForSlide`, which is null unless `status.slide_id === slideId`.
- Added the consumer guard in App: a reported selection is used only when `reportedSelection.slideId === selectedId` and its status is null or has `slide_id === selectedId`; otherwise `emptySelection(selectedId)`.
- Pinned it with an App-level test using the real AnalysisPanel (MutationObserver over `screening-output` / `screening-headline`, every recorded viewer props object after the click), plus unit tests for the empty, ordering and adjacency edges.
- WR-FS-01: OverviewThumbs builds the heatmap URL only when `heatmap_caption` is present and non-empty; otherwise the slot shows the unavailable box with `screening.texts_unavailable` and the original stays.

## RED evidence

- Task 1: the AnalysisPanel unit test failed before the fix (a report carried slide_a's status with slideId slide_b). The App-level test also failed before the fix: jsdom did reproduce the race (the MutationObserver recorded a screening-output node added during the switch). Both pass after the fix.
- Task 2: the edge tests are regression pins on top of the fix. The App.test mismatch test was verified to depend on the payload check: with the guard condition temporarily removed it fails, with it restored it passes (the control case renders `screening-output`).
- Task 3: both new OverviewThumbs tests (missing/null caption, empty caption) failed before the change.

## Task Commits

1. **Task 1 (tracer): statusForSlide + App payload check, RED tests** - `0b75be8` (feat)
2. **Task 2: A -> B -> A, polling stop, no-slide, mismatched-report edges** - `5de17bc` (test)
3. **Task 3: OverviewThumbs caption gate** - `51ef941` (fix)

**Plan metadata:** recorded in the docs commit that follows this summary.

Tracer gate: the tracer `<verify>` (`vitest run src/App.slideSwitch.test.tsx src/App.test.tsx src/features/analysis`, 36 passed) was re-run after the tracer commit and passed before any expansion task.

## Files Created/Modified

- `src/frontend/src/App.slideSwitch.test.tsx` - new App-level regression with the real AnalysisPanel (2 tests)
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - `statusForSlide` and its use everywhere `status` was read
- `src/frontend/src/App.tsx` - payload check on the reported selection; updated emptySelection comment
- `src/frontend/src/features/screening/OverviewThumbs.tsx` - no heatmap image without the caption
- `src/frontend/src/features/screening/fixtures.ts` - `analysisStatus` is now exported (the plan listed it as an existing fixture export)
- Test files: `AnalysisPanel.test.tsx` (+3), `App.test.tsx` (+2), `OverviewThumbs.test.tsx` (+2)

## Decisions Made

- `statusForSlide` is a derived const and `setStatus`/the fetch effect are untouched, as planned; the reset effect still clears state after the commit.
- Interactive-mode tracer checkpoint replaced by an automated re-run of the tracer verify (see key-decisions); same treatment as 10-33.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Exported `analysisStatus` from fixtures.ts**
- **Found during:** Task 1
- **Issue:** the plan's interface list names `analysisStatus(overrides?)` as a fixtures export, but it was a module-private function; the new tests need it.
- **Fix:** added `export` (one word).
- **Files modified:** src/frontend/src/features/screening/fixtures.ts
- **Committed in:** 0b75be8

**2. [Plan adaptation] Deselect test replaced by a no-selection test**
- **Found during:** Task 2
- **Issue:** the slide browser has no way to deselect a slide (`onSelect` only gets a slide id), so "deselect after A was ready" is not reachable through the UI.
- **Fix:** the "selecting none" half of the behaviour is covered by rendering with no slide selected (no_slide row, no heatmap, empty highlights).
- **Committed in:** 5de17bc

---

**Total deviations:** 1 auto-fixed (1 blocking) and 1 plan adaptation.
**Impact on plan:** none on the production code; no scope creep.

## Issues Encountered

- A first regex replacement turned the report object's `status,` shorthand into `statusForSlide,`; the failing tests caught it and it is `status: statusForSlide` now (fixed before the first commit).
- Residual, not changed: `loadError` is a single value cleared by the reset effect, so for the one commit in which `slideId` changes the report can carry slide A's load error with status null (a D-36 load_error row for one render, never a prediction or heatmap). Out of scope for XAI-04 payload honesty; left as is.

## Verification

- `npx vitest run`: 21 files, 337 passed (was 328 in 20 files).
- `npx tsc --noEmit`: clean.
- `npx vite build`: succeeds.
- Acceptance greps: `statusForSlide` appears 20 times in AnalysisPanel.tsx (need at least 10); `status.slide_id === selectedId` appears once in App.tsx.
- Playwright was not run: 10-35 shares the wave and the harness uses fixed ports (8000, 8001, 4173, 4174) without a port check (WR-FE-04); the full Playwright run is in 10-39.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Threat Flags

None - no new network endpoints, auth paths or trust-boundary schema changes; the changes tighten the existing analysis-status -> selection boundary (T-10-34-01) and the safety-texts -> Overview surface (T-10-34-02).

## Next Phase Readiness

Gap 3 and WR-FS-01 are closed in code and unit/jsdom tests. XAI-04 status re-confirmation and the Playwright run belong to 10-39.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-20*

## Self-Check: PASSED

- FOUND: src/frontend/src/App.slideSwitch.test.tsx
- FOUND commits: 0b75be8, 5de17bc, 51ef941
