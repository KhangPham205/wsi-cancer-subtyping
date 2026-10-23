---
phase: 17-rag-safety-systems-evaluation
plan: 06
subsystem: evaluation
tags: [retrieval-metrics, span-relevance, gold-loader, ndcg, mrr, recall, nugget-coverage, d-12, d-13, d-18, d-19]

requires:
  - phase: 12-retrieval
    provides: "wsi_ai.evaluation.gold (12-09): load_gold_set, validate_gold_set, GoldItem, nugget evidence spans; RankedChunk / RetrievalTrace shapes"
  - phase: 11-knowledge-base
    provides: "chunk payload offsets source_id, source_version, char_start, char_end (11-18)"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-05 records.py conventions and the dynamic import guard that covers the two new modules"
provides:
  - "wsi_ai.evaluation.relevance: ChunkSpan, EvidenceSpan, span_relevant (D-13 integer rule), nugget_relevant_chunks, chunk_spans_from_payloads, overlap_chars, load_gold_for_eval, GoldSpanStaleError (error_code gold_span_stale)"
  - "wsi_ai.evaluation.retrieval: recall_at_k, mrr_at_k, ndcg_at_k, judged_at_k, nugget_coverage, kg_only_ties, all returning (value | None, reason | None)"
affects: [17-07, 17-15, 17-24, 17-26, 17-27, 17-35, every Phase 17 plan that scores R1/R2/R3 or B0]

actuals:
  tokens: 7000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Wrapper-only gold access: Phase 17 re-uses Phase 12's loader and validator, with no model or schema copy"
    - "Metric functions return (value | None, reason | None); an undefined metric carries a reason, never 0"
    - "Relevance by character offsets, never by chunk id, so it survives re-chunking"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/relevance.py
    - src/ai/wsi_ai/evaluation/retrieval.py
    - src/ai/tests/test_eval_gold_relevance.py
    - src/ai/tests/test_eval_retrieval_metrics.py
  modified: []

key-decisions:
  - "load_gold_for_eval raises GoldSpanStaleError only for validator problems prefixed 'spans:' (including an unreadable normalised doc); any other validator problem keeps Phase 12's GoldError (gold_invalid), so a stale corpus is told apart from a malformed gold set"
  - "judged@k divides by the number of ranked chunks returned (at most k), not by k; an empty ranking gives (None, 'empty_ranking')"
  - "kg_only_ties flags a rank when its score equals the score of the rank directly above or below, so every member of a run of equal scores is flagged; it takes any objects with rank and score and imports nothing from wsi_ai.retrieval"
  - "A nugget_coverage call on an item with no nuggets gives (None, 'no_required_nuggets'); k below 1 raises ValueError"

patterns-established:
  - "Tracer gate in auto-mode form: after the tracer commit the tracer verify is re-run and the expansion task starts only on success"

requirements-completed: []

coverage:
  - id: D1
    description: "span_relevant applies the D-13 rule in integer arithmetic (overlap >= 30 or 2 * overlap >= span length, inclusive, touching never relevant, same source and version)"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_gold_relevance.py#test_span_overlap_rule_min_30_or_half, #test_span_relevance_requires_same_source_and_version"
        status: pass
    human_judgment: false
  - id: D2
    description: "Relevance depends on payload offsets only: renaming chunk ids changes nothing, and two chunkings of the same source both resolve the nuggets"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_gold_relevance.py#test_span_relevance_survives_rechunk"
        status: pass
    human_judgment: false
  - id: D3
    description: "Gold is loaded only through Phase 12's loader and validator; a stale span raises GoldSpanStaleError (gold_span_stale)"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_gold_relevance.py#test_gold_loaded_via_phase12_loader, #test_gold_span_stale_detected, #test_missing_normalized_doc_is_stale, #test_non_span_problem_keeps_phase12_error"
        status: pass
    human_judgment: false
  - id: D4
    description: "Recall@k, MRR@10, nDCG@k, judged@k and nugget coverage match hand-computed values and return (None, reason) when undefined; R2 ties are flagged"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_retrieval_metrics.py (10 tests: recall, mrr, ndcg hand value 0.9639, no_relevant_judged, nugget coverage, judged@k, kg ties, k validation, import weight)"
        status: pass
    human_judgment: false

