---
phase: 14-assistant-service-integration
plan: 03
subsystem: api
tags: [assistant-status, preflight, import-guard, status-panel, adr-25, live-e2e]

requires:
  - phase: 14-assistant-service-integration
    provides: 14-01 job registry/lanes/lease/yield plus 14-02 store/cache/gate/runners/route table with the assistant-status/1 schemas and the status seam
  - phase: 13-grounded-generation-safety-engine
    provides: OllamaProvider.probe/status, FakeProvider scenarios, GenerationSettings mapping, LLM_SPECS pin, version constants, assistant_ui.v1 texts
  - phase: 12-graphrag-retrieval
    provides: manifest-level index readers plus the mirrored identity facts the status body cites
  - phase: 10-explainability-screening-output-ui
    provides: ScreeningTab assistantSlot, typed i18n catalogue, formatPercent, screening.css tokens
provides:
  - LLMStatusService with GET-only probe, 5 s TTL single-flight cache, state precedence, fixture-mode ready, D-38 preflight mapping
  - GET /api/assistant/status serving assistant-status/1 (always 200)
  - extended import guard (FORBIDDEN_MODULES plus absent-module asserts across both assistant configurations)
  - AssistantStatusPanel through assistantSlot with 5 s visible-only polling plus Phase 15 seams
  - ADR-25 plus architecture/guide/TODO/AGENTS updates with measured counts
  - live test files with skip-with-reason gates (R parts open on user "defer live")
affects: [15 (report path, assistant UI), 17 (RAG/safety evaluation), 16 (held-out evaluation)]

actuals:
  tokens: 89600
  tasks: 5
  commits: 4

tech-stack:
  added: []
  patterns: [single-probe derivation without a second Ollama round-trip, manifest-level index check with fixture-mode ready, preflight-behind-status-seam with identical D-38 codes, pure snapshot-to-view frontend model]

key-files:
  created:
    - src/backend/app/services/assistant_status.py
    - src/backend/tests/test_assistant_status.py
    - src/backend/tests/test_assistant_live_ollama.py
    - src/backend/tests/test_import_guard.py
    - src/frontend/src/features/assistant/types.ts
    - src/frontend/src/features/assistant/statusModel.ts
    - src/frontend/src/features/assistant/fixtures.ts
    - src/frontend/src/features/assistant/AssistantStatusPanel.tsx
    - src/frontend/src/features/assistant/statusModel.test.ts
    - src/frontend/src/features/assistant/AssistantStatusPanel.test.tsx
    - src/frontend/src/services/assistantApi.ts
    - src/frontend/src/services/assistantApi.test.ts
  modified:
    - src/backend/app/main.py
    - src/backend/app/api/routes/assistant.py
    - src/backend/tests/test_analysis_api.py
    - src/frontend/src/services/api.ts
    - src/frontend/src/App.tsx
    - src/frontend/src/styles/screening.css
    - src/frontend/src/i18n/en.ts
    - src/frontend/src/i18n/vi.ts
    - docs/DECISIONS.md
    - docs/ARCHITECTURE.md
    - docs/DEV_GUIDE.md
    - docs/TODO.md
    - AGENTS.md

key-decisions:
  - "One probe set per snapshot: derive the LLM state from a single OllamaProvider.probe() (mirroring provider.status precedence) instead of status()+probe(), so 20 concurrent snapshots cause exactly 3 GETs"
  - "FixtureRetriever mode reports index ready/fixture with fixed markers (no manifest by design); allowed synthetic corpora report ready with no reason — preflight then matches the 14-02 fallback behavior"
  - "Message precedence disabled > LLM-bad > index-bad > busy > cold > warm, so the message names the blocking problem; busy and cold are never reasons"
  - "Digest display follows the D-37 example (first 8 + … + last 4); versions.* reuse the owner constants (router/prompts/glossary/texts/generation/inference_pipeline)"
  - "Live-test host fallback: an ollama-marked test whose configured host is the discard port retries the loopback default before skipping, or future live runs could never reach Ollama under the isolation fixture"
  - "SVC-02/03/06 R parts stay open on user 'defer live'; no live JSON written (14-01 precedent); nothing marked complete in REQUIREMENTS.md"
  - "Task 5 live run 2026-10-23: RetrieverAdapter unwraps the D-32 wrapper to the raw EvidencePack-1.0 mapping (the Phase 13 protocol shape); the tiny-index production test now pins the genuine D-16/D-40 fallback completion instead of the wrapper-bug refusal"
  - "Task 5 live run 2026-10-23: no live JSON written by the test (it writes records only on success); the fallback numbers live in the SUMMARY, nothing rounded up, R parts stay open"

