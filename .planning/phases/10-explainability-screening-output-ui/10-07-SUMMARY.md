---
phase: 10-explainability-screening-output-ui
plan: 07
subsystem: ui
tags: [i18n, intl, formatPercent, r-44, react-context, message-catalogue]

requires:
  - phase: 07-training-calibration
    provides: "src/ai/tests/fixtures/confidence_format_cases.json (07-03, commit 644d0a5782457e1457929543f0b63b92164649e5) and the Python format_confidence_percent formatter"
provides:
  - "src/frontend/src/i18n/format.ts: formatPercent (R-44 twin), formatNumber, formatInteger, formatDateTime, type Lang"
  - "src/frontend/src/i18n/I18nProvider.tsx: I18nProvider, useT, useLang, LANG_STORAGE_KEY = wsi.lang"
  - "src/frontend/src/i18n/en.ts and vi.ts: 116-key typed catalogue for the new Phase 10 components (EN verified against UI-SPEC, VI UNVERIFIED drafts)"
  - "src/frontend/src/i18n/index.ts barrel; main.tsx wraps App in I18nProvider"
affects: [10-15 forbidden-term guard, 10-27, 10-29 existing-component string migration, all Phase 10 frontend components, Phase 15 UI-05]

actuals:
  tokens: 8800
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "One confidence formatter: Intl percent style exists only in i18n/format.ts, pre-quantised with Number(v.toFixed(digits + 2))"
    - "Shared cross-language fixture imported by relative JSON path (resolveJsonModule), never copied, a missing file fails the build"
    - "Context defaults to EN with a no-op setter so bare renders keep passing; storage access always inside try/catch with an allowlist"
    - "satisfies Record<MessageKey, string> on vi.ts gives compile-time key parity; runtime parity test backs it"

key-files:
  created:
    - src/frontend/src/i18n/format.ts
    - src/frontend/src/i18n/I18nProvider.tsx
    - src/frontend/src/i18n/index.ts
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts
    - src/frontend/src/i18n/i18n.test.tsx
  modified:
    - src/frontend/src/main.tsx

key-decisions:
  - "R-44 orchestrator amendment recorded: raw Intl halfExpand is NOT equal to the exact-binary ROUND_HALF_UP rule (ICU rounds the shortest decimal: 0.6785 -> 67.9%, 0.8755 -> 87.6%, 0.1235 -> 12.4%, -0 -> -0.0%); the toFixed(digits + 2) pre-quantisation is required and makes Intl responsible only for separator and sign"
  - "Added heatmap.legend.neg_multiclass beyond the plan's listed keys so the UI-SPEC multiclass wording ('Supports other classes') has a key; 116 keys in total"
  - "screening.no_model EN value is the backend model_unavailable_message text as the documented fallback; the EN UI shows the backend message verbatim (D-36)"
  - "gallery.coords is 'x {x}, y {y}' in both languages and is on the test allowlist next to LUAD, LUSC, ABMIL, ID, PNG, EN, VI, UNVERIFIED"
  - "setLang is a stable callback backed by a ref, ignores a value equal to the current language, and validates against the en|vi allowlist even at runtime"

patterns-established:
  - "Interpolation variables are never named after a forbidden term: {step}, never {stage} (UI-SPEC E-1); VI uses 'bước', never 'giai đoạn' (E-2)"
  - "Error strings are problem first, then the next step; unknown backend codes fall back to error.unknown with {code}"

requirements-completed: [XAI-05]

coverage:
  - id: D1
    description: "formatPercent renders every row of the shared Phase 7 fixture exactly in EN and VI, including the ICU trap rows 0.0015, 0.6785, 0.8755 and -0.0, and rejects NaN, Infinity, -0.01 and 1.01 with RangeError"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#formatPercent matches the shared confidence fixture"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#formatPercent does not use raw Intl rounding"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#formatPercent rejects non-finite and out-of-range values"
        status: pass
    human_judgment: false
  - id: D2
    description: "I18nProvider, useT and useLang: EN default without a provider, html lang and localStorage persistence, allowlisted and failure-tolerant storage, interpolation that keeps missing {name} tokens visible; provider mounted in main.tsx"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#useT defaults to EN without provider"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#toggle sets html lang and persists"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#unknown stored language falls back to en"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#t interpolates and keeps missing tokens"
        status: pass
    human_judgment: false
  - id: D3
    description: "Typed EN/VI catalogue of 116 keys for the new Phase 10 components with parity, no-empty, NFC and no-untranslated-EN guards; EN key set pinned to the UI-SPEC copywriting contract"
    requirement: XAI-05
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#en catalogue covers the Phase 10 component key set"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#key parity en/vi at runtime"
        status: pass
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#no untranslated EN outside allowlist"
        status: pass
      - kind: other
        ref: "cd src/frontend && npx tsc --noEmit && npx vite build"
        status: pass
    human_judgment: false
  - id: D4
    description: "Vietnamese drafts read naturally and use acceptable medical wording"
    requirement: XAI-05
    verification: []
    human_judgment: true
    rationale: "VI values are executor drafts marked UNVERIFIED (D-44, Q-F open); only a medical translator can judge wording, no automated check can"

