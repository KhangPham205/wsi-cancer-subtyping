---
phase: 04-feasibility-spikes-repo-hygiene
plan: 01
subsystem: infra
tags: [gitignore, privacy, spike-framework, api-hygiene, sanitize, benchmark-json]

requires:
  - phase: 03-feature-extraction-mil-inference
    provides: shipped backend/wsi_ai code and CMU-1 artifacts under data/
provides:
  - "data/ git boundary (/data/* block, anchored /lib/ and /lib64/) proven by test_repo_hygiene.py"
  - "Path-free Phase 2 JSON responses (PatchExtractionResponse, HealthResponse) in backend and TS"
  - "Torch-free spikelib: spike-result/1.0 envelope, D-04 sanitize (R-43 switch), atomic write_result, path confinement, resource sampling"
  - "Global guard over every experiments/benchmarks/*.json"
  - "Spike install pins/constraints, spikes README, ADR-26 (Accepted)"
affects: [04-02, 04-03, 04-04, phase-06-privacy, phase-07, phase-08, phase-10, phase-13, phase-15, phase-17]

actuals:
  tokens: 15500
  tasks: 4
  commits: 5

tech-stack:
  added: []
  patterns:
    - "git check-ignore --no-index parametrized read-only repo-hygiene test"
    - "single-file atomic publish (tmp in same dir + os.replace) after envelope check and sanitize"
    - "sanitize errors carry JSON pointer and rule kind, never the matched text"
    - "experiments/tests/conftest.py puts experiments/ and experiments/spikes/ on sys.path from __file__"

key-files:
  created:
    - src/backend/tests/test_repo_hygiene.py
    - experiments/spikes/spikelib.py
    - experiments/spikes/README.md
    - experiments/spikes/requirements-spikes.txt
    - experiments/spikes/constraints-spikes.txt
    - experiments/tests/conftest.py
    - experiments/tests/test_spikelib.py
    - experiments/tests/test_benchmark_json_hygiene.py
  modified:
    - .gitignore
    - src/backend/app/api/routes/patches.py
    - src/backend/app/api/routes/slides.py
    - src/backend/app/schemas/slides.py
    - src/frontend/src/services/api.ts
    - src/backend/tests/test_patch_api.py
    - src/backend/tests/test_api_slides.py
    - src/backend/tests/test_phase2_real_svs.py
    - src/backend/tests/test_analysis_api.py
    - docs/DECISIONS.md
    - docs/TODO.md
    - docs/DEV_GUIDE.md
    - AGENTS.md
    - experiments/README.md

key-decisions:
  - "ADR-26 Accepted: ordered data/ ignore block, anchored /lib/ and /lib64/, benchmark JSON policy enforced by spikelib.sanitize and a global guard test"
  - "R-43 incorporated without changing D-04: sanitize() defaults to forbid_internal_ids=False; write_result() and the global guard use True, so committed JSON carries role labels (cmu1, A_j2k, ...) only"
  - "test_spike_results_have_valid_envelope checks files that carry a schema key; benchmark files of other formats are skipped so later phases are not blocked"

patterns-established:
  - "Hygiene tests run only read-only git commands and never create files"
  - "Spike scripts: main(argv=None) with argparse inside the __main__ guard; SpikePathError -> exit code 2"

requirements-completed: [HYG-01, HYG-03]

coverage:
  - id: D1
    description: "data/ is local-only: git ls-files data/ lists only data/raw/README.txt; 15 data paths ignored, 10 source paths and the README not ignored, root lib/lib64 still ignored, ordering and adjacency edge cases hold"
    requirement: HYG-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_repo_hygiene.py (29 cases)"
        status: pass
      - kind: other
        ref: "git ls-files data/ == data/raw/README.txt"
        status: pass
    human_judgment: false
  - id: D2
    description: "No filesystem path in any Phase 2 JSON response: extract returns exactly six ID/count keys, health has no data_dir, 8 endpoints walked for tmp/data/processed paths; TS contracts agree"
    requirement: HYG-03
    verification:
      - kind: integration
        ref: "src/backend/tests/test_patch_api.py#test_extract_response_has_only_ids_and_counts"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_patch_api.py#test_no_filesystem_paths_in_phase2_json_responses"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_api_slides.py#test_health"
        status: pass
      - kind: other
        ref: "npx tsc --noEmit"
        status: pass
    human_judgment: false
  - id: D3
    description: "Torch-free spikelib (envelope, D-04/R-43 sanitize, atomic write_result, path confinement, resource sampling) with the global benchmark-JSON guard and the extended API import guard (torch, timm, qdrant_client, weasyprint)"
    verification:
      - kind: unit
        ref: "experiments/tests/test_spikelib.py (+ test_benchmark_json_hygiene.py), 56 tests"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_analysis_api.py#test_api_process_does_not_import_torch"
        status: pass
    human_judgment: false
  - id: D4
    description: "Spike install pins/constraints, spikes README (approvals, never-rules, hygiene), ADR-26 in the new Phase 4 section, and doc updates with measured test counts"
    verification: []
    human_judgment: true
    rationale: "Documentation content and wording; only structural properties (headings order, pins, never-rule strings) are checked mechanically"

