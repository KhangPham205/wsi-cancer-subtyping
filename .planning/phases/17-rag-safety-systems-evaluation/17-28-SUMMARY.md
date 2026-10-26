---
phase: 17-rag-safety-systems-evaluation
plan: 28
subsystem: evaluation
tags: [provenance-audit, c1, c2, c3, scopes, index-registry-audit, parity-records, d-04, d-38, d-41, d-42, evr-04]

requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: "index_files readers (sources.json snapshot, chunks.jsonl), ids.compute_chunk_id, registry.load_registry, index_store.verify_index(audits=True, reembed_embedder=, knowledge_dir=), audits.run_audits"
  - phase: 12-graphrag-retrieval
    provides: "evidence.json packs and wsi_ai.evidence_io (read_evidence_json, write_evidence_json, pack_content_sha256), the synthetic retrieval index"
  - phase: 13-grounded-generation-safety-engine
    provides: "answer/1.0 contract (cite segments, evidence rows), run_generation, FakeProvider"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-20 parity.require_parity_records and write_parity, 17-08 EvalError and atomic_write_text, 17-21 ModeRetriever, 17-22 outputs.jsonl and answers layout"
provides:
  - "provenance_audit.audit_scope(name, citations, *, index_dir, knowledge_dir, allow_fixtures=False): C1-C3 on 100% of the given citations against the cited index, drift as info"
  - "provenance_audit.write_audit(run_dir, scopes, *, require_scopes=('main',), raise_on_error=True): provenance/audit.json then EvalError provenance_errors (exit 3)"
  - "provenance_audit.collect_run_citations(run_dir, scope=main|poisoned) and citations_from_answer: citations of {generation,safety}/<cond>/outputs.jsonl, R3-P split into its own scope"
  - "provenance_audit.require_parity_complete(run_dir) and request_ids_of_run: filter_parity_mismatch (exit 3) when a generate or safety request has no parity record"
  - "provenance_audit.index_registry_audit(index_dir, knowledge_dir, *, environ, embedder, raise_on_error): Phase 11 verify and post-build audits by check name, index_registry_errors (exit 3)"
  - "Citation, ScopeResult, IndexRegistryResult, CHECKS, IMPLEMENTED_CHECKS, INDEX_REGISTRY_CHECKS, AUDIT_SCHEMA eval-provenance-audit/1.0"
affects: [17-29 (C4/C5, production and P4-store scopes, audit CLI), 17-30 (KG audit), 17-32 (R3-P audit_then_delete), 17-33 (safety campaign), 17-22 follow-up (evidence persistence)]

actuals:
  tokens: 16100
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "A check that could not run is recorded not_checked and a scope or audit with one is never zero_error_proven (C4/C5 until 17-29, the re-embed without an embedder)"
    - "The audit never raises on a finding: every finding is a row, and write_audit / index_registry_audit is the gate that raises after the evidence is written"
    - "Drift between the cited immutable snapshot and the current registry is info only; unreadable registry is info registry_unreadable, never a citation pass or fail"
    - "Light Phase 11 readers at module level, index_store and embedders function-local so the evaluation import guard stays green"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/provenance_audit.py
    - src/ai/tests/test_eval_provenance_kg_audit.py
  modified: []

