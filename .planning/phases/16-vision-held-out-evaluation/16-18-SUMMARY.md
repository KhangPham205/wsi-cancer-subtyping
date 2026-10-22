---
phase: 16-vision-held-out-evaluation
plan: 18
subsystem: frontend
tags: [frontend, model-card, held-out-block, honesty-states, a11y, i18n, d-36, ui-spec]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "heldOutGuard, buildHeldOutRows, formatCi, safeNumber, safeInteger, methodTag, HELD_OUT_BANNED_PATTERNS and the 50 modelcard.held_out.* / analysis.held_out.* keys (16-16)"
  - phase: 10-explainability-screening-output-ui
    provides: "ModelCard with the test ids modelcard, modelcard-held-out, modelcard-metrics-table, UnverifiedMark, the screening.css tokens"
provides:
  - "features/screening/HeldOutBlock.tsx: HeldOutBlock (the evaluated block), HeldOutRowState (S4 synthetic box, S5 role=alert), resolveHeldOutState (none | legacy | synthetic | invalid | evaluated)"
  - "ModelCard mounts the block between the Held-out test row and the Calibration row (metadata grid split in two lists); the Phase 10 generic table stays for older backends only"
  - "screening.css: .heldout-* rules, .analysis-held-out and .analysis-held-out-caption--caution for 16-19"
affects: [16-19 AnalysisPanel held-out line, 16-01 closure UI check]

actuals:
  tokens: 14300
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Guard-first rendering: one resolver decides the state of the whole card (row value, block, generic table), so a number is rendered only on the evaluated path"
    - "Backend prose is rendered verbatim as React text with lang=en after any 64-hex run is cut to 12 characters; catalogue strings localise; row names are composed from the metric.*, variant.* and metric_variant keys"
    - "A table caption is the honesty label: the calibration-details table repeats it, so no number sits in a table without the held-out label"

key-files:
  created:
    - src/frontend/src/features/screening/HeldOutBlock.tsx
  modified:
    - src/frontend/src/features/screening/ModelCard.tsx
    - src/frontend/src/features/screening/ModelCard.test.tsx
    - src/frontend/src/styles/screening.css

key-decisions:
  - "Legacy detection (S11): an evaluated view that carries none of the ten Phase 16 fields (label, n_patients, n_slides, n_institutions, rerun_count, evaluated_at, test_run_id, class_counts, subject and member-weights prefixes) keeps the Phase 10 behaviour, so the pre-existing 'evaluated metrics render generically' tests pass unmodified; a view with any Phase 16 field goes through the guard, so a Phase 16 card whose label was stripped is S5 (reason label), not legacy"
  - "S4 is decided before legacy: a SYNTHETIC-TESTED card with status evaluated never shows a number, not even through the Phase 10 generic table"
  - "The generic Phase 10 table now renders only in the legacy state (before, it also rendered for any status); a not-yet-evaluated card has no held-out numbers, so no existing test or real card is affected"
  - "Attention lines render for each of the three keys present on attention_checks (a null value reads n/a); an attention_checks object with none of the keys is treated like null (S8 line, no caveat), so the caveat never stands over an empty list"
  - "The calibration-details table carries the same label caption as the main table, so NLL and ECE values are never shown without the held-out label even when the main table is omitted (S6)"
  - "The CI-methods caption splits the catalogue template at {methods} so the card's method strings carry lang=en and the surrounding words keep the page language"
  - "Panel caution caption class is .analysis-held-out-caption--caution (16-19 can adopt or rename it; the plan only named .analysis-held-out)"

patterns-established:
  - "data-guard-reason on the S5 alert equals the guard reason and is never shown to the user"

requirements-completed: [EVV-03]

