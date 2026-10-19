---
phase: 12-graphrag-retrieval
plan: 06
subsystem: retrieval
tags: [kg-expansion, rrf, provenance, dedup, facet-budget]

# Dependency graph
requires:
  - phase: 12-01
    provides: retrieval/kg_runtime (load_kg, neighbours, pathway_roots), knowledge_io seam, config (RetrieverConfig)
  - phase: 12-03
    provides: retrieval/query_formulation (QueryPlan, PlannedQuery, Seed) plus RetrieverConfig thresholds
  - phase: 12-05
    provides: retrieval/index.RagIndex (chunks, row-indexed by_chunk_id, vectors, kg, manifest, templates)
  - phase: 11-knowledge-base-corpus-kg
    provides: knowledge/payload.ChunkPayload, knowledge/ids.compute_chunk_id (source, section, text, dup_index), knowledge/canonical, quotes.resolve_quote shape, registry live/snapshot reads
provides:
  - retrieval/kg_runtime.expand (multi-source outgoing BFS, first-occurrence evidence list)
  - retrieval/fusion.py (per-facet lists, weighted RRF, follow-up short-circuit)
  - retrieval/provenance.py (10 checks, REASON_CODES + non-provenance reasons)
  - retrieval/selection.py (dedup, facet-first budget)
  - test_retrieval_kg_expansion.py, test_retrieval_fusion.py, test_retrieval_provenance.py, test_retrieval_selection.py (62 tests)
affects: [12-07, 12-11, 17-evaluation]

# Actuals (#2632)
actuals:
  tokens: 23058
  tasks: 3
  commits: 3
plan_head_before: ca36b10e4adc0a08a207d02400eb941494fbf140
plan_head_after: 5926ca003a34933b4b3bcedc6844996db0f5d966

# Tech tracking
tech-stack:
  added: []
  patterns: [per-seed BFS with lexicographic min-(depth rank id) attribution, patch-and-revalidate check-2 deferral, strip-instead-of-drop KG-signal provenance, strict pass-1 facet-first selection with single budget-drop records]

key-files:
  created:
    - src/ai/wsi_ai/retrieval/fusion.py
    - src/ai/wsi_ai/retrieval/provenance.py
    - src/ai/wsi_ai/retrieval/selection.py
    - src/ai/tests/test_retrieval_kg_expansion.py
    - src/ai/tests/test_retrieval_fusion.py
    - src/ai/tests/test_retrieval_provenance.py
    - src/ai/tests/test_retrieval_selection.py
  modified:
    - src/ai/wsi_ai/retrieval/kg_runtime.py
    - src/ai/wsi_ai/retrieval/knowledge_io.py

key-decisions:
  - "Check 10 strips invalid KG signals and keeps vector-routed candidates (D-26 'the chunk leaves the KG list'); only a candidate with no valid route left drops with kg_evidence_invalid. Fused scores stay frozen — provenance/dedup never rescore."
  - "Check 2 uses patch-and-revalidate (not error-location sniffing): hash/id validators are whole-model errors with empty locations, so only a recomputed-copy comparison keeps snippet_hash_mismatch and dosage_content reachable in order."
  - "Absent store payload maps to missing_metadata (check 2) and an absent chunks row to payload_drift (check 6); a KG evidence id absent from by_chunk_id drops at floor with kg_evidence_invalid (fail-closed, unreachable on verified indexes)."
  - "Budget refusal precedence is per_source_cap, then budget_items, then budget_tokens; pass 1 is strict (an over-budget best-of-list ends that list's contribution) with one drop record per chunk."
  - "expand attributes nodes by min (depth, seed_rank, seed_id) via per-seed BFS and records traversal hop as depth(source)+1; relation_priority defaults to the Phase 11 RELATIONS table through the seam."

patterns-established:
  - "Seam growth stays in knowledge_io with lazy Phase 11 imports (compute_chunk_id, validate_chunk_payload); fusion/provenance/selection import no wsi_ai.knowledge directly (seam-guard suite green)."
  - "Ranking types (RankedChunk, FusedCandidate, KgSignal, Dropped) live in fusion.py; provenance and selection share them instead of redefining."

