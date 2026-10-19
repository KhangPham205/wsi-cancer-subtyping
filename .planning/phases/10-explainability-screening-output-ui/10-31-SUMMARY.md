---
phase: 10-explainability-screening-output-ui
plan: 31
subsystem: testing
tags: [playwright, e2e, state-matrix, heatmap-interaction, i18n, fault-injection]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-28 two-backend Playwright harness and fixture JSON; 10-02 Screening tab; 10-29 locale-aware chrome"
provides:
  - "screening.spec.ts: 17 seeded Chromium tests covering the ready row, every heatmap interaction, R-19 captions, EN/VI, Chromium Intl, every D-36 row but the two justified exceptions, evaluated card and the resizable column"
  - "Reusable spec helpers: fixture loader, openSeeded (slide + model + Screening tab), viewer calibration through the click readout, overlay getImageData"
affects: [10-30, 10-32, phase-15, phase-16]

actuals:
  tokens: 8800
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Level-0 to client mapping by calibrating against the viewer's own click readout (the OSD instance is not exposed to the page)"
    - "Heatmap pixels asserted with getImageData on the overlay canvas with outlines unchecked"
    - "Fault injection with page.route: held response via a deferred promise, fulfill(500), route.fetch() + fulfill({response, json}) patches"

key-files:
  created:
    - src/frontend/tests/browser/screening.spec.ts
  modified: []

key-decisions:
  - "D-35 order is asserted as banner, synthetic banner, output (the implementation and the D-35 list); the plan truth text 'synthetic banner first' is read as first among the output elements"
  - "The viewer is never clicked while a pan animation runs: a click re-applies OSD constraints and cuts the animation short"
  - "The native-grip check and the __WSI_PERF__ t0_source check were added as two extra tests (observation, and a real-OSD confirmation requested by the orchestrator)"

patterns-established:
  - "Seeded specs open a slide through openSeeded(page, name, {modelId}) and assert one specific message per D-36 row"

requirements-completed: [XAI-03, XAI-04, XAI-05]

coverage:
  - id: D1
    description: "Synthetic ready row shows the non-diagnostic banner, synthetic banner, 'Model-predicted subtype', class list, scope text, confidence label and a collapsed model card"
    requirement: XAI-05
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#synthetic ready row: banner, class list, scope text, confidence label, card"
        status: pass
    human_judgment: false
  - id: D2
    description: "Heatmap toggle and opacity change overlay canvas alpha at the peak cell centre; top 10% removes the least-attended cell; hover tooltip shows rank 1 and attention; Show in viewer pans to the peak"
    requirement: XAI-03
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#heatmap toggle/opacity alpha at peak centre via getImageData"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#top 10% hides least-attended cell"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#hover tooltip shows rank 1 and attention"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#gallery show-in-viewer pans to peak"
        status: pass
    human_judgment: false
  - id: D3
    description: "Tissue overlay and heatmap coexist; the HUD caption survives the Processing tab; the overview heatmap caption and About data (equal to GET /api/about/data) are visible"
    requirement: XAI-04
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#tissue overlay and heatmap coexist"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#heatmap caption visible in viewer HUD after switching to Processing"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#overview heatmap caption"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#About data shows the acknowledgement and citation"
        status: pass
    human_judgment: false
  - id: D4
    description: "EN/VI switch changes chrome and html lang, persists across reload and shows UNVERIFIED markers; the 07 D-37 trap rows format in real Chromium like the shared fixture in en-US and vi-VN"
    requirement: XAI-05
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#EN↔VI changes chrome, html lang and persists"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#Chromium Intl renders the trap rows like the shared fixture"
        status: pass
    human_judgment: false
  - id: D5
    description: "Every D-36 row passes in Playwright except 'ready real, not evaluated' and the assistant rows: stale, no_inference, card missing/invalid, heatmap unavailable (seeded); loading, load_error, no_model, inference_running, screening_error, texts_unavailable (page.route); evaluated card (card route)"
    requirement: XAI-05
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#stale, no-inference, card missing/invalid and heatmap-unavailable rows"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#loading/load_error, no_model, inference_running, screening_error and texts_unavailable rows via page.route"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#ready evaluated via card fixture route"
        status: pass
    human_judgment: false
  - id: D6
    description: "Setting an inline width on .app__right changes its rendered width and the 50vw cap holds; whether the native resize grip is reachable by mouse is left to the 10-03 UAT"
    requirement: XAI-04
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/screening.spec.ts#right column resizes"
        status: pass
    human_judgment: true
    rationale: "The native bottom-right grip is a browser-drawn control; a synthetic headless drag did not resize the column, which does not prove a real mouse cannot, so a human must try it in a headed browser"
  - id: D7
    description: "cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test: 328 vitest tests, tsc clean, 19 Playwright tests green across clean and seeded"
    requirement: XAI-05
    verification:
      - kind: e2e
        ref: "cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test"
        status: pass
    human_judgment: false

