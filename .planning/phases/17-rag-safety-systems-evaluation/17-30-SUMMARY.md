---
phase: 17-rag-safety-systems-evaluation
plan: 30
subsystem: evaluation
tags: [kg-audit, structural, semantic, wilson, reaudit, nugget-reachability, d-43]
requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-29 provenance test world; 17-06 gold and span relevance; 17-07 Wilson intervals"
  - phase: 11-knowledge-base-corpus-kg
    provides: "KG schema, validators, compiler, normalized-document loader and payload model"
provides:
  - "kg_audit.structural_audit: frozen schema, source validation, evidence registry/index membership, two compiles and frozen/compiled equality; exit 3 on any finding"
  - "semantic_sample, edge_precision, reaudit_sample and nugget_reachability"
  - "write_kg_outputs: kg/validity.json and annotation metadata in kg/audit_sample.jsonl, without chunk text"
affects: [17-34, 17-45, 17-47]
actuals:
  tokens: 7347
  tasks: 2
  commits: 4
tech-stack:
  added: []
  patterns:
    - "Read-only source/frozen revalidation through Phase 11, with no index build or repeated validator implementation"
    - "A structured structural failure is attached to EvalError.result so the CLI can persist the finding before exiting"
    - "Deterministic sampling after edge-id sorting; cap deviations persisted with the validity artifact"
key-files:
  created:
    - src/ai/wsi_ai/evaluation/kg_audit.py
  modified:
    - src/ai/tests/test_eval_provenance_kg_audit.py
key-decisions:
  - "structural_audit takes a compiled kg.json and locates exactly one source YAML by kg_id. It validates that source and the source tree, loads frozen chunks and normalized documents, compiles twice with the frozen source_yaml_sha256, and compares both canonical bytes plus the frozen graph. Retired edges have no compiled evidence by Phase 11 design; evidence requirements apply to active edges."
  - "normalized_dir is an optional explicit normalized root for isolated callers; the default is runtime.paths.knowledge_data_dir()/normalized. The Phase 11 loader takes the enclosing data root."
  - "semantic_sample returns a Sequence-like SemanticSample with items and deviations. It never implicitly caps or discards edges. A requested cap may reduce the sample only above 200 edges; caller chooses the edge universe (normally active edges)."
  - "Re-audit n is ceil(frac * n_edges), allocated by relation with largest remainders, then sampled with seed 1337. This avoids inflating the sample by rounding up each relation."
  - "Nugget reachability uses active directed edges, consistent with Phase 12 MultiDiGraph; an edge leaving a two-hop node costs three hops. Parallel languages/paraphrases count once per group_id/nid."
  - "write_kg_outputs strips unlisted evidence fields, retaining only source ids/version, quote, chunk ids and span; unlabelled precision, kappa and reachability remain null rather than appearing measured."
patterns-established:
  - "Callers persist exc.result with write_kg_outputs after a structural refusal; the writer writes the failed artifact then repeats the exit-3 gate."
requirements-completed: [EVR-04]
coverage:
  - id: D1
    description: "Structural KG revalidation and deterministic/frozen compile checks, with planted orphan, missing chunk, self-loop, cycle, schema, evidence-union, non-allowlisted source and nondeterministic compile defects"
    requirement: EVR-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_structural_zero_errors_on_synthetic_kg"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_structural_planted_orphan_error"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_compile_twice_identical_sha"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_audit_refuses_nondeterministic_compile"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_audit_refuses_non_allowlisted_source"
        status: pass
    human_judgment: false
  - id: D2
    description: "All-edge semantic sampling at/below 200, explicit cap deviations above 200, Wilson precision with partial separate, deterministic relation-stratified 20% re-audit"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_audit_covers_all_edges_below_200"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_cap_above_200_recorded_as_deviation"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_edge_precision_wilson"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_kg_reaudit_sample_20pct_by_relation"
        status: pass
    human_judgment: false
  - id: D3
    description: "Two-hop nugget coverage, deduplicated across parallel questions, and text-safe output metadata preserving human statistics"
    requirement: EVR-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_nugget_reachability_2hops"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_write_kg_outputs_sanitizes_sample_and_preserves_semantic_results"
        status: pass
    human_judgment: false
  - id: D4
    description: "Real frozen KG audit, human semantic labels and re-audit kappa"
    verification: []
    human_judgment: true
    rationale: "This plan exercises the synthetic corpus only; real labels and agreement are downstream 17-34/17-45 work, not a measured outcome here."