coverage:
  - id: D1
    description: "The ModelCard shows a labelled held-out table under the Held-out test row: caption equals the D-01 label byte for byte in EN, rows in the fixed order with EN numbers, CIs and the method tag, th scope col/row headers, small-n note"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#renders the held-out metrics table labelled held-out estimate"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#label equals the fixture label byte for byte in EN"
        status: pass
    human_judgment: false
  - id: D2
    description: "Access badge shows the real count (neutral at 1, caution border at 2, multiple-access note), rerun badge and note, and the phrase 'evaluated once' is never rendered"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#renders the real access count and never 'evaluated once' (count 1 and 2)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#rerun badge and note render for a rerun count of 1 and are absent at 0"
        status: pass
    human_judgment: false
  - id: D3
    description: "An undefined metric keeps its row with n/a and its reason (never 0, never dropped); the collapsed Calibration details hold NLL and both ECE variants with the ECE note; the CI-methods caption and the calibration and comparison notes render verbatim in lang=en; the shortcut note renders only with shortcut_review"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#undefined metric keeps its row with n/a and its reason (never 0, never dropped)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#calibration details hold NLL, both ECE variants and the ECE note, collapsed"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#the CI-methods caption lists the card's methods verbatim and the card notes render with lang=en"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#the shortcut note renders only when shortcut_review is present"
        status: pass
    human_judgment: false
  - id: D4
    description: "Attention sub-block: lines with a CI, a bare-number pointer and n/a for a missing number, each stating its direction, then the caveat; attention_checks null renders only the not-run line and the reason (S8)"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#attention lines render with a CI, with a bare number and with a missing number, then the caveat"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#attention_checks null renders only the not-run line and the card's reason, no caveat"
        status: pass
    human_judgment: false
  - id: D5
    description: "Honesty states: S4 synthetic box with no table, label or block; S5 role=alert with data-guard-reason and no numbers for the weights, label, count, n_patients and text_once rules; S6 omits the table; S0 renders neither block nor alert"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#synthetic card renders the synthetic box and no table, no label, no block"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#weights-prefix mismatch renders the alert with data-guard-reason and no numbers"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#a failed %s rule renders the alert and no numbers"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#no usable metric: the table is omitted, the block keeps its heading and the small-n note (S6)"
        status: pass
    human_judgment: false
  - id: D6
    description: "Provenance is a collapsed --mono disclosure with the run id, evaluated-at, three 12-character prefixes and class counts, n/a for a missing value; no TCGA barcode, 64-hex, slide_/pat_ id, file extension or path-like value in the rendered block in EN or VI, and a full digest sent as a prefix or inside backend prose is cut to 12 characters"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#provenance is a collapsed disclosure with the run id, time, three 12-hex prefixes and the class counts"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#the rendered block contains no barcode, 64-hex, slide or patient id, file extension or path (%s)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#a full digest sent as a prefix is cut to 12 characters and a digest in backend prose is cut too"
        status: pass
    human_judgment: false
  - id: D7
    description: "VI renders the UnverifiedMark at the block heading and the decimal comma (0,857); no catalogue string in the rendered block matches HELD_OUT_BANNED_PATTERNS, better, worse, significan* or the forbidden-term lists in EN or VI"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#VI: the unverified marker sits at the heading and numbers use the decimal comma"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/ModelCard.test.tsx#no string rendered in the block matches a banned pattern (%s)"
        status: pass
    human_judgment: false
  - id: D8
    description: "Styling holds at the 380px column in EN and VI: the 4-column table fits without horizontal scroll, long VI badges wrap, nested summaries are at least 28px high, diacritics are not clipped"
    verification: []
    human_judgment: true
    rationale: "Layout and clipping are not asserted by jsdom; the UI-SPEC records these as UAT-screenshot backstops (H3 overflow, H4 overflow, diacritics) confirmed at the 16-02/16-01 closure on the real cards"
  - id: D9
    description: "CSS rules use only Phase 10 tokens and sizes (11/12 px, weights 400/600, no --ok, no colour on values)"
    verification:
      - kind: command
        ref: "grep -A8 '\\.heldout-' src/frontend/src/styles/screening.css | grep -c 'var(--ok)' (prints 0); grep -c 'var(--ok)' screening.css (prints 0)"
        status: pass
    human_judgment: false

