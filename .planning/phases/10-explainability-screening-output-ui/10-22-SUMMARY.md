---
phase: 10-explainability-screening-output-ui
plan: 22
subsystem: ui
tags: [react, screening-output, state-matrix, forbidden-terms, confidence, i18n]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-18 deriveScreeningState/ScreeningView, 10-15 ScreeningResponse/ModelCardView/safetyText/findForbidden, 10-12 UnverifiedMark and screening.css tokens, 10-07 useT/useLang/formatPercent"
provides:
  - "ScreeningOutput: the ready output card and the honest message of every D-36 row (EN and VI)"
  - "fixtures.ts: typed screening/card/selection fixtures with safety texts built from the backend YAML (raw import, no copy)"
  - "screening.css: banners, card, chips, badges, state rows, spinner, 56px bar value column"
affects: [10-02 ScreeningTab composition, 10-23.. screening UI plans, Playwright screening specs]

actuals:
  tokens: 15000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Calibrated-ness decided only by prediction.confidence_kind; the temperature only picks the tag wording"
    - "Bar width taken from formatPercent(value, 'en') so no hand-built percent exists in the component"
    - "Fixtures derive each view through the real deriveScreeningState, so a row and its inputs cannot disagree"

key-files:
  created:
    - src/frontend/src/features/screening/ScreeningOutput.tsx
    - src/frontend/src/features/screening/ScreeningOutput.test.tsx
    - src/frontend/src/features/screening/fixtures.ts
  modified:
    - src/frontend/src/styles/screening.css

key-decisions:
  - "ScreeningOutput takes two optional props beyond the plan signature, screeningError and cardError, because the screening_error code and the card_invalid server messages are not carried by ScreeningView"
  - "A missing confidence_label safety text hides the confidence block and shows the texts-unavailable alert, so a percentage is never shown without its locked 'not severity or stage' label"
  - "screening_error renders screening.error with the code, then the error.<code> message when the code is in the catalogue, else error.unknown"
  - "Bars show the class display name (title carries the full name) and ellipsize only there"

patterns-established:
  - "Pre-inference rows (stale, no_patch_data, inference_running, no_inference) add a context card: class chips from the model/card display names plus scope_note, never a percentage"

requirements-completed: [XAI-04]

coverage:
  - id: D1
    description: "Ready output card: Model-predicted subtype label, headline, honesty badge and meaning, class chips, scope text, confidence block with locked label, tag, bars in class order and the disclaimer, EN and VI with 87.4% / 87,4%"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ScreeningOutput.test.tsx#ready synthetic renders label, headline, class list, scope and confidence"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ScreeningOutput.test.tsx#ready synthetic switches to VI with the comma percent and an UNVERIFIED marker"
        status: pass
    human_judgment: false
  - id: D2
    description: "One render assertion per D-36 row (no_slide, loading, load_error, no_patch_data, stale, no_model EN/VI, inference_running queued/running, no_inference, ready synthetic/real/evaluated, card missing/invalid, screening_error, texts_unavailable)"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ScreeningOutput.test.tsx#ScreeningOutput D-36 rows"
        status: pass
    human_judgment: false
  - id: D3
    description: "Content rules: forbidden-term scan in EN and VI with data terms allowlisted, scope text from screening.scope_text never card.scope_statement, no percent in any non-ready row, calibrated tag and raw details, class order on equal probabilities"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ScreeningOutput.test.tsx#ScreeningOutput content rules"
        status: pass
    human_judgment: false
  - id: D4
    description: "Vietnamese diacritics stay unclipped at line-height 1.3 and the layout (wrapping, 56px value column, spinner) looks right in the D-55 EN/VI UAT screenshots"
    verification: []
    human_judgment: true
    rationale: "Visual rendering of stacked Vietnamese diacritics and CSS layout is not asserted by jsdom; the plan marks it as a UAT backstop (UI open-axis i18n diacritics)"

duration: 10min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 22: ScreeningOutput Summary

**ScreeningOutput renders the Fig. 8 elements (Model-predicted subtype, class list, scope text, confidence labelled "not severity or stage" with its calibration tag, disclaimer) and an honest message for every D-36 row, EN and VI, with formatPercent confidences and a two-scope forbidden-term check.**

## Performance

- **Duration:** about 10 min
- **Started:** 2026-10-19T13:13:00Z
- **Completed:** 2026-10-19T13:21:00Z
- **Tasks:** 2 (tracer + TDD task)
- **Files modified:** 4 (3 created, 1 modified)

## Accomplishments

