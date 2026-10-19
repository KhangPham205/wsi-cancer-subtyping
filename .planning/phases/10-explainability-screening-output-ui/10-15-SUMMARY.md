---
phase: 10-explainability-screening-output-ui
plan: 15
subsystem: ui
tags: [api-client, typescript-contracts, safety-texts-hook, forbidden-terms, i18n, vitest]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-12 i18n core (Lang, useLang, index barrel); 10-05 safety_texts.v0.yaml; 10-08 HeatmapGrid type"
provides:
  - "api.ts Phase 10 contract types (attention-summary/1, attention-cells/1, model-card-view/1, screening/1, safety-texts, about-data/1), fetchers, URL builders and the INFERENCE_ID_RE guard"
  - "useSafetyTexts(lang) hook with a per-language session cache, safetyText(payload, key, vars), resetSafetyTextsCache()"
  - "src/test/safetyTerms.ts: the backend D-37 term lists applied to frontend strings (test-only)"
affects: [10-16 screening-ui, 10-18, 10-20, 10-24, 10-25, 10-31 e2e, 14 assistant, 15 report]

actuals:
  tokens: 10500
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Module-level Map<Lang, Promise> cache with failed-request eviction"
    - "Derived-language state: hook state carries its language and is ignored unless it matches the selected one, on top of the cancelled-flag effect"
    - "Inference id guard in front of every inference-scoped fetcher and URL builder"
    - "Test-only raw import of a backend YAML (JSON-compatible) instead of copying term lists"

key-files:
  created:
    - src/frontend/src/i18n/safetyTexts.ts
    - src/frontend/src/test/safetyTerms.ts
  modified:
    - src/frontend/src/services/api.ts
    - src/frontend/src/services/api.test.ts
    - src/frontend/src/i18n/index.ts
    - src/frontend/src/i18n/i18n.test.tsx

key-decisions:
  - "Contract types were written contract-first from the CONTEXT payload specs (D-13/14/20/21/46/57); they are cross-checked against the real backend by 10-31 (E2E) and 10-02 (seeded smoke)"
  - "useSafetyTexts returns the whole payload as texts (SafetyTextsPayload | null) so safetyText(payload, key, vars) and unverified_keys stay reachable"
  - "ScreeningResponse.heatmap.has_class_contribution/layers/patch_count are optional, so an unavailable heatmap (reason only) still type-checks; the model_card summary is nullable for the same reason"
  - "patchImageUrl additionally rejects a non-integer or negative patch index with ApiError invalid_patch_index (status 0)"

patterns-established:
  - "invalid_id: ApiError('invalid_id','invalid_id',0) thrown synchronously by URL builders and as a rejected promise by fetchers, never a request"
  - "heatmap query strings always carry layer, norm and top_pct (deterministic URLs, stable ETag keys)"

requirements-completed: [XAI-04, XAI-05]

duration: 6min
completed: 2026-10-19
status: complete

coverage:
  - id: D1
    description: "api.ts exports the Phase 10 contract types plus fetchScreening, fetchModelCard, fetchAttentionSummary, fetchAttentionCells, fetchSafetyTexts, fetchAboutData, heatmapPngUrl, overviewUrl and patchImageUrl; typed fixtures (calibrated and uncalibrated screening, the V0-shaped card with n_patients dict and n_slides null) compile under tsc and round-trip through the fetchers"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/services/api.test.ts#Phase 10 contracts"
        status: pass
      - kind: other
        ref: "cd src/frontend && npx tsc --noEmit"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every inference-scoped fetcher and URL builder rejects ids outside INFERENCE_ID_RE without calling fetch"
    requirement: XAI-04
    verification:
      - kind: unit
        ref: "src/frontend/src/services/api.test.ts#Phase 10 contracts invalid inference id rejected without fetch"
        status: pass
    human_judgment: false
  - id: D3
    description: "useSafetyTexts fetches each language at most once per session, discards a late response for a deselected language, accepts a payload with only lang/texts/unverified_keys and retries after a failed request"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#useSafetyTexts"
        status: pass
    human_judgment: false
  - id: D4
    description: "The frontend catalogue (en.ts, vi.ts) holds no D-37 forbidden term after removing the backend allowed_negations, using lists read from safety_texts.v0.yaml"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#authored text safety terms (D-37)"
        status: pass
    human_judgment: false
---

# Phase 10 Plan 15: Frontend API Client, useSafetyTexts and D-37 Term Check Summary

**Typed client for every Phase 10 endpoint behind an `inf_[0-9a-f]{16}` id guard, a cached race-safe `useSafetyTexts` hook, and a vitest helper that applies the backend's D-37 forbidden-term lists to the en/vi catalogue.**

## Performance

- **Duration:** 6 min
- **Started:** 2026-10-19T12:04:30Z
- **Completed:** 2026-10-19T12:10:30Z
- **Tasks:** 3 (1 tracer, 2 auto/tdd)
- **Files modified:** 6 (2 created, 4 modified)

## Accomplishments

