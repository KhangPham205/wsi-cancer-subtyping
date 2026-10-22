---
phase: 10-explainability-screening-output-ui
plan: 24
subsystem: ui
tags: [react, model-card, about-data, honesty, r-39, i18n]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "ModelCardView / AboutData / SafetyTextsPayload types and safetyText (10-15), useModelCard / useAboutData (10-18), screening fixtures and .screening-badge CSS (10-22), formatNumber / formatInteger and the modelcard.* / about.* keys (10-07)"
provides:
  - "ModelCard({card, status, errorDetail, texts}): collapsed details with honesty badge, held-out row verbatim, CV estimate with CI and label, calibration caveats, limitations, encoders with NC badge, card statement, nested label_source, generic ci95 metrics table, missing/invalid/loading states"
  - "AboutData(): collapsed details rendering the fetched acknowledgement and citation verbatim as lang=en plain text, with retry on reopen after a failure"
  - "evaluatedCardView and ncEncoderCardView test fixtures"
affects: [10-02 ScreeningTab host (mounts ModelCard and AboutData), Phase 16 held-out evaluation (metrics table is generic over ci95 entries), Phase 15 UI-05 (VI review of the new catalogue keys)]

actuals:
  tokens: 13100
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Card strings are plain React text nodes; any 64-hex run in a card string is cut to its 12-char prefix (defence in depth behind the backend projection)"
    - "Retry-on-reopen via a keyed resource: useAboutData(attempt) is a new key per attempt, bumped from the details onToggle after a failure"
    - "Honesty badge derives from status first: a missing/invalid/loading card is always UNKNOWN, even if a stale card object is passed"

key-files:
  created:
    - src/frontend/src/features/screening/ModelCard.tsx
    - src/frontend/src/features/screening/ModelCard.test.tsx
    - src/frontend/src/features/screening/AboutData.tsx
    - src/frontend/src/features/screening/AboutData.test.tsx
  modified:
    - src/frontend/src/features/screening/fixtures.ts
    - src/frontend/src/features/screening/useAboutData.ts
    - src/frontend/src/styles/screening.css
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts

key-decisions:
  - "Evaluated held-out metrics are rendered generically: every held_out_test entry that is an object with a finite value (or mean) and a finite two-number ci95; nothing else becomes a row"
  - "Invalid-card messages are split on both the server's ' | ' joiner and newlines, capped at 3"
  - "Protocol and provenance render only scalar card entries as 'key: value' mono lines; no protocol wording exists in the frontend"
  - "useAboutData takes an optional attempt argument so a reopen after a failure refetches without changing the default behaviour"

patterns-established:
  - "modelcard-* test ids on every row; modelcard__emphasis marks the single 12px/600 row (held-out test)"

requirements-completed: [XAI-04]

coverage:
  - id: D1
    description: "ModelCard renders the real-V0-shaped card: weights prefix only, held-out text verbatim with a neutral badge, CV ROC-AUC with 95% CI and the 'model-selection estimate' label, calibration qualification/note/transfer_note verbatim (lang=en), NC licence badge, encoder_note_imagenet from the safety texts, card statement block and nested label_source details"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#ModelCard tracer"
        status: pass
    human_judgment: false
  - id: D2
    description: "Rendered card passes the forbidden-term rule in EN and VI (label_source subtree excluded, data terms allowed) and never contains a 64-hex string, even if the projection leaks one"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#rendered card passes the forbidden-term rule / sha prefix only"
        status: pass
    human_judgment: false
  - id: D3
    description: "Missing, invalid (3 mono lang=en messages, error dashed border), loading and partial-card states all show the UNKNOWN badge or n/a and never an invented 0"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#ModelCard states"
        status: pass
    human_judgment: false
  - id: D4
    description: "Evaluated held-out metrics (Phase 16 shape) render as a generic table of entries carrying a ci95 with formatNumber (3 decimals, VI decimal comma); the table is absent with zero such entries"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#evaluated metrics render generically / zero-one-many"
        status: pass
    human_judgment: false
  - id: D5
    description: "AboutData renders the fetched acknowledgement and citation verbatim as lang=en plain text with no links in EN and VI, shows about.error on failure and refetches on reopen; production sources contain no copy of either string"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/AboutData.test.tsx#AboutData"
        status: pass
      - kind: other
        ref: "grep -rnE 'cancer.gov/tcga|NEJMp1607591' src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx' | wc -l == 0"
        status: pass
    human_judgment: false
  - id: D6
    description: "Visual fit of the card and About-data in the real Screening tab (12px/600 emphasis row, wrapping of long citation and limitation strings at 12px, spacing, badge colours)"
    requirement: XAI-04
    verification: []
    human_judgment: true
    rationale: "jsdom does not compute layout or CSS cascade; overflow-wrap, the single emphasised row and border colours can only be judged in a browser once the Screening tab mounts these components (10-02 host plan)"

