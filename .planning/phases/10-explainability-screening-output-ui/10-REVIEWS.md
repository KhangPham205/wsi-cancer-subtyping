---
phase: "10"
contexts_reviewed: ["10-CONTEXT.md"]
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

# Phase 10 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-11 — MEDIUM: Confidence formatting differs between generation, UI and PDF

**Status:** reconciled 2026-09-29 — R-44 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

For confidence 0.874, Phase 13 emits 0.87/0,87 while Phase 10/15 require 87.4%/87,4%. Phase 17 assumes the conflict is resolved upstream and tests one locale formatter. The same model output therefore has two representations and cannot satisfy the planned cross-surface parity check.

**Required reconciliation:** Adopt one display contract for code-owned confidence strings and share its case fixtures between the generation renderer, frontend and PDF. Keep the raw probability numeric in stored contracts; do not introduce a second source for calibration status.

**Acceptance:** The same 0.874, 0, 1 and rounding-boundary inputs produce matching EN/VI confidence strings across insight, Screening and PDF, with Phase 17 C5 consuming the shared fixture.

**Evidence:** `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:463`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:447`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:217`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:494`.

### XR-15 — MEDIUM: Attention CLI adds a conflicting held-out test access path

**Status:** reconciled 2026-09-29 — R-49 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 10 permits test slides through its attention CLI when --split test --new-test-access --reason obtains a TestLock grant. Phase 16 says it uses the attention library under its frozen evaluation subject, with no second access. The extra CLI grant creates a competing path and can record an unintended second held-out access; it is not a silent bypass of the explicit reason gate.

**Required reconciliation:** Remove the test-unlock branch from the attention CLI and route held-out attention through the Phase 16 library call under its existing frozen subject. Keep legitimate Phase 5 training and Phase 17 evaluation TestLock users.

**Acceptance:** The attention CLI rejects test-split access without acquiring a new grant. Phase 16 attention reuses the same subject and access count as its evaluation; other legitimate TestLock entry points remain supported.

**Evidence:** `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:520`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:531`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:28`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:221`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:665`.

### XR-17 — MEDIUM: Roadmap dependencies omit cross-track prerequisites

**Status:** reconciled 2026-09-29 — R-47 + ROADMAP cross-track gates (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The roadmap presents parallel vision/knowledge tracks and phase dependencies that do not encode all hard prerequisites recorded in plan breakdowns: Phase 8 consumes Phase 7 split work, Phase 10 consumes Phase 6 constants, Phase 13 consumes vision and screening outputs, and Phase 16 consumes Phase 10 attention tooling. A scheduler using only the roadmap can start consumers before their required interfaces exist. Some dependencies are transitive and early Phase 11/12 work can still proceed in parallel.

**Required reconciliation:** Reconcile the phase dependency graph with required plan-level edges, including XR-07 real-persistence ordering. Distinguish synthetic development from real-data integration gates and preserve parallel work where its prerequisites are satisfied.

**Acceptance:** Every hard plan prerequisite is reachable in the scheduling graph, with explicit partial-phase gates where needed; a topological schedule cannot start real integration early. Do not require redundant direct edges for dependencies already guaranteed transitively.

**Evidence:** `.planning/ROADMAP.md:66`; `.planning/ROADMAP.md:230`; `.planning/ROADMAP.md:286`; `.planning/ROADMAP.md:370`; `.planning/ROADMAP.md:451`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:671`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:692`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:532`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:441`.

### XR-18 — LOW: Roadmap deliverables are stale after plan ownership changes

**Status:** reconciled 2026-09-29 — ROADMAP plan bullets (10-01..03, 17-01..04) (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Roadmap 10-03 still includes i18n and the safety-text endpoint, now assigned to 10-02 and 10-01 in the context. Roadmap 17-01 describes a one-time test run even though its context now assigns tooling there and the joint freeze plus all held-out runs to 17-04. This can duplicate work or schedule evaluation before the required freeze.

**Required reconciliation:** Update roadmap plan bullets to match owning context deliverables: safety backend in 10-01, i18n in 10-02, evaluation tooling in 17-01, and joint freeze plus held-out runs in 17-04.

**Acceptance:** Each roadmap bullet matches the context Plan Breakdown owner; 17-01 cannot be read as permission to run held-out evaluation before 17-04.

**Evidence:** `.planning/ROADMAP.md:309`; `.planning/ROADMAP.md:493`; `.planning/ROADMAP.md:496`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:683`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:684`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:645`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:648`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:910`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Apply the adjudicated wording, retain canonical decisions, and distinguish synthetic development from real integration gates. No context or implementation fix was applied. Resolve applicable open findings before generating affected executable plans; then review those actual artifacts.
