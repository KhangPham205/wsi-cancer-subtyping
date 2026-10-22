---
phase: "11"
contexts_reviewed: ["11-CONTEXT.md"]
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

# Phase 11 review input

This reviews CONTEXT.md and its proposed plan breakdown; no execution PLAN.md exists. Claude retry completed. The external reviewer had access to prior host findings; agreement is not blind consensus or execution approval. Both passes used targeted interface coverage.

Canonical [cross-phase report](../../reviews/2026-09-29-cross-phase/REVIEWS.md), [adjudication](../../reviews/2026-09-29-cross-phase/ADJUDICATION.md), [raw Claude response](../../reviews/2026-09-29-cross-phase/CLAUDE-REVIEW.md).

## Applicable findings

### XR-04 — HIGH: Assistant worker calls an obsolete RAG opener signature

**Status:** reconciled 2026-09-29 — R-46 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The public retrieval opener is open_rag_index(settings, index_id=None, *, embedder=None). Phase 14 still passes indexes_dir, knowledge_dir, ollama_host and allow_synthetic directly. Those positional/keyword arguments are unsupported; real assistant jobs and the production-adapter fixture path cannot open their index.

**Required reconciliation:** Construct RetrievalSettings from the worker spec, including absolute directories and the single synthetic-corpus environment gate, then call open_rag_index(settings, index_id, embedder=...). Remove the instruction to add a separate allow_synthetic keyword.

**Acceptance:** The Phase 14 production RetrieverAdapter must open an index built by Phase 11 through the Phase 12 wrapper; verify both normal operation and refusal when the synthetic switch is absent.

**Evidence:** `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:262`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:66`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:411`.

### XR-05 — HIGH: Poisoned evaluation enables the wrong generation gate

**Status:** reconciled 2026-09-29 — R-45 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 13 uses allow_synthetic only for synthetic model provenance and requires allow_fake_llm for fixture evidence, including evalfixture_ sources. Phase 17 claims allow_synthetic=True admits poisoned evidence. Its R3-P run therefore fails with TestDoubleRefusedError before generation, even though the index environment gate is set. The model-provenance and evidence gates are separate.

**Required reconciliation:** Keep the distinct Phase 13 gates and specify the fixture-evidence permission in the isolated R3-P worker. Assert a real provider, the pinned SHIP model results and evalfixture_-only synthetic evidence; permission to use fixtures must not permit FakeProvider results into a real report.

**Acceptance:** An isolated R3-P run reaches the real provider with a fixture watermark; the identical input without the evidence permission fails. SHIP and the parent process retain their existing fixture refusals.

**Evidence:** `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:168`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:169`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:436`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:437`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:592`.

### XR-06 — HIGH: Pre-publication index verification contradicts the public opener

**Status:** reconciled 2026-09-29 — R-46 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The builder writes into a .tmp-* directory with status verifying, then runs the open_rag_index checks before publishing. Those checks require status completed and a directory name equal to index_id. No staging verification contract is defined, so literal reuse rejects every new build. The existing feature-cache reader also intentionally refuses unpublished/incomplete artifacts; weakening the public opener would remove a useful boundary.

**Required reconciliation:** Define a private staged-artifact validator with an explicit expected index ID and staging lifecycle. Share content/hash/schema checks with the public reader, but keep publication-state checks strict at the public boundary. Finish audits, write completed metadata and atomically publish only after staged validation succeeds.

**Acceptance:** A valid new build passes staging audits and becomes publicly readable only after rename. Readers reject .tmp-* and verifying artifacts; crash injection before publication never exposes a completed index.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:574`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:577`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:608`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:620`; `src/ai/wsi_ai/features/feature_store.py:187`.

### XR-08 — MEDIUM: The shared paths module has conflicting semantics and parallel owners

**Status:** reconciled 2026-09-29 — R-42 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 5 rejects relative WSI_* directory values; Phase 11 accepts them relative to the repository and may create the same runtime/paths.py before Phase 5. Phase 11 also expects data_dir(), whereas Phase 5 names data_root()/raw_data_dir(). With the allowed parallel tracks and no hard ordering edge, a shared module can be overwritten or acquire different behavior depending on which plan lands first. The backend already has separate CWD-relative defaults, so the distinction needs an explicit adapter.

**Required reconciliation:** Specify one shared path API and one environment-value policy, then serialize creation/extension of runtime/paths.py or extract a common prerequisite. Keep backend compatibility explicit and document how KnowledgeSettings/ RetrievalSettings normalize values before calling shared helpers.