duration: about 14min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 18: ModelCard held-out block Summary

**The Phase 10 ModelCard now renders the evaluated held-out block under the Held-out test row: a label-captioned table of fixed-order metrics with CIs, access and rerun badges, notes, collapsed calibration details, attention lines with the caveat and a collapsed provenance disclosure, with the synthetic box and a role=alert box replacing every number whenever the card is synthetic or the client guard fails**

## Performance

- **Duration:** about 14 min (start time was not captured at spawn, so this is an estimate)
- **Completed:** 2026-10-21
- **Tasks:** 3 (a tracer and two TDD tasks), 5 commits
- **Files:** 4 (1 created, 3 modified; all declared in the plan)

## Accomplishments

- **Evaluated block (D-36).** `HeldOutBlock` renders the `h3`, the access badge (neutral at 1, caution border above 1), the rerun badge and note, the multiple-access caution note, the table whose caption is the label (`modelcard-held-out-label`, equal to the D-01 label byte for byte in EN), `th scope` headers, fixed-order rows from `buildHeldOutRows` with `formatCi` and the method tag, the CI-methods caption, the calibration and comparison notes verbatim in `lang="en"`, the always-present small-n note, the shortcut note (only with `shortcut_review`), the attention sub-block and the provenance disclosure.
- **Honesty states.** `resolveHeldOutState` decides the whole card: S0 no block; S4 the synthetic box in the row value, no table, no label; S5 a `role="alert"` box with `data-guard-reason` and no number; S6 table omitted; S7 an undefined row keeps `n/a` and its reason; S8 only the not-run line and reason; S9 the shortcut note; S11 the Phase 10 generic table for an older backend.
- **Attention and provenance.** Lines read `0.412 (95 % CI 0.301 to 0.523)`, `0.150 (95 % CI in the held-out report)` for a bare number, `n/a` for a missing one, each followed by its direction sentence, then the caveat. Provenance shows the run id, evaluated-at, three 12-character prefixes (a longer string is cut) and `LUAD 15 · LUSC 15`.
- **Styling.** `.heldout-*` rules only, appended to `screening.css` with the Phase 10 tokens and sizes; plus `.analysis-held-out` and `.analysis-held-out-caption--caution` for 16-19.

## Task Commits

1. **Task 1: Evaluated block, label caption, table, small-n note (tracer)** - `ef8ecf6` (feat). The tracer verify (`vitest ModelCard.test.tsx`, `tsc --noEmit`) passed before the commit and the full ModelCard suite was green, so expansion went ahead.
2. **Task 2: Honesty states, badges, notes, calibration details, attention lines (TDD)**
   - RED: `f60f34f` (test) - 14 tests failed
   - GREEN: `a166f28` (feat)
3. **Task 3: Provenance, privacy, VI and banned-phrase checks (TDD)**
   - RED: `8bb6a92` (test) - 2 tests failed
   - GREEN: `9803092` (feat)

**Plan metadata:** the docs commit that carries this file.

## Files Created/Modified

