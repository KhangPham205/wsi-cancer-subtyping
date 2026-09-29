---
phase: "14"
scope: context_and_plan_breakdown
reviewers: [codex_host]
attempted_reviewers: [claude]
models:
  codex_host: "unknown"
model_sources:
  codex_host: "unknown"
reviewed_at: "2026-09-29T03:30:17.727061+00:00"
plans_reviewed: []
contexts_reviewed: ["14-CONTEXT.md"]
cross_ai_status: BLOCKED_EXTERNAL_QUOTA
consensus_available: false
verdict: NEEDS_REVISION
---

# Phase 14 review input

This reviews the CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude returned a session-limit message, so these are host findings, not independent consensus or execution approval.

**Inspected scope:** Worker adapter, real-persistence prerequisites and API behavior.

Canonical review and evidence: [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [detailed host findings](../../reviews/2026-09-29-cross-phase/HOST-REVIEW.md).

## Applicable findings

### XR-04 — HIGH: Assistant worker calls an obsolete RAG opener signature

The public retrieval opener is open_rag_index(settings, index_id=None, *, embedder=None). Phase 14 still passes indexes_dir, knowledge_dir, ollama_host and allow_synthetic directly. Those positional/keyword arguments are unsupported; real assistant jobs and the production-adapter fixture path cannot open their index.

**Required reconciliation:** Construct RetrievalSettings from the worker spec, including absolute directories and the single synthetic-corpus environment gate, then call open_rag_index(settings, index_id, embedder=...). Remove the instruction to add a separate allow_synthetic keyword.

**Acceptance:** The Phase 14 production RetrieverAdapter must open an index built by Phase 11 through the Phase 12 wrapper; verify both normal operation and refusal when the synthetic switch is absent.

**Evidence:** `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:262`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:66`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:411`.

### XR-07 — HIGH: Real assistant persistence has no enforced dependency on the inference-version bump

Phase 9 requires its 1.1.0 bump to land before real-model insights/answers/reports are persisted. The parallel knowledge track can reach Phase 13/14 through V0 and Phase 10 without 09-02, and Phase 14 insight creation checks slide freshness but specifies no pipeline-version gate. Existing inference IDs actually include INFERENCE_PIPELINE_VERSION, so the missing dependency affects persisted identities rather than just documentation.

**Required reconciliation:** Add an explicit 09-02 prerequisite to the real-persistence path, while allowing isolated synthetic development earlier. Define a stale/unsupported pipeline-version check before creating persisted assistant artifacts and apply it to cached and follow-up paths as appropriate.

**Acceptance:** A parallel-track integration fixture with a real-provenance 1.0.0 inference cannot persist a production insight before the bump; a fresh 1.1.0 inference works. Synthetic early-development fixtures remain explicitly isolated.

**Evidence:** `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:114`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:647`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:378`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/ROADMAP.md:66`; `src/ai/wsi_ai/inference/results.py:28`.

### XR-10 — MEDIUM: Index verification ownership is duplicated across knowledge and retrieval

Phase 11 supplies the verified opener and error classes, explicitly owning Phase 12 checks 1–3 and 5–8. Phase 12 still assigns 5–8 to retrieval and defines the same public errors locally. This can produce two verification implementations and exception identities, with diverging fixture/digest behavior or exceptions not caught by the assistant adapter.

**Required reconciliation:** Update Phase 12 to delegate to the Phase 11 opener, re-export its exception classes and add only template compatibility plus Qdrant hydration. Retain intentional defense-in-depth checks only with a documented shared implementation.

**Acceptance:** One corrupt-index/fixture/digest matrix must produce the same error class and reason through the knowledge opener, retrieval wrapper and assistant error mapping. A plain API import still loads no Qdrant.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:60`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:146`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:268`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:273`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Do not treat it as a user decision or silently amend locked choices. No finding has been fixed in this review round. Rerun the independent review when Claude quota permits.
