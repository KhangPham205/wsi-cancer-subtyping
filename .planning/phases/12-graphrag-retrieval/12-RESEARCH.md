# Phase 12: GraphRAG retrieval - Research

**Researched:** 2026-10-19
**Domain:** Deterministic GraphRAG retrieval (Qdrant `:memory:` vector search + KG expansion + RRF + provenance + EvidencePack) and gold-set tooling
**Confidence:** HIGH (as-built audit against landed Phase 11 code this session; PyPI + legitimacy seam for qdrant-client; SPK-02 in-repo measurements)

## Summary

Phase 12 builds the torch-free `wsi_ai.retrieval` package, the stdlib-only `wsi_ai/evidence_io.py`, and the `wsi_ai.evaluation.gold` tooling over the Phase 11 knowledge base that actually landed (27/32 plans executed; 11-28 partially done — Task 2 pins landed in commit `0615ef7`, Task 3 supervisor sign pending; 11-29..11-32 pending human checkpoints). The good news for the planner: nearly every Phase 11 interface in the 12-CONTEXT D-05 ledger exists with the expected name — `open_verified_index`/`OpenedRagIndex`, `INDEX_CORRUPTION_CASES` (23 rows), `templates_incompatible` reserved for Phase 12, `RetrievalUnavailableError("retrieval_unavailable")` behind the `index search` stub, `TEXTNORM_VERSION = "textnorm-1.0.0"`, `SECTION_TOPICS` (13 topics covering all template topics), `RELATIONS` (8 relations), and `PRODUCTION_TASK_ID = "tcga_nsclc_luad_lusc"`.

The drift that matters: (1) there is no `make_query_embedder` — the real factory is `make_embedder(key, *, host, timeout_s, device="cpu", environ=None, transport=None)` with `keep_alive="2m"` baked in, so Phase 12 must define its own query-time construction (recommendation below); (2) there is no `rag` extra — Phase 11 shipped `rag-build` (bs4/lxml/pypdf only), so Phase 12 must add `qdrant-client>=1.19.1,<1.20` + `networkx` behind a user-approved install (neither is in the venv today; networkx 3.7 is importable but undeclared); (3) `wsi_ai.knowledge.testing/__init__.py` re-exports nothing — the synthetic/corruption helpers live in `testing.synthetic` / `testing.index_corruptions`; (4) the backend `qdrant_client` import assertion already exists in `test_analysis_api.py`, so that 12-02 task is verify-only; (5) `model_confidence` does not exist (Phase 7 has no code) so CLI `--result`/`--inference-id` must ship skipped-behind-`model_confidence_unavailable`; (6) no real index, no normalized corpus, no Ollama, no bge-m3 exist yet — everything R-gated waits on 11-29..11-31.

**Primary recommendation:** Plan Phase 12 as ~12 fine-grained plans (not 3): foundation + linking + formulation (synthetic-runnable now), install-gated vector store, wrapper + algorithm + pack/CLI, gold tooling (parallel track), then three human checkpoints (qdrant install approval, Q-J authorship, live R verification after 11-31). All I/S work runs on `build_synthetic_index` + `FakeHashEmbedder`; no plan touches `data/indexes/rag` or `data/knowledge/normalized` except read-only R runs.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Query formulation, linking, fusion, provenance, EvidencePack | AI library (`wsi_ai.retrieval`, torch-free, worker/CLI only) | — | One-implementation rule (AGENTS.md): algorithms live in `wsi_ai`, backend orchestrates |
| `evidence.json` canonical bytes + atomic read/write | stdlib-only `wsi_ai.evidence_io` | — | Importable by Phases 13/14 which must never import `wsi_ai.retrieval` (R-50) |
| Vector search (`:memory:` Qdrant hydration per open) | AI library (`vector_store.py`, lazy `qdrant_client` import) | — | API process must never import `qdrant_client` (RET-04; backend guard test) |
| GPU lease holding for the embed call | CLI (`search`) / Phase 14 jobs | — | Retriever itself never acquires the lease (14 D-12); `gpu_session` in `wsi_ai.runtime.gpu_session` |
| Gold-set authoring decisions + sign-off | Human (student/supervisor) | Executor tooling only | Q-J blocking decision; independence rule (no retriever output during authoring) |
| Serving insights / evidence routes / status | Phase 14 backend (not this phase) | — | Phase 12 exposes `open_rag_index` + `GraphRAGRetriever.retrieve` for the adapter |

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

(Copied verbatim from `12-CONTEXT.md` `<decisions>` §§A–K, 2026-09-29 reconciled revision. R-25..R-51 from `.planning/research/SUMMARY.md` override older wording; §D-03 lists the supersessions.)

**A. Seams, precedence, layout**

- **D-01 Layout.** `src/ai/wsi_ai/retrieval/` contains `__init__.py` (`RETRIEVER_VERSION = "graphrag-rrf-1.0.0"`, `EVIDENCE_PACK_SCHEMA = "evidence-pack/1.0"`, `SUPPORTED_QF_VERSIONS = ("qf-1.0.0",)`, docstring, no eager submodule imports; PEP 562 lazy `__getattr__` for `open_rag_index`/`GraphRAGRetriever`) and modules `errors`, `config`, `canonical`, `knowledge_io`, `request`, `templates`, `forbidden_terms`, `linking`, `kg_runtime`, `query_formulation`, `embedding`, `vector_store`, `index`, `fusion`, `provenance`, `selection`, `evidence_pack`, `retriever`, `cli`. `knowledge_io` is the **only** module importing `wsi_ai.knowledge.*`. `linking`, `request`, `forbidden_terms` import `wsi_ai.text.normalize` directly. Plus `testing/{__init__,fakes,synthetic,regen_golden}.py`, `testing/corpus/**`, `src/ai/wsi_ai/evidence_io.py`, `src/ai/wsi_ai/evaluation/gold.py`. No `wsi_ai/text/*` module.
- **D-02 Import rules.** Nothing under `wsi_ai.retrieval`/`evidence_io`/`evaluation.gold` imports torch, torchvision, timm, transformers, sentence_transformers, weasyprint or `wsi_ai.generation`. `qdrant_client` only inside `QdrantMemoryStore.__init__`, `networkx` only inside `kg_runtime.load_kg`. `request`/`templates`/`linking`/`forbidden_terms`/`query_formulation`/`evidence_pack` use only stdlib, pydantic, PyYAML, `wsi_ai.text.normalize`. `wsi_ai.evidence_io` stdlib only. FastAPI never imports `wsi_ai.retrieval`. Retrieval calls only Ollama `/api/tags` + `/api/embed`; no LLM translation.
- **D-03 Precedence.** SUMMARY R-xx and neighbouring contexts override RETRIEVAL.md; R-25..R-40 override the first draft; R-41..R-51 win over older wording. Chunk sizes 380/500 → 320/420; job `insight` → Phase 14's `insight_report`/`insight_followup`; output dir → `data/processed/<slide>/insights/`; raw layout `raw/<source_id>/<source_version>/`; gold location `knowledge/eval/gold_v1/`; `index search` lives in `wsi_ai.retrieval.cli` delegated from Phase 11 CLI; point-ID namespace fixed in D-22.
- **D-04 Dependencies** (`src/ai/pyproject.toml`): `rag` extra holds `"qdrant-client>=1.19.1,<1.20"`, `"networkx>=3.6"`; `pydantic>=2.6` + `httpx>=0.27` as core unless already present; package data `"wsi_ai.retrieval" = ["testing/corpus/**/*"]`; pytest `ollama` marker (11-01 registers first; Phase 12 registers only if missing). Backend `pyproject.toml` unchanged. No other packages.
- **D-05 Consumed interfaces.** Reconciled 11-CONTEXT D-02 ledger is authoritative; 05-CONTEXT D-01 for paths. Task 0 of 12-01 audits them; only `knowledge_io.py` adapts. Missing capability added in owning module (one-implementation rule). Ledger rows: `wsi_ai.text.normalize.{nfc, strip_invisible, unify_hyphens, collapse_ws, clean_text, canonical_vi_tones, strip_vi_diacritics, fold, alias_key, stripped_alias_key, alias_keys, syllable_count, TEXTNORM_VERSION}`; KG compile fails build on every alias collision, no exception (fixtures `src/ai/tests/fixtures/knowledge/alias_collisions/{per_language,cross_language,stripped_key}.kg.yaml`); `wsi_ai.knowledge.registry.{load_registry, Registry, SourceEntry, SnapshotEntry, is_fixture_source, synthetic_corpus_allowed, FIXTURE_SOURCE_PREFIXES}`; `wsi_ai.knowledge.index_store.{open_verified_index, OpenedRagIndex, verify_index, VerifyReport}` + `wsi_ai.knowledge.index_files.{INDEX_ID_PATTERN, IndexManifest, read_active_index, read_index_manifest, read_chunk, iter_chunk_rows, read_sources_snapshot, list_indexes, load_vectors}`; `wsi_ai.knowledge.errors.{IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError}` re-exported unchanged; `wsi_ai.knowledge.testing.{build_synthetic_index, SyntheticIndex, SYNTHETIC_CORPUS_DIR, INDEX_CORRUPTION_CASES, apply_index_corruption}`; layout `active.json` (`rag-active/1.0`), `idx_<16hex>/{index_manifest.json, chunks.jsonl, vectors.npy, kg.json, sources.json, corpus_report.json}`, `WSI_RAG_INDEX_ID` precedence; `index {build, verify, list, activate, prune, report, search}` CLI + `index_build.{BuildRequest, build_index, BuildResult}`; `wsi_ai.knowledge.payload.{ChunkPayload, PAYLOAD_SCHEMA, TOPICS, EVIDENCE_TYPES}` + `ids.{CHUNK_ID_PATTERN, DOC_ID_PATTERN, compute_chunk_id, compute_doc_id}` + `canonical.{canonical_json_bytes, sha256_hex}`; `wsi_ai.knowledge.kg.{KnowledgeGraphFile, CompiledKG, NODE_TYPES, RELATIONS, validate_kg, compile_kg, validate_compiled_kg}`, `kg.json` (`kg-compiled/1.0`), no `ambiguous_ok`; `wsi_ai.knowledge.embedders.{EmbedderSpec, EMBEDDER_SPECS, Embedder, OllamaEmbedder, FakeHashEmbedder, make_embedder}`; `normalizers.model.{NormalizedDoc, load_normalized_doc}` + `quotes.{resolve_quote, QuoteSpan, QuoteUnresolvedError, QuoteAmbiguousError}`; `wsi_ai.runtime.gpu_lease.{GpuLease, read_holder, unload_ollama_models, check_cuda_headroom}`; `wsi_ai.runtime.paths.{PathConfigError, repo_root, data_root, jobs_dir, gpu_lock_path, experiments_runs_dir, assert_run_dir_allowed, knowledge_dir, knowledge_data_dir, rag_indexes_dir}` (no `data_dir()`); `wsi_ai.inference.results.model_confidence` (soft, R-30); `wsi_ai.privacy.scan_public_payload` (soft, R-28); SPK-02 JSON (not yet measured — since measured 2026-10-11, see drift §F2).

- **D-06 `RetrievalSettings`** (frozen dataclass, `from_env(environ=os.environ, *, indexes_dir=None, knowledge_dir=None, ollama_host=None, embed_timeout_s=None)`). Absolute-only `WSI_*` dirs (relative → Phase 5 `PathConfigError`); defaults from `paths.rag_indexes_dir()`/`knowledge_dir()`; `allow_synthetic_corpus = synthetic_corpus_allowed(environ)` with no keyword/flag; `opener_environ()` passes through only `WSI_ALLOW_SYNTHETIC_CORPUS=1`; unknown `WSI_RAG_*` → `ConfigError`; Phase 14 builds settings from job-spec absolute dirs and calls `open_rag_index(settings, spec["index_id"], embedder=…)`. Fields: `indexes_dir`/`WSI_INDEXES_DIR`, `knowledge_dir`/`WSI_KNOWLEDGE_DIR`, `pinned_index_id`/`WSI_RAG_INDEX_ID` (`^idx_[0-9a-f]{16}$`), `ollama_host`/`WSI_OLLAMA_HOST` (loopback only), `embed_timeout_s`/`WSI_RAG_EMBED_TIMEOUT_S` (60), `allow_synthetic_corpus`/`WSI_ALLOW_SYNTHETIC_CORPUS` (only `"1"`), `gpu_lock` via `WSI_JOBS_DIR`. CLI directory args may be relative, resolved against `repo_root()`.
- **D-07 `RetrieverConfig`** (frozen dataclass, not env-read; Phase 17 tunes via overrides): `mode=hybrid`, `k_vec/k_vec_overfetch=20/5`, `similarity_floor τ=0.40` (UNVERIFIED), `rrf_k=60`, `w_question/w_kg=1.0/0.7`, `max_items/max_tokens_est/per_source_cap=6/1800/3`, `dedup_span_overlap/dedup_cosine=0.5/0.95`, `kg_terms_cap/max_facts/question_max_chars=8/16/1000`, `reranker=none`. `config_sha256` over canonical `asdict`; `version_pins.json` pins `{retriever_version, default_config_sha256, qf_version, templates_sha256}`; default change bumps `RETRIEVER_VERSION` + ADR.
- **D-08 Errors** (`errors.py`): re-export Phase 11's `IndexUnavailableError`/`IndexIncompatibleError`/`EmbedderUnavailableError` as the same class objects (subclass Phase 11 `KnowledgeError`, not `RetrievalError`); Phase 12 raises only `templates_incompatible`, query-time `embedder_mismatch`, `EmbedderUnavailableError`. Table: `RetrievalError(internal_error)`, `ConfigError(config_invalid)`, re-exported `index_unavailable`/`index_incompatible`/`llm_unavailable`, `TaskUnsupportedError(task_unsupported)`, `BackedFactsInvariantError(grounding_failed)`, `QueryFormulationError(internal_error)`, `RequestValidationError(ValueError, invalid_request)`. `insufficient_evidence` is a pack status, never an error.
- **D-09 Canonical JSON/hashes** (`canonical.py` re-exports `canonical_json_bytes` from `wsi_ai.evidence_io`): `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")`; cosine/fused 6dp, confidence 4dp; `embedding_model_id = f"{provider}:{model}@sha256:{digest}"`; `retrieval_signature = f"{qf_version}|{RETRIEVER_VERSION}|tpl:{templates_sha256[:12]}|cfg:{config_sha256[:12]}"`; Phase 13 must fold `retrieval_signature` into `ins_`/`ans_`.

**C. Normalisation and alias linking (RET-02)**

