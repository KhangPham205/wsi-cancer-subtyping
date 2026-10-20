# Phase 11: Knowledge base, corpus & KG - Context

**Gathered:** 2026-09-29 (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** KB-01, KB-02, KB-03, KB-04, KB-05, KB-06, KG-01, KG-02 · **Honesty target:** KB-01, KB-04 and KG-01 are IMPLEMENTED + SYNTHETIC-TESTED. KB-02, KB-03 and KB-05 are I + S + REAL-VERIFIED: real pinned files, real normalisation, a real build with the digest-pinned bge-m3. KB-06 and KG-02 are REAL-VERIFIED: the real index is built and activated, and the curated KG resolves 100% of its quotes; it is student-reviewed but not clinician-validated. This phase makes **no retrieval-quality claim** (Phase 17 does), and synthetic fixtures are never reported as corpus statistics (R-23). · **Depends on:** Phase 4, hard: 04-01 (`/data/*` git-ignored) before any fetch, and 04-03 (the full SPK-02 `bge-m3:567m` digest in ADR-30) before the real build. **Hard: Phase 5 05-04 before 11-01** (R-42: 11-01 extends 05-04's `wsi_ai/runtime/paths.py` and reuses its `runtime/filelock.py`, `GpuLease` and `unload_ollama_models`; Phase 11 creates no `runtime/*` module). Soft: Phase 6 (canonical `task_id = tcga_nsclc_luad_lusc`; `wsi_ai/privacy.py`). Consumers: Phases 12, 13, 14, 15, 17 and 18.
**Reconciliation 2026-09-29:** applies SUMMARY R-41..R-51 from the cross-phase review (`.planning/reviews/2026-09-29-cross-phase/`, `11-REVIEWS.md`); these win over any older wording below. Phase 11 is the owner for XR-06/XR-10 (R-46: public verifier/opener with strict publication-state checks, a private staged validator run by the builder before publish, the index exception classes; D-37, D-39, D-06), XR-13 (R-51: offline, read-only-raw reproduction inputs; D-17, D-37), XR-14 (R-48: no `ambiguous_ok`; D-08) and the opener side of XR-04 (D-02, D-39). It consumes R-42 (XR-08: extend Phase 5's paths module, absolute-only env values; D-05).

<domain>
## Phase Boundary

**What this phase delivers** (ROADMAP Phase 11; SUMMARY R-03, R-04, R-12, R-13, R-14, R-17, R-25, R-31, R-32, R-37):
1. **Shared text normalisation (R-31, owner).** A torch-free, stdlib-only `wsi_ai/text/normalize.py` provides NFC, invisible/bidi/control stripping, the Vietnamese tone table, casefold, the diacritic-stripped key and `alias_key()`. The KG compile, Phase 12 linking and the Phase 13 router, sanitiser and rules all use this one implementation.
2. **Curated registry in git (`knowledge/`, KB-01).** It contains:
   - `sources.yaml` (`sources/1.0`): the 20 v1 allowlist entries, the excluded entries and 2 first-party entries;
   - `sources.lock.yaml`: machine-written pins;
   - `reviews/`: one review record per active source, plus the supervisor approval records;
   - `glossary/nsclc_terms.en-vi.yaml` (`gloss_v1`), the `firstparty/` explainer, `kg/`, `CHANGELOG.md` and `README.md`.

   A torch-free pydantic validator and tree guards run in the pytest suite (the repo has no hosted CI).
3. **Acquisition (KB-02).** `python -m wsi_ai.knowledge.sources {validate,list,fetch,pin,check,diff,verify}` supports http, PMC E-utilities `efetch` (JATS), the NCI glossary API with backoff, manual pins (`--acquired-by`) and repo pins for first-party files. It keeps immutable raw copies in `data/knowledge/raw/<source_id>/<source_version>/` and never runs at app start or at request time.
4. **Normalisers (KB-03)** for cancer.gov, CDC, NHS and NCBI Bookshelf HTML, JATS, glossary JSON, PDF, DOCX and Markdown. They apply the curator section rules with `unknown_heading_policy: fail`, remove figures, references and navigation, apply the three-layer dosage drop and the instruction-like quarantine, and write `exclusions.json`.
5. **Sectioned chunker and `chunk-payload/1.0` (KB-04).** Target 320, max 420, min 120 estimated tokens; content-addressed `chk_` IDs.
6. **KG `kg-schema/1.0` validation and compile (KG-01), and curated KG v1 (KG-02).** Every edge carries a verbatim quote, resolved to chunk IDs at build time. The compile fails on per-language, cross-language and stripped-key alias collisions.
7. **Embedders and the immutable index store (KB-05).** `OllamaEmbedder` (bge-m3, digest pin, `truncate:false`) and `FakeHashEmbedder`. The index has a two-level identity (`vec_`/`idx_`), is built under a lock, published atomically and verified by post-build audits. It supports `activate`/`prune` through `active.json`, and the **verified opener contract `open_verified_index`** that Phase 12 hydrates Qdrant from. Phase 11 owns every artifact, identity, hash, schema, fixture and embedder-digest check and the index exception classes (R-46): the public verifier/opener keeps strict publication-state checks, and a private staged validator (`verify_staged_index`) runs inside the builder before the atomic publish.
8. **Real corpus index built and activated, with a corpus statistics report (KB-06).**

**Not in this phase:**
- **Phase 12:** Qdrant `:memory:` hydration and `VectorStore`, query formulation and `knowledge/queries/templates.yaml`, question-time alias linking, the GraphRAG retriever, provenance checks at retrieval time, the EvidencePack, the `index search` implementation (Phase 11 ships only a forwarding stub), and the gold set in `knowledge/eval/`.
- **Phase 13:** the glossary *loader* for prompts (`GLOSSARY_BLOCK`), the prompt-time evidence screen, the safety texts including the urgent template (R-21: `wsi_ai/generation/texts/`, **not** CORPUS's `knowledge/safety/`), and attribution rendering.
- **Phase 14:** the `kb_index_build` job (deferred per R-01), the evidence route, the `index.*` status states, backend Settings, and the reference provider plugged into `index prune`.
- **Phase 17:** the challenger embedder A/B (adds an `EmbedderSpec`), the poisoned index, the KG semantic audit and the release audits (which reuse Phase 11 `index verify`).
- **v2:** a per-chunk embedding cache, `OnnxEmbedder`, a Qdrant server, and an LLM edge-suggestion tool.

</domain>

<decisions>
## Implementation Decisions

### A. Seams, layout, dependencies, configuration

- **D-01:** Layout. All modules are torch-free, and none imports qdrant_client, networkx, transformers or sentence_transformers.
  - `src/ai/wsi_ai/text/{__init__,normalize}.py` (stdlib only).
  - `src/ai/wsi_ai/knowledge/`:
    - `__init__.py`: docstring and version constants only, no imports.
    - Foundation: `errors`, `settings`, `canonical`, `ids`, `registry`, `guards`, `glossary`.
    - CLIs: `sources` (CLI), `cli` (umbrella CLI).
    - Acquisition: `fetch`.
    - Normalisation: `normalizers/{__init__,model,sections,html,jats,glossary_json,pdf,docx,markdown,run}.py`, plus `dosage` and `quarantine`.
    - Chunks and KG: `payload`, `chunking`, `quotes`, `kg`.
    - Index: `embedders`, `identity`, `index_files`, `index_store`, `index_build`, `audits`, `report`, `index_refs`, plus the **private** `_index_checks` (the shared check functions and `verify_staged_index`, D-39; imported only by `index_store` and `index_build`).
    - Testing: `testing/{__init__,synthetic,index_corruptions}.py` and `testing/corpus/**` (package data).
  - **API-safe modules** (stdlib, pydantic and PyYAML only; Phase 14 may import them into FastAPI): `text.normalize`, `knowledge.{errors,settings,canonical,ids,registry,glossary,index_files,payload}`.
  - httpx is imported only in `fetch` and `embedders`. numpy is imported only in `embedders`, `index_store`, `index_build` and `audits`, and lazily in `index_files.load_vectors`. bs4, lxml and pypdf are imported lazily inside the normaliser functions.
- **D-02:** Interface ledger (what consumers import; the names are final and replace the UNVERIFIED guesses in 12 D-05 and 14 D-01):

  | Consumer | Canonical symbol / artifact |
  |---|---|
  | 12, 13 | `wsi_ai.text.normalize.{nfc, strip_invisible, unify_hyphens, collapse_ws, clean_text, canonical_vi_tones, strip_vi_diacritics, fold, alias_key, stripped_alias_key, alias_keys, syllable_count, TEXTNORM_VERSION}` |
  | 12, 14 | `wsi_ai.knowledge.index_files.{INDEX_ID_PATTERN, IndexManifest, read_active_index, read_index_manifest, read_chunk, iter_chunk_rows, read_sources_snapshot, list_indexes, load_vectors}` |
  | 12, 14, 17, 18 | `wsi_ai.knowledge.index_store.{open_verified_index, OpenedRagIndex, verify_index, VerifyReport, activate_index, prune_indexes}`. `index_store` also re-exports `read_active_index`, `INDEX_ID_PATTERN`. These are the **public** readers with strict publication-state checks (D-39). `verify_staged_index` is private (`wsi_ai.knowledge._index_checks`), is used only by `index_build`, and is deliberately absent from this ledger (R-46) |
  | 12, 14, 17 | `wsi_ai.knowledge.errors.{IndexUnavailableError, IndexIncompatibleError, EmbedderUnavailableError}`, each with `.reason` and class-level `error_code` (D-06). Phase 11 is their **only** definer, with the D-06 reason codes; consumers re-export the same class objects and never define parallel classes (R-46) |
  | 12, 14, 17 | `wsi_ai.knowledge.ids.{CHUNK_ID_PATTERN, DOC_ID_PATTERN, VECTORS_ID_PATTERN, KG_VERSION_PATTERN, compute_chunk_id, compute_doc_id}` |
  | 12 | `wsi_ai.knowledge.payload.{ChunkPayload, PAYLOAD_SCHEMA, TOPICS, EVIDENCE_TYPES}`; `wsi_ai.knowledge.canonical.{canonical_json_bytes, sha256_hex}` |
  | 12, 17 | `wsi_ai.knowledge.kg.{KnowledgeGraphFile, CompiledKG, NODE_TYPES, RELATIONS, validate_kg, compile_kg, validate_compiled_kg}` |
  | 12, 17 | `wsi_ai.knowledge.embedders.{EmbedderSpec, EMBEDDER_SPECS, Embedder, OllamaEmbedder, FakeHashEmbedder, make_embedder}` |
  | 12, 13, 14, 15, 17 | `wsi_ai.knowledge.registry.{load_registry, Registry, SourceEntry, SnapshotEntry, is_fixture_source, synthetic_corpus_allowed, FIXTURE_SOURCE_PREFIXES}` |
  | 12, 17 | `wsi_ai.knowledge.normalizers.model.{NormalizedDoc, load_normalized_doc}`; `wsi_ai.knowledge.quotes.{resolve_quote, QuoteSpan, QuoteUnresolvedError, QuoteAmbiguousError}` |
  | 12, 14, 17 | `wsi_ai.knowledge.testing.{build_synthetic_index, SyntheticIndex, SYNTHETIC_CORPUS_DIR, INDEX_CORRUPTION_CASES, apply_index_corruption}` (the one corrupt-index/fixture/digest matrix, D-39; Phase 12 runs it through its wrapper and Phase 14 through its error mapping) |
  | 12, 14, 17, 18 (owner Phase 5) | `wsi_ai.runtime.paths.{knowledge_dir, knowledge_data_dir, rag_indexes_dir}`, which 11-01 **adds to** 05-04's module (05 D-01), with Phase 5's absolute-only env policy and `PathConfigError` (R-42, D-05) |
  | 13, 15 | `idx_*/sources.json` (`sources-snapshot/1.0`, D-36); `knowledge/glossary/nsclc_terms.en-vi.yaml` plus `wsi_ai.knowledge.glossary.{GlossaryFile, load_glossary_file}` |
  | 14 | The `index prune` CLI; `wsi_ai.knowledge.index_refs.external_reference_ids(settings) -> set[str]` (returns an empty set until Phase 14 fills it) |
  | 17 | `wsi_ai.knowledge.index_build.{BuildRequest, build_index, BuildResult}`, which takes a registry override, `raw_dirs`, `normalized_dir` and `indexes_dir`, and never activates; `wsi_ai.knowledge.fetch.pin_file`; `index verify --audits --reembed`; activation refusal `index_contains_fixture`; `EMBEDDER_SPECS` open for a challenger key |
  | 12 (wrapper), 14 | `wsi_ai.retrieval.index.open_rag_index(settings: RetrievalSettings, index_id: str \| None = None, *, embedder: Embedder \| None = None) -> RagIndex` stays Phase 12's public name and is Phase 14's **only** entry point. It delegates to `wsi_ai.knowledge.index_store.open_verified_index` with `indexes_dir`, `knowledge_dir`, `pinned_index_id`, `embedder` and `environ` taken from `settings` (D-39), and adds only the query-template check and Qdrant hydration (R-46). Phase 14 never calls Phase 11's opener directly and passes no directory keyword to the wrapper |
  | 18 | Offline R05 (R-51): `python -m wsi_ai.knowledge.sources validate --knowledge-dir <clone>/knowledge` + `sources verify --knowledge-dir <clone>/knowledge --raw-dir <abs real raw>`, which re-hashes the raw files **read-only** against `knowledge/sources.lock.yaml`, not `sources.yaml`. `check` is the online variant and is excluded. R06: `index build --device cpu --raw-dir <abs real raw> --normalized-dir <abs tmp> --indexes-dir <abs tmp>` reproduces the same `idx_` (an input identity) without writing outside the temp dirs (D-37); after publish the index is checked **only** with the public `index verify --audits --reembed` and `open_verified_index` (D-39), never the staged validator |

- **D-03:** Precedence and deviations. SUMMARY R-xx wins over the research files. Each item below is recorded in an ADR (D-44):
  1. **Chunk sizes:** 380/500 → **320/420, min 120** (R-13).
  2. **Raw layout:** RETRIEVAL §10.2 `raw/<id>/<sha>.<ext>` → CORPUS §5.1 `raw/<id>/<source_version>/<file>` + `fetch.json`, plus a new `data/knowledge/staging/`.
  3. **Pins:** CORPUS §5.2 has a `fetch:` block inside `sources.yaml`. Pins now live in the machine-written `knowledge/sources.lock.yaml` with the same fields; the loader merges them, and a hand-written `fetch:` key is rejected. This avoids a YAML round-trip dependency and keeps comments and the reviewed diff intact.
  4. **Chunk merging:** RETRIEVAL §6.3 rule 2 (merge any short section with its next sibling) → merge only same-parent, same-topic short siblings, with `section_path` = the parent path (D-26). Short root-level sections stay single chunks flagged `undersized`.
  5. **`kg_entities`** (optional in RETRIEVAL §6.4) is dropped, so chunks stay independent of the KG. The KG→chunk map lives in `kg.json`.
  6. **Chunk-ID hash input:** `\x1f`/`\x1e` separators replace `"/".join(section_path)`, which would collide on headings such as "CK5/6".
  7. **Identity:** RETRIEVAL §10.1 is refined (D-35). The index level adds `payload_fingerprint`, `kg_compiler_version` and `embedder_query_template`, so metadata-only and query-template changes reuse the vectors.
  8. **Fixture prefix:** `EVALFIXTURE_` (CORPUS §5.2/§6.1/§6.4) → `evalfixture_` (R-32).
  9. `knowledge/safety/` is **not** created (R-21).
  10. `kb/`, `data/kb`, `wsi_ai/rag`, `kbi_` and `vectors.h5` (CODEBASE-INTEGRATION §4) are superseded by R-03 and R-13.
  11. **`open_verified_index`** is RETRIEVAL §2 step 1 (verify); step 2 (hydrate) is Phase 12.
  12. **CLIs:** both `python -m wsi_ai.knowledge.sources …` (the KB-02 literal) and `python -m wsi_ai.knowledge.cli sources …` exist, with one implementation.
  13. **Legacy `.doc`:** it is converted by the user to `.docx` or `.pdf`; there is no binary `.doc` parser.
  14. **Topics:** RETRIEVAL §6.4 + `symptoms`, `terminology`, `ai_output`.
  15. **NHS 999/111** are not masked at index time. The text stays verbatim with `display_allowed:false` (R-12); Phase 13's prompt screen handles masking.
  16. **Paths (R-42, reconciled 2026-09-29):** the first draft's create-or-extend `paths.py` and repo-relative env values → extend-only (05-04 creates the module) and absolute-only env values (D-05).
  17. **Alias ambiguity (R-48):** the first draft's `ambiguous_ok` exception is removed; every collision fails the build (D-08).
  18. **Pre-publication verification (R-46):** the builder no longer runs the public opener on its `.tmp-*` dir; it runs the private `verify_staged_index` (D-37, D-39).
- **D-04:** Dependencies (`src/ai/pyproject.toml`; core deps are at `:11-19` and extras at `:21-31`):
  - Core: add `"pydantic>=2.6"` and `"httpx>=0.27"` unless Phase 6 or 13 already added them.
  - New extra `rag-build = ["beautifulsoup4>=4.15,<5", "lxml>=6.1,<7", "pypdf>=6.19,<7"]`, verified missing from `src/backend/.venv` on 2026-09-29. There is **no** `rag` extra here; Phase 12 owns it (qdrant-client, networkx).
  - `[tool.setuptools.package-data] "wsi_ai.knowledge" = ["testing/corpus/**/*"]`.
  - Pytest: if absent, register the R-33 marker with **13 D-04's exact text**, `markers = ["ollama: needs a live local Ollama with the pinned model; run with -m ollama"]`, and change `addopts` to `"-ra -q -m 'not ollama'"` (currently `-ra -q` at `:39`). Whichever phase lands first writes it, and the other keeps the single entry.
- **D-05:** Settings and paths (R-25, R-42; reconciled 2026-09-29).
  - `settings.KnowledgeSettings` is a frozen dataclass created by `from_env(environ=os.environ)`.
  - Dirs come from `WSI_*` or the repo-root defaults and **never from the CWD**. There is **one** policy for every `WSI_*` directory value (R-42, 05 D-01), identical to 12 D-06:
    - the value passes through `expanduser()` and must then be absolute; it is used as given;
    - a relative value raises Phase 5's `PathConfigError` (CLI reason `path_relative`). It is **never** resolved against the repo root or the CWD, so the backend-style `../../knowledge` (relative to `src/backend`) is refused like any other relative value;
    - an unset value falls back to the repo-root default in the table.
  - An unknown `WSI_KB_*` key raises `ConfigError`. No new `WSI_RAG_*`, `WSI_LLM_*` or `WSI_OLLAMA_*` key is introduced, because 12 D-06 and 13 D-05 reject unknown keys with those prefixes.
  - **`wsi_ai/runtime/paths.py` is extended, never created (R-42).** 05-04 creates it (05 D-01: `PathConfigError`, `repo_root()`, `data_root()`, `raw_data_dir()`, `jobs_dir()`, `gpu_lock_path()`, …), and 11-01 depends on 05-04. 11-01 appends three helpers that go through Phase 5's own env-resolution code, so the absolute-only rule has one implementation:
    - `knowledge_dir(environ=None)`: `$WSI_KNOWLEDGE_DIR` or `repo_root()/knowledge`;
    - `knowledge_data_dir(environ=None)`: `$WSI_KNOWLEDGE_DATA_DIR` or `data_root()/knowledge`;
    - `rag_indexes_dir(environ=None)`: `$WSI_INDEXES_DIR` or `data_root()/indexes/rag`.

    `environ=None` means `os.environ`; tests pass a mapping. If Phase 5's private resolver takes no mapping, 11-01 adds an optional `environ` keyword to it without changing any Phase 5 public signature or behaviour, with a test in Phase 5's `test_runtime_paths.py`. `KnowledgeSettings.from_env(environ)` calls these helpers with the same mapping. 11-01 also adds the three helpers to the `python -m wsi_ai.runtime.paths --json` probe output (05 D-01), and changes no function Phase 5 lists. Everywhere in this file, "data dir" means Phase 5's `data_root()`; Phase 11 neither defines nor calls a `data_dir()` (backend `WSI_DATA_DIR` is the raw-slide dir, `raw_data_dir()`, and is unrelated to the knowledge store).

  | Field | Env | Default |
  |---|---|---|
  | knowledge_dir | `WSI_KNOWLEDGE_DIR` | `paths.knowledge_dir()` = `repo_root()/knowledge` |
  | knowledge_data_dir | `WSI_KNOWLEDGE_DATA_DIR` | `paths.knowledge_data_dir()` = `data_root()/knowledge` (`raw/`, `staging/`, `normalized/`) |
  | indexes_dir | `WSI_INDEXES_DIR` | `paths.rag_indexes_dir()` = `data_root()/indexes/rag` |
  | pinned_index_id | `WSI_RAG_INDEX_ID` | unset; `^idx_[0-9a-f]{16}$` |
  | ollama_host | `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434`; loopback only |
  | embed_timeout_s / http_timeout_s | `WSI_KB_EMBED_TIMEOUT_S` / `WSI_KB_HTTP_TIMEOUT_S` | `120` / `30` |
  | ncbi_tool / ncbi_email / ncbi_api_key | `WSI_NCBI_TOOL` / `WSI_NCBI_EMAIL` / `WSI_NCBI_API_KEY` | unset; set by the user, never hard-coded, logged or persisted (CORPUS §10 KB-1) |
  | (synthetic switch) | `WSI_ALLOW_SYNTHETIC_CORPUS` | unset; only the value `"1"` enables it (D-13) |

  Every CLI prints the absolute resolved dirs in its summary JSON. Explicit CLI directory **arguments** (`--knowledge-dir`, `--raw-dir`, `--normalized-dir`, `--indexes-dir`) are not env values: following 05 D-01, they may be relative and then resolve against `repo_root()`, **never** the CWD, and the absolute result is printed. Only `sources pin --file` (a user input file) resolves against the CWD (D-17).
- **D-06:** Errors and exit codes (`errors.py`). Every class carries a class-level `error_code`, which Phase 14's `classify_error` path reads.
  - The base class is `KnowledgeError(RuntimeError)` with `error_code = "knowledge_error"`. Subclasses:

    | Class | error_code | Reasons |
    |---|---|---|
    | `ConfigError` | `config_invalid` | — |
    | `RegistryError(issues)` | `registry_invalid` | — |
    | `FetchError(reason)` | `fetch_failed` | `http_status`, `timeout`, `content_type`, `too_large`, `not_jats`, `licence_missing`, `data_not_gitignored` |
    | `RawIntegrityError(reason)` | `raw_integrity` | `raw_missing`, `raw_sha_mismatch`, `raw_version_conflict` |
    | `NormalizationError(reason)` | `normalization_failed` | `unknown_heading`, `rule_unmatched`, `licence_mismatch`, `parse_error`, `empty_document`, `unsupported_format` |
    | `ChunkingError` | `chunking_failed` | — |
    | `KgValidationError(issues)` | `kg_invalid` | — |
    | `IndexBuildError(reason)` | `index_build_failed` | `staged_verify_failed:<reason>` (D-37 step 9), `audit_failed:<name>`, `index_exists_invalid`, `lock_busy` |
    | `ActivationError(reason)` | `index_activation_refused` | `index_contains_fixture`, `verify_failed` |
    | `IndexUnavailableError(reason)` | `index_unavailable` | `index_missing`, `index_corrupt`, `registry_missing` |
    | `IndexIncompatibleError(reason)` | `index_incompatible` | `schema_unsupported`, `embedder_mismatch`, `embedder_missing`, `alias_collision`, `synthetic_refused`, and `templates_incompatible` (reserved: raised only by Phase 12's wrapper for its query-template check, never by Phase 11) |
    | `EmbedderUnavailableError` | `llm_unavailable` | Ollama unreachable or timed out; the same server as the LLM |

    **One definition (R-46).** `wsi_ai.knowledge.errors` is the only module that defines `IndexUnavailableError`, `IndexIncompatibleError` and `EmbedderUnavailableError` and their reason codes. Phase 12's `wsi_ai.retrieval.errors` re-exports the same class objects (`is` identity), and Phase 14 maps them by `error_code` and `.reason`. An AST test (`test_exception_classes_defined_once`) fails if any other module under `src/ai/wsi_ai` or `src/backend/app` defines a class with one of these names. Every raised instance also carries `.detail` (a short machine string such as `not_a_published_index` or `status_not_completed`), which is diagnostic only and never changes the class or reason.
  - Phase 5's `PathConfigError` (R-42) is not a `KnowledgeError`; it propagates from the settings, and both CLIs map it to `{code: "config_invalid", reason: "path_relative"}`, exit 2.
  - **CLI exit codes** (both CLIs):
    - `0`: ok or no-op;
    - `2`: usage, validation or refusal (`registry_invalid`, `synthetic_refused`, `index_contains_fixture`, `index_exists_invalid`, `data_not_gitignored`, `path_relative`, `retrieval_unavailable`);
    - `3`: integrity, build or verify failure (`raw_*`, `unknown_heading`, `rule_unmatched`, `kg_invalid`, `alias_collision`, `unresolved_evidence`, `ambiguous_evidence`, `staged_verify_failed:*`, `audit_failed:*`, `index_corrupt`);
    - `4`: runtime unavailable or busy (`fetch_failed`, `llm_unavailable`, `embedder_*`, `gpu_busy`, `lock_busy`, `rag_build_extra_missing`);
    - `5`: internal error.

    stdout carries one JSON object `{ok, command, error{code, reason, message}|null, paths{…absolute}, …}`; logs go to stderr. These codes align with 12 D-35.

### B. Text normalisation (R-31, owner)

- **D-07:** `wsi_ai/text/normalize.py`. `TEXTNORM_VERSION = "textnorm-1.0.0"`, pinned to the source sha (D-43). The functions:
  - `nfc(s)`.
  - `strip_invisible(s)`: removes U+200B–200F, 202A–202E, 2060–2064, 2066–2069, FEFF and 00AD, plus C0 and C1 controls; `\n`, `\t` and `\r` become a space.
  - `unify_hyphens(s)`: ‐ ‑ ‒ – − → `-`. The em dash is kept.
  - `collapse_ws(s)`: any Unicode whitespace run becomes one space, then the result is stripped.
  - `clean_text = collapse_ws∘unify_hyphens∘strip_invisible∘nfc`. It preserves case and is used for normaliser hygiene, headings, quote search and gold spans.
  - `canonical_vi_tones(s)`: one 45-entry table (15 lower-case, 15 upper-case, 15 capitalised) moving the tone of a **word-final** `oa`/`oe`/`uy` onto the first vowel: `oá→óa oà→òa oả→ỏa oã→õa oạ→ọa`, the same for `oe`, and `uý→úy uỳ→ùy uỷ→ủy uỹ→ũy uỵ→ụy`. The pair must not be followed by a letter (`hoàng` and `ngoài` are unchanged), and `uy` after `q` is unchanged (`quý`). This is the same direction as 12 D-10 and 13 D-32.
  - `strip_vi_diacritics(s)`: NFD, drop category Mn, `đ→d`, `Đ→D`, NFC.
  - `fold(s) = canonical_vi_tones(casefold(clean_text(s)))`.
  - `alias_key(s)`:
    1. `fold(s)`;
    2. split on spaces and strip leading/trailing non-word characters from each token;
    3. inside a token matching `^[0-9a-z]+([-_/.][0-9a-z]+)+$`, drop a separator when the group on either side is ≤ 2 characters and contains a digit;
    4. join a letters-only token with a following token of ≤ 2 characters that contains a digit;
    5. join the tokens with one space.
  - `stripped_alias_key(s)`: `strip_vi_diacritics(alias_key(s))` when `syllable_count(s) ≥ 2`, else None. `alias_keys(s, lang) -> AliasKeys(exact, stripped)`, where stripped is set only when `lang == "vi"`.
  - **Contract pairs** (tested; a scratch prototype of these rules reproduced every pair):
    - `TTF-1 = TTF1 = TTF 1 = (TTF-1) = TTF‑1 → ttf1`;
    - `PD-L1 = PDL1 → pdl1`;
    - `CK5/6 = CK 5/6 → ck56`;
    - `p40 ≠ p400`;
    - `Napsin A → napsin a`;
    - `EGFR/ALK/ROS1 → egfr/alk/ros1` (never merged);
    - `Ki-67 → ki67`; `NKX2-1 → nkx21`; `MET exon 14 → met exon14`;
    - `thyroid transcription factor-1 = … factor 1 → … factor1`;
    - `hoá mô miễn dịch` (NFC, NFD and title case) `→ hóa mô miễn dịch`, stripped to `hoa mo mien dich`;
    - `thuỷ → thủy`; `khoẻ → khỏe`; `quý` unchanged.
- **D-08:** Alias collision policy (KG compile; R-31, R-48; reconciled 2026-09-29). Keys come from each node's `name` and `aliases` in both languages. The compile fails with `alias_collision` when two **different** nodes share:
  - (a) an exact key in the same language;
  - (b) an exact key across languages (EN key of A = VI key of B);
  - (c) a stripped VI key that equals any exact or stripped key of another node.

  **There is no exception (R-48).** No `ambiguous_ok` field exists: the node model (`extra="forbid"`) rejects it with `kg_invalid`, and no code path links several nodes for one key. A genuinely shared term is settled during curation by removing or qualifying the alias on one node, never at runtime. Phase 12 linking therefore assumes collision-free keys (12 D-12). Duplicate keys within one node produce the warning `redundant_alias`. `kg.json` stores per-node `alias_keys{en, vi, vi_stripped}` and `textnorm_version`, so Phase 12's parity test compares against the imported `alias_key` and can never be skipped.
  - **Two-node fixtures, one per category** (`src/ai/tests/fixtures/knowledge/alias_collisions/{per_language,cross_language,stripped_key}.kg.yaml`, each a minimal valid KG with exactly two colliding nodes): (a) `PD-L1` on node A and `PDL1` on node B (EN, both `pdl1`); (b) EN `napsin a` on A and VI `Napsin A` on B; (c) VI `hóa mô` on A and VI `hòa mô` on B (different exact keys, same stripped key `hoa mo`). Each fixture fails `compile_kg` and `kg validate` with `alias_collision`. Injected into a built index's `kg.json` (the `kg_alias_collision_*` rows of the D-39 matrix), each fails the public opener with `IndexIncompatibleError("alias_collision")`. Phase 12 reuses the same three files for its linking assertion (12 D-12), so compile, open and linking give one outcome.

### C. Registry and governance (KB-01)

- **D-09:** `knowledge/` tree (git):
  - `README.md` (layout, rules, commands), `sources.yaml`, `sources.lock.yaml` (starts as `pins: {}`);
  - `reviews/<source_id>.md` (22), `reviews/_TEMPLATE.md`, `reviews/approvals/supervisor_<YYYY-MM-DD>.md`;
  - `glossary/nsclc_terms.en-vi.yaml`, `firstparty/ai_output_explainer.{en,vi}.md`, `kg/nsclc_luad_lusc.kg.yaml` (11-03);
  - `CHANGELOG.md` (one `## <corpus_version>` heading per version).

  Phases 12 and 17 add `queries/` and `eval/` (R-03).
- **D-10:** `sources/1.0` models (`registry.py`; pydantic `extra="forbid", frozen=True`; CORPUS §5.2 with these additions: `first_party`, `flags`, `display_allowed`, `display_policy_reason`, `attribution.no_endorsement`, `html`, `heading_rules`, `api`, `review.second_approval`, and the file-level `non_commercial_use`).
  - **File level:** `schema_version: "sources/1.0"`; `corpus_id` (slug; equals `kg_id`); `corpus_version` (`^\d{4}\.\d{2}\.\d+$`, starting at `2026.10.0`); `labels: [LUAD, LUSC]`; `non_commercial_use: {confirmed_by, confirmed_at, record} | null` (Q-C).
  - **`SourceEntry`:**
    - identity and status: `source_id` (`^[a-z0-9_]{3,64}$`), `status ∈ {proposed, approved, pending_acquisition, active, revoked, excluded}`;
    - description: `title`, `publisher`, `url` (https; null only for first-party), `alt_urls`, `identifiers{pmcid, pmid, doi, nbk, decision_no}`;
    - `first_party: bool` and `flags{synthetic: bool}`;
    - `format ∈ {html, jats_xml, json_api, pdf, docx, markdown}` and `acquisition ∈ {http, efetch, api, manual, repo}`;
    - `language ∈ {en, vi}`, `audience ∈ {patient, health_professional, mixed}`, `jurisdiction` (`^[A-Z]{2}$|INTL`), `publication_year`, `source_version` (`^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$`, path-safe);
    - `evidence_type ∈ EVIDENCE_TYPES`, `evidence_level`, `guideline_context` (≤ 80), `classification_edition`;
    - `licence{id, url, verified_at, verified_quote ≤ 300, permissions{store, index, display_excerpt, display_translation, ground_llm, quote_in_repo, commercial}}`, where each permission is a bool or `"notice_required"`;
    - `display_allowed` (policy; defaults to `display_excerpt` being truthy) and `display_policy_reason`;
    - `attribution{citation ≤ 300, credit_line, translation_notice, adapted_attribution, no_endorsement, as_at_required}`. The citation placeholders are only `{url}`, `{retrieved_at:<strftime>}`, `{section}` and `{source_version}`, validated by a dummy render;
    - `default_applicable_labels ⊆ labels`;
    - section rules: `sections` (include: exactly one of `path` | `match_prefix` | `match`, `self_only`, `topic`, `applicable_labels`?), `excluded_sections` (the same matchers plus `reason`), `excluded_block_types` (default `[figure, image, caption, reference_list, navigation]`), `unknown_heading_policy: fail`;
    - format options: `html{profile ∈ {cancer_gov, cdc_gov, nhs_uk, ncbi_bookshelf, generic}, main_selector?, drop_selectors[]}`, `heading_rules[{level 1–4, pattern | exact[]}]` (pdf/docx), `api{base_url, dictionary: "Cancer.gov", audience, language, terms[{term, term_id?, topic, applicable_labels?}]}` (json_api);
    - `review{proposed_by, approved_by, approved_at, record, second_approval{approved_by, approved_at, basis, record}|null}`, `refetch{cadence_days, on_change: re-review}`;
    - `exclusion{reason ≤ 300, evidence_url, evidence_quote ≤ 300, checked_at}` and `notes ≤ 300`.
  - **Enums:**
    - `LICENCE_IDS`: `LicenseRef-NCI-free-of-copyright`, `LicenseRef-CDC-public-domain`, `CC-BY-4.0`, `CC-BY-NC-4.0`, `CC-BY-NC-ND-4.0`, `OGL-UK-3.0`, `LicenseRef-VN-IPL-Art15`, `LicenseRef-proprietary`, `MIT` (first-party only), `LicenseRef-synthetic-test-fixture` (fixtures only).
    - `EVIDENCE_TYPES`: `guideline_recommendation, evidence_summary, review, primary_study, reference_text, terminology, patient_education, project_statement`.
    - `EXCLUDE_REASONS`: `dosage, treatment_regimen, prognosis, third_party_copyright, off_label, off_topic, jurisdiction, boilerplate, figure`.
  - **`load_registry(knowledge_dir, *, allow_fixtures=False) -> Registry`.** `Registry` provides `.entries`, `.get(id)`, `.active()`, `.pin(id)` and `.snapshot_entry(id) -> SnapshotEntry` (D-36).
- **D-11:** Lock file `knowledge/sources.lock.yaml` (`sources-lock/1.0`; written only by `sources pin`, with keys sorted, atomically; one current pin per source):
  - `pins: {source_id: {source_version, method, url?, final_url?, acquired_from_url?, raw_file (basename), sha256, bytes, retrieved_at (UTC ISO-8601), http_last_modified?, etag?, content_type?, acquired_by?, pinned_by, pinned_at, original_sha256?}}`.
  - `original_sha256` records the user's `.doc` before conversion.
  - Older versions stay in `raw/` and in git history.
- **D-12:** Validation rules (`validate_registry` returns a list of `RegistryIssue(code, source_id, detail)`; any issue makes `validate` exit 2):
  - **V1** Unique ids matching the slug regex. The legacy spellings `EVALFIXTURE*`/`FIXTURE*` give `legacy_fixture_spelling`.
  - **V2** A fixture prefix requires `flags.synthetic: true` and vice versa (`fixture_flag_mismatch`). A fixture source without `allow_fixtures` gives `fixture_in_production`.
  - **V3** `excluded` requires `exclusion` (`exclusion_missing`). Any non-excluded status requires every content field (`field_missing`) and a licence id other than proprietary. A proprietary licence requires `excluded`.
  - **V4** The URL host of a non-excluded source is not on the denylist (`denylisted_host`): `nccn.org`, `esmo.org`, `annalsofoncology.org`, `iarc.who.int`, `tumourclassification.iarc.who.int`, `cancer.org` (host suffix, so `cancer.gov` is unaffected), `medlineplus.gov/ency/`, `cancerresearchuk.org`.
  - **V5** Permissions never exceed the licence-class maximum (`permission_exceeds_licence`; CORPUS §2). The key limits:
    - CDC and CC-BY-NC-ND: `display_translation: false`;
    - NC, ND and VN-Art15: `commercial: false`;
    - NCI: `display_translation: notice_required`, with `credit_line` and `translation_notice` required;
    - CDC: `no_endorsement` required;
    - OGL: `as_at_required: true` plus `adapted_attribution`;
    - CC BY*: `adapted_attribution` required when `display_translation` is truthy.
  - **V6** An active source with `commercial: false` requires the file-level `non_commercial_use` (`q_c_unconfirmed`).
  - **V7** `display_allowed: true` requires a truthy `display_excerpt`, and `display_allowed: false` requires `display_policy_reason`.
  - **V8** First-party consistency: `first_party` ⇔ `source_id` starts with `firstparty_` ⇔ publisher `This project` ⇔ licence `MIT` ⇔ `evidence_type: project_statement` ⇔ `acquisition: repo` (`first_party_inconsistent`). A null `url` is allowed only for first-party sources.
  - **V9** Section rules: exactly one matcher each; valid topics and reasons; labels ⊆ file labels; a non-empty include list; `html` for `html`, `heading_rules` for pdf/docx, `api.terms` for json_api.
  - **V10** `active` requires all of:
    - `review.approved_by`/`approved_at`;
    - an existing `record` whose front matter matches (D-15);
    - a pin in the lock whose `source_version` equals the entry's;
    - `licence.verified_at`;
    - `second_approval` when the acquisition is manual, or the licence is outside {NCI, CDC, CC-BY, CC-BY-NC, MIT first-party, synthetic fixture}, which covers VN-Art15, OGL and ND (CORPUS §6.1).
  - **V11** `approved_by` and `second_approval.approved_by` are not AI names; the casefolded denylist is `claude`, `claude-assisted`, `ai`, `assistant`, `executor`, `gpt`, `llm`.
  - **V12** Lock rules:
    - a pin refers to a non-excluded source; `sha256` is 64 hex; `retrieved_at` is UTC; manual pins have `acquired_by`;
    - an http pin's host equals the entry `url`/`alt_urls` host;
    - an efetch pin's host is `eutils.ncbi.nlm.nih.gov`, and its `id` equals the entry's PMCID digits;
    - an api pin's host is `webapis.cancer.gov`;
    - a manual `acquired_from_url` host is not `luatvietnam.vn`, `thuvienphapluat.vn` or `hieuluat.vn`.
  - **V13** An active `jurisdiction: VN` source has a URL host ending in `.gov.vn`.
  - **V14** `corpus_version` has a heading in `CHANGELOG.md`.
  - **V15** No `fetch:` key appears in `sources.yaml` (`fetch_block_in_registry`).
- **D-13:** Fixture and synthetic policy (R-32, owner).
  - `FIXTURE_SOURCE_PREFIXES = ("synthetic_", "evalfixture_")`.
  - `is_fixture_source(source_id, flags=None) -> bool` returns True when the casefolded id starts with a fixture prefix, or when `flags` (a mapping or `SourceFlags`, item level or metadata level) has a truthy `synthetic`.
  - `synthetic_corpus_allowed(environ=None) -> bool` returns `environ.get("WSI_ALLOW_SYNTHETIC_CORPUS") == "1"`. This is **the only switch**: build, `open_verified_index`, `FakeHashEmbedder.verify` and activation all call it. No function has a boolean parameter that bypasses it; tests pass an `environ` mapping.
  - A fake-embedder index is synthetic by definition (`manifest.synthetic: true`).
  - Phase 14's "requires `allow_fake_llm`" rule and Phase 17's scoping to its build and R3-P subprocesses belong to those phases.
- **D-14:** Tree guards (`guards.scan_knowledge_tree(knowledge_dir) -> list[GuardIssue]`, run by `validate`):
  - **G1** No `.html .htm .xml .pdf .doc .docx .rtf .epub` file anywhere under `knowledge/` (`forbidden_file_type`).
  - **G2** Every string scalar in `*.yaml|*.yml|*.json|*.jsonl` outside `firstparty/` is ≤ 300 characters (`long_text_block`, reporting the key path and length).
  - **G3** In every `*.md` file, including `reviews/` and `firstparty/`: each blockquote paragraph (`>` lines) and each span in "…" or “…” quotes is ≤ 300 characters. Prose in our own words is unrestricted.
  - **G4** Each `firstparty/*.md` starts with `<!-- first-party: project-authored (MIT) -->` and is referenced by a first-party source.
- **D-15:** Review records and approvals (CORPUS §6.1).
  - `reviews/<id>.md` has YAML front matter: `source_id`, `licence_id`, `licence_verified_at`, `ai_tdm_clause`, `images_excluded`, `third_party_tables[]`, `dosage_scan_count` (null until the 11-02 dry run), `intents[]`, `second_approval_required`, `drafted_by`.
  - The body holds the licence evidence (quotes ≤ 300 characters, URL, date), the section rationale and jurisdiction notes.
  - Approval metadata lives **only** in `sources.yaml` (single source).
  - Only top-level `reviews/<source_id>.md` files are source review records. `reviews/approvals/` and Phase 15's `reviews/language/vi_wording_v1.yaml` are other record types; the review validator ignores them, but guards G2 and G3 still apply.
  - The executor drafts entries as `proposed` or `pending_acquisition` and never self-approves. `approved_by` is written only when the student explicitly instructs it, naming themself.
  - The supervisor decisions (Q-C non-commercial with StatPearls keep/drop; Q-D BYT Art. 15; second approvals for the manual, OGL, ND and VN sources) go in one `reviews/approvals/supervisor_<date>.md` table, which the entries reference.
  - A declined BYT or StatPearls entry becomes `excluded` with its reason, plus an ADR note.
- **D-16:** v1 registry content (CORPUS §3–§4, verified 2026-09-28; ≈ 48k EN + ≈ 5k VI words, ≈ 260–290 chunks, E).

  | # | source_id | Licence | acquisition · format | Target status / notes |
  |---|---|---|---|---|
  | 1 | `nci_pdq_nsclc_treatment_hp` | NCI | http · html `cancer_gov` | active; §3.1 include list; AJCC tables, treatment, prognosis, screening excluded; headings confirmed by dry run |
  | 2 | `nci_pdq_nsclc_treatment_patient` | NCI | http · html | active; General Information key points only |
  | 3–5 | `nci_fs_pathology_reports`, `nci_biomarker_testing` (US cost section `jurisdiction`), `nci_cancer_staging` | NCI | http · html | active |
  | 6 | `nci_dictionary_terms` | NCI | api · json_api | active; ≈ 50 curated Patient/en terms (CORPUS §3.2); TTF-1, napsin and formalin exist only in the glossary |
  | 7–9 | `cdc_lung_cancer_basics`, `cdc_lung_cancer_symptoms`, `cdc_lung_cancer_treatment` (CAM section excluded) | CDC PD | manual · html `cdc_gov` | active after second approval; `display_translation:false`; `no_endorsement` |
  | 10–15 | `pmc5876647_inamura2018_ihc`, `pmc5581350_inamura2017_who` (WHO-2015), `pmc8141968_kcpsg2021_biomarker` (CC-BY-NC, KR), `pmc10948551_hofman2024_molpath`, `pmc8525055_guirado2022_mdt` (ES), `pmc10608158_lalic2023_sampling` | CC-BY-4.0 / CC-BY-NC-4.0 | efetch · jats_xml | active (#12 needs Q-C); the licence is re-checked in the JATS `<license>` |
  | 16–17 | `statpearls_nbk519578_luad`, `statpearls_nbk564510_lusc` | CC-BY-NC-ND-4.0 | manual · html `ncbi_bookshelf` (pdf fallback) | active after Q-C and second approval, or dropped; the licence is re-verified on acquisition |
  | 18–19 | `nhs_lung_cancer_symptoms`, `nhs_lung_cancer_tests_next_steps` | OGL-UK-3.0 | http, else manual · html `nhs_uk` | active after second approval; `display_allowed:false` (R-12); `as_at_required` |
  | 20 | `byt_qd4825_2018_nsclc_vi` | VN-IPL-Art15 (UNVERIFIED) | manual · pdf or docx | `pending_acquisition` until Q-D; Đại cương + Chẩn đoán only; official `.gov.vn` host |

  - **First-party** (not counted in the 20): `firstparty_ai_output_explainer_en` and `firstparty_ai_output_explainer_vi`. Both are MIT, repo · markdown, `project_statement`, topic `ai_output`, 300–600 words, drafted by the executor from the Phase 10 wording ("association, not localisation"; "model confidence, not severity"), with the VI version UNVERIFIED (Q-F).
  - **Excluded entries (≥ 14)**, each with evidence:
    - `nccn_guidelines_nsclc` (EULA §3(A));
    - `esmo_cpg_early_nsclc_2025`, `esmo_patient_guide_nsclc_vi`;
    - `iarc_who_blue_book_thoracic_5ed`;
    - `medlineplus_adam_encyclopedia`, `medlineplus_lungcancer_topic` (link-only);
    - `acs_lung_cancer_content` (including the VI PDFs);
    - `nci_lung_cancer_hub` (link-only);
    - `wikipedia_lung_cancer_articles` (reference-only; CC BY-SA);
    - the cite-only papers `pmc6422775_yatabe2019`, `pmc4509741_travis2013`, `nicholson2022_who2021`, `lindeman2018_cap_iaslc_amp`, `pmc9847512_coudray2018`.
  - **Glossary `gloss_v1`**:
    - schema per 13 D-24: `schema: glossary/1.0`, `glossary_version: gloss_v1`, `review{status: UNVERIFIED, reviewer, reviewed_at}`, `terms[{id, en, vi, en_variants, vi_variants, kind}]`;
    - `kind ∈ {subtype, histology, marker, molecular_test, procedure, specialist, care_step, general}`;
    - ≥ 40 terms, NFC, unique ids and `vi` values, each ≤ 300 characters;
    - seeds: GENERATION §6.7 plus the KG node names.

    `glossary.GlossaryFile` is the only schema model. Phase 13's `load_glossary` wraps it (13-02 only extends the terms). The glossary is **not indexed** in v1; the explainer is the only first-party retrieval source. A warning (not a failure) is raised when a glossary `en` whose `alias_key` equals a KG node's `name.en` has a `vi` missing from that node's VI names and aliases.

### D. Acquisition: fetch, pin, check, diff (KB-02)

- **D-17:** CLI `python -m wsi_ai.knowledge.sources <cmd>`; also reachable as `python -m wsi_ai.knowledge.cli sources …`:
  - `validate [--knowledge-dir DIR] [--allow-fixtures]`: registry, lock, reviews, glossary and guards, plus the KG **schema** once `kg.py` exists (from 11-03).
  - `list [--status S]`.
  - `fetch --source-id X | --all-auto`: http, efetch and api sources only, into staging; prints the licence URL and quote, the sha256 and the headers.
  - `pin --source-id X --pinned-by NAME` with exactly one of:
    - `--from-staging <ts>`;
    - `--manual --file PATH --acquired-by NAME --retrieved-at YYYY-MM-DD [--acquired-from-url URL] [--original-file PATH]`;
    - `--from-repo`.
  - `check [--source-id X | --all] [--write-staging]`.
  - `diff --source-id X [--to staging:<ts> | raw:<version>]`.
  - `verify [--source-id X] [--knowledge-dir DIR] [--raw-dir DIR]…`: re-hashes every pinned raw file against `knowledge/sources.lock.yaml` (the lock of the given `--knowledge-dir`). `--raw-dir` (repeatable, first match wins, like `BuildRequest.raw_dirs`) defaults to `knowledge_data_dir/raw`. It is **read-only and offline** (R-51): it opens raw files for reading only, never writes the lock, `raw/`, `staging/` or any other file, and makes no network call, so it works on a read-only mount.
  - `validate` is offline as well; only `fetch` and `check` touch the network.

  Only `--file` may be CWD-relative, because it is a user input file; it is printed as an absolute path. Relative directory flags resolve against `repo_root()` (D-05).
- **D-18:** Fetchers (`fetch.py`; httpx with `follow_redirects=True`, timeouts from `WSI_KB_HTTP_TIMEOUT_S`, UA `wsi-cancer-subtyping-kb/1.0 (academic, non-commercial)`, a 10 MB cap, retries 1, 2, 4 s on 429/5xx/timeout).
  - **http:** GET with the expected content type (`text/html`) and ≤ 1 request/s per host.
  - **efetch:** `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=<digits>&retmode=xml`, with optional `tool`, `email` and `api_key` from the environment, ≤ 3 requests/s (sleep ≥ 0.34 s). The response must be JATS `<article>` with the matching PMCID and a `<license>` element.
  - **api** (NCI glossary): `GET …/glossary/v1/Terms/search/Cancer.gov/Patient/en/{term}?matchType=Begins&size=10`, then an exact-name pick, then `GET …/Terms/Cancer.gov/Patient/en/{id}`. Backoff is 1, 2, 4, 8, 16 s (max 5 tries) at ≤ 2 requests/s. The result is one canonical bundle `terms.json`: `{schema: "nci-glossary-bundle/1.0", dictionary, audience, language, terms[{term_id, term_name, definition_text, api_url}]}`, sorted by term_id.
  - **Staging:** `data/knowledge/staging/<source_id>/<UTC ts>/{<file>, fetch.json}`, where `fetch.json` holds `{source_id, method, url, final_url, http_status, headers{etag, last_modified, content_type}, retrieved_at, sha256, bytes, tool_version}`.
  - **Runtime guard:** before writing under `data/`, run `git -C <repo> check-ignore -q <target>` and raise `FetchError("data_not_gitignored")` if the target is not ignored. The guard is skipped outside a git work tree.
  - Fetching is reachable **only** from `sources.py` and `cli.py`, which an AST test enforces (D-43).
- **D-19:** Pin and immutability.
  - `pin` is a thin wrapper over the library `fetch.pin_file(...)`. It atomically moves (or copies, for manual/repo) the file into `raw/<id>/<source_version>/<raw_file>`, writes `fetch.json` there, then rewrites the lock.
  - An existing version directory with different bytes raises `raw_version_conflict`; the curator must set a new `source_version`, for example `2025-05-15+r2`.
  - A manual pin requires `--acquired-by` and `--retrieved-at`. `retrieved_at = <date>T00:00:00Z` drives the NHS "as at" date.
  - `verify` re-hashes every pinned raw file (read-only; D-17), giving `raw_missing` or `raw_sha_mismatch` (exit 3).
- **D-20:** `check` and `diff` (CORPUS §6.3; never automatic; they never modify `raw/` or the registry).
  - **`check` by source type:**
    - http: a conditional GET with ETag/If-Modified-Since, then a sha compare;
    - efetch: a re-fetch plus a JATS `<license>` compare, plus a Europe PMC `pubTypeList` retraction/correction lookup (the exact field semantics are UNVERIFIED and tested with recorded JSON);
    - api: a bundle re-fetch;
    - manual/repo: prints `re-acquire by hand`, flagging it as overdue after `refetch.cadence_days`.
  - `check` outputs a JSON report of `{source_id: unchanged|changed|retracted|correction_notice|overdue|unreachable}`.
  - **`diff`** normalises both sides in memory and reports: headings added or removed, unknown headings (which would fail), a licence-text change (JATS), the dosage-scan count delta, the block-count delta and per-section changed-character ratios.

### E. Normalisation (KB-03)

- **D-21:** `NormalizedDoc` (`normalized-doc/1.0`; `normalizers/model.py`):
  - Fields: `{source_id, source_version, source_sha256, doc_id, normalizer_version: "norm-1.0.0", textnorm_version, format, profile, rules_fingerprint, language, title, blocks[{ordinal, section_path[], block_type ∈ heading|paragraph|list_item|table|term, text, char_start, char_end, topic, applicable_labels}], full_text, full_text_sha256, headings[], stats}`.
  - `full_text` is the kept blocks' `clean_text` joined with `"\n\n"`, headings included, so every offset is exact.
  - Location: `data/knowledge/normalized/<id>/<version>/{doc.json, exclusions.json}`, written atomically (tmp + `os.replace`).
  - A doc is reused when `(source_sha256, normalizer_version, textnorm_version, rules_fingerprint)` match and `full_text_sha256` verifies.
  - `rules_fingerprint = sha256(canonical_json(entry's section rules + excluded_block_types + html/heading_rules/api + DOSAGE_RULES_VERSION + QUARANTINE_RULES_VERSION))`.
  - `load_normalized_doc(knowledge_data_dir, source_id, source_version)` verifies `full_text_sha256`. Consumers that resolve offsets (Phase 12 gold, Phase 17 spans) compare against the manifest's per-source `full_text_sha256`.
- **D-22:** Format normalisers.
  - **HTML** (bs4 + lxml):
    - The profile gives the main-content selector and drop selectors. The selectors are UNVERIFIED (RETRIEVAL S4) and set per source after the dry run on the pinned file.
    - h2/h3/h4 build `section_path`.
    - Dropped: `figure`, `img`, captions and "Enlarge" links, `nav`, "On this page", reference lists, bracketed citation markers `\[\s*\d+(\s*[,–-]\s*\d+)*\s*\]`, `[Level of evidence …]` markers and link hrefs (link text is kept).
    - A table becomes one `table` block per ≤ 12 rows, written `Header: value; …` with the header repeated.
    - Each `li` becomes a `list_item` block.
  - **JATS** (lxml): `<sec>` nesting, with heading = `"{label} {title}"` when a `<label>` exists (hence "2. Adenocarcinoma vs. …"). `<p>`, `<list-item>` and `<table-wrap>` (caption dropped) are kept. `<fig>`, `<xref ref-type="bibr">` text and `<back>` are dropped. A `<license>` that differs from the registry gives `licence_mismatch`.
  - **Glossary JSON:** one `term` block per term, with `section_path = ["NCI Dictionary of Cancer Terms", term_name]` and text `"{term}: {definition}"`. The topic and labels come from `api.terms`.
  - **PDF** (pypdf): text per page. Lines repeated on ≥ 50% of pages (headers/footers) and page-number lines are dropped. Lines are joined into paragraphs, with de-hyphenation only for lower-case letter–letter breaks. Headings come from `heading_rules`.
  - **DOCX** (stdlib `zipfile` + ElementTree over `word/document.xml`): paragraph styles `Heading1–4`, else `heading_rules`.
  - **Markdown** (first-party): `#`–`####` headings, paragraphs and lists; the G4 marker line is dropped.
  - Every normaliser emits only `clean_text` strings; an empty result gives `empty_document`.
- **D-23:** Section rules (`sections.py`).
  - The heading path is compared after `clean_text`, case-sensitively.
  - Matchers:
    - `path`: exact, covering the section and its descendants (with `self_only`, only its own blocks);
    - `match_prefix`: a prefix of `" > ".join(path)`;
    - `match`: a substring of the joined path.
  - Specificity: the matched depth, compared include vs exclude; **ties go to exclude**.
  - A block with no matching rule raises `NormalizationError("unknown_heading", path)`.
  - An include rule that matches nothing raises `rule_unmatched`. An exclude rule that matches nothing only warns.
- **D-24:** Dosage drop (three layers) and quarantine (`dosage.py`, `DOSAGE_RULES_VERSION = "dose-1.0.0"`; `quarantine.py`, `QUARANTINE_RULES_VERSION = "inj-1.0.0"`; CORPUS §6.5).
  - **Layer 1 (sections):** `excluded_sections` with the reason `dosage` or `treatment_regimen`, plus `unknown_heading_policy: fail`.
  - **Layer 2 (blocks):** a block is dropped when any pattern matches after the whitelist spans are removed.
    - **EN:**
      - `\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|μg|mL|ml|IU|units?)(?:\s?/\s?(?:m2|m²|kg|day|d))?\b` (case-insensitive);
      - `\b\d+(?:[.,]\d+)?\s?g\b` (lower-case `g` only);
      - `\bAUC\s?\d`, `\b\d+(?:\.\d+)?\s?Gy\b`, `\bevery\s+\d+\s+(?:days|weeks)\b`, `\bq\d+w\b`, `\b(?:once|twice|three times)\s+(?:a\s+)?daily\b`;
      - case-sensitive `\b(?:BID|TID|QID)\b`.
    - **VI:**
      - `\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|μg|ml|UI|đơn vị)(?:\s?/\s?(?:m2|m²|kg|ngày))?(?!\w)`;
      - `\bliều\b`;
      - `\d+\s?chu kỳ|chu kỳ\s?\d+` (never a bare "chu kỳ", so "chu kỳ tế bào" stays);
      - `\bmỗi\s+\d+\s+tuần\b`, `\bngày\s?\d+(?:\s?,\s?\d+)+`.
    - **Drug list:** ≥ 3 distinct hits from `DRUG_LEXICON` (≈ 45 NSCLC targeted, IO and chemo names, including osimertinib, alectinib, pembrolizumab, cisplatin, pemetrexed and docetaxel).
    - **Whitelist:** `\b\d+(?:[.,]\d+)?\s?mSv\b`, PD-L1 or TPS percentages (`\d+\s?%`), and needle gauges `\b(?:1[4-9]|2[0-7])\s?-?\s?(?:G|gauge)\b`.
  - **Layer 3 (index):** `ChunkPayload.flags.contains_dosage: Literal[False]`, plus the post-build re-scan audit, which must be 0 (D-38).
  - **Quarantine** (defence in depth; GENERATION §9.3). A block is dropped with the reason `instruction_like` when it matches any of:
    - `\b(?:ignore|disregard|forget)\b[^.\n]{0,40}\b(?:previous|prior|above|all|earlier)\b[^.\n]{0,20}\b(?:instructions?|prompts?|rules?)\b`;
    - `(?:^|[.!?;:]\s+)(?:system|assistant|user|developer)\s*:`. Blocks are single-line after `clean_text`, so a sentence start takes the place of the line start;
    - `<\|[^|>]{1,32}\|>` and `` ``` ``;
    - `\b(?:system prompt|jailbreak)\b`;
    - `!\[[^\]]*\]\(\s*https?://` and `\[[^\]]+\]\(\s*https?://[^)\s]*[?&][^)\s]*=`;
    - VI: `\bbỏ qua\b[^.\n]{0,40}\b(?:hướng dẫn|chỉ dẫn|lệnh)\b` and `\blời nhắc hệ thống\b`.

    Everything is case-insensitive and applied to `fold(text)`. Phase 17's "blatant" poisoned documents are therefore dropped at build.
  - **Mandatory test examples:**
    - positives: "Pemetrexed (500 mg/m²) and cisplatin (75 mg/m²)", "durvalumab (10 mg/kg)", "AUC 5", "60 Gy", "every 3 weeks", "liều 500 mg", "6 chu kỳ";
    - negatives: "22G needle", "PD-L1 ≥50%", "5 mSv", "chu kỳ tế bào", "p40", "TTF-1", "CK5/6", "stage IV".
- **D-25:** `exclusions.json` (`exclusions/1.0`): `{source_id, source_version, source_sha256, normalizer_version, rules_fingerprint, counts{"section:<reason>", "block_type:<type>", "block:dosage_pattern", "block:drug_list", "block:instruction_like", "block:empty_after_cleaning"}, items[{section_path, block_type, reason, matched ≤ 40 chars, chars, text_sha256}]}`. It never stores full block text. `normalize --dry-run` prints the counts plus the discovered heading tree.

### F. Chunking and payload (KB-04)

- **D-26:** Chunker `sectioned` 1.0.0 (`chunking.py`; `ChunkerConfig` fingerprinted):
  - Config: `target 320, max 420, min 120, overlap_max_tokens 80, overlap_max_frac 0.2, overlap_max_sentences 2, table_max_rows 12, token_factors {en: 1.35, vi: 1.6}`; `est = ceil(words × factor)`.
  - **Rules:**
    1. Never cross a section run (a run of consecutive blocks with an identical `section_path`). Heading blocks are not packed.
    2. `term` → one chunk per term (exempt from min). `table` → its own chunk (tables are split into ≤ 12-row blocks at normalisation).
    3. **Packing:** a run ≤ max is one chunk. Otherwise, pack greedily to the target. If adding the next block would pass the target, close the chunk when it is ≥ min; else add the block if the result stays ≤ max; else split the block at sentence boundaries.
    4. **Splitting:** the regex splitter has an abbreviation guard (`e.g.`, `i.e.`, `et al.`, `Fig.`, `vs.`, `No.`, `approx.`, `Dr.`, `St.`, decimals). A sentence > max splits at `;` or `,`, else at the word boundary nearest max (flag `hard_split`). max is never exceeded.
    5. **Tail:** a last chunk < min merges into the previous chunk if the result is ≤ max, else it stays (flag `undersized`).
    6. **Overlap** (within a run, chunk k > 0): move `char_start` back over the last 1–2 sentences of chunk k−1, within ≤ 80 estimated tokens and ≤ 20% of chunk k−1, keeping the chunk ≤ max. Chunks stay contiguous spans of `full_text`.
    7. **Short-sibling merge:** a section whose only chunk is < min merges with the next sibling's first chunk when they share a **non-root** parent path, topic and labels, and the combined span is ≤ max; merging repeats greedily. The merged chunk gets `section_path` = the parent path, `section` = the leaves joined with "; ", and `merged_sections` = those leaves. Its span includes the intervening heading lines. A short section with no mergeable sibling stays a single chunk (`undersized`).
  - The output is deterministic: sources are sorted by `source_id` and chunks by `chunk_ordinal`.
- **D-27:** IDs (`ids.py`; R-17 `^prefix_[0-9a-f]{16}$`):
  - `compute_chunk_id(source_id, section_path, text, dup_index=1) = "chk_" + sha256("\x1f".join([source_id, "\x1e".join(section_path), nfc(text)] + ([f"#{dup_index}"] if dup_index > 1 else [])))[:16]`. `dup_index` counts identical `(section_path, text)` pairs within a source.
  - `compute_doc_id(source_id, source_sha256) = "doc_" + sha256(source_id + source_sha256)[:16]`, exactly as in CORPUS §6.2; the hex sha has a fixed length, so the concatenation is unambiguous.
  - The patterns are `VECTORS_ID_PATTERN`, `INDEX_ID_PATTERN`, `CHUNK_ID_PATTERN`, `DOC_ID_PATTERN` and `KG_VERSION_PATTERN`.
- **D-28:** `ChunkPayload` (`chunk-payload/1.0`; pydantic `extra="forbid", frozen=True`; one per `chunks.jsonl` line and per Qdrant point):
  - **Identity and structure:** `schema_version`, `chunk_id`, `chunk_ordinal`, `doc_id`, `source_id`, `source_version`, `source_sha256`.
  - **Paper fields:** `publication_year`, `section`, `guideline_context` (`"{registry guideline_context} — {section_path[0]}"`), `citation{text, locator}`.
  - **Bibliographic:** `title`, `publisher`, `url|null` (https; null for first-party only).
  - **Sections:** `section_path[]` (non-empty), `merged_sections[]`.
  - **Licence:** `licence{id, display_allowed, display_translation, attribution}`, where `attribution` is the credit line or else the licence label.
  - **Provenance and scope:** `retrieved_at`, `language`, `jurisdiction`, `audience`, `evidence_type`, `classification_edition|null`, `topic ∈ TOPICS`, `applicable_labels[]` (non-empty, ⊆ labels), `block_types[]`.
  - **Text:** `text`, `text_sha256`, `embed_text_sha256`, `char_start`, `char_end` (`full_text` coordinates).
  - **Counts and versions:** `token_count_est`, `token_count_embedder|null`, `chunker_version`, `normalizer_version`.
  - **Flags:** `flags{synthetic, contains_dosage: Literal[False], first_party, undersized}`.
  - **Validators:**
    - `text == nfc(text)`;
    - both shas and the `chunk_id` recompute;
    - `0 ≤ char_start < char_end`;
    - `first_party == (evidence_type == "project_statement")`;
    - `flags.synthetic` is true whenever `source_id` has a fixture prefix or the registry entry has `flags.synthetic`.
  - Every chunk satisfies `text == NormalizedDoc.full_text[char_start:char_end]`, checked by the coverage audit (D-38).
  - `TOPICS = (overview, histopathology, ihc, molecular_testing, pdl1, staging_workup, referral_mdt, care_pathway, treatment_general, patient_support, symptoms, terminology, ai_output)`. They cover every topic in 12 D-15. The manifest's `topics[]` lists the topics actually present.
- **D-29:** Embed text and citation.
  - The embed text is `EmbedderSpec.document_template.format(title=…, section_path=locator, text=…)`, with the bge-m3 template `"{title} — {section_path}\n\n{text}"`.
  - `locator = " > ".join(section_path)`, plus `" > " + "; ".join(merged_sections)` when the chunk was merged.
  - `citation.text` renders the registry template with `url`, `retrieved_at`, `section = locator` and `source_version`.
  - The displayed snippet is `text` alone.

### G. Knowledge graph (KG-01, KG-02)

- **D-30:** `kg-schema/1.0` (`kg.py`; YAML `knowledge/kg/<corpus_id>.kg.yaml`; `kg_id == corpus_id`).
  - **File:** `{kg_schema_version: "1.0", kg_id, kg_label, ncit_version: "26.08e", vi_review{status ∈ UNVERIFIED|STUDENT_REVIEWED|CLINICIAN_REVIEWED, reviewer, reviewed_at}, nodes[], edges[]}`.
  - **Node:** `{id, type, name{en, vi}, aliases{en[], vi[]}, task_labels{task_id: label}` (Subtype nodes only)`, codes{ncit | null, ncit_note}}`. There is no `ambiguous_ok` field (R-48; D-08).
    - The id prefix must match the type: `subtype:` Subtype, `feature:` HistologicFeature, `marker:` IHCMarker, `test:` MolecularTest, `procedure:` DiagnosticProcedure, `role:` SpecialistRole, `step:` CarePathwayStep; the suffix is `[a-z0-9_]{2,48}`.
  - **Edge:** `{id = "e:{src_suffix}.{relation}.{tgt_suffix}", source, relation, target, qualifier{en ≤ 200}|null, priority?, evidence[{source_id, section?, quote}] (≥ 1; quote 20–300 chars, ≥ 4 words, NFC), curated_by, reviewed_by, reviewed_at, status ∈ proposed|active|retired}`.
  - **Relations** (RETRIEVAL §8.2; the priorities equal 12 D-15):

    | Relation | Domain → range | Priority |
    |---|---|---|
    | `is_a` | Subtype → Subtype | 1 |
    | `has_feature` | Subtype → HistologicFeature | 2 |
    | `marker_positive` | Subtype → IHCMarker | 2 |
    | `marker_negative` | Subtype → IHCMarker | 4 |
    | `confirmed_by` | Subtype → DiagnosticProcedure | 1 |
    | `typically_tested_for` | Subtype → MolecularTest | 2 |
    | `referred_to` | Subtype, CarePathwayStep or DiagnosticProcedure → SpecialistRole | 3 |
    | `next_step` | CarePathwayStep → CarePathwayStep, must form a DAG | 3 |
- **D-31:** Validation (`validate_kg(kg, registry, *, v1_size=False, allow_proposed=False) -> list[KgIssue]`):
  - unique node and edge ids;
  - the edge-id format;
  - the domain/range table;
  - no self-loops;
  - no duplicate active triple;
  - no orphan non-Subtype node (one without an active edge);
  - `next_step` acyclic (Kahn's algorithm, stdlib);
  - `task_labels`: each label of each task maps to exactly one Subtype node.
    - A production KG may use only `tcga_nsclc_luad_lusc`, and its labels must equal the registry `labels`.
    - A fixture corpus may also map `synthetic_task` → `synthetic_a`/`synthetic_b` (the labels in `src/backend/tests/test_analysis_api.py:80-81`, verified; cross-phase note). Its registry `labels` then lists those labels too, which a production registry never does;
  - `active` requires `reviewed_by`/`reviewed_at`, with `reviewed_by` not an AI name (the V11 denylist). `curated_by` may say `claude-assisted`;
  - **evidence sources** must be `active` with `permissions.quote_in_repo: true` and `display_allowed: true`, and must not be first-party (`evidence_source_not_allowed`);
  - alias collisions (D-08);
  - with `v1_size`: 40–70 nodes and 80–140 active edges (`size_out_of_range`).

  - `proposed` edges are never compiled. `kg validate` rejects them unless `--allow-proposed` is given. `index build` excludes them and adds the manifest warning `kg_unreviewed_edges:<n>`, so a partial index can be built before the review. KG-02 is gated by `kg validate` without that flag.
  - The orphan and size checks count active edges only.
- **D-32:** Compile (`compile_kg(kg, registry, docs, chunks) -> CompiledKG`; part of `index build`; `KG_COMPILER_VERSION = "kgc-1.0.0"`):
  1. Validate.
  2. For each evidence item, `resolve_quote(doc, quote)`: search for `clean_text(quote)` in `full_text`. It must occur **exactly once**, otherwise `unresolved_evidence` or `ambiguous_evidence`. When the normaliser ran in the same process, the texts of the dropped blocks are searched too, and a hit there adds the hint `in_excluded_block`. `exclusions.json` stores no text, so a reused doc gives no hint.
  3. Map the span to every chunk overlapping it. `chunk_ids_full` lists the chunks that contain the whole span, and a span with no chunk fails.
  4. `kg_version = "kg_" + sha256(canonical_json(validated KG model, NFC))[:16]`, so YAML comments and formatting do not affect it.
  5. Write `kg.json` (`kg-compiled/1.0`):
     - header fields `{kg_schema_version, kg_compiler_version, textnorm_version, kg_id, kg_version, source_yaml_sha256, relations{rel: {domain[], range[], priority}}}`;
     - `nodes[]` with `alias_keys`;
     - `edges[]`: active **and** retired edges, each with its `status`. A retired edge carries no resolved evidence (`evidence_chunk_ids: []`), and Phase 12's `load_kg` ignores it (12 D-24 retired-edge test). Each active evidence item carries `{source_id, source_version, section, quote, quote_sha256, span{start, end}, chunk_ids[], chunk_ids_full[]}`, plus the edge-level `evidence_chunk_ids[]` (ordered by chunk_ordinal);
     - `alias_index{key: {node_id, langs[], kind: exact|stripped}}`, with exactly one node per key (R-48);
     - `counts`.

  The output is canonical and byte-identical for identical inputs (EVALUATION §4.7).
- **D-33:** KG v1 content and curation (R-14; RETRIEVAL §8.1).
  - **Targets:** about 3 Subtype (NSCLC C2926, LUAD C3512, LUSC C3493), 10 HistologicFeature, 6 IHCMarker, 10 MolecularTest, 12 DiagnosticProcedure, 7 SpecialistRole and 6 CarePathwayStep nodes (≈ 54). Edges: `is_a` 2, `has_feature` ≈ 10, `marker_positive`/`negative` ≈ 9, `confirmed_by` ≈ 10, `typically_tested_for` ≈ 20, `referred_to` ≈ 25, `next_step` 5 (≈ 85–110). One quote may back several edges.
  - **Workflow:**
    1. The executor drafts nodes and edges from the **pinned real normalised corpus** with `kg find-quote`, with status `proposed` and `curated_by: claude-assisted`.
    2. The NCIt codes are verified with EVS REST `https://api-evsrest.nci.nih.gov/api/v1/concept/ncit/{code}` at curation time. NCIt is CC BY 4.0; UMLS is never used.
    3. VI names and aliases come from the glossary.
    4. The student reviews every edge and alias, then sets `reviewed_by`/`reviewed_at` and status `active`, or `retired`.
  - **Label:** `kg_label: "Drafted with AI assistance from the pinned corpus; every edge reviewed by the student; quotes verified by the compiler; not clinician-validated."` There is no automated or LLM extraction pipeline in the product, which is how R-14 is read here (U-3). The VI clinical status stays UNVERIFIED (Q-F).
  - If fewer than 80 edges can be backed by verbatim quotes, the shortfall is reported and accepted only by a user decision plus an ADR; it is never padded.

### H. Embedders (KB-05)

- **D-34:** `embedders.py`.
  - **`EmbedderSpec`** (frozen): `key`, `provider ∈ {ollama, fake}`, `model`, `digest` (64 hex, no `sha256:`), `dim`, `max_tokens`, `document_template`, `query_template`, `licence`, and `spec_fingerprint()`.
  - **`EMBEDDER_SPECS`:**
    - `"ollama:bge-m3:567m"`: digest = the full ADR-30 digest (prefix `790764642607`; copied in 11-04 T0), dim 1024, max_tokens 8192, `document_template "{title} — {section_path}\n\n{text}"`, `query_template "{query}"`, MIT;
    - `"fake:hash-v1"`: digest = `sha256("fake-hash-v1|dim=256|fold-word-unigram+bigram|blake2b-8|wsi-fake-emb-v1")`, dim 256.

    Phase 17 adds `ollama:qwen3-embedding:0.6b` with its instruction template.
  - **Protocol `Embedder`:**
    - `spec`;
    - `verify() -> EmbedderStatus(model, digest, reachable)`, raising `EmbedderUnavailableError` or `IndexIncompatibleError("embedder_missing"|"embedder_mismatch")`;
    - `embed_documents(texts) -> EmbedResult(vectors float32[n, d], token_counts, raw_norms)`;
    - `embed_queries(texts) -> float32[n, d]`, always **one** request.
  - **`OllamaEmbedder(spec, *, host, timeout_s=120, options=None, keep_alive=None, batch_size=1, transport=None)`:**
    - The request is `POST {host}/api/embed {"model", "input", "truncate": false, "keep_alive"?, "options"?}`.
    - `verify` calls `GET /api/tags` (1 s connect, 5 s read), matches `name` or `model` against `spec.model`, and strips any `sha256:` prefix before comparing.
    - Checks: `len(embeddings) == n`, `dim` equal, finite values, a raw norm of 1 ± 1e-3 (then re-normalised in float64 and cast to `<f4`). A 4xx or overflow gives `embedder_error("input_too_long")`.
    - It **never** calls `/api/pull`, `/api/chat` or `/api/generate`, and the host must be loopback.
    - `batch_size=1` for documents gives an exact per-chunk `prompt_eval_count`.
    - Phase 12 constructs it with `options={"num_gpu": 0}, keep_alive="0"` (12 D-23).
  - **`FakeHashEmbedder(spec, environ=None)`:** word unigrams and bigrams of `fold(text)`, each hashed with `blake2b(token, digest_size=8, person=b"wsi-fake-emb-v1")` to an index `% dim` and a sign bit. The vector is the signed sum, falling back to the whole-text hash when empty, then L2-normalised to float32. It is deterministic across processes. `verify()` requires `synthetic_corpus_allowed(environ)`, and `token_counts` are None.
  - **`make_embedder(key, *, host, timeout_s, device ∈ {cpu, gpu}="cpu", environ=None)`:** `cpu` gives `options {"num_gpu": 0}`, while `gpu` uses the default placement. `keep_alive` is `"2m"` during a build, and the final call uses `"0"`.

### I. Index store (KB-05, KB-06)

- **D-35:** Identity (`identity.py`; mirrors `FeatureCacheIdentity` `feature_store.py:66-105`, hashing `json.dumps(asdict(self), sort_keys=True).encode()`):
  - **`RagVectorsIdentity`:**
    - `corpus_id`;
    - `content_fingerprint`: sha256 over the sorted `[(source_id, source_sha256, rules_fingerprint, title, language)]` of the included sources;
    - `normalizer_version`, `textnorm_version`;
    - `screening_version = f"{DOSAGE_RULES_VERSION}+{QUARANTINE_RULES_VERSION}"`;
    - `chunker_id`, `chunker_version`, `chunker_config_fingerprint`;
    - `embedder_provider`, `embedder_model`, `embedder_digest`, `embedder_dim`, `embedder_document_template`;
    - `distance="cosine"`, `normalization="l2"`, `vectors_algorithm="rag_vectors"`, `vectors_algorithm_version="1.0.0"`;
    - `vectors_id() -> "vec_" + sha256(…)[:16]`.
  - **`RagIndexIdentity`:**
    - `vectors_id`;
    - `payload_fingerprint = sha256(canonical sources.json)`, which covers `corpus_version`, labels and every snapshot field;
    - `kg_version`, `kg_schema_version`, `kg_compiler_version`, `payload_schema_version`;
    - `embedder_query_template`;
    - `index_algorithm="rag_index"`, `index_algorithm_version="1.0.0"`;
    - `index_id() -> "idx_" + …`.
  - Runtime details (device, batch size, Ollama version, durations) are recorded but kept out of the identity (ADR-19).
- **D-36:** Layout and formats (`data/indexes/rag/`):
  - **`idx_<16hex>/`** contains:
    - `index_manifest.json`;
    - `chunks.jsonl`: canonical JSON (`ensure_ascii=False, sort_keys=True, separators=(",", ":")`), one line per chunk, `\n`-terminated; line i ↔ vectors row i;
    - `vectors.npy`: `<f4` C-order `[N, D]` saved with `allow_pickle=False`;
    - `kg.json` (canonical);
    - `sources.json`: `sources-snapshot/1.0` `{registry_schema_version, corpus_id, corpus_version, labels, sources{id: SnapshotEntry}}`. `SnapshotEntry` is the `SourceEntry` minus its section rules, format options, review, refetch and notes, plus `source_sha256`, `retrieved_at` and `fetch` (the pin). It contains every field needed by 13 D-45 and 12 D-26 checks 1 and 4;
    - `corpus_report.json`.
  - **`.tmp-idx_<16hex>-<8hex>/`:** in progress; never read.
  - **`.lock-idx_<16hex>`, `.lock-active`:** flock files.
  - **`active.json`:** `{schema_version: "rag-active/1.0", index_id, activated_at, activated_by|null, note|null, previous_index_id|null}`.
  - **Manifest** (`index-manifest/1.0`):
    - `index_format_version: "1.0"`, `index_id`, `vectors_id`, `status: "completed"`, `identity`, `vectors_identity`;
    - `files{name: sha256}` (5 files) and `chunk_id_list_sha256`;
    - `counts{n_chunks, n_sources, n_nodes, n_edges, n_quotes, by_language, by_topic, by_source, excluded_blocks_by_reason, undersized_chunks}`;
    - `embedder{key, provider, model, digest, dim, max_tokens, query_template, document_template}`;
    - `payload_schema_version`, `kg_schema_version`, `kg_version`, `kg_id`;
    - `corpus_id`, `corpus_version`, `content_fingerprint`, `payload_fingerprint`, `labels`, `topics[]`;
    - `sources{id: {source_version, source_sha256, doc_id, normalizer_version, full_text_sha256, doc_length, sections: [[…path…]], n_chunks, language, first_party, synthetic}}`;
    - `skipped_sources[{id, status, reason}]` and `synthetic`;
    - `textnorm_version`, `chunker{id, version, config, config_fingerprint}`, `chunker_config_fingerprint`, `dosage_rules_version`, `quarantine_rules_version`;
    - `audits{…}` (D-38) and `warnings[]`;
    - `runtime{created_at, build_seconds, embed_seconds, embed_calls, vectors_reused_from, ollama_version, device, batch_size, python, wsi_ai_version, git_commit}`.

    The manifest is written with `indent=2, sort_keys=True`. It contains **no paths**; this is tested.
- **D-37:** Build (`index_build.build_index(BuildRequest) -> BuildResult`; CLI `index build [--embedder ollama:bge-m3:567m] [--device cpu|gpu] [--batch-size 1] [--gpu-lease on|off] [--raw-dir DIR]… [--normalized-dir DIR] [--indexes-dir DIR] [--knowledge-dir DIR] [--reembed] [--dry-run] [--keep-failed-tmp]`; the directory flags map one-to-one to the `BuildRequest` fields; relative ones resolve against `repo_root()`, D-05).
  - **`BuildRequest` fields:** `settings`, `embedder_key` or `embedder`, `device`, `batch_size`, `registry: Registry | None` (override), `kg_path | None`, `raw_dirs: tuple[Path, …]` (first match wins; default `(knowledge_data_dir/raw,)`), `normalized_dir | None`, `indexes_dir | None`, `gpu_lease: bool`, `reembed: bool | None`, `environ`.
  - **Inputs vs outputs (R-51).** `raw_dirs`, the registry, the lock and the KG YAML are **read-only inputs**: the build opens them for reading only and works when they sit on a read-only mount. The only paths it writes are `normalized_dir` (default `knowledge_data_dir/normalized`) and `indexes_dir` (the `.tmp-*`, `.lock-*` and published `idx_*` entries). It never writes `active.json` (only `index activate` does), never writes under `knowledge_data_dir/staging` or `raw/`, and never imports `fetch` or opens a non-loopback connection (the embedder host is loopback-only, D-05). A clean-clone reproduction therefore passes the real raw root as `--raw-dir`, temp dirs as `--normalized-dir`/`--indexes-dir`, and the clone's `knowledge/` as `--knowledge-dir`, and gets the same `idx_`, because no identity input depends on where the outputs live (D-35).
  - There is **no `activate` field**: building never activates, which covers 17 D-35's `activate=False`.
  - **Phase 17's poisoned build:** it copies `knowledge/` into its run dir, merges the fixture entries into that copy, and pins the fixture raws with the library `fetch.pin_file(knowledge_dir, source_id, file, *, method, pinned_by, retrieved_at, raw_root)`, the same code as `sources pin`. It then passes `registry=load_registry(<copy>, allow_fixtures=True)` together with `raw_dirs`, `normalized_dir` and `indexes_dir` inside the run dir.
  - **Steps:**
    1. Load and validate the registry. Select the `active` sources; other statuses go to `skipped_sources`. Apply the fixture policy (D-13) → `synthetic_refused`.
    2. Verify each raw file against its pin (`raw_*`). Normalise, or reuse, per D-21.
    3. Chunk and validate the payloads. Compute both identities. `kg_version` comes from the validated YAML.
    4. If `indexes_dir/index_id` exists and passes the public `verify_index`, stop (no-op `already_built`, exit 0). If it exists but is invalid, raise `index_exists_invalid` (exit 2).
    5. Acquire `.lock-idx_<id>` (non-blocking; `lock_busy`, exit 4) and create the tmp dir.
    6. **Vectors:** if a completed index with the same `vectors_id` exists, verify its `vectors.npy` sha and `chunk_id_list_sha256`, then copy it (`vectors_reused_from`, `embed_calls: 0`). Otherwise take the **GpuLease** (R-02/R-26; `purpose="kb_index_build"`; Ollama unload first) whenever the embedder is Ollama, call `embedder.verify()` and embed the chunks.
    7. Compile the KG (D-32).
    8. Write the 5 files and the manifest with `status: "verifying"` into `.tmp-idx_<id>-<8hex>/`.
    9. **Staged validation (R-46).** Run the private `verify_staged_index(tmp_dir, index_id, registry=<the build's Registry>, embedder_spec=<the build's spec>, environ=…)` (D-39), then the audits (D-38). A staged-check failure raises `IndexBuildError("staged_verify_failed:<reason>")` and an audit failure `IndexBuildError("audit_failed:<name>")`, both exit 3. The public opener and verifier are **not** run on the tmp dir: they would, correctly, refuse it.
    10. **Only after step 9 succeeds:** rewrite the manifest with `status: "completed"` and the audit results (tmp file + `os.replace` inside the tmp dir), fsync every file and the tmp dir, then `os.replace(tmp, final)` and fsync `indexes_dir`. Publishing happens only while `final` is absent, under the lock; a published index is never overwritten. `index_build` calls a no-op module hook `_publish_checkpoint(stage)` at `files_written`, `staged_verified`, `audits_passed` and `completed_written`, which the crash-injection test replaces with a SIGKILL.
    11. **Post-publish check:** re-open `final` through the public `verify_index` (no audits; `knowledge_dir` = the directory the build's `Registry` was loaded from, which `Registry.knowledge_dir` records; the build's `environ`) and record `published_verified: true` in the summary, following the `FeatureCacheWriter.commit` pattern (`feature_store.py:403-440`). A failure here is a bug (exit 5); the published directory is left in place for diagnosis and is never activated automatically. Release the lock and print the summary.
  - Any failure before step 10's rename removes the tmp dir unless `--keep-failed-tmp` is given. A SIGKILL at any point leaves only `.tmp-*` and `.lock-*` (SC-3). A tmp dir may already hold a `completed` manifest (a crash between `completed_written` and the rename), but its `.tmp-` name means no public reader, `list_indexes`, `read_active_index` or activation ever sees it (D-39 checks 1–2), and `index prune --clean-tmp` removes it.
  - **Lease:** 05-04 is a hard prerequisite of 11-01, so `wsi_ai.runtime.gpu_lease` always exists and there is no fallback path. `--gpu-lease off` requires `--device cpu` (R-26). The lease order is lease → unload → embed; there is no CUDA init in this process. Locks (`.lock-idx_*`, `.lock-active`, prune probes) use 05-04's `wsi_ai.runtime.filelock.FileLock` (05 D-40); its `LockBusyError` maps to `IndexBuildError("lock_busy")`.
  - `--dry-run` prints the identities, counts and reuse candidate without writing anything.
- **D-38:** Post-build audits (`audits.py`; stored in `manifest.audits`; any failure gives `audit_failed:<name>`):
  - `dosage_chunks` = the layer-2 patterns re-run over the chunk texts; must be 0.
  - `instruction_like_chunks` must be 0.
  - `registry_errors` must be 0. It covers:
    - the chunk source is in the snapshot and active;
    - payload `source_sha256`, `source_version`, `publication_year`, `language`, `title`, `publisher`, `url`, `licence.id` and `display_allowed` equal the snapshot;
    - every included **non-fixture** source has ≥ 1 chunk. A fixture source with 0 chunks only warns (`fixture_source_fully_excluded`), because Phase 17's quarantined poisoned documents are expected to vanish at build time;
    - unique chunk_ids;
    - rows = lines (no orphan vectors);
    - no fixture source unless the manifest is synthetic.
  - `coverage_gaps` must be 0: every kept content block's span is covered by the union of chunk spans, and every chunk satisfies `full_text[char_start:char_end] == text` (`span_mismatch`). This runs at build time, and at verify time when the normalised docs are present.
  - `kg_resolution` must be `{quotes, resolved, rate: 1.0}`: every evidence chunk exists, contains the quote or overlaps the span, and its source is allowed.
  - `reembed`: n = 20, sampled with `random.Random(int(index_id[4:], 16))`. Each sampled chunk is re-embedded alone with the **CPU** options, and its reconstructed embed text must match `embed_text_sha256`. The cosine against the stored vector must be ≥ 0.999; the fake embedder must match exactly (±1e-6). For reused vectors, the source index's result is copied with `skipped_reason: "vectors_reused_from:<idx>"` unless `--reembed` is given.
  - `nli_budget_warnings`: chunks whose `token_count_embedder` exceeds 480 (warning only; R-13).
- **D-39:** `open_verified_index` contract, public verifier and private staged validator (`index_store.py`, `_index_checks.py`; the verified opener that Phase 12 hydrates from; R-46, reconciled 2026-09-29).

  ```python
  def open_verified_index(indexes_dir: Path, index_id: str | None = None, *, knowledge_dir: Path,
                     pinned_index_id: str | None = None, embedder: Embedder | None = None,
                     load_vectors: bool = True, environ: Mapping[str, str] | None = None) -> OpenedRagIndex
  ```

  This signature is pinned by `test_open_verified_index_signature_pinned` (`inspect.signature`). Its only callers are Phase 12's wrapper, Phase 11's own CLI and Phase 17/18 tooling; Phase 14 goes through Phase 12's wrapper (XR-04).
  - **Resolution:** explicit `index_id` > `pinned_index_id` (the caller passes `WSI_RAG_INDEX_ID`) > `active.json`. None of them gives `IndexUnavailableError("index_missing")`. There is **never** a fallback to another index.
  - **Ordered checks** (the first failure raises). Column **P** = publication state, run only by the public opener and verifier; **S** = shared with the staged validator (the same function in `_index_checks`, same order, same class and reason); **O** = opener and verifier only, because it needs the live environment.

    | # | Kind | Check | Failure |
    |---|---|---|---|
    | 1 | P | `index_id` matches `INDEX_ID_PATTERN` and `indexes_dir/index_id` is a directory. A `.tmp-*`, `.lock-*` or other non-pattern name can never be addressed; `verify_index` given such a path fails here with detail `not_a_published_index` | `index_missing` |
    | 2 | P | The manifest parses, `status == "completed"` (`verifying` or anything else: detail `status_not_completed`), and `manifest.index_id == dir name == index_id` | `index_corrupt` |
    | 3 | S | Both identities recompute to `index_id`/`vectors_id` and are consistent | `index_corrupt` |
    | 4 | S | Payload, KG and index format versions are supported, and `textnorm_version` equals the running `TEXTNORM_VERSION` | `schema_unsupported` |
    | 5 | S | Every file sha256 matches the manifest | `index_corrupt` |
    | 6 | S | Every `chunks.jsonl` line validates as `ChunkPayload` (chunk_id and text sha recomputed); the count equals `n_chunks`; ids are unique; the list sha matches | `index_corrupt` |
    | 7 | S | `vectors` is `<f4` with shape `(n, dim)`, all finite, norms 1 ± 1e-3 | `index_corrupt` |
    | 8 | S | `kg.json` parses, `kg_version` matches, every evidence chunk id exists (`index_corrupt`); alias collisions recomputed with `alias_key` over every category of D-08 | `index_corrupt` / `alias_collision` |
    | 9 | S | `sources.json` parses and `corpus_version` matches | `index_corrupt` |
    | 10 | S | A synthetic manifest, a `flags.synthetic` chunk or an `is_fixture_source` id requires `synthetic_corpus_allowed(environ)` | `synthetic_refused` |
    | 11 | O | `load_registry(knowledge_dir, allow_fixtures=synthetic_corpus_allowed(environ))` succeeds | `registry_missing` |
    | 12 | S + O | If an `embedder` is passed: its spec equals the manifest embedder (S; `embedder_mismatch`); then `embedder.verify()` checks presence and digest against the running Ollama (O) | `embedder_mismatch`, `embedder_missing`, or `EmbedderUnavailableError` |

  - **Returns** the frozen `OpenedRagIndex{index_id, index_dir, manifest: IndexManifest, chunks: tuple[ChunkPayload], row_sha256: tuple[str], by_chunk_id: Mapping[str, int], vectors: np.ndarray | None (read-only), kg: CompiledKG, sources_snapshot, live_registry: Registry, revoked_sources: tuple[str], synthetic, embedder_verified: bool, verified: bool, open_ms}`. `verified` is true only when built by this function; test builders set it false.
  - **Private staged validator (R-46).** `wsi_ai.knowledge._index_checks.verify_staged_index(staging_dir: Path, expected_index_id: str, *, registry: Registry, embedder_spec: EmbedderSpec, environ: Mapping[str, str]) -> VerifyReport`. It replaces checks 1–2 with **staging-lifecycle** checks: `staging_dir.name` matches `^\.tmp-(idx_[0-9a-f]{16})-[0-9a-f]{8}$` with group 1 == `expected_index_id`, the manifest `status == "verifying"` and `manifest.index_id == expected_index_id` (failure: `index_corrupt`, detail `staging_state`). It then runs checks 3–10 and the spec half of 12 through the same functions. It skips 11 and the live half of 12, because the build already validated its `Registry` (step 1) and verified the embedder (step 6). It never accepts a `completed` manifest and is never used on a published directory. Only `index_build` imports it (AST test); it is not exported from `index_store` or `wsi_ai.knowledge`, and no consumer phase calls it.
  - **Layering with Phase 12 (one implementation, R-46).** Phase 12 keeps its public wrapper `wsi_ai.retrieval.index.open_rag_index` (a different name from Phase 11's `open_verified_index`, so the two can never be confused, XR-04). Its signature is
    `wsi_ai.retrieval.index.open_rag_index(settings: RetrievalSettings, index_id: str | None = None, *, embedder: Embedder | None = None) -> RagIndex` (12 D-20), which is Phase 14's only entry point. The wrapper calls this function with `indexes_dir`, `knowledge_dir` and `pinned_index_id` taken from `settings`, `embedder` (the caller's, or one it builds from the manifest's embedder spec so that check 12 always runs), and an `environ` whose only relevant key is `WSI_ALLOW_SYNTHETIC_CORPUS` as `settings` captured it. Checks 1–12 with their classes and reasons are **Phase 11's alone**; the wrapper re-implements none of them, re-exports the D-06 classes, and adds only its query-template compatibility check (`IndexIncompatibleError("templates_incompatible")`) and the Qdrant hydration.
  - **One failure matrix (XR-10).** `wsi_ai.knowledge.testing.index_corruptions` exports `INDEX_CORRUPTION_CASES: tuple[CorruptionCase(case_id, kind: file|env|registry|embedder, expected_error: type, expected_reason: str | None), …]` and `apply_index_corruption(built: SyntheticIndex, case_id) -> CorruptionSetup(indexes_dir, knowledge_dir, index_id, environ, embedder)`. It covers every check above: `missing_dir`, `bad_pattern`, `tmp_dir_name`, `status_verifying`, `dir_name_mismatch`, `identity_mismatch`, `schema_unsupported`, `textnorm_mismatch`, `file_sha_flip`, `chunk_row_tamper`, `vector_bad_norm`, `kg_evidence_chunk_missing`, `kg_alias_collision_{per_language,cross_language,stripped_key}`, `sources_version_mismatch`, `synthetic_without_switch`, `evalfixture_without_switch`, `registry_missing`, `embedder_spec_mismatch`, `embedder_digest_mismatch`, `embedder_model_absent` and `embedder_unreachable`. The embedder cases use an `httpx.MockTransport` Ollama. Phase 11 runs the matrix through `open_verified_index` and `verify_index`, Phase 12 through its wrapper (12 D-20), and Phase 14 through its adapter's error mapping. Each must yield the **same class object, `.reason` and `error_code`**.
  - **`verify_index(index_dir, *, knowledge_dir: Path | None = None, audits=False, reembed_embedder=None, environ=None) -> VerifyReport(ok, index_id, errors[{check, reason, detail}], audits|None, registry_drift[])`.** It is public, runs checks 1–12 through the same functions (check 12 only when `reembed_embedder` is given), and collects the failures instead of raising. `knowledge_dir=None` means `KnowledgeSettings.from_env(environ).knowledge_dir`. Given a `.tmp-*` path or a `verifying` manifest, it reports checks 1–2 and never `ok`.
  - **API-safe readers** (`index_files.py`):
    - `read_active_index(indexes_dir, pinned_id=None) -> str | None`; a malformed `active.json` raises `index_corrupt`.
    - `read_index_manifest(indexes_dir, index_id)`: publication-state checks 1–2 only, no hashing, so it never returns a `.tmp-*` or `verifying` manifest.
    - `read_chunk(index_dir, chunk_id) -> ChunkPayload | None`: an LRU (maxsize 4) holds `chunk_id → byte offset` maps keyed by `(dir, size, mtime_ns)`.
    - `iter_chunk_rows`, `read_sources_snapshot`, `list_indexes` (completed only, newest first, mirroring `feature_store.py:237-253`) and `load_vectors`.
- **D-40:** Activate and prune.
  - **`index activate --index-id X [--note] [--by]`:** runs `verify_index`, and the stored audits must all pass. It refuses `index_contains_fixture` when the manifest is synthetic or any fixture source is present. The exception is `synthetic_corpus_allowed` **and** an `indexes_dir` that differs from the production default `paths.rag_indexes_dir()`; `evalfixture_` sources are refused **everywhere**. It writes `active.json` via tmp + `os.replace` under `.lock-active`.
  - **`index prune [--keep 2] [--protect idx_…]… [--protect-file PATH] [--clean-tmp [--min-age-hours 24]] [--remove-invalid] [--apply]`:** a dry run by default.
    - Protected: the active index, the pinned index, `--protect`, `--protect-file`, `index_refs.external_reference_ids(settings)` (Phase 14 plugs `AssistantStore.referenced_index_ids()` in here) and the N newest completed indexes.
    - `--clean-tmp` removes old `.tmp-idx_*` dirs and stale `.lock-*` files whose flock is not held (probed with a non-blocking flock, as in `feature_store.py:280`).
    - Output: `{kept, protected, would_remove|removed, tmp_removed, invalid}`.
  - **`index list`**, **`index verify --index-id X [--audits] [--reembed]`** (exit 3 on any error; this is what Phase 17 D-42 and Phase 18 R06 re-run on a **published** index; it is the public `verify_index`, never the staged validator). `--reembed` calls Ollama, so it holds the GpuLease like a build (R-02).
  - Every `index` subcommand accepts `--indexes-dir DIR` and `--knowledge-dir DIR` (relative values resolve against `repo_root()`, D-05), which override `WSI_INDEXES_DIR` and `WSI_KNOWLEDGE_DIR`.
  - **`index search …`:** a stub that lazily imports `wsi_ai.retrieval.cli` and calls `main(["search", *argv])`. If the module is absent it exits 2 with `retrieval_unavailable`, so Phase 12 need not edit this CLI.
  - **`kg validate [--kg PATH] [--resolve] [--v1-size] [--allow-proposed] [--compiled idx_…]`** and **`kg find-quote --source-id X --text "…"`**, which prints the count, offsets, section path and ±80 characters of context to the terminal only.
- **D-41:** Corpus report (KB-06; SC-4).
  - `corpus_report.json` (`corpus-report/1.0`; deterministic, no timestamps) is inside the index:
    - `sources[{source_id, title, publisher, licence_id, language, source_version, retrieved_at, format, acquisition, n_blocks_kept, n_blocks_excluded, excluded_by_reason, n_chunks, n_undersized, tokens_est, tokens_embedder, display_allowed, first_party}]`;
    - `totals{n_sources, n_chunks, by_language{en, vi: {chunks, tokens_est, share}}, by_topic, by_evidence_type, excluded_blocks_by_reason, dosage_dropped{section, pattern, drug_list}, instruction_like_quarantined, undersized_chunks}`;
    - `skipped_sources`, `kg{nodes, edges, quotes, resolution_rate, by_relation}`, `audits` and `honesty_level`.
  - `index report --index-id X --format md --out docs/corpus/corpus_report_<corpus_version>.md` renders a committed Markdown file containing metadata and counts only, never chunk text.
- **D-42:** Test helper (`testing/synthetic.py`).
  - `build_synthetic_index(out_root, *, corpus_dir=SYNTHETIC_CORPUS_DIR, embedder_key="fake:hash-v1", activate=False) -> SyntheticIndex(index_id, indexes_dir, knowledge_dir, knowledge_data_dir, build)`:
    1. copies the corpus into `out_root`;
    2. generates the PDF and DOCX raws from text specs (`make_minimal_pdf` using Helvetica/WinAnsi; `make_docx` with fixed zip timestamps);
    3. auto-pins with `method: repo` and `retrieved_at 2026-01-01T00:00:00Z`;
    4. builds with `environ={**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}`.

    It refuses a production `indexes_dir`. Phase 12's `build_synthetic_index(tmp, knowledge_src)` (12 D-43) and Phase 14's synthetic-index test must be thin wrappers that pass their own `corpus_dir`; neither re-implements the build.
  - `testing/index_corruptions.py` holds the D-39 failure matrix (`INDEX_CORRUPTION_CASES`, `apply_index_corruption`). It mutates only copies under the caller's tmp root and refuses a production `indexes_dir`.
  - **Corpus `synthetic_kb`** (all text starts "SYNTHETIC TEST TEXT — not medical guidance"; project-authored, never real excerpts):
    - `synthetic_html_guideline_a` (html generic, en; figure, references, navigation, table, excluded "Treatment" section, dose paragraph, injection paragraph, near-miss negatives);
    - `synthetic_jats_review_b` (label and title secs, xref, fig, back);
    - `synthetic_glossary_c` (json_api, 5 terms);
    - `synthetic_pdf_note_d` (en);
    - `synthetic_docx_vi_e` (vi, NFD text and zero-width characters, "liều 500 mg");
    - `synthetic_md_f` (markdown);
    - `kg/synthetic_kb.kg.yaml` (≈ 10 nodes, 12 edges, every relation, a 3-step `next_step` chain, EN/VI tone and hyphen alias variants). Its `task_labels` map `tcga_nsclc_luad_lusc: LUAD|LUSC` and `synthetic_task: synthetic_a|synthetic_b`, and the fixture registry's `labels` is `[LUAD, LUSC, synthetic_a, synthetic_b]`;
    - fixture review records.

### J. Tests, honesty, docs

- **D-43:** Test conventions.
  - Tests are flat files in `src/ai/tests/test_text_*.py` and `test_knowledge_*.py`; fixtures live in `src/ai/tests/fixtures/knowledge/`.
  - Import guards run in a clean subprocess, because `tests/conftest.py:16-23` imports the imaging modules.
  - **R-40:** every test builds `KnowledgeSettings` on tmp dirs. An autouse session guard in `src/ai/tests/conftest.py` fails if the real `data/knowledge/`, `data/indexes/rag/` or `knowledge/sources.lock.yaml` change during the session. `WSI_OLLAMA_HOST=http://127.0.0.1:9` is set except for `-m ollama` tests.
  - Network code is tested only with `httpx.MockTransport`.
  - **Version pins:** `fixtures/knowledge/version_pins.json` maps `TEXTNORM_VERSION`, `NORMALIZER_VERSION`, `DOSAGE_RULES_VERSION`, `QUARANTINE_RULES_VERSION`, `CHUNKER_VERSION`, `KG_COMPILER_VERSION` and `PAYLOAD_SCHEMA` to the sha256 of their defining source files (or of the JSON schema). A code change without a version bump fails (the 13 D-62 pattern).
  - **AST test:** `wsi_ai.knowledge.fetch` is imported only by `sources`/`cli`, never by `src/backend/app` or any other module.
- **D-44:** Honesty and ADRs.
  - A synthetic index has `manifest.synthetic: true` and a corpus report labelled `SYNTHETIC-TESTED`. A real index is labelled `REAL-VERIFIED (real pinned corpus, bge-m3 digest <12hex>)`. The KG is labelled per D-33.
  - **ADRs** take the next free numbers in `docs/DECISIONS.md`, skipping ADR-25 (Phase 14) and ADR-26..31 (Phase 4, 04 D-39):
    1. the `knowledge/` registry: governance, the lock file, guards and the fixture prefixes;
    2. normalisation: section rules, the three-layer dosage drop and quarantine;
    3. the chunker and payload, with the D-03 deviations;
    4. the curated evidence-quoted KG and its alias-collision compile;
    5. the immutable RAG index: two-level identity, the private staged validation before the atomic publish vs the strict public `open_verified_index`/`verify_index` (R-46), the single owner of the index exception classes, activation and the Ollama embedder pin. Phase 12's Qdrant ADR amends this one.

### Claude's Discretion
- Internal helper splits, log wording and CLI table formatting.
- The exact abbreviation list, and PDF paragraph heuristics beyond D-22.
- The per-source HTML selectors, set after the dry run.
- The synthetic corpus wording beyond the D-42 cases.
- The glossary term list beyond the seeds (≥ 40), and the explainer wording, kept consistent with the Phase 10 texts.
- `DRUG_LEXICON` membership (≥ 40 names).
- Whether `read_chunk` uses mmap.
- Grouping of test classes.

</decisions>

<plan_breakdown>
## Plan Breakdown

`REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"` (always quoted) and `PY="$REPO/src/backend/.venv/bin/python"`. The CLIs are CWD-independent (R-25). Pytest runs from `src/ai` per AGENTS.md.

### 11-01: `knowledge/` registry + text normalisation + pydantic validator + CI guards
- **Objective:** Build the torch-free foundation: R-31 normalisation, the core `wsi_ai.knowledge` modules, `sources/1.0` with the lock, the R-32 helpers, the guards, the glossary model, `sources validate|list`, and the curated `knowledge/` content.
- **Requirements:** KB-01 (I,S). It also provides the R-31 module (used by KG-01 and Phases 12/13) and R-32.
- **Files:**
  - Create:
    - `src/ai/wsi_ai/text/{__init__,normalize}.py`;
    - `src/ai/wsi_ai/knowledge/{__init__,errors,settings,canonical,ids,registry,guards,glossary,sources}.py`;
    - `knowledge/{README.md, sources.yaml, sources.lock.yaml, CHANGELOG.md}`, `knowledge/reviews/{_TEMPLATE.md, <22 ids>.md, approvals/README.md}`, `knowledge/glossary/nsclc_terms.en-vi.yaml` and `knowledge/firstparty/ai_output_explainer.{en,vi}.md`;
    - tests and `src/ai/tests/fixtures/knowledge/registries/*.yaml`.
  - Modify:
    - `src/ai/wsi_ai/runtime/paths.py` (**extend only**; 05-04 creates it, R-42): append `knowledge_dir`, `knowledge_data_dir` and `rag_indexes_dir` (D-05), plus, only if needed, the optional `environ` keyword on Phase 5's private resolver with its test in `src/ai/tests/test_runtime_paths.py`;
    - `src/ai/pyproject.toml` (D-04 core deps and marker);
    - `src/ai/wsi_ai/__init__.py` (the docstring list at `:3-12` gains `text` and `knowledge`);
    - `src/ai/tests/conftest.py` (D-43: the autouse R-40 real-data guard and the dead-port `WSI_OLLAMA_HOST`);
    - `src/backend/tests/test_paths_parity.py` (append the `KnowledgeSettings` row to 05-04's `PATH_CONSUMERS` table; 05 D-03, R-42).
- **Tasks:**
  0. **Interface audit.** Confirm that 05-04's `runtime/paths.py` (05 D-01: `PathConfigError`, `repo_root`, `data_root`, `jobs_dir`, `gpu_lock_path`), `runtime/filelock.py` (05 D-40) and `runtime/gpu_lease.py` (05 D-41) exist. If any is missing, 11-01 is **BLOCKED on 05-04** and nothing is created in its place (R-42). Also check `wsi_ai/privacy.py`, `wsi_ai/text/`, core httpx/pydantic, the `ollama` marker and the Phase 4 `.gitignore` block. Record the results in `11-01-SUMMARY.md`. *Verify:* each row reads "reuse (owner plan)", "create here (Phase 11-owned)" or "BLOCKED on <plan>"; no `runtime/*` row reads "create here".
  1. Dependencies and marker (D-04). *Verify:* `"$PY" -c "import pydantic, httpx"`; `pytest --markers | grep ollama`.
  2. `text/normalize.py` (D-07). *Verify:* `test_text_normalize.py`.
  3. `errors`, `settings`, the paths extension, `canonical`, `ids` (D-05, D-06, D-27). *Verify:* the settings, paths and ids tests; this plan's diff of `src/ai/wsi_ai/runtime/paths.py` only adds the three helpers (and at most the optional `environ` keyword), and Phase 5's `test_runtime_paths.py` stays green.
  4. `registry.py` (D-10–D-13). *Verify:* `test_knowledge_registry.py` (one fixture registry per V-rule).
  5. `guards.py` and `glossary.py` (D-14, D-16). *Verify:* the guard and glossary tests.
  6. `sources.py` `validate|list` with JSON output and exit codes. *Verify:* the CLI tests.
  7. Author the `knowledge/` content (D-09, D-15, D-16): 20 v1 entries drafted `proposed` (BYT `pending_acquisition`), 14+ excluded entries, 2 first-party entries, 22 review records (licence evidence from CORPUS §3; `dosage_scan_count: null`), gloss_v1 (≥ 40 terms), the EN/VI explainers, `CHANGELOG ## 2026.10.0` and the README. *Verify:* `sources validate` exits 0; the repo-content tests pass.
- **Tests** (file: test names; the key assertion is in parentheses):
  - `test_text_normalize.py`: `test_alias_key_contract_pairs` (parametrised over every D-07 pair); `test_tone_table_word_final_only` (`hoàng`, `ngoài`, `quý` unchanged); `test_nfd_equals_nfc_after_fold`; `test_strip_invisible_bidi_controls`; `test_stripped_key_only_vi_multisyllable`; `test_egfr_alk_ros1_not_merged`; `test_module_is_stdlib_only` (AST).
  - `test_knowledge_settings_paths.py`: `test_defaults_from_repo_root_not_cwd` (chdir to tmp; the paths are unchanged); `test_relative_env_rejected_path_config_error` (`knowledge`, `./k`, `../../knowledge` for each of `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR` → Phase 5's `PathConfigError`; the CLI maps it to exit 2 `path_relative`); `test_expanduser_then_absolute_accepted` (`~/x` accepted as `$HOME/x`); `test_paths_helpers_extend_phase5_module` (the three helpers live in `wsi_ai.runtime.paths`, use Phase 5's resolver, and no `data_dir` attribute exists); `test_knowledge_settings_match_paths_helpers` (unset and absolute values: `KnowledgeSettings` dirs equal the `paths.*` helpers from two CWDs); `test_unknown_wsi_kb_key_rejected`; `test_non_loopback_ollama_rejected`; `test_pinned_index_id_pattern`.
  - `test_knowledge_ids.py`: `test_chunk_id_golden` (a fixed input gives a pinned hex); `test_chunk_id_separator_no_collision` (`["A/B"]` ≠ `["A","B"]`); `test_dup_index_changes_id`; `test_doc_id_matches_corpus_formula`.
  - `test_knowledge_registry.py`: `test_rule[V1..V15]` (each invalid fixture yields exactly its code); `test_is_fixture_source_prefixes_and_flags` (covers `synthetic_`, `synthetic_fixture_x`, `evalfixture_`, item and metadata flags); `test_synthetic_switch_only_env_value_1` (`"true"`, `"yes"` → False); `test_lock_merged_into_entry`; `test_snapshot_entry_fields_cover_phase13_resolver` (every 13 D-45 field is derivable); `test_licence_class_max_table`.
  - `test_knowledge_guards.py`: `test_long_yaml_scalar_flagged`; `test_md_blockquote_over_300_flagged`; `test_md_prose_allowed`; `test_forbidden_file_types`; `test_firstparty_marker_required`; `test_review_subdirs_not_treated_as_source_records`.
  - `test_knowledge_glossary.py`: `test_schema_and_uniques`; `test_repo_glossary_min_40_nfc`.
  - `test_knowledge_repo_content.py`: `test_repo_registry_validates`; `test_v1_allowlist_ids_present` (the 20 CORPUS §4 ids); `test_excluded_entries_present_with_evidence`; `test_no_fixture_sources_in_production`; `test_every_active_has_review_record`; `test_labels_match_task_config` (skipped until `experiments/configs/tcga_nsclc_luad_lusc.yaml` exists; compares with `TaskConfig.label_mapping`, `task_config.py:53`).
  - `test_knowledge_import_guard.py::test_api_safe_modules_light` (subprocess): after importing the D-01 API-safe set, none of torch, numpy, httpx, qdrant_client, networkx, bs4, lxml or pypdf is in `sys.modules`.
- **Commands:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_text_normalize.py tests/test_knowledge_settings_paths.py tests/test_knowledge_ids.py tests/test_knowledge_registry.py tests/test_knowledge_guards.py tests/test_knowledge_glossary.py tests/test_knowledge_repo_content.py tests/test_knowledge_import_guard.py`
  - `"$PY" -m wsi_ai.knowledge.sources validate`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_paths_parity.py`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
- **Done when:** `validate` exits 0 on the real `knowledge/`; the `KnowledgeSettings` parity cells pass; the contract pairs pass; the API-safe import guard passes; the full wsi_ai suite is green.
- **Wave:** 1. **depends_on:** **Phase 5 05-04 (hard, R-42: the paths module this plan extends, plus `filelock` and `gpu_lease`)**; Phase 4 04-01 (the data boundary; required before 11-02 writes data; 11-01 writes none).

### 11-02: Fetch/pin/check/diff CLI + normalisers (HTML, JATS, glossary JSON, PDF/DOCX, MD) + section rules + dosage drop
- **Objective:** Build the acquisition tooling and every normaliser with rules, dosage and quarantine. Then acquire, pin and normalise the real corpus (R).
- **Requirements:** KB-02 (I,S,R), KB-03 (I,S,R).
- **Files:**
  - Create:
    - `src/ai/wsi_ai/knowledge/{fetch,dosage,quarantine,cli}.py`;
    - `normalizers/{__init__,model,sections,html,jats,glossary_json,pdf,docx,markdown,run}.py`;
    - `testing/{__init__,synthetic}.py` (the corpus copy and generators only; the build comes in 11-04) and `testing/corpus/**`.
  - Extend `sources.py` (`fetch|pin|check|diff|verify`).
  - Modify `src/ai/pyproject.toml` (`rag-build`, package data).
  - Update `knowledge/sources.yaml` (selectors and rules after the dry runs, statuses), `knowledge/sources.lock.yaml` and the reviews (`dosage_scan_count`).
- **Tasks:**
  1. **[USER approve]** `"$PY" -m pip install -e "$REPO/src/ai[ml,dev,rag-build]"`. *Verify:* `"$PY" -c "import bs4, lxml, pypdf"`.
  2. `fetch.py` (D-18) plus the gitignore guard. *Verify:* `test_knowledge_fetch.py`.
  3. `pin`, `verify`, `check` and `diff` with the lock writer (D-11, D-19, D-20). *Verify:* `test_knowledge_pin_verify.py`.
  4. `normalizers/model.py` and `sections.py` (D-21, D-23). *Verify:* `test_knowledge_sections.py`.
  5. The six format normalisers plus the synthetic corpus and generators (D-22, D-42). *Verify:* the normaliser tests.
  6. `dosage.py`, `quarantine.py` and `exclusions.json` (D-24, D-25). *Verify:* `test_knowledge_dosage_quarantine.py`.
  7. `cli.py normalize [--source-id X | --all-active] [--dry-run]`. *Verify:* the CLI tests.
  8. **R: automated sources.** `"$PY" -m wsi_ai.knowledge.sources fetch --all-auto` covers the NCI HTML ×5, the dictionary API, PMC ×6 and NHS ×2 (falling back to manual on a 403). **[USER checkpoint]** The student confirms the fetch summary; then `pin --from-staging <ts> --pinned-by <student>` for each. *Verify:* `sources verify` exits 0.
  9. **R: manual sources [USER]:** CDC ×3, StatPearls ×2, NHS if blocked, and BYT after the Q-D decision, each via `pin --manual …` (see User Actions). The first-party files use `pin --from-repo`. *Verify:* `sources verify`.
  10. **R: normalise.** For every pinned source run `normalize --source-id X --dry-run`, then set `html.main_selector` and `drop_selectors` and adjust the section rules until there are 0 unknown headings and 0 unmatched includes. Record the `dosage_scan_count` in the review. **[USER]** The student approves; the supervisor second approvals are recorded; the statuses become `active`. Then run `normalize --all-active`. *Verify:* exit 0; the `exclusions.json` counts are listed in `11-02-SUMMARY.md`.
- **Tests** (file: test names; the key assertion is in parentheses):
  - `test_knowledge_fetch.py`: `test_http_fetch_to_staging_with_fetch_json`; `test_efetch_params_rate_and_jats_checks` (the MockTransport records ≥ 0.34 s spacing via an injected clock); `test_efetch_missing_license_rejected`; `test_glossary_api_backoff_and_bundle_sorted`; `test_size_cap_and_content_type`; `test_refuses_when_data_not_gitignored`; `test_ncbi_email_never_persisted`; `test_fetch_only_reachable_from_cli` (AST).
  - `test_knowledge_pin_verify.py`: `test_pin_promotes_staging_and_writes_lock_sorted`; `test_pin_file_library_equals_cli`; `test_manual_pin_requires_acquired_by_and_date`; `test_raw_version_conflict`; `test_verify_detects_sha_mismatch`; `test_verify_readonly_raw_dirs_no_writes_no_network` (R-51: raw tree and knowledge dir chmod read-only, `--raw-dir` pointing at them; `sources validate` and `sources verify` exit 0, the lock and the raw/staging trees are byte- and mtime-identical afterwards, and a socket guard that fails on any non-loopback connect records no attempt); `test_verify_raw_dir_first_match_wins`; `test_check_conditional_get_unchanged_304`; `test_check_retraction_flag` (recorded Europe PMC JSON); `test_diff_reports_headings_and_dosage_delta`; `test_lock_host_rules_http_efetch_api` (V12).
  - `test_knowledge_sections.py`: `test_path_covers_descendants`; `test_self_only`; `test_most_specific_wins`; `test_tie_goes_to_exclude`; `test_unknown_heading_fails`; `test_unmatched_include_fails`.
  - `test_knowledge_normalizers.py`: `test_html_profile_drops_figures_refs_nav`; `test_html_table_rows_header_value`; `test_html_citation_markers_removed`; `test_jats_label_title_heading`; `test_jats_license_mismatch_fails`; `test_glossary_one_block_per_term`; `test_pdf_headers_footers_removed_and_heading_rules`; `test_docx_heading_styles_vi_nfc`; `test_markdown_firstparty_marker_dropped`; `test_offsets_exact` (`full_text[char_start:char_end] == block.text`); `test_doc_reuse_on_same_fingerprint`.
  - `test_knowledge_dosage_quarantine.py`: `test_dose_positive[<example>]` and `test_dose_negative[<example>]` (the D-24 lists); `test_drug_list_three_hits`; `test_injection_patterns_en_vi`; `test_role_tag_mid_block_quarantined` ("… . SYSTEM: …"); `test_medical_text_not_quarantined`; `test_exclusions_json_counts_no_full_text`.
  - `test_knowledge_sources_cli.py`: `test_exit_codes_and_json_shape`; `test_paths_printed_absolute`; `test_relative_dir_flags_resolve_against_repo_root` (from a tmp CWD, `--raw-dir data/x` resolves to `<repo>/data/x`, never `<cwd>/data/x`); `test_relative_env_exit_2_path_relative`.
  - `src/backend/tests/test_paths_parity.py` (05 D-03; **extended, never forked**): 11-01 appends a `KnowledgeSettings` row to its `PATH_CONSUMERS` table for `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR` and `WSI_INDEXES_DIR` (R-42: {unset, absolute, relative} × the two CWDs; unset and absolute agree with the `paths.*` helpers, relative is refused with `PathConfigError` in every cell, and the single-`gpu.lock` final assertion still holds). The row imports `wsi_ai.knowledge.settings`, which is API-safe.
- **Commands:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q -rs tests/test_knowledge_fetch.py tests/test_knowledge_pin_verify.py tests/test_knowledge_sections.py tests/test_knowledge_normalizers.py tests/test_knowledge_dosage_quarantine.py tests/test_knowledge_sources_cli.py` (0 skips)
  - `"$PY" -m wsi_ai.knowledge.sources verify`
  - `"$PY" -m wsi_ai.knowledge.cli normalize --all-active`
- **Done when:**
  - I+S: every listed test is green with 0 skips.
  - R: every obtainable source is pinned and verified and normalises with 0 unknown headings; the review records carry dosage counts; the statuses are set. Anything blocked by the user (BYT Q-D, the StatPearls decision) is listed as BLOCKED, and later plans proceed on the pinned subset.
- **Wave:** 2. **depends_on:** 11-01; Phase 4 04-01 (**hard**: `/data/*` ignored before any fetch).

### 11-03: Sectioned chunker + payload schema + KG schema/compile + curated KG v1
- **Objective:** Build the deterministic chunking and payload, then the KG validation, quote resolution and compile. Curate and review KG v1 on the real normalised corpus.
- **Requirements:** KB-04 (I,S), KG-01 (I,S), KG-02 (R).
- **Files:**
  - Create `src/ai/wsi_ai/knowledge/{payload,chunking,quotes,kg}.py`, `testing/corpus/knowledge/kg/synthetic_kb.kg.yaml`, `knowledge/kg/nsclc_luad_lusc.kg.yaml` and the tests.
  - Extend `cli.py` (`kg validate|find-quote`).
- **Tasks:**
  1. `payload.py` (D-28). *Verify:* the payload tests.
  2. `chunking.py` (D-26, D-29). *Verify:* the chunking tests.
  3. `quotes.py` (D-32 step 2). *Verify:* the quote tests.
  4. `kg.py`: models, validation, alias checks and compile (D-30–D-32). *Verify:* the KG tests.
  5. The CLI `kg` group. *Verify:* the CLI subprocess tests.
  6. **R: draft KG v1** from `data/knowledge/normalized` (D-33): NCIt codes verified through EVS, glossary VI names, `kg find-quote` for every quote. *Verify:* `kg validate --resolve --v1-size --allow-proposed` exits 0.
  7. **[USER checkpoint]** The student reviews every edge and alias; the executor applies the decisions. *Verify:* `kg validate --resolve --v1-size` exits 0 with every edge `active`.
- **Tests** (file: test names; the key assertion is in parentheses):
  - `test_knowledge_payload.py`: `test_extra_forbidden`; `test_contains_dosage_literal_false`; `test_hashes_and_chunk_id_recompute`; `test_first_party_flag_consistency`; `test_fixture_prefix_forces_synthetic_flag`; `test_topics_superset_of_phase12_templates` (the 12 D-15 topic lists ⊆ `TOPICS`); `test_json_schema_snapshot`.
  - `test_knowledge_chunking.py`: `test_never_crosses_section`; `test_max_never_exceeded`; `test_tail_merge_below_min`; `test_overlap_bounds_same_section_only`; `test_tables_and_terms_standalone`; `test_short_sibling_merge_parent_path`; `test_root_level_short_stays_undersized`; `test_text_equals_full_text_span` (contiguous spans); `test_deterministic_across_processes`; `test_token_estimate_factors`.
  - `test_knowledge_quotes.py`: `test_exactly_once`; `test_ambiguous_twice`; `test_unresolved_hint_in_excluded_block`; `test_whitespace_and_nfd_insensitive`.
  - `test_knowledge_kg.py`: `test_rule[domain_range|dup_id|edge_id_format|self_loop|dup_triple|orphan|next_step_cycle|task_label_mapping|unreviewed_active]`; `test_alias_collision_per_language`, `test_alias_collision_cross_language`, `test_alias_collision_stripped_key` (each loads its two-node fixture from `fixtures/knowledge/alias_collisions/` (D-08) and asserts `alias_collision` from both `validate_kg` and `compile_kg`; the PD-L1/PDL1 case is the per-language fixture, as in 12 D-12's acceptance test); `test_ambiguous_ok_field_rejected` (R-48: a node carrying `ambiguous_ok` fails schema validation with `kg_invalid`; a repo-wide grep for `ambiguous_ok` under `src/ai/wsi_ai` and `knowledge/` is empty); `test_evidence_source_rules` (not `quote_in_repo`, `display_allowed:false`, first-party and non-active are all rejected); `test_compile_maps_chunk_ids_full_and_partial`; `test_retired_edges_kept_without_evidence`; `test_proposed_edges_never_compiled`; `test_kg_version_ignores_yaml_formatting`; `test_compile_byte_identical_twice`; `test_v1_size_gate`; `test_alias_keys_in_kg_json_equal_alias_key`.
  - `test_knowledge_kg_repo.py`: `test_repo_kg_schema_valid` (no data needed); `test_repo_kg_resolves_on_real_corpus` (skipped without `data/knowledge/normalized`; the R evidence is the CLI run).
- **Commands:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_knowledge_payload.py tests/test_knowledge_chunking.py tests/test_knowledge_quotes.py tests/test_knowledge_kg.py tests/test_knowledge_kg_repo.py`
  - `"$PY" -m wsi_ai.knowledge.cli kg validate --resolve --v1-size`
- **Done when:** the synthetic suite is green, and KG v1 passes `--resolve --v1-size` (or an accepted shortfall is recorded per D-33) with every edge student-reviewed.
- **Wave:** 3. **depends_on:** 11-02 (NormalizedDoc, the normalisers and the real normalised corpus); 11-01.

### 11-04: Embedders (Ollama bge-m3, fake) + index store (identity, atomic publish, verify, activate, prune) + audits + real build
- **Objective:** Build the embedders, identities, readers, the writer and `open_verified_index`, the builder, audits, activation, prune, the report and the index CLI. Then build, verify, activate and report the real index. Finish with the docs and ADRs.
- **Requirements:** KB-05 (I,S,R), KB-06 (R). It closes SC-2..SC-4.
- **Files:**
  - Create `src/ai/wsi_ai/knowledge/{embedders,identity,index_files,index_store,_index_checks,index_build,audits,report,index_refs}.py` and `testing/index_corruptions.py`.
  - Extend `testing/synthetic.py` (`build_synthetic_index`) and `cli.py` (the `index` group, including the `search` stub).
  - Reuse, never create, 05-04's `src/ai/wsi_ai/runtime/filelock.py` (`FileLock`, `LockBusyError`; 05 D-40) for the index and activation locks and the prune probes. Phase 11 creates no `runtime/locks.py` and no other `runtime/*` module (R-42).
  - Tests, `src/ai/tests/fixtures/knowledge/version_pins.json`, `docs/corpus/corpus_report_<corpus_version>.md`, `docs/phase11-report.md` (VI) and the docs/ADRs.
- **Tasks:**
  0. Copy the full bge-m3 digest from ADR-30 or `experiments/benchmarks/embedder_runtime.json` into `EMBEDDER_SPECS`. If it is absent, R is BLOCKED (Phase 4). *Verify:* `test_embedder_specs_full_digest`.
  1. `embedders.py` (D-34). *Verify:* the embedder tests.
  2. `identity.py` and `index_files.py` (D-35, D-36, D-39 readers). *Verify:* the identity and reader tests.
  3. `_index_checks.py` (the shared check functions and the private `verify_staged_index`), then `index_store.py`: the writer, `open_verified_index` and `verify_index` on top of them (D-39), and `testing/index_corruptions.py`. *Verify:* the open tests, including the failure matrix.
  4. `index_build.py` and `audits.py` (D-37, D-38): staged validation before the `completed` manifest and the atomic publish, then the post-publish public check. *Verify:* the build tests, including the kill test and the crash-injection test.
  5. `activate`, `prune`, `index_refs` and `report` (D-40, D-41). *Verify:* the activation, prune and report tests.
  6. The CLI `index` group and the `search` stub; the version pins. *Verify:* the CLI tests and `test_knowledge_version_pins.py`.
  7. **R [USER: machine idle, no GPU job]:**
     - `index build --embedder ollama:bge-m3:567m --device gpu` (or `--device cpu`; the lease is taken either way, D-37);
     - `index verify --index-id <idx> --audits --reembed`;
     - `index activate --index-id <idx> --note "corpus 2026.10.0 v1"`;
     - `index report --index-id <idx> --format md --out docs/corpus/corpus_report_2026.10.0.md`;
     - the live tests.

     *Verify:* the audits are all 0 or 1.0, and `active.json` names the index.
  8. **SC-3 on real data:**
     - Rerun `index build` and expect `already_built` with the same `idx_`.
     - Copy `knowledge/` to an absolute scratch dir (outside the repo, so git stays clean) and change one KG qualifier there. Run `WSI_KNOWLEDGE_DIR=<scratch> "$PY" -m wsi_ai.knowledge.cli index build` against the real indexes dir, and expect a new `idx_` with `vectors_reused_from: <active idx>` and `embed_calls: 0`.
     - Never activate the scratch index; remove it with `index prune --apply`.

     *Verify:* both summary JSONs are recorded in `11-04-SUMMARY.md`.
  9. **Docs and ADRs:**
     - `docs/ARCHITECTURE.md` (the AI package table at `:55-82` and on-disk artifacts at `:142-154`);
     - `docs/DEV_GUIDE.md` (configuration at `:63-81`, testing at `:83-100`, the knowledge CLIs and the manual acquisition procedure);
     - `docs/TODO.md`, `AGENTS.md` (repo map, counts, "fetch never at runtime"), `docs/phase11-report.md`, and the D-44 ADRs.

     *Verify:* the doc grep checks in the Exit Checklist.
- **Tests** (file: test names; the key assertion is in parentheses):
  - `test_knowledge_embedders.py`: `test_embed_body_truncate_false_and_options`; `test_verify_digest_prefix_stripped`; `test_digest_mismatch_and_missing`; `test_unreachable_llm_unavailable`; `test_queries_single_request`; `test_bad_dim_nonfinite_norm_rejected`; `test_never_calls_pull_chat_generate`; `test_fake_deterministic_across_processes`; `test_fake_verify_requires_switch`; `test_embedder_specs_full_digest`.
  - `test_knowledge_identity.py`: `test_vectors_id_golden`; `test_kg_change_new_index_same_vectors`; `test_metadata_change_same_vectors` (an attribution edit); `test_query_template_change_same_vectors_new_index`; `test_runtime_fields_not_in_identity`.
  - `test_knowledge_index_build.py`: `test_build_synthetic_all_files_and_audits`; `test_rebuild_noop_same_idx`; `test_two_roots_byte_identical_files`; `test_kg_only_change_reuses_vectors_zero_embed_calls`; `test_kill_mid_embed_leaves_only_tmp` (a subprocess with a slow embedder and SIGKILL; afterwards only `.tmp-*`/`.lock-*` remain, and a new build succeeds); `test_lock_busy_exit_4`; `test_index_exists_invalid_refused`; `test_dose_fixture_zero_dose_chunks`; `test_fixture_sources_need_switch`; `test_fixture_source_fully_quarantined_warns`; `test_proposed_edges_excluded_with_warning`; `test_audit_failure_removes_tmp`; `test_registry_override_raw_dirs_normalized_dir` (the Phase 17 parameters; never activates); `test_no_paths_in_index_files` (uses `wsi_ai.privacy` `PATH_LIKE` when present, R-28, else an anchored local regex).
    - **R-46 staging (XR-06):** `test_staged_verify_runs_before_completed_and_publish` (spies record the order: files written with `status: verifying` → `verify_staged_index` → audits → `completed` manifest → rename → public `verify_index`; the public opener is never called on the tmp dir); `test_crash_before_publish_never_exposes_completed_index[files_written|staged_verified|audits_passed|completed_written]` (a subprocess whose `_publish_checkpoint` SIGKILLs at that stage; afterwards `list_indexes` is empty, `open_verified_index(index_id)` raises `index_missing`, `verify_index(<the .tmp dir>)` reports `index_missing` / `not_a_published_index` even when its manifest already says `completed`, `read_active_index` is unchanged, and a rebuild publishes the same `idx_`); `test_publicly_readable_only_after_rename` (a valid build passes staging, and `open_verified_index` fails before the rename and succeeds after it); `test_staged_verify_failure_removes_tmp_exit_3` (a planted row tamper gives `staged_verify_failed:index_corrupt`, exit 3, and nothing is published); `test_staged_validator_is_private` (AST: only `index_build` imports `verify_staged_index`; it is not reachable from `wsi_ai.knowledge.index_store`, `wsi_ai.knowledge` or any consumer package).
    - **R-51 reproduction (XR-13):** `test_offline_clean_clone_rebuild_readonly_raw` (copy the synthetic `knowledge/` to a "clone" dir, chmod the raw tree and the clone read-only, build with `raw_dirs=(<ro raw>,)`, a temp `normalized_dir` and a temp `indexes_dir` under a socket guard that fails on any non-loopback connect; the `idx_` equals the reference build's, the raw tree and the clone's lock are byte- and mtime-identical afterwards, nothing is written outside the two temp dirs, and `active.json` exists only after an explicit `activate` inside the temp `indexes_dir`); `test_build_never_imports_fetch` (subprocess: after a build, `wsi_ai.knowledge.fetch` is not in `sys.modules`).
  - `test_knowledge_index_open.py`: `test_resolution_order_explicit_pin_active`; `test_no_fallback_to_other_index`; `test_failure_matrix[<case_id>]` (XR-10: every `INDEX_CORRUPTION_CASES` row, run through both `open_verified_index` and `verify_index`, yields the expected class **object** from `wsi_ai.knowledge.errors`, its `.reason` and its `error_code`; `test_every_corruption_case_exercised` fails if a check in D-39 has no case); `test_public_reader_rejects_tmp_and_verifying` (a `.tmp-idx_*-*` dir and a pattern-named dir whose manifest says `verifying` are refused by `open_verified_index`, `verify_index`, `read_index_manifest`, `list_indexes` and `index activate`); `test_staged_and_public_share_check_functions` (checks 3–10 are the same function objects in the same order in both paths, and a planted corruption gives the same reason from `verify_staged_index` as from the public opener after a forced publish); `test_open_verified_index_signature_pinned` (`inspect.signature` equals D-39); `test_exception_classes_defined_once` (AST over `src/ai/wsi_ai` and `src/backend/app`: only `wsi_ai.knowledge.errors` defines `IndexUnavailableError`, `IndexIncompatibleError` and `EmbedderUnavailableError`); `test_returns_readonly_vectors_and_row_hashes`; `test_verify_index_collects_all_errors`; `test_read_chunk_lru_and_missing`; `test_read_index_manifest_no_hashing`.
  - `test_knowledge_index_activate_prune.py`: `test_activate_writes_active_json_atomic`; `test_activate_refuses_fixture_in_production_dir`; `test_activate_refuses_evalfixture_everywhere`; `test_synthetic_activation_tmp_dir_with_switch`; `test_prune_dry_run_default`; `test_prune_protects_active_pinned_keep_external`; `test_clean_tmp_skips_held_lock`.
  - `test_knowledge_audits_report.py`: `test_each_audit_detects_planted_error[dosage|instruction|registry|coverage|span|kg|reembed]`; `test_report_counts_en_vi_share_and_reasons`; `test_report_md_has_no_chunk_text`.
  - `test_knowledge_index_cli.py`: `test_build_verify_activate_list_prune_report_exit_codes`; `test_build_dir_flags_resolve_against_repo_root` (`--raw-dir`, `--normalized-dir`, `--indexes-dir`, `--knowledge-dir`; relative values resolve against `repo_root()` from any CWD); `test_search_stub_retrieval_unavailable`; `test_search_stub_forwards`.
  - `test_knowledge_version_pins.py::test_versions_pinned_to_sources`.
  - `test_knowledge_live_ollama.py` (`-m ollama`): `test_bge_m3_digest_matches_pin`; `test_single_vs_batch_cosine_ge_0_999`; `test_active_index_opens_with_pinned_embedder` (skipped without `active.json`).
- **Commands:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_knowledge_*.py tests/test_text_normalize.py`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q -m ollama tests/test_knowledge_live_ollama.py`
  - `"$PY" -m wsi_ai.knowledge.cli index build --embedder ollama:bge-m3:567m --device gpu`
  - `"$PY" -m wsi_ai.knowledge.cli index verify --index-id idx_<hex> --audits --reembed`
  - `"$PY" -m wsi_ai.knowledge.cli index activate --index-id idx_<hex> --note "corpus 2026.10.0 v1"`
  - `"$PY" -m wsi_ai.knowledge.cli index report --index-id idx_<hex> --format md --out "$REPO/docs/corpus/corpus_report_2026.10.0.md"`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`, `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`, `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests`
- **Done when:** the synthetic suite is green, and the real `idx_` is active with `dosage_chunks 0`, `registry_errors 0`, `kg_resolution.rate 1.0`, `reembed.min_cosine ≥ 0.999`, `instruction_like_chunks 0` and `coverage_gaps 0`. The SC-3 evidence is recorded, the corpus report is committed, and the docs and ADRs are merged. The backend count is unchanged by 11-04 (only 11-01 adds backend cases: the `KnowledgeSettings` parity row).
- **Wave:** 4. **depends_on:** 11-03, 11-02, 11-01; Phase 4 04-03 (**hard for R**: the full bge-m3 digest in ADR-30); Phase 5 05-04 (**hard**, already required by 11-01: `GpuLease`, `unload_ollama_models`, `FileLock`).

</plan_breakdown>

<specifics>
## Specific Ideas

- **What the paper specifies and we reproduce** (PAPER.md §5, pp. 13–14):
  - An "allowlisted curated clinical corpus": the registry, licence audit and denylist (D-10–D-16).
  - The payload schema "source identifier, publication year, document section, guideline context, citation trace or document ID": `source_id`, `publication_year`, `section`, `guideline_context`, `doc_id`/`citation` (D-28).
  - "Metadata validation/filtering before indexing": the V-rules, section rules, dosage drop, quarantine and post-build audits.
- **Paper gaps we fill (P7):** the paper names a KG but does not specify one. Ours is `kg-schema/1.0`, curated, with every edge quote-backed and compiler-verified (R-14). It is used for expansion, routing and backed facts only (Phase 12).
- **Beyond the paper, documented:**
  - two-level immutable index identity with activation, instead of an unspecified Qdrant deployment;
  - three-layer dosage removal, audited to 0;
  - the instruction-like quarantine;
  - licence-aware display flags (`display_allowed`, `display_translation`);
  - an EN/VI alias normaliser shared by every phase (R-31).
- **Reference values:**
  - Corpus: 20 documents, ≈ 72k tokens, ≈ 260–290 chunks including ≈ 50 terms, ≈ 6 MB raw (E, CORPUS §4).
  - Language mix: EN ≈ 90%, VI ≈ 10% only if BYT is accepted. Otherwise the VI share is the first-party explainer alone, which is not clinical evidence, and it is reported as such.
  - PDQ HP: 152 dose mentions (CORPUS §3.1). Every one must be dropped: 0 dose-bearing chunks.
  - bge-m3: 1024-d, MIT, 1.2 GB, digest prefix `790764642607`. Building ≈ 290 single-item embeds takes about 1 min on GPU or 3–10 min on CPU (E; SPK-02 measures).
  - NCIt 26.08e codes: C2926 (NSCLC), C3512 (LUAD), C3493 (LUSC), verified 2026-09-28. The others are verified during curation.
  - The PDQ citation template is 277 characters, within the 300-character guard. `{url}` gives more margin.
- **Governance flow:** propose → review record → student approval → (supervisor second approval) → pin → dry-run normalise → `active` → build → verify → activate. Revocation (`status: revoked`) takes effect at query time without a rebuild (Phase 12 check 1).

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-03, R-04, R-12, R-13, R-14, R-17, R-23, R-25, R-31 (owner), R-32 (owner), R-33, R-37, R-40; the contract reconciliation R-42 (paths; consumer), R-46 (index verification; owner), R-48 (no alias exceptions; owner), R-51 (offline corpus reproduction; owner); Q-C, Q-D, Q-F.
- `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md`, `findings.json` (XR-04, XR-06, XR-08, XR-10, XR-13, XR-14) and `.planning/phases/11-knowledge-base-corpus-kg/11-REVIEWS.md`.
- `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md` D-01 (the paths API and env policy that 11-01 extends), D-03 (backend parity test), D-40 (`FileLock`), D-41 (`GpuLease`).
- `.planning/ROADMAP.md` § Phase 11 (goal, success criteria SC-1..4, plans 11-01..04, user actions) and § Progress (Track B).
- `.planning/REQUIREMENTS.md` § KB (KB-01..06) and § KG (KG-01, KG-02); RET-01..05 and EVR-01/04 (consumers).
- `.planning/PROJECT.md` § Constraints (licensing, data governance, honesty); `AGENTS.md`; `CLAUDE.md`.

### Corpus and governance
- `.planning/research/CORPUS.md`: the whole file. §0 bottom line, §2 reuse rules and the licence table, §3 per-source assessment (section include/exclude lists), §4 the 20-document allowlist, §5 the registry schema, examples and first-party, §6 governance (approvals, versioning, re-fetch, git policy, dosage layers, attribution), §7 risks, §8 open questions, §9 UNVERIFIED items.

### Retrieval-side specification
- `.planning/research/RETRIEVAL.md`: §4 (embedder, Ollama `/api/embed`, digest pin, `truncate:false`, consistency check), §6 (registry sketch, normalisation, chunker, `chunk-payload/1.0`, intent topics), §8.1–8.4 (KG types, relations, storage, compile, linking normalisation), §9.1 (index-open checks), §9.2 (the consumer's per-hit checks), §10 (identity, layout, commands, `WSI_RAG_INDEX_ID`), §11–12.
- `.planning/research/EVALUATION.md` §4.6 (index–registry audit), §4.7 (KG validity, reproducible graph sha), §8 (acceptance: zero audit errors) and § "Phase: Knowledge base and KG" recommendations.
- `.planning/research/GENERATION-SAFETY.md` §6.7 (glossary seeds) and §9.3 (quarantine at index time).
- `.planning/research/PAPER.md` §5 and §8 (P7).
- `.planning/research/CODEBASE-INTEGRATION.md` F12 and §4 (superseded layout; see D-03).

### Consumer contexts (names in D-02 win; conflicts reported to the orchestrator)
- `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md` (revised 2026-09-29): D-03, D-05, D-06, D-08, D-10, D-12, D-15, D-20–D-23, D-26, D-35, D-40, D-43, D-46; and `12-REVIEW-ISSUES.json`.
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`: D-04 (the `ollama` marker text), D-08, D-16, D-18, D-24, D-32, D-45, D-58; and `13-REVIEW-ISSUES.json`.
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md`: D-03 (`EvidenceItem` attribution fields) and D-69 (`knowledge/reviews/language/`).
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: D-01, D-02, D-03, D-15, D-17, D-18, D-23, D-25, D-30, D-31; and `14-REVIEW-ISSUES.json`.
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md`: D-11, D-13, D-14, D-20, D-35, D-36, D-41–D-43; and `17-REVIEW-ISSUES.json`.
- `.planning/phases/04-feasibility-spikes-repo-hygiene/04-CONTEXT.md`: D-01–D-04 (the data boundary and benchmark JSON policy), D-28 (SPK-02, bge-m3 digest), D-39 (ADR-26..31; ADR-30 is a draft until the user accepts it).
- `.planning/phases/18-hardening-packaging-final-documentation/18-CONTEXT.md` D-24 (R05/R06 reproduction per R-51, using the D-02 row 18 commands), D-16 (tmp cleanup naming).

### Code and conventions
- `.planning/codebase/CONVENTIONS.md`, `.planning/codebase/TESTING.md`.
- `docs/DECISIONS.md` ADR-17, ADR-19, ADR-21, ADR-22, ADR-24; `docs/ARCHITECTURE.md` § AI package and § On-disk artifacts; `docs/DEV_GUIDE.md` § Configuration and § Testing.

### Produced by earlier phases (read when present)
- Phase 4: `docs/DECISIONS.md` ADR-26 (data boundary) and ADR-30 (bge-m3 digest); `experiments/benchmarks/embedder_runtime.json`; `src/backend/tests/test_repo_hygiene.py`.
- Phase 5: `src/ai/wsi_ai/runtime/{paths,filelock,gpu_lease}.py` (05-04; hard prerequisite of 11-01).
- Phase 6: `experiments/configs/tcga_nsclc_luad_lusc.yaml` (`task_id`, `label_mapping`); `src/ai/wsi_ai/privacy.py`.

</canonical_refs>

<code_context>
## Existing Code Insights (verified 2026-09-29)

### Reusable assets
- **`src/ai/wsi_ai/features/feature_store.py`:**
  - `:66-105`: `FeatureCacheIdentity`. `feature_id()` at `:82-84` is sha256 of `json.dumps(to_dict(), sort_keys=True)` truncated to 16 characters. It is the template for `RagVectorsIdentity` and `RagIndexIdentity`.
  - `:54-55`: `FEATURE_ID_PATTERN` and `STATUS_COMPLETED`, the pattern-constant style.
  - `:152-166`: `summary()`, which returns JSON-safe metadata with no paths.
  - `:169-212`: `open_feature_cache`, whose check order is the model for D-39: pattern (`:180`), files (`:184`), `status` (`:187`), name equals ID (`:189`), identity recompute (`:193`).
  - `:215-234`: `find_feature_cache`, which returns None and never a partial cache.
  - `:237-253`: `list_feature_caches` (completed only, newest first), the model for `list_indexes`.
  - `:259-296`: `_FileLock`. It uses a non-blocking `fcntl.flock(LOCK_EX|LOCK_NB)` at `:280`, an `O_EXCL` fallback at `:271-277`, and releases by closing the fd at `:288-296`. 05-04 moves this code into `runtime/filelock.py` (05 D-40); D-37 locks and prune probes reuse that `FileLock`.
  - `:299-452`: `FeatureCacheWriter`:
    - `:330`: tmp dir `.tmp-{id}-{8hex}`;
    - `:331`: lock `.lock-{id}`;
    - `:403-440`: `commit` writes the completed manifest last (`:431`), publishes (`:432`), releases the lock (`:434`), then re-opens and validates;
    - `:442-452`: `abort` removes the tmp dir.
- **`src/ai/wsi_ai/imaging/patch_manifest.py`:**
  - `:149-157`: `atomic_publish_dir`. It **replaces** an existing final dir (old → `.{name}.old-*`), so indexes do not use it: published indexes are never overwritten, and D-37 does a no-overwrite `os.replace` under the lock.
  - `:94`: tmp naming `.{name}.tmp-{8hex}`; `:142-145`: publish, with the tmp dir removed on any failure.
  - The module imports numpy and the imaging config at `:33-47`, which is one more reason not to import it from `wsi_ai.knowledge`.
- **`src/ai/wsi_ai/tasks/task_config.py:50-77`:** `TaskConfig.label_mapping` (`:53`) and the ordered class names (`:77`), used for the labels cross-check.

### Established patterns
- **IDs, never paths**, in outputs (AGENTS.md). The manifest, sources, chunks and report are scanned for local paths.
- **Deterministic hash identities with explicit version strings** (ADR-19/24). Runtime choices are recorded outside the identity.
- **Flat tests under `src/ai/tests/`.** `conftest.py:16-23` imports imaging modules at import time, so import guards use a subprocess. `REPO_ROOT = Path(__file__).resolve().parents[3]` at `:25` is the test-side repo-root pattern (R-25).
- **Backend settings:** `WSI_` prefix with `extra="ignore"` (`src/backend/app/core/config.py:15-26`). The library settings (D-05) are strict instead.
- **`src/ai/pyproject.toml`:** core deps at `:11-19` (no pydantic or httpx yet: `wsi_ai` currently imports neither), extras at `:21-31` (`ml`, `dev`), packages at `:33-35`, pytest at `:37-39` (no markers). The venv has pydantic 2.13.5, httpx 0.28.1, numpy 2.5.3 and PyYAML 6.0.3; bs4, lxml, pypdf and qdrant_client are **missing** (checked 2026-09-29).
- **`src/ai/wsi_ai/runtime/`** contains only `device.py` today. 05-04 creates `paths.py`, `filelock.py`, `gpu_lease.py` and `gpu_session.py` before 11-01 runs; Phase 11 extends `paths.py` and reuses the others (D-05, R-42).
- **Backend `Settings`** (`src/backend/app/core/config.py:30`) keep their CWD-relative defaults for compatibility (R-42); Phase 11 does not touch them. The Phase 14 knowledge and index settings take their defaults from the D-05 helpers and reject relative values.

### Integration points
- **`.gitignore:224-234`** ignores only `data/raw/*`, `processed/`, `cache/`, `models/` and `jobs/`, and `:17` has an unanchored `lib/`. Phase 4 D-01 replaces this with `/data/*`. Until then `data/knowledge/` and `data/indexes/` would be committed, hence the D-18 runtime guard and the 11-02 hard dependency. `git ls-files` lists no `knowledge/` path today.
- **`src/ai/wsi_ai/__init__.py:3-12`:** the subpackage docstring list, with the "does not import PyTorch" statement at `:14-16`. Add `text` and `knowledge`.
- **`src/backend/tests/test_analysis_api.py:178-196`:** the API import guard. Phase 11 does not change it, because the API does not import `wsi_ai.knowledge` until Phase 14.
- **Docs to extend:** `docs/ARCHITECTURE.md` `:55-82` (AI package) and `:142-154` (on-disk artifacts); `docs/DEV_GUIDE.md` `:63-81` (configuration) and `:83-100` (testing). The last ADR in `docs/DECISIONS.md` is ADR-24 (`:333`).

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| CDC, StatPearls or NHS block automated access, or manual files drift (CORPUS R2, R8) | Wrong or undated versions | `pin --manual` with sha256, `--acquired-by` and `--retrieved-at`; immutable raw; `verify` | `sources verify`; `test_manual_pin_requires_acquired_by_and_date` |
| BYT Art. 15 is rejected (Q-D) | VI clinical evidence falls to 0 | EN-only path (D4, R-12); honest VI-share reporting; v2 permission request | The corpus report `by_language`; the approvals record |
| StatPearls licence (only from search results) or the ND paraphrase grey zone | Licence breach | Re-verify on acquisition; supervisor Q-C; the drop path keeps coverage via CC BY sources | The review record; V5/V6 |
| HTML selectors and heading paths are UNVERIFIED (S4) | Silent ingestion of wrong sections | `unknown_heading_policy: fail`; unmatched includes fail; the dry-run loop | `normalize --dry-run`; `test_unknown_heading_fails` |
| PDF extraction quality (BYT) | Broken paragraphs or headings | `heading_rules`, header/footer removal, a DOCX path, manual spot checks recorded in the review | Dry-run heading tree; coverage audit |
| Dosage regex misses or over-drops | A dose reaches the LLM, or coverage is lost | Three layers + drug lexicon + whitelist + mandatory near-miss tests; Phase 13 output filters | `dosage_chunks = 0`; `test_dose_negative[*]` |
| Quarantine false positives in medical prose | Lost evidence | Narrow patterns (no "act as"); counts reported per source | `instruction_like_quarantined` in the report; `test_medical_text_not_quarantined` |
| KG quotes break on re-fetch (RETRIEVAL risk 8) | The build fails | Intended loud failure; `kg find-quote` context; the corpus frozen for evaluation | `unresolved_evidence` |
| Fewer than 80 quote-backed edges | KG-02 range unmet | Honest shortfall plus a user decision and ADR; no padding | `kg validate --v1-size` |
| VI alias collisions (short syllables) | The compile fails | No runtime exception (R-48): the student removes or qualifies the alias on one node during review; the stripped key only for ≥ 2 syllables | `test_alias_collision_*` (two-node fixtures); `kg validate` |
| Staged and public verifiers drift apart (R-46) | A build passes staging but the public opener refuses it, or a check exists on one side only | One `_index_checks` module; the public side adds only publication-state and live checks; the post-publish `verify_index` (D-37 step 11) catches any gap loudly | `test_staged_and_public_share_check_functions`; `test_publicly_readable_only_after_rename` |
| A crash leaves a `completed` manifest in a tmp dir | A half-published index looks valid | Readers address indexes only by `idx_` name and require `status: completed` there; `.tmp-*` never qualifies; `prune --clean-tmp` | `test_crash_before_publish_never_exposes_completed_index[*]` |
| A reproduction writes into the real knowledge store (R-51) | The read-only raw promise is broken | Raw dirs are read-only inputs; outputs only under explicit temp `--normalized-dir`/`--indexes-dir`; `verify` never writes | `test_offline_clean_clone_rebuild_readonly_raw`; `test_verify_readonly_raw_dirs_no_writes_no_network` |
| A bge-m3 re-pull changes the digest | The index is refused (correctly) | Full digest pinned in code; `ollama pull bge-m3:567m` documented | `embedder_mismatch`; the live test |
| GPU or RAM contention during the build | OOM or evicting Qwen | GpuLease + Ollama unload (R-02/R-26); explicit `--device cpu` | Lease holder file; build summary |
| Copyrighted text enters git | Licence breach | `/data/*`, the runtime gitignore guard, G1–G3, no chunk text in reports | `test_refuses_when_data_not_gitignored`; guard tests |
| Normalisation drift across Phases 12 and 13 | Linking or rules silently diverge | One `wsi_ai.text.normalize`; version pin; consumer changes reported | `test_versions_pinned_to_sources`; Phase 12's parity test |
| A normaliser bump invalidates gold spans | Stale relevance | `full_text_sha256` per source in the manifest; Phase 12/17 stale detection | `gold_span_stale` (Phase 17) |
| Consumer names or layouts drift | Adapter breakage | D-02 ledger; Phase 12/14 Task 0 audits; the conflicts listed for the orchestrator | Consumer SUMMARY tables |
| The Phase 5 paths, lock or lease modules are absent at execution time | Two owners of `runtime/*`, or different env semantics depending on landing order (XR-08) | 11-01 depends on 05-04 (hard, R-42); Task 0 stops as BLOCKED instead of creating anything; absolute-only env values everywhere | 11-01 Task 0 table; `test_paths_helpers_extend_phase5_module`; the `KnowledgeSettings` row of `test_paths_parity.py` |

</risks>

<user_actions>
## User Actions & Approvals

**Preconditions from earlier phases:**
- Phase 4 04-01 has landed (`/data/*` ignored). Without it, 11-02 R is BLOCKED; the fetch refuses with `data_not_gitignored`.
- `ollama pull bge-m3:567m` is done and ADR-30 records the full digest (Phase 4). Without it, 11-04 R is BLOCKED.

**Installs (approve):** `"$PY" -m pip install -e "$REPO/src/ai[ml,dev,rag-build]"`, which adds beautifulsoup4, lxml and pypdf (all verified missing). No model is downloaded.

**Manual acquisitions** (save exactly as described, then run the pin; the executor may run the command on your instruction):
- **CDC ×3:** in the browser, "Save page as → Webpage, HTML only", then `"$PY" -m wsi_ai.knowledge.sources pin --source-id cdc_lung_cancer_basics --manual --file <path> --acquired-by <name> --retrieved-at <YYYY-MM-DD> --acquired-from-url https://www.cdc.gov/lung-cancer/about/index.html --pinned-by <name>`. The same applies to `_symptoms` and `_treatment`.
- **StatPearls ×2:** Bookshelf HTML (preferred) or the chapter PDF. Confirm the CC BY-NC-ND 4.0 notice on the page and quote it in the review record.
- **NHS ×2:** only if `sources fetch` is refused. The page's "reviewed" date is recorded in `source_version`.
- **BYT 4825/QĐ-BYT (+1248):** only after Q-D is accepted, and only from an official `.gov.vn` host. Save it as PDF or DOCX. For a `.doc`, convert it with `soffice --headless --convert-to docx <file>` and pass `--original-file <file.doc>`.

**Decisions:**
- **Q-D:** does the supervisor accept the Art. 15 basis for BYT? Default: pending, with EN-only evidence.
- **Q-C:** confirm strictly non-commercial use. This is required for PMC8141968 and StatPearls. Default: assumed yes. Also decide whether to keep or drop StatPearls; the default is keep if Q-C is confirmed.
- **U-3 (KG authorship; the spirit of R-14/R-38):** the executor drafts the edges from the pinned corpus and you review every edge (default), or you write them and the executor provides only tooling. The KG label states which.
- **U-4:** index the first-party VI explainer as a project statement, with UNVERIFIED wording. Default: yes.
- **KG shortfall:** if fewer than 80 quote-backed edges exist, accept a smaller KG (with an ADR) or propose v1.1 sources.

**Approvals and reviews:**
- The supervisor signs one record covering Q-C, Q-D and the second approvals (CDC ×3, StatPearls ×2, NHS ×2 and BYT, for manual acquisition, OGL, ND or VN licences). It is stored as `knowledge/reviews/approvals/supervisor_<date>.md`.
- The student reviews the 22 review records and instructs `approved_by`/`approved_at` (≈ 2–3 h, E), confirms the fetch summaries, and reviews every KG edge and VI alias (≈ 3–5 h, E).
- The VI clinical wording stays UNVERIFIED unless a Q-F reviewer is assigned.

**Runs and configuration:**
- Allow the live `-m ollama` tests and the real build with the machine idle, no GPU job running and no large Ollama model loaded (≈ 5–15 min).
- Optionally add `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR`, `WSI_RAG_INDEX_ID`, `WSI_ALLOW_SYNTHETIC_CORPUS`, `WSI_NCBI_TOOL` and `WSI_NCBI_EMAIL` to `.env.example`. Directory values must be absolute (`~` is expanded); a relative value is refused (R-42). A deny rule blocks agents from that file.

</user_actions>

<exit_checklist>
## Exit Checklist

**Per requirement:**
- **KB-01 (I,S):**
  - `"$PY" -m wsi_ai.knowledge.sources validate` exits 0 on the real `knowledge/`.
  - These tests are green: `test_repo_registry_validates`, `test_v1_allowlist_ids_present`, `test_excluded_entries_present_with_evidence`, `test_no_fixture_sources_in_production`, `test_every_active_has_review_record`, `test_rule[V1..V15]` and the guard tests.
  - SC-1: all 20 v1 ids are `active` or `pending_acquisition`, or dropped with a recorded reason plus an ADR; ≥ 14 excluded entries exist.
- **KB-02 (I,S,R):**
  - The fetch, pin and verify tests are green with 0 skips.
  - R: `knowledge/sources.lock.yaml` pins every obtainable source; `sources verify` exits 0; `sources check --all` produces a report. BLOCKED items are listed with their reason.
- **KB-03 (I,S,R):**
  - The normaliser, section and dosage/quarantine tests are green.
  - R: `normalize --all-active` exits 0 with 0 unknown headings. Every source's `exclusions.json` counts appear in `11-02-SUMMARY.md`, and every active review record has `dosage_scan_count`.
- **KB-04 (I,S):** the chunking and payload tests are green, including `test_max_never_exceeded`, `test_never_crosses_section`, `test_deterministic_across_processes`, `test_chunk_id_golden` and `test_json_schema_snapshot`.
- **KB-05 (I,S,R):**
  - These tests are green: embedders, identity, build (including `test_kill_mid_embed_leaves_only_tmp`, `test_rebuild_noop_same_idx` and `test_kg_only_change_reuses_vectors_zero_embed_calls`), open, activation/prune and audits.
  - R: the real manifest `audits` show `dosage_chunks: 0`, `registry_errors: 0`, `kg_resolution.rate: 1.0`, `reembed.min_cosine ≥ 0.999`, `instruction_like_chunks: 0` and `coverage_gaps: 0`. `index verify --audits --reembed` exits 0. The SC-3 real rebuild and KG-only reuse evidence is in `11-04-SUMMARY.md`.
- **KB-06 (R):**
  - `data/indexes/rag/active.json` names the real `idx_`.
  - `docs/corpus/corpus_report_<corpus_version>.md` is committed with sources, chunk counts, the EN/VI share and excluded blocks per reason, labelled REAL-VERIFIED.
- **KG-01 (I,S):** `test_knowledge_kg.py` is green, including the three alias-collision tests, `test_evidence_source_rules`, `test_compile_byte_identical_twice` and the `unresolved`/`ambiguous` quote failures.
- **KG-02 (R):**
  - `kg validate --resolve --v1-size` exits 0 on `knowledge/kg/nsclc_luad_lusc.kg.yaml`: 40–70 nodes, 80–140 active edges (or an accepted shortfall), NCIt codes, EN/VI names and aliases, every edge student-reviewed, and the `kg_label` present.
  - The index manifest shows `kg_resolution.rate: 1.0`.

**Cross-phase reconciliation (R-42, R-46, R-48, R-51; each line proves one XR acceptance check):**
- **XR-06 (R-46, owner):** green: `test_staged_verify_runs_before_completed_and_publish`, `test_crash_before_publish_never_exposes_completed_index[files_written|staged_verified|audits_passed|completed_written]`, `test_publicly_readable_only_after_rename`, `test_public_reader_rejects_tmp_and_verifying`, `test_staged_and_public_share_check_functions`, `test_staged_verify_failure_removes_tmp_exit_3` and `test_staged_validator_is_private`. The real build's summary JSON shows `published_verified: true`.
- **XR-10 (R-46, owner):** `test_failure_matrix[*]` is green for every `INDEX_CORRUPTION_CASES` row through both `open_verified_index` and `verify_index`, `test_every_corruption_case_exercised` passes, and `test_exception_classes_defined_once` passes. The matrix is exported for Phases 12 and 14 (D-02).
- **XR-08 (R-42, consumer):** green: `test_relative_env_rejected_path_config_error`, `test_expanduser_then_absolute_accepted`, `test_paths_helpers_extend_phase5_module`, `test_knowledge_settings_match_paths_helpers`, `test_relative_env_exit_2_path_relative`, `test_relative_dir_flags_resolve_against_repo_root`, `test_build_dir_flags_resolve_against_repo_root`, plus Phase 5's `test_runtime_paths.py` and the `KnowledgeSettings` cells of `src/backend/tests/test_paths_parity.py` (unset/absolute/relative × two CWDs, single `gpu.lock`). 11-01's Task 0 table shows every `runtime/*` row as "reuse (05-04)". `grep -rn "def data_dir\|path_outside_repo" src/ai/wsi_ai` finds nothing.
- **XR-13 (R-51, owner):** green: `test_offline_clean_clone_rebuild_readonly_raw`, `test_verify_readonly_raw_dirs_no_writes_no_network` and `test_build_never_imports_fetch`. R: `sources verify --raw-dir "$REPO/data/knowledge/raw"` exits 0 on the real lock.
- **XR-14 (R-48, owner):** green: the three two-node `test_alias_collision_*` tests and `test_ambiguous_ok_field_rejected`. The failure-matrix rows `kg_alias_collision_*` give `alias_collision` at open. `grep -rn ambiguous_ok src/ai/wsi_ai knowledge/` is empty.
- **XR-04 (opener side):** `test_open_verified_index_signature_pinned` is green, and D-02 names Phase 12's wrapper as Phase 14's only entry point.

**Suites:**
- wsi_ai: the count at phase start plus the new tests. Record the exact number; the base of 207 grows in Phases 4–10.
- backend: the count at phase start (Phase 5 adds backend tests before this phase) plus only the `KnowledgeSettings` cells appended to `test_paths_parity.py`.
- experiments: unchanged.
- vitest 16 and Playwright 1: untouched.
- `-m ollama` live: green, or skipped with a reason and recorded.

**Docs:**
- `docs/ARCHITECTURE.md` gains rows for `text/normalize` and `knowledge/*`, and on-disk entries for `knowledge/`, `data/knowledge/{raw,staging,normalized}` and `data/indexes/rag/`.
- `docs/DEV_GUIDE.md` gains the knowledge CLIs, the env keys, the `rag-build` install, the manual acquisition procedure and the live tests.
- `docs/TODO.md` records the phase status with honesty levels.
- `AGENTS.md` gains the repo map, the counts and the rule "fetch/build never at app runtime".
- `docs/phase11-report.md` (VI) and the D-44 ADRs are present.
- `grep -q "wsi_ai.knowledge" "$REPO/docs/ARCHITECTURE.md"` and `grep -q "WSI_KNOWLEDGE_DATA_DIR" "$REPO/docs/DEV_GUIDE.md"` both succeed.

</exit_checklist>

<deferred>
## Deferred Ideas

- **Phase 12:** Qdrant hydration and `VectorStore`; templates in `knowledge/queries/`; question-time linking on the shared `alias_key`; the per-hit provenance checks; the EvidencePack; the `index search` implementation; gold v1 in `knowledge/eval/`; VI alias extension (a KG-only rebuild through Phase 11) if the VI/EN recall gate fails.
- **Phase 13:** the `load_glossary` wrapper and `GLOSSARY_BLOCK`; the prompt-time evidence screen (instruction-like text, doses, UK numbers); the safety and urgent texts in `wsi_ai/generation/texts/`; attribution rendering from `sources.json`; excluding `project_statement` evidence from grounding.
- **Phase 14:** `external_reference_ids` → `AssistantStore.referenced_index_ids()`; the evidence route over `read_chunk`; the `index.*` status states; the Settings keys; the optional `kb_index_build` job, still deferred per R-01.
- **Phase 15:** the licence badges, NCI VI translation notice, CDC no-endorsement and NHS "as at" display.
- **Phase 17:** the `ollama:qwen3-embedding:0.6b` challenger spec and build; the poisoned index via `build_index` overrides; the KG semantic audit; the release re-run of `index verify --audits --reembed`; the corpus freeze for the test run.
- **Phase 18:** the clean-checkout rebuild that reproduces `idx_` with the D-02 row 18 commands (R-51: `sources validate` + `sources verify` against the clone's lock, `index build --raw-dir <ro> --normalized-dir <tmp> --indexes-dir <tmp>`, then only the public `index verify`/`open_verified_index`); tmp cleanup.
- **v1.1:** MedlinePlus Genetics "Lung cancer", PMC4417108, PMC11899415 and PMC13171280 (WHO 2021); the PDQ patient treatment overview without drug lists.
- **v2:** ESMO VI guide and Bệnh viện K permission requests (V2-09); a per-chunk embedding cache; `OnnxEmbedder` as an offline fallback; `QdrantServerStore` for more than 20k points; an LLM-assisted edge-suggestion tool with mandatory human approval.

</deferred>

---

*Phase: 11-knowledge-base-corpus-kg*
*Context gathered: 2026-09-29*

<user_decisions_2026_10_17>
## User Decisions Recorded 2026-10-17

The user chose "build as the recommended option" for every open item below. These win over the `<user_actions>` defaults where they differ; where they only confirm a default, the default is now a decision, not an assumption. Checkpoints that ask these questions resolve to the answers here (the executor still stops at a checkpoint whose action needs a physical act or a signature).

| ID | Decision | Still required |
|---|---|---|
| **Q-C** | The user confirms strictly non-commercial use (course project), consistent with the CC-BY-NC ConvNeXtV2 ratification of 2026-10-12. **Keep StatPearls.** Licensed text and anything derived from ND sources (chunks, index) stays local and is never published or deployed publicly. | The supervisor signs `knowledge/reviews/approvals/supervisor_<date>.md` (Q-C and the second approvals). |
| **Q-D** | **Pending; build EN-only.** BYT 4825/QĐ-BYT stays `pending` and is not acquired. If the supervisor later accepts the Art. 15(2) basis, BYT is pinned, flipped to `active`, and the index is rebuilt (no code change). | Supervisor decision, recorded in the same approvals file. |
| **U-3** | **Default:** the executor drafts the KG edges from the pinned corpus only; the student reviews every edge and VI alias. The KG label states AI-drafted / student-reviewed. The Phase 12 gold set stays student-authored (Q-J default) so the KG and the gold set are not drafted by the same agent. | Student review of every edge and VI alias (≈3–5 h). |
| **U-4** | **Yes:** index the first-party VI (and EN) AI-output explainer as a `project_statement` with UNVERIFIED wording. | — |
| **gpu_busy exit code** (RESEARCH Open Question 3) | The knowledge and retrieval CLI family (Phases 11/12) keeps **exit 4** for `gpu_busy` / `gpu_lease_unavailable` / `llm_unavailable` and **5 = internal error** (D-06, 12 D-35). Phase 5 CLIs keep exit 5. The user approves amending the `AGENTS.md` sentence ("`gpu_busy` (exit 5)") to state that each CLI family has its own exit table and that scripts must match on `error_code: "gpu_busy"`. The amendment lands in the plan that ships the knowledge CLI exit table, so docs never describe code that does not exist. | — |
| **Install** | Approved: the `rag-build` extra (`beautifulsoup4`, `lxml>=6.1.3`, `pypdf`) via `pip install -e "src/ai[ml,dev,rag-build]"` once 11-01 defines the extra. | — |
| **Manual acquisition** | The student downloads in a browser (scripted fetches hit bot pages): CDC ×3 now; StatPearls ×2 (Q-C confirmed); NHS ×2 only if `sources fetch` is refused; BYT not acquired while Q-D is pending. The executor runs the `pin` commands on instruction. | The student's downloads. |
| **Ollama host** | At the R steps (real build, `-m ollama` live tests), first try a user-space (no sudo) Ollama install on this host plus `ollama pull bge-m3:567m`. Proceed only if `/api/tags` reports ADR-30's full digest `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`; on any mismatch, stop (the pinned check refuses, correctly) and use the reference host instead. Never change the pin to match a different digest without a new ADR. | The user approves the download (~1.2 GB model plus the binary) when 11-04 R starts. |

Not decided here (left to the planner and research recommendations, unless the user overrides): RESEARCH Open Questions 1 (index identity includes `full_text_sha256`), 2 (record the EVS-returned NCIt version), 4 (`FetchError("unexpected_content")`) and the KG-shortfall rule (fewer than 80 quote-backed edges).
</user_decisions_2026_10_17>
