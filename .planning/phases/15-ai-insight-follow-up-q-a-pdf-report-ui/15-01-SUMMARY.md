---
phase: 15-ai-insight-follow-up-q-a-pdf-report-ui
plan: 01
subsystem: ui
tags: [answer-renderer, citation-chip, evidence-drawer, insight-ux, xss-gate, axe, task-0-audit]

requires:
  - phase: 14-assistant-service-integration
    provides: insight/follow-up/conversation/evidence/suggested/status routes, AssistantStore v1, FileAnswerCache.read_answer, pipeline_gate, TEXT_SETS, types.ts/assistantApi.ts/AssistantStatusPanel seams, assistant-status/1
  - phase: 13-grounded-generation-safety-engine
    provides: answer/1.0 contract plus schema snapshot, OUTCOME_DETAILS, text-set loader, FakeProvider scenarios
  - phase: 10-explainability-screening-output-ui
    provides: ScreeningTab assistantSlot, typed i18n catalogue, formatPercent, useSafetyTexts, screening/1, model-card-view/1
provides:
  - answer/1.0 whitelist trust boundary (parseAnswer plus contractKeys pin plus fixture gates)
  - text-nodes-plus-chips renderer with XSS-by-construction CI gate
  - attribution-correct evidence drawer with focus return
  - user-initiated insight UX with honest polling plus the 13-reason availability matrix
  - report_ui.v1 backend text set wired into TEXT_SETS plus the shared render-order cases
  - Task 0 seam audit with verified names plus flagged assumptions for the 15-02/15-03 re-audit
affects: [15-02 (QAChat consumes renderer/drawer/types/texts), 15-03 (PDF consumes fixtures/texts/render-order), 17 (C4/C5 audits)]

actuals:
  tokens: 66231
  tasks: 6
  commits: 7
  plan_head_before: 5917afd4ab1c506186d2c16ef6976c7aae439f95
  plan_head_after: c43003fcb9a5a12eb8fc6bbc2f74d76d211f337

tech-stack:
  added: [axe-core@4.13.0 (dev-only test dep), @axe-core/playwright@4.13.0 (dev-only test dep)]
  patterns: [whitelist-copy answer parsing, text-nodes-plus-chips rendering, non-modal evidence aside with invoker focus return, per-inference-id 409 flag memory, backend-texts-plus-chrome-catalogue split]

key-files:
  created:
    - src/frontend/src/features/assistant/ids.ts
    - src/frontend/src/features/assistant/parseAnswer.ts
    - src/frontend/src/features/assistant/answerModel.ts
    - src/frontend/src/features/assistant/availability.ts
    - src/frontend/src/features/assistant/texts.ts
    - src/frontend/src/features/assistant/usePoll.ts
    - src/frontend/src/features/assistant/useAssistantStatus.ts
    - src/frontend/src/features/assistant/useInsight.ts
    - src/frontend/src/features/assistant/AnswerRenderer.tsx
    - src/frontend/src/features/assistant/CitationChip.tsx
    - src/frontend/src/features/assistant/SourcesList.tsx
    - src/frontend/src/features/assistant/OutcomeBadge.tsx
    - src/frontend/src/features/assistant/EvidenceDrawer.tsx
    - src/frontend/src/features/assistant/EvidenceDrawerContext.tsx
    - src/frontend/src/features/assistant/InsightPanel.tsx
    - src/frontend/src/features/assistant/AboutLicences.tsx
    - src/frontend/src/features/assistant/AssistantSection.tsx
    - src/frontend/src/features/assistant/a11y.assistant.test.tsx
    - src/frontend/src/styles/assistant.css
    - src/ai/wsi_ai/generation/texts/report_ui.v1.en.yaml
    - src/ai/wsi_ai/generation/texts/report_ui.v1.vi.yaml
    - src/ai/tests/test_report_ui_texts.py
    - src/ai/tests/fixtures/reporting/render_order_cases.json
    - src/backend/tests/test_answer_contract_fixtures.py
  modified:
    - src/frontend/src/features/assistant/types.ts
    - src/frontend/src/services/assistantApi.ts
    - src/frontend/src/features/assistant/AssistantStatusPanel.tsx
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts
    - src/frontend/src/App.tsx
    - src/frontend/src/main.tsx
    - src/frontend/package.json
    - src/ai/wsi_ai/generation/safety_texts.py
    - src/backend/app/services/assistant_service.py
    - src/backend/tests/test_assistant_api.py
    - src/backend/tests/test_safety_texts_api.py

