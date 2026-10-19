---
phase: 10-explainability-screening-output-ui
plan: 19
subsystem: ui
tags: [tabs, wai-aria, layout, selection-lifting, language-toggle, playwright, react, vitest]

requires:
  - phase: 10-12
    provides: LanguageToggle, LanguageReviewNotice
  - phase: 10-18
    provides: type AnalysisSelection (screeningState.ts)
  - phase: 10-07
    provides: useT and the tabs.* catalogue keys
provides:
  - Tabs component (WAI-ARIA tabs, persisted selection, always-mounted panels, main and compact variants)
  - Right column rendered as Processing and AI Analysis tabs, ready to host the Screening tab (10-02)
  - AnalysisPanel onSelectionChange(AnalysisSelection) lifted from its single polling loop (D-34)
  - Header LanguageToggle plus LanguageReviewNotice mounted in App
affects: [10-02 Screening tab, 10-28 Playwright projects, D-55 UAT screenshots]

actuals:
  tokens: 9000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Always-mounted tabpanels with the hidden attribute so child polling and state survive tab switches"
    - "Lifted-selection effect with a JSON content signature ref to dedupe identical polls"
    - "localStorage value allowlisted against rendered ids inside try/catch"

key-files:
  created:
    - src/frontend/src/components/Tabs.tsx
    - src/frontend/src/components/Tabs.test.tsx
  modified:
    - src/frontend/src/App.tsx
    - src/frontend/src/styles/global.css
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
    - src/frontend/tests/browser/viewer.spec.ts
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts

key-decisions:
  - "Tabs takes an optional testIdPrefix (default right) so the compact gallery tabs can avoid duplicate right-tab-* ids"
  - "onSelectionChange dedupes by a JSON signature of the whole selection instead of relying on status identity, because every poll replaces status with a fresh object"
  - "Added tabs.aria_label to EN and VI so the tablist has a localized accessible name"

patterns-established:
  - "Tabs persistence: storageKey omitted means no persistence (compact contribution tabs)"
  - "Test ids right-tab-<id> and right-panel-<id> are the contract for browser tests"

requirements-completed: [XAI-04, XAI-05]

coverage:
  - id: D1
    description: "Right column is WAI-ARIA tabs (tablist/tab/tabpanel, aria-selected/controls, roving tabIndex, Arrow/Home/End) with all panels mounted and inactive ones hidden"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/components/Tabs.test.tsx#aria roles and keyboard"
        status: pass
      - kind: unit
        ref: "src/frontend/src/components/Tabs.test.tsx#inactive panels stay mounted but hidden"
        status: pass
    human_judgment: false
  - id: D2
    description: "Active tab persists in localStorage wsi.rightTab, validated against rendered ids; unknown or throwing storage falls back to processing"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/components/Tabs.test.tsx#persists active tab"
        status: pass
      - kind: unit
        ref: "src/frontend/src/components/Tabs.test.tsx#falls back to the default tab for an unknown stored value"
        status: pass
      - kind: unit
        ref: "src/frontend/src/components/Tabs.test.tsx#falls back to the default tab when localStorage throws"
        status: pass
    human_judgment: false
  - id: D3
    description: "AnalysisPanel reports its selection to the parent without a second fetch loop and without re-reporting an identical poll"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#reports selection to parent"
        status: pass
    human_judgment: false
  - id: D4
    description: "Language toggle in the header and review notice below it; existing browser test passes with the added AI Analysis tab click"
    requirement: XAI-05
    verification:
      - kind: e2e
        ref: "cd src/frontend && npx playwright test (viewer.spec.ts)"
        status: pass
    human_judgment: false
  - id: D5
    description: "3-tab bar and VI labels fit the 380px column without clipping; compact contribution strip scrolls horizontally with more than 2 classes"
    requirement: XAI-04
    verification: []
    human_judgment: true
    rationale: "Layout fit at 380px in EN and VI is visual; jsdom has no layout. Plan marks it verification: backstop, confirmed in the D-55 UAT screenshots and the seeded multiclass fixture."

duration: 3min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 19: Accessible right-column tabs and lifted AnalysisPanel selection Summary

**Right column is now WAI-ARIA tabs (Processing = processing + metadata, AI Analysis) with a persisted, allowlisted active tab and always-mounted panels; AnalysisPanel lifts its selection via a deduplicated onSelectionChange; EN/VI toggle and review notice mounted in the header.**

## Performance

- **Duration:** 3 min
- **Started:** 2026-10-19T12:48:32Z
- **Completed:** 2026-10-19T12:51:35Z
- **Tasks:** 3 (1 tracer, 1 TDD, 1 auto)
- **Files modified:** 9 (2 created, 7 modified)

