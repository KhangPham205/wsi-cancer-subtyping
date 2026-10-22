# Phase 14: Assistant service integration - Pattern Map

**Mapped:** 2026-10-22
**Files analyzed:** 28 (18 create/extend, 10 modify)
**Analogs found:** 26 / 28

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|---|---|---|---|---|
| `src/ai/wsi_ai/workers/job_kinds.py` (create) | config/registry | request-response (dispatch table) | `src/ai/wsi_ai/inference/results.py` (constants + patterns) + `src/ai/wsi_ai/workers/analysis_worker.py:29-31` (job constants) | role-match |
| `src/ai/wsi_ai/workers/errors.py` (create) | utility (error taxonomy) | request-response | `src/ai/wsi_ai/knowledge/errors.py` | exact |
| `src/ai/wsi_ai/runtime/lease_yield.py` (create) | service/utility | event-driven (poll + release/reacquire) | `src/ai/wsi_ai/runtime/gpu_lease.py` | role-match |
| `src/ai/wsi_ai/testing/fake_ollama.py` (create) | test utility | request-response (HTTP stub) | `src/backend/tests/conftest.py` + `src/backend/tests/test_analysis_api.py:33-64` (builders/helpers) | role-match |
| `src/ai/wsi_ai/testing/lease_scripts.py` (create) | utility (CLI) | batch | `src/ai/wsi_ai/runtime/gpu_lease.py:523-536` (`main()` CLI) + `src/ai/wsi_ai/runtime/paths.py:346-381` (`--json` probe CLI) | role-match |
| `src/ai/wsi_ai/workers/assistant_store.py` (create) | model/store | CRUD | `src/ai/wsi_ai/workers/job_store.py` | exact |
| `src/ai/wsi_ai/workers/answer_cache.py` (create) | service (persistent cache) | file-I/O | `src/ai/wsi_ai/generation/cache.py` (protocol) + `src/ai/wsi_ai/imaging/patch_manifest.py:161-169` (`atomic_publish_dir`) | exact |
| `src/ai/wsi_ai/workers/pipeline_gate.py` (create) | utility (guard) | request-response | `src/ai/wsi_ai/inference/results.py:31` (version const) + `src/backend/app/services/analysis_service.py:459-497` (`require_fresh_inference` gate order) | role-match |
| `src/ai/wsi_ai/workers/assistant_jobs.py` (create) | worker/service | batch + request-response | `src/ai/wsi_ai/workers/analysis_worker.py:60-212` (runners) | exact |
| `src/ai/wsi_ai/generation/texts/assistant_ui.v1.{en,vi}.yaml` (create) | config (texts) | transform | `src/ai/wsi_ai/generation/texts/safety_texts.v1.en.yaml` | exact |
| `src/backend/app/services/assistant_service.py` (create) | service | request-response + CRUD | `src/backend/app/services/analysis_service.py` | exact |
| `src/backend/app/services/assistant_status.py` (create) | service | request-response (probe + cache) | `src/backend/app/services/screening_service.py:1-52` + `src/backend/app/services/explainability_service.py:1-40` | role-match |
| `src/backend/app/schemas/assistant.py` (extend) | model (schemas) | request-response | `src/backend/app/schemas/analysis.py:99-114` (`JobInfo`) + existing `src/backend/app/schemas/assistant.py:10-31` | exact |
| `src/backend/app/api/routes/assistant.py` (extend) | controller/route | request-response | `src/backend/app/api/routes/analysis.py:60-100` | exact |
| `src/backend/app/services/job_service.py` (modify) | service | event-driven (dispatcher) | self (`src/backend/app/services/job_service.py:135-188`) | exact |
| `src/ai/wsi_ai/workers/job_store.py` (modify) | model/store | CRUD | self (`src/ai/wsi_ai/workers/job_store.py:135-258`) | exact |
| `src/ai/wsi_ai/workers/analysis_worker.py` (modify) | worker | batch | self (`src/ai/wsi_ai/workers/analysis_worker.py:215-322`) | exact |
| `src/backend/app/core/config.py` (modify) | config | request-response | self (`src/backend/app/core/config.py:15-68`) | exact |
| `src/backend/app/errors.py` (modify) | middleware/errors | request-response | self (`src/backend/app/errors.py:23-36`, `139-165`) | exact |
| `src/backend/app/main.py` + `src/backend/app/api/deps.py` (modify) | provider/wiring | request-response | self (`src/backend/app/main.py:35-115`, `src/backend/app/api/deps.py:43-56`) | exact |
| `src/backend/app/schemas/analysis.py` (modify: `JobInfo`) | model | request-response | self (`src/backend/app/schemas/analysis.py:99-114`) | exact |
| `experiments/prepare_features.py` (modify: yield hook) | worker/CLI | batch | self (`experiments/prepare_features.py:1-34` docstring + per-slide loop) + `src/ai/wsi_ai/runtime/paths.py` defaults | role-match |
| `src/frontend/src/services/assistantApi.ts` (create) | provider (API client) | request-response | `src/frontend/src/services/api.ts:37-62` (`jsonOrThrow`/`ApiError`) | exact |
| `src/frontend/src/features/assistant/types.ts` + `statusModel.ts` (create) | model/utility | transform | `src/frontend/src/features/screening/screeningState.ts` + `src/ai/wsi_ai/inference/results.py:60-79` (`format_confidence_percent` display-only rule) | partial |
| `src/frontend/src/features/assistant/AssistantStatusPanel.tsx` (create) | component | request-response (poll) | `src/frontend/src/features/screening/ScreeningTab.tsx:28-34,109-113` (slot) + `src/frontend/src/features/screening/ModelCard.tsx` | role-match |
| `src/frontend/src/services/api.ts` (modify: exports + `JobInfo`) | provider | request-response | self (`src/frontend/src/services/api.ts:324-340`) | exact |
| `src/backend/tests/settings_factory.py` + `assistant_fixtures.py` (create) | test utility | batch/transform | `src/backend/tests/conftest.py:64-78` + `src/backend/tests/test_analysis_api.py:33-93` | exact |
| `src/backend/pyproject.toml` + `src/ai/pyproject.toml` (modify: `ollama` marker) | config | batch | `src/ai/pyproject.toml:64-65` (already has marker) | exact |

