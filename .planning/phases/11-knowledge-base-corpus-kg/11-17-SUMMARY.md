---
phase: 11-knowledge-base-corpus-kg
plan: 17
subsystem: knowledge-base
tags: [check, diff, conditional-get, europe-pmc, retraction, re-review, never-automatic]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-11)
    provides: fetch.{Fetcher, StagedFetch, stage, pin_file, verify_pins}, pin etag/http_last_modified fields
  - phase: 11-knowledge-base-corpus-kg (11-16)
    provides: run.{normalize_source, PARSERS, rules_fingerprint}, sections.decide, dosage/quarantine scans
provides:
  - sources check (upstream change/retraction/overdue report, never writes pins)
  - sources diff (in-memory normalisation comparison deciding re-review)
  - classify_epmc, normalize_raw_bytes, staging-free refetch_efetch/refetch_glossary
affects: [11-29 (runs check --all on the real lock), 12-graphrag-retrieval, 14-assistant-jobs]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 20105
  tasks: 3
  commits: 6
  plan_head_before: a389411c6aafaaffabb65e31e991d60484ee3841
  plan_head_after: 8a8866119ef20076b80cf16ff946709010ec66d8

# Tech tracking
tech-stack:
  added: []
  patterns: [staging-free refetch helpers shared by fetch and check, in-memory entry-copy for licence swaps]

key-files:
  created:
    - src/ai/tests/test_knowledge_check_diff.py
    - src/ai/tests/fixtures/knowledge/recorded/europepmc_clean.json
    - src/ai/tests/fixtures/knowledge/recorded/europepmc_retracted.json
    - src/ai/tests/fixtures/knowledge/recorded/europepmc_erratum.json
  modified:
    - src/ai/wsi_ai/knowledge/fetch.py
    - src/ai/wsi_ai/knowledge/sources.py
    - src/ai/wsi_ai/knowledge/normalizers/run.py

key-decisions:
  - "check exits 0 with ok True whenever every requested source produced a state; unreachable is a reported state, not a CLI failure"
  - "Europe PMC or pinned-raw gaps degrade (sha/licence compare still reports, else sha_changed); verify owns local integrity"
  - "diff normalises a licence-swapped JATS side against an in-memory adjusted entry copy; extra CC licences still fail closed"
  - "diff headings come from the parsed sides (an unruled new heading never reaches the kept doc but is still reported added)"

patterns-established:
  - "Refetch-then-stage: fetch_efetch/fetch_glossary are thin stage() wrappers over staging-free refetch_* used by both fetch and check"
  - "Diff sides normalise via normalize_raw_bytes with per-side licence-aware entry adjustment, compared by pure _diff_docs"

requirements-completed: [KB-02]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "sources check reports unchanged/changed/retracted/correction_notice/overdue/unreachable without touching raw, lock or registry"
    requirement: "KB-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_check_diff.py (19 check tests incl. never-modifies-raw-or-lock)"
        status: pass
    human_judgment: false
  - id: D2
    description: "classify_epmc classifies Europe PMC pubType/commentCorrection case-insensitively"
    requirement: "KB-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_check_diff.py::test_classify_epmc_*"
        status: pass
    human_judgment: false
  - id: D3
    description: "normalize_raw_bytes normalises in-memory bytes with unknown headings collected, never raised, no writes"
    requirement: "KB-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_check_diff.py::test_diff_* (via _normalize_side)"
        status: pass
    human_judgment: false
  - id: D4
    description: "sources diff reports headings, unknown headings, licence change, dosage/block deltas and per-section ratios"
    requirement: "KB-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_check_diff.py::test_diff_* (incl. CLI writes-nothing snapshot)"
        status: pass
    human_judgment: false

# Metrics
duration: 31min
completed: 2026-10-19
status: complete
---

# Phase 11 Plan 17: Maintenance check/diff Summary

**KB-02 maintenance pair: `sources check` (conditional-GET change, Europe PMC retraction, overdue report) and `sources diff` (in-memory normalisation comparison), both strictly read-only over pins.**

## Performance

- **Duration:** 31 min
- **Started:** 2026-10-19T02:56:41Z
- **Completed:** 2026-10-19T03:27:12Z
- **Tasks:** 3
- **Files modified:** 7

## Accomplishments

- `sources check [--source-id X | --all] [--write-staging]` reports per-source
  `unchanged|changed|retracted|correction_notice|overdue|unreachable` with a
  `details` map and the documented note that changed means different raw bytes,
  not necessarily different content.
- http branch uses a conditional GET (`If-None-Match`/`If-Modified-Since` from
  the pin; `304` → unchanged; `200` → sha compare); efetch re-fetches plus a
  JATS licence-set compare plus Europe PMC classification; api re-fetches the
  bundle; manual/repo reports overdue past `refetch.cadence_days`, else
  `re-acquire by hand` — all without network for the last two.
- `sources diff --source-id X [--to staging:<ts> | raw:<version>]` (default:
  latest staging) normalises both sides in memory and reports headings
  added/removed, unknown headings, JATS licence change, dosage-scan delta,
  block delta and per-section `1 - SequenceMatcher` change ratios.
- Full KB-02 CLI now exists: validate, list, fetch, pin, check, diff, verify.

## Task Commits

Each task was committed atomically:

