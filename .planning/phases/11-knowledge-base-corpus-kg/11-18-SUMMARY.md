---
phase: 11-knowledge-base-corpus-kg
plan: 18
subsystem: knowledge-base
tags: [chunker, sectioned, token-estimate, overlap, short-sibling-merge, chunk-payload, pydantic]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-04)
    provides: registry EVIDENCE_TYPES, SECTION_TOPICS, SnapshotEntry, is_fixture_source
  - phase: 11-knowledge-base-corpus-kg (11-12)
    provides: NormalizedDoc/Block model with exact full_text offsets
provides:
  - chunk-payload/1.0 schema with self-verifying validators (payload.py)
  - deterministic sectioned chunker 1.0.0 with rules 1-7 (chunking.py)
  - payload builder with locator, citation, embed-text hash, dup_index
  - 28 chunking/payload tests plus the extended API-safe import guard
affects: [12-graphrag-retrieval, 11-knowledge-base-corpus-kg (11-22, 11-23)]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 19883
  tasks: 3
  commits: 5

# Tech tracking
tech-stack:
  added: []
  patterns: [exact-fraction-token-estimates, recomputing-pydantic-validators, golden-literal-schema-projection]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/payload.py
    - src/ai/wsi_ai/knowledge/chunking.py
    - src/ai/tests/test_knowledge_payload.py
    - src/ai/tests/test_knowledge_chunking.py
  modified:
    - src/ai/tests/test_knowledge_import_guard.py

key-decisions:
  - "Term/table standalone chunks never merge and never take overlap: rule 2 stays unconditional over rules 6-7 (D-26 completion)"
  - "Chunk topic is the first block's topic, labels the sorted union, block types in first-appearance order"
  - "Span constructor trims boundary whitespace; chunk text stays an exact full_text slice"
  - "schema_projection shipped in the Task-1 commit; Task 3 pins it with the golden literal (order deviation, no behavior change)"

patterns-established:
  - "Token estimates use Fraction(str(factor)) so boundaries are exact across processes"
  - "Payload validators recompute text_sha256 and chunk_id; error messages name fields, never values"

