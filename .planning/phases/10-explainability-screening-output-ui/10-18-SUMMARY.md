---
phase: 10-explainability-screening-output-ui
plan: 18
subsystem: ui
tags: [react-hooks, state-matrix, heatmap-state, honest-ui, vitest]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-15 typed API client (fetchScreening/fetchModelCard/fetchAttentionSummary/fetchAttentionCells/fetchAboutData/heatmapPngUrl, ApiError) and safety-texts hook; 10-08 heatmapLayer geometry (buildCellLookup, hoverHit, formatHover); 10-07 i18n (useT, useLang, MessageKey)"
provides:
  - "AnalysisSelection, ScreeningView, ScreeningStateName, SCREENING_STATE_PRECEDENCE and the pure deriveScreeningState (every D-36 row)"
  - "useScreening, useModelCard, useAttentionSummary, useAboutData on one shared cancelled-flag keyed fetch hook"
  - "useHeatmap: heatmap UI state machine (off by default, reset per inference, PNG decode and cells only while enabled, tooltip, top-k highlights)"
affects: [10-22, 10-24, 10-25, 10-02, screening-tab, wsi-viewer]

actuals:
  tokens: 14000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Keyed cancelled-flag fetch hook: returns data only for the current key, never the previous language or inference"
    - "State reset during render (not in an effect) so a stale enabled flag never reaches an effect for the new inference"
    - "Pure state-matrix function with a precedence-walk test"

key-files:
  created:
    - src/frontend/src/features/screening/screeningState.ts
    - src/frontend/src/features/screening/screeningState.test.ts
    - src/frontend/src/features/screening/useKeyedResource.ts
    - src/frontend/src/features/screening/useScreening.ts
    - src/frontend/src/features/screening/useScreening.test.tsx
    - src/frontend/src/features/screening/useModelCard.ts
    - src/frontend/src/features/screening/useAttentionSummary.ts
    - src/frontend/src/features/screening/useAboutData.ts
    - src/frontend/src/features/screening/useHeatmap.ts
    - src/frontend/src/features/screening/useHeatmap.test.ts
  modified: []

key-decisions:
  - "A result whose screening response has not arrived (or belongs to another inference) is the loading row, placed after no_inference and before screening_error, so the earlier rows keep explaining why there is no fresh result"
  - "Texts pending -> loading, then loadError -> load_error, then status null -> loading, within D-36 rank 3"
  - "Non-404 model-card failures map to cardStatus invalid (cannot be trusted), only 404 to missing"
  - "useHeatmap highlights come from summary.top_k and depend only on showOutlines (as specified), not on enabled; the viewer must draw them together with the heatmap or for an explicit focus"

patterns-established:
  - "Every non-ready Screening row has heatmap hidden, synthetic false and a reasonKey; tested for each row with a synthetic screening in hand"
  - "Contribution layers send norm rank in the PNG URL because the backend ignores norm for them"

requirements-completed: [XAI-04, XAI-03]

coverage:
  - id: D1
    description: "deriveScreeningState maps selection and request outcomes onto exactly one D-36 row with the documented precedence; every non-ready row hides output"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/screeningState.test.ts (40 tests: one per D-36 row, precedence walk, P6 invariant per non-ready row)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Screening, model-card, attention-summary and about-data hooks fetch only for valid keys, refetch screening on language change and drop late responses"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/useScreening.test.tsx (7 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "useHeatmap is off by default, resets enabled and layer on inference change, decodes the PNG and loads cells only while enabled, and offers a tooltip only for drawn cells"
    requirement: XAI-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/useHeatmap.test.ts (11 tests)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Rendered wording of the state rows and the real viewer overlay are not part of this plan (hooks and pure state only); the components render ScreeningView in 10-22, 10-24, 10-25"
    verification: []
    human_judgment: true
    rationale: "No UI is rendered by this plan; whether the rows read honestly on screen is judged where the components land."

duration: 7min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 18: Screening state matrix and data hooks Summary

**Pure `deriveScreeningState` covering every D-36 row with a pinned precedence, four language-aware data hooks on one cancelled-flag keyed fetch, and a `useHeatmap` state machine that is off by default and resets per inference.**

## Performance

- **Duration:** 7 min
- **Started:** 2026-10-19T12:38:30Z
- **Completed:** 2026-10-19T12:45:00Z
- **Tasks:** 3 (1 tracer, 2 tdd)
- **Files created:** 10 (no existing file modified)

## Accomplishments

- `deriveScreeningState` returns `ScreeningView {state, synthetic, heatmap, cardStatus, reasonKey, heatmapReason, extractFirst, step}` with the D-36 order texts_unavailable > no_slide > loading/load_error > stale > no_patch_data > no_model > inference_running > no_inference > screening_error > ready. A 409 `stale_inference` from screening or summary is `stale`, any other screening failure is `screening_error`, a 409 `heatmap_unavailable` keeps `ready` with `heatmap: "unavailable"` and the reason, card 404 is `missing` and 409 `invalid`.
- 40 vitest cases pin it: one per row (including both loading variants, queued and running, extractFirst, real not-evaluated, evaluated, card missing and invalid, heatmap unavailable), a precedence walk that holds the conditions from each position onward, and an invariant test that every non-ready row has `heatmap !== "shown"`, `synthetic === false` and a `reasonKey` even with a synthetic screening in hand. A mutation check (disabling the no_patch_data branch) failed 3 tests.
- `useScreening(inferenceId, lang)`, `useModelCard`, `useAttentionSummary`, `useAboutData` share `useKeyedResource`: no request without a valid key, no polling, late responses dropped, and a response for another language or inference is never returned (it reports `loading`). 7 tests cover this.
- `useHeatmap(inferenceId, summary)`: default `{enabled:false, layer:"attention", norm:"rank", topPct:100, opacity:0.5, showOutlines:true}`; resets `enabled` and `layer` (keeping opacity and the other display choices) during render when the inference changes; creates one `Image`, decodes it (onload fallback when `decode` is absent) and loads cells only while enabled; tooltip via `buildCellLookup` + `hoverHit` + `formatHover` only for drawn cells (`rank <= ceil(n*topPct/100)`); `highlights` from `summary.top_k` with a `setFocused(rank)` flag. 11 tests.

