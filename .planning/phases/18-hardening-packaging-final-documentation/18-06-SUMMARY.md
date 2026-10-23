---
phase: 18-hardening-packaging-final-documentation
plan: 06
subsystem: api
tags: [health, slide-registry, hardening, h-1, h-2, d-12, d-13, hyg-03, fastapi, typescript]

requires:
  - phase: 18-03
    provides: committed-JSON helper and baseline
  - phase: 04-01
    provides: HYG-03 removal of data_dir from /api/health (04 D-15)
provides:
  - "/api/health serves {status, openslide_version, slides_count, app_version, data_dir_ok} and no path"
  - "SlideRegistry tree-signature cache key: nested slide directories appear without a restart"
affects: [18-08 path-leak test, 18-22 B11 real-layout measurement, 18-23 TTL fallback decision, 18-07 version bump]

actuals:
  tokens: 6500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Cache key = sha256 over sorted (relpath, st_mtime_ns) of directories only (os.scandir stack, follow_symlinks=False, no file stats)"
    - "Health carries state flags (data_dir_ok), never paths"

key-files:
  created: []
  modified:
    - src/backend/app/schemas/slides.py
    - src/backend/app/api/routes/slides.py
    - src/frontend/src/services/api.ts
    - src/backend/tests/test_api_slides.py
    - src/backend/app/services/slide_registry.py
    - src/backend/tests/test_registry.py

key-decisions:
  - "app_version comes from importlib.metadata.version('wsi-backend') with the honest 'unknown' on PackageNotFoundError; tests compare with importlib.metadata rather than hard-coding 1.0.0 (18-07 bumps the package version later)"
  - "The tree signature is computed on every discover() call (one directory stat per directory, no file stats); the 5 s TTL fallback of D-13 stays untaken until the real-layout B11 measurement in 18-22 decides it (18-23)"
  - "The signature includes the root as '.' and uses '/'-joined relative paths, so it is independent of the absolute data_dir"

patterns-established:
  - "A directory that vanishes or is unreadable while the signature walks is left out; the cache is re-keyed on the next change"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "GET /api/health returns app_version and data_dir_ok and never a data_dir or other path (HYG-03 re-verified, key set pinned exactly)"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_api_slides.py#test_health"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_api_slides.py#test_health_reports_app_version"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_api_slides.py#test_health_data_dir_ok_false_when_dir_missing"
        status: pass
    human_judgment: false
  - id: D2
    description: "TS HealthResponse gains app_version: string and data_dir_ok: boolean; tsc --noEmit passes"
    requirement: DOC-01
    verification:
      - kind: other
        ref: "cd src/frontend && npx tsc --noEmit"
        status: pass
    human_judgment: false
  - id: D3
    description: "Slide registry cache keyed on a directory-tree signature; a nested new slide is listed without a restart, an unchanged tree reuses the cached list, the signature cost is bounded"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_registry.py#test_new_slide_in_nested_dir_is_discovered_without_restart"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_registry.py#test_unchanged_tree_reuses_cache"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_registry.py#test_tree_signature_cost_is_bounded"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_registry.py#test_symlinked_directory_is_not_entered_by_signature"
        status: pass
    human_judgment: false

duration: 14min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 06: Health and registry hardening Summary

**`/api/health` now reports `app_version` (from `importlib.metadata`) and a boolean `data_dir_ok` and still serves no path, and the slide registry cache is keyed on a sha256 directory-tree signature so slides published into nested cohort directories appear without a restart.**

## Performance

- **Duration:** 14 min
- **Completed:** 2026-10-23T08:58Z
- **Tasks:** 2 (1 tracer, 1 auto)
- **Files modified:** 6

## Accomplishments

- H-1: `HealthResponse` gains `app_version: str` and `data_dir_ok: bool`; `health()` fills them from `importlib.metadata.version("wsi-backend")` ("unknown" on `PackageNotFoundError`) and `registry.data_dir.is_dir()`. HYG-03 was re-verified, not redone: no `data_dir` key was being served (`grep -c "data_dir:" schemas/slides.py` returns 0) and `test_health` keeps its no-`data_dir` assertion, now with the exact key set pinned.
- H-1: the TS `HealthResponse` interface mirrors both fields; `fetchHealth` still has no TSX consumer and `npx tsc --noEmit` exits 0.
- H-2: `SlideRegistry._tree_signature()` hashes the sorted `(relpath, st_mtime_ns)` of the data directory and every subdirectory (explicit `os.scandir` stack, `follow_symlinks=False`, directory stats only). `discover()` uses it as the cache key; the `OSError` branch and the `os.walk(followlinks=False)` loop are unchanged.

## Task Commits

