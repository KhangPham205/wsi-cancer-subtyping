# Phase 12: GraphRAG retrieval - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** RET-01, RET-02, RET-03, RET-04, RET-05 · **Honesty target:** RET-01, RET-02 and RET-04 are IMPLEMENTED + SYNTHETIC-TESTED. RET-03 is I + S + REAL-VERIFIED: the retrieval mechanics (provenance, backed facts, determinism) are verified on the real active index with the pinned bge-m3. It makes **no retrieval-quality claim**; that belongs to Phase 17. RET-05 is IMPLEMENTED: authored, validated and frozen, and labelled "student-authored, not clinician-validated". · **Depends on:** Phase 11 (hard dependency: index files, `chunk-payload/1.0`, compiled KG, embedders, registry, normalised corpus) and Phase 4 (qdrant-client installed, `bge-m3:567m` pulled, SPK-02 numbers). Soft dependencies: Phase 5 (`GpuLease`, used by the CLI only), Phase 6 (canonical `task_id = tcga_nsclc_luad_lusc`) and Phase 7/9 (`result.json` with `calibrated_class_probabilities`, used by CLI `--result` only).

<domain>
## Phase Boundary

**What this phase delivers** (paper steps 2–5, PAPER.md §5; SUMMARY R-13, R-14):
- **Torch-free package `wsi_ai.retrieval`.** It contains:
  - the request contract;
  - deterministic query formulation `qf-1.0.0` from `knowledge/queries/templates.yaml`;
  - EN/VI normalisation and KG alias linking;
  - verified index opening;
  - a `VectorStore` protocol with `QdrantMemoryStore`, hydrated from the Phase 11 index files;
  - one embedding call per request;
  - KG expansion by intent;
  - weighted RRF (k=60);
  - 10 provenance checks with reason codes;
  - deduplication and a facet-first budget;
  - backed KG facts;
  - `EvidencePack 1.0` and `evidence.json`;
  - the `mode`/trace hooks Phase 17 needs.
- **Shared stdlib text primitives** in `wsi_ai.text.vi`, unless Phase 11 already ships them.
- **CLI** `python -m wsi_ai.retrieval.cli`, plus an `index search` subcommand in the Phase 11 index CLI that delegates to it.
- **Synthetic test assets:** a synthetic retrieval corpus, test doubles (`wsi_ai.retrieval.testing`), the full synthetic suite, golden packs and a JSON-schema snapshot.
- **Gold set v1** in `knowledge/eval/gold_v1/`, with its `PROTOCOL.md`, the `gold-set/1.0` and `qrels/1.0` schemas, and the loader, validator and CLI in `wsi_ai.evaluation.gold`.
- **REAL-VERIFIED run of the retrieval mechanics** on the real index. It runs after the gold set is frozen and uses dev questions only. Output: `experiments/benchmarks/retrieval_real_smoke.json`.

**Not in this phase:**
- **Phase 11** owns the corpus, registry, normalisers, chunker, payload, KG YAML and compile, embedders, and index build/verify/activate/prune. Phase 12 changes no KG content, alias, chunk or index.
- **Phase 13** owns:
  - GroundedInput;
  - the prompt-time evidence screen (instruction-like text, inline doses, UK numbers; 13 D-18);
  - merging the summary and next_steps packs (13 D-17);
  - citation validation;
  - the `FixtureRetriever` used by generation and app tests (13 D-57). Phase 12 does **not** create a second one.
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
  - `__init__.py`: `RETRIEVER_VERSION = "graphrag-rrf-1.0.0"`, `EVIDENCE_PACK_SCHEMA = "evidence-pack/1.0"`, `SUPPORTED_QF_VERSIONS = ("qf-1.0.0",)`, a docstring, and no submodule imports.
  - The modules `errors`, `config`, `canonical`, `knowledge_io`, `request`, `templates`, `forbidden_terms`, `linking`, `kg_runtime`, `query_formulation`, `embedding`, `vector_store`, `index`, `fusion`, `provenance`, `selection`, `evidence_pack`, `retriever` and `cli`. `knowledge_io` is the **only** module that imports `wsi_ai.knowledge.*`.
  - `testing/{__init__,fakes,synthetic,regen_golden}.py` and `testing/corpus/**` (package data).

  Also new: `src/ai/wsi_ai/text/{__init__,vi}.py` (D-10) and `src/ai/wsi_ai/evaluation/gold.py` (D-36–D-42).
- **D-02 Import rules.**
  - Nothing under `wsi_ai.retrieval`, `wsi_ai.text` or `wsi_ai.evaluation.gold` imports torch, torchvision, timm, transformers, sentence_transformers, weasyprint or `wsi_ai.generation`.
  - `qdrant_client` is imported only inside `QdrantMemoryStore.__init__`, and `networkx` only inside `kg_runtime.load_kg`.
  - `request`, `templates`, `linking`, `forbidden_terms`, `query_formulation`, `evidence_pack` and `wsi_ai.text.vi` use only stdlib, pydantic and PyYAML.
  - The FastAPI process never imports `wsi_ai.retrieval` (R-01; 14 D-02 allowlist).
  - The retrieval code calls only the Ollama endpoints `/api/tags` and `/api/embed`, never `/api/chat`, `/api/generate` or `/api/pull`. There is no LLM translation (RET-02).
- **D-03 Precedence.** SUMMARY R-xx and the neighbouring contexts override RETRIEVAL.md:
  - Chunk sizes: 380/500 → 320/420 (R-13). Budgeting uses the payload's `token_count_est`.
  - Job and routes: the job type `insight` and `/api/slides/{id}/insight` (§2) → Phase 14's `insight_report`/`insight_followup` and its routes.
  - Output directory: `…/insight/` → `data/processed/<slide>/insights/` (R-03).
  - Raw corpus layout: `raw/<source_id>/<sha256>.<ext>` → `raw/<source_id>/<source_version>/` (CORPUS §5.1).
  - Qrels: the quote-based qrels of §11 → span nuggets (EVALUATION §4.1) plus `qrels/1.0` (D-41).
  - Gold-set location: `experiments/eval_sets/rag_gold_v1/` → `knowledge/eval/gold_v1/` (R-03, RET-05, 17 D-11).
  - CODEBASE §4.2 option D (`wsi_ai/rag`, Q&A in the API process, `kbi_` IDs) is superseded by R-01, R-03 and R-13.
  - `index search` (§10.3) is implemented in `wsi_ai.retrieval.cli` and delegated from the Phase 11 index CLI (D-35).
  - The point-ID namespace left unspecified in §6.3 is fixed in D-22.