duration: 5min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 24: ModelCard and AboutData Summary

**Screening-tab ModelCard (held-out row, CV estimate with CI, calibration caveats, NC badge, generic ci95 metrics table, missing/invalid/loading states) and the fetched-verbatim AboutData section, with no 64-hex digest and no hard-coded acknowledgement**

## Performance

- **Duration:** 5 min
- **Started:** 2026-10-19T13:33:23Z
- **Completed:** 2026-10-19T13:38:27Z
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 9 (4 created, 5 modified)

## Accomplishments

- ModelCard renders the real-V0-shaped `model-card-view/1` honestly: the held-out text is shown verbatim in the single emphasised row with a neutral "not yet evaluated" / "evaluated" badge, the CV ROC-AUC always carries its 95 % CI and the card's own "model-selection estimate" label, and the calibration qualification, note and transfer_note render verbatim with `lang="en"` when present (closes the UI side of 07-REVIEW WR-04).
- Missing, invalid and loading cards all force the UNKNOWN honesty badge and replace the card body; an invalid card shows up to 3 server messages in mono `lang="en"` inside an error-dashed box. A stale card object passed with a non-ok status is not rendered.
- Evaluated Phase 16 metrics render generically as a name / value / 95 % CI table, only for entries that carry a ci95; the weights hash is only ever its 12-character prefix and any 64-hex run in any card string is cut to its prefix.
- AboutData renders the fetched acknowledgement and citation as plain `lang="en"` text nodes with no links in both UI languages; a failed fetch shows `about.error` and reopening the section refetches. The R-39 no-copy grep returns 0.

## Task Commits

1. **Task 1 (tracer): the real-V0-shaped card renders with held-out text, CV estimate and calibration caveats** - `90cecb3` (feat)
2. **Task 2 RED: failing tests for card states and the About-data section** - `d1c4d93` (test)
3. **Task 2 GREEN: missing/invalid/evaluated card states and the About-data section** - `c86f3e7` (feat)

**Plan metadata:** recorded in the following docs commit (docs: complete plan).

Tracer gate ran in its autonomous form per the user decision (2026-10-19): after the tracer commit its `<verify>` (`vitest run src/features/screening` and `tsc --noEmit`) was re-run end-to-end, passed (115 tests, tsc 0), and execution continued to the expansion task. No checkpoint was returned.

## Files Created/Modified

- `src/frontend/src/features/screening/ModelCard.tsx` - model card view and its missing/invalid/loading states
- `src/frontend/src/features/screening/ModelCard.test.tsx` - 24 tests (tracer behaviours, states, metrics table, forbidden-term rule EN/VI)
- `src/frontend/src/features/screening/AboutData.tsx` - About-data section
- `src/frontend/src/features/screening/AboutData.test.tsx` - 5 tests (verbatim EN/VI, failure + retry, VI error text, no HTML interpretation)
- `src/frontend/src/features/screening/fixtures.ts` - `evaluatedCardView`, `ncEncoderCardView`
- `src/frontend/src/features/screening/useAboutData.ts` - optional `attempt` argument for retry-on-reopen
- `src/frontend/src/styles/screening.css` - `.modelcard*` and `.about-data*` rules (spacing scale 4/8/16)
- `src/frontend/src/i18n/en.ts`, `vi.ts` - new keys (below)

## Decisions Made

