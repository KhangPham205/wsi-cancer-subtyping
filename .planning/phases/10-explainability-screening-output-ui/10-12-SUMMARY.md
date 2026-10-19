---
phase: 10-explainability-screening-output-ui
plan: 12
subsystem: ui
tags: [i18n, vi-review, unverified, language-toggle, css-tokens, react]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-07 I18nProvider, useT, useLang, MessageKey catalogue (lang.*, i18n.unverified*)"
provides:
  - "LanguageToggle EN/VI button group (aria-pressed, lang=vi on VI)"
  - "review.ts VI_REVIEW record hard-coded UNVERIFIED (D-44)"
  - "LanguageReviewNotice strip shown only for vi while not REVIEWED"
  - "UnverifiedMark inline UNVERIFIED flag with i18n title"
  - "screening.css Phase 10 stylesheet with --caution, --caution-bg, --error-bg tokens"
affects: [10-19 App header mount, Phase 15 UI-05 hash-bound review record, screening components that render VI class names and safety texts]

actuals:
  tokens: 6500
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Review state lives in a single module constant (VI_REVIEW) that components read, so Phase 15 swaps one file"
    - "Phase 10 CSS is additive in screening.css, imported after global.css; global.css untouched"

key-files:
  created:
    - src/frontend/src/i18n/LanguageToggle.tsx
    - src/frontend/src/i18n/LanguageReviewNotice.tsx
    - src/frontend/src/i18n/review.ts
    - src/frontend/src/features/screening/UnverifiedMark.tsx
    - src/frontend/src/styles/screening.css
  modified:
    - src/frontend/src/i18n/index.ts
    - src/frontend/src/i18n/i18n.test.tsx
    - src/frontend/src/main.tsx

key-decisions:
  - "VI_REVIEW is hard-coded UNVERIFIED; notice and marker are driven by it until Phase 15 UI-05"
  - "Notice uses min-height 28px with wrapping (overflow-wrap anywhere), never a fixed height or ellipsis"
  - "Focus ring rule scoped to .lang-toggle__btn only; later Phase 10 interactive classes add their own selectors to the same rule"

patterns-established:
  - "UnverifiedMark imported from features/screening, not re-exported through i18n/index.ts"

requirements-completed: [XAI-05]

coverage:
  - id: D1
    description: "Clicking VI in the toggle switches rendered text and html lang without a reload, keeping focus on the toggle"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#language toggle switches lang and keeps focus"
        status: pass
    human_judgment: false
  - id: D2
    description: "VI review notice shown only for vi while VI_REVIEW is UNVERIFIED, containing the word UNVERIFIED"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#review notice shown for UNVERIFIED vi"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#review notice appears and disappears with the toggle"
        status: pass
    human_judgment: false
  - id: D3
    description: "UnverifiedMark renders UNVERIFIED with a language-specific title"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#UnverifiedMark renders UNVERIFIED with a title"
        status: pass
    human_judgment: false
  - id: D4
    description: "Phase 10 stylesheet tokens and toggle/notice/marker visuals (28px targets, tint over elevated surface, wrap on narrow widths)"
    requirement: XAI-05
    verification:
      - kind: other
        ref: "grep screening.css in main.tsx; npx vite build"
        status: pass
    human_judgment: true
    rationale: "Visual appearance (tint contrast, wrapping at narrow widths, Vietnamese diacritics) is confirmed in the D-55 EN/VI UAT screenshots, not by unit tests"

duration: 9min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 12: VI Review Markers and Language Toggle Summary

**EN/VI header toggle with aria-pressed buttons, a hard-coded UNVERIFIED VI review record driving a review notice strip and inline UnverifiedMark, plus the Phase 10 stylesheet with its --caution/--error-bg tokens**

## Performance

- **Duration:** 9 min
- **Completed:** 2026-10-19
- **Tasks:** 2 (tracer + tdd)
- **Files modified:** 9 (5 created, 3 modified source/test files plus main.tsx counted once)

