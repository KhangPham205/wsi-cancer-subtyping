---
phase: "17"
scope: context_and_plan_breakdown
reviewers: [codex_host]
attempted_reviewers: [claude]
models:
  codex_host: "unknown"
model_sources:
  codex_host: "unknown"
reviewed_at: "2026-09-29T03:30:17.727061+00:00"
plans_reviewed: []
contexts_reviewed: ["17-CONTEXT.md"]
cross_ai_status: BLOCKED_EXTERNAL_QUOTA
consensus_available: false
verdict: NEEDS_REVISION
---

# Phase 17 review input

This reviews the CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude returned a session-limit message, so these are host findings, not independent consensus or execution approval.

**Inspected scope:** Poisoned-evidence evaluation gate and display parity.

Canonical review and evidence: [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [detailed host findings](../../reviews/2026-09-29-cross-phase/HOST-REVIEW.md).

## Applicable findings

### XR-05 — HIGH: Poisoned evaluation enables the wrong generation gate

Phase 13 uses allow_synthetic only for synthetic model provenance and requires allow_fake_llm for fixture evidence, including evalfixture_ sources. Phase 17 claims allow_synthetic=True admits poisoned evidence. Its R3-P run therefore fails with TestDoubleRefusedError before generation, even though the index environment gate is set. The model-provenance and evidence gates are separate.

**Required reconciliation:** Keep the distinct Phase 13 gates and specify the fixture-evidence permission in the isolated R3-P worker. Assert a real provider, the pinned SHIP model results and evalfixture_-only synthetic evidence; permission to use fixtures must not permit FakeProvider results into a real report.

**Acceptance:** An isolated R3-P run reaches the real provider with a fixture watermark; the identical input without the evidence permission fails. SHIP and the parent process retain their existing fixture refusals.

**Evidence:** `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:168`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:169`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:436`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:437`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:592`.

### XR-11 — MEDIUM: Confidence formatting differs between generation, UI and PDF

For confidence 0.874, Phase 13 emits 0.87/0,87 while Phase 10/15 require 87.4%/87,4%. Phase 17 assumes the conflict is resolved upstream and tests one locale formatter. The same model output therefore has two representations and cannot satisfy the planned cross-surface parity check.

**Required reconciliation:** Adopt one display contract for code-owned confidence strings and share its case fixtures between the generation renderer, frontend and PDF. Keep the raw probability numeric in stored contracts; do not introduce a second source for calibration status.

**Acceptance:** The same 0.874, 0, 1 and rounding-boundary inputs produce matching EN/VI confidence strings across insight, Screening and PDF, with Phase 17 C5 consuming the shared fixture.

**Evidence:** `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:463`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:447`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:217`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:494`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Do not treat it as a user decision or silently amend locked choices. No finding has been fixed in this review round. Rerun the independent review when Claude quota permits.