## Pattern Assignments

### `src/ai/wsi_ai/workers/job_kinds.py` (config/registry, request-response)

**Analog:** `src/ai/wsi_ai/workers/analysis_worker.py` lines 29-31 + `src/ai/wsi_ai/inference/results.py` lines 26-31

**Constants pattern** (`analysis_worker.py:29-31`):
```python
JOB_FEATURE_EXTRACTION = "feature_extraction"
JOB_INFERENCE = "inference"
JOB_TYPES = (JOB_FEATURE_EXTRACTION, JOB_INFERENCE)
```

**ID/version pattern** (`inference/results.py:26-31`):
```python
FEATURE_ID_PATTERN = re.compile(r"^feat_[0-9a-f]{16}$")
INFERENCE_ID_PATTERN = re.compile(r"^inf_[0-9a-f]{16}$")
INFERENCE_PIPELINE_VERSION = "1.1.0"
```

**Copy:** stdlib-only module, frozen dataclass `JobKind(name, lane, priority, scope, holds_gpu_lease, unloads_ollama, torch_free, runner)`, module constants `GLOBAL_SLIDE_ID/YIELD_MIN_PRIORITY/LANES/JOB_KINDS`, pure functions `get_job_kind/kinds_for_lane/lane_of/validate_scope`. No torch/qdrant imports. `analysis_worker` re-exports the two legacy constants for compatibility; `analysis_service.py:63` switches its import to `job_kinds`.

---

### `src/ai/wsi_ai/workers/errors.py` (utility, request-response)

**Analog:** `src/ai/wsi_ai/knowledge/errors.py` lines 1-80

**Imports pattern** (lines 38-52):
```python
from wsi_ai.runtime.filelock import LockBusyError
from wsi_ai.runtime.gpu_lease import GpuBusyError
from wsi_ai.runtime.paths import PathConfigError, resolved_paths_summary
```

**Error-class pattern** (lines 71-80, class-level `error_code` + `REASONS` + `DEFAULT_EXIT`):
```python
class KnowledgeError(RuntimeError):
    error_code: ClassVar[str] = "knowledge_error"
    REASONS: ClassVar[frozenset[str]] = frozenset()
    DEFAULT_EXIT: ClassVar[int] = EXIT_INTERNAL
```

**Copy:** stdlib-only `workers/errors.py` with `KNOWN_ERROR_CODES`, `PUBLIC_MESSAGES` (fixed EN, no interpolation), `UnknownJobKindError/ReportRendererUnavailableError/IdentityMismatchError/InferencePipelineStaleError(error_code="inference_pipeline_stale")`. Define NO index exception class — Phase 11's `IndexUnavailableError/IndexIncompatibleError/EmbedderUnavailableError` (each with `.reason` + class-level `error_code`) are the single definitions; Phase 12 re-exports the same objects; worker `classify_error` maps them via `getattr(exc, "error_code")` (D-10 step 1). Exit-code table note: knowledge/Phase 11 CLIs exit 4 for `gpu_busy`, Phase 5 CLIs exit 5 — scripts match on `error_code`, never the number.

---

### `src/ai/wsi_ai/runtime/lease_yield.py` (service/utility, event-driven)

**Analog:** `src/ai/wsi_ai/runtime/gpu_lease.py` lines 95-121, 133-250

**Read-holder pattern** (lines 95-121, never probes the flock):
```python
def read_holder(lock_path: Path | None = None) -> LeaseHolder | None:
    path = _sidecar_path(Path(lock_path) if lock_path is not None else gpu_lock_path())
    ...
    if not pid_alive(holder.pid, holder.proc_start_ticks):
        return None
    return holder
```

**Acquire/release pattern** (lines 168-238: `try_acquire` loop with `on_wait` every 2 s, `_write_sidecar` via tmp + `os.replace`, `release()` re-reads sidecar and deletes only own `holder_id`+`pid` while still holding the flock):
```python
while not self._lock.try_acquire():
    ...
    if on_wait is not None and (last_wait_call is None or now - last_wait_call >= _ON_WAIT_INTERVAL_S):
        on_wait(holder)
```