duration: 15min
completed: 2026-10-05
status: complete
---

# Phase 4 Plan 01: Repository Hygiene and Spike Framework Summary

**Deny-by-default `data/` git boundary proven by a 29-case `git check-ignore --no-index` test, path-free Phase 2 JSON responses, and a torch-free `spikelib` (spike-result/1.0 envelope, D-04/R-43 sanitizer, atomic confined writes) guarding every committed benchmark JSON; ADR-26 Accepted**

## Performance

- **Duration:** about 15 min (Task 1 by the previous executor; continuation segment 04:11Z-04:19Z)
- **Started:** 2026-10-05T04:05Z (Task 1 commit time, approximate)
- **Completed:** 2026-10-05T04:19:23Z
- **Tasks:** 4 (1 tracer, 3 auto/tdd)
- **Files modified:** 22 (8 created, 14 modified; plus this SUMMARY and planning state)

## Accomplishments

- `.gitignore` block `/data/*`, `!/data/raw/`, `/data/raw/*`, `!/data/raw/README.txt` and anchored `/lib/`, `/lib64/`; `git ls-files data/` prints only `data/raw/README.txt`.
- `POST /patches/extract` returns exactly `extraction_id, slide_id, patch_count, total_candidates, accepted_count, rejected_count`; `GET /api/health` returns no `data_dir`; backend schemas and TS interfaces agree.
- `experiments/spikes/spikelib.py`: envelope, sanitizer (host/user names, TCGA barcodes, UUIDs, URLs, path rules, optional internal-ID rule), `resolve_cli_path` confinement, `write_result` atomic publish, `ResourceSampler`, `percentiles`, `cosine_stats`, `resolve_evidence_pointer`.
- Global guard `test_benchmark_json_hygiene.py` (passes with zero files, scans every future file) and D-41 extension of the API import guard.
- Spike install pins (`timm==1.0.30`, `qdrant-client==1.19.1`, `weasyprint==70.0`) with constraints for the installed CUDA stack, a spikes README, ADR-26 and doc updates.

## Task Commits

1. **Task 1 (tracer): data boundary, .gitignore proven by test_repo_hygiene.py** - `c088bfa` (feat)
2. **Task 2: no filesystem path in Phase 2 JSON responses**
   - RED: `1b49c49` (test)
   - GREEN: `3e626bd` (feat)
3. **Task 3: torch-free spikelib, benchmark JSON guard, extended import guard** - `ee765ba` (feat)
4. **Task 4: install pins, spikes README, ADR-26, docs** - `c619d16` (docs)

**Plan metadata:** recorded by the final `docs(04-01)` commit.

## Files Created/Modified

- `.gitignore` - data/ boundary block, anchored lib rules
- `src/backend/tests/test_repo_hygiene.py` - HYG-01 proof (29 cases, read-only git)
- `src/backend/app/api/routes/patches.py`, `routes/slides.py`, `schemas/slides.py`, `src/frontend/src/services/api.ts` - path fields removed
- `src/backend/tests/test_patch_api.py` (`EXTRACT_RESPONSE_KEYS`, key-set and 8-endpoint walker tests), `test_api_slides.py`, `test_phase2_real_svs.py`, `test_analysis_api.py` - updated tests
- `experiments/spikes/spikelib.py`, `README.md`, `requirements-spikes.txt`, `constraints-spikes.txt` - spike framework and install files
- `experiments/tests/conftest.py`, `test_spikelib.py`, `test_benchmark_json_hygiene.py` - framework tests and global guard
- `docs/DECISIONS.md`, `docs/TODO.md`, `docs/DEV_GUIDE.md`, `AGENTS.md`, `experiments/README.md` - ADR-26 and doc updates