- Metrics table is generic over `held_out_test` entries (object with finite `value` or `mean` and a finite two-number `ci95`); unknown shapes are skipped rather than guessed.
- The invalid-card message splitter accepts the server's `" | "` joiner as well as newlines.
- Protocol and provenance render scalar entries only, as mono `lang="en"` lines, so protocol wording is never authored in the frontend.
- When the current UI language has no `scope_statement`, the card statement falls back to the EN text and is marked `lang="en"` rather than being omitted.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] New catalogue keys needed for badge, CI, slides, loading and metrics-header text**
- **Found during:** Task 1 and Task 2 (the catalogue had no key for the held-out "not yet evaluated" / "evaluated" badge, "95% CI", the Slides row, the card loading line, the metrics table headers or the About-data loading line; the plan lists neither en.ts nor vi.ts)
- **Issue:** UI-SPEC requires these labels; hard-coding English would break the EN/VI key-parity contract and the VI toggle.
- **Fix:** Added `modelcard.ci95`, `modelcard.held_out.not_evaluated`, `modelcard.held_out.evaluated`, `modelcard.row.slides`, `modelcard.loading`, `modelcard.metrics.name`, `modelcard.metrics.value`, `about.loading` to both catalogues (VI strings are UNVERIFIED drafts like every VI string, D-44, and avoid the VI forbidden terms).
- **Files modified:** `src/frontend/src/i18n/en.ts`, `src/frontend/src/i18n/vi.ts`
- **Verification:** `i18n.test.tsx` key-parity test and the full vitest run pass; EN/VI forbidden-term test over the rendered card passes.
- **Committed in:** `90cecb3`, `c86f3e7`

**2. [Rule 2 - Missing Critical] Retry-on-reopen required a hook change**
- **Found during:** Task 2 (UI-SPEC: "Load failure: `about.error` ... with a retry on next open"; `useKeyedResource` never refetches an errored key)
- **Issue:** Without a change a failed About-data load could never recover until a full reload.
- **Fix:** `useAboutData(attempt = 0)` keys the fetch by attempt; `AboutData` bumps it from the `<details>` `onToggle` when it opens while in the error state. The default call is unchanged (existing `useScreening.test.tsx` still passes).
- **Files modified:** `src/frontend/src/features/screening/useAboutData.ts`, `AboutData.tsx`
- **Verification:** `AboutData.test.tsx` "a failed fetch renders about.error, and opening the section again retries" passes (2 fetch calls).
- **Committed in:** `c86f3e7`

**3. [Rule 2 - Missing Critical] 64-hex defence in depth**
- **Found during:** Task 1 (T-10-24-02: prefix only; the protocol and provenance rows render free card strings that could carry a digest)
- **Fix:** every card string goes through `safeText`, which cuts any 64-hex run to its 12-character prefix; tested with a leaky projection.
- **Files modified:** `src/frontend/src/features/screening/ModelCard.tsx`
- **Committed in:** `90cecb3`

---

**Total deviations:** 3 auto-fixed (1 blocking, 2 missing critical)
**Impact on plan:** All three are required for the plan's own UI-SPEC and threat-model acceptance. No scope creep; no architectural change.

## Issues Encountered

- `ScreeningOutput.tsx` (10-22) splits an invalid-card detail on newlines only while the backend joins messages with `" | "`, so the Screening card shows one mono line for a real 409. Out of scope (10-22 file); logged in `deferred-items.md` for the E2E / seeded-smoke plan. `ModelCard` handles both separators.

## Known Stubs

None. ModelCard and AboutData are not yet mounted in the Screening tab; that integration belongs to the ScreeningTab host work (logical 10-02 sub-plan), which receives `card`, `status` (`view.cardStatus`), `errorDetail` (`cardError`) and `texts` from the existing hooks and state machine.

## Threat Flags

None. No new network endpoint, auth path, file access or trust boundary; the only boundary crossed (card projection / About-data JSON into the DOM) is T-10-24-01..03 in the plan's register, all mitigated and tested (verbatim held-out/CV/calibration text, 12-char prefix with 64-hex absence, plain text nodes with no links or innerHTML).

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was needed (`.env.example` untouched).

## Verification

- `npx vitest run`: 14 files, 247 tests pass; `npx tsc --noEmit` exit 0; `npx vite build` succeeds.
- R-39 no-copy grep (`cancer.gov/tcga|NEJMp1607591`, tests excluded): 0. `grep -c "<a " AboutData.tsx`: 0. `grep -c 'data-testid="modelcard-label-source"' ModelCard.tsx`: 1.

## Next Phase Readiness

- ModelCard and AboutData are ready for the ScreeningTab host to mount (ModelCard collapsed, AboutData collapsed in every state).
- XAI-04 stays open in REQUIREMENTS.md: sibling plans in this phase declaring it have not finished (`requirements.ready-ids` reported 0/1 ready).
- Visual confirmation of layout is deferred to the browser once mounted (coverage D6).

## Self-Check: PASSED

- FOUND: ModelCard.tsx, ModelCard.test.tsx, AboutData.tsx, AboutData.test.tsx
- FOUND commits: 90cecb3, d1c4d93, c86f3e7

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
