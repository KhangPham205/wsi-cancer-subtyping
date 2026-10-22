---
phase: 16-vision-held-out-evaluation
plan: 19
subsystem: frontend
tags: [frontend, analysis-panel, held-out-line, honesty-states, i18n, d-36, ui-spec]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "heldOutGuard, safeNumber, safeInteger and the analysis.held_out.* / modelcard.held_out.access_multiple / modelcard.held_out.synthetic keys (16-16); ModelInfo.held_out_roc_auc, held_out_test_access_count, held_out_rerun_count in api.ts (16-14, 16-16)"
  - phase: 16-vision-held-out-evaluation
    provides: ".analysis-held-out and .analysis-held-out-caption--caution rules in screening.css (16-18)"
  - phase: 10-explainability-screening-output-ui
    provides: "AnalysisPanel ModelCardSummary with the analysis-held-out-status span, PHASE7_UI_STRINGS, UnverifiedMark, the i18n provider (10-29)"
provides:
  - "AnalysisPanel ModelCardSummary: the block-level analysis-held-out line (Held-out ROC-AUC with CI, patients and access count), the recomputed suffix, the analysis-held-out-caption paragraph with the multiple-access sentence on the caution tint, the synthetic replacement string and the VI UnverifiedMark"
  - "panelHeldOut(): the panel twin of the ModelCard guard, built on heldOutGuard, so a number appears only for a TRAINED-ON-REAL card with a finite value, two finite CI bounds, n_patients >= 1, an integer access count >= 1 and the held-out label"
affects: [16-02 and 16-01 closure UI check, 16-20]

actuals:
  tokens: 9000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Guard-first rendering on the panel: the evaluated state is decided once (synthetic, guard-passed numbers, or the unchanged Phase 7 string), and a number is built only on the guard-passed path"
    - "Reuse over reimplementation: the panel builds a minimal HeldOutTestView and calls the shared heldOutGuard, so the card and the panel cannot drift"
    - "One paragraph, one formatter: the CV clause moved from toFixed to safeNumber so a VI paragraph never mixes decimal separators"

key-files:
  created: []
  modified:
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/features/analysis/AnalysisPanel.test.tsx

key-decisions:
  - "The panel runs the shared heldOutGuard with a minimal view (status, access count, label and n_patients from held_out_roc_auc, honesty level from the card summary, no weights prefix and no card text), so rules 1-4 apply and rules 5-6 are skipped because the panel has neither input; the plan's truth list names value, CI, n, count and honesty, and the label rule of the UI-SPEC guard comes with the shared function (stricter, never looser)"
  - "S4 is decided before the guard, and only for an evaluated status: a SYNTHETIC-TESTED card that is not yet evaluated stays S0 (the unchanged not-yet-evaluated string); an evaluated synthetic card shows the synthetic string and no caption"
  - "The access_multiple sentence sits in the caption paragraph itself, so the paragraph takes the 16-18 class analysis-held-out-caption--caution (tint, 3px bar, --text colour); the plain caption keeps `processing-stat muted`"
  - "The UnverifiedMark is shown when lang is vi and VI_REVIEW.status is not REVIEWED (the HeldOutBlock rule), inside the evaluated span so it closes the line; the synthetic and fallback strings carry no mark"
  - "The CV clause was moved to safeNumber in the same edit (UI-SPEC default); EN output is unchanged ('0.900', '0.850-0.950'), VI now reads '0,900' and '0,850-0,950'"

patterns-established:
  - "The panel fallback is byte-identical: PHASE7_UI_STRINGS.heldOutEvaluated joined by ' · ', checked by an it.each over ten distinct guard failures"

requirements-completed: [EVV-03]

