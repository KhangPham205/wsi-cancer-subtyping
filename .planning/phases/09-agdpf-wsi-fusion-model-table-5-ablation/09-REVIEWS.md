---
phase: "09"
contexts_reviewed: ["09-CONTEXT.md"]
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

# Phase 09 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-01 — HIGH: Held-out access uses two incompatible lock namespaces

**Status:** reconciled 2026-09-29 — R-41 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 5 keys TestLock by the hash of sorted test slide IDs. Phase 7 reads a lock keyed by the CV split file hash, and Phase 16 explicitly writes that second path. A preflight can read zero from a different lock, and changing development folds can create another counter for the same held-out patients. This defeats the test-once invariant.

**Required reconciliation:** Keep the Phase 5 owner contract. Replace consumer paths and preflight calls with test.slide_ids_sha256; retain cv_split_sha256 only as provenance. Carry the same key through Phase 9 preflights and Phase 16 access records.

**Acceptance:** Changing only development folds or split serialization must leave the lock path and access count unchanged; a new checkpoint set against the same test IDs must be refused without a recorded new-access reason.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:701`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:710`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:147`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:81`.

### XR-02 — HIGH: CV consumers call fields the owning CVConfig does not provide

**Status:** reconciled 2026-09-29 — R-41 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 7 still supplies strategy, fold_column and inner_fraction; Phase 9 also supplies inner_fraction. Phase 5 instead defines fold_columns, inner_val_fraction and one repeated-CV call. A direct implementation raises TypeError. Repeated calls with the default n_repeats=3 also risk generating unintended repeat sets. Phase 7 describes fixed-separator canonical bytes while Phase 5 specifies indented JSON, so independent writers can produce different pinned hashes.

**Required reconciliation:** Use one make_cv_split(full_dataset, CVConfig(..., n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15)) call and Phase 5 write_cv_split/load_cv_split. Define the patient-grouped sensitivity config explicitly, including its test strategy; store extensions through the owner schema.

**Acceptance:** Exercise the exact Phase 7 and Phase 9 call sites against Phase 5 fixtures; assert exactly 15 outer folds, one refit split, identical seed rules, a single test membership hash and byte-identical freeze/verify output.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:163`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:247`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:340`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:342`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:483`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:1519`.

### XR-03 — HIGH: CVContext is not aligned with the shared training runner

**Status:** reconciled 2026-09-29 — R-41 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 5 run_training reads ctx.model_overrides. Phase 7 defines its independent CVContext with model_config, and Phase 9 assumes that context is already the generic runner input. The documents do not apply the owner handoff requiring inheritance and the model_config-to-model_overrides mapping. Following the consumer definition can fail at runtime or cause a second runner implementation to be created.

**Required reconciliation:** Make Phase 7 CVContext extend TrainingContext and specify the explicit compatibility mapping for model_config. Consume Phase 5 logits/history/extraction pinning rather than scheduling them as new implementations. Phase 9 should only supply variant overrides.

**Acceptance:** Run a synthetic Phase 7 CV unit and a Phase 9 variant through the same Phase 5 runner, verifying effective model parameters, extraction pins, logits and learning-rate history.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:463`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:483`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:389`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:401`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:296`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:1522`.

### XR-07 — HIGH: Real assistant persistence has no enforced dependency on the inference-version bump

**Status:** reconciled 2026-09-29 — R-47 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 9 requires its 1.1.0 bump to land before real-model insights/answers/reports are persisted. The parallel knowledge track can reach Phase 13/14 through V0 and Phase 10 without 09-02, and Phase 14 insight creation checks slide freshness but specifies no pipeline-version gate. Existing inference IDs actually include INFERENCE_PIPELINE_VERSION, so the missing dependency affects persisted identities rather than just documentation.

**Required reconciliation:** Add an explicit 09-02 prerequisite to the real-persistence path, while allowing isolated synthetic development earlier. Define a stale/unsupported pipeline-version check before creating persisted assistant artifacts and apply it to cached and follow-up paths as appropriate.

**Acceptance:** A parallel-track integration fixture with a real-provenance 1.0.0 inference cannot persist a production insight before the bump; a fresh 1.1.0 inference works. Synthetic early-development fixtures remain explicitly isolated.

**Evidence:** `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:114`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:647`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:378`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/ROADMAP.md:66`; `src/ai/wsi_ai/inference/results.py:28`.

### XR-12 — MEDIUM: Held-out evaluation remaps GPU-busy and missing-feature exit codes

**Status:** reconciled 2026-09-29 — R-41 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The shared CLI convention is 5=gpu_busy and 6=missing features. Phase 16 instead uses 75=gpu_busy and 5=missing test features. A caller following the shared convention can retry a deterministic missing-data failure as contention or fail to recognize actual GPU contention.

**Required reconciliation:** Align Phase 16 with the shared table, reserving 5 for gpu_busy and 6 for missing/misaligned features. Update its commands, tests, risk table and exit checklist together.

**Acceptance:** A held lease returns exit 5; a missing test cache returns exit 6; both retain distinct machine-readable reason codes and neither silently switches to CPU.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:884`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:183`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:426`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:306`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:263`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Apply the adjudicated wording, retain canonical decisions, and distinguish synthetic development from real integration gates. No context or implementation fix was applied. Resolve applicable open findings before generating affected executable plans; then review those actual artifacts.
