---
phase: 11-knowledge-base-corpus-kg
plan: 21
subsystem: knowledge-base
tags: [index-identity, vec-id, idx-id, manifest, readers, active-json, api-safe]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-01)
    provides: "Q1=q1-fulltext decision (full_text_sha256 in content_fingerprint, ADR 5 in 11-32)"
  - phase: 11-knowledge-base-corpus-kg (11-07)
    provides: "embedders.EmbedderSpec with pinned digests and document/query templates"
  - phase: 11-knowledge-base-corpus-kg (11-18)
    provides: "CHUNKER_ID/VERSION, ChunkerConfig fingerprint, PAYLOAD_SCHEMA, ChunkPayload validators"
provides:
  - "Two-level index identity (identity.py): RagVectorsIdentity/RagIndexIdentity, content_fingerprint, payload_fingerprint"
  - "API-safe published-index readers (index_files.py): IndexManifest, SourcesSnapshot, ActivePointer, checks 1-2 readers, chunk LRU, listing, vectors"
  - "20 identity/reader tests plus the import guard at 9 API-safe modules"
affects: [11-knowledge-base-corpus-kg (11-22, 11-23, 11-24, 11-26), 12-graphrag-retrieval, 14-assistant-service-integration]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 11532
  tasks: 3
  commits: 4
plan_head_before: fbe1a048220733dfa0aa2ac8210c1036874bd864
plan_head_after: 475de1b56d5d813e34783ed1622f5b3bbd93bede

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "frozen-dataclass hash identity with build() classmethods (FeatureCacheIdentity analog)"
    - "lru_cache keyed by (path, size, mtime_ns) for cheap chunk-offset maps"
    - "lazy numpy import keeps readers API-safe"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/identity.py
    - src/ai/wsi_ai/knowledge/index_files.py
    - src/ai/tests/test_knowledge_identity.py
    - src/ai/tests/test_knowledge_index_files.py
  modified:
    - src/ai/tests/test_knowledge_import_guard.py

key-decisions:
  - "content_fingerprint hashes raw strings as UTF-8 with no NFC normalisation; the utf8 test pins determinism, not NFC==NFD equivalence"
  - "IndexManifest nested structures are dict[str, Any] under a forbid-extra top level, so the builder owns audit/runtime shapes"
  - "IndexManifest and SourcesSnapshot carry defaulted schema_version tags; ActivePointer validates its index_id pattern fail-closed"
  - "load_vectors propagates numpy's ValueError on pickle payloads (T-11-60 check stays in the 11-23 verifier)"

patterns-established:
  - "Golden-literal ids: fixed inputs pin vec_/idx_ literals so any upstream constant change breaks loudly"
  - "Hand-written index dirs (manifest + chunks.jsonl + sources.json + vectors.npy) as the reader test fixture"