coverage:
  - id: D1
    description: "An evaluated TRAINED-ON-REAL model shows the block-level analysis-held-out line 'Held-out ROC-AUC 0.857 (95 % CI 0.712-0.951) · 30 patients, site-disjoint · test accessed 1 time(s)' with the caption paragraph directly below naming both estimates"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows the held-out ROC-AUC with CI, n and access count when evaluated"
        status: pass
    human_judgment: false
  - id: D2
    description: "rerun_count > 0 appends the recomputed suffix; an access count above 1 renders the real count and adds access_multiple to the caption on the caution tint; count 1 and 0 reruns add neither"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows a recomputed count and the multiple-access caption"
        status: pass
    human_judgment: false
  - id: D3
    description: "A SYNTHETIC-TESTED evaluated card replaces the line with the synthetic string: none of the fixture's digits and no caption appear anywhere in the panel"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#never shows numbers for a synthetic card"
        status: pass
    human_judgment: false
  - id: D4
    description: "A failed guard, a null CI or value, an absent or null held_out_roc_auc, a zero or absent or non-integer access count, zero patients, a wrong label or a non-TRAINED-ON-REAL card keep the byte-identical Phase 7 evaluated string, inline, with no number and no caption; the existing 'states CI n/a and an evaluated held-out status without inventing numbers' test passes unmodified"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#keeps the unchanged evaluated string when the guard fails or the CI is missing (10 cases)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#states CI n/a and an evaluated held-out status without inventing numbers"
        status: pass
    human_judgment: false
  - id: D5
    description: "VI renders a decimal comma in the held-out line and in the CV clause of the same paragraph, and the UnverifiedMark closes the evaluated line"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#renders a decimal comma and the UNVERIFIED marker in VI"
        status: pass
    human_judgment: false
  - id: D6
    description: "Whole-suite regression: every pre-existing AnalysisPanel test passes unmodified, vitest, tsc, vite build and the Playwright suite are green"
    verification:
      - kind: command
        ref: "cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test"
        status: pass
    human_judgment: false
  - id: D7
    description: "The evaluated line wraps to about two lines and the caption to about three at the 380px right column in EN and VI, with no truncation and no clipped diacritics"
    verification: []
    human_judgment: true
    rationale: "Layout and clipping are not asserted by jsdom; the UI-SPEC records H1 overflow and VI diacritics as UAT-screenshot backstops confirmed at the 16-02/16-01 closure on a real evaluated card (the .analysis-held-out rules from 16-18 use overflow-wrap: anywhere and no nowrap)"

duration: about 12min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 19: AnalysisPanel held-out line Summary

**The AnalysisPanel model-card line now shows the held-out ROC-AUC with its 95 % CI, patient count and access count as a block-level line plus a caption naming both estimates, behind the shared heldOutGuard, with the recomputed suffix, a caution-tinted multiple-access sentence, a synthetic replacement, a byte-identical fallback for every failed guard, and a decimal comma plus UnverifiedMark in VI**

## Performance

- **Duration:** about 12 min (start time was not captured in a shell variable, so this is an estimate)
- **Completed:** 2026-10-21
- **Tasks:** 2 (a tracer and a TDD task), 3 code commits
- **Files:** 2 modified (both declared in the plan; `screening.css` was not touched, the 16-18 rules were adopted as they are)

## Accomplishments

- **Evaluated line (D-36).** For an evaluated card that passes the guard, the " · " separator is dropped and the `analysis-held-out-status` span becomes block-level (`analysis-held-out`, `--text`), showing `analysis.held_out.line` with numbers through `safeNumber` (three decimals) and `safeInteger`. The caption paragraph `analysis-held-out-caption` follows directly below the line and states that the held-out estimate is separate from the model-selection estimate and that the small test set cannot rank models (T-16-63).
- **Disclosure states.** `rerun_count > 0` appends ` · recomputed {count} time(s)`; an access count above 1 renders the real count and adds the `access_multiple` sentence to the caption paragraph, which then carries the 16-18 caution tint class.
- **Honesty fallbacks.** A SYNTHETIC-TESTED evaluated card shows `modelcard.held_out.synthetic` and no number or caption (S4). Any guard failure, null CI or value, absent field, bad count, zero patients, wrong label or non-TRAINED-ON-REAL card keeps the Phase 7 string `Held-out test: evaluated` byte for byte, inline, with no number (S5, S6, S11, E16-4). S0 and the card-missing state are unchanged (T-16-62).
- **VI.** Decimal comma in the line, `UnverifiedMark` closing the evaluated line, and the CV clause of the same paragraph moved from `toFixed` to `safeNumber`, so one paragraph never mixes decimal separators (EN output unchanged).

