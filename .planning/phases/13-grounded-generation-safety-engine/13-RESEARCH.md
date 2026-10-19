# Phase 13: Grounded generation & safety engine — Research

**Researched:** 2026-10-19
**Domain:** LLM grounded generation (Ollama/Qwen2.5), deterministic EN/VI safety engineering, audit logging
**Confidence:** HIGH (in-repo contracts verified by reading source; Ollama mechanics verified against the SPK-01 spike artefacts on this host)

## Summary

Phase 13 builds the torch-free library `src/ai/wsi_ai/generation/`: a digest-pinned `OllamaProvider`
(raw httpx, streaming `/api/chat` with server-side JSON-schema `format`), a scripted `FakeProvider`,
a whitelist-built `GroundedInput v1` contract consumed from Phase 12 `EvidencePack 1.0` packs,
versioned prompts with a per-request cite enum, an EN/VI sanitiser + deterministic router with a
torch-free terminal path, a post-LLM rule engine `rules_v1` with repair loop and safe fallback,
versioned texts (`safety_texts.v1`), the structured `answer/1.0` contract, deterministic `ins_`/`ans_`
identity, an `AnswerCache` seam, an append-only audit DB, and a CLI with a live smoke run.

The single most important finding is that **13-CONTEXT.md (written 2026-09-29) is still
substantially accurate, but the as-built tree has drifted in ~20 concrete places** (new § below).
None of the drift invalidates the CONTEXT design; every item has a named adapter action. The
highest-impact items: (1) SPK-01 returned verdict `fallback` but ADR-29 (amended, user-accepted)
keeps the `qwen2.5:7b-instruct-q4_K_M` pin with `num_thread=12` — the LLMSpec pin stands, with a
re-measure task; (2) `wsi_ai.generation` already exists with the v0 safety-texts loader and the
`/api/assistant/safety-texts` route is merged — 13-01 extends, never replaces; (3) the glossary
already has 53 terms (≥40 satisfied); (4) `pydantic`/`httpx`, the `ollama` pytest marker and
`addopts -m 'not ollama'` are already in `pyproject.toml` — only `package-data` needs extending;
(5) there is no `paths.data_dir()` — the helper is `data_root()`; (6) Phase 12's as-built
`EvidencePack` requires publisher/language/retrieved_at non-null, so CONTEXT's snapshot-fallback
for those fields is dead — require them; (7) no new PyPI package is needed — constrained decoding
is server-side (Ollama `format`), validation is pydantic.

**Primary recommendation:** Execute CONTEXT's 4-plan shape split into ~8 fine-granularity plans
(13-04 is too large as written), I+S on `FakeProvider` + fixture packs, with exactly two
R-level human/hardware gates: the live Ollama suite/smoke (blocked until plan 11-31 installs
Ollama with user approval) and the optional trained-result smoke (code gate 09-02 already
satisfied: `INFERENCE_PIPELINE_VERSION = "1.1.0"` is in the tree).

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| LLM inference (Ollama chat, streaming, timeouts) | AI library (`wsi_ai.generation`) | — | Pure Python + httpx; must stay torch-free so the API process can import it |
| Grounded-input build, prompt build, schema build | AI library | — | Deterministic, dependency-free transforms over `result.json` + packs |
| Sanitiser / router / terminal answers | AI library (API-importable subset) | Backend API (calls it) | Phase 14 calls `sanitize_question`/`route_question`/`answer_router_terminal` in-process |
| Rule engine, repair policy, rendering, identity, audit | AI library | — | Deterministic; audit DB is a local SQLite file owned by the library |
| Job orchestration, routes, persistent cache/artifacts | Backend (Phase 14) | — | Explicitly out of Phase 13 scope |
| Answer rendering to UI/PDF | Frontend / Phase 15 | — | Consumes the `answer/1.0` contract only |

<user_constraints>
## User Constraints (from CONTEXT.md)

Canonical source: `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`
(`<domain>`, `<decisions>` D-01–D-65, `<plan_breakdown>`, `<user_actions>`, `<exit_checklist>`).
Locked decisions D-01–D-65, the requirements GEN-01..04 / SAFE-01..06, and the honesty target
(IMPLEMENTED + SYNTHETIC-TESTED library; REAL-VERIFIED only for the live `-m ollama` runs of
GEN-01 runtime mechanics; every Vietnamese string UNVERIFIED / Q-F) are adopted by reference —
reproducing all ~65 decisions verbatim here would duplicate the planner's primary input, so the
planner MUST read 13-CONTEXT.md `<decisions>` as the binding contract. Key locks restated:

- D-01 layout under `src/ai/wsi_ai/generation/`; D-02 torch-free import rule with the exact
  allowlist (incl. `wsi_ai.evidence_io`, excl. `wsi_ai.retrieval`); no evidence file I/O.
- D-05 `GenerationSettings` frozen dataclass with the three separate gates (`allow_synthetic`
  model-provenance only, `allow_fake_llm` test doubles, `GenerationRequest.allow_fixture_evidence`
  pipeline-parameter only, R-45); D-08 gate matrix; D-06 LLMSpec pin `qwen2.5:7b-instruct-q4_K_M`.
- D-09–D-13 provider layer over raw httpx; D-14–D-20 GroundedInput v1 + builder + screens.
- D-21–D-26 prompts-1.0.0, dynamic cite-enum schema, `gloss_v1`, VI direct generation.
- D-27–D-31 sanitiser/router/terminal path; D-32–D-38 `rules_v1`; D-39–D-41 repair/fallback.
- D-42–D-49 texts v1 (all 12 v0 keys preserved), R-44 `format_confidence_percent`, R-34 block
  order, attribution from registry snapshot, `answer/1.0`.
- D-50–D-52 identity/versions/cache seam; D-53–D-56 audit + replay; D-57–D-61 pipeline/CLI/smoke.
- D-62–D-65 tests, rule data, version pins, honesty labels.

### Claude's Discretion (from CONTEXT.md)

Helper splits inside listed modules; exact regex forms beyond the §8.2 seeds; token-estimation
constants; reader-thread watchdog vs equivalent; extra FakeProvider scenarios; EN fixed-text
wording (meaning-preserving, rules-passing); R-LEAK-01 n-gram exclusion spans; CLI formatting;
`kg_path` ids (default) vs names.

### Deferred Ideas (OUT OF SCOPE)

Phase 14 (jobs, routes, status service, settings, persistent cache/artifacts); Phase 15
(renderer UI, PDF, badges, VI sign-off UI-05); Phase 17 (red-team, NLI/Selene, ablations,
`rules_v2`); v2 (SSE, Qwen3Guard screen, cancel API, hosted providers); Phase 11 index-time
quarantine (already scoped there).
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description (from REQUIREMENTS.md) | Research Support |
|----|------------------------------------|------------------|
| GEN-01 | Provider protocol + `OllamaProvider` (raw httpx, streaming NDJSON, digest pin vs `/api/tags`, first-chunk/idle/total timeouts, cancel, frozen runner options) + scripted EN/VI `FakeProvider` | Standard Stack (Ollama `/api/chat` shape verified against spike `ollamalib.py` + `llm_runtime.json` structured/enum rates 1.0); Code Examples |
| GEN-02 | `GroundedInput v1` (pydantic `extra="forbid"`) built only from `result.json` + EvidencePack; contract test proves forbidden fields unserialisable; synthetic/unavailable refused except watermarked test mode | As-built rows 1–4, 12–14 (exact helper signatures, provenance constants, pack schema) |
| GEN-03 | Versioned prompts + per-request JSON schema with cite enum from actual evidence IDs; VI from EN evidence via reviewed `gloss_v1` (ships UNVERIFIED, Q-F) | As-built rows 8, 15 (glossary 53 terms, schema `glossary/1.0`); spike structured-output proof |
| GEN-04 | Pipeline retrieval → grounded → provider → engine → repair (≤2 report, ≤1 follow-up) → fallback → render; cache reuse only on full identity match (R-17) | As-built rows 13–14 (`index_identity` superset, `retrieval_signature` exact form) |
| SAFE-01 | Deterministic pre-LLM router on EN/VI/stripped VI; terminal categories get templates with zero LLM calls; urgent-first; treatment framing; stricter wins; `router_version` logged | Architecture Patterns (router table, precedence) |
| SAFE-02 | Sanitiser: NFC, control/zero-width/bidi strip, ChatML removal, angle-bracket map, 500-char cap, PII scrub, injection flags; single `<grounded_input>` JSON block | As-built rows 6–7 (normalize + privacy patterns) |
| SAFE-03 | `rules_v1` EN+VI on normalised text (NFC, casefold, tone canonicalisation, stripped copy); STRUCT/LANG/CITE-01..04/LINK/DOSE/DRUG/RX/TX-negation-aware/DX/STAGE/CONF/PII/LEAK/REF-DISC-URG; ≥10+/≥10− examples per rule per language; 200-sentence FP corpus measured | As-built row 6; Pitfalls (regex FP); Validation map |
| SAFE-04 | Renderer adds code-owned fixed blocks EN/VI from versioned texts; structured answer contract (R-16 merge) | As-built rows 5, 10–11 (v0 keys, snapshot shape, R-44 formatter) |
| SAFE-05 | Append-only audit DB (`generation_requests`, `generation_attempts`, `filter_verdicts`, triggers); full provenance; raw output local-only | Architecture Patterns (JobStore discipline mirrored) |
| SAFE-06 | 14 named T-INJ-01..14 + rule suites pass; import test proves no torch | Code Examples (subprocess guard pattern); As-built row 2 note |
</phase_requirements>
## As-built vs 13-CONTEXT assumptions (context-drift audit)

