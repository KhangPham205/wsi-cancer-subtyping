---
phase: 10-explainability-screening-output-ui
plan: 10
subsystem: api
tags: [fastapi, safety-texts, etag, pydantic, lifespan]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-05 wsi_ai.generation.safety_texts (load_safety_texts, SafetyTexts, SafetyTextsError) and the packaged safety_texts.v0.yaml"
provides:
  - "GET /api/assistant/safety-texts?lang=en|vi serving safety-texts/0 with content-hash ETag (st1-), 304 and Cache-Control private, no-cache"
  - "SafetyTextsResponse / SafetyTextsReview schemas (extra=forbid) in app/schemas/assistant.py"
  - "app.state.safety_texts loaded once in the lifespan (startup aborts on load failure) and deps.get_safety_texts accessor"
affects: [10-21 ScreeningService (receives the same app.state.safety_texts object), frontend safety-text clients, phase 14 (14-02 extends routes/assistant.py and schemas/assistant.py)]

actuals:
  tokens: 2700
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Startup-loaded, fail-closed packaged-data object on app.state with a Depends accessor in deps.py"
    - "Quoted content-hash ETag with exact If-None-Match compare, mirroring tiles.py"

key-files:
  created:
    - src/backend/app/api/routes/assistant.py
    - src/backend/app/schemas/assistant.py
    - src/backend/tests/test_safety_texts_api.py
  modified:
    - src/backend/app/main.py
    - src/backend/app/api/deps.py

key-decisions:
  - "ETag is the quoted string '\"st1-\" + sha256(texts_sha256|lang)[:16]', matching tiles.py quoting; en and vi differ because lang is in the hash input"
  - "The 200 body is serialised through SafetyTextsResponse.model_dump_json() so the extra=forbid schema is the single source of the wire shape; the 304 path returns ETag and Cache-Control only"
  - "load_safety_texts is imported into app.main so tests monkeypatch app.main.load_safety_texts to prove startup aborts"

patterns-established:
  - "Safety texts are loaded exactly once (lifespan, before any service) and shared by reference with later services"

requirements-completed: [XAI-05]

coverage:
  - id: D1
    description: "GET /api/assistant/safety-texts serves safety-texts/0 for en and vi from the single startup-loaded object (12 texts, version texts-0.1.0)"
    requirement: "XAI-05"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_en_and_vi_payload"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_texts_come_from_the_startup_object"
        status: pass
    human_judgment: false
  - id: D2
    description: "VI texts are flagged UNVERIFIED (all 12 keys in unverified_keys), EN is SOURCE with none; unsupported lang gives FastAPI's default 422"
    requirement: "XAI-05"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_unverified_keys_vi"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_invalid_lang_422"
        status: pass
    human_judgment: false
  - id: D3
    description: "Strict response schema, st1- ETag with exact If-None-Match 304, private no-cache, sorted byte-stable bodies, startup aborts on a broken texts file"
    requirement: "XAI-05"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_response_schema_forbids_extra"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_safety_texts_etag_304"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_safety_texts_sorted_and_stable"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_safety_texts_api.py#test_startup_fails_when_texts_invalid"
        status: pass
    human_judgment: false

duration: 12min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 10: Safety Texts API Summary

**Backend-owned safety texts v0 served at GET /api/assistant/safety-texts (en/vi) from one startup-loaded object, with a strict extra=forbid schema, content-hash `st1-` ETag/304 and VI flagged UNVERIFIED**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-19T10:59:00Z
- **Completed:** 2026-10-19T11:11:27Z
- **Tasks:** 2
- **Files modified:** 5 (3 created, 2 modified)

## Accomplishments
- The lifespan loads `load_safety_texts("v0")` into `app.state.safety_texts` before any service; a load failure propagates and aborts startup (fail closed, D-46/D-21). The route reads it through `deps.get_safety_texts`, the same object 10-21's ScreeningService will receive.
- `GET /api/assistant/safety-texts?lang=en|vi` returns `safety-texts/0 {schema_version, version, sha256, lang, texts, unverified_keys, review{status, reviewer, reviewed_at}}`; `lang` is `Literal["en","vi"]` so anything else is FastAPI's default 422.
- ETag `"st1-<16 hex>"`, exact `If-None-Match` returns 304 with ETag and `Cache-Control: private, no-cache` only; en and vi ETags differ; two GETs are byte-identical with sorted keys.
- Nine API tests in `test_safety_texts_api.py`; full backend suite 217 passed (208 before + 9).