- `useSafetyTexts(lang)` fetches `/api/assistant/safety-texts?lang=` once per language per session (module-level promise cache, failed requests evicted so a later mount retries) and exposes `{status, texts, error}`. Hook state is stamped with its language and ignored unless it matches the selected one, so a late response for a deselected language can never render (T-10-15-02); `safetyText` fills `{name}` tokens, leaves unknown tokens visible and returns null for a missing key.
- `api.ts` gained the Phase 10 contract types and 9 fetchers/URL builders. Every inference-scoped function runs `guardInferenceId` first and throws `ApiError("invalid_id","invalid_id",0)` without calling fetch (T-10-15-01); path and query values use `encodeURIComponent`. `ModelCardView` is tolerant of the real V0 card (`n_patients` dict | number | null, `n_slides` null, nullable sections), and `SafetyTextsPayload` requires only `lang`, `texts` and `unverified_keys`.
- `src/test/safetyTerms.ts` reads `safety_texts.v0.yaml` via a relative `?raw` import plus `JSON.parse` (no copy), throws if the EN lists are missing or empty (no vacuous pass), and exposes `FORBIDDEN_EN`, `FORBIDDEN_VI`, `allowedNegations`, `allowedDataTerms`, `findForbidden`. The catalogue check over `en.ts` and `vi.ts` passes. No production file imports it.
- The TS types were written contract-first from the CONTEXT payload specs; they are cross-checked against the real backend by 10-31 (E2E) and 10-02 (seeded smoke), not by this plan.

## Task Commits

1. **Task 1: useSafetyTexts per-language cache (tracer)** - `a19090c` (feat)
2. **Task 2: contract types, fetchers, URL builders, id guard** - `d7aa031` (test, RED) then `58af797` (feat, GREEN)
3. **Task 3: backend D-37 term lists in vitest, catalogue check** - `3e9d3d2` (feat)

**Plan metadata:** committed separately (docs: complete plan).

Tracer gate: ran in autonomous form per the user decision of 2026-10-19. After committing Task 1, its `<verify>` (`npx vitest run src/i18n && npx tsc --noEmit`) was re-run and passed (22 tests, tsc 0), logged as "Tracer verified end-to-end - expanding", then Tasks 2 and 3 ran. No checkpoint:human-verify was returned.

## Files Created/Modified

- `src/frontend/src/i18n/safetyTexts.ts` - `useSafetyTexts`, `safetyText`, `resetSafetyTextsCache`, session cache
- `src/frontend/src/test/safetyTerms.ts` - test-only D-37 term lists and `findForbidden`
- `src/frontend/src/services/api.ts` - SafetyTextsPayload, Phase 10 types, `INFERENCE_ID_RE`, `guardInferenceId`, fetchers, URL builders (appended; one type-only import added at the top for `HeatmapGrid`)
- `src/frontend/src/services/api.test.ts` - URL, guard and fixture round-trip tests (pre-existing tests unchanged)
- `src/frontend/src/i18n/index.ts` - barrel exports for the hook
- `src/frontend/src/i18n/i18n.test.tsx` - 4 hook tests and 3 term-check tests

## Decisions Made

See `key-decisions` above. Net: `texts` is the whole payload, optional heatmap/summary fields for unavailable states, and `patchImageUrl` also validates the patch index.

## Deviations from Plan

- **Task 3 test order (minor):** the `safetyTerms.ts` helper was written before its tests rather than strictly test-first; the helper is test-only and its behaviour (negation removal, data-term removal, vacuous-pass guard) is covered by three tests, including a direct positive/negative test of `findForbidden`. No RED commit exists for Task 3.
- **Vite fs allow-list:** not needed. The out-of-root raw import worked under vitest and `vite build` without any config change, so `vite.config.ts` is untouched.

**Total deviations:** 0 auto-fixed (Rules 1-4). **Impact:** none on scope.

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required. (No new `WSI_*` setting was introduced by this plan.)

## Known Stubs

None. No hardcoded empty values or placeholder text flows to UI in the files touched.

## Threat Flags

None beyond the plan's register. T-10-15-01 (id guard, tested), T-10-15-02 (stale language discarded, tested) are mitigated. T-10-15-03 (no `dangerouslySetInnerHTML`) holds: the hook returns plain strings and this plan adds no rendering.

## Next Phase Readiness

- Screening UI plans can import `fetchScreening`, `fetchModelCard`, `fetchAttentionSummary`, `fetchAttentionCells`, `fetchAboutData`, the URL builders and `useSafetyTexts` from `services/api` and `i18n`.
- Types are unproven against the live backend until 10-31 (E2E) and the 10-02 seeded smoke run; if a backend payload field differs, adjust the types there.
- Full suite: vitest 96 passed, tsc 0, vite build OK.

## Self-Check: PASSED

- Files exist: `src/frontend/src/i18n/safetyTexts.ts`, `src/frontend/src/test/safetyTerms.ts`.
- Commits found in git log: a19090c, d7aa031, 58af797, 3e9d3d2.
- Acceptance criteria: `export function useSafetyTexts` count 1; `assistant/safety-texts` in api.ts count 1; `INFERENCE_ID_RE` count 2; 8 matching fetcher/builder exports; `safety_texts.v0.yaml?raw` count 1; production imports of `safetyTerms` 0.
- Plan verification `npx vitest run && npx tsc --noEmit && npx vite build`: passed.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
