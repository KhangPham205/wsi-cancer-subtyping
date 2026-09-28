# Phase 14: Assistant service integration - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** SVC-01, SVC-02, SVC-03, SVC-04, SVC-05, SVC-06 · **Honesty target:** SVC-01/04/05 IMPLEMENTED + SYNTHETIC-TESTED; SVC-02/03/06 I + S + REAL-VERIFIED. The R runs happen live on this machine. The E2E uses a watermarked synthetic model, so generated content stays SYNTHETIC-TESTED and only the runtime mechanics are REAL-VERIFIED. · **Depends on:** Phase 13 (generation library, hard) and Phase 10 (safety-texts v0 route, `stale_inference`, i18n, Screening tab, hard). It also consumes Phase 5 (GpuLease and Ollama-unload helper), Phase 11 (index files), Phase 12 (retriever and EvidencePack), and Phase 4 (pinned model pulls; needed only for R).

<domain>
## Phase Boundary

**This phase delivers** retrieval and generation (Phases 12–13) as first-class app workloads. Nothing heavy enters the FastAPI process (R-01).
- **Job kinds** in a torch-free registry: `insight_report` and `insight_followup` (gpu lane), and `report_pdf` (cpu lane). The `report_pdf` kind is registered here; its runner comes in Phase 15. The worker gets registry dispatch, lazy imports, a `sys.modules`-guarded CUDA release, torch-free error classification, the new error codes, and the `global` sentinel slide id.
- **Scheduling.** JobService gets two lanes, `gpu` and `cpu`, each with max 1. A `priority` column is added by an idempotent `jobs.sqlite3` migration (followup 20 > report 10 > batch 0).
- **GPU arbitration (R-02).** Every gpu-lane job holds the GpuLease. CUDA jobs unload Ollama before any CUDA init. `experiments/prepare_features.py` yields cooperatively at slide boundaries to queued jobs with priority ≥ 10.
- **Persistence.** The migrated `data/assistant/assistant.sqlite3` holds `insights`, `conversations` and `qa_turns`. Answer artifacts go into Phase 13's file cache under `data/processed/<slide_id>/insights/`.
- **APIs** for insight (create, get, by-inference), follow-ups, Q&A polling, conversations (get, delete), licence-aware evidence chunks, suggested questions, and merged safety texts. Router-terminal questions are answered in the API with no job and no LLM call.
- **Status.** `LLMStatusService` and `GET /api/assistant/status` (contract `assistant-status/1`), with preflight gating and a minimal status panel in the UI.
- **Configuration and tests.** Settings (`WSI_*`) documented in DEV_GUIDE, the extended import guard, live `-m ollama` runs, and ADR-25.

Q&A = job + 1 s polling. Validated text appears only when the job finishes, and no token is streamed (R-01).

**Not in this phase:**
- Retrieval, KG and EvidencePack algorithms → Phase 12.
- Providers, GroundedInput, prompts, sanitiser, router, rule engine, renderer, answer contract, identity, file cache and audit DB → Phase 13. They are consumed unchanged, except for the small owner-module additions in D-02.
- The GpuLease primitive, the Ollama unload helper and the CUDA headroom check → Phase 5.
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
  - Expected symbols (**UNVERIFIED** until Task 0):

  | Owner | Expected symbol | Used by |
  |---|---|---|
  | P5 `wsi_ai/runtime/gpu_lease.py` | `GpuLease(lock_path, *, holder_kind: "job"\|"cli", holder_id, purpose)` with `.acquire(timeout_s=0.0, on_wait=None)` and `.release()`, usable as a context manager; `GpuBusyError` (`error_code="gpu_busy"`); `unload_ollama_models(host, *, timeout_s=10.0) -> UnloadReport(reachable, unloaded, foreign)`; `check_cuda_headroom(required_bytes, *, retry_s=30.0)`. RUN-01 may already wire these into the torch kinds and `prepare_features.py` | worker `main()`, yielder, status |
  | P10 | `StaleInferenceError` (409 `stale_inference`); the handler for `GET /api/assistant/safety-texts?lang=` (v0); `useLang()`; the Screening tab container | AssistantService, UI |
  | P11 `wsi_ai.knowledge` | `data/indexes/rag/active.json`; `idx_*/{index_manifest.json, chunks.jsonl, vectors.npy, kg.json, sources.json}`; `INDEX_ID_PATTERN`, `CHUNK_ID_PATTERN`; a manifest reader that does not load vectors; the `index prune` CLI | status, evidence route, prune hook |
  | P12 `wsi_ai.retrieval` | a retriever opened on an explicit `index_id` that returns an `EvidencePack 1.0` JSON; open-failure reasons `index_corrupt`, `embedder_mismatch`, `index_incompatible`, `synthetic_refused` (RETRIEVAL §9.1) | `assistant_jobs.py` only |
  | P13 `wsi_ai.generation` | `config.GenerationSettings.from_env(environ)`; `llm_specs.LLM_SPECS`; `provider.make_provider(settings)` with `.status() -> ProviderStatus(state, detail, size_vram)` and `.verify_model()`; `errors.error_code_for(exc)`; `sanitize.sanitize_question(raw) -> SanitizedQuestion(text, id_text, raw_sha256, redactions, truncated, injection_flags, …)`; `router.route(sq) -> RouteDecision(category, secondary, urgent, terminal, template_key, matched)` and `ROUTER_VERSION`; `pipeline.run_generation(req, *, retriever, provider, engine, texts, glossary, attribution, audit, cache, settings, on_stage, cancel) -> GenerationOutcome(answer, answer_id, request_id, cache_hit, …)`; `pipeline.answer_router_terminal(*, question_raw, language, inference_result, texts, audit, allow_synthetic, suggested_key=None) -> TerminalAnswer \| None`; `render_urgent_block(language, texts)`; `identity.{IdentityComponents, compute_insight_id, compute_answer_id}`; `cache.FileAnswerCache(root)`; `audit.AuditStore(path)`; `safety_texts.load_safety_texts("v1")`; `answer_contract.AnswerContract` (`answer/1.0`); `safety.engine.SafetyEngine`; `glossary.load_glossary`; `attribution.{RegistrySnapshotResolver, FixtureResolver}`; `testing.{FixtureRetriever, fake_scenarios}` | API + worker |

- **D-02 Owner-module additions.** These are made only if Task 0 finds them missing. Each goes into the owner file with a test in the owner's test file; logic is never copied into Phase 14 modules.
  - **P13:**
    - `identity.build_identity_components(kind, *, inference_id, index_id, language, settings, synthetic, question_id_text=None) -> IdentityComponents`, used by both the pipeline and the API (`test_api_and_pipeline_identity_parity`);
    - `GenerationRequest.model_weights_sha256: str | None`, which fills the audit column that 13 D-53 leaves to Phase 14;
    - `AuditStore.finish_orphaned(job_id, error_code) -> int`, which closes the `running` requests of a dead job (the triggers allow this while `status='running'`);
    - `OllamaProvider.probe() -> OllamaProbe(version, tags[{name, digest}], ps[{name, size_vram}])`, from which `status()` derives;
    - FakeProvider scenarios `offline`, `model_missing`, `digest_mismatch`, `timeout` and `raw_sentinel`;
    - `FileAnswerCache.delete(answer_id)`.
  - **P5:**
    - `acquire(on_wait=callable(holder))`;
    - `GpuLease.update_holder(progress)`;
    - `GpuLease.read_holder(lock_path) -> LeaseHolder | None`. The holder is recorded in a sidecar `gpu.lock.json` written atomically by the holder, schema `gpu-lease-holder/1` (`holder_kind, holder_id, pid, purpose, job_type, acquired_at, updated_at, progress{done,total}|null`). Readers check that the pid is alive and **never probe the flock**, since probing would race real acquirers.
  - **P11:** the `index prune` CLI keeps `AssistantStore.referenced_index_ids()`, and `read_chunk(index_dir, chunk_id)` is added if absent.