**Copy:** torch-free `PriorityYielder` with injectable `is_alive/sleep/clock` (import `pid_alive` from `wsi_ai.runtime.filelock` — delete the `job_service.py:36-45` copy, D-02). `pending()` = `JobStore.active_jobs(kinds_for_lane("gpu"), min_priority)` filtered: `running` only with live `worker_pid`, `queued` only with fresh live `dispatcher.json` (D-07 heartbeat); at most one yield per `job_id`; `maybe_yield(boundary)` order `on_release → lease.release() → poll to max_yield_s → reacquire → on_reacquire`. Never create the jobs DB (open only if exists).

---

### `src/ai/wsi_ai/testing/fake_ollama.py` + `lease_scripts.py` (test utility + CLI, request-response/batch)

**Analog:** `src/ai/wsi_ai/runtime/gpu_lease.py:523-536` + `src/ai/wsi_ai/runtime/paths.py:346-381` + `src/backend/tests/test_analysis_api.py:33-64`

**CLI pattern** (`gpu_lease.py:523-529`):
```python
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wsi_ai.runtime.gpu_lease")
    sub = parser.add_subparsers(dest="command", required=True)
```

**Probe pattern** (`paths.py:346-377`): `python -m wsi_ai.runtime.paths --json` prints resolved absolute paths, exits 2 on relative `WSI_*`.

**Test-builder pattern** (`test_analysis_api.py:56-64`):
```python
def ai_settings(tmp_path, data_dir, **kw) -> Settings:
    base = dict(data_dir=data_dir, processed_dir=tmp_path / "processed", ..., jobs_dir=tmp_path / "jobs", ...)
    base.update(kw)
    return Settings(**base)
```

**Copy:** stdlib-only `ThreadingHTTPServer` on port 0 serving `/api/version|/tags|/ps|/generate` (`keep_alive:0` removes from `ps`), request recording, configurable states. `lease_scripts` runs as `python -m wsi_ai.testing.lease_scripts` with `hold --seconds N [--kind job|cli]` and `batch --slides N --slide-seconds S --jobs-db P` over the real `GpuLease`/`PriorityYielder`. Backend tests import it without cross-suite `sys.path` hacks.

---

### `src/ai/wsi_ai/workers/assistant_store.py` (model/store, CRUD)

**Analog:** `src/ai/wsi_ai/workers/job_store.py` lines 35-59, 66-109, 135-184, 294-305

**Schema pattern** (lines 35-59):
```python
_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id         TEXT PRIMARY KEY,
    ...
);
CREATE INDEX IF NOT EXISTS idx_jobs_dedup ON jobs (dedup_key, status);
"""
```

**Connection discipline** (lines 142-162, copy exactly):
```python
@contextmanager
def _connect(self) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        yield conn
    finally:
        conn.close()
```

**ID pattern** (line 176): `"job_" + uuid.uuid4().hex[:16]` → `conv_`/`qa_` use the same `uuid4().hex[:16]` suffix; `ins_`/`ans_` are deterministic from `wsi_ai.generation.identity.components_for` (never re-implemented here).

**Public-view pattern** (lines 91-109 `public_dict()` hides spec/PID): same rule — specs/paths/PIDs never leave the store; `scan_public_payload` in tests.

**Copy:** `AssistantStore(db_path)` with `MIGRATIONS = [(1, SCHEMA_V1)]` under `PRAGMA user_version` (+ `PRAGMA foreign_keys=ON`, `BEGIN IMMEDIATE`); newer version → `AssistantStoreVersionError`, loud startup failure. Phase 15 appends `(2, reports DDL)` — create no `reports` table. No raw-output column; `sanitized_json` holds the full `SanitizedQuestion` serialisation (raw sha, never raw text).

---

### `src/ai/wsi_ai/workers/answer_cache.py` (service, file-I/O)

**Analog:** `src/ai/wsi_ai/generation/cache.py` lines 36-54 + `src/ai/wsi_ai/imaging/patch_manifest.py:161-169`

**Protocol pattern** (`cache.py:36-54`, implement exactly):
```python
@runtime_checkable
class AnswerCache(Protocol):
    def get(self, answer_id: str, components: IdentityComponents) -> AnswerContract | None: ...
    def put(self, answer_id: str, components: IdentityComponents, answer: AnswerContract,
            evidence_packs: Sequence[Mapping[str, Any]], *, evidence_sha256: str) -> None: ...
```

**Atomic-publish pattern** (`patch_manifest.py:161-169`):
```python
def atomic_publish_dir(tmp_dir: Path, final_dir: Path) -> None:
    if final_dir.exists():
        old = final_dir.parent / f".{final_dir.name}.old-{uuid.uuid4().hex[:8]}"
        os.replace(final_dir, old)
        os.replace(tmp_dir, final_dir)
```

**Evidence-I/O pattern** (`src/ai/wsi_ai/evidence_io.py:124-158,161-191`): ONLY `write_evidence_json` / `read_evidence_json` / `evidence_json_bytes` / `pack_content_sha256` / `canonical_json_bytes` touch `evidence.json`; canonical intent order `summary, next_steps, follow_up` (`INTENT_ORDER`, lines 30-31).

