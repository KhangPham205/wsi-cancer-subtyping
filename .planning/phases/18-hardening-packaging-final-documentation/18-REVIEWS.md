---
phase: "18"
contexts_reviewed: ["18-CONTEXT.md"]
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

# Phase 18 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-06 — HIGH: Pre-publication index verification contradicts the public opener

**Status:** reconciled 2026-09-29 — R-46 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The builder writes into a .tmp-* directory with status verifying, then runs the open_rag_index checks before publishing. Those checks require status completed and a directory name equal to index_id. No staging verification contract is defined, so literal reuse rejects every new build. The existing feature-cache reader also intentionally refuses unpublished/incomplete artifacts; weakening the public opener would remove a useful boundary.

**Required reconciliation:** Define a private staged-artifact validator with an explicit expected index ID and staging lifecycle. Share content/hash/schema checks with the public reader, but keep publication-state checks strict at the public boundary. Finish audits, write completed metadata and atomically publish only after staged validation succeeds.

**Acceptance:** A valid new build passes staging audits and becomes publicly readable only after rename. Readers reject .tmp-* and verifying artifacts; crash injection before publication never exposes a completed index.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:574`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:577`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:608`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:620`; `src/ai/wsi_ai/features/feature_store.py:187`.

### XR-13 — MEDIUM: Reproduction still uses the superseded corpus pin source and unresolved storage paths

**Status:** reconciled 2026-09-29 — R-51 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 18 R05 says to re-hash raw documents against sources.yaml and leaves the raw-store variable/CLI unverified. Phase 11 now puts pins in sources.lock.yaml and provides WSI_KNOWLEDGE_DATA_DIR plus explicit raw_dirs/normalized_dir build inputs. Defaulting these in a clean clone can miss the real raw files; pointing the entire data root at the real store can write normalization output where reproduction promised read-only access.

**Required reconciliation:** Use the Phase 11 sources validate + sources verify commands and sources.lock.yaml. Specify the clean-clone environment and builder inputs: real pinned raw input only, temporary normalization/index output, cloned reviewed registry/lock, and no networked check.

**Acceptance:** An offline reproduction with read-only raw inputs verifies pins and rebuilds the expected index ID while all generated files and active.json remain in temporary locations.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:72`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:107`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:211`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:566`; `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md:291`; `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md:306`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Apply the adjudicated wording, retain canonical decisions, and distinguish synthetic development from real integration gates. No context or implementation fix was applied. Resolve applicable open findings before generating affected executable plans; then review those actual artifacts.
