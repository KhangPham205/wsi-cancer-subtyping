---
phase: "08"
contexts_reviewed: ["08-CONTEXT.md"]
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

# Phase 08 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-09 — MEDIUM: Committed benchmark IDs contradict the public-payload policy

**Status:** reconciled 2026-09-29 — R-43 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 6 requires forbid_internal_ids=True for committed benchmark/pilot JSON and tells Phase 7 assert_public_json to use it. Phase 8 explicitly sets False for its artifacts and requires slide_id/extraction_id in committed benchmark JSON. An artifact cannot satisfy both contracts; using the common helper fails publication, while disabling it silently changes the owning policy.

**Required reconciliation:** Choose the intended artifact policy explicitly. Prefer separating committed measurement summaries with role labels from git-ignored per-slide registries, or formally document a narrow permitted-ID exception in the owner contract and its consumers. Continue rejecting barcodes, UUIDs and filenames in either case.

**Acceptance:** Run the exact Phase 7/8 benchmark payloads through the shared scanner and verify the agreed public schema passes while disallowed identifiers still fail.

**Evidence:** `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:351`; `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:356`; `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:371`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:59`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:352`.

### XR-12 — MEDIUM: Held-out evaluation remaps GPU-busy and missing-feature exit codes

**Status:** reconciled 2026-09-29 — R-41 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The shared CLI convention is 5=gpu_busy and 6=missing features. Phase 16 instead uses 75=gpu_busy and 5=missing test features. A caller following the shared convention can retry a deterministic missing-data failure as contention or fail to recognize actual GPU contention.

**Required reconciliation:** Align Phase 16 with the shared table, reserving 5 for gpu_busy and 6 for missing/misaligned features. Update its commands, tests, risk table and exit checklist together.

**Acceptance:** A held lease returns exit 5; a missing test cache returns exit 6; both retain distinct machine-readable reason codes and neither silently switches to CPU.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:884`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:183`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:426`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:306`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:263`.

### XR-17 — MEDIUM: Roadmap dependencies omit cross-track prerequisites

**Status:** reconciled 2026-09-29 — R-47 + ROADMAP cross-track gates (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The roadmap presents parallel vision/knowledge tracks and phase dependencies that do not encode all hard prerequisites recorded in plan breakdowns: Phase 8 consumes Phase 7 split work, Phase 10 consumes Phase 6 constants, Phase 13 consumes vision and screening outputs, and Phase 16 consumes Phase 10 attention tooling. A scheduler using only the roadmap can start consumers before their required interfaces exist. Some dependencies are transitive and early Phase 11/12 work can still proceed in parallel.

**Required reconciliation:** Reconcile the phase dependency graph with required plan-level edges, including XR-07 real-persistence ordering. Distinguish synthetic development from real-data integration gates and preserve parallel work where its prerequisites are satisfied.

**Acceptance:** Every hard plan prerequisite is reachable in the scheduling graph, with explicit partial-phase gates where needed; a topological schedule cannot start real integration early. Do not require redundant direct edges for dependencies already guaranteed transitively.

**Evidence:** `.planning/ROADMAP.md:66`; `.planning/ROADMAP.md:230`; `.planning/ROADMAP.md:286`; `.planning/ROADMAP.md:370`; `.planning/ROADMAP.md:451`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:671`; `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:692`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:532`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:441`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Apply the adjudicated wording, retain canonical decisions, and distinguish synthetic development from real integration gates. No context or implementation fix was applied. Resolve applicable open findings before generating affected executable plans; then review those actual artifacts.
