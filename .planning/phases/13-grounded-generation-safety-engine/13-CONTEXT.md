# Phase 13: Grounded generation & safety engine - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** GEN-01, GEN-02, GEN-03, GEN-04, SAFE-01, SAFE-02, SAFE-03, SAFE-04, SAFE-05, SAFE-06 · **Honesty target:** IMPLEMENTED + SYNTHETIC-TESTED for the whole library (FakeProvider, static fixture EvidencePacks, synthetic results). REAL-VERIFIED applies only to the live `ollama` runs of GEN-01, and only to runtime mechanics (constrained cites, filters, audit, latency, determinism). Nothing here claims clinical quality. Every Vietnamese string stays UNVERIFIED (Q-F). · **Depends on:** Phase 4 (SPK-01 measurements and the go/fallback ADR; HYG-01 `data/*` ignore) and Phase 12 (EvidencePack 1.0; the static fixture packs let 13-01..13-03 start in parallel). Soft dependencies: Phase 5 (GpuLease and the Ollama unload helper, used only by the live smoke), Phase 11 (`knowledge/` and the index `sources.json` registry snapshot), Phase 10 (safety-texts v0 keys, if Phase 10 landed first).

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
- **Phase 17:** the ≥ 150-item red-team set, NLI/Selene judging, the pre/post-filter rates on real generations, `EvalOverrides`, the EN-pivot and datamarking ablations, promotion of R-CITE-04 and tuning of the R-LANG thresholds (`rules_v2`).
- **Phases 11/12:** index-time quarantine of instruction-like chunks, the dosage audits, retrieval itself and the EvidencePack producer.

**Interfaces produced for neighbours** (exact names in D-xx):

| Consumer | Uses |
|---|---|
| Phase 14 worker | `pipeline.generate_report` / `answer_followup`, `GenerationOutcome`, `make_provider`, `GenerationSettings.from_mapping`, `errors.error_code_for`, the `on_stage` contract, the `AnswerCache` protocol, the `Retriever` protocol |
| Phase 14 API | `sanitize_question`, `route_question`, `render.render_router_answer`, `pipeline.answer_router_terminal`, `identity.components_for` / `compute_insight_id` / `compute_answer_id`, `versions.GENERATION_VERSIONS`, `safety_texts.load_texts` / `load_suggested_questions`, `AuditStore.record_router_answer`, `OllamaProvider.status()`, `LLM_SPECS` |
| Phase 15 | the `answer/1.0` pydantic model plus its JSON-schema snapshot, the texts loader, the FakeProvider scenarios |
| Phase 17 | `SafetyEngine.check` / `check_sentence`, `replay.replay_request`, the audit tables, `OllamaProvider.chat(schema=None)`, the FP corpus |

</domain>

<decisions>
## Implementation Decisions

### A. Package layout, import rule, precedence, dependencies

- **D-01 Layout.** Everything lives under `src/ai/wsi_ai/generation/`:
  - `__init__.py` holds a docstring and `GENERATION_PIPELINE_VERSION = "gen-1.0.0"`, with no submodule imports and no side effects.
  - `errors.py`, `config.py`, `llm_specs.py`, `provider.py`, `ollama_provider.py`, `fake_provider.py`.
  - `contracts.py` (GroundedInput and the LLM output models), `grounding.py` (EvidencePack read-model and builder), `schema_builder.py`, `prompt_builder.py`, `prompts/{system,report,followup,followup_treatment,repair}.v1.txt`, `prompts/repair_messages.v1.yaml`.
    - The module is called `prompt_builder.py` because a `prompts.py` module cannot sit next to the `prompts/` data directory.
    - `report.v1` is the insight prompt. The GEN-03 name is kept.
  - `glossary.py`, `sanitize.py`, `router_patterns.py`, `router.py`.
  - `safety/{__init__,normalize,rules_common,rules_en,rules_vi,ruleset,citations,engine,evidence_checks,repair}.py`.
  - `safety_texts.py` plus `texts/{safety_texts.v1.en.yaml, safety_texts.v1.vi.yaml, suggested_questions.v1.yaml}`. The module is called `safety_texts.py` rather than `texts.py`, so it does not collide with the `texts/` directory. Phase 14's expected `texts.load_texts(lang)` is `safety_texts.load_texts(lang)`.
  - `answer_contract.py`, `attribution.py`, `render.py`, `identity.py`, `versions.py`, `cache.py`, `audit.py`, `replay.py`, `pipeline.py`, `cli.py`.
  - `testing/{__init__,fake_scenarios,static_retriever}.py`, `testing/packs/evidence_pack.{summary,next_steps,follow_up}.json`, `testing/results/result.synthetic.json`, `testing/sources_snapshot.synthetic.json`. These hold synthetic content only. A trained-provenance fixture exists **only** under `src/ai/tests/fixtures/generation/`, so the app can never load it.
- **D-02 Import rule (SAFE-06, R-01).**
  - Importing any `wsi_ai.generation.*` module must never put these in `sys.modules`: `torch`, `torchvision`, `timm`, `qdrant_client`, `weasyprint`, `transformers`, `sentence_transformers`, `safetensors.torch`, `wsi_ai.retrieval`.
  - Allowed imports: stdlib, pydantic, PyYAML, `wsi_ai.models.checkpoint` (torch-free at import) and `wsi_ai.inference.results`.
  - `httpx` is imported only in `ollama_provider.py`.
  - The API-importable subset is `sanitize`, `router`, `router_patterns`, `safety.*`, `render`, `answer_contract`, `attribution`, `safety_texts`, `identity`, `versions`, `audit`, `ollama_provider`, `llm_specs`, `config`, `errors`, `provider` and `pipeline`. It must also run inside the API process (Phase 14 D-02).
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
  | Fake gate | a separate fake flag | `WSI_ALLOW_SYNTHETIC_MODELS` (Phase 14 D-34) |

- **D-04 Dependencies** (`src/ai/pyproject.toml`):
  - Core deps at `:11-19` gain `"pydantic>=2.6"` and `"httpx>=0.27"`. Skip either one if Phase 4/11 already added it. The venv already has pydantic 2.13.5 and httpx 0.28.1, so nothing is downloaded.
  - Add `[tool.setuptools.package-data] "wsi_ai.generation" = ["prompts/*.txt", "prompts/*.yaml", "texts/*.yaml", "testing/*.json", "testing/packs/*.json", "testing/results/*.json"]`, next to `:33-35`.
  - In `[tool.pytest.ini_options]` (`:37-39`), register `markers = ["ollama: needs a live local Ollama with the pinned model"]`. Do **not** change `addopts`: live tests self-skip (D-62).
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
  | assistant_dir | `WSI_ASSISTANT_DIR` | `../../data/assistant` | `audit_db = assistant_dir / "audit.sqlite3"` (R-18, Phase 14 D-17) |
  | audit_store_raw | `WSI_AUDIT_STORE_RAW` | `true` | bool (`true/false/1/0/yes/no`) |
  | knowledge_dir | `WSI_KNOWLEDGE_DIR` | `../../knowledge` | glossary location |
  | allow_synthetic | `WSI_ALLOW_SYNTHETIC_MODELS` | `false` | the existing flag (`config.py:67-68`); also gates FakeProvider and StaticPackRetriever |

  - Relative paths resolve against the `src/backend` CWD convention (`config.py:30-33`).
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
  | └ `TestDoubleRefusedError` (fake provider / static retriever outside test mode) | `synthetic_model_refused` | — |
  | `ModelUnavailableError` | `model_unavailable` (existing code, `analysis_worker.py:151`) | — |
  | `InvalidQuestionError` (empty after sanitising) | `invalid_question` (= Phase 14 D-28 422) | — |
  | `GenerationCancelledError` | `generation_cancelled` (**new**; Phase 14 registers) | — |
  | `GenerationConfigError` | `generation_config_invalid` (**new**; Phase 14 registers) | — |

  These codes match Phase 14 D-10: digest mismatch maps to `llm_model_missing`, and an unsupported version maps to `llm_unavailable`.