requirements-completed: [RET-03]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "KG expansion: multi-source outgoing BFS with min-depth/min-(depth,seed_rank,seed_id) seeds, per-relation max hops with star fallback, (hop,seed_rank,relation_priority,edge_id) order, first-occurrence evidence with hop/seed/path records"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_kg_expansion.py"
        status: pass
    human_judgment: false
  - id: D2
    description: "Weighted RRF fusion: per-facet lists with similarity floor, w_kg KG list with by_chunk_id resolution, fsum over 1-based ranks ordered by (-score,chunk_id), exact D-25 hand vectors and tie order, mode rules, follow-up short-circuit predicate"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_fusion.py"
        status: pass
    human_judgment: false
  - id: D3
    description: "10 provenance checks in D-26 order with first-failure-wins, 11 REASON_CODES plus 6 non-provenance reasons, doc_length from manifest sources (None unbounded), dup_index-threaded chunk-id check, question-linked KG-route exemption, live revocation"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_provenance.py"
        status: pass
    human_judgment: false
  - id: D4
    description: "Dedup (same-source span overlap at shorter fraction, vector cosine) plus facet-first two-pass budget selection with skip-never-truncate, contiguous E-keys with selected_by/facet_id, terminal empty mapping"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_selection.py"
        status: pass
    human_judgment: false

# Metrics
duration: 7min
completed: 2026-10-19
status: complete
---

# Phase 12 Plan 06: GraphRAG ranking core Summary

**KG expansion, weighted-RRF fusion with exact hand-vector oracles, all 11 provenance reason codes, and capped facet-first selection — the RET-03 ranking slice at I,S.**

## Performance

- **Duration:** 7 min
- **Started:** 2026-10-19T09:55:39Z
- **Completed:** 2026-10-19T10:02:21Z
- **Tasks:** 3
- **Files modified:** 9

## Accomplishments

- `kg_runtime.expand` runs the D-24 multi-source outgoing BFS (active edges only) with min-depth/min-(depth,seed_rank,seed_id) attribution, per-relation max hops with `*` fallback, traversal order by (hop, seed_rank, relation_priority, edge_id), and a first-occurrence-wins evidence list carrying hop/seed/path records.
- `fusion.py` builds one vector list per planned query (sub-floor hits dropped at `floor`), joins the `w_kg` KG list unless `vector_only` (`kg_only` alone), resolves KG chunks through `by_chunk_id`, fuses with `fsum` over 1-based ranks ordered by (-score, chunk_id), and exposes the follow-up short-circuit predicate for 12-07's pre-expansion check.
- The D-25 oracles reproduce exactly (c2 0.040534, c3 0.027348, c1 0.016393, c4 0.012903; a/b tie 0.032522 with a first) and fusion is list-order independent.
- `provenance.py` runs the 10 D-26 checks in order with first-failure-wins to `dropped` at `provenance`, exports the 11 `REASON_CODES` plus the 6 non-provenance reasons, threads `dup_index` through `compute_chunk_id`, reads `doc_length` from the manifest sources entry (`None` unbounded), exempts question-linked KG routes from check 7, and revokes from the live registry with no rebuild.
- `selection.py` dedups in fused order (span overlap at the shorter fraction, vector cosine), then facet-first pass 1 plus fused-order pass 2 under max_items/max_tokens_est/per_source_cap with skip-never-truncate, contiguous `E1..Ek` keys with `selected_by`/`facet_id`, and a terminal empty mapping (`no_candidates`/`all_dropped`, never a second pass).
- 62 new tests across the four files; all 226 retrieval tests pass, including the seam/import-guard suites.

## Task Commits

Each task was committed atomically:

1. **Task 1: KG expansion plus weighted RRF with the follow-up short-circuit (D-24, D-25)** - `f9cbb20` (feat)
2. **Task 2: The 10 provenance checks with reason codes (D-26)** - `bf8fc30` (feat)
3. **Task 3: Dedup plus facet-first budget selection (D-27, D-28, D-30 part)** - `5926ca0` (feat)

**Plan metadata:** this SUMMARY + STATE/ROADMAP commit follows.

## Files Created/Modified

