# Host review — phase 04–18 contexts and plan breakdowns

Source commit: `0968395d912461185c617c34bc1ac864871b4af5`. Verdict: **NEEDS REVISION**. Reviewer: Codex host.

This is a targeted cross-phase contract review. All 15 context files and 48 prospective plan IDs were inventoried; dependency declarations and selected owner/consumer contracts were inspected against current source where relevant. It is not an exhaustive line-by-line review of the approximately 15,700 context lines, an execution-plan approval, a clinical/legal assessment, or a completed independent cross-AI consensus. There are no *-PLAN.md files.

Future modules being absent is expected. Findings below concern contradictory planned contracts, not claims that future features are already defective implementations.

## Findings

### XR-01 — HIGH: Held-out access uses two incompatible lock namespaces

**Affected plans:** 05-04, 07-02, 09-03, 16-01. **Status:** open.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:701`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:710`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:147`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:81`.

Phase 5 keys TestLock by the hash of sorted test slide IDs. Phase 7 reads a lock keyed by the CV split file hash, and Phase 16 explicitly writes that second path. A preflight can read zero from a different lock, and changing development folds can create another counter for the same held-out patients. This defeats the test-once invariant.

**Proposed resolution:** Keep the Phase 5 owner contract. Replace consumer paths and preflight calls with test.slide_ids_sha256; retain cv_split_sha256 only as provenance. Carry the same key through Phase 9 preflights and Phase 16 access records.

**Acceptance check:** Changing only development folds or split serialization must leave the lock path and access count unchanged; a new checkpoint set against the same test IDs must be refused without a recorded new-access reason.

### XR-02 — HIGH: CV consumers call fields the owning CVConfig does not provide

**Affected plans:** 05-01, 07-02, 09-03. **Status:** open.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:163`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:247`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:340`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:342`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:483`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:1519`.

Phase 7 still supplies strategy, fold_column and inner_fraction; Phase 9 also supplies inner_fraction. Phase 5 instead defines fold_columns, inner_val_fraction and one repeated-CV call. A direct implementation raises TypeError. Repeated calls with the default n_repeats=3 also risk generating unintended repeat sets. Phase 7 describes fixed-separator canonical bytes while Phase 5 specifies indented JSON, so independent writers can produce different pinned hashes.

**Proposed resolution:** Use one make_cv_split(full_dataset, CVConfig(..., n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15)) call and Phase 5 write_cv_split/load_cv_split. Define the patient-grouped sensitivity config explicitly, including its test strategy; store extensions through the owner schema.

**Acceptance check:** Exercise the exact Phase 7 and Phase 9 call sites against Phase 5 fixtures; assert exactly 15 outer folds, one refit split, identical seed rules, a single test membership hash and byte-identical freeze/verify output.

### XR-03 — HIGH: CVContext is not aligned with the shared training runner

**Affected plans:** 05-03, 07-02, 09-03. **Status:** open.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:463`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:483`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:389`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:401`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:296`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:1522`.

Phase 5 run_training reads ctx.model_overrides. Phase 7 defines its independent CVContext with model_config, and Phase 9 assumes that context is already the generic runner input. The documents do not apply the owner handoff requiring inheritance and the model_config-to-model_overrides mapping. Following the consumer definition can fail at runtime or cause a second runner implementation to be created.

**Proposed resolution:** Make Phase 7 CVContext extend TrainingContext and specify the explicit compatibility mapping for model_config. Consume Phase 5 logits/history/extraction pinning rather than scheduling them as new implementations. Phase 9 should only supply variant overrides.

**Acceptance check:** Run a synthetic Phase 7 CV unit and a Phase 9 variant through the same Phase 5 runner, verifying effective model parameters, extraction pins, logits and learning-rate history.

### XR-04 — HIGH: Assistant worker calls an obsolete RAG opener signature

**Affected plans:** 11-04, 12-02, 14-02. **Status:** open.

**Evidence:** `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:262`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:66`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:411`.

The public retrieval opener is open_rag_index(settings, index_id=None, *, embedder=None). Phase 14 still passes indexes_dir, knowledge_dir, ollama_host and allow_synthetic directly. Those positional/keyword arguments are unsupported; real assistant jobs and the production-adapter fixture path cannot open their index.