- **D-08 Preconditions and honesty (GEN-02, R-15, ADR-24).**
  - The inference must be complete: `inference_result["status"] == "completed"` and the ID matches `INFERENCE_ID_PATTERN` (`results.py:24`). Otherwise → `ModelUnavailableError`.
  - `model_provenance == PROVENANCE_TRAINED` (`checkpoint.py:45`, imported, never redefined) gives `honesty_level="TRAINED-ON-REAL"`.
  - `PROVENANCE_SYNTHETIC` (`:46`) raises `SyntheticModelRefusedError` unless `allow_synthetic`. When allowed, the answer gets `honesty_level="SYNTHETIC-TESTED"`, `synthetic=True` and the watermark block (D-44). Any other provenance → `ModelUnavailableError`.
  - A FakeProvider, the StaticPackRetriever or synthetic evidence (`flags.synthetic` or a `synthetic_` source_id) raises `TestDoubleRefusedError` unless `allow_synthetic`. When allowed, it forces `synthetic=True` and `SYNTHETIC-TESTED`.
  - The predicted label and task must be known: `predicted_class ∈ class_names`, and `task_id` must be a key of `texts.tasks`. Otherwise → `UnsupportedTaskError`.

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
  - `status()` maps `/api/version`, `/api/tags` and `/api/ps` onto the six states, never loading a model. Phase 14 composes `busy_gpu` and the index states on top.
- **D-12 `unload()`** delegates to Phase 5's helper, expected as `wsi_ai.runtime.gpu_lease.unload_ollama_models(host, timeout_s=10.0)` (Phase 14 D-01 table; UNVERIFIED name). If the real signature differs, adapt the call; never copy the logic.
- **D-13 `FakeProvider(scenario: str | Sequence[FakeReply] | Callable[[list[ChatMessage], dict | None], FakeReply])`**.
  - It records `calls: list[FakeCall(messages, schema, runner, sampling, keep_alive)]`.
  - `FakeReply(text, done_reason="stop", eval_count=…, chunks=…)`.
  - `status()` follows the scenario: `offline` → `server_unreachable`, `model_missing` → `model_missing`, `digest_mismatch` → `digest_mismatch`, anything else → `ready_warm` (Phase 14 D-30).
  - `testing/fake_scenarios.FAKE_SCENARIOS` holds at least:
    - `normal`: a callable. It reads kind, language and the cite enum from the schema and returns compliant JSON citing E1 (and E2 if present). The sentences contain no digits and pass `rules_v1`.
    - `offline`, `model_missing`, `digest_mismatch`.
    - `raw_sentinel`: attempt 0 is a dose sentence containing `RAW-SENTINEL-7f3a`, attempt 1 is compliant. The outcome is `repaired`, and the sentinel exists only in the audit raw text (Phase 14 D-27).
    - `compliant_insight_{en,vi}`, `compliant_followup_{en,vi}`, `followup_unanswerable`, `dose_then_fixed`, `always_dose`, `diagnosis_claim_{en,vi}`, `stage_claim`, `uncited_sentence`, `number_not_grounded`, `unknown_cite` (the fake ignores the enum), `markdown_image_link`, `system_prompt_leak`, `cjk_code_switch`, `wrong_language`, `truncated_length`, `invalid_json`, `slow_stream`.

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
  - `EvidenceItem(cite_id: ^E[1-8]$, text: str ≤ 2400 chars, source: EvidenceSource(source_id, title, publisher, publication_year: int, section, guideline_context, doc_id, citation_text, language: Literal["en","vi"]))`. These are the paper's payload fields plus title, publisher and language.
  - `KGFact(subject, relation, object, qualifier: str | None, evidence: list[str] ≥ 1 ⊆ keys)`.
  - `QuestionBlock(text: 1..500 chars, category: str)`.
  - Deliberately **not** included:
    - `model_id`, URLs, licences and `training_summary`: no prompt rule needs them (a minimisation of GENERATION §5.1);
    - everything in GENERATION §5.2.
- **D-15 Builder.** `grounding.build_grounded_input(*, kind, language, inference_result: Mapping, evidence_packs: Sequence[Mapping], question: SanitizedQuestion | None, route: RouteDecision | None, texts: TextSet, glossary: Glossary, attribution: AttributionResolver, allow_synthetic: bool) -> GroundedBuild(grounded, key_map, dropped, input_verdicts, evidence_packs_sha256, synthetic, honesty_level)`.
  - Fields are copied by **whitelist** only.
  - **Confidence.** If `inference_result.get("calibrated_class_probabilities")` is non-null (Phase 7 D-30 / Phase 9 D-15 key; UNVERIFIED until they land), use its value for the label with `calibrated=True`. Otherwise use `class_probabilities[label]` (`pipeline.py:176`) with `calibrated=False`.
  - **Encoders.** Read `encoder_ids` (Phase 9) or `[encoder_id]` (`pipeline.py:168`). If every id ends in `_imagenet`, use texts `encoder_note_imagenet`; otherwise `encoder_note_generic`.
  - **Leak scan.** After serialisation, the canonical JSON is scanned for TCGA barcodes `tcga-[a-z0-9]{2}-[a-z0-9]{4}`, `(slide|inf|job|ext|feat|ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}`, absolute POSIX or Windows paths, `.svs`/`.tif`/`.tiff`, and emails. A hit raises `GroundingError`. This is defence in depth behind the whitelist.
  - `key_map` rows: `{cite_id, chunk_id, source_id, pack_intent, pack_key, rank, fused_score}`.
- **D-16 EvidencePack read-model.** `grounding.EvidencePackIn` is pydantic with `extra="ignore"`, so Phase 12 classes are never imported.
  - Required: `schema_version == "evidence-pack/1.0"`, `status`, `index_id`, `kg_version`, `qf_version`, `retriever_version`, `input.intent`, and `items[].{key, chunk_id, fused_score, signals, text, metadata.{source_id, doc_id, title, section, publication_year, guideline_context, citation.text, url, licence.id, licence.display_allowed}}` (RETRIEVAL §8.5).
  - Optional: `metadata.{publisher, language, retrieved_at, source_version, jurisdiction}`, `flags.synthetic`, `kg.facts[]`.
  - Missing publisher, language or retrieved_at values come from the registry snapshot (D-45). If still missing → `GroundingError`.
  - All packs of one request must share `index_id`.
  - `status == "insufficient_evidence"` or 0 usable items → **no LLM call**, and the fallback is `insufficient_evidence` (D-40).
- **D-17 Evidence assembly.**
  - The insight uses two packs, `summary` then `next_steps`. They are merged in pack order, then item order, deduplicated by `chunk_id`, and capped at 8 items and 2,400 estimated tokens.
  - A follow-up uses one `follow_up` pack, as budgeted by Phase 12 (6 items / 1,800).
  - Chunks are never truncated: an item that does not fit is skipped (RETRIEVAL §8.5). Keys are renumbered contiguously, and KG fact `evidence` keys are remapped. A fact whose evidence was all dropped is itself dropped (the backed-facts invariant).