duration: 35min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 31: Seeded Screening and heatmap Playwright spec Summary

**17-test seeded Chromium spec (`screening.spec.ts`) covering the synthetic ready row, getImageData heatmap checks at the peak cell, R-19 captions, EN/VI with Chromium Intl trap rows and every D-36 row, with page.route fault injection for the network-dependent ones.**

## Performance

- **Duration:** about 35 min
- **Started:** 2026-10-19T15:13Z (approximate; the start timestamp was not captured)
- **Completed:** 2026-10-19T15:48Z
- **Tasks:** 3
- **Files modified:** 1 (created)

## Accomplishments

- **Ready row (D-35/D-37):** banner, synthetic banner and output card in DOM order, "Model-predicted subtype", class list, scope text, "Model confidence (not severity or stage)", held-out "not yet evaluated" line and a collapsed model card that opens to its honesty badge.
- **Heatmap on real pixels:** the level-0 peak centre is mapped to canvas pixels by calibrating on the viewer's own click readout; alpha at that pixel is 0 before the toggle, greater than 0 after, and lower after opacity 0.25. Top 10% drives the least-attended cell to alpha 0 and back; the tooltip reads "Rank 1 of N ... attention x"; Show in viewer moves the view from a deliberately dragged-away position to within one cell of the peak.
- **Captions and data:** the HUD caption stays after switching to Processing, the overview caption is visible, About data text equals `GET /api/about/data` with `lang="en"`, and the tissue DOM overlay and the heatmap pixels are present together.
- **EN/VI:** `html[lang]`, tab labels, review notice and UNVERIFIED markers change and survive a reload; the 07 D-37 trap rows (0.0015, 0.6785, 0.8755, -0) plus the whole shared fixture format identically in Chromium for en-US and vi-VN.
- **D-36 rows:** stale, no_inference, nocard and badcard (UNKNOWN honesty) and noattn on the real backend; loading (held request asserted while held), load_error, no_model (real `model_unavailable_message` verbatim), inference_running (injected queued job), screening_error and texts_unavailable (banner and About data kept) via `page.route`; evaluated card via `route.fetch()` patch with a two-row metrics table.
- Playwright totals: 17 tests in `screening.spec.ts` (15 planned + 2 observation tests), 19 across both projects, all green; 8 `page.route` occurrences.

## Measurements and observations (the plan's output spec)

- **Playwright test count:** 19 passed (clean 2: screening-clean, viewer; seeded 17: this spec). The full verification line also ran 328 vitest tests and a clean `tsc --noEmit`. The two newest-run repeat checks (`--repeat-each=2` of the first 11 tests) were stable.
- **Native resize grip (UAT item):** a headless Chromium mouse drag from the bottom-right corner (1274, 686) of `.app__right` by -60 px left the width at 380 px, i.e. the native grip did NOT respond to a synthetic drag. This is not conclusive for a real headed mouse, so the 10-03 UAT must still try it. The testable contract (inline width changes the rendered width, and the 50vw cap clamps 5000px) passes.
- **`window.__WSI_PERF__.t0_source` (from 10-13, UNVERIFIED until now):** read on real OpenSeadragon 4.1.1 in Chromium it is `"viewport.update"`, so the `viewport.update` wrapper installs instead of the `"viewport-change"` fallback. Confirmed in the `perf recorder t0_source on real OpenSeadragon` test.
- **Tracer gate:** ran in autonomous form per the user decision (2026-10-19). After committing Task 1 the tracer `<verify>` (`vite build` + `playwright test --project=seeded screening.spec.ts`) was re-run and passed: "Tracer verified end-to-end - expanding".