duration: ~10 min
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 06: Span relevance and retrieval metrics Summary

**Deterministic D-13 span relevance over Phase 12's gold loader (stale spans stop with gold_span_stale) and hand-verified Recall/MRR/nDCG/judged/nugget-coverage metrics with the (value, reason) convention plus R2 tie flags.**

## Performance

- **Duration:** ~10 min
- **Started:** 2026-10-22T11:00Z (approx.)
- **Completed:** 2026-10-22T11:09Z
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD)
- **Files:** 4 created, 0 modified (plus this SUMMARY)

## Accomplishments

- `relevance.py` resolves a gold nugget to its span-relevant chunks from Phase 11 payload offsets, with the D-13 rule in integer arithmetic, and wraps `load_gold_set` plus `validate_gold_set(..., normalized_dir=...)` as the only gold entry (D-12).
- `retrieval.py` computes every D-19 retrieval metric with honest `(None, reason)` results; the nDCG hand value (grades [2,0,1] against ideal [2,1,0]) is 0.9639 and MRR with the first grade 2 at rank 3 is 0.3333.
- Both modules fall under the 17-05 import guard automatically; importing them loads neither torch nor qdrant_client.

## Task Commits

1. **Task 1 (tracer): gold to span relevance to nugget coverage** - `05b4789` (feat)
2. **Task 2 (TDD):** `7676fb7` (test, RED: collection fails, the metric functions did not exist) then `a3173a3` (feat, GREEN)

**Tracer gate:** ran in auto-mode form by the user's choice "Approved, no more stops" (given at 17-05). After `05b4789` the tracer verify (`tests/test_eval_gold_relevance.py`) was re-run: 9 passed. Task 2 then started.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/relevance.py` - span relevance, gold wrapper, GoldSpanStaleError
- `src/ai/wsi_ai/evaluation/retrieval.py` - the six retrieval metric functions
- `src/ai/tests/test_eval_gold_relevance.py` - 9 tests (the 4 planned plus same-source, missing-doc, non-span-problem, payload reader and an end-to-end tracer test)
- `src/ai/tests/test_eval_retrieval_metrics.py` - 10 tests (the 7 planned plus unjudged-as-grade-0, k validation and an import-weight check)

## Decisions Made

See key-decisions. No architectural decisions.

## Deviations from Plan

None - plan executed exactly as written. Additions beyond the plan (extra tests and the `k >= 1` and `no_required_nuggets` guards) are strictness, not changes of scope.

## Issues Encountered

- `test_span_relevance_survives_rechunk` cannot assert identical clipped ranges across two chunkings (different chunk boundaries cover different characters by construction). It asserts what D-13 actually guarantees: renaming all chunk ids leaves the relevant ranges unchanged, and under two different chunkings each nugget resolves to chunks that satisfy the rule when checked by independent character-set arithmetic.
- `requirements.ready-ids` held EVR-01 back (0/1 ready: later Phase 17 plans declare it too), so no requirement was marked complete (`requirements-completed: []`) and `requirements.mark-complete` was not called.
- ruff reports import-order findings on the new modules under the default config (the same kind it reports on 17-05's `records.py`); the project does not enforce ruff, so they were left as they are.

## Known Stubs

None.

## Threat Flags

None. T-17-06-01 (stale spans) is mitigated by `GoldSpanStaleError`, T-17-06-02 (undefined shown as 0) by the (None, reason) convention, T-17-06-03 (second loader) by the wrapper-only module and its grep check.

## Next Phase Readiness

Ready for 17-07. Later plans that pool and score runs import `ChunkSpan`, `nugget_relevant_chunks` and the metric functions; the group-level exclusion count for `no_relevant_judged` is theirs to record.

## Self-Check: PASSED

- Files exist: relevance.py, retrieval.py, test_eval_gold_relevance.py, test_eval_retrieval_metrics.py.
- Commits found in git log: 05b4789, 7676fb7, a3173a3.
- Acceptance re-run: `grep -c "def load_gold_set\|class GoldItem\|class QrelRow"` on relevance.py prints 0; `validate_gold_set(` appears 2 times; the import of both modules loads neither torch nor qdrant_client; the plan verification plus the import guard gave 23 passed.
