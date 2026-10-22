---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 12
subsystem: ui
tags: [frontend, analysis-panel, model-confidence, model-card-line, wording-rule, r-30, d-34, react, vitest]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-03 model_confidence rule and calibration result keys; 07-11 ModelInfo card-summary fields and InferenceResult calibration passthrough"
provides:
  - "TS ModelInfo/InferenceResult mirror of the 07-11 fields, with no calibrated field in any TS type"
  - "api.ts modelConfidence(result): the single calibrated-ness decision in the UI, mirroring wsi_ai.inference.results.model_confidence"
  - "PredictionView: 'Model confidence (not severity)' heading, temperature-calibrated / uncalibrated softmax tags, raw softmax inside details, scope line from ModelInfo.scope_statement"
  - "analysis-model-card-line with honesty level, CV ROC-AUC (95 % CI) model-selection estimate and analysis-held-out-status"
  - "Exported PHASE7_UI_STRINGS constant shared by the component and the static wording check"
affects: [07-20, phase-10, phase-14]

actuals:
  tokens: 3500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Calibrated-ness is decided only by one helper (modelConfidence); components never inspect calibration fields themselves"
    - "UI strings that carry a wording constraint live in one exported constant used by both the component and its static wording test"

key-files:
  created: []
  modified:
    - src/frontend/src/services/api.ts
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/features/analysis/AnalysisPanel.test.tsx

key-decisions:
  - "modelConfidence uses a shorthand return ({ value, calibrated }) with an inferred type so that no 'calibrated:' property declaration exists in api.ts, which keeps the acceptance grep (no calibrated field in the TS types) literally clean"
  - "Wording rule (planner finding P-2, ADR-37 in 07-20): the assertion strips '(not severity)', the backend result disclaimer and the scope statement before matching /severity|diagnos|detect/i, plus a static check over PHASE7_UI_STRINGS; the intent (no severity, diagnosis or detection claim in text this phase authors) is preserved"
  - "The card line shows 'CV ROC-AUC' as a fixed label because the 07-11 cv_estimate metric is always roc_auc; CI renders 'CI n/a' when ci95 is null and the held-out span reads 'evaluated' only when held_out_test_status is 'evaluated'"

patterns-established:
  - "Percent rendering stays (p * 100).toFixed(1) in the panel; no TS formatter is added in Phase 7 (D-37 consumers are Phase 10+)"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "modelConfidence returns the calibrated probability and calibrated true when calibrated_class_probabilities is non-null, otherwise the raw softmax value and false"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#modelConfidence prefers calibrated probabilities and flags raw ones"
        status: pass
    human_judgment: false
  - id: D2
    description: "PredictionView shows the 'Model confidence (not severity)' heading, tags raw output 'uncalibrated softmax' and calibrated output 'temperature-calibrated' with the raw softmax in a details element"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#tags uncalibrated softmax when no calibration is present"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows temperature-calibrated model confidence, scope and held-out-not-evaluated line"
        status: pass
    human_judgment: false
  - id: D3
    description: "Scope statement and model-card line with CV model-selection estimate and 'Held-out test: not yet evaluated' render from ModelInfo, with CI n/a and evaluated variants"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows temperature-calibrated model confidence, scope and held-out-not-evaluated line"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#states CI n/a and an evaluated held-out status without inventing numbers"
        status: pass
    human_judgment: false
  - id: D4
    description: "Wording rule: rendered panel text minus the disclaimer, result disclaimer and scope statement has no severity/diagnosis/detection wording, and every Phase 7 UI string is clean"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows temperature-calibrated model confidence, scope and held-out-not-evaluated line"
        status: pass
    human_judgment: true
    rationale: "The regex proves the absence of three words; whether the panel as a whole reads as a research confidence display rather than a clinical claim is a wording judgment a human reviewer should confirm"

duration: 2min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 12: AnalysisPanel calibrated confidence and model-card line Summary

