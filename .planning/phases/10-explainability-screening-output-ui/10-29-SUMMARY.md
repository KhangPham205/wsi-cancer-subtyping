---
phase: 10-explainability-screening-output-ui
plan: 29
subsystem: ui
tags: [i18n-migration, analysis-panel, processing-panel, viewer-hud, r-44]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-07 i18n core (useT, useLang, formatPercent), 10-27 chrome catalogue and formatNumber grouping flag"
provides:
  - "AnalysisPanel, ProcessingPanel and the pre-existing WSIViewer HUD render through t() (analysis.*, processing.*, viewer.* keys)"
  - "AnalysisPanel confidence values and ProcessingPanel tissue fractions through formatPercent (EN identical to the backend display strings, VI '87,4%')"
  - "One narrow allowed_negations fragment per language in safety_texts.v0.yaml"
affects: [10-30, phase-13, phase-15]

actuals:
  tokens: 18790
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Exported EN-string constants (PHASE7_UI_STRINGS, PHASE9_UI_STRINGS) are built from the EN catalogue so the wording tests keep reading the rendered source of truth"
    - "Error fallbacks chosen at error time read the translator through a ref so a language change never re-runs a fetch effect"

key-files:
  created: []
  modified:
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/features/processing/ProcessingPanel.tsx
    - src/frontend/src/features/wsi-viewer/WSIViewer.tsx
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts
    - src/frontend/src/i18n/chrome.test.tsx
    - src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml

key-decisions:
  - "ProbabilityList keeps the backend display string as a presence gate: a class with no display string reads n/a (pre-existing test 'shows n/a for a class without a display string' stays unmodified); the shown text is formatPercent(numeric, lang)"
  - "VI draft of the Pipeline line is 'Quy trình {version}' because the catalogue test rejects an untranslated EN value; the heading VI draft needed its own negation fragment"
  - "Coordinate readout and patch/ROI coordinates stay raw integers (EN format pinned by viewer.spec); only the HUD zoom and the overlay opacity moved to formatNumber with grouping off"

patterns-established:
  - "Real components are rendered in chrome.test.tsx through vi.importActual next to the file-wide module mocks the App tests need"

requirements-completed: [XAI-05]

coverage:
  - id: D1
    description: "AI Analysis tab follows the language toggle (labels, buttons, model card line) with EN values byte-identical to the old literals"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#analysis panel confidence in VI"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx (28 pre-existing tests, unmodified)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Confidence percentages in the AI Analysis tab go through formatPercent and agree with the Screening tab (R-44); out-of-range values read n/a"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#analysis panel shows n/a for a value the shared formatter rejects"
        status: pass
    human_judgment: false
  - id: D3
    description: "ProcessingPanel and the viewer HUD strings follow the language; tissue fraction 0.345 reads 34.5% in EN and 34,5% in VI; EN coordinate readout unchanged"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/chrome.test.tsx#processing and HUD strings follow the language"
        status: pass
      - kind: e2e
        ref: "npx playwright test --project clean (viewer.spec coord-readout and zoom regexes)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Catalogue stays clean: EN/VI parity, NFC, no untranslated EN, authored-text forbidden-term check with the added negation fragments"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx (parity, NFC, untranslated, forbidden terms)"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_safety_texts_v0.py"
        status: pass
    human_judgment: false
  - id: D5
    description: "Quality of the VI drafts for the migrated strings"
    verification: []
    human_judgment: true
    rationale: "VI text is an UNVERIFIED executor draft pending medical-translator review (D-44, Q-F); no automated test can judge it"

duration: 14min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 29: Existing Chrome i18n (Analysis, Processing, Viewer HUD) Summary

**AnalysisPanel, ProcessingPanel and the WSIViewer HUD now render through t() with byte-identical EN strings and VI drafts, and every probability or tissue fraction goes through the shared formatPercent (EN "34.5%", VI "34,5%").**

## Performance

