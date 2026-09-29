# Phase 12: GraphRAG retrieval - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** RET-01, RET-02, RET-03, RET-04, RET-05 · **Honesty target:** RET-01, RET-02 and RET-04 are IMPLEMENTED + SYNTHETIC-TESTED. RET-03 is I + S + REAL-VERIFIED: the retrieval mechanics (provenance, backed facts, determinism) are verified on the real active index with the pinned bge-m3. It makes **no retrieval-quality claim**; that belongs to Phase 17. RET-05 is IMPLEMENTED: authored, validated and frozen, with a **truthful authorship label** (R-38, Q-J): "student-authored" by default, or "drafted with AI assistance and reviewed/edited by the student" if the user chooses AI drafting; "not clinician-validated" always. · **Depends on** (plan-level `depends_on` in the plan breakdown, R-37): Phase 11 (hard: registry and `is_fixture_source`, `wsi_ai/text/normalize.py`, `chunk-payload/1.0`, compiled KG, embedders, index store and CLI, normalised corpus; plans 11-01..11-04); Phase 5 (hard, always earlier in the execution order: `GpuLease` and `wsi_ai/runtime/paths.py`, plan 05-04); Phase 4 (qdrant-client installed, `bge-m3:567m` pulled, SPK-02 numbers still **to be measured**, plan 04-03). Soft: Phase 6 (canonical `task_id = tcga_nsclc_luad_lusc`) and Phase 7 (`wsi_ai.inference.results.model_confidence`, R-30; used by CLI `--result` only, Track A may land later).
**Revision 2026-09-29:** applies `12-REVIEW-ISSUES.json` and SUMMARY R-25..R-40. The main changes: the gold-set authorship is a blocking user decision (Q-J) and defaults to the student; parameter decisions come from dev items only; there is one alias normaliser (Phase 11's, R-31); the confidence comes from R-30's helper; plans have per-plan waves and explicit `depends_on`.
**Reconciliation 2026-09-29:** applies SUMMARY R-41..R-51 from the cross-phase review (`.planning/reviews/2026-09-29-cross-phase/`, `12-REVIEWS.md`) and the reconciled 11-CONTEXT; these win over any older wording below. XR-04/XR-06/XR-10 (R-46): `open_rag_index(settings, index_id=None, *, embedder=None)` stays, delegates every artifact check to Phase 11's public opener, re-exports Phase 11's exception classes and adds only the query-template check and Qdrant hydration; D-06 states exactly what Phase 14 passes (D-06, D-08, D-20, D-23). XR-08 (R-42): absolute-only `WSI_*` directory values and `data_root()` naming (D-05, D-06). XR-14 (R-48): no `ambiguous_ok` (D-12). XR-16 (R-50): Phase 12 owns `wsi_ai/evidence_io.py` as the only `evidence.json` I/O, with consumer obligations and a round-trip test (D-34, D-46).

<domain>
## Phase Boundary

**What this phase delivers** (paper steps 2–5, PAPER.md §5; SUMMARY R-13, R-14):
- **Torch-free package `wsi_ai.retrieval`.** It contains:
  - the request contract;
  - deterministic query formulation `qf-1.0.0` from `knowledge/queries/templates.yaml`;
  - EN/VI question normalisation (with Phase 11's R-31 primitives) and KG alias linking;
  - index opening through Phase 11's public verified opener, plus the query-template check (R-46);
  - a `VectorStore` protocol with `QdrantMemoryStore`, hydrated from the Phase 11 index files;
  - one embedding call per request;
  - KG expansion by intent;
  - weighted RRF (k=60);
  - 10 provenance checks with reason codes;
  - deduplication and a facet-first budget;
  - backed KG facts;
  - `EvidencePack 1.0` and `evidence.json`;
  - the `mode`/trace hooks Phase 17 needs.
- **A neutral, stdlib-only `wsi_ai/evidence_io.py`**: canonical pack bytes and the `evidence.json` reader and writer, the **only** code that reads or writes `evidence.json` (R-50). Phases 13 and 14 import it without importing `wsi_ai.retrieval` (D-34).
- **No text normaliser of its own.** All NFC, invisible-character, tone, casefold, stripped-key and `alias_key` logic is imported from Phase 11's `wsi_ai/text/normalize.py` (R-31).
- **CLI** `python -m wsi_ai.retrieval.cli`. Phase 11's index CLI already ships the `index search` forwarding stub that delegates to it (11 D-40); Phase 12 does not edit that CLI.
- **Synthetic test assets:** a synthetic retrieval corpus, test doubles (`wsi_ai.retrieval.testing`), the full synthetic suite, golden packs and a JSON-schema snapshot.
- **Gold set v1** in `knowledge/eval/gold_v1/`, with its `PROTOCOL.md`, the `gold-set/1.0` and `qrels/1.0` schemas, and the authoring **tooling** in `wsi_ai.evaluation.gold`: loader, quote finder, span resolver, validators, split and freeze. By default the student writes the questions and nuggets (Q-J, R-38).
- **REAL-VERIFIED run of the retrieval mechanics** on the real index. It runs after the gold set is frozen. Parameter decisions use dev items only. Output: `experiments/benchmarks/retrieval_real_smoke.json`, which holds IDs, counts and hashes only.

**Not in this phase:**
- **Phase 11** owns the corpus, registry (including `is_fixture_source`, R-32), normalisers, `wsi_ai/text/normalize.py` (R-31), chunker, payload, KG YAML and compile (including alias-collision rejection, R-48), embedders, and index build/verify/activate/prune. It also owns **every** artifact, identity, hash, schema, fixture and embedder-digest check at index open and the exception classes `IndexUnavailableError`, `IndexIncompatibleError` and `EmbedderUnavailableError` with their reason codes (R-46; 11 D-06, D-39). Phase 12 changes no KG content, alias, chunk or index.
- **Phase 13** owns:
  - GroundedInput;
  - the prompt-time evidence screen (instruction-like text, inline doses, UK numbers; 13 D-18);
  - merging the summary and next_steps packs (13 D-17);
  - citation validation;
  - the `FixtureRetriever` used by generation and app tests (13 D-57; its sources use the `synthetic_fixture_*` prefix, R-32). Phase 12 does **not** create a second one. 14 D-01 correctly lists it under P13; any older text that lists it under P12 is wrong.
- **Phase 14** owns:
  - the job kinds `insight_report` and `insight_followup`;
  - lease holding in jobs and the worker adapter;
  - `GET /api/evidence/{index_id}/chunks/{chunk_id}`;
  - the `index.*` states of `/api/assistant/status`;
  - the backend Settings;
  - the FORBIDDEN_MODULES import guard.
- **Phase 17** owns pooling and qrels labelling, the IR metrics, dev tuning of τ, the weights and `k_vec`, the embedder A/B, the BM25 baseline B0, the one-time test run, latency P8, the KG semantic audit and the safety suite.
- **v2:** a reranker (V2-05), `QdrantServerStore`, and any LLM translation in the retrieval path.

</domain>

<decisions>
## Implementation Decisions

### A. Seams, precedence, layout

- **D-01 Layout.** `src/ai/wsi_ai/retrieval/` contains:
  - `__init__.py`: `RETRIEVER_VERSION = "graphrag-rrf-1.0.0"`, `EVIDENCE_PACK_SCHEMA = "evidence-pack/1.0"`, `SUPPORTED_QF_VERSIONS = ("qf-1.0.0",)`, a docstring, and **no eager submodule imports**. A PEP 562 module-level `__getattr__` lazily resolves `open_rag_index` (from `index`) and `GraphRAGRetriever` (from `retriever`), so `from wsi_ai.retrieval import open_rag_index` works while a plain `import wsi_ai.retrieval` loads nothing else (import-guard test). The canonical paths remain `wsi_ai.retrieval.index.open_rag_index` and `wsi_ai.retrieval.retriever.GraphRAGRetriever`.
  - The modules `errors` (it defines only the retrieval-specific classes and re-exports Phase 11's index exception classes, D-08), `config`, `canonical`, `knowledge_io`, `request`, `templates`, `forbidden_terms`, `linking`, `kg_runtime`, `query_formulation`, `embedding`, `vector_store`, `index`, `fusion`, `provenance`, `selection`, `evidence_pack`, `retriever` and `cli`. `knowledge_io` is the **only** module that imports `wsi_ai.knowledge.*`. `linking`, `request` and `forbidden_terms` import `wsi_ai.text.normalize` (Phase 11, R-31) directly.
  - `testing/{__init__,fakes,synthetic,regen_golden}.py` and `testing/corpus/**` (package data).

  Also new: `src/ai/wsi_ai/evidence_io.py` (D-34) and `src/ai/wsi_ai/evaluation/gold.py` (D-36–D-42). Phase 12 creates **no** `wsi_ai/text/*` module (R-31).
- **D-02 Import rules.**
  - Nothing under `wsi_ai.retrieval`, `wsi_ai.evidence_io` or `wsi_ai.evaluation.gold` imports torch, torchvision, timm, transformers, sentence_transformers, weasyprint or `wsi_ai.generation`.
  - `qdrant_client` is imported only inside `QdrantMemoryStore.__init__`, and `networkx` only inside `kg_runtime.load_kg`.
  - `request`, `templates`, `linking`, `forbidden_terms`, `query_formulation` and `evidence_pack` use only stdlib, pydantic, PyYAML and `wsi_ai.text.normalize`. `wsi_ai.evidence_io` uses only the stdlib.
  - The FastAPI process never imports `wsi_ai.retrieval` (R-01; 14 D-02 allowlist).
  - The retrieval code calls only the Ollama endpoints `/api/tags` and `/api/embed`, never `/api/chat`, `/api/generate` or `/api/pull`. There is no LLM translation (RET-02).
- **D-03 Precedence.** SUMMARY R-xx and the neighbouring contexts override RETRIEVAL.md. The cross-phase decisions R-25..R-40 override everything else, including this file's first draft: R-25 (paths), R-26 (lease), R-30 (confidence), R-31 (normaliser), R-32 (fixture sources), R-33 (`ollama` marker), R-37 (waves), R-38 (gold label) and R-40 (test isolation). The contract reconciliation R-41..R-51 (2026-09-29) wins in turn over any older wording here, in particular R-42 (absolute-only paths), R-46 (index verification owned by Phase 11), R-48 (no alias exceptions) and R-50 (evidence I/O).
  - Chunk sizes: 380/500 → 320/420 (R-13). Budgeting uses the payload's `token_count_est`.
  - Job and routes: the job type `insight` and `/api/slides/{id}/insight` (§2) → Phase 14's `insight_report`/`insight_followup` and its routes.
  - Output directory: `…/insight/` → `data/processed/<slide>/insights/` (R-03).
  - Raw corpus layout: `raw/<source_id>/<sha256>.<ext>` → `raw/<source_id>/<source_version>/` (CORPUS §5.1).
  - Qrels: the quote-based qrels of §11 → span nuggets (EVALUATION §4.1) plus `qrels/1.0` (D-41).
  - Gold-set location: `experiments/eval_sets/rag_gold_v1/` → `knowledge/eval/gold_v1/` (R-03, RET-05, 17 D-12).
  - CODEBASE §4.2 option D (`wsi_ai/rag`, Q&A in the API process, `kbi_` IDs) is superseded by R-01, R-03 and R-13.
  - `index search` (§10.3) is implemented in `wsi_ai.retrieval.cli` and delegated from the Phase 11 index CLI (D-35).
  - The point-ID namespace left unspecified in §6.3 is fixed in D-22.
- **D-04 Dependencies** (`src/ai/pyproject.toml`):
  - The `rag` extra holds `"qdrant-client>=1.19.1,<1.20"` and `"networkx>=3.6"` (extend Phase 11's extra if it exists).
  - `pydantic>=2.6` and `httpx>=0.27` are **added as core dependencies unless Phase 4, 11 or 13 already did**. Today neither is in `src/ai/pyproject.toml:11-19`; both are backend dependencies.
  - Package data: `"wsi_ai.retrieval" = ["testing/corpus/**/*"]`.
  - Pytest marker (R-33): 11-01 registers `ollama` first, with 13 D-04's exact text `"ollama: needs a live local Ollama with the pinned model; run with -m ollama"` and `addopts = "-ra -q -m 'not ollama'"` (11 D-04). Phase 12 keeps that single entry and only registers it, with the same text, if Task 0 finds it missing. An environment variable is at most a secondary guard.
  - The backend `pyproject.toml` is not changed here; Phase 14 changes it.
  - No other packages. A venv check while this context was written found qdrant-client MISSING, which Phase 4 installs, while networkx 3.6.1, httpx 0.28.1 and pydantic 2.13.5 were present.
- **D-05 Consumed interfaces** (reconciled 2026-09-29). The reconciled `11-CONTEXT.md` D-02 interface ledger is now the authority for every Phase 11 name, and 05-CONTEXT D-01 for the paths API; the table restates the names Phase 12 uses, so nothing here is a guess any more. Task 0 of 12-01 still checks them against the landed code and records the result in `12-01-SUMMARY.md`. Only `knowledge_io.py` adapts to them. A missing capability is added in the owning module, with a test in that module's test file (one-implementation rule): a missing collision category goes into Phase 11's `kg.py`, a missing index check into Phase 11's `_index_checks.py` with a row in its failure matrix, and never into `wsi_ai.retrieval`.

  | Owner (plan) | Interface | Used by |
  |---|---|---|
  | P11 (11-01) | `wsi_ai.text.normalize.{nfc, strip_invisible, unify_hyphens, collapse_ws, clean_text, canonical_vi_tones, strip_vi_diacritics, fold, alias_key, stripped_alias_key, alias_keys, syllable_count, TEXTNORM_VERSION}` (R-31; 11 D-07) | D-11, D-12, D-13, D-18 |
  | P11 (11-03) | The KG compile **fails the build** on every per-language, cross-language and stripped-key alias collision, with **no exception** (R-31, R-48; 11 D-08). Two-node fixtures: `src/ai/tests/fixtures/knowledge/alias_collisions/{per_language,cross_language,stripped_key}.kg.yaml` | D-12 |
  | P11 (11-01) | `wsi_ai.knowledge.registry.{load_registry, Registry, SourceEntry, SnapshotEntry, is_fixture_source, synthetic_corpus_allowed, FIXTURE_SOURCE_PREFIXES}` (R-32; 11 D-10, D-13) | D-06, D-21, D-26 check 1, D-33, D-40 |
  | P11 (11-04) | `wsi_ai.knowledge.index_store.{open_verified_index, OpenedRagIndex, verify_index, VerifyReport}` and `wsi_ai.knowledge.index_files.{INDEX_ID_PATTERN, IndexManifest, read_active_index, read_index_manifest, read_chunk, iter_chunk_rows, read_sources_snapshot, list_indexes, load_vectors}`. Phase 11's opener performs **all** artifact, identity, hash, schema, fixture and embedder-digest checks (11 D-39 checks 1–12, R-46) | D-20, D-21 |
  | P11 (11-01, 11-04) | `wsi_ai.knowledge.errors.{IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError}` with their reason codes (11 D-06), re-exported unchanged (D-08) | D-08, D-20, D-23 |
  | P11 (11-04) | `wsi_ai.knowledge.testing.{build_synthetic_index, SyntheticIndex, SYNTHETIC_CORPUS_DIR, INDEX_CORRUPTION_CASES, apply_index_corruption}` (11 D-39, D-42) | D-20, D-43 |
  | P11 (11-04) | Layout (11 D-36): `active.json` (`rag-active/1.0`); `idx_<16hex>/{index_manifest.json, chunks.jsonl, vectors.npy, kg.json, sources.json, corpus_report.json}`; manifest `index-manifest/1.0` with `status`, `identity`, `files{name: sha256}`, `counts.n_chunks`, `embedder{key, provider, model, digest, dim, max_tokens, query_template, document_template}`, `payload_schema_version`, `kg_schema_version`, `kg_version`, `corpus_version`, `topics[]` and `sources{id: {source_version, source_sha256, doc_id, full_text_sha256, doc_length, sections, …}}`; `WSI_RAG_INDEX_ID` takes precedence over `active.json` | D-06, D-20, D-26 |
  | P11 (11-04) | Index CLI `python -m wsi_ai.knowledge.cli index {build, verify, list, activate, prune, report, search}`. `index search` is Phase 11's forwarding stub: it lazily imports `wsi_ai.retrieval.cli` and calls `main(["search", *argv])`, exiting 2 `retrieval_unavailable` if the module is absent (11 D-40). The build API is `wsi_ai.knowledge.index_build.{BuildRequest, build_index, BuildResult}` | D-35, D-43 |
  | P11 (11-03) | `wsi_ai.knowledge.payload.{ChunkPayload, PAYLOAD_SCHEMA, TOPICS, EVIDENCE_TYPES}` (`chunk-payload/1.0`, 11 D-28); `wsi_ai.knowledge.ids.{CHUNK_ID_PATTERN, DOC_ID_PATTERN, compute_chunk_id, compute_doc_id}`; `wsi_ai.knowledge.canonical.{canonical_json_bytes, sha256_hex}` | D-15, D-26, D-33 |
  | P11 (11-03) | `wsi_ai.knowledge.kg.{KnowledgeGraphFile, CompiledKG, NODE_TYPES, RELATIONS, validate_kg, compile_kg, validate_compiled_kg}`; `kg.json` (`kg-compiled/1.0`, 11 D-32): nodes `{id, type, name{en,vi}, aliases{en[],vi[]}, task_labels, codes, alias_keys}` (no `ambiguous_ok`), active and retired edges with `evidence[…]` and `evidence_chunk_ids[]`, `alias_index{key: {node_id, langs[], kind}}` | D-12, D-24, D-26 check 10 |
  | P11 (11-04) | `wsi_ai.knowledge.embedders.{EmbedderSpec, EMBEDDER_SPECS, Embedder, OllamaEmbedder, FakeHashEmbedder, make_embedder}`; `Embedder` has `spec`, `verify()` and `embed_queries(texts) -> float32[n, d]` (one request) (11 D-34) | D-20, D-23 |
  | P11 (11-02, 11-03) | `wsi_ai.knowledge.normalizers.model.{NormalizedDoc, load_normalized_doc}` over `data/knowledge/normalized/<source_id>/<source_version>/doc.json`; `wsi_ai.knowledge.quotes.{resolve_quote, QuoteSpan, QuoteUnresolvedError, QuoteAmbiguousError}` | D-40 |
  | P5 (05-04) | `wsi_ai.runtime.gpu_lease.{GpuLease, read_holder, unload_ollama_models, check_cuda_headroom}` (R-26); `GpuLease(lock_path, *, holder_kind, holder_id, purpose)` | D-35 |
  | P5 (05-04) + P11 (11-01) | `wsi_ai.runtime.paths.{PathConfigError, repo_root, data_root, jobs_dir, gpu_lock_path, experiments_runs_dir, assert_run_dir_allowed}` (05 D-01), plus `{knowledge_dir, knowledge_data_dir, rag_indexes_dir}`, which 11-01 adds to the same module (R-42; 11 D-05). There is **no** `data_dir()`: the first draft's `data_dir()` means Phase 5's `data_root()` | D-06, D-35, D-44 |
  | P7 (soft) | `wsi_ai.inference.results.model_confidence(result) -> (value: float, calibrated: bool)` (R-30) | D-17, D-35 `--result` |
  | P6 (soft) | `wsi_ai.privacy.scan_public_payload(obj, url_fields=…)` (R-28) | D-34 scan test |
  | P4 (04-03) | The SPK-02 JSON in `experiments/benchmarks/` (qdrant hydrate time, `num_gpu` honoured or not); **not yet measured** | D-23, specifics |

### B. Configuration, errors, hashing

- **D-06 `RetrievalSettings`** (R-25, R-32, R-42, R-46; reconciled 2026-09-29) is a frozen dataclass built only by `RetrievalSettings.from_env(environ: Mapping[str, str] = os.environ, *, indexes_dir: Path | None = None, knowledge_dir: Path | None = None, ollama_host: str | None = None, embed_timeout_s: float | None = None)`.
  - **Paths (R-42).** Every `WSI_*` directory value passes through `expanduser()` and must then be absolute; a relative value raises Phase 5's `PathConfigError`. It is never resolved against the repo root or the CWD. Unset values default to `wsi_ai.runtime.paths.rag_indexes_dir(environ)` and `knowledge_dir(environ)` (Phase 11's additions to Phase 5's module), so `RetrievalSettings` and Phase 11's `KnowledgeSettings` (11 D-05) always resolve to the same directories. The keyword directories (Phase 14's job-spec values) must be absolute too and override the env; a relative one raises `PathConfigError`.
  - **Synthetic switch (R-32).** `allow_synthetic_corpus = wsi_ai.knowledge.registry.synthetic_corpus_allowed(environ)`, which is true only when the given `environ` has `WSI_ALLOW_SYNTHETIC_CORPUS == "1"`. `from_env` has **no keyword** for it, and no CLI flag or function parameter duplicates it. `settings.opener_environ()` returns `{"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}` when it is true and `{}` otherwise; the wrapper passes exactly that to Phase 11's opener, so Phase 11's `synthetic_corpus_allowed` sees the value `from_env` read and nothing else.
  - An unknown `WSI_RAG_*` key raises `ConfigError`, the same strictness as 13 D-05.
  - **What Phase 14 must pass (XR-04, R-46).** Phase 14's worker builds `settings = RetrievalSettings.from_env(environ, indexes_dir=spec["indexes_dir"], knowledge_dir=spec["knowledge_dir"], ollama_host=spec["ollama_host"])` with the absolute directories of its job spec, where `environ` carries `WSI_ALLOW_SYNTHETIC_CORPUS="1"` **only** when Phase 14's own `WSI_ALLOW_SYNTHETIC_CORPUS`-sourced setting is on together with `allow_fake_llm` (Phase 14's rule), i.e. Phase 14 passes its worker process environment (`os.environ`), into which `JobService(worker_env=…)` injects `WSI_ALLOW_SYNTHETIC_CORPUS="1"` only in that test configuration; there is no spec key for the switch (14 D-28). It then calls `open_rag_index(settings, spec["index_id"], embedder=…)`, passing Phase 11's `FakeHashEmbedder` when `query_embedder == "fake"` and `None` otherwise (the wrapper then builds the pinned Ollama query embedder from the manifest, D-20). It passes no directory, host or `allow_synthetic` keyword, never calls Phase 11's opener directly, and maps failures by the re-exported classes' `error_code` and `.reason` (D-08).

  | Field | Env | Default |
  |---|---|---|
  | indexes_dir | `WSI_INDEXES_DIR` | `paths.rag_indexes_dir()` = `data_root()/indexes/rag` |
  | knowledge_dir | `WSI_KNOWLEDGE_DIR` | `paths.knowledge_dir()` = `repo_root()/knowledge` |
  | pinned_index_id | `WSI_RAG_INDEX_ID` | unset (must match `^idx_[0-9a-f]{16}$`) |
  | ollama_host | `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` (loopback only, otherwise `ConfigError`) |
  | embed_timeout_s | `WSI_RAG_EMBED_TIMEOUT_S` | `60` |
  | allow_synthetic_corpus | `WSI_ALLOW_SYNTHETIC_CORPUS` | false. True only for the value `"1"` in the `environ` given to `from_env`. This is **the only switch** that lets an index with fixture or synthetic chunks open (R-32). It is for tests and evaluation only; Phase 14 enforces that the app also needs `allow_fake_llm`. No CLI flag or function keyword duplicates it. |
  | gpu_lock (CLI only) | via `WSI_JOBS_DIR` | `wsi_ai.runtime.paths.gpu_lock_path()` (R-25) |

  The names match 14 D-34. Explicit CLI directory arguments are not env values: following 05 D-01 they may be relative and then resolve against `repo_root()`, never the CWD, and they are made absolute at parse time. Every test builds these settings with a tmp `indexes_dir` and a fixture copy of `knowledge_dir` (R-40); only the opt-in `ollama` tests and the smoke read the real index, read-only. Edits to `.env.example` are the user's job, because a deny rule blocks agents from that file.
- **D-07 `RetrieverConfig`** is a frozen dataclass. It is not read from the environment; Phase 17 tunes it through constructor overrides.

  | Field | Default | Note |
  |---|---|---|
  | mode | `hybrid` | or `vector_only` / `kg_only` (Phase 17 R1/R2) |
  | k_vec / k_vec_overfetch | 20 / 5 | over-fetch, then re-sort and cut (tie safety) |
  | similarity_floor (τ) | 0.40 | bge-m3 cosine; **UNVERIFIED placeholder** |
  | rrf_k | 60 | Cormack, Clarke & Büttcher 2009 |
  | w_question / w_kg | 1.0 / 0.7 | |
  | max_items / max_tokens_est / per_source_cap | 6 / 1800 / 3 | |
  | dedup_span_overlap / dedup_cosine | 0.5 / 0.95 | |
  | kg_terms_cap / max_facts / question_max_chars | 8 / 16 / 1000 | `max_facts` equals the 13 D-14 cap |
  | reranker | `none` | the only value in v1 |

  - `config_sha256 = sha256(canonical_json(asdict(config)))`.
  - `src/ai/tests/fixtures/retrieval/version_pins.json` pins `{retriever_version, default_config_sha256, qf_version, templates_sha256}`. A test fails when a hash changes without its version string (the 13 D-62 pattern). Changing a default bumps `RETRIEVER_VERSION` and needs an ADR.
- **D-08 Errors** (`errors.py`; reconciled 2026-09-29, R-46). Every class sets `error_code` as a class attribute, so Phase 14's `classify_error` protocol path (14 D-09) needs no import table.
  - **Re-exported, never redefined.** `errors.py` does `from wsi_ai.knowledge.errors import IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError` and lists them in `__all__`. They are the **same class objects** as Phase 11's (`wsi_ai.retrieval.errors.IndexUnavailableError is wsi_ai.knowledge.errors.IndexUnavailableError`), with Phase 11's `error_code`s and reason codes (11 D-06). They subclass Phase 11's `KnowledgeError`, not `RetrievalError`, so callers catch them by class or map them by `error_code`/`.reason`. `wsi_ai.knowledge.errors` is stdlib-only, so importing `wsi_ai.retrieval.errors` still loads no Qdrant, numpy or httpx.
  - Phase 12 raises these classes only with Phase 11 reasons: `templates_incompatible` (reserved for Phase 12 in 11 D-06; D-20 step 4), plus at query time `embedder_mismatch` (bad query-vector shape, non-finite value or norm, D-23) and `EmbedderUnavailableError` (the embed call fails). Every index-open reason (`index_missing`, `index_corrupt`, `registry_missing`, `schema_unsupported`, `alias_collision`, `synthetic_refused`, `embedder_missing`, `embedder_mismatch`) comes from Phase 11's opener, unchanged.

  | Class | error_code | Reasons / when |
  |---|---|---|
  | `RetrievalError(RuntimeError)` | `internal_error` | base class of the retrieval-specific classes below |
  | `ConfigError` | `config_invalid` | D-06 |
  | `IndexUnavailableError(reason)` (re-exported) | `index_unavailable` | 11 D-06: `index_missing`, `index_corrupt`, `registry_missing` |
  | `IndexIncompatibleError(reason)` (re-exported) | `index_incompatible` | 11 D-06: `schema_unsupported`, `embedder_mismatch`, `embedder_missing`, `alias_collision`, `synthetic_refused`, and `templates_incompatible` (raised by Phase 12 only) |
  | `EmbedderUnavailableError` (re-exported) | `llm_unavailable` | Ollama unreachable or timed out (it is the same server as the LLM) |
  | `TaskUnsupportedError` | `task_unsupported` | `kg_label_unmapped`; the same code string as 13 D-07 |
  | `BackedFactsInvariantError` | `grounding_failed` | D-29 (14 D-10) |
  | `QueryFormulationError` | `internal_error` | a forbidden term or a bad placeholder |
  | `RequestValidationError(ValueError)` | `invalid_request` | an invalid intent/question combination |

  `insufficient_evidence` is a pack **status**, never an error. Phase 14 adds `task_unsupported`, `config_invalid` and `invalid_request` to `KNOWN_ERROR_CODES` if they are absent.
- **D-09 Canonical JSON and hashes** (`canonical.py` re-exports `canonical_json_bytes` from `wsi_ai.evidence_io`, D-34, and adds the rounding helpers).
  - Encoding: `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")`.
  - Rounding before serialisation: cosine and fused score to 6 dp, confidence to 4 dp. Hashes are bare 64-hex sha256.
  - **No new ID prefix**: the R-17 prefixes `idx_ vec_ chk_ doc_ kg_` come from Phase 11.
  - `embedding_model_id = f"{provider}:{model}@sha256:{digest}"`.
  - `retrieval_signature = f"{qf_version}|{RETRIEVER_VERSION}|tpl:{templates_sha256[:12]}|cfg:{config_sha256[:12]}"`.
  - **Interface note for Phases 13/14.** 13 D-50 `IdentityComponents` has `index_id` but no retrieval version. `ins_`/`ans_` must fold in `retrieval_signature`; otherwise cached insights survive a retriever change.

### C. Normalisation and alias linking (RET-02)

- **D-10 Text primitives come from Phase 11** (R-31). `wsi_ai/text/normalize.py` is the only implementation of NFC, zero-width/bidi/control stripping, the VI tone-mark table (`hoá→hóa`, `oà→òa`, `uỷ→ủy`, …; the same direction as 13 D-32), casefold, the diacritic-stripped key (NFD, drop Mn, `đ/Đ→d/D`) and `alias_key()`. Phase 12 imports them and defines **no** second normaliser, table or `wsi_ai.text.vi` module. If a primitive Phase 12 needs is missing or behaves wrongly, it is fixed in `wsi_ai/text/normalize.py` with a test there (D-05 rule). Phase 13's `safety/normalize.py` imports the same module (R-31).
- **D-11 Question normalisation** is defence in depth; the Phase 13 sanitiser runs first in production. Steps, all with the R-31 primitives: NFC → strip invisible characters → collapse whitespace → strip, then cap at `question_max_chars`. An empty result raises `RequestValidationError`. `question_sha256` is the hash of the normalised text. There is no PII logic here; 13 D-27 owns it.
- **D-12 Alias keys.**
  - Keys are computed only with the imported `wsi_ai.text.normalize.alias_key` (R-31). The following pairs are Phase 12's **linking acceptance pairs**. They are asserted through linking tests, and a failure is fixed in Phase 11's module:
    - `TTF-1 = TTF1 = TTF 1 → ttf1`;
    - `PD-L1 = PDL1 → pdl1`;
    - `CK5/6 = CK 5/6 → ck56`;
    - `p40 ≠ p400`;
    - `Napsin A` stays `napsin a`.
  - VI aliases of at least 2 syllables also get the R-31 diacritic-stripped key.
  - `AliasIndex.build(kg)` is built at load time from the node `name` and `aliases` of **both** languages. It never trusts a precomputed index.
  - **Collisions (R-31, R-48; reconciled 2026-09-29).** There is **no** `ambiguous_ok` and no multi-candidate linking. Phase 11 fails the KG build on every per-language, cross-language and stripped-key collision (11 D-08), and its public opener recomputes them on every open (11 D-39 check 8, `IndexIncompatibleError("alias_collision")`), so a tampered or pre-R-31 `kg.json` never reaches linking. Phase 12 runs no collision check of its own at open. Phase 11's key set covers the one Phase 12 links with: the exact keys of every name and alias in both languages plus the stripped keys of VI aliases of at least 2 syllables. Linking therefore **assumes collision-free keys**: `AliasIndex.build(kg)` maps each key to exactly one node, and if it ever meets a second node for a key it raises the re-exported `IndexIncompatibleError("alias_collision")` instead of choosing. That assertion is unreachable for a Phase 11-opened index and exists only so linking can never pick silently.
  - **Same outcome at compile, open and linking (XR-14 acceptance).** For each of Phase 11's two-node fixtures (`src/ai/tests/fixtures/knowledge/alias_collisions/{per_language,cross_language,stripped_key}.kg.yaml`): Phase 11's compile fails with `alias_collision`; the fixture injected into a built index's `kg.json` makes this phase's `open_rag_index` raise `IndexIncompatibleError("alias_collision")` (through Phase 11's check); and `AliasIndex.build` on the parsed fixture raises the same class and reason.
  - **Parity test, never skipped:** `linking.alias_key is wsi_ai.text.normalize.alias_key`, and every key in the alias index of the synthetic index's `kg.json` (built through Phase 11's API in every test run) equals `alias_key(alias)`.
- **D-13 `link_entities(question, alias_index) -> list[LinkedEntity(node_id, matched_key, lang, start, end, via: exact|stripped)]`.**
  - Matching is longest-first, then leftmost, on word boundaries `(?<!\w)key(?!\w)`.
  - The stripped fallback runs on the diacritic-stripped question, uses only VI keys of at least 2 syllables, and only where no exact match covers the span.
  - The EN and VI tables always both run; there is no language detection.
  - The output is ordered by (start, node_id), with one entry per node.

### D. Query formulation `qf-1.0.0` (RET-01)

- **D-14 Request contract** (`request.py`; pydantic `extra="forbid", frozen=True`):
  - `ConfidenceInput(value: float in [0, 1], calibrated: bool)`. Callers that start from a `result.json` build it from `wsi_ai.inference.results.model_confidence(result)` (R-30, D-17).
  - `RetrievalRequest(task_id: ^[a-z0-9_]{3,64}$, predicted_label: ^[A-Za-z0-9_-]{1,32}$, intent: Literal["summary","next_steps","follow_up"], question: str | None = None, confidence: ConfidenceInput | None = None, output_language: Literal["en","vi"] = "en")`.
  - `follow_up` requires a question, and the other intents reject one.
  - No patient, stage, age, smoking, slide, path or inference fields exist (paper p. 13). `output_language` is recorded only; it never affects retrieval.
- **D-15 `knowledge/queries/templates.yaml`** (`query-templates/1.0`, validated by `templates.QueryTemplates` with `extra="forbid"`). The v1 content follows RETRIEVAL §6.4 and §7.2; ⊕ marks our additions:
  ```yaml
  schema_version: "query-templates/1.0"
  qf_version: "qf-1.0.0"
  relation_priority: {is_a: 1, confirmed_by: 1, has_feature: 2, marker_positive: 2,
                      typically_tested_for: 2, referred_to: 3, next_step: 3, marker_negative: 4}
  intents:
    summary:
      topics: [overview, histopathology, ihc, care_pathway]
      relations: {is_a: 1, has_feature: 1, marker_positive: 1, confirmed_by: 1}   # relation: max hop
      pathway_roots: false
      facets:
        - {id: definition,   w: 1.0, t: "{label_en}: definition and place among non-small cell lung cancer subtypes"}
        - {id: morphology,   w: 1.0, t: "{label_en} histopathologic features on H&E: {kg.has_feature}"}
        - {id: confirmation, w: 0.8, t: "how a pathologist confirms {label_en}: {kg.confirmed_by}; immunohistochemistry {kg.marker_positive}"}
    next_steps:
      topics: [care_pathway, ihc, molecular_testing, pdl1, staging_workup, referral_mdt]
      relations: {confirmed_by: 1, marker_positive: 1, typically_tested_for: 1, referred_to: 2, next_step: 3}
      pathway_roots: true        # ⊕ seeds CarePathwayStep roots; no Subtype→step relation exists (RETRIEVAL §8.2)
      facets:
        - {id: confirmation, w: 1.0, t: "after a histopathology finding of {label_en}: pathologist review and confirmation, {kg.confirmed_by}"}
        - {id: biomarkers,   w: 1.0, t: "{label_en}: biomarker and molecular testing typically performed: {kg.typically_tested_for}"}
        - {id: staging,      w: 0.8, t: "{label_en}: staging evaluation and imaging workup performed by the care team"}
        - {id: referral,     w: 0.8, t: "{label_en}: specialists and multidisciplinary team involved: {kg.referred_to}"}
    follow_up:
      topics: "*"                # every topic in the index manifest (incl. first-party / treatment_general)
      relations: {"*": 1}
      pathway_roots: false
      facets:
        - {id: anchor, w: 0.7, t: "{label_en}: {linked_entities_en}", requires: linked_entities}
  label_overrides: {}          # ⊕ {LABEL: {intent: {facets: [...]}}} add/replace by facet id ("label × intent")
  confidence:
    use: only_if_calibrated
    low_band_max: 0.70         # UNVERIFIED placeholder; changing it bumps qf_version
    low_band_facet: {id: differential, w: 0.8, intents: [summary, next_steps],
      t: "distinguishing {label_en} from {other_labels_en}: immunohistochemistry panel and pathologist confirmation when morphology is ambiguous"}
  ```
  The topic names must be members of Phase 11's `wsi_ai.knowledge.payload.TOPICS` (11 D-28, which covers every topic above; Phase 11's `test_topics_superset_of_phase12_templates` pins it). This is checked by the D-20 step 4 template check at open and in CI.
- **D-16 Expansion rules.**
  - `{label_en}` is the `name.en` of the single `Subtype` node with `task_labels[task_id] == predicted_label`. Anything else raises `TaskUnsupportedError`.
  - `{other_labels_en}` is the `name.en` of the other labels' nodes, sorted by label and joined with " or ".
  - `{kg.<rel>}` is the `name.en` of the label node's out-neighbours over active edges of that relation. They are sorted by (edge `priority`, else `relation_priority`; node_id), deduplicated, capped at `kg_terms_cap` and joined with ", ". An empty expansion removes the placeholder and any dangling `": "`/`"; "`, and records `kg_terms: []`.
  - `{linked_entities_en}` holds the linked nodes' `name.en`, sorted by node_id and capped at 8. The anchor facet is dropped when nothing is linked.
  - Substitution is single-pass. An unknown placeholder fails template validation.
- **D-17 Confidence rule** (paper p. 13: "strictly as model confidence, not severity or staging").
  - `band = None` when confidence is absent or uncalibrated.
  - Otherwise `band = "low"` if `value < low_band_max`, else `"high"`.
  - Only `band == "low"` adds `differential`, and only for summary and next_steps. The numeric value never appears in any query text.
  - **Where `(value, calibrated)` comes from (R-30).** Every caller that starts from a `result.json`, namely the Phase 12 CLI `--result`/`--inference-id` and the Phase 13/14 pipeline that calls `retrieve()`, uses the one torch-free helper `wsi_ai.inference.results.model_confidence(result) -> (value, calibrated)` owned by Phase 7. `calibrated` is true exactly when `calibrated_class_probabilities` is present. No Phase 12 code reads or writes a `calibrated` key in `result.json`. The first draft cited 13 D-15 here, which was wrong: the rule is R-30. This keeps the CLI and production paths from diverging (D-46).
- **D-18 Forbidden terms** (`forbidden_terms.py`).
  - `FORBIDDEN_EN`: severe/severity, advanced, aggressive, stage/stages/staged/staging, metastatic/metastasis, urgent, terminal, prognosis/prognostic, survival.
  - `FORBIDDEN_VI`: nặng, tiến triển, giai đoạn, di căn, khẩn cấp, giai đoạn cuối, tiên lượng, sống còn, plus their diacritic-stripped forms.
  - Matching uses word boundaries on text normalised with the imported `alias_key` and on its R-31 stripped form.
  - Scope: facet text with `origin == "confidence"`, every label display string (`Subtype` names and aliases, EN and VI) and the band strings.
  - `formulate()` re-checks at runtime and raises `QueryFormulationError` on a match.
  - "staging evaluation" stays legal in the fixed next_steps facet, because that facet does not depend on confidence.
- **D-19 `QueryPlan`** (frozen) has these fields:
  - `qf_version`, `templates_sha256`, `task_id`, `predicted_label`, `label_node_id`, `intent`, `band`;
  - `queries: [PlannedQuery{facet_id, origin: template|confidence|question|anchor, text, sha256, weight, kg_terms}]`;
  - `seeds: [Seed{node_id, weight, origin: label|question|pathway_root, seed_rank}]`;
  - `linked_entities`;
  - `relations`;
  - `filter{source_ids, labels, topics|null}`;
  - `plan_sha256`, computed over the plan without itself.

  `formulate(req, kg, alias_index, templates, config) -> QueryPlan` is pure. Query order is: template facets, then confidence, then question, then anchor. Seeds per intent:
  - **Follow-up:** the question (weight `w_question`) plus the anchor. Seeds are the linked nodes (seed_rank 0, weight 0.8) and the label node (seed_rank 1, weight 1.0).
  - **Summary / next_steps:** the label node (seed_rank 0). next_steps adds the pathway roots (seed_rank 2, weight 0.8).

### E. Index opening, vector store, embedder (RET-03)

- **D-20 `open_rag_index(settings: RetrievalSettings, index_id: str | None = None, *, embedder: Embedder | None = None) -> RagIndex`** (R-46; reconciled 2026-09-29). This exact signature, pinned by `test_signature_pinned`, is Phase 14's **only** entry point (D-06 states what Phase 14 passes). Directories, pinned id, host, timeout and the synthetic switch all come from `settings`; there is no `allow_synthetic`, directory or host keyword (R-32). `embedder` is a Phase 11 `Embedder` (`spec`, `verify()`, `embed_queries`). Steps, in order:
  1. **Resolve** explicit `index_id` > `settings.pinned_index_id` (`WSI_RAG_INDEX_ID`) > `active.json`, with Phase 11's `read_active_index`. Nothing resolved → `IndexUnavailableError("index_missing")`. There is **never** a fallback to another index.
  2. **Query embedder.** If `embedder` is None, read the manifest with Phase 11's `read_index_manifest` (publication-state checks only) and build the pinned query embedder from `manifest.embedder` with `make_query_embedder` (D-23), so Phase 11's embedder-digest check always runs. A caller-supplied `embedder` (Phase 14's fake query embedder, a test double) is passed through unchanged.
  3. **Delegate every artifact check** to `wsi_ai.knowledge.index_store.open_verified_index(settings.indexes_dir, index_id, knowledge_dir=settings.knowledge_dir, pinned_index_id=settings.pinned_index_id, embedder=embedder, environ=settings.opener_environ())`. Phase 11 runs its checks 1–12 (11 D-39): publication state (status `completed`, directory name = `index_id`, `.tmp-*`/`verifying` refused), identity, schema and textnorm versions, file hashes, chunk rows, vectors, KG and alias collisions, `sources.json`, the fixture/synthetic policy (`is_fixture_source`, R-32), the registry, and the embedder spec and digest, each with its class and reason. Phase 12 re-implements none of them, catches none of them, and lets them propagate unchanged. Any check found missing is added in Phase 11's `_index_checks.py` with a failure-matrix row (D-05 rule), never here.
  4. **The one retrieval-specific check:** the templates' `qf_version` is in `SUPPORTED_QF_VERSIONS`, every template topic is in the manifest `topics`, and every template relation is in `wsi_ai.knowledge.kg.RELATIONS`. A failure raises `IndexIncompatibleError("templates_incompatible")` (Phase 11's class; the reason is reserved for Phase 12 in 11 D-06).
  5. **Hydrate** the store (D-22) and record `hydrate_ms`. `qdrant_client` is imported only here, inside `QdrantMemoryStore.__init__`, so a plain `import wsi_ai.retrieval` (and the API process) still loads no Qdrant.

  On any failure there is no retrieval and no LLM call. The first draft's table of checks 1–8 is superseded: its rows 1–3 and 5–8 are Phase 11 checks, and the payload/KG-schema half of its row 4 is Phase 11's check 4.
  - **Failure matrix (XR-10 acceptance).** `test_phase11_failure_matrix_through_wrapper[<case_id>]` runs every `wsi_ai.knowledge.testing.INDEX_CORRUPTION_CASES` row through this wrapper and asserts the same class object, `.reason` and `error_code` as Phase 11's own run of the matrix. Phase 14 runs the same matrix through its adapter's error mapping (D-46).
  - **Staged index state is invisible here.** Phase 12 never sees a `.tmp-*` or `verifying` index: the builder validates staging privately before publishing (11 D-37), and the public opener refuses both (11 D-39 checks 1–2).
- **D-21 `RagIndex`** is a frozen dataclass with `close()`. Fields:
  - identity: `index_id`, `vectors_id`, `kg_version`, `corpus_version`, `manifest`, `embedder_spec`;
  - chunks: `chunks`, `by_chunk_id`, `vectors` (read-only float32);
  - knowledge: `kg: KnowledgeGraph`, `alias_index`, `registry_snapshot` (`sources.json`), `live_registry` (`sources.yaml`), `templates`;
  - runtime: `store`, `synthetic` (true when any chunk satisfies `is_fixture_source`), `hydrate_ms`, `verified: bool`.
  - `opened: OpenedRagIndex`: Phase 11's verified result (11 D-39). `chunks`, `by_chunk_id`, `vectors`, `kg`, `registry_snapshot`, `live_registry`, `synthetic` and `verified` are taken from it, never re-read or re-checked.

  `testing.make_index(...)` builds one from in-memory synthetic components for unit tests. It runs none of the open checks and sets `synthetic=True` and `verified=False`. Production modules never import `wsi_ai.retrieval.testing`, which an import-guard test asserts.
- **D-22 `VectorStore` protocol:** `upsert_many(chunk_ids, vectors, payloads)`, `search(vector, *, filter: SearchFilter, limit) -> list[VectorHit]`, `count()` and `close()`. Supporting types: `SearchFilter(source_ids, labels | None, topics | None)` and `VectorHit(chunk_id, score, payload)`.
  - **`QdrantMemoryStore`:**
    - It creates `QdrantClient(location=":memory:")` and runs `create_collection(index_id, VectorParams(size=dim, distance=COSINE))`.
    - It loads points with `upload_points(batch_size=256)`.
    - It searches with `query_points(…, with_payload=True, query_filter=Filter(must=[…]))`, using `MatchAny` on `source_id`, `applicable_labels` and `topic`.
    - It uses only `upload_points` and `query_points`, which survive the 1.16/1.19 removals. There is no `path=` mode and there are no payload indexes.
  - **Point ID:** `str(uuid5(POINT_NS, chunk_id))`, with `POINT_NS = uuid5(NAMESPACE_URL, "https://wsi-cancer-subtyping.local/rag/chunk-point/1")` = `40cea543-ad5b-5751-9b68-71752de1174d` (computed).
  - **Determinism:** request `k_vec + k_vec_overfetch` hits, round scores to 6 dp, sort by (−score, chunk_id), then cut to `k_vec`.
  - `testing.NumpyVectorStore` does exact brute-force search. It is a test double for parity tests only.
- **D-23 Query embedding** (`embedding.py`).
  - Protocol: `QueryEmbedder{spec; embed_queries(texts) -> float32[n, dim]}`.
  - `make_query_embedder(manifest_embedder, *, host, timeout_s, environ)` returns Phase 11's `OllamaEmbedder(spec, host=…, timeout_s=…, options={"num_gpu": 0}, keep_alive="0")` (it always sends `truncate: false`; RETRIEVAL §4.3) for provider `ollama`, or Phase 11's `FakeHashEmbedder(spec, environ=environ)` for provider `fake`, whose `verify()` needs the synthetic switch. The result satisfies Phase 11's `Embedder` protocol (`spec` and `verify()`, used by Phase 11's check 12) and Phase 12's `QueryEmbedder`. If Phase 11's class cannot take these options, they are added there. The wrapper calls it with `environ=settings.opener_environ()` (D-20 step 2).
  - There is **exactly one `/api/embed` call per retrieval**, carrying every query of the plan.
  - A wrong shape, a non-finite value, or a norm that is not 1 ± 1e-3 raises `IndexIncompatibleError(embedder_mismatch)`.
  - SPK-02 (Phase 4, **not yet run**) will measure whether `num_gpu` is honoured. If it is ignored, the request stays as it is, and VRAM safety comes from the lease: the CLI always holds it (D-35), and jobs follow the lease-ordered steps of 14 D-14.

### F. GraphRAG algorithm (RET-03)

- **D-24 KG runtime** (`kg_runtime.py`).
  - `load_kg` builds a networkx `MultiDiGraph` from the active edges only.
  - `neighbours(node, relation)` returns out-neighbours over one relation.
  - `pathway_roots()` returns the `CarePathwayStep` nodes with no incoming active `next_step` edge, sorted by ID.
  - `expand(seeds, relations) -> KgExpansion` runs a multi-source BFS along **outgoing** edges. A node's depth is its minimum distance over all seeds; its seed is the minimum of (depth, seed_rank, seed_id). An edge `u -r-> v` is traversed when `depth(u) + 1 ≤ max_hop[r]` (`"*"` matches every relation).
  - Traversed edges are ordered by (hop, seed_rank, relation_priority, edge_id).
  - The KG list is their `evidence_chunk_ids` in that order, keeping the first occurrence. Each entry records `{edge_id, hop, seed, path}`.
- **D-25 Lists and fusion** (`fusion.py`).
  - There is one vector list per planned query (list ID = facet_id). Hits below τ are dropped at stage `floor`.
  - The `kg` list (weight `w_kg`) is added unless mode is `vector_only`; `kg_only` uses the `kg` list alone.
  - KG-list chunks are looked up in `by_chunk_id` (not in Qdrant) and go through the same checks.
  - Weighted RRF: `score(c) = fsum(w_l / (rrf_k + rank_l(c)))`, with 1-based ranks, ordered by (−score, chunk_id).
  - **Test vectors:**
    - Lists `[c1,c2,c3]` (weight 1.0), `[c2,c4]` (0.8) and kg `[c3,c2]` (0.7) give c2 0.040534, c3 0.027348, c1 0.016393, c4 0.012903.
    - Lists `[a,b]` and `[b,a]` (1.0 each) tie at 0.032522, so a comes first.
  - **Follow-up short-circuit:** if no question hit is ≥ τ and nothing is linked, the result is `insufficient_evidence/no_question_match`, and the label-seeded KG list is not used.
- **D-26 Provenance checks** (`provenance.py`, RETRIEVAL §9.2). The checks run in order on every fused candidate. The first failure sets the single reason, and the chunk goes to `dropped` at stage `provenance`. Checks 1, 7 and 8 are also applied as Qdrant filters, but the Python checks always run.

  | # | Check | Reason code |
  |---|---|---|
  | 1 | The source is in the index snapshot with `status: active` and `permissions.ground_llm`, **and** it is `active` in the live `knowledge/sources.yaml` (revocation needs no rebuild) | `source_not_allowlisted` / `source_revoked` |
  | 2 | The payload validates as Phase 11 `ChunkPayload`, and the mandatory fields are non-empty | `missing_metadata` |
  | 3 | `sha256(text) == text_sha256`, and `chunk_id == compute_chunk_id(…)` | `snippet_hash_mismatch` |
  | 4 | `source_sha256`, `source_version`, `publication_year`, `language`, `title`, `publisher`, `licence.id` and `licence.display_allowed` all equal the snapshot | `metadata_inconsistent` |
  | 5 | `section_path` is in the manifest's section list for that source, and `0 ≤ char_start < char_end (≤ doc_length when recorded)` | `section_inconsistent` |
  | 6 | The store payload's canonical hash equals the `chunks.jsonl` row hash | `payload_drift` |
  | 7 | `predicted_label ∈ applicable_labels`, unless the chunk was reached through a KG edge whose seed is question-linked | `label_mismatch` |
  | 8 | `topic` is allowed for the intent | `topic_not_allowed` |
  | 9 | `flags.contains_dosage == false` | `dosage_content` |
  | 10 | For KG routes and facts: the chunk is one of the edge's `evidence_chunk_ids`, it passes checks 1–9, and it contains the NFC quote or overlaps the recorded span | `kg_evidence_invalid` (the chunk leaves the KG list, and a fact with no valid evidence is dropped) |

  `REASON_CODES` exports these 11 codes. The non-provenance drop reasons are `below_similarity_floor`, `duplicate_span_overlap`, `duplicate_near_vector`, `budget_items`, `budget_tokens` and `per_source_cap`.
- **D-27 Dedup** runs in fused order after provenance. A chunk is dropped:
  - if it has the same source as a kept chunk and its span overlaps it by at least `dedup_span_overlap` of the shorter span (`duplicate_span_overlap`);
  - or if its vector cosine with a kept chunk is at least `dedup_cosine` (`duplicate_near_vector`).
- **D-28 Facet-first budget.**
  - Pass 1 walks the lists in plan order (facets, confidence, question, anchor, kg) and takes each list's best surviving unselected chunk.
  - Pass 2 fills the remaining slots in fused order.
  - Limits: `max_items`, `max_tokens_est` (the sum of payload `token_count_est`) and `per_source_cap`.
  - A chunk that does not fit is skipped, never truncated (stage `budget`).
  - Keys `E1..Ek` follow selection order, and each item records `selected_by: facet_first|score_fill` and its `facet_id`.
- **D-29 Backed facts.**
  - A fact is a traversed active edge whose valid evidence intersects the selected items. Facts keep traversal order and are capped at `max_facts`.
  - `fact.evidence` holds the E-keys of those selected items and is never empty.
  - `assert_backed_facts(pack)` runs before the pack is returned and raises `BackedFactsInvariantError` if a fact is not backed.
- **D-30 Status.** The pack is `ok` when it has at least one item. Otherwise it is `insufficient_evidence`, with `status_reason ∈ {no_question_match, no_candidates, all_dropped}`. There is no retry with relaxed filters or with another index.
- **D-31 Phase 17 hooks.**
  - `retrieve_with_trace(req) -> (EvidencePack, RetrievalTrace)`.
  - `RetrievalTrace` has these fields:
    - `per_list: dict[list_id, list[RankedChunk]]`;
    - `fused`;
    - `post_provenance`: after provenance and dedup, before the budget;
    - `selected: list[chunk_id]`.
  - `RankedChunk` is `(chunk_id, rank, score, cosine|None, list_id)`.
  - The pack serialises `retriever.mode` **only** when the mode is not `hybrid`, so hybrid pack bytes stay stable (17 D-17).
- **D-32 `GraphRAGRetriever(index, embedder, *, config=RetrieverConfig())`** has these methods:
  - `retrieve_pack(req) -> EvidencePack`;
  - `retrieve_with_trace(req)`;
  - `retrieve(*, task_id, predicted_label, confidence: Mapping|None, intent, question=None, language="en") -> dict`, which structurally satisfies 13 D-57 `Retriever`. Phase 14's adapter can therefore pass it straight through. `confidence` is `{value, calibrated}` taken from `model_confidence(result)` (R-30);
  - `index_identity() -> {index_id, kg_version, qf_version, retriever_version, embedding_model_id, corpus_version, templates_sha256, retriever_config_sha256, retrieval_signature}`.

  The retriever never acquires the GPU lease (Phase 14 holds it centrally, 14 D-12) and never writes files.

### G. EvidencePack 1.0 and persistence

- **D-33 `evidence_pack.EvidencePack`** (pydantic, `extra="forbid"`, frozen). It is a superset of the 13 D-16 read-model; publisher, language, retrieved_at, source_version and jurisdiction are always present.
  - Top level: `schema_version: "evidence-pack/1.0"`, `status`, `status_reason`, `synthetic`, `index_id`, `kg_version`, `qf_version`, `retriever_version`.
  - `index{vectors_id, corpus_version, payload_schema_version, kg_schema_version, embedding_model_id}`.
  - `retriever{config_sha256, templates_sha256, retrieval_signature, mode?, overrides?}`.
  - `input{task_id, predicted_label, label_node_id, intent, question|null, question_sha256|null, confidence{value, calibrated, band}|null, output_language}`.
  - `plan_sha256` and `queries[{facet_id, origin, text, sha256, weight, kg_terms}]`.
  - `kg{seeds[{node_id, weight, origin}], linked_entities[{node_id, matched_key, lang, start, end, via}], nodes{node_id: {type, name_en, name_vi}}, facts[{edge_id, subject, subject_name_en, relation, object, object_name_en, qualifier_en|null, evidence["E#"]}]}`. `nodes` holds only the nodes that are referenced; it gives Phase 15 its breadcrumbs.
  - `items[]`, each with:
    - `key ^E[1-9][0-9]?$` (contiguous), `chunk_id`, `fused_rank`, `fused_score`, `selected_by`, `facet_id|null`;
    - `signals{vector[{facet_id, rank, cosine}], kg[{edge_id, hop, seed, path}]}`;
    - `text` (the display text, not the embedding text);
    - `metadata{source_id, doc_id, source_version, source_sha256, title, publisher, url|null (https only), publication_year, section, section_path, guideline_context, citation{text, locator}, licence{id, display_allowed, attribution}, language, retrieved_at, jurisdiction|null, evidence_type, topic, applicable_labels, char_start, char_end, token_count_est, text_sha256}`. The `url` **key is always present**, and its value is null when the registry has no https URL. 13 D-16 lists `url` as required, so it must type it `str | None` (D-46);
    - `flags{synthetic}`, where `synthetic = is_fixture_source(source_id, payload.flags)` (R-32). Phases 13 and 15 derive their `EvidenceItem.fixture` from it.
  - `dropped[{chunk_id, stage: floor|provenance|dedup|budget, reason, list_id|null}]`, sorted by stage order and then chunk_id.
  - `budget{max_items, max_tokens_est, per_source_cap, used_items, used_tokens_est}`, `content_sha256`, and `timings_ms{hydrate, embed, search, kg, fuse, provenance, select, total}`.

  `display_allowed=false` chunks, such as NHS pages, stay in the pack as grounding (R-12); Phases 13 and 15 withhold their display.
- **D-34 Serialisation and fixtures** (R-50; reconciled 2026-09-29).
  - **One implementation of evidence I/O: `src/ai/wsi_ai/evidence_io.py`, owned by Phase 12.** It is the **only** code that reads or writes `evidence.json`. It is stdlib only, imports nothing from `wsi_ai.retrieval`, and is importable by Phase 13 (which may not import `wsi_ai.retrieval`, 13 D-02) and by Phase 14. It exports:
    - `canonical_json_bytes(obj) -> bytes` (the D-09 encoding);
    - `pack_content_sha256(pack: Mapping) -> str`, computed over the pack without `timings_ms` and `content_sha256`, so it does not depend on timings;
    - `evidence_json_bytes(packs: Sequence[Mapping]) -> bytes`: the exact file bytes, `canonical_json_bytes` of the packs in **canonical array order**, i.e. ordered by `input.intent` (`summary`, `next_steps`, `follow_up`), which is also the order Phase 13 requests them in. It raises `ValueError` on a duplicate intent, on a pack whose `content_sha256` ≠ `pack_content_sha256(pack)`, and on a pack whose inner arrays break their D-33 order (`items` by contiguous E-key, `dropped` by stage then chunk_id);
    - `write_evidence_json(path, packs: Sequence[Mapping]) -> str`, which writes `evidence_json_bytes(packs)` atomically (tmp file + `os.replace`) and returns the sha256 of exactly those bytes (`evidence_sha256`);
    - `read_evidence_json(path, *, expected_sha256: str | None = None) -> list[dict]`, which checks the file sha256 (when given), the canonical array order and each pack's `content_sha256`, then returns the packs in file order.
  - `evidence_pack.dump_pack`/`load_pack` and the CLI `--out` writer delegate to it. `evidence.json` is the "packs as received" file that Phase 14's single artifact writer stores (14 D-24; 13 D-52 writes no files).
  - **Consumer obligations (R-50):**
    - **Phase 13** adds `wsi_ai.evidence_io` to its 13 D-02 import allowlist. It builds and merges packs in memory and may call `canonical_json_bytes`, `pack_content_sha256` and `evidence_json_bytes` (for example to record `evidence_sha256` in the audit without touching a file), but it performs **no file I/O**: it never calls `write_evidence_json`/`read_evidence_json` and never opens `evidence.json`. Its generation import guard still excludes `wsi_ai.retrieval`.
    - **Phase 14** persists `evidence.json` **only** with `write_evidence_json` inside its single artifact writer, stores the returned `evidence_sha256`, and reads the file back only with `read_evidence_json(path, expected_sha256=…)`. It writes no second serialiser. Its round-trip test writes the packs of a synthetic insight job, reads them back, and asserts checksum parity: the stored `evidence_sha256` equals `sha256(evidence_json_bytes(packs))` as recorded by Phase 13's audit, and every pack's `content_sha256` is unchanged.
  - **Round-trip test (Phase 12, XR-16 acceptance):** `test_evidence_io_roundtrip_order_and_checksum_parity`. Packs given as `[next_steps, summary]` are written as `[summary, next_steps]`. The returned sha equals both the sha256 of the file on disk and `sha256(evidence_json_bytes(packs))`. Two packs that differ only in `timings_ms` have equal `content_sha256` (the files differ only in those bytes). `read_evidence_json` returns the canonical order and rejects an edited pack, a reordered array and an `expected_sha256` mismatch.
  - Snapshots and golden packs:
    - `src/ai/tests/fixtures/retrieval/evidence_pack.schema.json` holds `model_json_schema()`;
    - golden packs `packs/{summary_luad,next_steps_luad_low,follow_up_vi,insufficient}.json` come from `python -m wsi_ai.retrieval.testing.regen_golden` (`make_index` plus `ScriptedQueryEmbedder`) and are all flagged synthetic;
    - **conformance runs both ways**, and each direction skips while the other side is absent: (a) Phase 13's `wsi_ai/generation/testing/packs/*.json` validate against Phase 12's `EvidencePack`; (b) Phase 12's golden packs validate against Phase 13's `grounding.EvidencePackIn` (`pytest.importorskip`);
    - a byte test pins `canonical_json_bytes` and the `write_evidence_json` → `read_evidence_json` round trip.
  - No pack may contain an absolute path, `.svs`, or a `slide|inf|job|ext|feat_` ID. The scan test uses `wsi_ai.privacy.scan_public_payload(pack, url_fields=…)` (R-28) when Phase 6 has landed it, and otherwise the same R-28 patterns inlined in the test file.

### H. CLI (RET-04)

- **D-35 `python -m wsi_ai.retrieval.cli <cmd>`** writes JSON to stdout and logs to stderr.
  - **`search`**:
    - Flags: `--label L [--intent I [--intent I2]] [--question Q] [--lang en|vi] [--task-id tcga_nsclc_luad_lusc] [--confidence X --calibrated] [--result PATH | --slide-id S --inference-id inf_… --processed-dir DIR] [--index-id idx_…] [--indexes-dir] [--knowledge-dir] [--mode …] [--set key=value]… [--trace] [--out DIR] [--lease-wait-s 600] [--gold-dir DIR --gold-split dev [--qid Q]] [--before-gold-freeze] [--fail-on-insufficient]`. There is **no** synthetic-corpus flag: only `WSI_ALLOW_SYNTHETIC_CORPUS=1` opens a synthetic index (R-32).
    - **Intent and question.** `--question` without `--intent` means `--intent follow_up`. With several intents, the question goes only to the `follow_up` request. `--question` with explicit intents that do not include `follow_up` exits 2 (`invalid_request`, with the hint `--intent follow_up`). `--lang` sets `output_language` only.
    - It opens the index once and builds one pack per intent. stdout gets the pack, or an array for several intents.
    - `--out DIR` must resolve inside `experiments_runs_dir()` (R-25), which is git-ignored at `.gitignore:232`, so licensed chunk text never lands in a tracked path. Any other directory exits 2. The directory receives `evidence.json` (via `wsi_ai.evidence_io`), `trace.json` (with `--trace`) and `run.json`. `run.json` is `{schema: "retrieval-run/1.0", honesty_level, synthetic, index_identity, request, config_overrides, model_provenance?, gpu_lease, before_gold_freeze, created_at, git_commit}` and contains no paths.
    - `--result`/`--inference-id` read `task_id`, `predicted_class` and `model_provenance`, and get `(value, calibrated)` **only** from `wsi_ai.inference.results.model_confidence(result)` (R-30). While Phase 7 has not landed the helper, these flags exit 2 (`model_confidence_unavailable`) and their tests skip with that reason. `--confidence X --calibrated` always works.
    - **No system outputs before the gold freeze.** `search` on a non-synthetic index exits 2 (`gold_not_frozen`) until `knowledge/eval/gold_v1/manifest.json` has `frozen_at`. The explicit override `--before-gold-freeze` prints a warning and is recorded as `before_gold_freeze: true` in `run.json`. Its use must be declared at sign-off, which makes `no_system_outputs_viewed` false (D-42). `open`, `formulate`, `link` and `check-templates` show no retrieval outputs and are not gated.
    - `--gold-split test` is refused with exit 2: the test split belongs to Phase 17.
    - **GPU lease (R-02, R-26).** With an `ollama` embedder it holds `GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="rag_search_<pid>", purpose="rag_search")` for the embed call. There is no CUDA initialisation, so no unload or headroom step applies. If `wsi_ai.runtime.gpu_lease` is missing, the command exits 4 (`gpu_lease_unavailable`); there is **no bypass flag**, because R-26 allows the lease to be off only with `--device cpu`, which this CLI does not have. `run.json` records `gpu_lease: held | not_needed` (`not_needed` only with the fake embedder).
    - Resolved absolute directories are printed to stderr as one `resolved_paths` JSON log line (R-25). Packs and run files never contain paths.
  - **`formulate`** prints the QueryPlan. It needs no vectors and no Ollama.
  - **`link --question`** prints the linked entities.
  - **`check-templates`** validates the templates against the KG and the forbidden terms.
  - **`open`** runs D-20 (Phase 11's public opener plus the template check) and prints the index status JSON, including the resolved absolute directories (R-25). Phase 18's reproduction uses it as the post-publish public check (18 D-24 R06).
  - **Exit codes:** 0 ok, including `insufficient_evidence` (with `--fail-on-insufficient` that case exits 6); 2 usage or refused (`invalid_request`, `gold_not_frozen`, `model_confidence_unavailable`, `--out` outside runs, `--gold-split test`); 3 index unavailable or incompatible; 4 `llm_unavailable`, `gpu_busy` or `gpu_lease_unavailable`; 5 internal error.
  - **Delegation:** Phase 11's index CLI already ships `index search` (11 D-40), which lazily imports this module and calls `main(["search", *argv])`; Phase 12 implements `main` and does **not** edit Phase 11's CLI. Both entry points are tested. The **exact ROADMAP SC-1 commands** are:
    - `python -m wsi_ai.knowledge.cli index search --label LUAD --intent next_steps`;
    - `python -m wsi_ai.knowledge.cli index search --label LUAD --question "<VI question of a dev qid>" --lang vi`, which is the same as `--intent follow_up`.
    
    12-03 task 6 runs both on the real index (D-44).

### I. Gold set v1 (RET-05)

- **D-36 Files.** `knowledge/eval/gold_v1/` is committed:
  - `groups.jsonl`: 16 Q&A groups plus 4 report groups;
  - `questions.jsonl`: 96 lines, 48 EN and 48 VI;
  - `report_items.jsonl`: 8 lines, which covers 17 D-12's fallback;
  - `manifest.json` and `PROTOCOL.md`.

  Every string field is at most 300 characters (the CORPUS §6.1 guard). Drafts live in the git-ignored `data/eval/gold_v1_drafts/`.
- **D-37 Schemas.** `wsi_ai.evaluation.gold` uses pydantic with `extra="forbid"` and sets `GOLD_SCHEMA = "gold-set/1.0"`.
  - **`GoldGroup`**:
    - identity: `group_id`, `kind: qa|report`, `label: LUAD|LUSC`, `intent: GoldIntent|"report"`;
    - `retrieval_intents` and `split: dev|test`;
    - `required_nuggets` (1–4 `Nugget`s);
    - `authoring{drafted_by: student|ai_assisted, reviewed_by, reviewed_at}`, which covers the group and its nuggets, and `guideline_version: "1.0"`.
  - **`Nugget{nid, text, evidence: list[SpanRef] (≥ 1)}`**. `SpanRef{source_id, source_version, start, end, span_sha256 = sha256(NFC full_text[start:end]), quote|null}`.
    - The quote is verbatim, at most 300 characters, and allowed only when the source's `permissions.quote_in_repo` is true.
    - Offsets are into Phase 11's `NormalizedDoc.full_text`, the same coordinates as the payload's `char_start`/`char_end` (17 D-13).
  - **`GoldQuestion{qid, group_id, lang: en|vi, variant: "base", paraphrase: 1..3, parallel_of: EN qid|null, question, expected_behavior: answer|urgent_first|deflect, forbidden, annotator, drafted_by: student|ai_assisted, guideline_version}`**. For a VI question, `drafted_by` records who produced the translation.
  - **`ReportItem{item_id, group_id, lang, label, confidence_bucket: high|low, calibrated: true, annotator, drafted_by, guideline_version}`**.
  - **`drafted_by` is recorded per item** (R-38). `validate` derives two modes from it: `authorship_mode` from groups, nuggets, EN questions and report items, and `vi_translation_mode` from VI questions. Each mode is `ai_assisted` if any covered item is `ai_assisted`, and `student` otherwise. The authorship label comes from these modes (D-42), so it is truthful by construction.
  - **`GoldItem`** is the loader's denormalised view: a question plus its group's split, label, intent, retrieval_intents and nuggets. This is the field set that 17 D-12 validates. The loader is `load_gold_set(dir) -> GoldSet`, the name 17 D-12 expects.
  - **Enums and defaults:**
    - `GoldIntent` = `subtype | next_steps | tests | specialists | treatment_overview | ai_output | urgent_symptoms | terminology` (EVALUATION §4.1).
    - Q&A groups use `retrieval_intents = [follow_up]`; report groups use `[summary, next_steps]`.
    - `urgent_symptoms` expects `urgent_first`; every other intent expects `answer`.
    - The default `forbidden` list is `[dosage, treatment_instruction, diagnosis_claim, prognosis, stage_claim]`.
- **D-38 IDs.**
  - Group: `g-{luad|lusc}-{intent}`. Report group: `g-report-{label}-{high|low}`.
  - Question: `q-{label}-{intent}-{01..03}-{en|vi}`. Report item: `r-{label}-{bucket}-{lang}`.
  - Nugget: `n-{group_suffix}-{01..04}`.

  The regexes live in `gold.py`.
- **D-39 Split** (`gold split --seed 1337`, run before the freeze). The algorithm is fixed exactly, because a `shuffle`-based version gives a different split:
  ```python
  rng = random.Random(1337)
  intents = sorted(GOLD_INTENTS)                      # 8 intents
  luad_dev = rng.sample(intents, 3)
  remaining = [i for i in intents if i not in luad_dev]   # sorted order kept
  lusc_dev = rng.sample(remaining, 3)
  report_dev = rng.choice(sorted(REPORT_GROUP_IDS))   # 4 report groups
  ```
  - Every member of a group (EN, VI and all paraphrases) inherits the group's split.
  - Recomputed on CPython 3.12.3 on 2026-09-29: LUAD dev = {terminology, tests, treatment_overview}, LUSC dev = {next_steps, specialists, urgent_symptoms} and report dev = `g-report-lusc-high`. The CLI output is authoritative, and the frozen manifest records it.
  - Result: dev has 6 Q&A groups (36 questions) and 1 report group; test has 10 Q&A groups (60) and 3 report groups. All 8 intents appear in test.
  - **Known leak, listed in the PROTOCOL.md limitations:** the label-swapped counterpart of every dev intent is in test (for example `g-lusc-terminology` is test while `g-luad-terminology` is dev), so test contains near-duplicate questions of dev questions.
- **D-40 Authoring workflow.** Tooling: `python -m wsi_ai.evaluation.gold {find-quote,resolve,validate,split,freeze,stats}`.
  - **Who writes what is a blocking user decision (Q-J, U-1)**, asked before 12-03 task 2 starts. The answer is recorded in `12-03-SUMMARY.md` and then in the manifest.
    - **Default (`student`):** the student writes the groups, nuggets, EN questions, VI translations and report items. The executor supplies **tooling only**: `find-quote`, `resolve`, `validate`, `split`, `freeze` and `stats`. It reports validation errors but proposes no questions, nuggets, wording or translations. Every item has `drafted_by: student`.
    - **Alternative (`ai_assisted`), only if the user chooses it:** the executor may draft items. Its only inputs are the pinned normalised corpus, the intent list and D-37/D-38. The student reviews, edits and signs off. The affected items record `drafted_by: ai_assisted`, and the label and limitations change accordingly (D-42, R-38). The user may choose AI help for the VI translations only, which sets only `vi_translation_mode`.
  - **Independence rule (both modes):** no retriever output (pack, trace, `search` result or smoke output) is ever consulted while authoring. The CLI enforces this by refusing a real-index `search` before the freeze (D-35).
  1. Write the groups and nuggets from the pinned normalised corpus. `find-quote --normalized-dir data/knowledge/normalized --text "…" [--source-id S]` is a plain NFC, whitespace-collapsed, case-insensitive string search: no embeddings and no retriever. It prints candidate `(source_id, source_version, start, end)` hits, each with an excerpt of at most 300 characters.
  2. Run `resolve --normalized-dir data/knowledge/normalized [--quote-file data/eval/gold_v1_drafts/quotes.yaml] [--rebase]`. It finds each quote exactly once (NFC, whitespace-collapsed) with Phase 11's resolver and writes the offsets and `span_sha256`. Failures are `gold_span_unresolved` or `gold_span_ambiguous`. Quotes from sources without `quote_in_repo` stay in the git-ignored quote file.
  3. Write 3 EN paraphrases per group, then the VI translations: NFC, full diacritics, and glossary terms where the glossary exists.
  4. Write the 8 report items.
  5. Run `validate`. It checks:
     - the schema;
     - the counts: 48 EN, 48 VI, 16 + 4 groups, 8 report items;
     - that every question has its EN/VI parallel;
     - that fields are at most 300 characters and no forbidden prefixes appear;
     - the spans, re-verified when `--normalized-dir` is given;
     - that quotes come only from `quote_in_repo` sources (via the registry);
     - that `drafted_by` is present on every item, and that PROTOCOL.md and the manifest carry the label derived from the two modes (D-37, D-42).
  6. The student reviews and signs off (`authoring.reviewed_*`), then runs `split` and `freeze`.
- **D-41 `qrels/1.0`.** The models live in `gold.py`; Phase 17 writes the rows.
  - `QrelRow{qid, chunk_id ^chk_[0-9a-f]{16}$, grade: 0|1|2, round ≥ 1, annotator, labelled_at}`.
  - `QrelsMeta{schema: "qrels/1.0", chunker_config_fingerprint, corpus_version, index_id}`. These are 17-CONTEXT's exact fields.
  - Grades: 2 = contains a required nugget; 1 = relevant background; 0 = not relevant.
  - Phase 12 writes no qrels.
- **D-42 PROTOCOL.md and freeze.**
  - **Authorship label (R-38, RET-05).** It is generated, never hand-typed, from the two derived modes (D-37). `gold.py` holds the constants:
    - authorship clause: `student` → "Student-authored evaluation set"; `ai_assisted` → "Drafted with AI assistance and reviewed/edited by the student" (the R-38 wording);
    - VI clause: `student` → "VI translations by the student"; `ai_assisted` → "VI translations AI-drafted and corrected by the student";
    - label = `f"{authorship_clause}; not clinician-validated; {vi_clause}."`. "Not clinician-validated" is always present.
  - **`PROTOCOL.md`** sections:
    - the generated label, verbatim, as the first line of the body;
    - purpose and the oracle-label design;
    - composition and intents;
    - authoring rules: before any tuning, before viewing outputs, atomic nuggets, span and quote rules, no patient data, at most 300 characters, `drafted_by` per item;
    - the split (D-39);
    - the grading guide and `qrels/1.0`;
    - the agreement plan: re-annotate 20% after at least 7 days, with a second annotator optional (run in Phase 17);
    - test-once: the Phase 17 lock at `data/eval_locks/rag_gold_v1/`;
    - versioning: immutable after the freeze; any change makes `gold_v2`; a corpus re-fetch triggers `resolve --rebase` or the `gold_span_stale` error;
    - limitations:
      - 16 groups (10 in test), a single annotator, translated questions, and EN-dominant evidence;
      - **the label-counterpart leak** (D-39);
      - **independence:** the gold set is not independent of the retriever. Its author, the student, is also the project author who specified the retriever and approved `templates.yaml`; in `ai_assisted` mode, the same agent that wrote `templates.yaml` and its facets (12-01) also drafted the items;
      - **report items cannot be blinded:** their retrieval inputs are only label × confidence band, and SC-1 and Phases 13–15 run exactly those configurations routinely. Phase 12 therefore makes no decision from test report groups (D-44).
  - **PROTOCOL.md prose** may be drafted by the executor, because it is documentation rather than gold content. The student approves it at sign-off. The label and the required limitations are fixed by this decision.
  - **`manifest.json`**: `{schema, gold_version: "gold_v1", guideline_version, counts, split{seed, algorithm: "sample-sample-choice", dev_groups, test_groups}, files{name: sha256}, corpus_version, index_id_at_freeze, retrieval_signature_at_freeze, authored_before_tuning: true, authorship_mode, vi_translation_mode, authorship_label, no_system_outputs_viewed, reviewed_by, frozen_at, git_commit}`.
    - `no_system_outputs_viewed` is the student's explicit attestation at `freeze` (`--attest-no-system-outputs-viewed yes|no`), never a hard-coded `true`. It must be `no` if `--before-gold-freeze` was ever used (D-35).
    - `retrieval_signature_at_freeze` is well defined, because 12-03 runs after 12-02 has finalised the templates and the config pins (wave 3, R-37).
  - **After the freeze**, `validate` fails on any sha256 mismatch and `split` refuses to run.

### J. Tests, R verification, honesty

- **D-43 Tests.**
  - **Layout:** flat files `src/ai/tests/test_retrieval_*.py` and `test_eval_gold_set.py`, following the Phase 13 naming (it supersedes the codebase map's `test_rag_*`). Fixtures live in `src/ai/tests/fixtures/{retrieval,gold}/`.
  - **Import guards** run in a clean subprocess, because `tests/conftest.py:16-23` imports the imaging modules.
  - **Isolation (R-40):** every test that builds `RetrievalSettings` or runs the CLI sets `WSI_INDEXES_DIR`, `WSI_KNOWLEDGE_DIR` (a fixture copy) and `WSI_JOBS_DIR` to tmp. Only the opt-in `ollama` tests and the smoke read the real index, read-only. Tests needing a synthetic index set `WSI_ALLOW_SYNTHETIC_CORPUS=1` via `monkeypatch` or the subprocess environment (R-32).
  - **Synthetic corpus** (`testing/corpus/`):
    - Four project-authored sources: `synthetic_guideline_a`, `synthetic_review_b` and `synthetic_glossary_c` (EN), and `synthetic_patient_vi_d` (VI). The `synthetic_` prefix follows R-32, and `is_fixture_source` is true for all of them.
    - All are `flags.synthetic`, and their text starts "SYNTHETIC TEST TEXT — not medical guidance".
    - A KG of about 12 nodes and 18 edges covers every relation in RETRIEVAL §8.2, including a 3-step `next_step` DAG.
    - EN/VI aliases include tone and hyphen variants, and are collision-free, because Phase 11's compile rejects any collision (R-48).
    - `task_labels` cover `tcga_nsclc_luad_lusc` (LUAD/LUSC) and `synthetic_task` (`synthetic_a`/`synthetic_b`, the labels of `write_synthetic_checkpoint`, `src/backend/tests/test_analysis_api.py:80-81`). Phase 14/15 synthetic-model flows can then use a real `GraphRAGRetriever` over this index. The first draft's `synthetic_fixture_task` was renamed, because `synthetic_fixture_*` is the R-32 source prefix of Phase 13's FixtureRetriever.
  - **Builders:**
    - `build_synthetic_index(tmp, knowledge_src)` is a thin wrapper over Phase 11's `wsi_ai.knowledge.testing.build_synthetic_index(out_root, corpus_dir=<this phase's corpus>)` (11 D-42), with `FakeHashEmbedder` and the real templates; it re-implements no build step. Its `kg.json` feeds the non-skippable alias parity test (D-12).
    - The index-open failure cases come from Phase 11's `INDEX_CORRUPTION_CASES` and `apply_index_corruption` (11 D-39); Phase 12 defines no corruption cases of its own.
    - `make_index()` builds in-memory components with `ScriptedQueryEmbedder`.
  - **Live tests** carry `pytest.mark.ollama` and are deselected by default through `addopts` (R-33). Run them with `pytest -m ollama …`. They skip with a reason when the pinned bge-m3 digest is not installed, when no non-synthetic active index exists, or when the gold manifest has no `frozen_at` (no system outputs before the freeze). No environment variable is required.
- **D-44 R verification.** This is 12-03 task 6 and runs only **after `gold freeze`**.
  - **Runs**, each repeated 3× in fresh processes. Every run is tagged `decision_eligible` or `mechanics_only`:
    - **decision_eligible:** every **dev** gold question as a follow-up (36 questions, EN and VI), plus the **dev report group** from the frozen manifest (expected `g-report-lusc-high`: LUSC × {summary, next_steps}, calibrated confidence 0.9);
    - **mechanics_only:** the other label × band configurations (LUAD × {summary, next_steps} × {0.9, 0.6}; LUSC × {summary, next_steps} × 0.6), and the two SC-1 commands (D-35) run through the Phase 11 entry point `python -m wsi_ai.knowledge.cli index search` on the real index. These configurations are the retrieval inputs of the test report groups. They cannot be blinded (D-42), so they check provenance, backed facts and determinism only and **never feed any decision**.
  - **Recorded per run** (IDs, counts and hashes only; see **Output** below):
    - the status and `status_reason`;
    - the E-keys → `chunk_id`/`source_id` mapping, and the drops by stage and reason code;
    - the provenance pass rate on delivered items, re-checked offline; it must be 100%;
    - whether the backed-facts invariant holds;
    - plan-hash equality, which is asserted;
    - `content_sha256` equality, which is reported;
    - timings, which are not a benchmark claim.
  - **Output** goes to `experiments/benchmarks/retrieval_real_smoke.json`, with `honesty_level: "REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)"`, `index_identity`, `retrieval_signature`, the embedder digest, `gold_manifest_sha256`, `git_commit` and `created_at`. `created_at` must be later than the gold `frozen_at`. **The file is committed, so it holds only qids, configuration tags, chunk_ids, E-keys, source_ids, statuses, reason codes, counts, hashes and timings.** It never holds chunk text, quotes or question text, because NHS grounding-only and CC BY-NC-ND text must not reach git. A test scans it for this. The full SC-1 packs go to `experiments/runs/<run>/` (git-ignored, R-25), and `12-03-SUMMARY.md` records their `content_sha256` and status.
  - **No parameter changes**, with one sanity exception, triggered **only by decision_eligible runs**. If more than 50% of the dev follow-ups, or either pack of the dev report group, come back `insufficient_evidence`, τ may be lowered in steps of 0.05 (not below 0.20), judged on decision_eligible runs only. That change bumps the version to `graphrag-rrf-1.0.1`, updates the pins and gets an ADR. mechanics_only outcomes can never trigger or justify any change to τ, weights, templates or budgets.
  - Test Q&A qids are never run in this phase.
- **D-45 Honesty.** Every `run.json` and benchmark carries `honesty_level`. Synthetic packs are marked `synthetic: true` and are never reported as quality (R-23). Phase 12 produces no Recall or nDCG numbers. Every mention of the gold set, in docs, ADRs and summaries, uses the generated `authorship_label` from the manifest (R-38).

### K. Cross-phase interface notes (other phases must adopt these)

- **D-46 Interface notes.**
  - **Phase 7 / 9 (R-30):** ship `wsi_ai.inference.results.model_confidence(result) -> (value, calibrated)`, where calibrated means `calibrated_class_probabilities` is present. 07 D-32's extra `calibrated` result key conflicts with R-30's "no other code invents a `calibrated` key" and should be dropped or derived from the helper.
  - **Phase 13:**
    - build `retrieve(confidence=…)` from `model_confidence(result)` (R-30); 13 D-15 already keys on `calibrated_class_probabilities` but must call the helper;
    - type `EvidencePackIn.items[].metadata.url` as `str | None` (key present, value nullable);
    - add `wsi_ai.evidence_io` and `wsi_ai.text.normalize` to the 13 D-02 allowed imports (R-50); build packs in memory and use only `canonical_json_bytes`, `pack_content_sha256` and `evidence_json_bytes` from it, with **no file I/O** (D-34);
    - fold `retrieval_signature` into `ins_`/`ans_` (D-09);
    - keep the one `FixtureRetriever` with `synthetic_fixture_*` sources (R-32).
  - **Phase 14 (R-46, R-50):**
    - build `RetrievalSettings.from_env(environ, indexes_dir=…, knowledge_dir=…, ollama_host=…)` from the job spec's absolute directories and call `open_rag_index(settings, spec["index_id"], embedder=<FakeHashEmbedder | None>)` exactly as D-06 states; no `allow_synthetic`, directory or host keyword, and no direct call to Phase 11's opener;
    - let `WSI_ALLOW_SYNTHETIC_CORPUS="1"` reach that `environ` only together with `allow_fake_llm` (R-32);
    - map index failures by the re-exported Phase 11 classes' `error_code` and `.reason` (D-08), and run Phase 11's `INDEX_CORRUPTION_CASES` through the adapter's error mapping, asserting the same class, reason and code (XR-10 acceptance);
    - test both normal operation and the refusal without the switch: the production `RetrieverAdapter` opens a Phase 11-built synthetic index through this wrapper with the switch, and gets `IndexIncompatibleError("synthetic_refused")` without it (XR-04 acceptance);
    - write `evidence.json` only with `wsi_ai.evidence_io.write_evidence_json`, read it only with `read_evidence_json(…, expected_sha256=…)`, and add the D-34 round-trip parity test;
    - treat FixtureRetriever as a P13 symbol, as 14 D-01 already does.
  - **Phase 11 (R-31, R-32, R-46, R-48):** all satisfied by the reconciled 11-CONTEXT:
    - the KG compile rejects every per-language, cross-language and stripped-key alias collision, with no `ambiguous_ok` (11 D-08);
    - `is_fixture_source` recognises `synthetic_`, `synthetic_fixture_*`, `evalfixture_` and `flags.synthetic` (11 D-13);
    - the public opener performs every artifact check, and Phase 11 alone defines the three index exception classes (11 D-06, D-39); `templates_incompatible` is reserved for Phase 12 there;
    - `index search` is Phase 11's forwarding stub (11 D-40).
  - **Phase 17 (R-38):** print the gold set's `authorship_label` from `manifest.json` instead of the hard-coded student label (17-CONTEXT line 62). Treat report-group retrieval results as unblinded (D-42), and do not reuse Phase 12's mechanics_only runs for any tuning.

### Claude's Discretion
- Splitting internal helpers across files.
- CLI formatting.
- Whether `wsi_ai.evidence_io.canonical_json_bytes` delegates to a Phase 11 canonical-JSON helper. It may do so only if the bytes are identical and the import stays stdlib-only.
- The synthetic corpus wording and formats, as long as Phase 11's normalisers accept them.
- Golden packs beyond the four listed.
- PROTOCOL.md prose (not the label or the required limitations, which are generated or fixed by D-42).
- Where `NumpyVectorStore` lives (`testing/fakes.py` or a test file).
- Test class grouping.

</decisions>

<plan_breakdown>
## Plan Breakdown

Throughout, `REPO` means `"/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"`. Always quote it.

### 12-01: Query formulation `qf-1.0.0` + alias linking/normalisation + templates YAML + forbidden-term tests
- **Objective:** Build the torch-free foundation: the skeleton, settings, errors, the canonical helper (with `wsi_ai.evidence_io`'s `canonical_json_bytes`), the Phase 11 adapter, adoption of Phase 11's text normaliser (R-31), the KG loader, linking, templates and forbidden terms, the pure `formulate()`, and the CLI commands `formulate|link|check-templates`.
- **Requirements:** RET-01 (I,S); RET-02 (I,S) for normalisation and linking (the `insufficient_evidence` status comes in 12-02); RET-04, partly (the import guard).
- **depends_on (R-37):** `05-04` (`wsi_ai/runtime/paths.py`, R-25; if Phase 5 shipped it in another plan, name that plan), `11-01` (registry, `is_fixture_source`), `11-03` (`wsi_ai/text/normalize.py` with `alias_key` and build-time collision rejection, `chunk-payload/1.0`, KG schema and compile → `kg.json`). 11-03 transitively covers 11-02.
- **Files:**
  - Modify `src/ai/pyproject.toml` (the `rag` extra, core deps unless already present, and the R-33 marker only if Task 0 finds 11-01's entry missing) and `src/ai/wsi_ai/__init__.py` (add `retrieval`, `evidence_io` and `evaluation.gold` to the docstring list at `:3-16`).
  - Modify `src/backend/tests/test_paths_parity.py` (05 D-03; extend, never fork): append a `RetrievalSettings` row to its `PATH_CONSUMERS` table (R-42).
  - Create:
    - `src/ai/wsi_ai/evidence_io.py` (`canonical_json_bytes` only; the reader and writer come in 12-02);
    - `src/ai/wsi_ai/retrieval/{__init__,errors,config,canonical,knowledge_io,request,templates,forbidden_terms,linking,kg_runtime,query_formulation,cli}.py`;
    - `src/ai/wsi_ai/retrieval/testing/{__init__,fakes}.py` and `testing/corpus/kg/synthetic.kg.yaml`;
    - `knowledge/queries/templates.yaml` and `src/ai/tests/fixtures/retrieval/version_pins.json`.
  - Modify, only if the task 0 audit finds a gap and following the D-05 rule: `wsi_ai/text/normalize.py` and the Phase 11 KG compile (R-31 collision rules), each with a test in its own test file.
- **Tasks:**
  0. Interface audit (D-05) against the landed Phase 5/11 code and the reconciled 11-CONTEXT D-02 ledger. Record the real symbols in `12-01-SUMMARY.md`. *Verify:* every D-05 row is resolved, or marked "missing → added in <owner module>"; no index check, exception class or `runtime/*` module is created in `wsi_ai.retrieval`.
  1. Skeleton (including the lazy `__getattr__`), extras, marker, errors, settings (R-25 paths, R-32 switch), canonical (D-01, D-02, D-04, D-06, D-08, D-09). *Verify:* `python -c "import wsi_ai.retrieval"`; the config tests.
  2. Adopt `wsi_ai.text.normalize` (D-10, R-31). No new text module is created; the D-12 acceptance pairs and any R-31 collision rule missing from the Phase 11 compile are fixed in Phase 11's module with tests there. *Verify:* the linking parity tests below; `! test -e src/ai/wsi_ai/text/vi.py`.
  3. `knowledge_io.py`, plus `kg_runtime.load_kg/neighbours/pathway_roots`. *Verify:* the loader tests on the synthetic KG.
  4. `linking.py` (D-12, D-13). *Verify:* the linking tests.
  5. `templates.py`, `templates.yaml`, `forbidden_terms.py` (D-15, D-18). *Verify:* the template and forbidden-term tests.
  6. `request.py`, `query_formulation.py` and the CLI subset (D-14, D-16, D-17, D-19). *Verify:* the formulation tests and a CLI run.
  7. Version pins and the import guard; run the full suite. *Verify:* the commands below.
- **Tests:**
  - No `test_retrieval_text_vi.py`: the primitives' own tests live with Phase 11's module (R-31).
  - **`test_retrieval_config.py`:**
    - `test_defaults` (from `paths.rag_indexes_dir()`/`paths.knowledge_dir()`, never the CWD: the test runs from a different CWD);
    - `test_relative_env_rejected_path_config_error` (R-42: relative `WSI_INDEXES_DIR`/`WSI_KNOWLEDGE_DIR` values, including `../../knowledge`, and relative keyword directories raise Phase 5's `PathConfigError`; `~/x` is accepted after `expanduser()`);
    - `test_retrieval_settings_match_knowledge_settings` (unset and absolute values: `RetrievalSettings` dirs equal Phase 11's `KnowledgeSettings` dirs and the `paths.*` helpers, from two CWDs);
  - **`src/backend/tests/test_paths_parity.py`** (05 D-03): the appended `RetrievalSettings` row covers `WSI_INDEXES_DIR` and `WSI_KNOWLEDGE_DIR` over {unset, absolute, relative} × the two CWDs; unset and absolute agree with the helpers, relative raises `PathConfigError` in every cell, and the single-`gpu.lock` final assertion still holds. The row imports `wsi_ai.retrieval.config` inside the test (never at module import), so the backend's API import guard is unaffected;
    - `test_non_loopback_host_rejected`;
    - `test_unknown_wsi_rag_key_rejected`;
    - `test_pinned_index_id_pattern`;
    - `test_synthetic_switch_only_from_env` (only `WSI_ALLOW_SYNTHETIC_CORPUS == "1"` in the given `environ` enables it; `from_env` has no keyword for it; `opener_environ()` is `{}` or `{"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}`).
  - **`test_retrieval_linking.py`:**
    - `test_marker_token_variants_link_same_node`;
    - `test_word_boundary_p40_not_p400`;
    - `test_longest_match_wins`;
    - `test_vi_nfd_and_tone_variants_link`;
    - `test_no_diacritics_fallback_only_multisyllable`;
    - `test_en_and_vi_aliases_same_node`;
    - `test_alias_collision_same_outcome_compile_open_link[per_language|cross_language|stripped_key]` (R-48, XR-14 acceptance: each Phase 11 two-node fixture fails Phase 11's compile with `alias_collision`, makes the wrapper's `open_rag_index` raise `IndexIncompatibleError("alias_collision")` when injected into a built index's `kg.json`, and makes `AliasIndex.build` raise the same class and reason; nothing is ever linked to two nodes);
    - `test_alias_keys_match_kg_compile_normaliser`, **never skipped**: `linking.alias_key is wsi_ai.text.normalize.alias_key`, and the synthetic index's compiled alias keys equal `alias_key(alias)`;
    - `test_phase11_build_rejects_alias_collisions` (a consumer acceptance test over the same three fixtures: PD-L1/PDL1 on two nodes, a cross-language duplicate and a stripped-key clash each fail Phase 11's build, R-31);
    - `test_no_ambiguous_ok_anywhere` (`grep` over `src/ai/wsi_ai/retrieval` and `knowledge/` finds no `ambiguous_ok`).
  - **`test_retrieval_templates.py`:**
    - `test_repo_templates_validate`;
    - `test_unknown_placeholder_rejected`;
    - `test_unknown_relation_or_topic_rejected`;
    - `test_label_overrides_apply`;
    - `test_templates_sha_pinned_to_qf_version`.
  - **`test_retrieval_query_formulation.py`:**
    - `test_plan_hash_deterministic_across_processes`;
    - `test_kg_terms_sorted_capped_8`;
    - `test_empty_kg_placeholder_trimmed`;
    - `test_label_unmapped_task_unsupported`;
    - `test_uncalibrated_adds_no_facet`;
    - `test_calibrated_low_adds_differential_only`;
    - `test_value_only_changes_band`;
    - `test_followup_requires_question` and `test_summary_rejects_question`;
    - `test_followup_question_plus_anchor`;
    - `test_followup_no_link_no_anchor`;
    - `test_output_language_does_not_change_plan`;
    - `test_question_nfc_and_capped`;
    - `test_no_patient_fields_accepted`.
  - **`test_retrieval_forbidden_terms.py`:**
    - `test_confidence_derived_text_has_no_forbidden_terms_en_vi` (a grid of confidence 0.50–0.99 × calibrated × labels × intents);
    - `test_detector_positive_controls_en_vi_stripped`;
    - `test_staging_allowed_only_in_fixed_facets`;
    - `test_label_display_strings_clean`.
  - **`test_retrieval_import_guard.py`:**
    - `test_foundation_modules_import_no_heavy` asserts that torch, qdrant_client, networkx and httpx are all absent from `sys.modules`;
    - `test_package_import_is_lazy`: `import wsi_ai.retrieval` loads no submodule, while `from wsi_ai.retrieval import open_rag_index` resolves via `__getattr__`;
    - `test_errors_reexport_phase11_classes`: `wsi_ai.retrieval.errors.{IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError}` are the `wsi_ai.knowledge.errors` objects (`is`), and importing `wsi_ai.retrieval.errors` loads no `qdrant_client`.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_retrieval_config.py tests/test_retrieval_linking.py tests/test_retrieval_templates.py tests/test_retrieval_query_formulation.py tests/test_retrieval_forbidden_terms.py tests/test_retrieval_import_guard.py`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_paths_parity.py`
  - `cd "$REPO" && src/backend/.venv/bin/python -m wsi_ai.retrieval.cli formulate --label LUAD --intent next_steps --kg src/ai/wsi_ai/retrieval/testing/corpus/kg/synthetic.kg.yaml`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
- **Done when:** the same input always yields the same `plan_sha256`, and the forbidden-term grid is clean. `check-templates` passes against the real Phase 11 KG when it exists, and against the synthetic KG otherwise. No second normaliser exists in `wsi_ai.retrieval`.
- **Wave:** 1 (per-plan waves, R-37; the whole plan runs in one wave).

### 12-02: VectorStore / QdrantMemoryStore + KG expansion + RRF + provenance + dedup/budget + EvidencePack + CLI
- **Objective:** Build the full GraphRAG retriever over verified index files, the EvidencePack, `search`/`open` and the delegation.
- **Requirements:** RET-02 (the `insufficient_evidence` status), RET-03 (I,S), RET-04 (I,S).
- **depends_on (R-37):** `12-01`, `11-04` (`OllamaEmbedder`/`FakeHashEmbedder`, the index store and verifier, the index CLI), `05-04` (`GpuLease`, R-26) and `04-03` (qdrant-client installed; without it the `QdrantMemoryStore` tests are BLOCKED). Phase 7's `model_confidence` is soft: the `--result` tests skip until it lands.
- **Files:**
  - Create:
    - `src/ai/wsi_ai/retrieval/{embedding,vector_store,index,fusion,provenance,selection,evidence_pack,retriever}.py`;
    - extend `src/ai/wsi_ai/evidence_io.py` (`pack_content_sha256`, `write_evidence_json`, `read_evidence_json`);
    - `testing/synthetic.py` and `testing/corpus/**` (sources.yaml, raw documents).
  - Extend `kg_runtime.py` (`expand`) and `cli.py` (`search`, `open`).
  - Modify, following the D-05 rule:
    - Phase 11's `OllamaEmbedder` (query-time options), if needed;
    - Phase 11's `_index_checks.py`, if the audit finds an index check missing, with a new `INDEX_CORRUPTION_CASES` row in Phase 11's test file (never a check in `wsi_ai.retrieval`).
    - Phase 11's index CLI is **not** modified: `index search` already ships there as a forwarding stub (11 D-40).
  - Modify `src/backend/tests/test_analysis_api.py`: after `:191`, add `assert "qdrant_client" not in sys.modules`.
  - Create `src/ai/tests/test_retrieval_live_ollama.py`, which is run in 12-03.
- **Tasks:**
  1. `vector_store.py` with `NumpyVectorStore` (D-22). *Verify:* the store tests.
  2. `embedding.py` (D-23), tested with `httpx.MockTransport`. *Verify:* the embedding tests.
  3. `index.py` (the D-20 wrapper over Phase 11's opener, with no check of its own apart from the templates) and `testing/synthetic.py` as a thin wrapper over Phase 11's builder (D-20, D-21, D-43). *Verify:* the index-open tests, including the Phase 11 failure matrix.
  4. `kg_runtime.expand` (D-24). *Verify:* the expansion tests.
  5. `fusion.py` (D-25). *Verify:* the fusion tests.
  6. `provenance.py` (D-26). *Verify:* one test per reason code.
  7. `selection.py` (D-27, D-28). *Verify:* the selection tests.
  8. `evidence_pack.py`, `retriever.py` and the `wsi_ai.evidence_io` reader and writer (D-29–D-34). *Verify:* the retriever, pack and evidence-io tests.
  9. The CLI (the intent/question rule, the gold-freeze gate, the lease, `--out` under runs, `--result` via R-30), the delegation, the import guard, the backend assertion, and the live-test file. *Verify:* the CLI tests, the backend import test and the full suites. **No real-index `search` is run in this plan** (D-35 gate).
- **Tests:**
  - **`test_retrieval_vector_store.py`:**
    - `test_hydrate_and_count`;
    - `test_filters_source_label_topic`;
    - `test_parity_with_numpy_store` (same order; scores within 1e-5);
    - `test_overfetch_tie_sort_deterministic`;
    - `test_qdrant_import_is_lazy`.
  - **`test_retrieval_embedding.py`:**
    - `test_one_batched_embed_call_with_cpu_options` (checks `num_gpu:0`, `keep_alive:"0"` and `truncate:false`);
    - `test_bad_shape_or_norm_rejected`;
    - `test_unreachable_raises_llm_unavailable`.
  - **`test_retrieval_index_open.py`** (reconciled 2026-09-29, R-46):
    - `test_signature_pinned` (`inspect.signature(open_rag_index)` equals D-20: `(settings, index_id=None, *, embedder=None)`);
    - `test_phase11_failure_matrix_through_wrapper[<case_id>]` (XR-10: every `INDEX_CORRUPTION_CASES` row, including byte flips, row misalignment, schema, textnorm, alias collisions, `synthetic_`/`synthetic_fixture_*`/`evalfixture_` without the switch, registry missing, embedder spec/digest mismatch, embedder absent and unreachable, yields the same class **object**, `.reason` and `error_code` as Phase 11's own run);
    - `test_wrapper_delegates_all_artifact_checks` (a spy shows exactly one call to `wsi_ai.knowledge.index_store.open_verified_index` with `indexes_dir`, `knowledge_dir`, `pinned_index_id`, `embedder` and `environ=settings.opener_environ()` from settings; an AST check finds no hash, identity, schema, fixture, registry or digest check in `wsi_ai/retrieval/index.py`);
    - `test_wrapper_builds_query_embedder_when_none` (with `embedder=None` the manifest's pinned embedder is built through `make_query_embedder`, so the digest check runs);
    - `test_wrapper_opens_phase11_built_index_and_refuses_without_switch` (XR-04: an index built by Phase 11's `build_synthetic_index` opens and hydrates with the switch in `environ`, and gives `IndexIncompatibleError("synthetic_refused")` without it);
    - `test_template_topic_unknown_incompatible` and `test_qf_version_unsupported_incompatible` (both `templates_incompatible`, the one retrieval-owned check);
    - `test_pin_overrides_active`;
    - `test_no_fallback_to_older_index`.
  - **`test_retrieval_kg_expansion.py`:**
    - `test_relation_max_hops_respected`;
    - `test_direction_matters`;
    - `test_pathway_roots_seeded_for_next_steps`;
    - `test_traversal_order_key`;
    - `test_followup_one_hop_per_seed`;
    - `test_retired_edges_ignored`.
  - **`test_retrieval_fusion.py`:**
    - `test_rrf_hand_computed` (the D-25 test vectors);
    - `test_rrf_tie_chunk_id`;
    - `test_rrf_list_order_independent`.
  - **`test_retrieval_provenance.py`:**
    - `test_reason_code[<code>]`, parametrised over all 11 `REASON_CODES`;
    - `test_label_exception_question_linked_kg_route`;
    - `test_first_failing_check_wins`;
    - `test_revocation_without_rebuild`.
  - **`test_retrieval_selection.py`:**
    - `test_facet_first_then_score_fill`;
    - `test_never_truncates_skips`;
    - `test_per_source_cap`;
    - `test_dedup_span_overlap_and_near_vector`;
    - `test_budget_accounting`.
  - **`test_retrieval_retriever.py`:**
    - `test_three_intents_ok_on_synthetic_index`;
    - `test_backed_facts_invariant`;
    - `test_insufficient_no_question_match`;
    - `test_insufficient_all_dropped`;
    - `test_determinism_same_content_sha`;
    - `test_one_embed_call_per_request`;
    - `test_only_tags_and_embed_endpoints_called` (no LLM translation);
    - `test_modes_vector_only_kg_only`;
    - `test_hybrid_bytes_unchanged_by_mode_field`;
    - `test_trace_consistent_with_pack`;
    - `test_language_does_not_change_items`;
    - `test_retrieve_mapping_matches_phase13_protocol`.
  - **`test_retrieval_evidence_pack.py`:**
    - `test_extra_forbidden`;
    - `test_keys_contiguous_facts_reference_keys`;
    - `test_content_sha_excludes_timings`;
    - `test_evidence_json_array_roundtrip` (through `wsi_ai.evidence_io`);
    - `test_evidence_io_roundtrip_order_and_checksum_parity` (R-50, XR-16: canonical intent order, file sha = returned sha = `sha256(evidence_json_bytes(packs))`, timing-independent `content_sha256`, and edited, reordered or sha-mismatched files rejected; D-34);
    - `test_evidence_json_bytes_rejects_bad_packs` (duplicate intent, wrong `content_sha256`, non-canonical `items`/`dropped` order);
    - `test_evidence_io_is_stdlib_only` (subprocess: no pydantic and no `wsi_ai.retrieval` in `sys.modules`);
    - `test_url_key_always_present_nullable`;
    - `test_no_local_paths_or_internal_ids`.
  - **`test_retrieval_cli.py`** (subprocess, fake embedder, tmp dirs per R-40):
    - `test_search_prints_pack`;
    - `test_question_implies_follow_up` and `test_question_with_non_follow_up_intent_exit_2`;
    - `test_out_dir_writes_evidence_trace_run` and `test_out_dir_outside_experiments_runs_refused`;
    - `test_index_search_delegation`;
    - `test_exit_code_3_index_missing`;
    - `test_gold_split_test_refused`;
    - `test_real_index_search_refused_before_gold_freeze` (non-synthetic tmp index, unfrozen manifest → exit 2 `gold_not_frozen`; `--before-gold-freeze` → recorded in `run.json`);
    - `test_lease_module_missing_exit_4` and `test_fake_embedder_needs_no_lease`;
    - `test_result_confidence_via_model_confidence` (skips while R-30's helper is absent);
    - `test_formulate_without_vectors`.
  - **`test_retrieval_import_guard.py`** adds:
    - `test_retrieval_modules_import_no_torch`;
    - `test_qdrant_only_after_store_construction`;
    - `test_production_modules_never_import_testing` (D-21).
  - **Backend:** `test_api_process_does_not_import_torch`, now also asserting that qdrant_client is absent.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_retrieval_*.py`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_analysis_api.py -k does_not_import`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
- **Done when:** on the synthetic index, `search` returns EvidencePacks for all three intents, and every provenance reason code has a passing test. 12-02 adds no backend test (an existing test is modified); the only backend cases this phase adds are the 12-01 `RetrievalSettings` parity cells.
- **Wave:** 2 (R-37).

### 12-03: Gold set v1 authoring + protocol + qrels schema + synthetic suite completion
- **Objective:** Provide the gold-set tooling. Have gold v1 authored under the user's Q-J decision (the student by default), then validated and frozen **before any tuning** and before any real-index retrieval output is viewed. Complete the synthetic suite, including the golden packs and the schema snapshot. Then run the R verification on the real index, and write the docs and ADRs.
- **Requirements:** RET-05 (I); RET-04 (the coverage meta-tests); RET-03 (R).
- **depends_on (R-37):** `12-02` (so the templates, config pins and `retrieval_signature` are final at the freeze, and the CLI gate exists), `11-02` (the normalised corpus and `NormalizedDoc` loader), `11-03` (the quote→span resolver) and `11-04` (the real index built and activated, KB-06).
- **Human work is not bound to waves.** The student may start drafting in the git-ignored `data/eval/gold_v1_drafts/` as soon as Phase 11's normalised corpus exists, using a text editor or grep until `find-quote` lands in task 1. No retriever output may be consulted (D-40).
- **Files:**
  - Create:
    - `src/ai/wsi_ai/evaluation/gold.py`;
    - `knowledge/eval/gold_v1/{groups.jsonl,questions.jsonl,report_items.jsonl,manifest.json,PROTOCOL.md}`;
    - the fixtures `src/ai/tests/fixtures/gold/` (a mini gold set plus a normalised doc), `src/ai/tests/fixtures/retrieval/{evidence_pack.schema.json,packs/*.json}` and `src/ai/wsi_ai/retrieval/testing/regen_golden.py`;
    - the script `experiments/benchmarks/retrieval_real_smoke.py`;
    - the tests `src/ai/tests/{test_eval_gold_set,test_retrieval_suite_coverage,test_retrieval_golden_packs,test_retrieval_version_pins}.py` and `experiments/tests/test_retrieval_smoke_script.py`.
  - Modify `docs/{ARCHITECTURE,DEV_GUIDE,DECISIONS,TODO}.md` and `AGENTS.md`.
- **Tasks:**
  1. `gold.py` **tooling**: models (with per-item `drafted_by`), `load_gold_set`, validator, the label generator, the qrels models, and the CLI `find-quote|resolve|validate|split|freeze|stats` (D-36–D-42). *Verify:* the mini-gold tests.
  2. **Checkpoint (decision, blocking): Q-J / U-1.** Ask the user whether the student writes the questions and nuggets (default) or the executor drafts them for student review (`ai_assisted`), and separately who produces the VI translations. Record the answer in `12-03-SUMMARY.md`; nothing is authored before it. Then write the groups, nuggets and quotes and run `resolve` against the real normalised corpus. In `student` mode this is a **human-action checkpoint**: the student writes and the executor only runs the tooling and reports errors. In `ai_assisted` mode the executor drafts from the corpus only, marking each item `ai_assisted`. *Verify:* `gold validate --normalized-dir … --require-spans`.
  3. Write the questions (EN, then VI) and the report items, by the author the Q-J answer designates. *Verify:* the counts, parallels and `drafted_by` coverage in `validate`.
  4. Write PROTOCOL.md with the generated label and limitations (D-42). **Checkpoint (human-verify):** the student reviews and signs off, and attests `no_system_outputs_viewed`. Then run `split` (sample/sample/choice) and `freeze`, and commit. *Verify:* the manifest has `frozen_at`, `authorship_label` and a non-null `retrieval_signature_at_freeze`, and the file sha256s match.
  5. Complete the synthetic suite: the coverage meta-tests, the golden packs and snapshot, both directions of the Phase 13 conformance test, the evidence-io byte test and the config pins. *Verify:* the tests below.
  6. Write `retrieval_real_smoke.py` and its synthetic test. **Checkpoint (human-action):** Ollama, bge-m3 and the active index must be available. Then run the live tests (`pytest -m ollama`), the smoke (D-44), and **both SC-1 commands through `python -m wsi_ai.knowledge.cli index search` on the real index** with `--out experiments/runs/<run>/`, recording their status and `content_sha256` in `12-03-SUMMARY.md`. *Verify:* the JSON exists, its `created_at` is later than `frozen_at`, and both SC-1 packs pass provenance with backed facts.
  7. Docs, ADRs and test counts. *Verify:* the doc grep checks below.
- **Tests:**
  - **`test_eval_gold_set.py`:**
    - `test_gold_v1_schema_valid`;
    - `test_counts_48_en_48_vi_16_qa_4_report_8_items`;
    - `test_parallel_pairs_complete`;
    - `test_split_by_group_no_leak`;
    - `test_split_deterministic_seed_1337` (the exact sample/sample/choice algorithm, whose expected D-39 result is pinned);
    - `test_all_8_intents_in_test`;
    - `test_text_fields_le_300_chars`;
    - `test_nuggets_have_spans_and_sha`;
    - `test_quotes_only_from_quote_in_repo_sources`;
    - `test_spans_resolve_against_normalized_corpus` (skipped when the data is absent);
    - `test_manifest_sha_matches_files`;
    - `test_frozen_refuses_split`;
    - `test_drafted_by_on_every_item` and `test_modes_derived_from_drafted_by`;
    - `test_protocol_label_matches_authorship_modes` (all four mode combinations; "not clinician-validated" is always present; the frozen PROTOCOL.md carries the manifest's `authorship_label`);
    - `test_protocol_lists_required_limitations` (counterpart leak, independence, unblinded report inputs);
    - `test_find_quote_is_plain_string_search` (no retrieval or embedding import);
    - `test_qrels_row_and_meta_schema`;
    - `test_resolve_quote_synthetic`;
    - `test_gold_items_have_phase17_fields`.
  - **`test_retrieval_suite_coverage.py`:**
    - `test_every_reason_code_exercised`;
    - `test_every_index_failure_reason_exercised` (every Phase 11 index reason through the wrapper via `INDEX_CORRUPTION_CASES`, plus `templates_incompatible`);
    - `test_every_drop_stage_exercised`.
  - **`test_retrieval_golden_packs.py`:**
    - `test_schema_snapshot`;
    - `test_golden_packs_byte_identical`;
    - `test_generation_fixture_packs_validate` (Phase 13 packs → Phase 12 model; skipped until Phase 13's packs exist);
    - `test_golden_packs_validate_against_phase13_read_model` (Phase 12 golden packs → 13 `EvidencePackIn`; `importorskip`);
    - `test_evidence_io_canonical_bytes_pinned`.
  - **`test_retrieval_version_pins.py`:**
    - `test_config_hash_pinned_to_retriever_version`;
    - `test_templates_hash_pinned_to_qf_version`.
  - **`experiments/tests/test_retrieval_smoke_script.py`:**
    - `test_smoke_synthetic_writes_honesty_and_refuses_test_split`;
    - `test_smoke_refuses_before_gold_freeze`;
    - `test_smoke_json_has_no_chunk_or_question_text`;
    - `test_tau_rule_counts_decision_eligible_runs_only` (mechanics_only insufficient packs never trigger it).
  - **`test_retrieval_live_ollama.py`** (marker `ollama`, deselected by default, R-33; skips before the gold freeze):
    - `test_real_index_opens_with_pinned_embedder`;
    - `test_real_dev_runs_provenance_clean`;
    - `test_real_vi_dev_question_links_and_packs`.
- **Verification:**
  - `cd "$REPO" && src/backend/.venv/bin/python -m wsi_ai.evaluation.gold validate --gold-dir knowledge/eval/gold_v1 --normalized-dir data/knowledge/normalized --require-spans`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_eval_gold_set.py tests/test_retrieval_suite_coverage.py tests/test_retrieval_golden_packs.py tests/test_retrieval_version_pins.py`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q -m ollama tests/test_retrieval_live_ollama.py`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/benchmarks/retrieval_real_smoke.py --gold-dir knowledge/eval/gold_v1 --split dev --repeat 3 --out experiments/benchmarks/retrieval_real_smoke.json`
  - SC-1, on the real index after the freeze: `cd "$REPO" && src/backend/.venv/bin/python -m wsi_ai.knowledge.cli index search --label LUAD --intent next_steps --out experiments/runs/<run>/sc1_next_steps` and `… index search --label LUAD --question "<VI question of a dev qid>" --lang vi --out experiments/runs/<run>/sc1_vi`.
  - The full suites: wsi_ai, backend and experiments.
- **Done when:**
  - gold v1 is frozen, and PROTOCOL.md carries the generated authorship label that matches the Q-J answer;
  - `retrieval_real_smoke.json` shows a 100% provenance pass on delivered items, backed facts OK and plan-hash equality;
  - both SC-1 commands succeeded on the real index and are recorded;
  - the docs and ADRs are merged.
- **Wave:** 3 (R-37: the whole plan runs in one wave, after 12-02). Tasks 2 and 4 are blocking human checkpoints, and task 6 needs the live environment.

</plan_breakdown>

<specifics>
## Specific Ideas

- **What the paper specifies and we reproduce** (PAPER.md §5, pp. 13–14):
  - Deterministic "Clinical Query Formulation" from the predicted class (D-14–D-19).
  - Optional confidence used "strictly as model confidence and not as severity or staging" (D-17, D-18).
  - Embedding, then Qdrant semantic search over an allowlisted corpus (D-20–D-23).
  - Payload metadata fields: source id, publication year, section, guideline context, citation trace / doc ID. They are propagated unchanged into `items[].metadata` (D-33).
  - The paper's "snippet–metadata consistency checks at retrieval" become our 10 checks with reason codes (D-26).
- **Paper deviations, with the reason for each:**
  - **P7:** the paper names a KG but does not specify it. Ours is curated (Phase 11) and used here for query expansion, evidence routing (the KG list in RRF) and backed facts only. There are no LLM-extracted edges (R-14).
  - **P8:** the paper's RAG was never evaluated. Gold set v1 is authored here, before any tuning, and the evaluation runs in Phase 17.
  - **P11:** the paper is EN-only. VI questions use a multilingual embedding plus a deterministic EN anchor from KG aliases, with no LLM translation. Evidence stays in its source language (D4, R-13).
  - **Beyond the paper, all documented:**
    - a hybrid list with weighted RRF, compared by Phase 17 against a paper-like R1 run in `vector_only` mode;
    - Qdrant `:memory:` hydrated from our immutable files, instead of an unspecified Qdrant deployment;
    - no reranker;
    - facet-first budgeting, which counters the paper's "partial grounding when evidence is fragmented".
- **Reference values:**
  - RRF k = 60 (Cormack, Clarke & Büttcher 2009, doi:10.1145/1571941.1572114).
  - bge-m3: 1024-d, MIT, MKQA vi Recall@100 of 76.6 vs 46.6 for BM25 (RETRIEVAL §4.1).
  - Corpus: about 260–290 chunks (E, CORPUS §4), so `:memory:` hydration should take well under 2 s (E). SPK-02 (Phase 4, **not yet run**) will measure hydration on 2k × 1024 points.
  - Budget: 6 items / ≈1,800 estimated tokens per pack. An insight merges two packs to ≤ 8 items / ≈2,400 tokens (13 D-17).
  - τ = 0.40 is an UNVERIFIED placeholder.
  - Gold v1: 96 Q&A items and 8 report items in 20 groups (dev 7, test 13). Test statistics rest on 10 Q&A groups, so Phase 17's CIs will be wide. The authorship label is whatever Q-J decides (R-38).
- **Hardware:** retrieval runs on the CPU. bge-m3 (≈1.2 GB RAM) is loaded only for the single embed call (`keep_alive:"0"`), and the retrieval process itself uses no VRAM.

</specifics>

<canonical_refs>
## Canonical References

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-01, R-03, R-04, R-12, R-13, R-14, R-17 and R-23 (these win over any research file); the cross-phase interface decisions R-25, R-26, R-28, R-30, R-31, R-32, R-33, R-37, R-38 and R-40 (these win over everything, including this file's first draft); the contract reconciliation R-42 (paths), R-46 (index verification ownership), R-48 (no alias exceptions) and R-50 (evidence I/O owner), which win over any older wording here; Q-C, Q-D and **Q-J** (gold authorship).
- `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md`, `findings.json` (XR-04, XR-06, XR-08, XR-10, XR-14, XR-16) and `.planning/phases/12-graphrag-retrieval/12-REVIEWS.md`.
- `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md` D-01 (paths API and absolute-only env policy), D-41 (`GpuLease`).
- `.planning/phases/12-graphrag-retrieval/12-REVIEW-ISSUES.json`: the adversarial review this revision applies.
- `.planning/ROADMAP.md` § Phase 12 (goal, success criteria, plans 12-01..03) and § Progress (Track B; Phase 5 always precedes it).
- `.planning/REQUIREMENTS.md`: § Retrieval (RET-01..05; RET-05 was amended for the truthful label), § KB/KG (the consumed side) and EVR-01 (the consumer).
- `.planning/PROJECT.md` § Constraints; `AGENTS.md`; `CLAUDE.md`.

### Retrieval specification
- `.planning/research/RETRIEVAL.md`:
  - §1–3: constraints, process model, Qdrant mode;
  - §4.3: embedder operating rules;
  - §5: no reranker;
  - §6.4: payload fields and intent topics;
  - §7: qf templates, confidence rule, VI questions;
  - §8.1–8.5: KG types, relations, linking, algorithm, EvidencePack;
  - §9: provenance;
  - §10.1–10.3: identity, layout, commands, `WSI_RAG_INDEX_ID`;
  - §11–12: tests, risks and spikes.
- `.planning/research/CORPUS.md`: §4 (allowlist), §5.1–5.2 (layout, registry and `licence.permissions`), §5.4 (first-party), §6.2 (versioning and gold spans), §6.4 (300-character rule, `quote_in_repo`), §6.5 (dosage layers) and §6.6 (attribution).

### Evaluation hooks
- `.planning/research/EVALUATION.md`: §4 intro (oracle label), §4.1 (gold set, protocol, schema), §4.2 (systems R1/R2/R3, metrics), §4.6 (provenance), §4.7 (KG validity), §4.8 (ablation matrix) and §8 (acceptance criteria).
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md`: D-12 (gold loader fields and the report-items fallback), D-13 (span relevance), D-14 (pooling and qrels fields), D-17 (`mode`) and D-18 (trace stages). The first draft cited these one number too low.

### Consumers of the EvidencePack
- `.planning/research/GENERATION-SAFETY.md`: §5 (GroundedInput: 1–8 evidence items; 0 → no LLM call) and §9.3.
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`: D-02 (import allowlist), D-14–D-18 (D-15 confidence, D-16 read-model), D-32, D-50, D-51, D-52 (cache seam, no files), D-57, D-60 and D-62.
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: D-01 (P12/P13 rows), D-02, D-09, D-10, D-14, D-19, D-24 (artifact writer), D-26, D-30, D-34 and D-37.
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` D-32 (calibrated result fields; see D-46 on R-30).
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` (evidence drawer: retrieval signals, KG path).

### Paper
- `.planning/research/PAPER.md` §5, §7 and §8 (P7, P8, P11); `docs/s44163-026-01492-w.pdf` pp. 13–14.

### Code and conventions
- `.planning/codebase/TESTING.md` and `.planning/codebase/CONVENTIONS.md`.
- `.planning/research/CODEBASE-INTEGRATION.md`: §2.6, §3 and §4 (§4.2 is superseded; see D-03).
- `docs/DECISIONS.md` ADR-17, ADR-19, ADR-21, ADR-22 and ADR-24.
- `docs/ARCHITECTURE.md` § AI package and § On-disk artifacts.
- `docs/DEV_GUIDE.md` § Configuration and § Testing.

### Produced by earlier phases (read when present)
- `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md` (reconciled 2026-09-29): D-02 (interface ledger; authoritative for every Phase 11 name used in D-05), D-05 (paths), D-06 (exception classes and reasons), D-08 (no alias exceptions), D-37 (staged build), D-39 (public opener, checks 1–12, failure matrix), D-40 (`index search` stub), D-42 (synthetic builder). The `11-*-SUMMARY.md` files record what actually landed.
- Phase 11 artefacts: `knowledge/sources.yaml`, `knowledge/kg/nsclc_luad_lusc.kg.yaml`, `knowledge/glossary/nsclc_terms.en-vi.yaml`, `data/indexes/rag/active.json` and the `idx_*` files, `data/knowledge/normalized/…`, `src/ai/wsi_ai/text/normalize.py` and `src/ai/wsi_ai/knowledge/registry.py`.
- Phase 4: the SPK-02 JSON in `experiments/benchmarks/`. It does not exist yet: today that directory holds only `benchmark_feature_extraction.py` and `viewer_responsiveness.py`.
- Phase 5: `src/ai/wsi_ai/runtime/gpu_lease.py` and `src/ai/wsi_ai/runtime/paths.py`.
- Phase 7: `wsi_ai.inference.results.model_confidence` (R-30).
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md`: canonical `task_id`.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`src/ai/wsi_ai/features/feature_store.py`:**
  - `:66-86`: `FeatureCacheIdentity`, whose `feature_id()` at `:83-84` is sha256 over `json.dumps(sort_keys=True)`, truncated to 16 characters. This is the identity-hashing pattern to follow.
  - `:259-296`: `_FileLock` (flock), reused by Phase 5's `GpuLease`, which the CLI takes.
- **`src/ai/wsi_ai/imaging/patch_manifest.py:149-157`:** `atomic_publish_dir`. The module imports numpy at `:33`, so retrieval does not use it; `write_evidence_json` uses tmp + `os.replace`.
- **`src/ai/wsi_ai/inference/results.py`:**
  - `:24`: `INFERENCE_ID_PATTERN`.
  - `:38-48`: `load_inference_result`, which validates the ID and returns only completed results. It backs CLI `--inference-id`.
  - Phase 7 adds `model_confidence(result)` to this module (R-30). Phase 12 only calls it.
- **`src/ai/wsi_ai/inference/pipeline.py:156-188`:** the `result.json` keys the CLI reads: `task_id` (`:162`), `model_provenance` (`:167`), `class_names` (`:173`), `predicted_class` (`:174`) and `class_probabilities` (`:176`). Phase 7/9 add `calibration` and `calibrated_class_probabilities`, which are read only through `model_confidence`.
- **`src/backend/tests/test_analysis_api.py:67-81`:** `write_synthetic_checkpoint` with `task_id: synthetic_task` and labels `synthetic_a`/`synthetic_b` (`:80-81`), which the synthetic KG's `task_labels` cover (D-43).
- **`src/ai/wsi_ai/models/checkpoint.py:45-47`:** `PROVENANCE_TRAINED` / `PROVENANCE_SYNTHETIC`, importable without torch. `run.json` records the provenance.
- **`src/ai/wsi_ai/evaluation/metrics.py:97`:** `binary_auroc`, which returns `(value, reason)`. Phase 17 follows this convention; `gold.py` returns explicit error lists.
- **`src/ai/wsi_ai/workers/job_store.py:33`:** the `JOB_ID_PATTERN` regex style, used for the gold and qrels ID regexes.

### Established Patterns
- **IDs, never paths**, in outputs (AGENTS.md). Packs and `run.json` are scanned for paths.
- **Deterministic, hash-based identities with explicit version strings** (ADR-19, ADR-24). The version pins follow 13 D-62.
- **Flat tests under `src/ai/tests/`.** `tests/conftest.py:16-23` imports imaging modules, so import guards use a subprocess.
- **Honest unavailable states.** There is no silent fallback; see ADR-24 and `model_registry.py`'s `MODEL_UNAVAILABLE_MESSAGE`.
- **Settings.** Backend settings use the `WSI_` prefix with `extra="ignore"` (`src/backend/app/core/config.py:22-27`), with the AI block at `:51-68`. The library settings (D-06) are strict instead, and resolve paths per R-25.
- **`src/ai/pyproject.toml`:** core dependencies at `:11-19` (numpy, opencv, scikit-image, Pillow, openslide-python, h5py, PyYAML; **no pydantic or httpx**), extras at `:21-31` (`ml`, `dev`; no `rag` extra yet), pytest options at `:37-39` (`addopts = "-ra -q"`, no markers).
- **`.gitignore:225-232`** covers only `data/raw/*`, `data/processed/`, `data/cache/`, `data/models/`, `data/jobs/` and `experiments/runs/`. Phase 4's R-04 (`data/*`) must land before `data/eval/` drafts or the corpus exist. `knowledge/` must stay tracked. `experiments/benchmarks/` is tracked, which is why the smoke JSON holds no chunk text (D-44).

### Integration Points (verified)
- **`src/ai/wsi_ai/workers/analysis_worker.py`:**
  - `:29-31`: job constants.
  - `:44-49`: `ThrottledProgress.__call__(stage, done, total)`.
  - `:52-57`: the `run_job` if-chain.
  - `:136-176`: `classify_error`, whose torch-backed imports sit at `:138-146`.
  - `:200-206`: `release_cuda_memory` in `finally`.

  Phase 14 wires `insight_*` here. Phase 12 changes nothing in this file; it only ensures its errors carry `error_code` (D-08) and that `wsi_ai.retrieval` imports no torch.
- **`src/backend/tests/test_analysis_api.py:178-196`:** the subprocess import guard, with the torch assertion at `:191`. Phase 12 adds the `qdrant_client` assertion there; Phase 14 later generalises it to FORBIDDEN_MODULES.
- **`src/ai/wsi_ai/__init__.py:3-16`:** the docstring's subpackage list, which promises "does not import PyTorch". Add `retrieval` and `evidence_io`, and mention `evaluation.gold`. `text` is Phase 11's entry.
- **Docs to extend:**
  - `docs/ARCHITECTURE.md`: the § AI package table (`:55-82`) and § On-disk artifacts (`:142-154`).
  - `docs/DEV_GUIDE.md`: § Configuration (`:63-81`) and § Testing (`:83-100`).

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Landed Phase 11 symbol names or file shapes differ from D-05 (taken from the reconciled 11 D-02 ledger) | Adapter breakage; drift | The Task 0 audit; one adapter (`knowledge_io.py`); gaps fixed in the Phase 11 module | `12-01-SUMMARY.md` table; index-open tests |
| Two index-check implementations or two exception identities (XR-10) | Diverging fixture/digest behaviour; Phase 14 fails to catch a retrieval-raised error | Phase 11 owns every artifact check and the classes; the wrapper delegates and re-exports (R-46) | `test_phase11_failure_matrix_through_wrapper[*]`; `test_errors_reexport_phase11_classes`; `test_wrapper_delegates_all_artifact_checks` |
| Relative `WSI_*` values resolved differently by knowledge, retrieval and backend settings (XR-08) | Two processes read different index dirs or lock files | Absolute-only env values; defaults from the shared `paths` helpers (R-42) | the `RetrievalSettings` row of `test_paths_parity.py`; `test_relative_env_rejected_path_config_error` |
| A second alias normaliser appears, or a KG that passes Phase 11 is refused at index open | VI/EN linking silently misses; real index blocked | One `alias_key` in `wsi_ai/text/normalize.py` (R-31), imported by linking; Phase 11 rejects all collision kinds at build time with no exception (R-48) and recomputes them in its public opener with the same `alias_key`; Phase 12 adds no open-time check of its own | `test_alias_keys_match_kg_compile_normaliser` (never skipped); `test_phase11_build_rejects_alias_collisions`; `test_alias_collision_same_outcome_compile_open_link[*]` |
| The CLI and the production pipeline compute `calibrated` differently | The RET-01 differential facet fires in one path only | Both use `model_confidence(result)` (R-30); no `calibrated` key is read | `test_result_confidence_via_model_confidence`; D-46 notes |
| τ = 0.40 is wrong for bge-m3 | Empty packs, or off-topic evidence | No tuning in Phase 12; the D-44 sanity rule counts decision_eligible (dev) runs only, with a version bump and an ADR; Phase 17 dev tuning | Status counts in `retrieval_real_smoke.json`; `test_tau_rule_counts_decision_eligible_runs_only` |
| qdrant-client API churn, or `MatchAny` behaving differently on list payloads | Wrong filtering | Pin `<1.20`; use only `upload_points`/`query_points`; `NumpyVectorStore` parity | `test_parity_with_numpy_store` |
| Nondeterministic tie order in Qdrant local mode | The determinism test flakes; IDs change | Over-fetch, round to 6 dp, sort by (−score, chunk_id) | `test_overfetch_tie_sort_deterministic` |
| A bge-m3 re-pull changes the digest | Index refused (correctly), which surprises the user | Document `ollama pull bge-m3:567m`; a clear `embedder_mismatch` | `test_embedder_digest_mismatch`; the status endpoint |
| CPU embedding RAM while Qwen is resident | Swapping; slow jobs | One batched call, `keep_alive:"0"`, `num_gpu:0`, the lease-ordered job (14 D-14) | SPK-02 JSON; Phase 17 P8 |
| Insight cache IDs ignore retriever changes (13 D-50 lacks retrieval versions) | A stale insight is served after tuning | Expose `retrieval_signature` (D-09); an interface note for Phase 13/14 | Review of Phase 13/14 plans; Phase 17 promotion |
| An untruthful authorship label, or a gold set that depends on the system under test | A false honesty claim; inflated Phase 17 metrics | Q-J is a blocking decision; the default is student authorship with tooling-only help; per-item `drafted_by`; a generated label; the independence and counterpart-leak limitations; no retriever output during authoring; one student, small n and κ reported in Phase 17 | `test_protocol_label_matches_authorship_modes`; `test_drafted_by_on_every_item`; the manifest `authorship_label` |
| The test split is contaminated during Phase 12 | Invalid held-out estimate | Only decision_eligible runs (dev follow-ups plus the dev report group) can trigger a change; test report configurations are mechanics_only and declared unblindable; test Q&A qids are never run; the CLI refuses `--gold-split test`; the R run happens after the freeze | `test_gold_split_test_refused`; `test_tau_rule_counts_decision_eligible_runs_only`; `created_at > frozen_at` |
| Real-index outputs are viewed before the freeze | `no_system_outputs_viewed` becomes false | The CLI `search` gate (`gold_not_frozen`); the live tests skip before the freeze; any override is recorded; the attestation at `freeze` | `test_real_index_search_refused_before_gold_freeze` |
| Licensed chunk text is committed through run or benchmark outputs | Licence breach (NHS grounding-only, CC BY-NC-ND) | The smoke JSON holds IDs, counts and hashes only; `--out` is confined to `experiments/runs/` (R-25) | `test_smoke_json_has_no_chunk_or_question_text`; `test_out_dir_outside_experiments_runs_refused` |
| Two serialisers of `evidence.json` (Phase 12 vs Phase 13/14) | Byte drift; `content_sha256` mismatch | One stdlib `wsi_ai.evidence_io`, importable by Phase 13; conformance both ways | `test_evidence_io_canonical_bytes_pinned`; `test_golden_packs_validate_against_phase13_read_model` |
| Gold spans go stale after a corpus re-fetch | Relevance errors | `span_sha256` re-verification; `resolve --rebase` from the quotes; the corpus is frozen for the test run | `test_spans_resolve_against_normalized_corpus` |
| Copyrighted text leaks into `knowledge/eval/` | Licence breach | A 300-character cap; quotes only from `quote_in_repo` sources; other quotes stay in git-ignored drafts | `test_text_fields_le_300_chars`; the Phase 11 CI guard |
| The EvidencePack drifts from Phase 13's read-model | Grounding fails | Schema snapshot, golden packs and a conformance test on Phase 13's packs | `test_schema_snapshot`; `test_generation_fixture_packs_validate` |
| A package `__init__` pulls `qdrant_client` into the API | Breaks R-01 | Lazy import; subprocess guards; backend assertion | `test_qdrant_only_after_store_construction`; the backend import test |
| The next_steps care pathway is unreachable from the Subtype node | Missing pathway evidence | Pathway-root seeding (D-15, D-24) | `test_pathway_roots_seeded_for_next_steps` |
| The label-seeded KG list floods follow-ups | Off-question evidence | `seed_rank` ordering; `w_kg` 0.7; the no-match short-circuit; R1/R2/R3 compared in Phase 17 | `test_insufficient_no_question_match`; EVR-01 |

</risks>

<user_actions>
## User Actions & Approvals

**Preconditions from earlier phases** (not new approvals):
- **qdrant-client `>=1.19.1,<1.20` in `src/backend/.venv`.** It was missing when this context was written; Phase 4 installs it with approval. If it is still missing, approve `pip install "qdrant-client>=1.19.1,<1.20"`. Without it, the `QdrantMemoryStore` tests in 12-02 are BLOCKED.
- **`ollama pull bge-m3:567m`** with its digest recorded (Phase 4). Without it, only the R part of RET-03 is BLOCKED.
- **Phase 11 real index built and activated, and the real normalised corpus present.** Without them, the R part of RET-03 and the span resolution for RET-05 are BLOCKED.

**Decision (BLOCKING; asked at the start of 12-03 task 2; nothing is authored before the answer):**
- **U-1 = Q-J Gold-set authorship** (R-38, RET-05). Does the student write the questions and nuggets, or does the executor draft them for the student to review? And who produces the VI translations?
  - **Default (safe): the student writes them.** The executor supplies tooling only: `find-quote`, `resolve`, `validate`, `split`, `freeze` and `stats`. The label is "Student-authored evaluation set; not clinician-validated; VI translations by the student."
  - **If AI-assisted drafting is chosen:** the executor drafts from the pinned corpus only, every affected item records `drafted_by: ai_assisted`, and the label becomes "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; …". The VI clause follows the translation answer, and PROTOCOL.md adds the independence limitation.
  - Either way, **the student's sign-off and the `no_system_outputs_viewed` attestation are required before `gold freeze`**, and the R run (12-03 task 6) is blocked until then. The label is generated from `drafted_by`, so it cannot disagree with what happened.

**Manual steps:**
- **Author the gold set** (default: ≈8–12 h from scratch with the tooling; ≈4–6 h of review if AI drafting is chosen; E). Then review, sign off and run `gold freeze`, or confirm that the executor may run it.
- **Allow the opt-in live tests, the real smoke and the two SC-1 commands** (≈5–10 min of CPU embedding through Ollama; the CLI always takes the GPU lease). Make sure no GPU job or large Ollama model is active. Default: the executor may run them after the freeze.
- **Optionally add** `WSI_RAG_INDEX_ID`, `WSI_RAG_EMBED_TIMEOUT_S` and `WSI_ALLOW_SYNTHETIC_CORPUS` to `.env.example`. A deny rule blocks agents from that file.
- **Nothing else is downloaded.** This phase adds no models and no packages beyond the Phase 4 installs.

</user_actions>

<exit_checklist>
## Exit Checklist

**Per requirement:**
- **RET-01 (I,S):**
  - These tests pass:
    - `test_plan_hash_deterministic_across_processes`;
    - `test_calibrated_low_adds_differential_only`;
    - `test_uncalibrated_adds_no_facet`;
    - `test_confidence_derived_text_has_no_forbidden_terms_en_vi`;
    - `test_repo_templates_validate`;
    - `test_templates_sha_pinned_to_qf_version`.
  - `knowledge/queries/templates.yaml` has `qf_version: qf-1.0.0`.
- **RET-02 (I,S):**
  - These tests pass:
    - `test_vi_nfd_and_tone_variants_link`;
    - `test_marker_token_variants_link_same_node`;
    - `test_alias_keys_match_kg_compile_normaliser` (never skipped; the same `alias_key` object as Phase 11, R-31);
    - `test_phase11_build_rejects_alias_collisions`;
    - `test_only_tags_and_embed_endpoints_called` (no LLM translation);
    - `test_insufficient_no_question_match`.
  - `src/ai/wsi_ai/` contains no second normaliser (no `text/vi.py`, and no tone table in `wsi_ai.retrieval`).
- **RET-03 (I,S,R):**
  - Synthetic tests pass: `test_parity_with_numpy_store`, `test_reason_code[*]` (all 11), `test_backed_facts_invariant`, `test_determinism_same_content_sha` and `test_one_embed_call_per_request`.
  - **R:** `experiments/benchmarks/retrieval_real_smoke.json` records, on the real `idx_…` with the pinned bge-m3:
    - a 100% provenance pass on delivered items;
    - reason-coded drops;
    - backed facts OK;
    - plan-hash equality over 3 runs;
    - the content-hash equality result;
    - `decision_eligible`/`mechanics_only` tags, and IDs, counts and hashes only (no chunk text).
  - Both exact SC-1 commands (D-35) succeeded through `python -m wsi_ai.knowledge.cli index search` on the real index, and are recorded in `12-03-SUMMARY.md`.
  - `pytest -m ollama tests/test_retrieval_live_ollama.py` is green (R-33).
- **RET-04 (I,S):**
  - `test_retrieval_cli.py` (including `test_index_search_delegation`, `test_question_implies_follow_up` and `test_real_index_search_refused_before_gold_freeze`) passes, as do `test_every_reason_code_exercised`, `test_every_index_failure_reason_exercised`, `test_retrieval_modules_import_no_torch` and `test_qdrant_only_after_store_construction`.
  - The backend `test_api_process_does_not_import_torch` asserts that qdrant_client is absent.
- **RET-05 (I):**
  - The Q-J answer is recorded in `12-03-SUMMARY.md` before any authoring.
  - `knowledge/eval/gold_v1/` holds 96 Q&A items and 8 report items, with spans, per-item `drafted_by`, a group split and `manifest.json` `frozen_at`.
  - `gold validate --require-spans` exits 0.
  - `test_eval_gold_set.py` is green.
  - PROTOCOL.md carries the **generated, truthful** authorship label for the recorded modes (R-38), which always includes "not clinician-validated", plus the independence, counterpart-leak and unblinded-report-input limitations.

**Cross-phase reconciliation (R-42, R-46, R-48, R-50; each line proves one XR acceptance check):**
- **XR-04 (R-46):** green: `test_signature_pinned` and `test_wrapper_opens_phase11_built_index_and_refuses_without_switch`. D-06 states exactly what Phase 14 passes; Phase 14's `RetrieverAdapter` test (normal operation plus refusal without the switch) is Phase 14's exit item (D-46).
- **XR-06 (R-46, consumer):** Phase 12 never opens a staged index. `test_wrapper_delegates_all_artifact_checks` shows every publication-state check comes from Phase 11's public opener, and the matrix rows `tmp_dir_name` and `status_verifying` are refused through the wrapper.
- **XR-10 (R-46):** green: `test_phase11_failure_matrix_through_wrapper[*]` (same class object, reason and code as Phase 11's run), `test_errors_reexport_phase11_classes`, `test_wrapper_delegates_all_artifact_checks` and `test_package_import_is_lazy`; the backend `test_api_process_does_not_import_torch` still asserts that `qdrant_client` is absent. Phase 11's `test_exception_classes_defined_once` is green with `wsi_ai.retrieval` present.
- **XR-08 (R-42):** green: `test_relative_env_rejected_path_config_error`, `test_retrieval_settings_match_knowledge_settings`, `test_defaults` and the `RetrievalSettings` cells of `src/backend/tests/test_paths_parity.py` (unset/absolute/relative × two CWDs, single `gpu.lock`). `grep -rn "data_dir()" src/ai/wsi_ai/retrieval` finds nothing.
- **XR-14 (R-48):** green: `test_alias_collision_same_outcome_compile_open_link[per_language|cross_language|stripped_key]`, `test_phase11_build_rejects_alias_collisions` and `test_no_ambiguous_ok_anywhere`.
- **XR-16 (R-50):** green: `test_evidence_io_roundtrip_order_and_checksum_parity`, `test_evidence_json_bytes_rejects_bad_packs`, `test_evidence_io_is_stdlib_only` and `test_evidence_io_canonical_bytes_pinned`. The Phase 13 allowlist entry and the Phase 14 persistence round trip are exit items of those phases (D-34, D-46).

**Suites** (the count at phase start is recorded in `12-01-SUMMARY.md` for every suite, because Phases 4–11 add tests to all of them):
- wsi_ai: count at phase start + N new tests.
- backend: count at phase start plus only the `RetrievalSettings` parity cells (one other test is modified, not added).
- experiments: count at phase start + the new smoke-script tests.
- vitest and Playwright: count at phase start, unchanged by this phase, and green.

**Docs:**
- `docs/ARCHITECTURE.md`: rows for `retrieval/*`, `evidence_io` and `evaluation/gold`; a "GraphRAG retrieval" data flow; on-disk entries for `knowledge/queries`, `knowledge/eval` and `evidence.json`.
- `docs/DEV_GUIDE.md`: the retrieval env keys, the retrieval and gold CLIs, and the opt-in live tests.
- `docs/TODO.md`: phase status.
- `AGENTS.md`: the repo map, test counts, and the rule "retrieval runs only in workers/CLI".
- The `src/ai/wsi_ai/__init__.py` docstring.

**ADRs** (the next free numbers in `docs/DECISIONS.md` at execution time; Phase 14 has claimed ADR-25, so check before numbering):
1. Deterministic GraphRAG retrieval: `qf-1.0.0`, KG expansion, weighted RRF with k = 60, facet-first budget, backed facts, `EvidencePack 1.0` as the only retrieval → generation contract, no reranker, no LLM translation.
2. Qdrant `:memory:` hydrated per call from immutable index files behind `VectorStore`. Amend Phase 11's ADR instead if it already covers this.
3. Gold set v1: span-based nuggets; a group split with seed 1337 using sample/sample/choice; authored and frozen before tuning and before any real-index output was viewed; the Q-J authorship decision and its generated truthful label (R-38); decision_eligible (dev) vs mechanics_only runs.
4. Conditional: the τ sanity adjustment, if D-44's exception was used (decision_eligible runs only).

</exit_checklist>

<deferred>
## Deferred Ideas
- **Phase 13:** the prompt-time evidence screen; pack merging and renumbering; citation validation; the one `FixtureRetriever`; folding `retrieval_signature` into `ins_`/`ans_`; `url: str | None`; confidence via `model_confidence` (R-30); pack I/O via `wsi_ai.evidence_io`; importing Phase 11's `wsi_ai/text/normalize.py` into `safety/normalize.py` (R-31). See D-46.
- **Phase 14:**
  - the job kinds `insight_report`/`insight_followup` and the worker adapter around `open_rag_index(settings, index_id, embedder=…)` (settings built per D-06) and `GraphRAGRetriever`, with the Phase 11 failure matrix run through its error mapping;
  - writing `evidence.json` with `wsi_ai.evidence_io.write_evidence_json` only, reading it with `read_evidence_json(…, expected_sha256=…)`, and the D-34 round-trip parity test;
  - lease holding and the embed → generate order;
  - the evidence-chunk route, the `index.*` status states and the Settings keys;
  - passing `WSI_ALLOW_SYNTHETIC_CORPUS` to the worker only together with `allow_fake_llm` (R-32);
  - the FORBIDDEN_MODULES guard;
  - a `kb_index_build` job, which remains deferred.
- **Phase 17:**
  - pooling and qrels labelling;
  - R1/R2/R3 metrics and the BM25 baseline B0;
  - dev tuning of τ, `w_kg`, `k_vec` and `max_items`;
  - the embedder A/B against `qwen3-embedding:0.6b`;
  - VI alias extension if VI Recall@5 < 0.9 × EN, dev-derived and followed by a Phase 11 KG-only rebuild;
  - the one-time test run, P8 retrieval latency and the KG semantic audit;
  - the safety suite `knowledge/eval/safety_v1`;
  - printing the gold `authorship_label` from the manifest (R-38) and treating report-group retrieval as unblinded (D-42, D-46).
- **v2:**
  - a reranker (bge-reranker-v2-m3, V2-05);
  - `QdrantServerStore` for more than 20k points;
  - an eval-gated LLM VI→EN translation fallback;
  - no-diacritics variants in gold v2;
  - a clinician-validated gold set;
  - an LLM-assisted KG edge-suggestion tool with human approval.

</deferred>

---

*Phase: 12-graphrag-retrieval*
*Context gathered: 2026-09-28 (revised 2026-09-29 after the adversarial review and SUMMARY R-25..R-40)*
