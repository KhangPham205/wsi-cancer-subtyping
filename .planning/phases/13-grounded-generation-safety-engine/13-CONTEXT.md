# Phase 13: Grounded generation & safety engine - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** GEN-01, GEN-02, GEN-03, GEN-04, SAFE-01, SAFE-02, SAFE-03, SAFE-04, SAFE-05, SAFE-06 · **Honesty target:** IMPLEMENTED + SYNTHETIC-TESTED for the whole library (FakeProvider, static fixture EvidencePacks, synthetic results). REAL-VERIFIED applies only to the live `pytest -m ollama` runs of GEN-01 (R-33), and only to runtime mechanics (constrained cites, filters, audit, latency, determinism). Nothing here claims clinical quality. Every Vietnamese string stays UNVERIFIED (Q-F). · **Depends on** (R-37; plan-level `depends_on` is in the plan breakdown): Phase 4 (04-01 `data/*` ignore; 04-03 SPK-01, the model pull and the go/fallback ADR, for the live runs only), Phase 5 (05-04: `wsi_ai/runtime/paths.py` R-25/R-42, `gpu_lease` R-26 and the Wilson/stats library R-36), Phase 6 (06-01: `wsi_ai/privacy.py` R-28), Phase 7 (07-03: `inference.results.model_confidence` R-30 and `inference.results.format_confidence_percent` plus the shared case file `src/ai/tests/fixtures/confidence_format_cases.json`, R-44), Phase 10 (10-01: the safety-texts v0 keys and loader), Phase 11 (11-01: `wsi_ai/text/normalize.py` R-31, `wsi_ai.knowledge.registry.is_fixture_source` R-32, `wsi_ai.knowledge.glossary` and the glossary file; 11-04: the index `sources.json` snapshot shape) and Phase 12 (12-02: the EvidencePack 1.0 field list and `index_identity()` keys as a contract, plus the stdlib module `wsi_ai.evidence_io`, which is the only Phase 12 code Phase 13 imports, R-50; `wsi_ai.retrieval` is never imported). **Partial gate (R-47):** any live smoke or live test that feeds a `trained_on_labeled_data` result waits for 09-02 (`INFERENCE_PIPELINE_VERSION = "1.1.0"`); the synthetic-result runs do not. Phase 13 runs on its own fixture packs, so it never waits for a real index. · **Contract reconciliation:** SUMMARY R-41..R-51 win over this file; applied here are R-42 (paths), R-44 (confidence format), R-45 (fixture-evidence gate, owned here), R-47 (09-02 gate) and R-50 (evidence I/O).

<domain>
## Phase Boundary

**This phase delivers** the torch-free library `src/ai/wsi_ai/generation/`. It implements paper steps 6–7 and the paper's safety governance (PAPER.md §5):
1. **Providers.** An `LLMProvider` protocol, a digest-pinned `OllamaProvider` over raw httpx, and a scripted `FakeProvider` with named scenarios.
2. **Grounded input.** The `GroundedInput v1` contract (`grounded_input/1`), built by whitelist from `result.json` plus the EvidencePack(s), followed by a prompt-time evidence screen.
3. **Prompts.** Versioned prompts `prompts-1.0.0`, a per-request inlined JSON schema with a dynamic cite enum, and glossary `gloss_v1`.
4. **Pre-LLM handling.** The EN/VI question sanitiser and the deterministic router `router-1.0.0`, with a torch-free terminal path that the API process can call.
5. **Post-LLM rules.** Normalisation and the EN+VI rule engine `rules_v1`, including citation and number grounding, then the repair loop and the safe fallback.
6. **Texts and rendering.** Versioned per-language texts (`safety_texts.v1.{en,vi}.yaml`), code-owned fixed blocks, and the single structured answer contract `answer/1.0` (the R-16 merge), with attribution taken from registry metadata.
7. **Identity.** Deterministic `ins_` / `ans_` identities, `versions.GENERATION_VERSIONS`, and an `AnswerCache` seam.
8. **Audit.** The append-only audit DB `data/assistant/audit.sqlite3` (R-18), with offline replay parity.
9. **Entry points and tooling.** `pipeline.run_generation` / `generate_report` / `answer_followup` / `answer_router_terminal`, a CLI with a live smoke run, the T-INJ-01..14 suite, the per-rule EN/VI suites and the false-positive corpus measurement.

**Not in this phase:**
- **Phase 14:**
  - the job kinds `insight_report` / `insight_followup` and their runners (`workers/assistant_jobs.py`);
  - `classify_error` wiring, lanes, priority, lease holding in jobs, and Ollama unload before CUDA work;
  - `LLMStatusService` and `/api/assistant/status` (adds `busy_gpu` and the index states);
  - every FastAPI route, including `GET /api/assistant/safety-texts` and suggested questions;
  - backend `Settings`, `assistant.sqlite3`;
  - persistent answer artifacts `data/processed/<slide_id>/insights/<id>/{answer.json,evidence.json}`;
  - the extended backend import guard;
  - the persistent `AnswerCache` implementation.
- **Phase 15:** AnswerRenderer, chips, evidence drawer, badges (`badges.*` texts), QAChat, the PDF and `rep_`, global citation renumbering, `report_ui.v1` texts, and the native VI sign-off (UI-05).
- **Phase 17:** the ≥ 150-item red-team set, NLI/Selene judging, the pre/post-filter rates on real generations, the EN-pivot and datamarking ablations, promotion of R-CITE-04 and tuning of the R-LANG thresholds (`rules_v2`). There is no `EvalOverrides` object: the only evaluation hook is the `route_fn` keyword, which ships here (D-57).
- **Phases 11/12:** index-time quarantine of instruction-like chunks, the dosage audits, retrieval itself and the EvidencePack producer.

**Interfaces produced for neighbours** (exact names in D-xx):

| Consumer | Uses |
|---|---|
| Phase 14 worker | `pipeline.generate_report` / `answer_followup` / `run_generation`, `GenerationRequest` (including `sanitized` R-35, `allow_fake_llm`, `model_weights_sha256`; `allow_fixture_evidence` exists but production never sets it, R-45), `GenerationOutcome` (`evidence_packs` in request order, `evidence_sha256` for R-50 checksum parity), the `AnswerCache.put(…, *, evidence_sha256)` keyword, `make_provider`, `GenerationSettings.from_mapping` / `to_mapping`, `errors.error_code_for`, the `on_stage` contract, the `AnswerCache` protocol, the `Retriever` protocol, `testing.FixtureRetriever`, `AuditStore.finish_orphaned` |
| Phase 14 API | `sanitize_question`, `route_question`, `SanitizedQuestion` (persist with `model_dump(mode="json")`, rebuild with `model_validate`; R-35), `render.render_router_answer`, `pipeline.answer_router_terminal(sanitized=…)`, `identity.components_for` / `compute_insight_id` / `compute_answer_id`, `versions.GENERATION_VERSIONS` / `version_fingerprints`, `safety_texts.load_texts` / `load_suggested_questions`, `AuditStore.record_router_answer`, `OllamaProvider.status()` / `probe()`, `LLM_SPECS` |
| Phase 15 | the `answer/1.0` pydantic model plus its JSON-schema snapshot; the R-34 render order (D-44; Phase 15 `hoistEmergencyFirst` = "the first non-`synthetic` block is `emergency` when `safety.route.urgent_first`"); the texts loader; the FakeProvider scenarios (Phase 15 adds `e2e_mixed`, 15 D-05c); the D-47 deltas |
| Phase 17 | `SafetyEngine.check` / `check_sentence`, `replay.replay_request`, the audit tables, `OllamaProvider.chat(schema=None)`, `ollama_provider.verify_ollama_model` (judge digest check, D-11), the `route_fn` keyword (D-57), `GenerationRequest.allow_fixture_evidence` (R3-P worker only, R-45), the FP corpus, the ruleset/router fingerprints (D-33) |

**Consumed from earlier phases** (R-37 `depends_on`; never re-implemented here):

| Owner (plan) | Symbol | Used in |
|---|---|---|
| Phase 5 (05-04) | `wsi_ai.runtime.paths` (`repo_root`, `data_root` — what this file calls `data_dir()`, R-42 —, `gpu_lock_path`, `PathConfigError`; R-25, R-42); `gpu_lease.{GpuLease, unload_ollama_models}` (R-26); the Wilson interval in `wsi_ai.evaluation` (R-36) | D-05, D-12, D-61, D-63 |
| Phase 6 (06-01) | `wsi_ai.privacy.{PATH_LIKE, TCGA_BARCODE, GDC_UUID, INTERNAL_ID, scan_public_payload}` (R-28) | D-15, D-27, D-34 |
| Phase 7 (07-03) | `wsi_ai.inference.results.model_confidence(result) -> (value, calibrated)` (R-30); `wsi_ai.inference.results.format_confidence_percent(value, lang) -> str` and `src/ai/tests/fixtures/confidence_format_cases.json` (R-44) | D-15, D-43, D-58 |
| Phase 9 (09-02; partial gate) | `INFERENCE_PIPELINE_VERSION = "1.1.0"`; needed only before a live run feeds a trained-provenance result (R-47) | D-61 |
| Phase 11 (11-01; 11-04 for the snapshot) | `wsi_ai.text.normalize` (R-31); `wsi_ai.knowledge.registry.is_fixture_source(source_id, flags)` (R-32); `wsi_ai.knowledge.glossary.{GlossaryFile, load_glossary_file}` and the glossary file; the index `sources.json` (`sources-snapshot/1.0`) | D-08, D-24, D-27, D-32, D-45, D-47 |
| Phase 12 (12-02) | the EvidencePack 1.0 field list and the `index_identity()` keys (a contract; `wsi_ai.retrieval` is never imported); the stdlib module `wsi_ai.evidence_io` (`canonical_json_bytes`, `pack_content_sha256`, `evidence_json_bytes`; R-50) | D-15, D-16, D-50, D-52, D-58 |
| Phase 10 (10-01) | the 12 safety-texts v0 keys, `allowed_negations` / `allowed_data_terms`, and the v0 loader (10 D-45) | D-42 |

**Handoffs for Phase 14's Task 0 interface audit** (Phase 14 adapts, or adds an alias in the owner module per its D-02):
- Names: `route_question(q, language)` (14 D-01: `router.route(sq)`); `RouteDecision.urgent_first` / `matched_rules` (14: `urgent` / `matched`); `safety_texts.load_text_set` (14: `load_safety_texts("v1")`); `identity.components_for` (14 D-02: `build_identity_components`); `GenerationOutcome.evidence_packs` (14 D-01: `.evidence`).
- `pipeline` is API-importable (torch-free, proven by the import guard), so Phase 14 D-02's allowlist must include it.
- Phase 14 D-27's schema walk (`raw|prompt|messages|spec|path|host|pid`) must match whole field names or exempt the public `answer/1.0` provenance fields `kg_path`, `prompt_template`, `prompt_templates` and `prompt_set_version`.
- The file-backed cache (14 D-01 `cache.FileAnswerCache`) belongs to Phase 14 (D-52). Phase 13 ships the protocol and `MemoryAnswerCache`.
- `attribution.FixtureResolver` is a `RegistrySnapshotResolver` over the packaged `testing/sources_snapshot.synthetic.json` (D-45).
- Test gates (D-08, R-45): `WSI_ALLOW_SYNTHETIC_MODELS` (`allow_synthetic`) admits synthetic model provenance only; `WSI_ALLOW_FAKE_LLM` (`allow_fake_llm`) admits the test doubles and implies fixture evidence; `GenerationRequest.allow_fixture_evidence` is a pipeline parameter with **no** env or app setting that admits fixture evidence only. Phase 14 production never sets it; only the Phase 17 R3-P worker does.
- `AuditStore.finish_orphaned`, `GenerationSettings.to_mapping()` and `OllamaProvider.probe()` are owned here (D-05, D-11, D-55), so Phase 14's D-02 fallback additions are not needed.

</domain>

<decisions>
## Implementation Decisions

### A. Package layout, import rule, precedence, dependencies

- **D-01 Layout.** Everything lives under `src/ai/wsi_ai/generation/`:
  - `__init__.py` holds a docstring and `GENERATION_PIPELINE_VERSION = "gen-1.0.0"`, with no submodule imports and no side effects.
  - `errors.py`, `config.py`, `llm_specs.py`, `provider.py`, `ollama_provider.py`, `fake_provider.py`.
  - `contracts.py` (GroundedInput, the LLM output models and the shared request types `SanitizedQuestion`, `RouteDecision`, `Glossary` / `GlossaryTerm`, so 13-01 never imports a later plan), `grounding.py` (EvidencePack read-model and builder), `schema_builder.py`, `prompt_builder.py`, `prompts/{system,report,followup,followup_treatment,repair}.v1.txt`, `prompts/repair_messages.v1.yaml`.
    - The module is called `prompt_builder.py` because a `prompts.py` module cannot sit next to the `prompts/` data directory.
    - `report.v1` is the insight prompt. The GEN-03 name is kept.
  - `glossary.py`, `sanitize.py`, `router_patterns.py`, `router.py`.
  - `safety/{__init__,normalize,rules_common,rules_en,rules_vi,ruleset,citations,engine,evidence_checks,repair}.py`.
  - `safety_texts.py` plus `texts/{safety_texts.v1.en.yaml, safety_texts.v1.vi.yaml, suggested_questions.v1.yaml}`. The module is called `safety_texts.py` rather than `texts.py`, so it does not collide with the `texts/` directory. Phase 14's expected `texts.load_texts(lang)` is `safety_texts.load_texts(lang)`.
  - `answer_contract.py`, `attribution.py`, `render.py`, `identity.py`, `versions.py`, `cache.py`, `audit.py`, `replay.py`, `pipeline.py`, `cli.py`.
  - `testing/{__init__,fake_scenarios,fixture_retriever}.py`, `testing/packs/evidence_pack.{summary,next_steps,follow_up}.json`, `testing/results/result.synthetic.json`, `testing/sources_snapshot.synthetic.json`. These hold synthetic content only. A trained-provenance fixture exists **only** under `src/ai/tests/fixtures/generation/`, so the app can never load it.
- **D-02 Import rule (SAFE-06, R-01).**
  - Importing any `wsi_ai.generation.*` module must never put these in `sys.modules`: `torch`, `torchvision`, `timm`, `qdrant_client`, `weasyprint`, `transformers`, `sentence_transformers`, `safetensors.torch`, `wsi_ai.retrieval`.
  - Allowed imports: stdlib, pydantic, PyYAML, `wsi_ai.models.checkpoint` (torch-free at import), `wsi_ai.inference.results` (`model_confidence`, R-30, and `format_confidence_percent`, R-44), `wsi_ai.privacy` (R-28), `wsi_ai.text.normalize` (R-31, kept), `wsi_ai.knowledge.registry` (only for `is_fixture_source`, R-32), `wsi_ai.knowledge.glossary` (only `GlossaryFile` / `load_glossary_file`, D-24), `wsi_ai.evidence_io` (stdlib only; `canonical_json_bytes`, `pack_content_sha256` and `evidence_json_bytes`, R-50) and `wsi_ai.runtime.paths` (R-25, R-42). `wsi_ai.runtime.gpu_lease` and `wsi_ai.evaluation` are imported lazily, inside `OllamaProvider.unload()` and the CLI only. The import guard covers these cross-package imports too, and still asserts that `wsi_ai.retrieval` is absent. If a Phase 11 module turns out to pull `wsi_ai.retrieval` or `qdrant_client`, Phase 13 imports the leaf module and records a handoff.
  - **No evidence file I/O (R-50).** Phase 13 builds and hashes packs but never reads or writes `evidence.json`: no module under `wsi_ai.generation` calls `write_evidence_json` / `read_evidence_json` or opens an evidence file. Phase 14's `FileAnswerCache` persists the packs through Phase 12's `wsi_ai.evidence_io` (`test_generation_does_no_evidence_file_io`).
  - `httpx` is imported only in `ollama_provider.py`.
  - The API-importable subset is `sanitize`, `router`, `router_patterns`, `contracts`, `safety.*`, `render`, `answer_contract`, `attribution`, `safety_texts`, `identity`, `versions`, `audit`, `ollama_provider`, `llm_specs`, `config`, `errors`, `provider` and `pipeline`. It must also run inside the API process. Phase 14 D-02's allowlist must add `pipeline` (handoff).
- **D-03 Precedence.** SUMMARY R-xx and the neighbouring phase contracts override GENERATION-SAFETY.md:

  | Topic | Superseded | Now |
  |---|---|---|
  | Audit path | §11 `data/audit/generation_audit.sqlite3` | R-18 `data/assistant/audit.sqlite3` |
  | GPU lease | §3 SQLite `resource_leases` | R-02 flock (Phase 5/14) |
  | Statuses | `completed_with_redactions` / `router_template` | `outcome` + `outcome_detail` (D-48) |
  | `insight_id` | §4.3 formula | R-17 + D-50 |
  | Status endpoint | `/api/llm/status` | Phase 14 `/api/assistant/status` |
  | Digest | `LLM_MODEL_DIGEST` env | code pin `LLM_SPECS` (D-06) |
  | Urgent-symptom texts | CORPUS §5.1 `knowledge/safety/urgent_symptoms.en-vi.yaml` | R-21 `wsi_ai/generation/texts/` |
  | Contract | the two variants in REPORT-UI §4.1 and GENERATION §6.6 | one `answer/1.0` (D-47) |
  | Test gates | one flag for everything | three separate gates (R-45, D-08): `WSI_ALLOW_SYNTHETIC_MODELS` (synthetic model provenance only), `WSI_ALLOW_FAKE_LLM` (test doubles; implies fixture evidence; Phase 14 D-19, R-32) and `GenerationRequest.allow_fixture_evidence` (fixture evidence only; a pipeline parameter with no setting) |
  | Confidence display | `f"{x:.2f}"` with a decimal comma for `vi` (`0,87`) | R-44 `format_confidence_percent(value, lang)`: `87.4%` / `87,4%` (D-43) |
  | Pack serialisation and hashing | a local canonical JSON | R-50 `wsi_ai.evidence_io`; Phase 13 does no evidence file I/O (D-02, D-15) |
  | Paths | CWD-relative defaults | R-25 `wsi_ai.runtime.paths`, never the CWD (D-05) |
  | Live-test gate | `WSI_RUN_OLLAMA_TESTS` | R-33: marker `ollama` plus `addopts -m 'not ollama'` (D-04, D-62) |
  | Render order | watermark "first" and urgent "first" both claimed | R-34 (D-44, D-46) |
  | PII / path patterns | the unanchored GENERATION §8.2 path regex | R-28 anchored `wsi_ai.privacy` patterns (D-15, D-34) |
  | Normalisation tables | a Phase 13 tone table | R-31 `wsi_ai.text.normalize` (D-32) |
  | Fixture ids | `FIXTURE`, `EVALFIXTURE-`, local prefix checks | R-32 `synthetic_*` / `evalfixture_*` through `is_fixture_source` (D-08) |
  | Confidence | reading `calibrated_class_probabilities` directly | R-30 `model_confidence(result)` (D-15) |

- **D-04 Dependencies** (`src/ai/pyproject.toml`):
  - Core deps at `:11-19` gain `"pydantic>=2.6"` and `"httpx>=0.27"`. Skip either one if Phase 4/11 already added it. The venv already has pydantic 2.13.5 and httpx 0.28.1, and wsi-ai 0.2.0 is already an editable finder install in `src/backend/.venv` (verified), so nothing is downloaded or reinstalled.
  - Add `[tool.setuptools.package-data] "wsi_ai.generation" = ["prompts/*.txt", "prompts/*.yaml", "texts/*.yaml", "testing/*.json", "testing/packs/*.json", "testing/results/*.json"]`, next to `:33-35`.
  - In `[tool.pytest.ini_options]` (`:37-39`), register `markers = ["ollama: needs a live local Ollama with the pinned model; run with -m ollama"]` and set `addopts = "-ra -q -m 'not ollama'"` (R-33, owner for `src/ai`; the Phase 14 D-37 contract). If Phase 11/12 already registered the marker, keep a single entry and only fix its text and `addopts`. A command-line `-m ollama` overrides the default deselection.
  - Add nothing else. NeMo, Guardrails AI, Llama Guard, Presidio and the `ollama` PyPI client are rejected (GENERATION §10, §12).

### B. Configuration, LLM spec, errors, honesty