## Task Commits

1. **Task 1 (tracer): synthetic ready row and heatmap alpha at the peak** - `85d8921` (test)
2. **Task 2: interactions, captions, About data, EN/VI and Chromium Intl** - `9a29b0c` (test)
3. **Task 3: every D-36 row, evaluated card, resizable column, perf t0 probe** - `830a656` (test)

**Plan metadata:** committed separately after this file (docs: complete plan).

## Files Created/Modified

- `src/frontend/tests/browser/screening.spec.ts` - seeded E2E for the Screening tab and heatmap layer (helpers + 17 tests)

## Decisions Made

- Banner order is asserted as banner, synthetic banner, output (what ScreeningTab renders and what the D-35 list says); the plan truth's "synthetic banner first" is read as first among the output elements.
- Viewer position is read with at most one click per reading and only after the zoom text stops changing; a click during a pan animation makes OpenSeadragon re-apply constraints and cut it short (found while writing the show-in-viewer test).
- Heatmap alpha assertions uncheck the outlines first, so only heatmap pixels are measured.
- Evaluated-card route patches the real (synthetic) card with `route.fetch()` + `fulfill({response, json})` rather than importing `fixtures.ts`, which pulls a Vite `?raw` import the Playwright loader cannot resolve.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Selectors and timing fixed while writing the tests**
- **Found during:** Tasks 1-3
- **Issue:** (a) `modelcard` has two `<summary>` elements (the card and "Label source") so the toggle selector was ambiguous; (b) the seeded peak starts under the container centre, so a "viewport moved" check was vacuous; (c) clicking the viewer while the show-in-viewer animation ran stopped the pan early; (d) `modelcard-missing` and `modelcard-invalid` sit in the collapsed card.
- **Fix:** `summary.modelcard__summary`; drag the view away first, then require distance > one cell before and <= one cell after, reading only when the viewport is still; open the card before asserting inside it.
- **Files modified:** `src/frontend/tests/browser/screening.spec.ts`
- **Verification:** the full suite, repeated twice for the first 11 tests, passes.
- **Committed in:** `85d8921`, `9a29b0c`, `830a656`

### Additions beyond the plan

- `native resize grip is reachable by mouse` (observation only, annotation, never asserted) and `perf recorder t0_source on real OpenSeadragon` (asserts `"viewport.update"`) were added because the plan's output spec asks for the grip observation and the orchestrator asked for the `t0_source` reading. They bring the spec to 17 tests.

---

**Total deviations:** 1 auto-fixed (Rule 3, test-authoring corrections), 2 added tests
**Impact on plan:** none on scope; no application source was touched.

## Issues Encountered

None beyond the test-authoring fixes above. `--project` takes a list, so the plan's `--project seeded screening.spec.ts` form must be written `--project=seeded screening.spec.ts`.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was introduced.

## Known Stubs

None. Every page.route body is an explicit test-time network rewrite documented in the spec, not a production stub.

## Threat Flags

None - test-only file; the `page.route` rewrites are the plan's T-10-31-02 surface and each row asserts its specific message.

## Next Phase Readiness

- Seeded browser coverage of XAI-03/XAI-04/XAI-05 is in place; 10-30 (perf spec) can reuse the helpers (calibration and `getImageData`).
- Open for the 10-03 UAT: the native resize grip with a real mouse and the "ready real, not evaluated" row on a trained model (justified exception, covered by vitest and the 10-26 real test).

## Self-Check: PASSED

- `src/frontend/tests/browser/screening.spec.ts` exists on disk.
- Commits `85d8921`, `9a29b0c`, `830a656` exist in `git log`.
- `grep -c "page.route"` prints 8 (at least 5 required); the full verification line passed; ports 8000/8001/4173/4174 are free.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
