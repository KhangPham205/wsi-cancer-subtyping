---
phase: 12-graphrag-retrieval
plan: 07
subsystem: retrieval
tags: [retriever, evidence-pack, evidence-io, cli-search, xr-16]

# Dependency graph
requires:
  - phase: 12-04
    provides: retrieval/vector_store.QdrantMemoryStore (hydration and search target)
  - phase: 12-05
    provides: retrieval/index.open_rag_index plus RagIndex, embedding.make_query_embedder, testing/synthetic.build_synthetic_index and make_index
  - phase: 12-06
    provides: retrieval/fusion (lists, RRF, short-circuit), provenance (10 checks), selection (dedup, facet-first budget)
provides:
  - retrieval/evidence_pack.py (EvidencePack 1.0, dump_pack, load_pack, assert_backed_facts)
  - retrieval/retriever.py (GraphRAGRetriever, RetrievalTrace)
  - evidence_io.py reader/writer (pack_content_sha256, evidence_json_bytes, write/read_evidence_json)
  - retrieval/cli.py search and open (freeze gate, lease, delegation, 0/2/3/4/5/6 exits)
  - test_retrieval_evidence_pack.py, test_retrieval_retriever.py, test_retrieval_cli.py, extended import guard, test_retrieval_live_ollama.py shell
affects: [12-08-pins, 12-10-gold-authoring, 12-11-real-smoke, 13-grounded-generation, 14-assistant-integration]

# Actuals (#2632)
actuals:
  tokens: 40812
  tasks: 3
  commits: 3
plan_head_before: 55dbe1b11a6205502b2890b42a6e16462d03fd94
plan_head_after: 4a32fbae55ae68b9cd575fca5ea072c716d2409e

# Tech tracking
tech-stack:
  added: []
  patterns: [model-level structural validation with single-owner content hashing, wrapper-normalisation of compiled-KG to traversal graph inside the retriever, lazy Phase 7 seam with exit-2 degradation, in-process CLI testing with tmp dirs and stubbed openers]

key-files:
  created:
    - src/ai/wsi_ai/retrieval/evidence_pack.py
    - src/ai/wsi_ai/retrieval/retriever.py
    - src/ai/tests/test_retrieval_evidence_pack.py
    - src/ai/tests/test_retrieval_retriever.py
    - src/ai/tests/test_retrieval_cli.py
    - src/ai/tests/test_retrieval_live_ollama.py
  modified:
    - src/ai/wsi_ai/evidence_io.py
    - src/ai/wsi_ai/retrieval/cli.py
    - src/ai/wsi_ai/retrieval/knowledge_io.py
    - src/ai/wsi_ai/retrieval/testing/synthetic.py
    - src/ai/tests/test_retrieval_import_guard.py

key-decisions:
  - "Retriever normalises the compiled index KG to the traversal wrapper itself (index.py untouched): RagIndex.kg is the compiled model, formulate/expand traverse the networkx wrapper."
  - "EvidencePack validates structure at parse time but not the content hash; with_hash/load_pack/evidence_json_bytes verify through evidence_io, the single hash owner."
  - "No cross-phase edit for the Phase 11 stub --flags gap: bare `index search --label …` is refused by the stub REMAINDER parser before forwarding; retrieval tolerates the `--`-separated form and the gap is recorded for 12-11, which owns the SC-1 runs."
  - "experiments spike-constraint failures (torch/torchvision/pydantic dist-metadata drift) are pre-existing environment drift, unrelated and out of scope; nothing installed in this plan."

patterns-established:
  - "Pack content hashes exclude timings and the hash itself, so determinism tests compare content_sha256 across runs with live timings."
  - "CLI tests stub open_rag_index with make_index rigs for gate/lease paths and use the real built synthetic index for pack/exit paths."

