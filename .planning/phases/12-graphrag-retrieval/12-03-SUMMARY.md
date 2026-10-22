---
phase: 12-graphrag-retrieval
plan: 03
subsystem: retrieval
tags: [query-formulation, qf-1-0-0, templates, forbidden-terms, request-contract, cli-formulate]

# Dependency graph
requires:
  - phase: 12-graphrag-retrieval-plan-01
    provides: [retrieval errors trio, RetrieverConfig, knowledge_io seam, synthetic KG fixture, canonical hashing]
  - phase: 12-graphrag-retrieval-plan-02
    provides: [normalize_question, AliasIndex, link_entities, LinkedEntity]
  - phase: 11-knowledge-base-corpus-kg
    provides: [payload TOPICS, KG RELATIONS, knowledge CLI search stub]
provides:
  - qf-1.0.0 deterministic formulation (request contract, templates YAML plus validator, pure formulate with plan_sha256)
  - EN/VI forbidden-term detector plus the confidence band rule with runtime re-check
  - vector-free CLI subset (formulate, link, check-templates)
affects: [12-06-fusion, 12-07-retriever, 12-08-pins, 12-09-gold-tooling, 13-grounded-generation]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 21959
  tasks: 3
  commits: 4

# Tech tracking
tech-stack:
  added: []
  patterns: [pydantic forbid-frozen request contract, strict template validator with caller-supplied vocabularies, pure formulate with hashed plan, scope-limited forbidden re-check, argv-in-process CLI with D-35 exits]

key-files:
  created:
    - knowledge/queries/templates.yaml
    - src/ai/wsi_ai/retrieval/request.py
    - src/ai/wsi_ai/retrieval/templates.py
    - src/ai/wsi_ai/retrieval/query_formulation.py
    - src/ai/wsi_ai/retrieval/forbidden_terms.py
    - src/ai/wsi_ai/retrieval/cli.py
    - src/ai/tests/test_retrieval_templates.py
    - src/ai/tests/test_retrieval_query_formulation.py
    - src/ai/tests/test_retrieval_forbidden_terms.py
  modified:
    - src/ai/wsi_ai/retrieval/knowledge_io.py
    - src/ai/tests/test_knowledge_index_cli.py

key-decisions:
  - "templates.py takes allowed topics/relations as caller arguments so it never imports wsi_ai.knowledge (D-02 budget plus the seam rule); the seam gains a payload_topics helper"
  - "formulate accepts the networkx KnowledgeGraph wrapper and reads edge priority plus node models from it; no new loader"
  - "The Task 2 forbidden re-check edits query_formulation.py (sequencing deviation, same precedent as 12-05)"
  - "check-templates failures exit 3 (templates_incompatible); formulate QueryFormulationError exits 5, task_unsupported exits 3, contract violations exit 2"

patterns-established:
  - "Single-pass placeholder substitution with empty-expansion dangling-separator trim"
  - "Scope-limited forbidden re-check: confidence-origin facets, Subtype label display strings, band strings — template facets never checked"

requirements-completed: [RET-01]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "RetrievalRequest plus ConfidenceInput as pydantic forbid/frozen models with intent/question rules and no patient fields"
    requirement: "RET-01"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_query_formulation.py#test_followup_requires_question"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_query_formulation.py#test_no_patient_fields_accepted"
        status: pass
    human_judgment: false
  - id: D2
    description: "qf-1.0.0 templates.yaml plus the strict QueryTemplates validator (unknown placeholder/relation/topic rejected, overrides by facet id)"
    requirement: "RET-01"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_templates.py"
        status: pass
    human_judgment: false
  - id: D3
    description: "Pure formulate() with label resolution, sorted capped expansions, band rule, per-intent seeds and cross-process plan_sha256 equality"
    requirement: "RET-01"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_query_formulation.py#test_plan_hash_deterministic_across_processes"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_query_formulation.py#test_kg_terms_sorted_capped_8"
        status: pass
    human_judgment: false
  - id: D4
    description: "Confidence band rule with the EN/VI forbidden grid clean and the fixed-facet staging exception"
    requirement: "RET-01"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_forbidden_terms.py#test_confidence_derived_text_has_no_forbidden_terms_en_vi"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_forbidden_terms.py#test_staging_allowed_only_in_fixed_facets"
        status: pass
    human_judgment: false
  - id: D5
    description: "Vector-free CLI subset: formulate prints one JSON QueryPlan with plan_sha256, link and check-templates exit 0, D-35 exit codes"
    requirement: "RET-01"
    verification:
      - kind: other
        ref: "python -m wsi_ai.retrieval.cli formulate --label LUAD --intent next_steps --kg synthetic.kg.yaml exits 0 with plan_sha256"
        status: pass
      - kind: other
        ref: "link and check-templates exit 0; summary-rejects-question exits 2; unmapped label exits 3"
        status: pass
    human_judgment: false