duration: 6min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 07: i18n runtime, R-44 percent formatter and Phase 10 message catalogue Summary

**In-house typed i18n for the frontend: a `formatPercent` that equals the Python R-44 formatter on every shared-fixture row in EN and VI (via `toFixed(digits + 2)` pre-quantisation before `Intl`), an `I18nProvider` with allowlisted `wsi.lang` persistence and runtime `<html lang>`, and a 116-key EN catalogue with UNVERIFIED VI drafts.**

## Performance

- **Duration:** 6 min
- **Started:** 2026-10-19T10:30:00Z (approximate; start time was not captured by a command)
- **Completed:** 2026-10-19T10:36:00Z
- **Tasks:** 3 (wave 1; 1 tracer, 2 TDD)
- **Files modified:** 7 (6 created, 1 modified)

## Accomplishments

- `formatPercent(v, lang, digits = 1)` reproduces all 13 rows of the Phase 7 fixture in both languages, including the trap rows where bare `Intl` is wrong, and throws `RangeError` outside [0, 1]. It is the only production file using the Intl percent style (grep verified).
- `I18nProvider`, `useT` and `useLang` work with and without a provider; the language persists in `localStorage["wsi.lang"]` (allowlist en|vi, try/catch, fallback en) and `document.documentElement.lang` follows every change. `main.tsx` mounts the provider inside `StrictMode`; the 42 pre-existing vitest tests are untouched and green.
- `en.ts` carries 116 flat dotted keys for tabs, lang, i18n, viewer, screening, heatmap, gallery, overview, modelcard, about and `error.<code>`; `vi.ts` is typed with `satisfies Record<MessageKey, string>`. The D-37 forbidden-term regexes (EN and VI) were run over every value with 0 hits.

## Task Commits

1. **Task 1 (tracer): formatPercent against the shared fixture** - `c0eb3e3` (feat)
2. **Task 2: I18nProvider, useT, useLang** - `dd34e92` (test, RED) then `0078bd8` (feat, GREEN)
3. **Task 3: full catalogue and VI drafts** - `e4d26af` (test, RED) then `b9a7ae1` (feat, GREEN)

**Plan metadata:** recorded in the docs commit that follows this file.

## Tracer gate

Tracer feedback gate ran in its AUTONOMOUS form per the user decision of 2026-10-19 (no `checkpoint:human-verify` was returned). After committing Task 1 (`c0eb3e3`) its `<verify>` (`npx vitest run src/i18n && npx tsc --noEmit`) was re-run end to end: 3 tests passed, tsc exit 0. Logged: tracer verified end-to-end, expanding.

## Task 1 fixture gate (XR-17, D-19)

The precondition passed before any work: `src/ai/tests/fixtures/confidence_format_cases.json` exists, schema `confidence-format-cases/1.0`, 13 cases each with value/en/vi, all ten required values present, and a negative-zero row present. The 07-03 commit hash of that file is `644d0a5782457e1457929543f0b63b92164649e5`. Phase 10 only reads the file; `find src/frontend -name 'confidence_format_cases*'` prints 0.

## Files Created/Modified

- `src/frontend/src/i18n/format.ts` - `formatPercent`, `formatNumber` (significant or fraction digits), `formatInteger`, `formatDateTime`, `Lang`
- `src/frontend/src/i18n/I18nProvider.tsx` - context, provider, `useT`, `useLang`, `LANG_STORAGE_KEY`
- `src/frontend/src/i18n/en.ts` - EN catalogue (`as const`) and `MessageKey`
- `src/frontend/src/i18n/vi.ts` - VI drafts (UNVERIFIED), compile-time key parity
- `src/frontend/src/i18n/index.ts` - barrel
- `src/frontend/src/i18n/i18n.test.tsx` - 13 tests: formatter (3), provider (4), catalogue (6)
- `src/frontend/src/main.tsx` - wraps `<App/>` in `<I18nProvider>`

