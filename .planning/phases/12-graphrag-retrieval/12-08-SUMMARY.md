---
phase: 12-graphrag-retrieval
plan: 08
subsystem: retrieval
tags: [golden-packs, schema-snapshot, version-pins, suite-coverage, phase13-conformance]

# Dependency graph
requires:
  - phase: 12-05
    provides: retrieval/testing/synthetic.make_index plus ScriptedQueryEmbedder, index.open_rag_index seam
  - phase: 12-07
    provides: retrieval/evidence_pack.EvidencePack, evidence_io reader/writer, GraphRAGRetriever
provides:
  - retrieval/testing/regen_golden.py (golden-pack regeneration entry)
  - fixtures/retrieval/evidence_pack.schema.json, four golden packs, version_pins.json
  - test_retrieval_suite_coverage.py, test_retrieval_golden_packs.py, test_retrieval_version_pins.py
affects: [12-10-gold-authoring, 12-11-real-smoke, 13-grounded-generation]

# Actuals (#2632)
actuals:
  tokens: 18000
  tasks: 2
  commits: 3
plan_head_before: a4126329f48d0011e1368029f6c45d77534e9afe
plan_head_after: 2eab229361a770c18a5b5103b60f9c1f78d6b48

# Tech tracking
tech-stack:
  added: []
  patterns: [golden packs built end to end through the retriever with zeroed timings, AST source-scan coverage meta-tests, D-62 hash-to-version pin discipline]

key-files:
  created:
    - src/ai/wsi_ai/retrieval/testing/regen_golden.py
    - src/ai/tests/fixtures/retrieval/evidence_pack.schema.json
    - src/ai/tests/fixtures/retrieval/packs/summary_luad.json
    - src/ai/tests/fixtures/retrieval/packs/next_steps_luad_low.json
    - src/ai/tests/fixtures/retrieval/packs/follow_up_vi.json
    - src/ai/tests/fixtures/retrieval/packs/insufficient.json
    - src/ai/tests/fixtures/retrieval/version_pins.json
    - src/ai/tests/test_retrieval_golden_packs.py
    - src/ai/tests/test_retrieval_suite_coverage.py
    - src/ai/tests/test_retrieval_version_pins.py
  modified:
    - src/ai/wsi_ai/retrieval/knowledge_io.py

key-decisions:
  - "Golden packs build through the real retriever over make_index plus ScriptedQueryEmbedder with the repo templates and a NumpyVectorStore; timings are zeroed before serialisation so regeneration is byte-identical (content hash excludes timings by construction)."
  - "regen_golden reaches Phase 11 only through the knowledge_io seam (payloads via validate_chunk_payload, ids via compute_chunk_id/compute_doc_id, spec via resolve_embedder_spec); snapshot rows are duck-typed namespaces, which ProvenanceContext documents as supported."
  - "version_pins.json maps retriever_version/default_config_sha256 and qf_version/templates_sha256 with the 13 D-62 discipline: a hash change without its version bump fails, pointing at the bump-plus-ADR rule."
  - "Coverage meta-tests scan the suite structurally (AST test names plus sources): every REASON_CODES entry names a test, the wrapper matrix test iterates the full INDEX_CORRUPTION_CASES symbol, and every drop stage appears in a drop assertion."

patterns-established:
  - "Golden content regenerates only: committed fixtures are exactly canonical_json_bytes(dump_pack(pack)) with no trailing newline; a one-byte hand edit fails both the byte test and the content hash."
  - "Phase 13 conformance runs both ways with clean importorskip/dir skips while Phase 13 is absent (no faked presence)."

