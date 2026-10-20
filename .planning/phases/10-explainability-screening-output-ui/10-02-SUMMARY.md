---
phase: 10-explainability-screening-output-ui
plan: 02
subsystem: ui
tags: [react, screening-tab, composition, app-wiring, heatmap, xai, safety-banner, i18n]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "Frontend family 10-07, 10-08, 10-12, 10-13, 10-15, 10-16, 10-18, 10-19, 10-22, 10-24, 10-25 (ScreeningOutput, OverviewThumbs, HeatmapControls, TopPatchGallery, ModelCard, AboutData, i18n core useLang/useSafetyTexts, format.ts, WSIViewer heatmap layer) and the 10-01 seed_e2e_fixture"
    provides:
      - "ScreeningTab composition with assistantSlot (data-testid screening-assistant-slot)"
      - "App right-column third tab 'Screening' fed by the lifted AnalysisPanel selection"
      - "useScreeningTabData(selection) hook bundling the screening data hooks"
      - "Viewer heatmap / highlights / focusRegion / heatmapTooltip wiring with the 'association, not localisation' caption"
      - "card_invalid detail split fix in ScreeningOutput"
affects: [10-03, phase-14, phase-15, phase-16]

actuals:
  tokens: 9500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Screening data hooks bundled in useScreeningTabData(selection) in App and passed down as a data prop"
    - "Heatmap prop reaches the viewer only when every safety precondition holds (enabled, decoded, ready+shown, summary present, non-empty heatmap_caption)"
    - "Banner never absent: loading / texts_unavailable fallbacks keep the non-diagnostic note rendered"

key-files:
  created:
    - src/frontend/src/features/screening/useScreeningTabData.ts
    - src/frontend/src/App.test.tsx
  modified:
    - src/frontend/src/features/screening/ScreeningTab.tsx
    - src/frontend/src/features/screening/ScreeningTab.test.tsx
    - src/frontend/src/features/screening/ScreeningOutput.tsx
    - src/frontend/src/features/screening/ScreeningOutput.test.tsx
    - src/frontend/src/features/screening/HeatmapControls.tsx
    - src/frontend/src/App.tsx
    - src/frontend/src/styles/screening.css
    - .planning/phases/10-explainability-screening-output-ui/deferred-items.md

key-decisions:
  - "Hooks live in App via useScreeningTabData(selection) and are passed to ScreeningTab as data; signature is ScreeningTab({selection, data, onShowInViewer, assistantSlot?}) (the plan's signature gained data and onShowInViewer). Phases 14-16 only use assistantSlot."
  - "App ignores a selection whose slideId differs from the selected slide (stale-selection guard); focusRegion resets on slide change with a nonce from a ref counter."
  - "Heatmap prop is built only when enabled + image decoded + state ready with heatmap shown + attention summary exists + non-empty heatmap_caption safety text; legend stops go through exported safeStops; outlines show all while a heatmap is drawn, otherwise only the gallery-focused one."
  - "ScreeningTab.showInViewer calls heatmap.setFocused(rank) when the rect matches a top_k entry, then onShowInViewer(rect)."
  - "Banner fallback: screening.loading while texts are pending, screening.texts_unavailable after failure or missing key, so the banner is never absent; the synthetic banner falls back to screening.honesty_meaning.synthetic when synthetic_watermark is missing."

patterns-established:
  - "Tracer-first composition: the seeded ready selection renders the full tab and drives the viewer heatmap before guard tests are added"
  - "Guard tests proven by mutation: hiding the banner for no_slide made the per-row banner test fail"

requirements-completed: [XAI-03, XAI-04, XAI-05]