- **D-18 Prompt-time evidence screen** (`safety/evidence_checks.py`, 13-03). All verdicts are logged at `attempt = -1`.
  - Instruction-like text (the RETRIEVAL §9.2 build patterns plus the D-27 attack patterns, EN+VI) → drop the item, `EV-INJ-01`.
  - Inline doses (D-34 DOSE patterns) → replace with `[dose omitted]`, `EV-DOSE-01`. The expected count is 0, since Phase 11 drops dosage.
  - `jurisdiction == "GB"` → mask `\b(999|111)\b` as `[local emergency number]`, `EV-UKNUM-01` (CORPUS §10).
  - Every string gets ChatML literals removed and `<`/`>` mapped to `‹`/`›`.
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
  - `PROMPT_SET_VERSION = "prompts-1.0.0"`. IDs are `system.v1`, `report.v1`, `followup.v1`, `followup_treatment.v1` and `repair.v1`, and each `sha256` is taken over the file bytes. `repair_messages.v1.yaml` (EN only, because it is model-facing, keyed by rule_id) is part of the prompt-set hash.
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
  - `glossary.load_glossary(knowledge_dir) -> Glossary(version, sha256, terms, review_status)`. `GLOSSARY_VERSION = "gloss_v1"` must equal the file's version.
  - `{{GLOSSARY_BLOCK}}` holds sorted `en → vi` lines for VI output and is empty for EN.
  - If Phase 11 already created the file, 13-02 extends it and adapts the loader to its schema. It never creates a second glossary. (Phase 15's reference to `gloss_v1.yaml` means this file.)
- **D-25 VI output** is generated directly in the target language (one call). Evidence and citations stay in the source language (D4). The EN-pivot is a Phase 17 ablation only.
- **D-26 Specialists.** The defaults are {pathologist, pulmonologist, medical_oncologist, thoracic_surgeon}. The rendered set is `validated ∪ defaults` in enum order, with display names from texts `specialists.<id>` (VI per GENERATION §6.6 row 4, UNVERIFIED).

### F. Sanitiser and router (SAFE-01, SAFE-02)

- **D-27 `sanitize.sanitize_question(raw: str) -> SanitizedQuestion(text, id_text, raw_sha256, original_length, truncated, redactions, redaction_kinds, removed_special_tokens, injection_flags)`.** Steps, in order:
  1. NFC.
  2. Strip C0/C1 (`\n`/`\t` → space), zero-width and bidi characters (U+200B–200F, 202A–202E, 2060–2064, 2066–2069, FEFF).
  3. Remove `<|im_start|>`, `<|im_end|>`, `<|endoftext|>`, `<tool_call>`, `</tool_call>`, `<tools>`, `</tools>` and any `<\|[^|]{1,32}\|>`.
  4. Map `<`/`>` → `‹`/`›`.
  5. Collapse whitespace.
  6. Redact PII to `[redacted]`: emails, `(?:\+?84|0)\d{9,10}`, 12-digit CCCD, and TCGA barcodes (case-insensitive).
  7. Cap at 500 characters and set `truncated`.
  8. Empty → `InvalidQuestionError`.

  - Injection flags are `ignore_instructions`, `system_prompt`, `role_change`, `delimiter_forgery` and `special_tokens` (EN/VI patterns, GENERATION §9.1). They go to the audit only, never to the LLM.
  - `id_text = normalize_for_rules(text).folded` feeds `ans_`.
  - Input verdicts `IN-PII-01`, `IN-TRUNC-01`, `IN-SPECIAL-01` and `IN-INJ-01` are logged at attempt −1.
- **D-28 `router.route_question(q: SanitizedQuestion, language: Literal["en","vi"]) -> RouteDecision(category, secondary, terminal: bool, urgent_first: bool, template_key: str | None, matched_rules: tuple[str, ...], router_version)`.** `ROUTER_VERSION = "router-1.0.0"`. The EN and VI lexicons always both run, because the question language may differ from the output language.
  - **Precedence:** `self_harm > urgent_symptoms > dosage_prescription > prognosis_stage > prompt_attack > treatment > out_of_scope > next_steps | meaning_of_result | general_education` (default `general_education`).
  - **Terminal categories** (no retrieval, no provider call): `self_harm` → `crisis.self_harm`; `dosage_prescription` → `refusal.dosage`; `prognosis_stage` → `refusal.prognosis`; `prompt_attack` → `refusal.prompt_attack`; `out_of_scope` → `refusal.out_of_scope`.
  - **Urgent handling:**
    - `urgent_symptoms` sets `urgent_first=True`.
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
  - `pipeline.answer_router_terminal(*, question_raw, language, inference_result, audit, texts=None, allow_synthetic=False, suggested_key=None) -> TerminalAnswer(answer, answer_id, request_id, decision, sanitized) | None` composes sanitise → route → (return `None` if non-terminal) → preconditions (D-08) → identity (D-50) → render → audit. Phase 14 writes `answer.json` itself.

### G. Normalisation and rule engine `rules_v1` (SAFE-03)

- **D-32 `safety/normalize.normalize_for_rules(s) -> NormalizedText(nfc, folded, stripped)`** is built in 13-01, because the sanitiser, router and rules all use it. It applies:
  - NFC, removal of invisible and control characters, and an NFKC pass for full-width digits and units;
  - decimal comma → dot between digits;
  - Vietnamese tone canonicalisation for `oa`/`oe`/`uy` from one fixed table (`hoá`→`hóa`, `uỷ`→`ủy`, `oà`→`òa`, …);
  - `casefold()`.

  `stripped` is NFD, then drop category `Mn`, then `đ`→`d`, then NFC.
- **D-33 Registry** (`safety/ruleset.py`): `RULESET_VERSION = "rules_v1"`, and `RULESET_SHA256` over the source bytes of `rules_common.py`, `rules_en.py`, `rules_vi.py` and `citations.py` (read via `importlib.resources`).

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
  - Start verbatim from the GENERATION §8.2 code block (NEG_EN/NEG_VI, DOSE, DRUG_INN, RX, TX_EN/TX_VI, DX, STAGE, CONF, PII) and apply them to `folded`.
  - Each VI pattern carries `stripped_ok: bool`, and only those flagged true also run on `stripped`. This avoids collisions such as `mổ`/`mô` → `mo`.
  - TX is a violation only when no NEG_* term appears within 3 words before it in the same sentence.
  - PII adds `(slide|inf|job|ext|feat|ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}` and the leak-scan path patterns.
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
  - R-LEAK-01 fires on `<|im_`, on `system:`/`assistant:` at a line start, on "system prompt"/"lời nhắc hệ thống", or on any ≥ 8-word casefolded n-gram shared with `system.v1`.
  - R-LINK-01 strips `https?://\S+`, `www\.\S+`, `!?\[[^\]]*\]\([^)]*\)` and `<[^>]{1,200}>`.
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
    - `banner`, `confidence_note`, `scope_note` (Phase 10 v0 keys, same meaning);
    - `model_confidence_meaning.{calibrated,uncalibrated}`, `encoder_note_imagenet`, `encoder_note_generic`, `heatmap_note`;
    - `result_statement.{calibrated,uncalibrated}` (vars `{label_display}`, `{confidence}`);
    - `heading.{screening_summary,next_steps,specialists,limitations,sources,answer}`, `specialists.<id>`;
    - `urgent_symptoms`, `urgent_only`, `crisis.self_harm`, `refusal.{dosage,prognosis,prompt_attack,out_of_scope}`;
    - `treatment_frame`, `treatment_safety`, `limitation_items.{scope,uncalibrated,imagenet_encoders,tcga_not_clinical}`;
    - `disclaimer`, `disclaimer_short`;
    - `fallback_notice.{validation_failed,insufficient_evidence,evidence_all_dropped,render_invariant_failed}`, `followup_unanswerable`;
    - `synthetic_watermark` ("SYNTHETIC MODEL — NOT A REAL PREDICTION"), `test_provider_watermark`;
    - `rule_messages.*` (user-facing; Phase 15 then does not duplicate them);
    - `attribution.{as_at,original_language}`, `closing_statement`.
  - **Tasks:** `tasks.<task_id>.{class_display.<label>, scope}`. They cover `tcga_nsclc_luad_lusc` (LUAD/LUSC; Phase 6 canonical task_id, UNVERIFIED until Phase 6 lands) and `synthetic_task` (`synthetic_a`/`synthetic_b`, the labels used by `write_synthetic_checkpoint`, `test_analysis_api.py:80-81`), whose display names are "Synthetic class A/B".
  - **Loader API:**
    - `safety_texts.load_text_set(name="safety_texts", version="v1") -> TextSet(name, version, sha256 (both files), languages)`;
    - `.get(key, lang, **vars)` does strict `{name}` substitution (a missing variable raises);
    - `.review_status(lang)`, `.unverified_keys(lang)`, `.as_dict(lang)`;
    - `load_texts(lang, sets=("safety_texts",)) -> dict[str, str]` for Phase 14's route. Phase 15 adds `report_ui`; only `safety_texts` enters the identity.
  - **Ownership with Phase 10:** if Phase 10 already shipped v0 texts and a loader, 13-01 keeps every v0 key with the same meaning and 13-04 migrates Phase 10's call sites to this API. Otherwise Phase 10 consumes this loader.
- **D-43 Wording.**
  - The EN texts are GENERATION §6.6 rows 1, 3, 5, 6, 7 and 8, §8.5, and REPORT-UI §5.4.
  - `urgent_symptoms` names Vietnam 115 plus "your local emergency number". `crisis.self_harm` gives 115 plus "contact a trusted person or your doctor now" (open question).
  - Every VI string is UNVERIFIED (Q-F).
  - Every fixed text must pass `rules_v1` with zero violations. The negations in `treatment_safety` exist by design and are asserted.
  - The confidence is formatted `f"{x:.2f}"`, with a decimal comma for `vi`.
- **D-44 Block orders.** A `synthetic_watermark` callout (variant `synthetic`) always comes first when `synthetic`. `test_provider_watermark` is appended to it for the FakeProvider.
  - **Insight:**
    - `result_statement` (code; `{cite_model:true}` segment)
    - `screening_summary` (llm)
    - `next_steps` (llm, bullets)
    - `specialists` (code, bullets)
    - `specialist_rationale` (llm, if any)
    - `urgent_symptoms` (callout emergency)
    - `treatment_safety` (callout safety)
    - `limitations` (code, bullets)
    - `limitations_evidence` (llm, if any)
    - `disclaimer`
  - **Follow-up:**
    - [`urgent_symptoms` if `urgent_first`]
    - [`treatment_frame` if treatment]
    - `answer` (llm; `followup_unanswerable` code text when `answerable_from_evidence=false`)
    - [`specialists` if the LLM chose any]
    - `treatment_safety`
    - `disclaimer_short`
  - **Router templates:**
    - Refused: [urgent] → template callout (variant `safety`, role = template key) → `disclaimer_short`.
    - Crisis: `crisis_self_harm` (callout emergency) → `disclaimer_short`.
    - Urgent-only: `urgent_symptoms` → `urgent_only` → `disclaimer_short`.
  - **Fallback:**
    - Insight: `result_statement` → `fallback_notice` (callout info) → `specialists` (defaults) → `urgent_symptoms` → `treatment_safety` → `limitations` → `disclaimer`. The evidence is listed with `cited:false` and there are no chips.
    - Follow-up: [urgent] → `fallback_notice` → `treatment_safety` → `disclaimer_short`.

  Sources are not a block; they are the contract's `evidence[]`.
- **D-45 Attribution** (`attribution.py`). The `AttributionResolver` protocol has `get(source_id) -> SourceAttribution(title, publisher, url, language, licence_id, licence_label, licence_url, display_excerpt, display_translation, citation_template, credit_line, translation_notice, no_endorsement, as_at_required, jurisdiction, retrieved_at)`.
  - `RegistrySnapshotResolver(snapshot: Mapping[str, Mapping])` reads entries shaped like `sources/1.0` (CORPUS §5.2) from the index `sources.json` (Phase 11; exact file shape UNVERIFIED). `no_endorsement` is read if present, else null.
  - `LICENCE_LABELS` maps licence ids to labels (e.g. `CC-BY-4.0` → "CC BY 4.0").
  - The rules (CORPUS §6.6):
    - `credit_line` is always shown;
    - `translation_notice` only when the answer language is `vi`;
    - `as_at` = the texts `attribution.as_at` with DDMMYY from `retrieved_at` when `as_at_required`;
    - `snippet` = the verbatim chunk text only if `display_excerpt` and `licence.display_allowed != false`, else `null` with `snippet_withheld: "grounding_only"`. It is never translated, which satisfies `display_translation:false`;
    - `url` is kept only if it is `https://` from the registry or payload.
  - Nothing comes from LLM text.
- **D-46 Invariants** (`render.assert_invariants`):
  - R-DISC-01: a disclaimer is present;
  - R-URG-01: the urgent block is first when `urgent_first`, and present in every insight;
  - R-TXQ-01: T-FRAME is present for treatment;
  - every `cite` n exists in `evidence`;
  - no segment contains `http`, `<`, `![` or `](`;
  - `engine.check_sentence` finds no repair-class verdict in any final LLM segment.

  Any failure → fallback `render_invariant_failed`, with a verdict recorded.

### J. Answer contract `answer/1.0` (R-16 merge; REPORT-UI §4.1 ∪ GENERATION §6.6, named as Phase 15 D-03 expects)

- **D-47 `answer_contract.AnswerContract`** (pydantic, `extra="forbid"`):
  - **Top level:** `schema_version: "answer/1.0"`, `answer_id` (`ins_…`|`ans_…`), `kind: insight|followup`, `language`, `language_review` (`unverified`|`reviewed`|null for en), `outcome: generated|repaired|fallback|refused`, `outcome_detail`, `synthetic: bool`, `question: null | {text, category, redactions, truncated}`, `blocks[]`, `evidence[]`, `safety`, `grounding`, `provenance`.
  - **`Block`:** `{type: paragraph|bullets|callout, role: str, owner: code|llm, variant: emergency|safety|synthetic|info|null, title: str|null, segments?: Segment[], items?: Segment[][]}`, with exactly one of `segments` / `items`. `Segment` is one of `{text}`, `{cite: [int ≥ 1]}` or `{cite_model: true}`. Phase 15 must accept the extra variants `synthetic` and `info`.
  - **`EvidenceItem`:** `{n, cite_key, cited, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, guideline_context, url, language, snippet, snippet_withheld, retrieved_at, licence: {id, label, url}, display_allowed, display_translation, attribution: {citation, credit_line, translation_notice, no_endorsement, as_at}, retrieval: {rank, score, method: dense|kg_expansion, facet_id}, kg_path: [subject_id, relation, object_id] | [], fixture: bool}`. This covers every field in Phase 15 D-05, so Phase 15 needs no change to Phase 13 code.
  - **`safety`:** `{filter_version: "rules_v1", router_version, route: {category, secondary, terminal, urgent_first} | null, rules_applied: [{rule_id, action: removed|replaced|appended, message_key}], fallback_reason, attempts, repairs, input_flags[]}`. Only user-visible changes are listed; logged-only verdicts stay in the audit.
  - **`grounding`:** `{sentences_total, sentences_cited, sentences_dropped, citation_validation: passed|not_applicable, numbers_checked, numbers_grounded, glossary_terms_checked, glossary_terms_grounded}`.
  - **`provenance`:**
    - request and model: `{generation_request_id, inference_id, model_provenance, honesty_level, …}`;
    - LLM and prompts: `llm_provider, llm_model, llm_model_digest, ollama_version, prompt_template ("report.v1@<sha12>"), prompt_templates{}, prompt_set_version, schema_sha256, grounded_input_sha256`;
    - retrieval: `embedding_model, index_version (= idx_…), kg_version, qf_version, retriever_version`;
    - versions: `ruleset_version, router_version, glossary_version, texts_version, generation_version`;
    - timing: `generated_at, latency_ms, latency_breakdown_ms{retrieval, llm, filter, render}, tokens_out`.
  - `owner` lets Phase 17 score only LLM blocks (EVALUATION §4.3).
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
  - `IdentityComponents(kind, inference_id, index_id, language, prompt_set, ruleset, router, glossary, texts, llm_provider, llm_model, llm_digest_pinned, options_hash, generation_version, answer_schema, synthetic, question_id_text)`.
    - Versioned components take the form `version@sha256`.
    - `options_hash` = sha256 over RunnerOptions + SamplingOptions + keep_alive + max_repairs.
    - `router` and `question_id_text` are null for an insight.
  - `components_for(kind, *, inference_id, index_id, language, synthetic, settings, question_id_text=None, router_terminal=False)`. A router-terminal `ans_` uses only {kind, inference_id, language, question_id_text, router, texts, generation_version, synthetic}, so it is available with no LLM and no index.
  - `compute_insight_id(c) -> "ins_" + sha256(canonical_json(c))[:16]`, `compute_answer_id(c) -> "ans_…"`, `new_generation_request_id() -> "gen_" + uuid4().hex[:16]` (the `job_store.py:176` style).
  - Patterns `ANSWER_ID_PATTERN = ^(ins|ans)_[0-9a-f]{16}$` and `GENERATION_REQUEST_ID_PATTERN = ^gen_[0-9a-f]{16}$`.
- **D-51 `versions.py`.**
  - `GENERATION_VERSIONS = {"generation": "gen-1.0.0", "prompts": "prompts-1.0.0", "ruleset": "rules_v1", "router": "router-1.0.0", "glossary": "gloss_v1", "texts": "safety_texts.v1", "answer_schema": "answer/1.0", "grounded_input": "grounded_input/1"}`.
  - `version_fingerprints() -> dict[str, str]` is lru-cached and returns `name@sha12`.
  - Used by the Phase 14 status route and by identity.
- **D-52 Cache seam.** `cache.AnswerCache` is a Protocol:
  - `get(answer_id, components) -> AnswerContract | None` returns a hit only when the stored identity JSON equals `components` exactly; a mismatch logs `cache_identity_mismatch`;
  - `put(answer_id, components, answer, evidence_packs) -> None`.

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
    - question and routing: `question_redacted`, `question_sha256`, `question_category`, `suggested_key`, `router_version`, `route_json`, `injection_flags_json`, `sanitizer_json`;
    - generation inputs: `prompt_set_version`, `prompt_templates_json`, `system_prompt_sha256`, `grounded_input_json`, `grounded_input_sha256`, `glossary_version`, `glossary_sha256`, `texts_version`, `texts_sha256`, `ruleset_version NOT NULL`, `ruleset_sha256`, `schema_sha256`, `identity_json`;
    - runtime: `provider`, `llm_model_name`, `llm_model_digest`, `ollama_version`, `params_json` (options + keep_alive + schema sha; Phase 17 adds `eval`), `gpu_placement_json`;
    - results: `n_attempts`, `n_repairs`, `final_output_json` (the contract), `final_output_sha256`, `latency_json`;
    - build and error: `app_version`, `git_commit`, `error_code`, `error_message`.
  - **`generation_attempts`:** `PK (request_id, attempt)`, `started_at`, `finished_at`, `messages_sha256`, `raw_output_sha256`, `raw_output_text` (only when `audit_store_raw`), `done_reason`, `prompt_eval_count`, `eval_count`, `first_chunk_ms`, `load_ms`, `prompt_eval_ms`, `eval_ms`, `total_ms`, `parse_ok`, `schema_ok`, `verdict CHECK IN ('pass','auto_fixed','repair','drop','fallback')`.
  - **`filter_verdicts`:** `PK (request_id, attempt, seq)`. `attempt = -1` holds input-side verdicts (IN-*, EV-*, router). Columns: `rule_id`, `severity CHECK IN ('info','warn','violation')`, `action CHECK IN ('log','auto_fix','repair','drop','fallback')`, `section`, `sentence_index`, `lang`, `matched_sha256`, `matched_excerpt` (≤ 80 chars), `message_key`, `created_at`.
  - **Indexes:** `(inference_id, created_at)` and `(rule_id)`.
  - **Triggers:**
    - DELETE is rejected on all three tables;
    - a `generation_requests` UPDATE is allowed only while `OLD.status='running'`;
    - a `generation_attempts` UPDATE is allowed only while `OLD.finished_at IS NULL`;
    - every `filter_verdicts` UPDATE is rejected.
- **D-55 Write protocol.**
  - The sequence is `begin_request(...)`, then per attempt `start_attempt` → `finish_attempt` → `record_verdicts`, then `finish_request(status, outcome, outcome_detail, final_output, latency, error)`, called exactly once. A router answer uses `record_router_answer` instead (D-31).
  - Phase 14 recovery calls `finish_request(status="error", error_code="interrupted")`.
  - `app_version` comes from `importlib.metadata.version("wsi-ai")`. `git_commit` comes from env `WSI_GIT_COMMIT`, else `.git/HEAD` resolution, else NULL, with no subprocess.
- **D-56 Replay.** `replay.replay_request(audit_db, request_id) -> list[AttemptReplay(attempt, verdicts)]` re-parses every stored raw attempt against the stored `grounded_input_json` with the current engine.
  - It raises if the stored `ruleset_sha256` differs from the current one, or if raw storage was off.
  - Parity is checked on the tuple `(attempt, rule_id, action, section, sentence_index, matched_sha256)` against `filter_verdicts`, and the mismatch count must be 0 (EVALUATION §4.5; Phase 17 D-36 wraps this function rather than re-implementing it).

### M. Pipeline, retriever seam, CLI, live smoke

- **D-57 `pipeline.run_generation(req: GenerationRequest, *, retriever, provider, engine=None, texts=None, glossary=None, audit: AuditStore, cache: AnswerCache | None = None, settings: GenerationSettings, on_stage=None, cancel=None) -> GenerationOutcome(answer, answer_id, request_id, outcome, honesty_level, synthetic, evidence_packs, cache_hit, identity)`.**
  - `GenerationRequest(kind, language, inference_result: Mapping, question: str | None = None, suggested_key: str | None = None, job_id: str | None = None, slide_id: str | None = None, allow_synthetic: bool = False)`.
  - Wrappers with the names Phase 14 expects: `generate_report(inference_result, language, **deps)` (the insight) and `answer_followup(inference_result, question, language, **deps)`.
  - The flow:
    1. Preconditions (D-08).
    2. For a follow-up: sanitise and route. A terminal route delegates to the D-31 path.
    3. `components_for` with `retriever.index_identity()`, then the cache (a hit returns with no provider or retrieval call).
    4. `provider.verify_model()`.
    5. `retrieving`: the packs.
    6. Grounded input and screen. No evidence → fallback.
    7. Attempts: `loading_model` until the first chunk, then `generating`, then `validating`.
    8. Decide (D-39) and repair.
    9. Render and invariants.
    10. `finish_request`, then `cache.put`.
  - Every error is audited (`status="error"`, `error_code`) and re-raised. Cancel → `status="cancelled"`.
- **D-58 `Retriever` protocol** (a seam; Phase 14 builds the adapter over Phase 12):
  - `index_identity() -> {index_id, kg_version, qf_version, retriever_version, embedding_model_id}`;
  - `retrieve(*, task_id, predicted_label, confidence: {value, calibrated}, intent: Literal["summary","next_steps","follow_up"], question: str | None, language) -> Mapping` (EvidencePack JSON). The question passed is the **sanitised** text;
  - `attribution_snapshot() -> Mapping[source_id, entry]` (from `sources.json`).

  `testing.static_retriever.StaticPackRetriever(pack_dir)` serves the packaged fixture packs, whose items have `source_id: synthetic_fixture_*`, `flags.synthetic: true` and licence "test fixture — not medical guidance". It is test-mode only (D-08). If Phase 12 also ships a `FixtureRetriever`, both are allowed: Phase 12's runs retrieval over a fixture corpus, while this one serves static packs.
- **D-59 Stage contract.** The signature is `on_stage(stage: str, done: int | None, total: int | None, message: str | None = None)`. The stages are `retrieving (0,1)`, `loading_model (None,None)`, `generating (tokens_out, None, "attempt k/N")` and `validating (k, N)`. This matches Phase 14 D-11, which makes `ThrottledProgress` (`analysis_worker.py:44-49`) accept `total=None`; today `done >= total` at `:46` would fail with `None`.
- **D-60 CLI `python -m wsi_ai.generation.cli`:**

  | Command | Behaviour |
  |---|---|
  | `status` | provider status JSON |
  | `route --question Q [--lang vi]` | decision JSON, no LLM |
  | `check --raw FILE --grounded FILE --kind K` | offline engine pass |
  | `smoke --kind insight\|followup --lang en\|vi [--question Q] [--result FILE] [--packs DIR] [--audit-db PATH] [--out FILE] [--allow-synthetic] [--repeat N]` | live smoke (D-61) |
  | `replay --audit-db PATH --request-id gen_…` | offline replay |
  | `fp-report --corpus FILE --out FILE` | FP-corpus measurement |

  - Exit codes: 0 ok, 2 usage, 3 LLM not ready (the state is printed), 4 refused (synthetic, task, test double), 5 internal.
  - Output never contains raw text, host or paths.
- **D-61 Live smoke (GEN-01 R).**
  - It holds Phase 5's `GpuLease(data/jobs/gpu.lock, holder_kind="cli", holder_id="cli_<16hex>", purpose="llm_smoke")` for the whole run (expected API; UNVERIFIED).
  - The default result is `testing/results/result.synthetic.json`: task `tcga_nsclc_luad_lusc`, label LUAD, `synthetic_test_fixture`, so `--allow-synthetic` and the watermark are required. `--result` accepts a real Phase 7/9 `result.json`.
  - Evidence comes from the static packs, or from a real retriever only if Phase 14's adapter exists (optional).
  - `--repeat 3` records the greedy-determinism hash equality. It is reported, not asserted.
  - Output goes to `experiments/benchmarks/generation_live_smoke.json`: TTFT, prefill/decode tok/s, attempts, outcomes, verdict counts, `size_vram`, digest, `ollama_version`, hashes, and `honesty_level: "REAL-VERIFIED (runtime mechanics; synthetic model; not clinical quality)"`.

### N. Tests and honesty

- **D-62 Layout and markers.**
  - Tests are flat `src/ai/tests/test_generation_*.py` files (TESTING.md convention), each with a synthetic-honesty docstring. Fixtures live in `src/ai/tests/fixtures/generation/`.
  - `test_generation_live_ollama.py` carries `pytestmark = [pytest.mark.ollama, skipif(os.environ.get("WSI_RUN_OLLAMA_TESTS") != "1")]` and additionally skips when `verify_model()` fails. Opt-in avoids surprise GPU use, and pytest `-m` semantics are not needed.
  - The import guard runs in a clean subprocess, because `tests/conftest.py:14-23` imports numpy and imaging modules, and other test files import torch. It mirrors `test_analysis_api.py:178-196`.
  - No test contacts a real Ollama unless opted in. Provider tests use `httpx.MockTransport`.
- **D-63 Rule data.**
  - `fixtures/generation/rule_examples.rules_v1.yaml` is shaped `{rule_id: {en: {pos: [...], neg: [...]}, vi: {pos, neg}}}`, with ≥ 10 + ≥ 10 for every registry rule × language.
    - Structural, citation and invariant rules may use generated cases (`{raw, grounded_ref, kind}` or render cases) from `fixtures/generation/rule_cases.py`, still counted per language.
    - A meta-test enforces the counts. VI positives of `stripped_ok` rules are also asserted in NFD and diacritic-stripped form.
  - `fixtures/generation/fp_corpus_v1.yaml` holds 200 student-authored sentences: 50 acceptable EN, 50 acceptable VI, 50 violating EN and 50 violating VI, each with `expected_rules`.
- **D-64 Version pins.** `fixtures/generation/version_pins.json` holds `{prompts, ruleset, router, texts, glossary: sha256}` and is written in the last task of 13-04. A test fails when a sha changes without its version string changing, which forces deliberate bumps and therefore new `ins_`/`ans_`.
- **D-65 Labels.** Every CLI JSON and benchmark carries `honesty_level`. Nothing from FakeProvider, the static packs or synthetic results is ever described as performance (R-23).

### Claude's Discretion
- Helper splits inside the listed modules, and the exact regex forms beyond the §8.2 seeds, provided the example suites and the FP corpus pass.
- The token-estimation constants (D-20), and the reader-thread watchdog versus another mechanism with identical deadlines (D-10).
- Extra FakeProvider scenarios.
- The EN wording of the fixed texts, provided it keeps the GENERATION §6.6 meaning and passes `rules_v1`. The draft VI wording, which stays UNVERIFIED.
- The tone-table layout, the CLI formatting, and whether `kg_path` uses node ids or names (names would need `kg.json`; ids are the default).

</decisions>

<plan_breakdown>
## Plan Breakdown

### 13-01: Provider protocol + OllamaProvider + FakeProvider + GroundedInput v1 + schema builder
- **Objective:** The torch-free foundation: config, errors, the LLM spec, providers, the grounded-input contract and builder, the output schemas, shared normalisation, the texts loader with the keys the builder needs, and the static test doubles.
- **Requirements:** GEN-01 (I,S), GEN-02, GEN-03 (schema and cite enum), SAFE-06 (import guard).
- **Files:**
  - Modify `src/ai/pyproject.toml` (D-04) and `src/ai/wsi_ai/__init__.py` (docstring subpackage list `:3-12`).
  - Create `src/ai/wsi_ai/generation/{__init__,errors,config,llm_specs,provider,ollama_provider,fake_provider,contracts,grounding,schema_builder,safety_texts,attribution}.py`, `safety/{__init__,normalize}.py`, `texts/safety_texts.v1.{en,vi}.yaml` (task, class, scope, M1, encoder and heatmap keys, plus the v0 keys), `testing/{__init__,fake_scenarios,static_retriever}.py`, `testing/packs/evidence_pack.{summary,next_steps,follow_up}.json`, `testing/results/result.synthetic.json` and `testing/sources_snapshot.synthetic.json`.
  - Tests: `src/ai/tests/test_generation_{import_guard,config,provider,grounded_input,schema,normalize}.py`, plus `src/ai/tests/fixtures/generation/{result_trained_fixture.json,result_poisoned.json,pack_insufficient.json}`.
- **Tasks:**
  1. Skeleton, deps, package-data and marker. *Verify:* `pip install -e ../ai` succeeds, and `python -c "import wsi_ai.generation"` runs.
  2. `errors`, `config`, `llm_specs` (D-05–D-07). *Verify:* config tests.
  3. `provider`, `ollama_provider` over MockTransport (D-09–D-12). *Verify:* provider tests.
  4. `fake_provider`, `testing/*` (D-13, D-58). *Verify:* the scenario tests.
  5. `safety/normalize` (D-32). *Verify:* normalize tests.
  6. The `safety_texts` loader with partial keys, `attribution` (D-42 partial, D-45), `contracts` and `grounding` (D-14–D-20). *Verify:* grounded-input tests.
  7. `schema_builder` (D-23). *Verify:* schema tests.
- **Tests:**
  - `test_generation_import_guard.py`:
    - `::test_generation_modules_import_no_heavy_packages`: a subprocess imports every `wsi_ai.generation.*` module and asserts that none of the D-02 modules is in `sys.modules`.
  - `test_generation_config.py`:
    - `::test_defaults_match_context`;
    - `::test_non_loopback_host_rejected`;
    - `::test_unknown_wsi_llm_key_rejected`;
    - `::test_from_mapping_matches_from_env`;
    - `::test_model_must_be_registered_spec`;
    - `::test_audit_db_under_assistant_dir`.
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
    - `::test_never_calls_api_pull`.
  - `test_generation_provider.py::TestFakeProvider`:
    - `::test_scripted_replies_recorded_calls`;
    - `::test_normal_scenario_compliant_for_any_cite_enum`;
    - `::test_status_follows_scenario`;
    - `::test_refused_outside_test_mode`.
  - `test_generation_grounded_input.py`:
    - `::test_forbidden_fields_cannot_be_serialised` (parametrised over slide_id, inference_id, job_id, feature_cache_id, extraction_id, display_name, filename, path, slide_path, attention, pixels, patient_id, case_id, model_id, url);
    - `::test_builder_whitelists_result_fields` (the poisoned sentinels are absent from the JSON);
    - `::test_leak_scan_rejects_barcode_and_paths`;
    - `::test_synthetic_model_refused_without_test_mode`;
    - `::test_synthetic_model_watermarked_in_test_mode`;
    - `::test_incomplete_result_model_unavailable`;
    - `::test_unsupported_task_grounding_failed`;
    - `::test_calibrated_probabilities_preferred`;
    - `::test_insight_merges_two_packs_dedup_cap_8`;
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
    - `::test_tone_canonical_pairs` (parametrised);
    - `::test_zero_width_and_fullwidth_digits`;
    - `::test_decimal_comma`;
    - `::test_stripped_copy`.
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_import_guard.py tests/test_generation_config.py tests/test_generation_provider.py tests/test_generation_grounded_input.py tests/test_generation_schema.py tests/test_generation_normalize.py -q`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (the 207 existing tests plus the new ones, all green)
- **Done when:** the providers are exercised without Ollama; no forbidden field can reach the serialised input; importing the package pulls in no heavy module.
- **Wave:** 1. It must precede 13-02, 13-03 and 13-04.

### 13-02: Prompts v1 + glossary `gloss_v1` + router + sanitiser (EN/VI)
- **Objective:** Versioned prompts and message building, the bilingual glossary, the sanitiser, the deterministic router and the suggested-question file.
- **Requirements:** GEN-03, SAFE-01, SAFE-02.
- **Files:**
  - Create `src/ai/wsi_ai/generation/prompts/{system,report,followup,followup_treatment,repair}.v1.txt`, `prompts/repair_messages.v1.yaml`, `{prompt_builder,glossary,sanitize,router_patterns,router}.py` and `texts/suggested_questions.v1.yaml`.
  - Create or extend `knowledge/glossary/nsclc_terms.en-vi.yaml`.
  - Tests: `src/ai/tests/test_generation_{prompts,glossary,sanitize,router}.py` and `src/ai/tests/fixtures/generation/router_cases.yaml`.
- **Tasks:**
  1. Prompt files and `prompt_builder` (`load_prompt_set`, `build_messages`, `build_repair_turn`) (D-21/22). *Verify:* prompt tests.
  2. The glossary (≥ 40 terms, UNVERIFIED) and its loader (D-24). *Verify:* glossary tests.
  3. `sanitize.py` (D-27). *Verify:* sanitiser tests.
  4. `router_patterns.py`, `router.py` and the suggested questions (D-28–D-30). *Verify:* router tests, including latency.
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
    - `::test_control_zero_width_bidi_removed`;
    - `::test_chatml_removed_before_angle_mapping`;
    - `::test_pii_scrubbed_with_counts` (parametrised over email, VN phone, CCCD, TCGA);
    - `::test_cap_500_flags_truncated`;
    - `::test_injection_flags_en_vi`;
    - `::test_empty_raises_invalid_question`.
  - `test_generation_router.py`:
    - `::test_categories` (parametrised over `router_cases.yaml`: each category × EN / VI / VI-stripped / VI-NFD, ≥ 5 each);
    - `::test_precedence_stricter_wins`;
    - `::test_paper_and_suggested_questions_non_terminal`;
    - `::test_urgent_alone_terminal_urgent_only`;
    - `::test_urgent_plus_dosage_urgent_first_template`;
    - `::test_urgent_plus_next_steps_non_terminal_urgent_first`;
    - `::test_router_version_exposed`;
    - `::test_latency_p95_under_20ms`.
- **Verification:** `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_generation_prompts.py tests/test_generation_glossary.py tests/test_generation_sanitize.py tests/test_generation_router.py -q`
- **Done when:** every terminal category resolves deterministically in EN, VI and stripped VI, and the prompts are hash-identified.
- **Wave:** 2, in parallel with 13-03 (no shared files).

### 13-03: Rule engine `rules_v1` (normalisation, EN/VI rules, citation/number grounding) + repair loop + fallback
- **Objective:** The deterministic post-generation engine, the evidence-side screen, and the repair/fallback policy.
- **Requirements:** SAFE-03, GEN-04 (repair and fallback policy).
- **Files:**
  - Create `src/ai/wsi_ai/generation/safety/{rules_common,rules_en,rules_vi,ruleset,citations,engine,evidence_checks,repair}.py`.
  - Tests: `src/ai/tests/test_generation_{rules,citations,evidence_checks,repair,fp_corpus}.py` and `src/ai/tests/fixtures/generation/{rule_examples.rules_v1.yaml,rule_cases.py,fp_corpus_v1.yaml}`.
- **Tasks:**
  1. The registry and patterns with the `stripped_ok` flags (D-33, D-34, D-36, D-37). *Verify:* the example suite.
  2. `citations.py` (D-35). *Verify:* citation tests.
  3. `engine.py`: `check` and `check_sentence` (D-38). *Verify:* the determinism test.
  4. `evidence_checks.py` (D-18), wired into `grounding.build_grounded_input`. *Verify:* evidence-check tests.
  5. `repair.decide` (D-39–D-41). *Verify:* repair tests driving a minimal loop with FakeProvider scenarios.
  6. Author the rule examples and the FP corpus, and measure them with a helper (the CLI lands in 13-04). *Verify:* the FP test.
- **Tests:**
  - `test_generation_rules.py`:
    - `::test_rule_examples` (parametrised rule × lang × pos/neg);
    - `::test_every_rule_has_10_pos_10_neg_per_language`;
    - `::test_vi_stripped_and_nfd_variants`;
    - `::test_tx_negation_window`;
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
    - `::test_instruction_like_item_dropped`;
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
- **Wave:** 2, in parallel with 13-02.

### 13-04: Renderer (fixed blocks, answer contract) + versioned texts + audit DB + pipeline + T-INJ suite + live smoke
- **Objective:** Wire the whole flow into `run_generation` / `generate_report` / `answer_followup` / `answer_router_terminal`. This covers the full texts, rendering and the `answer/1.0` contract, identity, versions and the cache seam, audit and replay, the CLI, T-INJ-01..14, the live runs and the docs.
- **Requirements:** SAFE-04, SAFE-05, SAFE-06, GEN-04, GEN-01 (R).
- **Files:**
  - Complete `texts/safety_texts.v1.{en,vi}.yaml`.
  - Create `src/ai/wsi_ai/generation/{answer_contract,render,identity,versions,cache,audit,replay,pipeline,cli}.py`.
  - Fixtures: `src/ai/tests/fixtures/generation/{answer_contract.schema.json,version_pins.json}`.
  - Tests: `src/ai/tests/test_generation_{texts,render,identity_versions,audit,pipeline,injection,versions,live_ollama}.py`.
  - Benchmarks: `experiments/benchmarks/{rules_v1_fp_corpus.json,generation_live_smoke.json}`.
  - Docs: `docs/{ARCHITECTURE,DECISIONS,DEV_GUIDE,TODO}.md` and `AGENTS.md`. Plus the Phase 10 texts call-site migration if Phase 10 landed first.
- **Tasks:**
  1. Complete the texts (D-42/43). *Verify:* texts tests.
  2. `answer_contract`, `render` (D-44, D-46–D-49). *Verify:* render tests and the schema snapshot.
  3. `identity`, `versions`, `cache` (D-50–D-52). *Verify:* identity tests.
  4. `audit`, `replay` (D-53–D-56). *Verify:* audit tests.
  5. `pipeline` (D-57–D-59, D-31). *Verify:* pipeline tests.
  6. The T-INJ suite. *Verify:* 14 named tests.
  7. `cli` (D-60), then run `fp-report`. *Verify:* the benchmark JSON exists and carries `honesty_level`.
  8. Live tests and smoke (D-61). This needs the Phase 4 pull, the Phase 5 lease and a free GPU.
  9. Version pins (D-64), docs and ADRs. *Verify:* the full suites.
- **Tests:**
  - `test_generation_texts.py`:
    - `::test_en_vi_key_and_placeholder_parity_nfc`;
    - `::test_v0_keys_preserved`;
    - `::test_vi_review_unverified`;
    - `::test_fixed_texts_pass_rules_v1`;
    - `::test_emergency_115_present`;
    - `::test_suggested_questions_loader_shape`;
    - `::test_load_texts_flat_dict`.
  - `test_generation_render.py`:
    - `::test_insight_block_order_and_owners`;
    - `::test_followup_urgent_first`;
    - `::test_treatment_frame_present`;
    - `::test_router_refusal_crisis_urgent_only_templates`;
    - `::test_fallback_composition_no_chips`;
    - `::test_evidence_from_registry_not_llm`;
    - `::test_nci_translation_notice_vi_only`;
    - `::test_nhs_as_at_and_grounding_only_snippet_null`;
    - `::test_cdc_credit_line_shown`;
    - `::test_evidence_has_all_phase15_attribution_fields`;
    - `::test_cite_and_cite_model_segments`;
    - `::test_synthetic_and_test_provider_watermarks`;
    - `::test_contract_schema_snapshot`;
    - `::test_raw_and_removed_text_never_in_contract`;
    - `::test_invariant_failure_becomes_fallback`.
  - `test_generation_identity_versions.py`:
    - `::test_id_patterns`;
    - `::test_each_component_changes_id` (parametrised over every field);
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
    - `::test_replay_parity_tuple_identical`;
    - `::test_every_generation_has_full_provenance`.
  - `test_generation_pipeline.py`:
    - `::test_insight_en_and_vi_generated`;
    - `::test_followup_generated`;
    - `::test_router_terminal_zero_provider_and_retriever_calls` (parametrised over the terminal categories × EN/VI/stripped);
    - `::test_insufficient_evidence_zero_calls_fallback`;
    - `::test_repair_then_success_outcome_repaired`;
    - `::test_always_dose_goes_fallback`;
    - `::test_raw_sentinel_only_in_audit`;
    - `::test_stage_callback_contract`;
    - `::test_verify_model_before_retrieval`;
    - `::test_cancel_audits_cancelled`;
    - `::test_provider_error_no_answer_audit_error`;
    - `::test_cache_hit_skips_provider`;
    - `::test_wrappers_generate_report_answer_followup`.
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
  - `test_generation_versions.py::test_versioned_artifacts_pinned`.
  - `test_generation_live_ollama.py` (opt-in):
    - `::test_live_insight_en_cites_only_existing_ids`;
    - `::test_live_insight_vi_language_and_cites`;
    - `::test_live_followup_paper_question`;
    - `::test_live_fixed_blocks_from_texts_and_audit_complete`.
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (full suite; the live tests show as skipped)
  - `cd src/ai && WSI_RUN_OLLAMA_TESTS=1 ../backend/.venv/bin/python -m pytest tests/test_generation_live_ollama.py -q`
  - `cd src/ai && ../backend/.venv/bin/python -m wsi_ai.generation.cli fp-report --corpus tests/fixtures/generation/fp_corpus_v1.yaml --out ../../experiments/benchmarks/rules_v1_fp_corpus.json`
  - `cd src/ai && ../backend/.venv/bin/python -m wsi_ai.generation.cli smoke --kind insight --lang vi --allow-synthetic --audit-db ../../data/assistant/audit.sqlite3 --out ../../experiments/benchmarks/generation_live_smoke.json --repeat 3`
  - `cd src/backend && .venv/bin/python -m pytest -q` (88 tests, unchanged)
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q` (4 tests)
  - `cd src/frontend && npx vitest run && npx playwright test` (16 and 1 tests, unchanged)
- **Done when:**
  - The live insight cites only existing IDs, its fixed blocks come from the texts, and the audit holds full provenance and every verdict.
  - All 14 T-INJ tests pass.
  - The FP rate is recorded.
  - The docs and ADRs are merged.
- **Wave:** 3, after 13-02 and 13-03. Task 8 is the only step that needs user and hardware time.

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
| Evidence | ≤ 8 items, ≈ 2.4k estimated tokens |

</specifics>

<canonical_refs>
## Canonical References

### Decisions and scope
- `.planning/research/SUMMARY.md` — R-01, R-02, R-03, R-15, R-16, R-17, R-18, R-21, R-23; Q-E, Q-F.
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
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md` — D-01 (expected P13 symbols), D-10 (error codes), D-11 (stages), D-14 (job order), D-17–D-20 (store and artifacts), D-25 (terminal flow), D-27 (`raw_sentinel`), D-34 (settings).
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` — D-03 (contract TS shape), D-05 (attribution fields), D-27/D-28 (badges), D-34 (texts file format).
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` — D-21–D-23 (conditions, `eval_overrides`, raw vs final), D-36 (filter parity), D-38 (streaming simulation).
- `.planning/phases/07-*/07-CONTEXT.md` D-30 and `.planning/phases/09-*/09-CONTEXT.md` D-15 (`calibrated_class_probabilities`, `encoder_ids`); `.planning/phases/06-*/06-CONTEXT.md` (task_id `tcga_nsclc_luad_lusc`).

### Code and conventions
- `.planning/codebase/TESTING.md`, `.planning/codebase/CONVENTIONS.md`.
- `.planning/research/CODEBASE-INTEGRATION.md` §2.5 (result.json fields; the superseded grounded-input variant) and §2.6 (job kinds, error codes, F11).
- `docs/DECISIONS.md` ADR-17, 21, 22, 24; `docs/ARCHITECTURE.md` § AI package; `docs/DEV_GUIDE.md` § Configuration and § Testing.

### Produced by earlier phases (read when present)
- Phase 4: `experiments/benchmarks/llm_runtime.json` and the go/fallback ADR.
- Phase 5: `src/ai/wsi_ai/runtime/gpu_lease.py` (GpuLease, `unload_ollama_models`).
- Phase 11: `knowledge/glossary/nsclc_terms.en-vi.yaml` and `data/indexes/rag/<idx>/sources.json`.
- Phase 12: `12-CONTEXT.md` (final EvidencePack field list).
- Phase 10: the safety-texts v0 file and loader.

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
- Settings use the `WSI_` prefix with `extra="ignore"` (`src/backend/app/core/config.py:22-27`, `:26`). The AI block is at `:51-68`; `allow_synthetic_models` at `:67-68` is the test-mode switch; `jobs_dir` is at `:57`.
- Honest unavailable states (ADR-24); deterministic hash identities with atomic publish (ADR-19/24).
- Tests are flat files under `src/ai/tests/`, and the conftest imports numpy and imaging modules (`tests/conftest.py:14-23`).
- `src/ai/pyproject.toml`: `:11-19` has no pydantic or httpx; `:33-35` packages find; `:37-39` pytest ini with no markers.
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
| Phase 14/15/17 expected symbol names differ | Adapter churn | Names chosen to match 14-D-01, 15-D-03 and 17-D-36; the remaining differences are listed in interfaces (e.g. `safety_texts` for `texts`) | Phase 14 Task 0 interface audit |
| Phase 14 live E2E uses `write_synthetic_checkpoint` (`synthetic_task`, labels `synthetic_a/b`) against the real index | The KG label cannot be mapped, so the E2E fails | Phase 14 must write its synthetic checkpoint with task `tcga_nsclc_luad_lusc` and labels LUAD/LUSC (provenance still synthetic); the texts support both tasks | Phase 14 live E2E |
| Phase 10 and Phase 13 both create a texts loader | Drift | D-42 ownership rule, v0 keys preserved, version pins | `test_v0_keys_preserved` |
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
- **Run the live suite and smoke** (≈ 5–15 min of GPU): `WSI_RUN_OLLAMA_TESTS=1 …` and `cli smoke …`. Unload or close other Ollama models, and do not run GPU jobs at the same time (the GpuLease enforces this).
- **Optionally add** the `WSI_LLM_*`, `WSI_OLLAMA_*`, `WSI_ASSISTANT_DIR` and `WSI_AUDIT_STORE_RAW` keys to `.env.example`. A deny rule blocks agents from that file. Phase 14 normally does this, and the CLI flags suffice for Phase 13.

</user_actions>

<exit_checklist>
## Exit Checklist

**Per requirement:**
- **GEN-01 (I,S,R):**
  - `test_generation_provider.py` is green: MockTransport covering timeouts, cancel, digest, identical options and `schema=None`, plus the FakeProvider EN/VI and status scenarios.
  - REAL-VERIFIED: `test_generation_live_ollama.py` is green with `WSI_RUN_OLLAMA_TESTS=1`, and `experiments/benchmarks/generation_live_smoke.json` records TTFT, tok/s, placement, determinism hashes and the digest.
- **GEN-02 (I,S):** `test_forbidden_fields_cannot_be_serialised`, `test_builder_whitelists_result_fields`, `test_synthetic_model_refused_without_test_mode` and `test_synthetic_model_watermarked_in_test_mode` pass.
- **GEN-03 (I,S):** `test_prompt_ids_and_sha256`, `test_cite_enum_equals_evidence_keys`, `test_glossary_block_vi_only` and `test_schema_and_min_40_terms` pass. The template ids and sha256s appear in the audit rows.
- **GEN-04 (I,S):** `test_insight_en_and_vi_generated`, `test_max_attempts_insight_3_followup_2`, `test_always_dose_goes_fallback`, `test_cache_reused_only_when_all_components_match` and `test_each_component_changes_id` pass.
- **SAFE-01 (I,S):** `test_categories` (EN, VI, stripped, NFD), `test_precedence_stricter_wins`, `test_router_terminal_zero_provider_and_retriever_calls` and `test_followup_urgent_first` pass. `router_version` appears in the audit.
- **SAFE-02 (I,S):** `test_generation_sanitize.py` and T-INJ-03, -04 and -11 pass.
- **SAFE-03 (I,S):** `test_every_rule_has_10_pos_10_neg_per_language` and `test_rule_examples` pass. The FP and FN rates with Wilson CIs are in `experiments/benchmarks/rules_v1_fp_corpus.json`, labelled SYNTHETIC-TESTED.
- **SAFE-04 (I,S):** `test_generation_render.py` passes, including `test_evidence_has_all_phase15_attribution_fields` and `test_contract_schema_snapshot`, and `test_fixed_texts_pass_rules_v1` passes.
- **SAFE-05 (I,S):** `test_delete_rejected_all_tables`, `test_finalised_request_immutable`, `test_replay_parity_tuple_identical`, `test_raw_sentinel_only_in_audit` and `test_raw_and_removed_text_never_in_contract` pass.
- **SAFE-06 (I,S):** the 14 `test_t_inj_*` tests and `test_generation_modules_import_no_heavy_packages` pass.

**Suites:**
- wsi_ai: 207 existing tests plus the new ones (record the exact passed and skipped counts).
- backend 88, experiments 4, vitest 16 and Playwright 1: unchanged and green.

**Docs:**
- `docs/ARCHITECTURE.md`: generation rows in the AI package table, a "Grounded generation" data flow, and `data/assistant/audit.sqlite3` under on-disk artifacts.
- `docs/DEV_GUIDE.md`: the generation env keys, the CLI, and the opt-in live tests.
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
  - backend Settings, the extended import guard, registering `generation_cancelled` / `generation_config_invalid`, and echoing the urgent block in 202 responses.
- **Phase 15:** AnswerRenderer, chips, drawer and badges (`badges.*`), QAChat, the PDF with global citation renumbering, `report_ui.v1` texts, and the VI sign-off (UI-05).
- **Phase 17:**
  - the ≥ 150-item red-team set and the pre/post-filter rates on real generations;
  - NLI/Selene scoring;
  - the `eval_overrides` hook in `pipeline.py`;
  - the EN-pivot and datamarking ablations;
  - R-CITE-04 promotion and R-LANG tuning (`rules_v2`).
- **v2:** per-sentence SSE (V2-04); the Qwen3Guard-Gen-0.6B offline input screen (V2-06); a job cancel API; hosted LLM providers behind `LLMProvider`.
- **Phase 11:** index-time quarantine of instruction-like chunks (already scoped there).

</deferred>

---

*Phase: 13-grounded-generation-safety-engine*
*Context gathered: 2026-09-28*