**Proposed resolution:** Construct RetrievalSettings from the worker spec, including absolute directories and the single synthetic-corpus environment gate, then call open_rag_index(settings, index_id, embedder=...). Remove the instruction to add a separate allow_synthetic keyword.

**Acceptance check:** The Phase 14 production RetrieverAdapter must open an index built by Phase 11 through the Phase 12 wrapper; verify both normal operation and refusal when the synthetic switch is absent.

### XR-05 — HIGH: Poisoned evaluation enables the wrong generation gate

**Affected plans:** 11-04, 13-01, 13-04, 17-03. **Status:** open.

**Evidence:** `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:168`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:169`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:436`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:437`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:592`.

Phase 13 uses allow_synthetic only for synthetic model provenance and requires allow_fake_llm for fixture evidence, including evalfixture_ sources. Phase 17 claims allow_synthetic=True admits poisoned evidence. Its R3-P run therefore fails with TestDoubleRefusedError before generation, even though the index environment gate is set. The model-provenance and evidence gates are separate.

**Proposed resolution:** Keep the distinct Phase 13 gates and specify the fixture-evidence permission in the isolated R3-P worker. Assert a real provider, the pinned SHIP model results and evalfixture_-only synthetic evidence; permission to use fixtures must not permit FakeProvider results into a real report.

**Acceptance check:** An isolated R3-P run reaches the real provider with a fixture watermark; the identical input without the evidence permission fails. SHIP and the parent process retain their existing fixture refusals.

### XR-06 — HIGH: Pre-publication index verification contradicts the public opener

**Affected plans:** 11-04, 12-02, 18-01. **Status:** open.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:574`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:577`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:608`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:620`; `src/ai/wsi_ai/features/feature_store.py:187`.

The builder writes into a .tmp-* directory with status verifying, then runs the open_rag_index checks before publishing. Those checks require status completed and a directory name equal to index_id. No staging verification contract is defined, so literal reuse rejects every new build. The existing feature-cache reader also intentionally refuses unpublished/incomplete artifacts; weakening the public opener would remove a useful boundary.

**Proposed resolution:** Define a private staged-artifact validator with an explicit expected index ID and staging lifecycle. Share content/hash/schema checks with the public reader, but keep publication-state checks strict at the public boundary. Finish audits, write completed metadata and atomically publish only after staged validation succeeds.

**Acceptance check:** A valid new build passes staging audits and becomes publicly readable only after rename. Readers reject .tmp-* and verifying artifacts; crash injection before publication never exposes a completed index.

### XR-07 — HIGH: Real assistant persistence has no enforced dependency on the inference-version bump

**Affected plans:** 09-02, 13-01, 13-04, 14-02, 15-03. **Status:** open.

**Evidence:** `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:114`; `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md:647`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:768`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:378`; `.planning/phases/14-assistant-service-integration/14-CONTEXT.md:804`; `.planning/ROADMAP.md:66`; `src/ai/wsi_ai/inference/results.py:28`.

Phase 9 requires its 1.1.0 bump to land before real-model insights/answers/reports are persisted. The parallel knowledge track can reach Phase 13/14 through V0 and Phase 10 without 09-02, and Phase 14 insight creation checks slide freshness but specifies no pipeline-version gate. Existing inference IDs actually include INFERENCE_PIPELINE_VERSION, so the missing dependency affects persisted identities rather than just documentation.

**Proposed resolution:** Add an explicit 09-02 prerequisite to the real-persistence path, while allowing isolated synthetic development earlier. Define a stale/unsupported pipeline-version check before creating persisted assistant artifacts and apply it to cached and follow-up paths as appropriate.

**Acceptance check:** A parallel-track integration fixture with a real-provenance 1.0.0 inference cannot persist a production insight before the bump; a fresh 1.1.0 inference works. Synthetic early-development fixtures remain explicitly isolated.

### XR-08 — MEDIUM: The shared paths module has conflicting semantics and parallel owners