# Metrics
duration: 22min
completed: 2026-10-19
status: complete
plan_head_before: 039a0f55053e7d6b761b9fa54bdc55bd5221e3b9
plan_head_after: 9c0c21b33ca6f970aecd194690ec816bfbb1cb8d
---

# Phase 12 Plan 03: Query formulation qf-1.0.0 Summary

**Deterministic qf-1.0.0 query formulation: pydantic request contract, exact D-15 templates with a strict validator, pure formulate() with stable plan hashes, EN/VI forbidden-term grid with confidence re-check, and a vector-free formulate/link/check-templates CLI.**

## Performance

- **Duration:** 22 min
- **Started:** 2026-10-19T09:30:46Z
- **Completed:** 2026-10-19T09:52:17Z
- **Tasks:** 3
- **Files modified:** 11 (9 created, 2 modified)

## Accomplishments

- `RetrievalRequest`/`ConfidenceInput` as pydantic forbid/frozen models: follow_up requires a question, other intents reject one, patient/stage/path fields rejected.
- `knowledge/queries/templates.yaml` carries the exact D-15 summary/next_steps/follow_up content with `qf_version: qf-1.0.0`; `QueryTemplates` rejects unknown placeholders, relations and topics and applies label overrides by facet id.
- `formulate()` resolves `label_en` from the single Subtype node, sorts and caps kg expansions with dangling-separator trim, drops the anchor facet when nothing links, assembles template/confidence/question/anchor order with per-intent seeds, and hashes the plan minus itself identically across processes.
- Forbidden detector over `alias_key`-normalised plus stripped text; the full confidence grid (6 values × calibrated × 4 labels × 3 intents) is clean; the fixed staging facet stays legal by scope; a tainted label name raises `QueryFormulationError`.
- CLI `formulate` prints one JSON QueryPlan with `plan_sha256` and exits 0 with no vectors, index or Ollama; `link` and `check-templates` exit 0; contract violations exit 2, unmapped labels exit 3.

## Task Commits

Each task was committed atomically:

1. **Task 1: Request contract, templates YAML plus validator, pure formulate() slice (tracer)** - `0449b63` (feat)
2. **Task 2: Confidence band rule and forbidden terms with EN/VI grid** - `a51fc54` (feat)
3. **Task 3: Vector-free CLI subset formulate/link/check-templates** - `2b5e62a` (feat)
4. **Fixup: retrieval.cli absence simulation via import blocker** (Task 3 follow-up, see deviations) - `9c0c21b` (fix)

**Plan metadata:** this SUMMARY commit (docs: complete plan, recorded below)

## Files Created/Modified

- `knowledge/queries/templates.yaml` - the qf-1.0.0 template content (D-15 verbatim)
- `src/ai/wsi_ai/retrieval/request.py` - `ConfidenceInput`, `RetrievalRequest`
- `src/ai/wsi_ai/retrieval/templates.py` - `QueryTemplates` strict validator
- `src/ai/wsi_ai/retrieval/query_formulation.py` - `formulate`, `QueryPlan`, `PlannedQuery`, `Seed`
- `src/ai/wsi_ai/retrieval/forbidden_terms.py` - `FORBIDDEN_EN`/`FORBIDDEN_VI`, matcher
- `src/ai/wsi_ai/retrieval/cli.py` - `main(argv)->int` with formulate/link/check-templates
- `src/ai/wsi_ai/retrieval/knowledge_io.py` - seam gains `payload_topics()` (lazy)
- `src/ai/tests/test_retrieval_templates.py` - 5 tests: repo validation, rejections, overrides, sha stability
- `src/ai/tests/test_retrieval_query_formulation.py` - 14 tests: determinism, sort/cap, trim, bands, rules, anchor, language, NFC/cap, no-patient-fields
- `src/ai/tests/test_retrieval_forbidden_terms.py` - 149 tests: 144-cell confidence grid plus detector controls, staging exception, label scans, tainted label, facet-set diff
- `src/ai/tests/test_knowledge_index_cli.py` - absence simulation via meta-path blocker (fixup)

## Decisions Made

