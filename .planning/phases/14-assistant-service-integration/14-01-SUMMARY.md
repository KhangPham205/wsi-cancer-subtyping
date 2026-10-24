---
phase: 14-assistant-service-integration
plan: 01
subsystem: jobs
tags: [job-kinds, lanes, gpu-arbitration, yield, test-isolation]

requires:
  - phase: 05-training-evaluation-contracts
    provides: GpuLease plus sidecar ordering, unload_ollama_models, check_cuda_headroom, paths helpers, pid_alive, D-49 jobs-dir guard
  - phase: 11-knowledge-base-corpus-kg
    provides: index_files readers, FakeHashEmbedder, synthetic_corpus_allowed, index_refs hook, index error classes
  - phase: 12-graphrag-retrieval
    provides: RetrievalSettings.from_env, open_rag_index seam, evidence_io canonical bytes
  - phase: 13-grounded-generation-safety-engine
    provides: GenerationRequest/Settings/audit/identity/probe/fake-scenario symbols (consumed read-only by the Task 0 audit)
provides:
  - job_kinds registry (5 kinds, gpu/cpu lanes, priorities, global sentinel)
  - workers/errors taxonomy (54 known codes, fixed EN messages, 4 exception classes)
  - jobs.sqlite3 v1 migration plus priority claim/active/requeue APIs
  - registry dispatch, central lease with deferral, R-26 unload-then-headroom order
  - PriorityYielder plus prepare_features EncoderSlot and per-slide yield hook
  - lane-aware JobService with dispatcher heartbeat, JobInfo priority/lane
  - one Settings test builder, both-suite real-state guards, shared fake Ollama, lease drivers
affects: [14-02 (assistant store/API rides the registry, lanes, lease and isolation factory), 14-03 (status, import guard, live E2E), 15 (report_pdf runner, assistant UI seam)]

actuals:
  tokens: 48423
  tasks: 4
  commits: 5

tech-stack:
  added: []
  patterns: [registry-dispatched workers with _job_id injection, central lease in main with low-priority deferral, cooperative yield at slide boundaries with at-most-once per job, dispatcher heartbeat as queue-liveness signal]

key-files:
  created:
    - src/ai/wsi_ai/workers/job_kinds.py
    - src/ai/wsi_ai/workers/errors.py
    - src/ai/wsi_ai/runtime/lease_yield.py
    - src/ai/wsi_ai/testing/__init__.py
    - src/ai/wsi_ai/testing/fake_ollama.py
    - src/ai/wsi_ai/testing/lease_scripts.py
    - src/ai/tests/test_job_kinds_and_lanes.py
    - src/ai/tests/test_gpu_arbitration.py
    - src/ai/tests/test_gpu_arbitration_live.py
    - src/backend/tests/settings_factory.py
    - src/backend/tests/test_paths_agreement.py
    - experiments/tests/test_prepare_features_yield.py
  modified:
    - src/ai/wsi_ai/workers/job_store.py
    - src/ai/wsi_ai/workers/analysis_worker.py
    - src/ai/tests/conftest.py
    - src/ai/tests/test_worker.py
    - src/ai/tests/test_worker_gpu_arbitration.py
    - src/backend/app/services/job_service.py
    - src/backend/app/services/analysis_service.py
    - src/backend/app/core/config.py
    - src/backend/app/main.py
    - src/backend/app/schemas/analysis.py
    - src/backend/tests/conftest.py
    - src/backend/tests/test_analysis_api.py
    - src/backend/tests/test_job_service.py
    - src/backend/pyproject.toml
    - src/frontend/src/services/api.ts
    - experiments/prepare_features.py

key-decisions:
  - "Legacy classify_error heads (gpu_busy dynamic, path_config fixed) preserved byte-for-byte; torch-free kinds always serve PUBLIC_MESSAGES[code]"
  - "Phase 11 index exceptions stay the single definitions; the worker maps them via error_code attribute, never an import table"
  - "Consolidated the Phase 5 gpu_session out of analysis_worker.main into one explicit lease-unload-headroom-runner order; the one owner test patching the gpu_session alias was retargeted to the canonical primitive"
  - "Concurrent first-open WAL-pragma race fixed with a bounded retry in JobStore._connect (pre-existing, exposed by the migration test)"
  - "Heartbeat freshness parses UTC stamps with calendar.timegm at second resolution (C strftime has no %f; mktime misreads UTC under TZ+07)"
  - "No --gpu-lock flag: Phase 5 owns that flag family and the held lease object already carries its path"