requirements-completed: [KB-04]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "chunk-payload/1.0 schema with self-verifying validators and schema projection"
    requirement: "KB-04"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_payload.py (13 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "sectioned chunker 1.0.0 (rules 1-7) and the payload builder"
    requirement: "KB-04"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_chunking.py (15 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "API-safe import guard extended with wsi_ai.knowledge.payload"
    requirement: "KB-04"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_import_guard.py"
        status: pass
    human_judgment: false

# Metrics
duration: 16min
completed: 2026-10-18
status: complete
plan_head_before: 618b02ec2d161f3043be020d7e626a852109b8a7
plan_head_after: cf58f5c151494b8805afc9c808660eb5037a9d12
---

# Phase 11 Plan 18: Chunker and Chunk Payload Summary

**`chunk-payload/1.0` schema with recomputing validators and the deterministic sectioned chunker (320/420/120, in-run overlap, short-sibling merge) with stable `chk_` ids**

## Performance

- **Duration:** 16 min
- **Started:** 2026-10-18T19:15:30Z
- **Completed:** 2026-10-18T19:31:33Z
- **Tasks:** 3
- **Files modified:** 5

## Accomplishments

- `payload.py`: `PAYLOAD_SCHEMA`, payload-owned `TOPICS` pinned equal to
  `registry.SECTION_TOPICS`, `EVIDENCE_TYPES` as the registry tuple itself,
  `PayloadLicence`/`Citation`/`ChunkFlags` (`contains_dosage: Literal[False]`)
  and frozen `ChunkPayload` with NFC, sha/id-recompute, span, first-party,
  fixture-synthetic, https-url and non-empty-labels validators, plus the
  pydantic-upgrade-stable `schema_projection`.
- `chunking.py`: `CHUNKER_ID`/`CHUNKER_VERSION`, `ABBREVIATIONS`,
  fingerprinted frozen `ChunkerConfig`, `ChunkSpan`, exact
  `Fraction`-based `estimate_tokens`, `chunk_document` implementing D-26
  rules 1-7, and `build_payloads` with guideline context, locator, rendered
  citation, embed-text hash and ordinal-ordered `dup_index`.
- 28 chunking/payload tests covering every KB-04 probe edge (exact 420/421
  and 119/120 boundaries, exact-max sibling merge, single-block doc, ordinal
  dup ids, cross-process determinism under three hash seeds, golden schema
  snapshot); full `src/ai` suite green (1723 passed, 14 pre-existing skips).
- API-safe import guard extended with `wsi_ai.knowledge.payload` (8 modules).

## Task Commits

Each task was committed atomically:

1. **Task 1: Chunk tracer** - `3259b75` (feat)
2. **Task 2: Packing and splits RED** - `b5a3e64` (test; 7 of 9 failed as required)
3. **Task 2: Packing and splits GREEN** - `97854f2` (feat)
4. **Task 3: Overlap/merge RED** - `8636825` (test; 6 failed as required)
5. **Task 3: Overlap/merge GREEN** - `cf58f5c` (feat)

**Plan metadata:** pending `docs(11-18)` close-out commit

_Note: TDD tasks have test → feat commit pairs; RED states were verified before each GREEN._

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/payload.py` - chunk-payload/1.0 model, validators, schema projection
- `src/ai/wsi_ai/knowledge/chunking.py` - sectioned chunker 1.0.0 and payload builder
- `src/ai/tests/test_knowledge_payload.py` - 13 schema/builder tests incl. golden snapshot
- `src/ai/tests/test_knowledge_chunking.py` - 15 chunker tests incl. boundaries and determinism
- `src/ai/tests/test_knowledge_import_guard.py` - guard extended with payload (7 → 8 modules)

## Decisions Made

- Term/table standalone chunks never merge into siblings and never take
  overlap starts: rule 2's unconditional standalone-ness wins over rules 6-7
  where D-26 leaves the interaction open (D-26 completion, same class as D-12).
- Multi-block chunk metadata: topic is the first block's topic, applicable
  labels the sorted union, block types in first-appearance order; merged
  chunks keep the source topic/labels exactly (no heading-label pollution).
- The span constructor trims boundary whitespace from sentence/word pieces;
  every chunk text stays an exact `full_text[char_start:char_end]` slice.
- `build_payloads` estimates `token_count_est` with a default
  `ChunkerConfig` (its signature carries no config); payload `language`
  comes from the snapshot, the estimate language from the doc.
- Licence mapping: `display_allowed` from the snapshot else the permissions
  truthiness, `display_translation` from permissions, `attribution` from the
  credit line else the licence id.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `schema_projection` shipped in the Task-1 commit**
- **Found during:** Task 1 (tracer)
- **Issue:** The plan orders `schema_projection` under Task 3, but the
  tracer commit already carried the complete `payload.py` including it.
- **Fix:** Kept the implementation; Task 3 pins it with the golden-literal
  test as planned. No behavior change, no extra scope.
- **Files modified:** `src/ai/wsi_ai/knowledge/payload.py`
- **Verification:** `test_json_schema_snapshot` fails on the placeholder
  literal and passes on the generated one.
- **Committed in:** `3259b75` (impl) / `cf58f5c` (pin)

**2. [Rule 1 - Bug] `test_max_never_exceeded` ordering assertion vs rule 6**
- **Found during:** Task 3 (overlap implementation)
- **Issue:** The Task-2 version asserted non-overlapping chunk order, which
  rule-6 overlap legitimately breaks (starts move back within a run).
- **Fix:** Same-file test evolution: same-run starts must not move before
  the previous chunk start with overlap within 80 tokens; cross-run starts
  must stay past the previous run end.
- **Files modified:** `src/ai/tests/test_knowledge_chunking.py`
- **Verification:** Full chunking/payload files green (28 passed).
- **Committed in:** `cf58f5c` (part of task commit)

---

**Total deviations:** 2 (1 ordering, 1 test evolution with the new rule)
**Impact on plan:** No scope creep; both keep the plan's must_haves exact.

## Issues Encountered

- Vi token factor (1.6) was needed for the exact 119/120/420/421 word-count
  boundaries; EN (1.35) admits no exact 420 or 120. Boundary tests compute
  word counts with a search helper instead of hand-computed constants.
- A two-sentence run cannot exhibit the 119-tail merge (merge target equals
  the run total, always past max); the test uses three-sentence runs.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-04 complete at I,S: deterministic chunks with stable `chk_` ids and the
  full payload schema; ready for 11-22/11-23 corpus end-to-end exercise.
- Threats T-11-51 (recompute validators + span-equality tests) and T-11-52
  (`Literal[False]` + layer-3 re-scan audit in 11-22) mitigated as planned.
- No new threat surface: no network, auth, or file-access additions.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- All five created/modified code and test files plus the SUMMARY exist on disk.
- All five task commits are ancestors of HEAD (`cf58f5c`).