requirements-completed: [RET-02, RET-03, RET-04]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "EvidencePack 1.0 model with contiguous E-keys, fact references, sorted drops, exact status reasons, nullable url, hybrid mode-drop, dump/load plus assert_backed_facts"
    requirement: "RET-02"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_evidence_pack.py (17 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "evidence_io reader/writer: timing-independent content hash, canonical intent order, duplicate/bad-sha/non-canonical rejection, atomic write returning the file sha, stdlib-only import"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_evidence_pack.py#test_evidence_io_roundtrip_order_and_checksum_parity"
        status: pass
      - kind: unit
        ref: "tests/test_retrieval_evidence_pack.py#test_evidence_io_is_stdlib_only"
        status: pass
    human_judgment: false
  - id: D3
    description: "GraphRAGRetriever with one-call embed rule, trace hooks, vector/kg-only modes, Phase 13 retrieve mapping, index_identity, backed facts capped at max_facts"
    requirement: "RET-03"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_retriever.py (15 tests)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Live-test shell with the ollama marker and pre-freeze skips; real-index runs deferred to 12-11"
    requirement: "RET-03"
    verification:
      - kind: other
        ref: "pytest -m ollama tests/test_retrieval_live_ollama.py collects 3, all skip with a reason; deselected by default"
        status: pass
    human_judgment: false
  - id: D5
    description: "search/open CLI with intent/question rules, gold-freeze gate plus override recording, GpuLease for ollama embeds, out-dir confinement, 0/2/3/4/5/6 exits, both-ways delegation"
    requirement: "RET-04"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_cli.py (22 tests)"
        status: pass
    human_judgment: false
  - id: D6
    description: "Import-guard extension: all retrieval modules torch-free, qdrant only after store construction, production never imports testing; backend API guard still green"
    requirement: "RET-04"
    verification:
      - kind: unit
        ref: "tests/test_retrieval_import_guard.py"
        status: pass
      - kind: unit
        ref: "src/backend tests/test_analysis_api.py -k does_not_import (1 passed)"
        status: pass
    human_judgment: false

# Metrics
duration: 27min
completed: 2026-10-19
status: complete
---

# Phase 12 Plan 07: Full GraphRAG Retriever Summary

**End-to-end retrieval (formulate → pack → file): GraphRAGRetriever with trace hooks, EvidencePack 1.0, the single-owner evidence.json reader/writer, and the search/open CLI with the gold-freeze gate and GPU lease — all green on synthetic indexes.**

## Performance

- **Duration:** 27 min
- **Started:** 2026-10-19T10:09:17Z
- **Completed:** 2026-10-19T10:36:30Z
- **Tasks:** 3
- **Files modified:** 11 (6 created, 5 modified)

## Accomplishments

- EvidencePack 1.0 (`retrieval/evidence_pack.py`): pydantic forbid/frozen model over the full D-33 shape with contiguous E-keys, fact key references, stage-sorted drops, referenced-only nodes, exact `complete`/`no_question_match`/`no_candidates`/`all_dropped` status reasons, always-present nullable `url`, and hybrid mode-drop in `dump_pack`; `assert_backed_facts` raises `BackedFactsInvariantError` before any pack is returned.
- `evidence_io.py` reader/writer (D-34, XR-16): `pack_content_sha256` excluding timings, `evidence_json_bytes` with canonical intent order plus duplicate/bad-sha/non-canonical rejection, atomic `write_evidence_json` returning the file sha, `read_evidence_json` with order plus per-pack sha plus optional expected-sha checks; the module stays stdlib-only (subprocess-pinned).
- `GraphRAGRetriever` (D-29–D-32): one batched embed per request, per-facet search plus expansion, RRF, provenance, dedup/budget, traversal-order backed facts capped at `max_facts`, `retrieve_pack`/`retrieve_with_trace` (per-list/fused/post-provenance/selected trace consistent with the pack), the Phase 13-protocol `retrieve` mapping (`{value, calibrated}` confidence, language recorded only), and the full `index_identity` set; never acquires the lease, never writes files.
- `search`/`open` CLI (D-35): intent/question rule with follow-up inference, one open with one pack per intent, stdout pack or array, `--out` confined under `experiments_runs_dir` with `evidence.json`/`trace.json`/`run.json` (honesty level, synthetic flag, index identity, overrides, lease, before-freeze fields, no paths), `--result` flags degrading to `model_confidence_unavailable` until Phase 7, gold-freeze refusal with the recorded `--before-gold-freeze` override, test-split refusal, `GpuLease` held for Ollama embeds only (exit 4 when busy or the module is missing), `--fail-on-insufficient` exit 6, and the full 0/2/3/4/5/6 table; `open`/`formulate`/`link`/`check-templates` show no retrieval outputs and skip the gate.
- Delegation both ways: Phase 11 `index search` forwards argv in-process to retrieval `main` (forward-proof plus `--`-separated success path tested); retrieval runs standalone.
- Import guards: all retrieval modules import no torch, `qdrant_client` appears only after store construction, production modules never import `retrieval.testing`.
- Live-test shell (`test_retrieval_live_ollama.py`): `ollama` marker, deselected by default, every test skips with a reason (no live Ollama, no active index, unfrozen gold); real-index runs stay gated for 12-11.

## Task Commits

Each task was committed atomically:

1. **Task 1: EvidencePack model plus the evidence_io reader/writer (D-33, D-34)** - `8fb6d48` (feat)
2. **Task 2: GraphRAGRetriever with trace, modes and the one-call embed rule (D-29, D-30, D-31, D-32)** - `2fbf444` (feat)
3. **Task 3: search/open CLI with the freeze gate, lease and delegation (D-35)** - `4a32fba` (feat)

**Plan metadata:** this SUMMARY + STATE/ROADMAP commit follows.

## Files Created/Modified

- `src/ai/wsi_ai/retrieval/evidence_pack.py` - EvidencePack 1.0, dump/load, assert_backed_facts
- `src/ai/wsi_ai/retrieval/retriever.py` - GraphRAGRetriever, RetrievalTrace
- `src/ai/wsi_ai/evidence_io.py` - pack_content_sha256, evidence_json_bytes, write/read_evidence_json
- `src/ai/wsi_ai/retrieval/cli.py` - search, open (formulate/link/check-templates kept gate-free)
- `src/ai/wsi_ai/retrieval/knowledge_io.py` - seam gains is_fixture_source, payload/kg schema tags
- `src/ai/wsi_ai/retrieval/testing/synthetic.py` - make_index kg_version default corrected to 16-hex
- `src/ai/tests/test_retrieval_evidence_pack.py` - 17 tests incl. XR-16 parity, stdlib-only, privacy scan
- `src/ai/tests/test_retrieval_retriever.py` - 15 tests (unit rig + synthetic-index integration)
- `src/ai/tests/test_retrieval_cli.py` - 22 tests (exits, out-dir, delegation, lease, freeze)
- `src/ai/tests/test_retrieval_live_ollama.py` - 3-test ollama shell with pre-freeze skips
- `src/ai/tests/test_retrieval_import_guard.py` - full module list, qdrant-after-construction, never-testing

## Decisions Made

- Retriever normalises the compiled index KG to the traversal wrapper itself (`_graph_of` in `retriever.py`): `RagIndex.kg` is the compiled model that `AliasIndex` reads, while `formulate`/`expand` traverse the networkx wrapper built from it — so `index.py` (12-05's tested surface) stays untouched and in-memory test graphs pass through.
- EvidencePack validates structure at parse time but not the content hash; `with_hash`/`load_pack`/`evidence_json_bytes` verify through `evidence_io`, the single hash owner — no second implementation, no file I/O from the model.
- No cross-phase edit for the Phase 11 stub `--flags` gap: bare `index search --label …` is refused by the stub's REMAINDER parser before forwarding ever runs. Retrieval tolerates the `--`-separated form (`index search -- --label …`, tested). The exact D-35 SC-1 `--flag` commands need a Phase 11-owned stub fix in 12-11, which owns those runs.
- `experiments` spike-constraint failures (torch 2.14.1 vs pin 2.14.0, torchvision 0.29.1 vs 0.29.0, pydantic drift) are pre-existing environment drift, unrelated to this plan and out of scope; nothing was installed here (T-12-SC holds).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Real kg_version is `kg_` + 16 hex, not 64**
- **Found during:** Task 2 (first pack assembly against the built index: `kg_a8624a8a9803a562`)
- **Issue:** The pack pattern and the `make_index` default assumed 64 hex; Phase 11 computes `kg_ + sha[:16]`.
- **Fix:** Pattern corrected to `^kg_[0-9a-f]{16}$`, pack-test fixture and `make_index` default updated to 16 hex.
- **Files modified:** retrieval/evidence_pack.py, tests/test_retrieval_evidence_pack.py, retrieval/testing/synthetic.py
- **Verification:** retriever integration tests pass against the built index; 12-05 index-open suite still green
- **Committed in:** 2fbf444 (Task 2 commit)

**2. [Rule 1 - Bug] CLI override coercion read string annotations; overrides built bare values**
- **Found during:** Task 3 (first search run exited 2 on `--set similarity_floor=0.0`)
- **Issue:** Dataclass field types are strings under `from __future__ import annotations`, so `annotation is float` never matched (values stayed strings); the overrides comprehension then yielded bare values instead of pairs (`dict()` over floats → TypeError).
- **Fix:** Coerce against normalised type names; build the overrides dict with an explicit loop.
- **Files modified:** src/ai/wsi_ai/retrieval/cli.py
- **Verification:** `test_search_prints_pack` and the `--set` config-sha assertion pass
- **Committed in:** 4a32fba (Task 3 commit)

**3. [Rule 3 - Blocking] Test-rig inconsistencies surfaced by fail-closed production code**
- **Found during:** Tasks 2–3 (fixture assembly)
- **Issue:** Same-source fixture chunks shared span `(0, len)` (genuine D-27 duplicates); the CLI test rig paired dim-8 chunk rows with the dim-256 fake embedder; the non-synthetic gate rig lacked a KG; a same-process lock cannot simulate `GpuBusyError` (flock re-acquire succeeds); `sys.modules` poisoning cannot simulate `gpu_lease` absence (parent package holds the attribute).
- **Fix:** Disjoint same-source spans (quote-in-text still validates evidence); dim-256 rig rows matching the pinned fake spec; a minimal two-Subtype graph for the gate rig; `acquire` stubbed to raise `GpuBusyError`; 12-03-style import-blocker plus parent-attribute deletion for the absence test.
- **Files modified:** tests/test_retrieval_retriever.py, tests/test_retrieval_cli.py
- **Verification:** full CLI/retriever suites green; no production relaxation (every refusal was the specified fail-closed behavior)
- **Committed in:** 2fbf444, 4a32fba (respective task commits)

---

**Total deviations:** 3 auto-fixed (2 Rule 1 bugs, 1 Rule 3 blocking cluster).
**Impact on plan:** All fixes required for the acceptance criteria; no scope creep — the only production change outside the plan's file list is the one-line `make_index` default correction and three seam helpers, all covered by tests.

## Issues Encountered

- The `--out` confinement check now runs before packs print, so a refused directory yields exactly one JSON error object on stdout (found when the pack printed first and broke single-object parsing).
- `test_result_confidence_via_model_confidence` skips with reason `model_confidence_unavailable` until Phase 7 lands the helper — the plan-mandated degradation, not a gap.
- The defensive exit-5 blanket path has no dedicated test (every specified exit 0/2/3/4/6 is pinned); failures that reach it print `internal_error` with the exception name.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 12-08 (pins): `RETRIEVER_VERSION`, default `config_sha256`, `qf_version` and live `templates_sha256` are all observable via `index_identity()`; the version-pins fixture pattern is established.
- Ready for 12-10/12-11: the `--gold-dir/--qid` resolution, `--before-gold-freeze` recording and the live-test shell are landed; the SC-1 `--flag` commands need the Phase 11 stub fix noted above before 12-11's real-index runs.
- Threat mitigations T-12-15 (scan-tested packs, runs-confined outputs), T-12-16 (freeze refusal with recorded override) and T-12-17 (lease for Ollama embeds, exit 4 with no bypass) are implemented and tested.
- Full suites: src/ai 2453 passed / 0 failed / 15 skipped (weights/live/model_confidence, all with reasons); src/backend 172 passed / 0 failed; experiments 301 passed with 3 pre-existing pin-drift failures noted above.

## Self-Check: PASSED

- All created files exist on disk; all three task commits are ancestors of HEAD; the plan verification commands pass (retriever + pack + CLI suites green, backend guard green).
- Commits measured from the ledger: 3 task commits Ledger `55dbe1b` → `4a32fba`.

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-19*