key-decisions:
  - "screening/1 carries no stale field, so reason 3 fires from a per-inference 409 flag (inferenceStale), mirroring the pipelineStale flag; recorded as a Task 0 finding"
  - "D-05f is a no-op: format_as_at returns the bare DD/MM/YYYY date by design and render.py wraps it in the backend attribution.as_at text; a full-sentence return would double-wrap and break the pinned render test"
  - "contractKeys.test.ts and noUnsafeHtml.test.ts avoid node:fs (no @types/node on the host; installs outside the axe checkpoint are prohibited): JSON import plus import.meta.glob raw scan"
  - "qa stays enabled under inference_pipeline_stale (R-47 router-terminal exemption); report is disabled only by reasons 1-5"
  - "AssistantSection reserves qaSlot/reportSlot for the 15-02 chat and 15-03 report panel; QAChat/ReportPanel are not scaffolded here"

patterns-established:
  - "parseAnswer whitelist copy: drop unknown fields, null non-https urls, throw invalid_answer on unknown segment kind/block type/variant"
  - "CONTRACT_KEYS pins every answer_contract.schema.json property; drift fails CI"
  - "noUnsafeHtml scans every src ts/tsx module with fragment-assembled patterns"
  - "Availability reads status reasons verbatim and never re-derives them from llm/index state"

requirements-completed: [UI-01, UI-02, UI-04]

coverage:
  - id: D1
    description: "Task 0 seam audit recorded with every Phase 14 route/field/helper name verified against the 14-0x SUMMARYs"
    requirement: "UI-01"
    verification: []
    human_judgment: true
    rationale: "Symbol-table correctness is a doc-review judgment; the 15-02/15-03 re-audit re-verifies it"
  - id: D2
    description: "parseAnswer whitelist boundary plus contractKeys drift pin plus fixture gates"
    requirement: "UI-01"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/parseAnswer.test.ts (8 tests)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/contractKeys.test.ts (2 tests)"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_answer_contract_fixtures.py (21 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "AnswerRenderer text-nodes-plus-chips with the XSS-by-construction gate"
    requirement: "UI-01"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/AnswerRenderer.test.tsx (8 tests)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/CitationChip.test.tsx (3 tests)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/SourcesList.test.tsx (2 tests)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/noUnsafeHtml.test.ts (1 test)"
        status: pass
    human_judgment: false
  - id: D4
    description: "InsightPanel user-initiated generation UX with honest polling and no percentage"
    requirement: "UI-01"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/InsightPanel.test.tsx (12 tests, StrictMode)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/answerModel.test.ts (12 tests)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/availability.test.ts (20 tests)"
        status: pass
    human_judgment: false
  - id: D5
    description: "EvidenceDrawer verbatim source-language evidence with attribution rules and focus return"
    requirement: "UI-02"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/EvidenceDrawer.test.tsx (11 tests)"
        status: pass
    human_judgment: false
  - id: D6
    description: "report_ui.v1 EN/VI text set with parity, NFC, rules_v1 pins, no-duplicate-keys and identity scoping"
    requirement: "UI-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_report_ui_texts.py (5 tests)"
        status: pass
    human_judgment: false
  - id: D7
    description: "UI-SPEC covered states (empty/loading/failed/non-current/other-language/withheld/revoked/provenance)"
    requirement: "UI-02"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/InsightPanel.test.tsx plus EvidenceDrawer.test.tsx"
        status: pass
    human_judgment: false
  - id: D8
    description: "vitest axe gate with zero violations on section, open drawer and fallback badges"
    requirement: "UI-04"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/a11y.assistant.test.tsx (3 tests)"
        status: pass
    human_judgment: false
  - id: D9
    description: "Playwright browser runs (assistant/report/a11y specs)"
    requirement: "UI-04"
    verification: []
    human_judgment: true
    rationale: "Not runnable on this host (Node 18, Playwright needs 20); recorded as not run, never faked; 15-02/15-03 run them"

duration: 59min
completed: 2026-10-22
status: complete
---

# Phase 15 Plan 01: Assistant foundation Summary

