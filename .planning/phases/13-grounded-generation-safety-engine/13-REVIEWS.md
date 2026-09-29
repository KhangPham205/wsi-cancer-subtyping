---
phase: "13"
contexts_reviewed: ["13-CONTEXT.md"]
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

# Phase 13 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-05 — HIGH: Poisoned evaluation enables the wrong generation gate

**Status:** reconciled 2026-09-29 — R-45 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 13 uses allow_synthetic only for synthetic model provenance and requires allow_fake_llm for fixture evidence, including evalfixture_ sources. Phase 17 claims allow_synthetic=True admits poisoned evidence. Its R3-P run therefore fails with TestDoubleRefusedError before generation, even though the index environment gate is set. The model-provenance and evidence gates are separate.

**Required reconciliation:** Keep the distinct Phase 13 gates and specify the fixture-evidence permission in the isolated R3-P worker. Assert a real provider, the pinned SHIP model results and evalfixture_-only synthetic evidence; permission to use fixtures must not permit FakeProvider results into a real report.

**Acceptance:** An isolated R3-P run reaches the real provider with a fixture watermark; the identical input without the evidence permission fails. SHIP and the parent process retain their existing fixture refusals.

**Evidence:** `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:168`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:169`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:436`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:437`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:592`.

### XR-07 — HIGH: Real assistant persistence has no enforced dependency on the inference-version bump

**Status:** reconciled 2026-09-29 — R-47 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 9 requires its 1.1.0 bump to land before real-model insights/answers/reports are persisted. The parallel knowledge track can reach Phase 13/14 through V0 and Phase 10 without 09-02, and Phase 14 insight creation checks slide freshness but specifies no pipeline-version gate. Existing inference IDs actually include INFERENCE_PIPELINE_VERSION, so the missing dependency affects persisted identities rather than just documentation.

**Required reconciliation:** Add an explicit 09-02 prerequisite to the real-persistence path, while allowing isolated synthetic development earlier. Define a stale/unsupported pipeline-version check before creating persisted assistant artifacts and apply it to cached and follow-up paths as appropriate.

**Acceptance:** A parallel-track integration fixture with a real-provenance 1.0.0 inference cannot persist a production insight before the bump; a fresh 1.1.0 inference works. Synthetic early-development fixtures remain explicitly isolated.

**Evidence:** `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:114`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:647`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:378`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/ROADMAP.md:66`; `src/ai/wsi_ai/inference/results.py:28`.

### XR-11 — MEDIUM: Confidence formatting differs between generation, UI and PDF

**Status:** reconciled 2026-09-29 — R-44 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

For confidence 0.874, Phase 13 emits 0.87/0,87 while Phase 10/15 require 87.4%/87,4%. Phase 17 assumes the conflict is resolved upstream and tests one locale formatter. The same model output therefore has two representations and cannot satisfy the planned cross-surface parity check.

**Required reconciliation:** Adopt one display contract for code-owned confidence strings and share its case fixtures between the generation renderer, frontend and PDF. Keep the raw probability numeric in stored contracts; do not introduce a second source for calibration status.

**Acceptance:** The same 0.874, 0, 1 and rounding-boundary inputs produce matching EN/VI confidence strings across insight, Screening and PDF, with Phase 17 C5 consuming the shared fixture.

**Evidence:** `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:463`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:447`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:217`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:494`.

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
