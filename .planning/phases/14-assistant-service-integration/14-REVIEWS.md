---
phase: "14"
contexts_reviewed: ["14-CONTEXT.md"]
scope: context_and_plan_breakdown
reviewers: [codex_host, claude]
models:
  codex_host: "unknown"
  claude: "unknown"
model_sources:
  codex_host: "unknown"
  claude: "unknown"
reviewed_at: "2026-09-29T05:14:15.620030+00:00"
plans_reviewed: []
cross_ai_status: COMPLETED_NEEDS_REVISION
consensus_available: true
consensus_independence: prior_host_findings_visible
verdict: NEEDS_REVISION
---

# Phase 14 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-04 — HIGH: Assistant worker calls an obsolete RAG opener signature

**Status:** reconciled 2026-09-29 — R-46 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The public retrieval opener is open_rag_index(settings, index_id=None, *, embedder=None). Phase 14 still passes indexes_dir, knowledge_dir, ollama_host and allow_synthetic directly. Those positional/keyword arguments are unsupported; real assistant jobs and the production-adapter fixture path cannot open their index.

**Required reconciliation:** Construct RetrievalSettings from the worker spec, including absolute directories and the single synthetic-corpus environment gate, then call open_rag_index(settings, index_id, embedder=...). Remove the instruction to add a separate allow_synthetic keyword.

**Acceptance:** The Phase 14 production RetrieverAdapter must open an index built by Phase 11 through the Phase 12 wrapper; verify both normal operation and refusal when the synthetic switch is absent.

**Evidence:** `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:262`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:66`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:411`.

### XR-07 — HIGH: Real assistant persistence has no enforced dependency on the inference-version bump

**Status:** reconciled 2026-09-29 — R-47 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 9 requires its 1.1.0 bump to land before real-model insights/answers/reports are persisted. The parallel knowledge track can reach Phase 13/14 through V0 and Phase 10 without 09-02, and Phase 14 insight creation checks slide freshness but specifies no pipeline-version gate. Existing inference IDs actually include INFERENCE_PIPELINE_VERSION, so the missing dependency affects persisted identities rather than just documentation.

**Required reconciliation:** Add an explicit 09-02 prerequisite to the real-persistence path, while allowing isolated synthetic development earlier. Define a stale/unsupported pipeline-version check before creating persisted assistant artifacts and apply it to cached and follow-up paths as appropriate.

**Acceptance:** A parallel-track integration fixture with a real-provenance 1.0.0 inference cannot persist a production insight before the bump; a fresh 1.1.0 inference works. Synthetic early-development fixtures remain explicitly isolated.

**Evidence:** `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:114`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:647`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:378`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/ROADMAP.md:66`; `src/ai/wsi_ai/inference/results.py:28`.

### XR-10 — MEDIUM: Index verification ownership is duplicated across knowledge and retrieval

**Status:** reconciled 2026-09-29 — R-46 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 11 supplies the verified opener and error classes, explicitly owning Phase 12 checks 1–3 and 5–8. Phase 12 still assigns 5–8 to retrieval and defines the same public errors locally. This can produce two verification implementations and exception identities, with diverging fixture/digest behavior or exceptions not caught by the assistant adapter.

**Required reconciliation:** Update Phase 12 to delegate to the Phase 11 opener, re-export its exception classes and add only template compatibility plus Qdrant hydration. Retain intentional defense-in-depth checks only with a documented shared implementation.

**Acceptance:** One corrupt-index/fixture/digest matrix must produce the same error class and reason through the knowledge opener, retrieval wrapper and assistant error mapping. A plain API import still loads no Qdrant.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:60`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:146`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:268`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:273`.

### XR-16 — MEDIUM: Shared evidence_io contract is missing from consumer plans

**Status:** reconciled 2026-09-29 — R-50 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 12 owns canonical pack hashing and the atomic evidence.json array writer/reader and explicitly mandates consumer reuse. Phase 13 allows text.normalize but omits evidence_io from its import allowlist; Phase 14 describes generic atomic artifact IO without binding the shared writer. Independent implementations can diverge on pack format, order and audit checksums. Evidence-pack hashes are not themselves IdentityComponents, so automatic ins_/ans_ invalidation is not established.

**Required reconciliation:** Permit the shared stdlib evidence_io helpers in Phase 13 and bind Phase 14 evidence persistence to Phase 12 write_evidence_json/read_evidence_json. Phase 13 constructs packs without owning file IO; retain the existing text.normalize allowance.

**Acceptance:** Round-trip Phase 14 evidence output through the Phase 12 reader; verify canonical array ordering, timing-independent content hashes and checksum parity, while the generation import guard still excludes retrieval implementations.

**Evidence:** `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:386`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:389`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:391`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:83`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:547`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:576`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:345`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:346`.

### XR-17 — MEDIUM: Roadmap dependencies omit cross-track prerequisites

**Status:** reconciled 2026-09-29 — R-47 + ROADMAP cross-track gates (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The roadmap presents parallel vision/knowledge tracks and phase dependencies that do not encode all hard prerequisites recorded in plan breakdowns: Phase 8 consumes Phase 7 split work, Phase 10 consumes Phase 6 constants, Phase 13 consumes vision and screening outputs, and Phase 16 consumes Phase 10 attention tooling. A scheduler using only the roadmap can start consumers before their required interfaces exist. Some dependencies are transitive and early Phase 11/12 work can still proceed in parallel.

**Required reconciliation:** Reconcile the phase dependency graph with required plan-level edges, including XR-07 real-persistence ordering. Distinguish synthetic development from real-data integration gates and preserve parallel work where its prerequisites are satisfied.

**Acceptance:** Every hard plan prerequisite is reachable in the scheduling graph, with explicit partial-phase gates where needed; a topological schedule cannot start real integration early. Do not require redundant direct edges for dependencies already guaranteed transitively.

**Evidence:** `.planning/ROADMAP.md:66`; `.planning/ROADMAP.md:230`; `.planning/ROADMAP.md:286`; `.planning/ROADMAP.md:370`; `.planning/ROADMAP.md:451`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:671`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:692`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:532`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:441`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Apply the adjudicated wording, retain canonical decisions, and distinguish synthetic development from real integration gates. No context or implementation fix was applied. Resolve applicable open findings before generating affected executable plans; then review those actual artifacts.