**Cited, attribution-correct, XSS-proof AI Insight UX on synthetic fixtures: whitelist answer parsing, text-node rendering, evidence drawer, user-started insight with honest polling, report_ui texts, and the Task 0 seam audit.**

## Performance

- **Duration:** 59 min
- **Started:** 2026-10-22T17:37:54Z
- **Completed:** 2026-10-22T18:36:35Z
- **Tasks:** 6 (5 auto plus 1 human checkpoint, approved)
- **Files modified:** 45 (25 created, 20 touched)

## Accomplishments

- Task 0 seam audit: every Phase 14 route/field/helper consumed by this plan verified against the 14-01/14-02/14-03 SUMMARYs (table below); adapters-only fix rule held
- `parseAnswer` whitelist copy over answer/1.0 with `invalid_answer` throws, https nulling, and the `contractKeys` CI pin against the Phase 13 schema snapshot
- Ten D-06 answer fixtures plus `xss_extra_fields.json`, all Python-validated against `AnswerContract`
- `AnswerRenderer`/`CitationChip`/`SourcesList`/`OutcomeBadge` with the `noUnsafeHtml` CI gate (zero-match tree)
- 13-reason `assistantAvailability` with the R-47 Q&A exemption, `usePoll`/`useAssistantStatus`/`useInsight` hooks
- `EvidenceDrawer` non-modal aside with verbatim snippets, attribution rules, lazy revoked check and focus return, wired into `App.tsx`
- `report_ui.v1` EN (reviewed) / VI (unverified) text set merged through `TEXT_SETS`, with the identity-scoping proof
- `InsightPanel` user-initiated UX (no POST on mount, 202 poll with stage plus tokens, never a percentage) plus `AssistantSection` slot composition
- axe-core 4.13.0 vitest gate: zero violations on the section, the open drawer and fallback badges

## Task Commits

Each task was committed atomically:

1. **Task 1: Task 0 seam audit plus types, assistantApi, ids, parseAnswer and fixtures** - `d7a0055` (feat)
2. **Task 2: Pure helpers, availability matrix and polling hooks** - `e482038` (feat)
3. **Task 3: AnswerRenderer, CitationChip, SourcesList, OutcomeBadge and XSS gate** - `ca20c10` (feat)
4. **Task 4: EvidenceDrawer, provider, App wiring and attribution rules** - `c035e70` (feat)
5. **Task 5: report_ui texts, chrome, InsightPanel, AssistantSection and slot wiring** - `4288636` (feat)
6. **Task 6: axe dev-dependency install approval plus vitest a11y gate** - `d8ae6f9` (test)
7. **Forbidden-term fixup ({stage} to {phase})** - `c43003f` (fix, Rule 1)

**Plan metadata:** pending (docs: complete plan, with STATE/ROADMAP/REQUIREMENTS)

## Files Created/Modified

Frontend foundation (`src/frontend/src/features/assistant/`): `ids.ts`, `parseAnswer.ts`, `answerModel.ts`, `availability.ts`, `texts.ts`, `usePoll.ts`, `useAssistantStatus.ts`, `useInsight.ts`, `AnswerRenderer.tsx`, `CitationChip.tsx`, `SourcesList.tsx`, `OutcomeBadge.tsx`, `EvidenceDrawer.tsx`, `EvidenceDrawerContext.tsx`, `InsightPanel.tsx`, `AboutLicences.tsx`, `AssistantSection.tsx`, eleven answer fixtures, one test per module plus `noUnsafeHtml` plus `a11y.assistant` plus the `AssistantStatusPanel` status-prop test. Extended: `types.ts`, `assistantApi.ts`, `AssistantStatusPanel.tsx`, `App.tsx`, `main.tsx`, `assistant.css`, `i18n/en.ts`, `i18n/vi.ts`, `package.json`. Backend/AI: `report_ui.v1.{en,vi}.yaml`, `render_order_cases.json`, `test_report_ui_texts.py`, `test_answer_contract_fixtures.py`, `TEXT_SET_NAMES`/`TEXT_SETS` appends, Phase 14 set-list test updates.

## Decisions Made