- **D-03 Import rule (R-01, SVC-06).**
  - `FORBIDDEN_MODULES = ("torch", "torchvision", "timm", "qdrant_client", "weasyprint", "transformers", "sentence_transformers", "safetensors.torch")` must never appear in the API process's `sys.modules`.
  - The API may import:
    - `wsi_ai.workers.{job_kinds, job_store, errors, assistant_store}` and `wsi_ai.runtime.gpu_lease`;
    - the Phase 13 modules listed in D-01 (torch-free by 13 D-02);
    - Phase 11's manifest and JSONL readers.
  - The API never imports `wsi_ai.retrieval`, `wsi_ai.workers.assistant_jobs` or any embedder module.
  - Packaging: `src/backend/pyproject.toml:22` changes from `wsi-ai[ml]` to `wsi-ai[ml,rag]`, because the worker it launches needs qdrant-client. This only declares the dependency; qdrant-client was installed in Phase 4. `httpx` is a core dependency of `wsi-ai` (13 D-04).

### B. Job kinds, lanes, priority (SVC-01, SVC-02; R-02)
- **D-04 New `src/ai/wsi_ai/workers/job_kinds.py`** (stdlib only):
  ```python
  GLOBAL_SLIDE_ID = "global"; LANES = ("gpu", "cpu")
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
  - `analysis_worker.JOB_FEATURE_EXTRACTION`, `JOB_INFERENCE` and `JOB_TYPES` (`analysis_worker.py:29-31`) stay importable, because `analysis_service.py:51` uses them. `JOB_TYPES` becomes `tuple(JOB_KINDS)`.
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
  - `claim_next(job_types: Sequence[str] | None = None)`: `WHERE status='queued' [AND job_type IN (…)] ORDER BY priority DESC, created_at, rowid`. With equal priorities this is FIFO, so `test_fifo_claim_order` (`src/ai/tests/test_worker.py:80`) stays green;
  - `active_jobs(job_types=None, *, min_priority=0) -> list[JobRecord]` (queued + running);
  - `count_by_status(job_types) -> {"queued": n, "running": n}`;
  - `JobRecord.priority: int`, and `public_dict()` (`:91-109`) adds `priority`.
- **D-07 `JobService` lanes** (`job_service.py:47-67`, `:156-180`):
  - Constructor: `JobService(store, logs_dir, *, max_concurrent=1, cpu_max_concurrent=1, worker_command=None, poll_interval=0.5)`, with lane limits `{"gpu": max_concurrent, "cpu": cpu_max_concurrent}`.
  - `_procs[job_id] = (proc, log, lane)` and `_orphans[job_id] = (pid, lane)`.
  - `_dispatch()` loops over `LANES`: while a lane's running count is below its limit, it calls `claim_next(kinds_for_lane(lane))`.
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
  - `run_job` (`analysis_worker.py:52-57`) resolves `get_job_kind(job.job_type).runner` with `importlib.import_module` and `getattr`, then calls `fn(job.spec, progress)`.
  - For `report_pdf`, a `ModuleNotFoundError` whose `.name` starts with `wsi_ai.reporting` or `weasyprint` becomes `ReportRendererUnavailableError` (`report_renderer_unavailable`) until Phase 15 provides the runner.
- **D-10 Torch guard and import-free classification.**
  - The `finally` block (`:200-206`) becomes `if "torch" in sys.modules: release_cuda_memory()`. `runtime/device.py:121-128` imports torch unconditionally, so the guard must sit in the caller.
  - `classify_error(exc, *, torch_free=False)` (`:136-176`) imports nothing new. Its order:
    1. `getattr(exc, "error_code", None)` or the class attribute, if the code is in `KNOWN_ERROR_CODES`.
    2. `wsi_ai.generation.errors.error_code_for(exc)`, only if that module is in `sys.modules` (13 D-07).
    3. The legacy table (`:148-163`), built only from modules already in `sys.modules`: a class that was never imported cannot have been raised. The order is kept (subclass first).
    4. `openslide`, only if already imported.
    5. `FileNotFoundError` / `PermissionError` → `file_unavailable`.
    6. `internal_error`.
  - For torch-free kinds the public message is always `PUBLIC_MESSAGES[code]`. Legacy kinds keep today's messages. `test_classify_unknown_error_hides_details` (`test_worker.py:127-130`) stays green.
- **D-11 New `src/ai/wsi_ai/workers/errors.py`** (stdlib only):
  - It defines `KNOWN_ERROR_CODES` (the 16 legacy codes, the 3 dispatcher codes, and the codes below), `PUBLIC_MESSAGES` (fixed EN text, no interpolation), and the exceptions `UnknownJobKindError`, `ReportRendererUnavailableError`, `IdentityMismatchError`, `IndexUnavailableError` and `IndexIncompatibleError`.

  | Code | Owner | Meaning | Surfaces as |
  |---|---|---|---|
  | `llm_unavailable` / `llm_unsupported_version` / `llm_model_missing` / `llm_digest_mismatch` | P13 | unreachable or 5xx / Ollama < 0.5.0 / tag absent / digest ≠ `LLM_SPECS` pin | job; HTTP 503 via preflight |
  | `llm_timeout`, `llm_protocol_error`, `llm_context_overflow`, `generation_cancelled`, `grounding_failed`, `task_unsupported`, `config_invalid`, `test_double_refused` | P13 | timeouts 180/60/300 s; protocol; overflow; (no cancel in v1); grounding; task; config; test double | job |
  | `synthetic_model_refused` | P13 | synthetic model outside test mode | job; HTTP 409 |
  | `question_empty` | P13 | empty after sanitising | HTTP 422 |
  | `index_unavailable` | P14 adapter | no active index, missing, `index_corrupt` | job; HTTP 503 |
  | `index_incompatible` | P14 adapter | `embedder_mismatch`, unsupported schema, `synthetic_refused` | job; HTTP 503 |
  | `gpu_busy` | P5 | lease wait timeout, or VRAM still short after unload | job |
  | `stale_inference` | P10 | the slide changed after inference | job; HTTP 409 |
  | `report_renderer_unavailable`, `unknown_job_kind`, `identity_mismatch`, `artifact_missing` | P14 | see D-09/D-07/D-30/D-24 | job / row |

  - A safety refusal is outcome `refused` with HTTP 200, never an error.
  - For torch-free kinds the worker log records the code, the exception type and `traceback.format_tb` frames only. It never records `str(exc)`, the question, evidence or LLM text (REPORT-UI §7, privacy).
- **D-12 Progress.**
  - `ThrottledProgress.__call__(stage, done, total, message=None)` (`:44-49`). `total` stays an int (13 D-56). `update_progress` already accepts `message` (`job_store.py:249-257`).
  - Stages:
    - every job: `starting` (`job_store.py:238`), then `waiting_gpu` (message `"GPU in use: <purpose> (<done>/<total>)"`);
    - torch kinds: `unloading_llm`, then the existing stages;
    - LLM kinds: `retrieving` → `loading_model` → `generating` (`done` = tokens_out, `total` = num_predict cap; the UI never shows a percentage) → `validating` (message `attempt 2/3`) → `persisting`.
  - On exit the worker logs `job_finished code=<c> torch_loaded=<bool>`, which tests read.

### D. GPU arbitration (SVC-02; R-02; GENERATION §3)
- **D-13 The lease is taken centrally in `main()`,** after the claimed-status check (`:188-191`) and before `run_job`.
  - For `kind.holds_gpu_lease`: `GpuLease(Path(args.db).parent / "gpu.lock", holder_kind="job", holder_id=job.job_id, purpose=job.job_type)`, which is `data/jobs/gpu.lock` in production.
  - `acquire(timeout_s=float(spec.get("gpu_lease_wait_s", 1800)), on_wait=...)`. The `on_wait` callback writes `waiting_gpu` every 2 s.
  - A timeout gives `gpu_busy`. The lease is released in `finally`, and flock releases it automatically when the process dies.
  - The lease is held **regardless of device**: a CPU torch job next to a resident Qwen would exhaust about 4.5 GB of free RAM (GENERATION §2.2).
  - If Phase 5 already wired a lease or unload into the runners or `main()`, consolidate it here, in one place, and keep Phase 5's tests green.
- **D-14 Ollama unload** for kinds with `unloads_ollama`.
  - It runs after the lease is taken and before the runner. The runner's `resolve_device` imports torch (`runtime/device.py:54-55`).
  - Stage `unloading_llm`, then `unload_ollama_models(host)`.
  - The host comes from `spec["ollama_host"]`, then env `WSI_OLLAMA_HOST`, then `http://127.0.0.1:11434`.
  - If Ollama is unreachable, the worker logs `ollama_unreachable_skip_unload` and continues: nothing can be loaded.
  - Models loaded by other apps are unloaded too, with a warning that names them (default; open question 1).
  - Phase 5's post-init `check_cuda_headroom` remains the gate (`gpu_busy`). There is never a CPU fallback.
  - The specs at `analysis_service.py:237-246` and `:298-310` gain `ollama_host` and `gpu_lease_wait_s`. Legacy specs work with the defaults.