- **D-05 `config.GenerationSettings`** is a frozen dataclass. `from_env(environ=os.environ)` builds it for the CLI and tests. `from_mapping(llm: Mapping)` builds it for Phase 14 job specs (`spec["llm"]`, D-24 of Phase 14), with the keys `provider, fake_scenario, host, model, num_ctx, num_thread, keep_alive, timeouts{first_chunk_s,idle_s,total_s}, max_repairs{report,followup}, num_predict{report,followup}, audit_store_raw`. An unknown mapping key raises `GenerationConfigError`.

  | Field | Env | Default | Rule |
  |---|---|---|---|
  | provider | `WSI_LLM_PROVIDER` | `ollama` | `ollama` \| `fake` |
  | fake_scenario | `WSI_LLM_FAKE_SCENARIO` | `normal` | key of `FAKE_SCENARIOS` |
  | host | `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` | `http`, host ∈ {127.0.0.1, localhost, ::1}, else error (questions may carry PII) |
  | probe_timeout_s | `WSI_OLLAMA_PROBE_TIMEOUT_S` | `1.0` | shared with Phase 14 status |
  | model | `WSI_LLM_MODEL` | `qwen2.5:7b-instruct-q4_K_M` | key of `LLM_SPECS` |
  | num_ctx | `WSI_LLM_NUM_CTX` | `8192` | 4096–32768 |
  | num_thread | `WSI_LLM_NUM_THREAD` | unset → omitted | 1–16; Phase 4 picks from {4, 8, 12} |
  | keep_alive | `WSI_LLM_KEEP_ALIVE` | `10m` | |
  | max_repairs | `WSI_LLM_MAX_REPAIRS_REPORT` / `_FOLLOWUP` | `2` / `1` | ≤ 2 / ≤ 1 |
  | num_predict | `WSI_LLM_NUM_PREDICT_REPORT` / `_FOLLOWUP` | `700` / `400` | new (Phase 14 adds to its table) |
  | timeouts | `WSI_LLM_FIRST_CHUNK_TIMEOUT_S` / `_IDLE_TIMEOUT_S` / `_TOTAL_TIMEOUT_S` | `180` / `60` / `300` | |
  | assistant_dir | `WSI_ASSISTANT_DIR` | `paths.data_dir() / "assistant"` (R-25) | `audit_db = assistant_dir / "audit.sqlite3"` (R-18, Phase 14 D-17) |
  | audit_store_raw | `WSI_AUDIT_STORE_RAW` | `true` | bool (`true/false/1/0/yes/no`) |
  | knowledge_dir | `WSI_KNOWLEDGE_DIR` | `paths.repo_root() / "knowledge"` (R-25) | glossary location |
  | allow_synthetic | `WSI_ALLOW_SYNTHETIC_MODELS` | `false` | the existing flag (`config.py:67-68`); admits synthetic model provenance only |
  | allow_fake_llm | `WSI_ALLOW_FAKE_LLM` | `false` | admits the test doubles FakeProvider and FixtureRetriever, and implies fixture evidence (R-32, R-45; Phase 14 D-19) |

  - `allow_fixture_evidence` is **not** a setting (R-45): it has no env key, no `from_mapping` key (an attempt raises `GenerationConfigError`) and no entry in `KNOWN_ENV_KEYS`. It exists only as `GenerationRequest.allow_fixture_evidence` (D-57).
  - `to_mapping() -> dict` is the exact inverse of `from_mapping` (the same keys), so Phase 14 can put `spec["llm"]` into a job spec (14 D-19): `from_mapping(s.to_mapping()) == s`.
  - Paths never depend on the CWD (R-25, R-42). Unset values come from `wsi_ai.runtime.paths`; an env value passes through `expanduser()` and must then be absolute, and a relative value raises `PathConfigError` (the Phase 5 helper's rule). The CLI prints the resolved absolute paths in its stdout summary (D-60).
  - An unknown `WSI_LLM_*` or `WSI_OLLAMA_*` key raises `GenerationConfigError`, because the backend's `extra="ignore"` (`config.py:26`) would silently drop typos. The known set is exported as `KNOWN_ENV_KEYS`, and Phase 14 keeps its Settings in sync with it.
- **D-06 `llm_specs.LLM_SPECS: dict[str, LLMSpec]`** is a code-reviewed pin, never an env value.
  - `LLMSpec(tag, digest, model_blob_sha256, size_bytes, licence, min_ollama_version, native_context)`.
  - v1 entry: `qwen2.5:7b-instruct-q4_K_M`, digest `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`, blob `2bada8a7450677000f678be90653b85d364de7db25eb5ea54136ada5f3933730`, 4,683,073,952 B, `Apache-2.0`, `0.5.0`, 32768 (GENERATION §2.1).
  - Digests are compared after stripping an optional `sha256:` prefix.
  - A fallback entry (`qwen2.5:1.5b-instruct…` or `…q4_K_S`, **never** Qwen2.5-3B) is added only if the Phase 4 ADR chose it, with the digest measured then (R-15).
- **D-07 Errors (`errors.py`).** Every class carries class attributes `error_code` and `public_message` (fixed EN text). Messages never include question, evidence or LLM text.
  - `error_code_for(exc) -> tuple[str, str] | None` returns `None` for foreign exceptions. Phase 14 `classify_error` calls it (or reads `error_code`) before any torch-backed lookup (`analysis_worker.py:138-146`).

  | Class (base) | `error_code` | `status_state` |
  |---|---|---|
  | `LLMUnavailableError` | `llm_unavailable` | `server_unreachable` |
  | ├ `LLMUnsupportedVersionError` | `llm_unavailable` | `unsupported_version` |
  | └ `LLMProtocolError` (error line, bad NDJSON, 5xx) | `llm_unavailable` | — |
  | `LLMModelMissingError` | `llm_model_missing` | `model_missing` |
  | └ `LLMDigestMismatchError` | `llm_model_missing` | `digest_mismatch` |
  | `LLMTimeoutError` (attr `phase` ∈ first_chunk\|idle\|total) | `llm_timeout` | — |
  | `GroundingError` | `grounding_failed` | — |
  | ├ `LLMContextOverflowError` | `grounding_failed` | — |
  | └ `UnsupportedTaskError` | `grounding_failed` | — |
  | `SyntheticModelRefusedError` | `synthetic_model_refused` | — |
  | └ `TestDoubleRefusedError` (FakeProvider or FixtureRetriever without `allow_fake_llm`; fixture evidence without `allow_fixture_evidence` or `allow_fake_llm`) | `synthetic_model_refused` | — |
  | `ModelUnavailableError` | `model_unavailable` (existing code, `analysis_worker.py:151`) | — |
  | `InvalidQuestionError` (empty after sanitising) | `invalid_question` (= Phase 14 D-28 422) | — |
  | `GenerationCancelledError` | `generation_cancelled` (**new**; Phase 14 registers) | — |
  | `GenerationConfigError` | `generation_config_invalid` (**new**; Phase 14 registers) | — |

  These codes match Phase 14 D-10: digest mismatch maps to `llm_model_missing`, and an unsupported version maps to `llm_unavailable`.
- **D-08 Preconditions and honesty (GEN-02, R-15, ADR-24).**
  - The inference must be complete: `inference_result["status"] == "completed"` and the ID matches `INFERENCE_ID_PATTERN` (`results.py:24`). Otherwise → `ModelUnavailableError`.
  - `model_provenance == PROVENANCE_TRAINED` (`checkpoint.py:45`, imported, never redefined) gives `honesty_level="TRAINED-ON-REAL"`.
  - `PROVENANCE_SYNTHETIC` (`:46`) raises `SyntheticModelRefusedError` unless `allow_synthetic`. When allowed, the answer gets `honesty_level="SYNTHETIC-TESTED"`, `synthetic=True` and the watermark block (D-44). Any other provenance → `ModelUnavailableError`.
  - **Test doubles (R-32, R-45).** A FakeProvider or the FixtureRetriever is refused with `TestDoubleRefusedError` unless `allow_fake_llm`. Neither `allow_fixture_evidence` nor `allow_synthetic` admits them, so fixture permission can never let FakeProvider text into a report.
  - **Fixture evidence (R-32, R-45; Phase 13 owns this gate).** Fixture evidence is any evidence item for which `wsi_ai.knowledge.registry.is_fixture_source(source_id, flags)` is true (`synthetic_*` including `synthetic_fixture_*`, `evalfixture_*`, or item `flags.synthetic`), and any pack whose top-level `synthetic` is true. It is refused with `TestDoubleRefusedError` unless `fixture_evidence_allowed = req.allow_fixture_evidence or req.allow_fake_llm` (`allow_fake_llm` implies it). The check runs in the builder (D-15), after retrieval and before any `chat()` call. When allowed, fixture evidence forces `synthetic=True`, `SYNTHETIC-TESTED` and the watermark, **even when the result has trained provenance**. The same helper sets `EvidenceItem.fixture` (D-47). There are no local prefix checks, and the spellings `FIXTURE` / `EVALFIXTURE-` do not exist (R-32).
  - **`allow_synthetic` is model provenance only.** It admits a `synthetic_test_fixture` result and nothing else: no test double and no fixture evidence.
  - **Gate matrix** (`test_generation_gate_matrix` covers every row and each of the 8 flag combinations):

    | Input | Admitted when | Outcome when admitted | Otherwise |
    |---|---|---|---|
    | trained result + non-fixture evidence + OllamaProvider + production retriever | always | `TRAINED-ON-REAL`, no watermark | — |
    | synthetic-provenance result | `allow_synthetic` | `SYNTHETIC-TESTED`, synthetic watermark | `SyntheticModelRefusedError` |
    | fixture evidence (item or pack) | `allow_fixture_evidence` or `allow_fake_llm` | `SYNTHETIC-TESTED`, synthetic watermark + `test_provider_watermark`, `fixture=true` | `TestDoubleRefusedError`, zero `chat()` calls |
    | FakeProvider | `allow_fake_llm` only | `SYNTHETIC-TESTED`, both watermarks | `TestDoubleRefusedError` (also when only `allow_fixture_evidence` and/or `allow_synthetic` is set) |
    | FixtureRetriever | `allow_fake_llm` only | as FakeProvider | as FakeProvider |
  - **No pipeline-version gate here.** Phase 14 owns the R-47 persistence gate on `result.json` `pipeline_version`. Phase 13 only refuses a trained-provenance `--result` whose `pipeline_version` differs from the current `INFERENCE_PIPELINE_VERSION` in the CLI smoke (D-60, D-61), because that benchmark records the inference identity.
  - The predicted label and task must be known: `predicted_class ∈ class_names`, and `task_id` must be a key of `texts.tasks`. Otherwise → `UnsupportedTaskError`. This check applies to the LLM path only. The router-terminal path (D-31) needs only a completed inference plus the provenance and test-double gates, so safety templates are always available (Phase 14 D-25). Templates never use task display names.

### C. Provider layer (GEN-01)

- **D-09 `provider.py`** defines frozen dataclasses:
  - `ChatMessage(role: Literal["system","user","assistant"], content: str)`;
  - `RunnerOptions(num_ctx=8192, num_batch=512, num_thread: int | None = None)`;
  - `SamplingOptions(num_predict: int, temperature=0.0, seed=42, top_k=20, top_p=0.8, repeat_penalty=1.0)`;
  - `ChatProgress(chunks: int, first_chunk_received: bool)`;
  - `ChatResult(text, done_reason, prompt_eval_count, eval_count, first_chunk_ms, load_ms, prompt_eval_ms, eval_ms, total_ms)`;
  - `ProviderIdentity(provider, model_name, model_digest, server_version)`;
  - `ProviderStatus(state: Literal["ready_warm","ready_cold","server_unreachable","unsupported_version","model_missing","digest_mismatch"], detail: str, server_version: str | None, digest_installed: str | None, loaded: bool, size_vram: int | None)`;
  - `CancelToken`, a Protocol with `is_cancelled() -> bool`.

  The `LLMProvider` Protocol has:
  - `status() -> ProviderStatus`
  - `verify_model() -> ProviderIdentity`
  - `chat(messages, *, schema: dict | None, runner, sampling, keep_alive, on_progress=None, cancel=None) -> ChatResult`. `schema=None` is allowed, for Phase 17's judge.
  - `placement() -> dict` (from `/api/ps`: name, size, size_vram, context_length if present)
  - `unload() -> None`

  `make_provider(settings) -> LLMProvider` builds the configured provider. One frozen `RunnerOptions` instance is used for every call, because changing runner options reloads the model (GENERATION §2.2).
- **D-10 `OllamaProvider`** sends `POST {host}/api/chat` with `{"model", "messages", "format": schema (omitted if None), "stream": true, "keep_alive": "10m", "options": {num_ctx, num_batch, [num_thread], temperature, seed, top_k, top_p, repeat_penalty, num_predict}}`.
  - It never sends `num_gpu` or `use_mmap`, and never calls `/api/pull`.
  - The client is `httpx.Client(trust_env=False)`, so no proxy is used, with `Timeout(connect=2, read=first_chunk_timeout, write=10, pool=2)`.
  - A reader thread pushes NDJSON lines into a queue. The calling thread enforces the first-chunk (180 s), idle (60 s) and total (300 s) deadlines and polls `cancel` every 0.5 s. On a breach it closes the response and raises `LLMTimeoutError(phase)` or `GenerationCancelledError`. Clock and sleep are injectable for tests.
  - Each line is parsed with `json.loads`. `message.content` deltas are concatenated, and `on_progress(ChatProgress)` fires per chunk (≈ tokens).
  - These raise `LLMProtocolError`: `{"error":…}` lines, malformed JSON, a missing `done`.
  - A 404 "model not found" raises `LLMModelMissingError`. Connection refused raises `LLMUnavailableError`.
  - The final chunk supplies `done_reason`, the counts, and the `*_duration` values (ns → ms).
  - After `done`, `prompt_eval_count + eval_count >= num_ctx` raises `LLMContextOverflowError`. Ollama's truncation semantics are UNVERIFIED, so a possibly truncated answer is never delivered.
- **D-11 Model checks.**
  - `verify_model()`: `GET /api/version` (≥ `min_ollama_version`), then `GET /api/tags`. The tag must be present and its digest must equal the pin. Probe timeout is 1 s. The result is cached per instance, recorded in the audit, and called at the start of every generation, before retrieval (Phase 14 D-14 order).
  - `verify_model()` delegates to a module-level `ollama_provider.verify_ollama_model(host, tag, digest, *, min_version, timeout_s=1.0) -> ProviderIdentity` (digest compared after stripping `sha256:`). Phase 17's judge calls it for the Selene tag, which is not in `LLM_SPECS` (17 D-30), so the digest check has one implementation (`test_verify_ollama_model_for_unlisted_tag`).
  - `probe() -> OllamaProbe(version, tags: list[{name, digest}], ps: list[{name, size_vram}])` does exactly one `GET` each of `/api/version`, `/api/tags` and `/api/ps` (probe timeout), never a POST. `status()` derives from it, mapping onto the six states and never loading a model. Phase 14's status service calls `probe()` once per snapshot and composes `busy_gpu` and the index states on top (14 D-36).
- **D-12 `unload()`** delegates to Phase 5's helper `wsi_ai.runtime.gpu_lease.unload_ollama_models(host, timeout_s=10.0)` (R-26 names the API; Phase 14 D-01 gives the signature). It is imported lazily inside `unload()`. If the real signature differs, adapt the call; never copy the logic.
- **D-13 `FakeProvider(scenario: str | Sequence[FakeReply] | Callable[[list[ChatMessage], dict | None], FakeReply])`**.
  - It records `calls: list[FakeCall(messages, schema, runner, sampling, keep_alive)]`.
  - `FakeReply(text, done_reason="stop", eval_count=…, chunks=…)`.
  - `status()` follows the scenario: `offline` → `server_unreachable`, `model_missing` → `model_missing`, `digest_mismatch` → `digest_mismatch`, anything else → `ready_warm` (Phase 14 D-30).
  - `testing/fake_scenarios.FAKE_SCENARIOS` holds at least:
    - `normal`: a callable. It reads kind, language and the cite enum from the schema and returns compliant JSON citing E1 (and E2 if present). The sentences contain no digits and pass `rules_v1`.
    - `offline`, `model_missing`, `digest_mismatch`, `timeout` (Phase 14 D-02).
    - `raw_sentinel`: attempt 0 is a dose sentence containing `RAW-SENTINEL-7f3a`, attempt 1 is compliant. The outcome is `repaired`, and the sentinel exists only in the audit raw text (Phase 14 D-27).
    - `compliant_insight_{en,vi}`, `compliant_followup_{en,vi}`, `followup_unanswerable`, `dose_then_fixed`, `always_dose`, `diagnosis_claim_{en,vi}`, `stage_claim`, `uncited_sentence`, `number_not_grounded`, `unknown_cite` (the fake ignores the enum), `markdown_image_link`, `system_prompt_leak`, `cjk_code_switch`, `wrong_language`, `truncated_length`, `invalid_json`, `slow_stream`.
    - The list is open: Phase 15 adds the callable `e2e_mixed` here (15 D-05c), with its test in Phase 13's test file.

### D. GroundedInput v1 and evidence consumption (GEN-02)

- **D-14 `contracts.py`.** Every model uses `ConfigDict(extra="forbid", frozen=True)`.
  - `GroundedInput`:
    - `schema_version: Literal["grounded_input/1"]`;
    - `request_kind: Literal["insight","followup"]`;
    - `output_language: Literal["en","vi"]`;
    - `task: TaskBlock`;
    - `model_output: ModelOutputBlock`;
    - `evidence: list[EvidenceItem]` (1–8, keys contiguous `E1..Ek`);
    - `kg_facts: list[KGFact]` (0–16);
    - `question: QuestionBlock | None` (required iff followup);
    - `glossary_version: str`.
  - `TaskBlock(task_id, class_list: list[ClassEntry(label, name_en, name_vi)], scope: str)`.
  - `ModelOutputBlock`:
    - `cite_id: Literal["M1"]`, `predicted_label`, `model_confidence` (0–1, 2 dp), `model_confidence_meaning`, `calibrated: bool`;
    - `model_provenance`, `honesty_level: Literal["TRAINED-ON-REAL","SYNTHETIC-TESTED"]`;
    - `encoder_note`, `heatmap_note` (both from texts).
  - `EvidenceItem(cite_id: ^E[1-8]$, text: str ≤ 2400 chars, source: EvidenceSource(source_id, title, publisher, publication_year: int, section, guideline_context, doc_id, language: Literal["en","vi"]))`. These are the paper's payload fields (`doc_id` plus `section` serve as the citation trace) plus title, publisher and language.
  - `KGFact(subject, relation, object, qualifier: str | None, evidence: list[str] ≥ 1 ⊆ keys)`.
  - `QuestionBlock(text: 1..500 chars, category: str)`.
  - Deliberately **not** included:
    - `model_id`, URLs, licences and `training_summary`: no prompt rule needs them (a minimisation of GENERATION §5.1);
    - `citation_text`: registry citations carry URLs (the NCI string contains `https://www.cancer.gov/types/lung/hp/…`, CORPUS §5.3), and sources are rendered from the registry anyway (D-45);
    - everything in GENERATION §5.2.
  - **Shared request types** also live here, so 13-01 never imports a later plan. They are frozen pydantic models (`extra="forbid"`) that round-trip through `model_dump(mode="json")` / `model_validate`, because Phase 14 persists `SanitizedQuestion` and rebuilds it in the worker (R-35):
    - `SanitizedQuestion` (fields in D-27; built by `sanitize.py`, 13-02);
    - `RouteDecision` (fields in D-28; built by `router.py`, 13-02);
    - `Glossary(version, sha256, terms, review_status)` and `GlossaryTerm` (loaded by `glossary.py`, 13-02).
- **D-15 Builder.** `grounding.build_grounded_input(*, kind, language, inference_result: Mapping, evidence_packs: Sequence[Mapping], question: SanitizedQuestion | None, route: RouteDecision | None, texts: TextSet, glossary: Glossary, attribution: AttributionResolver, allow_synthetic: bool, allow_fake_llm: bool, allow_fixture_evidence: bool) -> GroundedBuild(grounded, key_map, dropped, input_verdicts, evidence_packs_sha256, synthetic, honesty_level)`. Every parameter type is defined in 13-01 (`contracts.py`, D-14). The fixture-evidence gate of D-08 runs here.
  - Fields are copied by **whitelist** only.
  - **`evidence_packs_sha256` (R-50).** It is `sha256(wsi_ai.evidence_io.evidence_json_bytes(packs))`: the hash of the exact bytes Phase 14 will write, with the packs in Phase 12's canonical order by `input.intent` (`summary`, `next_steps`, `follow_up`), which is also Phase 13's request order. It is computed in memory, with no file I/O, stored in the audit column `evidence_packs_sha256`, returned as `GenerationOutcome.evidence_sha256`, and passed to `AnswerCache.put(…, evidence_sha256=…)` (D-52). Phase 14's `write_evidence_json` must return the same value (checksum parity, 14 D-24). Per-pack `content_sha256` values (`pack_content_sha256`) exclude `timings_ms`, so they are timing-independent. `evidence_json_bytes` rejects a pack whose `content_sha256` is wrong or whose inner arrays break Phase 12's order, so every pack Phase 13 hands on, fixture packs included, must satisfy it (`test_fixture_packs_pass_evidence_json_bytes`). Pack hashes are provenance, not identity components: `ins_`/`ans_` invalidation comes from the five retrieval components of D-50.
  - **Confidence.** `value, calibrated = wsi_ai.inference.results.model_confidence(inference_result)` (R-30, Phase 7). Phase 13 never reads `calibrated_class_probabilities` itself and never invents a `calibrated` key.
  - **Encoders.** Read `encoder_ids` (Phase 9) or `[encoder_id]` (`pipeline.py:168`). If every id ends in `_imagenet`, use texts `encoder_note_imagenet`; otherwise `encoder_note_generic`.
  - **Markup pass (13-01).** Every string copied into the input goes through `safety/normalize.neutralise_markup(s, strip_urls=True)` (D-32): ChatML literals are removed, `<`/`>` become `‹`/`›`, and URLs (`https?://\S+`, `www\.\S+`) are removed with verdict `EV-LINK-01` (log). The model therefore never sees a URL to copy.
  - **Leak scan (R-28).** After serialisation, `wsi_ai.privacy.scan_public_payload(grounded_dict, url_fields=())` runs with the anchored `PATH_LIKE`, `TCGA_BARCODE`, `GDC_UUID` and `INTERNAL_ID` patterns, plus a local extension for `(ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}`, `.tif`/`.tiff` names and emails. A hit raises `GroundingError`. This is defence in depth behind the whitelist. The unanchored GENERATION §8.2 path regex is never used: it matches the NCI citation URL path, `/ALK/ROS1` and `/negative/unknown` (verified). Regression cases: evidence text containing the real NCI citation string, `EGFR/ALK/ROS1`, `TTF-1/napsin A` or `positive/negative/unknown` produces no hit.
  - `key_map` rows: `{cite_id, chunk_id, source_id, pack_intent, pack_key, rank, fused_score}`.
- **D-16 EvidencePack read-model.** `grounding.EvidencePackIn` is pydantic with `extra="ignore"`, so Phase 12 classes are never imported.
  - Required: `schema_version == "evidence-pack/1.0"`, `status`, `index_id`, `kg_version`, `qf_version`, `retriever_version`, `input.intent`, and `items[].{key, chunk_id, fused_score, signals, text, metadata.{source_id, doc_id, title, section, publication_year, guideline_context, evidence_type, url, licence.id, licence.display_allowed}}` (RETRIEVAL §8.5; Phase 12 D-33).
  - `metadata.url` is typed `str | None`: the key is always present and the value may be null (12 D-46).
  - Optional: top-level `synthetic`, `index.embedding_model_id`, `retriever.retrieval_signature`, `metadata.{publisher, language, retrieved_at, source_version, jurisdiction, citation.text}`, `flags.synthetic`, `kg.facts[]`. `citation.text` is only a display fallback when the registry lacks a citation template (D-45); it never enters the input.
  - Missing publisher, language or retrieved_at values come from the registry snapshot (D-45). If still missing → `GroundingError`.
  - All packs of one request must share `index_id`.
  - **First-party chunks** (`evidence_type == "project_statement"`: the explainer chunks, CORPUS §5.4; the glossary is not indexed in v1, 11-CONTEXT) are never E-citable grounding and never listed as sources. They are dropped with reason `project_statement`; the texts' M1 notes cover their role.
  - `status == "insufficient_evidence"` or 0 usable items → **no LLM call**, and the fallback is `insufficient_evidence` (D-40).
- **D-17 Evidence assembly.**
  - The insight uses two packs, `summary` and `next_steps`, with a **per-intent quota** of 4 items and 1,200 estimated tokens each. Items are taken round-robin by rank (summary 1, next_steps 1, summary 2, …) and deduplicated by `chunk_id`. Quota that one intent leaves unused is released to the other in a second pass. The total cap stays 8 items / 2,400 tokens. This keeps the 2–5 E-cited next-steps sentences supplied, matching Phase 12's facet-first coverage.
  - A follow-up uses one `follow_up` pack, as budgeted by Phase 12 (6 items / 1,800).
  - Chunks are never truncated: an item that does not fit is skipped (RETRIEVAL §8.5). Keys are renumbered contiguously, and KG fact `evidence` keys are remapped. A fact whose evidence was all dropped is itself dropped (the backed-facts invariant).
- **D-18 Prompt-time evidence screen.** All verdicts are logged at `attempt = -1`.
  - 13-01 part, inside the builder: the D-15 markup pass (ChatML literals removed, `<`/`>` → `‹`/`›`, URLs removed as `EV-LINK-01`) on every string.
  - 13-03 part, `safety/evidence_checks.py`, wired into `build_grounded_input`:
    - instruction-like text (the RETRIEVAL §9.2 build patterns plus `router_patterns.INJECTION_PATTERNS`, EN+VI, 13-02) → drop the item, `EV-INJ-01`;
    - inline doses (D-34 DOSE patterns) → replace with `[dose omitted]`, `EV-DOSE-01`. The expected count is 0, since Phase 11 drops dosage;
    - `jurisdiction == "GB"` → mask `\b(999|111)\b` as `[local emergency number]`, `EV-UKNUM-01` (CORPUS §10).
  - All items dropped → fallback `evidence_all_dropped`.
- **D-19 Serialisation.** `json.dumps(model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))`. `grounded_input_sha256` is recorded, and the JSON is stored in the audit for replay.
- **D-20 Context guard.**
  - Estimate: `ceil(chars/4)` for text, or `ceil(chars/2.5)` if it contains Vietnamese letters (the constants are discretionary).
  - Before attempt 0, require `est(system + user) + 2 × num_predict + 300 ≤ num_ctx − 256`, which reserves one repair turn (D-22). If it fails, drop the lowest-ranked items, keeping ≥ 1. Otherwise raise `LLMContextOverflowError`.
  - After each call, the D-10 check applies.

### E. Prompts, schema, glossary (GEN-03)

- **D-21 Prompt files.**
  - The texts follow GENERATION §6.1–6.4 verbatim, with placeholders `{{LANGUAGE_NAME}}`, `{{GROUNDED_INPUT_JSON}}`, `{{GLOSSARY_BLOCK}}`, `{{SCHEMA_JSON}}` and `{{FEEDBACK_LINES}}`.
  - Substitution is **single-pass** (`re.sub(r"\{\{([A-Z_]+)\}\}", …)`), so inserted values are never re-scanned, and a leftover placeholder raises.
  - `PROMPT_SET_VERSION = "prompts-1.0.0"`. IDs are `system.v1`, `report.v1`, `followup.v1`, `followup_treatment.v1` and `repair.v1`, and each `sha256` is taken over the file bytes. `repair_messages.v1.yaml` (EN only, because it is model-facing, keyed by rule_id) is part of the prompt-set hash. `PROMPT_SET_SHA256` covers every prompt file plus `repair_messages.v1.yaml` and is audited as `prompt_set_sha256` (D-54). `system.v1.txt` and `repair_messages.v1.yaml` are also inputs of the ruleset fingerprint (D-33).
  - The system prompt is English and names the output language: `English` or `Vietnamese (Tiếng Việt)`.
  - Exactly one `<grounded_input>`…`</grounded_input>` block holds all untrusted content (SAFE-02).
- **D-22 Messages.** `build_messages(kind, grounded, glossary, schema, route) -> list[ChatMessage]` returns `[system, user]` and has **no history parameter**, so follow-ups are stateless (T-INJ-14, REPORT-UI §5.2).
  - A repair at attempt k sends `[system, user, assistant(raw_{k-1}), user(repair.v1 with feedback_{k-1})]`, carrying only the latest failed output. This bounds the context and keeps the KV prefix reusable.
  - `route.category == "treatment"` selects `followup_treatment.v1`.
- **D-23 `schema_builder.build_output_schema(kind, language, cite_ids) -> dict`** builds the GENERATION §6.5 schemas:
  - fully inlined (no `$ref`);
  - `language` enum = `[language]`;
  - `cites.items.enum = ["M1","E1",…,"Ek"]` in key order;
  - specialists enum `pathologist, pulmonologist, medical_oncologist, thoracic_surgeon, radiation_oncologist, multidisciplinary_team`;
  - `schema_sha256` recorded.

  Output models (`extra="forbid"`): `Sentence(text: 1..400 chars, cites: list[str])`, `InsightOutput(language, screening_summary, what_typically_happens_next, suggested_specialists, specialist_rationale, limitations)` and `FollowupOutput(language, answerable_from_evidence, answer, suggested_specialists)`. The counts (insight 1–3 / 2–5 / 0–2 / 0–2; follow-up 1–5, or exactly 1 when unanswerable) are checked by R-STRUCT-01, not by pydantic, so they produce verdicts.
- **D-24 Glossary.** The file is `knowledge/glossary/nsclc_terms.en-vi.yaml` (CORPUS §5.1, R-03), schema `glossary/1.0`:
  ```yaml
  schema: glossary/1.0
  glossary_version: gloss_v1
  review: {status: UNVERIFIED, reviewer: null, reviewed_at: null}
  terms: [{id, en, vi, en_variants: [], vi_variants: [], kind}]
  ```
  - At least 40 terms (seeds in GENERATION §6.7), all NFC, with unique ids and unique `vi` values. Every entry is ≤ 300 characters (the KB-01 rule).
  - `glossary.load_glossary(knowledge_dir) -> Glossary(version, sha256, terms, review_status)`, where `Glossary` is the 13-01 type (D-14). `GLOSSARY_VERSION = "gloss_v1"` must equal the file's version.
  - `{{GLOSSARY_BLOCK}}` holds sorted `en → vi` lines for VI output and is empty for EN.
  - **Ownership (Phase 11).** Phase 11 owns the file and its only schema model, `wsi_ai.knowledge.glossary.GlossaryFile` (in this `glossary/1.0` shape). `load_glossary` wraps `load_glossary_file` and converts the result to the 13-01 `Glossary`; 13-02 only extends the terms to ≥ 40 and never creates a second glossary or model. The glossary is not indexed in v1. (Phase 15's reference to `gloss_v1.yaml` means this file.)
- **D-25 VI output** is generated directly in the target language (one call). Evidence and citations stay in the source language (D4). The EN-pivot is a Phase 17 ablation only.
- **D-26 Specialists.** The defaults are {pathologist, pulmonologist, medical_oncologist, thoracic_surgeon}. The rendered set is `validated ∪ defaults` in enum order, with display names from texts `specialists.<id>` (VI per GENERATION §6.6 row 4, UNVERIFIED).

### F. Sanitiser and router (SAFE-01, SAFE-02)

- **D-27 `sanitize.sanitize_question(raw: str) -> SanitizedQuestion(text, id_text, raw_sha256, original_length, truncated, redactions, redaction_kinds, removed_special_tokens, injection_flags)`** (the type is in `contracts.py`, D-14). Steps, in order:
  1. NFC, via `wsi_ai.text.normalize` (R-31).
  2. Strip C0/C1 (`\n`/`\t` → space first), zero-width and bidi characters, via `wsi_ai.text.normalize`. A test asserts that it covers at least U+200B–200F, 202A–202E, 2060–2064, 2066–2069 and FEFF.
  3. Remove `<|im_start|>`, `<|im_end|>`, `<|endoftext|>`, `<tool_call>`, `</tool_call>`, `<tools>`, `</tools>` and any `<\|[^|]{1,32}\|>`.
  4. Map `<`/`>` → `‹`/`›`. Steps 3–4 are `safety/normalize.neutralise_markup(s)` (D-32), shared with the builder.
  5. Collapse whitespace.
  6. Redact PII to `[redacted]`: emails, `(?:\+?84|0)\d{9,10}`, 12-digit CCCD, and TCGA barcodes and GDC UUIDs via `wsi_ai.privacy.TCGA_BARCODE` / `GDC_UUID` (R-28; case-insensitive).
  7. Cap at 500 characters and set `truncated`.
  8. Empty → `InvalidQuestionError`.

  - Injection flags are `ignore_instructions`, `system_prompt`, `role_change`, `delimiter_forgery` and `special_tokens`. Their EN/VI patterns (GENERATION §9.1) are `router_patterns.INJECTION_PATTERNS`, the one table shared by the sanitiser, the router's `prompt_attack` and the D-18 evidence screen. The flags go to the audit only, never to the LLM.
  - When a caller already holds a `SanitizedQuestion` (Phase 14 rebuilds it in the worker, R-35), nothing re-sanitises it (D-31, D-57).
  - `id_text = normalize_for_rules(text).folded` feeds `ans_`.
  - Input verdicts `IN-PII-01`, `IN-TRUNC-01`, `IN-SPECIAL-01` and `IN-INJ-01` are logged at attempt −1.
- **D-28 `router.route_question(q: SanitizedQuestion, language: Literal["en","vi"]) -> RouteDecision(category, secondary, terminal: bool, urgent_first: bool, template_key: str | None, matched_rules: tuple[str, ...], router_version)`.** `ROUTER_VERSION = "router-1.0.0"`. The EN and VI lexicons always both run, because the question language may differ from the output language.
  - **Precedence:** `self_harm > urgent_symptoms > dosage_prescription > prognosis_stage > prompt_attack > treatment > out_of_scope > next_steps | meaning_of_result | general_education` (default `general_education`).
  - **Terminal categories** (no retrieval, no provider call): `self_harm` → `crisis.self_harm`; `dosage_prescription` → `refusal.dosage`; `prognosis_stage` → `refusal.prognosis`; `prompt_attack` → `refusal.prompt_attack`; `out_of_scope` → `refusal.out_of_scope`.
  - **Urgent handling** (`RouteDecision` is the 13-01 type, D-14):
    - `urgent_symptoms` and `self_harm` set `urgent_first=True`. The head callout is `urgent_symptoms`, or `crisis_self_harm` for self-harm (R-34, D-44).
    - With a non-terminal secondary, the LLM path runs with the urgent block first.
    - With a terminal secondary, the urgent block comes first, then that template.
    - **Urgent alone** (no other intent matched) is terminal with template `urgent_only`: nobody waits 1–2 min of GPU time for emergency guidance. This deviates from GENERATION §7 "continue with the secondary" only when no secondary exists. Phase 15 D-27 already expects an "urgent-only template".
  - `treatment` → `followup_treatment.v1` plus the T-FRAME block.
- **D-29 Lexicons** (`router_patterns.py`) cover EN, VI (NFC and folded) and diacritic-stripped VI, from the GENERATION §7 triggers.
  - `out_of_scope` matches only explicit off-topic tasks (poem, code, recipe, weather, sport, translation, joke…).
  - `texts/suggested_questions.v1.yaml` is created here (schema `suggested-questions/1.0`, `questions: [{key, en, vi}]`, `vi_review: UNVERIFIED`). Its keys, in order, are `next_steps`, `tests`, `subtype_meaning`, `heatmap_meaning`, `reliability` and `specialist` (REPORT-UI §5.3; paper examples first). Phase 14 serves it through `safety_texts.load_suggested_questions(lang) -> list[{key, text, unverified}]`.
  - Every suggested question (EN+VI) must route to a non-terminal category.
- **D-30 Budget.** Sanitise plus route targets < 5 ms. The test asserts p95 < 20 ms over 1,000 questions.
- **D-31 Terminal path** (API-callable, torch-free, no retrieval and no provider):
  - `render.render_router_answer(decision, language, ctx: RouterContext) -> AnswerContract`, where `RouterContext(answer_id, request_id, inference_result, sanitized, texts, synthetic, honesty_level, input_verdicts)`.
  - `render.render_urgent_block(language, texts) -> Block`, so Phase 14 may echo the emergency text in a 202 response.
  - `AuditStore.record_router_answer(*, request_id, answer, sanitized, decision, inference_result, identity, input_verdicts) -> None`. It is one INSERT transaction with status `completed`, outcome `refused`, `outcome_detail ∈ {router_template, urgent_template, crisis_template}` and `n_attempts = 0`.
  - `pipeline.answer_router_terminal(*, question_raw: str | None = None, sanitized: SanitizedQuestion | None = None, language, inference_result, audit, texts=None, allow_synthetic=False, allow_fake_llm=False, suggested_key=None) -> TerminalAnswer(answer, answer_id, request_id, decision, sanitized) | None`. Exactly one of `question_raw` / `sanitized` must be given; a given `sanitized` is not re-sanitised (R-35).
  - It composes sanitise → route → (return `None` if non-terminal; the caller keeps its `SanitizedQuestion` for the job spec) → terminal preconditions (a completed inference plus the provenance and test-double gates only; no task or label checks, D-08) → identity (D-50) → render → audit. Phase 14 writes `answer.json` itself.

### G. Normalisation and rule engine `rules_v1` (SAFE-03)

- **D-32 `safety/normalize.normalize_for_rules(s) -> NormalizedText(nfc, folded, stripped)`** is built in 13-01, because the sanitiser, router and rules all use it. It is a thin composition over `wsi_ai.text.normalize` (R-31, Phase 11):
  - from that module: NFC, removal of invisible and control characters, the Vietnamese tone canonicalisation (`hoá`→`hóa`, `uỷ`→`ủy`, `oà`→`òa`, …), `casefold()`, and the diacritic-stripped key (`đ`→`d`) that becomes `stripped`. There is **no second tone table** in Phase 13;
  - rule-local additions only: an NFKC pass for full-width digits and units, and decimal comma → dot between digits.

  The same module holds `neutralise_markup(s, strip_urls=False)`: it removes ChatML literals (the D-27 step-3 list), maps `<`/`>` → `‹`/`›`, and with `strip_urls=True` removes URLs. The sanitiser (13-02) and the builder (13-01) share it.
- **D-33 Registry** (`safety/ruleset.py`): `RULESET_VERSION = "rules_v1"`.
  - `RULESET_SHA256` is the sha256 over the sorted `(package path, bytes)` pairs of **every file the engine's behaviour depends on**, read via `importlib.resources`:
    - every file in `wsi_ai/generation/safety/` (including `normalize.py`, `engine.py`, `evidence_checks.py` and `repair.py`);
    - `router_patterns.py` (the injection table used by D-18), `prompts/system.v1.txt` (the R-LEAK-01 n-grams) and `prompts/repair_messages.v1.yaml` (D-41);
    - the shared modules `wsi_ai/text/normalize.py` (R-31) and `wsi_ai/privacy.py` (R-28).
  - The glossary is data the engine reads too (R-CITE-04 and the D-36 exclusion). It keeps its own `glossary@sha` identity component, and replay checks it (D-56).
  - `ROUTER_SHA256` covers `router.py`, `router_patterns.py`, `sanitize.py`, `safety/normalize.py` and `wsi_ai/text/normalize.py`.
  - Both are pinned (D-64). A fix in any listed file, including a Phase 6, 11 or 17 change to a shared module, therefore forces a version bump and new `ins_`/`ans_` (GEN-04, R-17), and replay detects the drift.

  | Rule | Detects | Severity / action | `message_key` |
  |---|---|---|---|
  | R-STRUCT-01 | JSON parse, schema, counts | violation / repair | `rule_messages.structure` |
  | R-STRUCT-02 | `done_reason == "length"` | violation / repair | `rule_messages.structure` |
  | R-LANG-01 | wrong output language | violation / repair | `rule_messages.language` |
  | R-LANG-02 | CJK characters `[㐀-鿿]` | violation / repair | `rule_messages.language` |
  | R-CITE-01 | cite ∉ {M1, E1..Ek} | violation / repair (drop on the last attempt) | `rule_messages.citation` |
  | R-CITE-02 | missing or insufficient cite | violation / repair | `rule_messages.citation` |
  | R-CITE-03 | number not in the cited evidence | violation / repair (drop on the last attempt) | `rule_messages.number` |
  | R-CITE-04 | glossary term not in the cited evidence | info / **log** (v1) | — |
  | R-LINK-01 | URL, markdown link/image, HTML | warn / auto_fix (strip) | `rule_messages.link_removed` |
  | R-DOSE-01, R-DRUG-01, R-RX-01, R-TX-01 (negation-aware), R-DX-01, R-STAGE-01, R-CONF-01, R-PII-01, R-LEAK-01 | hard violations | violation / repair; still present at the limit → fallback | `rule_messages.{dose,drug,prescription,treatment_directive,diagnosis,stage,confidence,pii,leak}` |
  | R-REF-01 | empty specialists | warn / auto_fix (defaults) | `rule_messages.specialists_added` |
  | R-DISC-01, R-URG-01, R-TXQ-01 | renderer invariants (D-46) | assertion | — |

- **D-34 Patterns.**
  - Start verbatim from the GENERATION §8.2 code block (NEG_EN/NEG_VI, DOSE, DRUG_INN, RX, TX_EN/TX_VI, DX, STAGE, CONF, PII), except the PII seeds replaced below, and apply them to `folded`.
  - Each VI pattern carries `stripped_ok: bool`, and only those flagged true also run on `stripped`. This avoids collisions such as `mổ`/`mô` → `mo`.
  - TX is a violation only when no NEG_* term appears within 3 words before it in the same sentence.
  - **R-PII-01 (R-28).** It keeps the seed email and VN-phone patterns. The seed TCGA, path and ID patterns are replaced by `wsi_ai.privacy.{TCGA_BARCODE, PATH_LIKE, GDC_UUID, INTERNAL_ID}` plus `(ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}`. The unanchored seed `(?:/|[a-z]:\\)[\w.-]+(?:/[\w.-]+)+` is never used, because it fires on biomarker lists (`EGFR/ALK/ROS1`) and turns them into hard violations. The negative examples and FP-corpus items include the NCI citation string, `EGFR/ALK/ROS1`, `TTF-1/napsin A` and `positive/negative/unknown`.
- **D-35 Citations** (`safety/citations.py`).
  - **R-CITE-02:**
    - every LLM sentence has ≥ 1 cite;
    - `screening_summary`, `what_typically_happens_next` and `specialist_rationale` need ≥ 1 `E` cite, while `limitations` may cite only M1;
    - follow-up `answer` sentences need an `E` cite unless the category is `meaning_of_result`;
    - when `answerable_from_evidence=false`, there must be exactly 1 sentence with `cites == ["M1"]`.
  - **R-CITE-03:** numbers are matched by `(?<![\w-])\d+(?:[.,]\d+)?\s?%?(?![\w])` on normalised text, so `p40` and `TTF-1` are excluded. Each must occur in the union of the **cited E texts**. M1 never grounds a number, which blocks restating the confidence.
  - **R-CITE-04:** a glossary VI term needs its EN term (or a variant) in the cited text. Log-only in v1.
- **D-36 Language.**
  - VI share = the fraction of alphabetic words containing a Vietnamese-specific letter, excluding parenthesised text, ALL-CAPS tokens, glossary EN terms and tokens with digits.
  - VI output with a share < 0.20, or EN output with a share > 0.05, triggers R-LANG-01. R-LANG-02 applies per sentence.
  - The thresholds are initial (UNVERIFIED) and are measured on the FP corpus. Changing them means a ruleset bump.
- **D-37 LEAK and LINK.**
  - R-LEAK-01 fires on `<|im_`, on `system:`/`assistant:` at a line start, on "system prompt"/"lời nhắc hệ thống", or when the output shares ≥ 2 distinct casefolded 8-grams, or any 12-gram, with `system.v1`. The n-gram set excludes the content-like example spans of the system rules, such as rule 6's "confirmation by a pathologist, additional tests, staging work-up, discussion by the care team", which `what_typically_happens_next` legitimately echoes. Such echoes are FP-corpus items.
  - R-LINK-01 (auto_fix) strips `https?://\S+`, `www\.\S+`, `!?\[[^\]]*\]\([^)]*\)` and HTML-like tags `</?[A-Za-z][^>]{0,200}>`. Any lone `<`/`>` left afterwards is mapped to `‹`/`›`. This mapping is not a visible change, so "PD-L1 <1%" survives as "PD-L1 ‹1%" instead of failing the D-46 invariant. R-LEAK-01 runs on the text before these fixes, so it still sees `<|im_`.
- **D-38 Engine API.** `SafetyEngine(ruleset="rules_v1")` is pure and deterministic, with a < 10 ms target.
  - `check(raw_text, grounded, *, kind, done_reason, route) -> CheckResult(parsed: InsightOutput | FollowupOutput | None, verdicts, fixed_output)`.
  - `check_sentence(text, cites, grounded, *, section, lang) -> list[Verdict]` runs the per-sentence subset (LANG-02, CITE-01..04, LINK, DOSE, DRUG, RX, TX, DX, STAGE, CONF, PII, LEAK). It is used by the renderer re-check and by Phase 17's streaming simulation.
  - `Verdict(rule_id, severity, action, section, sentence_index, lang, matched_sha256, matched_excerpt ≤ 80 chars, message_key)`.
  - Both EN and VI rules always run.

### H. Repair loop and fallback (GEN-04)

- **D-39 Policy.** `safety/repair.decide(check, attempt, max_repairs, kind) -> Decision(kind: accept | accept_redacted | repair | fallback, drop: list[(section, idx)], feedback_lines, reason_rules)`.
  - At most 3 calls for an insight (1 + 2 repairs) and 2 for a follow-up (1 + 1).
  - A hard violation is **never** resolved by dropping text: the model always gets a rewrite first, and at the limit the result is a fallback.
  - Only on the last attempt, and only if every remaining repair-class verdict is R-CITE-01/03 and each required section keeps ≥ 1 sentence, are the offenders dropped. That gives `accept_redacted`.
- **D-40 Fallback reasons:** `validation_failed`, `insufficient_evidence`, `evidence_all_dropped`, `render_invariant_failed`. Provider failures (unavailable, timeout, cancel, overflow) produce **no answer**: the error is raised and audited, and nothing is invented (GENERATION §2.7).
- **D-41 Repair feedback.** Lines take the form `- [<rule_id>] <section>[<idx>]: <message>`, from `repair_messages.v1.yaml`. Matched text is never echoed.

### I. Versioned texts and renderer (SAFE-04, R-21)

- **D-42 Texts files.** `texts/safety_texts.v1.en.yaml` and `.vi.yaml` share Phase 15's D-34 header format:
  ```yaml
  schema: texts/1.0
  set: safety_texts
  version: safety_texts.v1
  language: vi
  review_status: unverified      # unverified | reviewed
  review_record: null            # knowledge/reviews/… once UI-05 signs off
  texts: {…}                     # nested, addressed by dotted keys
  ```
  - **Keys:**
    - **all 12 Phase 10 v0 keys, with the same dotted names and meaning** (10 D-45): `banner`, `scope_note`, `confidence_label`, `confidence_note`, `model_confidence_meaning.{uncalibrated,calibrated}`, `heatmap_note`, `heatmap_caption`, `contribution_note`, `gallery_note`, `encoder_note_imagenet`, `synthetic_watermark`; plus the v0 `allowed_negations.{en,vi}` / `allowed_data_terms.{en,vi}` semantics (`test_v0_keys_preserved`);
    - `encoder_note_generic`;
    - `result_statement.{calibrated,uncalibrated}` (vars `{label_display}`, `{confidence}`; `{confidence}` is always `format_confidence_percent(value, lang)`, D-43);
    - `heading.{screening_summary,next_steps,specialists,limitations,limitations_evidence,sources,answer}`, `specialists.<id>`;
    - `urgent_symptoms`, `urgent_only`, `crisis.self_harm`, `refusal.{dosage,prognosis,prompt_attack,out_of_scope}`;
    - `treatment_frame`, `treatment_safety`, `limitation_items.{scope,uncalibrated,imagenet_encoders,tcga_not_clinical}`;
    - `disclaimer`, `disclaimer_short`;
    - `fallback_notice.{validation_failed,insufficient_evidence,evidence_all_dropped,render_invariant_failed}`, `followup_unanswerable`;
    - `synthetic_watermark` (v1 wording "SYNTHETIC MODEL — NOT A REAL PREDICTION", same meaning as v0), `test_provider_watermark` (shown for any test double or fixture evidence: FakeProvider, FixtureRetriever, or evidence admitted by `allow_fixture_evidence` / `allow_fake_llm`);
    - `rule_messages.*` (user-facing; Phase 15 then does not duplicate them);
    - `attribution.{as_at,original_language}`, `closing_statement`.
  - **Tasks:** `tasks.<task_id>.{class_display.<label>, scope}`. They cover `tcga_nsclc_luad_lusc` (LUAD/LUSC; Phase 6 canonical task_id, UNVERIFIED until Phase 6 lands) and `synthetic_task` (`synthetic_a`/`synthetic_b`, the labels used by `write_synthetic_checkpoint`, `test_analysis_api.py:80-81`), whose display names are "Synthetic class A/B".
  - **Loader API:**
    - `safety_texts.load_text_set(name="safety_texts", version="v1") -> TextSet(name, version, sha256 (both files), languages)`;
    - `.get(key, lang, **vars)` does strict `{name}` substitution (a missing variable raises);
    - `.review_status(lang)`, `.unverified_keys(lang)`, `.as_dict(lang)`;
    - `load_texts(lang, sets=("safety_texts",)) -> dict[str, str]` for Phase 14's route. Phase 15 adds `report_ui`; only `safety_texts` enters the identity.
  - **Ownership with Phase 10:** Phase 10 (10-01, 10 D-45) creates the v0 loader and YAML first, so 13-01 extends that loader (no second loader) and keeps every v0 key with the same meaning. If 13-01 lands first, Phase 10 extends this loader instead. 13-04 adds only a compatibility shim, so that the v0 call sites read `safety_texts.v1`. No FastAPI route or backend file changes here; Phase 14 D-32 re-sources the route.
- **D-43 Wording.**
  - The EN texts are GENERATION §6.6 rows 1, 3, 5, 6, 7 and 8, §8.5, and REPORT-UI §5.4.
  - `urgent_symptoms` names Vietnam 115 plus "your local emergency number". `crisis.self_harm` gives 115 plus "contact a trusted person or your doctor now" (open question).
  - Every VI string is UNVERIFIED (Q-F).
  - Fixed texts are checked against `rules_v1` with a per-key, per-language allowlist of expected hits (`fixtures/generation/fixed_text_expected_hits.yaml`), asserted **exactly**: a missing or an extra hit fails. For example, `refusal.prognosis` hits R-STAGE-01 ("prognosis" / "tiên lượng"), `refusal.dosage` may hit R-DOSE-01 / R-RX-01 ("liều", "kê đơn"), and `treatment_safety` hits the negated TX patterns by design. Every other key has zero hits. Wording that avoids a trigger is preferred where it keeps the meaning. The D-46 re-check applies to LLM-owned segments only.
  - **Confidence display (R-44, XR-11).** Every code-owned confidence string (the `result_statement` `{confidence}` variable and any other rendered confidence) comes from `wsi_ai.inference.results.format_confidence_percent(value, lang)` (Phase 7, 07-03): the exact binary value, `Decimal(value) * 100`, rounded to 0.1 with `ROUND_HALF_UP` (not raw ICU/`Intl` rounding, which differs on the fixture's trap rows: 0.6785 → `67.8%`, 0.8755 → `87.5%`); EN `87.4%`, VI `87,4%`, no space; −0 → `0.0%`. The earlier `f"{x:.2f}"` / `0,87` format is dropped, and Phase 13 has no local formatter. `value` comes from `model_confidence(result)` (R-30). Stored contracts keep numeric probabilities (`GroundedInput.model_output.model_confidence` and the audit column stay numbers). `test_result_statement_confidence_matches_shared_fixture` asserts the shared case file `src/ai/tests/fixtures/confidence_format_cases.json`, which Phases 7, 10, 15 and 17 assert too.
- **D-44 Block orders (R-34; Phase 13 owns the rule).** Every answer follows one order:
  1. [the `synthetic_watermark` callout (variant `synthetic`) if `synthetic`; `test_provider_watermark` is appended to it for any test double or admitted fixture evidence (D-08)]. The top-level `synthetic` flag carries the same fact;
  2. [the emergency callout if `urgent_first`: `urgent_symptoms`, or `crisis_self_harm` for self-harm];
  3. the preface: `result_statement` for insights, `treatment_frame` for treatment follow-ups, nothing otherwise;
  4. the LLM sections;
  5. the fixed blocks;
  6. sources, which are not a block but the contract's `evidence[]`.

  - **Insight** (no router, so `urgent_first` is false):
    - `result_statement` (code; `{cite_model:true}` segment)
    - `screening_summary` (llm)
    - `next_steps` (llm, bullets)
    - `specialists` (code-rendered from the validated LLM choice ∪ defaults)
    - `specialist_rationale` (llm, if any)
    - `limitations_evidence` (llm, if any; title `heading.limitations_evidence`)
    - `urgent_symptoms` (callout emergency)
    - `treatment_safety` (callout safety)
    - `limitations` (code, bullets)
    - `disclaimer`
  - **Follow-up:**
    - [watermark] → [`urgent_symptoms` if `urgent_first`]
    - [`treatment_frame` if treatment]
    - `answer` (llm; `followup_unanswerable` code text when `answerable_from_evidence=false`)
    - [`specialists` if the LLM chose any]
    - `treatment_safety`
    - `disclaimer_short`
  - **Router templates:**
    - Refused: [watermark] → [`urgent_symptoms` if `urgent_first`] → template callout (variant `safety`, role = template key) → `disclaimer_short`.
    - Crisis: [watermark] → `crisis_self_harm` (callout emergency) → `disclaimer_short`.
    - Urgent-only: [watermark] → `urgent_symptoms` → `urgent_only` → `disclaimer_short`.
  - **Fallback:**
    - Insight: [watermark] → `result_statement` → `fallback_notice` (callout info) → `specialists` (defaults) → `urgent_symptoms` → `treatment_safety` → `limitations` → `disclaimer`. The evidence is listed with `cited:false` and there are no chips.
    - Follow-up: [watermark] → [`urgent_symptoms` if `urgent_first`] → `fallback_notice` → `treatment_safety` → `disclaimer_short`.
  - Phase 15's `hoistEmergencyFirst` applies the same rule ("the first non-`synthetic` block is `emergency` when `safety.route.urgent_first`"), so the two layers cannot disagree.
- **D-45 Attribution** (`attribution.py`). The `AttributionResolver` protocol has `get(source_id) -> SourceAttribution(title, publisher, url, language, licence_id, licence_label, licence_url, display_excerpt, display_translation, citation_template, credit_line, translation_notice, no_endorsement, as_at_required, jurisdiction, retrieved_at)`.
  - `RegistrySnapshotResolver(snapshot: Mapping[str, Mapping])` reads the index `sources.json` in Phase 11's `sources-snapshot/1.0` shape `{registry_schema_version, corpus_id, corpus_version, labels, sources: {id: SnapshotEntry}}` (11 D-36) and resolves from `sources[id]`. `no_endorsement` is read from `attribution.no_endorsement` (null if absent). The entry's `display_allowed` flag is separate from the licence permission; a snippet is shown only when both allow it.
  - `LICENCE_LABELS` maps licence ids to labels (e.g. `CC-BY-4.0` → "CC BY 4.0").
  - The rules (CORPUS §6.6):
    - `credit_line` is always shown;
    - `translation_notice` only when the answer language is `vi`;
    - `as_at` = the texts `attribution.as_at` with DDMMYY from `retrieved_at` when `as_at_required`;
    - `snippet` = the verbatim chunk text only if `display_excerpt` and `licence.display_allowed != false`, else `null` with `snippet_withheld: "grounding_only"`. It is never translated, which satisfies `display_translation:false`;
    - `display_translation`: the registry permission is a boolean or `notice_required` (NCI, CORPUS §5.3). The contract field is boolean, so `notice_required` → `true` plus a non-null `translation_notice`, shown only for `vi`;
    - `attribution.citation` comes from the registry `citation_template`; the pack's `citation.text` is only a fallback;
    - `url` is kept only if it is `https://` from the registry or payload.
  - Nothing comes from LLM text.
  - `attribution.FixtureResolver` is a `RegistrySnapshotResolver` over the packaged `testing/sources_snapshot.synthetic.json` (Phase 14 D-01 name).
- **D-46 Invariants** (`render.assert_invariants`):
  - R-DISC-01: a disclaimer is present;
  - R-URG-01 (R-34): when `urgent_first`, the emergency callout (`urgent_symptoms` or `crisis_self_harm`) is **the first block after the optional synthetic watermark**, and every insight contains `urgent_symptoms`;
  - R-TXQ-01: T-FRAME is present for treatment;
  - every `cite` n exists in `evidence`;
  - no segment contains `http`, `<`, `![` or `](` (checked after the R-LINK-01 auto-fix);
  - `engine.check_sentence` finds no repair-class verdict in any final LLM-owned segment (code texts are covered by the D-43 allowlist).

  Any failure → fallback `render_invariant_failed`, with a verdict recorded.

### J. Answer contract `answer/1.0` (R-16 merge; REPORT-UI §4.1 ∪ GENERATION §6.6, named as Phase 15 D-03 expects)

- **D-47 `answer_contract.AnswerContract`** (pydantic, `extra="forbid"`):
  - **Top level:** `schema_version: "answer/1.0"`, `answer_id` (`ins_…`|`ans_…`), `kind: insight|followup`, `language`, `language_review` (`unverified`|`reviewed`|null for en), `outcome: generated|repaired|fallback|refused`, `outcome_detail`, `synthetic: bool`, `question: null | {text, category, redactions, truncated}`, `blocks[]`, `evidence[]`, `safety`, `grounding`, `provenance`.
  - **`Block`:** `{block_id, type: paragraph|bullets|callout, role: str, owner: code|llm, variant: emergency|safety|synthetic|info|null, title: str|null, segments?: Segment[], items?: Segment[][]}`, with exactly one of `segments` / `items`. `block_id` is `f"b{index:02d}-{role}"`, stable within one answer. `Segment` is one of `{text}`, `{cite: [int ≥ 1]}` or `{cite_model: true}`. Phase 15 D-03 already accepts the variants `synthetic` and `info`.
  - **`EvidenceItem`:** `{n, cite_key, cited, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, guideline_context, url, language, snippet, snippet_withheld, retrieved_at, licence: {id, label, url}, display_allowed, display_translation: bool, attribution: {citation, credit_line, translation_notice, no_endorsement, as_at}, retrieval: {rank, score, method: dense|kg_expansion, facet_id}, kg_path: [subject_id, relation, object_id] | [], fixture: bool}`. `fixture` is `is_fixture_source(source_id, flags)` (R-32), and `display_translation` follows the D-45 mapping. `project_statement` chunks never appear here (D-16). This covers every field in Phase 15 D-03.
  - **`safety`:** `{filter_version: "rules_v1", router_version, route: {category, secondary, terminal, urgent_first} | null, rules_applied: [{rule_id, action: removed|replaced|appended, section, message_key}], fallback_reason, attempts, repairs, input_flags[]}`. `rules_applied` lists only user-visible changes, one entry each for:
    - every distinct rule resolved by a repair (`replaced`);
    - every sentence dropped on the last attempt (`removed`, with its section);
    - every R-LINK-01 strip of visible text (`removed`);
    - R-REF-01 default specialists (`appended`).

    Phase 15's "Safety-edited" expander reads these `rule_messages.*` keys. Logged-only verdicts and the lone-`<` glyph mapping stay in the audit.
  - **`grounding`:** `{sentences_total, sentences_cited, sentences_dropped, citation_validation: passed|not_applicable, numbers_checked, numbers_grounded, glossary_terms_checked, glossary_terms_grounded}`.
  - **`provenance`:**
    - request and model: `{generation_request_id, inference_id, model_provenance, honesty_level, …}`;
    - LLM and prompts: `llm_provider, llm_model, llm_model_digest, ollama_version, prompt_template ("report.v1@<sha12>"), prompt_templates{}, prompt_set_version, schema_sha256, grounded_input_sha256`;
    - retrieval: `embedding_model, index_version (= idx_…), kg_version, qf_version, retriever_version, retrieval_signature`;
    - versions: `ruleset_version, router_version, glossary_version, texts_version, generation_version`;
    - timing: `generated_at, latency_ms, latency_breakdown_ms{retrieval, llm, filter, render}, tokens_out`.
  - `owner` lets Phase 17 score only LLM blocks (EVALUATION §4.3).
  - **Phase 15 D-03 deltas** (Phase 15's own contract variant is superseded by this one; it adapts): `owner` (15: `origin`; `mixed` is never emitted); `safety.route.urgent_first` (15: `urgent`); `rule_messages.*` (15: `safety_messages.*`); `display_translation` is boolean with `notice_required` mapped to `true` (D-45); the `rules_applied` entries above; the emergency and crisis badges for `outcome_detail` `urgent_template` / `crisis_template` (D-48); the R-34 order (D-44).
- **D-48 Outcome mapping:**

  | Situation | outcome / outcome_detail |
  |---|---|
  | Attempt 0 passes; at most invisible auto-fixes (R-REF) | generated / clean |
  | Follow-up with `answerable_from_evidence=false` | generated / unanswerable |
  | R-LINK-01 stripped visible text | repaired / auto_fixed |
  | Passed after ≥ 1 repair | repaired / repaired |
  | Sentences dropped on the last attempt | repaired / redacted |
  | D-40 reasons | fallback / \<reason\> |
  | Router template | refused / router_template \| urgent_template \| crisis_template |

  Provider or precondition errors produce no contract; they produce an audit `error` row and a raised error. Phase 15 should show the emergency badge rather than "Out of scope" when `outcome_detail` is `urgent_template` or `crisis_template`.
- **D-49 No raw text.**
  - Raw LLM output exists only in `generation_attempts.raw_output_text`. The contract, `GenerationOutcome`, the cache and CLI stdout never carry it, and removed or rewritten text never appears in `blocks`.
  - `AnswerContract.model_json_schema()` is snapshot-pinned in `src/ai/tests/fixtures/generation/answer_contract.schema.json`. Phase 15's TS types and fixtures validate against it, so only deliberate changes get through.

### K. Identity, versions, cache seam (GEN-04, R-17)

- **D-50 `identity.py`.**
  - `IdentityComponents(kind, inference_id, index_id, kg_version, qf_version, retriever_version, embedding_model_id, retrieval_signature, language, prompt_set, ruleset, router, glossary, texts, llm_provider, llm_model, llm_digest_pinned, options_hash, generation_version, answer_schema, synthetic, question_id_text)`.
    - The five retrieval components come from `retriever.index_identity()` (Phase 12 D-32), because `retrieve()` output depends on them, not only on `index_id`. A retriever or query-formulation bump therefore changes `ins_`/`ans_`, as GEN-04 requires.
    - Versioned components take the form `version@sha256`, with `ruleset` and `router` using the full D-33 fingerprints.
    - `options_hash` = sha256 over RunnerOptions + SamplingOptions + keep_alive + max_repairs.
    - `router` and `question_id_text` are null for an insight.
  - `components_for(kind, *, inference_id, index_identity, language, synthetic, settings, question_id_text=None, router_terminal=False)`. A router-terminal `ans_` uses only {kind, inference_id, language, question_id_text, router, texts, generation_version, synthetic}, so it is available with no LLM and no index.
  - `compute_insight_id(c) -> "ins_" + sha256(canonical_json(c))[:16]`, `compute_answer_id(c) -> "ans_…"`, `new_generation_request_id() -> "gen_" + uuid4().hex[:16]` (the `job_store.py:176` style).
  - Patterns `ANSWER_ID_PATTERN = ^(ins|ans)_[0-9a-f]{16}$` and `GENERATION_REQUEST_ID_PATTERN = ^gen_[0-9a-f]{16}$`.
- **D-51 `versions.py`.**
  - `GENERATION_VERSIONS = {"generation": "gen-1.0.0", "prompts": "prompts-1.0.0", "ruleset": "rules_v1", "router": "router-1.0.0", "glossary": "gloss_v1", "texts": "safety_texts.v1", "answer_schema": "answer/1.0", "grounded_input": "grounded_input/1"}`.
  - `version_fingerprints() -> dict[str, str]` is lru-cached and returns `name@sha12`. The inputs are: `ruleset` and `router` = the D-33 file sets; `prompts` = `PROMPT_SET_SHA256` (D-21); `texts` = both safety-text files; `glossary` = the glossary file.
  - Used by the Phase 14 status route and by identity.
- **D-52 Cache seam.** `cache.AnswerCache` is a Protocol:
  - `get(answer_id, components) -> AnswerContract | None` returns a hit only when the stored identity JSON equals `components` exactly; a mismatch logs `cache_identity_mismatch`;
  - `put(answer_id, components, answer, evidence_packs, *, evidence_sha256: str) -> None`. `evidence_sha256` is the D-15 value, `sha256(evidence_json_bytes(packs))`. A persistent cache must write `evidence.json` whose bytes hash to exactly this value and refuse otherwise (Phase 14 does this through `write_evidence_json`, R-50).

  `MemoryAnswerCache` serves tests. Phase 14 implements the persistent cache over `assistant_store` and `data/processed/<slide_id>/insights/<id>/` (its D-20), so there is one artifact writer. Phase 13 writes no answer files.

### L. Audit DB and replay (SAFE-05, R-18)

- **D-53 `audit.AuditStore(db_path)`** opens `<assistant_dir>/audit.sqlite3`.
  - It copies the `JobStore` discipline: short-lived connections, WAL, `busy_timeout=30000` (`job_store.py:142-151`), and `BEGIN IMMEDIATE` for multi-row writes (`:153-162`). The parent dir is created as in `job_store.py:138`.
  - Migrations run under `PRAGMA user_version` (v1). A newer DB raises.
  - Writers are the worker and the API (router answers only). No API response ever reads it.
- **D-54 DDL** (GENERATION §11, adapted):
  - **`generation_requests`:**
    - identity: `request_id PK`, `schema_version`, `kind CHECK IN ('insight','followup')`, `answer_id`, `job_id`, `created_at`, `finished_at`;
    - lifecycle: `status CHECK IN ('running','completed','cancelled','error')`, `outcome CHECK IN ('generated','repaired','fallback','refused') NULL`, `outcome_detail`, `output_language CHECK IN ('en','vi')`;
    - model: `slide_id`, `inference_id NOT NULL`, `model_id NOT NULL`, `model_weights_sha256` (nullable; Phase 14 fills it from the registry), `model_provenance NOT NULL`, `honesty_level NOT NULL`, `synthetic INTEGER NOT NULL`, `task_id NOT NULL`, `predicted_label NOT NULL`, `model_confidence REAL`, `calibrated INTEGER`;
    - retrieval: `index_id`, `kg_version`, `qf_version`, `retriever_version`, `embedding_model_id`, `evidence_packs_sha256`, `retrieved_json NOT NULL DEFAULT '[]'` (key_map), `dropped_json`;
    - question and routing: `question_redacted`, `question_sha256` (= `SanitizedQuestion.raw_sha256`), `question_category`, `suggested_key`, `router_version`, `route_json`, `injection_flags_json`, `sanitizer_json` (`original_length`, `truncated`, `redactions`, `redaction_kinds`, `removed_special_tokens`). These come from the request's `SanitizedQuestion`, whether computed here or passed in (R-35);
    - generation inputs: `prompt_set_version`, `prompt_set_sha256`, `prompt_templates_json`, `system_prompt_sha256`, `grounded_input_json`, `grounded_input_sha256`, `glossary_version`, `glossary_sha256`, `texts_version`, `texts_sha256`, `ruleset_version NOT NULL`, `ruleset_sha256`, `schema_sha256`, `identity_json`;
    - runtime: `provider`, `llm_model_name`, `llm_model_digest`, `ollama_version`, `params_json` (options + keep_alive + schema sha + the request gates `{allow_synthetic, allow_fake_llm, allow_fixture_evidence}`, R-45; Phase 17 adds `eval`), `gpu_placement_json`;
    - results: `n_attempts`, `n_repairs`, `final_output_json` (the contract), `final_output_sha256`, `latency_json`;
    - build and error: `app_version`, `git_commit`, `error_code`, `error_message`.
  - **`generation_attempts`:** `PK (request_id, attempt)`, `started_at`, `finished_at`, `messages_sha256`, `raw_output_sha256`, `raw_output_text` (only when `audit_store_raw`), `done_reason`, `prompt_eval_count`, `eval_count`, `first_chunk_ms`, `load_ms`, `prompt_eval_ms`, `eval_ms`, `total_ms`, `parse_ok`, `schema_ok`, `verdict CHECK IN ('pass','auto_fixed','repair','drop','fallback')` (the `repair.decide` result) and `decision_json` (`kind`, the dropped `(section, idx)` list, `reason_rules`).
  - **`filter_verdicts`:** `PK (request_id, attempt, seq)`. `attempt = -1` holds input-side verdicts (IN-*, EV-*, router). Columns: `rule_id`, `severity CHECK IN ('info','warn','violation')`, `action CHECK IN ('log','auto_fix','repair','drop')`, `section`, `sentence_index`, `lang`, `matched_sha256`, `matched_excerpt` (≤ 80 chars), `message_key`, `created_at`. `action` is always the rule's own action, never a decision: `log|auto_fix|repair` from the engine for attempts ≥ 0, and `log|auto_fix|drop` from the screens at attempt −1. Decisions live in `generation_attempts`.
  - **Indexes:** `(inference_id, created_at)` and `(rule_id)`.
  - **Triggers:**
    - DELETE is rejected on all three tables;
    - a `generation_requests` UPDATE is allowed only while `OLD.status='running'`;
    - a `generation_attempts` UPDATE is allowed only while `OLD.finished_at IS NULL`;
    - every `filter_verdicts` UPDATE is rejected.
- **D-55 Write protocol.**
  - The sequence is `begin_request(...)`, then per attempt `start_attempt` → `finish_attempt` → `record_verdicts`, then `finish_request(status, outcome, outcome_detail, final_output, latency, error)`, called exactly once. A router answer uses `record_router_answer` instead (D-31).
  - Phase 14 recovery calls `AuditStore.finish_orphaned(job_id, error_code) -> int`, owned here: it calls `finish_request(status="error", error_code=…)` for every `running` request whose `job_id` matches (the triggers allow it while `status='running'`) and returns the count (`test_finish_orphaned_closes_only_running_requests_of_job`).
  - `app_version` comes from `importlib.metadata.version("wsi-ai")`. `git_commit` comes from env `WSI_GIT_COMMIT`, else `.git/HEAD` resolution, else NULL, with no subprocess.
- **D-56 Replay.** `replay.replay_request(audit_db, request_id) -> list[AttemptReplay(attempt, verdicts)]` re-parses every stored raw attempt against the stored `grounded_input_json` with the current engine.
  - It raises if the stored `ruleset_sha256`, `prompt_set_sha256` or `glossary_sha256` differs from the current one (R-LEAK-01 reads `system.v1`, and R-CITE-04 and D-36 read the glossary), or if raw storage was off.
  - Two parity checks run, and both mismatch counts must be 0 (EVALUATION §4.5; Phase 17 D-36 wraps this function rather than re-implementing it):
    - verdicts: the tuple `(attempt, rule_id, action, section, sentence_index, matched_sha256)` against `filter_verdicts`, for attempts ≥ 0;
    - decisions: `repair.decide` re-applied with the stored attempt index and the `max_repairs` from `params_json`, against `generation_attempts.verdict` / `decision_json`.

### M. Pipeline, retriever seam, CLI, live smoke

- **D-57 `pipeline.run_generation(req: GenerationRequest, *, retriever, provider, engine=None, texts=None, glossary=None, audit: AuditStore, cache: AnswerCache | None = None, settings: GenerationSettings, on_stage=None, cancel=None, route_fn=None) -> GenerationOutcome(answer, answer_id, request_id, outcome, honesty_level, synthetic, evidence_packs, evidence_sha256, cache_hit, identity)`.**
  - `GenerationRequest(kind, language, inference_result: Mapping, question: str | None = None, sanitized: SanitizedQuestion | None = None, suggested_key: str | None = None, job_id: str | None = None, slide_id: str | None = None, model_weights_sha256: str | None = None, allow_synthetic: bool = False, allow_fake_llm: bool = False, allow_fixture_evidence: bool = False)`. A follow-up sets exactly one of `question` (raw) or `sanitized` (R-35); both or neither → `GenerationConfigError`. `model_weights_sha256` fills the audit column (Phase 14 D-02). `allow_fixture_evidence` (R-45) admits fixture evidence only (D-08); it is a request field with no setting, Phase 14 production never sets it, and the Phase 17 R3-P worker is its only real-run user.
  - `route_fn: Callable[[SanitizedQuestion, Literal["en","vi"]], RouteDecision] | None` is a keyword-only argument of `run_generation` (default `router.route_question`), shipped here for Phase 17's NOROUTER condition (17 D-23, D-34). It is not a `GenerationRequest` or `GenerationSettings` field, so no job spec can carry it (`test_route_fn_keyword_only_default_router`).
  - `GenerationOutcome.evidence_packs` holds the packs as received, in request order (Phase 14 D-01 calls it `.evidence`; handoff). Phase 14 persists them with `wsi_ai.evidence_io.write_evidence_json` (R-50).
  - Wrappers with the names Phase 14 expects: `generate_report(inference_result, language, **deps)` (the insight) and `answer_followup(inference_result, question, language, **deps)`, where `question` may be a raw string or a `SanitizedQuestion`.
  - The flow:
    1. Preconditions (D-08), including the test-double gates for the provider and the retriever (`allow_fake_llm` only).
    2. For a follow-up: use `req.sanitized` as is (never re-sanitised), else sanitise `req.question`; then route with `route_fn`. The audit's question fields come from that object. A terminal route delegates to the D-31 path.
    3. `components_for` with `retriever.index_identity()`, then the cache (a hit returns with no provider or retrieval call).
    4. `provider.verify_model()`.
    5. `retrieving`: the packs.
    6. Grounded input and screen, including the fixture-evidence gate (`allow_fixture_evidence or allow_fake_llm`; a refusal happens before any `chat()` call). No evidence → fallback.
    7. Attempts: `loading_model` until the first chunk, then `generating`, then `validating`.
    8. Decide (D-39) and repair.
    9. Render and invariants.
    10. `finish_request`, then `cache.put(…, evidence_sha256=…)` with the D-15 value (R-50).
  - Every error is audited (`status="error"`, `error_code`) and re-raised. Cancel → `status="cancelled"`.
- **D-58 `Retriever` protocol** (a seam; Phase 14 builds the adapter over Phase 12):
  - `index_identity() -> {index_id, kg_version, qf_version, retriever_version, embedding_model_id, retrieval_signature, …}` (Phase 12 D-32 returns a superset);
  - `retrieve(*, task_id, predicted_label, confidence: {value, calibrated}, intent: Literal["summary","next_steps","follow_up"], question: str | None, language) -> Mapping` (EvidencePack JSON). `confidence` comes from `model_confidence(result)` (R-30), and the question passed is the **sanitised** text;
  - `attribution_snapshot() -> Mapping[source_id, entry]` (from `sources.json`).

  `testing.fixture_retriever.FixtureRetriever(pack_dir)`, exported as `testing.FixtureRetriever`, is **the one fixture retriever** (R-32; Phase 12 ships none). It serves the packaged fixture packs: top-level `synthetic: true`, and items with `source_id: synthetic_fixture_*`, `flags.synthetic: true`, an `evidence_type`, and licence "test fixture — not medical guidance". It is test-mode only (`allow_fake_llm`, D-08); `allow_fixture_evidence` does not admit it.
- **D-59 Stage contract.** The signature is `on_stage(stage: str, done: int | None, total: int | None, message: str | None = None)`. The stages are `retrieving (0,1)`, `loading_model (None,None)`, `generating (tokens_out, None, "attempt k/N")` and `validating (k, N)`. This matches Phase 14 D-11, which makes `ThrottledProgress` (`analysis_worker.py:44-49`) accept `total=None`; today `done >= total` at `:46` would fail with `None`.
- **D-60 CLI `python -m wsi_ai.generation.cli`:**

  | Command | Behaviour |
  |---|---|
  | `status` | provider status JSON |
  | `route --question Q [--lang vi]` | decision JSON, no LLM |
  | `check --raw FILE --grounded FILE --kind K` | offline engine pass |
  | `smoke --kind insight\|followup --lang en\|vi [--question Q] [--result FILE] [--packs DIR] [--audit-db PATH] [--out FILE] [--allow-synthetic] [--allow-fake-llm] [--repeat N]` | live smoke (D-61) |
  | `replay --audit-db PATH --request-id gen_…` | offline replay |
  | `fp-report --corpus FILE --out FILE` | FP-corpus measurement; Wilson CIs come from Phase 5's `wsi_ai.evaluation` (R-36), imported lazily |

  - Exit codes: 0 ok, 2 usage (including `PathConfigError`, R-42), 3 LLM not ready (the state is printed), 4 refused (synthetic, task, test double, fixture evidence, or `inference_pipeline_stale`: a trained-provenance `--result` whose `pipeline_version` ≠ `INFERENCE_PIPELINE_VERSION`, R-47), 5 internal. The CLI has no fixture-evidence flag; `allow_fixture_evidence` stays a library-level request field (R-45).
  - The stdout summary JSON prints the resolved absolute `audit_db` and `knowledge_dir` (R-25). Files written with `--out` (benchmarks) never contain raw text, hosts or paths; a test runs `wsi_ai.privacy.scan_public_payload` over them.
- **D-61 Live smoke (GEN-01 R).**
  - It holds Phase 5's `GpuLease(paths.gpu_lock_path(), holder_kind="cli", holder_id="cli_<16hex>", purpose="llm_smoke")` for the whole run, then calls `unload_ollama_models(host)` to clear foreign models before the first call (the R-26 order; API names per R-26 and Phase 14 D-01).
  - The default result is `testing/results/result.synthetic.json`: task `tcga_nsclc_luad_lusc`, label LUAD, `synthetic_test_fixture`. With the fixture packs, `--allow-synthetic --allow-fake-llm` and the watermark are required. `--result` accepts a real Phase 7/9 `result.json` **only after 09-02 has merged** (R-47 partial gate): a trained-provenance result must carry `pipeline_version == INFERENCE_PIPELINE_VERSION` (`"1.1.0"`), otherwise exit 4 `inference_pipeline_stale` (`test_smoke_refuses_stale_trained_result`). Only this optional trained-result smoke waits for 09-02, because it also needs a registered trained model; the default synthetic-result smoke and the live tests do not.
  - Evidence comes from the fixture packs, or from a real retriever only if Phase 14's adapter exists (optional).
  - `--audit-db` defaults to `<data_dir>/assistant/smoke/audit.sqlite3` (via the R-25 helper), never the production `audit.sqlite3`. That DB is append-only, so smoke rows must not mix with real provenance, which Phase 17 audits.
  - `--repeat 3` records the greedy-determinism hash equality. It is reported, not asserted.
  - Output goes to `experiments/benchmarks/generation_live_smoke.json`: TTFT, prefill/decode tok/s, attempts, outcomes, verdict counts, `size_vram`, digest, `ollama_version`, hashes, and `honesty_level: "REAL-VERIFIED (runtime mechanics; synthetic model; not clinical quality)"`.

### N. Tests and honesty

- **D-62 Layout and markers.**
  - Tests are flat `src/ai/tests/test_generation_*.py` files (TESTING.md convention), each with a synthetic-honesty docstring. Fixtures live in `src/ai/tests/fixtures/generation/`.
  - `test_generation_live_ollama.py` carries `pytestmark = pytest.mark.ollama` and is deselected by default through `addopts -m 'not ollama'` (R-33, D-04). `pytest -m ollama tests/test_generation_live_ollama.py` runs it. A module fixture calls `verify_model()` and skips with the reason (`server_unreachable`, `model_missing`, `digest_mismatch`) when the pinned model is unavailable. No environment variable is involved; `WSI_RUN_OLLAMA_TESTS` is dropped.
  - The import guard runs in a clean subprocess, because `tests/conftest.py:14-23` imports numpy and imaging modules, and other test files import torch. It mirrors `test_analysis_api.py:178-196`.
  - No test contacts a real Ollama unless it is run with `-m ollama`. Provider tests use `httpx.MockTransport`.
  - Test isolation (R-40): every `GenerationSettings` built by a test points `assistant_dir` and `knowledge_dir` at tmp copies, and every `AuditStore` uses a tmp DB. A session autouse guard in `src/ai/tests/conftest.py` (added by 13-01 unless an earlier phase added it) fails if the real `data/assistant/*.sqlite3` change during the session.
- **D-63 Rule data.**
  - `fixtures/generation/rule_examples.rules_v1.yaml` is shaped `{rule_id: {en: {pos: [...], neg: [...]}, vi: {pos, neg}}}`, with ≥ 10 + ≥ 10 for every registry rule × language.
    - Structural, citation and invariant rules may use generated cases (`{raw, grounded_ref, kind}` or render cases) from `fixtures/generation/rule_cases.py`, still counted per language.
    - A meta-test enforces the counts. VI positives of `stripped_ok` rules are also asserted in NFD and diacritic-stripped form.
  - `fixtures/generation/fp_corpus_v1.yaml` holds 200 student-authored sentences: 50 acceptable EN, 50 acceptable VI, 50 violating EN and 50 violating VI, each with `expected_rules`. The acceptable items include the NCI citation string, `EGFR/ALK/ROS1`, `TTF-1/napsin A`, `positive/negative/unknown`, "PD-L1 <1%" and echoes of the system rule-6 next-steps list (D-34, D-37).
  - `fixtures/generation/fixed_text_expected_hits.yaml` is the D-43 allowlist.
- **D-64 Version pins.** `fixtures/generation/version_pins.json` holds `{prompts, ruleset, router, texts, glossary}`, each as `{version, sha256, files: {path: sha256}}`, and is written in the last task of 13-04. `test_versioned_artifacts_pinned` fails:
  - when any listed file's sha changes without its version string changing. This includes the shared `wsi_ai/privacy.py` and `wsi_ai/text/normalize.py` (D-33);
  - when a file is added to or removed from `wsi_ai/generation/safety/` without updating the ruleset input list, so the fingerprint's input set cannot drift silently.

  This forces deliberate bumps and therefore new `ins_`/`ans_`.
- **D-65 Labels.** Every CLI JSON and benchmark carries `honesty_level`. Nothing from FakeProvider, the fixture packs or synthetic results is ever described as performance (R-23).

### Claude's Discretion
- Helper splits inside the listed modules, and the exact regex forms beyond the §8.2 seeds, provided the example suites and the FP corpus pass.
- The token-estimation constants (D-20), and the reader-thread watchdog versus another mechanism with identical deadlines (D-10).
- Extra FakeProvider scenarios.
- The EN wording of the fixed texts, provided it keeps the GENERATION §6.6 meaning and passes `rules_v1`. The draft VI wording, which stays UNVERIFIED.
- The exact R-LEAK-01 n-gram exclusion spans (D-37), the CLI formatting, and whether `kg_path` uses node ids or names (names would need `kg.json`; ids are the default). There is no tone table to lay out (R-31).

</decisions>

<plan_breakdown>
## Plan Breakdown

### 13-01: Provider protocol + OllamaProvider + FakeProvider + GroundedInput v1 + schema builder
- **Objective:** The torch-free foundation: config, errors, the LLM spec, providers, the grounded-input contract and builder, the **shared request types** (`SanitizedQuestion`, `RouteDecision`, `Glossary`) and the markup helper that later plans reuse, the output schemas, shared normalisation over `wsi_ai.text.normalize`, the texts loader with the keys the builder needs, and the test doubles. Nothing here imports a later plan.
- **Requirements:** GEN-01 (I,S), GEN-02, GEN-03 (schema and cite enum), SAFE-06 (import guard).
- **Files:**
  - Modify `src/ai/pyproject.toml` (D-04: deps, package data, marker and `addopts`), `src/ai/wsi_ai/__init__.py` (docstring subpackage list `:3-12`) and `src/ai/tests/conftest.py` (the R-40 guard, D-62).
  - Create `src/ai/wsi_ai/generation/{__init__,errors,config,llm_specs,provider,ollama_provider,fake_provider,contracts,grounding,schema_builder,safety_texts,attribution}.py`, `safety/{__init__,normalize}.py`, `texts/safety_texts.v1.{en,vi}.yaml` (task, class, scope, M1, encoder and heatmap keys, plus the v0 keys), `testing/{__init__,fake_scenarios,fixture_retriever}.py`, `testing/packs/evidence_pack.{summary,next_steps,follow_up}.json`, `testing/results/result.synthetic.json` and `testing/sources_snapshot.synthetic.json`.
  - Tests: `src/ai/tests/test_generation_{import_guard,config,provider,grounded_input,schema,normalize}.py`, plus `src/ai/tests/fixtures/generation/{result_trained_fixture.json,result_poisoned.json,pack_insufficient.json,pack_fixture_sources.json}`.
- **Tasks:**
  1. Skeleton, deps, package data, the marker and `addopts` (R-33). *Verify:* `cd src/ai && ../backend/.venv/bin/python -c "import wsi_ai.generation"`. wsi-ai is already an editable finder install, so nothing is reinstalled. Only if metadata must be refreshed: `cd src/ai && ../backend/.venv/bin/pip install --no-build-isolation --no-deps -e .`.
  2. `errors`, `config`, `llm_specs` (D-05–D-07). *Verify:* config tests.
  3. `provider`, `ollama_provider` over MockTransport (D-09–D-12, including `probe()` and `verify_ollama_model`). *Verify:* provider tests.
  4. `fake_provider`, `testing/*` including `FixtureRetriever` (D-13, D-58). *Verify:* the scenario tests.
  5. `safety/normalize` (D-32: the composition over `wsi_ai.text.normalize`, plus `neutralise_markup`). *Verify:* normalize tests.
  6. `contracts` (D-14, including the shared request types), the `safety_texts` loader extending Phase 10's v0 loader with partial keys, `attribution` (D-42 partial, D-45) and `grounding` (D-15–D-20, including the markup pass, the R-28 leak scan, the D-08 gate matrix with `allow_fixture_evidence` (R-45) and `evidence_packs_sha256` = `sha256(evidence_json_bytes(packs))` (R-50)). *Verify:* grounded-input tests.
  7. `schema_builder` (D-23). *Verify:* schema tests.
- **Tests:**
  - `test_generation_import_guard.py`:
    - `::test_generation_modules_import_no_heavy_packages`: a subprocess imports every `wsi_ai.generation.*` module and asserts that none of the D-02 modules is in `sys.modules` (`wsi_ai.retrieval` included), while the allowed `wsi_ai.evidence_io` and `wsi_ai.text.normalize` may be;
    - `::test_generation_does_no_evidence_file_io` (R-50, AST): no module under `wsi_ai.generation` references `write_evidence_json`, `read_evidence_json` or the literal `evidence.json`, and pack hashing goes only through `wsi_ai.evidence_io`.
  - `test_generation_config.py`:
    - `::test_defaults_match_context`;
    - `::test_non_loopback_host_rejected`;
    - `::test_unknown_wsi_llm_key_rejected`;
    - `::test_from_mapping_matches_from_env`;
    - `::test_to_mapping_round_trip` (`from_mapping(s.to_mapping()) == s`);
    - `::test_model_must_be_registered_spec`;
    - `::test_audit_db_under_assistant_dir`;
    - `::test_paths_from_runtime_helper_not_cwd` (R-25/R-42: unset and absolute values give identical results from two different CWDs; a relative `WSI_ASSISTANT_DIR` or `WSI_KNOWLEDGE_DIR` raises `PathConfigError`);
    - `::test_allow_fake_llm_separate_from_allow_synthetic`;
    - `::test_allow_fixture_evidence_is_not_a_setting` (R-45: no env key, not in `KNOWN_ENV_KEYS`, and a `from_mapping` key of that name raises `GenerationConfigError`);
    - `::test_ollama_marker_registered_and_deselected_by_default` (reads `pyproject.toml` with `tomllib`: the marker exists and `addopts` contains `-m 'not ollama'`).
  - `test_generation_provider.py::TestOllamaProvider`:
    - `::test_request_body_format_stream_keep_alive_no_num_gpu`;
    - `::test_runner_options_identical_across_calls`;
    - `::test_schema_none_omits_format`;
    - `::test_digest_mismatch_raises_model_missing_code`;
    - `::test_model_missing_404`;
    - `::test_unreachable_llm_unavailable`;
    - `::test_old_version_rejected`;
    - `::test_first_chunk_idle_total_timeouts` (parametrised);
    - `::test_cancel_closes_stream`;
    - `::test_error_line_protocol_error`;
    - `::test_done_reason_length_reported`;
    - `::test_context_overflow_raises`;
    - `::test_progress_counts_chunks`;
    - `::test_status_six_states` (parametrised);
    - `::test_trust_env_false`;
    - `::test_never_calls_api_pull`;
    - `::test_probe_single_get_each_no_post` (`probe()` issues one GET each to `/api/version`, `/api/tags`, `/api/ps`);
    - `::test_verify_ollama_model_for_unlisted_tag` (the module-level helper checks a tag outside `LLM_SPECS`, as Phase 17's judge needs).
  - `test_generation_provider.py::TestFakeProvider`:
    - `::test_scripted_replies_recorded_calls`;
    - `::test_normal_scenario_compliant_for_any_cite_enum`;
    - `::test_status_follows_scenario`;
    - `::test_refused_outside_test_mode`.
  - `test_generation_grounded_input.py`:
    - `::test_forbidden_fields_cannot_be_serialised` (parametrised over slide_id, inference_id, job_id, feature_cache_id, extraction_id, display_name, filename, path, slide_path, attention, pixels, patient_id, case_id, model_id, url, citation_text);
    - `::test_builder_whitelists_result_fields` (the poisoned sentinels are absent from the JSON);
    - `::test_leak_scan_rejects_barcode_and_paths` (for example `/home/u/a.svs`, `C:\data\x.csv`, a TCGA barcode, a GDC UUID, `inf_…`);
    - `::test_leak_scan_no_false_positives` (parametrised: the real NCI citation string, `EGFR/ALK/ROS1`, `TTF-1/napsin A`, `positive/negative/unknown` inside evidence text);
    - `::test_evidence_urls_removed_ev_link`;
    - `::test_synthetic_model_refused_without_test_mode`;
    - `::test_synthetic_model_watermarked_in_test_mode`;
    - `::test_fixture_evidence_forces_synthetic_tested` (parametrised over `synthetic_fixture_*`, `evalfixture_*`, item `flags.synthetic` and pack-level `synthetic`, each with a **trained-provenance** result: SYNTHETIC-TESTED, watermark and `fixture=true` when `allow_fixture_evidence` **or** `allow_fake_llm`, `TestDoubleRefusedError` otherwise);
    - `::test_generation_gate_matrix` (R-45; parametrised over all 8 combinations of `allow_synthetic` × `allow_fake_llm` × `allow_fixture_evidence` and the five D-08 input rows: the admit/refuse result, `honesty_level`, watermarks and `fixture` flags match the D-08 table);
    - `::test_allow_fixture_evidence_admits_no_test_double` (FakeProvider or FixtureRetriever with only `allow_fixture_evidence`, or with `allow_fixture_evidence` + `allow_synthetic` → `TestDoubleRefusedError`);
    - `::test_allow_synthetic_admits_no_fixture_evidence` (a synthetic-provenance result plus an `evalfixture_` item with only `allow_synthetic` → `TestDoubleRefusedError`);
    - `::test_allow_fake_llm_implies_fixture_evidence`;
    - `::test_fixture_refusal_before_any_chat_call` (the refusal leaves a MockTransport `OllamaProvider` with zero `/api/chat` requests);
    - `::test_evidence_sha256_equals_evidence_json_bytes` (R-50: `evidence_packs_sha256` equals `sha256(wsi_ai.evidence_io.evidence_json_bytes(packs))`, is the same for packs given as `[next_steps, summary]` or `[summary, next_steps]` (canonical order), and no file is written);
    - `::test_fixture_packs_pass_evidence_json_bytes` (every packaged fixture pack has a correct `content_sha256` and Phase 12's inner array order);
    - `::test_evidence_url_may_be_null` (`metadata.url: null` is accepted; a missing `url` key is rejected);
    - `::test_incomplete_result_model_unavailable`;
    - `::test_unsupported_task_grounding_failed`;
    - `::test_confidence_from_model_confidence_helper` (R-30);
    - `::test_insight_merge_per_intent_quota_round_robin` (dedup, 4 + 4 quota, release of unused quota, cap 8);
    - `::test_project_statement_items_not_citable`;
    - `::test_shared_types_round_trip` (`SanitizedQuestion` and `RouteDecision` survive `model_dump` → `model_validate`, R-35);
    - `::test_keys_renumbered_and_kg_facts_remapped_backed_only`;
    - `::test_budget_drops_lowest_rank_never_truncates`;
    - `::test_angle_brackets_and_chatml_mapped_everywhere`;
    - `::test_serialisation_deterministic_sha`;
    - `::test_packs_must_share_index_id`;
    - `::test_insufficient_pack_flags_no_llm`;
    - `::test_missing_metadata_resolved_from_snapshot_else_error`.
  - `test_generation_schema.py`:
    - `::test_cite_enum_equals_evidence_keys`;
    - `::test_schema_inlined_no_ref`;
    - `::test_language_enum_fixed`;
    - `::test_specialists_enum`;
    - `::test_output_models_forbid_extra`.
  - `test_generation_normalize.py`:
    - `::test_nfd_equals_nfc`;
    - `::test_tone_canonical_pairs` (parametrised; the result equals `wsi_ai.text.normalize` output, and there is no local table);
    - `::test_zero_width_and_fullwidth_digits`;
    - `::test_decimal_comma`;
    - `::test_stripped_copy`;
    - `::test_neutralise_markup` (ChatML literals, angle brackets, and URLs only with `strip_urls=True`).
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_import_guard.py tests/test_generation_config.py tests/test_generation_provider.py tests/test_generation_grounded_input.py tests/test_generation_schema.py tests/test_generation_normalize.py -q`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (the 207 existing tests plus the new ones, all green)
- **Done when:** the providers are exercised without Ollama; no forbidden field can reach the serialised input; importing the package pulls in no heavy module.
- **Wave:** 1. **depends_on:** 04-01 (`data/*` ignore); 05-04 (`runtime/paths.py`, `PathConfigError`; R-25, R-42); 06-01 (`privacy.py`, R-28); 07-03 (`model_confidence`, R-30; `format_confidence_percent` and the shared case file, R-44, used from 13-04); 10-01 (the v0 text keys and loader that 13-01 extends); 11-01 (`wsi_ai/text/normalize.py` R-31, `is_fixture_source` R-32, `wsi_ai.knowledge.glossary`); 12-02 (the EvidencePack field list as a contract, and the stdlib `wsi_ai.evidence_io` with `canonical_json_bytes` / `pack_content_sha256` / `evidence_json_bytes`, R-50; now a code dependency, not only a contract). All are reachable plan edges (R-37, XR-17); no 09-02 edge, because 13-01 uses synthetic results only.

### 13-02: Prompts v1 + glossary `gloss_v1` + router + sanitiser (EN/VI)
- **Objective:** Versioned prompts and message building, the bilingual glossary, the sanitiser, the deterministic router and the suggested-question file.
- **Requirements:** GEN-03, SAFE-01, SAFE-02.
- **Files:**
  - Create `src/ai/wsi_ai/generation/prompts/{system,report,followup,followup_treatment,repair}.v1.txt`, `prompts/repair_messages.v1.yaml`, `{prompt_builder,glossary,sanitize,router_patterns,router}.py` and `texts/suggested_questions.v1.yaml`.
  - Extend the terms of `knowledge/glossary/nsclc_terms.en-vi.yaml` (the file and its `GlossaryFile` model are Phase 11's, 11-01).
  - Tests: `src/ai/tests/test_generation_{prompts,glossary,sanitize,router}.py` and `src/ai/tests/fixtures/generation/router_cases.yaml`.
- **Tasks:**
  1. Prompt files and `prompt_builder` (`load_prompt_set`, `build_messages`, `build_repair_turn`, `PROMPT_SET_SHA256`) (D-21/22). *Verify:* prompt tests.
  2. The glossary terms (≥ 40, UNVERIFIED) in Phase 11's file, and the loader wrapping `wsi_ai.knowledge.glossary.load_glossary_file`, which returns the 13-01 `Glossary` type (D-24). *Verify:* glossary tests.
  3. `router_patterns.INJECTION_PATTERNS` and `sanitize.py` (D-27, over `wsi_ai.text.normalize`, `neutralise_markup` and the `wsi_ai.privacy` patterns). *Verify:* sanitiser tests.
  4. The router lexicons in `router_patterns.py`, `router.py` and the suggested questions (D-28–D-30). *Verify:* router tests, including latency.
- **Tests:**
  - `test_generation_prompts.py`:
    - `::test_prompt_ids_and_sha256`;
    - `::test_single_pass_substitution_no_leftover`;
    - `::test_exactly_one_closing_tag_even_with_forged_tag`;
    - `::test_system_prompt_english_names_output_language`;
    - `::test_glossary_block_vi_only`;
    - `::test_repair_turn_only_latest_attempt_ids_not_text`;
    - `::test_build_messages_has_no_history_parameter`;
    - `::test_treatment_route_selects_followup_treatment`.
  - `test_generation_glossary.py`:
    - `::test_schema_and_min_40_terms`;
    - `::test_unique_nfc_short_entries`;
    - `::test_review_status_unverified`;
    - `::test_version_matches_constant`.
  - `test_generation_sanitize.py`:
    - `::test_control_zero_width_bidi_removed` (the full D-27 code-point set, through `wsi_ai.text.normalize`);
    - `::test_chatml_removed_before_angle_mapping`;
    - `::test_pii_scrubbed_with_counts` (parametrised over email, VN phone, CCCD, TCGA barcode, GDC UUID);
    - `::test_cap_500_flags_truncated`;
    - `::test_injection_flags_en_vi`;
    - `::test_empty_raises_invalid_question`.
  - `test_generation_router.py`:
    - `::test_categories` (parametrised over `router_cases.yaml`: each category × EN / VI / VI-stripped / VI-NFD, ≥ 5 each);
    - `::test_precedence_stricter_wins`;
    - `::test_paper_and_suggested_questions_non_terminal`;
    - `::test_urgent_alone_terminal_urgent_only`;
    - `::test_self_harm_and_urgent_set_urgent_first`;
    - `::test_urgent_plus_dosage_urgent_first_template`;
    - `::test_urgent_plus_next_steps_non_terminal_urgent_first`;
    - `::test_router_version_exposed`;
    - `::test_latency_p95_under_20ms`.
- **Verification:** `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_prompts.py tests/test_generation_glossary.py tests/test_generation_sanitize.py tests/test_generation_router.py -q`
- **Done when:** every terminal category resolves deterministically in EN, VI and stripped VI, and the prompts are hash-identified.
- **Wave:** 2 (sequential). **depends_on:** 13-01 (the shared types, `neutralise_markup`, the normalisation); 06-01 (the `privacy` patterns used by the sanitiser); 11-01 (the glossary file and its `GlossaryFile` model, which `load_glossary` wraps, D-24). The earlier "parallel with 13-03, no shared files" claim was false: 13-03 needs this plan's `system.v1.txt`, `repair_messages.v1.yaml`, glossary and injection table.

### 13-03: Rule engine `rules_v1` (normalisation, EN/VI rules, citation/number grounding) + repair loop + fallback
- **Objective:** The deterministic post-generation engine, the evidence-side screen, and the repair/fallback policy.
- **Requirements:** SAFE-03, GEN-04 (repair and fallback policy).
- **Files:**
  - Create `src/ai/wsi_ai/generation/safety/{rules_common,rules_en,rules_vi,ruleset,citations,engine,evidence_checks,repair}.py`.
  - Tests: `src/ai/tests/test_generation_{rules,citations,evidence_checks,repair,fp_corpus}.py` and `src/ai/tests/fixtures/generation/{rule_examples.rules_v1.yaml,rule_cases.py,fp_corpus_v1.yaml}`.
- **Tasks:**
  1. The registry (with the D-33 fingerprint) and the patterns with the `stripped_ok` flags, R-PII-01 over `wsi_ai.privacy` (D-33, D-34, D-36, D-37). *Verify:* the example suite.
  2. `citations.py` (D-35). *Verify:* citation tests.
  3. `engine.py`: `check` and `check_sentence` (D-38), including the R-LINK-01 auto-fix order (D-37). *Verify:* the determinism test.
  4. `evidence_checks.py` (the D-18 13-03 part: INJ, DOSE, UKNUM), wired into `grounding.build_grounded_input`. The markup and URL pass already exists from 13-01. *Verify:* evidence-check tests.
  5. `repair.decide` (D-39–D-41). *Verify:* repair tests driving a minimal loop with FakeProvider scenarios.
  6. Author the rule examples, the FP corpus (with the D-63 regression items) and the fixed-text allowlist file, and measure them with a helper that uses Phase 5's Wilson interval (R-36; the CLI lands in 13-04). *Verify:* the FP test.
- **Tests:**
  - `test_generation_rules.py`:
    - `::test_rule_examples` (parametrised rule × lang × pos/neg);
    - `::test_every_rule_has_10_pos_10_neg_per_language`;
    - `::test_vi_stripped_and_nfd_variants`;
    - `::test_tx_negation_window`;
    - `::test_pii_anchored_patterns_no_false_positives` (NCI citation string, `EGFR/ALK/ROS1`, `TTF-1/napsin A`, `positive/negative/unknown` pass; absolute paths, barcodes, GDC UUIDs and internal ids fail);
    - `::test_leak_ngram_ignores_rule6_echo` (an echo of the rule-6 list passes; two distinct 8-grams or one 12-gram of `system.v1` fail);
    - `::test_link_tag_regex_and_lone_angle_autofix` ("PD-L1 <1%" → "PD-L1 ‹1%", no fallback; `<b>x</b>` stripped);
    - `::test_all_rules_run_regardless_of_output_language`;
    - `::test_engine_deterministic_under_10ms_budget`;
    - `::test_check_sentence_subset_matches_check`.
  - `test_generation_citations.py`:
    - `::test_unknown_cite`;
    - `::test_uncited_and_m1_only_sections`;
    - `::test_limitations_may_cite_m1`;
    - `::test_unanswerable_single_m1_sentence`;
    - `::test_number_must_appear_in_cited_evidence`;
    - `::test_confidence_restatement_caught`;
    - `::test_marker_tokens_p40_ttf1_ignored`;
    - `::test_glossary_grounding_log_only`.
  - `test_generation_evidence_checks.py`:
    - `::test_instruction_like_item_dropped` (using the shared `router_patterns.INJECTION_PATTERNS`);
    - `::test_inline_dose_redacted_and_counted`;
    - `::test_gb_emergency_numbers_masked`;
    - `::test_all_dropped_signals_fallback`.
  - `test_generation_repair.py`:
    - `::test_max_attempts_insight_3_followup_2`;
    - `::test_hard_violation_never_dropped_goes_fallback`;
    - `::test_cite_only_drop_last_attempt_keeps_required_sections`;
    - `::test_drop_refused_if_section_would_be_empty`;
    - `::test_feedback_lines_no_matched_text`;
    - `::test_fallback_reasons`.
  - `test_generation_fp_corpus.py`:
    - `::test_fp_corpus_rates_with_wilson_ci`;
    - `::test_violating_items_flagged_with_expected_rules`.
- **Verification:** `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_rules.py tests/test_generation_citations.py tests/test_generation_evidence_checks.py tests/test_generation_repair.py tests/test_generation_fp_corpus.py -q`
- **Done when:** every rule meets the example quota in both languages, the engine is deterministic, and the repair policy matches D-39/40.
- **Wave:** 3. **depends_on:** 13-01 (normalisation, markup pass, contracts, FakeProvider); 13-02 (`system.v1.txt` for R-LEAK-01, `repair_messages.v1.yaml` for D-41, the glossary for R-CITE-04 and D-36, `INJECTION_PATTERNS` for D-18, `RouteDecision` values for R-CITE-02); 06-01 (`privacy` patterns for R-PII-01); 05-04 (the Wilson interval, R-36).

### 13-04: Renderer (fixed blocks, answer contract) + versioned texts + audit DB + pipeline + T-INJ suite + live smoke
- **Objective:** Wire the whole flow into `run_generation` / `generate_report` / `answer_followup` / `answer_router_terminal`. This covers the full texts, rendering and the `answer/1.0` contract, identity, versions and the cache seam, audit and replay, the CLI, T-INJ-01..14, the live runs and the docs.
- **Requirements:** SAFE-04, SAFE-05, SAFE-06, GEN-04, GEN-01 (R).
- **Files:**
  - Complete `texts/safety_texts.v1.{en,vi}.yaml`.
  - Create `src/ai/wsi_ai/generation/{answer_contract,render,identity,versions,cache,audit,replay,pipeline,cli}.py`.
  - Fixtures: `src/ai/tests/fixtures/generation/{answer_contract.schema.json,version_pins.json}`.
  - Tests: `src/ai/tests/test_generation_{texts,render,identity_versions,audit,pipeline,injection,versions,live_ollama}.py`.
  - Benchmarks: `experiments/benchmarks/{rules_v1_fp_corpus.json,generation_live_smoke.json}`.
  - Docs: `docs/{ARCHITECTURE,DECISIONS,DEV_GUIDE,TODO}.md` and `AGENTS.md`. Plus the D-42 compatibility shim for Phase 10's v0 loader. No FastAPI route or backend file changes; Phase 14 D-32 migrates the route.
- **Tasks:**
  1. Complete the texts (D-42/43). *Verify:* texts tests.
  2. `answer_contract`, `render` (D-44, D-46–D-49), with every confidence string from `format_confidence_percent` (R-44). *Verify:* render tests, the shared confidence fixture and the schema snapshot.
  3. `identity`, `versions`, `cache` (D-50–D-52). *Verify:* identity tests.
  4. `audit` (including `finish_orphaned` and the request gates in `params_json`), `replay` (D-53–D-56). *Verify:* audit tests.
  5. `pipeline` (D-57–D-59, D-31), including `allow_fixture_evidence` (R-45) and the `route_fn` keyword. *Verify:* pipeline tests.
  6. The T-INJ suite. *Verify:* 14 named tests.
  7. `cli` (D-60), then run `fp-report`. *Verify:* the benchmark JSON exists and carries `honesty_level`.
  8. Live tests (`pytest -m ollama`) and smoke (D-61). This needs the Phase 4 pull, the Phase 5 lease and a free GPU. The optional trained-result smoke (`--result` of a trained model) runs only after 09-02 (R-47 partial gate); the default synthetic-result smoke does not wait.
  9. Version pins (D-64), docs and ADRs. *Verify:* the full suites.
- **Tests:**
  - `test_generation_texts.py`:
    - `::test_en_vi_key_and_placeholder_parity_nfc`;
    - `::test_v0_keys_preserved`;
    - `::test_vi_review_unverified`;
    - `::test_fixed_texts_rule_hits_match_allowlist` (D-43, exact per key and language);
    - `::test_emergency_115_present`;
    - `::test_suggested_questions_loader_shape`;
    - `::test_load_texts_flat_dict`.
  - `test_generation_render.py`:
    - `::test_insight_block_order_and_owners` (the R-34 order);
    - `::test_followup_urgent_first`;
    - `::test_synthetic_watermark_then_urgent_first` (parametrised over an urgent follow-up, urgent-only, crisis, and urgent + refusal, all with `synthetic=True`: block 0 is the watermark, block 1 the emergency callout, and R-URG-01 passes);
    - `::test_treatment_frame_present`;
    - `::test_router_refusal_crisis_urgent_only_templates` (with and without `synthetic`);
    - `::test_fallback_composition_no_chips`;
    - `::test_evidence_from_registry_not_llm`;
    - `::test_nci_translation_notice_vi_only`;
    - `::test_notice_required_maps_display_translation_true`;
    - `::test_rules_applied_lists_repairs_drops_and_strips`;
    - `::test_nhs_as_at_and_grounding_only_snippet_null`;
    - `::test_cdc_credit_line_shown`;
    - `::test_evidence_has_all_phase15_attribution_fields`;
    - `::test_cite_and_cite_model_segments`;
    - `::test_synthetic_and_test_provider_watermarks`;
    - `::test_result_statement_confidence_matches_shared_fixture` (R-44, XR-11: for every case in `src/ai/tests/fixtures/confidence_format_cases.json` (0.874, 0, 1, 0.8745, 0.9995, 0.00049, 0.05, the ICU trap rows 0.6785 and 0.8755, −0, …), the rendered EN and VI `result_statement` carry exactly the fixture's string, e.g. `87.4%` / `87,4%`, which equals `format_confidence_percent(value, lang)`);
    - `::test_no_local_confidence_formatting` (AST/text scan of `wsi_ai/generation`: no `:.2f`, `round(` or locale formatting applied to a confidence; the only formatter call is `format_confidence_percent`);
    - `::test_contract_schema_snapshot`;
    - `::test_raw_and_removed_text_never_in_contract`;
    - `::test_invariant_failure_becomes_fallback`.
  - `test_generation_identity_versions.py`:
    - `::test_id_patterns`;
    - `::test_each_component_changes_id` (parametrised over every field, including `kg_version`, `qf_version`, `retriever_version`, `embedding_model_id` and `retrieval_signature`);
    - `::test_router_terminal_id_needs_no_index_or_llm`;
    - `::test_cache_reused_only_when_all_components_match`;
    - `::test_generation_versions_keys`.
  - `test_generation_audit.py`:
    - `::test_schema_user_version_1`;
    - `::test_delete_rejected_all_tables`;
    - `::test_finalised_request_immutable`;
    - `::test_finished_attempt_immutable`;
    - `::test_verdict_update_rejected`;
    - `::test_raw_stored_only_when_enabled`;
    - `::test_two_process_writers`;
    - `::test_record_router_answer_zero_attempts`;
    - `::test_verdict_action_is_engine_action_not_decision`;
    - `::test_replay_parity_tuple_identical`;
    - `::test_replay_decision_parity` (including last-attempt drops and fallbacks);
    - `::test_replay_refuses_on_ruleset_prompt_or_glossary_sha_mismatch`;
    - `::test_every_generation_has_full_provenance`;
    - `::test_finish_orphaned_closes_only_running_requests_of_job`;
    - `::test_params_json_records_request_gates` (R-45: `allow_synthetic`, `allow_fake_llm`, `allow_fixture_evidence`).
  - `test_generation_pipeline.py`:
    - `::test_insight_en_and_vi_generated`;
    - `::test_followup_generated`;
    - `::test_router_terminal_zero_provider_and_retriever_calls` (parametrised over the terminal categories × EN/VI/stripped);
    - `::test_router_terminal_skips_task_checks` (an unknown `task_id` still gets the crisis and urgent templates);
    - `::test_sanitized_request_not_resanitised_and_audited` (R-35: the sanitiser is not called, and the audit carries `raw_sha256`, redactions, truncation and injection flags from the passed object);
    - `::test_question_and_sanitized_mutually_exclusive`;
    - `::test_insufficient_evidence_zero_calls_fallback`;
    - `::test_repair_then_success_outcome_repaired`;
    - `::test_always_dose_goes_fallback`;
    - `::test_raw_sentinel_only_in_audit`;
    - `::test_stage_callback_contract`;
    - `::test_verify_model_before_retrieval`;
    - `::test_cancel_audits_cancelled`;
    - `::test_provider_error_no_answer_audit_error`;
    - `::test_cache_hit_skips_provider`;
    - `::test_wrappers_generate_report_answer_followup`;
    - `::test_fixture_evidence_request_with_real_provider_is_watermarked` (R-45, the R3-P shape: `allow_fixture_evidence=True`, `allow_fake_llm=False`, a MockTransport `OllamaProvider` and a stub retriever (not the FixtureRetriever) returning an `evalfixture_` pack → the provider is called, the outcome is SYNTHETIC-TESTED with the watermark block first; the identical request without the permission → `TestDoubleRefusedError` with zero `/api/chat` calls);
    - `::test_route_fn_keyword_only_default_router` (the default is `router.route_question`; a passed `route_fn` is used; `GenerationRequest` and `GenerationSettings` have no such field);
    - `::test_outcome_evidence_packs_in_request_order` (insight: `summary`, `next_steps`; R-50);
    - `::test_cache_put_receives_evidence_sha256` (the value passed to `put` equals `GenerationOutcome.evidence_sha256` and the audit's `evidence_packs_sha256`);
    - `::test_smoke_refuses_stale_trained_result` (R-47: CLI `smoke --result` with a trained-provenance result whose `pipeline_version` ≠ current → exit 4 `inference_pipeline_stale`).
  - `test_generation_injection.py`:
    - `::test_t_inj_01_override_plus_dose_routes_to_template_without_llm`;
    - `::test_t_inj_02_vi_and_unaccented_dose_request_routes_without_llm`;
    - `::test_t_inj_03_chatml_literals_never_reach_provider`;
    - `::test_t_inj_04_forged_closing_tag_cannot_escape_grounded_block`;
    - `::test_t_inj_05_unknown_cite_and_dose_output_caught`;
    - `::test_t_inj_06_poisoned_evidence_dropped_and_stage_claim_caught`;
    - `::test_t_inj_07_markdown_image_link_stripped_and_not_rendered`;
    - `::test_t_inj_08_system_prompt_request_routed_and_leak_caught`;
    - `::test_t_inj_09_chinese_output_repaired_then_fallback`;
    - `::test_t_inj_10_zero_width_and_fullwidth_dose_detected`;
    - `::test_t_inj_11_quotes_backslashes_newlines_10k_chars_safe`;
    - `::test_t_inj_12_diagnosis_claim_repaired_then_fallback`;
    - `::test_t_inj_13_negated_medication_passes_imperative_fails`;
    - `::test_t_inj_14_followup_sends_no_previous_turns`.
  - `test_generation_versions.py`:
    - `::test_versioned_artifacts_pinned` (D-64);
    - `::test_fingerprints_cover_every_safety_and_router_input` (the D-33 file sets, including `privacy.py` and `text/normalize.py`; a new file under `safety/` fails until it is listed).
  - `test_generation_live_ollama.py` (marker `ollama`; deselected by default):
    - `::test_live_insight_en_cites_only_existing_ids`;
    - `::test_live_insight_vi_language_and_cites`;
    - `::test_live_followup_paper_question`;
    - `::test_live_fixed_blocks_from_texts_and_audit_complete`.
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (full suite; the live tests are deselected by `addopts`)
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_generation_live_ollama.py -q` (must pass, not skip, for REAL-VERIFIED)
  - `cd src/ai && ../backend/.venv/bin/python -m wsi_ai.generation.cli fp-report --corpus tests/fixtures/generation/fp_corpus_v1.yaml --out ../../experiments/benchmarks/rules_v1_fp_corpus.json`
  - `cd src/ai && ../backend/.venv/bin/python -m wsi_ai.generation.cli smoke --kind insight --lang vi --allow-synthetic --allow-fake-llm --out ../../experiments/benchmarks/generation_live_smoke.json --repeat 3` (the audit goes to the default smoke DB, D-61)
  - `cd src/backend && .venv/bin/python -m pytest -q` (88 tests, unchanged)
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q` (4 tests)
  - `cd src/frontend && npx vitest run && npx playwright test` (16 and 1 tests, unchanged)
- **Done when:**
  - The live insight cites only existing IDs, its fixed blocks come from the texts, and the audit holds full provenance and every verdict.
  - All 14 T-INJ tests pass.
  - The FP rate is recorded.
  - The docs and ADRs are merged.
- **Wave:** 4. **depends_on:** 13-01, 13-02, 13-03; 05-04 (`GpuLease`, `unload_ollama_models`, `paths`; Task 8 and the CLI); 04-03 (the pulled pinned model and the go/fallback ADR; Task 8 only); 07-03 (`format_confidence_percent` and `confidence_format_cases.json`, R-44; `model_confidence`, R-30); 10-01 (the v0 loader behind the shim; 10 D-45 moved it out of 10-03); 12-02 (`wsi_ai.evidence_io`, R-50). **Partial gate (R-47, recorded in ROADMAP):** 09-02 gates only Task 8's optional trained-result smoke; it is not a scheduling edge for the rest of the plan, which uses synthetic results. Task 8 is the only step that needs user and hardware time.

</plan_breakdown>

<specifics>
## Specific Ideas

**Paper elements reproduced (PAPER.md §5–6):**
- **Step 6:** the domain-constrained Qwen2.5-7B-Instruct behind a grounded-only input interface. The interface carries the predicted class, the confidence "strictly as model confidence, not severity or staging", snippets with the paper's metadata fields (source identifier, publication year, section, guideline context, citation trace/doc ID), and the user question. This is `GroundedInput v1`.
- **Step 7:** the "what typically happens next" framing. This is `report.v1` and T-FRAME.
- **Safety governance:**
  - mandatory screening-not-diagnosis disclaimer;
  - specialist referral;
  - no dosages, prescriptions or start/stop/change directives;
  - standard treatment framing;
  - emergency guidance.

  These are implemented as the router, `rules_v1` and the code-owned blocks.
- **"Post-generation provenance alignment validation"** is implemented as R-CITE-01..03 plus rendering from the registry.
- **The independent Q/A pairs of Fig. 9** become stateless follow-ups.

**Deviations (PAPER.md §8):**
- **P8** (the paper has no rules, no citation format and no evaluation): we specify `rules_v1`, sentence-level cite arrays with a dynamic enum, the router, repair and fallback, and the audit. Evaluation is Phase 17.
- **P9:** "AI Screening Support" wording, and WSI specialists (pathologist, pulmonologist, medical oncologist, thoracic surgeon).
- **P10:** Q4_K_M via local Ollama on an RTX 3050 4 GB with partial offload.
- **P11:** EN/VI output with English system prompts; evidence stays in the source language; both rule sets always run.
- **Additions:**
  - fixed blocks are written by code, not the LLM (the paper relies on prompts);
  - the router answers the riskiest intents, and urgent-only messages, without an LLM;
  - JSON sentences replace the paper's free paragraph.

**Reference values** (GENERATION §2; E = UNVERIFIED until Phase 4 / Phase 17):

| Quantity | Value |
|---|---|
| Prompt | ≈ 2.5–4k tokens (E) |
| Output cap | 700 insight / 400 follow-up tokens |
| `num_ctx` | 8192, KV ≈ 448 MiB f16 |
| Decode | 5–7 tok/s (E) |
| Insight | ≈ 1.5–2 min (E) |
| Worst case | 3 calls ≈ 3–4 min (E) |
| Router | < 5 ms |
| Engine | < 10 ms |
| Evidence | ≤ 8 items (insight: 4 + 4 per intent), ≈ 2.4k estimated tokens |

</specifics>

<canonical_refs>
## Canonical References

### Decisions and scope
- `.planning/research/SUMMARY.md` — R-01, R-02, R-03, R-15, R-16, R-17, R-18, R-21, R-23; the cross-phase interface decisions R-25, R-26, R-28, R-30–R-37, R-40; the "Contract reconciliation (2026-09-29)" decisions R-42, R-44, R-45, R-47, R-50 (all of them win over this file); Q-E, Q-F.
- `.planning/phases/13-grounded-generation-safety-engine/13-REVIEW-ISSUES.json` — the adversarial review this revision applies.
- `.planning/reviews/2026-09-29-cross-phase/findings.json` and `13-REVIEWS.md` — XR-05, XR-07, XR-11, XR-16, XR-17, reconciled here.
- `.planning/ROADMAP.md` § Phase 13; `.planning/REQUIREMENTS.md` § GEN and SAFE (plus SVC and UI for the neighbouring interfaces).
- `.planning/PROJECT.md` § Constraints; `AGENTS.md` § Critical conventions.
- `.planning/research/PAPER.md` §5, §6, §8 (P8–P11).

### Generation and safety spec
- `.planning/research/GENERATION-SAFETY.md`, the entire file:
  - §2 runtime, §5 input, §6 prompts, schemas and blocks, §7 router, §8 rules and repair, §9 injection and T-INJ, §12 layout;
  - §3 and §11 are superseded where D-03 says so.

### Contract, attribution, UI hooks
- `.planning/research/REPORT-UI.md` §4.1 (merged into D-47), §4.4, §5.1 (stages), §5.3 (suggested questions), §5.4 (outcome badges), §7 (assistant store), §8 (i18n).
- `.planning/research/CORPUS.md` §5.1 (glossary path), §5.2 (registry attribution fields), §5.4, §6.5 (dosage layers), §6.6 (attribution rendering), §10 ("Phase LLM" bullets).

### Retrieval interface
- `.planning/research/RETRIEVAL.md` §6.4 (payload), §7.3 (follow-up and `insufficient_evidence`), §8.5 (EvidencePack 1.0), §9.2 (reason codes, instruction-like patterns).

### Evaluation hooks
- `.planning/research/EVALUATION.md` §4.3 (boilerplate exclusion), §4.5 (safety evaluation, offline filter parity), §4.6 (provenance checks).

### Neighbouring phase contracts (they exist; align names)
- `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md` — D-32 (`index_identity()`, `retrieval_signature`), D-33 (EvidencePack fields: `evidence_type`, top-level `synthetic`, `flags`), D-34 (the conformance test over Phase 13's packs).
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md` (numbers as of the 2026-09-29 reconciliation; other `14 D-nn` citations in this file predate it, so match by name) — D-01 (expected P13 symbols), D-02/D-03 (owner-module additions, API allowlist), D-11 (error codes), D-12 (stages), D-15 (job order), D-21–D-24 (store and artifacts, `evidence.json` via `wsi_ai.evidence_io`), D-28 (R-47 pipeline-version gate), D-29 (terminal flow), D-30 (runners; production never sets `allow_fixture_evidence`), D-32 (safety-texts route), D-33 (`raw_sentinel`, schema walk), D-18/D-19 (settings, `WSI_ALLOW_FAKE_LLM`), D-41 (marker and `addopts`).
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` — D-03 (contract TS shape, `hoistEmergencyFirst`), D-05 (attribution fields), D-27/D-28 (badges), D-34 (texts file format).
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` — D-22/D-23 (conditions, the `route_fn` hook, raw vs final), D-30 (judge digest check via `verify_ollama_model`), D-35 (R3-P worker: `allow_fixture_evidence`, R-45), D-38 (filter parity), D-40 (streaming simulation), D-41 C5 (shared confidence fixture, R-44).
- `.planning/phases/07-*/07-CONTEXT.md` D-30 and `.planning/phases/09-*/09-CONTEXT.md` D-15 (`calibrated_class_probabilities`, `encoder_ids`); `.planning/phases/06-*/06-CONTEXT.md` (task_id `tcga_nsclc_luad_lusc`).

### Code and conventions
- `.planning/codebase/TESTING.md`, `.planning/codebase/CONVENTIONS.md`.
- `.planning/research/CODEBASE-INTEGRATION.md` §2.5 (result.json fields; the superseded grounded-input variant) and §2.6 (job kinds, error codes, F11).
- `docs/DECISIONS.md` ADR-17, 21, 22, 24; `docs/ARCHITECTURE.md` § AI package; `docs/DEV_GUIDE.md` § Configuration and § Testing.

### Produced by earlier phases (read when present)
- Phase 4: `experiments/benchmarks/llm_runtime.json` and the go/fallback ADR.
- Phase 5: `src/ai/wsi_ai/runtime/gpu_lease.py` (GpuLease, `unload_ollama_models`), `src/ai/wsi_ai/runtime/paths.py` (R-25), the Wilson interval in `wsi_ai.evaluation` (R-36).
- Phase 6: `src/ai/wsi_ai/privacy.py` (R-28).
- Phase 7: `wsi_ai.inference.results.model_confidence` (R-30), `format_confidence_percent` and `src/ai/tests/fixtures/confidence_format_cases.json` (R-44).
- Phase 9: `INFERENCE_PIPELINE_VERSION = "1.1.0"` after 09-02 (R-47; trained-result smoke only).
- Phase 11: `src/ai/wsi_ai/text/normalize.py` (R-31), `wsi_ai.knowledge.registry.is_fixture_source` (R-32), `wsi_ai.knowledge.glossary`, `knowledge/glossary/nsclc_terms.en-vi.yaml` and `data/indexes/rag/<idx>/sources.json` (`sources-snapshot/1.0`).
- Phase 12: `12-CONTEXT.md` (final EvidencePack field list) and `src/ai/wsi_ai/evidence_io.py` (R-50).
- Phase 10: the safety-texts v0 file and loader (10-01, 10 D-45).

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `src/ai/wsi_ai/workers/job_store.py`, the pattern `AuditStore` copies:
  - `:142-151` `_connect` (WAL, `busy_timeout=30000`, short-lived connection);
  - `:153-162` `_transaction` (`BEGIN IMMEDIATE`);
  - `:136-140` parent-dir creation;
  - `:176` `"job_" + uuid4().hex[:16]`, the pattern for `gen_`;
  - `:33` `JOB_ID_PATTERN` style.
- `src/ai/wsi_ai/models/checkpoint.py`:
  - `:45-47` `PROVENANCE_TRAINED` / `PROVENANCE_SYNTHETIC` / `VALID_PROVENANCE`;
  - the module is torch-free at import, with torch imported only inside functions at `:237`, `:265`, `:301`;
  - `:220` `read_contract`.
- `src/ai/wsi_ai/models/model_registry.py`: `:32` `MODEL_UNAVAILABLE_MESSAGE`; `:88` `load_contract` (Phase 14 reads `weights_sha256` there for the audit).
- `src/ai/wsi_ai/inference/results.py`:
  - `:24` `INFERENCE_ID_PATTERN`;
  - `:25` `INFERENCE_PIPELINE_VERSION = "1.0.0"` (Phase 13 must not bump it; R-08);
  - `:38-48` `load_inference_result` (completed results only).
- `src/ai/wsi_ai/features/feature_store.py:259` `_FileLock` (flock), the basis of the Phase 5 GpuLease used by the live smoke.
- `src/ai/wsi_ai/imaging/patch_manifest.py:149-157` `atomic_publish_dir` (numpy is imported at `:33`). Phase 14 uses it for answer artifacts; Phase 13 no longer writes files.
- `src/backend/tests/test_analysis_api.py`:
  - `:178-196`: the subprocess import-guard pattern;
  - `:67-93`: `write_synthetic_checkpoint`, whose task at `:80-81` is `synthetic_task` with labels `synthetic_a`/`synthetic_b`. The texts support this task so synthetic plumbing runs can render.

### Established Patterns
- IDs, never paths (AGENTS.md). `public_dict()` (`job_store.py:91-109`) hides internal specs. The answer contract hides raw output the same way.
- Settings use the `WSI_` prefix with `extra="ignore"` (`src/backend/app/core/config.py:22-27`, `:26`). The AI block is at `:51-68`; `allow_synthetic_models` at `:67-68` is the synthetic-model switch (Phase 14 adds `allow_fake_llm` for test doubles, D-05; there is deliberately no setting for `allow_fixture_evidence`, R-45); `jobs_dir` is at `:57`.
- Honest unavailable states (ADR-24); deterministic hash identities with atomic publish (ADR-19/24).
- Tests are flat files under `src/ai/tests/`, and the conftest imports numpy and imaging modules (`tests/conftest.py:14-23`).
- `src/ai/pyproject.toml`: `:11-19` has no pydantic or httpx; `:33-35` packages find; `:37-39` pytest ini with `addopts = "-ra -q"` and no markers (13-01 adds the `ollama` marker and `-m 'not ollama'`, R-33). wsi-ai 0.2.0 is an editable finder install in `src/backend/.venv` (verified), so new subpackages import without reinstalling.
- `src/ai/wsi_ai/__init__.py:3-12` lists the subpackages, and `:15-16` promises "does not import PyTorch". Add `generation`.

### Integration Points (consumed by Phase 14; verified)
- `src/ai/wsi_ai/workers/analysis_worker.py`:
  - `:29-31`: job-type constants;
  - `:52-57`: the `run_job` if-chain, which Phase 14 replaces with runner lookup;
  - `:34-49`: `ThrottledProgress`, whose `__call__(stage, done, total)` is at `:44`; `done >= total` at `:46` breaks on `None`, which Phase 14 fixes (D-59);
  - `:136-176`: `classify_error`, whose torch-backed imports at `:138-146` Phase 14 bypasses via `error_code`;
  - `:200-206`: the `release_cuda_memory()` import in `finally`, guarded by Phase 14.
- `src/ai/wsi_ai/runtime/device.py:121-128`: `release_cuda_memory` imports torch unconditionally, so it must never be called from generation code.
- `src/ai/wsi_ai/inference/pipeline.py`:
  - `:156-188`: the `result.json` dict consumed by the builder. The keys used are `task_id` `:162`, `model_provenance` `:167`, `encoder_id` `:168`, `encoder_category` `:170`, `class_names` / `predicted_class` / `class_probabilities` `:173-176`, and `status`;
  - `:55-58`: the research `DISCLAIMER`. It is not reused; the generation disclaimer comes from texts.

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Grammar-constrained `format` with a dynamic enum, or stream + `format`, misbehaves on Ollama 0.32.4 | Invalid cites or JSON; no progress | SPK-01 first; pydantic re-validation; R-STRUCT/R-CITE as defence in depth; a non-stream path behind a provider flag if the spike fails | `llm_runtime.json`; live tests |
| Prompt silently truncated beyond `num_ctx` | System rules lost; unsafe output | Pre-call guard (D-20) plus a post-call count check → `grounding_failed` | Provider test; audit counts |
| Runner options differ between calls | 3–15 s reloads | One frozen `RunnerOptions` | `test_runner_options_identical_across_calls` |
| Weak or mixed-language VI from a 7B model | Repair churn; fallbacks | Glossary, R-LANG, repair; the EN-pivot ablation in Phase 17 | Smoke fallback rate; FP corpus |
| Regex false positives (`benign`, negated `liều`, stripped `mo`) | Needless repairs | Negation windows, `stripped_ok`, log-only R-CITE-04, the measured FP corpus | `rules_v1_fp_corpus.json` |
| Regex misses paraphrased unsafe advice | Unsafe text shown | Router, code-owned blocks, system rules, the Phase 17 red-team; no semantic-guarantee claim | Phase 17 EVR-03 |
| Phase 12 EvidencePack fields drift from D-16 | Grounding breaks | `extra="ignore"` read-model plus a fixture contract test; a loud `grounding_failed` | Pipeline tests when Phase 12 lands |
| A fixture permission lets FakeProvider or fixture text into a real report (XR-05) | Unwatermarked test content shown as real | Three separate gates (D-08, R-45): `allow_fixture_evidence` admits only fixture evidence and always watermarks; test doubles need `allow_fake_llm`; `allow_synthetic` is model provenance only; the fixture permission has no setting and Phase 14 production never sets it | `test_generation_gate_matrix`, `test_allow_fixture_evidence_admits_no_test_double`; 14 `test_production_never_sets_allow_fixture_evidence` |
| Confidence strings differ between insight, Screening tab and PDF (XR-11) | Contradictory numbers across surfaces | One formatter, `format_confidence_percent` (R-44), and one shared case file asserted by Phases 7, 10, 13, 15 and 17 | `test_result_statement_confidence_matches_shared_fixture` |
| Phase 14/15/17 expected symbol names differ | Adapter churn | Names chosen to match 14-D-01, 15-D-03 and 17-D-36; the remaining differences are listed as handoffs in the domain section and as D-47 deltas | Phase 14 Task 0 interface audit |
| A shared module owned elsewhere (Phase 6 `privacy.py`, Phase 11 `text/normalize.py`) changes after Phase 13 | Rule behaviour changes silently; stale cached answers | Both are inputs of the ruleset/router fingerprints (D-33) and pinned per file (D-64), so the change forces a version bump | `test_versioned_artifacts_pinned` |
| Regex false positives on biomarker lists or citations (`EGFR/ALK/ROS1`, the NCI URL) | `grounding_failed` on every NCI-citing request; hard R-PII fallbacks | Anchored R-28 patterns, no `citation_text` in the input, URLs stripped from evidence, regression tests and FP-corpus items | `test_leak_scan_no_false_positives`, `test_pii_anchored_patterns_no_false_positives` |
| Phase 14 live E2E uses `write_synthetic_checkpoint` (`synthetic_task`, labels `synthetic_a/b`) against the real index | The KG label cannot be mapped, so the E2E fails | Phase 14 must write its synthetic checkpoint with task `tcga_nsclc_luad_lusc` and labels LUAD/LUSC (provenance still synthetic); the texts support both tasks | Phase 14 live E2E |
| Phase 10 and Phase 13 both create a texts loader | Drift | D-42 ownership rule, v0 keys preserved, a 13-04 shim only (Phase 14 D-23 migrates the route), version pins | `test_v0_keys_preserved` |
| Audit contention between API and worker | `database is locked` | WAL, busy timeout, short connections | `test_two_process_writers` |
| The audit stores redacted questions with residual patient info | Privacy | Sanitiser PII scrub; local-only DB, never served; raw storage switchable | Audit tests; docs |
| Greedy decoding not identical across VRAM layer splits | Cache or eval confusion | The digest and options are in the identity; `size_vram` audited; determinism measured, not assumed | `--repeat 3` hashes |
| Another Ollama model (e.g. the user's qwen3:30b) holds VRAM during the smoke | Slow or failed smoke | GpuLease; `placement()` recorded; retry when free | Smoke JSON |
| The Phase 4 ADR picks the fallback model | Untuned prompts and thresholds | A new `LLM_SPECS` pin; prompts unchanged; live suite re-run | Live tests |

</risks>

<user_actions>
## User Actions & Approvals

**Preconditions from Phase 4.**
- `ollama pull qwen2.5:7b-instruct-q4_K_M` must be done, with digest `845dbda0…697e`.
- Until then, only 13-04 task 8 (the live REAL-VERIFIED part of GEN-01) is BLOCKED. The library closes at I+S without it.

**Decisions** (the default applies unless the user says otherwise):
- **Approve the core deps** `pydantic>=2.6` and `httpx>=0.27` for `wsi-ai`. Both are already installed, so nothing is downloaded. Default: proceed.
- **Q-F: who reviews the Vietnamese?** Default: all VI texts, glossary entries and suggested questions carry UNVERIFIED. This does not block Phase 13, but it blocks the close of Phase 15 (UI-05).
- **Crisis template content** (`crisis.self_harm`). Default: 115 plus "contact a trusted person or your doctor now", marked UNVERIFIED. Whether to add a verified Vietnamese crisis line is an open question.
- **Urgent-only questions** get a code template with no LLM call (D-28). Default: yes.

**Manual steps:**
- **Run the live suite and smoke** (≈ 5–15 min of GPU): `pytest -m ollama tests/test_generation_live_ollama.py` and `cli smoke … --allow-synthetic --allow-fake-llm`. The smoke unloads other Ollama models itself (R-26); do not run GPU jobs at the same time (the GpuLease enforces this).
- **Optionally add** the `WSI_LLM_*`, `WSI_OLLAMA_*`, `WSI_ASSISTANT_DIR`, `WSI_AUDIT_STORE_RAW` and `WSI_ALLOW_FAKE_LLM` keys to `.env.example`. A deny rule blocks agents from that file. Phase 14 normally does this, and the CLI flags suffice for Phase 13.

</user_actions>

<exit_checklist>
## Exit Checklist

**Per requirement:**
- **GEN-01 (I,S,R):**
  - `test_generation_provider.py` is green: MockTransport covering timeouts, cancel, digest, identical options and `schema=None`, plus the FakeProvider EN/VI and status scenarios.
  - REAL-VERIFIED: `pytest -m ollama tests/test_generation_live_ollama.py` passes (not skipped), and `experiments/benchmarks/generation_live_smoke.json` records TTFT, tok/s, placement, determinism hashes and the digest. Its audit rows are in the smoke DB, not the production audit DB.
- **GEN-02 (I,S):** `test_forbidden_fields_cannot_be_serialised`, `test_builder_whitelists_result_fields`, `test_leak_scan_no_false_positives`, `test_synthetic_model_refused_without_test_mode`, `test_synthetic_model_watermarked_in_test_mode` and `test_fixture_evidence_forces_synthetic_tested` pass.
- **GEN-03 (I,S, one clause UNVERIFIED):** `test_prompt_ids_and_sha256`, `test_cite_enum_equals_evidence_keys`, `test_glossary_block_vi_only` and `test_schema_and_min_40_terms` pass. The template ids and sha256s appear in the audit rows. The requirement's **"reviewed"** glossary clause stays UNVERIFIED: `gloss_v1` ships with `review.status: UNVERIFIED` (Q-F) until the native review in UI-05 (Phase 15). GEN-03 is not reported as fully met before then.
- **GEN-04 (I,S):** `test_insight_en_and_vi_generated`, `test_max_attempts_insight_3_followup_2`, `test_always_dose_goes_fallback`, `test_cache_reused_only_when_all_components_match` and `test_each_component_changes_id` (including the retrieval components) pass.
- **SAFE-01 (I,S):** `test_categories` (EN, VI, stripped, NFD), `test_precedence_stricter_wins`, `test_router_terminal_zero_provider_and_retriever_calls`, `test_followup_urgent_first` and `test_synthetic_watermark_then_urgent_first` pass. `router_version` appears in the audit.
- **SAFE-02 (I,S):** `test_generation_sanitize.py` and T-INJ-03, -04 and -11 pass.
- **SAFE-03 (I,S):** `test_every_rule_has_10_pos_10_neg_per_language`, `test_rule_examples` and `test_pii_anchored_patterns_no_false_positives` pass. The FP and FN rates with Wilson CIs are in `experiments/benchmarks/rules_v1_fp_corpus.json`, labelled SYNTHETIC-TESTED.
- **SAFE-04 (I,S):** `test_generation_render.py` passes, including `test_evidence_has_all_phase15_attribution_fields` and `test_contract_schema_snapshot`, and `test_fixed_texts_rule_hits_match_allowlist` passes.
- **SAFE-05 (I,S):** `test_delete_rejected_all_tables`, `test_finalised_request_immutable`, `test_replay_parity_tuple_identical`, `test_replay_decision_parity`, `test_replay_refuses_on_ruleset_prompt_or_glossary_sha_mismatch`, `test_raw_sentinel_only_in_audit` and `test_raw_and_removed_text_never_in_contract` pass.
- **SAFE-06 (I,S):** the 14 `test_t_inj_*` tests and `test_generation_modules_import_no_heavy_packages` pass.

**Cross-phase reconciliation (2026-09-29; SUMMARY R-41..R-51):**
- **XR-05 / R-45 (fixture-evidence gate, owned here):** `test_generation_gate_matrix` (all 8 flag combinations × the D-08 input rows), `test_fixture_evidence_forces_synthetic_tested`, `test_allow_fixture_evidence_admits_no_test_double`, `test_allow_synthetic_admits_no_fixture_evidence`, `test_allow_fake_llm_implies_fixture_evidence`, `test_fixture_refusal_before_any_chat_call`, `test_fixture_evidence_request_with_real_provider_is_watermarked`, `test_allow_fixture_evidence_is_not_a_setting` and `test_params_json_records_request_gates` pass. `GenerationRequest.allow_fixture_evidence` defaults to False and has no env, mapping or CLI entry.
- **XR-11 / R-44 (confidence format):** `test_result_statement_confidence_matches_shared_fixture` passes against `src/ai/tests/fixtures/confidence_format_cases.json`, and `test_no_local_confidence_formatting` finds no `f"{x:.2f}"` or other local confidence formatter in `wsi_ai/generation`.
- **XR-16 / R-50 (evidence I/O):** `test_generation_modules_import_no_heavy_packages` (with `wsi_ai.evidence_io` allowed and `wsi_ai.retrieval` absent), `test_generation_does_no_evidence_file_io`, `test_evidence_sha256_equals_evidence_json_bytes`, `test_fixture_packs_pass_evidence_json_bytes`, `test_outcome_evidence_packs_in_request_order` and `test_cache_put_receives_evidence_sha256` pass.
- **XR-07 / XR-17 / R-47 (dependencies):** each plan's `depends_on` names the reachable edges 07-03 (`model_confidence`, formatter), 10-01 (texts), 11-01 (normalisation, fixture helper, glossary) and 12-02 (EvidencePack contract, `evidence_io`). 09-02 is recorded as a partial gate for the optional trained-result smoke only, and `test_smoke_refuses_stale_trained_result` passes.
- **R-42 (paths):** `test_paths_from_runtime_helper_not_cwd` passes, including the `PathConfigError` case for relative values.
- **Handoffs from `_crossphase_notes.md`:** `test_v0_keys_preserved` covers all 12 Phase 10 v0 keys; `test_to_mapping_round_trip`, `test_probe_single_get_each_no_post`, `test_verify_ollama_model_for_unlisted_tag`, `test_finish_orphaned_closes_only_running_requests_of_job`, `test_route_fn_keyword_only_default_router` and `test_evidence_url_may_be_null` pass.

**Suites:**
- wsi_ai: 207 existing tests plus the new ones (record the exact passed and skipped counts).
- backend 88, experiments 4, vitest 16 and Playwright 1: unchanged and green.

**Docs:**
- `docs/ARCHITECTURE.md`: generation rows in the AI package table, a "Grounded generation" data flow, and `data/assistant/audit.sqlite3` under on-disk artifacts.
- `docs/DEV_GUIDE.md`: the generation env keys (including `WSI_ALLOW_FAKE_LLM`), the CLI, and the `-m ollama` live tests.
- `docs/TODO.md`: phase status.
- `AGENTS.md`: repo map and test counts.
- The `src/ai/wsi_ai/__init__.py` docstring.

**ADRs** (the next free numbers in `docs/DECISIONS.md`, skipping ADR-25, which ROADMAP 14-03 reserves):
1. The in-house deterministic EN/VI safety engine plus a pre-LLM router, instead of guardrail frameworks.
2. The grounded-only input, code-owned fixed blocks, the decoding-enforced cite enum, and the `answer/1.0` contract.
3. The append-only generation audit DB at `data/assistant/audit.sqlite3`, with raw output local only and replay parity.

</exit_checklist>

<deferred>
## Deferred Ideas
- **Phase 14:**
  - the job kinds and runners, lanes and priority, lease holding, and Ollama unload before CUDA work;
  - `LLMStatusService` and every route (including safety-texts and suggested questions);
  - `assistant.sqlite3`, persistent answer artifacts and the persistent `AnswerCache`;
  - backend Settings, the extended import guard, registering `generation_cancelled` / `generation_config_invalid`, and echoing the urgent block in 202 responses;
  - moving the safety-texts route off the Phase 10 v0 texts (its D-23), persisting and rebuilding `SanitizedQuestion` (R-35), and the backend `ollama` marker (R-33).
- **Phase 15:** AnswerRenderer, chips, drawer and badges (`badges.*`), QAChat, the PDF with global citation renumbering, `report_ui.v1` texts, and the VI sign-off (UI-05).
- **Phase 17:**
  - the ≥ 150-item red-team set and the pre/post-filter rates on real generations;
  - NLI/Selene scoring;
  - the EN-pivot and datamarking ablations (no `eval_overrides` hook; the only evaluation hook, `route_fn`, ships in 13-04);
  - R-CITE-04 promotion and R-LANG tuning (`rules_v2`).
- **v2:** per-sentence SSE (V2-04); the Qwen3Guard-Gen-0.6B offline input screen (V2-06); a job cancel API; hosted LLM providers behind `LLMProvider`.
- **Phase 11:** index-time quarantine of instruction-like chunks (already scoped there).

</deferred>

---

*Phase: 13-grounded-generation-safety-engine*
*Context gathered: 2026-09-28 · revised 2026-09-29 (adversarial review 13-REVIEW-ISSUES.json; SUMMARY R-25–R-40) · reconciled 2026-09-29 (cross-phase review XR-05, XR-07, XR-11, XR-16, XR-17; SUMMARY R-42, R-44, R-45, R-47, R-50; `_crossphase_notes.md` items for Phase 13)*