- `screening/1` carries no `stale` field, so D-31 reason 3 fires from a per-inference `inferenceStale` 409 flag owned by `AssistantSection` (mirrors the `pipelineStale` flag); adapters-only rule kept, no backend change.
- D-05f is a no-op: `format_as_at` returns the bare `DD/MM/YYYY` date by design and `render.py:338-340` wraps it in the backend `attribution.as_at` text (`test_generation_render.py:513` pins this); a full-sentence return would double-wrap.
- D-05a is a no-op (loader already takes `name`) plus the identity test proving only `safety_texts` enters `ins_`/`ans_`; D-08 is a no-op (`jsonOrThrow`/`postJson` already exported).
- `qa` stays enabled under `inference_pipeline_stale` (R-47 router-terminal exemption, XR-07); `report` is disabled only by reasons 1-5.
- No new ADR: all deviations are plan-scoped adapter/test choices, documented below.

## Task 0 Seam Audit (D-01)

Read-first line numbers at execution time: `api.ts` `jsonOrThrow` 37-51, `ApiError` 53-62, `postJson` 463-469, `INFERENCE_ID_RE` 518, `guardInferenceId` 521-526; `assistantApi.ts` `getAssistantStatus` 12-20; `results.py` `INFERENCE_ID_PATTERN` 30, `INFERENCE_PIPELINE_VERSION` 31.

| # | Consumed name | Source | Verified against | Status |
|---|---------------|--------|------------------|--------|
| D-02 | `GET /api/assistant/status?lang=` (assistant-status/1) | 14 D-36/D-37 | 14-03-SUMMARY D1/D3 | VERIFIED |
| D-02 | `GET /api/assistant/safety-texts?lang=` (lang/texts/unverified_keys kept) | 14 D-32, 10 D-46 | 14-02-SUMMARY route table + `schemas/assistant.py` | VERIFIED |
| D-02 | `GET /api/assistant/suggested-questions?lang=` | 14 D-32 | `routes/assistant.py:92` + `schemas/assistant.py` SuggestedQuestion | VERIFIED |
| D-02 | `POST /inference/{id}/insight`, `GET .../insight?language=`, `GET /insights/{id}` | 14 D-27 | `routes/assistant.py:100-128` + InsightResponse | VERIFIED |
| D-02 | `POST /inference/{id}/followups`, `GET /qa/{qa_id}` | 14 D-27/D-29 | `routes/assistant.py:130-149` + QATurnResponse | VERIFIED |
| D-02 | `GET /inference/{id}/conversation`, `GET/DELETE /conversations/{id}` | 14 D-27/D-25 | `routes/assistant.py:151-175` + ConversationResponse | VERIFIED |
| D-02 | `GET /evidence/{index_id}/chunks/{chunk_id}?lang=` | 14 D-31 | `routes/assistant.py:177` + EvidenceChunkResponse | VERIFIED |
| D-02 | screening/card/attention/overview/patch routes | 10 D-11/D-20/D-21 | `services/api.ts` (unchanged) | VERIFIED |
| D-03 | Answer fields (Answer/Block/Segment/Evidence/safety/grounding/provenance) | 13 D-47 | `answer_contract.py` + schema snapshot | VERIFIED |
| D-04 | InsightResponse/QATurnResponse/ConversationResponse/AssistantStatus shapes | 14 D-33/D-37 | `schemas/assistant.py` + 14-02/14-03 SUMMARYs | VERIFIED |
| D-04 | 10 job stages; `attempt n/m` repair line; `assistant.stage.working` fallback | 14 D-12 | 14-02-SUMMARY + `assistant_jobs.py` | VERIFIED |
| R-47 | `pipeline_gate.require_current_pipeline` + `pipeline_test_mode` | 14 D-28 | `pipeline_gate.py` (both helpers exist) | VERIFIED |
| R-47 | 409 `inference_pipeline_stale` code | 14 D-28 | `workers/errors.py` via 14-02-SUMMARY | VERIFIED |
| — | `FileAnswerCache.read_answer(answer_id, expected_sha256=…)` | 14 D-24 | `answer_cache.py:181` | VERIFIED |
| — | `TEXT_SETS` (`safety_texts`, `assistant_ui`) | 14 D-32 | `assistant_service.py:104` | VERIFIED, extended with `report_ui` (D-05b) |
| — | `types.ts` + `assistantApi.ts` + `AssistantStatusPanel` seams | 14 D-39 | 14-03-SUMMARY D3 + files on disk | VERIFIED, extended never rewritten |
| — | `assistant.status.*` backend vs `assistant.reason.*` frontend key ownership | D-32 | 14-03-SUMMARY D3 + `assistant_ui.v1.yaml` | VERIFIED |
| R-44 | `format_confidence_percent` + `confidence_format_cases.json` | 07-03 | `results.py:60` + fixture on disk | VERIFIED, no new formatter |
| R-39 | `TCGA_ACKNOWLEDGEMENT`/`GDC_CITATION` constants | 06-01 | 06-01-SUMMARY (constants stay Phase 6) | VERIFIED, never retyped |
| D-31 | Phase 14 reason codes 6-12 | 14 D-37 | `assistant_status.py:46-52,432-447` | VERIFIED verbatim |
| D-31 | `status.versions.inference_pipeline` for pre-detection | 14 D-37 | `assistant_status.py:242` | VERIFIED, used |
| — | `screening.stale` (plan-assumed) | 15 D-31 | `services/api.ts` ScreeningResponse (absent) | MISMATCH: `inferenceStale` 409 flag instead (adapters-only) |
| — | `attribution.original_language` contract field (plan-assumed) | 15 D-16 | `answer_contract.py` (absent) | MISMATCH: backend safety text `attribution.original_language` + chrome fallback (adapters-only) |

