---
phase: 10-explainability-screening-output-ui
plan: 27
subsystem: ui
tags: [i18n-migration, react, vitest, intl, existing-chrome, byte-identical-en]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-02 Screening tab composition and App wiring; 10-07/10-15 typed catalogue, useT/useLang, formatInteger/formatNumber, safetyTerms helper"
provides:
  - "App header, StatusBar, SlideBrowser and MetadataPanel render through t() with app.*, status.*, slides.*, metadata.* keys"
  - "EN values byte-identical to the previous literals; VI drafts (UNVERIFIED)"
  - "MetadataPanel and slide list sizes formatted by UI language (46,000 EN / 46.000 VI)"
  - "neutral index.html title"
affects: [10-explainability-screening-output-ui, phase-15-ui-05]

actuals:
  tokens: 5300
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Single-key sentence with a {path} token split out in the component so a <code> element can sit inside a translated sentence"
    - "formatBytes(n, lang) keeps the pre-i18n EN shape through a grouping:false number-format option"

key-files:
  created:
    - src/frontend/src/i18n/chrome.test.tsx
  modified:
    - src/frontend/src/App.tsx
    - src/frontend/src/components/StatusBar.tsx
    - src/frontend/src/features/slide-browser/SlideBrowser.tsx
    - src/frontend/src/features/slide-metadata/MetadataPanel.tsx
    - src/frontend/index.html
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts
    - src/frontend/src/i18n/format.ts

key-decisions:
  - "Header subtitle 'Phase 3 · Tissue, Patches & AI Analysis' is migrated byte-identically (plan says EN unchanged); only the page title in index.html became neutral"
  - "VI avoids 'giai đoạn' (D-37 forbidden) for the project-phase wording: 'Phần 3'"
  - "formatBytes got an optional lang parameter (default en) and format.ts an additive grouping option so a size of 1024.0 KB does not become '1,024.0 KB' in EN"
  - "Pyramid-level dimension cells and the level index stay raw integers (as before) so EN output is unchanged"

patterns-established:
  - "Chrome tests render the real App with the viewer, AnalysisPanel and ProcessingPanel mocked, and assert EN literals plus VI drafts"

requirements-completed: [XAI-05]

coverage:
  - id: D1
    description: "App header and StatusBar follow the EN/VI toggle with byte-identical EN"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#VI toggle changes existing chrome (header and status bar)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#EN header and status bar keep the literal strings"
        status: pass
    human_judgment: false
  - id: D2
    description: "SlideBrowser and MetadataPanel follow the language; numbers use formatInteger/formatNumber (46,000 EN, 46.000 VI)"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#metadata panel VI renders drafts and a width of 46000 as 46.000"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#slide browser and metadata follow the language"
        status: pass
    human_judgment: false
  - id: D3
    description: "Catalogue stays in parity, NFC and free of forbidden terms with the new keys; page title is neutral"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#key parity en/vi at runtime"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#the page title is neutral and the static lang stays en"
        status: pass
    human_judgment: false
  - id: D4
    description: "VI wording of the chrome labels is acceptable to a medical translator"
    requirement: XAI-05
    verification: []
    human_judgment: true
    rationale: "VI values are executor drafts, UNVERIFIED until Q-F / Phase 15 UI-05 review"

duration: 6min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 27: Existing chrome i18n migration Summary

**App header, status bar, slide browser and metadata panel now go through the typed EN/VI catalogue with byte-identical EN, locale-aware numbers (46,000 vs 46.000) and a neutral page title**

## Performance

- **Duration:** ~6 min
- **Completed:** 2026-10-19T15:15Z
- **Tasks:** 2
- **Files modified:** 9 (1 created)