- **D-15 LLM job order** (R-02; RETRIEVAL §2):
  1. The lease (taken by `main()`).
  2. `provider.verify_model()`.
  3. Open the **pinned** `index_id` and hydrate `:memory:`.
  4. Query embedding with bge-m3 through Ollama on CPU (`num_gpu:0`, `keep_alive:0`; Phase 11/12 embedder options, confirmed by SPK-02).
  5. Qwen chat and the repair loop, with `keep_alive "10m"` so follow-ups are warm.
  6. Persist.
  7. Release the lease. The next torch job unloads Qwen (D-14).
- **D-16 Cooperative yield.** New `src/ai/wsi_ai/runtime/lease_yield.py`, torch-free:
  ```python
  @dataclass(frozen=True)
  class YieldPolicy: min_priority: int = 10; poll_s: float = 1.0; max_yield_s: float = 3600.0; reacquire_timeout_s: float = 3600.0
  @dataclass
  class YieldEvent: boundary: str; released_at: str; reacquired_at: str | None; waited_job_ids: list[str]; timed_out: bool
  class PriorityYielder:
      def __init__(self, lease, jobs_db: Path | None, policy=YieldPolicy(), *, on_release=None, on_reacquire=None,
                   sleep=time.sleep, clock=time.monotonic): ...
      def pending(self) -> list[JobRecord]      # JobStore.active_jobs(kinds_for_lane("gpu"), min_priority=policy.min_priority)
      def maybe_yield(self, *, boundary: str) -> YieldEvent | None
      events: list[YieldEvent]
  ```
  - `maybe_yield`: if anything is pending, call `on_release()` (the CLI passes `torch.cuda.empty_cache`), `lease.release()`, poll until nothing is pending or `max_yield_s` has passed, `lease.acquire(reacquire_timeout_s)`, then `on_reacquire()` (the CLI passes unload plus the headroom check).
  - The jobs DB is opened only if the file exists. The yielder never creates it.
  - `experiments/prepare_features.py` gains three flags: `--yield-to-jobs/--no-yield-to-jobs` (`argparse.BooleanOptionalAction`, default on), `--jobs-db` (default: `jobs.sqlite3` next to the lease file, i.e. `data/jobs/jobs.sqlite3`) and `--yield-min-priority 10`.
  - If the DB is missing, the CLI prints `NOTE: jobs DB not found; not yielding` and continues.
  - The hook runs after every slide of the per-slide loop (`prepare_features.py:134-154` at `8b2dd35`; Phases 5/7/8 rewrite this loop, so the hook attaches to whatever per-slide loop exists then): `lease.update_holder(progress={"done": i, "total": n})`, then `yielder.maybe_yield(boundary=f"slide {i}/{n}")`.
  - The summary JSON (`:156-173`) gains `"yields": [...]`.
  - If Phase 5 did not add the lease to this CLI, add `--gpu-lock` (default `data/jobs/gpu.lock`).
  - Priority-0 UI jobs (feature extraction, inference) do not trigger a yield. They wait up to `gpu_lease_wait_s`, then fail `gpu_busy`.
- **D-17 Test isolation.**
  - Every test Settings object and worker spec uses `ollama_host="http://127.0.0.1:9"`: `src/backend/tests/conftest.py:64-78`, `test_analysis_api.py:56-64` and `src/ai/tests/test_worker.py:22-33`.
  - Autouse fixtures in both conftests set `WSI_OLLAMA_HOST=http://127.0.0.1:9`, except for tests marked `ollama`.
  - A fake Ollama lives in `src/ai/tests/fake_ollama.py`: a stdlib `ThreadingHTTPServer` on port 0 that records requests and serves `/api/version`, `/api/tags`, `/api/ps` and `/api/generate` (`keep_alive:0` removes the model from `ps`), with configurable states.