## Task Commits

1. **Task 1: The evaluated held-out line with CI, n and access count (tracer)** - `2f3138b` (feat). The tracer verify (`vitest AnalysisPanel.test.tsx`, `tsc --noEmit`) passed before the commit and was re-run green, so expansion went ahead.
2. **Task 2: Reruns, multiple access, synthetic, fallback and VI (TDD)**
   - RED: `cc99eb3` (test) - 3 tests failed (rerun suffix and caution caption, synthetic string, VI marker and CV decimal comma); the 10 fallback cases passed at RED because the Task 1 guard already protects them, and stay as regression tests
   - GREEN: `fb75d14` (feat)

**Plan metadata:** the docs commit that carries this file.

## Test results

- vitest: 413 passed in 22 files (399 before; +14 in `AnalysisPanel.test.tsx`: 1 tracer, 3 behaviour tests and 10 fallback cases, the VI test and the recomputed/synthetic tests included)
- `tsc --noEmit`: clean
- `vite build`: built, only the existing chunk-size warning
- Playwright: 20 passed (1.1 min), no existing e2e test conflicts with the Phase 16 panel line

## Files Created/Modified

- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - `panelHeldOut` guard wrapper, `ModelCardSummary` rewritten around it (line, caption, synthetic, fallback, VI mark, CV formatter)
- `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` - a Phase 16 describe with `heldOutModel`/`renderPanel` helpers; no pre-existing test edited (only the import lines gained `within`, `en`, `I18nProvider`, `LANG_STORAGE_KEY`, `Lang`)

## Decisions Made

See `key-decisions` in the frontmatter. In short: the shared `heldOutGuard` is reused on a minimal view (so the label rule applies too); S4 is evaluated-only; the caution sentence lives in the caption paragraph; the VI mark follows the HeldOutBlock rule; the CV clause uses the same formatter.

## Deviations from Plan

None - plan executed exactly as written.

Two implementation notes, neither a deviation: the guard includes the UI-SPEC label rule (the plan's truth list names the other five checks; the shared function is stricter, never looser), and the plan's tracer acceptance grep `grep -c "analysis-held-out-caption"` prints 1 as required.

## TDD Gate Compliance

Task 2 carries the gate: `test(16-19)` commit `cc99eb3` (3 failing for the right reasons) precedes `feat(16-19)` commit `fb75d14`. Task 1 is a tracer (not `tdd="true"`): test and implementation landed together in `2f3138b`, with the test written and seen failing first.

## Issues Encountered

None.

## Known Stubs

None.

## Threat Flags

None - the plan adds no network endpoint, auth path or file access; the only new surface is the `/api/models` fields already covered by T-16-62 and T-16-63.

## Next Phase Readiness

16-20 (no shared files) is independent. The closure UI check (16-02/16-01) should look at the panel line on a real evaluated card at 380px in EN and VI (D7 backstop).

## Self-Check: PASSED

- `src/frontend/src/features/analysis/AnalysisPanel.tsx` and `AnalysisPanel.test.tsx` modified and committed; commits `2f3138b`, `cc99eb3`, `fb75d14` present in `git log`
- `grep -c "analysis-held-out-caption" AnalysisPanel.tsx` prints 1; no `evaluated once` and no new `toFixed(` in the held-out code
- `vitest run` 413 passed, `tsc --noEmit` clean, `vite build` built, `playwright test` 20 passed
