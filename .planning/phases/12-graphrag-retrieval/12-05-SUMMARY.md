---
phase: 12-graphrag-retrieval
plan: 05
subsystem: retrieval
tags: [index-open, query-embedder, synthetic-index, failure-matrix, xr-04, xr-06, xr-10]

# Dependency graph
requires:
  - phase: 12-01
    provides: retrieval/config (RetrievalSettings, opener_environ), errors (re-exported trio), knowledge_io (opener wrap), canonical
  - phase: 12-04
    provides: retrieval/vector_store.QdrantMemoryStore (hydration target)
  - phase: 11-knowledge-base-corpus-kg
    provides: knowledge/index_store.open_verified_index + OpenedRagIndex, index_files readers, embedders (EMBEDDER_SPECS, OllamaEmbedder, FakeHashEmbedder, 1e-3 tolerance), testing/synthetic.build_synthetic_index + corpus, testing/index_corruptions (23-row matrix)
provides:
  - retrieval/embedding.py (make_query_embedder, QueryEmbedder guard)
  - retrieval/index.py (open_rag_index, RagIndex)
  - retrieval/testing/synthetic.py (build_synthetic_index, make_index, ScriptedQueryEmbedder)
  - retrieval/testing/corpus (4-source registry, raw docs, reviews, changelog; 12-01 KG fixture)
  - test_retrieval_embedding.py, test_retrieval_index_open.py (incl. 23-row wrapper matrix)
affects: [12-06, 12-07, 12-11, 14-adapter]

# Actuals (#2632)
actuals:
  tokens: 21598
  tasks: 3
  commits: 3
plan_head_before: fd4a5d4794a5f533a5a671412dafb5d00c8ee5c1
plan_head_after: c124a44b23ad3247729d8ad4c83e236362b089d3

# Tech tracking
tech-stack:
  added: []
  patterns: [delegate-then-extend wrapper with AST-pinned single-check ownership, query-time embedder construction with CPU placement and zero keep-alive, output guard raising embedder_mismatch, seam extension with lazy heavy imports]

key-files:
  created:
    - src/ai/wsi_ai/retrieval/embedding.py
    - src/ai/wsi_ai/retrieval/index.py
    - src/ai/wsi_ai/retrieval/testing/synthetic.py
    - src/ai/wsi_ai/retrieval/testing/corpus/sources.yaml
    - src/ai/wsi_ai/retrieval/testing/corpus/raw/synthetic_guideline_a.md
    - src/ai/wsi_ai/retrieval/testing/corpus/raw/synthetic_review_b.md
    - src/ai/wsi_ai/retrieval/testing/corpus/raw/synthetic_glossary_c.md
    - src/ai/wsi_ai/retrieval/testing/corpus/raw/synthetic_patient_vi_d.md
    - src/ai/tests/test_retrieval_embedding.py
    - src/ai/tests/test_retrieval_index_open.py
  modified:
    - src/ai/wsi_ai/retrieval/knowledge_io.py
    - src/ai/wsi_ai/retrieval/testing/__init__.py
    - src/ai/tests/test_retrieval_import_guard.py
    - src/ai/tests/test_knowledge_import_boundaries.py

key-decisions:
  - "Wrap Phase 11 build_index (not build_synthetic_index): its prepare hardcodes 6 source ids, so the 4-source corpus needs its own fixture assembly (copy registry+KG, pin 4 raws via pin_file with fixed moments); no build step (normalise/chunk/embed/compile/publish) is re-implemented."
  - "Templates check reads knowledge_dir/queries/templates.yaml with a minimal structural reader (qf_version, topic/relation subsets, wildcards pass); tests ship their own fixture templates file — 12-03 authors the real templates.yaml plus the full validator."
  - "Guard layering: embedder_mismatch is raised by the QueryEmbedder output guard (proven with stub inners); Ollama malformed payloads surface as Phase 11 bad_response first and are never remapped — documented in code and pinned by test."
  - "RagIndex.synthetic is taken from OpenedRagIndex (which Phase 11 derives via is_fixture_source); the D-01 seam forbids importing the registry directly, so no re-derivation."
  - "Fetch boundary carve-out: the seam may import pin_file only (same 11-15 rationale — local repo pins with fixed moments, no network); allowlist test extended."

patterns-established:
  - "Seam growth goes through knowledge_io with lazy Phase 11 imports, keeping import wsi_ai.retrieval light (httpx/numpy enter at call time only)."
  - "Matrix tests assert wrapper-vs-direct identity (same class object, reason, error_code) plus the case's declared expectation, over a shared module-scoped build."

