# Phase 14: Assistant service integration - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** SVC-01, SVC-02, SVC-03, SVC-04, SVC-05, SVC-06 · **Honesty target:** SVC-01/04/05 IMPLEMENTED + SYNTHETIC-TESTED; SVC-02/03/06 I + S + REAL-VERIFIED. The R runs happen live on this machine. The E2E uses a watermarked synthetic model, so generated content stays SYNTHETIC-TESTED and only the runtime mechanics are REAL-VERIFIED. · **Depends on:** Phase 13 (generation library, hard) and Phase 10 (10-01: safety-texts v0 route and loader, `stale_inference`; 10-02: i18n core, Screening tab and `assistantSlot`; hard). It also consumes Phase 5 (05-04: GpuLease, Ollama-unload helper, CUDA headroom check, `runtime/paths.py`), Phase 6 (06-01: `wsi_ai.privacy`, R-28), Phase 11 (11-04: the verified opener's exception classes, index files, `FakeHashEmbedder`, `synthetic_corpus_allowed`, `index_refs`), Phase 12 (12-02: `RetrievalSettings`, `open_rag_index(settings, …)`, EvidencePack and `wsi_ai.evidence_io`), Phase 9 (09-02: `INFERENCE_PIPELINE_VERSION = "1.1.0"`, a partial gate for real persistence, R-47) and Phase 4 (pinned model pulls; needed only for R). · **Cross-phase rules:** SUMMARY R-25..R-40 and the contract reconciliation R-41..R-51 override anything below. Phase 14 owns R-40 for the backend, R-33 for `src/backend` and the R-47 persistence gate, and consumes R-25, R-26, R-28, R-32, R-35, R-42, R-45, R-46 and R-50. Waves and `depends_on` are set per plan (R-37).

<domain>
## Phase Boundary

**This phase delivers** retrieval and generation (Phases 12–13) as first-class app workloads. Nothing heavy enters the FastAPI process (R-01).
- **Job kinds** in a torch-free registry: `insight_report` and `insight_followup` (gpu lane), and `report_pdf` (cpu lane). The `report_pdf` kind is registered here; its runner comes in Phase 15. The worker gets registry dispatch, lazy imports, a `sys.modules`-guarded CUDA release, torch-free error classification, the new error codes, and the `global` sentinel slide id.
- **Scheduling.** JobService gets two lanes, `gpu` and `cpu`, each with max 1. A `priority` column is added by an idempotent `jobs.sqlite3` migration (followup 20 > report 10 > batch 0).
- **GPU arbitration (R-02).** Every gpu-lane job holds the GpuLease. CUDA jobs unload Ollama before any CUDA init. `experiments/prepare_features.py` yields cooperatively at slide boundaries to queued jobs with priority ≥ 10.
- **Persistence.** The migrated `data/assistant/assistant.sqlite3` holds `insights`, `conversations` and `qa_turns`, including the API sanitiser fields (R-35). Answer artifacts are written by Phase 14's `FileAnswerCache`, which implements Phase 13's `AnswerCache` protocol (13 D-52 makes Phase 14 the single artifact writer), under `data/processed/<slide_id>/insights/`. `evidence.json` goes only through Phase 12's `wsi_ai.evidence_io` (R-50). Nothing production is persisted for an inference whose `pipeline_version` is stale (R-47, D-28).
- **APIs** for insight (create, get, by-inference), follow-ups, Q&A polling, conversations (get, delete), licence-aware evidence chunks, suggested questions, and merged safety texts. Router-terminal questions are answered in the API with no job and no LLM call.
- **Status.** `LLMStatusService` and `GET /api/assistant/status` (contract `assistant-status/1`), with preflight gating and a minimal status panel in the UI.
- **Configuration and tests.** Settings (`WSI_*`) documented in DEV_GUIDE, including the test-only `WSI_ALLOW_SYNTHETIC_CORPUS` and query-embedder choice (R-32). Every test Settings builder isolates every data directory, with an autouse guard that the real data stays untouched (R-40). Also: the extended import guard, the `ollama` marker deselected by default (R-33), live `-m ollama` runs, and ADR-25.

Q&A = job + 1 s polling. Validated text appears only when the job finishes, and no token is streamed (R-01).

**Not in this phase:**
- Retrieval, KG and EvidencePack algorithms → Phase 12.
- Providers, GroundedInput, prompts, sanitiser, router, rule engine, renderer, answer contract, identity, the `AnswerCache` protocol and the audit DB → Phase 13. They are consumed unchanged, except for the small owner-module additions in D-02.
- The GpuLease primitive, the Ollama unload helper, the CUDA headroom check and the canonical path helper `wsi_ai/runtime/paths.py` → Phase 5 (R-25, R-26).
- The `wsi_ai.privacy` leak-scan patterns → Phase 6 (R-28).
- Index build and activation → Phase 11 CLI. A `kb_index_build` job kind is deferred.
- The Insight/Q&A UI (AnswerRenderer, EvidenceDrawer, QAChat), the `report_pdf` runner, the `reports` table (assistant-store migration v2), the report endpoints and the VI review → Phase 15.
- Benchmarks P1–P9 → Phase 17.
- SSE streaming, a cancel endpoint and a CPU-only LLM mode → v2.
</domain>

<decisions>
## Implementation Decisions

