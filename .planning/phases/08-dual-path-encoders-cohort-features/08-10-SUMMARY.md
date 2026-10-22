---
phase: 08-dual-path-encoders-cohort-features
plan: 10
subsystem: ui
tags: [frontend, analysis-panel, encoder-ids, licence-badge, vitest]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-09 API fields (extract encoder_ids, EncoderInfo licence fields, ModelInfo.encoder_ids, FeatureStatusResponse feature_ids/encoder_ids/caches)"
provides:
  - "AnalysisPanel requiredEncoderIds derived from the selected model (D-35)"
  - "Extract request body {extraction_id, encoder_id} for one encoder, {extraction_id, encoder_ids} for several (D-36)"
  - "Per-encoder rows (analysis-encoder-row-<id>) and CC-BY-NC licence badge (analysis-license-badge-<id>) (D-37)"
  - "Extract/Predict gating and feature readiness over every required encoder and cache"
affects: [phase-09-multi-encoder-inference, phase-10-i18n]

actuals:
  tokens: 6500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "All new TypeScript API fields optional so older backends and existing fixtures keep working"
    - "Required-encoder set is the primary noun; the single encoder_id body is only the one-element form"

key-files:
  created: []
  modified:
    - src/frontend/src/services/api.ts
    - src/frontend/src/features/analysis/AnalysisPanel.tsx
    - src/frontend/src/features/analysis/AnalysisPanel.test.tsx

key-decisions:
  - "A required encoder the server does not list is treated as unavailable (null entry), never silently dropped, so gating cannot pass on a partial set"
  - "Licence badge text falls back to EncoderInfo.license when license_id is null; license_url is not rendered as a link (avoids rendering API-supplied URLs as hrefs)"

patterns-established:
  - "EncoderRow: text nodes only, no dangerouslySetInnerHTML (T-08-35)"

requirements-completed: [ENC-03]

coverage:
  - id: D1
    description: "Panel requests exactly the encoders the selected model needs (single form unchanged, set form for several)"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#requests every encoder the selected model needs"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#offers feature extraction when patch data is ready and posts the request"
        status: pass
    human_judgment: false
  - id: D2
    description: "Non-commercial licence badge shown for license_requires_acceptance encoders"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#shows a non-commercial licence badge for CC-BY-NC encoders"
        status: pass
    human_judgment: false
  - id: D3
    description: "Extract/Predict disabled when any required encoder is unavailable; features ready only when every cache exists"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#disables extraction and prediction when any required encoder is unavailable"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/analysis/AnalysisPanel.test.tsx#treats features as ready only when every required cache exists"
        status: pass
    human_judgment: false
  - id: D4
    description: "Full frontend checks stay green (vitest 28, tsc, vite build, Playwright 1)"
    verification:
      - kind: other
        ref: "cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test"
        status: pass
    human_judgment: false

duration: 10min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 10: AnalysisPanel required encoders and licence badge Summary

**AnalysisPanel now derives the selected model's required encoder set, posts exactly that set to /features/extract, gates Extract/Predict on every encoder and cache, and shows one row per encoder with a "Non-commercial licence: CC-BY-NC-4.0" badge.**

## Performance

- **Duration:** about 10 min
- **Completed:** 2026-10-17T07:45Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments
- `api.ts`: optional `EncoderInfo` licence/library fields, `ModelInfo.encoder_ids`, `FeatureStatusResponse.feature_ids/encoder_ids/caches`, and `encoder_ids` on the extract request; nothing existing changed.
- `AnalysisPanel`: `requiredEncoderIds` (model `encoder_ids`, else `[encoder_id]`, else first listed encoder) replaces `encoders[0]`; `encodersReady` and `allFeaturesCached` gate Extract, Predict and the ready/missing display.
- Request body is exactly `{extraction_id, encoder_id}` for one encoder and `{extraction_id, encoder_ids}` for several.
- `EncoderRow` per required encoder (display name, category badge, cached/missing/unavailable) plus the licence badge; existing testids kept.
- Four new vitests (28 total passing); existing tests and fixtures untouched (diff adds lines only).

## Task Commits

1. **Task 1: Required encoders end to end (tracer)** - `878d2ef` (feat)
2. **Task 2: Per-encoder rows, licence badge and gating** - `4dea37b` (feat)

**Plan metadata:** committed with this SUMMARY (docs).

## Tracer feedback gate

Task 1 was a `type="tracer"`. Its automated verify (`npx vitest run src/features/analysis && npx tsc --noEmit`) passed (15 tests, tsc clean) and the interactive checkpoint:human-verify was pre-approved under the user's standing Phase 8 decision for tracer gates; execution continued to Task 2 without returning.

## Files Created/Modified
- `src/frontend/src/services/api.ts` - optional licence/encoder_ids types and widened extract request.
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` - required-encoder derivation, set-form request, gating, `EncoderRow`.
- `src/frontend/src/features/analysis/AnalysisPanel.test.tsx` - four new tests (fixtures built locally).

## Decisions Made
- A required encoder id the server does not list becomes a null entry treated as unavailable, so the gate cannot pass on a partial set.
- Licence badge falls back to `EncoderInfo.license` if `license_id` is null; `license_url` is intentionally not rendered as a link.

## Deviations from Plan

None - plan executed exactly as written. One factual note: the plan states 13 existing AnalysisPanel tests; the file actually had 14 (the 24-test frontend baseline is consistent with 14). The "28 passed" acceptance figure holds (24 + 4).

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required.

## Threat Flags

None - no new network endpoint, auth path or trust-boundary surface; T-08-35/36/37 mitigations implemented (text nodes only, badge asserted by vitest, gating over every required encoder asserted by vitest).

## Known Stubs

None.

## Next Phase Readiness
- Panel is ready for Phase 9 multi-encoder inference; the Predict path still sends only `{extraction_id, model_id}`, and a 2+-encoder model will receive the backend's 422 `incompatible_model` until Phase 9 lands (surfaced through the existing action-error display).
- Phase 10 can move the new English strings ("Encoder:", "cached", "missing", "unavailable", "Non-commercial licence:") to i18n.

## Self-Check: PASSED

Verified: modified files exist; commits 878d2ef and 4dea37b exist; acceptance greps pass (0 occurrences of `status?.encoders[0] ?? null`, 11 of `requiredEncoderIds`, badge testid and asserted text present); vitest 28 passed, tsc exit 0, vite build exit 0, Playwright 1 passed.

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
