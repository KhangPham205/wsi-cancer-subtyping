---
phase: "17"
contexts_reviewed: ["17-CONTEXT.md"]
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

# Phase 17 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-05 — HIGH: Poisoned evaluation enables the wrong generation gate

**Status:** reconciled 2026-09-29 — R-45 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 13 uses allow_synthetic only for synthetic model provenance and requires allow_fake_llm for fixture evidence, including evalfixture_ sources. Phase 17 claims allow_synthetic=True admits poisoned evidence. Its R3-P run therefore fails with TestDoubleRefusedError before generation, even though the index environment gate is set. The model-provenance and evidence gates are separate.

**Required reconciliation:** Keep the distinct Phase 13 gates and specify the fixture-evidence permission in the isolated R3-P worker. Assert a real provider, the pinned SHIP model results and evalfixture_-only synthetic evidence; permission to use fixtures must not permit FakeProvider results into a real report.

**Acceptance:** An isolated R3-P run reaches the real provider with a fixture watermark; the identical input without the evidence permission fails. SHIP and the parent process retain their existing fixture refusals.

**Evidence:** `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:168`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:169`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:436`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:437`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:592`.

### XR-11 — MEDIUM: Confidence formatting differs between generation, UI and PDF

**Status:** reconciled 2026-09-29 — R-44 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

For confidence 0.874, Phase 13 emits 0.87/0,87 while Phase 10/15 require 87.4%/87,4%. Phase 17 assumes the conflict is resolved upstream and tests one locale formatter. The same model output therefore has two representations and cannot satisfy the planned cross-surface parity check.

**Required reconciliation:** Adopt one display contract for code-owned confidence strings and share its case fixtures between the generation renderer, frontend and PDF. Keep the raw probability numeric in stored contracts; do not introduce a second source for calibration status.

**Acceptance:** The same 0.874, 0, 1 and rounding-boundary inputs produce matching EN/VI confidence strings across insight, Screening and PDF, with Phase 17 C5 consuming the shared fixture.

**Evidence:** `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:463`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:447`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:217`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:494`.

### XR-18 — LOW: Roadmap deliverables are stale after plan ownership changes

**Status:** reconciled 2026-09-29 — ROADMAP plan bullets (10-01..03, 17-01..04) (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Roadmap 10-03 still includes i18n and the safety-text endpoint, now assigned to 10-02 and 10-01 in the context. Roadmap 17-01 describes a one-time test run even though its context now assigns tooling there and the joint freeze plus all held-out runs to 17-04. This can duplicate work or schedule evaluation before the required freeze.

**Required reconciliation:** Update roadmap plan bullets to match owning context deliverables: safety backend in 10-01, i18n in 10-02, evaluation tooling in 17-01, and joint freeze plus held-out runs in 17-04.

**Acceptance:** Each roadmap bullet matches the context Plan Breakdown owner; 17-01 cannot be read as permission to run held-out evaluation before 17-04.

**Evidence:** `.planning/ROADMAP.md:309`; `.planning/ROADMAP.md:493`; `.planning/ROADMAP.md:496`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:683`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:684`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:645`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:648`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:910`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Apply the adjudicated wording, retain canonical decisions, and distinguish synthetic development from real integration gates. No context or implementation fix was applied. Resolve applicable open findings before generating affected executable plans; then review those actual artifacts.