coverage:
  - id: D1
    description: "Seeded ready selection renders the composed Screening tab in the specified order and switches the viewer heatmap onto the slide"
    requirement: "XAI-03"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ScreeningTab.test.tsx"
        status: pass
      - kind: unit
        ref: "src/frontend/src/App.test.tsx"
        status: pass
    human_judgment: false
  - id: D2
    description: "Persistent non-diagnostic banner in every state and per-row tab-level guarantees (synthetic banner first, caption on heatmap surfaces)"
    requirement: "XAI-04"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ScreeningTab.test.tsx"
        status: pass
    human_judgment: false
  - id: D3
    description: "card_invalid detail split on the backend ' | ' separator (deferred 10-24 bug)"
    requirement: "XAI-05"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ScreeningOutput.test.tsx"
        status: pass
    human_judgment: false
  - id: D4
    description: "Full frontend gate: vitest, tsc, vite build, playwright, production greps"
    verification:
      - kind: automated_ui
        ref: "vitest 19 files / 310 tests; tsc 0; vite build OK; playwright 1 passed"
        status: pass
    human_judgment: false
  - id: D5
    description: "Seeded Screening tab and heatmap following pan/zoom, viewed by a human (D-55 seeded smoke)"
    verification: []
    human_judgment: true
    rationale: "Visual judgment of banner order, heatmap alignment while panning, Show in viewer behaviour and VI chrome; approved by the user on 2026-10-19 against the seeded backend"
  - id: D6
    description: "Real-slide visual items not covered by the seeded check: real TCGA heatmap alignment and outline contrast over both viridis ends (10-16), 380px EN/VI fit and compact-strip scroll (10-19), VI diacritics/layout (10-22), ModelCard/AboutData layout (10-24)"
    verification: []
    human_judgment: true
    rationale: "Requires a real TCGA slide and visual inspection; belongs to the real-slide UAT in 10-03"

duration: 4min (continuation segment; Tasks 1-2 in the prior executor segment)
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 02: Screening Tab Composition and App Wiring Summary

**Screening tab composed and mounted as the third right-column tab, with the heatmap layer wired into the viewer only behind the "association, not localisation" caption, and the whole 10-02 frontend family proven green and approved on the seeded backend.**

## Performance

- **Duration:** Tasks 1-2 in the first executor segment, Task 3 close-out in this continuation (about 4 min of code-commit time recorded between 21:50 and 21:53 +07:00, plus the human check)
- **Started:** 2026-10-19 (first segment)
- **Completed:** 2026-10-19
- **Tasks:** 3 (1 tracer, 1 tdd, 1 human-verify checkpoint)
- **Files modified:** 10 (2 created, 8 modified)

## Accomplishments

- ScreeningTab renders banner, synthetic banner (first when synthetic), ScreeningOutput, OverviewThumbs, HeatmapControls, TopPatchGallery, collapsed ModelCard, AboutData in every state, and an optional `assistantSlot` (`data-testid="screening-assistant-slot"`).
- App gained the third right tab "Screening" (`right-tab-screening` / `right-panel-screening`) fed by the lifted AnalysisPanel selection with no second polling loop; the state shown is `deriveScreeningState`'s.
- WSIViewer receives `heatmap`, `highlights`, `focusRegion` and `heatmapTooltip`; the heatmap and its HUD caption persist on the slide when another tab is shown.
- The deferred 10-24 bug is fixed: `ScreeningOutput.cardMessages` now splits on `/\n| \| /`.
- Full frontend gate green and the seeded Screening tab approved by the user.

## Task Commits

1. **Task 1 (tracer): Seeded ready selection renders the composed Screening tab and switches the heatmap onto the slide** - `8235524` (feat)
2. **Task 2 (tdd): Tab-level guarantees and the full frontend gate** - `b640433` (test, RED), `8180910` (fix, GREEN)
3. **Task 3 (checkpoint:human-verify): Look at the seeded Screening tab and the heatmap following pan/zoom** - no code; approved by the user ("approved") on 2026-10-19

**Plan metadata:** committed with this SUMMARY (docs: complete plan)

## Files Created/Modified

- `src/frontend/src/features/screening/ScreeningTab.tsx` - Composition with assistantSlot, banner fallbacks, showInViewer
- `src/frontend/src/features/screening/useScreeningTabData.ts` - Bundles useSafetyTexts(lang), useScreening, useModelCard, useAttentionSummary, useHeatmap, deriveScreeningState
- `src/frontend/src/App.tsx` - Third tab, stale-selection guard, focusRegion nonce, viewer heatmap wiring
- `src/frontend/src/features/screening/HeatmapControls.tsx` - `summary` is now `AttentionSummary | null`; `safeStops` exported
- `src/frontend/src/features/screening/ScreeningOutput.tsx` - card_invalid separator fix
- `src/frontend/src/styles/screening.css` - Tab layout rules (wrapping banners, no truncation)
- `src/frontend/src/features/screening/ScreeningTab.test.tsx`, `ScreeningOutput.test.tsx` - tab-level guard tests and the separator regression test
- `src/frontend/src/App.test.tsx` - 6 tests for App wiring (new)
- `.planning/phases/10-explainability-screening-output-ui/deferred-items.md` - 10-24 item marked RESOLVED