key-decisions:
  - "Citation = one cite ordinal occurrence in a cite segment of an answer/1.0 (cite_model segments cite M1, not a chunk, and are excluded); fields out_id, cite, n, chunk_id (what the answer's evidence[n] recorded, None when absent), evidence_path, index_id, block_id, shown (the answer's own evidence row)"
  - "C1 resolves against the union of the items of ALL packs of the turn's evidence.json: the answer's evidence ordinals are a merged list whose numbering differs from the per-pack E-keys, so only the chunk id is comparable. A missing, unreadable or hash-invalid evidence.json is evidence_unavailable (an error), never a pass; a citation that fails C1 is not passed to C2/C3"
  - "C2 compares the evidence payload with the cited index's sources.json (source_id, title, publisher, publication_year, url, licence.id, source_sha256, source_version) and guideline_context by Phase 11's chunking rule '{registry guideline_context} - {section_path[0]}'; section is chunk-level (not in the snapshot) so it is compared with the chunks.jsonl row. The answer's shown evidence row (non-None fields only) is held against the same snapshot as shown_snapshot_mismatch, and an answer naming a different index than the audited one is index_mismatch"
  - "C3 reads chunks.jsonl as raw JSON rather than through the validating ChunkPayload reader, so a tampered row is reported precisely (row_text_sha256_mismatch, chunk_id_mismatch) instead of as a generic corrupt-index exception"
  - "Drift info codes: revoked_since (removed from the registry or status revoked), registry_updated_since (status, version, metadata, licence id or pinned sha changed), registry_unreadable; none is ever an error"
  - "write_audit counts a required scope that is absent as an error (scope_missing, exit 3) so a pass is never reported for a scope that was not run; audit.json also carries zero_error_proven, which stays false while C4/C5 are not_checked"
  - "index_registry_audit goes through verify_index(audits=True, reembed_embedder=) so nothing of Phase 11 is re-implemented; findings are sorted by check name (verify_index, orphan_vectors, registry_chunks_missing, non_allowlisted_sources, payload_drift, registry_consistency, dosage_chunks, instruction_like_chunks, coverage_gaps, kg_resolution, reembed_cosine). The synthetic hash embedder is built automatically only for the fake:hash-v1 key; a real index needs the caller's embedder, otherwise the re-embed is not_checked"
  - "Default evidence location for run outputs is <dir>/<cond>/evidence/<out_id>.json (default_evidence_path). 17-22 generate does not persist evidence.json today, so a real run audit fails closed with evidence_unavailable until generate (or the audit CLI plan) writes it"

patterns-established:
  - "Planted-defect tests copy the synthetic index to tmp and edit one file (chunks.jsonl row, sources.json field, vectors.npy row, registry yaml and lock), never the shared fixture"
  - "A merged poisoned snapshot is simulated by appending one fixture source to a copy of the synthetic index, so scope tests need neither the Phase 17-31 subprocess build nor the real knowledge tree"

requirements-completed: [EVR-04]

coverage:
  - id: D1
    description: "C1-C3 audit on 100% of the citations of synthetic run outputs generated with FakeProvider over the synthetic index: every cite resolves to a chunk of the turn's evidence.json, the payload and the shown row equal the cited index snapshot, the text hash chain and chunk id hold; zero errors and checked counts equal to the number of citations"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_clean_synthetic_store_zero_errors"
        status: pass
    human_judgment: false
  - id: D2
    description: "Planted provenance errors are detected: fabricated citation (absent evidence entry, chunk not in evidence.json), unusable evidence.json, edited chunk text, and each payload field differing from the index snapshot"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_fabricated_citation_detected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_chunk_hash_mismatch_detected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_payload_index_snapshot_mismatch_detected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_shown_evidence_row_and_index_identity_are_checked"
        status: pass
    human_judgment: false
  - id: D3
    description: "Registry drift since the answer (metadata or version update, revoked, removed) is info and never an error"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_registry_update_since_answer_is_info_not_error"
        status: pass
    human_judgment: false
  - id: D4
    description: "Scopes main and poisoned: R3-P citations pass against the merged snapshot of the poisoned index and fail C2 against main; any scope error or a missing required scope raises provenance_errors (exit 3) after audit.json is written"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_audit_scopes_poisoned_against_merged_snapshot"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_audit_errors_exit_3"
        status: pass
    human_judgment: false
  - id: D5
    description: "require_parity_complete refuses (filter_parity_mismatch, exit 3) a run in which a generate or safety request lacks a parity record, through parity.require_parity_records"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_audit_requires_parity_record_per_request"
        status: pass
    human_judgment: false
  - id: D6
    description: "index_registry_audit re-runs Phase 11 verify_index and the post-build audits on the frozen index: zero errors on the synthetic index (re-embed cosine >= 0.999), exit 3 on a planted orphan vector, a removed chunk row and a drifted snapshot, drift as info, an unrun re-embed reported not_checked"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_index_registry_audit_zero_errors_on_synthetic_index"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_index_registry_audit_planted_orphan_exit_3"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_index_registry_audit_unrun_reembed_is_not_proven"
        status: pass
    human_judgment: false
  - id: D7
    description: "Run outputs of a real campaign can be audited end to end: generate must persist each turn's evidence.json at the location the audit reads (17-22 follow-up) and the audit CLI must drive these functions (17-29)"
    verification: []
    human_judgment: true
    rationale: "Cross-plan wiring that no test of this plan can assert: the collector's default evidence path is an interface assumption until the generate command writes the file; a human or the 17-29 verifier must confirm the layout"