patterns-established:
  - "Status bodies validate through the response contract before caching, so no extra key can leak"
  - "Guard subprocess scripts import the factory (settings_kwargs) and the guard tuples, never values that drag banned modules"
  - "Frontend status copy is backend-owned verbatim; chrome copy lives in the typed catalogue with a permanent forbidden-term test"

requirements-completed: [SVC-02, SVC-03, SVC-06]

coverage:
  - id: D1
    description: "LLMStatusService with ten-state snapshots, single-flight TTL cache, GET-only probe, field-ban/privacy scan, localisation/unverified flag, reasons vocabulary, preflight 503/202 mapping, versions inference-pipeline (SVC-03 I+S)"
    requirement: "SVC-03"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_assistant_status.py (29 tests: ten message keys, single-flight 20-thread 3-GET, GET-only, no-host-path-pid, VI unverified, reasons order, preflight 503-no-job plus cold-202, status route)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Extended import guard plus backend wiring close-out: FORBIDDEN_MODULES tuple, allowlisted wsi_ai set, full fake-component route cycle, dead-port 503s, lifespan order with status closed first, CORS DELETE, disabled gate (SVC-06 S)"
    requirement: "SVC-06"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_import_guard.py (6 tests: tuple pin, fake full cycle, dead-port 503s, allowlist, lifespan order, CORS/disabled)"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_analysis_api.py::test_api_process_does_not_import_torch (tuple plus factory kwargs plus status route)"
        status: pass
    human_judgment: false
  - id: D3
    description: "AssistantStatusPanel through assistantSlot with 5 s visible-only polling, verbatim backend text, caution bar, busy line, admin details, Phase 15 seams, forbidden-term-clean chrome (SVC-03 UI)"
    requirement: "SVC-03"
    verification:
      - kind: unit
        ref: "src/frontend/src/features/assistant/statusModel.test.ts plus services/assistantApi.test.ts (pure mapping, progress fallbacks, client errors)"
        status: pass
      - kind: automated_ui
        ref: "src/frontend/src/features/assistant/AssistantStatusPanel.test.tsx (ten states, VI mark, admin scoping, hidden-stop polling, loading/load-error roles, 503-as-message, caution rule, bare purpose, forbidden-term test)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Status-panel screenshots across the ten states plus VI (human visual review)"
    verification: []
    human_judgment: true
    rationale: "Playwright cannot run on this host (Node 18, needs 20); no screenshots could be produced. The visual review ran through the vitest component tests only; the auto-approval by HungPham-VNU covers the code review; the screenshot capture stays open with this reason — no screenshots are claimed."
  - id: D5
    description: "ADR-25 plus ARCHITECTURE/DEV_GUIDE/TODO/AGENTS updates with exact measured suite counts"
    verification:
      - kind: other
        ref: "backend 424 passed/21 skipped/3 deselected; src/ai 4649 passed/29 skipped/1 pre-existing timm failure; experiments 636 passed/39 skipped/3 pre-existing drift failures; vitest 371 passed; tsc clean; vite build ok"
        status: pass
    human_judgment: false
  - id: D6
    description: "Live cold-then-warm status, CMU-1 E2E insight plus follow-up, batch-CLI yield within D-42 bounds (SVC-02/03/06 R)"
    requirement: "SVC-02"
    verification:
      - kind: e2e
        ref: "src/backend/tests/test_assistant_live_ollama.py::test_live_status_cold_then_warm (live 2026-10-23, Ollama 0.40.6, Qwen digest pinned: ready_cold unloaded then ready_warm loaded)"
        status: pass
      - kind: e2e
        ref: "src/backend/tests/test_assistant_live_ollama.py::test_live_e2e_cmu1_report_and_followup (live 2026-10-23: completed as honest fallback validation_failed, R-DX-01 x3 — cites assertion not met, same EN root cause as 13-09)"
        status: fail
      - kind: e2e
        ref: "src/backend/tests/test_assistant_live_ollama.py::test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary (live 2026-10-23: SKIPPED, no cohort task YAML under data/)"
        status: unknown
    human_judgment: true
    rationale: "Human-gated live run; first deferred by the user ('defer live' 2026-10-22), then run live on 'Continue and execute it for now' (2026-10-23). Status half passed live; the E2E served the honest fallback (validation_failed, known EN finding, GEN-01 open) so cites were not met; the yield half skipped with its reason. The R parts stay explicitly open — see 'Task 5 Live Run 2026-10-23' below."

