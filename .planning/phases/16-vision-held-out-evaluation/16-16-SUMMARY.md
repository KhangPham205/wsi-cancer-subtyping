---
phase: 16-vision-held-out-evaluation
plan: 16
subsystem: frontend
tags: [frontend, typed-client, honesty-guard, i18n, held-out-rows, d-36, ui-spec]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "ModelInfo.held_out_roc_auc / held_out_test_access_count / held_out_rerun_count and HeldOutTestView with flattened HeldOutMetricEntry rows (16-14)"
  - phase: 10-explainability-screening-output-ui
    provides: "HeldOutTestView in api.ts (10-15), ModelCard and its generic metrics table (10-24), i18n catalogue, format.ts, UnverifiedMark and the i18n test mechanism (10-02, 10-29)"
provides:
  - "services/api.ts: ModelInfo.held_out_roc_auc?, held_out_test_access_count?, held_out_rerun_count?; HeldOutRocAuc; HeldOutMetricEntry; isHeldOutMetricEntry; HeldOutTestView with 17 named optional fields; HeldOutAttentionChecks / HeldOutAttentionNumber"
  - "features/screening/heldOut.ts (no React): heldOutGuard, buildHeldOutRows, formatCi, safeNumber, safeInteger, methodTag, HELD_OUT_BANNED_PATTERNS"
  - "50 EN and VI catalogue keys under modelcard.held_out.* and analysis.held_out.* (UI-SPEC table), VI drafts UNVERIFIED"
affects: [16-18 ModelCard held-out block, 16-19 AnalysisPanel held-out line, 16-01 closure UI check]

actuals:
  tokens: 14700
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Pure display layer beside the components: the guard, the row builder and the number formatting live in one React-free module that ModelCard and AnalysisPanel share"
    - "A held-out cell is built from a sanitised entry: a value without a usable CI (or a CI without a value) leaves both cells empty, so a number is never shown without its CI and a missing value never becomes 0"
    - "Catalogue tests pin the new strings by an explicit key list, so a stray key under the held-out prefixes would escape the banned-phrase scan and fails a test instead"

key-files:
  created:
    - src/frontend/src/features/screening/heldOut.ts
    - src/frontend/src/features/screening/heldOut.test.ts
  modified:
    - src/frontend/src/services/api.ts
    - src/frontend/src/services/api.test.ts
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts
    - src/frontend/src/i18n/i18n.test.tsx

key-decisions:
  - "A4 resolved: the 10-24 and 10-29 SUMMARYs (generic held_out_test metrics table over entries with a finite value and two-number ci95; i18n migration with modelcard.held_out.* already holding not_evaluated/evaluated) and the 16-14 SUMMARY confirm option (a): flattening happens in the backend view, so the ModelCard component contract of Phase 10 is unchanged"
  - "The flattened metric entries (roc_auc, pr_auc_<CLASS>, ...) stay under HeldOutTestView's index signature as unknown instead of named HeldOutMetricEntry fields: an existing Phase 10 ModelCard test deliberately builds a malformed entry ({ value: 0.8 }) and a named strict type would break its compilation; the UI reads entries through isHeldOutMetricEntry and buildHeldOutRows, which is also the safer contract against a tampered card"
  - "buildHeldOutRows returns structured rows (key, section, value, ci, ciMethod, reason, className), not labels: ModelCard (16-18) maps them to catalogue names, so the module stays language-free; NLL and the ECE variants are returned as section calibration_detail (UI-SPEC collapsed block), any other entry as other with its raw key"
  - "methodTag returns a tag (bootstrap, wilson, raw, none) instead of a string so heldOut.ts needs no catalogue key for it; the component maps the tag to modelcard.held_out.method.*"
  - "Only modelcard.held_out.ci_to was added in Task 1 (formatCi's typed catalogue key needs it for tsc to pass at the tracer commit); the other 49 keys came with Task 3"

patterns-established:
  - "Guard reasons are the data-guard-reason values of the UI-SPEC (label, count, honesty, n_patients, weights, text_once); synthetic is true only for a SYNTHETIC-TESTED card (state S4), every other failure is S5"