## Decisions Made

See `key-decisions` in the frontmatter. The consumer-visible logical 10-02 family is 10-07, 10-08, 10-12, 10-13, 10-15, 10-16, 10-18, 10-19, 10-22, 10-24, 10-25 and this plan; the Phase 14 D-39 and Phase 15 D-11 amendments mount through `assistantSlot`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] HeatmapControls summary nullability and safeStops export**
- **Found during:** Task 1
- **Issue:** The App composes HeatmapControls before the attention summary has loaded, but `summary` was non-nullable, and the viewer legend needed the sanitised stops.
- **Fix:** `HeatmapControls.summary` became `AttentionSummary | null` and `safeStops` was exported. This touches a 10-25 file.
- **Files modified:** `src/frontend/src/features/screening/HeatmapControls.tsx`
- **Verification:** Existing HeatmapControls tests unaffected; full vitest green.
- **Committed in:** `8235524`

**2. [Rule 1 - Bug] card_invalid detail split on the wrong separator**
- **Found during:** Task 2
- **Issue:** The deferred 10-24 bug: the backend joins card_invalid details with ' | ', but the frontend split only on newlines.
- **Fix:** `ScreeningOutput.cardMessages` splits on `/\n| \| /`; deferred-items.md marked RESOLVED.
- **Files modified:** `ScreeningOutput.tsx`, `ScreeningOutput.test.tsx`, `deferred-items.md`
- **Verification:** RED `b640433` failed, GREEN `8180910` passes.
- **Committed in:** `b640433`, `8180910`

### Other plan differences (not rule-driven)

- Task 2's four planned behaviours were already satisfied by Task 1, so they were committed as guard tests, backed by a mutation check (hiding the banner for `no_slide` made the per-row test fail).
- Extra file `src/frontend/src/App.test.tsx` (6 tests) added for the App wiring.
- Reduced motion was already covered by 10-16 and is not duplicated here.
- The tracer gate ran in its autonomous form per the user decision: its verify was re-run (168 tests pass) before expansion.

---

**Total deviations:** 2 auto-fixed (1 Rule 3, 1 Rule 1)
**Impact on plan:** Both necessary for correctness; no scope creep.

## Issues Encountered

None.

## Verification Gate Results

- vitest: 19 files / 310 tests pass
- `tsc`: 0 errors
- `vite build`: OK
- playwright: 1 passed
- Production greps: `clearOverlays` 0; `style: "percent"` only in `i18n/format.ts`; `confidence_format_cases*` copies 0; `cancer.gov/tcga|NEJMp1607591` 0; `dangerouslySetInnerHTML` 0; `id: "screening"` in `App.tsx` 1; `heatmapTooltip=` in `App.tsx` 1

## Human Verification

Task 3 was approved by the user on 2026-10-19 (D-55 seeded smoke, http://localhost:5173 against the seeded backend, `sample.tif`, model `synthetic_fixture_abmil`): synthetic banner first; "Model-predicted subtype" with "Model confidence (not severity or stage)"; heatmap over the peak following pan/zoom with the "association, not localisation" HUD caption; "Show in viewer" pans to the rank-1 tile and the heatmap and caption persist on the Processing tab; VI toggle changes chrome, shows UNVERIFIED markers and sets `html lang=vi`. The servers (backend :8000, vite :5173) were stopped and the scratch root `/tmp/wsi-p10-seed-LoKlyg` removed.

Not covered by this seeded check and left for the real-slide UAT in 10-03: real TCGA heatmap alignment and outline contrast over both viridis ends (10-16), 380px EN/VI fit and compact-strip scroll (10-19), VI diacritics/layout (10-22), ModelCard/AboutData visual layout (10-24).

## Known Stubs

None.

## Threat Flags

None - no new network endpoints, auth paths or trust-boundary surface beyond the plan's threat model (T-10-02-01 caption gating, T-10-02-02 persistent banner, T-10-02-03 no `dangerouslySetInnerHTML`, all mitigated and verified).

## User Setup Required

None - no external service configuration required. No `.env.example` change.

## Next Phase Readiness

- The frontend family is closed; ready for 10-03 (real-slide UAT).
- Phases 14-16 mount their additions through `assistantSlot`.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*

## Self-Check: PASSED

- Created files found on disk: useScreeningTabData.ts, App.test.tsx
- Commits found: 8235524, b640433, 8180910