- Ready card in the UI-SPEC order: caption label, 16px/600 headline with `UnverifiedMark` for unreviewed VI names, honesty badge (TRAINED-ON-REAL neutral, SYNTHETIC-TESTED error border, UNKNOWN caution border) plus meaning and the card's held-out text, class chips, scope text, confidence block, `lang="en"` disclaimer.
- Confidence block: locked `confidence_label` safety text, tag from `confidence_kind` only (`temperature-calibrated (T = 1.3)` / `calibrated` / `uncalibrated softmax`), `.analysis-probs` bars in `class_names` order with `formatPercent`, `confidence_note`, raw softmax in `<details>` when calibrated and the card's calibration qualification verbatim (`lang="en"`) under the tag.
- Every non-ready row renders its own message and no `%`: loading status line with a 16px `--muted` spinner (static under reduced motion), `role="alert"` failure rows with a next-step sentence, `no_model` showing the backend message verbatim in EN and `vi.ts` in VI, stale with the caution bar, pre-inference scope note and class chips once a model is known.
- `fixtures.ts` builds the safety texts from the backend YAML by raw import (no copy, no acknowledgement or citation strings) and derives each row's view through the real `deriveScreeningState`.
- 43 vitest cases in `ScreeningOutput.test.tsx` (39 plain `it(` plus the 4-case `it.each` forbidden-term matrix); full frontend suite 218 passed, `tsc --noEmit` and `vite build` clean.

## Task Commits

1. **Task 1: ready synthetic payload renders the full output card (tracer)** - `2ffba8a` (feat)
2. **Task 2 RED: failing tests for every D-36 row and the content rules** - `77505f3` (test; 17 of 42 failed, the non-ready rows)
3. **Task 2 GREEN: every D-36 row and the pre-inference scope context** - `93cbaea` (feat)

**Plan metadata:** docs commit follows this file.

The tracer feedback gate ran in its autonomous form per the user decision of 2026-10-19: after `2ffba8a` the tracer `<verify>` (vitest for `src/features/screening` plus `tsc --noEmit`) was re-run end to end, passed, and execution continued ("Tracer verified end-to-end — expanding"). No checkpoint was returned.

## Files Created/Modified

- `src/frontend/src/features/screening/ScreeningOutput.tsx` - the output card and every D-36 row's message
- `src/frontend/src/features/screening/ScreeningOutput.test.tsx` - 43 tests: ready card EN/VI, one per D-36 row, content rules
- `src/frontend/src/features/screening/fixtures.ts` - `syntheticScreening`, `realScreening`, `calibratedScreening`, `v0CardView`, `selectionFor`, `screeningInputFor`, `viewFor`, `safetyTextsFor`
- `src/frontend/src/styles/screening.css` - `.screening-panel/-banner/-synthetic-banner/-card/-headline/-chip/-scope/-badge/-spinner`, state rows, `.analysis-probs li` 56px value column, reduced-motion rule

## Decisions Made

- Added optional `screeningError` and `cardError` props (the plan signature had five props) so the `screening_error` code and up to 3 `card_invalid` server messages can be shown; ScreeningTab (10-02) passes them from `useScreening` and `useModelCard`.
- A missing `confidence_label` text hides all percentages behind the texts-unavailable alert (a percentage must never appear without the locked label).
- The `screening_error` row shows `screening.error` (UI-SPEC copy with the code) and, below it, `error.<code>` when the code is in the catalogue, else `error.unknown`.
- Bar rows use the class display name with `title` carrying the full name; only `.analysis-probs__name` ellipsizes.
- In the ready row a missing or invalid card forces the UNKNOWN badge even for a synthetic model (the synthetic banner already says the output is not real).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Hide percentages when the confidence_label text is missing**
- **Found during:** Task 2 (confidence block)
- **Issue:** The plan relies on `safetyText(texts, "confidence_label")`, which returns null for a missing key; rendering bars without the label would show an unqualified percentage (T-10-22-01).
- **Fix:** `ConfidenceBlock` renders the texts-unavailable alert instead; covered by a test.
- **Files modified:** `ScreeningOutput.tsx`, `ScreeningOutput.test.tsx`
- **Committed in:** `93cbaea`

**2. [Rule 3 - Blocking] Optional screeningError and cardError props**
- **Found during:** Task 1 design
- **Issue:** `ScreeningView` carries no error code or card messages, so the `screening_error` code and `card_invalid` messages could not be rendered from the five planned props.
- **Fix:** two optional props, backward compatible with the planned call shape.
- **Files modified:** `ScreeningOutput.tsx`
- **Committed in:** `2ffba8a`

---

**Total deviations:** 2 auto-fixed (1 missing critical, 1 blocking)
**Impact on plan:** Both are additive and needed for correctness; no scope creep.

## Issues Encountered

- A first draft of two pre-inference tests expected raw class names, but the card fixture supplies display names (D-23 source order); the component was right, so the tests were corrected and a raw-name case without a card was added.

## Authentication Gates

None.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None. No hardcoded empty values reach the UI; fixtures are test-only and never imported by production code.

## Next Phase Readiness

- 10-02 (ScreeningTab) can mount `<ScreeningOutput view selection screening card texts screeningError cardError />` and use `.screening-panel`, `.screening-banner` and `.screening-synthetic-banner` from `screening.css`.
- Playwright and the D-55 UAT still need to confirm the diacritic and layout rendering (coverage D4, human judgment).
- No `.env.example` change needed.

## Self-Check: PASSED

Created files found on disk (ScreeningOutput.tsx, ScreeningOutput.test.tsx, fixtures.ts, screening.css); commits `2ffba8a`, `77505f3`, `93cbaea` found in git log; acceptance greps: `formatPercent(` count 2, hand-built percent count 0, `cancer.gov|NEJMp1607591` in fixtures 0, 39 `it(` lines; vitest 218 passed, tsc and vite build clean.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