## Accomplishments
- 27 new catalogue keys (`app.*` 2, `status.*` 3, `slides.*` 5, `metadata.*` 17) with EN copied character for character and VI drafts.
- MetadataPanel no longer calls `toLocaleString`; widths, heights, MPP, objective power, downsample and file size go through `formatInteger`/`formatNumber` with the UI language (research F8).
- `index.html` title is "WSI Viewer — Cancer Subtyping"; static `lang="en"` kept, the provider sets the runtime value.
- Tracer gate ran in autonomous form per the user decision of 2026-10-19: after the Task 1 commit the tracer verify (vitest + tsc) was re-run, passed, and `Tracer verified end-to-end — expanding` was logged. No checkpoint was returned.
- This plan created no i18n core file and no safety-texts backend (XR-18); it only migrated existing strings (D-42) and made one additive option change in `format.ts` (see deviations).

## Task Commits

1. **Task 1 (tracer): Header and status bar switch language with byte-identical EN** - `6a26824` (feat)
2. **Task 2: Slide browser, metadata panel (locale-aware numbers) and the neutral page title** - `5561a35` (feat; tests written first and confirmed failing, 7 failures, before the implementation)

**Plan metadata:** committed with this SUMMARY (docs: complete plan)

## Files Created/Modified
- `src/frontend/src/i18n/chrome.test.tsx` - 14 tests: EN literals, VI toggle on the real App, SlideBrowser/MetadataPanel EN and VI, formatBytes, page title, chrome-key catalogue checks
- `src/frontend/src/App.tsx` - header title/subtitle via t()
- `src/frontend/src/components/StatusBar.tsx` - slide, no-slide and zoom text via t(); zoom via formatNumber
- `src/frontend/src/features/slide-browser/SlideBrowser.tsx` - strings via t(); empty state keeps `<code>data/raw/</code>`; `formatBytes(n, lang)`
- `src/frontend/src/features/slide-metadata/MetadataPanel.tsx` - labels via t(), numbers via formatInteger/formatNumber
- `src/frontend/index.html` - neutral title
- `src/frontend/src/i18n/en.ts`, `vi.ts` - new keys
- `src/frontend/src/i18n/format.ts` - additive `grouping?: boolean` option on `formatNumber`

## Decisions Made
See key-decisions in the frontmatter. The empty-state sentence is one key with a `{path}` token that the component splits out and renders as `<code>`; the missing-variable behaviour of `t()` leaves the token literal, which makes the split safe and keeps translators working with a whole sentence.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug prevention] Additive `grouping` option in `formatNumber`**
- **Found during:** Task 2 (formatBytes migration)
- **Issue:** Routing file sizes through `formatNumber` would turn the pre-existing EN output "1024.0 KB" (sizes just under 1 MiB) into "1,024.0 KB", breaking the byte-identical-EN requirement.
- **Fix:** Added optional `grouping?: boolean` (default true, no behaviour change for existing callers) to `FormatNumberOptions`; `formatBytes` passes `grouping: false`. A test pins the old EN shapes.
- **Files modified:** `src/frontend/src/i18n/format.ts`, `SlideBrowser.tsx`
- **Verification:** `formatBytes keeps the old EN output, including values that would group`; all 324 vitest tests pass.
- **Committed in:** `5561a35`

---

**Total deviations:** 1 auto-fixed (1 Rule 1)
**Impact on plan:** Necessary to honour byte-identical EN; the change is additive and does not create a core file.

## Issues Encountered
None. Vitest count: 310 at the start (plan text said 28 at research time), 324 at the end; all 310 pre-existing tests pass unmodified.

## Verification
- `npx vitest run` 324 passed (20 files), `npx tsc --noEmit` exit 0, `npx vite build` ok.
- `npx playwright test` 1 passed.
- `grep -c toLocaleString MetadataPanel.tsx` = 0; `grep -c "Phase 1" index.html` = 0.

## Known Stubs
None. VI strings are intentional UNVERIFIED drafts covered by the review notice (T-10-27-01), not stubs.

## Threat Flags
None. No new endpoints, auth paths or trust-boundary changes.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
Existing chrome is bilingual. Remaining strings in ProcessingPanel and AnalysisPanel are outside this plan's scope.

## Self-Check: PASSED
- `src/frontend/src/i18n/chrome.test.tsx` exists; commits `6a26824` and `5561a35` exist in git log.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