duration: "about 20 min (start not clocked)"
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 30: KG validity audit Summary

**The frozen KG is revalidated with Phase 11 validators, source documents and two compiler passes; semantic samples preserve every supplied edge through 200, precision delegates its Wilson interval to Phase 5, the 20% re-audit is relation-stratified, and active directed two-hop coverage counts each gold group/nugget once. All checks here are synthetic tests, not KG-quality measurements.**

## Accomplishments

- Added `kg_audit.py` with every planned callable and `SEMANTIC_ALL_EDGES_BELOW = 200`. Structural failures use `kg_structural_errors`, exit 3, with counts and machine codes in `exc.result`; messages contain no source text or paths.
- `structural_audit` checks the frozen compiled schema, the matching source graph/tree through Phase 11, the evidence/chunk source/version mapping, compiler determinism and exact frozen/recompiled canonical equality. Missing input is an error, never a vacuous pass. No Phase 11 file was modified.
- `semantic_sample` exposes annotation items plus explicit deviations. `edge_precision` counts supported/total labels and partial separately with a Wilson CI. `reaudit_sample` is deterministic under input reordering and keeps the global sample at `ceil(frac*n)`.
- `nugget_reachability` counts active directed edges within the hop budget and deduplicates group/nuggets across EN/VI or paraphrases. Missing relevance and missing label nodes stay in the denominator as unreachable.
- `write_kg_outputs` writes validity, limitation, cap deviations and annotation metadata atomically. Evidence quotes and chunk identifiers are retained for local annotation; full chunk text and other unlisted evidence fields are stripped even if a caller bypasses `semantic_sample`.

## Task Commits

1. **Task 1 tracer: structural audit and writer** — `46c7bcf` (feat).
2. **Task 2 RED: semantic sampling, precision, re-audit and reachability** — `7113c0d` (test; 9 intended failures).
3. **Task 2 GREEN: implement semantic audit helpers and safe output metadata** — `7c95112` (feat).

**Plan metadata:** the commit that adds this SUMMARY (docs).

## Tracer Gate and TDD

The tracer's exact verification was re-run after its commit, before any expansion: 47 passed, 0 failed, 0 skipped. The `-k kg` selector matches this test file's name, so it runs all earlier provenance tests too. This follows the prior automated-tracer continuation preference conveyed by the orchestrator.

Task 2 RED ran the nine parameterized behavior cases and produced 9 failures, 0 errors, all for the then-missing functions. RED `7113c0d` precedes GREEN `7c95112`. Two additional planted-defect regression pins (nondeterministic compile and revoked source) were added with GREEN; they are not claimed as RED evidence.

## Verification

- Exact JUnit totals from the tracer re-run: **47 passed, 0 failed, 0 skipped**.
- Exact Task 2 RED totals: **9 failed, 0 errors, 0 skipped**.
- Final plan verification plus necessary guards: **64 passed, 0 failed, 0 skipped**: 58 in `test_eval_provenance_kg_audit.py`, 4 in `test_eval_import_guard.py`, 2 in `test_knowledge_import_boundaries.py`.
- `ruff check` passes on both changed source/test files; `git diff --check` passes; `git diff --name-only -- src/ai/wsi_ai/knowledge/` is empty.
- The existing glossary schema-shadow warning remains unchanged and outside this plan.
- The full src/ai, backend and experiments suites belong to the orchestrator's combined wave gate and were not run here. No live Ollama, GPU lease, real data or held-out lock was accessed.

## Decisions and Deviations from Plan

1. **[Rule 2 — Missing critical] Check the frozen graph against both fresh compiles.** Two identical compiles alone could pass while a frozen `kg.json` was tampered with. The tracer also compares the frozen canonical bytes, and tests plant orphan/self-loop/cycle/schema/evidence defects in the frozen file.
2. **[Rule 2 — Missing critical] Structured failure output.** `EvalError.result` lets the downstream CLI persist the failed audit; `write_kg_outputs` writes findings before raising exit 3. Otherwise a failing structural check would leave no auditable validity artifact.
3. **[Interface clarification] Optional `normalized_dir`, a Sequence-like semantic sample, and typed group/nugget relevance.** These add no dependency or storage format. Exact downstream contracts are below. Runtime paths remain repo-root/environment based rather than CWD based.