requirements-completed: [RET-03, RET-04]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "regen_golden plus four synthetic golden packs (summary, low-confidence next_steps, VI follow-up, insufficient) byte-identical across processes"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_golden_packs.py#test_golden_packs_byte_identical"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_golden_packs.py#test_golden_packs_validate_and_synthetic"
        status: pass
    human_judgment: false
  - id: D2
    description: "EvidencePack schema snapshot equal to model_json_schema, pinned canonical bytes plus write/read round trip"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_golden_packs.py#test_schema_snapshot"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_golden_packs.py#test_evidence_io_canonical_bytes_pinned"
        status: pass
    human_judgment: false
  - id: D3
    description: "Both-way Phase 13 conformance (generation packs against EvidencePack, goldens against EvidencePackIn)"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_golden_packs.py#test_generation_fixture_packs_validate"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_golden_packs.py#test_golden_packs_validate_against_phase13_read_model"
        status: pass
    human_judgment: false
  - id: D4
    description: "Coverage meta-tests: every provenance reason code, every index-failure reason through the wrapper plus templates_incompatible, every drop stage"
    requirement: "RET-04"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_suite_coverage.py (3 tests)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Version pins: default-config sha to retriever_version, templates sha to qf_version, bump discipline"
    requirement: "RET-04"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_version_pins.py (2 tests)"
        status: pass
    human_judgment: false

# Metrics
duration: 23min
completed: 2026-10-19
status: complete
---

# Phase 12 Plan 08: Suite Completion Summary

**Synthetic retrieval suite completed: regenerable golden packs with a schema snapshot and both-way Phase 13 conformance, structural coverage meta-tests over every reason code and drop stage, and D-62 version pins — full src/ai suite green.**

## Performance

- **Duration:** 23 min
- **Started:** 2026-10-19T10:37:50Z
- **Completed:** 2026-10-19T11:01:11Z
- **Tasks:** 2
- **Files modified:** 11 (10 created, 1 modified)

## Accomplishments

- `testing/regen_golden.py`: regenerates the four D-34 packs end to end (make_index + ScriptedQueryEmbedder + GraphRAGRetriever over the repo templates, NumpyVectorStore, zeroed timings) plus the schema snapshot; `python -m wsi_ai.retrieval.testing.regen_golden` rewrites the fixtures.
- Four golden packs: summary LUAD (ok, 2 items, 2 facts), low-confidence next_steps LUAD (ok, calibrated 0.5 low band with differential facet), VI follow-up (ok, linked entity, lang vi), insufficient (no_question_match) — all synthetic-flagged, privacy-scanned, byte-identical across processes.
- `evidence_pack.schema.json` equals `EvidencePack.model_json_schema()` canonical bytes; both Phase 13 conformance directions skip cleanly while Phase 13 is absent.
- Coverage meta-tests prove every provenance reason code names a suite test, the wrapper matrix iterates the full 23-row INDEX_CORRUPTION_CASES symbol through open_rag_index, and every drop stage appears in a drop assertion.
- `version_pins.json` pins retriever_version/a2f5843d… and qf_version/a00fd288… with the bump-plus-ADR failure message; drift sensitivity verified in-memory.
- Full src/ai suite: exit 0, zero failures (new: 10 passed + 2 clean Phase-13-absent skips).

## Task Commits

Each task was committed atomically:

1. **Task 1: regen_golden, golden packs, schema snapshot and both-way conformance (D-33, D-34)** - `2d0634b` (feat)
2. **Task 2: Coverage meta-tests and version pins (D-07, RET-04)** - `091b534` (feat)
3. **Seam fix (Task 2 verification fallout)** - `2eab229` (fix)

**Plan metadata:** this SUMMARY + STATE/ROADMAP commit follows.

## Files Created/Modified

- `src/ai/wsi_ai/retrieval/testing/regen_golden.py` - Golden-pack regeneration (make_index + ScriptedQueryEmbedder, seam-only Phase 11 reach)
- `src/ai/wsi_ai/retrieval/knowledge_io.py` - Seam gains compute_doc_id mirroring compute_chunk_id
- `src/ai/tests/fixtures/retrieval/evidence_pack.schema.json` - EvidencePack schema snapshot
- `src/ai/tests/fixtures/retrieval/packs/*.json` - Four golden packs (regen-only)
- `src/ai/tests/fixtures/retrieval/version_pins.json` - Retriever/config/qf/templates pins
- `src/ai/tests/test_retrieval_golden_packs.py` - Byte identity, hand-edit refusal, conformance, canonical pins (7 tests)
- `src/ai/tests/test_retrieval_suite_coverage.py` - Reason/stage coverage meta-tests (3 tests)
- `src/ai/tests/test_retrieval_version_pins.py` - Pin tests with bump discipline (2 tests)

