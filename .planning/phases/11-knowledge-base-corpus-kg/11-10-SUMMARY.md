---
phase: 11-knowledge-base-corpus-kg
plan: 10
subsystem: knowledge
tags: [fetch, httpx, efetch, jats, xxe, glossary-api, rate-limit, staging, gitignore-guard]

requires:
  - phase: 11-knowledge-base-corpus-kg (11-01)
    provides: "Q4 = q4-unexpected decision: FetchError reason unexpected_content for bot/challenge pages"
  - phase: 11-knowledge-base-corpus-kg (11-04)
    provides: "registry.SourceEntry/Registry models (url, alt_urls, identifiers, html, api) the fetchers consume"
  - phase: 11-knowledge-base-corpus-kg (11-08)
    provides: "rag-build extra (lxml 6.1.3, beautifulsoup4) the JATS and HTML checks import lazily"
provides:
  - "KB-02 acquisition library: Fetcher (http/efetch/glossary api), XXE-safe _jats helpers, staging writer with fetch.json, gitignore guard, challenge-page refusal"
affects: [11-11, 11-14, 11-27]

actuals:
  tokens: 15684
  tasks: 3
  commits: 3
plan_head_before: 707adfd3b468e8a7d4a1d92c2a98a364b687242c
plan_head_after: db8856ed5cc72c18695206fc3f6f09c77a99d947

tech-stack:
  added: []
  patterns: ["injected transport/clock/sleep/now for offline deterministic fetcher tests (GdcClient analog)"]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/fetch.py
    - src/ai/wsi_ai/knowledge/_jats.py
    - src/ai/tests/test_knowledge_fetch.py
    - src/ai/tests/fixtures/knowledge/recorded/cancer_gov_page.html
    - src/ai/tests/fixtures/knowledge/recorded/challenge_page.html
    - src/ai/tests/fixtures/knowledge/recorded/efetch_ali_only.xml
    - src/ai/tests/fixtures/knowledge/recorded/efetch_xlink_license.xml
    - src/ai/tests/fixtures/knowledge/recorded/efetch_no_license.xml
    - src/ai/tests/fixtures/knowledge/recorded/glossary_search.json
    - src/ai/tests/fixtures/knowledge/recorded/glossary_term.json
  modified: []

key-decisions:
  - "TOOL_VERSION fetch-1.0.0 recorded in every fetch.json; staged names page.html / PMC<digits>.xml / terms.json; staging ts dirs use %Y-%m-%dT%H%M%SZ"
  - "Credential scrub lives in stage(), the single choke point, so no recorded URL can carry tool/email/api_key even after redirects"
  - "fetch_all_auto records KnowledgeError per source (error_code/reason) and maps anything else to internal_error; one bad source never stops the batch"

patterns-established:
  - "Fetcher pacing/retries through injected clock/sleep; MockTransport + fixed now() for byte-exact staging assertions"

requirements-completed: [KB-02]

coverage:
  - id: D1
    description: "Fetcher http path (UA, streamed 10 MB cap, content-type, final-host check, retries, gitignore guard) stages into data/knowledge/staging with fetch.json"
    requirement: KB-02
    verification:
      - kind: unit
        ref: "tests/test_knowledge_fetch.py (11 http tracer tests: staging, cap, content-type, redirect, backoff, guard)"
        status: pass
    human_judgment: false
  - id: D2
    description: "efetch JATS acceptance (ali:license_ref + xlink licence, pmcid/body checks, XXE-safe parse, challenge-page refusal)"
    requirement: KB-02
    verification:
      - kind: unit
        ref: "tests/test_knowledge_fetch.py (9 Task 2 tests incl. test_xxe_external_entity_not_resolved)"
        status: pass
    human_judgment: false
  - id: D3
    description: "NCI glossary API bundle (Begins search, exact-name pick, sorted terms.json), source dispatch, fetch-all-auto, credential non-persistence"
    requirement: KB-02
    verification:
      - kind: unit
        ref: "tests/test_knowledge_fetch.py (7 Task 3 tests incl. test_ncbi_email_never_persisted)"
        status: pass
    human_judgment: false

duration: 15min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 10: KB-02 Acquisition Fetchers Summary

**httpx Fetcher for http, PMC efetch and the NCI glossary API with JATS/licence acceptance, bot-wall refusal, rate limits, ignored-staging writes and credential-free records — 27 offline tests, full suite green.**

## Performance

- **Duration:** ~15 min
- **Started:** 2026-10-18T17:51:01Z
- **Completed:** 2026-10-18T18:06:02Z
- **Tasks:** 3
- **Files modified:** 10 created, 0 modified (fetch.py grew across the three task commits)

## Accomplishments