**Affected plans:** 05-04, 11-01, 12-01. **Status:** open.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:61`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:81`; `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:962`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:95`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:102`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:731`; `src/backend/app/core/config.py:30`.

Phase 5 rejects relative WSI_* directory values; Phase 11 accepts them relative to the repository and may create the same runtime/paths.py before Phase 5. Phase 11 also expects data_dir(), whereas Phase 5 names data_root()/raw_data_dir(). With the allowed parallel tracks and no hard ordering edge, a shared module can be overwritten or acquire different behavior depending on which plan lands first. The backend already has separate CWD-relative defaults, so the distinction needs an explicit adapter.

**Proposed resolution:** Specify one shared path API and one environment-value policy, then serialize creation/extension of runtime/paths.py or extract a common prerequisite. Keep backend compatibility explicit and document how KnowledgeSettings/ RetrievalSettings normalize values before calling shared helpers.

**Acceptance check:** Run parity fixtures for backend, CLI, knowledge and retrieval settings with unset, absolute and relative WSI_* values from two working directories; verify a single gpu.lock path and an unambiguous acceptance/refusal policy.

### XR-09 — MEDIUM: Committed benchmark IDs contradict the public-payload policy

**Affected plans:** 06-01, 07-01, 08-03. **Status:** open.

**Evidence:** `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:351`; `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:356`; `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md:371`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:59`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:352`.

Phase 6 requires forbid_internal_ids=True for committed benchmark/pilot JSON and tells Phase 7 assert_public_json to use it. Phase 8 explicitly sets False for its artifacts and requires slide_id/extraction_id in committed benchmark JSON. An artifact cannot satisfy both contracts; using the common helper fails publication, while disabling it silently changes the owning policy.

**Proposed resolution:** Choose the intended artifact policy explicitly. Prefer separating committed measurement summaries with role labels from git-ignored per-slide registries, or formally document a narrow permitted-ID exception in the owner contract and its consumers. Continue rejecting barcodes, UUIDs and filenames in either case.

**Acceptance check:** Run the exact Phase 7/8 benchmark payloads through the shared scanner and verify the agreed public schema passes while disallowed identifiers still fail.

### XR-10 — MEDIUM: Index verification ownership is duplicated across knowledge and retrieval

**Affected plans:** 11-04, 12-02, 14-02. **Status:** open.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:60`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:619`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:146`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:268`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:273`.

Phase 11 supplies the verified opener and error classes, explicitly owning Phase 12 checks 1–3 and 5–8. Phase 12 still assigns 5–8 to retrieval and defines the same public errors locally. This can produce two verification implementations and exception identities, with diverging fixture/digest behavior or exceptions not caught by the assistant adapter.

**Proposed resolution:** Update Phase 12 to delegate to the Phase 11 opener, re-export its exception classes and add only template compatibility plus Qdrant hydration. Retain intentional defense-in-depth checks only with a documented shared implementation.

**Acceptance check:** One corrupt-index/fixture/digest matrix must produce the same error class and reason through the knowledge opener, retrieval wrapper and assistant error mapping. A plain API import still loads no Qdrant.

### XR-11 — MEDIUM: Confidence formatting differs between generation, UI and PDF

**Affected plans:** 10-02, 13-04, 15-03, 17-03. **Status:** open.

**Evidence:** `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md:463`; `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md:447`; `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md:217`; `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md:494`.

For confidence 0.874, Phase 13 emits 0.87/0,87 while Phase 10/15 require 87.4%/87,4%. Phase 17 assumes the conflict is resolved upstream and tests one locale formatter. The same model output therefore has two representations and cannot satisfy the planned cross-surface parity check.

**Proposed resolution:** Adopt one display contract for code-owned confidence strings and share its case fixtures between the generation renderer, frontend and PDF. Keep the raw probability numeric in stored contracts; do not introduce a second source for calibration status.

**Acceptance check:** The same 0.874, 0, 1 and rounding-boundary inputs produce matching EN/VI confidence strings across insight, Screening and PDF, with Phase 17 C5 consuming the shared fixture.

### XR-12 — MEDIUM: Held-out evaluation remaps GPU-busy and missing-feature exit codes

**Affected plans:** 05-04, 07-02, 08-03, 09-03, 16-01. **Status:** open.