patterns-established:
  - "Kinds, lanes and priorities live in one stdlib registry; the store stays lane-agnostic and callers pass kinds_for_lane(lane)"
  - "Every gpu-lane job holds the central lease in main(); low-priority jobs defer by requeue while a live CLI holder runs"
  - "Yielders never create the jobs DB and never trust stale rows (live pid plus fresh dispatcher heartbeat)"
  - "One Settings test builder plus session real-state guards in both suites; dead-port Ollama and synthetic-corpus strip by default"

requirements-completed: [SVC-01, SVC-02, SVC-05]

coverage:
  - id: D1
    description: "Job-kind registry: 5 kinds, lanes gpu x4/cpu x1, priorities 0/0/10/20/10, sentinel scope (D-04)"
    requirement: "SVC-01"
    verification:
      - kind: unit
        ref: "tests/test_job_kinds_and_lanes.py (7 tests: kinds, runners, unknown-kind code, lanes, scope biconditional, re-exports, torch-free subprocess)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Jobs v1 migration, priority claim, requeue FIFO, registry dispatch, central lease, R-26 unload order (D-05/D-06/D-09/D-10/D-13/D-14)"
    requirement: "SVC-01"
    verification:
      - kind: unit
        ref: "tests/test_gpu_arbitration.py (migration, order, races, deferral, classification, torch-free subprocess)"
        status: pass
      - kind: unit
        ref: "tests/test_worker.py (legacy FIFO plus legacy error codes unchanged)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Lane dispatch with CLI-aware floor, heartbeat, kind/scope validation, JobInfo priority/lane (D-07/D-08)"
    requirement: "SVC-02"
    verification:
      - kind: integration
        ref: "tests/test_job_service.py (lanes, hold, orphans, unknown-kind recovery, heartbeat)"
        status: pass
      - kind: integration
        ref: "tests/test_analysis_api.py plus test_paths_agreement.py (JobInfo fields, lock agreement)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Cooperative yield: PriorityYielder, EncoderSlot, per-slide hook, flags, summary paths (D-16)"
    requirement: "SVC-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_prepare_features_yield.py (7 tests: CWD defaults, missing-DB note, priority gating, stale rows, drop/reload order)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Test isolation: one Settings builder, real-state guards, dead-port/strip env, fake Ollama, lease drivers (D-17)"
    requirement: "SVC-05"
    verification:
      - kind: unit
        ref: "tests/test_paths_agreement.py (isolation) plus TestFakeOllama recorder (no port-11434 call)"
        status: pass
      - kind: other
        ref: "full suites: backend 338 passed/21 skipped; src/ai 4601 passed/29 skipped/1 pre-existing timm fail; experiments 636 passed/39 skipped/3 pre-existing drift fails; frontend tsc clean plus vitest 342"
        status: pass
    human_judgment: false
  - id: D6
    description: "Live unload arbitration proof on the RTX 3050 Ti host (D-42, SVC-02 R)"
    requirement: "SVC-02"
    verification:
      - kind: other
        ref: "tests/test_gpu_arbitration_live.py::test_live_feature_job_unloads_loaded_qwen -m ollama (1 passed un-skipped 2026-10-23; VRAM 2731 MiB -> 4 MiB, unload 104.1 ms, oom 0)"
        status: pass
    human_judgment: false

duration: approx 5h wall
completed: 2026-10-22
status: complete
---

# Phase 14 Plan 01: Scheduling and arbitration foundation Summary

**Job-kind registry with gpu/cpu lanes and priorities, central GPU lease with Ollama-unload-first order, cooperative batch-CLI yield, and hermetic test isolation — I+S closed, live unload deferred by the user**

## Performance

- **Duration:** approx 5h wall (three task verifies plus full backend/src-ai/experiments suites plus frontend tsc/vitest, incl. one 25-min hang diagnosis)
- **Started:** 2026-10-22 (executor session open)
- **Completed:** 2026-10-22
- **Tasks:** 4 (3 auto + 1 human checkpoint)
- **Files modified:** 28 unique (12 created, 16 modified)