1. **Task 1 (tracer): health app_version and data_dir_ok through schema, route, TS type and tests** - `6f28163` (feat)
2. **Task 2: tree-signature cache key for nested slide discovery** - `4eeb799` (feat)

**Plan metadata:** the SUMMARY commit that follows this file (docs).

Tracer gate: Task 1's `<verify>` chain (health tests plus `npx tsc --noEmit`) was re-run after its commit and passed before Task 2 started (auto-approved by the user's "Approved, no more stops").

## Files Created/Modified

- `src/backend/app/schemas/slides.py` - `HealthResponse.app_version`, `.data_dir_ok`
- `src/backend/app/api/routes/slides.py` - `_app_version()` helper and the two new fields in `health()`
- `src/frontend/src/services/api.ts` - TS `HealthResponse` gains both fields
- `src/backend/tests/test_api_slides.py` - extended `test_health`; `test_health_reports_app_version`; `test_health_data_dir_ok_false_when_dir_missing`
- `src/backend/app/services/slide_registry.py` - `_tree_signature()` and the signature-keyed cache
- `src/backend/tests/test_registry.py` - nested discovery, cache identity, symlink-not-entered and cost-bound tests

## Decisions Made

See `key-decisions` above. Tests assert `app_version == importlib.metadata.version("wsi-backend")`: at execution time that is `0.3.0`; 18-07 sets 1.0.0 and the tests follow without edits.

## Deviations from Plan

### Additions (no rule violation)

**1. [Rule 2 - Missing critical test] Two extra tests beyond the plan's list**
- **Found during:** Tasks 1 and 2
- **Issue:** The plan names `test_health_reports_app_version` and three registry tests. Two threat-register mitigations (T-18-06-01 data_dir_ok semantics; T-18-06-02 symlinks not followed) had no direct test.
- **Fix:** Added `test_health_data_dir_ok_false_when_dir_missing` (the flag flips to false, no path in the body) and `test_symlinked_directory_is_not_entered_by_signature` (a change behind a directory symlink does not re-key the cache).
- **Files modified:** `src/backend/tests/test_api_slides.py`, `src/backend/tests/test_registry.py` (both already in the plan's file list)
- **Verification:** both pass.
- **Committed in:** `6f28163`, `4eeb799`

**Total deviations:** 1 (extra tests inside planned files). **Impact:** none on scope; no file outside the plan's list was touched.

## Issues Encountered

- `ruff check --select F,B` on `src/backend/app/schemas/slides.py` reports a pre-existing F401 (`pydantic.Field` imported but unused). Not caused by this plan, not in the plan's ruff command (which covers only `slide_registry.py` and `routes/slides.py`, both clean). Left untouched (out of scope).
- `_tree_signature()` as written stats each directory once when it is popped from the stack (`os.stat(..., follow_symlinks=False)`) instead of calling `entry.stat()` while iterating the parent. Same number of stats (directories only), and it covers the root uniformly.
- The nested-discovery test sleeps 20 ms between mutations so two changes cannot land in one filesystem timestamp tick; this is a test-side guard, the production key is unchanged.
- The 5 s TTL fallback of D-13 was not applied: per the plan it only applies if the real-layout B11 measurement (18-22) fails, decided in 18-23. The synthetic 300-directory test passes the 50 ms bound with a large margin.

## User Setup Required

None - no external service configuration required.

## Threat Flags

None. No new endpoint, auth path or trust-boundary surface beyond the plan's threat model (health body carries no path; signature walk is directory-only and does not follow symlinks).

## Known Stubs

None.

## Verification Results

- `pytest -q tests/test_api_slides.py -k health` exit 0 and `npx tsc --noEmit` exit 0 (tracer verify).
- `pytest -q tests/test_registry.py tests/test_api_slides.py tests/test_cohort_file_discovery.py` exit 0 (23 tests); the four new registry tests all pass.
- `ruff check --isolated --select F,B --ignore B008` on `slide_registry.py` and `routes/slides.py`: all checks passed.
- Acceptance: `grep -c data_dir_ok api.ts` = 1; `grep -c "data_dir:" schemas/slides.py` = 0; `grep -c "follow_symlinks=False" slide_registry.py` = 3.
- Plan `<verification>`: `pytest -q tests/test_api_slides.py tests/test_registry.py` exit 0.

## Next Phase Readiness

- 18-08 (path-leak test) can assert over the new health body; 18-22/18-23 own the real-layout B11 measurement and the possible TTL fallback; 18-07 bumps the version that `app_version` reports.
- STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched (orchestrator owns them after the wave gate).

## Self-Check: PASSED

- Files: all six modified files exist; commits `6f28163` and `4eeb799` found in git log; each commit listed only this plan's files.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