No SUMMARY was missing (06-01, 07-03, 10-0x, 13-04, 14-01/02/03 all on disk); no UNVERIFIED assumptions remain. Mismatches were fixed only in `types.ts`/`assistantApi.ts`/frontend adapters per D-01.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `{stage}` interpolation variable tripped the forbidden-term gate**
- **Found during:** Plan verification (full vitest run after Task 6)
- **Issue:** New `assistant.stage_tokens` used `{stage}`, which `i18n.test.tsx` forbids (UI-SPEC E-1: never name a variable after stage/severity/risk)
- **Fix:** Renamed to `{phase}` in `en.ts`, `vi.ts` and the `InsightPanel` call site
- **Files modified:** `src/frontend/src/i18n/en.ts`, `src/frontend/src/i18n/vi.ts`, `src/frontend/src/features/assistant/InsightPanel.tsx`
- **Verification:** `i18n.test.tsx` 25/25 pass; full vitest 467/467
- **Committed in:** `c43003f` (fix)

**2. [Rule 3 - Blocking] `contractKeys.test.ts` could not use `node:fs` (no @types/node)**
- **Found during:** Task 1 (tsc failed on `node:fs`/`node:path`/`node:url` imports)
- **Issue:** `@types/node` is not installed and installs outside the Task 6 axe checkpoint are prohibited
- **Fix:** Read the schema through a bundled JSON import (the `i18n.test.tsx` precedent over `confidence_format_cases.json`)
- **Files modified:** `src/frontend/src/features/assistant/contractKeys.test.ts`
- **Verification:** Contract-drift pin still fails on uncovered properties (2/2 pass); tsc clean
- **Committed in:** `d7a0055` (part of Task 1 commit)

**3. [Rule 3 - Blocking] `noUnsafeHtml.test.ts` could not use `node:fs` either**
- **Found during:** Task 3 (same missing-types cause)
- **Issue:** Same as above; the scan still had to cover every `src` ts/tsx module
- **Fix:** `import.meta.glob` eager raw scan (vite/client typed); patterns assembled from fragments so the file never holds the joined literals; no backticks in the file (a comment backtick plus the brace glob breaks the esbuild transform on this toolchain)
- **Files modified:** `src/frontend/src/features/assistant/noUnsafeHtml.test.ts`
- **Verification:** 1/1 pass; proved live by catching the literal in `AnswerRenderer.tsx` prose during development
- **Committed in:** `ca20c10` (part of Task 3 commit)

**4. [Rule 2 - Missing Critical] `EvidenceDrawerContext` created one task early**
- **Found during:** Task 3 (`CitationChip`/`SourcesList` call `openEvidence`)
- **Issue:** The context is listed under Task 4 but Task 3 components import it; tsc would fail otherwise
- **Fix:** Created `EvidenceDrawerContext.tsx` in the Task 3 commit; Task 4 built the drawer on it
- **Files modified:** `src/frontend/src/features/assistant/EvidenceDrawerContext.tsx`
- **Verification:** tsc clean at every task commit
- **Committed in:** `ca20c10` (part of Task 3 commit)

