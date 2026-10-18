---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 09
subsystem: ui
tags: [frontend, react, deployed-default, encoder-ids, pipeline-version, wr-04, vitest]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-08 API fields ModelInfo fusion/deployed/refit_note/calibration_note, InferenceResult 1.1 fields, one composite-id job per dual-path prediction"
provides:
  - "api.ts types for every optional Phase 9 ModelInfo / InferenceResult / InferenceStatusResponse field"
  - "AnalysisPanel defaults to the deployed model; an explicit user selection still wins"
  - "PredictionView shows every encoder id joined by ' + ' and a 'Pipeline {version}' line"
  - "ModelCardLine renders refit_note and calibration_note as plain text under 'About these numbers'"
  - "Multi-encoder prediction no longer blocked in the panel (Phase 8 guard lifted)"
affects: [09-26 in-app prediction, 10 Screening UI, 16 held-out test]

actuals:
  tokens: 4500
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Default-model fallback chain: explicit selection, then deployed, then first available"
    - "Card strings from the API rendered only as React text nodes (no innerHTML)"

key-files:
  created: []
  modified:
    - src/frontend/src/services/api.ts
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/features/analysis/AnalysisPanel.test.tsx

key-decisions:
  - "The deployed model is labelled only implicitly (it is the default selection); no 'best' or 'validated' wording was added and the Phase 7 model-selection-estimate wording is untouched (T-09-28)."
  - "Qualifiers live in a collapsed details element (summary 'About these numbers') and render nothing when the card has neither note."
  - "The Pipeline line is a separate paragraph under the metadata grid so the text reads exactly 'Pipeline 1.1.0'."

patterns-established:
  - "PHASE9_UI_STRINGS exported next to PHASE7_UI_STRINGS for strings the wording test can scan"

requirements-completed: [FUS-02, FUS-04]

coverage:
  - id: D1
    description: "api.ts mirrors the optional Phase 9 fields so 1.0.0 results still type-check"
    requirement: FUS-02
    verification:
      - kind: other
        ref: "cd src/frontend && npx tsc --noEmit"
        status: pass
    human_judgment: false
  - id: D2
    description: "The panel selects the deployed model by default and an explicit selection overrides it"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#selects the deployed model by default"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#an explicit model selection overrides the deployed default"
        status: pass
    human_judgment: false
  - id: D3
    description: "A multi-encoder result shows every encoder id joined by ' + ' and its pipeline version; a 1.0.0 result keeps the single encoder line"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows all encoder ids for a multi-encoder result"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#still renders the single encoder line for a 1.0.0 result without encoder_ids"
        status: pass
    human_judgment: false
  - id: D4
    description: "Refit and calibration qualifiers rendered as plain text; nothing rendered when absent"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#renders the card qualifiers"
        status: pass
    human_judgment: false
  - id: D5
    description: "Multi-encoder model can run prediction once every required encoder is available (Phase 8 guard lifted)"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#enables prediction for a multi-encoder model when every encoder's features are ready"
        status: pass
    human_judgment: false
  - id: D6
    description: "The deployed default is not presented as the best or validated model (UI wording judgment)"
    verification: []
    human_judgment: true
    rationale: "Wording honesty in the rendered panel is a judgment call; the wording test covers only forbidden severity/diagnosis/detection terms."

duration: 8min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 09: AnalysisPanel deployed default, encoder ids and qualifiers Summary

**AnalysisPanel now opens on the deployed (dual-path) model, shows every encoder id plus the pipeline version of a result, renders the card's refit and calibration qualifiers as plain text, and no longer blocks multi-encoder prediction.**

## Performance

- **Duration:** 8 min
- **Started:** 2026-10-18T09:34:00Z
- **Completed:** 2026-10-18T09:42:00Z
- **Tasks:** 2 (plus 1 orchestrator-gap deviation commit)
- **Files modified:** 3