## Accomplishments

- `Tabs.tsx`: generic accessible tabs, `main` (32px sticky) and `compact` (28px, horizontally scrollable) variants, `RIGHT_TAB_STORAGE_KEY = "wsi.rightTab"`, optional `storageKey`, optional `testIdPrefix`.
- App right column renders the two tabs; the Screening tab slot is ready for 10-02. Header gains `LanguageToggle`; `LanguageReviewNotice` sits between header and body.
- `.app__right` is a 380px, horizontally resizable, `max-width: 50vw` column; explicit `[role="tabpanel"][hidden] { display: none }`.
- `AnalysisPanel` gains `onSelectionChange?(AnalysisSelection)`, built from the panel's existing derived values (no new fetch, no second poll loop).
- `viewer.spec.ts` clicks `right-tab-analysis` before the analysis assertions; Playwright passes.
- Vitest count: 175 passed (165 at plan start; 28 pre-Phase-10 per research). +7 Tabs tests, +3 AnalysisPanel tests.

## Tracer gate

The `type="tracer"` task (Task 1) ran the tracer feedback gate in its autonomous form per the user decision of 2026-10-19: after committing, its `<verify>` (`npx vitest run src/components && npx tsc --noEmit`, plus `npx vite build` for the App wiring) was re-run end to end, passed, and the plan expanded to Tasks 2 and 3.

## Task Commits

1. **Task 1: Right column as keyboard-accessible persisted tabs (tracer)** - `e9560e8` (feat)
2. **Task 2: AnalysisPanel reports its selection (TDD)** - RED `0c97bed` (test), GREEN `a54cf1e` (feat)
3. **Task 3: viewer.spec clicks the AI Analysis tab** - `5c4ddfb` (test)

**Plan metadata:** committed with this summary (docs: complete plan)

## Files Created/Modified

- `src/frontend/src/components/Tabs.tsx` - accessible tabs with persisted, allowlisted selection
- `src/frontend/src/components/Tabs.test.tsx` - 7 tests (roles/keyboard, persistence, fallbacks, mounted-but-hidden, compact)
- `src/frontend/src/App.tsx` - tabs, LanguageToggle, LanguageReviewNotice
- `src/frontend/src/styles/global.css` - `.app__right`, `.tabs__*`, `[role="tabpanel"][hidden]`, descendant-scoped panel borders
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - `onSelectionChange` effect
- `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` - 3 new tests, existing 25 untouched
- `src/frontend/tests/browser/viewer.spec.ts` - one tab click
- `src/frontend/src/i18n/en.ts`, `vi.ts` - `tabs.aria_label`

## Decisions Made

- `testIdPrefix` prop (default `right`) keeps the `right-tab-<id>` contract while letting later compact tabs avoid duplicate ids.
- Selection reporting dedupes on a JSON signature of the full selection. Keying alone on `status` would fire on every poll because each fetch yields a new object; keying only on ids would miss content changes such as a feature cache appearing.
- The dedicated `tabs.aria_label` catalogue key keeps the tablist name localized.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Localized accessible name for the tablist**
- **Found during:** Task 1
- **Issue:** `ariaLabel` is required for a labelled tablist, and no catalogue key existed; a hard-coded English string would break the EN/VI contract.
- **Fix:** Added `tabs.aria_label` to `en.ts` and `vi.ts` (key parity and NFC tests still pass).
- **Files modified:** `src/frontend/src/i18n/en.ts`, `src/frontend/src/i18n/vi.ts`
- **Committed in:** `e9560e8`

**2. [Rule 1 - Bug] Test helper default parameter swallowed `undefined`**
- **Found during:** Task 1 (own test, first GREEN run)
- **Issue:** `renderTabs(storageKey = KEY)` replaced an explicit `undefined`, so the no-persistence test persisted.
- **Fix:** Helper takes `{ persist }` instead.
- **Committed in:** `e9560e8`

---

**Total deviations:** 2 auto-fixed (1 missing critical, 1 test bug). **Impact:** none on scope.

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Next Phase Readiness

- 10-02 can add the Screening tab to the `Tabs` array and consume `onSelectionChange` from `AnalysisPanel`.
- The D-55 UAT screenshots still need to confirm the 380px fit in EN and VI and the compact strip scrolling (verification: backstop truths).
- The existing `@media (max-width: 980px) { .metadata-panel { display: none } }` rule is pre-existing and now hides metadata inside the Processing tab at narrow widths; left untouched.

## Self-Check: PASSED


---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