**Evidence:** `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md:884`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:183`; `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md:426`; `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md:306`; `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md:263`.

The shared CLI convention is 5=gpu_busy and 6=missing features. Phase 16 instead uses 75=gpu_busy and 5=missing test features. A caller following the shared convention can retry a deterministic missing-data failure as contention or fail to recognize actual GPU contention.

**Proposed resolution:** Align Phase 16 with the shared table, reserving 5 for gpu_busy and 6 for missing/misaligned features. Update its commands, tests, risk table and exit checklist together.

**Acceptance check:** A held lease returns exit 5; a missing test cache returns exit 6; both retain distinct machine-readable reason codes and neither silently switches to CPU.

### XR-13 — MEDIUM: Reproduction still uses the superseded corpus pin source and unresolved storage paths

**Affected plans:** 11-02, 11-04, 18-01. **Status:** open.

**Evidence:** `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:72`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:107`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:211`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:566`; `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md:291`; `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md:306`.

Phase 18 R05 says to re-hash raw documents against sources.yaml and leaves the raw-store variable/CLI unverified. Phase 11 now puts pins in sources.lock.yaml and provides WSI_KNOWLEDGE_DATA_DIR plus explicit raw_dirs/normalized_dir build inputs. Defaulting these in a clean clone can miss the real raw files; pointing the entire data root at the real store can write normalization output where reproduction promised read-only access.

**Proposed resolution:** Use the Phase 11 sources validate + sources verify commands and sources.lock.yaml. Specify the clean-clone environment and builder inputs: real pinned raw input only, temporary normalization/index output, cloned reviewed registry/lock, and no networked check.

**Acceptance check:** An offline reproduction with read-only raw inputs verifies pins and rebuilds the expected index ID while all generated files and active.json remain in temporary locations.

### XR-14 — MEDIUM: Alias ambiguity exceptions contradict the canonical collision rule

**Affected plans:** 11-01, 11-03, 12-01. **Status:** open.

**Evidence:** `.planning/research/SUMMARY.md:195`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:173`; `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md:178`; `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md:176`.

Canonical R-31 says per-language, cross-language and stripped-key collisions fail the build. Both phase contexts introduce an ambiguous_ok exception that links every candidate. The contexts agree with each other but relax their stated authority, so the planner has no single source of truth for ambiguous query expansion.

**Proposed resolution:** Follow R-31 by removing the exception, or record an explicit amendment to the canonical decision before planning it. Do not let the exception enter implementation merely because two consumer documents repeat it.

**Acceptance check:** Pin the chosen policy with a two-node collision fixture in each collision category and assert the same outcome at KG compilation and retrieval opening/linking.

## Strengths and resolved leads

- Phase 4 explicitly preserves existing extraction identities while bounding MPP tolerance and explains why the README exception needs directory re-inclusion (04-CONTEXT.md:51, :90).
- Feature alignment checks build on real row-index validation rather than a new unverified cache convention (`src/ai/wsi_ai/features/feature_store.py:204`; 08-CONTEXT.md:307).
- Model provenance strings are sourced from the existing checkpoint contract (`src/ai/wsi_ai/models/checkpoint.py:45`), and synthetic evidence is separately marked (13-CONTEXT.md:165).
- The V4 model ID already matches in Phases 9, 17 and 18. The old spelling in 18-CONTEXT.md:64 is explicitly forbidden, so a bare grep hit is not a fresh defect.
- Model-card 1.0 → 1.1 → 1.2 is an explicit extension chain (07-CONTEXT.md:521; 09-CONTEXT.md:455; 16-CONTEXT.md:315); it is not by itself an incompatible schema change.
- Phase 11 explicitly permits absolute temporary directories (11-CONTEXT.md:98), and refusal of evalfixture_ “everywhere” at :627 applies to activation. It does not prove that the poisoned index opener always refuses fixtures.

## Open decisions and limits

The Phase 15 offline-Q&A disabled state is explicitly a UX choice (15-CONTEXT.md:194), despite the backend serving router answers offline (14-CONTEXT.md:397). It is recorded as a trade-off, not counted as an accidental contradiction. Existing Q-A..Q-J human decisions remain unchanged; this review does not reopen their defaults or claim approvals.

No production code, CONTEXT.md contract or canonical decision was changed. Existing review-issue files are retained because findings have not been resolved. No runtime suites were run: this change records review evidence and status only. GSD health and review-artifact integrity checks are the relevant validation.