requirements-completed: [RET-03]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "4-source synthetic corpus plus thin build_synthetic_index wrapper (builds, deterministic, fixture sources, Phase 11 open/refusal pair)"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_index_open.py -k 'synthetic or phase11_built'"
        status: pass
    human_judgment: false
  - id: D2
    description: "make_query_embedder with pinned-spec resolution plus QueryEmbedder output guard (single batched call, CPU/keep-alive/truncate options, mismatch rejections, unreachable llm_unavailable)"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_embedding.py"
        status: pass
    human_judgment: false
  - id: D3
    description: "open_rag_index wrapper with pinned signature plus RagIndex (delegation spy, no-local-checks AST guard, pin precedence, both templates reasons, 23-row failure-matrix identity)"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_index_open.py wrapper/matrix tests"
        status: pass
    human_judgment: false
  - id: D4
    description: "make_index in-memory unverified instances plus ScriptedQueryEmbedder double"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_index_open.py#test_make_index_builds_unverified_in_memory and scripted embedder test"
        status: pass
    human_judgment: false

# Metrics
duration: 24min
completed: 2026-10-19
status: complete
---

# Phase 12 Plan 05: Index opening, query embedding, synthetic builder Summary

**Delegate-then-extend `open_rag_index` wrapper with pinned signature, CPU-placed query embedder plus output guard, and a thin 4-source synthetic builder — with the full 23-row Phase 11 failure-matrix identity proven through the wrapper.**

## Performance

- **Duration:** 24 min
- **Started:** 2026-10-19T09:03:54Z
- **Completed:** 2026-10-19T09:27:53Z
- **Tasks:** 3
- **Files modified:** 19 (16 created, 3 modified)

## Accomplishments

- 4-source synthetic corpus (`synthetic_guideline_a/b/c` EN + `synthetic_patient_vi_d` VI) whose KG-cited quotes resolve verbatim: builds yield 4 sources, 10 chunks, 18/18 compiled quotes, deterministic index ids across tmp dirs.
- `make_query_embedder` resolving the manifest embedder dict through `EMBEDDER_SPECS` with digest equality; Ollama path constructs the Phase 11 embedder directly with `num_gpu: 0`, `keep_alive: "0"`, `truncate: false` in exactly one `/api/embed` call; every output guarded for shape/finite/unit-norm (`embedder_mismatch`).
- `open_rag_index(settings, index_id=None, *, embedder=None)` resolving explicit > pinned > `active.json` with no fallback, delegating in exactly one opener call with the exact kwarg set, owning only the templates check plus Qdrant hydration; frozen `RagIndex` with `close()`, row-indexed `by_chunk_id`, read-only vectors.
- Full AI suite green after the plan: 2138 passed, 14 skipped (weights), 4 deselected (`-m ollama`).

## Task Commits

Each task was committed atomically:

1. **Task 1: Synthetic corpus plus the thin synthetic builder (D-43)** - `00ce9c7` (feat)
2. **Task 2: Query embedder construction with the output guard (D-23)** - `c209d5b` (feat)
3. **Task 3: open_rag_index wrapper, RagIndex and the Phase 11 failure matrix (D-20, D-21)** - `c124a44` (feat)

**Plan metadata:** pending (docs: complete plan, STATE/ROADMAP update)

## Files Created/Modified

- `src/ai/wsi_ai/retrieval/embedding.py` - `make_query_embedder`, `QueryEmbedder` guard
- `src/ai/wsi_ai/retrieval/index.py` - `open_rag_index`, `RagIndex`
- `src/ai/wsi_ai/retrieval/testing/synthetic.py` - `build_synthetic_index`, `make_index`, `ScriptedQueryEmbedder`
- `src/ai/wsi_ai/retrieval/testing/corpus/sources.yaml` - 4-source synthetic registry
- `src/ai/wsi_ai/retrieval/testing/corpus/raw/*.md` - four project-authored raw documents
- `src/ai/wsi_ai/retrieval/testing/corpus/reviews/*.md` + `corpus/CHANGELOG.md` - review records and changelog the Phase 11 registry validation requires
- `src/ai/wsi_ai/retrieval/knowledge_io.py` - seam gains embedder constructors, build helpers, `activate_index` (all lazy)
- `src/ai/tests/test_retrieval_embedding.py` - 11 tests, MockTransport-only except one opt-in live skip
- `src/ai/tests/test_retrieval_index_open.py` - 17 tests: build, wrapper, matrix, templates, make_index
- `src/ai/tests/test_retrieval_import_guard.py` - `embedding` added to the light-import module list
- `src/ai/tests/test_knowledge_import_boundaries.py` - seam `pin_file`-only carve-out (Rule 3)