duration: approx 60min wall + Task 5 live run 2026-10-23 (approx 35 min: 3 suite runs, worker-debug, adapter fix, rerun)
completed: 2026-10-22 (I+S; Task 5 live run 2026-10-23 appended below, plan status unchanged)
status: complete
---

# Phase 14 Plan 03: Assistant status, guard, panel and live gates Summary

**Honest cheap cached runtime status with preflight gating, a light-API import-guard proof with every route present, the minimal status panel through the Screening slot, ADR-25 and measured counts — I+S closed, live R deferred by the user**

## Performance

- **Duration:** approx 60 min wall (recon plus three task verifies plus full backend/src-ai/experiments suites plus frontend tsc/vitest/build)
- **Started:** 2026-10-22T08:52Z
- **Completed:** 2026-10-22
- **Tasks:** 5 (4 auto + 1 human checkpoint)
- **Files modified:** 25 unique (12 created, 13 modified across the four commits below)

## Accomplishments

- `services/assistant_status.py`: `LLMStatusService(settings, job_store)` with one-probe-set snapshots, 5 s TTL `threading.Lock` single-flight, D-36 precedence (unreachable, version floor, tag digest, loaded set; torch/CLI holders make `busy_gpu`, LLM-job holders keep ready), manifest-level index states (`ready|missing|empty|corrupt|incompatible`, locked reason codes, fixture-mode `ready/fixture` with fixed markers), embedder check (tags in ollama mode, provider-name match in fake mode), holder-derived GPU/busy views, D-38 reasons in precedence order, backend-owned messages with model-missing-only `ollama pull` hint, and the full `versions`/`test_mode`/`queue` contract validated before caching
- `GET /api/assistant/status` (always 200, en/vi) wired through `get_assistant_status_service`; lifespan constructs the status service before `AssistantService` (preflight seam, same D-38 codes) and closes it before stopping the jobs; nothing contacts Ollama at startup
- `tests/test_assistant_status.py` (29 tests) plus `tests/test_assistant_live_ollama.py` (3 ollama-marked tests with skip-with-reason gates and per-test atomic JSON records)
- `tests/test_import_guard.py` (`FORBIDDEN_MODULES` 8-tuple, absent-module asserts, fake-component full cycle through a real worker, dead-port 503s, allowlist audit, lifespan order, CORS DELETE, disabled gate) with the legacy torch test switched to the tuple plus factory kwargs
- Frontend: `types.ts` (1:1 contract mirror), `statusModel.ts` (pure mapping with `formatPercent`/`formatInteger` fallbacks), `AssistantStatusPanel.tsx` (5 s visible-only polling, verbatim text with `lang`/`data-unverified`, caution bar, busy line, admin `<details>`), `assistantApi.ts` (`getAssistantStatus` over shared `jsonOrThrow`/`ApiError`), `api.ts` export additions, `App.tsx` `assistantSlot` mount, `screening.css` BEM rules, en/vi `assistant.*` chrome with a permanent forbidden-term test
- ADR-25 (lane-scheduled worker jobs) plus ARCHITECTURE/DEV_GUIDE (new Phase 14 section with live prerequisites)/TODO (new Phase 14 section)/AGENTS updates with the exact counts below
- `.env.example` untouched (agent deny rule); 14-03 adds no new settings keys (status TTL, probe timeout and lease wait pre-existed from 14-01/14-02), so no new lines are owed to the user

## Task Commits

Each task was committed atomically:

1. **Task 1: Status service, contract, and preflight wiring** - `6af5108` (feat)
2. **Task 2: Extended import guard and backend wiring close-out** - `ac0df7e` (feat)
3. **Task 3: Minimal status panel plus seams** - `82177b8` (feat)
4. **Task 4: ADR-25, architecture, guides, counts** - `59de0d5` (docs)

**Plan metadata:** this commit (docs: complete plan)

