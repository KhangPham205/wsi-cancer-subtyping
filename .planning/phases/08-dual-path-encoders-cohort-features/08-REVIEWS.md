---
phase: "08"
scope: context_and_plan_breakdown
reviewers: [codex_host]
attempted_reviewers: [claude]
models:
  codex_host: "unknown"
model_sources:
  codex_host: "unknown"
reviewed_at: "2026-09-29T03:30:17.727061+00:00"
plans_reviewed: []
contexts_reviewed: ["08-CONTEXT.md"]
cross_ai_status: BLOCKED_EXTERNAL_QUOTA
consensus_available: false
verdict: NEEDS_REVISION
---

# Phase 08 review input

This reviews the CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude returned a session-limit message, so these are host findings, not independent consensus or execution approval.

**Inspected scope:** Cache alignment, benchmark identifiers and CLI conventions.

Canonical review and evidence: [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [detailed host findings](../../reviews/2026-09-29-cross-phase/HOST-REVIEW.md).

## Applicable findings

### XR-09 — MEDIUM: Committed benchmark IDs contradict the public-payload policy

Phase 6 requires forbid_internal_ids=True for committed benchmark/pilot JSON and tells Phase 7 assert_public_json to use it. Phase 8 explicitly sets False for its artifacts and requires slide_id/extraction_id in committed benchmark JSON. An artifact cannot satisfy both contracts; using the common helper fails publication, while disabling it silently changes the owning policy.

**Required reconciliation:** Choose the intended artifact policy explicitly. Prefer separating committed measurement summaries with role labels from git-ignored per-slide registries, or formally document a narrow permitted-ID exception in the owner contract and its consumers. Continue rejecting barcodes, UUIDs and filenames in either case.

**Acceptance:** Run the exact Phase 7/8 benchmark payloads through the shared scanner and verify the agreed public schema passes while disallowed identifiers still fail.

**Evidence:** `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:351`; `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:356`; `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:371`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:59`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:352`.

### XR-12 — MEDIUM: Held-out evaluation remaps GPU-busy and missing-feature exit codes

The shared CLI convention is 5=gpu_busy and 6=missing features. Phase 16 instead uses 75=gpu_busy and 5=missing test features. A caller following the shared convention can retry a deterministic missing-data failure as contention or fail to recognize actual GPU contention.

**Required reconciliation:** Align Phase 16 with the shared table, reserving 5 for gpu_busy and 6 for missing/misaligned features. Update its commands, tests, risk table and exit checklist together.

**Acceptance:** A held lease returns exit 5; a missing test cache returns exit 6; both retain distinct machine-readable reason codes and neither silently switches to CPU.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:884`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:183`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:426`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:306`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:263`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Do not treat it as a user decision or silently amend locked choices. No finding has been fixed in this review round. Rerun the independent review when Claude quota permits.