requirements-completed: [KB-05]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "Two-level index identity with the Q1 full_text_sha256 drift guard and golden vec_/idx_ literals"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_identity.py (10 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Vector-reuse semantics: KG/metadata/query-template changes reuse vec_ with a new idx_; document-template changes give a new vec_"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_identity.py -k 'kg_change or metadata_change or template_change or runtime_fields or canonical_utf8' (6 passed)"
        status: pass
    human_judgment: false
  - id: D3
    description: "API-safe published-index readers: checks 1-2 manifest/active/chunk/snapshot/listing/vectors with no-hash and no-unpublished guarantees"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_files.py (10 tests)"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_import_guard.py (9 modules, index_files light)"
        status: pass
    human_judgment: false

# Metrics
duration: 9min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 21: Index Identity and API-Safe Readers Summary

**Two-level `vec_`/`idx_` identity with the `full_text_sha256` drift guard, and API-safe published-index readers (manifest, active pointer, chunk LRU, listing, read-only vectors) that never expose an unpublished index**

## Performance

- **Duration:** 9 min
- **Started:** 2026-10-18T20:05:41Z
- **Completed:** 2026-10-18T20:14:18Z
- **Tasks:** 3
- **Files modified:** 5

## Accomplishments

- `identity.py`: `IdentitySource`, `content_fingerprint` (sorted rows incl.
  `full_text_sha256`, Q1 `q1-fulltext`), `payload_fingerprint` over the
  canonical `sources.json` bytes, frozen `RagVectorsIdentity` (D-35 fields +
  `distance`/`normalization`/`vectors_algorithm*`) and `RagIndexIdentity`
  with `to_dict()`, `vectors_id()`/`index_id()` (`vec_`/`idx_` + sha256 of
  `canonical_json_bytes(asdict)`[:16]) and `build(...)` classmethods taking
  the version constants, `ChunkerConfig` and `EmbedderSpec`; runtime values
  stay out of both identities (ADR-19).
- `index_files.py`: `INDEX_ID_PATTERN` re-export, all D-36 file/schema/status
  constants, forbid-extra `IndexManifest` (every D-36 manifest field, no path
  fields), `SourcesSnapshot` (`sources-snapshot/1.0` with `SnapshotEntry`
  rows), `ActivePointer` (`rag-active/1.0`), `read_active_index`
  (pinned wins, absent → None, malformed → `index_corrupt`),
  `read_index_manifest` (checks 1-2 only, no hashing),
  `read_chunk`/`iter_chunk_rows` (LRU maxsize 4 keyed by
  `(dir, size, mtime_ns)`, unknown id → None), `read_sources_snapshot`,
  `list_indexes` (completed only, newest first by `runtime.created_at`) and
  `load_vectors` (lazy numpy, read-only `<f4`, `allow_pickle=False`).
- 20 identity/reader tests (golden `vec_0304203df7f14bbd` /
  `idx_f5ac457d6d281ba3`, Q1 drift, field tuples, reuse semantics, NFC/UTF-8,
  tmp/verifying rejection, name mismatch, active pointer, listing order, LRU
  hit/invalidation, read-only vectors, pickle refusal) plus the import guard
  extended to 9 API-safe modules; full `src/ai` suite green (1792 passed,
  14 pre-existing ResNet-weights skips).
- Threats T-11-58 (pattern/status/name gates + tmp/verifying tests), T-11-59
  (Q1 drift test) and T-11-60 (`allow_pickle=False` + refusal test)
  mitigated as planned.

## Task Commits

Each task was committed atomically:

1. **Task 1: Identity tracer** - `ad683d1` (feat: identity.py + 4 tracer tests)
2. **Task 2: Identity semantics** - `cf8e9b5` (test: 6 reuse/utf8 pins; impl already complete from Task 1, all green)
3. **Task 3: API-safe readers RED** - `69f654c` (test: collection error, module missing)
4. **Task 3: API-safe readers GREEN** - `475de1b` (feat: index_files.py + guard extension; 30 passed)

**Plan metadata:** pending `docs(11-21)` close-out commit

_Note: TDD Task 3 has a test → feat pair with verified RED; Task 2's tests passed first-try on the Task-1 implementation (deviation 1)._

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/identity.py` - two-level hash identity, Q1 fingerprint, builders
- `src/ai/wsi_ai/knowledge/index_files.py` - API-safe readers, manifest/snapshot/pointer models
- `src/ai/tests/test_knowledge_identity.py` - 10 identity tests incl. golden literals
- `src/ai/tests/test_knowledge_index_files.py` - 10 reader tests over hand-written index dirs
- `src/ai/tests/test_knowledge_import_guard.py` - guard extended with `wsi_ai.knowledge.index_files` (8 → 9 modules)

## Decisions Made

- `content_fingerprint` hashes the raw strings as UTF-8 with no NFC
  normalisation: the utf8 test pins NFC-input determinism and the stripped
  difference, not NFC==NFD equivalence (the plan's wording admits only
  determinism; normalising would hide real text changes from the identity).
- `IndexManifest` types nested structures (`identity`, `counts`, `embedder`,
  `chunker`, `audits`, `runtime`, `sources`) as `dict[str, Any]` under a
  forbid-extra top level: the 11-23 builder owns those shapes, and an
  over-strict nested model would break the builder's first green run.
- `IndexManifest`/`SourcesSnapshot` carry defaulted `schema_version` tags so
  manifests with or without the tag parse; `ActivePointer` validates its
  `index_id` against the pattern fail-closed (a tampered pointer is
  `index_corrupt`, never returned).
- `load_vectors` propagates numpy's `ValueError` on a pickle payload instead
  of wrapping it: the dtype/shape/norm policy (check 7) belongs to the 11-23
  verifier, and the refusal test pins the natural error.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Task 2 needed no production delta**
- **Found during:** Task 2 (identity semantics)
- **Issue:** Task 1's action already required the complete `build(...)`
  classmethods, so the Task-2 semantic tests passed first-try on the tracer
  implementation.
- **Fix:** Kept the superset; Task 2 committed as a single test-only commit
  (10 passed, ≥ 9 acceptance met). No behavior change, no extra scope.
- **Files modified:** `src/ai/tests/test_knowledge_identity.py`
- **Verification:** `pytest tests/test_knowledge_identity.py` 10 passed
- **Committed in:** `cf8e9b5` (part of task commit)

**2. [Rule 1 - Bug] Test-operator precedence in the listing test**
- **Found during:** Task 3 GREEN run (`TypeError: unsupported operand`)
- **Issue:** `tmp_path / ".lock-idx_" + "e" * 16` parses as
  `(tmp_path / ".lock-idx_") + "e" * 16` (Path + str).
- **Fix:** Parenthesised the filename expression.
- **Files modified:** `src/ai/tests/test_knowledge_index_files.py`
- **Verification:** full reader/guard/identity files green (30 passed)
- **Committed in:** `475de1b` (part of task commit)

---

**Total deviations:** 2 auto-fixed (1 ordering, 1 test bug)
**Impact on plan:** No scope creep; both keep the plan's must_haves exact.

## Issues Encountered

- Ruff `--fix` moved the `Sequence` import to `collections.abc` and dropped
  the not-yet-used `unicodedata` import in Task 1 (re-added with the Task-2
  utf8 test); `PLW1510` on `test_knowledge_import_guard.py:43`
  (`subprocess.run` without `check=`) is pre-existing on HEAD and left
  untouched as out of scope.
- `grep -c "^import numpy\|^from numpy" index_files.py` prints 0 (numpy only
  inside `load_vectors`); the guard subprocess test confirms `index_files`
  stays light.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-05 identity and readers at I,S: 11-23 builds on
  `identity.{RagVectorsIdentity, RagIndexIdentity, IdentitySource,
  content_fingerprint, payload_fingerprint}` and
  `index_files.{IndexManifest, SourcesSnapshot, read_index_manifest,
  list_indexes}` exactly as its interfaces block names them.
- No stubs; no new threat surface (pure hashing and file readers, no
  network/auth/schema-boundary change).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: all 5 created/modified code and test files plus the SUMMARY on disk.
- FOUND: commits `ad683d1`, `cf8e9b5`, `69f654c`, `475de1b` (ancestors of HEAD).
- Task 1 `<verify>` (identity suite) green; `grep -c full_text_sha256` prints ≥ 1.
- Task 2 acceptance: identity suite 10 passed (≥ 9).
- Task 3 acceptance: top-level numpy import count 0; reader tests pass.
- Plan `<verification>` (identity + index_files suites) green; full `src/ai` suite exit 0 (1792 passed, 14 pre-existing skips).
