---
phase: 11-knowledge-base-corpus-kg
plan: 24
subsystem: knowledge-index
tags: [open-verified-index, checks-1-12, failure-matrix, xr-10, xr-04, opener-signature]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-23)
    provides: SHARED_CHECKS plus staged validator, collecting verify_index, build_synthetic_index
  - phase: 11-knowledge-base-corpus-kg (11-19)
    provides: alias-collision two-node fixtures injected by the matrix kg rows
  - phase: 11-knowledge-base-corpus-kg (11-07)
    provides: OllamaEmbedder/FakeHashEmbedder and EMBEDDER_SPECS for the embedder rows
provides:
  - Public verified opener open_verified_index/OpenedRagIndex that Phase 12 hydrates Qdrant from (D-39)
  - The single corrupt-index/fixture/digest failure matrix INDEX_CORRUPTION_CASES/apply_index_corruption for Phases 11, 12 and 14 (XR-10)
affects: [11-25 (lease/reuse/crash tests), 11-26 (index CLI wiring activate), phase-12 (retrieval wrapper + hydration), phase-14 (assistant error mapping), phase-17 (poisoned builds)]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 11346
  tasks: 3
  commits: 3
  plan_head_before: 634fcfb7ca1a15f763fb2f9f51df215a45469b51
  plan_head_after: 4a7e250dc32db1c805edf24ef8acc70cf6031173

# Tech tracking
tech-stack:
  added: []
  patterns: [first-failure-raises-opener, collect-all-verifier, tmp-copy-corruption-matrix, mock-transport-embedder-rows]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/testing/index_corruptions.py
    - src/ai/tests/test_knowledge_index_open.py
  modified:
    - src/ai/wsi_ai/knowledge/index_store.py

key-decisions:
  - "revoked_sources holds snapshot rows whose live entry is missing or has status revoked (missing rows are unusable too, so they are included and documented)"
  - "Ollama matrix rows pair the manifest's fake spec with a MockTransport so the spec half passes and the live verify() half is isolated (no Ollama on this host)"
  - "schema_unsupported row mutates payload_schema_version, not index_format_version: the Literal in IndexManifest would fail manifest parsing at check 2 instead of reaching check 4"

patterns-established:
  - "Corruption helpers copy the built index and knowledge dir under the caller's tmp root and refuse the production indexes_dir before any write"
  - "Matrix rows assert the same exception class object, .reason and error_code through both open_verified_index and verify_index"

requirements-completed: [KB-05]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "open_verified_index/OpenedRagIndex: verified open with read-only vectors, pinned D-39 signature, explicit > pin > active resolution with no fallback"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_open_synthetic_index"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_open_verified_index_signature_pinned"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_resolution_order_explicit_pin_active"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_no_fallback_to_other_index"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_returns_readonly_vectors_and_row_hashes"
        status: pass
    human_judgment: false
  - id: D2
    description: "Check-by-check failure mapping, collect-all verify_index, staged/public shared-function proof, diagnostic-only details"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_public_reader_rejects_tmp_and_verifying"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_verify_index_collects_all_errors"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_staged_and_public_share_check_functions"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_detail_codes_diagnostic_only"
        status: pass
    human_judgment: false
  - id: D3
    description: "INDEX_CORRUPTION_CASES (23 rows), apply_index_corruption, and the 46-point failure matrix through both public entry points"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_failure_matrix (46 passed)"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_every_corruption_case_exercised"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_open.py#test_corruption_refuses_production_dir"
        status: pass
    human_judgment: false

# Metrics
duration: 28min
completed: 2026-10-19
status: complete
---

# Phase 11 Plan 24: Verified Index Opener and Corruption Failure Matrix Summary

**Public `open_verified_index` returning a frozen verified `OpenedRagIndex`, plus the 23-row XR-10 corruption matrix run identically through the opener and the verifier**

## Performance

- **Duration:** 28 min
- **Started:** 2026-10-19T04:40:38Z
- **Completed:** 2026-10-19T05:08:56Z
- **Tasks:** 3
- **Files modified:** 3

## Accomplishments

