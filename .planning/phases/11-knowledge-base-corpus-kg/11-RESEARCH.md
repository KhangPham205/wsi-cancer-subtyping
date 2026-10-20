# Phase 11: Knowledge base, corpus & KG - Research

**Researched:** 2026-10-15
**Domain:** Offline clinical-corpus governance, document normalisation (HTML/JATS/PDF/DOCX), deterministic chunking, a curated evidence-quoted knowledge graph, and an immutable, verified embedding index (torch-free Python library and CLIs; Ollama bge-m3)
**Confidence:** HIGH for the codebase seams and external API shapes (probed live today); MEDIUM for library behaviour taken from changelogs; LOW only where marked `[ASSUMED]`

<user_constraints>
## User Constraints (from CONTEXT.md)

> The three blocks below are copied verbatim from `11-CONTEXT.md` (lines 39–702, 704–711 and 1109–1118), mechanically, so nothing is paraphrased. The CONTEXT's `<plan_breakdown>`, `<risks>`, `<user_actions>` and `<exit_checklist>` are also binding; read them in `11-CONTEXT.md` itself.

### Locked Decisions

### A. Seams, layout, dependencies, configuration

- **D-01 Layout.** All modules are torch-free, and none imports qdrant_client, networkx, transformers or sentence_transformers.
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
- **D-02 Interface ledger** (what consumers import; the names are final and replace the UNVERIFIED guesses in 12 D-05 and 14 D-01):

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

- **D-03 Precedence and deviations.** SUMMARY R-xx wins over the research files. Each item below is recorded in an ADR (D-44):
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
- **D-04 Dependencies** (`src/ai/pyproject.toml`; core deps are at `:11-19` and extras at `:21-31`):
  - Core: add `"pydantic>=2.6"` and `"httpx>=0.27"` unless Phase 6 or 13 already added them.
  - New extra `rag-build = ["beautifulsoup4>=4.15,<5", "lxml>=6.1,<7", "pypdf>=6.19,<7"]`, verified missing from `src/backend/.venv` on 2026-09-29. There is **no** `rag` extra here; Phase 12 owns it (qdrant-client, networkx).
  - `[tool.setuptools.package-data] "wsi_ai.knowledge" = ["testing/corpus/**/*"]`.
  - Pytest: if absent, register the R-33 marker with **13 D-04's exact text**, `markers = ["ollama: needs a live local Ollama with the pinned model; run with -m ollama"]`, and change `addopts` to `"-ra -q -m 'not ollama'"` (currently `-ra -q` at `:39`). Whichever phase lands first writes it, and the other keeps the single entry.
- **D-05 Settings and paths (R-25, R-42; reconciled 2026-09-29).**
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
- **D-06 Errors and exit codes** (`errors.py`). Every class carries a class-level `error_code`, which Phase 14's `classify_error` path reads.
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

- **D-07 `wsi_ai/text/normalize.py`.** `TEXTNORM_VERSION = "textnorm-1.0.0"`, pinned to the source sha (D-43). The functions:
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
- **D-08 Alias collision policy** (KG compile; R-31, R-48; reconciled 2026-09-29). Keys come from each node's `name` and `aliases` in both languages. The compile fails with `alias_collision` when two **different** nodes share:
  - (a) an exact key in the same language;
  - (b) an exact key across languages (EN key of A = VI key of B);
  - (c) a stripped VI key that equals any exact or stripped key of another node.

  **There is no exception (R-48).** No `ambiguous_ok` field exists: the node model (`extra="forbid"`) rejects it with `kg_invalid`, and no code path links several nodes for one key. A genuinely shared term is settled during curation by removing or qualifying the alias on one node, never at runtime. Phase 12 linking therefore assumes collision-free keys (12 D-12). Duplicate keys within one node produce the warning `redundant_alias`. `kg.json` stores per-node `alias_keys{en, vi, vi_stripped}` and `textnorm_version`, so Phase 12's parity test compares against the imported `alias_key` and can never be skipped.
  - **Two-node fixtures, one per category** (`src/ai/tests/fixtures/knowledge/alias_collisions/{per_language,cross_language,stripped_key}.kg.yaml`, each a minimal valid KG with exactly two colliding nodes): (a) `PD-L1` on node A and `PDL1` on node B (EN, both `pdl1`); (b) EN `napsin a` on A and VI `Napsin A` on B; (c) VI `hóa mô` on A and VI `hòa mô` on B (different exact keys, same stripped key `hoa mo`). Each fixture fails `compile_kg` and `kg validate` with `alias_collision`. Injected into a built index's `kg.json` (the `kg_alias_collision_*` rows of the D-39 matrix), each fails the public opener with `IndexIncompatibleError("alias_collision")`. Phase 12 reuses the same three files for its linking assertion (12 D-12), so compile, open and linking give one outcome.

### C. Registry and governance (KB-01)

- **D-09 `knowledge/` tree (git):**
  - `README.md` (layout, rules, commands), `sources.yaml`, `sources.lock.yaml` (starts as `pins: {}`);
  - `reviews/<source_id>.md` (22), `reviews/_TEMPLATE.md`, `reviews/approvals/supervisor_<YYYY-MM-DD>.md`;
  - `glossary/nsclc_terms.en-vi.yaml`, `firstparty/ai_output_explainer.{en,vi}.md`, `kg/nsclc_luad_lusc.kg.yaml` (11-03);
  - `CHANGELOG.md` (one `## <corpus_version>` heading per version).

  Phases 12 and 17 add `queries/` and `eval/` (R-03).
- **D-10 `sources/1.0` models** (`registry.py`; pydantic `extra="forbid", frozen=True`; CORPUS §5.2 with these additions: `first_party`, `flags`, `display_allowed`, `display_policy_reason`, `attribution.no_endorsement`, `html`, `heading_rules`, `api`, `review.second_approval`, and the file-level `non_commercial_use`).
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
- **D-11 Lock file `knowledge/sources.lock.yaml`** (`sources-lock/1.0`; written only by `sources pin`, with keys sorted, atomically; one current pin per source):
  - `pins: {source_id: {source_version, method, url?, final_url?, acquired_from_url?, raw_file (basename), sha256, bytes, retrieved_at (UTC ISO-8601), http_last_modified?, etag?, content_type?, acquired_by?, pinned_by, pinned_at, original_sha256?}}`.
  - `original_sha256` records the user's `.doc` before conversion.
  - Older versions stay in `raw/` and in git history.
- **D-12 Validation rules** (`validate_registry` returns a list of `RegistryIssue(code, source_id, detail)`; any issue makes `validate` exit 2):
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
- **D-13 Fixture and synthetic policy (R-32, owner).**
  - `FIXTURE_SOURCE_PREFIXES = ("synthetic_", "evalfixture_")`.
  - `is_fixture_source(source_id, flags=None) -> bool` returns True when the casefolded id starts with a fixture prefix, or when `flags` (a mapping or `SourceFlags`, item level or metadata level) has a truthy `synthetic`.
  - `synthetic_corpus_allowed(environ=None) -> bool` returns `environ.get("WSI_ALLOW_SYNTHETIC_CORPUS") == "1"`. This is **the only switch**: build, `open_verified_index`, `FakeHashEmbedder.verify` and activation all call it. No function has a boolean parameter that bypasses it; tests pass an `environ` mapping.
  - A fake-embedder index is synthetic by definition (`manifest.synthetic: true`).
  - Phase 14's "requires `allow_fake_llm`" rule and Phase 17's scoping to its build and R3-P subprocesses belong to those phases.
- **D-14 Tree guards** (`guards.scan_knowledge_tree(knowledge_dir) -> list[GuardIssue]`, run by `validate`):
  - **G1** No `.html .htm .xml .pdf .doc .docx .rtf .epub` file anywhere under `knowledge/` (`forbidden_file_type`).
  - **G2** Every string scalar in `*.yaml|*.yml|*.json|*.jsonl` outside `firstparty/` is ≤ 300 characters (`long_text_block`, reporting the key path and length).
  - **G3** In every `*.md` file, including `reviews/` and `firstparty/`: each blockquote paragraph (`>` lines) and each span in "…" or “…” quotes is ≤ 300 characters. Prose in our own words is unrestricted.
  - **G4** Each `firstparty/*.md` starts with `<!-- first-party: project-authored (MIT) -->` and is referenced by a first-party source.
- **D-15 Review records and approvals** (CORPUS §6.1).
  - `reviews/<id>.md` has YAML front matter: `source_id`, `licence_id`, `licence_verified_at`, `ai_tdm_clause`, `images_excluded`, `third_party_tables[]`, `dosage_scan_count` (null until the 11-02 dry run), `intents[]`, `second_approval_required`, `drafted_by`.
  - The body holds the licence evidence (quotes ≤ 300 characters, URL, date), the section rationale and jurisdiction notes.
  - Approval metadata lives **only** in `sources.yaml` (single source).
  - Only top-level `reviews/<source_id>.md` files are source review records. `reviews/approvals/` and Phase 15's `reviews/language/vi_wording_v1.yaml` are other record types; the review validator ignores them, but guards G2 and G3 still apply.
  - The executor drafts entries as `proposed` or `pending_acquisition` and never self-approves. `approved_by` is written only when the student explicitly instructs it, naming themself.
  - The supervisor decisions (Q-C non-commercial with StatPearls keep/drop; Q-D BYT Art. 15; second approvals for the manual, OGL, ND and VN sources) go in one `reviews/approvals/supervisor_<date>.md` table, which the entries reference.
  - A declined BYT or StatPearls entry becomes `excluded` with its reason, plus an ADR note.
- **D-16 v1 registry content** (CORPUS §3–§4, verified 2026-09-28; ≈ 48k EN + ≈ 5k VI words, ≈ 260–290 chunks, E).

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

- **D-17 CLI** `python -m wsi_ai.knowledge.sources <cmd>`; also reachable as `python -m wsi_ai.knowledge.cli sources …`:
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
- **D-18 Fetchers** (`fetch.py`; httpx with `follow_redirects=True`, timeouts from `WSI_KB_HTTP_TIMEOUT_S`, UA `wsi-cancer-subtyping-kb/1.0 (academic, non-commercial)`, a 10 MB cap, retries 1, 2, 4 s on 429/5xx/timeout).
  - **http:** GET with the expected content type (`text/html`) and ≤ 1 request/s per host.
  - **efetch:** `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=<digits>&retmode=xml`, with optional `tool`, `email` and `api_key` from the environment, ≤ 3 requests/s (sleep ≥ 0.34 s). The response must be JATS `<article>` with the matching PMCID and a `<license>` element.
  - **api** (NCI glossary): `GET …/glossary/v1/Terms/search/Cancer.gov/Patient/en/{term}?matchType=Begins&size=10`, then an exact-name pick, then `GET …/Terms/Cancer.gov/Patient/en/{id}`. Backoff is 1, 2, 4, 8, 16 s (max 5 tries) at ≤ 2 requests/s. The result is one canonical bundle `terms.json`: `{schema: "nci-glossary-bundle/1.0", dictionary, audience, language, terms[{term_id, term_name, definition_text, api_url}]}`, sorted by term_id.
  - **Staging:** `data/knowledge/staging/<source_id>/<UTC ts>/{<file>, fetch.json}`, where `fetch.json` holds `{source_id, method, url, final_url, http_status, headers{etag, last_modified, content_type}, retrieved_at, sha256, bytes, tool_version}`.
  - **Runtime guard:** before writing under `data/`, run `git -C <repo> check-ignore -q <target>` and raise `FetchError("data_not_gitignored")` if the target is not ignored. The guard is skipped outside a git work tree.
  - Fetching is reachable **only** from `sources.py` and `cli.py`, which an AST test enforces (D-43).
- **D-19 Pin and immutability.**
  - `pin` is a thin wrapper over the library `fetch.pin_file(...)`. It atomically moves (or copies, for manual/repo) the file into `raw/<id>/<source_version>/<raw_file>`, writes `fetch.json` there, then rewrites the lock.
  - An existing version directory with different bytes raises `raw_version_conflict`; the curator must set a new `source_version`, for example `2025-05-15+r2`.
  - A manual pin requires `--acquired-by` and `--retrieved-at`. `retrieved_at = <date>T00:00:00Z` drives the NHS "as at" date.
  - `verify` re-hashes every pinned raw file (read-only; D-17), giving `raw_missing` or `raw_sha_mismatch` (exit 3).