## Accomplishments

- `workers/job_kinds.py`: five kinds (feature_extraction/inference gpu-0, insight_report gpu-10, insight_followup gpu-20, report_pdf cpu-10), `GLOBAL_SLIDE_ID`, `YIELD_MIN_PRIORITY`, scope biconditional, conservative `lane_of`
- `workers/errors.py`: 54 known codes (16 legacy frozen + 3 dispatcher + Phase 13 actuals + Phase 14 contract), fixed EN `PUBLIC_MESSAGES` with full coverage, four exception classes, zero index classes
- `workers/job_store.py`: idempotent v1 migration (priority default 0, claim index, `JobStoreVersionError` above 1), priority claim/active/requeue APIs, WAL-pragma retry for concurrent first-open
- `workers/analysis_worker.py`: registry dispatch with `_job_id` injection, torch-free 6-step `classify_error` (legacy messages byte-identical), None-safe `ThrottledProgress`, central lease with low-priority deferral, R-26 unload-then-headroom, `job_finished` exit log
- `runtime/lease_yield.py`: `PriorityYielder` with live-pid plus fresh-heartbeat filtering, at-most-once yield, once-per-row stale skips, release-poll-reacquire order
- `job_service.py`: per-lane dispatch (max 1/1), CLI-aware gpu claim floor, `dispatcher.json` heartbeat, kind/scope submit validation, unknown-kind sweep, per-lane accounting, shared `pid_alive`
- `prepare_features.py`: `EncoderSlot`, per-slide update-holder plus maybe-yield hook, yield flags, missing-DB note without ever creating the DB, summary yields/paths
- Isolation: `settings_factory.py`, session real-state guards in both conftests, dead-port/strip env, stdlib fake Ollama, hold/batch lease drivers, backend `ollama` marker

## Task Commits

Each task was committed atomically:

1. **Task 1: Task 0 audit plus isolation, fake Ollama, lease scripts, marker** - `7ece230` (feat)
2. **Task 2: Registry, errors, migration, dispatch, lease** - `0f7744c` (feat)
3. **Task 2 repair: retarget Phase 5 headroom patch** - `a37aa6b` (fix)
4. **Task 3: Lanes, JobInfo, yield, CLI hook** - `7551988` (feat)

**Plan metadata:** this commit (docs: complete plan)

## Files Created/Modified

See frontmatter `key-files` (12 created, 16 modified across the four commits above).

## Decisions Made

- Legacy `classify_error` heads preserved byte-for-byte; torch-free kinds always serve `PUBLIC_MESSAGES[code]` (no question/evidence/LLM text in rows or logs)
- Phase 11 index exceptions stay the single definitions; mapped via `error_code`, never an import table
- Consolidated `gpu_session` out of `analysis_worker.main` into one explicit order; retargeted the one owner-test patch to the canonical primitive
- Concurrent first-open WAL race fixed with a bounded retry in `JobStore._connect`
- Heartbeat freshness at second resolution with `calendar.timegm` (portable UTC, no `%f`)
- No `--gpu-lock` flag (Phase 5 owns that family; the held lease carries its path)
- Backend `ollama` marker plus `-m 'not ollama'` added under Task 1 (VALIDATION assigns it to 14-01/14-02)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Concurrent first-open WAL-pragma race**
- **Found during:** Task 2 (`test_concurrent_migration_two_processes`)
- **Issue:** Two simultaneous `JobStore` opens raced in `PRAGMA journal_mode=WAL`, which needs exclusive access and ignores `busy_timeout` (`OperationalError: database is locked`, pre-existing Phase 3 code)
- **Fix:** Bounded 10 s retry of the WAL pragma in `JobStore._connect`; genuine failures still raise
- **Files modified:** `src/ai/wsi_ai/workers/job_store.py`
- **Verification:** `test_concurrent_migration_two_processes` plus full ai suite green
- **Committed in:** `0f7744c` (part of task commit)