requirements-completed: [EVV-03]

coverage:
  - id: D1
    description: "services/api.ts mirrors the 16-14 backend additively: ModelInfo held-out fields, HeldOutMetricEntry with isHeldOutMetricEntry, extended HeldOutTestView; an evaluated fixture compiles, survives the fetch layer unchanged and an unknown field is tolerated"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/services/api.test.ts#an evaluated ModelInfo and HeldOutTestView type-check and survive the fetch layer unchanged"
        status: pass
      - kind: unit
        ref: "src/frontend/src/services/api.test.ts#isHeldOutMetricEntry accepts value/ci95 shapes, nulls included, and rejects everything else"
        status: pass
      - kind: command
        ref: "cd src/frontend && npx tsc --noEmit"
        status: pass
    human_judgment: false
  - id: D2
    description: "heldOutGuard implements the six UI-SPEC client-guard rules; each rule failing alone gives its reason, SYNTHETIC-TESTED gives synthetic true (S4), and the once-phrase fails only when the access count is above 1"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#heldOutGuard: each rule failing alone gives its reason"
        status: pass
    human_judgment: false
  - id: D3
    description: "buildHeldOutRows returns rows in the fixed order (roc_auc, balanced_accuracy, accuracy, accuracy_wilson, macro_f1, pr_auc per class in card order, brier before and after T, then other entries by key), keeps an undefined entry with n/a and its reason, hides a value without a CI, and handles zero, one and many entries"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#held-out tracer: evaluated view -> guard -> ordered rows -> formatted CI"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#buildHeldOutRows: undefined entries, unknown entries and zero/one/many"
        status: pass
    human_judgment: false
  - id: D4
    description: "formatCi and the safe number helpers render through i18n/format.ts only: EN 0.712–0.951, VI decimal comma, the ci_to word for a negative lower bound, n/a (never 0) for NaN, infinity, null or a non-number; heldOut.ts has no toFixed and no percent style"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#formatCi and the safe number helpers"
        status: pass
      - kind: command
        ref: "grep -c 'toFixed(' src/frontend/src/features/screening/heldOut.ts (prints 0)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Fifty EN and VI keys of the UI-SPEC table exist in both catalogues under modelcard.held_out.* and analysis.held_out.*, are in REQUIRED_KEYS, the five same-in-both values are allowlisted, and the parity, NFC, empty-value, variable-name and forbidden-term tests pass"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/i18n/i18n.test.tsx#message catalogue"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#held-out catalogue keys"
        status: pass
    human_judgment: false
  - id: D6
    description: "The EN modelcard.held_out.label rendered with 30 patients, 5 institutions and count 1 equals the backend held_out_label output byte for byte; the synthetic string equals the D-01 constant"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#the EN label rendered with 30 patients, 5 institutions and count 1 equals the backend held_out_label byte for byte (D-01)"
        status: pass
    human_judgment: false
  - id: D7
    description: "HELD_OUT_BANNED_PATTERNS mirrors the wsi_ai.evaluation.wording list with the D-30 sync comment, and no EN or VI value of a new key matches it, nor better, worse, significan* or evaluated once"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#HELD_OUT_BANNED_PATTERNS (mirror of wsi_ai.evaluation.wording, D-30)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/screening/heldOut.test.ts#no EN or VI value of a new key matches a D-30 banned pattern, better, worse, significant or evaluated once"
        status: pass
    human_judgment: false
  - id: D8
    description: "The Vietnamese wording of the 50 new keys reads naturally to a medical reader (UNVERIFIED drafts from the UI-SPEC glossary; the VI_REVIEW status stays UNVERIFIED)"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "No test can judge translation quality; the page-level review notice and UnverifiedMark already flag VI, and a medical translator review is the existing Phase 10 D-44 mechanism"

duration: 10min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 16: Frontend held-out layer Summary

**A React-free `heldOut.ts` (six-rule client honesty guard, fixed-order row builder that never shows a number without its CI or turns a missing value into 0, CI formatting through `format.ts`), the additive `api.ts` types for the 16-14 backend fields, and 50 EN/VI catalogue keys whose EN label equals the backend `held_out_label` byte for byte, ready for ModelCard (16-18) and AnalysisPanel (16-19)**