- `templates.py` takes allowed topics/relations as caller arguments so it never imports `wsi_ai.knowledge` (D-02 budget plus the seam rule); the seam gains a lazy `payload_topics()` helper.
- `formulate` accepts the networkx `KnowledgeGraph` wrapper and reads edge priority plus node models from its graph; no new loader and no knowledge import.
- The Task 2 forbidden re-check edits `query_formulation.py` (sequencing deviation, same precedent as 12-05 deviation 2).
- Exit mapping: check-templates failures exit 3 (`templates_incompatible`); formulate `QueryFormulationError` exits 5, `task_unsupported` exits 3, contract violations exit 2; unknown commands exit 2.
- No Q-J/gold authorship work: this plan's 12-03 slot is the formulation plan (depends_on 12-01/12-02); gold authoring lives in later plans of this phase.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Task 2 re-check edits query_formulation.py, a Task 1 file**
- **Found during:** Task 2 (forbidden re-check wiring)
- **Issue:** Task 2's action ("make formulate re-check and raise QueryFormulationError") requires editing `query_formulation.py`, which Task 1 created and its files list does not name. Creating the import in Task 1 was impossible (`forbidden_terms.py` did not exist yet).
- **Fix:** Task 1 shipped formulate without the re-check; Task 2 added the import plus the confidence/label/band scope checks in its own commit.
- **Files modified:** src/ai/wsi_ai/retrieval/query_formulation.py
- **Verification:** trio suites re-run green after the edit
- **Committed in:** a51fc54 (part of task commit)

**2. [Rule 3 - Blocking] Phase 11 stub test could no longer simulate an absent retrieval.cli**
- **Found during:** Task 3 close-out (full-suite regression run)
- **Issue:** `test_search_stub_retrieval_unavailable` simulated absence by clearing `sys.modules`, but landing the real `cli.py` made the import succeed, so the stub forwarded `search` to the real CLI and stdout held no JSON.
- **Fix:** The test now blocks `wsi_ai.retrieval*` imports with a meta-path finder (removed automatically by monkeypatch), truly simulating absence.
- **Files modified:** src/ai/tests/test_knowledge_index_cli.py
- **Verification:** the stub file passes; full ai suite 2320 tests, 0 failures
- **Committed in:** 9c0c21b (fixup; the failure surfaced after the Task 3 commit)

**3. [Rule 1 - Process] Added the `__main__` guard the plan's verify command needs**
- **Found during:** Task 3 (`python -m wsi_ai.retrieval.cli formulate …` printed nothing)
- **Issue:** `cli.py` defined `main` but no `__main__` entry, so `python -m` executed nothing and exited 0 silently.
- **Fix:** `if __name__ == "__main__": raise SystemExit(main())` (`main` itself still never raises).
- **Files modified:** src/ai/wsi_ai/retrieval/cli.py
- **Verification:** the exact plan verify command prints one JSON QueryPlan with `plan_sha256`, exit 0
- **Committed in:** 2b5e62a (part of task commit)

---

**Total deviations:** 3 auto-fixed (2 blocking, 1 bug/process)
**Impact on plan:** All required by the plan's own acceptance gates or suite-green rules. No scope creep: no index, embedder, or gold-set code was touched.

## Issues Encountered

- Two first-draft test expectations were wrong, not the code: the priority sort puts priority-1 terms before priority-3 (fixed expected order), and LUSC has a `has_feature` edge so the empty-expansion case moved to `synthetic_b` (whose confirmation facet has two empty expansions, proving the `": ;"` collapse).
- The `find_forbidden_term` return for "giai doan cuoi" is "giai doan" (shorter term fires first) — correct detector behavior; the test asserts non-None instead of equality.
- The fixture step name "Staging workup" flags the matcher, so the label-clean test covers Subtype nodes only — matching D-18's scope ("Subtype names and aliases").

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 12-06 (fusion/provenance/selection): `QueryPlan` queries carry facet ids, origins, weights and kg terms; seeds carry ranks.
- Ready for 12-07 (retriever/CLI search): `formulate` is pure and vector-free; `cli.py` dispatches unknown commands (search/open) with exit 2 until 12-07 lands them.
- Ready for 12-08 (pins): `templates.sha256` (`a00fd288…0727664f`) and `config_sha256` are exposed for `version_pins.json`.
- Watch item: `test_search_stub_retrieval_unavailable` now blocks the import — if Phase 11 reworks the stub, revisit the blocker.
- Suite baselines: src/ai 2138 → 2320 (+182 here: 5 templates, 14 formulation, 149 forbidden-grid file incl. 144 grid cells, plus stub-test fix), src/backend 172 unchanged (parity green).

## Self-Check: PASSED

- All 9 created files exist on disk (`[ -f ]` each).
- All 4 commits are ancestors of HEAD (`0449b63`, `a51fc54`, `2b5e62a`, `9c0c21b`).
- Plan verification re-run green on the committed tree: trio suites pass; the exact CLI verify command exits 0 with a `plan_sha256`; full ai suite 2320 tests / 0 failures / 0 errors / 14 skipped (weights), backend 172 / 0 / 0 / 18 skipped (`--junitxml` evidence).
- `.planning/milestone.lock` untouched (excluded from every commit).

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*