- **Duration:** 14 min
- **Started:** 2026-10-19T15:19:49Z
- **Completed:** 2026-10-19T15:33:28Z
- **Tasks:** 2 (1 tracer, 1 auto/tdd)
- **Files modified:** 7

## Accomplishments

- AnalysisPanel: every literal moved to `analysis.*` keys; `PHASE7_UI_STRINGS` and `PHASE9_UI_STRINGS` keep their exports and values, now built from the EN catalogue, so the Phase 7 wording test still reads exactly what is rendered.
- Confidence values render `formatPercent(numeric, lang)`; the backend `*_display` fields are untouched for Phases 13 and 15 and still decide whether a class has a value at all.
- ProcessingPanel and the pre-existing HUD strings moved to `processing.*` and `viewer.*` keys; tissue fractions use `formatPercent(fraction, lang, 1)` (no `* 100).toFixed` left); the EN coordinate readout `img (x, y) px` and `zoom N.NN×` are unchanged for viewer.spec.
- Tracer gate ran in autonomous form per the user decision of 2026-10-19: the tracer `<verify>` (vitest, tsc, ai safety-text tests) was re-run after the Task 1 commit, passed, and logged "Tracer verified end-to-end — expanding" before Task 2 started.

## Task Commits

1. **Task 1: AnalysisPanel renders its strings and confidence values in the selected language (tracer)** - `76e3684` (feat)
2. **Task 2: ProcessingPanel and the existing viewer HUD strings, with locale-aware fractions** - `06e8e33` (feat)

**Plan metadata:** recorded in the docs commit that follows this file.

## Files Created/Modified

- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - strings via t(), formatPercent for probabilities, exported string constants built from `en`
- `src/frontend/src/features/processing/ProcessingPanel.tsx` - strings via t(), `fractionText` helper over formatPercent with n/a fallback
- `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` - HUD strings via t(), locale-aware zoom, open-failed fallback via a translator ref
- `src/frontend/src/i18n/en.ts`, `vi.ts` - `analysis.*` (58 keys), `processing.*` (37 keys), `viewer.*` HUD (7 keys)
- `src/frontend/src/i18n/chrome.test.tsx` - `analysis panel confidence in VI`, an n/a test, `processing and HUD strings follow the language`, an n/a tissue test, catalogue check widened to the new keys; renders the real components through `vi.importActual` and a minimal OpenSeadragon stand-in
- `src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml` - two appended negation fragments (below)

## Added negation fragments (T-10-29-02, reviewed)

`allowed_negations` in `safety_texts.v0.yaml`, appended after the existing entries:

- EN `"not severity"` - covers the Phase 7 heading "Model confidence (not severity)".
- VI `"không phải mức độ nặng"` - needed because the VI heading draft "Độ tin cậy của mô hình (không phải mức độ nặng)" contains the forbidden VI term "mức độ nặng" (the plan allowed a VI fragment only if the draft needed one; it did).

Both are exact, narrow phrases that negate the term; each is a prefix of an existing longer fragment, so the backend checker (longest first) and the frontend checker (list order, longer entries first) behave identically. The forbidden-term rule itself is unchanged. Backend `test_safety_texts_v0.py`, the full src/ai suite, the backend suite and the frontend term tests all pass.

**The texts sha256 changed on purpose** (`3e3fe6591bfc6705` before; the file feeds the `st1-` and `sc1-` ETags, so cached safety-text and screening responses revalidate once). No test or document pins a literal texts sha (grep over src, experiments, docs, .planning found none); `test_sha_stable` recomputes it from the file.

XR-18: this plan created no i18n core file and no safety-texts backend file; it only appended the two data entries above to the existing YAML.

## Decisions Made