**Copy:** torch-free `FileAnswerCache(root=<processed>/<slide_id>/insights)` implementing the protocol plus `delete(answer_id)` and `read_answer(answer_id, *, expected_sha256=None)` (expected = row's `answer_sha256`). Layout `<root>/<ins_|ans_>/{answer.json, evidence.json, identity.json}`; inside tmp dir: `write_evidence_json` → require returned sha == passed `evidence_sha256` (== audit `evidence_packs_sha256`) → `read_evidence_json(expected_sha256=…)` → publish; mismatch aborts (`artifact_missing`). No second serialiser (AST-scan test).

---

### `src/ai/wsi_ai/workers/pipeline_gate.py` (utility, request-response)

**Analog:** `src/ai/wsi_ai/inference/results.py:31` + `src/backend/app/services/analysis_service.py:459-497`

**Version pattern** (`results.py:31`): `INFERENCE_PIPELINE_VERSION = "1.1.0"` (already landed; R-47 partial gate satisfied, 14-02 task 7 unblocked).

**Gate-order pattern** (`analysis_service.py:459-497` `require_fresh_inference`): id pattern → locate → `load_inference_result` → synthetic-hidden-unless-allowed → `registry.resolve` → slide-version check (`stale_inference`) → extraction-id check. Exception texts carry ids only, never paths.

**Copy:** stdlib torch-free `require_current_pipeline(result, *, test_mode: bool)` raising `InferencePipelineStaleError` → 409 when `model_provenance == PROVENANCE_TRAINED` and (`pipeline_version != INFERENCE_PIPELINE_VERSION` or running version < `MIN_PERSISTABLE_PIPELINE_VERSION = "1.1.0"` as int tuples). Exempt + watermarked: synthetic provenance, test mode. One helper `pipeline_test_mode(*, llm_provider, retriever, allow_fake_llm)` (true only with `allow_fake_llm` + fake/fixture); `Settings.pipeline_test_mode` exposes it; spec carries `pipeline_test_mode`. Runs BEFORE cache lookup (except router-terminal exemption). Tests read Phase 9's `src/ai/tests/fixtures/inference_pipeline_versions.json`, build no cases of their own.

---

### `src/ai/wsi_ai/workers/assistant_jobs.py` (worker, batch + request-response)

**Analog:** `src/ai/wsi_ai/workers/analysis_worker.py` lines 52-57, 60-66, 181-212, 215-265, 268-322

**Dispatch pattern** (lines 52-57, replaced by registry in D-09):
```python
def run_job(job: JobRecord, progress) -> dict[str, Any]:
    if job.job_type == JOB_FEATURE_EXTRACTION:
        return run_feature_extraction_job(job.spec, progress)
```

**Runner pattern** (`run_inference_job`, lines 181-212): reload result → `slide_file_version` stale check → build request from spec → `run_slide_inference(request, progress)` → return pointers only.

**Heavy-imports-inside-functions pattern** (lines 68-87: `from wsi_ai.features...` inside the function, never top-level): module import stays torch-free and qdrant-free.

**Copy:** `run_insight_report_job(spec, progress)` / `run_insight_followup_job(spec, progress)` with steps: `GenerationSettings.from_mapping(spec["llm"])` → rows `running` → reload result + `require_current_pipeline(test_mode=spec["pipeline_test_mode"])` → `make_provider` / `RetrieverAdapter` over `open_rag_index` / `SafetyEngine("rules_v1")` + texts + glossary / `RegistrySnapshotResolver` / `AuditStore` + `FileAnswerCache` → `run_generation(GenerationRequest(..., sanitized=<rebuilt from turn.sanitized_json>, job_id=spec["_job_id"], ...))` (never `allow_fixture_evidence`, never re-sanitise) → assert `outcome.answer_id == spec id` else `identity_mismatch` → rows completed with `answer_sha256` from published `identity.json`. Production retriever open shape (R-46, verified in `src/ai/wsi_ai/retrieval/config.py:105-114` + `index.py:168-172`):
```python
settings = RetrievalSettings.from_env(os.environ, indexes_dir=Path(spec["indexes_dir"]),
    knowledge_dir=Path(spec["knowledge_dir"]), ollama_host=spec["ollama_host"])
rag = open_rag_index(settings, spec["index_id"], embedder=FakeHashEmbedder(...) if spec["query_embedder"] == "fake" else None)
```

---

### `src/ai/wsi_ai/generation/texts/assistant_ui.v1.{en,vi}.yaml` (config, transform)

**Analog:** `src/ai/wsi_ai/generation/texts/safety_texts.v1.en.yaml` (tracked) + loader `src/ai/wsi_ai/generation/safety_texts.py:374-402`

**Loader pattern** (lines 374-402):
```python
def load_text_set(name: str = TEXT_SET_NAME, version: str = "v1") -> TextSet: ...
def load_texts(lang: str, sets: tuple[str, ...] = (TEXT_SET_NAME,)) -> dict[str, str]:
    merged: dict[str, str] = {}
    for name in sets:
        merged.update(load_text_set(name).as_dict(lang))
    return merged
```

**Copy:** one file per language, 13 D-42 schema/naming, keys `assistant.status.{server_unreachable, unsupported_version, model_missing, digest_mismatch, busy_gpu, ready_cold, ready_warm, index_missing, index_incompatible, assistant_disabled}` (EN per GENERATION §2.7/REPORT-UI §3.4; VI UNVERIFIED). Key ownership: `assistant.status.*` = Phase 14, `assistant.reason.*` = Phase 15 — never define the other's namespace. Identity hashes only `safety_texts.v1`, never `assistant_ui.v1`. Duplicate key across sets = startup `TextSetConflictError`.

---

### `src/backend/app/services/assistant_service.py` (service, request-response + CRUD)

**Analog:** `src/backend/app/services/analysis_service.py` lines 119-133, 232-254, 294-336, 364-433, 459-497, 533-561

**Constructor pattern** (lines 120-127):
```python
def __init__(self, settings: Settings, registry: SlideRegistry, jobs: JobService) -> None:
    self.settings = settings
    self.registry = registry
    self.jobs = jobs
    self.processed_dir = settings.resolved_processed_dir
```

**Validate-then-enqueue pattern** (`submit_feature_extraction`, lines 294-336): `_ready_manifest` → validate every id → cache-hit check → 200 completed else `self.jobs.submit(...)` → status response with `job=_job_info(job)`.

**Freshness-first pattern** (lines 459-497): `require_fresh_inference` before any parameter handling/cache/ETag; malformed id → 404 (same as `get_job`, lines 533-537):
```python
def get_job(self, job_id: str) -> JobInfo:
    job = self.jobs.get(job_id) if JOB_ID_PATTERN.match(job_id) else None
    if job is None:
        raise JobNotFoundError(f"Job '{job_id}' not found.")
```

**Copy:** `AssistantService(settings, analysis_service, job_service, store, status=…)` with `create_insight` (D-28 7-step order: pattern → `require_fresh_inference` → `stale_inference` → `pipeline_gate` → synthetic → `load_contract` → `components_for` → cached-200/active-202 else preflight+upsert+`jobs.submit("insight_report", slide_id, dedup_key=insight_id, spec)` → 202) and `ask` (D-29: route first, R-47 gate post-routing, terminal → `answer_router_terminal(sanitized=sq)` + `cache.put` → 200 `refused` with zero provider calls). Reconcile-on-read via `jobs.latest(insight_id|answer_id)` + `reconcile_all()` in lifespan. Internal spec (absolute dirs, no `allow_synthetic_corpus`/`allow_fixture_evidence` keys).

---

### `src/backend/app/services/assistant_status.py` (service, request-response)

**Analog:** `src/backend/app/services/screening_service.py` lines 1-52 + `src/backend/app/services/explainability_service.py:1-18`

**Torch-free service pattern** (`screening_service.py:1-12`): shares startup `app.state.safety_texts`, explicit `.get()` reads, degraded `available:false` blocks never failures. `explainability_service.py:1-7`: consumes `AnalysisService` freshness decision, torch-free library only.

**Copy:** `LLMStatusService(settings, job_store)` with `snapshot(lang)`: single Phase 13 `OllamaProvider.probe()` — only `GET /api/version|/tags|/ps` with `WSI_OLLAMA_PROBE_TIMEOUT_S`, never POST/chat/generate/embed/pull; TTL `assistant_status_ttl_s` behind `threading.Lock` single-flight; `llm.state` precedence `server_unreachable > unsupported_version > model_missing > digest_mismatch > busy_gpu > ready_warm|ready_cold`; `busy_gpu` = torch-kind job or CLI holder (LLM-job holder keeps `ready_*` + `gpu.state=busy_llm_job`); manifest-level index check only; queue counts via `count_by_status`; no host/port/path/PID in the response (D-33 field ban + `scan_public_payload`).

---

### `src/backend/app/schemas/assistant.py` + `src/backend/app/api/routes/assistant.py` (model + controller, request-response)

**Analog:** `src/backend/app/schemas/analysis.py:99-114` + `src/backend/app/api/routes/analysis.py:60-100` + existing `src/backend/app/schemas/assistant.py:10-31` + `src/backend/app/api/routes/assistant.py:29-57`

**Schema pattern** (`assistant.py:10-31`, all `extra="forbid"`):
```python
class SafetyTextsReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
```

**Route pattern** (`analysis.py:60-70`, 200-cached / 202-queued):
```python
@router.post("/slides/{slide_id}/features/extract", response_model=FeatureStatusResponse)
def extract_features(... response: Response, ...):
    result = service.submit_feature_extraction(slide_id, request)
    if result.status != ProcessingStatus.COMPLETED:
        response.status_code = status.HTTP_202_ACCEPTED
    return result
```

**Safety-texts route pattern** (`assistant.py:29-57`): `Literal["en","vi"]` lang query, ETag + `Cache-Control: private, no-cache`, single route per path (test asserts exactly one).

**Copy:** extend both files (Phase 10 created them): `InsightRequest/FollowupRequest(suggested_key ^[a-z_]{1,32}$, pydantic bound 2000)/InsightResponse/QATurnResponse/ConversationResponse/EvidenceChunkResponse/SuggestedQuestion/SafetyTextsResponse/AssistantStatusResponse`, all `extra="forbid"`, `answer` = Phase 13 `AnswerContract` unchanged. Routes per D-27 table; `GET /inference/{id}/insight` never generates. Phase 10 handler switches to the merged `TEXT_SETS = ("safety_texts.v1", "assistant_ui.v1")` service.

---

### `src/backend/app/services/job_service.py` + `src/ai/wsi_ai/workers/job_store.py` + `analysis_worker.py` (modify, event-driven/batch/CRUD)

**Analog:** self — `job_service.py:135-188`, `job_store.py:238-258`, `analysis_worker.py:268-322`

**Dispatcher pattern** (`job_service.py:164-172`):
```python
def _dispatch(self) -> None:
    while not self._stop.is_set():
        with self._lock:
            if len(self._procs) + len(self._orphans) >= self.max_concurrent:
                return
        job = self.store.claim_next()
```

**Claim pattern** (`job_store.py:244-258`, `BEGIN IMMEDIATE` + `ORDER BY created_at, rowid` FIFO):
```python
def claim_next(self) -> JobRecord | None:
    with self._transaction() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE status = ? ORDER BY created_at, rowid LIMIT 1", ...)
```

**Worker-main pattern** (`analysis_worker.py:268-322`): argparse `--db/--job-id` → claimed-check → `set_worker_pid` → try `run_job` → `classify_error` → `store.fail` → `finally release_cuda_memory()`.

**Copy per D-05..D-07/D-09/D-10/D-12/D-13:** `_migrate()` in `BEGIN IMMEDIATE` (add `priority`, index, `user_version=1`); `submit(..., priority=0)`, `claim_next(job_types, min_priority)` with `ORDER BY priority DESC, created_at, rowid`, `active_jobs/count_by_status/requeue/latest`; `JobService(store, logs_dir, max_concurrent=1, cpu_max_concurrent=1, worker_command, poll_interval, gpu_lock_path, yield_min_priority)` with per-lane limits, CLI-aware gpu `min_priority`, `<jobs_dir>/dispatcher.json` heartbeat, `worker_env` for the synthetic-corpus switch; registry dispatch with `_job_id` injection; `classify_error(exc, torch_free)` import-free order; None-safe `ThrottledProgress`; central lease + R-26 unload→headroom in `main()`.

---

### `src/backend/app/core/config.py` + `main.py` + `deps.py` + `errors.py` (modify, config/wiring)

**Analog:** self — `config.py:15-68`, `main.py:35-115`, `deps.py:43-56`, `errors.py:23-36,139-165`

**Settings pattern** (`config.py:22-27`):
```python
model_config = SettingsConfigDict(env_prefix="WSI_", env_file=".env", env_file_encoding="utf-8", extra="ignore")
```

**Lifespan pattern** (`main.py:69-86`): build `JobStore` → `JobService` → `AnalysisService` → optional `start()`; `finally: job_service.stop()`.

**Deps pattern** (`deps.py:43-44`):
```python
def get_analysis_service(request: Request) -> AnalysisService:
    return request.app.state.analysis_service
```

**Error pattern** (`errors.py:23-31`, append new classes after `:129-131`):
```python
class WsiError(Exception):
    code: str = "wsi_error"
    status_code: int = 500
```

**Copy:** new block after the AI block with D-18 keys (Phase 13-owned keys keep Phase 13 env names; Phase 14-only keys never start `WSI_LLM_`/`WSI_OLLAMA_`); absolute-only validators for the four new path settings via `wsi_ai.runtime.paths` helpers (existing CWD-relative defaults kept); `model_validator(mode="after")` refusals (D-19); `generation_env()/to_mapping()` round-trip; `assistant_enabled=false` → 503 `assistant_disabled`; lifespan order AssistantStore → text conflict check → `LLMStatusService` → `AssistantService` → `reconcile_all()` after `job_service.start()` → `gpu_lock_divergent` check; CORS gains `DELETE`; D-34 `…HttpError` wrappers (503/409/422/404 table; 503 = dependency not ready, 409 = request-state conflict).

---

### `experiments/prepare_features.py` (modify, batch CLI)

**Analog:** self docstring lines 1-34 + `src/ai/wsi_ai/runtime/paths.py:145-163` + `src/ai/wsi_ai/runtime/gpu_lease.py:223-238`

**Defaults pattern** (`prepare_features.py:15-19`): `--data-dir/--processed-dir/--weights-dir` default to `raw_data_dir()/processed_dir()/encoder_weights_dir()`, never CWD; absolute paths printed + recorded in summary JSON.

**Copy:** `EncoderSlot` (lazy `get/drop/reload`; `drop` = `del` + `gc.collect()` + `torch.cuda.empty_cache()`), per-slide hook `lease.update_holder(progress)` then `yielder.maybe_yield(boundary=f"slide {i}/{n}")`, flags `--yield-to-jobs/--no-yield-to-jobs` (default on), `--jobs-db` (default `paths.jobs_dir()/"jobs.sqlite3"`), `--yield-min-priority 10` (+ `--gpu-lock/--gpu-lease` if Phase 5 didn't add them); missing DB → `NOTE … not yielding`, continue; summary JSON gains `yields/gpu_lock_path/jobs_db_path`.

---

### Frontend: `services/assistantApi.ts`, `features/assistant/*`, `services/api.ts`, `ScreeningTab.tsx`

**Analog:** `src/frontend/src/services/api.ts:37-62,324-340` + `src/frontend/src/features/screening/ScreeningTab.tsx:28-34,109-113`

**Client pattern** (`api.ts:37-62`):
```typescript
async function jsonOrThrow<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let code = "http_error";
    try { const body = await resp.json(); code = body?.error?.code ?? code; ... }
    catch { /* non-JSON error body */ }
    throw new ApiError(detail, code, resp.status);
  }
  return (await resp.json()) as T;
}
export class ApiError extends Error { constructor(message: string, readonly code: string, readonly status: number) ... }
```

**JobInfo pattern** (`api.ts:324-340`): `JobInfo` gains optional `priority?`/`lane?` only.

**Slot pattern** (`ScreeningTab.tsx:33,109-113`):
```tsx
assistantSlot?: ReactNode;
{assistantSlot !== undefined && assistantSlot !== null && (
  <div className="screening-assistant-slot" data-testid="screening-assistant-slot">{assistantSlot}</div>)}
```

**Copy:** `assistantApi.ts` with `getAssistantStatus(lang)` reusing exported `jsonOrThrow`/`postJson` + `ApiError`; `types.ts` = Phase 15 seam (`AssistantStatus` mirroring `assistant-status/1`); `statusModel.ts` pure tone/admin-hint mapping; `AssistantStatusPanel.tsx` mounts in `assistantSlot` (`data-testid="assistant-status"`), polls 5 s while visible, renders `message.text` with `lang` + `data-unverified`, `admin_hint` only in `<details>`, busy purpose + `progress_pct`. No new dependencies; axe-clean. Display percents follow the backend `format_confidence_percent` rule (numbers stay the contract, strings are display-only).

---

### Tests: `settings_factory.py`, `assistant_fixtures.py`, markers, import guard

**Analog:** `src/backend/tests/conftest.py:64-78` + `src/backend/tests/test_analysis_api.py:26-64,178-196` + `src/ai/pyproject.toml:64-65`

**Builder pattern** (`conftest.py:64-78`, delegates post-14-01 to the factory):
```python
return Settings(data_dir=data_dir, processed_dir=tmp_path / "processed", models_dir=tmp_path / "models",
    encoder_weights_dir=tmp_path / "encoders", jobs_dir=tmp_path / "jobs", ai_worker_enabled=False, ...)
```

**Guard pattern** (`test_analysis_api.py:178-196`, asserts `"torch"` absent at `:191`): extended to `FORBIDDEN_MODULES = ("torch","torchvision","timm","qdrant_client","weasyprint","transformers","sentence_transformers","safetensors.torch")` + absent `analysis_worker/assistant_jobs/wsi_ai.retrieval/wsi_ai.testing`; per-route subprocess tests in fake/fixture/synthetic and dead-port configs.

**Marker pattern** (`src/ai/pyproject.toml:64-65`, copy to backend):
```toml
addopts = "-ra -q -m 'not ollama'"
markers = ["ollama: needs a live local Ollama with the pinned model; run with -m ollama"]
```

**Copy:** `settings_factory.py::make_test_settings(tmp_path, data_dir, **overrides)` (+ `settings_kwargs` for subprocesses) setting every dir (processed/models/encoders/jobs/assistant/audit/indexes/knowledge-fixture-copy) under tmp, `ollama_host=http://127.0.0.1:9`; reviewed read-only `encoder_weights_dir=REAL_WEIGHTS` only for `requires_weights`/live tests. Session autouse fixture snapshots real `data/assistant/` + `data/jobs/` (listing + mtimes + read-only row-count/max-rowid fingerprints; excludes `dispatcher.json/gpu.lock*/logs/`). `assistant_fixtures.py` seeds via `CheckpointContract` + `compute_inference_id` (torch-free readers) under the synthetic TIFF. Live files use `pytestmark = pytest.mark.ollama`, skip naming the missing prerequisite.

---

## Shared Patterns

### Lifespan + deps wiring
**Source:** `src/backend/app/main.py:35-95` + `src/backend/app/api/deps.py:43-56`
**Apply to:** `assistant_service.py`, `assistant_status.py`, new routes
```python
# main.py:71-78 — JobStore → JobService → domain service → optional start()
jobs_dir = settings.resolved_jobs_dir
job_service = JobService(JobStore(jobs_dir / "jobs.sqlite3"), jobs_dir / "logs",
    max_concurrent=settings.ai_max_concurrent_jobs)
app.state.analysis_service = AnalysisService(settings, registry, job_service)
# deps.py:43-44 — one accessor per service reading app.state
def get_analysis_service(request: Request) -> AnalysisService:
    return request.app.state.analysis_service
```

### Error handling (`WsiError` + handler)
**Source:** `src/backend/app/errors.py:23-31,170-189`
**Apply to:** all new assistant routes
```python
class WsiError(Exception):
    code: str = "wsi_error"
    status_code: int = 500
async def wsi_error_handler(_: Request, exc: WsiError) -> JSONResponse:
    return _json(exc.code, exc.detail, exc.status_code)
```
Body stays `{error:{code, detail}}` (`schemas/slides.py:61-67`); `api.ts:37-49` reads `body.error.code/detail`.

### Torch-free / import-guard discipline (R-01, SVC-06)
**Source:** `src/backend/app/services/analysis_service.py:1-64` (no torch import; IDs from metadata) + `src/ai/wsi_ai/workers/analysis_worker.py:68-87` (heavy imports inside functions)
**Apply to:** every API-side module + `assistant_jobs.py` + `pipeline_gate.py` + `answer_cache.py` + `assistant_store.py` + `lease_yield.py`
- API may add only: `wsi_ai.workers.{job_kinds, job_store, errors, assistant_store, answer_cache, pipeline_gate}`, `wsi_ai.runtime.gpu_lease`, `wsi_ai.runtime.paths`, `wsi_ai.evidence_io`, listed Phase 13 modules, Phase 11 `index_files`/`registry`. Never `wsi_ai.retrieval`, `assistant_jobs`, `analysis_worker`, `wsi_ai.testing`, embedders.
- `FORBIDDEN_MODULES` + absent-module asserts in subprocess (ai conftest imports torch at collection, so guards run in clean subprocesses).

### Absolute-only paths (R-25/R-42)
**Source:** `src/ai/wsi_ai/runtime/paths.py:82-101,145-163,327-342`
**Apply to:** settings, job specs, CLI flags, worker lock derivation
```python
def _env_dir(var, default, environ=None) -> Path:  # expanduser → must be absolute else PathConfigError
def worker_gpu_lock_path(db_path) -> Path:  # D-49: relative WSI_JOBS_DIR raises; unset + non-default DB dir raises
```
Backend passes absolute paths to workers; `test_backend_settings_and_paths_helper_agree_on_gpu_lock` runs from two CWDs with `_env_file=None`.

### Privacy / no-raw-output (R-28/R-16)
**Source:** `src/ai/wsi_ai/privacy.py` (`scan_public_payload`, `PATH_LIKE/TCGA_BARCODE/GDC_UUID/INTERNAL_ID`) + `src/backend/app/services/screening_service.py:100-109` (`_shorten_digests`: full 64-hex → 12-char prefix)
**Apply to:** every assistant response, job `message`/`error_message`, worker log, status body
- Schema walk with anchored field-name ban + reviewed allowlist (`prompt_set_version`, `prompt_template`, `prompt_templates`, `kg_path` — each comment-justified); runtime `raw_sentinel` (`RAW-SENTINEL-7f3a` in audit, absent everywhere public); `scan_public_payload(body, url_fields=EVIDENCE_URL_FIELDS)` over every test body. URLs only in citation/attribution; no host/port/path/PID in status.

### 200-cached / 202-queued + reconcile-on-read
**Source:** `src/backend/app/api/routes/analysis.py:60-70` + `src/ai/wsi_ai/workers/job_store.py:200-206` (`latest(dedup_key)`)
**Apply to:** insight/follow-up create + get/poll routes
- Completed + valid artifact → 200 even with LLM/index down; active row with live job → 202; else preflight → upsert → `submit` → 202. Every read of queued/running rows re-resolves via `jobs.latest(insight_id|answer_id)` (NULL `job_id` < 30 s = pending); `reconcile_all()` once after `job_service.start()`; `AuditStore.finish_orphaned(job_id, "interrupted")` on crash/missing.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `src/ai/wsi_ai/workers/assistant_jobs.py` retriever-adapter interior (FixtureRetriever vs `RetrieverAdapter` over `open_rag_index`) | worker | batch | No worker currently calls Phase 12/13 pipeline entry points; planner uses RESEARCH.md "Production retriever open" snippet + CONTEXT D-30 (verified signatures `retrieval/index.py:168-172`, `retrieval/config.py:105-114`) |
| `src/backend/app/services/assistant_status.py` Ollama `/api/ps` busy-holder rendering | service | request-response | No existing GET-only Ollama probe with `busy_gpu/busy_cli/busy_torch_job` states; planner uses CONTEXT D-36/D-37 contract + `generation/ollama_provider.py:431` `probe()` |

## Metadata

**Analog search scope:** `src/ai/wsi_ai/workers/`, `src/ai/wsi_ai/runtime/`, `src/ai/wsi_ai/generation/`, `src/ai/wsi_ai/inference/`, `src/ai/wsi_ai/knowledge/`, `src/ai/wsi_ai/retrieval/`, `src/ai/wsi_ai/imaging/`, `src/ai/wsi_ai/privacy.py`, `src/ai/wsi_ai/evidence_io.py`, `src/backend/app/{services,api/routes,schemas,core,errors,main}.py`, `src/backend/tests/`, `src/frontend/src/{services,features/screening,features/analysis}/`, `experiments/prepare_features.py`, `src/ai/pyproject.toml`
**Files scanned:** ~40 (19 read in full or targeted sections, remainder via grep + prior RESEARCH.md line citations)
**Tracked-source gate:** every analog above verified with `git ls-files` (no gitignored mirrors emitted)
**Pattern extraction date:** 2026-10-22