- Task 1 (tracer): one http source flows through UA, streamed 10 MB cap, content-type and final-host checks into `staging/<id>/<ts>/{page.html, fetch.json}` behind the `git check-ignore` guard; retries sleep exactly (1, 2).
- Task 2: `_jats.py` parses with the Pattern 4 options (`resolve_entities=False, no_network=True`, no `load_dtd=True` anywhere); efetch accepts only the requested PMCID with `<body>` and an `ali:license_ref`/`xlink:href` licence; challenge pages and marker-less HTML are refused with `unexpected_content`.
- Task 3: glossary search → exact-name pick → per-id fetch stages a canonical bundle (`schema nci-glossary-bundle/1.0`, terms sorted by `term_id`, `definition.text` only); `fetch_source` dispatches http/efetch/api and refuses manual/repo with `ConfigError invalid_value/not_auto_fetchable`; `fetch_all_auto` stages exactly the non-excluded auto entries with per-source outcomes.
- Verification: `tests/test_knowledge_fetch.py` 27 passed (MockTransport only, no network); full `src/ai` suite exit 0 with the 14 pre-existing skips (missing ResNet weights/env).

## Task Commits

Each task was committed atomically:

1. **Task 1: Fetch tracer** - `963203f` (feat)
2. **Task 2: efetch with XXE-safe JATS acceptance** - `8bbbfb1` (feat)
3. **Task 3: Glossary API bundle, dispatch, fetch-all-auto** - `db8856e` (feat)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/fetch.py` - `USER_AGENT`, `MAX_BYTES`, backoff tables, `StagedFetch`, `FetchOutcome`, `Fetcher` (`fetch_http`, `fetch_efetch`, `fetch_glossary`, `fetch_source`, `check_expected_content`, `stage`), `fetch_all_auto`, `ensure_gitignored`
- `src/ai/wsi_ai/knowledge/_jats.py` - `ALI_NS`, `XLINK_NS`, `parse_jats_article`, `jats_pmcids`, `jats_licence_urls` (lxml lazy; shared with the 11-14 normaliser)
- `src/ai/tests/test_knowledge_fetch.py` - 27 MockTransport tests for every fetch path
- `src/ai/tests/fixtures/knowledge/recorded/*` - 7 synthetic fixtures (2 HTML, 3 JATS XML, 2 glossary JSON)

## Decisions Made

- `TOOL_VERSION = "fetch-1.0.0"`; staged names `page.html` / `PMC<digits>.xml` / `terms.json`; staging ts `%Y-%m-%dT%H%M%SZ`, `retrieved_at` full UTC ISO.
- Credential scrub in `stage()` (single choke point): the recorded `final_url` drops `tool`/`email`/`api_key` even though the request carries them.
- `fetch_all_auto` without a fetcher builds one from `KnowledgeSettings.from_env()` (the CLI path in 11-11); unexpected exceptions become `internal_error` rows, never a batch abort.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Gitignore guard used a staged file as its git cwd**
- **Found during:** Task 2 (`test_efetch_params_rate_and_jats_checks`, second of three same-ts fetches)
- **Issue:** `_nearest_existing` returned the already-staged file itself, so `git rev-parse` ran with `cwd=<file>` and raised `NotADirectoryError`, misreported as fail-closed `data_not_gitignored`.
- **Fix:** replaced with `_nearest_existing_dir` (nearest existing *directory* at or above the target).
- **Files modified:** `src/ai/wsi_ai/knowledge/fetch.py`
- **Verification:** the three-fetch spacing test passes; Task 1 guard tests still pass.
- **Committed in:** `8bbbfb1` (part of task commit)

**2. [Rule 1 - Bug] Recorded `final_url` leaked the NCBI credentials**
- **Found during:** Task 3 (`test_ncbi_email_never_persisted`)
- **Issue:** `str(response.url)` echoes the request's `tool`/`email`/`api_key` params, so `fetch.json`'s `final_url` carried the operator's secrets.
- **Fix:** `_scrub_credentials` strips those three params; applied in `stage()` so every method's record is clean.
- **Files modified:** `src/ai/wsi_ai/knowledge/fetch.py`
- **Verification:** `test_ncbi_email_never_persisted` passes (params on the wire, secrets absent from `fetch.json`, file names and logs).
- **Committed in:** `db8856e` (part of task commit)

---

**Total deviations:** 2 auto-fixed (both Rule 1 bugs, both caught by this plan's own tests).
**Impact on plan:** no scope change; both fixes are correctness/privacy requirements of the must_haves.

## Issues Encountered

None beyond the two deviations above, both resolved inline.

## Threat Flags

None - every new surface (redirect following, streamed bodies, external XML, staging writes, credential params) is the planned surface with its register mitigation: T-11-27 (XXE-safe parser + test), T-11-28 (final-host check), T-11-29 (challenge/marker refusal), T-11-30 (10 MB streamed cap + `huge_tree=False`), T-11-31 (gitignore guard, fail closed), T-11-32 (request-only credentials + non-persistence test).

## Known Stubs

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-11 (pins + `sources fetch` CLI on top of `fetch_source`/`fetch_all_auto`), 11-14 (JATS normaliser reuses `_jats`), 11-27 (live fetch).
- KB-02 stays open phase-wide: the shared-ID gate reports 0/1 ready (siblings 11-11/11-27 also declare it), so REQUIREMENTS.md was left untouched.
- Live-network behaviour (real redirects, real rate headers) is untested by design; the live fetch is 11-27 (R).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*