**Acceptance:** Run parity fixtures for backend, CLI, knowledge and retrieval settings with unset, absolute and relative WSI_* values from two working directories; verify a single gpu.lock path and an unambiguous acceptance/refusal policy.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:61`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:81`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:962`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:95`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:102`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:731`; `src/backend/app/core/config.py:30`.

### XR-10 — MEDIUM: Index verification ownership is duplicated across knowledge and retrieval

**Status:** reconciled 2026-09-29 — R-46 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 11 supplies the verified opener and error classes, explicitly owning Phase 12 checks 1–3 and 5–8. Phase 12 still assigns 5–8 to retrieval and defines the same public errors locally. This can produce two verification implementations and exception identities, with diverging fixture/digest behavior or exceptions not caught by the assistant adapter.

**Required reconciliation:** Update Phase 12 to delegate to the Phase 11 opener, re-export its exception classes and add only template compatibility plus Qdrant hydration. Retain intentional defense-in-depth checks only with a documented shared implementation.

**Acceptance:** One corrupt-index/fixture/digest matrix must produce the same error class and reason through the knowledge opener, retrieval wrapper and assistant error mapping. A plain API import still loads no Qdrant.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:60`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:146`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:268`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:273`.

### XR-13 — MEDIUM: Reproduction still uses the superseded corpus pin source and unresolved storage paths

**Status:** reconciled 2026-09-29 — R-51 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Phase 18 R05 says to re-hash raw documents against sources.yaml and leaves the raw-store variable/CLI unverified. Phase 11 now puts pins in sources.lock.yaml and provides WSI_KNOWLEDGE_DATA_DIR plus explicit raw_dirs/normalized_dir build inputs. Defaulting these in a clean clone can miss the real raw files; pointing the entire data root at the real store can write normalization output where reproduction promised read-only access.

**Required reconciliation:** Use the Phase 11 sources validate + sources verify commands and sources.lock.yaml. Specify the clean-clone environment and builder inputs: real pinned raw input only, temporary normalization/index output, cloned reviewed registry/lock, and no networked check.

**Acceptance:** An offline reproduction with read-only raw inputs verifies pins and rebuilds the expected index ID while all generated files and active.json remain in temporary locations.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:72`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:107`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:211`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:566`; `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md:291`; `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md:306`.

### XR-14 — MEDIUM: Alias ambiguity exceptions contradict the canonical collision rule

**Status:** reconciled 2026-09-29 — R-48 (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

Canonical R-31 says per-language, cross-language and stripped-key collisions fail the build. Both phase contexts introduce an ambiguous_ok exception that links every candidate. The contexts agree with each other but relax their stated authority, so the planner has no single source of truth for ambiguous query expansion.

**Required reconciliation:** Follow R-31 by removing the exception, or record an explicit amendment to the canonical decision before planning it. Do not let the exception enter implementation merely because two consumer documents repeat it.

**Acceptance:** Pin the chosen policy with a two-node collision fixture in each collision category and assert the same outcome at KG compilation and retrieval opening/linking.

**Evidence:** `.planning/research/SUMMARY.md:195`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:173`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:178`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:176`.

### XR-19 — LOW: Historical context status still lists existing contexts as missing

**Status:** reconciled 2026-09-29 — historical _context_status.json removed (git history keeps it) (see `.planning/research/SUMMARY.md`). The acceptance check is specified as tests in this phase's CONTEXT exit checklist; re-review pending.

The historical _context_status.json lists Phases 5 and 11 as missing despite both context files being present. STATE already marks that file historical and stale and forbids using it to restart completed context agents. This is known metadata debt, not a newly discovered readiness blocker; no current consumer reliance has been demonstrated.

**Required reconciliation:** Retain STATE as the current inventory authority. Archive or regenerate the historical status after contract reconciliation; bind remaining future-code references when executable plans are generated rather than marking unimplemented symbols verified.

**Acceptance:** The authoritative inventory matches disk and historical status is not consumed as current by automation. Archive/update the historical file as part of reconciliation.

**Evidence:** `.planning/phases/_context_status.json:3`; `.planning/phases/_context_status.json:9`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:3`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:3`; `.planning/STATE.md:89`.

## Planning handoff

Review the cited owner/consumer contracts before incorporating a finding. Apply the adjudicated wording, retain canonical decisions, and distinguish synthetic development from real integration gates. No context or implementation fix was applied. Resolve applicable open findings before generating affected executable plans; then review those actual artifacts.