- **D-20 `check` and `diff`** (CORPUS §6.3; never automatic; they never modify `raw/` or the registry).
  - **`check` by source type:**
    - http: a conditional GET with ETag/If-Modified-Since, then a sha compare;
    - efetch: a re-fetch plus a JATS `<license>` compare, plus a Europe PMC `pubTypeList` retraction/correction lookup (the exact field semantics are UNVERIFIED and tested with recorded JSON);
    - api: a bundle re-fetch;
    - manual/repo: prints `re-acquire by hand`, flagging it as overdue after `refetch.cadence_days`.
  - `check` outputs a JSON report of `{source_id: unchanged|changed|retracted|correction_notice|overdue|unreachable}`.
  - **`diff`** normalises both sides in memory and reports: headings added or removed, unknown headings (which would fail), a licence-text change (JATS), the dosage-scan count delta, the block-count delta and per-section changed-character ratios.

### E. Normalisation (KB-03)

- **D-21 `NormalizedDoc`** (`normalized-doc/1.0`; `normalizers/model.py`):
  - Fields: `{source_id, source_version, source_sha256, doc_id, normalizer_version: "norm-1.0.0", textnorm_version, format, profile, rules_fingerprint, language, title, blocks[{ordinal, section_path[], block_type ∈ heading|paragraph|list_item|table|term, text, char_start, char_end, topic, applicable_labels}], full_text, full_text_sha256, headings[], stats}`.
  - `full_text` is the kept blocks' `clean_text` joined with `"\n\n"`, headings included, so every offset is exact.
  - Location: `data/knowledge/normalized/<id>/<version>/{doc.json, exclusions.json}`, written atomically (tmp + `os.replace`).
  - A doc is reused when `(source_sha256, normalizer_version, textnorm_version, rules_fingerprint)` match and `full_text_sha256` verifies.
  - `rules_fingerprint = sha256(canonical_json(entry's section rules + excluded_block_types + html/heading_rules/api + DOSAGE_RULES_VERSION + QUARANTINE_RULES_VERSION))`.
  - `load_normalized_doc(knowledge_data_dir, source_id, source_version)` verifies `full_text_sha256`. Consumers that resolve offsets (Phase 12 gold, Phase 17 spans) compare against the manifest's per-source `full_text_sha256`.
- **D-22 Format normalisers.**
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
- **D-23 Section rules** (`sections.py`).
  - The heading path is compared after `clean_text`, case-sensitively.
  - Matchers:
    - `path`: exact, covering the section and its descendants (with `self_only`, only its own blocks);
    - `match_prefix`: a prefix of `" > ".join(path)`;
    - `match`: a substring of the joined path.
  - Specificity: the matched depth, compared include vs exclude; **ties go to exclude**.
  - A block with no matching rule raises `NormalizationError("unknown_heading", path)`.
  - An include rule that matches nothing raises `rule_unmatched`. An exclude rule that matches nothing only warns.
- **D-24 Dosage drop (three layers) and quarantine** (`dosage.py`, `DOSAGE_RULES_VERSION = "dose-1.0.0"`; `quarantine.py`, `QUARANTINE_RULES_VERSION = "inj-1.0.0"`; CORPUS §6.5).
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
- **D-25 `exclusions.json`** (`exclusions/1.0`): `{source_id, source_version, source_sha256, normalizer_version, rules_fingerprint, counts{"section:<reason>", "block_type:<type>", "block:dosage_pattern", "block:drug_list", "block:instruction_like", "block:empty_after_cleaning"}, items[{section_path, block_type, reason, matched ≤ 40 chars, chars, text_sha256}]}`. It never stores full block text. `normalize --dry-run` prints the counts plus the discovered heading tree.

### F. Chunking and payload (KB-04)

- **D-26 Chunker `sectioned` 1.0.0** (`chunking.py`; `ChunkerConfig` fingerprinted):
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
- **D-27 IDs** (`ids.py`; R-17 `^prefix_[0-9a-f]{16}$`):
  - `compute_chunk_id(source_id, section_path, text, dup_index=1) = "chk_" + sha256("\x1f".join([source_id, "\x1e".join(section_path), nfc(text)] + ([f"#{dup_index}"] if dup_index > 1 else [])))[:16]`. `dup_index` counts identical `(section_path, text)` pairs within a source.
  - `compute_doc_id(source_id, source_sha256) = "doc_" + sha256(source_id + source_sha256)[:16]`, exactly as in CORPUS §6.2; the hex sha has a fixed length, so the concatenation is unambiguous.
  - The patterns are `VECTORS_ID_PATTERN`, `INDEX_ID_PATTERN`, `CHUNK_ID_PATTERN`, `DOC_ID_PATTERN` and `KG_VERSION_PATTERN`.
- **D-28 `ChunkPayload`** (`chunk-payload/1.0`; pydantic `extra="forbid", frozen=True`; one per `chunks.jsonl` line and per Qdrant point):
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
- **D-29 Embed text and citation.**
  - The embed text is `EmbedderSpec.document_template.format(title=…, section_path=locator, text=…)`, with the bge-m3 template `"{title} — {section_path}\n\n{text}"`.
  - `locator = " > ".join(section_path)`, plus `" > " + "; ".join(merged_sections)` when the chunk was merged.
  - `citation.text` renders the registry template with `url`, `retrieved_at`, `section = locator` and `source_version`.
  - The displayed snippet is `text` alone.

### G. Knowledge graph (KG-01, KG-02)

- **D-30 `kg-schema/1.0`** (`kg.py`; YAML `knowledge/kg/<corpus_id>.kg.yaml`; `kg_id == corpus_id`).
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
- **D-31 Validation** (`validate_kg(kg, registry, *, v1_size=False, allow_proposed=False) -> list[KgIssue]`):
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
- **D-32 Compile** (`compile_kg(kg, registry, docs, chunks) -> CompiledKG`; part of `index build`; `KG_COMPILER_VERSION = "kgc-1.0.0"`):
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
- **D-33 KG v1 content and curation** (R-14; RETRIEVAL §8.1).
  - **Targets:** about 3 Subtype (NSCLC C2926, LUAD C3512, LUSC C3493), 10 HistologicFeature, 6 IHCMarker, 10 MolecularTest, 12 DiagnosticProcedure, 7 SpecialistRole and 6 CarePathwayStep nodes (≈ 54). Edges: `is_a` 2, `has_feature` ≈ 10, `marker_positive`/`negative` ≈ 9, `confirmed_by` ≈ 10, `typically_tested_for` ≈ 20, `referred_to` ≈ 25, `next_step` 5 (≈ 85–110). One quote may back several edges.
  - **Workflow:**
    1. The executor drafts nodes and edges from the **pinned real normalised corpus** with `kg find-quote`, with status `proposed` and `curated_by: claude-assisted`.
    2. The NCIt codes are verified with EVS REST `https://api-evsrest.nci.nih.gov/api/v1/concept/ncit/{code}` at curation time. NCIt is CC BY 4.0; UMLS is never used.
    3. VI names and aliases come from the glossary.
    4. The student reviews every edge and alias, then sets `reviewed_by`/`reviewed_at` and status `active`, or `retired`.
  - **Label:** `kg_label: "Drafted with AI assistance from the pinned corpus; every edge reviewed by the student; quotes verified by the compiler; not clinician-validated."` There is no automated or LLM extraction pipeline in the product, which is how R-14 is read here (U-3). The VI clinical status stays UNVERIFIED (Q-F).
  - If fewer than 80 edges can be backed by verbatim quotes, the shortfall is reported and accepted only by a user decision plus an ADR; it is never padded.

### H. Embedders (KB-05)

- **D-34 `embedders.py`.**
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

- **D-35 Identity** (`identity.py`; mirrors `FeatureCacheIdentity` `feature_store.py:66-105`, hashing `json.dumps(asdict(self), sort_keys=True).encode()`):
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
- **D-36 Layout and formats** (`data/indexes/rag/`):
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
- **D-37 Build** (`index_build.build_index(BuildRequest) -> BuildResult`; CLI `index build [--embedder ollama:bge-m3:567m] [--device cpu|gpu] [--batch-size 1] [--gpu-lease on|off] [--raw-dir DIR]… [--normalized-dir DIR] [--indexes-dir DIR] [--knowledge-dir DIR] [--reembed] [--dry-run] [--keep-failed-tmp]`; the directory flags map one-to-one to the `BuildRequest` fields; relative ones resolve against `repo_root()`, D-05).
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
- **D-38 Post-build audits** (`audits.py`; stored in `manifest.audits`; any failure gives `audit_failed:<name>`):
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
- **D-39 `open_verified_index` contract, public verifier and private staged validator** (`index_store.py`, `_index_checks.py`; the verified opener that Phase 12 hydrates from; R-46, reconciled 2026-09-29).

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
- **D-40 Activate and prune.**
  - **`index activate --index-id X [--note] [--by]`:** runs `verify_index`, and the stored audits must all pass. It refuses `index_contains_fixture` when the manifest is synthetic or any fixture source is present. The exception is `synthetic_corpus_allowed` **and** an `indexes_dir` that differs from the production default `paths.rag_indexes_dir()`; `evalfixture_` sources are refused **everywhere**. It writes `active.json` via tmp + `os.replace` under `.lock-active`.
  - **`index prune [--keep 2] [--protect idx_…]… [--protect-file PATH] [--clean-tmp [--min-age-hours 24]] [--remove-invalid] [--apply]`:** a dry run by default.
    - Protected: the active index, the pinned index, `--protect`, `--protect-file`, `index_refs.external_reference_ids(settings)` (Phase 14 plugs `AssistantStore.referenced_index_ids()` in here) and the N newest completed indexes.
    - `--clean-tmp` removes old `.tmp-idx_*` dirs and stale `.lock-*` files whose flock is not held (probed with a non-blocking flock, as in `feature_store.py:280`).
    - Output: `{kept, protected, would_remove|removed, tmp_removed, invalid}`.
  - **`index list`**, **`index verify --index-id X [--audits] [--reembed]`** (exit 3 on any error; this is what Phase 17 D-42 and Phase 18 R06 re-run on a **published** index; it is the public `verify_index`, never the staged validator). `--reembed` calls Ollama, so it holds the GpuLease like a build (R-02).
  - Every `index` subcommand accepts `--indexes-dir DIR` and `--knowledge-dir DIR` (relative values resolve against `repo_root()`, D-05), which override `WSI_INDEXES_DIR` and `WSI_KNOWLEDGE_DIR`.
  - **`index search …`:** a stub that lazily imports `wsi_ai.retrieval.cli` and calls `main(["search", *argv])`. If the module is absent it exits 2 with `retrieval_unavailable`, so Phase 12 need not edit this CLI.
  - **`kg validate [--kg PATH] [--resolve] [--v1-size] [--allow-proposed] [--compiled idx_…]`** and **`kg find-quote --source-id X --text "…"`**, which prints the count, offsets, section path and ±80 characters of context to the terminal only.
- **D-41 Corpus report (KB-06; SC-4).**
  - `corpus_report.json` (`corpus-report/1.0`; deterministic, no timestamps) is inside the index:
    - `sources[{source_id, title, publisher, licence_id, language, source_version, retrieved_at, format, acquisition, n_blocks_kept, n_blocks_excluded, excluded_by_reason, n_chunks, n_undersized, tokens_est, tokens_embedder, display_allowed, first_party}]`;
    - `totals{n_sources, n_chunks, by_language{en, vi: {chunks, tokens_est, share}}, by_topic, by_evidence_type, excluded_blocks_by_reason, dosage_dropped{section, pattern, drug_list}, instruction_like_quarantined, undersized_chunks}`;
    - `skipped_sources`, `kg{nodes, edges, quotes, resolution_rate, by_relation}`, `audits` and `honesty_level`.
  - `index report --index-id X --format md --out docs/corpus/corpus_report_<corpus_version>.md` renders a committed Markdown file containing metadata and counts only, never chunk text.
- **D-42 Test helper** (`testing/synthetic.py`).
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

- **D-43 Test conventions.**
  - Tests are flat files in `src/ai/tests/test_text_*.py` and `test_knowledge_*.py`; fixtures live in `src/ai/tests/fixtures/knowledge/`.
  - Import guards run in a clean subprocess, because `tests/conftest.py:16-23` imports the imaging modules.
  - **R-40:** every test builds `KnowledgeSettings` on tmp dirs. An autouse session guard in `src/ai/tests/conftest.py` fails if the real `data/knowledge/`, `data/indexes/rag/` or `knowledge/sources.lock.yaml` change during the session. `WSI_OLLAMA_HOST=http://127.0.0.1:9` is set except for `-m ollama` tests.
  - Network code is tested only with `httpx.MockTransport`.
  - **Version pins:** `fixtures/knowledge/version_pins.json` maps `TEXTNORM_VERSION`, `NORMALIZER_VERSION`, `DOSAGE_RULES_VERSION`, `QUARANTINE_RULES_VERSION`, `CHUNKER_VERSION`, `KG_COMPILER_VERSION` and `PAYLOAD_SCHEMA` to the sha256 of their defining source files (or of the JSON schema). A code change without a version bump fails (the 13 D-62 pattern).
  - **AST test:** `wsi_ai.knowledge.fetch` is imported only by `sources`/`cli`, never by `src/backend/app` or any other module.