## Accomplishments
- `LanguageToggle`: `role="group"` labelled `lang.label`, native EN/VI buttons, `aria-pressed` on the active one, `lang="vi"` on VI, clicking the active language is a no-op, focus stays on the clicked button.
- `screening.css` created and imported in `main.tsx` after `global.css`: new tokens `--caution`, `--caution-bg`, `--error-bg` (nothing in `global.css` changed), toggle, notice, marker and `:focus-visible` rules.
- `VI_REVIEW` (status UNVERIFIED, reviewer/reviewed_at/en_sha256 null), `LanguageReviewNotice` (vi only, hidden when REVIEWED), `UnverifiedMark` (text UNVERIFIED, title from `i18n.unverified_title`).
- Mitigates T-10-12-01 (unreviewed medical text read as verified) with tests for notice present in vi / absent in en and marker text and title.

## Task Commits

1. **Task 1 (tracer): language toggle switches text and html lang** - `03c9008` (feat)
2. **Task 2 (tdd) RED: failing tests for notice and marker** - `7257f58` (test)
3. **Task 2 (tdd) GREEN: review record, notice, marker** - `c7f068c` (feat)

**Plan metadata:** committed with this SUMMARY (docs: complete plan)

## Tracer Gate

The tracer feedback gate ran in its autonomous form per the user decision of 2026-10-19: after committing Task 1, `npx vitest run src/i18n && npx tsc --noEmit` was re-run end-to-end, passed, and execution continued to Task 2 ("Tracer verified end-to-end - expanding"). No checkpoint was returned.

## Files Created/Modified
- `src/frontend/src/i18n/LanguageToggle.tsx` - EN/VI toggle
- `src/frontend/src/i18n/LanguageReviewNotice.tsx` - VI review notice strip
- `src/frontend/src/i18n/review.ts` - `ReviewStatus`, `VI_REVIEW`
- `src/frontend/src/features/screening/UnverifiedMark.tsx` - UNVERIFIED inline marker
- `src/frontend/src/styles/screening.css` - Phase 10 tokens and component rules
- `src/frontend/src/i18n/index.ts` - exports `LanguageToggle`, `review`, `LanguageReviewNotice`
- `src/frontend/src/i18n/i18n.test.tsx` - toggle, notice and marker tests
- `src/frontend/src/main.tsx` - imports `screening.css`

## Decisions Made
- Focus-ring rule currently targets only `.lang-toggle__btn`; later Phase 10 plans extend the same rule with their own interactive classes.
- Test focuses the VI button before `fireEvent.click` because jsdom's click does not move focus; this models a real user click and asserts the button is not remounted by the language change.
- Notice carries `role="note"` as a static informational strip (no live-region announcement on language change, consistent with the UI-SPEC no-`aria-live` stance).

## Deviations from Plan

None - plan executed exactly as written. (The `role="note"` attribute on the notice is a small additive choice within plan scope.)

## Issues Encountered

None. `XAI-05` was reported "0/1 ready" by `requirements.ready-ids` because sibling plans in the phase also declare it; it will be marked complete when the last declaring plan finishes.

## Known Stubs

None. `VI_REVIEW` is an intentional hard-coded UNVERIFIED record (D-44), resolved by Phase 15 UI-05; it is not a UI stub.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- 10-19 mounts `LanguageToggle` (right-aligned in `.app__header`) and `LanguageReviewNotice` (between header and body).
- Screening components should render `UnverifiedMark` after backend safety texts listed in `unverified_keys` and VI class names with `class_display_unverified`.

## Self-Check: PASSED

- Created files verified present on disk; commits `03c9008`, `7257f58`, `c7f068c` present in git log.
- Acceptance greps: `screening.css` in `main.tsx` = 1, `--caution:` = 1, `status: "UNVERIFIED"` = 1.
- Plan verification: full `npx vitest run` (76 tests), `npx tsc --noEmit` and `npx vite build` all pass.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