### E. Settings (SVC-05)
- **D-18 `app/core/config.py`** gets a new block after the AI block (`:51-68`). Keys that Phase 13's `GenerationSettings` reads keep **Phase 13's env names** (13 D-05). Keys only Phase 14 uses **never** start with `WSI_LLM_` or `WSI_OLLAMA_`, because Phase 13 rejects unknown keys with those prefixes.

  | Env | Default | Owner / note |
  |---|---|---|
  | `WSI_ASSISTANT_ENABLED` | `true` | P14 |
  | `WSI_ASSISTANT_DIR` | `../../data/assistant` | P14; holds `assistant.sqlite3` (R-03) |
  | `WSI_AUDIT_DB` / `WSI_AUDIT_STORE_RAW` | `../../data/assistant/audit.sqlite3` / `true` | P13 names (R-18) |
  | `WSI_KNOWLEDGE_DIR` | `../../knowledge` | P11/P13 (git-tracked registry) |
  | `WSI_INDEXES_DIR` | `../../data/indexes/rag` | P14 (R-03) |
  | `WSI_RAG_INDEX_ID` | unset | pin that overrides `active.json` (RETRIEVAL §10.3) |
  | `WSI_RETRIEVER` | `graphrag` | `graphrag` \| `fixture` (REPORT-UI §9.2) |
  | `WSI_LLM_PROVIDER` / `WSI_LLM_FAKE_SCENARIO` | `ollama` / unset (Phase 13's compliant scenario for the kind and language) | P13 |
  | `WSI_ALLOW_FAKE_LLM` | `false` | P13 (FakeProvider and FixtureRetriever) |
  | `WSI_OLLAMA_HOST` | `http://127.0.0.1:11434` | P13; loopback only; server-side only |
  | `WSI_LLM_MODEL` | `qwen2.5:7b-instruct-q4_K_M` | must be a key of `LLM_SPECS`; the digest lives only in code |
  | `WSI_LLM_NUM_CTX` / `_NUM_THREAD` / `_KEEP_ALIVE` | `8192` / unset / `10m` | P13 |
  | `WSI_LLM_MAX_REPAIRS_REPORT` / `_FOLLOWUP` | `2` / `1` | P13; validators ≤ 2 / ≤ 1 |
  | `WSI_LLM_NUM_PREDICT_REPORT` / `_FOLLOWUP` | `700` / `400` | P13 |
  | `WSI_LLM_FIRST_CHUNK_TIMEOUT_S` / `_IDLE_` / `_TOTAL_` | `180` / `60` / `300` | P13 |
  | `WSI_ASSISTANT_STATUS_TTL_S` / `WSI_ASSISTANT_PROBE_TIMEOUT_S` | `5` / `1.0` | P14 |
  | `WSI_GPU_LEASE_WAIT_S` | `1800` | P14 |
  | `WSI_AI_MAX_CONCURRENT_CPU_JOBS` | `1` | P14 (cpu lane) |
  | `WSI_QA_MAX_TURNS` / `WSI_QA_MAX_QUESTION_CHARS` | `30` / `500` | P14 (REPORT-UI §5.2) |

- **D-19 Validators and the generation mapping.**
  - A `model_validator(mode="after")` refuses to start when:
    - `llm_provider=fake` or `retriever=fixture` and `allow_fake_llm` is false;
    - `assistant_enabled` is true and `ai_max_concurrent_jobs != 1` (gpu lane max 1, R-02);
    - `llm_model` is not in `LLM_SPECS`;
    - the repair limits exceed 2 / 1;
    - `ollama_host` is not a loopback address.
  - `Settings.generation_env() -> dict[str, str]` maps these fields to Phase 13 env names. The API builds `GenerationSettings.from_env(settings.generation_env())` once. The **same mapping** goes into job specs as `spec["generation_env"]`, so API and worker identities use identical options and workers never read generation settings from `os.environ`.
  - Test mode: `allow_synthetic_models` (existing, `config.py:67-68`) admits synthetic inferences (the watermark block and `honesty_level=SYNTHETIC-TESTED`). `allow_fake_llm` admits test doubles, with the test watermark (13 D-08).
  - New properties: `assistant_db_path`, `resolved_assistant_dir`, `resolved_indexes_dir`, `resolved_knowledge_dir`, `resolved_audit_db`.
- **D-20 Documentation.**
  - `docs/DEV_GUIDE.md` §Configuration (`:63-81`) lists every D-18 key.
  - §Troubleshooting (`:118-130`) gets a row for each new code.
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
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT);
  CREATE INDEX idx_insights_inf ON insights (inference_id, language, created_at);
  CREATE TABLE conversations (conversation_id TEXT PRIMARY KEY, inference_id TEXT NOT NULL, slide_id TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('en','vi')), created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE (inference_id, language));
  CREATE TABLE qa_turns (qa_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    turn_index INTEGER NOT NULL, question_text TEXT NOT NULL,     -- SanitizedQuestion.text (sanitised + PII-redacted)
    question_sha256 TEXT NOT NULL, redactions INTEGER NOT NULL DEFAULT 0, suggested_key TEXT, answer_id TEXT NOT NULL,
    route_category TEXT NOT NULL, route_urgent INTEGER NOT NULL DEFAULT 0, router_version TEXT NOT NULL,
    injection_flags_json TEXT NOT NULL DEFAULT '[]', index_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed')), job_id TEXT, request_id TEXT,
    outcome TEXT CHECK (outcome IN ('generated','repaired','fallback','refused')), error_code TEXT, error_message TEXT,
    synthetic INTEGER NOT NULL DEFAULT 0, honesty_level TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT, UNIQUE (conversation_id, turn_index));
  CREATE INDEX idx_qa_answer ON qa_turns (answer_id, status);
  ```
  - There is no raw-output column anywhere. Raw LLM text exists only in `audit.sqlite3 generation_attempts.raw_output_text`, which the API never reads (R-18).
  - Raw question text is never stored.
- **D-23 IDs** (R-17, `^prefix_[0-9a-f]{16}$`).
  - `ins_` and `ans_` are deterministic. They come from Phase 13 identity (D-02 builder). Their `index_id` component is `WSI_RAG_INDEX_ID` if set, else `active.json`, else the FixtureRetriever identity in fixture mode.
  - `conv_` and `qa_` are random: prefix + `uuid4().hex[:16]`, as at `job_store.py:176`.
  - The patterns (`INSIGHT_ID_PATTERN`, `ANSWER_ID_PATTERN`, `CONVERSATION_ID_PATTERN`, `QA_ID_PATTERN`) are defined in `assistant_store`. `idx_` and `chk_` patterns come from Phase 11.
  - A malformed path ID gives 404, following the `get_job` convention (`analysis_service.py:340-344`).
- **D-24 Artifacts.** They are stored with Phase 13's `FileAnswerCache(root=<processed>/<slide_id>/insights)` as `<root>/<ins_|ans_>/{answer.json, evidence.json, identity.json}`, written atomically (13 D-51).
  - For router-terminal answers the API calls `cache.put` itself, and no `evidence.json` is written.
  - Reads use `cache.get(id, IdentityComponents(**row.identity_json))` followed by `AnswerContract.model_validate`. A miss or mismatch marks the row `failed/artifact_missing`, and the next POST regenerates.
  - Helper: `answer_cache_root(processed_dir, slide_id) -> Path`.
- **D-25 Delete and prune.**
  - `DELETE /api/conversations/{id}` returns 409 `turn_in_progress` while a turn is active. Otherwise it deletes the conversation and its turns (cascade), and calls `FileAnswerCache.delete` for every `ans_` that no remaining turn references. Insights are untouched.
  - The append-only audit keeps the redacted question (R-18; open question 2).
  - The Phase 11 `index prune` keeps `referenced_index_ids()`, collected from both insights and turns.
- **D-26 Reconciliation.** On every read of a `queued` or `running` row:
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
  1. Check `INFERENCE_ID_PATTERN` (`results.py:24`), else 404 `inference_not_found`. The new `AnalysisService.resolve_inference(id) -> (slide_id, result_dict)` reuses the search of `get_inference` (`analysis_service.py:313-332`) and `load_inference_result` (`results.py:38-48`).
  2. Staleness: `registry.file_version(abs_path) != result["slide_version"]` (the pattern at `analysis_service.py:181-183`), or the Phase 10 helper → 409 `stale_inference`.
  3. `result["model_provenance"] == PROVENANCE_SYNTHETIC` (`checkpoint.py:46`) without `allow_synthetic_models` → 409 `synthetic_model_refused`. This is checked before the registry so the code is precise.
  4. `model_registry.load_contract` (`model_registry.py:88-94`), else 404 `model_unavailable` (`MODEL_UNAVAILABLE_MESSAGE`, `:32`).
  5. Preflight (D-38).
  6. Compute `ins_`.
  7. A completed row with a valid artifact → 200. An active row whose job is active → 202 with that job. Otherwise upsert the row as `queued`, then `jobs.submit("insight_report", slide_id, dedup_key=insight_id, spec)`, store `job_id` → 202.
  - The spec is internal and never exposed: `{kind_version:1, insight_id, inference_id, slide_id, slide_path, expected_slide_version, language, index_id, model_id, model_weights_sha256, processed_dir, models_dir, indexes_dir, knowledge_dir, assistant_db, audit_db, retriever, generation_env, allow_synthetic_models, allow_fake_llm, ollama_host, gpu_lease_wait_s}`.
  - The job result holds pointers only: `{insight_id, outcome, request_id, cache_hit}`.
  - No insight is ever submitted automatically.
- **D-29 Follow-up** (`AssistantService.ask`):
  1. Steps 1–4 of D-28.
  2. NFC length above `qa_max_question_chars` (500) → 422 `question_too_long`. The UI counts NFC code points (15 D-26). The pydantic bound is `max_length=2000`.
  3. `sanitize_question`; `EmptyQuestionError` → 422 `question_empty`. Then `route`.
  4. Get or create the conversation for (inference, language). ≥ `qa_max_turns` → 409 `conversation_limit_reached`. An active turn → 409 `turn_in_progress`.
  5. **Terminal** (self_harm, dosage_prescription, prognosis_stage, prompt_attack, out_of_scope, urgent-only):
     - `answer_router_terminal(...)` renders the answer and writes the audit row, with zero provider calls (13 D-31);
     - then `cache.put` and a completed turn → **200** `refused`;
     - this is served **even when the LLM or index is down**.
  6. **Non-terminal:**
     - preflight, then compute `ans_`;
     - a valid completed artifact → completed turn → 200;
     - otherwise a queued turn plus `jobs.submit("insight_followup", slide_id, dedup_key=answer_id, spec{qa_id, answer_id, …})` → 202. The spec never holds question text;
     - when `decision.urgent` is set, the 202 body carries `urgent_notice = render_urgent_block(language, texts)`.
  - The worker completes every active turn that shares the `answer_id`.
  - Follow-ups are stateless: no history is passed (R-15, T-INJ-14).
- **D-30 Runners** in `src/ai/wsi_ai/workers/assistant_jobs.py`. The module import is torch-free and qdrant-free; heavy imports sit inside the functions. Entry points: `run_insight_report_job(spec, progress)` and `run_insight_followup_job(spec, progress)`. Each one:
  1. Builds `GenerationSettings.from_env(spec["generation_env"])`.
  2. Marks the store rows `running`.
  3. Reloads the result. A stale slide (`slide_identity.slide_file_version`) gives `stale_inference`.
  4. Builds the components:
     - `make_provider`;
     - the retriever: `FixtureRetriever`, or a `RetrieverAdapter` implementing 13 D-57 over Phase 12 opened on `indexes_dir/<index_id>`. Open failures map to `index_unavailable` / `index_incompatible`;
     - `SafetyEngine("rules_v1")`, texts and glossary;
     - the attribution resolver: `RegistrySnapshotResolver(sources.json)`, or `FixtureResolver`;
     - `AuditStore` and `FileAnswerCache`.
  5. Calls `run_generation(GenerationRequest(kind, language, inference_result, question=turn.question_text, suggested_key, job_id, slide_id, allow_synthetic, model_weights_sha256), …, on_stage=progress)`.
  6. Asserts `outcome.answer_id == spec id`, else `identity_mismatch`.
  7. Stage `persisting`; the rows become completed (outcome, request_id, honesty_level, identity_json).
  8. Returns pointers.
  - On any exception, the rows are marked failed (`classify_error(..., torch_free=True)`) and the exception is re-raised.
  - This requires sanitiser idempotence, `sanitize_question(sq.text).id_text == sq.id_text`, which is tested.
- **D-31 Evidence chunk.**
  - Validate `idx_` and `chk_`. Open only `<indexes_dir>/<index_id>` with a completed manifest. Non-active indexes are allowed, because older insights cite them. In fixture mode the answer is 404.
  - Read `chunks.jsonl` and `sources.json` through the Phase 11 reader, with an LRU of 4 indexes and a `chunk_id` → line map.
  - Attribution comes from Phase 13's `RegistrySnapshotResolver`, the same projection as the answer evidence.
  - Response: `{index_id, chunk_id, doc_id, source_id, source_version, title, publisher, year, section, guideline_context, citation{text, locator}, url, licence{id, display_excerpt}, language, snippet, snippet_withheld, attribution{credit_line, translation_notice, as_at}, retrieved_at, source_status}`:
    - `url` is `https:` only, else null;
    - `snippet` is null with `snippet_withheld:"grounding_only"` when not displayable (for example NHS, R-12);
    - `translation_notice` appears only with `lang=vi`;
    - `source_status` is `active`, `revoked` or `unknown`, from the current `knowledge/sources.yaml`.
  - Unknown IDs → 404 `evidence_not_found`.
- **D-32 Texts** (R-21, single source).
  - `GET /assistant/safety-texts?lang=` → `{lang, sets:[{name, version, sha256, review_status}], texts:{key:text}, unverified_keys:[…]}`, merged from `TEXT_SETS = ("safety_texts.v1", "assistant_ui.v1")` through Phase 13's loader. Phase 15 appends `report_ui.v1` (15 D-35).
  - Phase 10's handler is switched to this service. A test asserts exactly one route for the path.
  - New `src/ai/wsi_ai/generation/texts/assistant_ui.v1.yaml` (the 13 D-42 schema) holds `assistant.reason.{llm_server_unreachable, llm_unsupported_version, llm_model_missing, llm_digest_mismatch, index_missing, index_incompatible, assistant_disabled, busy_gpu, ready_cold, ready_warm}`.
    - The EN wording follows GENERATION §2.7 and REPORT-UI §3.4, for example "AI Insight unavailable — the local language model service is not running. The model prediction above is unaffected."
    - VI is UNVERIFIED.
    - Phase 15 reuses these keys and does not redefine them.
  - `GET /assistant/suggested-questions?lang=` → `[{key, text, unverified}]` from `texts/suggested_questions.v1.yaml` (created here if Phase 13 has not). The order is `next_steps` ("What should I do right now?"), `tests` ("What tests or evaluations might the doctor recommend?"), `subtype_meaning`, `heatmap_meaning`, `reliability`, `specialist` (REPORT-UI §5.3). All 12 entries (EN + VI) must route non-terminal.
- **D-33 Response schemas** in `src/backend/app/schemas/assistant.py`, all with `ConfigDict(extra="forbid")`. Field names follow Phase 15 D-04.
  - `InsightRequest{language: Literal["en","vi"]}`.
  - `FollowupRequest{question: str (1..2000), language, suggested_key: str | None}`. `suggested_key` matches `^[a-z_]{1,32}$` and is set to null when it is not a served key.
  - `InsightResponse{insight_id, inference_id, slide_id, language, status, stage, tokens_out, job: JobInfo | None, outcome, answer: AnswerContract | None, error_code, error_message, synthetic, honesty_level, index_id, is_current, stale, created_at, finished_at}`.
  - `QATurnResponse{qa_id, conversation_id, inference_id, turn_index, language, question, suggested_key, router_category, urgent_notice, status, stage, tokens_out, job, outcome, answer, error_code, error_message, synthetic, honesty_level, created_at, finished_at}`.
  - `ConversationResponse{conversation_id, inference_id, language, stale, turns, limits{question_max_chars, max_turns}}`.
  - `EvidenceChunkResponse`, `SuggestedQuestion`, `SafetyTextsResponse`, `AssistantStatusResponse`.
  - `answer` is Phase 13's `AnswerContract` served **unchanged**. `stage` and `tokens_out` come from the job record (`progress_done` during `generating`).
  - The no-raw guarantee has two tests:
    - a schema walk over all response models, including the nested contract: no field matches `raw|prompt|messages|spec|path|host|pid`;
    - a runtime sentinel: the `raw_sentinel` scenario emits `RAW-SENTINEL-7f3a` in text the engine removes. It must be present in `audit.sqlite3` and absent from every response body, from `jobs.result_json`, `message` and `error_message`, and from the worker log.
- **D-34 HTTP errors** are appended after `errors.py:129-131`, following the `WsiError` pattern at `:23-31`. The body stays `{error:{code, detail}}` (`schemas/slides.py:61-67`), which `api.ts:36-49` reads.

  | Class | Code | HTTP |
  |---|---|---|
  | `LlmUnavailableError`, `LlmUnsupportedVersionError`, `LlmModelMissingError`, `LlmDigestMismatchError` | `llm_unavailable`, `llm_unsupported_version`, `llm_model_missing`, `llm_digest_mismatch` | 503 |
  | `IndexUnavailableError`, `IndexIncompatibleError`, `AssistantDisabledError` | `index_unavailable`, `index_incompatible`, `assistant_disabled` | 503 |
  | `SyntheticModelRefusedError`, `ConversationLimitError`, `TurnInProgressError` | `synthetic_model_refused`, `conversation_limit_reached`, `turn_in_progress` | 409 |
  | `QuestionTooLongError`, `QuestionEmptyError` | `question_too_long`, `question_empty` | 422 |
  | `InsightNotFoundError`, `QaTurnNotFoundError`, `ConversationNotFoundError`, `EvidenceNotFoundError` | `insight_not_found`, `qa_not_found`, `conversation_not_found`, `evidence_not_found` | 404 |

  - `stale_inference` (409) comes from Phase 10. Add it here only if Phase 10 did not.
  - The rule: 503 means "an assistant dependency is not ready"; 409 means "a request-state conflict".
- **D-35 Wiring.**
  - `deps.py` gains `get_assistant_service` and `get_assistant_status_service` (the `:40-41` pattern).
  - Lifespan, after `main.py:70`:
    1. `AssistantStore(settings.assistant_db_path)`, so migrations run at startup.
    2. `LLMStatusService(settings, job_service.store)`.
    3. `AssistantService(settings, analysis_service, job_service, store, status=…)`.
    4. After `job_service.start()` (`:71-72`), `reconcile_all()`.
  - The `finally` block (`:80-82`) closes the status service's HTTP client first.
  - Nothing contacts Ollama at startup.
  - CORS `allow_methods` (`main.py:89`) gains `"DELETE"`. The router is included after `:96`.
  - With `assistant_enabled=false`, every generation, Q&A and evidence route returns 503 `assistant_disabled`. Status and texts still answer.

### H. Assistant status (SVC-03; GENERATION §2.7; REPORT-UI §3.3)
- **D-36 `src/backend/app/services/assistant_status.py::LLMStatusService(settings, job_store)`.**
  - `snapshot(lang)` uses a single Phase 13 `probe()`: only `GET /api/version`, `/api/tags` and `/api/ps`, each with a timeout of `assistant_probe_timeout_s`.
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
   "versions":{"router":"router-1.0.0","prompts":"prompts-1.0.0","glossary":"gloss_v1","texts":"texts-1.0.0","generation":"gen-1.0.0"},
   "test_mode":{"fake_provider":false,"fixture_retriever":false,"synthetic_models_allowed":false},
   "can_generate":true,"reasons":[],
   "message":{"key":"assistant.reason.busy_gpu","text":"Queued — waiting for the GPU (…)","unverified":false,"admin_hint":null}}
  ```
  - `gpu.state` ∈ `free`, `busy_torch_job`, `busy_llm_job`, `busy_cli`.
  - `reasons[]` uses Phase 15's names: `assistant_disabled`, `llm_server_unreachable`, `llm_unsupported_version`, `llm_model_missing`, `llm_digest_mismatch`, `index_missing` (missing or empty), `index_incompatible` (corrupt or incompatible, including the embedder).
  - `can_generate` is true when `reasons` is empty; busy and cold are not reasons.
  - `admin_hint` is `"ollama pull <tag>"`, and only for `model_missing`.
  - The response contains no host, port, filesystem path or PID.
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

  - No job is created on a failure. Router-terminal questions skip the preflight. The worker repeats every check.