## Performance

- **Duration:** about 10 min
- **Completed:** 2026-10-21
- **Tasks:** 3 (a tracer and two TDD tasks), 4 commits
- **Files:** 7 (2 created, 5 modified; all declared in the plan)

## Accomplishments

- **Typed client (D-36).** `ModelInfo` gains `held_out_roc_auc`, `held_out_test_access_count`, `held_out_rerun_count`; `HeldOutTestView` keeps `status`, `text`, `test_access_count` and its index signature and gains the 17 named optional fields of 16-14; `HeldOutMetricEntry` and the type guard `isHeldOutMetricEntry` sit beside them.
- **Client honesty guard.** `heldOutGuard(view, {weightsPrefix, honestyLevel})` checks the six UI-SPEC rules in order (honesty, count, label, n_patients, weights, text_once) and returns `{ok: true}` or `{ok: false, reason, synthetic}`; `synthetic` is true exactly for a SYNTHETIC-TESTED card (S4).
- **Rows and numbers.** `buildHeldOutRows` yields the nine headline rows in the fixed order, then NLL/ECE as `calibration_detail` and any other `{value, ci95}` entry as `other` by raw key; a row whose value or CI is unusable keeps its place with empty cells and its reason (S7). `formatCi` renders `0.712–0.951`, or `lo to hi` for a negative lower bound; `safeNumber`/`safeInteger` map non-finite input to the "n/a" string; no `toFixed`, no percent style.
- **Catalogue.** 50 keys (`modelcard.held_out.*`, `analysis.held_out.*`) in EN and VI, `REQUIRED_KEYS` extended, `SAME_IN_BOTH_LANGUAGES` gained `ROC-AUC`, `Macro-F1`, `PR-AUC ({class})`, `Bootstrap`, `Wilson`. `HELD_OUT_BANNED_PATTERNS` mirrors the Python D-30 list with the sync comment, and every new EN and VI value is scanned against it.

## Assumption A4 (RESEARCH Q3) - resolved

The 10-24 SUMMARY (ModelCard metrics table is generic over `held_out_test` entries with a finite value and a two-number `ci95`; ids `modelcard`, `modelcard-held-out`, `modelcard-metrics-table`), the 10-29 SUMMARY (catalogue migration; `modelcard.held_out.{not_evaluated,evaluated}` already exist) and the 16-14 SUMMARY (flattening in `HeldOutTestView`) agree: option (a) holds and Phase 10's component contract needs no change. The ModelCard.test.tsx malformed-entry fixtures keep compiling and passing unmodified.

## VI keys marked UNVERIFIED

All 50 new VI values are executor drafts from the UI-SPEC glossary and stay UNVERIFIED through the existing mechanism (`VI_REVIEW.status` is hard-coded `UNVERIFIED`, `UnverifiedMark` and the page-level notice). They are: every key of `modelcard.held_out.*` added by this plan (title, label, access_count, rerun_count, rerun_note, access_multiple, col.*, method.*, ci_methods, ci_to, ci_in_report, metric.*, variant.*, metric_variant, calibration_details, ece_note, small_n, shortcut_*, attention_*, provenance, prov.*, invalid, invalid_hint, synthetic) and the three `analysis.held_out.*` keys. VI terms reused from the catalogue: "mảnh" for patch, "chú ý" for attention, "KTC" for confidence interval, "ước lượng để chọn mô hình" for the model-selection estimate.

## Task Commits

1. **Task 1: Typed evaluated view, guard, fixed-order rows (tracer)** - `6f80c0c` (feat). The tracer verify (`vitest heldOut.test.ts` and `tsc --noEmit`) passed before and after the commit, so expansion went ahead.
2. **Task 2: Guard rules, undefined entries, number edge cases (TDD)** - `3a4e44b` (test). No separate GREEN commit: see Deviations.
3. **Task 3: EN/VI keys, key-set tests, banned-phrase mirror (TDD)**
   - RED: `ada5d56` (test) - 8 heldOut tests and the `REQUIRED_KEYS` coverage test failed
   - GREEN: `2cff1b1` (feat) - catalogue keys and `HELD_OUT_BANNED_PATTERNS`

