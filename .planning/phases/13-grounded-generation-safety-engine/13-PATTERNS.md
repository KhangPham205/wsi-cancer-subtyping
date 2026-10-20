# Phase 13: Grounded generation & safety engine - Pattern Map

**Mapped:** 2026-10-19
**Files analyzed:** 54 new/modified files (grouped: 23 test files share rows by family, prompt/text/fixture data files share rows)
**Analogs found:** 52 / 54 rows (31 exact, 17 role-match, 4 partial). 2 rows have no analog (file *content*, not conventions — see bottom).

Every analog path below was checked with `git ls-files -- <path>` (all tracked; none is a gitignored mirror) on branch `planning/phase13-clinicgraphrag`. Line numbers were read on 2026-10-19 from the landed tree (Phases 10/11/12 as-built + backend). Where 13-RESEARCH.md's drift table (rows 1–22) corrects 13-CONTEXT.md expectations, the corrections here agree with RESEARCH.

**Five things the planner must not copy:**
1. `experiments/spikes/ollamalib.py` is not product code — `ollama_provider.py` copies its shapes and never imports it (same rule as 11-PATTERNS/12-PATTERNS).
2. `runtime/gpu_session.py::gpu_session(device="cpu", …)` silently **skips** the lease (`gpu_session.py:117-119` `if not required:`). The CLI smoke must use `GpuLease` directly (RESEARCH row 9), not `gpu_session`.
3. There is no `paths.data_dir()` — the helper is `paths.data_root()` (`paths.py:120-123`, RESEARCH row 16). Every CONTEXT `data_dir()` reference reads as `data_root()`.
4. `WSI_ALLOW_SYNTHETIC_CORPUS == "1"` (`registry.py:159, 1115-1116`) governs corpus builds — it is **not** Phase 13's `allow_synthetic` (model provenance). Never confuse them (RESEARCH row 7).
5. Exit-code *numbers* differ per CLI family (knowledge `EXIT_UNAVAILABLE = 4` at `errors.py:57` vs `gpu_session.GPU_BUSY_EXIT_CODE = 5` at `gpu_session.py:49`). Scripts match on `error_code` strings (`gpu_busy`, `llm_unavailable`), never the number (AGENTS.md).