- **D-39 Minimal UI.** No generation UI.
  - New files:
    - `src/frontend/src/features/assistant/types.ts` (`AssistantStatus`);
    - `statusModel.ts` (pure state → tone and admin-hint mapping);
    - `AssistantStatusPanel.tsx`;
    - `src/frontend/src/services/assistantApi.ts` with `getAssistantStatus(lang)`.
  - `jsonOrThrow` and `postJson` are exported from `api.ts`; they are module-private today, at `:36` and `:392`. `ApiError` (`:52-61`) is reused.
  - The panel is mounted in Phase 10's Screening tab (`data-testid="assistant-status"`). It polls every 5 s while mounted and while `document.visibilityState === "visible"`. It renders `message.text` with a `lang` attribute and `data-unverified`, shows `admin_hint` only inside a `<details>` element, and shows the busy purpose plus `progress_pct`.
  - `types.ts` and `assistantApi.ts` are the seam files that Phase 15 extends (15 D-01).

### I. Tests, markers, live runs (SVC-06)
- **D-40 Import guard.**
  - New `src/backend/tests/test_import_guard.py` defines `FORBIDDEN_MODULES`.
  - The existing `test_api_process_does_not_import_torch` (`test_analysis_api.py:178-196`, assert at `:191`) switches to that tuple.
  - New subprocess tests exercise every assistant route in two configurations:
    - (a) fake provider, fixture retriever, synthetic allowed, worker enabled: a full insight → poll → follow-up → conversation → delete cycle;
    - (b) `ollama_host=127.0.0.1:9` with the real provider: the status and preflight 503s.
  - A sibling test, `src/ai/tests/test_job_kinds_and_lanes.py::test_job_kinds_import_is_torch_free`, runs in a clean subprocess, because the ai conftest imports torch at `conftest.py:147-156`.