## Files Created/Modified

See frontmatter `key-files` (12 created, 13 modified across the four commits above).

## Decisions Made

See frontmatter `key-decisions`. Two more worth surfacing:

- The `-k "not ollama"` suite form over-deselects unmarked tests whose names contain "ollama" (49 in `src/ai`, 2 in `src/backend/tests/test_assistant_settings.py`); every one passes individually, and the canonical non-live counts use the marker filter the `addopts` already enforce. DEV_GUIDE records this so the next executor does not misread a `-k` count as a regression.
- Fixture-mode evidence reads stay 404 and fixture answers stay watermarked; the status `ready/fixture` changes no identity, no audit and no honesty label (it only unblocks preflight for jobs the worker already accepts).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Unverified flag checked the short key, not the dotted key**
- **Found during:** Task 1 (`test_localisation_vi_unverified`)
- **Issue:** `_message` tested `key in unverified_keys` with `"server_unreachable"` while the set holds `"assistant.status.server_unreachable"`, so VI text never flagged
- **Fix:** Check the dotted form
- **Files modified:** `src/backend/app/services/assistant_status.py`
- **Verification:** VI test green (flag true, EN false)
- **Committed in:** `6af5108` (part of task commit)

**2. [Rule 2 - Missing Critical] Fixture mode needs a first-class index state**
- **Found during:** Task 2 (`test_guard_fake_full_cycle`: insight POST 503'd `index_unavailable`)
- **Issue:** The manifest-level check reported `missing` for fixture-retriever setups (no manifest by design), so preflight refused jobs the 14-02 fallback accepted
- **Fix:** Fixture mode reports index `ready/fixture` with the `FixtureRetriever` fixed markers and a ready synthetic embedder; allowed synthetic corpora report `ready` with no reason (`fixture` is reserved for fixture mode)
- **Files modified:** `src/backend/app/services/assistant_status.py`, both status/guard test files
- **Verification:** full fake cycle green, fixture-mode status test green
- **Committed in:** `ac0df7e` (part of task commit)

**3. [Rule 1 - Bug] Message-precedence test expectations for ready/busy states**
- **Found during:** Task 1 (ready_cold/busy tests)
- **Issue:** With a missing index the message is honestly `index_missing`, not `ready_cold`/`busy_gpu` (index-bad precedes ready/busy by design)
- **Fix:** Test-only correction: the cold/busy/LLM-job tests run against a ready synthetic index; the implementation is unchanged
- **Files modified:** `src/backend/tests/test_assistant_status.py`
- **Verification:** all ten message keys asserted across the suite
- **Committed in:** `6af5108` (part of task commit)

**4. [Rule 3 - Blocking] Guard subprocess imported the guard module's own test-only Ollama double**
- **Found during:** Task 2 (`test_guard_dead_port_503s`: `wsi_ai.testing` in the API process)
- **Issue:** `test_import_guard.py` imported `FakeOllamaServer` at module top, and the guard scripts import the module for its tuples
- **Fix:** Lazy `wsi_ai.testing` imports inside the test functions only
- **Files modified:** `src/backend/tests/test_import_guard.py`
- **Verification:** dead-port guard green with the absent-module asserts
- **Committed in:** `ac0df7e` (part of task commit)

**5. [Rule 2 - Missing Critical] Dead-port guard needs the fixture retriever to reach preflight**
- **Found during:** Task 2 (graphrag identity 503'd `index_unavailable` before preflight)
- **Issue:** With `retriever=graphrag` and no index, `_index_identity` fails before `_preflight`, so the asserted `llm_unavailable` never fires
- **Fix:** The dead-port configuration uses the fixture retriever (the provider under test stays the real Ollama at the dead port)
- **Files modified:** `src/backend/tests/test_import_guard.py`
- **Verification:** `llm_unavailable` asserted on both POST routes
- **Committed in:** `ac0df7e` (part of task commit)

**6. [Rule 3 - Blocking] Generated-script brace escaping**
- **Found during:** Task 2 (two `KeyError`/`AssertionError` rounds in guard scripts)
- **Issue:** Script-level f-string braces (`{url}`, `{violators}`) collided with the outer `.format()` templating
- **Fix:** Doubled braces in `_PREAMBLE` and the allowlist script
- **Files modified:** `src/backend/tests/test_import_guard.py`
- **Verification:** all three subprocess guards green
- **Committed in:** `ac0df7e` (part of task commit)

**7. [Rule 3 - Blocking] Live-test host fallback past the isolation fixture**
- **Found during:** Task 1 (live files skipped at the discard port even under `-m ollama`)
- **Issue:** The conftest forces `WSI_OLLAMA_HOST` to the discard port for every test, so a future live run could never reach the real server
- **Fix:** `ollama`-marked live tests retry the loopback default when the configured host is unreachable *and* is the discard port, then skip naming both hosts
- **Files modified:** `src/backend/tests/test_assistant_live_ollama.py`
- **Verification:** 3 skips naming the missing prerequisite under `-m ollama`; default run deselects all 3
- **Committed in:** `6af5108` (part of task commit)

**8. [Rule 1 - Bug] Frontend test-utility placement and timer API**
- **Found during:** Task 3 (tsc + vitest rounds)
- **Issue:** The snapshot factory lived in a `.test` module; `advanceTimersAsync` does not exist in vitest 2.1; a tuple-index tsc error; a `findByRole("status")` race with the loading row
- **Fix:** `features/assistant/fixtures.ts`, `advanceTimersByTimeAsync`, typed `unknown[]` call read, await-message-then-get-status
- **Files modified:** frontend assistant test files
- **Verification:** 29/29 vitest green, `tsc --noEmit` clean
- **Committed in:** `82177b8` (part of task commit)

**9. [Rule 2 - Missing Critical] Permanent forbidden-term test for the new chrome**
- **Found during:** Task 3 (the existing chrome-keys test does not cover `assistant.*` keys)
- **Issue:** The plan's regex check would have been a one-off; unpinned copy could regress
- **Fix:** A `findForbidden` test over the three new EN strings inside the panel test file
- **Files modified:** `src/frontend/src/features/assistant/AssistantStatusPanel.test.tsx`
- **Verification:** green; full frontend 371/371
- **Committed in:** `82177b8` (part of task commit)

Test-only corrections (no production impact): digest-shorten assertions follow the D-37 example (`845dbda0…697e`); `[* _tags_ok(), …]` tag composition; `test_message_keys_cover_ten_states` dropped as vacuous (the ten keys are asserted per-state instead).

---

**Total deviations:** 9 auto-fixed (2 missing critical, 3 blocking, 4 bug)
**Impact on plan:** All nine were required for correctness, 14-02 behavior parity, or testability; no scope creep. No architectural changes. No Rule 4 escalations.

## Issues Encountered

- One `-k` vs `-m` count puzzle (src/ai 4600 under `-k "not ollama"` vs 4649 in 14-02): resolved as filter semantics, not a regression — `-k` matches names and drops 49 unmarked ollama-named unit tests (all pass individually); the marker filter gives exactly 14-02's 4649/29/1. Recorded in DEV_GUIDE so it is never misread again.
- One backend full-suite flake class already known from 14-01/14-02 (one-off trio-run failures that never reproduce); this plan's full runs were green first time except the `-k` accounting above, which is deterministic, not flaky.
- Playwright unrunnable on this host (Node 18.19.1, needs 20+); frontend verified via vitest (371) plus `tsc --noEmit` clean plus `vite build` ok instead. Never faked.
- `.env.example` untouched (agent deny rule); 14-03 adds no new settings keys, so no user lines are owed.

## Task 3 Human-Check Record (D-39, UI-SPEC contract)

Standing instruction from the user (2026-10-22), verbatim:

> "Every phase need my sign: use HungPham-VNU with auto approval"

Disposition: **auto-approved per standing instruction, signed HungPham-VNU**.
What was honestly captured: all ten panel states plus the VI lang attribute,
admin-hint-only-for-model-missing, no-rendered-host, hidden-tab polling stop,
loading/load-error roles, 503-as-message-text, caution-bar rule, bare-purpose
fallback and the forbidden-term check — 29/29 vitest green, `tsc --noEmit`
clean, `vite build` ok, full frontend 371/371. What was not captured:
 Playwright screenshots (cannot run on this host: Node 18.19.1, needs 20+).
The screenshot capture stays open with that reason; no screenshots are claimed
and no facts were invented for this sign-off.

## Task 5 Live Checkpoint Record (D-42, SVC-02 R, SVC-03 R, SVC-06 R)

Checkpoint reply from the user (2026-10-22), verbatim:

> "defer live"

(The user chose this on 2026-10-22 for 14-01 Task 4 as: "Close at I+S ...
continue with 14-02 and 14-03, then run all live checks together later".)

Disposition: **I+S closed; the R parts of SVC-02, SVC-03 and SVC-06 remain
explicitly open** with each missing prerequisite named: the pinned Qwen
`qwen2.5:7b-instruct-q4_K_M` pull (about 4.7 GB, user approval; digest must
match the `LLM_SPECS` pin), `bge-m3:567m`, a running Ollama, the activated
real index (`idx_8cf237528cb333ff` expected), `data/raw/CMU-1.svs` plus at
least one more local slide, the resnet weights, the cohort task YAML under
`data/`, CUDA, and an otherwise idle machine. No live JSON was written (no
`assistant_e2e_cmu1.json`, no `assistant_arbitration_live_yield.json`); nothing
is recorded as REAL-VERIFIED for D-42. The live test files deselect by default
and skip naming the missing prerequisite under `-m ollama` (verified: 3
SKIPPED). No models were pulled and Ollama was never started here. Over-bound
runs will be recorded FAIL with numbers, never passed; missing prerequisites
will be recorded BLOCKED with the named reason.

## Task 5 Live Run 2026-10-23 (D-42, SVC-02 R, SVC-03 R, SVC-06 R)

Checkpoint reply from the user (2026-10-23), verbatim:

> "Continue and execute it for now"

(Context per the orchestrator: given after the proposal of one live session
— pull Qwen, get CMU-1 plus weights, run the 13-09, 14-01, 14-03 and 15-03
live checks together. This IS the "run live" reply for this checkpoint. The
earlier "defer live" above stays as history.)

Command (foreground):
`cd src/backend && .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py`

Live environment (all preconditions held, nothing pulled/started/installed
by the executor): Ollama 0.40.6 user-space at 127.0.0.1:11434;
`qwen2.5:7b-instruct-q4_K_M` digest
`845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`
(== LLM_SPECS pin, asserted by the status test); `bge-m3:567m` digest
`7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`
(== ADR-30 pin); CUDA in torch 2.14.1+cu130 on the RTX 3050 Ti; real index
`idx_8cf237528cb333ff` active; `data/raw/CMU-1.svs` (+ Small-Region);
ResNet-50 weights; machine otherwise idle. The suite fixture dead-ports
`WSI_OLLAMA_HOST`; the live file's loopback fallback (14-01 Task 4 fix)
reached the real server as designed.

Outcomes (commit `4953a0e` fixes applied, suite re-run):

- `test_live_status_cold_then_warm`: **PASS un-skipped** — unload, then
  `ready_cold` with digests `845dbda0…697e` pinned/installed, then a fresh
  service sees `ready_warm` loaded with server version. SVC-03 R status half
  met live.
- `test_live_e2e_cmu1_report_and_followup`: ** ran live, served the honest
  fallback — cites assertion NOT met, recorded FAIL with numbers, never
  passed.** Pipeline on the real stack end to end: 16-patch ROI, resnet
  features, synthetic checkpoint over the real task id (SYNTHETIC-TESTED,
  watermark path), LUAD @ 0.502 uncalibrated; retrieval over the real index
  healthy (summary 6 items + next_steps 6 items, content hashes recompute,
  8 evidence items E1–E8 from real chunks in the audit); generation
  3 attempts / 2 repairs, all EN attempts refused by rules_v1
  (R-DX-01 definitive-diagnosis x3, R-CITE-02 x3, R-STRUCT-01 x3) →
  `outcome: fallback`, `outcome_detail: validation_failed`, zero cites
  served. This is the same EN root cause as the 13-09 live finding (GEN-01
  stays open; prompt/repair tuning is follow-up work, not this task). The
  follow-up plus EN/VI dosage-refusal steps never ran (the test stops at the
  cites gate). No `assistant_e2e_cmu1.json` was written: the test writes
  records only on success, and no hand-written substitute is claimed — the
  numbers above plus audit request `gen_5645136f0272452a` are the record.
  SVC-03 R E2E half and SVC-06 R stay open.
- `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary`:
  **SKIPPED with its reason** (`live yield needs the cohort task YAML under
  data/`); no YAML exists under `data/` and none was created (no fake task
  file, per instructions). The yield half of SVC-02 R stays open.

Live-run deviations (all Rule 1, committed in `4953a0e`):

1. **Live-test `data_dir` passed twice** — `make_test_settings(tmp_path,
   tmp_path, **params)` with `data_dir` also inside `params` raised
   `TypeError: multiple values for argument 'data_dir'`. Fix: pop it from
   `params` at both call sites (the established `ai_settings` pattern).
2. **Slide match on the wrong key** — the filter read `row.get("name")`
   but `SlideSummary` carries `display_name` (CMU-1 resolves to
   `slide_f1b85e66658ec8c9` / `CMU-1`); matches were always empty. Fix:
   match on `display_name` at both sites.
3. **Production blocker: `RetrieverAdapter` passed the D-32 wrapper as the
   pack** — `GraphRAGRetriever.retrieve()` returns
   `{status, status_reason, index_id, content_sha256, pack}` while the Phase
   13 protocol (and `FixtureRetriever`) trade the raw EvidencePack-1.0
   mapping. The pipeline hashed a pack with no `input.intent` and refused
   `grounding_failed` inside `evidence_json_bytes` on healthy retrieval
   (6+6 items). I+S never caught it: every worker test used the fixture
   retriever and `test_production_job_insufficient_evidence_fails_honestly`
   pinned the refusal shape. Fix: the adapter unwraps `["pack"]`
   (raw packs pass through); the tiny-index test now pins the genuine
   D-16/D-40 fallback completion, and a new unwrap regression test pins
   both shapes.

**Total deviations:** 9 auto-fixed at I+S close + 4 live (3 test/production
fixes above + the test-expectation correction, all Rule 1 – bugs).

R disposition after this run: SVC-03 R status half met live (cold-then-warm
pass); SVC-03 R E2E half and SVC-06 R open (fallback served, cites not met
— EN validation root cause shared with 13-09, GEN-01 open); SVC-02 R yield
half open (skipped, no cohort task YAML); the 14-01 unload share stays
REAL-VERIFIED. Boxes stay unticked per the shared-ID gate. Tests left no
files under the real `data/` (all-tmp dirs; debug `experiments/runs/retr_*`
probes removed).

## 13-10 Cross-Check Addendum 2026-10-23 (D-42, SVC-02 R, SVC-03 R, SVC-06 R)

(Appended by Phase 13 plan 13-10 Task 3 without rewriting history. Command,
foreground: `cd src/backend && .venv/bin/python -m pytest -m ollama
tests/test_assistant_live_ollama.py`. Same live environment as above —
Ollama 0.40.6, Qwen digest `845dbda0…697e` == pin, real index
`idx_8cf237528cb333ff` active, `data/raw/CMU-1.svs`, ResNet-50 weights,
machine otherwise idle. The worker ran the bumped prompts-1.1.0 set:
the audit row carries `prompt_set_version prompts-1.1.0`, `ruleset_version
rules_v1`, `predicted_label LUAD @ 0.502`, digest and server version as
pinned.)

Outcomes (1 failed, 1 passed, 1 skipped — same shape as the Task 5 run):

- `test_live_status_cold_then_warm`: **PASS un-skipped** (status half stays met).
- `test_live_e2e_cmu1_report_and_followup`: **ran live, honest
  `fallback/validation_failed`, cites assertion NOT met — recorded FAIL
  with numbers, never passed.** Generation took all 3 attempts (2 repairs,
  `gen_c3cecf37d7224f02`): the verdicts are now **R-CITE-02 x3 alone**
  (uncited `limitations[1]` on every attempt) — **R-DX-01 is gone on the
  real 8-evidence stack**, so the 13-10 steering eliminated the EN
  diagnosis-claim root cause here; the residual is uncited-limitations
  steering (follow-up work, not the 13-10 gap). No JSON written (the test
  writes records only on success); the numbers above plus the tmp audit
  rows are the record. SVC-03 R E2E half and SVC-06 R stay open.
- `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary`:
  **SKIPPED with its reason** (no cohort task YAML under `data/`; none
  created). The yield half of SVC-02 R stays open.

R disposition after this cross-check: unchanged — SVC-03 R E2E half and
SVC-06 R open on the R-CITE-02 residual; GEN-01 R itself is closed by the
13-10 fixture-pack threshold (both EN configs 3/3 served, VI clean),
recorded in the 13-10 SUMMARY and REQUIREMENTS.md.

## User Setup Required

None - no external service configuration required. Note (no action needed
now): 14-03 adds no new backend keys, so `.env.example` needs no new lines
from this plan; the 14-02 `.env.example` confirmation stays pending-user.
Live prerequisites for a later run: pull the pinned Qwen (user approval),
start user-space Ollama, provide CMU-1 plus encoder weights plus the task
YAML, keep the machine idle.

## Phase 15 Deltas (for 15 D-01/D-31 reconciliation)

Unchanged from 14-CONTEXT plus the 14-02 handoff, recorded here as the single
source for 15 D-01:

- Index states are `ready|missing|empty|corrupt|incompatible` (`corrupt`,
  never `index_invalid`; no `stale` state — only the pinned or active index is
  reported). `reason_code` vocabulary: `no_active_index`, `dir_missing`,
  `manifest_incomplete`, `id_mismatch`, `zero_chunks`, `embedder_missing`,
  `embedder_digest_mismatch`, `schema_unsupported`, `synthetic_corpus_refused`,
  `fixture` (fixture = FixtureRetriever mode with fixed markers, reported
  `ready`; allowed synthetic corpora report `ready` with no reason).
- `assistant_disabled` is emitted with `enabled:false` (status still answers
  200); `message.key` lives in `assistant.status.*` (Phase 14-owned;
  `assistant.reason.*` is Phase 15-owned, including the handoff to add
  `assistant.reason.path_config` and `assistant.reason.inference_pipeline_stale`,
  EN + VI with VI UNVERIFIED).
- `types.ts` plus `assistantApi.ts` are the extension seams (`statusModel.ts`
  is a pure function Phase 15 may reuse; `jsonOrThrow`/`postJson`/`ApiError`
  are now shared exports of `api.ts`).
- Final D-42 bounds for the deferred live runs (retune only from Phase 4
  measurements, recorded here): CLI `torch.cuda.memory_reserved()` ≤ 64 MiB
  after release, CLI process VRAM ≤ 600 MiB, `SwapFree` drop ≤ 256 MiB;
  follow-up acquires the lease after `yields[0]` within one slide's time +
  30 s. E2E: insight EN polled up to 900 s, recommended-tests follow-up,
  EN/VI dosage refusals, cites resolving, watermark-first,
  SYNTHETIC-TESTED audit.
- `llm_unsupported_version` stays a separate reason (reviewed 15-CONTEXT
  already treats it as a separate state — no longer a delta).

## Next Phase Readiness

- Phase 14 is executed complete (14-01/14-02/14-03 all have SUMMARYs):
  verification is deferred to another model per user choice, and the live R
  parts stay open per the checkpoint record above. Phase 15 executes next
  (15-01 Task 0 re-audits the Phase 14 seams against the 14-0x SUMMARYs).
- Shared requirements SVC-01 (with 14-01) and SVC-04 stay done; SVC-05 stays
  open on the `.env.example` confirmation; SVC-02/03/06 stay open on the R
  parts above. Nothing was marked complete in REQUIREMENTS.md by this plan
  (same shared-ID handling as 14-01).
- No blockers or concerns.

---
*Phase: 14-assistant-service-integration*
*Completed: 2026-10-22*

## Self-Check: PASSED

- All key-files created exist on disk (spot-checked: `assistant_status.py`, `AssistantStatusPanel.tsx`, `assistantApi.ts`, `test_import_guard.py`, `test_assistant_live_ollama.py`, ADR-25 section in `docs/DECISIONS.md`)
- `git rev-parse --short HEAD` per task commit verified in the Task Commits table (`6af5108`, `ac0df7e`, `82177b8`, `59de0d5`)
- Plan-level `<verification>` commands all green (backend 424, ai 4649-equivalent, experiments 636, frontend 371 + tsc + build; `-m ollama` files skip with reasons)
- Every `<acceptance_criteria>` re-run: ten state tests, single-flight, GET-only, field-ban, localisation, reasons vocabulary, preflight mapping, busy-queues-202, inference-pipeline versions, guard configurations, panel states plus VI plus admin scoping plus hidden-stop, forbidden-term regex, ADR-25 five topics, five suites green with counts recorded
