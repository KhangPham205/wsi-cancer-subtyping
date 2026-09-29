---
phase: "05"
scope: context_and_plan_breakdown
reviewers: [codex_host]
attempted_reviewers: [claude]
models:
  codex_host: "unknown"
model_sources:
  codex_host: "unknown"
reviewed_at: "2026-09-29T03:30:17.727061+00:00"
plans_reviewed: []
contexts_reviewed: ["05-CONTEXT.md"]
cross_ai_status: BLOCKED_EXTERNAL_QUOTA
consensus_available: false
verdict: NEEDS_REVISION
---

# Phase 05 review input

This reviews the CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude returned a session-limit message, so these are host findings, not independent consensus or execution approval.

**Inspected scope:** CV, runner, test lock, paths and shared exit codes.

Canonical review and evidence: [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [detailed host findings](../../reviews/2026-09-29-cross-phase/HOST-REVIEW.md).

## Applicable findings

### XR-01 — HIGH: Held-out access uses two incompatible lock namespaces

Phase 5 keys TestLock by the hash of sorted test slide IDs. Phase 7 reads a lock keyed by the CV split file hash, and Phase 16 explicitly writes that second path. A preflight can read zero from a different lock, and changing development folds can create another counter for the same held-out patients. This defeats the test-once invariant.

**Required reconciliation:** Keep the Phase 5 owner contract. Replace consumer paths and preflight calls with test.slide_ids_sha256; retain cv_split_sha256 only as provenance. Carry the same key through Phase 9 preflights and Phase 16 access records.

**Acceptance:** Changing only development folds or split serialization must leave the lock path and access count unchanged; a new checkpoint set against the same test IDs must be refused without a recorded new-access reason.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:701`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:710`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:147`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:81`.

### XR-02 — HIGH: CV consumers call fields the owning CVConfig does not provide

Phase 7 still supplies strategy, fold_column and inner_fraction; Phase 9 also supplies inner_fraction. Phase 5 instead defines fold_columns, inner_val_fraction and one repeated-CV call. A direct implementation raises TypeError. Repeated calls with the default n_repeats=3 also risk generating unintended repeat sets. Phase 7 describes fixed-separator canonical bytes while Phase 5 specifies indented JSON, so independent writers can produce different pinned hashes.

**Required reconciliation:** Use one make_cv_split(full_dataset, CVConfig(..., n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15)) call and Phase 5 write_cv_split/load_cv_split. Define the patient-grouped sensitivity config explicitly, including its test strategy; store extensions through the owner schema.

**Acceptance:** Exercise the exact Phase 7 and Phase 9 call sites against Phase 5 fixtures; assert exactly 15 outer folds, one refit split, identical seed rules, a single test membership hash and byte-identical freeze/verify output.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:163`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:247`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:340`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:342`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:483`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:1519`.

### XR-03 — HIGH: CVContext is not aligned with the shared training runner

Phase 5 run_training reads ctx.model_overrides. Phase 7 defines its independent CVContext with model_config, and Phase 9 assumes that context is already the generic runner input. The documents do not apply the owner handoff requiring inheritance and the model_config-to-model_overrides mapping. Following the consumer definition can fail at runtime or cause a second runner implementation to be created.

**Required reconciliation:** Make Phase 7 CVContext extend TrainingContext and specify the explicit compatibility mapping for model_config. Consume Phase 5 logits/history/extraction pinning rather than scheduling them as new implementations. Phase 9 should only supply variant overrides.

**Acceptance:** Run a synthetic Phase 7 CV unit and a Phase 9 variant through the same Phase 5 runner, verifying effective model parameters, extraction pins, logits and learning-rate history.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:463`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:483`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:389`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:401`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:296`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:1522`.

### XR-08 — MEDIUM: The shared paths module has conflicting semantics and parallel owners

Phase 5 rejects relative WSI_* directory values; Phase 11 accepts them relative to the repository and may create the same runtime/paths.py before Phase 5. Phase 11 also expects data_dir(), whereas Phase 5 names data_root()/raw_data_dir(). With the allowed parallel tracks and no hard ordering edge, a shared module can be overwritten or acquire different behavior depending on which plan lands first. The backend already has separate CWD-relative defaults, so the distinction needs an explicit adapter.

**Required reconciliation:** Specify one shared path API and one environment-value policy, then serialize creation/extension of runtime/paths.py or extract a common prerequisite. Keep backend compatibility explicit and document how KnowledgeSettings/ RetrievalSettings normalize values before calling shared helpers.

**Acceptance:** Run parity fixtures for backend, CLI, knowledge and retrieval settings with unset, absolute and relative WSI_* values from two working directories; verify a single gpu.lock path and an unambiguous acceptance/refusal policy.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:61`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:81`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:962`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:95`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:102`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:731`; `src/backend/app/core/config.py:30`.

### XR-12 — MEDIUM: Held-out evaluation remaps GPU-busy and missing-feature exit codes

The shared CLI convention is 5=gpu_busy and 6=missing features. Phase 16 instead uses 75=gpu_busy and 5=missing test features. A caller following the shared convention can retry a deterministic missing-data failure as contention or fail to recognize actual GPU contention.

**Required reconciliation:** Align Phase 16 with the shared table, reserving 5 for gpu_busy and 6 for missing/misaligned features. Update its commands, tests, risk table and exit checklist together.

**Acceptance:** A held lease returns exit 5; a missing test cache returns exit 6; both retain distinct machine-readable reason codes and neither silently switches to CPU.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:884`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:183`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:426`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:306`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:263`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Do not treat it as a user decision or silently amend locked choices. No finding has been fixed in this review round. Rerun the independent review when Claude quota permits.