## Accomplishments
- `api.ts` gained the optional Phase 9 fields (`ModelInfo.fusion/deployed/refit_note/calibration_note`, the ten `InferenceResult` 1.1 fields, `InferenceStatusResponse.feature_ids`), so stored 1.0.0 results still type-check.
- Default model is `explicit selection ?? deployed ?? first ?? null`; choosing V0 keeps V0 selected while V4 is deployed.
- `PredictionView` renders `encoder_ids.join(" + ")` for more than one encoder, else `encoder_id`, and a `Pipeline {version}` line.
- `ModelCardLine` is split into a card summary and a qualifiers block; the qualifiers sit in a collapsed `<details>` ("About these numbers") and render nothing when absent.
- Multi-encoder guard from Phase 8 (08-REVIEW WR-07) removed, with a vitest case asserting a two-encoder model can run prediction.

## Task Commits

1. **Task 1 (tracer): Deployed model by default, two-encoder result with pipeline version** - `51688c7` (feat)
2. **Task 2: Explicit selection wins and card qualifiers rendered** - `eac4dbc` (feat)
3. **Deviation: lift the Phase 8 multi-encoder guard** - `75e81b4` (fix)

**Tracer gate:** auto-approved (user policy: auto-approve if green). The tracer `<verify>` (`vitest run src/features/analysis` 23 passed, `tsc --noEmit` clean) was re-run after the tracer commit and was green before Task 2 started.

## Files Created/Modified
- `src/frontend/src/services/api.ts` - optional Phase 9 fields on ModelInfo, InferenceResult, InferenceStatusResponse
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - deployed default, encoder id line, Pipeline line, qualifiers, guard removed, `PHASE9_UI_STRINGS`
- `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` - D-24 cases; Phase 8 disabled-state case replaced

## Decisions Made
- The deployed model is only the default selection; no new "best/validated" wording, CV estimate wording unchanged (T-09-28).
- `PHASE9_UI_STRINGS` exported for future wording scans.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1/3 - Cross-plan gap] Lifted the Phase 8 multi-encoder guard in AnalysisPanel**
- **Found during:** orchestrator review after 09-08 (passed in the task prompt), applied after Task 2
- **Issue:** `multiEncoderModel` kept Run prediction disabled and showed "Multi-encoder inference is not available in this version." for any model with more than one encoder, although 09-08 made the API accept dual-path prediction as one composite-id job. With the deployed V4 now the default, the panel would break 09-26's in-app prediction.
- **Fix:** Removed `MULTI_ENCODER_UNAVAILABLE_MESSAGE`, the `multiEncoderModel` const, the explanatory message and the `|| multiEncoderModel` disabled term. The per-encoder readiness check (`encodersReady`) is unchanged, so prediction stays disabled when any required encoder is unavailable (existing test "disables extraction and prediction when any required encoder is unavailable" still passes). Replaced the case "disables prediction and says why for a model that needs more than one encoder" with "enables prediction for a multi-encoder model when every encoder's features are ready", which also clicks Run prediction and checks the POST body is `{extraction_id, model_id}`.
- **Files modified:** `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `src/frontend/src/features/analysis/AnalysisPanel.test.tsx`
- **Verification:** full vitest 35 passed, `tsc --noEmit`, `vite build`, Playwright 1 passed; `grep multiEncoderModel|MULTI_ENCODER_UNAVAILABLE|until Phase 9` in `src` returns nothing.
- **Committed in:** `75e81b4`

---

**Total deviations:** 1 auto-fixed (cross-plan gap, Rule 1/3)
**Impact on plan:** Necessary for the deployed default to be usable; no scope creep beyond the guard's own lines.

## Issues Encountered
None. One draft test asserting "prediction disabled while features missing" was dropped before commit because the panel intentionally leaves Run prediction enabled when only features are missing (the backend extracts them); only encoder availability gates it.

## Verification
- `npx vitest run`: 4 files, 35 passed (baseline ~30)
- `npx tsc --noEmit`: clean
- `npx vite build`: built
- `npx playwright test`: 1 passed
- `grep -c "find((m) => m.deployed)"` = 1; `grep -c 'join(" + ")'` = 1; `grep -c dangerouslySetInnerHTML` = 0

## Known Stubs
None.

## Threat Flags
None. The only new surface is two API strings rendered as React text nodes (T-09-27, mitigated and grep-gated).

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- The panel can run and display the deployed dual-path model end to end; ready for 09-26 in-app prediction.
- Phase 10 Screening UI remains out of scope here.

## Self-Check: PASSED
- Files exist: api.ts, AnalysisPanel.tsx, AnalysisPanel.test.tsx
- Commits found: 51688c7, eac4dbc, 75e81b4

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