## Task Commits

1. **Task 1 (tracer): The app loads safety texts at startup and serves the EN payload** - `0b5a02b` (feat)
2. **Task 2: VI review markers, ETag/304, strict validation, stable ordering** - `c21bea9` (test)

**Plan metadata:** recorded by the docs(10-10) commit that follows this file.

## Tracer gate

The tracer gate ran in its autonomous form per the user decision of 2026-10-19: after committing Task 1 its `<verify>` command was re-run end-to-end and passed (`tests/test_safety_texts_api.py` green), logged as `⚡ Tracer verified end-to-end — expanding`, then Task 2 started. No `checkpoint:human-verify` was returned for the tracer.

## Files Created/Modified
- `src/backend/app/api/routes/assistant.py` - router, `safety_texts_etag`, `get_safety_texts_route` (Phase 14 extends this file)
- `src/backend/app/schemas/assistant.py` - `SafetyTextsReview`, `SafetyTextsResponse`, both `extra="forbid"`
- `src/backend/app/main.py` - lifespan loads safety texts first; assistant router included under `/api`
- `src/backend/app/api/deps.py` - `get_safety_texts(request)`
- `src/backend/tests/test_safety_texts_api.py` - nine tests, all using the conftest tmp-isolated `settings` (D-58, R-40)

## Decisions Made
- ETag follows the quoting convention of `tiles.py` (`"..."` quoted), so tests compare the exact received header string.
- Response body is produced by `SafetyTextsResponse.model_dump_json()` for a single wire-shape source of truth; the route returns a plain `Response` so the 304 path carries no body.
- `load_safety_texts` is imported by name into `app.main` (as the plan's key link states) and the startup-failure test patches `app.main.load_safety_texts`.
- Phase 14 amendment recorded (14-02): "create or extend" `routes/assistant.py` and `schemas/assistant.py`; the merged Phase 14 response must keep `lang`, `texts` and `unverified_keys`.

## Deviations from Plan

### TDD ordering note (Task 2)

Task 2 is `tdd="true"`, but the tracer (Task 1) was specified to implement the route including the ETag and `Cache-Control` headers, and `lang` Literal validation and sorted ordering come for free from the 10-05 loader and the Literal type. The Task 2 tests therefore passed on first run (no failing RED state was reachable without deliberately deleting tracer code). Instead of skipping the fail-fast rule silently: the tests were committed as a `test(10-10)` commit, and a mutation check was run to prove they bite (changing `private, no-cache` to `public` and the `st1-` prefix to `st2-` made `test_safety_texts_etag_304` fail; the mutation was then reverted with `git checkout`). Only `test(10-10)` and `feat(10-10)` (tracer) commits exist; no separate Task 2 `feat` commit was needed because no production code changed in Task 2.

**Total deviations:** 0 auto-fixed (Rules 1-3); 1 process note above.
**Impact on plan:** None on behavior or scope; all must-have truths verified by tests.

## Issues Encountered
None. No timing-sensitive `src/ai` tests were run (only `src/backend` is touched).

## Known Stubs
None.

## Threat Flags
None: the one new endpoint and its `lang` query parameter are the plan's own T-10-10-01..04 surface, all mitigated (Literal -> 422, extra=forbid, content-hash ETag with private no-cache, fail-closed startup).

## User Setup Required
None - no external service configuration required. No new `WSI_*` setting was added.

## Next Phase Readiness
- 10-21 can pass `app.state.safety_texts` straight into `ScreeningService`.
- `AGENTS.md` still lists `src/backend/tests/` as 208 passed; the suite is now 217 passed (the count line is for a later docs plan to refresh).

## Self-Check: PASSED

- FOUND: src/backend/app/api/routes/assistant.py, src/backend/app/schemas/assistant.py, src/backend/tests/test_safety_texts_api.py
- FOUND commits: 0b5a02b, c21bea9
- Acceptance greps: `app.state.safety_texts` in main.py = 1, `assistant.router` = 1, `extra="forbid"` in schemas/assistant.py = 2
- Verification: `pytest tests/test_safety_texts_api.py` 9 passed; full backend suite 217 passed

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