**Plan metadata:** the docs commit that carries this file.

## Verification

- Frontend suite before: **342 passed in 21 files**. After: **372 passed in 22 files** (+30: 27 in the new `heldOut.test.ts`, 3 in `api.test.ts`; `i18n.test.tsx` gained no test but its key set grew to 50 more required keys and the allowlist five values).
- `npx tsc --noEmit` clean; `npx vite build` built (the chunk-size warning is pre-existing).
- Acceptance greps: `export function heldOutGuard` 1; `toFixed(` 0; `"modelcard.held_out.label"` once in `en.ts` and once in `vi.ts`; the D-30 sync comment 1. No `evaluated once` in any catalogue value (tested); the phrase appears only in the guard regex, the banned list, their tests and two Phase 10 test fixtures. No 64-hex literal in the new code.
- Mutation check: flipping the once-phrase rule from `count > 1` to `count > 0` makes the new test fail; restored.
- Held-out test untouched: no real data, no backend, no `data/` access; Playwright and the backend and Python suites were not run (not touched).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocker] Metric entries not named on HeldOutTestView**
- **Found during:** Task 1 (`tsc --noEmit` after adding `roc_auc?: HeldOutMetricEntry` and siblings)
- **Issue:** `ModelCard.test.tsx:312` (Phase 10, outside this plan's files) builds `roc_auc: { value: 0.8 }` on purpose to test a malformed entry; a strict named type made it fail to compile.
- **Fix:** the flattened metric entries stay under the index signature (`unknown`) with a comment; the named optional fields are the 17 scalar and object fields of 16-14. The UI reads entries through `isHeldOutMetricEntry`/`buildHeldOutRows`, which already treat the shape as untrusted.
- **Files modified:** `src/frontend/src/services/api.ts`
- **Verification:** `tsc --noEmit` clean, ModelCard.test.tsx passes unmodified.
- **Committed in:** `6f80c0c`

**2. [Interpretation] ci_to key added in Task 1**
- `formatCi` is typed against `MessageKey`, so the tracer commit needed `modelcard.held_out.ci_to` in both catalogues to keep `tsc` clean; the remaining 49 keys follow the plan's Task 3. Files are all declared in the plan.

**3. [Interpretation] Task 2 has no RED phase**
- The plan's tracer (Task 1) already creates the full guard and row builder, so every Task 2 behaviour test passed on first run. This is not a skipped RED: the tests were checked to be sensitive (rule 6 mutation fails them) and are committed as `test(16-16)`. Task 3 had a genuine RED and GREEN.

**Total deviations:** 1 auto-fixed (Rule 3), 2 interpretations. **Impact:** none on scope; no file outside the plan's list was touched.

## Issues Encountered

None.

## Known Stubs

None. The module is consumed by 16-18 and 16-19; nothing in it is a placeholder.

## Threat Flags

None. No new route, setting, auth path or file access; T-16-49 (client guard), T-16-50 (n/a on null or non-finite) and T-16-51 (banned-pattern mirror over every new value) are mitigated by tests.

## Next Phase Readiness

16-18 (ModelCard block) and 16-19 (AnalysisPanel line) can import `heldOutGuard`, `buildHeldOutRows`, `formatCi`, `safeNumber`, `safeInteger`, `methodTag` and the 50 keys. Notes for them: `rowLabel` composition (metric name, `pr_auc` with `{class}`, `metric_variant` with `before_t`/`after_t`) is the component's job because rows are language-free; the label caption renders `modelcard.held_out.label` with `safeInteger` counts; a `data-guard-reason` equals the guard's `reason`.

## Self-Check: PASSED

- Created files present: `heldOut.ts` and `heldOut.test.ts` under `src/frontend/src/features/screening/`.
- Commits in git log: 6f80c0c, 3a4e44b, ada5d56, 2cff1b1.
- Full vitest 372 passed in 22 files, `tsc --noEmit` clean, `vite build` built, after the last commit.