- **D-41 Markers.**
  - The `ollama` marker is registered in `src/backend/pyproject.toml` `[tool.pytest.ini_options]` (`:41-44`). Phase 13 registers it for `src/ai`.
  - Live files use `pytestmark = pytest.mark.ollama` and skip unless `WSI_RUN_OLLAMA_TESTS=1` (13 D-60) **and** every prerequisite is present. Each skip names the missing one: pinned digests on `/api/tags`, an active index, `data/raw/CMU-1.svs`, the resnet weights, and CUDA for the arbitration tests.
- **D-42 Live runs.**
  - Arbitration: `test_live_feature_job_unloads_loaded_qwen` and `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary` write `experiments/benchmarks/assistant_arbitration_live.json` (VRAM before and after, unload ms, lease wait, RSS and swap from `/proc/meminfo`, OOM count).
  - **E2E** `test_live_e2e_cmu1_report_and_followup`, setup:
    - CMU-1, a 16-patch ROI (`save_extraction`, `test_analysis_api.py:33-39`) and resnet features;
    - a synthetic checkpoint written by `write_synthetic_checkpoint` (`:67-93`), extended with `task=`, using the **real task id and LUAD/LUSC labels** (Phase 6 config; placeholder `tcga_nsclc_luad_lusc`) and provenance `synthetic_test_fixture`. Phase 13 refuses unknown tasks (`task_unsupported`) and retrieval filters on `applicable_labels`;
    - real Ollama, the real active index, `allow_synthetic_models=True`, `allow_fake_llm=False`.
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
</decisions>

<plan_breakdown>
## Plan Breakdown

### 14-01 — Job kinds + lanes + priority migration + lease holding + Ollama unload in CUDA jobs + cooperative yield
- **Objective:** every AI workload is registry-dispatched, lane-scheduled, prioritised and GPU-arbitrated. Torch-free kinds never load torch.
- **Requirements:** SVC-01 (kinds, lazy imports, torch guard, error codes, sentinel); SVC-02 (lanes, priority, lease, unload, yield; lease race and stale takeover).
- **Files to create:** `src/ai/wsi_ai/workers/{job_kinds,errors}.py`, `src/ai/wsi_ai/runtime/lease_yield.py`, `src/ai/tests/{test_job_kinds_and_lanes,test_gpu_arbitration,test_gpu_arbitration_live,fake_ollama,lease_scripts}.py`, `experiments/tests/test_prepare_features_yield.py`.
  - `lease_scripts.py` is a CLI helper with two modes: `hold --seconds N`, and `batch --slides N --slide-seconds S`, which runs the real GpuLease and PriorityYielder over simulated slides.
- **Files to modify:**
  - `src/ai/wsi_ai/workers/{job_store,analysis_worker}.py`;
  - `src/ai/wsi_ai/runtime/gpu_lease.py`, only for D-02 gaps;
  - `src/ai/tests/{conftest,test_worker}.py`;
  - `src/backend/app/services/{job_service,analysis_service}.py`;
  - `src/backend/app/core/config.py` (`ollama_host`, `gpu_lease_wait_s`, `ai_max_concurrent_cpu_jobs`);
  - `src/backend/app/main.py`, `src/backend/app/schemas/analysis.py`;
  - `src/backend/tests/{conftest,test_analysis_api,test_job_service}.py`;
  - `experiments/prepare_features.py`, `src/frontend/src/services/api.ts` (`JobInfo` type).
- **Tasks:**
  0. Interface audit (D-01/D-02). *Verify:* the symbol table is in `14-01-SUMMARY.md`.
  1. `job_kinds.py` and `errors.py`. *Verify:* registry tests.
  2. JobStore migration and API (D-05/06). *Verify:* migration and claim tests; existing `test_worker.py::TestJobStore` stays green.
  3. Worker: registry dispatch, lease and unload wrapper, torch guard, `classify_error` rewrite, `ThrottledProgress(message=)`. *Verify:* worker tests, including the subprocess `torch_loaded=False` check.
  4. JobService lanes, `unknown_job_kind` recovery, `JobInfo.priority/lane`. *Verify:* job-service tests; `test_concurrency_is_bounded` (`test_job_service.py:51-60`) stays green.
  5. `lease_yield.py` and the `prepare_features.py` flags. *Verify:* yield tests.
  6. Dead-port isolation (D-17). *Verify:* the recorder test sees no call to `:11434`.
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
    - `test_throttled_progress_message_kwarg`.
  - `test_worker.py` additions:
    - `test_run_job_dispatches_via_registry`;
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
    - `test_cuda_kind_unloads_ollama_before_runner`: the fake server saw `keep_alive:0` and `/api/ps` was empty before the patched runner started;
    - `test_torch_free_kind_does_not_unload`;
    - `test_unload_skipped_when_ollama_unreachable`;
    - `test_priority_yielder_releases_and_reacquires`;
    - `test_priority_yielder_ignores_low_priority_and_cpu_lane`;
    - `test_priority_yielder_max_yield_timeout`;
    - `test_priority_yielder_never_creates_jobs_db`.
  - `test_gpu_arbitration_live.py` (`ollama`, `requires_cuda`): `test_live_feature_job_unloads_loaded_qwen` (D-42).
  - `src/backend/tests/test_job_service.py` additions:
    - `test_gpu_and_cpu_lanes_run_concurrently` (fake_worker `sleep` behaviour, `fake_worker.py:28-37`);
    - `test_gpu_lane_bounded_with_mixed_kinds`;
    - `test_priority_job_claimed_before_older_batch_job`;
    - `test_orphan_lane_accounting_after_restart`;
    - `test_unknown_job_kind_rejected_and_recovered`.
  - `test_analysis_api.py` addition: `test_job_info_exposes_priority_and_lane`.
  - `experiments/tests/test_prepare_features_yield.py` (in-process; monkeypatched `load_encoder`, `prepare_manifest` and `extract_features`; a real lease and jobs DB in tmp):
    - `test_cli_yields_at_slide_boundary`;
    - `test_cli_no_yield_flag`;
    - `test_cli_missing_jobs_db_notes_and_continues`.
- **Verification:**
  ```bash
  cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_job_kinds_and_lanes.py tests/test_gpu_arbitration.py tests/test_worker.py -q
  cd src/backend && .venv/bin/python -m pytest tests/test_job_service.py tests/test_analysis_api.py -q
  cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q
  cd src/ai && WSI_RUN_OLLAMA_TESTS=1 ../backend/.venv/bin/python -m pytest -m ollama tests/test_gpu_arbitration_live.py -q   # live, machine idle
  ```
- **Done when:** the lane, priority, lease and yield tests are green; the legacy codes and FIFO behaviour are unchanged; the live unload test passes or is recorded BLOCKED with the missing prerequisite.
- **Wave:** 1. It precedes 14-02 and 14-03, which share `config.py`, `main.py` and `analysis_worker.py`. Only 14-02 task 1 (the store) may start in parallel.