## Decisions Made

- Wrap Phase 11 `build_index` rather than `build_synthetic_index`: the latter's prepare hardcodes its 6 source ids and cannot serve this phase's 4-source corpus. Fixture assembly (copy registry + 12-01 KG fixture, pin 4 raws in id order via `pin_file` with fixed moments) mirrors `prepare_synthetic_knowledge`'s shape; every build step stays inside `build_index`.
- Templates check reads `<knowledge_dir>/queries/templates.yaml` with a minimal structural reader (version membership, topic/relation subsets, `"*"` wildcards pass by construction). Tests ship their own minimal fixture file; 12-03 authors the real `templates.yaml` and the full validator without touching this check's contract.
- Guard layering: `embedder_mismatch` is raised by the `QueryEmbedder` output guard (proven with stub inners for bad shape, NaN, norm 2.0). On the Ollama path Phase 11's fail-closed `bad_response` fires first and is never remapped — pinned by `test_ollama_bad_payload_propagates_unmapped`.
- `RagIndex.synthetic` is taken from `OpenedRagIndex` (Phase 11 derives it via `is_fixture_source` at build); the D-01 seam forbids a direct registry import, so no re-derivation.
- Fetch boundary carve-out: the seam may import `pin_file` only — the same 11-15 rationale (local `method="repo"` pins with fixed moments, no network acquisition, no operator flow).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Extended the Phase 11 fetch-import boundary for the seam's `pin_file` use**
- **Found during:** Task 3 (full-suite regression run)
- **Issue:** `test_knowledge_import_boundaries.py::test_fetch_only_reachable_from_cli` failed: the new seam helper `pin_raw_file` imports `wsi_ai.knowledge.fetch`, which the allowlist restricts to the CLIs plus Phase 11's own synthetic module. Alternatives rejected: importlib evasion (dishonest), re-implementing pinning (duplication drift), adding a helper to Phase 11's module (cross-phase churn).
- **Fix:** Added `src/ai/wsi_ai/retrieval/knowledge_io.py` to `ALLOWED_IMPORTERS` with the 11-15 carve-out rationale in the docstring, and generalised `test_synthetic_may_use_only_pin_file` to pin both files to `pin_file`-only.
- **Files modified:** src/ai/tests/test_knowledge_import_boundaries.py
- **Verification:** boundary tests pass; full AI suite 2138 passed, 0 failed
- **Committed in:** c124a44 (Task 3 commit)

**2. [Sequencing] `make_index` landed in the Task 3 commit instead of Task 1**
- **Found during:** Task 1 (tracer)
- **Issue:** The plan's Task 1 action names `make_index`, but it constructs Task 3's `RagIndex`, which does not exist until Task 3. Task 1 shipped `build_synthetic_index` plus the standalone `ScriptedQueryEmbedder`; `make_index` followed with `index.py`.
- **Fix:** Ordering only — every plan artifact still ships inside this plan; Task 1's `<verify>` subset passed standalone.
- **Files modified:** src/ai/wsi_ai/retrieval/testing/synthetic.py (Task 3 commit)
- **Verification:** `test_make_index_builds_unverified_in_memory` passes
- **Committed in:** c124a44 (Task 3 commit)

---

**Total deviations:** 1 auto-fixed (Rule 3 blocking) + 1 sequencing note.
**Impact on plan:** Both necessary for correctness and honesty; no scope creep. No production code outside the plan's file list except the two guarded test-file extensions.

## Issues Encountered

- `test_production_modules_never_import_testing` tripped on the substring `retrieval.testing` in two `knowledge_io.py` docstrings (naive grep test) — rephrased to "synthetic testing support" (part of Task 3 commit, verified green).
- The shared wrapper-test build initially lacked activation, so id-less resolution found no pointer — the module fixture now builds with `activate=True`, which also covers the `active.json` resolution leg.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 14's only entry point is landed: `open_rag_index(settings, index_id, embedder=…)` with the D-06 settings contract; the XR-04/XR-06/XR-10 surface is green on synthetic indexes.
- 12-06 (fusion/provenance/selection) can build on `RagIndex` + `make_index`/`ScriptedQueryEmbedder`; 12-03 authors the real `templates.yaml` (the wrapper reads it from `<knowledge_dir>/queries/`).
- Live-embedder and real-index work stays gated: the one `-m ollama` test skips with a reason on this Ollama-less host; no bge-m3, no real index touched.
- Ready for 12-06.

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*

## Self-Check: PASSED