- **D-44 Honesty and ADRs.**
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

### Deferred Ideas (OUT OF SCOPE)


- **Phase 12:** Qdrant hydration and `VectorStore`; templates in `knowledge/queries/`; question-time linking on the shared `alias_key`; the per-hit provenance checks; the EvidencePack; the `index search` implementation; gold v1 in `knowledge/eval/`; VI alias extension (a KG-only rebuild through Phase 11) if the VI/EN recall gate fails.
- **Phase 13:** the `load_glossary` wrapper and `GLOSSARY_BLOCK`; the prompt-time evidence screen (instruction-like text, doses, UK numbers); the safety and urgent texts in `wsi_ai/generation/texts/`; attribution rendering from `sources.json`; excluding `project_statement` evidence from grounding.
- **Phase 14:** `external_reference_ids` → `AssistantStore.referenced_index_ids()`; the evidence route over `read_chunk`; the `index.*` status states; the Settings keys; the optional `kb_index_build` job, still deferred per R-01.
- **Phase 15:** the licence badges, NCI VI translation notice, CDC no-endorsement and NHS "as at" display.
- **Phase 17:** the `ollama:qwen3-embedding:0.6b` challenger spec and build; the poisoned index via `build_index` overrides; the KG semantic audit; the release re-run of `index verify --audits --reembed`; the corpus freeze for the test run.
- **Phase 18:** the clean-checkout rebuild that reproduces `idx_` with the D-02 row 18 commands (R-51: `sources validate` + `sources verify` against the clone's lock, `index build --raw-dir <ro> --normalized-dir <tmp> --indexes-dir <tmp>`, then only the public `index verify`/`open_verified_index`); tmp cleanup.
- **v1.1:** MedlinePlus Genetics "Lung cancer", PMC4417108, PMC11899415 and PMC13171280 (WHO 2021); the PDQ patient treatment overview without drug lists.
- **v2:** ESMO VI guide and Bệnh viện K permission requests (V2-09); a per-chunk embedding cache; `OnnxEmbedder` as an offline fallback; `QdrantServerStore` for more than 20k points; an LLM-assisted edge-suggestion tool with mandatory human approval.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description (REQUIREMENTS.md) | Research Support |
|----|-------------------------------|------------------|
| KB-01 (I,S) | `knowledge/sources.yaml` (`sources/1.0`) with the 20 v1 entries, the excluded entries and one review record per active source; a torch-free pydantic validator for the denylist, licence enum and permissions, review records, forbidden prefixes and the 300-character rule, run in CI | §Pattern 1 (strict YAML loader; YAML 1.1 coercion is a real bug source, probed), §Pattern 2 (paths extension), Pitfalls 1–3, 12; pydantic 2.14 is in the venv but not yet a `wsi_ai` dependency |
| KB-02 (I,S,R) | `python -m wsi_ai.knowledge.sources {validate,fetch,pin,check,diff}`: http, PMC efetch (JATS), the NCI glossary API with backoff, manual pins with `--acquired-by`, immutable raw copies with sha256 | §External API facts (efetch, glossary and Europe PMC shapes probed today), §Pattern 3 (fetcher), Pitfalls 4–7 (bot walls answer HTTP 200, no ETag on efetch/glossary, redirects) |
| KB-03 (I,S,R) | Normalisers (cancer.gov/CDC/NHS HTML, JATS, glossary JSON, PDF/DOC) with section rules, `unknown_heading_policy: fail`, the three-layer dosage drop and `exclusions.json` | §Pattern 4 (safe JATS parsing and the `ali:license_ref` licence location), Pitfalls 8–10, the lxml ≥ 6.1.3 XXE fix |
| KB-04 (I,S) | Sectioned chunker (320/420/120), stable `chk_` IDs, `chunk-payload/1.0` | Pitfall 11 (JSON-schema snapshot fragility), §Code Examples (canonical JSON), the `alias_key` prototype (all D-07 pairs reproduced) |
| KB-05 (I,S,R) | Two-level identity, `OllamaEmbedder` (digest pin, `truncate:false`), `FakeHashEmbedder`, locked build, atomic publish, verify, activate/prune, audits including the 20-chunk re-embed (cosine ≥ 0.999) | §Pattern 5 (no-overwrite publish; `os.replace` silently replaces an *empty* target dir, probed), §Pattern 6 (lease via `gpu_session(device="cpu")`), §Pattern 7 (crash-injection driver), Pitfalls 13–17; SPK-02 numbers (CPU ≈ 0.92 s per 320-token passage, GPU not faster) |
| KB-06 (R) | Real index built and activated; corpus report with sources, chunks, EN/VI share and excluded blocks per reason | §Environment Availability (Ollama absent on this host, so R runs on the reference host), runtime estimate ≈ 4.5 min CPU for ≈ 290 chunks |
| KG-01 (I,S) | `kg-schema/1.0` with pydantic: enums, domain/range, unique IDs, no orphans, `next_step` DAG, per-language alias uniqueness; compile resolves every quote to chunk IDs | `alias_key` prototype, Pitfall 18 (quotes vs normaliser drift), stdlib Kahn's algorithm (no networkx, D-01) |
| KG-02 (R) | Curated KG v1: 40–70 nodes, 80–140 edges, NCIt codes, EN/VI names; quotes only from `quote_in_repo` sources; 100% resolution | EVS REST probed: C2926/C3512/C3493 active, **current NCIt is 26.09d, not the pinned 26.08e** (Open Question 2) |
</phase_requirements>

## Summary

Phase 11 is greenfield code on top of seams that **now exist and were read for this research**: Phase 5's `wsi_ai/runtime/{paths,filelock,gpu_lease,gpu_session}.py`, Phase 6's `wsi_ai/privacy.py` and `httpx` core dependency, the Phase 4 `/data/*` ignore block (with `data/knowledge/**` and `data/indexes/**` already pinned as ignored by `test_repo_hygiene.py`) and the accepted ADR-30 bge-m3 pin. Several facts in the CONTEXT's "Existing Code Insights" (verified 2026-09-29) are now stale, for example "runtime/ contains only device.py", "no httpx yet", line numbers in `feature_store.py` and the docs; the planner should treat the corrected table in §Codebase Reality Check as authoritative. Every 11-01 Task 0 row for `runtime/*` will read "reuse (05-04/05-09/05-10)"; nothing is BLOCKED on Phase 5.

The external sources behave differently from what the CONTEXT assumes in a few concrete ways, all probed live on 2026-10-15. (1) PMC efetch returns `<pmc-articleset><article>`, and in 5 of the 6 corpus articles the licence URL is only in `<ali:license_ref>`, not in `<license xlink:href>`. A JATS `<license>` check that reads only `xlink:href` would wrongly fail 5 of 6 sources with `licence_mismatch`. (2) Bot walls answer **HTTP 200 with `text/html`** (NCBI Bookshelf "Checking your browser - reCAPTCHA"), and CDC answered 200 to one client and "Access Denied" to another, so a content-type check alone would pin a challenge page. (3) efetch and the NCI glossary API send no ETag/Last-Modified, so `check` can only re-fetch and compare. cancer.gov does send ETag/Last-Modified, but they change every few days. (4) The current NCIt release is 26.09d, while the CONTEXT pins `ncit_version: "26.08e"`.

Three library and runtime facts change the code. YAML 1.1 via `yaml.safe_load` turns `jurisdiction: NO` into `False`, `source_version: 2025-05-15` into a `date`, and silently keeps the last of duplicate keys; the registry needs a strict loader (prototype below, tested). On Linux, `os.replace(tmp_dir, final_dir)` **silently replaces an empty existing directory**, so the no-overwrite publish must check under the lock that `final` is absent. lxml 6.1.3 (2026-09-02) fixed an XXE default (external parameter entities), so the `rag-build` floor should be `lxml>=6.1.3`. Finally, the index identity (D-35) hashes only normaliser *inputs*, so a bs4/lxml/libxml2/pypdf upgrade can give the same `idx_` with different chunk text (Pitfall 13, Open Question 1).

**Primary recommendation:** Build exactly the D-01 module layout. Reuse Phase 5's paths, lock and lease modules unchanged except the D-05 additive `environ` keyword. Add a strict YAML loader, the ALI-aware JATS licence check and a bot-page content check before anything is pinned. Before planning, settle the four Open Questions: the identity drift guard, the NCIt version, the `gpu_busy` exit code and the CDC/NHS acquisition mode.

## Project Constraints (from CLAUDE.md → AGENTS.md)

`CLAUDE.md` delegates to `AGENTS.md`, `docs/TODO.md` and the task docs. Actionable directives that bind Phase 11 [VERIFIED: AGENTS.md read this session]:

- **One implementation:** algorithms live in `wsi_ai`, the backend orchestrates and `experiments/` imports. **The FastAPI process must not import torch (tested).** Phase 11 modules are torch-free, and D-01's API-safe set must also avoid numpy, httpx, bs4, lxml and pypdf.
- **IDs, never paths, in APIs and artifacts** (`idx_`, `vec_`, `chk_`, `doc_`, `kg_`). Committed files and CLI JSON carry no local paths except the explicit absolute `paths{}` block of a CLI summary (D-06).
- **Paths come from `WSI_*` (absolute only) or the repo root (`wsi_ai.runtime.paths`); never CWD-relative.** Probe: `python -m wsi_ai.runtime.paths --json`.
- **Every GPU consumer holds the lease** (`gpu_session`: lease, unload Ollama, headroom, CUDA init); `gpu_busy` is **exit 5** and there is never a silent CPU fallback. This conflicts with D-06 (`gpu_busy` → exit 4); see Open Question 3.
- **Synthetic fixtures must never be reported as performance** (here: never as corpus statistics, R-23).
- **Never commit secrets, patient data, slides, embeddings or checkpoints.** `vectors.npy` and `chunks.jsonl` stay under the ignored `data/`. Committed corpus reports carry metadata and counts only.
- **Verify code before modifying; docs are navigation aids, not proof.** If code and docs disagree, fix the docs (11-04 Task 9).
- **Development commands:** tests run from `src/ai` with `../backend/.venv/bin/python -m pytest`, and from `src/backend` with `.venv/bin/python -m pytest`.
- `.env.example` is blocked for agents by a deny rule (STATE). The user adds new `WSI_*` keys.

## Architectural Responsibility Map

This project has no browser or SSR tier involved in Phase 11; the tiers are the library, local storage, offline CLIs and external services.

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Text normalisation (`alias_key`, tones) | `wsi_ai.text` library (stdlib only) | — | Shared by Phases 12/13; must be importable by the API process |
| Registry, lock, review records, glossary, KG YAML | Git-tracked `knowledge/` (curated data) | `wsi_ai.knowledge.registry/guards/glossary/kg` (validation) | Human-reviewed, diffable governance; no copyrighted text (G1–G3) |
| Acquisition (fetch/pin/check/diff/verify) | Offline CLI (`wsi_ai.knowledge.sources`) | External services (cancer.gov, NCBI E-utilities, NCI glossary API, Europe PMC) | Never at app start or request time (KB-02); AST-guarded import boundary |
| Raw, staging and normalised documents | Local git-ignored storage `data/knowledge/` | — | Licensed third-party text never enters git (`/data/*`, runtime `check-ignore` guard) |
| Normalisation, sections, dosage, quarantine | `wsi_ai.knowledge.normalizers/*` library | Offline CLI (`cli normalize`) | Deterministic transforms; bs4/lxml/pypdf imported lazily |
| Chunking, payload, KG compile | `wsi_ai.knowledge` library | — | Pure functions over `NormalizedDoc`; byte-identical outputs |
| Embedding | External service: local Ollama (bge-m3) | `wsi_ai.knowledge.embedders` (client) | ADR-28/30: Ollama is external and digest-pinned; the client is loopback only |
| GPU arbitration | `wsi_ai.runtime.gpu_lease`/`gpu_session` (Phase 5) | — | Reused, never re-implemented (R-42) |
| Index store, identity, audits, activation | Local git-ignored storage `data/indexes/rag/` | `wsi_ai.knowledge.index_*` library | Immutable published dirs plus a single `active.json` pointer |
| Verified opener | `wsi_ai.knowledge.index_store` (public) | Phase 12 `wsi_ai.retrieval.index.open_rag_index` (wrapper) | R-46: one implementation of checks 1–12; Phase 12 adds templates and hydration only |
| Corpus report (committed) | `docs/corpus/*.md` | `idx_*/corpus_report.json` | Metadata only; no chunk text |

## Codebase Reality Check (what changed since the CONTEXT's 2026-09-29 snapshot)

| CONTEXT claim (2026-09-29) | Reality on 2026-10-15 | Consequence for plans |
|---|---|---|
| "`src/ai/wsi_ai/runtime/` contains only `device.py`" | `device.py, filelock.py, gpu_lease.py, gpu_session.py, paths.py, __init__.py` exist [VERIFIED: `ls src/ai/wsi_ai/runtime`] | 11-01 Task 0 reads "reuse (05-04)" for paths/filelock, "reuse (05-09)" for `gpu_lease`, "reuse (05-10)" for `gpu_session` |
| "core deps … no pydantic or httpx yet" | `"httpx>=0.27,<1"` is already a core dep [VERIFIED: src/ai/pyproject.toml:11-21, line 20 `"httpx>=0.27,<1",`]; pydantic is still absent from `src/ai/pyproject.toml`; no `wsi_ai` module imports pydantic [VERIFIED: grep] | D-04: add only `"pydantic>=2.6,<3"` (the backend pins `"pydantic>=2.6"`), not httpx |
| venv pydantic 2.13.5, numpy 2.5.3 | pydantic 2.14.0 / pydantic-core 2.50.0, numpy 2.5.3, httpx 0.28.1, PyYAML 6.0.3, networkx 3.7; bs4/lxml/pypdf/soupsieve/qdrant-client **MISSING** [VERIFIED: importlib.metadata in `src/backend/.venv`] | The `rag-build` install (11-02 Task 1, USER approve) is still required |
| pytest addopts `-ra -q` at `:39`, no markers | `addopts = "-ra -q"` at **line 41**; no `markers` [VERIFIED: src/ai/pyproject.toml:39-41]; pytest is **9.1.1** [VERIFIED: `pytest --version`] | The marker edit lands at `:39-41`; no phase has registered `ollama` yet, so 11-01 writes the 13 D-04 text |
| `_env_dir` private resolver | `def _env_dir(var: str, default: Callable[[], Path]) -> Path:` reads `os.environ.get(var)` with **no mapping parameter**; `""` counts as unset [VERIFIED: src/ai/wsi_ai/runtime/paths.py:73-88] | D-05's "add an optional `environ` keyword to the private resolver" is needed. `repo_root()` (`:96-104`) also reads `os.environ` (`WSI_REPO_ROOT`); see Pattern 2 |
| Paths module header | "Later phases extend it in place (for example Phase 11 appends knowledge directories) under the same absolute-only policy and without changing any helper below." [VERIFIED: paths.py:16-18] | Confirms the extend-only contract |
| Paths probe | `main()` prints `resolved_paths_summary(...)` for 14 keys, including `gpu_lock` [VERIFIED: paths.py:318-346]; Phase 5's test asserts `key in data` only [VERIFIED: tests/test_runtime_paths.py:230-251] | Adding `knowledge_dir`, `knowledge_data_dir`, `rag_indexes_dir` keys is safe |
| Phase 5 helper tests | `ENV_HELPERS = [("WSI_DATA_DIR", paths.raw_data_dir), …, ("WSI_EXPERIMENTS_RUNS_DIR", paths.experiments_runs_dir)]` drives `test_env_absolute_override` and `test_relative_env_rejected` [VERIFIED: tests/test_runtime_paths.py:20-30, 70-93] | Append the three knowledge helpers to `ENV_HELPERS` (and `ALL_DIR_VARS` follows) instead of writing parallel tests |
| Parity matrix | `PATH_CONSUMERS = ("backend_settings", "cli_probe", "worker_lock_rule")`; `_apply_value` sets **only** `WSI_JOBS_DIR`; each cell returns a `gpu.lock` outcome; `EXPECTED` must be total (`len(CELLS) >= 18`) [VERIFIED: src/backend/tests/test_paths_parity.py:34-76, 84-92, 187-189] | The `knowledge_settings` row needs its own value-application step (Pattern 2) and 6 new `EXPECTED` rows |
| `feature_store.py` `_FileLock` at `:259-296` with its own flock | `class _FileLock(FileLock):` now subclasses the shared lock [VERIFIED: feature_store.py:259-271]; tmp/lock naming `f".tmp-{self.feature_id}-{uuid.uuid4().hex[:8]}"` / `f".lock-{self.feature_id}"` [VERIFIED: :305-306]; `commit` publishes via `atomic_publish_dir` (which **replaces** an existing dir) | Copy the naming, not `atomic_publish_dir` (CONTEXT already says so) |
| Test isolation | The autouse `_isolate_wsi_env` already sets `WSI_OLLAMA_HOST=http://127.0.0.1:9`, `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR` and says "later phases … extend it in place" [VERIFIED: tests/conftest.py:189-205] | 11-01 extends this fixture (add `WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR` → tmp); D-43's dead-port host already exists |
| Fake Ollama | `tests/fake_ollama.py` serves `/api/version`, `/api/tags`, `/api/ps`, `POST /api/generate` only; `_entry` digest is `"fake-" + name` [VERIFIED: tests/fake_ollama.py:1-7, 87-96] | Network unit tests use `httpx.MockTransport` (D-43). The lease+unload integration test can reuse `FakeOllama`; add `/api/embed` to it only if a subprocess test needs a live socket (kill test) |
| `TaskConfig.label_mapping` at `:53` | The field is at `:59`, `class_names` at `:81`, and `load_task_config(path)` at `:244`; `experiments/configs/tcga_nsclc_luad_lusc.yaml` **exists** with `LUAD: 0`, `LUSC: 1` [VERIFIED: read] | `test_labels_match_task_config` will **run**, not skip |
| Docs anchors (`ARCHITECTURE.md :55-82, :142-154`; `DEV_GUIDE.md :63-81, :83-100`; last ADR is ADR-24) | ARCHITECTURE "AI package" at `:56`, "On-disk artifacts" at `:156`; DEV_GUIDE "Configuration" `:63`, "Testing" `:165`; ADRs run to **ADR-35** (ADR-25 absent) [VERIFIED: grep headings] | 11-04 Task 9 must re-locate the anchors; the ADR numbers are allocated at write time (Pitfall 20) |
| `REPO="/media/Data/…/wsi-cancer-subtyping"` in the plan commands | This host's checkout is `/home/honolulu0630/dev/school/cancer-subtyping`; the CONTEXT path is the reference (Ollama) host | Plans must derive `REPO` from `git rev-parse --show-toplevel`, never hard-code it (Pitfall 19) |

## Standard Stack

### Core (already present; reuse)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python | 3.12.3 (venv); project `>=3.11,<3.15` | Runtime | [VERIFIED: venv `--version`, pyproject `requires-python`] |
| pydantic | 2.14.0 installed (latest 2.14.1) | `sources/1.0`, `ChunkPayload`, KG, glossary models (`extra="forbid", frozen=True`) | Already the backend's validation layer; D-10/D-28 lock it [VERIFIED: venv + `pip index versions`] |
| PyYAML | 6.0.3 | Registry/KG/glossary YAML (strict loader, Pattern 1) | Core dep `PyYAML>=6.0` [VERIFIED: pyproject] |
| httpx | 0.28.1 | fetch + Ollama client, `MockTransport` tests | Core dep since Phase 6; Phase 6's `GdcClient` already uses the transport/sleep/backoff injection pattern [VERIFIED: wsi_ai/datasets/gdc.py:305-361] |
| numpy | 2.5.3 | `vectors.npy` (`<f4`, `allow_pickle=False`), audits | Core dep; `.npy` bytes are deterministic and `mmap_mode="r"` returns a non-writeable memmap [VERIFIED: local probe] |
| stdlib `unicodedata`, `re`, `hashlib`, `zipfile`, `xml.etree` | Python 3.12 (Unicode 15.0.0) | NFC/NFD, regexes, sha256/blake2b, DOCX | D-01/D-07 stdlib-only rule [VERIFIED: `unicodedata.unidata_version` = 15.0.0] |
| Phase 5 runtime | in-repo | `paths`, `FileLock`/`LockBusyError`, `GpuLease`, `unload_ollama_models`, `gpu_session` | R-42 single owner [VERIFIED: files read] |

### Supporting (new optional extra `rag-build`)
| Library | Latest (PyPI, 2026-10-15) | Purpose | When to Use |
|---------|---------|---------|-------------|
| beautifulsoup4 | 4.15.0 (2026-06-07); needs `soupsieve>=1.6.1`, `typing-extensions>=4.0.0` | HTML normaliser (with the lxml parser) | 11-02 HTML profiles; lazy import |
| lxml | 6.1.3 (2026-09-02) | JATS parsing + bs4 parser backend | **Pin `lxml>=6.1.3,<7`**: 6.1.3 fixed LP#2165901, "External parameter entity parsing was allowed by default", and 6.1.2 fixed an iterparse XXE default [CITED: github.com/lxml/lxml/blob/master/CHANGES.txt] |
| pypdf | 6.20.1 (2026-10-12); 6.19.0 (2026-09-16) | PDF text (BYT, StatPearls fallback) | Every recent release carries security fixes, for example 6.20.0 "Limit work per stream (filter count, accumulated decoding work)" and 6.20.1 "Prevent cyclic tree handling" [CITED: github.com/py-pdf/pypdf/blob/main/CHANGELOG.md] |

`soupsieve` 3.0.3 (the latest) declares `requires_python >=3.11.5` [VERIFIED: PyPI JSON]; pip picks an older soupsieve on 3.11.0–3.11.4. This is harmless but worth knowing.

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| bs4 + lxml for HTML | `lxml.html` alone | Fewer deps, but bs4's `select()` CSS selectors match D-22's per-profile `main_selector`/`drop_selectors` design; keep bs4 (locked by D-04) |
| pypdf | pdfminer.six / PyMuPDF | PyMuPDF is AGPL (licence conflict with MIT); pdfminer gives better layout but is heavier; pypdf is locked by D-04 |
| PyYAML strict loader | ruamel.yaml (YAML 1.2, duplicate-key errors built in) | A new dependency; D-03 item 3 chose a lock file precisely to avoid YAML round-tripping. A 25-line `SafeLoader` subclass (Pattern 1) gives the same safety |
| networkx for the DAG check | stdlib Kahn's algorithm | D-01 forbids networkx in Phase 11 modules; Kahn's algorithm is about 15 lines |

**Installation** (11-02 Task 1, gated by USER approval):
```bash
REPO="$(git rev-parse --show-toplevel)"; PY="$REPO/src/backend/.venv/bin/python"
"$PY" -m pip install -e "$REPO/src/ai[ml,dev,rag-build]"
"$PY" -c "import bs4, lxml, pypdf; print(bs4.__version__, lxml.__version__, pypdf.__version__)"
```
`pyproject.toml` extra: `rag-build = ["beautifulsoup4>=4.15,<5", "lxml>=6.1.3,<7", "pypdf>=6.19,<7"]` (the lxml floor is raised from D-04's `>=6.1`; this is a security-motivated tightening the planner should record).

## Package Legitimacy Audit

| Package | Registry | Age | Downloads | Source Repo | Verdict (seam) | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| beautifulsoup4 | PyPI | first release 2013-10-02; 4.15.0 on 2026-06-07 | unknown (PyPI publishes none) | crummy.com/software/BeautifulSoup | SUS (`unknown-downloads` only) | Approved behind the existing USER-approve install checkpoint |
| lxml | PyPI | first release 2007-07-03; 6.1.3 on 2026-09-02 | unknown | github.com/lxml/lxml | SUS (`unknown-downloads` only) | Approved behind the checkpoint; floor 6.1.3 for the XXE fix |
| pypdf | PyPI | first release 2014-05-17; 6.20.1 on 2026-10-12 | unknown | github.com/py-pdf/pypdf | SUS (`too-new`, `unknown-downloads`) | Approved behind the checkpoint. "too-new" refers to the 3-day-old point release, not the project; the user may install 6.19.x/6.20.0 instead |

`gsd query package-legitimacy check --ecosystem pypi` returned SUS for all three only because PyPI exposes no download counts and pypdf's latest upload is 3 days old. All three are 11–19-year-old upstream projects named in D-04 (verified missing on 2026-09-29). None has a `postinstall` concept (PyPI wheels).

**Packages removed due to [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** beautifulsoup4, lxml, pypdf, all for metadata-only reasons. The planner keeps 11-02 Task 1 as a `checkpoint:human-verify` USER approval (it already is "[USER approve]").

## External API Facts (probed 2026-10-15; metadata only, no corpus text saved)

| Service | Fact | Evidence |
|---|---|---|
| Ollama `/api/embed` | Params: `model`, `input` (string or list), `truncate` (**defaults to `true`**; "Returns error if `false` and context length is exceeded"), `options`, `keep_alive` (default `5m`), `dimensions`. Response: `model`, `embeddings[[…]]`, `total_duration`, `load_duration`, `prompt_eval_count` (one total per request, hence D-34 `batch_size=1` for per-chunk counts) | [CITED: github.com/ollama/ollama/blob/main/docs/api.md "Generate Embeddings"] |
| Ollama `/api/tags` | `models[].digest` is bare hex in the docs example (no `sha256:`); `/api/show` examples use `sha256:` | [CITED: same doc]; SPK-02 recorded the pin from `/api/tags` [VERIFIED: experiments/benchmarks/embedder_runtime.json `results.digest` = `"7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab"`] |
| bge-m3 runtime (SPK-02, Ollama 0.32.4) | Over-length input with `truncate:false` gives HTTP 400 `{"error":"the input length exceeds the context length"}`; CPU batch of 16 × ~320 tokens: `per_item_ms` 923.9; default (GPU) placement batch 15497 ms vs CPU 14782 ms (**not faster**); cosine CPU vs GPU min 0.9999874; batched vs single min 0.99999999999 | [VERIFIED: embedder_runtime.json `results.overflow`, `results.batch`, `results.cosine`] |
| PMC efetch `db=pmc&retmode=xml` | Root `<pmc-articleset>` with a DOCTYPE pointing to an **external DTD** (`https://dtd.nlm.nih.gov/ncbi/pmc/articleset/nlm-articleset-2.0.dtd`), one `<article>` with `<body>` for all 6 corpus PMCIDs; licence: `<ali:license_ref>` (`http://www.niso.org/schemas/ali/1.0/`) present in all 6, `<license xlink:href>` present **only** for PMC5581350; CC BY 4.0 ×5 and CC BY-NC 4.0 for PMC8141968; `X-RateLimit-Limit: 3`; **no ETag/Last-Modified**; PMC8525055's `pmcid-ver` is `PMC8525055.2`; sizes 99–231 KB | [VERIFIED: live probe script, metadata printed only] |
| NCI Glossary API v1 | `GET /Terms/search/{dictionary}/{audience}/{language}/{query}?matchType=Begins\|Contains\|Exact&size&from`; `GET /Terms/{dictionary}/{audience}/{language}/{id}?useFallback`; audience enum `Patient`, `HealthProfessional`; result fields `termId`, `termName`, `definition{html,text}`, `pronunciation{key,audio}`, `media`, `otherLanguages`; no ETag/Last-Modified | [VERIFIED: swagger.json at webapis.cancer.gov/glossary/v1 + live call] |
| Europe PMC REST | `search?query=PMCID:PMCxxxx&resultType=core&format=json` → `pubTypeList.pubType[]` (a retracted paper lists `"Retracted Publication"`) and `commentCorrectionList.commentCorrection[].type` with values seen: `"Retraction in"`, `"Erratum in"`, `"Erratum for"`, `"Comment on"`; the 2 corpus papers sampled have none today | [VERIFIED: live queries] |
| NCI EVS REST | `GET https://api-evsrest.nci.nih.gov/api/v1/concept/ncit/{code}?include=minimal` → `{code,name,terminology,version,conceptStatus,leaf,active}`; C2926 "Lung Non-Small Cell Carcinoma", C3512 "Lung Adenocarcinoma", C3493 "Lung Squamous Cell Carcinoma", all `active`; **latest NCIt = `26.09d` (2026-09-28)** | [VERIFIED: live calls + `/metadata/terminologies?terminology=ncit&latest=true`] |
| cancer.gov HTML | 200 with ETag (e.g. `"1791404112-gzip"`) and Last-Modified (07–13 Oct 2026, i.e. changes within days); PDQ HP page ≈ 820 KB | [VERIFIED: live probe] |
| CDC | One client got 200 (53 KB), curl got 409 bytes "Access Denied" (Akamai) | [VERIFIED: live probe]; manual acquisition stays (D-16) |
| NCBI Bookshelf (StatPearls) | **HTTP 200** with title "Checking your browser - reCAPTCHA" (21 KB) | [VERIFIED: live probe]; manual acquisition stays |
| NHS | 200, no ETag, page shows "Page last reviewed: 20 August 2026 / Next review due: 20 August 2029" | [VERIFIED: live probe]; the reviewed date suits `source_version` |

## Architecture Patterns

### System Architecture Diagram

```
 [curator edits knowledge/*.yaml|md] ──► sources validate (registry+lock+reviews+guards+KG schema) ──► exit 0/2
                                                    │
     online, CLI only ──────────────────────────────┼──────────────────────────────────────────────
 cancer.gov / NHS ──http──┐                         │
 NCBI efetch (JATS) ──────┼─► fetch ─► data/knowledge/staging/<id>/<ts>/{file,fetch.json}
 NCI glossary API ────────┘      (UA, rate limit, size cap, host/redirect check, bot-page check)
 manual file (CDC, StatPearls, BYT, NHS fallback) ──┐
 repo file (first-party md) ────────────────────────┼─► pin ─► data/knowledge/raw/<id>/<ver>/{file,fetch.json}
                                                    │          + knowledge/sources.lock.yaml (atomic, sorted)
     offline from here ─────────────────────────────┼──────────────────────────────────────────────
                                   sources verify (read-only re-hash vs lock)
                                                    │
 raw ─► format normaliser (html|jats|glossary_json|pdf|docx|md) ─► section rules (unknown heading ⇒ FAIL)
     ─► dosage layer 2 + quarantine ─► NormalizedDoc + exclusions.json  (data/knowledge/normalized/…)
                                                    │
                     sectioned chunker ─► ChunkPayload[] (chk_ ids, spans into full_text)
                                                    │
 knowledge/kg/*.kg.yaml ─► validate_kg ─► resolve_quote (exactly once) ─► compile_kg ─► kg.json
                                                    │
 identities: vec_ (content+rules+chunker+embedder) ─┴─ idx_ (vec_ + payload + KG + query template)
                                                    │
     idx exists & public verify OK? ──yes──► no-op "already_built"
                 │ no
     lock .lock-idx_* ─► vectors: reuse same vec_ (sha + chunk-list check)  OR
                                  GpuLease ─► unload Ollama ─► OllamaEmbedder /api/embed (truncate:false)
                 ─► write .tmp-idx_*-<8hex>/ (status: verifying)
                 ─► verify_staged_index (checks 3–10, 12-spec) ─► audits (dosage 0, registry 0, coverage 0,
                    kg 1.0, re-embed ≥ 0.999) ─► manifest status: completed ─► fsync ─► rename (no overwrite)
                 ─► public verify_index on final ─► summary JSON
                                                    │
 index activate (verify + audits + fixture policy) ─► active.json (atomic, .lock-active)
                                                    │
 consumers: Phase 12 open_rag_index ─► open_verified_index (checks 1–12) ─► Qdrant hydration (Phase 12)
```

### Recommended Project Structure
```
src/ai/wsi_ai/text/{__init__,normalize}.py            # stdlib only (R-31)
src/ai/wsi_ai/knowledge/
├── __init__.py                 # docstring + version constants only
├── errors.py settings.py canonical.py ids.py         # API-safe foundation
├── registry.py guards.py glossary.py _yaml.py         # _yaml = strict loader (Pattern 1; internal helper)
├── sources.py cli.py fetch.py                        # CLIs; fetch imported only by these two (AST test)
├── normalizers/{__init__,model,sections,html,jats,glossary_json,pdf,docx,markdown,run}.py
├── dosage.py quarantine.py payload.py chunking.py quotes.py kg.py
├── embedders.py identity.py index_files.py _index_checks.py index_store.py index_build.py
├── audits.py report.py index_refs.py
└── testing/{__init__,synthetic,index_corruptions}.py + testing/corpus/**   (package data)
knowledge/   (git)  README.md sources.yaml sources.lock.yaml CHANGELOG.md reviews/ glossary/ firstparty/ kg/
data/knowledge/{raw,staging,normalized}/   data/indexes/rag/   (ignored)
src/ai/tests/test_text_*.py test_knowledge_*.py  fixtures/knowledge/**
```
`_yaml.py` is one possible "internal helper split" (Claude's discretion). It keeps the loader in one place for registry, KG and glossary.

### Pattern 1: Strict YAML loader for curated files
**What:** A `yaml.SafeLoader` subclass that (a) rejects duplicate mapping keys, (b) drops YAML 1.1 timestamp coercion and (c) accepts only `true`/`false` as booleans.
**Why:** `safe_load` was probed on this venv: `jurisdiction: NO` → `False`, `source_version: 2025-05-15` → `datetime.date`, `flag: off` → `False`, `ncit_version: 26.08` → `float 26.08`, and `dup: 1` / `dup: 2` → `2` silently [VERIFIED: local probe]. Pydantic then fails `source_version` with `string_type`, or worse, accepts a wrong bool. Floats such as `26.08` still need quoting; add a guard test so that every version-like field in the repo YAML is a `str`.
**Example:** see Code Examples §1 (prototype run on PyYAML 6.0.3: dup keys rejected; `NO`, `2025-05-15` and `off` stay strings).

### Pattern 2: Extending `wsi_ai.runtime.paths` with an `environ` mapping (R-42, D-05)
**What:** Add `environ: Mapping[str, str] | None = None` as a keyword to `_env_dir` (default `os.environ`), then append three helpers that call it. Leave every Phase 5 helper's signature and behaviour unchanged.
```python
# Source: pattern derived from src/ai/wsi_ai/runtime/paths.py:73-88 (existing resolver)
def _env_dir(var: str, default: Callable[[], Path], environ: Mapping[str, str] | None = None) -> Path:
    value = (os.environ if environ is None else environ).get(var)
    ...  # unchanged body

def knowledge_dir(environ: Mapping[str, str] | None = None) -> Path:
    """Curated registry: ``$WSI_KNOWLEDGE_DIR`` or ``<repo>/knowledge``."""
    return _env_dir("WSI_KNOWLEDGE_DIR", lambda: repo_root() / "knowledge", environ)

def knowledge_data_dir(environ: Mapping[str, str] | None = None) -> Path:
    return _env_dir("WSI_KNOWLEDGE_DATA_DIR", lambda: data_root() / "knowledge", environ)

def rag_indexes_dir(environ: Mapping[str, str] | None = None) -> Path:
    return _env_dir("WSI_INDEXES_DIR", lambda: data_root() / "indexes" / "rag", environ)
```
- `repo_root()`/`data_root()` keep reading `os.environ` (`WSI_REPO_ROOT`). Document that the mapping governs only the three knowledge variables; do not change `repo_root()`'s signature (D-05 forbids it).
- Add the three keys to `main()`'s summary and to `ENV_HELPERS` in `tests/test_runtime_paths.py`. Phase 5's existing parametrised tests then cover them, including "message names the variable, never the value".
- Consider adding the three variables to `_DIR_ENV_VARS` (paths.py:46-55) so `relative_to_repo()` labels knowledge paths as `$WSI_KNOWLEDGE_DATA_DIR/...`. This is additive; record it if done.
- **Parity row:** `_apply_value` only sets `WSI_JOBS_DIR` (test_paths_parity.py:84-92). The `knowledge_settings` cell must also set `WSI_KNOWLEDGE_DIR`, `WSI_KNOWLEDGE_DATA_DIR` and `WSI_INDEXES_DIR` to the same value kind (`unset` → delenv, `absolute` → `base/<name>`, `relative` → `rel/<name>`). It calls `KnowledgeSettings.from_env()` (refused → `("refused","path_config")`) and returns `("accepted", paths.gpu_lock_path())`, the lock its builds would take. Its `EXPECTED` rows mirror `cli_probe`. Settings-vs-helper equality goes in `test_knowledge_settings_match_paths_helpers` (src/ai), so the gpu.lock matrix stays one-dimensional.

### Pattern 3: Fetcher (http / efetch / api) with injected transport, clock and sleep
- Mirror `GdcClient` (wsi_ai/datasets/gdc.py:305-361): the constructor takes `transport: httpx.BaseTransport | None`, `sleep`, `clock` and `backoff_s`; tests pass `httpx.MockTransport` and a fake clock (D-43 `test_efetch_params_rate_and_jats_checks` "≥ 0.34 s spacing via an injected clock").
- **Size cap on decoded bytes, streamed:** `with client.stream("GET", url) as r: for chunk in r.iter_bytes(): total += len(chunk); if total > cap: raise FetchError("too_large")`. httpx decodes gzip transparently, so streaming is what protects against decompression bombs [ASSUMED: standard httpx behaviour].
- **Redirects:** D-18 sets `follow_redirects=True`. Then assert that `urlsplit(str(r.url)).hostname` is the entry's `url`/`alt_urls` host (the same rule as V12 for the pin), and record `final_url`. Phase 6's GDC client sets `follow_redirects=False` for safety, so state the difference explicitly.
- **Bot and challenge pages:** HTTP 200 + `text/html` is not proof of content (NCBI reCAPTCHA page, CDC Akamai). Refuse a staging write when the profile's `main_selector` (or a per-source expected `<title>` substring) is absent. The closest existing reason is `FetchError("content_type")`, or add a reason; see Open Question 4.
- **efetch acceptance:** `pmc-articleset/article` exists, `article-id[@pub-id-type="pmcid"]` equals `PMC<digits>` (also record `pmcid-ver`), `<body>` exists, and a licence is found (Pattern 4). Without an api_key stay at ≤ 3 req/s (`X-RateLimit-Limit: 3` observed); `WSI_NCBI_API_KEY` raises it to 10 req/s [ASSUMED: A5; the NCBI docs page sat behind a bot check, so only the observed header backs the 3 req/s figure].
- **Glossary API:** `matchType=Exact` exists and can replace the "Begins + exact-name pick" two-step. Either is fine; the bundle must be sorted by `termId` and keep `definition.text` only (the payload also carries audio and media URLs).

### Pattern 4: Safe JATS parsing and licence extraction
```python
# Source: lxml CHANGES.txt (6.1.2/6.1.3 XXE fixes) + live efetch probe (ALI license_ref)
from lxml import etree
ALI = "http://www.niso.org/schemas/ali/1.0/"
XLINK = "http://www.w3.org/1999/xlink"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                          huge_tree=False, remove_comments=True)

def jats_article(raw: bytes) -> etree._Element:
    root = etree.fromstring(raw, parser=_PARSER)           # DOCTYPE names an external DTD; never fetched
    art = root if root.tag == "article" else root.find("article")   # efetch wraps in <pmc-articleset>
    if art is None:
        raise FetchError("not_jats")
    return art

def jats_licence_urls(art) -> list[str]:
    urls = [e.text.strip() for e in art.iter(f"{{{ALI}}}license_ref") if e.text]
    urls += [l.get(f"{{{XLINK}}}href") for l in art.iter("license") if l.get(f"{{{XLINK}}}href")]
    return sorted({u.rstrip("/").replace("http://", "https://") for u in urls})
```
Compare the normalised URL set with `licence.url` (and/or map it to a `LICENCE_IDS` value). `licence_mismatch` fires when the set does not contain the expected licence, or contains a different CC licence. Reading only `<license xlink:href>` would fail 5 of 6 real sources.

### Pattern 5: No-overwrite atomic publish
- On Linux, `os.replace(src_dir, dst)` succeeds onto a missing `dst`, **silently replaces an empty `dst` directory**, and raises `OSError(ENOTEMPTY=39)` for a non-empty one [VERIFIED: local probe, Python 3.12.3].
- Under `.lock-idx_<id>`: if `final` exists in any form, stop (no-op if it verifies, else `index_exists_invalid`). Only then `os.rename(tmp, final)`.
- fsync every file, the tmp dir (`fd = os.open(d, os.O_RDONLY)`; `os.fsync(fd)`) and `indexes_dir` after the rename.
- Python has no `RENAME_NOREPLACE` (renameat2) wrapper [ASSUMED: not in stdlib `os` as of 3.12], so the lock is the guard.

### Pattern 6: Lease and unload for the build (reuse `gpu_session`, no CUDA)
`gpu_session(device=..., mode=..., holder_kind, holder_id, purpose, ollama_host=...)` takes the lease when `lease_required(device, mode)` is true. It unloads Ollama, and runs the VRAM headroom check and CUDA init **only** when `_targets_cuda(device)`. `lease_required` accepts only `"cpu"`, `"cuda"`, `"cuda:N"` and `"auto"` and raises `GpuLeaseConfigError` otherwise [VERIFIED: gpu_lease.py:469-492]. Phase 11's `--device cpu|gpu` describes **Ollama's** placement, not this process. So call it like this:
```python
# Source: src/ai/wsi_ai/runtime/gpu_session.py:101-155 (contract), D-37
from wsi_ai.runtime.gpu_session import gpu_session
if not req.gpu_lease and req.device != "cpu":
    raise ConfigError("gpu_lease_off_requires_cpu")          # R-26, checked before anything else
with gpu_session(device="cpu",                               # this process never touches CUDA
                 mode="on" if req.gpu_lease else "off",
                 holder_kind="cli", holder_id=f"kb_index_build:{index_id}",
                 purpose="kb_index_build", ollama_host=settings.ollama_host,
                 wait_s=req.lease_wait_s) as session:
    embedder.verify(); vectors = embedder.embed_documents(texts)
```
`gpu_session` imports torch only inside `_torch_cuda_available` (device `"auto"`) and `release_cuda_memory` runs only when torch is already imported, so this path stays torch-free [VERIFIED: gpu_session.py:1-18, 101-155]. Pass `settings.ollama_host` explicitly, because `resolve_ollama_host` falls back to `os.environ["WSI_OLLAMA_HOST"]`, not the build's `environ` mapping [VERIFIED: gpu_lease.py:258-266]. `GpuLease.acquire(timeout_s=0.0)` is the class default (fail fast) and `gpu_session`'s `wait_s` defaults to `DEFAULT_LEASE_WAIT_S = 1800.0`; choose the wait explicitly.

### Pattern 7: Crash injection and the kill test (SC-3)
Drive a real build in a **subprocess**: `[sys.executable, "-c", DRIVER, stage, out_root]`. The driver replaces `wsi_ai.knowledge.index_build._publish_checkpoint` with `lambda s: os.kill(os.getpid(), signal.SIGKILL) if s == stage else None` and calls `testing.build_synthetic_index`. For `test_kill_mid_embed_leaves_only_tmp`, the driver injects a slow `FakeHashEmbedder` subclass, and the parent sends `SIGKILL` once a `.tmp-idx_*` dir appears. Afterwards assert the directory listing equals `{".tmp-idx_…", ".lock-idx_…"}`; the kernel releases the flock on death [VERIFIED: filelock.py:7-11 "the kernel drops the lock when the holder dies"]. Then a fresh build succeeds and `index prune --clean-tmp --min-age-hours 0 --apply` removes the leftovers.

### Anti-Patterns to Avoid
- **Running the public opener on `.tmp-*`:** it must refuse (R-46). Only `verify_staged_index` touches staging.
- **`atomic_publish_dir` for indexes:** it replaces an existing published dir.
- **`scan_public_payload` over index files:** `URL_OR_DOI` flags every `url`, `licence.url` and `citation.text`, and `PATH_LIKE` flags any `data/` token and `*.csv` names, which can occur in clinical prose [VERIFIED: privacy.py:60-77]. 06-REVIEW also lists open "fails open" gaps in that scanner (STATE). For `test_no_paths_in_index_files`, use `wsi_ai.runtime.paths.assert_no_absolute_paths` (pointer-only messages, paths.py:270-290) on the manifest, `sources.json` and the report, plus a narrow scan for the build's own tmp-root string.
- **`json.dumps` without `ensure_ascii=False, sort_keys=True, separators=(",", ":")`** for `chunks.jsonl`/`kg.json`: byte identity breaks.
- **Pinning anything fetched before the dry-run normalise:** a challenge page normalises to `empty_document` only if the normaliser is strict, so check at fetch time too.
- **Using `lease_required(device="gpu")`:** it raises `GpuLeaseConfigError` (unsupported device).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| File locking / crash-safe locks | a new flock helper or `runtime/locks.py` | `wsi_ai.runtime.filelock.FileLock`, `LockBusyError` | R-42 single owner; kernel-released flock [VERIFIED: filelock.py] |
| GPU arbitration, Ollama unload | custom `/api/generate keep_alive:0` calls | `gpu_session` / `GpuLease` / `unload_ollama_models` | Holder sidecar, foreign-model warnings and loopback-only host checks already exist and are tested |
| Repo-rooted env paths | `Path.cwd()`, a new resolver | `wsi_ai.runtime.paths` (+ D-05 helpers) | XR-08 parity matrix |
| Absolute-path leak check in artifacts | regex of your own | `paths.assert_no_absolute_paths` | Pointer-only messages; tested |
| XML entity safety | string pre-filtering of DOCTYPE | lxml `XMLParser(resolve_entities=False, no_network=True, load_dtd=False)` on ≥ 6.1.3 | Upstream-fixed XXE defaults |
| HTML parsing / CSS selection | regex HTML stripping | bs4 + lxml `select()` | Selector-driven profiles (D-22) |
| PDF decoding | custom stream decoding | `pypdf.PdfReader(...).pages[i].extract_text()` | Filters, fonts and security limits upstream |
| HTTP retries, mocking | ad-hoc `urllib` loops | `httpx.Client(transport=…)` + `MockTransport`, as in Phase 6 `GdcClient` | Deterministic tests, no sockets |
| Tests needing an Ollama socket | a new server | `tests/fake_ollama.py` (extend in place) | Already used by the lease/session tests |
| Canonical JSON identity hashing | per-module `json.dumps` variants | one `knowledge.canonical.canonical_json_bytes` | One byte format for `chunks.jsonl`, `kg.json` and fingerprints |

**Key insight:** every hard problem in this phase (locks, leases, path policy, XML safety, PDF decoding) already has a hardened implementation either in Phase 5's runtime or upstream. The phase's own novelty is governance logic and deterministic data transforms, which are pure functions and easy to test exhaustively.

## Common Pitfalls

### Pitfall 1: YAML 1.1 type coercion and silent duplicate keys
**What goes wrong:** `NO` → `False`, unquoted dates → `date`, `off` → `False`, `26.08` → float, and duplicate keys overwrite silently.
**Why it happens:** PyYAML implements YAML 1.1 implicit resolvers.
**How to avoid:** Use the Pattern 1 loader for every curated file (registry, lock, reviews front matter, glossary, KG), plus pydantic `str` fields with regexes.
**Warning signs:** `string_type` validation errors on dates; a jurisdiction of `False`.

### Pitfall 2: The `environ` mapping does not cover `repo_root()`
**What goes wrong:** A test passes `environ={"WSI_REPO_ROOT": …}` and expects the knowledge default to move; it does not, because `repo_root()` reads `os.environ`.
**How to avoid:** Document that the mapping governs the three knowledge variables only; tests use `monkeypatch.setenv` for `WSI_REPO_ROOT`.

### Pitfall 3: Parity row shape
**What goes wrong:** A `knowledge_settings` row added to `PATH_CONSUMERS` without `EXPECTED` rows fails `test_expected_table_is_total`, and with only `WSI_JOBS_DIR` varied it tests nothing about the knowledge variables.
**How to avoid:** Use the Pattern 2 cell design and add 6 `EXPECTED` rows mirroring `cli_probe`.

### Pitfall 4: Bot walls answer HTTP 200
**What goes wrong:** A reCAPTCHA or Akamai page gets staged and pinned as the source.
**How to avoid:** Run a profile-marker check at fetch time; `pin` requires a successful dry-run normalise in the curator loop; the review records the sha.
**Warning signs:** small byte counts (409 B, 21 KB) and titles such as "Checking your browser".

### Pitfall 5: `check` always says "changed"
**What goes wrong:** cancer.gov Last-Modified moves within days; efetch and the glossary API have no validators, so a raw sha compare flags churn.
**How to avoid:** `check` reports `changed` from the raw sha, and `diff` (the normalised comparison) decides re-review. Document that `changed` ≠ content change.

### Pitfall 6: JATS licence location
**What goes wrong:** `licence_mismatch` fires on 5/6 sources because `<license>` lacks `xlink:href`.
**How to avoid:** Pattern 4 (ALI `license_ref` first).

### Pitfall 7: XXE / external DTD fetch on efetch XML
**What goes wrong:** efetch XML declares an external DTD; a permissive parser (or lxml < 6.1.3 with parameter entities) may load it.
**How to avoid:** Use the explicit safe parser and the `lxml>=6.1.3` floor; never pass `load_dtd=True`.

### Pitfall 8: Drug-list drop removes biomarker prose
**What goes wrong:** "EGFR TKIs such as gefitinib, erlotinib, osimertinib" (≥ 3 lexicon hits) drops whole biomarker paragraphs in the NCI biomarker and KCPSG sources, starving `typically_tested_for` edges of quotes.
**How to avoid:** This is by design (dosage safety wins). Surface `block:drug_list` counts per source in the dry run, and choose KG quotes from the surviving blocks; `kg find-quote` shows `in_excluded_block` hints in the same process.
**Warning signs:** KG shortfall below 80 edges.

### Pitfall 9: Regex `\b` and Unicode
**What goes wrong:** Python `str` regexes are Unicode-aware, so `\bliều\b` works, but `(?!\w)` after `m²` treats `²` as alphanumeric.
**How to avoid:** Keep the D-24 mandatory positive and negative examples as parametrised tests (D-24 lists them), plus `500 mg/m²)` and `mg/m2,`.

### Pitfall 10: PDF extraction drift across pypdf versions
**What goes wrong:** pypdf changes extraction (for example 6.19.0 "Arabic-Indic digits are reversed during text extraction" fix), so a fresh normalise on another machine yields different `full_text`.
**How to avoid:** Record parser versions in `NormalizedDoc.stats`/manifest runtime, and see Pitfall 13 / Open Question 1.

### Pitfall 11: JSON-schema snapshot breaks on a pydantic upgrade
**What goes wrong:** `test_json_schema_snapshot` and the `PAYLOAD_SCHEMA` version pin hash `model_json_schema()`, whose output (titles, `additionalProperties`, `$defs` naming) can change between pydantic minors [ASSUMED].
**How to avoid:** Snapshot a projection (field names, types, required, enums), or record the pydantic minor in the pin file and give a clear failure message.

### Pitfall 12: `ollama` marker deselection hides tests
**What goes wrong:** With `addopts = "-ra -q -m 'not ollama'"`, `pytest tests/test_knowledge_live_ollama.py` (without `-m ollama`) deselects everything and **exits 5** ("no tests collected"). A CLI `-m ollama` does override the addopts `-m` [VERIFIED: scratch project on pytest 9.1.1: default → "1 passed, 1 deselected"; `-m ollama` → live test selected; node-id selection without `-m` → exit 5].
**How to avoid:** Every live-test command in plans carries `-m ollama`; suite counts in AGENTS.md will now show "N deselected".

### Pitfall 13: The index identity hashes inputs, not outputs
**What goes wrong:** D-35 `content_fingerprint` = sorted `(source_id, source_sha256, rules_fingerprint, title, language)` + versions. A different bs4/lxml/libxml2/pypdf (or Python `unicodedata`) yields different chunk text with the **same** `vec_`/`idx_`. Step 4's "exists and verifies → no-op" then returns an index whose chunks differ from what this run computed (the Phase 18 clean-clone rebuild on another machine). Step 6's reuse path is safe because it checks `chunk_id_list_sha256`.
**How to avoid:** See Open Question 1. Recommended: include each source's `full_text_sha256` (already computed before step 3) in `content_fingerprint`, or at minimum compare the run's `chunk_id_list_sha256` with the existing manifest before a no-op and raise `index_exists_invalid` on mismatch.

### Pitfall 14: `gpu_busy` exit code and output channel diverge from Phase 5
**What goes wrong:** Phase 5's CLIs exit **5** with stderr JSON `{"error":"gpu_busy",...}` (`GPU_BUSY_EXIT_CODE = 5`, gpu_session.py:49; AGENTS.md), while D-06 / 12 D-35 use exit **4** with stdout JSON and 5 = internal error.
**How to avoid:** Pick one per CLI family deliberately (Open Question 3) and test it (`test_exit_codes_and_json_shape`).

### Pitfall 15: Re-embed audit and real non-determinism
**What goes wrong:** Real Ollama vectors differ slightly per run (CPU vs GPU min cosine 0.9999874 in SPK-02), so `vectors.npy` sha differs between two real builds with the same `idx_`.
**How to avoid:** Never assert byte-identical real vectors (only fake-embedder builds are byte-identical, `test_two_roots_byte_identical_files`); the re-embed audit uses cosine ≥ 0.999 on CPU options. Phase 18 R06 compares `idx_`, not file shas.

### Pitfall 16: `--device gpu` buys nothing for bge-m3 here
**What goes wrong:** Planning the real build "≈ 1 min on GPU" (CONTEXT E-estimate).
**Reality:** SPK-02 measured the default (GPU) placement batch at 15497 ms vs CPU 14782 ms for 16 passages. Budget ≈ 290 × 0.92 s ≈ 4.5 min on CPU, plus the 20-chunk re-embed.
**How to avoid:** Default the real build to `--device cpu` (the lease is still taken, D-37).

### Pitfall 17: Fixture raw files inside a `knowledge/` tree trip guard G1
**What goes wrong:** If `testing/corpus/` stores synthetic `.html/.xml/.pdf` raws under its `knowledge/` subdir, `sources validate` on the copied corpus fails `forbidden_file_type`.
**How to avoid:** Keep synthetic raws outside the corpus's `knowledge/` dir (for example `testing/corpus/raw_specs/`) and pin them into a tmp `raw/` root.

### Pitfall 18: Quotes break on normaliser changes
**What goes wrong:** Changing a `drop_selector` or the citation-marker regex shifts `full_text`, and a curated quote no longer matches exactly once.
**How to avoid:** Freeze normaliser rules before KG curation (11-02 R done before 11-03 Task 6); the loud `unresolved_evidence` failure is intended.

### Pitfall 19: Hard-coded `REPO` path from the CONTEXT
**What goes wrong:** Plan commands reference the reference host's `/media/Data/...` path, but this checkout is `/home/honolulu0630/dev/school/cancer-subtyping`.
**How to avoid:** Use `REPO="$(git rev-parse --show-toplevel)"` in every command block.

### Pitfall 20: ADR number collisions with parallel phases
**What goes wrong:** D-44 asks for 5 ADRs "at the next free numbers". Phase 7 is being planned concurrently and may take ADR-36+.
**How to avoid:** Allocate numbers when 11-04 Task 9 writes them (grep `^## ADR-` first) and never hard-code "ADR-36..40" in plans.

## Code Examples

### 1. Strict curated-YAML loader (prototype run on PyYAML 6.0.3)
```python
# Source: research prototype /tmp/gsd-research-11/scripts/probe_loader.py (run 2026-10-15)
import re, yaml

class StrictLoader(yaml.SafeLoader):
    pass

StrictLoader.yaml_implicit_resolvers = {
    ch: [(t, rx) for t, rx in rs if t not in ("tag:yaml.org,2002:timestamp", "tag:yaml.org,2002:bool")]
    for ch, rs in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
StrictLoader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$"), list("tf"))

def _no_dup_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)

StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dup_mapping)
# yaml.load(text, Loader=StrictLoader) -> {'jurisdiction': 'NO', 'source_version': '2025-05-15', 'flag': 'off', 'ok': True}
```
Note: the loader error message contains the key, never a value; map it to `RegistryError([RegistryIssue("yaml_invalid", None, "<file>:<line>")])` (an issue code the planner adds to the V-list).

### 2. `alias_key` and the tone table (scratch prototype; all D-07 contract pairs reproduce)
The prototype at `/tmp/gsd-research-11/scripts/probe_alias.py` implements D-07 literally and reproduces all of the following with 0 mismatches [VERIFIED: run on Python 3.12.3]: TTF-1 ×5 → `ttf1`, `pdl1`, `ck56`, `napsin a`, `egfr/alk/ros1`, `ki67`, `nkx21`, `met exon14`, `… factor1`, hóa mô miễn dịch (NFC, NFD and title case), `thủy`, `khỏe`, `quý`/`hoàng`/`ngoài` unchanged, p40 ≠ p400, stripped key `hoa mo mien dich`. Implementation notes from the prototype:
- the tone table has exactly 45 entries when built as {oa, oe, uy} × 5 tones × {lower, UPPER, Capitalised};
- the "word-final" condition is `(?!\w)` and the "not after q" condition is `(?<![qQ])`;
- step 4's "letters-only" test is `str.isalpha()`, which is true for Vietnamese letters.

### 3. Canonical JSON and ids
```python
# Source: D-27/D-36 + json stdlib
def canonical_json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")

def compute_chunk_id(source_id: str, section_path: Sequence[str], text: str, dup_index: int = 1) -> str:
    parts = [source_id, "\x1e".join(section_path), unicodedata.normalize("NFC", text)]
    if dup_index > 1:
        parts.append(f"#{dup_index}")
    return "chk_" + hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]
```

### 4. Europe PMC retraction/correction classification (for `check`)
```python
# Source: live Europe PMC REST responses (2026-10-15)
def classify_epmc(result: dict) -> str:
    pub_types = {t.casefold() for t in (result.get("pubTypeList") or {}).get("pubType", [])}
    cc_types = {c.get("type", "").casefold()
                for c in (result.get("commentCorrectionList") or {}).get("commentCorrection", [])}
    if "retracted publication" in pub_types or "retraction in" in cc_types:
        return "retracted"
    if cc_types & {"erratum in", "correction in", "expression of concern in"}:
        return "correction_notice"
    return "unchanged"
```
`"correction in"` and `"expression of concern in"` were not observed today [ASSUMED]; keep them, but test with recorded JSON (D-20 already requires recorded fixtures).

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| lxml resolving external entities by default | `resolve_entities='internal'` default (5.0); iterparse fixed in 6.1.2; external parameter entities fixed in 6.1.3 | lxml 5.0 → 6.1.3 (2026-09-02) | Floor `lxml>=6.1.3`; still pass explicit safe options |
| Ollama `/api/embeddings` (single prompt) | `/api/embed` with `input` list, `truncate`, `dimensions`, multimodal entries | Ollama current docs | Use `/api/embed` only; never send `dimensions` (it would change the vector) |
| NCIt 26.08e (CONTEXT, verified 2026-09-28) | NCIt 26.09d (latest, 2026-09-28 release date) | monthly | `ncit_version` must reflect the EVS answer at curation time |
| pypdf 6.19 floor | 6.20.x adds per-stream work limits and cycle guards | 2026-10-09/12 | Prefer the newest 6.x at install; keep the floor |

**Deprecated/outdated:** CODEBASE-INTEGRATION §4's `kb/`, `data/kb`, `wsi_ai/rag`, `kbi_`, `vectors.h5` (superseded, D-03 item 10). Phase 4 spike client `experiments/spikes/ollamalib.py` is experiments-only; Phase 11 writes its own `OllamaEmbedder` (no imports from `experiments/`).

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | httpx `stream()`+`iter_bytes()` yields decoded (gunzipped) bytes, so a streamed cap protects against decompression bombs | Pattern 3 | Cap counts compressed bytes; a bomb could exceed memory. Test with a MockTransport gzip body |
| A2 | Python 3.12 `os` has no `RENAME_NOREPLACE` wrapper | Pattern 5 | Harmless: the lock-guarded pre-check is needed anyway |
| A3 | `model_json_schema()` output can change between pydantic minors | Pitfall 11 | Snapshot churn only |
| A4 | Europe PMC uses `"Correction in"` / `"Expression of concern in"` comment types | Code Example 4 | Missed correction notice; recorded-JSON tests mitigate |
| A5 | NCBI's E-utilities limit is 3 req/s without a key and 10 with one (the docs page was behind a bot check; the `X-RateLimit-Limit: 3` header was observed) | Pattern 3 | Throttling (HTTP 429), handled by the backoff |
| A6 | Ollama accepts `keep_alive` as the string `"0"` or `"2m"` (Go duration) as well as int `0`; Phase 5 uses int `0` | Pitfall/Phase 12 note | A 400 on the final build call; send int `0` for unload semantics to be safe |

## Open Questions

1. **Index identity vs parser drift (Pitfall 13).**
   - What we know: D-35 hashes inputs only; parser libraries are not inputs; step 6 reuse is guarded, step 4 no-op is not.
   - What's unclear: whether the user wants `idx_` to change when a parser upgrade changes text.
   - Recommendation: add `full_text_sha256` per source to `content_fingerprint` (D-35 amendment, recorded in the D-44 ADR 5). Cheap, and it makes "same `idx_` ⇒ same chunks" true. Minimum fallback: the step-4 `chunk_id_list_sha256` comparison.
2. **NCIt version pin.**
   - What we know: the CONTEXT pins `"26.08e"`, EVS now serves `26.09d`, and the three subtype codes are active in both.
   - Recommendation: set `ncit_version` to the EVS `version` returned during 11-03 curation (quoted string); the curation script records it. Do not hard-code it in `kg.py`.
3. **`gpu_busy` exit code for knowledge CLIs.**
   - What we know: D-06/12 D-35 say 4 (stdout JSON); Phase 5 and AGENTS.md say 5 (stderr JSON).
   - Recommendation: keep D-06 (RAG CLI family, aligned with Phase 12, where 5 = internal error) and amend the AGENTS.md sentence in 11-04 Task 9 to name both families. This needs a one-line user/planner confirmation because AGENTS.md is a project directive.
4. **Bot-page detection reason code.**
   - What we know: `FetchError` reasons are enumerated (D-06), and none fits "challenge page".
   - Recommendation: add `FetchError("unexpected_content")` (exit 4) raised when the profile marker is missing. This is a small D-06 extension; alternatively reuse `content_type`.
5. **CDC/NHS acquisition mode.** NHS fetched fine today and CDC is inconsistent (200 vs Access Denied). Keep D-16 (CDC manual; NHS http with manual fallback). No change needed, but the fetch summary must show the bot check result.
6. **Q-C/Q-D/U-3/U-4 user decisions** are unchanged and still open (STATE lists Q-C and Q-D as Phase 11 blockers; the ConvNeXtV2 NC acceptance on 2026-10-12 does not formally cover knowledge sources).

## Environment Availability

| Dependency | Required By | Available (this host) | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python venv `src/backend/.venv` | everything | ✓ | 3.12.3 | — |
| pydantic / PyYAML / httpx / numpy | 11-01..04 | ✓ | 2.14.0 / 6.0.3 / 0.28.1 / 2.5.3 | — |
| beautifulsoup4, lxml, pypdf | 11-02 normalisers | ✗ | — | Install `rag-build` (USER approve); synthetic tests need them, so 0-skip in 11-02 requires the install |
| Ollama server + `bge-m3:567m` | 11-04 R (real build, live tests, `--reembed`) | ✗ (`ollama` not found; `127.0.0.1:11434` unreachable) | (reference host: 0.32.4) | None on this host: run R steps on the reference host (as 05-16 did). All I+S work uses `FakeHashEmbedder` + `MockTransport` |
| qdrant-client | — (Phase 12) | ✗ | — | Not needed in Phase 11 (D-01 forbids importing it) |
| LibreOffice `soffice` | BYT `.doc` → `.docx` conversion (user action) | ✓ | /usr/bin/soffice | — |
| NVIDIA GPU | optional `--device gpu` | ✓ RTX 3050 Ti 4 GB (this host) | — | CPU (recommended anyway, Pitfall 16) |
| Network to cancer.gov / NCBI / NCI APIs / Europe PMC / EVS | 11-02 R fetch, 11-03 EVS | ✓ (probed) | — | Manual pins |
| git | `check-ignore` guard | ✓ | 2.43.0 | Guard skipped outside a work tree (D-18) |

**Missing dependencies with no fallback:** Ollama + bge-m3 for the R-level build (KB-05 R, KB-06) on this host; the plans must mark 11-04 Tasks 7–8 as "run on the reference host".
**Missing dependencies with fallback:** bs4/lxml/pypdf (approved install).

Note: this host (20 logical CPUs, RTX 3050 **Ti**) is not the SPK-02 host (i5-12500H, RTX 3050 Laptop). Timing estimates come from the SPK-02 host.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 [VERIFIED] |
| Config file | `src/ai/pyproject.toml` `[tool.pytest.ini_options]` (`testpaths = ["tests"]`, `addopts = "-ra -q"`; 11-01 adds the `ollama` marker and `-m 'not ollama'`) |
| Quick run command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q -x tests/test_text_normalize.py tests/test_knowledge_*.py` |
| Full suite command | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` and `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` (+ experiments unchanged) |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| KB-01 | V1–V15 rules, guards G1–G4, repo registry validates, strict YAML | unit + repo-content | `pytest -q tests/test_knowledge_registry.py tests/test_knowledge_guards.py tests/test_knowledge_repo_content.py` | ❌ Wave 0 |
| KB-01 | paths/settings parity (XR-08) | unit + backend matrix | `pytest -q tests/test_knowledge_settings_paths.py tests/test_runtime_paths.py`; backend `pytest -q tests/test_paths_parity.py` | ❌ / ✅ (extend) |
| KB-02 | fetch/pin/verify/check/diff with MockTransport, read-only verify | unit | `pytest -q tests/test_knowledge_fetch.py tests/test_knowledge_pin_verify.py tests/test_knowledge_sources_cli.py` | ❌ Wave 0 |
| KB-02 | JATS `ali:license_ref` + bot-page refusal (new from this research) | unit | `pytest -q tests/test_knowledge_fetch.py -k "license or challenge"` | ❌ Wave 0 |
| KB-03 | normalisers, sections, dosage/quarantine | unit (needs `rag-build`) | `pytest -q -rs tests/test_knowledge_normalizers.py tests/test_knowledge_sections.py tests/test_knowledge_dosage_quarantine.py` (0 skips) | ❌ Wave 0 |
| KB-03 | real normalise, 0 unknown headings | manual/CLI (R) | `"$PY" -m wsi_ai.knowledge.cli normalize --all-active` | — |
| KB-04 | chunker rules, payload schema, ids | unit | `pytest -q tests/test_knowledge_chunking.py tests/test_knowledge_payload.py tests/test_knowledge_ids.py` | ❌ Wave 0 |
| KB-05 | embedders, identity, build/kill/crash, open matrix, activate/prune, audits | unit + subprocess | `pytest -q tests/test_knowledge_embedders.py tests/test_knowledge_identity.py tests/test_knowledge_index_build.py tests/test_knowledge_index_open.py tests/test_knowledge_index_activate_prune.py tests/test_knowledge_audits_report.py tests/test_knowledge_index_cli.py` | ❌ Wave 0 |
| KB-05 | live digest + cosine | live (`-m ollama`, reference host) | `pytest -q -m ollama tests/test_knowledge_live_ollama.py` | ❌ Wave 0 |
| KB-06 | real build/verify/activate/report | manual/CLI (R, reference host) | `index build … && index verify --audits --reembed && index activate && index report` | — |
| KG-01 | KG rules, 3 alias-collision fixtures, compile determinism | unit | `pytest -q tests/test_knowledge_kg.py tests/test_knowledge_quotes.py` | ❌ Wave 0 |
| KG-02 | real KG resolves 100% | CLI (R) | `"$PY" -m wsi_ai.knowledge.cli kg validate --resolve --v1-size` | — |
| all | version pins, import guards, AST boundaries | unit (subprocess) | `pytest -q tests/test_knowledge_version_pins.py tests/test_knowledge_import_guard.py` | ❌ Wave 0 |

### Sampling Rate
- **Per task commit:** the task's own test files (`-x -q`), under 30 s each; the subprocess kill/crash tests are the slowest and should use the fake embedder.
- **Per wave merge:** `src/ai` full suite + backend `test_paths_parity.py` (+ full backend after 11-01).
- **Phase gate:** all three suites green; `-m ollama` live tests green on the reference host or skipped with a recorded reason; R evidence in the 11-0x SUMMARYs.

### Wave 0 Gaps
- [ ] `src/ai/tests/fixtures/knowledge/` tree (registries per V-rule, alias-collision KGs, recorded efetch/glossary/Europe PMC JSON/XML **with an `ali:license_ref`-only case and a challenge-page HTML case**, `version_pins.json`)
- [ ] Extend `src/ai/tests/conftest.py` `_isolate_wsi_env` (`WSI_KNOWLEDGE_DATA_DIR`, `WSI_INDEXES_DIR` → tmp) + the session R-40 guard
- [ ] Extend `tests/test_runtime_paths.py::ENV_HELPERS`; extend `src/backend/tests/test_paths_parity.py` (new row + 6 `EXPECTED` rows)
- [ ] `pyproject.toml`: pydantic core dep, `ollama` marker + addopts, `rag-build` extra, package-data
- [ ] Framework install: `pip install -e "src/ai[ml,dev,rag-build]"` (USER approve)

## Security Domain

`security_enforcement: true`, ASVS level 1, block on high [VERIFIED: .planning/config.json].

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | No user-facing auth in Phase 11 (offline CLIs) |
| V3 Session Management | no | — |
| V4 Access Control | partial | File-system boundary: published indexes immutable; activation refuses fixtures in the production dir; `verify_staged_index` private (AST test) |
| V5 Input Validation | yes | pydantic `extra="forbid", frozen=True`; strict YAML loader; regex-constrained ids and `source_version` (path-safe); `raw_file` basename only; quotes 20–300 chars NFC |
| V6 Cryptography | yes (integrity only) | stdlib `hashlib.sha256` for pins, files and identities; `blake2b` for the fake embedder; never hand-rolled |
| V8 Data Protection | yes | Licensed text only under ignored `data/`; G1–G3 guards; runtime `git check-ignore`; reports without chunk text; NCBI email and API key never logged or persisted |
| V10 Malicious Code / supply chain | yes | Digest-pinned bge-m3 (ADR-30); pinned extras with security floors (`lxml>=6.1.3`); the install is a USER checkpoint |
| V12 Files and Resources | yes | Size cap 10 MB (streamed), PDF via pypdf limits, no `allow_pickle`, tmp+rename publish, no path traversal through ids |
| V13/V14 External calls and config | yes | Loopback-only Ollama host; per-host rate limits; redirect final-host check; unknown `WSI_KB_*` keys rejected; absolute-only dirs |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| XXE / external DTD fetch in JATS | Information disclosure, SSRF | lxml ≥ 6.1.3 with `resolve_entities=False, no_network=True, load_dtd=False` (Pattern 4) |
| Bot or challenge page pinned as source | Tampering (provenance) | Profile-marker check at fetch; dry-run normalise before `active`; sha in the review |
| Redirect to an unexpected host | Spoofing / SSRF | Final-URL host must equal the entry host (V12 rule applied at fetch time too) |
| Decompression bomb / oversized PDF | Denial of service | Streamed decoded-byte cap; pypdf ≥ 6.20 stream-work limits |
| Prompt injection in corpus text (poisoning) | Tampering | Quarantine regexes at index time (D-24), audit `instruction_like_chunks = 0`; Phase 13 screens again |
| Dosage content reaching the LLM | Safety | Three-layer drop + audit `dosage_chunks = 0` + `contains_dosage: Literal[False]` |
| Copyrighted text committed to git | Licence breach | `/data/*`, runtime `check-ignore`, G1–G3, metadata-only reports |
| Embedding-model swap | Tampering | Full digest pin + `/api/tags` verify on build, open and re-embed |
| Half-published index read as valid | Tampering / integrity | `.tmp-*` naming, `status` lifecycle, strict public checks 1–2, no-overwrite rename under lock |
| Secrets leakage (`WSI_NCBI_API_KEY`) | Information disclosure | Read from env only; never in `fetch.json`, logs or the lock (`test_ncbi_email_never_persisted`; extend to the key) |

## Sources

### Primary (HIGH confidence)
- Codebase files read this session: `src/ai/wsi_ai/runtime/{paths,filelock,gpu_lease,gpu_session}.py`, `src/ai/wsi_ai/privacy.py`, `src/ai/wsi_ai/features/feature_store.py`, `src/ai/pyproject.toml`, `src/ai/tests/{conftest,fake_ollama,test_runtime_paths}.py`, `src/backend/tests/test_paths_parity.py`, `src/ai/wsi_ai/datasets/gdc.py` (header and constructor), `docs/DECISIONS.md` ADR-28/29/30, `experiments/benchmarks/embedder_runtime.json`, `experiments/spikes/ollamalib.py`, `.planning/{STATE,REQUIREMENTS,config}.*`, `AGENTS.md`, phase 11/12/13 CONTEXT
- Live probes (2026-10-15): PMC efetch ×6 (metadata only), NCI Glossary swagger and a search/term call, Europe PMC REST, NCI EVS REST, source-host status probes, PyPI JSON for bs4/lxml/pypdf/soupsieve, local Python probes (rename semantics, YAML coercion, npy determinism, pytest 9 marker behaviour, `alias_key` prototype)

### Secondary (MEDIUM confidence)
- Ollama API docs: https://github.com/ollama/ollama/blob/main/docs/api.md (Generate Embeddings, List Local Models)
- lxml CHANGES.txt: https://github.com/lxml/lxml/blob/master/CHANGES.txt (6.1.2, 6.1.3, 5.0 entries)
- pypdf CHANGELOG: https://github.com/py-pdf/pypdf/blob/main/CHANGELOG.md (6.19.0–6.20.1)

### Tertiary (LOW confidence)
- NCBI E-utilities rate-limit policy (docs page blocked by a bot check; only the observed header backs it)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH, because versions were checked against PyPI and the venv today, and the lxml floor is backed by its changelog.
- Architecture and seams: HIGH, because every reused Phase 5/6 symbol was read in source and the gaps (the `environ` keyword, the parity row shape) are concrete.
- External APIs: HIGH for the shapes probed live; MEDIUM for rate-limit policy.
- Pitfalls: HIGH for the probed ones (YAML, rename, JATS licence, bot pages, pytest exit 5); MEDIUM for drift and schema-snapshot risks.

**Research date:** 2026-10-15
**Valid until:** 2026-11-14 for the codebase findings (until Phase 7 lands changes to shared files); 2026-10-29 for NCIt/pypdf versions and source-host behaviour (fast-moving).