1. **Task 1: Check tracer — http conditional GET** - `90909ff` (feat)
2. **Task 2 RED: efetch/EPMC/api/manual tests + fixtures** - `6448626` (test)
3. **Task 2 GREEN: efetch/EPMC/api/manual branches** - `47d14be` (feat)
4. **Task 3 RED: diff tests** - `0ca6d26` (test)
5. **Task 3 test refinement: source_version on entries** - `c2d2f3f` (test)
6. **Task 3 GREEN: normalize_raw_bytes + diff** - `8a88661` (feat)

**Plan metadata:** pending `docs(11-17)` commit (SUMMARY + STATE + ROADMAP).

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/fetch.py` - `CHECK_STATES`, `CheckResult`, `check_source`,
  `classify_epmc`, `EUROPE_PMC_SEARCH`, `_get` conditional headers/`accept_304`,
  staging-free `refetch_efetch`/`refetch_glossary` (fetch_* reimplemented on top)
- `src/ai/wsi_ai/knowledge/sources.py` - `check` and `diff` sub-commands,
  `_normalize_side` (licence-aware in-memory entry copy), `_diff_docs`
- `src/ai/wsi_ai/knowledge/normalizers/run.py` - `normalize_raw_bytes` (shared
  `_normalize_bytes` core extracted from `normalize_source`, no behavior change)
- `src/ai/tests/test_knowledge_check_diff.py` - 23 tests (all offline via MockTransport)
- `src/ai/tests/fixtures/knowledge/recorded/europepmc_{clean,retracted,erratum}.json`

## Decisions Made

- `check` exits 0 / `ok: True` whenever every requested source produced a state;
  `unreachable` is a reported finding, not a CLI failure (a down host must not
  abort `--all`).
- Europe PMC lookup failure (transport, redirect, shape) and unusable pinned
  raw degrade to the sha/licence compare (`sha_changed`); local integrity stays
  `verify`'s job, and `changed` is the conservative state that triggers re-review.
- A licence-swapped JATS diff side normalises against an in-memory entry copy
  pointed at its own licence URL; an extra CC licence beside the reviewed one
  still raises `licence_mismatch` (fail-closed preserved).
- `diff` headings come from the parsed sides: an unruled new heading never
  reaches the kept doc but is still reported added (and unknown, which would fail).
- `normalize_raw_bytes` refuses a version-less entry with `RegistryError
  field_missing`, mirroring `normalize_source`'s content-field rule.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Diff headings re-parse used the unadjusted entry**
- **Found during:** Task 3 GREEN verification (`test_diff_licence_change_jats`)
- **Issue:** `_normalize_side` normalised the licence-swapped side against the
  adjusted entry copy but re-parsed headings with the original entry, so
  `parse_jats` raised `licence_mismatch` after successful normalisation.
- **Fix:** Re-parse with the adjusted `use_entry`; fail-closed behavior unchanged.
- **Files modified:** `src/ai/wsi_ai/knowledge/sources.py`
- **Verification:** 23/23 diff tests pass; full `src/ai` suite 1854 tests, 0 failures.
- **Committed in:** `8a88661` (part of task commit)

**2. [Rule 1 - Bug] Diff test entries lacked mandatory `source_version`**
- **Found during:** Task 3 GREEN (new `normalize_raw_bytes` guard)
- **Issue:** In-memory test entries omitted `source_version`, which every real
  registry entry carries (V3); the guard correctly refused them.
- **Fix:** Added realistic `source_version` values to the diff test entries.
- **Files modified:** `src/ai/tests/test_knowledge_check_diff.py`
- **Verification:** 23/23 pass.
- **Committed in:** `c2d2f3f` (test refinement commit)

---

**Total deviations:** 2 auto-fixed (2 bugs, both caught by the new tests).
**Impact on plan:** No scope change; both fixes keep the fail-closed and
never-automatic guarantees. No Rule 4 architectural decision arose.

## Issues Encountered

None — MockTransport routing needed one correction during RED (EBI host is
`www.ebi.ac.uk`, not `europepmc`-containing), fixed before the RED commit.

## Authentication Gates

None — all network access is exercised via `httpx.MockTransport` and recorded
synthetic fixtures; no live call was made.

## Known Stubs

None.

## Threat Flags

None — the new outbound Europe PMC query falls inside the plan's analysed
trust boundary (public internet → change report); T-11-49 holds (raw/lock/
registry are only read — proven by `test_check_never_modifies_raw_or_lock` and
`test_diff_writes_nothing`), T-11-50 holds (every efetch check classifies Europe
PMC). No new endpoints, auth paths, or schema changes.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-02 CLI is complete at I,S; `sources check --all` on the real lock runs in
  11-29 (R), which needs live network + pinned corpus.
- Ready for 11-18 (`sources normalize` follow-ups) and any plan consuming
  `normalize_raw_bytes` / `check_source` as a library.

## Self-Check: PASSED

- All 7 changed files exist on disk (verified `[ -f ]`).
- All 6 task commits are ancestors of HEAD (verified `git merge-base --is-ancestor`).
- `grep -c "def check_source"` → 1; `grep "def classify_epmc"` in fetch.py ✓;
  `"diff"` sub-command in sources.py ✓; `def normalize_raw_bytes` in run.py ✓.
- `sources --help` lists validate, list, fetch, pin, check, diff, verify.
- Full `src/ai` suite: 1854 tests, 0 failures, 0 errors, 14 skipped (exit 0).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-19*