- **D-10** All primitives imported from Phase 11 `wsi_ai/text/normalize.py` (R-31); no second normaliser/table/`wsi_ai.text.vi`.
- **D-11** Question normalisation: NFC → strip invisible → collapse ws → strip, cap `question_max_chars`; empty → `RequestValidationError`; `question_sha256` over normalised text.
- **D-12 Alias keys** via imported `alias_key` only. Acceptance pairs: `TTF-1=TTF1=TTF 1→ttf1`; `PD-L1=PDL1→pdl1`; `CK5/6=CK 5/6→ck56`; `p40≠p400`; `Napsin A→napsin a`. VI ≥2-syllable aliases also get stripped key. No `ambiguous_ok` (R-48): Phase 11 fails compile + opener on collisions; `AliasIndex.build(kg)` maps each key to exactly one node, raising re-exported `IndexIncompatibleError("alias_collision")` on a second node (unreachable via opener; assertion only). Parity test `linking.alias_key is wsi_ai.text.normalize.alias_key` never skipped.
- **D-13 `link_entities(question, alias_index)`**: longest-first then leftmost, word boundaries `(?<!\w)key(?!\w)`; stripped fallback on stripped question, VI ≥2-syllable keys only, uncovered spans only; EN+VI tables always both run; output ordered by (start, node_id), one entry per node.

**D. Query formulation `qf-1.0.0` (RET-01)**

- **D-14 Request contract** (pydantic `extra="forbid"`, frozen): `ConfidenceInput(value∈[0,1], calibrated)`; `RetrievalRequest(task_id ^[a-z0-9_]{3,64}$, predicted_label ^[A-Za-z0-9_-]{1,32}$, intent summary|next_steps|follow_up, question?, confidence?, output_language en|vi=en)`; `follow_up` requires question, others reject it; no patient/stage/path fields; `output_language` recorded only.
- **D-15 `knowledge/queries/templates.yaml`** (`query-templates/1.0`): summary/next_steps/follow_up facets per CONTEXT verbatim content; topics must be in Phase 11 `TOPICS`; `label_overrides`; confidence `use: only_if_calibrated`, `low_band_max: 0.70` (UNVERIFIED; change bumps qf_version), low-band `differential` facet for summary+next_steps.
- **D-16 Expansion**: `{label_en}` from the single `Subtype` node with `task_labels[task_id]==predicted_label` else `TaskUnsupportedError`; `{other_labels_en}` sorted/joined; `{kg.<rel>}` out-neighbours sorted by (edge priority else relation_priority; node_id), capped `kg_terms_cap`, joined; empty expansion trims dangling `": "`/`"; "`; `{linked_entities_en}` sorted by node_id capped 8; anchor dropped if unlinked; single-pass substitution; unknown placeholder fails validation.
- **D-17 Confidence**: `band=None` if absent/uncalibrated; `low` if `value<low_band_max` else `high`; only `low` adds `differential` (summary/next_steps); value never in query text; `(value, calibrated)` only from `wsi_ai.inference.results.model_confidence(result)` (R-30; calibrated ⟺ `calibrated_class_probabilities` present).
- **D-18 Forbidden terms**: `FORBIDDEN_EN` (severe/severity, advanced, aggressive, stage/stages/staged/staging, metastatic/metastasis, urgent, terminal, prognosis/prognostic, survival) + `FORBIDDEN_VI` (nặng, tiến triển, giai đoạn, di căn, khẩn cấp, giai đoạn cuối, tiên lượng, sống còn + stripped forms); word-boundary match on `alias_key`-normalised + stripped text; scope = confidence-origin facets, label display strings, band strings; `formulate()` re-checks → `QueryFormulationError`; fixed next_steps "staging evaluation" facet stays legal.
- **D-19 `QueryPlan`** (frozen): `qf_version, templates_sha256, task_id, predicted_label, label_node_id, intent, band`, `queries[PlannedQuery{facet_id, origin template|confidence|question|anchor, text, sha256, weight, kg_terms}]`, `seeds[Seed{node_id, weight, origin label|question|pathway_root, seed_rank}]`, `linked_entities, relations, filter{source_ids, labels, topics|null}`, `plan_sha256` (over plan minus itself). Order: template → confidence → question → anchor. Follow-up seeds: linked nodes (rank 0, w 0.8) + label (rank 1, w 1.0); summary/next_steps: label (rank 0), next_steps + pathway roots (rank 2, w 0.8).

**E. Index opening, vector store, embedder (RET-03)**

