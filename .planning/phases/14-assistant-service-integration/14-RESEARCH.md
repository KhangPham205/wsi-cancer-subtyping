# Phase 14: Assistant service integration - Research

**Researched:** 2026-10-22
**Domain:** FastAPI service integration of worker-side GraphRAG retrieval (Phase 12) and grounded generation (Phase 13): job lanes, GPU arbitration, assistant store, status and insight/Q&A APIs
**Confidence:** HIGH (in-repo interfaces verified by reading source this session; LOW for external web knowledge, which this phase barely needs)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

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

## Implementation Decisions

### A. Seams, consumed interfaces, import rule
- **D-01 One adapter per side, plus a Task 0 interface audit.**
  - Worker side: only `src/ai/wsi_ai/workers/assistant_jobs.py` calls Phase 12/13 pipeline entry points.
  - API side: only `src/backend/app/services/assistant_service.py` and `assistant_status.py` call Phase 13 helpers.
  - 14-01 Task 0 reads the Phase 5/10/11/12/13 SUMMARY files and records the real symbol names in `14-01-SUMMARY.md`. If a name differs, only the adapter changes.
  - Expected symbols (**UNVERIFIED** until Task 0) are listed in the CONTEXT D-01 table (Phase 5 `GpuLease`/`read_holder`/`unload_ollama_models`/`check_cuda_headroom`, Phase 11 index files/errors/registry/testing helpers, Phase 12 `RetrievalSettings.from_env` + `open_rag_index(settings, index_id, embedder=…)` + `GraphRAGRetriever`, Phase 12 `evidence_io` reader/writer, Phase 9 `INFERENCE_PIPELINE_VERSION`, Phase 13 generation symbols, Phase 10 `require_fresh_inference`/safety-texts/`useLang`). Phase 13 names follow 13-CONTEXT as of 2026-09-29; `13 D-nn` numbers refer to that draft. If a number moved, the symbol name wins.
- **D-02 Owner-module additions.** These are made only if Task 0 finds them missing. Each goes into the owner file with a test in the owner's test file; logic is never copied into Phase 14 modules. (Phase 13 items: `identity.components_for`, `GenerationRequest.sanitized` (R-35), `GenerationRequest.model_weights_sha256`, `AuditStore.finish_orphaned(job_id, error_code)`, `GenerationSettings.to_mapping()`, `OllamaProvider.probe()`, FakeProvider scenarios `offline`, `model_missing`, `digest_mismatch`, `timeout`, `raw_sentinel`. Phase 5 items: `acquire(on_wait=…)`, `GpuLease.update_holder(progress)`, `GpuLease.read_holder(lock_path)` with the `gpu-lease-holder/1` sidecar ordered clear-while-holding-flock, shared `pid_alive` from `wsi_ai.runtime.filelock` with the `job_service.py` copy deleted. Phase 12: no `allow_synthetic`/`indexes_dir=`/`knowledge_dir=`/`ollama_host=` keyword on `open_rag_index` (R-46, XR-04). Phase 11 delivers `read_chunk`, the manifest reader and `index_refs.external_reference_ids(settings)` filled by `AssistantStore.referenced_index_ids()`; the index exception classes are Phase 11's; Phase 14 defines none.)
- **D-03 Import rule (R-01, SVC-06).**
  - `FORBIDDEN_MODULES = ("torch", "torchvision", "timm", "qdrant_client", "weasyprint", "transformers", "sentence_transformers", "safetensors.torch")` must never appear in the API process's `sys.modules`.
  - Beyond the `wsi_ai` modules it imports today (features, imaging, inference, models, slide identity), the API may additionally import: `wsi_ai.workers.{job_kinds, job_store, errors, assistant_store, answer_cache, pipeline_gate}`, `wsi_ai.runtime.gpu_lease` and `wsi_ai.runtime.paths`; `wsi_ai.evidence_io` (stdlib only); the Phase 13 modules listed in D-01 (torch-free by 13 D-02); Phase 11's manifest and JSONL readers (`wsi_ai.knowledge.index_files`) and `wsi_ai.knowledge.registry`.
  - The API never imports `wsi_ai.retrieval`, `wsi_ai.workers.assistant_jobs`, `wsi_ai.workers.analysis_worker`, `wsi_ai.testing` or any embedder module. `analysis_service.py` switches to importing `JOB_FEATURE_EXTRACTION` / `JOB_INFERENCE` from `job_kinds`; `analysis_worker` re-exports them for compatibility; the import guard asserts the API no longer imports `analysis_worker` (D-40).
  - Packaging: `src/backend/pyproject.toml` changes from `wsi-ai[ml]` to `wsi-ai[ml,rag]`, because the worker it launches needs qdrant-client. This only declares the dependency; qdrant-client was installed in Phase 4. `httpx` is a core dependency of `wsi-ai` (13 D-04).
### B. Job kinds, lanes, priority (SVC-01, SVC-02; R-02)
- **D-04 New `src/ai/wsi_ai/workers/job_kinds.py`** (stdlib only): `GLOBAL_SLIDE_ID = "global"`; `LANES = ("gpu", "cpu")`; `YIELD_MIN_PRIORITY = 10`; five kinds — `feature_extraction` (gpu, 0, slide, lease+unload, torch), `inference` (gpu, 0, slide, lease+unload, torch), `insight_report` (gpu, 10, slide, lease, no unload, torch-free, runner `wsi_ai.workers.assistant_jobs:run_insight_report_job`), `insight_followup` (gpu, 20, slide, lease, torch-free, `assistant_jobs:run_insight_followup_job`), `report_pdf` (cpu, 10, slide, no lease, torch-free, `wsi_ai.reporting.job:run_report_pdf_job` — Phase 15 runner). `get_job_kind(name)` raises `UnknownJobKindError` (code `unknown_job_kind`); `kinds_for_lane(lane)`; `lane_of(job_type)` unknown → `"gpu"` (conservative); `validate_scope` (scope `"global"` <=> `slide_id == GLOBAL_SLIDE_ID`). `analysis_worker.JOB_FEATURE_EXTRACTION`, `JOB_INFERENCE`, `JOB_TYPES` stay importable as re-exports; `JOB_TYPES` becomes `tuple(JOB_KINDS)`. `kb_index_build` is not registered.
- **D-05 `jobs.sqlite3` migration v1.** The v0 `_SCHEMA` is kept unchanged. `JobStore.__init__` then calls `_migrate()` inside `BEGIN IMMEDIATE`: read `PRAGMA user_version`; if below 1 and no `priority` column, `ALTER TABLE jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 0`; `CREATE INDEX IF NOT EXISTS idx_jobs_claim ON jobs (status, priority DESC, created_at)`; `PRAGMA user_version = 1`. Above 1 raises `JobStoreVersionError`. No `lane` column; lane derives from `job_type`.
- **D-06 `JobStore` API** (generic; knows nothing about lanes): `submit(..., *, priority: int = 0)`; `claim_next(job_types=None, *, min_priority=0)` with `ORDER BY priority DESC, created_at, rowid` (FIFO within equal priority); `active_jobs(job_types=None, *, min_priority=0, statuses=("queued","running"))`; `count_by_status(job_types)`; `requeue(job_id, message)` (`running → queued`, keeps `created_at`/FIFO position, used only by D-13 deferral); `latest(dedup_key)` as reconciliation lookup; `JobRecord.priority`; `public_dict()` gains `priority`.
- **D-07 `JobService` lanes**: constructor gains `cpu_max_concurrent=1`, `worker_command`, `gpu_lock_path` (defaults to `store.db_path.parent / "gpu.lock"`), `yield_min_priority=YIELD_MIN_PRIORITY`; lane limits `{"gpu": max_concurrent, "cpu": cpu_max_concurrent}`; `_procs`/`_orphans` keyed by `(proc, log, lane)`; `_dispatch()` loops over `LANES` with `claim_next(kinds_for_lane(lane), min_priority=m)` where for gpu `m = yield_min_priority` while `read_holder` shows a live `holder_kind="cli"` holder else 0 (no priority inversion); dispatcher heartbeat `<jobs_dir>/dispatcher.json` (`job-dispatcher/1`, ≤ every 2 s, deleted on stop only if own pid); `submit()` validates via `get_job_kind` + `validate_scope` and passes `kind.priority`; `start()` fails queued jobs of unregistered kinds with `unknown_job_kind`; `active_count(lane)` added; running jobs never pre-empted; `main.py` passes `cpu_max_concurrent=settings.ai_max_concurrent_cpu_jobs`.
- **D-08 `JobInfo`** gains `priority: int = 0` and `lane: Literal["gpu","cpu"] | None = None`; TypeScript `JobInfo` gains optional `priority?`/`lane?`. AnalysisPanel behaviour unchanged (filters by `job_type`).