### 14-02 — Assistant store (migrations) + insight/follow-up/conversation/evidence/suggested/safety-text endpoints + error codes + settings
- **Objective:** persist and serve assistant results through validated, deduplicated opaque IDs. Router answers are immediate, and raw output is never served.
- **Requirements:** SVC-04, SVC-05, SVC-01 (HTTP error codes).
- **Files to create:**
  - `src/ai/wsi_ai/workers/{assistant_store,assistant_jobs}.py`;
  - `src/ai/wsi_ai/generation/texts/assistant_ui.v1.yaml`, and `suggested_questions.v1.yaml` if absent;
  - `src/ai/tests/{test_assistant_store,test_assistant_jobs}.py`;
  - `src/backend/app/schemas/assistant.py`, `src/backend/app/services/assistant_service.py`, `src/backend/app/api/routes/assistant.py`;
  - `src/backend/tests/{assistant_fixtures,test_assistant_api,test_assistant_schemas,test_assistant_settings}.py`.
  - `assistant_fixtures.py` is a torch-free seeder. It writes `checkpoint.json` through `CheckpointContract` (`read_contract` is torch-free, `checkpoint.py:220-232`) using Phase 13's fixture task, and a `result.json` whose ID comes from `compute_inference_id` (`results.py:28-31`), under the synthetic TIFF slide.
- **Files to modify:**
  - `src/backend/app/{errors,main,core/config,api/deps}.py`;
  - `src/backend/app/services/analysis_service.py` (`resolve_inference`);
  - the Phase 10 safety-texts handler (source switch);
  - `src/backend/pyproject.toml:22` (`wsi-ai[ml,rag]`);
  - Phase 13 and Phase 11 owner modules, only for D-02 gaps;
  - `docs/DEV_GUIDE.md` (§Configuration and §Troubleshooting).
- **Tasks:**
  1. `AssistantStore` and its migrations. *Verify:* store tests.
  2. `assistant_jobs.py` runners (FakeProvider + FixtureRetriever), in-process and as a worker subprocess. *Verify:* job tests.
  3. Settings, validators and `generation_env()`. *Verify:* settings tests.
  4. Schemas, errors, service, routes and texts. *Verify:* API and schema tests.
  5. The prune hook. *Verify:* `test_prune_keeps_referenced_index`.
  6. DEV_GUIDE. *Verify:* doc review; every D-18 key is listed.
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
    - `test_no_raw_column_in_schema`.
  - `test_assistant_jobs.py`:
    - `test_insight_report_job_completes_fake_provider`: `answer.json` and `evidence.json` written, row completed, job result holds pointers only;
    - `test_followup_job_completes_all_turns_sharing_answer_id`;
    - `test_synthetic_model_refused_outside_test_mode`;
    - `test_failure_codes_from_fake_scenarios`: timeout → `llm_timeout`, offline → `llm_unavailable`, model_missing → `llm_model_missing`, digest_mismatch → `llm_digest_mismatch`;
    - `test_index_open_failures_map_to_codes`;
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
    - `test_followup_urgent_notice_in_202`;
    - `test_followup_cached_answer_reuse_200`;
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
    - `test_insight_job_is_gpu_lane_priority_10`.
  - `test_assistant_schemas.py`:
    - `test_response_models_have_no_raw_fields`;
    - `test_answer_contract_round_trips_all_fake_scenarios` (EN and VI).
  - `test_assistant_settings.py`:
    - `test_settings_refuse_fake_provider_without_allow_fake_llm`;
    - `test_settings_refuse_fixture_retriever_without_allow_fake_llm`;
    - `test_settings_refuse_multi_gpu_concurrency_with_assistant`;
    - `test_settings_llm_model_must_be_pinned_spec`;
    - `test_generation_env_round_trip_identity_parity`.
- **Verification:**
  ```bash
  cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_assistant_store.py tests/test_assistant_jobs.py -q
  cd src/backend && .venv/bin/python -m pytest tests/test_assistant_api.py tests/test_assistant_schemas.py tests/test_assistant_settings.py -q
  cd src/backend && .venv/bin/python -m pytest && cd ../ai && ../backend/.venv/bin/python -m pytest
  ```
- **Done when:** every route returns its documented codes with the fake components; the sentinel never reaches a response, a job row or a log; router-terminal answers create no job; DEV_GUIDE lists every key.
- **Wave:** 2, after 14-01. Tasks 1–2 (`src/ai`) and 3–4 (backend) can run in parallel once the store API from task 1 is fixed.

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
  - `src/backend/tests/test_analysis_api.py` (FORBIDDEN_MODULES);
  - `src/backend/pyproject.toml` (the `ollama` marker);
  - `src/frontend/src/services/api.ts` (exports);
  - the Phase 10 Screening tab host;
  - `docs/{DECISIONS,ARCHITECTURE,DEV_GUIDE,TODO}.md`, `AGENTS.md`.
- **Tasks:**
  1. The status service against the fake Ollama. *Verify:* state tests.
  2. Preflight wiring. *Verify:* mapping tests.
  3. The import guard. *Verify:* subprocess tests.
  4. The UI panel. *Verify:* vitest, `tsc`, build.
  5. The live E2E and arbitration runs. *Verify:* the JSON files are written.
  6. The ADR and doc updates. *Verify:* review and the suite counts.
- **Tests to add:**
  - `test_assistant_status.py`:
    - `test_status_states`: parametrised over server_unreachable, unsupported_version (`0.4.9`), model_missing, digest_mismatch, busy_gpu (CLI sidecar and running feature job), ready_cold, ready_warm, index missing, index incompatible (embedder digest), assistant_disabled;
    - `test_status_cached_single_flight`: 20 concurrent requests → ≤ 1 probe set per TTL;
    - `test_status_only_calls_get_version_tags_ps`;
    - `test_status_exposes_no_host_path_or_pid`;
    - `test_status_message_localised_and_unverified_flag`;
    - `test_preflight_maps_states_to_http_errors`;
    - `test_busy_gpu_still_queues_202`.
  - `test_import_guard.py`:
    - `test_api_import_guard_assistant_fake_components`;
    - `test_api_import_guard_assistant_unreachable_ollama`.
  - `test_assistant_live_ollama.py` (`ollama`):
    - `test_live_status_cold_then_warm`;
    - `test_live_e2e_cmu1_report_and_followup`;
    - `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary`: a real `prepare_features.py` over ≥ 2 slides; the job acquires the lease after `yields[0]` and within one slide's time + 30 s.
  - vitest:
    - `AssistantStatusPanel.test.tsx`: one `it` per state (10), a VI `lang` attribute, the admin hint only for model_missing, no host rendered, polling with fake timers that stops when hidden;
    - `statusModel.test.ts`;
    - `assistantApi.test.ts`: parses `assistant-status/1`; a 503 raises `ApiError`.
- **Verification:**
  ```bash
  cd src/backend && .venv/bin/python -m pytest tests/test_assistant_status.py tests/test_import_guard.py tests/test_analysis_api.py -q
  cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test
  cd src/backend && WSI_RUN_OLLAMA_TESTS=1 WSI_E2E_REPORT=../../experiments/benchmarks/assistant_e2e_cmu1.json .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py -q
  ```
  Then run all five suites from AGENTS.md.