## Task Commits

1. **Task 1 (tracer): ready and stale derive, screening hook** - `e7606b1` (feat)
2. **Task 2: every D-36 row as a test, card/summary/about hooks** - `de3ba7a` (feat)
3. **Task 3 RED: failing useHeatmap tests** - `c19ec51` (test)
4. **Task 3 GREEN: useHeatmap state machine** - `2fbd9b3` (feat)

**Plan metadata:** recorded in the docs commit that follows this file.

**Tracer gate:** ran in autonomous form per the user decision of 2026-10-19. After `e7606b1` the tracer `<verify>` (`vitest run src/features/screening && tsc --noEmit`) was re-run end-to-end and passed (3/3 tests, tsc 0), logged `Tracer verified end-to-end - expanding`; no checkpoint was returned.

## Files Created/Modified

- `src/frontend/src/features/screening/screeningState.ts` - AnalysisSelection, ScreeningView, precedence constant, `deriveScreeningState`, `jobStepLabel`
- `src/frontend/src/features/screening/screeningState.test.ts` - 40 cases
- `src/frontend/src/features/screening/useKeyedResource.ts` - shared cancelled-flag keyed fetch hook
- `src/frontend/src/features/screening/useScreening.ts`, `useModelCard.ts`, `useAttentionSummary.ts`, `useAboutData.ts` - data hooks
- `src/frontend/src/features/screening/useScreening.test.tsx` - hook behaviour tests
- `src/frontend/src/features/screening/useHeatmap.ts`, `useHeatmap.test.ts` - heatmap state machine and its 11 tests

## Decisions Made

- The "result exists but screening pending" loading row sits between `no_inference` and `screening_error` instead of at rank 3. At rank 3 it would hide `inference_running`/`stale` behind a spinner while a re-run is in progress. The row still shows no output.
- `deriveScreeningState` compares `screening.inference_id` with the selected result's id, so a screening payload left over from another inference is treated as pending, not shown.
- `step` for `inference_running` is `"<stage> <done>/<total>"` (or the job status when neither exists); the `{step}` variable name follows UI-SPEC erratum E-1.
- Highlights depend on `showOutlines` only, as the plan states. They carry attention rank data without the heatmap being on, so the viewer plan must draw them together with a non-null heatmap or for an explicit gallery focus.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking/structure] Added `useKeyedResource.ts` and `useScreening.test.tsx`, not in `files_modified`**
- **Found during:** Task 1
- **Issue:** Four hooks had to follow the same cancelled-flag effect with a "never show the previous key's data" guarantee; duplicating it four times invites divergence. The truth about language refetch and no fetch without a valid id also needed a test home that the plan's two test files do not give.
- **Fix:** One shared helper plus one hook test file.
- **Files modified:** `useKeyedResource.ts`, `useScreening.test.tsx` (new)
- **Verification:** 7 hook tests pass
- **Committed in:** `e7606b1`, `de3ba7a`

**2. [Process] Task 2 RED phase not demonstrable**
- **Found during:** Task 2
- **Issue:** Task 1's action already required the complete D-36 precedence in `deriveScreeningState`, so the Task 2 row tests passed on first run (RED fail-fast rule). The tests are characterization tests of the committed matrix, not a failing-first cycle. I verified they bite by mutating the `no_patch_data` branch (3 tests failed) and restoring it. Task 3 followed a true RED then GREEN with separate commits.
- **Committed in:** `de3ba7a`

---

**Total deviations:** 2 (1 structural addition, 1 process note)
**Impact on plan:** No scope creep; the extras serve the plan's own truths.

## Issues Encountered

None. One React `act` warning in the `Image.decode`-absent test was fixed by flushing the mocked cells response inside `act`.

## Known Stubs

None. The hooks and the pure function are fully wired to the real api client; no component renders them yet (10-22/10-24/10-25 and 10-02 do).

## Threat Flags

None. No new endpoint, auth path or file access; mitigations T-10-18-01 (precedence plus per-row tests, non-ready rows hide output), T-10-18-02 (default off, reset test) and T-10-18-03 (load only while enabled, cancelled flags) are implemented and tested.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 10-22/10-24/10-25 can render `ScreeningView`; 10-02 wires `AnalysisPanel.onSelectionChange` into `AnalysisSelection` and calls `deriveScreeningState` with the hook outputs.
- For the EN `no_model` row the component should show `status.model_unavailable_message` verbatim (D-36); the view only carries `reasonKey`.
- Verification run: `npx vitest run` (10 files, 165 tests), `npx tsc --noEmit` and `npx vite build` all pass.

## Self-Check: PASSED

All ten created files exist and commits `e7606b1`, `de3ba7a`, `c19ec51`, `2fbd9b3` are present in `git log`.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