- `open_verified_index` with the exact D-39 signature runs checks 1-12 in order (1-2 via the index_files readers, 3-10 plus the spec half of 12 via the same SHARED_CHECKS function objects, 11 live registry, live half of 12 via embedder.verify()) and raises the first failure; resolution is explicit id > pinned id > active.json with never a fallback
- Frozen `OpenedRagIndex` carries chunks in row order, per-line row_sha256, by_chunk_id, read-only vectors (None with load_vectors=False), compiled KG, sources snapshot, live registry, revoked_sources, synthetic/embedder_verified flags, verified=True and open_ms
- `testing/index_corruptions.py` exports INDEX_CORRUPTION_CASES (23 rows covering every check 1-12), CorruptionCase/CorruptionSetup and apply_index_corruption, which mutates only copies under the caller's tmp root and refuses the production indexes_dir
- 57 tests in test_knowledge_index_open.py green; full src/ai suite green (exit 0); test_knowledge_errors.py still passes (exception classes defined once)

## Task Commits

Each task was committed atomically:

1. **Task 1: Opener tracer** - `b348ef4` (feat)
2. **Task 2: Check mapping and shared-function proof** - `06d4c9d` (test; no production change — RED was green because 11-23 already ran both paths through SHARED_CHECKS)
3. **Task 3: Corruption matrix and failure-matrix tests** - `4a7e250` (feat)

**Plan metadata:** pending (docs commit after STATE/ROADMAP updates)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/index_store.py` - OpenedRagIndex, open_verified_index, _raise_for_check, _revoked_sources (modified)
- `src/ai/wsi_ai/knowledge/testing/index_corruptions.py` - CorruptionCase, CorruptionSetup, INDEX_CORRUPTION_CASES, apply_index_corruption (created)
- `src/ai/tests/test_knowledge_index_open.py` - tracer, mapping, matrix and guard tests (created)

## Decisions Made

- revoked_sources includes snapshot rows whose live entry is missing as well as status-revoked rows: both are unusable at hydration time, documented on the type
- Ollama matrix rows pair the manifest's fake spec with an httpx.MockTransport so the spec half of check 12 passes and the live verify() half (digest mismatch / model absent / unreachable) is isolated without an Ollama server
- schema_unsupported row mutates payload_schema_version (a plain str field) rather than index_format_version: the Literal["1.0"] in IndexManifest would fail manifest parsing at check 2 and never reach check 4
- `load_vectors` reader imported as `_load_vectors` in index_store because the D-39 parameter name `load_vectors` shadows it (Rule 1 fix inside Task 1)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `load_vectors` parameter shadowed the imported reader**
- **Found during:** Task 1 (first tracer run)
- **Issue:** `open_verified_index(..., load_vectors: bool = True, ...)` shadowed `from wsi_ai.knowledge.index_files import load_vectors`, so the vectors load raised `TypeError: 'bool' object is not callable`
- **Fix:** Imported the reader as `_load_vectors`; the D-39 parameter name is unchanged
- **Files modified:** src/ai/wsi_ai/knowledge/index_store.py
- **Verification:** tracer tests pass
- **Committed in:** b348ef4 (part of task commit)

**2. [Rule 1 - Bug] Ollama matrix rows hit the spec half before the live half**
- **Found during:** Task 3 (matrix GREEN run: digest/absent/unreachable rows gave embedder_mismatch)
- **Issue:** The mock Ollama embedders carried the bge-m3 spec while the synthetic manifest pins the fake spec, so the spec half of check 12 fired before the live verify() the rows target
- **Fix:** The mock-Ollama helper carries the manifest's fake spec over a MockTransport answering with the spec's model name; each row now fails in its targeted live-half reason
- **Files modified:** src/ai/wsi_ai/knowledge/testing/index_corruptions.py
- **Verification:** 46/46 matrix tests pass with the expected class/reason/code
- **Committed in:** 4a7e250 (part of task commit)

---

**Total deviations:** 2 auto-fixed (2 bugs)
**Impact on plan:** Both fixes necessary for correctness; no scope creep. No architectural changes.

## Issues Encountered

- One full-suite run printed a single FAILED line for `test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding`; the test passes in isolation and two subsequent full-suite runs exited 0 with no failures. Treated as a transient flake in an unrelated Phase 6 area; logged here, not fixed (out of scope).
- Task 2's RED step was already green: 11-23 had built both public paths on SHARED_CHECKS, so Task 2 pins that behavior with tests and makes no production change.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 12 can hydrate Qdrant from `open_verified_index` and run the matrix through its wrapper (12 D-20); Phase 14 can map the same classes/reasons/codes
- Ready for 11-25 (lease/reuse/crash tests) and 11-26 (index CLI wiring activate)
- KB-05 opener at I,S per the plan success criteria (XR-10 and the opener side of XR-04 green)

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-19*

## Self-Check: PASSED