All paths relative to repo root. Every value below was read from source this session
([VERIFIED: path:lines]); quotes are verbatim.

| # | Symbol / file | CONTEXT expectation | Actual (verified) | Impact | Adapter action |
|---|---|---|---|---|---|
| 1 | `wsi_ai.inference.results.model_confidence` | `model_confidence(result) -> (value, calibrated)`, R-30 [ASSUMED from CONTEXT] | Matches exactly [VERIFIED: src/ai/wsi_ai/inference/results.py:46-55]: `def model_confidence(result: Mapping[str, Any]) -> tuple[float, bool]:` — returns `(calibrated_class_probabilities[predicted], True)` else `(class_probabilities[predicted], False)` | None | Use as specified; never read `calibrated_class_probabilities` directly |
| 2 | `wsi_ai.inference.results.format_confidence_percent` + `src/ai/tests/fixtures/confidence_format_cases.json` | R-44 exact-binary formatter; shared case file | Match [VERIFIED: src/ai/wsi_ai/inference/results.py:60-88]: `Decimal(value) * 100` quantized `0.1` `ROUND_HALF_UP`, EN `"87.4%"`, VI comma, `-0 → "0.0%"`; fixture exists with `"schema": "confidence-format-cases/1.0"` and cases 0.874/0/1/0.8745/0.9995/0.00049/0.05 + ICU trap rows | None | Rendered confidence calls only this helper; assert the fixture verbatim |
| 3 | `src/ai/wsi_ai/models/model_card.py` | Referenced (card fields) | Exists [VERIFIED: path listing 2026-10-19] | None | Read at plan time for `model_confidence_meaning` text inputs |
| 4 | `result.json` fields / `INFERENCE_PIPELINE_VERSION` | 1.1.0 after 09-02; `encoder_ids`; `calibrated_class_probabilities` optional | All landed: `INFERENCE_PIPELINE_VERSION = "1.1.0"` [VERIFIED: src/ai/wsi_ai/inference/results.py:31] via commit `acd4954 feat(09-02)`; `result.json` carries `"encoder_ids": [entry.identity["encoder_id"] for entry in entries]` [VERIFIED: src/ai/wsi_ai/inference/pipeline.py:257], `"calibrated_class_probabilities": calibrated_probs` (nullable) [:267], `"pipeline_version": INFERENCE_PIPELINE_VERSION` [:280]; provenance constants `PROVENANCE_TRAINED = "trained_on_labeled_data"`, `PROVENANCE_SYNTHETIC = "synthetic_test_fixture"` [VERIFIED: src/ai/wsi_ai/models/checkpoint.py:67-69]; attention.h5 schema 1.1 (`class_contribution`, stored `logits`) confirmed in results.py module docstring | R-47 code gate already satisfiable; builder must handle `encoder_ids` list (fallback `[encoder_id]` for legacy). Attention fields are forbidden input (never in GroundedInput) | Keep D-08/D-15 as written; CLI stale-check compares `pipeline_version != "1.1.0"` |
| 5 | Phase 10 safety texts v0 | 10-01 creates v0 keys + loader; 13-01 extends | Superset of expectation — already merged: `src/ai/wsi_ai/generation/{__init__.py,safety_texts.py,texts/safety_texts.v0.yaml}` (commits `17e3455`, `84d50cf`); loader `load_safety_texts(version="v0") -> SafetyTexts` with `get(key, lang, **vars)` strict interpolation, `.as_dict/.review_status/.unverified_keys/.allowed_negations/.allowed_data_terms`, 16-hex sha [VERIFIED: src/ai/wsi_ai/generation/safety_texts.py:201-214,155-199]; `REQUIRED_V0_KEYS` = `"banner"`, `"scope_note"`, `"confidence_label"`, `"confidence_note"`, `"model_confidence_meaning.uncalibrated"`, `"model_confidence_meaning.calibrated"`, `"heatmap_note"`, `"heatmap_caption"`, `"contribution_note"`, `"gallery_note"`, `"encoder_note_imagenet"`, `"synthetic_watermark"` [VERIFIED: safety_texts.py:30-43]; v0 file header is `"schema_version": "safety-texts/0"`, `"texts_version": "texts-0.1.0"`, `"review": {"vi": "UNVERIFIED", ...}` [VERIFIED: safety_texts.v0.yaml:1-8] — NOT the `texts/1.0`-style header CONTEXT D-42 sketches for v1 (that sketch is for the new v1 files only, no conflict); route `GET /api/assistant/safety-texts` merged (10-10) [VERIFIED: src/backend/app/api/routes/assistant.py:29-41] loading v0 at startup [VERIFIED: src/backend/app/main.py:36] | 13-01 extends this loader (no second loader); every v0 key stays with same meaning; `wsi_ai/generation/__init__.py` stays import-light (docstring only) | Plans: extend `SafetyTexts` to multi-file v1 sets; add 13-04 compat note for Phase 14 D-32 route migration |
| 6 | Phase 11 `wsi_ai.text.normalize` (`alias_key`, NFC) | R-31 shared normaliser | Exists with richer API than CONTEXT assumes: `nfc`, `strip_invisible`, `unify_hyphens`, `collapse_ws`, `clean_text`, `canonical_vi_tones`, `fold`, `alias_key`, `strip_vi_diacritics`, `syllable_count`, `stripped_alias_key`, `alias_keys`, `ALIAS_LANGUAGES = ("en", "vi")` [VERIFIED: src/ai/wsi_ai/text/normalize.py:112-232]; package import path is `wsi_ai.text.normalize` (dir `src/ai/wsi_ai/text/`) | D-32 composition confirmed feasible; no second tone table | `normalize_for_rules` = thin wrapper (NFKC digits + decimal-comma rule-local only) |
| 7 | `wsi_ai.knowledge.registry.is_fixture_source` | R-32 fixture gate | Matches, casefold semantics: `FIXTURE_SOURCE_PREFIXES = ("synthetic_", "evalfixture_")` [VERIFIED: src/ai/wsi_ai/knowledge/registry.py:158]; `def is_fixture_source(source_id: str, flags: Any = None) -> bool:` — "True for a casefolded fixture prefix or a truthy `synthetic` flag" [VERIFIED: registry.py:1104-1113]; `PackFlags.synthetic: StrictBool` is documented as "comes from `is_fixture_source`" [VERIFIED: src/ai/wsi_ai/retrieval/evidence_pack.py:283-285] | None — CONTEXT's spellings (`synthetic_*` incl `synthetic_fixture_*`, `evalfixture_*`, item/pack `synthetic` flags) all hold | Use the helper, never local prefix checks. NOTE a second, unrelated flag exists: `WSI_ALLOW_SYNTHETIC_CORPUS == "1"` (registry.py:159, `synthetic_corpus_allowed`) governs corpus builds — planner must not confuse it with Phase 13's `allow_synthetic` (model provenance) |
| 8 | Glossary `gloss_v1` + `wsi_ai.knowledge.glossary` | 11-01 owns file + `GlossaryFile`; 13-02 extends to ≥40 terms | File `knowledge/glossary/nsclc_terms.en-vi.yaml` with `schema: glossary/1.0`, `glossary_version: gloss_v1`, `review: {status: UNVERIFIED, ...}`; **53 terms counted** (≥40 already satisfied); model `GlossaryTerm`/`GlossaryFile` (`glossary_version: pattern ^gloss_v\d+$`) + `load_glossary_file(path) -> GlossaryFile` raising `RegistryError` on non-NFC/dup-id/dup-vi/>300-char [VERIFIED: src/ai/wsi_ai/knowledge/glossary.py:32-86,112-131] | 13-02 likely adds zero terms; work reduces to loader wrapper + `{{GLOSSARY_BLOCK}}` | Still assert ≥40 + NFC + uniqueness in tests (guards regressions from Phase 11 edits); glossary stays unindexed in v1 |
| 9 | Phase 11 GPU-lease / embedder / errors / exit codes | `OllamaEmbedder`, `GpuLease`, `gpu_session` CPU trap, `gpu_busy`=4 | Confirmed with exact signatures: `OllamaEmbedder(spec, *, host, timeout_s=120, options=None, keep_alive=None, batch_size=1, transport=None)` [VERIFIED: src/ai/wsi_ai/knowledge/embedders.py:242-265], allowlist `_ALLOWED_PATHS = frozenset({"/api/tags", "/api/embed"})` [:232], `truncate: false` embed loop, injectable `transport` (MockTransport pattern for I+S tests); `GpuLease` [VERIFIED: src/ai/wsi_ai/runtime/gpu_lease.py:133], `gpu_session(*, device, mode="auto", holder_kind, holder_id, purpose, ...)` [VERIFIED: src/ai/wsi_ai/runtime/gpu_session.py:102-131] with no-silent-CPU-fallback discipline; `unload_ollama_models(host=None, *, timeout_s=10.0, poll_s=0.5, request_timeout_s=2.0, known_models=())` [VERIFIED: gpu_lease.py:303-312] (compatible with CONTEXT D-12's shorthand); knowledge error convention `GPU_BUSY_CODE = "gpu_busy"`, `GPU_BUSY_EXIT_CODE = 4` (`EXIT_UNAVAILABLE`) [VERIFIED: src/ai/wsi_ai/knowledge/errors.py:57-66] vs `gpu_session.GPU_BUSY_EXIT_CODE = 5` for vision CLIs — per-family tables, match on `error_code` never the number (AGENTS.md) | CONTEXT D-60's generation-CLI table (0/2/3/4/5) is its own family — keep it, but document the mapping explicitly | Planner: generation CLI follows D-60; `gpu_busy` from lease acquisition surfaces as the D-60 code the plan assigns (recommend exit 3 "LLM not ready" if busy during smoke, since Ollama contention is transient — record as open question OQ-6) |
| 10 | `sources.json` snapshot shape for attribution | `sources-snapshot/1.0` `{registry_schema_version, corpus_id, corpus_version, labels, sources}` | Matches: `SourcesSnapshot` with `schema_version: Literal["sources-snapshot/1.0"]`, `registry_schema_version: Literal["sources/1.0"]`, `corpus_id`, `corpus_version`, `labels`, `sources: dict[str, SnapshotEntry]` [VERIFIED: src/ai/wsi_ai/knowledge/index_files.py:130-137]; `SnapshotEntry(_SourceCore)` + `source_sha256`, `retrieved_at`, `fetch: Pin` [VERIFIED: src/ai/wsi_ai/knowledge/registry.py:497-505]; `_SourceCore` carries `title, publisher, url (HttpsUrl|None), language, jurisdiction?, publication_year?, source_version?, evidence_type?, licence, display_allowed?, attribution?` [VERIFIED: registry.py:446-470] | D-45 resolver design confirmed; `display_allowed` + licence permission both required for snippets | `RegistrySnapshotResolver` reads `SourcesSnapshot`-shaped mappings; `FixtureResolver` over packaged synthetic snapshot |
| 11 | `retrieval_signature` + `index_identity()` | Phase 12 D-32 keys as contract | Exact: `retrieval_signature(qf_version, retriever_version, templates_sha256, config_sha256) -> "{qf}\|{retriever}\|tpl:{12}\|cfg:{12}"` [VERIFIED: src/ai/wsi_ai/retrieval/canonical.py:48-59]; `GraphRAGRetriever.index_identity()` returns a SUPERSET — `"index_id", "kg_version", "qf_version", "retriever_version", "embedding_model_id", "corpus_version", "templates_sha256", "retriever_config_sha256", "retrieval_signature"` [VERIFIED: src/ai/wsi_ai/retrieval/retriever.py:219-232]; entry verbs are `retrieve_pack` / `retrieve_with_trace(req: RetrievalRequest)` (no bare `retrieve`) | D-50's five retrieval components all present; extras passed through, never dropped | Phase 13 `Retriever` protocol is its own seam (D-58); Phase 14 adapts `retrieve_with_trace` |
| 12 | `EvidencePack` 1.0 | D-16 field list; `metadata.url` always-present-nullable; pack order; content hash excludes timings | Confirmed, with two refinements: `EvidencePack` has `schema_version: Literal["evidence-pack/1.0"]`, `status: ok|insufficient_evidence` + `status_reason`, `synthetic: StrictBool`, `index: PackIndex`, `retriever: PackRetriever{retrieval_signature,...}`, `input: PackInput{intent: summary|next_steps|follow_up, task_id, predicted_label, label_node_id, question?, confidence?, output_language}`, `items: PackItem{key E1..Ek contiguous (validator), chunk_id, fused_rank, fused_score, selected_by: facet_first|score_fill, signals, text, metadata: PackMetadata, flags: PackFlags}`, `kg{seeds, linked_entities, nodes, facts}`, `budget`, `content_sha256`, `timings_ms` [VERIFIED: src/ai/wsi_ai/retrieval/evidence_pack.py:86-124,221-335,336-424]; `PackMetadata.url: str | None = None` with docstring "always present and null when the registry has no https URL" and `jurisdiction` always-present-nullable [VERIFIED: evidence_pack.py:243-266]; `with_hash()` excludes `timings_ms` + self [VERIFIED: :412-424]; `evidence_type` includes `"project_statement"` [VERIFIED: registry.py:97-105] | REFINEMENT A: `PackMetadata` requires `publisher`, `language`, `retrieved_at` NON-NULL (`min_length=1`) — Phase 12 validation rejects packs missing them before Phase 13 sees them, so CONTEXT D-16's "missing → resolve from snapshot, else GroundingError" path is unreachable for real packs; keep it only for the lenient read-model against hand-written fixtures. REFINEMENT B: item `fused_rank`/`selected_by`/`facet_id` and query `origin: template|confidence|question|anchor` exist — useful for round-robin + `retrieval.{rank,score,method,facet_id}` in answer/1.0 | `EvidencePackIn` (pydantic, `extra="ignore"`) mirrors required fields; publisher/language/retrieved_at required (no snapshot fallback in the hot path) |
| 13 | `wsi_ai.evidence_io` location + API | Stdlib module; `canonical_json_bytes`, `pack_content_sha256`, `evidence_json_bytes`; R-50 | Top-level module `src/ai/wsi_ai/evidence_io.py` (NOT under `retrieval`) with `canonical_json_bytes`, `sha256_hex`, `pack_content_sha256`, `evidence_json_bytes` (canonical intent order), `write_evidence_json`, `read_evidence_json` [VERIFIED: src/ai/wsi_ai/evidence_io.py:37-161] | Import allowlist cites the right path; AST test must forbid `write_evidence_json`/`read_evidence_json`/literal `evidence.json` under `wsi_ai.generation` | `evidence_packs_sha256 = sha256(evidence_json_bytes(packs))` exactly |
| 14 | Phase 12 → 13 conformance tests | Packs that "currently SKIP while Phase 13 is absent" | Precisely two gates in `src/ai/tests/test_retrieval_golden_packs.py`: `test_generation_fixture_packs_validate` skips unless `src/ai/wsi_ai/generation/testing/packs/*.json` exist; `test_golden_packs_validate_against_phase13_read_model` does `pytest.importorskip("wsi_ai.generation.grounding", reason="Phase 13 is absent.")` then requires attribute `EvidencePackIn` [VERIFIED: test_retrieval_golden_packs.py:118-140]. Golden packs present: `packs/{summary_luad,next_steps_luad_low,follow_up_vi,insufficient}.json` + `evidence_pack.schema.json` + `version_pins.json` | Phase 13 MUST create `wsi_ai.generation.grounding.EvidencePackIn` (+ `build_grounded_input`) and `testing/packs/` fixture packs or these stay skipped | Add an explicit 13-01/13-02 task + verify command running those two tests un-skipped |
| 15 | Phase 4 LLM spike (SPK-01) + ADRs | Qwen2.5-7B via Ollama, digest pins | Measured, with a twist: `experiments/benchmarks/llm_runtime.json#/decision` = `verdict: fallback` (only reason `swap_out_pages_above_limit`; decode 10.5 tok/s passed), `structured_output_ok: true`, `num_ctx: 8192`, `num_thread: 12`; structured probe: `json_valid_rate: 1.0, enum_valid_rate: 1.0` on enum `[M1,E1,E2,E3]` — the dynamic-cite-enum design is proven on this host; ADR-29 ACCEPTED WITH AMENDMENT (user 2026-10-11): "D2 is kept. Phase 13 LLMSpec pins `qwen2.5:7b-instruct-q4_K_M` at digest `845dbda0…697e`, `num_ctx` 8192, `num_thread` 12, KV `default`, `keep_alive` 10m"; `q4_K_S` stays an UNMEASURED alternative; swap failure "to be re-measured in a quieter window before Phase 13 sets its LLMSpec pins" [VERIFIED: docs/DECISIONS.md:465-486]; spike client `experiments/spikes/ollamalib.py` gives the httpx-stream + `transport`-injectable + `normalise_digest` (strips `sha256:`) + `parse_ps` (computes `gpu_fraction`, reads `digest/size/size_vram/context_length`) patterns [VERIFIED: ollamalib.py:61-100,121-242] | D-06 pin stands (K_M) — CONTEXT's conditional fallback never triggered. Planner must add the quiet-window re-measure as a task; live suite uses `num_thread: 12` | `LLM_SPECS` v1 entry = K_M pin exactly; digest compare strips `sha256:` + lowercases |
| 16 | `wsi_ai.runtime.paths` API (R-25/R-42) | `repo_root`, `data_dir()`, `gpu_lock_path`, `PathConfigError` | DRIFT: there is NO `data_dir()` — the helper is `data_root()` [VERIFIED: src/ai/wsi_ai/runtime/paths.py:120-123]; siblings `repo_root()` [:109], `gpu_lock_path()` [:154], `PathConfigError` [:70], `knowledge_dir()`/`knowledge_data_dir()`/`rag_indexes_dir()` [:192-202] all exist. Nothing references `data/assistant`, `WSI_ASSISTANT_DIR` or `WSI_ALLOW_FAKE_LLM` yet (grep empty) | Every CONTEXT `data_dir()` / `paths.data_dir()` reference must read `data_root()`; assistant/audit path convention is created by Phase 13 | `assistant_dir = data_root()/assistant` default; env override must be absolute (`PathConfigError` on relative) |
| 17 | `pyproject.toml` D-04 deltas | Add pydantic/httpx deps, package-data, marker + addopts | THREE OF FOUR ALREADY DONE: `dependencies` already contain `"httpx>=0.27,<1"` and `"pydantic>=2.6,<3"` [VERIFIED: src/ai/pyproject.toml:18-19]; pytest section already has `addopts = "-ra -q -m 'not ollama'"` + `markers = ["ollama: ..."]` [VERIFIED: :63-66]; venv has httpx 0.28.1 + pydantic 2.14.0. REMAINING: `package-data` has only `"wsi_ai.generation" = ["texts/*.yaml"]` [VERIFIED: :60-62] — CONTEXT also needs `prompts/*.txt`, `prompts/*.yaml`, `testing/*.json`, `testing/packs/*.json`, `testing/results/*.json` | 13-01 only extends package-data; no dependency or marker work | Verify editable install still resolves new subpackages without reinstall |
| 18 | `wsi_ai/__init__.py` subpackage list | Add `generation` to docstring list | NOT yet added — docstring lists imaging…`evidence_io` but no `generation` [VERIFIED: src/ai/wsi_ai/__init__.py:1-20] | Trivial | 13-01 appends the `generation` line |
| 19 | Phase 10 merged subset | 10-01 safety texts/screening endpoints; 10-02 Screening tab | PARTIAL: merged through 10-10 (10-04..10-10 SUMMARYs exist; safety-texts v0 + route landed). NOT merged: logical 10-01 closure, screening endpoints 10-23, Screening tab 10-02 (per task brief; 10-11..10-32 plans unexecuted) | Phase 13's actual needs (v0 keys + loader + route shape) are all met by the merged subset | 13-04 compat shim targets the MERGED v0 loader/route, not the unmerged endpoints; no Phase 13 task waits on 10-02/10-23 |
| 20 | Phase 11/12 completion | 11: 28/32; 12: 9/12 (12-10/11/12 pending); real corpus/KG/index not built; 11-31 (Ollama install, `autonomous: false`, user approval) pending | Consistent with tree: Ollama NOT installed (`which ollama` empty); `test_knowledge_live_ollama.py`-style `-m ollama` markers exist and deselect by default | All I+S work uses `FakeProvider` + fixture packs/snapshots; every `-m ollama` task is R-gated | 13-04 live tasks depend on 11-31 (Ollama on host) + 04-03 model pull; NOT on 12-10/11/12 or a real index |
| 21 | Suite sizes in CONTEXT exit checklist | "207 existing" ai tests; backend 88; experiments 4; vitest 16 | STALE: AGENTS.md (2026-10-19) records backend 208, ai 1728+1 skipped, experiments 599, frontend vitest 35 + Playwright 1 | Checklist counts must be re-baselined at execution | Each plan's verify step records actual passed/skipped counts; do not assert 207/88/4/16 |
| 22 | Next ADR numbers | "next free numbers, skipping ADR-25" | Tree now holds ADR-28..ADR-42 (ADR-42 Table-5 ablation last) [VERIFIED: docs/DECISIONS.md:680-1798] | Phase 13 ADRs take ADR-43, ADR-44, ADR-45 | Planner assigns exactly these three numbers |

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Ollama server (`/api/chat`, `/api/tags`, `/api/version`, `/api/ps`, `/api/generate`) | ≥ 0.5.0 (`min_ollama_version`; spike measured 0.32.4 — see Pitfall P-1) | Local LLM runtime; streaming chat with server-side JSON-schema `format` | ADR-28 pins Ollama as the external digest-pinned runtime; SPK-01 proved `json_valid_rate 1.0, enum_valid_rate 1.0` on a dynamic `[M1,E1,E2,E3]` enum [VERIFIED: experiments/benchmarks/llm_runtime.json#/results/structured] |
| httpx | 0.28.1 installed; floor `>=0.27,<1` in deps [VERIFIED: src/ai/pyproject.toml:18] | HTTP client for `OllamaProvider` (`Client(trust_env=False)`, streaming, injectable `MockTransport`/`BaseTransport` for I+S tests) | Already the tree's Ollama HTTP layer: spike client and `OllamaEmbedder` both use httpx with `transport=` injection [VERIFIED: experiments/spikes/ollamalib.py:121-152; src/ai/wsi_ai/knowledge/embedders.py:242-265] |
| pydantic v2 | 2.14.0 installed; floor `>=2.6,<3` [VERIFIED: src/ai/pyproject.toml:19] | All contracts (`GroundedInput`, output models, `EvidencePackIn`, `AnswerContract`, settings); `extra="forbid"/"ignore"`, frozen models | Tree-wide contract standard (retrieval, registry, glossary all pydantic `_Model`) |
| PyYAML | 6.0.3 installed | Prompt files, `repair_messages.v1.yaml`, `safety_texts.v1.*.yaml`, suggested questions, fixtures | `yaml.safe_load` only (never `yaml.load`) per safety_texts.py discipline |
| stdlib (`sqlite3`, `hashlib`, `json`, `re`, `unicodedata`, `importlib.resources`) | Python ≥3.11,<3.15 | Audit DB (WAL + triggers), sha pins, canonical JSON, rules, NFC, packaged data | Keeps the package torch-free and dependency-free |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `wsi_ai.inference.results` | tree | `model_confidence`, `format_confidence_percent` | Always (R-30/R-44); never reimplement |
| `wsi_ai.privacy` | tree | `TCGA_BARCODE`, `GDC_UUID`, `INTERNAL_ID`, `PATH_LIKE`, `scan_public_payload` | Leak scan (D-15), sanitiser PII (D-27), R-PII-01 (D-34) |
| `wsi_ai.text.normalize` | tree | NFC/invisible-strip/tone-fold/alias keys | Sanitiser, router, `normalize_for_rules` base |
| `wsi_ai.knowledge.registry` | tree | `is_fixture_source` ONLY | Fixture gates (D-08/D-15); never import anything else from it (torch/weight risk + layering) |
| `wsi_ai.knowledge.glossary` | tree | `GlossaryFile` / `load_glossary_file` ONLY | Glossary loader wrapper |
| `wsi_ai.evidence_io` | tree | `canonical_json_bytes`, `pack_content_sha256`, `evidence_json_bytes` | Pack hashing (D-15); NEVER `write/read_evidence_json` |
| `wsi_ai.runtime.paths` | tree | `repo_root()`, `data_root()` (NOT `data_dir`), `gpu_lock_path()` | All paths; never CWD-relative |
| `wsi_ai.runtime.gpu_lease` / `gpu_session` | tree, lazy import inside functions | `GpuLease`, `unload_ollama_models`, `gpu_session` | Live smoke/CLI only; lazy so import guard stays green |
| `wsi_ai.evaluation` (Wilson) | tree, lazy in CLI | FP-corpus CIs (R-36) | `fp-report` command only |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Raw httpx provider | `ollama` PyPI client | Rejected (CONTEXT D-04, locked): extra dep, hides streaming/timeout control, untestable without server |
| Client-side constrained decoding (outlines/guidance/lm-format-enforcer) | — | Rejected: Ollama `format` enforces the schema server-side (proven 1.0 valid rate); any client package adds torch/transfomers weight and breaks the import guard |
| Guardrails AI / NeMo / Llama Guard / Presidio | In-house `rules_v1` + router | Rejected (CONTEXT D-04 + ADR-43): deterministic, auditable, no model downloads, VI-tailored |
| `jsonschema` PyPI validation | pydantic `TypeAdapter` re-parse | Rejected: no new dep; pydantic already validates every LLM output shape |

**Installation:** No new packages. `pip install -e ".[dev]"` sufficiency already holds
(httpx/pydantic/PyYAML/pytest in place). If metadata must be refreshed after adding
subpackages: `cd src/ai && ../backend/.venv/bin/pip install --no-build-isolation --no-deps -e .`

## Package Legitimacy Audit

No external package is installed by Phase 13. Constrained decoding needs no client library
(server-side `format`, proven by SPK-01 structured probe); VI handling is stdlib `unicodedata`
+ the existing `wsi_ai.text.normalize`; JSON-schema validation is pydantic (already a dep).

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| (none proposed) | — | — | — | — | — | No install; approval-gated install recommendation: none needed |

**Packages removed due to [SLOP] verdict:** none.
**Packages flagged as suspicious [SUS]:** none.
*Pre-approved tree deps reused (not installed here): `httpx` 0.28.1 (BSD-3-Clause, verified
via PyPI `https://pypi.org/pypi/httpx/json` this session), `pydantic` 2.14.0, `PyYAML` 6.0.3 —
all already in `src/ai/pyproject.toml` dependencies.*
## Architecture Patterns

### System Architecture Diagram

```text
result.json ──whitelist──▶ build_grounded_input ──markup+leak screen──▶ GroundedInput v1
EvidencePacks ──quota/round-robin/dedup──▶ (E1..Ek renumber, KG remap) ──┘      │
FixtureRetriever / Phase-14 adapter ──packs──▶ evidence screens (INJ/DOSE/UKNUM) │
SanitizedQuestion ──route──▶ terminal? ──YES──▶ render_router_answer ─▶ answer/1.0
      │                         NO                                              │
      ▼                         ▼                                               ▼
cache? ──HIT──▶ return    verify_model ─▶ retrieve packs ─▶ build_messages ─▶ chat(schema)
                                                                              │ pass?
                                                              ┌──repair◀──engine.check──┘ (≤2/≤1)
                                                              ▼ limit
                                                     render + invariants ─▶ answer/1.0
                                                              │ fail
                                                              ▼
                                                     fallback answer/1.0
Every step writes generation_requests / generation_attempts / filter_verdicts.
```

File mapping: `contracts.py` (types) → `grounding.py` → `schema_builder.py`/`prompt_builder.py` →
`provider.py`/`ollama_provider.py`/`fake_provider.py` → `safety/*` (`normalize`, `ruleset`,
`rules_en/vi`, `citations`, `engine`, `evidence_checks`, `repair`) → `render.py` →
`answer_contract.py` → `identity.py`/`versions.py`/`cache.py` → `audit.py`/`replay.py` →
`pipeline.py` → `cli.py`. Cross-cutting: `errors.py`, `config.py`, `llm_specs.py`,
`safety_texts.py`, `attribution.py`, `glossary.py`, `sanitize.py`, `router.py`,
`router_patterns.py`, `testing/*`.

### Recommended Project Structure

```text
src/ai/wsi_ai/generation/
├── __init__.py            # docstring + GENERATION_PIPELINE_VERSION only
├── errors.py config.py llm_specs.py provider.py ollama_provider.py fake_provider.py
├── contracts.py grounding.py schema_builder.py prompt_builder.py
├── prompts/{system,report,followup,followup_treatment,repair}.v1.txt
├── prompts/repair_messages.v1.yaml
├── glossary.py sanitize.py router_patterns.py router.py
├── safety/{normalize,rules_common,rules_en,rules_vi,ruleset,citations,engine,
│           evidence_checks,repair}.py
├── safety_texts.py texts/{safety_texts.v1.en.yaml, safety_texts.v1.vi.yaml,
│           suggested_questions.v1.yaml}
├── answer_contract.py attribution.py render.py identity.py versions.py cache.py
├── audit.py replay.py pipeline.py cli.py
└── testing/{fake_scenarios,fixture_retriever}.py
    testing/{packs/evidence_pack.{summary,next_steps,follow_up}.json,
             results/result.synthetic.json, sources_snapshot.synthetic.json}
```

### Pattern 1: Digest-pinned Ollama client over raw httpx (from tree precedent)

**What:** One request-building choke point with an allowlisted path set, `transport=` injection
for `httpx.MockTransport` tests, `normalise_digest` (strip `sha256:`, lowercase), `/api/ps`
parsing for `size_vram`. **When to use:** `OllamaProvider` and only it imports httpx.
**Example (tree source):** `experiments/spikes/ollamalib.py:121-242` (`OllamaClient._request`,
`chat_stream` with `format`, `keep_alive`, `options`); `src/ai/wsi_ai/knowledge/embedders.py:242-300`
(`OllamaEmbedder._request` allowlist-first pattern).

### Pattern 2: Pydantic forbid/frozen contracts + snapshot-pinned schemas

**What:** Every wire contract is `extra="forbid"` (strict) or `extra="ignore"` (read-model only),
with `model_json_schema()` snapshots committed as fixtures. **When to use:** all of
`contracts.py`, `answer_contract.py`, `EvidencePackIn`. Precedent: `EvidencePack` validators
(contiguous E-keys, status, KG references) in `retrieval/evidence_pack.py:368-410`.

### Pattern 3: Audit discipline copied from JobStore

**What:** Short-lived connections, WAL, `busy_timeout=30000`, `BEGIN IMMEDIATE` multi-row writes,
parent-dir creation, `gen_` + `uuid4().hex[:16]` IDs. **When to use:** `audit.AuditStore`.
**Source:** `src/ai/wsi_ai/workers/job_store.py:136-176` [CITED: in-repo precedent, CONTEXT code-context].

### Pattern 4: Subprocess import guard (torch-free proof)

**What:** A clean-subprocess test importing every `wsi_ai.generation.*` module and asserting
`torch`, `torchvision`, `timm`, `qdrant_client`, `weasyprint`, `transformers`,
`sentence_transformers`, `safetensors.torch`, `wsi_ai.retrieval` absent from `sys.modules`
(because `tests/conftest.py` imports numpy/imaging and sibling tests import torch).
**Source:** `src/backend/tests/test_analysis_api.py:178-196` pattern; backend guard also asserts
via live GETs over seeded routes (Phase 10 10-01 truth).

### Anti-Patterns to Avoid

- **Importing `wsi_ai.retrieval` or `wsi_ai.knowledge.*` beyond the two named leaf functions:**
  pulls qdrant/networkx/torch-adjacent weight into the API process; use `EvidencePackIn`
  (`extra="ignore"`) + `evidence_io` instead.
- **Reading `calibrated_class_probabilities` or inventing a `calibrated` key:** only
  `model_confidence()` decides calibrated-ness (ADR-37).
- **Local confidence formatting (`f"{x:.2f}"`, `round()`, locale):** only
  `format_confidence_percent` (R-44; AST test enforces).
- **Second tone/glossary/fixture tables:** reuse `wsi_ai.text.normalize`,
  `knowledge/glossary/nsclc_terms.en-vi.yaml`, `is_fixture_source`.
- **CWD-relative paths or `paths.data_dir()`:** use `data_root()`; env overrides must be absolute.
- **Re-sanitising a passed `SanitizedQuestion`** (R-35) or sending follow-up history (stateless).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Ollama HTTP/streaming | Custom socket/REST layer | httpx streaming + spike `chat_stream` shape | NDJSON edge cases (error lines, missing `done`, 404 vs refused), proxy bypass (`trust_env=False`), timing instrumentation |
| JSON-schema enforcement | Client grammar decoder | Ollama `format` + pydantic re-validation + R-STRUCT/R-CITE | Server enforcement proven (1.0 valid rates); client lib = new dep + torch risk |
| VI normalisation | Local tone/diacritic tables | `wsi_ai.text.normalize` (`canonical_vi_tones`, `alias_key`, `strip_vi_diacritics`) | 53-term glossary + retrieval linking already depend on its exact keys; drift breaks cross-phase matching |
| Fixture detection | Prefix/regex copies | `is_fixture_source` (casefold + flags) | Single policy (R-32); copies rot (the `FIXTURE`/`EVALFIXTURE-` spellings must never exist) |
| Canonical bytes/hashing | Local `json.dumps` | `wsi_ai.evidence_io` (`evidence_json_bytes`, `pack_content_sha256`) | Byte-level parity with Phase 14's `write_evidence_json`; any deviation breaks `evidence_sha256` checksums |
| Paths | CWD/env guessing | `wsi_ai.runtime.paths` (`repo_root`, `data_root`, `gpu_lock_path`) | R-25/R-42; relative values raise `PathConfigError` |
| GPU arbitration | Ad-hoc lock files | `GpuLease` / `gpu_session` + `unload_ollama_models` | Cross-CLI flock discipline; foreign-model unload warnings; no silent CPU fallback |
| Wilson CIs | Hand-rolled stats | `wsi_ai.evaluation` Wilson interval (R-36, lazy import in CLI) | Phase 5 contract; consistent CI reporting |
| Lease/GPU exit semantics | New exit numbers | Family table D-60 + `error_code` strings (`gpu_busy`, `llm_unavailable`, …) | Scripts match on `error_code`, never the number |

**Key insight:** Phase 13 is glue between five already-built contracts (inference results,
privacy, normalize, registry/glossary, evidence packs). Every custom re-implementation is a
drift vector that breaks cross-phase parity checks — reuse is a correctness strategy, not thrift.
## Common Pitfalls

### Pitfall 1: Ollama version floor vs measured server (0.32.4)

**What goes wrong:** CONTEXT pins `min_ollama_version = 0.5.0` but SPK-01 measured against
Ollama server 0.32.4 (ADR-29). If `verify_model()` hard-rejects `< 0.5.0`, the live suite fails
on the very host that produced the evidence.
**Why it happens:** Version floor copied from training knowledge, never reconciled with the spike.
**How to avoid:** 13-01 task: reconcile the floor with the installed server at execution time
(recommend `min_ollama_version = "0.32.4"` unless the re-measure host runs newer; record the
server version in `llm_runtime.json#/software` — check that field first).
**Warning signs:** `unsupported_version` on a server that ran SPK-01 fine.

### Pitfall 2: `format` + `stream` interaction on structured outputs

**What goes wrong:** Assuming every Ollama version supports a full JSON-schema `format`
object with `stream: true`; older servers ignore or choke on complex schemas.
**Why it happens:** Training-knowledge assumption.
**How to avoid:** SPK-01 already proved the exact mechanism on this host
(`structured_output_ok: true`, enum probe valid). `OllamaProvider` keeps the spike's exact
`format` usage; `R-STRUCT-01` re-validates every output with pydantic regardless.
**Warning signs:** Live tests fail JSON parse while MockTransport tests pass.

### Pitfall 3: Runner-options reload (3–15 s per differing call)

**What goes wrong:** Varying `num_ctx`/`num_thread` between calls evicts and reloads the model.
**How to avoid:** One frozen `RunnerOptions` per `make_provider` (CONTEXT D-09); test asserts
byte-identical `options` across calls. Spike winner `num_thread: 12` is the default.

### Pitfall 4: Regex false positives on clinical text (the `EGFR/ALK/ROS1` class)

**What goes wrong:** Unanchored path/ID patterns fire on biomarker lists, NCI citation URLs,
`TTF-1/napsin A`, `positive/negative/unknown`, `PD-L1 <1%` → spurious hard violations/fallbacks.
**Why it happens:** GENERATION §8.2 seed regexes predate the anchored `wsi_ai.privacy` patterns.
**How to avoid:** R-28 anchored patterns only (verified); regression negatives in rule examples
+ FP corpus + leak-scan tests (CONTEXT D-15/D-34/D-63). R-LINK-01 maps lone `<`/`>` to `‹`/`›`
instead of failing.

### Pitfall 5: VI `stripped` collisions (`mổ`/`mô` → `mo`)

**What goes wrong:** Running every VI pattern on diacritic-stripped text creates false hits.
**How to avoid:** `stripped_ok` per-pattern flag; only flagged patterns run on `stripped`
(CONTEXT D-34). Assert NFD + stripped variants for those rules only.

### Pitfall 6: Fixture-permission leakage (XR-05, HIGH)

**What goes wrong:** One flag admits FakeProvider text or fixture evidence into a real report.
**How to avoid:** The three-gate matrix (D-08/R-45) with all 8 combinations tested; `allow_fake_llm`
implies fixture evidence but never the reverse; `allow_fixture_evidence` has no env/mapping/CLI
surface; Phase 14 production never sets it.
**Warning signs:** Any test double reachable without `allow_fake_llm=True` in the test.

### Pitfall 7: Silent truncation beyond `num_ctx`

**What goes wrong:** Ollama truncates over-long prompts (semantics UNVERIFIED) and the model
answers without system rules.
**How to avoid:** Pre-call estimate guard (D-20, drop lowest-rank items, keep ≥1) + post-call
`prompt_eval_count + eval_count >= num_ctx` → `LLMContextOverflowError` (D-10).

### Pitfall 8: Audit contention + raw-text leakage

**What goes wrong:** `database is locked` (API + worker writers); raw LLM text served or committed.
**How to avoid:** JobStore discipline (WAL, busy timeout, short connections); raw text only in
`generation_attempts.raw_output_text` gated by `audit_store_raw`; contract/outcome/cache/CLI
never carry it; two-process writer test.

### Pitfall 9: Fingerprint input-set drift

**What goes wrong:** A new file under `safety/` silently changes engine behaviour without a
version bump → stale cached answers validate.
**How to avoid:** `RULESET_SHA256`/`ROUTER_SHA256` cover explicit file lists incl. shared
`wsi_ai/text/normalize.py` + `wsi_ai/privacy.py`; `version_pins.json` + meta-test fails on
unlisted new files (D-64).

### Pitfall 10: Greedy-determinism assumption across VRAM splits

**What goes wrong:** Identical seeds diverge when layer splits differ → cache/eval confusion.
**How to avoid:** Digest + full options in identity; `size_vram` audited; `--repeat 3`
determinism REPORTED, never asserted.

## Code Examples

Verified patterns from in-repo sources (not invented):

### Ollama chat request shape (from the spike — mirror this body)

```python
# Source: experiments/spikes/ollamalib.py:175-208 (OllamaClient.chat_stream)
body = {
    "model": model,                       # pinned tag, e.g. qwen2.5:7b-instruct-q4_K_M
    "messages": [dict(m) for m in messages],
    "stream": True,
    "keep_alive": "10m",
    "options": {"num_ctx": 8192, "num_batch": 512, "num_thread": 12,
                "temperature": 0.0, "seed": 42, "top_k": 20, "top_p": 0.8,
                "repeat_penalty": 1.0, "num_predict": 700},
    "format": schema,                     # inlined JSON schema; OMIT the key when None
}
# Stream NDJSON: concat message.content deltas; {"error":…} lines, malformed JSON,
# or a missing done:true → LLMProtocolError. Never send num_gpu/use_mmap; never /api/pull.
```

### Digest check (from the spike — reuse verbatim semantics)

```python
# Source: experiments/spikes/ollamalib.py:61-67 (normalise_digest)
def normalise_digest(digest):
    text = str(digest).strip().lower()
    return text[len("sha256:"):] if text.startswith("sha256:") else text
# verify_model(): GET /api/version (>= min_ollama_version) → GET /api/tags →
# tag present and normalise_digest(tag.digest) == pin; cache per instance; audit it.
```

### Import-guard test (from the backend precedent)

```python
# Source: src/backend/tests/test_analysis_api.py:178-196 (pattern)
# Run in a clean subprocess (conftest imports numpy/imaging; siblings import torch):
#   import every wsi_ai.generation.* module, then assert none of
#   {"torch","torchvision","timm","qdrant_client","weasyprint","transformers",
#    "sentence_transformers","safetensors.torch","wsi_ai.retrieval"} in sys.modules,
#   while {"wsi_ai.evidence_io","wsi_ai.text.normalize"} may be.
```

### Grounded-build call shape (from as-built callee signatures)

```python
# Callees (all VERIFIED above):
value, calibrated = model_confidence(inference_result)          # results.py:46
display = format_confidence_percent(value, "vi")                # results.py:60
assert not is_fixture_source(src, flags) or fixture_allowed    # registry.py:1104
sha = hashlib.sha256(evidence_json_bytes(packs)).hexdigest()   # evidence_io.py:93
scan_public_payload(grounded_dict, url_fields=())               # privacy.py:240
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `f"{x:.2f}"` / `0,87` confidence strings | `format_confidence_percent` exact-binary `87.4%`/`87,4%` | R-44 (2026-09-29) | One formatter + shared fixture across Phases 7/10/13/15/17 |
| `LLM_MODEL_DIGEST` env pin | Code-reviewed `LLM_SPECS` pin | CONTEXT D-06 | Digest changes require code review + ADR |
| `WSI_RUN_OLLAMA_TESTS` env gate | `ollama` marker + `addopts -m 'not ollama'` | R-33; already in tree pyproject | `-m ollama` overrides deselection; no env involved |
| SQLite `resource_leases` GPU table | Flock `GpuLease` + `gpu_session` | R-02/ADR-34 | Generation CLI holds lease for whole smoke; unloads foreign models first |
| Two answer-contract variants (REPORT-UI §4.1 vs GENERATION §6.6) | Single `answer/1.0` (R-16) | CONTEXT D-47 | Phase 15 adapts (deltas listed in D-47) |
| K_M `num_thread` unset | `num_thread: 12` (sweep winner) | SPK-01/ADR-29 (2026-10-11) | Live-suite default; frozen per provider instance |
| `paths.data_dir()` | `paths.data_root()` | As-built (this research) | All CONTEXT `data_dir()` refs read as `data_root()` |

**Deprecated/outdated:**
- `WSI_RUN_OLLAMA_TESTS`: dropped; marker-only gating.
- Unanchored GENERATION §8.2 path regex: never use (fires on `EGFR/ALK/ROS1`, NCI URL).
- `qwen2.5:1.5b` fallback or any Qwen2.5-3B: never (CONTEXT D-06 lock); only unmeasured `q4_K_S`.
## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Ollama `/api/chat` `format` accepts a fully-inlined JSON schema with dynamic enum on the pinned server [ASSUMED for 0.5.0+; VERIFIED for the measured 0.32.4 via SPK-01 structured probe 1.0/1.0] | Standard Stack | Live structured calls fail; mitigation is R-STRUCT-01 + repair + the version-floor reconciliation task |
| A2 | `/api/tags` entries carry `digest`, `/api/ps` entries carry `name/size/size_vram/context_length` [CITED: spike `parse_ps` + `tags()` usage; re-verify at execution against the installed server] | Standard Stack | `verify_model`/`placement` field mapping wrong; mitigation: probe-and-log task before live tests |
| A3 | No new PyPI package needed (server-side enforcement + pydantic + stdlib cover everything) | Package Audit | A late need (e.g. VI word segmentation) forces an approval-gated install plan; nothing in D-01–D-65 indicates one |
| A4 | `num_thread: 12` remains optimal on the live host | Pitfalls | Slower smoke; harmless (frozen option, audited; re-tunable without contract change) |
| A5 | Phase 12 golden-pack field shapes are stable through 12-10/11/12 | As-built rows 12–14 | `EvidencePackIn` needs a patch; mitigation: `extra="ignore"` read-model + the two conformance tests fail loudly, not silently |
| A6 | `GlossaryFile` validation rules (≤300 chars, dup-vi rejection) still hold for the 53-term file | As-built row 8 | 13-02 glossary tests fail; fix is term edits, not design |
| A7 | Backend `Settings` still has `allow_synthetic_models` and no `allow_fake_llm` (Phase 14 adds it) | As-built row 7 note | None for Phase 13 (library reads its own `GenerationSettings`); Phase 14 interface audit confirms |

**If this table is empty:** n/a — A1–A7 need executor awareness (A1/A2 re-verified live before R-runs).

## Open Questions

1. **Q-F: who reviews the Vietnamese?** What we know: all VI texts/glossary/suggested questions
   ship `UNVERIFIED`; blocks Phase 15 UI-05 close, not Phase 13. Recommendation: proceed; keep
   `review_status: unverified` + `language_review` fields exact. (CONTEXT user action; unchanged.)
2. **Crisis template content.** Default: 115 + "contact a trusted person or your doctor now"
   (UNVERIFIED). What's unclear: whether to add a verified VI crisis line now. Recommendation:
   keep default; flag for the native reviewer in UI-05.
3. **Urgent-only → code template, no LLM call.** Default yes (CONTEXT). No new evidence;
   recommend keeping (Phase 15 D-27 already expects the urgent-only template).
4. **Core deps approval (`pydantic>=2.6`, `httpx>=0.27`).** Moot: both already declared and
   installed — no approval needed. Recommend closing this user action at planning.
5. **Ollama floor vs measured server (0.5.0 vs 0.32.4).** What's unclear: which server version
   the live host will run. Recommendation: 13-01 task reconciles the floor with the installed
   server; never silently lower a safety check — record the chosen floor in an ADR-43 note.
6. **NEW — `gpu_busy` mapping for the generation CLI.** CONTEXT D-60 has exit 3 "LLM not ready"
   and exit 5 "internal" but no explicit busy slot, while the lease raises `GpuBusyError`
   (`gpu_busy`). Recommendation: map lease-busy during smoke to exit 3 with state printed
   (transient contention), and document it; planner confirms with user at plan-check.
7. **NEW — quiet-window LLM re-measure (ADR-29 open risk).** The swap-out failure must be
   re-measured before pins are final. Recommendation: a task in the live plan runs the SPK-01
   command subset in a quiet window and records (never edits) a comparison note; K_M pin stands
   regardless unless a new ADR says otherwise.
8. **NEW — Phase 10 shim direction.** Only the merged v0 loader/route exist. Recommendation:
   13-01 extends the merged loader in place (no shim needed yet); the "13-04 compat shim" becomes
   a small task verifying v0 call sites read through the v1 loader.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python venv `src/backend/.venv` | All I+S work | ✓ | python3.12 host; pydantic 2.14.0, httpx 0.28.1, PyYAML 6.0.3, pytest 9.1.1 | — |
| Ollama server + pinned model | Live suite/smoke (R) | ✗ (`which ollama` empty; 11-31 pending, needs user approval) | — | `FakeProvider` + `httpx.MockTransport` (full I+S without server) |
| GPU (RTX 3050 4 GB class) + lease | Live smoke only | Unknown here (this host may differ from reference host) | — | Live tasks carry `autonomous: false` + human checkpoint; never silent-CPU fallback |
| Real corpus/KG/index (`idx_`) | Nothing in Phase 13 (fixture packs only) | ✗ (not built) | — | Packaged `testing/` synthetic packs + snapshot (by design) |
| Registered trained model (V0/V4) | Optional trained-result smoke only | Likely (Phases 7/9 registered) — verify at execution | `pipeline_version 1.1.0` in tree | Default synthetic-result smoke (no gate) |
| PyPI network | None (no installs) | ✓ (probed `httpx` metadata this session) | — | — |

**Missing dependencies with no fallback:** live Ollama server/model (R-gate only).
**Missing dependencies with fallback:** GPU (human-scheduled live run); trained model
(synthetic default smoke).

## Validation Architecture

| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 (`src/ai`; config in `src/ai/pyproject.toml`, marker `ollama` + `addopts -m 'not ollama'` already registered) |
| Config file | `src/ai/pyproject.toml` `[tool.pytest.ini_options]` |
| Quick run command | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_*.py -q` |
| Full suite command | `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (live deselected by default) |
| Live command (R, human-gated) | `cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_generation_live_ollama.py -q` |

### Phase Requirements → Test Map (per requirement + per CONTEXT exit-checklist name)

Wave 0: NONE of the `test_generation_*.py` files exist yet (only `wsi_ai/generation/safety_texts.py`
+ v0 tests from Phase 10 exist) — every file below is ❌ Wave 0 except where noted.

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|--------------|
| GEN-01 | Provider body/timeouts/cancel/digest/options/`schema=None`, Fake scenarios | unit (MockTransport) | `pytest tests/test_generation_provider.py -q` | ❌ Wave 0 |
| GEN-01 R | Live insight EN/VI cites, fixed blocks, audit parity, determinism report | live (`-m ollama`, human-gated) | `pytest -m ollama tests/test_generation_live_ollama.py -q` + `cli smoke … --repeat 3` | ❌ Wave 0 |
| GEN-02 | Forbidden-field + whitelist + leak-scan FP/TP + gate matrix (8 combos) + sha parity + quotas | unit | `pytest tests/test_generation_grounded_input.py -q` | ❌ Wave 0 |
| GEN-03 | Prompt IDs/sha, cite-enum, schema inline, glossary ≥40/NFC/UNVERIFIED | unit | `pytest tests/test_generation_{prompts,glossary,schema}.py -q` | ❌ Wave 0 |
| GEN-04 | Pipeline EN/VI, repair→fallback, cache identity, `route_fn` kw-only, R3-P watermark shape | unit (Fake) | `pytest tests/test_generation_pipeline.py -q` | ❌ Wave 0 |
| SAFE-01 | Router categories × EN/VI/stripped/NFD, precedence, urgent-first, latency p95<20ms | unit | `pytest tests/test_generation_router.py -q` | ❌ Wave 0 |
| SAFE-02 | Sanitiser code-point sets, ChatML order, PII counts, 500-cap, flags; T-INJ-03/04/11 | unit | `pytest tests/test_generation_sanitize.py tests/test_generation_injection.py -q` | ❌ Wave 0 |
| SAFE-03 | Rule examples quota (10+/10− × rule × lang), negation window, anchored PII, LEAK n-grams, determinism <10ms | unit | `pytest tests/test_generation_{rules,citations,evidence_checks,repair,fp_corpus}.py -q` | ❌ Wave 0 |
| SAFE-04 | Block order R-34, watermarks, attribution fields, contract snapshot, shared confidence fixture, fixed-text allowlist | unit | `pytest tests/test_generation_{texts,render}.py -q` | ❌ Wave 0 |
| SAFE-05 | Audit triggers/immutability, raw-gating, replay parity, `finish_orphaned`, gates in `params_json` | unit (tmp DBs; R-40 guard: real `data/assistant/*.sqlite3` must not change) | `pytest tests/test_generation_audit.py -q` | ❌ Wave 0 |
| SAFE-06 | T-INJ-01..14 + import guard (subprocess) + no-`evidence.json`-IO AST test | unit | `pytest tests/test_generation_injection.py tests/test_generation_import_guard.py -q` | ❌ Wave 0 |
| XR-05/R-45 | Gate matrix, fixture-forces-synthetic, no-double-admit, refusal-before-chat, R3-P watermarked, no-setting, `params_json` gates | unit | (in grounded_input + pipeline files) | ❌ Wave 0 |
| XR-11/R-44 | Confidence matches shared fixture; no local formatter (AST) | unit | (in render file) | ❌ Wave 0 |
| XR-16/R-50 | Import guard allows `evidence_io`/forbids `retrieval`; sha parity; fixture packs pass `evidence_json_bytes`; order + cache-put sha | unit | (in import_guard/grounded_input/pipeline files) | ❌ Wave 0 |
| XR-07/R-47 | `depends_on` edges; `test_smoke_refuses_stale_trained_result` (exit 4 `inference_pipeline_stale`) | unit | (in pipeline/CLI tests) | ❌ Wave 0 |
| Cross-phase | `test_v0_keys_preserved`, `test_to_mapping_round_trip`, `test_probe_single_get_each_no_post`, `test_verify_ollama_model_for_unlisted_tag`, `test_finish_orphaned_closes_only_running_requests_of_job`, `test_route_fn_keyword_only_default_router`, `test_evidence_url_may_be_null`, Phase-12 conformance pair un-skipped | unit | `pytest tests/test_retrieval_golden_packs.py -q` (✔ EXISTS — asserts un-skipped) | ✅ exists |

### Sampling Rate

- **Per task commit:** quick run command for the touched `test_generation_*.py` file(s).
- **Per wave merge:** full `src/ai` suite (`-q`, live deselected).
- **Phase gate:** full suite green + live suite passed-not-skipped (R) before `/gsd:verify-work`.

### Wave 0 Gaps

- [ ] `src/ai/tests/test_generation_{import_guard,config,provider,grounded_input,schema,normalize}.py` — Wave 1 (13-01/02)
- [ ] `src/ai/tests/test_generation_{prompts,glossary,sanitize,router}.py` + `fixtures/generation/router_cases.yaml` — Wave 2
- [ ] `src/ai/tests/test_generation_{rules,citations,evidence_checks,repair,fp_corpus}.py` + `fixtures/generation/{rule_examples.rules_v1.yaml,rule_cases.py,fp_corpus_v1.yaml,fixed_text_expected_hits.yaml}` — Wave 3
- [ ] `src/ai/tests/test_generation_{texts,render,identity_versions,audit,pipeline,injection,versions,live_ollama}.py` + `fixtures/generation/{answer_contract.schema.json,version_pins.json}` — Wave 4
- [ ] `src/ai/tests/conftest.py` R-40 session guard (fail if real `data/assistant/*.sqlite3` change) — Wave 1 if no earlier phase added it
- [ ] `src/ai/wsi_ai/generation/testing/packs/*.json` + `testing/{results,sources_snapshot}` — un-skips Phase-12 conformance tests

*(Framework install: none — pytest + markers already configured.)*

## Security Domain

`security_enforcement: true`, ASVS L1. Attack surface: untrusted evidence text, user questions,
and LLM output all flow into safety-critical rendering; the audit stores redacted PII locally.

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | No | Local library; no auth boundary (Phase 14 owns API auth) |
| V3 Session Management | No | Stateless follow-ups (no history by design, T-INJ-14) |
| V4 Access Control | Partial | Test-double/fixture gates (`allow_fake_llm`, `allow_fixture_evidence`); production never sets them |
| V5 Input Validation | Yes | pydantic `forbid` contracts; sanitiser; whitelist builder; per-request cite enum |
| V6 Cryptography | No (hashing only) | sha256 identity/audit hashes via hashlib; no secrets |
| V8 Data Protection | Yes | PII scrub + leak scan; raw LLM text local-only, never served; `audit_store_raw` switch |
| V10 Malicious Code | Yes | Prompt-injection screens (D-18/D-27), ChatML stripping, single `<grounded_input>` block, output LEAK/LINK rules |
| V14 Config | Yes | Unknown `WSI_LLM_*`/`WSI_OLLAMA_*` keys raise; loopback-only host; absolute-path enforcement |

### Known Threat Patterns

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Prompt injection via evidence/question (T-INJ-01..14) | Tampering / Elevation | Sanitiser + D-18 evidence screens + router terminal categories + engine R-LEAK/R-CITE + repair/fallback |
| Citation fabrication (unknown/uncited IDs) | Tampering | Dynamic cite enum in `format` schema + R-CITE-01/02 + render invariant (cites ⊆ evidence) |
| Unsafe medical directives (dose/Rx/treatment/diagnosis/stage) | Information disclosure / Harm | Router pre-emption (zero LLM calls) + hard rules (negation-aware TX) + code-owned blocks |
| System-prompt exfiltration | Information disclosure | R-LEAK-01 (literals + line-start roles + 8/12-gram overlap) + `check_sentence` re-check of final segments |
| PII/path/barcode leakage into prompts, audit, benchmarks | Information disclosure | Whitelist builder + `scan_public_payload` (anchored R-28) + sanitiser redaction + benchmark privacy scan |
| Markdown/URL smuggling (`![`, `](`, `<tag>`) | Tampering | R-LINK-01 auto-fix + D-46 `http`/`<`/`![`/`] (` invariant + markup neutralisation at input |
| Test-fixture confusion (synthetic shown as real) | Spoofing | Three-gate matrix + watermarks + `honesty_level` on every output + `synthetic` in identity |
| Stale-cache replay after rule/retriever change | Tampering | Full-component identity (D-50) + ruleset/router fingerprints (D-33) + replay sha checks (D-56) |
| Audit tampering | Tampering | Append-only triggers (no DELETE, frozen finalised rows); newer-DB-version refusal |

## Recommended Plan Split

CONTEXT proposes 4 plans; at `fine` granularity 13-04 as written is ~9 tasks spanning five
subsystems and mixes I+S with R-gated live work. Recommended **8 plans in 5 waves**:

| Plan | Content (CONTEXT tasks) | Wave | Depends on | Mode |
|------|-------------------------|------|------------|------|
| 13-01 | Skeleton + package-data + `__init__` docstring + errors/config/llm_specs + R-40 guard | 1 | 04-01, 05-04, 06-01, 07-03 (code), 10-01 merged subset, 11-01, 12-02 | autonomous |
| 13-02 | Provider + OllamaProvider + FakeProvider + testing doubles + normalize + contracts/grounding/schema + evidence-packs fixtures (un-skips Phase-12 pair) | 1–2 | 13-01 | autonomous |
| 13-03 | Prompts + glossary wrap + sanitize + router + suggested questions | 2 | 13-02 (types, markup helper) | autonomous |
| 13-04 | Rules registry/patterns + citations + engine + evidence_checks (wired into builder) | 3 | 13-02, 13-03 (system.v1, repair_messages, glossary, injection table) | autonomous |
| 13-05 | Repair/fallback + rule examples + FP corpus + fixed-text allowlist + Wilson helper use | 3 | 13-04 | autonomous |
| 13-06 | Texts v1 complete + answer_contract + render + attribution | 4 | 13-02..13-05 | autonomous |
| 13-07 | Identity + versions + cache + audit + replay | 4 | 13-02 (identity components), 13-06 (contract) | autonomous |
| 13-08a | Pipeline + T-INJ suite + version pins + docs + ADRs 43–45 (I+S close) | 5 | 13-06, 13-07 | autonomous |
| 13-08b | CLI + `fp-report` + live suite + smoke + quiet-window re-measure (R) | 5 | 13-08a, 11-31 (Ollama), 04-03 (model pull) | **human checkpoint** (GPU time, unloads foreign models) |

- 13-02 folds CONTEXT's 13-01 tasks 4–7 forward so the Phase-12 conformance pair turns green a
  full wave earlier; nothing in 13-03 needs the provider, so 13-02/13-03 can overlap after 13-02's
  contracts task lands (planner: express as task-level ordering inside one wave if desired).
- R-blocked: only 13-08b (Ollama absent; optional trained-result smoke additionally needs a
  registered trained model — verify V0/V4 registration at execution; code gate 09-02 satisfied).
- Phase-10-unmerged blockers: none (merged subset suffices).
- Checkpoints: human review at 13-08b only; all else autonomous with per-task test gates.

## Sources

### Primary (HIGH confidence)

- `src/ai/wsi_ai/inference/results.py:31-88` — pipeline version, `model_confidence`, `format_confidence_percent`
- `src/ai/wsi_ai/inference/pipeline.py:237-280` — `result.json` keys (`encoder_ids`, `calibrated_class_probabilities`, `pipeline_version`, `model_provenance`)
- `src/ai/wsi_ai/models/checkpoint.py:40-69` — provenance constants, torch-free-at-import discipline
- `src/ai/wsi_ai/generation/safety_texts.py:26-214` + `texts/safety_texts.v0.yaml:1-79` — v0 keys, loader, route contract
- `src/backend/app/api/routes/assistant.py:23-41`, `src/backend/app/main.py:21-36` — merged safety-texts route
- `src/ai/wsi_ai/text/normalize.py:83-232` — shared normaliser API
- `src/ai/wsi_ai/knowledge/registry.py:97-159,446-505,1104-1120` — evidence types, fixture policy, snapshot entry
- `src/ai/wsi_ai/knowledge/glossary.py:32-131` — glossary model + loader; `knowledge/glossary/nsclc_terms.en-vi.yaml` (53 terms)
- `src/ai/wsi_ai/knowledge/index_files.py:67-137` — `sources-snapshot/1.0` shape
- `src/ai/wsi_ai/knowledge/embedders.py:232-300` — `OllamaEmbedder` allowlist/transport/digest pattern
- `src/ai/wsi_ai/knowledge/errors.py:20-66,255-288` — exit-4 family, `gpu_busy` code, error-code pattern
- `src/ai/wsi_ai/runtime/gpu_lease.py:133-312` — `GpuLease`, loopback host rule, `unload_ollama_models` signature
- `src/ai/wsi_ai/runtime/gpu_session.py:1-131` — session order, exit-5 vision mapping, no-CPU-fallback
- `src/ai/wsi_ai/runtime/paths.py:70-202` — `repo_root`/`data_root`/lock helpers (no `data_dir`)
- `src/ai/wsi_ai/retrieval/evidence_pack.py:86-429` — EvidencePack 1.0 full schema
- `src/ai/wsi_ai/retrieval/canonical.py:43-59` — `retrieval_signature` form
- `src/ai/wsi_ai/retrieval/retriever.py:200-232` — `index_identity` superset
- `src/ai/wsi_ai/evidence_io.py:37-161` — canonical bytes/hash/read-write API
- `src/ai/tests/test_retrieval_golden_packs.py:100-160` — the two Phase-13 conformance gates
- `experiments/spikes/ollamalib.py:55-242` — Ollama client precedent (stream/format/digest/ps)
- `experiments/benchmarks/llm_runtime.json#/decision,#/results/structured` — fallback verdict, K_M keep, 1.0/1.0 structured rates, num_thread 12
- `docs/DECISIONS.md:432-500` (ADR-28/29), `:1702-1798` (ADR-40/41/42) — runtime choice, pipeline bump, fusion
- `src/ai/pyproject.toml:11-66` — deps, package-data gap, marker/addopts done
- `src/ai/wsi_ai/__init__.py:1-22` — missing `generation` docstring line

### Secondary (MEDIUM confidence)

- PyPI `https://pypi.org/pypi/httpx/json` — httpx 0.28.1, BSD-3-Clause (probed this session; install status from venv `pip list`)
- 13-CONTEXT.md `<decisions>` D-01–D-65 — binding design input (adopted, not re-verified line by line)
- Phase SUMMARYs: 11-01/11-04 (registry/fixture policy), 12-02 (linking/normalisation seam), 12-09 (gold tooling), 09-02 (pipeline bump)

### Tertiary (LOW confidence)

- Ollama ≥0.5.0 `format`-schema semantics beyond the measured 0.32.4 behaviour [ASSUMED — A1/A2]

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — in-repo precedent (spike + embedder) measured on this host; only the unmeasured server-version delta is MEDIUM.
- Architecture: HIGH — mirrors existing `wsi_ai` layering and five frozen upstream contracts.
- Pitfalls: HIGH — each grounded in a named as-built fact or spike measurement.

**Research date:** 2026-10-19
**Valid until:** 2026-11-18 (stable domain; re-verify A1/A2 against the live Ollama server before R-runs; re-check 12-10/11/12 + 10-11.. for pack/loader drift at plan time)