## Decisions Made

- Golden packs build through the real retriever over make_index plus ScriptedQueryEmbedder with the repo templates and a NumpyVectorStore (deterministic, no Qdrant at regen time; parity with Qdrant is proven by test_parity_with_numpy_store); timings zeroed before serialisation.
- regen_golden reaches Phase 11 only through the knowledge_io seam; snapshot rows are duck-typed namespaces as ProvenanceContext documents; the seam gained compute_doc_id.
- version_pins.json follows the 13 D-62 pattern (value plus defining-source sha, bump-plus-ADR on drift).
- Coverage meta-tests import the live constants (REASON_CODES, INDEX_CORRUPTION_CASES, STAGE_ORDER), so new codes/stages/cases automatically enter the gate.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] regen_golden imported wsi_ai.knowledge directly, breaking the D-01 seam**
- **Found during:** Task 2 (full src/ai suite: test_only_seam_imports_knowledge)
- **Issue:** Payload/ids/registry/embedder/canonical imports bypassed knowledge_io, the sole Phase 11 seam.
- **Fix:** Payloads validate through the seam, ids/spec resolve through it, snapshot rows became duck-typed namespaces; seam gained compute_doc_id.
- **Files modified:** src/ai/wsi_ai/retrieval/testing/regen_golden.py, src/ai/wsi_ai/retrieval/knowledge_io.py
- **Verification:** Seam test green; golden byte test still green (namespaced snapshot yields identical packs); full suite exit 0
- **Committed in:** 2eab229 (fix)

**2. [Rule 1 - Bug] make_index does not hydrate a caller-supplied store**
- **Found during:** Task 1 (first pack build: empty vector lists, KG-only items)
- **Issue:** make_index upserts only the store it creates; the passed NumpyVectorStore stayed empty (count 0).
- **Fix:** regen upserts chunk rows/vectors/payloads into its store explicitly, exactly like production hydration.
- **Files modified:** src/ai/wsi_ai/retrieval/testing/regen_golden.py
- **Verification:** All four packs carry vector-routed items; cross-process byte hashes equal
- **Committed in:** 2d0634b (Task 1 commit)

---

**Total deviations:** 2 auto-fixed (2 Rule 1 bugs).
**Impact on plan:** Both fixes required for correctness (seam rule, real retrieval path). No scope creep — no production behavior changed (seam addition is additive; packs identical before/after).

## Issues Encountered

- `test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` failed once in a full-suite run, then passed in isolation and in two subsequent full runs (exit 0). Treated as a full-suite-load flake, unrelated to this plan; not fixed (out of scope).
- Known pre-existing environment drift stands: 3 experiments spike-constraint failures (torch 2.14.1/torchvision 0.29.1/pydantic, installed 2026-10-10) — not touched.
- The insufficient golden is a follow_up/no_question_match pack, so the evidence.json round-trip test covers the three ok packs (one per intent); duplicate-intent rejection itself is already pinned in test_retrieval_evidence_pack.py.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 12-10 (gold authoring): templates/config pins are frozen, so retrieval_signature_at_freeze is well defined; golden packs give Phase 13 a stable read-model example.
- Ready for 12-11 (real smoke): the byte pins will fail loudly on any template/config change before the freeze.
- RET-03/RET-04 I,S substance is landed (synthetic; R belongs to 12-11), but both
  requirement boxes stay Pending per the shared-ID gate: RET-03 is also declared by unfinished
  12-11/12-12 and RET-04 by unfinished 12-12. No trained model or live Ollama was needed; nothing installed (T-12-SC holds).

## Self-Check: PASSED

- All 10 created files exist on disk; knowledge_io.py modified in place; all three task commits are ancestors of HEAD (ledger a412632 → 2eab229, count 3).
- Plan verification passes: golden + coverage + pins suites green (10 passed, 2 clean Phase-13-absent skips); full src/ai suite exit 0 with zero failures.

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*