## Measured Results

| Suite | Result |
|-------|--------|
| `src/backend` pytest | 119 passed (88 + 29 + 2), none skipped |
| `tests/test_phase2_real_svs.py` | 7 passed before and after Task 2, none newly skipped |
| `src/ai` pytest | 207 passed (untouched) |
| `experiments` pytest | 60 passed (4 existing + 56 new) |
| vitest | 16 passed; `tsc --noEmit` clean; `vite build` success; Playwright 1 passed |

Installed stack (read-only check): torch 2.14.0+cu130, torchvision 0.29.0+cu130, numpy 2.5.3, pydantic 2.13.5. These equal the planned pins, so no pin was changed.

## Decisions Made

- ADR-26 is Accepted (implements R-04).
- R-43 handled as a write-time switch: `sanitize()` default unchanged, `write_result()` and the global guard forbid `slide_/ext_/feat_/inf_/job_` IDs.
- The envelope guard validates files that carry a `schema` key, so benchmark JSON of other formats from later phases is not blocked.

## Deviations from Plan

### Auto-fixed / hardening

**1. [Rule 2 - Missing critical] Sanitizer hardening beyond the written patterns**
- **Found during:** Task 3
- **Issue:** the `/api/` endpoint allowance would also have admitted `/api/../etc/passwd`; UNC shares and non-JSON value types (for example a `Path` object) were not covered.
- **Fix:** `PATH_LIKE` rejects `..` inside `/api/` names and `\\` UNC prefixes; `sanitize` raises `SanitizeError(kind="type")` for non-JSON values; bad dict keys report the parent pointer with kind `<rule>:key` so the error never echoes the key.
- **Files modified:** `experiments/spikes/spikelib.py`, `experiments/tests/test_spikelib.py`
- **Committed in:** ee765ba

**2. [Rule 2 - Missing critical] Public `validate_envelope` and `blocked_reason` key**
- **Found during:** Task 3
- **Issue:** the plan names the envelope checks but no reusable function; the guard test needed one, and D-18 lists `blocked_reason?` as a top-level optional key.
- **Fix:** added `validate_envelope(env)` (used by `make_envelope`, `write_result` and the guard test); `make_envelope` stores `blocked_reason` at top level when given.
- **Committed in:** ee765ba

**3. [Process] Task 3 not split into RED and GREEN commits**
- Task 3 is `tdd="true"`, but implementation and tests were written together and committed once (a new module, no pre-existing behavior to fail against). Task 2 followed RED (`1b49c49`, 3 failing tests confirmed) then GREEN (`3e626bd`). The plan is `type: execute`, so no plan-level TDD gate applies.

**4. [Cleanup] Unused imports in `routes/slides.py`**
- After removing `data_dir` from the health route, the `settings` dependency, `get_settings` and `Settings` imports were unused and were removed (`3e626bd`).

---

**Total deviations:** 4 (2 missing-critical hardening, 1 process note, 1 cleanup). **Impact on plan:** no scope creep; all additions strengthen D-04 and D-18 behavior.

## Issues Encountered

- One test parameter (`"/"`) was self-defeating (the value is a substring of the error pointer); changed to `"/ "`. No product impact.

## Authentication Gates

None.

## Known Stubs

None.

## Threat Flags

None. No new network endpoints, auth paths or trust-boundary schema changes; the plan only removes path fields from two responses.

## User Setup Required

None - no external service configuration required. Installs, Ollama pulls, licence acceptance and TCGA downloads are user approvals for plans 04-03/04-04, documented in `experiments/spikes/README.md`.

## Next Phase Readiness

- 04-02 can extend `EXTRACT_RESPONSE_KEYS` in `test_patch_api.py` (one-line change) with the tolerance fields.
- 04-03 and 04-04 can import `spikelib` (via `experiments/tests/conftest.py` for tests and `Path(__file__)` for scripts) and write only through `write_result`.
- No blockers.

## Self-Check: PASSED

All created files exist on disk and commits `c088bfa`, `1b49c49`, `3e626bd`, `ee765ba`, `c619d16` are present in git history.

---
*Phase: 04-feasibility-spikes-repo-hygiene*
*Completed: 2026-10-05*