**2. [Rule 3 - Blocking] Phase 5 headroom test patched a bypassed alias**
- **Found during:** Task 2 verification (full ai suite)
- **Issue:** `test_worker_headroom_failure_never_runs_on_cpu` patched `gpu_session.check_cuda_headroom`, which the consolidated central order no longer calls
- **Fix:** Retargeted the single patch line to canonical `wsi_ai.runtime.gpu_lease.check_cuda_headroom`; every assertion byte-identical; dropped the now-unused import
- **Files modified:** `src/ai/tests/test_worker_gpu_arbitration.py`
- **Verification:** that file 6/6 green plus full ai suite re-run
- **Committed in:** `a37aa6b` (repair commit)

**3. [Rule 2 - Missing Critical] Backend `ollama` marker**
- **Found during:** Task 1 (Task 0 audit: backend pyproject had no marker at all)
- **Issue:** Without the marker plus `-m 'not ollama'`, the R-40 strip logic and live-test deselection have nothing to key on in the backend suite
- **Fix:** Added marker plus addopts (src/ai already had them, skipped per plan)
- **Files modified:** `src/backend/pyproject.toml`
- **Verification:** backend suite green; live files deselect by default
- **Committed in:** `7ece230` (part of task commit)

**4. [Rule 1 - Bug] Heartbeat/freshness timestamp handling**
- **Found during:** Task 3 (`test_yield_goes_to_high_priority_job_not_low_priority_waiter`)
- **Issue:** C `strftime` has no `%f` (emits it literally) and `mktime` misreads UTC stamps under TZ+07, so heartbeats never read fresh
- **Fix:** Second-resolution UTC stamps plus `calendar.timegm` parsing (fractional tolerated)
- **Files modified:** `src/ai/wsi_ai/runtime/lease_yield.py`, `src/backend/app/services/job_service.py`
- **Verification:** yield suite 7/7 green
- **Committed in:** `7551988` (part of task commit)

Test-only corrections (no production impact): requeue FIFO expectation, explicit `priority=` in deferral submits (the store is lane-agnostic by design), `_final_summary` tail, `already_yielded` assertion, `lock_path` getattr fallback, finisher thread for the 3600 s production poll window in tests.

**5. [Rule 3 - Blocking] Live test could never reach Ollama under the isolation fixture (2026-10-23 live run)**
- **Found during:** Task 4 live run (first `-m ollama` attempt skipped at the discard port)
- **Issue:** The live test read `WSI_OLLAMA_HOST`, which the suite fixture always dead-ports, so the D-42 proof always skipped and R could never close
- **Fix:** Retry the loopback default when the configured host is the discard port (`DEAD_PORT_HOST`), the exact 14-03 `test_assistant_live_ollama.py` shape
- **Files modified:** `src/ai/tests/test_gpu_arbitration_live.py`
- **Verification:** live test 1 passed un-skipped; neighbouring suites 66 passed / 1 pre-existing env skip
- **Committed in:** (live-run commit, see Task 4 live run section)

---

**Total deviations:** 5 auto-fixed (1 missing critical, 3 blocking, 1 bug)
**Impact on plan:** All four were required for correctness or testability; no scope creep. No architectural changes.

## Issues Encountered

- One 25-minute hang diagnosis: the deferral test submitted the high-priority job without `priority=` (store default 0), so the waiter spun the full 1800 s lease timeout with zero output. Fixed in the test; implementation was correct.
- One one-off trio-run flake (2 failed once, then 57/57 green twice in a row); watched, not reproduced.
- Full-suite failures triaged as pre-existing, not this plan's: `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` (`PackageNotFoundError: timm` — timm/safetensors not installed on this host); experiments `test_spike_constraints` version drift (installed torch/torchvision/pydantic vs pins — environment drift, nothing installed here). Playwright unrunnable on this host (Node 18, needs 20); frontend verified via tsc plus vitest instead.
- `.env.example` untouched (agent deny rule); the four new config keys are code-defaulted, so no user setup is needed for them.

## Task 0 Interface Audit (D-01)

Every expected symbol verified in source this session; adapters need no change:

| Owner | Symbol | Status |
|---|---|---|
| P5 `gpu_lease.py` | `GpuLease(lock_path, holder_kind, holder_id, purpose, job_type)`, `.acquire(timeout_s, poll_s, on_wait)` + `.release()` + context manager, `read_holder`, sidecar clear-while-holding-flock ordering | present |
| P5 `gpu_lease.py` | `unload_ollama_models(host, timeout_s=…) -> UnloadReport`, `check_cuda_headroom(required_bytes, retry_s=…)`, `resolve_ollama_host`, `lease_required` | present |
| P5 `paths.py` | `repo_root/data_root/jobs_dir/gpu_lock_path/knowledge_dir/rag_indexes_dir/worker_gpu_lock_path` + absolute-only policy | present |
| P5 `filelock.py` | shared `pid_alive` (job_service copy deleted in Task 3) | present |
| P6 `privacy.py` | `scan_public_payload`, `PATH_LIKE/TCGA_BARCODE/GDC_UUID/INTERNAL_ID` | present |
| P10 | `require_fresh_inference` + `StaleInferenceError`, safety-texts v0 route, Screening `assistantSlot` | present |
| P11 `knowledge` | `index_files` readers, `ids.CHUNK_ID_PATTERN`, `FakeHashEmbedder`, `is_fixture_source`, `synthetic_corpus_allowed`, `index_refs.external_reference_ids`, error trio with `error_code`+`REASONS`, `testing/` package (`INDEX_CORRUPTION_CASES`, `apply_index_corruption`, `build_synthetic_index`) | present |
| P12 `retrieval` | `RetrievalSettings.from_env(environ, indexes_dir, knowledge_dir, ollama_host, embed_timeout_s)` + environ-only synthetic switch, `open_rag_index(settings, index_id, embedder)`, `GraphRAGRetriever.retrieve` | present |
| P12 `evidence_io` | `evidence_json_bytes/write/read_evidence_json`, `pack_content_sha256`, `canonical_json_bytes` | present |
| P9 `inference/results` | `INFERENCE_PIPELINE_VERSION = "1.1.0"`, `INFERENCE_ID_PATTERN` | present |
| P13 `generation` | `GenerationRequest` (`sanitized/job_id/model_weights_sha256/allow_fixture_evidence`), `answer_router_terminal`, `GenerationSettings.to/from_mapping` (+ exact `MAPPING_KEYS`), `OllamaProvider.probe/verify_model/status`, `AuditStore.finish_orphaned(job_id, error_code, error_message=None)`, `identity.components_for/compute_insight_id/compute_answer_id`, `errors.error_code_for`, `LLM_SPECS`, `sanitize_question`, `route_question`, FakeProvider scenarios incl. `raw_sentinel` | present |
| Markers | src/ai `ollama` marker + addopts | present (no edit); backend marker added (deviation 3) |

Drift items (no adapter impact): `knowledge/testing` is a package (plan read_first said `testing.py`); the `test_worker.py:22-33` line pin for worker-spec `ollama_host` is stale (implemented in `extraction_spec`); `finish_orphaned` carries an extra optional `error_message` (compatible superset). No Phase 5/10/11/12/13 SUMMARY missing — nothing deferred to the 14-02 re-audit.

## Task 4 Live Checkpoint Record (D-42, SVC-02 R)

Checkpoint reply from the user (2026-10-22), verbatim:

> "defer live"

Reason/prerequisites missing on this host: pinned Qwen qwen2.5:7b-instruct-q4_K_M not pulled (download not approved yet), Ollama stopped, data/raw/CMU-1.svs and data/models/encoders absent; the user wants all live checks run together later.

Disposition: **I+S closed; the R part of SVC-02 remains explicitly open** with the prerequisites named above. No live unload JSON was written (no `assistant_arbitration_live_unload.json`); nothing is recorded as REAL-VERIFIED for D-42. The live test file deselects by default and skips with the named prerequisite under `-m ollama` (verified: `SKIPPED ... live-unload needs a running Ollama at http://127.0.0.1:9`).

## Task 4 live run 2026-10-23 (D-42, SVC-02 R)

Checkpoint reply from the user (2026-10-23), verbatim:

> "Continue and execute it for now"

Context (orchestrator): given after the orchestrator proposed one live session (pull Qwen, get CMU-1 + weights, run the 13-09, 14-01, 14-03, 15-03 live checks together). This IS the "run live" reply for this checkpoint. Standing instruction also applies: "Every phase need my sign: use HungPham-VNU with auto approval".