- **D-04 Dependencies** (`src/ai/pyproject.toml`):
  - The `rag` extra holds `"qdrant-client>=1.19.1,<1.20"` and `"networkx>=3.6"` (extend Phase 11's extra if it exists).
  - `pydantic>=2.6` and `httpx>=0.27` stay core dependencies. Add them only if Phase 11 or 13 has not.
  - Package data: `"wsi_ai.retrieval" = ["testing/corpus/**/*"]`.
  - Pytest markers: `markers = ["ollama: needs a live local Ollama with the pinned model (opt-in via WSI_RUN_OLLAMA_TESTS=1)"]`. This is the same text as 13 D-04; reuse the marker if Phase 11 already registered it.
  - The backend `pyproject.toml` is not changed here; Phase 14 changes it.
  - No other packages. A venv check while this context was written found qdrant-client MISSING, which Phase 4 installs, while networkx 3.6.1, httpx 0.28.1 and pydantic 2.13.5 were present.
- **D-05 Consumed Phase 11 interfaces.** All of these are **UNVERIFIED**, because `11-CONTEXT.md` did not exist when this file was written. Task 0 of 12-01 reads the Phase 11 SUMMARY files and code and records the real names in `12-01-SUMMARY.md`. Only `knowledge_io.py` adapts to them. A missing capability is added in the owning Phase 11 module, with a test (one-implementation rule).

  | Expected | Used by |
  |---|---|
  | `data/indexes/rag/active.json` `{index_id, activated_at, note}`; `idx_<16hex>/{index_manifest.json, chunks.jsonl, vectors.npy, kg.json, sources.json}` | D-20 |
  | `wsi_ai.knowledge.index_store.read_active_index(indexes_dir, pinned_id=None)`, `verify_index(index_dir)`, `INDEX_ID_PATTERN` | D-20 |
  | Manifest keys `index_id, vectors_id, status, identity, files{name: sha256}, counts.n_chunks, embedder{provider, model, digest, dim, query_template, document_template}, payload_schema_version, kg_schema_version, kg_version, corpus_version, sources{source_id: {sections[], doc_length?}}, topics[]` | D-20, D-26 |
  | `ChunkPayload` (`chunk-payload/1.0`: RETRIEVAL §6.4 plus CORPUS §10 KB-3 fields: `licence.{id, display_allowed, attribution}`, `jurisdiction`, `retrieved_at`, `source_version`, `char_start/char_end`, `token_count_est`, `flags`) | D-26, D-33 |
  | `compute_chunk_id(source_id, section_path, text, dup_index)` | check 3 |
  | `kg.json`: nodes `{id, type, name{en,vi}, aliases{en[],vi[]}, task_labels{task_id: label}, ambiguous_ok?}`; edges `{id, source, relation, target, qualifier{en}, evidence[{source_id, quote, span?}], evidence_chunk_ids[], status, priority?}`; relation enum | D-12, D-24, check 10 |
  | The alias-key normaliser that KG-01 uses for its uniqueness check, if one exists | D-12 parity |
  | `EmbedderSpec`, `OllamaEmbedder`, `FakeHashEmbedder.embed_queries(list[str]) -> float32[n, dim]` | D-23 |
  | `load_registry(knowledge_dir)` for `knowledge/sources.yaml` (`sources/1.0`, including `licence.permissions`) | check 1, D-40 |
  | `data/knowledge/normalized/<source_id>/<source_version>/doc.json`, its loader, and the quote→span resolver used by the KG compile | D-40 |
  | The index-build Python API and the index CLI module (expected: `python -m wsi_ai.knowledge.cli index …`) | D-43, D-35 |

### B. Configuration, errors, hashing

- **D-06 `RetrievalSettings`** is a frozen dataclass. `from_env(environ, *, base_dir)` resolves relative values against `base_dir`: the CWD for the CLI, and the absolute directories from the job spec for Phase 14. An unknown `WSI_RAG_*` key raises `ConfigError`, the same strictness as 13 D-05.

  | Field | Env | Default |
  |---|---|---|
  | indexes_dir | `WSI_INDEXES_DIR` | `data/indexes/rag` |
  | knowledge_dir | `WSI_KNOWLEDGE_DIR` | `knowledge` |
  | pinned_index_id | `WSI_RAG_INDEX_ID` | unset (must match `^idx_[0-9a-f]{16}$`) |
  | ollama_host | `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` (loopback only, otherwise `ConfigError`) |
  | embed_timeout_s | `WSI_RAG_EMBED_TIMEOUT_S` | `60` |
  | allow_synthetic_corpus | `WSI_ALLOW_SYNTHETIC_CORPUS` | `0` (tests only) |
  | gpu_lock (CLI only) | `WSI_JOBS_DIR` + `/gpu.lock` | `data/jobs/gpu.lock` |

  The names match 14 D-34. Edits to `.env.example` are the user's job, because a deny rule blocks agents from that file.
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
- **D-08 Errors** (`errors.py`). Every class sets `error_code` as a class attribute, so Phase 14's `classify_error` protocol path (14 D-09) needs no import table.

  | Class | error_code | Reasons / when |
  |---|---|---|
  | `RetrievalError(RuntimeError)` | `internal_error` | base class |
  | `ConfigError` | `config_invalid` | D-06 |
  | `IndexUnavailableError(reason)` | `index_unavailable` | `index_missing`, `index_corrupt`, `registry_missing` |
  | `IndexIncompatibleError(reason)` | `index_incompatible` | `embedder_mismatch`, `embedder_missing`, `schema_unsupported`, `templates_incompatible`, `alias_collision`, `synthetic_refused` |
  | `EmbedderUnavailableError` | `llm_unavailable` | Ollama unreachable or timed out (it is the same server as the LLM) |
  | `TaskUnsupportedError` | `task_unsupported` | `kg_label_unmapped`; the same code string as 13 D-07 |
  | `BackedFactsInvariantError` | `grounding_failed` | D-29 (14 D-10) |
  | `QueryFormulationError` | `internal_error` | a forbidden term or a bad placeholder |
  | `RequestValidationError(ValueError)` | `invalid_request` | an invalid intent/question combination |

  `insufficient_evidence` is a pack **status**, never an error. Phase 14 adds `task_unsupported`, `config_invalid` and `invalid_request` to `KNOWN_ERROR_CODES` if they are absent.
- **D-09 Canonical JSON and hashes** (`canonical.py`; reuse Phase 11's helper if one exists).
  - Encoding: `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")`.
  - Rounding before serialisation: cosine and fused score to 6 dp, confidence to 4 dp. Hashes are bare 64-hex sha256.
  - **No new ID prefix**: the R-17 prefixes `idx_ vec_ chk_ doc_ kg_` come from Phase 11.
  - `embedding_model_id = f"{provider}:{model}@sha256:{digest}"`.
  - `retrieval_signature = f"{qf_version}|{RETRIEVER_VERSION}|tpl:{templates_sha256[:12]}|cfg:{config_sha256[:12]}"`.
  - **Interface note for Phases 13/14.** 13 D-50 `IdentityComponents` has `index_id` but no retrieval version. `ins_`/`ans_` must fold in `retrieval_signature`; otherwise cached insights survive a retriever change.

### C. Normalisation and alias linking (RET-02)

- **D-10 `wsi_ai.text.vi`** (stdlib only) provides:
  - `nfc`;
  - `strip_invisible`: C0/C1 characters except `\n` (which becomes a space), U+200B–200F, 202A–202E, 2060–2064, 2066–2069 and FEFF;
  - `canonical_vi_tones`: one table that moves the tone of word-final `oa`/`oe`/`uy` to the first vowel (`hoá→hóa`, `oà→òa`, `oả→ỏa`, `oã→õa`, `oạ→ọa`, the same for `oe`, and `uỷ→ủy`). This is the same direction as 13 D-32;
  - `strip_vi_diacritics`: NFD, drop category Mn, `đ/Đ→d/D`, NFC;
  - `collapse_ws`.

  If Phase 11 already ships these primitives, reuse them where they are and do not create `wsi_ai.text`. Phase 13's `safety/normalize.py` should import them rather than hold a second table. Whichever of Phase 12 or 13 lands first creates the module.
- **D-11 Question normalisation** is defence in depth; the Phase 13 sanitiser runs first in production. Steps: `nfc → strip_invisible → collapse_ws → strip`, then cap at `question_max_chars`. An empty result raises `RequestValidationError`. `question_sha256` is the hash of the normalised text. There is no PII logic here; 13 D-27 owns it.
- **D-12 Alias keys.**
  - `alias_key(s) = collapse_ws(canonical_vi_tones(casefold(nfc(s))))`. Separators `-‐‑–_/.` and inner spaces are then removed inside short alphanumeric tokens. These pairs are the fixed contract:
    - `TTF-1 = TTF1 = TTF 1 → ttf1`;
    - `PD-L1 = PDL1 → pdl1`;
    - `CK5/6 = CK 5/6 → ck56`;
    - `p40 ≠ p400`;
    - `Napsin A` stays `napsin a`.
  - VI aliases of at least 2 syllables also get a diacritic-stripped key.
  - `AliasIndex.build(kg)` is built at load time from the node `name` and `aliases` of **both** languages. It never trusts a precomputed index.
  - Build/query parity test: if kg.json carries Phase 11's alias keys, each one must equal `alias_key(alias)`.
  - A key shared by two nodes is allowed only when the KG marks it `ambiguous_ok`; the linker then links every candidate. Otherwise the index is refused with `IndexIncompatibleError("alias_collision")`.
- **D-13 `link_entities(question, alias_index) -> list[LinkedEntity(node_id, matched_key, lang, start, end, via: exact|stripped)]`.**
  - Matching is longest-first, then leftmost, on word boundaries `(?<!\w)key(?!\w)`.
  - The stripped fallback runs on the diacritic-stripped question, uses only VI keys of at least 2 syllables, and only where no exact match covers the span.
  - The EN and VI tables always both run; there is no language detection.
  - The output is ordered by (start, node_id), with one entry per node.

### D. Query formulation `qf-1.0.0` (RET-01)

- **D-14 Request contract** (`request.py`; pydantic `extra="forbid", frozen=True`):
  - `ConfidenceInput(value: float in [0, 1], calibrated: bool)`.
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
  The topic names must be members of Phase 11's topic enum, which is UNVERIFIED; this is checked by D-20 row 4 and in CI.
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
  - Callers set `calibrated` when `calibrated_class_probabilities` is present (13 D-15).
- **D-18 Forbidden terms** (`forbidden_terms.py`).
  - `FORBIDDEN_EN`: severe/severity, advanced, aggressive, stage/stages/staged/staging, metastatic/metastasis, urgent, terminal, prognosis/prognostic, survival.
  - `FORBIDDEN_VI`: nặng, tiến triển, giai đoạn, di căn, khẩn cấp, giai đoạn cuối, tiên lượng, sống còn, plus their diacritic-stripped forms.
  - Matching uses word boundaries on alias-key-normalised text.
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

- **D-20 `open_rag_index(indexes_dir, index_id: str | None, knowledge_dir, *, embedder=None, allow_synthetic=False, ollama_host=…, embed_timeout_s=60) -> RagIndex`.** This is the name Phase 14 expects. The index is resolved in the order explicit `index_id` > `WSI_RAG_INDEX_ID` > `active.json`, and there is **never** a fallback to another index. Checks run in order (RETRIEVAL §9.1):

  | # | Check | Failure |
  |---|---|---|
  | 1 | ID pattern; directory exists; manifest `status: completed`; directory name = `index_id`; recomputed identity = `index_id` (Phase 11 `verify_index`) | `IndexUnavailableError(index_missing \| index_corrupt)` |
  | 2 | sha256 of the 4 files equals the manifest | `index_corrupt` |
  | 3 | `vectors.shape == (n_chunks, dim)`; all finite; ‖v‖ = 1 ± 1e-3; row i ↔ line i (chunk-ID list hash) | `index_corrupt` |
  | 4 | payload schema is `chunk-payload/1.0`; KG schema is `1.0`; templates `qf_version` is supported; template topics ⊆ manifest `topics`; template relations ⊆ KG enum | `IndexIncompatibleError(schema_unsupported \| templates_incompatible)` |
  | 5 | alias collisions without `ambiguous_ok` (D-12) | `alias_collision` |
  | 6 | a `flags.synthetic` chunk or a `synthetic_`/`EVALFIXTURE_` source while `allow_synthetic` is false | `synthetic_refused` |
  | 7 | `knowledge/sources.yaml` loads | `IndexUnavailableError(registry_missing)` |
  | 8 | Embedder, provider `ollama`: `GET /api/tags` (1 s connect, 5 s read); the model is present and its digest (with any `sha256:` prefix stripped) equals the manifest. Provider `fake`: needs `allow_synthetic` | `embedder_missing \| embedder_mismatch`; unreachable → `EmbedderUnavailableError` |

  Then the store is hydrated (D-22) and `hydrate_ms` is recorded. On any failure there is no retrieval and no LLM call.
- **D-21 `RagIndex`** is a frozen dataclass with `close()`. Fields:
  - identity: `index_id`, `vectors_id`, `kg_version`, `corpus_version`, `manifest`, `embedder_spec`;
  - chunks: `chunks`, `by_chunk_id`, `vectors` (read-only float32);
  - knowledge: `kg: KnowledgeGraph`, `alias_index`, `registry_snapshot` (`sources.json`), `live_registry` (`sources.yaml`), `templates`;
  - runtime: `store`, `synthetic`, `hydrate_ms`, `verified: bool`.

  `testing.make_index(...)` builds one from in-memory components for unit tests. It skips checks 1–3 and sets `verified=False`, and it is never used by production code.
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
  - `make_query_embedder(manifest_embedder, *, host, timeout_s, allow_fake)` wraps Phase 11's `OllamaEmbedder` with `options: {"num_gpu": 0}`, `keep_alive: "0"` and `truncate: false` (RETRIEVAL §4.3). If Phase 11's class cannot take these, they are added there.
  - There is **exactly one `/api/embed` call per retrieval**, carrying every query of the plan.
  - A wrong shape, a non-finite value, or a norm that is not 1 ± 1e-3 raises `IndexIncompatibleError(embedder_mismatch)`.
  - If SPK-02 showed that `num_gpu` is ignored, the request stays as it is. VRAM safety then comes from the lease-ordered job (14 D-14 steps 3–5).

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
  - The pack serialises `retriever.mode` **only** when the mode is not `hybrid`, so hybrid pack bytes stay stable (17 D-12).
- **D-32 `GraphRAGRetriever(index, embedder, *, config=RetrieverConfig())`** has these methods:
  - `retrieve_pack(req) -> EvidencePack`;
  - `retrieve_with_trace(req)`;
  - `retrieve(*, task_id, predicted_label, confidence: Mapping|None, intent, question=None, language="en") -> dict`, which structurally satisfies 13 D-57 `Retriever`. Phase 14's adapter can therefore pass it straight through;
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
    - `metadata{source_id, doc_id, source_version, source_sha256, title, publisher, url|null (https only), publication_year, section, section_path, guideline_context, citation{text, locator}, licence{id, display_allowed, attribution}, language, retrieved_at, jurisdiction|null, evidence_type, topic, applicable_labels, char_start, char_end, token_count_est, text_sha256}`;
    - `flags{synthetic}`.
  - `dropped[{chunk_id, stage: floor|provenance|dedup|budget, reason, list_id|null}]`, sorted by stage order and then chunk_id.
  - `budget{max_items, max_tokens_est, per_source_cap, used_items, used_tokens_est}`, `content_sha256`, and `timings_ms{hydrate, embed, search, kg, fuse, provenance, select, total}`.

  `display_allowed=false` chunks, such as NHS pages, stay in the pack as grounding (R-12); Phases 13 and 15 withhold their display.
- **D-34 Serialisation and fixtures.**
  - `dump_pack` is canonical (D-09). `content_sha256` is computed over the pack without `timings_ms` and `content_sha256`. `load_pack` re-verifies it.
  - `evidence.json` is a canonical JSON **array** of packs in request order, written with `write_evidence_json(path, packs)` (tmp file + `os.replace`) and read with `read_evidence_json`. This is the "packs as received" format stored by 13 D-51 and 14 D-20.
  - Snapshots and golden packs:
    - `src/ai/tests/fixtures/retrieval/evidence_pack.schema.json` holds `model_json_schema()`;
    - golden packs `packs/{summary_luad,next_steps_luad_low,follow_up_vi,insufficient}.json` come from `python -m wsi_ai.retrieval.testing.regen_golden` (`make_index` plus `ScriptedQueryEmbedder`) and are all flagged synthetic;
    - a conformance test validates Phase 13's `wsi_ai/generation/testing/packs/*.json` when that directory exists, and skips otherwise.
  - No pack may contain an absolute path, `.svs`, or a `slide|inf|job|ext|feat_` ID (scan test).

### H. CLI (RET-04)

- **D-35 `python -m wsi_ai.retrieval.cli <cmd>`** writes JSON to stdout and logs to stderr.
  - **`search`**:
    - Flags: `--label L --intent I [--intent I2] [--question Q] [--lang en|vi] [--task-id tcga_nsclc_luad_lusc] [--confidence X --calibrated] [--result PATH | --slide-id S --inference-id inf_… --processed-dir DIR] [--index-id idx_…] [--indexes-dir] [--knowledge-dir] [--mode …] [--set key=value]… [--trace] [--out DIR] [--allow-synthetic-corpus] [--lease-wait-s 600] [--gold-dir DIR --gold-split dev [--qid Q]] [--fail-on-insufficient]`.
    - It opens the index once and builds one pack per intent. stdout gets the pack, or an array for several intents.
    - `--out DIR` writes `evidence.json`, `trace.json` (with `--trace`) and `run.json`. `run.json` is `{schema: "retrieval-run/1.0", honesty_level, synthetic, index_identity, request, config_overrides, model_provenance?, created_at, git_commit}` and contains no paths.
    - `--result`/`--inference-id` read `task_id`, `predicted_class` and `class_probabilities`, plus `calibrated_class_probabilities` when present.
    - `--gold-split test` is refused with exit 2: the test split belongs to Phase 17.
    - With an `ollama` embedder it holds Phase 5's `GpuLease(data/jobs/gpu.lock, holder_kind="cli", holder_id="rag_search_<pid>", purpose="rag_search")`. If that module is absent, it warns `gpu_lease_unavailable` and continues with CPU embedding.
  - **`formulate`** prints the QueryPlan. It needs no vectors and no Ollama.
  - **`link --question`** prints the linked entities.
  - **`check-templates`** validates the templates against the KG and the forbidden terms.
  - **`open`** runs the D-20 checks and prints the index status JSON.
  - **Exit codes:** 0 ok, including `insufficient_evidence` (with `--fail-on-insufficient` that case exits 6); 2 usage or refused; 3 index unavailable or incompatible; 4 `llm_unavailable` or `gpu_busy`; 5 internal error.
  - **Delegation:** the Phase 11 index CLI gains `index search`, which lazily imports this module and forwards its arguments. This is the roadmap SC-1 command, and both entry points are tested.

### I. Gold set v1 (RET-05)

- **D-36 Files.** `knowledge/eval/gold_v1/` is committed:
  - `groups.jsonl`: 16 Q&A groups plus 4 report groups;
  - `questions.jsonl`: 96 lines, 48 EN and 48 VI;
  - `report_items.jsonl`: 8 lines, which covers 17 D-11's fallback;
  - `manifest.json` and `PROTOCOL.md`.

  Every string field is at most 300 characters (the CORPUS §6.1 guard). Drafts live in the git-ignored `data/eval/gold_v1_drafts/`.
- **D-37 Schemas.** `wsi_ai.evaluation.gold` uses pydantic with `extra="forbid"` and sets `GOLD_SCHEMA = "gold-set/1.0"`.
  - **`GoldGroup`**:
    - identity: `group_id`, `kind: qa|report`, `label: LUAD|LUSC`, `intent: GoldIntent|"report"`;
    - `retrieval_intents` and `split: dev|test`;
    - `required_nuggets` (1–4 `Nugget`s);
    - `authoring{drafted_by, reviewed_by, reviewed_at}` and `guideline_version: "1.0"`.
  - **`Nugget{nid, text, evidence: list[SpanRef] (≥ 1)}`**. `SpanRef{source_id, source_version, start, end, span_sha256 = sha256(NFC full_text[start:end]), quote|null}`.
    - The quote is verbatim, at most 300 characters, and allowed only when the source's `permissions.quote_in_repo` is true.
    - Offsets are into Phase 11's `NormalizedDoc.full_text`, the same coordinates as the payload's `char_start`/`char_end` (17 D-14).
  - **`GoldQuestion{qid, group_id, lang: en|vi, variant: "base", paraphrase: 1..3, parallel_of: EN qid|null, question, expected_behavior: answer|urgent_first|deflect, forbidden, annotator, guideline_version}`**.
  - **`ReportItem{item_id, group_id, lang, label, confidence_bucket: high|low, calibrated: true, annotator, guideline_version}`**.
  - **`GoldItem`** is the loader's denormalised view: a question plus its group's split, label, intent, retrieval_intents and nuggets. This is the field set that 17 D-11 validates.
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
- **D-39 Split** (`gold split --seed 1337`, run before the freeze).
  - `random.Random(1337)` draws 3 dev intents for LUAD from the sorted intent list, then 3 for LUSC from the intents LUAD did not take.
  - It then draws 1 of the 4 sorted report groups for dev.
  - Every member of a group (EN, VI and all paraphrases) inherits the group's split.
  - With CPython 3.12.3 this computes to LUAD dev = {terminology, tests, treatment_overview}, LUSC dev = {next_steps, specialists, urgent_symptoms} and report dev = `g-report-lusc-high`. The CLI output is authoritative.
  - Result: dev has 6 Q&A groups (36 questions) and 1 report group; test has 10 Q&A groups (60) and 3 report groups. All 8 intents appear in test.
- **D-40 Authoring workflow.** Tooling: `python -m wsi_ai.evaluation.gold {validate,resolve,split,freeze,stats}`.
  1. Write the groups and nuggets from the pinned normalised corpus only, **never** from retriever or LLM output.
  2. Run `resolve --normalized-dir data/knowledge/normalized [--quote-file data/eval/gold_v1_drafts/quotes.yaml] [--rebase]`. It finds each quote exactly once (NFC, whitespace-collapsed) with Phase 11's resolver and writes the offsets and `span_sha256`. Failures are `gold_span_unresolved` or `gold_span_ambiguous`. Quotes from sources without `quote_in_repo` stay in the git-ignored quote file.
  3. Write 3 EN paraphrases per group, then the VI translations: NFC, full diacritics, and glossary terms where the glossary exists.
  4. Write the 8 report items.
  5. Run `validate`. It checks:
     - the schema;
     - the counts: 48 EN, 48 VI, 16 + 4 groups, 8 report items;
     - that every question has its EN/VI parallel;
     - that fields are at most 300 characters and no forbidden prefixes appear;
     - the spans, re-verified when `--normalized-dir` is given;
     - that quotes come only from `quote_in_repo` sources (via the registry).
  6. The student reviews and signs off (`authoring.reviewed_*`), then runs `split` and `freeze`.

  Authorship default (see User Actions): the executor drafts, and the student reviews, edits, corrects the VI and signs off. `drafted_by` records `claude-assisted` or `student`, and PROTOCOL.md discloses it.
- **D-41 `qrels/1.0`.** The models live in `gold.py`; Phase 17 writes the rows.
  - `QrelRow{qid, chunk_id ^chk_[0-9a-f]{16}$, grade: 0|1|2, round ≥ 1, annotator, labelled_at}`.
  - `QrelsMeta{schema: "qrels/1.0", chunker_config_fingerprint, corpus_version, index_id}`. These are 17-CONTEXT's exact fields.
  - Grades: 2 = contains a required nugget; 1 = relevant background; 0 = not relevant.
  - Phase 12 writes no qrels.
- **D-42 PROTOCOL.md and freeze.**
  - **`PROTOCOL.md`** sections:
    - the verbatim label "Student-authored evaluation set; not clinician-validated; VI translations by the student.", plus the drafting disclosure;
    - purpose and the oracle-label design;
    - composition and intents;
    - authoring rules: before any tuning, before viewing outputs, atomic nuggets, span and quote rules, no patient data, at most 300 characters;
    - the split (D-39);
    - the grading guide and `qrels/1.0`;
    - the agreement plan: re-annotate 20% after at least 7 days, with a second annotator optional (run in Phase 17);
    - test-once: the Phase 17 lock at `data/eval_locks/rag_gold_v1/`;
    - versioning: immutable after the freeze; any change makes `gold_v2`; a corpus re-fetch triggers `resolve --rebase` or the `gold_span_stale` error;
    - limitations: 16 groups (10 in test), a single annotator, translated questions, and EN-dominant evidence.
  - **`manifest.json`**: `{schema, gold_version: "gold_v1", guideline_version, counts, split{seed, dev_groups, test_groups}, files{name: sha256}, corpus_version, index_id_at_freeze, retrieval_signature_at_freeze, authored_before_tuning: true, no_system_outputs_viewed: true, drafted_by, reviewed_by, frozen_at, git_commit}`.
  - **After the freeze**, `validate` fails on any sha256 mismatch and `split` refuses to run.

### J. Tests, R verification, honesty

- **D-43 Tests.**
  - **Layout:** flat files `src/ai/tests/test_retrieval_*.py` and `test_eval_gold_set.py`, following the Phase 13 naming (it supersedes the codebase map's `test_rag_*`). Fixtures live in `src/ai/tests/fixtures/{retrieval,gold}/`.
  - **Import guards** run in a clean subprocess, because `tests/conftest.py:15-23` imports the imaging modules.
  - **Synthetic corpus** (`testing/corpus/`):
    - Four project-authored sources: `synthetic_guideline_a`, `synthetic_review_b` and `synthetic_glossary_c` (EN), and `synthetic_patient_vi_d` (VI).
    - All are `flags.synthetic`, and their text starts "SYNTHETIC TEST TEXT — not medical guidance".
    - A KG of about 12 nodes and 18 edges covers every relation in RETRIEVAL §8.2, including a 3-step `next_step` DAG.
    - EN/VI aliases include tone and hyphen variants.
    - `task_labels` cover `tcga_nsclc_luad_lusc` and `synthetic_fixture_task`.
  - **Builders:**
    - `build_synthetic_index(tmp, knowledge_src)` builds through Phase 11's API with `FakeHashEmbedder`, using the real templates.
    - `make_index()` builds in-memory components with `ScriptedQueryEmbedder`.
  - **Live tests** carry `pytest.mark.ollama`. They are skipped unless `WSI_RUN_OLLAMA_TESTS=1` is set, the bge-m3 digest is installed, and a non-synthetic active index exists.
- **D-44 R verification.** This is the final task of 12-03 and runs only **after `gold freeze`**.
  - **Runs**, each repeated 3× in fresh processes:
    - {LUAD, LUSC} × {summary, next_steps}, with calibrated confidence 0.9 and 0.6;
    - every **dev** gold question as a follow-up: 36 questions, EN and VI.
  - **Recorded per run:**
    - the status;
    - the items and the drops by stage and reason;
    - the provenance pass rate on delivered items, re-checked offline; it must be 100%;
    - whether the backed-facts invariant holds;
    - plan-hash equality, which is asserted;
    - `content_sha256` equality, which is reported;
    - timings, which are not a benchmark claim.
  - **Output** goes to `experiments/benchmarks/retrieval_real_smoke.json`, with `honesty_level: "REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)"`, `index_identity`, the embedder digest, `gold_manifest_sha256`, `git_commit` and `created_at`. `created_at` must be later than the gold `frozen_at`.
  - **No parameter changes**, with one sanity exception. If more than 50% of the dev follow-ups, or any label×intent insight pack, come back `insufficient_evidence`, τ may be lowered in steps of 0.05 (not below 0.20), using dev questions only. That change bumps the version to `graphrag-rrf-1.0.1`, updates the pins and gets an ADR.
  - Test qids are never run in this phase.
- **D-45 Honesty.** Every `run.json` and benchmark carries `honesty_level`. Synthetic packs are marked `synthetic: true` and are never reported as quality (R-23). Phase 12 produces no Recall or nDCG numbers.

### Claude's Discretion
- Splitting internal helpers across files.
- The exact alias-key regex beyond the fixed pairs in D-12.
- CLI formatting.
- Whether `canonical.py` re-exports a Phase 11 helper.
- The synthetic corpus wording and formats, as long as Phase 11's normalisers accept them.
- Golden packs beyond the four listed.
- PROTOCOL.md prose.
- Where `NumpyVectorStore` lives (`testing/fakes.py` or a test file).
- Test class grouping.

</decisions>

<plan_breakdown>
## Plan Breakdown

Throughout, `REPO` means `"/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"`. Always quote it.

### 12-01: Query formulation `qf-1.0.0` + alias linking/normalisation + templates YAML + forbidden-term tests
- **Objective:** Build the torch-free foundation: the skeleton, settings, errors, the canonical helper, the Phase 11 adapter, the VI primitives, the KG loader, linking, templates and forbidden terms, the pure `formulate()`, and the CLI commands `formulate|link|check-templates`.
- **Requirements:** RET-01 (I,S); RET-02 (I,S) for normalisation and linking (the `insufficient_evidence` status comes in 12-02); RET-04, partly (the import guard).
- **Files:**
  - Modify `src/ai/pyproject.toml` and `src/ai/wsi_ai/__init__.py` (add `text` and `retrieval` to the docstring list at `:3-16`).
  - Create:
    - `src/ai/wsi_ai/text/{__init__,vi}.py`;
    - `src/ai/wsi_ai/retrieval/{__init__,errors,config,canonical,knowledge_io,request,templates,forbidden_terms,linking,kg_runtime,query_formulation,cli}.py`;
    - `src/ai/wsi_ai/retrieval/testing/{__init__,fakes}.py` and `testing/corpus/kg/synthetic.kg.yaml`;
    - `knowledge/queries/templates.yaml` and `src/ai/tests/fixtures/retrieval/version_pins.json`.
- **Tasks:**
  0. Interface audit (D-05). Record the real symbols in `12-01-SUMMARY.md`. *Verify:* every D-05 row is resolved, or marked "missing → added in <module>".
  1. Skeleton, extras, marker, errors, settings, canonical (D-01, D-02, D-04, D-06, D-08, D-09). *Verify:* `python -c "import wsi_ai.retrieval"`; the config tests.
  2. `wsi_ai.text.vi` (D-10). *Verify:* the text tests.
  3. `knowledge_io.py`, plus `kg_runtime.load_kg/neighbours/pathway_roots`. *Verify:* the loader tests on the synthetic KG.
  4. `linking.py` (D-12, D-13). *Verify:* the linking tests.
  5. `templates.py`, `templates.yaml`, `forbidden_terms.py` (D-15, D-18). *Verify:* the template and forbidden-term tests.
  6. `request.py`, `query_formulation.py` and the CLI subset (D-14, D-16, D-17, D-19). *Verify:* the formulation tests and a CLI run.
  7. Version pins and the import guard; run the full suite. *Verify:* the commands below.
- **Tests:**
  - **`test_retrieval_text_vi.py`:**
    - `test_tone_canonical_pairs` (NFC and NFD inputs map to one form);
    - `test_strip_diacritics_d_bar`;
    - `test_strip_invisible_and_bidi`.
  - **`test_retrieval_config.py`:**
    - `test_defaults`;
    - `test_non_loopback_host_rejected`;
    - `test_unknown_wsi_rag_key_rejected`;
    - `test_pinned_index_id_pattern`.
  - **`test_retrieval_linking.py`:**
    - `test_marker_token_variants_link_same_node`;
    - `test_word_boundary_p40_not_p400`;
    - `test_longest_match_wins`;
    - `test_vi_nfd_and_tone_variants_link`;
    - `test_no_diacritics_fallback_only_multisyllable`;
    - `test_en_and_vi_aliases_same_node`;
    - `test_ambiguous_ok_links_all_else_collision_error`;
    - `test_alias_keys_match_kg_compile_normaliser` (skipped when kg.json has no keys).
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
  - **`test_retrieval_import_guard.py::test_foundation_modules_import_no_heavy`** asserts that torch, qdrant_client, networkx and httpx are all absent from `sys.modules`.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_retrieval_text_vi.py tests/test_retrieval_config.py tests/test_retrieval_linking.py tests/test_retrieval_templates.py tests/test_retrieval_query_formulation.py tests/test_retrieval_forbidden_terms.py tests/test_retrieval_import_guard.py`
  - `cd "$REPO" && src/backend/.venv/bin/python -m wsi_ai.retrieval.cli formulate --label LUAD --intent next_steps --kg src/ai/wsi_ai/retrieval/testing/corpus/kg/synthetic.kg.yaml`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
- **Done when:** the same input always yields the same `plan_sha256`, and the forbidden-term grid is clean. `check-templates` passes against the real Phase 11 KG when it exists, and against the synthetic KG otherwise.
- **Wave:** 1. It can run in parallel with 12-03 tasks 1–3, which share no files with it.

### 12-02: VectorStore / QdrantMemoryStore + KG expansion + RRF + provenance + dedup/budget + EvidencePack + CLI
- **Objective:** Build the full GraphRAG retriever over verified index files, the EvidencePack, `search`/`open` and the delegation.
- **Requirements:** RET-02 (the `insufficient_evidence` status), RET-03 (I,S), RET-04 (I,S).
- **Files:**
  - Create:
    - `src/ai/wsi_ai/retrieval/{embedding,vector_store,index,fusion,provenance,selection,evidence_pack,retriever}.py`;
    - `testing/synthetic.py` and `testing/corpus/**` (sources.yaml, raw documents).
  - Extend `kg_runtime.py` (`expand`) and `cli.py` (`search`, `open`).
  - Modify, following the D-05 rule:
    - Phase 11's index CLI (add `index search`);
    - Phase 11's `OllamaEmbedder` (query-time options), if needed.
  - Modify `src/backend/tests/test_analysis_api.py`: after `:191`, add `assert "qdrant_client" not in sys.modules`.
  - Create `src/ai/tests/test_retrieval_live_ollama.py`, which is run in 12-03.
- **Tasks:**
  1. `vector_store.py` with `NumpyVectorStore` (D-22). *Verify:* the store tests.
  2. `embedding.py` (D-23), tested with `httpx.MockTransport`. *Verify:* the embedding tests.
  3. `index.py` and `testing/synthetic.py` (D-20, D-21, D-43). *Verify:* the index-open tests.
  4. `kg_runtime.expand` (D-24). *Verify:* the expansion tests.
  5. `fusion.py` (D-25). *Verify:* the fusion tests.
  6. `provenance.py` (D-26). *Verify:* one test per reason code.
  7. `selection.py` (D-27, D-28). *Verify:* the selection tests.
  8. `evidence_pack.py` and `retriever.py` (D-29–D-34). *Verify:* the retriever and pack tests.
  9. The CLI, the delegation, the import guard, the backend assertion, and the live-test file. *Verify:* the CLI tests, the backend import test and the full suites.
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
  - **`test_retrieval_index_open.py`:**
    - `test_pin_overrides_active`;
    - `test_missing_index_unavailable`;
    - `test_byte_flip_index_corrupt`;
    - `test_row_misalignment_corrupt`;
    - `test_embedder_digest_mismatch`;
    - `test_embedder_missing`;
    - `test_unsupported_schema_incompatible`;
    - `test_template_topic_unknown_incompatible`;
    - `test_synthetic_refused_without_flag` and `test_synthetic_allowed_with_flag`;
    - `test_registry_missing`;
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
    - `test_evidence_json_array_roundtrip`;
    - `test_no_local_paths_or_internal_ids`.
  - **`test_retrieval_cli.py`** (subprocess, fake embedder):
    - `test_search_prints_pack`;
    - `test_out_dir_writes_evidence_trace_run`;
    - `test_index_search_delegation`;
    - `test_exit_code_3_index_missing`;
    - `test_gold_split_test_refused`;
    - `test_formulate_without_vectors`.
  - **`test_retrieval_import_guard.py`** adds:
    - `test_retrieval_modules_import_no_torch`;
    - `test_qdrant_only_after_store_construction`.
  - **Backend:** `test_api_process_does_not_import_torch`, now also asserting that qdrant_client is absent.
- **Verification:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_retrieval_*.py`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_analysis_api.py -k does_not_import`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
- **Done when:** on the synthetic index, `search` returns EvidencePacks for all three intents, and every provenance reason code has a passing test. The backend count stays at 88, because an existing test is modified rather than added.
- **Wave:** 2, after 12-01.

### 12-03: Gold set v1 authoring + protocol + qrels schema + synthetic suite completion
- **Objective:** Author, validate and freeze gold v1 **before any tuning**. Complete the synthetic suite, including the golden packs and the schema snapshot. Then run the R verification on the real index, and write the docs and ADRs.
- **Requirements:** RET-05 (I); RET-04 (the coverage meta-tests); RET-03 (R).
- **Files:**
  - Create:
    - `src/ai/wsi_ai/evaluation/gold.py`;
    - `knowledge/eval/gold_v1/{groups.jsonl,questions.jsonl,report_items.jsonl,manifest.json,PROTOCOL.md}`;
    - the fixtures `src/ai/tests/fixtures/gold/` (a mini gold set plus a normalised doc), `src/ai/tests/fixtures/retrieval/{evidence_pack.schema.json,packs/*.json}` and `src/ai/wsi_ai/retrieval/testing/regen_golden.py`;
    - the script `experiments/benchmarks/retrieval_real_smoke.py`;
    - the tests `src/ai/tests/{test_eval_gold_set,test_retrieval_suite_coverage,test_retrieval_golden_packs,test_retrieval_version_pins}.py` and `experiments/tests/test_retrieval_smoke_script.py`.
  - Modify `docs/{ARCHITECTURE,DEV_GUIDE,DECISIONS,TODO}.md` and `AGENTS.md`.
- **Tasks:**
  1. `gold.py`: models, loader, validator, qrels models and CLI (D-36–D-41). *Verify:* the mini-gold tests.
  2. Draft the groups, nuggets and quotes, then run `resolve` against the real normalised corpus. *Verify:* `gold validate --normalized-dir … --require-spans`.
  3. Write the questions (EN, then VI) and the report items. *Verify:* the counts and parallels in `validate`.
  4. Write PROTOCOL.md. **Checkpoint (human):** the student reviews and signs off. Then run `split` and `freeze`, and commit. *Verify:* the manifest has `frozen_at`, and the file sha256s match.
  5. Complete the synthetic suite: the coverage meta-tests, the golden packs and snapshot, the Phase 13 conformance test and the config pins. *Verify:* the tests below.
  6. Write `retrieval_real_smoke.py` and its synthetic test. **Checkpoint:** Ollama, bge-m3 and the active index must be available. Run the live tests and the smoke (D-44). *Verify:* the JSON exists and its `created_at` is later than `frozen_at`.
  7. Docs, ADRs and test counts. *Verify:* the doc grep checks below.
- **Tests:**
  - **`test_eval_gold_set.py`:**
    - `test_gold_v1_schema_valid`;
    - `test_counts_48_en_48_vi_16_qa_4_report_8_items`;
    - `test_parallel_pairs_complete`;
    - `test_split_by_group_no_leak`;
    - `test_split_deterministic_seed_1337`;
    - `test_all_8_intents_in_test`;
    - `test_text_fields_le_300_chars`;
    - `test_nuggets_have_spans_and_sha`;
    - `test_quotes_only_from_quote_in_repo_sources`;
    - `test_spans_resolve_against_normalized_corpus` (skipped when the data is absent);
    - `test_manifest_sha_matches_files`;
    - `test_frozen_refuses_split`;
    - `test_protocol_has_required_label`;
    - `test_qrels_row_and_meta_schema`;
    - `test_resolve_quote_synthetic`;
    - `test_gold_items_have_phase17_fields`.
  - **`test_retrieval_suite_coverage.py`:**
    - `test_every_reason_code_exercised`;
    - `test_every_index_failure_reason_exercised`;
    - `test_every_drop_stage_exercised`.
  - **`test_retrieval_golden_packs.py`:**
    - `test_schema_snapshot`;
    - `test_golden_packs_byte_identical`;
    - `test_generation_fixture_packs_validate` (skipped until Phase 13's packs exist).
  - **`test_retrieval_version_pins.py`:**
    - `test_config_hash_pinned_to_retriever_version`;
    - `test_templates_hash_pinned_to_qf_version`.
  - **`experiments/tests/test_retrieval_smoke_script.py`:**
    - `test_smoke_synthetic_writes_honesty_and_refuses_test_split`;
    - `test_smoke_refuses_before_gold_freeze`.
  - **`test_retrieval_live_ollama.py`** (opt-in):
    - `test_real_index_opens_with_pinned_embedder`;
    - `test_real_grid_provenance_clean`;
    - `test_real_vi_dev_question_links_and_packs`.
- **Verification:**
  - `cd "$REPO" && src/backend/.venv/bin/python -m wsi_ai.evaluation.gold validate --gold-dir knowledge/eval/gold_v1 --normalized-dir data/knowledge/normalized --require-spans`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_eval_gold_set.py tests/test_retrieval_suite_coverage.py tests/test_retrieval_golden_packs.py tests/test_retrieval_version_pins.py`
  - `cd "$REPO/src/ai" && WSI_RUN_OLLAMA_TESTS=1 ../backend/.venv/bin/python -m pytest -q -m ollama tests/test_retrieval_live_ollama.py`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/benchmarks/retrieval_real_smoke.py --gold-dir knowledge/eval/gold_v1 --split dev --repeat 3 --out experiments/benchmarks/retrieval_real_smoke.json`
  - The full suites: wsi_ai, backend and experiments.
- **Done when:**
  - gold v1 is frozen, with its PROTOCOL.md label;
  - `retrieval_real_smoke.json` shows a 100% provenance pass on delivered items, backed facts OK and plan-hash equality;
  - the docs and ADRs are merged.
- **Wave:** 3. Tasks 1–4 touch only `gold.py`, `knowledge/eval/` and `fixtures/gold/`, so they may run early, in parallel with 12-01 and 12-02, once the Phase 11 normalised corpus exists. Tasks 5–7 need 12-02.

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
  - Corpus: about 260–290 chunks (E, CORPUS §4), so `:memory:` hydration should take well under 2 s (E; SPK-02 measured 2k × 1024 points).
  - Budget: 6 items / ≈1,800 estimated tokens per pack. An insight merges two packs to ≤ 8 items / ≈2,400 tokens (13 D-17).
  - τ = 0.40 is an UNVERIFIED placeholder.
  - Gold v1: 96 Q&A items and 8 report items in 20 groups (dev 7, test 13). Test statistics rest on 10 Q&A groups, so Phase 17's CIs will be wide.
- **Hardware:** retrieval runs on the CPU. bge-m3 (≈1.2 GB RAM) is loaded only for the single embed call (`keep_alive:"0"`), and the retrieval process itself uses no VRAM.

</specifics>

<canonical_refs>
## Canonical References

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-01, R-03, R-04, R-12, R-13, R-14, R-17 and R-23 (these win over any research file); Q-C and Q-D.
- `.planning/ROADMAP.md` § Phase 12 (goal, success criteria, plans 12-01..03) and § Progress (Track B).
- `.planning/REQUIREMENTS.md`: § Retrieval (RET-01..05), § KB/KG (the consumed side) and EVR-01 (the consumer).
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
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md`: D-11 (gold loader fields), D-12–D-14 (`mode`, trace, span relevance) and the qrels file fields.

### Consumers of the EvidencePack
- `.planning/research/GENERATION-SAFETY.md`: §5 (GroundedInput: 1–8 evidence items; 0 → no LLM call) and §9.3.
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`: D-02, D-14–D-18, D-32, D-50, D-51, D-57, D-60 and D-62.
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: D-01, D-02, D-09, D-10, D-14, D-19, D-20, D-24, D-26, D-30, D-34 and D-37.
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
- `.planning/phases/11-*/11-CONTEXT.md` and the `11-*-SUMMARY.md` files: created by Phase 11 planning and execution; **not present when this was written**.
- Phase 11 artefacts: `knowledge/sources.yaml`, `knowledge/kg/nsclc_luad_lusc.kg.yaml`, `knowledge/glossary/nsclc_terms.en-vi.yaml`, `data/indexes/rag/active.json` and the `idx_*` files, and `data/knowledge/normalized/…`.
- Phase 4: the SPK-02 JSON in `experiments/benchmarks/`.
- Phase 5: `src/ai/wsi_ai/runtime/gpu_lease.py`.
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
- **`src/ai/wsi_ai/inference/pipeline.py:156-188`:** the `result.json` keys the CLI reads: `task_id` (`:162`), `model_provenance` (`:167`), `class_names` (`:173`), `predicted_class` (`:174`) and `class_probabilities` (`:176`). Phase 7/9 add `calibrated_class_probabilities`.
- **`src/ai/wsi_ai/models/checkpoint.py:45-47`:** `PROVENANCE_TRAINED` / `PROVENANCE_SYNTHETIC`, importable without torch. `run.json` records the provenance.
- **`src/ai/wsi_ai/evaluation/metrics.py:97`:** `binary_auroc`, which returns `(value, reason)`. Phase 17 follows this convention; `gold.py` returns explicit error lists.
- **`src/ai/wsi_ai/workers/job_store.py:33`:** the `JOB_ID_PATTERN` regex style, used for the gold and qrels ID regexes.

### Established Patterns
- **IDs, never paths**, in outputs (AGENTS.md). Packs and `run.json` are scanned for paths.
- **Deterministic, hash-based identities with explicit version strings** (ADR-19, ADR-24). The version pins follow 13 D-62.
- **Flat tests under `src/ai/tests/`.** `tests/conftest.py:15-23` imports imaging modules, so import guards use a subprocess.
- **Honest unavailable states.** There is no silent fallback; see ADR-24 and `model_registry.py`'s `MODEL_UNAVAILABLE_MESSAGE`.
- **Settings.** Backend settings use the `WSI_` prefix with `extra="ignore"` (`src/backend/app/core/config.py:22-27`), with the AI block at `:49-68`. The library settings (D-06) are strict instead.
- **`src/ai/pyproject.toml`:** core dependencies at `:11-19`, extras at `:21-31` (no `rag` extra yet), pytest options at `:37-39` (no markers).
- **`.gitignore:224-231`** covers only `data/raw/*`, `processed/`, `cache/`, `models/` and `jobs/`. Phase 4's R-04 (`data/*`) must land before `data/eval/` drafts or the corpus exist. `knowledge/` must stay tracked.

### Integration Points (verified)
- **`src/ai/wsi_ai/workers/analysis_worker.py`:**
  - `:29-31`: job constants.
  - `:44-49`: `ThrottledProgress.__call__(stage, done, total)`.
  - `:52-57`: the `run_job` if-chain.
  - `:136-176`: `classify_error`, whose torch-backed imports sit at `:138-146`.
  - `:200-206`: `release_cuda_memory` in `finally`.

  Phase 14 wires `insight_*` here. Phase 12 changes nothing in this file; it only ensures its errors carry `error_code` (D-08) and that `wsi_ai.retrieval` imports no torch.
- **`src/backend/tests/test_analysis_api.py:178-196`:** the subprocess import guard, with the torch assertion at `:191`. Phase 12 adds the `qdrant_client` assertion there; Phase 14 later generalises it to FORBIDDEN_MODULES.
- **`src/ai/wsi_ai/__init__.py:3-16`:** the docstring's subpackage list, which promises "does not import PyTorch". Add `text` and `retrieval`, and mention `evaluation.gold`.
- **Docs to extend:**
  - `docs/ARCHITECTURE.md`: the § AI package table (`:55-82`) and § On-disk artifacts (`:142-154`).
  - `docs/DEV_GUIDE.md`: § Configuration (`:63-81`) and § Testing (`:83-100`).

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Phase 11 symbol names or file shapes differ from D-05 (all UNVERIFIED) | Adapter breakage; drift | The Task 0 audit; one adapter (`knowledge_io.py`); gaps fixed in the Phase 11 module | `12-01-SUMMARY.md` table; index-open tests |
| The build-time and query-time alias normalisers differ | VI/EN linking silently misses | One `alias_key` function; a parity test against the kg.json keys | `test_alias_keys_match_kg_compile_normaliser` |
| τ = 0.40 is wrong for bge-m3 | Empty packs, or off-topic evidence | No tuning in Phase 12; the D-44 dev-only sanity rule with a version bump and an ADR; Phase 17 dev tuning | Status counts in `retrieval_real_smoke.json` |
| qdrant-client API churn, or `MatchAny` behaving differently on list payloads | Wrong filtering | Pin `<1.20`; use only `upload_points`/`query_points`; `NumpyVectorStore` parity | `test_parity_with_numpy_store` |
| Nondeterministic tie order in Qdrant local mode | The determinism test flakes; IDs change | Over-fetch, round to 6 dp, sort by (−score, chunk_id) | `test_overfetch_tie_sort_deterministic` |
| A bge-m3 re-pull changes the digest | Index refused (correctly), which surprises the user | Document `ollama pull bge-m3:567m`; a clear `embedder_mismatch` | `test_embedder_digest_mismatch`; the status endpoint |
| CPU embedding RAM while Qwen is resident | Swapping; slow jobs | One batched call, `keep_alive:"0"`, `num_gpu:0`, the lease-ordered job (14 D-14) | SPK-02 JSON; Phase 17 P8 |
| Insight cache IDs ignore retriever changes (13 D-50 lacks retrieval versions) | A stale insight is served after tuning | Expose `retrieval_signature` (D-09); an interface note for Phase 13/14 | Review of Phase 13/14 plans; Phase 17 promotion |
| Gold bias: AI-assisted drafting, one student, small n | Inflated or noisy Phase 17 metrics | Disclosure; authored from the corpus only; group split; κ in Phase 17 | PROTOCOL.md; the manifest `drafted_by` |
| The test split is contaminated during Phase 12 | Invalid held-out estimate | The smoke runs dev qids only; the CLI refuses `--gold-split test`; the R run happens after the freeze | `test_gold_split_test_refused`; `created_at > frozen_at` |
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

**Decision (default applied):**
- **U-1 Gold-set authorship.** Default: the executor drafts the groups, nuggets, spans and EN/VI questions from the pinned corpus only. The student reviews, edits, corrects the Vietnamese and signs off. This is disclosed as "AI-assisted drafting, student-reviewed" in PROTOCOL.md and in `drafted_by`. The alternative is that the student writes everything, with the executor providing only tooling. Either way, **the student's sign-off is required before `gold freeze`**, and the R run (12-03 task 6) is blocked until then.

**Manual steps:**
- **Review and sign off the gold set** (≈4–6 h with drafts, ≈8–12 h from scratch; E), then run `gold freeze` or confirm that the executor may run it.
- **Allow the opt-in live tests and the real smoke** (≈5–10 min of CPU embedding through Ollama; the CLI takes the GPU lease). Make sure no GPU job or large Ollama model is active. Default: the executor may run them.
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
    - `test_alias_keys_match_kg_compile_normaliser`;
    - `test_only_tags_and_embed_endpoints_called` (no LLM translation);
    - `test_insufficient_no_question_match`.
- **RET-03 (I,S,R):**
  - Synthetic tests pass: `test_parity_with_numpy_store`, `test_reason_code[*]` (all 11), `test_backed_facts_invariant`, `test_determinism_same_content_sha` and `test_one_embed_call_per_request`.
  - **R:** `experiments/benchmarks/retrieval_real_smoke.json` records, on the real `idx_…` with the pinned bge-m3:
    - a 100% provenance pass on delivered items;
    - reason-coded drops;
    - backed facts OK;
    - plan-hash equality over 3 runs;
    - the content-hash equality result.
  - `test_retrieval_live_ollama.py` is green with `WSI_RUN_OLLAMA_TESTS=1`.
- **RET-04 (I,S):**
  - `test_retrieval_cli.py` (including `test_index_search_delegation`) passes, as do `test_every_reason_code_exercised`, `test_every_index_failure_reason_exercised`, `test_retrieval_modules_import_no_torch` and `test_qdrant_only_after_store_construction`.
  - The backend `test_api_process_does_not_import_torch` asserts that qdrant_client is absent.
- **RET-05 (I):**
  - `knowledge/eval/gold_v1/` holds 96 Q&A items and 8 report items, with spans, a group split and `manifest.json` `frozen_at`.
  - `gold validate --require-spans` exits 0.
  - `test_eval_gold_set.py` is green.
  - PROTOCOL.md carries the "student-authored, not clinician-validated" label and the authorship disclosure.

**Suites:**
- wsi_ai: the count at phase start plus the new tests. Record the exact number; the base 207 grows in Phases 4–11.
- backend: 88, unchanged in count (one test modified).
- experiments: 4 plus the new smoke-script tests.
- vitest 16 and Playwright 1: unchanged and green.

**Docs:**
- `docs/ARCHITECTURE.md`: rows for `retrieval/*`, `text/vi`, `evaluation/gold`; a "GraphRAG retrieval" data flow; on-disk entries for `knowledge/queries`, `knowledge/eval` and `evidence.json`.
- `docs/DEV_GUIDE.md`: the retrieval env keys, the retrieval and gold CLIs, and the opt-in live tests.
- `docs/TODO.md`: phase status.
- `AGENTS.md`: the repo map, test counts, and the rule "retrieval runs only in workers/CLI".
- The `src/ai/wsi_ai/__init__.py` docstring.

**ADRs** (the next free numbers in `docs/DECISIONS.md` at execution time; Phase 14 has claimed ADR-25, so check before numbering):
1. Deterministic GraphRAG retrieval: `qf-1.0.0`, KG expansion, weighted RRF with k = 60, facet-first budget, backed facts, `EvidencePack 1.0` as the only retrieval → generation contract, no reranker, no LLM translation.
2. Qdrant `:memory:` hydrated per call from immutable index files behind `VectorStore`. Amend Phase 11's ADR instead if it already covers this.
3. Gold set v1: span-based nuggets, group split with seed 1337, authored and frozen before tuning, with the authorship disclosure.
4. Conditional: the τ sanity adjustment, if D-44's exception was used.

</exit_checklist>

<deferred>
## Deferred Ideas
- **Phase 13:** the prompt-time evidence screen; pack merging and renumbering; citation validation; the one `FixtureRetriever`; folding `retrieval_signature` into `ins_`/`ans_` (interface note); importing `wsi_ai.text.vi` into `safety/normalize.py`.
- **Phase 14:**
  - the job kinds `insight_report`/`insight_followup` and the worker adapter around `open_rag_index`/`GraphRAGRetriever`;
  - lease holding and the embed → generate order;
  - the evidence-chunk route, the `index.*` status states and the Settings keys;
  - mapping `allow_synthetic_models` to `allow_synthetic`;
  - the FORBIDDEN_MODULES guard;
  - a `kb_index_build` job, which remains deferred.
- **Phase 17:**
  - pooling and qrels labelling;
  - R1/R2/R3 metrics and the BM25 baseline B0;
  - dev tuning of τ, `w_kg`, `k_vec` and `max_items`;
  - the embedder A/B against `qwen3-embedding:0.6b`;
  - VI alias extension if VI Recall@5 < 0.9 × EN, dev-derived and followed by a Phase 11 KG-only rebuild;
  - the one-time test run, P8 retrieval latency and the KG semantic audit;
  - the safety suite `knowledge/eval/safety_v1`.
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
*Context gathered: 2026-09-28*