---

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| **Wave 1 — foundation (13-01)** | | | | |
| `src/ai/wsi_ai/generation/__init__.py` (MODIFY: add `GENERATION_PIPELINE_VERSION`) | config | — | itself `:1-5` + `src/ai/wsi_ai/knowledge/__init__.py` (12-PATTERNS versions+`__getattr__` row) | exact (self-extension) |
| `src/ai/wsi_ai/generation/errors.py` | model (exception hierarchy + `error_code_for`) | — | `src/ai/wsi_ai/knowledge/errors.py:71-100, 223-265` | exact |
| `src/ai/wsi_ai/generation/config.py` | config (env → frozen dataclass + plain mapping) | transform | `src/ai/wsi_ai/knowledge/settings.py:61-130` | exact |
| `src/ai/wsi_ai/generation/llm_specs.py` | config (code-reviewed pin table) | — | `src/ai/wsi_ai/features/encoder_specs.py` (11-PATTERNS spec-registry row) + `src/ai/wsi_ai/knowledge/embedders.py` spec dict | role-match |
| `src/ai/wsi_ai/generation/safety_texts.py` (MODIFY: extend v0 loader to v1 sets) | service (loader) | file-I/O | itself `:201-214` | exact (self-extension) |
| `src/ai/wsi_ai/generation/texts/safety_texts.v1.{en,vi}.yaml` (partial: task/class/scope/M1/encoder/heatmap keys) | curated data | — | `src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml:1-8` | exact |
| `src/ai/wsi_ai/generation/attribution.py` | service (resolver protocols) | transform | `src/ai/wsi_ai/knowledge/index_files.py:67-137` (snapshot shape) | role-match |
| `src/ai/pyproject.toml` (MODIFY: package-data only) | config | — | itself `:57-65` | exact (self-extension) |
| `src/ai/wsi_ai/__init__.py` (MODIFY docstring) | config | — | itself | exact (self-extension) |
| `src/ai/tests/conftest.py` (MODIFY: R-40 assistant guard) | test fixture | — | itself `:295-320` | exact (self-extension) |
| **Wave 1–2 — providers + grounded input (13-02)** | | | | |
| `src/ai/wsi_ai/generation/provider.py` | model (protocols + frozen dataclasses) | — | `src/ai/wsi_ai/knowledge/embedders.py:103-140` (protocol) | exact |
| `src/ai/wsi_ai/generation/ollama_provider.py` | service (Ollama HTTP client) | request-response | `src/ai/wsi_ai/knowledge/embedders.py:232-317` + `experiments/spikes/ollamalib.py:125-198` (shapes only) | exact |
| `src/ai/wsi_ai/generation/fake_provider.py` + `testing/fake_scenarios.py` | test support (scripted double) | batch | `src/ai/wsi_ai/retrieval/testing/synthetic.py:197-241` (`ScriptedQueryEmbedder`, `make_index`) | role-match |
| `src/ai/wsi_ai/generation/contracts.py` | model (pydantic forbid/frozen) | — | `src/ai/wsi_ai/retrieval/request.py:27-49` + `src/ai/wsi_ai/knowledge/payload.py:35-48` | exact |
| `src/ai/wsi_ai/generation/grounding.py` (incl. `EvidencePackIn`, `build_grounded_input`) | service (builder + read-model) | transform | `src/ai/wsi_ai/retrieval/evidence_pack.py:243-424` (fields) + `src/ai/wsi_ai/evidence_io.py:37-116` (hashing) | exact |
| `src/ai/wsi_ai/generation/schema_builder.py` | service (dynamic schema) | transform | `src/ai/wsi_ai/retrieval/evidence_pack.py:436-468` (`model_json_schema` snapshot discipline) | role-match |
| `src/ai/wsi_ai/generation/safety/__init__.py` + `safety/normalize.py` | utility (stdlib + thin wrapper) | transform | `src/ai/wsi_ai/text/normalize.py:112-232` | exact |
| `src/ai/wsi_ai/generation/testing/__init__.py` + `testing/fixture_retriever.py` | test support | batch | `src/ai/wsi_ai/knowledge/testing/__init__.py` + `retrieval/testing/synthetic.py` | role-match |
| `testing/packs/evidence_pack.{summary,next_steps,follow_up}.json` + `testing/results/result.synthetic.json` + `testing/sources_snapshot.synthetic.json` | test fixture (package data) | — | `src/ai/wsi_ai/retrieval/testing/corpus/**` + `src/ai/tests/fixtures/retrieval/` (12-PATTERNS) | role-match |
| **Wave 2 — prompts/router/sanitiser (13-03)** | | | | |
| `prompts/{system,report,followup,followup_treatment,repair}.v1.txt` + `prompts/repair_messages.v1.yaml` | curated data | — | none for prose content; file mechanics via `safety_texts.py:201-214` (`importlib.resources`) | **no analog (content)** |
| `src/ai/wsi_ai/generation/prompt_builder.py` | service (single-pass substitution + messages) | transform | `src/ai/wsi_ai/knowledge/canonical.py` (byte-exact discipline) + `retrieval/query_formulation.py` (pure build, 12-PATTERNS) | role-match |
| `src/ai/wsi_ai/generation/glossary.py` | service (loader wrapper) | file-I/O | `src/ai/wsi_ai/knowledge/glossary.py:82-131` | exact |
| `knowledge/glossary/nsclc_terms.en-vi.yaml` (MODIFY: extend terms) | curated data | — | itself (53 terms landed, RESEARCH row 8) | exact (self-extension) |
| `src/ai/wsi_ai/generation/sanitize.py` | service (pure scrub) | transform | `src/ai/wsi_ai/privacy.py:186-240` (scanner shape) + `text/normalize.py` | role-match |
| `src/ai/wsi_ai/generation/router_patterns.py` | utility (regex lexicons + version) | transform | `src/ai/wsi_ai/knowledge/dosage.py:32-79` | exact |
| `src/ai/wsi_ai/generation/router.py` | service (deterministic router) | transform | `src/ai/wsi_ai/knowledge/_index_checks.py` (ordered fail-closed chain, 12-PATTERNS) | role-match |
| `texts/suggested_questions.v1.yaml` | curated data | — | `safety_texts.v0.yaml` (file style) | role-match |
| **Wave 3 — rules + repair (13-04/13-05)** | | | | |
| `safety/rules_common.py` + `safety/rules_en.py` + `safety/rules_vi.py` | utility (pattern tables + version const) | transform | `src/ai/wsi_ai/knowledge/dosage.py:32-85` + `quarantine.py` (11-PATTERNS row) | exact |
| `safety/ruleset.py` | service (registry + fingerprint) | transform | `src/ai/tests/test_knowledge_version_pins.py:20-60` (pin discipline) | role-match |
| `safety/citations.py` | service (per-sentence checks) | transform | `src/ai/wsi_ai/retrieval/evidence_pack.py:468` (`assert_backed_facts`) + `knowledge/quotes.py:60` (`resolve_quote`) | role-match |
| `safety/engine.py` | service (pure deterministic check) | transform | `src/ai/wsi_ai/knowledge/canonical.py` (pure-function discipline) + `retrieval/provenance.py` (ordered chain, 12-PATTERNS) | role-match |
| `safety/evidence_checks.py` | service (input screens) | transform | `src/ai/wsi_ai/privacy.py:186-200` + `knowledge/guards.py` (11-PATTERNS row) | role-match |
| `safety/repair.py` | service (pure policy) | transform | none (new policy; shape from `retrieval/selection.py`, 12-PATTERNS partial) | partial |
| `fixtures/generation/{rule_examples.rules_v1.yaml,rule_cases.py,fp_corpus_v1.yaml,fixed_text_expected_hits.yaml}` | test fixture | — | `src/ai/tests/fixtures/knowledge/registries/*.yaml` + `test_privacy.py` parametrisation (11-PATTERNS) | role-match |
| **Wave 4 — texts/render/contract (13-06)** | | | | |
| `texts/safety_texts.v1.{en,vi}.yaml` (COMPLETE) | curated data | — | `safety_texts.v0.yaml` (file style); VI prose has no analog | partial |
| `src/ai/wsi_ai/generation/answer_contract.py` | model (pydantic forbid/frozen + snapshot) | — | `src/ai/wsi_ai/retrieval/evidence_pack.py:336-424` | exact |
| `src/ai/wsi_ai/generation/render.py` | service (code-owned blocks + invariants) | transform | `src/ai/wsi_ai/knowledge/report.py` (11-PATTERNS row) + `inference/results.py:60-88` (formatter call) | role-match |
| **Wave 4 — identity/audit (13-07)** | | | | |
| `src/ai/wsi_ai/generation/identity.py` | utility (hash ids) | transform | `src/ai/wsi_ai/knowledge/identity.py` (11-PATTERNS row) + `features/feature_store.py:66-105` | exact |
| `src/ai/wsi_ai/generation/versions.py` | config (version constants + fingerprints) | — | `src/ai/wsi_ai/text/normalize.py:39` (`TEXTNORM_VERSION`) + `test_knowledge_version_pins.py` | role-match |
| `src/ai/wsi_ai/generation/cache.py` | service (protocol + memory impl) | CRUD | `src/ai/wsi_ai/features/feature_store.py:215-234` (`find_feature_cache` None-on-miss) | role-match |
| `src/ai/wsi_ai/generation/audit.py` | service (SQLite store) | file-I/O + CRUD | `src/ai/wsi_ai/workers/job_store.py:136-176` | exact |
| `src/ai/wsi_ai/generation/replay.py` | service (offline parity) | batch | `src/ai/wsi_ai/evaluation/protocol.py:189-197` (`load_protocol` validate-then-return) | role-match |
| **Wave 5 — pipeline/CLI/suite (13-08a/13-08b)** | | | | |
| `src/ai/wsi_ai/generation/pipeline.py` | service (orchestrator) | batch | `src/ai/wsi_ai/retrieval/retriever.py:233-242` (`retrieve_with_trace`) + `datasets/download.py` (thin-engine, 11-PATTERNS) | role-match |
| `src/ai/wsi_ai/generation/cli.py` | controller (CLI) | request-response | `src/ai/wsi_ai/knowledge/cli.py:44-60, 503-520` + `src/ai/wsi_ai/knowledge/errors.py:298-342` (`run_cli`) | exact |
| `src/ai/tests/test_generation_*.py` (23 files) | test | — | `src/ai/tests/test_knowledge_import_guard.py:1-50` + `test_knowledge_version_pins.py` + `test_knowledge_live_ollama.py:1-40` + `test_retrieval_golden_packs.py:115-134` | exact |
| `fixtures/generation/{answer_contract.schema.json,version_pins.json}` + trained/poisoned/insufficient/fixture-source fixtures + `router_cases.yaml` | test fixture | — | `src/ai/tests/fixtures/retrieval/{evidence_pack.schema.json,packs}` + `fixtures/knowledge/version_pins.json` | exact |
| `experiments/benchmarks/{rules_v1_fp_corpus,generation_live_smoke}.json` | generated artifact | — | `experiments/benchmarks/qdrant_memory.json` (12-PATTERNS row) | role-match |
| Docs (`ARCHITECTURE/DECISIONS/DEV_GUIDE/TODO`, `AGENTS.md`) + ADR-46..48 | docs | — | `docs/DECISIONS.md` ADR-28/29 rows (RESEARCH Sources) | role-match |

