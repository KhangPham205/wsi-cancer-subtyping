---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 30
subsystem: ui
tags: [gap-closure, gap-4, wr-07, wr-08, analysis-panel, d-37, display-rule, honesty-line]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-11/07-12 calibrated probabilities and AnalysisPanel confidence UI; 07-26 contract-derived model card"
provides:
  - "InferenceResult.class_probabilities_display and calibrated_class_probabilities_display (D-37 strings from format_confidence_percent, for stored and fresh results)"
  - "AnalysisPanel percentages rendered only from backend display strings, n/a for a missing one"
  - "ModelCardLine that never throws on a null or non-finite CV mean or CI bound"
  - "Explicit 'No model card: performance not documented' line for a model without a valid card"
affects: [GAP-5 visual check, first real registration, 07-31, 07-32]

actuals:
  tokens: 4500
  tasks: 2
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Backend renders user-facing percentages (D-37); the frontend displays strings and never formats probabilities"
    - "Display maps are always derived from stored numbers in _result_fields; stored display text is ignored"

key-files:
  created: []
  modified:
    - src/backend/app/schemas/analysis.py
    - src/backend/app/services/analysis_service.py
    - src/backend/tests/test_analysis_api.py
    - src/frontend/src/services/api.ts
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/features/analysis/AnalysisPanel.test.tsx

key-decisions:
  - "Display maps are derived from the stored numeric maps on every read (stored display text is ignored), so legacy results get correct strings too"
  - "A map with any missing, non-finite or out-of-range value is null, and the panel then shows 'n/a' per class rather than an invented 0.0%"
  - "cv_estimate mean and ci95 bounds typed nullable in api.ts to match what the backend can send (needed for the WR-08 crash-guard test to typecheck)"
  - "Line 491 (now 506) describeRuntime toFixed(1) left unchanged by user decision at the tracer gate"

patterns-established:
  - "No TypeScript percentage formatter in Phase 7 (D-37); toFixed(1) is allowed only for the CSS bar width"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "API InferenceResult carries D-37 display strings for raw and calibrated probabilities (0.8205 -> 82.1%, 0.0075 -> 0.7%, null when any value is invalid), no 'calibrated' key, API still does not import torch"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_inference_result_carries_d37_display_strings"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_api_process_does_not_import_torch"
        status: pass
    human_judgment: false
  - id: D2
    description: "Panel shows every percentage from the backend display string and 'n/a' for a class without one"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#renders backend display strings instead of float rounding"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows n/a for a class without a display string"
        status: pass
    human_judgment: false
  - id: D3
    description: "ModelCardLine does not crash on a null CV mean or CI and renders 'CV ROC-AUC n/a' / 'CI n/a'"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#does not crash when the CV mean or CI is missing"
        status: pass
    human_judgment: false
  - id: D4
    description: "A model without a card shows 'No model card: performance not documented'; D-34 wording test still clean"
    requirement: "BAS-04"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#states that a model without a card has no documented performance"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows temperature-calibrated model confidence, scope and held-out-not-evaluated line"
        status: pass
    human_judgment: false
  - id: D5
    description: "Panel layout and wording of the percentages and honesty line as seen by a user in GAP-5"
    verification: []
    human_judgment: true
    rationale: "Visual adequacy of the panel before the first real registration is the GAP-5 human check; no test asserts it"

duration: 38min
completed: 2026-10-16
status: complete
---

# Phase 7 Plan 30: AnalysisPanel D-37 display strings and honesty line Summary

**Backend-rendered D-37 percentage strings (format_confidence_percent) shown verbatim by the AnalysisPanel with n/a fallback, plus a ModelCardLine that cannot crash on a null CV number and an explicit no-card honesty line**

## Performance

- **Duration:** 38 min
- **Started:** 2026-10-16T16:21:00Z
- **Completed:** 2026-10-16T16:59:00Z
- **Tasks:** 2
- **Files modified:** 6

## Accomplishments
- `InferenceResult` gained optional `class_probabilities_display` and `calibrated_class_probabilities_display`; `analysis_service._display_percents` builds them with `wsi_ai.inference.results.format_confidence_percent(v, "en")` from the stored numbers for stored and fresh results alike (None for a non-mapping or any invalid value). The API process still does not import torch.
- `AnalysisPanel` shows each percentage from those strings (`display?.[name] ?? "n/a"`); the numeric value only drives the CSS bar width when finite and in [0, 1]. No TypeScript percentage formatter was added (D-37).
- `ModelCardLine` guards the CV mean and both CI bounds with `Number.isFinite`; a null mean reads "CV ROC-AUC n/a" and a missing CI reads "CI n/a", and the rest of the panel stays rendered (WR-08, T-07-108).
- A model with `honesty_level` null now shows "No model card: performance not documented" in `analysis-model-card-line` (T-07-109). The D-34 wording test covers the new strings and stays clean.