### C. Worker execution (SVC-01)
- **D-09 Registry dispatch.** `run_job` resolves `get_job_kind(job.job_type).runner` via `importlib` and calls `fn({**job.spec, "_job_id": job.job_id}, progress)`; legacy runners ignore `_job_id`; assistant runners pass it as `GenerationRequest.job_id`. `report_pdf` with missing `wsi_ai.reporting`/`weasyprint` → `ReportRendererUnavailableError` (`report_renderer_unavailable`).
- **D-10 Torch guard and import-free classification.** `finally` becomes `if "torch" in sys.modules: release_cuda_memory()`. `classify_error(exc, *, torch_free=False)` order: (1) `error_code` attr if in `KNOWN_ERROR_CODES` (Phase 11/12 index exceptions map with `.reason` logged/stored); (2) `wsi_ai.generation.errors.error_code_for` only if already in `sys.modules`; (3) legacy table built only from already-imported modules; (4) openslide only if imported; (5) `FileNotFoundError`/`PermissionError` → `file_unavailable`; (6) `internal_error`. Torch-free kinds always use `PUBLIC_MESSAGES[code]`; worker log records code + exception type + `traceback.format_tb` frames only, never `str(exc)`/question/evidence/LLM text.
- **D-11 New `src/ai/wsi_ai/workers/errors.py`** (stdlib only): `KNOWN_ERROR_CODES`, `PUBLIC_MESSAGES` (fixed EN, no interpolation), `UnknownJobKindError`, `ReportRendererUnavailableError`, `IdentityMismatchError`, `InferencePipelineStaleError` (`inference_pipeline_stale`, R-47). Defines no index exception class (XR-10, R-46 — Phase 11's classes, re-exported by Phase 12, classify via `error_code`). Safety refusal is outcome `refused` with HTTP 200, never an error. Error-code table per CONTEXT (P13 LLM codes, P11 index codes with reasons, `inference_pipeline_stale`, `gpu_busy`, `path_config` with fixed no-path message, `stale_inference`, P14 codes).
- **D-12 Progress.** `ThrottledProgress.__call__` becomes None-safe (completion check only for ints). Stages: every job `starting` then `waiting_gpu` (`done=None, total=None`; holder progress only in `message`); torch kinds add `unloading_llm`, `checking_vram`; LLM kinds `retrieving → loading_model → generating` (`total=None`, no UI percentage) `→ validating → persisting`. Exit logs `job_finished code=<c> torch_loaded=<bool>`.

### D. GPU arbitration (SVC-02; R-02)
- **D-13 Lease taken centrally in `main()`**, after the claimed-status check, before `run_job`. One lock file (R-25): `GpuLease(Path(args.db).resolve().parent / "gpu.lock", holder_kind="job", ...)`. Phase 5 jobs-dir guard stays first (relative `WSI_JOBS_DIR` or DB outside `jobs_dir()` → `path_config`, lease never acquired). `acquire(timeout_s=spec.get("gpu_lease_wait_s", 1800), on_wait=…)` with `waiting_gpu` updates every 2 s. Low-priority deferral: `kind.priority < YIELD_MIN_PRIORITY` + live CLI holder + queued gpu job ≥ 10 → `store.requeue` + exit 0 + `job_deferred` log. Timeout → `gpu_busy`. Lease held regardless of device. Startup logs one-time WARNING `gpu_lock_divergent` when `resolved_jobs_dir/"gpu.lock" != gpu_lock_path()` (log only, never in responses).
- **D-14 Ollama unload and headroom** for `unloads_ollama` kinds, order R-26 (lease → unload → headroom → runner CUDA init), after lease before runner. Stages `unloading_llm`/`checking_vram`; `unload_ollama_models(host)`; torch-free `check_cuda_headroom(required_bytes)` unless device `cpu`; `auto` decides on device string + `torch.cuda.is_available()` only (no context). Still short → `gpu_busy` before any CUDA context. Host from `spec["ollama_host"]` → `WSI_OLLAMA_HOST` → loopback default. Unreachable Ollama → log `ollama_unreachable_skip_unload`, continue. Foreign models unloaded too with warning (default; user decision). Never a CPU fallback. Specs gain `ollama_host`, `gpu_lease_wait_s`.
- **D-15 LLM job order** (R-02): lease → `provider.verify_model()` → `open_rag_index` on pinned `index_id` + hydrate `:memory:` → bge-m3 query embedding on CPU (`num_gpu:0`, `keep_alive:0`) → Qwen chat + repair (`keep_alive "10m"`) → persist → release (next torch job unloads Qwen).
- **D-16 Cooperative yield.** New torch-free `src/ai/wsi_ai/runtime/lease_yield.py` (`YieldPolicy` defaults `min_priority=10`, `poll_s=1.0`, `max_yield_s=3600`, `reacquire_timeout_s=3600`, `dispatcher_fresh_s=10`; `YieldEvent` with `yielded|skipped`, reasons `already_yielded|no_live_dispatcher|dead_worker`; `PriorityYielder` with injectable `is_alive/sleep/clock`, `pending()`, `maybe_yield(boundary)`, `events`). `pending()` ignores stale rows (running only with live pid; queued only with fresh live dispatcher heartbeat). At most one yield per job_id. Yield order: `on_release()` (CLI drops encoder via `EncoderSlot`: `del` + `gc.collect()` + `torch.cuda.empty_cache()`) → `lease.release()` (sidecar cleared first) → poll to `max_yield_s` → reacquire → `on_reacquire()` (R-26: unload → headroom → `slot.reload()` offline). `prepare_features.py` gains `--yield-to-jobs/--no-yield-to-jobs` (default on), `--jobs-db` (default `paths.jobs_dir()/"jobs.sqlite3"`), `--yield-min-priority 10` (plus `--gpu-lock`/`--gpu-lease` if Phase 5 did not add them); defaults never CWD-dependent; prints absolute paths; summary JSON records `gpu_lock_path`/`jobs_db_path`/`yields`. Hook runs per slide boundary with `lease.update_holder(progress)`. Priority-0 jobs never trigger a yield and stay `queued` while a CLI holds the lease.
- **D-17 Test isolation (R-40; Phase 14 owns `src/backend`).** One builder `src/backend/tests/settings_factory.py::make_test_settings(tmp_path, data_dir, **overrides)` (+ `settings_kwargs` for subprocesses) sets every directory (processed, models, encoders, jobs, assistant, audit, indexes, knowledge fixture copy) under tmp; `ollama_host=http://127.0.0.1:9`; reviewed read-only exception `encoder_weights_dir=REAL_WEIGHTS` only for `requires_weights`/live tests. Session autouse fixture in both conftests snapshots real `data/assistant/` + `data/jobs/` (listing, mtimes, read-only row-count/max-rowid fingerprints; excludes `dispatcher.json`, `gpu.lock*`, `logs/`) and fails the session on change. Autouse env `WSI_OLLAMA_HOST=http://127.0.0.1:9`, `WSI_JOBS_DIR=<tmp>`, strips inherited `WSI_ALLOW_SYNTHETIC_CORPUS` except `ollama`-marked tests. One stdlib fake Ollama `src/ai/wsi_ai/testing/fake_ollama.py` (+ `lease_scripts` CLI beside it) shared by both suites.
### E. Settings (SVC-05)
- **D-18 `app/core/config.py` new block after the AI block.** Phase 13-owned keys keep Phase 13 env names (13 D-05); Phase 14-only keys never start with `WSI_LLM_`/`WSI_OLLAMA_`. Keys/defaults: `WSI_ASSISTANT_ENABLED=true`; `WSI_ASSISTANT_DIR=<data_root/"assistant">` (R-42); `WSI_AUDIT_DB=<assistant>/audit.sqlite3` / `WSI_AUDIT_STORE_RAW=true` (P13 names); `WSI_KNOWLEDGE_DIR=paths.knowledge_dir()`; `WSI_INDEXES_DIR=paths.rag_indexes_dir()`; `WSI_RAG_INDEX_ID` unset (pin overriding `active.json`); `WSI_RETRIEVER=graphrag` (`graphrag|fixture`); `WSI_ALLOW_SYNTHETIC_CORPUS=false` (only `"1"` true; test/eval only; requires `allow_fake_llm`; reaches workers only via `JobService(worker_env=…)` child env, never a spec key); `WSI_ASSISTANT_QUERY_EMBEDDER=ollama` (`ollama|fake`; must match manifest; `fake` needs both test flags); `WSI_JOBS_DIR` unchanged semantics (absolute when customised); `WSI_LLM_PROVIDER=ollama` / `WSI_LLM_FAKE_SCENARIO=normal`; `WSI_ALLOW_FAKE_LLM=false`; `WSI_OLLAMA_HOST=http://127.0.0.1:11434` (loopback only); `WSI_LLM_MODEL=qwen2.5:7b-instruct-q4_K_M` (must be an `LLM_SPECS` key); `WSI_LLM_NUM_CTX=8192`, `NUM_THREAD` unset, `KEEP_ALIVE=10m`; repair caps 2/1; `NUM_PREDICT` 700/400; timeouts 180/60/300; `WSI_ASSISTANT_STATUS_TTL_S=5`; `WSI_OLLAMA_PROBE_TIMEOUT_S=1.0` (P13 name); `WSI_GPU_LEASE_WAIT_S=1800`; `WSI_AI_MAX_CONCURRENT_CPU_JOBS=1`; `WSI_QA_MAX_TURNS=30` / `WSI_QA_MAX_QUESTION_CHARS=500`. Path policy (R-42): four new path settings default from helpers, `expanduser()` then must-be-absolute else `PathConfigError`; existing fields keep CWD-relative defaults; backend passes absolute paths to workers; no `allow_fixture_evidence` setting (R-45).
- **D-19 Validators and generation mapping.** `model_validator(mode="after")` refuses startup when: fake provider/fixture retriever without `allow_fake_llm`; synthetic corpus without `allow_fake_llm` (R-32); fake query embedder without both flags; `assistant_enabled` with `ai_max_concurrent_jobs != 1`; `llm_model` not in `LLM_SPECS`; repair caps above 2/1; non-loopback `ollama_host`. `Settings.generation_env()` maps to Phase 13 env names; API builds `GenerationSettings.from_env(generation_env())` once; job specs carry `spec["llm"] = gs.to_mapping()` and workers rebuild via `from_mapping` (identity parity; workers never read generation env). `spec["query_embedder"]` travels in spec; synthetic-corpus switch does not. `allow_synthetic_models` admits synthetic inferences (watermarked `SYNTHETIC-TESTED`); `allow_fake_llm` admits doubles (implies fixture evidence); production never sets `allow_fixture_evidence` (R-45). New properties: `assistant_db_path`, `resolved_assistant_dir`, `resolved_indexes_dir`, `resolved_knowledge_dir`, `resolved_audit_db`, `gpu_lock_path`, `pipeline_test_mode`.
- **D-20 Documentation.** DEV_GUIDE §Configuration lists every D-18 key; §Troubleshooting gains rows per new code + `gpu_lock_divergent` + R-40 guard; `.env.example` edited by the user (agent deny rule).

### F. Assistant store and artifacts (SVC-05)
- **D-21 `src/ai/wsi_ai/workers/assistant_store.py`** (stdlib only), `AssistantStore(db_path)`: short-lived WAL connections, `busy_timeout=30000`, `BEGIN IMMEDIATE`, `PRAGMA foreign_keys=ON`; `MIGRATIONS = [(1, SCHEMA_V1)]` under `PRAGMA user_version`; newer version → `AssistantStoreVersionError`, loud startup failure. Phase 15 appends `(2, reports DDL)`; no `reports` table here. Methods: `upsert_insight_queued`, `mark_insight`, `get_insight`, `latest_insight(inference_id, language)`, `get_or_create_conversation`, `add_turn`, `get_turn`, `turns`, `active_turn`, `complete_turns_for_answer`, `fail_turns_for_answer`, `delete_conversation → orphaned answer_ids`, `referenced_index_ids`, `active_rows`.
- **D-22 `SCHEMA_V1`**: `insights` (`insight_id` PK, `inference_id`, `slide_id`, `model_id`, `language en|vi`, `index_id`, `status queued|running|completed|failed`, `job_id`, `request_id`, `outcome generated|repaired|fallback|refused`, `error_code`, `error_message`, `synthetic`, `honesty_level`, `identity_json`, `answer_sha256` (sha of `answer.json`, `read_answer`'s `expected_sha256`), timestamps + index on `(inference_id, language, created_at)`); `conversations` (`conversation_id` PK, `inference_id`, `slide_id`, `language`, timestamps, unique `(inference_id, language)`); `qa_turns` (`qa_id` PK, `conversation_id` FK cascade, `turn_index`, `question_text` = sanitised+PII-redacted, `question_id_text`, `question_sha256` of RAW, `redactions`, `truncated`, `sanitized_json` full serialisation (R-35; raw sha, never raw text), `suggested_key`, `answer_id`, `route_category`, `route_urgent`, `router_version`, `injection_flags_json`, `index_id`, status/job/outcome/error/synthetic/honesty/`answer_sha256` columns, timestamps, unique `(conversation_id, turn_index)`, index on `(answer_id, status)`). No raw-output column anywhere (raw LLM text only in gated audit row; API never reads it). Raw question text never stored. Worker rebuilds `SanitizedQuestion` from `sanitized_json`, never re-sanitises.
- **D-23 IDs** (R-17, `^prefix_[0-9a-f]{16}$`): `ins_`/`ans_` deterministic from Phase 13 identity (`index_id` = pin → `active.json` → FixtureRetriever identity); `conv_`/`qa_` random (`uuid4().hex[:16]`). Patterns in `assistant_store`; `idx_`/`chk_` from Phase 11. Malformed path ID → 404 (like `get_job`).
- **D-24 Artifacts.** Torch-free `src/ai/wsi_ai/workers/answer_cache.py::FileAnswerCache(root=<processed>/<slide_id>/insights)` implements Phase 13's `AnswerCache` protocol (`get`, `put(..., *, evidence_sha256)`, `delete`, `read_answer(*, expected_sha256=None)` for Phase 15). Layout `<root>/<ins_|ans_>/{answer.json, evidence.json, identity.json}`, atomic via tmp dir + `os.replace`. `evidence.json` ONLY through `wsi_ai.evidence_io`: `put` requires `write_evidence_json`'s returned sha == passed `evidence_sha256` (== audit `evidence_packs_sha256`), re-reads via `read_evidence_json(expected_sha256=…)`, mismatch aborts publish (`artifact_missing`); canonical intent order `summary, next_steps, follow_up`. Router-terminal: API calls `cache.put` itself, no `evidence.json`. Reads: `cache.get(id, IdentityComponents(**row.identity_json))` + `AnswerContract.model_validate`; miss/mismatch → `failed/artifact_missing`, next POST regenerates. `read_answer`'s `expected_sha256` = row's `answer_sha256` (same completing transaction).
- **D-25 Delete and prune.** `DELETE` returns 409 `turn_in_progress` while active; else cascade-deletes conversation+turns and `FileAnswerCache.delete`s unreferenced `ans_`; insights untouched. Audit keeps redacted question (R-18). `index prune` keeps `referenced_index_ids()` (insights+turns) via `index_refs.external_reference_ids` hook.
- **D-26 Reconciliation.** On every read of queued/running rows: locate job by dedup key via `jobs.latest(insight_id|answer_id)` (row with NULL `job_id` younger than 30 s = pending, never missing); failed/missing job → row failed + `AuditStore.finish_orphaned(job_id, "interrupted")`; completed job + incomplete row → complete from artifact or `artifact_missing`. `AssistantService.reconcile_all()` once in lifespan after `job_service.start()`. Failed results never cached.
### G. API (SVC-04; all under `/api`, opaque IDs only)
- **D-27 Routes** in `src/backend/app/api/routes/assistant.py` (names match Phase 15 D-02): `GET /assistant/status`, `GET /assistant/safety-texts`, `GET /assistant/suggested-questions`, `POST /inference/{id}/insight` (200 cached / 202 queued·running), `GET /inference/{id}/insight` (current-identity row else latest with `is_current:false`; never generates — Q-H), `GET /insights/{id}` + `GET /qa/{id}` (polling), `POST /inference/{id}/followups` (200 router/cached / 202 job), conversation get pair (empty → `conversation_id:null, turns:[]`), `DELETE /conversations/{id}` (204/409), `GET /evidence/{index_id}/chunks/{chunk_id}`.
- **D-28 Insight creation** (`AssistantService.create_insight`): (1) `INFERENCE_ID_PATTERN` else 404; `require_fresh_inference` (+ `resolve_inference` fallback only if absent); (2) staleness → 409 `stale_inference`, then the R-47 gate via new stdlib torch-free `src/ai/wsi_ai/workers/pipeline_gate.py::require_current_pipeline(result, *, test_mode)` → 409 `inference_pipeline_stale` when `model_provenance == PROVENANCE_TRAINED` and (`pipeline_version != INFERENCE_PIPELINE_VERSION` (missing = stale) or running version < `MIN_PERSISTABLE_PIPELINE_VERSION = "1.1.0"`); synthetic/test-mode exempt + watermarked; single helper `pipeline_test_mode(llm_provider, retriever, allow_fake_llm)` (true only with `allow_fake_llm` + fake/fixture) exposed as `Settings.pipeline_test_mode`, carried as `spec["pipeline_test_mode"]`, reused by Phase 15; gate runs BEFORE cache lookup (no row/turn/artifact/audit/job on refusal) except router-terminal template answers (crisis/urgent-only/dosage/prognosis/out-of-scope) which persist even for stale inferences, and `urgent_first` LLM routes degrade to the urgent-only template (never block emergency guidance); after 09-02 every 1.0.0 real inference must be re-run; tests read Phase 9's `inference_pipeline_versions.json` fixture (1.0.0 real → 409; 1.1.0 → persist; synthetic → exempt+watermarked); (3) synthetic without `allow_synthetic_models` → 409 `synthetic_model_refused` (before registry); (4) `load_contract` else 404 `model_unavailable`; (5) `ins_` via `components_for` (pin/`active.json` file read, no Ollama); (6) completed+valid artifact → 200 even with LLM/index down; active row with live job → 202; (7) else preflight (D-38), upsert `queued`, `jobs.submit("insight_report", slide_id, dedup_key=insight_id, spec)` → 202. Internal spec (never exposed): kind_version, ids, slide_path, expected_slide_version, language, index_id, model ids + weights sha, absolute dirs, assistant/audit DBs, retriever, `llm` mapping, flags, `pipeline_test_mode`, query_embedder, ollama_host, gpu_lease_wait_s; no `allow_synthetic_corpus`, no `allow_fixture_evidence`. Job result holds pointers only. Nothing auto-submits (Q-H).
- **D-29 Follow-up** (`AssistantService.ask`): D-28 steps 1–4 except R-47 gate moves post-routing (terminal → answer+persist regardless of pipeline_version, recording it in the turn; else gate before cache lookup; `urgent_first` LLM on stale → urgent-only template). NFC length > 500 → 422 `question_too_long` (pydantic bound 2000); `sanitize_question` once (`EmptyQuestionError` → 422), `route_question`; persist `SanitizedQuestion` in turn. Conversation per (inference, language); ≥ max turns → 409; active turn → 409. Terminal → `answer_router_terminal(sanitized=sq, …)` (zero provider calls) + `cache.put` + completed turn → 200 `refused`, served even with LLM/index down. Non-terminal → `ans_` via `components_for(question_id_text=sq.id_text)`; cached+valid → 200; else preflight + queued turn + `jobs.submit("insight_followup", …, spec{qa_id, answer_id})` → 202 (spec never holds question text; worker reads turn row); `urgent_first` 202 carries `urgent_notice`. Worker completes all turns sharing `answer_id`. Follow-ups stateless (no history).
- **D-30 Runners** in `assistant_jobs.py` (torch-free/qdrant-free import; heavy imports in functions): `run_insight_report_job` / `run_insight_followup_job`: (1) `GenerationSettings.from_mapping(spec["llm"])`; (2) rows → running; (3) reload result, slide-stale → `stale_inference`, then `require_current_pipeline(test_mode=spec["pipeline_test_mode"])` before `run_generation` (cache hits included); (4) build provider / retriever (`FixtureRetriever` or production adapter over `open_rag_index` with `RetrievalSettings.from_env(os.environ, indexes_dir=…, knowledge_dir=…, ollama_host=…)` from absolute spec dirs + `embedder=FakeHashEmbedder|None`; synthetic switch only from worker env; explicit `index_id` pin; manifest/provider mismatch → `index_incompatible`; Phase 11 exception classes via `error_code`/`.reason`; no old call shape, never Phase 11's opener directly) / `SafetyEngine("rules_v1")` + texts + glossary / attribution resolver / `AuditStore` + `FileAnswerCache`; (5) `run_generation(GenerationRequest(kind, language, inference_result, sanitized=<rebuilt>, suggested_key, job_id=_job_id, slide_id, allow_synthetic, allow_fake_llm, model_weights_sha256), …)` — never `allow_fixture_evidence` (R-45), never re-sanitise (R-35); insight has question/sanitized None; (6) assert `outcome.answer_id == spec id` else `identity_mismatch`; (7) `persisting`: pipeline's own `put` published artifacts with checksum parity; rows completed with outcome/request_id/honesty/identity/`answer_sha256`; return pointers. Exceptions → rows failed via `classify_error(torch_free=True)` + re-raise. API/worker `ans_` parity by construction (`sq.id_text`).
- **D-31 Evidence chunk.** Validate `idx_`/`chk_`; open only `<indexes_dir>/<index_id>` with completed manifest (non-active allowed; fixture mode → 404). Synthetic-chunk indexes served only with `allow_synthetic_corpus` else 404; every response carries `fixture: bool`. Phase 11 reader + 4-index LRU; attribution from `RegistrySnapshotResolver`. Response fields per CONTEXT (https-only url else null; `snippet_withheld:"grounding_only"` when not displayable; VI-only `translation_notice`; `source_status` from live `sources.yaml`). Unknown IDs → 404 `evidence_not_found`.
- **D-32 Texts** (R-21, single source). `GET /assistant/safety-texts` → `{lang, sets[{name, version, sha256, review_status}], texts, unverified_keys}` merged from `TEXT_SETS = ("safety_texts.v1", "assistant_ui.v1")` via Phase 13 loaders; Phase 10 handler switched to this service (exactly one route); key in two sets = startup `TextSetConflictError`; identity hashes only `safety_texts.v1`. New `assistant_ui.v1.{en,vi}.yaml` holds `assistant.status.{server_unreachable, unsupported_version, model_missing, digest_mismatch, busy_gpu, ready_cold, ready_warm, index_missing, index_incompatible, assistant_disabled}` (EN per GENERATION §2.7/REPORT-UI §3.4; VI UNVERIFIED). Key ownership: `assistant.status.*` = Phase 14 (backend/status message); `assistant.reason.*` = Phase 15 (frontend). `path_config` + `inference_pipeline_stale` get `PUBLIC_MESSAGES` EN entries + DEV_GUIDE rows + handoff for `assistant.reason.*` keys; neither is a status `reasons[]` entry. `GET /assistant/suggested-questions` order: `next_steps`, `tests`, `subtype_meaning`, `heatmap_meaning`, `reliability`, `specialist`; all 12 EN+VI entries route non-terminal.
- **D-33 Response schemas** in `schemas/assistant.py`, all `extra="forbid"` (InsightRequest/FollowupRequest with `suggested_key ^[a-z_]{1,32}$` nulled when unserved/InsightResponse/QATurnResponse/ConversationResponse/EvidenceChunkResponse/SuggestedQuestion/SafetyTextsResponse/AssistantStatusResponse; `answer` = Phase 13 `AnswerContract` unchanged; `stage`/`tokens_out` from job record). Triple no-raw guarantee: (a) schema walk with anchored field-name ban + reviewed allowlist (`prompt_set_version`, `prompt_template`, `prompt_templates`, `kg_path`, each comment-justified; new entries need SUMMARY review note; never change Phase 13 contract); (b) runtime `raw_sentinel` (present in audit, absent from every response/job/log); (c) `scan_public_payload` over every test-received body (no PATH_LIKE/BARCODE/UUID; INTERNAL_ID only for free text; URLs only in citation/attribution; no ad-hoc slash check).
- **D-34 HTTP errors** appended after `errors.py:129-131` (`WsiError` pattern; body `{error:{code,detail}}`): 503 `llm_unavailable|llm_unsupported_version|llm_model_missing|llm_digest_mismatch|index_unavailable|index_incompatible|assistant_disabled`; 409 `synthetic_model_refused|conversation_limit_reached|turn_in_progress|inference_pipeline_stale`; 422 `question_too_long|question_empty`; 404 `insight_not_found|qa_not_found|conversation_not_found|evidence_not_found`. `…HttpError` suffix distinguishes backend wrappers from Phase 11/`workers.errors` classes. Rule: 503 = dependency not ready; 409 = request-state conflict. `stale_inference` (409) reused from Phase 10.
- **D-35 Wiring.** `deps.py` gains `get_assistant_service`/`get_assistant_status_service`. Lifespan after `main.py:70`: `AssistantStore` (migrations) + text-set conflict check → `LLMStatusService` → `AssistantService` → after `job_service.start()`, `reconcile_all()` → one-time `gpu_lock_divergent` check. `JobService(gpu_lock_path=settings.gpu_lock_path, yield_min_priority=…)`. Close status HTTP client first in `finally`. No Ollama contact at startup. CORS gains `"DELETE"`; router included after `:96`. `assistant_enabled=false` → 503 `assistant_disabled` on generation/Q&A/evidence; status+texts still answer.

### H. Assistant status (SVC-03)
- **D-36 `assistant_status.py::LLMStatusService(settings, job_store)`**: single Phase 13 `probe()` — only `GET /api/version|/api/tags|/api/ps` with `WSI_OLLAMA_PROBE_TIMEOUT_S`; never POST/chat/generate/embed/pull. Cached `assistant_status_ttl_s` behind single-flight lock. `llm.state` precedence: `server_unreachable > unsupported_version > model_missing > digest_mismatch > busy_gpu > ready_warm|ready_cold`. `busy_gpu` = torch-kind job or CLI holder (not an error; LLM-job holder keeps `ready_*` + `gpu.state=busy_llm_job`). Embedder check vs manifest in `/api/tags`; index check manifest-level only (states `ready|missing|empty|corrupt|incompatible`; reason codes per CONTEXT). Fake provider follows scenario. Queue counts via `count_by_status`.
- **D-37 Contract `assistant-status/1`** per the CONTEXT JSON shape (schema_version, enabled, checked_at, cache_ttl_s, lang, llm{provider/model/state/digests/server_version/loaded/size_vram/other_models_loaded/busy}, embedder, index{state/reason/index_id/kg_version/chunk_count/doc_count/languages/built_at}, gpu{state/holder}, queue, languages, ruleset_version, versions{router/prompts/glossary/texts/generation/`inference_pipeline`}, test_mode, can_generate, reasons[], message{key/text/unverified/admin_hint}). `versions.inference_pipeline` = running version (status field only; `can_generate` ignores it). `gpu.state ∈ free|busy_torch_job|busy_llm_job|busy_cli`. `reasons[]` ⊆ D-38 preflight codes in `llm.state` precedence order. Phase 15 deltas recorded in 14-03-SUMMARY (index `corrupt` not `index_invalid`, no `stale`; `assistant_disabled` with `enabled:false`; `message.key ∈ assistant.status.*`). `can_generate` ⟺ reasons empty. `admin_hint` (`ollama pull <tag>`) only for `model_missing`. No host/port/path/PID in response.
- **D-38 Preflight mapping** (cached snapshot; only when a job must be submitted — terminal/cached skip it; worker repeats checks): disabled → 503 `assistant_disabled`; `server_unreachable` → `llm_unavailable`; `unsupported_version` → `llm_unsupported_version`; `model_missing` → `llm_model_missing`; `digest_mismatch` → `llm_digest_mismatch`; index missing/empty → `index_unavailable`; corrupt/incompatible → `index_incompatible`; `busy_gpu`/`ready_cold` → 202 queued. Failures create no job.
- **D-39 Minimal UI** (no generation UI): `features/assistant/{types.ts, statusModel.ts, AssistantStatusPanel.tsx}`, `services/assistantApi.ts` (`getAssistantStatus`); export `jsonOrThrow`/`postJson` from `api.ts`, reuse `ApiError`. Panel mounts in Screening tab `assistantSlot` (`data-testid="assistant-status"`), polls every 5 s while visible, renders `message.text` with `lang` + `data-unverified`, `admin_hint` only in `<details>`, busy purpose + `progress_pct`. `types.ts`/`assistantApi.ts` are Phase 15 seam files.

### I. Tests, markers, live runs (SVC-06)
- **D-40 Import guard.** New `test_import_guard.py` defines `FORBIDDEN_MODULES`; existing `test_api_process_does_not_import_torch` switches to it (+ D-17 factory kwargs in tmp); every guard also asserts absence of `analysis_worker`, `assistant_jobs`, `wsi_ai.retrieval`, `wsi_ai.testing`; Phase 10 GET routes stay in the guarded app; per-route subprocess tests in configs (a) fake/fixture/synthetic and (b) dead-port real provider; `test_job_kinds_import_is_torch_free` in clean subprocess (ai conftest imports torch).
- **D-41 Markers (R-33).** Backend pyproject gains `ollama` marker + `addopts -m 'not ollama'`; Phase 13 owns `src/ai` (14-01 adds if Task 0 finds it missing). Live files use `pytestmark = pytest.mark.ollama`, skip naming the missing prerequisite (digests, active index, CMU-1, resnet weights, CUDA); `WSI_RUN_OLLAMA_TESTS` at most secondary.
- **D-42 Live runs.** One atomic JSON per test with `honesty_level`: ai-side unload test → `assistant_arbitration_live_unload.json`; backend yield test → `assistant_arbitration_live_yield.json` (VRAM before/after, unload ms, lease wait, RSS, `SwapFree` before/after, OOM count). Yield bounds (E): CLI `memory_reserved()` ≤ 64 MiB after release; process VRAM ≤ 600 MiB; `SwapFree` drop ≤ 256 MiB else FAIL (`swap_exceeded`); follow-up acquires lease after `yields[0]` within slide-time + 30 s. E2E `test_live_e2e_cmu1_report_and_followup`: CMU-1 16-patch ROI + resnet features, synthetic checkpoint with real task id/labels + `synthetic_test_fixture` provenance, real Ollama + read-only real index, `allow_synthetic_models=True`, no fake/fixture/synthetic-corpus flags, all-tmp dirs; insight EN (≤900 s poll, outcome ∈ generated/repaired/fallback, cites resolve, watermark first, audit `SYNTHETIC-TESTED`) + recommended-tests follow-up + EN/VI dosage → 200 `refused`; output `$WSI_E2E_REPORT` with honesty `"SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime"`; fixture variant + BLOCKED note without a real index.

### J. Architecture record
- **D-43 ADR** "Assistant workloads are lane-scheduled worker jobs" (lanes/priorities, Q&A job+polling no streaming (R-01), flock+unload+yield (R-02), router-terminal in API, foreign-model unload policy). Number ADR-25 (reserved); if taken, next free number + update ROADMAP 14-03 line and REQUIREMENTS DOC-02 reference.

### Claude's Discretion
- Internal helper names beyond those listed, and the internal split of `assistant_service.py`.
- The evidence reader's LRU size and eviction.
- The fake-Ollama server internals.
- The exact EN wording of `PUBLIC_MESSAGES` and `assistant_ui.v1` (non-leaking, GENERATION §2.7 meaning).
- The status panel's markup (no new dependencies; axe-clean).
- Whether `PriorityYielder` is also wired between folds in `run_cv.py`/`run_ablation.py`: add it only if trivial.
- Test file splitting, provided the named tests exist.
- The dispatcher heartbeat interval (≤ 2 s) and freshness threshold (default 10 s), and the `EncoderSlot` shape. The D-42 VRAM and swap bounds may be retuned **only** from Phase 4 measurements, and the change must be recorded in the SUMMARY.

### Deferred Ideas (OUT OF SCOPE)
- **Phase 15:** the `report_pdf` runner, assistant-store migration v2 (`reports`), report endpoints; AnswerRenderer/EvidenceDrawer/QAChat/Insight UX extending `features/assistant/types.ts` and `services/assistantApi.ts`; `report_ui.v1` text set; Playwright seeding script; VI clinical review (UI-05).
- **Phase 17:** benchmarks P1–P9 (P5 tile latency during LLM, P6 policy comparison; "CPU-only LLM"/"no arbitration" are experiment toggles only, no production switch).
- **Phase 18 / v2:** `kb_index_build` job kind; yield in `run_cv.py`/`run_ablation.py` unless trivial here; exit-and-resume yield mode (only if D-42 swap bound fails); assistant-data prune CLI; SSE per-sentence streaming (V2-04, gated on EVR-03); job cancel endpoint; CPU-only LLM mode (≥ 32 GB RAM); Qwen3Guard input screen (V2-06); multi-user authentication.
</user_constraints>

## Summary

Phase 14 turns the Phase 12 retriever and Phase 13 generation pipeline into first-class app workloads behind the same worker-job pattern Phase 3 established: the FastAPI process validates, enqueues and reads persisted results, while all heavy work (Ollama chat/embed, Qdrant hydration, CUDA) runs in worker subprocesses that hold the Phase 5 `GpuLease`. The CONTEXT (14-CONTEXT.md, reconciled 2026-09-29 with SUMMARY R-41..R-51) is unusually complete: it names every file, symbol, test and error code across three plans (14-01 lanes/arbitration, 14-02 store/API, 14-03 status/E2E/ADR-25).

Verification this session found the dependency landscape is better than CONTEXT assumes: `INFERENCE_PIPELINE_VERSION` is already `"1.1.0"` (`src/ai/wsi_ai/inference/results.py:31`), so the R-47 partial gate on 09-02 is SATISFIED and 14-02 task 7 can run immediately. All Phase 13 D-02 owner-module additions (`GenerationRequest.sanitized`/`job_id`/`model_weights_sha256`/`allow_fixture_evidence`, `GenerationSettings.to_mapping()`, `AuditStore.finish_orphaned()`, `OllamaProvider.probe()`) and the `RetrievalSettings.from_env` + `open_rag_index(settings, index_id, embedder=…)` R-46 call shape are present. `assistantSlot` exists in the Screening tab, `suggested_questions.v1.yaml` exists, and the real index `idx_8cf237528cb333ff` is active. Confirmed gaps that plans must build: no `priority` column / lane logic anywhere (`claim_next()` takes no args), no `ThrottledProgress` None-safety, backend `config.py` has only `allow_synthetic_models`, backend pyproject has no `ollama` marker, and no assistant store/jobs/cache/gate modules exist. This host cannot run the R-level live tests: no slides in `data/raw/`, no `data/models/`, Qwen not pulled (only `bge-m3` present), Ollama stopped.

**Primary recommendation:** Execute plans in order 14-01 → 14-02 → 14-03 exactly as CONTEXT specifies (Task 0 interface audit first, since CONTEXT's file:line pins predate Phases 11–13 landing); treat every `[VERIFIED]` symbol table below as the audit's starting point, run 14-02 task 7 without waiting (09-02 gate already satisfied), and record all live Ollama/GPU work as human-gated BLOCKED checkpoints until the user pulls Qwen and provides slides.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Job lanes, priority claim, dispatcher heartbeat | API / Backend (`JobService`, `JobStore`) | — | Scheduling is backend orchestration; workers never schedule |
| GPU mutual exclusion, Ollama unload, headroom | Worker process + batch CLIs (`GpuLease`, `PriorityYielder`) | Backend (CLI-aware claim threshold only) | Lease is held by GPU consumers; backend only avoids claiming low-priority work while a CLI holds it |
| Retrieval + generation execution | Worker process (`assistant_jobs.py` only) | — | R-01: heavy imports never enter the FastAPI process |
| Insight/follow-up/conversation/evidence/status APIs | API / Backend (`assistant_service.py`, `assistant_status.py`) | — | Validation, deterministic router-terminal answers, preflight, persisted-result reads |
| Assistant + audit persistence | Storage (`assistant.sqlite3`, `audit.sqlite3`, `FileAnswerCache` artifacts) | — | Migrations with `PRAGMA user_version`; audit append-only |
| Status panel, polling, message rendering | Browser / Client (`AssistantStatusPanel.tsx`) | API (serves `message.text`) | UI renders backend-owned texts, never authors them |
| Cooperative yield at slide boundaries | Batch CLI (`prepare_features.py`) | Backend (dispatcher heartbeat as liveness signal) | Only the CLI can drop its encoder and release its lease |


<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SVC-01 | New job kinds `insight_report`, `insight_followup`, `report_pdf` with lazy imports, `sys.modules`-guarded torch release, new error codes, sentinel `slide_id` | Registry pattern (D-04/D-09), torch guard + import-free `classify_error` (D-10), `workers/errors.py` code table (D-11), progress None-safety (D-12); all symbols verified present except the new modules |
| SVC-02 | `gpu`/`cpu` lanes (max 1 each), `priority` migration, lease holding, Ollama unload first, batch CLI yield at slide boundaries, lease-race + stale-takeover tests | Lane claim + CLI-aware threshold + heartbeat (D-07), central lease + deferral (D-13), R-26 unload/headroom order (D-14), `PriorityYielder` + `EncoderSlot` (D-16); `GpuLease`/`read_holder`/sidecar already support this |
| SVC-03 | `GET /api/assistant/status` LLM/index states, cached probes that never load a model, honest UI messages | `LLMStatusService` GET-only probe + precedence (D-36), `assistant-status/1` contract (D-37), preflight map (D-38), minimal panel (D-39) |
| SVC-04 | Insight/follow-up/conversation/evidence/suggested/safety-text endpoints; ID validation, deterministic-ID dedup, immediate router-terminal answers, never raw LLM output | Service gate order (D-28/D-29), runners (D-30), evidence chunk (D-31), merged texts (D-32), `extra="forbid"` schemas + triple no-raw guarantee (D-33), HTTP codes (D-34) |
| SVC-05 | `assistant.sqlite3` versioned schema; documented `WSI_*` settings; `.env.example` by user | Settings block + validators + `generation_env()` (D-18/D-19/D-20), `AssistantStore` + SCHEMA_V1 (D-21/D-22), `FileAnswerCache` + checksum parity (D-24), reconciliation (D-26) |
| SVC-06 | Extended import guard; live `-m ollama` E2E on CMU-1 with watermarked synthetic model, SYNTHETIC-TESTED | FORBIDDEN_MODULES + absent-module asserts (D-40), `ollama` marker (D-41), per-test JSON + VRAM/swap bounds (D-42); live parts BLOCKED on this host (no slides/weights/Qwen) |
</phase_requirements>

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| FastAPI | 0.143.0 [VERIFIED: `src/backend/.venv` import] | Assistant/status/evidence routes, lifespan wiring | Existing backend framework; lifespan + dependency pattern already used |
| Pydantic v2 | 2.14.0 [VERIFIED: `src/backend/.venv` import] | `extra="forbid"` response schemas, `Settings` validators | Existing contract style; fail-closed on unknown fields |
| SQLite (stdlib `sqlite3`, WAL) | Python 3.12.3 [VERIFIED: venv python] | `jobs.sqlite3` + `assistant.sqlite3` + audit DB | Existing `JobStore` pattern; single-machine, no server needed |
| `wsi_ai.generation` (in-repo) | Phase 13 on branch | Providers, pipeline, router, engine, texts, identity, audit | Locked owner; consumed unchanged except D-02 gaps (all verified present) |
| `wsi_ai.retrieval` + `wsi_ai.evidence_io` (in-repo) | Phase 12 on branch | `open_rag_index` wrapper, `GraphRAGRetriever`, canonical evidence I/O | R-46/R-50 single owners; API imports only `evidence_io` |
| Ollama server | 0.40.6 client [VERIFIED: `~/.local/ollama/bin/ollama --version`]; models digest-pinned in code | Qwen chat + bge-m3 embed at runtime | Existing Phase 4/13 runtime; status probes GET-only |
| qdrant-client | 1.19.1 [VERIFIED: `importlib.metadata`] (`__version__` absent — matches 12-04 finding, use `importlib.metadata`) | `:memory:` hydration inside workers only | Phase 4-installed; lazy import inside `QdrantMemoryStore.__init__` |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| httpx | 0.28.1 [VERIFIED] | Fake-Ollama test server client, provider transport | Already a core `wsi-ai` dep |
| `ThreadingHTTPServer` (stdlib) | — | `testing/fake_ollama.py` | Test double shared by both suites (D-17) |
| React 18 + TypeScript + Vite 5 | Node 18.19.1 [VERIFIED: `node --version`] | `AssistantStatusPanel`, `assistantApi.ts` | Existing frontend; no new deps (D-39 axe-clean) |
| pytest | 9.1.1 [VERIFIED] | All suites; `ollama` marker deselected by default | Existing; R-33 marker pattern already in `src/ai` |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| flock `GpuLease` + heartbeat file | SQLite heartbeat lock table (GENERATION §3) | Rejected by R-02: flock auto-releases on death; SQLite needs stale-takeover logic |
| Job + polling | SSE token streaming | Rejected by R-01: streaming bypasses post-generation filters; v2 gated on EVR-03 |
| Qdrant server / Redis / Celery | — | Rejected: single-machine, corpus < 20k points, max-1 lanes |
| New evidence serialiser | `wsi_ai.evidence_io` | Forbidden by R-50: one implementation, checksum parity with audit |

**Installation:** none. CONTEXT user actions state "No new installs — qdrant-client and httpx come from Phase 4 and Phase 13; this phase only declares dependencies" (`wsi-ai[ml]` → `wsi-ai[ml,rag]` in backend pyproject). WeasyPrint stays Phase 15. [CITED: 14-CONTEXT.md user-actions]

## Package Legitimacy Audit

No external packages are installed by this phase — nothing to audit. The only dependency change is declarative (`wsi-ai[ml,rag]`), pointing at qdrant-client 1.19.1 already installed and vetted in Phase 4 (SPK-02) and Phase 12 (12-04 legitimacy approval). All new Phase 14 modules (`job_kinds`, `errors`, `lease_yield`, `assistant_store`, `answer_cache`, `pipeline_gate`, `assistant_jobs`, `fake_ollama`, `lease_scripts`) are stdlib-only by contract; `assistant_status.py` uses httpx (already a core dep).

**Packages removed due to [SLOP] verdict:** none. **Flagged [SUS]:** none.

## Architecture Patterns

### System Architecture Diagram

```
Browser (Screening tab → assistantSlot → AssistantStatusPanel, 5 s poll while visible)
  │ POST insight/followups (202 job | 200 cached/router-terminal) · GET insight/qa/conversation/evidence/status
  ▼
FastAPI (torch-free: FORBIDDEN_MODULES + absent-module guard)
  ├─ AssistantService: ID validate → require_fresh_inference → pipeline_gate (R-47, before cache lookup)
  │    → sanitize+route once → terminal? answer now (200) : cache hit? 200 : preflight (D-38) → upsert row → jobs.submit
  ├─ LLMStatusService: GET-only probe (/version|/tags|/ps), TTL cache + single-flight → assistant-status/1
  └─ JobService: gpu/cpu lanes (max 1/1) → claim_next(kinds_for_lane, min_priority) → spawn worker
           │  jobs.sqlite3 (+priority migration) · dispatcher.json heartbeat · gpu.lock + sidecar
           ▼
Worker main(): jobs-dir guard → GpuLease.acquire (CLAIM: waiting_gpu) → unload Ollama → headroom check
  → registry dispatch (job_kinds.runner; _job_id injected) → assistant_jobs runner:
     GenerationSettings.from_mapping → rows running → reload result + pipeline_gate again
     → make_provider → open_rag_index(settings from spec dirs + worker-env switch) → SafetyEngine/texts/audit/cache
     → run_generation (sanitized rebuilt, never re-sanitised; allow_fixture_evidence never set)
     → FileAnswerCache.put (evidence.json ONLY via evidence_io, sha parity) → rows completed
Batch CLI (prepare_features.py): lease + EncoderSlot → per-slide: update_holder → maybe_yield → drop/unload/reacquire
```

### Recommended Project Structure
```
src/ai/wsi_ai/workers/{job_kinds,errors,assistant_store,answer_cache,pipeline_gate,assistant_jobs}.py  # new (stdlib-only except assistant_jobs funcs)
src/ai/wsi_ai/runtime/lease_yield.py          # new PriorityYielder (torch-free)
src/ai/wsi_ai/testing/{fake_ollama,lease_scripts}.py  # new shared test support
src/backend/app/services/{assistant_service,assistant_status}.py  # new API-side adapters (only Phase 13 callers)
src/backend/app/{schemas/assistant.py, api/routes/assistant.py}   # extend (Phase 10 created safety-texts route)
src/frontend/src/features/assistant/{types,statusModel,AssistantStatusPanel}.tsx + services/assistantApi.ts
```

### Pattern 1: One adapter per side
**What:** Only `assistant_jobs.py` calls Phase 12/13 entry points (worker); only `assistant_service.py`/`assistant_status.py` call Phase 13 helpers (API). Task 0 audits symbol names; if a name drifted, only the adapter changes. **When to use:** every cross-phase call in this phase.

### Pattern 2: Gate before cache lookup
**What:** `pipeline_gate.require_current_pipeline` and preflight run before any cached-artifact read, so stale/blocked requests never get a stale cached answer. Router-terminal answers and valid cache hits skip preflight but never skip the R-47 gate (except the terminal exemption). **When to use:** D-28/D-29/D-38 paths.

### Pattern 3: Reconcile on read
**What:** Every read of a queued/running row re-resolves its job by dedup key (`jobs.latest`), completing or failing the row from job state + artifact presence. Plus one `reconcile_all()` after dispatcher start and `finish_orphaned` in audit. **When to use:** crash-safe polling without a sweeper thread.

### Anti-Patterns to Avoid
- **Importing heavy modules for type-checks or error mapping:** breaks R-01 silently (e.g. `analysis_worker` pulls torch-backed imports; `wsi_ai.retrieval` pulls the Qdrant path). Map via `error_code` attributes and `sys.modules` guards instead.
- **Passing switches through job specs:** a spec is persisted and portable; the synthetic-corpus switch travels only in the worker process env. Same for `allow_fixture_evidence` (never set in production).
- **Re-sanitising in the worker:** loses `special_tokens`/`delimiter_forgery` flags and corrupts the audit; persist `sanitized_json` and rebuild.
- **Second evidence serialiser:** any hand-rolled `evidence.json` writer diverges in order/hashes from the audit; always `wsi_ai.evidence_io`.
- **CWD-relative directory defaults:** backend and CLIs silently lock different `gpu.lock` files; use `paths.*` helpers + absolute-only validation.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| GPU mutual exclusion | PID files, SQLite lock rows | `GpuLease` (flock + sidecar, Phase 5) | Kernel-released on death; `read_holder` never probes the flock |
| Path resolution | `os.getcwd()` joins | `wsi_ai.runtime.paths` + absolute-only `WSI_*` | One `gpu.lock`; CWD-independent CLIs |
| Public-payload leak scan | Ad-hoc "no /" checks | `wsi_ai.privacy.scan_public_payload` | Anchored patterns; URL-field allowlist; shared with rule R-PII-01 |
| Evidence file I/O | `json.dump` of packs | `wsi_ai.evidence_io` | Canonical intent order, content/file sha parity with audit |
| Liveness (`pid_alive`) | Local copies | `wsi_ai.runtime.filelock.pid_alive` | One rule shared by lease, yielder, backend |
| Statistics | Inline t-tests | `wsi_ai.evaluation.stats`/`wording` (R-36) | Corrected repeated-CV tests; small-n wording guard |
| i18n + percent format | `Intl` raw / f-strings | Typed catalogue + `formatPercent` on shared fixture (R-44) | ICU half-even vs required half-up traps (0.6785, 0.8755) |

**Key insight:** every deceptively simple primitive in this phase (locks, paths, IDs, evidence bytes, percentages) already caused a cross-phase defect (XR-04/07/09/10/11/16); the reconciled single owner (R-25/28/36/42/44/46/50) is the plan's default.

## Runtime State Inventory

> Migration phase (SQLite schema migrations + new stores): answered explicitly.

| Category | Items Found | Action Required |
|----------|-------------|------------------|
| Stored data | `data/jobs/jobs.sqlite3` (v0 schema, no `priority` — verified read this session) | Code migration D-05 (`ALTER TABLE … ADD COLUMN` in `BEGIN IMMEDIATE`, `user_version` 0→1); no data rewrite (default 0 preserves FIFO) |
| Stored data | `data/assistant/assistant.sqlite3` does not exist yet | Created by `AssistantStore` at startup (D-21); Phase 15 appends migration v2 later |
| Stored data | `data/assistant/audit.sqlite3` (Phase 13 default path) | Read-only for API; workers append via `AuditStore`; tests must point it at tmp (R-40) |
| Live service config | `data/jobs/dispatcher.json`, `gpu.lock`, `gpu.lock.json` (runtime, created at backend/worker start) | New files (D-07/D-13); excluded from R-40 guard by name; never committed |
| OS-registered state | None — verified: no systemd/pm2/launchd units in repo; Ollama runs user-space on demand | None; live tests require idle GPU/Ollama (human checkpoint) |
| Secrets/env vars | No new secrets; `WSI_*` env only (loopback Ollama host enforced) | `.env.example` edit is a user action (agent deny rule) |
| Build artifacts | `src/backend/.venv`, `data/models/encoders/*` (absent on this host) | None for code migration; live tests need weights + slides (human checkpoint) |

**Nothing found in category:** OS-registered state (verified by repo search + `graphify disabled` note — no scheduler configs reference assistant jobs).
## Common Pitfalls

### Pitfall 1: Old `open_rag_index` call shape (XR-04)
**What goes wrong:** `open_rag_index(indexes_dir, …, allow_synthetic=…)` raises TypeError; real jobs cannot open any index. **Why:** R-46 changed the signature to `(settings, index_id=None, *, embedder=None)` with the switch inside `RetrievalSettings.environ`. **How to avoid:** build `RetrievalSettings.from_env(worker_environ, indexes_dir=…, knowledge_dir=…, ollama_host=…)` then `open_rag_index(settings, index_id, embedder=…)`; AST-scan for the four retired keywords. **Warning signs:** `test_retriever_adapter_open_call_shape` fails. [VERIFIED: `src/ai/wsi_ai/retrieval/index.py:168-172`, `src/ai/wsi_ai/retrieval/config.py:105-114`]

### Pitfall 2: Dual `gpu.lock` files (R-25)
**What goes wrong:** backend and CLI lock different files; mutual exclusion silently lost → OOM. **Why:** relative `WSI_JOBS_DIR` resolves against different CWDs. **How to avoid:** absolute-only validation, `gpu_lock_path()` helper default, print absolute paths, parity test from two CWDs, `gpu_lock_divergent` startup warning. **Warning signs:** arbitration tests pass in tmp but live runs OOM. [VERIFIED: `src/ai/wsi_ai/runtime/paths.py:49-62`, `src/backend/app/main.py:63-68`]

### Pitfall 3: Priority inversion at the yield boundary
**What goes wrong:** CLI yields; a priority-0 waiter grabs the GPU; the follow-up waits a full extraction. **Why:** claim ignores holder context. **How to avoid:** D-07 CLI-aware `min_priority` + D-13 low-priority deferral (`requeue` + exit 0). **Warning signs:** `test_yield_goes_to_high_priority_job_not_low_priority_waiter` fails.

### Pitfall 4: Stale-row stalls (backend stopped)
**What goes wrong:** batch CLI yields for up to 1 h per slide to a dead follow-up row. **Why:** `recover_interrupted` runs only at backend start. **How to avoid:** `pending()` requires live pid / fresh dispatcher heartbeat; one yield per job_id; log skipped events once per (job, reason). **Warning signs:** yield tests with stale fixtures hang.

### Pitfall 5: Encoder kept across yield (≈1.6 GB RSS + VRAM while Qwen loads)
**What goes wrong:** Qwen partially offloads, swap grows, both OOM. **Why:** encoder loaded once before the loop. **How to avoid:** `EncoderSlot` drop (`del` + `gc.collect()` + `empty_cache()`) in `on_release`; R-26 unload→headroom→reload in `on_reacquire`; D-42 bounds asserted (≤64 MiB reserved, ≤600 MiB process, ≤256 MiB SwapFree drop) else FAIL. **Warning signs:** live yield exceeds bounds — user decides on exit-and-resume mode (deferred).

### Pitfall 6: `ThrottledProgress` None crash
**What goes wrong:** `done >= total` with `None` raises TypeError on the first LLM stage. **Why:** current `__call__(stage, done: int, total: int)` is int-only. **How to avoid:** D-12 None-safe rewrite (completion check only for ints). [VERIFIED: `src/ai/wsi_ai/workers/analysis_worker.py:34-49`]

### Pitfall 7: Test contamination of real DBs
**What goes wrong:** permanent rows in append-only audit / real jobs DB skew Phase 17. **Why:** builders default to repo `data/`. **How to avoid:** R-40 factory (every dir in tmp) + autouse session guard + dead-port Ollama default. **Warning signs:** guard failure names the changed real file.

### Pitfall 8: `qdrant_client.__version__` probe
**What goes wrong:** version check crashes; the module exposes no `__version__`. **Why:** (12-04 finding). **How to avoid:** `importlib.metadata.version("qdrant-client")`. **Warning signs:** AttributeError in status/embedder checks.

## Code Examples

### Production retriever open (R-46 call shape)
```python
# Source: 14-CONTEXT.md D-30, verified against src/ai/wsi_ai/retrieval/{config.py:105-114,index.py:168-172}
settings = RetrievalSettings.from_env(
    os.environ,                                  # worker's own env: only carrier of WSI_ALLOW_SYNTHETIC_CORPUS
    indexes_dir=Path(spec["indexes_dir"]),       # absolute (R-42)
    knowledge_dir=Path(spec["knowledge_dir"]),   # absolute (R-42)
    ollama_host=spec["ollama_host"])
rag = open_rag_index(settings, spec["index_id"],
                     embedder=FakeHashEmbedder(spec_from_manifest) if spec["query_embedder"] == "fake" else None)
```
Verified signatures: `"def open_rag_index(\n    settings: RetrievalSettings, index_id: str | None = None, *, embedder: Any = None\n) -> RagIndex:"` [VERIFIED: `src/ai/wsi_ai/retrieval/index.py:168-172`]; `"def from_env(\n        cls,\n        environ: Mapping[str, str] | None = None,\n        *,\n        indexes_dir: … | None = None,\n        knowledge_dir: … | None = None,\n        ollama_host: str | None = None,\n        embed_timeout_s: float | None = None,\n    ) -> RetrievalSettings:"` [VERIFIED: `src/ai/wsi_ai/retrieval/config.py:105-114`]. No `allow_synthetic`/`indexes_dir=`/`knowledge_dir=`/`ollama_host=` keyword exists on `open_rag_index`. [VERIFIED: `src/ai/wsi_ai/retrieval/index.py:168-200`]

### Terminal answer without re-sanitise (R-35)
```python
# Verified: src/ai/wsi_ai/generation/pipeline.py:1335-1359
answer = answer_router_terminal(
    sanitized=sq, language=language, inference_result=result,
    audit=audit_store, texts=texts, allow_synthetic=..., allow_fake_llm=...,
    suggested_key=suggested_key)  # exactly one of question_raw/sanitized; returns None for non-terminal
```
`"if (question_raw is None) == (sanitized is None): raise GenerationConfigError(...)"`; `"sq = sanitized if sanitized is not None else sanitize_question(str(question_raw))"` [VERIFIED: `src/ai/wsi_ai/generation/pipeline.py:1359-1372`].

### Status precedence + GET-only probe
`llm.state` precedence `server_unreachable > unsupported_version > model_missing > digest_mismatch > busy_gpu > ready_warm|ready_cold`; probe only `GET /api/version|/api/tags|/api/ps` with `WSI_OLLAMA_PROBE_TIMEOUT_S`; `OllamaProvider.probe() -> OllamaProbe` already exists [VERIFIED: `src/ai/wsi_ai/generation/ollama_provider.py:431`]. Never POST from status.

### `GenerationRequest` worker construction
Fields verified present: `sanitized: SanitizedQuestion | None = None`, `job_id: str | None = None`, `model_weights_sha256: str | None = None`, `allow_fixture_evidence: bool = False` [VERIFIED: `src/ai/wsi_ai/generation/pipeline.py:154-186`]; `to_mapping()` [VERIFIED: `src/ai/wsi_ai/generation/config.py:419`]; `finish_orphaned(job_id, error_code, …)` [VERIFIED: `src/ai/wsi_ai/generation/audit.py:830`]; `AnswerCache.put(..., *, evidence_sha256: str)` [VERIFIED: `src/ai/wsi_ai/generation/cache.py:44-51`]; `render_urgent_block(language, texts)` [VERIFIED: `src/ai/wsi_ai/generation/render.py:225`]; `sanitize_question(raw) -> SanitizedQuestion` [VERIFIED: `src/ai/wsi_ai/generation/sanitize.py:80`]; `route_question(question: SanitizedQuestion, language) -> RouteDecision` [VERIFIED: `src/ai/wsi_ai/generation/router.py:59-61`].

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| CONTEXT assumes 09-02 pending (gate BLOCKED) | `INFERENCE_PIPELINE_VERSION = "1.1.0"` already landed; `"INFERENCE_ID_PATTERN = re.compile(r\"^inf_[0-9a-f]{16}$\")"` | Phase 9 09-02 (on branch) [VERIFIED: `src/ai/wsi_ai/inference/results.py:30-31`] | 14-02 task 7 unblocked; `MIN_PERSISTABLE_PIPELINE_VERSION` check passes immediately |
| CONTEXT "last ADR is ADR-24" | Last ADR is ADR-56; ADR-25 still reserved and free | Phases 11–12 (on branch) [VERIFIED: `docs/DECISIONS.md` tail + `grep ADR-25`] | 14-03 takes ADR-25 directly; newer ADRs use next-free-on-both-branches rule |
| `claim_next()` FIFO only | Priority-ordered claim + lanes (to build) | Phase 14 | Equal-priority stays FIFO (`test_worker.py:80` must stay green) |
| `analysis_worker`-imported job constants | `job_kinds` registry (to build) | Phase 14 D-03/D-04 | API drops the `analysis_worker` import (guard asserts) |

**Deprecated/outdated:** nothing in this phase deprecates external APIs. `legacy encoder_id` acceptance stays (Phase 8).

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Qwen decode/report latency ≈ 1.5–2 min (E figures from GENERATION §2.3 carry over) | Architecture | Live E2E timeouts mis-set; 900 s poll budget covers 4–5× headroom — low risk |
| A2 | D-42 VRAM/swap bounds (64 MiB / 600 MiB / 256 MiB) hold on this 4 GB machine | Pitfalls | Live yield records FAIL; user then decides on exit-and-resume mode — handled by protocol |
| A3 | Phase 13 D-58 `Retriever` protocol is `pipeline.Retriever` (line 128) and `GraphRAGRetriever.retrieve(...)` satisfies it | Patterns | Task 0 re-verifies; adapter-only change if drifted |
| A4 | `assistantSlot` prop + `screening-assistant-slot` testid are the stable Phase 15 seam | Architecture | 14-03 mounts there; rename needs joint 15 D-01 update |
| A5 | Unload-everything (incl. foreign models) default stands (CONTEXT user decision) | Open Q | If user reverses at planning, D-14/D-16 gain a `gpu_busy`-on-foreign path |

**External web findings:** none used beyond LOW-confidence background (classify-confidence `websearch` → LOW this session); no plan depends on them.

## Open Questions

1. **09-02 gate already satisfied — confirm at plan time.** `INFERENCE_PIPELINE_VERSION == "1.1.0"` on this branch, so 14-02 task 7 and the XR-07 acceptance can run immediately. *Recommendation:* plans keep the partial-gate wording (harmless if true) but do not block tasks 1–6 on it.
2. **Live prerequisites missing on this host** (no slides, no weights, Qwen not pulled, Ollama stopped). *Recommendation:* every live test is a blocking human checkpoint (pull ≈ 4.7 GB + provide CMU-1/slides + idle machine); I+S closes first, R recorded BLOCKED with reasons until then.
3. **D-42 bounds are estimates (E).** *Recommendation:* keep values; any retune only from Phase 4 measurements + SUMMARY note (discretion rule).
4. **Audit retention on delete** (default applied: redacted question stays in append-only audit). *Recommendation:* no action; note in terminal/privacy tests.
5. **ADR-25 free; later ADRs collide across branches** (teammate's Phase 16 used ADR-49/50 on their branch). *Recommendation:* 14-03 takes ADR-25; any new ADR beyond it uses "next free on both branches at execution time".

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python venv (`src/backend/.venv`) | All suites | ✓ | 3.12.3, pytest 9.1.1 | — |
| Node | vitest/tsc/build | ✓ | 18.19.1 | — |
| FastAPI / pydantic / httpx | Backend | ✓ | 0.143.0 / 2.14.0 / 0.28.1 | — |
| qdrant-client | Workers/CLI only | ✓ | 1.19.1 | — |
| NVIDIA GPU | Live arbitration/E2E | ✓ | RTX 3050 Ti 4 GB | BLOCKED without idle GPU |
| Ollama (user-space) | Live status/E2E | partial | 0.40.6 stopped; only `bge-m3` model present | Human: start + pull Qwen (~4.7 GB) |
| Qwen `qwen2.5:7b-instruct-q4_K_M` | Live LLM runs | ✗ | not pulled | BLOCKED (user approval) |
| Real index `idx_8cf237528cb333ff` | Live + E2E reads | ✓ | active.json present | Fixture variant if absent at run time |
| CMU-1 / TCGA slides | Live E2E/yield | ✗ | `data/raw/` has README only | BLOCKED (user provides) |
| Encoder weights | Live E2E features | ✗ | `data/models/` absent | BLOCKED (weights CLI) |

**Missing dependencies with no fallback:** slides, weights, Qwen pull (all human-gated; R parts of SVC-02/03/06 stay BLOCKED, I+S still closes). **Missing with fallback:** real index → `WSI_RETRIEVER=fixture` variant for the E2E (index part recorded BLOCKED).

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 (ai/backend/experiments), vitest + tsc + vite build (frontend), Playwright (seeded/clean) |
| Config file | `src/ai/pyproject.toml:64-65` (`-m 'not ollama'` + marker — present); `src/backend/pyproject.toml:41-44` (marker MISSING — 14-02 adds) |
| Quick run command | `cd src/backend && .venv/bin/python -m pytest tests/test_assistant_api.py -q` |
| Full suite command | `cd src/backend && .venv/bin/python -m pytest` + `cd src/ai && ../backend/.venv/bin/python -m pytest` (alone; load-sensitive) + `cd experiments && ../src/backend/.venv/bin/python -m pytest tests` + `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|--------------|
| SVC-01 | 5-kind registry, lanes/priorities, torch-free import | unit (subprocess) | `pytest tests/test_job_kinds_and_lanes.py -q` | ❌ Wave 0 (14-01 creates) |
| SVC-01 | Registry dispatch, torch guard, legacy codes unchanged | unit | `pytest tests/test_worker.py -q` (existing file, additions) | partial (file exists, tests new) |
| SVC-02 | Lease race/single winner, stale takeover, R-26 order, yield, deferral | unit + live | `pytest tests/test_gpu_arbitration.py -q`; `-m ollama tests/test_gpu_arbitration_live.py` | ❌ Wave 0 |
| SVC-02 | Lanes, CLI-aware claim, heartbeat, JobInfo fields | integration | `pytest tests/test_job_service.py tests/test_analysis_api.py tests/test_paths_agreement.py -q` | partial |
| SVC-02 | CLI yield at slide boundary, EncoderSlot, R-25 defaults | integration | `pytest tests/test_prepare_features_yield.py -q` (experiments) | ❌ Wave 0 |
| SVC-03 | 10 status states, single-flight, GET-only, preflight map | integration + vitest | `pytest tests/test_assistant_status.py -q`; `AssistantStatusPanel.test.tsx` | ❌ Wave 0 |
| SVC-04 | Insight 202→200, terminal-no-job, cached-offline, evidence, schemas, sentinel, privacy scan | integration (real worker subprocess) | `pytest tests/test_assistant_api.py tests/test_assistant_schemas.py -q` | ❌ Wave 0 |
| SVC-05 | Store migrations, cache parity, pipeline gate, settings validators | unit | `pytest tests/test_assistant_store.py tests/test_answer_cache.py tests/test_pipeline_gate.py tests/test_assistant_settings.py -q` | ❌ Wave 0 |
| SVC-06 | Import guard (FORBIDDEN_MODULES + absent modules) | unit (subprocess) | `pytest tests/test_import_guard.py tests/test_analysis_api.py -q` | ❌ Wave 0 (`test_import_guard.py`) |
| SVC-06 | Live CMU-1 E2E + live yield bounds | live (`ollama`) | `pytest -m ollama tests/test_assistant_live_ollama.py -q` | ❌ Wave 0 + BLOCKED (env) |

### Sampling Rate
- **Per task commit:** affected test file(s) + import-guard file
- **Per wave merge:** full backend + ai suites (ai alone), experiments suite, vitest + tsc
- **Phase gate:** all five suites green (counts ≥ Phase 13 exit; exact counts into AGENTS.md/DEV_GUIDE); plain `pytest` deselects `ollama`

### Wave 0 Gaps
- [ ] `src/ai/tests/test_job_kinds_and_lanes.py`, `test_gpu_arbitration.py`, `test_gpu_arbitration_live.py`, `test_assistant_store.py`, `test_answer_cache.py`, `test_assistant_jobs.py`, `test_pipeline_gate.py` — cover SVC-01/02/04/05
- [ ] `src/backend/tests/settings_factory.py`, `test_paths_agreement.py`, `assistant_fixtures.py`, `test_assistant_api.py`, `test_assistant_schemas.py`, `test_assistant_settings.py`, `test_assistant_status.py`, `test_import_guard.py`, `test_assistant_live_ollama.py` — cover SVC-02..06
- [ ] `experiments/tests/test_prepare_features_yield.py` — covers CLI yield
- [ ] `src/frontend/src/features/assistant/*` + `services/assistantApi.ts` (+ tests) — covers SVC-03 UI
- [ ] Backend `ollama` marker + `addopts` in `src/backend/pyproject.toml` (R-33) — framework gap
- [ ] Source modules themselves (`job_kinds`, `errors`, `lease_yield`, `assistant_store`, `answer_cache`, `pipeline_gate`, `assistant_jobs`, `assistant_service`, `assistant_status`, `testing/fake_ollama`, `testing/lease_scripts`) — the implementation Wave 0

*(No existing test infrastructure covers phase requirements; all listed files are created by the plans.)*

## Security Domain

> `security_enforcement` enabled, ASVS L1 (`security_asvs_level: 1`, block on high).

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | Single-user local app; no auth surface in this phase (multi-user = v2 deferred) |
| V3 Session Management | no | No sessions; Q&A polling is stateless job reads by opaque ID |
| V4 Access Control | partial | Opaque IDs only; absolute-path specs never exposed; `assistant_enabled=false` → 503 gate |
| V5 Input Validation | yes | Pydantic `extra="forbid"` schemas; `INFERENCE_ID_PATTERN`/`idx_`/`chk_`/`ins_`/`ans_` validation (malformed → 404); NFC length caps; `sanitize_question` PII/injection handling |
| V6 Cryptography | no new | sha256 identity/audit checksums via stdlib `hashlib` only — never hand-roll |
| V7 Error Handling/Logging | yes | Fixed `PUBLIC_MESSAGES` (no interpolation); logs keep type+frames only; never `str(exc)`/question/evidence/LLM text for torch-free kinds |
| V8 Data Protection | yes | Raw LLM text only in gated audit row, never served; raw question never stored; `scan_public_payload` on every test body; no host/port/path/PID in status |
| V10 Malicious Code (injection) | yes | Sanitiser (ChatML literals, bidi/zero-width, delimiter forgery) + router-terminal path + `rules_v1` engine (Phase 13, consumed); 14 T-INJ scenarios stay green |

### Known Threat Patterns

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Prompt injection via follow-up question | Tampering / Info disclosure | Sanitise once → route → terminal templates with zero LLM call; flags persisted in audit |
| Raw LLM / path / PID exfiltration via API | Info disclosure | Schema field-name ban + sentinel test + privacy scan + fixed error messages |
| Synthetic/fixture content shown as real | Spoofing | `allow_fake_llm`/`allow_synthetic_*` validators, watermarks, `honesty_level`, test-only switches never in prod specs |
| Stale-model insight persisted as current | Tampering | R-47 pipeline gate before cache lookup + worker re-check + `MIN_PERSISTABLE_PIPELINE_VERSION` |
| Evidence cites unverifiable chunk | Tampering | Licence-aware evidence route; prune hook keeps cited indexes; checksum parity audit↔artifact |
| GPU-starvation / OOM via concurrent jobs | Denial of service | Single-occupancy lanes, central lease, unload-first order, no CPU fallback, yield protocol |

## Sources

### Primary (HIGH confidence)
- 14-CONTEXT.md (full read, 1159 lines) + 14-REVIEWS.md (XR-04/07/10/16/17) — locked decisions, reconciliations
- In-repo source read this session with line citations: `workers/job_store.py:35-66,244-260`, `workers/analysis_worker.py:29-57,215-317`, `services/job_service.py:36-180`, `runtime/gpu_lease.py:48-240,303-416`, `runtime/paths.py:48-149`, `runtime/filelock.py:164`, `retrieval/index.py:168-200`, `retrieval/config.py:93-190`, `evidence_io.py:37-161`, `inference/results.py:30-31`, `models/checkpoint.py:67-69`, `generation/{config,pipeline,identity,audit,cache,render,sanitize,router,versions,llm_specs,fake_provider,safety_texts,attribution,provider,ollama_provider,errors}`, `knowledge/{errors,index_files,registry,embedders,index_refs,testing}`, `backend/{main.py:55-115,core/config.py,errors.py,api/routes/assistant.py}`, `ScreeningTab.tsx:24-111`, `services/api.ts:37-340`, `experiments/prepare_features.py`, `docs/DECISIONS.md` (ADR-25 free, last ADR-56), `.planning/research/SUMMARY.md` R-01..R-52
- Tool-verified environment: Python 3.12.3, pytest 9.1.1, FastAPI 0.143.0, pydantic 2.14.0, httpx 0.28.1, qdrant-client 1.19.1, Node 18.19.1, Ollama client 0.40.6, RTX 3050 Ti 4 GB, `data/indexes/rag/active.json` (`idx_8cf237528cb333ff`)

### Secondary (MEDIUM confidence)
- `.planning/ROADMAP.md` Phase 14 + cross-track gates; `.planning/STATE.md` (Phase 12 closed 2026-10-22, Phase 13 8/9); `docs/ARCHITECTURE.md` (Phases 1–13 data flows); `AGENTS.md` conventions/test counts

### Tertiary (LOW confidence)
- `gsd_run query classify-confidence --provider websearch` → LOW; web research unused — no plan depends on it. `graphify` disabled — no graph context.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — versions from live venv imports + atleast one authoritative in-repo pin each
- Architecture: HIGH — every seam symbol read in source this session; only `Retriever`-protocol conformance re-checks at Task 0
- Pitfalls: HIGH — each maps to a named regression test in CONTEXT exit checklist
- Live/R-level claims: BLOCKED-by-environment, honestly reported (no slides/weights/Qwen on this host)

**Research date:** 2026-10-22
**Valid until:** 2026-11-21 (stable interfaces; re-verify Task 0 symbol table if Phases 13/16 land new commits first)





