---
phase: 15-ai-insight-follow-up-q-a-pdf-report-ui
plan: 02
subsystem: ui
tags: [qa-chat, suggested-questions, badges, disabled-matrix, history-delete, test-hygiene]

requires:
  - phase: 15-ai-insight-follow-up-q-a-pdf-report-ui/15-01
    provides: AnswerRenderer, OutcomeBadge base, answerModel, availability matrix, texts, usePoll, assistantApi plus types seams, D-06 fixtures, assistant.css, axe 4.13.0 pins
  - phase: 14-assistant-service-integration
    provides: follow-up, conversation and suggested-question routes with 200/202 split, urgent_notice, 409 plus 422 codes, QATurnResponse plus ConversationResponse shapes
provides:
  - useConversation per-(inference, language) hook with submit, 1 s poll, two-step delete and retry
  - QuestionInput NFC counter plus limit-aware Ask gating and SuggestedQuestions API-order fill
  - QAChat turn composition with badges, urgent-first, notices, matrix, history and delete
  - OutcomeBadge rule-message expander with the safety_edited fallback
  - chat axe gate plus the experiments-suite assistant-isolation cause-fix
affects: [15-03 (report E2E drives the chat; VI packet strings frozen), 17 (C4/C5 audits)]

actuals:
  tokens: 41250
  tasks: 4
  commits: 5
  plan_head_before: 01844c0ce93b0a251fe42cf1b2eb0f4581fcd826
  plan_head_after: 7d5860201d83f7018b77ddb4b64d6fe96ce5ce10

tech-stack:
  added: []
  patterns: [hook-owns-poll-refill, observed-409-disables-ask, suite-level-assistant-isolation]

key-files:
  created:
    - src/frontend/src/features/assistant/useConversation.ts
    - src/frontend/src/features/assistant/useConversation.test.ts
    - src/frontend/src/features/assistant/QuestionInput.tsx
    - src/frontend/src/features/assistant/QuestionInput.test.tsx
    - src/frontend/src/features/assistant/SuggestedQuestions.tsx
    - src/frontend/src/features/assistant/SuggestedQuestions.test.tsx
    - src/frontend/src/features/assistant/QAChat.tsx
    - src/frontend/src/features/assistant/QAChat.test.tsx
    - src/frontend/src/features/assistant/OutcomeBadge.test.tsx
    - src/frontend/src/features/assistant/a11y.chat.test.tsx
    - experiments/tests/test_assistant_isolation.py
  modified:
    - src/frontend/src/features/assistant/OutcomeBadge.tsx
    - src/frontend/src/features/assistant/AssistantSection.tsx
    - src/frontend/src/styles/assistant.css
    - experiments/conftest.py

key-decisions:
  - "availability.qa stays untouched (R-47 router-terminal exemption pinned by 15-01): the observed-409 Ask disable lives in QAChat as a pipelineStale override, matching the plan action plus E2E D-65"
  - "useConversation.submit/retry resolve SubmitError|null so QAChat clears the draft only on acceptance (422 keeps the text)"
  - "No new ADR: every deviation is plan-scoped adapter/test choice or test hygiene"
  - "Experiments-suite cause-fix: WSI_ASSISTANT_DIR plus WSI_AUDIT_DB pinned under tmp in experiments/conftest.py; no script change (real CLI runs legitimately use real dirs)"

patterns-established:
  - "Observed-409 override: matrix qa stays null under pipeline-stale (router answers still served); the per-inference 409 flag disables Ask while history stays readable and deletable"
  - "Suite-level assistant isolation: any suite that serves the full app pins WSI_ASSISTANT_DIR under tmp, because data_root() is non-overridable by design"

requirements-completed: [UI-03, UI-04]