## Task Commits

Each task was committed atomically (both are TDD, so each has a RED and a GREEN commit):

1. **Task 1: D-37 display strings end to end (tracer)** - `28176b7` (test, RED), `7aeb514` (feat, GREEN)
2. **Task 2: ModelCardLine crash guard, no-card honesty line and vitest coverage** - `51a013c` (test, RED), `9a5e002` (feat, GREEN)

**Plan metadata:** committed separately (docs: complete plan)

## Files Created/Modified
- `src/backend/app/schemas/analysis.py` - two optional display-string fields on `InferenceResult`
- `src/backend/app/services/analysis_service.py` - `_display_percents` and display maps in `_result_fields`
- `src/backend/tests/test_analysis_api.py` - `test_inference_result_carries_d37_display_strings` and related cases
- `src/frontend/src/services/api.ts` - display fields on `InferenceResult`; nullable `cv_estimate` mean and CI bounds
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - `notAvailable` and `noModelCard` strings, `ProbabilityList` display prop, guarded `ModelCardLine`
- `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` - fixtures gain display maps; four new cases (14 `it(` lines, up from 10 before this plan's additions)

## Decisions Made
- Display maps are always derived from stored numbers, never trusted from stored text, so legacy results render correctly.
- Per the plan, calibrated-ness is still decided only by `modelConfidence()`; the panel only picks which display map to show.
- `cv_estimate.mean` and `ci95` bounds were typed nullable in `api.ts` (see Deviations).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Widened `cv_estimate` types in api.ts**
- **Found during:** Task 2 (GREEN)
- **Issue:** `cv_estimate.mean: number` and `ci95: [number, number]` could not express the null values the WR-08 test (and the backend) can supply, so the null-CV test would not typecheck under `tsc --noEmit`. `api.ts` is not in Task 2's file list.
- **Fix:** `mean: number | null`, `ci95: [number | null, number | null] | null`. The panel guards with `Number.isFinite`.
- **Files modified:** `src/frontend/src/services/api.ts`
- **Verification:** `npx tsc --noEmit` and vitest green
- **Committed in:** `9a5e002`

### Acceptance-criterion mismatch (decided by the user)

**2. Task 1 criterion `grep -n "toFixed(1)" AnalysisPanel.tsx prints at most one line`**
- **Found during:** Task 1 tracer gate
- **Issue:** The grep prints two lines: line 366 (CSS bar width, intended) and line 506 (formerly 491; pre-existing `describeRuntime` runtime-seconds label `secs.toFixed(1) s`, not a percentage, outside this plan's scope).
- **Decision:** The user chose to LEAVE `describeRuntime` unchanged at the tracer gate. The literal criterion is not met; its intent (no displayed percentage uses `toFixed`) is met.
- **Files modified:** none

---

**Total deviations:** 1 auto-fixed (1 blocking), 1 user-decided literal-criterion mismatch
**Impact on plan:** No scope creep; the type widening is required for correctness of the typed test and matches real backend output.

## Issues Encountered
- Between Task 1 and Task 2 the vitest suite was red (3 failed) because old fixtures expected "75.0%" and "60.0%" without display maps; this was the planned hand-off, fixed by Task 2's fixture updates.

## Verification Results
- `npx vitest run`: 24 passed (4 files); `npx tsc --noEmit`: clean; `npx vite build`: built.
- Backend `pytest -q` (full suite): exit 0 (one pre-existing skip: Phase 7 real V0 prerequisite, no registered V0 model).
- `npx playwright test`: 1 passed.
- Acceptance: `format_confidence_percent` appears 2 times in `analysis_service.py`; `it(` count in the panel test rose by 4.

## Known Stubs
None.

## Threat Flags
None. The new API fields are strings only (T-07-110); the privacy scan tests stayed green.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- The panel surface checked in GAP-5 now shows D-37 percentages, cannot crash on a missing CV number, and states when a model has no card.
- No blockers. No new `WSI_*` settings.

## Self-Check: PASSED
- Commits 28176b7, 7aeb514, 51a013c, 9a5e002 exist in `git log`.
- All modified files exist on disk.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-16*