- `src/frontend/src/features/screening/HeldOutBlock.tsx` - the block, the S4/S5 row state, the state resolver, row-name composition, attention and provenance sub-components
- `src/frontend/src/features/screening/ModelCard.tsx` - mounts the block, splits the grid in two lists around it, routes the row value by state, keeps the generic table for legacy cards only
- `src/frontend/src/features/screening/ModelCard.test.tsx` - 27 new tests, fixtures built inside the test file (fixtures.ts is outside the plan's files)
- `src/frontend/src/styles/screening.css` - `.heldout-*`, `.modelcard__grid--after-block`, `.analysis-held-out`, `.analysis-held-out-caption--caution`

## Decisions Made

See `key-decisions` above. The two that matter most for review: legacy cards (no Phase 16 field) keep the Phase 10 table so the Phase 10 tests stand unmodified, while any card with a Phase 16 field is guard-checked; and a synthetic evaluated card shows no number on any path.

## Verification

- Frontend suite before: **372 passed in 22 files** (16-16). After: **399 passed in 22 files** (+27, all in `ModelCard.test.tsx`: 24 tests before this plan, 51 after).
- `npx tsc --noEmit` clean; `npx vite build` built (chunk-size warning is pre-existing). Full run log: scratchpad `16-18-full.txt`.
- Acceptance greps: `modelcard-held-out-block` in `HeldOutBlock.tsx` 1; `toFixed(` 0; `role="alert"` 1; `modelcard-held-out-provenance` 1; `var(--ok)` after `.heldout-` 0 and in `screening.css` 0; `.analysis-held-out` 2 (at least 1); no `dangerouslySetInnerHTML`; no `evaluated once` and no 64-hex literal in `HeldOutBlock.tsx`.
- The Phase 10 test `ModelCard.test.tsx:312` (malformed entries) and the other 24 pre-existing ModelCard tests pass unmodified; the AnalysisPanel tests pass (untouched).
- Playwright and the backend and Python suites were not run (not touched). Held-out test untouched: no real data, `data/eval_locks/` not accessed.

## Deviations from Plan

### Interpretations (no code deviation)

**1. [Interpretation] Task 2 and 3 tests that pass at RED**
- The tracer already built the badges, label table and VI marker, and the privacy and banned-pattern tests scan the finished block, so some Task 2 and Task 3 tests (label byte for byte, S0, S6, the VI marker, the privacy scan before provenance existed) passed on first run. RED commits carry the genuinely failing ones (14 and 2); the others are regression pins.

**2. [Interpretation] Legacy state (S11)**
- The plan says the held-out table "replaces" the generic one for evaluated cards. The pre-existing Phase 10 tests build an evaluated card with no label or n_patients and expect the generic table and badge, and the UI-SPEC S11 keeps Phase 10 behaviour for older backends. The resolver therefore treats an evaluated view with no Phase 16 field as legacy; a view with any Phase 16 field is guarded. Documented in key-decisions.

**3. [Interpretation] Test ids beyond the plan's list**
- Added `modelcard-held-out-access-multiple`, `-rerun-note`, `-reason`, `-ci-methods`, `-calibration-note`, `-comparison-note`, `-synthetic`, `-invalid` for the notes and S4/S5 boxes the plan describes without ids. No existing id was renamed.

**Total deviations:** 0 auto-fixed, 3 interpretations. **Impact:** none on scope; no file outside the plan's list was touched.

## Issues Encountered

None.

## Known Stubs

None. Every rendered value comes from the card view; nothing is hardcoded or mocked in the component.

## Threat Flags

None. No new route, setting, auth path or file access. T-16-58 (guard, S5 alert with no numbers), T-16-59 (12-hex prefixes and DOM scan), T-16-60 (banned-pattern test over the rendered block) and T-16-61 (React text nodes only, no `dangerouslySetInnerHTML`) are mitigated by tests.

## Next Phase Readiness

16-19 (AnalysisPanel line) can rely on `.analysis-held-out` (block, 4px top margin, `--text`, tabular numerals) and `.analysis-held-out-caption--caution` (the 3px caution bar caption) already in `screening.css`. The manual UI check (EN and VI at 380px and a widened column, about 31px nested summary height against the 28px control minimum, VI diacritics) stays with the 16-01 closure, as the UI-SPEC records.

## Self-Check: PASSED

- Created file present: `src/frontend/src/features/screening/HeldOutBlock.tsx`.
- Commits in git log: ef8ecf6, f60f34f, a166f28, 8bb6a92, 9803092.
- Full vitest 399 passed in 22 files, `tsc --noEmit` clean, `vite build` built, after the last commit.