coverage:
  - id: D1
    description: "useConversation hook with per-language load, 200-immediate plus 202 1 s poll, urgent_notice retention, two-step delete and retry"
    requirement: "UI-03"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/useConversation.test.ts (9 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "QuestionInput NFC counter plus limit gating and SuggestedQuestions API-order fill without sending"
    requirement: "UI-03"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/QuestionInput.test.tsx (6 tests)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/SuggestedQuestions.test.tsx (5 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "QAChat composition with badges, urgent-first, notices, matrix, stale read-only history and XR-07 pipeline-stale path"
    requirement: "UI-03"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/QAChat.test.tsx (20 tests)"
        status: pass
      - kind: unit
        ref: "src/frontend/src/features/assistant/OutcomeBadge.test.tsx (5 tests)"
        status: pass
    human_judgment: false
  - id: D4
    description: "vitest axe gate with zero violations on chat states (contrast rule off)"
    requirement: "UI-04"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/a11y.chat.test.tsx (3 tests)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Wave close-out: assistant scope, full vitest, tsc and vite build green"
    requirement: "UI-04"
    verification:
      - kind: unit
        ref: "npx vitest run src/features/assistant (160 tests)"
        status: pass
      - kind: unit
        ref: "npx vitest run (515 tests, 42 files)"
        status: pass
      - kind: other
        ref: "npx tsc --noEmit plus npx vite build"
        status: pass
    human_judgment: false
  - id: D6
    description: "Experiments-suite assistant-isolation cause-fix with regression tests and no real data/assistant"
    requirement: "UI-03"
    verification:
      - kind: unit
        ref: "experiments/tests/test_assistant_isolation.py (3 tests)"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_heatmap_overhead.py plus hygiene plus record_frame_time (52 tests, no data/assistant reappears)"
        status: pass
    human_judgment: false
  - id: D7
    description: "Playwright browser runs (assistant/report/a11y specs)"
    requirement: "UI-04"
    verification: []
    human_judgment: true
    rationale: "Not runnable on this host (Node 18, Playwright needs 20); recorded as not run, never faked; 15-03 runs them"

duration: 49min
completed: 2026-10-22
status: complete
---

# Phase 15 Plan 02: Follow-up Q&A chat Summary

**Stateless follow-up Q&A with honest 1 s polling, paper-order suggestions, NFC limits, badge precedence with a rule expander, the disabled matrix with an XR-07 pipeline-stale path, plus the experiments-suite assistant-isolation cause-fix.**

## Performance

- **Duration:** 49 min
- **Started:** 2026-10-22T18:39:39Z
- **Completed:** 2026-10-22T19:28:32Z
- **Tasks:** 4
- **Files modified:** 15 (11 created, 4 modified)

## Accomplishments

- `useConversation` per-(inference, language) hook: conversation load with null-as-empty, 200-immediate versus 202-poll submit, `urgent_notice` retention until the completed answer replaces it, in-flight adoption after remount, two-step delete with the 409 path, failed-turn retry, input lock while any turn runs (9 tests, fake timers)
- `QuestionInput` NFC counter (`[...s.normalize("NFC")].length`, no `maxlength`, `qa.question_too_long`) with Ask disabled on empty/over-limit/locked/limit-reached; `SuggestedQuestions` in API order with fill-without-send, `suggested_key` memory plus drop-on-edit, VI unverified marks (11 tests)
- `QAChat` turn composition Q-then-A in `turn_index` order through `AnswerRenderer` with `OutcomeBadge` from `badgesFor`, urgent block above the polite stage line, backend `qa.stateless_notice`/`qa.storage_notice`, stale read-only history with delete allowed, 409 pipeline-stale disabling Ask with history kept (20 tests)
- `OutcomeBadge` rule expander: backend `rule_messages.*` per `rules_applied[].message_key`, unknown keys fall back to `badges.safety_edited.description`, removed text never appears (5 tests)
- `AssistantSection` renders `QAChat` between `InsightPanel` and `ReportPanel` (slot override kept); styles on the 4/8/16/24 scale with Body 12/400 turns, full-width 28 px suggestion buttons reusing `processing-btn`, accent focus ring
- Chat axe gate: zero violations on chat with badges, open rule expander and delete confirm (3 tests)
- Experiments-suite cause-fix for the transient real `data/assistant/assistant.sqlite3` (creator found, fixed, verified — see Issues)

## Task Commits

Each task was committed atomically:

1. **Task 1: useConversation hook with submit, poll, delete and retry** - `6ec1dbc` (feat)
2. **Task 2: QuestionInput NFC limits and SuggestedQuestions fill** - `e9bd706` (feat)
3. **Task 3: QAChat composition with badges, notices and matrix** - `f7fc176` (feat)
4. **Task 4: chat a11y gate over suggestions, rules and delete** - `5d15b88` (test)
5. **Experiments assistant-isolation cause-fix plus regression tests** - `7d58602` (fix, Rule 1 — test pollution)

**Plan metadata:** pending (docs: complete plan, with STATE/ROADMAP/REQUIREMENTS)

## Files Created/Modified

- `src/frontend/src/features/assistant/useConversation.ts` - per-language conversation hook (submit, 1 s poll, delete, retry, lock)
- `src/frontend/src/features/assistant/useConversation.test.ts` - 9 hook tests with fake timers
- `src/frontend/src/features/assistant/QuestionInput.tsx` - native input with NFC counter plus Ask gating (`nfcLength` exported for tests)
- `src/frontend/src/features/assistant/QuestionInput.test.tsx` - 6 tests (NFD paste, over-limit, empty, locked, limit, custom limits)
- `src/frontend/src/features/assistant/SuggestedQuestions.tsx` - API-order suggestion list with `suggested_key` fill
- `src/frontend/src/features/assistant/SuggestedQuestions.test.tsx` - 5 tests through the owner-shaped harness
- `src/frontend/src/features/assistant/QAChat.tsx` - turn composition with badges, urgent-first, notices, matrix, history, two-step delete
- `src/frontend/src/features/assistant/QAChat.test.tsx` - 20 tests covering every Task 3 acceptance case
- `src/frontend/src/features/assistant/OutcomeBadge.tsx` (extended) - rule-message expander for repaired turns
- `src/frontend/src/features/assistant/OutcomeBadge.test.tsx` - 5 tests (colour plus backend text, fallback, known key, details toggle)
- `src/frontend/src/features/assistant/AssistantSection.tsx` (extended) - QAChat between InsightPanel and ReportPanel
- `src/frontend/src/styles/assistant.css` (extended) - qa input, suggestions, chat, turn, notice, rules styles
- `src/frontend/src/features/assistant/a11y.chat.test.tsx` - 3 axe scans, zero violations
- `experiments/conftest.py` (extended) - `WSI_ASSISTANT_DIR` plus `WSI_AUDIT_DB` under tmp
- `experiments/tests/test_assistant_isolation.py` - 3 regression tests for the isolation invariant

## Decisions Made

- `availability.qa` stays untouched: the 15-01 test pins qa null under pipeline-stale (R-47 router-terminal exemption), so the plan's observed-409 Ask disable lives in QAChat as a `pipelineStale` override feeding the same single reason line. Matches the plan action, the must_haves truth and E2E D-65; no matrix re-derivation anywhere.
- `useConversation.submit/retry` resolve `SubmitError | null` so QAChat clears the draft only on acceptance; a 422 keeps the text for editing.
- No new ADR: every deviation is a plan-scoped adapter/test choice or test hygiene, documented below.
- Task 0 re-check outcome (re-verified against the 14-02 SUMMARY table plus live code): follow-up route `POST /inference/{id}/followups`, `GET /qa/{qa_id}`, `GET /inference/{id}/conversation?language=`, `GET/DELETE /conversations/{id}` all VERIFIED in `routes/assistant.py:130-175`; codes 409 `turn_in_progress`/`conversation_limit_reached`/`inference_pipeline_stale` plus 422 `question_too_long`/`question_empty` VERIFIED in `errors.py:185-207`; limits default 500/30 VERIFIED in `config.py:131-132`; suggestion order next_steps/tests first VERIFIED in `suggested_questions.v1.yaml`. One drift, no code impact: the plan/CONTEXT text says `urgent_notice: Block|null`, but the backend serves plain block text (`_block_text`, `assistant_service.py:179-182,769-773`) typed `str | None` in both the schema and the 15-01 `types.ts` seam — the UI renders the string inside an emergency callout, which is what the tests assert.
- Task 2 i18n finding (not a deviation): `qa.empty_history` plus `qa.delete_confirm` plus every other `qa.*` key the plan names already exist in `en.ts`/`vi.ts` with parity (added by 15-01), so no catalogue edit was needed.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Doubled parens in two new-test assertions**
- **Found during:** Task 1 (vitest transform failed on `useConversation.test.ts`)
- **Issue:** `calls.filter(...))).toHaveLength` — an extra `)` in two assertions
- **Fix:** Removed the extra paren in both lines
- **Files modified:** `src/frontend/src/features/assistant/useConversation.test.ts`
- **Verification:** 9/9 pass
- **Committed in:** `6ec1dbc` (part of Task 1 commit)

**2. [Rule 1 - Bug] `Answer` imported from the wrong module in OutcomeBadge files**
- **Found during:** Task 3 (tsc: `Module '"./answerModel"' declares 'Answer' locally`)
- **Issue:** `Answer` lives in `types.ts` (answerModel only re-uses it); the new import broke tsc
- **Fix:** Import `Answer` from `./types` in both `OutcomeBadge.tsx` and its test
- **Files modified:** `src/frontend/src/features/assistant/OutcomeBadge.tsx`, `src/frontend/src/features/assistant/OutcomeBadge.test.tsx`
- **Verification:** tsc clean
- **Committed in:** `f7fc176` (part of Task 3 commit)

**3. [Rule 3 - Blocking] JSON fixture widening broke tsc in two test files**
- **Found during:** Task 3/4 (tsc: fixture `schema_version: string` not assignable to `"answer/1.0"`)
- **Issue:** Direct JSON imports widen literal types; `turnRow` taking `Partial<QATurnResponse>` rejected them at the call site
- **Fix:** `turnRow` takes `Omit<Partial<QATurnResponse>, "answer"> & { answer?: unknown }` and casts once inside (both files)
- **Files modified:** `src/frontend/src/features/assistant/QAChat.test.tsx`, `src/frontend/src/features/assistant/a11y.chat.test.tsx`
- **Verification:** tsc clean, all tests still pass
- **Committed in:** `f7fc176` / `5d15b88`

**4. [Rule 3 - Blocking] `submit`/`retry` returned void, so QAChat could not clear-on-success**
- **Found during:** Task 3 (accepted turns should clear the draft; 422s must keep it)
- **Issue:** The Task 1 API gave no success signal; reading hook state after `await` is stale-closure
- **Fix:** Both resolve `SubmitError | null` (null on acceptance, including guard-returns); one extra assertion path in the existing tests
- **Files modified:** `src/frontend/src/features/assistant/useConversation.ts`
- **Verification:** QAChat clear/keep behaviour asserted in `QAChat.test.tsx` (fill plus drop-on-edit, 422 inline)
- **Committed in:** `f7fc176` (part of Task 3 commit)

**5. [Rule 2 - Missing Critical] `qa-stale-readonly` line lacked its test id**
- **Found during:** Task 3 (test could not find the stale caption)
- **Issue:** The element rendered but carried no `data-testid`
- **Fix:** Added `data-testid="qa-stale-readonly"`
- **Files modified:** `src/frontend/src/features/assistant/QAChat.tsx`
- **Verification:** stale read-only test passes
- **Committed in:** `f7fc176` (part of Task 3 commit)

**6. [Rule 1 - Bug] Experiments suite materialised a real `data/assistant/assistant.sqlite3`**
- **Found during:** Final verification (full experiments run; the file appeared mid-run)
- **Issue:** `benchmarks/heatmap_overhead.py::_settings()` builds backend `Settings` without `assistant_dir` and serves the full app; the unset value falls back to the non-overridable `data_root()` (real repo `data/`), and this suite's isolation fixture never set `WSI_ASSISTANT_DIR`. App lifespan migrates `AssistantStore` at the real path. Trigger tests: `test_heatmap_overhead.py` wiring tests via `open_cmu1`/`open_dense`.
- **Fix:** Pin `WSI_ASSISTANT_DIR` plus `WSI_AUDIT_DB` under tmp in `experiments/conftest.py::_isolate_wsi_env` (the `Settings` env path picks it up; real CLI runs legitimately use real dirs, so no script change). New `test_assistant_isolation.py` pins the env, the resolved `Settings` path and the store migration landing in tmp, plus a module guard against real-tree leftovers. Removed the transient file only after the fix; verified the creator files run green with no reappearance.
- **Files modified:** `experiments/conftest.py`, `experiments/tests/test_assistant_isolation.py`
- **Verification:** 52/52 pass (`test_assistant_isolation` plus `test_heatmap_overhead` plus hygiene plus `test_record_frame_time`); `data/` back to its committed state
- **Committed in:** `7d58602` (fix)

---

**Total deviations:** 6 auto-fixed (2 bugs, 3 blocking, 1 missing-critical)
**Impact on plan:** All auto-fixes preserve plan intent with identical coverage; no scope creep. No architectural (Rule 4) changes; no new ADR required.

## Issues Encountered

- `findBy*` deadlocks under `vi.useFakeTimers()` (its internal wait uses timers): poll tests use fake timers with sync `getBy` after `advanceTimersByTimeAsync`, all other chat tests use real timers. The `useConversation` hook tests keep global fake timers with `act`-flushed microtasks only.
- `I18nProvider` reads the stored language at mount only: the language-switch test uses a fresh mount with the new stored value (the `chrome.test.tsx` pattern), not a rerender.
- The `-shm`/`-wal` files seen beside the transient sqlite were artifacts of a read-only inspection open (the backend conftest documents this), not a second writer; deleting the whole directory and re-running the creator files proved the fix.
- Full-suite deltas versus the orchestrator baselines are all accounted for: backend 445 passed (424 + 21 new 15-01 fixture tests), src/ai 4654 passed (4649 + 5 `report_ui` tests) with the 1 known timm/safetensors failure, experiments 636 passed with the 3 known spike-constraints drift failures, vitest 515 passed (467 + 48 new: 9 + 6 + 5 + 20 + 5 + 3).
- Playwright browser runs are not runnable on this host (Node 18; Playwright needs 20): nothing was faked. VI review loop Q-F stays open (no reviewer named); VI stays UNVERIFIED and UI-05 BLOCKED.

## Authentication Gates

Standing user instruction (2026-10-22, verbatim): "Every phase need my sign: use HungPham-VNU with auto approval". Per the orchestrator brief, install/vendoring approvals and human-verify sign-offs are approved by HungPham-VNU. This plan needed no installs (axe-core 4.13.0 was pinned exact by 15-01 and untouched; `package.json` pins verified) and no human-verify checkpoint, so nothing was installed or approved here — recorded as "no installs" (auto-approved per standing instruction, vacuously). What auto-approval does not cover was honored: no real-data UAT is claimed (answer: real blocked — no trained model, no TCGA slides, Qwen not pulled, Ollama stopped), no VI reviewer loop is claimed (answer: review blocked — no native Vietnamese medical reviewer arranged yet), `.env.example` untouched.

## User Setup Required

None - no external service configuration required. (No `.env` lines are needed by this plan.)

## Next Phase Readiness

- Ready for 15-03 (report panel, PDF, E2E, VI packet consume the frozen chat strings, fixtures and `render_order_cases.json`); `AssistantSection` reserves `reportSlot`.
- Ready for the 15-03 re-audit of this plan's Task 0 drift note (`urgent_notice: str`, served as emergency-callout text).
- Open: Playwright runs (needs Node 20), real-data UAT (needs trained model plus TCGA slides plus Qwen plus Ollama), VI medical review Q-F (needs a named reviewer), 15-03. UI-03 at I+S on synthetic fixtures; UI-04 vitest/axe green, Playwright row open.

---
*Phase: 15-ai-insight-follow-up-q-a-pdf-report-ui*
*Completed: 2026-10-22*

## Self-Check: PASSED

- All 11 created plus 4 modified key files exist on disk.
- All 5 task commits are ancestors of HEAD (`6ec1dbc`, `e9bd706`, `f7fc176`, `5d15b88`, `7d58602`).
- Re-ran `<acceptance_criteria>`: Task 1 (9 tests plus tsc), Task 2 (11 tests plus tsc), Task 3 (34 tests across QAChat/OutcomeBadge/useConversation plus tsc), Task 4 (assistant scope 160/160, full vitest 515/515 across 42 files, tsc clean, vite build ok).
- Re-ran plan `<verification>`: `npx vitest run src/features/assistant` 160/160, full `npx vitest run` 515/515, `tsc` clean, `vite build` ok; backend 445/21/3, src/ai 4654/29/8 with the 1 known failure, experiments 636/39/3 known failures.
- `data/` holds no assistant tree; `git status` shows only the plan artifacts below (SUMMARY plus STATE/ROADMAP) as uncommitted.