Preconditions verified before the run (orchestrator-prepared live environment, re-checked by the executor): Ollama 0.40.6 user-space at 127.0.0.1:11434 (never started/stopped by the executor); `qwen2.5:7b-instruct-q4_K_M` digest `845dbda0ea48...` matching the LLM_SPECS pin; `bge-m3:567m` digest `79076464...` matching the ADR-30 pin; CUDA available (torch 2.14.1+cu130, RTX 3050 Ti Laptop 4 GB); real lock holder `None` and `nvidia-smi` 2 MiB used (idle); `data/raw/CMU-1.svs` present; `data/models/encoders` present (ResNet-50). No package installs, no downloads.

Blocking deviation found and fixed (Rule 3, follows the 14-03 key-decision precedent): the live test read `WSI_OLLAMA_HOST`, which the suite fixture always dead-ports to `http://127.0.0.1:9`, so the proof could never reach the real server (first run: `SKIPPED ... needs a running Ollama at http://127.0.0.1:9`). Fixed to retry the loopback default when the configured host is the discard port (`DEAD_PORT_HOST` from `wsi_ai.testing.fake_ollama`), exactly the 14-03 `test_assistant_live_ollama.py` shape. File: `src/ai/tests/test_gpu_arbitration_live.py`. Neighbouring suites re-run green after the fix (`test_gpu_arbitration.py` + `test_job_kinds_and_lanes.py` + `test_worker.py`: 66 passed, 1 pre-existing env skip for absent ConvNeXtV2/Swin weights).

Outcome: **PASS** — `test_live_feature_job_unloads_loaded_qwen` passed un-skipped under `-m ollama` (4.38 s, no OOM, no hang). The test loaded Qwen via `/api/generate` (keep_alive 10m), acquired the lease, ran the central unload order, and asserted `QWEN_TAG in report.unloaded`.

Record written atomically to `experiments/benchmarks/assistant_arbitration_live_unload.json` (honesty_level REAL-VERIFIED, runtime mechanics only):

- `vram_used_mib_before` 2731 → `vram_used_mib_after` 4 (bound `after <= before` met; `/api/ps` empty and `nvidia-smi` back to 2 MiB after the run)
- `unload_ms` 104.1, `lease_wait_s` 0.0, `oom_count` 0
- `swap_free_kb_before` == `swap_free_kb_after` 20280820, `commit` f93487e (run HEAD)

Disposition: **14-01's share of the SVC-02 R part (D-42) is now closed REAL-VERIFIED.** SVC-02 as a whole stays open per the shared-ID gate: 14-03's R share (status/E2E, SVC-03/SVC-06) is still deferred on its own "defer live" checkpoint. No files left under the real `data/` (test lease used tmp; `git status data/` clean).

## User Setup Required

None - no external service configuration required. Note (no action needed now): the four new backend keys (`ollama_host`, `gpu_lease_wait_s`, `ai_max_concurrent_cpu_jobs`, `gpu_lock_path`) are code-defaulted; `.env.example` stays untouched per the agent deny rule — a user may add them there in 14-02 if desired. Live prerequisites for a later run: pull the pinned Qwen (user approval), start user-space Ollama, provide CMU-1 plus encoder weights, idle machine.

## Next Phase Readiness

- 14-02 rides this plan directly: the registry (kinds, runners, `_job_id`), lane-aware `JobService`, central lease, `settings_factory.py`, and the Task 0 symbol table above. Shared requirements SVC-01 (with 14-02) and SVC-05 (with 14-02) plus SVC-02 (with 14-03) stay open per the shared-ID gate — nothing ticked complete in REQUIREMENTS.md (SVC-02 row text notes the landed 14-01 R evidence).
- SVC-02 R, 14-01 share (D-42 live unload): CLOSED 2026-10-23, REAL-VERIFIED (`assistant_arbitration_live_unload.json`). SVC-02 R, 14-03 share (status/E2E) plus SVC-03/SVC-06 R stay open on 14-03's "defer live" checkpoint; the 14-03 live E2E is the natural companion run.
- No blockers or concerns.

---
*Phase: 14-assistant-service-integration*
*Completed: 2026-10-22*

## Self-Check: PASSED