## Decisions Made

See `key-decisions` above. Notable: the R-44 amendment (raw Intl rounding is not the exact-binary rule, the pre-quantisation is mandatory) is recorded in the `formatPercent` docstring and pinned by two fixture-independent assertions (0.6785 and 0.1235).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Seed catalogue created during Task 2**
- **Found during:** Task 2 (I18nProvider)
- **Issue:** `useT` is typed over `MessageKey` and the Task 2 tests need real values, but `en.ts` and `vi.ts` are only in Task 3's file list. Task 3's `read_first` ("state after Task 2") implies they exist after Task 2.
- **Fix:** Task 2 created `en.ts` and `vi.ts` with the eight keys the tests use (tabs, lang, i18n, `heatmap.stats`); Task 3 expanded them to the full set.
- **Files modified:** `src/frontend/src/i18n/en.ts`, `src/frontend/src/i18n/vi.ts`
- **Committed in:** `0078bd8`

**2. [Rule 2 - Missing critical] Extra key `heatmap.legend.neg_multiclass`**
- **Found during:** Task 3
- **Issue:** UI-SPEC defines two wordings for the negative legend entry (binary and multiclass) but the plan lists a single `heatmap.legend.neg` key.
- **Fix:** Added `heatmap.legend.neg_multiclass` ("Supports other classes") so the multiclass wording is reachable without a later catalogue change.
- **Committed in:** `b9a7ae1`

**3. [Rule 1 - Bug] `{stage}` literal in an en.ts comment**
- **Found during:** Task 3 acceptance gate
- **Issue:** the header comment mentioned the forbidden token, so `grep -c "{stage}" en.ts` printed 1 instead of 0.
- **Fix:** reworded the comment; the grep now prints 0.
- **Committed in:** `b9a7ae1`

---

**Total deviations:** 3 auto-fixed (1 blocking, 1 missing critical, 1 bug)
**Impact on plan:** None on scope; all three keep the plan's acceptance criteria satisfiable.

### TDD note (Task 3)

The four plan-named catalogue invariants (parity, no empty, NFC, no untranslated EN) already passed on the Task 2 seed catalogue, so they could not be RED. The RED commit therefore also carries two catalogue tests that did fail on the seed (`en catalogue covers the Phase 10 component key set`, `interpolation variables avoid forbidden words`), giving a real RED before GREEN.

## Issues Encountered

None. Full verification: `npx vitest run` 5 files / 48 tests passed, `npx tsc --noEmit` exit 0, `npx vite build` exit 0. The known timing-sensitive `src/ai` tests were not involved (frontend-only plan, not run).

## Known Stubs

None. The VI catalogue values are real drafts, not placeholders; their UNVERIFIED status is tracked by D-44 and Phase 15 UI-05, not a stub.

## Threat Flags

None. localStorage tampering (T-10-07-01) is mitigated by the allowlist, try/catch and EN fallback, covered by the `unknown stored language falls back to en` test. Interpolation (T-10-07-02) renders as React text over a closed `MessageKey` union. Misleading numbers (T-10-07-03) are mitigated by the fixture-pinned single formatter and the production grep.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting, no `.env.example` change, no new npm package.

## Next Phase Readiness

- Ready: every later Phase 10 component can call `useT()` and `formatPercent` now; 10-27/10-29 migrate the existing components' strings into this catalogue (D-42).
- Open: the VI drafts need review by a medical translator (Q-F). The automated forbidden-term guard over the catalogue is added in 10-15; this plan only ran it once by hand.

## Self-Check: PASSED

- Files: format.ts, I18nProvider.tsx, index.ts, en.ts, vi.ts, i18n.test.tsx all present; main.tsx modified.
- Commits: c0eb3e3, dd34e92, 0078bd8, e4d26af, b9a7ae1 all found in `git log`.
- Acceptance: percent-style grep lists only format.ts; fixture copies 0; `toFixed(digits + 2)` count 1; `I18nProvider` in main.tsx 3; `"wsi.lang"` count 1; `satisfies Record<MessageKey, string>` count 1; `{stage}` 0, `{step}` 3; `"zoom in to see all patches"` 1; vitest 48/48, tsc 0, vite build 0.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