**5. [Rule 2 - Missing Critical] `assistant.css` created in Task 4, extended in Task 5**
- **Found during:** Task 4 (drawer needs its D-11 absolute positioning)
- **Issue:** The file is listed under Task 5 but the Task 4 drawer and App wiring need it imported
- **Fix:** Created with drawer/chip/renderer/sources styles plus the D-07 `--warn` token in Task 4; Task 5 appended panel styles
- **Files modified:** `src/frontend/src/styles/assistant.css`, `src/frontend/src/main.tsx`
- **Verification:** `vite build` green at Task 5 verification
- **Committed in:** `c035e70` / `4288636`

---

**Total deviations:** 5 auto-fixed (1 bug, 2 blocking, 2 missing-critical)
**Impact on plan:** All auto-fixes preserve plan intent with identical coverage; no scope creep. No architectural (Rule 4) changes; no new ADR required.

## Issues Encountered

- `dispatchEvent(new MouseEvent("click"))` does not flush React 18 state updates in tests; all chip/drawer click simulations use `fireEvent.click` (3 test files).
- `data/assistant/assistant.sqlite3` (empty v1 store, 0 rows) appeared during the unguarded experiments-suite window; both authoritative R-40 guards (src/ai and backend sessions) passed, the file is gitignored, and it was removed after inspection — `data/` is back to its committed state.
- Playwright browser runs are not runnable on this host (Node 18; Playwright needs 20): specs for 15-02/15-03 are untouched by this plan; nothing was faked. VI review loop Q-F stays open (no reviewer named); VI stays UNVERIFIED and UI-05 BLOCKED.

## Authentication Gates

Standing user instruction (2026-10-22, verbatim): "Every phase need my sign: use HungPham-VNU with auto approval". Per the orchestrator brief, install/vendoring approvals and human-verify sign-offs are approved by HungPham-VNU. Task 6 ran under this approval: `npm install -D axe-core@4.13.0 @axe-core/playwright@4.13.0` after verifying registry identity (both `4.13.0`, `MPL-2.0`), pinned exact in `package.json`, recorded here as "install axe" (auto-approved per standing instruction). What it does not cover was honored: no real-data UAT is claimed (answer: real blocked — no trained model, no TCGA slides, Qwen not pulled, Ollama stopped), no VI reviewer loop is claimed (answer: review blocked — no native Vietnamese medical reviewer arranged yet), `.env.example` untouched.

## User Setup Required

None - no external service configuration required. (The axe install already ran under the standing approval; no `.env` lines are needed by this plan.)

## Next Phase Readiness

- Ready for 15-02 (QAChat consumes `AnswerRenderer`, `CitationChip`, `SourcesList`, `OutcomeBadge`, `types`, `assistantApi`, `report_ui` texts, `assistant.css`); `AssistantSection` reserves `qaSlot`/`reportSlot`.
- Ready for 15-03 (PDF consumes the D-06 fixtures, `report_ui` texts, `render_order_cases.json`).
- Open: Playwright runs (needs Node 20), real-data UAT (needs trained model plus TCGA slides plus Qwen plus Ollama), VI medical review Q-F (needs a named reviewer), 15-02/15-03 re-audit of this Task 0 table.

---
*Phase: 15-ai-insight-follow-up-q-a-pdf-report-ui*
*Completed: 2026-10-22*

## Self-Check: PASSED

- All 25 created plus 12 modified key files exist on disk (spot-checked above).
- All 7 task commits are ancestors of HEAD.
- Re-ran `<acceptance_criteria>`: Task 1 (26 tests plus tsc plus 21 backend), Task 2 (32 plus tsc), Task 3 (14 plus tsc), Task 4 (11 plus tsc), Task 5 (InsightPanel 12 plus tsc plus vite build; report_ui 5), Task 6 (3 axe plus tsc, exact 4.13.0 pins).
- Re-ran plan `<verification>`: frontend `vitest run src/features/assistant` 112/112, full `vitest run` 467/467, `tsc` clean, `vite build` ok; `test_report_ui_texts.py` 5/5; `test_answer_contract_fixtures.py` 21/21.