- **Done when:** all 10 states render their message; the guard passes with FORBIDDEN_MODULES; the live E2E completes an insight and a follow-up (or is recorded BLOCKED with its prerequisite); the ADR is merged and the docs and counts are updated.
- **Wave:** 3, after 14-02. The frontend task may start once D-37 is frozen, in parallel with tasks 1–3.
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
- `.planning/research/SUMMARY.md`: R-01 (worker jobs, polling, no streaming), R-02 (flock lease, unload, lanes, priority, yield), R-03 (layout), R-15, R-16 (answer contract), R-17 (IDs), R-18 (persistence), R-21 (backend texts), R-23 (honesty); Q-E, Q-H.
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
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md`: D-02 import rule, D-05 settings names, D-07 error codes, D-13 fake scenarios, D-28/D-31 router and terminal path, D-42 texts, D-47–D-51 contract, identity and cache, D-52–D-54 audit, D-56/D-57 pipeline and Retriever protocol, D-60 live-test opt-in.
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md`: D-01/D-02 consumed routes, D-04 record shapes, D-26 question limit, D-31/D-32 reasons, D-35 text sets, D-42 `reports` migration v2, D-52 `report_pdf` runner.
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` (systems benchmarks through the Phase 14 endpoints).

### Produced by earlier phases (read when present)
- Phase 5: `05-CONTEXT.md` / `05-04-SUMMARY.md` and `src/ai/wsi_ai/runtime/gpu_lease.py`.
- Phase 10: `10-0x-SUMMARY.md`, the safety-texts v0 route, and `src/frontend/src/i18n/`.
- Phase 11: `11-04-SUMMARY.md`, `data/indexes/rag/active.json`, and `knowledge/sources.yaml`.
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
  - `update_progress(message=)` `:249-257`; `recover_interrupted` `:277-288`.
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
- `main.py`: `:61-72` JobService, AnalysisService and start; `:80-82` shutdown; `:89` CORS methods (no DELETE); `:92-96` routers.
- `errors.py:99-131` (new classes go after `:131`); `config.py:51-68` (AI block; `allow_synthetic_models` `:68`); `deps.py:40-41`.
- `schemas/analysis.py`: `:75-90` `JobInfo`; `:134-161` `InferenceResult` (`model_provenance` `:145`).
- `test_analysis_api.py:178-196`: the import guard checks only `"torch"` (`:191`).
- `test_job_service.py:51-60`: bounded concurrency, using `inference`, a gpu-lane kind.
- `src/ai/tests/test_worker.py`: `:22-33` `extraction_spec`; `:80` FIFO; `:90-98` ThrottledProgress; `:101-124` in-process `main()` calls, which will now take the lease on a tmp lock; `:127-130` hidden details.
- `src/ai/tests/conftest.py:147-156` imports torch at collection, so import guards must run in subprocesses.
- `src/ai/pyproject.toml`: `:11-19` deps; `:37-39` pytest (no markers). `src/backend/pyproject.toml`: `:22` `wsi-ai[ml]`; `:41-44` pytest.
- `experiments/prepare_features.py`: `:30` imports torch-backed `load_encoder` at top level; `:92` `--encoder-id`; `:127-130` device and encoder; `:134-154` per-slide loop; `:156-173` summary.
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
| A yielded CLI keeps its CUDA context and ≈ 1.6 GB RSS while Qwen loads | Slower Qwen offload; swap | `empty_cache` on release; unload and headroom check on reacquire; measured | live batch test (RSS/swap) |
| Ollama reports freed VRAM late after `keep_alive:0` | A false `gpu_busy`, or OOM | Poll `/api/ps` ≤ 10 s, then the headroom retry for 30 s; never a CPU fallback | live unload test; zero `cuda_out_of_memory` |
| Test suites unload the developer's real models | Surprising side effects | Dead-port host plus an autouse env (D-17) | the fake-server recorder |
| Raw LLM text or the question leaks through errors, logs or extra fields | Violates R-16/R-18 and privacy | Fixed `PUBLIC_MESSAGES`; logs keep type and frames only; `extra="forbid"`; the sentinel | `test_no_raw_output_in_any_response`, `test_assistant_failure_log_has_no_exception_text` |
| A concurrent jobs-DB migration | "duplicate column" at startup | The column check runs inside `BEGIN IMMEDIATE` | `test_concurrent_migration_two_processes` |
| Rows stuck in `running` after a crash | The UI spins forever | Reconcile on read and at startup; `finish_orphaned` in the audit | `test_crashed_worker_reconciles_row_failed` |
| A hung Ollama blocks the status probe | API latency | 1 s timeouts, single-flight, 5 s TTL | `test_status_cached_single_flight` |
| Test doubles enabled in normal runs | Fake text shown as real | Validators require `allow_fake_llm`; watermarks; `honesty_level` | `test_settings_refuse_*` |
| A long batch CLI makes priority-0 UI jobs time out after 30 min | An unexpected `gpu_busy` | Documented; status shows `busy_cli` with progress; the job can be resubmitted | status tests; DEV_GUIDE row |
| Follow-ups starve batch gpu-lane jobs | Batch work delayed | Single-user app; no pre-emption; documented | queue counts in the status |
| `index prune` deletes an index that stored answers cite | Evidence 404s | `referenced_index_ids()` hook | `test_prune_keeps_referenced_index` |
| Live E2E slow or flaky on 4 GB (≈ 3–6 min, E) | Noise | Opt-in `-m ollama` plus env; 900 s timeouts; skip reasons; a fixture-evidence variant | live JSON files |
| ADR-25 is already taken | Doc inconsistency | Next free number; update the references (D-43) | doc review |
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
- **No new installs.** qdrant-client and httpx come from Phase 4 and Phase 13; this phase only declares dependencies. WeasyPrint is needed only in Phase 15.
- **ADR confirmation:** the ADR records R-01 and R-02, which are already decided. Nothing is blocked while it is pending.
</user_actions>

<exit_checklist>
## Exit Checklist
- **SVC-01 (I,S):** `test_job_kind_registry_complete`, `test_job_kinds_import_is_torch_free`, `test_classify_error_never_imports_torch`, `test_classify_error_legacy_codes_unchanged`, `test_torch_free_kind_skips_cuda_release`, `test_validate_scope_global_sentinel`, `test_report_pdf_without_renderer_fails_honestly`, `test_failure_codes_from_fake_scenarios`, the HTTP codes in `test_assistant_api.py`, and `KNOWN_ERROR_CODES` covering the SVC-01 list.
- **SVC-02 (I,S,R):**
  - S: `test_jobs_db_migration_adds_priority_idempotently`, `test_claim_next_orders_by_priority_then_fifo`, `test_gpu_and_cpu_lanes_run_concurrently`, `test_lease_race_single_winner`, `test_stale_holder_takeover_after_sigkill`, `test_cuda_kind_unloads_ollama_before_runner`, `test_priority_yielder_releases_and_reacquires`, `test_cli_yields_at_slide_boundary`.
  - R: `test_live_feature_job_unloads_loaded_qwen` and `test_live_followup_during_batch_cli_gets_gpu_at_slide_boundary` pass with no OOM or hang, recorded in `experiments/benchmarks/assistant_arbitration_live.json`, or are recorded BLOCKED with the missing prerequisite.
- **SVC-03 (I,S,R):**
  - S: `test_status_states` (10 states), `test_status_only_calls_get_version_tags_ps`, `test_status_cached_single_flight`, `test_preflight_maps_states_to_http_errors`, `AssistantStatusPanel.test.tsx` (10 states).
  - R: `test_live_status_cold_then_warm`.
- **SVC-04 (I,S):** `test_insight_202_poll_completed_then_200_cached`, `test_insight_concurrent_posts_single_job`, `test_followup_router_terminal_immediate_no_job`, `test_followup_cached_answer_reuse_200`, `test_evidence_chunk_licence_aware`, `test_invalid_ids_404`, `test_no_raw_output_in_any_response`, `test_response_models_have_no_raw_fields`.
- **SVC-05 (I,S):** `test_fresh_db_migrates_to_v1`, `test_reopen_idempotent_and_newer_version_refused`, `test_delete_conversation_cascades_and_returns_orphans`, `test_settings_*`; the DEV_GUIDE §Configuration table lists every D-18 key; the user confirms the `.env.example` edit.
- **SVC-06 (I,S,R):**
  - S: `test_api_import_guard_assistant_fake_components`, `test_api_import_guard_assistant_unreachable_ollama`, the extended `test_api_process_does_not_import_torch`.
  - R: `test_live_e2e_cmu1_report_and_followup` writes `experiments/benchmarks/assistant_e2e_cmu1.json`, labelled "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime".
- **Suites:** wsi_ai, backend, experiments, vitest and Playwright are green. Counts are ≥ the Phase 13 exit counts (v0.3 baseline 207 / 88 / 4 / 16 / 1) plus this phase's new tests. The exact counts are recorded in `AGENTS.md` and `docs/DEV_GUIDE.md`. `ollama` tests skip by default.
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
  - an assistant-data prune CLI;
  - SSE per-sentence streaming (V2-04, gated on EVR-03);
  - a job cancel endpoint;
  - a CPU-only LLM mode (with ≥ 32 GB RAM);
  - a Qwen3Guard input screen (V2-06);
  - multi-user authentication.
</deferred>

---

*Phase: 14-assistant-service-integration*
*Context gathered: 2026-09-28*