- `src/ai/wsi_ai/retrieval/kg_runtime.py` - added `expand`, `KgExpansion`, `TraversedEdge`, `KgEvidence` (loader primitives untouched)
- `src/ai/wsi_ai/retrieval/fusion.py` - `RankedChunk`, `FusedCandidate`, `KgSignal`, `Dropped`, `FusionLists`, list builders, `fuse`, mode/short-circuit helpers
- `src/ai/wsi_ai/retrieval/provenance.py` - `REASON_CODES`, `NON_PROVENANCE_REASONS`, `ProvenanceContext`, `check_provenance`, `apply_provenance`
- `src/ai/wsi_ai/retrieval/selection.py` - `SelectedItem`, `SelectionResult`, `select`
- `src/ai/wsi_ai/retrieval/knowledge_io.py` - seam helpers `compute_chunk_id`, `validate_chunk_payload` (lazy Phase 11 imports)
- `src/ai/tests/test_retrieval_kg_expansion.py` - 13 expansion tests on namespace-built graphs
- `src/ai/tests/test_retrieval_fusion.py` - 12 fusion tests incl. hand oracles
- `src/ai/tests/test_retrieval_provenance.py` - 24 provenance tests (one per reason code plus order/exemption/revocation)
- `src/ai/tests/test_retrieval_selection.py` - 13 selection tests incl. both dedups and all three caps

## Decisions Made

- Check 10 strips invalid KG signals and keeps vector-routed candidates per D-26's "the chunk leaves the KG list"; only routeless candidates drop. Scores stay frozen post-fusion.
- Check 2 defers via patch-and-revalidate so `snippet_hash_mismatch` and `dosage_content` remain reachable in check order.
- Absent store payload → `missing_metadata`; absent chunks row → `payload_drift`; KG id absent from `by_chunk_id` → floor `kg_evidence_invalid`.
- Budget refusal precedence per_source_cap → budget_items → budget_tokens; strict pass 1 with one drop record per chunk.
- `expand` attribution and hop semantics as recorded in key-decisions above.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Check-2 deferral misrouted hash/dosage failures to missing_metadata**
- **Found during:** Task 2 (provenance checks)
- **Issue:** The first implementation deferred by pydantic error location, but the text/chunk-id validators are whole-model checks with empty locations — indistinguishable from structural failures — so `snippet_hash_mismatch` and `dosage_content` fixtures recorded `missing_metadata`.
- **Fix:** Replaced location sniffing with patch-and-revalidate: a copy with recomputed hashes and a cleared dosage flag is validated again, and only a passing copy defers to checks 3/9.
- **Files modified:** src/ai/wsi_ai/retrieval/provenance.py
- **Verification:** `test_snippet_hash_mismatch`, `test_snippet_chunk_id_mismatch`, `test_dosage_content` pass
- **Committed in:** bf8fc30 (Task 2 commit)

**2. [Rule 1 - Bug] Pass-1 budget refusals were re-recorded in pass 2**
- **Found during:** Task 3 (selection)
- **Issue:** A chunk refused in pass 1 was refused again while filling in fused order, producing two `budget_*` drop records for one chunk.
- **Fix:** Track pass-1 budget refusals in a set; pass 2 skips already-recorded chunks.
- **Files modified:** src/ai/wsi_ai/retrieval/selection.py
- **Verification:** `test_max_items_cap`, `test_never_truncates_skips` assert single drop records
- **Committed in:** 5926ca0 (Task 3 commit)

---

**Total deviations:** 2 auto-fixed (both Rule 1 bugs)
**Impact on plan:** Both fixes were required for the acceptance criteria (per-reason tests, single-record drops). No scope change.

## Issues Encountered

- Test-fixture store payloads initially missed the defaulted `schema_version` field, so check 6 (payload drift) fired on clean fixtures; fixed by including it, matching what hydration writes. No production impact.
- Test fixtures that mutate store content must sync the chunks row (otherwise check 6 correctly reports drift); a `sync_row` helper documents this in the provenance tests.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 12-07 (retriever orchestration, EvidencePack, D-29..D-32): `expand` + `build_lists`/`fuse` + `apply_provenance` + `select` compose in that order with the documented handoffs (pre-expansion short-circuit check, payload/row mappings for provenance, payload/vector mappings for selection).
- Threat mitigations T-12-12 (outgoing-only active-edge BFS with hop limits and order tests), T-12-13 (`fsum` plus total tie order and hand oracles), T-12-14 (ordered fail-closed checks with live revocation and per-reason tests) are implemented and tested.
- No blockers. All fixtures are synthetic; no performance claims.

## Self-Check: PASSED

- All created files exist on disk; all three task commits are ancestors of HEAD; the 4-file verification command passes (62 new tests green, 226 retrieval tests green).