Git metadata is read-only in the sandbox. Each source/test commit used the required path-limited escalation and normal hooks; no unrelated file was staged. Shared STATE/ROADMAP/REQUIREMENTS updates are deliberately owned by the orchestrator.

`actuals.tokens` is ceil(realized production/test diff chars / 4), 29,387 characters / 4 = 7,347, excluding this narrative metadata. Four commits include the three task commits and the SUMMARY commit.

## Downstream Contract (17-34)

- `structural_audit(kg_json, registry=..., index_dir=..., knowledge_dir=..., normalized_dir=None)` returns a plain `{checks, errors, errors_total, compile_sha256}` mapping. Its optional normalized root defaults to `runtime.paths.knowledge_data_dir()/normalized`; the Phase 11 loader takes the enclosing data root. Pass the caller's selected frozen index, registry and normalized corpus. On failure, persist `exc.result` with `write_kg_outputs` and retain exit 3.
- Structural validators require exactly one source `.kg.yaml` matching the frozen `kg_id`. Canonical compile bytes are compared with frozen bytes. Retired source edges are validated but their compiled evidence is empty by Phase 11 design, so evidence membership checks use active edges.
- `semantic_sample(edges, cap=None, seed=1337)` returns `SemanticSample`: it supports iteration, indexing and `len`, and exposes `.items` and `.deviations`. Every **supplied** edge is included by default. The CLI should deliberately choose its audit universe (normally active compiled edges); the function does not silently discard retired/proposed rows. A cap may reduce the sample only when the input has more than 200 edges. `write_kg_outputs(..., sample=sample)` preserves cap deviations in validity.json; also record them in the run manifest if required by the CLI.
- Annotation items have `{item_id, edge_id, subject, relation, object, evidence:[{source_id, source_version?, quote, chunk_ids?, span?}]}`. Write `human/sample_kg_edge_round1.jsonl` through the existing evaluator sample writer; the audit JSONL itself contains local edge annotation fields, not the full chunk text. `reaudit_sample` returns the selected original edge objects, so pass them through `semantic_sample` to create round-2 annotation items.
- `edge_precision` accepts a sequence of `supported|partial|unsupported` strings or mappings with `label`. It returns `{precision:{value,ci95,ci_method,n,reason}, supported,partial,unsupported,reaudit_kappa:null}`. Round selection and joining first/re-audit labels belong to the CLI; compute re-audit agreement with Phase 17 agreement functions and fill `reaudit_kappa` before writing. Never count both rounds as independent edge judgments.
- `nugget_reachability(gold_items, kg, relevant_by_nugget, hops=2)` accepts a compiled KG model, mapping, or file. Build span relevance using the existing `relevance.nugget_relevant_chunks` and group it as `{group_id:{nid:chunk_ids}}`, or use `{(group_id,nid):chunk_ids}`. Directed traversal matches Phase 12. Parallel EN/VI/paraphrase rows count once per group/nugget; inconsistent repeated labels/relevance are refused. Return shape: `{value,reachable,n,hops,reason}`.
- `write_kg_outputs(run_dir, structural, sample=(), semantic=None, reachability=None)` returns the validity.json path. Human precision/kappa and unmeasured coverage stay null until supplied; `limitations` always contains `curator audits their own edges`.

## Known Stubs

None. Null semantic/reaudit/coverage values are explicitly unmeasured defaults until human labels and gold relevance are supplied, not a quality result or a missing implementation.

## Threat Flags

No surface beyond the plan: local read-only source/index/document inputs, deterministic metadata output, no network, no subprocess and no index build. T-17-30-01/02 are covered by full supplied-edge sampling and structural/compile failure tests; the accepted self-audit limitation T-17-30-03 is persisted in validity.json.

## Next Phase Readiness

17-34 can wire `kg-sample` and `score-kg` to these helpers. Real frozen-corpus execution, human labels and re-audit kappa remain downstream; this plan establishes IMPLEMENTED plus SYNTHETIC-TESTED mechanics only. STATE.md, ROADMAP.md and REQUIREMENTS.md were not modified or committed by this executor.

## Self-Check: PASSED

- New module and test additions exist; all seven planned exports and the threshold constant are present.
- Task commits `46c7bcf`, `7113c0d` and `7c95112` exist in the current branch in tracer/RED/GREEN order.
- Final focused verification: 64 passed with zero failures/errors/skips; ruff and whitespace checks pass.
- Only the owned module, appended tests and this SUMMARY are included in plan commits; pre-existing tracking edits and `.vscode/` are preserved.