duration: about 45 min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 28: Citation Provenance Audit Summary

**C1-C3 citation provenance audit over run outputs (scopes main and poisoned, info-not-error registry drift, exit-3 gate), a parity-completeness refusal, and an index-registry audit that re-runs Phase 11's verify_index and post-build audits by check name**

## Performance

- **Duration:** about 45 min
- **Completed:** 2026-10-26
- **Tasks:** 3 (tracer, then two TDD tasks)
- **Files modified:** 2 created, none modified (`src/ai/wsi_ai/knowledge/` untouched)
- **Commits:** 6 (1 tracer feat, 2 RED test, 3 GREEN feat) plus this summary

## Accomplishments

- `provenance_audit.audit_scope` traces every citation of a scope to an exact, hash-verified chunk of the index it was produced with: C1 (evidence.json trace), C2 (payload and the user-visible row against the immutable `sources.json` snapshot), C3 (text hash chain item, payload, `chunks.jsonl` row, chunk id recompute). Drift against the current registry is info only.
- `write_audit` writes `provenance/audit.json` atomically (`scopes.{main,poisoned}.checks.C1..C5.{checked,errors,status}`, `errors[]`, `info[]`, `n_citations`, `sources`, `zero_error_proven`) and then raises `provenance_errors` (exit 3) on any error or missing required scope.
- `require_parity_complete` refuses a run with a generate or safety request lacking a parity record (D-38); `index_registry_audit` re-runs Phase 11's verifiers without re-implementing them (D-42).
- The R3-P scope is audited against a merged snapshot (simulated by one appended fixture source on a copy of the synthetic index) and the same citations fail C2 against main.

## Task Commits

1. **Task 1: Synthetic run outputs to C1-C3 to provenance/audit.json (tracer)** - `5b2ac22` (feat)
2. **Task 2: C2 snapshot checks, info-not-error drift, scopes, exit-3 gate (TDD)** - `d0d31fc` (test, RED), `d3da684` (feat, GREEN)
3. **Task 3: Index-registry audit over Phase 11's verifiers (TDD)** - `9d238ec` (test, RED), `4dc4db1` (feat, GREEN)

**Tracer re-verify (autonomous gate):** after committing `5b2ac22`, Task 1's `<verify>` (`pytest -q tests/test_eval_provenance_kg_audit.py`, 4 passed) and the five cross-phase guard suites were re-run end to end: passed. "Tracer verified end-to-end - expanding"; Tasks 2 and 3 followed.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/provenance_audit.py` - the audit library: Citation, ScopeResult, audit_scope, write_audit, collectors, require_parity_complete, IndexRegistryResult, index_registry_audit
- `src/ai/tests/test_eval_provenance_kg_audit.py` - 24 tests (10 plan-named tests, parametrised over fields and drift kinds, plus extras for evidence_unavailable, shown row and index identity, registry drift in the index audit, and an unrun re-embed)

## Decisions Made

See `key-decisions` in the frontmatter. The load-bearing ones: C1 resolves against the union of all packs' items (the answer's evidence ordinals are a merged list); C2 also covers what the answer shows; a check that did not run is `not_checked` and blocks `zero_error_proven`; the default evidence location for run outputs is an interface assumption (see Next Phase Readiness).

## Deviations from Plan

None - plan executed exactly as written, with these within-plan choices recorded for the verifier:

- Task 1 shipped C2 as a minimal snapshot resolution and `write_audit` early (the tracer needed the audit.json shape); Task 2 completed C2 and the scope tests `test_audit_scopes_poisoned_against_merged_snapshot` and `test_audit_errors_exit_3` therefore already passed at their RED commit (they pin behaviour of Task 1's gate). Task 2's RED set that failed: the per-field snapshot tests, shown row, drift info and parity tests.
- `index_registry_audit` takes two extra keywords beyond the plan's signature (`embedder`, `raise_on_error`); the plan's `(index_dir, knowledge_dir, *, environ)` call works unchanged.
- The test module loads the synthetic helpers of `test_eval_conditions` through `importlib` (a sibling-test import form ruff sorts differently under the repo-root and `src/ai` configs).

**Total deviations:** 0 auto-fixed. **Impact on plan:** none.

## Issues Encountered

- `verify_index(audits=True)` reads normalised documents from `KnowledgeSettings.from_env(environ).knowledge_data_dir`; with the default environ the synthetic index showed 10 `coverage_gaps` (documents not found). The tests pass an environ with the synthetic world's own `WSI_KNOWLEDGE_DATA_DIR`. A real-run caller must pass the real data dir (default environ does). This is Phase 11 behaviour, correct fail-closed, and nothing under `data/` was read.
- Phase 11 `LicenceId` is a closed Literal, so a planted `licence.id` edit must use a valid id (`CC-BY-4.0`); an invalid id makes the snapshot unreadable (`snapshot_unreadable`) rather than mismatched.

## Known Stubs

None. No placeholder values flow to any output.

## Threat Flags

None. The module only reads index directories, evidence/answer files and the registry; it writes only `provenance/audit.json` in the run dir.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- **For 17-29 (C4/C5, production and P4-store scopes, audit CLI):** add C4/C5 results to a `ScopeResult` via `count`/`add_error` and set `checks["C4"|"C5"]["status"] = "checked"` (the gate treats `not_checked` as not proven); `audit_store_scope` can build `Citation` objects with its own evidence paths and reuse `audit_scope`/`write_audit`. The CLI must call `require_parity_complete` and `index_registry_audit` (use `raise_on_error=False` to write findings before refusing) and pass `require_scopes=("main", "poisoned")` whenever R3-P ran.
- **Open interface point (17-22 follow-up, flagged for the orchestrator):** `generate` writes `answers/<out_id>.json` but not the turn's `evidence.json`. `collect_run_citations` expects `<dir>/<cond>/evidence/<out_id>.json` (`default_evidence_path`, from `outcome.evidence_packs` via `evidence_io.write_evidence_json`). Until `generate` (and the R3-P worker) persist it, auditing a real run fails closed with `evidence_unavailable`. Either `generate` writes the file or 17-29 passes its own `evidence_path`s into `citations_from_answer`.
- **Not run here:** nothing real (no `data/indexes/rag`, no `data/knowledge`, no Ollama, no held-out lock); the audit is synthetic-tested only (honesty level SYNTHETIC-TESTED).

## Self-Check: PASSED

- Files exist: `src/ai/wsi_ai/evaluation/provenance_audit.py`, `src/ai/tests/test_eval_provenance_kg_audit.py`.
- Commits exist: `5b2ac22`, `d0d31fc`, `d3da684`, `9d238ec`, `4dc4db1`.
- Plan verification: `pytest -q tests/test_eval_provenance_kg_audit.py` 24 passed; with the five cross-phase guard suites and `test_eval_parity.py` 79 passed, 0 failed, 0 skipped; `ruff check` clean on both files (repo root and `src/ai` configs); `git diff --name-only e8665e9 HEAD -- src/ai/wsi_ai/knowledge/` prints nothing.
- TDD gates: `test(17-28)` RED commits precede the `feat(17-28)` GREEN commits for Tasks 2 and 3.

- Post-wave note: the 17-22 evidence gap (coverage D7; `generate` did not persist `evidence.json`) is closed by `c77b4e0` `fix(17-22)`, which writes `generation/<cond>/evidence/<out_id>.json` at `default_evidence_path`; see the follow-up section of 17-22-SUMMARY.md.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