---

## Pattern Assignments

### `generation/__init__.py` (MODIFY; config)

**Analog:** itself `src/ai/wsi_ai/generation/__init__.py:1-5` + `src/ai/wsi_ai/knowledge/__init__.py` (12-PATTERNS: docstring-only marker + version constants + lazy `__getattr__`).

```python
"""Generation-side (LLM/RAG) support modules.

Import-light on purpose: this package ``__init__`` imports no submodule, so the FastAPI process can
import ``wsi_ai.generation.safety_texts`` without pulling in anything heavier than PyYAML.
"""
```

**Adapt:** keep the import-light docstring; add `GENERATION_PIPELINE_VERSION = "gen-1.0.0"` only. No submodule imports, no `__getattr__` needed (generation has no lazy heavy deps — everything stays torch-free at import, unlike retrieval's qdrant/networkx).

---

### `generation/errors.py` (model, exception hierarchy)

**Analog:** `src/ai/wsi_ai/knowledge/errors.py:71-100, 223-265`.

**Base class with class-level `error_code` + reason** (`errors.py:71-100`):
```python
class KnowledgeError(RuntimeError):
    ...
    #: Exit code when no ``EXIT_BY_REASON`` entry matches.
    DEFAULT_EXIT: ClassVar[int] = EXIT_INTERNAL
    EXIT_BY_REASON: ClassVar[Mapping[str, int]] = {}
```

**Re-exported trio — same class objects, never redefined** (`errors.py:223-265`); Phase 13's `ModelUnavailableError` follows the same rule (CONTEXT D-07: existing code, never redefined):
```python
class IndexUnavailableError(KnowledgeError):
    error_code = "index_unavailable"
    REASONS = frozenset({"index_missing", "index_corrupt", "registry_missing"})
    DEFAULT_EXIT = EXIT_UNAVAILABLE
    EXIT_BY_REASON = {"index_corrupt": EXIT_INTEGRITY}
```

**Exit-code constants** (`errors.py:54-66`): `EXIT_OK = 0`, `EXIT_USAGE = 2`, `EXIT_INTEGRITY = 3`, `EXIT_UNAVAILABLE = 4`, `EXIT_INTERNAL = 5`; `GPU_BUSY_CODE = "gpu_busy"` (`:66`).

**Adapt:** mirror the module shape — docstring with the D-60 exit table (0/2/3/4/5), one base `GenerationError(RuntimeError)` with `error_code` + `public_message` class attributes (CONTEXT D-07 adds `public_message`; messages never include question/evidence/LLM text), the D-07 subclass tree, module-level `error_code_for(exc) -> tuple[str, str] | None` returning `None` for foreign exceptions. Stdlib-only module. Trap: do not copy `REASONS` frozensets — Phase 13 reasons are per-class `status_state`/`phase` attributes.

---

### `generation/config.py` (config, env → frozen dataclass)

**Analog:** `src/ai/wsi_ai/knowledge/settings.py:61-130`.

**CLI-flag resolver** (`settings.py:61-72`) — copy the shape for absolute-only `WSI_ASSISTANT_DIR`/`WSI_KNOWLEDGE_DIR` (raising Phase 5's `PathConfigError`, never re-implementing the rule):
```python
def resolve_dir_flag(value: str | os.PathLike[str]) -> Path: ...
```

**Frozen dataclass + `from_env` shape** (`settings.py:75-96`): `@dataclass(frozen=True)`, `from_env(cls, environ=None)` reading `os.environ` by default, unknown-key rejection:
```python
        unknown = sorted(k for k in env if k.startswith(KB_PREFIX) and k not in KNOWN_KB_KEYS)
        if unknown:
            raise ConfigError(f"Unknown setting {unknown[0]}.", reason="unknown_key")
```
plus the captured-env passthrough (`settings.py:110-124`) and the boolean property (`allow_synthetic_corpus`, `:128`).

**Loopback host** — delegate to `gpu_lease.resolve_ollama_host` (`gpu_lease.py:253-266`):
```python
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
def resolve_ollama_host(host: str | None = None) -> str: ...
```

**Adapt for D-05:** same shape with `WSI_LLM_*`/`WSI_OLLAMA_*` prefix, `KNOWN_ENV_KEYS` export, `from_mapping`/`to_mapping` inverse pair, `GenerationConfigError` on unknown keys (backend `Settings` uses `extra="ignore"` at `config.py:26` — deliberately different, so typos fail loudly here). Paths via `paths.data_root()` (`paths.py:120`) — **never `data_dir()`** — with `expanduser()` + absolute check. `allow_fixture_evidence` has no env/mapping key (R-45).

---

### `generation/llm_specs.py` (config, pin table)

**Analog:** `src/ai/wsi_ai/features/encoder_specs.py` spec-registry shape (11-PATTERNS: frozen spec dataclass + module dict + getter listing registered keys) + `OllamaEmbedder` digest-equality check (`embedders.py:306-317`: "`sha256:` digest prefix is stripped before comparing").

**Adapt for D-06:** frozen `LLMSpec(tag, digest, model_blob_sha256, size_bytes, licence, min_ollama_version, native_context)` + `LLM_SPECS` dict with the v1 K_M pin (digest `845dbda0…697e`, RESEARCH row 15). Digest compare strips `sha256:` + lowercases (spike `normalise_digest`, `ollamalib.py:61-67`). Pitfall P-1: reconcile `min_ollama_version` floor (0.5.0) with the measured 0.32.4 server at execution; record in ADR-46.

---

### `generation/safety_texts.py` (MODIFY; loader extension)

**Analog:** itself — extend in place, no second loader (RESEARCH row 5, OQ-8).

**Key block — 12 v0 keys** (`safety_texts.py:26-43`):
```python
SAFETY_TEXTS_SCHEMA = "safety-texts/0"
LANGUAGES = ("en", "vi")
#: The 12 v0 keys in Phase 13's v1 dotted spelling, so v0 -> v1 needs no rename (D-45).
REQUIRED_V0_KEYS: tuple[str, ...] = (
    "banner", "scope_note", "confidence_label", "confidence_note",
    "model_confidence_meaning.uncalibrated", "model_confidence_meaning.calibrated",
    "heatmap_note", "heatmap_caption", "contribution_note", "gallery_note",
    "encoder_note_imagenet", "synthetic_watermark",
)
```

**Loader mechanics to reuse** (`safety_texts.py:201-214`): `importlib.resources` read of `texts/safety_texts.{version}.yaml`, `yaml.safe_load`, `SafetyTexts(data, raw, expect_v0_keys=(version == "v0"))`. **Accessor contract to extend** (`:158-198`): strict `get(key, lang, **vars)` via `_StrictVars`, `as_dict`, `review_status`/`unverified_keys`, `allowed_negations`/`allowed_data_terms`, 16-hex `sha256` over file bytes (`:131, 151-153`).

**Adapt for D-42:** add `load_text_set(name="safety_texts", version="v1") -> TextSet` (multi-file sha over both languages) and `load_texts(lang, sets=…)` flat dict for Phase 14's route; keep every v0 key with the same meaning (`test_v0_keys_preserved`). The v0 file header is `safety-texts/0` / `texts-0.1.0` / `review.vi: UNVERIFIED` (`safety_texts.v0.yaml:1-8`) — the `texts/1.0` header sketch in D-42 is for the new v1 files only. Backend route shape at `assistant.py:23-41`, loaded at startup `main.py:36`.

---

### `generation/attribution.py` (service, resolvers)

**Analog:** `src/ai/wsi_ai/knowledge/index_files.py:67-137` (`SNAPSHOT_SCHEMA = "sources-snapshot/1.0"`, `SourcesSnapshot` with `registry_schema_version: Literal["sources/1.0"]`, `corpus_id`, `corpus_version`, `labels`, `sources: dict[str, SnapshotEntry]`).

**Adapt for D-45:** `AttributionResolver` protocol + `RegistrySnapshotResolver(snapshot: Mapping)` reading that exact shape; `FixtureResolver` over packaged `testing/sources_snapshot.synthetic.json`. Licence-label map, `display_allowed` + licence-permission both required for snippets, `notice_required → display_translation true + translation_notice` (VI only).

---

### `generation/provider.py` (model, protocols + frozen dataclasses)

**Analog:** `src/ai/wsi_ai/knowledge/embedders.py:103-140` (protocol with `verify() -> Status`, `embed_queries(texts) -> np.ndarray`).

**Adapt for D-09:** frozen dataclasses `ChatMessage/RunnerOptions/SamplingOptions/ChatProgress/ChatResult/ProviderIdentity/ProviderStatus/CancelToken`; `LLMProvider` Protocol with `status/verify_model/chat(schema: dict | None)/placement/unload`; `make_provider(settings)`. One frozen `RunnerOptions` per instance (Pitfall P-3).

---

### `generation/ollama_provider.py` (service, HTTP client)

**Analog A (product pattern — copy):** `src/ai/wsi_ai/knowledge/embedders.py:232-317` — `_ALLOWED_PATHS = frozenset({"/api/tags", "/api/embed"})` (`:232`), injectable `transport: httpx.BaseTransport | None = None` (`:262`), allowlist-first request core (`:284-296`), digest-prefix-strip verify (`:306-317`).

**Analog B (shapes only — never import):** `experiments/spikes/ollamalib.py:125-198` — `transport`-injectable client (`:128-137`), allowlist-first `_request` (`:141-152`), `version/tags/ps` readers (`:165-172`), `chat_stream` with `format` omitted when None + `keep_alive` (`:175-198`).

**Adapt for D-10/D-11:** `httpx.Client(trust_env=False)`, `Timeout(connect=2, read=first_chunk, write=10, pool=2)`; reader-thread + queue with first-chunk/idle/total deadlines, 0.5 s cancel poll, injectable clock/sleep; `verify_model()` → module-level `verify_ollama_model(...)` (Phase 17 judge reuse); `probe()` one GET each of `/api/version|tags|ps`, never POST. Never send `num_gpu`/`use_mmap`, never `/api/pull` (spike `unload` uses `/api/generate` keep_alive 0 — `ollamalib.py:278-279` — but Phase 13 delegates unload to `gpu_lease.unload_ollama_models`, D-12, lazy import).

---

### `generation/fake_provider.py` + `testing/fake_scenarios.py` (test doubles)

**Analog:** `src/ai/wsi_ai/retrieval/testing/synthetic.py:197-241` (`ScriptedQueryEmbedder`, `make_index`) + knowledge `testing/__init__.py` docstring-only marker ("Never imported by production code paths", 12-PATTERNS).

**Adapt for D-13:** `FakeProvider(scenario: str | Sequence[FakeReply] | Callable)` recording `calls`; `FAKE_SCENARIOS` dict with the D-13 scenario list; `normal` callable reads kind/language/cite-enum from schema and returns compliant E1-citing JSON. Import-guard test asserts production never imports `wsi_ai.generation.testing`.

---

### `generation/contracts.py` (model, pydantic contracts)

**Analog A:** `src/ai/wsi_ai/retrieval/request.py:27-49` — `model_config = ConfigDict(extra="forbid", frozen=True)` on `ConfidenceInput`/`RetrievalRequest`; module docstring states what is excluded (`request.py:4`).

**Analog B:** `src/ai/wsi_ai/knowledge/payload.py:35-48` — `PAYLOAD_SCHEMA`, `TOPICS` pinned equal to registry, `_Model` with forbid/frozen.

**Adapt for D-14:** `GroundedInput` (+ `TaskBlock/ModelOutputBlock/EvidenceItem/KGFact/QuestionBlock`) and shared `SanitizedQuestion/RouteDecision/Glossary/GlossaryTerm`, all forbid/frozen, round-tripping via `model_dump(mode="json")`/`model_validate` (R-35).

---

### `generation/grounding.py` (service, builder + read-model)

**Analog A (fields):** `src/ai/wsi_ai/retrieval/evidence_pack.py:243-424` — `PackMetadata` with always-present-nullable `url: str | None = None` + `jurisdiction` (`:243-265`), `PackFlags.synthetic: StrictBool` "comes from `is_fixture_source`" (`:283-286`), `EvidencePack.schema_version: Literal["evidence-pack/1.0"]` (`:339`), `with_hash()` excluding `timings_ms` + self (`:412-421`), `load_pack` hash check + `assert_backed_facts` (`:455-468`).

**Analog B (hashing):** `src/ai/wsi_ai/evidence_io.py:37-116` — `canonical_json_bytes` (`:37`), `sha256_hex` (`:50`), `pack_content_sha256` (`:55`), `evidence_json_bytes` with canonical intent order (`:93-116`). **Never** `write_evidence_json`/`read_evidence_json` (`:124-161`) — AST-forbidden (D-02).

**Callee signatures (all verified):** `model_confidence(result)` (`results.py:46`), `format_confidence_percent` (`results.py:60`), `is_fixture_source(source_id, flags)` (`registry.py:1104-1113`, casefold prefix `synthetic_`/`evalfixture_` at `:158`), `scan_public_payload(grounded_dict, url_fields=())` (`privacy.py:240`), `INFERENCE_ID_PATTERN` (`results.py:30`), `PROVENANCE_TRAINED/SYNTHETIC` (`checkpoint.py:67-69`), `INFERENCE_PIPELINE_VERSION = "1.1.0"` (`results.py:31`).

**Adapt for D-15–D-20:** `EvidencePackIn` (pydantic, `extra="ignore"`); whitelist builder; `evidence_packs_sha256 = sha256(evidence_json_bytes(packs))`; markup pass via `neutralise_markup(strip_urls=True)`; anchored `wsi_ai.privacy` leak scan + local `(ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}` extension; per-intent 4+4 quota round-robin; `ceil(chars/4)` / `ceil(chars/2.5)` VI-aware estimate. Refinement (RESEARCH row 12): `publisher/language/retrieved_at` are non-null `min_length=1` in as-built packs — the snapshot-fallback path applies only to the lenient read-model against hand-written fixtures. Conformance gates at `test_retrieval_golden_packs.py:115-134` (`importorskip("wsi_ai.generation.grounding")`, `EvidencePackIn` attribute) must turn green.

---

### `generation/schema_builder.py` (service, dynamic schema)

**Analog:** `src/ai/wsi_ai/retrieval/evidence_pack.py:436-468` (`dump_pack`/`load_pack`/`assert_backed_facts`) — the snapshot discipline: `model_json_schema()` pinned in fixtures, `test_contract_regression_pins.py` measured-literal rule (12-PATTERNS).

**Adapt for D-23:** fully-inlined schema, `language` enum, dynamic `cites.items.enum = ["M1","E1"…]`, specialists enum; `schema_sha256` recorded. Output models forbid-extra; counts checked by R-STRUCT-01, not pydantic.

---

### `safety/__init__.py` + `safety/normalize.py` (utility)

**Analog:** `src/ai/wsi_ai/text/normalize.py:39-232` — `TEXTNORM_VERSION = "textnorm-1.0.0"` (`:39`), `nfc/strip_invisible/unify_hyphens/collapse_ws/clean_text/canonical_vi_tones/fold` (`:112-150`), `alias_key/stripped_alias_key/alias_keys/ALIAS_LANGUAGES` (`:169-228`).

**Adapt for D-32:** thin `normalize_for_rules(s) -> NormalizedText(nfc, folded, stripped)` composing the shared module (no second tone table) + rule-local NFKC digits and decimal-comma; `neutralise_markup(s, strip_urls=False)` shared by sanitiser + builder.

---

### `generation/testing/*` + fixture packs/results/snapshot (test support + data)

**Analog:** `src/ai/wsi_ai/retrieval/testing/` (`synthetic.py:197-241`, corpus under `testing/corpus/`) + `src/ai/wsi_ai/knowledge/testing/__init__.py` marker + package-data `"wsi_ai.retrieval" = ["testing/corpus/**/*"]` (`pyproject.toml:59`).

**Adapt for D-58:** `FixtureRetriever(pack_dir)` serving top-level `synthetic: true` packs with `synthetic_fixture_*` items; extend package-data to `prompts/*.txt`, `prompts/*.yaml`, `testing/*.json`, `testing/packs/*.json`, `testing/results/*.json` (RESEARCH row 17 — the only remaining D-04 delta).

---

### `generation/prompt_builder.py` + prompt files (service + data)

**Analog (mechanics):** `src/ai/wsi_ai/knowledge/canonical.py` byte-exact discipline + `retrieval/query_formulation.py` pure-build shape (12-PATTERNS: single-pass substitution, deterministic output).

**File mechanics:** `importlib.resources` reads like `safety_texts.py:201-214`.

**Adapt for D-21/D-22:** single-pass `re.sub(r"\{\{([A-Z_]+)\}\}", …)`, leftover-placeholder raise, exactly one `<grounded_input>` block; `PROMPT_SET_SHA256` over every prompt file + `repair_messages.v1.yaml`; repair turn carries only latest failed output; `build_messages` has **no history parameter**. Prose content: **no analog** — executor drafts from GENERATION §6.1–6.4 via CONTEXT D-21.

---

### `generation/glossary.py` + glossary file edit (service + data)

**Analog:** `src/ai/wsi_ai/knowledge/glossary.py:59-131` — `_Model` base (`:59`), `GlossaryTerm`/`GlossaryFile` with `glossary_version: pattern ^gloss_v\d+$` (`:71-86`), `load_glossary_file(path)` raising `RegistryError` on non-NFC/dup-id/dup-vi/>300-char (`:112-131`).

**Adapt for D-24:** `load_glossary(knowledge_dir)` wraps `load_glossary_file` and converts to the 13-01 `Glossary` type; `GLOSSARY_VERSION = "gloss_v1"` equality assert; `{{GLOSSARY_BLOCK}}` sorted `en → vi` for VI only. File already holds 53 terms (≥40 satisfied, RESEARCH row 8) — work reduces to wrapper + block; keep the ≥40/NFC/uniqueness asserts as regression guards.

---

### `generation/sanitize.py` (service, pure scrub)

**Analog:** `src/ai/wsi_ai/privacy.py:186-240` — `scan_public_payload(obj, *, url_fields=(), …)` walks JSON-like payloads and returns de-duplicated sorted findings carrying pointer + kind only (`privacy.py:186-200`); anchored patterns `TCGA_BARCODE` (`:53`), `GDC_UUID` (`:59`), `INTERNAL_ID` (`:65`), `URL_OR_DOI` (`:68`), `PATH_LIKE` (`:83`).

**Adapt for D-27:** the 8 ordered steps over `wsi_ai.text.normalize` + `neutralise_markup` + `wsi_ai.privacy` patterns; PII → `[redacted]`; 500-char cap; `InvalidQuestionError` on empty; injection flags to audit only. Trap: the unanchored GENERATION §8.2 path regex is never used (fires on `EGFR/ALK/ROS1`, NCI URL — RESEARCH Pitfall P-4).

---

### `generation/router_patterns.py` (utility, lexicons)

**Analog:** `src/ai/wsi_ai/knowledge/dosage.py:32-85` — `DOSAGE_RULES_VERSION = "dose-1.0.0"` (`:32`), module-level `re.compile` EN/VI pattern tuples (`:41-79`: `DOSE_PATTERNS = EN + VI`), `DRUG_LEXICON` frozenset (`:85`).

**Adapt for D-29:** EN/VI/folded/stripped lexicons + `INJECTION_PATTERNS` (the one table shared by sanitiser, router `prompt_attack`, D-18 screen); `stripped_ok` per-pattern flag (Pitfall P-5). Lexicon *content*: no analog — from GENERATION §7 via CONTEXT D-29.

---

### `generation/router.py` (service, deterministic router)

**Analog:** `src/ai/wsi_ai/knowledge/_index_checks.py` ordered fail-closed check list (12-PATTERNS: first match wins, deterministic order) + `features/feature_store.py:179-196` check shape.

**Adapt for D-28–D-31:** precedence chain, terminal categories with zero LLM calls, `urgent_first` handling incl. urgent-alone terminal `urgent_only`; `ROUTER_VERSION = "router-1.0.0"`; `route_question(q, language)` with both lexicons always running; p95 < 20 ms test. `ThrottledProgress.__call__(stage, done, total)` at `analysis_worker.py:44-49` informs the stage-callback shape (D-59; note `done >= total` at `:46` breaks on `None` — Phase 14 fixes, do not copy the comparison).

---

### `safety/rules_{common,en,vi}.py` (utility, pattern tables)

**Analog:** `src/ai/wsi_ai/knowledge/dosage.py:32-85` (above) + `quarantine.py` (11-PATTERNS row: version constant pinned to source sha via `test_knowledge_version_pins.py:20-60`).

**Adapt for D-34:** GENERATION §8.2 seeds verbatim except PII; R-PII-01 over `wsi_ai.privacy.{TCGA_BARCODE, PATH_LIKE, GDC_UUID, INTERNAL_ID}` + `(ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}`; TX negation window (3 words); `stripped_ok` flags; `privacy.py:17-19` documents why `\b` is avoided after `_` — same concern for token rules. Rule *bodies*: no analog beyond the §8.2 seeds.

---

### `safety/ruleset.py` (service, registry + fingerprint)

**Analog:** `src/ai/tests/test_knowledge_version_pins.py:20-60` — `_SINGLE_FILE_PINS` mapping version constant → (relpath, module), sha-over-file-bytes comparison, same-commit bump rule.

**Adapt for D-33:** `RULESET_VERSION = "rules_v1"`, `RULESET_SHA256` over sorted (path, bytes) of every behaviour-input file (incl. shared `text/normalize.py` + `privacy.py`) via `importlib.resources`; `ROUTER_SHA256` over its 5-file set; glossary keeps separate `glossary@sha`. Meta-test fails on unlisted new files under `safety/`.

---

### `safety/citations.py` + `safety/engine.py` + `safety/evidence_checks.py` (services)

**Analogs:** `assert_backed_facts` (`evidence_pack.py:468`) for the backed-facts invariant; `resolve_quote` (`quotes.py:60`) for NFC-quote discipline; `privacy.py:186-200` + `knowledge/guards.py` (11-PATTERNS: findings carry pointer + kind, never text) for the D-18 screens; `retrieval/provenance.py` ordered-chain shape (12-PATTERNS) for the engine.

**Adapt for D-35–D-38:** R-CITE-02 section rules, R-CITE-03 number regex `(?<![\w-])\d+(?:[.,]\d+)?\s?%?(?![\w])` (excludes `p40`, `TTF-1`), R-CITE-04 log-only; VI-share thresholds; R-LEAK-01 literals + line-start roles + 8/12-gram overlap; R-LINK-01 auto-fix order (LEAK runs pre-fix); `Verdict` shape; `check` + `check_sentence` with < 10 ms target. Engine ordering itself: no analog (partial).

---

### `safety/repair.py` (service, pure policy)

**Analog (partial):** `src/ai/wsi_ai/retrieval/selection.py` (12-PATTERNS: deterministic multi-pass budget algorithm — the *shape* of a pure deterministic policy function, not the policy).

**Adapt for D-39–D-41:** `decide(check, attempt, max_repairs, kind)` with 3/2 attempt caps, hard-violations-never-dropped, last-attempt CITE-only drop, `feedback_lines` as `- [<rule_id>] <section>[<idx>]: <message>` from `repair_messages.v1.yaml`, never echoing matched text. Policy content: no analog — from CONTEXT.

---

### `generation/answer_contract.py` (model)

**Analog:** `src/ai/wsi_ai/retrieval/evidence_pack.py:336-424` — forbid/frozen `_Model` (`:82`), `Literal` schema version (`:339`), `with_hash` recompute discipline, `load_pack` hash validation (`:455-468`).

**Adapt for D-47–D-49:** forbid `AnswerContract` with blocks/segments/evidence/safety/grounding/provenance; `model_json_schema()` snapshot at `fixtures/generation/answer_contract.schema.json`; raw text never in the contract; Phase 15 D-03 deltas applied.

---

### `generation/render.py` (service, blocks + invariants)

**Analog A:** `src/ai/wsi_ai/knowledge/report.py` (11-PATTERNS: report writer; committed output carries counts/metadata only; honesty labels from `run_manifest.py:36` `HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")`).

**Analog B:** `format_confidence_percent` (`results.py:60-88`) — the only confidence formatter (R-44); AST test forbids local formatting.

**Adapt for D-43/D-44/D-46:** R-34 block order, watermarks, registry-sourced evidence rendering, `assert_invariants` (R-DISC-01/R-URG-01/R-TXQ-01/cite-subset/no-`http`-`<`/LLM-segment re-check); `render_router_answer` + `render_urgent_block` for Phase 14.

---

### `generation/identity.py` + `versions.py` + `cache.py` (identity/seam)

**Analog A:** `src/ai/wsi_ai/knowledge/identity.py` two-level hash identity (11-PATTERNS) + `features/feature_store.py:66-105` (`FeatureCacheIdentity`: frozen dataclass, `to_dict()`, `feature_id()` = prefix + sha[:16]).

**Analog B (id patterns):** `JOB_ID_PATTERN = re.compile(r"^job_[0-9a-f]{16}$")` (`job_store.py:33`) + `"job_" + uuid4().hex[:16]` (`:176`).

**Analog C (pins):** `TEXTNORM_VERSION` (`normalize.py:39`) + `test_knowledge_version_pins.py`.

**Adapt for D-50–D-52:** `IdentityComponents` with the five retrieval components from `index_identity()` (`retriever.py:219-231`, superset incl. `retrieval_signature` from `canonical.py:48-59`); `ins_/ans_/gen_` ids with `ANSWER_ID_PATTERN`/`GENERATION_REQUEST_ID_PATTERN`; `GENERATION_VERSIONS` + lru-cached `version_fingerprints()`; `AnswerCache` Protocol with `evidence_sha256` keyword; `MemoryAnswerCache`. Phase 13 writes no answer files (Phase 14 owns `FileAnswerCache`).

---

### `generation/audit.py` (service, SQLite store)

**Analog:** `src/ai/wsi_ai/workers/job_store.py:136-176` — parent-dir creation (`:138`), short-lived connections + WAL + `busy_timeout=30000` (`:143-151`), `BEGIN IMMEDIATE` multi-row writes (`:154-162`), `"job_" + uuid4().hex[:16]` ids (`:176`).

**Adapt for D-53–D-55:** `AuditStore(db_path)` under `<assistant_dir>/audit.sqlite3`; three tables + indexes + immutability triggers (no DELETE; updates only while running/unfinished); `begin_request/start_attempt/finish_attempt/record_verdicts/finish_request` + `record_router_answer` + `finish_orphaned`; `user_version` migrations, newer-DB refusal; `app_version` via `importlib.metadata`, `git_commit` via env/`HEAD` (no subprocess). Trap: never `atomic_publish_dir`-style replace-publish for the DB (`patch_manifest.py:161-169` replaces — 11-PATTERNS trap #1).

---

### `generation/replay.py` (service, offline parity)

**Analog:** `src/ai/wsi_ai/evaluation/protocol.py:189-197` (`load_protocol`: read bytes → `yaml.safe_load` → `validate_protocol` → raise-or-return) + `validate_*` returning `sorted(problems)` (`protocol.py:186`).

**Adapt for D-56:** `replay_request(audit_db, request_id)` re-parses stored raw attempts with the current engine; sha-mismatch/raw-off refusal; verdict-tuple + decision parity checks with 0 mismatches.

---

### `generation/pipeline.py` (service, orchestrator)

**Analog A:** `src/ai/wsi_ai/retrieval/retriever.py:233-242` (`retrieve_pack`/`retrieve_with_trace`: validate → run → return pack + trace; thin orchestration over stage functions).

**Analog B:** `src/ai/wsi_ai/datasets/download.py` engine-behind-thin-CLI shape (11-PATTERNS) — pure engine functions called by `cli.py`.

**Error classification:** `classify_error` at `analysis_worker.py:215` with torch-backed imports at `:137` — Phase 13 calls `errors.error_code_for` first (D-07), never importing torch-backed modules.

**Adapt for D-31/D-57–D-59:** `run_generation` 10-step flow with `route_fn` keyword-only (default `router.route_question`); `generate_report`/`answer_followup`/`answer_router_terminal` wrappers; every error audited and re-raised; `on_stage` contract matching Phase 14 D-11.

---

### `generation/cli.py` (controller)

**Analog A (CLI shape):** `src/ai/wsi_ai/knowledge/cli.py:44-60, 503-518` — `build_parser()` with `prog="python -m wsi_ai.knowledge.cli"` (`:47`), `main(argv) -> int` returning ints (never raising SystemExit in-process, so the Phase 14 stub can call it).

**Analog B (JSON contract):** `run_cli(command, body, *, paths)` (`errors.py:298-342`) — exactly one `{ok, command, error{code,reason,message}|null, paths{…}}` object on stdout, logs on stderr.

**Lease + paths:** `GpuLease(lock_path, *, holder_kind, holder_id, purpose)` (`gpu_lease.py:133-158`) held for the whole smoke + `unload_ollama_models(host)` before first call (`:303-315`); `--out` confinement via `paths.assert_run_dir_allowed` (`paths.py:208`); resolved-paths stdout line via `resolved_paths_summary` (`paths.py:321`); `--audit-db` default under smoke dir, never production `audit.sqlite3`.

**Adapt for D-60/D-61:** `status/route/check/smoke/replay/fp-report` subcommands; D-60 exit table (own family — 0/2/3/4/5; map lease-busy to exit 3 per RESEARCH OQ-6, document it); `fp-report` lazily imports `wsi_ai.evaluation` Wilson (R-36); smoke benchmark scanned with `scan_public_payload`.

---

### Tests `src/ai/tests/test_generation_*.py` (23 files)

**Analog A (import guard — copy closely):** `src/ai/tests/test_knowledge_import_guard.py:1-50` — clean-subprocess per module, `PYTHONPATH = AI_ROOT`, `WSI_*` stripped from env, `FORBIDDEN` tuple asserted absent from `sys.modules`:
```python
def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
```
Phase 13's `FORBIDDEN` = `("torch","torchvision","timm","qdrant_client","weasyprint","transformers","sentence_transformers","safetensors.torch","wsi_ai.retrieval")` (D-02); allowed: `wsi_ai.evidence_io`, `wsi_ai.text.normalize`. Required because `conftest.py` imports imaging/numpy (11-PATTERNS conftest row). Backend precedent: `test_analysis_api.py:788-840` (live-process torch/timm/qdrant/weasyprint absence over seeded routes).

**Analog B (version pins):** `src/ai/tests/test_knowledge_version_pins.py:20-60` — `_SINGLE_FILE_PINS` + sha-over-bytes + same-commit-bump rule → `fixtures/generation/version_pins.json` + `test_versioned_artifacts_pinned` (incl. shared `privacy.py` + `text/normalize.py`, and the unlisted-new-file failure).

**Analog C (live tests):** `src/ai/tests/test_knowledge_live_ollama.py:1-40` — `pytestmark = pytest.mark.ollama` (`:16`), live host from `WSI_LIVE_OLLAMA_HOST` (conftest points `WSI_OLLAMA_HOST` at dead port 9 at `conftest.py:283`), skip-with-reason-never-vacuous. Marker/addopts already registered (`pyproject.toml:64-65`).

**Analog D (isolation):** `conftest.py:265-320` — `_isolate_wsi_env` tmp `WSI_*` dirs (`:283-289`); session R-40 knowledge guard (`:311-320`). 13-01 appends the assistant-DB guard the same way (fail if real `data/assistant/*.sqlite3` change).

**Analog E (conformance):** `test_retrieval_golden_packs.py:115-134` — the two gates that un-skip when `grounding.EvidencePackIn` + `testing/packs/*.json` land.

**Analog F (synthetic plumbing):** `write_synthetic_checkpoint` with `task synthetic_task` / labels `synthetic_a/b` (`test_analysis_api.py:67-81`) → `result.synthetic.json` + `result_trained_fixture.json`/`result_poisoned.json` shapes.

---

### `src/ai/pyproject.toml` + `wsi_ai/__init__.py` + `conftest.py` (MODIFYs)

**Analog:** themselves — `pyproject.toml:57-65` (package-data rows + pytest `testpaths/addopts/markers`); `wsi_ai/__init__.py` docstring subpackage list (11-PATTERNS row); `conftest.py:265-320` (above).

**Adapt (RESEARCH row 17):** only extend `"wsi_ai.generation"` package-data with `prompts/*.txt`, `prompts/*.yaml`, `testing/*.json`, `testing/packs/*.json`, `testing/results/*.json`. Deps (`httpx`, `pydantic`), marker and `addopts` are already done — no other edit. Append the `generation` docstring line. Editable install already resolves new subpackages (no reinstall; refresh only with `--no-build-isolation --no-deps -e .` if metadata stales).

---

## Shared Patterns

### Torch-free imports + subprocess guard
**Source:** `src/ai/tests/test_knowledge_import_guard.py:1-50`; lazy-import style `knowledge/embedders.py` (httpx at top is fine — stdlib-weight; `qdrant_client`/`networkx` inside functions only).
**Apply to:** every `generation/**/*.py` module, `test_generation_import_guard.py`.
Only `ollama_provider.py` imports `httpx`; `gpu_lease`/`evaluation` imports are lazy inside functions; `wsi_ai.retrieval` is never imported.

### Forbid/frozen pydantic + schema snapshots
**Source:** `src/ai/wsi_ai/retrieval/request.py:27-49`, `knowledge/payload.py:35-48`, `retrieval/evidence_pack.py:336-468`.
**Apply to:** `contracts.py`, `answer_contract.py`, `EvidencePackIn` (`extra="ignore"` — the only exception), output models. Snapshots: `answer_contract.schema.json`, golden-pack fixtures.

### Canonical bytes + hashing
**Source:** `src/ai/wsi_ai/evidence_io.py:37-116` (NOT `knowledge/canonical.py` — R-50 names `evidence_io`; 12-PATTERNS canonical row).
**Apply to:** `grounding.py` (`evidence_packs_sha256`), `identity.py` (`ins_/ans_`), `versions.py` (fingerprints), `audit.py` (stored hashes). One encoding, `sha256_hex`, never local `json.dumps` hashing.

### Fixture detection — single policy
**Source:** `src/ai/wsi_ai/knowledge/registry.py:158, 1104-1116` (`is_fixture_source`, casefold + flags).
**Apply to:** `grounding.py` gate, `pipeline.py` preconditions, `answer_contract.py` `fixture` flag, `attribution.py` `FixtureResolver`. The spellings `FIXTURE`/`EVALFIXTURE-` and local prefix checks must never exist (R-32).

### Settings shape
**Source:** `src/ai/wsi_ai/knowledge/settings.py:61-130`.
**Apply to:** `config.py::GenerationSettings`. Unknown keys raise; loopback-only host; absolute-only paths; captured-env passthrough pattern.

### CLI contract + lease
**Source:** `src/ai/wsi_ai/knowledge/errors.py:298-342` (`run_cli`), `runtime/gpu_lease.py:133-175, 303-315`, `runtime/paths.py:208, 321`.
**Apply to:** `cli.py`. One JSON object on stdout; `GpuLease` directly (never `gpu_session(device="cpu")`); `unload_ollama_models` before first LLM call; `--out` confinement.

### Audit discipline
**Source:** `src/ai/wsi_ai/workers/job_store.py:136-176`.
**Apply to:** `audit.py`. WAL + busy timeout + short connections + `BEGIN IMMEDIATE` + parent-dir creation + `gen_`+hex16 ids + trigger-immutability.

### Honesty vocabulary
**Source:** `src/ai/wsi_ai/evaluation/run_manifest.py:36`.
**Apply to:** every CLI JSON, benchmark, contract `honesty_level`/`synthetic`/watermark. Nothing Fake/fixture/synthetic is ever described as performance (R-23); VI strings stay UNVERIFIED (Q-F).

---

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `prompts/{system,report,followup,followup_treatment,repair}.v1.txt` prose | curated data | — | No prompt prose exists in the repo; file mechanics come from `safety_texts.py:201-214`, content verbatim from GENERATION §6.1–6.4 via CONTEXT D-21 |
| VI strings (`texts/*.vi.yaml`, glossary VI, `rule_examples` VI, router VI lexicon) | curated data | — | No authored VI content in the tree; shape/parity mechanics from the EN files + `test_en_vi_key_and_placeholder_parity_nfc`; all ship UNVERIFIED (Q-F) |

Partial-match notes (conventions have analogs, algorithms/content do not): `safety/repair.py` policy (shape from `retrieval/selection.py`); `safety/engine.py` check ordering; `router_patterns.py`/`rules_en/vi.py` pattern bodies (module shape from `dosage.py`, bodies from GENERATION §7/§8.2 seeds); `fp_corpus_v1.yaml` sentences (student-authored per D-63); `version_pins.json` (discipline from `test_knowledge_version_pins.py`).

---

## Metadata

**Analog search scope:** `src/ai/wsi_ai/generation/` (v0), `src/ai/wsi_ai/retrieval/`, `src/ai/wsi_ai/knowledge/`, `src/ai/wsi_ai/text/`, `src/ai/wsi_ai/runtime/`, `src/ai/wsi_ai/inference/`, `src/ai/wsi_ai/models/`, `src/ai/wsi_ai/workers/`, `src/ai/wsi_ai/evaluation/`, `src/ai/wsi_ai/evidence_io.py`, `src/ai/wsi_ai/privacy.py`, `src/ai/wsi_ai/__init__.py`, `src/ai/tests/` (guard/pins/live/golden/conftest), `src/ai/pyproject.toml`, `src/backend/app/api/routes/assistant.py`, `src/backend/app/main.py`, `src/backend/app/core/config.py`, `src/backend/tests/test_analysis_api.py`, `experiments/spikes/ollamalib.py`
**Files scanned:** ~40 reads + grep sweeps
**Pattern extraction date:** 2026-10-19