### A. Seams, consumed interfaces, import rule
- **D-01 One adapter per side, plus a Task 0 interface audit.**
  - Worker side: only `src/ai/wsi_ai/workers/assistant_jobs.py` calls Phase 12/13 pipeline entry points.
  - API side: only `src/backend/app/services/assistant_service.py` and `assistant_status.py` call Phase 13 helpers.
  - 14-01 Task 0 reads the Phase 5/10/11/12/13 SUMMARY files and records the real symbol names in `14-01-SUMMARY.md`. If a name differs, only the adapter changes.
  - Expected symbols (**UNVERIFIED** until Task 0). Phase 13 names follow 13-CONTEXT as of 2026-09-29; `13 D-nn` numbers refer to that draft. If a number moved, the symbol name wins:

  | Owner | Expected symbol | Used by |
  |---|---|---|
  | P5 `wsi_ai/runtime/gpu_lease.py`, `wsi_ai/runtime/paths.py` | `GpuLease(lock_path, *, holder_kind: "job"\|"cli", holder_id, purpose)` with `.acquire(timeout_s=0.0, on_wait=None)` and `.release()`, usable as a context manager; `GpuBusyError` (`error_code="gpu_busy"`); `read_holder(lock_path)`; `unload_ollama_models(host, *, timeout_s=10.0) -> UnloadReport(reachable, unloaded, foreign)`; `check_cuda_headroom(required_bytes, *, retry_s=30.0)`, torch-free and called **before** any CUDA init (R-26). R-25/R-42 helpers: `repo_root()`, `data_root()`, `jobs_dir()` (`$WSI_JOBS_DIR`, else `<repo>/data/jobs`), `gpu_lock_path()` (`jobs_dir()/gpu.lock`), `PathConfigError` (a relative env value), plus Phase 11's extensions `knowledge_dir()` and `rag_indexes_dir()`. RUN-01 may already wire these into the torch kinds and `prepare_features.py` | worker `main()`, JobService, yielder, CLI, status, D-18 defaults |
  | P6 `wsi_ai/privacy.py` | `scan_public_payload(obj, url_fields=…)` and the patterns `PATH_LIKE`, `TCGA_BARCODE`, `GDC_UUID`, `INTERNAL_ID` (R-28) | API and status tests |
  | P10 | `AnalysisService.require_fresh_inference(inference_id) -> FreshInference(slide_id, record, result, …)` with `StaleInferenceError` (409 `stale_inference`, 10 D-08); the handler for `GET /api/assistant/safety-texts?lang=` (v0); `useLang()`; the Screening tab container | AssistantService, UI |
  | P11 `wsi_ai.knowledge` | `data/indexes/rag/active.json`; `idx_*/{index_manifest.json, chunks.jsonl, vectors.npy, kg.json, sources.json}`; `index_files.{INDEX_ID_PATTERN, read_active_index, read_index_manifest, read_chunk, read_sources_snapshot}` (the manifest reader does not load vectors); `ids.CHUNK_ID_PATTERN`; `embedders.FakeHashEmbedder` (11-04); `registry.is_fixture_source(source_id, flags)` and `registry.synthetic_corpus_allowed(environ)` (R-32; true only for `WSI_ALLOW_SYNTHETIC_CORPUS="1"`); **`errors.{IndexUnavailableError(index_missing\|index_corrupt\|registry_missing), IndexIncompatibleError(schema_unsupported\|embedder_mismatch\|embedder_missing\|alias_collision\|synthetic_refused\|templates_incompatible), EmbedderUnavailableError}`**, each with `.reason` and a class-level `error_code` (`index_unavailable`, `index_incompatible`, `llm_unavailable`); these are the only index exception classes (R-46), and `templates_incompatible` is reserved for Phase 12's wrapper; `index_refs.external_reference_ids(settings)`; `testing.{build_synthetic_index, INDEX_CORRUPTION_CASES, apply_index_corruption}` (the one corrupt-index/fixture/digest failure matrix, 11 D-39); the `index prune` CLI | status, evidence route, prune hook, worker error mapping |
  | P12 `wsi_ai.retrieval` | `RetrievalSettings` (12 D-06; frozen), built only by **`RetrievalSettings.from_env(environ, *, indexes_dir=None, knowledge_dir=None, ollama_host=None, embed_timeout_s=None)`**; `allow_synthetic_corpus` is read only from `WSI_ALLOW_SYNTHETIC_CORPUS` inside `environ`. Then **`open_rag_index(settings: RetrievalSettings, index_id: str \| None = None, *, embedder=None) -> RagIndex`** (12 D-20, R-46): it delegates to Phase 11's verified opener, builds the pinned Ollama query embedder from the manifest when `embedder` is None, and adds only the query-template check (`templates_incompatible`) and Qdrant hydration. Also `GraphRAGRetriever`, whose `retrieve(...)` satisfies the 13 D-58 `Retriever` protocol; the Phase 11 exception classes **re-exported as the same objects**; the test builder `build_synthetic_index(tmp, knowledge_src)` (a wrapper over Phase 11's) | `assistant_jobs.py` and 14-02 tests only |
  | P12 `wsi_ai.evidence_io` (stdlib) | `evidence_json_bytes(packs) -> bytes` (the exact file bytes: `canonical_json_bytes` of the packs in canonical order by `input.intent`: `summary`, `next_steps`, `follow_up`); `write_evidence_json(path, packs) -> str` (writes those bytes via tmp + `os.replace`, returns their sha256, `evidence_sha256`); `read_evidence_json(path, *, expected_sha256=None) -> list[dict]` (checks the file sha256, the canonical order and each pack's `content_sha256`); `pack_content_sha256`, `canonical_json_bytes` (12 D-34, R-50) | `answer_cache.py` only |
  | P9 `wsi_ai.inference.results` | `INFERENCE_PIPELINE_VERSION` (`"1.1.0"` after 09-02) and `result.json["pipeline_version"]` (`pipeline.py:185`) (R-47) | `pipeline_gate.py` (D-28) |
  | P13 `wsi_ai.generation` | `config.GenerationSettings.from_env(environ)` / `.from_mapping(llm)` (13 D-05); `llm_specs.LLM_SPECS`; `provider.make_provider(settings)` with `.status()` and `.verify_model()`; `errors.error_code_for(exc)`; `sanitize.sanitize_question(raw) -> SanitizedQuestion(text, id_text, raw_sha256, original_length, truncated, redactions, redaction_kinds, removed_special_tokens, injection_flags)` (13 D-27); `router.route_question(sq, language) -> RouteDecision(category, secondary, terminal, urgent_first, template_key, matched_rules, router_version)` (13 D-28); `pipeline.run_generation(req: GenerationRequest, *, retriever, provider, engine, texts, glossary, audit, cache, settings, on_stage, cancel) -> GenerationOutcome(answer, answer_id, request_id, outcome, honesty_level, synthetic, evidence_packs, cache_hit, identity)` (13 D-57), where `GenerationRequest` carries `sanitized: SanitizedQuestion \| None` (R-35) and `allow_fixture_evidence: bool = False` (R-45; **production never sets it**; `allow_fake_llm` implies it in test mode); `pipeline.answer_router_terminal(*, question_raw=None, sanitized=None, language, inference_result, audit, texts, allow_synthetic, allow_fake_llm, suggested_key) -> TerminalAnswer(answer, answer_id, request_id, decision, sanitized) \| None` and `render.render_urgent_block(language, texts)` (13 D-31); `GenerationOutcome.evidence_sha256` and the `AnswerCache.put(…, *, evidence_sha256)` keyword (= `sha256(evidence_json_bytes(packs))`, the audit's `evidence_packs_sha256`; R-50 checksum parity, 13 D-15/D-52); `GenerationSettings.to_mapping()` (13 D-05); `OllamaProvider.probe()` (13 D-11); `AuditStore.finish_orphaned(job_id, error_code)` (13 D-55); `identity.{IdentityComponents, components_for, compute_insight_id, compute_answer_id}` (13 D-50); `versions.GENERATION_VERSIONS`; `cache.AnswerCache` protocol (13 D-52); `audit.AuditStore(path)` (13 D-53–D-55); `safety_texts.{load_text_set(name, version), load_texts(lang, sets), load_suggested_questions}` (13 D-42); `answer_contract.AnswerContract` (`answer/1.0`); `SafetyEngine`; `load_glossary`; the attribution resolvers; `testing.{FixtureRetriever, FakeProvider scenarios}`; the stage contract `on_stage(stage, done: int\|None, total: int\|None, message=None)` (13 D-59) | API + worker |

- **D-02 Owner-module additions.** These are made only if Task 0 finds them missing. Each goes into the owner file with a test in the owner's test file; logic is never copied into Phase 14 modules.
  - **P13:** the reconciled 13-CONTEXT now owns every item below (13 D-05, D-11, D-55, D-57), so Task 0 is expected to find them present; the list stays as the fallback.
    - `identity.components_for(...)` (13 D-50) is the one identity builder, used by both the pipeline and the API (`test_api_and_pipeline_identity_parity`). Nothing is re-implemented in Phase 14;
    - `GenerationRequest.sanitized: SanitizedQuestion | None` (**R-35, owned by Phase 13**; added here only if Phase 13 has not landed it). When it is set, the pipeline skips its own sanitise step (13 D-57 step 2) and the audit records `raw_sha256`, `redactions`, `truncated` and `injection_flags` from it;
    - `GenerationRequest.model_weights_sha256: str | None`, which fills the audit column that 13 D-54 leaves to Phase 14;
    - `AuditStore.finish_orphaned(job_id, error_code) -> int`, which calls `finish_request(status="error", error_code=…)` (13 D-55) for every `running` request of a dead job. The triggers allow this while `status='running'`. It needs `GenerationRequest.job_id`, which D-09 supplies;
    - `GenerationSettings.to_mapping()`, the inverse of `from_mapping` (13 D-05), so that the API can put `spec["llm"]` into a job spec (D-19);
    - `OllamaProvider.probe() -> OllamaProbe(version, tags[{name, digest}], ps[{name, size_vram}])`, from which `status()` derives;
    - FakeProvider scenarios `offline`, `model_missing`, `digest_mismatch`, `timeout` and `raw_sentinel`.
  - **P5:**
    - `acquire(on_wait=callable(holder))`;
    - `GpuLease.update_holder(progress)`;
    - `GpuLease.read_holder(lock_path) -> LeaseHolder | None`. The holder is recorded in a sidecar `gpu.lock.json` written atomically by the holder, schema `gpu-lease-holder/1` (`holder_kind, holder_id, pid, purpose, job_type, acquired_at, updated_at, progress{done,total}|null`). Readers check that the pid is alive and **never probe the flock**, since probing would race real acquirers.
    - **Sidecar ordering:** the holder clears its sidecar **while it still holds the flock**, and only then releases the flock. Before clearing, it re-reads the sidecar and deletes it only if `holder_id` and `pid` are its own. Readers also require the sidecar `pid` to be alive. A new holder writes its sidecar only after its flock succeeds. This closes the race in which A's late delete erases B's sidecar (`test_sidecar_cleared_before_flock_release_race`).
    - `pid_alive` is Phase 5's public `wsi_ai.runtime.filelock.pid_alive(pid, proc_start_ticks=None)` (05 D-40). The `job_service.py:35-44` copy is deleted and `job_service` imports it from there, and the yielder (D-16), the lease's `read_holder` and the backend share that one liveness rule. Phase 14 keeps no local copy.
  - **P12 (R-46, XR-04):** there is **no** `allow_synthetic`, `indexes_dir=`, `knowledge_dir=` or `ollama_host=` keyword on `open_rag_index`. The worker builds `RetrievalSettings.from_env(os.environ, indexes_dir=…, knowledge_dir=…, ollama_host=…)` from the job spec's absolute directories, with `WSI_ALLOW_SYNTHETIC_CORPUS` travelling only inside that `environ`, and calls `open_rag_index(settings, index_id, embedder=<FakeHashEmbedder or None>)` (D-30). `allow_synthetic_models` never feeds the corpus switch. An `embedder=` instance is passed for the fake query embedder. Nothing is added to Phase 12 for Phase 14.
  - **P11:** Phase 11 delivers `read_chunk`, the manifest reader and `index_refs.external_reference_ids(settings)`. Phase 14 fills that hook with `AssistantStore.referenced_index_ids()`, so the `index prune` CLI keeps every index a stored answer cites (D-25). The index exception classes are Phase 11's; Phase 14 defines none (D-11, R-46).
- **D-03 Import rule (R-01, SVC-06).**
  - `FORBIDDEN_MODULES = ("torch", "torchvision", "timm", "qdrant_client", "weasyprint", "transformers", "sentence_transformers", "safetensors.torch")` must never appear in the API process's `sys.modules`.
  - Beyond the `wsi_ai` modules it imports today (features, imaging, inference, models, slide identity), the API may additionally import:
    - `wsi_ai.workers.{job_kinds, job_store, errors, assistant_store, answer_cache, pipeline_gate}`, `wsi_ai.runtime.gpu_lease` and `wsi_ai.runtime.paths`;
    - `wsi_ai.evidence_io` (stdlib only; pulled in by `answer_cache`, R-50);
    - the Phase 13 modules listed in D-01 (torch-free by 13 D-02);
    - Phase 11's manifest and JSONL readers (`wsi_ai.knowledge.index_files`) and `wsi_ai.knowledge.registry`.
  - The API never imports `wsi_ai.retrieval`, `wsi_ai.workers.assistant_jobs`, `wsi_ai.workers.analysis_worker`, `wsi_ai.testing` or any embedder module.
    - `analysis_service.py:51` switches to importing `JOB_FEATURE_EXTRACTION` / `JOB_INFERENCE` from `job_kinds`. `analysis_worker` re-exports them for compatibility. After the switch the API no longer imports `analysis_worker`, whose top-level imports grow in D-09/D-13, and the import guard asserts this (D-40).
  - Packaging: `src/backend/pyproject.toml:22` changes from `wsi-ai[ml]` to `wsi-ai[ml,rag]`, because the worker it launches needs qdrant-client. This only declares the dependency; qdrant-client was installed in Phase 4. `httpx` is a core dependency of `wsi-ai` (13 D-04).

### B. Job kinds, lanes, priority (SVC-01, SVC-02; R-02)
- **D-04 New `src/ai/wsi_ai/workers/job_kinds.py`** (stdlib only):
  ```python
  GLOBAL_SLIDE_ID = "global"; LANES = ("gpu", "cpu"); YIELD_MIN_PRIORITY = 10
  JOB_FEATURE_EXTRACTION = "feature_extraction"; JOB_INFERENCE = "inference"   # re-exported by analysis_worker
  @dataclass(frozen=True)
  class JobKind:
      name: str; lane: str; priority: int; scope: str   # "slide" | "global"
      holds_gpu_lease: bool; unloads_ollama: bool; torch_free: bool; runner: str   # "module:function"
  JOB_KINDS = {
    "feature_extraction": JobKind(..., "gpu", 0,  "slide", True,  True,  False, "wsi_ai.workers.analysis_worker:run_feature_extraction_job"),
    "inference":          JobKind(..., "gpu", 0,  "slide", True,  True,  False, "wsi_ai.workers.analysis_worker:run_inference_job"),
    "insight_report":     JobKind(..., "gpu", 10, "slide", True,  False, True,  "wsi_ai.workers.assistant_jobs:run_insight_report_job"),
    "insight_followup":   JobKind(..., "gpu", 20, "slide", True,  False, True,  "wsi_ai.workers.assistant_jobs:run_insight_followup_job"),
    "report_pdf":         JobKind(..., "cpu", 10, "slide", False, False, True,  "wsi_ai.reporting.job:run_report_pdf_job"),  # Phase 15 runner
  }
  def get_job_kind(name) -> JobKind          # UnknownJobKindError(ValueError), code unknown_job_kind
  def kinds_for_lane(lane) -> tuple[str, ...]; def lane_of(job_type) -> str   # unknown -> "gpu" (conservative)
  def validate_scope(kind, slide_id) -> None  # scope "global" <=> slide_id == GLOBAL_SLIDE_ID, else ValueError
  ```
  - `analysis_worker.JOB_FEATURE_EXTRACTION`, `JOB_INFERENCE` and `JOB_TYPES` (`analysis_worker.py:29-31`) stay importable as re-exports from `job_kinds`, for any external caller. `analysis_service.py:51` moves to `job_kinds` (D-03). `JOB_TYPES` becomes `tuple(JOB_KINDS)`.
  - `kb_index_build` is not registered (R-01: the CLI suffices). The sentinel and `validate_scope` ship anyway and are tested with a test-local `JobKind`.
- **D-05 `jobs.sqlite3` migration v1.**
  - The v0 `_SCHEMA` (`job_store.py:35-59`) is kept unchanged.
  - `JobStore.__init__` (`:136-140`) then calls `_migrate()` inside `BEGIN IMMEDIATE`:
    1. Read `PRAGMA user_version`.
    2. If it is below 1 and `PRAGMA table_info(jobs)` has no `priority`, run `ALTER TABLE jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 0`.
    3. `CREATE INDEX IF NOT EXISTS idx_jobs_claim ON jobs (status, priority DESC, created_at)`.
    4. `PRAGMA user_version = 1`.
  - A value above 1 raises `JobStoreVersionError`.
  - There is no `lane` column; the lane is derived from `job_type`.
- **D-06 `JobStore` API** (generic; it knows nothing about lanes):
  - `submit(job_type, slide_id, dedup_key, spec, *, priority: int = 0)`;
  - `claim_next(job_types: Sequence[str] | None = None, *, min_priority: int = 0)`: `WHERE status='queued' [AND job_type IN (…)] AND priority >= ? ORDER BY priority DESC, created_at, rowid`. With equal priorities this is FIFO, so `test_fifo_claim_order` (`src/ai/tests/test_worker.py:80`) stays green;
  - `active_jobs(job_types=None, *, min_priority=0, statuses=("queued","running")) -> list[JobRecord]`;
  - `count_by_status(job_types) -> {"queued": n, "running": n}`;
  - `requeue(job_id, message) -> bool`: `running → queued` with `stage='queued'`, `worker_pid=NULL` and `started_at=NULL`. `created_at` is kept, so the job keeps its FIFO position. Used only by the low-priority deferral in D-13;
  - `latest(dedup_key)` (existing, `:200`) is the reconciliation lookup (D-26);
  - `JobRecord.priority: int`, and `public_dict()` (`:91-109`) adds `priority`.
- **D-07 `JobService` lanes** (`job_service.py:47-67`, `:156-180`):
  - Constructor: `JobService(store, logs_dir, *, max_concurrent=1, cpu_max_concurrent=1, worker_command=None, poll_interval=0.5, gpu_lock_path=None, yield_min_priority=YIELD_MIN_PRIORITY)`, with lane limits `{"gpu": max_concurrent, "cpu": cpu_max_concurrent}`. `gpu_lock_path` defaults to `store.db_path.parent / "gpu.lock"`, the same file the worker derives (D-13).
  - `_procs[job_id] = (proc, log, lane)` and `_orphans[job_id] = (pid, lane)`.
  - `_dispatch()` loops over `LANES`: while a lane's running count is below its limit, it calls `claim_next(kinds_for_lane(lane), min_priority=m)`.
    - **No priority inversion (SVC-02, success criterion 1).** For the `gpu` lane, `m = yield_min_priority` while `read_holder(gpu_lock_path)` shows a live `holder_kind="cli"` holder, and `m = 0` otherwise. Low-priority jobs (feature extraction, inference) therefore stay `queued` while a batch CLI runs. They never occupy the single gpu-lane slot in `waiting_gpu`, so a follow-up can be claimed and the CLI's yield goes to it. D-13 closes the remaining race window.
  - **Dispatcher heartbeat.** `start()` and then `_loop` (at most every 2 s) write `<jobs_dir>/dispatcher.json` atomically (tmp + `os.replace`), schema `job-dispatcher/1` `{pid, started_at, updated_at}`. `stop()` deletes it only if its `pid` is our own. The yielder (D-16) reads it to tell a live queue from stale rows left behind by a stopped backend.
  - `submit()` calls `get_job_kind`, then `validate_scope`, and passes `priority=kind.priority`.
  - `start()` also fails queued jobs whose kind is not registered, with `unknown_job_kind`.
  - `active_count(lane)` is added; `active_worker_count` keeps returning the total.
  - Running jobs are never pre-empted.
  - `main.py:63-68` passes `cpu_max_concurrent=settings.ai_max_concurrent_cpu_jobs`.
- **D-08 `JobInfo`** (`schemas/analysis.py:75-90`) gains `priority: int = 0` and `lane: Literal["gpu","cpu"] | None = None`, filled in `_job_info` (`analysis_service.py:367-368`). The TypeScript `JobInfo` (`api.ts:293-309`) gains the optional fields `priority?` and `lane?`.
  - AnalysisPanel filters by `job_type` (`AnalysisPanel.tsx:95-96`), so its behaviour is unchanged.
  - AnalysisPanel will also poll while an insight job is active (`:71-76`). This is harmless.

### C. Worker execution (SVC-01)
- **D-09 Registry dispatch.**
  - `run_job` (`analysis_worker.py:52-57`) resolves `get_job_kind(job.job_type).runner` with `importlib.import_module` and `getattr`, then calls `fn({**job.spec, "_job_id": job.job_id}, progress)`. The stored `spec_json` is unchanged. Legacy runners read only named keys (`spec["…"]`), so they ignore the reserved `_job_id`. The assistant runners pass it as `GenerationRequest.job_id`, which fills the audit `job_id` column that `finish_orphaned` needs (`test_run_job_injects_job_id`).
  - For `report_pdf`, a `ModuleNotFoundError` whose `.name` starts with `wsi_ai.reporting` or `weasyprint` becomes `ReportRendererUnavailableError` (`report_renderer_unavailable`) until Phase 15 provides the runner.
- **D-10 Torch guard and import-free classification.**
  - The `finally` block (`:200-206`) becomes `if "torch" in sys.modules: release_cuda_memory()`. `runtime/device.py:121-128` imports torch unconditionally, so the guard must sit in the caller.
  - `classify_error(exc, *, torch_free=False)` (`:136-176`) imports nothing new. Its order:
    1. `getattr(exc, "error_code", None)` or the class attribute, if the code is in `KNOWN_ERROR_CODES`. This is how the Phase 11 index exceptions (re-exported by Phase 12, R-46) map: their `error_code` becomes the job code and their `.reason` is logged and stored as the row's detail reason, with no import table.
    2. `wsi_ai.generation.errors.error_code_for(exc)`, only if that module is in `sys.modules` (13 D-07).
    3. The legacy table (`:148-163`), built only from modules already in `sys.modules`: a class that was never imported cannot have been raised. The order is kept (subclass first).
    4. `openslide`, only if already imported.
    5. `FileNotFoundError` / `PermissionError` → `file_unavailable`.
    6. `internal_error`.
  - For torch-free kinds the public message is always `PUBLIC_MESSAGES[code]`. Legacy kinds keep today's messages. `test_classify_unknown_error_hides_details` (`test_worker.py:127-130`) stays green.
- **D-11 New `src/ai/wsi_ai/workers/errors.py`** (stdlib only):
  - It defines `KNOWN_ERROR_CODES` (the 16 legacy codes, the 3 dispatcher codes, and the codes below), `PUBLIC_MESSAGES` (fixed EN text, no interpolation), and the exceptions `UnknownJobKindError`, `ReportRendererUnavailableError`, `IdentityMismatchError` and `InferencePipelineStaleError` (`error_code = "inference_pipeline_stale"`, R-47).
  - **One index-error matrix (XR-10, R-46).** It defines **no** index exception class. `IndexUnavailableError`, `IndexIncompatibleError` and `EmbedderUnavailableError` exist once, in `wsi_ai.knowledge.errors` (Phase 11); `wsi_ai.retrieval` re-exports the same objects. The worker classifies them through their `error_code` attribute (D-10 step 1), and the API's 503 classes are separate HTTP wrappers with the same codes (D-34). `KNOWN_ERROR_CODES` and the troubleshooting docs cover every reason, including Phase 12's new `templates_incompatible`. `test_index_error_matrix_single_identity` runs Phase 11's exported matrix (`INDEX_CORRUPTION_CASES` / `apply_index_corruption`) through this mapping and proves one class, reason and code per case.

  | Code | Owner | Meaning | Surfaces as |
  |---|---|---|---|
  | `llm_unavailable` / `llm_unsupported_version` / `llm_model_missing` / `llm_digest_mismatch` | P13 | unreachable or 5xx / Ollama < 0.5.0 / tag absent / digest ≠ `LLM_SPECS` pin | job; HTTP 503 via preflight |
  | `llm_timeout`, `llm_protocol_error`, `llm_context_overflow`, `generation_cancelled`, `grounding_failed`, `task_unsupported`, `config_invalid`, `test_double_refused` | P13 | timeouts 180/60/300 s; protocol; overflow; (no cancel in v1); grounding; task; config; test double | job |
  | `synthetic_model_refused` | P13 | synthetic model outside test mode | job; HTTP 409 |
  | `question_empty` | P13 | empty after sanitising | HTTP 422 |
  | `index_unavailable` | P11 `wsi_ai.knowledge.errors.IndexUnavailableError` (re-exported by P12, R-46) | no active index, `index_missing`, `index_corrupt`, `registry_missing` | job; HTTP 503 |
  | `index_incompatible` | P11 `IndexIncompatibleError` (re-exported by P12, R-46; `templates_incompatible` is the P12 wrapper's reason) | `embedder_mismatch`, `embedder_missing`, `schema_unsupported`, `templates_incompatible`, `alias_collision`, `synthetic_refused`, or a query embedder that differs from the manifest (D-30) | job; HTTP 503 |
  | `inference_pipeline_stale` | P14 (R-47; the version is P9's) | a trained-provenance result whose `pipeline_version` ≠ the current `INFERENCE_PIPELINE_VERSION`, outside the test-mode exemption (D-28) | job; HTTP 409 |
  | `gpu_busy` | P5 | lease wait timeout, or VRAM still short after unload | job |
  | `path_config` | P5 (05 D-49; `classify_error` maps `PathConfigError` → `path_config`, right after `gpu_busy`) | a relative `WSI_JOBS_DIR`, or `WSI_JOBS_DIR` unset while the jobs DB lies outside the repo default `jobs_dir()` (which would give a second `gpu.lock`). The fixed public message has no path: "Start the backend from src/backend or export an absolute WSI_JOBS_DIR." | job |
  | `stale_inference` | P10 | the slide changed after inference | job; HTTP 409 |
  | `report_renderer_unavailable`, `unknown_job_kind`, `identity_mismatch`, `artifact_missing` | P14 | see D-09/D-07/D-30/D-24 | job / row |

  - A safety refusal is outcome `refused` with HTTP 200, never an error.
  - For torch-free kinds the worker log records the code, the exception type and `traceback.format_tb` frames only. It never records `str(exc)`, the question, evidence or LLM text (REPORT-UI §7, privacy).
- **D-12 Progress.**
  - `ThrottledProgress.__call__(stage, done: int | None, total: int | None, message=None)` (`:44-49`) is **None-safe**. The completion check `done >= total` (`:46`) runs only when both values are ints. This matches the 13 D-59 stage contract, which passes `None` (for example `loading_model (None, None)` and `generating (tokens_out, None, "attempt k/N")`). `update_progress` already accepts `None` and `message` (`job_store.py:249-257`).
  - Stages:
    - every job: `starting` (`job_store.py:238`), then `waiting_gpu` with `done=None, total=None`. The holder's progress appears **only** in `message` (`"GPU in use: <purpose> (<done>/<total>)"`, or `"GPU in use: <purpose>"` when the holder's progress is null). This way a null holder progress can never reach a comparison (`test_waiting_gpu_progress_with_null_holder_progress`);
    - torch kinds: `unloading_llm`, then `checking_vram`, then the existing stages;
    - LLM kinds: `retrieving` → `loading_model` → `generating` (`done` = tokens_out, `total` = None; the UI never shows a percentage) → `validating` (message `attempt 2/3`) → `persisting`.
  - On exit the worker logs `job_finished code=<c> torch_loaded=<bool>`, which tests read.

### D. GPU arbitration (SVC-02; R-02; GENERATION §3)
- **D-13 The lease is taken centrally in `main()`,** after the claimed-status check (`:188-191`) and before `run_job`.
  - **One lock file (R-25).** For `kind.holds_gpu_lease`, the worker uses `GpuLease(Path(args.db).resolve().parent / "gpu.lock", holder_kind="job", holder_id=job.job_id, purpose=job.job_type)`. The backend always passes an absolute `--db` under `settings.resolved_jobs_dir` (`main.py:65`, `job_service.py:166-180`).
    - `test_backend_settings_and_paths_helper_agree_on_gpu_lock` ties that path to Phase 5's `gpu_lock_path()`. It runs as a subprocess with CWD `src/backend` and `Settings(_env_file=None)`, once with no `WSI_JOBS_DIR` and once with an absolute `WSI_JOBS_DIR`.
    - Tests get a tmp lock automatically, because their `--db` is in tmp.
    - At startup the lifespan logs a one-time WARNING `gpu_lock_divergent` if `settings.resolved_jobs_dir / "gpu.lock" != gpu_lock_path()`, for example when the backend was started from another CWD with a relative `WSI_JOBS_DIR`. The warning names both absolute paths in the log only, never in a response, because CLIs would then lock a different file. A sidecar always sits next to its own lock, so the status service cannot detect a foreign lock path; the startup check is the detection point.
  - **The Phase 5 jobs-dir guard stays first (05 D-49, R-42).** When the lease moves into `main()`, the D-49 guard keeps its place: inside the existing `try`, before the lease and before any GPU work. It calls `jobs_dir()` (a relative `WSI_JOBS_DIR` raises `PathConfigError`); if `WSI_JOBS_DIR` is unset, it requires `Path(args.db).resolve().parent == jobs_dir()`. A refusal fails the claimed job with `path_config`, never acquires the lease, and the worker returns 1. This keeps the backend's and every CLI's `gpu.lock` provably identical (`test_worker_jobs_dir_guard_kept_after_lease_consolidation`). The startup `gpu_lock_divergent` warning below stays as the early, log-only signal.
  - `acquire(timeout_s=float(spec.get("gpu_lease_wait_s", 1800)), on_wait=...)`. The `on_wait` callback runs every 2 s and writes `waiting_gpu` (D-12).
  - **Low-priority deferral** (closes the race window left by D-07). This applies when `kind.priority < YIELD_MIN_PRIORITY`, the holder is a live CLI, and a `queued` gpu-lane job with priority ≥ `YIELD_MIN_PRIORITY` exists. In that case `on_wait` calls `store.requeue(job_id, "deferred to a higher-priority job")`, the worker exits 0 without running, and it logs `job_deferred`. `_fail_if_still_running` (`job_service.py:151-154`) sees `queued` and does nothing. D-07 keeps the job queued until the CLI's holder disappears.
  - A timeout gives `gpu_busy`. The lease is released in `finally`, and flock releases it automatically when the process dies.
  - The lease is held **regardless of device**: a CPU torch job next to a resident Qwen would exhaust about 4.5 GB of free RAM (GENERATION §2.2).
  - If Phase 5 already wired a lease or unload into the runners or `main()`, consolidate it here, in one place, and keep Phase 5's tests green.
- **D-14 Ollama unload and headroom** for kinds with `unloads_ollama`. The order is **R-26**: lease → unload Ollama → CUDA headroom check → only then the runner's `resolve_device` / CUDA init (`runtime/device.py:54-55`).
  - It runs after the lease is taken and before the runner.
  - Stage `unloading_llm`, then `unload_ollama_models(host)`.
  - Stage `checking_vram`, then Phase 5's torch-free `check_cuda_headroom(required_bytes)`, unless the requested device is `cpu`. For `auto`, the decision uses only the device string plus `torch.cuda.is_available()`, which creates no CUDA context (R-26); this is allowed because the kind is a torch kind. `required_bytes` is Phase 5's default for the kind.
  - Headroom still short after the retry → `gpu_busy`, raised before any CUDA context exists.
  - The host comes from `spec["ollama_host"]`, then env `WSI_OLLAMA_HOST`, then `http://127.0.0.1:11434`.
  - If Ollama is unreachable, the worker logs `ollama_unreachable_skip_unload` and continues: nothing can be loaded.
  - Models loaded by other apps are unloaded too, with a warning that names them (default; open question 1).
  - There is never a CPU fallback. If Phase 5 also runs a post-init VRAM check inside the runner, it stays as a second gate.
  - The specs at `analysis_service.py:237-246` and `:298-310` gain `ollama_host` and `gpu_lease_wait_s`. Legacy specs work with the defaults.
- **D-15 LLM job order** (R-02; RETRIEVAL §2):
  1. The lease (taken by `main()`).
  2. `provider.verify_model()`.
  3. `open_rag_index(settings, index_id, embedder=…)` on the **pinned** `index_id` (12 D-20, R-46; settings per D-30) and hydrate `:memory:`.
  4. Query embedding with bge-m3 through Ollama on CPU (`num_gpu:0`, `keep_alive:0`; Phase 11/12 embedder options, confirmed by SPK-02).
  5. Qwen chat and the repair loop, with `keep_alive "10m"` so follow-ups are warm.
  6. Persist.
  7. Release the lease. The next torch job unloads Qwen (D-14).
- **D-16 Cooperative yield.** New `src/ai/wsi_ai/runtime/lease_yield.py`, torch-free:
  ```python
  @dataclass(frozen=True)
  class YieldPolicy: min_priority: int = 10; poll_s: float = 1.0; max_yield_s: float = 3600.0; reacquire_timeout_s: float = 3600.0
                     dispatcher_fresh_s: float = 10.0
  @dataclass
  class YieldEvent: boundary: str; outcome: str            # "yielded" | "skipped"
                    reason: str | None                     # skipped: "already_yielded" | "no_live_dispatcher" | "dead_worker"
                    waited_job_ids: list[str]; released_at: str | None; reacquired_at: str | None; timed_out: bool
                    cli_reserved_bytes_after_release: int | None; gpu_used_mib_after_release: int | None
                    encoder_reload_s: float | None
  class PriorityYielder:
      def __init__(self, lease, jobs_db: Path | None, policy=YieldPolicy(), *, on_release=None, on_reacquire=None,
                   is_alive=pid_alive, sleep=time.sleep, clock=time.monotonic): ...   # pid_alive from wsi_ai.runtime.filelock (05 D-40)
      def pending(self) -> list[JobRecord]      # live gpu-lane jobs with priority >= min_priority (rules below)
      def maybe_yield(self, *, boundary: str) -> YieldEvent | None
      events: list[YieldEvent]
  ```
  - **`pending()` ignores stale rows.** It starts from `JobStore.active_jobs(kinds_for_lane("gpu"), min_priority=policy.min_priority)` and keeps:
    - a `running` row only if `is_alive(worker_pid)`. A row with a NULL pid, which is only transient between claim and launch, needs a live dispatcher;
    - a `queued` row only if `<jobs_db dir>/dispatcher.json` (D-07) exists, its `pid` is alive and its `updated_at` is at most `dispatcher_fresh_s` old.
    - `recover_interrupted` runs only at backend start (`job_service.py:70-81`, `job_store.py:277-288`), so without these rules a follow-up left queued by a stopped backend would stall a 150-slide batch for `max_yield_s` at every slide.
  - **At most one yield per job_id.** If every pending job has already been yielded to, the boundary records `outcome="skipped", reason="already_yielded"`. Rows filtered as stale are recorded once per `(job_id, reason)`, never once per slide.
  - If `pending()` still holds a job that has not been yielded to, `maybe_yield` releases in this order:
    1. `on_release()`. The CLI **drops the encoder**: `slot.drop()` runs `del` on the encoder, then `gc.collect()` and `torch.cuda.empty_cache()`. It records `torch.cuda.memory_reserved()` and the used VRAM (Phase 5's torch-free probe if it has one, else `nvidia-smi --query-gpu=memory.used`) in the event.
    2. `lease.release()`, with the sidecar cleared first (D-02).
    3. Poll until nothing is pending or `max_yield_s` has passed.
    4. `lease.acquire(reacquire_timeout_s)`.
    5. `on_reacquire()` follows R-26: unload Ollama, then check headroom, then `slot.reload()` from the pinned local weights (offline). It records `encoder_reload_s`.
  - Only the CUDA context (≈0.3–0.5 GB, E) and the process RSS stay resident while the CLI is yielded. The encoder is loaded once before the loop today (`prepare_features.py:127-130`), which is why it moves into a small `EncoderSlot` with lazy `get()`, `drop()` and `reload()`.
  - The jobs DB is opened only if the file exists. The yielder never creates it.
  - **Paths (R-25).** `experiments/prepare_features.py` gains three flags:
    - `--yield-to-jobs/--no-yield-to-jobs` (`argparse.BooleanOptionalAction`, default on);
    - `--jobs-db`, default `paths.jobs_dir() / "jobs.sqlite3"`;
    - `--yield-min-priority 10`.
    - If Phase 5 did not add the lease to this CLI, also add `--gpu-lock` (default `paths.gpu_lock_path()`) and `--gpu-lease on|off`, where `off` is accepted only with `--device cpu` (R-26).
    - Defaults never depend on the CWD. The CLI prints the absolute lock and jobs-DB paths at start, and the summary JSON records them as `gpu_lock_path` and `jobs_db_path` (`test_cli_default_lock_path_independent_of_cwd`, run from `experiments/`, the repo root and a tmp CWD).
  - If the DB is missing, the CLI prints `NOTE: jobs DB not found at <abs path>; not yielding` and continues.
  - The hook runs after every slide of the per-slide loop (`prepare_features.py:134-154` at `8b2dd35`; Phases 5/7/8 rewrite this loop, so the hook attaches to whatever per-slide loop exists then): `lease.update_holder(progress={"done": i, "total": n})`, then `yielder.maybe_yield(boundary=f"slide {i}/{n}")`.
  - The summary JSON (`:156-173`) gains `"yields": [...]`, which includes skipped events.
  - Priority-0 UI jobs (feature extraction, inference) do not trigger a yield. While a CLI holds the lease they stay `queued` (D-07), and the status shows `busy_cli` with progress. A priority-0 job that is already waiting defers to any higher-priority job (D-13). When the CLI finishes or yields, such a job may run between CLI slides, and the CLI then waits for it (bounded by `reacquire_timeout_s`).
- **D-17 Test isolation (R-40; Phase 14 is the backend owner).**
  - **One builder, every directory in tmp.** `src/backend/tests/settings_factory.py::make_test_settings(tmp_path, data_dir, **overrides)` (with `settings_kwargs(...)` for subprocess scripts) is the only way tests build `Settings`. It is deliberately not named `test_*`, so pytest never collects it.
    - The builders at `conftest.py:64-78` and `test_analysis_api.py:56-64` (`ai_settings`) delegate to it. The import-guard subprocess (`test_analysis_api.py:178-196` and D-40) serialises the same kwargs into its script.
    - It sets `processed_dir`, `models_dir`, `encoder_weights_dir`, `jobs_dir`, `assistant_dir`, `audit_db`, `indexes_dir` and `knowledge_dir` under `tmp_path`. `knowledge_dir` is a copy of the Phase 11/12 fixture knowledge. 14-01 creates the factory with today's fields, and 14-02 adds the four new ones in the same change that declares them.
    - It also sets `ollama_host="http://127.0.0.1:9"`, as does `src/ai/tests/test_worker.py:22-33` for worker specs.
    - **Reviewed read-only exception:** `encoder_weights_dir=REAL_WEIGHTS` (`test_analysis_api.py:26`) is passed explicitly only by `requires_weights` tests (`TestEndToEnd`, `:200-282`) and by the live tests. It is never written.
  - **Autouse guard.** A session-scoped autouse fixture in both conftests snapshots the real `data/assistant/` and `data/jobs/` at session start and fails the session if they changed. It records the file listing, the mtimes of `data/assistant/*.sqlite3*`, and a read-only (`mode=ro`) fingerprint of each real SQLite DB (row count and max rowid per table).
    - Runtime files of a concurrently running dev backend (`dispatcher.json`, `gpu.lock`, `gpu.lock.json`, `logs/`) are excluded by name. DEV_GUIDE says not to submit jobs in the dev app while tests run.
    - `test_settings_builders_isolate_all_data_dirs` asserts that no resolved directory lies under `<repo>/data` or `<repo>/knowledge`, except the reviewed exception.
  - Autouse fixtures in both conftests set `WSI_OLLAMA_HOST=http://127.0.0.1:9` and `WSI_JOBS_DIR=<tmp>`, except for tests marked `ollama`, and delete any inherited `WSI_ALLOW_SYNTHETIC_CORPUS`; a test that needs a synthetic index sets it explicitly (monkeypatch, or the worker env of D-18). Live `-m ollama` tests may read the real index and knowledge, but they write only to tmp assistant, audit and jobs directories.
  - **One fake Ollama.** It lives in the importable, stdlib-only test-support module `src/ai/wsi_ai/testing/fake_ollama.py`, used by both suites. It is a `ThreadingHTTPServer` on port 0 that records requests and serves `/api/version`, `/api/tags`, `/api/ps` and `/api/generate` (`keep_alive:0` removes the model from `ps`), with configurable states. `lease_scripts` (14-01) sits next to it, so backend tests need no cross-suite `sys.path` import.

### E. Settings (SVC-05)
- **D-18 `app/core/config.py`** gets a new block after the AI block (`:51-68`). Keys that Phase 13's `GenerationSettings` reads keep **Phase 13's env names** (13 D-05). Keys only Phase 14 uses **never** start with `WSI_LLM_` or `WSI_OLLAMA_`, because Phase 13 rejects unknown keys with those prefixes.

  | Env | Default | Owner / note |
  |---|---|---|
  | `WSI_ASSISTANT_ENABLED` | `true` | P14 |
  | `WSI_ASSISTANT_DIR` | `paths.data_root() / "assistant"` (R-42) | P14; holds `assistant.sqlite3` (R-03) |
  | `WSI_AUDIT_DB` / `WSI_AUDIT_STORE_RAW` | `<resolved assistant dir>/audit.sqlite3` (R-42) / `true` | P13 names (R-18) |
  | `WSI_KNOWLEDGE_DIR` | `paths.knowledge_dir()` (R-42; Phase 11 helper) | P11/P13 (git-tracked registry) |
  | `WSI_INDEXES_DIR` | `paths.rag_indexes_dir()` (R-42; Phase 11 helper) | P14 (R-03) |
  | `WSI_RAG_INDEX_ID` | unset | pin that overrides `active.json` (RETRIEVAL §10.3) |
  | `WSI_RETRIEVER` | `graphrag` | `graphrag` \| `fixture` (REPORT-UI §9.2) |
  | `WSI_ALLOW_SYNTHETIC_CORPUS` | `false` (only `"1"` is true, Phase 11 `synthetic_corpus_allowed`) | R-32 / 12 D-06 name; **test and evaluation only**; requires `allow_fake_llm`. The only switch that lets an index with synthetic chunks open (R-46). It reaches workers **only through the worker process environment**: `main.py` passes `JobService(worker_env=…)`, which sets `WSI_ALLOW_SYNTHETIC_CORPUS=1` in the child environment exactly when `settings.allow_synthetic_corpus` is true and removes any inherited value otherwise. It is never a job-spec field or a function keyword; the worker passes its own `os.environ` to `RetrievalSettings.from_env` (D-30), which applies the `synthetic_corpus_allowed` rule |
  | `WSI_ASSISTANT_QUERY_EMBEDDER` | `ollama` | P14; `ollama` \| `fake` (Phase 11/12 `FakeHashEmbedder`). Must match the index manifest's embedder provider. `fake` requires `allow_fake_llm` and `allow_synthetic_corpus`. It does not use the `WSI_RAG_` prefix, because Phase 12 rejects unknown `WSI_RAG_*` keys (12 D-06) |
  | `WSI_JOBS_DIR` | `../../data/jobs` (existing) | existing semantics are kept (R-25). Set it to an **absolute** path if it is changed, so that CLIs (`gpu_lock_path()`) and the backend lock the same file (D-13) |
  | `WSI_LLM_PROVIDER` / `WSI_LLM_FAKE_SCENARIO` | `ollama` / `normal` (13 D-05) | P13 |
  | `WSI_ALLOW_FAKE_LLM` | `false` | P13 (FakeProvider and FixtureRetriever) |
  | `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` | P13; loopback only; server-side only |
  | `WSI_LLM_MODEL` | `qwen2.5:7b-instruct-q4_K_M` | must be a key of `LLM_SPECS`; the digest lives only in code |
  | `WSI_LLM_NUM_CTX` / `_NUM_THREAD` / `_KEEP_ALIVE` | `8192` / unset / `10m` | P13 |
  | `WSI_LLM_MAX_REPAIRS_REPORT` / `_FOLLOWUP` | `2` / `1` | P13; validators ≤ 2 / ≤ 1 |
  | `WSI_LLM_NUM_PREDICT_REPORT` / `_FOLLOWUP` | `700` / `400` | P13 |
  | `WSI_LLM_FIRST_CHUNK_TIMEOUT_S` / `_IDLE_` / `_TOTAL_` | `180` / `60` / `300` | P13 |
  | `WSI_ASSISTANT_STATUS_TTL_S` | `5` | P14 |
  | `WSI_OLLAMA_PROBE_TIMEOUT_S` | `1.0` | P13 name (13 D-05: "shared with Phase 14 status"); used by the status probe |
  | `WSI_GPU_LEASE_WAIT_S` | `1800` | P14 |
  | `WSI_AI_MAX_CONCURRENT_CPU_JOBS` | `1` | P14 (cpu lane) |
  | `WSI_QA_MAX_TURNS` / `WSI_QA_MAX_QUESTION_CHARS` | `30` / `500` | P14 (REPORT-UI §5.2) |

  - **Path policy (R-42).** The four new path settings (assistant, audit, knowledge, indexes) take their defaults from `wsi_ai.runtime.paths`, never from the CWD. An env value passes through `expanduser()` and must then be absolute; a relative value raises `PathConfigError` in a field validator, so the app refuses to start. The existing fields (`data_dir`, `processed_dir`, `models_dir`, `encoder_weights_dir`, `jobs_dir`) keep their CWD-relative defaults for compatibility (R-42). The backend passes only absolute paths to workers. There is no setting for `allow_fixture_evidence` (R-45).

- **D-19 Validators and the generation mapping.**
  - A `model_validator(mode="after")` refuses to start when:
    - `llm_provider=fake` or `retriever=fixture` and `allow_fake_llm` is false;
    - `allow_synthetic_corpus` is true and `allow_fake_llm` is false (R-32);
    - `assistant_query_embedder=fake` without both `allow_fake_llm` and `allow_synthetic_corpus`;
    - `assistant_enabled` is true and `ai_max_concurrent_jobs != 1` (gpu lane max 1, R-02);
    - `llm_model` is not in `LLM_SPECS`;
    - the repair limits exceed 2 / 1;
    - `ollama_host` is not a loopback address.
  - `Settings.generation_env() -> dict[str, str]` maps these fields to Phase 13 env names. The API builds `gs = GenerationSettings.from_env(settings.generation_env())` once.
    - Job specs carry `spec["llm"] = gs.to_mapping()`, the 13 D-05 `from_mapping` keys, and the worker rebuilds `GenerationSettings.from_mapping(spec["llm"])`. API and worker identities therefore use identical options, and workers never read generation settings from `os.environ`.
    - `test_generation_env_round_trip_identity_parity` asserts `from_mapping(gs.to_mapping()) == gs` and equal `components_for` output.
  - `spec["query_embedder"]` travels in the job spec. The synthetic-corpus switch does **not**: it travels only in the worker environment (D-18, R-46), so a spec can never open a synthetic index.
  - Test mode: `allow_synthetic_models` (existing, `config.py:67-68`) admits synthetic inferences (the watermark block and `honesty_level=SYNTHETIC-TESTED`). `allow_fake_llm` admits test doubles, with the test watermark, and implies fixture evidence (13 D-08). **Production never sets `GenerationRequest.allow_fixture_evidence`** (R-45); no setting, spec key or route can set it (`test_production_never_sets_allow_fixture_evidence`).
  - New properties: `assistant_db_path`, `resolved_assistant_dir`, `resolved_indexes_dir`, `resolved_knowledge_dir`, `resolved_audit_db`, `gpu_lock_path` (`resolved_jobs_dir / "gpu.lock"`), `pipeline_test_mode` (= `pipeline_gate.pipeline_test_mode(llm_provider=…, retriever=…, allow_fake_llm=…)`, D-28).
- **D-20 Documentation.**
  - `docs/DEV_GUIDE.md` §Configuration (`:63-81`) lists every D-18 key.
  - §Troubleshooting (`:118-130`) gets a row for each new code, plus rows for the `gpu_lock_divergent` warning (use an absolute `WSI_JOBS_DIR`) and for the R-40 guard failing (stop submitting jobs in the dev app while tests run).
  - `.env.example` is edited **by the user**, because an agent deny rule blocks the file.

### F. Assistant store and artifacts (SVC-05; R-17, R-18)
- **D-21 `src/ai/wsi_ai/workers/assistant_store.py`** (stdlib only), class `AssistantStore(db_path)`.
  - Connection discipline follows `JobStore` (`job_store.py:142-162`): a short-lived connection per call, WAL, `busy_timeout=30000` and `BEGIN IMMEDIATE`, plus `PRAGMA foreign_keys=ON`.
  - `MIGRATIONS: list[tuple[int, str]] = [(1, SCHEMA_V1)]`, applied in order under `PRAGMA user_version`. A newer version raises `AssistantStoreVersionError` and the app fails loudly at startup.
  - **Phase 15 appends `(2, reports DDL)`** (15 D-42). Phase 14 creates no `reports` table.
  - The audit DB is Phase 13's `WSI_AUDIT_DB`, which by default sits in the same directory.
  - Methods include `upsert_insight_queued`, `mark_insight`, `get_insight`, `latest_insight(inference_id, language)`, `get_or_create_conversation`, `add_turn`, `get_turn`, `turns`, `active_turn`, `complete_turns_for_answer`, `fail_turns_for_answer`, `delete_conversation -> orphaned answer_ids`, `referenced_index_ids` and `active_rows`.
- **D-22 `SCHEMA_V1`:**
  ```sql
  CREATE TABLE insights (insight_id TEXT PRIMARY KEY, inference_id TEXT NOT NULL, slide_id TEXT NOT NULL,
    model_id TEXT NOT NULL, language TEXT NOT NULL CHECK (language IN ('en','vi')), index_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed')), job_id TEXT, request_id TEXT,
    outcome TEXT CHECK (outcome IN ('generated','repaired','fallback','refused')), error_code TEXT, error_message TEXT,
    synthetic INTEGER NOT NULL DEFAULT 0, honesty_level TEXT NOT NULL, identity_json TEXT NOT NULL,
    answer_sha256 TEXT,                                           -- sha256 of answer.json, set on completion (read_answer's expected_sha256)
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT);
  CREATE INDEX idx_insights_inf ON insights (inference_id, language, created_at);
  CREATE TABLE conversations (conversation_id TEXT PRIMARY KEY, inference_id TEXT NOT NULL, slide_id TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('en','vi')), created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE (inference_id, language));
  CREATE TABLE qa_turns (qa_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    turn_index INTEGER NOT NULL, question_text TEXT NOT NULL,     -- SanitizedQuestion.text (sanitised + PII-redacted)
    question_id_text TEXT NOT NULL,                               -- SanitizedQuestion.id_text (identity input)
    question_sha256 TEXT NOT NULL,                                -- SanitizedQuestion.raw_sha256 (of the RAW question)
    redactions INTEGER NOT NULL DEFAULT 0, truncated INTEGER NOT NULL DEFAULT 0,
    sanitized_json TEXT NOT NULL,     -- full SanitizedQuestion serialisation (R-35); it has raw_sha256, never raw text
    suggested_key TEXT, answer_id TEXT NOT NULL,
    route_category TEXT NOT NULL, route_urgent INTEGER NOT NULL DEFAULT 0, router_version TEXT NOT NULL,
    injection_flags_json TEXT NOT NULL DEFAULT '[]', index_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed')), job_id TEXT, request_id TEXT,
    outcome TEXT CHECK (outcome IN ('generated','repaired','fallback','refused')), error_code TEXT, error_message TEXT,
    synthetic INTEGER NOT NULL DEFAULT 0, honesty_level TEXT NOT NULL,
    answer_sha256 TEXT,                                           -- as in insights
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT, UNIQUE (conversation_id, turn_index));
  CREATE INDEX idx_qa_answer ON qa_turns (answer_id, status);
  ```
  - There is no raw-output column anywhere. Raw LLM text exists only in `audit.sqlite3 generation_attempts.raw_output_text`, which the API never reads (R-18).
  - Raw question text is never stored.
  - **R-35 round trip.** The API persists the sanitiser output it computed once. The worker rebuilds the `SanitizedQuestion` from `sanitized_json` (Phase 13's constructor; the scalar columns are denormalised copies for queries) and never re-sanitises (`test_sanitized_question_round_trip_from_qa_turns`).
- **D-23 IDs** (R-17, `^prefix_[0-9a-f]{16}$`).
  - `ins_` and `ans_` are deterministic. They come from Phase 13 identity (D-02 builder). Their `index_id` component is `WSI_RAG_INDEX_ID` if set, else `active.json`, else the FixtureRetriever identity in fixture mode.
  - `conv_` and `qa_` are random: prefix + `uuid4().hex[:16]`, as at `job_store.py:176`.
  - The patterns (`INSIGHT_ID_PATTERN`, `ANSWER_ID_PATTERN`, `CONVERSATION_ID_PATTERN`, `QA_ID_PATTERN`) are defined in `assistant_store`. `idx_` and `chk_` patterns come from Phase 11.
  - A malformed path ID gives 404, following the `get_job` convention (`analysis_service.py:340-344`).
- **D-24 Artifacts.** 13 D-52 leaves the persistent cache to Phase 14, so Phase 14 is the single artifact writer. New torch-free `src/ai/wsi_ai/workers/answer_cache.py::FileAnswerCache(root=<processed>/<slide_id>/insights)` implements Phase 13's `AnswerCache` protocol (`get(answer_id, components)`, `put(answer_id, components, answer, evidence_packs, *, evidence_sha256)`) plus `delete(answer_id)` and `read_answer(answer_id, *, expected_sha256=None)`, which Phase 15's report path expects.
  - Artifacts are stored as `<root>/<ins_|ans_>/{answer.json, evidence.json, identity.json}` and written atomically (tmp directory + `os.replace`, the `atomic_publish_dir` pattern).
  - **`evidence.json` only through Phase 12's `wsi_ai.evidence_io` (R-50, XR-16).** The pipeline calls `put(answer_id, components, answer, evidence_packs, *, evidence_sha256)` at its last step (13 D-52, D-57 step 10). Inside the tmp directory, `put` calls `evidence_sha256_written = write_evidence_json(tmp/"evidence.json", evidence_packs)`; the file is in canonical order by intent (`summary`, `next_steps`, `follow_up`). `put` requires `evidence_sha256_written == evidence_sha256`, the value Phase 13 computed as `sha256(evidence_json_bytes(packs))` and stored as the audit's `evidence_packs_sha256`. It then re-reads the file with `read_evidence_json(path, expected_sha256=evidence_sha256)`, which checks the file hash, the canonical order and every pack's `content_sha256`. A mismatch aborts the publish (`artifact_missing`, logged `evidence_checksum_mismatch`). `identity.json` records `evidence_sha256` and `answer_sha256`. `get` reads the packs only with `read_evidence_json(path, expected_sha256=identity["evidence_sha256"])`. No Phase 14 module writes or parses `evidence.json` any other way (`test_no_second_evidence_serialiser`).
  - For router-terminal answers the API calls `cache.put` itself, and no `evidence.json` is written.
  - Reads use `cache.get(id, IdentityComponents(**row.identity_json))` followed by `AnswerContract.model_validate`. A miss or mismatch marks the row `failed/artifact_missing`, and the next POST regenerates.
  - **`read_answer(answer_id, *, expected_sha256=None)`**: `expected_sha256` is the row's `answer_sha256` (D-22), written in the same transaction that completes the row. Phase 15's report path passes it (15 D-39), and a mismatch is a miss. `14-02-SUMMARY` records this as the sha source.
  - Helper: `answer_cache_root(processed_dir, slide_id) -> Path`.
- **D-25 Delete and prune.**
  - `DELETE /api/conversations/{id}` returns 409 `turn_in_progress` while a turn is active. Otherwise it deletes the conversation and its turns (cascade), and calls `FileAnswerCache.delete` for every `ans_` that no remaining turn references. Insights are untouched.
  - The append-only audit keeps the redacted question (R-18; open question 2).
  - The Phase 11 `index prune` keeps `referenced_index_ids()`, collected from both insights and turns, through Phase 11's `index_refs.external_reference_ids(settings)` hook, which Phase 14 fills.
- **D-26 Reconciliation.** On every read of a `queued` or `running` row:
  - The job is located by **dedup key**, `jobs.latest(insight_id | answer_id)` (`job_store.py:200`), not by the stored `job_id`. D-28 upserts the row before `submit` returns, so a row whose `job_id` is NULL and which is younger than 30 s counts as pending, never as missing (`test_reconcile_young_row_without_job_id_is_pending`).
  - If its job is `failed` (for example `worker_crashed` or `interrupted`, `job_service.py:151-154`, `job_store.py:277-288`) or missing, the row is marked `failed` with the job's code, and `AuditStore.finish_orphaned(job_id, "interrupted")` runs.
  - If its job is `completed` but the row is not, the row is completed from the artifact, or marked `artifact_missing`.
  - `AssistantService.reconcile_all()` runs once in the lifespan, after `job_service.start()`.
  - Failed results are never cached.

### G. API (SVC-04; all under `/api`, opaque IDs only)
- **D-27 Routes** live in `src/backend/app/api/routes/assistant.py`. The names match Phase 15 D-02.

  | Method + path | Success | Behaviour |
  |---|---|---|
  | `GET /assistant/status?lang=en\|vi` | 200 | D-37 |
  | `GET /assistant/safety-texts?lang=` | 200 | Phase 10's path is kept; its content comes from D-32 |
  | `GET /assistant/suggested-questions?lang=` | 200 | D-32 |
  | `POST /inference/{inference_id}/insight` `{language}` | 200 completed (cached) · 202 queued or running | D-28 |
  | `GET /inference/{inference_id}/insight?language=` | 200 · 404 `insight_not_found` | the current-identity row, else the latest one (`is_current:false`). **Never** generates (Q-H) |
  | `GET /insights/{insight_id}` | 200 | polling target |
  | `POST /inference/{inference_id}/followups` `{question, language, suggested_key?}` | 200 router or cached answer · 202 job | D-29 |
  | `GET /qa/{qa_id}` | 200 | polling target |
  | `GET /inference/{inference_id}/conversation?language=` · `GET /conversations/{id}` | 200 | with no conversation: `conversation_id:null`, `turns:[]` |
  | `DELETE /conversations/{conversation_id}` | 204 · 409 | D-25 |
  | `GET /evidence/{index_id}/chunks/{chunk_id}?lang=` | 200 · 404 | D-31 |

- **D-28 Insight creation** (`AssistantService.create_insight`):
  1. Check `INFERENCE_ID_PATTERN` (`results.py:24`), else 404 `inference_not_found`. Resolve and check freshness with Phase 10's `AnalysisService.require_fresh_inference(id)` (10 D-08). Only if it is absent, add `AnalysisService.resolve_inference(id) -> (slide_id, result_dict)`, reusing `get_inference` (`analysis_service.py:313-332`) and `load_inference_result` (`results.py:38-48`).
  2. Staleness: `registry.file_version(abs_path) != result["slide_version"]` (the pattern at `analysis_service.py:181-183`), inside the Phase 10 helper → 409 `stale_inference`.
     **Then the pipeline-version gate (R-47, XR-07).** New stdlib + torch-free module `src/ai/wsi_ai/workers/pipeline_gate.py::require_current_pipeline(result, *, test_mode: bool) -> None`, the one implementation used by the API (here, before any cache lookup), by the worker runners (D-30) and by Phase 15's report path (handoff):
     - it raises `InferencePipelineStaleError` → **409 `inference_pipeline_stale`** ("This analysis was produced by an older inference pipeline; re-run the analysis") when `result["model_provenance"] == PROVENANCE_TRAINED` and either `result.get("pipeline_version") != INFERENCE_PIPELINE_VERSION` (a missing value counts as stale) or the running `INFERENCE_PIPELINE_VERSION` is below `MIN_PERSISTABLE_PIPELINE_VERSION = "1.1.0"` (compared as integer tuples). The second clause enforces the 09-02 partial gate in code: if 14-02 merges before 09-02, no trained-provenance output can be persisted at all until the bump lands;
     - **exempt, and always watermarked:** synthetic-provenance results (admitted only with `allow_synthetic_models`; 13 D-08 watermarks them), and test mode. Production has neither;
     - **`test_mode` comes from one named helper**, `pipeline_gate.pipeline_test_mode(*, llm_provider: str, retriever: str, allow_fake_llm: bool) -> bool`, which is true only when `allow_fake_llm` and (`llm_provider == "fake"` or `retriever == "fixture"`); in both cases 13 D-08 forces the output synthetic and watermarked. The backend exposes it as the property `Settings.pipeline_test_mode`. The API computes it once and writes it into every assistant job spec as `spec["pipeline_test_mode"]`, and the runners pass that value to `require_current_pipeline`. Phase 15's report service and its `report_pdf` worker reuse the same helper and the same `pipeline_test_mode` spec field (15 D-05 handoff), so there is one derivation (`test_pipeline_test_mode_helper`);
     - it runs **before** the cached-artifact lookup of step 6, so insights, cache hits and LLM follow-ups for a stale inference are refused and nothing is written (no row, turn, artifact, audit row or job). **Exemption (orchestrator decision 2026-09-29, R-47 clarification):** router-terminal template answers (self-harm crisis, urgent-only, dosage, prognosis, out-of-scope/prompt-attack) contain no model-derived content, so they are answered and persisted even for a stale inference. The pipeline gate therefore runs in D-29 *after* routing, and only on the LLM path. For an `urgent_first` question whose secondary category would need the LLM, a stale inference gets the router's urgent-only template (13 D-31) with 200 instead of a 409, so emergency guidance is never blocked (13 D-08: safety templates are always available). The fixed texts also stay available through `GET /assistant/safety-texts`;
     - after 09-02 the current version is `"1.1.0"`, so every 1.0.0 real-provenance inference must be re-run before it gets an insight, answer or report. Real-data persistence depends on 09-02 (partial-phase gate, 14-02); synthetic development runs earlier and stays exempt;
     - **its tests read Phase 9's shared fixture `src/ai/tests/fixtures/inference_pipeline_versions.json`** (shipped by 09-02) and build no cases of their own. Its three cases give: the 1.0.0 real-provenance result → 409 `inference_pipeline_stale`; the current 1.1.0 result → accepted and persisted; the synthetic result → exempt and watermarked (`test_pipeline_gate_shared_fixture_cases`, `test_stale_pipeline_version_refused_409`, `test_worker_refuses_stale_pipeline_version`, `test_synthetic_result_exempt_and_watermarked`, `test_real_provenance_1_0_0_refused_fresh_1_1_0_persists`). Because the fixture arrives with 09-02, these tests run in 14-02 task 7 and must pass, not skip, for the plan to close.
  3. `result["model_provenance"] == PROVENANCE_SYNTHETIC` (`checkpoint.py:46`) without `allow_synthetic_models` → 409 `synthetic_model_refused`. This is checked before the registry so the code is precise.
  4. `model_registry.load_contract` (`model_registry.py:88-94`), else 404 `model_unavailable` (`MODEL_UNAVAILABLE_MESSAGE`, `:32`).
  5. Compute `ins_` with `components_for`. The `index_id` comes from the pin or `active.json` (D-23), which is a file read with no Ollama call.
  6. A completed row with a valid artifact → **200, even while the LLM or index is down** (`test_cached_insight_served_when_llm_unreachable`). An active row whose job is active → 202 with that job.
  7. Only when a job must be submitted: preflight (D-38), then upsert the row as `queued`, then `jobs.submit("insight_report", slide_id, dedup_key=insight_id, spec)`, then store `job_id` → 202.
  - The spec is internal and never exposed: `{kind_version:1, insight_id, inference_id, slide_id, slide_path, expected_slide_version, language, index_id, model_id, model_weights_sha256, processed_dir, models_dir, indexes_dir, knowledge_dir, assistant_db, audit_db, retriever, llm, allow_synthetic_models, allow_fake_llm, pipeline_test_mode, query_embedder, ollama_host, gpu_lease_wait_s}`. Every directory is absolute (R-42). There is no `allow_synthetic_corpus` and no `allow_fixture_evidence` key (R-45, R-46). The worker adds `_job_id` at dispatch (D-09).
  - The job result holds pointers only: `{insight_id, outcome, request_id, cache_hit}`.
  - No insight is ever submitted automatically.
- **D-29 Follow-up** (`AssistantService.ask`):
  1. Steps 1–4 of D-28 **except** the R-47 pipeline-version gate, which moves to step 3b: after `route_question`, if the route is router-terminal (template answer, no LLM), the turn is answered and persisted regardless of `pipeline_version` (R-47 exemption, recorded as `inference_pipeline_version` in the turn for audit); otherwise `require_current_pipeline` runs before any cache lookup, and a stale inference → 409 `inference_pipeline_stale` (an `urgent_first` LLM route instead gets the urgent-only template, see D-28).
  2. NFC length above `qa_max_question_chars` (500) → 422 `question_too_long`. The UI counts NFC code points (15 D-26). The pydantic bound is `max_length=2000`.
  3. `sanitize_question` **once**; `EmptyQuestionError` → 422 `question_empty`. Then `route_question(sq, language)`. The `SanitizedQuestion` is persisted in the turn (D-22, R-35).
  4. Get or create the conversation for (inference, language). ≥ `qa_max_turns` → 409 `conversation_limit_reached`. An active turn → 409 `turn_in_progress`.
  5. **Terminal** (self_harm, dosage_prescription, prognosis_stage, prompt_attack, out_of_scope, urgent-only):
     - `answer_router_terminal(sanitized=sq, …)` renders the answer and writes the audit row, with zero provider calls (13 D-31). The `SanitizedQuestion` computed in step 3 is passed and never re-sanitised (R-35);
     - then `cache.put` and a completed turn → **200** `refused`;
     - this is served **even when the LLM or index is down**.
  6. **Non-terminal:**
     - compute `ans_` (`components_for` with `question_id_text=sq.id_text`);
     - a valid completed artifact → completed turn → 200, even while the LLM or index is down;
     - otherwise preflight, then a queued turn plus `jobs.submit("insight_followup", slide_id, dedup_key=answer_id, spec{qa_id, answer_id, …})` → 202. The spec never holds question text; the worker reads the turn row;
     - when `decision.urgent_first` is set, the 202 body carries `urgent_notice = render_urgent_block(language, texts)`.
  - The worker completes every active turn that shares the `answer_id`.
  - Follow-ups are stateless: no history is passed (R-15, T-INJ-14).
- **D-30 Runners** in `src/ai/wsi_ai/workers/assistant_jobs.py`. The module import is torch-free and qdrant-free; heavy imports sit inside the functions. Entry points: `run_insight_report_job(spec, progress)` and `run_insight_followup_job(spec, progress)`. Each one:
  1. Builds `GenerationSettings.from_mapping(spec["llm"])` (D-19).
  2. Marks the store rows `running`.
  3. Reloads the result. A stale slide (`slide_identity.slide_file_version`) gives `stale_inference`. Then `pipeline_gate.require_current_pipeline(result, test_mode=spec["pipeline_test_mode"])` (D-28, R-47) runs again before `run_generation`, so a job never persists an insight or answer (a Phase 13 cache hit included) for a stale trained-provenance inference → job code `inference_pipeline_stale`.
  4. Builds the components:
     - `make_provider`;
     - the retriever: `FixtureRetriever`, or the production `RetrieverAdapter` (13 D-58) over Phase 12's `open_rag_index` and `GraphRAGRetriever` (R-46, XR-04):
       ```python
       settings = RetrievalSettings.from_env(
           os.environ,                                  # the worker's own env; the only carrier of WSI_ALLOW_SYNTHETIC_CORPUS
           indexes_dir=Path(spec["indexes_dir"]),       # absolute (R-42)
           knowledge_dir=Path(spec["knowledge_dir"]),   # absolute (R-42)
           ollama_host=spec["ollama_host"])
       rag = open_rag_index(settings, spec["index_id"],
                            embedder=FakeHashEmbedder(spec_from_manifest) if spec["query_embedder"] == "fake" else None)
       ```
       - The synthetic switch travels only inside `environ`: the worker's process environment, where `JobService(worker_env=…)` sets `WSI_ALLOW_SYNTHETIC_CORPUS=1` exactly when the backend's env-sourced `allow_synthetic_corpus` (which requires `allow_fake_llm`) is on, and removes it otherwise (D-18). `RetrievalSettings` reads it with Phase 11's `synthetic_corpus_allowed` rule (only `"1"`). A spec key cannot enable it. The explicit `index_id` pins the index, so a stray `WSI_RAG_INDEX_ID` never redirects it. A relative directory fails in `from_env` with `PathConfigError` → `config_invalid`.
       - Every old call shape `open_rag_index(indexes_dir, …, knowledge_dir, *, allow_synthetic=…, ollama_host=…)` is gone (`test_retriever_adapter_open_call_shape`), and Phase 11's opener is never called directly.
       - `embedder` is Phase 11's `FakeHashEmbedder` when `spec["query_embedder"] == "fake"` (its `verify()` also requires the env switch), else `None`, so Phase 12's wrapper builds the pinned Ollama query embedder from the manifest (12 D-06/D-20).
       - If the manifest's embedder provider differs from `query_embedder`, the result is `index_incompatible` (`embedder_mismatch`).
       - Failures raise Phase 11's exception classes (re-exported by Phase 12, R-46), whose `error_code` and `.reason` map to `index_unavailable`, `index_incompatible` or `llm_unavailable` without an import table (D-10, D-11);
     - `SafetyEngine("rules_v1")`, texts and glossary;
     - the attribution resolver: `RegistrySnapshotResolver(sources.json)`, or `FixtureResolver`;
     - `AuditStore` and `FileAnswerCache` (D-24).
  5. Calls `run_generation(GenerationRequest(kind, language, inference_result, sanitized=<rebuilt from turn.sanitized_json>, suggested_key, job_id=spec["_job_id"], slide_id, allow_synthetic=spec["allow_synthetic_models"], allow_fake_llm=spec["allow_fake_llm"], model_weights_sha256), …, on_stage=progress)`.
     - `allow_fixture_evidence` is **never** passed and stays `False` (R-45). In test mode `allow_fake_llm` implies it; in production fixture evidence is always refused (13 D-08).
     - With `sanitized` set, the pipeline does **not** re-sanitise (R-35). The audit therefore holds the raw sha256, redaction count, truncation flag and injection flags that the API computed (including `special_tokens` and `delimiter_forgery`, which a second pass over redacted text would lose).
     - For an insight, `question` and `sanitized` are None.
  6. Asserts `outcome.answer_id == spec id`, else `identity_mismatch`.
  7. Stage `persisting`: the artifacts were published by the pipeline's own `FileAnswerCache.put` call (13 D-57 step 10), which writes `evidence.json` through `wsi_ai.evidence_io` with the checksum-parity check (D-24, R-50). The rows become completed (outcome, request_id, honesty_level, identity_json, and `answer_sha256` read from the published `identity.json`).
  8. Returns pointers.
  - On any exception, the rows are marked failed (`classify_error(..., torch_free=True)`) and the exception is re-raised.
  - API/worker `ans_` parity holds by construction, because both use `sq.id_text`. `test_sanitize_idempotent_for_answer_identity` stays as a secondary guard.
- **D-31 Evidence chunk.**
  - Validate `idx_` and `chk_`. Open only `<indexes_dir>/<index_id>` with a completed manifest. Non-active indexes are allowed, because older insights cite them. In fixture mode the answer is 404.
    - An index with synthetic chunks is served only when `allow_synthetic_corpus` is set; otherwise → 404 `evidence_not_found`. Each response carries `fixture: bool` from `is_fixture_source` (R-32).
  - Read `chunks.jsonl` and `sources.json` through the Phase 11 reader, with an LRU of 4 indexes and a `chunk_id` → line map.
  - Attribution comes from Phase 13's `RegistrySnapshotResolver`, the same projection as the answer evidence.
  - Response: `{index_id, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, guideline_context, citation{text, locator}, url, licence{id, display_excerpt}, language, snippet, snippet_withheld, attribution{credit_line, translation_notice, as_at}, retrieved_at, source_status, fixture}`:
    - `url` is `https:` only, else null;
    - `snippet` is null with `snippet_withheld:"grounding_only"` when not displayable (for example NHS, R-12);
    - `translation_notice` appears only with `lang=vi`;
    - `source_status` is `active`, `revoked` or `unknown`, from the current `knowledge/sources.yaml`.
  - Unknown IDs → 404 `evidence_not_found`.
- **D-32 Texts** (R-21, single source).
  - `GET /assistant/safety-texts?lang=` → `{lang, sets:[{name, version, sha256, review_status}], texts:{key:text}, unverified_keys:[…]}`, merged from `TEXT_SETS = ("safety_texts.v1", "assistant_ui.v1")` through Phase 13's `load_text_set(name, version)` / `load_texts(lang, sets=…)` (13 D-42; added in the owner via D-02 if missing). Phase 15 appends its report text set (15 D-34/D-35). The response keeps Phase 10's `lang`, `texts` and `unverified_keys` fields, and switching the source also switches ScreeningService's texts, because both use the same `app.state.safety_texts` object (10 D-46).
  - **A key defined in two sets is a startup error** (`TextSetConflictError`, raised in the lifespan; `test_duplicate_text_key_across_sets_fails_startup`).
  - **Identity:** `ins_`/`ans_` hash **only** `safety_texts.v1` (13 D-42). `assistant_ui.v1` and report texts never enter the identity (`test_identity_hashes_only_safety_texts`).
  - Phase 10's handler is switched to this service. A test asserts exactly one route for the path.
  - New `src/ai/wsi_ai/generation/texts/assistant_ui.v1.{en,vi}.yaml` (one file per language, the 13 D-42 schema and naming) holds the **status messages** `assistant.status.{server_unreachable, unsupported_version, model_missing, digest_mismatch, busy_gpu, ready_cold, ready_warm, index_missing, index_incompatible, assistant_disabled}`.
    - The EN wording follows GENERATION §2.7 and REPORT-UI §3.4, for example "AI Insight unavailable — the local language model service is not running. The model prediction above is unaffected."
    - VI is UNVERIFIED.
    - **Key ownership:** Phase 14 owns `assistant.status.*` (backend, served in the status `message`; Phase 10 assigns that namespace to Phase 14). Phase 15 owns `assistant.reason.*` (frontend chrome, 15 D-32), including `model_unavailable`, `no_inference`, `inference_stale`, `synthetic_refused` and `status_unknown`. Neither phase defines the other's namespace, and `14-02-SUMMARY` records the split for 15 D-01.
    - **New codes and their texts:** `path_config` (05 D-49) and `inference_pipeline_stale` (R-47) get fixed EN entries in `PUBLIC_MESSAGES` (the job and HTTP `detail` text), DEV_GUIDE troubleshooting rows, and a handoff to Phase 15 to add `assistant.reason.path_config` and `assistant.reason.inference_pipeline_stale` (EN + VI, VI UNVERIFIED). Neither is a status `reasons[]` entry: `path_config` is a job failure, and the stale version shows through `versions.inference_pipeline` (D-37).
  - `GET /assistant/suggested-questions?lang=` → `[{key, text, unverified}]` from `texts/suggested_questions.v1.yaml` (created here if Phase 13 has not). The order is `next_steps` ("What should I do right now?"), `tests` ("What tests or evaluations might the doctor recommend?"), `subtype_meaning`, `heatmap_meaning`, `reliability`, `specialist` (REPORT-UI §5.3). All 12 entries (EN + VI) must route non-terminal.
- **D-33 Response schemas** in `src/backend/app/schemas/assistant.py`, all with `ConfigDict(extra="forbid")`. Field names follow Phase 15 D-04.
  - `InsightRequest{language: Literal["en","vi"]}`.
  - `FollowupRequest{question: str (1..2000), language, suggested_key: str | None}`. `suggested_key` matches `^[a-z_]{1,32}$` and is set to null when it is not a served key.
  - `InsightResponse{insight_id, inference_id, slide_id, language, status, stage, tokens_out, job: JobInfo | None, outcome, answer: AnswerContract | None, error_code, error_message, synthetic, honesty_level, index_id, is_current, stale, created_at, finished_at}`.
  - `QATurnResponse{qa_id, conversation_id, inference_id, turn_index, language, question, suggested_key, router_category, urgent_notice, status, stage, tokens_out, job, outcome, answer, error_code, error_message, synthetic, honesty_level, created_at, finished_at}`.
  - `ConversationResponse{conversation_id, inference_id, language, stale, turns, limits{question_max_chars, max_turns}}`.
  - `EvidenceChunkResponse`, `SuggestedQuestion`, `SafetyTextsResponse`, `AssistantStatusResponse`.
  - `answer` is Phase 13's `AnswerContract` served **unchanged**. `stage` and `tokens_out` come from the job record (`progress_done` during `generating`).
  - The no-raw guarantee has three tests:
    - **a schema walk** (`test_response_models_have_no_raw_fields`) over every response model's `model_json_schema()`, including `$defs` and the nested `AnswerContract`. No field name may match the anchored pattern `^(raw|raw_.+|.+_raw|prompt.*|.+_prompt|messages|.+_messages|spec|spec_json|path|.+_path|.+_dir|host|port|pid|worker_pid)$`, unless it is on the **reviewed allowlist**, a constant in the test file with one comment line per entry:
      - `prompt_set_version` and `prompt_template`: version strings such as `prompts-1.0.0` and `report.v1@<sha12>`;
      - `prompt_templates`: a map of template name to `name@sha12`, never template text;
      - `kg_path`: a KG node-id triple `[subject_id, relation, object_id]`, never a filesystem path.
      - Adding an entry needs a review note in the plan SUMMARY. The Phase 13 contract is never changed to satisfy the test;
    - **a runtime sentinel** (the substantive guarantee): the `raw_sentinel` scenario emits `RAW-SENTINEL-7f3a` in text the engine removes. It must be present in `audit.sqlite3` and absent from every response body, from `jobs.result_json`, `message` and `error_message`, and from the worker log;
    - **a privacy scan (R-28):** `test_public_payloads_pass_privacy_scan` runs `wsi_ai.privacy.scan_public_payload(body, url_fields=EVIDENCE_URL_FIELDS)` over every JSON body that `test_assistant_api.py` and `test_assistant_status.py` receive.
      - No `PATH_LIKE`, `TCGA_BARCODE` or `GDC_UUID` may appear. `INTERNAL_ID` applies to free-text fields; the opaque ID fields are the documented API.
      - URLs are allowed only in citation and attribution fields.
      - There is no ad-hoc "no `/`" check.
- **D-34 HTTP errors** are appended after `errors.py:129-131`, following the `WsiError` pattern at `:23-31`. The body stays `{error:{code, detail}}` (`schemas/slides.py:61-67`), which `api.ts:36-49` reads.

  | Class | Code | HTTP |
  |---|---|---|
  | `LlmUnavailableError`, `LlmUnsupportedVersionError`, `LlmModelMissingError`, `LlmDigestMismatchError` | `llm_unavailable`, `llm_unsupported_version`, `llm_model_missing`, `llm_digest_mismatch` | 503 |
  | `IndexUnavailableHttpError`, `IndexIncompatibleHttpError`, `AssistantDisabledError` | `index_unavailable`, `index_incompatible`, `assistant_disabled` | 503 |
  | `SyntheticModelRefusedError`, `ConversationLimitError`, `TurnInProgressError`, `InferencePipelineStaleHttpError` | `synthetic_model_refused`, `conversation_limit_reached`, `turn_in_progress`, `inference_pipeline_stale` (R-47, D-28) | 409 |
  | `QuestionTooLongError`, `QuestionEmptyError` | `question_too_long`, `question_empty` | 422 |
  | `InsightNotFoundError`, `QaTurnNotFoundError`, `ConversationNotFoundError`, `EvidenceNotFoundError` | `insight_not_found`, `qa_not_found`, `conversation_not_found`, `evidence_not_found` | 404 |

  - `stale_inference` (409) comes from Phase 10. Add it here only if Phase 10 did not.
  - The `…HttpError` suffix keeps these backend `WsiError` wrappers distinct from Phase 11's index exception classes and from `wsi_ai.workers.errors.InferencePipelineStaleError` (XR-10): the API maps status and gate results onto them, while the worker path classifies the `wsi_ai` classes by `error_code`. Both paths give the same code string.
  - The rule: 503 means "an assistant dependency is not ready"; 409 means "a request-state conflict".
- **D-35 Wiring.**
  - `deps.py` gains `get_assistant_service` and `get_assistant_status_service` (the `:40-41` pattern).
  - Lifespan, after `main.py:70`:
    1. `AssistantStore(settings.assistant_db_path)`, so migrations run at startup, and the text-set conflict check (D-32).
    2. `LLMStatusService(settings, job_service.store)`.
    3. `AssistantService(settings, analysis_service, job_service, store, status=…)`.
    4. After `job_service.start()` (`:71-72`, which now writes the dispatcher heartbeat, D-07), `reconcile_all()`.
    5. The one-time `gpu_lock_divergent` check (D-13).
  - `JobService` is constructed with `gpu_lock_path=settings.gpu_lock_path` and `yield_min_priority=YIELD_MIN_PRIORITY`.
  - The `finally` block (`:80-82`) closes the status service's HTTP client first.
  - Nothing contacts Ollama at startup.
  - CORS `allow_methods` (`main.py:89`) gains `"DELETE"`. The router is included after `:96`.
  - With `assistant_enabled=false`, every generation, Q&A and evidence route returns 503 `assistant_disabled`. Status and texts still answer.

### H. Assistant status (SVC-03; GENERATION §2.7; REPORT-UI §3.3)
- **D-36 `src/backend/app/services/assistant_status.py::LLMStatusService(settings, job_store)`.**
  - `snapshot(lang)` uses a single Phase 13 `probe()`: only `GET /api/version`, `/api/tags` and `/api/ps`, each with a timeout of `ollama_probe_timeout_s` (`WSI_OLLAMA_PROBE_TIMEOUT_S`).
  - It **never** issues a POST and never calls `/api/chat`, `/api/generate`, `/api/embed` or `/api/pull`.
  - The result is cached for `assistant_status_ttl_s` behind a `threading.Lock` single-flight, because sync routes run in the threadpool.
  - `llm.state` precedence: `server_unreachable` > `unsupported_version` > `model_missing` > `digest_mismatch` > `busy_gpu` > `ready_warm` | `ready_cold`.
  - `busy_gpu` means `GpuLease.read_holder` shows a torch-kind job or a CLI. It is not an error. An LLM-job holder keeps `ready_*` and sets `gpu.state=busy_llm_job`.
  - The embedder check compares the index manifest's embedder model and digest with the same `/api/tags`.
  - The index check is manifest-level only; the job runs full RETRIEVAL §9.1 verification. Index states: `ready`, `missing`, `empty`, `corrupt`, `incompatible`. `reason_code` ∈ `no_active_index`, `dir_missing`, `manifest_incomplete`, `id_mismatch`, `zero_chunks`, `embedder_missing`, `embedder_digest_mismatch`, `schema_unsupported`, `synthetic_corpus_refused`, `fixture`.
  - With the fake provider, the state follows the scenario.
  - Queue counts come from `count_by_status(kinds_for_lane(lane))`.
- **D-37 Contract `assistant-status/1`:**
  ```json
  {"schema_version":"assistant-status/1","enabled":true,"checked_at":"…Z","cache_ttl_s":5,"lang":"en",
   "llm":{"provider":"ollama","model":"qwen2.5:7b-instruct-q4_K_M","state":"busy_gpu","digest_pinned":"845dbda0…697e",
          "digest_installed":"…","server_version":"0.32.4","loaded":false,"size_vram":null,"other_models_loaded":0,
          "busy":{"purpose":"batch_features","job_type":null,"stage":null,"progress_pct":8}},
   "embedder":{"model":"bge-m3:567m","state":"ready"},
   "index":{"state":"ready","reason_code":null,"index_id":"idx_…","kg_version":"…","chunk_count":271,"doc_count":20,
            "evidence_languages":["en"],"built_at":"…"},
   "gpu":{"state":"busy_cli","holder":{"kind":"cli","purpose":"batch_features","job_type":null,"stage":null,"progress_done":12,"progress_total":150}},
   "queue":{"gpu":{"running":1,"queued":0},"cpu":{"running":0,"queued":0}},
   "languages":["en","vi"],"ruleset_version":"rules_v1",
   "versions":{"router":"router-1.0.0","prompts":"prompts-1.0.0","glossary":"gloss_v1","texts":"texts-1.0.0","generation":"gen-1.0.0","inference_pipeline":"1.1.0"},
   "test_mode":{"fake_provider":false,"fixture_retriever":false,"synthetic_models_allowed":false},
   "can_generate":true,"reasons":[],
   "message":{"key":"assistant.status.busy_gpu","text":"Queued — waiting for the GPU (…)","unverified":false,"admin_hint":null}}
  ```
  - `versions.inference_pipeline` is the running `INFERENCE_PIPELINE_VERSION` (R-47; `"1.1.0"` after 09-02), so the UI can compare it with an inference's `pipeline_version` and show the stale reason before the first refused request. It is a status field, never a `reasons[]` entry, and `can_generate` ignores it (`test_status_versions_include_inference_pipeline`).
  - `gpu.state` ∈ `free`, `busy_torch_job`, `busy_llm_job`, `busy_cli`.
  - `reasons[]` uses **the D-38 preflight error codes**, so status, HTTP errors and the UI share one vocabulary: `assistant_disabled`, `llm_unavailable`, `llm_unsupported_version`, `llm_model_missing`, `llm_digest_mismatch`, `index_unavailable` (missing or empty), `index_incompatible` (corrupt or incompatible, including the embedder). The order follows the `llm.state` precedence.
  - **Deltas for Phase 15**, recorded in `14-03-SUMMARY` for 15 D-01/D-31 reconciliation:
    - `llm_unsupported_version` is a separate reason, and the reviewed 15-CONTEXT already treats it as a separate state, so this is no longer a delta;
    - the index states are `ready|missing|empty|corrupt|incompatible` (`corrupt` instead of 15's `index_invalid`, and no `stale`, because only the pinned or active index is reported);
    - `assistant_disabled` is emitted with `enabled:false`;
    - `message.key` is in `assistant.status.*` (D-32).
  - `can_generate` is true when `reasons` is empty; busy and cold are not reasons.
  - `admin_hint` is `"ollama pull <tag>"`, and only for `model_missing`.
  - The response contains no host, port, filesystem path or PID. This is checked by the D-33 field-name ban and by `wsi_ai.privacy.scan_public_payload` (R-28).
- **D-38 Preflight mapping** (from the cached snapshot):

  | Status | Result |
  |---|---|
  | assistant disabled | 503 `assistant_disabled` |
  | `server_unreachable` | 503 `llm_unavailable` |
  | `unsupported_version` | 503 `llm_unsupported_version` |
  | `model_missing` | 503 `llm_model_missing` |
  | `digest_mismatch` | 503 `llm_digest_mismatch` |
  | index missing or empty | 503 `index_unavailable` |
  | index corrupt or incompatible (including embedder) | 503 `index_incompatible` |
  | `busy_gpu` or `ready_cold` | 202, queued |

  - No job is created on a failure. Preflight runs **only when a job must be submitted**: router-terminal questions and valid cached artifacts skip it (D-28 step 7, D-29 step 6). The worker repeats every check.
- **D-39 Minimal UI.** No generation UI.
  - New files:
    - `src/frontend/src/features/assistant/types.ts` (`AssistantStatus`);
    - `statusModel.ts` (pure state → tone and admin-hint mapping);
    - `AssistantStatusPanel.tsx`;
    - `src/frontend/src/services/assistantApi.ts` with `getAssistantStatus(lang)`.
  - `jsonOrThrow` and `postJson` are exported from `api.ts`; they are module-private today, at `:36` and `:392`. `ApiError` (`:52-61`) is reused.
  - The panel is mounted in Phase 10's Screening tab through its `assistantSlot` (`screening-assistant-slot`), with `data-testid="assistant-status"`. It polls every 5 s while mounted and while `document.visibilityState === "visible"`. It renders `message.text` with a `lang` attribute and `data-unverified`, shows `admin_hint` only inside a `<details>` element, and shows the busy purpose plus `progress_pct`.
  - `types.ts` and `assistantApi.ts` are the seam files that Phase 15 extends (15 D-01).

### I. Tests, markers, live runs (SVC-06)
- **D-40 Import guard.**
  - New `src/backend/tests/test_import_guard.py` defines `FORBIDDEN_MODULES`.
  - The existing `test_api_process_does_not_import_torch` (`test_analysis_api.py:178-196`, assert at `:191`) switches to that tuple. Its Settings come from the D-17 factory kwargs, with every data directory in tmp (R-40).
  - Every guard also asserts that `wsi_ai.workers.analysis_worker`, `wsi_ai.workers.assistant_jobs`, `wsi_ai.retrieval` and `wsi_ai.testing` are absent from `sys.modules` (D-03).
  - The extension keeps Phase 10's GET routes (screening, model card, about data, explainability) in the guarded app.
  - New subprocess tests exercise every assistant route in two configurations:
    - (a) fake provider, fixture retriever, synthetic allowed, worker enabled: a full insight → poll → follow-up → conversation → delete cycle;
    - (b) `ollama_host=127.0.0.1:9` with the real provider: the status and preflight 503s.
  - A sibling test, `src/ai/tests/test_job_kinds_and_lanes.py::test_job_kinds_import_is_torch_free`, runs in a clean subprocess, because the ai conftest imports torch at `conftest.py:147-156`.
- **D-41 Markers (R-33; Phase 14 owns `src/backend`).**
  - `src/backend/pyproject.toml` `[tool.pytest.ini_options]` (`:41-44`) gains `markers = ["ollama: needs a live local Ollama with the pinned model"]`, and `addopts` becomes `"-ra -q -m 'not ollama'"`. A plain `pytest` therefore deselects live tests, and `pytest -m ollama …` selects them, because the command-line `-m` overrides the one in `addopts`.
  - Phase 13 registers the same marker and `addopts` for `src/ai` (R-33). If Task 0 finds that missing, 14-01 adds it there, because `test_gpu_arbitration_live.py` needs it.
  - Live files use `pytestmark = pytest.mark.ollama` and skip with a reason when a prerequisite is missing. Each skip names the missing one: pinned digests on `/api/tags`, an active index, `data/raw/CMU-1.svs`, the resnet weights, and CUDA for the arbitration tests. `WSI_RUN_OLLAMA_TESTS` is not required; it is at most a secondary guard.
- **D-42 Live runs.**
  - Arbitration writes **one file per test**, atomically, each with `honesty_level`, the test name and the commit, so the two suites never overwrite each other:
    - `test_live_feature_job_unloads_loaded_qwen` (src/ai) → `experiments/benchmarks/assistant_arbitration_live_unload.json`;
    - `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary` (src/backend) → `experiments/benchmarks/assistant_arbitration_live_yield.json`.
    - Each records VRAM before and after, unload ms, lease wait, RSS, `SwapFree` from `/proc/meminfo` before and after, and the OOM count.
  - **Hardware bounds in the yield test** (E; the Phase 4 measurements replace the numbers, and the SUMMARY records the final ones):
    - after `on_release`, the CLI's `torch.cuda.memory_reserved()` must be ≤ 64 MiB, which proves the encoder was dropped;
    - the CLI process's VRAM (nvidia-smi `--query-compute-apps`) must be ≤ 600 MiB, i.e. the CUDA context only;
    - the `SwapFree` decrease over the run must be ≤ 256 MiB. Exceeding it records the run as **FAIL** (`swap_exceeded`), never as a pass.
    - The test also asserts that the follow-up acquires the lease after `yields[0]`, within one slide's time + 30 s.
  - **E2E** `test_live_e2e_cmu1_report_and_followup`, setup:
    - CMU-1, a 16-patch ROI (`save_extraction`, `test_analysis_api.py:33-39`) and resnet features;
    - a synthetic checkpoint written by `write_synthetic_checkpoint` (`:67-93`), extended with `task=`, using the **real task id and LUAD/LUSC labels** (Phase 6 config; placeholder `tcga_nsclc_luad_lusc`) and provenance `synthetic_test_fixture`. Phase 13 refuses unknown tasks (`task_unsupported`) and retrieval filters on `applicable_labels`;
    - real Ollama, the real active index (read-only), `allow_synthetic_models=True`, `allow_fake_llm=False`, `allow_synthetic_corpus=False` (so no `WSI_ALLOW_SYNTHETIC_CORPUS` in the worker env), `allow_fixture_evidence` never set. The synthetic model is exempt from the R-47 gate and watermarked, so this run persists nothing trained;
    - tmp processed, assistant, audit and jobs directories from the D-17 factory. The live run never writes the real DBs (R-40).
  - E2E steps:
    - insight (en), polled for up to 900 s → completed, with outcome ∈ {generated, repaired, fallback}; every cite resolves in `evidence[]`; the watermark block comes first; the audit has `honesty_level=SYNTHETIC-TESTED`;
    - a follow-up with "What tests or evaluations might the doctor recommend?" → completed;
    - EN and VI dosage questions → 200 `refused`, with no job.
  - Output goes to `$WSI_E2E_REPORT` (= `experiments/benchmarks/assistant_e2e_cmu1.json`): per-job queue and GPU wait, stage timings, tokens, outcome, ollama_version, digests, index_id and a hardware snapshot, plus `honesty: "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime"`.
  - Without an active real index, a variant with `WSI_RETRIEVER=fixture` and `allow_fake_llm` (test watermark) is run instead, and the index-dependent part is recorded as BLOCKED.

### J. Architecture record
- **D-43 ADR** in `docs/DECISIONS.md`: "Assistant workloads are lane-scheduled worker jobs".
  - It records: gpu/cpu lanes and priorities; Q&A as job + polling with no token streaming (R-01); the flock lease, Ollama unload and cooperative yield (R-02); router-terminal answers served by the API; and the foreign-model unload policy.
  - The number is **ADR-25**, which the ROADMAP reserves. Today the last ADR is ADR-24 (`docs/DECISIONS.md:333`). If Phases 4–13 have used 25, take the next free number and update the ROADMAP 14-03 line and the REQUIREMENTS DOC-02 reference.

### Claude's Discretion
- Internal helper names beyond those listed, and the internal split of `assistant_service.py`.
- The evidence reader's LRU size and eviction.
- The fake-Ollama server internals.
- The exact EN wording of `PUBLIC_MESSAGES` and `assistant_ui.v1` (non-leaking, GENERATION §2.7 meaning).
- The status panel's markup (no new dependencies; axe-clean).
- Whether `PriorityYielder` is also wired between folds in `run_cv.py`/`run_ablation.py`: add it only if trivial.
- Test file splitting, provided the named tests exist.
- The dispatcher heartbeat interval (≤ 2 s) and freshness threshold (default 10 s), and the `EncoderSlot` shape. The D-42 VRAM and swap bounds may be retuned **only** from Phase 4 measurements, and the change must be recorded in the SUMMARY.
</decisions>

<plan_breakdown>
## Plan Breakdown

### 14-01 — Job kinds + lanes + priority migration + lease holding + Ollama unload in CUDA jobs + cooperative yield
- **Objective:** every AI workload is registry-dispatched, lane-scheduled, prioritised and GPU-arbitrated. Torch-free kinds never load torch.
- **Requirements:** SVC-01 (kinds, lazy imports, torch guard, error codes, sentinel); SVC-02 (lanes, priority, lease, unload, yield; lease race and stale takeover).
- **Files to create:**
  - `src/ai/wsi_ai/workers/{job_kinds,errors}.py` and `src/ai/wsi_ai/runtime/lease_yield.py`;
  - `src/ai/wsi_ai/testing/{__init__,fake_ollama,lease_scripts}.py`, the stdlib-only test support that both suites import (D-17);
  - `src/ai/tests/{test_job_kinds_and_lanes,test_gpu_arbitration,test_gpu_arbitration_live}.py`;
  - `src/backend/tests/{settings_factory,test_paths_agreement}.py`;
  - `experiments/tests/test_prepare_features_yield.py`.
  - `lease_scripts` runs as `python -m wsi_ai.testing.lease_scripts` in two modes: `hold --seconds N [--kind job|cli]`, and `batch --slides N --slide-seconds S --jobs-db P`, which runs the real GpuLease and PriorityYielder over simulated slides.
- **Files to modify:**
  - `src/ai/wsi_ai/workers/{job_store,analysis_worker}.py`;
  - `src/ai/wsi_ai/runtime/gpu_lease.py`, only for D-02 gaps (sidecar ordering, `read_holder`, `pid_alive`);
  - `src/ai/tests/{conftest,test_worker}.py` (dead-port env, `WSI_JOBS_DIR`, the R-40 guard);
  - `src/ai/pyproject.toml`, only if Phase 13 did not register the `ollama` marker (R-33);
  - `src/backend/app/services/{job_service,analysis_service}.py` (lanes, CLI-aware claim, heartbeat, `pid_alive` import; `job_kinds` import);
  - `src/backend/app/core/config.py` (`ollama_host`, `gpu_lease_wait_s`, `ai_max_concurrent_cpu_jobs`, `gpu_lock_path`);
  - `src/backend/app/main.py`, `src/backend/app/schemas/analysis.py`;
  - `src/backend/tests/{conftest,test_analysis_api,test_job_service}.py` (builders delegate to the factory; the R-40 guard);
  - `experiments/prepare_features.py` (`EncoderSlot`, yield hook, R-25 defaults), `src/frontend/src/services/api.ts` (`JobInfo` type).
- **Tasks:**
  0. Interface audit (D-01/D-02). *Verify:* the symbol table is in `14-01-SUMMARY.md`. SUMMARY files of Phases 10–12 that are missing are listed there and re-audited at the start of 14-02.
  1. Test isolation first (D-17, R-40): `settings_factory.py`, the builders delegating to it, the autouse guard and the dead-port and `WSI_JOBS_DIR` env. *Verify:* the existing 88 backend and 207 ai tests stay green, `test_settings_builders_isolate_all_data_dirs` passes, and the recorder test sees no call to `:11434`.
  2. `job_kinds.py` and `errors.py`. *Verify:* registry tests.
  3. JobStore migration and API (D-05/06), including `requeue`; `job_service` switches to Phase 5's `wsi_ai.runtime.filelock.pid_alive`. *Verify:* migration and claim tests; existing `test_worker.py::TestJobStore` stays green.
  4. Worker: registry dispatch with `_job_id`, the 05 D-49 jobs-dir guard kept first (`path_config`), the lease → unload → headroom wrapper (R-26), low-priority deferral, torch guard, `classify_error` rewrite (with `path_config` after `gpu_busy`), None-safe `ThrottledProgress`. *Verify:* worker and arbitration tests, including the subprocess `torch_loaded=False` check and the jobs-dir guard.
  5. JobService lanes, CLI-aware gpu claim, dispatcher heartbeat, `unknown_job_kind` recovery, `JobInfo.priority/lane`. *Verify:* job-service tests; `test_concurrency_is_bounded` (`test_job_service.py:51-60`) stays green.
  6. `lease_yield.py`, `EncoderSlot` and the `prepare_features.py` flags with R-25 defaults. *Verify:* yield and CLI tests, and `test_backend_settings_and_paths_helper_agree_on_gpu_lock`.
- **Tests to add:**
  - `test_job_kinds_and_lanes.py`:
    - `test_job_kind_registry_complete`: 5 kinds, lanes gpu/gpu/gpu/gpu/cpu, priorities 0/0/10/20/10;
    - `test_job_kinds_import_is_torch_free`: subprocess; no FORBIDDEN_MODULES;
    - `test_jobs_db_migration_adds_priority_idempotently`: a literal v0.3 DDL fixture with rows → `user_version` 1, priority 0, rows intact, reopen OK;
    - `test_concurrent_migration_two_processes`: no "duplicate column" error;
    - `test_newer_jobs_db_version_refused`;
    - `test_claim_next_orders_by_priority_then_fifo`;
    - `test_claim_next_filters_by_job_types`;
    - `test_active_jobs_min_priority`;
    - `test_validate_scope_global_sentinel`;
    - `test_throttled_progress_accepts_none_and_message` (`done`/`total` None never raise; the completion flush still happens for ints);
    - `test_requeue_keeps_fifo_position`.
  - `test_worker.py` additions:
    - `test_run_job_dispatches_via_registry`;
    - `test_run_job_injects_job_id`: the runner sees `_job_id`, and the stored `spec_json` is unchanged;
    - `test_waiting_gpu_progress_with_null_holder_progress`;
    - `test_classify_error_never_imports_torch` (subprocess);
    - `test_classify_error_legacy_codes_unchanged`: imports every legacy module and compares against a frozen copy of the old table;
    - `test_error_code_attribute_uses_fixed_public_message`;
    - `test_torch_free_kind_skips_cuda_release`: the log shows `torch_loaded=False`;
    - `test_report_pdf_without_renderer_fails_honestly`: `report_renderer_unavailable`;
    - `test_unknown_job_kind_fails`;
    - `test_assistant_failure_log_has_no_exception_text`.
  - `test_gpu_arbitration.py`:
    - `test_lease_race_single_winner`: 4 `lease_scripts hold` processes with `timeout_s=0` → exactly 1 winner;
    - `test_stale_holder_takeover_after_sigkill`: the next acquire succeeds within 1 s and `read_holder` ignores the dead pid;
    - `test_worker_waits_for_lease_with_waiting_gpu_stage`: in-process `main()` with a monkeypatched runner while a holder script runs; the runner starts only after the holder releases;
    - `test_lease_wait_timeout_fails_gpu_busy`;
    - `test_worker_jobs_dir_guard_kept_after_lease_consolidation` (05 D-49, R-42): with `WSI_JOBS_DIR` unset and a DB outside `jobs_dir()` → the job fails `path_config` and the lease is never acquired; a relative `WSI_JOBS_DIR` → `path_config`; an absolute one → the job runs; the stored `error_message` is the fixed text and contains no path;
    - `test_yielder_and_job_service_use_phase5_pid_alive` (no local `pid_alive` remains in `job_service.py` or `lease_yield.py`);
    - `test_cuda_kind_order_lease_unload_headroom_then_runner` (R-26): the fake server saw `keep_alive:0`, `/api/ps` was empty, and the patched `check_cuda_headroom` ran, all before the patched runner (and so before `resolve_device`) started. A headroom failure gives `gpu_busy` with `torch.cuda.is_initialized()` still False;
    - `test_sidecar_cleared_before_flock_release_race`: A releases while B is blocked on acquire, and `read_holder` never reports `free` while B holds the flock;
    - `test_torch_free_kind_does_not_unload`;
    - `test_unload_skipped_when_ollama_unreachable`;
    - `test_priority_yielder_releases_and_reacquires`;
    - `test_priority_yielder_ignores_low_priority_and_cpu_lane`;
    - `test_priority_yielder_max_yield_timeout`;
    - `test_priority_yielder_never_creates_jobs_db`;
    - `test_priority_yielder_ignores_stale_jobs_without_dispatcher`: a queued follow-up with no `dispatcher.json`, a stale one, or one with a dead pid → no yield, and one `skipped/no_live_dispatcher` event over N boundaries;
    - `test_priority_yielder_ignores_dead_running_job`: a `running` row whose `worker_pid` is dead → no yield;
    - `test_priority_yielder_yields_at_most_once_per_job`;
    - `test_low_priority_waiter_requeues_for_higher_priority_job`: in-process `main()` for an `inference` job waiting behind a `lease_scripts hold --kind cli` holder, with a queued `insight_followup` → the job is `queued` again, the runner never ran, and the process exited 0.
  - `test_gpu_arbitration_live.py` (`ollama`, `requires_cuda`): `test_live_feature_job_unloads_loaded_qwen` (D-42).
  - `src/backend/tests/test_job_service.py` additions:
    - `test_gpu_and_cpu_lanes_run_concurrently` (fake_worker `sleep` behaviour, `fake_worker.py:28-37`);
    - `test_gpu_lane_bounded_with_mixed_kinds`;
    - `test_priority_job_claimed_before_older_batch_job`;
    - `test_orphan_lane_accounting_after_restart`;
    - `test_unknown_job_kind_rejected_and_recovered`;
    - `test_dispatcher_holds_low_priority_gpu_jobs_while_cli_holds_lease`;
    - `test_yield_goes_to_high_priority_job_not_low_priority_waiter`: `lease_scripts batch` holds the lease; a feature job (priority 0) and then a follow-up (priority 20) are submitted with the real worker command stubbed to `fake_worker`. The follow-up runs at the next boundary, and the feature job runs only after it;
    - `test_dispatcher_heartbeat_written_and_removed_on_stop`.
  - `test_analysis_api.py` addition: `test_job_info_exposes_priority_and_lane`.
  - `test_paths_agreement.py`: `test_backend_settings_and_paths_helper_agree_on_gpu_lock` (R-25, D-13) and `test_settings_builders_isolate_all_data_dirs` (R-40).
  - `experiments/tests/test_prepare_features_yield.py` (in-process; monkeypatched `load_encoder`, `prepare_manifest` and `extract_features`; a real lease and jobs DB in tmp through `WSI_JOBS_DIR`):
    - `test_cli_yields_at_slide_boundary`;
    - `test_cli_no_yield_flag`;
    - `test_cli_missing_jobs_db_notes_and_continues`;
    - `test_cli_drops_encoder_on_yield_and_reloads`: `on_release` drops the slot, and `on_reacquire` runs unload → headroom → reload in that order (R-26);
    - `test_cli_default_lock_path_independent_of_cwd`: the CLI's path-resolution step alone, which opens nothing, with `WSI_JOBS_DIR` unset, run from `experiments/`, the repo root and a tmp CWD → the same absolute `<repo>/data/jobs/gpu.lock` and `jobs.sqlite3`, equal to `gpu_lock_path()`. A tmp run then checks that the summary JSON records absolute `gpu_lock_path` and `jobs_db_path`.
- **Verification:**
  ```bash
  cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_job_kinds_and_lanes.py tests/test_gpu_arbitration.py tests/test_worker.py -q
  cd src/backend && .venv/bin/python -m pytest tests/test_job_service.py tests/test_analysis_api.py tests/test_paths_agreement.py -q
  cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q
  cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_gpu_arbitration_live.py -q   # live, machine idle (R-33)
  ```
- **Done when:** the lane, priority, lease, stale-yield, inversion and path tests are green; the legacy codes and FIFO behaviour are unchanged; the R-40 guard is active in both conftests; the live unload test passes or is recorded BLOCKED with the missing prerequisite.
- **Wave:** 1 (the whole plan; R-37). **depends_on:** Phase 5 `05-04` (GpuLease, unload, headroom; also `runtime/paths.py` if 05-04 ships it, otherwise the Phase 5 plan that does, as recorded by Task 0) and Phase 13 `13-01` (`errors.error_code_for`, `LLM_SPECS`). 14-02 and 14-03 wait for the whole plan, because they share `config.py`, `main.py`, `analysis_worker.py` and the test factory.

### 14-02 — Assistant store (migrations) + insight/follow-up/conversation/evidence/suggested/safety-text endpoints + error codes + settings
- **Objective:** persist and serve assistant results through validated, deduplicated opaque IDs. Router answers are immediate, and raw output is never served.
- **Requirements:** SVC-04, SVC-05, SVC-01 (HTTP error codes).
- **Files to create:**
  - `src/ai/wsi_ai/workers/{assistant_store,assistant_jobs,answer_cache,pipeline_gate}.py`;
  - `src/ai/wsi_ai/generation/texts/assistant_ui.v1.{en,vi}.yaml`, and `suggested_questions.v1.yaml` if absent;
  - `src/ai/tests/{test_assistant_store,test_assistant_jobs,test_answer_cache,test_pipeline_gate}.py`;
  - `src/backend/app/services/assistant_service.py`; `src/backend/app/schemas/assistant.py` and `src/backend/app/api/routes/assistant.py` (create or extend, see below);
  - `src/backend/tests/{assistant_fixtures,test_assistant_api,test_assistant_schemas,test_assistant_settings}.py`.
  - `assistant_fixtures.py` is a torch-free seeder. It writes `checkpoint.json` through `CheckpointContract` (`read_contract` is torch-free, `checkpoint.py:220-232`) using Phase 13's fixture task, and a `result.json` whose ID comes from `compute_inference_id` (`results.py:28-31`), under the synthetic TIFF slide.
- **Files to modify:**
  - `src/backend/app/{errors,main,core/config,api/deps}.py` (`main.py` builds `JobService(worker_env=…)` for the synthetic-corpus switch, D-18);
  - `src/backend/app/services/job_service.py` (`worker_env` constructor argument applied to the child environment in `_launch`);
  - `src/backend/app/api/routes/assistant.py` and `src/backend/app/schemas/assistant.py` are **created or extended** (Phase 10 may have created them for the safety-texts route);
  - `src/backend/app/services/analysis_service.py` (`resolve_inference`, only if Phase 10's `require_fresh_inference` is absent);
  - `src/backend/tests/settings_factory.py` (adds `assistant_dir`, `audit_db`, `indexes_dir` and the fixture `knowledge_dir` copy in the same change that declares the fields; R-40) and `src/backend/tests/test_paths_agreement.py` (R-42 parity addition);
  - the Phase 10 safety-texts handler (source switch);
  - `src/backend/pyproject.toml`: `:22` becomes `wsi-ai[ml,rag]`, and `[tool.pytest.ini_options]` gains the `ollama` marker and `-m 'not ollama'` (R-33, D-41);
  - Phase 13, Phase 12 and Phase 11 owner modules, only for D-02 gaps;
  - `docs/DEV_GUIDE.md` (§Configuration and §Troubleshooting).
- **Tasks** (sequential; R-37):
  1. Settings, validators, `generation_env()`/`spec["llm"]`, the R-32 test switches (the synthetic-corpus switch through `JobService(worker_env=…)` only), the R-42 path defaults and relative-value refusal, and the factory extension. *Verify:* settings and path tests, and the R-40 guard stays green with the new directories.
  2. `AssistantStore` and its migrations (with `answer_sha256`), and `FileAnswerCache` writing `evidence.json` only through `wsi_ai.evidence_io` with checksum parity (R-50). *Verify:* store and cache tests, including the evidence round trip.
  3. `pipeline_gate.py` (R-47, including `MIN_PERSISTABLE_PIPELINE_VERSION`) and the `assistant_jobs.py` runners: FakeProvider + FixtureRetriever, and FakeProvider + the production `RetrievalSettings` + `open_rag_index(settings, index_id, embedder=…)` `RetrieverAdapter` on a Phase 11/12 synthetic index (R-46), run in-process and as a worker subprocess. *Verify:* job tests, the call-shape, index-error-matrix and evidence round-trip tests (the gate's fixture tests run in task 7).
  4. Schemas, errors (including the `…HttpError` wrappers and `inference_pipeline_stale`), service (the gate before any cache lookup), routes and texts. *Verify:* API and schema tests.
  5. The prune hook (`index_refs.external_reference_ids`). *Verify:* `test_prune_keeps_referenced_index`.
  6. DEV_GUIDE. *Verify:* doc review; every D-18 key is listed, plus a troubleshooting row for `inference_pipeline_stale` (re-run the analysis).
  7. **After 09-02 has merged (R-47 partial gate):** run the R-47 tests over Phase 9's `inference_pipeline_versions.json` with `INFERENCE_PIPELINE_VERSION == "1.1.0"`: `test_pipeline_gate_shared_fixture_cases`, `test_stale_pipeline_version_refused_409`, `test_worker_refuses_stale_pipeline_version`, `test_synthetic_result_exempt_and_watermarked` and the real-persistence acceptance `test_real_provenance_1_0_0_refused_fresh_1_1_0_persists`. Tasks 1–6 may be built and merged on synthetic fixtures before then; `MIN_PERSISTABLE_PIPELINE_VERSION` keeps every trained-provenance output unpersistable until the bump, real persistence is reported BLOCKED on 09-02, and the plan is not complete. *Verify:* all five pass (not skip).
- **Tests to add:**
  - `test_assistant_store.py`:
    - `test_fresh_db_migrates_to_v1`;
    - `test_reopen_idempotent_and_newer_version_refused`;
    - `test_migration_list_extensible_v2_appended` (simulates the Phase 15 append);
    - `test_insight_state_transitions`;
    - `test_conversation_unique_per_inference_language`;
    - `test_turn_index_monotonic_and_limit`;
    - `test_delete_conversation_cascades_and_returns_orphans`;
    - `test_referenced_index_ids`;
    - `test_id_patterns`;
    - `test_no_raw_column_in_schema`;
    - `test_sanitized_question_round_trip_from_qa_turns` (R-35).
  - `test_answer_cache.py`: `test_file_cache_satisfies_answer_cache_protocol`, `test_identity_mismatch_is_miss`, `test_atomic_put_and_delete`, `test_read_answer_expected_sha256` (the expected value is the row's `answer_sha256`), plus (R-50, XR-16):
    - `test_evidence_json_round_trip_via_evidence_io`: a synthetic insight job's `evidence.json`, written by `put`, reads back through Phase 12's `read_evidence_json(path, expected_sha256=identity["evidence_sha256"])` into packs equal to `outcome.evidence_packs` in canonical intent order (`summary`, `next_steps`; packs handed over as `[next_steps, summary]` are still written canonically); every pack's `content_sha256` is unchanged; checksum parity holds: `write_evidence_json`'s return value = `identity.json` `evidence_sha256` = `outcome.evidence_sha256` = the audit row's `evidence_packs_sha256` = `sha256(evidence_json_bytes(packs))`;
    - `test_evidence_checksum_mismatch_aborts_publish` (a wrong `evidence_sha256` passed to `put`, or an edited file on `get` → no published directory or a miss, `artifact_missing`);
    - `test_no_second_evidence_serialiser` (AST scan of `src/ai/wsi_ai/workers/` and `src/backend/app/`: `evidence.json` is written only by `write_evidence_json` and read only by `read_evidence_json`).
  - `test_pipeline_gate.py` (R-47; the fixture-case test reads Phase 9's `src/ai/tests/fixtures/inference_pipeline_versions.json` and runs in task 7; the helper, minimum-version and torch-free tests need no fixture and run in task 3):
    - `test_pipeline_gate_shared_fixture_cases`: the 1.0.0 real-provenance case raises `InferencePipelineStaleError` (`inference_pipeline_stale`); the current 1.1.0 case passes; the synthetic case passes (exempt);
    - `test_pipeline_gate_test_mode_exempt_and_min_version`: in test mode the stale real case passes; with a monkeypatched running version below `MIN_PERSISTABLE_PIPELINE_VERSION`, even a matching trained result is refused;
    - `test_pipeline_test_mode_helper`: the truth table of `pipeline_test_mode(llm_provider, retriever, allow_fake_llm)` (false whenever `allow_fake_llm` is false), `Settings.pipeline_test_mode` equals it, and every assistant job spec carries its value as `pipeline_test_mode`;
    - `test_pipeline_gate_module_is_torch_free` (subprocess).
  - `test_assistant_jobs.py`:
    - `test_insight_report_job_completes_fake_provider`: `answer.json` and `evidence.json` written, row completed, job result holds pointers only;
    - `test_followup_job_completes_all_turns_sharing_answer_id`;
    - `test_followup_job_audit_keeps_api_sanitizer_fields` (R-35): a question containing `<|im_start|>` and an e-mail address. The terminal path and the job path record the same `injection_flags` (including `special_tokens` and `delimiter_forgery`), the same redaction count and truncation flag, and `question_sha256` equal to the raw sha256;
    - `test_insight_job_with_retriever_adapter_on_synthetic_index` (R-32, R-46; SVC-04 S; the XR-04 "normal operation" case). It uses `build_synthetic_index` (Phase 12 wrapper over Phase 11, `FakeHashEmbedder`), `query_embedder=fake`, `WSI_ALLOW_SYNTHETIC_CORPUS=1` in the worker environment (via `worker_env` for the subprocess run, monkeypatch in-process) and FakeProvider. The production `RetrieverAdapter` opens the pinned `index_id` through `open_rag_index(settings, index_id, embedder=…)`; the answer is EvidencePack-grounded (every cite in `evidence[]`, every `chunk_id` in the index); the result is labelled SYNTHETIC-TESTED;
    - `test_retriever_adapter_open_call_shape` (XR-04): spies see `RetrievalSettings.from_env(environ, indexes_dir=…, knowledge_dir=…, ollama_host=…)` called with the spec's absolute directories, then `wsi_ai.retrieval.open_rag_index` called with exactly one positional `RetrievalSettings`, the `index_id`, and `embedder=` set to a `FakeHashEmbedder` (query embedder `fake`) or `None` (`ollama`); an AST scan of `assistant_jobs.py` finds no `indexes_dir=`, `knowledge_dir=`, `ollama_host=` or `allow_synthetic=` keyword in any `open_rag_index(` call, and no import of Phase 11's `index_store.open_verified_index`;
    - `test_retrieval_settings_from_spec_absolute_and_env_switch_only`: `allow_synthetic_corpus` is true only when the worker environment has `WSI_ALLOW_SYNTHETIC_CORPUS="1"` (`"true"` → false); a relative spec directory → `config_invalid` (`PathConfigError`);
    - `test_query_embedder_must_match_manifest`: `ollama` on a fake-embedder index → `index_incompatible`;
    - `test_synthetic_index_refused_without_flag` (the XR-04 refusal case): the same synthetic index with the switch absent from the worker environment → `index_incompatible` (`synthetic_refused`), also when the spec carries a stray `allow_synthetic_corpus: true` key or the backend `Settings` object was built with it but `worker_env` was bypassed;
    - `test_index_error_matrix_single_identity` (XR-10, on real on-disk directories): parametrised over **every row of Phase 11's exported `wsi_ai.knowledge.testing.INDEX_CORRUPTION_CASES`**, each prepared with `apply_index_corruption(built, case_id)` (its `indexes_dir`, `knowledge_dir`, `index_id`, `environ` and `embedder` feed the worker's `RetrievalSettings.from_env` and `open_rag_index` call), plus one Phase 12 query-template case for the reason `templates_incompatible`. For each case the worker's adapter error mapping yields the case's `expected_error` class **object** (`wsi_ai.retrieval.X is wsi_ai.knowledge.errors.X`), its `expected_reason` and its `error_code`, which the job row stores (`index_unavailable`, `index_incompatible` or `llm_unavailable`). `wsi_ai.workers.errors` defines no index exception class, and a plain API import still loads no Qdrant (D-40);
    - `test_production_never_sets_allow_fixture_evidence` (R-45): an AST scan of `src/ai/wsi_ai/workers/` and `src/backend/app/` finds no `allow_fixture_evidence`, no spec or settings field carries it, and the `GenerationRequest` each runner builds has it `False`;
    - `test_synthetic_model_refused_outside_test_mode`;
    - `test_failure_codes_from_fake_scenarios`: timeout → `llm_timeout`, offline → `llm_unavailable`, model_missing → `llm_model_missing`, digest_mismatch → `llm_digest_mismatch`;
    - `test_index_open_failures_map_to_codes`, on **real on-disk directories, no mocks**: a byte-flipped `vectors.npy` → `index_unavailable` (`index_corrupt`), a missing manifest → `index_unavailable`, an embedder-digest mismatch (a real `ollama`-provider manifest checked against `wsi_ai.testing.fake_ollama` tags) and an unsupported schema → `index_incompatible`;
    - `test_worker_refuses_stale_pipeline_version` (R-47, task 7; Phase 9 fixture's 1.0.0 real case, production-mode spec): the job fails `inference_pipeline_stale` before `run_generation`; its row is marked failed with that code, and no artifact or audit request is written;
    - `test_stage_sequence`;
    - `test_identity_mismatch_guard`;
    - `test_sanitize_idempotent_for_answer_identity`;
    - `test_assistant_worker_subprocess_torch_free_and_no_question_in_log`;
    - `test_prune_keeps_referenced_index`.
  - `test_assistant_api.py` (fake provider, fixture retriever, seeded synthetic inference, real worker subprocess):
    - `test_insight_202_poll_completed_then_200_cached`;
    - `test_insight_concurrent_posts_single_job`;
    - `test_get_insight_by_inference_never_generates`;
    - `test_followup_router_terminal_immediate_no_job`: parametrised over EN, VI and diacritic-less VI dosage, plus self_harm, prompt_attack and out_of_scope; the audit row exists and has zero attempts;
    - `test_router_answers_served_when_llm_unreachable`;
    - `test_cached_insight_served_when_llm_unreachable`: also for a cached follow-up, and with the index reported corrupt → 200 with no preflight;
    - `test_followup_urgent_notice_in_202`;
    - `test_followup_cached_answer_reuse_200`;
    - `test_evidence_route_resolves_synthetic_index_cites_in_test_mode`: the cites from the synthetic-index job resolve through `GET /evidence/...` with `fixture:true`, and give 404 without `allow_synthetic_corpus`;
    - `test_reconcile_young_row_without_job_id_is_pending` and `test_reconcile_finds_job_by_dedup_key`;
    - `test_duplicate_text_key_across_sets_fails_startup` and `test_identity_hashes_only_safety_texts`;
    - `test_public_payloads_pass_privacy_scan` (R-28);
    - `test_question_too_long_and_empty_422`;
    - `test_turn_in_progress_and_limit_409`;
    - `test_stale_inference_409`;
    - `test_synthetic_inference_refused_without_test_mode_409`;
    - `test_model_unavailable_404`;
    - `test_conversation_get_delete_cascade_204` (plus a CORS DELETE preflight);
    - `test_evidence_chunk_licence_aware`: `display_allowed=false` → null snippet; a non-https URL → null;
    - `test_suggested_questions_paper_examples_first_and_non_terminal`;
    - `test_safety_texts_merged_sets_single_route`;
    - `test_invalid_ids_404`: parametrised over `ins_`, `qa_`, `conv_`, `idx_`, `chk_` and traversal strings;
    - `test_no_raw_output_in_any_response` (the sentinel);
    - `test_crashed_worker_reconciles_row_failed`;
    - `test_assistant_disabled_503`;
    - `test_insight_job_is_gpu_lane_priority_10`;
    - `test_stale_pipeline_version_refused_409` (R-47, XR-07, task 7; Phase 9 fixture's 1.0.0 real-provenance case; production-mode settings `llm_provider=ollama`, `retriever=graphrag`, dead-port host): parametrised over a new insight POST, an insight POST with a seeded cached artifact, a job-path follow-up and a cached LLM follow-up → 409 `inference_pipeline_stale` every time (router-terminal follow-ups are covered by `test_router_terminal_safety_answer_served_for_stale_inference`: crisis, urgent-only, dosage and prognosis templates → 200 and a persisted turn recording `inference_pipeline_version`; an `urgent_first` LLM question → the urgent-only template), raised before preflight, with no job, row, turn, artifact or audit row created;
    - `test_synthetic_result_exempt_and_watermarked` (task 7; the fixture's synthetic case with `allow_synthetic_models`): 202/200, and the answer's first block is the synthetic watermark;
    - `test_real_provenance_1_0_0_refused_fresh_1_1_0_persists` (the XR-07 acceptance, task 7; asserts `INFERENCE_PIPELINE_VERSION == "1.1.0"`): with the fixture's two real-provenance cases, 1.0.0 → 409; 1.1.0 passes the gate: a router-terminal follow-up persists its turn and artifact (200), a seeded cached insight is served (200), and a new insight POST reaches preflight (503 `llm_unavailable` from the dead port, never 409).
  - `test_assistant_schemas.py`:
    - `test_response_models_have_no_raw_fields`: the anchored pattern plus the reviewed allowlist (D-33);
    - `test_answer_contract_round_trips_all_fake_scenarios` (EN and VI).
  - `test_assistant_settings.py`:
    - `test_settings_refuse_fake_provider_without_allow_fake_llm`;
    - `test_settings_refuse_fixture_retriever_without_allow_fake_llm`;
    - `test_settings_refuse_synthetic_corpus_without_allow_fake_llm` (R-32);
    - `test_settings_refuse_fake_query_embedder_without_test_flags`;
    - `test_settings_refuse_multi_gpu_concurrency_with_assistant`;
    - `test_settings_llm_model_must_be_pinned_spec`;
    - `test_generation_env_round_trip_identity_parity`;
    - `test_new_path_settings_default_from_paths_helpers_and_reject_relative` (R-42): with `WSI_ASSISTANT_DIR`, `WSI_AUDIT_DB`, `WSI_KNOWLEDGE_DIR` and `WSI_INDEXES_DIR` unset, the resolved paths equal `data_root()/"assistant"`, `…/audit.sqlite3`, `knowledge_dir()` and `rag_indexes_dir()` from two CWDs; an absolute value is used as given; a relative value refuses startup with `PathConfigError`;
    - `test_worker_env_carries_synthetic_switch_only_when_enabled` (R-46): `JobService` children get `WSI_ALLOW_SYNTHETIC_CORPUS=1` exactly when `settings.allow_synthetic_corpus`, and an inherited value is removed otherwise.
  - `test_paths_agreement.py` addition: `test_assistant_path_settings_parity` (Phase 14's share of the R-42 parity test: unset, absolute and relative values from two CWDs, with the backend and `RetrievalSettings.from_env` agreeing on the knowledge and index dirs).
- **Verification:**
  ```bash
  cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_assistant_store.py tests/test_answer_cache.py tests/test_assistant_jobs.py tests/test_pipeline_gate.py -q
  cd src/backend && .venv/bin/python -m pytest tests/test_assistant_api.py tests/test_assistant_schemas.py tests/test_assistant_settings.py tests/test_paths_agreement.py -q
  cd src/backend && .venv/bin/python -m pytest && cd ../ai && ../backend/.venv/bin/python -m pytest
  ```
- **Done when:** every route returns its documented codes with the fake components; the production `RetrieverAdapter` grounds an answer on a synthetic index through `open_rag_index(settings, index_id, embedder=…)` and is refused without the env switch; one index-error matrix holds; `evidence.json` round-trips through `wsi_ai.evidence_io` with checksum parity; the job-path audit keeps the API sanitiser fields; the sentinel never reaches a response, a job row or a log; router-terminal and cached answers create no job and skip preflight; the R-40 guard stays green; DEV_GUIDE lists every key; and, after 09-02, the R-47 tests pass over Phase 9's `inference_pipeline_versions.json`.
- **Wave:** 2 (the whole plan; R-37). **depends_on:** `14-01`; Phase 13 `13-04` (pipeline, texts, identity, audit, contract, `GenerationRequest.sanitized` / `allow_fixture_evidence`, `GenerationOutcome.evidence_sha256`, `AnswerCache.put(…, evidence_sha256=)`); Phase 12 `12-02` (`RetrievalSettings.from_env(environ, *, indexes_dir, knowledge_dir, ollama_host, embed_timeout_s)`, `open_rag_index(settings, …)`, `GraphRAGRetriever`, the re-exported Phase 11 errors, `wsi_ai.evidence_io` reader/writer, synthetic builders); Phase 11 `11-04` (the verified opener and its exception classes, `INDEX_CORRUPTION_CASES` / `apply_index_corruption`, `FakeHashEmbedder`, `synthetic_corpus_allowed`, `index_refs`, `read_chunk`, prune; `paths.knowledge_dir()` / `rag_indexes_dir()` from 11-01 are reachable through it); Phase 10 `10-01` (`require_fresh_inference`, `StaleInferenceError`, and the safety-texts v0 route and loader, which the Phase 10 revision moved from 10-03 to 10-01, 10 D-45); Phase 6 `06-01` (`wsi_ai/privacy.py`, R-28). Phase 5 `05-04` is reachable through 14-01. **Partial-phase gate (R-47, recorded in ROADMAP):** Phase 9 `09-02` (`INFERENCE_PIPELINE_VERSION = "1.1.0"` and the shared fixture `inference_pipeline_versions.json`) gates task 7 and plan completion; tasks 1–6 may be built and merged on synthetic fixtures before it, while `MIN_PERSISTABLE_PIPELINE_VERSION` keeps real persistence closed.

### 14-03 — `LLMStatusService` + `/api/assistant/status` + extended import guard + live E2E + ADR-25
- **Objective:** honest, cheap and cached runtime status with preflight gating; proof that the API stays light; a real end-to-end run on this machine.
- **Requirements:** SVC-03, SVC-06, and the R evidence of SVC-02.
- **Files to create:**
  - `src/backend/app/services/assistant_status.py`;
  - `src/backend/tests/{test_assistant_status,test_import_guard,test_assistant_live_ollama}.py`;
  - `src/frontend/src/features/assistant/{types.ts,statusModel.ts,statusModel.test.ts,AssistantStatusPanel.tsx,AssistantStatusPanel.test.tsx}`;
  - `src/frontend/src/services/{assistantApi.ts,assistantApi.test.ts}`.
- **Files to modify:**
  - `routes/assistant.py` (status route), `services/assistant_service.py` (inject the status service; D-38), `main.py`, `api/deps.py`;
  - `src/backend/tests/test_analysis_api.py` (FORBIDDEN_MODULES; the D-17 factory kwargs in the subprocess; the absent-module assertions);
  - `src/frontend/src/services/api.ts` (exports);
  - the Phase 10 Screening tab host (mount through `assistantSlot`);
  - `docs/{DECISIONS,ARCHITECTURE,DEV_GUIDE,TODO}.md`, `AGENTS.md`.
- **Tasks** (sequential; R-37):
  1. The status service against `wsi_ai.testing.fake_ollama`. *Verify:* state tests.
  2. Preflight wiring. *Verify:* mapping tests.
  3. The import guard. *Verify:* subprocess tests.
  4. The UI panel. *Verify:* vitest, `tsc`, build.
  5. The live E2E and arbitration runs. *Verify:* the per-test JSON files are written with `honesty_level`, and the swap and VRAM bounds hold or the run is recorded FAIL.
  6. The ADR and doc updates, and `14-03-SUMMARY` with the Phase 15 deltas (D-37). *Verify:* review and the suite counts.
- **Tests to add:**
  - `test_assistant_status.py`:
    - `test_status_states`: parametrised over server_unreachable, unsupported_version (`0.4.9`), model_missing, digest_mismatch, busy_gpu (CLI sidecar and running feature job), ready_cold, ready_warm, index missing, index incompatible (embedder digest), assistant_disabled;
    - `test_status_cached_single_flight`: 20 concurrent requests → ≤ 1 probe set per TTL;
    - `test_status_only_calls_get_version_tags_ps`;
    - `test_status_exposes_no_host_path_or_pid`: the D-33 field ban plus `scan_public_payload` (R-28);
    - `test_status_message_localised_and_unverified_flag`: `message.key` is in `assistant.status.*`;
    - `test_status_reasons_use_preflight_codes`: `reasons[]` ⊆ the D-38 503 codes;
    - `test_preflight_maps_states_to_http_errors`;
    - `test_busy_gpu_still_queues_202`;
    - `test_status_versions_include_inference_pipeline` (R-47: `versions.inference_pipeline == INFERENCE_PIPELINE_VERSION`; it never adds a reason).
  - `test_import_guard.py`:
    - `test_api_import_guard_assistant_fake_components`;
    - `test_api_import_guard_assistant_unreachable_ollama`.
  - `test_assistant_live_ollama.py` (`ollama`; every directory in tmp except the read-only real index, knowledge and weights):
    - `test_live_status_cold_then_warm`;
    - `test_live_e2e_cmu1_report_and_followup`;
    - `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary`: a real `prepare_features.py` over ≥ 2 slides, with the CLI and the backend sharing `WSI_JOBS_DIR=<tmp>`. The job acquires the lease after `yields[0]` and within one slide's time + 30 s, and the D-42 VRAM and swap bounds are asserted.
  - vitest:
    - `AssistantStatusPanel.test.tsx`: one `it` per state (10), a VI `lang` attribute, the admin hint only for model_missing, no host rendered, polling with fake timers that stops when hidden;
    - `statusModel.test.ts`;
    - `assistantApi.test.ts`: parses `assistant-status/1`; a 503 raises `ApiError`.
- **Verification:**
  ```bash
  cd src/backend && .venv/bin/python -m pytest tests/test_assistant_status.py tests/test_import_guard.py tests/test_analysis_api.py -q
  cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test
  cd src/backend && WSI_E2E_REPORT=../../experiments/benchmarks/assistant_e2e_cmu1.json .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py -q   # R-33
  ```
  Then run all five suites from AGENTS.md. A plain `pytest` deselects the `ollama` tests.
- **Done when:** all 10 states render their message; the guard passes with FORBIDDEN_MODULES and the absent-module list; the live E2E completes an insight and a follow-up (or is recorded BLOCKED with its prerequisite); the live yield run passes its bounds or is recorded FAIL or BLOCKED, never silently passed; the ADR is merged and the docs and counts are updated.
- **Wave:** 3 (the whole plan, including the frontend task; R-37). **depends_on:** `14-02`; Phase 10 `10-02` (Screening tab host, `assistantSlot`, and the i18n core with `useLang` / `useSafetyTexts`, which the Phase 10 revision moved into 10-02; 10-03's string migration is not needed); Phase 4 `04-03` (pinned model pulls and SPK-02 measurements, needed for R only; without them the R parts are BLOCKED). The live E2E uses a synthetic model (exempt from R-47), so 14-03 has no 09-02 edge.
</plan_breakdown>

<specifics>
## Specific Ideas
- **Paper elements reproduced here (service layer):**
  - Fig. 2 steps 6–8: the domain-constrained LLM is reached only through grounded worker jobs, and the result goes to "Display via Web Interface + PDF".
  - The Fig. 8 "Ask a Follow-up Question" backend.
  - The Fig. 9 independent User Query / AI Reply pairs: follow-ups are stateless (PAPER.md §5–6).
  - The post-generation governance holds because **no unfiltered text path reaches the API** (R-01).
- **Deviations (PAPER.md §8):**
  - **P10:** Qwen2.5-7B Q4 runs on an RTX 3050 4 GB, not a 3080. That makes GPU arbitration mandatory (lease, unload, lanes, yield), puts generation in background jobs, and requires an honest `waiting_gpu` stage.
  - **P11:** EN/VI output. Language is part of the `ins_`/`ans_` identity and of the conversation key.
  - **P8:** the store, the audit links and the stage timings exist so Phase 17 can measure what the paper did not.
  - **P9:** status texts, safety texts and outcome badges never use diagnostic wording.
  - **Additions beyond the paper:** job + polling instead of a synchronous LLM call; no token streaming; a deterministic router that answers the riskiest questions with no LLM call.
- **Reference values** (E = UNVERIFIED planning figures, replaced by Phase 4 and 17 measurements):
  - report ≈ 1.5–2 min, follow-up ≈ 1 min, cold load 3–15 s (E, GENERATION §2.3);
  - API router and validation path < 20 ms (GENERATION §4.2);
  - status TTL 5 s; probe timeout 1 s; lease wait 1800 s; unload poll ≤ 10 s; CUDA headroom retry 30 s;
  - KV cache ≈ 448 MiB at `num_ctx` 8192;
  - Phase 3 tile p95 of 11.4 ms idle, the baseline Phase 17 P5 compares against.
</specifics>

<canonical_refs>
## Canonical References

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-01 (worker jobs, polling, no streaming), R-02 (flock lease, unload, lanes, priority, yield), R-03 (layout), R-15, R-16 (answer contract), R-17 (IDs), R-18 (persistence), R-21 (backend texts), R-23 (honesty); Q-E, Q-H. **Cross-phase interface decisions** (they override this file): R-25 (paths helper, never CWD-relative), R-26 (lease → unload → headroom → CUDA init), R-28 (`wsi_ai.privacy`), R-32 (synthetic sources, `WSI_ALLOW_SYNTHETIC_CORPUS`), R-33 (`ollama` marker + `addopts`), R-35 (`GenerationRequest.sanitized`), R-37 (waves per plan), R-40 (test isolation). **Contract reconciliation (2026-09-29)**, which also wins: R-42 (absolute-only paths; new path settings default from the helpers), R-45 (fixture-evidence gate; production never sets it), R-46 (`RetrievalSettings` + `open_rag_index(settings, index_id, embedder=…)`; Phase 11 exception classes), R-47 (pipeline-version persistence gate, 09-02), R-50 (`wsi_ai.evidence_io`).
- `.planning/reviews/2026-09-29-cross-phase/findings.json` and `14-REVIEWS.md` — XR-04, XR-07, XR-10, XR-16, XR-17, reconciled here.
- `.planning/ROADMAP.md` §Phase 14 (goal, success criteria 1–4, plans 14-01..03), §Phase 15 (consumer), §Phase 17 (P6 consumer).
- `.planning/REQUIREMENTS.md` §SVC (SVC-01..06); §GEN, §SAFE (consumed); §UI, §RPT, §EVR-05 (consumers).
- `.planning/PROJECT.md` §Constraints. `.planning/research/PAPER.md` §5, §6, §8 (P8–P11).

### Research sections
- `.planning/research/CODEBASE-INTEGRATION.md`:
  - §1 invariants;
  - §2.6 adding job kinds, error codes, F11 (torch on the exit path);
  - §2.7 backend plug-in points;
  - §4.3 arbitration.
  - Superseded: the §4.2 option-D SSE is replaced by R-01, and `rag.sqlite3` / `kbi_` / `rag_*` names are replaced by R-03/R-17.
- `.planning/research/GENERATION-SAFETY.md`:
  - §2.4–2.7 options, timeouts, health states and messages;
  - §3 arbitration protocol (its SQLite `resource_leases` is **superseded** by the R-02 flock);
  - §4 where generation runs, and identity;
  - §7 router;
  - §11 audit (its path is superseded by R-18);
  - §12 settings;
  - §13 risks and open questions.
- `.planning/research/REPORT-UI.md`: §3.3 status API, §3.4 honest state matrix, §4.1 contract, §5 Q&A transport, conversation model, suggested questions and disabled states, §7 persistence, §9.2 backend test strategy.
- `.planning/research/RETRIEVAL.md`: §2 process model, §9.1 index-open checks, §10.1–10.3 identity, layout, `WSI_RAG_INDEX_ID` and prune.
- `.planning/research/EVALUATION.md` §5 (systems P5 tile latency during LLM, P6 arbitration policies).

### Neighbouring phase contexts (exist)
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`: D-02 import rule, D-05 settings names and `from_mapping`, D-07 error codes, D-13 fake scenarios, D-27 sanitiser, D-28/D-31 router and terminal path, D-42 texts and loader, D-47–D-49 contract and no-raw rule, D-50 identity, D-52 cache seam (Phase 14 implements the persistent cache), D-53–D-55 audit and recovery, D-57 pipeline, D-58 Retriever protocol, D-59 stage contract, D-62 live-test markers (superseded by R-33).
- `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md`: D-06 `RetrievalSettings` (strict `WSI_RAG_*`, `WSI_ALLOW_SYNTHETIC_CORPUS`), D-08 errors (re-exported from Phase 11, R-46), D-20 `open_rag_index(settings, index_id=None, *, embedder=None)`, D-34 `wsi_ai.evidence_io`, the synthetic corpus and builders; its handoff "map `allow_synthetic_models` to `allow_synthetic`" is superseded by R-32/R-46 (D-02).
- `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md`: `wsi_ai.knowledge.errors`, `index_store.open_verified_index` (the verified opener behind Phase 12's wrapper), `registry.synthetic_corpus_allowed`, `index_files`, `index_refs.external_reference_ids`, `embedders.FakeHashEmbedder`.
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md`: 09-02 (`INFERENCE_PIPELINE_VERSION` 1.0.0 → 1.1.0, the ordering constraint on persistence) and the shared fixture `src/ai/tests/fixtures/inference_pipeline_versions.json` (R-47).
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md`: D-08 `require_fresh_inference` / `stale_inference`, the safety-texts v0 route, the Screening tab slot, and the `assistant.status.*` i18n keys assigned to Phase 14.
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md`: D-01/D-02 consumed routes, D-04 record shapes, D-26 question limit, D-31/D-32 reasons, D-35 text sets, D-42 `reports` migration v2, D-52 `report_pdf` runner.
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` (systems benchmarks through the Phase 14 endpoints).

### Produced by earlier phases (read when present)
- Phase 5: `05-CONTEXT.md` / `05-04-SUMMARY.md`, `src/ai/wsi_ai/runtime/gpu_lease.py` and `src/ai/wsi_ai/runtime/paths.py` (R-25).
- Phase 6: `src/ai/wsi_ai/privacy.py` (R-28).
- Phase 10: `10-0x-SUMMARY.md`, the safety-texts v0 route, and `src/frontend/src/i18n/`.
- Phase 11: `11-CONTEXT.md` / `11-04-SUMMARY.md`, `data/indexes/rag/active.json`, `knowledge/sources.yaml`, and the fake embedder.
- Phase 12: `12-02-SUMMARY.md`.
- Phase 13: `13-04-SUMMARY.md`.
- Phase 4: `experiments/benchmarks/llm_runtime.json` and the go/fallback ADR.

### Project docs
- `AGENTS.md` (conventions `:52-70`, commands `:72-85`).
- `docs/DECISIONS.md` (ADR-17, ADR-21, ADR-22, ADR-24; last ADR at `:333`).
- `docs/DEV_GUIDE.md` §Configuration (`:63-81`), §Testing (`:83-99`), §Troubleshooting (`:118-130`).
- `docs/ARCHITECTURE.md` §Components, §Data flows (`:94`), §API contracts (`:122`), §On-disk artifacts (`:142`).
- `.planning/codebase/TESTING.md`, `.planning/codebase/CONVENTIONS.md`.
</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `src/ai/wsi_ai/workers/job_store.py`:
  - short-lived WAL connection `:142-151` and `BEGIN IMMEDIATE` `:153-162`, the pattern AssistantStore copies;
  - active-job dedup `:165-184`; `JOB_ID_PATTERN` `:33`; job id `uuid4().hex[:16]` `:176`;
  - `public_dict()` hides spec and PID `:91-109`;
  - `latest(dedup_key)` `:200`, the reconciliation lookup;
  - `update_progress(stage, done: int | None, total: int | None, message=)` `:249-257` already accepts None; `recover_interrupted` `:277-288`.
- `pid_alive` `src/backend/app/services/job_service.py:35-44` (moves to a stdlib home, D-02). `recover_interrupted` runs only in `start()` (`:70-81`), so stale `queued`/`running` rows persist while the backend is stopped (D-16).
- `ThrottledProgress` `analysis_worker.py:34-49`.
- `_FileLock` (flock, kernel-released) `features/feature_store.py:259-296`, which the Phase 5 lease builds on.
- `atomic_publish_dir` `imaging/patch_manifest.py:149-157`. The module imports numpy at `:33`; the API already imports it (`analysis_service.py:32-38`).
- `compute_inference_id` / `INFERENCE_ID_PATTERN` `inference/results.py:24-31` and `load_inference_result` `:38-48` (completed results only), all torch-free.
- `read_contract` `models/checkpoint.py:220-232`, torch-free; `PROVENANCE_*` `:45-47`.
- `ModelRegistry.load_contract` `model_registry.py:88-94`, which refuses synthetic models unless allowed; `MODEL_UNAVAILABLE_MESSAGE` `:32`.
- Test helpers: `wait_for` `src/backend/tests/test_job_service.py:16-22`; the fake worker behaviours `fake_worker.py:28-37`; `save_extraction`, `wait_job`, `ai_settings` and `write_synthetic_checkpoint` `test_analysis_api.py:33-93` (the last one needs torch).
- `requires_real_encoder` `src/ai/tests/conftest.py:141` and `requires_cuda` `:156`.

### Established Patterns
- POST returns 200 when cached and 202 when queued (`routes/analysis.py:60-70`, `:80-90`). A malformed ID gives 404 (`analysis_service.py:340-344`).
- Deterministic IDs double as dedup keys (`analysis_service.py:237`, `:298`). The job spec may hold paths and is never exposed.
- `WsiError(code, status_code)` `errors.py:23-31`. The handlers `:137-157` return `ErrorResponse` (`schemas/slides.py:61-67`).
- Settings use `WSI_` with `extra="ignore"` (`config.py:22-27`), so typos are ignored silently. Tests therefore build `Settings(...)` explicitly (`src/backend/tests/conftest.py:64-78`).
- Real-resource tests skip with a reason (`test_analysis_api.py:28`). The frontend polls at 1 s (`AnalysisPanel.tsx:21`, `:71-76`), and `ApiError(code, status)` lives at `api.ts:52-61`.

### Integration Points (verified at `8b2dd35`)
- `analysis_worker.py`:
  - `:25` imports only `job_store`;
  - `:29-31` job constants;
  - `:52-57` the `run_job` if-chain;
  - `:136-176` `classify_error`, whose imports at `:138-146` pull in torch-backed modules;
  - `:179-209` `main()`; `:188-191` the claimed check;
  - `:200-206` the unconditional `release_cuda_memory()`.
- `runtime/device.py`: `:54-55` `resolve_device` imports torch; `:121-128` `release_cuda_memory` imports torch.
- `job_store.py`: `:35-59` schema (no `priority`, `slide_id NOT NULL`); `:136-140` init; `:227-241` FIFO `claim_next`; `:238` stage `starting`.
- `job_service.py`:
  - `:32` worker command;
  - `:47-67` constructor (`max_concurrent` `:53`, `:59`);
  - `:70-81` start and orphans;
  - `:151-154` `worker_crashed`;
  - `:156-164` `_dispatch`; `:166-180` `_launch`.
- `analysis_service.py`: `:51` job constants; `:98` ModelRegistry; `:181-183` staleness pattern; `:237-246` and `:298-310` job specs; `:313-332` `get_inference`; `:367-368` `_job_info`; `:386-387` `_result_fields`.
- `main.py`: `:61-72` JobService, AnalysisService and start; `:65` `JobStore(jobs_dir / "jobs.sqlite3")`, which gives the worker an absolute `--db`; `:80-82` shutdown; `:89` CORS methods (no DELETE); `:92-96` routers.
- `config.py`: every data directory default is CWD-relative (`../../data/...`, comment at `:30`), and `jobs_dir` is `:57`. `WSI_JOBS_DIR` maps to `jobs_dir` (`env_prefix`), and `.env` is read (`:22-27`); hence `_env_file=None` in the agreement test.
- Test Settings builders (R-40 gap, verified): `conftest.py:64-78` sets processed, models, encoders and jobs only; `ai_settings` (`test_analysis_api.py:56-64`) uses `encoder_weights_dir=REAL_WEIGHTS` (`:26`); the import-guard subprocess (`:178-196`) also uses REAL_WEIGHTS. None of them sets assistant, audit, indexes or knowledge.
- `src/backend/pyproject.toml:41-44`: `addopts = "-ra -q"`, with no markers (R-33 target).
- `errors.py:99-131` (new classes go after `:131`); `config.py:51-68` (AI block; `allow_synthetic_models` `:68`); `deps.py:40-41`.
- `schemas/analysis.py`: `:75-90` `JobInfo`; `:134-161` `InferenceResult` (`model_provenance` `:145`).
- `test_analysis_api.py:178-196`: the import guard checks only `"torch"` (`:191`).
- `test_job_service.py:51-60`: bounded concurrency, using `inference`, a gpu-lane kind.
- `src/ai/tests/test_worker.py`: `:22-33` `extraction_spec`; `:80` FIFO; `:90-98` ThrottledProgress; `:101-124` in-process `main()` calls, which will now take the lease on a tmp lock; `:127-130` hidden details.
- `src/ai/tests/conftest.py:147-156` imports torch at collection, so import guards must run in subprocesses.
- `src/ai/pyproject.toml`: `:11-19` deps; `:37-39` pytest (no markers). `src/backend/pyproject.toml`: `:22` `wsi-ai[ml]`; `:41-44` pytest.
- `experiments/prepare_features.py`: `:30` imports torch-backed `load_encoder` at top level; `:92` `--encoder-id`; `:127-130` device resolved and encoder loaded **once**, before the loop (hence `EncoderSlot`, D-16); `:134-154` per-slide loop; `:156-173` summary.
- `analysis_service.py:51` imports the job constants from `analysis_worker`, the only API import of that module (D-03 moves it to `job_kinds`).
- Frontend: `src/frontend/src/services/api.ts` `:36` `jsonOrThrow` (private), `:293-309` `JobInfo`, `:392` `postJson` (private); `AnalysisPanel.tsx:95-96` `job_type` filters.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Phase 5/10–13 symbol names differ from D-01 | Plans stall, or logic gets duplicated | Task 0 audit; single adapters; add gaps only in the owner module (D-02) | `14-01-SUMMARY` table; first-run import errors |
| Phase 13 rejects new `WSI_LLM_*` keys (13 D-05) | Startup `config_invalid` | Phase-14 keys never use the `WSI_LLM_`/`WSI_OLLAMA_` prefixes (D-18) | `test_generation_env_round_trip_identity_parity` |
| API/worker identity drift (`active.json` changes, options differ) | Duplicate jobs, or a cache that never hits | Pinned `index_id` in the spec; the same `generation_env`; the shared builder; the `identity_mismatch` guard | parity test; `test_identity_mismatch_guard` |
| The API pulls in torch or qdrant through `__init__` or error classification | Breaks R-01 | FORBIDDEN_MODULES guard; import-free `classify_error` | `test_import_guard.py`, `test_classify_error_never_imports_torch` |
| A yielded CLI keeps its encoder, CUDA context and ≈ 1.6 GB RSS while Qwen loads | Fewer Qwen layers on the GPU; swap; LLM and torch co-residing | `on_release` drops the encoder (`EncoderSlot`), leaving only the context (≈0.3–0.5 GB, E); `on_reacquire` runs unload → headroom → reload (R-26). If swap still exceeds the bound, a later change may make the yield exit the CLI and resume from the feature cache (not in v1) | live yield test: `memory_reserved` ≤ 64 MiB, process VRAM ≤ 600 MiB, `SwapFree` drop ≤ 256 MiB, else **FAIL** (D-42) |
| Stale jobs DB rows (backend stopped) stall a batch CLI | A 150-slide batch waits up to 1 h per slide | `pending()` counts running rows only with a live `worker_pid`, and queued rows only with a fresh dispatcher heartbeat; at most one yield per job | `test_priority_yielder_ignores_stale_jobs_without_dispatcher`, `…_dead_running_job` |
| Priority inversion: a priority-0 waiter takes the GPU that the CLI yielded for a follow-up | The follow-up waits for a whole feature extraction | CLI-aware gpu claim (D-07) plus low-priority deferral (D-13) | `test_yield_goes_to_high_priority_job_not_low_priority_waiter` |
| The CLI and the backend lock different `gpu.lock` files (CWD, custom `WSI_JOBS_DIR`, `.env`) | Mutual exclusion silently lost → OOM | R-25 helper defaults, never CWD-relative; absolute paths printed; the agreement test; the startup `gpu_lock_divergent` warning | `test_backend_settings_and_paths_helper_agree_on_gpu_lock`, `test_cli_default_lock_path_independent_of_cwd` |
| Tests write the developer's real `assistant.sqlite3`, `audit.sqlite3` or jobs DB (the audit is append-only) | Permanent test rows contaminate the Phase 17 evaluation | R-40: one factory, every directory in tmp; the autouse guard; live tests write tmp only | the guard; `test_settings_builders_isolate_all_data_dirs` |
| Double sanitisation on the job path | The audit records the redacted-text sha, 0 redactions and lost injection flags | R-35: persist the API `SanitizedQuestion` and pass `GenerationRequest.sanitized` | `test_followup_job_audit_keeps_api_sanitizer_fields` |
| Ollama reports freed VRAM late after `keep_alive:0` | A false `gpu_busy`, or OOM | Poll `/api/ps` ≤ 10 s, then the headroom retry for 30 s; never a CPU fallback | live unload test; zero `cuda_out_of_memory` |
| Test suites unload the developer's real models | Surprising side effects | Dead-port host plus an autouse env (D-17) | the fake-server recorder |
| The schema ban hits legitimate contract fields (`kg_path`, `prompt_*`) | The test fails, or the Phase 13 contract is changed to pass it | Anchored patterns plus a reviewed allowlist; the runtime sentinel is the substantive check (D-33) | `test_response_models_have_no_raw_fields` |
| Raw LLM text or the question leaks through errors, logs or extra fields | Violates R-16/R-18 and privacy | Fixed `PUBLIC_MESSAGES`; logs keep type and frames only; `extra="forbid"`; the sentinel | `test_no_raw_output_in_any_response`, `test_assistant_failure_log_has_no_exception_text` |
| A concurrent jobs-DB migration | "duplicate column" at startup | The column check runs inside `BEGIN IMMEDIATE` | `test_concurrent_migration_two_processes` |
| Rows stuck in `running` after a crash | The UI spins forever | Reconcile on read and at startup; `finish_orphaned` in the audit | `test_crashed_worker_reconciles_row_failed` |
| A hung Ollama blocks the status probe | API latency | 1 s timeouts, single-flight, 5 s TTL | `test_status_cached_single_flight` |
| Test doubles enabled in normal runs | Fake text shown as real | Validators require `allow_fake_llm`; watermarks; `honesty_level` | `test_settings_refuse_*` |
| A long batch CLI delays priority-0 UI jobs | UI feature or inference jobs stay queued while the CLI runs | By design (D-07): they stay `queued` instead of failing `gpu_busy`; the status shows `busy_cli` with progress; DEV_GUIDE explains it | `test_dispatcher_holds_low_priority_gpu_jobs_while_cli_holds_lease`; DEV_GUIDE row |
| Follow-ups starve batch gpu-lane jobs | Batch work delayed | Single-user app; no pre-emption; documented | queue counts in the status |
| `index prune` deletes an index that stored answers cite | Evidence 404s | `referenced_index_ids()` hook | `test_prune_keeps_referenced_index` |
| Live E2E slow or flaky on 4 GB (≈ 3–6 min, E) | Noise | Opt-in `-m ollama` plus env; 900 s timeouts; skip reasons; a fixture-evidence variant | live JSON files |
| ADR-25 is already taken | Doc inconsistency | Next free number; update the references (D-43) | doc review |
| Insights or answers persisted for a 1.0.0 trained inference before or after the 09-02 bump (XR-07) | Persisted identities cite a stale `inference_id`; reports mix pipeline versions | `pipeline_gate.require_current_pipeline` before any cache lookup, routing or job, and again in the worker; `MIN_PERSISTABLE_PIPELINE_VERSION` keeps trained persistence closed until 09-02; synthetic and test-mode results are exempt and watermarked (R-47) | `test_stale_pipeline_version_refused_409`, `test_real_provenance_1_0_0_refused_fresh_1_1_0_persists` (Phase 9 fixture) |
| The worker calls a retired opener signature, or a spec opens a synthetic index (XR-04) | Real jobs cannot open their index, or a synthetic corpus reaches production | `RetrievalSettings` from the spec's absolute dirs; the switch only from the worker env (R-46) | `test_retriever_adapter_open_call_shape`, `test_synthetic_index_refused_without_flag` |
| Two index-error identities or two `evidence.json` serialisers (XR-10, XR-16) | Uncaught exceptions; checksum drift between audit and artifacts | Phase 11 classes only; `wsi_ai.evidence_io` only, with a checksum-parity check before publish | `test_index_error_matrix_single_identity`, `test_evidence_json_round_trip_via_evidence_io` |
</risks>

<user_actions>
## User Actions & Approvals
- **`.env.example`** (SVC-05; an agent deny rule blocks it): the user adds every D-18 key with its default.
  - Optional: CODEBASE-INTEGRATION §2.7 reports a misspelt `WSI_OPENSILIDE_CACHE_BYTES` at `.env.example:22`. This was not re-verified here, because agents cannot read the file.
  - Nothing is blocked at runtime, since the defaults apply.
- **Decision — unload policy (default applied):** before CUDA jobs and when a CLI re-acquires the lease, the app unloads **every** Ollama model, including models other apps loaded (for example `qwen3:30b`), and logs a warning. The alternative is to fail with `gpu_busy` when a foreign model is loaded.
- **Decision — audit retention on delete (default applied):** deleting a conversation removes its turns and answer artifacts. The PII-redacted question stays in the append-only `audit.sqlite3` (R-18).
- **Q-H (default kept):** an insight is only ever started by the user; nothing is generated automatically after inference.
- **Live runs (the R level)** are done by the user with the machine otherwise idle. Prerequisites:
  - the pinned `qwen2.5:7b-instruct-q4_K_M` and `bge-m3:567m` (Phase 4 pulls);
  - an activated real index (Phase 11);
  - `data/raw/CMU-1.svs` and the resnet weights;
  - for the batch-yield test, at least 2 local slides (CMU-1 plus a Phase 4/6 TCGA slide).
  - Until these exist, the R parts of SVC-02, SVC-03 and SVC-06 are reported BLOCKED, and I+S still closes.
  - A live yield run that breaks the swap or VRAM bound (D-42) is reported **FAIL** with its numbers. The user decides whether to accept the risk or to ask for the exit-and-resume yield mode (see Risks).
- **Paths and test hygiene:** if `WSI_JOBS_DIR` is customised, set it to an absolute path, in the shell and in `src/backend/.env`, so CLIs and the backend lock the same file (R-25). Do not submit jobs in a running dev app while test suites run: the R-40 guard would flag real-DB changes.
- **No new installs.** qdrant-client and httpx come from Phase 4 and Phase 13; this phase only declares dependencies. WeasyPrint is needed only in Phase 15.
- **ADR confirmation:** the ADR records R-01 and R-02, which are already decided. Nothing is blocked while it is pending.
</user_actions>

<exit_checklist>
## Exit Checklist
- **SVC-01 (I,S):** `test_job_kind_registry_complete`, `test_job_kinds_import_is_torch_free`, `test_classify_error_never_imports_torch`, `test_classify_error_legacy_codes_unchanged`, `test_torch_free_kind_skips_cuda_release`, `test_validate_scope_global_sentinel`, `test_report_pdf_without_renderer_fails_honestly`, `test_failure_codes_from_fake_scenarios`, the HTTP codes in `test_assistant_api.py`, and `KNOWN_ERROR_CODES` covering the SVC-01 list.
- **SVC-02 (I,S,R):**
  - S: `test_jobs_db_migration_adds_priority_idempotently`, `test_claim_next_orders_by_priority_then_fifo`, `test_gpu_and_cpu_lanes_run_concurrently`, `test_lease_race_single_winner`, `test_stale_holder_takeover_after_sigkill`, `test_sidecar_cleared_before_flock_release_race`, `test_cuda_kind_order_lease_unload_headroom_then_runner`, `test_priority_yielder_releases_and_reacquires`, `test_priority_yielder_ignores_stale_jobs_without_dispatcher`, `test_priority_yielder_ignores_dead_running_job`, `test_yield_goes_to_high_priority_job_not_low_priority_waiter`, `test_low_priority_waiter_requeues_for_higher_priority_job`, `test_cli_yields_at_slide_boundary`, `test_cli_drops_encoder_on_yield_and_reloads`, `test_cli_default_lock_path_independent_of_cwd`, `test_backend_settings_and_paths_helper_agree_on_gpu_lock`.
  - R: `test_live_feature_job_unloads_loaded_qwen` and `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary` pass with no OOM or hang and within the D-42 VRAM and swap bounds. They are recorded in `experiments/benchmarks/assistant_arbitration_live_{unload,yield}.json`, or recorded FAIL or BLOCKED with the reason.
- **SVC-03 (I,S,R):**
  - S: `test_status_states` (10 states), `test_status_only_calls_get_version_tags_ps`, `test_status_cached_single_flight`, `test_preflight_maps_states_to_http_errors`, `AssistantStatusPanel.test.tsx` (10 states).
  - R: `test_live_status_cold_then_warm`.
- **SVC-04 (I,S):** `test_insight_202_poll_completed_then_200_cached`, `test_insight_concurrent_posts_single_job`, `test_followup_router_terminal_immediate_no_job`, `test_followup_cached_answer_reuse_200`, `test_cached_insight_served_when_llm_unreachable`, `test_insight_job_with_retriever_adapter_on_synthetic_index`, `test_evidence_route_resolves_synthetic_index_cites_in_test_mode`, `test_followup_job_audit_keeps_api_sanitizer_fields`, `test_evidence_chunk_licence_aware`, `test_invalid_ids_404`, `test_no_raw_output_in_any_response`, `test_response_models_have_no_raw_fields`, `test_public_payloads_pass_privacy_scan`.
- **SVC-05 (I,S):** `test_fresh_db_migrates_to_v1`, `test_reopen_idempotent_and_newer_version_refused`, `test_sanitized_question_round_trip_from_qa_turns`, `test_delete_conversation_cascades_and_returns_orphans`, `test_settings_*` (including the R-32 switches), `test_settings_builders_isolate_all_data_dirs`, and the R-40 autouse guard active in both conftests; the DEV_GUIDE §Configuration table lists every D-18 key; the user confirms the `.env.example` edit.
- **SVC-06 (I,S,R):**
  - S: `test_api_import_guard_assistant_fake_components`, `test_api_import_guard_assistant_unreachable_ollama`, the extended `test_api_process_does_not_import_torch` (FORBIDDEN_MODULES plus the absent-module list, including `analysis_worker`).
  - R: `test_live_e2e_cmu1_report_and_followup` writes `experiments/benchmarks/assistant_e2e_cmu1.json`, labelled "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime".
- **Cross-phase reconciliation (2026-09-29; SUMMARY R-41..R-51):**
  - **XR-04 / R-46:** `test_insight_job_with_retriever_adapter_on_synthetic_index` (normal open through `open_rag_index(settings, index_id, embedder=…)`), `test_synthetic_index_refused_without_flag` (refusal without `WSI_ALLOW_SYNTHETIC_CORPUS`), `test_retriever_adapter_open_call_shape`, `test_retrieval_settings_from_spec_absolute_and_env_switch_only` and `test_worker_env_carries_synthetic_switch_only_when_enabled` pass. No `indexes_dir=` / `knowledge_dir=` / `ollama_host=` / `allow_synthetic=` call shape remains.
  - **XR-07 / R-47:** after 09-02, `test_pipeline_gate_shared_fixture_cases`, `test_stale_pipeline_version_refused_409`, `test_worker_refuses_stale_pipeline_version`, `test_synthetic_result_exempt_and_watermarked` and `test_real_provenance_1_0_0_refused_fresh_1_1_0_persists` pass over Phase 9's `src/ai/tests/fixtures/inference_pipeline_versions.json` (1.0.0 real → 409 `inference_pipeline_stale`; 1.1.0 → persisted; synthetic → exempt and watermarked). `test_pipeline_test_mode_helper`, `test_pipeline_gate_test_mode_exempt_and_min_version` and `test_status_versions_include_inference_pipeline` pass. Before 09-02 real persistence is reported BLOCKED, never passed.
  - **XR-10:** `test_index_error_matrix_single_identity` passes; `wsi_ai.workers.errors` defines no index exception class.
  - **XR-16 / R-50:** `test_evidence_json_round_trip_via_evidence_io`, `test_evidence_checksum_mismatch_aborts_publish` and `test_no_second_evidence_serialiser` pass.
  - **XR-17:** 14-02's `depends_on` names 14-01, 13-04, 12-02, 11-04, 10-01 and 06-01, plus 09-02 as a recorded partial gate; 14-03's names 14-02, 10-02 and 04-03.
  - **R-42:** `test_new_path_settings_default_from_paths_helpers_and_reject_relative` and `test_assistant_path_settings_parity` pass.
  - **R-45:** `test_production_never_sets_allow_fixture_evidence` passes.
- **Suites:** wsi_ai, backend, experiments, vitest and Playwright are green. Counts are ≥ the Phase 13 exit counts (v0.3 baseline 207 / 88 / 4 / 16 / 1) plus this phase's new tests. The exact counts are recorded in `AGENTS.md` and `docs/DEV_GUIDE.md`. `ollama` tests are deselected by default through `addopts` (R-33).
- **Handoffs recorded:** `14-02-SUMMARY` covers the route and parameter names, the text-key ownership (`assistant.status.*` for 14, `assistant.reason.*` for 15), `FileAnswerCache.read_answer` with `expected_sha256` = the row's `answer_sha256`, the R-35 fields, and for Phase 15: call `pipeline_gate.require_current_pipeline(result, test_mode=…)` before creating a report (R-47), deriving `test_mode` only with `pipeline_gate.pipeline_test_mode` (carried as `pipeline_test_mode` in the `report_pdf` job spec), read `versions.inference_pipeline` from the status route, and handle 409 `inference_pipeline_stale` with a "re-run the analysis" prompt next to the fixed emergency texts from `GET /assistant/safety-texts`. `14-03-SUMMARY` covers the status deltas for Phase 15 (D-37) and the final VRAM and swap bounds.
- **Docs:** `docs/DEV_GUIDE.md` (settings, troubleshooting for every new code, live-test prerequisites), `docs/ARCHITECTURE.md` (lanes, lease, assistant data flow, stores, API table), `docs/TODO.md`, `AGENTS.md` (commands, counts, the "assistant work only in worker jobs" convention).
- **ADR:** ADR-25 (or the next free number) in `docs/DECISIONS.md`, per D-43.
</exit_checklist>

<deferred>
## Deferred Ideas
- **Phase 15:**
  - the `report_pdf` runner (`wsi_ai.reporting.job:run_report_pdf_job`), assistant-store migration v2 (`reports`), and the report endpoints;
  - AnswerRenderer, EvidenceDrawer, QAChat and the Insight UX, extending `features/assistant/types.ts` and `services/assistantApi.ts`;
  - the `report_ui.v1` text set; the Playwright seeding script; the VI clinical review (UI-05).
- **Phase 17:** benchmarks P1–P9, including P5 tile latency during LLM work and the P6 policy comparison. Their "CPU-only LLM" and "no arbitration" policies are experiment toggles only; there is no production switch.
- **Phase 18 / v2:**
  - a `kb_index_build` job kind;
  - cooperative yield in `run_cv.py`/`run_ablation.py`, unless it proves trivial here;
  - an exit-and-resume yield mode for batch CLIs (the process exits at a boundary and resumes from the feature cache), needed only if the D-42 swap bound fails;
  - an assistant-data prune CLI;
  - SSE per-sentence streaming (V2-04, gated on EVR-03);
  - a job cancel endpoint;
  - a CPU-only LLM mode (with ≥ 32 GB RAM);
  - a Qwen3Guard input screen (V2-06);
  - multi-user authentication.
</deferred>

---

*Phase: 14-assistant-service-integration*
*Context gathered: 2026-09-28 (revised 2026-09-29: adversarial review + SUMMARY R-25..R-40; reconciled 2026-09-29: cross-phase review XR-04, XR-07, XR-10, XR-16, XR-17 and SUMMARY R-42, R-45, R-46, R-47, R-50, plus the `_crossphase_notes.md` items for Phase 14)*