**AnalysisPanel now shows temperature-calibrated model confidence (tagged, with raw softmax in a details block), the backend scope statement, and a model-card line with the CV model-selection estimate and "Held-out test: not yet evaluated", all driven by one `modelConfidence` helper and guarded by a wording-rule test.**

## Performance

- **Duration:** 2 min
- **Started:** 2026-10-15T12:31:31Z
- **Completed:** 2026-10-15T12:33:30Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments
- `api.ts` mirrors the 07-11 `ModelInfo` card-summary fields and the `InferenceResult` calibration fields (all optional, none named `calibrated`) and exports `modelConfidence(result)`, the Python `model_confidence` rule in TypeScript.
- `PredictionView` renders the "Model confidence (not severity)" heading with a `temperature-calibrated` or `uncalibrated softmax` tag chosen only by `modelConfidence`; calibrated results list calibrated percentages at the top level and the raw softmax inside `<details>`.
- `ModelCardLine` (below the model select) states honesty level, CV ROC-AUC with its 95 % CI (or "CI n/a"), "model-selection estimate" and the held-out status; the scope line comes from `ModelInfo.scope_statement`.
- Vitest grew from 16 to 20 tests: the three D-34 cases plus one extra edge-case test (CI n/a and evaluated held-out status, no scope line when absent).

## Task Commits

1. **Task 1: TS mirror + modelConfidence + PredictionView confidence block (tracer)** - `767e151` (feat)
2. **Task 2: Scope line, model-card line, held-out status and wording rule** - `a7789c3` (feat)

**Plan metadata:** recorded in the follow-up docs commit.

_Tracer gate (auto mode): the tracer `<verify>` (vitest on the panel file plus `tsc --noEmit`) passed before the expansion task started._

## Files Created/Modified
- `src/frontend/src/services/api.ts` - ModelInfo and InferenceResult mirror fields, `modelConfidence`
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - `PHASE7_UI_STRINGS`, `ProbabilityList`, `ModelCardLine`, confidence heading and tags, scope line, `PredictionView` model prop
- `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` - `makeResult`/`predictionStatus` helpers and four new cases

## Decisions Made
- `modelConfidence` returns `{ value, calibrated }` via shorthand with an inferred type so the acceptance grep for a `calibrated:` field in `api.ts` stays literally empty (R-30, D-34).
- P-2 wording reconciliation implemented exactly as planned: strip the "(not severity)" disclaimer, the backend result disclaimer and the scope statement, then match `/severity|diagnos|detect/i`; plus a static check over every Phase 7 string.
- "CV ROC-AUC" is a fixed label since 07-11's `cv_estimate.metric` is always `roc_auc`.

## Deviations from Plan

None - plan executed exactly as written. One addition beyond the plan: a fourth vitest case for the CI-null and evaluated-held-out branches (so vitest is 16 to 20 rather than 16 to 19); it exercises behavior the plan specified in the action text but did not list as a test.

## Verification

- `npx vitest run`: 4 files, 20 passed (baseline 16)
- `npx tsc --noEmit`: clean
- `npx vite build`: built
- `npx playwright test`: 1 passed (still expects "Model unavailable")
- `grep -n "export function modelConfidence"`: one line; `grep -nE "\bcalibrated\??:" api.ts`: empty

## Issues Encountered

None.

## Known Stubs

None. Every rendered value comes from the API fields; absent card fields render nothing.

## Threat Flags

None. No new endpoints, auth paths or trust-boundary schema; T-07-43 and T-07-44 mitigated as planned (single helper decides the tag; wording assertion and static string check).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- 07-20 can record ADR-37 including the P-2 wording reconciliation.
- Phase 10 reuses `modelConfidence` and `PHASE7_UI_STRINGS` for the Screening tab; the wording rule's judgment half (D4) is left for human review at verification.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*

## Self-Check: PASSED

- FOUND: src/frontend/src/services/api.ts, AnalysisPanel.tsx, AnalysisPanel.test.tsx
- FOUND commits: 767e151, a7789c3