- Backend display string kept as a presence gate (see deviation 1).
- Non-percent numbers (`toFixed` for the CV mean and CI, runtime seconds, downsample) were left as they were, per the plan's "string extraction and the percent rendering" scope; in VI those still show a dot decimal. Only the HUD zoom and the overlay opacity moved to `formatNumber` (grouping off, so EN output is byte-identical), because the status bar already shows a locale-aware zoom next to the HUD one.
- Patch, job and coordinate counts stay raw integers (EN identical for any size, no grouping change).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Conflict between plan text and a pinned test] Display string kept as a presence gate for confidence values**
- **Found during:** Task 1
- **Issue:** The plan says ProbabilityList renders `formatPercent` from the numeric probabilities instead of the backend display strings, and also that all pre-existing AnalysisPanel tests pass unmodified. The pre-existing test "shows n/a for a class without a display string" gives `alpha: 0.25` a missing display string and expects `n/a`; pure `formatPercent(0.25)` would render "25.0%" and fail it.
- **Fix:** `confidenceText` returns n/a when the backend display string for that class is absent or the numeric value is missing or rejected by `formatPercent`; otherwise the text is `formatPercent(value, lang)`. EN output equals the backend display (R-44), VI follows the locale, the pinned test is untouched, and the honest "no value" semantics are preserved.
- **Files modified:** `src/frontend/src/features/analysis/AnalysisPanel.tsx`
- **Verification:** all 28 AnalysisPanel tests pass unmodified; chrome tests cover the VI value and the rejected-value n/a.
- **Committed in:** 76e3684

**2. [Rule 3 - Blocking] VI draft for the Pipeline line cannot equal EN**
- **Found during:** Task 1
- **Issue:** `i18n.test.tsx` "no untranslated EN outside allowlist" failed on `analysis.result.pipeline` with an identical VI value "Pipeline {version}".
- **Fix:** VI draft "Quy trình {version}" (the test file was not modified, so no allowlist entry was added).
- **Files modified:** `src/frontend/src/i18n/vi.ts`, `src/frontend/src/i18n/chrome.test.tsx`
- **Committed in:** 76e3684

**3. [Plan file list] chrome tests use `vi.importActual` and an OpenSeadragon stand-in**
- **Issue:** `chrome.test.tsx` mocks AnalysisPanel, ProcessingPanel and WSIViewer file-wide for the App tests; the new tests need the real components.
- **Fix:** `vi.importActual` for the three components plus a small `vi.mock("openseadragon")` in the same file; no other test file was touched, so the plan's `files_modified` list is respected.
- **Committed in:** 76e3684, 06e8e33

---

**Total deviations:** 3 (1 plan/test conflict resolved without touching the pinned test, 1 blocking test rule, 1 test-harness note)
**Impact on plan:** No scope creep; no pre-existing test was modified.

## Issues Encountered

None beyond the deviations above. The src/ai suite ran alone (4m27s, 1 expected skip); the known timing-sensitive tests did not fail.

## Verification

- `cd src/frontend && npx vitest run` - 328 passed (20 files); `npx tsc --noEmit` clean; `npx vite build` ok
- `npx playwright test --project clean` and the full `npx playwright test` - 2 passed
- `cd src/ai && ../backend/.venv/bin/python -m pytest` - passed (1 skipped, test_filelock.py:133); `tests/test_safety_texts_v0.py` passed
- `cd src/backend && .venv/bin/python -m pytest` - passed
- Acceptance: `grep -c "export const PHASE7_UI_STRINGS"` = 1, `grep -c "formatPercent("` in AnalysisPanel = 1, `grep -cE "\* *100\)\.toFixed"` in ProcessingPanel = 0; the only `style: "percent"` left is in `i18n/format.ts`

## Known Stubs

None.

## Threat Flags

None. T-10-29-01 (contradictory percentages) mitigated: both tabs use `formatPercent`, covered by the VI test. T-10-29-02 (loosened term rule) mitigated: two exact fragments listed above, term tests green in both stacks.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- All pre-existing chrome in the three components is bilingual. Remaining i18n work is outside this plan.
- Follow-up candidate: non-percent decimals in the AnalysisPanel model-card line still use `toFixed` (dot decimal in VI).

## Self-Check: PASSED

- Commits `76e3684` and `06e8e33` exist in `git log`.
- All 7 modified files exist and are committed; no file is staged outside the plan.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