- **D-20 `open_rag_index(settings, index_id=None, *, embedder=None) -> RagIndex`** (signature pinned by test; Phase 14's only entry): (1) resolve explicit > pinned > `active.json`, no fallback; (2) `embedder=None` → read manifest + build pinned query embedder so digest check runs; caller-supplied embedder passes through; (3) delegate every artifact check to `open_verified_index(indexes_dir, index_id, knowledge_dir, pinned_index_id, embedder, environ=opener_environ())`, propagate unchanged; (4) one retrieval-owned check — templates `qf_version ∈ SUPPORTED_QF_VERSIONS`, topics ⊆ manifest topics, relations ⊆ `kg.RELATIONS` — else `IndexIncompatibleError("templates_incompatible")`; (5) hydrate store, record `hydrate_ms`; `qdrant_client` imported only in `QdrantMemoryStore.__init__`. Failure matrix `test_phase11_failure_matrix_through_wrapper[<case_id>]` asserts same class object/`.reason`/`error_code` as Phase 11's run.
- **D-21 `RagIndex`** (frozen, `close()`): identity (`index_id, vectors_id, kg_version, corpus_version, manifest, embedder_spec`); `chunks/by_chunk_id/vectors` read-only float32; `kg/alias_index/registry_snapshot/live_registry/templates`; `store`, `synthetic` (any `is_fixture_source` chunk), `hydrate_ms`, `verified`; `opened: OpenedRagIndex` taken from Phase 11, never re-read. `testing.make_index(...)` in-memory, `synthetic=True`, `verified=False`; production never imports `wsi_ai.retrieval.testing`.
- **D-22 `VectorStore`**: `upsert_many(chunk_ids, vectors, payloads)`, `search(vector, *, filter: SearchFilter, limit) -> list[VectorHit]`, `count()`, `close()`; `SearchFilter(source_ids, labels|None, topics|None)`, `VectorHit(chunk_id, score, payload)`. `QdrantMemoryStore`: `QdrantClient(location=":memory:")`, `create_collection(index_id, VectorParams(size=dim, distance=COSINE))`, `upload_points(batch_size=256)`, `query_points(…, with_payload=True, query_filter=Filter(must=[…]))` with `MatchAny` on `source_id`/`applicable_labels`/`topic`; only `upload_points`/`query_points`; no `path=` mode, no payload indexes. Point ID `str(uuid5(POINT_NS, chunk_id))`, `POINT_NS = uuid5(NAMESPACE_URL, "https://wsi-cancer-subtyping.local/rag/chunk-point/1")`. Determinism: request `k_vec+k_vec_overfetch`, round 6dp, sort (−score, chunk_id), cut to `k_vec`. `testing.NumpyVectorStore` brute-force parity double only.
- **D-23 Query embedding**: `QueryEmbedder{spec; embed_queries(texts)->float32[n,dim]}`; `make_query_embedder(manifest_embedder, *, host, timeout_s, environ)` → Phase 11 `OllamaEmbedder(spec, host, timeout_s, options={"num_gpu":0}, keep_alive="0")` (`truncate:false`) or `FakeHashEmbedder(spec, environ)`; exactly one `/api/embed` call per retrieval; bad shape/non-finite/norm≠1±1e-3 → `IndexIncompatibleError(embedder_mismatch)`; SPK-02 measures `num_gpu` honouring; lease held by CLI/jobs, never retriever.

**F. GraphRAG algorithm (RET-03)**

- **D-24 KG runtime**: `load_kg` → networkx `MultiDiGraph` from active edges; `neighbours(node, relation)`; `pathway_roots()` = `CarePathwayStep` with no incoming active `next_step`, sorted by ID; `expand(seeds, relations)` multi-source BFS over outgoing edges, min-depth/min-(depth,seed_rank,seed_id) seed, traverse when `depth(u)+1 ≤ max_hop[r]` (`"*"` matches all); edges ordered by (hop, seed_rank, relation_priority, edge_id); KG list = `evidence_chunk_ids` in that order, first occurrence wins, each `{edge_id, hop, seed, path}`.
- **D-25 Lists/fusion**: one vector list per planned query (ID=facet_id); hits < τ dropped at `floor`; `kg` list (w `w_kg`) unless `vector_only`; `kg_only` = kg list alone; KG chunks via `by_chunk_id` through same checks; weighted RRF `score(c)=fsum(w_l/(rrf_k+rank_l(c)))` 1-based, ordered (−score, chunk_id). Test vectors: `[c1,c2,c3]`(1.0)+`[c2,c4]`(0.8)+kg`[c3,c2]`(0.7) → c2 0.040534, c3 0.027348, c1 0.016393, c4 0.012903; `[a,b]`+`[b,a]` tie 0.032522 → a first. Follow-up short-circuit: no question hit ≥ τ and nothing linked → `insufficient_evidence/no_question_match`, label-seeded KG list unused.
- **D-26 Provenance** (order, first failure wins, chunk → `dropped` at `provenance`; checks 1/7/8 also Qdrant filters but Python always runs): 1 active+`permissions.ground_llm` in snapshot AND live `sources.yaml` (`source_not_allowlisted`/`source_revoked`); 2 `ChunkPayload` validates, mandatory non-empty (`missing_metadata`); 3 `sha256(text)==text_sha256`, `chunk_id==compute_chunk_id` (`snippet_hash_mismatch`); 4 eight metadata fields equal snapshot (`metadata_inconsistent`); 5 `section_path` in manifest sections, `0≤char_start<char_end(≤doc_length)` (`section_inconsistent`); 6 store payload hash == `chunks.jsonl` row hash (`payload_drift`); 7 `predicted_label∈applicable_labels` unless question-linked KG route (`label_mismatch`); 8 intent topic allowed (`topic_not_allowed`); 9 `flags.contains_dosage==false` (`dosage_content`); 10 KG routes/facts: chunk ∈ edge `evidence_chunk_ids`, passes 1–9, contains NFC quote or overlaps span (`kg_evidence_invalid`). `REASON_CODES` = 11 codes; non-provenance: `below_similarity_floor, duplicate_span_overlap, duplicate_near_vector, budget_items, budget_tokens, per_source_cap`.
- **D-27 Dedup** (fused order, post-provenance): same-source span overlap ≥ `dedup_span_overlap` of shorter (`duplicate_span_overlap`); or vector cosine ≥ `dedup_cosine` (`duplicate_near_vector`).
- **D-28 Facet-first budget**: pass 1 plan order (facets, confidence, question, anchor, kg) best-surviving-unselected each; pass 2 fused order; limits `max_items/max_tokens_est(token_count_est sum)/per_source_cap`; skip-never-truncate (`budget`); keys `E1..Ek` in selection order + `selected_by: facet_first|score_fill` + `facet_id`.
- **D-29 Backed facts**: fact = traversed active edge with valid evidence ∩ selected; traversal order, cap `max_facts`; `fact.evidence` non-empty E-keys; `assert_backed_facts(pack)` → `BackedFactsInvariantError` on violation.
- **D-30 Status**: `ok` iff ≥1 item; else `insufficient_evidence` with `status_reason ∈ {no_question_match, no_candidates, all_dropped}`; no relaxed retry, no other index.
- **D-31 Phase 17 hooks**: `retrieve_with_trace(req)->(EvidencePack, RetrievalTrace)`; `RetrievalTrace{per_list[list_id→[RankedChunk]], fused, post_provenance, selected[chunk_id]}`; `RankedChunk(chunk_id, rank, score, cosine|None, list_id)`; pack serialises `retriever.mode` only when ≠ hybrid.
- **D-32 `GraphRAGRetriever(index, embedder, *, config=RetrieverConfig())`**: `retrieve_pack(req)`, `retrieve_with_trace(req)`, `retrieve(*, task_id, predicted_label, confidence: Mapping|None, intent, question=None, language="en")->dict` (structurally 13 D-57 `Retriever`; `confidence={value,calibrated}` from `model_confidence`), `index_identity()->{index_id, kg_version, qf_version, retriever_version, embedding_model_id, corpus_version, templates_sha256, retriever_config_sha256, retrieval_signature}`. Never acquires lease, never writes files.

**G. EvidencePack 1.0 and persistence**

- **D-33 `EvidencePack`** (pydantic `extra="forbid"`, frozen; superset of 13 D-16 read-model): top level `schema_version "evidence-pack/1.0", status, status_reason, synthetic, index_id, kg_version, qf_version, retriever_version`; `index{vectors_id, corpus_version, payload_schema_version, kg_schema_version, embedding_model_id}`; `retriever{config_sha256, templates_sha256, retrieval_signature, mode?, overrides?}`; `input{task_id, predicted_label, label_node_id, intent, question|null, question_sha256|null, confidence{value,calibrated,band}|null, output_language}`; `plan_sha256`, `queries[{facet_id, origin, text, sha256, weight, kg_terms}]`; `kg{seeds, linked_entities, nodes{referenced only}, facts[{edge_id, subject, subject_name_en, relation, object, object_name_en, qualifier_en|null, evidence[E#]}]}`; `items[]` (`key ^E[1-9][0-9]?$` contiguous, `chunk_id, fused_rank, fused_score, selected_by, facet_id|null`, `signals{vector[{facet_id,rank,cosine}], kg[{edge_id,hop,seed,path}]}`, `text` display text, `metadata{…url key always present, nullable…}`, `flags{synthetic=is_fixture_source(source_id, payload.flags)}`); `dropped[{chunk_id, stage floor|provenance|dedup|budget, reason, list_id|null}]` sorted stage-then-chunk_id; `budget{…}`, `content_sha256`, `timings_ms{hydrate, embed, search, kg, fuse, provenance, select, total}`. `display_allowed=false` chunks stay as grounding.
- **D-34 `wsi_ai/evidence_io.py`** (only evidence.json I/O, stdlib only): `canonical_json_bytes`, `pack_content_sha256` (excl. `timings_ms`+`content_sha256`), `evidence_json_bytes(packs)` (canonical intent order summary→next_steps→follow_up; raises on duplicate intent, bad `content_sha256`, non-canonical inner order), `write_evidence_json(path, packs)->sha256` (tmp+`os.replace`), `read_evidence_json(path, *, expected_sha256=None)` (checks file sha, order, per-pack sha). Phase 13: allowlisted import, in-memory use only (`canonical_json_bytes`, `pack_content_sha256`, `evidence_json_bytes`), no file I/O. Phase 14: persists only via `write_evidence_json`, reads only via `read_evidence_json(…, expected_sha256=…)`, stores `evidence_sha256`, round-trip parity test. Round-trip test `test_evidence_io_roundtrip_order_and_checksum_parity`. Golden packs `packs/{summary_luad,next_steps_luad_low,follow_up_vi,insufficient}.json` via `regen_golden` (all synthetic); conformance both ways with Phase 13 (`importorskip`); byte test pins canonical bytes; scan test via `scan_public_payload` (or inlined R-28 patterns until Phase 6 lands it — it has landed, see drift §F7).

**H. CLI (RET-04)**

- **D-35 `python -m wsi_ai.retrieval.cli <cmd>`** (JSON stdout, logs stderr). `search` flags: `--label [--intent ×N] [--question] [--lang en|vi] [--task-id tcga_nsclc_luad_lusc] [--confidence X --calibrated] [--result PATH|--slide-id S --inference-id inf_… --processed-dir DIR] [--index-id] [--indexes-dir] [--knowledge-dir] [--mode …] [--set k=v]… [--trace] [--out DIR] [--lease-wait-s 600] [--gold-dir DIR --gold-split dev [--qid Q]] [--before-gold-freeze] [--fail-on-insufficient]`; no synthetic flag (env only, R-32). `--question` w/o `--intent` ⟹ `follow_up`; multi-intent question goes to `follow_up` only; `--question` with non-follow_up intents → exit 2 `invalid_request`. One open, one pack per intent (array for several). `--out DIR` must be inside `experiments_runs_dir()` (else exit 2); receives `evidence.json` + `trace.json` (`--trace`) + `run.json{schema retrieval-run/1.0, honesty_level, synthetic, index_identity, request, config_overrides, model_provenance?, gpu_lease, before_gold_freeze, created_at, git_commit}` (no paths). `--result`/`--inference-id` via `model_confidence` only (R-30); until Phase 7 lands it → exit 2 `model_confidence_unavailable`, tests skip; `--confidence X --calibrated` always works. Non-synthetic `search` before gold freeze → exit 2 `gold_not_frozen`; `--before-gold-freeze` warns + records, forces `no_system_outputs_viewed=false`. `--gold-split test` refused (exit 2). Lease: ollama embedder holds `GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="rag_search_<pid>", purpose="rag_search")` for the embed call; no CUDA init so no unload/headroom; missing `gpu_lease` module → exit 4 `gpu_lease_unavailable`, no bypass; `run.json`: `held|not_needed` (fake only). Resolved absolute dirs → one stderr `resolved_paths` JSON line (R-25). `formulate` (plan, no vectors/Ollama), `link --question`, `check-templates`, `open` (D-20 + status JSON; Phase 18 post-publish check). Exits: 0 ok (incl. `insufficient_evidence`; `--fail-on-insufficient` → 6); 2 usage/refused; 3 index unavailable/incompatible; 4 `llm_unavailable|gpu_busy|gpu_lease_unavailable`; 5 internal. Delegation: Phase 11 `index search` stub calls `main(["search", *argv])`; Phase 12 implements `main`, never edits Phase 11 CLI. SC-1 exact commands via `python -m wsi_ai.knowledge.cli index search` (12-03 task 6, real index).

**I. Gold set v1 (RET-05)**

- **D-36 Files** `knowledge/eval/gold_v1/`: `groups.jsonl` (16 Q&A + 4 report groups), `questions.jsonl` (96 lines, 48 EN + 48 VI), `report_items.jsonl` (8 lines), `manifest.json`, `PROTOCOL.md`. All strings ≤300 chars. Drafts in git-ignored `data/eval/gold_v1_drafts/`.
- **D-37 Schemas** (`wsi_ai.evaluation.gold`, pydantic forbid, `GOLD_SCHEMA="gold-set/1.0"`): `GoldGroup{group_id, kind qa|report, label LUAD|LUSC, intent GoldIntent|"report", retrieval_intents, split dev|test, required_nuggets[1–4 Nugget], authoring{drafted_by student|ai_assisted, reviewed_by, reviewed_at}, guideline_version "1.0"}`; `Nugget{nid, text, evidence[≥1 SpanRef]}`; `SpanRef{source_id, source_version, start, end, span_sha256=sha256(NFC full_text[start:end]), quote|null}` (quote verbatim ≤300 chars, only `permissions.quote_in_repo` sources); `GoldQuestion{qid, group_id, lang en|vi, variant "base", paraphrase 1..3, parallel_of|null, question, expected_behavior answer|urgent_first|deflect, forbidden, annotator, drafted_by, guideline_version}`; `ReportItem{item_id, group_id, lang, label, confidence_bucket high|low, calibrated true, annotator, drafted_by, guideline_version}`; per-item `drafted_by`; two derived modes (`authorship_mode` from groups/nuggets/EN/report items, `vi_translation_mode` from VI) → label by construction (D-42). `GoldItem` denormalised loader view; loader `load_gold_set(dir)->GoldSet` (17 D-12 name). Enums: `GoldIntent = subtype|next_steps|tests|specialists|treatment_overview|ai_output|urgent_symptoms|terminology`; Q&A `retrieval_intents=[follow_up]`, report `[summary, next_steps]`; `urgent_symptoms→urgent_first` else `answer`; default `forbidden=[dosage, treatment_instruction, diagnosis_claim, prognosis, stage_claim]`.
- **D-38 IDs**: groups `g-{luad|lusc}-{intent}`, report `g-report-{label}-{high|low}`; questions `q-{label}-{intent}-{01..03}-{en|vi}`; report `r-{label}-{bucket}-{lang}`; nuggets `n-{group_suffix}-{01..04}`; regexes in `gold.py`.
- **D-39 Split** (`gold split --seed 1337`, fixed algorithm — `rng.sample` over sorted intents, NOT shuffle): LUAD dev={terminology, tests, treatment_overview}, LUSC dev={next_steps, specialists, urgent_symptoms}, report dev=`g-report-lusc-high` (recomputed CPython 3.12.3 2026-09-29; CLI authoritative, manifest records). Dev = 6 Q&A groups (36 q) + 1 report; test = 10 + 3; all 8 intents in test. Known leak: label-swapped counterpart of every dev intent is in test (PROTOCOL limitation).
- **D-40 Authoring**: tooling `find-quote|resolve|validate|split|freeze|stats`. **Q-J/U-1 blocking** before 12-03 task 2: default `student` (executor tooling only, all `drafted_by: student`); optional `ai_assisted` (corpus-only drafts, student review/edit, affected items marked; VI-only AI help sets only `vi_translation_mode`). Independence rule both modes: no retriever output consulted; CLI real-index `search` gate enforces. Steps: groups+nuggets from normalised corpus → `find-quote` (plain NFC/case-insensitive search, no embeddings) → `resolve` (Phase 11 resolver, `--rebase`; failures `gold_span_unresolved|gold_span_ambiguous`; non-`quote_in_repo` quotes stay git-ignored) → 3 EN paraphrases + VI translations (NFC, full diacritics, glossary) → 8 report items → `validate` (schema, counts 48/48/16+4/8, parallels, ≤300 chars, no forbidden prefixes, spans re-verified with `--normalized-dir`, quotes only `quote_in_repo`, `drafted_by` present, label matches modes) → student sign-off → `split` → `freeze`.
- **D-41 `qrels/1.0`** (models in `gold.py`; Phase 17 writes rows): `QrelRow{qid, chunk_id ^chk_[0-9a-f]{16}$, grade 0|1|2, round≥1, annotator, labelled_at}`; `QrelsMeta{schema qrels/1.0, chunker_config_fingerprint, corpus_version, index_id}`; grades 2=nugget, 1=background, 0=irrelevant. Phase 12 writes no qrels.
- **D-42 PROTOCOL.md + freeze**: generated label `f"{authorship_clause}; not clinician-validated; {vi_clause}."` from `gold.py` constants (`student`→"Student-authored evaluation set" / "VI translations by the student"; `ai_assisted`→"Drafted with AI assistance and reviewed/edited by the student" / "VI translations AI-drafted and corrected by the student"). PROTOCOL sections: label first line; purpose/oracle design; composition/intents; authoring rules; split; grading + qrels/1.0; agreement (20% re-annotate ≥7 days, optional 2nd annotator, Phase 17); test-once lock `data/eval_locks/rag_gold_v1/`; versioning (immutable; changes → `gold_v2`; re-fetch → `resolve --rebase` or `gold_span_stale`); limitations (16 groups/10 test, single annotator, translations, EN-dominant evidence, counterpart leak, independence/non-independence, unblinded report inputs). Prose executor-draftable (docs, not content); student approves. `manifest.json`: `{schema, gold_version gold_v1, guideline_version, counts, split{seed, algorithm sample-sample-choice, dev_groups, test_groups}, files{name:sha256}, corpus_version, index_id_at_freeze, retrieval_signature_at_freeze, authored_before_tuning true, authorship_mode, vi_translation_mode, authorship_label, no_system_outputs_viewed (explicit `--attest-no-system-outputs-viewed yes|no`; `no` if `--before-gold-freeze` ever used), reviewed_by, frozen_at, git_commit}`. Post-freeze: `validate` fails sha mismatch, `split` refuses.

**J. Tests, R verification, honesty**

- **D-43 Tests**: flat `src/ai/tests/test_retrieval_*.py` + `test_eval_gold_set.py`; fixtures `tests/fixtures/{retrieval,gold}/`; import guards in clean subprocess (conftest imports imaging); isolation R-40 (tmp `WSI_INDEXES_DIR`/`WSI_KNOWLEDGE_DIR` fixture copy/`WSI_JOBS_DIR`; synthetic switch via monkeypatch; only `ollama`-marked + smoke read real index read-only). Synthetic corpus `testing/corpus/`: 4 project-authored sources (`synthetic_guideline_a`, `synthetic_review_b`, `synthetic_glossary_c` EN + `synthetic_patient_vi_d` VI), `flags.synthetic`, "SYNTHETIC TEST TEXT — not medical guidance" header, ~12-node/18-edge KG covering every §8.2 relation incl. 3-step `next_step` DAG, collision-free EN/VI aliases, `task_labels` for `tcga_nsclc_luad_lusc` (LUAD/LUSC) + `synthetic_task` (`synthetic_a`/`synthetic_b`). Builders: `build_synthetic_index(tmp, knowledge_src)` thin over Phase 11 builder (FakeHashEmbedder + real templates); corruption cases from Phase 11 `INDEX_CORRUPTION_CASES` (+`apply_index_corruption`); `make_index()` in-memory + `ScriptedQueryEmbedder`. Live tests `pytest.mark.ollama`, default-deselected, `pytest -m ollama` to run; skip reasons (no pinned digest / no non-synthetic active index / unfrozen gold); no env var.
- **D-44 R verification** (12-03 task 6, after `gold freeze`): 3× fresh-process runs tagged `decision_eligible` (all 36 dev follow-ups EN+VI + dev report group, expected `g-report-lusc-high` LUSC×{summary,next_steps} @0.9 calibrated) vs `mechanics_only` (other label×band configs + 2 SC-1 via Phase 11 entry; unblinded, provenance/determinism only, never decisions). Per run: status/`status_reason`, E-key→chunk/source map, drops by stage+reason, offline provenance re-check (must be 100%), backed-facts invariant, plan-hash equality asserted, `content_sha256` reported, timings non-benchmark. Output `experiments/benchmarks/retrieval_real_smoke.json` (`honesty_level: "REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)"`, IDs/counts/hashes only — never chunk/quote/question text; scanned by test; full packs → git-ignored `experiments/runs/<run>/`, hashes in SUMMARY). τ sanity exception only: >50% dev follow-ups or either dev report pack `insufficient_evidence` → lower τ by 0.05 (floor 0.20), decision_eligible only → version `graphrag-rrf-1.0.1` + pins + ADR. Test qids never run.
- **D-45 Honesty**: every `run.json`/benchmark carries `honesty_level`; synthetic packs `synthetic:true`, never quality; no Recall/nDCG in Phase 12; gold mentions use manifest `authorship_label` (R-38).

**K. Cross-phase interface notes (adopted by consumers)**

- **D-46**: Phase 7/9 ship `model_confidence` (R-30; drop 07 D-32 extra `calibrated` key). Phase 13: `retrieve(confidence=…)` from helper; `url: str|None`; allowlist += `wsi_ai.evidence_io` + `wsi_ai.text.normalize`; fold `retrieval_signature` into `ins_`/`ans_`; keep one `FixtureRetriever` (`synthetic_fixture_*`). Phase 14: settings per D-06 + `open_rag_index(settings, spec["index_id"], embedder=…)`; synthetic env only with `allow_fake_llm`; map failures by re-exported `error_code`/`.reason`; run `INDEX_CORRUPTION_CASES` through adapter mapping; normal + refusal (`synthetic_refused`) adapter tests; `evidence.json` only via `evidence_io` + round-trip test; FixtureRetriever is P13. Phase 11: all satisfied by reconciled 11-CONTEXT. Phase 17: print manifest `authorship_label` (not hard-coded); report-group retrieval unblinded; no reuse of mechanics_only runs.

### Claude's Discretion
- Splitting internal helpers across files.
- CLI formatting.
- Whether `wsi_ai.evidence_io.canonical_json_bytes` delegates to a Phase 11 canonical-JSON helper. It may do so only if the bytes are identical and the import stays stdlib-only.
- The synthetic corpus wording and formats, as long as Phase 11's normalisers accept them.
- Golden packs beyond the four listed.
- PROTOCOL.md prose (not the label or the required limitations, which are generated or fixed by D-42).
- Where `NumpyVectorStore` lives (`testing/fakes.py` or a test file).
- Test class grouping.

### Deferred Ideas (OUT OF SCOPE)
- **Phase 13:** the prompt-time evidence screen; pack merging and renumbering; citation validation; the one `FixtureRetriever`; folding `retrieval_signature` into `ins_`/`ans_`; `url: str | None`; confidence via `model_confidence` (R-30); pack I/O via `wsi_ai.evidence_io`; importing Phase 11's `wsi_ai/text/normalize.py` into `safety/normalize.py` (R-31). See D-46.
- **Phase 14:** the job kinds `insight_report`/`insight_followup` and the worker adapter around `open_rag_index(settings, index_id, embedder=…)`; writing `evidence.json` with `write_evidence_json` only; lease holding and embed → generate order; evidence-chunk route, `index.*` status states, Settings keys; `WSI_ALLOW_SYNTHETIC_CORPUS` with `allow_fake_llm` only; FORBIDDEN_MODULES guard; deferred `kb_index_build` job.
- **Phase 17:** pooling/qrels labelling; R1/R2/R3 + B0; dev tuning of τ/`w_kg`/`k_vec`/`max_items`; embedder A/B vs `qwen3-embedding:0.6b`; VI alias extension rule; one-time test run, P8 latency, KG semantic audit; safety suite; manifest `authorship_label`; unblinded report groups.
- **v2:** reranker (V2-05); `QdrantServerStore` >20k points; eval-gated LLM VI→EN fallback; no-diacritics gold v2; clinician-validated gold; LLM-assisted KG edge suggestion with human approval.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| RET-01 | Deterministic query formulation `qf-1.0.0`: label × intent templates, KG-neighbour facets in stable order, calibrated-only differential facet, EN/VI forbidden-term test | §§ Standard Stack (pydantic forbid/frozen, PyYAML), Architecture Pattern 1 (pure `formulate()`), as-built §A1–A3 (normalize, TOPICS, RELATIONS), Pitfalls P1/P5 |
| RET-02 | Follow-up: NFC + VI tone normalisation, EN/VI alias linking into EN anchor, multilingual embedding of raw question, no LLM translation, `insufficient_evidence` when nothing matches | As-built §A1 (alias_key acceptance pairs verified present), Pattern 2 (linking), D-13/D-25 short-circuit, Pitfall P2 |
| RET-03 | GraphRAG retriever: `VectorStore` + `QdrantMemoryStore` (1.19.x, hydrated from index files), KG expansion by intent, weighted RRF k=60, 10 provenance checks + codes, dedup + facet-first budget, backed-facts invariant → `EvidencePack 1.0` + `evidence.json` | §§ Standard Stack (qdrant-client audit, SPK-02 measurements), Patterns 3–6, as-built §§A4–A9 (opener, embedders, payload, KG, manifest), Pitfalls P3/P4/P6 |
| RET-04 | `index search` CLI + synthetic suite (every reason code, RRF ties, budget/facet coverage, forbidden terms); API imports neither torch nor qdrant_client | As-built §A10 (search stub already ships), §A12 (backend guard already asserts qdrant absence), Pattern 7 (CLI), Environment Availability |
| RET-05 | Gold v1 authored before tuning: EN/VI parallel, 8 intents × 2 labels × 3 paraphrases, span nuggets, group dev/test split, truthful PROTOCOL.md label (Q-J; always "not clinician-validated") | As-built §A11 (NormalizedDoc loader + resolve_quote present; normalized corpus pending 11-29), Pattern 8, Open Questions Q1 |
</phase_requirements>

## Phase 11 as-built vs 12-CONTEXT assumptions

**Audit method:** every symbol below was read in the landed source this session (2026-10-19, branch `planning/phase12-clinicgraphrag`). Phase 11 execution state: 27/32 plans in ROADMAP checked (11-01..11-27 minus 11-28); commit `0615ef7` landed 11-28 Task 2 (manual + first-party pins, unsigned supervisor draft); no 11-28-SUMMARY.md; 11-29..11-32 pending. Real artifacts present: `knowledge/sources.yaml` + `sources.lock.yaml` (21/21 verify per commit msg), `data/knowledge/{raw,staging}` (NO `normalized/`), NO `data/indexes/rag/`, NO `knowledge/queries/`, NO `knowledge/eval/`.

| # | Symbol / file | CONTEXT expectation (D-05 etc.) | Actual as-built | Impact on Phase 12 | Adapter action |
|---|---------------|---------------------------------|-----------------|-------------------|----------------|
| A1 | `wsi_ai/text/normalize.py` fns | `{nfc, strip_invisible, unify_hyphens, collapse_ws, clean_text, canonical_vi_tones, strip_vi_diacritics, fold, alias_key, stripped_alias_key, alias_keys, syllable_count, TEXTNORM_VERSION}` [VERIFIED: src/ai/wsi_ai/text/normalize.py:39,112-228] — `"TEXTNORM_VERSION = \"textnorm-1.0.0\""` | All present with those exact names; plus `AliasKeys` NamedTuple, `ALIAS_LANGUAGES = ("en", "vi")`; `alias_keys(s, lang)` raises on non-en/vi; `stripped_alias_key(s) -> str \| None` | None — D-10/D-12 proceed as written | `knowledge_io` re-exports nothing; `linking` imports `alias_key` directly; parity test `linking.alias_key is normalize.alias_key` |
| A2 | KG collision fixtures | `tests/fixtures/knowledge/alias_collisions/{per_language,cross_language,stripped_key}.kg.yaml` | Present, exact names [VERIFIED: src/ai/tests/fixtures/knowledge/alias_collisions/] | None | XR-14 test uses them verbatim |
| A3 | `registry.{load_registry, Registry, SourceEntry, SnapshotEntry, is_fixture_source, synthetic_corpus_allowed, FIXTURE_SOURCE_PREFIXES}` | All + `synthetic_corpus_allowed` true only for `"1"` | All present [VERIFIED: src/ai/wsi_ai/knowledge/registry.py:158,516,1104,1115] — `"FIXTURE_SOURCE_PREFIXES = (\"synthetic_\", \"evalfixture_\")"`; `"return env.get(SYNTHETIC_CORPUS_ENV) == \"1\""`; `is_fixture_source(source_id, flags=None)` also honours truthy `flags.synthetic`. Note: `synthetic_fixture_*` matches via the `synthetic_` prefix (no separate entry) | None — R-32 semantics hold; `("synthetic_", "evalfixture_")` covers every CONTEXT prefix | `RetrievalSettings.opener_environ()` mirrors `KnowledgeSettings.environ` capture (`{SYNTHETIC_CORPUS_ENV: …}` only when set) [VERIFIED: settings.py `captured = ({SYNTHETIC_CORPUS_ENV: env[SYNTHETIC_CORPUS_ENV]} if SYNTHETIC_CORPUS_ENV in env else {})`] |
| A4 | `index_store.{open_verified_index, OpenedRagIndex, verify_index, VerifyReport}` | Exact names | `open_verified_index(indexes_dir, index_id=None, *, knowledge_dir, pinned_index_id=None, embedder=None, load_vectors=True, environ=None)` [VERIFIED: index_store.py:223-231]; `OpenedRagIndex` frozen dataclass with `chunks/by_chunk_id(row→index mapping, NOT dict)/row_sha256/vectors(<f4 or None)/kg/sources_snapshot/live_registry/revoked_sources/synthetic/embedder_verified/verified/open_ms` [VERIFIED: index_store.py:110-136]; `verify_index(index_dir, *, knowledge_dir=None, audits=False, reembed_embedder=None, environ=None) -> VerifyReport`; `VerifyReport` lives in `_index_checks.py` (`{ok, index_id, errors[CheckFailure{check, reason, detail}], audits, registry_drift}`) [VERIFIED: _index_checks.py:96-104] | Two nuances: (i) `VerifyReport` import path is `wsi_ai.knowledge._index_checks`, not `index_store` — import from there or via `verify_index` return; (ii) `by_chunk_id: Mapping[str, int]` maps chunk_id → ROW INDEX, not chunk object — `RagIndex.by_chunk_id` must resolve via `chunks[i]` | `knowledge_io` imports `VerifyReport` from `_index_checks` (private but stable; or avoid importing it — only `open_verified_index` + `OpenedRagIndex` are needed at runtime) |
| A5 | `index_files.{INDEX_ID_PATTERN, IndexManifest, read_active_index, read_index_manifest, read_chunk, iter_chunk_rows, read_sources_snapshot, list_indexes, load_vectors}` | All in `index_files` | All present AND `INDEX_ID_PATTERN` re-exported (`from wsi_ai.knowledge.ids import INDEX_ID_PATTERN`, in `__all__`) [VERIFIED: index_files.py:27,37]; `read_active_index(indexes_dir, pinned_id=None) -> str \| None`; `load_vectors(index_dir) -> Any` (numpy, ValueError on pickle payloads); manifest `index-manifest/1.0` has `status/identity/files/counts/embedder(dict)/payload_schema_version/kg_schema_version/kg_version/corpus_version/topics[]/sources{}/textnorm_version` + more [VERIFIED: index_files.py:92-129] | None — D-20 steps 1–2 proceed; manifest dict-access for `embedder` spec (it is `dict[str, Any]`, not an `EmbedderSpec` — build via `EMBEDDER_SPECS`/key lookup) | Read manifest `embedder` dict, resolve key → `EMBEDDER_SPECS[key]`, compare digests |
| A6 | `knowledge.errors` classes + reasons | Three classes, reason codes, `templates_incompatible` reserved for Phase 12 | Exact: `IndexUnavailableError(error_code="index_unavailable", REASONS={index_missing, index_corrupt, registry_missing})`, `IndexIncompatibleError("index_incompatible", REASONS={schema_unsupported, embedder_mismatch, embedder_missing, alias_collision, synthetic_refused, templates_incompatible})` with docstring `"templates_incompatible is reserved for Phase 12's wrapper; Phase 11 never raises it."` [VERIFIED: errors.py:223-250]; `EmbedderUnavailableError("llm_unavailable", REASONS={unreachable, timeout, http_error, bad_response, input_too_long})`; plus `RetrievalUnavailableError("retrieval_unavailable")` [VERIFIED: errors.py:260-265]; exit table: knowledge CLIs exit 4 (`EXIT_UNAVAILABLE`) for `gpu_busy`/`embedder_*`, 2 for `synthetic_refused`, 3 integrity, 5 internal [VERIFIED: errors.py:54-63,268-279] | None — D-08 re-export plan is exact; exit-code map for the retrieval CLI (D-35: 2/3/4/5/6) must be implemented in Phase 12's own `cli.py` (no shared helper beyond `exit_code_for`/`run_cli`) | `errors.py`: `from wsi_ai.knowledge.errors import (IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError)` + `__all__`; add Phase-12-only classes with `error_code` class attrs |
| A7 | `knowledge.testing.{build_synthetic_index, SyntheticIndex, SYNTHETIC_CORPUS_DIR, INDEX_CORRUPTION_CASES, apply_index_corruption}` | Importable from `wsi_ai.knowledge.testing` | **DRIFT (import path):** `testing/__init__.py` is a 7-line docstring-only module — it re-exports NOTHING [VERIFIED: testing/__init__.py:1-7]. Real locations: `build_synthetic_index(out_root, *, corpus_dir=SYNTHETIC_CORPUS_DIR, embedder_key="fake:hash-v1", activate=False) -> SyntheticIndex{index_id, indexes_dir, knowledge_dir, knowledge_data_dir, build}` in `testing.synthetic` [VERIFIED: synthetic.py:428-450]; `INDEX_CORRUPTION_CASES` (23 rows: missing_dir, bad_pattern, tmp_dir_name, status_verifying, dir_name_mismatch, identity_mismatch, schema_unsupported, textnorm_mismatch, file_sha_flip, chunk_row_tamper, vector_bad_norm, kg_evidence_chunk_missing, 3× kg_alias_collision_*, sources_version_mismatch, synthetic_without_switch, evalfixture_without_switch, registry_missing, embedder_spec_mismatch, embedder_digest_mismatch, embedder_model_absent, embedder_unreachable) + `apply_index_corruption` in `testing.index_corruptions` [VERIFIED: index_corruptions.py:84-117]; `SYNTHETIC_CORPUS_DIR` in `testing.synthetic`; synthetic registry has SIX active sources (11-15), not four — Phase 12's `testing/corpus` is its own 4-source corpus per D-43 | D-20 failure-matrix test and D-43 `build_synthetic_index(tmp, knowledge_src)` wrapper must import from submodules; the 12-CONTEXT `wsi_ai.knowledge.testing.X` dotted paths FAIL at runtime | Import as `from wsi_ai.knowledge.testing.synthetic import build_synthetic_index, SyntheticIndex, SYNTHETIC_CORPUS_DIR` and `from wsi_ai.knowledge.testing.index_corruptions import INDEX_CORRUPTION_CASES, apply_index_corruption`. Do NOT add re-exports to Phase 11's `__init__` (not ours to churn; submodule import is stable) |
| A8 | Index layout + `WSI_RAG_INDEX_ID` precedence | `active.json` (`rag-active/1.0`), `idx_*/{index_manifest.json, chunks.jsonl, vectors.npy, kg.json, sources.json, corpus_report.json}` | Confirmed (`MANIFEST_FILE/CHUNKS_FILE/VECTORS_FILE/KG_FILE/SOURCES_FILE/REPORT_FILE/ACTIVE_FILE`, `MANIFEST_SCHEMA="index-manifest/1.0"`, `ACTIVE_SCHEMA="rag-active/1.0"`, `STATUS_COMPLETED="completed"`, `STATUS_VERIFYING="verifying"`) [VERIFIED: index_files.py:60-85]; staged validator `verify_staged_index` requires `^.tmp-(idx_…)-[0-9a-f]{8}$`, publish is `os.rename` under held lock [VERIFIED: _index_checks.py staged section; STATE 11-23] | None — XR-06 holds: Phase 12 never sees staging; `test_wrapper_delegates_all_artifact_checks` covers `tmp_dir_name` + `status_verifying` refusal (both in the 23-row matrix) | No action |
| A9 | `index search` stub + `BuildRequest/build_index/BuildResult` | Stub lazily imports `wsi_ai.retrieval.cli`, calls `main(["search", *argv])`, exits 2 `retrieval_unavailable` if absent | Exact: `_run_index_search` → `importlib.import_module("wsi_ai.retrieval.cli")`, `RetrievalUnavailableError("…Phase 12…", reason="retrieval_unavailable")` on absence [VERIFIED: cli.py:473-492]; `BuildRequest` (dataclass with `_resolve_dirs/_resolve_embedder`), `build_index(req)->BuildResult`, `plan_build`, `DEFAULT_EMBEDDER_KEY="ollama:bge-m3:567m"`, `BUILD_LEASE_WAIT_S=60.0` [VERIFIED: index_build.py:99-149] | None — D-35 delegation works once Phase 12 provides `cli.main(argv)->int`; full index subcommands `{build, verify, activate, list, prune, report, search}` all present | Implement `def main(argv: list[str] \| None = None) -> int` in `retrieval/cli.py` (int exit code, NOT SystemExit — the stub calls it in-process) |
| A10 | `payload.{ChunkPayload, PAYLOAD_SCHEMA, TOPICS, EVIDENCE_TYPES}` + `ids` + `canonical` | Exact names | `PAYLOAD_SCHEMA="chunk-payload/1.0"` [VERIFIED: payload.py:35]; `TOPICS = tuple(SECTION_TOPICS)` (13 topics incl. `treatment_general`) [VERIFIED: payload.py:38-39; registry.py:128-142]; `EVIDENCE_TYPES` imported INTO payload from registry (`from wsi_ai.knowledge.registry import EVIDENCE_TYPES, SECTION_TOPICS`) — re-export exists only if `__all__` includes it (verify in Task 0); `ChunkPayload` has `source_sha256/text_sha256/embed_text_sha256` (64-hex, `text_sha256` self-validating), `source_version/publication_year/language/title/publisher/url(str|None default None — key always present, nullable, exactly as D-33 requires)/section_path/guideline_context/citation/title/licence(PayloadLicence)/jurisdiction/evidence_type/topic/applicable_labels/char_start/char_end/token_count_est/chunker_version/normalizer_version/flags{synthetic, contains_dosage: Literal[False], first_party, undersized}` [VERIFIED: payload.py:51-134]; `ids`: `CHUNK_ID_PATTERN/DOC_ID_PATTERN/VECTORS_ID_PATTERN/INDEX_ID_PATTERN/KG_VERSION_PATTERN` + `compute_chunk_id(source_id, section_path, text, dup_index=1)/compute_doc_id` [VERIFIED: ids.py:21-56]; `canonical_json_bytes` (no trailing newline) + `canonical_json_line` + `sha256_hex` [VERIFIED: canonical.py:22-36] | Two nuances: (i) NO `doc_length` field on the payload — D-26 check 5's "`≤ doc_length` when recorded" must read doc length from the manifest `sources{source_id: {doc_length,…}}` entry or `NormalizedDoc`, not the payload; (ii) `contains_dosage: Literal[False]` is type-level — check 9 still runs (defence in depth for store payloads) but can never fire on validated rows | Provenance check 5: resolve `doc_length` via `RagIndex.manifest.sources[source_id]` (verify key name in Task 0) with `None` = unbounded; check 3 uses `compute_chunk_id(source_id, section_path, text, dup_index)` — note `dup_index` must come from the payload row |
| A11 | `kg.{KnowledgeGraphFile, CompiledKG, NODE_TYPES, RELATIONS, validate_kg, compile_kg, validate_compiled_kg}` + `quotes` + `normalizers.model` | Exact names | `NODE_TYPES` tuple + `NodeType/Relation/EdgeStatus/ViReviewStatus` Literals; `RELATIONS` dict with domain/range/priority for all 8 relations (`is_a:1, confirmed_by:1, has_feature:2, marker_positive:2, typically_tested_for:2, referred_to:3, next_step:3, marker_negative:4` — matches D-15 `relation_priority` verbatim) [VERIFIED: kg.py:50-87]; `CompiledKG{kg_schema_version "1.0", kg_compiler_version, textnorm_version, kg_id, kg_version ^kg_[0-9a-f]{16}$, source_yaml_sha256, relations, nodes[CompiledNode], edges[CompiledEdge{evidence[], evidence_chunk_ids[]}], alias_index{key: CompiledAliasEntry}, counts, warnings}` [VERIFIED: kg.py:701-718]; `compile_kg` (validates `allow_proposed=True`, skips proposed with `kg_unreviewed_edges:<n>` warning, retired edges evidence-free; `kg_version = kg_ + sha256(NFC canonical validated-model bytes)`) [VERIFIED: STATE 11-20]; `resolve_quote(doc, quote, *, excluded_texts=()) -> QuoteSpan` (exactly-one-occurrence, `clean_text` needle) [VERIFIED: quotes.py:60-80]; `NormalizedDoc` + `load_normalized_doc` in `normalizers/model.py` (`NORMALIZER_VERSION="norm-1.0.0"`, `match_heading_rule` shared) | None — D-12/D-16/D-24/D-40 proceed; `CompiledNode` carries `task_labels` + `alias_keys` (verify field names in Task 0: `node_alias_keys(node)` helper exists [VERIFIED: kg.py:268]) | `kg_runtime.load_kg(compiled: CompiledKG)` — NOT the YAML file: the opener hydrates from `idx_*/kg.json` (compiled). `AliasIndex.build` reads `CompiledNode.name/aliases` + `alias_index` cross-check |
| A12 | `embedders.{EmbedderSpec, EMBEDDER_SPECS, Embedder, OllamaEmbedder, FakeHashEmbedder, make_embedder}`; `Embedder` = `spec/verify()/embed_queries()` | Names exist, protocol narrower | **DRIFT (factory name + options):** NO `make_query_embedder` anywhere in the repo (grep confirms). Real factory: `make_embedder(key, *, host, timeout_s, device="cpu", environ=None, transport=None)`; cpu→`options={"num_gpu":0}`; `keep_alive="2m"` baked in (NOT `"0"`, NOT a parameter) [VERIFIED: embedders.py:479-517]. `Embedder` Protocol has THREE methods: `verify()->EmbedderStatus{model, digest, reachable}`, `embed_documents(texts, *, final_keep_alive=None)->EmbedResult{vectors, token_counts, raw_norms}`, `embed_queries(texts)->np.ndarray` (exactly one request, float32 `[n,dim]`, L2-normalised for fake) [VERIFIED: embedders.py:123-140]. `EMBEDDER_SPECS`: `"ollama:bge-m3:567m"` (digest `79076464…2837e43f2146bab`, dim 1024, max_tokens 8192, `document_template="{title} — {section_path}\n\n{text}"`, `query_template="{query}"`, MIT) + `"fake:hash-v1"` (dim 256, blake2b-personed hash, `verify()` requires the synthetic switch → `synthetic_refused`) [VERIFIED: embedders.py:40,75-101,186-217]. `OllamaEmbedder.__init__(spec, *, host, timeout_s=120, options=None, keep_alive=None, batch_size=1, transport=None)` [VERIFIED: embedders.py:253-263]; `_ALLOWED_PATHS = {"/api/tags", "/api/embed"}` [VERIFIED: embedders.py:232]; `_NORM_TOLERANCE = 1e-3` [VERIFIED: embedders.py:239] | D-23 as written is unimplementable verbatim (`make_query_embedder` missing; `keep_alive="0"` not passable via factory). Retrieval needs exactly-once `/api/embed` per request with `keep_alive "0"` + `truncate:false` at QUERY time — the factory's build-time `"2m"` default is wrong for retrieval | **Recommendation (planner decision point):** Phase 12 `embedding.py` defines `make_query_embedder(manifest_embedder: Mapping, *, host, timeout_s, environ)` that (a) resolves the spec via `EMBEDDER_SPECS[key]` (+ digest equality, else `embedder_mismatch`), (b) constructs `OllamaEmbedder(spec, host=host, timeout_s=timeout_s, options={"num_gpu": 0}, keep_alive="0", transport=None)` DIRECTLY (constructor accepts both — no Phase 11 change), or `FakeHashEmbedder(spec, environ)` for `fake`. If the constructor gains query-specific validation later, add it in `embedders.py` per D-05 (one-implementation rule), never a Phase 12 fork. Verify `truncate:false` is sent by `embed_queries` in Task 0 (11-07 summary claims it; re-verify against code) |
| A13 | `runtime.{gpu_lease.{GpuLease, read_holder, unload_ollama_models, check_cuda_headroom}, paths.{…}}` (05-04) | Exact names | All present [VERIFIED: gpu_lease.py:95,133,303,416; paths.py:109-208] PLUS a third module CONTEXT never mentions: `runtime/gpu_session.py::gpu_session(*, device, mode="auto", holder_kind, holder_id, purpose, wait_s, ollama_host, min_free_bytes, lock_path, job_type, on_wait, on_stage)` — the context manager 11-25 uses (`gpu_session(device="cpu", purpose="kb_index_build")`) [VERIFIED: gpu_session.py:102-135]; `GpuLease(lock_path, *, holder_kind, holder_id, purpose)` — NOTE: actual kw is `holder_kind` (not `kind`); `paths` has `data_root()` (no `data_dir()` — grep confirms zero hits), `repo_root/jobs_dir/gpu_lock_path/experiments_runs_dir/assert_run_dir_allowed/knowledge_dir/knowledge_data_dir/rag_indexes_dir` [VERIFIED: paths.py] | D-35's `GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="rag_search_<pid>", purpose="rag_search")` matches the real signature; but for a CPU-only embed call WITHOUT CUDA init, `gpu_session(device="cpu", …)` short-circuits (`required=False` → yields without lease) — the CLI needs the lease HELD regardless (arbitration with Qwen), so it must use `GpuLease` directly (as D-35 says), NOT `gpu_session(device="cpu")` which would silently skip it | CLI uses `GpuLease` + `acquire(lease_wait_s)` directly; on `GpuBusyError` exit 4 `gpu_busy`. Never `gpu_session(device="cpu")` here — document this trap in the plan |
| A14 | `inference.results.model_confidence` (Phase 7, soft) | Exists (R-30) | **ABSENT as expected:** `results.py` has `INFERENCE_ID_PATTERN/load_inference_result/list_inference_results/bag_feature_key/compute_inference_id/inference_dir` but NO `model_confidence` [VERIFIED: results.py:23-71]; Phase 7 dir has CONTEXT only, zero plans | `--result`/`--inference-id` MUST ship as `model_confidence_unavailable` (exit 2) with skip-guarded tests; `--confidence X --calibrated` is the working path; D-17 confidence rule fully testable without Phase 7 | Import `model_confidence` lazily inside the CLI flag handler (`try: from wsi_ai.inference.results import model_confidence / except ImportError:`), never at module top (keeps `import wsi_ai.retrieval` light + forward-compatible) |
| A15 | `privacy.scan_public_payload` (Phase 6) | Exists (R-28) | Present: `scan_public_payload(obj, *, url_fields=(), forbid_internal_ids=False) -> list[PrivacyFinding]` [VERIFIED: privacy.py:186-200] — CONTEXT's suggested `url_fields=…` kw matches; D-34's "otherwise inlined R-28 patterns" fallback is UNNECESSARY | Scan tests use the real scanner from day one | `scan_public_payload(pack, url_fields={"url"}, forbid_internal_ids=True)` for pack/gold/smoke-JSON scans |
| A16 | `pyproject.toml`: `rag` extra (qdrant+networkx); pydantic/httpx core; `ollama` marker | Extra to extend | **DRIFT (extra name + contents):** the extra is named `rag-build` and holds ONLY `beautifulsoup4/lxml/pypdf` [VERIFIED: pyproject.toml `[project.optional-dependencies]`]; NO qdrant-client, NO networkx in any extra. Core ALREADY has `httpx>=0.27,<1` + `pydantic>=2.6,<3` [VERIFIED: pyproject.toml `dependencies`] — D-04's "added unless present" needs NO action. Pytest `addopts = "-ra -q -m 'not ollama'"` + marker text EXACTLY as D-04 requires [VERIFIED: pyproject.toml `[tool.pytest.ini_options]`] — marker task is verify-only. Package-data only for `"wsi_ai.knowledge" = ["testing/corpus/**/*"]` — the `wsi_ai.retrieval` entry is still needed | Phase 12 must ADD the install (nothing to "extend" for qdrant/networkx); networkx 3.7 importable in venv but UNDECLARED (transitive) — pin it explicitly | **Recommendation:** new extra `rag = ["qdrant-client>=1.19.1,<1.20", "networkx>=3.6,<4"]` (separate from `rag-build`: retrieval runtime vs build-time parsers; keeps API-venv minimal). Install needs USER APPROVAL first (see §Package Legitimacy Audit). Also add `"wsi_ai.retrieval" = ["testing/corpus/**/*"]` package-data |
| A17 | Backend guard: add `qdrant_client` assert to `test_analysis_api.py` | To be added by 12-02 | **ALREADY DONE** (by an earlier phase): the subprocess guard asserts absence of `torch`, `timm`, `qdrant_client`, `weasyprint` [VERIFIED: test_analysis_api.py `test_api_process_does_not_import_torch`] | 12-02 keeps a verify-only task (run it), no edit | Do not duplicate; Phase 14 generalises to FORBIDDEN_MODULES later |
| A18 | `test_knowledge_import_guard.py` API-safe list | (Not in CONTEXT; discovered) | 9 modules (`text.normalize`, `knowledge.{errors, settings, canonical, ids, registry, glossary, payload, index_files}`) asserted light of `torch/numpy/httpx/qdrant_client/networkx/bs4/lxml/pypdf` in subprocesses [VERIFIED: test_knowledge_import_guard.py:12-26] | Proves the `errors`-re-export pattern (D-08) is safe AND gives Phase 12 its guard template | Phase 12 adds `wsi_ai.retrieval.{errors, config, canonical, request, templates, linking, forbidden_terms, query_formulation, evidence_pack}` + `wsi_ai.evidence_io` to a sibling guard (new test file; do not bloat Phase 11's list — or extend it if the owner agrees; planner decides, default: new file) |
| A19 | SPK-02 qdrant numbers "not yet measured" (D-23, D-04) | Unmeasured | **MEASURED 2026-10-11** (post-CONTEXT): `experiments/benchmarks/qdrant_memory.json` (`honesty_level: REAL-VERIFIED`, verdict go, ADR-30): `QdrantClient(location=":memory:")`, `upload_points(batch_size=256)`, `query_points` ± `MatchAny`, `VectorParams(size, COSINE)`, exact top-1 agreement 1.0 on 2k×1024 [VERIFIED: spikes/spike_qdrant_memory.py:136,169-214; benchmarks/qdrant_memory.json `recommended: {location: ":memory:", distance: cosine, upload_batch_size: 256}`] | D-22 parameters are MEASURED, not assumed — planner can cite them; hydration/latency estimates in SPECIFICs are superseded by this JSON | Reference the JSON in plans; no new spike needed |
| A20 | 11-28 Task 2 / real corpus state | (Task prompt asserts) | Commit `0615ef7` (2026-10-19): manual CDC×3 + StatPearls×2 + 2 first-party pins, `sources verify (21/21)` + validate exit 0, UNSIGNED `supervisor_2026-10-19.md` draft [VERIFIED: git show 0615ef7]. 14 automated raws pinned (11-27). `data/knowledge/normalized/` ABSENT, `data/indexes/rag/` ABSENT | Phase 12 R-work blocked on 11-29 (normalise+activate sources), 11-30 (KG v1), 11-31 (Ollama + build + activate). Synthetic I/S work unblocked NOW via `prepare_synthetic_knowledge` (refuses production roots; byte-identical rebuilds) | Every R-gated plan `depends_on` 11-31; smoke/live tests skip without real index (not fail) |

**Other phases Phase 12 touches (verified today):** Phase 5 05-04 `paths.py`+`gpu_lease.py`+`gpu_session.py` exist (A13); Phase 7 has NO plans/code (A14 — stub/defer per above); Phase 13 has CONTEXT only (`EvidencePackIn`, `FixtureRetriever`, `retrieve()` protocol — no code; conformance tests must `importorskip`); Phase 14 has CONTEXT only; `wsi_ai.evaluation` package exists (`metrics/calibration/protocol/run_manifest/stats/test_lock/uncertainty`) but NO `gold.py`; `wsi_ai/__init__.py` docstring lists subpackages without `retrieval`/`evidence_io`/`evaluation.gold` [VERIFIED: __init__.py:1-22] — 12-01 updates it.

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `qdrant-client` | `>=1.19.1,<1.20` (new `rag` extra; install needs user approval) | `:memory:` vector store: `QdrantClient(location=":memory:")`, `create_collection`, `upload_points(batch_size=256)`, `query_points` + `MatchAny` filters | Pinned by CONTEXT D-04/D-22; API measured in-repo (SPK-02, ADR-30, exact top-1 1.0) [VERIFIED: experiments/benchmarks/qdrant_memory.json]; 1.19.1 is current latest on PyPI, `requires_python >=3.10` (fits `>=3.11,<3.15`) [VERIFIED: pypi.org/pypi/qdrant-client/json 2026-10-19] |
| `networkx` | `>=3.6,<4` (same extra; 3.7 present-but-undeclared in venv) | KG `MultiDiGraph`, BFS expansion, `pathway_roots` | Ubiquitous, pure-Python; lazy import inside `load_kg` keeps API process clean |
| `numpy` | `>=1.26` (core, 2.5.3 installed) | Vectors (`<f4` C-order), cosine math, `fsum` inputs | Already core; `_index_checks` imports it lazily — same pattern for `vector_store`/`fusion` |
| `pydantic` | `>=2.6,<3` (core, 2.14.0 installed) | `RetrievalRequest`, `EvidencePack`, `QueryTemplates`, `gold.py` models (`extra="forbid"`, frozen) | Already core — D-04 add is a no-op (A16); matches Phase 11 models |
| `httpx` | `>=0.27,<1` (core, 0.28.1 installed) | Ollama `/api/embed` via Phase 11 `OllamaEmbedder` (+ `MockTransport` tests) | Already core; `_ALLOWED_PATHS = {"/api/tags", "/api/embed"}` enforced in Phase 11 [VERIFIED: embedders.py:232] |
| `PyYAML` | `>=6.0` (core) | `templates.yaml`, KG YAML, gold JSONL sidecars | Same as Phase 11 |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `pytest` | `>=8.0` (`dev` extra) | All suites; `-m ollama` opt-in live tests | `addopts` + marker already configured (A16) |
| stdlib `uuid` | — | `POINT_NS`/point IDs (`uuid5`) | Deterministic, no dep |
| stdlib `math.fsum` | — | Weighted RRF summation | Order-independent exactness for the determinism tests |
| `wsi_ai.knowledge.*` (via `knowledge_io` only) | as-built (A1–A12) | Opener, embedders, payload, KG, registry, normalize | Sole seam; everything else imports nothing from Phase 11 |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `QdrantMemoryStore` | brute-force numpy always | Keep `NumpyVectorStore` as TEST DOUBLE only — production uses Qdrant (measured parity, SPK-02); dual paths would diverge |
| `networkx` | hand-rolled adjacency dicts | BFS + DAG checks + edge ordering already correct in networkx; hand-rolled risks traversal-order drift vs D-24 |
| `make_embedder` reuse | new Phase 12 factory calling constructor directly | Constructor-direct IS the recommendation (A12) — but for `OllamaEmbedder` only, never a second embedder implementation |
| `rag-build` extra extension | new `rag` extra | New extra: retrieval runtime stays separable from build-time HTML/PDF parsers; smaller API venv surface |

**Installation (APPROVAL-GATED — do NOT run without the user):**
```bash
cd src/backend && .venv/bin/pip install -e "../ai[rag]"
# declares: qdrant-client>=1.19.1,<1.20, networkx>=3.6,<4
```

**Version verification:** `1.19.1` is the newest PyPI release (uploaded 2026-09-16, not yanked) and the only 1.19.x besides 1.19.0 [VERIFIED: pypi.org/pypi/qdrant-client/json]. Runtime deps relevant to local mode: `grpcio>=1.41.0`, `httpx[http2]>=0.20.0` (base httpx 0.28.1 present; `h2` only needed for remote http2 — NOT for `:memory:`), `numpy` (2.5.3 present ✓), `portalocker>=2.7` (NOT installed — arrives with the install), `protobuf`, `pydantic` (2.14.0 ✓), `urllib3`; `fastembed` is an optional extra only. Licence Apache-2.0, repo `github.com/qdrant/qdrant-client`, author Andrey Vasnetsov (qdrant.tech) — official publisher surface.

## Package Legitimacy Audit

Consulted the legitimacy seam (`gsd_run query package-legitimacy check --ecosystem pypi qdrant-client networkx`, 2026-10-19):

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| `qdrant-client` | PyPI | 1.19.1 published 2026-09-16 | unknown (metadata null) | github.com/qdrant/qdrant-client (official, matches PyPI `project_urls`) | SUS (reason: `unknown-downloads` ONLY) | **Approved with note** — SUS is a weak telemetry signal, not a compromise signal; official repo + Apache-2.0 + in-repo SPK-02 usage corroborate. Planner adds a `checkpoint:human-verify` before install per protocol, combined with the user-approval gate |
| `networkx` | PyPI | long-lived (3.7 in venv) | unknown | github.com/networkx/networkx (well-known) | SUS (same telemetry reason; output truncated but same shape) | **Approved with note** — same treatment; already importable in the venv (undeclared transitive), pin makes it explicit |

**Packages removed due to [SLOP]:** none. **Flagged [SUS]:** both above — planner inserts `checkpoint:human-verify` before the `pip install` (this doubles as the U-approval for the qdrant install in `<user_actions>`).

## Architecture Patterns

### System Architecture Diagram

```
 CLI / Phase-14 worker
   │  RetrievalRequest(task_id, predicted_label, intent, question?, confidence?, lang)
   ▼
 formulate() ──PURE──► QueryPlan (plan_sha256)
   │  templates.yaml + CompiledKG + AliasIndex + RetrieverConfig
   │  (no vectors, no Ollama, no index needed)
   ▼
 open_rag_index(settings, index_id?, embedder?) ──► RagIndex
   │  ① resolve id (explicit > pinned > active.json)
   │  ② build pinned query embedder (or accept caller's)
   │  ③ DELEGATE all artifact checks → Phase 11 open_verified_index
   │  ④ templates-vs-manifest check (only retrieval-owned check)
   │  ⑤ hydrate QdrantMemoryStore from chunks.jsonl + vectors.npy
   ▼
 GraphRAGRetriever.retrieve_pack(req)
   │  ① ONE embed_queries(all plan texts) → vectors  [lease held by CALLER]
   │  ② per-facet Qdrant search (τ floor) + KG expand(seeds) → kg list
   │  ③ weighted RRF (k=60) → fused order
   │  ④ 10 provenance checks → dropped w/ reason codes
   │  ⑤ dedup → facet-first budget (6 items / 1800 tok / 3-per-source)
   │  ⑥ backed facts + assert_backed_facts
   ▼
 EvidencePack 1.0 ──► evidence_io.write_evidence_json ──► evidence.json
   │  (canonical bytes, content_sha256 sans timings)
   ▼
 Phase 13 (in-memory packs) / Phase 14 (artifact writer) / Phase 17 (trace)
```

### Recommended Project Structure
```
src/ai/wsi_ai/retrieval/
├── __init__.py        # versions only + lazy __getattr__ (open_rag_index, GraphRAGRetriever)
├── errors.py          # Phase-12 classes + re-export Phase 11 trio (D-08)
├── config.py          # RetrievalSettings (env-strict) + RetrieverConfig (frozen)
├── canonical.py       # re-export evidence_io.canonical_json_bytes + rounding helpers
├── knowledge_io.py    # SOLE importer of wsi_ai.knowledge.* (opener wrap, embedder build, loaders)
├── request.py         # RetrievalRequest + ConfidenceInput (pydantic forbid/frozen)
├── templates.py       # QueryTemplates validator (query-templates/1.0)
├── forbidden_terms.py # FORBIDDEN_EN/VI + matcher
├── linking.py         # AliasIndex.build + link_entities (imports alias_key)
├── kg_runtime.py      # load_kg (lazy networkx) + neighbours/pathway_roots/expand
├── query_formulation.py # formulate() — pure
├── embedding.py       # make_query_embedder + norm/shape guard (D-23)
├── vector_store.py    # VectorStore protocol + QdrantMemoryStore (lazy qdrant import)
├── index.py           # open_rag_index + RagIndex (D-20/D-21)
├── fusion.py          # per-facet lists + weighted RRF (D-25)
├── provenance.py      # 10 checks + REASON_CODES (D-26)
├── selection.py       # dedup + facet-first budget (D-27/D-28)
├── evidence_pack.py   # EvidencePack model + dump/load + assert_backed_facts (D-29/D-33)
├── retriever.py       # GraphRAGRetriever + retrieve_with_trace (D-31/D-32)
├── cli.py             # main(argv)->int: search/formulate/link/check-templates/open
└── testing/
    ├── __init__.py  fakes.py (ScriptedQueryEmbedder, NumpyVectorStore*)
    ├── synthetic.py   # build_synthetic_index wrapper + make_index
    ├── regen_golden.py
    └── corpus/**      # 4 synthetic sources + synthetic.kg.yaml (package data)
src/ai/wsi_ai/evidence_io.py   # stdlib-only canonical bytes + evidence.json RW (D-34)
src/ai/wsi_ai/evaluation/gold.py  # gold/qrels models + loader + label gen + CLI (D-36–D-42)
knowledge/queries/templates.yaml  # qf-1.0.0 (tracked)
knowledge/eval/gold_v1/           # groups/questions/report_items/manifest/PROTOCOL (tracked)
```
\* `NumpyVectorStore` location is Claude's discretion (`testing/fakes.py` recommended so all doubles co-locate).

### Pattern 1: Pure formulation, effects at the boundary
**What:** `formulate(req, kg, alias_index, templates, config) -> QueryPlan` is pure (no I/O, no randomness, no clock); all hashing over canonical bytes. **When:** every QueryPlan construction, including the CLI `formulate` command that needs no index. **Example:** plan dict → `canonical_json_bytes` (same encoding as Phase 11 [VERIFIED: canonical.py:22-36]) → `sha256_hex` → `plan_sha256`; determinism test runs formulation in two processes and compares.

### Pattern 2: Linking assumes collision-free keys, asserts otherwise
**What:** `AliasIndex.build(kg)` maps each `alias_key` (+ stripped VI ≥2-syllable keys) to exactly one node; a second node for a key raises `IndexIncompatibleError("alias_collision")` — an assertion, not a code path (Phase 11 compile + opener already reject). **When:** index open (build once) + `link_entities` per request. **Anti-drift:** `test_alias_keys_match_kg_compile_normaliser` rebuilds keys through Phase 11's `node_alias_keys` [VERIFIED: kg.py:268] in every run.

### Pattern 3: Delegate-then-extend opener (XR-10)
**What:** `open_rag_index` calls `open_verified_index` with a spy-asserted exact kwarg set (`indexes_dir, knowledge_dir, pinned_index_id, embedder, environ=opener_environ()`) and adds ONLY the template check + hydration. AST check forbids hash/identity/schema/fixture/registry/digest logic in `retrieval/index.py`.

### Pattern 4: One batched embed call, guarded output
**What:** embed ALL plan query texts in a single `embed_queries` call; validate `shape==(n, dim)`, all finite, `|norm−1| ≤ 1e-3` (matches Phase 11 `_NORM_TOLERANCE` [VERIFIED: embedders.py:239]) else `IndexIncompatibleError(embedder_mismatch)`. Count calls with a wrapper counter (`test_one_embed_call_per_request`).

### Pattern 5: Weighted RRF with exact arithmetic + total order
**What:** `score(c) = math.fsum(w_l / (rrf_k + rank_l(c)))`, 1-based ranks; order by `(−score, chunk_id)`; round Qdrant cosines to 6dp BEFORE fusion; over-fetch `k_vec+5` then cut. Hand-computed vectors from D-25 are the test oracle (c2 0.040534 … a-before-b tie).

### Pattern 6: Provenance as ordered predicate chain with single reason
**What:** checks 1→10 in D-26 order; first failure sets the ONLY reason; survivors flow to dedup→budget. Each reason code has a dedicated unit test constructing the minimal failing fixture (`test_reason_code[<11 codes>]`). Live `sources.yaml` is re-read at open (revocation without rebuild — `revoked_sources` already computed by the opener [VERIFIED: index_store.py `_revoked_sources`]).

### Pattern 7: CLI as thin parser over library calls, int exits
**What:** `main(argv) -> int` (NOT SystemExit) so Phase 11's stub can call in-process; JSON to stdout, logs to stderr; `--out` confined via `assert_run_dir_allowed`/`experiments_runs_dir()` [VERIFIED: paths.py:175,208]; gold-freeze + lease + exit-code table per D-35.

### Pattern 8: Gold tooling never imports retrieval
**What:** `wsi_ai.evaluation.gold` uses `NormalizedDoc` loader + `resolve_quote` + registry ONLY (find-quote is `str.find` on NFC-folded text — assert no `wsi_ai.retrieval`/`embedders` import with the same subprocess-guard pattern as `test_knowledge_import_guard.py`).

### Anti-Patterns to Avoid
- **Second normaliser / tone table in retrieval:** import `alias_key` etc.; fix gaps in `wsi_ai/text/normalize.py` with tests there (D-05 rule).
- **`gpu_session(device="cpu")` in the CLI:** silently skips the lease (A13). Use `GpuLease` directly.
- **Catching Phase 11 opener exceptions:** let them propagate unchanged (XR-10 matrix compares class OBJECT identity).
- **Storing paths/URLs/question text in committed JSON:** smoke JSON holds IDs+hashes only; scan with `scan_public_payload(..., forbid_internal_ids=True)`.
- **`import wsi_ai.retrieval` pulling weight:** keep package `__init__` to version constants + `__getattr__`; `qdrant_client`/`networkx` imports inside functions.

## Don't Hand-Roll
| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Canonical bytes/hashes | custom JSON dump | `wsi_ai.knowledge.canonical.{canonical_json_bytes, sha256_hex}` (re-export via `evidence_io`) | Byte-identical with Phase 11/6 pins; trailing-newline discipline already settled |
| Settings env parsing | ad-hoc `os.environ` reads | `KnowledgeSettings` shape mirrored in `RetrievalSettings` (`resolve_dir_flag` for CLI args, absolute-only env) | XR-08 parity tests already encode the policy |
| Exit codes/error payloads | print + sys.exit | `exit_code_for`/`error_payload`/`run_cli` [VERIFIED: errors.py:268-298] | Per-family exit tables (knowledge exit 4 for gpu_busy) already tested |
| Atomic file writes | open-and-write | tmp + `os.replace` (+ `_fsio` patterns) | Crash safety proven in 11-23/11-25 |
| ID regexes/patterns | inline regexes | `wsi_ai.knowledge.ids` patterns | Golden-literal pins break loudly on drift |
| Ollama transport | new HTTP client | Phase 11 `OllamaEmbedder` (+ `httpx.MockTransport` in tests) | Digest pin, `/api/tags`+`/api/embed` allowlist, norm tolerance already enforced |
| VI text ops | new tables | `wsi_ai.text.normalize` | R-31 single-owner rule; 11-02 golden behaviours pinned |

**Key insight:** Phase 11 already solved every hard infrastructure problem (identity, verification, atomicity, exit codes, import lightness). Phase 12's novelty is confined to formulation → fusion → provenance → pack → gold tooling; everything else is delegation.

## Common Pitfalls

### Pitfall 1: Qdrant local-mode tie nondeterminism
**What goes wrong:** equal-score hits return in index order, breaking `content_sha256` determinism across runs. **Why:** HNSW/segment iteration order is not a total order on ties. **How to avoid:** over-fetch (`k_vec+5`), round to 6dp, sort by `(−score, chunk_id)` (D-22) — `test_overfetch_tie_sort_deterministic` hammers ties incl. the D-25 `[a,b]/[b,a]` vector. **Warning signs:** flaky `test_determinism_same_content_sha`.

### Pitfall 2: Word-boundary misses on marker tokens (`p40` vs `p400`, `CK5/6`)
**What goes wrong:** naive substring linking matches `p40` inside `p400` or splits `CK5/6`. **Why:** `/` and digits are word chars inconsistently. **How to avoid:** link on `alias_key`-normalised text with `(?<!\w)key(?!\w)` (D-13); acceptance pairs in `test_retrieval_linking.py` (A1). **Warning signs:** VI dev-question live test links nothing.

### Pitfall 3: `MatchAny` on missing payload keys
**What goes wrong:** filter on `applicable_labels`/`topic` drops points whose payload lacks the key (or errors by version). **Why:** local-mode filter semantics differ subtly across 1.x. **How to avoid:** ALWAYS set all three filtered keys on every upserted point; parity-test Qdrant vs `NumpyVectorStore` with sparse payloads (`test_parity_with_numpy_store` + `test_filters_source_label_topic`); pin `<1.20`. **Warning signs:** parity test diverges only when filters combine.

### Pitfall 4: Embedding the display text instead of the embed text
**What goes wrong:** query vectors built from a different template than index vectors (`document_template="{title} — {section_path}\n\n{text}"` vs `query_template="{query}"` [VERIFIED: embedders.py:86-97]) silently degrade retrieval. **Why:** payload has both `text` and embed-text hash (`embed_text_sha256` [VERIFIED: payload.py:115]). **How to avoid:** index-time embedding uses Phase 11 `_embed_text` (template); query-time embeds the formulated facet/question strings; document the asymmetry in `embedding.py`. **Warning signs:** synthetic RRF tests pass (fake dim 256) but real-index packs are all `insufficient_evidence`.

### Pitfall 5: Forbidden-term false positives on fixed facets
**What goes wrong:** detector flags the legal next_steps "staging evaluation" facet. **Why:** scope confusion. **How to avoid:** scope = confidence-origin facets + label display strings + band strings ONLY (D-18); `test_staging_allowed_only_in_fixed_facets` pins the exception.

### Pitfall 6: `doc_length` read from the wrong place
**What goes wrong:** check 5 compares against a payload field that does not exist (A10). **Why:** CONTEXT assumed a payload `doc_length`. **How to avoid:** resolve from `manifest.sources[source_id]` (verify key in Task 0) else treat as unbounded; cover both branches in tests.

### Pitfall 7: Viewing real outputs before `gold freeze`
**What goes wrong:** `no_system_outputs_viewed` attestation becomes false; test-report configs unblinded. **Why:** curiosity + easy CLI. **How to avoid:** `gold_not_frozen` gate (exit 2) on non-synthetic `search`; live tests skip pre-freeze; `--before-gold-freeze` override recorded in `run.json` and forces the attestation to `no`.

## Code Examples

Verified patterns from in-repo sources (all read this session):

### Lazy heavy imports (copy for `vector_store.py`, `kg_runtime.py`)
```python
# Source: src/ai/wsi_ai/knowledge/_index_checks.py:24-25 (numpy lazy) + cli.py:485 (lazy retrieval import)
def __init__(self, dim: int, ...):
    from qdrant_client import QdrantClient  # noqa: PLC0415 — inside __init__ only (D-02)
    from qdrant_client import models
    self._client = QdrantClient(location=":memory:")  # measured pattern, SPK-02
    self._client.create_collection(
        collection_name, models.VectorParams(size=dim, distance=models.Distance.COSINE)
    )
```
```python
# Source: experiments/spikes/spike_qdrant_memory.py:136,202-214
cond = models.FieldCondition(key="source_id", match=models.MatchAny(any=values))
resp = client.query_points(collection_name, query=vec, limit=k,
                           with_payload=True, query_filter=models.Filter(must=[cond]))
```

### Same-object error re-export (copy for `retrieval/errors.py`)
```python
# Source: src/ai/wsi_ai/knowledge/errors.py:223-250 + D-08 contract
from wsi_ai.knowledge.errors import (
    EmbedderUnavailableError, IndexIncompatibleError, IndexUnavailableError,
)
__all__ = ["IndexUnavailableError", "IndexIncompatibleError", "EmbedderUnavailableError",
           "RetrievalError", "ConfigError", ...]
# test: assert wsi_ai.retrieval.errors.IndexUnavailableError is wsi_ai.knowledge.errors.IndexUnavailableError
```

### Subprocess import guard (copy for `test_retrieval_import_guard.py`)
```python
# Source: src/ai/tests/test_knowledge_import_guard.py:12-45
FORBIDDEN = ("torch", "numpy", "httpx", "qdrant_client", "networkx", "bs4", "lxml", "pypdf")
code = (f"import sys; import {module}; "
        f"bad = [m for m in {FORBIDDEN!r} if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'")
result = subprocess.run([sys.executable, "-c", code], env=_env(), ...)
```

### Weighted RRF oracle (copy into `fusion.py` docstring + test)
```python
# Source: 12-CONTEXT.md D-25 (hand-computed; planner pins as test oracle)
import math
score = math.fsum(w / (60 + rank) for w, rank in lists_containing(c))
# [c1,c2,c3](1.0) + [c2,c4](0.8) + kg[c3,c2](0.7):
#   c2 = 1/61 + 0.8/61 + 0.7/62 = 0.040534… ; c3 = 1/63 + 0.7/61 = 0.027348…
```

## State of the Art
| Old Approach (CONTEXT-era assumption, 2026-09-29) | Current (verified 2026-10-19) | Impact |
|---|---|---|
| SPK-02 qdrant numbers unmeasured | Measured, REAL-VERIFIED, verdict go (ADR-30) | D-22 params are evidence, not estimates |
| `rag` extra to extend | `rag-build` (parsers only); qdrant/networkx nowhere | Phase 12 adds a new `rag` extra + approval-gated install |
| `make_query_embedder` factory | `make_embedder` + direct constructor | Phase 12-local `make_query_embedder` over the real constructor |
| `wsi_ai.knowledge.testing` re-exports | Submodule-only (`testing.synthetic`, `testing.index_corruptions`) | Import from submodules |
| `model_confidence` available (R-30) | Phase 7 has no code | `--result` ships as exit-2 stub with skip-guarded tests |
| Privacy scan fallback inlined | `scan_public_payload` landed (Phase 6) | Use the real scanner everywhere |
| Backend qdrant assert to add | Already asserted | Verify-only |

**Deprecated/outdated:** `data_dir()` (never existed in `paths.py` — grep `data_dir()` in retrieval must find nothing, XR-08); `ambiguous_ok` (must grep-absent, XR-14); `synthetic_fixture_task` label (renamed — use `synthetic_task` + `synthetic_fixture_*` SOURCE prefix only).

## Assumptions Log
| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | qdrant-client 1.19.1 `query_points`/`upload_points`/`MatchAny` API identical to SPK-02-measured behaviour [ASSUMED] (measured version per ADR-30 is 1.19.1, but re-verify post-install with the parity test) | Standard Stack | Medium — parity test catches it at install time |
| A2 | `manifest.sources[source_id]` carries `doc_length` + section list for checks 4–5 [ASSUMED] (manifest `sources` dict shape partially read; Task 0 verifies keys) | As-built A10 | Low — fallback to `NormalizedDoc`/unbounded |
| A3 | `EVIDENCE_TYPES` re-exported from `payload` (`__all__` unread) [ASSUMED] | As-built A10 | Trivial — import from `registry` instead |
| A4 | Phase 13 `EvidencePackIn`/`FixtureRetriever`/`retrieve()` protocol shapes match D-46 (13-CONTEXT unread in depth this session) [ASSUMED] | Validation Architecture | Medium — conformance tests `importorskip`; planner re-checks 13-CONTEXT D-16/D-57 before finalising pack field names |
| A5 | `resolve_quote` + `NormalizedDoc.full_text` coordinates equal payload `char_start/char_end` basis [ASSUMED] (D-40 asserts; 11-19 summary corroborates) | Gold tooling | Low — `test_spans_resolve_against_normalized_corpus` verifies |
| A6 | networkx latest 3.x keeps `MultiDiGraph` + BFS API stable [ASSUMED] | Standard Stack | Low — pin `<4`, BFS via documented `bfs_edges` |

## Open Questions
1. **Q1 (BLOCKING, U-1/Q-J gold authorship):** student-authored (default, tooling-only) vs AI-assisted drafting (+ VI translations split)? What we know: tooling + independence rule + generated label machinery (D-37/D-40/D-42). Unclear: the user's choice. Recommendation: ask at 12-10 start (after tooling lands, before any authoring); record in SUMMARY + manifest; nothing authored before the answer.
2. **Q2 (BLOCKING, install approval):** approve `pip install -e "../ai[rag]"` (qdrant-client 1.19.1 + networkx 3.x) in `src/backend/.venv`? What we know: PyPI verified, SUS-only-on-telemetry, Apache-2.0/BSD, SPK-02 precedent. Recommendation: approval-gated plan with `checkpoint:human-verify`; `NumpyVectorStore` work proceeds regardless; Qdrant tests skip-until-installed (not fail) via `importorskip`.
3. **Q3 (planner decides):** new `rag` extra vs extending `rag-build`? Recommendation: new `rag` extra (runtime vs build-time separation); record in ADR-36-class ADR.
4. **Q4 (planner verifies in Task 0):** exact `manifest.sources[source_id]` keys (`source_version`, `source_sha256`, `doc_length`, sections?) and `CompiledNode.task_labels`/`alias_keys` field names; `EVIDENCE_TYPES` re-export; `truncate:false` in `OllamaEmbedder.embed_queries`; `read_index_manifest` publication-only behaviour. All are read-and-record tasks, not unknowns.
5. **Q5 (deferred to 11-31):** real `idx_…`, normalized corpus, Ollama + bge-m3 digest, supervisor sign (11-28 Task 3), KG v1 (11-30). Phase 12 R-plans `depends_on` 11-31; no Phase 12 plan duplicates that work.

## Environment Availability
| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python venv `src/backend/.venv` | everything | ✓ | 3.12 (numpy 2.5.3, pydantic 2.14.0, httpx 0.28.1, networkx 3.7 undeclared) | — |
| `qdrant-client` | `QdrantMemoryStore` (RET-03 I,S) | ✗ (`ModuleNotFoundError` confirmed) | 1.19.1 on PyPI, py≥3.10 | `NumpyVectorStore` for algorithm work; Qdrant tests `importorskip` until approved install |
| `networkx` declared | `kg_runtime` | ⚠ importable 3.7, undeclared | pin `>=3.6,<4` in `rag` extra | pure-Python BFS fallback (avoid; pin instead) |
| Ollama + bge-m3:567m | R runs (RET-03 R) | ✗ (`command -v ollama` absent) | digest `79076464…2837e43f2146bab` | `FakeHashEmbedder` (dim 256) for all I/S |
| Real RAG index + normalized corpus | R runs, gold spans | ✗ (11-29..11-31 pending) | — | `build_synthetic_index` (6-source Phase 11 corpus + Phase 12's own 4-source corpus) |
| `model_confidence` (Phase 7) | CLI `--result` | ✗ (no Phase 7 code) | — | exit-2 stub + `--confidence X --calibrated` |
| torch in API process | must stay absent | ✓ absent (guard green) | — | — |
| `portalocker`/`grpcio` | qdrant install deps | ✗ (arrive with install) | — | — |

**Missing with fallback:** qdrant-client (numpy fallback), Ollama/bge-m3 (fake), real index (synthetic), model_confidence (stub). **Missing blocking:** none for I/S; R-gates wait on 11-31 + Q-J + install approval.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest ≥8.0 (`dev` extra) |
| Config file | `src/ai/pyproject.toml` (`[tool.pytest.ini_options]`: `testpaths=["tests"]`, `addopts="-ra -q -m 'not ollama'"`, `ollama` marker registered) |
| Quick run command | `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_retrieval_*.py tests/test_eval_gold_set.py` |
| Full suite command | `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (+ backend + experiments suites per plan) |
| Estimated runtime | ~60–120 s synthetic (no Ollama); live `-m ollama` ≈5–10 min |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| RET-01 | plan hash deterministic across processes | unit | `pytest tests/test_retrieval_query_formulation.py::test_plan_hash_deterministic_across_processes -x` | ❌ Wave 0 |
| RET-01 | calibrated-low adds differential only; uncalibrated adds none | unit | `pytest tests/test_retrieval_query_formulation.py -k "differential or uncalibrated"` | ❌ Wave 0 |
| RET-01 | templates validate; sha pinned to qf_version | unit | `pytest tests/test_retrieval_templates.py -x` | ❌ Wave 0 |
| RET-01 | confidence-derived text has no forbidden EN/VI terms | unit (grid) | `pytest tests/test_retrieval_forbidden_terms.py -x` | ❌ Wave 0 |
| RET-02 | VI NFD/tone variants + marker variants link; p40≠p400; longest-wins | unit | `pytest tests/test_retrieval_linking.py -x` | ❌ Wave 0 |
| RET-02 | alias parity never skipped; collisions same-outcome compile/open/link; no `ambiguous_ok` | unit | `pytest tests/test_retrieval_linking.py -k "parity or collision or ambiguous"` | ❌ Wave 0 (fixtures exist ✅) |
| RET-02 | only `/api/tags`+`/api/embed` called; `insufficient_evidence/no_question_match` | unit | `pytest tests/test_retrieval_retriever.py -k "endpoints or no_question_match"` | ❌ Wave 0 |
| RET-03 | Qdrant↔numpy parity; tie determinism; hydrate+filters | unit | `pytest tests/test_retrieval_vector_store.py -x` | ❌ Wave 0 |
| RET-03 | failure matrix identical through wrapper (23 cases) + delegate-spy + signature pin | unit | `pytest tests/test_retrieval_index_open.py -x` | ❌ Wave 0 (matrix exists ✅ in Phase 11) |
| RET-03 | one batched embed call; bad shape/norm → `embedder_mismatch`; unreachable → `llm_unavailable` | unit (MockTransport) | `pytest tests/test_retrieval_embedding.py -x` | ❌ Wave 0 |
| RET-03 | 11 reason codes; first-fails-wins; revocation-without-rebuild; question-linked label exception | unit | `pytest tests/test_retrieval_provenance.py -x` | ❌ Wave 0 |
| RET-03 | RRF hand vectors; ties; order-independence | unit | `pytest tests/test_retrieval_fusion.py -x` | ❌ Wave 0 |
| RET-03 | facet-first/score-fill; caps; dedup; budget accounting | unit | `pytest tests/test_retrieval_selection.py -x` | ❌ Wave 0 |
| RET-03 | 3 intents ok; backed-facts invariant; determinism; modes; trace↔pack; Phase-13 protocol map | unit | `pytest tests/test_retrieval_retriever.py -x` | ❌ Wave 0 |
| RET-03 | pack schema/contiguity; content-sha sans timings; evidence_io round-trip + parity + stdlib-only | unit | `pytest tests/test_retrieval_evidence_pack.py -x` | ❌ Wave 0 |
| RET-03 R | real index opens pinned; dev runs 100% provenance; VI links; plan-hash ×3; smoke JSON text-free | live (`-m ollama`) | `pytest -m ollama tests/test_retrieval_live_ollama.py` + `python experiments/benchmarks/retrieval_real_smoke.py --gold-dir knowledge/eval/gold_v1 --split dev --repeat 3` | ❌ Wave 0 (blocked on 11-31 + gold freeze) |
| RET-04 | CLI search/formulate/delegate/gates/exits; gold-freeze refusal; lease exits | subprocess | `pytest tests/test_retrieval_cli.py -x` | ❌ Wave 0 |
| RET-04 | no torch (+qdrant only post-store); testing never in prod; foundation light | subprocess guard | `pytest tests/test_retrieval_import_guard.py -x` | ❌ Wave 0 |
| RET-04 | backend API process lacks torch/timm/qdrant_client/weasyprint | subprocess | `pytest -q tests/test_analysis_api.py -k does_not_import` (backend) | ✅ exists (verify-only) |
| RET-04 | every reason code / index-failure reason / drop stage exercised (meta) | meta | `pytest tests/test_retrieval_suite_coverage.py -x` | ❌ Wave 0 |
| RET-05 | gold schema/counts/parallels/split-determinism/spans/manifest/sha/freeze/drafted_by/label/limitations/qrels/Phase-17 fields | unit | `pytest tests/test_eval_gold_set.py -x` | ❌ Wave 0 |
| RET-05 | golden packs byte-identical; schema snapshot; both-way Phase-13 conformance (`importorskip`); canonical bytes pinned | unit | `pytest tests/test_retrieval_golden_packs.py tests/test_retrieval_version_pins.py -x` | ❌ Wave 0 |
| RET-05 | smoke-script honesty (synthetic flag, freeze gate, no text, τ-rule dev-only) | unit | `pytest experiments/tests/test_retrieval_smoke_script.py -x` | ❌ Wave 0 |

### Sampling Rate
- **Per task commit:** quick run command above
- **Per wave merge:** full `src/ai` suite + backend guard test
- **Phase gate:** all suites green (wsi_ai, backend, experiments; vitest/Playwright unchanged-but-green) before `/gsd:verify-work`

### Wave 0 Gaps
- [ ] `src/ai/tests/test_retrieval_{config,linking,templates,query_formulation,forbidden_terms,import_guard}.py` — RET-01/02/04 (12-01)
- [ ] `src/ai/tests/test_retrieval_{vector_store,embedding,index_open,kg_expansion,fusion,provenance,selection,retriever,evidence_pack,cli}.py` — RET-03/04 (12-04..12-07)
- [ ] `src/ai/tests/{test_eval_gold_set,test_retrieval_suite_coverage,test_retrieval_golden_packs,test_retrieval_version_pins,test_retrieval_live_ollama}.py` + fixtures — RET-05/R (12-08..12-11)
- [ ] `experiments/tests/test_retrieval_smoke_script.py` + `experiments/benchmarks/retrieval_real_smoke.py` — R (12-11)
- [ ] `src/ai/tests/fixtures/{retrieval,gold}/` + `wsi_ai/retrieval/testing/{corpus,regen_golden}` — shared fixtures (12-01/12-07/12-08)
- [ ] Framework install: `pip install -e "../ai[rag]"` — approval-gated (Q2); tests skip-via-`importorskip` until present
- [ ] `src/backend/tests/test_paths_parity.py` extension row exists pattern (05 D-03) — append `RetrievalSettings` cells (12-01)

*(No other gaps: pytest, `ollama` marker, `testpaths`, backend guard, Phase 11 matrix/fixtures all exist.)*

## Security Domain

ASVS L1 (`security_asvs_level: 1`, block on `high`). Phase 12 is a local-only library + CLI (no network listener, no auth, no sessions).

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | local CLI; no users |
| V3 Session Management | no | stateless per-call hydration |
| V4 Access Control | partial | `--out` confined to `experiments_runs_dir()`; synthetic switch env-only (no CLI flag to escalate) |
| V5 Input Validation | yes | pydantic `extra="forbid"` everywhere (request, templates, pack, gold); ID regexes; `question_max_chars`; 300-char gold cap |
| V6 Cryptography | no new crypto | sha256 canonical hashes only; digest comparisons with `hmac.compare_digest` where timing matters (embedder digest) |
| V14 Configuration | yes | strict unknown-`WSI_RAG_*` rejection; absolute-only dirs; loopback-only Ollama host |

### Known Threat Patterns
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Licensed chunk text committed to git (NHS grounding-only, CC BY-NC-ND) | Information Disclosure (high) | smoke/`run.json` hold IDs+hashes only; `--out` under git-ignored `experiments/runs/`; `scan_public_payload(forbid_internal_ids=True)` tests; 300-char + `quote_in_repo` gates on gold |
| Heavy imports in API process (torch/qdrant) → memory/latency blowup | Denial of Service | lazy imports + subprocess guards + existing backend assertion |
| Path traversal via `--out`/indexes-dir | Tampering | `assert_run_dir_allowed`, absolute-only env, `_fsio.ensure_within`-class confinement |
| Host exfiltration via error messages | Information Disclosure | static error strings without host URL (11-07 precedent); `resolved_paths` to stderr only, never packs |
| Prompt/quote injection via question text | Injection | NFC/invisible-strip + 500-char-class caps; question text hashed, never executed; Phase 13 sanitiser runs first in production |
| Stale-index fallback serving wrong evidence | Tampering | never fall back to another index (D-20); `retrieval_signature` exposed for Phase 13 cache invalidation |
| Supervisor/student decisions forged by executor | Repudiation | executor never writes approvals/authorship; `drafted_by` + attestations are human-signed (11-28 precedent, Q-J) |

## Recommended Plan Split

CONTEXT proposes 3 plans, but project granularity is `fine` and Phase 11 shipped 32 plans. Recommend **12 plans in 6 waves** (each ≤3 tasks, one concern each; autonomous unless marked HUMAN):

| Plan | Concern | Depends on | Gate |
|------|---------|------------|------|
| 12-01 | Task-0 interface audit + skeleton (`__init__`, `errors`, `config`, `canonical`, `evidence_io` canonical-only), `templates.yaml` stub? no — `knowledge_io` adapter, `wsi_ai/__init__` docstring, paths-parity row, `test_retrieval_{config,import_guard}` | 05-04, 11-01, 11-03 | autonomous |
| 12-02 | Text adoption + `linking` + `kg_runtime` load/neighbours/roots + `test_retrieval_linking` (parity, pairs, collisions) | 12-01 | autonomous |
| 12-03 | `templates.py` + `templates.yaml` + `forbidden_terms` + `request` + `query_formulation` + CLI `formulate/link/check-templates` + formulation/forbidden tests | 12-01, 12-02 | autonomous |
| 12-04 | **HUMAN checkpoint:** approve `rag` extra + `pip install -e "../ai[rag]"**; `vector_store.py` (Qdrant + Numpy double) + parity/tie/filter tests (`importorskip` until installed) | 12-01 | human-verify + approval |
| 12-05 | `embedding.py` (`make_query_embedder` per A12) + `index.py` wrapper + `testing/synthetic.py` + failure-matrix/delegation/signature tests | 12-01, 11-04 | autonomous (Qdrant tests need 12-04) |
| 12-06 | `kg_runtime.expand` + `fusion.py` + `provenance.py` + `selection.py` + expansion/fusion/provenance/selection tests | 12-03, 12-05 | autonomous |
| 12-07 | `evidence_pack.py` + `retriever.py` + `evidence_io` RW + CLI `search/open` + delegation + guards + retriever/pack/cli tests | 12-04, 12-05, 12-06 | autonomous |
| 12-08 | Synthetic suite completion: coverage meta-tests, `regen_golden`, golden packs + schema snapshot, version pins, both-way Phase-13 conformance, byte tests | 12-07 | autonomous |
| 12-09 | `evaluation/gold.py` tooling (models, loader, label gen, qrels, `find-quote/resolve/validate/split/freeze/stats`) + mini-gold fixture tests | 11-02, 11-03 (parallel with 12-01) | autonomous |
| 12-10 | **HUMAN checkpoint Q-J/U-1** → author groups/nuggets/questions/report items → PROTOCOL.md → student sign-off → `split`+`freeze` → commit | 12-09, 12-07 (signature final) | blocking-human |
| 12-11 | **HUMAN checkpoint (live env):** smoke script + `test_retrieval_live_ollama` + SC-1 ×2 via knowledge CLI on real index → `retrieval_real_smoke.json` | 12-08, 12-10, 11-31 | human-action |
| 12-12 | Docs (ARCHITECTURE/DEV_GUIDE/TODO/AGENTS/`__init__` docstring/polish) + ADRs (next free ≥ADR-36; ADR-25 stays Phase 14's) + counts | 12-08, 12-10, 12-11 | autonomous |

Wave order: {12-01, 12-09} → {12-02, 12-03, 12-04, 12-05} → {12-06} → {12-07} → {12-08, 12-10*} → {12-11} → {12-12}. (*12-10 starts after Q-J answer; drafting is human-paced, tooling support only.) R-level work (12-11) is last and blocked on 11-31; everything else runs on synthetic + fake today.

## Project Constraints (from AGENTS.md)
- Formats `.svs/.tif/.tiff`; coordinates = level-0 pixels, top-left origin.
- IDs, never paths, in APIs (`slide_id`, `extraction_id`, … `index_id`); outputs use `patient_key`; TCGA names/paths never exposed — payloads through `wsi_ai.privacy`.
- MPP/magnification from metadata only; never assume 40×.
- One implementation in `wsi_ai`; backend orchestrates; `experiments/` imports. FastAPI must not import torch (tested) — extended: nor `qdrant_client` (tested).
- Heavy AI work only in worker processes; max 1 concurrent default.
- Phase 2 manifests only via `patch_manifest.py` (analogy: Phase 11 readers/index files only via `knowledge_io.py`).
- Feature caches keyed version+manifest+weights+preprocessing, atomic, row-aligned (analogy: `row i == manifest row i` for `vectors.npy` — the opener guarantees; never re-sort).
- Encoder `resnet50_trunc_imagenet` is a baseline, not pathology FM. Analogue: `FakeHashEmbedder` is a test double — never reported as quality (R-23/D-45).
- Models only from trusted registry, `weights_only`, contract-checked. Analogue: indexes only via verified opener; "Model unavailable" ↔ `index_unavailable`/`index_incompatible` honesty states.
- Labels: explicit config + validated CSV, patient-grouped; test evaluated once. Analogue: gold frozen before tuning; test split run once (Phase 17); Phase 12 never runs test qids.
- Synthetic fixtures never reported as performance.
- Paths from `WSI_*` (absolute only) or repo root; never CWD-relative.
- Never commit secrets/patient data/slides/embeddings/checkpoints. Extended: never commit chunk text/quotes (licence); smoke JSON IDs+hashes only.

## Sources
### Primary (HIGH confidence)
- Landed source read this session: `src/ai/wsi_ai/text/normalize.py`, `knowledge/{registry,index_store,index_files,errors,embedders,payload,kg,quotes,index_build,settings,identity,ids,canonical,chunking,index_refs,cli,normalizers/model,_index_checks,_fsio}`, `knowledge/testing/{__init__,synthetic,index_corruptions}`, `runtime/{paths,gpu_lease,gpu_session}`, `inference/results.py`, `privacy.py`, `__init__.py`, `src/ai/pyproject.toml`, `src/ai/tests/test_knowledge_import_guard.py`, `src/backend/tests/test_analysis_api.py`
- Phase 11 SUMMARies 11-01..11-27 + commit `0615ef7` (11-28 Task 2) + 11-29/30/31/32 PLANs
- `experiments/spikes/spike_qdrant_memory.py` + `experiments/benchmarks/qdrant_memory.json` (SPK-02/ADR-30)
- Legitimacy seam: `gsd_run query package-legitimacy check --ecosystem pypi qdrant-client networkx`
### Secondary (MEDIUM confidence)
- [CITED: https://pypi.org/pypi/qdrant-client/json] — 1.19.1 latest, requires_python `>=3.10`, deps, Apache-2.0, official repo URL
### Tertiary (LOW confidence)
- RRF k=60 semantics per Cormack et al. 2009 [ASSUMED as cited in CONTEXT — hand vectors pinned as oracles, not re-derived]
- networkx/httpxMockTransport API details [ASSUMED — trivial, caught by tests]

## Metadata
**Confidence breakdown:**
- Standard stack: HIGH — in-repo measurement (SPK-02) + PyPI verification + legitimacy seam
- Architecture: HIGH — as-built audit of every seam file this session
- Pitfalls: HIGH — derived from landed code shapes (A-checks) + measured spike behaviour
- Gold tooling: MEDIUM — depends on 11-29 normalised corpus (pending) + Phase 13 read-model (assumed, A4)

**Research date:** 2026-10-19
**Valid until:** 2026-11-18 (stable domain; re-verify A4/A12 constructor details at execution Task 0)






